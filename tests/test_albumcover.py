"""albumcover.py: the tag editor's album cover. A picture checked and made a JPEG of at most
1500 px; cover.jpg placed in the album's folder with the pictures it replaces moved aside
(never deleted); and whether a folder holds other albums' songs too."""

import io

import pytest
from PIL import Image

from shelf import albumcover, covers
from shelf.db import init_db, session


def png(w, h, colour=(200, 30, 30)):
    out = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(out, "PNG")
    return out.getvalue()


def test_prepare_makes_a_jpeg_of_at_most_1500_px():
    jpeg = albumcover.prepare(png(3000, 1000))
    img = Image.open(io.BytesIO(jpeg))
    assert img.format == "JPEG" and img.size == (1500, 500)
    small = Image.open(io.BytesIO(albumcover.prepare(png(300, 300))))
    assert small.size == (300, 300)


def test_prepare_refuses_what_isnt_a_picture():
    with pytest.raises(ValueError, match="isn’t a picture"):
        albumcover.prepare(b"not a picture")


def test_place_moves_other_covers_aside_and_keeps_folder_jpg(tmp_path):
    album = tmp_path / "Band" / "First"
    album.mkdir(parents=True)
    (album / "cover.png").write_bytes(png(10, 10))
    (album / "folder.jpg").write_bytes(b"folder")
    aside = tmp_path / "data" / "covers-replaced"
    new = albumcover.prepare(png(50, 50, (0, 0, 255)))
    written, moved = albumcover.place(album, {album}, new, aside)
    assert written == album / "cover.jpg" and written.read_bytes() == new
    assert not (album / "cover.png").exists() and (album / "folder.jpg").read_bytes() == b"folder"
    assert [m.name.endswith("-First-cover.png") for m in moved] == [True]
    assert covers.find_folder_image(album) == written


def test_place_keeps_the_old_cover_jpg(tmp_path):
    album = tmp_path / "First"
    album.mkdir()
    (album / "cover.jpg").write_bytes(b"old cover")
    aside = tmp_path / "aside"
    _, moved = albumcover.place(album, {album}, albumcover.prepare(png(20, 20)), aside)
    assert [m.read_bytes() for m in moved] == [b"old cover"]
    _, again = albumcover.place(album, {album}, albumcover.prepare(png(30, 30)), aside)
    assert len(again) == 1 and again[0] != moved[0]  # a second replace doesn't overwrite the first


def test_place_moves_what_a_disc_folder_would_show_first(tmp_path):
    album = tmp_path / "Double"
    cd1, cd2 = album / "CD1", album / "CD2"
    cd1.mkdir(parents=True)
    cd2.mkdir()
    (cd1 / "front.jpg").write_bytes(b"front")
    (cd1 / "back.jpg").write_bytes(b"back")  # neither picked as a cover once front.jpg is gone: they stay
    (cd1 / "booklet.jpg").write_bytes(b"booklet")
    written, moved = albumcover.place(album, {cd1, cd2}, albumcover.prepare(png(20, 20)), tmp_path / "aside")
    assert written == album / "cover.jpg"
    assert [m.read_bytes() for m in moved] == [b"front"]
    assert covers.find_folder_image(cd1) is None and (cd1 / "back.jpg").exists() and (cd1 / "booklet.jpg").exists()


def test_shares_folder(tmp_path):
    db = tmp_path / "shelf.db"
    init_db(db)
    loose = tmp_path / "Band"
    with session(db) as conn:
        for i, (path, key) in enumerate([(loose / "a.mp3", "A"), (loose / "b.mp3", "B"),
                                         (loose / "First" / "c.mp3", "C")]):
            conn.execute("INSERT INTO tracks(path, mtime, size, title, artist, album, album_key, added_at) VALUES(?, 0, 0, ?, 'X', 'X', ?, 0)",
                         (str(path), f"song {i}", key))
        assert albumcover.shares_folder(conn, "A", loose)
        assert not albumcover.shares_folder(conn, "C", loose / "First")
