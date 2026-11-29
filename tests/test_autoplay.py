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


def test_fence():
    w = genres.words
    rnr = frozenset({"rock and roll"})
    assert autoplay.in_fence(frozenset({"heavy metal"}), frozenset({"power metal"}), w(frozenset({"power metal"})), 0.0, w)
    assert not autoplay.in_fence(frozenset({"thrash metal"}), rnr, w(rnr), 0.1, w)
    assert autoplay.in_fence(frozenset({"thrash metal"}), rnr, w(rnr), 0.9, w)
    assert autoplay.in_fence(frozenset({"anything"}), frozenset(), frozenset(), 0.0, w)
