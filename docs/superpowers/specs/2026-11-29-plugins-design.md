# Shelf plugins — design

Agreed with the owner on 2026-11-29. Status: stages 1–3 built on main (2026-11-30; the store
repository itself waits for the owner's OK); stage 4 to come. Released apps (1.0.13) still show
"Plugins — Coming soon".

## Why

The owner wants people outside the project to extend Shelf: "let people create what their
hearts desire". There's no fixed shape for a plugin; the system must leave room for creativity
(new Home rows, lyrics and cover sources, Autoplay ideas, Discord status, themes, and later
whole other music services).

## Goals

- Anyone can write a plugin in Python against a documented toolkit, and submit it to a
  **Shelf plugin store** the owner runs on GitHub. The owner tests and reviews each one
  (including for malicious code); only approved plugins are listed.
- An **admin installs** a plugin on their server, from the store, with no restart. **Each
  person** then turns it on and fills in its settings for themselves; it does nothing for
  anyone who hasn't.
- Plugins work in **every app** — web, desktop, Shelf Lite and the native Android app —
  through what the server provides. Nothing is installed on phones (as with Jellyfin).
- A buggy plugin never takes Shelf down in the common cases, and is easy to spot.

## Non-goals

- A permission sandbox. Plugins have **full trust** (the owner's choice): safety comes from the
  store review, not from walls. (Option B, permissions/sandbox, was offered and declined.)
- Plugins that add native Android screens or change Android's layout (compiled into the app).
- Music-service plugins in the first version (a later stage; see Future).
- Plugins installed from anywhere but the store, outside developer mode.

## Anti-goals (a failure even if it works)

- A plugin's own update or a Shelf update silently breaking plugins people rely on.
- Code different from what the owner reviewed reaching a server.
- A slow plugin making Home, search or playback feel slow.
- Plugin features that only exist on the web while Android shows nothing.

## Constraints

- The Windows server is a PyInstaller build: no pip at run time. Plugins can use the standard
  library, what Shelf bundles (FastAPI/Starlette, numpy, Pillow, …: the exact list is part of
  the toolkit's documentation), and pure-Python code they carry inside their own folder.
- Python 3.12+ (the Linux installer's uv venv and the Windows build).
- The Subsonic API, Connect and existing clients keep working unchanged.

## Approaches

1. **In-process plugins with safety rails (chosen).** A plugin is a Python package loaded into
   the server, given a toolkit. Simplest for developers and fastest to build. Rails: every
   plugin call is caught and time-limited; repeat failures switch the plugin off and tell the
   admin; heavy and scheduled work runs in a background process. The toolkit passes only
   plain data, so a later "run this plugin in its own process" switch needs no plugin changes.
   Can't protect against a plugin that hangs forever or leaks memory (only a restart fixes
   that) — rare after review, and visible.
2. Each plugin as its own process talking to Shelf over a private connection: crash and hang
   isolation, but about twice the work, awkward for developers, slower for instant hooks, and
   a Python per plugin on Windows. Kept open as the future isolation switch.
3. Plugins as separately hosted web services: nothing to install from a store; households
   won't run extra servers. Rejected.

## Design

### A plugin

A folder (distributed as a zip) with:

- `plugin.toml` — `id` (lowercase, dashes), `name`, `version` (semver), `author`, `toolkit`
  (a version range, e.g. `">=1.0, <2"`), `summary`, `what_it_uses` (plain words, shown on
  install and when turning it on), optional `homepage`, and two **settings forms**, both
  `[[…]]` entries with `key`, `label`, `type` (text, secret, number, switch, choice,
  multiline), `default`, optional `help`, `choices`, `unit`, `min`/`max`:
  - `[[settings]]` — each person's own (their login somewhere, their preferences);
  - `[[server_settings]]` — one set for the server, filled in by the admin (a shared API key,
    a cache size).
- `plugin.py` — creates `plugin = Plugin()` from `shelf.plugins` and registers hooks.
- optional `pages/` (static files), `theme.toml`, `vendor/` (pure-Python dependencies, put on
  the plugin's import path), `README.md`, `tests/`.

### Server parts and personal parts *(builder check; decided by Claude)*

Some things a plugin can add are shared by everyone, because Shelf keeps them once for the
whole server: covers (cached per album), lyrics (cached per song), whatever happens on library
scans, and server-wide jobs. Others belong to one person: Home rows, Autoplay ideas, search
results, menu actions, reactions to what *they* play, and per-person jobs. So:

- **Server parts** run once the admin has installed the plugin and turned it on for the
  server; they see `server_settings` and `ctx.user` is `None`.
- **Personal parts** run only for people who turned the plugin on for themselves, with their
  `settings`.
- A plugin can have either or both. The admin's install screen says which parts it has; a
  plugin with only server parts has nothing for people to turn on (Settings lists it as
  "on for everyone").

### The toolkit (`shelf.plugins`, version 1.x)

Plugins import only `shelf.plugins`. Anything else in `shelf` is unsupported and may change.
Adding hooks or fields keeps 1.x; changing or removing anything is 2.0, and Shelf only loads a
plugin whose `toolkit` range includes the server's toolkit version.

Every hook gets a **`ctx`**: `ctx.user` (id, name; `None` in server parts), `ctx.settings` (this
person's), `ctx.server_settings`, `ctx.store`
(the plugin's key/value storage for this person; `ctx.shared_store` for the whole server),
`ctx.files` (the plugin's data folder), `ctx.library` (read: songs, albums, artists, search;
this person's plays, likes, playlists), `ctx.actions` (queue songs, make or change their
playlists, like, and show a message: a short in-app message on that person's open apps, through
the live-playback hub; no phone push notifications while the app is closed — *decided by
Claude*), `ctx.http` (an HTTP client with timeouts), `ctx.log`,
`ctx.now`, `ctx.random`. Songs, albums and results are plain data in the shapes the apps
already use (`track_json`, `album_json`).

Hooks:

- **Events** — personal: `@plugin.on("song.played" | "song.started" | "song.paused" |
  "song.skipped" | "song.liked" | "playlist.changed" | "user.signed_in")`, only for people who
  turned the plugin on; server: `@plugin.on("library.scanned")`, once, `ctx.user` = `None`.
  Delivered in the background, in order. Built on the emitter the webhooks already use
  (`webhooks.Sender.emit`, connect.py).
- **Providers** (called while a request waits; time-limited, results merged with Shelf's own):
  personal — `@plugin.home_row(title)`, `@plugin.autoplay` (extra candidates; they still pass
  Autoplay's fence and spacing), `@plugin.search` (extra results in their own section);
  server — `@plugin.lyrics` and `@plugin.cover`, which feed Shelf's shared lyrics cache and
  cover finder, so every app and Subsonic client gets them.
- **What a Home row or search section holds** *(decided by Claude)*: songs, albums, artists or
  playlists from the library, or **cards** — title, subtitle, image URL, and a link (to a
  library item, a plugin page, or a plugin route that returns songs to play). Android gets a
  generic card renderer and a song row in this work, so new plugins need no app update.
- **Menu actions** — `@plugin.menu_action(label, on="song"|"album"|"playlist"|"artist")`:
  shown in that item's menu in every app; tapping calls the plugin, which can answer with a
  message or a page to open.
- **Routes** — `@plugin.route(method, path)` under `/api/plugins/<id>/…`, signed-in only, with
  `ctx` for the caller.
- **Pages** — `pages/` served at `/plugins/<id>/…`; listed in that person's Plugins settings.
- **Jobs** — `@plugin.job(every="1 h" | on="library.scanned")` runs once for the server
  (`ctx.user` = `None`); `@plugin.job(every="1 day", per_person=True)` runs once for each person
  who turned the plugin on, with their context *(decided by Claude)*. Run in a low-priority
  background process (procs.py), one at a time per plugin.
- **Themes** — `theme.toml`: colour tokens (the app's palette names), fonts (bundled files),
  and for web/desktop optional extra CSS. A theme plugin appears as a choice in Display
  settings; each person picks one.

### Per person

Tables: `plugin_installs` (id, version, enabled server-wide, installed_at, files hash),
`plugin_users` (plugin, user, on, settings JSON), `plugin_store` (plugin, user or null, key,
value). Every hook gets the person's context; events and providers skip people who haven't
turned the plugin on. Secrets in settings are never sent back to apps in full.

### Lifecycle

Install from the store: download the zip, check its SHA-256 against the store's listing,
unpack to `<data>/plugins/<id>/<version>/`, load, done — no restart. Update: load the new
version, then drop the old. Turn off (admin): unload, keep data. Remove: asks whether to delete
the plugin's data. Shelf checks the store for plugin updates with its own update check; admins
can let plugin updates install themselves.

### Safety rails

Each provider call has a time limit (1.5 s by default; Home draws without a late row);
each event/job has a longer one. Exceptions are caught and written to the plugin's log. Five
failures in ten minutes switch a plugin off for everyone and tell the admin (dashboard notice
with the last error). The admin dashboard shows each plugin's log, timing and errors.

### The store

A GitHub repository the owner runs (e.g. `Spinjitsudoom/shelf-plugins`):
`index.json` lists approved plugins and versions with zip URL, SHA-256, toolkit range,
summary, author, `what_it_uses`. Developers submit with an issue form or pull request; CI runs
checks to speed up review (it loads, its tests pass, toolkit-only imports, a flag on risky
calls such as `subprocess`, `eval`, raw sockets, file access outside its folder). The owner's
approval publishes the zip and its hash. Shelf only installs what `index.json` lists, and only
if the hash matches. A store page on the owner's site lists them for people browsing.

### Developer mode

An admin switch: load plugins from `<data>/plugins-dev/` (a folder, not the store), reloaded
when their files change, marked "developer" in the UI. Plus a template repository, a guide
(the toolkit reference, generated from docstrings), and three example plugins.

### Apps

- **Web and desktop:** Settings → Plugins lists the server's plugins: turn on/off, the
  settings form, `what_it_uses`, links to its pages. Admin → Plugins: browse the store,
  install, update, remove, logs, developer mode. Menu actions in song/album/playlist/artist
  menus; plugin messages as toasts; theme choice in Display.
- **Android (native):** the same Settings → Plugins list with a **native settings form** drawn
  from the plugin's fields; menu actions in its song/album menus; messages as snackbars;
  theme colours applied to the app's palette; plugin pages in the built-in web view; plugin
  Home rows, lyrics, covers, search and Autoplay come through the server as now. No Android
  update is needed for a new plugin.
- **Subsonic apps:** get plugin effects that live in the data (Autoplay, lyrics, covers).

### Proving the toolkit

Built alongside three example plugins, and the toolkit adjusted until they're natural to
write: a "Song of the day" Home row (personal provider, settings, storage, per-person job), a
**"Post what I play to my Discord channel"** plugin (personal events, a secret setting holding
the person's own channel webhook, http, a menu action "Share to Discord"), and an extra lyrics
source (server provider, server settings, http, cache). Plus one theme. *(Builder check: a
Discord profile "now playing" status can't be set from a server — it needs the Discord app on
the same computer, or a user token Discord's rules forbid — so the example posts to a channel
instead. Decided by Claude.)*

## Stages

*Shipping (decided by Claude):* nothing plugin-related reaches a release until stages 1–3
are done, so plugins arrive on every app at once, store included; until then the apps keep
"Plugins — Coming soon", and developer mode is only on main for building the examples.

1. Core: loader, toolkit 1.0 (events, providers, routes, pages, jobs, per-person settings and
   storage), safety rails, developer mode, admin Plugins (local plugins, logs), web Settings →
   Plugins. Example plugins.
2. Apps: menu actions, messages, themes; Android Settings → Plugins (native form), menu
   actions, messages, theme colours, pages.
3. Store: `shelf-plugins` repository, index and hashes, submission form and CI checks,
   install/update/remove from the store in Admin, plugin update checks.
4. Developers: guide, template repository, store page on the owner's site; announce.

Future: music-source plugins (songs, albums and artists from elsewhere, streamed through the
server; song ids in their own range from day one, as podcast episodes have); the "own process"
isolation switch.

## Left to the builder

Exact table columns, time limits beyond the defaults above, the job process protocol, the
hash/zip layout, the CI check list, the UI's look (following each app's existing style).
