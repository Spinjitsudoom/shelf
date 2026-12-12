from shelf import picks


def test_matches_whole_words():
    assert picks.matches("metal", "thrash metal")
    assert picks.matches("hip hop", "southern hip hop")
    assert picks.matches("rock", "rock")
    assert picks.matches("pop", "k pop rock")
    assert not picks.matches("metal", "metalcore")
    assert not picks.matches("hip hop", "hip")


def test_lean_more_less_and_none():
    assert picks.lean_of(frozenset({"thrash metal"}), {"metal": 1}) == picks.MORE == 1.5
    assert picks.lean_of(frozenset({"country"}), {"country": -1}) == picks.LESS == -3.0
    assert picks.lean_of(frozenset({"jazz"}), {"metal": 1}) == 0.0
    assert picks.lean_of(frozenset(), {"metal": 1}) == 0.0
    assert picks.lean_of(frozenset({"metal"}), {}) == 0.0


def test_most_specific_pick_wins():
    p = {"rock": -1, "punk rock": 1}
    assert picks.lean_of(frozenset({"punk rock"}), p) == 1.5
    assert picks.lean_of(frozenset({"hard rock"}), p) == -3.0


def test_equal_picks_cancel():
    assert picks.lean_of(frozenset({"metal", "country"}), {"metal": 1, "country": -1}) == 0.0


def test_artist_mult():
    assert picks.artist_mult([1.5, 1.5, 0]) == 1.5
    assert picks.artist_mult([-3, -3, 0]) == 0.3
    assert picks.artist_mult([1.5, -3]) == 1.0
    assert picks.artist_mult([]) == 1.0


def _rows():
    rows = []
    for g, n in [("metal", 25), ("thrash metal", 6), ("doom metal", 4), ("jazz", 10)]:
        rows += [{"g": frozenset({g})} for _ in range(n)]
    return rows


def test_picker_lists_umbrellas_with_enough_songs():
    names = {"metal": "Metal", "thrash metal": "Thrash Metal", "doom metal": "Doom Metal", "jazz": "Jazz"}
    out = picks.picker(_rows(), lambda r: r["g"], names, {"thrash metal": 1, "polka": -1})
    umbrellas = {u["genre"]: u for u in out["umbrellas"]}
    assert set(umbrellas) == {"metal"}
    metal = umbrellas["metal"]
    assert metal["name"] == "Metal" and metal["songs"] == 35 and metal["pick"] == 0
    assert [(n["genre"], n["name"], n["songs"], n["pick"]) for n in metal["narrower"]] == [("thrash metal", "Thrash Metal", 6, 1)]
    assert out["other"] == [{"genre": "polka", "name": "Polka", "pick": -1}]


def test_chosen_genres_are_spared_less():
    p = {"country": -1, "metal": 1}
    assert picks.song_lean(frozenset({"country"}), p, chosen=frozenset({"country"})) == 0.0
    assert picks.song_lean(frozenset({"country"}), p, chosen=frozenset({"jazz"})) == -3.0
    assert picks.song_lean(frozenset({"metal"}), p, chosen=frozenset({"metal"})) == 1.5  # More still counts
    assert picks.song_lean(frozenset({"country"}), p) == -3.0
