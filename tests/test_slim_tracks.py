"""Reading every song cheaply: fingerprints (~2 KB a song, 63 MB of a 36,000-song library's 141 MB
songs table) live in their own table, and the library's numbers come from a small index. The
owner's server read the whole songs table six times per Admin refresh, every 15 s."""

import sqlite3

from shelf import fingerprint as fpm
from shelf.db import init_db, session


def _old_library(path):
    """A database from before: fingerprints inside the songs table."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE tracks (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, mtime REAL NOT NULL,
            size INTEGER NOT NULL, title TEXT NOT NULL, artist TEXT NOT NULL, album_artist TEXT,
            album TEXT NOT NULL, album_key TEXT NOT NULL, track_no INTEGER, disc_no INTEGER, year INTEGER,
            genre TEXT, duration REAL NOT NULL DEFAULT 0, codec TEXT, mime TEXT, bitrate INTEGER,
            sample_rate INTEGER, bits INTEGER, lufs REAL, peak REAL, loud_checked INTEGER NOT NULL DEFAULT 0,
            has_art INTEGER NOT NULL DEFAULT 0, added_at REAL NOT NULL,
            fp BLOB, fp_checked INTEGER NOT NULL DEFAULT 0);
    """)
    for i in range(1, 4):
        conn.execute("INSERT INTO tracks (id, path, mtime, size, title, artist, album, album_key, added_at, fp, fp_checked)"
                     " VALUES (?, ?, 0, 0, 't', 'a', 'b', 'k', 0, ?, 1)", (i, f"/m/{i}.mp3", b"x" * 2000 if i < 3 else None))
    conn.commit()
    conn.close()


def test_fingerprints_move_out_of_the_songs_table(tmp_path):
    db = tmp_path / "library.db"
    _old_library(db)
    init_db(db)
    init_db(db)  # and again, as every start does
    with session(db) as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(tracks)")}
        assert "fp" not in cols
        moved = conn.execute("SELECT track_id, LENGTH(fp) FROM fingerprints ORDER BY track_id").fetchall()
        assert [tuple(r) for r in moved] == [(1, 2000), (2, 2000)]
        assert conn.execute("SELECT COUNT(*) FROM tracks WHERE fp_checked = 1").fetchone()[0] == 3
        conn.execute("DELETE FROM tracks WHERE id = 1")
        assert conn.execute("SELECT COUNT(*) FROM fingerprints").fetchone()[0] == 1  # goes with its song


def test_a_changed_song_s_old_fingerprint_is_not_used(tmp_path):
    db = tmp_path / "library.db"
    _old_library(db)
    init_db(db)
    with session(db) as conn:
        conn.execute("UPDATE tracks SET fp_checked = 0 WHERE id = 2")  # the scanner saw new audio
        seen = []
        real = fpm.groups
        fpm.groups = lambda fps, durations: seen.append(sorted(fps)) or []
        try:
            fpm.refresh_groups(conn)
        finally:
            fpm.groups = real
    assert seen == [[1]]


def test_library_numbers_come_from_the_small_index(client):
    with session(client.app.state.cfg.db_path) as conn:
        from shelf.app import LIBRARY_NUMBERS
        plan = " ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + LIBRARY_NUMBERS, (0, 0)))
    assert "COVERING INDEX" in plan
    assert client.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200
    lib = client.get("/api/admin/overview").json()["library"]
    assert lib["tracks"] == 4 and lib["duration"] > 0 and lib["bytes"] > 0
    assert client.get("/api/library").json()["tracks"] == 4


def test_one_maths_thread_unless_told_otherwise(monkeypatch):
    import shelf
    monkeypatch.delenv("OPENBLAS_NUM_THREADS", raising=False)
    monkeypatch.setenv("OMP_NUM_THREADS", "3")
    monkeypatch.delenv("MKL_NUM_THREADS", raising=False)
    shelf.one_maths_thread()
    import os
    assert (os.environ["OPENBLAS_NUM_THREADS"], os.environ["OMP_NUM_THREADS"], os.environ["MKL_NUM_THREADS"]) == ("1", "3", "1")


def test_mixes_count_measured_songs_from_the_small_index(client):
    from shelf import sound
    with session(client.app.state.cfg.db_path) as conn:
        plan = " ".join(r[3] for r in conn.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*), COALESCE(SUM(sound_checked = ?), 0) / 500 FROM tracks", (sound.version(),)))
    assert "COVERING INDEX" in plan
