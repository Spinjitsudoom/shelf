# Crowd picks: "listeners who play this also play", for every Shelf server

Date: 2026-12-21. Status: approved by the owner 2026-12-21 (with the ~145 MB file).

## Why

Shelf's recommender (`_recommend` in `app.py`) scores songs by artist, genre, sound, tempo, key,
era and what this server's own people play together. With a handful of listeners per server,
"people who play X also play Y" (collaborative filtering) has nothing to learn from. The owner
asked to try it anyway, trained on ListenBrainz's public listens, and then to let every Shelf
server use it, not only theirs. This revisits the standing "classic algorithms only" decision
by the owner's own choice: a small trained table, no model running on the server.

## What the trial showed (2026-12-21)

Five days of ListenBrainz listens (60.6M), matched to the owner's library by Shelf's own
song key: 26k listeners, 76% of the library's distinct songs heard. A 64-factor implicit ALS
model put a listener's hidden song in its top 50 for 44.5% of listeners, against 8.7% for
"the 50 most played songs". Neighbours are mostly the same artist; across artists they are good
where 20+ people listened (KISS: Twisted Sister, Scorpions, Blue Öyster Cult, Ozzy, Warrant)
and noisy below about 10.

## Goals

- Every Shelf server gets a "listeners also play" signal in Autoplay, radio, mixes, Discover,
  Blends, Smart Shuffle and playlist suggestions, for the songs the crowd knows.
- Nothing about a server's library or listening leaves it: the data only comes down.
- Light on old machines: the server holds only its own songs' numbers.

## Non-goals

- No upload service of Shelf's own. Servers that want to add to the crowd already can: each
  person connects ListenBrainz in Settings (`scrobble.py`), and their listens are in the next
  export the training reads. (Running our own would make the owner the controller of personal
  data under GDPR, cost hosting, invite poisoning, and cut against Shelf's privacy.)
- No training on servers. No model library (implicit, numpy-heavy code) in Shelf itself.
- Not replacing any existing signal.

## Anti-goals

- Mixes that turn into "the same five famous songs": the crowd score must not just be popularity.
- A server that needs the internet to recommend: without the file, everything works as today.
- A big download or memory jump on the Windows/old-hardware installs.

## Approaches considered

1. **Train here, publish one file, servers download it (chosen).** Trained on the owner's PC
   from the full ListenBrainz export; one table of song-key hashes and their vectors.
2. Each server asks ListenBrainz's "similar recordings" service per song: about 18 hours of
   lookups per library at one a second, needs MusicBrainz IDs Shelf doesn't store, and sends
   every server's library to an outside service.
3. Train on each server: hours of CPU and a heavy dependency on every install, for the same
   public data.

The owner picked: sample trial, then full training (2026-12-21); then "let other Shelf servers
use it too".

## Design

### Song identity

A song is `versions.info(row).key` (main artist, base title: brackets, "feat.", " - 2011
Remaster" gone), the same key Shelf already uses for "the same song in another version".
Generic titles ("Intro", "Untitled") have no key and get no crowd score. The file stores
`blake2b(f"{artist}\x1f{title}", digest_size=8)` as a signed 64-bit number, so any server finds
its songs by computing the same hash: no names, no MusicBrainz IDs needed.

Consequence: a change to `versions.base`/`_main_artist` changes keys. The file records a
`key_version`; `versions.py` gets a `KEY_VERSION` constant, bumped whenever its key logic
changes, and a server ignores a file whose `key_version` differs (until the next file).

### Training (owner's PC, `tools/crowd/`, not part of the server package)

- `extract.py`: stream the full listens export plus later daily dumps; per listen, the song
  key hash; write distinct (listener, song, plays) pairs in chunks.
- `vocab.py`: distinct listeners per song. `build.py`: keep the `MAX_SONGS` (2,000,000) most
  heard songs (46+ listeners in the 2026-12-15 export) and each listener's 500 most played.
- `train.py`: BM25-weight
  the listener×song matrix, implicit ALS, unit-normalise the song vectors, quantise to int8.
  Reports the held-out test (hidden song in top 50 vs most-played) and examples; refuses to
  write a file worse than the last published one on the same test.
- `publish.sh`: uploads the file to a rolling GitHub release `crowd-data` in the Shelf repo
  (asset `crowd-<yyyymmdd>.bin` plus `crowd-latest.json`: name, size, sha256, key_version,
  songs, made-from dump date). Rerun by hand when wanted (monthly is plenty).
- Requirements in `tools/crowd/requirements.txt` (implicit, scipy, zstandard, orjson);
  README with the steps and timings (download ~7 h at 2.6 MB/s, extract ~2 h, train minutes).

### File format (`crowd-<date>.bin`)

Header (JSON line): format 1, key_version, dims, songs, scale, source ("ListenBrainz full
export 2026-12-15 + daily to 2026-12-20, CC0"), made_at. Then `songs` int64 hashes, sorted;
then `songs × dims` int8 vectors in the same order. Little-endian. Small enough to read with
`struct`/`array`, numpy only where Shelf already uses it (sound.py).

### On the server (`crowd.py`, new)

- `ensure()`: on start and daily, if crowd picks are on, read `crowd-latest.json` from the
  release; download a newer file into the data folder (`/data/crowd/`), check sha256, keep one
  previous file; same HTTP helper and User-Agent as `updates.py`. Offline or failing: keep
  what's there, log once.
- `vectors(db_path)`: hash every library song's key (cached per `library_rev`, like the sound
  matrix), binary-search the file's sorted hashes, keep only the library's songs as a float32
  matrix (64k songs × 64 dims ≈ 16 MB). The file's other songs are never held in memory.
- `nearest(vecs, mine, candidates)`: like `sound.nearest`: each candidate against the closest
  few of `mine`, cosine, −1..1.

### In `_recommend`

`s += CROWD_WEIGHT * max(0, crowd_near.get(id, 0))`, next to the sound (`3 * near`) and
together (`2.5 * with_them`) terms; `CROWD_WEIGHT` starts at 2.5. Popularity guard: the
score is cosine between unit vectors, so famous songs don't win by being famous, and the
existing variety caps (two per other artist, own artists ≤ a fifth) stay. Autoplay's fence,
versions ordering and feedback are unchanged; the crowd can't take a song past the fence.

### Admin

A new Admin section "Crowd picks" (Admin has no recommendations section today; it sits with
the other server-wide switches such as AI DJ): "Crowd picks:
songs that ListenBrainz listeners play together", on/off, the file's date and how many of this
library's songs it knows ("31,204 of 64,687 songs"), and a line: "Your own listens count
toward the next update when you connect ListenBrainz in Settings."

**On by default** (builder's call, below): it only downloads, from the same place updates come
from, and recommendations work as before without it.

### Docs and parity

FEATURES.md (Recommendations section, and the standing "classic algorithms" note amended to
say crowd picks are a trained table by the owner's choice), Admin help, README credit to
ListenBrainz (CC0). Android: nothing to change (server-side); the native app shows the same
mixes. Docker, Windows, Linux, Mac server builds: same code.

## Full training (2026-12-21)

3.55B listens, 70M distinct songs (4.0M with 20+ listeners). Top 2M songs, 116k listeners,
38M pairs; ALS 64 factors, 15 iterations, CPU, ~4 min, peak 5.6 GB. Held-out (hidden song in
top 50 of all 2M): 64 dims 8.3% (7.1% after int8, song-to-song as servers use it), 48 dims
6.4%, 32 dims 4.7%, most played 0.9%. Pop songs lean to generic hits (Britney: Billie Jean,
Eminem); rock/metal/classic lists are strong. The other signals in `_recommend` are expected
to keep pop on track.

## Calls made without the owner (check these)

- On by default, with an Admin switch.
- `CROWD_WEIGHT` 2.5, 2,000,000 songs, 64 dims int8: about 145 MB (approved by the owner;
  the owner's library: 87% of tracks known).
- The file is hosted as a GitHub release asset in the Shelf repo, rolling tag `crowd-data`.
- Retraining is by hand on the owner's PC; no scheduled job.
- Daily dumps after the full export are added in, so a file is at most a few weeks stale.

## Left to the builder

- The exact Admin placement, near the AI DJ section.
- Whether `train.py`'s ALS runs on the GPU (if the implicit build has CUDA) or CPU.
- Tests: file reader round-trip, key hashing matches the trainer's, `_recommend` with and
  without a file, Admin toggle, download failure leaves recommendations as they are.
