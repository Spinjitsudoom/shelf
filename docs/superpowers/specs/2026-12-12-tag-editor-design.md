# Tag editor in Admin: design

Date: 2026-12-12. Status: approved by the owner in conversation; written up for planning.

## Why

The owner tags music with ArtiSync and keeps doing so. While using Shelf they spot small mistakes
(a typo in a title, a wrong year, a missing genre, an artist spelt two ways) and want to fix them
without leaving Shelf. This is a convenience editor for quick fixes, not a second ArtiSync.

A second project, **genre picking for better recommendations**, was raised at the same time. It
gets its own design after this one.

## Goals

- Admins can edit a song's tags and an album's tags from the Admin dashboard.
- Admins can browse every artist on the server, A to Z, and rename an artist across all their
  songs.
- Edits are written **into the music files**, so ArtiSync, Plex and every other app see them,
  and the file stays the one truth.
- Writing never risks the original file: copy, write, check, swap.
- Plays, likes, playlists, found covers and measurements stay with the songs and albums after an
  edit.

## Non-goals

- Cover editing (the cover finder in Admin does that), lyrics, ReplayGain or other tags.
- Looking tags up online (MusicBrainz tagging), renaming or moving files and folders.
- An undo button. The old values are recorded (see "Record of edits"), so an undo can come later.
- Any native Android screen: Admin opens as a web page inside the app already.

## Anti-goals (a failure even if it works)

- **Admin tools showing up in the normal UI.** The owner's rule: an admin using Shelf sees the
  same UI as everyone else; admin tools stay in the Admin dashboard. No "Edit details" in album
  pages, song menus or the player.
- **A damaged or lost music file.** The server's drive F: is failing and holds the only copy of
  the library. A failed write must leave the original exactly as it was.
- Touching tags the admin didn't change (covers, ReplayGain, lyrics, MusicBrainz ids, comments).

## Approaches considered

**Where an edit is stored.**
1. Into the file (chosen by the owner). One truth, matches the ArtiSync workflow; needs a safe write.
2. Only in Shelf's database as an override. Never touches files, but two sets of tags drift apart,
   and Shelf must decide which wins when ArtiSync retags. Rejected.

**Where the editor lives.**
1. "Edit details" on album pages and song menus for admins. Rejected by the owner: admin tools
   stay in Admin.
2. A group inside the Admin page holding everything. Rejected: the group column is narrow and
   the album song table would be cramped, and Admin refreshes around it.
3. **A search box and "Browse all artists" in an Admin group, with the editing on its own Admin
   pages (chosen).** Full width for an album's songs, one Save for the whole album.

## What it is

### Entry: Admin ▸ Edit tags (a new group)

```
Admin ▸ Edit tags
  [ search songs and albums…  ]          [Browse all artists →]
  Albums   Hybrid Theory — Linkin Park · 2000
  Songs    Papercut — Linkin Park · Hybrid Theory
```

- Search finds albums and songs (and artists, which open the artist page). Picking an album opens
  its editor; picking a song opens its album's editor with that song's row highlighted and
  scrolled to.
- The group sits with the other library groups in the side menu.

### Page: all artists (`#/admin/tags/artists`)

```
Edit tags ‹ Admin
  [ filter… ]    A B C D … Z
  A  AC/DC · 12 albums · 140 songs
     Avenged Sevenfold · 8 albums · 96 songs
  B  Billy Idol · 6 albums · 71 songs
```

- Everyone credited on a song or as an album artist, split the way artist pages split credits
  ("A & B" shows under both; "Bob Marley & The Wailers" stays one).
- A filter box and A–Z jump letters. The list loads in chunks so a large library stays quick.

### Page: one artist (`#/admin/tags/artist/<id>`)

```
Edit tags ‹ All artists
  Billy Idol                                   [Rename artist]
  Rebel Yell (1983) · 9 songs                  → album editor
  Whiplash Smile (1986) · 10 songs             → album editor
  Songs on other albums: 3                     → listed below, each opens its album editor
```

**Rename artist:** a field with the new name, then a confirmation that says how many songs and
files will change ("Changes 140 songs in 12 albums"). It writes the name into the artist and album
artist tags of every song that credits them. In a shared credit ("Linkin park & Jay-Z") only that
name's part is replaced. A progress bar while it runs; at the end, a list of any files it
couldn't write, with the reason. Renaming to a name that already exists merges the two (the
confirmation says so: "Linkin Park already has 8 albums: these join them").

### Page: album editor (`#/admin/tags/album/<id>`)

```
Edit tags ‹ Billy Idol
  Album [Rebel Yell     ]  Album artist [Billy Idol]  Year [1983]  Genre [Rock      ▾]
  #   Title                    Artist          Disc   Genre
  [1] [Rebel Yell          ]   [Billy Idol ]   [1]    [Rock      ]
  [2] [Daytime Drama       ]   [Billy Idol ]   [1]    [Rock      ]
  …
                                         [Cancel]  [Save 2 changes]
```

- **Album fields** (album, album artist, year, genre) are written into every song on the album.
  Changing the album genre fills each song's genre field too; a song's own genre can then differ.
- **Song fields:** track number, title, artist, disc number, genre.
- Changed fields are marked; Save says how many songs change. Only the fields changed are
  written; every other tag in the file stays.
- Genre fields suggest the genres already in the library as you type.
- Leaving the page with unsaved changes asks first.

### Saving: the safe write

For each file to change:
1. Copy it to a temporary file in the same folder (same drive, so the swap is a rename).
2. Write the changed tags into the copy with mutagen (already used to read tags).
3. Read the copy back and check every changed field reads as intended and the audio length and
   size are sane (length within a second of the original).
4. Swap the copy in place of the original (`os.replace`). Remove the temporary file on any
   failure.

A file that can't be written is left untouched and reported by name with the reason: a format
mutagen can't tag, a read-only folder or share, a full disk, the check in step 3 failing, or
Windows refusing the swap because the file is open (being streamed). "In use: try again in a
moment" for the last.

Then Shelf rescans just those files at once (not a full library scan), so the edit shows
immediately.

### Keeping history with the songs

Songs keep their ids (same path), so likes, playlists, resume points and measurements stay.
An album's identity is its folder plus its album title (`album_key`), so **renaming an album
changes its key**. The editor moves what is keyed on it, as the move-detection in the scanner
already does for moved music: plays' `album_key`, `covers_kept`, and the found cover file
(`coverfix.override_path`). The album row is rebuilt under the new key with a new id, so the
editor also carries over what points at the album's id or row (builder's call, checked against
the schema): album stars (`stars` kind album: Favourites / Subsonic stars), album share links
(`shares` kind album, so a shared link keeps working), and the album's `added_at` (so it doesn't
jump to the top of Recently added).

**Artist renames** don't change album keys (the key has no artist), but things are kept by the
artist's name: follows (`stars` kind artist, see `follows.py`), and the artist's fetched photo,
About and MusicBrainz genres (`artist_cache`). A rename moves the follows to the new name (a
merge keeps one follow per person) and leaves the cache to refetch under the new name (it's
re-fetchable; a wrong spelling's cache isn't worth keeping).

### Record of edits

Each saved edit adds rows to a new table (who, when, file, field, old value, new value). Nothing
reads it yet; it makes an undo or a "recent edits" list possible later and lets a mistaken artist
rename be reversed by hand.

## Constraints

- Server runs on Windows (installer) and Linux. The library is on F:, failing, only copy.
- Formats in the library: mostly FLAC and MP3, some M4A/OGG. ID3 tags keep the version the file
  already has (ArtiSync may write v2.3).
- The library convention (from the owner's imports): year-only date, disc as `n/N`, one genre.
  Keep a disc or track total (`/N`) that's already there.
- Admin pages are plain ES modules in `web/js/`, built with `settingsnav.js`'s `shell`/`group`;
  bump the `sw.js` cache name.
- Admins only: every new endpoint under `/api/admin/…`.
- Every change is committed and pushed; no Claude co-author trailer.

## Left to the builder

- Endpoint shapes, the job/progress mechanism for artist renames (reuse whatever Admin uses for
  long jobs, e.g. the cover finder), and the record table's schema.
- How the artist list is computed and paged.
- What "artist id" means for the artist page (the existing artist pages' ids if they fit).
- Tests: tag writing on generated files of each format, the failure path leaving the original
  byte-for-byte, album-key moves, the API's admin checks; a headless browser check for the pages.
