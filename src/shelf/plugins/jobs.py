"""Plugin jobs: work plugins do in the background, each run in its own low-priority process
(runner.py) so heavy work never slows streaming or the apps, and killed if it runs too long.

`every` jobs run when due (the last run is kept in the plugin's shared storage, or the person's
for per-person jobs); `on="library.scanned"` jobs run after a scan (seams.Events calls run()).
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from pathlib import Path

from .. import procs

log = logging.getLogger("shelf.plugins")

JOB_LIMIT = 60  # seconds a run may take


class Scheduler:
    def __init__(self, host, db_path: Path):
        self.host, self.db_path = host, Path(db_path)
        self._running: set[tuple] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        threading.Thread(target=self._loop, name="plugin-jobs", daemon=True).start()

    def _loop(self) -> None:
        while True:
            time.sleep(30)
            try:
                self.tick(time.time())
            except Exception:
                log.exception("Plugin jobs")

    def tick(self, now: float) -> None:
        """Start every job that's due."""
        for item, hook in self.host.hooks("job", None):
            if hook.options.get("every"):
                self._maybe(item.id, hook, None, now)
        for item in self.host.plugins():
            if item.plugin is None:
                continue
            for hook in item.plugin.hooks:
                if hook.kind == "job" and hook.options.get("per_person") and hook.options.get("every"):
                    for uid in self.host.state.people_on(item.id):
                        if self.host.active(item.id, uid):
                            self._maybe(item.id, hook, uid, now)

    def _maybe(self, key: str, hook, user_id: int | None, now: float) -> None:
        last = self.host.state.store_get(key, user_id or 0, f"job:{hook.name}", 0) or 0
        if now - last < hook.options["every"]:
            return
        self.host.state.store_set(key, user_id or 0, f"job:{hook.name}", now)
        self.run(key, hook, user_id)

    def run(self, key: str, hook, user_id: int | None) -> None:
        """Run one job now, in the background (not twice at once)."""
        tag = (key, hook.name, user_id)
        with self._lock:
            if tag in self._running:
                return
            self._running.add(tag)
        threading.Thread(target=self._run, args=(key, hook, user_id, tag), name=f"plugin-job-{key}", daemon=True).start()

    def _run(self, key: str, hook, user_id: int | None, tag: tuple) -> None:
        item = self.host.get(key)
        try:
            cmd = procs.python_module("shelf.plugins.runner", "--folder", str(item.folder), "--data", str(self.host.data_dir),
                                      "--db", str(self.db_path), "--job", hook.name, "--user", str(user_id or "-"))
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=JOB_LIMIT, **procs.low_priority())
            if p.returncode != 0:
                self.host._failed(key, f"job {hook.name}: {(p.stderr or p.stdout).strip().splitlines()[-1] if (p.stderr or p.stdout).strip() else f'exit {p.returncode}'}")
        except subprocess.TimeoutExpired:
            self.host._failed(key, f"job {hook.name} took longer than {JOB_LIMIT} s")
        except Exception as e:
            self.host._failed(key, f"job {hook.name}: {e}")
        finally:
            with self._lock:
                self._running.discard(tag)
