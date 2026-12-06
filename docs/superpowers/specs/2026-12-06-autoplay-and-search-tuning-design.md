# Autoplay and search tuning — design (2026-12-06)

## Why

The owner's two complaints, checked on a copy of their library (36,061 songs, 480 artists):

- **Autoplay drifts.** Started from Bob Seger's "Night Moves", it played Serj Tankian, Linkin Park and
  Three Days Grace; from Elvis's "Hound Dog", My Chemical Romance came third. Two causes:
  - Only 16% of songs have genre tags, so genres come from MusicBrainz per artist, and 70 of the
    117 artists there have plain "rock" (Bob Seger has nothing else). Any shared genre passes the
    fence and the anchor, so "rock" lets nearly everything through.
  - Song years are compilation and remaster years (Night Moves 2018, Hound Dog 1994), so the era
    score does nothing for classic artists.
- **Search doesn't put the song first.** Songs come back in title order, not by how well they
  match: "night moves bob seger" puts *Come To Poppa* (on the album *Night Moves*) first; "numb"
  shows *Number Ones* songs and not Linkin Park's *Numb*; "hound dog elvis" lists eight copies of
  Hound Dog by album name.

## What the owner wants

Autoplay stays in the family of the artists they chose: after Bob Seger, Creedence, Smokie, Elvis,
Johnny Cash, Fleetwood Mac; after Snoop Dogg, Dr. Dre, Eminem, 50 Cent; after Metallica, Linkin
Park and Sabaton ("similar genres, so yes"). Era matters for the oldies; within a real shared
genre (metal) a 20-year gap is fine. Search gives the song they typed first.

Anti-goals: no AI models (classic algorithms only); nothing that needs Last.fm keys or new network
calls; Autoplay mustn't stop working for artists with no genres or one album.

## Approaches

- **A. Tune the current rules (chosen by the owner).** Rare genres count, common ones barely;
  each artist gets an era; the fence keeps to the chosen artists' era unless a specific genre is
  shared.
- B. Artist families: a precomputed nearest-artists list per artist, Autoplay picking only from the
  chosen artists' families. More predictable, bigger change; not chosen.
- C. Outside similar-artist data (Last.fm): needs the keys the owner put off; not chosen.

## Design

### Autoplay (autoplay.py, app.py `_recommend` and `/api/tracks/{id}/similar`)

- **How specific a genre is:** weight = log(artists with any genre / artists with that genre),
  counted over the library's artists (tags and MusicBrainz genres together). Genre words ("metal"
  from "heavy metal") get the same treatment over words. A genre held by more than about a
  quarter of the artists (in this library: "rock", "pop") is *common*: it adds next to nothing to a
  score and never, by itself, lets a song past the fence or the anchor.
- **Era per artist:** the earliest album year among the artist's songs in the library (years
  before 1920 or in the future ignored). Elvis 1956, Bob Seger 1966, Three Days Grace 2003.
  Artists with no year have no era and aren't held back by it.
- **The fence, near the songs chosen:** a song's artist must have started within 15 years of an
  artist the person chose (the anchor), or within 25 years when it shares a specific (not common)
  genre or genre word with them. Seger→Metallica (17 years, only "rock" shared): out.
  Metallica→Linkin Park (17, "metal") and →Sabaton (22, "heavy metal"): in. Elvis→My Chemical
  Romance (46): out. Applies on top of the current energy rules; songs outside still only come
  when nothing inside is left, as now.
- **Scoring (`_recommend`, so song radio and mixes get it too):** shared genres and words count
  by their weight instead of by count; era fit uses the artists' eras instead of song years.

### Search (`/api/search`, fuzzy.py)

Songs are found as now, then ranked in Python, best first:

1. how the song title matches the words not used up by the artist: the whole title (version
   suffixes like " - Remastered 2011" aside) > it starts with them > every word whole in it >
   inside words;
2. matched through title or artist beats matched only through the album name;
3. plain matches before spelling-forgiven ones (as now);
4. album versions before live, demo, instrumental and remix ones (versions.py), unless the search
   names one ("in the end live");
5. songs the person played more first; then title.

More candidates are fetched (a few hundred) before ranking and the top 50 returned. Albums and
artists get the same treatment: an exact name first, whole words before parts of words.

## Checks

- Unit tests for genre weights, artist eras and the new fence (Seger/Metallica/Linkin Park cases as
  fixtures), and for the search order ("numb", "night moves bob seger", "hound dog elvis").
- Re-run the Autoplay and search scripts on the owner's library copy and compare before/after.

## Left to the builder

Exact weights in the score, how version suffixes are trimmed (reuse versions.py), and whether the
era cut-offs need adjusting after the library check (owner sees the results).

Android: both are server-side (the app calls `/api/search` and `/similar`), so nothing to port;
check that the native app uses those endpoints.

## Calibration on the owner's library (2026-12-06, decided while building)

Run on a private copy of the server's backup (3 sessions × 60 songs from Night Moves, Hound
Dog, Gin and Juice, Enter Sandman, Numb). What changed from the design above, and why:

- **Common share 15%, counted once per real artist.** Shared credits ("Snoop Dogg, Dr. Dre")
  are split into their artists (credits.py), for genres and for eras; counting every credit as
  an artist made "hip hop" look common and let metal follow Snoop Dogg.
  At 20%, "hard rock" and "alternative rock" (16–17% of artists) linked Metallica to Foo Fighters.
- **The fence follows the session's main genres** (autoplay.backed): a genre counts when at
  least two of the session's artists, and a fifth of them, have it, plus the chosen songs'
  genres; when nothing is that well backed, the best-backed ones. Following the last four songs'
  genres let one Led Zeppelin song open the door to Black Sabbath, then Iron Maiden and Ozzy.
- **A song must share a genre, or at least half its genre words**, with what's followed.
- **Sound no longer lets a song across a genre fence.** On this library sound.nearest put Iron
  Maiden and My Chemical Romance nearer Hound Dog than Elvis's own songs, and live Black Sabbath
  "sounded like" Night Moves (0.8+). Sound still ranks songs. This retires the earlier owner
  choice that a quiet song of another genre may follow by feel (Hurt → a quiet Slipknot song).
- **Era within 10 years when the chosen artist has no telling genre** (Bob Seger is only "rock"):
  Iron Maiden and Ozzy (1980) stay out, Cash, Elvis, Creedence, Fleetwood Mac, Smokie, Queen in.
- **Songs with no telling genre rank lower** (not out) when the session has genres.
- Search: also songs *by* the named artist before songs naming them ("johnny cash", "snoop"),
  little words ("the") never name an artist, and an artist's hits (the song on most of their
  albums) break ties after the person's plays.

Results: Hound Dog → Johnny Cash, Fleetwood Mac, Jerry Lee Lewis, Willie Nelson, Waylon Jennings;
Gin and Juice → Dr. Dre, Afroman, Eminem, Kurupt; Enter Sandman → Sabaton, Sepultura, Nightwish,
Megadeth, Linkin Park; Night Moves → Cash, Elvis, Fleetwood Mac, Creedence, Zeppelin, Smokie, and
some Black Sabbath (MusicBrainz calls them "classic rock" like the Doors and Zeppelin).

Known limits: artists MusicBrainz hasn't been asked about yet (The Cranberries, added after the
last daily check) have no genres until the next check; an artist whose library albums are all
later compilations (The Kinks: 2012) gets a late era.
