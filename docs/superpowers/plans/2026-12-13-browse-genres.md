# Browse all, genre and decade pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Browse all page of genre, decade and library tiles, and genre/decade pages with their own mixes, on web, desktop and Android.

**Architecture:** A pure `browse.py` works out tiles, pages and mixes from the catalog snapshot, `genres.song_genres` and `mixes.affinity`; app.py serves them (cached) and answers the mixes' keys through `/api/mixes/{key}` so every mix page works unchanged. The web app and the native Android app draw the same JSON.

**Tech Stack:** Python/FastAPI, plain ES modules, Kotlin/Compose.

**Spec:** docs/superpowers/specs/2026-12-13-browse-genres-design.md

## Global Constraints

- Tiles: genres = picks.UMBRELLAS with ≥ 20 songs (picks.UMBRELLA_MIN), most first; decades ≥ 20 songs, oldest first.
- Mixes: ≥ 5 songs to show; Mix and Deep Cuts 50 songs, new every day; Deep Cuts = not played in 180 days or never.
- Rows: artists and albums up to 30; top songs 10; Near up to 12 (narrower up to 6, ≥ 5 songs).
- Mix key `g.<kind>.<decade or 0>.<base64url genre, no padding>`; kinds mix, deep, new, faves.
- Text on tiles is white; tile colours darkened to ≥ 4.5:1 against white.
- No AI models. Android parity. Commits carry no co-author lines.

## Review Focus

- A genre with "&" or spaces ("r&b", "hip hop") round-trips through page routes and mix keys.
- A library with no year tags: no Decades group, no by-decade row, no crash.
- A new person with no plays or hearts: pages still fill (Mix from a day's sample; Favourites hidden).
- A mix key for a genre that no longer has songs: 404 "This mix isn't around today", not 500.
- Album colour missing or very light: tiles fall back or darken; text stays readable.

---

### Task 1: browse.py

**Files:** Create `src/shelf/browse.py`, `tests/test_browse.py`.

**Interfaces (produces):**
- `decade_of(year) -> int | None`, `decade_name(d, short=False) -> str` ("1990s" / "90s", "2000s").
- `mix_key(kind, genre, decade) -> str`, `parse_key(key) -> (kind, genre, decade) | None`.
- `in_slice(song, genres_of, genre, decade) -> bool`, `slice_songs(tracks, genres_of, genre, decade) -> list`.
- `genre_tiles(tracks, genres_of, score) -> list[{genre, name, songs, albumId}]`, `decade_tiles(tracks, score) -> list[{decade, name, songs, albumId}]` (lead albums distinct across tiles, covers preferred).
- `title(genre_name, decade) -> str` ("Rock", "1990s", "90s Rock").
- `top_artists(songs, score, n)`, `top_albums(songs, score, n) -> [album_id]`, `top_songs(songs, score, n)`.
- `make_mix(kind, songs, score, last_played, liked_at, now, rng, recommend) -> list[song]`.
- `breakdown_decades(songs)`, `breakdown_genres(songs, genres_of)`, `near(genre, tracks, genres_of, names, n)`.

Tests: each function on a hand-built song list (rows as dicts): slices with tag and narrower genres, decades without years, lead albums distinct, mixes' rules (Deep skips recent plays, New newest first, Faves newest heart first, Mix without plays non-empty), keys round-trip "r&b" and "hip hop".

### Task 2: API

**Files:** Modify `src/shelf/app.py`; create `tests/test_browse_api.py`.

- `GET /api/browse` → `{genres: [tile], decades: [tile], library: {albums, recent, artists}}`, tile = `{genre|decade, name, songs, color, cover: {albumId, cover} | null}`.
- `GET /api/browse/page?genre=&decade=` → `{kind, title, genre, decade, color, cover, songs, mixes: [mix summary], artists: [{name, coverAlbumId, cover}], albums: [album_json], tracks: [track_json], slices: [tile + genre + decade], near: [tile]}`; 404 when no songs; 400 when neither given.
- `/api/mixes/{key}`: `g.` keys answered from the browse mixes (cached per person, day, library stamp, likes count).
- Tests on the genre_library fixture style (three genres, years 1985/1995/2005): tiles, page rows, mix via key, 404s, r&b key.

### Task 3: Web

**Files:** `web/js/browse.js` (new: tiles, Browse page, Made for you page, genre page), `views.js` (search empty state uses the shared tiles), `main.js` (routes browse, made, genre, decade), `index.html` (grid button → `#/browse`), `style.css`, `sw.js` (cache bump + browse.js), `js/util.js` or browse.js `tileColor(hex)`, `tests/js/browse.test.mjs`, `tests/browser/browse_check.py`.

### Task 4: Android

**Files:** `data/Models.kt`, `data/ShelfApi.kt`, `ui/browse/BrowseScreens.kt` (new), `ui/search/SearchScreen.kt` (tiles when empty), `ui/AppNav.kt` (routes), unit tests for `tileColor` and route encoding.

### Task 5: Docs, test build, install, polish

README/FEATURES entries; test/2.1.6-test9 build; install on the server; check pages there against the real library; fix what's off.
