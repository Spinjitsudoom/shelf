"""How many distinct listeners each song has, over all pair chunks.

usage: vocab.py <pairs_dir> <out.npz>
"""
import glob
import sys
import time

import numpy as np

pairs_dir, out = sys.argv[1:]
songs = np.zeros(0, dtype=np.int64)
counts = np.zeros(0, dtype=np.int64)
pend_s, pend_c = [], []
t0 = time.time()


def merge():
    global songs, counts, pend_s, pend_c
    s = np.concatenate([songs, *pend_s])
    c = np.concatenate([counts, *pend_c])
    songs, inv = np.unique(s, return_inverse=True)
    counts = np.bincount(inv, weights=c).astype(np.int64)
    pend_s, pend_c = [], []


files = sorted(glob.glob(f"{pairs_dir}/pairs-*.npz"))
for n, f in enumerate(files):
    s = np.load(f)["songs"]
    u, c = np.unique(s, return_counts=True)  # pairs are distinct per chunk: listeners per song
    pend_s.append(u)
    pend_c.append(c)
    if len(pend_s) == 6:
        merge()
        print(f"  {n+1}/{len(files)} chunks, {len(songs):,} songs so far, {time.time()-t0:.0f}s", flush=True)
merge()
np.savez(out, songs=songs, listeners=counts)
for k in (1, 5, 10, 20, 50, 100, 500):
    print(f"songs with >= {k:>3} listeners: {int((counts >= k).sum()):>11,}")
