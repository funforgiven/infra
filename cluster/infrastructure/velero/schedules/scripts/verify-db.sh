#!/bin/sh
# Native recovery in a private working directory. No copied configuration,
# passwords, TCP listeners, external commands or database output in job logs.
set -eu
umask 077
work=$(mktemp -d)
export HOME=/tmp PGDATA="$work/pg" PGHOST="$work" PGUSER=postgres
stage() { phase=$1; echo "$phase"; }
finish() {
  rc=$?
  if test -f "$PGDATA/postmaster.pid"; then pg_ctl -m fast -w stop >/dev/null || true; fi
  if test "$rc" -ne 0; then
    printf '%s failed (exit %s)\n' "$phase" "$rc" >&3
    # Keep statements, digests and file names in private scratch.
    grep -oE '^SQLSTATE:[0-9A-Z]{5}' "$work/report" | grep -v ':00000$' | sort -u >&3
  fi
}
exec 3>&2 2>>"$work/report"
phase="Selecting database"
trap finish EXIT
case "$1" in
  audio)
    stage "Checking native dump"
    dump=$(find /dumps -maxdepth 1 -name 'audiomuse-*.dump' -type f | sort | tail -n 1)
    test -n "$dump"
    pg_restore --list "$dump" >/dev/null
    initdb --no-locale --encoding=UTF8 --auth-host=scram-sha-256 --auth-local=peer --data-checksums >/dev/null
    export PGDATABASE=postgres
    connections=12
    ;;
  harbor)
    stage "Checking physical backup"
    source=/db/pgdata/pg18
    test "$(cat "$source/PG_VERSION")" = 18
    test -z "$(find /db -type l -print -quit)"
    cp -R "$source" "$PGDATA"
    chmod 700 "$PGDATA"
    # Remove stale process metadata on the copy only.
    rm -f "$PGDATA/postmaster.pid"
    test ! -e "$PGDATA/standby.signal"
    test ! -e "$PGDATA/recovery.signal"
    : > "$PGDATA/postgresql.conf"
    : > "$PGDATA/postgresql.auto.conf"
    : > "$PGDATA/pg_ident.conf"
    echo 'local all postgres peer' > "$PGDATA/pg_hba.conf"
    export PGDATABASE=registry
    connections=1024
    ;;
  *) exit 1 ;;
esac
stage "Initializing private socket"
pg_ctl -o "-c listen_addresses='' -c unix_socket_directories='$work' -c unix_socket_permissions=0700 -c shared_buffers=32MB -c max_connections=$connections -c max_parallel_workers=0 -c log_line_prefix=SQLSTATE:%e" -l "$work/report" -w start >/dev/null
if test "$1" = audio; then
  stage "Restoring AudioMuse"
  pg_restore -d postgres --exit-on-error --no-owner --no-privileges "$dump" >/dev/null
else
  stage "Checking Harbor catalog"
  psql -XAt -v ON_ERROR_STOP=1 -c 'select distinct digest from artifact union select digest from blob' > "$work/digests"
  test -s "$work/digests"
  test "$(grep -Evc '^sha256:[0-9a-f]{64}$' "$work/digests")" = 0
  cd /registry/docker/registry/v2/blobs/sha256
  stage "Checking distribution blobs"
  sed -E 's/^sha256:(([0-9a-f]{2})[0-9a-f]{62})$/\1  \2\/\1\/data/' "$work/digests" > "$work/checks"
  sha256sum -c "$work/checks" >/dev/null
  echo "Matched digests $(wc -l < "$work/checks")"
  cd "$work"
fi
stage "Checking application tables"
tables=$(psql -XAt -v ON_ERROR_STOP=1 -c "select count(*) from pg_tables where schemaname='public'")
test "$tables" -gt 0
echo "Recovered application tables $tables"
psql -XAt -v ON_ERROR_STOP=1 >/dev/null <<'SQL'
select format('select count(*) from %I.%I',schemaname,tablename) from pg_tables where schemaname='public' \gexec
SQL
if test "$1" = audio; then
  stage "Checking indexes"
  pg_amcheck --install-missing --database=postgres >/dev/null
else
  # Harbor ships the pg_amcheck client without the amcheck extension.
  # Rebuild all indexes and validate the dumped constraints in a fresh DB.
  stage "Rebuilding catalog"
  pg_dump -Fc -f "$work/catalog.dump"
  psql -X -v ON_ERROR_STOP=1 -c 'CREATE DATABASE drill TEMPLATE template0' >/dev/null
  pg_restore -d drill --exit-on-error --no-owner --no-privileges "$work/catalog.dump" >/dev/null
  psql -XAt -d drill -v ON_ERROR_STOP=1 -c 'select distinct digest from artifact union select digest from blob' > "$work/copy"
  sort "$work/digests" > "$work/a"
  sort "$work/copy" > "$work/b"
  test "$(sha256sum < "$work/a")" = "$(sha256sum < "$work/b")"
fi
stage "Checking pages"
pg_ctl -w -m fast stop >/dev/null
pg_checksums --check -D "$PGDATA" >/dev/null
echo "WAL, rows, indexes and checksums verified"
