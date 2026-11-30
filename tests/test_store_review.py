"""The store's check report (store/tools/review.py): sender, owner, published versions, new tags."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("store_review", ROOT / "store" / "tools" / "review.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


def plugin(root, pid, version="1.0.0", tags=("home",)):
    d = root / "plugins" / pid
    d.mkdir(parents=True, exist_ok=True)
    tag_list = ", ".join(f'"{t}"' for t in tags)
    (d / "plugin.toml").write_text(f'id = "{pid}"\nname = "X"\nversion = "{version}"\ntags = [{tag_list}]\n')


@pytest.fixture
def store(tmp_path):
    (tmp_path / "tags.json").write_text(json.dumps(["home", "lyrics"]))
    (tmp_path / "owners.json").write_text(json.dumps({"old": "marlow"}))
    (tmp_path / "index.json").write_text(json.dumps({"format": 1, "plugins": [
        {"id": "old", "tags": ["vinyl"], "versions": [{"version": "1.0.0"}]}]}))
    return tmp_path


def test_a_new_id_will_be_owned_by_its_sender(store):
    plugin(store, "fresh")
    ok, md = review.review(store, ["fresh"], "tapedeck")
    assert ok and "Sent by @tapedeck (new plugin: tapedeck will own `fresh`)" in md


def test_the_owner_can_send_a_new_version(store):
    plugin(store, "old", "1.1.0", tags=["vinyl"])
    ok, md = review.review(store, ["old"], "marlow")
    assert ok and "Sent by @marlow (owner of `old`)" in md
    assert "New tag" not in md  # vinyl is on a listed plugin


def test_someone_else_cannot_send_it(store):
    plugin(store, "old", "1.1.0")
    ok, md = review.review(store, ["old"], "tapedeck")
    assert not ok and "`old` belongs to @marlow; only @marlow can send new versions of it" in md


def test_a_published_version_is_refused(store):
    plugin(store, "old", "1.0.0")
    ok, md = review.review(store, ["old"], "marlow")
    assert not ok and "Version 1.0.0 of `old` is already published: change `version` in plugin.toml" in md


def test_new_tags_are_flagged_and_starter_tags_are_not(store):
    plugin(store, "fresh", tags=["lyrics", "reel-to-reel"])
    ok, md = review.review(store, ["fresh"], "tapedeck")
    assert ok and "Tags: lyrics, reel-to-reel" in md
    assert "New tag: reel-to-reel" in md and "New tag: lyrics" not in md


def test_an_unknown_sender_fails(store):
    plugin(store, "fresh")
    ok, md = review.review(store, ["fresh"], "")
    assert not ok and "who sent" in md.lower()


def test_the_pull_requests_manifests_are_read_from_a_data_folder(store, tmp_path_factory):
    data = tmp_path_factory.mktemp("pr")
    plugin(data.parent / data.name, "old", "1.0.0")  # lands in data/plugins/old
    ok, md = review.review(store, ["old"], "marlow", plugins_dir=data / "plugins")
    assert not ok and "Version 1.0.0 of `old` is already published" in md


def test_owner_and_sender_are_matched_without_regard_to_case(store):
    plugin(store, "old", "1.1.0", tags=["vinyl"])
    ok, md = review.review(store, ["old"], "MARLOW")
    assert ok and "Sent by @MARLOW (owner of `old`)" in md


def test_tags_are_reported_as_they_will_be_published(store):
    plugin(store, "fresh", tags=["Last FM", "  Lyrics", "lyrics", "last_fm", "a", "b", "c", "d"])
    ok, md = review.review(store, ["fresh"], "tapedeck")
    assert ok and "- Tags: last-fm, lyrics, a, b, c\n" in md
    assert "New tag: last-fm" in md and "New tag: lyrics" not in md and "Last FM" not in md and "New tag: d" not in md
