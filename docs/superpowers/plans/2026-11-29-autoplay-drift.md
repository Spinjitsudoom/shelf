# Autoplay That Drifts Slowly Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Autoplay picks songs that fit both where the listener started and what just played, never repeats recent songs, spaces artists out, and stays inside the music's genres.

**Architecture:** `GET /api/tracks/{id}/similar` gains optional `anchor`, `trail` and `queued` id lists. A new pure module `src/shelf/autoplay.py` holds the fence test and the artist spacing; `app.py`'s endpoint builds the context, excludes recent plays, scores with the existing `_recommend` (given a fence and recent-artist penalty) and spaces the result. The web player sends the context and asks for 10 songs.

**Tech Stack:** Python 3 / FastAPI / SQLite (server), plain ES modules (web), pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-autoplay-drift-design.md`

## Global Constraints

- Batch size for the web player: 10 songs.
- No song this person played in the last 48 hours; nothing in `queued`.
- At most 2 songs per artist per batch; never the same artist within 4 songs (counting the trail).
- Artists heard in the last 10 songs score lower.
- Anchor: up to 3 songs the person chose; trail: the last 4 songs played.
- Old clients (Android sends only `?limit=40`) keep working: the one song is both anchor and trail.
- Radio (`/api/radio`), daily mixes and `_goes_with` used by radio keep their behaviour.
- Classic scoring only, no AI models.

## Review Focus

- A tiny library where the 48-hour rule and the fence leave fewer than `limit` songs: still returns songs (fillers last), never an empty list when the library has other songs.
- A seed song with no genre tags at all: the fence must not exclude everything; with no context genres the fence is off.
- `anchor`/`trail` ids that don't exist (deleted songs) or are podcast episodes: ignored, not a 404/500.
- A library with only one artist: spacing can't be met; songs still come back (spacing relaxes rather than dropping songs).
- `queued` with ~200 ids in the query string: accepted (no length error).

---

### Task 1: `autoplay.py` — fence and spacing

**Files:**
- Create: `src/shelf/autoplay.py`
- Test: `tests/test_autoplay.py`

**Interfaces:**
- Produces:
  - `in_fence(song_genres: set[str], context_genres: set[str], context_words: set[str], sounds_like: float, words_of) -> bool` — true when the context has no genres, or the song shares a genre, or shares a genre word (`words_of(song_genres) & context_words`), or `sounds_like >= SOUNDS_VERY_LIKE`.
  - `SOUNDS_VERY_LIKE: float = 0.8` (scale of `sound.nearest`, -1..1).
  - `space_out(tracks: list[dict], recent_artists: list[str], gap: int = 4, per_artist: int = 2) -> list[dict]` — tracks in their given (best-first) order, reordered so no artist appears within `gap` places of itself, `recent_artists` (oldest first, most recent last) counting as the places just before the first track; an artist's songs beyond `per_artist` go to the end; when nothing fits the gap, the earliest remaining song is placed anyway. Artist key: `videos.fold(t.get("albumArtist") or t["artist"])`.

- [ ] **Step 1: Write the failing tests**

```python
from shelf import autoplay, genres

def t(i, artist): return {"id": i, "artist": artist, "albumArtist": artist}

def test_space_out_keeps_artists_apart():
    out = autoplay.space_out([t(1, "A"), t(2, "A"), t(3, "B"), t(4, "C"), t(5, "D"), t(6, "E")], [])
    ids = [x["id"] for x in out]
    assert ids.index(2) - ids.index(1) >= 4

def test_space_out_counts_the_trail():
    out = autoplay.space_out([t(1, "A"), t(2, "B"), t(3, "C"), t(4, "D")], ["A"])
    assert out[0]["id"] != 1

def test_space_out_caps_an_artist_but_keeps_songs():
    out = autoplay.space_out([t(1, "A"), t(2, "A"), t(3, "A")], [])
    assert sorted(x["id"] for x in out) == [1, 2, 3] and out[-1]["id"] == 3

def test_fence():
    w = genres.words
    assert autoplay.in_fence({"heavy metal"}, {"power metal"}, w({"power metal"}), 0.0, w)
    assert not autoplay.in_fence({"thrash metal"}, {"rock and roll"}, w({"rock and roll"}), 0.1, w)
    assert autoplay.in_fence({"thrash metal"}, {"rock and roll"}, w({"rock and roll"}), 0.9, w)
    assert autoplay.in_fence({"anything"}, set(), set(), 0.0, w)
```

- [ ] **Step 2: Run them to see them fail**

Run: `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest tests/test_autoplay.py -q`
Expected: FAIL, `No module named 'shelf.autoplay'`.

- [ ] **Step 3: Implement `in_fence` and `space_out` in `src/shelf/autoplay.py`**

Check `genres.words` takes a set of genre names and returns a set of words; if "metal"/"rock" are the shared words in the first assertion and "rock and roll" vs "thrash metal" share none, the tests hold. `space_out`: greedy, take the first remaining track whose artist isn't in the last `gap - 1` placed artists (trail included) and hasn't reached `per_artist`; otherwise the first remaining track that's under `per_artist`; capped songs appended at the end in order.

- [ ] **Step 4: Run them to see them pass**

Same command. Expected: 4 passed.

- [ ] **Step 5: Commit**

`git add src/shelf/autoplay.py tests/test_autoplay.py && git commit -m "Autoplay: genre fence and artist spacing"`

### Task 2: The endpoint uses the context

**Files:**
- Modify: `src/shelf/app.py` — `_recommend` (≈ line 3159), `similar` (≈ line 3858)
- Test: `tests/test_autoplay.py`

**Interfaces:**
- Consumes: `autoplay.in_fence`, `autoplay.space_out`, `autoplay.SOUNDS_VERY_LIKE` (Task 1).
- Produces: `GET /api/tracks/{track_id}/similar?limit=N&anchor=1,2,3&trail=4,5,6,7&queued=...` (comma-separated ids, all optional; `limit` 1..200, default 40). Returns a list of track JSON, as now.
- `_recommend(mine, pool, seed, limit, playlist_id=None, *, fence=False, recent_artists=())` — when `fence`, songs failing `in_fence` against `mine`'s genres go behind every song that passes (like `held`); each artist in `recent_artists` (folded) loses 1.5 points.

- [ ] **Step 1: Write the failing tests** (use the `client` fixture and `login` from `tests/test_social.py`)

```python
def test_autoplay_skips_recent_plays_and_queued(client):
    login(client)
    ids = [x["id"] for x in client.get("/api/tracks/random?limit=50").json()]
    seed, played, queued = ids[0], ids[1], ids[2]
    client.post(f"/api/tracks/{played}/played")
    got = [x["id"] for x in client.get(f"/api/tracks/{seed}/similar?limit=40&queued={queued}").json()]
    assert played not in got and queued not in got and seed not in got

def test_autoplay_spaces_artists(client):
    login(client)
    seed = client.get("/api/tracks/random?limit=1").json()[0]["id"]
    got = client.get(f"/api/tracks/{seed}/similar?limit=10").json()
    names = [x["albumArtist"] or x["artist"] for x in got]
    for i, n in enumerate(names):
        assert n not in names[i + 1:i + 4] or len(set(names)) < 4

def test_autoplay_ignores_unknown_context(client):
    login(client)
    seed = client.get("/api/tracks/random?limit=1").json()[0]["id"]
    r = client.get(f"/api/tracks/{seed}/similar?limit=10&anchor=999999&trail=999998,{seed}")
    assert r.status_code == 200 and r.json()
```

Add one test for drift and the fence using the test library's genres (check `tests/conftest.py` for which albums/genres it builds): with `anchor` = a song of genre X and `trail` = four songs of genre Y, most of the first 5 picks carry genre Y or share a word with it; and with anchor and trail all in genre X, no pick from a genre sharing nothing with X appears while genre-X songs remain unpicked. If the fixture library has a single genre, extend the fixture (or `monkeypatch` `genres.song_genres`) rather than dropping the test.

- [ ] **Step 2: Run them to see them fail**

Run: `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest tests/test_autoplay.py -q`
Expected: the new endpoint tests fail (recent play returned, `queued` ignored, or ordering).

- [ ] **Step 3: Implement in `app.py`**

`similar`: parse the three lists (`Query("", max_length=4000)`, split on commas, keep ints; drop ids not in the library or that are episodes). Context = anchor (≤3) + trail (≤4), the seed alone when both are empty. Pool = every song except the context, `queued`, and this person's plays with `played_at > now - 48*3600`, and (as now) the seed's album. Call `_recommend(context_rows, pool, rng.randrange(1, 10**6), limit, fence=True, recent_artists=<artists of the trail, plus the artists of the last 10 queued>)` — no four extra seed-artist songs (that stays in `_goes_with` for radio). Then `autoplay.space_out(picks, recent_artists=<trail artists, oldest first>)`. Keep the small-library top-up, drawing from the pool (recent plays last).

- [ ] **Step 4: Run the new tests and the existing suite**

Run: `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q`
Expected: all pass (the existing radio/mix tests prove `_recommend`'s default behaviour is unchanged).

- [ ] **Step 5: Commit**

`git commit -am "Autoplay follows what you chose and what just played, skips recent plays, spaces artists"`

### Task 3: The web player sends the context and asks for 10

**Files:**
- Modify: `src/shelf/web/js/api.js` (`similar`, line ≈ 211), `src/shelf/web/js/player.js` (`_autoplayMore`, line ≈ 530), `src/shelf/web/sw.js` (bump `shelf-shell-vNN`)
- Modify: `docs/FEATURES.md` (Unreleased on main)

**Interfaces:**
- Consumes: the endpoint from Task 2.
- Produces: `api.similar(id, { anchor = [], trail = [], queued = [], limit = 10 } = {})`.

- [ ] **Step 1: Implement**

In `_autoplayMore`: anchor = ids of the last 3 queue songs up to and including the current one that aren't `autoplay`; trail = ids of the last 4 queue songs up to and including the current one; queued = ids of the last 200 queue songs. Take the 10 returned (still dropping any already in the queue).

- [ ] **Step 2: Check it in a browser**

Start the throwaway test server (see memory note: port 4561, scratch music folder), play a song from search, let Autoplay load, and confirm in the queue page: 10 Autoplay songs, no artist twice within 4, and the request in the network log carries `anchor`, `trail` and `queued`. Mute or close the tab afterwards.

- [ ] **Step 3: Commit and push**

`git commit -am "Web Autoplay sends what you chose and what just played, 10 at a time" && git push origin main`
