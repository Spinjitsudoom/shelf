"""Helpers for testing a plugin without a running Shelf.

    from shelf.plugins.testing import load, fake_context, song

    plugin = load(Path(__file__).parent.parent)            # the plugin's folder
    ctx = fake_context(settings={"days": 30}, songs=[song(1, "Hurt", "Johnny Cash")])
    row = plugin.call("home_row", "Song of the day", ctx)

`fake_context` stores in memory, answers ctx.library from the songs and plays you give it,
records ctx.http requests (answering from `answers`, by address prefix), and records what
ctx.actions did in `ctx.done` (messages, playlists, added, liked). `ctx.lines` is what it logged.
"""

from __future__ import annotations

import importlib.util
import random
import sys
import time
from pathlib import Path

from collections.abc import Iterable

from . import PERMISSIONS, Plugin, manifest as manifests
from .context import Context, Response, refuse


def song(id: int, title: str, artist: str, album: str = "Album", album_id: int = 1, duration: float = 200.0, genre: str = "") -> dict:
    """A song as plugins get them."""
    return {"id": id, "title": title, "artist": artist, "artists": [artist], "album": album, "albumId": album_id,
            "albumArtist": artist, "duration": duration, "genre": genre, "cover": None}


class LoadedPlugin:
    def __init__(self, plugin: Plugin, manifest: manifests.Manifest):
        self.plugin, self.manifest = plugin, manifest

    def hook(self, kind: str, name: str | None = None):
        for h in self.plugin.hooks:
            if h.kind == kind and (name is None or h.name == name):
                return h
        raise LookupError(f"No {kind} hook {name or ''}")

    def call(self, kind: str, name: str | None, ctx, *args, **kwargs):
        return self.hook(kind, name).fn(ctx, *args, **kwargs)


def load(folder: Path) -> LoadedPlugin:
    """A plugin's folder, loaded as Shelf would (its manifest checked)."""
    folder = Path(folder)
    m = manifests.read(folder)
    name = f"shelf_plugin_test_{m.id.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(name, folder / "plugin.py", submodule_search_locations=[str(folder)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return LoadedPlugin(module.plugin, m)


class _MemoryState:
    def __init__(self):
        self.data: dict = {}
        self.lines: list = []

    def store_get(self, plugin, user, key, default=None):
        return self.data.get((user, key), (None, default))[1] if (user, key) in self.data else default

    def store_set(self, plugin, user, key, value):
        self.data[(user, key)] = (time.time(), value)

    def store_delete(self, plugin, user, key):
        self.data.pop((user, key), None)

    def store_keys(self, plugin, user):
        return sorted(k for u, k in self.data if u == user)

    def store_delete_older_than(self, plugin, user, days):
        old = [k for k, (at, _) in self.data.items() if k[0] == user and at < time.time() - days * 86400]
        for k in old:
            del self.data[k]
        return len(old)

    def log(self, plugin, level, message):
        self.lines.append((level, message))


class FakeLibrary:
    def __init__(self, songs: list[dict], plays: list[dict], playlists: list[dict] | None = None):
        self._songs, self._plays, self._playlists = songs, plays, playlists or []

    def song(self, song_id):
        return next((s for s in self._songs if s["id"] == song_id), None)

    def songs(self, artist=None, album_id=None, genre=None, not_played_by=None, since=None, limit=1000):
        out = self._songs
        if artist:
            out = [s for s in out if s["artist"].casefold() == artist.casefold()]
        if album_id is not None:
            out = [s for s in out if s["albumId"] == album_id]
        if not_played_by is not None:
            recent = {p["song"]["id"] for p in self._plays if p["at"] > (since or 0)}
            out = [s for s in out if s["id"] not in recent]
        return out[:limit]

    def albums(self):
        return []

    def album(self, album_id, tracks=True):
        return None

    def artist(self, name):
        return None

    def search(self, words):
        w = words.casefold()
        return {"songs": [s for s in self._songs if w in s["title"].casefold() or w in s["artist"].casefold()], "albums": []}

    def plays(self, user_id, since=None, limit=1000):
        return [p for p in self._plays if p["at"] > (since or 0)][:limit]

    def likes(self, user_id):
        return []

    def playlists(self, user_id):
        return list(self._playlists)

    def playlist_for(self, user_id, playlist_id):
        return next((p for p in self._playlists if p["id"] == playlist_id), None)


class FakeActions:
    """Records what a plugin did for the person: ctx.done.messages, .playlists, .added, .liked, .overlays."""

    def __init__(self):
        self.messages: list[str] = []
        self.overlays: list[str] = []
        self.playlists: list[dict] = []
        self.added: list[tuple[int, list[int]]] = []
        self.liked: list[int] = []

    def make_playlist(self, user_id, name, song_ids):
        made = {"id": len(self.playlists) + 1, "name": name, "songs": list(song_ids)}
        self.playlists.append(made)
        return made

    def add_to_playlist(self, user_id, playlist_id, song_ids):
        self.added.append((playlist_id, list(song_ids)))
        return {"id": playlist_id}

    def like(self, user_id, song_id):
        self.liked.append(song_id)

    def message(self, user_id, text):
        self.messages.append(text)

    def overlay(self, user_id, plugin, page):
        self.overlays.append(page)


class FakeHttp:
    """Records requests; answers from `answers` ({address prefix: (status, json or text)}), else 404."""

    def __init__(self, answers: dict | None = None):
        self.answers = answers or {}
        self.requests: list[dict] = []

    def request(self, method, url, json=None, data=None, headers=None) -> Response:
        import json as _json
        self.requests.append({"method": method.upper(), "url": url, "json": json, "data": data, "headers": headers or {}})
        for prefix, (status, body) in self.answers.items():
            if url.startswith(prefix):
                raw = body.encode() if isinstance(body, str) else _json.dumps(body).encode()
                return Response(status, {}, raw)
        return Response(404, {}, b"")

    def get(self, url, headers=None):
        return self.request("GET", url, headers=headers)

    def post(self, url, json=None, data=None, headers=None):
        return self.request("POST", url, json=json, data=data, headers=headers)


class _GuardedHttp:
    """FakeHttp that refuses like the real one when the plugin may not use the network."""

    def __init__(self, inner: FakeHttp, allowed: bool, plugin: str):
        self._inner, self._allowed, self._plugin = inner, allowed, plugin
        self.answers, self.requests = inner.answers, inner.requests

    def request(self, method, url, json=None, data=None, headers=None):
        if not self._allowed:
            raise refuse(self._plugin, "network")
        return self._inner.request(method, url, json=json, data=data, headers=headers)

    def get(self, url, headers=None):
        return self.request("GET", url, headers=headers)

    def post(self, url, json=None, data=None, headers=None):
        return self.request("POST", url, json=json, data=data, headers=headers)


def fake_context(settings: dict | None = None, server_settings: dict | None = None, songs: list[dict] | None = None,
                 plays: list[dict] | None = None, user: dict | None = {"id": 1, "name": "tester"}, answers: dict | None = None,
                 plugin: LoadedPlugin | None = None, now: float | None = None, files: Path | None = None,
                 permissions: Iterable[str] | None = None, playlists: list[dict] | None = None) -> Context:
    """A ctx for tests. With `plugin`, missing settings get the plugin's defaults. `permissions` is
    what the plugin may do (None: everything); ctx.library, ctx.actions and ctx.http refuse the rest."""
    if plugin is not None:
        settings = manifests.clean(plugin.manifest.settings, settings or {})
        server_settings = manifests.clean(plugin.manifest.server_settings, server_settings or {})
    state = _MemoryState()
    done = FakeActions()
    ctx = Context("test", user, settings or {}, server_settings or {}, state, files or Path("."),
                  FakeLibrary(songs or [], plays or [], playlists), done,
                  permissions=PERMISSIONS if permissions is None else frozenset(permissions))
    ctx.done = done  # what it did: messages, playlists made, songs liked
    ctx.http = _GuardedHttp(FakeHttp(answers), "network" in ctx.permissions, ctx.plugin)
    ctx.random = random.Random(0)
    if now is not None:
        ctx.now = now
    ctx.lines = state.lines  # what it logged, for assertions
    return ctx
