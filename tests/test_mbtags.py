"""Song details from MusicBrainz (mbtags.py): finding an album's release, pairing its songs with
the release's tracks, deciding whether it's a sure match, and the values it gives."""

import json

import pytest

from shelf import mbtags, releases

R1 = "11111111-1111-1111-1111-111111111111"
R2 = "22222222-2222-2222-2222-222222222222"
G1 = "99999999-9999-9999-9999-999999999999"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(releases, "SPACING", 0)
    monkeypatch.setattr(releases, "BUSY_WAIT", 0)


def credit(*names):
    out = []
    for i, n in enumerate(names):
        out.append({"name": n, "joinphrase": " & " if i < len(names) - 1 else ""})
    return out


def search_hit(rid, title="First", artist="Band", tracks=2, score=100, date="2001-05-01"):
    return {"id": rid, "title": title, "score": score, "date": date, "country": "GB", "track-count": tracks,
            "artist-credit": credit(artist), "media": [{"format": "CD", "track-count": tracks}]}


def release(rid, titles=("Opening", "Closer"), lengths=(2000, 2000), discs=1, artist="Band",
            first="1999-03-02", title="First"):
    media = []
    for d in range(discs):
        media.append({"position": d + 1, "format": "CD", "tracks": [
            {"number": str(i + 1), "position": i + 1, "title": t, "length": ln, "artist-credit": credit(artist)}
            for i, (t, ln) in enumerate(zip(titles, lengths))]})
    return {"id": rid, "title": title, "date": "2005-01-01", "artist-credit": credit(artist), "media": media,
            "release-group": {"id": G1, "first-release-date": first}}


def fake(pages: dict):
    calls = []

    def get(url, timeout=20):
        calls.append(url)
        for part, body in pages.items():
            if part in url:
                return json.dumps(body).encode()
        raise AssertionError(f"unexpected {url}")

    get.calls = calls
    return get


SONGS = [{"id": 1, "title": "Opening", "track_no": 1, "disc_no": None, "duration": 2.0},
         {"id": 2, "title": "Closer", "track_no": 2, "disc_no": None, "duration": 2.1}]


def test_search_lists_releases_best_first():
    get = fake({"release/?query": {"releases": [search_hit(R2, score=80), search_hit(R1)]}})
    found = mbtags.search("First (Deluxe)", "Band", get=get)
    assert [f["id"] for f in found] == [R1, R2]
    assert found[0] == {"id": R1, "title": "First", "artist": "Band", "year": 2001, "country": "GB",
                        "format": "CD", "tracks": 2, "score": 100}
    assert "artist%3A%22Band%22" in get.calls[0] and "release%3A%22first%22" in get.calls[0]


def test_search_leaves_out_an_unknown_artist():
    get = fake({"release/?query": {"releases": []}})
    mbtags.search("First", "Unknown Artist", get=get)
    assert "artist" not in get.calls[0].split("query=")[1].split("&")[0]


def test_fetch_reads_tracks_discs_and_original_year():
    get = fake({f"release/{R1}": release(R1, discs=2, artist="Band")})
    r = mbtags.fetch(R1, get=get)
    assert r["id"] == R1 and r["title"] == "First" and r["artist"] == "Band" and r["groupId"] == G1
    assert r["year"] == 1999 and r["discs"] == 2 and len(r["tracks"]) == 4
    assert r["tracks"][2] == {"disc": 2, "no": 1, "title": "Opening", "artist": "Band", "length": 2.0}


def test_group_genres_most_votes_first():
    get = fake({f"release-group/{G1}": {"genres": [{"name": "rock", "count": 2}, {"name": "hard rock", "count": 5}]}})
    assert mbtags.group_genres(G1, get=get) == ["hard rock", "rock"]


def test_pair_by_numbers_then_titles():
    r = mbtags.fetch(R1, get=fake({f"release/{R1}": release(R1)}))
    by_no = mbtags.pair(SONGS, r)
    assert by_no[1]["title"] == "Opening" and by_no[2]["title"] == "Closer"
    numberless = [dict(s, track_no=None) for s in SONGS]
    numberless[0]["title"] = "opening!"
    by_title = mbtags.pair(numberless, r)
    assert by_title[1]["no"] == 1 and by_title[2]["no"] == 2


def test_pair_leaves_out_a_track_taken_twice():
    r = mbtags.fetch(R1, get=fake({f"release/{R1}": release(R1)}))
    twins = [dict(SONGS[0], track_no=None), dict(SONGS[0], id=2, track_no=None)]
    assert mbtags.pair(twins, r) == {}


def test_sure_needs_same_count_and_lengths():
    cand = {"id": R1, "title": "First", "artist": "Band", "score": 100, "tracks": 2}

    def sure(**kw):
        r = mbtags.fetch(R1, get=fake({f"release/{R1}": release(R1, **kw)}))
        return mbtags.is_sure("First", "Band", cand, SONGS, r)

    assert sure()
    assert not sure(lengths=(2000, 9000))
    assert not sure(lengths=(2000, None))
    assert not sure(titles=("Opening", "Closer", "Bonus"), lengths=(2000, 2000, 2000))
    assert not mbtags.is_sure("First", "Band", dict(cand, artist="Other Band"), SONGS,
                              mbtags.fetch(R1, get=fake({f"release/{R1}": release(R1)})))
    assert not mbtags.is_sure("First", "Band", dict(cand, score=70), SONGS,
                              mbtags.fetch(R1, get=fake({f"release/{R1}": release(R1)})))


def test_find_sure_skips_a_reissue_with_bonus_tracks():
    get = fake({"release/?query": {"releases": [search_hit(R2, tracks=3), search_hit(R1)]},
                f"release/{R1}": release(R1)})
    r = mbtags.find_sure("First", "Band", SONGS, get=get)
    assert r["id"] == R1
    assert not any(R2 in c for c in get.calls)  # its track count already ruled it out


def test_find_sure_none_when_lengths_differ():
    get = fake({"release/?query": {"releases": [search_hit(R1)]}, f"release/{R1}": release(R1, lengths=(60000, 60000))})
    assert mbtags.find_sure("First", "Band", SONGS, get=get) is None


def test_genre_spelled_as_the_library_has_it():
    assert mbtags.spell_genre("hip hop", ["Hip-Hop", "Rock"]) == "Hip-Hop"
    assert mbtags.spell_genre("hard rock", ["Rock"]) == "Hard Rock"


def test_values():
    r = mbtags.fetch(R1, get=fake({f"release/{R1}": release(R1, artist="Band")}))
    assert mbtags.album_values(r, ["hard rock"], []) == {"album": "First", "album_artist": "Band", "year": 1999,
                                                        "genre": "Hard Rock"}
    assert mbtags.album_values(r, [], [])["genre"] is None
    vals = mbtags.song_values(r, mbtags.pair(SONGS, r), "Hard Rock")
    assert vals[1] == {"title": "Opening", "artist": "Band", "track_no": 1, "genre": "Hard Rock"}


def test_disc_only_for_several_discs():
    r = mbtags.fetch(R1, get=fake({f"release/{R1}": release(R1, discs=2)}))
    songs = [dict(SONGS[0], disc_no=2)]
    vals = mbtags.song_values(r, mbtags.pair(songs, r), None)
    assert vals[1]["disc_no"] == 2


def test_a_shared_credit_counts_as_the_artist(monkeypatch):
    from shelf import credits
    monkeypatch.setitem(credits._state, "known", frozenset({"band"}))  # Band is in the library on their own
    monkeypatch.setitem(credits._state, "cache", {})
    r = mbtags.fetch(R1, get=fake({f"release/{R1}": release(R1)}))
    cand = {"id": R1, "title": "First", "artist": "Band & Friend", "score": 100, "tracks": 2}
    assert mbtags.is_sure("First", "Band", cand, SONGS, r)


def test_songs_in_other_scripts_pair_by_title():
    songs = [{"id": 1, "title": "丸の内サディスティック", "track_no": None}, {"id": 2, "title": "歌舞伎町の女王", "track_no": None}]
    rel = {"tracks": [{"disc": 1, "no": 1, "title": "歌舞伎町の女王"}, {"disc": 1, "no": 2, "title": "丸の内サディスティック"}]}
    got = mbtags.pair(songs, rel)
    assert got[1]["no"] == 2 and got[2]["no"] == 1
    assert mbtags._same_artist("椎名林檎", "椎名林檎") and not mbtags._same_artist("椎名林檎", "宇多田ヒカル")
