# Browse all, genre and decade pages: design

Approved by the owner from the mockup (https://claude.ai/artifact/GRuZssm8T5kBG6RVSwqLQC), "combine the 2"
genre page version, 2026-12-13.

## Why

The grid button in the top search bar only opened Albums. The owner wants it to open a page of
coloured tiles to wander the shelf from, and genres to have pages of their own, the way big
streaming apps do, built from Shelf's own library and the person's own listening.

## What

- **Browse all** (`#/browse`; the grid button; also under the search box while nothing is typed,
  after recent searches). Three groups of tiles, each tile coloured from an album, that album's
  cover tilted in its corner:
  - **Your library**: Albums, Artists, Playlists, Podcasts, Made for you, New releases (followed
    artists' releases not on the shelf), Recently added, Friend activity.
  - **Genres**: the broad genres (picks.UMBRELLAS) the library has at least 20 songs of, most songs
    first.
  - **Decades**: each decade with at least 20 songs (by year tag), oldest first.
- **Made for you** (`#/made`): every mix of the day in one grid (there was no page for them besides
  Home's row).
- **Genre page** (`#/genre/<genre>`), **decade page** (`#/decade/<year>`), and the two together
  (`#/genre/<genre>?decade=<year>`, from a genre page's decade cards). Top to bottom:
  1. Header: kind (Genre / Decade), title, colour fading into the page, the lead album's cover
     tilted at the right, Play and Shuffle (all of the page's songs, shuffled for Shuffle).
  2. **Mixes from your <x>**: up to four, each a normal mix (opens on the mix page, plays, saves as
     a playlist, offline as other mixes are):
     - **<X> Mix**: your most-played of it plus songs that fit them (playlist recommendations),
       new every day; without plays, a day's sample of it and songs that fit.
     - **<X> Deep Cuts**: songs of it not played in 180 days or never, from the artists you play
       most of it first; new every day.
     - **New in <X>**: newest added first.
     - **<X> Favourites**: the hearted ones, newest heart first.
     A mix with fewer than 5 songs isn't shown.
  3. **Top <x> artists** and **<x> albums** (up to 30 each, by your plays then song count; one row
     shown, Show all opens the rest in place) and **Top <x> songs** (10: your most played, then
     songs of the albums with the most of it).
  4. **<X> by decade** (genre pages) or **<X> by genre** (decade pages): cards for the combined
     page, each with at least 5 songs.
  5. **Near <x>** (genre pages only): narrower genres of it (≥ 5 songs, most first, up to 6), then
     other broad genres sharing the most artists with it; up to 12 tiles.
- Android (native app): the same Browse tiles under its search box while nothing is typed, the
  same Made for you, genre and decade pages. Shelf Lite and the desktop player get the web pages.

## Decisions

- Genres are matched the way genre picks do (`picks.matches` on `genres.song_genres`: tags plus
  MusicBrainz artist genres): Rock includes Hard Rock and Punk Rock songs.
- Tile and mix colours come from the lead album's colour (albums.color); the apps darken it until
  white text on it reaches 4.5:1. No colour: the existing name-based fallback.
- Classic scoring only (affinity, playlist recommendations); no models.
- Mix keys `g.<kind>.<decade or 0>.<base64url genre>` go through `/api/mixes/{key}`, so every
  client's mix page and play-context route work unchanged.
- Worked out on the server, cached per person per day and library change; the Browse tiles cached
  per library change.

## Not doing

- No narrower-genre tiles on Browse all (only on genre pages, under Near).
- No editing of genres here (Settings → Your genres stays the place for picks).
