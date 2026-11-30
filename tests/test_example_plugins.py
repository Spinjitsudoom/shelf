import shutil
from pathlib import Path

from shelf.db import session, set_meta

EXAMPLES = Path(__file__).parent.parent / "plugins" / "examples"


def login(client):
    assert client.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200


def test_the_examples_load_and_song_of_the_day_shows_on_home(client):
    login(client)
    cfg = client.app.state.cfg
    for example in EXAMPLES.iterdir():
        shutil.copytree(example, cfg.data_dir / "plugins-dev" / example.name, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    assert client.put("/api/admin/plugins/dev-mode", json={"on": True}).status_code == 200
    plugins = {p["id"]: p for p in client.get("/api/admin/plugins").json()["plugins"]}
    assert set(plugins) == {"song-of-the-day", "discord-channel", "lyrics-ovh", "midnight"}
    assert all(p["error"] is None for p in plugins.values()), plugins
    assert plugins["lyrics-ovh"]["personal"] is False and plugins["lyrics-ovh"]["serverParts"] is True
    assert plugins["lyrics-ovh"]["values"] == {"online": True}  # its defaults show until changed

    client.put("/api/admin/plugins/song-of-the-day", json={"on": True})
    client.put("/api/plugins/song-of-the-day/me", json={"on": True})
    [row] = [r for r in client.get("/api/home").json()["rows"] if r["kind"] == "plugin"]
    assert row["title"] == "Song of the day" and len(row["songs"]) == 1

    # Discord, turned on with no address: plays send nothing (and nothing fails)
    client.put("/api/admin/plugins/discord-channel", json={"on": True})
    client.put("/api/plugins/discord-channel/me", json={"on": True})
    song = client.get("/api/tracks/random?limit=1").json()[0]
    client.post(f"/api/tracks/{song['id']}/played")
    assert client.post("/api/plugins/discord-channel/test").json() == {"sent": False}


def test_the_template_works_in_shelf(client):
    """plugins/template/my-plugin, as a developer would start from it."""
    login(client)
    cfg = client.app.state.cfg
    shutil.copytree(EXAMPLES.parent / "template" / "my-plugin", cfg.data_dir / "plugins-dev" / "my-plugin",
                    ignore=shutil.ignore_patterns("tests", "__pycache__"))
    client.put("/api/admin/plugins/dev-mode", json={"on": True})
    client.put("/api/admin/plugins/my-plugin", json={"on": True})
    client.put("/api/plugins/my-plugin/me", json={"on": True})
    song = client.get("/api/tracks/random?limit=1").json()[0]
    r = client.post("/api/plugin-actions/my-plugin/keep", json={"on": "song", "id": song["id"]}).json()
    assert r["message"] == f"“{song['title']}” is in your list"
    assert [s["id"] for s in client.get("/api/plugins/my-plugin/kept").json()["songs"]] == [song["id"]]
    assert "Songs to come back to" in client.get("/plugins/my-plugin/index.html").text
    me = client.get("/api/plugins").json()[0]
    assert me["pages"] == ["index.html"] and me["settings"][0]["key"] == "how_many"


def test_every_example_and_the_template_has_an_image_and_tags():
    from shelf.plugins import manifest
    folders = [*EXAMPLES.iterdir(), EXAMPLES.parent / "template" / "my-plugin"]
    assert len(folders) == 5
    for folder in folders:
        assert manifest.icon_problem(folder) is None, (folder.name, manifest.icon_problem(folder))
        assert manifest.read(folder).tags, folder.name
