"""The watch folder: music dropped into it is renamed from its tags ("04 Riff Raff.flac") and
filed into the music folder as Artist/Album, the way browser uploads are (uploads.py).

Every half minute the folder is looked through. A file is only taken once it has stopped
changing (the same size and time on two looks in a row, and untouched for the settle time), so
a song still being copied in is left alone. Covers next to the songs go along with them; ZIPs
are unpacked; folders left empty are tidied away; anything else stays where it is.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

from . import uploads
from .tags import AUDIO_EXTS, read_tags

log = logging.getLogger("shelf.watch")
EVERY = 30


class Watcher:
    def __init__(self, folder: Callable[[], Path | None], root: Callable[[], Path | None],
                 on_filed: Callable[[int], None] | None = None, settle: float = 30,
                 music: Callable[[], list[Path]] | None = None):
        self.folder, self.root, self.on_filed, self.settle = folder, root, on_filed, settle
        self.music = music or (lambda: [r for r in [root()] if r])  # every music folder (none may overlap the inbox)
        self._seen: dict[Path, tuple[int, float]] = {}
        self._left: dict[Path, tuple[int, float]] = {}  # files left where they are (unreadable, already filed)
        self._warned = False
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._loop, name="shelf-watch", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(EVERY):
            try:
                self.tick()
            except Exception:  # keep watching
                log.exception("Filing from the watch folder failed")

    def tick(self, now: float | None = None) -> int:
        """Look once; file what's settled. Returns how many songs were added."""
        now = time.time() if now is None else now
        inbox, root = self.folder(), self.root()
        if not inbox or not root or not inbox.is_dir():
            return 0
        # Never inside, around or the same as a music folder: songs would be "filed" onto
        # themselves and deleted as duplicates. Checked every time (music folders can change).
        if overlaps(inbox, [root, *self.music()]):
            if not self._warned:
                log.warning("The watch folder %s overlaps a music folder, so it's left alone: pick a folder outside them", inbox)
                self._warned = True
            return 0
        self._warned = False
        seen, ready = {}, []
        for p in inbox.rglob("*"):
            if not p.is_file() or p.name.startswith("."):
                continue
            st = p.stat()
            seen[p] = (st.st_size, st.st_mtime)
            if self._seen.get(p) == seen[p] and now - st.st_mtime >= self.settle and self._left.get(p) != seen[p]:
                ready.append(p)
        self._seen = seen
        # Songs first (so their covers know where their album went), then ZIPs, then pictures.
        order = lambda p: (p.suffix.lower() in uploads.IMAGE_EXTS, p.suffix.lower() == ".zip", str(p))
        added = 0
        for p in sorted(ready, key=order):
            ext, group = p.suffix.lower(), f"watch:{p.parent}"
            try:
                # The files are someone's own: nothing here is ever deleted (keep=True). One Shelf
                # can't read, or one the library already has, stays where it is.
                if ext in AUDIO_EXTS:
                    info = read_tags(p)
                    name = p.name
                    if info and info.title:
                        number = f"{info.track_no:02d} " if info.track_no else ""
                        name = uploads.safe_part(f"{number}{info.title}", p.stem) + ext
                    r = uploads.place_audio(p, name, root, group, keep=True)
                    added += r["status"] == "added"
                    if r["status"] != "added":
                        self._left[p] = seen[p]
                        log.info("Left %s in the watch folder: %s", p.name, r.get("reason") or "the library already has it")
                elif ext == ".zip":
                    r = uploads.place_zip(p, root, group, keep=True)
                    added += r.get("added", 0)
                    if p.exists():
                        self._left[p] = seen[p]
                elif ext in uploads.IMAGE_EXTS and uploads._recall(group):
                    if uploads.place_image(p, p.name, root, group, keep=True)["status"] != "added":
                        self._left[p] = seen[p]
            except OSError as e:
                log.warning("Couldn’t file %s from the watch folder: %s", p.name, e)
        for d in sorted((d for d in inbox.rglob("*") if d.is_dir()), key=lambda d: -len(d.parts)):
            try:
                d.rmdir()  # only if empty
            except OSError:
                pass
        if added:
            log.info("Filed %d songs from the watch folder", added)
            if self.on_filed:
                self.on_filed(added)
        return added


def overlaps(folder: Path, music: list[Path]) -> bool:
    """Whether `folder` is a music folder, inside one, or holds one."""
    try:
        f = folder.resolve()
    except OSError:
        return True
    for m in music:
        try:
            r = m.resolve()
        except OSError:
            continue
        if f == r or r in f.parents or f in r.parents:
            return True
    return False
