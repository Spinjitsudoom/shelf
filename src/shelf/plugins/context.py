"""`ctx`, what every plugin hook gets: who it's running for, their settings and the server's, the
plugin's own storage and folder, the library, actions, a web client and a log.

The host (host.py) builds one for each call; `library` and `actions` come from the app, so this
module only describes and wraps them.
"""

from __future__ import annotations

import json as _json
import random as _random
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

from . import PERMISSIONS, TOOLKIT


def refuse(plugin: str, name: str) -> PermissionError:
    return PermissionError(f'{plugin} needs the "{name}" permission: add it to plugin.toml')


class Library(Protocol):
    """Read access to the music, as plain data (songs as the apps get them)."""

    def songs(self, artist: str | None = None, album_id: int | None = None, genre: str | None = None,
              not_played_by: int | None = None, since: float | None = None, limit: int = 1000) -> list[dict]:
        """Songs, filtered: by artist (exact name), album, genre (contains), and/or not played by a
        person (a user id, usually ctx.user["id"]) since a time. At most `limit` (20,000)."""

    def song(self, song_id: int) -> dict | None:
        """One song, or None."""

    def albums(self) -> list[dict]:
        """Every album, by artist and year."""

    def album(self, album_id: int, tracks: bool = True) -> dict | None:
        """One album (with its songs as "tracks"), or None."""

    def artist(self, name: str) -> dict | None:
        """An artist by name, or None."""

    def search(self, words: str) -> dict:
        """Songs and albums whose title or artist contains the words: {"songs", "albums"}."""

    def plays(self, user_id: int, since: float | None = None, limit: int = 1000) -> list[dict]: ...
    def likes(self, user_id: int) -> list[dict]: ...
    def playlists(self, user_id: int) -> list[dict]: ...


class Actions(Protocol):
    """Changes a plugin may make for the person it's running for."""

    def make_playlist(self, user_id: int, name: str, song_ids: list[int]) -> dict: ...
    def add_to_playlist(self, user_id: int, playlist_id: int, song_ids: list[int]) -> dict: ...
    def like(self, user_id: int, song_id: int) -> None: ...
    def message(self, user_id: int, text: str) -> None: ...
    def overlay(self, user_id: int, plugin: str, page: str) -> None: ...


class Store:
    """The plugin's own storage: for one person, or shared (user 0). Values are anything JSON holds."""

    def __init__(self, state, plugin: str, user_id: int):
        self._state, self._plugin, self._user = state, plugin, user_id

    def get(self, key: str, default=None):
        """The value kept under `key`, or `default`."""
        return self._state.store_get(self._plugin, self._user, key, default)

    def set(self, key: str, value) -> None:
        """Keep `value` (anything JSON holds) under `key`."""
        self._state.store_set(self._plugin, self._user, key, value)

    def delete(self, key: str) -> None:
        self._state.store_delete(self._plugin, self._user, key)

    def keys(self) -> list[str]:
        """Every key kept."""
        return self._state.store_keys(self._plugin, self._user)

    def delete_older_than(self, days: float) -> int:
        """Forget values last set more than `days` ago; returns how many."""
        return self._state.store_delete_older_than(self._plugin, self._user, days)


class Response:
    def __init__(self, status: int, headers: dict, body: bytes):
        self.status, self.headers, self.body = status, headers, body

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")

    def json(self):
        return _json.loads(self.body or b"null")


class Http:
    """A small web client with a time limit. Errors from the server come back as a Response with
    their status; no connection raises OSError."""

    def __init__(self, timeout: float = 10.0, user_agent: str = "Shelf plugin", allowed: bool = False, plugin: str = ""):
        self.timeout, self.user_agent = timeout, user_agent
        self._allowed, self._plugin = allowed, plugin

    def request(self, method: str, url: str, json=None, data: bytes | None = None, headers: dict | None = None) -> Response:
        if not self._allowed:
            raise refuse(self._plugin, "network")
        if not str(url).startswith(("http://", "https://")):
            raise ValueError("Only http and https addresses")
        h = {"User-Agent": self.user_agent, **(headers or {})}
        if json is not None:
            data = _json.dumps(json).encode()
            h.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=h, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return Response(r.status, dict(r.headers), r.read(10_000_000))
        except urllib.error.HTTPError as e:
            return Response(e.code, dict(e.headers or {}), e.read() if e.fp else b"")

    def get(self, url: str, headers: dict | None = None) -> Response:
        return self.request("GET", url, headers=headers)

    def post(self, url: str, json=None, data: bytes | None = None, headers: dict | None = None) -> Response:
        return self.request("POST", url, json=json, data=data, headers=headers)


class Log:
    def __init__(self, state, plugin: str):
        self._state, self._plugin = state, plugin

    def info(self, message: str) -> None:
        self._state.log(self._plugin, "info", message)

    def warn(self, message: str) -> None:
        self._state.log(self._plugin, "warn", message)

    def error(self, message: str) -> None:
        self._state.log(self._plugin, "error", message)


class _PersonLibrary:
    """The library, with this person's plays, likes and playlists filled in."""

    def __init__(self, library: Library, user_id: int | None, permissions: frozenset[str] = frozenset(PERMISSIONS),
                 plugin: str = ""):
        self._lib, self._user = library, user_id
        self._perms, self._plugin = permissions, plugin

    def _need_perm(self, name: str) -> None:
        if name not in self._perms:
            raise refuse(self._plugin, name)

    _OPEN = frozenset({"songs", "song", "albums", "album", "artist", "search"})

    def __getattr__(self, name):
        if name in self._OPEN:
            return getattr(self._lib, name)
        raise AttributeError(f"ctx.library has no {name}")

    def playlist_for(self, playlist_id: int) -> dict | None:
        """One of the playlists this person may see (theirs or shared with them), or None."""
        self._need_perm("history")
        return self._lib.playlist_for(self._user, playlist_id) if self._user else None

    def plays(self, since: float | None = None, limit: int = 1000) -> list[dict]:
        """This person's plays, newest first: [{"song", "at"}] (at: seconds since 1970). Plays
        made in a private session aren't included."""
        self._need_perm("history")
        return self._lib.plays(self._user, since, limit) if self._user else []

    def likes(self) -> list[dict]:
        """This person's Favourites, newest first."""
        self._need_perm("history")
        return self._lib.likes(self._user) if self._user else []

    def playlists(self) -> list[dict]:
        """This person's own playlists."""
        self._need_perm("history")
        return self._lib.playlists(self._user) if self._user else []


class _PersonActions:
    def __init__(self, actions: Actions | None, user_id: int | None, plugin: str = "",
                 permissions: frozenset[str] = frozenset(PERMISSIONS)):
        self._actions, self._user, self._plugin, self._perms = actions, user_id, plugin, permissions

    def _need_perm(self, name: str) -> None:
        if name not in self._perms:
            raise refuse(self._plugin, name)

    def _need(self):
        if self._actions is None or self._user is None:
            raise RuntimeError("This can only be done for a person (not in a server part or a server job)")

    def make_playlist(self, name: str, song_ids: list[int]) -> dict:
        """A new playlist of this person's, with these songs."""
        self._need_perm("my_music")
        self._need()
        return self._actions.make_playlist(self._user, name, song_ids)

    def add_to_playlist(self, playlist_id: int, song_ids: list[int]) -> dict:
        """Songs added to the end of one of this person's playlists."""
        self._need_perm("my_music")
        self._need()
        return self._actions.add_to_playlist(self._user, playlist_id, song_ids)

    def like(self, song_id: int) -> None:
        """The song added to this person's Favourites."""
        self._need_perm("my_music")
        self._need()
        self._actions.like(self._user, song_id)

    def message(self, text: str) -> None:
        """A short message on this person's open Shelf apps (no phone notification)."""
        self._need()
        self._actions.message(self._user, str(text)[:500])

    def overlay(self, page: str) -> None:
        """One of the plugin's pages, played over the app on the device this person is playing on,
        if Shelf is on its screen (toolkit 1.2). Taps go through it; it ends with
        parent.postMessage("shelf:overlay-done", "*"). Shelf plays at most one a minute."""
        if not isinstance(page, str) or ".." in page:
            raise ValueError("An overlay is one of the plugin's own pages")
        self._need_perm("overlay")
        self._need()
        self._actions.overlay(self._user, self._plugin, page.lstrip("/") or "index.html")


class Context:
    """What a hook gets: ctx.user ({"id", "name"} or None in server parts), ctx.settings,
    ctx.server_settings, ctx.store, ctx.shared_store, ctx.files, ctx.library, ctx.actions,
    ctx.http, ctx.log, ctx.now, ctx.random, ctx.permissions (what it may do) and ctx.toolkit."""

    def __init__(self, plugin: str, user: dict | None, settings: dict, server_settings: dict, state, files: Path,
                 library: Library, actions: Actions | None,
                 permissions: frozenset[str] = frozenset(PERMISSIONS), toolkit: str = TOOLKIT):
        self.plugin = plugin
        self.permissions = frozenset(permissions)
        self.toolkit = toolkit
        self.user = user
        self.settings = dict(settings)
        self.server_settings = dict(server_settings)
        uid = user["id"] if user else None
        self.store = Store(state, plugin, uid or 0)
        self.shared_store = Store(state, plugin, 0)
        self.files = files
        self.library = _PersonLibrary(library, uid, self.permissions, plugin)
        self.actions = _PersonActions(actions, uid, plugin, self.permissions)
        self.http = Http(allowed="network" in self.permissions, plugin=plugin)
        self.log = Log(state, plugin)
        self.now = time.time()
        self.random = _random.Random()
