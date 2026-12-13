import random

from shelf import browse
from shelf.genres import split_tag

DAY = 86400.0
NOW = 1_800_000_000.0


def song(i, *, artist="A", album=1, genre="Rock", year=1995, added=0.0, cover="c.jpg"):
    return {"id": i, "title": f"Song {i}", "artist": artist, "album_artist_name": artist, "album_id": album,
            "album_key": f"k{album}", "year": year, "genre": genre, "added_at": added, "cover_src": cover,
            "disc_no": 1, "track_no": i}


def genres_of(r):
    return frozenset(split_tag(r["genre"]))


def test_decades_and_names():
    assert browse.decade_of(1994) == 1990 and browse.decade_of(2000) == 2000
    assert browse.decade_of(None) is None and browse.decade_of(0) is None and browse.decade_of(3021) is None
    assert browse.decade_name(1990) == "1990s" and browse.decade_name(1990, short=True) == "90s"
    assert browse.decade_name(2010, short=True) == "2010s"
    assert browse.title("Rock", None) == "Rock" and browse.title(None, 1990) == "1990s"
    assert browse.title("Rock", 1990) == "90s Rock" and browse.title("Pop", 2000) == "2000s Pop"


def test_keys_round_trip_awkward_genres():
    for g in ("r&b", "hip hop", "rock", "música"):
        for d in (None, 1990):
            for kind in browse.KINDS:
                key = browse.mix_key(kind, g, d)
                assert "/" not in key and "=" not in key and " " not in key
                assert browse.parse_key(key) == (kind, g, d)
    assert browse.mix_key("mix", None, 1980).startswith("g.mix.1980.")
    assert browse.parse_key("g.mix.1980.") == ("mix", None, 1980)
    for bad in ("on-repeat", "g.nope.0.cm9jaw", "g.mix.x.cm9jaw", "g.mix.0.!!", "g.mix.0."):
        assert browse.parse_key(bad) is None


def test_slices_match_narrower_genres_and_decades():
    tracks = [song(1, genre="Hard Rock"), song(2, genre="Rock"), song(3, genre="Rockabilly"), song(4, genre="Pop", year=1985),
              song(5, genre="Rock", year=None)]
    assert [s["id"] for s in browse.slice_songs(tracks, genres_of, "rock", None)] == [1, 2, 5]
    assert [s["id"] for s in browse.slice_songs(tracks, genres_of, "rock", 1990)] == [1, 2]
    assert [s["id"] for s in browse.slice_songs(tracks, genres_of, None, 1980)] == [4]


def test_genre_tiles_need_twenty_songs_most_first_with_distinct_lead_albums():
    tracks = [song(i, album=1 if i < 15 else 2, genre="Rock") for i in range(30)]
    tracks += [song(100 + i, album=1 if i < 3 else 3, genre="Metal; Rock", artist="M") for i in range(22)]
    tracks += [song(200 + i, album=4, genre="Jazz") for i in range(19)]
    tiles = browse.genre_tiles(tracks, genres_of, {})
    assert [(t["genre"], t["name"], t["songs"]) for t in tiles] == [("rock", "Rock", 52), ("metal", "Metal", 22)]
    assert tiles[0]["albumId"] != tiles[1]["albumId"]


def test_lead_album_follows_plays_and_skips_coverless():
    tracks = [song(i, album=1, cover=None) for i in range(25)] + [song(50 + i, album=2) for i in range(3)] + [song(60, album=3)]
    assert browse.genre_tiles(tracks, genres_of, {})[0]["albumId"] == 2
    assert browse.genre_tiles(tracks, genres_of, {60: 5.0})[0]["albumId"] == 3


def test_decade_tiles_oldest_first_and_none_without_years():
    tracks = [song(i, year=2004, album=1) for i in range(20)] + [song(100 + i, year=1972, album=2) for i in range(21)]
    tracks += [song(200 + i, year=1999, album=3) for i in range(5)]
    assert [(t["decade"], t["name"], t["songs"]) for t in browse.decade_tiles(tracks, {})] == [(1970, "1970s", 21), (2000, "2000s", 20)]
    assert browse.decade_tiles([song(i, year=None) for i in range(40)], {}) == []


def test_top_rows_lean_on_plays_then_song_counts():
    tracks = [song(i, artist="Big", album=1) for i in range(10)] + [song(20 + i, artist="Small", album=2) for i in range(2)]
    tracks += [song(30, artist="Loved", album=3)]
    assert browse.top_artists(tracks, {}, 5) == ["Big", "Small", "Loved"]
    assert browse.top_artists(tracks, {30: 4.0}, 5)[0] == "Loved"
    assert browse.top_albums(tracks, {}, 2) == [1, 2]
    top = browse.top_songs(tracks, {21: 3.0, 30: 1.0}, 4)
    assert [s["id"] for s in top[:2]] == [21, 30] and len(top) == 4 and len({s["id"] for s in top}) == 4


def fake_recommend(mine, pool, seed, limit, **kw):
    return [{"id": r["id"]} for r in pool[:limit]]


def test_mixes_follow_their_rules():
    tracks = [song(i, artist="A" if i < 10 else "B", added=float(i)) for i in range(40)]
    rng = random.Random(1)
    last = {i: NOW - 10 * DAY for i in range(5)} | {5: NOW - 400 * DAY}
    deep = browse.make_mix("deep", tracks, {0: 3.0}, last, {}, NOW, rng, fake_recommend)
    assert not set(deep) & set(range(5)) and 5 in deep and len(deep) == 35
    assert deep[0] < 10  # the artist you play comes first
    assert browse.make_mix("new", tracks, {}, {}, {}, NOW, rng, fake_recommend)[:3] == [39, 38, 37]
    assert browse.make_mix("faves", tracks, {}, {}, {3: NOW - 5, 7: NOW - 1}, NOW, rng, fake_recommend) == [7, 3]
    fresh = browse.make_mix("mix", tracks, {}, {}, {}, NOW, random.Random(2), fake_recommend)
    assert 5 <= len(fresh) <= browse.MIX_SIZE and len(set(fresh)) == len(fresh)
    played = browse.make_mix("mix", tracks, {12: 9.0}, {}, {}, NOW, random.Random(2), fake_recommend)
    assert 12 in played
    assert browse.make_mix("mix", [], {}, {}, {}, NOW, rng, fake_recommend) == []


def test_breakdowns_and_near():
    tracks = [song(i, genre="Rock", year=1975 + (i % 2) * 20, artist=f"R{i % 3}") for i in range(30)]
    tracks += [song(100 + i, genre="Hard Rock", artist="R1") for i in range(6)]
    tracks += [song(200 + i, genre="Metal", artist="R1") for i in range(25)]
    tracks += [song(300 + i, genre="Jazz", artist="J", year=2005) for i in range(25)]
    tracks += [song(400 + i, genre="Prog Rock", artist="P") for i in range(4)]
    rock = browse.slice_songs(tracks, genres_of, "rock", None)
    assert [(s["decade"], s["songs"]) for s in browse.breakdown_decades(rock)] == [(1970, 15), (1990, 25)]
    assert [s["genre"] for s in browse.breakdown_genres(browse.slice_songs(tracks, genres_of, None, 1990), genres_of)][:2] == ["metal", "rock"]
    near = browse.near("rock", tracks, genres_of, {"hard rock": "Hard Rock"}, 12)
    assert [(n["genre"], n["name"]) for n in near] == [("hard rock", "Hard Rock"), ("metal", "Metal")]
