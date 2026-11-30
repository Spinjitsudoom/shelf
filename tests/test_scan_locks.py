"""A scan must not keep the database locked for long: on a network share, reading a batch of
songs' tags can take a minute, and nothing else could write meanwhile (installing a plugin,
saving a setting, a like) — they failed with "database is locked"."""

import sqlite3

from shelf import scanner
from shelf.config import Config
from shelf.db import init_db


def test_others_can_write_while_a_scan_reads_tags(tmp_path, library, monkeypatch):
    cfg = Config(music_dirs=[library], data_dir=tmp_path / "data", password="x", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    cfg.data_dir.mkdir(parents=True)
    init_db(cfg.db_path)
    real = scanner.read_tags
    blocked = []

    def slow_tags(path):
        # Someone else writes while the scan is busy reading a file (as a slow share would make it).
        other = sqlite3.connect(cfg.db_path, timeout=0.2)
        try:
            other.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('probe', ?)", (str(path),))
            other.commit()
        except sqlite3.OperationalError as e:
            blocked.append(str(e))
        finally:
            other.close()
        return real(path)

    monkeypatch.setattr(scanner, "read_tags", slow_tags)
    monkeypatch.setattr(scanner, "HOLD_WRITES", 0)  # save after every song here, so the probe always gets in
    result = scanner.scan(cfg)
    assert result.added == 4
    assert blocked == []


def test_others_can_write_while_a_scan_looks_for_album_covers(tmp_path, library, monkeypatch):
    """After the songs, the scan looks in every album's folder for a cover image: slow on a share too."""
    from shelf import covers
    cfg = Config(music_dirs=[library], data_dir=tmp_path / "data", password="x", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    cfg.data_dir.mkdir(parents=True)
    init_db(cfg.db_path)
    real = covers.find_folder_image
    blocked = []

    def slow_find(folder):
        other = sqlite3.connect(cfg.db_path, timeout=0.2)
        try:
            other.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('probe', ?)", (str(folder),))
            other.commit()
        except sqlite3.OperationalError as e:
            blocked.append(str(e))
        finally:
            other.close()
        return real(folder)

    monkeypatch.setattr(covers, "find_folder_image", slow_find)
    scanner.scan(cfg)
    assert blocked == []
    with sqlite3.connect(cfg.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM albums").fetchone()[0] == 2
