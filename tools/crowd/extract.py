"""Pass over ListenBrainz listen dumps: who played which song, for every song.

usage: extract.py <out_dir> <dump.tar.zst>...

A song is crowd.key_hash (Shelf's song key: main artist, base title, as an 8-byte hash), so
any Shelf server can find its own songs by computing the same key. Writes chunk files
pairs-NNN.npz with sorted, distinct (listener, song) pairs and how many times each was played.
"""
import io
import os
import sys
import tarfile
import time
from array import array
from functools import lru_cache

import numpy as np
import orjson
import zstandard

out_dir, *dumps = sys.argv[1:]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"))
from shelf import crowd  # noqa: E402  (Shelf's own song keys, so servers find the same songs)
os.makedirs(out_dir, exist_ok=True)

CHUNK = 60_000_000


@lru_cache(maxsize=4_000_000)
def song_of(artist, title):
    return crowd.key_hash({"title": title, "artist": artist, "album": ""})


users, songs = array("q"), array("q")
n_chunk = 0
total = kept = 0
t0 = time.time()


def flush():
    global users, songs, n_chunk
    if not users:
        return
    u = np.frombuffer(users, dtype=np.int64)
    s = np.frombuffer(songs, dtype=np.int64)
    order = np.lexsort((s, u))
    u, s = u[order], s[order]
    new = np.empty(len(u), dtype=bool)
    new[0] = True
    new[1:] = (u[1:] != u[:-1]) | (s[1:] != s[:-1])
    starts = np.nonzero(new)[0]
    counts = np.diff(np.append(starts, len(u))).astype(np.int32)
    np.savez(os.path.join(out_dir, f"pairs-{n_chunk:03d}.npz"), users=u[starts], songs=s[starts], plays=counts)
    print(f"  chunk {n_chunk}: {len(u):,} listens -> {len(starts):,} pairs", flush=True)
    n_chunk += 1
    users, songs = array("q"), array("q")


for path in dumps:
    with open(path, "rb") as fh:
        stream = zstandard.ZstdDecompressor().stream_reader(fh, read_size=1 << 20)
        with tarfile.open(fileobj=stream, mode="r|") as tar:
            for m in tar:
                if not m.name.endswith(".listens"):
                    continue
                for line in io.BufferedReader(tar.extractfile(m), buffer_size=1 << 20):
                    total += 1
                    try:
                        d = orjson.loads(line)
                        tm = d["track_metadata"]
                        h = song_of(tm.get("artist_name") or "", tm.get("track_name") or "")
                    except Exception:
                        continue
                    if h is None:
                        continue
                    users.append(d["user_id"])
                    songs.append(h)
                    kept += 1
                    if len(users) >= CHUNK:
                        flush()
                    if total % 100_000_000 == 0:
                        print(f"  {total:,} listens read, {time.time()-t0:.0f}s", flush=True)
    print(f"done {path.rsplit('/', 1)[-1]}: {total:,} read", flush=True)
flush()
print(f"total {total:,} listens, {kept:,} kept, {n_chunk} chunks, {time.time()-t0:.0f}s")
