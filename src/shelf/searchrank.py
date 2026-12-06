"""The order search shows songs and albums in: the one typed first.

The database finds every song with all the words somewhere in its title, artist or album
(fuzzy.py), and these keys sort them (smaller first):

1. found as typed before found through a spelling or a nickname (fuzzy.py);
2. the fewest words found only in the album's name, so "night moves bob seger" puts the song
   Night Moves before Come To Poppa from the album Night Moves;
3. songs by the artist named before songs that only mention them ("johnny cash": his songs,
   not the guests on The Johnny Cash TV Show; "snoop": his, not Eminem's feat. Snoop Dogg);
4. how the title takes the words not used up by the artist: the whole title (its version and
   remaster parts aside), the start of it, every word whole, or only inside words, so "numb"
   is Numb before Number Ones;
5. the album version before live, demo, remix, acoustic and instrumental ones, unless the
   search names that kind ("in the end live");
6. the songs the person plays most; then the ones on the most albums in the library (an
   artist's hits are on their compilations too, so "bob seger" starts with Night Moves); then
   the earliest year (the original album before the compilations); then the title.
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import versions
from .fuzzy import Match

# Versions besides versions.kind()'s that a search should only give first when it asks for them.
_OTHER_TAKES = ("instrumental", "karaoke", "a cappella", "acapella", "backing track")

NONE, INSIDE, START, WHOLE = 0, 1, 2, 3

# Little words that say nothing about who a song is by ("the end" isn't a search for The Doors).
_SMALL = frozenset({"the", "a", "an", "and", "of", "in", "on", "to", "my", "me", "you", "i", "it", "is",
                    "le", "la", "les", "el", "los", "der", "die", "das"})


@lru_cache(maxsize=4096)
def _word(alt: str) -> tuple[re.Pattern, re.Pattern]:
    w = re.escape(alt)
    return re.compile(rf"(?<!\w){w}(?!\w)"), re.compile(rf"(?<!\w){w}")


def _alts(m: Match) -> list[str]:
    """What a search word stands for, folded: itself, its spellings and the artists it's a nickname of."""
    return [a for a in (versions.fold_text(x) for x in (m.term, *m.spellings, *m.artists)) if a]


def _found(alts: list[str], text: str) -> int:
    """How well a word (any of `alts`) is in `text`: WHOLE, at the START of a word, INSIDE one, or NONE."""
    best = NONE
    for a in alts:
        if a not in text:
            continue
        whole, start = _word(a)
        best = max(best, WHOLE if whole.search(text) else START if start.search(text) else INSIDE)
        if best == WHOLE:
            break
    return best


def _forgiven(m: Match, *texts: str) -> bool:
    """Whether the word isn't there as typed, only through a spelling or a nickname it was taken for."""
    t = versions.fold_text(m.term)
    return not (t and any(t in x for x in texts))


def _fit(name: str, full: str, ms: list[Match], places: list[int]) -> int:
    """How `name` (folded, its version parts aside; `full`: all of it) takes the words at
    `places`: 4 all of it, 3 the start, 2 every word whole, 1 found somewhere, 0 none."""
    if not places:
        return 0
    words = [versions.fold_text(ms[i].term) for i in places]
    phrase = " ".join(w for w in words if w)
    if phrase and name == phrase:
        return 4
    if phrase and _word(phrase)[1].match(name):
        return 3
    if all(max(_found(_alts(ms[i]), name), _found(_alts(ms[i]), full)) == WHOLE for i in places):
        return 2
    return 1


def _take(title: str, kind: str | None, asked: set[str]) -> int:
    """1 for a version the search didn't ask for (live, demo, instrumental…), else 0."""
    if kind:
        return int(kind not in asked)
    t = versions.fold_text(title)
    return int(any(x in t and not set(x.split()) <= asked for x in _OTHER_TAKES))


def track_key(ms: list[Match], row, plays: int = 0, copies: int = 1) -> tuple:
    """Sort key for a song found by the search `ms` (row: title, artist, album_title, year;
    `copies`: how many albums the song is on)."""
    title_full = versions.fold_text(row["title"])
    title = versions.base(row["title"]) or title_full
    artist = versions.fold_text(row["artist"])
    album = versions.fold_text(row["album_title"])
    asked = {versions.fold_text(m.term) for m in ms}
    in_title, album_only, by_them, forgiven = [], 0, 0, 0
    for i, m in enumerate(ms):
        alts = _alts(m)
        t = max(_found(alts, title), _found(alts, title_full))
        a = _found(alts, artist)
        small = versions.fold_text(m.term) in _SMALL
        if t > a or (t and small):  # as well in the artist's name: it's the artist ("johnny cash" isn't Johnny Reb)
            in_title.append(i)
        elif not t and not a and _found(alts, album):
            album_only += 1
        by_them += a == WHOLE and not t and not small  # names who it's by, not what it's called
        forgiven += _forgiven(m, title_full, artist, album)
    year = row["year"] or 9999
    return (forgiven, album_only, -by_them, -_fit(title, title_full, ms, in_title),
            _take(row["title"], versions.of(row), asked), -plays, -copies, year, title_full)


def album_key(ms: list[Match], row) -> tuple:
    """Sort key for an album found by the search `ms` (row: title, artist, year)."""
    name = versions.fold_text(row["title"])
    artist = versions.fold_text(row["artist"])
    in_name, forgiven = [], 0
    for i, m in enumerate(ms):
        alts = _alts(m)
        n, a = _found(alts, name), _found(alts, artist)
        if n > a or (n and versions.fold_text(m.term) in _SMALL):
            in_name.append(i)
        forgiven += _forgiven(m, name, artist)
    return (forgiven, -_fit(name, name, ms, in_name), artist, row["year"] or 9999)
