import time
from textwrap import dedent

from fastapi.testclient import TestClient

from shelf.db import session, set_meta

TOML = '''
id = "{id}"
name = "{id}"
version = "1.0.0"
author = "tests"
toolkit = ">=1.0, <2"
'''


def login(client, username="admin", password="hunter2"):
    assert client.post("/api/login", json={"username": username, "password": password}).status_code == 200


def install(client, id, code, people=(1,)):
    """Write a plugin into plugins-dev, turn developer mode and the plugin on (for the server and `people`)."""
    cfg = client.app.state.cfg
    folder = cfg.data_dir / "plugins-dev" / id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.toml").write_text(TOML.format(id=id))
    (folder / "plugin.py").write_text(dedent(code))
    with session(cfg.db_path) as conn:
        set_meta(conn, "plugins_dev", "1")
    host = client.app.state.plugins
    host.scan()
    assert host.get(id).error is None, host.get(id).error
    host.state.set_server(id, on=True)
    for p in people:
        host.state.set_person(id, p, on=True)
    return host


def wait_for(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


SEEN = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.on("song.played")
def seen(ctx, song):
    ctx.shared_store.set(f"seen:{ctx.user['name']}", song["title"])
'''


def test_events_reach_people_who_turned_it_on(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    host = install(client, "seen", SEEN, people=(1,))
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    song = client.get("/api/tracks/random?limit=1").json()[0]
    client.post(f"/api/tracks/{song['id']}/played")
    sam.post(f"/api/tracks/{song['id']}/played")
    assert wait_for(lambda: host.state.store_get("seen", 0, "seen:admin") == song["title"])
    time.sleep(0.3)
    assert host.state.store_get("seen", 0, "seen:sam") is None  # sam didn't turn it on


ROWS = '''
import time
from shelf.plugins import Plugin, HomeRow
plugin = Plugin()

@plugin.home_row("Song of the test")
def row(ctx):
    return HomeRow(songs=[ctx.library.songs(limit=1)[0]["id"]])

@plugin.home_row("Too slow")
def slow(ctx):
    time.sleep(5)

@plugin.search
def found(ctx, words):
    return {"title": "From the plugin", **HomeRow(cards=[{"title": f"You typed {words}", "subtitle": "", "image": None, "link": None}])}
'''


def test_home_rows_and_search_sections(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    install(client, "rows", ROWS, people=(1,))
    started = time.monotonic()
    rows = client.get("/api/home").json()["rows"]
    assert time.monotonic() - started < 2.5  # the slow row is left behind
    mine = [r for r in rows if r["kind"] == "plugin"]
    assert [r["title"] for r in mine] == ["Song of the test"]
    assert mine[0]["songs"][0]["albumId"]  # rebuilt from the library, in the apps' shape
    sections = client.get("/api/search?q=Opening").json()["pluginSections"]
    assert sections == [{"plugin": "rows", "title": "From the plugin", "subtitle": None,
                         "cards": [{"title": "You typed Opening", "subtitle": "", "image": None, "link": None}]}]
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    assert not [r for r in sam.get("/api/home").json()["rows"] if r["kind"] == "plugin"]


WORDS = '''
from shelf.plugins import Plugin, Lyrics
plugin = Plugin()

@plugin.lyrics
def words(ctx, song):
    return Lyrics(plain=f"la la {song['title']}")
'''


def test_lyrics_from_a_server_plugin(client):
    login(client)
    install(client, "words", WORDS, people=())
    song = client.get("/api/tracks/random?limit=1").json()[0]
    got = client.get(f"/api/tracks/{song['id']}/lyrics").json()
    assert got == {"kind": "plain", "text": f"la la {song['title']}", "source": "plugin:words"}
