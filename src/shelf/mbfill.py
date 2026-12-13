"""Albums and their MusicBrainz release: which release an album is (its songs' Album Id tag,
one picked on the tag editor's page, or one found sure, see mbtags.py), and the details it gives
for the album's songs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from . import mbtags, releases
from .videos import fold


def album_songs(conn, album_key: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, path, size, mtime, title, artist, album_artist, track_no, disc_no, year, genre, duration, has_art "
        "FROM tracks WHERE album_key = ? ORDER BY COALESCE(disc_no, 1), COALESCE(track_no, 9999), path", (album_key,))]


def tagged_release(album_row) -> str | None:
    """The release the album's songs name (their MusicBrainz Album Id tag)."""
    try:
        extra = json.loads(album_row["extra"] or "{}")
    except (ValueError, TypeError, IndexError, KeyError):
        return None
    mbid = extra.get("album_mbid")
    return mbid.lower() if isinstance(mbid, str) else None


def remembered(conn, album_key: str) -> str | None:
    r = conn.execute("SELECT release_id FROM mb_albums WHERE album_key = ?", (album_key,)).fetchone()
    return r[0] if r else None


def remember(conn, album_key: str, release_id: str, picked: bool) -> None:
    conn.execute("INSERT INTO mb_albums(album_key, release_id, picked) VALUES(?, ?, ?) "
                 "ON CONFLICT(album_key) DO UPDATE SET picked = CASE WHEN release_id = excluded.release_id "
                 "THEN MAX(picked, excluded.picked) ELSE excluded.picked END, release_id = excluded.release_id",
                 (album_key, release_id, int(picked)))


def known_genres(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT genre FROM tracks WHERE genre IS NOT NULL AND genre != ''")]


def details(db_path: Path, release: dict, songs: list[dict], known: list[str],
            get: Callable | None = None) -> tuple[dict, dict[int, dict]]:
    """(album values, {song id: values}) from a release: the genre is the release group's,
    else its artist's (as Shelf learned them), else none."""
    names = mbtags.group_genres(release["groupId"], get=get) if release.get("groupId") else []
    if not names:
        names = releases.artist_genres(db_path).get(fold(release["artist"]), [])
    album = mbtags.album_values(release, names, known)
    return album, mbtags.song_values(release, mbtags.pair(songs, release), album["genre"])
