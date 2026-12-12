# Genre picks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let each person set genres to More or Less, and have that lean steer Home's suggestion rows, Shelf Mixes, Discover, radio, playlist suggestions and Autoplay. The picker is offered once at first sign-in and lives in Settings, on the web, desktop and native Android.

**Architecture:** A pure module `src/shelf/picks.py` holds the umbrella genres, the matching rule and the per-song lean. The server stores picks per person (`genre_picks`) and serves them at `/api/me/genres`. The shared recommender `_recommend` adds the lean to its score, as it already does for skips. `mixes.daily_mixes` scales artist weights by it, and Home adds "Because you like <genre>" rows. The web app gets `js/genres.js`, used by a first-run dialog and a Settings group. The Android app gets a `GenresScreen`.

**Tech Stack:** Python 3 / FastAPI / SQLite, pytest; plain ES modules, node tests, Playwright browser checks; Kotlin / Jetpack Compose, JUnit.

**Spec:** docs/superpowers/specs/2026-12-12-genre-picks-design.md

## Global Constraints

- Lean values: More **+1.5** and Less **−3.0** on `_recommend`'s score. Artist weight in Shelf Mixes ×**1.5** (More) and ×**0.3** (Less).
- Umbrellas (display names): Rock, Metal, Pop, Hip Hop, Electronic, Dance, R&B, Soul, Funk, Jazz, Blues, Country, Folk, Punk, Indie, Classical, Reggae, Latin, Soundtrack, World, Gospel, Ambient. An umbrella is shown at **≥20** matching songs. Up to **24** narrower genres per umbrella, each at **≥5** songs, most songs first.
- Match rule: the pick equals the genre, or appears in it as whole space-separated words, after `genres.norm`.
- The most specific pick wins (most words). Equal-specificity picks that disagree cancel out.
- Home: a "Because you like <Name>" row for each More pick matching **≥4** albums, at most **3** a day (rotated by the day seed).
- Autoplay: no Less penalty on a song that shares a genre with the songs the person chose (`start_genres`).
- Blend never uses picks.
- Copy:
  - Settings group title: "Your genres".
  - Its explanation: "More plays it more in your mixes, Home and Autoplay. Less plays it less; music you choose yourself always plays."
  - First-run heading: "What do you like?"
  - First-run buttons: "Done" and "Skip".
- Commit and push each task to main. No Co-Authored-By or Generated-with trailer (owner rule). Never point tests at real music folders. Close or mute headless test tabs.

## Review Focus

1. Someone with no plays and no picks: Home and Mixes must be exactly as before. Covered by a test in Task 3: picks empty → `daily_mixes` output unchanged.
2. Autoplay after choosing a song from a Less genre must keep following that genre. Covered by a test in Task 3.
3. Saving picks must change today's Mixes and Home rows straight away (the caches are keyed by the picks stamp). Covered by a test in Task 3.
4. A pick no longer in the library (genre removed by a tag edit) must not break the picker or scoring. It is kept, shown under "Other picks" in Settings, and scoring ignores it harmlessly. Covered by a test in Task 2.
5. Blend opened by person A must not use A's picks. Covered by a test in Task 3.

---

### Task 1: picks.py — umbrellas, matching, lean

**Files:**
- Create: `src/shelf/picks.py`
- Test: `tests/test_picks.py`

**Interfaces:**
- Produces:
  - `UMBRELLAS: list[str]` (display names, in the order above)
  - `MORE = 1.5`, `LESS = -3.0`
  - `matches(pick: str, genre: str) -> bool` (both already normed)
  - `lean_of(song_genres: frozenset[str], picks: dict[str, int]) -> float` (returns MORE, LESS or 0.0; memoised per (frozenset, picks signature))
  - `artist_mult(leans: list[float]) -> float` (1.5 when more than half are >0, 0.3 when more than half are <0, else 1.0)
  - `picker(rows, genres_of: Callable[[row], frozenset[str]], names: dict[str, str], picks: dict[str, int]) -> dict` returning `{"umbrellas": [{"genre","name","songs","pick","narrower":[{"genre","name","songs","pick"}]}], "other": [{"genre","name","pick"}]}`. `names` maps normed → display name, from `genres.library_genres`. `other` lists picks matching no umbrella or narrower genre shown.

- [ ] **Step 1: Write the failing tests** in `tests/test_picks.py`:
  - `test_matches_whole_words`: `matches("metal","thrash metal")`, `matches("hip hop","southern hip hop")`, `matches("rock","rock")` and `matches("pop","k pop rock")` are True. `matches("metal","metalcore")` and `matches("hip hop","hip")` are False.
  - `test_lean_more_less_and_none`: picks `{"metal":1}` gives "thrash metal" → 1.5. Picks `{"country":-1}` gives {"country"} → −3.0. Genres matching no pick give 0.0, and an empty frozenset gives 0.0.
  - `test_most_specific_pick_wins`: picks `{"rock":-1,"punk rock":1}` gives {"punk rock"} → 1.5 and {"hard rock"} → −3.0.
  - `test_equal_picks_cancel`: picks `{"metal":1,"country":-1}` gives {"metal","country"} → 0.0.
  - `test_artist_mult`: `[1.5,1.5,0]` → 1.5, `[-3,-3,0]` → 0.3, `[1.5,-3]` → 1.0, `[]` → 1.0.
  - `test_picker_lists_umbrellas_with_enough_songs`:
    - Rows: 25 songs `{"metal"}`, 6 `{"thrash metal"}`, 4 `{"doom metal"}`, 10 `{"jazz"}`; `genres_of = lambda r: r["g"]`.
    - Metal is shown with songs=31, and its narrower list holds only "thrash metal" (doom has 4 < 5).
    - Jazz (10 < 20) is not shown.
    - Pick `{"thrash metal":1}` shows as pick 1 on the narrower entry.
    - Pick `{"polka":-1}` lands in `other`.
- [ ] **Step 2: Run** `uv run pytest tests/test_picks.py -q`. Expected: FAIL (no module `shelf.picks`).
- [ ] **Step 3: Implement `src/shelf/picks.py`** with a docstring explaining the rules in the house style. The umbrella key is `genres.norm(name)`: "R&B" norms to "r&b", which is fine. Memoise `lean_of` with a dict keyed by `(song_genres, tuple(sorted(picks.items())))`, capped at 200k entries.
- [ ] **Step 4: Run** `uv run pytest tests/test_picks.py -q`. Expected: all pass.
- [ ] **Step 5: Commit** "Genre picks: umbrellas, matching and each song's lean" and push.

### Task 2: Storage and the /api/me/genres endpoints

**Files:**
- Modify: `src/shelf/db.py` (table and column), `src/shelf/app.py` (`_me_json`, endpoints, `_my_picks`)
- Test: `tests/test_picks_api.py`

**Interfaces:**
- Consumes: `picks.picker`, `genres.song_genres`, `genres.library_genres`, `releases.artist_genres(cfg.db_path)`.
- Produces:
  - Table `genre_picks(user_id INTEGER NOT NULL, genre TEXT NOT NULL, lean INTEGER NOT NULL, at REAL NOT NULL, PRIMARY KEY(user_id, genre))`. Add it to the schema with a one-line comment, after `feedback`.
  - Column `users.genres_asked INTEGER NOT NULL DEFAULT 0`, via `_add_column` beside share_activity.
  - `_me_json` gains `"genresAsked": bool`.
  - `_my_picks(me_id) -> tuple[dict[str,int], tuple]` returns (picks, stamp), where stamp = (count, max at).
  - `GET /api/me/genres` returns `picker(...) | {"asked": bool}`.
  - `PUT /api/me/genres` with body `{picks: {genre: 1|-1|0}}`:
    - it replaces all of this person's picks;
    - genres are normed, and 0 is dropped;
    - more than 300 picks → 400 "Too many genres";
    - it also sets genres_asked = 1;
    - it returns the GET shape.
  - `POST /api/me/genres/asked` sets genres_asked = 1 and returns `{"ok": true}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_picks_api.py`. Use a local fixture `genre_client(tmp_path)` that builds its own library with `make_track` and `genre=`: 21 songs "Heavy Metal" over 3 albums by 3 artists, 21 "Country" over 3 artists, and 21 "Jazz". Two seconds per track is fine; reuse one generated file by copying it to keep this fast if needed.
  - `test_genres_lists_umbrellas_and_saves_picks`:
    - GET shows Metal, Country and Jazz with pick 0, and asked is False.
    - PUT `{"metal":1,"country":-1}` is followed by a GET with those picks and asked True.
    - `/api/session` user has genresAsked True.
  - `test_put_replaces_and_zero_clears`: after the PUT above, PUT `{"metal":0}` leaves no picks.
  - `test_asked_without_picks`: POST asked, then GET asked is True and there are no picks.
  - `test_picks_are_per_person`: a second user (made the way test_users.py makes one) sees no picks.
  - `test_removed_genre_pick_lands_in_other` (Review Focus 4): PUT `{"polka":-1}` → GET `other` holds polka.
- [ ] **Step 2: Run** `uv run pytest tests/test_picks_api.py -q`. Expected: FAIL (404 or KeyError).
- [ ] **Step 3: Implement** the table, column, `_me_json` field, `_my_picks` and the three routes, placed after the other `/api/me/...` routes. Picker rows come from `catalog.get(cfg.db_path).songs`, and `genres_of` is `genres.song_genres(r, known)`. The `names` map is `{genres.norm(n): n for n in genres.library_genres(rows, known)}`, with umbrella display names from `UMBRELLAS`.
- [ ] **Step 4: Run** `uv run pytest tests/test_picks_api.py tests/test_users.py -q`. Expected: pass.
- [ ] **Step 5: Commit** "Genre picks: stored per person, /api/me/genres" and push.

### Task 3: Picks steer the recommender, Shelf Mixes and their caches

**Files:**
- Modify: `src/shelf/app.py` (`_recommend`, `_made_for_you` key, `_make_mixes`, Blend call), `src/shelf/mixes.py` (`daily_mixes`)
- Test: `tests/test_mixes.py` (unit), `tests/test_picks_api.py` (API)

**Interfaces:**
- Consumes: `picks.lean_of`, `picks.artist_mult`, `_my_picks`.
- Produces:
  - `_recommend(..., picks: bool = True)`. When True it reads the signed-in person's picks (via `uid()` in a try, like `_turned_down`; none outside a request) and adds `lean_of(theirs, p)` to `s`. The exception: when `fence` and `start_genres` and the lean is < 0 and `theirs & start_genres`, nothing is added.
  - `mixes.daily_mixes(tracks, score, recommend, seed, lean: dict[int, float] | None = None)`:
    - Artist weight is multiplied by `artist_mult([lean.get(t["id"],0) for t in their songs])`.
    - New listener (`not history`): when any lean > 0, only artists whose mult is 1.5 get weight.
    - `lean=None` or `{}` behaves exactly as now.
  - `_make_mixes` passes `lean` (song id → lean, computed from `song_genres` once per song).
  - `_made_for_you`'s cache key gains the picks stamp.
  - Blend calls `functools.partial(_recommend, picks=False)`.

- [ ] **Step 1: Write the failing unit tests** in `tests/test_mixes.py`, using its `lib()`:
  - `test_daily_mixes_without_lean_unchanged`: `daily_mixes(rows, score, fake_recommend, seed, lean={})` equals the call without `lean` (same artists and keys). This is Review Focus 1.
  - `test_less_genre_sinks_artist_out_of_mixes`:
    - Play Sabbath 20×, Maneskin 10× and Slipknot 1×.
    - Lean −3 for all Metal songs.
    - Maneskin's mix now comes first.
    - Sabbath still has a mix (heavy play × 0.3 still beats zero).
  - `test_new_listener_more_picks_build_mixes`: with no plays, a lean of 1.5 on Pop (Ranieri) means the first mix's artists are `["Ranieri"]`.
- [ ] **Step 2: Write the failing API tests** in `tests/test_picks_api.py`, using `genre_client`:
  - `test_less_genre_sinks_in_suggestions`:
    - POST `/api/suggest` with `trackIds` = one Jazz song, `seed` 0 and `limit` 30.
    - Note the mean rank of Country songs.
    - PUT country −1, ask again: every Country song now ranks after every Metal song.
  - `test_more_genre_rises_in_suggestions`: the mirror, with metal +1, so Metal songs come before Country.
  - `test_autoplay_keeps_a_chosen_less_genre` (Review Focus 2):
    - Country set to −1.
    - Call `/api/autoplay` (or whatever the Autoplay endpoint is: find `fence=True` near app.py:4374) with a Country song as the chosen anchor.
    - The first 5 suggestions are mostly Country (≥3).
  - `test_saving_picks_remakes_todays_mixes` (Review Focus 3):
    - Play Metal songs enough to make a mix, and GET `/api/mixes`.
    - PUT metal −1 and country +1, then GET `/api/mixes` again: the list differs (a new Country mix, or reordered mixes).
  - `test_blend_ignores_picks` (Review Focus 5):
    - Two users play.
    - A sets country −1.
    - A's Blend is identical before and after A's PUT.
- [ ] **Step 3: Run** `uv run pytest tests/test_mixes.py tests/test_picks_api.py -q`. Expected: the new tests FAIL.
- [ ] **Step 4: Implement** as in Interfaces:
  - Cache the per-song lean in a dict keyed by the frozenset, like `genre_fit`.
  - Add the `UNKNOWN`-style comment line explaining the lean in `_recommend`'s docstring.
- [ ] **Step 5: Run** `uv run pytest tests/test_mixes.py tests/test_picks_api.py tests/test_autoplay.py tests/test_home_taste.py -q`. Expected: pass.
- [ ] **Step 6: Commit** "Genre picks steer suggestions, Autoplay and Shelf Mixes" and push.

### Task 4: Home — "Because you like" rows, Rediscover and More-like seeds

**Files:**
- Modify: `src/shelf/home.py`, `src/shelf/app.py` (`home()`, `_taste_rows`)
- Test: `tests/test_home_taste.py`, `tests/test_picks_api.py`

**Interfaces:**
- Produces:
  - `home.BASE["genre"] = 44` (between "like" 45 and "recent" 40).
  - `home.genre_seeds(picks: dict[str,int], seed: str, n: int = 3) -> list[str]`: More picks only, sorted, then `random.Random(seed).sample` when there are more than n.
  - `home.seed_artists(taste, seed, n=LIKE_ROWS, less: set[str] = frozenset())`: an artist (folded) in `less` is dropped unless they're in the top 2 by taste.
  - Row key `genre:<normed>`, title `Because you like <Name>` (Name is the umbrella or library display name), kind "genre".
  - Album ids per row:
    - mine = the matching songs the person scores highest (up to 30; without scores, a seeded sample of 30);
    - pool = the other matching songs;
    - `_recommend(mine, pool, …, 150)` → `home.like_albums`-style unique album ids, then mine's albums, up to 14;
    - the row is kept at ≥4;
    - cached in `_like_cache` under `(me_id, seed, "genre:"+g, stamp, picks_stamp)`.
  - Rediscover:
    - query 40 random albums instead of 14;
    - drop albums where more than half the songs lean < 0;
    - keep 14.
  - `_like_cache` keys gain the picks stamp.

- [ ] **Step 1: Write the failing unit tests** in `tests/test_home_taste.py`:
  - `test_genre_seeds_more_only_and_at_most_three`: with five More picks and one Less, you get 3 More picks, the same for the same seed, and a different set for some other seed.
  - `test_seed_artists_skip_less_unless_top_two`: Less artist ranked 3rd is skipped and ranked 1st is kept.
  - `test_genre_rows_sit_below_more_like`: `order(["like:A","genre:metal","recent"], {}, False)` gives `["like:A","genre:metal","recent"]`.
- [ ] **Step 2: Write the failing API test** `test_home_has_because_you_like_rows` in `tests/test_picks_api.py`:
  - PUT metal +1.
  - `/api/home` rows include `{"key":"genre:metal","title":"Because you like Metal"}` with ≥3 albums. The fixture has 3 Metal albums; use ≥3 here and set the row minimum through a module constant `home.GENRE_ROW_MIN = 4`, monkeypatched to 3 in the test.
  - With country −1, `rediscover` holds no Country album.
- [ ] **Step 3: Run** `uv run pytest tests/test_home_taste.py tests/test_picks_api.py -q`. Expected: the new tests FAIL.
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run** the same tests plus `tests/test_api.py tests/test_catalog.py -q`. Expected: pass.
- [ ] **Step 6: Commit** "Home: Because you like rows; Less leaves Rediscover and More like" and push.

### Task 5: Web app — the picker, first run and Settings

**Files:**
- Create: `src/shelf/web/js/genres.js`
- Modify: `src/shelf/web/js/api.js`, `src/shelf/web/js/views.js` (SETTINGS_GROUPS + group), `src/shelf/web/js/main.js` (first run after `maybeShowWhatsNew`), `src/shelf/web/style.css`, `src/shelf/web/sw.js` (CACHE → shelf-shell-v111, add js/genres.js), `tests/js/genres.test.mjs`
- Test: `tests/browser/genres_check.py`

**Interfaces:**
- Consumes: the endpoints from Task 2. The Home rows from Task 4 render through the existing album-row code (check `kind` "genre" draws like "like").
- Produces:
  - `api.genres()`, `api.saveGenres(picks)` and `api.genresAsked()`.
  - `genres.js` exports:
    - `nextPick(v) -> 1 | -1 | 0` (0→1→−1→0);
    - `mountPicker(el, data, {narrower: bool, onChange(picks)})`, which draws `.genre-chip[data-genre][data-pick]` buttons with `aria-pressed` and a visible "More"/"Less" label, and, when `narrower`, an expander per umbrella showing its narrower chips;
    - `maybeAskGenres(session)`, which shows the first-run dialog when `session.user.genresAsked` is false.
  - First-run dialog:
    - heading "What do you like?";
    - one line of copy;
    - umbrella chips only;
    - Done saves via saveGenres; Skip calls genresAsked;
    - closing it any other way counts as Skip.
  - Settings group `["genres","Your genres"]` after "playback", holding the explanation copy, `mountPicker` with narrower, and an "Other picks" list when `other` is non-empty. Saves are debounced 600 ms, with a quiet "Saved" note.
  - Console mode: chips are buttons, so they're focusable. Check the dialog against how console mode handles the What's new dialog.

- [ ] **Step 1: Write the failing node test** `tests/js/genres.test.mjs`: `nextPick` cycles 0→1→−1→0.
- [ ] **Step 2: Run** `node --test tests/js/`. Expected: FAIL (module missing).
- [ ] **Step 3: Write the failing browser checks** in `tests/browser/genres_check.py`, modelled on `tests/browser/tags_check.py`, with a muted test server on a genre-tagged temp library:
  - `test_first_run_asks_once`:
    - a new user signs in and the dialog shows;
    - click Metal twice (Less), then Done;
    - the server has metal −1;
    - reload and no dialog.
  - `test_skip_counts_as_asked`.
  - `test_settings_your_genres_saves`:
    - open `#/settings`, find group "Your genres";
    - click Country once;
    - after 1 s the server has country +1;
    - expand Metal to see narrower chips.
  - `test_home_shows_because_you_like_row` (with the row minimum lowered via the server's monkeypatch hook the harness already uses, or a library with ≥4 Metal albums).
- [ ] **Step 4: Run** `uv run pytest tests/browser/genres_check.py -q`. Expected: FAIL.
- [ ] **Step 5: Implement.** Chip styles go under a "genre picks" block in style.css:
  - neutral is an outline;
  - More is filled with the accent and a "+";
  - Less is muted and struck, with a "−".
  - Use the existing tokens (var(--accent), var(--tray)).
- [ ] **Step 6: Run** `node --test tests/js/` and `uv run pytest tests/browser/genres_check.py tests/browser/console_check.py -q`. Expected: pass. Take a screenshot of the first-run dialog and of Settings, desktop and phone width, into the scratchpad and look at them.
- [ ] **Step 7: Commit** "Web: pick genres at first sign-in and in Settings" and push.

### Task 6: Native Android — GenresScreen, first run and Settings

**Files:**
- Create: `android/app/src/main/java/app/shelf/ui/settings/GenresScreen.kt`, `android/app/src/test/java/app/shelf/ui/GenresTest.kt`
- Modify: `data/Models.kt` (`User.genresAsked: Boolean = true`, `GenrePicks`, `GenreChoice`), `data/ShelfApi.kt` (`genres()`, `saveGenres(Map<String,Int>)`, `genresAsked()`), `ui/AppNav.kt` (route `Routes.GENRES`; after `me` loads with `genresAsked == false`, show GenresScreen in first-run mode once), `ui/settings/SettingsScreen.kt` (a "Your genres" section with one row opening the route)
- Test: `GenresTest.kt`

**Interfaces:**
- Consumes: the Task 2 JSON shape.
- Produces:
  - `fun nextPick(v: Int): Int` (same cycle as the web).
  - `@Composable fun GenresScreen(api, firstRun: Boolean, onDone: () -> Unit)`:
    - FlowRow chips with clear More/Less states;
    - in first-run mode, umbrellas only, with Done and Skip;
    - in Settings mode, narrower genres in expandable umbrellas plus "Other picks", saving on change (debounced).
  - Home needs no change: rows with a title and albums already render (HomeScreen.kt:136). Confirm a `genre:` row shows.
  - The `genresAsked` default is `true`, so an older server never triggers the screen.

- [ ] **Step 1: Write the failing JUnit tests** `GenresTest`:
  - `nextPick` cycles;
  - `GenrePicks` parses the sample JSON from Task 2 (an umbrella with narrower, plus other).
- [ ] **Step 2: Run** `cd android && ./gradlew testDebugUnitTest --tests '*GenresTest*'`. Expected: FAIL (unresolved).
- [ ] **Step 3: Implement.** Keep controller and DPAD focus working: chips are clickable Surfaces with focus indication, matching other screens.
- [ ] **Step 4: Run** `./gradlew testDebugUnitTest` and `./gradlew assembleDebug`. Expected: pass and build. The build script from memory (shelf-android-and-devices) is the release path; a debug assemble is enough here.
- [ ] **Step 5: Commit** "Android: pick genres at first sign-in and in Settings" and push.

### Task 7: Docs and the full suite

**Files:**
- Modify: `docs/FEATURES.md` (2.1.6 unreleased: Genre picks), `README.md` (a short "Your genres" paragraph near the recommendations section)

- [ ] **Step 1: Write the docs** in the existing voice: what More and Less do, where to change them, and that Blend and browsing aren't affected.
- [ ] **Step 2: Run the full suite** in the background: `uv run pytest -q > <workspace>/full.txt 2>&1`, then read the tail. Expected: all pass (827 plus the new tests).
- [ ] **Step 3: Commit** "FEATURES and README: genre picks" and push.
