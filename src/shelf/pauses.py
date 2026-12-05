"""Moments the server stops answering, and what it was doing then (Admin, Server speed).

Everything a request waits on runs on one event loop. Work done on it directly (a slow lookup in an
async handler, a big answer turned into JSON) holds up every other request until it's done, even
a trivial one. A heartbeat ticks on the loop; a watcher thread notices when it stops ticking, and
records where the loop was (its stack) and what other threads were busy with, since a thread
hogging Python can stall the loop too. Requests that take long without stalling the loop are
listed as well (from the timing middleware in app.py). Kept in memory: the latest few since the
server started.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import traceback
from collections import deque
from pathlib import PurePath

log = logging.getLogger(__name__)

# Threads whose innermost frame is in one of these files are waiting, not working.
_WAITING = {"threading.py", "queue.py", "selectors.py", "socket.py", "ssl.py", "thread.py", "_base.py",
            "subprocess.py", "connection.py", "base_events.py", "selector_events.py", "pauses.py"}


def _short(filename: str) -> str:
    """shelf/app.py for Shelf's own files, sqlite3/__init__.py and the like for the rest."""
    parts = PurePath(filename).parts
    if "shelf" in parts:
        return "/".join(parts[len(parts) - 1 - parts[::-1].index("shelf"):])
    return "/".join(parts[-2:])


def _line(f: traceback.FrameSummary) -> str:
    return f"{_short(f.filename)}:{f.lineno} in {f.name}"


def _stack(frame) -> list[traceback.FrameSummary]:
    return traceback.extract_stack(frame)[-14:][::-1]  # innermost first


def _ours(frames: list[traceback.FrameSummary]) -> traceback.FrameSummary | None:
    """The innermost frame in Shelf's own code (not this file): where to start looking."""
    return next((f for f in frames if "shelf" in PurePath(f.filename).parts
                 and PurePath(f.filename).name != "pauses.py"), None)


class Pauses:
    def __init__(self, after: float = 0.3, beat: float = 0.05, keep: int = 30):
        self.after = after  # a pause this long or longer is recorded
        self.beat = beat
        self.since = time.time()
        self._pauses: deque[dict] = deque(maxlen=keep)
        self._slow: deque[dict] = deque(maxlen=keep)
        self._lock = threading.Lock()
        self._last = time.monotonic()
        self._seen: dict | None = None  # what the watcher saw during the pause in progress
        self._loop = None
        self._loop_thread = 0
        self._stop = threading.Event()

    # ---------- on the loop ----------

    def start(self, loop) -> None:
        """Called on the event loop's own thread."""
        self._loop = loop
        self._loop_thread = threading.get_ident()
        self._last = time.monotonic()
        self._stop.clear()
        loop.call_later(self.beat, self._tick)
        threading.Thread(target=self._watch, name="shelf-pauses", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _tick(self) -> None:
        now = time.monotonic()
        late = now - self._last - self.beat
        self._last = now
        if late >= self.after:
            with self._lock:
                seen, self._seen = self._seen, None
            self._record(late, seen)
        if not self._stop.is_set():
            self._loop.call_later(self.beat, self._tick)

    def _record(self, seconds: float, seen: dict | None) -> None:
        entry = {"at": time.time() - seconds, "seconds": round(seconds, 2),
                 "where": seen["where"] if seen else "", "stack": seen["stack"] if seen else [],
                 "others": seen["others"] if seen else []}
        with self._lock:
            self._pauses.append(entry)
        log.warning("Shelf stopped answering for %.2f s, in %s", seconds, entry["where"] or "(not seen)")

    # ---------- the watcher thread ----------

    def _watch(self) -> None:
        while not self._stop.wait(self.beat / 2):
            if time.monotonic() - self._last - self.beat < self.after:
                continue
            with self._lock:
                if self._seen is not None:
                    continue  # seen already: one look per pause
            frames = sys._current_frames()
            loop_frame = frames.get(self._loop_thread)
            if loop_frame is None:
                continue
            stack = _stack(loop_frame)
            ours = _ours(stack)
            seen = {"where": _line(ours) if ours else (_line(stack[0]) if stack else ""),
                    "stack": [_line(f) for f in stack], "others": self._busy(frames)}
            with self._lock:
                self._seen = seen

    def _busy(self, frames: dict) -> list[dict]:
        """Other threads in the middle of something (not waiting), and where."""
        names = {t.ident: t.name for t in threading.enumerate()}
        busy = []
        for ident, frame in frames.items():
            if ident in (self._loop_thread, threading.get_ident()):
                continue
            stack = _stack(frame)
            if not stack or PurePath(stack[0].filename).name in _WAITING:
                continue
            ours = _ours(stack)
            busy.append({"thread": names.get(ident, str(ident)), "where": _line(ours or stack[0]),
                         "innermost": _line(stack[0])})
        return busy[:8]

    # ---------- requests, and the report ----------

    def slow_request(self, method: str, path: str, seconds: float) -> None:
        with self._lock:
            self._slow.append({"at": time.time() - seconds, "method": method, "path": path,
                               "seconds": round(seconds, 2)})

    def report(self) -> dict:
        with self._lock:
            return {"since": self.since, "after": self.after,
                    "pauses": list(self._pauses)[::-1], "slow": list(self._slow)[::-1]}
