"""Genre picks: each person can set genres to More or Less, and suggestions lean that way.

- **The picker** offers a short list of broad genres (UMBRELLAS) the library has at least
  UMBRELLA_MIN songs of, each opening to the narrower genres it has (up to NARROWER_MAX, at least
  NARROWER_MIN songs each, the most songs first). MusicBrainz's genres are too many and too loose
  to show as they are.
- **Matching**: a pick fits a genre when it is that genre, or appears in it as whole words
  ("metal" fits "thrash metal", not "metalcore"; "hip hop" fits "southern hip hop"). Genres are
  compared as genres.norm gives them.
- **A song's lean**: of the picks that fit any of its genres, the most specific (the most words)
  decides: More punk beats Less rock on a punk rock song. Picks as specific as each other that
  disagree cancel out. More adds MORE to a suggestion's score (about 0..10), Less adds LESS: Less is
  stronger, as it's asked for to come up rarely. Music someone chooses still plays: this only
  steers suggestions.
"""

from __future__ import annotations

from typing import Callable

from .genres import norm

UMBRELLAS = ["Rock", "Metal", "Pop", "Hip Hop", "Electronic", "Dance", "R&B", "Soul", "Funk", "Jazz", "Blues",
             "Country", "Folk", "Punk", "Indie", "Classical", "Reggae", "Latin", "Soundtrack", "World", "Gospel",
             "Ambient"]
UMBRELLA_MIN = 20
NARROWER_MIN = 5
NARROWER_MAX = 24
MORE = 1.5
LESS = -3.0


def matches(pick: str, genre: str) -> bool:
    """Whether `pick` is `genre` or whole words of it (both normed)."""
    return pick == genre or f" {pick} " in f" {genre} "


_lean_memo: dict = {}


def lean_of(song_genres: frozenset[str], picks: dict[str, int]) -> float:
    """How a song leans for someone: MORE, LESS or 0.0 (see the module's notes)."""
    if not picks or not song_genres:
        return 0.0
    key = (song_genres, tuple(sorted(picks.items())))
    got = _lean_memo.get(key)
    if got is None:
        best, total = 0, 0
        for pick, v in picks.items():
            if not v or not any(matches(pick, g) for g in song_genres):
                continue
            words = len(pick.split())
            if words > best:
                best, total = words, v
            elif words == best:
                total += v
        got = MORE if total > 0 else LESS if total < 0 else 0.0
        if len(_lean_memo) > 200000:
            _lean_memo.clear()
        _lean_memo[key] = got
    return got


def artist_mult(leans: list[float]) -> float:
    """How much an artist's weight counts in Shelf Mixes, from their songs' leans: more when most
    of their songs lean More, much less when most lean Less."""
    if not leans:
        return 1.0
    half = len(leans) / 2
    if sum(1 for x in leans if x > 0) > half:
        return 1.5
    if sum(1 for x in leans if x < 0) > half:
        return 0.3
    return 1.0


def picker(rows, genres_of: Callable[[object], frozenset[str]], names: dict[str, str], picks: dict[str, int]) -> dict:
    """The picker's genres: the umbrellas the library has enough of, each with its narrower
    genres, and someone's picks on them; picks shown nowhere else go in "other"."""
    sets: dict[frozenset, int] = {}
    for r in rows:
        g = genres_of(r)
        if g:
            sets[g] = sets.get(g, 0) + 1
    per_genre: dict[str, int] = {}
    for gs, n in sets.items():
        for g in gs:
            per_genre[g] = per_genre.get(g, 0) + n
    shown: set[str] = set()
    umbrellas = []
    for name in UMBRELLAS:
        u = norm(name)
        songs = sum(n for gs, n in sets.items() if any(matches(u, g) for g in gs))
        if songs < UMBRELLA_MIN:
            continue
        narrower = sorted(((g, n) for g, n in per_genre.items() if g != u and matches(u, g) and n >= NARROWER_MIN),
                          key=lambda x: (-x[1], x[0]))[:NARROWER_MAX]
        umbrellas.append({"genre": u, "name": name, "songs": songs, "pick": picks.get(u, 0),
                          "narrower": [{"genre": g, "name": names.get(g) or g.title(), "songs": n, "pick": picks.get(g, 0)}
                                       for g, n in narrower]})
        shown.add(u)
        shown.update(g for g, _ in narrower)
    other = [{"genre": g, "name": names.get(g) or g.title(), "pick": v}
             for g, v in sorted(picks.items()) if v and g not in shown]
    return {"umbrellas": umbrellas, "other": other}


def song_lean(song_genres: frozenset[str], picks: dict[str, int], chosen: frozenset[str] = frozenset()) -> float:
    """lean_of, except that Less doesn't count against a song sharing a genre with the songs the
    person chose (`chosen`: Autoplay's starting point): choosing it overrides the pick."""
    lean = lean_of(song_genres, picks)
    if lean < 0 and chosen and song_genres & chosen:
        return 0.0
    return lean
