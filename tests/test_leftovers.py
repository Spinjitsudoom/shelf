"""The AI DJ was taken out in 2.1.7: what it left on a server goes too."""
import sqlite3

from shelf import leftovers
from shelf.db import connect, init_db, set_meta


def test_the_djs_downloads_are_removed_and_nothing_else(tmp_path):
    for name in ("tts", "tts-chatterbox", "llm", "dj-voice"):
        (tmp_path / name / "venv").mkdir(parents=True)
        (tmp_path / name / "venv" / "model.bin").write_bytes(b"x" * 10)
    (tmp_path / "crowd").mkdir()
    (tmp_path / "library.db").write_bytes(b"")
    leftovers.remove_dj_downloads(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["crowd", "library.db"]
    leftovers.remove_dj_downloads(tmp_path)  # nothing left to remove: no error


def test_the_djs_settings_and_feedback_are_dropped(tmp_path):
    db = tmp_path / "library.db"
    init_db(db)
    with connect(db) as conn:
        conn.execute("CREATE TABLE dj_feedback (id INTEGER PRIMARY KEY, user_id INTEGER, kind TEXT, at REAL)")
        set_meta(conn, "dj_enabled", "1")
        set_meta(conn, "dj_voice", "af_heart")
        set_meta(conn, "djx", "keep")  # not one of the DJ's: no underscore
        conn.execute("INSERT INTO artist_cache(key, kind, fetched_at, data) VALUES('kiss', 'dj_notes', 1, '[]')")
        conn.execute("INSERT INTO artist_cache(key, kind, fetched_at, data) VALUES('kiss', 'wiki', 1, '{}')")
    init_db(db)
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'dj_feedback'").fetchone() is None
    assert [r[0] for r in conn.execute("SELECT key FROM meta WHERE key LIKE 'dj%'")] == ["djx"]
    assert [r[0] for r in conn.execute("SELECT kind FROM artist_cache")] == ["wiki"]
