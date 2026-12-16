#!/bin/sh
# rclone has exited. Only the read-only download, no credentials, is mounted.
set -eu
umask 077
exec 2>/dev/null
export PATH="/usr/lib/postgresql/18/bin:$PATH" PGUSER=postgres PGHOST=/tmp PGDATA=/tmp/pg TZ=UTC
check() { test "$(psql -XAtwq -v ON_ERROR_STOP=1 -d "$1" -c "$2")" = t; }

echo "Checking Barman base"
set -- /archive/base/*
test "$#" = 1
cd "$1"
set -- data*.tar*
test "$#" = 1
grep -qx 'status=DONE' backup.info
end=$(date -d "$(sed -n 's/^end_time=//p' backup.info)" +%s)
now=$(date +%s)
test "$end" -gt "$((now-7200))"
test "$end" -lt "$((now-900))"
tar -tvzf data.tar.gz > /tmp/files
test "$(grep -cv '^[-d]' /tmp/files)" = 0
mkdir "$PGDATA"
tar -xzf data.tar.gz -C "$PGDATA" --no-same-owner --no-same-permissions --exclude='*.conf' --exclude='*.signal'
cd "$PGDATA"
test "$(cat PG_VERSION)" = 18
test -s backup_label
printf 'local all postgres peer\n' > pg_hba.conf
: > pg_ident.conf
: > postgresql.auto.conf
cp /checks/postgresql.conf .
touch recovery.signal

# pg_ctl may return while replay is in progress. With hot_standby off,
# PostgreSQL accepts a connection only after reaching the specified target.
target=$(date -u -d "@$((now-480))" '+%Y-%m-%d %H:%M:%S+00')
echo "Replaying up to (but excluding) $target"
pg_ctl -l /dev/null -w -t 900 -o "-c recovery_target_time='$target'" start >/dev/null
until pg_isready -q; do
  pg_ctl status >/dev/null
  sleep 1
done
check postgres "SELECT NOT pg_is_in_recovery() AND current_setting('listen_addresses') = ''
 AND NOT EXISTS (SELECT FROM pg_subscription) AND pg_last_wal_replay_lsn() IS NOT NULL
 AND pg_last_xact_replay_timestamp() >= timestamptz '$target' - interval '5 minutes'
 AND pg_last_xact_replay_timestamp() < timestamptz '$target'"
echo "Recovery boundary verified"
case "$PGDATABASE" in
  pocketid)
    check pocketid 'SELECT EXISTS (SELECT FROM users) AND EXISTS (SELECT FROM webauthn_credentials) AND EXISTS (SELECT FROM clients)' ;;
  netbird)
    check netbird "SELECT count(*) = 1 AND NOT bool_or(enabled) FROM policies WHERE name = 'Default'"
    check netbird 'SELECT EXISTS (SELECT FROM accounts) AND EXISTS (SELECT FROM groups) AND EXISTS (SELECT FROM zones) AND EXISTS (SELECT FROM records)'
    check netbird_auth 'SELECT EXISTS (SELECT FROM connector) AND EXISTS (SELECT FROM keys)'
    check netbird_events "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public')" ;;
  *) exit 1 ;;
esac
echo "Application reads passed"
pg_amcheck --all --install-missing --parent-check >/dev/null
pg_ctl -w -m fast stop >/dev/null
pg_checksums --check >/dev/null
echo "Indexes and data checksums verified"
