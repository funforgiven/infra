#!/usr/bin/env bash
set -euo pipefail
digest=a9dc9565dffe8640f64d863cd29a32bc4a3dbdec0566a7fc44c5d6ee767d5f39
archive=$(realpath "$1")
output=$(realpath "$2")
printf '%s  %s\n' "$digest" "$archive" | sha256sum -c -
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
tar -xzf "$archive"
cd openssh-10.6p1
./configure --prefix=/opt/infra-openssh/10.6p1 --sysconfdir=/etc/ssh \
  --with-pam --with-selinux --with-privsep-user=sshd \
  --with-privsep-path=/run/infra-sshd-pq-empty --with-pid-dir=/run
make -j3 sshd sshd-auth sshd-session ssh-keygen
root=$work/package/opt/infra-openssh/10.6p1
install -Dm0755 -s sshd "$root/sbin/sshd"
install -Dm0755 -s ssh-keygen "$root/bin/ssh-keygen"
install -Dm0755 -s sshd-auth "$root/libexec/sshd-auth"
install -Dm0755 -s sshd-session "$root/libexec/sshd-session"
install -Dm0644 LICENCE "$root/share/LICENCE"
"$root/sbin/sshd" -V
tar --sort=name --owner=0 --group=0 --mtime=@0 -C "$work/package" -czf "$output/openssh-10.6p1-noble-amd64.tar.gz" opt/infra-openssh/10.6p1
