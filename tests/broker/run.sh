#!/bin/bash
# Runs test_broker.py against an unpacked copy of the Home Assistant Mosquitto app, in a private
# network, so nothing here can reach a real broker. No root or Docker needed.
# Usage: run.sh ROOTFS [PYTHON SCRIPT ARGS...]   (ROOTFS made by: pull_app.py ROOTFS)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); root=$(realpath "$1"); shift
[ $# -gt 0 ] || set -- python3 "$here/test_broker.py"
exec unshare -Urmn /bin/bash -c '
  root=$1; files=$2; shift 2
  /usr/sbin/ip link set lo up
  mkdir -p "$root/dev" "$root/data" "$root/ssl" "$root/share/mosquitto"
  mount --rbind /dev "$root/dev"
  exec "$1" "$2" "$root" "$files" "${@:3}"' run "$root" "$here/../../mosquitto" "$@"
