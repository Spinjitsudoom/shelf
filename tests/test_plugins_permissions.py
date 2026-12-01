import pytest

from shelf.plugins import PERMISSIONS, PERMISSION_TEXT, RESERVED_PERMISSIONS
from shelf.plugins import manifest
from shelf.plugins.grants import effective, missing
from shelf.plugins.manifest import ManifestError
from test_plugins_state import state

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


def test_forget_clears_grants(tmp_path):
    s = state(tmp_path)
    s.grant("p", 1, ["network"])
    s.forget("p")
    assert s.granted("p", 1) is None


# ---- Task 3: ctx refuses what a plugin wasn't allowed ----

from shelf.plugins.testing import fake_context, song as make_song
import shelf.plugins
from test_plugins_seams import install, login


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
    for call in (ctx.library.plays, ctx.library.likes, ctx.library.playlists, lambda: ctx.library.playlist_for(1, 1)):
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
    assert client.post("/api/plugin-screens/playlist", json={"id": pid}).json() == {"plugin": "ovl", "overlay": "o.html"}
    (folder / "plugin.toml").write_text((folder / "plugin.toml").read_text() + 'permissions = []\n')
    host.reload("ovl")
    assert host.get("ovl").error is None
    assert client.post("/api/plugin-screens/playlist", json={"id": pid}).json() == {}
