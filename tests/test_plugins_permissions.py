import pytest

import shelf.plugins
from shelf.plugins import PERMISSIONS, PERMISSION_TEXT, RESERVED_PERMISSIONS
from shelf.plugins import grants as plugin_grants
from shelf.plugins import manifest
from shelf.plugins.grants import effective, missing
from shelf.plugins.manifest import ManifestError
from shelf.plugins.testing import fake_context, song as make_song
from test_plugins_seams import install, login
from test_plugins_stage2 import two
from test_plugins_state import state
from test_plugins_store import FakeStore, a_zip, toml as store_toml

BASE = '''
id = "p"
name = "P"
version = "1.0.0"
author = "someone"
toolkit = ">=1.0, <2"
'''


def load(tmp_path, extra=""):
    (tmp_path / "plugin.toml").write_text(BASE + extra, encoding="utf-8")
    return manifest.read(tmp_path)


def test_permissions_read(tmp_path):
    m = load(tmp_path, 'permissions = ["network", "History", "network"]')
    assert m.permissions == ["network", "history"]
    assert not m.legacy
    assert m.wants == {"network", "history"}


def test_no_key_is_legacy(tmp_path):
    m = load(tmp_path)
    assert m.legacy and m.permissions == []
    assert m.wants == set(PERMISSIONS)


def test_unknown_and_reserved_kept_but_grant_nothing(tmp_path):
    m = load(tmp_path, 'permissions = ["import", "teleport"]')
    assert m.permissions == ["import", "teleport"]
    assert m.wants == frozenset()


def test_bad_shape(tmp_path):
    for bad in ('permissions = "network"', "permissions = [1]", 'permissions = ["no way"]'):
        with pytest.raises(ManifestError, match="permissions"):
            load(tmp_path, bad)


def test_constants():
    assert PERMISSIONS == ("history", "my_music", "playback", "overlay", "network")
    assert RESERVED_PERMISSIONS == ("edit_library", "import", "outside_links")
    assert set(PERMISSION_TEXT) == set(PERMISSIONS)


def mf(tmp_path, perms=None):
    return load(tmp_path, "" if perms is None else "permissions = %s\n" % perms)


def test_grant_roundtrip(tmp_path):
    s = state(tmp_path)
    s.grant("p", 1, ["network"])
    assert s.granted("p", 1) == {"network"}
    assert s.granted("p", 2) is None
    s.grant("p", 1, [])
    assert s.granted("p", 1) == frozenset()


def test_effective_rules(tmp_path):
    s = state(tmp_path)
    legacy = mf(tmp_path)
    assert effective(legacy, s, "p", 1) == {"history", "my_music", "playback", "overlay", "network"}
    assert missing(legacy, s, "p", 1) == []
    m = mf(tmp_path, '["network", "playback"]')
    assert effective(m, s, "p", 1) == frozenset()
    s.grant("p", 1, ["network"])
    assert effective(m, s, "p", 1) == {"network"}
    assert missing(m, s, "p", 1) == ["playback"]
    s.grant("p", 0, ["playback", "network"])
    assert effective(m, s, "p", None) == {"network", "playback"}


def test_existing_users_keep_legacy_rights(tmp_path):
    s = state(tmp_path)
    m = mf(tmp_path, '["network"]')
    s.set_person("p", 1, on=True)
    assert effective(m, s, "p", 1) == {"network"}
    assert missing(m, s, "p", 1) == []
    assert effective(m, s, "p", 2) == frozenset()
    s.set_server("p", on=True)
    assert effective(m, s, "p", None) == {"network"}


def test_legacy_rights_are_frozen(tmp_path, monkeypatch):
    """A permission added later is never handed to legacy plugins or old turn-ons with no row."""
    from shelf.plugins import LEGACY_PERMISSIONS
    assert LEGACY_PERMISSIONS == ("history", "my_music", "playback", "overlay", "network")
    monkeypatch.setattr(shelf.plugins, "PERMISSIONS", PERMISSIONS + ("edit_library",))
    s = state(tmp_path)
    legacy = mf(tmp_path)
    assert legacy.wants == set(LEGACY_PERMISSIONS)
    s.set_person("p", 1, on=True)
    assert "edit_library" not in effective(legacy, s, "p", 1)
    m = mf(tmp_path, '["network", "edit_library"]')
    assert m.wants == {"network", "edit_library"}
    assert effective(m, s, "p", 1) == {"network"}       # old turn-on, no row: legacy set only
    s.set_server("p", on=True)
    assert effective(m, s, "p", None) == {"network"}
    s.grant("p", 1, ["network", "edit_library"])        # approved explicitly: then it counts
    assert effective(m, s, "p", 1) == {"network", "edit_library"}


def test_forget_clears_grants(tmp_path):
    s = state(tmp_path)
    s.grant("p", 1, ["network"])
    s.forget("p")
    assert s.granted("p", 1) is None


# ---- Task 3: ctx refuses what a plugin wasn't allowed ----


def test_http_needs_network():
    ctx = fake_context(permissions=[])
    with pytest.raises(PermissionError, match='needs the "network" permission'):
        ctx.http.get("https://example.com")
    with pytest.raises(PermissionError, match='test needs the "network" permission: add it to plugin.toml'):
        ctx.http.post("https://example.com", json={})
    assert fake_context(permissions=["network"], answers={"https://e": (200, "ok")}).http.get("https://e/x").status == 200


def test_history_guarded():
    plays = [{"song": make_song(1, "A", "B"), "at": 5.0}]
    ctx = fake_context(permissions=[], plays=plays)
    for call in (ctx.library.plays, ctx.library.likes, ctx.library.playlists, lambda: ctx.library.playlist_for(1)):
        with pytest.raises(PermissionError, match='needs the "history" permission'):
            call()
    assert fake_context(permissions=["history"], plays=plays).library.plays()


def test_my_music_guarded():
    ctx = fake_context(permissions=["history"])
    for call in (lambda: ctx.actions.make_playlist("x", [1]), lambda: ctx.actions.add_to_playlist(1, [1]),
                 lambda: ctx.actions.like(1)):
        with pytest.raises(PermissionError, match='needs the "my_music" permission'):
            call()
    ok = fake_context(permissions=["my_music"])
    ok.actions.like(1)
    assert ok.done.liked


def test_overlay_guarded():
    with pytest.raises(PermissionError, match='needs the "overlay" permission'):
        fake_context(permissions=[]).actions.overlay("o.html")
    fake_context(permissions=["overlay"]).actions.overlay("o.html")


def test_reading_songs_is_free():
    ctx = fake_context(permissions=[], songs=[make_song(1, "A", "B")])
    assert ctx.library.songs() and ctx.library.song(1) and ctx.library.search("A")
    ctx.actions.message("hi")


def test_ctx_toolkit():
    assert fake_context().toolkit == shelf.plugins.TOOLKIT
    assert fake_context().permissions == frozenset(PERMISSIONS)


OVERLAY = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.screen_opened(on="playlist")
def playlist(ctx, item):
    return {"overlay": "o.html"}
'''


def test_overlay_answer_dropped_without_permission(client):
    login(client)
    host = install(client, "ovl", OVERLAY, people=(1,))
    folder = client.app.state.cfg.data_dir / "plugins-dev" / "ovl"
    songs = client.get("/api/tracks/random?limit=2").json()
    pid = client.post("/api/playlists", json={"name": "N", "trackIds": [s["id"] for s in songs]}).json()["id"]
    assert client.post("/api/plugin-screens/playlist", json={"id": pid}).json() == {"plugin": "ovl", "overlay": "o.html", "panels": []}
    (folder / "plugin.toml").write_text((folder / "plugin.toml").read_text() + 'permissions = []\n')
    host.reload("ovl")
    assert host.get("ovl").error is None
    assert client.post("/api/plugin-screens/playlist", json={"id": pid}).json() == {"panels": []}


def test_library_is_an_allow_list_and_playlist_is_bound_to_the_person():
    ctx = fake_context()
    with pytest.raises(AttributeError):
        ctx.library.db
    asked = []
    from shelf.plugins.context import _PersonLibrary
    class Lib:
        def playlist_for(self, user_id, pid):
            asked.append((user_id, pid))
            return {"id": pid}
    lib = _PersonLibrary(Lib(), 7, frozenset({"history"}), "p")
    assert lib.playlist_for(3) == {"id": 3} and asked == [(7, 3)]
    assert _PersonLibrary(Lib(), None, frozenset({"history"}), "p").playlist_for(3) is None


def test_http_fails_closed():
    from shelf.plugins.context import Http
    with pytest.raises(PermissionError):
        Http().get("https://example.com")


def test_action_answer_drops_only_overlay():
    from shelf.plugins.seams import action_answer
    class Lib:
        def song(self, i):
            return {"id": i}
    answer = {"overlay": "o.html", "songs": [1], "open": {"album": 1}}
    out = action_answer(Lib(), answer, frozenset({"history"}))
    assert "overlay" not in out and out["songs"] == [{"id": 1}]
    assert out.get("open") == answer["open"]
    assert action_answer(Lib(), answer, None)["overlay"] == "o.html"


def test_server_part_uses_the_server_grant(client):
    login(client)
    host = install(client, "srv", OVERLAY, people=(1,))
    folder = client.app.state.cfg.data_dir / "plugins-dev" / "srv"
    (folder / "plugin.toml").write_text((folder / "plugin.toml").read_text() + 'permissions = ["network", "overlay"]\n')
    host.reload("srv")
    host.state.grant("srv", 0, ["network"])
    ctx = host.context("srv", None)
    assert ctx.permissions == frozenset({"network"})


# ---- Task 5: turning on, installing and the admin's switches ask for approval ----


ROW = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.home_row("Hi")
def hi(ctx):
    return None
'''

LYRICS = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.lyrics
def words(ctx, song):
    return None
'''


def declare(client, pid, perms):
    """Give a dev plugin a permissions line (or take it away with None) and load it again."""
    host = client.app.state.plugins
    toml_file = client.app.state.cfg.data_dir / "plugins-dev" / pid / "plugin.toml"
    lines = [l for l in toml_file.read_text().splitlines() if not l.startswith("permissions")]
    if perms is not None:
        lines.append("permissions = %s" % perms)
    toml_file.write_text("\n".join(lines) + "\n")
    host.reload(pid)
    assert host.get(pid).error is None
    return host


def mine_item(c, pid):
    return next(p for p in c.get("/api/plugins").json() if p["id"] == pid)


def needs(r):
    return [n["name"] for n in r.json()["detail"]["needs"]]


def test_turn_on_needs_approval(client):
    login(client)
    install(client, "pn", ROW, people=())
    host = declare(client, "pn", '["network"]')
    r = client.put("/api/plugins/pn/me", json={"on": True})
    assert r.status_code == 409
    assert r.json()["detail"] == {"needs": [{"name": "network", "text": PERMISSION_TEXT["network"]}], "plugin": "pn", "name": "pn"}
    assert host.state.person("pn", 1)[0] is False
    r = client.put("/api/plugins/pn/me", json={"on": True, "approve": ["network", "history"]})
    assert r.status_code == 200 and r.json()["on"] is True
    assert host.state.granted("pn", 1) == {"network"}  # only what it asks for
    assert r.json()["permissions"] == [{"name": "network", "text": PERMISSION_TEXT["network"]}]
    assert r.json()["legacy"] is False and r.json()["wants"] == []
    # Off and on again: what was approved is remembered.
    client.put("/api/plugins/pn/me", json={"on": False})
    assert client.put("/api/plugins/pn/me", json={"on": True}).status_code == 200


def test_legacy_needs_no_approval(client):
    login(client)
    host = install(client, "old", ROW, people=())
    r = client.put("/api/plugins/old/me", json={"on": True})
    assert r.status_code == 200 and r.json()["on"] is True
    assert r.json()["legacy"] is True and [p["name"] for p in r.json()["permissions"]] == list(PERMISSIONS)
    assert host.state.granted("old", 1) == set(PERMISSIONS)  # a row, so an update can't take it away


def test_update_asks_for_more(client):
    login(client)
    install(client, "old", ROW, people=())
    assert client.put("/api/plugins/old/me", json={"on": True}).status_code == 200
    declare(client, "old", '["network", "playback"]')
    item = mine_item(client, "old")
    assert item["on"] is True and item["legacy"] is False and item["wants"] == []  # legacy users keep it all

    install(client, "dec", ROW, people=())
    host = declare(client, "dec", '["network"]')
    assert client.put("/api/plugins/dec/me", json={"on": True, "approve": ["network"]}).status_code == 200
    declare(client, "dec", '["network", "playback"]')
    item = mine_item(client, "dec")
    assert item["on"] is True and item["wants"] == [{"name": "playback", "text": PERMISSION_TEXT["playback"]}]
    assert plugin_grants.effective(host.get("dec").manifest, host.state, "dec", 1) == {"network"}  # nothing silently granted
    r = client.put("/api/plugins/dec/me", json={"on": True})  # already on: no 409, still asks
    assert r.status_code == 200 and [w["name"] for w in r.json()["wants"]] == ["playback"]
    r = client.put("/api/plugins/dec/me", json={"approve": ["playback"]})
    assert r.status_code == 200 and r.json()["wants"] == [] and r.json()["on"] is True
    assert host.state.granted("dec", 1) == {"network", "playback"}


def store_with(client, perms):
    fake = FakeStore()
    extra = "" if perms is None else "permissions = %s\n" % perms
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": store_toml("hello") + extra, "plugin.py": ROW}))
    fake.add("lyr", "1.0.0", a_zip({"plugin.toml": store_toml("lyr") + extra, "plugin.py": LYRICS}))
    s = client.app.state.plugin_store
    s.url, s._fetch = "https://store.test/index.json", fake.fetch
    return s


def test_store_install_needs_approval(client):
    sam = two(client)
    s = store_with(client, '["network"]')
    host = client.app.state.plugins
    r = sam.post("/api/plugins/store/hello/install")
    assert r.status_code == 409 and needs(r) == ["network"] and r.json()["detail"]["plugin"] == "hello"
    assert s.installed("hello") is None  # downloaded for nobody: gone
    r = sam.post("/api/plugins/store/hello/install", json={"approve": ["network"]})
    assert r.status_code == 200
    assert {p["id"]: p for p in r.json()["plugins"]}["hello"]["mine"] is True
    assert host.state.granted("hello", 2) == {"network"}
    # Someone else installing the copy already here is asked too, and nothing is removed.
    r = client.post("/api/plugins/store/hello/install")
    assert r.status_code == 409 and s.installed("hello") == "1.0.0"
    assert host.state.person("hello", 1)[0] is False


def test_admin_store_install_needs_approval(client):
    login(client)
    s = store_with(client, '["network", "history"]')
    host = client.app.state.plugins
    r = client.post("/api/admin/plugins/store/lyr/install")
    assert r.status_code == 409 and needs(r) == ["history", "network"]
    assert s.installed("lyr") is None and host.state.server("lyr")[0] is False
    r = client.post("/api/admin/plugins/store/lyr/install", json={"approve": ["history", "network"]})
    assert r.status_code == 200 and host.state.server("lyr")[0] is True
    assert host.state.granted("lyr", 0) == {"history", "network"}
    # A plugin with only personal parts: the admin's own turn-on is the admin's own grant.
    assert client.post("/api/admin/plugins/store/hello/install").status_code == 409
    r = client.post("/api/admin/plugins/store/hello/install", json={"approve": ["history", "network"]})
    assert r.status_code == 200 and host.state.person("hello", 1)[0] is True
    assert host.state.granted("hello", 1) == {"history", "network"}
    assert host.state.granted("hello", 0) == frozenset()  # the server row never grants by default


def test_admin_approval_is_server_row_only(client):
    login(client)
    host = install(client, "srvp", LYRICS, people=())
    host.state.set_server("srvp", on=False)
    declare(client, "srvp", '["history", "network"]')
    r = client.put("/api/admin/plugins/srvp", json={"on": True})
    assert r.status_code == 409 and needs(r) == ["history", "network"] and host.state.server("srvp")[0] is False
    r = client.put("/api/admin/plugins/srvp", json={"on": True, "approve": ["history", "network"]})
    assert r.status_code == 200 and r.json()["serverOn"] is True
    assert host.state.granted("srvp", 0) == {"history", "network"}
    m = host.get("srvp").manifest
    assert plugin_grants.missing(m, host.state, "srvp", 2) == ["history", "network"]  # never another person's data
    assert r.json()["permissions"] == [{"name": n, "text": PERMISSION_TEXT[n]} for n in ("history", "network")]
    assert r.json()["legacy"] is False and r.json()["wants"] == []
    # An update asking for more: the admin sees "wants to" and allows it.
    declare(client, "srvp", '["history", "network", "overlay"]')
    item = next(p for p in client.get("/api/admin/plugins").json()["plugins"] if p["id"] == "srvp")
    assert item["serverOn"] is True and [w["name"] for w in item["wants"]] == ["overlay"]
    r = client.put("/api/admin/plugins/srvp", json={"approve": ["overlay"]})
    assert r.status_code == 200 and r.json()["wants"] == []
    assert host.state.granted("srvp", 0) == {"history", "network", "overlay"}


def test_admin_switch_for_personal_plugins_asks_nothing(client):
    login(client)
    host = install(client, "pers", ROW, people=())
    host.state.set_server("pers", on=False)
    declare(client, "pers", '["network"]')
    r = client.put("/api/admin/plugins/pers", json={"on": True})
    assert r.status_code == 200 and r.json()["serverOn"] is True
    assert host.state.granted("pers", 0) == frozenset()  # written, so the old no-row rule never applies


def test_store_never_turns_anything_on_by_itself(client):
    login(client)
    s = store_with(client, '["network"]')
    host = client.app.state.plugins
    assert s.install("lyr") == "1.0.0"
    assert host.state.server("lyr")[0] is False  # the caller turns it on, after approval
    s.remove("lyr", data=True)
    # Removed between the update check and the update: nothing comes back, nothing turns on.
    s.updates = lambda ask=True: {"lyr": "1.0.0"}
    s.set_auto(True)
    assert s.check() == []
    assert s.installed("lyr") is None and host.state.server("lyr")[0] is False


def test_reinstall_with_the_server_still_on_asks(client):
    login(client)
    s = store_with(client, '["network", "history"]')
    host = client.app.state.plugins
    host.state.set_server("lyr", on=True)  # left on by an earlier install, with nothing recorded
    r = client.post("/api/admin/plugins/store/lyr/install")
    assert r.status_code == 409 and needs(r) == ["history", "network"] and s.installed("lyr") is None
    r = client.post("/api/admin/plugins/store/lyr/install", json={"approve": ["network"]})
    assert r.status_code == 409
    assert client.post("/api/admin/plugins/store/lyr/install", json={"approve": ["history", "network"]}).status_code == 200
    assert host.state.granted("lyr", 0) == {"history", "network"}
    # Removed and installed again: what was approved is remembered, and the row stays.
    client.delete("/api/admin/plugins/lyr")
    assert client.post("/api/admin/plugins/store/lyr/install").status_code == 200
    assert host.state.granted("lyr", 0) == {"history", "network"}
    # The same for a person whose switch stayed on after an admin removed the files.
    sam = two(client)
    host.state.set_person("hello", 2, on=True)
    r = sam.post("/api/plugins/store/hello/install")
    assert r.status_code == 409 and needs(r) == ["history", "network"] and s.installed("hello") is None


def test_server_row_for_personal_plugins_is_empty(client):
    login(client)
    host = install(client, "pers2", ROW, people=())  # on for the server with no row: an old turn-on
    declare(client, "pers2", '["network"]')
    assert plugin_grants.effective(host.get("pers2").manifest, host.state, "pers2", None) == {"network"}
    assert client.put("/api/admin/plugins/pers2", json={"on": True}).status_code == 200
    assert host.state.granted("pers2", 0) == frozenset()
