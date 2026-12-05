_:
let
  namespace = "qbittorrent";
  interface = "airvpn";
  port = 34593;
  socket = "/run/qbittorrent-airvpn.sock";
in
{
  # The upstream desktop and MIME entries both invoke qbittorrent via PATH.
  home.gui =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    lib.mkIf (config.dendritic.hostName == "parmigiano") {
      home.packages = [
        (lib.hiPrio (
          pkgs.writeShellScriptBin "qbittorrent" ''
            exec ${pkgs.s6}/bin/s6-sudo ${socket} "$PWD" "$@"
          ''
        ))
      ];
    };

  nixos.modules.qbittorrent-airvpn =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      user = config.dendritic.primaryUser.username;
      nsUnit = "qbittorrent-netns.service";
      secretFile = ../../secrets/airvpn.yaml;
      dns = pkgs.writeText "airvpn-resolv.conf" ''
        nameserver 10.128.0.1
        nameserver fd7d:76ee:e68f:a993::1
      '';
      firewall = pkgs.writeText "qbittorrent.nft" ''
        table inet qbittorrent {
          chain input {
            type filter hook input priority filter; policy drop;
            iifname "lo" accept
            ct state established,related accept
            meta l4proto { icmp, ipv6-icmp } accept
            iifname "${interface}" tcp dport ${toString port} accept
            iifname "${interface}" udp dport ${toString port} accept
          }
        }
      '';
      start = pkgs.writeShellScript "start-qbittorrent" ''
        cd -- "$1" || exit 1
        shift
        exec ${lib.getExe pkgs.qbittorrent} --torrenting-port=${toString port} "$@"
      '';
    in
    {
      sops.secrets.airvpn-private-key = {
        sopsFile = secretFile;
        key = "private_key";
        restartUnits = [ "wireguard-${interface}.service" ];
      };
      sops.secrets.airvpn-preshared-key = {
        sopsFile = secretFile;
        key = "preshared_key";
        restartUnits = [ "wireguard-${interface}-peer-toliman.service" ];
      };

      systemd.services.qbittorrent-netns = {
        description = "Network namespace for qBittorrent";
        path = [
          pkgs.iproute2
          pkgs.nftables
        ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
        };
        script = ''
          ip netns add ${namespace}
          ip netns exec ${namespace} nft -f ${firewall}
          ip -n ${namespace} link set lo up
        '';
        postStop = "ip netns delete ${namespace}";
      };
      systemd.services."wireguard-${interface}" = {
        requires = [ nsUnit ];
        after = [ nsUnit ];
      };
      systemd.services."wireguard-${interface}-peer-toliman".preStart = ''
        psk="$(< ${config.sops.secrets.airvpn-preshared-key.path})"
        [[ "$psk" =~ ^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$ && ! "$psk" =~ ^A{43}=$ ]]
      '';
      networking.wireguard.interfaces.${interface} = {
        interfaceNamespace = namespace;
        ips = [
          "10.132.108.61/32"
          "fd7d:76ee:e68f:a993:33e7:b2cb:48a7:4cd2/128"
        ];
        mtu = 1320;
        privateKeyFile = config.sops.secrets.airvpn-private-key.path;
        peers = [
          {
            name = "toliman";
            publicKey = "PyLCXAQT8KkM4T+dUsOQfn+Ub3pGxfGlxkIApuig+hk=";
            presharedKeyFile = config.sops.secrets.airvpn-preshared-key.path;
            endpoint = "86.106.84.148:1637";
            allowedIPs = [
              "0.0.0.0/0"
              "::/0"
            ];
            persistentKeepalive = 15;
          }
        ];
      };

      # systemd opens the socket on the host and starts the GUI as its owner
      # inside the namespace. File paths, magnet links and CLI options survive.
      systemd.sockets.qbittorrent-airvpn = {
        wantedBy = [ "sockets.target" ];
        socketConfig = {
          ListenStream = socket;
          Accept = true;
          SocketUser = user;
          SocketMode = "0600";
        };
      };
      systemd.services."qbittorrent-airvpn@" = {
        requires = [ nsUnit ];
        after = [ nsUnit ];
        environment = lib.genAttrs [
          "DBUS_SESSION_BUS_ADDRESS"
          "DISPLAY"
          "LANG"
          "QT_QPA_PLATFORM"
          "QT_QPA_PLATFORMTHEME"
          "WAYLAND_DISPLAY"
          "XAUTHORITY"
          "XDG_CONFIG_DIRS"
          "XDG_CURRENT_DESKTOP"
          "XDG_DATA_DIRS"
          "XDG_RUNTIME_DIR"
          "XDG_SESSION_TYPE"
        ] (_: "");
        serviceConfig = {
          User = user;
          NetworkNamespacePath = "/run/netns/${namespace}";
          BindReadOnlyPaths = [ "${dns}:/etc/resolv.conf" ];
          InaccessiblePaths = [
            "-/run/nscd"
            "-/run/systemd/resolve/io.systemd.Resolve"
          ];
          StandardInput = "socket";
          StandardOutput = "socket";
          StandardError = "journal";
          ExecStart = "${pkgs.s6}/bin/s6-sudod ${start}";
          NoNewPrivileges = true;
        };
      };
    };
}
