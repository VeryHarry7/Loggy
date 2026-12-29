#!/bin/sh
# Starts as root only to work out permissions, then runs Loggy as an ordinary user.
# 99:100 is nobody:users, the owner of appdata on Unraid.
set -e
umask 077

[ "$(id -u)" = 0 ] || exec "$@"

uid=${PUID:-99}
gid=${PGID:-100}
groups=$gid

# The group that owns the Docker socket differs from one server to the next.
socket=${DOCKER_HOST:-unix:///var/run/docker.sock}
socket=${socket#unix://}
if [ -S "$socket" ]; then
  groups=$groups,$(stat -c %g "$socket")
fi

data=$(dirname "${DATABASE_PATH:-/app/data/conversations.db}")
mkdir -p "$data"
# Only Loggy's own files, in case the folder holds anything else.
chown "$uid:$gid" "$data"
find "$data" -maxdepth 1 \( -name 'conversations.db*' -o -name 'logs.db*' \) -exec chown "$uid:$gid" {} +

exec setpriv --reuid="$uid" --regid="$gid" --groups="$groups" --no-new-privs "$@"
