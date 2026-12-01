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
