#!/bin/sh
# Run inside a private mount namespace. Bind only the existing auth file read-only.
set -eu
binary=$(realpath "$1")
auth=$2
shift 2
case "$binary" in
    /root|/root/*) printf '%s\n' 'Use a Codex binary outside /root for this wrapper.' >&2; exit 2 ;;
esac
mount -t tmpfs -o mode=0700 tmpfs /root
mkdir -m 0700 /root/.codex /root/adapter
touch /root/.codex/auth.json
mount --bind "$auth" /root/.codex/auth.json
mount -o remount,bind,ro /root/.codex/auth.json
cd /root/adapter
exec "$binary" "$@"
