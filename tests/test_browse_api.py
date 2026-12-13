import base64
import shutil

import pytest
from fastapi.testclient import TestClient
from mutagen.easyid3 import EasyID3

from shelf import browse
from shelf.app import create_app
from shelf.config import Config

from conftest import make_track
from test_users import login

# Genre -> (year, artists); each artist one album of seven songs (21 songs a genre).
GENRES = {"Rock": (1985, ["Iron", "Steel", "Lead"]), "Heavy Metal": (1995, ["Anvil", "Forge", "Rivet"]),
          "R&B": (2005, ["Silk", "Satin", "Velour"])}


@pytest.fixture(scope="module")
def browse_library(tmp_path_factory, cover_jpg):
    root = tmp_path_factory.mktemp("browse") / "music"
    base = root.parent / "base.mp3"
    make_track(base, title="x", artist="x", album="x", track=1, cover=cover_jpg)
    for genre, (year, artists) in GENRES.items():
        for artist in artists:
            for n in range(1, 8):
                p = root / artist / f"{artist} Album" / f"{n:02d} {artist} {n}.mp3"
                p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(base, p)
                tags = EasyID3(p)
                tags.update({"title": f"{artist} {n}", "artist": artist, "album": f"{artist} Album",
                             "tracknumber": str(n), "genre": genre, "date": str(year)})
                tags.save()
    return root


@pytest.fixture()
def bc(tmp_path, browse_library):
    cfg = Config(music_dirs=[browse_library], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    with TestClient(app) as c:
        login(c)
        yield c


def artists_of(tracks):
    return {t["artist"] for t in tracks}


def test_browse_tiles(bc):
    data = bc.get("/api/browse").json()
    assert [(g["genre"], g["name"], g["songs"]) for g in data["genres"]] == [("rock", "Rock", 21), ("metal", "Metal", 21), ("r&b", "R&B", 21)]
    assert all(g["cover"] and g["cover"]["albumId"] for g in data["genres"])
    assert len({g["cover"]["albumId"] for g in data["genres"]}) == 3  # each its own album
    assert [(d["decade"], d["name"], d["songs"]) for d in data["decades"]] == [(1980, "1980s", 21), (1990, "1990s", 21), (2000, "2000s", 21)]
    assert set(data["library"]) == {"albums", "artists", "recent"} and data["library"]["recent"]["cover"]


def test_genre_page(bc):
    p = bc.get("/api/browse/page", params={"genre": "Rock"}).json()
    assert (p["kind"], p["title"], p["genre"], p["decade"], p["songs"]) == ("Genre", "Rock", "rock", None, 21)
    assert p["cover"]["albumId"] and {a["name"] for a in p["artists"]} == {"Iron", "Steel", "Lead"}
    assert all(a["coverAlbumId"] for a in p["artists"]) and len(p["albums"]) == 3
    assert len(p["tracks"]) == 10 and artists_of(p["tracks"]) <= {"Iron", "Steel", "Lead"}
    assert [(s["decade"], s["name"]) for s in p["slices"]] == [(1980, "80s Rock")]
    assert p["near"] == []
    assert [m["name"] for m in p["mixes"]] == ["Rock Mix", "Rock Deep Cuts", "New in Rock"]  # no hearts: no Favourites
    assert len(p["shuffle"]) == 21 and artists_of(p["shuffle"]) == {"Iron", "Steel", "Lead"}


def test_a_genres_mix_opens_by_its_key_and_hearts_make_favourites(bc):
    p = bc.get("/api/browse/page", params={"genre": "rock"}).json()
    mix = bc.get(f"/api/mixes/{p['mixes'][0]['key']}").json()
    assert mix["name"] == "Rock Mix" and artists_of(mix["tracks"]) <= {"Iron", "Steel", "Lead"} and len(mix["tracks"]) == 21
    assert bc.put(f"/api/likes/{p['tracks'][0]['id']}").status_code == 200
    p = bc.get("/api/browse/page", params={"genre": "rock"}).json()
    assert "Rock Favourites" not in [m["name"] for m in p["mixes"]]  # under five songs
    for t in p["tracks"][1:5]:
        bc.put(f"/api/likes/{t['id']}")
    p = bc.get("/api/browse/page", params={"genre": "rock"}).json()
    faves = next(m for m in p["mixes"] if m["name"] == "Rock Favourites")
    assert faves["trackCount"] == 5
    hearted = {t["id"] for t in bc.get(f"/api/mixes/{faves['key']}").json()["tracks"]}
    assert hearted == {t["id"] for t in p["tracks"][:5]}


def test_awkward_genre_names_round_trip(bc):
    p = bc.get("/api/browse/page", params={"genre": "R&B"}).json()
    assert p["title"] == "R&B" and p["genre"] == "r&b"
    for m in p["mixes"]:
        assert bc.get(f"/api/mixes/{m['key']}").status_code == 200
    assert p["mixes"][0]["description"].startswith("The r&b you play most")


def test_decade_and_combined_pages(bc):
    d = bc.get("/api/browse/page", params={"decade": 1990}).json()
    assert (d["kind"], d["title"], d["songs"]) == ("Decade", "1990s", 21)
    assert [(s["genre"], s["name"]) for s in d["slices"]] == [("metal", "90s Metal")] and d["near"] == []
    assert [m["name"] for m in d["mixes"]][:3] == ["1990s Mix", "1990s Deep Cuts", "Newly added 1990s"]
    both = bc.get("/api/browse/page", params={"genre": "metal", "decade": 1990}).json()
    assert (both["title"], both["songs"], both["slices"], both["near"]) == ("90s Metal", 21, [], [])
    assert bc.get("/api/browse/page", params={"genre": "metal", "decade": 1980}).status_code == 404


def test_bad_asks(bc):
    assert bc.get("/api/browse/page", params={"genre": "polka"}).status_code == 404
    assert bc.get("/api/browse/page", params={"decade": 1991}).status_code == 400
    assert bc.get("/api/browse/page").status_code == 400
    polka = browse.mix_key("mix", "polka", None)
    assert bc.get(f"/api/mixes/{polka}").status_code == 404
    assert bc.get("/api/mixes/g.mix.0.%21%21").status_code == 404
    assert bc.get("/api/mixes/g.faves.0." + base64.urlsafe_b64encode(b"rock").decode().rstrip("=")).status_code == 404
