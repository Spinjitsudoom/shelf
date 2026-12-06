"""A song's genres: its own genre tag (which may list several: "Metal; Hard Rock"), plus its
artists' genres (each of a shared credit's, see credits.py) from MusicBrainz (looked up by the daily new-releases check, see releases.py).

File tags are often missing or loose ("Rock" on a thrash album), and MusicBrainz's genres are
voted on by its editors, so together they find "metal" songs the tags alone would miss. Genres
are compared lowercase with hyphens as spaces: "Hip-Hop" and "hip hop" are the same.
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import credits
from .videos import fold


@lru_cache(maxsize=65536)
def norm(genre: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[-_]", " ", genre or "").lower()).strip()


def split_tag(tag: str | None) -> set[str]:
    """ "Metal; Hard-Rock / Grunge" -> {"metal", "hard rock", "grunge"}."""
    return set(_split(tag or ""))


@lru_cache(maxsize=65536)
def _split(tag: str) -> frozenset[str]:
    return frozenset(n for n in (norm(g) for g in re.split(r"[;/,|]", tag)) if n)


# Songs share a handful of genre tags and artists, so their genres are worked out once each.
_memo: dict = {"key": None, "map": {}}


def song_genres(row, artist_genres: dict[str, list[str]]) -> frozenset[str]:
    key = (row["genre"], row["artist"], row["album_artist_name"])
    sig = (id(artist_genres), len(artist_genres), id(credits._state["known"]))  # new names: new splits
    if _memo["key"] != sig:
        _memo.update(key=sig, map={}, ref=artist_genres)  # ref: keeps the id from being reused
    got = _memo["map"].get(key)
    if got is None:
        out = set(_split(row["genre"] or ""))
        # The credit as MusicBrainz may know it, and each artist of a shared one ("Roy Orbison,
        # Johnny Cash" has Johnny Cash's genres).
        for name in (row["artist"], row["album_artist_name"]):
            for who in {name, *credits.names(name)} if name else ():
                out |= {norm(g) for g in artist_genres.get(fold(who), [])}
        got = frozenset(out)
        if len(_memo["map"]) < 200000:
            _memo["map"][key] = got
    return got


# Words too loose to tie genres together ("music", "and"), and ones that name an era or a
# format rather than a sound.
_LOOSE = {"music", "and", "n", "the", "of", "&", "new", "modern", "classic", "contemporary", "alternative",
          "indie", "other", "misc", "various", "soundtrack", "retrospective", "best", "hits"}


@lru_cache(maxsize=65536)
def words(genres: frozenset[str]) -> frozenset[str]:
    """The words of some genres that say something about the sound: {"power metal"} -> {"power", "metal"}."""
    return frozenset(w for g in genres for w in re.split(r"[\s&+]+", g) if len(w) > 1 and w not in _LOOSE)


def library_genres(rows, artist_genres: dict[str, list[str]]) -> list[str]:
    """Every genre the library has, by tag or artist, as names to show ("Thrash Metal")."""
    names: dict[str, str] = {}
    for r in rows:
        for g in re.split(r"[;/,|]", r["genre"] or ""):
            if norm(g):
                names.setdefault(norm(g), g.strip())
    for gs in artist_genres.values():
        for g in gs:
            names.setdefault(norm(g), g.title())
    return sorted(names.values(), key=str.lower)
