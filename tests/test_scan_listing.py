"""Listing the library and finding covers from folder listings (scanner._walk,
covers.find_folder_image): the owner's Windows server spent 200-600 s a scan asking the drive
about each of 36,000 songs and every file beside them, one at a time."""

import os
from pathlib import Path

from shelf import covers, scanner
from shelf.db import session


def test_walk_lists_the_songs_with_their_dates_and_sizes(tmp_path):
    (tmp_path / "A" / "Album").mkdir(parents=True)
    (tmp_path / "A" / "Album" / "01 Song.mp3").write_bytes(b"x" * 10)
    (tmp_path / "A" / "Album" / "02 Song.FLAC").write_bytes(b"x" * 20)
    (tmp_path / "A" / "Album" / "cover.jpg").write_bytes(b"img")
    (tmp_path / "A" / "Album" / ".hidden.mp3").write_bytes(b"x")
    (tmp_path / ".trash").mkdir()
    (tmp_path / ".trash" / "gone.mp3").write_bytes(b"x")
    (tmp_path / "B").mkdir()
    (tmp_path / "B" / "song.m4a").write_bytes(b"x" * 5)
    os.symlink(tmp_path / "B", tmp_path / "C")  # a linked folder is followed
    got = {str(p.relative_to(tmp_path)): (m, s) for p, m, s in scanner._walk([tmp_path])}
    assert set(got) == {"A/Album/01 Song.mp3", "A/Album/02 Song.FLAC", "B/song.m4a", "C/song.m4a"}
    st = (tmp_path / "A" / "Album" / "01 Song.mp3").stat()
    assert got["A/Album/01 Song.mp3"] == (st.st_mtime, 10)


def test_walk_goes_on_past_a_folder_it_cant_read(tmp_path, monkeypatch):
    (tmp_path / "A").mkdir()
    (tmp_path / "A" / "a.mp3").write_bytes(b"x")
    (tmp_path / "B").mkdir()
    (tmp_path / "B" / "b.mp3").write_bytes(b"x")
    real = os.scandir

    def scandir(path):
        if str(path).endswith("A"):
            raise PermissionError(path)
        return real(path)
    monkeypatch.setattr(scanner.os, "scandir", scandir)
    assert [p.name for p, _, _ in scanner._walk([tmp_path])] == ["b.mp3"]


def test_cover_from_the_folder_listing(tmp_path):
    (tmp_path / "01 Song.mp3").write_bytes(b"x")
    (tmp_path / "back.jpg").write_bytes(b"x")
    (tmp_path / "Folder.JPG").write_bytes(b"x")
    (tmp_path / "cover.png").mkdir()  # a folder with an image's name isn't a cover
    assert covers.find_folder_image(tmp_path) == tmp_path / "Folder.JPG"
    lone = tmp_path / "lone"
    lone.mkdir()
    (lone / "scan.webp").write_bytes(b"x")
    assert covers.find_folder_image(lone) == lone / "scan.webp"
    assert covers.find_folder_image(tmp_path / "missing") is None


def test_only_image_names_are_asked_about(tmp_path, monkeypatch):
    for i in range(30):
        (tmp_path / f"{i:02} Song.flac").write_bytes(b"x")
    (tmp_path / "cover.jpg").write_bytes(b"x")
    asked = []
    real = os.DirEntry.is_file
    monkeypatch.setattr(covers, "_is_file", lambda e: asked.append(e.name) or real(e))
    assert covers.find_folder_image(tmp_path) == tmp_path / "cover.jpg"
    assert asked == ["cover.jpg"]


def test_a_song_whose_date_reads_a_hair_different_is_not_read_again(client):
    """Windows gives a file's date from the folder listing a hair apart from the one it gives
    when asked about the file alone; switching to listings mustn't read the whole library again."""
    cfg = client.app.state.cfg
    with session(cfg.db_path) as conn:
        conn.execute("UPDATE tracks SET mtime = mtime + 0.0004")
    res = scanner.scan(cfg)
    assert res.updated == 0 and res.added == 0
    with session(cfg.db_path) as conn:
        conn.execute("UPDATE tracks SET mtime = mtime + 2")
    assert scanner.scan(cfg).updated == 4  # a real change is still seen


def test_a_scan_says_where_its_time_went(client):
    res = scanner.scan(client.app.state.cfg)
    for part in ("listing", "removing", "albums", "albums: of which covers", "albums: saving", "albums: credits"):
        assert part in res.parts and res.parts[part] >= 0
