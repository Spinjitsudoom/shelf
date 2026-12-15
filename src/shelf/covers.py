"""Album cover lookup, resizing/caching, and accent-color extraction."""

from __future__ import annotations

import hashlib
import io
import os
import threading
from pathlib import Path

from PIL import Image, ImageOps

from .tags import embedded_art

COVER_SIZES = (160, 320, 640, 1200)
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_PREFERRED = ("cover", "folder", "front", "album", "albumart", "albumartlarge")


def _is_file(entry: os.DirEntry) -> bool:
    try:
        return entry.is_file()
    except OSError:
        return False


# Revisions of covers replaced at the same path (cover_revs): loaded at start, bumped by the tag editor.
_revs: dict[str, int] = {}


def load_revs(conn) -> None:
    _revs.clear()
    _revs.update({r[0]: r[1] for r in conn.execute("SELECT src, rev FROM cover_revs")})


def version(cover_src: str | None) -> str | None:
    """The short version in a cover's URL (?v=): it changes when the cover does."""
    if not cover_src:
        return None
    rev = _revs.get(cover_src)
    return hashlib.sha1((f"{cover_src}#{rev}" if rev else cover_src).encode()).hexdigest()[:10]


def bump(conn, cover_src: str) -> None:
    """The picture at `cover_src` was replaced: give it a new version."""
    rev = _revs.get(cover_src, 0) + 1
    conn.execute("INSERT INTO cover_revs(src, rev) VALUES(?, ?) ON CONFLICT(src) DO UPDATE SET rev = excluded.rev",
                 (cover_src, rev))
    _revs[cover_src] = rev


def find_folder_image(folder: Path) -> Path | None:
    """Pick the most likely front cover image sitting next to the tracks."""
    try:
        with os.scandir(folder) as it:
            names = [e.name for e in it if os.path.splitext(e.name)[1].lower() in _IMAGE_EXTS and _is_file(e)]
    except OSError:
        return None
    return pick_folder_image(folder, names)


def pick_folder_image(folder: Path, names: list[str]) -> Path | None:
    """find_folder_image, from the names of the pictures in the folder (a scan has listed them)."""
    images = sorted((folder / n for n in names), key=lambda p: p.name)
    if not images:
        return None
    by_stem = {p.stem.lower(): p for p in images}
    for name in _PREFERRED:
        if name in by_stem:
            return by_stem[name]
    for p in images:
        stem = p.stem.lower()
        if "cover" in stem or "front" in stem:
            return p
    # Only trust an arbitrary image when it's the sole one in the folder.
    return images[0] if len(images) == 1 else None


def snap_size(size: int) -> int:
    for s in COVER_SIZES:
        if size <= s:
            return s
    return COVER_SIZES[-1]


def _source(cover_src: str) -> tuple[Path, bool]:
    """cover_src is either 'file:<path>' or 'embedded:<audio path>'."""
    kind, _, path = cover_src.partition(":")
    return Path(path), kind == "embedded"


def _load_source_bytes(cover_src: str) -> bytes | None:
    path, embedded = _source(cover_src)
    if embedded:
        return embedded_art(path)
    try:
        return path.read_bytes()
    except OSError:
        return None


def cache_path(cover_dir: Path, cover_src: str, size: int) -> Path | None:
    path, _ = _source(cover_src)
    try:
        mtime = os.stat(path).st_mtime
    except OSError:
        return None
    digest = hashlib.sha1(f"{cover_src}|{mtime}".encode()).hexdigest()[:20]
    return cover_dir / f"{digest}_{size}.webp"


def source_size(cover_src: str) -> tuple[int, int] | None:
    """A cover's width and height at its source, or None if it can't be read. A picture file's
    header is enough; art inside a song is read from its tags."""
    path, embedded = _source(cover_src)
    try:
        if embedded:
            raw = embedded_art(path)
            return Image.open(io.BytesIO(raw)).size if raw else None
        with Image.open(path) as img:
            return img.size
    except Exception:  # gone, or not a picture Pillow can read
        return None


def size_of(conn, cover_src: str) -> tuple[int, int] | None:
    """source_size(), kept in the cover_sizes table until the file changes."""
    try:
        mtime = _source(cover_src)[0].stat().st_mtime
    except OSError:
        return None
    row = conn.execute("SELECT mtime, width, height FROM cover_sizes WHERE src = ?", (cover_src,)).fetchone()
    if row and row[0] == mtime:
        return (row[1], row[2]) if row[1] else None
    size = source_size(cover_src)
    conn.execute("INSERT INTO cover_sizes(src, mtime, width, height) VALUES(?, ?, ?, ?) ON CONFLICT(src) DO UPDATE"
                 " SET mtime = excluded.mtime, width = excluded.width, height = excluded.height",
                 (cover_src, mtime, *(size or (None, None))))
    conn.commit()
    return size


# One lock per thumbnail (in 64 stripes): requests asking for the same one at once wait for the
# first to make it, instead of all writing the same file (on Windows: "WinError 32: being used by
# another process", and a missing cover).
_making = [threading.Lock() for _ in range(64)]


def get_cover(cover_dir: Path, cover_src: str, size: int) -> Path | None:
    """Return a cached, resized WebP of the cover, generating it on first request."""
    size = snap_size(size)
    target = cache_path(cover_dir, cover_src, size)
    if target is None:
        return None
    if target.exists():
        return target
    with _making[hash(target.name) % len(_making)]:
        if target.exists():  # made while this one waited
            return target
        return _make_cover(cover_src, size, target)


def _make_cover(cover_src: str, size: int, target: Path) -> Path | None:
    raw = _load_source_bytes(cover_src)
    if not raw:
        return None
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        return None
    img.thumbnail((size, size), Image.Resampling.LANCZOS)
    tmp = target.with_name(f"{target.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        img.save(tmp, "WEBP", quality=86, method=4)
        tmp.replace(target)
    except OSError:
        tmp.unlink(missing_ok=True)
        if not target.exists():  # another Shelf (or the scanner's warm-up) may have just made it
            raise
    return target


def accent_color(image_path: Path) -> str | None:
    """A vivid-but-not-garish color from the cover, for tinting the album page."""
    try:
        img = Image.open(image_path).convert("RGB")
    except Exception:
        return None
    img.thumbnail((64, 64))
    pal = img.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    palette = pal.getpalette() or []
    counts = sorted(pal.getcolors() or [], reverse=True)
    best, best_score = None, float("-inf")
    total = sum(c for c, _ in counts) or 1
    for count, idx in counts:
        r, g, b = palette[idx * 3: idx * 3 + 3]
        mx, mn = max(r, g, b), min(r, g, b)
        light = (mx + mn) / 510
        sat = 0 if mx == mn else (mx - mn) / (255 - abs(mx + mn - 255) or 1)
        # Favor colors that are common, saturated, and mid-lightness; near-black and
        # near-white only win when the cover has nothing else to offer.
        score = (count / total) * 0.6 + sat * 0.8 - abs(light - 0.5) * 0.6
        if light < 0.1 or light > 0.92:
            score -= 1.0
        if score > best_score:
            best, best_score = (r, g, b), score
    if best is None:
        return None
    return "#{:02x}{:02x}{:02x}".format(*best)
