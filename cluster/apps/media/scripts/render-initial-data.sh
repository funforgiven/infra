#!/bin/sh
set -eu
umask 077

admin_password="$(cat /run/source/sftpgo-admin-password)"

case "$admin_password" in
  *[!A-Za-z0-9_-]*|"") exit 1 ;;
esac
test "${#admin_password}" -ge 32

mkdir -p \
  /srv/sftpgo/data/media/inbox \
  /srv/sftpgo/data/media/library \
  /srv/sftpgo/data/media/quarantine

{
  printf '{"users":[{'
  : "${MEDIA_OWNER_EMAIL:?MEDIA_OWNER_EMAIL is required}"
  printf '"status":1,"username":"%s",' "$MEDIA_OWNER_EMAIL"
  printf '"home_dir":"/srv/sftpgo/data/media/inbox",'
  printf '"uid":1000,"gid":1000,'
  printf '"permissions":{"/":["*"]},'
  printf '"filters":{"denied_protocols":["SSH","FTP","DAV"],'
  printf '"file_patterns":[{"path":"/","denied_patterns":[".sftpgo-upload*"],"deny_policy":1}],'
  printf '"web_client":["password-change-disabled","password-reset-disabled","api-key-auth-change-disabled","publickey-change-disabled","tls-cert-change-disabled"]}'
  printf '}],"admins":[{'
  printf '"status":1,"username":"admin",'
  printf '"password":"%s",' "$admin_password"
  printf '"permissions":["*"]'
  printf '}]}\n'
} > /run/rendered/initial-data.json
unset admin_password
