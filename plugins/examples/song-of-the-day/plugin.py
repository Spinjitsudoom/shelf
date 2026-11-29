"""Song of the Day: a song from your shelf you haven't heard in a while, on Home.

The pick is kept for the day (per person), so Home shows the same song until tomorrow.
"""

import datetime
import random

from shelf.plugins import HomeRow, Plugin

plugin = Plugin()


@plugin.home_row("Song of the day")
def pick(ctx):
    today = datetime.date.fromtimestamp(ctx.now).isoformat()
    chosen = ctx.store.get(f"pick:{today}")
    if chosen is None:
        days = ctx.settings["skip_recent_days"]
        songs = ctx.library.songs(not_played_by=ctx.user["id"], since=ctx.now - days * 86400, limit=5000)
        if not songs:
            return None
        chosen = random.Random(f"{today}:{ctx.user['id']}").choice(songs)["id"]
        ctx.store.set(f"pick:{today}", chosen)
    return HomeRow(songs=[chosen], subtitle="Something you haven't heard in a while")


@plugin.job(every="1 day", per_person=True)
def tidy(ctx):
    """Old picks aren't needed after a year."""
    ctx.store.delete_older_than(days=365)
