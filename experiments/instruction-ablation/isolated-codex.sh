#!/bin/sh
# Run inside a private mount namespace. Bind only the existing auth file read-only.
set -eu
binary=$1
auth=$2
shift 2
mount -t tmpfs -o mode=0700 tmpfs /root
mkdir -m 0700 /root/.codex /root/adapter
touch /root/.codex/auth.json
mount --bind "$auth" /root/.codex/auth.json
mount -o remount,bind,ro /root/.codex/auth.json
cd /root/adapter
exec "$binary" "$@"
