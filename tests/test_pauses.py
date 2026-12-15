"""The server notes the moments it stops answering, and what it was doing then (Admin, Server speed).

Most requests take a few milliseconds, but now and then everything waited 0.4 to 1.8 seconds on the
owner's server: one piece of work holding up the rest. pauses.py notices the event loop falling
behind and records where it was, so the cause can be read off the Admin page, not guessed.
"""

import asyncio
import random
import threading
import time

from shelf.pauses import Pauses
from test_api import login


def run_loop(watch: Pauses, work):
    """Runs an event loop with `watch` on it, does `work(loop)`, and stops it."""
    loop = asyncio.new_event_loop()
    ready = threading.Event()

    def main():
        asyncio.set_event_loop(loop)
        loop.call_soon(lambda: (watch.start(loop), ready.set()))
        loop.run_forever()

    t = threading.Thread(target=main, daemon=True)
    t.start()
    ready.wait(2)
    try:
        work(loop)
    finally:
        watch.stop()
        loop.call_soon_threadsafe(loop.stop)
        t.join(2)
        loop.close()


def stuck_in_a_slow_lookup():
    time.sleep(0.45)


def test_a_pause_is_recorded_with_where_it_was():
    watch = Pauses(after=0.15, beat=0.02)

    def work(loop):
        time.sleep(0.1)
        loop.call_soon_threadsafe(stuck_in_a_slow_lookup)
        time.sleep(0.8)

    run_loop(watch, work)
    pauses = watch.report()["pauses"]
    assert len(pauses) == 1, pauses
    p = pauses[0]
    assert 0.35 <= p["seconds"] <= 0.8, p
    assert "stuck_in_a_slow_lookup" in p["where"], p
    assert any("stuck_in_a_slow_lookup" in line for line in p["stack"])
    assert abs(p["at"] - (time.time() - 0.8)) < 1.0


def frozen_in_c(numbers):
    numbers.sort()  # one C call: holds Python's lock throughout, so no other thread runs either


def test_a_pause_that_stops_every_thread_is_still_placed():
    """On the owner's server most pauses read "somewhere Shelf couldn't see": the whole process
    stopped, the watcher thread too. A watchdog outside Python (faulthandler) still sees it."""
    watch = Pauses(after=0.15, beat=0.02)
    numbers = [random.random() for _ in range(6_000_000)]

    def work(loop):
        time.sleep(0.2)
        loop.call_soon_threadsafe(frozen_in_c, numbers)
        time.sleep(0.3)
        while not watch.report()["pauses"] and time.time() < deadline:
            time.sleep(0.05)

    deadline = time.time() + 10
    run_loop(watch, work)
    pauses = watch.report()["pauses"]
    assert pauses, "the freeze wasn't recorded"
    p = pauses[0]
    assert "frozen_in_c" in p["where"], p
    assert any("frozen_in_c" in line for line in p["stack"]), p


def test_a_steady_loop_records_nothing():
    watch = Pauses(after=0.15, beat=0.02)
    run_loop(watch, lambda loop: time.sleep(0.5))
    assert watch.report()["pauses"] == []


def test_only_the_latest_are_kept():
    watch = Pauses(after=0.1, beat=0.02, keep=2)

    def work(loop):
        for _ in range(3):
            loop.call_soon_threadsafe(time.sleep, 0.2)
            time.sleep(0.4)

    run_loop(watch, work)
    assert len(watch.report()["pauses"]) == 2


def test_slow_requests_are_listed_newest_first():
    watch = Pauses(keep=2)
    watch.slow_request("GET", "/api/albums", 1.5)
    watch.slow_request("GET", "/api/home", 2.0)
    watch.slow_request("POST", "/api/scan", 3.25)
    slow = watch.report()["slow"]
    assert [s["path"] for s in slow] == ["/api/scan", "/api/home"]
    assert slow[0] == {"at": slow[0]["at"], "method": "POST", "path": "/api/scan", "seconds": 3.25}


def test_admins_read_them(client):
    login(client)
    r = client.get("/api/admin/pauses")
    assert r.status_code == 200
    body = r.json()
    assert body["pauses"] == [] and body["slow"] == []
    assert body["since"] <= time.time()
    assert body["after"] > 0
