"""Albums and their MusicBrainz release: which release an album is (its songs' Album Id tag,
one picked on the tag editor's page, or one found sure, see mbtags.py), the details it gives
for the album's songs, and the pass after scans that writes them into the files.

The pass (Filler) looks at albums with an empty field (a title that's the file's name, "Unknown
Artist", no album artist, track number, year or genre) and, for a release it's sure of (or the
one the songs name, or the admin picked), writes only the empty fields, through the tag job
(history in tag_edits as user 0, MusicBrainz). Each album is looked at once: its songs'
signature (paths, sizes, dates) is kept in mb_albums, taken after its own writes, so only an
album that changes is looked at again. A busy MusicBrainz, or a tag job or scan that doesn't
free up, leaves the album for the next pass. The admin turns it off in Admin → Edit tags.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path
from typing import Callable

from . import mbtags, releases
from .db import get_meta, session, set_meta
from .tagedit import BUSY, FileEdit
from .videos import fold

log = logging.getLogger("shelf.mbfill")
MUSICBRAINZ = 0  # tag_edits.user_id of the pass's changes
BATCH = 20  # albums written in one tag job
FLUSH_AFTER = 120.0  # seconds an album waits for its batch at most


def album_songs(conn, album_key: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, path, size, mtime, title, artist, album_artist, track_no, disc_no, year, genre, duration, has_art "
        "FROM tracks WHERE album_key = ? ORDER BY COALESCE(disc_no, 1), COALESCE(track_no, 9999), path", (album_key,))]


def tagged_release(album_row) -> str | None:
    """The release the album's songs name (their MusicBrainz Album Id tag)."""
    try:
        extra = json.loads(album_row["extra"] or "{}")
    except (ValueError, TypeError, IndexError, KeyError):
        return None
    mbid = extra.get("album_mbid")
    return mbid.lower() if isinstance(mbid, str) else None


def remembered(conn, album_key: str) -> str | None:
    r = conn.execute("SELECT release_id FROM mb_albums WHERE album_key = ?", (album_key,)).fetchone()
    return r[0] if r else None


def remember(conn, album_key: str, release_id: str, picked: bool) -> None:
    conn.execute("INSERT INTO mb_albums(album_key, release_id, picked) VALUES(?, ?, ?) "
                 "ON CONFLICT(album_key) DO UPDATE SET picked = CASE WHEN release_id = excluded.release_id "
                 "THEN MAX(picked, excluded.picked) ELSE excluded.picked END, release_id = excluded.release_id",
                 (album_key, release_id, int(picked)))


def known_genres(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT genre FROM tracks WHERE genre IS NOT NULL AND genre != ''")]


def details(db_path: Path, release: dict, songs: list[dict], known: list[str],
            get: Callable | None = None) -> tuple[dict, dict[int, dict]]:
    """(album values, {song id: values}) from a release: the genre is the release group's,
    else its artist's (as Shelf learned them), else none."""
    names = mbtags.group_genres(release["groupId"], get=get) if release.get("groupId") else []
    if not names:
        names = releases.artist_genres(db_path).get(fold(release["artist"]), [])
    album = mbtags.album_values(release, names, known)
    return album, mbtags.song_values(release, mbtags.pair(songs, release), album["genre"])


def enabled(conn) -> bool:
    return get_meta(conn, "mb_fill") != "off"


def set_enabled(conn, on: bool) -> None:
    set_meta(conn, "mb_fill", "on" if on else "off")


def signature(songs: list[dict]) -> str:
    return hashlib.sha1(json.dumps(sorted((s["path"], s["size"], s["mtime"]) for s in songs)).encode()).hexdigest()


def _empty(s: dict) -> set[str]:
    out = set()
    if s["title"] == Path(s["path"]).stem:
        out.add("title")
    if s["artist"] == "Unknown Artist":
        out.add("artist")
    for f in ("album_artist", "track_no", "year", "genre"):
        if s[f] is None or s[f] == "":
            out.add(f)
    return out


def gaps(songs: list[dict]) -> set[str]:
    """The fields some song of the album has empty."""
    return set().union(*(_empty(s) for s in songs)) if songs else set()


def _has_title(path: str) -> bool:
    """Whether the file has a title tag of its own (Shelf shows the file's name when it hasn't,
    so a title equal to the name can be either). Unreadable: taken as having one."""
    if Path(path).suffix.lower() not in (".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".mp4"):
        return True  # WAV's own INFO tags and the like: not sure, so left alone
    try:
        import mutagen

        f = mutagen.File(path)
        if f is None or f.tags is None:
            return False
        for k in f.tags.keys():  # Vorbis/APE/ASF "title", ID3 (MP3, WAV, AIFF) TIT2, MP4 ©nam
            if str(k).lower() in ("title", "tit2", "\xa9nam") and str(f.tags[k]).strip(" []'\x00"):
                return True
        return False
    except Exception:
        return True


def fill_edits(songs: list[dict], release: dict, album: dict, per_song: dict[int, dict]) -> list[FileEdit]:
    """The edits that fill only the empty fields; a disc number only on a release of several discs."""
    out = []
    for s in songs:
        v = per_song.get(s["id"])
        if v is None:
            continue
        want = {"title": v["title"], "artist": v["artist"], "album_artist": album["album_artist"],
                "track_no": v["track_no"], "year": album["year"], "genre": album["genre"]}
        empty = _empty(s)
        if "title" in empty and _has_title(s["path"]):
            empty.discard("title")
        changes = {f: want[f] for f in empty if want.get(f) not in (None, "")}
        if release["discs"] > 1 and s["disc_no"] is None and v.get("disc_no"):
            changes["disc_no"] = v["disc_no"]
        if changes:
            out.append(FileEdit(s["id"], s["path"], changes))
    return out


def still_empty(row: dict, edit: FileEdit) -> dict:
    """The edit's changes to fields the song still has empty (as the library has it now)."""
    empty = _empty({**row, "path": edit.path})
    return {f: v for f, v in edit.changes.items()
            if f in empty or (f == "disc_no" and row.get("disc_no") is None)}


class Filler:
    """The pass after scans; `state` says how it's going."""

    def __init__(self, cfg, tag_job, get: Callable | None = None, busy_wait: float = 2.0, give_up: float = 600):
        self.cfg, self.tag_job, self.get = cfg, tag_job, get
        self.busy_wait, self.give_up = busy_wait, give_up
        self.state = {"running": False, "done": 0, "total": 0}
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> bool:
        with self._lock:
            if self.state["running"]:
                return False
            with session(self.cfg.db_path) as conn:
                if not enabled(conn):
                    return False
            self._stop.clear()
            self.state = {"running": True, "done": 0, "total": 0}
            self._thread = threading.Thread(target=self._run, name="shelf-mb-fill", daemon=True)
            self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def wait(self, timeout: float = 30) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _pending(self) -> list[str]:
        with session(self.cfg.db_path) as conn:
            seen = {r[0]: r[1] for r in conn.execute("SELECT album_key, sig FROM mb_albums")}
            by: dict[str, list[dict]] = {}
            for r in conn.execute("SELECT album_key, path, size, mtime, title, artist, album_artist, track_no, year, genre "
                                  "FROM tracks"):
                by.setdefault(r["album_key"], []).append(dict(r))
        return [k for k, songs in sorted(by.items()) if gaps(songs) and seen.get(k) != signature(songs)]

    def _run(self) -> None:
        # Albums with something to write wait in `batch` and go in one tag job (each job re-reads
        # the library's albums, seconds on a big one), every BATCH albums or FLUSH_AFTER seconds.
        batch: list[tuple[str, str, list[FileEdit]]] = []
        since = 0.0
        try:
            todo = self._pending()
            self.state["total"] = len(todo)
            for key in todo:
                if self._stop.is_set():
                    break
                with session(self.cfg.db_path) as conn:
                    if not enabled(conn):
                        break
                got = self._look(key)
                self.state["done"] += 1
                if got is None:
                    continue
                rid, edits = got
                if not edits:
                    self._done([(key, rid)])
                    continue
                if not batch:
                    since = time.monotonic()
                batch.append((key, rid, edits))
                if len(batch) >= BATCH or time.monotonic() - since >= FLUSH_AFTER:
                    self._flush(batch)
                    batch = []
        except Exception:
            log.exception("Filling details from MusicBrainz failed")
        finally:
            try:
                with session(self.cfg.db_path) as conn:
                    still_on = enabled(conn)
                if batch and still_on and not self._stop.is_set():  # switched off: nothing more written
                    self._flush(batch)
            except Exception:
                log.exception("Writing details from MusicBrainz failed")
            self.state["running"] = False

    def _look(self, key: str) -> tuple[str | None, list[FileEdit]] | None:
        """(the release or None, the edits) for an album; None when it's left for the next pass."""
        with session(self.cfg.db_path) as conn:
            album = conn.execute("SELECT * FROM albums WHERE key = ?", (key,)).fetchone()
            if album is None:
                return None
            songs = album_songs(conn, key)
            rid = tagged_release(album) or remembered(conn, key)
            known = known_genres(conn)
        try:
            found = mbtags.fetch(rid, get=self.get) if rid else mbtags.find_sure(album["title"], album["artist"], songs, get=self.get)
            edits = []
            if found is not None:
                values, per_song = details(self.cfg.db_path, found, songs, known, get=self.get)
                edits = fill_edits(songs, found, values, per_song)
        except releases.Busy:
            log.info("MusicBrainz is busy: %s is left for the next pass", album["title"])
            return None
        except (OSError, ValueError, KeyError) as e:
            log.info("Couldn't look up %s on MusicBrainz: %s", album["title"], e)
            return None
        return (found["id"] if found else None), edits

    def _flush(self, batch: list[tuple[str, str | None, list[FileEdit]]]) -> None:
        """Written in one tag job; an album with a song that couldn't be written stays for the next pass."""
        failed = self._write([e for _, _, edits in batch for e in edits])
        if failed is not None:
            self._done([(key, rid) for key, rid, edits in batch if not any(e.path in failed for e in edits)])

    def _done(self, albums: list[tuple[str, str | None]]) -> None:
        """Remembered as looked at, with their songs' signature after the pass's own writes."""
        with session(self.cfg.db_path) as conn:
            for key, rid in albums:
                conn.execute("INSERT INTO mb_albums(album_key, release_id, sig, checked_at) VALUES(?, ?, ?, ?) "
                             "ON CONFLICT(album_key) DO UPDATE SET sig = excluded.sig, checked_at = excluded.checked_at, "
                             "release_id = COALESCE(excluded.release_id, release_id)",
                             (key, rid, signature(album_songs(conn, key)), time.time()))
            conn.commit()

    def _write(self, edits: list[FileEdit]) -> set[str] | None:
        """Through the tag job, waiting for one running: the songs that couldn't be written, or None
        when the job didn't get done (it stayed busy, a scan held the library, or it went wrong).
        The edits were made a while before (an album waits for its batch): a field the admin
        filled since is left as they made it."""
        end = time.monotonic() + self.give_up
        while not self.tag_job.start("musicbrainz", edits, MUSICBRAINZ, still=still_empty):
            if time.monotonic() > end or self._stop.is_set():
                return None
            time.sleep(self.busy_wait)
        while self.tag_job.state["running"]:
            self.tag_job.wait(1)
        failed = self.tag_job.state["failed"]
        if any(f["reason"] == BUSY or not f["path"] for f in failed):
            return None
        return {f["path"] for f in failed}
