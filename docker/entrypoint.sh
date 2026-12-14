#!/bin/sh
# Starts Shelf as the right user, with a data folder it can write to.
#
# Started as root (the image's default), it picks the user, gives /data to them when they don't
# own it yet, and runs Shelf as them:
#   - PUID / PGID when set;
#   - otherwise whoever owns the data already there (ZimaOS runs Shelf as root on root's folder);
#   - otherwise, a new empty folder, 1000:1000. Docker makes ./shelf-data as root on the first
#     start, and Shelf couldn't write to it (issue #1).
# Started as another user (compose `user:`), it runs Shelf as that user, and says what to do
# when /data isn't theirs to write to.
set -eu

if [ "$(id -u)" = 0 ]; then
  if [ -n "${PUID:-}" ]; then
    uid="$PUID"; gid="${PGID:-$PUID}"
  elif [ -n "$(ls -A /data 2>/dev/null)" ]; then
    uid="$(stat -c %u /data)"; gid="$(stat -c %g /data)"
  else
    uid=1000; gid=1000
  fi
  if [ "$(stat -c %u:%g /data)" != "$uid:$gid" ]; then
    echo "Shelf: giving the data folder to user $uid:$gid" >&2
    chown -R "$uid:$gid" /data
  fi
  [ "$uid" = 0 ] && exec "$@"
  export HOME=/  # as before: root's home isn't theirs (Admin's folder picker starts there)
  exec setpriv --reuid="$uid" --regid="$gid" --clear-groups -- "$@"
fi

if [ ! -w /data ]; then
  cat >&2 <<EOF
Shelf can't write to its data folder (/data) as user $(id -u):$(id -g).
Give the folder to that user, on the host:   sudo chown -R $(id -u):$(id -g) ./shelf-data
or take the "user:" line out of your compose file, and Shelf sorts the folder out itself.
EOF
  exit 1
fi
exec "$@"
