#!/bin/sh
# Publish a crowd picks list: upload crowd-<date>.bin and crowd-latest.json to the Shelf repo's
# rolling "crowd-data" release, which servers download from (src/shelf/crowd.py).
#
# usage: publish.sh <out_dir>     (the folder train.py wrote to)
#
# The release is a pre-release on purpose: GitHub's "latest release" is what Shelf's update
# check and install.sh read, and it must stay the newest Shelf version.
set -eu
OUT="$1"
REPO=Spinjitsudoom/shelf
BIN=$(sed -n 's/.*"name": *"\(crowd-[0-9]*\.bin\)".*/\1/p' "$OUT/crowd-latest.json")
[ -f "$OUT/$BIN" ] || { echo "No $BIN in $OUT" >&2; exit 1; }
if ! gh release view crowd-data --repo "$REPO" >/dev/null 2>&1; then
  gh release create crowd-data --repo "$REPO" --prerelease --title "Crowd picks data" \
    --notes "The list Shelf servers download for crowd picks: songs that ListenBrainz listeners play together. Made from ListenBrainz's public listens (CC0) by tools/crowd/. Not a Shelf release."
fi
# The file first, then the pointer to it, so a server never reads a pointer to a missing file.
gh release upload crowd-data --repo "$REPO" --clobber "$OUT/$BIN"
gh release upload crowd-data --repo "$REPO" --clobber "$OUT/crowd-latest.json"
[ "$(gh release view crowd-data --repo "$REPO" --json isPrerelease -q .isPrerelease)" = true ] || {
  echo "crowd-data is not a pre-release: fix it before servers update from it" >&2; exit 1; }
echo "Published $BIN"
