"""Run with: python -m pytest tests (from the plugin's folder, with Shelf installed)."""

from pathlib import Path

from shelf.plugins.testing import fake_context, load, song

plugin = load(Path(__file__).parent.parent)
NOW = 1_800_000_000.0
HURT, SNUFF = song(1, "Hurt", "Johnny Cash"), song(2, "Snuff", "Slipknot")


def test_the_row_shows_songs_played_more_than_once():
    plays = [{"song": HURT, "at": NOW - 3600}, {"song": HURT, "at": NOW - 7200}, {"song": SNUFF, "at": NOW - 60}]
    row = plugin.call("home_row", "Your week on repeat", fake_context(plugin=plugin, songs=[HURT, SNUFF], plays=plays, now=NOW))
    assert row["songs"] == [1]


def test_no_row_without_repeats():
    ctx = fake_context(plugin=plugin, songs=[HURT], plays=[{"song": HURT, "at": NOW - 60}], now=NOW)
    assert plugin.call("home_row", "Your week on repeat", ctx) is None


def test_keeping_a_song_and_listing_it():
    ctx = fake_context(plugin=plugin, songs=[HURT, SNUFF])
    assert plugin.call("menu_action", "keep", ctx, HURT) == {"message": "“Hurt” is in your list"}
    plugin.call("menu_action", "keep", ctx, HURT)  # twice: still once
    assert [s["id"] for s in plugin.call("route", "GET /kept", ctx, {"method": "GET", "query": {}, "json": None})["songs"]] == [1]
