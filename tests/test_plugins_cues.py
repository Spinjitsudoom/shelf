"""Toolkit 1.2: play.started (an album, playlist or artist starts playing) and ctx.actions.overlay."""

import asyncio

import shelf.plugins
from shelf.connect import Device, Hub
from shelf.plugins import seams
from shelf.plugins import Plugin
from shelf.plugins.testing import fake_context
from test_plugins_seams import install, login, wait_for
from test_plugins_stage2 import FakeSocket


# ---------- what counts as starting ----------

class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_where_it_plays_from():
    f = seams.played_from
    assert f({"href": "#/playlist/3"}) == {"playlist": 3}
    assert f({"href": "#/album/7?x=1"}) == {"album": 7}
    assert f({"href": "#/artist/Kate%20Bush"}) == {"artist": "Kate Bush"}
    for other in ({"href": "#/mix/daily"}, {"href": "#/album/abc"}, {"href": "#/artist/"}, {"href": None}, {}, None, "x"):
        assert f(other) is None, other


def test_cues():
    clock = Clock()
    cues = seams.Cues(clock)
    pl = {"href": "#/playlist/3"}
    assert cues.playing(1, 10, pl) == {"playlist": 3}           # it starts
    clock.t += 200
    assert cues.playing(1, 11, pl) is None                       # the next song of it
    assert cues.playing(1, 11, pl) is None                       # resumed after a pause
    assert cues.playing(2, 11, pl) == {"playlist": 3}            # someone else is their own
    assert cues.playing(1, 20, {"href": "#/album/7"}) == {"album": 7}   # something else
    assert cues.playing(1, 21, {"href": "#/mix/daily"}) is None  # not an album, playlist or artist
    assert cues.playing(1, 10, pl) == {"playlist": 3}            # back to the playlist
    clock.t += seams.Cues.QUIET + 1
    assert cues.playing(1, 10, pl) is None                       # the same song resumed, much later
    clock.t += seams.Cues.QUIET + 1
    assert cues.playing(1, 12, pl) == {"playlist": 3}            # a new song of it, much later: played again


def test_toolkit_has_cues():
    import shelf.plugins.manifest
    assert shelf.plugins.manifest.toolkit_fits(">=1.2", shelf.plugins.TOOLKIT)
    assert "play.started" in shelf.plugins.PERSONAL_EVENTS


# ---------- the overlay reaches the device playing ----------

def test_hub_overlay_goes_to_the_playing_device_now_and_then():
    hub = Hub()
    a, b = FakeSocket(), FakeSocket()
    hub.devices = {"a": Device("a", a), "b": Device("b", b)}
    assert asyncio.run(hub.overlay("fx", "o.html")) is False     # nothing is playing
    hub.active = "b"
    assert asyncio.run(hub.overlay("fx", "o.html")) is True
    assert b.sent == [{"type": "overlay", "plugin": "fx", "page": "o.html"}] and a.sent == []
    assert asyncio.run(hub.overlay("fx", "o.html")) is False     # not again so soon
    hub._overlay_at -= Hub.OVERLAY_GAP + 1
    assert asyncio.run(hub.overlay("fx", "other.html")) is True


def test_fake_actions_record_overlays():
    plugin = Plugin()

    @plugin.on("play.started")
    def started(ctx, data):
        ctx.actions.overlay("/fx/o.html")

    ctx = fake_context()
    started(ctx, {"from": {"album": 1}})
    assert ctx.done.overlays == ["fx/o.html"]


def test_overlay_pages_stay_in_the_plugin():
    ctx = fake_context()
    for bad in ("../x.html", 5, None):
        try:
            ctx.actions.overlay(bad)
            raise AssertionError(f"{bad!r} was taken")
        except ValueError:
            pass


CUED = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.on("play.started")
def started(ctx, data):
    ctx.store.set("seen", {"from": data["from"], "label": data["label"], "name": data["item"]["name"],
                           "song": data["song"]["id"], "device": data["device"]})
    ctx.actions.overlay("o.html")
'''


def test_a_playlist_starting_plays_the_overlay(client):
    login(client)
    install(client, "cued", CUED, people=(1,))
    songs = client.get("/api/tracks/random?limit=2").json()
    pid = client.post("/api/playlists", json={"name": "Night drive", "trackIds": [s["id"] for s in songs]}).json()["id"]

    hub = client.app.state.hubs[1] = client.app.state.make_hub(1)
    phone = FakeSocket()
    hub.devices["p"] = Device("p", phone)
    hub.active = "p"
    queue = {"rev": 1, "tracks": songs}
    state = {"index": 0, "playing": True, "context": {"label": "Night drive", "href": f"#/playlist/{pid}"}}
    asyncio.run(hub._state_changed(hub.devices["p"], state, queue))

    assert wait_for(lambda: {"type": "overlay", "plugin": "cued", "page": "o.html"} in phone.sent)
    seen = client.app.state.plugins.state.store_get("cued", 1, "seen", None)
    assert seen == {"from": {"playlist": pid}, "label": "Night drive", "name": "Night drive",
                    "song": songs[0]["id"], "device": hub.devices["p"].name}

    phone.sent.clear()
    asyncio.run(hub._state_changed(hub.devices["p"], {**state, "index": 1}, None))   # the next song: no cue
    asyncio.run(asyncio.sleep(0.3))
    assert not [m for m in phone.sent if m.get("type") == "overlay"]


def test_a_playlist_you_cant_see_has_no_cue(client):
    login(client)
    install(client, "cued", CUED, people=(1,))
    song = client.get("/api/tracks/random?limit=1").json()
    hub = client.app.state.hubs[1] = client.app.state.make_hub(1)
    phone = FakeSocket()
    hub.devices["p"] = Device("p", phone)
    hub.active = "p"
    state = {"index": 0, "playing": True, "context": {"label": "?", "href": "#/playlist/9999"}}
    asyncio.run(hub._state_changed(hub.devices["p"], state, {"rev": 1, "tracks": song}))
    asyncio.run(asyncio.sleep(0.3))
    assert not [m for m in phone.sent if m.get("type") == "overlay"]
