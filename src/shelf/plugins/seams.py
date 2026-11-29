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

    def on_job(self, key: str, hook) -> None:
        """Run a job that waits for an event (the scheduler, jobs.py, sets this)."""


# ---------- what plugins hand back, checked ----------

def _ids(items) -> list:
    return [i.get("id") if isinstance(i, dict) else i for i in items or []]


def collection(library, user_id: int, answer: dict | None) -> dict | None:
    """A HomeRow (or search section) rebuilt from the library: songs, albums, artists, playlists or cards."""
    if not isinstance(answer, dict):
        return None
    out = {"subtitle": answer.get("subtitle")}
    if "songs" in answer:
        out["songs"] = [s for s in (library.song(i) for i in _ids(answer["songs"])) if s]
    elif "albums" in answer:
        out["albums"] = [a for a in (library.album(i, tracks=False) for i in _ids(answer["albums"])) if a]
    elif "artists" in answer:
        names = [a.get("name") if isinstance(a, dict) else a for a in answer["artists"] or []]
        out["artists"] = [a for a in (library.artist(n) for n in names if isinstance(n, str)) if a]
    elif "playlists" in answer:
        out["playlists"] = [p for p in (library.playlist_for(user_id, i) for i in _ids(answer["playlists"])) if p]
    elif "cards" in answer:
        cards = [dict(c) for c in answer["cards"] or [] if isinstance(c, dict) and c.get("title")][:50]
        for c in cards:  # a card that plays a song carries the song, ready to play
            link = c.get("link") if isinstance(c.get("link"), dict) else {}
            if "song" in link:
                c["song"] = library.song(link["song"])
        out["cards"] = cards
    else:
        return None
    kind = next(k for k in ("songs", "albums", "artists", "playlists", "cards") if k in out)
    return out if out[kind] else None


# ---------- providers ----------

def home_rows(host: Host, library, user_id: int) -> list[dict]:
    """This person's plugin rows for Home, after Shelf's own."""
    hooks = host.hooks("home_row", user_id)
    answers = _all(host, [(item.id, hook, host.context(item.id, user_id)) for item, hook in hooks])
    rows = []
    for n, ((item, hook), answer) in enumerate(zip(hooks, answers)):
        got = collection(library, user_id, answer)
        if got:
            rows.append({"key": f"plugin:{item.id}:{n}", "kind": "plugin", "plugin": item.id, "title": hook.name, **got})
    return rows


def search_sections(host: Host, library, user_id: int, words: str) -> list[dict]:
    """Sections plugins add to this person's search results."""
    hooks = host.hooks("search", user_id)
    answers = _all(host, [(item.id, hook, host.context(item.id, user_id), words) for item, hook in hooks])
    out = []
    for (item, hook), answer in zip(hooks, answers):
        got = collection(library, user_id, answer)
        if got:
            out.append({"plugin": item.id, "title": str((answer or {}).get("title") or item.name), **got})
    return out


def autoplay_extra(host: Host, user_id: int, song_ids: list[int]) -> set[int]:
    """Songs plugins suggest Autoplay could play next (they still pass Autoplay's own rules)."""
    hooks = host.hooks("autoplay", user_id)
    answers = _all(host, [(item.id, hook, host.context(item.id, user_id), list(song_ids)) for item, hook in hooks])
    out: set[int] = set()
    for a in answers:
        out |= {i for i in _ids(a if isinstance(a, list) else []) if isinstance(i, int)}
    return out


def lyrics_extra(host: Host, song: dict) -> dict | None:
    """Lyrics from a plugin (server part), in the shape the lyrics endpoint answers with."""
    for item, hook in host.hooks("lyrics", None):
        got = host.call(item.id, hook, host.context(item.id, None), song, limit=PROVIDER_LIMIT * 4)
        if not isinstance(got, dict):
            continue
        synced = [{"t": float(line["t"]), "text": str(line.get("text", ""))} for line in got.get("synced") or []
                  if isinstance(line, dict) and "t" in line]
        if synced:
            return {"kind": "synced", "lines": synced, "source": f"plugin:{item.id}"}
        if got.get("plain"):
            return {"kind": "plain", "text": str(got["plain"]), "source": f"plugin:{item.id}"}
    return None


def cover_extra(host: Host, album: dict, download) -> bytes | None:
    """A cover from a plugin (server part) for an album MusicBrainz had none for."""
    for item, hook in host.hooks("cover", None):
        got = host.call(item.id, hook, host.context(item.id, None), dict(album), limit=30)
        if not isinstance(got, dict):
            continue
        if got.get("data"):
            return bytes(got["data"])
        if got.get("url"):
            try:
                return download(str(got["url"]))
            except Exception as e:
                host.state.log(item.id, "warn", f"Couldn't download the cover it gave: {e}")
    return None
