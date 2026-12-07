#!/usr/bin/env bash
set -euo pipefail

# Cloud-init runs this once for a new disk. Existing installations are promoted
# from a tested loopback instance with the independent guest agent available.
directory=$(dirname "$(realpath "$0")")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
upstream=https://cdn.openbsd.org/pub/OpenBSD/OpenSSH
name=openssh-10.6p1.tar.gz
for file in "portable/$name" "portable/$name.asc" RELEASE_KEY.asc; do
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --retry 3 "$upstream/$file" -o "$work/${file##*/}"
done
install -dm0700 "$work/gnupg"
gpg --homedir "$work/gnupg" --batch --import "$work/RELEASE_KEY.asc"
gpg --homedir "$work/gnupg" --batch --status-fd 1 --verify "$work/$name.asc" "$work/$name" \
  > "$work/signature"
grep -q '^\[GNUPG:\] VALIDSIG 7168B983815A5EEF59A4ADFD2A3F414E736060BA ' "$work/signature"
"$directory/build-admin-ssh-native.sh" "$work/$name" "$work"
archive=$work/openssh-10.6p1-noble-amd64.tar.gz
read -r checksum _ < <(sha256sum "$archive")
"$directory/install-admin-ssh.sh" "$archive" "$checksum" "$directory/admin-ssh.pub"
systemctl mask --now ssh.socket ssh.service
systemctl enable --now infra-sshd-pq@0.0.0.0:22.service
