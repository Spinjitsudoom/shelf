"""The store's checker (python -m shelf.plugins.check)."""

import re
import shutil
from pathlib import Path

import pytest

from shelf.plugins import check
from test_plugins_manifest import png

ROOT = Path(__file__).resolve().parents[1]
TOML = 'id = "{id}"\nname = "Test"\nversion = "1.0.0"\nauthor = "t"\ntoolkit = ">=1.0, <2"\nsummary = "s"\nwhat_it_uses = "w"\ntags = ["home"]\n'


def plugin(tmp_path, code, id="checked", tests=None):
    folder = tmp_path / id
    folder.mkdir()
    (folder / "plugin.toml").write_text(TOML.format(id=id))
    (folder / "plugin.py").write_text(code)
    png(folder / "icon.png", 256, 256)
    if tests:
        (folder / "tests").mkdir()
        (folder / "tests" / f"test_{id.replace('-', '_')}_ok.py").write_text(tests)
    return folder


def test_the_examples_pass():
    for folder in [ROOT / "plugins" / "examples" / n for n in ("song-of-the-day", "discord-channel", "lyrics-ovh", "midnight")] + [ROOT / "plugins" / "template" / "my-plugin"]:
        r = check.check(folder, run_tests=False)
        assert r.ok, r.markdown()
        assert not [n for n in r.notes if "imports" in n or "calls" in n], r.markdown()


def test_risky_things_are_noted(tmp_path):
    code = (
        "import subprocess\nimport os\nfrom os import system as run\nimport shutil as sh\nimport requests\nfrom shelf.db import session\n"
        "from shelf.plugins import Plugin\nfrom . import helpers\nplugin = Plugin()\n"
        "def f():\n    eval('1')\n    run('ls')\n    sh.rmtree('x')\n    os.execv('a', [])\n    open('/etc/passwd')\n    open('mine.txt')\n"
    )
    folder = plugin(tmp_path, code)
    (folder / "helpers.py").write_text("")
    r = check.check(folder, run_tests=False)
    text = "\n".join(r.notes)
    for needle in ("`subprocess`", "`requests`, which Shelf doesn't carry", "`shelf.db`", "`eval()`", "`os.system()`",
                   "`shutil.rmtree()`", "`os.execv()`", "`/etc/passwd`"):
        assert needle in text, (needle, text)
    assert "mine.txt" not in text and "helpers" not in text
    assert "no tests" in text


def test_failures(tmp_path):
    r = check.check(plugin(tmp_path, "raise RuntimeError('nope')\n"), run_tests=False)
    assert not r.ok and "RuntimeError: nope" in r.failures[0]
    folder = plugin(tmp_path, "from shelf.plugins import Plugin\nplugin = Plugin()\n", id="named-right")
    folder.rename(tmp_path / "named-wrong")
    assert any("named after" in f for f in check.check(tmp_path / "named-wrong", run_tests=False).failures)
    (tmp_path / "bad").mkdir()
    assert "plugin.toml" in check.check(tmp_path / "bad").failures[0]


def test_its_tests_run(tmp_path):
    good = plugin(tmp_path, "from shelf.plugins import Plugin\nplugin = Plugin()\n", id="good-one", tests="def test_ok():\n    assert True\n")
    r = check.check(good)
    assert r.ok and any("tests pass" in p for p in r.passed), r.markdown()
    bad = plugin(tmp_path, "from shelf.plugins import Plugin\nplugin = Plugin()\n", id="bad-one", tests="def test_ok():\n    assert 1 == 2\n")
    r = check.check(bad)
    assert not r.ok and "tests fail" in r.failures[0]
    assert check.main([str(good)]) == 0 and check.main([str(bad)]) == 1


def test_the_reference_is_up_to_date():
    """docs/plugins/reference.md is generated: python -m shelf.plugins.reference > docs/plugins/reference.md"""
    from shelf.plugins import reference
    assert (ROOT / "docs" / "plugins" / "reference.md").read_text() == reference.render()


TAGS_LINE = re.compile(r"^tags\s*=.*\n?", re.M)


def drop_tags(folder):
    """Remove any top-level `tags` line from the folder's plugin.toml."""
    toml = folder / "plugin.toml"
    toml.write_text(TAGS_LINE.sub("", toml.read_text()))


def make_example_copy(tmp_path, source):
    folder = tmp_path / "song-of-the-day"
    shutil.copytree(source, folder, ignore=shutil.ignore_patterns("__pycache__", "icon.png"))
    png(folder / "icon.png", 512, 512)
    drop_tags(folder)
    toml = folder / "plugin.toml"
    toml.write_text(toml.read_text().replace("\n[[settings]]", 'tags = ["home"]\n\n[[settings]]', 1))
    return folder


@pytest.fixture
def example_copy(tmp_path):
    """song-of-the-day with a valid icon.png and one tag, whatever the real example carries."""
    return make_example_copy(tmp_path, ROOT / "plugins" / "examples" / "song-of-the-day")


def test_example_copy_survives_a_source_that_has_tags(tmp_path):
    source = tmp_path / "src" / "song-of-the-day"
    shutil.copytree(ROOT / "plugins" / "examples" / "song-of-the-day", source, ignore=shutil.ignore_patterns("__pycache__"))
    toml = source / "plugin.toml"
    toml.write_text(toml.read_text().replace("\n[[settings]]", 'tags = ["home", "stats"]\n\n[[settings]]', 1))
    (tmp_path / "out").mkdir()
    folder = make_example_copy(tmp_path / "out", source)
    r = check.check(folder, run_tests=False)
    assert r.ok, r.markdown()
    assert "Tags: home" in r.passed


def test_check_passes_with_icon_and_tags(example_copy):
    r = check.check(example_copy, run_tests=False)
    assert r.ok, r.markdown()
    assert "icon.png is 512×512" in r.passed and "Tags: home" in r.passed


def test_check_fails_without_icon(example_copy):
    (example_copy / "icon.png").unlink()
    r = check.check(example_copy, run_tests=False)
    assert any("icon.png" in f for f in r.failures)


def test_check_fails_without_tags(example_copy):
    drop_tags(example_copy)
    assert any("tags" in f for f in check.check(example_copy, run_tests=False).failures)


def declared(tmp_path, code, perms, id="declared"):
    folder = plugin(tmp_path, code, id=id)
    toml = folder / "plugin.toml"
    toml.write_text(toml.read_text() + f"permissions = {perms!r}\n".replace("'", '"'))
    return folder


HEAD = "from shelf.plugins import Plugin\nplugin = Plugin()\n"


def test_check_network_without_permission_fails(tmp_path):
    for i, code in enumerate(("import urllib.request\n", "import requests\n", "from http import client\nimport socket\n",
                              "def f(ctx):\n    return ctx.http.get('x')\n")):
        r = check.check(declared(tmp_path, HEAD + code, [], id=f"net-{i}"), run_tests=False)
        assert any('"network"' in f for f in r.failures), (code, r.markdown())
    ok = check.check(declared(tmp_path, HEAD + "import urllib.request\n", ["network"], id="net-ok"), run_tests=False)
    assert not any('"network"' in f for f in ok.failures)


def test_check_legacy_network_passes(tmp_path):
    r = check.check(plugin(tmp_path, HEAD + "import urllib.request\ndef f(ctx):\n    ctx.http.get('x')\n"), run_tests=False)
    assert r.ok, r.markdown()


def test_check_unknown_event_fails(tmp_path):
    code = HEAD + "@plugin.on('song.teleported')\ndef a(ctx, e): pass\n@plugin.future_thing\ndef b(ctx): pass\n"
    r = check.check(plugin(tmp_path, code), run_tests=False)
    text = "\n".join(r.failures)
    assert "song.teleported, which this toolkit doesn't have" in text and "future_thing, which this toolkit doesn't have" in text, r.markdown()
    assert "a typo, or it needs a newer Shelf" in text


def test_check_unknown_permission_fails(tmp_path):
    r = check.check(declared(tmp_path, HEAD, ["network", "teleport", "import"]), run_tests=False)
    assert any("`teleport`" in f for f in r.failures) and not any("`import`" in f or "`network`" in f for f in r.failures), r.markdown()


def test_check_sqlite_noted(tmp_path):
    r = check.check(plugin(tmp_path, HEAD + "import sqlite3\n"), run_tests=False)
    assert any("sqlite3" in n for n in r.notes) and r.ok, r.markdown()


def test_a_reserved_id_fails(tmp_path):
    r = check.check(plugin(tmp_path, "from shelf.plugins import Plugin\nplugin = Plugin()\n", id="store"), run_tests=False)
    assert not r.ok and any("Shelf uses for its own addresses" in f for f in r.failures), r.failures
