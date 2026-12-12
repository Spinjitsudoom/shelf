"""The tag editor's API in Admin (/api/admin/tags/…): admins only; search, every artist, one
artist, an album to edit, saving it and renaming an artist as a background job."""

import threading
import time

from fastapi.testclient import TestClient

from conftest import make_track
from shelf import tagedit

ROUTES = [
    ("get", "/api/admin/tags/search?q=first"), ("get", "/api/admin/tags/artists"),
    ("get", "/api/admin/tags/artist?name=Band"), ("get", "/api/admin/tags/album/1"),
    ("get", "/api/admin/tags/genres"), ("post", "/api/admin/tags/album/1"),
    ("get", "/api/admin/tags/rename?name=Band&to=B"), ("post", "/api/admin/tags/rename"),
    ("get", "/api/admin/tags/job"),
]


def login(c, username="admin", password="hunter2"):
    assert c.post("/api/login", json={"username": username, "password": password}).status_code == 200


def wait_job(c):
    for _ in range(600):
        s = c.get("/api/admin/tags/job").json()
        if not s["running"]:
            return s
        time.sleep(0.05)
    raise AssertionError("the job never finished")


def album_id(c, title):
    return next(a["id"] for a in c.get("/api/albums").json() if a["title"] == title)


def test_admins_only(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    for method, url in ROUTES:
        kw = {"json": {}} if method == "post" else {}
        assert getattr(sam, method)(url, **kw).status_code == 403, url


def test_search_forgives_spelling(client):
    login(client)
    r = client.get("/api/admin/tags/search", params={"q": "frist"}).json()
    assert [a["title"] for a in r["albums"]] == ["First"]
    r = client.get("/api/admin/tags/search", params={"q": "closer"}).json()
    assert r["songs"][0]["title"] == "Closer" and r["songs"][0]["albumId"] == album_id(client, "First")


def test_every_artist_with_shared_credits(client, library):
    make_track(library / "Band" / "Duets" / "01 Duet.mp3", title="Duet", artist="Band & Guest", album="Duets", track=1)
    client.app.state.scanner.run_once()
    login(client)
    names = [a["name"] for a in client.get("/api/admin/tags/artists").json()]
    assert "Band" in names and "Guest" in names and names == sorted(names, key=str.casefold)
    page = client.get("/api/admin/tags/artist", params={"name": "Guest"}).json()
    assert page["albums"] == [] and [s["title"] for s in page["otherSongs"]] == ["Duet"]
    assert client.get("/api/admin/tags/artist", params={"name": "Nobody"}).status_code == 404


def test_edit_an_album(client):
    login(client)
    aid = album_id(client, "First")
    a = client.get(f"/api/admin/tags/album/{aid}").json()
    assert a["album"] == "First" and a["albumArtist"] == "Band" and [s["title"] for s in a["songs"]] == ["Opening", "Closer"]
    opening = a["songs"][0]["id"]
    r = client.post(f"/api/admin/tags/album/{aid}", json={"album": {"album": "Firsts", "year": 1999},
                                                           "songs": {str(opening): {"title": "Opener"}}})
    assert r.status_code == 200
    s = wait_job(client)
    assert s["failed"] == [] and s["done"] == 2
    a = client.get(f"/api/admin/tags/album/{aid}").json()
    assert (a["album"], a["year"], a["songs"][0]["title"]) == ("Firsts", 1999, "Opener")
    assert client.post(f"/api/admin/tags/album/{aid}", json={"album": {"album": "Firsts"}, "songs": {}}).status_code == 400


def test_one_job_at_a_time(client, monkeypatch):
    login(client)
    aid = album_id(client, "First")
    go = threading.Event()
    real = tagedit.write_tags

    def slow(path, changes):
        go.wait(10)
        return real(path, changes)

    monkeypatch.setattr(tagedit, "write_tags", slow)
    assert client.post(f"/api/admin/tags/album/{aid}", json={"album": {"year": 1990}, "songs": {}}).status_code == 200
    r = client.post(f"/api/admin/tags/album/{aid}", json={"album": {"year": 1991}, "songs": {}})
    assert r.status_code == 409 and r.json()["detail"] == "Another tag edit is still running"
    go.set()
    wait_job(client)


def test_rename_an_artist(client):
    login(client)
    assert client.get("/api/admin/tags/rename", params={"name": "Band", "to": "The Band"}).json() == \
        {"songs": 4, "albums": 2, "merges": 0}
    assert client.post("/api/admin/tags/rename", json={"name": "Band", "to": " "}).status_code == 400
    assert client.post("/api/admin/tags/rename", json={"name": "Band", "to": "The Band"}).status_code == 200
    assert wait_job(client)["failed"] == []
    names = [a["name"] for a in client.get("/api/admin/tags/artists").json()]
    assert names == ["The Band"]


def test_genres(client):
    login(client)
    aid = album_id(client, "First")
    client.post(f"/api/admin/tags/album/{aid}", json={"album": {"genre": "Rock"}, "songs": {}})
    wait_job(client)
    assert "Rock" in client.get("/api/admin/tags/genres").json()
