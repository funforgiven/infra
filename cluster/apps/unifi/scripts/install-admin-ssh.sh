#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 || $EUID != 0 ]]; then
  echo "Usage (root): $0 openssh-10.6p1-noble-amd64.tar.gz expected-sha256 operator.pub" >&2
  exit 2
fi
archive=$(realpath "$1")
[[ $2 =~ ^[0-9a-f]{64}$ ]]
printf '%s  %s\n' "$2" "$archive" | sha256sum -c -
key=$(realpath "$3")
test "$(wc -l < "$key")" -eq 1
[[ $(cut -d ' ' -f1 "$key") == ssh-mldsa44-ed25519 ]]

prefix=/opt/infra-openssh/10.6p1
config=/etc/infra-sshd-pq
staging=$(mktemp -d)
trap 'rm -rf -- "$staging"' EXIT
for file in bin/ssh-keygen sbin/sshd libexec/sshd-session libexec/sshd-auth share/LICENCE; do
  mode=0755
  [[ $file != share/LICENCE ]] || mode=0644
  # Extract only regular file contents and install through root-owned paths.
  tar -xzOf "$archive" "${prefix#/}/$file" > "$staging/file"
  install -Dm"$mode" "$staging/file" "$prefix/$file.new"
  mv -fT "$prefix/$file.new" "$prefix/$file"
done
"$prefix/bin/ssh-keygen" -lf "$key"
install -dm0755 "$config" /run/infra-sshd-pq-empty
if [[ ! -e $config/host_key ]]; then
  "$prefix/bin/ssh-keygen" -q -t mldsa44-ed25519 -N '' -C unifi-pq -f "$config/host_key"
fi
install -m0644 "$key" "$config/authorized_keys.new"
mv -fT "$config/authorized_keys.new" "$config/authorized_keys"
cat > "$config/sshd_config" <<'SSHD'
HostKey /etc/infra-sshd-pq/host_key
HostKeyAlgorithms ssh-mldsa44-ed25519
PubkeyAcceptedAlgorithms ssh-mldsa44-ed25519
KexAlgorithms mlkem768x25519-sha256
Ciphers chacha20-poly1305@openssh.com,aes256-gcm@openssh.com
AuthorizedKeysFile /etc/infra-sshd-pq/authorized_keys
AuthenticationMethods publickey
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
AllowUsers ubuntu
UsePAM yes
PidFile none
Subsystem sftp internal-sftp
SSHD
cat > /etc/systemd/system/infra-sshd-pq@.service <<'UNIT'
[Unit]
Description=UniFi operator OpenSSH on %I
After=network.target

[Service]
Type=simple
RuntimeDirectory=infra-sshd-pq-empty
RuntimeDirectoryMode=0755
RuntimeDirectoryPreserve=yes
ExecStartPre=/opt/infra-openssh/10.6p1/sbin/sshd -t -f /etc/infra-sshd-pq/sshd_config -o ListenAddress=%I
ExecStart=/opt/infra-openssh/10.6p1/sbin/sshd -D -e -f /etc/infra-sshd-pq/sshd_config -o ListenAddress=%I
KillMode=process
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
"$prefix/sbin/sshd" -t -f "$config/sshd_config" -o ListenAddress=127.0.0.1:22222
systemctl daemon-reload
systemctl enable 'infra-sshd-pq@127.0.0.1:22222.service'
systemctl restart 'infra-sshd-pq@127.0.0.1:22222.service'
systemctl is-active 'infra-sshd-pq@127.0.0.1:22222.service'
"$prefix/bin/ssh-keygen" -lf "$config/host_key.pub"
