"""Crowd picks: songs that ListenBrainz's listeners play together, for every Shelf server.

The list is worked out away from the server (tools/crowd/), from ListenBrainz's public listens
(CC0), and published as one file on the Shelf repo's `crowd-data` release. Each song in it is a
song key (versions.info: main artist and base title) as an 8-byte hash, with 64 small numbers
that say where it sits among what people play: two songs close together are ones the same
people play. A server downloads the file, keeps only its own songs' numbers, and adds how close
a song is to the ones chosen to the other reasons a song fits (app.py, _recommend).

Nothing goes the other way: no library or listening leaves the server.

The file: one JSON line (format, key_version, dims, songs, source, made_at), then the hashes,
int64 sorted ascending, then the numbers, int8, songs × dims, all little-endian.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path

from . import versions

log = logging.getLogger("shelf.crowd")

FORMAT = 1


def key_hash(row) -> int | None:
    """The song's key as the crowd file stores it, or None for a song with nothing to tell it
    by (a generic title like "Intro")."""
    k = versions.info(row).key
    if k[0] == "#" or not k[0]:  # no artist: "Closer" by nobody would be everyone's "Closer"
        return None
    return int.from_bytes(hashlib.blake2b(f"{k[0]}\x1f{k[1]}".encode(), digest_size=8).digest(), "little", signed=True)


class CrowdFile:
    def __init__(self, path: Path, header: dict, hashes, vectors):
        self.path, self.header, self.hashes, self.vectors = path, header, hashes, vectors


def write(path: Path, hashes, vectors, source: str) -> None:
    """Write a crowd file (sorted by hash)."""
    import numpy as np

    hashes = np.asarray(hashes, dtype="<i8")
    vectors = np.asarray(vectors, dtype=np.int8)
    order = np.argsort(hashes, kind="stable")
    header = {"format": FORMAT, "key_version": versions.KEY_VERSION, "dims": int(vectors.shape[1]),
              "songs": int(len(hashes)), "source": source, "made_at": int(time.time())}
    with open(path, "wb") as f:
        f.write(json.dumps(header).encode() + b"\n")
        f.write(hashes[order].tobytes())
        f.write(np.ascontiguousarray(vectors[order]).tobytes())


def open_file(path: Path) -> CrowdFile | None:
    """A crowd file, read lazily, or None when it's missing, damaged or made for other keys."""
    import numpy as np

    try:
        with open(path, "rb") as f:
            head = json.loads(f.readline(4096))
            start = f.tell()
        n, dims = int(head["songs"]), int(head["dims"])
        if head.get("format") != FORMAT or head.get("key_version") != versions.KEY_VERSION or n < 1 or dims < 1:
            return None
        if Path(path).stat().st_size != start + n * 8 + n * dims:
            return None
        hashes = np.memmap(path, dtype="<i8", mode="r", offset=start, shape=(n,))
        vectors = np.memmap(path, dtype=np.int8, mode="r", offset=start + n * 8, shape=(n, dims))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return CrowdFile(Path(path), head, hashes, vectors)


def folder(data_dir: Path) -> Path:
    return Path(data_dir) / "crowd"


def current(data_dir: Path) -> Path | None:
    """The newest crowd file this server has, if any."""
    files = sorted(folder(data_dir).glob("crowd-*.bin"))
    return files[-1] if files else None


_lock = threading.Lock()
_cache: dict = {"key": None, "vectors": {}, "hashes_rev": None, "hashes": None}


def _song_hashes(snap):
    """(track ids, their key hashes) for the library, worked out once per library change."""
    import numpy as np

    with _lock:
        if _cache["hashes_rev"] == (id(snap), snap.songs_rev):
            return _cache["hashes"]
    ids, hashes = [], []
    for song in snap.songs:
        h = key_hash(song)
        if h is not None:
            ids.append(song.id)
            hashes.append(h)
    out = (ids, np.array(hashes, dtype=np.int64))
    with _lock:
        _cache["hashes_rev"], _cache["hashes"] = (id(snap), snap.songs_rev), out
    return out


def library_vectors(db_path: Path, data_dir: Path) -> dict[int, "object"]:
    """{track id: unit vector} for the library's songs the crowd file knows; {} without a file.
    Only these are kept: the file's other songs are never read into memory."""
    import numpy as np

    from . import catalog

    path = current(data_dir)
    if path is None:
        return {}
    snap = catalog.get(db_path)
    try:
        key = (str(path), path.stat().st_mtime_ns, snap.songs_rev, len(snap.songs))
    except OSError:
        return {}
    with _lock:
        if _cache["key"] == key:
            return _cache["vectors"]
    f = open_file(path)
    out: dict = {}
    if f is not None:
        ids, hashes = _song_hashes(snap)
        if len(ids):
            pos = np.searchsorted(f.hashes, hashes)
            pos[pos >= len(f.hashes)] = 0
            found = np.asarray(f.hashes[pos]) == hashes
            rows = np.asarray(f.vectors[pos[found]], dtype=np.float32)
            rows /= np.linalg.norm(rows, axis=1, keepdims=True) + 1e-9
            out = dict(zip((i for i, ok in zip(ids, found) if ok), rows))
    with _lock:
        _cache["key"], _cache["vectors"] = key, out
    return out


def nearest(vecs: dict, mine, candidates) -> dict[int, float]:
    """{candidate: -1..1}: how close each candidate sits to the songs of `mine` it's nearest to,
    among what people play (sound.nearest's rule, on these vectors)."""
    from . import sound

    return sound.nearest(vecs, mine, candidates)


def known(db_path: Path, data_dir: Path) -> tuple[int, int]:
    """(library songs the crowd file knows, all library songs)."""
    from . import catalog

    return len(library_vectors(db_path, data_dir)), len(catalog.get(db_path).songs)
