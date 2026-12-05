#!/bin/bash
set -euo pipefail
directory=/usr/local/lib/mail
install -m0755 "$directory/mail-ssh-recovery" "$directory/ssh-recovery"
install -m0755 "$directory/mail-prepare-ssh" "$directory/prepare-ssh"
cat >/etc/systemd/system/mail-ssh-recovery.service <<'UNIT'
[Unit]
Description=Check IAM-authorized instance-specific SSH recovery requests
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/lib/mail/ssh-recovery
UNIT
cat >/etc/systemd/system/mail-ssh-recovery.timer <<'UNIT'
[Unit]
Description=Check the instance-specific emergency SSH request

[Timer]
OnBootSec=30s
OnUnitActiveSec=30s
AccuracySec=2s

[Install]
WantedBy=timers.target
UNIT
for listener in public stage; do
  name=mail-pq-sshd
  bind=0.0.0.0:22
  if [[ $listener == stage ]]; then
    name=mail-pq-sshd-stage
    bind=127.0.0.1:22222
  fi
  cat >"/etc/systemd/system/$name.service" <<UNIT
[Unit]
Description=GCE OS Login with hybrid SSH on $bind
After=network.target

[Service]
Type=notify
RuntimeDirectory=sshd
RuntimeDirectoryPreserve=yes
KillMode=process
ExecStartPre=/opt/mail-pq-ssh/current/usr/sbin/sshd -t -f /etc/mail-pq-ssh/config -o ListenAddress=$bind
ExecStart=/opt/mail-pq-ssh/current/usr/sbin/sshd -D -e -f /etc/mail-pq-ssh/config -o ListenAddress=$bind
Restart=on-failure
RestartSec=3
TimeoutStartSec=20

[Install]
WantedBy=multi-user.target
UNIT
done
systemctl daemon-reload
systemctl enable --now mail-ssh-recovery.timer
exec "$directory/prepare-ssh" "${1:-bootstrap}"
