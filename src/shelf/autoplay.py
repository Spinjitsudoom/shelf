"""Autoplay's rules for what may come next and in what order.

- The fence follows the feel: a measured song fits when its energy (sound.energy, 0 calmest to 1
  most intense) is within ENERGY_STEP of the songs just played, whatever its genre, so "Hurt" can
  lead to a quiet Slipknot song but soft rock never jumps into a loud metal track. Songs not
  measured yet fall back to the genre fence: a shared genre, or genre word ("rock"), or a very
  close sound.
- Spacing: the same artist never twice within a few songs (the songs just played count), and
  at most a couple of songs per artist in one batch.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from . import videos

# How alike two songs' sound must be (sound.nearest: -1..1) to cross the genre fence.
SOUNDS_VERY_LIKE = 0.8
# How far a song's energy may be from the songs just played (the owner's choice: 20%).
ENERGY_STEP = 0.20


def in_fence(song_genres: frozenset[str], context_genres: frozenset[str], context_words: frozenset[str],
             sounds_like: float, words_of: Callable[[frozenset[str]], frozenset[str]]) -> bool:
    """Whether a song fits the music Autoplay is following. No genres to go on (the music
    followed, or the song: most songs in a real library have no genre tag): it fits."""
    if not context_genres or not song_genres:
        return True
    if song_genres & context_genres:
        return True
    if words_of(song_genres) & context_words:
        return True
    return sounds_like >= SOUNDS_VERY_LIKE


def fits(song_genres: frozenset[str], context_genres: frozenset[str], context_words: frozenset[str],
         sounds_like: float, words_of: Callable[[frozenset[str]], frozenset[str]], *,
         energy: float | None, target: float | None) -> bool:
    """Whether a song may follow: by energy when both it and the songs just played are measured,
    else by genre (in_fence)."""
    if energy is not None and target is not None:
        return abs(energy - target) <= ENERGY_STEP + 1e-9
    return in_fence(song_genres, context_genres, context_words, sounds_like, words_of)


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
