# Autoplay that drifts slowly — design

Approved by the owner on 2026-11-29.

## Why

When the queue runs out, Autoplay (`GET /api/tracks/{id}/similar`, called by the web
player's `_autoplayMore` and the Android app) keeps the music going. The owner hears:

- the same few artists over and over;
- songs repeated, often close together;
- jumps between genres (Elvis, Fleetwood Mac … then Metallica, Green Day).

Causes found in the code:

- Each batch (25 songs) is matched to the one song playing at that moment. A batch is
  ordered best fit first, so the last song is the weakest fit, and the next batch is matched
  to it: one weak pick swings the genre.
- `_goes_with` adds four random songs by the seed's artist to the songs it matches against,
  and that artist scores highest, so the same artist keeps returning.
- Nothing remembers what was played: the only check is the last 200 songs of the current
  queue. Songs by one artist score alike and end up next to each other.

## Goals

- Autoplay drifts slowly (the owner picked this over "stay close to where you started"):
  Elvis can reach Fleetwood Mac over an hour, but never jumps to Metallica.
- No song you played in the last 48 hours, and nothing already queued.
- Artists spread out: at most 2 per batch, never two by the same artist within 4 songs.

## Non-goals

- Song radio, artist radio and the daily mixes keep their current picking.
- The Autoplay setting and the queue's look stay as they are.
- No AI models: classic scoring only (standing decision).

## Approaches

1. **Server-side, with the listening context sent along (chosen).** The server already has
   plays, genres, sound fingerprints and the scoring (`_recommend`). The client sends which
   songs you picked and which just played; the server picks and orders. The Android app
   benefits without changes (it gets the play-history and spacing rules even though it
   only sends one song).
2. Client-side filtering of the current results: can't see play history or genres, and
   can't stop the drift. Rejected.

## Design

- **Context:** each request carries
  - the *anchor*: up to 3 songs the person chose themselves (the latest non-Autoplay songs
    in the queue). Picking a new song starts a new anchor;
  - the *trail*: the last 4 songs played, Autoplay songs included.
  Songs are scored against anchor + trail. The trail moves, so Autoplay drifts; the anchor
  keeps it from running away. Old clients send only the one song: it's the anchor and the
  trail.
- **Batch size:** 10 songs (owner agreed), fetched when the last queued song starts.
- **Genre fence:** a song qualifies only if it shares a genre, or a genre word ("rock"),
  with the context's songs, or sounds very like one of them (sound fingerprint). Songs
  outside the fence are used only when the library has nothing else.
- **No repeats:** skip songs this person played in the last 48 hours, and anything the
  client says is queued.
- **Spacing:** at most 2 songs per artist per batch; never the same artist within 4 songs
  (across the trail too); artists heard over the session (the last 60 queued songs) score
  lower, the more often heard the more (up to three times). *Changed after the final review:
  with only the last 10 songs, a replay on the real library gave 13 artists per 60 songs;
  with the session it gives 32.*
- **Cap before fence (after the final review):** when the songs that fit run short, songs
  outside the fence come before a third song by an artist already in the batch; untagged
  songs (most of a real library) count as inside the fence.
- **No forced artist:** Autoplay no longer adds four songs by the seed's artist to the songs
  it matches against (radio still does).

## Tests (server)

Recent plays are skipped; queued songs are skipped; no artist twice within 4; the genre
fence keeps an out-of-genre song out while in-genre ones exist; with a trail, picks lean
toward the trail's songs rather than only the anchor's.

## Left to the builder

The request shape (query parameters on the existing GET, so old clients keep working),
the exact penalty sizes, and the "sounds very like" threshold.

## Follows the feel, not the genre (owner, 2026-11-29)

The owner's example: Elvis "Unchained Melody" → Johnny Cash "Hurt" → Slipknot "Snuff" → Green
Day "Good Riddance" is fine (all slow, stripped-back, emotional); soft rock into a heavy metal
track is not. So the fence is about energy, not genre:

- **Energy fence (replaces the genre fence for measured songs):** `sound.energy` ranks each
  measured song 0 (calmest on the shelf) to 1 (most intense). A song fits when its energy is
  within **0.20** (owner's choice) of the average energy of the trail's measured songs. The
  fence moves with the trail, so energy can drift a step at a time but never jump.
- **Genre is a nudge, not a gate:** shared genres still score higher; a measured song in the
  energy range fits whatever its genre.
- **Closer energy and "sounds like" score higher** than before.
- **Unmeasured songs** (no fingerprint yet), or a trail with none measured: the genre fence as
  before.
- Everything else (cap before fence, spacing, session memory, 48 h, queued) is unchanged.

Tests: a low-energy song from another genre fits; a high-energy song in the same genre doesn't;
with no measurements the genre fence still applies.
