"""The plugin host: finds plugins, loads them, and calls them safely.

Plugins live in the data folder:
- plugins/<id>/<version>/  installed from the store (stage 3); the newest version loads;
- plugins-dev/<id>/        the admin's own, while developer mode is on; reloaded when edited.

Each is a folder with plugin.toml and plugin.py (and optionally pages/, vendor/ and its own
modules, imported relatively: `from . import helpers`). plugin.py is loaded as a package named
shelf_plugin_<id>; vendor/ goes on sys.path for the libraries it carries.

Every call into a plugin goes through `call`: run on a thread pool, waited on for a time limit,
errors caught and written to the plugin's log. Five failures (errors or time-outs) within ten
minutes switch the plugin off for the whole server, with the reason, and unload it.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
import threading
import time
import traceback
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from pathlib import Path

from . import TOOLKIT, Hook, Plugin, grants, manifest as manifests
from .context import Context
from . import theme as themes
from .state import State

log = logging.getLogger("shelf.plugins")

def started_late(began: float, limit: float, started: threading.Event) -> bool:
    """Whether a call only got a thread in the second half of its time (so a time-out isn't all its own doing)."""
    return getattr(started, "at", began) - began > limit / 2


class PluginFailed(Exception):
    """A plugin call that raised or took too long (host.call with raise_errors)."""


FAILURES = 5          # this many…
FAILURE_WINDOW = 600  # …within this many seconds switch a plugin off


@dataclass
class Loaded:
    id: str
    folder: Path
    source: str                         # "store" or "dev"
    manifest: manifests.Manifest | None
    plugin: Plugin | None               # None when it couldn't load (see error) or was unloaded
    error: str | None = None
    module: str = ""
    stamp: float = 0.0                  # newest file time, for developer mode
    theme: dict | None = None           # its theme.toml (theme.py), if it has one

    @property
    def name(self) -> str:
        return self.manifest.name if self.manifest else self.id


def _version_key(v: str):
    return tuple(int(p) if p.isdigit() else 0 for p in v.split("."))


def _newest_mtime(folder: Path) -> float:
    """When the plugin's own files last changed (Python's __pycache__ doesn't count: importing writes it)."""
    return max((p.stat().st_mtime for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts), default=0.0)


class Host:
    def __init__(self, data_dir: Path, db, state: State, library, actions, dev_mode):
        self.data_dir = Path(data_dir)
        self.db = db
        self.state = state
        self.library = library
        self.actions = actions
        self.dev_mode = dev_mode          # a function: is developer mode on?
        self._loaded: dict[str, Loaded] = {}
        self._lock = threading.RLock()          # the list of plugins (held only briefly)
        self._loading = threading.RLock()       # one scan or reload at a time (imports happen under this, not _lock)
        # Calls someone waits for (rows, search, lyrics) and longer ones (events, routes) on
        # separate threads, so slow background work never holds up a page.
        self._fast = ThreadPoolExecutor(8, thread_name_prefix="plugin")
        self._slow = ThreadPoolExecutor(8, thread_name_prefix="plugin-bg")
        self._failures: dict[tuple, deque] = defaultdict(deque)

    def close(self) -> None:
        self._fast.shutdown(wait=False, cancel_futures=True)
        self._slow.shutdown(wait=False, cancel_futures=True)

    # ---- finding and loading ----

    def _folders(self) -> dict[str, tuple[Path, str]]:
        found: dict[str, tuple[Path, str]] = {}
        store = self.data_dir / "plugins"
        if store.is_dir():
            for pdir in sorted(store.iterdir()):
                # (a folder starting with "." is an install still unpacking: store.py)
                versions = [v for v in pdir.iterdir() if v.is_dir() and not v.name.startswith(".") and (v / "plugin.toml").is_file()] if pdir.is_dir() else []
                if versions:
                    found[pdir.name] = (max(versions, key=lambda v: _version_key(v.name)), "store")
        dev = self.data_dir / "plugins-dev"
        if self.dev_mode() and dev.is_dir():
            for pdir in sorted(dev.iterdir()):
                if pdir.is_dir() and (pdir / "plugin.toml").is_file():
                    found[pdir.name] = (pdir, "dev")  # the admin's own copy wins while developing
        return found

    def scan(self) -> list[Loaded]:
        """Load what's in the folders now; drop what's gone."""
        with self._loading:
            folders = self._folders()
            for gone in set(self._loaded) - set(folders):
                self.unload(gone, forget=True)
            for key, (folder, source) in folders.items():
                cur = self._loaded.get(key)
                # Loaded, or failed and not edited since: leave it (a switched-off one loads again
                # when the admin turns it back on: reload()).
                if cur and cur.folder == folder and (cur.plugin is not None or _newest_mtime(folder) <= cur.stamp):
                    continue
                self._load(key, folder, source)
            return self.plugins()

    def _load(self, key: str, folder: Path, source: str) -> Loaded:
        with self._loading:
            item = self._import(key, folder, source)
            with self._lock:
                self._loaded[key] = item
            return item

    def _import(self, key: str, folder: Path, source: str) -> Loaded:
        """Read and import a plugin (without holding the list's lock, so pages aren't held up)."""
        self.unload(key)
        stamp = _newest_mtime(folder)
        try:
            m = manifests.read(folder)
        except manifests.ManifestError as e:
            return Loaded(key, folder, source, None, None, f"plugin.toml: {e}", stamp=stamp)
        if m.id != key:
            return Loaded(key, folder, source, m, None, f"The folder must be named {m.id}, after the plugin's id (it's named {key})", stamp=stamp)
        if not manifests.toolkit_fits(m.toolkit, TOOLKIT):
            return Loaded(m.id, folder, source, m, None, f"It needs toolkit {m.toolkit}; this Shelf has {TOOLKIT}", stamp=stamp)
        name = "shelf_plugin_" + m.id.replace("-", "_")
        try:
            vendor = folder / "vendor"
            if vendor.is_dir() and str(vendor) not in sys.path:
                sys.path.append(str(vendor))
            spec = importlib.util.spec_from_file_location(name, folder / "plugin.py", submodule_search_locations=[str(folder)])
            if spec is None or spec.loader is None:
                raise ImportError("There's no plugin.py")
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            plugin = getattr(module, "plugin", None)
            if not isinstance(plugin, Plugin):
                raise ImportError("plugin.py needs `plugin = Plugin()` (from shelf.plugins import Plugin)")
            item = Loaded(m.id, folder, source, m, plugin, None, name, stamp, themes.read(folder))
            for skipped in plugin.skipped:
                self.state.log(m.id, "warn", f"needs a newer Shelf: {skipped}")
        except BaseException as e:  # a plugin's import can raise anything, even SystemExit
            self._drop_module(name)
            detail = "".join(traceback.format_exception_only(type(e), e)).strip()
            item = Loaded(m.id, folder, source, m, None, detail, stamp=stamp)
            self.state.log(m.id, "error", f"Couldn't load: {detail}")
        return item

    @staticmethod
    def _drop_module(name: str) -> None:
        for mod in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
            sys.modules.pop(mod, None)

    def unload(self, key: str, forget: bool = False) -> None:
        """Stop using a plugin (its code leaves memory); `forget` also drops it from the list."""
        with self._lock:
            item = self._loaded.get(key)
            if not item:
                return
            if item.module:
                self._drop_module(item.module)
            if forget:
                del self._loaded[key]
            else:
                item.plugin, item.module = None, ""

    def reload(self, key: str) -> Loaded | None:
        item = self._loaded.get(key)
        return self._load(key, item.folder, item.source) if item else None

    def check_dev(self) -> list[str]:
        """Developer mode: reload plugins whose files changed (and pick up new or removed ones).
        Returns the ids reloaded."""
        changed = []
        with self._loading:
            before = set(self._loaded)
            for item in list(self._loaded.values()):
                if item.source == "dev" and item.folder.is_dir() and _newest_mtime(item.folder) > item.stamp:
                    self._load(item.id, item.folder, "dev")
                    changed.append(item.id)
            self.scan()
            changed += sorted(set(self._loaded) - before)
        return changed

    def plugins(self) -> list[Loaded]:
        with self._lock:
            return sorted(self._loaded.values(), key=lambda p: p.name.casefold())

    def get(self, key: str) -> Loaded | None:
        return self._loaded.get(key)

    # ---- who it's on for ----

    def active(self, key: str, user_id: int | None) -> bool:
        """Loaded and on for the server, and (for a person) on for them too."""
        item = self._loaded.get(key)
        if not item or item.plugin is None or not self.state.server(key)[0]:
            return False
        return user_id is None or self.state.person(key, user_id)[0]

    def hooks(self, kind: str, user_id: int | None) -> list[tuple[Loaded, Hook]]:
        """The hooks of this kind to call: for a person, the personal ones of plugins they turned on;
        with no person, the server ones of plugins on for the server."""
        out = []
        for item in self.plugins():
            if item.plugin is None:
                continue
            for h in item.plugin.hooks:
                if h.kind != kind or h.server != (user_id is None):
                    continue
                if self.active(item.id, user_id):
                    out.append((item, h))
        return out

    def context(self, key: str, user_id: int | None) -> Context:
        item = self._loaded[key]
        m = item.manifest
        user = None
        if user_id is not None:
            with self.db() as conn:
                r = conn.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
            user = {"id": r["id"], "name": r["username"]} if r else {"id": user_id, "name": ""}
        _, server_values, _ = self.state.server(key)
        mine = self.state.person(key, user_id)[1] if user_id is not None else {}
        files = self.data_dir / "plugin-data" / key
        files.mkdir(parents=True, exist_ok=True)
        return Context(key, user, self._clean(m.settings, mine), self._clean(m.server_settings, server_values),
                       self.state, files, self.library, self.actions,
                       permissions=grants.effective(m, self.state, key, user_id))

    @staticmethod
    def _clean(fields, values: dict) -> dict:
        try:
            return manifests.clean(fields, values)
        except manifests.ManifestError:
            return manifests.defaults(fields)

    # ---- calling ----

    def call(self, key: str, hook: Hook, ctx: Context, *args, limit: float = 1.5, raise_errors: bool = False, **kwargs):
        """Run a hook with a time limit. Its answer, or None when it failed or took too long
        (with raise_errors, PluginFailed instead)."""
        started = threading.Event()

        def run():
            started.at = time.monotonic()
            started.set()
            return hook.fn(ctx, *args, **kwargs)

        future = (self._fast if limit <= 5 else self._slow).submit(run)
        began = time.monotonic()
        try:
            return future.result(timeout=limit)
        except FutureTimeout:
            if not started.is_set() or started_late(began, limit, started):
                # It was still waiting for a free thread (other plugins were busy): not its fault.
                future.cancel()
                self.state.log(key, "info", f"{hook.kind} {hook.name} skipped: Shelf was busy with other plugins")
                if raise_errors:
                    raise PluginFailed("Shelf was busy with other plugins; try again")
                return None
            message = f"{hook.kind} {hook.name} took longer than {limit:g} s"
        except BaseException as e:
            message = f"{hook.kind} {hook.name}: {''.join(traceback.format_exception_only(type(e), e)).strip()}"
        # A personal part failing for one person counts against them, not everyone.
        person = ctx.user["id"] if ctx.user and not hook.server else None
        self._failed(key, message, person)
        if raise_errors:
            raise PluginFailed(message)
        return None

    def _failed(self, key: str, message: str, person: int | None = None) -> None:
        self.state.log(key, "error", message)
        now = time.monotonic()
        q = self._failures[(key, person)]
        q.append(now)
        while q and now - q[0] > FAILURE_WINDOW:
            q.popleft()
        if len(q) >= FAILURES and person is not None:
            q.clear()
            reason = f"Switched off for person {person} after {FAILURES} failures in {FAILURE_WINDOW // 60} minutes. The last: {message}"
            self.state.set_person(key, person, on=False)
            self.state.log(key, "error", reason)
            return
        if len(q) >= FAILURES:
            q.clear()
            reason = f"Switched off after {FAILURES} failures in {FAILURE_WINDOW // 60} minutes. The last: {message}"
            self.state.set_server(key, on=False, off_reason=reason)
            self.state.log(key, "error", reason)
            self.unload(key)
            log.warning("Plugin %s switched off: %s", key, message)
