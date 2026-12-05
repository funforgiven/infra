#!/bin/bash
# Install the official Debian backport alongside the guest's stock OS Login server.
set -euo pipefail
umask 022
base=/opt/mail-pq-ssh
config=/etc/mail-pq-ssh
mode=${1:-bootstrap}
[[ $mode == bootstrap || $mode == stage ]]
exec 9>/run/lock/mail-pq-ssh.lock
flock -x 9
activate_public() {
  if [[ -e /var/lib/mail-ssh-recovery/stock-requested ]] || systemctl is-active --quiet mail-pq-sshd.service; then
    return 0
  fi
  if ! systemctl mask --now ssh.socket ssh.service || ! systemctl enable --now mail-pq-sshd.service; then
    /usr/local/lib/mail/ssh-recovery --restore
    return 1
  fi
}
if [[ $mode == bootstrap && -x $base/current/usr/sbin/sshd ]]; then
  systemctl enable --now mail-pq-sshd-stage.service
  activate_public
  exit 0
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work" "$base/.release-$$"' EXIT
chmod 0755 "$work"
printf '%s\n' 'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://deb.debian.org/debian trixie-backports main' > "$work/backports.list"
install -dm0755 "$work/lists/partial" "$base" "$config" /run/sshd
install -d -o _apt -m0755 "$work/packages"
opts=(-o "Dir::Etc::sourcelist=$work/backports.list" -o 'Dir::Etc::sourceparts=-' -o "Dir::State::lists=$work/lists")
apt-get -qq "${opts[@]}" update
cd "$work/packages"
apt-get -qq "${opts[@]}" download openssh-common/trixie-backports openssh-server/trixie-backports
for package in openssh-common openssh-server; do
  packages=("$package"_*.deb)
  [[ ${#packages[@]} == 1 ]]
  version=$(dpkg-deb -f "${packages[0]}" Version)
  dpkg --compare-versions "$version" ge '1:10.6p2-1~bpo13+1'
  if [[ $package == openssh-common ]]; then
    release=$version
  else
    [[ $version == "$release" ]]
  fi
  dpkg-deb -x "${packages[0]}" "$work/files"
done
release_dir="$base/$release"
if [[ ! -d $release_dir ]]; then
  mkdir "$base/.release-$$"
  for binary in usr/bin/ssh-keygen usr/sbin/sshd usr/lib/openssh/sshd-session usr/lib/openssh/sshd-auth; do
    install -Dm0755 "$work/files/$binary" "$base/.release-$$/$binary"
  done
  install -Dm0644 "$work/files/usr/share/doc/openssh-common/copyright" "$base/.release-$$/copyright"
  mv -T "$base/.release-$$" "$release_dir"
fi
if [[ ! -e $config/host_key ]]; then
  "$release_dir/usr/bin/ssh-keygen" -q -t mldsa44-ed25519 -N '' -C mail-gcp -f "$config/host_key"
fi
cat > "$work/sshd_config" <<CONFIG
HostKey $config/host_key
HostKeyAlgorithms ssh-mldsa44-ed25519
PubkeyAcceptedAlgorithms ssh-mldsa44-ed25519
AuthorizedKeysFile /dev/null
KexAlgorithms mlkem768x25519-sha256
Ciphers aes256-gcm@openssh.com,chacha20-poly1305@openssh.com
SshdSessionPath $release_dir/usr/lib/openssh/sshd-session
SshdAuthPath $release_dir/usr/lib/openssh/sshd-auth
PidFile none
Include /etc/ssh/sshd_config
CONFIG
"$release_dir/usr/sbin/sshd" -t -f "$work/sshd_config" -o ListenAddress=127.0.0.1:22222
"$release_dir/usr/sbin/sshd" -T -f "$work/sshd_config" -o ListenAddress=127.0.0.1:22222 > "$work/effective"
grep -Fxiq 'AuthorizedKeysCommand /usr/bin/google_authorized_keys' "$work/effective"
grep -Fxiq 'AuthorizedKeysFile /dev/null' "$work/effective"
grep -Fxiq 'UsePAM yes' "$work/effective"
install -m0644 "$work/sshd_config" "$config/config.new"
mv -Tf "$config/config.new" "$config/config"
ln -s "$release_dir" "$base/.current-$$"
mv -Tf "$base/.current-$$" "$base/current"
systemctl enable mail-pq-sshd-stage.service
systemctl restart mail-pq-sshd-stage.service
if [[ $mode == bootstrap ]]; then
  activate_public
fi
