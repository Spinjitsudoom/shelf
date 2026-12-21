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


def _library_file(data_dir, songs, extra=3, dims=4):
    """A crowd file with `songs` ({(artist, title): vector}) plus a few songs nobody has."""
    (data_dir / "crowd").mkdir(parents=True, exist_ok=True)
    hashes, vecs = [], []
    for (artist, title), v in songs.items():
        hashes.append(crowd.key_hash({"title": title, "artist": artist}))
        vecs.append(v)
    for n in range(extra):
        hashes.append(1000 + n)
        vecs.append([1] * dims)
    p = data_dir / "crowd" / "crowd-20261220.bin"
    crowd.write(p, np.array(hashes, dtype=np.int64), np.array(vecs, dtype=np.int8), source="test")
    return p


def _ids(data_dir):
    import sqlite3
    with sqlite3.connect(data_dir / "library.db") as c:
        return dict(c.execute("SELECT title, id FROM tracks"))


def test_library_vectors_keep_only_library_songs(client, tmp_path):
    data = tmp_path / "data"
    _library_file(data, {("Band", "Opening"): [100, 0, 0, 0], ("Band", "Closer"): [0, 50, 50, 0]})
    vecs = crowd.library_vectors(data / "library.db", data)
    ids = _ids(data)
    assert set(vecs) == {ids["Opening"], ids["Closer"]}
    for v in vecs.values():
        assert abs(float(np.linalg.norm(v)) - 1) < 1e-5


def test_no_file_no_vectors(client, tmp_path):
    assert crowd.library_vectors(tmp_path / "data" / "library.db", tmp_path / "data") == {}
    assert crowd.current(tmp_path / "data") is None


def test_songs_without_a_key_get_nothing():
    assert crowd.key_hash({"title": "Intro", "artist": "Band"}) is None
    assert crowd.key_hash({"title": "Closer", "artist": ""}) is None
    assert crowd.key_hash({"title": "Closer", "artist": None}) is None


def test_nearest_prefers_the_close_song():
    def unit(*v):
        a = np.array(v, dtype=np.float32)
        return a / np.linalg.norm(a)
    vecs = {1: unit(1, 0, 0), 2: unit(0.9, 0.1, 0), 3: unit(0, 0, 1), 4: unit(0, 1, 0)}
    near = crowd.nearest(vecs, [1], [2, 3, 5])
    assert near[2] > near[3]
    assert 5 not in near
    assert crowd.nearest(vecs, [9], [2]) == {}


def test_known_counts(client, tmp_path):
    data = tmp_path / "data"
    _library_file(data, {("Band", "Opening"): [1, 0, 0, 0]})
    assert crowd.known(data / "library.db", data) == (1, 4)


class _Server:
    """A stand-in for the crowd-data release: latest.json and the files it names."""

    def __init__(self, tmp_path):
        self.files, self.calls, self.down = {}, [], False
        self.src = tmp_path / "release"
        self.src.mkdir()

    def publish(self, name, songs=2, key_version=None, sha=None):
        p = self.src / name
        crowd.write(p, np.arange(songs, dtype=np.int64), np.ones((songs, 2), dtype=np.int8), source="test")
        raw = p.read_bytes()
        self.files[name] = raw
        meta = {"name": name, "size": len(raw), "sha256": sha or hashlib.sha256(raw).hexdigest(),
                "key_version": versions.KEY_VERSION if key_version is None else key_version,
                "songs": songs, "source": "test"}
        self.files["crowd-latest.json"] = json.dumps(meta).encode()

    def fetch(self, url, dest=None):
        import urllib.error
        self.calls.append(url)
        if self.down:
            raise urllib.error.URLError("offline")
        raw = self.files[url.rsplit("/", 1)[-1]]
        if dest is None:
            return raw
        dest.write_bytes(raw)
        return None


def test_downloads_a_newer_file(tmp_path):
    srv = _Server(tmp_path)
    srv.publish("crowd-20261220.bin")
    data = tmp_path / "data"
    assert crowd.ensure(data, fetch=srv.fetch) == "updated"
    assert crowd.current(data).name == "crowd-20261220.bin"
    assert crowd.open_file(crowd.current(data)) is not None
    assert all(u.startswith(crowd.BASE_URL) for u in srv.calls)


def test_same_file_is_current(tmp_path):
    srv = _Server(tmp_path)
    srv.publish("crowd-20261220.bin")
    data = tmp_path / "data"
    crowd.ensure(data, fetch=srv.fetch)
    srv.calls.clear()
    assert crowd.ensure(data, fetch=srv.fetch) == "current"
    assert srv.calls == [crowd.BASE_URL + "crowd-latest.json"]


def test_bad_download_keeps_the_old_file(tmp_path):
    srv = _Server(tmp_path)
    srv.publish("crowd-20261220.bin")
    data = tmp_path / "data"
    crowd.ensure(data, fetch=srv.fetch)
    srv.publish("crowd-20270120.bin", sha="0" * 64)
    assert crowd.ensure(data, fetch=srv.fetch) == "failed"
    assert crowd.current(data).name == "crowd-20261220.bin"
    assert not list(crowd.folder(data).glob("*.part"))


def test_offline_keeps_what_is_there(tmp_path, caplog):
    srv = _Server(tmp_path)
    srv.publish("crowd-20261220.bin")
    data = tmp_path / "data"
    crowd.ensure(data, fetch=srv.fetch)
    srv.down = True
    caplog.clear()
    assert crowd.ensure(data, fetch=srv.fetch) == "failed"
    assert crowd.ensure(data, fetch=srv.fetch) == "failed"
    assert crowd.current(data).name == "crowd-20261220.bin"
    assert len([r for r in caplog.records if r.name == "shelf.crowd"]) == 1


def test_wrong_key_version_not_downloaded(tmp_path):
    srv = _Server(tmp_path)
    srv.publish("crowd-20261220.bin", key_version=99)
    data = tmp_path / "data"
    assert crowd.ensure(data, fetch=srv.fetch) == "current"
    assert crowd.current(data) is None


def test_a_name_that_leaves_the_folder_is_refused(tmp_path):
    srv = _Server(tmp_path)
    srv.publish("crowd-20261220.bin")
    meta = json.loads(srv.files["crowd-latest.json"])
    meta["name"] = "../library.db"
    srv.files["crowd-latest.json"] = json.dumps(meta).encode()
    data = tmp_path / "data"
    assert crowd.ensure(data, fetch=srv.fetch) == "failed"
    assert not (data / "library.db").exists()


def test_keeps_one_previous_file(tmp_path):
    srv = _Server(tmp_path)
    data = tmp_path / "data"
    for name in ("crowd-20261120.bin", "crowd-20261220.bin", "crowd-20270120.bin"):
        srv.publish(name)
        assert crowd.ensure(data, fetch=srv.fetch) == "updated"
    assert sorted(p.name for p in crowd.folder(data).glob("crowd-*.bin")) == ["crowd-20261220.bin", "crowd-20270120.bin"]


import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from conftest import make_track  # noqa: E402
from shelf.app import create_app  # noqa: E402
from shelf.config import Config  # noqa: E402


@pytest.fixture()
def crowd_client(tmp_path):
    """Three artists: Seed by Alpha, Close by Beta, Far by Gamma, otherwise alike."""
    root = tmp_path / "music"
    for title, artist in (("Seed", "Alpha"), ("Close", "Beta"), ("Far", "Gamma")):
        make_track(root / artist / "Album" / f"01 {title}.mp3", title=title, artist=artist, album="Album", track=1)
    data = tmp_path / "data"
    _library_file(data, {("Alpha", "Seed"): [100, 0, 0, 0], ("Beta", "Close"): [100, 5, 0, 0],
                         ("Gamma", "Far"): [0, 0, 100, 0]})
    cfg = Config(music_dirs=[root], data_dir=data, password="hunter2", online_lyrics=False, music_videos=False,
                 artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    with TestClient(app) as c:
        assert c.post("/api/login", json={"password": "hunter2"}).status_code == 200
        yield c, data


def _radio_titles(c, data):
    seed = _ids(data)["Seed"]
    return [t["title"] for t in c.get(f"/api/radio?track={seed}").json()["tracks"]]


def test_crowd_lifts_the_song_listeners_pair(crowd_client):
    c, data = crowd_client
    for _ in range(10):  # radio shuffles near-ties; the crowd's pair is never a near-tie
        titles = _radio_titles(c, data)
        assert titles.index("Close") < titles.index("Far")


def test_off_means_no_crowd_score(crowd_client, monkeypatch):
    c, data = crowd_client
    asked = []
    real = crowd.library_vectors
    monkeypatch.setattr(crowd, "library_vectors", lambda *a: asked.append(1) or real(*a))
    _radio_titles(c, data)
    assert asked
    assert c.patch("/api/admin/crowd", json={"enabled": False}).json()["enabled"] is False
    asked.clear()
    _radio_titles(c, data)
    assert not asked
    assert c.patch("/api/admin/crowd", json={"enabled": True}).json()["enabled"] is True


def test_admin_crowd_reports_known(crowd_client):
    c, _data = crowd_client
    r = c.get("/api/admin/crowd").json()
    assert r["enabled"] is True
    assert r["known"] == 3 and r["songs"] == 3
    assert r["file"]["name"] == "crowd-20261220.bin" and r["file"]["source"] == "test"


def test_admin_crowd_is_admin_only(crowd_client):
    c, _data = crowd_client
    c.post("/api/logout")
    assert c.get("/api/admin/crowd").status_code in (401, 403)
    assert c.patch("/api/admin/crowd", json={"enabled": False}).status_code in (401, 403)


def test_a_library_change_only_works_out_the_changed_songs(client, tmp_path, monkeypatch, library):
    data = tmp_path / "data"
    _library_file(data, {("Band", "Opening"): [100, 0, 0, 0], ("Band", "Closer"): [0, 50, 50, 0]})
    assert len(crowd.library_vectors(data / "library.db", data)) == 2
    calls = []
    real = crowd.key_hash
    monkeypatch.setattr(crowd, "key_hash", lambda row: calls.append(row["title"]) or real(row))
    make_track(library / "New" / "Album" / "01 Fresh.mp3", title="Fresh", artist="New", album="Album", track=1)
    client.app.state.scanner.run_once()
    crowd.library_vectors(data / "library.db", data)
    assert calls == ["Fresh"]


def test_servers_that_dont_check_for_updates_still_get_the_list(tmp_path, library, monkeypatch):
    """Docker installs turn update checks off (they update by pulling an image): the crowd list
    is its own switch, so they still get it."""
    import threading

    from shelf import app as app_module
    got = threading.Event()
    monkeypatch.setattr(app_module, "CROWD_FIRST_WAIT", 0)
    monkeypatch.setattr(crowd, "ensure", lambda data_dir, **kw: got.set() or "current")
    cfg = Config(music_dirs=[library], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False, check_updates=False)
    app = create_app(cfg, start_scanner=True)
    try:
        assert got.wait(10)
    finally:
        app.state.scanner.stop()
