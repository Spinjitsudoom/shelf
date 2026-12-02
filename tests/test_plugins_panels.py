"""Toolkit 1.4: panels on album/playlist/artist/Now Playing screens, and sidebar entries."""

import pytest

from shelf.plugins import Plugin
from test_plugins_seams import install, login
from test_plugins_stage2 import two

PANEL = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.panel(on="album", title="Notes")
def notes(ctx, item):
    return {"page": "notes.html"}

@plugin.panel(on="now_playing", title="Now")
def now(ctx, item):
    return {"page": "now.html"}

plugin.sidebar(title="Mine", page="side.html")
'''

BAD = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.panel(on="album", title="None")
def a(ctx, item):
    return None

@plugin.panel(on="playlist", title="Boom")
def b(ctx, item):
    raise RuntimeError("oops")

@plugin.panel(on="artist", title="Out")
def c(ctx, item):
    return {"page": "../escape.html"}
'''

ONE = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.panel(on="album", title="TITLE")
def p(ctx, item):
    return {"page": "p.html"}
'''


def a_track(client):
    return client.get("/api/tracks/random?limit=1").json()[0]


def album_id(client):
    return a_track(client)["albumId"]


def test_panel_kinds_checked():
    p = Plugin()
    with pytest.raises(ValueError):
        p.panel(on="song", title="x")
    for kind in ("album", "playlist", "artist", "now_playing"):
        p.panel(on=kind, title="t")(lambda ctx, item: None)
    p.sidebar(title="S", page="s.html")
    assert [h.kind for h in p.hooks] == ["panel"] * 4 + ["sidebar"]
    assert p.hooks[-1].fn is None and not any(h.server for h in p.hooks)


def test_album_panel_in_screen_answer(client):
    login(client)
    install(client, "pan", PANEL)
    got = client.post("/api/plugin-screens/album", json={"id": album_id(client)}).json()
    (panel,) = got["panels"]
    assert panel["plugin"] == "pan" and panel["name"] == "album" and panel["title"] == "Notes"
    assert panel["page"] == "notes.html" and panel["src"].startswith("/plugins/")
    assert panel["pluginName"] == "pan"  # the manifest name, for the panel header


def test_now_playing_panel(client):
    login(client)
    install(client, "pan", PANEL)
    r = client.post("/api/plugin-screens/now_playing")
    assert r.status_code == 200
    assert [p["page"] for p in r.json()["panels"]] == ["now.html"]
    r = client.post("/api/plugin-screens/now_playing", json={})
    assert [p["title"] for p in r.json()["panels"]] == ["Now"]


def test_at_most_three_in_name_order(client):
    login(client)
    for pid in ("dd", "bb", "aa", "cc"):
        install(client, pid, ONE.replace("TITLE", pid))
    got = client.post("/api/plugin-screens/album", json={"id": album_id(client)}).json()
    assert [p["plugin"] for p in got["panels"]] == ["aa", "bb", "cc"]


def test_hidden_kind_left_out(client):
    login(client)
    install(client, "pan", PANEL)
    body = {"id": album_id(client)}
    assert client.put("/api/plugin-panels/hidden", json={"plugin": "pan", "kind": "album", "hidden": True}).status_code == 200
    assert client.get("/api/plugin-panels/hidden").json() == [{"plugin": "pan", "kind": "album"}]
    assert client.post("/api/plugin-screens/album", json=body).json()["panels"] == []
    assert len(client.post("/api/plugin-screens/now_playing").json()["panels"]) == 1
    client.put("/api/plugin-panels/hidden", json={"plugin": "pan", "kind": "album", "hidden": False})
    assert client.get("/api/plugin-panels/hidden").json() == []
    assert len(client.post("/api/plugin-screens/album", json=body).json()["panels"]) == 1


def test_failed_or_none_means_no_panel(client):
    login(client)
    install(client, "bad", BAD)
    track = a_track(client)
    mine = client.post("/api/playlists", json={"name": "P", "trackIds": [track["id"]]}).json()["id"]
    assert client.post("/api/plugin-screens/album", json={"id": track["albumId"]}).json()["panels"] == []
    assert client.post("/api/plugin-screens/playlist", json={"id": mine}).json()["panels"] == []
    assert client.post("/api/plugin-screens/artist", json={"name": track["artist"]}).json()["panels"] == []


def test_sidebar_listed_only_for_people_with_it_on(client):
    sam = two(client)
    install(client, "pan", PANEL, people=(1,))
    assert client.get("/api/plugin-sidebar").json() == [{"plugin": "pan", "name": "Mine", "title": "Mine", "page": "side.html"}]
    assert sam.get("/api/plugin-sidebar").json() == []


def test_screen_kinds_include_panels(client):
    sam = two(client)
    install(client, "pan", PANEL, people=(1,))
    assert client.get("/api/plugin-screens").json() == {"on": ["album", "now_playing"]}
    assert sam.get("/api/plugin-screens").json() == {"on": []}


def test_forget_clears_hidden(client):
    login(client)
    host = install(client, "pan", PANEL)
    host.state.hide(1, "pan", "album", True)
    assert host.state.hidden(1) == {("pan", "album")}
    host.state.forget("pan")
    assert host.state.hidden(1) == set()


def test_hiding_an_unknown_plugin_is_404(client):
    login(client)
    r = client.put("/api/plugin-panels/hidden", json={"plugin": "nope", "kind": "album", "hidden": True})
    assert r.status_code == 404
    assert client.get("/api/plugin-panels/hidden").json() == []


def test_a_plugin_turned_off_shows_no_panel(client):
    login(client)
    host = install(client, "pan", PANEL)
    body = {"id": album_id(client)}
    assert len(client.post("/api/plugin-screens/album", json=body).json()["panels"]) == 1
    host.state.set_person("pan", 1, on=False)
    assert client.post("/api/plugin-screens/album", json=body).json()["panels"] == []
    assert client.post("/api/plugin-screens/now_playing").json()["panels"] == []
