"""Toolkit 1.1: a menu entry can answer with an overlay page and a screen to open underneath."""
import shelf.plugins
import shelf.plugins.manifest
from shelf.plugins import seams


class NoLibrary:
    def song(self, i):
        return None


def answer(a):
    return seams.action_answer(NoLibrary(), a)


def test_overlay_and_open_are_kept():
    a = {"overlay": "o.html", "open": {"album": 3}, "page": "index.html"}
    assert answer(a) == a


def test_blank_overlay_is_index():
    assert answer({"overlay": ""}) == {"overlay": "index.html"}
    assert answer({"overlay": "/fx/o.html"}) == {"overlay": "fx/o.html"}


def test_bad_overlay_dropped():
    assert answer({"overlay": "../x"}) == {}
    assert answer({"overlay": 5}) == {}


def test_open_kinds():
    assert answer({"open": {"playlist": 2}}) == {"open": {"playlist": 2}}
    assert answer({"open": {"artist": "Kate Bush"}}) == {"open": {"artist": "Kate Bush"}}
    for bad in ({"song": 1}, {"page": "x"}, {"album": "3"}, {"album": True}, {"artist": 5},
                {"album": 1, "playlist": 2}, {"artist": ""}, {}, "album", None):
        assert answer({"open": bad}) == {}, bad


def test_toolkit_has_overlays():
    assert shelf.plugins.manifest.toolkit_fits(">=1.1", shelf.plugins.TOOLKIT)
