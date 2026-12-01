from shelf.plugins import manifest
from shelf.plugins.grants import effective, missing
from shelf.plugins.state import State
from test_plugins_state import state

BASE = '''
id = "p"
name = "P"
version = "1.0.0"
author = "t"
toolkit = ">=1.0, <2"
summary = "s"
what_it_uses = "w"
'''


def mf(tmp_path, perms=None):
    text = BASE if perms is None else BASE + "permissions = %s\n" % perms
    (tmp_path / "plugin.toml").write_text(text)
    return manifest.read(tmp_path)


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
