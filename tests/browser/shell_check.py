"""Opening Shelf again asks the server only for index.html, not for each of its files (headless Chromium).

The owner asked for optimizations (2026-12-05). Each open asked the server about all ~50 of the
app's files to see if they'd changed: instant at home, a wait over the internet. index.html now
names them under v/<build>/ (shell.py), kept by the browser for good. This counts what reaches
the server on a second open, and checks the app still opens with the server gone (the service
worker keeps the fingerprinted files).

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/shell_check.py -s

It starts its own Shelf on a free port with a temporary data folder and a two-song generated
library (never real music folders), drives headless Chromium with --mute-audio, and stops both at
the end. Skipped when chromium-browser isn't installed.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from harness import CHROMIUM, Browser, Server

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")


class Counted(Server):
    """Shelf, with a list of the paths each request asked for."""

    def wrap(self, app):
        self.asked: list[str] = []

        async def counted(scope, receive, send):
            if scope["type"] == "http":
                self.asked.append(scope["path"])
            await app(scope, receive, send)

        return counted


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-shell-"))
    server = browser = None
    try:
        server = Counted(root)
        token = server.login()
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
        yield server, b
    finally:
        if browser:
            browser.close()
        if server and not server.server.should_exit:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def opened(b):
    b.wait("the app", lambda: b.eval("!!document.getElementById('app') && !document.getElementById('app').hidden"))
    b.wait("the modules", lambda: b.eval("!!document.querySelector('#lib-list, .lib-list, [data-nav=home]')"))


def test_the_app_comes_from_fingerprinted_addresses(shelf):
    server, b = shelf
    b.send("Page.navigate", {"url": server.base + "/"}, session=b.page)
    opened(b)
    scripts = b.eval("performance.getEntriesByType('resource').map((e) => new URL(e.name).pathname).filter((p) => p.endsWith('.js'))")
    assert scripts, "no scripts loaded"
    assert all(p.startswith("/v/") for p in scripts), [p for p in scripts if not p.startswith("/v/")]
    assert len({p.split("/")[2] for p in scripts}) == 1, "one fingerprint for all"
    # The service worker takes over and keeps the shell.
    b.wait("the service worker", lambda: b.eval("navigator.serviceWorker.ready.then((r) => !!r.active)"))
    b.wait("its copies", lambda: b.eval(
        "caches.keys().then((k) => Promise.all(k.map((n) => caches.open(n).then((c) => c.keys())))).then((l) => l.flat()"
        ".some((r) => /\\/v\\/[0-9a-f]+\\/js\\/main\\.js$/.test(r.url)))"))


def test_opening_again_asks_only_for_the_page(shelf):
    server, b = shelf
    b.send("Page.navigate", {"url": server.base + "/"}, session=b.page)
    opened(b)
    server.asked.clear()
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)
    b.send("Page.navigate", {"url": server.base + "/"}, session=b.page)
    opened(b)
    b.pump(1.0)
    files = [p for p in server.asked if p.startswith("/v/") or p.endswith((".js", ".css", ".woff2"))]
    assert files == [], f"asked the server again for {files}"
    assert "/" in server.asked  # index.html, checked each time


def test_it_opens_with_the_server_gone(shelf):
    server, b = shelf
    server.stop()
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)
    b.send("Page.navigate", {"url": server.base + "/"}, session=b.page)
    # main.js runs from the kept copies and says the server can't be reached (it writes that itself).
    b.wait("the app, from the service worker", lambda: b.eval(
        "document.readyState === 'complete' && document.body.innerText.includes('reach the server')"))
    assert b.eval("performance.getEntriesByType('resource').some((e) => /\\/v\\/[0-9a-f]+\\/js\\/main\\.js$/.test(e.name))")
    assert not [c for c in b.console if "Failed to load module" in c], b.console[-10:]
