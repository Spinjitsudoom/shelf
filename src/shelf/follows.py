"""Following artists: the artists someone follows make up their Library, so it shows what they
care about instead of everything on the server.

A follow is the same thing as a star on the artist in a Subsonic app (the `stars` table, kind
'artist', keyed by the folded name so it survives rescans and spelling of case and accents).
"""

from __future__ import annotations

import re
import time

from .videos import fold, fold_latin

_SPLIT = re.compile(r"\s*(?:[,;/&]|\b(?:and|feat\.?|ft\.?|featuring|x|vs\.?|with)\b)\s*", re.I)


def followed(conn, user_id: int) -> set[str]:
    """The folded names of the artists this person follows."""
    return {r[0] for r in conn.execute("SELECT ref FROM stars WHERE user_id = ? AND kind = 'artist'", (user_id,))}


def is_following(conn, user_id: int, name: str) -> bool:
    return conn.execute("SELECT 1 FROM stars WHERE user_id = ? AND kind = 'artist' AND ref = ?",
                        (user_id, fold(name))).fetchone() is not None


def follow(conn, user_id: int, name: str, now: float | None = None) -> None:
    conn.execute("INSERT OR IGNORE INTO stars(user_id, kind, ref, at) VALUES(?, 'artist', ?, ?)",
                 (user_id, fold(name), now or time.time()))


def unfollow(conn, user_id: int, name: str) -> None:
    conn.execute("DELETE FROM stars WHERE user_id = ? AND kind = 'artist' AND ref = ?", (user_id, fold(name)))


def refold(conn) -> None:
    """Follows saved before fold() kept every script ("Røyksopp" as "r yksopp", any Japanese or
    Cyrillic name as ""): moved to today's keys. The "" one goes to every artist it stood for,
    as the Library showed it before."""
    names: set[str] = set()
    for sql in ("SELECT DISTINCT artist FROM tracks", "SELECT DISTINCT album_artist FROM tracks",
                "SELECT DISTINCT artist FROM albums"):
        for (credit,) in conn.execute(sql):
            if credit:
                names.update(p.strip() for p in _SPLIT.split(credit) if p and p.strip())
    today = {fold(n) for n in names}
    moves: dict[str, set[str]] = {}
    for n in names:
        old, new = fold_latin(n), fold(n)
        if new and old != new:
            moves.setdefault(old, set()).add(new)
    for old, new in moves.items():
        rows = conn.execute("SELECT user_id, at FROM stars WHERE kind = 'artist' AND ref = ?", (old,)).fetchall()
        conn.executemany("INSERT OR IGNORE INTO stars(user_id, kind, ref, at) VALUES(?, 'artist', ?, ?)",
                         [(uid, ref, at) for uid, at in rows for ref in new])
        if old not in today:
            conn.execute("DELETE FROM stars WHERE kind = 'artist' AND ref = ?", (old,))
