"""Versions of a song: live, demo, remix and acoustic, told from the song's and album's titles.

The person wants the album version of a song unless they chose another kind themselves, so the
recommender (app._recommend) puts a version behind every album version and suggests a song once,
in one version. All of it is read from titles, the way people write them:

- The song title's extra parts: a bracketed part ("Hurt (Live)", "One [Live at Wembley]", but
  not a leading one like "(I Can't Get No) Satisfaction") or what follows a spaced dash
  ("Hurt - Live in Paris").
- The album title: a live album ("Live at Leeds", "Pearl Jam Live", "Live in Concert"),
  "MTV Unplugged", "The Remixes", "The Demos".

Not versions: remasters, edits ("Radio Edit"), "feat." and the like, and the mixes that are the
album version ("Original Mix", "Album Mix", "2009 Stereo Mix"). Unplugged counts as acoustic.
A plain word in a song's own name isn't a version ("Live Forever", "Remix to Ignition").
"""

from __future__ import annotations

import re
from functools import lru_cache

from .videos import fold

# A title's extra parts: bracketed groups (not at the very start) and what follows a spaced dash.
_BRACKETS = re.compile(r"(?<=\S)\s*[(\[]([^()\[\]]*)[)\]]")
_DASH = re.compile(r"\s+[-–—]\s+")
# "Live" as a version: on its own, or followed by where, when or a separator
# ("Live at Wembley", "Live 1993", "Live / 2009 Remaster"); "Live Forever" isn't one. A BBC or
# Peel session is played live in the studio.
_LIVE = re.compile(r"(?:^|[\s/,;:])(?:recorded\s+)?live(?:$|[\s/,;:!.)\]-]*$|\s*[/,;:–—-]|\s*\d"
                   r"|\s+(?:at|in|from|on|version|recording|session|sessions|performance|edit|take|track)\b)"
                   r"|\b(?:bbc|peel)\s+sessions?\b")
_DEMO = re.compile(r"\bdemos?\b|\brough\s+(?:mix|version|take|cut)\b|\b(?:alternate|alternative|alt\.?)\s+"
                   r"(?:take|version|mix)\b|\bouttakes?\b|\brehearsal\b|\bearly\s+(?:take|version)\b|\btake\s+\d")
_ACOUSTIC = re.compile(r"\bacoustic\b|\bunplugged\b|\bstripped\b")
# "(Mixed)" is a DJ mix compilation's track, blended into the next.
_REMIX = re.compile(r"\bremix(?:es|ed)?\b|^mixed$|\bdub\b|\b(?:extended|club)\s+(?:version|edit|mix)\b")
_MIX = re.compile(r"\bmix\b")
# Mixes that are the album version: "(Original Mix)", "(Album Mix)", "(2009 Stereo Mix)", "(2018 Mix)".
_ALBUM_MIX = re.compile(r"^(?:\d{4}\s+)?(?:(?:original|album|stereo|mono|main|lp|radio|single|remastered|new)\s+)*"
                        r"(?:\d{4}\s+)?mix$")
# Anything that decorates a title without making it another song, for base().
_DECORATION = re.compile(r"\b(?:re-?master(?:ed)?|remaster|edit|version|mix|mixed|remix(?:es|ed)?|live|demos?|acoustic|"
                         r"unplugged|stripped|feat|ft|featuring|with|mono|stereo|explicit|clean|bonus|single|"
                         r"takes?|outtakes?|rehearsal|dub|instrumental|deluxe|edition|recorded|sessions?|from)\b")
_FEAT = re.compile(r"\s+(?:feat\.?|ft\.|featuring)\s+.*$", re.I)
# A live album: "Live …" (when followed by where or when), "Live: …", "… Live", "Live at/in …", "in Concert".
_LIVE_ALBUM = re.compile(r"^live(?:$|\s*[:,!(\[/–—-]|\s*\d|\s+(?:at|in|from|on|and|after|\d)\b)"
                         r"|\blive\s+(?:at|in|from)\b|\bin\s+concert\b")
_ENDS_LIVE = re.compile(r"(\S+)\s+live[!.]?$")
# "… Live" where live is a verb, not a recording: "Long Live", "Where We Live".
_LIVE_VERB = {"long", "we", "i", "you", "they", "to", "let", "still", "can", "will", "shall", "must", "gonna",
              "where", "how", "who", "could", "would", "should", "might", "and", "us", "me", "or"}


def _parts(title: str) -> list[str]:
    """A title's extra parts, lowercased: its bracketed groups and what follows a spaced dash."""
    t = title.lower()
    parts = [m.group(1).strip() for m in _BRACKETS.finditer(t)]
    bare = _BRACKETS.sub("", t)
    parts += [p.strip() for p in _DASH.split(bare)[1:]]
    return [p for p in parts if p]


def _part_kind(part: str) -> str | None:
    if _LIVE.search(part):
        return "live"
    if _DEMO.search(part):
        return "demo"
    if _ACOUSTIC.search(part):
        return "acoustic"
    if _REMIX.search(part):
        return "remix"
    if _MIX.search(part) and not _ALBUM_MIX.match(part):
        return "remix"
    return None


def _album_kind(album: str) -> str | None:
    a = album.lower().strip()
    for part in _parts(album):
        if k := _part_kind(part):
            return k
    if _LIVE_ALBUM.search(a):
        return "live"
    m = _ENDS_LIVE.search(a)
    if m and m.group(1) not in _LIVE_VERB:
        return "live"
    if re.search(r"\bunplugged\b|\bacoustic\b", a):
        return "acoustic"
    if re.search(r"\bdemos?\b", a):
        return "demo"
    if re.search(r"\bremix(?:es|ed)?\b", a):
        return "remix"
    return None


@lru_cache(maxsize=65536)
def kind(title: str | None, album_title: str | None) -> str | None:
    """"live", "demo", "remix" or "acoustic" when this is that version of a song, else None (the
    album version). The song's title decides first, then its album's."""
    for part in _parts(title or ""):
        if k := _part_kind(part):
            return k
    return _album_kind(album_title) if album_title else None


@lru_cache(maxsize=65536)
def base(title: str | None) -> str:
    """The song's own name, folded: the title without its version, remaster or feat. parts,
    so "Hurt (Live) [2011 Remaster]" and "Hurt" are the same song but "Song (Part 2)" isn't
    "Song (Part 1)"."""
    t = _FEAT.sub("", title or "")
    t = _BRACKETS.sub(lambda m: "" if _DECORATION.search(m.group(1).lower()) else m.group(0), t)
    pieces = _DASH.split(t)
    while len(pieces) > 1 and _DECORATION.search(pieces[-1].lower()):
        pieces.pop()
    return fold(" ".join(pieces)) or fold(title or "")


def _get(row, key: str):
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


@lru_cache(maxsize=65536)
def _main_artist(artist: str | None) -> str:
    """The first artist credited: "Johnny Cash feat. X" and "Johnny Cash" are one artist."""
    return fold(re.split(r"\s+(?:feat\.?|ft\.?|featuring|with|vs\.?|x|&|and)\s+|\s*[,;/]\s*", artist or "",
                         maxsplit=1, flags=re.I)[0])


def of(row) -> str | None:
    """kind() for a song row (database row or dict with title and album_title or album)."""
    return kind(_get(row, "title"), _get(row, "album_title") or _get(row, "album"))


def song_key(row) -> tuple[str, str]:
    """Which song this is, whatever the version: its first artist and base title."""
    return _main_artist(_get(row, "artist")), base(_get(row, "title"))
