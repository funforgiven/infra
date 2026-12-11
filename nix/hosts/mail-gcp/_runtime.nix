{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.services.mailGcp;
  mailPkgs = import ./_packages.nix { inherit pkgs; };

  metadataLoader = pkgs.writeShellApplication {
    name = "mail-metadata-load";
    runtimeInputs = [
      pkgs.coreutils
      pkgs.curl
    ];
    text = ''
      set -euo pipefail
      umask 022
      base="${cfg.metadataBaseUrl}/computeMetadata/v1/instance/attributes"
      fetch() {
        curl -fsS --retry 5 --retry-delay 2 --max-time 10 \
          -H 'Metadata-Flavor: Google' "$base/$1"
      }
      tmp=$(mktemp /run/mail-runtime.env.XXXXXX)
      trap 'rm -f "$tmp"' EXIT
      {
        printf 'MAIL_GCP_PROJECT=%s\n' "$(fetch mail-project)"
        printf 'MAIL_DOMAIN=%s\n' "$(fetch mail-domain)"
        printf 'MAIL_OWNER=%s\n' "$(fetch mail-owner)"
        printf 'MAIL_SQL_INSTANCE=%s\n' "$(fetch mail-sql)"
        printf 'MAIL_DB_USER=%s\n' "$(fetch mail-db-user)"
        printf 'MAIL_BLOB_BUCKET=%s\n' "$(fetch mail-bucket)"
        printf 'MAIL_RUNTIME=%s\n' "$(fetch mail-runtime)"
        printf 'MAIL_MONITOR=%s\n' "$(fetch mail-monitor)"
      } > "$tmp"
      chmod 0644 "$tmp"
      mv -f "$tmp" /run/mail-runtime.env
    '';
  };

  sshAnnounce = pkgs.writeShellApplication {
    name = "mail-ssh-announce";
    runtimeInputs = [
      pkgs.coreutils
      pkgs.openssh
    ];
    text = ''
      set -euo pipefail
      pub="/etc/ssh/ssh_host_mldsa44_ed25519_key.pub"
      if [ ! -s "$pub" ]; then
        ssh-keygen -q -t mldsa44-ed25519 -N "" -C mail-gcp -f /etc/ssh/ssh_host_mldsa44_ed25519_key
      fi
      read -r algorithm key _ < "$pub"
      test "$algorithm" = "ssh-mldsa44-ed25519"
      boot=$(cat /proc/sys/kernel/random/boot_id)
      printf 'MAIL_SSH_PUBLIC boot %s %s %s\n' "$algorithm" "$key" "$boot" >> "${cfg.serialConsole}"
    '';
  };

  sshRecovery = pkgs.writeShellApplication {
    name = "mail-ssh-recovery";
    runtimeInputs = [
      pkgs.coreutils
      pkgs.curl
      pkgs.openssh
      pkgs.systemd
    ];
    text = ''
      set -euo pipefail
      umask 077
      state=/var/lib/mail-ssh-recovery
      install -dm0700 "$state"
      if [ "''${1:-}" = "--restore" ]; then
        action=restore
        nonce=local-manual
      elif [ "$#" -eq 0 ]; then
        request=$(curl -q --noproxy '*' --fail --silent --max-time 4 \
          -H 'Metadata-Flavor: Google' \
          "${cfg.metadataBaseUrl}/computeMetadata/v1/instance/attributes/mail-ssh-recovery-request") || exit 0
        if [[ ! $request =~ ^(verify|restore)-([a-f0-9]{32})$ ]]; then
          exit 0
        fi
        action="''${BASH_REMATCH[1]}"
        nonce="''${BASH_REMATCH[2]}"
        if [ -f "$state/last" ] && [ "$(cat "$state/last")" = "$request" ]; then
          exit 0
        fi
      else
        exit 2
      fi

      install -dm0755 /run/sshd
      if [ ! -f /etc/ssh/ssh_host_ed25519_key ]; then
        ssh-keygen -q -t ed25519 -N "" -f /etc/ssh/ssh_host_ed25519_key
      fi
      sshd -t
      sshd -t -f ${stockSshdConfig}
      if [ "$action" = "restore" ]; then
        touch "$state/stock-requested"
        systemctl stop sshd.service || true
        systemctl start mail-stock-sshd.service
        systemctl is-active --quiet mail-stock-sshd.service
      fi

      boot=$(cat /proc/sys/kernel/random/boot_id)
      printf 'MAIL_SSH_RECOVERY %s %s OK %s\n' "$nonce" "$action" "$boot" >> "${cfg.serialConsole}"
      if [ -s /etc/ssh/ssh_host_mldsa44_ed25519_key.pub ]; then
        read -r algorithm key _ < /etc/ssh/ssh_host_mldsa44_ed25519_key.pub
        if [ "$algorithm" = "ssh-mldsa44-ed25519" ]; then
          printf 'MAIL_SSH_PUBLIC %s %s %s\n' "$nonce" "$algorithm" "$key" >> "${cfg.serialConsole}"
        fi
      fi
      if [ "$#" -eq 0 ]; then
        printf '%s\n' "$request" > "$state/last.new"
        mv -fT "$state/last.new" "$state/last"
      fi
    '';
  };

  stockSshdConfig = pkgs.writeText "mail-stock-sshd.conf" ''
    Port 22
    HostKey /etc/ssh/ssh_host_ed25519_key
    PermitRootLogin no
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    UsePAM yes
    AuthorizedKeysFile /dev/null
    AuthorizedKeysCommand /etc/ssh/authorized_keys_command_google_oslogin %u
    AuthorizedKeysCommandUser root
  '';

  waitForSqlAndConfigure = pkgs.writeShellApplication {
    name = "mail-stalwart-prestart";
    runtimeInputs = [
      pkgs.coreutils
      mailPkgs.mailConfigure
    ];
    text = ''
      set -euo pipefail
      for _ in $(seq 1 30); do
        if (exec 3<>/dev/tcp/127.0.0.1/5432) 2>/dev/null; then
          exec 3>&-
          break
        fi
        sleep 1
      done
      exec mail-configure registry
    '';
  };

  runtimeCondition = pkgs.writeShellScript "mail-runtime-condition" ''
    test "''${MAIL_RUNTIME:-}" = "true"
  '';

  opsCondition = pkgs.writeShellScript "mail-ops-condition" ''
    test "''${MAIL_RUNTIME:-}" = "true" || exit 1
    if [ "$1" = "canary" ]; then
      test "''${MAIL_MONITOR:-}" = "true" || exit 1
    fi
  '';

  mkOpTimer = action: calendar: delay: {
    description = "Run Stalwart mail ${action} operation";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      Unit = "mail-operations@${action}.service";
      OnCalendar = calendar;
      OnActiveSec = delay;
      RandomizedDelaySec = "30s";
      Persistent = true;
    };
  };
in
{
  options.services.mailGcp = {
    enable = lib.mkEnableOption "Immutable NixOS GCP Stalwart mail runtime";

    enableSwap = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Provision a 2 GiB swapfile for e2-micro memory headroom during backups.";
    };

    metadataBaseUrl = lib.mkOption {
      type = lib.types.singleLineStr;
      default = "http://metadata.google.internal";
      description = "GCE metadata server base URL (overridable in NixOS VM tests).";
    };

    serialConsole = lib.mkOption {
      type = lib.types.singleLineStr;
      default = "/dev/ttyS0";
      description = "Serial console device receiving SSH host-key and recovery receipts.";
    };
  };

  config = lib.mkIf cfg.enable {
    time.timeZone = lib.mkDefault "UTC";

    swapDevices = lib.mkIf cfg.enableSwap [
      {
        device = "/var/lib/swapfile";
        size = 2048;
      }
    ];

    security.googleOsLogin.enable = lib.mkDefault true;

    services.openssh = {
      enable = true;
      hostKeys = [
        {
          path = "/etc/ssh/ssh_host_mldsa44_ed25519_key";
          type = "mldsa44-ed25519";
        }
      ];
      settings = {
        PermitRootLogin = lib.mkForce "no";
        PasswordAuthentication = lib.mkForce false;
        KbdInteractiveAuthentication = lib.mkForce false;
        AuthorizedKeysFile = lib.mkForce "/dev/null";
        KexAlgorithms = [ "mlkem768x25519-sha256" ];
        HostKeyAlgorithms = "ssh-mldsa44-ed25519";
        PubkeyAcceptedAlgorithms = "ssh-mldsa44-ed25519";
        Ciphers = [
          "aes256-gcm@openssh.com"
          "chacha20-poly1305@openssh.com"
        ];
      };
    };

    users.groups.stalwart = { };
    users.users.stalwart = {
      isSystemUser = true;
      group = "stalwart";
      home = "/var/lib/stalwart";
      createHome = true;
    };

    systemd.tmpfiles.rules = [
      "d /var/lib/stalwart 0700 stalwart stalwart -"
      "d /var/lib/mail-operations 0700 root root -"
      "d /var/lib/mail-ssh-recovery 0700 root root -"
    ];

    services.journald.settings.Journal = {
      SystemMaxUse = "256M";
      SystemMaxFileSize = "32M";
      MaxRetentionSec = "14day";
    };

    environment.systemPackages = [
      pkgs.curl
      pkgs.postgresql_17
      pkgs.restic
      mailPkgs.cloudSqlProxy
      mailPkgs.mailConfigure
      mailPkgs.mailOperations
      mailPkgs.stalwart
      mailPkgs.stalwartCli
      mailPkgs.vandelay
      sshRecovery
    ];

    systemd.services = {
      mkswap-var-lib-swapfile = lib.mkIf cfg.enableSwap {
        after = [
          "growpart.service"
          "systemd-growfs-root.service"
        ];
        wants = [
          "growpart.service"
          "systemd-growfs-root.service"
        ];
      };

      mail-ssh-announce = {
        description = "Announce post-quantum SSH host key on GCE serial console";
        wantedBy = [ "multi-user.target" ];
        after = [
          "sshd-keygen.service"
          "sshd.service"
        ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = "${sshAnnounce}/bin/mail-ssh-announce";
        };
      };

      sshd.unitConfig.ConditionPathExists = "!/var/lib/mail-ssh-recovery/stock-requested";

      mail-stock-sshd = {
        description = "Emergency stock OpenSSH fallback with GCE OS Login";
        wantedBy = [ "multi-user.target" ];
        after = [ "network.target" ];
        unitConfig.ConditionPathExists = "/var/lib/mail-ssh-recovery/stock-requested";
        path = [ pkgs.openssh ];
        serviceConfig = {
          Type = "simple";
          RuntimeDirectory = "sshd";
          RuntimeDirectoryPreserve = "yes";
          ExecStartPre = pkgs.writeShellScript "mail-stock-sshd-pre" ''
            set -euo pipefail
            if [ ! -f /etc/ssh/ssh_host_ed25519_key ]; then
              ${pkgs.openssh}/bin/ssh-keygen -q -t ed25519 -N "" -f /etc/ssh/ssh_host_ed25519_key
            fi
            exec ${pkgs.openssh}/bin/sshd -t -f ${stockSshdConfig}
          '';
          ExecStart = "${pkgs.openssh}/bin/sshd -D -e -f ${stockSshdConfig}";
          Restart = "on-failure";
          RestartSec = 3;
        };
      };

      mail-ssh-recovery = {
        description = "Check IAM-authorized instance-specific SSH recovery requests";
        after = [ "network-online.target" ];
        wants = [ "network-online.target" ];
        serviceConfig = {
          Type = "oneshot";
          ExecStart = "${sshRecovery}/bin/mail-ssh-recovery";
        };
      };

      mail-metadata = {
        description = "Load non-secret mail runtime parameters from GCE instance metadata";
        wantedBy = [ "multi-user.target" ];
        after = [ "network-online.target" ];
        wants = [ "network-online.target" ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = "${metadataLoader}/bin/mail-metadata-load";
        };
      };

      mail-sql = {
        description = "Cloud SQL Auth Proxy for Stalwart PostgreSQL registry";
        wantedBy = [ "multi-user.target" ];
        after = [
          "network-online.target"
          "mail-metadata.service"
        ];
        requires = [ "mail-metadata.service" ];
        wants = [ "network-online.target" ];
        serviceConfig = {
          DynamicUser = true;
          EnvironmentFile = "/run/mail-runtime.env";
          ExecStart = "${mailPkgs.cloudSqlProxy}/bin/cloud-sql-proxy --private-ip --auto-iam-authn --address=127.0.0.1 --port=5432 $MAIL_SQL_INSTANCE";
          Restart = "always";
          RestartSec = 5;
          NoNewPrivileges = true;
        };
      };

      mail-secrets = {
        description = "Fetch Stalwart runtime credentials from Google Secret Manager";
        wantedBy = [ "multi-user.target" ];
        after = [
          "network-online.target"
          "mail-metadata.service"
        ];
        requires = [ "mail-metadata.service" ];
        wants = [ "network-online.target" ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          EnvironmentFile = "/run/mail-runtime.env";
          ExecCondition = "${runtimeCondition}";
          ExecStart = "${mailPkgs.mailConfigure}/bin/mail-configure secrets";
          UMask = "0077";
        };
      };

      stalwart = {
        description = "Stalwart Mail Server";
        wantedBy = [ "multi-user.target" ];
        after = [
          "network-online.target"
          "mail-metadata.service"
          "mail-sql.service"
          "mail-secrets.service"
        ];
        requires = [
          "mail-metadata.service"
          "mail-sql.service"
          "mail-secrets.service"
        ];
        wants = [ "network-online.target" ];
        unitConfig.StartLimitIntervalSec = 0;
        serviceConfig = {
          User = "stalwart";
          Group = "stalwart";
          EnvironmentFile = "/run/mail-runtime.env";
          WorkingDirectory = "/var/lib/stalwart";
          ExecCondition = "${runtimeCondition}";
          ExecStartPre = "${waitForSqlAndConfigure}/bin/mail-stalwart-prestart";
          ExecStart = "${mailPkgs.stalwart}/bin/stalwart --config /var/lib/stalwart/config.json";
          AmbientCapabilities = [ "CAP_NET_BIND_SERVICE" ];
          CapabilityBoundingSet = [ "CAP_NET_BIND_SERVICE" ];
          NoNewPrivileges = true;
          ProtectSystem = "strict";
          ReadWritePaths = [ "/var/lib/stalwart" ];
          PrivateTmp = true;
          UMask = "0077";
          TimeoutStartSec = "4min";
          Restart = "always";
          RestartSec = 15;
        };
      };

      "mail-operations@" = {
        description = "Stalwart mail maintenance operation (%i)";
        after = [
          "mail-metadata.service"
          "stalwart.service"
        ];
        requires = [ "mail-metadata.service" ];
        serviceConfig = {
          Type = "oneshot";
          EnvironmentFile = "/run/mail-runtime.env";
          Environment = [ "XDG_CACHE_HOME=/var/lib/mail-operations/cache" ];
          ExecCondition = "${opsCondition} %i";
          ExecStart = "${mailPkgs.mailOperations}/bin/mail-operations %i";
          UMask = "0077";
          PrivateTmp = true;
          NoNewPrivileges = true;
          TimeoutStartSec = "2h";
        };
      };
    };

    systemd.timers = {
      mail-ssh-recovery = {
        description = "Poll instance-specific emergency SSH recovery metadata";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          OnBootSec = "30s";
          OnUnitActiveSec = "30s";
          AccuracySec = "2s";
        };
      };
      mail-backup = mkOpTimer "backup" "*-*-* 02:10:00 UTC" "6min";
      mail-restore-check = mkOpTimer "restore-check" "Sun *-*-* 04:10:00 UTC" "12min";
      mail-canary = mkOpTimer "canary" "*:07,37" "4min";
      mail-health = mkOpTimer "health" "*:0/5" "2min";
    };
  };
}
