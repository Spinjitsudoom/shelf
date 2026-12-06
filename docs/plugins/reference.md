# Shelf plugin toolkit 1.5: reference

Generated from the toolkit's code by `python -m shelf.plugins.reference`; the guide
(guide.md) explains how the pieces fit together.

## The toolkit

Shelf's plugin toolkit (version 1.x): the one module plugins import.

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

## `Plugin`: hooks

A plugin's hooks. Make one at the top of plugin.py: `plugin = Plugin()`.

### `@plugin.on(event: 'str')`

Run when something happens: song.played, song.started, song.paused, song.skipped,
song.liked, playlist.changed, user.signed_in (for each person who turned the plugin
on), or library.scanned (once, for the server). The function gets (ctx, data).
Since toolkit 1.2, play.started: an album, playlist or artist starts playing, with
data {"from": {"album": id} | {"playlist": id} | {"artist": name}, "label", "item" (the
album, playlist or {"name"} as the apps get it), "song", "device"}.

### `@plugin.home_row(title: 'str')`

A row on this person's Home: the function gets (ctx) and returns a HomeRow, or None.

### `@plugin.autoplay(fn)`

More songs Autoplay could play next: gets (ctx, song_ids just played), returns song ids.

### `@plugin.search(fn)`

A section in this person's search results: gets (ctx, words), returns a HomeRow with a
title — {"title": …, **HomeRow(songs=[…])} — or None.

### `@plugin.lyrics(fn)`

Lyrics for songs Shelf has none for (server part): gets (ctx, song), returns Lyrics or None.

### `@plugin.cover(fn)`

A cover for albums without one (server part): gets (ctx, album), returns Cover or None.

### `@plugin.menu_action(label: 'str', on: 'str' = 'song')`

An entry in the menu of a song, album, playlist or artist, in every app. The function
gets (ctx, item) — the item as the apps get it — and may answer {"message": …} (said to
the person), {"page": "…"} (one of its pages, opened) and/or {"songs": [ids or songs]} (played).
Since toolkit 1.1 it may also answer {"open": {"album": id} | {"playlist": id} | {"artist": name}}
(that screen is opened) and {"overlay": "…"} (one of its pages, played over the app; taps go
through it). Send "page" too, for apps from before 1.1.

### `@plugin.screen_opened(on: 'str')`

When the person opens an album, playlist or artist page in an app (toolkit 1.3). The
function gets (ctx, item) — the item as the apps get it — and may answer {"overlay": "…"}:
one of its pages, played over that page (taps go through it). Answer None for nothing.
Shelf waits only a moment for the answer, so keep it quick.

### `@plugin.panel(on: 'str', title: 'str')`

A panel on an album, playlist or artist page, or on Now Playing (toolkit 1.4): `on` is
one of album, playlist, artist or now_playing, and `title` is the panel's heading. The
function gets (ctx, item) (an empty item on Now Playing) and answers {"page": "…"}, one of
its pages, shown in a frame on that screen, or None for no panel. A screen shows at most
three panels, in plugin-name order, and people may hide a plugin's panels. Shelf waits only
a moment for the answer, so keep it quick.

### `@plugin.sidebar(title: 'str', page: 'str')`

An entry in the sidebar (toolkit 1.4) that opens one of the plugin's pages:
`plugin.sidebar(title="Notes", page="notes.html")`. It's plain data, not a function. Only
people who turned the plugin on see it.

### `@plugin.route(method: 'str', path: 'str')`

An address at /api/plugins/<id><path>, for people who turned the plugin on. `path` may
have {parts}, passed as keyword arguments. The function gets (ctx, request) where request
is {"method", "query", "json"}, and returns something JSON can hold.

### `@plugin.job(every: 'str | None' = None, on: 'str | None' = None, per_person: 'bool' = False)`

Work done in the background: every="1 h" / "30 min" / "1 day", or on="library.scanned".
Once for the server, or with per_person=True once for each person who turned it on.

### Events

For each person who turned the plugin on: `song.played`, `song.started`, `play.started`, `song.paused`, `song.skipped`, `song.liked`, `playlist.changed`, `user.signed_in`.

For the server: `library.scanned`.

## What hooks hand back

### `HomeRow(songs=None, albums=None, artists=None, playlists=None, cards=None, subtitle: 'str | None' = None)`

A Home row holding one kind of thing: songs, albums, artists (names), playlists or Cards.

### `Card(title: 'str', subtitle: 'str' = '', image: 'str | None' = None, link: 'dict | None' = None)`

A free-form card: a title, a line under it, a picture, and where tapping it goes:
{"album": id}, {"artist": name}, {"playlist": id}, {"song": id} (plays it),
{"page": "path"} (one of the plugin's pages) or {"route": "/path"} (its route, answering songs to play).

### `Lyrics(synced: 'list | None' = None, plain: 'str | None' = None)`

Lyrics: synced lines [{"t": seconds, "text": …}], or plain text.

### `Cover(url: 'str | None' = None, data: 'bytes | None' = None)`

A cover picture: where to download it, or the image itself.

## `ctx`

What a hook gets: ctx.user ({"id", "name"} or None in server parts), ctx.settings,
ctx.server_settings, ctx.store, ctx.shared_store, ctx.files, ctx.library, ctx.actions,
ctx.http, ctx.log, ctx.now, ctx.random, ctx.permissions (what it may do) and ctx.toolkit.

### `ctx.library`

Read access to the music, as plain data (songs as the apps get them).

Songs, albums and playlists come as the apps get them (plain dicts). `plays`, `likes` and
`playlists` are the person's the hook runs for (empty in server parts).

#### `ctx.library.album(album_id: 'int', tracks: 'bool' = True)`

One album (with its songs as "tracks"), or None.

#### `ctx.library.albums()`

Every album, by artist and year.

#### `ctx.library.artist(name: 'str')`

An artist by name, or None.

#### `ctx.library.search(words: 'str')`

Songs and albums whose title or artist contains the words: {"songs", "albums"}.

#### `ctx.library.song(song_id: 'int')`

One song, or None.

#### `ctx.library.songs(artist: 'str | None' = None, album_id: 'int | None' = None, genre: 'str | None' = None, not_played_by: 'int | None' = None, since: 'float | None' = None, limit: 'int' = 1000)`

Songs, filtered: by artist (exact name), album, genre (contains), and/or not played by a
person (a user id, usually ctx.user["id"]) since a time. At most `limit` (20,000).

#### `ctx.library.likes()`

This person's Favourites, newest first.

#### `ctx.library.playlist_for(playlist_id: 'int')`

One of the playlists this person may see (theirs or shared with them), or None.

#### `ctx.library.playlists()`

This person's own playlists.

#### `ctx.library.plays(since: 'float | None' = None, limit: 'int' = 1000)`

This person's plays, newest first: [{"song", "at"}] (at: seconds since 1970). Plays
made in a private session aren't included.

### `ctx.actions`

Changes made for the person the hook runs for (not in server parts).

#### `ctx.actions.add_to_playlist(playlist_id: 'int', song_ids: 'list[int]')`

Songs added to the end of one of this person's playlists.

#### `ctx.actions.like(song_id: 'int')`

The song added to this person's Favourites.

#### `ctx.actions.make_playlist(name: 'str', song_ids: 'list[int]')`

A new playlist of this person's, with these songs.

#### `ctx.actions.message(text: 'str')`

A short message on this person's open Shelf apps (no phone notification).

#### `ctx.actions.overlay(page: 'str')`

One of the plugin's pages, played over the app on the device this person is playing on,
if Shelf is on its screen (toolkit 1.2). Taps go through it; it ends with
parent.postMessage("shelf:overlay-done", "*"). Shelf plays at most one a minute.

### `ctx.store` and `ctx.shared_store`

The plugin's own storage: for one person, or shared (user 0). Values are anything JSON holds.

`ctx.store` is this person's; `ctx.shared_store` is one for the whole server.

#### `ctx.store.delete(key: 'str')`

#### `ctx.store.delete_older_than(days: 'float')`

Forget values last set more than `days` ago; returns how many.

#### `ctx.store.get(key: 'str', default=None)`

The value kept under `key`, or `default`.

#### `ctx.store.keys()`

Every key kept.

#### `ctx.store.set(key: 'str', value)`

Keep `value` (anything JSON holds) under `key`.

### `ctx.http`

A small web client with a time limit. Errors from the server come back as a Response with
their status; no connection raises OSError.

#### `ctx.http.get(url: 'str', headers: 'dict | None' = None)`

#### `ctx.http.post(url: 'str', json=None, data: 'bytes | None' = None, headers: 'dict | None' = None)`

#### `ctx.http.request(method: 'str', url: 'str', json=None, data: 'bytes | None' = None, headers: 'dict | None' = None)`

A `Response` has `status`, `headers`, `body` (bytes), `text` and `json()`.

### `ctx.log`

Lines in the plugin's log, shown to the admin in Admin → Plugins.

#### `ctx.log.error(message: 'str')`

#### `ctx.log.info(message: 'str')`

#### `ctx.log.warn(message: 'str')`

## plugin.toml

A plugin's description file, plugin.toml: who it is, which toolkit versions it works with, what
it does with your data, and its two settings forms (each person's, and the server's).

Setting types: `text`, `secret`, `number`, `switch`, `choice`, `multiline`, `playlists`.

## theme.toml

```toml
name = "Midnight"

[dark]                    # any of: tray sleeve ink ink2 rule accent accent_ink
tray = "#0b0d14"
accent = "#9b8cff"

[light]
tray = "#f4f1ff"
```

Colour keys: `tray`, `sleeve`, `ink`, `ink2`, `rule`, `accent`, `accent_ink`.

## What a plugin can import

The Python standard library, `shelf.plugins`, its own files and `vendor/` folder, and what Shelf carries: `anyio`, `certifi`, `fastapi`, `mutagen`, `numpy`, `PIL`, `pydantic`, `starlette`, `yt_dlp`.

## Testing: `shelf.plugins.testing`

Helpers for testing a plugin without a running Shelf.

    from shelf.plugins.testing import load, fake_context, song

    plugin = load(Path(__file__).parent.parent)            # the plugin's folder
    ctx = fake_context(settings={"days": 30}, songs=[song(1, "Hurt", "Johnny Cash")])
    row = plugin.call("home_row", "Song of the day", ctx)

`fake_context` stores in memory, answers ctx.library from the songs and plays you give it,
records ctx.http requests (answering from `answers`, by address prefix), and records what
ctx.actions did in `ctx.done` (messages, playlists, added, liked). `ctx.lines` is what it logged.

### `load(folder: 'Path')`

A plugin's folder, loaded as Shelf would (its manifest checked).

### `fake_context(settings: 'dict | None' = None, server_settings: 'dict | None' = None, songs: 'list[dict] | None' = None, plays: 'list[dict] | None' = None, user: 'dict | None' = {'id': 1, 'name': 'tester'}, answers: 'dict | None' = None, plugin: 'LoadedPlugin | None' = None, now: 'float | None' = None, files: 'Path | None' = None, permissions: 'Iterable[str] | None' = None, playlists: 'list[dict] | None' = None)`

A ctx for tests. With `plugin`, missing settings get the plugin's defaults. `permissions` is
what the plugin may do (None: everything); ctx.library, ctx.actions and ctx.http refuse the rest.

### `song(id: 'int', title: 'str', artist: 'str', album: 'str' = 'Album', album_id: 'int' = 1, duration: 'float' = 200.0, genre: 'str' = '')`

A song as plugins get them.

## Checking: `python -m shelf.plugins.check`

Check a plugin before it goes to the store (and while writing one):

    python -m shelf.plugins.check path/to/my-plugin

The store's pull-request workflow runs this and posts the report, so the owner's review starts
from it. It fails (exit 1) when the plugin can't be used: plugin.toml is wrong, the folder isn't
named after the id, it doesn't load, its own tests fail, it uses the network without asking, or
one of its pages would leave Shelf (changing its own address, or a link or form aimed outside).
Everything else is a note for the reviewer, not a verdict: things a plugin may well need
(running programs, reading files outside its folder, raw network connections) but that deserve a
careful look.
