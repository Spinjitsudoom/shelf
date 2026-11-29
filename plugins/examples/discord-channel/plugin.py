"""Post to my Discord channel: each song you play, posted to a Discord channel of yours through
its webhook. (A Discord *profile* "now playing" status can't be set from a server, so this posts
to a channel instead.)"""

import re

from shelf.plugins import Plugin

plugin = Plugin()

DISCORD = re.compile(r"^https://(discord|discordapp)\.com/api/webhooks/\d+/[\w-]+$")


def _send(ctx, text: str) -> bool:
    url = (ctx.settings.get("webhook_url") or "").strip()
    if not DISCORD.match(url):
        return False
    r = ctx.http.post(url, json={"content": text[:2000], "allowed_mentions": {"parse": []}})
    if r.status >= 300:
        ctx.log.warn(f"Discord answered {r.status}: {r.text[:200]}")
        return False
    return True


@plugin.on("song.played")
def played(ctx, song):
    album = f" ({song['album']})" if ctx.settings.get("include_album") and song.get("album") else ""
    _send(ctx, f"{ctx.user['name']} played **{song['title']}** by {song['artist']}{album}")


@plugin.route("POST", "/test")
def test(ctx, request):
    """Settings' "Send a test message" (from the plugin's page)."""
    return {"sent": _send(ctx, "Shelf is connected: the songs you play will show up here.")}
