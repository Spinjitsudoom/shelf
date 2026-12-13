"""The tag editor in Admin, in a real browser (headless Chromium): the Edit tags group's search,
the album editor saving into the files, every artist with a filter, renaming an artist, and
nothing of it showing outside Admin, and an album's cover picked, cancelled and saved. Admin tools stay in Admin (owner, 2026-12-12).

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


def test_typing_on_calls_off_the_search_on_its_way(shelf):
    """On the server six searches piled up, each taking 20-odd seconds."""
    server, b, token = shelf
    go(b, server, "#/admin")
    b.wait("the Edit tags group", lambda: b.eval("!!document.querySelector('#set-tags .tags-search input')"))
    b.eval("""(() => { const real = window.fetch; window.__searches = [];
      window.fetch = (url, init) => {
        if (String(url).includes("admin/tags/search")) {
          window.__searches.push(init.signal);
          return new Promise((ok, no) => { const t = setTimeout(() => ok(real(url, init)), 1500);
            init.signal.addEventListener("abort", () => { clearTimeout(t); no(new DOMException("called off", "AbortError")); }); });
        }
        return real(url, init);
      }; return true; })()""")
    type_into(b, "#set-tags .tags-search input", "fir")
    b.wait("asked", lambda: b.eval("window.__searches.length === 1"))
    type_into(b, "#set-tags .tags-search input", "first")
    b.wait("the first called off", lambda: b.eval("window.__searches[0].aborted"))
    b.wait("results for the second", lambda: b.eval("!!document.querySelector('#set-tags a[href^=\"#/admin/tags/album/\"]')"), 10)
    assert b.eval("window.__errors") == [] and "offline" not in b.eval("document.body.className")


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
    # As many columns as there's room for (1280 px wide: more than one), the count beside the filter.
    assert b.eval("getComputedStyle(document.querySelector('.tags-artists')).gridTemplateColumns.split(' ').length") > 1
    assert b.eval("!!document.querySelector('.tags-tools-row .tags-count')")
    type_into(b, ".tags-filter", "zzz")
    b.wait("filtered out", lambda: b.eval("document.querySelectorAll('.tags-artists a.tags-artist').length === 0"))
    type_into(b, ".tags-filter", "ban")
    b.wait("filtered in", lambda: b.eval("document.querySelectorAll('.tags-artists a.tags-artist').length === 1"))
    b.eval("document.querySelector('.tags-artists a.tags-artist').click(), true")
    b.wait("the artist page", lambda: b.eval("!!document.querySelector('.tags-rename')"))
    assert "Firsts" in text(b)
    # Their albums as covers (the harness's songs have art), each opening the album's editor.
    b.wait("a cover", lambda: b.eval("!!document.querySelector('.tags-tile img.tags-art')?.complete"))
    assert b.eval("document.querySelector('.tags-tile').getAttribute('href').startsWith('#/admin/tags/album/')")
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


UPLOAD = """((kind) => {
  const input = document.querySelector('.tags-cover-file');
  const make = kind === 'text' ? Promise.resolve(new Blob(['not a picture'], { type: 'image/png' }))
    : new Promise((done) => { const c = document.createElement('canvas'); c.width = c.height = 40;
        const g = c.getContext('2d'); g.fillStyle = '#2040e0'; g.fillRect(0, 0, 40, 40); c.toBlob(done, 'image/png'); });
  return make.then((blob) => { const dt = new DataTransfer(); dt.items.add(new File([blob], 'new.png', { type: 'image/png' }));
    input.files = dt.files; input.dispatchEvent(new Event('change', { bubbles: true })); return true; });
})"""


def cover_src(b):
    return b.eval("document.querySelector('.tags-cover img')?.getAttribute('src') || ''")


def test_a_new_cover(shelf):
    server, b, token = shelf
    aid = next(a["id"] for a in server.get("/api/albums", token) if a["title"] in ("First", "Firsts"))  # renamed earlier
    go(b, server, f"#/admin/tags/album/{aid}")
    b.wait("the cover", lambda: b.eval("!!document.querySelector('.tags-cover img') && !!document.querySelector('[data-tags=upload]')"
                                        " && !!document.querySelector('[data-tags=musicbrainz]')"))
    old = cover_src(b)
    assert f"api/albums/{aid}/cover" in old
    # Not a picture: the server says so, nothing waits to be saved.
    b.eval(UPLOAD + "('text')")
    b.wait("refused", lambda: "isn’t a picture" in text(b, "#toast"))
    assert cover_src(b) == old and b.eval("document.querySelector('.tags-save').disabled")
    # A picture: shown, waiting; Cancel brings the old one back.
    b.eval(UPLOAD + "('png')")
    b.wait("the new cover shown", lambda: cover_src(b).startswith("api/admin/tags/cover/"))
    assert text(b, ".tags-save") == "Save cover" and not b.eval("document.querySelector('.tags-save').disabled")
    b.eval("document.querySelector('[data-tags=cancel]').click(), true")
    b.wait("back to the old one", lambda: cover_src(b) == old)
    assert b.eval("document.querySelector('.tags-save').disabled")
    # Saved: cover.jpg in the album's folder, and the album's cover has a new address.
    b.eval(UPLOAD + "('png')")
    b.wait("the new cover shown again", lambda: cover_src(b).startswith("api/admin/tags/cover/"))
    b.eval("document.querySelector('.tags-save').click(), true")
    b.wait("saved", lambda: f"api/albums/{aid}/cover" in cover_src(b) and cover_src(b) != old, 30)
    assert (server.cfg.music_dirs[0] / "Band" / "2001 - First" / "cover.jpg").is_file()
    assert b.eval("document.querySelector('.tags-save').disabled")
    assert b.eval("window.__errors") == []


# MusicBrainz, stood in for in the page: unsure first (a release to pick), then that release's details.
def MB_STUB(songs):
    values = {"release": {"id": "1" * 36, "title": "First", "artist": "Band", "year": 1999},
              "album": {"album": "First", "albumArtist": "Band", "year": 1999, "genre": "Hard Rock"},
              "songs": {str(songs[0]): {"title": "Opening (Remastered)", "artist": "Band", "trackNo": 1, "genre": "Hard Rock"}}}
    choices = {"choices": [{"id": "1" * 36, "title": "First", "artist": "Band", "year": 1999, "country": "GB",
                            "format": "CD", "tracks": 2, "score": 100}]}
    return f"""(() => {{ const real = window.fetch; window.__mbAsked = [];
      window.fetch = (url, init) => {{
        if (String(url).includes("/musicbrainz")) {{
          window.__mbAsked.push(String(url));
          const body = String(url).includes("release=") ? {json.dumps(values)} : {json.dumps(choices)};
          return Promise.resolve(new Response(JSON.stringify(body), {{ status: 200, headers: {{ "Content-Type": "application/json" }} }}));
        }}
        return real(url, init);
      }}; return true; }})()"""


def test_musicbrainz_fills_fields(shelf):
    server, b, token = shelf
    aid = next(a["id"] for a in server.get("/api/albums", token) if a["title"] in ("First", "Firsts"))
    songs = [s["id"] for s in server.get(f"/api/admin/tags/album/{aid}", token)["songs"]]
    go(b, server, f"#/admin/tags/album/{aid}")
    b.wait("the buttons", lambda: b.eval("document.querySelectorAll('.tags-mb').length === 9"))
    b.eval(MB_STUB(songs))
    # The first press: not sure, so the releases to pick from; the pick fills the year.
    b.eval("document.querySelector('.tags-mb[data-mb=year]').click(), true")
    b.wait("the chooser", lambda: b.eval("!!document.querySelector('dialog[open] .release-pick')"))
    assert "GB · CD · 2 tracks" in text(b, "dialog[open]")
    b.eval("document.querySelector('dialog[open] .release-pick').click(), true")
    b.wait("the year filled", lambda: b.eval("document.querySelector('.tags-input[data-field=year]:not([data-song])').value === '1999'"))
    assert b.eval("!document.querySelector('dialog[open]')")
    # The title column: the paired song's title, the other left alone and said so.
    b.eval("document.querySelector('.tags-mb[data-mb=title]').click(), true")
    b.wait("a title filled", lambda: b.eval(f"document.querySelector('tr[data-song=\"{songs[0]}\"] .tags-input[data-field=title]').value === 'Opening (Remastered)'"))
    assert "Filled 1 of 2 songs" in text(b, "#toast")
    assert b.eval("document.querySelectorAll('.tags-input.changed').length") >= 2
    assert "Save 2 songs" in text(b, ".tags-save")
    assert len(b.eval("window.__mbAsked")) == 2  # the release stays settled for later presses
    b.eval("document.querySelector('[data-tags=cancel]').click(), true")
    b.wait("cancelled", lambda: b.eval("!document.querySelector('.tags-input.changed')"))
    assert b.eval("window.__errors") == []


def test_musicbrainz_switch(shelf):
    server, b, token = shelf
    go(b, server, "#/admin")
    b.wait("the switch", lambda: b.eval("!!document.querySelector('#set-tags [data-mbfill]')"))
    assert b.eval("document.querySelector('#set-tags [data-mbfill]').getAttribute('aria-checked')") == "true"
    assert "Online lookups are off" in text(b, "#set-tags")  # the test server is offline
    b.eval("document.querySelector('#set-tags [data-mbfill]').click(), true")
    b.wait("off", lambda: server.get("/api/admin/tags/musicbrainz", token)["on"] is False)
    go(b, server, "#/admin")
    b.wait("still off", lambda: b.eval("document.querySelector('#set-tags [data-mbfill]')?.getAttribute('aria-checked') === 'false'"))
    b.eval("document.querySelector('#set-tags [data-mbfill]').click(), true")
    b.wait("on again", lambda: server.get("/api/admin/tags/musicbrainz", token)["on"] is True)
    assert b.eval("window.__errors") == []


def test_musicbrainz_changes_stay_open_while_it_runs(shelf):
    """The list is refreshed every few seconds while the pass runs: it stays open, scrolled where it was."""
    import time
    server, b, token = shelf
    from shelf.db import session
    with session(server.cfg.db_path) as conn:
        conn.executemany("INSERT INTO tag_edits(user_id, at, path, field, old, new) VALUES(0, ?, ?, 'genre', NULL, 'Rock')",
                         [(time.time() - i, f"/music/song {i}.mp3") for i in range(60)])
        conn.commit()
    filler = server.app.state.mb_filler
    filler.state.update(running=True, done=3, total=10)
    try:
        go(b, server, "#/admin")
        b.wait("the list", lambda: b.eval("!!document.querySelector('.tags-mbfill-recent')"))
        b.eval("(() => { const d = document.querySelector('.tags-mbfill-recent'); d.open = true; "
               "d.querySelector('ul').scrollTop = 200; return true; })()")
        filler.state.update(done=4)
        b.wait("refreshed", lambda: "4 of 10" in text(b, "#set-tags"), 10)
        assert b.eval("document.querySelector('.tags-mbfill-recent').open")
        assert b.eval("document.querySelector('.tags-mbfill-recent ul').scrollTop") >= 150
    finally:
        filler.state.update(running=False)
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
