# A compact library in memory (the catalog)

## Why

Shelf should run smoothly on older machines: an old laptop, a small office PC, a Raspberry Pi.
On the owner's server (4-core i5-6500, 12 GB, 36,500 songs) Shelf sits at 1.2–1.6 GB of memory,
and Home, Mixes, Autoplay and the DJ make the processor and disk work far harder than they need to.

The cause is how songs are read, not how they're stored. Twelve features load **every song with
every column** each time they work something out (`TRACK_SELECT` with no `WHERE`): Home, Mixes,
radio, similar songs, the DJ (twice), suggestions, making a playlist, Blend, random songs, smart
playlists and listening stats. On the library copy one such load is an 84 MB burst of about a
million Python objects, and the sound measurements arrive as JSON text that has to be decoded to
check whether the cached copy is still current. A few hundred songs are shown in the end.

Measured on the library copy (before this work): Home 2.3–4.1 s of CPU, Mixes 4.4–6.1 s, a peak of
~720 MB of memory after opening Home and Mixes once, ~590 MB kept afterwards.

## Goals

- One compact copy of what recommendations need, held in memory and shared by every feature,
  instead of each feature loading the whole library.
- Kept current by reading only what changed since last time, never the whole songs table again.
- Full song details read from the database only for the songs actually shown.
- Sound measurements stored as compact binary numbers instead of JSON text.
- Targets on the 36,500-song library copy: the catalog itself under 25 MB; Home and Mixes each
  under half their present CPU time; memory after opening Home and Mixes well under 300 MB; no
  request reads every song once the catalog is loaded.

## Non-goals

- Changing what gets recommended. Same library, same seed, same songs in the same order.
- Search, smart playlists, listening stats, Subsonic apps: they keep their queries for now
  (smart playlists and stats can move later; search already reads a limited set).
- A different database. SQLite stays the store.
- The Android app: nothing changes in what the server sends.

## Anti-goals (failures even if it works)

- Recommending a song that's been removed or changed, because the catalog is out of date.
- Slower starts. The catalog loads on first use, in one slim query, not at startup.
- Different picks from today's for the same inputs.
- Holding the catalog's lock while doing slow work, so requests wait on each other.

## Approaches considered

1. **Each feature selects only the columns it needs**, then loads details for the songs shown.
   Smallest step, but every build still reads the songs table and makes the objects again.
2. **One compact catalog in memory, updated with just the changes** (chosen). Biggest saving
   for memory, CPU and disk; the most work, since each feature moves onto it.
3. **Sound measurements as binary instead of JSON text.** Goes with 1 or 2: smaller, and no
   decoding.

The owner chose 2 with 3: "I expect people would want to run this on older machines so we gotta
make it run as smooth as possible."

## Design

### The catalog (`catalog.py`)

- A `Song`: a small object (`__slots__`) with the fields recommendations read: id, title, artist,
  album_artist_name, album_id, album_key, album_title, genre, year, duration, bpm, musical_key,
  added_at. It answers `song["artist"]` as rows do today, so the scoring code (autoplay.py,
  genres.py, versions.py, moods.py, mixes.py, home.py and `_recommend`) keeps working unchanged.
  Asking it for a field it doesn't have is an error, which is how tests catch a feature that
  needs full details.
- Repeated text (artist, album artist, album title, genre, album key) is interned, so 36,500 songs
  by a few thousand artists hold each name once.
- The sound measurements live beside it as one float64 matrix with an id-to-row map, and
  `song["sound"]` gives that song's row of it (or None), so "sounds like", energy and moods read
  them without decoding JSON again.
- `catalog.get(db_path)` returns the current snapshot: an immutable list and id map. A refresh
  builds a new snapshot from the old one plus the changes and swaps it in, so readers never see a
  half-updated catalog and never wait for one being refreshed.

### Knowing what changed

- A `library_rev` table holds one counter. Triggers bump it when songs are added, removed or
  changed in a catalog field, or when albums change.
- Songs get a `rev` column. Triggers stamp it with the counter when a song is added or a catalog
  field changes (`AFTER UPDATE OF title, artist, … ON tracks`; the trigger's own update touches
  only `rev`, so it doesn't fire itself again). Measuring loudness or fingerprints doesn't change
  catalog fields, so it doesn't bump anything.
- A refresh reads the one counter. If it hasn't moved, nothing else is read. If it has: the songs
  with `rev` above the last one seen; the list of song ids, from the small `tracks_numbers` index,
  to drop removed songs; and the albums (3,000 rows) if any changed.
- Albums are rebuilt after every scan with an upsert, so their trigger compares old and new values
  and bumps only on a real change.

### Sound measurements as binary

- A new `tracks.sound_vec` column holds them as float64 little-endian bytes: the same numbers JSON
  held, exactly, so "sounds like" scores and their order don't change (float32 would round them
  and could reorder near-ties). About 60% smaller than the JSON text, and no decoding.
- A one-time step on start fills `sound_vec` from the JSON and then empties `sound`. An older
  Shelf put back on later sees no sound measurements (its "sounds like" goes quiet) rather than
  bytes it can't read (and doesn't measure them again: they're still marked measured). A restored older backup is converted on the next start the same way.
- sound.py writes `sound_vec`; readers use `np.frombuffer`.

### Moving the features

Each feature takes its candidates from the catalog and turns only its chosen songs into full
details with one `WHERE t.id IN (…)` query (`_details(ids)`, keeping order), then `track_json`
as today. In order of cost:

1. `_recommend` and its callers: Autoplay, radio, similar songs.
2. Home (`_taste_rows`).
3. Mixes (`_make_mixes`, and the measured-songs count in `_made_for_you`).
4. The DJ (`_dj_segment`, `dj_request`), suggestions, making a playlist, Blend, random songs.

### Checking it gives the same answers

Before moving anything, record the present output on the library copy for fixed seeds: Home,
Mixes, radio and similar for a set of songs and artists, and Autoplay sessions (the scratchpad's
simulation tools). After each step, the same calls give the same songs in the same order.
Memory and CPU are measured with the same tools before and after.

## Revised while planning (owner to confirm)

- **The Song carries what a song's details show, not only what choosing reads.** Nearly every
  feature turns its picks into song details with `track_json`, which reads about a dozen more
  small fields (codec, mime, bitrate, sample rate, bits, loudness, peak, cover, track and disc
  number, mix points). Carrying them lets every feature use the catalog unchanged, with no
  second query for the songs shown: about 22 MB for 36,500 songs instead of about 12 MB. Left
  out: path, file date and size, the less common tags (`extra`), the sound measurements (kept as
  the matrix) and the measuring flags.
- **Sound measurements stay JSON text (approach 3 dropped).** They're 52 numbers a song: exactly
  as binary that's 416 bytes against ~470 as text, about 10% smaller, not the 60% first
  estimated. With the catalog they're decoded once per changed song anyway, so the change would
  buy little and cost the migration and the trouble going back to an older Shelf.
- **The DJ stays as it is.** It's shelved and off by default.

## Left to the builder

- The exact field list: start from the one above and add only what a feature's tests show it
  reads while choosing (not what it shows).
- Names, file layout, and how the snapshot is swapped.
- Whether random songs pick ids from the catalog or keep `ORDER BY RANDOM()`.

## Calls made without the owner (correct any)

- Smart playlists and listening stats stay as they are in this round.
- The catalog loads on first use, not at startup, to keep starts quick on slow machines.
- Test builds go on test branches; nothing is merged to main until the owner has tested it.
- Going back to an older Shelf after this keeps working, but without "sounds like" (songs stay
  marked as measured, so it won't measure them again by itself) and, from test4, without
  duplicate finding (the fingerprints moved too).
