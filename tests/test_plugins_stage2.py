"""Plugins stage 2 on the server: menu actions, messages and themes."""

from textwrap import dedent

from fastapi.testclient import TestClient

from shelf.connect import Device, Hub
from test_plugins_seams import install, login, wait_for

ACTIONS = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.menu_action("Shout about it", on="song")
def shout(ctx, song):
    ctx.actions.message(f"Shouted {song['title']}")
    return {"message": f"Shared {song['title']}", "songs": [song["id"]]}

@plugin.menu_action("Look at it", on="playlist")
def look(ctx, playlist):
    ctx.shared_store.set("looked", playlist["id"])
    return {"page": "index.html"}
'''


class FakeSocket:
    def __init__(self):
        self.sent = []

    async def send_json(self, msg):
        self.sent.append(msg)


def a_device(client, user_id):
    """A pretend open app for this person, recording what Shelf sends it."""
    hub = client.app.state.hubs.setdefault(user_id, Hub())
    ws = FakeSocket()
    hub.devices[f"d{len(hub.devices)}"] = Device(f"d{len(hub.devices)}", ws)
    return ws


def two(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    return sam


def test_menu_actions_and_messages(client):
    sam = two(client)
    install(client, "acts", ACTIONS, people=(1,))
    assert client.get("/api/plugin-actions?on=song").json() == [{"plugin": "acts", "action": "shout", "label": "Shout about it"}]
    assert client.get("/api/plugin-actions?on=album").json() == []
    assert sam.get("/api/plugin-actions?on=song").json() == []  # sam didn't turn it on

    mine, theirs = a_device(client, 1), a_device(client, 2)
    song = client.get("/api/tracks/random?limit=1").json()[0]
    r = client.post("/api/plugin-actions/acts/shout", json={"on": "song", "id": song["id"]}).json()
    assert r["message"] == f"Shared {song['title']}" and r["songs"][0]["id"] == song["id"] and r["songs"][0]["albumId"]
    assert wait_for(lambda: {"type": "notice", "text": f"Shouted {song['title']}"} in mine.sent)
    assert theirs.sent == []

    assert sam.post("/api/plugin-actions/acts/shout", json={"on": "song", "id": song["id"]}).status_code == 403
    assert client.post("/api/plugin-actions/acts/nope", json={"on": "song", "id": song["id"]}).status_code == 404
    assert client.post("/api/plugin-actions/acts/shout", json={"on": "album", "id": 1}).status_code == 404  # wrong kind


def test_actions_only_on_what_the_person_may_see(client):
    sam = two(client)
    host = install(client, "acts", ACTIONS, people=(1,))
    tracks = [t["id"] for t in sam.get("/api/tracks/random?limit=2").json()]
    private = sam.post("/api/playlists", json={"name": "Sam's own", "trackIds": tracks}).json()["id"]
    assert client.post("/api/plugin-actions/acts/look", json={"on": "playlist", "id": private}).status_code == 404
    assert host.state.store_get("acts", 0, "looked") is None  # never called
    sam.patch(f"/api/playlists/{private}", json={"shared": 1})
    assert client.post("/api/plugin-actions/acts/look", json={"on": "playlist", "id": private}).json() == {"page": "index.html"}


ROWS = '''
from shelf.plugins import Plugin, HomeRow
plugin = Plugin()

@plugin.home_row("Stable")
def stable(ctx):
    return HomeRow(cards=[{"title": "x", "subtitle": "", "image": None, "link": None}])
'''


def test_home_row_keys_are_stable(client):
    login(client)
    install(client, "rows", ROWS)
    [row] = [r for r in client.get("/api/home").json()["rows"] if r["kind"] == "plugin"]
    assert row["key"] == "plugin:rows:Stable"


# ---------- themes ----------

from shelf.plugins import theme as themes

THEME = """
name = "Sunset"

[dark]
tray = "#201018"
ink = "#ffe9dd"
accent = "#ff7a45"
accent_ink = "not a colour"
sparkle = "#ffffff"

[light]
tray = "#fff3ea"
"""


def test_reading_a_theme(tmp_path):
    (tmp_path / "theme.toml").write_text(THEME)
    t = themes.read(tmp_path)
    assert t["name"] == "Sunset"
    assert t["dark"] == {"tray": "#201018", "ink": "#ffe9dd", "accent": "#ff7a45"}  # the bad and the unknown dropped
    assert t["light"] == {"tray": "#fff3ea"} and t["css"] is False
    assert themes.read(tmp_path / "nowhere") is None
    (tmp_path / "theme.toml").write_text('name = "Empty"\n')
    assert themes.read(tmp_path) is None  # no colours at all


def test_themes_from_plugins_on_for_the_server(client):
    login(client)
    host = install(client, "sunset", "from shelf.plugins import Plugin\nplugin = Plugin()\n", people=())
    folder = host.get("sunset").folder
    (folder / "theme.toml").write_text(THEME)
    (folder / "theme.css").write_text(".page { letter-spacing: .01em }")
    host.reload("sunset")
    [t] = client.get("/api/plugin-themes").json()
    assert (t["plugin"], t["name"], t["css"]) == ("sunset", "Sunset", "/plugins/sunset/theme.css")
    assert t["dark"]["accent"] == "#ff7a45"
    assert "letter-spacing" in client.get("/plugins/sunset/theme.css").text
    [admin_item] = client.get("/api/admin/plugins").json()["plugins"]
    assert admin_item["theme"] is True  # Admin says people pick it in Display
    [mine] = client.get("/api/plugins").json()
    assert mine["theme"] is True and mine["personal"] is False  # Settings: "Pick it in Display"
    host.state.set_server("sunset", on=False)
    assert client.get("/api/plugin-themes").json() == []
    assert client.get("/plugins/sunset/theme.css").status_code == 404


# ---------- answers the apps can always follow ----------

from shelf.plugins import seams


class NoLibrary:
    def song(self, i):
        return None


def test_a_blank_page_means_the_plugins_index():
    for page in ("", "/"):
        assert seams.action_answer(NoLibrary(), {"page": page}) == {"page": "index.html"}
        card = seams._card(NoLibrary(), {"title": "x", "link": {"page": page}})
        assert card["link"] == {"page": "index.html"}
    assert seams.action_answer(NoLibrary(), {"page": "/stats.html"}) == {"page": "stats.html"}
    assert seams.action_answer(NoLibrary(), {"page": "../etc"}) == {}
    assert seams._card(NoLibrary(), {"title": "x", "link": {"page": "../etc"}})["link"] is None


TWINS = '''
from shelf.plugins import Plugin, HomeRow
plugin = Plugin()

@plugin.home_row("Twins")
def one(ctx):
    return HomeRow(cards=[{"title": "a"}])

@plugin.home_row("Twins")
def two(ctx):
    return HomeRow(cards=[{"title": "b"}])
'''


def test_rows_with_one_title_keep_their_own_keys(client):
    login(client)
    install(client, "twins", TWINS)
    keys = [r["key"] for r in client.get("/api/home").json()["rows"] if r["kind"] == "plugin"]
    assert sorted(keys) == ["plugin:twins:Twins", "plugin:twins:Twins:2"]
