"""Toolkit 1.4: a plugin from a newer Shelf still loads here; what's unknown is skipped."""

import pytest

import shelf.plugins
from shelf.plugins import Plugin, seams, supports, toolkit_at_least
from shelf.plugins.testing import fake_context
from test_plugins_seams import install


def test_toolkit_is_1_4():
    assert shelf.plugins.TOOLKIT == "1.5"


def test_unknown_event_is_skipped():
    p = Plugin()
    fn = lambda ctx, data: None
    assert p.on("song.teleported")(fn) is fn
    assert p.hooks == [] and p.skipped == ["song.teleported"]


def test_unknown_hook_is_skipped():
    p = Plugin()

    @p.future_thing(on="x")
    def fn(ctx):
        return 1

    assert fn(None) == 1 and "future_thing" in p.skipped and p.hooks == []


def test_dunder_and_private_still_raise():
    p = Plugin()
    with pytest.raises(AttributeError):
        p.__nope__
    with pytest.raises(AttributeError):
        p._private


def test_copy_and_pickle_work():
    import copy
    import pickle
    p = Plugin()
    assert copy.deepcopy(p).hooks == [] and pickle.loads(pickle.dumps(p)).skipped == []


def test_supports():
    assert supports("on") and supports("home_row") and supports("song.played") and supports("library.scanned")
    assert not supports("future_thing") and not supports("_add")


def test_toolkit_at_least():
    assert toolkit_at_least("1.3") and toolkit_at_least("1.5")
    assert not toolkit_at_least("1.6")


def test_skipped_logged_on_load(client):
    host = install(client, "newer", '''
        from shelf.plugins import Plugin
        plugin = Plugin()
        plugin.on("x.y")(lambda ctx, data: None)
        plugin.future_thing()(lambda ctx: None)
    ''')
    assert host.get("newer").plugin is not None
    lines = [l["message"] for l in host.state.logs("newer")]
    assert lines.count("needs a newer Shelf: x.y") == 1
    assert lines.count("needs a newer Shelf: future_thing") == 1


def test_unknown_answer_keys_ignored():
    assert seams.action_answer(None, {"message": "hi", "sparkles": 1}) == {"message": "hi"}


def test_fake_library_playlist_for():
    ctx = fake_context(permissions=["history"], playlists=[{"id": 7, "name": "Mine"}])
    assert ctx.library.playlist_for(7) == {"id": 7, "name": "Mine"}
    assert ctx.library.playlist_for(8) is None


def test_bare_unknown_hook_keeps_the_function():
    p = Plugin()

    @p.future_thing
    def fn(ctx):
        return 5

    assert fn(None) == 5 and p.skipped == ["future_thing"] and p.hooks == []


def test_job_on_unknown_event_is_skipped():
    p = Plugin()
    fn = lambda ctx: None
    assert p.job(on="future.event")(fn) is fn
    assert p.hooks == [] and p.skipped == ["future.event"]
    with pytest.raises(ValueError):
        p.job()
    with pytest.raises(ValueError):
        p.job(every="bogus")
