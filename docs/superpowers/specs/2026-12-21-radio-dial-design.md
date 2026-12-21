# Shelf Radio: a dial you tune (design)

Status: waiting for the owner's approval.

## Why

Home B2's Shelf Radio has a "dial" that is really a row of the last five songs you played:
tap one and its radio plays. The owner wants it to work like an actual dial, tuning into
different genres and decades. They tried a working prototype
(https://claude.ai/artifact/8HWmmfFE7GZe5C6axngzRY), picked layout A (a band switch) and
dropped the Bands band.

## What it does

```
SHELF RADIO                                        ( ▶ )
Tuned to Metal
Metal from your shelf: Metallica, Black Sabbath, Iron Maiden, and what listeners play with them.
Now playing Enter Sandman · Metallica   ·   next: Paranoid
[ GENRES ] DECADES
|....|....|....|....|▼...|....|....|....|....|
 Rock   Punk   [Metal]   Hard Rock   ...
```

- **Two bands, one switch:** Genres and Decades. Flipping the switch keeps each band's place.
- **Stations:**
  - Genres: Shelf's 22 genre groups (`picks.UMBRELLAS`) that have enough songs on this shelf
    (the same rule as Browse's genre tiles), in a fixed order around the sound so neighbours
    are close: Ambient, Classical, Soundtrack, Jazz, Blues, Soul, Gospel, R&B, Funk, Hip Hop,
    Dance, Electronic, Pop, Latin, Reggae, World, Folk, Country, Indie, Rock, Punk, Metal.
  - Decades: the decades on this shelf with enough songs (Browse's decade tiles), oldest first.
  - **Your station** is the first stop on both bands: radio from what you played last (today's
    behaviour). A new listener with no plays doesn't get it.
- **Turning:** drag or swipe the dial; trackpad sideways scroll or Shift+wheel; arrow keys when
  it has focus; tap a station's name. The needle snaps to the nearest station. A plain vertical
  mouse wheel scrolls the page as usual, so nobody tunes by accident while scrolling Home.
- **Tuning in:** while turning, the title reads "Between stations" (or "Tuning to …"). Resting
  on a station for about half a second starts it playing. Stations passed on the way play
  nothing. The knob plays and pauses the tuned station.
- **What a station plays:** the station's songs from your shelf, the ones you play most and
  songs that sit well beside them (the recommender, with crowd picks), 50 to start, then
  Autoplay carries on (it already keeps to the starting genres and era first). Named
  "Metal Radio", "80s Radio", "Your station".
- **The line under the title:** the station's top artists on your shelf. "Now playing" and
  "next" come from the player once it's tuned in.
- **Remembered:** the band and station you were on, on that device; Home opens there, paused.
- **Controller (console mode):** LB / RB flip the band, left / right turn the dial when it has
  focus, A plays or pauses.
- **Phone:** the same dial, swiped. Android gets the same thing (Android parity).

## Approaches considered

- **A. Band switch (chosen):** a Genres / Decades switch over one dial; short bands, easy on a
  phone and a controller.
- B. One long dial with every station: turning from Metal to the 80s passes every genre.
- C. Two stacked dials: twice the space at the top of Home.
- Bands as a third band: dropped by the owner.

## Server

- `/api/home` gains `stations: {"genres": [...], "decades": [...]}`, each
  `{"key", "name", "genre"|"decade", "artists": [three names]}`, from the cached Browse facts.
- `/api/radio` takes `genre=` or `decade=` as well as `track=` and `artist=`.

## Left to the builder

The exact snapping animation; how "Between stations" looks in the light theme; the Android
gesture code.
