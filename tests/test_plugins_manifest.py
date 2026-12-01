import struct
import zlib

import pytest

from shelf.plugins import manifest
from shelf.plugins.manifest import ManifestError

GOOD = '''
id = "song-of-the-day"
name = "Song of the Day"
version = "1.0.0"
author = "someone"
toolkit = ">=1.0, <2"
summary = "A song you haven't heard in a while, on Home."
what_it_uses = "Your listening history."

[[settings]]
key = "skip_recent_days"
label = "Don't pick songs I played in the last"
type = "number"
default = 30
unit = "days"
min = 1
max = 365

[[settings]]
key = "mood"
label = "Mood"
type = "choice"
choices = ["any", "calm", "loud"]
default = "any"

[[server_settings]]
key = "api_key"
label = "API key"
type = "secret"
'''


def write(tmp_path, text):
    (tmp_path / "plugin.toml").write_text(text)
    return tmp_path


def test_reads_a_full_manifest(tmp_path):
    m = manifest.read(write(tmp_path, GOOD))
    assert (m.id, m.name, m.version, m.toolkit) == ("song-of-the-day", "Song of the Day", "1.0.0", ">=1.0, <2")
    assert [f.key for f in m.settings] == ["skip_recent_days", "mood"]
    assert m.settings[0].unit == "days" and m.settings[0].max == 365
    assert [f.type for f in m.server_settings] == ["secret"]
    assert manifest.defaults(m.settings) == {"skip_recent_days": 30, "mood": "any"}


@pytest.mark.parametrize("bad", ['id = "Bad Id"', 'id = "../x"', 'id = ""'])
def test_refuses_bad_ids(tmp_path, bad):
    text = GOOD.replace('id = "song-of-the-day"', bad)
    with pytest.raises(ManifestError):
        manifest.read(write(tmp_path, text))


def test_refuses_missing_fields_and_unknown_types(tmp_path):
    with pytest.raises(ManifestError, match="name"):
        manifest.read(write(tmp_path, GOOD.replace('name = "Song of the Day"\n', "")))
    with pytest.raises(ManifestError, match="colour"):
        manifest.read(write(tmp_path, GOOD.replace('type = "secret"', 'type = "colour"')))
    with pytest.raises(ManifestError):
        manifest.read(tmp_path / "nowhere")


def test_toolkit_ranges():
    assert manifest.toolkit_fits(">=1.0, <2")
    assert manifest.toolkit_fits("==1.0")
    assert not manifest.toolkit_fits(">=2.0")
    assert not manifest.toolkit_fits(">1.0", "1.0")
    assert manifest.toolkit_fits(">=1.0, <2", "1.4")


def test_clean_settings(tmp_path):
    fields = manifest.read(write(tmp_path, GOOD)).settings
    assert manifest.clean(fields, {"skip_recent_days": "30", "nope": 1}) == {"skip_recent_days": 30, "mood": "any"}
    assert manifest.clean(fields, {"skip_recent_days": 9999})["skip_recent_days"] == 365
    with pytest.raises(ManifestError):
        manifest.clean(fields, {"mood": "furious"})


def png(path, w, h):
    """A minimal PNG: the signature and an IHDR chunk."""
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr)))


def write_toml(folder, **extra):
    lines = ['id = "tagged"', 'name = "Tagged"', 'version = "1.0.0"', 'author = "t"', 'toolkit = ">=1.0, <2"']
    lines += [f"{k} = {v!r}".replace("'", '"') for k, v in extra.items()]
    (folder / "plugin.toml").write_text("\n".join(lines) + "\n")


def test_tags_are_read_and_normalised(tmp_path):
    write_toml(tmp_path, tags=["Lyrics", "last fm", "lyrics"])
    assert manifest.read(tmp_path).tags == ["lyrics", "last-fm"]


def test_no_tags_is_an_empty_list(tmp_path):
    write_toml(tmp_path)
    assert manifest.read(tmp_path).tags == []


def test_six_tags_is_too_many(tmp_path):
    write_toml(tmp_path, tags=["a", "b", "c", "d", "e", "f"])
    with pytest.raises(manifest.ManifestError, match="at most 5 tags"):
        manifest.read(tmp_path)


def test_bad_tag(tmp_path):
    write_toml(tmp_path, tags=["-nope"])
    with pytest.raises(manifest.ManifestError, match="lowercase letters, digits and dashes"):
        manifest.read(tmp_path)


def test_icon_rules(tmp_path):
    assert manifest.icon_problem(tmp_path) == "There's no icon.png"
    png(tmp_path / "icon.png", 300, 200)
    assert "square" in manifest.icon_problem(tmp_path)
    png(tmp_path / "icon.png", 128, 128)
    assert "at least 256×256" in manifest.icon_problem(tmp_path)
    (tmp_path / "icon.png").write_bytes(b"GIF89a")
    assert "isn't a PNG" in manifest.icon_problem(tmp_path)
    png(tmp_path / "icon.png", 512, 512)
    assert manifest.icon_problem(tmp_path) is None
    (tmp_path / "icon.png").write_bytes((tmp_path / "icon.png").read_bytes() + b"0" * 500_000)
    assert "at most 500 KB" in manifest.icon_problem(tmp_path)


def test_ids_shelf_uses_for_its_own_addresses_are_refused(tmp_path):
    """/api/plugins/store/<id>/install is Shelf's: a plugin called "store" would share its addresses."""
    (tmp_path / "plugin.toml").write_text('id = "store"\nname = "S"\nversion = "1"\nauthor = "t"\ntoolkit = ">=1.0, <2"\n')
    with pytest.raises(manifest.ManifestError, match="Shelf uses for its own addresses"):
        manifest.read(tmp_path)
    assert "store" in manifest.RESERVED_IDS
    (tmp_path / "plugin.toml").write_text('id = "store-front"\nname = "S"\nversion = "1"\nauthor = "t"\ntoolkit = ">=1.0, <2"\n')
    assert manifest.read(tmp_path).id == "store-front"
