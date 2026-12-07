"""Music moved to another folder is the same music: a scan that finds a song gone from one place
and the same file (size, title, artist, length) new in another moves the song, keeping its id,
so its plays, likes, resume points, playlists and measurements stay with it. Its album's plays,
and a cover found or kept for it, follow the album to its new folder. Owner (2026-12-07): moving
the music lost the playlists' songs, "also apparently the amount of plays also gets lost"."""

import shutil
import time

from shelf import coverfix
from shelf.db import session


def db(client):
    return session(client.app.state.cfg.db_path)


def tracks(client):
    with db(client) as conn:
        return {r["title"]: dict(r) for r in conn.execute("SELECT id, title, path, album_key, bpm FROM tracks")}


def scan(client):
    return client.app.state.scanner.run_once()


def test_a_moved_song_keeps_its_id_plays_likes_and_measurements(client, library):
    before = tracks(client)
    opening = before["Opening"]
    with db(client) as conn:
        conn.execute("UPDATE tracks SET bpm = 120 WHERE id = ?", (opening["id"],))
        conn.execute("INSERT INTO plays(track_id, album_key, played_at, user_id) VALUES(?, ?, ?, 1)",
                     (opening["id"], opening["album_key"], time.time()))
        conn.execute("INSERT INTO likes(user_id, track_id, liked_at) VALUES(1, ?, ?)", (opening["id"], time.time()))
        conn.execute("INSERT INTO resume_points(user_id, track_id, position, updated_at) VALUES(1, ?, 30, ?)",
                     (opening["id"], time.time()))
    (library / "Moved").mkdir()
    shutil.move(library / "Band", library / "Moved" / "Band")
    scan(client)
    after = tracks(client)
    assert {t: after[t]["id"] for t in after} == {t: before[t]["id"] for t in before}
    assert "Moved" in after["Opening"]["path"]
    assert after["Opening"]["bpm"] == 120
    with db(client) as conn:
        assert conn.execute("SELECT album_key FROM plays WHERE track_id = ?", (opening["id"],)).fetchone()[0] \
            == after["Opening"]["album_key"] != opening["album_key"]
        assert conn.execute("SELECT COUNT(*) FROM likes WHERE track_id = ?", (opening["id"],)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM resume_points WHERE track_id = ?", (opening["id"],)).fetchone()[0] == 1


def test_the_album_keeps_its_plays_and_its_cover(client, library):
    before = tracks(client)["Opening"]["album_key"]
    found = client.app.state.cfg.found_cover_dir
    found.mkdir(parents=True, exist_ok=True)
    coverfix.override_path(found, before).write_bytes(b"jpg")
    with db(client) as conn:
        conn.execute("INSERT INTO covers_kept(album_key, cover_src) VALUES(?, 'kept')", (before,))
    shutil.move(library / "Band", library / "Somewhere else")
    scan(client)
    now = tracks(client)["Opening"]["album_key"]
    assert now != before
    assert coverfix.override_path(found, now).read_bytes() == b"jpg"
    assert not coverfix.override_path(found, before).exists()
    with db(client) as conn:
        assert conn.execute("SELECT album_key FROM covers_kept").fetchall()[0][0] == now


def test_a_copy_elsewhere_is_a_new_song(client, library):
    """Both still there: the copy is its own song (nothing moved)."""
    before = tracks(client)
    shutil.copytree(library / "Band", library / "Copy")
    scan(client)
    with db(client) as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM tracks WHERE title = 'Opening' ORDER BY id")]
        original = conn.execute("SELECT path FROM tracks WHERE id = ?", (before["Opening"]["id"],)).fetchone()[0]
    assert len(ids) == 2 and before["Opening"]["id"] in ids
    assert original == before["Opening"]["path"]


def test_a_different_song_in_its_place_isnt_a_move(client, library):
    """A song deleted and another (different tags) added: no move."""
    from conftest import make_track
    before = tracks(client)
    (library / "Band" / "2001 - First" / "01 Opening.mp3").unlink()
    make_track(library / "Other" / "Album" / "01 Other.mp3", title="Other", artist="Someone", album="Album", track=1)
    scan(client)
    after = tracks(client)
    assert "Opening" not in after
    assert after["Other"]["id"] != before["Opening"]["id"]
