import pytest

from shelf.plugins import TOOLKIT, Card, Cover, HomeRow, Lyrics, Plugin, parse_every


def test_decorators_record_hooks():
    plugin = Plugin()

    @plugin.on("song.played")
    def played(ctx, song): ...

    @plugin.home_row("Song of the day")
    def row(ctx): ...

    @plugin.route("GET", "/today")
    def today(ctx, request): ...

    @plugin.job(every="1 day", per_person=True)
    def tidy(ctx): ...

    @plugin.lyrics
    def words(ctx, song): ...

    kinds = {(h.kind, h.name) for h in plugin.hooks}
    assert ("event", "song.played") in kinds and ("home_row", "Song of the day") in kinds
    assert ("route", "GET /today") in kinds and ("job", "tidy") in kinds and ("lyrics", "words") in kinds
    job = next(h for h in plugin.hooks if h.kind == "job")
    assert job.options == {"every": 86400, "on": None, "per_person": True}
    assert played.__name__ == "played"  # decorators hand the function back
    assert TOOLKIT == "1.5"


def test_server_and_personal_parts():
    plugin = Plugin()
    plugin.on("library.scanned")(lambda ctx, data: None)
    plugin.cover(lambda ctx, album: None)
    assert not plugin.personal and plugin.server_parts
    plugin.home_row("Row")(lambda ctx: None)
    assert plugin.personal


def test_unknown_names_are_refused():
    plugin = Plugin()
    fn = lambda ctx, data: None
    assert plugin.on("song.exploded")(fn) is fn   # since 1.4: skipped, not refused
    assert plugin.hooks == [] and plugin.skipped == ["song.exploded"]
    with pytest.raises(ValueError):
        plugin.route("FETCH", "/x")
    with pytest.raises(ValueError):
        plugin.route("GET", "no-slash")
    with pytest.raises(ValueError):
        plugin.job()  # needs every or on


def test_parse_every():
    assert parse_every("1 h") == 3600
    assert parse_every("30 min") == 1800
    assert parse_every("2 days") == 172800
    assert parse_every("1 min") == 300  # five minutes at least
    with pytest.raises(ValueError):
        parse_every("often")


def test_results_are_plain_data():
    assert HomeRow(songs=[{"id": 1}]) == {"songs": [{"id": 1}], "subtitle": None}
    with pytest.raises(ValueError):
        HomeRow(songs=[], albums=[])
    with pytest.raises(ValueError):
        HomeRow()
    assert Card("Hi", link={"album": 3})["link"] == {"album": 3}
    with pytest.raises(ValueError):
        Card("Hi", link={"website": "x"})
    assert Lyrics(plain="la la")["plain"] == "la la"
    with pytest.raises(ValueError):
        Lyrics()
    assert Cover(url="https://x/y.jpg")["url"]
