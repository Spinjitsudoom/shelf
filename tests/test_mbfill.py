"""The pass after scans (mbfill.Filler): albums with empty fields are looked up on MusicBrainz
and, when the release is sure, only the empty fields are written into the files. Each album is
looked at once (until it changes); a busy MusicBrainz or a busy tag job leaves it for later."""

import io
import json
import urllib.error

import pytest

from shelf import mbfill, mbtags, releases, tags
from shelf.db import session
from test_mbtags import G1, R1, release, search_hit
from test_tagedit_api import login


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(releases, "SPACING", 0)
    monkeypatch.setattr(releases, "BUSY_WAIT", 0)


def mb(calls=None, busy=False):
    """MusicBrainz knowing First (titles a little different, original year 1999, hard rock) and
    nothing else."""
    calls = [] if calls is None else calls

    def get(url, timeout=20):
        calls.append(url)
        if busy:
            raise urllib.error.HTTPError(url, 503, "busy", {}, io.BytesIO(b""))
        if "query=" in url:
            hits = [search_hit(R1)] if "first" in url.lower() else []
            return json.dumps({"releases": hits}).encode()
        if f"release/{R1}" in url:
            return json.dumps(release(R1, titles=("Opening (Remaster)", "Closer (Remaster)"))).encode()
        if f"release-group/{G1}" in url:
            return json.dumps({"genres": [{"name": "hard rock", "count": 4}]}).encode()
        raise AssertionError(url)

    get.calls = calls
    return get


def filler(client, get, **kw):
    return mbfill.Filler(client.app.state.cfg, client.app.state.tag_job, get=get, **kw)


def run(f):
    assert f.start()
    f.wait(60)
    assert not f.state["running"]


def songs_of(client, title):
    with session(client.app.state.cfg.db_path) as conn:
        key = conn.execute("SELECT key FROM albums WHERE title = ?", (title,)).fetchone()[0]
        return mbfill.album_songs(conn, key)


def test_gaps_found(client):
    assert mbfill.gaps(songs_of(client, "First")) == {"album_artist", "genre"}


def test_fill_writes_only_empty_fields(client):
    get = mb()
    run(filler(client, get))
    for s in songs_of(client, "First"):
        t = tags.read_tags(s["path"])
        assert t.album_artist == "Band" and t.genre == "Hard Rock"
        assert t.year == 2001  # had one: kept, though MusicBrainz says 1999
        assert t.title in ("Opening", "Closer")  # had one: kept
    with session(client.app.state.cfg.db_path) as conn:
        rows = conn.execute("SELECT user_id, field, old, new FROM tag_edits").fetchall()
        assert {(r[0], r[1], r[3]) for r in rows} == {(0, "album_artist", "Band"), (0, "genre", "Hard Rock")}
        assert conn.execute("SELECT COUNT(*) FROM mb_albums WHERE sig IS NOT NULL").fetchone()[0] == 2  # Second: checked, no match


def test_checked_album_not_looked_up_again(client):
    run(filler(client, mb()))
    again = mb()
    run(filler(client, again))
    assert again.calls == []  # its own writes didn't bring First back, and Second stays checked


def test_a_changed_album_is_looked_at_again(client, library):
    run(filler(client, mb()))
    from conftest import make_track
    make_track(library / "band" / "Second" / "CD2" / "02 Later.flac", title="Later", artist="band", album="Second",
               track=2, fmt="flac")
    client.app.state.scanner.run_once()
    again = mb()
    run(filler(client, again))
    assert any("second" in c.lower() for c in again.calls) and not any("first" in c.lower() for c in again.calls)


def test_busy_musicbrainz_leaves_album_unchecked(client):
    run(filler(client, mb(busy=True)))
    with session(client.app.state.cfg.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM mb_albums WHERE sig IS NOT NULL").fetchone()[0] == 0
    run(filler(client, mb()))
    assert tags.read_tags(songs_of(client, "First")[0]["path"]).genre == "Hard Rock"


def test_waits_for_a_running_tag_job(client, monkeypatch):
    job = client.app.state.tag_job
    real = job.start
    tries = []

    def busy_twice(*a, **kw):
        tries.append(1)
        return False if len(tries) <= 2 else real(*a, **kw)

    monkeypatch.setattr(job, "start", busy_twice)
    run(filler(client, mb(), busy_wait=0.01))
    assert len(tries) == 3
    assert tags.read_tags(songs_of(client, "First")[0]["path"]).genre == "Hard Rock"


def test_a_tag_job_busy_too_long_leaves_album_unchecked(client, monkeypatch):
    monkeypatch.setattr(client.app.state.tag_job, "start", lambda *a, **kw: False)
    run(filler(client, mb(), busy_wait=0.01, give_up=0.05))
    with session(client.app.state.cfg.db_path) as conn:
        first = conn.execute("SELECT a.key FROM albums a WHERE a.title = 'First'").fetchone()[0]
        assert conn.execute("SELECT sig FROM mb_albums WHERE album_key = ?", (first,)).fetchone() in (None, (None,))


def test_switch_off_stops(client):
    with session(client.app.state.cfg.db_path) as conn:
        mbfill.set_enabled(conn, False)
        conn.commit()
    get = mb()
    assert not filler(client, get).start()
    assert get.calls == []


def test_runs_after_scans_when_online(client, monkeypatch):
    monkeypatch.setattr(mbtags, "_get", mb())
    client.app.state.cfg.artist_info = True
    client.app.state.scanner.run_once()
    client.app.state.mb_filler.wait(60)
    assert tags.read_tags(songs_of(client, "First")[0]["path"]).genre == "Hard Rock"


def test_not_after_scans_when_offline(client, monkeypatch):
    get = mb()
    monkeypatch.setattr(mbtags, "_get", get)
    client.app.state.scanner.run_once()  # the test server has online lookups off
    client.app.state.mb_filler.wait(5)
    assert get.calls == []


def test_routes_show_and_switch(client, monkeypatch):
    monkeypatch.setattr(mbtags, "_get", mb())
    login(client)
    r = client.get("/api/admin/tags/musicbrainz").json()
    assert r["on"] is True and r["online"] is False and r["recent"] == []
    run(client.app.state.mb_filler)
    r = client.get("/api/admin/tags/musicbrainz").json()
    assert {(c["title"], c["field"], c["new"]) for c in r["recent"]} >= {("Opening", "genre", "Hard Rock")}
    assert client.put("/api/admin/tags/musicbrainz", json={"on": False}).json()["on"] is False
    assert client.get("/api/admin/tags/musicbrainz").json()["on"] is False


def test_a_tag_write_doesnt_wait_behind_measuring(client, monkeypatch):
    """Measuring after a scan holds the library for up to its turn (minutes): a tag write (the
    admin's or this pass's) asks it to give way, between songs."""
    import threading
    import time
    from shelf import app as shelf_app, background

    background.set_mode(client.app.state.cfg.db_path, "always")
    measuring = threading.Event()

    def endless(db_path, stop=None):
        measuring.set()
        end = time.monotonic() + 30
        while not stop.is_set() and time.monotonic() < end:
            time.sleep(0.02)
        return 0

    monkeypatch.setattr(shelf_app.loudness, "analyze_pending", endless)
    sm = client.app.state.scanner
    t = threading.Thread(target=sm.run_once, daemon=True)
    t.start()
    assert measuring.wait(30)
    started = time.monotonic()
    with sm.hold(timeout=10):
        took = time.monotonic() - started
    assert took < 3
    t.join(30)


def test_an_admin_save_waits_for_the_pass(client):
    """The pass writes an album at a time: an admin's save waits for it rather than being refused."""
    import threading
    import time
    from test_tagedit_api import album_id

    login(client)
    job = client.app.state.tag_job
    job.state.update(running=True, kind="musicbrainz")
    threading.Timer(0.5, lambda: job.state.update(running=False)).start()
    started = time.monotonic()
    r = client.post(f"/api/admin/tags/album/{album_id(client, 'First')}", json={"album": {"year": "1999"}})
    assert r.status_code == 200 and time.monotonic() - started >= 0.4


def test_a_title_that_matches_its_file_name_is_kept(client, library):
    """A song tagged "Opening" in "Opening.mp3" has a title, though it reads like its file name."""
    from conftest import make_track
    import shutil
    shutil.rmtree(library / "band")
    folder = library / "Band" / "2001 - First"
    for f in folder.glob("*.mp3"):
        f.rename(folder / (f.name.split(" ", 1)[1]))  # "Opening.mp3", "Closer.mp3"
    client.app.state.scanner.run_once()
    assert "title" in mbfill.gaps(songs_of(client, "First"))  # looks empty from the library
    run(filler(client, mb()))
    titles = {tags.read_tags(s["path"]).title for s in songs_of(client, "First")}
    assert titles == {"Opening", "Closer"}  # not MusicBrainz's "(Remaster)"
    assert tags.read_tags(songs_of(client, "First")[0]["path"]).genre == "Hard Rock"


def test_a_missing_title_is_filled(client, library):
    import subprocess
    folder = library / "Band" / "2001 - First"
    for f in folder.glob("*.mp3"):  # the title tags taken out
        out = f.with_name("x" + f.name)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-map_metadata", "0", "-metadata", "title=",
                        "-c", "copy", str(out)], check=True)
        out.replace(f)
    client.app.state.scanner.run_once()
    run(filler(client, mb()))
    titles = {tags.read_tags(s["path"]).title for s in songs_of(client, "First")}
    assert titles == {"Opening (Remaster)", "Closer (Remaster)"}


def test_albums_are_written_together(client, library, monkeypatch):
    """Each tag job re-reads the library's albums (seconds on the server): the pass writes a batch
    of albums in one job, not one job per album."""
    from conftest import make_track
    R2 = "22222222-2222-2222-2222-222222222222"
    make_track(library / "Band" / "Third" / "01 Up.mp3", title="Up", artist="Band", album="Third", track=1)
    make_track(library / "Band" / "Third" / "02 Down.mp3", title="Down", artist="Band", album="Third", track=2)
    client.app.state.scanner.run_once()
    first = mb()

    def get(url, timeout=20):
        if "query=" in url and "third" in url.lower():
            return json.dumps({"releases": [search_hit(R2, title="Third")]}).encode()
        if f"release/{R2}" in url:
            return json.dumps(release(R2, titles=("Up", "Down"), title="Third")).encode()
        return first(url, timeout)

    job = client.app.state.tag_job
    starts = []
    real = job.start
    monkeypatch.setattr(job, "start", lambda *a, **kw: (starts.append(len(a[1])), real(*a, **kw))[1])
    run(filler(client, get))
    assert len(starts) == 1 and starts[0] == 4  # First's two songs and Third's two, one job
    for title in ("First", "Third"):
        assert tags.read_tags(songs_of(client, title)[0]["path"]).genre == "Hard Rock"
    again = mb()
    run(filler(client, again))
    assert again.calls == []  # both remembered as done


def test_switched_off_mid_pass_writes_nothing_more(client, monkeypatch):
    f = filler(client, None)
    real = f._look

    def look_then_off(key):
        got = real(key)
        with session(client.app.state.cfg.db_path) as conn:
            mbfill.set_enabled(conn, False)
            conn.commit()
        return got

    monkeypatch.setattr(mbtags, "_get", mb())
    monkeypatch.setattr(f, "_look", look_then_off)
    run(f)
    assert tags.read_tags(songs_of(client, "First")[0]["path"]).genre is None


def _checked(client, title):
    with session(client.app.state.cfg.db_path) as conn:
        r = conn.execute("SELECT m.sig FROM mb_albums m JOIN albums a ON a.key = m.album_key WHERE a.title = ?",
                         (title,)).fetchone()
        return bool(r and r[0])


def test_a_song_that_couldnt_be_written_leaves_its_album_for_the_next_pass(client, monkeypatch):
    """A file that couldn't be written (locked, read-only) isn't taken as done: the next pass tries again."""
    from shelf import tagedit
    from shelf.tagwrite import TagWriteError
    real = tagedit.write_tags
    locked = songs_of(client, "First")[0]["path"]

    def write(path, changes):
        if str(path) == locked:
            raise TagWriteError("The file is in use")
        return real(path, changes)

    monkeypatch.setattr(tagedit, "write_tags", write)
    run(filler(client, mb()))
    assert not _checked(client, "First")
    monkeypatch.setattr(tagedit, "write_tags", real)
    run(filler(client, mb()))
    assert all(tags.read_tags(s["path"]).genre == "Hard Rock" for s in songs_of(client, "First"))
    assert _checked(client, "First")


def test_a_job_that_went_wrong_leaves_its_albums_for_the_next_pass(client, monkeypatch):
    job = client.app.state.tag_job
    monkeypatch.setattr(job, "_edit", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    run(filler(client, mb()))
    assert not _checked(client, "First")


def test_an_admin_save_while_the_pass_waits_to_write_is_kept(client, monkeypatch):
    """The pass holds an album's edits for a while before writing them: a field the admin filled
    in the meantime isn't overwritten with MusicBrainz's."""
    from test_tagedit_api import album_id, wait_job
    login(client)
    f = filler(client, mb())
    real = f._look

    def look_then_save(key):
        got = real(key)
        if got and got[1]:
            r = client.post(f"/api/admin/tags/album/{album_id(client, 'First')}", json={"album": {"genre": "Jazz"}})
            assert r.status_code == 200
            wait_job(client)
        return got

    monkeypatch.setattr(f, "_look", look_then_save)
    run(f)
    for s in songs_of(client, "First"):
        t = tags.read_tags(s["path"])
        assert t.genre == "Jazz" and t.album_artist == "Band"  # the admin's genre kept; the empty field filled


def test_an_admin_save_isnt_refused_when_the_pass_takes_the_job_first(client, monkeypatch):
    """The pass can start a write between the save's check and its start: the save waits for it."""
    import threading
    from test_tagedit_api import album_id
    login(client)
    job = client.app.state.tag_job
    real = job.start
    tries = []

    def taken_once(*a, **kw):
        tries.append(1)
        if len(tries) == 1:
            job.state.update(running=True, kind="musicbrainz")
            threading.Timer(0.3, lambda: job.state.update(running=False)).start()
            return False
        return real(*a, **kw)

    monkeypatch.setattr(job, "start", taken_once)
    r = client.post(f"/api/admin/tags/album/{album_id(client, 'First')}", json={"album": {"year": "1999"}})
    assert r.status_code == 200 and len(tries) == 2
