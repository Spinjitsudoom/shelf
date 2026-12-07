"""Shelf's plugin toolkit (version 1.x): the one module plugins import.

    from shelf.plugins import Plugin, HomeRow

    plugin = Plugin()

    @plugin.on("song.played")                 # an event, in the background
    def remember(ctx, song): ...

    @plugin.home_row("Song of the day")       # Shelf asks while drawing Home (time-limited)
    def pick(ctx):
        return HomeRow(songs=[...])

Every hook gets `ctx` (see context.Context): who it's for, their settings, the plugin's own
storage, the library, actions, a web client and a log. Everything passed back and forth is plain
data (dicts, lists, strings, numbers), in the shapes Shelf's apps already use.

Server parts (covers, lyrics, `library.scanned`, jobs without per_person) run once the admin has
turned the plugin on for the server; `ctx.user` is None there. Everything else is personal: it
runs only for people who turned the plugin on for themselves.

Adding hooks or fields keeps the toolkit at 1.x. Changing or removing anything makes it 2.0, and
Shelf only loads a plugin whose `toolkit` range (in plugin.toml) includes its version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

TOOLKIT = "1.5"

PERSONAL_EVENTS = ("song.played", "song.started", "play.started", "song.paused", "song.skipped", "song.liked", "playlist.changed", "user.signed_in")
SERVER_EVENTS = ("library.scanned",)
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
LINKS = ("album", "artist", "playlist", "song", "page", "route")
MENU_KINDS = ("song", "album", "playlist", "artist")
SCREEN_KINDS = ("album", "playlist", "artist")
PANEL_KINDS = ("album", "playlist", "artist", "now_playing")

PERMISSIONS = ("history", "my_music", "playback", "overlay", "network")
# What a plugin from before permissions (no `permissions` key, or turned on before approvals
# existed) keeps. Frozen: a permission added to PERMISSIONS later is never handed to them.
LEGACY_PERMISSIONS = ("history", "my_music", "playback", "overlay", "network")
RESERVED_PERMISSIONS = ("edit_library", "import", "outside_links")  # accepted, grant nothing
PERMISSION_TEXT = {
    "history": "See what you've played and liked, and your playlists",
    "my_music": "Make and change your playlists and likes",
    "playback": "Control what's playing",
    "overlay": "Show effects over the app",
    "network": "Talk to services on the internet, from its pages and from its code on the server. Server code is checked when it's reviewed for the store.",
}


HOOK_METHODS = ("on", "home_row", "autoplay", "search", "lyrics", "cover", "menu_action", "screen_opened", "panel", "sidebar", "route", "job")


def supports(name: str) -> bool:
    """Whether this Shelf knows a hook method (`"home_row"`) or an event (`"song.played"`)."""
    return name in HOOK_METHODS or name in PERSONAL_EVENTS or name in SERVER_EVENTS


def toolkit_at_least(version: str) -> bool:
    """Whether this Shelf's toolkit is `version` or newer (`toolkit_at_least("1.4")`)."""
    def parts(v):
        return tuple(int(x) for x in v.split("."))
    have, want = parts(TOOLKIT), parts(version)
    n = max(len(have), len(want))
    return have + (0,) * (n - len(have)) >= want + (0,) * (n - len(want))


@dataclass
class Hook:
    kind: str        # event, home_row, autoplay, search, lyrics, cover, menu_action, screen_opened, route, job
    name: str        # the event, the row's title, "GET /path", or the function's name
    fn: object
    options: dict = field(default_factory=dict)

    @property
    def server(self) -> bool:
        """Runs for the server (no person), rather than for each person who turned it on."""
        if self.kind in ("lyrics", "cover"):
            return True
        if self.kind == "event":
            return self.name in SERVER_EVENTS
        if self.kind == "job":
            return not self.options.get("per_person")
        return False


class Plugin:
    """A plugin's hooks. Make one at the top of plugin.py: `plugin = Plugin()`."""

    def __init__(self):
        self.hooks: list[Hook] = []
        self.skipped: list[str] = []   # hooks and events this Shelf doesn't know (a newer toolkit's)

    def __getattr__(self, name: str):
        """A hook from a newer toolkit: skipped, so the plugin still loads. Its name is noted in `skipped`."""
        if name.startswith("_"):
            raise AttributeError(name)

        def factory(*args, **kwargs):
            self._skip(name)
            if len(args) == 1 and not kwargs and callable(args[0]):
                return args[0]   # used bare: @plugin.future_thing
            return lambda fn: fn
        return factory

    def _skip(self, name: str) -> None:
        if name not in self.skipped:
            self.skipped.append(name)

    def _add(self, kind: str, name: str, fn, **options):
        self.hooks.append(Hook(kind, name, fn, options))
        return fn

    @property
    def personal(self) -> bool:
        """Has parts each person turns on for themselves."""
        return any(not h.server for h in self.hooks)

    @property
    def server_parts(self) -> bool:
        return any(h.server for h in self.hooks)

    # ---- events ----

    def on(self, event: str):
        """Run when something happens: song.played, song.started, song.paused, song.skipped,
        song.liked, playlist.changed, user.signed_in (for each person who turned the plugin
        on), or library.scanned (once, for the server). The function gets (ctx, data).
        Since toolkit 1.2, play.started: an album, playlist or artist starts playing, with
        data {"from": {"album": id} | {"playlist": id} | {"artist": name}, "label", "item" (the
        album, playlist or {"name"} as the apps get it), "song", "device"}."""
        if event not in PERSONAL_EVENTS + SERVER_EVENTS:
            self._skip(event)   # an event from a newer Shelf
            return lambda fn: fn
        return lambda fn: self._add("event", event, fn)

    # ---- providers: Shelf asks, and waits a moment for the answer ----

    def home_row(self, title: str):
        """A row on this person's Home: the function gets (ctx) and returns a HomeRow, or None."""
        return lambda fn: self._add("home_row", str(title), fn)

    def autoplay(self, fn):
        """More songs Autoplay could play next: gets (ctx, song_ids just played), returns song ids."""
        return self._add("autoplay", fn.__name__, fn)

    def search(self, fn):
        """A section in this person's search results: gets (ctx, words), returns a HomeRow with a
        title — {"title": …, **HomeRow(songs=[…])} — or None."""
        return self._add("search", fn.__name__, fn)

    def lyrics(self, fn):
        """Lyrics for songs Shelf has none for (server part): gets (ctx, song), returns Lyrics or None."""
        return self._add("lyrics", fn.__name__, fn)

    def cover(self, fn):
        """A cover for albums without one (server part): gets (ctx, album), returns Cover or None."""
        return self._add("cover", fn.__name__, fn)

    # ---- menu actions ----

    def menu_action(self, label: str, on: str = "song"):
        """An entry in the menu of a song, album, playlist or artist, in every app. The function
        gets (ctx, item) — the item as the apps get it — and may answer {"message": …} (said to
        the person), {"page": "…"} (one of its pages, opened) and/or {"songs": [ids or songs]} (played).
        Since toolkit 1.1 it may also answer {"open": {"album": id} | {"playlist": id} | {"artist": name}}
        (that screen is opened) and {"overlay": "…"} (one of its pages, played over the app; taps go
        through it). Send "page" too, for apps from before 1.1."""
        if on not in MENU_KINDS:
            raise ValueError(f"A menu action goes on one of {', '.join(MENU_KINDS)}")
        return lambda fn: self._add("menu_action", fn.__name__, fn, label=str(label), on=on)

    # ---- screens ----

    def screen_opened(self, on: str):
        """When the person opens an album, playlist or artist page in an app (toolkit 1.3). The
        function gets (ctx, item) — the item as the apps get it — and may answer {"overlay": "…"}:
        one of its pages, played over that page (taps go through it). Answer None for nothing.
        Shelf waits only a moment for the answer, so keep it quick."""
        if on not in SCREEN_KINDS:
            raise ValueError(f"screen_opened goes on one of {', '.join(SCREEN_KINDS)}")
        return lambda fn: self._add("screen_opened", on, fn)

    def panel(self, on: str, title: str):
        """A panel on an album, playlist or artist page, or on Now Playing (toolkit 1.4): `on` is
        one of album, playlist, artist or now_playing, and `title` is the panel's heading. The
        function gets (ctx, item) (an empty item on Now Playing) and answers {"page": "…"}, one of
        its pages, shown in a frame on that screen, or None for no panel. A screen shows at most
        three panels, in plugin-name order, and people may hide a plugin's panels. Shelf waits only
        a moment for the answer, so keep it quick."""
        if on not in PANEL_KINDS:
            raise ValueError(f"A panel goes on one of {', '.join(PANEL_KINDS)}")
        return lambda fn: self._add("panel", on, fn, title=str(title))

    def sidebar(self, title: str, page: str) -> None:
        """An entry in the sidebar (toolkit 1.4) that opens one of the plugin's pages:
        `plugin.sidebar(title="Notes", page="notes.html")`. It's plain data, not a function. Only
        people who turned the plugin on see it."""
        self._add("sidebar", str(title), None, page=str(page))

    # ---- its own addresses ----

    def route(self, method: str, path: str):
        """An address at /api/plugins/<id><path>, for people who turned the plugin on. `path` may
        have {parts}, passed as keyword arguments. The function gets (ctx, request) where request
        is {"method", "query", "json"}, and returns something JSON can hold."""
        method = method.upper()
        if method not in METHODS:
            raise ValueError(f"{method!r} isn't one of {', '.join(METHODS)}")
        if not path.startswith("/") or ".." in path:
            raise ValueError("A route's path starts with / (and has no ..)")
        return lambda fn: self._add("route", f"{method} {path}", fn, method=method, path=path)

    # ---- jobs: in a background process ----

    def job(self, every: str | None = None, on: str | None = None, per_person: bool = False):
        """Work done in the background: every="1 h" / "30 min" / "1 day", or on="library.scanned".
        Once for the server, or with per_person=True once for each person who turned it on."""
        if not every and not on:
            raise ValueError("A job needs every=… or on=…")
        seconds = parse_every(every) if every else None
        if on is not None and on not in SERVER_EVENTS:
            self._skip(on)   # an event from a newer Shelf
            return lambda fn: fn
        return lambda fn: self._add("job", fn.__name__, fn, every=seconds, on=on, per_person=bool(per_person))


def parse_every(text: str) -> int:
    """'1 h', '30 min', '2 days' → seconds (five minutes at least)."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(s|sec|seconds?|m|min|mins|minutes?|h|hours?|d|days?)\s*$", str(text), re.I)
    if not m:
        raise ValueError(f"{text!r} isn't like '1 h', '30 min' or '1 day'")
    unit = m.group(2).lower()[0]
    seconds = float(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    return max(300, int(seconds))


# ---- what hooks hand back: plain dicts ----

def HomeRow(songs=None, albums=None, artists=None, playlists=None, cards=None, subtitle: str | None = None) -> dict:
    """A Home row holding one kind of thing: songs, albums, artists (names), playlists or Cards."""
    given = {k: v for k, v in (("songs", songs), ("albums", albums), ("artists", artists), ("playlists", playlists), ("cards", cards)) if v is not None}
    if len(given) != 1:
        raise ValueError("A HomeRow holds exactly one of songs, albums, artists, playlists or cards")
    return {**{k: list(v) for k, v in given.items()}, "subtitle": subtitle}


def Card(title: str, subtitle: str = "", image: str | None = None, link: dict | None = None) -> dict:
    """A free-form card: a title, a line under it, a picture, and where tapping it goes:
    {"album": id}, {"artist": name}, {"playlist": id}, {"song": id} (plays it),
    {"page": "path"} (one of the plugin's pages) or {"route": "/path"} (its route, answering songs to play)."""
    if link is not None and (not isinstance(link, dict) or len(link) != 1 or next(iter(link)) not in LINKS):
        raise ValueError(f"A card's link is one of {', '.join(LINKS)}, like {{'album': 3}}")
    return {"title": str(title), "subtitle": str(subtitle), "image": image, "link": link}


def Lyrics(synced: list | None = None, plain: str | None = None) -> dict:
    """Lyrics: synced lines [{"t": seconds, "text": …}], or plain text."""
    if not synced and not plain:
        raise ValueError("Lyrics need synced lines or plain text")
    return {"synced": synced, "plain": plain}


def Cover(url: str | None = None, data: bytes | None = None) -> dict:
    """A cover picture: where to download it, or the image itself."""
    if not url and not data:
        raise ValueError("A Cover needs a url or the image data")
    return {"url": url, "data": data}


__all__ = ["TOOLKIT", "Plugin", "Hook", "HomeRow", "Card", "Lyrics", "Cover", "parse_every", "PERSONAL_EVENTS", "SERVER_EVENTS",
           "PERMISSIONS", "RESERVED_PERMISSIONS", "PERMISSION_TEXT"]
