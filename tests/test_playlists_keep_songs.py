"""Playlists keep their songs through a scan that can't see them: the music moved to another
folder, a drive unplugged, a folder that couldn't be read for a moment. Owner (2026-12-07):
"anytime I change the music's location or unplug the drive I lose all the songs in my playlists".

A song the scan finds gone is kept in each playlist as a missing song, in its place
(missing.py); when it's back (the drive plugged in, the same song at its new address) the
scan's follow-up puts the real song back. A folder that couldn't be listed, or a music folder
that lists nothing at all, isn't taken for its songs being gone."""

import shutil

from shelf import scanner
from shelf.db import session


def login(c):
    assert c.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200


def ids(client):
    with session(client.app.state.cfg.db_path) as conn:
        return {r["title"]: r["id"] for r in conn.execute("SELECT id, title FROM tracks")}


def playlist(client, titles):
    t = ids(client)
    made = client.post("/api/playlists", json={"name": "Keep", "songs": [{"trackId": t[x]} for x in titles]}).json()
    return made["id"]


def shown(client, pid):
    p = client.get(f"/api/playlists/{pid}").json()
    return [t["title"] for t in p["tracks"]], [(m["title"], m["after"]) for m in p["missingSongs"]]


def scan(client):
    client.app.state.scanner.run_once()


def test_songs_moved_to_another_folder_stay_in_the_playlist(client, library):
    login(client)
    pid = playlist(client, ["Closer", "Early", "Opening"])
    (library / "Moved").mkdir()
    shutil.move(library / "Band", library / "Moved" / "Band")
    scan(client)
    assert shown(client, pid) == (["Closer", "Early", "Opening"], [])
    with session(client.app.state.cfg.db_path) as conn:
        paths = [r["path"] for r in conn.execute(
            "SELECT t.path FROM playlist_tracks e JOIN tracks t ON t.id = e.track_id WHERE e.playlist_id = ?", (pid,))]
    assert all("Moved" in p for p in paths if "Band" in p)


def test_a_song_gone_waits_in_its_place_until_it_is_back(client, library):
    login(client)
    pid = playlist(client, ["Closer", "Early", "Opening"])
    away = library.parent / "away"
    shutil.move(library / "band", away)  # Early (and Late) leave the library
    scan(client)
    assert shown(client, pid) == (["Closer", "Opening"], [("Early", 1)])
    shutil.move(away, library / "band")
    scan(client)
    assert shown(client, pid) == (["Closer", "Early", "Opening"], [])


def test_order_dates_and_transitions_survive(client, library):
    login(client)
    pid = playlist(client, ["Opening", "Closer"])
    with session(client.app.state.cfg.db_path) as conn:
        conn.execute("UPDATE playlist_tracks SET transition = 'blend', suggested = 1 WHERE playlist_id = ?", (pid,))
    before = client.get(f"/api/playlists/{pid}").json()["tracks"]
    shutil.move(library / "Band", library / "Elsewhere")
    scan(client)
    after = client.get(f"/api/playlists/{pid}").json()["tracks"]
    assert [t["title"] for t in after] == ["Opening", "Closer"]
    assert [t.get("addedAt") for t in after] == [t.get("addedAt") for t in before]
    with session(client.app.state.cfg.db_path) as conn:
        assert [tuple(r) for r in conn.execute(
            "SELECT transition, suggested FROM playlist_tracks WHERE playlist_id = ? ORDER BY position", (pid,))] == [("blend", 1)] * 2


def test_a_folder_that_cant_be_read_keeps_its_songs(client, library, monkeypatch):
    login(client)
    pid = playlist(client, ["Closer", "Early", "Opening"])
    real = scanner.os.scandir

    def scandir(path):
        if str(path).endswith("2001 - First"):
            raise OSError("the network name is no longer available")
        return real(path)
    monkeypatch.setattr(scanner.os, "scandir", scandir)
    before = set(ids(client))
    scan(client)
    assert set(ids(client)) == before
    assert shown(client, pid) == (["Closer", "Early", "Opening"], [])


def test_a_music_folder_that_lists_nothing_keeps_its_songs(client, library):
    """A drive unplugged under a folder that stays (a mount point, a share's empty folder)."""
    login(client)
    pid = playlist(client, ["Closer", "Early", "Opening"])
    away = library.parent / "away"
    away.mkdir()
    for child in list(library.iterdir()):
        shutil.move(child, away / child.name)
    before = set(ids(client))
    scan(client)
    assert set(ids(client)) == before
    assert shown(client, pid) == (["Closer", "Early", "Opening"], [])


def test_walk_says_which_folders_it_couldnt_read(tmp_path, monkeypatch):
    (tmp_path / "A").mkdir()
    (tmp_path / "A" / "a.mp3").write_bytes(b"x")
    (tmp_path / "B").mkdir()
    (tmp_path / "B" / "b.mp3").write_bytes(b"x")
    real = scanner.os.scandir

    def scandir(path):
        if str(path).endswith("A"):
            raise PermissionError(path)
        return real(path)
    monkeypatch.setattr(scanner.os, "scandir", scandir)
    failed: list[str] = []
    assert [p.name for p, _, _ in scanner._walk([tmp_path], failed)] == ["b.mp3"]
    assert failed == [str(tmp_path / "A")]
