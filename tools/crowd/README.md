# Crowd picks: making the list

Shelf servers download a list of songs that ListenBrainz listeners play together
(`src/shelf/crowd.py`, design in `docs/superpowers/specs/2026-12-21-crowd-picks-design.md`).
These scripts make that list. They run on a desktop, never on a server.

Needs: Python 3.12+, about 150 GB of disk for the download, 8 GB of free memory.

```sh
python -m venv crowd-venv && crowd-venv/bin/pip install -r tools/crowd/requirements.txt
```

## Steps (times from 2026-12-21, i5-14600K)

1. **Download** the newest full listens dump from
   `https://data.metabrainz.org/pub/musicbrainz/listenbrainz/fullexport/` (`listenbrainz-listens-dump-…-full.tar.zst`,
   ~115 GB; ~7 h at 2.6 MB/s) and, if you like, the daily dumps after it from `incremental/`. Check the `.sha256`.
2. **Extract** who played which song (~3 h for 3.5 billion listens):
   `crowd-venv/bin/python tools/crowd/extract.py WORK/pairs FULL.tar.zst DAILY*.tar.zst`
3. **Count** listeners per song (~2 min): `crowd-venv/bin/python tools/crowd/vocab.py WORK/pairs WORK/vocab.npz`
4. **Keep** the 2,000,000 most heard songs and each listener's 500 most played (~3 min):
   `crowd-venv/bin/python tools/crowd/build.py WORK/pairs WORK/vocab.npz 2000000 WORK/train.npz`
5. **Train** (~10 min, peak ~6 GB). Get the published `crowd-latest.json` first so a worse list isn't written:
   `curl -sLo prev.json https://github.com/Spinjitsudoom/shelf/releases/download/crowd-data/crowd-latest.json`
   `crowd-venv/bin/python tools/crowd/train.py WORK/train.npz OUT --date YYYYMMDD --source "ListenBrainz listens to <date>" --previous prev.json`
6. **Publish**: `sh tools/crowd/publish.sh OUT` (needs `gh`, signed in with push rights). Servers pick it up within a day.

## Keep in mind

- A song is `crowd.key_hash`: Shelf's song key (main artist, title without "Remastered", "feat." or brackets).
  If `versions.py` changes how keys are made, bump `versions.KEY_VERSION` and make a new list:
  servers ignore lists made for another key version.
- The data is ListenBrainz's (CC0). The list holds no listener names, only song hashes and numbers.
- `crowd-data` must stay a pre-release: Shelf's update check reads GitHub's "latest release".
