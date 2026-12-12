"""The tag editor in Admin, in a real browser (headless Chromium): the Edit tags group's search,
the album editor saving into the files, every artist with a filter, renaming an artist, and
nothing of it showing outside Admin. Admin tools stay in Admin (owner, 2026-12-12).

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/tags_check.py -s

It starts its own Shelf on a free port with a temporary data folder and the harness's two-song
album (never real music folders), drives headless Chromium with --mute-audio, and stops both
at the end. Skipped when chromium-browser isn't installed.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import urllib.request
from pathlib import Path

import pytest

from harness import CHROMIUM, Browser, Server

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")

ERRORS = """window.__errors = [];
addEventListener("error", (e) => { window.__errors.push(String(e.message)); });
addEventListener("unhandledrejection", (e) => { window.__errors.push(String(e.reason)); });"""


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-tags-"))
    server = browser = None
    try:
        server = Server(root)
        token = server.login()
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": ERRORS}, session=b.page)
        b.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False},
               session=b.page)
        yield server, b, token
    finally:
        if browser:
            browser.close()
        if server:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def go(b, server, hash):
    """A whole new load of the app at `hash` (a change of hash alone keeps the page, and who's signed in)."""
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)
    b.wait("a blank page", lambda: b.eval("location.href === 'about:blank' && document.readyState === 'complete'"))
    b.send("Page.navigate", {"url": f"{server.base}/{hash}"}, session=b.page)
    b.wait("the app", lambda: b.eval("document.readyState === 'complete' && !document.getElementById('app').hidden"))


def text(b, selector="#view"):
    return b.eval(f"document.querySelector({json.dumps(selector)})?.innerText || ''")


def type_into(b, selector, value):
    b.eval(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); el.focus(); el.value = {json.dumps(value)}; "
           "el.dispatchEvent(new Event('input', { bubbles: true })); return true; })()")


def album_id(server, token, title):
    return next(a["id"] for a in server.get("/api/albums", token) if a["title"] == title)


def test_search_and_edit_an_album(shelf):
    server, b, token = shelf
    go(b, server, "#/admin")
    b.wait("the Edit tags group", lambda: b.eval("!!document.querySelector('#set-tags .tags-search input')"))
    type_into(b, "#set-tags .tags-search input", "first")
    b.wait("an album found", lambda: b.eval("!!document.querySelector('#set-tags a[href^=\"#/admin/tags/album/\"]')"))
    b.eval("document.querySelector('#set-tags a[href^=\"#/admin/tags/album/\"]').click(), true")
    b.wait("the album editor", lambda: b.eval("!!document.querySelector('.tags-album input[data-field=album]')"))
    aid = album_id(server, token, "First")
    assert b.eval("location.hash") == f"#/admin/tags/album/{aid}"
    type_into(b, ".tags-album input[data-field=album]", "Firsts")
    type_into(b, ".tags-album tr[data-song] input[data-field=title]", "Opener")
    assert "2 songs" in text(b, ".tags-save")
    b.eval("document.querySelector('.tags-save').click(), true")
    b.wait("saved", lambda: b.eval("document.querySelector('.tags-album input[data-field=album]')?.value === 'Firsts' "
                                   "&& !document.querySelector('.tags-album .changed')"), 30)
    assert server.get(f"/api/albums/{aid}", token)["title"] == "Firsts"  # the same album, renamed
    assert b.eval("window.__errors") == []


def test_song_from_search_is_picked(shelf):
    server, b, token = shelf
    go(b, server, "#/admin")
    b.wait("the Edit tags group", lambda: b.eval("!!document.querySelector('#set-tags .tags-search input')"))
    type_into(b, "#set-tags .tags-search input", "closer")
    b.wait("a song found", lambda: b.eval("!!document.querySelector('#set-tags a[href*=\"?song=\"]')"))
    b.eval("document.querySelector('#set-tags a[href*=\"?song=\"]').click(), true")
    b.wait("the picked row", lambda: b.eval("document.querySelector('.tags-album tr.picked input[data-field=title]')?.value === 'Closer'"))


def test_unsaved_changes_ask_before_leaving(shelf):
    server, b, token = shelf
    aid = album_id(server, token, "Firsts")
    go(b, server, f"#/admin/tags/album/{aid}")
    b.wait("the album editor", lambda: b.eval("!!document.querySelector('.tags-album input[data-field=year]')"))
    type_into(b, ".tags-album input[data-field=year]", "1999")
    b.eval("location.hash = '#/'; true")
    b.wait("the question", lambda: b.eval("!!document.querySelector('dialog[open]')"))
    assert b.eval("location.hash") == f"#/admin/tags/album/{aid}"
    b.eval("document.querySelector('dialog[open] button[value=cancel]').click(), true")  # stay
    b.pump(0.3)
    assert b.eval("document.querySelector('.tags-album input[data-field=year]').value") == "1999"
    b.eval("location.hash = '#/'; true")
    b.wait("the question again", lambda: b.eval("!!document.querySelector('dialog[open]')"))
    b.eval("document.querySelector('dialog[open] button[value=ok]').click(), true")  # leave
    b.wait("home", lambda: b.eval("location.hash === '#/' && !document.querySelector('.tags-album')"))


def test_every_artist_and_rename(shelf):
    server, b, token = shelf
    go(b, server, "#/admin/tags/artists")
    b.wait("the artists", lambda: b.eval("document.querySelectorAll('.tags-artists a.tags-artist').length > 0"))
    assert "Band" in text(b, ".tags-artists")
    type_into(b, ".tags-filter", "zzz")
    b.wait("filtered out", lambda: b.eval("document.querySelectorAll('.tags-artists a.tags-artist').length === 0"))
    type_into(b, ".tags-filter", "ban")
    b.wait("filtered in", lambda: b.eval("document.querySelectorAll('.tags-artists a.tags-artist').length === 1"))
    b.eval("document.querySelector('.tags-artists a.tags-artist').click(), true")
    b.wait("the artist page", lambda: b.eval("!!document.querySelector('.tags-rename')"))
    assert "Firsts" in text(b)
    b.eval("document.querySelector('.tags-rename').click(), true")
    b.wait("the new name", lambda: b.eval("!!document.querySelector('dialog[open] input[name=to]')"))
    b.eval("(() => { const i = document.querySelector('dialog[open] input[name=to]'); i.value = 'The Band'; return true; })()")
    b.eval("document.querySelector('dialog[open] button[value=ok]').click(), true")
    b.wait("the count", lambda: "2 songs" in (b.eval("document.querySelector('dialog[open]')?.innerText") or ""))
    b.eval("document.querySelector('dialog[open] button[value=ok]').click(), true")
    b.wait("renamed", lambda: b.eval("location.hash") == "#/admin/tags/artist/The%20Band", 30)
    names = [a["name"] for a in server.get("/api/admin/tags/artists", token)]
    assert names == ["The Band"]
    assert b.eval("window.__errors") == []


def test_nothing_outside_admin(shelf):
    server, b, token = shelf
    aid = album_id(server, token, "Firsts")
    go(b, server, f"#/album/{aid}")
    b.wait("the album page", lambda: "Closer" in text(b))
    assert "#/admin/tags" not in b.eval("document.getElementById('app').innerHTML")
    assert "Edit tags" not in text(b) and "Edit details" not in text(b)


def test_not_for_others(shelf):
    server, b, token = shelf
    req = urllib.request.Request(server.base + "/api/users", method="POST",
                                 headers={"Content-Type": "application/json", "Cookie": f"shelf_session={token}"},
                                 data=json.dumps({"username": "sam", "password": "sam-pass"}).encode())
    urllib.request.urlopen(req).close()
    req = urllib.request.Request(server.base + "/api/login", method="POST", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"username": "sam", "password": "sam-pass"}).encode())
    with urllib.request.urlopen(req) as r:
        sam = json.loads(r.read())["token"]
    b.send("Network.setCookie", {"name": "shelf_session", "value": sam, "url": server.base + "/"}, session=b.page)
    try:
        go(b, server, "#/admin/tags/artists")
        b.wait("refused", lambda: "Only admins can open this" in text(b))
    finally:
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
