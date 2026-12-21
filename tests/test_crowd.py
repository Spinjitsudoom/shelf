import hashlib
import json

import numpy as np

from shelf import crowd, versions


def _blake(artist, title):
    return int.from_bytes(hashlib.blake2b(f"{artist}\x1f{title}".encode(), digest_size=8).digest(), "little", signed=True)


def test_key_hash_matches_the_trainer():
    a = crowd.key_hash({"title": "Toxic - 2004 Remaster", "artist": "Britney Spears"})
    b = crowd.key_hash({"title": "Toxic", "artist": "Britney Spears", "album": "In the Zone"})
    k = versions.info({"title": "Toxic", "artist": "Britney Spears", "album": ""}).key
    assert a == b == _blake(*k)


def test_round_trip(tmp_path):
    p = tmp_path / "crowd-20261220.bin"
    hashes = np.array([30, -5, 7], dtype=np.int64)
    vecs = np.array([[3, 3], [-5, -5], [7, 7]], dtype=np.int8)
    crowd.write(p, hashes, vecs, source="test")
    f = crowd.open_file(p)
    assert f.header["songs"] == 3 and f.header["dims"] == 2 and f.header["key_version"] == versions.KEY_VERSION
    assert f.hashes.tolist() == [-5, 7, 30]
    assert f.vectors.tolist() == [[-5, -5], [7, 7], [3, 3]]


def test_other_key_version_is_ignored(tmp_path):
    p = tmp_path / "crowd-20261220.bin"
    crowd.write(p, np.array([1], dtype=np.int64), np.array([[1]], dtype=np.int8), source="test")
    raw = p.read_bytes()
    head, rest = raw.split(b"\n", 1)
    h = json.loads(head)
    h["key_version"] = 99
    p.write_bytes(json.dumps(h).encode() + b"\n" + rest)
    assert crowd.open_file(p) is None


def test_missing_or_broken_file_is_none(tmp_path):
    assert crowd.open_file(tmp_path / "nope.bin") is None
    bad = tmp_path / "crowd-bad.bin"
    bad.write_bytes(b"not json\n1234")
    assert crowd.open_file(bad) is None
    short = tmp_path / "crowd-short.bin"
    crowd.write(short, np.array([1, 2], dtype=np.int64), np.array([[1], [2]], dtype=np.int8), source="test")
    short.write_bytes(short.read_bytes()[:-3])
    assert crowd.open_file(short) is None
