"""The store's submitter lookup (store/tools/submitter.py)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("store_submitter", ROOT / "store" / "tools" / "submitter.py")
submitter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(submitter)


def test_who_sent():
    assert submitter.who_sent({"user": {"login": "shelf-plugin-store[bot]"}, "body": "x\n<!-- submitted-by: marlow-dev -->"}) == "marlow-dev"
    assert submitter.who_sent({"user": {"login": "tapedeck"}, "body": "<!-- submitted-by: marlow-dev -->"}) == "tapedeck"


def test_a_bot_without_the_line_falls_back_to_the_bot():
    assert submitter.who_sent({"user": {"login": "x[bot]"}, "body": None}) == "x[bot]"


def test_pairs_for_the_plugin_folders_a_pull_request_changed():
    files = [{"filename": "plugins/a/plugin.py"}, {"filename": "plugins/a/plugin.toml"},
             {"filename": "plugins/b-c/icon.png"}, {"filename": "README.md"}, {"filename": "plugins/x"}]
    pr = {"user": {"login": "tapedeck"}, "body": ""}
    assert submitter.pairs(pr, files) == ["a=tapedeck", "b-c=tapedeck"]


def test_lookup_uses_the_api_and_prints_nothing_without_a_pull_request():
    calls = []

    def get(path):
        calls.append(path)
        return [] if path.endswith("/pulls") else None

    assert submitter.lookup("o/r", "abc", get) == []
    assert calls == ["/repos/o/r/commits/abc/pulls"]

    def get2(path):
        if path.endswith("/pulls"):
            return [{"number": 7, "user": {"login": "u"}, "body": ""}]
        assert path == "/repos/o/r/pulls/7/files?per_page=100"
        return [{"filename": "plugins/a/plugin.toml"}]

    assert submitter.lookup("o/r", "abc", get2) == ["a=u"]
