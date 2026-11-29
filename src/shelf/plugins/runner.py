"""Runs one plugin job in its own process (started by jobs.Scheduler):

    python -m shelf.plugins.runner --folder <plugin folder> --data <data dir> --db <library.db>
                                   --job <name> --user <id or ->

The job gets a ctx with its settings, storage, the library (read), a web client and a log. Actions
that change a person's things (playlists, likes) aren't available in jobs yet.
"""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--job", required=True)
    ap.add_argument("--user", default="-")
    a = ap.parse_args(argv)

    from shelf import app as shelf_app
    from shelf.db import session
    from shelf.plugins.host import Host
    from shelf.plugins.library import DbLibrary
    from shelf.plugins.state import State

    db = lambda: session(Path(a.db))
    library = DbLibrary(db, shelf_app.TRACK_SELECT, shelf_app.TRACK_ORDER, shelf_app.track_json, shelf_app.album_json,
                        shelf_app.album_artists)
    folder = Path(a.folder)
    host = Host(Path(a.data), db, State(db), library, None, lambda: True)
    try:
        item = host._load(folder.name if folder.parent.name == "plugins-dev" else folder.parent.name, folder,
                          "dev" if folder.parent.name == "plugins-dev" else "store")
        if item.plugin is None:
            print(f"Couldn't load: {item.error}", file=sys.stderr)
            return 2
        hook = next((h for h in item.plugin.hooks if h.kind == "job" and h.name == a.job), None)
        if hook is None:
            print(f"There's no job {a.job}", file=sys.stderr)
            return 2
        user_id = None if a.user == "-" else int(a.user)
        hook.fn(host.context(item.id, user_id))
        return 0
    except Exception as e:
        traceback.print_exc()
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    finally:
        host.close()


if __name__ == "__main__":
    sys.exit(main())
