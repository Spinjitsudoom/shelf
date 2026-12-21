"""Browse all, and the genre and decade pages (see docs/superpowers/specs/2026-12-13-browse-genres-design.md).

- **Tiles**: the broad genres (picks.UMBRELLAS) the library has at least TILE_MIN songs of, most
  songs first, and each decade with that many songs (by year tag), oldest first. Each tile shows
  a lead album: the one of its songs you've played most, else the one with most of its songs,
  with a cover; tiles don't share one when another will do.
- **A slice**: the songs of a genre (as genre picks match them: a pick fits a genre that is it, or
  has it as whole words, so Rock takes Hard Rock), of a decade, or both.
- **A slice's mixes**: Mix (your most played of it and songs that fit them), Deep Cuts (not
  played in DEEP_DAYS or never, the artists you play first), New in (newest added), Favourites
  (hearted, newest heart first). Classic scoring only: affinity and playlist recommendations.
- **Mix keys** `g.<kind>.<decade or 0>.<genre, base64url>` go through /api/mixes/{key}, so a
  slice's mix opens, plays and saves wherever a mix does.
"""

from __future__ import annotations

import base64
import binascii
import math
import random
from collections import Counter, defaultdict
from typing import Callable

from . import picks
from .genres import norm

TILE_MIN = picks.UMBRELLA_MIN  # songs for a genre or decade tile
ROW_MIN = 5                    # songs for a by-decade / by-genre card, a narrower genre, a mix
MIX_SIZE = 50
SEEDS = 20                     # songs of yours a Mix starts from
DEEP_DAYS = 180
POOL_MAX = 5000               # songs a Mix's recommendations are picked from (a big genre: a sample)
ROW = 30                       # artists and albums on a page
TOP_SONGS = 10
NEAR_NARROWER = 6
NEAR_MAX = 12
KINDS = ("mix", "deep", "new", "faves")
DAY = 86400.0

GenresOf = Callable[[object], frozenset]


def artist_of(t) -> str:
    return t["album_artist_name"] or t["artist"]


def decade_of(year) -> int | None:
    try:
        y = int(year)
    except (TypeError, ValueError):
        return None
    return y // 10 * 10 if 1000 < y < 2100 else None


def decade_name(d: int, short: bool = False) -> str:
    return f"{d % 100:02d}s" if short and d < 2000 else f"{d}s"


def title(genre_name: str | None, decade: int | None) -> str:
    """A page's name: "Rock", "1990s", "90s Rock"."""
    if genre_name and decade:
        return f"{decade_name(decade, short=True)} {genre_name}"
    return genre_name or decade_name(decade)


def mix_key(kind: str, genre: str | None, decade: int | None) -> str:
    code = base64.urlsafe_b64encode((genre or "").encode()).decode().rstrip("=")
    return f"g.{kind}.{decade or 0}.{code}"


def parse_key(key: str) -> tuple[str, str | None, int | None] | None:
    parts = key.split(".")
    if len(parts) != 4 or parts[0] != "g" or parts[1] not in KINDS or not parts[2].isdigit():
        return None
    try:
        genre = base64.urlsafe_b64decode(parts[3] + "=" * (-len(parts[3]) % 4)).decode() if parts[3] else None
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    decade = int(parts[2]) or None
    if genre is not None and norm(genre) != genre:
        return None
    if not genre and not decade:
        return None
    return parts[1], genre, decade


# Whether a set of genres fits a genre, worked out once per set (songs share a few hundred sets).
_fits: dict[tuple, bool] = {}


def fits(genre: str, song_genres: frozenset) -> bool:
    key = (genre, song_genres)
    got = _fits.get(key)
    if got is None:
        got = any(picks.matches(genre, g) for g in song_genres)
        if len(_fits) > 200000:
            _fits.clear()
        _fits[key] = got
    return got


def in_slice(t, genres_of: GenresOf, genre: str | None, decade: int | None) -> bool:
    if decade and decade_of(t["year"]) != decade:
        return False
    return not genre or fits(genre, genres_of(t))


def slice_songs(tracks, genres_of: GenresOf, genre: str | None, decade: int | None) -> list:
    return [t for t in tracks if in_slice(t, genres_of, genre, decade)]


def _rank(groups: dict, score: dict[int, float], sizes: Counter) -> list:
    """Group keys by your plays of their songs, then how many songs they have, then name."""
    played = {k: sum(score.get(i, 0.0) for i in ids) for k, ids in groups.items()}
    return sorted(groups, key=lambda k: (-played[k], -sizes[k], str(k).casefold()))


def lead_album(songs, score: dict[int, float], taken: set[int] = frozenset()) -> int | None:
    """The album to show for some songs: played most, else most songs; one with a cover, and not
    one already shown elsewhere when another will do."""
    ids, sizes = defaultdict(list), Counter()
    for t in songs:
        if t["cover_src"]:
            ids[t["album_id"]].append(t["id"])
            sizes[t["album_id"]] += 1
    order = _rank(ids, score, sizes)
    return next((a for a in order if a not in taken), order[0] if order else None)


def genre_tiles(tracks, genres_of: GenresOf, score: dict[int, float]) -> list[dict]:
    sets = Counter(genres_of(t) for t in tracks)
    out = []
    for name in picks.UMBRELLAS:
        g = norm(name)
        n = sum(c for gs, c in sets.items() if gs and fits(g, gs))
        if n >= TILE_MIN:
            out.append({"genre": g, "name": name, "songs": n})
    out.sort(key=lambda x: -x["songs"])
    taken: set[int] = set()
    for tile in out:
        tile["albumId"] = lead_album(slice_songs(tracks, genres_of, tile["genre"], None), score, taken)
        taken.add(tile["albumId"])
    return out


def decade_tiles(tracks, score: dict[int, float]) -> list[dict]:
    by = defaultdict(list)
    for t in tracks:
        d = decade_of(t["year"])
        if d:
            by[d].append(t)
    out, taken = [], set()
    for d in sorted(by):
        if len(by[d]) >= TILE_MIN:
            a = lead_album(by[d], score, taken)
            taken.add(a)
            out.append({"decade": d, "name": decade_name(d), "songs": len(by[d]), "albumId": a})
    return out


# Shelf Radio's dial (Home): the broad genres in an order around the sound, so stations next to
# each other sound alike.
DIAL_GENRES = ["Ambient", "Classical", "Soundtrack", "Jazz", "Blues", "Soul", "Gospel", "R&B", "Funk", "Hip Hop",
               "Dance", "Electronic", "Pop", "Latin", "Reggae", "World", "Folk", "Country", "Indie", "Rock", "Punk", "Metal"]


def dial_stations(tracks, genres_of: GenresOf, score: dict[int, float]) -> dict:
    """Shelf Radio's stations: the genres and decades Browse has tiles for, genres in DIAL_GENRES's
    order and decades oldest first, each with its three artists you play most."""
    order = {norm(g): i for i, g in enumerate(DIAL_GENRES)}
    gs = sorted(genre_tiles(tracks, genres_of, score), key=lambda t: order.get(t["genre"], len(order)))
    out = {"genres": [], "decades": []}
    for t in gs:
        songs = slice_songs(tracks, genres_of, t["genre"], None)
        out["genres"].append({"key": f"genre:{t['genre']}", "name": t["name"], "genre": t["genre"],
                              "artists": top_artists(songs, score, 3)})
    for t in decade_tiles(tracks, score):
        songs = slice_songs(tracks, genres_of, None, t["decade"])
        out["decades"].append({"key": f"decade:{t['decade']}", "name": decade_name(t["decade"], short=True),
                               "decade": t["decade"], "artists": top_artists(songs, score, 3)})
    return out


def top_artists(songs, score: dict[int, float], n: int = ROW) -> list[str]:
    ids, sizes = defaultdict(list), Counter()
    for t in songs:
        a = artist_of(t)
        if a:
            ids[a].append(t["id"])
            sizes[a] += 1
    return _rank(ids, score, sizes)[:n]


def top_albums(songs, score: dict[int, float], n: int = ROW) -> list[int]:
    ids, sizes = defaultdict(list), Counter()
    for t in songs:
        ids[t["album_id"]].append(t["id"])
        sizes[t["album_id"]] += 1
    return _rank(ids, score, sizes)[:n]


def top_songs(songs, score: dict[int, float], n: int = TOP_SONGS) -> list:
    """Your most played of them, then songs of the albums with the most of them."""
    played = sorted((t for t in songs if score.get(t["id"])), key=lambda t: -score[t["id"]])[:n]
    have = {t["id"] for t in played}
    if len(played) < n:
        order = {a: i for i, a in enumerate(top_albums(songs, {}, len(songs)))}
        rest = sorted((t for t in songs if t["id"] not in have),
                      key=lambda t: (order.get(t["album_id"], 0), t["disc_no"] or 0, t["track_no"] or 0, t["id"]))
        played += rest[: n - len(played)]
    return played


def make_mix(kind: str, songs, score: dict[int, float], last_played: dict[int, float], liked_at: dict[int, float],
             now: float, rng: random.Random, recommend) -> list[int]:
    """A slice's mix, as song ids (see the module's notes)."""
    if not songs:
        return []
    if kind == "new":
        return [t["id"] for t in sorted(songs, key=lambda t: (-(t["added_at"] or 0), t["id"]))[:MIX_SIZE]]
    if kind == "faves":
        return [t["id"] for t in sorted((t for t in songs if t["id"] in liked_at), key=lambda t: -liked_at[t["id"]])]
    if kind == "deep":
        weight = defaultdict(float)
        for t in songs:
            weight[artist_of(t)] += score.get(t["id"], 0.0)
        old = [t for t in songs if last_played.get(t["id"], 0.0) < now - DEEP_DAYS * DAY]
        keyed = {t["id"]: math.log1p(weight[artist_of(t)]) + rng.random() for t in old}
        return [t["id"] for t in sorted(old, key=lambda t: -keyed[t["id"]])[:MIX_SIZE]]
    # mix: your favourites of it (topped up with a sample), then songs that fit them.
    mine = sorted((t for t in songs if score.get(t["id"])), key=lambda t: -(score[t["id"]] + rng.random() * 0.5))[:SEEDS]
    if len(mine) < SEEDS // 2:
        have = {t["id"] for t in mine}
        rest = [t for t in songs if t["id"] not in have]
        mine += rng.sample(rest, min(SEEDS // 2 - len(mine), len(rest)))
    taken = {t["id"] for t in mine}
    pool = [t for t in songs if t["id"] not in taken]
    if len(pool) > POOL_MAX:
        pool = rng.sample(pool, POOL_MAX)
    picked = recommend(mine, pool, rng.randrange(1, 10**6), MIX_SIZE - len(mine)) if pool else []
    out = [t["id"] for t in mine]
    for p in picked:
        if p["id"] not in taken:
            taken.add(p["id"])
            out.append(p["id"])
    rng.shuffle(out)
    return out[:MIX_SIZE]


def breakdown_decades(songs) -> list[dict]:
    """A genre's decades with at least ROW_MIN of its songs, oldest first."""
    n = Counter(decade_of(t["year"]) for t in songs)
    return [{"decade": d, "songs": c} for d, c in sorted((d, c) for d, c in n.items() if d and c >= ROW_MIN)]


def breakdown_genres(songs, genres_of: GenresOf) -> list[dict]:
    """A decade's broad genres with at least ROW_MIN of its songs, most first."""
    sets = Counter(genres_of(t) for t in songs)
    out = []
    for name in picks.UMBRELLAS:
        g = norm(name)
        c = sum(k for gs, k in sets.items() if gs and fits(g, gs))
        if c >= ROW_MIN:
            out.append({"genre": g, "name": name, "songs": c})
    return sorted(out, key=lambda x: (-x["songs"], x["genre"]))


def near(genre: str, tracks, genres_of: GenresOf, names: dict[str, str], n: int = NEAR_MAX) -> list[dict]:
    """Genres near one: the broad genres it's a kind of, its narrower genres (most songs first),
    then broad genres sharing the most artists with it."""
    per, usongs = Counter(), Counter()
    artists = defaultdict(set)
    umbrellas = [(norm(name), name) for name in picks.UMBRELLAS]
    for gs, group in _by_genres(tracks, genres_of).items():
        for g in gs:
            per[g] += len(group)
        hits = [u for u, _ in umbrellas if fits(u, gs)]
        mine = fits(genre, gs)
        for u in hits:
            usongs[u] += len(group)
        for t in group:
            a = artist_of(t)
            if a:
                for u in hits:
                    artists[u].add(a)
                if mine:
                    artists[genre].add(a)
    broader = [(u, name) for u, name in umbrellas if u != genre and picks.matches(u, genre) and usongs[u] >= TILE_MIN]
    narrower = sorted(((g, c) for g, c in per.items() if g != genre and picks.matches(genre, g) and c >= ROW_MIN),
                      key=lambda x: (-x[1], x[0]))[:NEAR_NARROWER]
    out = [{"genre": u, "name": name, "songs": usongs[u]} for u, name in broader]
    out += [{"genre": g, "name": names.get(g) or g.title(), "songs": c} for g, c in narrower]
    shown = {genre, *(x["genre"] for x in out)}
    mine = artists.get(genre, set())
    related = []
    for u, name in umbrellas:
        if u in shown or picks.matches(genre, u) or usongs[u] < TILE_MIN:
            continue
        shared = len(mine & artists[u])
        if shared:
            related.append((shared / len(mine | artists[u]), u, name))
    related.sort(key=lambda x: (-x[0], x[1]))
    out += [{"genre": u, "name": name, "songs": usongs[u]} for _, u, name in related]
    return out[:n]


def _by_genres(tracks, genres_of: GenresOf) -> dict[frozenset, list]:
    out = defaultdict(list)
    for t in tracks:
        out[genres_of(t)].append(t)
    return out
