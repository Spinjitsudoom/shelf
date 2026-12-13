# Song details from MusicBrainz Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fill tag-editor fields from MusicBrainz (a button per field), and fill the library's empty fields into the files after scans when the album is a sure match.

**Architecture:** `mbtags.py` (pure: search, fetch, pair songs to tracks, sure-match test, values); `mbfill.py` (the after-scan pass: which albums have gaps, remembered checks, writes through `TagJob` as user 0); routes in `app.py`; buttons and chooser in `tagedit.js`; switch, progress and recent changes in the Edit tags group.

**Tech Stack:** Python/FastAPI/SQLite, mutagen (via tagwrite), plain ES modules.

**Spec:** docs/superpowers/specs/2026-12-13-musicbrainz-tags-design.md

## Global Constraints

- Every MusicBrainz request goes through `releases.mb_fetch` (one a second, busy answers waited out).
- Sure = base title equal, artist equal (coverfix.good_match rules), score ≥ 90, track count == song count, every song pairs with a track within 3 s.
- Scans write only empty fields, never the album title; history rows `tag_edits.user_id = 0`.
- Year = release group's first release year. Disc only when the release has more than one medium.
- Commits: no Co-Authored-By / Generated-with lines (owner rule). Push to main after each task.
- Tests never point at real music folders.

## Review Focus

- A busy/unreachable MusicBrainz in the after-scan pass: the album is not marked checked; the pass goes on to the next later (test in Task 4).
- An album retagged by the pass itself must not be looked up again (signature after write) (Task 4).
- Tag job busy (an admin save running) when the pass wants to write: it waits, doesn't drop the album (Task 4).
- Release track lengths missing (null) in MusicBrainz: not sure (Task 1).
- Two songs pairing to the same track (duplicate titles, no track numbers): not sure (Task 1).

---

### Task 1: mbtags.py — search, fetch, pair, sure, values

**Files:** Create `src/shelf/mbtags.py`; Test `tests/test_mbtags.py`

**Interfaces — Produces:**
- `search(title: str, artist: str | None, get=None) -> list[dict]`: releases best first, each `{"id", "title", "artist", "year", "country", "format", "tracks", "score"}`. Query `release:"<base title>"` plus ` AND artist:"<artist>"` unless artist is missing/Unknown/Various; `limit=10`.
- `fetch(release_id: str, get=None) -> dict`: `{"id", "title", "artist", "groupId", "year", "discs": int, "tracks": [{"disc": int, "no": int|None, "title", "artist", "length": float|None}]}` from `release/<id>?inc=recordings+artist-credits+release-groups`. `year` from `release-group.first-release-date`, else the release date.
- `group_genres(group_id: str, get=None) -> list[str]`: `release-group/<id>?inc=genres`, most votes first.
- `pair(songs: list[dict], release: dict) -> dict[int, dict]`: song `{"id","title","track_no","disc_no","duration"}` → its track. By (disc, number) when every song has a track number (missing disc = 1); else by folded title. A track taken twice, or not found: that song is left out.
- `is_sure(title: str, artist: str, cand: dict, songs: list[dict], release: dict) -> bool`.
- `find_sure(title, artist, songs, get=None) -> dict | None`: search, keep candidates passing title/artist/score/count, fetch up to 3, first `is_sure` wins.
- `spell_genre(name: str, known: list[str]) -> str`: library spelling if `genres.norm` equal, else each word capitalised.
- `album_values(release, genres: list[str], known: list[str]) -> dict`: `{"album","album_artist","year","genre"}` (genre None when no genres).
- `song_values(release, pairs: dict[int, dict], genre: str|None) -> dict[int, dict]`: `{"title","artist","track_no","genre"}` plus `"disc_no"` when `release["discs"] > 1`.

- [ ] **Step 1: tests** with JSON fixtures built in the test file (`get` fake returning bytes by URL):
  `test_search_lists_releases_best_first`, `test_fetch_reads_tracks_discs_and_original_year`,
  `test_pair_by_numbers_then_titles`, `test_pair_leaves_out_a_track_taken_twice`,
  `test_sure_needs_same_count_and_lengths` (2 s songs vs 2000 ms tracks → True; 9000 ms → False; null length → False; one track more → False),
  `test_find_sure_skips_a_reissue_with_bonus_tracks`, `test_genre_spelled_as_the_library_has_it` ("hip hop" with known "Hip-Hop" → "Hip-Hop"; "hard rock" → "Hard Rock"),
  `test_disc_only_for_several_discs`.
- [ ] **Step 2:** run `uv run pytest tests/test_mbtags.py` → FAIL (no module).
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run → PASS. Commit "MusicBrainz tags: find an album's release and its details".

### Task 2: The page's lookup route

**Files:** Modify `src/shelf/db.py` (table), `src/shelf/app.py`; Test `tests/test_mbtags_api.py`

**Interfaces — Produces:**
- Table `mb_albums(album_key TEXT PRIMARY KEY, release_id TEXT, picked INTEGER NOT NULL DEFAULT 0, sig TEXT, checked_at REAL)`.
- `GET /api/admin/tags/album/{id}/musicbrainz[?release=<mbid>]` (admin only):
  - with `release` (36-char id, else 400): fetch it, remember it (`picked=1`), answer values;
  - else: the album's Album Id tag (`albums.extra` → `album_mbid`), else the remembered release, else `find_sure`; any of them → values;
  - else `{"choices": search(...)}` (title-only search when the artist is Unknown); empty list allowed.
  - Values answer: `{"release": {"id","title","artist","year"}, "album": {"album","albumArtist","year","genre"}, "songs": {"<song id>": {"title","artist","trackNo","discNo"?,"genre"}}}` — page keys, songs that didn't pair absent.
  - `releases.Busy` → 503 "MusicBrainz is busy: try again in a minute"; URLError/OSError → 502 "Couldn’t reach MusicBrainz".

- [ ] **Step 1: tests** (monkeypatch `mbtags._get`): `test_sure_release_gives_values`, `test_unsure_gives_choices`, `test_picked_release_is_remembered` (second call without `release` uses it), `test_bad_release_id_400`, `test_busy_503`, `test_not_admin_403`.
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** run → PASS. Commit "Tag editor: look up an album on MusicBrainz".

### Task 3: Buttons and chooser on the album page

**Files:** Modify `src/shelf/web/js/tagedit.js`, `src/shelf/web/js/api.js`, `src/shelf/web/style.css`, `src/shelf/web/sw.js` (cache bump); Test `tests/browser/tags_check.py`

- `api.tagMusicBrainz(albumId, release?)`.
- A `.tags-mb` icon button (`data-mb="<field>"`, `aria-label="Fill <Label> from MusicBrainz"`) in each album field label and each song column header (not the format column).
- Press: if no release loaded for the page, call the route; `choices` → a chooser dialog (list: title, artist · year · country · format · N tracks; pick calls again with `release`); none → toast "MusicBrainz doesn’t know this album". Then set the inputs' values for that field (album field, or that column for paired songs) and `count()`. Toast "Filled N of M songs" when some songs didn't pair. The release stays for later presses until Cancel or Save.
- Browser check `test_musicbrainz_fills_a_column` (route mocked with Playwright `page.route`): press Title's button → inputs change and are marked changed, Save label counts them.
- Commit "Tag editor: a MusicBrainz button on every field".

### Task 4: The after-scan pass

**Files:** Create `src/shelf/mbfill.py`; Modify `src/shelf/app.py` (start it after scans, routes), `src/shelf/tagedit.py` if needed; Test `tests/test_mbfill.py`

**Interfaces — Produces:**
- `enabled(conn) -> bool` / `set_enabled(conn, on: bool)` (meta `mb_fill`, default on).
- `signature(songs) -> str`: sha1 over sorted (path, size, mtime).
- `gaps(album_row, songs) -> set[str]`: fields among title (== file stem), artist ("Unknown Artist"), album_artist (None), track_no, year, genre (None); disc_no counted later (only for multi-disc releases).
- `fill_edits(songs, release, values: dict[int, dict], album_vals: dict) -> list[tagedit.FileEdit]`: only empty fields; disc_no only if release has >1 disc and the song has none.
- `class Filler(cfg, tag_job, get=None)`: `start()` (no-op if running or off), `state = {"running","done","total","current"}`, `wait()`. For each album with gaps whose `mb_albums.sig` differs (or no row): look up (Album Id tag → remembered → `find_sure`), build edits, start `tag_job` (kind "musicbrainz", user 0); when it returns False (busy) wait 2 s and try again (give up after 10 min: leave unchecked); after the job, store the new signature from the rescanned rows; no match → store signature (checked). `releases.Busy`/network error → leave unchecked, go on. Stops between albums when switched off or the app stops.
- `ScanManager.on_after` hook or reuse `on_scanned`: the pass starts after every scan (not only ones that changed something, so the first pass happens).
- Routes: `GET /api/admin/tags/musicbrainz` → `{"on", "running", "done", "total", "recent": [{"title","path","field","old","new","at"}] (last 200, user_id 0)}`; `PUT /api/admin/tags/musicbrainz {"on": bool}` (on → start).

- [ ] **Step 1: tests**: `test_gaps_found`, `test_fill_writes_only_empty_fields` (a song with genre keeps it; year empty gets filled; file read back), `test_checked_album_not_looked_up_again` (second pass makes no requests), `test_own_writes_dont_bring_it_back`, `test_busy_musicbrainz_leaves_album_unchecked`, `test_waits_for_a_running_tag_job`, `test_switch_off_stops`, `test_routes_show_recent_changes`.
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS + full suite. Commit "MusicBrainz fills missing details after scans".

### Task 5: Admin switch, progress, recent changes; docs

**Files:** Modify `src/shelf/web/js/tagedit.js` (`mountTagSearch` box gets a section), `api.js`, `style.css`, `sw.js`; `README.md`, `docs/FEATURES.md`; Test `tests/browser/tags_check.py`

- Section under the search: switch "Fill in missing details from MusicBrainz after scans", a line "Looking up N of M albums…" while running (polled every 3 s while shown), and "Recent changes from MusicBrainz" (collapsed `<details>`, rows "Title — Year: (empty) → 1997").
- Browser check `test_musicbrainz_switch_turns_off`.
- README "Edit tags" paragraph; FEATURES 2.1.6 entry.
- Commit "Admin: MusicBrainz fill switch and its changes; docs".
