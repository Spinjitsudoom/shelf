# Shelf Radio dial Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Shelf Radio's dial tunes between genre and decade stations (with Your station first), on web and Android.

**Architecture:** The server lists the dial's stations in `/api/home` (from Browse's genre and decade
facts, cached like Browse) and `/api/radio` learns `genre=` and `decade=`. The web and Android apps
draw a band switch over a draggable dial that snaps to stations and starts a station's radio after it
rests on it.

**Tech Stack:** FastAPI (Python 3.14), vanilla JS web app, Kotlin Compose (android/).

**Spec:** docs/superpowers/specs/2026-12-21-radio-dial-design.md

## Global Constraints

- Bands: Genres and Decades only. Your station is the first stop on both, only when the person has plays.
- Genre order on the dial (only those with at least `browse.TILE_MIN` songs): Ambient, Classical, Soundtrack, Jazz, Blues, Soul, Gospel, R&B, Funk, Hip Hop, Dance, Electronic, Pop, Latin, Reggae, World, Folk, Country, Indie, Rock, Punk, Metal.
- Decades: those with at least `browse.TILE_MIN` songs, oldest first, named by `browse.decade_name(d, short=True)` ("80s", "2010s").
- A station starts ~550 ms after the dial rests on it; stations passed while turning play nothing. Opening Home never starts music.
- A plain vertical mouse wheel scrolls the page; only sideways scroll or Shift+wheel turns the dial.
- Radio names: "Metal Radio", "80s Radio"; Your station is song radio from the last played song (today's behaviour).
- The band and station are remembered per device (web: localStorage `shelf.radioDial`; Android: SharedPreferences).
- Ruling (plan): LB / RB already skip songs in console mode, so they keep that; the band switch is two ordinary buttons the controller moves to and presses with A. Left / right on the focused dial turn it.
- Every web change bumps `CACHE` in src/shelf/web/sw.js. Android parity: same dial in HomeB2.kt.

## Review Focus

- A library with no genre or decade reaching TILE_MIN: the dial shows Your station only (or nothing for a new listener), no empty band switch.
- A remembered station that no longer exists (library changed): the dial falls back to that band's first stop.
- `/api/radio?genre=` for a genre with no songs: 404, and the app shows the error as a toast without changing what's playing.
- Turning the dial while something else plays: nothing changes until the dial rests; resting on the station already playing doesn't restart it.
- Console mode: focus can leave the dial with up / down; left / right never move focus out of it sideways.

---

### Task 1: Stations and genre/decade radio on the server

**Files:**
- Modify: `src/shelf/browse.py` (add `DIAL_GENRES`, `dial_stations`)
- Modify: `src/shelf/app.py` (`/api/home` adds `stations`; `/api/radio` takes `genre`, `decade`)
- Test: `tests/test_radio_dial.py` (new; fixture like tests/test_home_b2.py's `b2`)

**Interfaces:**
- Produces: `browse.DIAL_GENRES: list[str]` (the order above);
  `browse.dial_stations(tracks, genres_of, score) -> dict` returning
  `{"genres": [{"key": "genre:<norm>", "name": str, "genre": str, "artists": [≤3 names]}],
    "decades": [{"key": "decade:<d>", "name": str, "decade": int, "artists": [≤3 names]}]}`.
- `/api/home` JSON gains `"stations"`: that dict, each band starting with
  `{"key": "you", "name": "Your station", "track": <id of home.radio[0]>, "artists": [≤3 from home.radio]}` when `home.radio` is non-empty.
- `/api/radio?genre=<name>` / `?decade=<year>` → the usual radio JSON (`name`, `description`, `tracks`, …).

- [ ] **Step 1: Write the failing tests** in `tests/test_radio_dial.py`:
  - `test_dial_lists_genres_in_dial_order_and_decades_oldest_first`: library with Metal, Rock and Pop songs (≥ TILE_MIN each) and one genre under TILE_MIN; `[s["name"] for s in stations["genres"][1:]] == ["Pop", "Rock", "Metal"]`; the small genre is absent; decades ascend; `stations["genres"][0]["key"] == "you"`.
  - `test_new_listener_has_no_your_station`: no plays → no `"you"` entry in either band.
  - `test_genre_radio_stays_in_the_genre`: `GET /api/radio?genre=metal` → 200, every track's genre is Metal, `name == "Metal Radio"`.
  - `test_decade_radio`: `GET /api/radio?decade=1980` → every track's year in 1980–1989, `name == "80s Radio"`.
  - `test_radio_for_a_genre_with_no_songs_is_404`, and `?decade=1985` → 400.
- [ ] **Step 2: Run** `uv run pytest tests/test_radio_dial.py -q` → all FAIL (no `stations`, radio 400).
- [ ] **Step 3: Implement** `dial_stations` from `genre_tiles` / `decade_tiles` (reorder genres by `DIAL_GENRES`; artists via `top_artists(slice_songs(...), score, 3)`); in `/api/home`, read it through `_browse_remember(("stations", *f["stamp"]), ...)` with `_browse_facts(me_id)`; in `/api/radio`, `genre`/`decade` go through `_slice_of`, pool = `browse.slice_songs(...)`, seeds = the pool's songs with score > 0 (else 30 random from the pool), picks = `_recommend(seeds, pool, rng.randrange(1, 10**6), limit)`, shuffled; title from `_slice_words`, "<title> Radio", description "Songs from your shelf’s <words>".
- [ ] **Step 4: Run** the new tests and `tests/test_home_b2.py tests/test_mixes.py` → PASS.
- [ ] **Step 5: Commit** "Shelf Radio dial: stations in Home, genre and decade radio".

### Task 2: The dial on the web

**Files:**
- Modify: `src/shelf/web/js/views.js` (`radioHtml`, `wireRadio` → dial), `src/shelf/web/js/main.js` (route `#/radio/genre|decade/…`),
  `src/shelf/web/js/gamepad.js` (left / right on a focused `[data-dial]`), `src/shelf/web/style.css`, `src/shelf/web/sw.js`
- Test: `tests/browser/home_check.py` (rework the dial checks)

**Interfaces:**
- Consumes: `home.stations` (Task 1); `api.radio(kind, value)` with kind `"genre" | "decade" | "track"`.
- The dial: `<div class="radio-dial" data-dial tabindex="0" role="slider">` holding a track of
  `<button class="dial-station" data-key=…>`; the switch: `<div class="radio-bands" role="radiogroup">` with
  `<button data-band="genres|decades" role="radio">`, hidden when a band would only hold Your station.

- [ ] **Step 1: Rework the browser checks** (fail first):
  - `test_home_has_radio_shelf_and_picks`: `.dial-station` count = 1 + genres with ≥ TILE_MIN songs in the fixture (give the fixture's artists two genres, Rock and Metal, 20+ songs total each by copying more files, or lower nothing and assert on whatever `stations` the API returns: count equals `len(api stations.genres)`).
  - `test_resting_on_a_station_plays_its_radio`: dispatch ArrowRight on `[data-dial]`; after 1.5 s the player isn't empty and the queue context label ends with " Radio"; a second ArrowRight then ArrowLeft back within 300 ms doesn't change the playing context.
  - `test_band_switch_keeps_each_bands_place`: flip to Decades and back: the Genres station is the one left.
  - `test_vertical_wheel_doesnt_turn_the_dial`: a `wheel` event with deltaY 300 over the dial leaves `aria-valuetext` unchanged.
  - phone width: the dial and switch fit 390 px with no horizontal page scroll.
- [ ] **Step 2: Run** `uv run pytest tests/browser/home_check.py -q` → the reworked checks FAIL.
- [ ] **Step 3: Implement** the dial as in the prototype (https://claude.ai/artifact/8HWmmfFE7GZe5C6axngzRY): pointer drag with flick, sideways wheel / Shift+wheel, arrow keys, tap a station; "Between stations" / "Tuning to X…" while moving; 550 ms rest → fetch and `player.playList(m.tracks, 0, {context: {label: m.name, href: "#/radio/<kind>/<value>"}})`, skipped when that context is already playing; knob plays / pauses; remember `{band, genres, decades}` in localStorage `shelf.radioDial` (try/catch), falling back to the band's first stop. In gamepad.js, when the focused element matches `[data-dial]`, left / right dispatch ArrowLeft / ArrowRight keydown on it instead of moving focus. main.js route `radio` keeps the kind when it is artist, genre or decade (else track). Bump `CACHE`.
- [ ] **Step 4: Run** the browser checks and `tests/browser/browse_check.py` (console moves) → PASS.
- [ ] **Step 5: Commit** "Shelf Radio dial on the web: Genres and Decades, tune by turning".

### Task 3: The dial on Android

**Files:**
- Modify: `android/app/src/main/java/app/shelf/data/Models.kt` (`Home.stations`), `data/ShelfApi.kt` (`radio(genre, decade)`),
  `ui/browse/HomeB2.kt` (`ShelfRadio`), `ui/browse/HomeScreen.kt`, `ui/AppNav.kt`

**Interfaces:**
- `@Serializable data class Station(val key: String, val name: String, val genre: String? = null, val decade: Int? = null, val track: Int? = null, val artists: List<String> = emptyList())`
- `@Serializable data class Stations(val genres: List<Station> = emptyList(), val decades: List<Station> = emptyList())`; `Home.stations: Stations = Stations()`.
- `ShelfApi.radio(track: Int? = null, artist: String? = null, genre: String? = null, decade: Int? = null)`.
- `ShelfRadio(stations: Stations, crowd: Boolean, playingLabel: String?, onStation: (Station) -> Unit)`; AppNav's `onStation` fetches the radio and plays it with `PlayContext(m.name, "radio/<kind>/<value>")`.

- [ ] **Step 1:** Implement: band switch (two-segment row), a dial drawn on a Canvas of ticks with station labels, horizontal drag + fling, snapping with `Animatable`, "Between stations" title while moving, `LaunchedEffect(restingIndex)` with `delay(550)` → `onStation`; remember band and station keys in SharedPreferences `shelf.radioDial`. An older server without `stations` keeps today's song dial.
- [ ] **Step 2: Run** `sh ./gradlew :app:compileDebugKotlin` → BUILD SUCCESSFUL.
- [ ] **Step 3: Commit** "Shelf Radio dial on Android".

### Finish

- [ ] Update docs/FEATURES.md (Home B2 section: the dial); full suite `uv run pytest tests -q`; build 2.1.7-test7 and install on the owner's server (192.168.0.14) as before.
