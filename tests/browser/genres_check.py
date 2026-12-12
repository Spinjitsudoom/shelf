"""Genre picks in a real browser (headless Chromium): the picker offered once at first sign-in
(Done saves, Skip counts as asked), Settings → Your genres saving as you tap, and Home's
"Because you like" row.

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/genres_check.py -s

It starts its own Shelf on a free port with a temporary data folder and copies of the harness's
tone tagged with genres (never real music folders), drives headless Chromium with --mute-audio,
and stops both at the end. Skipped when chromium-browser isn't installed.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import urllib.request
from pathlib import Path

import pytest
from mutagen.easyid3 import EasyID3

from harness import CHROMIUM, Browser, Server
from console_check import PAD_STUB

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")

ERRORS = """window.__errors = [];
addEventListener("error", (e) => { window.__errors.push(String(e.message)); });
addEventListener("unhandledrejection", (e) => { window.__errors.push(String(e.reason)); });"""


class GenreServer(Server):
    """The harness's Shelf plus 24 Heavy Metal songs (four albums) and 21 Country ones."""

    def prepare(self):
        music = Path(self.cfg.music_dirs[0])
        base = music / "Band" / "2001 - First" / "01 Opening.mp3"
        for genre, artists in {"Heavy Metal": ["Iron", "Steel", "Lead", "Chrome"], "Country": ["Dusty", "Prairie", "Creek"]}.items():
            for artist in artists:
                for n in range(1, 7 if genre == "Heavy Metal" else 8):
                    p = music / artist / f"{artist} Album" / f"{n:02d} {artist} {n}.mp3"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(base, p)
                    tags = EasyID3(p)
                    tags.update({"title": f"{artist} {n}", "artist": artist, "album": f"{artist} Album",
                                 "tracknumber": str(n), "genre": genre})
                    tags.save()
        self.app.state.scanner.run_once()


def request(server, method, path, token, body=None):
    req = urllib.request.Request(server.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Cookie": f"shelf_session={token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"null")


def sign_in(server, name):
    req = urllib.request.Request(server.base + "/api/login", method="POST", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"username": name, "password": f"{name}-pass"}).encode())
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())["token"]


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-genres-"))
    server = browser = None
    try:
        server = GenreServer(root)
        admin = server.login()
        request(server, "POST", "/api/me/genres/asked", admin)  # the admin's own first run isn't under test
        browser = b = Browser(root / "chromium")
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": ERRORS}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": PAD_STUB}, session=b.page)  # a stand-in controller
        b.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False},
               session=b.page)
        yield server, b, admin
    finally:
        if browser:
            browser.close()
        if server:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def as_person(server, b, admin, name):
    """A new person, signed in in the browser."""
    request(server, "POST", "/api/users", admin, {"username": name, "password": f"{name}-pass"})
    token = sign_in(server, name)
    b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
    return token


def go(b, server, hash):
    """A whole new load of the app at `hash`."""
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)
    b.wait("a blank page", lambda: b.eval("location.href === 'about:blank' && document.readyState === 'complete'"))
    b.send("Page.navigate", {"url": f"{server.base}/{hash}"}, session=b.page)
    b.wait("the app", lambda: b.eval("document.readyState === 'complete' && !document.getElementById('app').hidden"))


def chip(genre):
    return f"document.querySelector('.genre-chip[data-genre=\"{genre}\"]')"


def picks(server, token):
    data = request(server, "GET", "/api/me/genres", token)
    got = {u["genre"]: u["pick"] for u in data["umbrellas"] if u["pick"]}
    got |= {n["genre"]: n["pick"] for u in data["umbrellas"] for n in u["narrower"] if n["pick"]}
    return got, data["asked"]


def test_first_run_asks_once(shelf):
    server, b, admin = shelf
    token = as_person(server, b, admin, "ana")
    go(b, server, "#/")
    b.wait("the picker", lambda: b.eval("!!document.querySelector('dialog[open].genres-first')"))
    assert "What do you like?" in b.eval("document.querySelector('dialog[open]').innerText")
    b.eval(f"{chip('metal')}.click(), {chip('metal')}.click(), true")  # Less
    assert b.eval(f"{chip('metal')}.dataset.pick") == "-1"
    b.eval("document.querySelector('dialog[open] button[value=ok]').click(), true")
    b.wait("closed", lambda: b.eval("!document.querySelector('dialog[open]')"))
    b.wait("saved", lambda: picks(server, token) == ({"metal": -1}, True))
    go(b, server, "#/")
    b.pump(1.5)
    assert not b.eval("!!document.querySelector('dialog.genres-first')")
    assert b.eval("window.__errors") == []


def test_skip_counts_as_asked(shelf):
    server, b, admin = shelf
    token = as_person(server, b, admin, "bo")
    go(b, server, "#/")
    b.wait("the picker", lambda: b.eval("!!document.querySelector('dialog[open].genres-first')"))
    b.eval("document.querySelector('dialog[open] button[value=skip]').click(), true")
    b.wait("asked", lambda: picks(server, token) == ({}, True))


def test_settings_your_genres_saves(shelf):
    server, b, admin = shelf
    token = as_person(server, b, admin, "cy")
    request(server, "POST", "/api/me/genres/asked", token)
    go(b, server, "#/settings")
    b.wait("Your genres", lambda: b.eval(f"!!document.querySelector('#set-genres') && !!{chip('country')}"))
    assert "Less plays it less" in b.eval("document.querySelector('#set-genres').innerText")
    b.eval(f"{chip('country')}.click(), true")
    b.wait("saved", lambda: picks(server, token)[0] == {"country": 1}, 10)
    b.eval("document.querySelector('#set-genres .genre-more[data-genre=metal]').click(), true")
    b.wait("narrower", lambda: b.eval(f"!!{chip('heavy metal')} && !{chip('heavy metal')}.closest('[hidden]')"))
    b.eval(f"{chip('heavy metal')}.click(), true")
    b.wait("saved both", lambda: picks(server, token)[0] == {"country": 1, "heavy metal": 1}, 10)
    assert b.eval("window.__errors") == []


def test_home_shows_because_you_like_row(shelf):
    server, b, admin = shelf
    token = as_person(server, b, admin, "di")
    request(server, "PUT", "/api/me/genres", token, {"picks": {"metal": 1}})
    go(b, server, "#/")
    b.wait("the row", lambda: "Because you like Metal" in (b.eval("document.querySelector('#view').innerText") or ""))


def test_pages_inside_the_android_app_dont_ask(shelf):
    """The native app asks itself; its web views of server pages (?embed) never do."""
    server, b, admin = shelf
    token = as_person(server, b, admin, "eve")
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)
    b.wait("a blank page", lambda: b.eval("location.href === 'about:blank' && document.readyState === 'complete'"))
    b.send("Page.navigate", {"url": f"{server.base}/?embed#/settings"}, session=b.page)
    b.wait("the page", lambda: b.eval("document.readyState === 'complete' && !!document.querySelector('#view .page')"))
    b.pump(2.0)
    assert not b.eval("!!document.querySelector('dialog.genres-first')")
    assert picks(server, token) == ({}, False)  # still to be asked, by the app


def test_first_run_with_a_controller(shelf):
    """The picker works with a pad: A on the focused genre, the D-pad to the next and to Done."""
    from console_check import A, DOWN, RIGHT, tap
    server, b, admin = shelf
    token = as_person(server, b, admin, "fay")
    go(b, server, "#/")
    b.wait("the picker", lambda: b.eval("!!document.querySelector('dialog[open].genres-first')"))
    assert b.eval("document.activeElement?.classList.contains('genre-chip')")
    first = b.eval("document.activeElement.dataset.genre")
    tap(b, A)
    b.wait("More", lambda: b.eval(f"{chip(first)}.dataset.pick === '1'"))
    tap(b, RIGHT)
    second = b.eval("document.activeElement.dataset.genre")
    assert second and second != first
    tap(b, A)
    tap(b, A)  # Less
    tap(b, DOWN)
    b.wait("on the buttons", lambda: b.eval("!!document.activeElement?.closest('.dialog-actions')"))
    if b.eval("document.activeElement.value") != "ok":
        tap(b, RIGHT)
    assert b.eval("document.activeElement.value") == "ok"
    tap(b, A)
    b.wait("saved", lambda: picks(server, token) == ({first: 1, second: -1}, True))
