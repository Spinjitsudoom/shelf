import os
import time
from textwrap import dedent

import pytest

from shelf.db import init_db, session
from shelf.plugins.host import Host
from shelf.plugins.state import State

TOML = '''
id = "{id}"
name = "{name}"
version = "1.0.0"
author = "tests"
toolkit = "{toolkit}"

[[settings]]
key = "days"
label = "Days"
type = "number"
default = 30
'''


def plugin(root, id, code, toolkit=">=1.0, <2", name="Test"):
    folder = root / "plugins-dev" / id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.toml").write_text(TOML.format(id=id, name=name, toolkit=toolkit))
    (folder / "plugin.py").write_text(dedent(code))
    return folder


@pytest.fixture()
def host(tmp_path):
    db_path = tmp_path / "library.db"
    init_db(db_path)
    with session(db_path) as conn:
        conn.execute("INSERT INTO users(username, pw_hash, created_at) VALUES ('ann', 'x', 0)")
    db = lambda: session(db_path)
    h = Host(tmp_path, db, State(db), library=None, actions=None, dev_mode=lambda: True)
    yield h
    h.close()


ROW = '''
from shelf.plugins import Plugin, HomeRow
plugin = Plugin()

@plugin.home_row("Hello")
def row(ctx):
    return HomeRow(cards=[{"title": f"{ctx.user['name']} {ctx.settings['days']}", "subtitle": "", "image": None, "link": None}])
'''


def test_loads_a_plugin_and_builds_contexts(host, tmp_path):
    plugin(tmp_path, "hello", ROW)
    host.scan()
    [p] = host.plugins()
    assert (p.id, p.source, p.error) == ("hello", "dev", None)
    hook = p.plugin.hooks[0]
    ctx = host.context("hello", 1)
    assert ctx.user == {"id": 1, "name": "ann"} and ctx.settings == {"days": 30}
    assert host.call("hello", hook, ctx, limit=1)["cards"][0]["title"] == "ann 30"


def test_broken_plugins_are_listed_with_their_error(host, tmp_path):
    plugin(tmp_path, "broken", "raise RuntimeError('boom')\n")
    plugin(tmp_path, "nosyntax", "def (:\n")
    plugin(tmp_path, "future", ROW, toolkit=">=2.0")
    plugin(tmp_path, "empty", "x = 1\n")
    host.scan()
    errors = {p.id: p.error for p in host.plugins()}
    assert "boom" in errors["broken"]
    assert errors["nosyntax"] and errors["future"] and "plugin = Plugin()" in errors["empty"]
    assert all(p.plugin is None for p in host.plugins())


def test_active_follows_server_and_person(host, tmp_path):
    plugin(tmp_path, "hello", ROW)
    host.scan()
    assert not host.active("hello", 1)
    host.state.set_server("hello", on=True)
    assert host.active("hello", None) and not host.active("hello", 1)
    host.state.set_person("hello", 1, on=True)
    assert host.active("hello", 1)
    assert [(p.id, h.name) for p, h in host.hooks("home_row", 1)] == [("hello", "Hello")]


SLOW = '''
import time
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.home_row("Slow")
def slow(ctx):
    time.sleep(1.0)

@plugin.home_row("Bad")
def bad(ctx):
    raise ValueError("nope")
'''


def test_slow_and_failing_calls_are_cut_off_and_counted(host, tmp_path):
    plugin(tmp_path, "slow", SLOW)
    host.scan()
    host.state.set_server("slow", on=True)
    slow, bad = host.plugins()[0].plugin.hooks
    started = time.monotonic()
    assert host.call("slow", slow, host.context("slow", None), limit=0.2) is None
    assert time.monotonic() - started < 0.5
    for _ in range(4):
        assert host.call("slow", bad, host.context("slow", None), limit=1) is None
    # five failures in ten minutes: off for everyone, with the reason
    on, _, reason = host.state.server("slow")
    assert not on and "nope" in reason
    assert host.plugins()[0].plugin is None
    assert any("nope" in line["message"] for line in host.state.logs("slow"))


def test_developer_mode_reloads_edited_plugins(host, tmp_path):
    folder = plugin(tmp_path, "hello", ROW)
    host.scan()
    (folder / "plugin.py").write_text(dedent(ROW).replace('"Hello"', '"Hi again"'))
    later = time.time() + 5
    os.utime(folder / "plugin.py", (later, later))
    assert host.check_dev() == ["hello"]
    assert host.plugins()[0].plugin.hooks[0].name == "Hi again"
