"""The store's checker (python -m shelf.plugins.check)."""

import shutil
from pathlib import Path

from shelf.plugins import check

ROOT = Path(__file__).resolve().parents[1]
TOML = 'id = "{id}"\nname = "Test"\nversion = "1.0.0"\nauthor = "t"\ntoolkit = ">=1.0, <2"\nsummary = "s"\nwhat_it_uses = "w"\n'


def plugin(tmp_path, code, id="checked", tests=None):
    folder = tmp_path / id
    folder.mkdir()
    (folder / "plugin.toml").write_text(TOML.format(id=id))
    (folder / "plugin.py").write_text(code)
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
