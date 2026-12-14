"""Word suggestions for the console keyboard (words.py, GET /api/words)."""

from shelf import words

from test_users import login


def song(title, artist, album, genre=None):
    return {"title": title, "artist": artist, "album_artist_name": artist, "album_title": album, "genre": genre}


ROWS = [
    song("Enter Sandman", "Metallica", "Metallica", "Heavy Metal"),
    song("Metal Heart", "Accept", "Metal Heart", "Heavy Metal"),
    song("Watcher in the Sky", "Metal Church", "Hanging in the Balance", "Thrash Metal"),
    song("Metallic Taste", "Nobody", "Café Songs", None),
    song("Señorita", "Shawn Mendes", "Señorita", "Pop"),
]


def test_artists_then_albums_then_genres_then_songs():
    got = words.index(ROWS, {}).complete("metal")
    assert got[:2] == ["Metallica", "Metal Church"]  # artists, shorter first
    assert got[2] == "Metal Heart"  # an album
    assert len(got) == 5 and "Heavy Metal" in got


def test_a_word_inside_a_name_and_folded():
    idx = words.index(ROWS, {})
    assert idx.complete("church") == ["Metal Church"]
    assert "Café Songs" in idx.complete("CAFE")
    assert idx.complete("senor") == ["Señorita"]  # an album and a song of one name: once


def test_genres_from_musicbrainz_too():
    assert "Doom Metal" in words.index(ROWS, {"nobody": ["doom metal"]}).complete("doom")


def test_words_endpoint(client):
    login(client)
    assert "Opening" in client.get("/api/words", params={"q": "op"}).json()["words"]
    assert client.get("/api/words", params={"q": "o"}).json() == {"words": []}


def test_names_in_any_script():
    rows = [song("First Love", "宇多田ヒカル", "First Love", "J-Pop"), song("Группа крови", "Кино", "Группа крови"),
            song("丸の内サディスティック", "椎名林檎", "無罪モラトリアム")]
    idx = words.index(rows, {})
    assert idx.complete("椎名") == ["椎名林檎"]
    assert idx.complete("кин") == ["Кино"]
    assert idx.complete("группа") == ["Группа крови"]
