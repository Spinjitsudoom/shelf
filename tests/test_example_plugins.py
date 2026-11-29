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
