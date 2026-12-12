# Tag Editor in Admin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Admins fix song, album and artist tags from the Admin dashboard; edits are written safely into the music files and Shelf's library follows at once.

**Architecture:** `tagwrite.py` writes changed fields into one file (copy → write → read back → swap). `tagedit.py` turns an album save or an artist rename into per-file edits, runs them as one background job holding the scanner's lock, re-reads the written files into `tracks`, carries album-keyed and artist-keyed history over, and records every change. `app.py` exposes `/api/admin/tags/…`; the web gets `tagedit.js` (an Admin group plus three admin pages).

**Tech Stack:** Python 3, FastAPI, SQLite, mutagen; plain ES modules; pytest, node:test, headless Chromium checks.

**Spec:** `docs/superpowers/specs/2026-12-12-tag-editor-design.md`

## Global Constraints

- Edits go into the files; Shelf keeps no override.
- A failed write leaves the original byte-for-byte; the temporary file is removed.
- Only changed fields are written; every other tag (covers, ReplayGain, lyrics, MusicBrainz ids) stays. ID3 keeps its existing version (v2.3 stays v2.3).
- Year written year-only; a track or disc total already there (`/N`) is kept.
- Admin tools live only in Admin: no entries in album pages, song menus or the player.
- All endpoints under `/api/admin/…`, each calling `admin_only()`.
- Bump `sw.js`'s `shelf-shell-vNN` on the web change. Commit and push each task; no Claude co-author trailer.
- Never point a test server at real music folders.

## Review Focus

1. A song streaming on Windows while its file is swapped: `os.replace` raises `PermissionError`; reported as "In use: try again in a moment", original intact (Task 1 test simulates it).
2. An album edit where some files fail: written songs move to the new album key, failed ones stay; the album's id/stars/cover move only when every song moved (Task 2 test).
3. Renaming an artist to a name that already exists (a merge): follows de-duplicated per person, both spellings' songs end up under one artist (Task 2 test).
4. A shared credit "Linkin park & Jay-Z": only that name's part changes; "Earth, Wind & Fire" renamed as a whole is not split (Task 2 test).
5. A scan already running when Save is pressed: the job waits for the scanner's lock instead of racing it (Task 2 test with the lock held).

---

### Task 1: Safe tag writing (`tagwrite.py`)

**Files:**
- Create: `src/shelf/tagwrite.py`
- Test: `tests/test_tagwrite.py`

**Interfaces:**
- Produces: `FIELDS = ("title", "artist", "album_artist", "album", "track_no", "disc_no", "year", "genre")`;
  `class TagWriteError(Exception)` with `.reason: str` (shown to the admin);
  `write_tags(path: Path, changes: dict[str, str | int | None]) -> None` (keys from `FIELDS`; `None` or `""` removes the field, except `title` which may not be empty → `TagWriteError("A song needs a title")`).

- [ ] **Step 1: Write the failing tests** (files made with `tests/conftest.py`'s `make_track`, which takes `fmt`):
  - `test_writes_each_format[mp3|flac|m4a|ogg]`: change title, album, year 1999, genre; `tags.read_tags` gives them back; duration unchanged within 0.1 s.
  - `test_other_tags_stay`: a FLAC with a cover and a `REPLAYGAIN_TRACK_GAIN` and `MUSICBRAINZ_TRACKID`: after changing the title those are still there and `tags.embedded_art` returns the same bytes.
  - `test_id3_version_kept`: an MP3 saved as ID3 v2.3 (`mutagen.id3.ID3.save(v2_version=3)`) is still v2.3 after a write.
  - `test_totals_kept`: track `3/12`, disc `1/2`; set track_no 4 → reads `4/12`; disc stays `1/2`.
  - `test_failed_check_leaves_original`: monkeypatch the read-back to report a wrong title → `TagWriteError`; original file bytes equal the bytes before; no `.*.shelf-edit*` file left in the folder.
  - `test_in_use`: monkeypatch `os.replace` to raise `PermissionError` → `TagWriteError` whose reason is `"In use: try again in a moment"`; original intact; temp removed.
  - `test_unsupported`: a `.wav` with no tag support or a garbage file → `TagWriteError` with reason starting `"Can’t tag this kind of file"`.
  - `test_read_only_folder`: folder chmod 0o555 (skip on Windows/root) → `TagWriteError`, reason mentions it can't be written.

- [ ] **Step 2: Run** `uv run pytest -q tests/test_tagwrite.py` — expect FAIL (no module).

- [ ] **Step 3: Implement `write_tags`.** Temp file `path.with_name(f".{path.stem}.shelf-edit{path.suffix}")` (dot-named: the scanner skips it). `shutil.copy2` → `mutagen.File(tmp)` → family by `tags._tag_family` (add tags if none: ID3 for MP3, Vorbis for FLAC/Ogg) → set keys from `tags._KEYS` (MP4 `trkn`/`disk` are `(n, total)` tuples; ID3 frames `TIT2(encoding=3, text=…)` etc.; vorbis plain strings, `albumartist`) → save (ID3: `v2_version` = the file's existing `tags.version[1]`, default 4) → verify with `tags.read_tags(tmp)`: each changed field equals what was asked (genre compared by `genres.norm`), duration within 1 s of the original's → `os.replace(tmp, path)`. Any exception: unlink tmp, raise `TagWriteError` with a plain reason (`PermissionError` on replace → "In use: try again in a moment"; on copy → "Shelf can’t write in this folder"; `OSError` ENOSPC → "The drive is full").

- [ ] **Step 4: Run** the tests — expect PASS.

- [ ] **Step 5: Commit** `git add src/shelf/tagwrite.py tests/test_tagwrite.py && git commit -m "Tag writing that never risks the original file"` and push.

### Task 2: Edits, history and the job (`tagedit.py`, scanner, db)

**Files:**
- Create: `src/shelf/tagedit.py`
- Modify: `src/shelf/scanner.py` (add `rescan_paths`, reuse the scan loop's row-building), `src/shelf/db.py` (table `tag_edits`), `src/shelf/credits.py` (add `replace_name`), `src/shelf/app.py` (`ScanManager.hold()`)
- Test: `tests/test_tagedit.py`

**Interfaces:**
- Consumes: `tagwrite.write_tags`, `TagWriteError`, `FIELDS`.
- Produces:
  - `scanner.track_values(path: Path, mtime: float, size: int, info: TrackInfo, now: float) -> dict` (extracted from `scan`, used by both).
  - `scanner.rescan_paths(conn, paths: list[Path], roots: list[Path], found_dir: Path | None) -> None` — re-reads those files into `tracks` via `_write_track` (ids kept: same path) then `rebuild_albums`.
  - `ScanManager.hold(timeout: float = 600) -> ContextManager` — takes the scan lock (blocking), so no scan runs during a job.
  - `credits.replace_name(credit: str, old: str, new: str) -> str` — whole credit equal (folded) → `new`; else the old name's part (as `credits.names` splits it) replaced in place, separators kept; unchanged if old isn't a part.
  - `db`: `tag_edits(id INTEGER PRIMARY KEY, user_id INTEGER, at REAL, path TEXT, field TEXT, old TEXT, new TEXT)`.
  - `@dataclass FileEdit: track_id: int; path: str; changes: dict`
  - `album_edits(conn, album_id: int, album: dict, songs: dict[int, dict]) -> list[FileEdit]` — album fields (`album`, `album_artist`, `year`, `genre`) applied to every song (album genre also sets each song's genre unless that song's own genre is in `songs`); per-song fields (`title`, `artist`, `track_no`, `disc_no`, `genre`); fields equal to the current value dropped; songs with nothing left dropped.
  - `rename_edits(conn, old: str, new: str) -> list[FileEdit]` — every song whose `artist` or `album_artist` credits `old` (`credits.credited`), with `credits.replace_name` applied.
  - `rename_preview(conn, old: str, new: str) -> dict` → `{"songs": int, "albums": int, "merges": int}` (`merges`: albums already credited to `new`).
  - `class TagJob(cfg, hold)` with `.state = {"running", "kind", "done", "total", "failed": [{"path", "title", "reason"}], "finishedAt"}`, `.start(kind: str, edits: list[FileEdit], user_id: int, rename: tuple[str, str] | None = None) -> bool` (False while one runs), `.wait(timeout)`.
  - Job run: under `hold()`: for each edit `write_tags`, record `tag_edits` rows (old value from the db row), collect written paths; then `rescan_paths`; then **album re-key**: for each old `album_key` whose songs were all written and all now share one new key ≠ old: `UPDATE albums SET key=new WHERE key=old` done *before* `rebuild_albums` (so the album keeps its id, shares, added date), `UPDATE plays SET album_key` per written track id (always, like `_follow_moves`), `stars` kind album ref, `covers_kept`, found cover file (`coverfix.override_path`); then, for a rename, move `stars` kind artist from `fold(old)` to `fold(new)` (`INSERT OR IGNORE` then delete: a merge keeps one per person) and delete `artist_cache` rows keyed by the old name; then `credits.refresh(conn)`.

- [ ] **Step 1: Write the failing tests** (library from `make_track` in tmp, a `Config` on it):
  - `test_album_rename_keeps_id_and_history`: album "Frist" 3 songs, a play, a star (kind album, ref key), a share (kind album) → `album_edits(... album={"album": "First"})`, run job → album id unchanged, title "First", play's `album_key` and star ref are the new key, share still resolves, `added_at` unchanged, files read "First".
  - `test_partial_failure_splits`: one file monkeypatched to fail → `state["failed"]` has its path, title and reason; written songs under the new key; the failed song keeps the old key; the album id/star stay on the old key.
  - `test_song_fields_only_changed_written`: change one song's title → only that file's mtime changes; `tag_edits` has one row (field title, old, new).
  - `test_album_genre_fills_songs`: album genre "Rock" with one song's own genre "Blues" in `songs` → that one Blues, the rest Rock.
  - `test_replace_name`: `("Linkin park & Jay-Z", "Linkin park", "Linkin Park") → "Linkin Park & Jay-Z"`; `("Earth, Wind & Fire", "Earth, Wind & Fire", "EWF") → "EWF"`; `("Simon & Garfunkel", "Simon", "S")` unchanged when "Simon" isn't credited on their own.
  - `test_rename_merges`: songs by "Linkin park" and "Linkin Park", follows of both by one person → rename → all songs read "Linkin Park", one follow; `rename_preview` before it said `merges` = the albums "Linkin Park" had.
  - `test_waits_for_scan`: hold the scan lock in another thread for 0.3 s → job's first write happens after it's released.

- [ ] **Step 2: Run** `uv run pytest -q tests/test_tagedit.py` — expect FAIL.
- [ ] **Step 3: Implement** the interfaces above (`track_values` extraction must keep `tests/test_scan*` green).
- [ ] **Step 4: Run** `uv run pytest -q tests/test_tagedit.py tests/test_scan_moves.py tests/test_catalog.py` and the whole suite `uv run pytest -q` — expect PASS.
- [ ] **Step 5: Commit** "Tag edits keep songs' and albums' history" and push.

### Task 3: Admin API

**Files:**
- Modify: `src/shelf/app.py` (create `tag_job = tagedit.TagJob(cfg, scanner.hold)`, `app.state.tag_job`)
- Test: `tests/test_tagedit_api.py`

**Interfaces:**
- Consumes: Task 2.
- Produces (all `admin_only()`; JSON camelCase like the rest of the API):
  - `GET /api/admin/tags/search?q=` → `{artists: [{name, albums}], albums: [{id, title, artist, year, songs}], songs: [{id, title, artist, album, albumId}]}` (reuse `fuzzy.matches`/`where` as `/api/search` does; ≤ 8 artists, 12 albums, 20 songs).
  - `GET /api/admin/tags/artists` → `[{name, albums, songs}]` A–Z (casefold), every credited name (`credits.names` over tracks' `artist` and albums' `artist`).
  - `GET /api/admin/tags/artist?name=` → `{name, albums: [{id, title, year, songs}], otherSongs: [{id, title, album, albumId}]}` (`otherSongs`: credited songs on albums not credited to them); 404 when no song credits them.
  - `GET /api/admin/tags/album/{id}` → `{id, album, albumArtist, year, genre, songs: [{id, trackNo, discNo, title, artist, genre, format}]}` (`albumArtist`: the albums row's artist).
  - `GET /api/admin/tags/genres` → sorted distinct genres in the library.
  - `POST /api/admin/tags/album/{id}` body `{album: {...}, songs: {"<id>": {...}}}` (keys camelCase → `FIELDS`) → 409 `"Another tag edit is still running"` if busy, 400 if nothing changes, else the job state.
  - `GET /api/admin/tags/rename?name=&to=` → `rename_preview`.
  - `POST /api/admin/tags/rename` body `{name, to}` → job state (400 when `to` is blank or equal).
  - `GET /api/admin/tags/job` → job state.

- [ ] **Step 1: Write the failing tests** with the `client` fixture: a non-admin gets 403 on each route; search finds an album by a misspelt word; artists list includes both halves of "A & B"; album GET → edit POST → poll job until not running → album GET shows the new values; 409 on a second POST while one runs (job's thread paused by a monkeypatched `write_tags` waiting on an Event); rename preview + rename.
- [ ] **Step 2: Run** `uv run pytest -q tests/test_tagedit_api.py` — expect FAIL.
- [ ] **Step 3: Implement** the routes in `app.py` beside the other `/api/admin/covers` routes.
- [ ] **Step 4: Run** the file, then `uv run pytest -q` — PASS.
- [ ] **Step 5: Commit** "Admin API for editing tags" and push.

### Task 4: Admin pages (web)

**Files:**
- Create: `src/shelf/web/js/tagedit.js`
- Modify: `src/shelf/web/js/admin.js` (group `["tags", "Edit tags"]` after `library` in `ADMIN_GROUPS`, slot `#tags-slot` with a kept `tagsBox`), `src/shelf/web/js/main.js` (`parseRoute` `admin/tags/...`, render), `src/shelf/web/js/api.js`, `src/shelf/web/style.css`, `src/shelf/web/sw.js` (bump)
- Test: `tests/browser/tags_check.py`

**Interfaces:**
- Consumes: Task 3's routes.
- Produces: `mountTagSearch(box: HTMLElement): void` (the Admin group: search box with results as Albums / Songs / Artists, a "Browse all artists" link to `#/admin/tags/artists`); `tagsView(el, route, { dialog }): Promise<(() => void) | null>`.
- Routes: `#/admin/tags/artists` → `{name: "admin-tags", page: "artists"}`; `#/admin/tags/artist/<encoded name>` → `page: "artist", artist`; `#/admin/tags/album/<id>?song=<trackId>` → `page: "album", id, song`; all `nav: "admin"`. Non-admins get the same "Only admins can open this" as `adminView`.
- Pages as sketched in the spec: back link at the top of each (album → its artist page, artist → all artists, artists → `#/admin` scrolled to the group); artists page has a filter box and A–Z letters, drawing 200 rows at a time as the list scrolls (IntersectionObserver on a sentinel); artist page has Rename artist (field, then a dialog with the preview counts and "Linkin Park already has N albums: these join them" when `merges`; then a progress bar polling `/job` every 500 ms; then failures listed); album editor has album fields, a song table (track, title, artist, disc, genre), genre inputs with a `<datalist>` from `/genres`, changed inputs marked (`.changed`), "Save N changes" counting changed songs, Cancel, a `beforeunload`/route-leave confirm with unsaved changes, `?song=` row highlighted and scrolled to; after a save, failures listed under the table with title and reason, and the page reloads its values.

- [ ] **Step 1: Write the failing browser check** (`tests/browser/tags_check.py`, same harness as `console_check.py`: own server, generated library, headless Chromium, `--mute-audio`): Admin shows the Edit tags group; searching an album and clicking it opens `#/admin/tags/album/<id>`; changing the album title and one song's title, Save → page shows the new values and `/api/album/<id>` has the new title (same id); artists page lists every artist and the filter narrows it; artist page Rename shows the preview count and renames; the normal album page and song menu have no "Edit" entry for the admin; non-admin opening `#/admin/tags/artists` sees "Only admins can open this".
- [ ] **Step 2: Run** `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/tags_check.py -s` — expect FAIL.
- [ ] **Step 3: Implement** `tagedit.js`, the routes and styles (reuse `.page`, `row` from `views.js`, the Admin button and input styles).
- [ ] **Step 4: Run** the check, then `node --test tests/js/` and `console_check.py` (Admin layout unchanged around it) — PASS.
- [ ] **Step 5: Commit** "Edit tags in Admin: search, all artists, album editor, artist rename" and push.

### Task 5: Docs and the whole run

**Files:**
- Modify: `docs/FEATURES.md` (a "2.1.6 (unreleased): edit tags in Admin" entry: files, endpoints, the safe write, history carried over, checks), `README.md` if it lists Admin features.

- [ ] **Step 1:** Run `uv run pytest -q`, `node --test tests/js/`, `tests/browser/tags_check.py` and `console_check.py`; all PASS.
- [ ] **Step 2:** Try it on a copy of a few real files (never the real library folders): edit an MP3 and a FLAC; open them in `mutagen-inspect` to confirm only the asked fields changed.
- [ ] **Step 3: Commit** "FEATURES: tag editor" and push.
