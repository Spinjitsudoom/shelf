from shelf.db import init_db, session
from shelf.plugins.state import State


def state(tmp_path):
    path = tmp_path / "library.db"
    init_db(path)
    with session(path) as conn:  # three people
        for name in ("ann", "bob", "cat"):
            conn.execute("INSERT INTO users(username, pw_hash, created_at) VALUES (?, 'x', 0)", (name,))
    return State(lambda: session(path))


def test_server_and_personal_settings_are_separate(tmp_path):
    s = state(tmp_path)
    assert s.server("p") == (False, {}, None)
    s.set_server("p", on=True, settings={"api_key": "k"})
    assert s.server("p") == (True, {"api_key": "k"}, None)
    s.set_server("p", on=False, off_reason="Kept failing")
    assert s.server("p") == (False, {"api_key": "k"}, "Kept failing")
    s.set_server("p", on=True)
    assert s.server("p")[2] is None  # turning it back on clears the reason

    s.set_person("p", 1, on=True, settings={"days": 30})
    s.set_person("p", 2, settings={"days": 5})
    assert s.person("p", 1) == (True, {"days": 30})
    assert s.person("p", 2) == (False, {"days": 5})
    assert s.person("p", 3) == (False, {})
    assert s.people_on("p") == [1]


def test_store_per_person_and_shared(tmp_path):
    s = state(tmp_path)
    s.store_set("p", 1, "last", {"song": 7})
    s.store_set("p", 0, "last", "shared")
    assert s.store_get("p", 1, "last") == {"song": 7}
    assert s.store_get("p", 2, "last", "nope") == "nope"
    assert s.store_get("p", 0, "last") == "shared"
    assert s.store_keys("p", 1) == ["last"]
    s.store_delete("p", 1, "last")
    assert s.store_get("p", 1, "last") is None
    s.store_set("p", 1, "old", 1)
    s.store_delete_older_than("p", 1, -1)  # everything is older than a moment from now
    assert s.store_keys("p", 1) == []


def test_log_keeps_the_newest_500(tmp_path):
    s = state(tmp_path)
    for i in range(520):
        s.log("p", "info", f"line {i}")
    lines = s.logs("p", limit=1000)
    assert len(lines) == 500 and lines[0]["message"] == "line 519"
