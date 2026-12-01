import pytest

from shelf.plugins import PERMISSIONS, PERMISSION_TEXT, RESERVED_PERMISSIONS
from shelf.plugins import manifest
from shelf.plugins.manifest import ManifestError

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
