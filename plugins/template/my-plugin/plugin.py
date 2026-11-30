"""My plugin: a starting point. Keep what you need, delete the rest.

- a Home row: your most played songs this week
- a song menu entry: "Come back to this", which keeps the song in this person's storage
- a route and a page listing those songs (pages/index.html, opened from Settings → Plugins)
"""

from collections import Counter

from shelf.plugins import HomeRow, Plugin

plugin = Plugin()

WEEK = 7 * 86400


@plugin.home_row("Your week on repeat")
def on_repeat(ctx):
    plays = ctx.library.plays(since=ctx.now - WEEK)
    counts = Counter(p["song"]["id"] for p in plays)
    top = [song_id for song_id, n in counts.most_common(int(ctx.settings["how_many"])) if n > 1]
    if not top:
        return None  # no row today
    return HomeRow(songs=top, subtitle="The songs you played most this week")


@plugin.menu_action("Come back to this", on="song")
def keep(ctx, song):
    kept = ctx.store.get("kept", [])
    if song["id"] not in kept:
        ctx.store.set("kept", [song["id"], *kept][:100])
    return {"message": f"“{song['title']}” is in your list"}


@plugin.route("GET", "/kept")
def kept(ctx, request):
    """The page asks for the list; it gets songs as the apps get them."""
    return {"songs": [s for s in (ctx.library.song(i) for i in ctx.store.get("kept", [])) if s]}
