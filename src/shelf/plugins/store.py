"""The Shelf plugin store: installing, updating and removing reviewed plugins.

The store is a GitHub repository the owner runs (its seed is store/ in Shelf's repository).
Developers send a plugin's source as a pull request; the owner reviews it and merges; the
store's workflow then builds the zip from exactly that source and lists it in index.json with
its SHA-256:

    {"format": 1, "plugins": [{"id", "name", "author", "summary", "what_it_uses", "homepage",
      "icon", "tags", "author_avatar", "official",       (newer stores; older ones leave them out)
      "permissions",                                      (what it asks for; also per version, which wins)
      "versions": [{"version", "toolkit", "url", "sha256", "size", "published", "permissions"}]}]}

Shelf only installs what index.json lists, and only when the download's hash matches, so the
code reaching a server is the code that was reviewed. A version installs to
<data>/plugins/<id>/<version>/ and loads with no restart; an update loads the new version and
then deletes the old; settings and data are kept by id, so they carry over.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import shutil
import stat
import threading
import time
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from .. import __version__
from . import PERMISSION_TEXT, PERMISSIONS, TOOLKIT, manifest as manifests

log = logging.getLogger("shelf.plugins.store")

MAX_DOWNLOAD = 50 * 1024 * 1024     # a plugin's zip
MAX_UNPACKED = 200 * 1024 * 1024    # what it unpacks to
MAX_FILES = 2000
CACHE_FOR = 600                     # seconds the store's list is kept before asking again
CHECK_EVERY = 6 * 3600              # background check for plugin updates
VERSION = re.compile(r"^\d+(\.\d+){0,2}$")  # as the store's publish.py allows


class StoreError(Exception):
    """Something the admin should read: the store couldn't be reached, a download didn't match…"""


def _fetch(url: str, limit: int, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"Shelf/{__version__} (plugin store)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(limit + 1)
    except Exception as e:
        raise StoreError(f"Couldn’t reach the plugin store ({e})") from None
    if len(data) > limit:
        raise StoreError("That download is too big")
    return data


def _version_key(v: str):
    return tuple(int(p) if p.isdigit() else 0 for p in str(v).split("."))


WEB = re.compile(r"https://[^\s\"'<>]+")


def web_address(url) -> str:
    """An https address, else "". Pictures and links from index.json (someone else's text) and
    plugin.toml go into pages as they are: no javascript: or data:, and no plain http (mixed
    content on an https Shelf, cleartext on Android)."""
    return url if isinstance(url, str) and WEB.fullmatch(url) else ""


def _tags(raw) -> list[str]:
    """The valid tags, once each, at most five (a newer store may list tags this Shelf can't read)."""
    out: list[str] = []
    for t in raw if isinstance(raw, list) else []:
        if isinstance(t, str) and manifests.TAG.fullmatch(t) and t not in out:
            out.append(t)
    return out[:manifests.TAGS_MAX]


def _labels(raw) -> list[str]:
    """The names of the settings a plugin asks for (shown before installing), as plain text."""
    return [str(x)[:120] for x in raw if isinstance(x, str) and x.strip()][:30] if isinstance(raw, list) else []


def _perms(raw) -> list[str] | None:
    """The permissions a listing says it asks for, as names: None when the store doesn't say (an older
    store), so nothing is shown rather than a guess. Only for showing before installing: what's
    approved comes from the installed plugin.toml."""
    if not isinstance(raw, list):
        return None
    out: list[str] = []
    for x in raw:
        if isinstance(x, str) and manifests.PERMISSION_NAME.match(x.strip().lower()) and x.strip().lower() not in out:
            out.append(x.strip().lower())
    return out[:20]


def _shown(version_perms, plugin_perms) -> list[dict] | None:
    """What the store page shows ("It can: …"): the version's list, else the plugin's; the ones this
    Shelf knows, with their text. None when the store says nothing."""
    names = version_perms if version_perms is not None else plugin_perms
    if names is None:
        return None
    return [{"name": n, "text": PERMISSION_TEXT[n]} for n in PERMISSIONS if n in names]


def parse_index(raw: bytes | str) -> list[dict]:
    """The store's plugins, each with its versions newest first. Entries that don't make sense are
    left out, so one bad listing never hides the rest."""
    try:
        data = json.loads(raw)
    except ValueError:
        raise StoreError("The plugin store’s list can’t be read") from None
    out = []
    listed = data.get("plugins") if isinstance(data, dict) else None
    for p in listed if isinstance(listed, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not manifests.ID.match(p["id"]):
            continue
        versions = []
        for v in p["versions"] if isinstance(p.get("versions"), list) else []:
            if not (isinstance(v, dict) and all(isinstance(v.get(k), str) and v[k] for k in ("version", "toolkit", "url", "sha256"))):
                continue
            if not VERSION.match(v["version"]):  # it names a folder: digits and dots only
                continue
            try:
                manifests.toolkit_fits(v["toolkit"])
            except ValueError:
                continue
            versions.append({"version": v["version"], "toolkit": v["toolkit"], "url": v["url"], "sha256": v["sha256"].lower(),
                             "size": v.get("size") if isinstance(v.get("size"), int) else None,
                             "published": v.get("published") if isinstance(v.get("published"), str) else None,
                             "permissions": _perms(v.get("permissions"))})
        if not versions:
            continue
        versions.sort(key=lambda v: _version_key(v["version"]), reverse=True)
        out.append({"id": p["id"], "name": str(p.get("name") or p["id"]), "author": str(p.get("author") or ""),
                    "summary": str(p.get("summary") or ""), "what_it_uses": str(p.get("what_it_uses") or ""),
                    "homepage": web_address(p.get("homepage")), "icon": web_address(p.get("icon")), "tags": _tags(p.get("tags")),
                    "author_avatar": web_address(p.get("author_avatar")), "official": p.get("official") is True,
                    "settings": _labels(p.get("settings")), "server_settings": _labels(p.get("server_settings")),
                    "permissions": _perms(p.get("permissions")), "versions": versions})
    return sorted(out, key=lambda p: p["name"].casefold())


def unpack(data: bytes, into: Path) -> None:
    """Unpack a plugin's zip into `into`, safely: no absolute paths, no way out of the folder, no
    links, within the size and file limits. When everything sits in one top folder, that folder is
    the plugin (zips made by "compress this folder")."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise StoreError("That download isn’t a zip") from None
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise StoreError("That plugin has too many files")
        if sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise StoreError("That plugin is too big once unpacked")
        names = []
        for i in infos:
            p = PurePosixPath(i.filename.replace("\\", "/"))
            if p.is_absolute() or ".." in p.parts or (p.parts and ":" in p.parts[0]):
                raise StoreError(f"That plugin has a file outside its folder ({i.filename})")
            if stat.S_ISLNK(i.external_attr >> 16):
                raise StoreError(f"That plugin has a link in it ({i.filename})")
            names.append(p)
        tops = {p.parts[0] for p in names if len(p.parts) > 1}
        strip = len(tops) == 1 and all(len(p.parts) > 1 for p in names) and PurePosixPath("plugin.toml") not in names
        into.mkdir(parents=True)
        for i, p in zip(infos, names):
            rel = PurePosixPath(*p.parts[1:]) if strip else p
            target = into.joinpath(*rel.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


class Store:
    def __init__(self, data_dir: Path, host, url: str, meta_get, meta_set, fetch=_fetch):
        """`meta_get`/`meta_set` keep the admin's "install updates by themselves" choice."""
        self.root = Path(data_dir) / "plugins"
        self.host = host
        self.url = url
        self._meta_get, self._meta_set = meta_get, meta_set
        self._fetch = fetch
        self._index: list[dict] | None = None
        self.checked_at: float | None = None
        self.error: str | None = None
        self._lock = threading.RLock()   # one install, update or removal at a time
        self._stop = threading.Event()

    # ---- the store's list ----

    def index(self, fresh: bool = False) -> list[dict]:
        """The store's plugins (kept for 10 minutes). Raises StoreError when it can't be read and
        there's no earlier copy."""
        if fresh or self._index is None or time.time() - (self.checked_at or 0) > CACHE_FOR:
            try:
                self._index = parse_index(self._fetch(self.url, 5 * 1024 * 1024))
                self.error = None
            except StoreError as e:
                self.error = str(e)
                if self._index is None:
                    raise
            finally:
                self.checked_at = time.time()
        return self._index

    def cached(self, pid: str) -> dict | None:
        """The plugin's entry in the list already fetched, if any (no waiting on the network)."""
        return next((p for p in self._index or [] if p["id"] == pid), None)

    @staticmethod
    def offered(entry: dict) -> dict | None:
        """The newest version this Shelf's toolkit can run."""
        return next((v for v in entry["versions"] if manifests.toolkit_fits(v["toolkit"], TOOLKIT)), None)

    def installed(self, pid: str) -> str | None:
        """The version installed from the store (the newest folder), if any."""
        if not manifests.ID.match(pid):
            return None
        folder = self.root / pid
        versions = [v.name for v in folder.iterdir() if v.is_dir() and not v.name.startswith(".")] if folder.is_dir() else []
        return max(versions, key=_version_key) if versions else None

    def listing(self, fresh: bool = False) -> list[dict]:
        """The store as Admin shows it: each plugin, what it would install, and what's here now."""
        return self._listing(self.index(fresh))

    def _listing(self, index: list[dict]) -> list[dict]:
        out = []
        for p in index:
            v = self.offered(p)
            have = self.installed(p["id"])
            loaded = self.host.get(p["id"])
            out.append({"id": p["id"], "name": p["name"], "author": p["author"], "summary": p["summary"],
                        "whatItUses": p["what_it_uses"], "homepage": p["homepage"], "icon": p["icon"], "tags": p["tags"],
                        "version": v["version"] if v else p["versions"][0]["version"],
                        "fits": v is not None, "needs": None if v else p["versions"][0]["toolkit"],
                        "installed": have, "developer": bool(loaded and loaded.source == "dev"),
                        "update": bool(v and have and _version_key(v["version"]) > _version_key(have)),
                        "authorAvatar": p["author_avatar"], "official": p["official"],
                        "settings": p["settings"], "serverSettings": p["server_settings"],
                        "published": (v or p["versions"][0])["published"], "size": (v or p["versions"][0])["size"],
                        "permissions": _shown((v or p["versions"][0]).get("permissions"), p.get("permissions"))})
        return out

    def updates(self, ask: bool = True) -> dict[str, str]:
        """Plugins with a newer version in the store: id → that version. Empty when the store
        can't be reached. `ask=False` only looks at the list already fetched (no waiting on the network)."""
        try:
            listing = self.listing() if ask else self._listing(self._index or [])
        except StoreError:
            return {}
        return {p["id"]: p["version"] for p in listing if p["update"]}

    # ---- installing ----

    def install(self, pid: str, reuse: bool = False, turn_on: bool = False) -> str:
        """Install (or update to) the newest version the store offers for this Shelf. Returns the
        version. Raises StoreError saying what went wrong; the version that was there stays.

        `reuse`: when any version is already on the server, use it (someone else installed it:
        nothing is downloaded). `turn_on`: a fresh install is turned on for the server. Off unless
        asked: the caller turns it on once its permissions are approved."""
        with self._lock:
            if reuse and self.installed(pid):
                return self.installed(pid)
            entry = next((p for p in self.index() if p["id"] == pid), None)
            if entry is None:
                raise StoreError("That plugin isn’t in the store")
            v = self.offered(entry)
            if v is None:
                raise StoreError(f"It needs a newer Shelf (toolkit {entry['versions'][0]['toolkit']}; this Shelf has {TOOLKIT})")
            before = self.installed(pid)
            if before == v["version"]:
                return before
            data = self._fetch(v["url"], MAX_DOWNLOAD)
            if hashlib.sha256(data).hexdigest() != v["sha256"]:
                raise StoreError("The download doesn’t match what the store reviewed, so it wasn’t installed")
            temp = self.root / pid / f".new-{v['version']}"
            shutil.rmtree(temp, ignore_errors=True)
            try:
                unpack(data, temp)
                try:
                    m = manifests.read(temp)
                except manifests.ManifestError as e:
                    raise StoreError(f"Its plugin.toml: {e}") from None
                if m.id != pid or m.version != v["version"]:
                    raise StoreError(f"The download is {m.id} {m.version}, not {pid} {v['version']}")
                final = self.root / pid / v["version"]
                shutil.rmtree(final, ignore_errors=True)
                temp.rename(final)
            finally:
                shutil.rmtree(temp, ignore_errors=True)
            self.host.scan()
            item = self.host.get(pid)
            if item is not None and item.source == "dev":
                pass  # the admin's own copy in plugins-dev wins while developer mode is on; this one waits
            elif item is None or item.folder != final or item.plugin is None:
                why = item.error if item and item.folder == final else "it didn’t load"
                shutil.rmtree(final, ignore_errors=True)
                self.host.scan()  # back to the version that was there, if any
                raise StoreError(f"{entry['name']} {v['version']} couldn’t start: {why}")
            # It runs: drop the older versions, and turn a fresh install on for the server.
            for old in (self.root / pid).iterdir():
                if old.is_dir() and old.name != v["version"]:
                    shutil.rmtree(old, ignore_errors=True)
            if turn_on and before is None and not self.host.state.server(pid)[0]:
                self.host.state.set_server(pid, on=True)
            self.host.state.log(pid, "info", f"Updated from {before} to {v['version']}" if before else f"Installed {v['version']} from the store")
            log.info("Plugin %s %s installed from the store", pid, v["version"])
            return v["version"]

    def remove(self, pid: str, data: bool = False) -> None:
        """Remove a store plugin; `data` also forgets its settings, storage and log."""
        with self._lock:
            # Only a plugin id names a folder here: never "..", "." or a path.
            if not manifests.ID.match(pid) or not (self.root / pid).is_dir():
                raise StoreError("That plugin wasn’t installed from the store")
            shutil.rmtree(self.root / pid)
            self.host.scan()
            if data:
                self.host.state.forget(pid)
            else:
                self.host.state.log(pid, "info", "Removed (its settings and data are kept)")

    # ---- updates by themselves ----

    def auto(self) -> bool:
        return self._meta_get("plugins_auto_update") == "1"

    def set_auto(self, on: bool) -> None:
        self._meta_set("plugins_auto_update", "1" if on else "0")

    def check(self) -> list[str]:
        """Look at the store again; with updates on by themselves, install them. Returns what was updated."""
        try:
            self.index(fresh=True)
        except StoreError:
            return []
        done = []
        if self.auto():
            for pid in self.updates():
                if self.installed(pid) is None:
                    continue  # removed since: an update never installs anything afresh
                try:
                    self.install(pid, turn_on=False)  # never turns anything on (that needs approval)
                    done.append(pid)
                except StoreError as e:
                    self.host.state.log(pid, "error", f"Couldn’t update by itself: {e}")
        return done

    def start(self) -> None:
        threading.Thread(target=self._loop, name="plugin-store", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        self._stop.wait(120)
        while not self._stop.is_set():
            # Only servers with store plugins need to ask.
            if self.root.is_dir() and any(self.root.iterdir()):
                try:
                    self.check()
                except Exception:
                    log.exception("Checking the plugin store")
            self._stop.wait(CHECK_EVERY)
