"""Browse all and the genre and decade pages, in a real browser (headless Chromium): the grid button,
the tiles, a genre page's rows, its decade card, Shuffle, a genre's mix opening on the mix page,
Made for you, and the tiles under an empty search box.

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/browse_check.py -s

It starts its own Shelf on a free port with a temporary data folder and made-up songs (never real
music folders), drives headless Chromium with --mute-audio, and stops both at the end.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest
from mutagen.easyid3 import EasyID3

from harness import CHROMIUM, Browser, Server

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")

ERRORS = """window.__errors = [];
addEventListener("error", (e) => { window.__errors.push(String(e.message)); });
addEventListener("unhandledrejection", (e) => { window.__errors.push(String(e.reason)); });"""

# Genre -> (year, artists): three albums of seven songs each, so each genre and decade has a tile.
GENRES = {"Rock": (1985, ["Iron", "Steel", "Lead"]), "R&B": (1995, ["Silk", "Satin", "Velour"])}


class GenreServer(Server):
    def prepare(self):
        music = self.cfg.music_dirs[0]
        base = music / "Band" / "2001 - First" / "01 Opening.mp3"
        for genre, (year, artists) in GENRES.items():
            for artist in artists:
                for n in range(1, 8):
                    p = music / artist / f"{artist} Album" / f"{n:02d} {artist} {n}.mp3"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(base, p)
                    tags = EasyID3(p)
                    tags.update({"title": f"{artist} {n}", "artist": artist, "album": f"{artist} Album",
                                 "tracknumber": str(n), "genre": genre, "date": str(year)})
                    tags.save()
        self.app.state.scanner.run_once()


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-browse-"))
    server = browser = None
    try:
        server = GenreServer(root)
        token = server.login()
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": ERRORS}, session=b.page)
        b.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False},
               session=b.page)
        yield server, b
    finally:
        if browser:
            browser.close()
        if server:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def go(b, server, hash):
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)
    b.wait("a blank page", lambda: b.eval("location.href === 'about:blank' && document.readyState === 'complete'"))
    b.send("Page.navigate", {"url": f"{server.base}/{hash}"}, session=b.page)
    b.wait("the app", lambda: b.eval("document.readyState === 'complete' && !document.getElementById('app').hidden"))


def text(b, selector="#view"):
    return b.eval(f"document.querySelector({json.dumps(selector)})?.innerText || ''")


def click(b, selector):
    assert b.eval(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"), selector


def tiles(b):
    return b.eval("[...document.querySelectorAll('#view .browse-tile .browse-name')].map((e) => e.textContent)")


def test_grid_button_opens_browse_all(shelf):
    server, b = shelf
    go(b, server, "#/")
    click(b, ".top-browse")
    b.wait("Browse all", lambda: "Browse all" in text(b) and "Genres" in text(b))
    assert b.eval("location.hash") == "#/browse"
    names = tiles(b)
    assert names[:8] == ["Albums", "Artists", "Playlists", "Podcasts", "Made for you", "New releases", "Recently added", "Friend activity"]
    assert {"Rock", "R&B", "1980s", "1990s"} <= set(names)
    # Every tile's text is white on a colour dark enough for it.
    assert b.eval("""[...document.querySelectorAll('.browse-tile')].every((t) => getComputedStyle(t).color === 'rgb(255, 255, 255)')""")
    assert b.eval("window.__errors") == []


def test_genre_page_rows_and_decade_card(shelf):
    server, b = shelf
    go(b, server, "#/browse")
    b.wait("the tiles", lambda: "Rock" in tiles(b))
    click(b, '#view .browse-tile[href="#/genre/rock"]')
    b.wait("the rock page", lambda: "Mixes from your rock" in text(b))
    body = text(b)
    for want in ("Genre", "21 songs on your shelf", "Rock Mix", "Rock Deep Cuts", "New in Rock", "Top rock artists",
                 "Rock albums", "Top rock songs", "Rock by decade", "80s Rock"):
        assert want.lower() in body.lower(), want
    assert b.eval("document.querySelectorAll('.genre-songs .track-row').length") == 10
    click(b, '#view .browse-tile[href="#/genre/rock?decade=1980"]')
    b.wait("the 80s rock page", lambda: b.eval("document.querySelector('.genre-title')?.textContent") == "80s Rock")
    assert "by decade" not in text(b)
    go(b, server, "#/genre/r%26b")
    b.wait("the r&b page", lambda: b.eval("document.querySelector('.genre-title')?.textContent") == "R&B")
    go(b, server, "#/decade/1990")
    b.wait("the 1990s page", lambda: b.eval("document.querySelector('.genre-title')?.textContent") == "1990s")
    assert "90s R&B" in text(b) and "decade" in text(b).lower()
    assert b.eval("window.__errors") == []


def test_shuffle_and_a_genre_mix(shelf):
    server, b = shelf
    go(b, server, "#/genre/rock")
    b.wait("the rock page", lambda: "Mixes from your rock" in text(b))
    click(b, "[data-genre-shuffle]")
    b.wait("a rock song playing", lambda: any(a in (text(b, ".player") or "") for a in ("Iron", "Steel", "Lead")))
    b.eval("document.querySelector('audio') && (document.querySelectorAll('audio').forEach((a) => { a.pause(); a.muted = true; }), true)")
    click(b, '.genre-body .mix-card .card-title a')
    # The genre page also says "Rock Mix" (its card) and has song rows: wait for it to go.
    b.wait("the mix page", lambda: b.eval("location.hash").startswith("#/mix/g.") and "Rock Mix" in text(b)
           and b.eval("!document.querySelector('#view .genre-page')"))
    assert b.eval("document.querySelectorAll('#view .track-row').length") == 21
    assert b.eval("window.__errors") == []


def test_made_for_you_and_the_empty_search(shelf):
    server, b = shelf
    go(b, server, "#/made")
    b.wait("Made for you", lambda: "Made for you" in text(b))
    go(b, server, "#/search")
    b.wait("the tiles under search", lambda: "Genres" in text(b) and "Rock" in tiles(b))
    assert "Your library" in text(b) and "Decades" in text(b)
    assert b.eval("window.__errors") == []
