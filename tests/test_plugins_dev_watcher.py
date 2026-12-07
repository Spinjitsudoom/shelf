"""The developer-mode watcher (it reloads plugins-dev when edited) stops once Shelf's database is
gone, instead of failing every 3 s for ever (it did after each test's folder was deleted)."""

import shutil
import threading
import time

from shelf.app import create_app
from shelf.config import Config


def test_the_watcher_stops_when_the_database_is_gone(tmp_path):
    before = {t for t in threading.enumerate() if t.name == "plugins-dev"}
    cfg = Config(music_dirs=[], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    create_app(cfg, start_scanner=False)
    mine = [t for t in threading.enumerate() if t.name == "plugins-dev" and t not in before]
    assert len(mine) == 1 and mine[0].is_alive()
    shutil.rmtree(tmp_path / "data")
    mine[0].join(timeout=8)
    assert not mine[0].is_alive()
