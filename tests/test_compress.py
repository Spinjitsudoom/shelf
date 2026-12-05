"""Answers travel compressed (gzip) when they're text: the app's code and styles, and the library's
lists. Music, video, pictures and anything asked for in part (seeking in a song) go as they are."""

import gzip

from test_api import login


def raw_get(client, url, **headers):
    """The answer as it travels, not unpacked (httpx unpacks gzip, as a browser does)."""
    with client.stream("GET", url, headers=headers) as r:
        return r, b"".join(r.iter_raw())


def test_the_app_comes_compressed(client):
    r, body = raw_get(client, "/js/main.js", **{"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in r.headers["vary"].lower()
    whole = gzip.decompress(body)
    assert b"import" in whole
    assert len(body) < len(whole) / 2
    assert client.get("/js/main.js").text == whole.decode()


def test_lists_come_compressed(client):
    login(client)
    r = client.get("/api/tracks?limit=500", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200, r.text
    plain = client.get("/api/tracks?limit=500", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    assert plain.json() == r.json()
    big = client.get("/whatsnew.json", headers={"Accept-Encoding": "gzip"})
    assert big.headers["content-encoding"] == "gzip"


def test_without_gzip_nothing_changes(client):
    r = client.get("/style.css", headers={"Accept-Encoding": "identity"})
    assert r.status_code == 200
    assert "content-encoding" not in r.headers


def test_songs_go_as_they_are(client):
    login(client)
    first = next(a for a in client.get("/api/albums").json() if a["title"] == "First")
    tid = client.get(f"/api/albums/{first['id']}").json()["tracks"][0]["id"]
    r, whole = raw_get(client, f"/api/tracks/{tid}/stream", **{"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert "content-encoding" not in r.headers
    r, part = raw_get(client, f"/api/tracks/{tid}/stream", **{"Accept-Encoding": "gzip", "Range": "bytes=100-199"})
    assert r.status_code == 206
    assert "content-encoding" not in r.headers
    assert part == whole[100:200]


def test_a_part_of_a_text_file_goes_as_it_is(client):
    r, body = raw_get(client, "/js/main.js", **{"Accept-Encoding": "gzip", "Range": "bytes=0-9"})
    assert r.status_code == 206
    assert "content-encoding" not in r.headers
    assert len(body) == 10


def test_unknown_binary_files_go_as_they_are(client):
    # Something served as application/octet-stream (a song of a kind Shelf doesn't name) is never packed.
    from shelf.compress import compressible

    assert not compressible("application/octet-stream")
    assert not compressible("audio/flac")
    assert not compressible("image/webp")
    assert compressible("text/javascript; charset=utf-8")
    assert compressible("application/json")
    assert compressible("image/svg+xml")
    assert compressible("application/manifest+json")


def test_a_kept_copy_is_still_checked_cheaply(client):
    r = client.get("/style.css", headers={"Accept-Encoding": "gzip"})
    tag = r.headers["etag"]
    assert tag.startswith("W/")  # the packed file is the same file, in another form
    again = client.get("/style.css", headers={"Accept-Encoding": "gzip", "If-None-Match": tag})
    assert again.status_code == 304
