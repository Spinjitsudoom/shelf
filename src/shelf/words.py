"""Word suggestions for the console keyboard: names in the library that finish the word being
typed, for picking instead of spelling them out with a controller.

Any word of a name counts ("church" finds "Metal Church"), compared folded ("cafe" finds "Café").
Artists come first, then albums, genres and song titles; within each, shorter names first. A
name that is several things (an album and its title song) comes once.
"""

from __future__ import annotations

import bisect
import re

from . import credits, genres
from .videos import fold

ARTIST, ALBUM, GENRE, SONG = range(4)
_WORD = re.compile(r"[^\W_]+")


class Index:
    def __init__(self, names: dict[str, tuple[int, str]]):
        entries = []
        for key, (rank, name) in names.items():
            for w in set(_WORD.findall(key)):
                entries.append((w, rank, len(name), name))
        entries.sort()
        self._entries = entries

    def complete(self, prefix: str, n: int = 5) -> list[str]:
        """Up to `n` names with a word starting with `prefix`."""
        p = fold(prefix).strip()
        if not p:
            return []
        i = bisect.bisect_left(self._entries, (p,))
        found: dict[str, tuple[int, int, str]] = {}
        while i < len(self._entries) and self._entries[i][0].startswith(p):
            _, rank, size, name = self._entries[i]
            found.setdefault(name, (rank, size, name))
            i += 1
        return [name for _, _, name in sorted(found.values())[:n]]


def index(rows, artist_genres: dict[str, list[str]]) -> Index:
    """The library's names (artists, albums, genres, song titles), each once, at its best kind."""
    names: dict[str, tuple[int, str]] = {}

    def add(name: str | None, rank: int) -> None:
        if not name or len(name) > 80:
            return
        key = fold(name)
        if key not in names or names[key][0] > rank:
            names[key] = (rank, name)

    for r in rows:
        for credit in (r["artist"], r["album_artist_name"]):
            for name in credits.names(credit):
                add(name, ARTIST)
        add(r["album_title"], ALBUM)
        add(r["title"], SONG)
    for g in genres.library_genres(rows, artist_genres):
        add(g, GENRE)
    return Index(names)
