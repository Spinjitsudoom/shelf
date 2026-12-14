#!/bin/sh
# Tries a Shelf image the ways people run it: a fresh ./shelf-data folder that Docker made as
# root (issue #1: Shelf couldn't write to it and restarted forever), a data folder already
# owned by root (ZimaOS runs Shelf as root), and a chosen user who can't write to the folder
# (a clear message, not a stack trace).
#
#   sh docker/test-image.sh ghcr.io/spinjitsudoom/shelf:latest   (DOCKER=podman for Podman)
set -eu
IMAGE="$1"
DOCKER="${DOCKER:-docker}"
Z=""; [ "$DOCKER" = podman ] && Z=":Z"  # SELinux (Fedora): let the container use the folders
WORK="$(mktemp -d)"
PORT=14533
fails=0

cleanup() { $DOCKER rm -f shelf-test >/dev/null 2>&1 || true; }
trap 'cleanup; $DOCKER run --rm -v "$WORK:/w$Z" --entrypoint sh "$IMAGE" -c "rm -rf /w/*" >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT

up() {  # waits for Shelf to answer; 0 when it did
  for _ in $(seq 1 45); do
    curl -fs "http://127.0.0.1:$PORT/api/ping" >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}

check() {  # name, then the result of the test (0 = passed)
  if [ "$2" = 0 ]; then echo "ok   $1"; else echo "FAIL $1"; $DOCKER logs shelf-test 2>&1 | tail -15; fails=$((fails + 1)); fi
  cleanup
}

# 1. A folder that isn't there yet: Docker makes it as root, as with ./shelf-data on first start.
# (Podman doesn't make it; rootless, a folder of yours is root's inside the container: the same.)
[ "$DOCKER" = podman ] && mkdir -p "$WORK/fresh"
$DOCKER run -d --name shelf-test -p "$PORT:4533" -v "$WORK/fresh:/data$Z" "$IMAGE" >/dev/null
if up; then r=0; else r=1; fi
[ $r = 0 ] && owner=$($DOCKER exec shelf-test stat -c %u /data/covers) && [ "$owner" = 1000 ] || r=1
check "a fresh data folder made by Docker as root: Shelf starts and owns it as 1000" $r

# 2. Data already there, owned by root, run as root (ZimaOS): left as it is.
mkdir -p "$WORK/zima"
$DOCKER run --rm -u 0:0 -v "$WORK/zima:/data$Z" --entrypoint sh "$IMAGE" -c "mkdir -p /data/old && chown -R 0:0 /data" >/dev/null
$DOCKER run -d --name shelf-test -u 0:0 -p "$PORT:4533" -v "$WORK/zima:/data$Z" "$IMAGE" >/dev/null
if up; then r=0; else r=1; fi
[ $r = 0 ] && owner=$($DOCKER exec shelf-test stat -c %u /data/covers) && [ "$owner" = 0 ] || r=1
check "root-owned data run as root (ZimaOS): starts, stays root's" $r

# 3. A chosen user who can't write to the folder: says what to do.
mkdir -p "$WORK/locked"
$DOCKER run --rm -u 0:0 -v "$WORK/locked:/data$Z" --entrypoint sh "$IMAGE" -c "chown 0:0 /data && chmod 755 /data" >/dev/null
$DOCKER run -d --name shelf-test -u 1000:1000 -v "$WORK/locked:/data$Z" "$IMAGE" >/dev/null
sleep 5
if $DOCKER logs shelf-test 2>&1 | grep -q "can't write to its data folder"; then r=0; else r=1; fi
check "a user who can't write to /data: a clear message" $r

[ $fails = 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
