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


def test_titles_that_start_with_dots_are_songs_not_hidden_files(tmp_path):
    """"...Baby One More Time", "...Like Clockwork" were left out: a leading dot read as hidden."""
    (tmp_path / "...Like Clockwork (2013)").mkdir()
    (tmp_path / "...Like Clockwork (2013)" / "01 ...Like Clockwork.mp3").write_bytes(b"x")
    (tmp_path / "Album").mkdir()
    (tmp_path / "Album" / "...Baby One More Time.mp3").write_bytes(b"x")
    (tmp_path / "Album" / "._...Baby One More Time.mp3").write_bytes(b"x")  # a Mac's shadow copy: never music
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "a.mp3").write_bytes(b"x")
    got = sorted(p.name for p, _, _ in scanner._walk([tmp_path]))
    assert got == ["...Baby One More Time.mp3", "01 ...Like Clockwork.mp3"]


def test_on_linux_a_dotted_title_with_spaces_is_an_album(tmp_path, monkeypatch):
    """The owner's library moved to Linux, where a leading dot means hidden, and its Metallica box
    sets sit in ".And Justice for All (…) (1988)". Hidden folders (.Trash-1000, Samba's .recycle,
    Syncthing's .stversions, .git) have no spaces in their names; titles do."""
    monkeypatch.setattr(scanner, "WINDOWS", False)
    for name in (".And Justice for All (Remastered) (1988)", ".Trash-1000", ".recycle", ".stversions"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "One.mp3").write_bytes(b"x")
    (tmp_path / ".And Justice for All (Remastered) (1988)" / ".One Last Song.shelf-edit.mp3").write_bytes(b"x")
    got = [str(p.relative_to(tmp_path)) for p, _, _ in scanner._walk([tmp_path])]
    assert got == [".And Justice for All (Remastered) (1988)/One.mp3"]


def test_on_windows_hidden_is_what_windows_says(tmp_path, monkeypatch):
    """A dot isn't hidden on Windows: ".And Justice for All (1988)" is an album there. Folders
    Windows marks hidden (Syncthing's .stversions) stay out."""
    for name in (".And Justice for All (1988)", ".stversions"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "One.mp3").write_bytes(b"x")
    (tmp_path / "._One.mp3").write_bytes(b"x")
    (tmp_path / ".One.shelf-edit.mp3").write_bytes(b"x")  # a tag edit's copy, mid-write
    monkeypatch.setattr(scanner, "WINDOWS", True)
    monkeypatch.setattr(scanner, "_attributes", lambda e: scanner.FILE_ATTRIBUTE_HIDDEN if e.name == ".stversions" else 0)
    got = [str(p.relative_to(tmp_path)) for p, _, _ in scanner._walk([tmp_path])]
    assert got == [".And Justice for All (1988)/One.mp3"]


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
    cfg = client.app.state.cfg
    with session(cfg.db_path) as conn:
        conn.execute("UPDATE tracks SET mtime = mtime + 2 WHERE title = 'Late'")  # a change: albums worked out
    res = scanner.scan(cfg)
    for part in ("listing", "removing", "albums", "albums: of which covers", "albums: saving", "albums: credits"):
        assert part in res.parts and res.parts[part] >= 0


# Every ten minutes the owner's server scanned 53,770 songs that hadn't changed, then worked out
# all 4,447 albums again and asked the drive for each album folder's pictures: 25-50 s a scan,
# the time the server's pauses fell in. A scan that finds nothing new leaves the albums alone.

def _cover(cfg, album):
    with session(cfg.db_path) as conn:
        return conn.execute("SELECT cover_src FROM albums WHERE title = ?", (album,)).fetchone()[0]


def test_a_scan_that_finds_nothing_new_leaves_the_albums_alone(client, monkeypatch):
    cfg = client.app.state.cfg
    worked = []
    monkeypatch.setattr(scanner, "rebuild_albums", lambda *a, **k: worked.append(1))
    res = scanner.scan(cfg)
    assert res.added == res.updated == res.removed == 0
    assert worked == []
    assert res.albums == 2  # still counted


def test_a_picture_added_beside_the_songs_is_still_found(client, library, cover_jpg):
    cfg = client.app.state.cfg
    assert _cover(cfg, "Second") is None
    (library / "band" / "Second" / "folder.jpg").write_bytes(cover_jpg.read_bytes())
    scanner.scan(cfg)
    assert _cover(cfg, "Second") == f"file:{library / 'band' / 'Second' / 'folder.jpg'}"
    (library / "band" / "Second" / "folder.jpg").unlink()  # and taken away again
    scanner.scan(cfg)
    assert _cover(cfg, "Second") is None


def test_covers_come_from_the_scans_own_listing(client, library, cover_jpg, monkeypatch):
    """The walk has just listed every folder: the album step doesn't list them all again."""
    cfg = client.app.state.cfg
    (library / "Band" / "2001 - First" / "cover.jpg").write_bytes(cover_jpg.read_bytes())
    (library / "band" / "Second" / "front.png").write_bytes(cover_jpg.read_bytes())
    asked = []
    monkeypatch.setattr(covers, "find_folder_image", lambda d: asked.append(d))
    scanner.scan(cfg)
    assert asked == []
    assert _cover(cfg, "First") == f"file:{library / 'Band' / '2001 - First' / 'cover.jpg'}"
    assert _cover(cfg, "Second") == f"file:{library / 'band' / 'Second' / 'front.png'}"  # above its disc folders


def test_albums_are_worked_out_again_at_least_hourly(client, monkeypatch):
    cfg = client.app.state.cfg
    worked = []
    real = scanner.rebuild_albums
    monkeypatch.setattr(scanner, "rebuild_albums", lambda *a, **k: worked.append(1) or real(*a, **k))
    scanner.scan(cfg)
    assert worked == []
    later = scanner.time.time() + 3601
    monkeypatch.setattr(scanner.time, "time", lambda: later)
    scanner.scan(cfg)
    assert worked == [1]
