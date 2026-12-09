# shellcheck shell=bash
set -euo pipefail
umask 077

usage() {
  cat <<'EOF'
Usage: enroll-service-host-secrets SSH_TARGET PROFILE

Install one SOPS-backed secret profile on a service host over SSH.

Profiles:
  unifi-backup   UniFi Restic repository
  unifi-poller   UniFi local read-only monitoring account
EOF
}

if [[ "$#" -eq 1 && "$1" == "--help" ]]; then
  usage
  exit 0
fi

if [[ "$#" -ne 2 ]]; then
  usage >&2
  exit 64
fi

readonly ssh_target="$1"
readonly profile="$2"
ssh_options=(-o BatchMode=yes -o StrictHostKeyChecking=yes
  -o 'KexAlgorithms=mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com')
if [[ -n "${SERVICE_HOST_SSH_IDENTITY_FILE:-}" ]]; then
  ssh_options+=(-i "$SERVICE_HOST_SSH_IDENTITY_FILE" -o IdentitiesOnly=yes -o IdentityAgent=none)
fi
if [[ -n "${SERVICE_HOST_SSH_KNOWN_HOSTS_FILE:-}" ]]; then
  ssh_options+=(-o "UserKnownHostsFile=$SERVICE_HOST_SSH_KNOWN_HOSTS_FILE")
fi
repository_root="$(git rev-parse --show-toplevel)"
readonly repository_root

if [[ "$ssh_target" == -* || ! "$ssh_target" =~ ^[A-Za-z0-9_.@:-]+$ ]]; then
  echo 'SSH_TARGET contains unsupported characters.' >&2
  exit 64
fi

read_sops_value() {
  local variable="$1"
  local key="$2"
  local pattern="$3"
  local minimum="$4"
  local maximum="$5"
  local relative_secret_file
  local value

  relative_secret_file="$(
    runtime-contract \
      --repository-root "$repository_root" \
      managed-key-file "$key"
  )"
  value="$(
    sops-credential --repository-root "$repository_root" \
      read "$relative_secret_file" "$key"
  )"
  if [[ "${#value}" -lt "$minimum" ]] ||
    [[ "${#value}" -gt "$maximum" ]] ||
    [[ ! "$value" =~ $pattern ]]; then
    unset value
    echo "$key in $relative_secret_file is missing or invalid." >&2
    exit 1
  fi
  printf -v "$variable" '%s' "$value"
  unset value
}

prepare_directory() {
  # The client-side value is selected only from constant paths below.
  # shellcheck disable=SC2029
  ssh "${ssh_options[@]}" "$ssh_target" "sudo install -d -o root -g root -m 0700 '$1'"
}

install_stream() {
  local destination="$1"
  # The destination is a constant allow-listed path; bytes cross only stdin.
  # shellcheck disable=SC2029
  ssh "${ssh_options[@]}" "$ssh_target" \
    "sudo install -o root -g root -m 0400 /dev/stdin '$destination'"
}

enroll_backup() {
  local prefix="$1"
  local password_key="$2"
  local key_id_key="$3"
  local application_key_key="$4"
  local restic_password
  local application_key_id
  local application_key

  read_sops_value restic_password "$password_key" '^[A-Za-z0-9]+$' 64 64
  read_sops_value application_key_id "$key_id_key" '^[A-Za-z0-9]+$' 12 64
  read_sops_value application_key "$application_key_key" \
    '^[A-Za-z0-9/+_-]+={0,2}$' 20 128
  prepare_directory /var/lib/backup-bootstrap
  local contract_file="$repository_root/ops/contracts/backup-destination.yaml"
  local b2_bucket=""
  local b2_endpoint=""
  local b2_region=""
  local line
  while IFS= read -r line; do
    case "$line" in
      '  name: '*) b2_bucket="${line#  name: }" ;;
      '  s3Endpoint: '*) b2_endpoint="${line#  s3Endpoint: }" ;;
      '  region: '*) b2_region="${line#  region: }" ;;
    esac
  done < "$contract_file"
  test -n "$b2_bucket" && test -n "$b2_endpoint" && test -n "$b2_region"
  printf 's3:%s/%s/%s' "$b2_endpoint" "$b2_bucket" "$prefix" \
    | install_stream /var/lib/backup-bootstrap/repository
  printf '%s' "$restic_password" | \
    install_stream /var/lib/backup-bootstrap/password
  {
    printf 'AWS_ACCESS_KEY_ID=%s\n' "$application_key_id"
    printf 'AWS_SECRET_ACCESS_KEY=%s\n' "$application_key"
    printf 'AWS_DEFAULT_REGION=%s\n' "$b2_region"
  } | install_stream /var/lib/backup-bootstrap/environment
  unset restic_password application_key_id application_key
}

case "$profile" in
  unifi-poller)
    poller_user=
    poller_password=
    read_sops_value poller_user UNIFI_POLLER_USERNAME '^[A-Za-z0-9_.@-]+$' 1 128
    read_sops_value poller_password UNIFI_POLLER_PASSWORD '^[A-Za-z0-9_+=/@.-]+$' 24 128
    prepare_directory /var/lib/unifi-poller
    {
      printf 'UP_UNIFI_DEFAULT_USER=%s\n' "$poller_user"
      printf 'UP_UNIFI_DEFAULT_PASS=%s\n' "$poller_password"
    } | install_stream /var/lib/unifi-poller/environment
    unset poller_user poller_password
    ssh "${ssh_options[@]}" "$ssh_target" 'sudo systemctl restart unifi-poller'
    ;;
  unifi-backup)
    enroll_backup services/hosts/unifi/v2 UNIFI_BACKUP_RESTIC_PASSWORD \
      UNIFI_BACKUP_B2_APPLICATION_KEY_ID UNIFI_BACKUP_B2_APPLICATION_KEY
    ;;
  *)
    echo "Unknown host enrollment profile: $profile" >&2
    exit 64
    ;;
esac

printf '%s\n' \
  "Enrolled '$profile' on '$ssh_target' through SSH standard input." \
  'Plaintext existed only in memory and the destination root-only runtime files.'
