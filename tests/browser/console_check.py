"""Console mode in a real browser (headless Chromium): the class and its rail, when it switches
on and off, the Controller settings page, and the controller working the page (moving the focus,
A/B/X/Y, the player buttons, sliders). A stand-in controller is put in every page before it
loads (navigator.getGamepads gives window.__pad; __press, __release and __stick work it).

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/console_check.py -s

It starts its own Shelf on a free port with a temporary data folder and a small generated library
(Band's two-song "First", then six four-song albums by three artists, so Home and the grids have
rows of cards; never real music folders), drives headless Chromium with --mute-audio in a 1280×800
window, and stops both at the end. Skipped when chromium-browser isn't installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import urllib.request
import time
from pathlib import Path

import pytest

from harness import CHROMIUM, Browser, Server

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")

# The stand-in controller: a standard-mapping pad, connected, nothing pressed. Each helper also
# says "gamepadconnected" the first time, as a real pad does once it's touched.
PAD_STUB = """(() => {
  const button = () => ({ pressed: false, touched: false, value: 0 });
  const pad = window.__pad = {
    id: "Test pad (STANDARD GAMEPAD)", index: 0, connected: true, mapping: "standard", timestamp: 0,
    buttons: Array.from({ length: 17 }, button), axes: [0, 0, 0, 0],
  };
  window.__polls = 0; // how often the app has read it
  Object.defineProperty(navigator, "getGamepads", { value: () => { window.__polls++; return [window.__pad]; }, configurable: true });
  let announced = false;
  const touched = () => {
    pad.timestamp = performance.now();
    if (announced) return;
    announced = true;
    const e = new Event("gamepadconnected");
    Object.defineProperty(e, "gamepad", { value: pad });
    dispatchEvent(e);
  };
  window.__press = (i) => { pad.buttons[i] = { pressed: true, touched: true, value: 1 }; touched(); };
  window.__release = (i) => { pad.buttons[i] = button(); touched(); };
  window.__stick = (axis, v) => { pad.axes[axis] = v; touched(); };
})();"""

# Each drawn page says so: the checks wait for it.
RENDERED = """window.__renders = 0;
addEventListener("shelf:rendered", (e) => { window.__rendered = e.detail.key; window.__renders++; });"""

# The page's WebSockets (Shelf Connect's), so a check can close them before leaving the page: the
# browser can keep a left page's socket open, and the server then counts that page as another
# device, playing, and the next page works it as a remote player. After __leaving, none open.
SOCKETS = """window.__sockets = [];
window.WebSocket = class extends WebSocket {
  constructor(...args) { super(...args); window.__sockets.push(this); if (window.__leaving) this.close(); }
};"""

# Script errors the page didn't catch.
ERRORS = """window.__errors = [];
addEventListener("error", (e) => { window.__errors.push(String(e.message)); });
addEventListener("unhandledrejection", (e) => { window.__errors.push(String(e.reason)); });"""

# The stand-in controller's buttons (standard mapping) and stick axes.
A, B, X, Y, LB, RB, LT, RT, SELECT, START, UP, DOWN, LEFT, RIGHT = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13, 14, 15
LEFT_X, LEFT_Y = 0, 1

CONSOLE = "import(new URL('console.js', document.querySelector('script[type=module]').src).href)"
IS_ON = "document.body.classList.contains('console')"


# Six more albums (artist, album, cover colour), four songs each: rows of cards on Home and the grids.
ALBUMS = [("Northern Lights", "Aurora", "0x2050c0"), ("Northern Lights", "Polar Night", "0x103070"),
          ("Velvet Ashtray", "Smoke Signals", "0x802020"), ("Velvet Ashtray", "Burnt Orange", "0xd06020"),
          ("Harbour Gulls", "Low Tide", "0x707070"), ("Harbour Gulls", "High Tide", "0x20a060")]


class Library(Server):
    """The harness's Shelf ("First" stays album 1), with ALBUMS added: generated tones and covers."""

    def prepare(self):
        music = self.cfg.music_dirs[0]
        img = music.parent / "img"
        jobs = []
        for n, (artist, album, colour) in enumerate(ALBUMS):
            cover = img / f"{colour}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=300x300",
                            "-frames:v", "1", str(cover)], check=True)
            for t in range(1, 5):
                path = music / artist / f"20{10 + n} - {album}" / f"0{t} {album} {t}.mp3"
                path.parent.mkdir(parents=True, exist_ok=True)
                jobs.append(subprocess.Popen(
                    ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency={300 + 40 * t}:duration=2",
                     "-i", str(cover), "-map", "0:a", "-map", "1:v", "-c:v", "mjpeg", "-disposition:v", "attached_pic",
                     "-metadata", f"title={album} {t}", "-metadata", f"artist={artist}", "-metadata", f"album={album}",
                     "-metadata", f"date={2010 + n}", "-metadata", f"track={t}", "-c:a", "libmp3lame",
                     "-id3v2_version", "3", str(path)]))
        for job in jobs:
            assert job.wait() == 0, job.args
        self.app.state.scanner.run_once()

    def played(self, token, track_id):
        """A play of that song (Home's rows of recent and most played albums fill in)."""
        req = urllib.request.Request(f"{self.base}/api/tracks/{track_id}/played", method="POST",
                                     headers={"Cookie": f"shelf_session={token}"})
        urllib.request.urlopen(req).close()


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-console-"))
    server = browser = None
    try:
        server = Library(root)
        token = server.login()
        for track_id in range(3, 27, 3):  # a play on each new album (Home's recent and most played rows)
            server.played(token, track_id)
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": PAD_STUB}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": RENDERED}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": ERRORS}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": SOCKETS}, session=b.page)
        yield server, b
    finally:
        if browser:
            browser.close()
        if server:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def window(b, width=1280, height=800):
    b.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
           session=b.page)


def leave(b):
    """Close the page's sockets before going elsewhere (see SOCKETS)."""
    b.eval("window.__leaving = true; (window.__sockets || []).forEach((s) => s.close()), true")


def open_app(shelf, hash="#/", settings=None):
    """A fresh load of the app at `hash`, 1280×800, with these device settings (none by default)."""
    server, b = shelf
    window(b)
    leave(b)
    b.send("Page.navigate", {"url": server.base + "/"}, session=b.page)
    b.wait("the page", lambda: b.eval("document.readyState === 'complete'"))
    b.eval(f"localStorage.setItem('shelf.settings', {json.dumps(json.dumps(settings or {}))}), true")
    leave(b)
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)  # so the next is a whole new load
    b.wait("a blank page", lambda: b.eval("location.href === 'about:blank' && document.readyState === 'complete'"))
    hubs = server.app.state.hubs
    b.wait("the last page's devices gone", lambda: not any(h.devices for h in list(hubs.values())), 5)
    b.send("Page.navigate", {"url": server.base + "/" + hash}, session=b.page)
    b.wait("the app", lambda: b.eval("!document.getElementById('app').hidden"))
    b.wait("console.js", lambda: b.eval(f"{CONSOLE}.then(() => true, (e) => console.log(String(e)))"), 5)
    b.wait(f"{hash} drawn", lambda: b.eval(f"window.__rendered === {json.dumps(hash)}"))
    return b


def set_console(b, on):
    b.eval(f"{CONSOLE}.then((m) => m.setConsole({'true' if on else 'false'}))")


def visible(b, selector):
    return b.eval(f"(() => {{ const el = document.querySelector({json.dumps(selector)}); "
                  "return !!el && el.checkVisibility() && el.getBoundingClientRect().width > 0; })()")


def click(b, x, y):
    for kind in ("mousePressed", "mouseReleased"):
        b.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1}, session=b.page)


def test_console_class_and_rail(shelf):
    b = open_app(shelf)
    assert not b.eval(IS_ON)
    assert not visible(b, ".tabbar"), "the rail shows in the normal layout"
    set_console(b, True)
    assert b.eval(IS_ON)
    assert visible(b, ".tabbar")
    links = b.eval("[...document.querySelectorAll('.tabbar a')].filter((a) => a.checkVisibility())"
                   ".map((a) => a.getAttribute('href'))")
    print("\nrail:", links)
    assert len(links) == 7, links
    assert "#/podcasts" in links and "#/console-settings" in links, links
    for hidden in (".topbar", "#library", "#btn-npv"):
        assert not visible(b, hidden), hidden
    set_console(b, False)
    assert not b.eval(IS_ON)
    assert b.eval("[...document.querySelectorAll('.console-only')].every((el) => !el.checkVisibility())")


def test_narrow_window_refuses(shelf):
    _, b = shelf
    open_app(shelf)
    window(b, 700, 800)
    b.wait("the narrow window", lambda: b.eval("innerWidth === 700"))
    set_console(b, True)
    assert not b.eval(IS_ON)
    window(b)


def test_mouse_click_turns_off(shelf):
    b = open_app(shelf)
    set_console(b, True)
    assert b.eval(IS_ON)
    # Clicks that reach the page (kept from going anywhere).
    b.eval("window.__clicks = 0; addEventListener('click', (e) => { window.__clicks++; e.preventDefault(); }), true")
    click(b, 700, 300)
    b.wait("console mode off after a click", lambda: b.eval(f"!{IS_ON}"), 3)
    b.pump(0.1)
    assert b.eval("window.__clicks") == 0, "the click that left console mode landed on the normal layout"
    click(b, 700, 300)
    b.wait("the next click", lambda: b.eval("window.__clicks") == 1, 3)


def stop_reading(b):
    """The app stops reading the controller (it finds none for a moment, and nothing says one is
    back), while getGamepads still shows the pad to anyone who asks: a press made after this is one
    the app hasn't seen yet, as in the moment before its next frame."""
    b.eval("__stick(0, 0), true")  # the stand-in says "gamepadconnected" now, not at the next press (that would wake the app)
    b.eval("window.__gone = true; Object.defineProperty(navigator, 'getGamepads', { configurable: true, "
           "value: () => { window.__polls++; return window.__gone ? [] : [window.__pad]; } }), true")
    b.pump(0.2)
    polls = b.eval("window.__polls")
    b.pump(0.2)
    assert b.eval("window.__polls") == polls, "the app still reads the controller"
    b.eval("window.__gone = false")
    b.pump(0.2)
    assert b.eval("window.__polls") == polls, "the app read the controller again"


def test_doubled_input_before_the_press_is_read(shelf):
    """Steam Input, JoyToKey: the click or key for a controller press can come before the app's next
    frame reads the press. While the button is held it's the controller's all the same."""
    b = open_app(shelf)
    set_console(b, True)
    # What reaches the page (the window's own listeners, after everything else).
    b.eval("window.__seen = []; for (const t of ['pointerdown', 'mousedown', 'click', 'keydown']) "
           "addEventListener(t, (e) => { window.__seen.push(t); e.preventDefault(); }); "
           "const t = document.createElement('button'); t.id = 'doubled-btn'; t.textContent = 'Doubled'; "
           "document.getElementById('view').prepend(t); true")
    stop_reading(b)
    b.eval(f"__press({A})")
    click(b, 700, 300)
    focus(b, "#doubled-btn")
    for kind in ("keyDown", "keyUp"):
        b.send("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13,
                                          **({"text": "\r"} if kind == "keyDown" else {})}, session=b.page)
    b.pump(0.1)
    assert b.eval(IS_ON), "a click or key with the button held switched console mode off"
    assert b.eval("window.__seen") == [], "the doubled click or key reached the page"
    b.eval(f"__release({A})")
    b.pump(0.2)
    click(b, 700, 300)  # nothing held, no press for a while: the mouse's own
    b.wait("console mode off after a later click", lambda: b.eval(f"!{IS_ON}"), 3)


def test_mouse_ends_controller_use(shelf):
    """After the mouse takes over, a page drawn leaves the focus alone (the controller isn't in use)."""
    b = open_app(shelf)
    push(b, LEFT_Y, 1)
    assert b.eval(IS_ON)
    b.pump(0.3)  # past the doubled-input moment
    click(b, 700, 300)
    b.wait("console mode off after a click", lambda: b.eval(f"!{IS_ON}"), 3)
    go(b, "#/album/1")
    assert not b.eval("document.getElementById('view').contains(document.activeElement) "
                      "&& document.activeElement !== document.getElementById('view')"), "the page took the focus for the controller"


def test_doubled_click_ignored(shelf):
    b = open_app(shelf)
    set_console(b, True)
    # Count what reaches the element under the point, then press "on the controller" and, at
    # once, click there (as a controller that also makes clicks would).
    b.eval("window.__seen = 0; const el = document.elementFromPoint(700, 300); "
           "for (const t of ['pointerdown', 'mousedown', 'click']) el.addEventListener(t, () => { window.__seen++; }); true")
    b.eval(f"{CONSOLE}.then((m) => m.markPad())")
    click(b, 700, 300)
    b.pump(0.1)
    assert b.eval(IS_ON), "a click right after a controller press switched console mode off"
    assert b.eval("window.__seen") == 0, "the doubled click reached the page"
    time.sleep(0.3)
    click(b, 700, 300)
    b.wait("console mode off after a later click", lambda: b.eval(f"!{IS_ON}"), 3)


def test_untouched_pad_stays_normal(shelf):
    b = open_app(shelf)
    assert b.eval("window.__pad.connected")
    polls = b.eval("window.__polls")
    b.pump(1)
    assert b.eval("window.__polls") > polls + 10, "the app isn't reading the controller"
    assert not b.eval(IS_ON)
    go(b, "#/album/1")  # with no controller in use, a new page leaves the focus alone
    assert not b.eval("document.getElementById('view').contains(document.activeElement) "
                      "&& document.activeElement !== document.getElementById('view')"), "a page took the focus"


def test_console_settings_page(shelf):
    b = open_app(shelf, "#/console-settings")
    text = b.eval("document.getElementById('view').textContent")
    for words in ("Move with", "Start in console mode", "Seek step"):
        assert words in text, words
    assert b.eval("!!document.querySelector('#view a[href=\"#/mixer\"]')")
    b.eval("(() => { const s = document.querySelector('#view select[data-setting=\"padMove\"]'); "
           "s.value = 'dpad'; s.dispatchEvent(new Event('change', { bubbles: true })); })()")
    stored = json.loads(b.eval("localStorage.getItem('shelf.settings')"))
    assert stored["padMove"] == "dpad", stored


def open_track_menu(b):
    """Opens the first song's ⋯ menu on the album page; the menu's box and its opener's."""
    b.eval("import(new URL('menu.js', document.querySelector('script[type=module]').src).href).then((m) => m.closeMenu())")
    b.eval("document.querySelector('.track-row [data-action=\"menu-track\"]').scrollIntoView({ block: 'center' })")
    b.pump(0.3)  # a scroll closes menus: done before it opens
    b.eval("document.querySelector('.track-row [data-action=\"menu-track\"]').click()")
    b.wait("the track menu", lambda: b.eval("!!document.querySelector('#menu-layer .menu')"), 5)
    b.pump(0.4)  # its opening animation
    return b.eval("(() => { const box = (el) => { const r = el.getBoundingClientRect(); "
                  "return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height }; }; "
                  "return { menu: box(document.querySelector('#menu-layer .menu')), "
                  "opener: box(document.querySelector('.track-row [data-action=\"menu-track\"]')), "
                  "fontSize: getComputedStyle(document.querySelector('#menu-layer .menu-item')).fontSize, "
                  "view: [innerWidth, innerHeight] }; })()")


def test_track_menu_bigger_in_console(shelf):
    b = open_app(shelf, "#/album/1")
    normal = open_track_menu(b)
    set_console(b, True)
    big = open_track_menu(b)
    print("\nmenu, normal:", normal["menu"], "\nmenu, console:", big["menu"])
    assert big["menu"]["width"] > normal["menu"]["width"] * 1.2, (normal["menu"], big["menu"])
    assert big["menu"]["height"] > normal["menu"]["height"] * 1.2, (normal["menu"], big["menu"])
    w, h = big["view"]
    m, o = big["menu"], big["opener"]
    assert m["left"] >= 0 and m["top"] >= 0 and m["right"] <= w and m["bottom"] <= h, (m, big["view"])
    # Lined up with the ⋯ button, in both layouts (menu.js measures the menu as it starts opening, at
    # 97 %, so it lands up to 3 % of its width past the button's edge).
    for got in (normal, big):
        m, o = got["menu"], got["opener"]
        assert abs(m["right"] - o["right"]) <= 0.035 * m["width"], ("not beside its opener", m, o)
    b.eval("import(new URL('menu.js', document.querySelector('script[type=module]').src).href).then((m) => m.closeMenu())")


def test_start_in_console(shelf):
    b = open_app(shelf, settings={"consoleStart": True})
    assert b.eval(IS_ON)


# ---------- the controller working the page (gamepad.js) ----------

def held(b, start):
    """A moment, and until the app has read the controller twice since `start` polls (a stalled
    frame mustn't let a press come and go unseen)."""
    b.pump(0.12)
    b.wait("the controller read", lambda: b.eval(f"window.__polls >= {start} + 2"), 3)


def tap(b, button):
    """Press and let go of a controller button, a few frames each."""
    held(b, b.eval(f"__press({button}), window.__polls"))
    held(b, b.eval(f"__release({button}), window.__polls"))


def push(b, axis, value):
    """Push a stick past its dead zone for a moment (one move: the first repeat is 400 ms later)."""
    held(b, b.eval(f"__stick({axis}, {value}), window.__polls"))
    held(b, b.eval(f"__stick({axis}, 0), window.__polls"))


def go(b, hash):
    """Move to `hash` inside the app (so there's a page to go back to) and wait for it to draw."""
    b.eval(f"location.hash = {json.dumps(hash)}")
    b.wait(f"{hash} drawn", lambda: b.eval(f"window.__rendered === {json.dumps(hash)}"))


def focus(b, selector):
    b.eval(f"document.querySelector({json.dumps(selector)}).focus()")
    assert b.eval(f"document.activeElement === document.querySelector({json.dumps(selector)})"), selector


def active_box(b):
    return b.eval("(() => { const r = document.activeElement.getBoundingClientRect(); "
                  "return { x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2 }; })()")


def load_song(b):
    """A song becomes the current one without playing (a script's click can't start sound). An
    earlier check's song may stay the current one: any will do."""
    b.eval("document.querySelector('#view .track-row').click()")
    b.wait("a current song", lambda: b.eval("document.getElementById('player-title').textContent !== 'Nothing playing'"))


def quiet(b):
    b.eval("document.querySelectorAll('audio, video').forEach((m) => m.pause()), true")


ACTIVE_IS = "document.activeElement === document.querySelector({})"
CARD = "#view .card-art a[href='#/album/1']"
ROW = "#view .track-row"


def test_press_turns_console_on(shelf):
    b = open_app(shelf)
    assert not b.eval(IS_ON)
    b.eval(f"__press({A})")
    b.wait("console mode on after a press", lambda: b.eval(IS_ON), 3)
    b.eval(f"__release({A})")


def test_pad_ignored_while_another_window_has_focus(shelf):
    """Playing a game with Shelf open behind it (the desktop player keeps running in the background):
    the pad is the game's. A button held then stays quiet when Shelf gets the focus back, till it's
    let go; a fresh press after that works."""
    b = open_app(shelf)
    b.eval("window.__away = true; document.hasFocus = () => !window.__away; true")
    b.eval(f"__press({A})")
    b.eval(f"__stick({LEFT_Y}, 1)")
    b.pump(0.6)
    assert not b.eval(IS_ON), "a press in another window switched console mode on"
    b.eval("window.__away = false")
    b.pump(0.6)
    assert not b.eval(IS_ON), "a button held from the other window counted back in Shelf"
    b.eval(f"__release({A})")
    b.eval(f"__stick({LEFT_Y}, 0)")
    b.pump(0.1)
    b.eval(f"__press({A})")
    b.wait("console mode on after a fresh press", lambda: b.eval(IS_ON), 3)
    b.eval(f"__release({A})")


HIDDEN = "document.documentElement.classList.contains('no-cursor') && getComputedStyle(document.getElementById('view')).cursor === 'none'"


def mouse_to(b, x, y):
    b.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y}, session=b.page)


def test_pointer_hidden_in_console(shelf):
    """No mouse pointer in console mode; a moving mouse shows it until it's still a while or the
    controller is used again; out of console mode it always shows."""
    b = open_app(shelf)
    mouse_to(b, 600, 300)
    assert not b.eval(HIDDEN)
    set_console(b, True)
    assert b.eval(HIDDEN), "the pointer shows in console mode"
    mouse_to(b, 640, 320)
    b.wait("the pointer back after a move", lambda: b.eval(f"!({HIDDEN})"), 2)
    b.wait("the pointer hidden again once the mouse is still", lambda: b.eval(HIDDEN), 5)
    mouse_to(b, 600, 300)
    b.wait("the pointer back after a move", lambda: b.eval(f"!({HIDDEN})"), 2)
    push(b, 0, 1)
    assert b.eval(HIDDEN), "the controller in use, the pointer still shows"
    set_console(b, False)
    assert not b.eval(HIDDEN), "the pointer stays hidden out of console mode"


def test_stick_moves_focus(shelf):
    b = open_app(shelf)
    set_console(b, True)
    first = f"{SHELVES}[0].querySelector({json.dumps(COVERS)})"  # a row's first card: there's one to its right
    b.eval(f"{first}.focus()")
    before = active_box(b)
    push(b, LEFT_X, 1)
    b.wait("the focus to move", lambda: not b.eval(f"document.activeElement === {first}"), 3)
    after = active_box(b)
    print("\nfocus moved right:", before, "->", after, b.eval("document.activeElement.outerHTML.slice(0, 80)"))
    assert after["x"] > before["x"], (before, after)


def test_a_opens_album(shelf):
    b = open_app(shelf)
    set_console(b, True)
    focus(b, CARD)
    tap(b, A)
    b.wait("the album page", lambda: b.eval("window.__rendered === '#/album/1'"), 5)
    assert b.eval("location.hash") == "#/album/1"
    tap(b, B)
    b.wait("back on Home", lambda: b.eval("window.__rendered === '#/'"), 5)
    b.wait("the same card focused", lambda: b.eval(ACTIVE_IS.format(json.dumps(CARD))), 3)


def test_redraw_keeps_focus(shelf):
    """Home is drawn anew when the song changes: the focus stays on the same item."""
    b = open_app(shelf, "#/album/1")
    b.eval("document.querySelectorAll('#view .track-row')[0].click()")  # Opening, then RB to Closer
    b.wait("the first song current", lambda: b.eval("document.getElementById('player-title').textContent === 'Opening'"))
    go(b, "#/")
    set_console(b, True)
    title = "#view .card-title a[href='#/album/1']"  # inside the card: the card is the one stop
    push(b, LEFT_Y, 1)  # the controller in use
    focus(b, title)  # (as the mouse might)
    renders = b.eval("window.__renders")
    tap(b, RB)
    b.wait("Home drawn again", lambda: b.eval(f"window.__renders > {renders} && window.__rendered === '#/'"), 5)
    b.pump(0.2)
    assert b.eval("document.getElementById('player-title').textContent") == "Closer"
    # The same card, by its cover (Home's hero links to the album too: the card is the second such stop).
    assert b.eval(ACTIVE_IS.format(json.dumps(CARD))), b.eval("document.activeElement.outerHTML.slice(0, 100)")
    assert b.eval("!document.activeElement.closest('.hero')")
    quiet(b)


def test_narrow_window_focus(shelf):
    """A phone-width window keeps its layout, but the controller's focus still follows pages."""
    _, b = shelf
    open_app(shelf)
    window(b, 700, 800)
    b.wait("the narrow window", lambda: b.eval("innerWidth === 700"))
    try:
        focus(b, CARD)
        tap(b, A)
        b.wait("the album page", lambda: b.eval("window.__rendered === '#/album/1'"), 5)
        assert not b.eval(IS_ON)
        b.wait("an item focused on it", lambda: b.eval("document.getElementById('view').contains(document.activeElement) "
                                                        "&& document.activeElement !== document.getElementById('view')"), 3)
        tap(b, B)
        b.wait("back on Home", lambda: b.eval("window.__rendered === '#/'"), 5)
        b.wait("the same card focused", lambda: b.eval(ACTIVE_IS.format(json.dumps(CARD))), 3)
    finally:
        window(b)


def test_b_closes_layers(shelf):
    b = open_app(shelf, "#/album/1")
    load_song(b)
    set_console(b, True)
    focus(b, ROW)
    tap(b, X)
    b.wait("the song's menu", lambda: visible(b, "#menu-layer .menu"), 3)
    tap(b, B)
    b.wait("the menu closed", lambda: b.eval("document.getElementById('menu-layer').hidden"), 3)
    assert b.eval(ACTIVE_IS.format(json.dumps(ROW))), "the focus didn't go back to the row"
    tap(b, SELECT)
    b.wait("Now Playing open", lambda: b.eval("!document.getElementById('nowplaying').hidden"), 3)
    b.pump(0.5)  # its opening animation
    tap(b, B)
    b.wait("Now Playing closed", lambda: b.eval("document.getElementById('nowplaying').hidden"), 3)
    assert b.eval("location.hash") == "#/album/1", "B went back instead of closing Now Playing"


EXIT = "dialog.exit-dialog[open]"
EXIT_RAIL = ".tabbar [data-console-exit]"


def test_exit_screen_in_a_browser(shelf):
    """The rail's Exit opens the exit screen. In a browser it starts on Close this tab; a browser
    that won't close the tab gets the screen back saying how to, then Leave console mode works."""
    b = open_app(shelf)
    # A stand-in for a browser that refuses (the real one would close the test's tab).
    b.eval("window.__closes = 0; window.close = () => { window.__closes++; }; true")
    set_console(b, True)
    assert visible(b, EXIT_RAIL), "no Exit in the rail"
    focus(b, EXIT_RAIL)
    tap(b, A)
    b.wait("the exit screen", lambda: visible(b, EXIT), 3)
    assert b.eval("document.activeElement.dataset.exit") == "quit"
    assert "Close this tab" in b.eval("document.activeElement.textContent")
    tap(b, B)
    b.wait("the exit screen closed by B", lambda: not b.eval(f"!!document.querySelector('{EXIT}')"), 3)
    assert b.eval(IS_ON)
    focus(b, EXIT_RAIL)
    tap(b, A)
    b.wait("the exit screen", lambda: visible(b, EXIT), 3)
    tap(b, A)  # Close this tab: refused
    b.wait("the tab asked to close", lambda: b.eval("window.__closes") == 1, 3)
    b.wait("the screen back, saying how", lambda: visible(b, EXIT), 3)
    assert "doesn't let Shelf close this tab" in b.eval(f"document.querySelector('{EXIT}').textContent")
    assert not b.eval(f"!!document.querySelector('{EXIT} [data-exit=quit]')"), "Close offered again"
    assert b.eval("document.activeElement.dataset.exit") == "leave"
    tap(b, A)  # Leave console mode
    b.wait("console mode left", lambda: b.eval(f"!{IS_ON}"), 3)
    assert not b.eval(f"!!document.querySelector('{EXIT}')")
    b.eval("delete window.close, true")


def test_exit_screen_closes_the_desktop_player(shelf):
    """In the desktop player the exit screen starts on Close Shelf, which quits the app. B on Home
    opens it too; B on another page still goes back."""
    b = open_app(shelf)
    b.eval("window.__quits = 0; window.ShelfDesktop = { quit: () => { window.__quits++; } }; true")
    set_console(b, True)
    go(b, "#/albums")
    tap(b, B)
    b.wait("back on Home", lambda: b.eval("location.hash === '#/' || location.hash === ''"), 3)
    assert not b.eval(f"!!document.querySelector('{EXIT}')"), "B on a page opened the exit screen"
    b.wait("Home drawn", lambda: b.eval("window.__rendered === '#/'"), 3)
    tap(b, B)
    b.wait("the exit screen from B on Home", lambda: visible(b, EXIT), 3)
    assert b.eval("document.activeElement.dataset.exit") == "quit"
    tap(b, A)
    b.wait("the app told to quit", lambda: b.eval("window.__quits") == 1, 3)
    b.eval("delete window.ShelfDesktop, true")


@pytest.mark.parametrize("height", [720, 800, 1080])
def test_rail_fits(shelf, height):
    _, b = shelf
    open_app(shelf)
    width = 1920 if height == 1080 else 1280
    window(b, width, height)
    b.wait("the window", lambda: b.eval(f"innerHeight === {height}"))
    set_console(b, True)
    assert visible(b, EXIT_RAIL)
    assert b.eval("(() => { const r = document.querySelector('.tabbar'); return r.scrollHeight <= r.clientHeight; })()"), \
        f"the rail scrolls at {width}x{height}"
    window(b)


def test_player_buttons(shelf):
    b = open_app(shelf, "#/album/1")
    b.eval("(() => { const v = document.getElementById('volume'); v.value = '0.5'; "
           "v.dispatchEvent(new Event('input', { bubbles: true })); })()")
    # A real click plays the first song (sound needs one); the controller takes it from there.
    box = b.eval("(() => { const r = document.querySelector('#view .track-row .t-main').getBoundingClientRect(); "
                 "return [r.left + 10, r.top + r.height / 2]; })()")
    click(b, *box)
    label = "document.getElementById('btn-play').getAttribute('aria-label')"
    title = "document.getElementById('player-title').textContent"
    b.wait("the first song playing", lambda: b.eval(f"{label} === 'Pause'"), 5)
    try:
        tap(b, START)
        b.wait("paused by Start", lambda: b.eval(f"{label} === 'Play'"), 3)
        assert b.eval(title) == "Opening"
        tap(b, RB)
        b.wait("the next song", lambda: b.eval(f"{title} === 'Closer'"), 3)
        tap(b, UP)
        b.wait("the volume up 5 %", lambda: b.eval("document.getElementById('volume').value === '0.55'"), 3)
    finally:
        quiet(b)


def test_y_goes_to_search(shelf):
    b = open_app(shelf)
    tap(b, Y)
    b.wait("the Search page", lambda: b.eval("window.__rendered === '#/search'"), 5)
    assert b.eval(IS_ON)
    assert visible(b, "#search-input"), "no search box to type in (the top bar's is hidden in console mode)"


def test_grab_released_on_b(shelf):
    b = open_app(shelf)
    go(b, "#/mixer")
    set_console(b, True)
    focus(b, "#view .vfader")
    start = b.eval("Number(document.querySelector('#view .vfader').value)")
    ring = "(() => { const s = getComputedStyle(document.querySelector('#view .vfader')); " \
           "return { style: s.outlineStyle, width: s.outlineWidth, offset: s.outlineOffset, color: s.outlineColor }; })()"
    focused = b.eval(ring)
    tap(b, A)
    assert b.eval("document.querySelector('#view .vfader').classList.contains('pad-grab')"), "A didn't grab the fader"
    grabbed = b.eval(ring)
    print("\nfader ring, focused:", focused, "| grabbed:", grabbed)
    assert grabbed != focused, "a grabbed fader looks the same as a focused one"
    assert focused["style"] != "none" and grabbed["color"] == focused["color"], (focused, grabbed)  # the same ring, made more
    push(b, LEFT_Y, -1)  # up
    raised = b.eval("Number(document.querySelector('#view .vfader').value)")
    assert raised > start, (start, raised)
    tap(b, B)
    assert not b.eval("!!document.querySelector('.pad-grab')"), "B didn't let go"
    b.pump(0.5)
    assert b.eval("location.hash") == "#/mixer", "B went back instead of letting go"
    assert b.eval("Number(document.querySelector('#view .vfader').value)") == raised


def test_a_steps_a_select(shelf):
    b = open_app(shelf, "#/console-settings")
    select = "#view select[data-setting='padMove']"
    focus(b, select)
    assert b.eval(f"document.querySelector({json.dumps(select)}).value") == "stick"
    tap(b, A)
    b.wait("Move with: D-pad", lambda: b.eval(f"document.querySelector({json.dumps(select)}).value === 'dpad'"), 3)
    stored = json.loads(b.eval("localStorage.getItem('shelf.settings')"))
    assert stored["padMove"] == "dpad", stored
    tap(b, A)  # round to the first again
    b.wait("Move with: stick", lambda: b.eval(f"document.querySelector({json.dumps(select)}).value === 'stick'"), 3)


def test_empty_page_b_goes_back(shelf):
    b = open_app(shelf)
    go(b, "#/downloads")
    set_console(b, True)
    for axis, value in ((LEFT_X, 1), (LEFT_X, -1), (LEFT_Y, 1), (LEFT_Y, -1)):
        push(b, axis, value)
    tap(b, B)
    b.wait("back on Home", lambda: b.eval("location.hash") == "#/", 3)
    assert b.eval("window.__errors") == []


def test_swap_roles(shelf):
    b = open_app(shelf, "#/album/1", settings={"padMove": "dpad"})
    load_song(b)
    # Every seek the player makes, by the value it sets.
    b.eval("(() => { const d = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'currentTime'); window.__seeks = []; "
           "Object.defineProperty(HTMLMediaElement.prototype, 'currentTime', { configurable: true, get: d.get, "
           "set(v) { window.__seeks.push(v); d.set.call(this, v); } }); })()")
    set_console(b, True)
    focus(b, ROW)
    tap(b, DOWN)  # (a song row is one stop: down to the next)
    b.wait("the D-pad to move the focus", lambda: not b.eval(ACTIVE_IS.format(json.dumps(ROW))), 3)
    assert b.eval("window.__seeks") == [], "the D-pad seeked"
    moved_to = b.eval("document.activeElement.outerHTML.slice(0, 80)")
    push(b, LEFT_X, 1)
    b.wait("the stick to seek", lambda: b.eval("window.__seeks.some((v) => v >= 1)"), 3)
    assert b.eval("document.activeElement.outerHTML.slice(0, 80)") == moved_to, "the stick moved the focus too"
    quiet(b)



# ---------- one stop per card and row, the rail, the player bar ----------

IN_PLAYER = "document.getElementById('player').contains(document.activeElement)"
IN_RAIL = "!!document.activeElement.closest('.tabbar')"
DESCRIBE = ("(() => { const a = document.activeElement; const r = a.getBoundingClientRect(); "
            "return a.outerHTML.slice(0, 90) + ` @${Math.round(r.left)},${Math.round(r.top)}`; })()")


def moved(b, axis, value):
    """One stick move; what has the focus after it."""
    push(b, axis, value)
    return b.eval(DESCRIBE)


SHELVES = "[...document.querySelectorAll('#view .row-shelf')].filter((s) => s.querySelectorAll('.album-card[data-album]').length >= 2)"
COVERS = ".album-card[data-album] .card-art > a"


def test_album_card_is_one_stop(shelf):
    b = open_app(shelf)
    set_console(b, True)
    assert b.eval(f"{SHELVES}.length") >= 2, "Home needs two rows of album cards"
    first = f"{SHELVES}[0].querySelector({json.dumps(COVERS)})"
    push(b, LEFT_Y, 0.9)  # the controller in use
    b.eval(f"{first}.focus()")
    start = b.eval(f"{first}.getBoundingClientRect().left")
    push(b, LEFT_X, 1)  # Right: one press to the next card's cover
    assert b.eval(f"document.activeElement.matches({json.dumps(COVERS)}) && {SHELVES}[0].contains(document.activeElement)"), \
        b.eval(DESCRIBE)
    assert b.eval("document.activeElement.getBoundingClientRect().left") > start
    b.eval(f"{first}.focus()")
    push(b, LEFT_Y, 1)  # Down: one press to a card in the row below
    assert b.eval(f"document.activeElement.matches({json.dumps(COVERS)}) && {SHELVES}[1].contains(document.activeElement)"), \
        b.eval(DESCRIBE)


def test_song_row_is_one_stop(shelf):
    b = open_app(shelf, "#/album/2")
    set_console(b, True)
    b.eval("document.querySelector('#view .track-row .like-btn').click()")  # a liked song's heart stays shown
    rows = "[...document.querySelectorAll('#view .track-row')]"
    b.eval(f"{rows}[0].focus()")
    push(b, LEFT_Y, 0.9)  # the controller in use
    b.eval(f"{rows}[0].focus()")
    for axis, value in ((LEFT_X, 1), (LEFT_X, -1)):  # never into the row's heart, ⋯ or links
        push(b, axis, value)
        assert b.eval(f"!{rows}.some((r) => r !== document.activeElement && r.contains(document.activeElement))"), b.eval(DESCRIBE)
        b.eval(f"{rows}[0].focus()")
    push(b, LEFT_Y, 1)
    assert b.eval(f"document.activeElement === {rows}[1]"), b.eval(DESCRIBE)
    push(b, LEFT_Y, 1)
    assert b.eval(f"document.activeElement === {rows}[2]"), b.eval(DESCRIBE)
    push(b, LEFT_Y, -1)
    assert b.eval(f"document.activeElement === {rows}[1]"), b.eval(DESCRIBE)


def test_x_on_card_opens_menu_with_play(shelf):
    b = open_app(shelf, "#/albums")
    set_console(b, True)
    push(b, LEFT_Y, 1)  # the controller in use
    focus(b, "#view .album-card[data-album] .card-art > a")
    tap(b, X)
    b.wait("the album's menu", lambda: visible(b, "#menu-layer .menu"), 3)
    labels = b.eval("[...document.querySelectorAll('#menu-layer .menu-item')].map((i) => i.textContent.trim())")
    print("\nalbum menu:", labels)
    assert "Play" in labels, labels
    tap(b, B)
    b.wait("the menu closed", lambda: b.eval("document.getElementById('menu-layer').hidden"), 3)


def test_faded_focus_still_moves_on(shelf):
    """The focused item fading out (a sticky bar's Play as the bar hides) still starts the next move."""
    b = open_app(shelf, "#/album/2")
    set_console(b, True)
    rows = "[...document.querySelectorAll('#view .track-row')]"
    push(b, LEFT_Y, 1)  # the controller in use
    b.eval(f"{rows}[1].focus(); {rows}[1].style.opacity = '0'")
    push(b, LEFT_Y, 1)
    b.eval(f"{rows}[1].style.opacity = ''")
    assert b.eval(f"document.activeElement === {rows}[2]"), b.eval(DESCRIBE)


def test_narrow_tab_bar_is_plain(shelf):
    """In a narrow window the tab bar is the bottom navigation, not a rail: Down reaches it and
    Left/Right move along it."""
    _, b = shelf
    open_app(shelf, "#/album/2")
    window(b, 700, 800)
    b.wait("the narrow window", lambda: b.eval("innerWidth === 700"))
    try:
        assert not b.eval(IS_ON)
        push(b, LEFT_Y, 1)  # the controller in use
        b.eval("[...document.querySelectorAll('#view .track-row')].at(-1).focus()")
        seen = []
        for _ in range(12):
            seen.append(moved(b, LEFT_Y, 1))
            if b.eval(IN_RAIL):
                break
        assert b.eval(IN_RAIL), seen
        first = b.eval("document.activeElement.getAttribute('href')")  # the tab under the page's right side
        push(b, LEFT_X, -1)
        assert b.eval(IN_RAIL), b.eval(DESCRIBE)
        assert b.eval("document.activeElement.getAttribute('href')") != first, b.eval(DESCRIBE)
        push(b, LEFT_X, 1)
        assert b.eval("document.activeElement.getAttribute('href')") == first, b.eval(DESCRIBE)
    finally:
        window(b)


def test_x_on_search_card_lists_its_actions(shelf):
    """A card with no menu of its own (a search card): X lists what's inside it, so its ▶ (and the
    rest) stay in the controller's reach; Play from that list plays the album."""
    b = open_app(shelf)
    set_console(b, True)
    b.eval("location.hash = '#/search?q=smoke'")
    b.wait("the search results", lambda: b.eval("!!document.querySelector(\"#view .search-card [data-action='play-album']\")"), 5)
    push(b, LEFT_Y, 1)  # the controller in use
    focus(b, "#view .search-card .search-card-art[href^='#/album/']")
    tap(b, X)
    b.wait("the card's menu", lambda: visible(b, "#menu-layer .menu"), 3)
    labels = b.eval("[...document.querySelectorAll('#menu-layer .menu-item')].map((i) => i.textContent.trim())")
    print("\nsearch card menu:", labels)
    play = [i for i, label in enumerate(labels) if label.startswith("Play")]
    assert play, labels
    assert b.eval("!!document.activeElement.closest('#menu-layer')"), "the menu didn't take the focus"
    for _ in range(play[0]):
        tap(b, DOWN)  # the D-pad moves in a menu
    tap(b, A)
    b.wait("the album playing", lambda: b.eval("document.getElementById('player-title').textContent.startsWith('Smoke Signals')"), 5)
    assert b.eval("document.getElementById('menu-layer').hidden")
    quiet(b)


def test_player_bar_never_focused(shelf):
    b = open_app(shelf, "#/album/1")
    load_song(b)
    quiet(b)
    go(b, "#/")
    set_console(b, True)
    push(b, LEFT_Y, 1)  # the controller in use
    b.eval("document.getElementById('view').scrollTop = 0; document.activeElement.blur()")  # from the top
    seen = []
    for _ in range(40):
        push(b, LEFT_Y, 1)
        seen.append(b.eval(DESCRIBE))
        assert not b.eval(IN_PLAYER), seen
        assert not b.eval(IN_RAIL), seen
    print("\nwalked down:", len(set(seen)), "items, last", seen[-1])
    assert b.eval("document.getElementById('view').contains(document.activeElement)"), seen[-1]


def test_hidden_items_skipped(shelf):
    b = open_app(shelf, "#/albums")
    set_console(b, True)
    focus(b, "#view .card-art a[href='#/album/2']")
    tap(b, A)
    b.wait("the album page", lambda: b.eval("window.__rendered === '#/album/2'"), 5)
    b.wait("an item focused", lambda: b.eval("document.getElementById('view').contains(document.activeElement)"), 3)
    got = b.eval("(() => { const a = document.activeElement; const r = a.getBoundingClientRect(); "
                 "let o = 1; for (let n = a; n; n = n.parentElement) o *= Number(getComputedStyle(n).opacity); "
                 "return { html: a.outerHTML.slice(0, 90), opacity: o, w: r.width, h: r.height, top: r.top, "
                 "play: a.matches('.album-actions [data-action=\"play-list\"]') }; })()")
    print("\nfirst focus on the album page:", got)
    assert got["opacity"] > 0 and got["w"] > 0 and got["h"] > 0 and got["top"] >= 0, got
    assert got["play"], got


def test_rail_only_by_left(shelf):
    b = open_app(shelf, "#/albums")
    set_console(b, True)
    focus(b, "#view .card-art a[href='#/album/2']")
    tap(b, A)
    b.wait("the album page", lambda: b.eval("window.__rendered === '#/album/2'"), 5)
    b.wait("an item focused", lambda: b.eval("document.getElementById('view').contains(document.activeElement)"), 3)
    seen = []
    for _ in range(8):
        seen.append(moved(b, LEFT_Y, 1))
        assert not b.eval(IN_RAIL), seen
    for _ in range(3):
        seen.append(moved(b, LEFT_Y, -1))
        assert not b.eval(IN_RAIL), seen
    # On the Albums grid: Left from a card in the first column goes into the rail, Right comes back to it.
    go(b, "#/albums")
    left = ("[...document.querySelectorAll('#view .album-card[data-album] .card-art > a')]"
            ".reduce((m, a) => a.getBoundingClientRect().left < m.getBoundingClientRect().left ? a : m)")
    b.eval(f"{left}.focus()")
    card = b.eval("document.activeElement.getAttribute('href')")
    for _ in range(3):  # sideways from a card that isn't at the edge stays among the cards
        push(b, LEFT_X, 1)
    push(b, LEFT_X, -1)
    assert not b.eval(IN_RAIL), b.eval(DESCRIBE)
    b.eval(f"{left}.focus()")
    push(b, LEFT_X, -1)
    assert b.eval(IN_RAIL), b.eval(DESCRIBE)
    push(b, LEFT_Y, 1)  # up and down move along the rail
    assert b.eval(IN_RAIL), b.eval(DESCRIBE)
    push(b, LEFT_X, 1)
    assert b.eval("document.activeElement.getAttribute('href')") == card, b.eval(DESCRIBE)
    assert b.eval("document.getElementById('view').contains(document.activeElement)")


# ---------- edges: row ends, uneven rows, page jumps, scrolling, Now Playing, B ----------

IN_STOP = "import(new URL('gamepad.js', document.querySelector('script[type=module]').src).href).then((m) => !!document.activeElement.closest(m.STOP))"  # on a card or song row


def test_row_end_stays(shelf):
    b = open_app(shelf)
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    shelf_ = f"{SHELVES}[0]"
    cards = f"[...{shelf_}.querySelectorAll({json.dumps(COVERS)})]"
    b.eval(f"{cards}.at(-1).focus()")
    push(b, LEFT_X, 1)  # Right at the row's end: not "See all", not the next row
    assert b.eval(f"document.activeElement === {cards}.at(-1)"), b.eval(DESCRIBE)
    push(b, LEFT_X, -1)  # Left inside the row still moves
    assert b.eval(f"document.activeElement === {cards}.at(-2)"), b.eval(DESCRIBE)


def test_uneven_last_row_reachable(shelf):
    b = open_app(shelf, "#/albums")
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    # The grid's rows by their top; the last row is shorter than the one above it.
    rows = b.eval(f"(() => {{ const rows = new Map(); for (const a of document.querySelectorAll('#view {COVERS}')) {{ "
                  "const t = Math.round(a.getBoundingClientRect().top); if (!rows.has(t)) rows.set(t, []); rows.get(t).push(a.getAttribute('href')); } "
                  "return [...rows.values()]; })()")
    print("\nalbum grid rows:", rows)
    assert len(rows) >= 2 and len(rows[-1]) < len(rows[-2]), rows
    b.eval(f"document.querySelector('#view a[href=\"{rows[-2][-1]}\"]').focus()")
    push(b, LEFT_Y, 1)  # nothing below this column: the last row's nearest card
    assert b.eval("document.activeElement.getAttribute('href')") == rows[-1][-1], b.eval(DESCRIBE)


def test_page_jump_lands_on_cards(shelf):
    b = open_app(shelf)
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    b.eval("document.getElementById('view').scrollTop = 0")
    b.eval(f"{SHELVES}[0].querySelector({json.dumps(COVERS)}).focus()")
    # Where the focus is down the page (from the page's top, so scrolling doesn't change it).
    depth = ("(() => { const page = document.querySelector('#view .page') ?? document.getElementById('view'); "
             "return document.activeElement.getBoundingClientRect().top - page.getBoundingClientRect().top; })()")
    screen = b.eval("innerHeight")
    seen, ys = [], [b.eval(depth)]
    for button in (RT, RT, RT, RT, LT, LT, LT, LT):
        tap(b, button)
        seen.append(b.eval(DESCRIBE))
        ys.append(b.eval(depth))
        assert b.eval(IN_STOP), seen
        assert not b.eval(IN_PLAYER) and not b.eval(IN_RAIL), seen
    print("\npage jumps:", [round(y) for y in ys], seen)
    downs, ups = [b - a for a, b in zip(ys[:4], ys[1:5])], [a - b for a, b in zip(ys[4:8], ys[5:9])]
    assert all(d >= 0 for d in downs) and all(u >= 0 for u in ups), ys  # RT never goes up, LT never down
    assert 0.5 * screen <= downs[0] <= 1.3 * screen, ("RT isn't about a screen down", ys, screen)
    assert 0.5 * screen <= ups[0] <= 1.3 * screen, ("LT isn't about a screen up", ys, screen)


def test_one_look_at_the_page_per_move(shelf):
    """A move looks over the items once (a big Albums grid stays quick at a held stick's repeat):
    the focus it makes doesn't look over the page's items all again."""
    b = open_app(shelf, "#/albums")
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    b.eval("document.activeElement.dataset.was = '1'; window.__looks = 0; const was = Element.prototype.checkVisibility; "
           "Element.prototype.checkVisibility = function (...a) { window.__looks++; return was.apply(this, a); }; true")
    push(b, LEFT_Y, 0.9)
    looks = b.eval("window.__looks")
    count = ("(id) => [...document.getElementById(id).querySelectorAll('a[href], button, input, select, textarea, "
             "[tabindex]:not([tabindex=\"-1\"]), iframe')].filter((el) => !el.matches(':disabled') "
             "&& !el.closest('[hidden], [inert], .plugin-overlay')).length")
    items, page = b.eval(f"({count})('app')"), b.eval(f"({count})('view')")
    print(f"\none move: {looks} looks, {items} items, {page} on the page")
    assert b.eval("document.activeElement.dataset.was !== '1' && document.activeElement !== document.body"), "the move went nowhere"
    assert items <= looks < items + page / 2, (looks, items, page)


def test_scroll_then_move_from_view(shelf):
    b = open_app(shelf)
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    view = "document.getElementById('view')"
    b.eval(f"{view}.scrollTop = 0")
    b.eval(f"document.querySelector('#view {COVERS}').focus()")  # Home's first card, at the top
    b.eval("__stick(3, 1)")  # the right stick down to the bottom of Home
    b.wait("the bottom", lambda: b.eval(f"{view}.scrollTop >= {view}.scrollHeight - {view}.clientHeight - 1"), 5)
    b.eval("__stick(3, 0)")
    b.pump(0.2)
    assert b.eval("document.activeElement.getBoundingClientRect().bottom < 0"), "the focus is still in sight"
    scrolled = b.eval(f"{view}.scrollTop")
    push(b, LEFT_Y, 1)
    box = b.eval("(() => { const r = document.activeElement.getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; })()")
    print("\nscrolled to", scrolled, "then moved to", b.eval(DESCRIBE), "view at", b.eval(f"{view}.scrollTop"))
    assert box[0] >= 0 and box[1] <= box[2], ("the focus is out of sight", box)
    assert b.eval(f"{view}.scrollTop") >= scrolled - 2, "the move scrolled back to where the focus was"
    assert b.eval(IN_STOP), b.eval(DESCRIBE)


def test_now_playing_close_restores_focus(shelf):
    b = open_app(shelf, "#/album/2")
    load_song(b)
    quiet(b)
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    rows = "[...document.querySelectorAll('#view .track-row')]"
    for close in (B, SELECT):
        b.eval(f"{rows}[2].focus()")
        tap(b, SELECT)
        b.wait("Now Playing open", lambda: b.eval("!document.getElementById('nowplaying').hidden"), 3)
        b.pump(0.5)  # its opening animation (it takes the focus)
        tap(b, close)
        b.wait("Now Playing closed", lambda: b.eval("document.getElementById('nowplaying').hidden"), 3)
        b.pump(0.3)
        assert b.eval(f"document.activeElement === {rows}[2]"), (close, b.eval(DESCRIBE))


def test_b_on_first_page_goes_home(shelf):
    server, _ = shelf
    b = open_app(shelf, "#/albums")  # opened straight on a page: nothing in the app to go back to
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    tap(b, B)
    b.wait("Home", lambda: b.eval("window.__rendered === '#/'"), 5)
    assert b.eval("location.href") == server.base + "/#/", b.eval("location.href")
    tap(b, B)  # on Home: nothing
    b.pump(0.5)
    assert b.eval("location.href") == server.base + "/#/", b.eval("location.href")


def test_up_from_first_song_reaches_play(shelf):
    b = open_app(shelf, "#/album/2")
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    b.eval("document.querySelector('#view .track-row').focus()")
    push(b, LEFT_Y, -1)
    assert b.eval("document.activeElement.matches('.album-actions [data-action=\"play-list\"]')"), b.eval(DESCRIBE)


def test_search_reaches_the_songs(shelf):
    """Down from the box: the first filter, then the top result; Right from it: the first song, and Down
    goes through every song in order, then on to the next section."""
    b = open_app(shelf)
    set_console(b, True)
    b.eval("location.hash = '#/search?q=tide'")
    b.wait("the search results", lambda: b.eval("document.querySelectorAll('#view .search-top-songs .track-row').length >= 4"), 5)
    push(b, LEFT_Y, 0.9)  # the controller in use
    b.eval("document.getElementById('search-input').focus()")
    push(b, LEFT_Y, 1)
    assert b.eval("document.activeElement.matches('.chip') && !document.activeElement.previousElementSibling"), b.eval(DESCRIBE)
    push(b, LEFT_Y, 1)
    assert b.eval("!!document.activeElement.closest('.search-top-result')"), b.eval(DESCRIBE)
    push(b, LEFT_X, 1)
    songs = "[...document.querySelectorAll('#view .search-top-songs .track-row')]"
    for i in range(b.eval(f"{songs}.length")):
        if i:
            push(b, LEFT_Y, 1)
        assert b.eval(f"document.activeElement === {songs}[{i}]"), (i, b.eval(DESCRIBE))
    push(b, LEFT_Y, 1)
    assert b.eval("!document.activeElement.closest('.search-top') && document.getElementById('view').contains(document.activeElement)"), \
        b.eval(DESCRIBE)


# ---------- the on-screen keyboard (osk.js) ----------

FIELD = "document.getElementById('search-input')"
ON_KEY = "(() => { const a = document.activeElement; return !!a && a.localName === 'button' && !!a.closest('#osk'); })()"


def open_keyboard(shelf):
    """Home, then Y: the Search page with the keyboard open on its box."""
    b = open_app(shelf)
    tap(b, Y)
    b.wait("the Search page", lambda: b.eval("window.__rendered === '#/search'"), 5)
    b.wait("the keyboard", lambda: visible(b, "#osk"), 3)
    return b


def key_shown(b, ch):
    return b.eval(f"!!document.querySelector({json.dumps(f'#osk [data-key={json.dumps(ch)}]')})")


def keys(b, text):
    """Types `text` by clicking the keyboard's keys (as A on each would), with RT to the other page
    (letters, or digits and symbols) for a key that isn't on this one."""
    for ch in text:
        if not key_shown(b, ch):
            tap(b, RT)
            assert key_shown(b, ch), f"{ch!r} on neither page"
        b.eval(f"document.querySelector({json.dumps(f'#osk [data-key={json.dumps(ch)}]')}).click()")


FOCUSED_KEY = "document.activeElement.dataset.key ?? document.activeElement.dataset.osk"


def test_y_opens_search_keyboard(shelf):
    b = open_keyboard(shelf)
    assert b.eval("location.hash").startswith("#/search")
    assert b.eval(ON_KEY), b.eval("document.activeElement.outerHTML.slice(0, 80)")
    assert b.eval("document.activeElement.dataset.key") == "q", "not on the first letter key"
    assert b.eval(f"document.activeElement !== {FIELD}"), "the field took the focus (a system keyboard would show)"
    # docked at the bottom, under the search box
    box = b.eval("(() => { const k = document.getElementById('osk').getBoundingClientRect(); "
                 f"const f = {FIELD}.getBoundingClientRect(); "
                 "return { top: k.top, bottom: k.bottom, field: f.bottom, h: innerHeight }; })()")
    print("\nkeyboard:", box)
    assert abs(box["bottom"] - box["h"]) <= 1 and box["field"] <= box["top"], box
    text = b.eval("document.getElementById('osk').textContent")
    for label in ("Space", "Clear", "Search"):
        assert label in text, label
    for ch in "qwertyuiopasdfghjklzxcvbnm1234567890',.-/":  # the number row is always there
        assert key_shown(b, ch), ch
    for ch in "&:@_!?":  # on the symbols page (RT), not this one
        assert not key_shown(b, ch), ch
    assert b.eval("document.querySelectorAll('#osk .osk-board .osk-row').length") == 5, "numbers, three of letters, Space's"


def test_typing_searches(shelf):
    b = open_keyboard(shelf)
    tap(b, A)  # A types the key it's on (q)
    b.wait("q typed", lambda: b.eval(f"{FIELD}.value") == "q", 3)
    tap(b, X)
    keys(b, "open")
    assert b.eval(f"{FIELD}.value") == "open"
    b.wait("a result", lambda: "Opening" in b.eval("document.getElementById('search-results').textContent"), 5)
    assert b.eval(ON_KEY), "typing lost the keyboard's focus"
    b.eval("document.querySelector('#osk [data-osk=clear]').click()")
    keys(b, "ac/dc guns n' roses p!nk mr. jay-z & co: a@b_c?")  # what names and addresses need
    assert b.eval(f"{FIELD}.value") == "ac/dc guns n' roses p!nk mr. jay-z & co: a@b_c?"
    assert b.eval("window.__errors") == []


def test_keyboard_buttons(shelf):
    b = open_keyboard(shelf)
    keys(b, "ab")
    tap(b, X)
    assert b.eval(f"{FIELD}.value") == "a", "X didn't remove the last letter"
    tap(b, Y)
    assert b.eval(f"{FIELD}.value") == "a ", "Y didn't add a space"
    assert visible(b, "#osk") and b.eval("location.hash").startswith("#/search"), "Y did its usual job too"
    tap(b, LB)
    keys(b, "c")
    assert b.eval(f"{FIELD}.value") == "ac ", "LB then a letter didn't go before the last character"
    tap(b, RB)
    keys(b, "d")
    assert b.eval(f"{FIELD}.value") == "ac d"
    b.eval("document.querySelector('#osk [data-osk=backspace]').click()")  # ⌫
    assert b.eval(f"{FIELD}.value") == "ac "
    b.eval("document.querySelector('#osk [data-osk=clear]').click()")
    assert b.eval(f"{FIELD}.value") == ""
    keys(b, "ab")
    b.eval(f"window.__enter = 0; {FIELD}.addEventListener('keydown', (e) => {{ if (e.key === 'Enter') window.__enter++; }})")
    tap(b, START)  # Done (Search): Enter, then closed
    assert b.eval("window.__enter") == 1, "Start didn't send Enter"
    b.wait("the keyboard closed", lambda: not b.eval("!!document.getElementById('osk')"), 3)
    assert b.eval(f"{FIELD}.value") == "ab"
    assert b.eval("document.getElementById('btn-play').getAttribute('aria-label')") == "Play", "Start played too"


def test_keyboard_wraps(shelf):
    b = open_keyboard(shelf)
    assert b.eval("document.activeElement.dataset.key") == "q"
    tap(b, LEFT)  # the D-pad moves while the keyboard is open (it seeks otherwise); round to the side column
    b.wait("on the cursor key", lambda: b.eval(FOCUSED_KEY) == "right", 3)
    tap(b, RIGHT)
    b.wait("back on q", lambda: b.eval("document.activeElement.dataset.key") == "q", 3)
    push(b, LEFT_Y, 1)  # down: a
    b.wait("on a", lambda: b.eval("document.activeElement.dataset.key") == "a", 3)
    tap(b, UP)  # q
    b.wait("on q", lambda: b.eval("document.activeElement.dataset.key") == "q", 3)
    tap(b, UP)  # the number row
    b.wait("on 1", lambda: b.eval("document.activeElement.dataset.key") == "1", 3)
    tap(b, UP)  # no suggestions yet: round to the bottom row
    b.wait("on the bottom row", lambda: b.eval("document.activeElement.closest('.osk-row') === "
                                                "[...document.querySelectorAll('#osk .osk-board .osk-row')].at(-1)"), 3)
    assert b.eval(ON_KEY)


def test_lt_types_capitals(shelf):
    """LT: capitals on (the keys show them, typing follows) until LT again, like caps lock."""
    b = open_keyboard(shelf)
    tap(b, RIGHT)  # w
    tap(b, LT)
    assert b.eval("document.activeElement.dataset.key") == "W", "the focus left its key, or no capitals"
    assert b.eval("document.activeElement.textContent") == "W"
    assert not key_shown(b, "q") and key_shown(b, "Q")
    assert b.eval("location.hash").startswith("#/search") and b.eval(ON_KEY), "LT did its usual job too"
    tap(b, A)
    keys(b, "BC")
    tap(b, Y)
    keys(b, "D")  # still on after a space
    assert b.eval(f"{FIELD}.value") == "WBC D"
    tap(b, LT)
    assert b.eval("document.activeElement.dataset.key") == "w"
    keys(b, "e")
    assert b.eval(f"{FIELD}.value") == "WBC De"
    tap(b, B)


def test_rt_symbols_page(shelf):
    """RT: the other symbols in place of the letters (the number row stays), and back, the focus
    on the same row and column."""
    b = open_keyboard(shelf)
    tap(b, RIGHT)  # w
    tap(b, RT)
    assert b.eval("document.activeElement.dataset.key") == "@", b.eval(FOCUSED_KEY)
    for ch in "1234567890&:@_!?":
        assert key_shown(b, ch), ch
    assert not key_shown(b, "q")
    assert b.eval("location.hash").startswith("#/search") and b.eval(ON_KEY), "RT did its usual job too"
    tap(b, DOWN)
    typed = b.eval("document.activeElement.dataset.key")
    tap(b, A)
    assert b.eval(f"{FIELD}.value") == typed
    tap(b, RT)  # back: letters, the same place
    assert b.eval("document.activeElement.dataset.key") == "s", b.eval(FOCUSED_KEY)
    tap(b, DOWN)  # z (the caps key is first on that row)
    assert b.eval("document.activeElement.dataset.key") == "z", b.eval(FOCUSED_KEY)
    tap(b, RT)
    assert b.eval("document.activeElement.closest('.osk-row') === document.querySelectorAll('#osk .osk-board .osk-row')[3]"), \
        b.eval(FOCUSED_KEY)
    b.eval("document.querySelector('#osk [data-osk=clear]').focus()")  # the side column stays itself
    tap(b, RT)
    assert b.eval(FOCUSED_KEY) == "clear"
    tap(b, B)


def test_keyboard_side_column(shelf):
    """The action keys sit in a column on the right: ⌫ beside the numbers, the cursor keys beside
    q–p, Clear beside a–l, Done at the bottom."""
    b = open_keyboard(shelf)
    rows = "[...document.querySelectorAll('#osk .osk-board .osk-row')]"
    for i, name in ((0, "backspace"), (1, "left"), (1, "right"), (2, "clear"), (4, "done")):
        assert b.eval(f"!!{rows}[{i}].querySelector('.osk-side [data-osk={name}]')"), name
    keys(b, "ab")
    b.eval("document.querySelector('#osk [data-osk=left]').focus()")
    tap(b, A)  # the cursor one back
    keys(b, "c")
    assert b.eval(f"{FIELD}.value") == "acb"
    tap(b, B)


def test_keyboard_button_names(shelf):
    """The keys name the controller's own buttons: Xbox's, or PlayStation's for a Sony pad."""
    b = open_keyboard(shelf)
    names = "(() => Object.fromEntries([...document.querySelectorAll('#osk .osk-glyph')].map((g) => [g.closest('button').dataset.osk, g.textContent])))()"
    assert b.eval(names) == {"backspace": "X", "left": "LB", "right": "RB", "caps": "LT", "page": "RT", "space": "Y", "done": "Start"}
    tap(b, B)
    b.wait("the keyboard closed", lambda: not b.eval("!!document.getElementById('osk')"), 3)
    b.eval("__pad.id = 'DualSense Wireless Controller (STANDARD GAMEPAD Vendor: 054c Product: 0ce6)', true")
    try:
        tap(b, A)  # open again on the field
        b.wait("the keyboard again", lambda: visible(b, "#osk"), 3)
        assert b.eval(names) == {"backspace": "□", "left": "L1", "right": "R1", "caps": "L2", "page": "R2", "space": "△",
                                 "done": "OPTIONS"}
    finally:
        b.eval("__pad.id = 'Test pad (STANDARD GAMEPAD)', true")
    tap(b, B)


def test_keyboard_suggests_words(shelf):
    """Names from the library finish the word: up from the numbers to them, A to take one."""
    b = open_keyboard(shelf)
    keys(b, "op")
    b.wait("a suggestion", lambda: b.eval("[...document.querySelectorAll('#osk .osk-suggest')].some((s) => s.textContent === 'Opening')"), 5)
    b.eval("document.querySelector('#osk [data-key=\"1\"]').focus()")
    tap(b, UP)
    assert b.eval("document.activeElement.classList.contains('osk-suggest')"), b.eval("document.activeElement.outerHTML")
    b.eval("[...document.querySelectorAll('#osk .osk-suggest')].find((s) => s.textContent === 'Opening').focus()")
    tap(b, A)
    assert b.eval(f"{FIELD}.value") == "Opening"
    assert b.eval(ON_KEY), "taking a suggestion lost the keyboard's focus"
    tap(b, B)


def test_suggestion_takes_the_words_it_starts_with(shelf):
    """"metal ch" and "Metal Church": the name in place of both words, and not offered again."""
    b = open_app(shelf, "#/downloads")
    b.eval("(() => { const i = document.createElement('input'); i.id = 'name-field'; "
           "document.querySelector('#view .page').prepend(i); const f = window.fetch; "
           "window.fetch = (u, ...r) => String(u).includes('api/words?') "
           "? Promise.resolve(new Response(JSON.stringify({ words: ['Metal Church'] }), { headers: { 'Content-Type': 'application/json' } })) "
           ": f(u, ...r); })()")
    a_on(b, "#name-field")
    keys(b, "metal ch")
    b.wait("the suggestion", lambda: b.eval("document.querySelectorAll('#osk .osk-suggest').length") == 1, 3)
    b.eval("document.querySelector('#osk .osk-suggest').click()")
    assert b.eval("document.getElementById('name-field').value") == "Metal Church"
    b.pump(0.5)
    assert b.eval("document.querySelectorAll('#osk .osk-suggest').length") == 0, "offered what's already there"
    tap(b, B)


def test_no_suggestions_for_a_password(shelf):
    b = open_app(shelf, "#/downloads")
    b.eval("(() => { const i = document.createElement('input'); i.type = 'password'; i.id = 'pw-field'; "
           "document.querySelector('#view .page').prepend(i); window.__asked = 0; const f = window.fetch; "
           "window.fetch = (u, ...r) => { if (String(u).includes('api/words?')) window.__asked++; return f(u, ...r); }; })()")
    a_on(b, "#pw-field")
    keys(b, "open")
    b.pump(0.6)
    assert b.eval("document.querySelectorAll('#osk .osk-suggest').length") == 0
    assert b.eval("window.__asked") == 0, "asked the server about a password"
    tap(b, B)


def test_keyboard_height(shelf):
    """Short enough to leave the page in sight: at most half of a 1280×800 window (40 % until the
    console layout's number row and suggestions, owner 2026-12-13)."""
    b = open_keyboard(shelf)
    for page in ("letters", "symbols"):
        h = b.eval("document.getElementById('osk').getBoundingClientRect().height")
        print(f"\nkeyboard height ({page}):", h)
        assert h <= 0.5 * 800, (page, h)
        tap(b, RT)
    tap(b, B)


def test_keyboard_closes_on_mouse(shelf):
    b = open_keyboard(shelf)
    keys(b, "ab")
    time.sleep(0.3)  # not the controller's own click
    click(b, 800, 250)
    b.wait("the keyboard closed", lambda: not b.eval("!!document.getElementById('osk')"), 3)
    assert not b.eval(IS_ON)
    assert b.eval(f"{FIELD}.value") == "ab"


def test_b_closes_keyboard_first(shelf):
    b = open_keyboard(shelf)
    keys(b, "ab")
    tap(b, B)
    b.wait("the keyboard closed", lambda: not b.eval("!!document.getElementById('osk')"), 3)
    b.pump(0.5)
    assert b.eval("location.hash").startswith("#/search"), "B went back too"
    assert b.eval(f"{FIELD}.value") == "ab"
    assert b.eval(f"document.activeElement !== {FIELD}"), "the field took the focus in console mode"
    tap(b, A)  # the controller is still on the field: A opens the keyboard again
    b.wait("the keyboard again", lambda: visible(b, "#osk"), 3)
    tap(b, B)


def test_select_while_typing_does_nothing(shelf):
    """Select with the keyboard open doesn't open Now Playing underneath it."""
    b = open_app(shelf, "#/album/1")
    load_song(b)
    quiet(b)
    tap(b, Y)
    b.wait("the keyboard", lambda: visible(b, "#osk"), 5)
    tap(b, SELECT)
    b.pump(0.3)
    assert b.eval("document.getElementById('nowplaying').hidden"), "Select opened Now Playing under the keyboard"
    assert visible(b, "#osk") and b.eval(ON_KEY), "the keyboard lost the focus"
    tap(b, B)
    b.wait("the keyboard closed", lambda: not b.eval("!!document.getElementById('osk')"), 3)
    tap(b, SELECT)  # without it, Select opens Now Playing as ever
    b.wait("Now Playing open", lambda: b.eval("!document.getElementById('nowplaying').hidden"), 3)
    tap(b, SELECT)
    b.wait("Now Playing closed", lambda: b.eval("document.getElementById('nowplaying').hidden"), 3)


def test_keyboard_closes_on_page_change(shelf):
    b = open_keyboard(shelf)
    go(b, "#/album/1")
    assert not b.eval("!!document.getElementById('osk')"), "the keyboard stayed open on another page"



def a_on(b, selector):
    """The controller on `selector` (a field), then A: the keyboard opens on it."""
    set_console(b, True)
    push(b, LEFT_Y, 1)  # the controller in use
    focus(b, selector)
    tap(b, A)
    b.wait("the keyboard", lambda: visible(b, "#osk"), 3)


def above_keyboard(b, selector):
    return b.eval(f"(() => {{ const f = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); "
                  "const k = document.getElementById('osk').getBoundingClientRect(); "
                  "return { field: f.bottom, keyboard: k.top, fieldTop: f.top }; })()")


def test_keyboard_uncovers_low_field(shelf):
    """A field at the very bottom of a short page is lifted above the keys."""
    b = open_app(shelf, "#/downloads")
    b.eval("(() => { const i = document.createElement('input'); i.id = 'low-field'; "
           "document.querySelector('#view .page').append(i); document.getElementById('view').scrollTop = 1e6; })()")
    a_on(b, "#low-field")
    box = above_keyboard(b, "#low-field")
    print("\nlow field:", box)
    assert box["field"] <= box["keyboard"] and box["fieldTop"] >= 0, box
    tap(b, B)
    b.wait("the keyboard closed", lambda: not b.eval("!!document.getElementById('osk')"), 3)
    assert b.eval("document.getElementById('view').style.paddingBottom") == "", "the room for the keys stayed"


def test_keyboard_uncovers_dialog_field(shelf):
    """A field low in a dialog: the dialog is lifted above the keys."""
    b = open_app(shelf)
    b.eval("(() => { const d = document.createElement('dialog'); d.className = 'dialog'; d.id = 'test-dialog'; "
           "d.innerHTML = '<form method=dialog><h2>Name it</h2><p style=\"height: 260px\">Words.</p>"
           "<label class=field>Name<input id=dialog-field></label></form>'; "
           "document.body.append(d); d.showModal(); })()")
    try:
        a_on(b, "#dialog-field")
        box = above_keyboard(b, "#dialog-field")
        print("\ndialog field:", box)
        assert box["field"] <= box["keyboard"] and box["fieldTop"] >= 0, box
        keys(b, "ab")
        assert b.eval("document.getElementById('dialog-field').value") == "ab"
        tap(b, B)
        b.wait("the keyboard closed", lambda: not b.eval("!!document.getElementById('osk')"), 3)
        assert b.eval("document.getElementById('test-dialog').style.marginBottom") == "", "the dialog stayed lifted"
    finally:
        b.eval("document.getElementById('test-dialog')?.remove()")


def test_done_submits_a_form(shelf):
    """Done in a form's field does what Enter does there: the form is sent (unless the field's
    own Enter handler took it)."""
    b = open_app(shelf)
    b.eval("(() => { const d = document.createElement('dialog'); d.className = 'dialog'; d.id = 'test-dialog'; "
           "d.innerHTML = '<form method=dialog><label class=field>Name<input id=dialog-field></label>"
           "<label class=field>Other<input id=own-enter></label><button>Create</button></form>'; "
           "window.__submits = 0; d.querySelector('form').addEventListener('submit', (e) => { window.__submits++; e.preventDefault(); }); "
           "d.querySelector('#own-enter').addEventListener('keydown', (e) => { if (e.key === 'Enter') e.preventDefault(); }); "
           "document.body.append(d); d.showModal(); })()")
    try:
        a_on(b, "#own-enter")
        keys(b, "x")
        tap(b, START)
        b.wait("the keyboard closed", lambda: not b.eval("!!document.getElementById('osk')"), 3)
        assert b.eval("window.__submits") == 0, "sent although the field's own Enter took it"
        a_on(b, "#dialog-field")
        keys(b, "ab")
        tap(b, START)  # Done
        b.wait("the form sent", lambda: b.eval("window.__submits") == 1, 3)
        assert not b.eval("!!document.getElementById('osk')")
        assert b.eval("document.getElementById('dialog-field').value") == "ab"
    finally:
        b.eval("document.getElementById('test-dialog')?.remove()")


def test_keyboard_number_field(shelf):
    """In a number field the keys that would make it no number do nothing (rather than empty it)."""
    b = open_app(shelf, "#/downloads")
    b.eval("(() => { const i = document.createElement('input'); i.type = 'number'; i.id = 'num-field'; "
           "document.querySelector('#view .page').prepend(i); })()")
    a_on(b, "#num-field")
    keys(b, "1.a5-x")
    assert b.eval("document.getElementById('num-field').value") == "1.5"
    tap(b, Y)  # a space: no
    assert b.eval("document.getElementById('num-field').value") == "1.5"
    b.eval("document.querySelector('#osk [data-osk=clear]').click()")
    keys(b, "-2")
    assert b.eval("document.getElementById('num-field').value") == "-2"
    tap(b, B)


# ---------- the console look (style.css) ----------

def box(b, selector):
    """Where `selector` is on screen (screen pixels, after the zoom): [left, top, right, bottom]."""
    return b.eval(f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); "
                  "return [r.left, r.top, r.right, r.bottom]; })()")


def open_now_playing(b):
    tap(b, SELECT)
    b.wait("Now Playing open", lambda: b.eval("!document.getElementById('nowplaying').hidden"), 3)
    b.pump(0.5)  # its opening animation


@pytest.mark.parametrize("size", [(1920, 1080), (1280, 720)])
def test_now_playing_fits(shelf, size):
    """Sideways on a TV: the cover on the left, the rest on the right, nothing off screen, no scrolling;
    the pad goes from the seek bar down to the buttons and from the bottom row up to them."""
    width, height = size
    b = open_app(shelf, "#/album/2")
    load_song(b)
    quiet(b)
    set_console(b, True)
    window(b, width, height)
    push(b, LEFT_Y, 0.9)  # the controller in use
    open_now_playing(b)
    for sel in ("#np-deck", "#np-close", "#np-title", "#np-seek", "#np-play", "#np-lyrics-btn", "#np-queue"):
        r = box(b, sel)
        assert r[0] >= 0 and r[1] >= 0 and r[2] <= width + 0.5 and r[3] <= height + 0.5, (sel, r, size)
    deck, seek = box(b, "#np-deck"), box(b, "#np-seek")
    assert deck[2] <= seek[0], ("not side by side", deck, seek)
    assert deck[3] - deck[1] >= height * 0.6, ("the cover is small", deck, size)
    assert b.eval("(() => { const n = document.getElementById('nowplaying'); return n.scrollHeight <= n.clientHeight + 1; })()")
    b.eval("document.getElementById('np-deck').dataset.playing = 'true'")  # the disc out (as while playing)
    b.pump(1)
    disc = box(b, "#np-deck .disc")
    assert disc[0] >= 0 and disc[2] <= seek[0], ("the disc runs into the right side", disc, seek)
    b.eval("document.getElementById('np-deck').dataset.playing = 'false'")
    focus(b, "#np-close")  # down the right side: Close, the artist, the seek bar, the buttons
    push(b, LEFT_Y, 1)
    assert b.eval("!!document.activeElement.closest('#np-artist')"), b.eval(DESCRIBE)
    push(b, LEFT_Y, 1)
    assert b.eval("document.activeElement.id") == "np-seek", b.eval(DESCRIBE)
    push(b, LEFT_Y, 1)
    assert b.eval("!!document.activeElement.closest('.np-controls')"), b.eval(DESCRIBE)
    focus(b, "#np-lyrics-btn")
    push(b, LEFT_Y, -1)
    assert b.eval("!!document.activeElement.closest('.np-controls')"), b.eval(DESCRIBE)
    tap(b, B)
    b.wait("Now Playing closed", lambda: b.eval("document.getElementById('nowplaying').hidden"), 3)


def test_now_playing_normal_unchanged(shelf):
    b = open_app(shelf, "#/album/2")
    load_song(b)
    quiet(b)
    b.eval("document.getElementById('open-now-art').click()")
    b.wait("Now Playing open", lambda: b.eval("!document.getElementById('nowplaying').hidden"), 3)
    assert b.eval("getComputedStyle(document.querySelector('.np-inner')).flexDirection") == "column"
    assert b.eval("getComputedStyle(document.querySelector('.np-inner')).maxWidth") == "560px"
    b.eval("document.getElementById('np-close').click()")


def test_focus_ring_visible_on_white(shelf):
    """4 px of cobalt with a light ring around it (seen on white buttons and dark covers alike);
    a held slider's ring doubled and thicker."""
    b = open_app(shelf, "#/album/2")
    set_console(b, True)
    push(b, LEFT_Y, 0.9)  # the controller in use
    b.eval("document.querySelector('.album-actions [data-action=\"shuffle-list\"]').focus({ focusVisible: true })")
    # widths on screen: the computed width is before the zoom, rounded to whole screen pixels
    # (4 px × 1.35 shows as 5; the old 3 px ring showed as 4)
    style = b.eval("(() => { const a = document.activeElement, s = getComputedStyle(a); "
                   "return [s.outlineStyle, parseFloat(s.outlineWidth) * a.currentCSSZoom, s.boxShadow]; })()")
    print("\nring:", style)
    assert style[0] == "solid" and style[1] >= 4.9, style
    assert "255, 255, 255" in style[2], style  # the light outer ring
    b.eval("document.getElementById('volume').classList.add('pad-grab')")
    grab = b.eval("(() => { const v = document.getElementById('volume'), s = getComputedStyle(v); "
                  "return [s.outlineStyle, parseFloat(s.outlineWidth) * v.currentCSSZoom]; })()")
    b.eval("document.getElementById('volume').classList.remove('pad-grab')")
    assert grab[0] == "double" and grab[1] >= 11.9, grab  # was 7 px (9 on screen)


def test_rail_fits_720(shelf):
    b = open_app(shelf)
    set_console(b, True)
    window(b, 1280, 720)
    b.pump(0.2)
    rail = box(b, ".tabbar")
    links = b.eval("[...document.querySelectorAll('.tabbar a')].filter((a) => a.checkVisibility())"
                   ".map((a) => { const r = a.getBoundingClientRect(); return [r.top, r.bottom]; })")
    assert b.eval("(() => { const t = document.querySelector('.tabbar'); return t.scrollHeight <= t.clientHeight; })()"), (rail, links)
    assert links[0][0] >= rail[1] and links[-1][1] <= rail[3], (rail, links)
    b.eval("document.querySelector('.tabbar a[data-nav=\"console-settings\"]').focus({ focusVisible: true })")
    assert b.eval("document.querySelector('.tabbar').scrollTop") == 0
    assert box(b, ".tabbar a")[1] >= rail[1], "Home is cut at the top"
    # the whole ring shows (the rail clips what's outside it): how far it reaches past the item
    # (outline and light band, before the zoom), and that much room round each end item
    for sel in (".tabbar a", ".tabbar a[data-nav=\"console-settings\"]"):
        b.eval(f"document.querySelector({json.dumps(sel)}).focus({{ focusVisible: true }})")
        ring = b.eval("(() => { const a = document.activeElement, s = getComputedStyle(a); "
                      "const outline = parseFloat(s.outlineOffset) + parseFloat(s.outlineWidth); "
                      "const band = s.boxShadow.includes('inset') ? 0 : parseFloat(s.boxShadow.split(') ')[1].split(' ')[3]); "
                      "return Math.max(0, outline, band) * a.currentCSSZoom; })()")
        r = box(b, sel)
        assert (r[0] - ring >= rail[0] - 0.5 and r[1] - ring >= rail[1] - 0.5
                and r[2] + ring <= rail[2] + 0.5 and r[3] + ring <= rail[3] + 0.5), ("the ring is cut", sel, r, rail)


# The text in sight that reads smaller than 20 px on screen (the zoom counted): "text, its size".
SMALL_TEXT = """(() => {
  const out = [];
  const roots = [...document.querySelectorAll('#view, #player, .tabbar, #nowplaying:not([hidden])')];
  for (const root of roots) for (const el of [root, ...root.querySelectorAll('*')]) {
    if (!el.checkVisibility({ visibilityProperty: true, opacityProperty: true })) continue;
    if (el.closest('.sr-only, [aria-hidden="true"], iframe, .np-lyrics, .ly-root')) continue;
    const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.data).join('').trim();
    if (!text) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth) continue;
    const px = parseFloat(getComputedStyle(el).fontSize) * el.currentCSSZoom;
    if (px < 19.5) out.push(`${text.slice(0, 30)} ${px.toFixed(1)}px (${el.className || el.localName})`);
  }
  return [...new Set(out)];
})()"""


def test_text_readable_at_1080(shelf):
    b = open_app(shelf, "#/album/2")
    load_song(b)
    quiet(b)
    set_console(b, True)
    window(b, 1920, 1080)
    push(b, LEFT_Y, 0.9)  # the controller in use
    pid = b.eval("import(new URL('api.js', document.querySelector('script[type=module]').src).href).then(async ({ api }) => { const p = await api.createPlaylist({ name: 'Readable' }); "
                 "await api.addToPlaylist(p.id, [3, 4, 5]); return p.id; })")
    artist = b.eval("document.querySelector('#view a[href^=\"#/artist/\"]').getAttribute('href')")
    small = {}
    for page in ("#/", "#/albums", "#/album/2", artist, "#/artists", "#/playlists",
                 f"#/playlist/{pid}", "#/queue", "#/podcasts", "#/console-settings", "#/search"):
        go(b, page)
        b.pump(0.3)
        small[page] = b.eval(SMALL_TEXT)
    b.eval("(() => { const i = document.getElementById('search-input'); i.value = 'tide'; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    b.wait("results", lambda: b.eval("!!document.querySelector('#view .track-row')"), 5)
    small["search results"] = b.eval(SMALL_TEXT)
    open_now_playing(b)
    small["now playing"] = b.eval(SMALL_TEXT)
    tap(b, B)
    print("\nsmall text:", small)
    assert not any(small.values()), small


HEAVY = ("[...document.querySelectorAll('a[href^=\"#/stats\"], a[href^=\"#/wrapped\"], a[href^=\"#/requests\"], "
         "a[href^=\"#/admin\"], a[href^=\"#/store\"], [data-action=\"pl-import\"], [data-action=\"pl-new\"], "
         "[data-action=\"pl-make\"], [data-action=\"pl-smart-new\"], [data-action=\"pl-findmore\"], "
         "[data-action=\"pl-addpanel\"], [data-action=\"pl-add\"], [data-action=\"pl-edit\"], "
         "[data-action=\"pl-missing-remove\"], [data-action=\"request-release\"]')]"
         ".filter((a) => a.checkVisibility() && a.getBoundingClientRect().width > 0).map((a) => a.outerHTML.slice(0, 80))")


def test_no_heavy_links_in_console(shelf):
    """Your listening, Requests, Admin, the plugin store and playlist editing are a mouse away: none
    of them shows on the console pages (in the normal layout they all do)."""
    b = open_app(shelf)
    pid = b.eval("import(new URL('api.js', document.querySelector('script[type=module]').src).href).then(async ({ api }) => { const p = await api.createPlaylist({ name: 'Console' }); "
                 "await api.addToPlaylist(p.id, [3, 4, 5]); return p.id; })")
    go(b, f"#/playlist/{pid}")
    b.wait("Recommended", lambda: b.eval("!!document.querySelector('#pl-recs-list [data-action=\"pl-add\"], #pl-recs-list .page-sub:not(:empty)')"), 5)
    assert b.eval(f"{HEAVY}.length"), "the playlist page has no editing to hide"
    go(b, "#/playlists")
    assert b.eval(f"{HEAVY}.length"), "the Playlists page has no Import to hide"
    artist = b.eval("(() => { const a = document.querySelector('#view a[href^=\"#/artist/\"]'); return a && a.getAttribute('href'); })()")
    go(b, "#/albums")
    artist = artist or b.eval("document.querySelector('#view a[href^=\"#/artist/\"]').getAttribute('href')")
    # Your artists' releases not on the shelf (MusicBrainz, so made up here): each card has Request
    b.eval("import(new URL('api.js', document.querySelector('script[type=module]').src).href).then(({ api }) => { api.requests = async () => ({ requests: [] }); "
           "const day = (n) => new Date(Date.now() - n * 86400000).toISOString().slice(0, 10); "
           "api.releases = async () => ({ checkedAt: Date.now() / 1000, releases: ["
           "{ mbid: 'm1', title: 'Far Shore', artist: 'Harbour Gulls', date: day(20), type: 'Album' }, "
           "{ mbid: 'm2', title: 'Night Ferry', artist: 'Harbour Gulls', date: day(60), type: 'EP' }] }); return true; })")
    go(b, "#/releases")
    assert b.eval(f"{HEAVY}.length") >= 3, b.eval(HEAVY)  # the Requests link and a Request per card
    # Nothing was asked for: every card offers Request, the second as much as the first (Home's
    # "New from your artists" and the artist page's "Not on your shelf" as well as this page)
    asks = "[...document.querySelectorAll('#view .release-card .release-ask')].map((x) => x.textContent.trim())"
    assert b.eval(asks) == ["Request", "Request"], b.eval(asks)
    go(b, "#/artist/Harbour%20Gulls")
    b.wait("Not on your shelf", lambda: b.eval("document.querySelectorAll('#artist-missing .release-card').length === 2"), 5)
    assert b.eval(asks) == ["Request", "Request"], ("artist page", b.eval(asks))
    go(b, "#/")
    b.wait("New from your artists", lambda: b.eval("document.querySelectorAll('[data-row=\"releases\"] .release-card').length === 2"), 5)
    assert b.eval(asks) == ["Request", "Request"], ("Home", b.eval(asks))
    set_console(b, True)
    found = {}
    for page in ("#/", "#/albums", "#/album/2", artist, "#/artists", "#/search", "#/playlists", f"#/playlist/{pid}",
                 "#/podcasts", "#/queue", "#/console-settings", "#/releases"):
        go(b, page)
        b.pump(0.5)
        found[page] = b.eval(HEAVY)
    # your own playlist's name: plain text, not the button that edits it
    go(b, f"#/playlist/{pid}")
    assert b.eval("document.querySelector('#view .album-title').innerText.trim()") == "Console"
    # X on a release card still lists what's inside it (its artist), without Request
    go(b, "#/releases")
    push(b, LEFT_Y, 0.9)  # the controller in use
    focus(b, "#view .release-card .card-art > a")
    tap(b, X)
    b.wait("the card's menu", lambda: visible(b, "#menu-layer .menu"), 3)
    labels = b.eval("[...document.querySelectorAll('#menu-layer .menu-item')].map((i) => i.textContent.trim())")
    print("\nrelease card menu:", labels)
    assert labels and not any("Request" in x for x in labels), labels
    tap(b, B)
    b.wait("the menu closed", lambda: b.eval("document.getElementById('menu-layer').hidden"), 3)
    go(b, "#/search")
    b.eval("(() => { const i = document.getElementById('search-input'); i.value = 'zzzqqq'; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    b.wait("no results", lambda: b.eval("!!document.querySelector('#view .empty')"), 5)
    found["search, nothing found"] = b.eval(HEAVY)
    print("\nheavy:", found)
    assert not any(found.values()), found


def test_controller_page_says_what_switched_console_mode(shelf):
    """What made console mode switch, and the controllers seen, are on the Controller page: what a
    controller sends alongside its presses differs by machine (owner, 2026-12-05: a DualSense in
    Edge on Windows moved and played, but console mode didn't stay on)."""
    b = open_app(shelf)
    tap(b, A)  # the stand-in controller: console mode on
    b.wait("console mode on", lambda: b.eval(IS_ON), 3)
    b.pump(0.3)
    click(b, 700, 300)
    b.wait("console mode off after a click", lambda: b.eval(f"!{IS_ON}"), 3)
    go(b, "#/console-settings")
    changes = b.eval("document.getElementById('console-changes').innerText")
    print("\nconsole mode lately:", changes)
    lines = changes.splitlines()
    assert "Off: a mouse press" in lines[0] and "On: a controller press" in lines[1], lines
    b.wait("the controller listed", lambda: "standard" in b.eval("document.getElementById('pad-seen').innerText"), 3)


TILES = "#view .browse-tile"


def test_browse_tiles_by_controller(shelf):
    """Browse all's tiles are a grid the stick walks; A opens a decade's page, B comes back to the
    same tile, and the decade page's cards are reached by Down."""
    b = open_app(shelf, "#/browse")
    set_console(b, True)
    first = f"document.querySelector({json.dumps(TILES)})"
    b.eval(f"{first}.focus()")
    push(b, LEFT_X, 1)
    assert b.eval(f"document.activeElement.matches({json.dumps(TILES)}) && document.activeElement !== {first}"), b.eval(DESCRIBE)
    decade = "#view .browse-tile[href='#/decade/2010']"
    focus(b, decade)
    tap(b, A)
    b.wait("the 2010s page", lambda: b.eval("window.__rendered === '#/decade/2010'"), 5)
    assert b.eval("document.querySelector('#view .genre-title').textContent.trim()") == "2010s"
    for _ in range(6):  # from the top of the page down into its rows
        push(b, LEFT_Y, 1)
        if b.eval("!!document.activeElement.closest('#view .genre-body')"):
            break
    assert b.eval("!!document.activeElement.closest('#view .genre-body')"), b.eval(DESCRIBE)
    tap(b, B)
    b.wait("back on Browse all", lambda: b.eval("window.__rendered === '#/browse'"), 5)
    b.wait("the decade tile focused again", lambda: b.eval(ACTIVE_IS.format(json.dumps(decade))), 3)


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", "-s", __file__]))


# ---------- signing in with the controller ----------

def test_sign_in_with_the_controller(shelf):
    """The owner (2026-12-19): no keyboard came up when signing in with a controller. The sign-in
    screen sits outside the app, where the controller didn't look, so A on its fields did nothing.
    Done (Start) moves on to the password, as a console's Next does, then signs in; and no names
    are asked of the library meanwhile (refused before signing in, which reset the screen)."""
    server, b = shelf
    window(b)
    leave(b)
    b.send("Network.deleteCookies", {"name": "shelf_session", "url": server.base + "/"}, session=b.page)
    b.send("Page.navigate", {"url": server.base + "/"}, session=b.page)
    b.wait("the sign-in screen", lambda: b.eval("!document.getElementById('login').hidden"), 10)
    b.eval("window.__urls = []; const f = window.fetch; window.fetch = (u, ...a) => { __urls.push(String(u.url ?? u)); return f(u, ...a); }; true")
    b.wait("the username box focused", lambda: b.eval("document.activeElement?.id === 'login-username'"), 3)
    tap(b, A)
    b.wait("the keyboard on the username", lambda: visible(b, "#osk"), 3)
    assert b.eval(IS_ON)
    keys(b, "admin")
    b.pump(0.4)  # past the suggestions' wait
    assert b.eval("document.getElementById('login-username').value") == "admin"
    assert not b.eval("!document.getElementById('login').hidden && __urls.some((u) => u.includes('/api/words'))"), "names asked before signing in"
    tap(b, START)  # Done: on to the password
    b.wait("the keyboard on the password", lambda: visible(b, "#osk"), 3)
    keys(b, "hunter2")
    assert b.eval("document.getElementById('login-password').value") == "hunter2"
    tap(b, START)  # Done: signs in
    b.wait("signed in", lambda: b.eval("!document.getElementById('app').hidden && document.getElementById('login').hidden"), 10)
    assert not any("/api/words" in u for u in b.eval("__urls")), b.eval("__urls")
