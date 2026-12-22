"""Home's B2 layout in a real browser: Shelf Radio's dial tunes between Your station and genre and
decade stations, On your shelf stands albums face out on a plank, and "Because you played" shows a
feature and reasons.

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
    # Every song here is 80s Rock: Your station, then the one genre and the one decade.
    assert b.eval("[...document.querySelectorAll('.dial-station')].map((e) => e.textContent)") == ["Your station", "Rock"]
    assert b.eval("document.querySelector('[data-dial]').getAttribute('aria-valuetext')") == "Your station"
    assert b.eval("document.querySelectorAll('.shelf-face').length") == 4  # covers only, no spines
    b.wait("Because you played", lambda: b.eval("!!document.querySelector('.home-played')"))
    assert "Iron Album" in b.eval("document.querySelector('.home-played .section-title').textContent")
    # Recently played and Most played are on the shelf now; Recently added is New on the shelf.
    titles = b.eval("[...document.querySelectorAll('.section-title')].map((h) => h.textContent)")
    assert "Recently played" not in titles and "Most played" not in titles and "New on the shelf" in titles
    shot(b, "home-wide.png")
    assert b.eval("window.__errors") == []


RADIO_CALLS = """(() => { window.__radio = 0; const f = window.fetch;
  window.fetch = (u, ...a) => { if (String(u).includes('api/radio')) window.__radio++; return f(u, ...a); }; })()"""


def tuned(b):
    return b.eval("document.querySelector('.radio-title').textContent")


def test_resting_on_a_station_plays_its_radio(shelf):
    server, b = shelf
    size(b, 1280, 900)
    go(b, server, "?debug#/")
    b.wait("the dial", lambda: b.eval("!!document.querySelector('[data-dial]')"))
    assert b.eval("window.shelfDebug.player.current") is None  # opening Home plays nothing
    b.eval(RADIO_CALLS)
    b.eval("document.querySelector('[data-dial]').__same = true")  # gone if Home is drawn again
    b.eval("document.querySelector('[data-dial]').focus()")
    b.eval("document.querySelector('[data-dial]').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}))")
    b.wait("Rock Radio playing", lambda: b.eval("window.shelfDebug.player.context?.label === 'Rock Radio'"))
    # The station's songs are in; the title says whether they play (a headless browser may not
    # let a song start without a real click).
    b.wait("the title", lambda: tuned(b) == ("Tuned to Rock" if b.eval("window.shelfDebug.player.playing") else "Paused on Rock"))
    assert b.eval("window.__radio") == 1
    # The station's song started without Home being drawn again: the dial is the one that was turned.
    assert b.eval("document.querySelector('[data-dial]').__same === true")
    assert b.eval("document.querySelector('.radio-now').textContent").startswith("Now playing")
    assert b.eval("document.querySelector('.home-radio [data-action=\"toggle\"]') !== null")
    # Turning away and straight back doesn't start it again.
    for key in ("ArrowLeft", "ArrowRight"):
        b.eval(f"document.querySelector('[data-dial]').dispatchEvent(new KeyboardEvent('keydown', {{key: '{key}', bubbles: true}}))")
    time.sleep(1.5)
    playing = b.eval("window.shelfDebug.player.playing")  # the test songs are two-second tones
    assert b.eval("window.__radio") == 1 and tuned(b) == ("Tuned to Rock" if playing else "Paused on Rock")
    b.eval("document.querySelector('audio')?.pause()")
    assert b.eval("window.__errors") == []


def test_band_switch_keeps_each_bands_place(shelf):
    server, b = shelf
    size(b, 1280, 900)
    go(b, server, "#/")  # remembered from the last check: Rock
    b.wait("the dial", lambda: b.eval("!!document.querySelector('[data-dial]')"))
    assert b.eval("document.querySelector('[data-dial]').getAttribute('aria-valuetext')") == "Rock"
    b.eval("document.querySelector('[data-band=decades]').click()")
    assert b.eval("[...document.querySelectorAll('.dial-station')].map((e) => e.textContent)") == ["Your station", "80s"]
    assert b.eval("document.querySelector('[data-dial]').getAttribute('aria-valuetext')") == "Your station"
    b.eval("document.querySelector('[data-band=genres]').click()")
    assert b.eval("document.querySelector('[data-dial]').getAttribute('aria-valuetext')") == "Rock"
    assert b.eval("window.__errors") == []


def test_vertical_wheel_scrolls_the_page_not_the_dial(shelf):
    server, b = shelf
    size(b, 1280, 900)
    go(b, server, "#/")
    b.wait("the dial", lambda: b.eval("!!document.querySelector('[data-dial]')"))
    before = b.eval("document.querySelector('[data-dial]').getAttribute('aria-valuetext')")
    b.eval("document.querySelector('[data-dial]').dispatchEvent(new WheelEvent('wheel', {deltaY: 300, bubbles: true, cancelable: true}))")
    time.sleep(0.4)
    assert b.eval("document.querySelector('[data-dial]').getAttribute('aria-valuetext')") == before
    b.eval("document.querySelector('[data-dial]').dispatchEvent(new WheelEvent('wheel', {deltaY: -300, shiftKey: true, bubbles: true, cancelable: true}))")
    b.wait("Shift+wheel turns it", lambda: b.eval("document.querySelector('[data-dial]').getAttribute('aria-valuetext')") != before)
    assert b.eval("window.__errors") == []


def test_phone_width_fits_the_dial(shelf):
    server, b = shelf
    size(b, 390, 1600, mobile=True)
    go(b, server, "#/")
    b.wait("the dial", lambda: b.eval("!!document.querySelector('[data-dial]')"))
    assert b.eval("document.scrollingElement.scrollWidth") <= 390
    assert b.eval("document.querySelector('.radio-bands').getBoundingClientRect().right") <= 390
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


def test_a_played_artists_page_opens(shelf):
    # Its "Last played" line used a helper Home B2 took away: the page said "ago is not defined".
    server, b = shelf
    size(b, 1280, 900)
    go(b, server, "#/artist/Iron")
    b.wait("the artist page", lambda: b.eval("!!document.querySelector('#artist-hero') || !!document.querySelector('.view h2')"))
    assert "Last played" in b.eval("document.querySelector('.view').textContent")
    assert b.eval("window.__errors") == []
