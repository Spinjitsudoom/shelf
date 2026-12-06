# Autoplay and Search Tuning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Autoplay stays in the family of the artists the person chose (rare genres count, common ones barely; artist eras), and search puts the song typed first.

**Architecture:** Pure functions in `autoplay.py` (genre specificity, artist eras, the fence) and a new `searchrank.py` (ranking found songs and albums); `app.py`'s `_recommend`, `/api/tracks/{id}/similar` and `/api/search` call them. Server-side only: the web and Android apps use these endpoints unchanged.

**Tech Stack:** Python 3.14, FastAPI, SQLite, pytest.

**Spec:** docs/superpowers/specs/2026-12-06-autoplay-and-search-tuning-design.md

## Global Constraints

- Classic algorithms only; no new network calls; no new dependencies.
- A genre is *common* when held by more than `COMMON_SHARE = 0.2` of the artists that have any genre, and only when at least `COMMON_MIN_ARTISTS = 20` artists have genres (small libraries and the test fixtures have no common genres). Genre words get the same rule over words.
- Artist era: earliest album year among the artist's songs, years outside 1920..this year ignored; keyed by `autoplay.artist_key`-style fold of the album artist, or the track artist when the album artist is various/unknown (`releases.SKIP`).
- Era fence vs the artists chosen (the anchor): `ERA_GAP = 15` years, `ERA_GAP_SHARED = 25` when a specific genre or word is shared; no era on either side → no era limit.
- Run tests with `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider <files>`.
- Never point anything at real music folders; the owner's library copy lives only in the scratchpad.
- Commit and push each task to main; commit trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Libraries with few genres (tests, new installs): nothing becomes common, Autoplay behaves as before.
2. Artists with no year or no genre: never shut out by the new rules.
3. Search for an artist only ("bob seger"): songs still listed (by plays, then album versions), not empty.
4. Search with a misspelling ("nigth moves"): the spelling still finds the song, below plain matches.
5. One-letter / very common searches ("a"): no slowdown past the current response time on 36k songs.

---

### Task 1: Genre specificity and artist eras

**Files:** Modify `src/shelf/autoplay.py`; Test `tests/test_autoplay.py`

**Interfaces — Produces:**
- `class Specific(NamedTuple): common: frozenset[str]; common_words: frozenset[str]` with `def of(self, genres: frozenset[str]) -> frozenset[str]` (genres minus common) and `def words_of(self, genres, words_fn) -> frozenset[str]` (words minus common words).
- `def specificity(artist_genres: Iterable[frozenset[str]], words_fn) -> Specific`
- `def artist_eras(rows) -> dict[str, int]` (rows with `year`, `artist`, `album_artist_name`)
- `def era_key(row) -> str`

- [ ] Tests: `test_common_genres_only_in_a_big_library` (25 artists, 20 with "rock", 3 with "rockabilly": "rock" common, "rockabilly" not; 10 artists all "rock": nothing common); `test_artist_era_is_the_earliest_album_year` (years 2018, 1966, 1905 → 1966; VA album uses the track artist).
- [ ] Implement, run, commit.

### Task 2: The fence uses them

**Files:** Modify `src/shelf/autoplay.py` (`Anchor` gains `eras: frozenset[int] = frozenset()`; `in_fence`, `near_anchor`, `fits` gain `specific: Specific | None = None` and `era: int | None = None`); Test `tests/test_autoplay.py`

- [ ] Tests (`test_fence_ignores_common_genres`, `test_anchor_keeps_to_the_era`): with "rock" common, a song sharing only "rock" with the context isn't in the fence, unless the context has no specific genres (then genre doesn't decide); anchor eras {1966}: era 1983 with only "rock" → out; 1975 → in; anchor {1983} + "metal" shared: 2000 and 2005 → in, 2015 (32) → out; era None → in.
- [ ] Implement: common genres/words removed on both sides before comparing; era gap per Global Constraints. Existing fence tests pass unchanged.
- [ ] Commit.

### Task 3: Autoplay and `_recommend` wired up

**Files:** Modify `src/shelf/app.py` (`_recommend`, `similar`), `tests/conftest.py` (`make_track(..., year=None)`); Test `tests/test_autoplay.py`

- [ ] Endpoint test `test_autoplay_stays_in_the_family`: ≥ 20 artists, most with "rock"; Seger-like (rock, 1966), Creedence-like (rock + swamp rock, 1968), Smokie-like (rock + glam rock, 1975), Metallica-like (rock + heavy metal + metal, 1983), Linkin-like (rock + metal + nu metal, 2000), Sabaton-like (heavy metal + metal + power metal, 2008), Emo-like (rock + emo, 2002). From Seger: the classic three before any of the others. From Metallica: Linkin and Sabaton before Seger and Emo.
- [ ] Implement: specificity over the library's artists (`genres.song_genres` per era_key), eras from all rows; anchor gets the chosen artists' eras; genre score in `_recommend` counts specific genres fully and common ones at 0.15; era fit uses artist eras (fit 1.2 × max(0, 1 − max(0, d − 5)/15)).
- [ ] All of `tests/test_autoplay.py`, `tests/test_api.py`, `tests/test_mixes.py` pass. Commit.

### Task 4: Search ranking

**Files:** Create `src/shelf/searchrank.py`; Test `tests/test_searchrank.py`

**Interfaces — Produces:** `def track_key(ms, row, plays: int) -> tuple` and `def album_key(ms, row) -> tuple` (sort keys, smaller first); rows have `title`, `artist`, `album_title`, `year`.

Track key, in order: not every word plain; words found only in the album name; title fit (3 the whole title without version decoration = the title words, 2 starts with them, 1 every title word whole, 0 else — negated); a live/demo/acoustic/remix version unless the search names that kind; −plays; album year (None last); folded title.

- [ ] Tests: "numb" → *Numb* before *Number Ones* songs; "night moves bob seger" → *Night Moves* before *Come To Poppa* (album Night Moves); "in the end" → album version before "(Live)", "in the end live" → live first; plays break ties; a misspelling sorts after a plain match.
- [ ] Implement, commit.

### Task 5: `/api/search` uses it

**Files:** Modify `src/shelf/app.py` (`search`); Test `tests/test_search_fuzzy.py` or `tests/test_api.py`

- [ ] SQL pre-orders by plain first then by how many words are in the title, fetches up to 1500 candidate rows, ranks with `searchrank.track_key` (plays for this user, one query), returns the top 50; albums ranked by `album_key`, top 24.
- [ ] Endpoint test: library with "Numb", album "Number Ones" (3 songs), Seger album "Night Moves" (3 songs incl. "Night Moves"): first track result is the one typed.
- [ ] Existing search tests pass. Commit.

### Task 6: Calibrate on the owner's library

- [ ] Run the scratchpad scripts (`sim.py`, `search.py`) on the copy: Night Moves, Hound Dog, a Snoop Dogg song, a Metallica song; searches "night moves bob seger", "numb", "hound dog elvis", "in the end linkin", "bob seger".
- [ ] Adjust constants if a result is out of family; re-run; commit any change with its reason; report before/after to the owner.
