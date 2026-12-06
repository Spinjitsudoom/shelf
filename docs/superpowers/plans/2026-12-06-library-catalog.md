# Library Catalog Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Home, Mixes, Autoplay, radio, similar songs, suggestions, making a playlist and Blend read one compact in-memory copy of the library, kept current by reading only what changed, instead of loading every song with every column each time.

**Architecture:** A new `catalog.py` holds a snapshot: one small `Song` object per song (the fields choosing and `track_json` read) and the sound measurements as one float64 matrix. SQLite triggers keep a change counter and stamp changed songs with it, so a refresh reads one row when nothing changed and only the changed songs when something did. Features swap their `conn.execute(TRACK_SELECT).fetchall()` for the snapshot's songs; the scoring code is unchanged because a `Song` answers `song["field"]` and `song.keys()` like `sqlite3.Row`.

**Tech Stack:** Python 3.14, SQLite (triggers), numpy, pytest.

**Spec:** docs/superpowers/specs/2026-12-06-library-catalog-design.md (read "Revised while planning" first)

## Global Constraints

- Same library, same seed: the same songs in the same order as before (checked against the owner's library copy, Task 1 and Task 7).
- Never recommend a song that's been removed, or show a changed song's old details.
- The catalog loads on first use, not at startup.
- No request reads every song once the catalog is loaded.
- Targets on the 36,500-song library copy: `Song` objects under 25 MB in all; Home and Mixes each under half their present CPU time (now Home 2.3 s, Mixes 4.4 s on one maths thread); memory after opening Home and Mixes well under 300 MB (now ~590 MB).
- Sound measurements stay JSON text in the database; the DJ, smart playlists, listening stats, search, random songs and Subsonic keep their queries.
- The owner's library copy is private (password hashes): it stays in the scratchpad, never in the repo, tests or logs.
- Tests: `UV_PROJECT_ENVIRONMENT=/tmp/claude-1000/s/888876881686/scratchpad/scanvenv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider <files>` from the worktree.
- Commits as Spinjitsudoom <229893545+Spinjitsudoom@users.noreply.github.com>, ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; on branch `scan-listing`, not pushed, nothing merged to main.

## Review Focus

- A restored older backup (`backups.py` replaces the database and calls `init_db`): its counter can be lower than the one last seen. Expect a full reload, never a stale catalog. Test in Task 3.
- A song changed while the catalog is loading: it must be picked up by the next refresh, never lost. Read the counter before the songs. Test in Task 3.
- A library emptied (every music folder removed or unplugged and cleared): Home, Mixes, radio and Autoplay answer with nothing to offer, not an error. Test in Task 6.
- Two requests refreshing at once (phone and desktop opening Home together): one refresh, both get a whole snapshot. Test in Task 3.
- A song measured for sound after the catalog loaded: "sounds like", energy and moods see its new measurement. Test in Task 4.

---

### Task 1: Record today's answers on the library copy (before anything changes)

**Files:**
- Create: `/tmp/claude-1000/s/888876881686/scratchpad/lib/golden.py` (scratchpad only, never committed)

**Interfaces:**
- Produces: `golden.py record <out.json>` and `golden.py compare <before.json>` (exit 1 and print the first difference when they differ). Later tasks run `compare`.

- [ ] **Step 1: Write `golden.py`.** It copies `lib/shelf-2026-12-06-103738.db` to `lib/data/library.db` (removing `-wal`/`-shm`), imports the worktree's `src` the way `lib/sim_wt.py` does, fixes `time.time` to `1765000000.0` in `shelf.app`, `shelf.mixes` and `shelf.home`, and seeds `random` with 1 before each call. It records the returned song and album ids, in order, for: `GET /api/home` (each row's album ids); `GET /api/mixes` then `GET /api/mixes/{key}` for every mix; `GET /api/radio?track=<id>` and `GET /api/radio?artist=<name>` for 5 songs and 3 artists picked by fixed rowid; `GET /api/tracks/<id>/similar` for the same 5 songs; `POST /api/suggest` and `POST /api/playlists/make` with fixed bodies; two Autoplay sessions via `lib/sim_wt.session([...], batches=2, seed=1)`.
- [ ] **Step 2: Run `record` twice and `compare` the two files.** Expected: identical. If not, find the remaining unseeded randomness (for example `random.Random()` in `radio`, `random.randrange` in `similar`) and patch it in `golden.py` until two runs match.
- [ ] **Step 3: Record the baseline:** `golden.py record lib/golden-before.json`, and note Home/Mixes CPU and peak memory with `lib/cpu2.py` and `lib/mem4.py` (one maths thread) in `lib/baseline.txt`.

### Task 2: Change counter and song stamps in the database

**Files:**
- Modify: `src/shelf/db.py` (`SCHEMA`, `init_db`)
- Test: `tests/test_catalog.py`

**Interfaces:**
- Produces: table `library_rev(songs INTEGER NOT NULL, albums INTEGER NOT NULL)` with exactly one row; column `tracks.rev INTEGER NOT NULL DEFAULT 0`; constant `db.CATALOG_FIELDS: tuple[str, ...]` = the tracks columns the catalog reads: `title, artist, album_artist, album, album_key, track_no, disc_no, year, genre, duration, codec, mime, bitrate, sample_rate, bits, lufs, peak, added_at, bpm, musical_key, mix_points, sound`.

- [ ] **Step 1: Write the failing tests** in `tests/test_catalog.py`, on a database made with `init_db` and one inserted track and album:

```python
def test_a_new_or_changed_song_moves_the_counter_and_is_stamped(db): ...
    # insert: songs counter +1 and that row's rev == counter
    # UPDATE tracks SET bpm = 120: counter moves, rev == new counter
def test_measuring_flags_dont_move_the_counter(db): ...
    # UPDATE tracks SET fp_checked = 1, loud_checked = 1, cutoff_checked = 1, rhythm_checked = 1: counter unchanged
def test_removing_a_song_moves_the_counter(db): ...
def test_an_album_upsert_with_the_same_values_doesnt_count(db): ...
    # the scanner's INSERT ... ON CONFLICT(key) DO UPDATE with identical values: albums counter unchanged;
    # a changed title, artist or cover_src: albums counter +1
def test_the_counter_survives_another_start(db): ...
    # init_db again: one row in library_rev, values kept, triggers not doubled
```

- [ ] **Step 2: Run them; expect failures** (no `library_rev`).
- [ ] **Step 3: Implement in `db.py`:** the table (seeded with one `(0, 0)` row only when empty), the `rev` column via `_add_column`, and `CREATE TRIGGER IF NOT EXISTS` triggers: `AFTER INSERT ON tracks` and `AFTER UPDATE OF <CATALOG_FIELDS> ON tracks` (bump `songs`, then `UPDATE tracks SET rev = (SELECT songs FROM library_rev) WHERE id = NEW.id`); `AFTER DELETE ON tracks` (bump `songs`); `AFTER INSERT`/`AFTER DELETE ON albums` and `AFTER UPDATE ON albums WHEN` any of `id, key, title, artist, cover_src` differs (`IS NOT`) (bump `albums`). Build the `UPDATE OF` list from `CATALOG_FIELDS`.
- [ ] **Step 4: Run the new tests and `tests/test_scan_locks.py tests/test_api.py tests/test_slim_tracks.py`.** Expected: pass.
- [ ] **Step 5: Commit** "Library catalog: a change counter and song stamps".

### Task 3: The catalog: songs in memory, refreshed with just the changes

**Files:**
- Create: `src/shelf/catalog.py`
- Test: `tests/test_catalog.py`

**Interfaces:**
- Consumes: `library_rev`, `tracks.rev`, `db.CATALOG_FIELDS`, `db.session`.
- Produces:
  - `class Song` (`__slots__`): `song[name]` for `id, title, artist, album_artist, album, album_key, track_no, disc_no, year, genre, duration, codec, mime, bitrate, sample_rate, bits, lufs, peak, added_at, bpm, musical_key, mix_points` and the album's `album_id, album_title, album_artist_name, cover_src`, plus `sound` (a read-only float64 numpy row of the snapshot's matrix, or None). Any other name raises `KeyError`. `song.keys()` lists the names. Equal values of artist, album_artist, album, album_key, genre, codec, mime and the album fields are one interned string.
  - `class Snapshot`: `songs: tuple[Song, ...]` (in `id` order), `by_id: dict[int, Song]`, `sound_ids: list[int]`, `sound_matrix: numpy.ndarray | None` (raw float64, one row per id in `sound_ids`), `songs_rev: int`, `albums_rev: int`. Never changed after it's made.
  - `def get(db_path: Path) -> Snapshot`: the current snapshot, refreshed if the database changed.
  - `def forget() -> None`: drop every snapshot (tests, restores).

- [ ] **Step 1: Write the failing tests:**

```python
def test_songs_match_the_database(client):
    # every catalog field of every Song equals the TRACK_SELECT row's; len(songs) == COUNT(*)
def test_a_song_has_only_what_it_carries(client):
    # song["path"] and song["extra"] raise KeyError; "codec" in song.keys()
def test_nothing_changed_reads_one_row(client, monkeypatch):
    # catalog.get twice; trace the second call's SQL (wrap catalog.session with set_trace_callback):
    # exactly one statement, the SELECT from library_rev
def test_changes_removals_and_album_renames_arrive(client):
    # UPDATE a title; DELETE a song; UPDATE albums SET title: the next get() shows all three,
    # and the removed id is in neither songs nor by_id
def test_a_change_while_loading_is_not_lost(client, monkeypatch):
    # patch the loader so a song's title is updated after the counter is read and before the
    # songs are; the following get() has the new title
def test_a_restored_older_database_is_read_again_in_full(client):
    # set library_rev back below the snapshot's songs_rev and change a title without a trigger
    # (DROP TRIGGER, UPDATE, init_db again): get() reloads everything and shows the new title
def test_people_asking_at_once_share_one_refresh(client):
    # change a song, then 8 threads call get(): one load runs; all get the same Snapshot object
def test_sound_rows_come_from_the_matrix(client):
    # set tracks.sound to json.dumps(list(range(52))) for one song; song["sound"] equals those
    # numbers as float64; a song without a measurement has sound None
```

- [ ] **Step 2: Run them; expect failures** (no `shelf.catalog`).
- [ ] **Step 3: Implement `catalog.py`.** A refresh, under one module lock, reads `library_rev` first. Same counters as the snapshot: return it. Either counter lower than the snapshot's (a restored database): full load. Otherwise: the songs with `rev > songs_rev` (joined with albums as `TRACK_SELECT` does, catalog columns only), the ids still there via `SELECT id FROM tracks` (it uses a small index), and every album when `albums` moved; build a new `Snapshot` from the old one plus those, and swap it in. The first `get` does a full load the same way. Songs whose album changed are rebuilt from the new album row. The sound matrix is rebuilt from the old rows plus the changed songs' decoded JSON (`numpy.array(json.loads(...), dtype=float)`), never by reading every song.
- [ ] **Step 4: Run `tests/test_catalog.py`.** Expected: pass.
- [ ] **Step 5: Call `catalog.forget()` after a restore in `backups.py`** (where it calls `init_db`), with a test in `tests/test_catalog.py` that a restore through the API gives the restored songs.
- [ ] **Step 6: Commit** "Library catalog: songs in memory, refreshed with just the changes".

### Task 4: Sound, energy and moods read measurements from the catalog

**Files:**
- Modify: `src/shelf/sound.py` (`vectors`, `library_vectors`, `energy`), `src/shelf/moods.py` (`features`, `_sounds`)
- Test: `tests/test_catalog.py`, existing `tests/test_moods.py`, `tests/test_mixes.py`, `tests/test_playlist_maker.py`, `tests/test_together.py`

**Interfaces:**
- Consumes: `Song["sound"]`, `Snapshot.sound_ids`, `Snapshot.sound_matrix`.
- Produces: `sound.values(x) -> numpy.ndarray | None` accepting JSON text (rows from the database, the tests' dicts), a sequence or a numpy row, or None; `sound.library_vectors(db_path)` unchanged in name, result and caching key (count and id sum of measured songs), but built from the snapshot's matrix.

- [ ] **Step 1: Write the failing tests:** `test_energy_and_moods_take_catalog_songs` (the same answers from `sound.energy`, `moods.features` and `sound.vectors` for Songs as for the database rows of the same songs); `test_a_new_measurement_reaches_sounds_like` (after `UPDATE tracks SET sound = …, sound_checked = …` for a song, `sound.library_vectors` includes it).
- [ ] **Step 2: Run them; expect failures** (`json.loads` of a numpy row; `if r["sound"]` on an array).
- [ ] **Step 3: Implement:** every `json.loads(r["sound"])` becomes `sound.values(r["sound"])`, and every truth test of `r["sound"]` becomes `is not None`. `library_vectors` takes the snapshot's `sound_ids` and `sound_matrix` and returns `vectors()`'s result for them, cached on the same key.
- [ ] **Step 4: Run the new tests and the four existing files.** Expected: pass.
- [ ] **Step 5: Commit** "Sound, energy and moods: measurements from the catalog".

### Task 5: Autoplay, radio, similar songs, suggestions, making a playlist and Blend use the catalog

**Files:**
- Modify: `src/shelf/app.py` (`radio`, `similar`, `suggest`, `make_playlist`, `blend`)
- Test: existing `tests/test_api.py`, `tests/test_autoplay.py`, `tests/test_playlist_maker.py`, `tests/test_together.py`, `tests/test_genres.py`, `tests/test_backups.py`

**Interfaces:**
- Consumes: `catalog.get(cfg.db_path).songs` and `.by_id`.

- [ ] **Step 1: Replace each `conn.execute(TRACK_SELECT).fetchall()` in those five handlers** with the snapshot's `songs` (and `by_id` where the handler builds one). Leave the queries that load a few songs by id (`WHERE t.id IN …`) as they are. Plays, likes and other tables are still read from the database.
- [ ] **Step 2: Run the five test files.** Expected: pass. A `KeyError` from a Song names a field a feature reads while choosing: add it to `CATALOG_FIELDS` and `Song` (Tasks 2 and 3), with its test.
- [ ] **Step 3: Run `golden.py compare lib/golden-before.json`.** Expected: radio, similar, suggest, make and Autoplay identical.
- [ ] **Step 4: Commit** "Autoplay, radio, similar, suggestions and Blend: songs from the catalog".

### Task 6: Home and Mixes use the catalog

**Files:**
- Modify: `src/shelf/app.py` (`_taste_rows`, `_make_mixes`, `_made_for_you`)
- Test: existing `tests/test_mixes.py`, `tests/test_home_taste.py`, `tests/test_moods.py`; new test in `tests/test_catalog.py`

- [ ] **Step 1: Write the failing test** `test_an_empty_library_has_nothing_to_offer`: delete every track and album, then `GET /api/home`, `GET /api/mixes`, `GET /api/radio?artist=Band` (404 as today) and `GET /api/tracks/<old id>/similar` answer without a server error, with no songs.
- [ ] **Step 2: Run it**; expect it to pass or fail. Either way keep it, since it pins the behaviour.
- [ ] **Step 3: Replace the whole-library loads** in `_taste_rows` and `_make_mixes` with the snapshot's songs and `by_id`. In `_made_for_you` take `count` from `len(snapshot.songs)` and `measured` from `len(snapshot.sound_ids) // 500` instead of the query.
- [ ] **Step 4: Run the test files above.** Expected: pass.
- [ ] **Step 5: Run `golden.py compare lib/golden-before.json`.** Expected: everything identical.
- [ ] **Step 6: Commit** "Home and Mixes: songs from the catalog".

### Task 7: Measure, then the whole suite

**Files:**
- Modify: `docs/FEATURES.md` (one line under the speed notes)

- [ ] **Step 1: Measure on the library copy** with `lib/cpu2.py` and `lib/mem4.py` (one maths thread), and the `Song` objects' size with `tracemalloc` around a first `catalog.get`. Expected: the Global Constraints targets. If a target is missed, write down by how much and why, and don't change anything to hide it.
- [ ] **Step 2: Run the whole suite** (about 10 minutes, in the background). Expected: all pass.
- [ ] **Step 3: Write the FEATURES line and commit** "Library catalog: measured".
