from textwrap import dedent
import pytest
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from shelf.db import session, set_meta

TOML = '''
id = "chat"
name = "Chat"
version = "1.0.0"
author = "tests"
toolkit = ">=1.0, <2"
summary = "Posts what you play."
what_it_uses = "The songs you play."

[[settings]]
key = "url"
label = "Your webhook"
type = "secret"

[[settings]]
key = "loud"
label = "Loud"
type = "switch"
default = false

[[server_settings]]
key = "token"
label = "Server token"
type = "secret"
'''

CODE = '''
from shelf.plugins import Plugin, HomeRow
plugin = Plugin()

@plugin.home_row("Chat row")
def row(ctx):
    return HomeRow(cards=[{"title": "url " + ("set" if ctx.settings["url"] else "empty"), "subtitle": "", "image": None, "link": None}])
'''


def login(client, username="admin", password="hunter2"):
    assert client.post("/api/login", json={"username": username, "password": password}).status_code == 200


def setup(client):
    """admin plus sam; the Chat plugin in plugins-dev, developer mode on (nothing turned on yet)."""
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    cfg = client.app.state.cfg
    folder = cfg.data_dir / "plugins-dev" / "chat"
    folder.mkdir(parents=True)
    (folder / "plugin.toml").write_text(TOML)
    (folder / "plugin.py").write_text(dedent(CODE))
    assert client.put("/api/admin/plugins/dev-mode", json={"on": True}).json()["devMode"] is True
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    return sam


def plugin_rows(c):
    return [r for r in c.get("/api/home").json()["rows"] if r["kind"] == "plugin"]


def test_admin_turns_it_on_and_people_choose(client):
    sam = setup(client)
    listed = client.get("/api/admin/plugins").json()
    [p] = listed["plugins"]
    assert (p["id"], p["serverOn"], p["source"], p["error"]) == ("chat", False, "dev", None)
    assert listed["devMode"] is True
    assert client.get("/api/plugins").json() == []  # not on for the server yet

    r = client.put("/api/admin/plugins/chat", json={"on": True, "values": {"token": "s3cret"}}).json()
    assert r["serverOn"] is True and r["values"]["token"] == "" and r["set"]["token"] is True

    [mine] = client.get("/api/plugins").json()
    assert (mine["on"], mine["personal"], mine["whatItUses"]) == (False, True, "The songs you play.")
    assert [f["key"] for f in mine["settings"]] == ["url", "loud"]
    assert not plugin_rows(client)

    got = client.put("/api/plugins/chat/me", json={"on": True, "values": {"url": "https://x/hook", "loud": True}}).json()
    assert got["on"] is True and got["values"] == {"url": "", "loud": True} and got["set"] == {"url": True}
    assert plugin_rows(client)[0]["cards"][0]["title"] == "url set"
    # an empty secret keeps the one there
    client.put("/api/plugins/chat/me", json={"values": {"url": "", "loud": False}})
    assert plugin_rows(client)[0]["cards"][0]["title"] == "url set"

    # sam has their own (nothing set) and sees nothing of the admin's
    [theirs] = sam.get("/api/plugins").json()
    assert theirs["on"] is False and theirs["set"] == {}
    assert not plugin_rows(sam)

    # off for the person: gone at once
    client.put("/api/plugins/chat/me", json={"on": False})
    assert not plugin_rows(client)


def test_admin_only_and_server_off(client):
    sam = setup(client)
    assert sam.get("/api/admin/plugins").status_code == 403
    assert sam.put("/api/admin/plugins/chat", json={"on": True}).status_code == 403
    assert sam.put("/api/admin/plugins/dev-mode", json={"on": False}).status_code == 403
    client.put("/api/admin/plugins/chat", json={"on": True})
    client.put("/api/plugins/chat/me", json={"on": True})
    assert plugin_rows(client)
    client.put("/api/admin/plugins/chat", json={"on": False})
    assert client.get("/api/plugins").json() == [] and not plugin_rows(client)
    assert client.put("/api/plugins/chat/me", json={"on": True}).status_code == 404
    log = client.get("/api/admin/plugins").json()["plugins"][0]["log"]
    assert isinstance(log, list)


def test_settings_are_checked(client):
    setup(client)
    client.put("/api/admin/plugins/chat", json={"on": True})
    assert client.put("/api/plugins/chat/me", json={"values": {"loud": "yes"}}).json()["values"]["loud"] is True
    assert client.put("/api/plugins/missing/me", json={"on": True}).status_code == 404


def test_plugin_icon_route(client):
    """An installed plugin's icon.png, for signed-in people, and nothing else from its folder."""
    sam = setup(client)
    example = Path(__file__).parent.parent / "plugins" / "examples" / "song-of-the-day"
    shutil.copytree(example, client.app.state.cfg.data_dir / "plugins-dev" / "song-of-the-day",
                    ignore=shutil.ignore_patterns("tests", "__pycache__"))
    client.post("/api/admin/plugins/reload")
    client.put("/api/admin/plugins/song-of-the-day", json={"on": True})

    r = client.get("/api/plugin-icons/song-of-the-day")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content == (example / "icon.png").read_bytes()
    assert client.get("/api/plugin-icons/nope").status_code == 404
    assert client.get("/api/plugin-icons/chat").status_code == 404           # no icon.png
    for odd in ("..", "%2E%2E", "song-of-the-day%2Fplugin.toml", "Song-Of-The-Day"):
        assert client.get(f"/api/plugin-icons/{odd}").status_code in (404, 405)
    [mine] = [p for p in client.get("/api/plugins").json() if p["id"] == "song-of-the-day"]
    assert mine["tags"] == ["home"] and mine["icon"] == "/api/plugin-icons/song-of-the-day?v=1.0.0"
    admin = {p["id"]: p for p in client.get("/api/admin/plugins").json()["plugins"]}
    assert admin["song-of-the-day"]["icon"] == "/api/plugin-icons/song-of-the-day?v=1.0.0" and admin["chat"]["icon"] == ""
    assert admin["chat"]["tags"] == []

    # Signed in only; people see the icons of plugins on for the server.
    assert TestClient(client.app).get("/api/plugin-icons/song-of-the-day").status_code == 401
    assert sam.get("/api/plugin-icons/song-of-the-day").status_code == 200
    client.put("/api/admin/plugins/song-of-the-day", json={"on": False})
    assert sam.get("/api/plugin-icons/song-of-the-day").status_code == 404
    assert client.get("/api/plugin-icons/song-of-the-day").status_code == 200  # the admin still sees it in Admin


@pytest.mark.parametrize("homepage", ["javascript:alert(1)", "data:text/html,<b>x</b>", "http://example.test", "https://example.test\\n"])
def test_odd_homepages_are_not_passed_on(client, homepage):
    """A plugin's homepage becomes a link in Admin: only an https address is passed on."""
    setup(client)
    toml = client.app.state.cfg.data_dir / "plugins-dev" / "chat" / "plugin.toml"
    toml.write_text(TOML.replace('what_it_uses = "The songs you play."', f'what_it_uses = "The songs you play."\nhomepage = "{homepage}"'))
    client.post("/api/admin/plugins/reload")
    [p] = client.get("/api/admin/plugins").json()["plugins"]
    assert p["error"] is None and p["homepage"] == ""


def test_https_homepage_is_passed_on(client):
    setup(client)
    toml = client.app.state.cfg.data_dir / "plugins-dev" / "chat" / "plugin.toml"
    toml.write_text(TOML.replace('what_it_uses = "The songs you play."', 'what_it_uses = "The songs you play."\nhomepage = "https://example.test/chat"'))
    client.post("/api/admin/plugins/reload")
    assert client.get("/api/admin/plugins").json()["plugins"][0]["homepage"] == "https://example.test/chat"
