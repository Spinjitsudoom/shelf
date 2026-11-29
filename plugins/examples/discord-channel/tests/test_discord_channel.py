from pathlib import Path

from shelf.plugins.testing import fake_context, load, song

plugin = load(Path(__file__).parent.parent)
HOOK = "https://discord.com/api/webhooks/123/abc"
HURT = song(1, "Hurt", "Johnny Cash", album="American IV")


def ctx(url=HOOK, **settings):
    return fake_context(plugin=plugin, settings={"webhook_url": url, **settings}, answers={"https://discord.com/": (204, "")})


def test_posts_what_you_play():
    c = ctx()
    plugin.call("event", "song.played", c, HURT)
    [r] = c.http.requests
    assert r["method"] == "POST" and r["url"] == HOOK
    assert r["json"]["content"] == "tester played **Hurt** by Johnny Cash (American IV)"


def test_album_can_be_left_out():
    c = ctx(include_album=False)
    plugin.call("event", "song.played", c, HURT)
    assert c.http.requests[0]["json"]["content"] == "tester played **Hurt** by Johnny Cash"


def test_nothing_without_a_discord_address():
    for url in ("", "https://example.com/hook", "http://discord.com/api/webhooks/1/x"):
        c = ctx(url)
        plugin.call("event", "song.played", c, HURT)
        assert c.http.requests == [], url


def test_the_test_button():
    c = ctx()
    assert plugin.call("route", "POST /test", c, {"method": "POST", "query": {}, "json": None}) == {"sent": True}
    assert "Shelf" in c.http.requests[0]["json"]["content"]
    assert plugin.call("route", "POST /test", ctx(""), {"method": "POST", "query": {}, "json": None})["sent"] is False
