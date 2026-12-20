#!/bin/sh
# Only the download init container has read-only archive credentials.
set -eu
umask 077
export TZ=UTC LC_ALL=C
stage() { phase=$1; echo "$phase"; }
finish() {
  rc=$?
  if test "$rc" -ne 0; then
    printf '%s failed (exit %s)\n' "$phase" "$rc" >&3
    # Paths, statements and provider errors can reveal data. Report only SQLSTATE.
    grep -oE '^SQLSTATE [0-9A-Z]{5}' "$log" | grep -vE ' (00000|57P03)$' | sort -u >&3
    if test "$rc" = 8; then echo "Transfer limit exceeded" >&3; fi
  fi
  rm -f "$log"
}
log=$(mktemp /dev/shm/replay.XXXXXX)
exec 3>&2 2>>"$log"
trap finish EXIT

stage "Selecting latest completed Barman base"
mode=${1:-verify}
if test "$mode" = download; then
  shift
  remote="c:archive/postgresql/$ARCHIVE_SERVER"
  rclone copy "$remote/base" /archive/base "$@" --include '/*/backup.info' --max-age=28h --max-transfer=16Mi
fi
# Barman backup IDs are sortable UTC timestamps. A newer attempt may be incomplete.
base=
for info in /archive/base/????????T??????/backup.info; do
  if test -f "$info" && grep -qx 'status=DONE' "$info"; then base=${info%/*}; fi
done
test -n "$base"
cd "$base"

if test "$mode" = download; then
  stage "Downloading selected base and WAL"
  id=${base##*/}
  start=$(date -u -D '%Y%m%dT%H%M%S' -d "$id" +%s)
  # For a just-completed base, allow a real post-backup replay boundary.
  delay=$(($(stat -c %Y backup.info) + 540 - $(date +%s)))
  test "$delay" -le 540
  if test "$delay" -gt 0; then sleep "$delay"; fi
  now=$(date +%s)
  echo "$now" > /archive/as-of
  age=$((now - start + 600))
  test "$age" -gt 0
  test "$age" -le "$((28 * 3600))"
  rclone copy "$remote" /archive "$@" --include "/base/$id/data*.tar*" --include '/wals/**' \
    --max-age="${age}s" --max-transfer=6Gi
  exit 0
fi

export PATH="/usr/lib/postgresql/18/bin:$PATH" PGUSER=postgres PGHOST=/tmp PGDATA=/tmp/pg
check() { test "$(psql -XAtwq -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate -d "$1" -c "$2")" = t; }

stage "Checking base freshness and archive contents"
set -- data*.tar*
test "$#" = 1
test -s data.tar.gz
completed=$(sed -n 's/^end_time=//p' backup.info)
test -n "$completed"
end=$(date -d "$completed" +%s)
now=$(cat /archive/as-of)
test "$end" -gt "$((now - 26*3600))"
test "$end" -lt "$((now - 480))"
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
stage "Replaying up to (but excluding) $target"
pg_ctl -l "$log" -w -t 900 -o "-c recovery_target_time='$target'" start >/dev/null
until pg_isready -q; do
  pg_ctl status >/dev/null
  sleep 1
done
stage "Checking exclusive replay boundary"
check postgres "SELECT NOT pg_is_in_recovery() AND current_setting('listen_addresses') = ''
 AND NOT EXISTS (SELECT FROM pg_subscription) AND pg_last_wal_replay_lsn() IS NOT NULL
 AND pg_last_xact_replay_timestamp() >= timestamptz '$target' - interval '5 minutes'
 AND pg_last_xact_replay_timestamp() < timestamptz '$target'"
stage "Checking application data"
case "$PGDATABASE" in
  pocketid)
    check pocketid 'SELECT EXISTS (SELECT FROM users) AND EXISTS (SELECT FROM webauthn_credentials) AND EXISTS (SELECT FROM clients)' ;;
  netbird)
    check netbird "SELECT count(*) = 1 AND NOT bool_or(enabled) FROM policies WHERE name = 'Default'"
    check netbird 'SELECT EXISTS (SELECT FROM accounts) AND EXISTS (SELECT FROM groups) AND EXISTS (SELECT FROM zones) AND EXISTS (SELECT FROM records)'
    check netbird_auth 'SELECT EXISTS (SELECT FROM connector) AND EXISTS (SELECT FROM keys)'
    check netbird_events "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public')" ;;
  streaming)
    check suyori "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'users')"
    check suyori "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'profiles')"
    check suyori "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'library_entries')"
    check suyori "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'canonical_media')"
    check suyori "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'user_sessions')"
    check suyori "SELECT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'profile_tracker_links')"
    check suyori "SELECT count(*) >= 22 FROM pg_tables WHERE schemaname = 'public'"
    check suyori 'SELECT NOT EXISTS (
      SELECT FROM library_entries l
      LEFT JOIN profiles p ON p.profile_id = l.profile_id
      LEFT JOIN canonical_media m ON m.canonical_id = l.canonical_media_id
      WHERE p.profile_id IS NULL OR m.canonical_id IS NULL
    )'
    psql -XAtwq -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate -d suyori -c "
      SELECT format('Suyori restored %s tables, %s catalog rows, %s library rows',
        (SELECT count(*) FROM pg_tables WHERE schemaname = 'public'),
        (SELECT count(*) FROM canonical_media),
        (SELECT count(*) FROM library_entries))" ;;
  *) exit 1 ;;
esac
stage "Checking indexes"
pg_amcheck --all --install-missing --parent-check >/dev/null
pg_ctl -w -m fast stop >/dev/null
stage "Checking data checksums"
pg_checksums --check >/dev/null
echo "Indexes and data checksums verified"
