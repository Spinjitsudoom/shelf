# Genre picks: say what you want more and less of

## Why

Shelf works out someone's taste from their plays (30-day half-life), likes and follows. A new
account has none of those, so its Home and Shelf Mixes start from the whole library. A regular
listener has no way to say "more metal" or "I'm tired of country". The owner wants people to be
able to pick genres so recommendations fit the music they like.

## What the owner decided

- Picks steer **all** the made-for-you parts: Home's suggestion rows, Shelf Mixes (and the other
  Made for you lists), and Autoplay.
- Besides **More**, a genre can be set to **Less**.
- **Less means "play it less", not "never"** (option A). Mixes and Autoplay rarely reach for it,
  and it drops out of Home's suggestions. Anything the person plays, likes or chooses still counts
  as before.
- Build approach **1: a genre lean on every song** (below), not "picks count as plays".

## Goals

- A short picker of broad genres the library actually has, with narrower ones under each.
- Three states per genre: More, neutral (the default) and Less.
- New accounts are offered the picker once, at first sign-in. It can be skipped. Anyone can
  change their picks later in Settings.
- Without plays, a new person's Shelf Mixes are built from their More genres.
- Home gets a "Because you like <genre>" row for each More genre the library has enough albums for.
- The native Android app gets the same picker, Settings page and Home rows (the owner's
  Android-parity rule). Shelf Lite gets them through the web app.

## Non-goals

- No AI. This uses the classic scoring Shelf already has (owner rule).
- Not a hard block ("never"). That was option B, which the owner turned down.
- Picks don't change library browsing, search, Recently added, Recently played or Most played:
  those show what's there or what you did, not suggestions.
- Admins don't pick for other people. Picks are per person and private to them.

## Anti-goals (a failure even if it works)

- Picks overriding listening: someone who picked More metal but plays mostly jazz should still
  get mostly jazz. Plays count most and picks steer.
- Autoplay dropping the music someone chose: if they start a country song while country is set
  to Less, Autoplay still follows that song.
- A picker of hundreds of MusicBrainz genres nobody can read through.
- Picks leaking to other people (Blend, Party, shared playlists' suggestions for others).

## Approaches considered

1. **A genre lean on every song (chosen).** One shared function gives each song a lean from its
   genres and the person's picks. Home's rows, Mixes and Autoplay all add it to their scores.
   This is the only approach where Less works everywhere, including Autoplay, which doesn't look
   at plays.
2. **Picks act like extra plays.** A More genre counts like a few plays of its artists, as
   following does (home.FOLLOW_BONUS). This is the smallest change, but Less would still need its
   own rule, Autoplay would ignore it, and it fades for heavy listeners.

## Design

### The broad genres

A fixed list of umbrella genres, each matched against the library's genres (genres.norm):
Rock, Metal, Pop, Hip Hop, Electronic, Dance, R&B, Soul, Funk, Jazz, Blues, Country, Folk, Punk,
Indie, Classical, Reggae, Latin, Soundtrack, World, Gospel, Ambient.

- An umbrella is shown only when at least 20 songs in the library match it.
- A genre matches an umbrella or a pick when it equals the pick or contains it as whole words:
  "hip hop" matches "southern hip hop", and "metal" matches "thrash metal" but not "metalcore".
- Opening an umbrella shows the narrower genres the library has under it: up to 24, the most
  songs first, each with at least 5 songs.
- Where an umbrella's list comes from is the builder's call. A fixed list is the proposal
  because MusicBrainz's raw genres are too many and too loose to make a short list from.
  Additions are fine.

### What a pick does to a song

- A song's genres are `genres.song_genres` (tags plus its artists' MusicBrainz genres).
- The picks that match any of them are found. **The most specific pick wins**: the one with the
  most words, so More punk beats Less rock on a "punk rock" song. Matching picks of equal
  specificity that disagree cancel out.
- Lean values (the builder can tune these, with the reason written down): More **+1.5** and
  Less **−3.0** on the shared recommendation score, which runs about 0–10. Less is stronger
  because the person asked for it to come up rarely.
- Songs with no genres get no lean.

### Where the lean goes

- **`_recommend` (app.py)**: it already subtracts the person's skips (`_turned_down`). The lean
  is added the same way, so it reaches every place `_recommend` serves:
  - Home's "More like <artist>" rows;
  - the 40% of each Shelf Mix that comes from elsewhere in the library;
  - Discover;
  - song and artist radio;
  - playlist suggestions;
  - Autoplay.
- **Autoplay exception**: Less is not applied to genres of the songs the person chose (the
  anchor, `start_genres`). Choosing it overrides the pick (anti-goal 2).
- **Shelf Mixes' grouping (mixes.daily_mixes)**: each artist's weight is scaled by the lean of
  their main genre: ×1.5 for More, ×0.3 for Less. A Less artist the person plays a lot still gets
  a mix. One they barely play drops out.
- **New listener** (fewer than 3 points of play weight, the current `history` check): weight is
  the artist's song count as now, but only artists in More genres count when the person has any
  More picks. With no picks, nothing changes.
- **Home**:
  - Each More umbrella or narrower genre that matches at least 4 albums gets a row titled
    "Because you like Metal".
  - The albums are picked by the person's taste, with the day's seed, like the "More like"
    rows, so they stay the same all day.
  - At most 3 of these rows a day; with more More picks, the day's seed rotates which ones show.
  - These rows go through the existing row ordering (home.order) and taps (home_taps).
  - "Haven’t heard these in a while" leaves out albums whose songs mostly lean Less.
  - The "More like <artist>" seeds skip artists whose main genre is Less, unless they're among
    the person's most-played.
- **Not affected**: Blend and Party use each person's plays, not picks. Picks belong to the
  person signed in only.

### Storage and API

- A new table `genre_picks(user_id, genre, lean, at)`:
  - `genre` is genres.norm'd;
  - `lean` is +1 or −1;
  - neutral is no row;
  - the primary key is (user_id, genre).
- `users` gains `genres_asked INTEGER NOT NULL DEFAULT 0`, set when the picker was shown at
  first sign-in, whether it was used or skipped.
- Endpoints, all for the signed-in person:
  - `GET /api/me/genres` returns `{umbrellas: [{genre, name, songs, pick, narrower: [{genre, name, songs, pick}]}], asked}`.
  - `PUT /api/me/genres` with `{picks: {genre: 1|-1|0}}` replaces the whole set.
  - `POST /api/me/genres/asked` records that the picker was shown.
- Saving picks clears that person's cached Home rows and Mixes for today, so the change shows
  straight away.

### The screens

- **First sign-in (web, desktop, Android)**:
  - A full-screen "What do you like?" with the umbrellas as chips.
  - Tapping a chip cycles neutral → More → Less → neutral, and each state looks clearly
    different.
  - Below the chips: Done and Skip.
  - Shown once per account, after sign-in, when `asked` is false. Existing accounts see it once
    too, the first time they open the updated app.
  - Controller and TV use: the chips are focusable in console mode.
- **Settings → "Your genres"**:
  - The same chips.
  - Each umbrella opens to show its narrower genres.
  - A line explains: "More plays it more in your mixes, Home and Autoplay. Less plays it less;
    music you choose yourself always plays."
- **Android native**:
  - `ui/start/Onboarding.kt` gets the first-run screen.
  - `ui/settings` gets the Settings page.
  - HomeScreen renders the new rows, which are ordinary album rows with a title.

## Constraints

- Python/FastAPI/SQLite server, plain ES-module web app, Electron desktop, Kotlin/Compose
  native Android app.
- Admin tools stay in Admin. This is a person's own setting, so it belongs in Settings.
- Commit and push every change to main. Releases are asked for separately.
- Tests never point at the real music folders.
- Close or mute headless test tabs.

## Left to the builder

- Exact chip styling. The lean values, within reason and with the reason written down.
- The umbrella list's exact contents.
- Caching of the per-song lean, keyed like the existing genre_fit cache.
- How the Home "Because you like" rows pick albums, reusing the "More like" machinery.
