"""Walk the music folders, keep the tracks table in sync, and derive albums from it."""

from __future__ import annotations

import logging
import os
import json
import re
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import coverfix, covers, credits, missing
from .config import Config
from .db import TRACK_COLUMNS, get_meta, session, set_meta
from .tags import AUDIO_EXTS, read_tags

log = logging.getLogger("shelf.scanner")

_DISC_DIR = re.compile(r"^(cd|disc|disk)[\s._-]*\d+$", re.I)
# Bump when the scanner starts reading something new, so every file gets re-read once.
SCAN_VERSION = "4"  # 4: the less common tags (tags.extras_from) are read too

_UNKNOWN = {"unknown", "[unknown]", "unknown artist", "various", "various artists", "va"}


@dataclass
class ScanResult:
    added: int = 0
    updated: int = 0
    removed: int = 0
    moved: int = 0  # songs found at a new address: the same songs, kept
    failed: list[str] = field(default_factory=list)
    albums: int = 0
    tracks: int = 0
    seconds: float = 0.0
    parts: dict[str, float] = field(default_factory=dict)  # where the time went, for the log

    def took(self, part: str, since: float) -> float:
        now = time.perf_counter()
        self.parts[part] = self.parts.get(part, 0.0) + now - since
        return now


def album_dir(track_path: Path) -> Path:
    """The folder that represents the album (skipping CD1/Disc 2 style subfolders)."""
    d = track_path.parent
    if _DISC_DIR.match(d.name.strip()):
        d = d.parent
    return d


def album_key(track_path: Path, album: str | None) -> str:
    folder = album_dir(track_path)
    return f"{folder}\x1f{(album or folder.name).casefold()}"


def _root_for(path: Path, roots: list[Path]) -> Path | None:
    for root in roots:
        try:
            path.relative_to(root)
            return root
        except ValueError:
            continue
    return None


WINDOWS = os.name == "nt"
FILE_ATTRIBUTE_HIDDEN, FILE_ATTRIBUTE_SYSTEM = 0x2, 0x4


def _attributes(entry: os.DirEntry) -> int:
    """Windows' flags for a listed file or folder (read with the listing, so no trip to the drive)."""
    try:
        return entry.stat(follow_symlinks=False).st_file_attributes
    except (OSError, AttributeError):
        return 0


def _hidden(entry: os.DirEntry) -> bool:
    """Left out of the library. A leading dot hides a name on Linux and macOS, but not on Windows,
    where ".And Justice for All (1988)" is an album: there, what Windows marks hidden is. Elsewhere
    a dotted name with a space in it is a title too (hidden folders, .Trash-1000, .recycle,
    .stversions, .git, never have one), and so is "...Baby One More Time". A Mac's shadow copies
    (._Song.mp3) and the copy a tag edit writes before it replaces the song (tagwrite.py) never
    are music."""
    name = entry.name
    if not name.startswith("."):
        return False
    if name.startswith("._") or ".shelf-edit." in name:
        return True
    if WINDOWS:
        return bool(_attributes(entry) & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))
    return not (name.startswith("...") or " " in name)


def _walk(roots: list[Path], failed: list[str] | None = None, pictures: dict[str, list[str]] | None = None):
    """Every song under the roots, with its date and size, read from the folder listings.
    Folders (and entries) that couldn't be read go in `failed`: their songs aren't gone.
    `pictures` gets each folder listed, with the names of the pictures in it (for covers).

    On Windows a listing already carries each file's date and size, so this asks the drive
    once per folder instead of once per song (36,000 songs took minutes a scan)."""
    for root in roots:
        yield from _walk_folder(str(root), failed, pictures)


def _walk_folder(folder: str, failed: list[str] | None = None, pictures: dict[str, list[str]] | None = None):
    try:
        with os.scandir(folder) as it:
            entries = sorted(it, key=lambda e: e.name)
    except OSError as e:
        log.warning("Couldn't list %s (%s); keeping its songs", folder, e)
        if failed is not None:
            failed.append(folder)
        return
    subdirs = []
    images: list[str] = []
    for e in entries:
        if _hidden(e):
            continue
        try:
            if e.is_dir():  # follows links, like os.walk(followlinks=True)
                subdirs.append(e.path)
                continue
            ext = os.path.splitext(e.name)[1].lower()
            if ext not in AUDIO_EXTS:
                if pictures is not None and ext in covers._IMAGE_EXTS and covers._is_file(e):
                    images.append(e.name)
                continue
            st = e.stat()
        except OSError:
            if failed is not None:  # a song or a folder, couldn't tell: not gone either way
                failed.append(e.path)
            continue
        yield Path(e.path), st.st_mtime, st.st_size
    if pictures is not None:
        pictures[str(Path(folder))] = images
    for d in subdirs:
        yield from _walk_folder(d, failed, pictures)


# A listing's date can differ from the file's own by a fraction of a millisecond on Windows.
SAME_TIME = 0.01


# A scan reads songs' tags with no lock held, and writes what it read in one quick step at
# least this often (seconds), or every 200 songs. Reading a file off a network share can take
# several seconds: while a write was open nothing else could write (a like, a setting,
# installing a plugin), and those failed with "database is locked" after waiting 30 s.
HOLD_WRITES = 0.5

# A scan that finds no song added, changed, moved or gone, and the same pictures in the same
# folders, leaves the albums as they are: working them out again took the owner's server 25-50 s
# every ten minutes. They're worked out anyway after a restart and at least this often (seconds).
ALBUMS_AT_LEAST_EVERY = 3600
_albums_done: dict[str, tuple[int, float]] = {}  # database -> (what the folders held, when)


def _write_track(conn: sqlite3.Connection, values: dict) -> None:
    """Insert a song, or update it keeping what's still true of unchanged audio."""
    cols = ", ".join(values)
    marks = ", ".join(f":{k}" for k in values)
    # Loudness from tags wins; otherwise keep an earlier measurement if the audio is unchanged.
    same = "tracks.mtime = excluded.mtime AND tracks.size = excluded.size"
    special = {
        "lufs": f"CASE WHEN excluded.loud_checked = 1 THEN excluded.lufs WHEN {same} THEN tracks.lufs END",
        "peak": f"CASE WHEN excluded.loud_checked = 1 THEN excluded.peak WHEN {same} THEN tracks.peak END",
        "loud_checked": f"CASE WHEN excluded.loud_checked = 1 THEN 1 WHEN {same} THEN tracks.loud_checked ELSE 0 END",
        # tempo and key are measured later; keep them while the audio is unchanged
        "bpm": f"CASE WHEN {same} THEN tracks.bpm END",
        "musical_key": f"CASE WHEN {same} THEN tracks.musical_key END",
        "rhythm_checked": f"CASE WHEN {same} THEN tracks.rhythm_checked ELSE 0 END",
        "cutoff": f"CASE WHEN {same} THEN tracks.cutoff END",
        "cutoff_checked": f"CASE WHEN {same} THEN tracks.cutoff_checked ELSE 0 END",
        "fp_checked": f"CASE WHEN {same} THEN tracks.fp_checked ELSE 0 END",
    }
    updates = ", ".join(f"{k} = {special.get(k, f'excluded.{k}')}" for k in values if k not in ("path", "added_at"))
    conn.execute(f"INSERT INTO tracks ({cols}) VALUES ({marks}) ON CONFLICT(path) DO UPDATE SET {updates}", values)


def track_values(path: Path, mtime: float, size: int, info, now: float) -> dict:
    """A song's row in tracks, from its file's tags (`added_at` counts only for a new song)."""
    disc_no = info.disc_no
    if disc_no is None and _DISC_DIR.match(path.parent.name.strip()):
        disc_no = int(re.search(r"\d+", path.parent.name).group())
    return dict(
        path=str(path), mtime=mtime, size=size, title=info.title, artist=info.artist,
        album_artist=info.album_artist, album=info.album or album_dir(path).name,
        album_key=album_key(path, info.album), track_no=info.track_no,
        disc_no=disc_no, year=info.year, genre=info.genre,
        duration=info.duration, codec=info.codec, mime=info.mime,
        bitrate=info.bitrate, sample_rate=info.sample_rate, bits=info.bits,
        lufs=info.lufs, peak=info.peak, loud_checked=int(info.lufs is not None),
        has_art=int(info.has_art), bpm=None, musical_key=None, rhythm_checked=0, cutoff=None, cutoff_checked=0,
        fp_checked=0, extra=json.dumps(info.extra) if info.extra else None,
        added_at=now,
    )


# What's measured from a song's sound: a file whose tags were edited (its audio unchanged)
# keeps these, though its date and size changed.
_MEASURED = ("bpm", "musical_key", "rhythm_checked", "cutoff", "cutoff_checked", "fp_checked")


def rescan_paths(conn: sqlite3.Connection, paths: list[Path]) -> None:
    """Read these songs' tags again after Shelf edited them (same files, same audio): their rows
    keep their ids and measurements. The caller rebuilds the albums."""
    now = time.time()
    for path in paths:
        try:
            st = Path(path).stat()
        except OSError:
            continue
        info = read_tags(Path(path))
        if info is None:
            continue
        values = track_values(Path(path), st.st_mtime, st.st_size, info, now)
        for k in _MEASURED:
            values.pop(k)
        if not values["loud_checked"]:  # no loudness in the tags: keep what was measured
            for k in ("lufs", "peak", "loud_checked"):
                values.pop(k)
        _write_track(conn, values)


def _signature(size, title, artist, duration) -> tuple:
    """What makes two files the same song for following a move: the same size, title, artist
    and length (to the second)."""
    return (size, (title or "").casefold(), (artist or "").casefold(), round(duration or 0))


def carry_cover(conn: sqlite3.Connection, old: str, new: str, found_dir: Path | None) -> None:
    """An album now under another key takes the cover found or kept for it along."""
    conn.execute("UPDATE OR IGNORE covers_kept SET album_key = ? WHERE album_key = ?", (new, old))
    if found_dir is not None:
        src, dst = coverfix.override_path(found_dir, old), coverfix.override_path(found_dir, new)
        try:
            if src.is_file() and not dst.exists():
                src.replace(dst)
        except OSError as e:
            log.warning("Couldn't move the found cover %s: %s", src, e)


def _follow_moves(conn: sqlite3.Connection, gone: list[int], arrived: dict[str, dict], found_dir: Path | None) -> set[int]:
    """Songs gone from one address and the same files new at another (music moved to another
    folder or drive): each keeps its id, and so its plays, likes, resume points, playlists and
    measurements, at its new address. Their plays' album key follows; an album that moved whole
    takes the cover found or kept for it along. The ids that moved."""
    if not gone or not arrived:
        return set()
    waiting: dict[tuple, list[str]] = {}
    for path, v in arrived.items():
        waiting.setdefault(_signature(v["size"], v["title"], v["artist"], v["duration"]), []).append(path)
    moved: dict[int, str] = {}
    old_keys: dict[int, str] = {}
    for i in range(0, len(gone), 500):
        chunk = gone[i:i + 500]
        for r in conn.execute(f"SELECT id, size, title, artist, duration, album_key FROM tracks WHERE id IN ({','.join('?' * len(chunk))})",
                              chunk):
            paths = waiting.get(_signature(r["size"], r["title"], r["artist"], r["duration"]))
            if paths:
                moved[r["id"]] = paths.pop(0)
                old_keys[r["id"]] = r["album_key"]
    album_moves: dict[str, set[str]] = {}
    for tid, path in moved.items():
        values = arrived[path]
        conn.execute("DELETE FROM tracks WHERE path = ?", (path,))  # its row from this scan: the old one takes over
        conn.execute("UPDATE tracks SET path = ? WHERE id = ?", (path, tid))
        _write_track(conn, values)  # the new address's tags, keeping what's still true of unchanged audio
        conn.execute("UPDATE plays SET album_key = ? WHERE track_id = ?", (values["album_key"], tid))
        album_moves.setdefault(old_keys[tid], set()).add(values["album_key"])
    for old, new in album_moves.items():
        if len(new) != 1 or conn.execute("SELECT 1 FROM tracks WHERE album_key = ? LIMIT 1", (old,)).fetchone():
            continue  # split up, or partly left behind: its cover stays where it was
        [new] = new
        if new == old:
            continue
        carry_cover(conn, old, new, found_dir)
    if moved:
        log.info("Followed %d songs to their new folders", len(moved))
    return set(moved)


def scan(cfg: Config, progress=None) -> ScanResult:
    """Incremental scan: only new or modified files get their tags re-read."""
    started = time.time()
    result = ScanResult()
    roots = [r.resolve() for r in cfg.music_dirs]
    live_roots = [r for r in roots if r.is_dir()]
    for r in roots:
        if r not in live_roots:
            log.warning("Music folder %s is missing or unmounted; keeping its tracks", r)

    with session(cfg.db_path) as conn:
        known = {
            row["path"]: (row["id"], row["mtime"], row["size"])
            for row in conn.execute("SELECT id, path, mtime, size FROM tracks")
        }
        full_rescan = get_meta(conn, "scan_version") != SCAN_VERSION
        seen: set[str] = set()
        now = time.time()
        pending: list[dict] = []   # read, not yet written
        arrived: dict[str, dict] = {}  # songs new to the library this scan, by path (some may have moved)
        reading_since = time.monotonic()

        def flush() -> None:
            nonlocal reading_since
            t = time.perf_counter()
            for values in pending:
                _write_track(conn, values)
            conn.commit()  # the write lock is held only for these writes
            pending.clear()
            result.took("saving", t)
            reading_since = time.monotonic()
            if progress:
                progress(result.added + result.updated)

        failed: list[str] = []  # folders that couldn't be read: their songs aren't gone
        silent: list[Path] = []  # music folders that listed no songs at all

        pictures: dict[str, list[str]] = {}  # each folder listed: the pictures in it

        def walk():
            for root in live_roots:
                listed = 0
                for item in _walk([root], failed, pictures):
                    listed += 1
                    yield item
                if not listed:
                    silent.append(root)

        loop_started = time.perf_counter()
        for path, mtime, size in walk():
            key = str(path)
            seen.add(key)
            prev = known.get(key)
            if prev and abs(prev[1] - mtime) < SAME_TIME and prev[2] == size and not full_rescan:
                continue
            t = time.perf_counter()
            info = read_tags(path)
            result.took("reading", t)
            if info is None:
                result.failed.append(key)
                continue
            pending.append(track_values(path, mtime, size, info, now))
            if prev:
                result.updated += 1
            else:
                result.added += 1
                arrived[key] = pending[-1]
            if len(pending) >= 200 or time.monotonic() - reading_since >= HOLD_WRITES:
                flush()
        if pending:
            flush()
        loop = time.perf_counter() - loop_started
        result.parts["listing"] = loop - result.parts.get("reading", 0.0) - result.parts.get("saving", 0.0)
        t = time.perf_counter()

        # Remove tracks that vanished, but only under folders that are actually mounted,
        # so an unplugged drive doesn't wipe its part of the library. Tracks outside every
        # music folder (one taken out of the library) go too. Not gone: songs under a folder
        # that couldn't be listed (a network blip), or under a music folder that listed nothing
        # at all (a drive unplugged beneath a folder that stays).
        unread = tuple(f + os.sep for f in failed)
        unread_exact = set(failed)
        kept = 0

        def vanished(path: str) -> bool:
            nonlocal kept
            if path in seen:
                return False
            p = Path(path)
            if _root_for(p, live_roots) is None and _root_for(p, roots) is not None:
                return False  # its music folder is missing or unmounted
            if path in unread_exact or path.startswith(unread) or _root_for(p, silent) is not None:
                kept += 1
                return False
            return True

        gone = [tid for path, (tid, _, _) in known.items() if vanished(path)]
        if kept:
            log.warning("Kept %d songs a scan couldn't see (unreadable folders: %d; music folders listing nothing: %s)",
                        kept, len(failed), ", ".join(map(str, silent)) or "none")
        moved = _follow_moves(conn, gone, arrived, cfg.found_cover_dir)
        if moved:
            gone = [t for t in gone if t not in moved]
            result.moved = len(moved)
            result.added -= len(moved)
        if gone:
            # Their playlists keep them as missing songs, put back when they're found again.
            missing.keep(conn, gone)
            conn.executemany("DELETE FROM tracks WHERE id = ?", [(t,) for t in gone])
            result.removed = len(gone)

        conn.commit()  # the songs are saved before the albums are worked out (no lock held meanwhile)
        t = result.took("removing", t)
        folders = hash((tuple(map(str, roots)), tuple(sorted((k, tuple(v)) for k, v in pictures.items()))))
        done = _albums_done.get(str(cfg.db_path))
        if (result.added or result.updated or result.removed or result.moved or full_rescan or done is None
                or done[0] != folders or time.time() - done[1] >= ALBUMS_AT_LEAST_EVERY):
            rebuild_albums(conn, roots, cfg.found_cover_dir, result, pictures)
            _albums_done[str(cfg.db_path)] = (folders, time.time())
        t = result.took("albums", t)
        result.tracks = conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
        result.albums = conn.execute("SELECT COUNT(*) FROM albums").fetchone()[0]
        set_meta(conn, "last_scan", str(time.time()))
        set_meta(conn, "scan_version", SCAN_VERSION)
        result.took("finishing", t)

    result.seconds = round(time.time() - started, 2)
    return result


def _pick_album_artist(rows: list[sqlite3.Row], roots: list[Path]) -> str:
    tagged = Counter(r["album_artist"] for r in rows if r["album_artist"])
    if tagged:
        return tagged.most_common(1)[0][0]
    # Library laid out as <root>/<Artist>/<Album>/<tracks>: trust the artist folder.
    first = Path(rows[0]["path"])
    root = _root_for(first, roots)
    if root is not None:
        parts = album_dir(first).relative_to(root).parts
        if len(parts) >= 2 and parts[0].casefold() not in _UNKNOWN:
            return parts[0]
    artists = Counter(r["artist"] for r in rows)
    top, n = artists.most_common(1)[0]
    if n == len(rows) or len(artists) == 1:
        return top
    return "Various Artists"


def _pick_cover(rows: list[sqlite3.Row], found_dir: Path | None = None, key: str | None = None,
                pictures: dict[str, list[str]] | None = None) -> str | None:
    """A cover found for the album in the admin dashboard (coverfix.py) wins; then an image in
    the album's folder; then art inside the files. `pictures`: the folders a scan just listed,
    so they aren't asked for again."""
    def folder_image(d: Path) -> Path | None:
        names = pictures.get(str(d)) if pictures is not None else None
        return covers.find_folder_image(d) if names is None else covers.pick_folder_image(d, names)

    if found_dir is not None and key is not None:
        found = coverfix.override_path(found_dir, key)
        if found.is_file():
            return f"file:{found}"
    first = Path(rows[0]["path"])
    folder_img = folder_image(first.parent)
    if not folder_img and album_dir(first) != first.parent:  # a disc folder: look one up too
        folder_img = folder_image(album_dir(first))
    if folder_img:
        return f"file:{folder_img}"
    with_art = next((r for r in rows if r["has_art"]), None)
    return f"embedded:{with_art['path']}" if with_art else None


_ALBUM_EXTRAS = ("album_mbid", "album_sort", "compilation", "release_types", "labels", "original_year")


def album_extra(tracks: list[sqlite3.Row]) -> str | None:
    """An album's share of its songs' less common tags: the MusicBrainz release, labels, release
    type... from the first song that has each; explicit if any song is."""
    out: dict = {}
    for t in tracks:
        try:
            got = json.loads(t["extra"] or "{}")
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        for k in _ALBUM_EXTRAS:
            if k in got and k not in out:
                out[k] = got[k]
        if got.get("explicit") == "explicit" or (got.get("explicit") == "clean" and "explicit" not in out):
            out["explicit"] = got["explicit"]
    return json.dumps(out) if out else None


def rebuild_albums(conn: sqlite3.Connection, roots: list[Path], found_dir: Path | None = None,
                   timing: ScanResult | None = None, pictures: dict[str, list[str]] | None = None) -> None:
    timing = timing or ScanResult()
    t = time.perf_counter()
    rows = conn.execute(
        f"SELECT {TRACK_COLUMNS} FROM tracks ORDER BY album_key, COALESCE(disc_no, 1), COALESCE(track_no, 9999), path"
    ).fetchall()
    groups: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        groups.setdefault(r["album_key"], []).append(r)

    existing = {
        r["key"]: (r["cover_src"], r["color"])
        for r in conn.execute("SELECT key, cover_src, color FROM albums")
    }
    # Pick one spelling per artist ("YUNGBLUD" vs "Yungblud") weighted by track count.
    chosen = {key: _pick_album_artist(tracks, roots) for key, tracks in groups.items()}
    spellings: dict[str, Counter] = {}
    for key, name in chosen.items():
        spellings.setdefault(name.casefold(), Counter())[name] += len(groups[key])
    canonical = {fold: c.most_common(1)[0][0] for fold, c in spellings.items()}
    t = timing.took("albums: grouping", t)

    # Everything is worked out first (finding a folder's cover image is slow on a network
    # share), then written in one go, so the write lock is held only for the writing.
    rows_out = []
    for key, tracks in groups.items():
        titles = Counter(t["album"] for t in tracks)
        years = Counter(t["year"] for t in tracks if t["year"])
        genres = Counter(t["genre"] for t in tracks if t["genre"])
        c = time.perf_counter()
        cover_src = _pick_cover(tracks, found_dir, key, pictures)
        timing.took("albums: of which covers", c)
        extra = album_extra(tracks)
        old_cover, old_color = existing.get(key, (None, None))
        color = old_color if old_cover == cover_src else None
        rows_out.append(
            (
                key,
                titles.most_common(1)[0][0],
                canonical[chosen[key].casefold()],
                years.most_common(1)[0][0] if years else None,
                genres.most_common(1)[0][0] if genres else None,
                len(tracks),
                sum(t["duration"] for t in tracks),
                cover_src,
                color,
                min(t["added_at"] for t in tracks),
                extra,
            )
        )
    t = timing.took("albums: each album", t)
    conn.executemany(
        """
        INSERT INTO albums (key, title, artist, year, genre, track_count, duration, cover_src, color, added_at, extra)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
            title = excluded.title, artist = excluded.artist, year = excluded.year,
            genre = excluded.genre, track_count = excluded.track_count,
            duration = excluded.duration, cover_src = excluded.cover_src,
            color = excluded.color, added_at = excluded.added_at, extra = excluded.extra
        """,
        rows_out,
    )
    stale = [(k,) for k in existing if k not in groups]
    if stale:
        conn.executemany("DELETE FROM albums WHERE key = ?", stale)
    t = timing.took("albums: saving", t)
    credits.refresh(conn)
    timing.took("albums: credits", t)


def measure_cover_sizes(cfg: Config) -> int:
    """Covers' sizes for Library health, for albums whose cover hasn't been measured, so the
    health check doesn't read every cover when it's opened. Returns how many were measured."""
    with session(cfg.db_path) as conn:
        todo = [r[0] for r in conn.execute(
            "SELECT DISTINCT cover_src FROM albums WHERE cover_src IS NOT NULL"
            " AND cover_src NOT IN (SELECT src FROM cover_sizes)")]
    for src in todo:
        with session(cfg.db_path) as conn:
            covers.size_of(conn, src)
    return len(todo)


def warm_covers(cfg: Config) -> int:
    """Pre-render grid thumbnails and pick accent colors for albums that lack one."""
    with session(cfg.db_path) as conn:
        todo = conn.execute(
            "SELECT id, cover_src FROM albums WHERE color IS NULL"
        ).fetchall()
    done = 0
    for row in todo:
        color = ""
        if row["cover_src"]:
            thumb = covers.get_cover(cfg.cover_dir, row["cover_src"], 320)
            if thumb:
                color = covers.accent_color(thumb) or ""
        with session(cfg.db_path) as conn:
            conn.execute("UPDATE albums SET color = ? WHERE id = ?", (color, row["id"]))
        done += 1
    return done
