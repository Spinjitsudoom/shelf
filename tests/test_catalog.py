"""The library catalog (catalog.py): one compact copy of the songs in memory, shared by Home,
Mixes, Autoplay and the rest, kept current by reading only what changed (a change counter and
song stamps kept by triggers, db.py)."""

import pytest

from shelf.db import init_db, session


def _rev(conn):
    return tuple(conn.execute("SELECT songs, albums FROM library_rev").fetchone())


def _add(conn, key="k", path="/m/a.mp3"):
    conn.execute("INSERT INTO albums(key, title, artist, track_count, duration, added_at) VALUES(?, 'Album', 'Band', 1, 1, 0)"
                 " ON CONFLICT(key) DO NOTHING", (key,))
    conn.execute("INSERT INTO tracks(path, mtime, size, title, artist, album, album_key, added_at)"
                 " VALUES(?, 0, 1, 'Song', 'Band', 'Album', ?, 0)", (path, key))
    return conn.execute("SELECT id FROM tracks WHERE path = ?", (path,)).fetchone()[0]


@pytest.fixture()
def db(tmp_path):
    p = tmp_path / "library.db"
    init_db(p)
    return p


def test_a_new_or_changed_song_moves_the_counter_and_is_stamped(db):
    with session(db) as conn:
        before = _rev(conn)[0]
        tid = _add(conn)
        songs = _rev(conn)[0]
        assert songs > before
        assert conn.execute("SELECT rev FROM tracks WHERE id = ?", (tid,)).fetchone()[0] == songs
        conn.execute("UPDATE tracks SET bpm = 120 WHERE id = ?", (tid,))
        after = _rev(conn)[0]
        assert after > songs
        assert conn.execute("SELECT rev FROM tracks WHERE id = ?", (tid,)).fetchone()[0] == after


def test_measuring_flags_dont_move_the_counter(db):
    with session(db) as conn:
        tid = _add(conn)
        before = _rev(conn)
        conn.execute("UPDATE tracks SET fp_checked = 1, loud_checked = 1, cutoff_checked = 1, rhythm_checked = 1,"
                     " sound_checked = 1 WHERE id = ?", (tid,))
        assert _rev(conn) == before


def test_removing_a_song_moves_the_counter(db):
    with session(db) as conn:
        tid = _add(conn)
        before = _rev(conn)[0]
        conn.execute("DELETE FROM tracks WHERE id = ?", (tid,))
        assert _rev(conn)[0] > before


def test_an_album_upsert_with_the_same_values_doesnt_count(db):
    upsert = ("INSERT INTO albums (key, title, artist, track_count, duration, cover_src, added_at) VALUES (?, ?, ?, 1, 1, ?, 0)"
              " ON CONFLICT(key) DO UPDATE SET title = excluded.title, artist = excluded.artist,"
              " track_count = excluded.track_count, cover_src = excluded.cover_src")
    with session(db) as conn:
        conn.execute(upsert, ("k", "Album", "Band", "file:/a.jpg"))
        before = _rev(conn)[1]
        conn.execute(upsert, ("k", "Album", "Band", "file:/a.jpg"))
        assert _rev(conn)[1] == before
        for values in (("k", "Album 2", "Band", "file:/a.jpg"), ("k", "Album 2", "Other", "file:/a.jpg"),
                       ("k", "Album 2", "Other", "file:/b.jpg")):
            n = _rev(conn)[1]
            conn.execute(upsert, values)
            assert _rev(conn)[1] == n + 1


def test_the_counter_survives_another_start(db):
    with session(db) as conn:
        _add(conn)
        before = _rev(conn)
    init_db(db)
    with session(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM library_rev").fetchone()[0] == 1
        assert _rev(conn) == before
        _add(conn, path="/m/b.mp3")
        assert _rev(conn)[0] == before[0] + 1  # one trigger each, not two


# ---------- the catalog ----------

import json  # noqa: E402
import threading  # noqa: E402

from shelf import catalog  # noqa: E402
from shelf.app import TRACK_SELECT  # noqa: E402
from shelf.db import CATALOG_FIELDS  # noqa: E402

ALBUM_FIELDS = ("album_id", "album_title", "album_artist_name", "cover_src")


@pytest.fixture()
def cfg(client):
    catalog.forget()
    yield client.app.state.cfg
    catalog.forget()


def _rows(cfg):
    with session(cfg.db_path) as conn:
        return {r["id"]: r for r in conn.execute(TRACK_SELECT)}


def test_songs_match_the_database(cfg):
    snap = catalog.get(cfg.db_path)
    rows = _rows(cfg)
    assert [s["id"] for s in snap.songs] == sorted(rows)
    for s in snap.songs:
        r = rows[s["id"]]
        for f in [c for c in CATALOG_FIELDS if c != "sound"] + list(ALBUM_FIELDS):
            assert s[f] == r[f], f
        assert snap.by_id[s["id"]] is s


def test_a_song_has_only_what_it_carries(cfg):
    song = catalog.get(cfg.db_path).songs[0]
    for f in ("path", "extra", "fp_checked"):
        with pytest.raises(KeyError):
            song[f]
    assert "codec" in song.keys() and "path" not in song.keys()


def test_nothing_changed_reads_one_row(cfg, monkeypatch):
    first = catalog.get(cfg.db_path)
    said = []
    real = catalog.session

    def traced(path):
        cm = real(path)

        class Wrap:
            def __enter__(self):
                conn = cm.__enter__()
                conn.set_trace_callback(said.append)
                return conn

            def __exit__(self, *a):
                return cm.__exit__(*a)
        return Wrap()
    monkeypatch.setattr(catalog, "session", traced)
    assert catalog.get(cfg.db_path) is first
    assert len([s for s in said if s.lstrip().upper().startswith("SELECT")]) == 1
    assert "library_rev" in said[-1] or any("library_rev" in s for s in said)


def test_changes_removals_and_album_renames_arrive(cfg):
    snap = catalog.get(cfg.db_path)
    a, b = snap.songs[0]["id"], snap.songs[1]["id"]
    with session(cfg.db_path) as conn:
        conn.execute("UPDATE tracks SET title = 'Renamed' WHERE id = ?", (a,))
        conn.execute("DELETE FROM tracks WHERE id = ?", (b,))
        key = conn.execute("SELECT album_key FROM tracks WHERE id = ?", (a,)).fetchone()[0]
        conn.execute("UPDATE albums SET title = 'New Album Name' WHERE key = ?", (key,))
    now = catalog.get(cfg.db_path)
    assert now.by_id[a]["title"] == "Renamed"
    assert now.by_id[a]["album_title"] == "New Album Name"
    assert b not in now.by_id and b not in [s["id"] for s in now.songs]
    assert snap.by_id[a]["title"] != "Renamed"  # an old snapshot never changes under its reader


def test_a_change_while_loading_is_not_lost(cfg, monkeypatch):
    target = _rows(cfg)
    tid = min(target)
    real = catalog._load_songs
    done = []

    def change_midway(conn, *a, **k):
        if not done:
            done.append(1)
            with session(cfg.db_path) as other:  # someone else writes after the counter was read
                other.execute("UPDATE tracks SET title = 'Changed Meanwhile' WHERE id = ?", (tid,))
        return real(conn, *a, **k)
    monkeypatch.setattr(catalog, "_load_songs", change_midway)
    catalog.get(cfg.db_path)
    assert catalog.get(cfg.db_path).by_id[tid]["title"] == "Changed Meanwhile"


def test_a_restored_older_database_is_read_again_in_full(cfg):
    snap = catalog.get(cfg.db_path)
    tid = snap.songs[0]["id"]
    with session(cfg.db_path) as conn:
        conn.execute("DROP TRIGGER tracks_rev_update")
        conn.execute("UPDATE tracks SET title = 'From The Backup' WHERE id = ?", (tid,))
        conn.execute("UPDATE library_rev SET songs = 0")
    init_db(cfg.db_path)
    assert catalog.get(cfg.db_path).by_id[tid]["title"] == "From The Backup"


def test_people_asking_at_once_share_one_refresh(cfg, monkeypatch):
    catalog.get(cfg.db_path)
    with session(cfg.db_path) as conn:
        conn.execute("UPDATE tracks SET title = 'Again' WHERE id = (SELECT MIN(id) FROM tracks)")
    loads = []
    real = catalog._load_songs
    monkeypatch.setattr(catalog, "_load_songs", lambda *a, **k: loads.append(1) or real(*a, **k))
    got = []
    threads = [threading.Thread(target=lambda: got.append(catalog.get(cfg.db_path))) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(loads) == 1 and len({id(s) for s in got}) == 1


def test_sound_rows_come_from_the_matrix(cfg):
    ids = [s["id"] for s in catalog.get(cfg.db_path).songs]
    with session(cfg.db_path) as conn:
        conn.execute("UPDATE tracks SET sound = ? WHERE id = ?", (json.dumps([x / 7 for x in range(52)]), ids[0]))
    snap = catalog.get(cfg.db_path)
    assert list(snap.by_id[ids[0]]["sound"]) == [x / 7 for x in range(52)]
    assert snap.by_id[ids[1]]["sound"] is None
    assert snap.sound_ids == [ids[0]] and snap.sound_matrix.shape == (1, 52)


def test_a_restore_through_the_admin_page_shows_the_restored_songs(cfg, client):
    assert client.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200
    name = client.post("/api/admin/backups").json()["backups"][0]["name"]
    before = len(catalog.get(cfg.db_path).songs)
    with session(cfg.db_path) as conn:
        conn.execute("DELETE FROM tracks WHERE id = (SELECT MIN(id) FROM tracks)")
    assert len(catalog.get(cfg.db_path).songs) == before - 1
    assert client.post(f"/api/admin/backups/{name}/restore").status_code == 200
    assert len(catalog.get(cfg.db_path).songs) == before


def test_a_restore_drops_the_catalog_whatever_its_counter(cfg, tmp_path):
    """A backup brought in from another server can have a higher counter than this one's."""
    from shelf import backups
    b = backups.Backups(cfg.db_path, lambda: tmp_path / "copies")
    made = b.make()
    catalog.get(cfg.db_path)
    with session(cfg.db_path) as conn:
        conn.execute("UPDATE library_rev SET songs = 0, albums = 0")  # this server's history is shorter
    b.restore(made.name)
    assert str(cfg.db_path) not in catalog._current


# ---------- sound, energy and moods from catalog songs ----------

from shelf import moods, sound  # noqa: E402


def _measured(cfg, n=24):
    """Give the fixture's songs (and copies of them) sound measurements."""
    import random
    rng = random.Random(4)
    with session(cfg.db_path) as conn:
        base = conn.execute("SELECT * FROM tracks LIMIT 1").fetchone()
        for i in range(n):
            conn.execute("INSERT INTO tracks(path, mtime, size, title, artist, album, album_key, added_at, bpm, musical_key, sound, sound_checked)"
                         " VALUES(?, 0, 1, ?, ?, ?, ?, 0, ?, 'A minor', ?, 1)",
                         (f"/m/x{i}.mp3", f"S{i}", f"Artist {i % 5}", base["album"], base["album_key"], 90 + i,
                          json.dumps([rng.random() for _ in range(52)])))


def test_energy_and_moods_take_catalog_songs(cfg):
    _measured(cfg)
    songs = catalog.get(cfg.db_path).songs
    rows = list(_rows(cfg).values())
    assert sound.energy(songs) == sound.energy(rows)
    vs, vr = sound.vectors(songs), sound.vectors(rows)
    assert vs.keys() == vr.keys() and all((vs[i] == vr[i]).all() for i in vs)
    e = sound.energy(rows)
    assert moods.features(songs, e) == moods.features(rows, e)


def test_a_new_measurement_reaches_sounds_like(cfg):
    _measured(cfg)
    before = sound.library_vectors(cfg.db_path)
    tid = next(s["id"] for s in catalog.get(cfg.db_path).songs if s["sound"] is None)
    with session(cfg.db_path) as conn:
        conn.execute("UPDATE tracks SET sound = ?, sound_checked = 1 WHERE id = ?", (json.dumps([0.5] * 52), tid))
    after = sound.library_vectors(cfg.db_path)
    assert tid not in before and tid in after


def test_an_empty_library_has_nothing_to_offer(cfg, client):
    assert client.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200
    old = catalog.get(cfg.db_path).songs[0]["id"]
    with session(cfg.db_path) as conn:
        conn.execute("DELETE FROM tracks")
        conn.execute("DELETE FROM albums")
    home = client.get("/api/home")
    assert home.status_code == 200
    mixes = client.get("/api/mixes")
    assert mixes.status_code == 200 and all(m["trackCount"] == 0 for m in mixes.json()) or mixes.json() == []
    assert client.get("/api/radio", params={"artist": "Band"}).status_code == 404
    similar = client.get(f"/api/tracks/{old}/similar")
    assert similar.status_code in (200, 404) and (similar.status_code == 404 or similar.json() == [])


# ---------- final review fixes ----------

def test_triggers_follow_the_catalog_fields_on_an_existing_database(db, monkeypatch):
    """A field added to CATALOG_FIELDS later must stamp songs on databases made before."""
    from shelf import db as dbmod
    monkeypatch.setattr(dbmod, "CATALOG_FIELDS", (*dbmod.CATALOG_FIELDS, "cutoff"))
    init_db(db)
    with session(db) as conn:
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'tracks_rev_update'").fetchone()[0]
        assert "cutoff" in sql
        tid = _add(conn)
        before = _rev(conn)[0]
        conn.execute("UPDATE tracks SET cutoff = 16000 WHERE id = ?", (tid,))
        assert _rev(conn)[0] > before


def test_checking_which_songs_are_measured_doesnt_decode_them(cfg, monkeypatch):
    """vectors(), energy() and features() run several times a request: with nothing changed
    they mustn't build every song's numbers just to see whether it has any."""
    import numpy as np
    _measured(cfg)
    songs = catalog.get(cfg.db_path).songs
    sound.vectors(songs), sound.energy(songs)
    calls = []
    real = np.frombuffer
    monkeypatch.setattr(np, "frombuffer", lambda *a, **k: calls.append(1) or real(*a, **k))
    sound.vectors(songs), sound.energy(songs)  # both cached
    assert calls == []
