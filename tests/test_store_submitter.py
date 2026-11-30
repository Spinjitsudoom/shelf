"""The store's submitter lookup (store/tools/submitter.py)."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("store_submitter", ROOT / "store" / "tools" / "submitter.py")
submitter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(submitter)


def test_who_sent():
    assert submitter.who_sent({"user": {"login": "shelf-plugin-store[bot]"}, "body": "x\n<!-- submitted-by: marlow-dev -->"}) == "marlow-dev"
    assert submitter.who_sent({"user": {"login": "tapedeck"}, "body": "<!-- submitted-by: marlow-dev -->"}) == "tapedeck"


def test_a_bot_without_the_line_is_unknown():
    assert submitter.who_sent({"user": {"login": "shelf-plugin-store[bot]"}, "body": None}) == ""


def test_the_line_counts_only_from_the_store_apps_own_bot(monkeypatch):
    body = "<!-- submitted-by: marlow-dev -->"
    monkeypatch.delenv("STORE_APP_SLUG", raising=False)
    assert submitter.who_sent({"user": {"login": "other-app[bot]"}, "body": body}) == ""
    assert submitter.who_sent({"user": {"login": "shelf-plugin-store[bot]"}, "body": body}) == "marlow-dev"
    monkeypatch.setenv("STORE_APP_SLUG", "my-store")
    assert submitter.who_sent({"user": {"login": "shelf-plugin-store[bot]"}, "body": body}) == ""
    assert submitter.who_sent({"user": {"login": "my-store[bot]"}, "body": body}) == "marlow-dev"


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def store(tmp_path):
    """A store with one published plugin (old 1.0.0) and two waiting to be published."""
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.test")
    git(tmp_path, "config", "user.name", "t")
    for pid, version in (("old", "1.0.0"), ("fresh", "0.1.0"), ("bumped", "2.0.0")):
        d = tmp_path / "plugins" / pid
        d.mkdir(parents=True)
        (d / "plugin.toml").write_text(f'id = "{pid}"\nversion = "{version}"\n')
    (tmp_path / "plugins" / "broken").mkdir()
    (tmp_path / "plugins" / "broken" / "plugin.toml").write_text("not toml = = \n")
    (tmp_path / "index.json").write_text(json.dumps({"format": 1, "plugins": [
        {"id": "old", "versions": [{"version": "1.0.0"}]}, {"id": "bumped", "versions": [{"version": "1.0.0"}]}]}))
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "one")
    (tmp_path / "plugins" / "fresh" / "plugin.py").write_text("x = 1\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "two")
    (tmp_path / "README.md").write_text("later, not a plugin\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "three")
    return tmp_path


def head_of(root, path):
    return subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%H", "--", path],
                          check=True, capture_output=True, text=True).stdout.strip()


def test_only_plugins_with_a_version_not_yet_published_are_looked_up(store):
    assert submitter.pending(store) == ["bumped", "fresh"]


def test_each_plugin_is_looked_up_by_the_last_commit_that_touched_its_folder(store):
    fresh, bumped = head_of(store, "plugins/fresh"), head_of(store, "plugins/bumped")
    assert fresh != bumped
    asked = []

    def get(path):
        asked.append(path)
        if path == f"/repos/o/r/commits/{fresh}/pulls":
            return [{"number": 7, "merged_at": "2026-11-30T10:00:00Z", "user": {"login": "tapedeck"}, "body": ""}]
        return []   # bumped: pushed by the store's owner, no pull request

    assert submitter.lookup("o/r", store, get) == ["fresh=tapedeck"]
    assert sorted(asked) == sorted([f"/repos/o/r/commits/{fresh}/pulls", f"/repos/o/r/commits/{bumped}/pulls"])


def test_a_pull_request_with_no_known_sender_never_means_the_store_owner(store):
    fresh = head_of(store, "plugins/fresh")

    def get(path):
        if fresh in path:
            return [{"number": 7, "merged_at": "2026-11-30T10:00:00Z", "user": {"login": "someone-elses[bot]"},
                     "body": "<!-- submitted-by: tapedeck -->"}]
        return []

    assert submitter.lookup("o/r", store, get) == ["fresh="]


def test_the_merged_pull_request_is_the_one_that_counts(store):
    fresh = head_of(store, "plugins/fresh")
    merged = {"number": 7, "merged_at": "2026-11-30T10:00:00Z", "user": {"login": "tapedeck"}, "body": ""}
    other = {"number": 9, "merged_at": None, "user": {"login": "mallory"}, "body": ""}

    def get(path):
        return [other, merged] if fresh in path else []

    assert submitter.lookup("o/r", store, get) == ["fresh=tapedeck"]

    def unmerged_only(path):
        return [other] if fresh in path else []

    assert submitter.lookup("o/r", store, unmerged_only) == ["fresh="]   # a pull request, but not the merged one: unknown
