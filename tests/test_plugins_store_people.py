"""Everyone installs from the store for themselves; the server keeps one copy of the files."""

from fastapi.testclient import TestClient

from test_plugins_seams import login
from test_plugins_store import FakeStore, a_zip, toml

PERSONAL = """from shelf.plugins import Plugin, HomeRow
plugin = Plugin()

@plugin.home_row("Hi")
def hi(ctx):
    return None
"""
EVERYONE = """from shelf.plugins import Plugin
plugin = Plugin()

@plugin.lyrics
def words(ctx, song):
    return None
"""


def setup(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    fake = FakeStore()
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml("hello"), "plugin.py": PERSONAL}))
    fake.add("lyr", "1.0.0", a_zip({"plugin.toml": toml("lyr"), "plugin.py": EVERYONE}))
    s = client.app.state.plugin_store
    s.url, s._fetch = "https://store.test/index.json", fake.fetch
    return sam, fake, s


def mine(c):
    return {p["id"]: p for p in c.get("/api/plugins/store").json()["plugins"]}


def test_two_people_one_copy(client):
    sam, fake, s = setup(client)
    got = sam.get("/api/plugins/store").json()
    assert got["mayInstall"] is True and got["admin"] is False
    assert mine(sam)["hello"]["mine"] is False

    assert sam.post("/api/plugins/store/hello/install").status_code == 200
    downloads = len([u for u in fake.asked if u.endswith(".zip")])
    assert mine(sam)["hello"]["mine"] is True and mine(client)["hello"]["mine"] is False
    assert [p["id"] for p in sam.get("/api/plugins").json()] == ["hello"]
    assert client.get("/api/plugins").json() == []  # not the admin's until they get it too

    client.post("/api/plugins/store/hello/install")
    assert len([u for u in fake.asked if u.endswith(".zip")]) == downloads  # the same files, reused
    assert mine(client)["hello"]["mine"] is True

    # Removing: the files stay while someone still has it, and go with the last one.
    client.put("/api/plugins/hello/me", json={"values": {}})  # (settings kept through all this)
    assert sam.delete("/api/plugins/store/hello/mine").status_code == 200
    assert mine(sam)["hello"]["mine"] is False and s.installed("hello") == "1.0.0"
    client.delete("/api/plugins/store/hello/mine")
    assert s.installed("hello") is None and client.app.state.plugins.get("hello") is None
    assert sam.delete("/api/plugins/store/hello/mine").status_code == 404


def test_plugins_for_everyone_are_for_admins(client):
    sam, fake, s = setup(client)
    r = sam.post("/api/plugins/store/lyr/install")
    assert r.status_code == 403 and "only an admin" in r.json()["detail"]
    assert s.installed("lyr") is None  # nothing left behind
    assert mine(sam)["lyr"]["everyone"] is True  # learnt: the store says an admin installs it
    assert client.post("/api/plugins/store/lyr/install").status_code == 200
    assert mine(sam)["lyr"]["mine"] is True and mine(sam)["lyr"]["everyone"] is True
    assert sam.delete("/api/plugins/store/lyr/mine").status_code == 403  # an admin removes it, in Admin


def test_the_admin_can_stop_people_installing(client):
    sam, fake, s = setup(client)
    assert client.get("/api/admin/plugins").json()["peopleInstall"] is True
    client.put("/api/admin/plugins/store/people", json={"on": False})
    assert sam.get("/api/plugins/store").json()["mayInstall"] is False
    assert sam.post("/api/plugins/store/hello/install").status_code == 403
    assert client.post("/api/plugins/store/hello/install").status_code == 200  # admins still can
    assert sam.put("/api/plugins/hello/me", json={"on": True}).status_code == 403  # nor by the switch
    assert sam.put("/api/admin/plugins/store/people", json={"on": True}).status_code == 403


def test_a_plugin_the_admin_turned_off_stays_off(client):
    sam, fake, s = setup(client)
    client.post("/api/plugins/store/hello/install")
    client.put("/api/admin/plugins/hello", json={"on": False})
    r = sam.post("/api/plugins/store/hello/install")
    assert r.status_code == 403 and "turned this plugin off" in r.json()["detail"]


def test_only_admins_see_updates(client):
    sam, fake, s = setup(client)
    client.post("/api/plugins/store/hello/install")
    fake.add("hello", "1.1.0", a_zip({"plugin.toml": toml("hello", version="1.1.0"), "plugin.py": PERSONAL}))
    s.index(fresh=True)
    assert mine(client)["hello"]["update"] is True
    assert mine(sam)["hello"]["update"] is False
    sam.post("/api/plugins/store/hello/install")
    assert s.installed("hello") == "1.0.0"  # someone else's install reuses, it doesn't update


def test_themes_are_each_persons(client):
    sam, fake, s = setup(client)
    folder_zip = a_zip({"plugin.toml": toml("night"), "plugin.py": "from shelf.plugins import Plugin\nplugin = Plugin()\n",
                        "theme.toml": 'name = "Night"\n[dark]\ntray = "#000000"\n'})
    fake.add("night", "1.0.0", folder_zip)
    sam.post("/api/plugins/store/night/install")
    assert [t["plugin"] for t in sam.get("/api/plugin-themes").json()] == ["night"]
    assert client.get("/api/plugin-themes").json() == []
