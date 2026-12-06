"""Autoplay's rules for what may come next and in what order.

- The fence follows the feel: a measured song fits when its energy (sound.energy, 0 calmest to 1
  most intense) is within ENERGY_STEP of the songs just played, so "Hurt" can lead to a quiet
  Slipknot song but soft rock never jumps into a loud metal track. Songs not measured yet fall
  back to the genre fence: a shared genre, or genre word ("rock"), or a very close sound.
- It stays near where you started: a song must also be within reach of the songs the person
  chose (the anchor), not only of the songs just played, or small steps add up over an hour and
  country ends up as rap. Its energy within ANCHOR_REACH of theirs, and, when they have genres,
  a genre or genre word in common with them or a sound close to theirs (ANCHOR_SOUND), so a
  cross-genre surprise that really sounds alike still gets in.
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

from . import videos
from .releases import SKIP as NOT_AN_ARTIST

# How alike two songs' sound must be (sound.nearest: -1..1) to cross the genre fence.
SOUNDS_VERY_LIKE = 0.8
# How far a song's energy may be from the songs just played (the owner's choice: 20%).
ENERGY_STEP = 0.20
# How far it may be from the songs the person chose: a step and a half, room to move but not drift.
ANCHOR_REACH = 0.30
# How alike a song from other genres must sound to the songs the person chose (sound.nearest).
ANCHOR_SOUND = 0.6


# A genre (or genre word) held by more than this share of the artists with genres is common...
COMMON_SHARE = 0.2
# ...once at least this many artists have genres (fewer can't tell common from chance).
COMMON_MIN_ARTISTS = 20
# How far apart (years) the start of a song's artist and of an artist the person chose may be;
# further when they share a genre that isn't common (metal: Metallica 1983, Sabaton 2008).
ERA_GAP = 15
ERA_GAP_SHARED = 25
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
    """Whose era a song has: its album's artist, or its own artist on a various-artists album."""
    album_artist = videos.fold(_get(row, "album_artist_name") or "")
    if album_artist and album_artist not in NOT_AN_ARTIST:
        return album_artist
    return videos.fold(_get(row, "artist") or "")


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


def _shares(song_genres: frozenset[str], genres: frozenset[str], words: frozenset[str],
            words_of: Callable[[frozenset[str]], frozenset[str]], specific: Specific) -> tuple[bool, bool]:
    """(whether there's anything to compare, whether a genre or genre word is shared), common
    genres and words left out of both sides."""
    mine, theirs = specific.of(song_genres), specific.of(genres)
    if not mine or not theirs:
        return False, False
    shared = bool(mine & theirs) or bool(specific.words_of(mine, words_of) & (words - specific.common_words))
    return True, shared


def in_fence(song_genres: frozenset[str], context_genres: frozenset[str], context_words: frozenset[str],
             sounds_like: float, words_of: Callable[[frozenset[str]], frozenset[str]],
             specific: Specific | None = None) -> bool:
    """Whether a song fits the music Autoplay is following. No genres to go on (the music
    followed, or the song: most songs in a real library have no genre tag, and common genres
    like "rock" don't count): it fits."""
    known, shared = _shares(song_genres, context_genres, context_words, words_of, specific or Specific())
    return not known or shared or sounds_like >= SOUNDS_VERY_LIKE


def fits(song_genres: frozenset[str], context_genres: frozenset[str], context_words: frozenset[str],
         sounds_like: float, words_of: Callable[[frozenset[str]], frozenset[str]], *,
         energy: float | None, target: float | None, anchor: Anchor | None = None,
         sounds_like_anchor: float = 0.0, specific: Specific | None = None, era: int | None = None) -> bool:
    """Whether a song may follow: by energy when both it and the songs just played are measured,
    else by genre (in_fence); and, given the `anchor`, only when it's near where Autoplay
    started (near_anchor; `sounds_like_anchor`: sound.nearest to the chosen songs; `era`: when
    the song's artist started)."""
    if energy is not None and target is not None:
        follows = abs(energy - target) <= ENERGY_STEP + 1e-9
    else:
        follows = in_fence(song_genres, context_genres, context_words, sounds_like, words_of, specific)
    return follows and (anchor is None or near_anchor(song_genres, energy, sounds_like_anchor, words_of, anchor,
                                                      specific=specific, era=era))


def near_anchor(song_genres: frozenset[str], energy: float | None, sounds_like_anchor: float,
                words_of: Callable[[frozenset[str]], frozenset[str]], anchor: Anchor, *,
                specific: Specific | None = None, era: int | None = None) -> bool:
    """Whether a song is within reach of the songs the person chose: its energy within
    ANCHOR_REACH of theirs (when both are measured); a genre or genre word in common with them
    that isn't common in the library, or a sound close to theirs (when both have such genres);
    and its artist's era within ERA_GAP of theirs, ERA_GAP_SHARED with a genre in common (when
    both are known)."""
    if energy is not None and anchor.energy is not None and abs(energy - anchor.energy) > ANCHOR_REACH + 1e-9:
        return False
    known, shared = _shares(song_genres, anchor.genres, anchor.words, words_of, specific or Specific())
    if known and not shared and sounds_like_anchor < ANCHOR_SOUND - 1e-9:
        return False
    if era is not None and anchor.eras:
        gap = min(abs(era - e) for e in anchor.eras)
        if gap > (ERA_GAP_SHARED if shared else ERA_GAP):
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
