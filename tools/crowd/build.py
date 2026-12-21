"""Keep the pairs of the top songs, at most PER_USER of each listener's most played.

usage: build.py <pairs_dir> <vocab.npz> <top_songs> <out.npz>

Writes song index (into the kept vocabulary, sorted by hash), listener index and plays, and
the vocabulary's hashes and listener counts.
"""
import glob
import sys
import time

import numpy as np

pairs_dir, vocab_path, top, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
PER_USER = 500
v = np.load(vocab_path)
s_all, c_all = v["songs"], v["listeners"]
keep = np.argsort(-c_all, kind="stable")[:top]
vocab = np.sort(s_all[keep])
vocab_listeners = c_all[np.searchsorted(s_all, vocab)]
print(f"vocabulary: {len(vocab):,} songs, >= {vocab_listeners.min()} listeners", flush=True)

U, S, P = [], [], []
user_ids = {}
t0 = time.time()
for n, f in enumerate(sorted(glob.glob(f"{pairs_dir}/pairs-*.npz"))):
    d = np.load(f)
    u, s, p = d["users"], d["songs"], d["plays"]
    pos = np.searchsorted(vocab, s)
    pos[pos >= len(vocab)] = 0
    ok = vocab[pos] == s
    u, si, p = u[ok], pos[ok].astype(np.int32), p[ok]
    # per listener, the PER_USER most played: sort by user, then plays descending
    order = np.lexsort((-p, u))
    u, si, p = u[order], si[order], p[order]
    starts = np.r_[0, np.nonzero(u[1:] != u[:-1])[0] + 1]
    rank = np.arange(len(u)) - np.repeat(starts, np.diff(np.r_[starts, len(u)]))
    k = rank < PER_USER
    U.append(u[k]); S.append(si[k]); P.append(p[k].astype(np.int32))
    print(f"  {n+1} chunks, {sum(len(x) for x in S):,} pairs kept, {time.time()-t0:.0f}s", flush=True)
u = np.concatenate(U); del U
uniq, ui = np.unique(u, return_inverse=True); del u
np.savez(out, users=ui.astype(np.int32), songs=np.concatenate(S), plays=np.concatenate(P),
         vocab=vocab, vocab_listeners=vocab_listeners, lb_users=uniq)
print(f"{len(uniq):,} listeners, done in {time.time()-t0:.0f}s")
