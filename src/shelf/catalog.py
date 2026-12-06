"""The library catalog: one compact copy of the songs in memory, shared by Home, Mixes, Autoplay,
radio and the rest, instead of each loading every song with every column each time.

A Song carries what choosing songs and showing them read (db.CATALOG_FIELDS, plus its album's id,
title, artist and cover), and answers song["artist"] as a database row does, so the code that
scores songs works on either. Sound measurements are kept as bytes and read as numbers.

Kept current by reading only what changed: triggers count changes (library_rev) and stamp each
changed song (tracks.rev), so a refresh reads one row when nothing changed, and the changed songs,
the list of ids (from a small index) and the 3,000-odd albums when something did. A snapshot never
changes once made: a refresh makes a new one from the old plus the changes, so readers never wait
for one being refreshed and never see half of one.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

from .db import CATALOG_FIELDS, session

ALBUM_FIELDS = ("album_id", "album_title", "album_artist_name", "cover_src")
_ROW_FIELDS = ("id", *[c for c in CATALOG_FIELDS if c != "sound"])
NAMES = (*_ROW_FIELDS, *ALBUM_FIELDS, "sound")
_KNOWN = frozenset(NAMES)
# Text many songs share: each value kept once.
_SHARED = frozenset({"artist", "album_artist", "album", "album_key", "genre", "codec", "mime", "musical_key",
                     "album_title", "album_artist_name", "cover_src"})
_SELECT = (f"SELECT {', '.join('t.' + c for c in _ROW_FIELDS)}, t.sound, a.id AS album_id, a.title AS album_title,"
           " a.artist AS album_artist_name, a.cover_src FROM tracks t JOIN albums a ON a.key = t.album_key")


class Song:
    """One song, as the catalog holds it: song["title"], song.keys(), like a sqlite3.Row."""

    __slots__ = (*_ROW_FIELDS, *ALBUM_FIELDS, "_sound")

    def __getitem__(self, name: str):
        if name not in _KNOWN:
            raise KeyError(name)
        if name == "sound":
            if self._sound is None:
                return None
            import numpy as np

            return np.frombuffer(self._sound, dtype=np.float64)
        return getattr(self, name)

    def keys(self) -> tuple[str, ...]:
        return NAMES

    def __repr__(self) -> str:
        return f"<Song {self.id} {self.artist!r} - {self.title!r}>"


def _song(row) -> Song:
    s = Song.__new__(Song)
    for name in (*_ROW_FIELDS, *ALBUM_FIELDS):
        v = row[name]
        setattr(s, name, sys.intern(v) if name in _SHARED and isinstance(v, str) else v)
    raw = row["sound"]
    if raw:
        import numpy as np

        s._sound = np.asarray(json.loads(raw), dtype=np.float64).tobytes()
    else:
        s._sound = None
    return s


class Snapshot:
    """The songs at one moment. Never changed after it's made."""

    def __init__(self, by_id: dict[int, Song], songs_rev: int, albums_rev: int, albums: dict[str, tuple]):
        self.by_id = by_id
        self.songs: tuple[Song, ...] = tuple(by_id[i] for i in sorted(by_id))
        self.songs_rev, self.albums_rev = songs_rev, albums_rev
        self.albums = albums  # album key -> (id, title, artist, cover_src)
        self._ids: list[int] | None = None
        self._matrix = None

    @property
    def sound_ids(self) -> list[int]:
        """The measured songs, in the order of sound_matrix's rows."""
        if self._ids is None:
            self._ids = [s.id for s in self.songs if s._sound is not None]
        return self._ids

    @property
    def sound_matrix(self):
        """The measured songs' sound numbers as they're stored (one row each), or None. Made
        the first time it's asked for."""
        if self._matrix is None and self.sound_ids:
            import numpy as np

            raw = b"".join(self.by_id[i]._sound for i in self.sound_ids)
            self._matrix = np.frombuffer(raw, dtype=np.float64).reshape(len(self.sound_ids), -1)
        return self._matrix


_lock = threading.Lock()
_current: dict[str, Snapshot] = {}


def _load_songs(conn, since: int | None = None, keys: list[str] | None = None) -> list:
    """Songs joined with their albums: all, those stamped after `since`, or those on albums `keys`."""
    if keys is not None:
        out = []
        for i in range(0, len(keys), 500):
            part = keys[i:i + 500]
            out += conn.execute(f"{_SELECT} WHERE t.album_key IN ({','.join('?' * len(part))})", part).fetchall()
        return out
    if since is not None:
        return conn.execute(f"{_SELECT} WHERE t.rev > ?", (since,)).fetchall()
    return conn.execute(_SELECT).fetchall()


def _albums(conn) -> dict[str, tuple]:
    return {r[0]: tuple(r[1:]) for r in conn.execute("SELECT key, id, title, artist, cover_src FROM albums")}


def _full(conn, songs_rev: int, albums_rev: int) -> Snapshot:
    albums = _albums(conn)
    rows = _load_songs(conn)
    return Snapshot({r["id"]: _song(r) for r in rows}, songs_rev, albums_rev, albums)


def _refresh(conn, old: Snapshot | None) -> Snapshot:
    # The counter first: a change made while the songs are read gets a later stamp, so the next
    # refresh picks it up.
    songs_rev, albums_rev = conn.execute("SELECT songs, albums FROM library_rev").fetchone()
    if old is None or songs_rev < old.songs_rev or albums_rev < old.albums_rev:  # first, or a restored database
        return _full(conn, songs_rev, albums_rev)
    if (songs_rev, albums_rev) == (old.songs_rev, old.albums_rev):
        return old
    by_id = dict(old.by_id)
    albums = old.albums
    if albums_rev != old.albums_rev:
        albums = _albums(conn)
        gone = old.albums.keys() - albums.keys()
        if gone:
            by_id = {i: s for i, s in by_id.items() if s.album_key not in gone}
        changed = [k for k, v in albums.items() if old.albums.get(k) != v]
        for r in _load_songs(conn, keys=changed):
            by_id[r["id"]] = _song(r)
    if songs_rev != old.songs_rev:
        for r in _load_songs(conn, since=old.songs_rev):
            by_id[r["id"]] = _song(r)
        there = {r[0] for r in conn.execute("SELECT id FROM tracks")}
        by_id = {i: s for i, s in by_id.items() if i in there}
    return Snapshot(by_id, songs_rev, albums_rev, albums)


def get(db_path: Path) -> Snapshot:
    """The current snapshot of the library, refreshed first if the database changed."""
    key = str(db_path)
    with _lock:  # one refresh at a time; the others then find it done
        with session(db_path) as conn:
            snap = _refresh(conn, _current.get(key))
        _current[key] = snap
        return snap


def forget() -> None:
    """Drop every snapshot (a restored database, tests): the next get() reads the library again."""
    with _lock:
        _current.clear()
