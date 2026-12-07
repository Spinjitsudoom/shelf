"""Every MusicBrainz request in Shelf goes through one gate (releases.mb_fetch): one a second
between them all, and a busy answer (503/429) waited out and tried again, instead of the cover
dialog, Find covers, the new-release checks and the ripper tripping over each other."""

import io
import json
import urllib.error

import pytest

from shelf import coverfix, releases, ripper


def busy(url):
    return urllib.error.HTTPError(url, 503, "Service Temporarily Unavailable", {}, io.BytesIO(b""))


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(releases, "BUSY_WAIT", 0)
    monkeypatch.setattr(releases, "SPACING", 0)


def test_cover_candidates_wait_out_a_busy_musicbrainz():
    calls = []

    def get(url, timeout=20):
        calls.append(url)
        if len(calls) == 1:
            raise busy(url)
        return json.dumps({"release-groups": [{"id": "1" * 36, "title": "The Stage", "score": 100,
                                               "artist-credit": [{"name": "Avenged Sevenfold"}]}]}).encode()

    found = coverfix.candidates("Avenged Sevenfold", "The Stage", get=get)
    assert [c["title"] for c in found] == ["The Stage"] and len(calls) == 2


def test_the_ripper_waits_out_a_busy_musicbrainz(monkeypatch):
    calls = []

    def get(url, timeout=20):
        calls.append(url)
        if len(calls) == 1:
            raise busy(url)
        return json.dumps({"releases": []}).encode()

    monkeypatch.setattr(ripper, "_get", get)
    ripper.lookup("abc", 1, 2, 1000, [150, 500])
    assert len(calls) == 3  # the disc id (busy, then again), then by its table of contents


def test_a_musicbrainz_that_stays_busy_is_called_busy(client, monkeypatch):
    def get(url, timeout=20):
        raise busy(url)

    monkeypatch.setattr(coverfix, "_get", get)
    assert client.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200
    album = client.get("/api/admin/health").json()["noCover"][0]
    r = client.get(f"/api/admin/covers/{album['id']}/candidates")
    assert r.status_code == 503 and "busy" in r.json()["detail"]
