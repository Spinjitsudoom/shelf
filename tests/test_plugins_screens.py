"""Toolkit 1.3: a plugin may play an overlay when the person opens an album, playlist or artist page."""

import pytest

import shelf.plugins
from shelf.plugins import Plugin
from test_plugins_seams import install, login
from test_plugins_stage2 import two

SCREENS = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.screen_opened(on="playlist")
def playlist(ctx, item):
    ctx.store.set("opened", item["name"])
    return {"overlay": "o.html"} if item["name"] != "Quiet" else None

@plugin.screen_opened(on="artist")
def artist(ctx, item):
    return {"overlay": "../escape.html"}
'''

BROKEN = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.screen_opened(on="playlist")
def playlist(ctx, item):
    raise RuntimeError("oops")
'''


def test_toolkit_is_1_4():
    assert shelf.plugins.TOOLKIT == "1.4"


def test_screen_kinds_are_checked():
    p = Plugin()
    for kind in ("album", "playlist", "artist"):
        p.screen_opened(on=kind)(lambda ctx, item: None)
    with pytest.raises(ValueError):
        p.screen_opened(on="song")
    assert [h.kind for h in p.hooks] == ["screen_opened"] * 3 and not any(h.server for h in p.hooks)


def make_playlist(client, name):
    songs = client.get("/api/tracks/random?limit=2").json()
    return client.post("/api/playlists", json={"name": name, "trackIds": [s["id"] for s in songs]}).json()["id"]


def test_opening_a_playlist_plays_its_overlay(client):
    sam = two(client)
    install(client, "scr", SCREENS, people=(1,))
    assert client.get("/api/plugin-screens").json() == {"on": ["artist", "playlist"]}
    assert sam.get("/api/plugin-screens").json() == {"on": []}   # sam didn't turn it on

    pid = make_playlist(client, "Night drive")
    assert client.post("/api/plugin-screens/playlist", json={"id": pid}).json() == {"plugin": "scr", "overlay": "o.html", "panels": []}
    assert client.app.state.plugins.state.store_get("scr", 1, "opened", None) == "Night drive"

    quiet = make_playlist(client, "Quiet")
    assert client.post("/api/plugin-screens/playlist", json={"id": quiet}).json() == {"panels": []}   # nothing for this one
    artist = client.get("/api/tracks/random?limit=1").json()[0]["artist"]
    assert client.post("/api/plugin-screens/artist", json={"name": artist}).json() == {"panels": []}  # a page outside its folder: dropped
    assert client.post("/api/plugin-screens/album", json={"id": 1}).json() == {"panels": []}          # no hook for albums


def test_only_what_the_person_may_see(client):
    sam = two(client)
    install(client, "scr", SCREENS, people=(1, 2))
    mine = make_playlist(client, "Night drive")
    assert sam.post("/api/plugin-screens/playlist", json={"id": mine}).status_code == 404   # not shared
    assert client.post("/api/plugin-screens/playlist", json={"id": 999999}).status_code == 404
    assert client.post("/api/plugin-screens/song", json={"id": 1}).status_code == 422


def test_a_broken_plugin_just_plays_nothing(client):
    login(client)
    install(client, "broken", BROKEN, people=(1,))
    pid = make_playlist(client, "Night drive")
    assert client.post("/api/plugin-screens/playlist", json={"id": pid}).json() == {"panels": []}
