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
