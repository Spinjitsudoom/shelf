"""Autoplay's rules for what may come next and in what order.

- The fence follows the feel and the family: a song fits when its energy (sound.energy, 0
  calmest to 1 most intense) is within ENERGY_STEP of the songs just played (when measured), so
  soft rock never jumps into a loud metal track, and it shares a genre, or most of its genre
  words, with the music followed (backed: the session's main genres, not one band's side).
- It stays near where you started: a song must also be within reach of the songs the person
  chose (the anchor), not only of the songs just played, or small steps add up over an hour and
  country ends up as rap. Its energy within ANCHOR_REACH of theirs, and, when they have genres,
  a genre or genre word in common with them.
- Until 2026-12-06 energy alone decided for measured songs, and a song from another genre that
  sounded very alike (sound.nearest) could cross either fence. The owner found the music drifted
  too far (Elvis to Three Days Grace), and on their library sound.nearest put Iron Maiden
  nearer Hound Dog than Elvis's own songs, so sound now only ranks songs, it doesn't let them in.
- Common genres say little: in a library where most artists are "rock" (MusicBrainz gives many
  artists plain "rock", Bob Seger nothing else), sharing it doesn't make two songs alike. A genre
  held by more than COMMON_SHARE of the artists is left out of the fence and counts for little.
- Eras: each artist's era is the earliest album year of theirs in the library (song years are
  often a compilation's or remaster's), and a song's artist must have started within ERA_GAP
  years of an artist the person chose, or ERA_GAP_SHARED when they share a genre that isn't
  common, so Bob Seger leads to Creedence and Smokie, Metallica to Linkin Park and Sabaton, and
  Elvis never to My Chemical Romance.
- Spacing: the same artist never twice within a few songs (the songs just played count), and
  at most a couple of songs per artist in one batch.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from typing import NamedTuple

from . import credits, videos
from .releases import SKIP as NOT_AN_ARTIST

# How far a song's energy may be from the songs just played (the owner's choice: 20%).
ENERGY_STEP = 0.20
# How far it may be from the songs the person chose: a step and a half, room to move but not drift.
ANCHOR_REACH = 0.30


# The music followed backs a genre when at least two of its artists, and this share of them,
# have it (autoplay.backed): the session's main genres, not one band's side of it.
BACKED_SHARE = 0.2
# A genre (or genre word) held by more than this share of the artists with genres is common...
COMMON_SHARE = 0.15
# ...once at least this many artists have genres (fewer can't tell common from chance).
COMMON_MIN_ARTISTS = 20
# How far apart (years) the start of a song's artist and of an artist the person chose may be;
# further when they share a genre that isn't common (metal: Metallica 1983, Sabaton 2008).
ERA_GAP = 15
ERA_GAP_SHARED = 25
# ...and nearer when nothing is known about the chosen artists' genres (Bob Seger is only "rock"
# on MusicBrainz): with nothing else to go on, time keeps the family (Creedence, Smokie, Johnny
# Cash, not Iron Maiden and Ozzy from 1980).
ERA_GAP_UNKNOWN = 10
# Album years outside these aren't believed (a stray 1900 tag, a typo'd 2999).
FIRST_YEAR = 1920


class Specific(NamedTuple):
    """The library's common genres and genre words (see COMMON_SHARE)."""
    common: frozenset[str] = frozenset()
    common_words: frozenset[str] = frozenset()

    def of(self, genres: frozenset[str]) -> frozenset[str]:
        """`genres` without the common ones."""
        return genres - self.common if self.common else genres

    def words_of(self, genres: frozenset[str], words_fn: Callable[[frozenset[str]], frozenset[str]]) -> frozenset[str]:
        """The words of `genres` without the common ones."""
        w = words_fn(genres)
        return w - self.common_words if self.common_words else w


def specificity(artist_genres: Iterable[frozenset[str]],
                words_fn: Callable[[frozenset[str]], frozenset[str]]) -> Specific:
    """Which genres and genre words are common, from each artist's genres (artists without any
    don't count)."""
    held: dict[str, int] = {}
    worded: dict[str, int] = {}
    n = 0
    for gs in artist_genres:
        if not gs:
            continue
        n += 1
        for g in gs:
            held[g] = held.get(g, 0) + 1
        for w in words_fn(frozenset(gs)):
            worded[w] = worded.get(w, 0) + 1
    if n < COMMON_MIN_ARTISTS:
        return Specific()
    return Specific(frozenset(g for g, k in held.items() if k > COMMON_SHARE * n),
                    frozenset(w for w, k in worded.items() if k > COMMON_SHARE * n))


def era_key(row) -> str:
    """Whose era a song has: its album's (first) artist, or its own on a various-artists album
    ("Snoop Dogg, Dr. Dre" is Snoop Dogg's, see credits.py)."""
    name = _get(row, "album_artist_name") or ""
    if not name or videos.fold(name) in NOT_AN_ARTIST:
        name = _get(row, "artist") or ""
    return videos.fold((credits.names(name) or [name])[0])


def artist_genre_sets(rows, artist_genres: dict[str, list[str]], norm: Callable[[str], str],
                      split_tag: Callable[[str | None], set[str]]) -> list[frozenset[str]]:
    """Each artist's genres, once per artist however many credits they're in: MusicBrainz's,
    else their songs' genre tags (for specificity)."""
    per: dict[str, set[str]] = {}
    for r in rows:
        tags = split_tag(_get(r, "genre"))
        for credit in {_get(r, "artist"), _get(r, "album_artist_name")} - {None, ""}:
            for name in credits.names(credit):
                k = videos.fold(name)
                if not k or k in NOT_AN_ARTIST:
                    continue
                if k not in per:
                    per[k] = {norm(g) for g in artist_genres.get(k, [])}
                if tags and not artist_genres.get(k):
                    per[k] |= tags
    return [frozenset(g) for g in per.values()]


def artist_eras(rows, this_year: int | None = None) -> dict[str, int]:
    """{era_key: the earliest believable album year of that artist's songs}."""
    this_year = this_year or time.localtime().tm_year
    eras: dict[str, int] = {}
    for r in rows:
        y = _get(r, "year")
        if not y or not FIRST_YEAR <= y <= this_year:
            continue
        k = era_key(r)
        if k and (k not in eras or y < eras[k]):
            eras[k] = y
    return eras


def _get(row, key: str):
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


class Anchor(NamedTuple):
    """The songs the person chose, where Autoplay started: their mean energy (None when none is
    measured), their genres and those genres' words, and their artists' eras."""
    energy: float | None
    genres: frozenset[str]
    words: frozenset[str]
    eras: frozenset[int] = frozenset()


def backed(played: Iterable[tuple[str, frozenset[str]]], chosen: frozenset[str],
           words_fn: Callable[[frozenset[str]], frozenset[str]],
           specific: Specific = Specific()) -> tuple[frozenset[str], frozenset[str]]:
    """The genres (and genre words) Autoplay follows: the ones of the songs the person chose
    (`chosen`), and the ones the music followed (`played`: (artist, genres) per song) is mostly
    about: at least two of its artists, and BACKED_SHARE of them, have it. So one band's side of
    it ("heavy metal" from a Led Zeppelin song) doesn't open the door to a whole other family of
    music. When nothing (but common genres) is that well backed, its best-backed ones instead,
    so a mixed start still has something to follow rather than letting everything in."""
    by_genre: dict[str, set[str]] = {}
    by_word: dict[str, set[str]] = {}
    for artist, gs in played:
        for g in specific.of(gs):
            by_genre.setdefault(g, set()).add(artist)
        for w in specific.words_of(gs, words_fn):
            by_word.setdefault(w, set()).add(artist)
    artists = {a for a, _ in played}
    need = max(2, BACKED_SHARE * len(artists))

    def best(by: dict[str, set[str]]) -> frozenset[str]:
        well = frozenset(k for k, a in by.items() if len(a) >= need)
        if well or not by:
            return well
        most = max(len(a) for a in by.values())
        return frozenset(k for k, a in by.items() if len(a) == most)

    return best(by_genre) | chosen, best(by_word) | words_fn(chosen)


def _shares(song_genres: frozenset[str], genres: frozenset[str], words: frozenset[str],
            words_of: Callable[[frozenset[str]], frozenset[str]], specific: Specific,
            most: bool = False) -> tuple[bool, bool]:
    """(whether there's anything to compare, whether the song shares a genre with `genres`, or a
    genre word with `words`: any of its words, or with `most`, at least half of them), common
    genres and words left out of both sides."""
    mine, theirs = specific.of(song_genres), specific.of(genres)
    if not mine or not theirs:
        return False, False
    if mine & theirs:
        return True, True
    own = specific.words_of(mine, words_of)
    hits = len(own & (words - specific.common_words))
    return True, (2 * hits >= len(own) > 0) if most else hits > 0


def in_fence(song_genres: frozenset[str], context_genres: frozenset[str], context_words: frozenset[str],
             words_of: Callable[[frozenset[str]], frozenset[str]], specific: Specific | None = None) -> bool:
    """Whether a song fits the music Autoplay is following: a genre in common, or at least half of
    its genre words (Queen's "glam" and "art" after Bowie and Smokie, not Black Sabbath's "heavy"
    and "doom" after Fleetwood Mac). No genres to go on (the music followed, or the song: most
    songs in a real library have no genre tag, and common genres like "rock" don't count): it fits."""
    known, shared = _shares(song_genres, context_genres, context_words, words_of, specific or Specific(), most=True)
    return not known or shared


def fits(song_genres: frozenset[str], context_genres: frozenset[str], context_words: frozenset[str],
         words_of: Callable[[frozenset[str]], frozenset[str]], *,
         energy: float | None, target: float | None, anchor: Anchor | None = None,
         specific: Specific | None = None, era: int | None = None) -> bool:
    """Whether a song may follow: its energy near the songs just played (when both are measured)
    and its genres fitting the music followed (in_fence); and, given the `anchor`, only when it's
    near where Autoplay started (near_anchor; `era`: when the song's artist started)."""
    if energy is not None and target is not None and abs(energy - target) > ENERGY_STEP + 1e-9:
        return False
    return in_fence(song_genres, context_genres, context_words, words_of, specific) \
        and (anchor is None or near_anchor(song_genres, energy, words_of, anchor, specific=specific, era=era))


def near_anchor(song_genres: frozenset[str], energy: float | None,
                words_of: Callable[[frozenset[str]], frozenset[str]], anchor: Anchor, *,
                specific: Specific | None = None, era: int | None = None) -> bool:
    """Whether a song is within reach of the songs the person chose: its energy within
    ANCHOR_REACH of theirs (when both are measured); a genre or genre word in common with them
    that isn't common in the library (when both have such genres); and its artist's era within
    ERA_GAP of theirs, ERA_GAP_SHARED with a genre in common, ERA_GAP_UNKNOWN when theirs say
    nothing (when both eras are known)."""
    if energy is not None and anchor.energy is not None and abs(energy - anchor.energy) > ANCHOR_REACH + 1e-9:
        return False
    known, shared = _shares(song_genres, anchor.genres, anchor.words, words_of, specific or Specific())
    if known and not shared:
        return False
    if era is not None and anchor.eras:
        gap = min(abs(era - e) for e in anchor.eras)
        reach = ERA_GAP_SHARED if shared else ERA_GAP if (specific or Specific()).of(anchor.genres) else ERA_GAP_UNKNOWN
        if gap > reach:
            return False
    return True


def artist_key(t: dict) -> str:
    return videos.fold(t.get("albumArtist") or t.get("artist") or "")


def space_out(tracks: list[dict], recent_artists: Iterable[str], gap: int = 4, per_artist: int = 2) -> list[dict]:
    """`tracks` (best first) reordered so no artist comes back within `gap` songs, counting
    `recent_artists` (oldest first) as the songs just before. An artist's songs past
    `per_artist` go to the end. When nothing fits the gap, the best song left goes anyway."""
    placed = [videos.fold(a) for a in recent_artists]
    count: dict[str, int] = {}
    left = list(tracks)
    out: list[dict] = []
    over: list[dict] = []
    while left:
        near = set(placed[-(gap - 1):]) if gap > 1 else set()
        usable = [t for t in left if artist_key(t) not in near and count.get(artist_key(t), 0) < per_artist]
        # the best song that still leaves room to space out the rest, else the best that fits
        pick = next((t for t in usable if _room_after(left, t, count, gap, per_artist)), usable[0] if usable else None)
        if pick is None:  # no song keeps the gap: the artist heard longest ago, then the best fit
            under = [t for t in left if count.get(artist_key(t), 0) < per_artist]
            last_at = lambda t: max((i for i, a in enumerate(placed) if a == artist_key(t)), default=-1)
            pick = min(under, key=lambda t: (last_at(t), under.index(t))) if under else None
        if pick is None:  # every artist left is at their limit
            over.extend(left)
            break
        left.remove(pick)
        key = artist_key(pick)
        count[key] = count.get(key, 0) + 1
        placed.append(key)
        out.append(pick)
    return out + over


def _room_after(left: list[dict], pick: dict, count: dict[str, int], gap: int, per_artist: int) -> bool:
    """Whether, with `pick` placed, the songs left could still be spaced `gap` apart: the
    artist with the most songs left needs (most - 1) * gap + ties places."""
    rest: dict[str, int] = {}
    for t in left:
        if t is pick:
            continue
        k = artist_key(t)
        if count.get(k, 0) + (k == artist_key(pick)) + rest.get(k, 0) < per_artist:
            rest[k] = rest.get(k, 0) + 1
    if not rest:
        return True
    most = max(rest.values())
    ties = sum(1 for v in rest.values() if v == most)
    return (most - 1) * gap + ties <= sum(rest.values())
