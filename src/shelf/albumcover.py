"""An album's cover set in the tag editor (Admin → Edit tags → an album).

The picture is checked and made a JPEG of at most 1500 px (prepare). It goes into the album's
folder as cover.jpg (place): the pictures there that Shelf would show before it are moved into
Shelf's data folder, never deleted. A folder holding other albums' songs too (loose songs in an
artist folder) gets no cover.jpg, which would become every album's cover there (shares_folder):
the cover is kept in Shelf's data folder for that album instead (coverfix.save). The picture is
also written into the album's songs that have none (tagwrite.embed_cover, run by tagedit.py).
"""

from __future__ import annotations

import io
import os
import shutil
import time
from pathlib import Path

from PIL import Image, ImageOps

from .covers import _IMAGE_EXTS, find_folder_image
from .scanner import album_dir

MAX_BYTES = 20 * 1024 * 1024
MAX_SIDE = 1500
NAME = "cover.jpg"


def prepare(data: bytes) -> bytes:
    """The picture as a JPEG (quality 90), its longest side at most 1500 px."""
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE))
    except Exception as e:  # not a picture, or one Pillow can't read
        raise ValueError("That isn’t a picture Shelf can read") from e
    out = io.BytesIO()
    img.save(out, "JPEG", quality=90)
    return out.getvalue()


def _aside(path: Path, aside_dir: Path) -> Path:
    aside_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = aside_dir / f"{stamp}-{path.parent.name}-{path.name}"
    n = 1
    while target.exists():
        n += 1
        target = aside_dir / f"{stamp}-{n}-{path.parent.name}-{path.name}"
    shutil.move(path, target)  # the data folder may be on another drive
    return target


def place(folder: Path, song_dirs: set[Path], jpeg: bytes, aside_dir: Path) -> tuple[Path, list[Path]]:
    """Write `jpeg` as cover.jpg in `folder`; return it and where the pictures it replaces went.
    Every cover.* in `folder` is moved aside, and in each disc folder of `song_dirs` whatever
    Shelf would show first."""
    moved = []
    for p in sorted(folder.iterdir()):
        if p.stem.lower() == "cover" and p.suffix.lower() in _IMAGE_EXTS and p.is_file():
            moved.append(_aside(p, aside_dir))
    for d in sorted(song_dirs):
        if d == folder:
            continue
        while (first := find_folder_image(d)) is not None:
            moved.append(_aside(first, aside_dir))
    target = folder / NAME
    part = folder / f".{NAME}.part"
    try:
        part.write_bytes(jpeg)
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)
    return target, moved


def shares_folder(conn, album_key: str, folder: Path) -> bool:
    """Whether songs of another album have `folder` as their album folder too."""
    prefix = str(folder) + os.sep
    for r in conn.execute("SELECT path FROM tracks WHERE album_key != ? AND substr(path, 1, ?) = ?",
                          (album_key, len(prefix), prefix)):
        if album_dir(Path(r["path"])) == folder:
            return True
    return False
