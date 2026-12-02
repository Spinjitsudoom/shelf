"""Console mode in a real browser (headless Chromium): the class and its rail, when it switches
on and off, the Controller settings page. A stand-in controller is put in every page before it
loads (navigator.getGamepads gives window.__pad; __press, __release and __stick work it).

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/console_check.py -s

It starts its own Shelf on a free port with a temporary data folder and a two-song temporary
library (never real music folders), drives headless Chromium with --mute-audio in a 1280×800
window, and stops both at the end. Skipped when chromium-browser isn't installed.
"""

from __future__ import annotations

import json
import shutil
import tempfile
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
  Object.defineProperty(navigator, "getGamepads", { value: () => [window.__pad], configurable: true });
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
RENDERED = """addEventListener("shelf:rendered", (e) => { window.__rendered = e.detail.key; });"""

CONSOLE = "import('/js/console.js')"
IS_ON = "document.body.classList.contains('console')"


@pytest.fixture(scope="module")
def shelf():
    root = Path(tempfile.mkdtemp(prefix="shelf-console-"))
    server = browser = None
    try:
        server = Server(root)
        token = server.login()
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": PAD_STUB}, session=b.page)
        b.send("Page.addScriptToEvaluateOnNewDocument", {"source": RENDERED}, session=b.page)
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


def open_app(shelf, hash="#/", settings=None):
    """A fresh load of the app at `hash`, 1280×800, with these device settings (none by default)."""
    server, b = shelf
    window(b)
    b.send("Page.navigate", {"url": server.base + "/"}, session=b.page)
    b.wait("the page", lambda: b.eval("document.readyState === 'complete'"))
    b.eval(f"localStorage.setItem('shelf.settings', {json.dumps(json.dumps(settings or {}))}), true")
    b.send("Page.navigate", {"url": "about:blank"}, session=b.page)  # so the next is a whole new load
    b.wait("a blank page", lambda: b.eval("location.href === 'about:blank' && document.readyState === 'complete'"))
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
    click(b, 700, 300)
    b.wait("console mode off after a click", lambda: b.eval(f"!{IS_ON}"), 3)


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
    assert b.eval("navigator.getGamepads()[0].connected")
    b.pump(1)
    assert not b.eval(IS_ON)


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
    b.eval("import('/js/menu.js').then((m) => m.closeMenu())")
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
    b.eval("import('/js/menu.js').then((m) => m.closeMenu())")


def test_start_in_console(shelf):
    b = open_app(shelf, settings={"consoleStart": True})
    assert b.eval(IS_ON)


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", "-s", __file__]))
