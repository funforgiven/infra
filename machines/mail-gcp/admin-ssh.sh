#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# -gt 1 ]]; then
  echo "Usage: $0 ['remote command']" >&2
  exit 2
fi
project="${GCP_MAIL_PROJECT:?set GCP_MAIL_PROJECT}"
zone=europe-west1-b
instance=stalwart
directory=$(dirname "$(realpath "$0")")
known_hosts="${MAIL_SSH_KNOWN_HOSTS:-$directory/ssh-known-hosts}"
instance_id=$(gcloud compute instances describe "$instance" --project="$project" --zone="$zone" --format='value(id)')
[[ $instance_id =~ ^[0-9]+$ ]]
account=$(gcloud compute os-login describe-profile --project="$project" \
  --flatten=posixAccounts --format='value(posixAccounts.accountId,posixAccounts.operatingSystemType,posixAccounts.username)' |
  awk -v project="$project" '$1 == project && $2 == "LINUX" {print $3}')
[[ $account =~ ^[a-z_][a-z0-9_.-]*$ ]]
work=$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/mail-oslogin.XXXXXXXX")
cleanup() {
  if [[ -e $work/enrolled ]]; then
    gcloud compute os-login ssh-keys remove --project="$project" --key-file="$work/key.pub" --quiet --format=none ||
      echo "Could not revoke the temporary OS Login key early; it expires after ten minutes." >&2
  fi
  rm -rf -- "$work"
}
trap cleanup EXIT
ssh-keygen -q -t mldsa44-ed25519 -N '' -C mail-oslogin-ephemeral -f "$work/key"
cat > "$work/ssh_config" <<CONFIG
Host *
    HostKeyAlias compute.$instance_id
    UserKnownHostsFile "$known_hosts"
    GlobalKnownHostsFile /dev/null
    StrictHostKeyChecking yes
    UpdateHostKeys no
    IdentityFile "$work/key"
    IdentitiesOnly yes
    IdentityAgent none
    BatchMode yes
    KexAlgorithms mlkem768x25519-sha256
    HostKeyAlgorithms ssh-mldsa44-ed25519
    PubkeyAcceptedAlgorithms ssh-mldsa44-ed25519
    Ciphers aes256-gcm@openssh.com,chacha20-poly1305@openssh.com
    ProxyCommand gcloud compute start-iap-tunnel $instance 22 --listen-on-stdin --project=$project --zone=$zone --quiet
CONFIG
gcloud compute os-login ssh-keys add --project="$project" --key-file="$work/key.pub" --ttl=10m --quiet --format=none
touch "$work/enrolled"
args=()
if [[ $# == 1 ]]; then
  args+=(--command="$1")
fi
SHELL=/bin/sh gcloud compute ssh "$account@$instance" --project="$project" --zone="$zone" --plain \
  --ssh-key-file="$work/key" --ssh-key-expire-after=10m --ssh-flag="-F$work/ssh_config" "${args[@]}"
