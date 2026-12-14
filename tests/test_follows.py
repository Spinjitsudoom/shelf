"""Following artists: each person's own list, marked on the artists and the artist page, and
the same thing as a star on the artist in a Subsonic app."""

from fastapi.testclient import TestClient


def login(c, username="admin", password="hunter2"):
    assert c.post("/api/login", json={"username": username, "password": password}).status_code == 200


def following(c):
    return {a["name"] for a in c.get("/api/artists").json() if a["following"]}


def test_follow_and_unfollow_an_artist(client):
    login(client)
    assert following(client) == set()
    assert client.get("/api/artist", params={"name": "Band"}).json()["following"] is False

    # Case and accents don't matter; it's the same artist.
    r = client.put("/api/artist/follow", params={"name": "band"})
    assert r.status_code == 200 and r.json() == {"following": True}
    assert following(client) == {"Band"}
    assert client.get("/api/artist", params={"name": "Band"}).json()["following"] is True
    assert client.put("/api/artist/follow", params={"name": "Band"}).status_code == 200  # twice is fine

    assert client.delete("/api/artist/follow", params={"name": "BAND"}).json() == {"following": False}
    assert following(client) == set()


def test_follows_are_each_persons_own(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    client.put("/api/artist/follow", params={"name": "Band"})
    assert following(client) == {"Band"}
    assert following(sam) == set()


def test_a_follow_is_a_subsonic_star(client):
    login(client)
    client.put("/api/artist/follow", params={"name": "Band"})
    auth = {"u": "admin", "p": "hunter2", "v": "1.16.1", "c": "test", "f": "json"}
    starred = client.get("/rest/getStarred2", params=auth).json()["subsonic-response"]["starred2"]
    assert [a["name"] for a in starred.get("artist", [])] == ["Band"]

    # Unstarring in the app unfollows in Shelf.
    artist_id = starred["artist"][0]["id"]
    client.get("/rest/unstar", params={**auth, "artistId": artist_id})
    assert following(client) == set()


def test_follows_saved_before_every_script_was_kept_are_moved(tmp_path):
    """Before 2.1.6 a follow of "Røyksopp" was saved as "r yksopp" and of any Japanese or Cyrillic
    name as "": moved once to today's keys (the "" one to every such artist, as it showed before)."""
    import sqlite3
    from shelf import follows
    from shelf.db import init_db, session
    db = tmp_path / "shelf.db"
    init_db(db)
    with session(db) as conn:
        conn.execute("DELETE FROM meta WHERE key = 'fold'")
        for i, (artist, album_artist) in enumerate([("Røyksopp", None), ("Кино", None), ("椎名林檎 & Кино", "椎名林檎"),
                                                   ("Band", None)]):
            conn.execute("INSERT INTO tracks(path, size, mtime, title, artist, album_artist, album, album_key, added_at) "
                         "VALUES(?, 1, 1, 't', ?, ?, 'a', ?, 1)", (f"/m/{i}.mp3", artist, album_artist, f"k{i}"))
        conn.executemany("INSERT INTO stars(user_id, kind, ref, at) VALUES(1, 'artist', ?, 5)",
                         [("r yksopp",), ("",), ("band",)])
        conn.commit()
    init_db(db)
    with session(db) as conn:
        assert follows.followed(conn, 1) == {"røyksopp", "кино", "椎名林檎", "band"}
        conn.execute("DELETE FROM stars")
        conn.execute("INSERT INTO stars(user_id, kind, ref, at) VALUES(1, 'artist', 'r yksopp', 5)")
        conn.commit()
    init_db(db)  # once only
    with session(db) as conn:
        assert follows.followed(conn, 1) == {"r yksopp"}
