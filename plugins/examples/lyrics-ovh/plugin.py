"""Lyrics from lyrics.ovh, for songs Shelf has none for (its own files and LRCLIB come first).

A server part: once the admin turns it on, everyone's lyrics view can use it. Answers (misses
too) are kept for 30 days in the plugin's shared storage, so a song is only asked about once a
month.
"""

import time
import urllib.parse

from shelf.plugins import Lyrics, Plugin

plugin = Plugin()

API = "https://api.lyrics.ovh/v1/"
KEEP = 30 * 86400


@plugin.lyrics
def lookup(ctx, song):
    if not ctx.server_settings.get("online"):
        return None
    key = f"lyrics:{song['artist'].casefold()}|{song['title'].casefold()}"
    kept = ctx.shared_store.get(key)
    if kept is None or time.time() - kept["at"] > KEEP:
        url = API + urllib.parse.quote(song["artist"], safe="") + "/" + urllib.parse.quote(song["title"], safe="")
        r = ctx.http.get(url)
        text = r.json().get("lyrics") if r.status == 200 else None
        kept = {"at": time.time(), "text": text.replace("\r\n", "\n").strip() if text else None}
        ctx.shared_store.set(key, kept)
    return Lyrics(plain=kept["text"]) if kept["text"] else None
