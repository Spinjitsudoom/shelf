# Crowd Picks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every Shelf server downloads a ListenBrainz-trained table of song vectors and uses it as a "listeners also play" score in `_recommend`.

**Architecture:** A new `src/shelf/crowd.py` reads and writes the crowd file (sorted 64-bit song-key hashes + int8 vectors), keeps only the library's songs in memory, scores candidates like `sound.nearest`, and downloads new files from a rolling GitHub pre-release. `_recommend` adds `CROWD_WEIGHT * near`. Training scripts live in `tools/crowd/` and run on the owner's PC only.

**Tech Stack:** Python 3.14, FastAPI, numpy (already used by sound.py), vanilla JS admin page; training: implicit, scipy, zstandard, orjson.

**Spec:** `docs/superpowers/specs/2026-12-21-crowd-picks-design.md`

## Global Constraints

- Song key: `versions.info(row).key` → `blake2b(f"{artist}\x1f{title}".encode(), digest_size=8)`, little-endian signed int64. Keys starting `"#"` get no hash.
- `versions.KEY_VERSION = 1`; a file whose `key_version` differs is ignored.
- File: one JSON header line (`format` 1, `key_version`, `dims`, `songs`, `source`, `made_at`), then `songs` int64 hashes sorted ascending, then `songs × dims` int8, little-endian.
- `CROWD_WEIGHT = 2.5`; 2,000,000 songs; 64 dims.
- Release: tag `crowd-data` in `Spinjitsudoom/shelf`, **pre-release** (never "latest": `updates.LATEST` and `install.sh` read releases/latest); assets `crowd-<yyyymmdd>.bin` and `crowd-latest.json` (`name`, `size`, `sha256`, `key_version`, `songs`, `source`).
- Download URL base: `https://github.com/Spinjitsudoom/shelf/releases/download/crowd-data/`.
- Files live in `<data_dir>/crowd/`; one previous file kept.
- On by default: meta `crowd_enabled` absent or `"1"` = on, `"0"` = off.
- Nothing is uploaded. Without a file, recommendations are exactly as today.
- Commits carry no Co-Authored-By/Generated-with lines (owner's rule).

## Review Focus

- A download cut off mid-way or with a wrong sha256 must leave the old file in use, never a half file. → Task 3 test `test_bad_download_keeps_the_old_file`.
- A library song with a generic title ("Intro") or no artist must simply get no crowd score, not crash. → Task 2 test `test_songs_without_a_key_get_nothing`.
- Turning crowd picks off in Admin must stop the score straight away, without a restart. → Task 4 test `test_off_means_no_crowd_score`.
- The data release must never become GitHub's "latest" release. → Task 5 step checks `gh release view crowd-data --json isPrerelease`.
- A server without internet must start and recommend as before, logging the failure once. → Task 3 test `test_offline_keeps_what_is_there`.

---

### Task 1: The crowd file and song keys

**Files:**
- Create: `src/shelf/crowd.py`
- Modify: `src/shelf/versions.py` (add `KEY_VERSION = 1` near the top, with a comment: bump when `base`/`_main_artist` change)
- Test: `tests/test_crowd.py`

**Interfaces:**
- Produces: `crowd.key_hash(row) -> int | None`; `crowd.write(path: Path, hashes: np.ndarray[int64], vectors: np.ndarray[int8], source: str) -> None` (sorts by hash); `crowd.CrowdFile` with `.header: dict`, `.hashes` (np.memmap int64), `.vectors` (np.memmap int8, shape songs×dims), `crowd.open_file(path) -> CrowdFile | None` (None when missing, unreadable, other format or other key_version).

- [ ] **Step 1: Write the failing tests**: `test_key_hash_matches_the_trainer` (`key_hash({"title": "Toxic - 2004 Remaster", "artist": "Britney Spears"}) == key_hash({"title": "Toxic", "artist": "Britney Spears", "album": "In the Zone"})` and equals the blake2b of `"britney spears\x1ftoxic"` computed in the test from `versions.info(...).key`); `test_round_trip` (write 3 unsorted hashes with vectors, open, hashes sorted and each vector follows its hash); `test_other_key_version_is_ignored` (header `key_version` 99 → `open_file` returns None); `test_missing_or_broken_file_is_none`.
- [ ] **Step 2: Run** `uv run pytest tests/test_crowd.py -q`. Expected: FAIL, no module crowd.
- [ ] **Step 3: Implement** in `crowd.py`; memmap the hashes and vectors at their offsets after the header line.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `Crowd picks: the crowd file and song keys`.

### Task 2: Library vectors and scoring

**Files:**
- Modify: `src/shelf/crowd.py`
- Test: `tests/test_crowd.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `crowd.library_vectors(db_path: Path, data_dir: Path) -> dict[int, np.ndarray]` (track id → float32 unit vector; `{}` when no file or turned off is handled by the caller); cached on `(file path, file mtime, catalog songs_rev)`; `crowd.nearest(vecs, mine, candidates) -> dict[int, float]` (same contract as `sound.nearest`: each candidate against its closest `min(3, max(1, len(mine)//5))` of `mine`, −1..1); `crowd.current(data_dir) -> Path | None` (newest `crowd-*.bin` in `<data_dir>/crowd/`); `crowd.known(db_path, data_dir) -> tuple[int, int]` (library songs the file knows, all songs).

- [ ] **Step 1: Failing tests**: `test_library_vectors_keep_only_library_songs` (file of 5 songs, library of 3 with 2 in the file → 2 entries, unit length); `test_songs_without_a_key_get_nothing` (a track titled "Intro" and one with empty artist → absent, no error); `test_nearest_prefers_the_close_song` (candidates A close to mine, B far → A > B); `test_known_counts`.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement**: hash each catalog song (`catalog.get(db_path).songs`), `np.searchsorted` into `file.hashes`, take matching rows, `/127`, normalise. Reuse the slice-at-a-time pattern of `sound.nearest` (or factor a shared helper out of it if it stays readable).
- [ ] **Step 4: Run**, expect PASS. **Step 5: Commit** `Crowd picks: the library's songs and how close they are`.

### Task 3: Downloading new files

**Files:**
- Modify: `src/shelf/crowd.py`
- Test: `tests/test_crowd.py`

**Interfaces:**
- Produces: `crowd.ensure(data_dir: Path, fetch=_fetch) -> str` returning `"current" | "updated" | "failed"`; `fetch(url) -> bytes` (default uses urllib with `User-Agent: Shelf/<version> (crowd picks)`, 30 s timeout per read, streams to a temp file); `crowd.BASE_URL`.

- [ ] **Step 1: Failing tests**: `test_downloads_a_newer_file` (fake fetch serves latest.json + bin → file in place, returns "updated"); `test_same_file_is_current`; `test_bad_download_keeps_the_old_file` (sha256 mismatch → old file still `current()`, no `.part` left, "failed"); `test_offline_keeps_what_is_there` (fetch raises URLError → "failed", one log line on repeat calls); `test_wrong_key_version_not_downloaded`; `test_keeps_one_previous_file` (third update deletes the oldest).
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement**: download to `crowd-<date>.bin.part`, check sha256 and size, `os.replace` into place, prune to two files.
- [ ] **Step 4: Run**, expect PASS. **Step 5: Commit** `Crowd picks: download new crowd files`.

### Task 4: In recommendations, and the Admin switch

**Files:**
- Modify: `src/shelf/app.py` (`_recommend` near `near = sound.nearest(...)`; startup thread; two routes), `src/shelf/web/js/admin.js` (section after AI DJ), `src/shelf/web/js/api.js`, `src/shelf/web/sw.js` (bump CACHE)
- Test: `tests/test_crowd.py` (API + recommend), `tests/test_mixes.py` untouched and still green

**Interfaces:**
- Consumes: Tasks 2 and 3.
- Produces: `GET /api/admin/crowd` → `{"enabled": bool, "file": {"name", "source", "songs"} | null, "known": int, "songs": int, "status": "current"|"updated"|"failed"|null}`; `PATCH /api/admin/crowd` body `{"enabled": bool}` (admin only, both); `_crowd_on()` reading meta `crowd_enabled`.

- [ ] **Step 1: Failing tests**: `test_crowd_lifts_the_song_listeners_pair` (app with a small library and a crowd file where seed S and candidate C are close: C ranks above an otherwise identical D in `/api/radio/song/S` or the `_recommend` path the existing mixes tests use); `test_off_means_no_crowd_score` (PATCH enabled false → C and D tie-broken as without a file, no restart); `test_admin_crowd_is_admin_only` (non-admin 403); `test_admin_crowd_reports_known` (known/songs numbers).
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement**: in `_recommend`, `crowd_near = crowd.nearest(crowd.library_vectors(cfg.db_path, cfg.data_dir), mine_ids, pool_ids) if _crowd_on() else {}` and `s += CROWD_WEIGHT * max(0.0, crowd_near.get(t["id"], 0.0))` beside the sound term. Startup: when `start_scanner and cfg.check_updates`, a daemon thread runs `crowd.ensure` once a minute after start, then every 24 h while on. Admin section copy: heading "Crowd picks"; on: "Songs that ListenBrainz listeners play together help pick what comes next. This server only downloads the list; nothing about your music or listening is sent. It knows {known} of your {songs} songs (list from {source})." with button "Turn off"; off: "Off. Recommendations use only this server's own information." with "Turn on"; footer: "Your listens count toward the next list when you connect ListenBrainz in Settings." Bump `sw.js` CACHE.
- [ ] **Step 4: Run** `uv run pytest tests/test_crowd.py tests/test_mixes.py tests/test_autoplay.py -q`, expect PASS; full suite green.
- [ ] **Step 5: Commit** `Crowd picks: in recommendations, with a switch in Admin`.

### Task 5: Training tools, the first file, docs

**Files:**
- Create: `tools/crowd/README.md`, `tools/crowd/requirements.txt`, `tools/crowd/extract.py`, `tools/crowd/vocab.py`, `tools/crowd/build.py`, `tools/crowd/train.py`, `tools/crowd/publish.sh`
- Modify: `docs/FEATURES.md` (Recommendations section + the classic-algorithms note), `README.md` (credit ListenBrainz, CC0)

**Interfaces:**
- Consumes: `crowd.write` (train.py imports it by file path like versions.py), `versions.py`.

- [ ] **Step 1**: Move the scratchpad scripts in (extract, vocab, build as run 2026-12-21; train = `train_full.py` without the examples, writing with `crowd.write`, and refusing to write when its held-out int8 score is below the previous file's, recorded in the latest.json as `test_top50`).
- [ ] **Step 2**: Run train on `/var/mnt/nas/shelf-crowd-training/work/train-2m.npz` → `crowd-20261220.bin`. Check: `open_file` reads it, 2,000,000 songs, 64 dims, size ≈ 145 MB.
- [ ] **Step 3**: `publish.sh`: `gh release create crowd-data --prerelease --title "Crowd picks data" --notes ...` if missing, else `gh release upload --clobber`; uploads bin + latest.json. Run it. Verify: `gh release view crowd-data --json isPrerelease` → true; `curl -sI .../releases/latest` still points at v2.1.6; `curl -sL BASE_URL/crowd-latest.json` parses.
- [ ] **Step 4**: Docs. **Step 5: Commit** `Crowd picks: training tools and the first list`.

### Task 6: Test build on the owner's server

- [ ] Build image `shelf:2.1.7-test3` from main (only `__version__` changed), load on 192.168.0.14 as for test2 (DB snapshot `library.db.before-2.1.7-test3`, compose backup), recreate.
- [ ] Verify: log shows the crowd file downloaded; `GET /api/admin/crowd` known covers about 87% of the library's songs; a song radio for "Enter Sandman" returns other artists; Admin page shows the section.
