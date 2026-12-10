{
  config,
  homelab,
  lib,
  pkgs,
  ...
}:
let
  inherit (builtins.fromJSON (builtins.readFile homelab.clusterInventoryFile)) hosts;
  hasSecrets = homelab.clusterSecretsDir != null;
  recoveryRecipientFlag =
    if homelab.recoveryAgePubFile != null then "-R ${homelab.recoveryAgePubFile}" else "";
  # Stagger uploads ten minutes apart from :30, highest VRRP priority first.
  order = lib.sort (a: b: hosts.${a}.priority > hosts.${b}.priority) (lib.attrNames hosts);
  minute = lib.mod (
    30 + 10 * lib.lists.findFirstIndex (host: host == config.networking.hostName) 0 order
  ) 60;
in
{
  sops.secrets = lib.mkIf hasSecrets {
    etcd-restic-password.key = "etcd_restic_password";
    etcd-backup-environment = {
      sopsFile = homelab.clusterSecretsDir + "/etcd-r2-backup.sops.yaml";
      key = "etcd_r2_backup_environment";
    };
  };
  services.restic.backups.homelab-etcd = {
    repository = "s3:https://${homelab.r2Endpoint}/${homelab.r2EtcdBucket}/nixos-etcd-v1";
    passwordFile =
      if hasSecrets then
        config.sops.secrets.etcd-restic-password.path
      else
        "/run/secrets/etcd-restic-password";
    environmentFile =
      if hasSecrets then
        config.sops.secrets.etcd-backup-environment.path
      else
        "/run/secrets/etcd-backup-environment";
    initialize = false;
    paths = [ "/var/lib/homelab-etcd-export/recovery.tar.age" ];
    extraBackupArgs = [
      "--host=${config.networking.hostName}"
      "--tag=homelab-etcd"
    ];
    pruneOpts = [
      "--keep-daily 14"
      "--keep-weekly 8"
      "--keep-monthly 12"
      "--keep-yearly 3"
      "--group-by host,tags"
    ];
    timerConfig = {
      OnCalendar = "*-*-* 00,06,12,18:${lib.fixedWidthNumber 2 minute}:00 UTC";
      Persistent = true;
      RandomizedDelaySec = "2m";
    };
    backupPrepareCommand = ''
      #!${pkgs.bash}/bin/bash
      set -euo pipefail
      umask 077
      latest=""
      latest_timestamp=0
      for snapshot in /var/lib/rancher/k3s/server/db/snapshots/homelab-*; do
        test -f "$snapshot" || continue
        timestamp=$(${pkgs.coreutils}/bin/stat -c %Y "$snapshot")
        if test "$timestamp" -gt "$latest_timestamp"; then
          latest="$snapshot"
          latest_timestamp="$timestamp"
        fi
      done
      test -n "$latest"
      age=$(($(${pkgs.coreutils}/bin/date +%s) - latest_timestamp))
      test "$age" -ge 0
      test "$age" -lt 28800
      stage=/var/lib/homelab-etcd-export
      ${pkgs.coreutils}/bin/install -d -m 0700 "$stage"
      # Only the recovery custodian
      # can open new exports, including the Flux identity in the etcd snapshot.
      ${pkgs.gnutar}/bin/tar -c -f - --dereference \
        --transform='s|^homelab-[^/]*$|snapshot.db|' \
        --transform='s|^age-pq.txt$|host-age-identity|' \
        -C /var/lib/rancher/k3s/server/db/snapshots/ "''${latest##*/}" \
        -C /var/lib/rancher/k3s/server token tls cred \
        -C /var/lib/sops-nix age-pq.txt \
        -C /etc/ssh ssh_host_ed25519_key ssh_host_mldsa44_ed25519_key \
        | ${pkgs.age}/bin/age ${recoveryRecipientFlag} > "$stage/recovery.tar.age.new"
      ${pkgs.coreutils}/bin/mv "$stage/recovery.tar.age.new" "$stage/recovery.tar.age"
    '';
    backupCleanupCommand = ''
      #!${pkgs.bash}/bin/bash
      set -euo pipefail
      ${pkgs.coreutils}/bin/rm -rf /var/lib/homelab-etcd-export
      if test "''${SERVICE_RESULT:-unknown}" = success; then
        directory=/var/lib/node_exporter/textfile
        ${pkgs.coreutils}/bin/install -d -m 0755 "$directory"
        printf 'homelab_etcd_backup_last_success_timestamp_seconds %s\n' "$(${pkgs.coreutils}/bin/date +%s)" > "$directory/etcd-backup.prom.tmp"
        ${pkgs.coreutils}/bin/chmod 0644 "$directory/etcd-backup.prom.tmp"
        ${pkgs.coreutils}/bin/mv "$directory/etcd-backup.prom.tmp" "$directory/etcd-backup.prom"
      fi
    '';
  };
  systemd.services.restic-backups-homelab-etcd = {
    after = [
      "k3s.service"
      "sops-install-secrets.service"
      "network-online.target"
    ];
    requires = lib.optionals hasSecrets [ "sops-install-secrets.service" ];
    serviceConfig.TimeoutStartSec = "2h";
  };
  systemd.tmpfiles.rules = [ "d /var/lib/node_exporter/textfile 0755 root root -" ];
}
