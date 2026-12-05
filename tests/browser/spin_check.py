"""The disc on Now Playing when the device asks for less motion (headless Chromium).

The owner's report (2026-12-05): at work, in the browser and the desktop app, the CD and the
record never turned, with Spinning disc on. Windows with Animation effects off asks pages for less
motion, and the stylesheet then stopped the disc whatever the setting said. Display now has
"Spin anyway" on such a device. Here Chromium is told to ask for less motion.

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/spin_check.py -s

It starts its own Shelf on a free port with a temporary data folder and a two-song generated
library (never real music folders), drives headless Chromium with --mute-audio, and stops both at
the end. Skipped when chromium-browser isn't installed.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from harness import CHROMIUM, Browser, Server

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")

# A deck as Now Playing draws it, to read what the stylesheet does with the disc.
DECK = """(() => {
  document.getElementById("test-deck")?.remove();
  document.body.insertAdjacentHTML("beforeend",
    '<div class="deck" id="test-deck" data-playing="true"><div class="disc"><div class="disc-face"></div></div></div>');
})()"""
FACE = "getComputedStyle(document.querySelector('#test-deck .disc-face'))"


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-spin-"))
    server = browser = None
    try:
        server = Server(root)
        token = server.login()
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
        yield server, b
    finally:
        if browser:
            browser.close()
        if server:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def open_settings(shelf, less_motion: bool, **saved):
    server, b = shelf
    b.send("Emulation.setEmulatedMedia",
           {"features": [{"name": "prefers-reduced-motion", "value": "reduce" if less_motion else "no-preference"}]},
           session=b.page)
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)
    b.wait("a blank page", lambda: b.eval("location.href === 'about:blank' && document.readyState === 'complete'"))
    b.send("Page.navigate", {"url": server.base + "/#/settings"}, session=b.page)
    b.wait("the page", lambda: b.eval("document.readyState === 'complete'"))
    b.eval(f"localStorage.setItem('shelf.settings', {json.dumps(json.dumps(saved))})")
    b.send("Page.reload", {}, session=b.page)  # read again, with these settings
    b.wait("the reload", lambda: b.eval("document.readyState === 'complete'"))
    b.wait("the app", lambda: b.eval("!!document.getElementById('app') && !document.getElementById('app').hidden"))
    b.wait("Settings", lambda: b.eval("!!document.querySelector('[data-setting=spinDisc]')"))
    b.eval(DECK)
    return b


def spin(b):
    return b.eval(f"[{FACE}.animationName, {FACE}.animationDuration, {FACE}.animationPlayState, {FACE}.animationIterationCount].join(' ')")


def test_less_motion_keeps_the_disc_still_until_spin_anyway(shelf):
    b = open_settings(shelf, less_motion=True)
    assert b.eval("matchMedia('(prefers-reduced-motion: reduce)').matches")
    assert b.eval("!!document.querySelector('[data-setting=spinAnyway]')"), "no Spin anyway row"
    assert spin(b).startswith("none"), spin(b)

    b.eval("document.querySelector('[data-setting=spinAnyway]').click()")
    b.wait("the switch", lambda: b.eval("document.body.classList.contains('spin-anyway')"))
    assert spin(b) == "spin 7s running infinite", spin(b)
    b.eval("document.querySelector('#test-deck').dataset.playing = 'false'")
    assert spin(b) == "spin 7s paused infinite", "it turns while paused"
    b.eval("document.querySelector('#test-deck').dataset.playing = 'true'")
    b.eval("document.body.classList.add('vinyl')")
    assert spin(b) == "spin 1.8s running infinite", "a record turns at 33⅓"
    b.eval("document.body.classList.remove('vinyl')")
    assert b.eval("JSON.parse(localStorage.getItem('shelf.settings')).spinAnyway") is True


def test_spinning_disc_off_still_wins(shelf):
    b = open_settings(shelf, less_motion=True, spinAnyway=True, spinDisc=False)
    assert spin(b).startswith("none"), spin(b)


def test_without_less_motion_nothing_changes(shelf):
    b = open_settings(shelf, less_motion=False)
    assert not b.eval("!!document.querySelector('[data-setting=spinAnyway]')"), "the row shows when it isn't needed"
    assert spin(b) == "spin 7s running infinite", spin(b)
