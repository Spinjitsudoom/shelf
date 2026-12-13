"""A cover replaced at the same path (a new cover.jpg from the tag editor) gets a new version,
so its URL changes and browsers and apps don't keep the old picture; kept across restarts."""

import hashlib

from shelf import covers
from shelf.db import init_db, session


def test_versions_change_with_each_bump_and_survive_a_restart(tmp_path):
    db = tmp_path / "shelf.db"
    init_db(db)
    src = "file:/music/Band/First/cover.jpg"
    with session(db) as conn:
        covers.load_revs(conn)
        assert covers.version(None) is None
        first = covers.version(src)
        assert first == hashlib.sha1(src.encode()).hexdigest()[:10]  # existing URLs stay as they are
        covers.bump(conn, src)
        second = covers.version(src)
        covers.bump(conn, src)
        third = covers.version(src)
        conn.commit()
    assert len({first, second, third}) == 3
    covers._revs.clear()  # a restart
    with session(db) as conn:
        covers.load_revs(conn)
    assert covers.version(src) == third
    assert covers.version("file:/elsewhere.jpg") == hashlib.sha1(b"file:/elsewhere.jpg").hexdigest()[:10]
