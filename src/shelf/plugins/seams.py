"""Where Shelf asks its plugins: events as they happen, Home rows, search, Autoplay, lyrics and
covers. The app calls these; they ask the host, which keeps each call time-limited and safe.

Everything a plugin hands back is checked and rebuilt from the library here, so a plugin can name
songs, albums, artists and playlists by id (or pass them back as it got them) and the apps always
get them in their usual shape.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from .host import Host

log = logging.getLogger("shelf.plugins")

PROVIDER_LIMIT = 1.5   # seconds a plugin has to answer while someone waits
EVENT_LIMIT = 60.0     # seconds for an event, in the background

# The names webhooks.Sender emits, as plugin events.
FROM_WEBHOOKS = {"played": "song.played", "playing": "song.started", "paused": "song.paused", "library": "library.scanned"}

_pool = ThreadPoolExecutor(16, thread_name_prefix="plugin-ask")


def _all(host: Host, calls: list) -> list:
    """Run (key, hook, ctx, *args) calls side by side; each answer, or None."""
    futures = [_pool.submit(host.call, key, hook, ctx, *args, limit=PROVIDER_LIMIT) for key, hook, ctx, *args in calls]
    out = []
    for f in futures:
        try:
            out.append(f.result(timeout=PROVIDER_LIMIT + 1))
        except Exception:
            out.append(None)
    return out


# ---------- events ----------

class Events:
    """Delivers events in the background: one queue (and thread) per plugin, so a slow plugin
    only holds up itself, and each plugin sees its events in order."""

    def __init__(self, host: Host, library):
        self.host, self.library = host, library
        self._queues: dict[str, queue.Queue] = {}
        self._lock = threading.Lock()

    def from_webhooks(self, event: str, data: dict, user_id: int | None) -> None:
        name = FROM_WEBHOOKS.get(event)
        if not name:
            return
        if name.startswith("song."):
            song = self.library.song((data.get("track") or {}).get("id"))
            if song is None:
                return
            payload = song | ({"device": data["device"]} if data.get("device") else {})
        else:
            payload = {k: v for k, v in data.items() if k != "user"}
        self.send(name, payload, user_id)

    def send(self, event: str, data: dict, user_id: int | None) -> None:
        """Queue `event` for every plugin that should hear it: personal events for the plugins this
        person turned on, server events for the plugins on for the server."""
        server = event == "library.scanned"
        who = None if server else user_id
        if not server and user_id is None:
            return
        for item, hook in self.host.hooks("event", who):
            if hook.name == event:
                self._queue(item.id).put((hook, who, data))
        if server:  # jobs that run after a scan
            for item, hook in self.host.hooks("job", None):
                if hook.options.get("on") == event:
                    self._queue(item.id).put(("job", hook, None))

    def _queue(self, key: str) -> queue.Queue:
        with self._lock:
            q = self._queues.get(key)
            if q is None:
                q = self._queues[key] = queue.Queue()
                threading.Thread(target=self._run, args=(key, q), name=f"plugin-events-{key}", daemon=True).start()
            return q

    def _run(self, key: str, q: queue.Queue) -> None:
        while True:
            item = q.get()
            try:
                if item[0] == "job":
                    self.on_job(key, item[1])
                    continue
                hook, who, data = item
                if self.host.active(key, who):
                    self.host.call(key, hook, self.host.context(key, who), data, limit=EVENT_LIMIT)
            except Exception:
                log.exception("Delivering an event to %s", key)

    def play_started(self, user_id: int, started: dict, context: dict | None, track: dict | None, device: str) -> None:
        """play.started, for an album, playlist or artist that just started (see Cues): with the
        item as the apps get it, or nothing when this person may not see it."""
        kind, value = next(iter(started.items()))
        if kind == "album":
            item = self.library.album(value, tracks=False)
        elif kind == "playlist":
            item = self.library.playlist_for(user_id, value)
        else:
            item = {"name": value}
        song = self.library.song((track or {}).get("id"))
        if item is None or song is None:
            return
        label = str((context or {}).get("label") or "")[:200]
        self.send("play.started", {"from": started, "label": label, "item": item, "song": song, "device": device}, user_id)

    def on_job(self, key: str, hook) -> None:
        """Run a job that waits for an event (the scheduler, jobs.py, sets this)."""


# ---------- cues: when something starts playing ----------

def played_from(context) -> dict | None:
    """What the music is playing from, from the apps' context ({"label", "href"}): {"album": id},
    {"playlist": id} or {"artist": name}, or None for anything else (a mix, search, radio…)."""
    href = context.get("href") if isinstance(context, dict) else None
    if not isinstance(href, str) or not href.startswith("#/"):
        return None
    kind, _, rest = href[2:].split("?", 1)[0].partition("/")
    if kind in ("album", "playlist"):
        return {kind: int(rest)} if rest.isdigit() else None
    if kind == "artist":
        name = urllib.parse.unquote(rest).strip()
        return {"artist": name} if name and "/" not in rest else None
    return None


class Cues:
    """Decides when an album, playlist or artist *starts* (play.started), from the songs the
    playing device starts: when the music comes from something else than the last song did, or
    when a new song of the same thing starts after QUIET seconds of nothing new playing. The
    next song of a playlist, or the same song resumed, isn't a start."""

    QUIET = 600

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._last: dict[int, tuple] = {}   # user id -> (href, track id, when)
        self._lock = threading.Lock()

    def playing(self, user_id: int, track_id, context) -> dict | None:
        href = context.get("href") if isinstance(context, dict) else None
        now = self._clock()
        with self._lock:
            before = self._last.get(user_id)
            self._last[user_id] = (href, track_id, now)
        started = played_from(context)
        if started is None:
            return None
        if before is None or before[0] != href:
            return started
        if track_id != before[1] and now - before[2] > self.QUIET:
            return started
        return None


# ---------- what plugins hand back, checked ----------

LINK_KINDS = {"album": int, "playlist": int, "song": int, "artist": str, "page": str, "route": str}


def _text(v, limit: int = 300) -> str:
    return "" if v is None else str(v)[:limit]


def _ids(items) -> list:
    if not isinstance(items, (list, tuple)):
        raise ValueError(f"expected a list, got {type(items).__name__}")
    return [i.get("id") if isinstance(i, dict) else i for i in items]


def _page(v) -> str | None:
    """One of the plugin's own pages: no way out of its folder, and blank (or "/") is its index."""
    if not isinstance(v, str) or ".." in v:
        return None
    return v.lstrip("/") or "index.html"


OPEN_KINDS = {"album": int, "playlist": int, "artist": str}


def _open(v) -> bool:
    """A screen to open under an overlay: exactly one of an album id, a playlist id or an artist's name."""
    if not (isinstance(v, dict) and len(v) == 1):
        return False
    kind, value = next(iter(v.items()))
    return (kind in OPEN_KINDS and type(value) is OPEN_KINDS[kind]  # type(), so True isn't an id
            and (kind != "artist" or bool(value.strip())))


def _card(library, c) -> dict | None:
    """A card made safe for the apps: text where text goes, a picture address or nothing, a link Shelf knows."""
    if not isinstance(c, dict) or c.get("title") in (None, ""):
        return None
    link = c.get("link")
    if not (isinstance(link, dict) and len(link) == 1 and next(iter(link)) in LINK_KINDS
            and isinstance(next(iter(link.values())), LINK_KINDS[next(iter(link))])):
        link = None
    if link and "page" in link:
        link = {"page": _page(link["page"])} if _page(link["page"]) else None
    image = c.get("image") if isinstance(c.get("image"), str) and c["image"].startswith(("https://", "http://", "/")) else None
    out = {"title": _text(c["title"]), "subtitle": _text(c.get("subtitle")), "image": image, "link": link}
    if link and "song" in link:  # a card that plays a song carries the song, ready to play
        out["song"] = library.song(link["song"])
    return out


def collection(library, user_id: int, answer: dict | None) -> dict | None:
    """A HomeRow (or search section) rebuilt from the library: songs, albums, artists, playlists or
    cards. Raises ValueError when the answer isn't one (the caller counts that as a failure)."""
    if answer is None:
        return None
    if not isinstance(answer, dict):
        raise ValueError(f"expected a HomeRow, got {type(answer).__name__}")
    sub = answer.get("subtitle")
    out = {"subtitle": None if sub is None else _text(sub)}
    if "songs" in answer:
        out["songs"] = [s for s in (library.song(i) for i in _ids(answer["songs"])) if s]
    elif "albums" in answer:
        out["albums"] = [a for a in (library.album(i, tracks=False) for i in _ids(answer["albums"])) if a]
    elif "artists" in answer:
        names = [a.get("name") if isinstance(a, dict) else a for a in _ids(answer["artists"]) or answer["artists"]]
        out["artists"] = [a for a in (library.artist(n) for n in names if isinstance(n, str)) if a]
    elif "playlists" in answer:
        out["playlists"] = [p for p in (library.playlist_for(user_id, i) for i in _ids(answer["playlists"])) if p]
    elif "cards" in answer:
        if not isinstance(answer["cards"], (list, tuple)):
            raise ValueError("cards must be a list")
        out["cards"] = [c for c in (_card(library, c) for c in answer["cards"][:50]) if c]
    else:
        raise ValueError("a HomeRow needs songs, albums, artists, playlists or cards")
    kind = next(k for k in ("songs", "albums", "artists", "playlists", "cards") if k in out)
    return out if out[kind] else None


def _checked(host: Host, key: str, hook, library, user_id: int, answer) -> dict | None:
    try:
        return collection(library, user_id, answer)
    except Exception as e:  # a malformed answer: drop it, and count it against the plugin
        host._failed(key, f"{hook.kind} {hook.name} answered something Shelf can't use: {e}", user_id)
        return None


# ---------- providers ----------

def home_rows(host: Host, library, user_id: int) -> list[dict]:
    """This person's plugin rows for Home, after Shelf's own."""
    hooks = host.hooks("home_row", user_id)
    answers = _all(host, [(item.id, hook, host.context(item.id, user_id)) for item, hook in hooks])
    rows = []
    for n, ((item, hook), answer) in enumerate(zip(hooks, answers)):
        got = _checked(host, item.id, hook, library, user_id, answer)
        if got:
            key, k = f"plugin:{item.id}:{hook.name}", 2
            while any(r["key"] == key for r in rows):  # two rows with one title: each still its own key
                key, k = f"plugin:{item.id}:{hook.name}:{k}", k + 1
            rows.append({"key": key, "kind": "plugin", "plugin": item.id, "title": hook.name, **got})
    return rows


def search_sections(host: Host, library, user_id: int, words: str) -> list[dict]:
    """Sections plugins add to this person's search results."""
    hooks = host.hooks("search", user_id)
    answers = _all(host, [(item.id, hook, host.context(item.id, user_id), words) for item, hook in hooks])
    out = []
    for (item, hook), answer in zip(hooks, answers):
        got = _checked(host, item.id, hook, library, user_id, answer)
        if got:
            out.append({"plugin": item.id, "title": _text(answer.get("title") or item.name), **got})
    return out


def autoplay_extra(host: Host, user_id: int, song_ids: list[int]) -> set[int]:
    """Songs plugins suggest Autoplay could play next (they still pass Autoplay's own rules)."""
    hooks = host.hooks("autoplay", user_id)
    answers = _all(host, [(item.id, hook, host.context(item.id, user_id), list(song_ids)) for item, hook in hooks])
    out: set[int] = set()
    for a in answers:
        if isinstance(a, list):
            out |= {i.get("id") if isinstance(i, dict) else i for i in a} - {None}
    return {i for i in out if isinstance(i, int)}


def lyrics_extra(host: Host, song: dict) -> dict | None:
    """Lyrics from a plugin (server part), in the shape the lyrics endpoint answers with."""
    for item, hook in host.hooks("lyrics", None):
        got = host.call(item.id, hook, host.context(item.id, None), song, limit=PROVIDER_LIMIT * 4)
        if got is None:
            continue
        try:
            if not isinstance(got, dict):
                raise ValueError(f"expected Lyrics, got {type(got).__name__}")
            synced = [{"t": float(line["t"]), "text": _text(line.get("text", ""), 1000)} for line in got.get("synced") or []]
            if synced:
                return {"kind": "synced", "lines": sorted(synced, key=lambda line: line["t"]), "source": f"plugin:{item.id}"}
            if got.get("plain"):
                return {"kind": "plain", "text": _text(got["plain"], 100_000), "source": f"plugin:{item.id}"}
        except Exception as e:
            host._failed(item.id, f"lyrics answered something Shelf can't use: {e}")
    return None


def _picture(data) -> bool:
    try:
        from PIL import Image
        import io
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        return True
    except Exception:
        return False


def cover_extra(host: Host, album: dict, download) -> bytes | None:
    """A cover from a plugin (server part) for an album MusicBrainz had none for: only a real picture."""
    for item, hook in host.hooks("cover", None):
        got = host.call(item.id, hook, host.context(item.id, None), dict(album), limit=30)
        if not isinstance(got, dict):
            continue
        data = got.get("data")
        if data is None and isinstance(got.get("url"), str):
            try:
                data = download(got["url"])
            except Exception as e:
                host.state.log(item.id, "warn", f"Couldn't download the cover it gave: {e}")
                continue
        if isinstance(data, (bytes, bytearray)) and _picture(bytes(data)):
            return bytes(data)
        host.state.log(item.id, "warn", f"The cover it gave for {album.get('title')!r} isn't a picture")
    return None


# ---------- menu actions ----------

def menu_actions(host: Host, user_id: int, on: str) -> list[dict]:
    """The plugin entries for this person's menus of one kind of thing."""
    return [{"plugin": item.id, "action": hook.name, "label": hook.options["label"]}
            for item, hook in host.hooks("menu_action", user_id) if hook.options.get("on") == on]


def screen_kinds(host: Host, user_id: int) -> list[str]:
    """Which pages (album, playlist, artist) have a plugin waiting for this person to open them."""
    return sorted({hook.name for kind in ("screen_opened", "panel") for _, hook in host.hooks(kind, user_id)})


MAX_PANELS = 3


def panel_answers(host: Host, user_id: int, on: str, item: dict, src_for) -> list[dict]:
    """The panels this person's plugins show on a screen: at most three, in plugin-name order, none
    the person hid. A plugin that fails, is slow or answers no page of its own just has no panel.
    `src_for(plugin, page)` makes the page's signed address."""
    hidden = host.state.hidden(user_id)
    hooks = sorted(((it, h) for it, h in host.hooks("panel", user_id) if h.name == on and (it.id, on) not in hidden),
                   key=lambda pair: pair[0].id)
    ctxs = [host.context(it.id, user_id) for it, _ in hooks]
    answers = _all(host, [(it.id, h, c, item) for (it, h), c in zip(hooks, ctxs)])
    out = []
    for (it, h), a in zip(hooks, answers):
        page = _page(a.get("page")) if isinstance(a, dict) else None
        if page:
            out.append({"plugin": it.id, "pluginName": it.name, "name": on, "title": h.options.get("title", ""), "page": page, "src": src_for(it.id, page)})
    return out[:MAX_PANELS]


def sidebar_entries(host: Host, user_id: int) -> list[dict]:
    """The sidebar entries of the plugins this person turned on, in plugin-name order."""
    out = []
    for it, h in sorted(host.hooks("sidebar", user_id), key=lambda pair: pair[0].id):
        page = _page(h.options.get("page"))
        if page:
            out.append({"plugin": it.id, "name": h.name, "title": h.name, "page": page})
    return out


def screen_answer(host: Host, user_id: int, on: str, item: dict) -> dict:
    """Ask this person's plugins about the page they just opened, side by side: the first overlay
    answered, as {"plugin", "overlay"}, or {}. A plugin that fails or is slow just plays nothing."""
    hooks = [(it, h) for it, h in host.hooks("screen_opened", user_id) if h.name == on]
    ctxs = [host.context(it.id, user_id) for it, _ in hooks]
    answers = _all(host, [(it.id, h, c, item) for (it, h), c in zip(hooks, ctxs)])
    for (it, _), c, a in zip(hooks, ctxs, answers):
        page = _page(a.get("overlay")) if isinstance(a, dict) and "overlay" in c.permissions else None
        if page:
            return {"plugin": it.id, "overlay": page}
    return {}


def action_answer(library, answer, perms: frozenset[str] | None = None) -> dict:
    """A menu action's answer, made safe for the apps: a message, a page, songs to play, a screen
    to open and a page to play over it (an overlay, dropped unless `perms` has "overlay"; None means all)."""
    if not isinstance(answer, dict):
        return {}
    out = {}
    if answer.get("message"):
        out["message"] = _text(answer["message"], 500)
    if _page(answer.get("page")):
        out["page"] = _page(answer["page"])
    if _page(answer.get("overlay")) and (perms is None or "overlay" in perms):
        out["overlay"] = _page(answer["overlay"])
    if _open(answer.get("open")):
        out["open"] = answer["open"]
    if isinstance(answer.get("songs"), (list, tuple)):
        out["songs"] = [s for s in (library.song(i) for i in _ids(answer["songs"])[:500]) if s]
    return out
