#!/bin/bash
set -euo pipefail

bash "$(dirname "$0")/verify-backup.sh"
cd "${VALHEIM_DATA_DIR:-/data}"

# Kopia counts cached symlink targets in snapshot stats but counts only
# regular file bytes during restore. Check the single link from install.sh.
target=/data/server/linux64/steamclient.so
[[ "$(find . -xdev -type l -printf '%p\n')" == ./home/.steam/sdk64/steamclient.so ]]
[[ "$(readlink home/.steam/sdk64/steamclient.so)" == "$target" ]]
[[ -f "./${target#/data/}" ]]
bytes=$(find . -xdev -type f -printf '%s\n' | awk '{n+=$1} END {printf "%.0f",n}')
printf 'files=%s link=%s' "$bytes" "${#target}" > "${TERMINATION_LOG:-/dev/termination-log}"
