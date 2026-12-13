"""Writing tags into music files (tagwrite.py): only what was asked changes, and a write that
goes wrong leaves the original file exactly as it was."""

import os
import sys

import mutagen
import pytest
from mutagen.flac import FLAC
from mutagen.id3 import ID3

from conftest import make_track
from shelf import tags, tagwrite
from shelf.tagwrite import TagWriteError, write_tags


def leftovers(folder):
    return [p.name for p in folder.iterdir() if ".shelf-edit" in p.name]


@pytest.mark.parametrize("fmt", ["mp3", "flac", "m4a", "ogg"])
def test_writes_each_format(tmp_path, fmt):
    p = tmp_path / f"song.{fmt}"
    make_track(p, title="Old", artist="Band", album="Frist", track=1, genre="Pop", fmt=fmt)
    before = tags.read_tags(p).duration
    write_tags(p, {"title": "New", "album": "First", "year": 1999, "genre": "Rock"})
    info = tags.read_tags(p)
    assert (info.title, info.album, info.year, info.genre, info.artist) == ("New", "First", 1999, "Rock", "Band")
    assert abs(info.duration - before) < 0.1
    assert leftovers(tmp_path) == []


def test_other_tags_stay(tmp_path, cover_jpg):
    p = tmp_path / "song.flac"
    make_track(p, title="Old", artist="Band", album="A", track=1, fmt="flac", cover=cover_jpg)
    f = FLAC(p)
    f["REPLAYGAIN_TRACK_GAIN"] = "-6.50 dB"
    f["MUSICBRAINZ_TRACKID"] = "abc"
    f.save()
    art = tags.embedded_art(p)
    assert art
    write_tags(p, {"title": "New"})
    f = FLAC(p)
    assert f["title"] == ["New"]
    assert f["REPLAYGAIN_TRACK_GAIN"] == ["-6.50 dB"] and f["MUSICBRAINZ_TRACKID"] == ["abc"]
    assert tags.embedded_art(p) == art


def test_id3_version_kept(tmp_path):
    p = tmp_path / "song.mp3"
    make_track(p, title="Old", artist="Band", album="A", track=1)
    ID3(p).save(v2_version=3)
    assert ID3(p).version[:2] == (2, 3)
    write_tags(p, {"title": "New"})
    assert ID3(p).version[:2] == (2, 3)
    assert str(ID3(p)["TIT2"]) == "New"


@pytest.mark.parametrize("fmt", ["mp3", "flac", "m4a"])
def test_totals_kept(tmp_path, fmt):
    p = tmp_path / f"song.{fmt}"
    make_track(p, title="T", artist="Band", album="A", track="3/12", fmt=fmt)
    f = mutagen.File(p)
    if fmt == "mp3":
        from mutagen.id3 import TPOS
        f.tags.add(TPOS(encoding=3, text="1/2"))
    elif fmt == "flac":
        f["discnumber"] = "1/2"
    else:
        f["disk"] = [(1, 2)]
    f.save()
    write_tags(p, {"track_no": 4})
    f = mutagen.File(p)
    if fmt == "mp3":
        assert (str(f["TRCK"]), str(f["TPOS"])) == ("4/12", "1/2")
    elif fmt == "flac":
        assert (f["tracknumber"], f["discnumber"]) == (["4/12"], ["1/2"])
    else:
        assert (f["trkn"], f["disk"]) == ([(4, 12)], [(1, 2)])


def test_failed_check_leaves_original(tmp_path, monkeypatch):
    p = tmp_path / "song.flac"
    make_track(p, title="Old", artist="Band", album="A", track=1, fmt="flac")
    before = p.read_bytes()
    real = tagwrite._read_back

    def wrong(path):
        info = real(path)
        info.title = "Something else"
        return info

    monkeypatch.setattr(tagwrite, "_read_back", wrong)
    with pytest.raises(TagWriteError):
        write_tags(p, {"title": "New"})
    assert p.read_bytes() == before
    assert leftovers(tmp_path) == []


def test_in_use(tmp_path, monkeypatch):
    p = tmp_path / "song.mp3"
    make_track(p, title="Old", artist="Band", album="A", track=1)
    before = p.read_bytes()

    def refuse(src, dst):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(tagwrite.os, "replace", refuse)
    with pytest.raises(TagWriteError) as e:
        write_tags(p, {"title": "New"})
    assert e.value.reason == "In use: try again in a moment"
    assert p.read_bytes() == before
    assert leftovers(tmp_path) == []


def test_unsupported(tmp_path):
    p = tmp_path / "song.mp3"
    p.write_bytes(b"not music at all" * 100)
    with pytest.raises(TagWriteError) as e:
        write_tags(p, {"title": "New"})
    assert e.value.reason.startswith("Can’t tag this kind of file")
    assert leftovers(tmp_path) == []


def test_title_cannot_be_empty(tmp_path):
    p = tmp_path / "song.mp3"
    make_track(p, title="Old", artist="Band", album="A", track=1)
    with pytest.raises(TagWriteError) as e:
        write_tags(p, {"title": "  "})
    assert e.value.reason == "A song needs a title"


def test_empty_removes_field(tmp_path):
    p = tmp_path / "song.flac"
    make_track(p, title="Old", artist="Band", album="A", track=1, fmt="flac", genre="Pop")
    write_tags(p, {"genre": ""})
    assert tags.read_tags(p).genre is None


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs a folder this user can't write")
def test_read_only_folder(tmp_path):
    d = tmp_path / "ro"
    p = d / "song.mp3"
    make_track(p, title="Old", artist="Band", album="A", track=1)
    before = p.read_bytes()
    d.chmod(0o555)
    try:
        with pytest.raises(TagWriteError) as e:
            write_tags(p, {"title": "New"})
        assert "can’t write" in e.value.reason
        assert p.read_bytes() == before
    finally:
        d.chmod(0o755)


# ---------- a cover written into a song (the tag editor's album cover) ----------

def _jpeg(colour=(10, 200, 10)):
    import io

    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (64, 64), colour).save(out, "JPEG", quality=90)
    return out.getvalue()


@pytest.mark.parametrize("fmt", ["mp3", "flac", "m4a", "ogg", "opus"])
def test_embed_cover_each_format(tmp_path, fmt):
    p = tmp_path / f"song.{fmt}"
    make_track(p, title="Song", artist="Band", album="First", track=3, genre="Pop", fmt=fmt)
    before = tags.read_tags(p)
    assert not before.has_art
    jpeg = _jpeg()
    tagwrite.embed_cover(p, jpeg)
    after = tags.read_tags(p)
    assert after.has_art and tags.embedded_art(p) == jpeg
    assert (after.title, after.artist, after.album, after.track_no, after.genre) == ("Song", "Band", "First", 3, "Pop")
    assert abs(after.duration - before.duration) < 0.1
    assert leftovers(tmp_path) == []


def test_embed_cover_refuses_what_cant_hold_one(tmp_path):
    p = tmp_path / "song.wma"
    make_track(p, title="Song", artist="Band", album="First", track=1, fmt="wma")
    was = p.read_bytes()
    with pytest.raises(TagWriteError) as e:
        tagwrite.embed_cover(p, _jpeg())
    assert "can’t hold a cover" in e.value.reason
    assert p.read_bytes() == was and leftovers(tmp_path) == []
