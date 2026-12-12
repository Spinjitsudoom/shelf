import shutil

import pytest
from fastapi.testclient import TestClient
from mutagen.easyid3 import EasyID3

from shelf.app import create_app
from shelf.config import Config

from conftest import make_track
from test_users import login

GENRES = {"Heavy Metal": ["Iron", "Steel", "Lead"], "Country": ["Dusty", "Prairie", "Creek"], "Jazz": ["Blue", "Smoke", "Velvet"]}


@pytest.fixture(scope="module")
def genre_library(tmp_path_factory):
    """Three genres, each three artists with one album of seven songs (21 songs a genre)."""
    root = tmp_path_factory.mktemp("genres") / "music"
    base = root.parent / "base.mp3"
    make_track(base, title="x", artist="x", album="x", track=1)
    for genre, artists in GENRES.items():
        for artist in artists:
            for n in range(1, 8):
                p = root / artist / f"{artist} Album" / f"{n:02d} {artist} {n}.mp3"
                p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(base, p)
                tags = EasyID3(p)
                tags.update({"title": f"{artist} {n}", "artist": artist, "album": f"{artist} Album",
                             "tracknumber": str(n), "genre": genre, "date": "2001"})
                tags.save()
    return root


@pytest.fixture()
def genre_client(tmp_path, genre_library):
    cfg = Config(music_dirs=[genre_library], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    with TestClient(app) as c:
        login(c)
        yield c


def songs_of(client, genre):
    """Song ids of a genre's artists."""
    out = []
    for artist in GENRES[genre]:
        album = next(a for a in client.get("/api/albums").json() if a["artist"] == artist)
        out += [t["id"] for t in client.get(f"/api/albums/{album['id']}").json()["tracks"]]
    return out


def picks_of(data):
    got = {u["genre"]: u["pick"] for u in data["umbrellas"] if u["pick"]}
    got |= {n["genre"]: n["pick"] for u in data["umbrellas"] for n in u["narrower"] if n["pick"]}
    return got | {o["genre"]: o["pick"] for o in data["other"]}


def test_genres_lists_umbrellas_and_saves_picks(genre_client):
    c = genre_client
    data = c.get("/api/me/genres").json()
    assert {u["name"] for u in data["umbrellas"]} == {"Metal", "Country", "Jazz"}
    assert data["asked"] is False and picks_of(data) == {}
    metal = next(u for u in data["umbrellas"] if u["genre"] == "metal")
    assert metal["songs"] == 21 and [n["name"] for n in metal["narrower"]] == ["Heavy Metal"]
    assert c.get("/api/session").json()["user"]["genresAsked"] is False
    saved = c.put("/api/me/genres", json={"picks": {"Metal": 1, "country": -1}}).json()
    assert picks_of(saved) == {"metal": 1, "country": -1} and saved["asked"] is True
    assert picks_of(c.get("/api/me/genres").json()) == {"metal": 1, "country": -1}
    assert c.get("/api/session").json()["user"]["genresAsked"] is True


def test_put_replaces_and_zero_clears(genre_client):
    c = genre_client
    c.put("/api/me/genres", json={"picks": {"metal": 1, "country": -1}})
    assert picks_of(c.put("/api/me/genres", json={"picks": {"metal": 0}}).json()) == {}
    assert c.put("/api/me/genres", json={"picks": {f"g{i}": 1 for i in range(301)}}).status_code == 400


def test_asked_without_picks(genre_client):
    c = genre_client
    assert c.post("/api/me/genres/asked").json() == {"ok": True}
    data = c.get("/api/me/genres").json()
    assert data["asked"] is True and picks_of(data) == {}


def test_picks_are_per_person(genre_client):
    c = genre_client
    c.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    c.put("/api/me/genres", json={"picks": {"metal": 1}})
    with TestClient(c.app) as other:
        login(other, "sam", "sam-pass")
        assert picks_of(other.get("/api/me/genres").json()) == {}


def test_removed_genre_pick_lands_in_other(genre_client):
    data = genre_client.put("/api/me/genres", json={"picks": {"polka": -1}}).json()
    assert data["other"] == [{"genre": "polka", "name": "Polka", "pick": -1}]


def suggest(client, ids, n=30):
    return [t["id"] for t in client.post("/api/suggest", json={"trackIds": ids, "seed": 0, "limit": n}).json()]


def first_non(client, got, genre_ids, k):
    """The first `k` suggestions outside `genre_ids`."""
    return [i for i in got if i not in genre_ids][:k]


def test_less_genre_sinks_in_suggestions(genre_client):
    c = genre_client
    jazz, metal = set(songs_of(c, "Jazz")), set(songs_of(c, "Heavy Metal"))
    c.put("/api/me/genres", json={"picks": {"country": -1}})
    assert set(first_non(c, suggest(c, [min(jazz)]), jazz, 6)) <= metal


def test_more_genre_rises_in_suggestions(genre_client):
    c = genre_client
    jazz, country = set(songs_of(c, "Jazz")), set(songs_of(c, "Country"))
    c.put("/api/me/genres", json={"picks": {"country": 1}})
    assert set(first_non(c, suggest(c, [min(jazz)]), jazz, 6)) <= country


def test_autoplay_keeps_a_chosen_less_genre(genre_client):
    c = genre_client
    country = songs_of(c, "Country")
    c.put("/api/me/genres", json={"picks": {"country": -1}})
    got = [t["id"] for t in c.get(f"/api/tracks/{country[0]}/similar", params={"anchor": str(country[0]), "limit": 5}).json()]
    assert sum(1 for i in got if i in set(country)) >= 3


def play(client, ids, times):
    for i in ids:
        for _ in range(times):
            assert client.post(f"/api/tracks/{i}/played").status_code < 300


def test_saving_picks_remakes_todays_mixes(genre_client):
    c = genre_client
    metal, country = songs_of(c, "Heavy Metal"), songs_of(c, "Country")
    play(c, [metal[0], metal[7]], 5)  # Iron and Steel, 10 plays between them
    play(c, [country[0], country[7]], 3)  # Dusty and Prairie, 6
    first = c.get("/api/mixes").json()[0]
    assert "Iron" in first["description"]
    c.put("/api/me/genres", json={"picks": {"metal": -1, "country": 1}})
    assert "Dusty" in c.get("/api/mixes").json()[0]["description"]


def test_blend_ignores_picks(genre_client):
    c = genre_client
    sam = c.post("/api/users", json={"username": "sam", "password": "sam-pass"}).json()
    play(c, songs_of(c, "Jazz")[:6], 2)
    with TestClient(c.app) as other:
        login(other, "sam", "sam-pass")
        play(other, songs_of(other, "Heavy Metal")[:6], 2)
    before = [t["id"] for t in c.get(f"/api/blend/{sam['id']}").json()["tracks"]]
    c.put("/api/me/genres", json={"picks": {"country": -1, "metal": 1}})
    assert [t["id"] for t in c.get(f"/api/blend/{sam['id']}").json()["tracks"]] == before


def test_home_has_because_you_like_rows(genre_client, monkeypatch):
    from shelf import home
    c = genre_client
    monkeypatch.setattr(home, "GENRE_ROW_MIN", 3)  # the test library has three albums a genre
    c.put("/api/me/genres", json={"picks": {"metal": 1, "country": -1}})
    rows = {r["key"]: r for r in c.get("/api/home").json()["rows"]}
    assert rows["genre:metal"]["title"] == "Because you like Metal"
    assert len(rows["genre:metal"]["albums"]) >= 3
    assert "genre:country" not in rows
    country_albums = {f"{a} Album" for a in GENRES["Country"]}
    for _ in range(5):  # Rediscover is random: never a Country album
        assert not country_albums & {a["title"] for a in c.get("/api/home").json()["rediscover"]}


def test_genre_names_have_a_length_limit(genre_client):
    assert genre_client.put("/api/me/genres", json={"picks": {"x" * 101: 1}}).status_code == 422


def test_nothing_to_pick_counts_as_asked(client):
    """A library without genres: the apps have nothing to offer, so they're told not to ask."""
    login(client)
    assert client.get("/api/session").json()["user"]["genresAsked"] is True
    assert client.get("/api/me/genres").json()["asked"] is False  # still offered once genres come
