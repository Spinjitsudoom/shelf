"""The tag editor's API in Admin (/api/admin/tags/…): admins only; search, every artist, one
artist, an album to edit, saving it and renaming an artist as a background job."""

import threading
import time

from fastapi.testclient import TestClient

from conftest import make_track
from shelf import tagedit
from shelf.db import session

ROUTES = [
    ("get", "/api/admin/tags/search?q=first"), ("get", "/api/admin/tags/artists"),
    ("get", "/api/admin/tags/artist?name=Band"), ("get", "/api/admin/tags/album/1"),
    ("get", "/api/admin/tags/genres"), ("post", "/api/admin/tags/album/1"),
    ("get", "/api/admin/tags/rename?name=Band&to=B"), ("post", "/api/admin/tags/rename"),
    ("get", "/api/admin/tags/job"), ("post", "/api/admin/tags/cover"), ("post", "/api/admin/tags/cover/mbid"),
    ("get", "/api/admin/tags/cover/0123456789abcdef0123"),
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


# ---------- the album's cover ----------

def picture(colour, size=(64, 64), fmt="PNG"):
    import io

    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, fmt)
    return out.getvalue()


def stage(c, colour):
    r = c.post("/api/admin/tags/cover", content=picture(colour), headers={"Content-Type": "image/png"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert c.get("/" + body["image"]).headers["content-type"] == "image/jpeg"
    return body["cover"]


def shown_colour(c, aid):
    import io

    from PIL import Image
    v = c.get(f"/api/albums/{aid}").json()["cover"]
    img = Image.open(io.BytesIO(c.get(f"/api/albums/{aid}/cover?size=160&v={v}").content)).convert("RGB")
    return v, img.getpixel((img.width // 2, img.height // 2))


def near(a, b):
    return all(abs(x - y) < 30 for x, y in zip(a, b))


def test_a_picture_is_checked_when_picked(client):
    login(client)
    r = client.post("/api/admin/tags/cover", content=b"not a picture", headers={"Content-Type": "image/png"})
    assert r.status_code == 400 and "isn’t a picture" in r.json()["detail"]
    assert client.get("/api/admin/tags/cover/0123456789abcdef0123").status_code == 404


def test_a_cover_for_an_album_without_one(client, library, tmp_path):
    login(client)
    aid = album_id(client, "Second")
    token = stage(client, (0, 0, 255))
    r = client.post(f"/api/admin/tags/album/{aid}", json={"album": {}, "songs": {}, "cover": token})
    assert r.status_code == 200, r.text
    s = wait_job(client)
    assert s["failed"] == [] and s["total"] == 3  # the folder picture and two songs
    folder = library / "band" / "Second"
    assert (folder / "cover.jpg").is_file()
    from shelf import tags
    for song in (folder / "CD2" / "01 Late.flac", folder / " Disc 1" / "01 Early.flac"):
        assert tags.read_tags(song).has_art
    v1, colour = shown_colour(client, aid)
    assert near(colour, (0, 0, 255))
    assert client.get(f"/api/admin/tags/album/{aid}").json()["cover"] == v1
    # Again, red: the same cover.jpg path, a new version; the blue one is kept aside.
    token = stage(client, (255, 0, 0))
    client.post(f"/api/admin/tags/album/{aid}", json={"album": {}, "songs": {}, "cover": token})
    s = wait_job(client)
    assert s["failed"] == [] and s["total"] == 1  # the songs have art now: only the folder picture
    v2, colour = shown_colour(client, aid)
    assert v2 != v1 and near(colour, (255, 0, 0))
    kept = list((tmp_path / "data" / "covers-replaced").iterdir())
    assert [k.name.endswith("-Second-cover.jpg") for k in kept] == [True]


def test_songs_with_art_keep_their_own(client, library):
    from shelf import tags
    login(client)
    aid = album_id(client, "First")
    song = library / "Band" / "2001 - First" / "01 Opening.mp3"
    own = tags.embedded_art(song)
    client.post(f"/api/admin/tags/album/{aid}", json={"album": {}, "songs": {}, "cover": stage(client, (0, 255, 0))})
    s = wait_job(client)
    assert s["failed"] == [] and s["total"] == 1
    assert tags.embedded_art(song) == own
    assert near(shown_colour(client, aid)[1], (0, 255, 0))  # the folder picture beats the songs' own


def test_a_stale_cover_is_refused(client):
    login(client)
    aid = album_id(client, "Second")
    r = client.post(f"/api/admin/tags/album/{aid}", json={"album": {}, "songs": {}, "cover": "0123456789abcdef0123"})
    assert r.status_code == 400 and r.json()["detail"] == "Pick the cover again"
    r = client.post(f"/api/admin/tags/album/{aid}", json={"album": {}, "songs": {}, "cover": "../../etc"})
    assert r.status_code == 400


def test_a_folder_shared_with_other_albums_gets_no_cover_jpg(client, library):
    loose = library / "Loose"
    make_track(loose / "a.mp3", title="A song", artist="Loose", album="Alpha", track=1)
    make_track(loose / "b.mp3", title="B song", artist="Loose", album="Beta", track=1)
    client.app.state.scanner.run_once()
    login(client)
    alpha, beta = album_id(client, "Alpha"), album_id(client, "Beta")
    client.post(f"/api/admin/tags/album/{alpha}", json={"album": {}, "songs": {}, "cover": stage(client, (0, 0, 255))})
    s = wait_job(client)
    assert s["failed"] == []
    assert not (loose / "cover.jpg").exists()
    assert near(shown_colour(client, alpha)[1], (0, 0, 255))
    from shelf import tags
    assert tags.read_tags(loose / "a.mp3").has_art and not tags.read_tags(loose / "b.mp3").has_art
    assert client.get(f"/api/albums/{beta}").json()["cover"] is None


def test_renamed_and_a_new_cover_in_one_save(client, library):
    login(client)
    aid = album_id(client, "Second")
    client.post(f"/api/admin/tags/album/{aid}", json={"album": {"album": "Seconds"}, "songs": {},
                                                       "cover": stage(client, (0, 0, 255))})
    s = wait_job(client)
    assert s["failed"] == []
    assert album_id(client, "Seconds") == aid
    assert near(shown_colour(client, aid)[1], (0, 0, 255))


def test_a_cover_from_musicbrainz(client, monkeypatch):
    from shelf import coverfix
    monkeypatch.setattr(coverfix, "download", lambda mbid, get=None: picture((0, 255, 0), fmt="JPEG"))
    login(client)
    r = client.post("/api/admin/tags/cover/mbid", json={"mbid": "0" * 8 + "-0000-0000-0000-" + "0" * 12})
    assert r.status_code == 200 and r.json()["image"].startswith("api/admin/tags/cover/")
    assert client.post("/api/admin/tags/cover/mbid", json={"mbid": "nope"}).status_code == 400


def test_a_kept_cover_from_admin_gives_way(client, monkeypatch):
    from shelf import coverfix
    monkeypatch.setattr(coverfix, "download", lambda mbid, get=None: picture((255, 255, 0), fmt="JPEG"))
    login(client)
    aid = album_id(client, "Second")
    assert client.post(f"/api/admin/covers/{aid}", json={"mbid": "0" * 8 + "-0000-0000-0000-" + "0" * 12}).status_code == 200
    assert near(shown_colour(client, aid)[1], (255, 255, 0))
    found_dir = client.app.state.cfg.found_cover_dir
    assert any(found_dir.iterdir())
    client.post(f"/api/admin/tags/album/{aid}", json={"album": {}, "songs": {}, "cover": stage(client, (0, 0, 255))})
    assert wait_job(client)["failed"] == []
    assert near(shown_colour(client, aid)[1], (0, 0, 255))
    assert not any(found_dir.iterdir())


def test_the_artist_list_is_worked_out_once_until_the_library_changes(client, monkeypatch):
    """51,000 songs' credits split on every page and every search took seconds on the server."""
    from shelf import credits
    login(client)
    calls = []
    real = credits.names
    monkeypatch.setattr(credits, "names", lambda c: (calls.append(c), real(c))[1])
    first = client.get("/api/admin/tags/artists").json()
    assert calls
    client.get("/api/admin/tags/search", params={"q": "zzz"})  # Shelf's search index: built once, its own
    calls.clear()
    assert client.get("/api/admin/tags/artists").json() == first
    client.get("/api/admin/tags/search", params={"q": "band"})
    client.get("/api/admin/tags/artist", params={"name": "Band"})
    assert calls == []  # all from the list already worked out
    with session(client.app.state.cfg.db_path) as conn:
        conn.execute("UPDATE tracks SET artist = 'Band & Guest' WHERE title = 'Opening'")
        conn.commit()
    names = [a["name"] for a in client.get("/api/admin/tags/artists").json()]
    assert "Guest" in names or "Band & Guest" in names  # the change is seen


def test_the_artist_index(client):
    with session(client.app.state.cfg.db_path) as conn:
        idx = tagedit.artist_index(conn)
        songs = {r["title"]: r["id"] for r in conn.execute("SELECT id, title FROM tracks")}
        assert tagedit.artist_index(conn) is idx  # kept
    band = idx["band"]
    assert band["name"] in ("Band", "band") and len(band["albums"]) == 2
    assert sorted(band["songs"]) == sorted(songs.values())


def test_an_artist_page_has_covers(client, library):
    make_track(library / "Band" / "Duets" / "01 Duet.mp3", title="Duet", artist="Band & Guest", album="Duets", track=1)
    make_track(library / "Guest" / "Solo" / "01 Alone.mp3", title="Alone", artist="Guest", album="Solo", track=1)
    client.app.state.scanner.run_once()
    login(client)
    band = client.get("/api/admin/tags/artist", params={"name": "Band"}).json()
    first = next(a for a in band["albums"] if a["title"] == "First")
    assert first["cover"]  # its songs have art
    guest = client.get("/api/admin/tags/artist", params={"name": "Guest"}).json()
    assert [s["title"] for s in guest["otherSongs"]] == ["Duet"] and "cover" in guest["otherSongs"][0]
