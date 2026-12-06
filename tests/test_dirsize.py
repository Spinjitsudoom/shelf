"""Folder sizes for Admin and Settings: one listing, kept a minute (dirsize.py)."""

from shelf import dirsize


def test_counts_the_files_of_a_kind_and_keeps_the_total_a_minute(tmp_path):
    (tmp_path / "a.webp").write_bytes(b"x" * 10)
    (tmp_path / "b.webp").write_bytes(b"x" * 5)
    (tmp_path / "c.m4a").write_bytes(b"x" * 100)
    (tmp_path / "sub.webp").mkdir()
    assert dirsize.size(tmp_path, ".webp", now=0) == 15
    assert dirsize.size(tmp_path, ".m4a", now=0) == 100
    (tmp_path / "d.webp").write_bytes(b"x" * 7)
    assert dirsize.size(tmp_path, ".webp", now=30) == 15  # the admin page asks every few seconds
    assert dirsize.size(tmp_path, ".webp", now=61) == 22
    (tmp_path / "e.webp").write_bytes(b"x")
    dirsize.forget()  # cleared the cache: counted again at once
    assert dirsize.size(tmp_path, ".webp", now=62) == 23


def test_a_missing_folder_is_empty(tmp_path):
    assert dirsize.size(tmp_path / "nope", ".webp") == 0
