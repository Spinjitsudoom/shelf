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
import time
from pathlib import Path

from . import versions

log = logging.getLogger("shelf.crowd")

FORMAT = 1


def key_hash(row) -> int | None:
    """The song's key as the crowd file stores it, or None for a song with nothing to tell it
    by (a generic title like "Intro")."""
    k = versions.info(row).key
    if k[0] == "#":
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
