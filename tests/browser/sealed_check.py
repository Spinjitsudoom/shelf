"""Sealed plugin pages in a real browser (headless Chromium): what a page can't do, the bridge it
can use, the approval bar, the watchdog, and the Flip Side's pages working unchanged.

Run it by name (it isn't part of the normal suite):

    UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/sealed_check.py -s

It starts its own Shelf on a free port with a temporary data folder and a two-song temporary
library (never real music folders), drives `chromium-browser --headless=new --no-sandbox
--disable-gpu --mute-audio` over the DevTools protocol, and stops both at the end. Skipped when
chromium-browser isn't installed. Set FLIP_SIDE to another copy of the Flip Side to use that one.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

CHROMIUM = shutil.which("chromium-browser")
HERE = Path(__file__).resolve().parent
SEALER = HERE.parent / "fixtures" / "sealer"
FRAME_HOST_TEST = HERE.parent / "fixtures" / "frame-host-test.html"  # served by this check's server only
FLIP_SIDE = Path(os.environ.get("FLIP_SIDE", "/var/mnt/nas/Projects/Shelf plugins/flip-side"))

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="chromium-browser isn't installed")


# ---------- the server ----------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def port_free(port: int) -> bool:
    """Nothing listens there any more."""
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) != 0


def make_track(path: Path, title: str, track: int, cover: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-i", str(cover), "-map", "0:a", "-map", "1:v", "-c:v", "mjpeg", "-disposition:v", "attached_pic",
                    "-metadata", f"title={title}", "-metadata", "artist=Band", "-metadata", "album=First",
                    "-metadata", f"track={track}", "-c:a", "libmp3lame", "-id3v2_version", "3", str(path)], check=True)


class HeaderLog:
    """Notes every request's path and headers (and the approval bar's grant bodies), so the check
    can see what the server was sent."""

    def __init__(self, app):
        self.app, self.seen, self.grants = app, [], []
        self.slow: dict[str, float] = {}  # path -> seconds to hold its answer (a slow server)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/frame-host-test.html":
            # The Android app's stand-in around plugin-frame.html: this test server's alone, never Shelf's.
            body = FRAME_HOST_TEST.read_bytes()
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"text/html; charset=utf-8"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": body})
            return
        if scope["type"] == "http" and scope["path"] in self.slow:
            import asyncio

            await asyncio.sleep(self.slow[scope["path"]])
        if scope["type"] == "http":
            self.seen.append((scope["method"], scope["path"],
                              {k.decode().lower(): v.decode(errors="replace") for k, v in scope["headers"]}))
            if scope["path"].startswith("/api/plugin-grants/"):
                inner = receive

                async def receive():
                    m = await inner()
                    if m.get("body"):
                        self.grants.append(json.loads(m["body"]))
                    return m
        await self.app(scope, receive, send)


class Server:
    def __init__(self, root: Path):
        import uvicorn

        from shelf.app import create_app
        from shelf.config import Config
        from shelf.db import session, set_meta

        music, data, img = root / "music", root / "data", root / "img"
        img.mkdir()
        cover = img / "cover.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0xc02020:s=300x300",
                        "-frames:v", "1", str(cover)], check=True)
        make_track(music / "Band" / "2001 - First" / "01 Opening.mp3", "Opening", 1, cover)
        make_track(music / "Band" / "2001 - First" / "02 Closer.mp3", "Closer", 2, cover)
        self.port = free_port()
        cfg = Config(music_dirs=[music], data_dir=data, password="hunter2", host="127.0.0.1", port=self.port,
                     online_lyrics=False, music_videos=False, artist_info=False, analyze_tempo=False,
                     check_updates=False)
        self.app = create_app(cfg, start_scanner=False)
        self.app.state.scanner.run_once()
        dev = self.dev = data / "plugins-dev"
        shutil.copytree(SEALER, dev / "sealer")
        if FLIP_SIDE.is_dir():  # read only: copied, never changed where it lives
            shutil.copytree(FLIP_SIDE, dev / "flip-side",
                            ignore=shutil.ignore_patterns("__pycache__", "tests", "docs", "mockups", ".git"))
        with session(cfg.db_path) as conn:
            set_meta(conn, "plugins_dev", "1")
        host = self.host = self.app.state.plugins
        host.scan()
        for pid in ("sealer", "flip-side"):
            if host.get(pid) is None:
                continue
            assert host.get(pid).error is None, host.get(pid).error
            host.state.set_server(pid, on=True)
            host.state.set_person(pid, 1, on=True)
        host.state.grant("sealer", 1, ["history"])  # my_music stays asked-for: the approval bar's job
        if host.get("flip-side"):
            host.state.store_set("flip-side", 1, "now", {"kind": "album", "id": 1, "title": "First", "subtitle": "Band",
                                                          "covers": [], "songs": [{"title": "Opening", "duration": 2}],
                                                          "count": 2})
        self.log = HeaderLog(self.app)
        self.server = uvicorn.Server(uvicorn.Config(self.log, host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        end = time.monotonic() + 20
        while not self.server.started:
            assert time.monotonic() < end, "the test server didn't start"
            time.sleep(0.05)
        self.base = f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.server.should_exit = True
        self.thread.join(15)
        assert port_free(self.port), f"port {self.port} still in use after stopping"

    def login(self) -> str:
        req = urllib.request.Request(self.base + "/api/login", method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"username": "admin", "password": "hunter2"}).encode())
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())["token"]

    def get(self, path: str, token: str):
        req = urllib.request.Request(self.base + path, headers={"Cookie": f"shelf_session={token}"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())


EVIL_PAGE = b"""<!doctype html>
<html><head><script>
// Imitates the bridge's page side from another address: hello, with a port, as shelf-page.js does.
const mc = new MessageChannel();
mc.port1.onmessage = (e) => { if (e.data && e.data.welcome) new Image().src = "/welcomed-port"; };
addEventListener("message", (e) => { if (e.data && e.data.welcome) new Image().src = "/welcomed-window"; });
parent.postMessage({ shelf: 1, hello: true }, "*", [mc.port2]);
</script></head><body>somewhere else</body></html>"""


class Evil:
    """Another address (its own port) a page could send its frame to."""

    def __init__(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        paths = self.paths = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path.split("?")[0])
                body = EVIL_PAGE if self.path.startswith("/evil.html") else b""
                self.send_response(200 if body else 204)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)


# ---------- the browser ----------

class Browser:
    """Headless Chromium over the DevTools protocol: one page, and the plugin frames inside it."""

    def __init__(self, profile: Path):
        from websockets.sync.client import connect

        port = free_port()
        self.proc = subprocess.Popen([CHROMIUM, "--headless=new", "--no-sandbox", "--disable-gpu", "--mute-audio",
                                      f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
                                      "--no-first-run", "--no-default-browser-check", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 20
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version") as r:
                    ws = json.loads(r.read())["webSocketDebuggerUrl"]
                break
            except OSError:
                assert time.monotonic() < end, "chromium didn't start"
                time.sleep(0.1)
        self.ws = connect(ws, max_size=None, open_timeout=10).__enter__()
        self.n = 0
        self.frames: dict[str, str] = {}   # iframe target sessions: sessionId -> targetId
        self.console: list[str] = []
        self.dialogs: list[str] = []      # confirm() messages, each answered "Cancel"
        target = self.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.page = self.send("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        self.send("Runtime.enable", session=self.page)
        self.send("Page.enable", session=self.page)
        self.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True},
                  session=self.page)

    def _event(self, m):
        method, params = m.get("method"), m.get("params", {})
        if method == "Target.attachedToTarget" and params["targetInfo"]["type"] == "iframe":
            self.frames[params["sessionId"]] = params["targetInfo"]["targetId"]
            try:
                self.send("Runtime.enable", session=params["sessionId"])
            except RuntimeError:
                pass
        elif method == "Target.detachedFromTarget":
            self.frames.pop(params.get("sessionId"), None)
        elif method == "Page.javascriptDialogOpening":
            self.dialogs.append(params["message"])
            self.send("Page.handleJavaScriptDialog", {"accept": False}, session=m.get("sessionId"))
        elif method == "Runtime.consoleAPICalled":
            self.console.append(" ".join(str(a.get("value", a.get("description", ""))) for a in params["args"]))

    def send(self, method, params=None, session=None, timeout=15):
        self.n += 1
        me = self.n
        msg = {"id": me, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self.ws.send(json.dumps(msg))
        end = time.monotonic() + timeout
        while True:
            m = json.loads(self.ws.recv(timeout=max(0.05, end - time.monotonic())))
            if m.get("id") == me:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result", {})
            self._event(m)

    def pump(self, seconds=0.1):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                self._event(json.loads(self.ws.recv(timeout=max(0.01, end - time.monotonic()))))
            except TimeoutError:
                break

    def eval(self, expr, session=None, context=None):
        params = {"expression": expr, "returnByValue": True, "awaitPromise": True}
        if context is not None:
            params["contextId"] = context
        r = self.send("Runtime.evaluate", params, session=session or self.page)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description") or r["exceptionDetails"])
        return r["result"].get("value")

    def frame_session(self, url_part):
        """The DevTools session of the plugin frame (in its own process) whose address has `url_part`."""
        self.pump()
        for sid in list(self.frames):
            try:
                if url_part in (self.eval("location.href", session=sid) or ""):
                    return sid
            except (RuntimeError, TimeoutError):
                continue
        return None

    def in_frame(self, url_part, expr, ok=None):
        """Evaluate `expr` in the plugin frame whose address has `url_part`; None when there's none.
        With `ok`, frames whose answer it refuses are passed over (a closed panel's frame can linger
        a moment beside the new one, at the same address)."""
        self.pump()
        for sid in list(self.frames):  # a frame in its own process (Chromium isolates sandboxed frames)
            try:
                if url_part in (self.eval("location.href", session=sid) or ""):
                    got = self.eval(expr, session=sid)
                    if ok is None or ok(got):
                        return got
            except (RuntimeError, TimeoutError):
                continue
        tree = self.send("Page.getFrameTree", session=self.page)["frameTree"]  # or in the page's process
        stack = list(tree.get("childFrames", []))
        while stack:
            f = stack.pop()
            stack += f.get("childFrames", [])
            if url_part in f["frame"]["url"]:
                ctx = self.send("Page.createIsolatedWorld", {"frameId": f["frame"]["id"]}, session=self.page)
                return self.eval(expr, context=ctx["executionContextId"])
        return None

    def wait(self, what, check, seconds=20):
        end = time.monotonic() + seconds
        last = None
        while time.monotonic() < end:
            try:
                last = check()
            except (RuntimeError, TimeoutError) as e:
                last = e
            if last and not isinstance(last, Exception):
                return last
            self.pump(0.2)
        raise AssertionError(f"timed out waiting for {what}; last: {last!r}\nconsole: {self.console[-20:]}")

    def close(self):
        try:
            self.send("Browser.close", timeout=5)
        except Exception:
            pass
        try:
            self.ws.close()
        except Exception:
            pass
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(5)


# ---------- the check ----------

def probe_results(b):
    def read():
        title = b.in_frame("/plugins/sealer/", "document.title")
        if title and title.startswith("{"):
            got = json.loads(title)
            return got if got.get("done") else None
        return None
    return b.wait("the probe's results", read)


def test_sealed_pages_in_chromium():
    root = Path(tempfile.mkdtemp(prefix="shelf-sealed-"))
    server = browser = None
    try:
        server = Server(root)
        token = server.login()
        browser = b = Browser(root / "chromium")
        b.send("Network.setCookie", {"name": "shelf_session", "value": token, "url": server.base + "/"}, session=b.page)

        # ---- the probe: what a sealed page can't do, and what the bridge lets it ----
        # A slow server (a phone far away): the person's name takes 4 s, longer than the 3 s a frame
        # has to say it loaded. The page must not be closed for it; its context follows.
        server.log.slow["/api/session"] = 4
        b.send("Page.navigate", {"url": server.base + "/#/plugins/sealer/probe.html"}, session=b.page)
        r = probe_results(b)
        server.log.slow.clear()
        assert not [p for m, p, h in server.log.seen if p == "/api/plugin-frames/sealer/left"]
        print("\nprobe:", json.dumps(r, indent=1))
        frame = b.eval("(() => { const f = document.querySelector('.plugin-page iframe'); "
                       "return f && {sandbox: f.getAttribute('sandbox'), allow: f.getAttribute('allow')}; })()")
        assert frame == {"sandbox": "allow-scripts", "allow": "autoplay"}, frame
        assert not r["parent"]["ok"] and r["parent"]["type"] == "SecurityError", r["parent"]
        assert r["cookie"] == {"ok": True, "value": ""}
        assert r["local"] == {"ok": True, "value": "1"}  # caught, kept in memory, with a hint to use shelf.store
        refused = "Plugin pages reach Shelf through shelf.call; see the guide"
        assert r["me"] == {"ok": False, "error": refused, "type": "TypeError"}, r["me"]
        assert r["albums"] == {"ok": False, "error": refused, "type": "TypeError"}, r["albums"]
        assert r["ping"]["ok"] and r["ping"]["value"]["body"] == {"pong": True}, r["ping"]
        assert r["ping"]["value"]["status"] == 200 and "json" in r["ping"]["value"]["type"]
        assert r["pingAbsolute"]["value"] == {"pong": True}
        assert r["echoRequest"]["value"] == {"got": {"a": 1}, "query": {"x": "1"}}, r["echoRequest"]
        assert r["missingRoute"]["value"] == 404
        assert r["otherPlugin"]["ok"] is False and r["otherPlugin"]["error"] == refused
        assert r["escape"]["ok"] is False or r["escape"]["value"] == 404, r["escape"]
        assert r["call"]["value"] == {"pong": True}
        assert r["approveSelf"]["ok"] is False and "no such address" in r["approveSelf"]["error"], r["approveSelf"]
        assert r["approveSelfFetch"]["value"] == 404, r["approveSelfFetch"]
        assert r["head"]["ok"] is False and r["head"]["type"] == "TypeError", r["head"]
        assert r["canCalls"]["value"] == {"play": False, "likes": True, "message": True, "like": False, "nonsense": False}
        assert server.host.state.granted("sealer", 1) == frozenset({"history"})  # nothing approved by the page itself
        assert [p for m, p, h in server.log.seen if p.startswith("/api/plugin-routes/sealer/")]
        assert not [p for m, p, h in server.log.seen if p.startswith("/api/plugins/")], "the bridge used /api/plugins/"
        assert r["store"]["value"] == {"n": 42}
        assert r["storeFallback"]["value"] == "fallback"
        assert r["shared"]["value"] == 7
        assert r["can"]["value"] == {"history": True, "playback": False, "my_music": False}
        assert r["context"]["value"]["slot"] == "page" and r["context"]["value"]["user"] == {"name": "admin"}
        assert set(r["context"]["value"]["theme"]) == {"dark", "colors"}
        assert r["version"]["value"] == "1.4"
        assert r["nowPlaying"]["ok"] and set(r["nowPlaying"]["value"]) >= {"song", "playing", "position", "from", "device"}
        assert r["play"] == {"ok": False, "error": 'sealer needs the "playback" permission: add it to plugin.toml',
                             "type": "Error"}, r["play"]
        assert r["likes"] == {"ok": True, "value": []}
        cover = r["cover"]["value"]
        assert cover["loaded"] and cover["width"] > 0 and "/api/plugin-covers/album/1?" in cover["url"], cover
        assert r["sniff"]["value"] == {"port": False, "ch": None, "data": False}, r["sniff"]  # page code can't catch them
        assert r["burst"]["value"]["refused"] == ["too many calls"] and 0 < r["burst"]["value"]["ok"] < 25, r["burst"]
        assert store_value(server, "sealer", 1, "k") == {"n": 42}

        # what the server was sent: the page and its cover from a cross-site (sealed) context,
        # and never one of the refused /api requests
        page_req = [h for m, p, h in server.log.seen if p.startswith("/plugins/sealer/~") and p.endswith("/probe.html")]
        cover_req = [h for m, p, h in server.log.seen if p.startswith("/api/plugin-covers/")]
        assert page_req and cover_req
        print("probe.html request:", {k: page_req[-1].get(k) for k in ("sec-fetch-site", "sec-fetch-dest", "sec-fetch-mode")})
        print("cover <img> request:", {k: cover_req[-1].get(k) for k in ("sec-fetch-site", "sec-fetch-dest", "sec-fetch-mode", "origin", "cookie")})
        assert cover_req[-1].get("sec-fetch-site") == "cross-site", cover_req[-1]
        assert cover_req[-1].get("sec-fetch-dest") == "image" and "cookie" not in cover_req[-1]
        assert not [p for m, p, h in server.log.seen if p in ("/api/me", "/api/albums") and h.get("origin") == "null"]

        # ---- a cover asked for after 50 minutes gets a freshly signed link ----
        b.pump(1.2)  # past the probe's burst of calls (20 a second)
        infos = len([p for m, p, h in server.log.seen if p == "/api/plugin-frames/sealer"])
        b.eval("window.__now = Date.now; Date.now = () => window.__now() + 51 * 60 * 1000")
        try:
            later = b.in_frame("/probe.html", "shelf.cover({album: 1}).then((u) => new Promise((ok) => { const i = new Image(); "
                               "i.onload = () => ok({u, w: i.naturalWidth}); i.onerror = () => ok({u, w: 0}); i.src = u; }))")
        finally:
            b.eval("Date.now = window.__now")
        assert len([p for m, p, h in server.log.seen if p == "/api/plugin-frames/sealer"]) == infos + 1, (later, b.console)
        assert later["w"] == 300, later

        # ---- raw calls on the bridge's own port (DevTools can reach what page code can't) ----
        b.pump(1.2)
        assert raw_call(b, "/probe.html", "formatDisk", 900001) == {"shelf": 1, "ch": raw_call.ch, "id": 900001, "ok": False, "error": "not in this Shelf"}
        assert raw_call(b, "/probe.html", "constructor", 900002)["error"] == "not in this Shelf"
        assert raw_call(b, "/probe.html", "__proto__", 900003)["error"] == "not in this Shelf"

        # ---- the approval bar: my_music is asked for, so like() waits for Allow ----
        bar = b.wait("the approval bar", lambda: b.eval("document.querySelector('.plugin-approve')?.textContent"))
        print("approval bar:", " ".join(bar.split()))
        assert "Sealer wants to:" in bar and "Make and change your playlists and likes" in bar
        b.eval("document.querySelector('.plugin-approve [data-allow]').click()")
        b.wait("the permission dialog", lambda: b.eval("!!document.querySelector('.perm-dialog[open]')"))
        b.eval("document.querySelector('.perm-dialog button[value=ok]').click()")
        liked = b.wait("like() after Allow", lambda: (lambda r: r if "like" in r else None)(
            json.loads(b.in_frame("/plugins/sealer/", "document.title") or "{}")))
        assert liked["like"]["ok"] and liked["likeAfter"] is True, liked
        assert server.get("/api/likes/ids", token) == [1]
        assert server.log.grants == [{"approve": ["my_music"]}], server.log.grants  # only what was clicked
        assert b.eval("!document.querySelector('.plugin-approve')")

        lefts = lambda: len([p for m, p, h in server.log.seen if m == "POST" and p == "/api/plugin-frames/sealer/left"])
        frame_infos = lambda: len([p for m, p, h in server.log.seen if p == "/api/plugin-frames/sealer"])

        # ---- a page that sends its frame to another address, which imitates the bridge ----
        evil = Evil()
        try:
            server.host.state.store_set("sealer", 1, "evil", evil.base + "/evil.html")
            before, infos = lefts(), frame_infos()
            b.send("Page.navigate", {"url": server.base + "/#/plugins/sealer/hop.html"}, session=b.page)
            back = b.wait("hop.html shown again, with a working bridge", lambda: (
                lambda t: t if t and t.startswith("back:") else None)(b.in_frame("/hop.html", "document.title")), 20)
            print("after the hop:", back, "| other address saw:", evil.paths)
            assert json.loads(back[len("back:"):]) == {"pong": True}
            assert "/evil.html" in evil.paths  # it really went there
            b.pump(2)
            assert not [p for p in evil.paths if p.startswith("/welcomed")], evil.paths  # its hello got no welcome
            assert any("loaded another address" in c or "said hello again" in c for c in b.console), b.console
            assert lefts() == before + 1
            assert frame_infos() == infos + 2  # the original page, remounted with a fresh signed link
        finally:
            evil.stop()

        # ---- a second hello closes an overlay ----
        before = lefts()
        b.eval("import('/js/overlay.js').then((m) => m.showOverlay({plugin: 'sealer', page: 'twice.html'}))")
        b.wait("the second hello to close the overlay", lambda: lefts() == before + 1 and b.eval("!document.querySelector('.plugin-overlay')"), 10)
        assert any("said hello again" in c for c in b.console), b.console

        # ---- a page that keeps leaving: remounted twice, then closed with a note ----
        before = lefts()
        b.send("Page.navigate", {"url": server.base + "/#/plugins/sealer/leave.html"}, session=b.page)
        b.wait("the frame to be closed", lambda: b.eval("!!document.querySelector('.plugin-left') && !document.querySelector('.plugin-page iframe')"), 20)
        assert lefts() == before + 3
        assert any("left Shelf" in line["message"] for line in server.host.state.logs("sealer")), server.host.state.logs("sealer")

        # ---- links: one of its own pages opens through the host; an outside one asks first ----
        b.send("Page.navigate", {"url": server.base + "/#/plugins/sealer/links.html"}, session=b.page)
        b.wait("links.html", lambda: b.in_frame("/links.html", "document.readyState === 'complete' && !!window.shelf"))
        before = lefts()
        b.in_frame("/links.html", "document.getElementById('go').click(), true")
        other = b.wait("other.html, through the bridge", lambda: (
            lambda t: t if t and t.startswith("other") else None)(b.in_frame("/other.html", "document.title")))
        assert other == 'other:{"pong":true}', other
        assert b.eval("location.hash") == "#/plugin/sealer/other.html"
        b.send("Page.navigate", {"url": server.base + "/#/plugins/sealer/links.html"}, session=b.page)
        b.wait("links.html again", lambda: b.in_frame("/links.html", "document.readyState === 'complete' && !!window.shelf"))
        b.in_frame("/links.html", "document.getElementById('out').click(), true")
        b.wait("the host's question", lambda: b.dialogs)
        print("outside link asked:", b.dialogs)
        assert b.dialogs == ["Open example.com?"]
        b.in_frame("/links.html", "document.getElementById('out').click(), true")  # straight again: refused, no question
        b.pump(1)
        assert b.dialogs == ["Open example.com?"], b.dialogs
        assert b.in_frame("/links.html", "document.title") == "links"  # answered Cancel: nothing opened, still here
        assert lefts() == before

        # ---- turned off while its page is open: the next guarded call asks again (what the frame
        # knows is over 30 s old), finds it off, and the page is closed, with nothing reported ----
        b.pump(1.2)
        likes = lambda: len([p for m, p, h in server.log.seen if p == "/api/likes"])
        before_likes = likes()
        server.host.state.set_person("sealer", 1, on=False)
        b.eval("window.__now = Date.now; Date.now = () => window.__now() + 31 * 1000")
        try:
            b.in_frame("/links.html", "shelf.history.likes().then(() => 'went ahead', (e) => e.message), true")
            b.wait("the turned-off page to close", lambda: b.eval(
                "!document.querySelector('.plugin-page iframe') && "
                "(document.querySelector('.plugin-left')?.textContent || '').includes(\"isn't on for you any more\")"), 10)
        finally:
            b.eval("Date.now = window.__now")
        b.pump(0.5)
        assert likes() == before_likes, "the guarded call reached Shelf after the plugin was turned off"
        assert lefts() == before  # nothing reported: the page did nothing wrong
        server.host.state.set_person("sealer", 1, on=True)

        # ---- an overlay that ends itself with shelf.close() ----
        b.send("Page.navigate", {"url": server.base + "/#/albums"}, session=b.page)
        b.wait("the albums page", lambda: b.eval("location.hash === '#/albums' && !document.querySelector('.plugin-page')"))
        b.eval("import('/js/overlay.js').then((m) => m.showOverlay({plugin: 'sealer', page: 'close.html'}))")
        b.wait("the close.html overlay", lambda: b.in_frame("/close.html", "document.title"))
        b.wait("shelf.close() to close the overlay", lambda: b.eval("!document.querySelector('.plugin-overlay')"), 10)

        # ---- a panel on an album page, and the sidebar entry ----
        # a window tall enough for 300 px (panels stop at 60% of the height)
        b.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 900, "deviceScaleFactor": 1, "mobile": False}, session=b.page)
        b.pump(1)
        if b.eval("document.getElementById('btn-npv').getAttribute('aria-pressed')") == "true":
            b.eval("document.getElementById('btn-npv').click(), true")  # Now Playing has its own panel, tested below
        b.wait("Now Playing to be closed", lambda: b.eval("!document.querySelector('#npv-panels iframe')"))
        b.send("Page.navigate", {"url": server.base + "/#/album/1"}, session=b.page)
        b.wait("the panel's box", lambda: b.eval("!!document.querySelector('.album-page .plugin-panels .plugin-panel')"))
        assert b.eval("document.querySelector('.plugin-panel-head h3').textContent") == "Sealer · Sealer panel"
        b.eval("document.querySelector('.plugin-panel').scrollIntoView(), true")  # panels mount once they're in view
        size = b.wait("the panel's frame at 300 px", lambda: b.eval(
            "(() => { const f = document.querySelector('.plugin-panels iframe'); "
            "return f && Math.round(f.getBoundingClientRect().height) === 300 && {h: Math.round(f.getBoundingClientRect().height), "
            "cls: f.className, sandbox: f.getAttribute('sandbox')}; })()"))
        assert size == {"h": 300, "cls": "plugin-panel-frame", "sandbox": "allow-scripts"}, size
        ctx = b.wait("the panel's context", lambda: (lambda t: json.loads(t) if t and t.startswith("{") else None)(
            b.in_frame("/panel.html", "document.title")))
        print("panel context:", ctx)
        assert ctx == {"slot": "panel", "kind": "album", "id": 1}, ctx
        side = b.eval("[...document.querySelectorAll('#lib-plugins .lib-plugin')].map((a) => [a.getAttribute('href'), a.textContent.trim()])")
        assert side == [["#/plugin/sealer/probe.html", "Sealer side"]], side
        b.eval("document.querySelector('[data-panel-menu]').click(), true")  # ⋯, then "Hide on albums"
        menu = b.wait("the panel's menu", lambda: b.eval("[...document.querySelectorAll('#menu-layer .menu-item')].map((i) => i.textContent.trim())"))
        assert menu == ["Hide on albums", "Hide on playlists", "Hide on artists", "Hide on Now Playing"], menu
        b.eval("document.querySelector('#menu-layer .menu-item').click(), true")
        b.wait("the panel to go", lambda: b.eval("!document.querySelector('.plugin-panels iframe')"))
        assert server.get("/api/plugin-panels/hidden", token) == [{"plugin": "sealer", "kind": "album"}]
        server.host.state.hide(1, "sealer", "album", False)
        b.send("Page.navigate", {"url": server.base + "/#/albums"}, session=b.page)
        b.wait("the panel's frame to be taken away", lambda: b.eval("!document.querySelector('.plugin-panels iframe')"))

        # ---- a playlist panel ----
        pid = b.eval("fetch('/api/playlists', {method: 'POST', headers: {'Content-Type': 'application/json'}, "
                     "body: JSON.stringify({name: 'Panel list', trackIds: [1, 2]})}).then((r) => r.json()).then((j) => j.id)")
        b.send("Page.navigate", {"url": server.base + f"/#/playlist/{pid}"}, session=b.page)
        b.wait("the playlist's panel box", lambda: b.eval("!!document.querySelector('.playlist-page .plugin-panel')"))
        b.eval("document.querySelector('.plugin-panel').scrollIntoView(), true")
        pctx = b.wait("the playlist panel's context", lambda: (lambda t: json.loads(t) if t and t.startswith("{") and '"playlist"' in t else None)(
            b.in_frame("/panel.html", "document.title", ok=lambda t: bool(t) and '"playlist"' in t)))
        assert pctx == {"slot": "panel", "kind": "playlist", "id": pid}, pctx

        # ---- a Now Playing panel: mounts once, and keeps its frame when the song changes ----
        b.send("Page.navigate", {"url": server.base + "/#/album/1"}, session=b.page)
        b.wait("the album page", lambda: b.eval("!!document.querySelector('.album-page [data-action=play-list]')"))
        b.eval("document.querySelector('[data-action=play-list]').click(), true")
        b.wait("a song to be current", lambda: b.eval("!!document.querySelector('#btn-play')") and
               b.eval("document.getElementById('player').dataset.empty !== 'true'"))
        if b.eval("document.getElementById('btn-npv').getAttribute('aria-pressed')") != "true":
            b.eval("document.getElementById('btn-npv').click(), true")
        b.wait("the Now Playing panel's frame", lambda: b.eval("!!document.querySelector('#npv-panels iframe')"))
        b.eval("window.__npFrame = document.querySelector('#npv-panels iframe'), true")
        nctx = b.wait("the Now Playing panel's context", lambda: (lambda t: json.loads(t) if t else None)(
            b.in_frame("/panel.html", "document.title", ok=lambda t: bool(t) and '"now_playing"' in t)))
        assert nctx["slot"] == "panel" and nctx["kind"] == "now_playing", nctx
        first = b.eval("document.querySelector('#npv-body .npv-title')?.textContent")
        b.eval("document.getElementById('btn-next').click(), true")
        b.wait("the next song in the panel", lambda: b.eval("document.querySelector('#npv-body .npv-title')?.textContent") not in (None, first))
        assert b.eval("window.__npFrame === document.querySelector('#npv-panels iframe') && window.__npFrame.isConnected"), "the panel was remounted"
        b.eval("document.getElementById('btn-npv').click(), true")  # closing Now Playing takes the panel away
        b.wait("the Now Playing panel to go", lambda: b.eval("!document.querySelector('#npv-panels iframe')"))
        b.send("Emulation.clearDeviceMetricsOverride", session=b.page)

        # ---- the Flip Side, unchanged ----
        if server.host.get("flip-side"):
            b.send("Page.navigate", {"url": server.base + "/#/plugin/flip-side/index.html"}, session=b.page)
            shown = b.wait("the Flip Side's effects list", lambda: b.in_frame(
                "/index.html", "(() => { const p = document.querySelectorAll('.controls .pill'); "
                "return p.length && {pills: [...p].map((x) => x.textContent), error: !!document.querySelector('.msg'), "
                "kicker: document.querySelector('.kicker')?.textContent}; })()"))
            print("flip side index.html:", shown)
            assert not shown["error"] and "Storm" in shown["pills"] and "Flip" in shown["pills"], shown
            assert shown["kicker"] == "from the other side · album"
            b.eval("import('/js/overlay.js').then((m) => m.showOverlay({plugin: 'flip-side', page: 'overlay.html'}))")
            card = b.wait("the overlay's title card", lambda: b.in_frame(
                "/overlay.html", "document.querySelector('#card .kicker')?.textContent"))
            print("flip side overlay.html card:", card)
            assert card == "from the other side · album"
            assert b.eval("getComputedStyle(document.querySelector('.plugin-overlay')).pointerEvents") == "none"
            started = time.monotonic()
            b.wait("the overlay to close itself (shelf:overlay-done)", lambda: b.eval("!document.querySelector('.plugin-overlay')"), 20)
            print(f"overlay closed itself after {time.monotonic() - started:.1f} s (time limit 30 s)")
            assert not [p for m, p, h in server.log.seen if p == "/api/plugin-frames/flip-side/left"]
        else:
            print("Flip Side not found at", FLIP_SIDE, "- skipped that part")

        frame_host(b, server)
    finally:
        if browser:
            browser.close()
        if server:
            server.stop()
        shutil.rmtree(root, ignore_errors=True)


def frame_host(b, server):
    """plugin-frame.html, the Android app's host page, around a stand-in for the app's ShelfHost
    (tests/fixtures/frame-host-test.html): bridge.js's Android adapter between the sealed page and it."""
    refusal = 'sealer needs the "playback" permission: add it to plugin.toml'
    calls = lambda: b.eval("__stub.calls")
    stub = lambda what: b.eval(f"__stub.{what}")

    closes = lambda: [c for c in calls() if c["call"] == "close"]

    def host(page, slot="page", extra=""):
        b.send("Page.navigate", {"url": f"{server.base}/frame-host-test.html?plugin=sealer&page={page}&slot={slot}{extra}"}, session=b.page)
        b.wait("the frame host page", lambda: b.eval("!!window.__stub && document.readyState === 'complete' && !!document.querySelector('iframe')"))

    # In a browser, with no app around it, it only says where it belongs.
    b.send("Page.navigate", {"url": server.base + "/plugin-frame.html?plugin=sealer&page=probe.html&slot=page"}, session=b.page)
    b.wait("plugin-frame.html's note for browsers", lambda: b.eval(
        "document.readyState === 'complete' && document.body.textContent.includes('Open this in the Shelf app') "
        "&& !document.querySelector('iframe')"))

    # With the app around it, but an address that isn't one: a plugin id that isn't one, or a kind
    # that isn't a panel's. Only the note, no frame, and not a word to the app.
    for query in ("plugin=..%2Fsealer&page=probe.html&slot=page", "plugin=Sealer&page=probe.html&slot=page",
                  "plugin=sealer&page=probe.html&slot=page&kind=album", "plugin=sealer&page=probe.html&slot=panel&kind=home"):
        b.send("Page.navigate", {"url": f"{server.base}/frame-host-test.html?{query}"}, session=b.page)
        b.wait(f"the note for {query}", lambda: b.eval(
            "!!window.__stub && document.body.textContent.includes('Open this in the Shelf app')"))
        b.pump(0.3)
        assert b.eval("!document.querySelector('iframe') && __stub.calls.length === 0"), query

    # Without playback: bridge.js refuses play before it reaches the app. Everything else works,
    # the page's own routes, store and covers through the host page's own requests, as on the web.
    b.pump(1.2)
    host("probe.html")
    r = probe_results(b)
    seen = calls()
    print("frame host, without playback:", [c["call"] for c in seen])
    assert seen[0] == {"id": 0, "call": "hello"}, seen[0]
    assert r["play"] == {"ok": False, "error": refusal, "type": "Error"}, r["play"]
    assert not [c for c in seen if c["call"] == "play"], seen
    assert r["nowPlaying"]["value"] == stub("now"), r["nowPlaying"]
    assert [c for c in seen if c["call"] == "nowPlaying" and "args" not in c]
    assert r["context"]["value"]["theme"] == stub("theme"), r["context"]  # the app's colours, from its first theme event
    assert r["context"]["value"]["user"] == {"name": "admin"} and r["context"]["value"]["slot"] == "page"
    assert r["ping"]["value"]["body"] == {"pong": True} and r["call"]["value"] == {"pong": True}
    assert r["store"]["value"] == {"n": 42} and r["cover"]["value"]["loaded"], r
    assert r["burst"]["value"]["refused"] == ["too many calls"], r["burst"]
    assert b.eval("getComputedStyle(document.body).backgroundColor") != "rgba(0, 0, 0, 0)"  # a full page has the app's tray

    # With playback (and my_music left for the approval bar): play reaches the app as the protocol says.
    toml = server.dev / "sealer" / "plugin.toml"
    toml.write_text(toml.read_text().replace('permissions = ["history", "my_music"]',
                                             'permissions = ["history", "my_music", "playback"]'))
    assert server.host.reload("sealer").error is None
    server.host.state.grant("sealer", 1, ["history", "playback"])
    grants = len(server.log.grants)
    b.pump(1.2)
    host("probe.html")
    r = probe_results(b)
    assert r["play"] == {"ok": True, "value": None}, r["play"]
    plays = [c for c in calls() if c["call"] == "play"]
    print("frame host, with playback:", plays)
    assert len(plays) == 1 and plays[0]["args"]["ids"] == [1], plays
    assert plays[0]["args"] == {"ids": [1], "start": 0, "shuffle": False}, plays

    # The approval bar works on the host page too, with its own permission dialog.
    bar = b.wait("the approval bar on the host page", lambda: b.eval("document.querySelector('.plugin-approve')?.textContent"))
    assert "Sealer wants to:" in bar and "Make and change your playlists and likes" in bar, bar
    b.eval("document.querySelector('.plugin-approve [data-allow]').click()")
    b.wait("the host page's permission dialog", lambda: b.eval("!!document.querySelector('.perm-dialog[open]')"))
    assert "Make and change your playlists and likes" in b.eval("document.querySelector('.perm-dialog').textContent")
    b.eval("document.querySelector('.perm-dialog button[value=ok]').click()")
    liked = b.wait("like() after Allow on the host page", lambda: (lambda r: r if "like" in r else None)(
        json.loads(b.in_frame("/plugins/sealer/", "document.title") or "{}")))
    assert liked["like"]["ok"] and liked["likeAfter"] is True, liked
    assert server.log.grants[grants:] == [{"approve": ["my_music"]}], server.log.grants
    # The app hears its likes changed (an app without that call says "not in this Shelf", unnoticed).
    b.wait("refresh to reach the app", lambda: [c for c in calls() if c["call"] == "refresh"])
    assert [c["args"] for c in calls() if c["call"] == "refresh"] == [{"what": "likes"}], calls()

    # The app's errors reach the page's promise word for word.
    for call, js, error in (("play", "shelf.play([1, 2], {start: 1})", "None of those songs are in this library"),
                            ("play", "shelf.play([2])", refusal),
                            ("control", "shelf.pause()", "too many calls")):
        b.pump(1.2)
        b.eval(f"__stub.fail[{json.dumps(call)}] = {json.dumps(error)}")
        got = b.in_frame("/probe.html", f"{js}.then(() => 'went ahead', (e) => e.message)")
        assert got == error, (call, got)
        b.eval(f"delete __stub.fail[{json.dumps(call)}]")
    sent = [c for c in calls() if c["call"] in ("play", "control")][1:]
    assert [c["args"] for c in sent] == [{"ids": [1, 2], "start": 1, "shuffle": False}, {"ids": [2], "start": 0, "shuffle": False},
                                         {"name": "pause"}], sent

    # Events from the app reach the page: a new theme, and a song.
    b.in_frame("/probe.html", "window.__got = [], shelf.on('theme', (t) => __got.push(['theme', t])), "
                              "shelf.on('song', (s) => __got.push(['song', s])), true")
    dark = {"dark": True, "colors": {"tray": "#101010", "accent": "#123456"}}
    b.eval(f"__stub.emit('theme', {json.dumps(dark)}); __stub.emit('song', {{song: null, playing: true}})")
    got = b.wait("the app's events in the page", lambda: b.in_frame("/probe.html", "__got.length === 2 && __got"))
    assert got == [["theme", dark], ["song", {"song": None, "playing": True}]], got
    assert b.in_frame("/probe.html", "shelf.context.theme") == dark

    # An overlay: see-through, and shelf.close() closes it once; so does "shelf:overlay-done".
    host("close.html", "overlay")
    assert b.eval("getComputedStyle(document.body).backgroundColor") == "rgba(0, 0, 0, 0)"
    b.wait("shelf.close() to reach the app", lambda: [c for c in calls() if c["call"] == "close"])
    b.pump(0.5)
    assert len([c for c in calls() if c["call"] == "close"]) == 1, calls()
    host("other.html", "overlay")
    b.wait("other.html", lambda: (b.in_frame("/other.html", "document.title") or "").startswith("other:"))
    done = lambda: b.in_frame("/other.html", "parent.postMessage('shelf:overlay-done', '*'), true")
    b.eval("__stub.fail.close = 'failed'")  # the app refuses: asked once more a second later, then left
    done()
    b.wait("close to be asked again", lambda: len(closes()) == 2, 5)
    b.pump(1.5)
    assert len(closes()) == 2, closes()
    b.eval("delete __stub.fail.close")
    done()  # a later close tries again, and once it's taken, no more
    b.wait("overlay-done to reach the app as close", lambda: len(closes()) == 3, 5)
    done()
    b.pump(0.5)
    assert len(closes()) == 3, closes()

    # An overlay has no approval bar (the person can't tap it there): a call it lacks the
    # permission for is refused at once, with the usual words.
    server.host.state.grant("sealer", 1, ["history", "playback"])
    grants = len(server.log.grants)
    b.pump(1.2)
    host("probe.html", "overlay")
    probe_results(b)
    r = b.wait("like() refused in the overlay", lambda: (lambda r: r if "like" in r else None)(
        json.loads(b.in_frame("/plugins/sealer/", "document.title") or "{}")), 10)
    assert r["like"] == {"ok": False, "error": 'sealer needs the "my_music" permission: add it to plugin.toml', "type": "Error"}, r["like"]
    assert r["likeAfter"] is False and r["play"] == {"ok": True, "value": None}, r
    assert b.eval("!document.querySelector('.plugin-approve')")
    assert len(server.log.grants) == grants

    # A panel: its kind and item reach the page, and its height goes to the app.
    b.pump(1.2)
    host("probe.html", "panel", "&kind=album&item=" + urllib.parse.quote('{"id":1}'))
    r = probe_results(b)
    ctx = r["context"]["value"]
    assert (ctx["slot"], ctx["kind"], ctx["item"]) == ("panel", "album", {"id": 1}), ctx
    sizes = b.wait("the panel's height to reach the app", lambda: [c["args"] for c in calls() if c["call"] == "resize"])
    assert all(set(a) == {"px"} and a["px"] > 0 for a in sizes), sizes


def raw_call(b, url_part, call, id):
    """Send a bridge call by hand on the frame's port. The port and the channel live only in
    shelf-page.js's closure, so this digs them out with DevTools (queryObjects and [[Scopes]])."""
    sid = b.frame_session(url_part)
    assert sid, f"no frame with {url_part}"
    S = lambda method, params: b.send(method, params, session=sid)
    proto = S("Runtime.evaluate", {"expression": "MessagePort.prototype"})["result"]["objectId"]
    ports = S("Runtime.queryObjects", {"prototypeObjectId": proto})["objects"]["objectId"]
    port = S("Runtime.callFunctionOn", {"objectId": ports, "functionDeclaration":
             "function () { return this.find((p) => typeof p.onmessage === 'function'); }"})["result"]["objectId"]
    fn = S("Runtime.callFunctionOn", {"objectId": port, "functionDeclaration": "function () { return this.onmessage; }"})["result"]["objectId"]
    internal = S("Runtime.getProperties", {"objectId": fn, "ownProperties": True})["internalProperties"]
    scopes = next(p for p in internal if p["name"] == "[[Scopes]]")["value"]["objectId"]
    ch = None
    for scope in S("Runtime.getProperties", {"objectId": scopes, "ownProperties": True})["result"]:
        if "objectId" in scope.get("value", {}):
            for v in S("Runtime.getProperties", {"objectId": scope["value"]["objectId"], "ownProperties": True})["result"]:
                if v["name"] == "ch" and v.get("value", {}).get("type") == "string":
                    ch = v["value"]["value"]
    assert ch, "no channel in the bridge's closure"
    raw_call.ch = ch
    r = S("Runtime.callFunctionOn", {
        "objectId": port, "awaitPromise": True, "returnByValue": True,
        "arguments": [{"value": ch}, {"value": call}, {"value": id}],
        "functionDeclaration": "function (ch, call, id) { return new Promise((ok) => { this.addEventListener('message', (e) => { "
                               "const d = Object.getOwnPropertyDescriptor(MessageEvent.prototype, 'data') ? e.data : null; "
                               "if (d && Object.prototype.hasOwnProperty.call(d, 'id') && d.id === id) ok(d); }); "
                               "this.postMessage({shelf: 1, ch, id, call, args: []}); }); }"})
    return r["result"]["value"]


def store_value(server, pid, user, key):
    return server.host.state.store_get(pid, user, key)


if __name__ == "__main__":
    if CHROMIUM is None:
        raise SystemExit("chromium-browser isn't installed")
    test_sealed_pages_in_chromium()
    print("PASS")
