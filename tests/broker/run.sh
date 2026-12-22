#!/bin/bash
# Runs test_broker.py against an unpacked copy of the Home Assistant Mosquitto app, in a private
# network, so nothing here can reach a real broker. No root or Docker needed.
# Usage: run.sh ROOTFS   (ROOTFS made by: pull_app.py ROOTFS)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); root=$(realpath "$1")
exec unshare -Urmn /bin/bash -c '
  /usr/sbin/ip link set lo up
  mkdir -p "$1/dev" "$1/data" "$1/ssl" "$1/share/mosquitto"
  mount --rbind /dev "$1/dev"
  exec python3 "$0/test_broker.py" "$1" "$0/../../mosquitto"' "$here" "$root"
