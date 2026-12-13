"""Write tags into a music file without ever risking the original (the tag editor in Admin).

The file is copied next to itself under a dot name (the scanner skips those), the changed
fields are written into the copy, the copy is read back and checked, and only then does it
take the original's place. Anything that goes wrong on the way removes the copy and leaves
the original exactly as it was. Only the fields asked for change; every other tag (covers,
ReplayGain, lyrics, MusicBrainz ids) stays, and an ID3 tag keeps its version.
"""

from __future__ import annotations

import base64
import errno
import os
import shutil
from pathlib import Path

import mutagen
import mutagen.flac
import mutagen.id3
import mutagen.mp4

from . import genres, tags

FIELDS = ("title", "artist", "album_artist", "album", "track_no", "disc_no", "year", "genre")
_INDEX = {"title": 0, "artist": 1, "album_artist": 2, "album": 3, "track_no": 4, "disc_no": 5, "year": 6, "genre": 7}
_NUMBERS = ("track_no", "disc_no")
# What the reader shows for a field that isn't there.
_FALLBACK = {"artist": "Unknown Artist"}
# Other spellings of the album artist key in Vorbis comments: the same field, dropped with it.
_ALBUM_ARTIST_ALIASES = ("album artist", "album_artist")


class TagWriteError(Exception):
    """A file that couldn't be written; `reason` is said to the admin."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _read_back(path: Path):
    """The copy as the scanner will read it (mutagen only: what it wrote must read back there)."""
    return tags._read_mutagen(path)


def _clean(changes: dict) -> dict:
    out = {}
    for k, v in changes.items():
        if k not in FIELDS:
            raise ValueError(f"Unknown field {k}")
        if isinstance(v, str):
            v = v.strip()
        if v == "":
            v = None
        if k in _NUMBERS or k == "year":
            v = int(v) if v is not None else None
        out[k] = v
    if "title" in out and not out["title"]:
        raise TagWriteError("A song needs a title")
    return out


def _with_total(old: str | None, n: int) -> str:
    """"4" in place of "3/12" keeps the total: "4/12"."""
    total = str(old or "").partition("/")[2].strip()
    return f"{n}/{total}" if total else str(n)


def _set(f, family: str, field: str, value) -> None:
    key = tags._KEYS[family][_INDEX[field]]
    t = f.tags
    if family == "id3":
        if value is None:
            t.delall(key)
            return
        old = str(t[key]) if key in t else None
        text = _with_total(old, value) if field in _NUMBERS else str(value)
        frame = getattr(mutagen.id3, key)
        t.setall(key, [frame(encoding=3, text=[text])])
    elif family == "mp4":
        if value is None:
            t.pop(key, None)
        elif field in _NUMBERS:
            old = t.get(key)
            total = old[0][1] if old else 0
            t[key] = [(value, total)]
        else:
            t[key] = [str(value)]
    else:  # vorbis, ape, asf: plain text values
        if family == "vorbis" and field == "album_artist":
            for alias in _ALBUM_ARTIST_ALIASES:
                if alias in t:
                    del t[alias]
        if value is None:
            if key in t:
                del t[key]
            return
        if field in _NUMBERS:
            old = t.get(key)
            old = str(old[0]) if old else None
            text = _with_total(old, value)
        else:
            text = str(value)
        t[key] = [text] if family in ("vorbis", "asf") else text


def _check(info, want: dict) -> bool:
    if info is None:
        return False
    for k, v in want.items():
        got = getattr(info, k)
        if v is None:
            if got not in (None, _FALLBACK.get(k)):
                return False
        elif k == "genre":
            if genres.norm(got or "") != genres.norm(v):
                return False
        elif got != v:
            return False
    return True


def _reason(e: OSError, default: str) -> str:
    if e.errno == errno.ENOSPC:
        return "The drive is full"
    if isinstance(e, FileNotFoundError):
        return "The file isn’t there any more"
    return default


def write_tags(path: Path, changes: dict) -> None:
    """Write `changes` (field -> value; None or "" removes the field) into the file at `path`.
    Raises TagWriteError, with the original untouched, when it can't."""
    want = _clean(changes)
    if not want:
        return

    def apply(f, family):
        for field, value in want.items():
            _set(f, family, field, value)

    _safely(Path(path), apply, lambda after: _check(after, want))


def embed_cover(path: Path, jpeg: bytes) -> None:
    """Write `jpeg` into the file at `path` as its front cover (the tag editor writes it only into
    songs that have none). Raises TagWriteError, with the original untouched, when it can't."""

    def apply(f, family):
        if isinstance(f, mutagen.flac.FLAC):
            f.add_picture(_picture(jpeg))
        elif family == "id3":
            f.tags.add(mutagen.id3.APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=jpeg))
        elif family == "mp4":
            f.tags["covr"] = [mutagen.mp4.MP4Cover(jpeg, imageformat=mutagen.mp4.MP4Cover.FORMAT_JPEG)]
        elif family == "vorbis":
            f.tags["metadata_block_picture"] = [base64.b64encode(_picture(jpeg).write()).decode("ascii")]
        else:
            raise TagWriteError("This kind of file can’t hold a cover")

    _safely(Path(path), apply, lambda after: after is not None and after.has_art)


def _picture(jpeg: bytes):
    pic = mutagen.flac.Picture()
    pic.type, pic.mime, pic.desc, pic.data = 3, "image/jpeg", "Cover", jpeg
    return pic


def _safely(path: Path, apply, check) -> None:
    """Copy the file next to itself, `apply(file, tag family)` to the copy, save it, read it back
    and `check(info)` it; only then does it take the original's place."""
    try:
        before = _read_back(path)
    except Exception:
        before = None  # not something mutagen reads: found out below, on the copy
    tmp = path.with_name(f".{path.stem}.shelf-edit{path.suffix}")
    try:
        try:
            shutil.copy2(path, tmp)
        except OSError as e:
            raise TagWriteError(_reason(e, "Shelf can’t write in this folder")) from e
        try:
            f = mutagen.File(tmp)
        except Exception as e:
            raise TagWriteError("Can’t tag this kind of file") from e
        if f is None:
            raise TagWriteError("Can’t tag this kind of file")
        version = None
        if f.tags is None:
            try:
                f.add_tags()
            except Exception as e:
                raise TagWriteError("Can’t tag this kind of file") from e
        family = tags._tag_family(f)
        if family is None:
            raise TagWriteError("Can’t tag this kind of file")
        if family == "id3":
            version = 3 if f.tags.version[1] == 3 else 4
        apply(f, family)
        try:
            f.save(v2_version=version) if version else f.save()
        except OSError as e:
            raise TagWriteError(_reason(e, "Shelf can’t write in this folder")) from e
        except Exception as e:
            raise TagWriteError("Can’t tag this kind of file") from e
        after = _read_back(tmp)
        if not check(after) or (before and abs(after.duration - before.duration) > 1):
            raise TagWriteError("The file didn’t read back right after writing, so it was left as it was")
        try:
            os.replace(tmp, path)
        except PermissionError as e:
            raise TagWriteError("In use: try again in a moment") from e
        except OSError as e:
            raise TagWriteError(_reason(e, "Shelf can’t write in this folder")) from e
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
