"""The final review's findings on plugins stage 1, each pinned by a test."""

import io
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from textwrap import dedent

import pytest

from shelf import lyrics as lyrics_mod
from shelf.plugins import manifest, seams
from shelf.plugins.manifest import Field
from test_plugins_host import TOML, host, plugin  # noqa: F401  (the host fixture)
from test_plugins_seams import install, login


# ---- 1: one person's settings can't switch a plugin off for everyone ----

def test_a_blank_number_falls_back_to_its_default():
    fields = [Field("days", "Days", "number", default=30)]
    assert manifest.clean(fields, {"days": None}) == {"days": 30}
    assert manifest.clean(fields, {"days": ""}) == {"days": 30}


PICKY = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.home_row("Picky")
def row(ctx):
    if ctx.user["id"] == 1:
        raise ValueError("this person's data upsets it")
'''


def test_personal_failures_switch_it_off_for_that_person_only(host, tmp_path):
    with host.db() as conn:
        conn.execute("INSERT INTO users(username, pw_hash, created_at) VALUES ('bob', 'x', 0)")
    plugin(tmp_path, "picky", PICKY)
    host.scan()
    host.state.set_server("picky", on=True)
    for uid in (1, 2):
        host.state.set_person("picky", uid, on=True)
    hook = host.get("picky").plugin.hooks[0]
    for _ in range(6):
        host.call("picky", hook, host.context("picky", 1), limit=1)
    assert host.state.server("picky")[0] is True  # still on for the server
    assert host.state.person("picky", 1)[0] is False  # off for the person it kept failing for
    assert host.state.person("picky", 2)[0] is True
    assert host.get("picky").plugin is not None


# ---- 2: malformed answers don't break Home, search, lyrics or covers ----

MESSY = '''
from shelf.plugins import Plugin, Lyrics
plugin = Plugin()

@plugin.home_row("Broken")
def broken(ctx):
    return {"songs": 5}

@plugin.home_row("Odd cards")
def odd(ctx):
    return {"cards": [{"title": 7, "subtitle": {"x": object.__name__}, "image": 3, "link": "nowhere"}], "subtitle": 9}

@plugin.search
def found(ctx, words):
    return {"title": 4, "albums": "all of them"}
'''


def test_malformed_rows_and_sections_are_dropped_or_tidied(client):
    login(client)
    install(client, "messy", MESSY)
    r = client.get("/api/home")
    assert r.status_code == 200
    rows = [x for x in r.json()["rows"] if x["kind"] == "plugin"]
    assert [x["title"] for x in rows] == ["Odd cards"]
    card = rows[0]["cards"][0]
    assert card["title"] == "7" and isinstance(card["subtitle"], str) and card["image"] is None and card["link"] is None
    assert rows[0]["subtitle"] == "9"
    assert client.get("/api/search?q=Opening").status_code == 200


BAD_WORDS = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.lyrics
def words(ctx, song):
    return {"synced": [{"t": "soon", "text": "x"}], "plain": None}

@plugin.cover
def picture(ctx, album):
    return {"data": "not bytes", "url": None}
'''


def test_bad_lyrics_and_covers_are_ignored(client):
    login(client)
    host = install(client, "badwords", BAD_WORDS, people=())
    song = client.get("/api/tracks/random?limit=1").json()[0]
    assert client.get(f"/api/tracks/{song['id']}/lyrics").status_code == 200
    assert seams.cover_extra(host, {"id": 1, "title": "x", "artist": "y"}, lambda url: b"") is None


def test_a_cover_has_to_be_a_picture(client):
    login(client)
    code = BAD_WORDS.replace('{"data": "not bytes", "url": None}', '{"data": b"not a picture", "url": None}')
    host = install(client, "badwords", code, people=())
    assert seams.cover_extra(host, {"id": 1, "title": "x", "artist": "y"}, lambda url: b"") is None


# ---- 3: a busy pool doesn't get blamed on the plugin that waited ----

STUCK = '''
import time
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.home_row("Stuck")
def stuck(ctx):
    time.sleep(1.5)
'''

QUICK = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.home_row("Quick")
def quick(ctx):
    return None
'''


def test_waiting_behind_a_stuck_plugin_isnt_a_failure(host, tmp_path):
    plugin(tmp_path, "stuck", STUCK)
    plugin(tmp_path, "quick", QUICK)
    host.scan()
    host._fast = host._pool = ThreadPoolExecutor(1)  # one thread for quick calls (_pool: its old name)
    stuck, quick = host.get("stuck").plugin.hooks[0], host.get("quick").plugin.hooks[0]
    t = threading.Thread(target=host.call, args=("stuck", stuck, host.context("stuck", None)), kwargs={"limit": 0.3})
    t.start()
    time.sleep(0.05)
    assert host.call("quick", quick, host.context("quick", None), limit=0.2) is None
    t.join()
    assert not [line for line in host.state.logs("quick") if line["level"] == "error"]
    assert [line for line in host.state.logs("stuck") if line["level"] == "error"]


# ---- 4: developer mode doesn't re-import a broken plugin every few seconds ----

def test_a_broken_plugin_is_only_tried_again_when_edited(host, tmp_path):
    plugin(tmp_path, "broken", "raise RuntimeError('boom')\n")
    host.scan()
    for _ in range(3):
        host.check_dev()
    assert len([line for line in host.state.logs("broken") if "Couldn't load" in line["message"]]) == 1


# ---- 5: a folder named differently from its id says so ----

def test_the_folder_must_be_named_after_the_id(host, tmp_path):
    folder = plugin(tmp_path, "real-id", QUICK)
    folder.rename(folder.parent / "folder-name")
    host.scan()
    [p] = host.plugins()
    assert p.plugin is None and "real-id" in p.error


# ---- 6 and 7: plugin lyrics come after LRCLIB's synced ones, are kept, and reach Subsonic apps ----

def test_lyrics_order(monkeypatch, tmp_path):
    row = {"path": str(tmp_path / "song.mp3"), "artist": "A", "title": "T", "album": "B", "duration": 100}
    synced = {"kind": "synced", "lines": [{"t": 1.0, "text": "hi"}], "source": "plugin:x"}
    plain = {"kind": "plain", "text": "hi", "source": "plugin:x"}
    monkeypatch.setattr(lyrics_mod, "_online", lambda *a: {"synced": "[00:01.00]from lrclib"})
    assert lyrics_mod.lyrics_for(tmp_path / "db", row, True, extra=lambda: synced)["source"] == "lrclib"
    monkeypatch.setattr(lyrics_mod, "_online", lambda *a: {"plain": "lrclib words"})
    assert lyrics_mod.lyrics_for(tmp_path / "db", row, True, extra=lambda: synced)["source"] == "plugin:x"  # synced beats plain
    assert lyrics_mod.lyrics_for(tmp_path / "db", row, True, extra=lambda: plain)["source"] == "lrclib"
    monkeypatch.setattr(lyrics_mod, "_online", lambda *a: None)
    assert lyrics_mod.lyrics_for(tmp_path / "db", row, True, extra=lambda: plain)["source"] == "plugin:x"


COUNTED = '''
from shelf.plugins import Plugin, Lyrics
plugin = Plugin()

@plugin.lyrics
def words(ctx, song):
    ctx.shared_store.set("asked", ctx.shared_store.get("asked", 0) + 1)
    return Lyrics(plain="la la")
'''


def test_plugin_lyrics_are_kept_and_reach_subsonic_apps(client):
    login(client)
    host = install(client, "counted", COUNTED, people=())
    song = client.get("/api/tracks/random?limit=1").json()[0]
    for _ in range(2):
        assert client.get(f"/api/tracks/{song['id']}/lyrics").json()["text"] == "la la"
    assert host.state.store_get("counted", 0, "asked") == 1
    password = client.post("/api/me/subsonic").json()["password"]
    r = client.get("/rest/getLyricsBySongId.view", params={"id": song["id"], "u": "admin", "p": password,
                                                           "v": "1.16.1", "c": "t", "f": "json"}).json()
    assert "la la" in str(r)
