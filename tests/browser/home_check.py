"""Home's B2 layout in a real browser: Shelf Radio's dial plays a song's radio, On your shelf
stands albums face out on a plank, and "Because you played" shows a feature and reasons.

Run: uv run pytest tests/browser/home_check.py. Set SHELF_SHOTS=<folder> to keep screenshots."""

from __future__ import annotations

import asyncio
import base64
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path

import pytest
from mutagen.easyid3 import EasyID3

from browse_check import ERRORS, go
from harness import CHROMIUM, Browser, Server

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")

ARTISTS = ["Iron", "Steel", "Lead", "Copper", "Tin", "Zinc", "Nickel"]


class HomeServer(Server):
    def wrap(self, app):
        # Mixes that take a while to make, as on a big library: /api/mixes answers 3 s late.
        self.slow_mixes = threading.Event()

        async def slow(scope, receive, send):
            if scope["type"] == "http" and scope["path"] == "/api/mixes" and self.slow_mixes.is_set():
                await asyncio.sleep(3)
            await app(scope, receive, send)
        return slow

    def prepare(self):
        music = self.cfg.music_dirs[0]
        base = music / "Band" / "2001 - First" / "01 Opening.mp3"
        for artist in ARTISTS:
            for n in range(1, 4):
                p = music / artist / f"{artist} Album" / f"{n:02d} {artist} {n}.mp3"
                p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(base, p)
                tags = EasyID3(p)
                tags.update({"title": f"{artist} {n}", "artist": artist, "album": f"{artist} Album",
                             "tracknumber": str(n), "genre": "Rock", "date": "1985"})
                tags.save()
        self.app.state.scanner.run_once()


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-home-"))
    server = browser = None
    try:
        server = HomeServer(root)
        token = server.login()
        import sqlite3
        now = time.time()
        # Iron most (the "Because you played" seed), then a few others: enough for a shelf.
        plays = [("Iron 1", 900), ("Iron 2", 800), ("Iron 3", 700), ("Steel 1", 600), ("Steel 2", 500),
                 ("Lead 1", 400), ("Lead 2", 300), ("Copper 1", 200), ("Copper 2", 100)]
        with sqlite3.connect(server.cfg.db_path) as c:
            for title, ago in plays:
                c.execute("INSERT INTO plays(track_id, album_key, played_at, user_id) "
                          "SELECT id, album_key, ?, 1 FROM tracks WHERE title = ?", (now - ago, title))
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": ERRORS}, session=b.page)
        yield server, b
    finally:
        if browser:
            browser.close()
        if server:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def size(b, width, height, mobile=False):
    b.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                  "mobile": mobile}, session=b.page)


def shot(b, name):
    where = os.environ.get("SHELF_SHOTS")
    if where:
        data = b.send("Page.captureScreenshot", {"captureBeyondViewport": True, "format": "png"}, session=b.page)["data"]
        Path(where, name).write_bytes(base64.b64decode(data))


def test_home_has_radio_shelf_and_picks(shelf):
    server, b = shelf
    size(b, 1280, 1800)
    go(b, server, "#/")
    b.wait("Home", lambda: b.eval("!!document.querySelector('.home-radio')"))
    assert b.eval("document.querySelectorAll('.dial-song').length") == 4  # one per artist played
    assert b.eval("document.querySelector('.dial-song.on').textContent") == "Copper 2"
    assert b.eval("document.querySelectorAll('.shelf-face').length") == 4  # covers only, no spines
    b.wait("Because you played", lambda: b.eval("!!document.querySelector('.home-played')"))
    assert "Iron Album" in b.eval("document.querySelector('.home-played .section-title').textContent")
    # Recently played and Most played are on the shelf now; Recently added is New on the shelf.
    titles = b.eval("[...document.querySelectorAll('.section-title')].map((h) => h.textContent)")
    assert "Recently played" not in titles and "Most played" not in titles and "New on the shelf" in titles
    shot(b, "home-wide.png")
    assert b.eval("window.__errors") == []


def test_dial_song_plays_its_radio(shelf):
    server, b = shelf
    size(b, 1280, 900)
    go(b, server, "#/")
    b.wait("the dial", lambda: b.eval("document.querySelectorAll('.dial-song').length === 4"))
    b.eval("document.querySelectorAll('.dial-song')[2].click()")
    b.wait("radio playing", lambda: b.eval("document.querySelector('.dial-song.on') === document.querySelectorAll('.dial-song')[2]"
                                           " && document.getElementById('player').dataset.empty === 'false'"))
    b.eval("document.querySelector('audio')?.pause()")
    assert b.eval("window.__errors") == []


def test_phone_width_shows_three_dial_songs(shelf):
    server, b = shelf
    size(b, 390, 1600, mobile=True)
    go(b, server, "#/")
    b.wait("the dial", lambda: b.eval("document.querySelectorAll('.dial-song').length >= 3"))
    shown = b.eval("[...document.querySelectorAll('.dial-song')].filter((d) => getComputedStyle(d).display !== 'none').length")
    assert shown == 3
    shot(b, "home-phone.png")
    assert b.eval("window.__errors") == []


def test_home_shows_before_the_mixes_are_made(shelf):
    # On the owner's server the mixes took 37 s to make, and Home waited for them.
    server, b = shelf
    size(b, 1280, 900)
    server.slow_mixes.set()
    try:
        go(b, server, "#/")
        b.wait("Home", lambda: b.eval("!!document.querySelector('.home-radio')"), seconds=2.5)
        assert b.eval("!!document.querySelector('[data-made] .mix-waiting')")
        b.wait("the mixes", lambda: b.eval("!document.querySelector('.mix-waiting')"
                                           " && document.querySelectorAll('[data-made] .mix-card').length > 0"), seconds=10)
    finally:
        server.slow_mixes.clear()
    assert b.eval("window.__errors") == []
