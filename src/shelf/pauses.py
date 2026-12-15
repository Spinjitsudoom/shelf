"""Moments the server stops answering, and what it was doing then (Admin, Server speed).

Everything a request waits on runs on one event loop. Work done on it directly (a slow lookup in an
async handler, a big answer turned into JSON) holds up every other request until it's done, even
a trivial one. A heartbeat ticks on the loop; a watcher thread notices when it stops ticking, and
records where the loop was (its stack) and what other threads were busy with, since a thread
hogging Python can stall the loop too. Some pauses stop every thread at once, the watcher too: one
long call in C code that keeps Python's lock (a big sort, a big json.dumps). Python's own watchdog
(faulthandler), which runs outside Python, is set on each heartbeat and writes every thread's stack
when the heartbeats stop; those are read back when the pause ends. Requests that take long without stalling the loop are
listed as well (from the timing middleware in app.py). Kept in memory: the latest few since the
server started.
"""

from __future__ import annotations

import faulthandler
import logging
import re
import sys
import tempfile
import threading
import time
import traceback
from collections import deque
from pathlib import PurePath

log = logging.getLogger(__name__)

# Threads whose innermost frame is in one of these files are waiting, not working.
_WAITING = {"threading.py", "queue.py", "selectors.py", "socket.py", "ssl.py", "thread.py", "_base.py",
            "subprocess.py", "connection.py", "base_events.py", "selector_events.py", "pauses.py"}


_THREAD = re.compile(r"^(?:Current thread|Thread) (0x[0-9a-fA-F]+)(?: \[(.*?)\])? \(most recent call first\):")
_FRAME = re.compile(r'^\s+File "(.*)", line (\d+) in (.+)$')

# faulthandler has one watchdog for the whole process: the Pauses that set it last owns it.
_dog_owner = None


def _parse_dump(text: str) -> dict[int, tuple[str, list[traceback.FrameSummary]]]:
    """faulthandler's dump of every thread: thread id -> (its name, its frames, innermost first)."""
    threads: dict[int, tuple[str, list[traceback.FrameSummary]]] = {}
    frames: list[traceback.FrameSummary] | None = None
    for line in text.splitlines():
        if m := _THREAD.match(line):
            frames = []
            threads[int(m.group(1), 16)] = (m.group(2) or "", frames)
        elif frames is not None and (m := _FRAME.match(line)):
            frames.append(traceback.FrameSummary(m.group(1), int(m.group(2)), m.group(3), lookup_line=False))
    return threads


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
        self._watcher = 0
        self._stop = threading.Event()
        self._dump = None  # the file faulthandler writes to when every thread stops
        self._armed = 0.0  # when the watchdog was last set

    # ---------- on the loop ----------

    def start(self, loop) -> None:
        """Called on the event loop's own thread."""
        self._loop = loop
        self._loop_thread = threading.get_ident()
        self._last = time.monotonic()
        self._stop.clear()
        try:
            self._dump = tempfile.TemporaryFile(buffering=0)
        except OSError:
            self._dump = None
        self._arm(self._last)
        loop.call_later(self.beat, self._tick)
        watcher = threading.Thread(target=self._watch, name="shelf-pauses", daemon=True)
        watcher.start()
        self._watcher = watcher.ident

    def stop(self) -> None:
        global _dog_owner
        self._stop.set()
        if _dog_owner is self:
            faulthandler.cancel_dump_traceback_later()
            _dog_owner = None

    # The watchdog is set again every half a pause, to go off a pause and a half after it was
    # last set: only when the heartbeats have stopped for longer than a pause.
    def _arm(self, now: float) -> None:
        global _dog_owner
        if self._dump is None or now - self._armed < self.after / 2:
            return
        try:
            if self._dump.seek(0, 2):  # left from a stop just short of a pause: not this one's
                self._dump.seek(0)
                self._dump.truncate()
            faulthandler.dump_traceback_later(self.after * 1.5 + 2 * self.beat, file=self._dump)
        except (OSError, ValueError, RuntimeError):
            self._dump = None
            return
        self._armed = now
        _dog_owner = self

    def _dumped(self) -> dict | None:
        """What faulthandler wrote during the pause just ended, as the watcher would have seen it."""
        if self._dump is None or _dog_owner is not self:
            return None
        try:
            self._dump.seek(0)
            text = self._dump.read().decode("utf-8", "replace")
            self._dump.seek(0)
            self._dump.truncate()
        except OSError:
            return None
        threads = _parse_dump(text)
        if self._loop_thread not in threads:
            return None
        stack = threads.pop(self._loop_thread)[1][:14]
        ours = _ours(stack)
        busy = []
        for ident, (name, frames) in threads.items():
            if ident == self._watcher or not frames or PurePath(frames[0].filename).name in _WAITING:
                continue
            mine = _ours(frames)
            busy.append({"thread": name or hex(ident), "where": _line(mine or frames[0]),
                         "innermost": _line(frames[0])})
        return {"where": _line(ours) if ours else (_line(stack[0]) if stack else ""),
                "stack": [_line(f) for f in stack], "others": busy[:8], "frozen": True}

    def _tick(self) -> None:
        now = time.monotonic()
        late = now - self._last - self.beat
        self._last = now
        if late >= self.after:
            with self._lock:
                seen, self._seen = self._seen, None
            dumped = self._dumped()  # read either way, so it isn't left for the next pause
            self._record(late, seen or dumped)
        self._arm(now)
        if not self._stop.is_set():
            self._loop.call_later(self.beat, self._tick)

    def _record(self, seconds: float, seen: dict | None) -> None:
        entry = {"at": time.time() - seconds, "seconds": round(seconds, 2),
                 "where": seen["where"] if seen else "", "stack": seen["stack"] if seen else [],
                 "others": seen["others"] if seen else [],
                 "frozen": bool(seen and seen.get("frozen"))}  # every thread stopped, not just the loop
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
