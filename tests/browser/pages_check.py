"""A page that's still loading when another one opens must not draw over it (headless Chromium).

The owner's report: on Settings (or any page but Home), Shelf now and then showed Home while the
address still said Settings. Home redraws by itself (a new song, the connection coming back) and
waits on the server first; opening another page meanwhile drew that page, then Home over it.
Here the server holds Home back on request, so the race happens every time.

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/pages_check.py -s

It starts its own Shelf on a free port with a temporary data folder and a two-song generated
library (never real music folders), drives headless Chromium with --mute-audio, and stops both at
the end. Skipped when chromium-browser isn't installed.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import time
from pathlib import Path

import pytest

from harness import CHROMIUM, Browser, Server

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")

SLOW = 1.5  # seconds Home is held back while `slow_home` is on


class SlowHome:
    """Holds GET /api/home back while `on` (the server working out Home on a busy machine)."""

    def __init__(self, app):
        self.app = app
        self.on = False

    async def __call__(self, scope, receive, send):
        if self.on and scope["type"] == "http" and scope["path"] == "/api/home":
            await asyncio.sleep(SLOW)
        await self.app(scope, receive, send)


class Slowable(Server):
    def wrap(self, app):
        self.slow = SlowHome(app)
        return self.slow


RENDERED = """addEventListener("shelf:rendered", (e) => { window.__rendered = e.detail.key; });"""


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-pages-"))
    server = browser = None
    try:
        server = Slowable(root)
        token = server.login()
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": RENDERED}, session=b.page)
        yield server, b
    finally:
        if browser:
            browser.close()
        if server:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def open_at(shelf, hash):
    server, b = shelf
    server.slow.on = False
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)
    b.wait("a blank page", lambda: b.eval("location.href === 'about:blank' && document.readyState === 'complete'"))
    b.send("Page.navigate", {"url": server.base + "/" + hash}, session=b.page)
    b.wait("the app", lambda: b.eval("!document.getElementById('app').hidden"))
    b.wait(f"{hash} drawn", lambda: b.eval(f"window.__rendered === {json.dumps(hash)}"))
    return b


def go(b, hash):
    b.eval(f"location.hash = {json.dumps(hash)}")
    b.wait(f"{hash} drawn", lambda: b.eval(f"window.__rendered === {json.dumps(hash)}"))


def title(b):
    return b.eval("document.querySelector('#view h1')?.textContent ?? ''")


def test_home_still_loading_does_not_cover_settings(shelf):
    server, _ = shelf
    b = open_at(shelf, "#/settings")
    assert title(b) == "Settings"
    server.slow.on = True
    b.eval("location.hash = '#/'")  # Home starts loading (held back)
    b.pump(0.3)
    go(b, "#/settings")             # and Settings opens before it arrives
    b.pump(SLOW + 1)                # Home's answer comes in
    assert b.eval("location.hash") == "#/settings"
    assert title(b) == "Settings", "Home drew over Settings"
    assert b.eval("window.__rendered") == "#/settings"


def test_home_redraw_does_not_take_the_songs_of_the_page_after(shelf):
    """Home clears the songs a click plays from; arriving late, it mustn't clear the album's."""
    server, _ = shelf
    b = open_at(shelf, "#/album/1")
    go(b, "#/")
    server.slow.on = True
    b.eval("dispatchEvent(new HashChangeEvent('hashchange'))")  # Home redraws (as it does for a new song)
    b.pump(0.3)
    go(b, "#/album/1")
    b.pump(SLOW + 1)
    assert b.eval("document.querySelector('#view .album-page') !== null"), "Home drew over the album"
    assert b.eval("import(new URL('views.js', document.querySelector('script[type=module]').src).href).then(({ ctx }) => ctx.tracks.length)") == 2
    assert b.eval("document.querySelector('#view .sticky-head') !== null"), "the album's bar went"
    assert b.eval("document.querySelectorAll('#view .sticky-head').length") == 1


def test_pages_draw_normally(shelf):
    server, _ = shelf
    b = open_at(shelf, "#/")
    assert title(b) == "Home"
    for h, t in (("#/settings", "Settings"), ("#/albums", "Albums"), ("#/", "Home")):
        go(b, h)
        assert title(b) == t, (h, title(b))
    server.slow.on = True
    started = time.monotonic()
    go(b, "#/settings")
    b.eval("location.hash = '#/'")
    b.wait("Home drawn when it's the last page opened", lambda: title(b) == "Home", SLOW + 5)
    assert time.monotonic() - started >= SLOW - 0.2


def test_leaving_an_album_then_opening_settings(shelf):
    """Leaving an album page morphs its cover back into the grid, which draws a frame later: a
    page opened before then (Settings) must stay, not be replaced by the grid."""
    b = open_at(shelf, "#/albums")
    go(b, "#/album/1")
    b.eval("location.hash = '#/albums'; setTimeout(() => { location.hash = '#/settings'; }, 0), true")
    b.wait("Settings drawn", lambda: b.eval("window.__rendered") == "#/settings")
    b.pump(1.5)
    assert b.eval("location.hash") == "#/settings"
    assert title(b) == "Settings", title(b)
