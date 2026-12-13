# Album covers in the tag editor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Set an album's cover from the tag editor: cover.jpg in its folder, and the picture inside its songs that have none.

**Architecture:** A picked picture is converted and staged on the server (token). The album save carries the token; the tag job writes the folder picture (old ones moved to the data folder), embeds the picture into art-less songs with tagwrite's safe copy, rescans, and bumps the cover's revision so its URL changes.

**Tech Stack:** Python/FastAPI/SQLite, mutagen, Pillow; plain ES-module web app; headless Chromium checks.

**Spec:** docs/superpowers/specs/2026-12-13-tag-editor-cover-design.md

## Global Constraints

- Picture stored as JPEG, quality 90, longest side at most 1500 px. Upload 20 MB at most; JPEG, PNG or WebP.
- Folder picture name: `cover.jpg` in `scanner.album_dir(song)`. Moved-aside pictures go to `<data_dir>/covers-replaced/`, never deleted.
- Embedding only into songs whose `has_art` is 0; families id3, mp4, vorbis (FLAC pictures, Ogg METADATA_BLOCK_PICTURE). asf/ape/others: TagWriteError "This kind of file can’t hold a cover".
- Admin only. No Android work. Tests never touch real music folders.
- Commits: no Co-Authored-By / Generated-with trailer. Commit and push to main.

## Review Focus

1. Replacing cover.jpg at the same path: the album's `cover` version must change (else browsers keep the old picture for a year). → Task 1 test, Task 4 test.
2. A folder holding other albums' loose songs must not get a cover.jpg. → Task 2 test, Task 4 test.
3. Album renamed in the same save as a cover change: cover still lands on the album (key changes). → Task 4 test.
4. A non-picture upload or a stale token: clear 400, nothing written. → Task 4 tests.
5. A cover-only save (no tag changes) must start a job, not "Nothing to change". → Task 4 test.

---

### Task 1: Cover revisions

**Files:** Modify `src/shelf/covers.py`, `src/shelf/db.py` (table), `src/shelf/app.py:164` (`_cover_version`). Test: `tests/test_cover_revs.py`.

**Interfaces — Produces:** `covers.version(cover_src: str | None) -> str | None`; `covers.bump(conn, cover_src: str) -> None`; `covers.load_revs(conn) -> None`. Table `cover_revs(src TEXT PRIMARY KEY, rev INTEGER NOT NULL)`.

- [ ] Test: `version(None) is None`; version of a src with no rev equals `sha1(src)[:10]` (unchanged URLs for every existing cover); after `bump(conn, src)` the version differs, after a second bump differs again; a fresh `load_revs(conn)` (simulated restart: clear the in-memory map, reload) gives the bumped version.
- [ ] Run, see it fail; implement (in-memory dict, loaded at app start; version = `sha1(f"{src}#{rev}")[:10]` when rev); `app._cover_version` delegates. Run it and `tests/test_cover_cache.py`; commit.

### Task 2: albumcover.py

**Files:** Create `src/shelf/albumcover.py`. Test: `tests/test_albumcover.py`.

**Interfaces — Produces:**
- `MAX_BYTES = 20 * 1024 * 1024`; `prepare(data: bytes) -> bytes` (JPEG ≤1500 px; ValueError "That isn’t a picture Shelf can read").
- `place(folder: Path, song_dirs: set[Path], jpeg: bytes, aside_dir: Path) -> tuple[Path, list[Path]]` → (written cover.jpg, moved-aside new paths). Moves every `cover.*` image in `folder`, and in each song dir other than `folder` whatever `covers.find_folder_image` picks (repeat until None). Writes via `.cover.jpg.part` then replace. Aside names: `<YYYYmmdd-HHMMSS>-<folder name>-<file name>`, unique.
- `shares_folder(conn, album_key: str, folder: Path) -> bool`: a track of another album has `album_dir(path) == folder`.

- [ ] Tests: prepare shrinks a 3000×1000 PNG to 1500×500 JPEG; rejects b"not a picture"; place with existing cover.png + folder.jpg: cover.png moved aside, folder.jpg stays, `find_folder_image(folder)` is the new cover.jpg; place with an existing cover.jpg: old one's bytes are in aside_dir; disc folder CD1 with front.jpg: moved aside; shares_folder true/false.
- [ ] Fail, implement, pass, commit.

### Task 3: tagwrite.embed_cover

**Files:** Modify `src/shelf/tagwrite.py` (shared safe-copy helper used by `write_tags` and the new function). Test: `tests/test_tagwrite.py`.

**Interfaces — Produces:** `embed_cover(path: Path, jpeg: bytes) -> None`, raises TagWriteError; after it, `tags.read_tags(path).has_art` and `tags.embedded_art(path) == jpeg`.

- [ ] Tests: for mp3, flac, m4a, ogg, opus made with ffmpeg: embed then has_art and the bytes read back; other tags unchanged; a .wma (or .wav without id3? use wma via ffmpeg) raises with "can’t hold a cover" and the file's bytes are unchanged; existing `write_tags` tests still pass.
- [ ] Fail, implement (ID3 APIC type 3 mime image/jpeg; MP4Cover FORMAT_JPEG; FLAC `add_picture`; Ogg base64 Picture block), pass, commit.

### Task 4: API and the job

**Files:** Modify `src/shelf/app.py` (tag routes), `src/shelf/tagedit.py` (TagJob). Test: `tests/test_tagedit_api.py`.

**Interfaces:**
- Consumes Tasks 1–3.
- Produces routes: `POST /api/admin/tags/cover` (raw image body) and `POST /api/admin/tags/cover/mbid` (`{"mbid"}`) → `{"cover": token, "image": "api/admin/tags/cover/<token>"}`; `GET /api/admin/tags/cover/{token}` (image/jpeg). Staged at `<data_dir>/tag-covers/<token>.jpg`, token = sha1 of the JPEG [:20]; files older than a day removed when staging. `POST /api/admin/tags/album/{id}` body may carry `"cover": token` (400 "Pick the cover again" when unknown). `GET /api/admin/tags/album/{id}` adds `"cover"` (the album's cover version).
- `TagJob.start(kind, edits, user_id, rename=None, cover: CoverEdit | None = None)`; `CoverEdit(track_ids: list[int], jpeg: bytes)`. Job order: tag writes; then cover: album key/folder from the first track id now, drop its found override (`coverfix.override_path`) and `covers_kept` row; folder picture via `albumcover.place` or, when `shares_folder`, `coverfix.save`; embed into those tracks with `has_art = 0`; rescan everything written; follow albums; rebuild albums; `covers.bump` the album's new cover_src; a `tag_edits` row field "cover". total = edits + 1 + art-less songs; failures go to `failed`.

- [ ] Tests (library fixture, a copy in tmp only): non-admin gets 403 on the three new routes; non-picture → 400; cover-only save starts a job, then cover.jpg exists in the folder, songs without art have it, `/api/albums/{id}` cover version changed and `/api/albums/{id}/cover` serves the new colour; replacing again (same path) changes the version again and the old cover.jpg is in covers-replaced; songs with art keep their own; a stale token → 400; shared folder → no cover.jpg, album still shows the new cover; save with album rename and cover together → renamed album has the cover.
- [ ] Fail, implement, pass; run test_tagedit*.py and test_tagwrite.py; commit.

### Task 5: The page

**Files:** Create `src/shelf/web/js/coverpick.js` (the MusicBrainz chooser moved out of admin.js, taking `onPick(choice)`); modify `admin.js` (use it), `tagedit.js`, `api.js` (`tagStageCover(file)`, `tagStageCoverMbid(mbid)`), `style.css` (`.tags-cover`), `sw.js` CACHE bump. Test: `tests/browser/tags_check.py`.

**Interfaces — Consumes:** Task 4 routes. `pickCover(albumId, title, { onPick, own })` where `onPick({mbid} | {own: true})` returns a promise; own button only when `own` is true (Library health).

- [ ] Browser checks: the album page shows a cover image and both buttons; uploading a PNG via the file input shows the staged picture, Save reads "Save cover"; Cancel brings the old cover back; Save writes it (cover.jpg exists in the test library folder; the page's thumbnail URL changed); a non-picture upload toasts the server's message and leaves Save off; Library health's Choose cover still opens (existing checks).
- [ ] Fail, implement, pass; run `node --test tests/js/` and the full tags_check; commit.

### Task 6: Docs

- [ ] README tag editor paragraph and docs/FEATURES.md 2.1.6 entry; commit and push.
