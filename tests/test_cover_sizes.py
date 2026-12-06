"""Covers' sizes at their source, for Library health's "small cover" list, kept in the database:
the first health check after each start used to read all of a library's covers again (272 s for
3,058 albums on the owner's server, the songs' own art read from drives a copy was keeping busy)."""

import os

from PIL import Image

from shelf import covers, scanner
from shelf.db import init_db, session


def _db(tmp_path):
    p = tmp_path / "library.db"
    init_db(p)
    return p


def _picture(path, size):
    Image.new("RGB", size, (200, 30, 30)).save(path)
    return f"file:{path}"


def test_a_size_is_read_once_and_kept(tmp_path, monkeypatch):
    p = _db(tmp_path)
    src = _picture(tmp_path / "cover.jpg", (300, 200))
    with session(p) as conn:
        assert covers.size_of(conn, src) == (300, 200)
    monkeypatch.setattr(covers, "source_size", lambda s: (_ for _ in ()).throw(AssertionError("read again")))
    with session(p) as conn:  # another start: the size comes from the database
        assert covers.size_of(conn, src) == (300, 200)


def test_a_changed_picture_is_measured_again(tmp_path):
    p = _db(tmp_path)
    path = tmp_path / "cover.jpg"
    src = _picture(path, (300, 300))
    with session(p) as conn:
        covers.size_of(conn, src)
    _picture(path, (1200, 1200))
    os.utime(path, (1, 1))
    with session(p) as conn:
        assert covers.size_of(conn, src) == (1200, 1200)


def test_a_missing_or_broken_picture_has_no_size(tmp_path):
    p = _db(tmp_path)
    (tmp_path / "broken.jpg").write_bytes(b"not a picture")
    with session(p) as conn:
        assert covers.size_of(conn, f"file:{tmp_path / 'gone.jpg'}") is None
        assert covers.size_of(conn, f"file:{tmp_path / 'broken.jpg'}") is None


def test_a_scan_measures_the_covers(client):
    cfg = client.app.state.cfg  # the client fixture has scanned once
    with session(cfg.db_path) as conn:
        srcs = {r[0] for r in conn.execute("SELECT cover_src FROM albums WHERE cover_src IS NOT NULL")}
        kept = {r[0] for r in conn.execute("SELECT src FROM cover_sizes")}
    assert srcs and srcs <= kept
    assert scanner.measure_cover_sizes(cfg) == 0  # nothing left to do
