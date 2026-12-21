"""Train the crowd picks list and write it as a crowd file plus crowd-latest.json.

usage: train.py <train.npz> <out_dir> --date YYYYMMDD --source TEXT [--dims 64] [--previous crowd-latest.json]

<train.npz> comes from build.py. A held-out test runs first: 5,000 listeners with 20+ songs
each have one song hidden, the model is trained without it, and we count how often it's among
the 50 songs closest to their others, using the int8 numbers exactly as servers get them. With
--previous (the published crowd-latest.json), a list that scores lower is not written.
"""
import argparse
import hashlib
import json
import os
import sys
import time

import numpy as np
import scipy.sparse as sp
from implicit.als import AlternatingLeastSquares
from implicit.nearest_neighbours import bm25_weight

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"))
from shelf import crowd, versions  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("train")
ap.add_argument("out_dir")
ap.add_argument("--date", required=True)
ap.add_argument("--source", required=True)
ap.add_argument("--dims", type=int, default=64)
ap.add_argument("--previous")
a = ap.parse_args()

d = np.load(a.train)
vocab = d["vocab"]
n_u, n_s = int(d["users"].max()) + 1, len(vocab)
m = sp.csr_matrix((np.log1p(d["plays"]).astype(np.float32), (d["users"], d["songs"])), shape=(n_u, n_s))
print(f"{n_u:,} listeners x {n_s:,} songs, {m.nnz:,} pairs", flush=True)


def fit(matrix):
    model = AlternatingLeastSquares(factors=a.dims, regularization=0.05, iterations=15, random_state=7)
    model.fit(bm25_weight(matrix, K1=100, B=0.8).tocsr().astype(np.float32), show_progress=False)
    f = model.item_factors
    return f.to_numpy() if hasattr(f, "to_numpy") else f


def quantise(v):
    v = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    return np.clip(np.round(v * 127), -127, 127).astype(np.int8)


# Held-out test
rng = np.random.default_rng(7)
test = rng.choice(np.nonzero(np.diff(m.indptr) >= 20)[0], 5000, replace=False)
train = m.tolil(copy=True)
hidden = {}
for u in test:
    row = m.indices[m.indptr[u]:m.indptr[u + 1]]
    hidden[u] = int(rng.choice(row))
    train[u, hidden[u]] = 0
train = train.tocsr()
train.eliminate_zeros()
t0 = time.time()
q = quantise(fit(train)).astype(np.float32)
hits = 0
for u, h in hidden.items():
    have = train.indices[train.indptr[u]:train.indptr[u + 1]]
    scores = q @ q[have].sum(axis=0)
    scores[have] = -1e9
    hits += h in set(np.argpartition(-scores, 50)[:50].tolist())
score = round(100 * hits / len(hidden), 2)
print(f"held-out: hidden song in the top 50 for {score}% of listeners ({time.time()-t0:.0f}s)", flush=True)
if a.previous and os.path.exists(a.previous):
    before = json.load(open(a.previous)).get("test_top50")
    if before is not None and score < before:
        sys.exit(f"Not written: {score}% is below the published list's {before}%")

vectors = quantise(fit(m))
os.makedirs(a.out_dir, exist_ok=True)
name = f"crowd-{a.date}.bin"
path = os.path.join(a.out_dir, name)
crowd.write(path, vocab, vectors, source=a.source)
assert crowd.open_file(path) is not None
h = hashlib.sha256()
with open(path, "rb") as f:
    while chunk := f.read(1 << 20):
        h.update(chunk)
meta = {"name": name, "size": os.path.getsize(path), "sha256": h.hexdigest(), "key_version": versions.KEY_VERSION,
        "songs": int(n_s), "dims": a.dims, "source": a.source, "test_top50": score, "listeners": int(n_u)}
with open(os.path.join(a.out_dir, "crowd-latest.json"), "w") as f:
    json.dump(meta, f, indent=1)
print(f"wrote {path} ({meta['size'] / 1e6:.0f} MB)")
