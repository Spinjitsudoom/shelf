from pathlib import Path

from shelf.plugins import theme

FOLDER = Path(__file__).parent.parent


def test_every_colour_is_used():
    t = theme.read(FOLDER)
    assert t["name"] == "Midnight" and t["css"] is True
    assert set(t["dark"]) == set(t["light"]) == set(theme.KEYS)
