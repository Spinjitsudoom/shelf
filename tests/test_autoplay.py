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
    assert autoplay.in_fence(frozenset({"heavy metal"}), frozenset({"power metal"}), w(frozenset({"power metal"})), w)
    assert not autoplay.in_fence(frozenset({"thrash metal"}), rnr, w(rnr), w)
    assert autoplay.in_fence(frozenset({"anything"}), frozenset(), frozenset(), w)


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


def build(tmp_path, albums):
    """A signed-in client over a library of (artist, album, genre or None, songs) albums."""
    root = tmp_path / "music"
    for artist, album, genre, n_songs in albums:
        for n in range(1, n_songs + 1):
            make_track(root / artist / album / f"0{n} Song {n}.mp3", title=f"{artist} {album} {n}" if album != "Album" else f"{artist} {n}",
                       artist=artist, album=f"{artist} {album}" if album != "Album" else f"{artist} album", track=n, genre=genre)
    cfg = Config(music_dirs=[root], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    with TestClient(app) as c:
        r = c.post("/api/login", json={"username": "admin", "password": "hunter2"})
        assert r.status_code == 200, r.text
        songs = {x["title"]: x for x in c.get("/api/tracks/random?limit=200").json()}
        yield c, songs


@pytest.fixture()
def radio(tmp_path):
    yield from build(tmp_path, [(a, "Album", g, 3) for g, artists in GENRES.items() for a in artists])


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
    # metal only once every artist that fits has had their two songs: Elvis's last one,
    # Buddy's two and two each from the four soft rock bands (the cap comes before the fence)
    assert "thrash metal" not in got[:11] and "thrash metal" in got, got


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


def test_autoplay_one_artist_genre_still_varies(tmp_path):
    # "Indie" is held by one band with three albums; the rest of the library is other genres
    albums = [("Monkeys", f"LP{i}", "Indie", 3) for i in range(1, 4)]
    albums += [(a, "Album", "soft rock", 3) for a in ("Fleetwood", "Eagles", "Doobie", "Steely")]
    for c, songs in build(tmp_path, albums):
        got = [x["artist"] for x in similar(c, songs["Monkeys LP1 1"]["id"])]
        assert len(got) == 10 and got.count("Monkeys") <= 2, got


def test_autoplay_lets_untagged_songs_in(tmp_path):
    # most of a real library has no genre tag: that isn't a reason to leave a song out
    albums = [("Elvis", "Album", "rock and roll", 3), ("Chuck", "Album", "rock and roll", 3)]
    albums += [(f"Untagged{i}", "Album", None, 2) for i in range(1, 5)]
    albums += [(a, "Album", "thrash metal", 3) for a in ("Metallica", "Slayer")]
    for c, songs in build(tmp_path, albums):
        got = similar(c, songs["Elvis 1"]["id"])
        assert not [x["title"] for x in got if x["artist"] in ("Metallica", "Slayer")], [x["title"] for x in got]


def test_space_out_falls_back_to_the_artist_heard_longest_ago():
    out = [x["artist"] for x in autoplay.space_out([t(1, "A"), t(2, "A"), t(3, "B"), t(4, "B")], ["A"])]
    assert all(out[i] != out[i + 1] for i in range(len(out) - 1)), out


def test_autoplay_remembers_artists_from_earlier_in_the_session(tmp_path):
    # Doobie played twice a dozen songs ago: soft rock still fits, but other bands come first
    bands = ["Fleetwood", "Eagles", "Steely", "Toto", "Boston", "Kansas", "Chicago", "Journey"]
    albums = [(b, "Album", "soft rock", 2) for b in bands] + [("Doobie", "Album", "soft rock", 3)]
    albums += [(a, "Album", "rock and roll", 4) for a in ("Elvis", "Chuck", "Buddy")]
    for c, songs in build(tmp_path, albums):
        eagles = songs["Eagles 1"]["id"]
        earlier = [songs[t]["id"] for t in ("Doobie 1", "Doobie 2")]
        between = [songs[f"{a} {n}"]["id"] for a in ("Elvis", "Chuck", "Buddy") for n in (1, 2, 3, 4)][:10]
        trail = [songs["Fleetwood 1"]["id"], eagles]
        for _ in range(3):  # the scoring shuffles near-ties: it must hold every time
            got = [x["title"] for x in similar(c, eagles, anchor=[eagles], trail=trail, queued=earlier + between + trail)]
            assert "Doobie 3" not in got[:5], got



# ---------- following the feel: energy ----------

def test_fits_follows_energy_and_genre():
    w = genres.words
    rnr = frozenset({"rock and roll"})
    # a quiet metal ballad doesn't fit quiet rock and roll, however alike it sounds (owner,
    # 2026-12-06: energy alone let quiet songs of any genre in, and the music drifted)
    assert not autoplay.fits(frozenset({"nu metal"}), rnr, w(rnr), w, energy=0.25, target=0.2)
    # a loud song in the very same genre doesn't
    assert not autoplay.fits(rnr, rnr, w(rnr), w, energy=0.45, target=0.2)
    assert autoplay.fits(rnr, rnr, w(rnr), w, energy=0.4, target=0.2)  # 0.20 away: still fits
    # not measured: the genre fence, as before
    assert not autoplay.fits(frozenset({"thrash metal"}), rnr, w(rnr), w, energy=None, target=0.2)
    assert autoplay.fits(frozenset({"thrash metal"}), frozenset({"heavy metal"}), w(frozenset({"heavy metal"})), w, energy=0.3, target=None)


def test_autoplay_follows_the_feel(radio, monkeypatch):
    # Metallica 1 is a ballad that sounds like the rock and roll, but it's metal: it waits (until
    # 2026-12-06 it got in); Steely plays loud soft rock; everything else in rock is calm
    c, songs = radio
    calm = {"rock and roll": 0.2, "soft rock": 0.25, "thrash metal": 0.9}
    feel = {x["id"]: (0.22 if t == "Metallica 1" else 0.95 if t.startswith("Steely") else calm[genre_of(t)]) for t, x in songs.items()}
    from shelf import sound
    monkeypatch.setattr(sound, "energy", lambda rows: feel)
    ballad = songs["Metallica 1"]["id"]
    monkeypatch.setattr(sound, "nearest", lambda vecs, mine, cands: {i: 0.85 for i in cands if i == ballad})
    trail = [songs["Elvis 1"]["id"], songs["Chuck 1"]["id"]]
    for _ in range(3):
        got = [x["title"] for x in similar(c, trail[-1], limit=40, anchor=trail, trail=trail) if not x["title"].startswith("Chuck")]
        # two each from Elvis, Buddy, Fleetwood, Eagles and Doobie: 10 that fit before anything loud or metal
        first = got[:10]
        assert not [t for t in first if t.startswith(("Steely", "Slayer", "Metallica"))], got


def test_autoplay_quiet_but_unlike_the_start_waits(radio, monkeypatch):
    # the same quiet metal song, but it doesn't sound like the rock and roll the person chose:
    # energy alone no longer lets it in
    c, songs = radio
    calm = {"rock and roll": 0.2, "soft rock": 0.25, "thrash metal": 0.9}
    feel = {x["id"]: (0.22 if t == "Metallica 1" else 0.95 if t.startswith("Steely") else calm[genre_of(t)]) for t, x in songs.items()}
    from shelf import sound
    monkeypatch.setattr(sound, "energy", lambda rows: feel)
    trail = [songs["Elvis 1"]["id"], songs["Chuck 1"]["id"]]
    for _ in range(3):
        got = [x["title"] for x in similar(c, trail[-1], limit=40, anchor=trail, trail=trail) if not x["title"].startswith("Chuck")]
        # the ten from Elvis, Buddy, Fleetwood, Eagles and Doobie first
        assert "Metallica 1" not in got[:10] and "Metallica 1" in got, got


def test_fits_stays_within_reach_of_the_start():
    w = genres.words
    country = frozenset({"country"})
    start = autoplay.Anchor(energy=0.2, genres=country, words=w(country))
    # a step of 0.15 from the songs just played, but 0.40 from the songs chosen: too far
    assert not autoplay.fits(country, country, w(country), w, energy=0.6, target=0.45, anchor=start)
    assert autoplay.fits(country, country, w(country), w, energy=0.45, target=0.45, anchor=start)  # 0.25 away
    assert autoplay.fits(country, country, w(country), w, energy=0.5, target=0.45, anchor=start)  # 0.30: still in
    # rap after country rap: fits the songs just played, but shares nothing with the country chosen
    walked = frozenset({"country rap"})
    rap = frozenset({"rap"})
    assert not autoplay.fits(rap, walked, w(walked), w, energy=0.3, target=0.3, anchor=start)
    # a genre word in common, or no genre to go on, is enough
    assert autoplay.fits(frozenset({"country rock"}), walked, w(walked), w, energy=0.3, target=0.3, anchor=start)
    assert autoplay.fits(frozenset(), walked, w(walked), w, energy=0.3, target=0.3, anchor=start)
    # nothing measured or tagged about the start: only the songs just played count
    blank = autoplay.Anchor(energy=None, genres=frozenset(), words=frozenset())
    assert autoplay.fits(rap, walked, w(walked), w, energy=0.6, target=0.45, anchor=blank)


def test_autoplay_a_genre_walk_cant_drift_past_the_start(tmp_path, monkeypatch):
    # chose country; then country rap played: rap shares a word with what just played, but not
    # with the country the person chose, so it waits until the country and country rap run out
    songs_ = [(a, a, "country", f"{a} {n}") for a in ("Dolly", "Willie") for n in (1, 2, 3)]
    songs_ += [(a, a, "country rap", f"{a} {n}") for a in ("Breland", "Lilnas") for n in (1, 2, 3)]
    songs_ += [(a, a, "rap", f"{a} {n}") for a in ("Kendrick", "Drake", "Nas") for n in (1, 2, 3)]
    from shelf import sound
    for c, songs in build_songs(tmp_path, songs_):
        monkeypatch.setattr(sound, "energy", lambda rows: {x["id"]: 0.5 for x in songs.values()})
        seed = songs["Breland 1"]["id"]
        trail = [songs["Dolly 1"]["id"], songs["Lilnas 1"]["id"], seed]
        for _ in range(3):
            got = [x["artist"] for x in similar(c, seed, limit=20, anchor=[songs["Dolly 1"]["id"]], trail=trail)]
            # Dolly's two left, two of Willie's and Lilnas's two first
            assert not {"Kendrick", "Drake", "Nas"} & set(got[:6]) and "Kendrick" in got, got


def test_autoplay_energy_cant_creep_away_from_the_start(tmp_path, monkeypatch):
    # chose calm songs (0.2), the songs just played crept up to 0.4: songs at 0.55 are one more
    # step from those, but too far from the start, so the 0.3 ones come first
    songs_ = [(a, a, None, f"{a} {n}") for a in ("Calm", "Warm", "Hot", "Lukewarm", "Mild", "Hotter", "Hottest", "Fiery")
              for n in (1, 2)]
    from shelf import sound
    for c, songs in build_songs(tmp_path, songs_):
        level = {"Calm": 0.2, "Warm": 0.4, "Lukewarm": 0.3, "Mild": 0.3, "Hot": 0.55, "Hotter": 0.55, "Hottest": 0.55, "Fiery": 0.55}
        monkeypatch.setattr(sound, "energy", lambda rows: {x["id"]: level[x["artist"]] for x in songs.values()})
        start = songs["Calm 1"]["id"]
        trail = [songs["Warm 1"]["id"], songs["Warm 2"]["id"]]
        for _ in range(3):
            got = [x["artist"] for x in similar(c, trail[-1], limit=20, anchor=[start], trail=trail)]
            assert set(got[:5]) == {"Calm", "Lukewarm", "Mild"}, got


# ---------- album versions first ----------

def build_songs(tmp_path, songs):
    """A signed-in client over (artist, album, genre, title) songs; songs by title."""
    root = tmp_path / "music"
    for n, (artist, album, genre, title) in enumerate(songs, 1):
        make_track(root / artist / album / f"{n:02d}.mp3", title=title, artist=artist, album=album, track=n, genre=genre)
    cfg = Config(music_dirs=[root], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    with TestClient(app) as c:
        assert c.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200
        yield c, {x["title"]: x for x in c.get("/api/tracks/random?limit=200").json()}


VERSIONS = [("Elvis", "Elvis", "rock and roll", t) for t in ("Hound Dog", "Blue Suede Shoes", "Jailhouse Rock")]
VERSIONS += [("Elvis", "Live in Las Vegas", "rock and roll", t) for t in ("Hound Dog (Live)", "Suspicious Minds")]
VERSIONS += [("Chuck", "Chuck", "rock and roll", t) for t in ("Johnny B. Goode", "Maybellene", "Roll Over Beethoven")]
VERSIONS += [("Chuck", "Chuck", "rock and roll", t) for t in ("Johnny B. Goode (Live at the BBC)", "Maybellene (Demo)")]
VERSIONS += [("Buddy", "Buddy", "rock and roll", t) for t in ("Peggy Sue", "That'll Be the Day", "Rave On")]
VERSIONS += [("Metallica", "Metallica", "thrash metal", t) for t in ("One", "Battery", "Fight Fire")]


def test_autoplay_puts_versions_after_the_album_ones_and_never_repeats_a_song(tmp_path):
    for c, songs in build_songs(tmp_path, VERSIONS):
        seed = songs["Jailhouse Rock"]["id"]
        trail = [songs["Blue Suede Shoes"]["id"], seed]
        queued = [songs["Johnny B. Goode"]["id"]]
        versions = {"Hound Dog (Live)", "Suspicious Minds"}  # a live song, and a song from a live album
        for _ in range(3):
            got = [x["title"] for x in similar(c, seed, limit=40, anchor=[seed], trail=trail, queued=queued)]
            # after the four album versions that fit (two each from Chuck and Buddy), but before the
            # metal outside the fence: a live song that fits beats a jump to another genre
            assert set(got[4:6]) == versions and songs[got[6]]["artist"] == "Metallica", got
            # one version per song: not one in the queue, nor a second Maybellene, nor Hound Dog twice
            assert "Johnny B. Goode (Live at the BBC)" not in got, got
            assert "Maybellene" in got and "Maybellene (Demo)" not in got, got
            assert "Hound Dog" not in got, got


def test_autoplay_a_live_song_just_played_doesnt_open_the_door(tmp_path):
    # the person chose a studio song; a live one played since (Autoplay's last resort, say):
    # live songs still wait for the album versions that fit
    for c, songs in build_songs(tmp_path, VERSIONS):
        seed = songs["Jailhouse Rock"]["id"]
        trail = [songs["Hound Dog (Live)"]["id"], seed]
        for _ in range(3):
            got = [x["title"] for x in similar(c, seed, limit=40, anchor=[seed], trail=trail)]
            assert got.index("Suspicious Minds") == 4, got  # after two each from Chuck and Buddy


def test_autoplay_with_titles_in_any_script(tmp_path):
    songs_ = [("宇多田ヒカル", "First Love", "J-pop", t) for t in ("First Love", "Automatic", "光", "誰かの願いが叶うころ")]
    songs_ += [("Кино", "Группа крови", "rock", t) for t in ("Группа крови", "Кукушка", "Звезда по имени Солнце")]
    songs_ += [("방탄소년단", "Album", "K-pop", t) for t in ("봄날", "피 땀 눈물")]
    for c, songs in build_songs(tmp_path, songs_):
        got = [x["title"] for x in similar(c, songs["光"]["id"], limit=10)]
        assert len(got) >= 6 and "Кукушка" in got, got
        assert len(c.post("/api/suggest", json={"trackIds": [songs["光"]["id"]], "limit": 10}).json()) == 8


# ---------- how specific a genre is, and when an artist started ----------

def test_common_genres_only_in_a_big_library():
    w = genres.words
    artists = [frozenset({"rock"})] * 17 + [frozenset({"rock", "rockabilly"})] * 3 + [frozenset({"hip hop"})] * 3 \
        + [frozenset({"jazz"})] * 2
    s = autoplay.specificity(artists, w)
    assert s.common == {"rock"} and "rockabilly" not in s.common
    assert s.of(frozenset({"rock", "rockabilly"})) == {"rockabilly"}
    assert "rock" in s.common_words and "hip" not in s.common_words
    small = autoplay.specificity([frozenset({"rock"})] * 10, w)  # too few artists to tell
    assert not small.common and small.of(frozenset({"rock"})) == {"rock"}
    assert not autoplay.specificity([], w).common


def row(artist, year, album_artist=None):
    return {"artist": artist, "album_artist_name": album_artist or artist, "year": year}


def test_artist_era_is_the_earliest_album_year():
    eras = autoplay.artist_eras([row("Bob Seger", 2018), row("Bob Seger", 1966), row("Bob Seger", 1905),
                                 row("Bob Seger", 2999), row("Elvis Presley", None),
                                 row("Smokie", 1975, "Various Artists"), row("Smokie", 1980)])
    assert eras["bob seger"] == 1966
    assert "elvis presley" not in eras
    assert eras["smokie"] == 1975 and "various artists" not in eras
    assert autoplay.era_key(row("Smokie", 1975, "Various Artists")) == "smokie"
    assert autoplay.era_key(row("Eminem feat. Rihanna", 2010, "Eminem")) == "eminem"


def test_fence_ignores_common_genres():
    w = genres.words
    s = autoplay.Specific(frozenset({"rock"}), frozenset({"rock"}))
    metal, rock = frozenset({"heavy metal", "rock"}), frozenset({"rock"})
    emo = frozenset({"emo", "rock"})
    # sharing only "rock" with metal isn't enough any more
    assert autoplay.in_fence(emo, metal, w(metal), w)
    assert not autoplay.in_fence(emo, metal, w(metal), w, specific=s)
    # a context of only common genres has nothing to go on: genre doesn't decide
    assert autoplay.in_fence(emo, rock, w(rock), w, specific=s)
    assert autoplay.in_fence(frozenset({"thrash metal", "rock"}), metal, w(metal), w, specific=s)  # "metal"


def test_anchor_keeps_to_the_era():
    w = genres.words
    s = autoplay.Specific(frozenset({"rock"}), frozenset({"rock"}))
    rock = frozenset({"rock"})
    seger = autoplay.Anchor(None, rock, w(rock), eras=frozenset({1966}))
    near = lambda g, era, a: autoplay.near_anchor(g, None, w, a, specific=s, era=era)
    assert not near(frozenset({"heavy metal", "rock"}), 1983, seger)   # 17 years, only "rock" shared
    assert near(frozenset({"glam rock", "rock"}), 1975, seger)
    assert not near(frozenset({"heavy metal", "nwobhm"}), 1980, seger)  # nothing known of Seger: 10 years
    assert near(frozenset({"rock and roll", "rock"}), 1956, seger)
    assert near(frozenset({"rock"}), None, seger)                       # no era: not held back
    metal = frozenset({"heavy metal", "metal", "rock"})
    metallica = autoplay.Anchor(None, metal, w(metal), eras=frozenset({1983}))
    assert near(frozenset({"nu metal", "metal"}), 2000, metallica)
    assert near(frozenset({"power metal", "heavy metal"}), 2008, metallica)
    assert not near(frozenset({"power metal", "heavy metal"}), 2015, metallica)  # 32 years
    assert not near(frozenset({"emo", "rock"}), 2002, metallica)               # nothing specific shared
    assert not near(frozenset({"emo", "rock"}), 2002, autoplay.Anchor(None, metal, w(metal)))  # no eras: genre alone
    # the energy and anchor rules still apply through fits()
    assert not autoplay.fits(frozenset({"glam rock"}), rock, w(rock), w, energy=0.5, target=0.5,
                             anchor=seger, specific=s, era=1999)


# ---------- staying in the family (owner, 2026-12-06) ----------

FAMILY = [("Seger", "Rock", 1966), ("Creedence", "Rock; Swamp Rock", 1968), ("Smokie", "Rock; Glam Rock", 1975),
          ("Elvis", "Rock and Roll; Rock", 1956), ("Metallica", "Rock; Heavy Metal; Metal", 1983),
          ("Linkin", "Rock; Metal; Nu Metal", 2000), ("Sabaton", "Heavy Metal; Metal; Power Metal", 2008),
          ("Emo", "Rock; Emo", 2002)]
# Most artists in a real library are "rock" on MusicBrainz, whatever else they are.
FAMILY += [(f"Filler{i}", f"Rock; Style{i}", 2020) for i in range(14)]


@pytest.fixture()
def family(tmp_path):
    root = tmp_path / "music"
    for artist, genre, year in FAMILY:
        for n in (1, 2):
            make_track(root / artist / "Album" / f"0{n}.mp3", title=f"{artist} {n}", artist=artist,
                       album=f"{artist} album", track=n, genre=genre, year=year)
    cfg = Config(music_dirs=[root], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False)
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    with TestClient(app) as c:
        assert c.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200
        yield c, {x["title"]: x for x in c.get("/api/tracks/random?limit=200").json()}


def test_autoplay_stays_in_the_family(family):
    c, songs = family
    seger = songs["Seger 1"]["id"]
    first = [x["artist"] for x in similar(c, seger, anchor=[seger])][:6]
    assert set(first) == {"Creedence", "Smokie", "Elvis"}, first
    metallica = songs["Metallica 1"]["id"]
    first = [x["artist"] for x in similar(c, metallica, anchor=[metallica])][:4]
    assert set(first) == {"Linkin", "Sabaton"}, first


def test_a_genre_needs_two_artists_or_the_start():
    w = genres.words
    played = [("zeppelin", frozenset({"heavy metal", "blues rock"})), ("creedence", frozenset({"swamp rock", "blues rock"})),
              ("zeppelin", frozenset({"heavy metal"}))]
    gs, ws = autoplay.backed(played, frozenset({"rockabilly"}), w)
    # one band's "heavy metal" (twice) doesn't open the door; two bands' "blues rock" and the start's do
    assert gs == {"blues rock", "rockabilly"}
    assert "blues" in ws and "rockabilly" in ws and "heavy" not in ws


def test_an_artist_counts_once_however_many_credits():
    from shelf import credits
    credits._state.update(known=frozenset({"snoop dogg", "dr dre"}), canon={}, cache={})
    try:
        rows = [{"artist": "Snoop Dogg", "album_artist_name": a, "genre": None, "year": y}
                for a, y in (("Snoop Dogg", 1993), ("Snoop Dogg, Dr. Dre", 1999), ("Snoop Dogg, Kurupt", 2001))]
        sets = autoplay.artist_genre_sets(rows, {"snoop dogg": ["hip hop"], "dr dre": ["hip hop"]}, genres.norm, genres.split_tag)
        assert sorted(map(sorted, sets)) == [[], ["hip hop"], ["hip hop"]]  # Kurupt, Snoop, Dre: once each
        assert autoplay.era_key(rows[1]) == "snoop dogg"
        assert autoplay.artist_eras(rows) == {"snoop dogg": 1993}
    finally:
        credits._state.update(known=frozenset(), canon={}, cache={})
