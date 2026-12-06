"""How much room a folder of Shelf's own files takes (covers, converted copies), for Admin and
Settings. One directory listing: on Windows a listing carries each file's size, while asking
11,000 covers one by one took seconds on the owner's server. Kept a minute, since Admin asks
every few seconds."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

KEEP = 60.0

_cache: dict[tuple[str, str], tuple[float, int]] = {}
_lock = threading.Lock()


def size(folder: Path, suffix: str, now: float | None = None) -> int:
    """Bytes in the files directly in `folder` whose names end with `suffix`."""
    now = time.monotonic() if now is None else now
    key = (str(folder), suffix)
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < KEEP:
            return hit[1]
    total = 0
    try:
        with os.scandir(folder) as entries:
            for e in entries:
                if e.name.endswith(suffix) and e.is_file(follow_symlinks=False):
                    try:
                        total += e.stat(follow_symlinks=False).st_size
                    except OSError:  # removed meanwhile
                        pass
    except FileNotFoundError:
        pass
    with _lock:
        _cache[key] = (now, total)
    return total


def forget() -> None:
    """Something was cleared out: count again next time."""
    with _lock:
        _cache.clear()
