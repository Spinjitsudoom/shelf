from pathlib import Path

from shelf.plugins.testing import fake_context, load, song

plugin = load(Path(__file__).parent.parent)
DAY = 86400
NOW = 1_800_000_000.0
SONGS = [song(1, "Hurt", "Johnny Cash"), song(2, "Snuff", "Slipknot"), song(3, "Unchained Melody", "Elvis Presley")]


def pick(ctx):
    return plugin.call("home_row", "Song of the day", ctx)


def test_picks_a_song_not_played_lately():
    plays = [{"song": SONGS[0], "at": NOW - 2 * DAY}, {"song": SONGS[1], "at": NOW - 3 * DAY}]
    row = pick(fake_context(plugin=plugin, songs=SONGS, plays=plays, now=NOW))
    assert row["songs"] == [3] and row["subtitle"]


def test_same_song_all_day():
    ctx = fake_context(plugin=plugin, songs=SONGS, now=NOW)
    first = pick(ctx)["songs"]
    ctx.now += 3600
    assert pick(ctx)["songs"] == first


def test_the_setting_counts():
    plays = [{"song": s, "at": NOW - 10 * DAY} for s in SONGS]
    assert pick(fake_context(plugin=plugin, settings={"skip_recent_days": 30}, songs=SONGS, plays=plays, now=NOW)) is None
    assert pick(fake_context(plugin=plugin, settings={"skip_recent_days": 5}, songs=SONGS, plays=plays, now=NOW)) is not None
