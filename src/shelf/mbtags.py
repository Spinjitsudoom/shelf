"""Song details from MusicBrainz: an album's release, its songs paired with the release's
tracks, and the details that gives (album, album artist, year, genre, each song's title, artist,
number and disc).

Used by the tag editor's MusicBrainz buttons (any release the admin picks) and by the pass after
scans (mbfill.py), which only takes a release it's sure of: the same title and artist, the same
number of tracks as the album has songs, and every song within 3 seconds of its track.

Every request goes through releases.mb_fetch (one a second, a busy MusicBrainz waited out).
"""

from __future__ import annotations

import json
import urllib.parse
from typing import Callable

from . import credits, genres as genre_names
from .releases import AGENT, MB, base_title, mb_fetch
from .videos import fold

CLOSE = 3.0  # seconds a song may differ from its track
TRY = 3  # candidates fetched in full when looking for a sure one
_UNNAMED = {"", "unknown artist", "various artists", "various"}


def _get(url: str, timeout: float = 20) -> bytes:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(25_000_000)


def _ask(path: str, get: Callable | None) -> dict:
    get = get or _get
    return json.loads(mb_fetch(f"{MB}/{path}", lambda u: get(u, timeout=20), retries=3))


def _credit(credits: list | None) -> str:
    return "".join(c.get("name", "") + c.get("joinphrase", "") for c in credits or []).strip()


def _year(date: str | None) -> int | None:
    return int(date[:4]) if date and date[:4].isdigit() else None


def search(title: str, artist: str | None, get: Callable | None = None) -> list[dict]:
    """Releases that could be this album, best first."""
    q = f'release:"{base_title(title) or title}"'
    if fold(artist or "") not in _UNNAMED:
        q += f' AND artist:"{artist}"'
    data = _ask(f"release/?query={urllib.parse.quote(q)}&fmt=json&limit=10", get)
    out = []
    for r in data.get("releases", []):
        media = r.get("media") or []
        formats = sorted({m.get("format") for m in media if m.get("format")})
        out.append({"id": r["id"], "title": r.get("title", ""), "artist": _credit(r.get("artist-credit")),
                    "year": _year(r.get("date")), "country": r.get("country"), "format": " + ".join(formats) or None,
                    "tracks": r.get("track-count") or sum(m.get("track-count", 0) for m in media),
                    "score": r.get("score", 0)})
    out.sort(key=lambda c: -c["score"])
    return out


def fetch(release_id: str, get: Callable | None = None) -> dict:
    """A release with its tracks; `year` is the first release of its group (the original year)."""
    r = _ask(f"release/{release_id}?inc=recordings+artist-credits+release-groups&fmt=json", get)
    group = r.get("release-group") or {}
    media = r.get("media") or []
    tracks = []
    for m in media:
        for t in m.get("tracks") or []:
            n = t.get("position")
            if n is None and str(t.get("number", "")).isdigit():
                n = int(t["number"])
            length = t.get("length") or (t.get("recording") or {}).get("length")
            tracks.append({"disc": m.get("position") or 1, "no": n, "title": t.get("title", ""),
                           "artist": _credit(t.get("artist-credit")) or _credit(r.get("artist-credit")),
                           "length": length / 1000 if length else None})
    return {"id": r["id"], "title": r.get("title", ""), "artist": _credit(r.get("artist-credit")),
            "groupId": group.get("id"), "year": _year(group.get("first-release-date")) or _year(r.get("date")),
            "discs": max(len(media), 1), "tracks": tracks}


def group_genres(group_id: str, get: Callable | None = None) -> list[str]:
    g = _ask(f"release-group/{group_id}?inc=genres&fmt=json", get)
    return [x["name"] for x in sorted(g.get("genres") or [], key=lambda x: -x.get("count", 0)) if x.get("name")]


def pair(songs: list[dict], release: dict) -> dict[int, dict]:
    """Each song's track: by disc and number when every song has a number, else by title. A
    song that finds none, or a track two songs want, is left out."""
    by_number = all(s.get("track_no") for s in songs)
    if by_number:
        index = {(t["disc"], t["no"]): t for t in release["tracks"]}
        want = {s["id"]: index.get((s.get("disc_no") or 1, s["track_no"])) for s in songs}
    else:
        index: dict[str, list] = {}
        for t in release["tracks"]:
            index.setdefault(fold(t["title"]), []).append(t)
        want = {}
        for s in songs:
            hits = index.get(fold(s["title"])) or []
            want[s["id"]] = hits[0] if len(hits) == 1 else None  # two tracks of that name: can't tell
    taken: dict[int, int] = {}
    for t in want.values():
        if t is not None:
            taken[id(t)] = taken.get(id(t), 0) + 1
    return {sid: t for sid, t in want.items() if t is not None and taken[id(t)] == 1}


def _same_artist(artist: str, other: str) -> bool:
    """The same artist, or one of the other's credited artists ("Band" in "Band & Friend")."""
    a, b = fold(artist), fold(other)
    if not a:
        return False
    return a == b or a in {fold(n) for n in credits.names(other)} or b in {fold(n) for n in credits.names(artist)}


def is_sure(title: str, artist: str, cand: dict, songs: list[dict], release: dict) -> bool:
    if cand.get("score", 0) < 90 or base_title(cand["title"]) != base_title(title):
        return False
    if not _same_artist(artist, cand["artist"]):
        return False
    if len(release["tracks"]) != len(songs):
        return False
    pairs = pair(songs, release)
    if len(pairs) != len(songs):
        return False
    return all(t["length"] is not None and abs(t["length"] - (s.get("duration") or 0)) <= CLOSE
               for s in songs for t in [pairs[s["id"]]])


def find_sure(title: str, artist: str, songs: list[dict], get: Callable | None = None) -> dict | None:
    """The release this album surely is, or None."""
    if fold(artist or "") in _UNNAMED:
        return None
    cands = [c for c in search(title, artist, get=get)
             if c["score"] >= 90 and c["tracks"] == len(songs) and base_title(c["title"]) == base_title(title)
             and _same_artist(artist, c["artist"])]
    for c in cands[:TRY]:
        r = fetch(c["id"], get=get)
        if is_sure(title, artist, c, songs, r):
            return r
    return None


def spell_genre(name: str, known: list[str]) -> str:
    n = genre_names.norm(name)
    for k in known:
        if genre_names.norm(k) == n:
            return k
    return " ".join(w[:1].upper() + w[1:] for w in name.split())


def album_values(release: dict, genres: list[str], known: list[str]) -> dict:
    return {"album": release["title"], "album_artist": release["artist"], "year": release["year"],
            "genre": spell_genre(genres[0], known) if genres else None}


def song_values(release: dict, pairs: dict[int, dict], genre: str | None) -> dict[int, dict]:
    out = {}
    for sid, t in pairs.items():
        v = {"title": t["title"], "artist": t["artist"], "track_no": t["no"], "genre": genre}
        if release["discs"] > 1:
            v["disc_no"] = t["disc"]
        out[sid] = v
    return out
