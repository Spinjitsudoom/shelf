"""Shelf Radio's dial (docs/superpowers/specs/2026-12-21-radio-dial-design.md): Genres and Decades
stations in Home, Your station first, and radio from a genre or a decade."""

import time

import pytest
from fastapi.testclient import TestClient

from shelf import browse
from shelf.app import create_app
from shelf.config import Config

from conftest import make_track

SONGS = [("Iron", "Metal", 1985), ("Stone", "Rock", 1975), ("Bubble", "Pop", 1995)]


def _dial(tmp_path, monkeypatch, played: bool):
    monkeypatch.setattr(browse, "TILE_MIN", 3)  # three songs make a station here (20 on a real shelf)
    root = tmp_path / "music"
    for artist, genre, year in SONGS:
        for n in range(1, 4):
            make_track(root / artist / f"{artist} Album" / f"0{n} {artist} {n}.mp3", title=f"{artist} {n}", artist=artist,
                       album=f"{artist} Album", track=n, genre=genre, year=year)
    make_track(root / "Blue" / "Blue Album" / "01 Blue 1.mp3", title="Blue 1", artist="Blue", album="Blue Album",
               track=1, genre="Jazz", year=2001)  # one Jazz song: no station
    cfg = Config(music_dirs=[root], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    c = TestClient(app)
    assert c.post("/api/login", json={"password": "hunter2"}).status_code == 200
    ids = {t["title"]: t["id"] for t in c.get("/api/tracks/random?limit=50").json()}
    if played:
        assert c.post(f"/api/tracks/{ids['Iron 2']}/played", params={"at": time.time() - 60}).status_code == 200
    return c, ids


@pytest.fixture()
def dial(tmp_path, monkeypatch):
    with _dial(tmp_path, monkeypatch, played=True)[0] as c:
        yield c


def test_dial_lists_genres_in_dial_order_and_decades_oldest_first(tmp_path, monkeypatch):
    c, ids = _dial(tmp_path, monkeypatch, played=True)
    st = c.get("/api/home").json()["stations"]
    you = st["genres"][0]
    assert you["key"] == "you" and you["name"] == "Your station" and you["track"] == ids["Iron 2"]
    assert st["decades"][0]["key"] == "you"
    assert [s["name"] for s in st["genres"][1:]] == ["Pop", "Rock", "Metal"]  # no Jazz: one song
    metal = st["genres"][-1]
    assert metal["key"] == "genre:metal" and metal["genre"] == "metal" and metal["artists"] == ["Iron"]
    assert [s["decade"] for s in st["decades"][1:]] == [1970, 1980, 1990]
    assert [s["name"] for s in st["decades"][1:]] == ["70s", "80s", "90s"]
    assert st["decades"][2]["key"] == "decade:1980"


def test_new_listener_has_no_your_station(tmp_path, monkeypatch):
    c, _ = _dial(tmp_path, monkeypatch, played=False)
    st = c.get("/api/home").json()["stations"]
    assert all(s["key"] != "you" for s in st["genres"] + st["decades"])
    assert [s["name"] for s in st["genres"]] == ["Pop", "Rock", "Metal"]


def test_genre_radio_stays_in_the_genre(dial):
    r = dial.get("/api/radio", params={"genre": "Metal"})
    assert r.status_code == 200
    m = r.json()
    assert m["name"] == "Metal Radio" and m["tracks"]
    assert {t["artist"] for t in m["tracks"]} == {"Iron"}


def test_decade_radio(dial):
    m = dial.get("/api/radio", params={"decade": 1980}).json()
    assert m["name"] == "80s Radio" and {t["artist"] for t in m["tracks"]} == {"Iron"}


def test_radio_for_a_genre_with_no_songs_is_404(dial):
    assert dial.get("/api/radio", params={"genre": "Polka"}).status_code == 404
    assert dial.get("/api/radio", params={"decade": 1985}).status_code == 400


def test_a_station_plays_your_favourites_too(tmp_path, monkeypatch):
    # The recommender never suggests the songs it starts from: played everything in a genre,
    # its station came back empty, and your favourites never played on their own station.
    c, ids = _dial(tmp_path, monkeypatch, played=True)
    for title in ("Iron 1", "Iron 3"):
        assert c.post(f"/api/tracks/{ids[title]}/played", params={"at": time.time() - 30}).status_code == 200
    m = c.get("/api/radio", params={"genre": "Metal"}).json()
    assert {t["title"] for t in m["tracks"]} == {"Iron 1", "Iron 2", "Iron 3"}
