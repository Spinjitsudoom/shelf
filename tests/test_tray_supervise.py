"""The Windows tray's rule for starting the server again after it stops by itself
(packaging/windows/supervise.py; the tray itself only runs on Windows)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging" / "windows"))

import supervise  # noqa: E402


def test_a_crash_is_restarted_and_logged():
    r = supervise.Restarts()
    go, line = r.stopped(exit_code=3221225477, ran_for=120)
    assert go
    assert "stopped by itself (exit code 3221225477) after 2 min" in line and "starting it again" in line


def test_gives_up_after_five_quick_crashes_in_a_row():
    r = supervise.Restarts()
    for _ in range(5):
        assert r.stopped(exit_code=1, ran_for=5)[0]
    go, line = r.stopped(exit_code=1, ran_for=5)
    assert not go and "6 times in a row" in line and "Restart the server" in line


def test_crashes_far_apart_never_add_up():
    """A server that ran a while before stopping starts the count again: crashes days apart
    mustn't make the tray give up for good."""
    r = supervise.Restarts()
    for _ in range(20):
        assert r.stopped(exit_code=1, ran_for=supervise.HEALTHY_AFTER + 1)[0]


def test_a_manual_restart_clears_the_count():
    r = supervise.Restarts()
    for _ in range(5):
        r.stopped(exit_code=1, ran_for=1)
    r.reset()
    assert r.stopped(exit_code=1, ran_for=1)[0]
