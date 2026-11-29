from shelf import autoplay, genres


def t(i, artist):
    return {"id": i, "artist": artist, "albumArtist": artist}


def ids(tracks):
    return [x["id"] for x in tracks]


def test_space_out_keeps_artists_apart():
    out = ids(autoplay.space_out([t(1, "A"), t(2, "A"), t(3, "B"), t(4, "C"), t(5, "D"), t(6, "E")], []))
    assert out.index(2) - out.index(1) >= 4


def test_space_out_counts_the_trail():
    out = autoplay.space_out([t(1, "A"), t(2, "B"), t(3, "C"), t(4, "D")], ["A"])
    assert out[0]["id"] != 1


def test_space_out_caps_an_artist_but_keeps_songs():
    out = ids(autoplay.space_out([t(1, "A"), t(2, "A"), t(3, "A")], []))
    assert sorted(out) == [1, 2, 3] and out[-1] == 3


def test_space_out_keeps_best_first_when_it_can():
    out = ids(autoplay.space_out([t(1, "A"), t(2, "B"), t(3, "C")], []))
    assert out == [1, 2, 3]


def test_space_out_doesnt_corner_itself():
    # best-first greedy would play A B C D then be left with E E: it must save room for them
    order = [t(1, "A"), t(2, "B"), t(3, "C"), t(4, "D"), t(5, "E"), t(6, "E")]
    out = [x["artist"] for x in autoplay.space_out(order, [])]
    assert all(n not in out[i + 1:i + 4] for i, n in enumerate(out)), out


def test_fence():
    w = genres.words
    rnr = frozenset({"rock and roll"})
    assert autoplay.in_fence(frozenset({"heavy metal"}), frozenset({"power metal"}), w(frozenset({"power metal"})), 0.0, w)
    assert not autoplay.in_fence(frozenset({"thrash metal"}), rnr, w(rnr), 0.1, w)
    assert autoplay.in_fence(frozenset({"thrash metal"}), rnr, w(rnr), 0.9, w)
    assert autoplay.in_fence(frozenset({"anything"}), frozenset(), frozenset(), 0.0, w)


# ---------- the endpoint ----------

import pytest
from fastapi.testclient import TestClient

from conftest import make_track
from shelf.app import create_app
from shelf.config import Config

GENRES = {
    "rock and roll": ["Elvis", "Chuck", "Buddy"],
    "soft rock": ["Fleetwood", "Eagles", "Doobie", "Steely"],
    "thrash metal": ["Metallica", "Slayer"],
}


@pytest.fixture()
def radio(tmp_path):
    root = tmp_path / "music"
    for genre, artists in GENRES.items():
        for artist in artists:
            for n in range(1, 4):
                make_track(root / artist / "Album" / f"0{n} Song {n}.mp3", title=f"{artist} {n}", artist=artist,
                           album=f"{artist} album", track=n, genre=genre)
    cfg = Config(music_dirs=[root], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    with TestClient(app) as c:
        r = c.post("/api/login", json={"username": "admin", "password": "hunter2"})
        assert r.status_code == 200, r.text
        songs = {x["title"]: x for x in c.get("/api/tracks/random?limit=200").json()}
        yield c, songs


def genre_of(title):
    return next(g for g, artists in GENRES.items() if title.split()[0] in artists)


def similar(c, seed, limit=10, **ctx):
    q = "&".join(f"{k}={','.join(str(i) for i in v)}" for k, v in ctx.items())
    r = c.get(f"/api/tracks/{seed}/similar?limit={limit}{'&' + q if q else ''}")
    assert r.status_code == 200, r.text
    return r.json()


def test_autoplay_skips_recent_plays_and_queued(radio):
    c, songs = radio
    seed, played, queued = songs["Elvis 1"]["id"], songs["Chuck 1"]["id"], songs["Buddy 1"]["id"]
    c.post(f"/api/tracks/{played}/played")
    got = ids(similar(c, seed, queued=[queued]))
    assert got and played not in got and queued not in got and seed not in got


def test_autoplay_spaces_artists(radio):
    c, songs = radio
    got = similar(c, songs["Elvis 1"]["id"])
    names = [x["artist"] for x in got]
    for i, n in enumerate(names):
        assert n not in names[i + 1:i + 4], names
    assert all(names.count(n) <= 2 for n in names)


def test_autoplay_stays_inside_the_genres(radio):
    c, songs = radio
    rnr = [songs[f"{a} {n}"]["id"] for a in ("Elvis", "Chuck") for n in (1, 2)]
    # (the playing album, Chuck's, is left out on purpose and only fills in at the very end)
    got = [genre_of(x["title"]) for x in similar(c, rnr[-1], limit=40, anchor=rnr[:3], trail=rnr) if not x["title"].startswith("Chuck")]
    # metal only once every song that fits has had its place
    assert "thrash metal" not in got[:got.count("rock and roll") + got.count("soft rock")], got


def test_autoplay_drifts_toward_what_just_played(radio):
    c, songs = radio
    elvis = songs["Elvis 1"]["id"]
    trail = [songs[t]["id"] for t in ("Fleetwood 1", "Eagles 1", "Fleetwood 2", "Eagles 2")]
    got = similar(c, elvis, anchor=[elvis], trail=trail)
    first = [genre_of(x["title"]) for x in got[:5]]
    assert first.count("soft rock") >= 3, first


def test_autoplay_ignores_unknown_context(radio):
    c, songs = radio
    seed = songs["Elvis 1"]["id"]
    got = similar(c, seed, anchor=[999999], trail=[999998, seed], queued=list(range(100000, 100200)))
    assert got
