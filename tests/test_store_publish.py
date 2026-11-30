"""The store's publishing tool (store/tools/publish.py), and that Shelf installs what it makes."""

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("store_publish", ROOT / "store" / "tools" / "publish.py")
publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish)


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "plugins").mkdir()
    shutil.copytree(ROOT / "plugins" / "examples" / "song-of-the-day", tmp_path / "plugins" / "song-of-the-day",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def test_publish_builds_zips_and_the_index(repo):
    assert publish.publish(repo, "https://example.test/store", today="2026-11-30") == ["song-of-the-day 1.0.0"]
    index = json.loads((repo / "index.json").read_text())
    [entry] = index["plugins"]
    [v] = entry["versions"]
    data = (repo / "zips" / "song-of-the-day-1.0.0.zip").read_bytes()
    assert v["sha256"] == hashlib.sha256(data).hexdigest() and v["size"] == len(data)
    assert v["url"] == "https://example.test/store/zips/song-of-the-day-1.0.0.zip" and v["published"] == "2026-11-30"
    names = __import__("zipfile").ZipFile(repo / "zips" / "song-of-the-day-1.0.0.zip").namelist()
    assert "plugin.toml" in names and not any(n.startswith("tests/") or "__pycache__" in n for n in names)
    # Again: the same bytes, nothing new.
    assert publish.publish(repo, "https://example.test/store") == []
    assert (repo / "zips" / "song-of-the-day-1.0.0.zip").read_bytes() == data


def test_a_published_version_never_changes(repo):
    publish.publish(repo, "https://example.test/store")
    (repo / "plugins" / "song-of-the-day" / "plugin.py").write_text("# changed\n")
    with pytest.raises(publish.PublishError, match="change its version"):
        publish.publish(repo, "https://example.test/store")
    toml = repo / "plugins" / "song-of-the-day" / "plugin.toml"
    toml.write_text(toml.read_text().replace('version = "1.0.0"', 'version = "1.0.1"'))
    assert publish.publish(repo, "https://example.test/store") == ["song-of-the-day 1.0.1"]
    versions = [v["version"] for v in json.loads((repo / "index.json").read_text())["plugins"][0]["versions"]]
    assert versions == ["1.0.0", "1.0.1"]


def test_folder_must_match_the_id(repo):
    (repo / "plugins" / "song-of-the-day").rename(repo / "plugins" / "other")
    with pytest.raises(publish.PublishError, match="named after the plugin's id"):
        publish.publish(repo, "https://example.test/store")


def test_shelf_installs_what_the_store_publishes(repo, client):
    from shelf.plugins.store import Store
    from test_plugins_seams import login
    login(client)
    publish.publish(repo, (repo).as_uri())
    s = Store(client.app.state.cfg.data_dir, client.app.state.plugins, (repo / "index.json").as_uri(), {}.get, lambda k, v: None)
    assert s.install("song-of-the-day") == "1.0.0"
    assert client.app.state.plugins.get("song-of-the-day").plugin is not None
