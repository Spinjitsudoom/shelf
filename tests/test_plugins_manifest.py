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
