# Album versions first, and Autoplay that stays near where you started (design, short)

## Why (owner, 2026-12-03)

"Sometimes I just want to listen to album versions of a song and I keep getting live versions, or
switch to one genre and it slowly starts switching me to something else."

## Causes found

- **Versions:** nothing in the recommender knows what a version is. "Song (Live at Wembley)" is just
  another song that sounds like the one playing, often by the same artist, so it scores high. Only
  the mood mixes keep one version per song (moods.py), and they don't prefer the album version.
- **Drift:** Autoplay's fence (autoplay.fits) compares a candidate's energy with the **last songs
  played** only (`energy_target` = mean of `just`, app.py `similar`), within 0.20, whatever its
  genre. Each step may lean a little further; over an hour the steps add up.

## Decided

1. **Album versions first** (owner's ask; Claude's detail, correct if wrong). A shared rule in a new
   `src/shelf/versions.py`:
   - `kind(title, album_title) -> "live" | "demo" | "remix" | "acoustic" | None` from the song title
     ("(Live …)", "[Live]", "- Live …", "(Demo)", "(… Remix)", "(… Mix)" except "Mix"-titled
     originals is the builder's judgement, "(Acoustic …)", "(Unplugged)") and the album title
     ("Live …", "… Live", "Unplugged", "MTV Unplugged", "Live at/in …"). Remasters, edits ("Radio
     Edit") and "feat." aren't versions.
   - `base(title)`: the title without its version/remaster/feat. part, for "the same song".
   - In `_recommend` (Autoplay, radio, daily mixes, Discover, Blends, playlist suggestions): a
     version song goes behind every album version (like Autoplay's songs outside the fence: only
     when nothing else fits), **unless** the songs it's matched to (`mine`) include that kind of
     version (you chose a live song: live is fair game). And **one version per song**: never two
     songs with the same artist and `base` title in one result, nor one matching a song in `mine`
     or (Autoplay) the queue or the songs just played.
2. **Autoplay stays near where you started (owner chose A over a strict genre fence).**
   - A candidate must be within reach of **the songs the person chose** (`anchor`), not only the
     songs just played: its energy within `ENERGY_STEP` (0.20) of the songs just played **and**
     within `ANCHOR_REACH` (0.30) of the chosen songs' energy (when both are measured).
   - Genre: when the chosen songs have genres, a candidate that shares no genre or genre word with
     them must sound close to them (sound.nearest to the chosen songs ≥ `ANCHOR_SOUND`, 0.6) to fit.
     So a cross-genre surprise is still possible when it really sounds alike ("Hurt" → a quiet
     Slipknot song), but an hour of country can't creep step by step into rap.
   - Songs that don't fit stay as today: only after everything that fits.
   - No anchor sent (old apps): the seed song is the anchor.

Non-goals: no settings switch for either (both are how it should behave); no AI.

## Approaches considered

- Drift: A (anchored to the chosen songs, chosen) vs B (strict genre fence: loses cross-genre
  surprises the owner asked for earlier). Versions: one shared rule in `_recommend` (chosen) vs
  per-feature rules (would miss some places).

## Left to the builder

Exact title patterns (test on real-looking titles), the numbers' fine-tuning within the stated
values, tests (pytest: versions.py unit tests; recommender tests that a live version comes after
the album version, one version per song, a chosen live song allows live; autoplay tests that a
genre walk can't drift past the anchor and a sound-alike cross-genre song still can).
