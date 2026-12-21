"""Home's B2 layout (docs/superpowers/specs/2026-12-21-home-b2-design.md): Shelf Radio's dial
songs, On your shelf, and "Because you played" with a reason on every pick."""

import time

import pytest
from fastapi.testclient import TestClient

from shelf.app import create_app
from shelf.config import Config

from conftest import make_track
from test_crowd import _ids, _library_file


@pytest.fixture()
def b2(tmp_path):
    root = tmp_path / "music"
    songs = (("Seed", "Alpha", "Seed Album"), ("Seed Two", "Alpha", "Seed Album"), ("Close", "Beta", "Close Album"),
             ("Far", "Gamma", "Far Album"), ("Heard", "Delta", "Heard Album"))
    for i, (title, artist, album) in enumerate(songs):
        make_track(root / artist / album / f"0{i} {title}.mp3", title=title, artist=artist, album=album, track=i + 1)
    data = tmp_path / "data"
    _library_file(data, {("Alpha", "Seed"): [100, 0, 0, 0], ("Alpha", "Seed Two"): [100, 0, 0, 0],
                         ("Beta", "Close"): [100, 5, 0, 0], ("Gamma", "Far"): [0, 0, 100, 0],
                         ("Delta", "Heard"): [90, 10, 0, 0]})
    cfg = Config(music_dirs=[root], data_dir=data, password="hunter2", online_lyrics=False, music_videos=False,
                 artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    with TestClient(app) as c:
        assert c.post("/api/login", json={"password": "hunter2"}).status_code == 200
        ids = _ids(data)
        now = time.time()
        for title, ago in (("Heard", 300), ("Seed", 260), ("Seed", 240), ("Seed", 220), ("Seed Two", 100)):
            assert c.post(f"/api/tracks/{ids[title]}/played", params={"at": now - ago}).status_code == 200
        yield c


def test_radio_dial_is_recent_songs_one_per_artist(b2):
    radio = b2.get("/api/home").json()["radio"]
    assert [t["title"] for t in radio] == ["Seed Two", "Heard"]


def test_shelf_is_most_played_then_recent_two_face_out(b2):
    shelf = b2.get("/api/home").json()["shelf"]
    assert [a["title"] for a in shelf] == ["Seed Album", "Heard Album"]
    assert [a["face"] for a in shelf] == [True, True]


def test_because_you_played_has_a_feature_and_reasons(b2):
    rows = b2.get("/api/home").json()["rows"]
    row = next(r for r in rows if r["kind"] == "played")
    assert row["title"] == "Because you played “Seed Album”" and row["seed"]["title"] == "Seed Album"
    titles = [a["title"] for a in row["albums"]]
    assert "Seed Album" not in titles
    # The feature is the best pick never played: Close (listeners pair it with Seed), not Heard.
    assert titles[0] == "Close Album" and row["albums"][0]["played"] is False
    assert row["albums"][0]["why"] == "crowd"
    heard = next(a for a in row["albums"] if a["title"] == "Heard Album")
    assert heard["played"] is True
    assert all(a["why"] in (None, "crowd", "sound", "era", "genre", "together") for a in row["albums"])


def test_recently_added_is_new_on_the_shelf(b2):
    rows = b2.get("/api/home").json()["rows"]
    assert next(r for r in rows if r["key"] == "added")["title"] == "New on the shelf"


def test_no_plays_no_dial_no_shelf_no_played_row(client):
    assert client.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200
    home = client.get("/api/home").json()
    assert home["radio"] == [] and home["shelf"] == []
    assert not [r for r in home["rows"] if r["kind"] == "played"]
