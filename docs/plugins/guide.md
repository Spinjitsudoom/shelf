# Writing Shelf plugins

A plugin adds something new to Shelf: a row on Home, a lyrics source, an entry in song menus,
a colour theme, a page of its own, and so on. Plugins are written in Python and run on the Shelf
server. They work in every Shelf app (the web app, the desktop apps, Shelf Lite and the native
Android app) without anyone installing anything on their phone.

- **Each person** installs the plugins they want from the [Shelf plugin store](../../store/README.md)
  page, and sets them up in Settings → Plugins. A plugin does nothing for people who haven't
  installed it. The server keeps one copy of each plugin's files, however many people have it.
- Plugins with **server parts** (lyrics, covers: see below) change things for everyone, so an
  **admin** installs those. Admins can also turn off installing for everyone else.

A plugin's Python code runs on the server with the same access as Shelf itself. That's why every
plugin in the store is read and tested before it's listed. Its pages are kept on a shorter leash:
they run sealed, and reach Shelf only through the bridge (see "Sealed pages and the bridge"). Since
toolkit 1.4 a plugin also says what it needs, in `permissions`. When you write one, keep it small,
readable and honest about what it does.

The [reference](reference.md) lists every hook and helper. This guide shows how the pieces fit.

## Start in five minutes

1. Copy [`plugins/template/my-plugin`](../../plugins/template/my-plugin) into the `plugins-dev`
   folder inside Shelf's data folder:
   - Linux: `~/.local/share/shelf/plugins-dev/`
   - Windows: `%LOCALAPPDATA%\Shelf\plugins-dev\`
   - Docker: `plugins-dev/` in the folder mounted at `/data`
2. In Shelf, open **Admin → Plugins** and turn on **Developer mode**. Your plugin appears under
   "On this server", marked "developer". Turn it on there.
3. Open **Settings → Plugins** and turn it on for yourself. "Your week on repeat" shows on Home
   once you've played a song twice this week, and every song menu has "Come back to this".
4. Edit `plugin.py` and save. Shelf reloads the plugin within a few seconds. If it fails to load,
   Admin → Plugins shows why, and its **Log** shows errors from its hooks.

Rename the folder and the `id` in `plugin.toml` together: the folder must be named after the id.
The id `store` is taken: Shelf uses it for its own addresses.

## What's in a plugin

```
my-plugin/
  plugin.toml     who it is, what it uses, its settings
  plugin.py       its code: `plugin = Plugin()` and its hooks
  pages/          optional: web pages it shows (index.html first)
  theme.toml      optional: a colour theme for every app
  theme.css       optional: extra styling for the web and desktop apps
  vendor/         optional: pure-Python libraries it carries
  tests/          its tests (the store runs them)
  README.md
```

Your own modules sit next to `plugin.py` and import relatively: `from . import helpers`.

### plugin.toml

```toml
id = "song-of-the-day"            # lowercase letters, digits and dashes
name = "Song of the Day"
version = "1.0.0"                 # change it for every update
author = "Your name"
toolkit = ">=1.0, <2"             # the toolkit versions it works with
summary = "A song from your shelf you haven't heard in a while, on Home."
what_it_uses = "The songs you've played lately, to pick one you haven't."
homepage = "https://github.com/you/song-of-the-day"
tags = ["home"]                   # one to five, see "Tags" below
permissions = ["history"]         # what it may do, see "Permissions" below (toolkit 1.4)

[[settings]]                      # each person's own settings
key = "skip_recent_days"
label = "Don't pick songs I played in the last"
type = "number"                   # text, secret, number, switch, choice, multiline, playlists
default = 30
unit = "days"
min = 1
max = 365

[[server_settings]]               # one set for the server, filled in by the admin
key = "api_key"
label = "API key"
type = "secret"
help = "From your account page on example.com"
```

People see `what_it_uses` before installing the plugin and before turning it on. Say plainly what
it reads, and what it sends where. A plugin that sends something `what_it_uses` doesn't mention
won't be listed.

Settings types:

- `text`, `multiline`: words.
- `secret`: a password, token or webhook address. Shelf never sends it back to the apps; they
  show "Saved: type to change it".
- `number`: with optional `unit`, `min` and `max`.
- `switch`: on or off.
- `choice`: one of `choices = ["a", "b"]`.
- `playlists` (toolkit 1.5): the person ticks any of their own playlists. Your code gets their ids
  as a list, `ctx.settings["play_on"] == [3, 12]`, empty until they tick one. It starts empty (a
  `default` is ignored), and it's only for `[[settings]]`: the server has no playlists of its own.
  A playlist that was deleted stays in the list until the person saves again, so match ids
  rather than assume each one is there.

  ```toml
  [[settings]]
  key = "play_on"
  label = "Play the effect when I open"
  type = "playlists"
  help = "Tick the playlists that get the effect every time you open them."
  ```

  A plugin with a `playlists` setting needs toolkit 1.5 (`toolkit = ">=1.5, <2"`): older servers
  refuse a setting type they don't know.

Every app draws these forms itself, including Android's native settings, so a plugin needs no
app update.

## Personal parts and server parts

Most hooks are **personal**: they run for each person who turned the plugin on, and `ctx.user`
is that person. Home rows, search, Autoplay, menu entries, routes, most events and per-person
jobs are personal.

A few are **server parts**, running once for the whole server as soon as the admin turns the
plugin on: lyrics, covers, the `library.scanned` event and jobs without `per_person`. Here
`ctx.user` is None, and `ctx.actions` isn't available.

A plugin with only server parts shows "On for everyone" in Settings instead of a switch.

## Making things

### A row on Home

```python
from shelf.plugins import HomeRow, Plugin

plugin = Plugin()

@plugin.home_row("Song of the day")
def pick(ctx):
    songs = ctx.library.songs(not_played_by=ctx.user["id"], since=ctx.now - 30 * 86400, limit=5000)
    if not songs:
        return None                       # no row today
    return HomeRow(songs=[ctx.random.choice(songs)["id"]], subtitle="Something you haven't heard in a while")
```

A `HomeRow` holds one kind of thing: `songs`, `albums` or `playlists` (ids), `artists` (names) or
`cards`. A `Card` is free-form: a title, a line under it, a picture and where tapping it goes (an
album, artist, playlist, a song to play, one of the plugin's pages, or one of its routes).

Rows that people use move up Home by themselves, as Shelf's own rows do.

### Search

```python
@plugin.search
def setlists(ctx, words):
    found = ...
    return {"title": "From setlists", **HomeRow(songs=found)} if found else None
```

### Autoplay

```python
@plugin.autoplay
def more(ctx, just_played):           # song ids, newest last
    return [song_id, ...]             # songs Autoplay should favour
```

Shelf still decides: your songs get a boost among the songs it was considering, and its usual
rules (no repeats, no artist twice in a row, the feel of what's playing) still apply.

### Lyrics and covers (server parts)

```python
from shelf.plugins import Lyrics, Cover

@plugin.lyrics
def find(ctx, song):
    r = ctx.http.get(f"https://example.com/lyrics?artist=...&title=...")
    return Lyrics(plain=r.json()["lyrics"]) if r.status == 200 else None

@plugin.cover
def art(ctx, album):
    return Cover(url="https://example.com/cover.jpg")
```

Shelf asks plugins only for songs and albums it has nothing for, and keeps what they find.

### Menu entries

```python
@plugin.menu_action("Share to Discord", on="song")       # or album, playlist, artist
def share(ctx, song):
    ...
    return {"message": "Shared"}       # and/or {"page": "index.html"}, {"songs": [ids]}
```

The entry shows in that menu in every app, for people who turned the plugin on. Shelf checks
the person may see the item before your function runs.

### Overlays (toolkit 1.1)

A menu entry can open one of Shelf's own screens and play one of your pages over it, for a
short moment like a celebration, a reveal or a storm:

```python
@plugin.menu_action("Play with the effect", on="album")
def play(ctx, album):
    return {"songs": [...], "open": {"album": album["id"]},
            "overlay": "overlay.html", "page": "index.html"}
```

- `open` is the screen underneath: `{"album": id}`, `{"playlist": id}` or `{"artist": "name"}`.
- `overlay` is one of your pages, shown over the whole app, player included.
- Give the overlay page a transparent background (`html, body { background: transparent }`).
  Whatever you don't draw on shows Shelf's screen. Don't set `color-scheme` on it: browsers
  give a page with a different colour scheme from the app an opaque background.
- Taps, clicks and scrolling go **through** the overlay to Shelf's screen, so people can press
  Play or scroll while it plays. That means an overlay can't have buttons. Anything people
  should tap belongs on a normal page.
- End it with `shelf.close()` (toolkit 1.4) or `parent.postMessage("shelf:overlay-done", "*")`,
  which every Shelf since 1.1 understands, so send that one if the plugin also runs on older
  servers. Shelf fades it out. Keep it under about 10 seconds; Shelf closes it after 30 no matter
  what.
- People can always close it early with its ✕, Esc or Back. Going to another screen closes it
  too.
- Also send `page`. Apps from before toolkit 1.1 don't know overlays, so they open that page
  instead.
- An overlay is a sealed page like any other (see "Sealed pages and the bridge"). On the web, a
  call it hasn't been allowed yet shows the approval bar. On Android an overlay can't show it
  (taps go through), so the call is refused: have people approve the plugin on its own page or in
  Settings → Plugins first.

### Overlays on cue (toolkit 1.2)

An overlay can also play by itself when an album, playlist or artist starts playing, however it
was started (its page, search, a queue, another device). Listen for `play.started` and call
`ctx.actions.overlay`:

```python
@plugin.on("play.started")
def started(ctx, data):
    # data: {"from": {"playlist": 3}, "label": "Night drive", "item": {...the playlist...},
    #        "song": {...}, "device": "Pixel 8"}
    if data["from"].get("playlist") in ctx.store.get("chosen", []):
        ctx.actions.overlay("overlay.html")
```

- `from` is `{"album": id}`, `{"playlist": id}` or `{"artist": "name"}`. `item` is that album,
  playlist or `{"name": …}` as the apps get it. Nothing else (mixes, radio, search) is a start.
- It fires when the music starts coming from something new, or when the same thing is played
  again after ten quiet minutes. The next song of a playlist, or resuming, isn't a start.
- The overlay plays on the device that's playing, only if Shelf is on its screen (otherwise
  it's skipped, not saved for later). It isn't opened under an `open` screen: the person stays
  where they are. Shelf plays at most one overlay a minute for each person.
- **Ask first.** Overlays by themselves can surprise people, and flashing can hurt. Play them only
  for things the person chose, and give them a setting to turn it off.
- A plugin that listens for `play.started` needs toolkit 1.2: write `toolkit = ">=1.2, <2"`.

### Overlays when a page opens (toolkit 1.3)

To play something the moment a person opens an album, playlist or artist page, without them
pressing anything:

```python
@plugin.screen_opened(on="playlist")      # or album, artist
def opened(ctx, playlist):
    if playlist["id"] in ctx.store.get("chosen", []):
        return {"overlay": "overlay.html"}
```

- The function gets the album, playlist or artist as the apps get it, and answers
  `{"overlay": "…"}` or `None`. Only overlays: this hook can't open pages or play songs.
- Shelf asks only when a plugin the person turned on has this hook, and waits only a moment
  for the answer, so keep it quick. A plugin that fails or is slow just plays nothing.
- Going back to a page opens it again. If that shouldn't replay your overlay, remember when
  you last played one (in `ctx.store`) and skip it for a while.
- The same rules as other overlays apply: taps go through, ✕, Esc and Back close it, and leaving
  the page closes it. Ask first, and give people a setting to turn it off.
- A plugin with `screen_opened` needs toolkit 1.3: write `toolkit = ">=1.3, <2"`.

### Events

```python
@plugin.on("song.played")
def played(ctx, song):
    ctx.store.set("last", song["id"])
```

Events run in the background, so they never slow playback.

### Background jobs

```python
@plugin.job(every="1 day", per_person=True)
def tidy(ctx):
    ctx.store.delete_older_than(days=365)
```

Jobs run in their own low-priority process, so heavy work never slows streaming.

### Pages and routes

Files in `pages/` open inside the apps: from Settings → Plugins, a card, a menu entry's answer, a
panel or a sidebar entry. Only people who may use the plugin can open them, and each one runs
sealed, in a frame of its own (see "Sealed pages and the bridge"). A page calls the plugin's routes
through the bridge:

```python
@plugin.route("GET", "/kept")
def kept(ctx, request):                  # request: {"method", "query", "json"}
    return {"songs": [...]}
```

```js
const { songs } = await shelf.call("GET", "/kept");          // toolkit 1.4
await shelf.call("POST", "/effect", { name: "rain" });         // the body goes as JSON
```

- `shelf.call` takes the route's own path and resolves to what the route answered. If the route
  fails, it rejects with the reason.
- `fetch("/api/plugins/my-plugin/kept")` still works. Shelf sends a page's fetch of its own routes
  through the bridge and hands back a real `Response` (`credentials` makes no difference), so pages
  written before 1.4, and pages that must also work on older servers, keep working. Any other
  `/api/` or `/rest/` address is refused: the rest of Shelf is reached through the bridge's calls.
- The routes a page can reach are the plugin's own `@plugin.route` functions, run as the person
  using the page.
- Pages link to each other with ordinary relative links (`<a href="notes.html">`) or
  `shelf.open({page: "notes.html"})`. Styles, scripts and pictures load with relative addresses
  too (`style.css`, `pics/a.png`).
- Don't make a `pages/theme/` folder. `/plugins/<id>/theme/` is where a theme's files are served
  (see Themes), so an older app opening a page there by its plain address gets the theme folder.

### Themes

A `theme.toml` gives colours for dark and light mode. People pick it in Settings → Display, on
every app, Android included. An optional `theme.css` adds styling for the web and desktop apps.

```toml
name = "Midnight"

[dark]
tray = "#0b0d14"
accent = "#9b8cff"

[light]
tray = "#f4f1ff"
accent = "#5b44d6"
```

Keys you leave out keep Shelf's own colours.

`theme.css` runs inside the app itself, so it may load only its own files (toolkit 1.4):

- Put its fonts and pictures in a `theme/` folder next to it, and write `url(theme/stars.png)` or
  `url("theme/fonts/title.woff2")`. They're served from `/plugins/<id>/theme/`. `data:` addresses
  work too.
- Anything else is dropped when Shelf serves the CSS: `@import`, a `url()` to another site or to
  another of Shelf's addresses, and a `url()` with a `#` part. So SVG fragments like
  `url(theme/icons.svg#star)` don't work: give each picture a file of its own.
- Inside `image-set()` or `cross-fade()`, write `url(theme/x.png)` or `url("theme/x.png")`, not
  `url('theme/x.png')` or a plain string, which are dropped there.
- `python -m shelf.plugins.check` fails a theme.css that loads anything from outside.

## What `ctx` gives you

Every hook gets `ctx`:

- `ctx.user`: `{"id", "name"}`, or None in server parts.
- `ctx.settings` and `ctx.server_settings`: the forms' values, with defaults filled in.
- `ctx.store`: this person's storage. `ctx.shared_store`: one for the whole server.
- `ctx.library`: songs, albums, artists, search, and this person's plays, Favourites and
  playlists.
- `ctx.actions`: make a playlist, add to one, like a song, send a message to the person's open
  apps, play an overlay (toolkit 1.2).
- `ctx.http`: a small web client with a time limit.
- `ctx.log`: lines for the admin's log.
- `ctx.files` is the plugin's own folder. `ctx.now` is the time. `ctx.random` gives random
  numbers.

## Time limits and failures

- Hooks someone is waiting for (Home rows, search, Autoplay) have **1.5 seconds**. A late row
  simply isn't shown.
- Events and routes have longer (a minute for events, 15 seconds for routes and menu entries).
  Jobs have a minute each run.
- Errors are caught and written to the plugin's log. Five failures within ten minutes switch the
  plugin off for the whole server, and Admin shows why. The admin turns it back on once it's
  fixed.

So keep work in the hooks people wait on small: do slow fetching in a job or event, keep the
result in `ctx.store`, and read it back in the row.

## What it can import

The Python standard library, `shelf.plugins`, its own files, and what Shelf itself carries:
`fastapi`/`starlette`/`pydantic`, `numpy`, `PIL` (Pillow), `mutagen`, `certifi` and `yt_dlp`.
Anything else must be pure Python and live in the plugin's `vendor/` folder. The Windows server
has no way to install packages, so a plugin that needs one won't load there.

Use only `shelf.plugins` from Shelf. Its other modules change between versions; the toolkit
doesn't.

## Testing it

```python
from pathlib import Path
from shelf.plugins.testing import fake_context, load, song

plugin = load(Path(__file__).parent.parent)

def test_row():
    ctx = fake_context(plugin=plugin, songs=[song(1, "Hurt", "Johnny Cash")])
    assert plugin.call("home_row", "Song of the day", ctx)["songs"] == [1]
```

`fake_context` keeps storage in memory. It answers `ctx.library` from the songs and plays you
give it, records `ctx.http` requests (answering from `answers`), and records what `ctx.actions`
did in `ctx.done`.

Run the tests with `python -m pytest tests`. Then check the plugin the way the store will:

```
python -m shelf.plugins.check path/to/my-plugin
```

It fails when plugin.toml is wrong, the plugin doesn't load or its tests fail. It also fails a page
that would leave Shelf: one that changes its own address (`location = …`, `location.href = …`,
`location.assign()`, `location.replace()`, `window.open()`, `top.location`, a refresh `<meta>`), or
has a link with a `target`, or a form, aimed at `http(s):` or `//`. It lists things a reviewer will
look at closely: running programs, raw network connections, files outside its folder, libraries
Shelf doesn't carry, and `/api/` addresses in pages other than the plugin's own routes.

## Its image

Put an `icon.png` in the plugin's folder, next to `plugin.toml`. It's the picture people see in
the store and in Admin. It must be a PNG, square, at least 256×256 (512×512 is a good size) and
no bigger than 500 KB. The check fails without it.

## Tags

Add `tags` to `plugin.toml`: one to five, each made of lowercase letters, digits and dashes,
starting with a letter or digit and at most 20 characters (`home`, `last-fm`). People filter
the store by them. Pick existing ones on the store's form, or make your own; a new tag is
approved together with the plugin.

## Sending it to the store

Use the form at <https://spinjitsudoom.github.io/my-portfolio/plugins.html> first: sign in with
GitHub, drop your plugin's folder on it and send. A pull request is the second way (see the
store's [README](../../store/README.md)): add `plugins/<your-id>/` to the store repository. Either
way the check runs, the owner reads the code, and once it's accepted the store builds the zip and
lists it. For an update, change `version` and send it again; a published version never changes.
The form takes at most 24 images or other non-text files (`icon.png` included); a bigger plugin
goes in as a pull request.

## Permissions (toolkit 1.4)

A plugin lists what it needs in `plugin.toml`, and people see that list, in plain words, before
they turn it on:

```toml
permissions = ["history", "network"]
```

| Name | What people read |
|---|---|
| `history` | See what you've played and liked, and your playlists |
| `my_music` | Make and change your playlists and likes |
| `playback` | Control what's playing |
| `overlay` | Show effects over the app |
| `network` | Talk to services on the internet, from its pages and from its code on the server. Server code is checked when it's reviewed for the store. |

Always allowed, with no permission: reading the library (songs, albums, artists), the plugin's
own storage and files, `ctx.actions.message`, and its own routes.

- **No `permissions` key** means the plugin was made before permissions. It keeps all five, and
  people see "Made before permissions: it can do everything plugins could before Shelf 1.4."
  An empty list, `permissions = []`, means it needs none.
- **Approval.** Turning a plugin on shows its list, and the person says yes or no. If an update
  adds a permission, people who already had it on keep running with what they approved, and
  Settings shows "wants to" with an Allow button for the new ones.
- **Asking for something it didn't declare** raises
  `PermissionError: <plugin> needs the "<name>" permission: add it to plugin.toml`. The same
  words come back to a page that asks for it.
- `edit_library`, `import` and `outside_links` are reserved names. They're accepted and grant
  nothing yet.

Pages run sealed: without `network` they can't fetch or load anything from the internet, and with
it they may use https (see "Sealed pages and the bridge"). A page that sends itself elsewhere is
noticed, closed and logged, and the store review checks for it. Python can't be sealed the same way, so Shelf
doesn't stop a server part from opening a connection. The store's review does: `python -m shelf.plugins.check` fails a plugin that imports
a network module (`urllib.request`, `http.client`, `socket`, `ssl`, `smtplib`, `ftplib`,
`imaplib`, `poplib`, `xmlrpc.client`, `socketserver`, `telnetlib`, `requests`, `urllib3`, `httpx`,
`aiohttp`, `websocket`, `websockets`), opens connections with asyncio, or uses `ctx.http`, without
`network`, and the owner reads the code before it's listed. It also fails unknown permission
names and hooks or events this toolkit doesn't have.

## Sealed pages and the bridge (toolkit 1.4)

Every page a plugin shows (a full page, an overlay, a panel or a sidebar page) runs **sealed**:
in a sandboxed frame with an address of its own and no cookie. It can't read Shelf's pages, its
storage or the person's sign-in, and can't open popups. Without the `network` permission it can't
fetch or load anything from the internet; with it, it may fetch and load pictures, sound and fonts
over https. A page that sends itself elsewhere is noticed, closed and logged, and the store review
checks for it.

The page's files load from its own `pages/` folder through a link Shelf signs for one person and
one hour. Shelf puts one script, `/js/shelf-page.js`, at the very start of every HTML page it
serves, before anything of the page's own. It gives the page `window.shelf`, the bridge to the app
around it. Nothing else in the page changes.

What that means when you write a page:

- **Shelf's own things** come through the bridge (the table below). Call the plugin's routes with
  `shelf.call`. Other `/api/` and `/rest/` addresses are refused.
- **Other pages of the plugin:** ordinary links, or `shelf.open({page: "other.html"})`. Shelf
  opens them with a fresh signed link.
- **Outside sites:** `shelf.openLink(url)`, which asks the person first and opens the site in their
  browser. Ordinary `https://` links are sent there by themselves.
- **Never change the page's own address.** A page that loads another document (`location = …`,
  `location.assign()`, `window.open()`, a form sent away) is closed, and the admin sees "left
  Shelf" in the plugin's log. The check fails pages that do it.
- **Keeping things:** a sealed page has no `localStorage` or cookies. Shelf gives old code an
  in-memory stand-in so it doesn't break, but that's gone when the page closes. Keep things with
  `shelf.store` (the same storage as `ctx.store`).
- **Covers:** `shelf.cover({album: id})` resolves to an address for a plain `<img src="…">`. It
  works only as an image: don't `fetch()` it or put `crossorigin` on the `<img>`.
- **Permissions:** a call that needs a permission the plugin didn't ask for is refused with the
  same words as in Python, `<plugin> needs the "<name>" permission: add it to plugin.toml`. If the
  plugin asked but the person hasn't allowed it yet, a bar over the page asks them (not on Android
  overlays: see Overlays).
- **Limits:** 20 calls a second from one page, and `shelf.play` at most once a second.
- **Left open for over an hour,** the bridge keeps working, but the page's signed link has run
  out, so its files no longer load. Load what it needs early; opening the page again gets a new
  link.

### The bridge

Every call returns a promise. A call this Shelf doesn't have rejects with "not in this Shelf", and
`shelf.on` with an event it doesn't know notes "needs a newer Shelf" in the console.

| Call | What it does | Needs |
|---|---|---|
| `shelf.version` | `"1.5"` | |
| `shelf.can("play")` | true if the page may: takes a call or a permission name | |
| `shelf.context` | `{slot, kind, item, user, theme}`: where it's shown (`page`, `overlay`, `panel`), what it's on, the person's name and the app's colours | |
| `shelf.call(method, path, body)` | the plugin's own routes | |
| `shelf.store.get(key, fallback)`, `shelf.store.set(key, value)` | this person's storage (`ctx.store`) | |
| `shelf.shared.get(key, fallback)` | the shared storage (`ctx.shared_store`), read only | |
| `shelf.nowPlaying()` | `{song, playing, position, from, device}` | |
| `shelf.on("song" \| "state" \| "theme", fn)` | a new song; play, pause or seek; the app's colours changed. Returns a function that stops it | |
| `shelf.play(songIds, {start, shuffle})` | plays songs | `playback` |
| `shelf.queue(songIds, {next})` | adds songs to the queue | `playback` |
| `shelf.pause()`, `resume()`, `next()`, `previous()`, `seek(seconds)` | the player's buttons | `playback` |
| `shelf.history.plays({since, limit})`, `shelf.history.likes()` | what the person played and liked | `history` |
| `shelf.like(songId)`, `shelf.addToPlaylist(playlistId, songIds)` | changes their likes and playlists | `my_music` |
| `shelf.open({album: id} \| {playlist: id} \| {artist: name} \| {page: "x.html"})` | opens that screen, or another of its pages | |
| `shelf.openLink(url)` | asks the person, then opens the site in their browser | |
| `shelf.message(text)` | a short note, like `ctx.actions.message` | |
| `shelf.close()` | an overlay or panel is done | |
| `shelf.cover({album: id} \| {song: id, size: 300})` | an address for `<img src>` | |
| `shelf.resize(px)` | a panel's height (Shelf does it for you); `0` hides it | |

## Panels and the sidebar (toolkit 1.4)

```python
@plugin.panel(on="album", title="Liner notes")     # album, playlist, artist or now_playing
def notes(ctx, album):
    return {"page": "notes.html"}                   # or None: no panel on this one

plugin.sidebar(title="Flip Side", page="index.html")
```

- A **panel** is one of the plugin's pages in a frame on that screen: under the header on album,
  playlist and artist pages, and under the controls in Now Playing. The page finds what it's on in
  `shelf.context.item` (and `shelf.context.kind`).
- It starts 160 px tall and follows its page's height, up to 60% of the screen. `shelf.resize(0)`
  hides it, for example when there's nothing to show for this song.
- A screen shows at most 3 panels, in plugin-name order, and each loads only when it's scrolled
  into view. People can hide a plugin's panels on one kind of page ("Hide on albums"), and show
  them again in Settings → Plugins.
- Shelf waits only a moment for the function, as with `screen_opened`. One that fails or is slow
  means no panel.
- On Now Playing, Shelf asks once when it opens. The page follows the songs with
  `shelf.on("song", …)` (`shelf.context.item` may be null there: always in the Android app, and in a
  private session, when the page sees nothing playing).
- A **sidebar entry** opens one of the plugin's pages, full size. It's in the web app's sidebar
  (on phones, the Library tab) and in the Android app's Library list, for people who turned the
  plugin on. `plugin.sidebar` is plain data, not a decorator.

## Working on older Shelf servers

A plugin written for 1.4 can still run on an older server if it checks first:

```python
from shelf.plugins import Plugin, supports, toolkit_at_least

plugin = Plugin()

if supports("screen_opened"):          # a hook or event this server knows
    @plugin.screen_opened(...)
    def opened(ctx, screen): ...

def run(ctx):
    if toolkit_at_least("1.4"):
        ...
    print(ctx.toolkit)                 # this server's toolkit, like "1.4"
```

Write `toolkit = ">=1.0, <2"` and check for the features you use, so the plugin installs
everywhere and does what each server can. Servers on 1.4 and later skip a hook or event they don't
know and note "needs a newer Shelf" in the plugin's log, instead of refusing it. Servers on 1.3 and
older still refuse an unknown name and the plugin won't load, so guard a newer hook with
`hasattr(plugin, "name")` or raise the lower bound (`>=1.4, <2`) and accept that it won't install there.

## Toolkit versions

This is toolkit **1.5**. 1.1 added overlays and `open` to menu entries; 1.2 added
`play.started` and `ctx.actions.overlay`; 1.3 added `screen_opened`; 1.4 added permissions,
sealed pages and the bridge, panels, sidebar entries, `supports()` and `toolkit_at_least()`; 1.5
added the `playlists` setting. New hooks and fields
keep it at 1.x, so a plugin written for 1.0 keeps working. Anything changed or removed would make it 2.0, and Shelf only loads a plugin whose
`toolkit` range includes its own version. Write `toolkit = ">=1.0, <2"`.
