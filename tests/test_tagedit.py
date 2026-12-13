"""Tag edits from Admin (tagedit.py): album saves and artist renames are written into the files,
the library follows at once, and songs and albums keep their history (plays, stars, shares,
found covers, follows, measurements)."""

import threading
import time

import pytest

from conftest import make_track
from shelf import credits, tags, tagedit, tagwrite
from shelf.db import session


def db(client):
    return session(client.app.state.cfg.db_path)


def job(client):
    return tagedit.TagJob(client.app.state.cfg, client.app.state.scanner.hold)


def run(client, kind, edits, rename=None):
    j = job(client)
    assert j.start(kind, edits, 1, rename=rename)
    j.wait(60)
    assert not j.state["running"]
    return j.state


def album(client, title):
    with db(client) as conn:
        return dict(conn.execute("SELECT * FROM albums WHERE title = ?", (title,)).fetchone())


def song(client, title):
    with db(client) as conn:
        return dict(conn.execute("SELECT * FROM tracks WHERE title = ?", (title,)).fetchone())


def test_album_rename_keeps_id_and_history(client):
    a = album(client, "First")
    opening = song(client, "Opening")
    with db(client) as conn:
        conn.execute("UPDATE tracks SET bpm = 120 WHERE id = ?", (opening["id"],))
        conn.execute("INSERT INTO plays(track_id, album_key, played_at, user_id) VALUES(?, ?, ?, 1)",
                     (opening["id"], a["key"], time.time()))
        conn.execute("INSERT INTO stars(user_id, kind, ref, at) VALUES(1, 'album', ?, 0)", (a["key"],))
        conn.execute("INSERT INTO shares(token, user_id, kind, item_id, created_at) VALUES('tok', 1, 'album', ?, 0)", (a["id"],))
        edits = tagedit.album_edits(conn, a["id"], {"album": "Firsts"}, {})
    assert len(edits) == 2
    state = run(client, "album", edits)
    assert state["failed"] == []
    b = album(client, "Firsts")
    assert b["id"] == a["id"] and b["added_at"] == a["added_at"] and b["key"] != a["key"]
    with db(client) as conn:
        assert conn.execute("SELECT album_key FROM plays").fetchone()[0] == b["key"]
        assert conn.execute("SELECT ref FROM stars WHERE kind = 'album'").fetchone()[0] == b["key"]
        assert conn.execute("SELECT COUNT(*) FROM albums WHERE title = 'First'").fetchone()[0] == 0
    assert song(client, "Opening")["bpm"] == 120
    assert tags.read_tags(opening["path"]).album == "Firsts"


def test_partial_failure_splits(client, monkeypatch):
    a = album(client, "First")
    closer = song(client, "Closer")
    real = tagwrite.write_tags

    def flaky(path, changes):
        if str(path) == closer["path"]:
            raise tagwrite.TagWriteError("In use: try again in a moment")
        return real(path, changes)

    monkeypatch.setattr(tagedit, "write_tags", flaky)
    with db(client) as conn:
        conn.execute("INSERT INTO stars(user_id, kind, ref, at) VALUES(1, 'album', ?, 0)", (a["key"],))
        edits = tagedit.album_edits(conn, a["id"], {"album": "Firsts"}, {})
    state = run(client, "album", edits)
    assert state["failed"] == [{"path": closer["path"], "title": "Closer", "reason": "In use: try again in a moment"}]
    assert song(client, "Closer")["album_key"] == a["key"]
    assert song(client, "Opening")["album_key"] != a["key"]
    assert album(client, "First")["id"] == a["id"]
    with db(client) as conn:
        assert conn.execute("SELECT ref FROM stars WHERE kind = 'album'").fetchone()[0] == a["key"]


def test_song_fields_only_changed_written(client):
    a = album(client, "First")
    opening, closer = song(client, "Opening"), song(client, "Closer")
    with db(client) as conn:
        edits = tagedit.album_edits(conn, a["id"], {}, {opening["id"]: {"title": "Opener", "artist": "Band"}})
    assert [(e.track_id, e.changes) for e in edits] == [(opening["id"], {"title": "Opener"})]
    run(client, "album", edits)
    assert song(client, "Closer")["mtime"] == closer["mtime"]
    with db(client) as conn:
        rows = [tuple(r) for r in conn.execute("SELECT user_id, path, field, old, new FROM tag_edits")]
    assert rows == [(1, opening["path"], "title", "Opening", "Opener")]


def test_album_genre_fills_songs(client):
    a = album(client, "First")
    opening = song(client, "Opening")
    with db(client) as conn:
        edits = tagedit.album_edits(conn, a["id"], {"genre": "Rock"}, {opening["id"]: {"genre": "Blues"}})
    run(client, "album", edits)
    assert song(client, "Opening")["genre"] == "Blues"
    assert song(client, "Closer")["genre"] == "Rock"


def test_nothing_changed_gives_no_edits(client):
    a = album(client, "First")
    with db(client) as conn:
        assert tagedit.album_edits(conn, a["id"], {"album": "First"}, {}) == []


def test_replace_name(client):
    with db(client) as conn:
        conn.execute("INSERT INTO tracks(path, mtime, size, title, artist, album, album_key, added_at) "
                     "VALUES('/x/1', 0, 0, 't', 'Jay-Z', 'a', 'k', 0), ('/x/2', 0, 0, 't', 'Linkin park', 'a', 'k', 0)")
        credits.refresh(conn)
    assert credits.replace_name("Linkin park & Jay-Z", "Linkin park", "Linkin Park") == "Linkin Park & Jay-Z"
    assert credits.replace_name("Jay-Z feat. Linkin park", "linkin park", "Linkin Park") == "Jay-Z feat. Linkin Park"
    assert credits.replace_name("Earth, Wind & Fire", "Earth, Wind & Fire", "EWF") == "EWF"
    assert credits.replace_name("Simon & Garfunkel", "Simon", "S") == "Simon & Garfunkel"


def test_rename_merges(client, library):
    make_track(library / "Linkin park" / "Meteora" / "01 Faint.mp3", title="Faint", artist="Linkin park",
               album="Meteora", track=1)
    make_track(library / "Linkin Park" / "Hybrid" / "01 Papercut.mp3", title="Papercut", artist="Linkin Park",
               album="Hybrid", track=1)
    client.app.state.scanner.run_once()
    with db(client) as conn:
        conn.execute("INSERT INTO stars(user_id, kind, ref, at) VALUES(1, 'artist', 'linkin park', 0)")
        preview = tagedit.rename_preview(conn, "Linkin park", "LP")
        edits = tagedit.rename_edits(conn, "Linkin park", "LP")
    # both spellings are the one artist to Shelf
    assert preview == {"songs": 2, "albums": 2, "merges": 0}
    run(client, "rename", edits, rename=("Linkin park", "LP"))
    assert {song(client, t)["artist"] for t in ("Faint", "Papercut")} == {"LP"}
    with db(client) as conn:
        assert [r[0] for r in conn.execute("SELECT ref FROM stars WHERE kind = 'artist'")] == ["lp"]
        assert tagedit.rename_preview(conn, "Band", "LP")["merges"] == 2


def test_waits_for_scan(client):
    a = album(client, "First")
    with db(client) as conn:
        edits = tagedit.album_edits(conn, a["id"], {"year": 1990}, {})
    released = threading.Event()

    def hold_scan():
        with client.app.state.scanner.hold():
            time.sleep(0.3)
            released.set()

    t = threading.Thread(target=hold_scan)
    t.start()
    time.sleep(0.05)
    j = job(client)
    j.start("album", edits, 1)
    time.sleep(0.1)
    assert song(client, "Opening")["year"] != 1990  # still waiting
    j.wait(30)
    t.join()
    assert released.is_set() and song(client, "Opening")["year"] == 1990


def test_a_cover_only_save_says_when_a_scan_held_it_up(client):
    import contextlib

    @contextlib.contextmanager
    def busy():
        raise TimeoutError("A library scan is still running")
        yield

    j = tagedit.TagJob(client.app.state.cfg, busy)
    a = album(client, "Second")
    with db(client) as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM tracks WHERE album_key = (SELECT key FROM albums WHERE id = ?)",
                                          (a["id"],))]
    j.start("album", [], 1, cover=tagedit.CoverEdit(ids, ids, b"jpeg"))
    j.wait(30)
    assert [f["reason"] for f in j.state["failed"]] == [tagedit.BUSY]
