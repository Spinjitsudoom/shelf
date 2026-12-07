"""The playlists setting (toolkit 1.5): each person ticks their own playlists.

Plugin code gets a list of ids; the apps get the ids as text ("1,3"), so Android apps from before
2.1.5, which read every value as a JSON primitive, keep working."""

from textwrap import dedent

import pytest

from shelf.plugins import TOOLKIT, manifest
from shelf.plugins.manifest import Field, ManifestError

F = Field(key="p", label="Play on", type="playlists")

HEAD = '''
id = "picky"
name = "Picky"
version = "1.0.0"
author = "tests"
toolkit = ">=1.0, <2"
summary = "Picks playlists."
what_it_uses = "Your playlists."
'''

PERSONAL = HEAD + '''
[[settings]]
key = "p"
label = "Play on"
type = "playlists"
default = [1]
'''

CODE = '''
from shelf.plugins import Plugin, HomeRow
plugin = Plugin()

@plugin.home_row("Picked")
def row(ctx):
    return HomeRow(cards=[{"title": repr(ctx.settings["p"]), "subtitle": "", "image": None, "link": None}])
'''


def test_clean_takes_lists_and_strings():
    clean = lambda v: manifest.clean([F], v)["p"]  # noqa: E731
    assert clean({"p": [3, 1, 3, True, 2.0, 2.5, "x"]}) == [3, 1, 2]
    assert clean({"p": "1, 3,,x7"}) == [1, 3, 7]
    assert clean({}) == []
    assert clean({"p": None}) == []
    assert clean({"p": {"a": 1}}) == []
    assert clean({"p": [-4, 0, 5]}) == [5]
    assert len(clean({"p": list(range(1, 601))})) == 500


def parse(tmp_path, text):
    (tmp_path / "plugin.toml").write_text(text)
    return manifest.read(tmp_path)


def test_playlists_not_in_server_settings(tmp_path):
    with pytest.raises(ManifestError, match="each person"):
        parse(tmp_path, HEAD + '''
[[server_settings]]
key = "p"
label = "Play on"
type = "playlists"
''')


def test_field_json_default_is_text(tmp_path):
    [f] = parse(tmp_path, PERSONAL).settings
    assert f.type == "playlists" and f.json()["default"] == ""
    assert manifest.defaults([f]) == {"p": []}


def test_toolkit_is_1_5():
    assert TOOLKIT == "1.5"


def _setup(client):
    assert client.post("/api/login", json={"username": "admin", "password": "hunter2"}).status_code == 200
    folder = client.app.state.cfg.data_dir / "plugins-dev" / "picky"
    folder.mkdir(parents=True)
    (folder / "plugin.toml").write_text(PERSONAL)
    (folder / "plugin.py").write_text(dedent(CODE))
    assert client.put("/api/admin/plugins/dev-mode", json={"on": True}).json()["devMode"] is True
    assert client.put("/api/admin/plugins/picky", json={"on": True}).json()["serverOn"] is True


def _picked(client):
    [row] = [r for r in client.get("/api/home").json()["rows"] if r["kind"] == "plugin"]
    return row["cards"][0]["title"]


def test_apps_get_ids_as_text(client):
    _setup(client)
    [mine] = client.get("/api/plugins").json()
    assert mine["settings"][0]["default"] == "" and mine["values"]["p"] == ""

    got = client.put("/api/plugins/picky/me", json={"on": True, "values": {"p": [4, 2]}}).json()
    assert got["values"]["p"] == "4,2"
    assert _picked(client) == "[4, 2]"

    # what an older Android app sends back: the text it was shown
    got = client.put("/api/plugins/picky/me", json={"values": {"p": "9"}}).json()
    assert got["values"]["p"] == "9"
    assert _picked(client) == "[9]"
    [mine] = client.get("/api/plugins").json()
    assert mine["values"]["p"] == "9"
