"""A private session: its plays still count for the listener (history, Home, stats, mixes) but
nobody else sees them: they aren't scrobbled and plugins aren't told. The listener's own webhooks
still get them (owner's call, 2026-12-03: a webhook is that person's own choice)."""

import asyncio
import sqlite3
import time

from fastapi.testclient import TestClient

from shelf.connect import Hub


def login(client, username="admin", password="hunter2"):
    r = client.post("/api/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text


def two(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    other = TestClient(client.app)
    login(other, "sam", "sam-pass")
    return other


def plays(client):
    with sqlite3.connect(client.app.state.cfg.db_path) as conn:
        return conn.execute("SELECT track_id, user_id, private FROM plays ORDER BY id").fetchall()


def test_a_private_play_is_kept_and_counts_for_you(client):
    login(client)
    tid = client.get("/api/tracks/random?limit=1").json()[0]["id"]
    assert client.post(f"/api/tracks/{tid}/played?private=1").status_code == 200
    assert plays(client) == [(tid, 1, 1)]
    assert [t["id"] for t in client.get("/api/tracks/recent").json()] == [tid]
    assert client.get("/api/home").json()["recent"]  # Recently played on Home
    assert client.get("/api/stats?period=all").json()["topSongs"][0]["id"] == tid
    artist = client.get("/api/artist?name=Band").json()
    assert artist["stats"]["plays"] == 1  # the play counts on the artist page


def test_offline_private_play_keeps_its_time(client):
    login(client)
    tid = client.get("/api/tracks/random?limit=1").json()[0]["id"]
    at = time.time() - 3600
    client.post(f"/api/tracks/{tid}/played?at={at}&private=1")
    assert client.get("/api/tracks/recent").json()[0]["playedAt"] == at
    assert plays(client) == [(tid, 1, 1)]


def test_others_dont_see_private_plays(client):
    sam = two(client)
    ids = [t["id"] for t in client.get("/api/tracks/random?limit=3").json()]
    sam.post(f"/api/tracks/{ids[0]}/played")
    before = sam.get("/api/blend/1").json()
    for t in ids:
        client.post(f"/api/tracks/{t}/played?private=1")

    assert sam.get("/api/activity").json() == []  # nothing to show
    p = sam.get("/api/profile/1").json()
    assert p["topTracks"] == [] and p["topArtists"] == []
    assert client.get("/api/profile/1").json()["topTracks"] == []  # your page shows what others see
    after = sam.get("/api/blend/1").json()
    assert after["match"] == before["match"]
    assert [t["id"] for t in after["tracks"]] == [t["id"] for t in before["tracks"]]

    client.post(f"/api/tracks/{ids[1]}/played")  # a shared play shows, the private ones still don't
    act = sam.get("/api/activity").json()
    assert act[0]["last"]["track"]["id"] == ids[1]
    assert [t["id"] for t in sam.get("/api/profile/1").json()["topTracks"]] == [ids[1]]


def hooked(client, monkeypatch):
    """A webhook for this person's listening (deliveries recorded, not sent), and the plugin
    bridge recorded instead of told."""
    from shelf import webhooks
    delivered, told = [], []
    monkeypatch.setattr(webhooks, "deliver", lambda url, body, event, secret="": delivered.append(event) or "200")
    monkeypatch.setattr(client.app.state.webhooks, "listener", lambda event, data, user_id: told.append(event))
    r = client.post("/api/admin/webhooks", json={"url": "http://127.0.0.1:9/hook", "events": ["played", "playing", "paused"]})
    assert r.status_code == 200, r.text
    return delivered, told


def test_private_plays_go_to_your_webhooks_but_not_scrobbles_or_plugins(client, monkeypatch):
    from shelf import scrobble
    monkeypatch.setattr(scrobble, "check_token", lambda tok: "listener_lb")
    login(client)
    client.patch("/api/me", json={"listenbrainzToken": "good"})
    delivered, told = hooked(client, monkeypatch)
    events = []
    monkeypatch.setattr(client.app.state.plugin_events, "send", lambda *a, **k: events.append(a))
    tid = client.get("/api/tracks/random?limit=1").json()[0]["id"]

    client.post(f"/api/tracks/{tid}/played?private=1")
    client.post(f"/api/tracks/{tid}/skipped?private=1")
    client.app.state.webhooks.drain(5)
    with sqlite3.connect(client.app.state.cfg.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM scrobbles").fetchone()[0] == 0
    assert delivered == ["played"]  # your own hook: your choice
    assert told == [] and events == []  # plugins: nothing

    client.post(f"/api/tracks/{tid}/played")  # an ordinary play goes everywhere, as before
    client.app.state.webhooks.drain(5)
    with sqlite3.connect(client.app.state.cfg.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM scrobbles").fetchone()[0] == 1
    assert delivered == ["played", "played"] and told == ["played"]


def test_a_private_skip_still_counts_for_suggestions(client):
    login(client)
    tid = client.get("/api/tracks/random?limit=1").json()[0]["id"]
    assert client.post(f"/api/tracks/{tid}/skipped?private=1").status_code == 200
    with sqlite3.connect(client.app.state.cfg.db_path) as conn:
        assert conn.execute("SELECT track_id, kind FROM feedback").fetchall() == [(tid, "skip")]


def test_apps_that_send_no_flag_are_unchanged(client):
    sam = two(client)
    tid = client.get("/api/tracks/random?limit=1").json()[0]["id"]
    client.post(f"/api/tracks/{tid}/played")
    client.post(f"/api/tracks/{tid}/played?private=0")
    assert plays(client) == [(tid, 1, 0), (tid, 1, 0)]
    assert sam.get("/api/activity").json()[0]["last"]["track"]["id"] == tid
    assert sam.get("/api/profile/1").json()["topTracks"][0]["plays"] == 2


def test_plugins_reading_history_dont_get_private_plays(client):
    login(client)
    ids = [t["id"] for t in client.get("/api/tracks/random?limit=2").json()]
    client.post(f"/api/tracks/{ids[0]}/played?private=1")
    client.post(f"/api/tracks/{ids[1]}/played")
    lib = client.app.state.plugins.library
    assert [p["song"]["id"] for p in lib.plays(1)] == [ids[1]]


def test_a_shared_smart_playlist_leaves_private_plays_out(client):
    login(client)
    assert client.patch("/api/admin/shares", json={"enabled": True}).status_code == 200
    ids = [t["id"] for t in client.get("/api/tracks/random?limit=2").json()]
    client.post(f"/api/tracks/{ids[0]}/played?private=1")
    client.post(f"/api/tracks/{ids[1]}/played")
    rules = {"conditions": [{"field": "plays", "op": "atLeast", "value": 1}]}
    pid = client.post("/api/playlists", json={"name": "Played", "rules": rules}).json()["id"]
    assert sorted(t["id"] for t in client.get(f"/api/playlists/{pid}").json()["tracks"]) == sorted(ids)  # yours: both
    share = client.post("/api/shares", json={"kind": "playlist", "id": pid}).json()
    info = TestClient(client.app).get(f"{share['path']}/info").json()
    assert [t["id"] for t in info["tracks"]] == [ids[1]]  # a link shows others only the shared play


def test_anonymous_totals_include_private_plays(client):
    """An artist page adds up everyone's plays without saying whose, so a private play counts there
    for everyone (owner's call, 2026-12-03)."""
    sam = two(client)
    before = sam.get("/api/artist?name=Band").json()["stats"]["plays"]
    tid = next(t["id"] for t in client.get("/api/tracks/random?limit=10").json() if t["title"] == "Closer")
    client.post(f"/api/tracks/{tid}/played?private=1")
    page = sam.get("/api/artist?name=Band").json()
    assert page["stats"]["plays"] == before + 1
    assert next(t for t in page["popular"] if t["id"] == tid)["plays"] == 1
    # ...but not when it was played: "Last played 2 minutes ago" would give the listener away.
    assert page["stats"]["lastPlayed"] is None
    assert all(a.get("lastPlayed") is None for a in page["albums"])
    mine = client.get("/api/artist?name=Band").json()  # the listener sees their own
    assert mine["stats"]["lastPlayed"] is not None
    assert any(a.get("lastPlayed") for a in mine["albums"])
    client.post(f"/api/tracks/{tid}/played")  # a shared play shows when, for everyone
    assert sam.get("/api/artist?name=Band").json()["stats"]["lastPlayed"] is not None


def test_plugins_cant_find_private_plays_through_not_played_by(client):
    login(client)
    ids = [t["id"] for t in client.get("/api/tracks/random?limit=2").json()]
    client.post(f"/api/tracks/{ids[0]}/played?private=1")
    client.post(f"/api/tracks/{ids[1]}/played")
    lib = client.app.state.plugins.library
    left = {s["id"] for s in lib.songs(not_played_by=1)}
    assert ids[0] in left and ids[1] not in left


def connect_hub(changes, plays):
    hub = Hub(on_change=lambda event, track, device: changes.append((event, track["id"])),
              on_play=lambda track, device, context: plays.append(track["id"]))

    class Dev:
        id, name = "d1", "Kitchen"

    hub.active, hub.devices = "d1", {"d1": Dev()}
    hub.queue = {"tracks": [{"id": 1, "title": "One"}, {"id": 2, "title": "Two"}]}
    return hub, Dev()


def test_connect_tells_plugins_nothing_of_a_private_session():
    changes, plays = [], []
    hub, dev = connect_hub(changes, plays)
    asyncio.run(hub._state_changed(dev, {"index": 0, "playing": True, "private": True}))
    asyncio.run(hub._state_changed(dev, {"index": 1, "playing": True, "private": True}))
    asyncio.run(hub._state_changed(dev, {"index": 1, "playing": False, "private": True}))
    assert changes == [("playing", 1), ("playing", 2), ("paused", 2)]  # for the webhooks
    assert plays == []  # no plugin cues
    asyncio.run(hub._state_changed(dev, {"index": 0, "playing": True, "private": False}))  # private session off
    assert plays == [1]


def test_a_private_session_on_connect_goes_to_your_webhooks_not_plugins(client, monkeypatch):
    login(client)
    delivered, told = hooked(client, monkeypatch)
    started = []
    monkeypatch.setattr(client.app.state.plugin_events, "play_started", lambda *a: started.append(a))
    songs = client.get("/api/tracks/random?limit=2").json()
    hub = client.app.state.hubs[1] = client.app.state.make_hub(1)

    class Dev:
        id, name = "p", "Phone"

    hub.active, hub.devices = "p", {"p": Dev()}
    asyncio.run(hub._state_changed(Dev(), {"index": 0, "playing": True, "private": True}, {"rev": 1, "tracks": songs}))
    asyncio.run(hub._state_changed(Dev(), {"index": 0, "playing": False, "private": True}))
    client.app.state.webhooks.drain(5)
    assert delivered == ["playing", "paused"] and told == [] and started == []
    asyncio.run(hub._state_changed(Dev(), {"index": 1, "playing": True}))
    client.app.state.webhooks.drain(5)
    assert delivered[-1] == "playing" and told == ["playing"]


def test_the_server_says_it_keeps_private_plays_private(client):
    """New Android apps send private plays only to a server that says so; an older server would
    store them as ordinary, shared and scrobbled plays."""
    assert client.get("/api/session").json()["features"]["privatePlays"] is True
