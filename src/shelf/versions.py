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
A plain word in a song's own name isn't a version ("Live Forever", "Remix to Ignition"), and
"live" counts only as a performance ("Live at Leeds", "(Live 1993)"), not as a verb ("Where We
Live", "Live On"). A reissue's new mix is the album version now ("2017 Remix", "Stereo Remix").

"The same song" is the first credited artist and the title without those parts, compared in any
script (Japanese, Cyrillic, Greek ...). Titles that say nothing about the song ("Intro",
"Interlude", "Untitled", or nothing but punctuation) are never the same song as another.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import NamedTuple

# Which song a key names (info().key): bump this whenever base() or _main_artist() change what
# they give, so crowd files (crowd.py) made with the old keys are set aside, not misread.
KEY_VERSION = 1

# A title's extra parts: bracketed groups (not at the very start) and what follows a spaced dash.
_BRACKETS = re.compile(r"(?<=\S)\s*[(\[]([^()\[\]]*)[)\]]")
_DASH = re.compile(r"\s+[-–—]\s+")
# Words after "live in/at/from" that make it a verb, not a place: "Live in My Head", "We Live in Hope".
_NOT_A_PLACE = r"(?!(?:my|your|his|her|our|their|me|you|us|them|it|love|vain|hope|fear|peace|sin|harmony)\b)"
# "Live" as a performance: at the start of the part (or after a separator, or "recorded"), on its
# own or followed by where, when or what kind ("Live at Wembley", "Live 1993", "Live Version",
# "Live / 2009 Remaster"). "Live Forever", "(Where We Live)" and "(Live On)" aren't. A BBC or
# Peel session is played live in the studio.
_LIVE = re.compile(r"(?:^|[/,;:]\s*|\brecorded\s+)live(?:$|[\s!.)\]-]*$|\s*[/,;:–—-]|\s*'?\d"
                   r"|\s+(?:at|in|from)\s+" + _NOT_A_PLACE + r"\S|\s+on\s+\S"
                   r"|\s+(?:version|recording|session|sessions|performance|edit|take|track)\b)"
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
# A reissue's new mix, the album version as it's sold now: "2017 Remix", "Steven Wilson Stereo
# Remix", "Dolby Atmos Mix", "Remixed 2009". A plain "Remix" or a DJ's is still a remix.
_REISSUE = re.compile(r"^(?=.*(?:\d{4}|stereo|mono|atmos|5\.1|surround|steven wilson|giles martin))"
                      r"(?:(?:\d{4}|steven wilson|giles martin|dolby|stereo|mono|atmos|5\.1|surround|new)\s+)*"
                      r"(?:re)?mix(?:ed)?(?:\s+\d{4})?$")
# Anything that decorates a title without making it another song, for base().
_DECORATION = re.compile(r"\b(?:re-?master(?:ed)?|remaster|edit|version|mix|mixed|remix(?:es|ed)?|live|demos?|acoustic|"
                         r"unplugged|stripped|feat|ft|featuring|with|mono|stereo|explicit|clean|bonus|single|"
                         r"takes?|outtakes?|rehearsal|dub|instrumental|deluxe|edition|recorded|sessions?|from)\b")
_FEAT = re.compile(r"\s+(?:feat\.?|ft\.|featuring)\s+.*$", re.I)
# A live album: "Live", "Live!", "Live: …", "Live 1993", "Live at/in/from/on/after …", a few
# "Live and …" ("Live and Dangerous", not "Live and Let Die"), "… Live at …", "… in Concert".
_LIVE_ALBUM = re.compile(r"^live(?:$|[!.]|\s*[:(\[/–—-]|\s*,\s*'?\d|\s*'?\d"
                         r"|\s+(?:at|in|from)\s+" + _NOT_A_PLACE + r"\S|\s+(?:on|after)\s+\S"
                         r"|\s+and\s+(?:dangerous|loud|direct|rare|uncut|electric|acoustic|unplugged|more|alive)\b)"
                         r"|\blive\s+(?:at|in|from)\s+" + _NOT_A_PLACE + r"\S|\bin\s+concert\b")
_ENDS_LIVE = re.compile(r"(\S+)\s+live[!.]?$")
# "… Live" where live is a verb, not a recording: "Long Live", "Where We Live".
_LIVE_VERB = {"long", "we", "i", "you", "they", "to", "let", "still", "can", "will", "shall", "must", "gonna",
              "where", "how", "who", "could", "would", "should", "might", "and", "us", "me", "or"}
# An acoustic album: "Acoustic", "… Acoustic", "Acoustic Sessions"; not "Acoustic Soul".
_ACOUSTIC_ALBUM = re.compile(r"\bacoustic$|^acoustic\s+(?:sessions?|versions?|live|hits|collection|songs|recordings?"
                             r"|tracks|edition|ep|covers)\b|\bacoustic\s+(?:sessions?|versions?)\b|\bunplugged\b")
# Titles that say nothing about which song it is.
_GENERIC = re.compile(r"^(?:intro|outro|interlude|skit|untitled|hidden track|bonus track)(?:\s+(?:\d+|[ivx]+))?$")


@lru_cache(maxsize=1 << 17)  # titles, artists and albums are folded again on every search
def _fold(s: str) -> str:
    """Lowercase words in any script, punctuation gone: Latin accents dropped ("Beyoncé" is
    "beyonce"), every other script's marks kept (Japanese が isn't か, Hindi की isn't क)."""
    out, prev = [], ""
    for c in unicodedata.normalize("NFKD", s or ""):
        if unicodedata.combining(c) and prev and prev < "ɐ":
            continue
        out.append(c)
        prev = c
    # letters, digits and marks stay (Hindi's vowel signs, Thai's tone marks: "की" isn't "क");
    # everything else is a space
    t = unicodedata.normalize("NFC", "".join(out)).casefold()
    return " ".join("".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in t).split())


def _parts(title: str) -> list[str]:
    """A title's extra parts, lowercased: its bracketed groups and what follows a spaced dash.
    Full-width brackets and dashes count as ordinary ones."""
    t = unicodedata.normalize("NFKC", title).lower()
    parts = [m.group(1).strip() for m in _BRACKETS.finditer(t)]
    bare = _BRACKETS.sub("", t)
    parts += [p.strip() for p in _DASH.split(bare)[1:]]
    return [p for p in parts if p]


def _part_kind(part: str) -> str | None:
    if _REISSUE.match(part):
        return None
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
    for part in _parts(album):
        if k := _part_kind(part):
            return k
    # the album's own name, without its extra parts ("Animals (2018 Remix)" is "animals")
    t = unicodedata.normalize("NFKC", album).lower()
    a = _DASH.split(_BRACKETS.sub("", t))[0].strip()
    if _LIVE_ALBUM.search(a):
        return "live"
    m = _ENDS_LIVE.search(a)
    if m and m.group(1) not in _LIVE_VERB:
        return "live"
    if _ACOUSTIC_ALBUM.search(a):
        return "acoustic"
    if re.search(r"\bdemos?\b", a):
        return "demo"
    if re.search(r"\bremix(?:es|ed)?\b", a):
        return "remix"
    return None


def kind(title: str | None, album_title: str | None) -> str | None:
    """"live", "demo", "remix" or "acoustic" when this is that version of a song, else None (the
    album version). The song's title decides first, then its album's."""
    for part in _parts(title or ""):
        if k := _part_kind(part):
            return k
    return _album_kind(album_title) if album_title else None


def fold_text(s: str | None) -> str:
    """Any text folded the way base() folds titles: lowercase words in any script, punctuation gone."""
    return _fold(s or "")


def base(title: str | None) -> str:
    """The song's own name, folded: the title without its version, remaster or feat. parts,
    so "Hurt (Live) [2011 Remaster]" and "Hurt" are the same song but "Song (Part 2)" isn't
    "Song (Part 1)". Empty when the title has no letters or digits."""
    t = _FEAT.sub("", unicodedata.normalize("NFKC", title or ""))
    t = _BRACKETS.sub(lambda m: "" if _DECORATION.search(m.group(1).lower()) else m.group(0), t)
    pieces = _DASH.split(t)
    while len(pieces) > 1 and _DECORATION.search(pieces[-1].lower()):
        pieces.pop()
    return _fold(" ".join(pieces)) or _fold(title or "")


def _get(row, key: str):
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


def _main_artist(artist: str | None) -> str:
    """The first artist credited: "Johnny Cash feat. X" and "Johnny Cash" are one artist, and
    "Florence + the Machine" is "Florence and the Machine"."""
    a = re.sub(r"\s*[&+]\s*", " and ", artist or "")
    return _fold(re.split(r"\s+(?:feat\.?|ft\.?|featuring|with|vs\.?|x|and)\s+|\s*[,;/]\s*", a, maxsplit=1, flags=re.I)[0])


class Version(NamedTuple):
    kind: str | None  # kind()
    key: tuple  # which song it is, whatever the version


# Each song's Version, worked out once (by track id, while its title, album and artist stay the
# same); one entry per song in the library.
_known: dict[int, tuple[tuple, Version]] = {}


def info(row) -> Version:
    """A song row's version and which song it is (a database row, or a dict with title, artist
    and album_title or album)."""
    title, artist = _get(row, "title"), _get(row, "artist")
    album = _get(row, "album_title") or _get(row, "album")
    rid = _get(row, "id")
    src = (title, album, artist)
    if rid is not None and (hit := _known.get(rid)) and hit[0] == src:
        return hit[1]
    b = base(title)
    if not b or _GENERIC.match(b):  # nothing to tell it by: never the same song as another
        key: tuple = ("#", rid if rid is not None else id(row))
    else:
        key = (_main_artist(artist), b)
    v = Version(kind(title, album), key)
    if rid is not None:
        _known[rid] = (src, v)
    return v


def of(row) -> str | None:
    """kind() for a song row."""
    return info(row).kind


def song_key(row) -> tuple:
    """Which song this is, whatever the version: its first artist and base title."""
    return info(row).key


def common_kinds(rows) -> set:
    """The kinds of version that are fair game when these songs are all there is to go on (a
    playlist, an artist's songs): a kind more than half of them are (a playlist of live songs),
    and the album version. One live album among an artist's ten doesn't open the door."""
    rows = list(rows)
    counts: dict = {}
    for r in rows:
        k = of(r)
        counts[k] = counts.get(k, 0) + 1
    return {k for k, n in counts.items() if k and n * 2 > len(rows)} | {None}
