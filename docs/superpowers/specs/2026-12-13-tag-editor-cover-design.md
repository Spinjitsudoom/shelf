# Album covers in the tag editor

Approved by the owner 2026-12-13.

## Why

The tag editor (Admin → Edit tags → an album) fixes an album's details, but a wrong or missing
cover has to be fixed somewhere else (Library health's "Choose cover", only for albums with no
cover at all). The owner wants the cover set on the same page, and wants it to travel with the
music: in the album's folder, and inside the songs that have no picture of their own.

## Approaches

1. Inside every song file: seen everywhere, but every file is rewritten and a folder picture
   still beats it in Shelf.
2. **cover.jpg in the album's folder (picked)**, plus, the owner's addition, the picture written
   into the songs that have no art. One file write for most players; songs without art carry it.
3. Shelf's data folder only (like "Choose cover"): nothing in the music folders changes, but
   only Shelf sees it.

## What it does

- The album page of the tag editor shows the album's cover next to its fields, with
  **Upload a picture** (JPEG, PNG or WebP, 20 MB at most) and **Find on MusicBrainz** (the
  chooser Library health already has).
- A picked cover waits like any other edit: the thumbnail shows it, Save lights up, Cancel
  and "Leave without saving?" treat it like a changed field.
- Save writes, as part of the same tag job with its progress:
  - `cover.jpg` in the album's folder (above CD1/Disc 2 folders). Any `cover.*` picture
    already there, and any picture Shelf would pick first in a disc folder, is moved into
    Shelf's data folder (`covers-replaced/`), never deleted.
  - The picture into each of the album's songs that has none (MP3/ID3, FLAC, M4A, Ogg
    Vorbis, Opus), with the same safe copy-check-replace as tag writes. Songs with art are
    left alone. Files that can't hold one, or fail, go in the "Couldn't write" list.
  - A cover chosen earlier in Admin for this album is dropped, so the new one shows.
- The picture is stored as a JPEG, at most 1500 px on its longest side.
- Shelf's album shows the new cover at once, including where the new `cover.jpg` has the same
  path as the old one (the cover's address changes, so browsers and apps don't keep the old).

## Not included

Android (it has no tag editor), replacing art inside songs that already carry it, per-song
covers.

## Builder's calls (mine, not the owner's)

- A folder shared with other albums' songs (loose songs in an artist folder) gets no
  `cover.jpg`, which would become every album's cover there; the cover is kept in Shelf's data
  folder for that album instead, and still written into its songs without art.
- A picked picture is checked and converted when picked, kept for a day under the data folder,
  and named by a token in the save.
- Each save keeps a `cover` line in the tag edit history.
