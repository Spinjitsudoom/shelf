from pathlib import Path

from shelf.plugins.testing import fake_context, load, song

plugin = load(Path(__file__).parent.parent)
HURT = song(1, "Hurt", "Johnny Cash")
API = "https://api.lyrics.ovh/v1/"


def ask(c, s=HURT):
    return plugin.call("lyrics", None, c, s)


def test_finds_lyrics_and_remembers_them():
    c = fake_context(plugin=plugin, user=None, answers={API: (200, {"lyrics": "I hurt myself today\r\nTo see if I still feel"})})
    assert ask(c) == {"synced": None, "plain": "I hurt myself today\nTo see if I still feel"}
    assert c.http.requests[0]["url"] == API + "Johnny%20Cash/Hurt"
    ask(c)
    assert len(c.http.requests) == 1  # the second time from storage


def test_misses_are_remembered_too():
    c = fake_context(plugin=plugin, user=None, answers={API: (404, {"error": "No lyrics found"})})
    assert ask(c) is None and ask(c) is None
    assert len(c.http.requests) == 1


def test_off_means_off():
    c = fake_context(plugin=plugin, user=None, server_settings={"online": False}, answers={API: (200, {"lyrics": "x"})})
    assert ask(c) is None and c.http.requests == []
