# Song details from MusicBrainz

Approved by the owner 2026-12-13 ("looks good").

## Why

The tag editor (Admin → Edit tags → an album) fixes details by hand. The owner wants
MusicBrainz to fill them: a button per field on the album page, and the library's missing
details looked up after scans and written straight into the music files (the owner picked
"into the files" over "Shelf only" and "a review list").

## Approaches

1. **Into the music files, only empty fields, only sure matches (picked by the owner).** Other
   apps see it; the cost is Shelf writing to the music unattended (F: is the only copy and has
   bad sectors), so matching is strict and every change is listed.
2. Shelf's own library only, files written later from Admin: safe, but needs an overlay that
   every rescan respects.
3. A review list in Admin: nothing changes until approved per album.

## Which release

Everything comes from one MusicBrainz release for the album:
- the release named by the songs' MusicBrainz Album Id tag, if they have one;
- else one picked earlier on the album page (remembered);
- else a search by album title and artist (releases, not release groups: their track lists).

**Sure** (needed for scans; the page takes a sure match without asking): the title is the same
(editions aside, `releases.base_title`), the artist is the same (as `coverfix.good_match`), the
search score is 90 or more, the release has exactly as many tracks as the album has songs,
and every song pairs with a track whose length is within 3 seconds. Songs pair by disc and track
number where they have them, else by title (folded). Up to 3 candidates are fetched in full and
checked; the first that passes wins. Albums whose artist is "Unknown Artist" are not searched.

## What a release gives

| Field | From |
|---|---|
| Album | release title |
| Album artist | release artist credit (names with their join phrases) |
| Year | release group's first release year (the original year, not a reissue's) |
| Genre | release group's genres, most votes first; else the artist's (Shelf already keeps them, `mb_artist_genres`); else nothing. Spelled as the library already spells it if it has that genre (compared with `genres.norm`), else each word capitalised |
| Title, Artist | the track's title and artist credit |
| # | the track's number |
| Disc | the medium's position, only when the release has more than one disc |
| Song genre | the album's genre |

## On the album page

- Each album field (Album, Album artist, Year, Genre) has a small MusicBrainz button. Each song
  column (#, Title, Artist, Disc, Genre) has one in its header that fills that column for every
  song paired with a track. (My call: one per column, not one per cell.)
- The first press settles the release: a sure one is used at once; otherwise a chooser opens
  (like the cover chooser) listing releases with title, artist, year, country, format and track
  count, best first. The pick is remembered for the album. Nothing found: a toast says so.
- Filled values are ordinary changes: highlighted, counted on Save, undone by Cancel. Nothing is
  written until Save. Songs that didn't pair are left alone, and a toast says so ("Filled 10 of
  12 songs").
- A MusicBrainz that's busy or unreachable gives a toast; nothing changes.

## After scans

- After each scan, a background pass looks at albums with an **empty** field: a song whose
  title is its file name, artist "Unknown Artist", no album artist, no track number, no year
  or no genre; or a disc number missing on a release with more than one disc. The album title
  is never filled by scans (Shelf shows the folder name for a missing one, and can't tell it
  from a real tag). (My call.)
- For a sure match, only the empty fields are written, through the tag job (the same safe
  write, read back, history in `tag_edits` with user id 0 = MusicBrainz). Never overwrites.
- Each album is looked up once: remembered with a signature of its songs (paths, sizes, dates).
  A changed album (new songs, retagged) is looked at again. After a write, the signature taken
  is the written one, so its own writes don't bring it back.
- MusicBrainz's limit (one request a second, the shared gate `releases.mb_fetch`) means the
  first pass takes hours; it runs on its own thread, never inside the scan.
- When the tag job is busy or a scan holds the library, the album's write waits and is tried
  again later; it is not marked done.
- Admin → Edit tags shows: a switch "Fill in missing details from MusicBrainz after scans"
  (on by default), how the pass is going ("Looking up 34 of 812 albums"), and the last 200
  changes it made (song, field, old → new, when).
- Turning it off stops the pass after the album it's on.

## Not included

- AcoustID (finding songs by their sound): put off earlier; albums with no usable title and
  artist are skipped.
- Writing MusicBrainz ids into the files; a search by typed title in the chooser; undo of the
  scan's changes (the tag editor fixes any).
- Android: Admin is in the web app only; nothing changes there.

## Left to the builder

Module layout, the remembered table's shape, request parameters, the exact look of the buttons
(an icon button in the label/header, `aria-label` "Fill Year from MusicBrainz").
