"""What the browser checks share: a Shelf on a free port with a temporary data folder and a
two-song temporary library (never real music folders), and headless Chromium driven over the
DevTools protocol (`chromium-browser --headless=new --no-sandbox --disable-gpu --mute-audio`).
"""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

CHROMIUM = shutil.which("chromium-browser")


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


class Server:
    """Shelf with two two-second tones ("Opening" and "Closer" on Band's "First"), signed in as
    admin / hunter2. A check that needs more overrides prepare() (runs before it listens: plugins,
    settings) and wrap() (something around the app, such as a request log)."""

    def __init__(self, root: Path):
        import uvicorn

        from shelf.app import create_app
        from shelf.config import Config

        music, data, img = root / "music", root / "data", root / "img"
        img.mkdir()
        cover = img / "cover.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0xc02020:s=300x300",
                        "-frames:v", "1", str(cover)], check=True)
        make_track(music / "Band" / "2001 - First" / "01 Opening.mp3", "Opening", 1, cover)
        make_track(music / "Band" / "2001 - First" / "02 Closer.mp3", "Closer", 2, cover)
        self.port = free_port()
        cfg = self.cfg = Config(music_dirs=[music], data_dir=data, password="hunter2", host="127.0.0.1", port=self.port,
                                online_lyrics=False, music_videos=False, artist_info=False, analyze_tempo=False,
                                check_updates=False)
        self.data = data
        self.app = create_app(cfg, start_scanner=False)
        self.app.state.scanner.run_once()
        self.prepare()
        self.server = uvicorn.Server(uvicorn.Config(self.wrap(self.app), host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        end = time.monotonic() + 20
        while not self.server.started:
            assert time.monotonic() < end, "the test server didn't start"
            time.sleep(0.05)
        self.base = f"http://127.0.0.1:{self.port}"

    def prepare(self) -> None:
        """Before the server listens: nothing more by default."""

    def wrap(self, app):
        """What the server serves: the app itself by default."""
        return app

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
