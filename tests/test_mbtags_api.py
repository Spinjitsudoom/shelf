"""The tag editor's MusicBrainz lookup (/api/admin/tags/album/{id}/musicbrainz): a sure release
gives the album's and its songs' details; otherwise the releases to choose from; a picked one is
remembered for the album."""

import io
import urllib.error

import pytest
from fastapi.testclient import TestClient

from shelf import mbtags, releases
from test_mbtags import G1, R1, R2, fake, release, search_hit
from test_tagedit_api import album_id, login


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(releases, "SPACING", 0)
    monkeypatch.setattr(releases, "BUSY_WAIT", 0)


def use(monkeypatch, pages):
    get = fake(pages)
    monkeypatch.setattr(mbtags, "_get", get)
    return get


def url(c, title="First"):
    return f"/api/admin/tags/album/{album_id(c, title)}/musicbrainz"


GENRES = {f"release-group/{G1}": {"genres": [{"name": "hard rock", "count": 3}]}}


def test_sure_release_gives_values(client, monkeypatch):
    use(monkeypatch, {"release/?query": {"releases": [search_hit(R1)]}, f"release/{R1}": release(R1), **GENRES})
    login(client)
    r = client.get(url(client)).json()
    assert r["release"] == {"id": R1, "title": "First", "artist": "Band", "year": 1999}
    assert r["album"] == {"album": "First", "albumArtist": "Band", "year": 1999, "genre": "Hard Rock"}
    songs = {s["title"]: s["id"] for s in client.get(f"/api/admin/tags/album/{album_id(client, 'First')}").json()["songs"]}
    assert r["songs"][str(songs["Closer"])] == {"title": "Closer", "artist": "Band", "trackNo": 2, "genre": "Hard Rock"}


def test_unsure_gives_choices(client, monkeypatch):
    use(monkeypatch, {"release/?query": {"releases": [search_hit(R2, tracks=12)]}})
    login(client)
    r = client.get(url(client)).json()
    assert [c["id"] for c in r["choices"]] == [R2] and r["choices"][0]["tracks"] == 12


def test_picked_release_is_remembered(client, monkeypatch):
    get = use(monkeypatch, {f"release/{R2}": release(R2, lengths=(90000, 90000)), **GENRES})
    login(client)
    r = client.get(url(client), params={"release": R2}).json()
    assert r["release"]["id"] == R2
    again = client.get(url(client)).json()
    assert again["release"]["id"] == R2
    assert not any("query" in c for c in get.calls)  # never searched


def test_bad_release_id_400(client):
    login(client)
    assert client.get(url(client), params={"release": "nope"}).status_code == 400


def test_busy_503(client, monkeypatch):
    def get(u, timeout=20):
        raise urllib.error.HTTPError(u, 503, "busy", {}, io.BytesIO(b""))

    monkeypatch.setattr(mbtags, "_get", get)
    login(client)
    r = client.get(url(client))
    assert r.status_code == 503 and "busy" in r.json()["detail"]


def test_unreachable_502(client, monkeypatch):
    def get(u, timeout=20):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(mbtags, "_get", get)
    login(client)
    assert client.get(url(client)).status_code == 502


def test_not_admin_403(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    assert sam.get(url(client)).status_code == 403


def test_a_button_press_goes_ahead_of_the_pass(client, monkeypatch):
    seen = []
    inner = fake({"release/?query": {"releases": [search_hit(R1)]}, f"release/{R1}": release(R1), **GENRES})

    def get(u, timeout=20):
        seen.append(getattr(releases._waiting, "on", False))
        return inner(u, timeout)

    monkeypatch.setattr(mbtags, "_get", get)
    login(client)
    assert client.get(url(client)).status_code == 200
    assert seen and all(seen)
