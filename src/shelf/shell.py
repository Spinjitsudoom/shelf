"""The app's code and styles under an address that changes when they do.

index.html names js/, fonts/ and style.css under v/<build>/, where <build> is a fingerprint of
the web folder's files. Those answers are kept by the browser for a year without asking again
(a new Shelf means a new fingerprint, so new addresses); only index.html is checked each time.
Before this, opening Shelf asked about each of its ~50 files: instant at home, a wait over the
internet. Modules import each other by relative paths, so they all stay under the same v/<build>/.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from pathlib import Path

KEEP = "public, max-age=31536000, immutable"
# src="js/…", href="style.css", href="fonts/…" in index.html; not the manifest or icons, whose
# addresses an installed app keeps.
_NAMED = re.compile(r'\b(src|href)="((?:js/|fonts/)[^"]*|style\.css)"')
TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css"}  # not left to Windows' registry


class Shell:
    def __init__(self, web_dir: Path, clock=time.monotonic):
        self.web_dir = web_dir.resolve()
        self.clock = clock
        self._lock = threading.Lock()
        self._looked = None  # when the files were last looked at
        self._seen = None  # their names, sizes and times then
        self._build = ""
        self._index: tuple[str, str] | None = None

    def _files(self) -> list[tuple[str, int, int]]:
        out = []
        for root, _dirs, names in os.walk(self.web_dir):
            for name in names:
                st = os.stat(os.path.join(root, name))
                out.append((os.path.relpath(os.path.join(root, name), self.web_dir).replace(os.sep, "/"),
                            st.st_size, st.st_mtime_ns))
        return sorted(out)

    def build(self) -> str:
        """The fingerprint of the web folder (12 hex digits), from the files' contents."""
        with self._lock:
            now = self.clock()
            if self._looked is not None and now - self._looked < 1.0:
                return self._build
            self._looked = now
            seen = self._files()
            if seen != self._seen:
                digest = hashlib.sha256()
                for rel, _size, _mtime in seen:
                    digest.update(rel.encode() + b"\0")
                    digest.update((self.web_dir / rel).read_bytes())
                self._seen, self._build, self._index = seen, digest.hexdigest()[:12], None
            return self._build

    def index(self) -> tuple[str, str]:
        """index.html with the app's files named under their fingerprint, and its ETag."""
        self.build()
        with self._lock:
            if self._index is None:
                build = self._build
                html = (self.web_dir / "index.html").read_text(encoding="utf-8")
                html = _NAMED.sub(lambda m: f'{m.group(1)}="v/{build}/{m.group(2)}"', html)
                self._index = (html, '"' + hashlib.sha256(html.encode()).hexdigest()[:16] + '"')
            return self._index

    def file(self, rel: str) -> Path | None:
        """A file in the web folder, or None (missing, or outside it)."""
        try:
            path = (self.web_dir / rel).resolve()
        except (OSError, ValueError):
            return None
        if not path.is_relative_to(self.web_dir) or not path.is_file():
            return None
        return path
