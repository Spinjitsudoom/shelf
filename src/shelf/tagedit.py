"""The tag editor in Admin: an album's save or an artist's rename becomes edits to files, run as
one job in the background.

The job holds the scanner's lock (no scan runs meanwhile), writes each file (tagwrite.py: a
file that can't be written is left as it was and reported), reads the written ones back into
the library at once, and carries history over. Songs keep their ids (same files), so likes,
playlists, resume points and measurements stay. An album renamed gets a new key (its folder
plus its title), so the album row takes the new key keeping its id (share links, its added
date), and its plays, stars and found cover follow, when every song of it moved together. A
renamed artist takes their follows along. Every change is kept in `tag_edits`, with what it was.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import albumcover, coverfix, covers, credits, scanner
from .db import session
from .tagwrite import FIELDS, TagWriteError, _reason, embed_cover, write_tags
from .videos import fold

log = logging.getLogger("shelf.tagedit")

ALBUM_FIELDS = ("album", "album_artist", "year", "genre")
SONG_FIELDS = ("title", "artist", "track_no", "disc_no", "genre")
BUSY = "A library scan is still running: try again in a minute"


@dataclass
class CoverEdit:
    """An album's new cover (a JPEG from albumcover.prepare): cover.jpg in its folder, and into
    `artless`, its songs without a picture of their own. `track_ids`: every song of the album."""
    track_ids: list[int]
    artless: list[int]
    jpeg: bytes


@dataclass
class FileEdit:
    track_id: int
    path: str
    changes: dict


def _norm(field: str, v):
    if isinstance(v, str):
        v = v.strip() or None
    if field in ("track_no", "disc_no", "year") and v is not None:
        v = int(v)
    return v


def _differs(row, field: str, v) -> bool:
    return _norm(field, row[field]) != _norm(field, v)


def album_edits(conn, album_id: int, album: dict, songs: dict) -> list[FileEdit]:
    """The files to change for an album's save: `album` (album, album_artist, year, genre) goes
    into every song, the album genre too unless the song's own genre is in `songs`; `songs` maps
    a song id to its own fields. Fields already so are left out, and songs with nothing left."""
    row = conn.execute("SELECT key FROM albums WHERE id = ?", (album_id,)).fetchone()
    if not row:
        return []
    songs = {int(k): v for k, v in songs.items()}
    out = []
    for t in conn.execute("SELECT * FROM tracks WHERE album_key = ? ORDER BY COALESCE(disc_no, 1), "
                          "COALESCE(track_no, 9999), path", (row["key"],)):
        own = songs.get(t["id"], {})
        want = {k: v for k, v in album.items() if k in ALBUM_FIELDS}
        want.update({k: v for k, v in own.items() if k in SONG_FIELDS})
        changes = {k: _norm(k, v) for k, v in want.items() if _differs(t, k, v)}
        if changes:
            out.append(FileEdit(t["id"], t["path"], changes))
    return out


_index: dict = {"stamp": None, "value": {}}
_index_lock = threading.Lock()


def artist_index(conn) -> dict[str, dict]:
    """Every name credited on a song or as an album artist, by folded name: {"name", "albums":
    album keys they're the album artist of, "songs": ids of songs crediting them}. Worked out once
    and kept until the library changes (its change counters) or the library's names are learned
    again (credits.refresh): splitting 51,000 songs' credits took seconds on every page."""
    songs_rev, albums_rev = conn.execute("SELECT songs, albums FROM library_rev").fetchone()
    stamp = (songs_rev, albums_rev, id(credits._state["known"]))
    with _index_lock:
        if _index["stamp"] == stamp:
            return _index["value"]
        by: dict[str, dict] = {}
        for a in conn.execute("SELECT key, artist FROM albums"):
            for name in credits.names(a["artist"]):
                by.setdefault(fold(name), {"name": name, "albums": set(), "songs": []})["albums"].add(a["key"])
        for t in conn.execute("SELECT id, artist FROM tracks"):
            for name in credits.names(t["artist"]):
                by.setdefault(fold(name), {"name": name, "albums": set(), "songs": []})["songs"].append(t["id"])
        _index.update(stamp=stamp, value=by)
        return by


def _credited_songs(conn, name: str) -> list[tuple]:
    """(song, its album artist credit) for every song crediting `name` as its artist or album
    artist. A song with no album artist tag has its album's (often its artist folder's name)."""
    albums = {r["key"]: r["artist"] for r in conn.execute("SELECT key, artist FROM albums")}
    out = []
    for t in conn.execute("SELECT * FROM tracks ORDER BY path"):
        album_artist = t["album_artist"] or albums.get(t["album_key"])
        if credits.credited(t["artist"], name) or credits.credited(album_artist, name):
            out.append((t, album_artist))
    return out


def rename_edits(conn, old: str, new: str) -> list[FileEdit]:
    """Every song crediting `old` (as artist or album artist), with that name changed to `new`.
    The album artist is written even where the song had none (it came from the artist folder),
    so the album follows the new name."""
    out = []
    for t, album_artist in _credited_songs(conn, old):
        changes = {}
        for field, credit in (("artist", t["artist"]), ("album_artist", album_artist)):
            if credit and credits.credited(credit, old):
                changed = credits.replace_name(credit, old, new)
                if changed != t[field]:
                    changes[field] = changed
        if changes:
            out.append(FileEdit(t["id"], t["path"], changes))
    return out


def rename_preview(conn, old: str, new: str) -> dict:
    """How many songs and albums a rename changes, and how many albums `new` has already (those
    the renamed ones join)."""
    songs = _credited_songs(conn, old)
    keys = {t["album_key"] for t, _ in songs}
    merges = 0
    if fold(new) != fold(old):
        merges = sum(1 for a in conn.execute("SELECT key, artist FROM albums")
                     if a["key"] not in keys and credits.credited(a["artist"], new))
    return {"songs": len(songs), "albums": len(keys), "merges": merges}


class TagJob:
    """One tag edit at a time, in the background; `state` says how it's going."""

    def __init__(self, cfg, hold):
        self.cfg, self.hold = cfg, hold
        self.state = {"running": False, "kind": None, "done": 0, "total": 0, "failed": [], "finishedAt": None}
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self, kind: str, edits: list[FileEdit], user_id: int, rename: tuple[str, str] | None = None,
              cover: CoverEdit | None = None, still: Callable[[dict, FileEdit], dict] | None = None) -> bool:
        """`still`: given a song as the library has it when the job gets to it, and its edit, the
        changes still wanted (MusicBrainz's pass fills only fields still empty by then)."""
        with self._lock:
            if self.state["running"]:
                return False
            total = len(edits) + (1 + len(cover.artless) if cover else 0)
            self.state = {"running": True, "kind": kind, "done": 0, "total": total, "failed": [],
                          "finishedAt": None}
            self._thread = threading.Thread(target=self._run, args=(edits, user_id, rename, cover, still),
                                            name="shelf-tag-edit", daemon=True)
            self._thread.start()
        return True

    def wait(self, timeout: float = 30) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _run(self, edits: list[FileEdit], user_id: int, rename, cover=None, still=None) -> None:
        try:
            with self.hold():
                self._edit(edits, user_id, rename, cover, still)
        except TimeoutError:
            with session(self.cfg.db_path) as conn:
                titles = self._titles(conn, edits)
            self.state["failed"] = [{"path": e.path, "title": titles.get(e.track_id, ""), "reason": BUSY} for e in edits]
            if cover:
                self.state["failed"].append({"path": "", "title": "Album cover", "reason": BUSY})
        except Exception:
            log.exception("Tag edit failed")
            self.state["failed"].append({"path": "", "title": "", "reason": "Something went wrong: see the server's log"})
        finally:
            self.state["running"] = False
            self.state["finishedAt"] = time.time()

    @staticmethod
    def _titles(conn, edits) -> dict[int, str]:
        ids = [e.track_id for e in edits]
        rows = conn.execute(f"SELECT id, title FROM tracks WHERE id IN ({','.join('?' * len(ids))})", ids) if ids else []
        return {r["id"]: r["title"] for r in rows}

    def _edit(self, edits: list[FileEdit], user_id: int, rename, cover: CoverEdit | None = None, still=None) -> None:
        with session(self.cfg.db_path) as conn:
            before = {}
            for e in edits:
                r = conn.execute(f"SELECT id, title, album_key, {', '.join(FIELDS)} FROM tracks WHERE id = ?",
                                 (e.track_id,)).fetchone()
                if r:
                    before[e.track_id] = dict(r)
        written: list[FileEdit] = []
        for e in edits:
            row = before.get(e.track_id)
            if row is not None and still is not None:
                e = FileEdit(e.track_id, e.path, still(row, e))
                if not e.changes:
                    self.state["done"] += 1
                    continue
            if row is None:
                self.state["failed"].append({"path": e.path, "title": "", "reason": "This song isn't in the library any more"})
            else:
                try:
                    write_tags(Path(e.path), e.changes)
                    written.append(e)
                except TagWriteError as x:
                    self.state["failed"].append({"path": e.path, "title": row["title"], "reason": x.reason})
            self.state["done"] += 1
        placed = self._cover(cover) if cover else None
        if not written and not rename and not cover:
            return
        now = time.time()
        with session(self.cfg.db_path) as conn:
            conn.executemany(
                "INSERT INTO tag_edits(user_id, at, path, field, old, new) VALUES(?, ?, ?, ?, ?, ?)",
                [(user_id, now, e.path, k, None if before[e.track_id][k] is None else str(before[e.track_id][k]),
                  None if v is None else str(v)) for e in written for k, v in e.changes.items()])
            again = dict.fromkeys([Path(e.path) for e in written] + (placed["art"] if placed else []))
            scanner.rescan_paths(conn, list(again))  # a song both retagged and given the cover: read once
            self._follow_albums(conn, before, written)
            if rename:
                self._follow_artist(conn, *rename)
            key = None
            if placed:
                row = conn.execute("SELECT album_key FROM tracks WHERE id = ?", (cover.track_ids[0],)).fetchone()
                key = row[0] if row else None
                if placed["shared"] and key is not None:  # kept in Shelf's data folder for this album (under its key now)
                    placed["path"] = coverfix.save(self.cfg.found_cover_dir, key, cover.jpeg)
                if placed["path"]:
                    conn.execute("INSERT INTO tag_edits(user_id, at, path, field, old, new) VALUES(?, ?, ?, 'cover', ?, ?)",
                                 (user_id, now, str(placed["path"]), placed["was"], placed["path"].name))
            conn.commit()
            roots = [r.resolve() for r in self.cfg.music_dirs]
            scanner.rebuild_albums(conn, roots, self.cfg.found_cover_dir)
            if key is not None:
                src = conn.execute("SELECT cover_src FROM albums WHERE key = ?", (key,)).fetchone()
                if src and src[0]:
                    covers.bump(conn, src[0])  # the same path may hold a new picture: a new URL
                conn.execute("UPDATE albums SET color = NULL WHERE key = ?", (key,))
            credits.refresh(conn)

    def _cover(self, cover: CoverEdit) -> dict:
        """The folder picture, and the picture into the songs without one. A cover found or kept
        for the album in Admin gives way. A folder shared with other albums gets no cover.jpg
        (`shared`: it's kept in Shelf's data folder, once the album's key is known)."""
        with session(self.cfg.db_path) as conn:
            rows = {r["id"]: r for r in conn.execute(
                f"SELECT id, path, title, album_key FROM tracks WHERE id IN ({','.join('?' * len(cover.track_ids))})",
                cover.track_ids)}
            first = rows.get(cover.track_ids[0])
            if first is None:
                self.state["failed"].append({"path": "", "title": "", "reason": "This album isn't in the library any more"})
                self.state["done"] = self.state["total"]
                return {"shared": False, "path": None, "was": None, "art": []}
            folder = scanner.album_dir(Path(first["path"]))
            shared = albumcover.shares_folder(conn, first["album_key"], folder)
            coverfix.override_path(self.cfg.found_cover_dir, first["album_key"]).unlink(missing_ok=True)
            conn.execute("DELETE FROM covers_kept WHERE album_key = ?", (first["album_key"],))
        out = {"shared": shared, "path": None, "was": None, "art": []}
        if not shared:
            dirs = {Path(r["path"]).parent for r in rows.values()}
            try:
                out["path"], moved = albumcover.place(folder, dirs, cover.jpeg, self.cfg.data_dir / "covers-replaced")
                out["was"] = str(moved[0]) if moved else None
            except OSError as e:
                self.state["failed"].append({"path": str(folder / albumcover.NAME), "title": "Album cover",
                                             "reason": _reason(e, "Shelf can’t write in this folder")})
        self.state["done"] += 1
        for tid in cover.artless:
            r = rows.get(tid)
            if r is None:
                self.state["failed"].append({"path": "", "title": "", "reason": "This song isn't in the library any more"})
            else:
                try:
                    embed_cover(Path(r["path"]), cover.jpeg)
                    out["art"].append(Path(r["path"]))
                except TagWriteError as x:
                    self.state["failed"].append({"path": r["path"], "title": r["title"], "reason": x.reason})
            self.state["done"] += 1
        return out

    def _follow_albums(self, conn, before: dict, written: list[FileEdit]) -> None:
        moved: dict[str, set[str]] = defaultdict(set)
        for e in written:
            old = before[e.track_id]["album_key"]
            new = conn.execute("SELECT album_key FROM tracks WHERE id = ?", (e.track_id,)).fetchone()["album_key"]
            if new != old:
                conn.execute("UPDATE plays SET album_key = ? WHERE track_id = ?", (new, e.track_id))
            moved[old].add(new)
        for old, new in moved.items():
            if len(new) != 1:
                continue  # split up: the album stays where it was
            [new] = new
            if new == old or conn.execute("SELECT 1 FROM tracks WHERE album_key = ? LIMIT 1", (old,)).fetchone():
                continue  # unchanged, or partly left behind
            if not conn.execute("SELECT 1 FROM albums WHERE key = ?", (new,)).fetchone():
                conn.execute("UPDATE albums SET key = ? WHERE key = ?", (new, old))  # keeps its id
            conn.execute("UPDATE OR IGNORE stars SET ref = ? WHERE kind = 'album' AND ref = ?", (new, old))
            conn.execute("DELETE FROM stars WHERE kind = 'album' AND ref = ?", (old,))
            scanner.carry_cover(conn, old, new, self.cfg.found_cover_dir)

    @staticmethod
    def _follow_artist(conn, old: str, new: str) -> None:
        was, now = fold(old), fold(new)
        if was == now:
            return
        conn.execute("UPDATE OR IGNORE stars SET ref = ? WHERE kind = 'artist' AND ref = ?", (now, was))
        conn.execute("DELETE FROM stars WHERE kind = 'artist' AND ref = ?", (was,))
        conn.execute("DELETE FROM artist_cache WHERE key = ?", (was,))
