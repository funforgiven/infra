#!/bin/bash
# The instance-metadata writer can request a stock SSH restore or a status
# check. Every command and path is fixed; request values are never evaluated.
set -euo pipefail
umask 077
state=/var/lib/mail-ssh-recovery
install -dm0700 "$state"
if [[ ${1:-} == --restore ]]; then
  action=restore
  nonce=local-timer
elif [[ $# == 0 ]]; then
  request=$(curl -q --noproxy '*' --fail --silent --max-time 4 \
    -H 'Metadata-Flavor: Google' \
    http://metadata.google.internal/computeMetadata/v1/instance/attributes/mail-ssh-recovery-request) || exit 0
  [[ $request =~ ^(verify|restore)-([a-f0-9]{32})$ ]] || exit 0
  action=${BASH_REMATCH[1]}
  nonce=${BASH_REMATCH[2]}
  [[ ! -f $state/last || $(<"$state/last") != "$request" ]] || exit 0
else
  exit 2
fi
install -dm0755 /run/sshd
/usr/sbin/sshd -t
if [[ $action == restore ]]; then
  touch "$state/stock-requested"
  if [[ -e /etc/systemd/system/mail-pq-sshd.service ]]; then
    systemctl disable --now mail-pq-sshd.service
  fi
  systemctl unmask ssh.service
  systemctl enable --now ssh.service
  systemctl is-active --quiet ssh.service
fi
boot=$(</proc/sys/kernel/random/boot_id)
printf 'MAIL_SSH_RECOVERY %s %s OK %s\n' "$nonce" "$action" "$boot" > /dev/ttyS0
if [[ -s /etc/mail-pq-ssh/host_key.pub ]]; then
  read -r algorithm pub _ < /etc/mail-pq-ssh/host_key.pub
  [[ $algorithm == ssh-mldsa44-ed25519 ]]
  printf 'MAIL_SSH_PUBLIC %s %s %s\n' "$nonce" "$algorithm" "$pub" > /dev/ttyS0
fi
if [[ $# == 0 ]]; then
  printf '%s\n' "$request" > "$state/last.new"
  mv -fT "$state/last.new" "$state/last"
fi
