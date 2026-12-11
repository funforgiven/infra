{
  config,
  homelab,
  lib,
  pkgs,
  ...
}:
let
  inventory = builtins.fromJSON (builtins.readFile homelab.clusterInventoryFile);
  inherit (inventory) cluster;
  vlans =
    cluster.vlans or {
      management = 20;
      ceph = 30;
      services = 40;
      iot = 50;
    };
  mgmtVlanIf = "bond0.${toString vlans.management}";
  cephVlanIf = "bond0.${toString vlans.ceph}";
  servicesVlanIf = "bond0.${toString vlans.services}";
  fabricDriver = cluster.fabricDriver or "ice";
  clusterCidr = cluster.clusterCidr or "10.244.0.0/16";
  serviceCidr = cluster.serviceCidr or "10.96.0.0/13";
  clusterDns = cluster.clusterDns or "10.96.0.10";
  name = config.networking.hostName;
  host = inventory.hosts.${name};
  bootstrap = host.bootstrap or false;
  hasSecrets = homelab.clusterSecretsDir != null;
  nodeSecrets = if hasSecrets then homelab.clusterSecretsDir + "/${name}.sops.yaml" else null;
  prefix = toString cluster.managementPrefixLength;
  peers = map (item: item.management) (
    lib.attrValues (lib.filterAttrs (peer: _: peer != name) inventory.hosts)
  );
  cniArchive = pkgs.fetchurl {
    url = "https://github.com/containernetworking/plugins/releases/download/v1.9.1/cni-plugins-linux-amd64-v1.9.1.tgz";
    sha256 = "b98f74a0f8522f0a83867178729c1aa70f2158f90c45a2ca8fa791db1c76b303";
  };
  secondaryPlugins = pkgs.runCommand "secondary-cni-plugins-1.9.1" { } ''
    mkdir -p "$out/bin"
    tar -xzf ${cniArchive} -C "$out/bin" ./macvlan ./static ./tuning ./bridge ./host-local ./loopback
  '';
  apiCheck = pkgs.writeShellScript "kubernetes-api-ready" ''
    exec ${pkgs.kubectl}/bin/kubectl --kubeconfig /etc/rancher/k3s/k3s.yaml --request-timeout=2s get --raw=/readyz >/dev/null 2>&1
  '';
  vlan = id: mtu: {
    netdevConfig = {
      Kind = "vlan";
      Name = "bond0.${toString id}";
      MTUBytes = toString mtu;
    };
    vlanConfig.Id = id;
  };
in
{
  imports = [
    (
      {
        config,
        lib,
        pkgs,
        ...
      }:
      import ./_backup.nix {
        inherit
          config
          homelab
          lib
          pkgs
          ;
      }
    )
  ];
  assertions = [
    {
      assertion = lib.count (peer: peer.bootstrap or false) (lib.attrValues inventory.hosts) == 1;
      message = "Exactly one inventory host must set bootstrap to initialize the K3s cluster.";
    }
  ];
  boot = {
    initrd.availableKernelModules = [
      "ahci"
      "xhci_pci"
      "nvme"
      "usbhid"
      "sd_mod"
      "ice"
    ];
    kernelModules = [
      "ice"
      "bonding"
      "8021q"
      "br_netfilter"
      "rbd"
      "ceph"
      "tun"
      "xfrm_user"
      "esp4"
      "gcm"
      "seqiv"
      "kvm_${host.cpu}"
    ];
    kernelParams = [
      "${host.cpu}_iommu=on"
      "iommu=pt"
    ];
    kernel.sysctl = {
      "net.ipv4.ip_forward" = 1;
      "net.bridge.bridge-nf-call-iptables" = 1;
      "net.bridge.bridge-nf-call-ip6tables" = 1;
      "net.ipv4.conf.all.rp_filter" = 0;
      "net.ipv4.conf.default.rp_filter" = 0;
      "net.ipv6.conf.iot0.disable_ipv6" = 1;
    };
  };
  hardware.enableRedistributableFirmware = true;
  hardware.cpu.${if host.cpu == "intel" then "intel" else "amd"}.updateMicrocode = true;
  time.timeZone = homelab.timeZone;
  networking = {
    useDHCP = false;
    useNetworkd = true;
    firewall = {
      checkReversePath = false;
      trustedInterfaces = [
        "lxc+"
        "cilium_host"
        "cilium_net"
        "cilium_vxlan"
      ];
      interfaces = {
        ${mgmtVlanIf} = {
          allowedTCPPorts = [
            22
            2379
            2380
            6443
            10250
            4240
            7946
          ];
          allowedUDPPorts = [
            8472
            7946
          ];
        };
        ${cephVlanIf} = {
          allowedTCPPorts = [
            3300
            6789
          ];
          allowedTCPPortRanges = [
            {
              from = 6800;
              to = 7568;
            }
          ];
        };
      };
      # Secondary IoT has no host identity; only macvlan pods use this LAN.
      # Permit IPsec ESP (protocol 50) on management VLAN for Cilium transparent encryption.
      extraCommands = ''
        iptables -I INPUT -i iot0 -j DROP
        ip6tables -I INPUT -i iot0 -j DROP
        iptables -A nixos-fw -i ${mgmtVlanIf} -p esp -j nixos-fw-accept
      '';
      extraStopCommands = ''
        iptables -D INPUT -i iot0 -j DROP || true
        ip6tables -D INPUT -i iot0 -j DROP || true
        iptables -D nixos-fw -i ${mgmtVlanIf} -p esp -j nixos-fw-accept || true
      '';
    };
  };
  services.resolved.enable = true;
  systemd.network = {
    enable = true;
    netdevs = {
      "10-bond" = {
        netdevConfig = {
          Kind = "bond";
          Name = "bond0";
          MTUBytes = "9000";
        };
        bondConfig = {
          Mode = "802.3ad";
          LACPTransmitRate = "fast";
          TransmitHashPolicy = "layer3+4";
          MIIMonitorSec = "100ms";
          MinLinks = 1;
        };
      };
      "20-management" = vlan vlans.management 1500;
      "20-ceph" = vlan vlans.ceph 9000;
      "20-services" = vlan vlans.services 1500;
      "20-iot" = {
        netdevConfig = {
          Kind = "vlan";
          Name = "iot0";
          MTUBytes = "1500";
        };
        vlanConfig.Id = vlans.iot;
      };
      "30-service-bridge".netdevConfig = {
        Kind = "bridge";
        Name = "br-services";
        MTUBytes = "1500";
      };
    };
    networks = {
      "10-fabric" = {
        matchConfig.Driver = fabricDriver;
        linkConfig.MTUBytes = "9000";
        networkConfig = {
          Bond = "bond0";
          LinkLocalAddressing = "no";
        };
      };
      "15-bond" = {
        matchConfig.Name = "bond0";
        networkConfig = {
          VLAN = [
            mgmtVlanIf
            cephVlanIf
            servicesVlanIf
            "iot0"
          ];
          LinkLocalAddressing = "no";
        };
      };
      "20-management" = {
        matchConfig.Name = mgmtVlanIf;
        address = [ "${host.management}/${prefix}" ];
        gateway = [ cluster.managementGateway ];
        dns = [ cluster.managementGateway ];
        networkConfig = {
          LinkLocalAddressing = "no";
          IPv6AcceptRA = false;
        };
        linkConfig.RequiredForOnline = "routable";
      };
      "20-ceph" = {
        matchConfig.Name = cephVlanIf;
        address = [ "${host.ceph}/24" ];
        networkConfig = {
          LinkLocalAddressing = "no";
          IPv6AcceptRA = false;
        };
      };
      "20-services" = {
        matchConfig.Name = servicesVlanIf;
        networkConfig = {
          Bridge = "br-services";
          LinkLocalAddressing = "no";
        };
      };
      "30-service-bridge" = {
        matchConfig.Name = "br-services";
        networkConfig = {
          LinkLocalAddressing = "no";
          IPv6AcceptRA = false;
          ConfigureWithoutCarrier = true;
        };
      };
      "30-iot" = {
        matchConfig.Name = "iot0";
        networkConfig = {
          LinkLocalAddressing = "no";
          IPv6AcceptRA = false;
          ConfigureWithoutCarrier = true;
        };
      };
    };
  };
  systemd.services.fabric-link-settings = {
    description = "Qualify the two ice links and set the switch-matched RS-FEC policy";
    wantedBy = [ "multi-user.target" ];
    before = [
      "k3s.service"
      "keepalived.service"
    ];
    after = [
      "systemd-udev-settle.service"
      "network-online.target"
    ];
    wants = [
      "systemd-udev-settle.service"
      "network-online.target"
    ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      TimeoutStartSec = 120;
    };
    path = [
      pkgs.ethtool
      pkgs.coreutils
      pkgs.gnugrep
    ];
    script = ''
      count=0
      for device in /sys/class/net/*; do
        test -L "$device/device/driver" || continue
        test "$(basename "$(readlink -f "$device/device/driver")")" = ice || continue
        interface=$(basename "$device")
        for attempt in $(seq 1 30); do
          test "$(cat "$device/carrier" 2>/dev/null || true)" = 1 && break
          sleep 1
        done
        test "$(cat "$device/carrier")" = 1
        settings=$(ethtool "$interface")
        if ! {
          grep -Fq 'Speed: 25000Mb/s' <<< "$settings" &&
            grep -Fq 'Duplex: Full' <<< "$settings" &&
            grep -Fq 'Auto-negotiation: off' <<< "$settings"
        }; then
          ethtool -s "$interface" speed 25000 duplex full autoneg off
        fi
        fec=$(ethtool --show-fec "$interface")
        if ! grep -Fq 'Active FEC encoding: RS' <<< "$fec"; then
          ethtool --set-fec "$interface" encoding rs
        fi
        count=$((count + 1))
      done
      test "$count" -eq 2
    '';
  };
  sops = lib.mkIf hasSecrets {
    useSystemdActivation = true;
    defaultSopsFile = homelab.clusterSecretsDir + "/secrets.sops.yaml";
    age = {
      keyFile = "/var/lib/sops-nix/age-pq.txt";
      sshKeyPaths = [ ];
    };
    secrets = {
      k3s-token.key = "k3s_token";
      ssh-host-key-pq = {
        sopsFile = nodeSecrets;
        key = "ssh_host_mldsa44_ed25519_key";
        path = "/etc/ssh/ssh_host_mldsa44_ed25519_key";
        mode = "0600";
      };
      console-password-hash = {
        sopsFile = nodeSecrets;
        key = "console_password_hash";
        neededForUsers = true;
      };
      comin-git-ssh-key = lib.mkIf (homelab.cominRepoUrl != null) {
        key = "comin_git_ssh_key";
        mode = "0400";
      };
    };
  };
  nix.settings = lib.mkMerge [
    {
      connect-timeout = 5;
      fallback = true;
      accept-flake-config = true;
    }
    (lib.mkIf (homelab.atticPublicKey != null) {
      substituters = lib.mkBefore [ "https://attic.cloud.${homelab.domain}/homelab" ];
      trusted-public-keys = [ homelab.atticPublicKey ];
    })
  ];
  environment.etc."homelab-gitops" = {
    mode = "0444";
    text = ''
      managed-by=comin
      operation=boot
    '';
  };
  environment.etc."comin/known_hosts" = lib.mkIf (homelab.cominRepoUrl != null) {
    mode = "0444";
    text = ''
      github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl
    '';
  };
  services.comin = lib.mkIf (hasSecrets && homelab.cominRepoUrl != null) {
    enable = true;
    hostname = name;
    remotes = [
      {
        name = "origin";
        url = homelab.cominRepoUrl;
        auth = {
          username = "git";
          ssh_deploy_key_path = config.sops.secrets.comin-git-ssh-key.path;
          ssh_known_hosts_path = "/etc/comin/known_hosts";
        };
        branches.main = {
          name = "main";
          operation = "boot";
        };
        poller.period = 60;
      }
    ];
    postDeploymentCommand = pkgs.writeShellScript "comin-reboot-sentinel" ''
      set -euo pipefail
      if [ "''${COMIN_STATUS:-}" = "done" ]; then
        booted=$(${pkgs.coreutils}/bin/readlink -f /run/booted-system || true)
        staged=$(${pkgs.coreutils}/bin/readlink -f /nix/var/nix/profiles/system-profiles/comin 2>/dev/null || ${pkgs.coreutils}/bin/readlink -f /nix/var/nix/profiles/system || true)
        if [ -n "$booted" ] && [ -n "$staged" ] && [ "$booted" != "$staged" ]; then
          printf '%s\n' "$staged" > /var/run/reboot-required
        fi
      fi
    '';
  };
  systemd.services.comin = lib.mkIf (hasSecrets && homelab.cominRepoUrl != null) {
    after = [
      "sops-install-secrets.service"
      "network-online.target"
    ];
    wants = [ "network-online.target" ];
    requires = [ "sops-install-secrets.service" ];
  };
  users.users.root = {
    hashedPasswordFile = lib.mkIf hasSecrets config.sops.secrets.console-password-hash.path;
    openssh.authorizedKeys.keys =
      config.users.users.${config.dendritic.primaryUser.username}.openssh.authorizedKeys.keys;
  };
  services.openssh = {
    hostKeys = [
      {
        path = "/etc/ssh/ssh_host_mldsa44_ed25519_key";
        type = "mldsa44-ed25519";
      }
    ];
    settings = {
      PermitRootLogin = "prohibit-password";
      HostKeyAlgorithms = "ssh-mldsa44-ed25519";
      PubkeyAcceptedAlgorithms = "ssh-mldsa44-ed25519";
    };
  };
  systemd.services.sshd = lib.mkIf hasSecrets {
    after = [ "sops-install-secrets.service" ];
    requires = [ "sops-install-secrets.service" ];
  };
  environment.etc."kubernetes/authentication.yaml".source = homelab.clusterAuthConfigFile;
  services.k3s = {
    enable = true;
    package = pkgs.k3s;
    role = "server";
    clusterInit = bootstrap;
    serverAddr = if bootstrap then "" else "https://${cluster.apiVip}:6443";
    tokenFile = if hasSecrets then config.sops.secrets.k3s-token.path else "/run/secrets/k3s-token";
    disable = [
      "traefik"
      "servicelb"
      "local-storage"
    ];
    nodeLabel = [
      "homelab.internal/hypervisor=${name}"
      "homelab.internal/ci-node=true"
    ];
    extraFlags = [
      "--node-ip=${host.management}"
      "--advertise-address=${host.management}"
      "--tls-san=${cluster.apiVip}"
      "--tls-san=${cluster.apiName}"
      "--cluster-cidr=${clusterCidr}"
      "--service-cidr=${serviceCidr}"
      "--cluster-dns=${clusterDns}"
      "--flannel-backend=none"
      "--disable-network-policy"
      "--disable-kube-proxy"
      "--disable-helm-controller"
      "--kube-apiserver-arg=authentication-config=/etc/kubernetes/authentication.yaml"
      "--secrets-encryption"
      "--write-kubeconfig-mode=0600"
      "--etcd-snapshot-schedule-cron=\"0 */6 * * *\""
      "--etcd-snapshot-retention=20"
      "--etcd-snapshot-name=homelab"
    ];
    extraKubeletConfig = {
      imageGCHighThresholdPercent = 70;
      imageGCLowThresholdPercent = 60;
      containerLogMaxSize = "16Mi";
      containerLogMaxFiles = 3;
    };
  };
  systemd.services.secondary-cni-plugins = {
    wantedBy = [ "multi-user.target" ];
    before = [ "k3s.service" ];
    serviceConfig.Type = "oneshot";
    script = ''
      mkdir -p /opt/cni/bin /etc/cni/net.d
      for plugin in macvlan static tuning bridge host-local loopback; do
        install -m 0755 ${secondaryPlugins}/bin/$plugin /opt/cni/bin/$plugin
      done
    '';
  };
  systemd.services.k3s = {
    environment.TZ = "UTC";
    after = [
      "systemd-networkd-wait-online.service"
    ]
    ++ lib.optionals hasSecrets [ "sops-install-secrets.service" ];
    requires = lib.optionals hasSecrets [ "sops-install-secrets.service" ];
  };
  services.keepalived = {
    enable = true;
    openFirewall = true;
    enableScriptSecurity = true;
    vrrpScripts.api-ready = {
      script = toString apiCheck;
      interval = 3;
      fall = 2;
      rise = 2;
      user = "root";
    };
    vrrpInstances.kubernetes-api = {
      interface = mgmtVlanIf;
      state = "BACKUP";
      virtualRouterId = 128;
      inherit (host) priority;
      unicastSrcIp = host.management;
      unicastPeers = peers;
      trackScripts = [ "api-ready" ];
      virtualIps = [
        {
          addr = "${cluster.apiVip}/${prefix}";
          dev = mgmtVlanIf;
        }
      ];
    };
  };
  services.journald.settings.Journal = {
    SystemMaxUse = "512M";
    SystemMaxFileSize = "64M";
    MaxRetentionSec = "7day";
  };
  services.fstrim.enable = true;
  systemd.tmpfiles.rules = [
    "d /var/lib/rook 0700 root root -"
    "d /etc/cni/net.d 0755 root root -"
    "d /opt/cni/bin 0755 root root -"
  ];
  environment.systemPackages = with pkgs; [
    ceph
    ethtool
    iproute2
    kubectl
    lvm2
    mdadm
    nftables
  ];
}
