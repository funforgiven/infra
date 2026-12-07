#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
  echo "Usage: $0 openssh-10.6p1.tar.gz output-directory" >&2
  exit 2
fi
source_archive=$(realpath "$1")
output_dir=$(realpath "$2")
image=docker.io/library/ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2

directory=$(dirname "$(realpath "$0")")
podman run --rm -i --arch amd64 --cpus 3 \
  --security-opt=no-new-privileges \
  --volume "$source_archive:/src/openssh.tar.gz:ro" \
  --volume "$directory/build-admin-ssh-native.sh:/src/build:ro" \
  --volume "$output_dir:/out:rw" \
  "$image" /bin/bash -se <<'BUILD'
export DEBIAN_FRONTEND=noninteractive
apt-get -qq update
apt-get -qq install --no-install-recommends build-essential libssl-dev libpam0g-dev libselinux1-dev zlib1g-dev
bash /src/build /src/openssh.tar.gz /out
BUILD
