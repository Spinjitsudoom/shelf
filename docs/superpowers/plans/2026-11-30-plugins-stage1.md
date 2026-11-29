# Plugins Stage 1 (Core) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Shelf loads Python plugins from its data folder (developer mode), gives them toolkit 1.0 (events, providers, routes, pages, jobs, two settings forms, storage), keeps them from breaking the server, and lets the admin and each person manage them in the web app; three example plugins prove the toolkit.

**Architecture:** A new package `src/shelf/plugins/` holds the toolkit plugins import (`shelf.plugins`), the manifest reader, the host (loading, safe calls, failure counting) and a job runner process. `app.py` asks the host at a handful of seams (webhook emitter, Home, search, Autoplay, lyrics, covers) and exposes plugin routes, pages and management endpoints. The web app gets Settings → Plugins, Admin → Plugins and plugin rows on Home and in search. Nothing reaches a release until stages 2–3 (Android, store) are done: the apps keep "Coming soon" unless a plugin is installed.

**Tech Stack:** Python 3.12+ (tomllib, importlib, concurrent.futures, sqlite3), FastAPI, plain ES-module web app, pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-plugins-design.md`

## Global Constraints

- Plugins import only `shelf.plugins`; toolkit version `1.0`; a plugin loads only if its `toolkit` range includes it.
- Server parts (cover, lyrics, `library.scanned`, server jobs) run once the admin turned the plugin on for the server; `ctx.user is None`. Personal parts run only for people who turned it on.
- Provider time limit 1.5 s; event and job limit 60 s. 5 failures within 10 minutes switch a plugin off for everyone with a notice to the admin.
- Plain data only between plugin and Shelf (dicts/lists/str/int/float/bool/None; songs as `track_json`, albums as `album_json`).
- Stage 1 loads plugins from `<data>/plugins-dev/<id>/` when the admin turns on developer mode, and from `<data>/plugins/<id>/<version>/` (the store's folder, filled by stage 3; installs there by hand work too).
- Must work in the packaged Windows server (PyInstaller): plugin code is imported from files with `importlib.util.spec_from_file_location`; the job runner is started with `procs.python_module("shelf.plugins.runner", …)`.
- Server tests: `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q`. Web: bump `shelf-shell-vNN` in `sw.js` and add new js files to its SHELL list.

## Review Focus

- A plugin whose `plugin.py` raises at import, or has a syntax error: listed with its error, Shelf starts normally.
- A provider that sleeps 10 s: Home and search still answer in under 2 s, without that row.
- Two people with different settings for the same plugin: each sees results made with their own settings; one person's secret setting never reaches another person or the apps in full.
- Turning a plugin off (personal or server) takes effect at once: no more events, rows or routes for that person / anyone.
- A plugin's route or page path trying `..` or an absolute path: refused, never serves files outside the plugin folder.

---

### Task 1: The manifest

**Files:** Create `src/shelf/plugins/__init__.py` (empty for now, see Task 3), `src/shelf/plugins/manifest.py`. Test `tests/test_plugins_manifest.py`.

**Interfaces — produces:**
- `@dataclass Field(key: str, label: str, type: str, default=None, help: str = "", choices: list[str] = [], unit: str = "", min: float | None = None, max: float | None = None)`; types: `text secret number switch choice multiline`.
- `@dataclass Manifest(id, name, version, author, toolkit, summary, what_it_uses, homepage, settings: list[Field], server_settings: list[Field])`.
- `read(folder: Path) -> Manifest` raising `ManifestError(str)` with a plain reason.
- `toolkit_fits(spec: str, version: str = "1.0") -> bool` for `">=1.0, <2"`-style ranges (`>= > <= < ==`, comma = and).
- `defaults(fields) -> dict`, `clean(fields, values: dict) -> dict` (keeps known keys, coerces types, clamps numbers, rejects choices not offered with `ManifestError`).

- [ ] Tests: a full valid manifest; missing `id`; bad id (`Bad Id`, `../x`); unknown field type; `toolkit_fits(">=1.0, <2")` true, `(">=2.0")` false; `clean` coerces `"30"` → 30 for number, clamps to max, drops unknown keys, rejects a choice not offered.
- [ ] Fail → implement → pass → commit.

### Task 2: Plugin tables and settings storage

**Files:** Modify `src/shelf/db.py` (SCHEMA). Create `src/shelf/plugins/state.py`. Test `tests/test_plugins_state.py`.

**Interfaces — produces:**
- Tables: `plugin_server(plugin TEXT PRIMARY KEY, on INTEGER NOT NULL DEFAULT 0, settings TEXT NOT NULL DEFAULT '{}', off_reason TEXT)`, `plugin_users(plugin TEXT, user_id INTEGER, on INTEGER NOT NULL DEFAULT 0, settings TEXT NOT NULL DEFAULT '{}', PRIMARY KEY(plugin, user_id))`, `plugin_store(plugin TEXT, user_id INTEGER NOT NULL DEFAULT 0, key TEXT, value TEXT, updated REAL, PRIMARY KEY(plugin, user_id, key))` (user 0 = shared), `plugin_log(id INTEGER PRIMARY KEY, plugin TEXT, at REAL, level TEXT, message TEXT)` kept to the last 500 per plugin.
- `State(db)` with: `server(plugin) -> (on: bool, settings: dict, off_reason: str | None)`, `set_server(plugin, on=None, settings=None, off_reason=…)`, `person(plugin, user_id) -> (on, settings)`, `set_person(plugin, user_id, on=None, settings=None)`, `people_on(plugin) -> list[int]`, `store_get/store_set/store_delete/store_keys(plugin, user_id, …)` (JSON values), `log(plugin, level, message)`, `logs(plugin, limit=100)`.

- [ ] Tests: server and personal settings round-trip and are separate per person; `people_on`; store per person vs shared (user 0); log keeps only the newest 500.
- [ ] Fail → implement → pass → commit.

### Task 3: The toolkit (`shelf.plugins`)

**Files:** `src/shelf/plugins/__init__.py`, `src/shelf/plugins/context.py`. Test `tests/test_plugins_toolkit.py`.

**Interfaces — produces:**
- `TOOLKIT = "1.0"`.
- `class Plugin` with decorators: `on(event)`, `home_row(title)`, `autoplay`, `search`, `lyrics`, `cover`, `route(method, path)`, `job(every: str | None = None, on: str | None = None, per_person: bool = False)`. Each records a `Hook(kind, fn, options)` in `plugin.hooks`. Server events: `library.scanned`; personal: `song.played song.started song.paused song.skipped song.liked playlist.changed user.signed_in`. Unknown event names raise `ValueError` at registration.
- `parse_every("1 h" | "30 min" | "1 day") -> seconds` (minimum 5 min).
- Result helpers (plain dicts): `HomeRow(songs=…|albums=…|artists=…|playlists=…|cards=…, subtitle=None)`, `Card(title, subtitle="", image=None, link=None)` where link is `{"album": id} | {"artist": name} | {"playlist": id} | {"song": id} | {"page": "path"} | {"route": "path"}`; `Lyrics(synced=None | [{"t": s, "text": …}], plain=None)`; `Cover(url=None | bytes=None)`.
- `Context` (context.py) built by the host: `user` (`{"id", "name"}` or None), `settings`, `server_settings`, `store` (`get set delete keys delete_older_than(days)`), `shared_store`, `files` (Path, the plugin's data folder), `library` (`songs(**filters)`, `song(id)`, `albums()`, `album(id)`, `artist(name)`, `search(q)`, and for the person `plays(since=None, limit=…)`, `likes()`, `playlists()`), `actions` (`make_playlist(name, song_ids)`, `add_to_playlist(id, song_ids)`, `like(song_id)`; stage 2 adds queue/message), `http` (`get/post` with a 10 s timeout, returns `{"status", "headers", "text", "json()"}`), `log` (`info/warn/error`), `now`, `random`.

- [ ] Tests: decorators register hooks with options; unknown event raises; `parse_every`; `HomeRow` refuses two content kinds at once; `Card` link validation.
- [ ] Fail → implement → pass → commit.

### Task 4: The host — loading and safe calls

**Files:** `src/shelf/plugins/host.py`. Test `tests/test_plugins_host.py` (writes small plugins into a temp folder).

**Interfaces — produces:**
- `Host(data_dir: Path, db, state: State, library: LibraryAccess, dev_mode: Callable[[], bool])`.
- `host.scan()`: finds `plugins/<id>/<newest version>/` and (dev mode) `plugins-dev/<id>/`; reads manifests; imports `plugin.py` as module `shelf_plugin_<id>` with the plugin folder and its `vendor/` first on `sys.path` while importing; records `Loaded(id, manifest, plugin, folder, source: "store"|"dev", error: str | None)`. Toolkit mismatch or import error → listed with `error`, not loaded.
- `host.reload(id)`, `host.unload(id)`; dev-mode change detection: `host.check_dev()` compares the newest mtime under each dev folder and reloads changed ones (called every 3 s by a background thread).
- `host.plugins() -> list[Loaded]`.
- `host.call(id, hook, ctx, *args, limit: float) -> result | None`: runs `hook.fn(ctx, *args)` on a shared `ThreadPoolExecutor(8)`, waits up to `limit`, catches exceptions; on exception or timeout logs to `plugin_log` and counts a failure; 5 failures in 600 s → `state.set_server(id, on=False, off_reason=…)` and `host.unload(id)`.
- `host.context(id, user_id | None) -> Context` (fills settings from State with defaults applied).
- `host.active(id, user_id | None) -> bool`: server on, and (personal) the person on.

- [ ] Tests: loads a valid plugin; a plugin raising at import is listed with its error; toolkit `>=2.0` not loaded; `call` returns None after a hook sleeps past its limit (limit 0.2 s) and the call returns within 0.5 s; five raising calls switch the plugin off with an `off_reason`; dev reload picks up an edited file.
- [ ] Fail → implement → pass → commit.

### Task 5: Events, providers and the seams in app.py

**Files:** Modify `src/shelf/app.py` (create the Host in `create_app`, `app.state.plugins`), `src/shelf/webhooks.py` (`Sender` gets an optional `listener(event, data, user_id)` called on every `emit`), `src/shelf/lyrics.py` (`lyrics_for` takes an optional `extra: Callable[[row], dict | None]` tried after the file and before LRCLIB), cover finder in `src/shelf/coverfix.py` (an optional extra source tried after MusicBrainz). Create `src/shelf/plugins/seams.py` with the glue functions. Test `tests/test_plugins_seams.py`.

**Interfaces — produces (seams.py):**
- `dispatch_event(host, event, data, user_id)`: personal events go to each plugin active for that user, server events to plugins whose server part is on; run in a background queue per plugin (`limit` 60 s); the webhook names map `played → song.played`, `playing → song.started`, `paused → song.paused`, `library → library.scanned`; `song.skipped`, `song.liked`, `playlist.changed`, `user.signed_in` are emitted from their endpoints (`/skipped`, likes PUT, playlist edits, login).
- `home_rows(host, user_id) -> list[dict]`: each active `home_row` hook called in parallel (1.5 s); a result becomes `{"key": "plugin:<id>:<n>", "kind": "plugin", "title", "subtitle", "plugin": id, "songs"|"albums"|"artists"|"playlists"|"cards": [...]}`; appended after Shelf's rows (ordering by use like the rest is stage 2).
- `search_sections(host, user_id, q) -> list[{"plugin", "title", "items": [...]}]`.
- `autoplay_extra(host, user_id, context_ids) -> list[int]`: song ids added to the `/similar` pool's ranking candidates (they still go through the fence, cap and spacing).
- `lyrics_extra(host, row) -> dict | None`, `cover_extra(host, album) -> bytes | None` from server parts.

- [ ] Tests (via the `client` fixture with dev mode on and a test plugin written into `<data>/plugins-dev/`): a `song.played` hook sees the song after `/api/tracks/{id}/played` (wait up to 2 s); not for a person who didn't turn it on; a `home_row` returning a song appears in `/api/home` `rows` for that person only; a sleeping `home_row` doesn't delay `/api/home` past 2 s; a `search` hook's section appears in `/api/search` as `pluginSections`; a server `lyrics` hook answers `/api/tracks/{id}/lyrics` when the file has none and LRCLIB is off.
- [ ] Fail → implement → pass (and full suite) → commit.

### Task 6: Routes, pages and jobs

**Files:** Modify `src/shelf/app.py` (two catch-all routes). Create `src/shelf/plugins/runner.py`, `src/shelf/plugins/jobs.py`. Test `tests/test_plugins_routes_jobs.py`.

**Interfaces — produces:**
- `/api/plugins/{id}/{path:path}` (any method): signed in; finds the plugin's `route` hook matching method and path (exact, or with `{name}` parts passed as keyword arguments); personal routes need the person on; JSON body/query passed as `request: {"query", "json", "method"}`; result returned as JSON; 404 when no match, 403 when off.
- `/plugins/{id}/{path:path}`: static files from the plugin's `pages/` folder, resolved and checked to stay inside it; signed in.
- Jobs: `Scheduler(host)` thread checks every 30 s; `every` jobs run when due (last run kept in `plugin_store` user 0, key `job:<name>`); `on="library.scanned"` jobs run after that event; `per_person=True` runs once per person who has it on. Each run is a child process `python_module("shelf.plugins.runner", "--plugin", id, "--job", name, "--user", uid|"-", "--data", data_dir, "--db", db_path)` with `procs.low_priority()`, killed after 60 s; the runner loads the plugin, builds a Context against the database (no `actions` that need the live hub) and runs the job; its exit code and stderr go to the plugin log; failures count like Task 4.

- [ ] Tests: GET route returns the hook's JSON; `{name}` path part reaches the hook; 403 when the person turned the plugin off; a page file is served, `../plugin.toml` and `%2e%2e/` are refused (404); a job with `every="5 min"` runs in a child process (it writes to the shared store; the test calls `scheduler.tick(now)` directly) and a job that raises is logged.
- [ ] Fail → implement → pass → commit.

### Task 7: Management endpoints

**Files:** Modify `src/shelf/app.py`. Test `tests/test_plugins_api.py`.

**Interfaces — produces:**
- `GET /api/plugins` → for the signed-in person: `[{id, name, version, summary, whatItUses, author, homepage, personal: bool (has personal parts), on, serverOn, settings: [Field as JSON], values: {key: value, secrets shown as "" with "set": true}, pages: ["path", …], error}]` (only plugins whose server part is on, plus nothing else).
- `PUT /api/plugins/{id}/me` body `{on?, values?}` → cleans values with `manifest.clean` (a secret sent as `""` keeps the old one) → returns the item.
- Admin: `GET /api/admin/plugins` → every plugin found incl. errors, `serverOn`, `offReason`, `source`, server settings and values (secrets masked), people on (count), last 50 log lines; `PUT /api/admin/plugins/{id}` `{on?, values?}`; `POST /api/admin/plugins/reload`; `PUT /api/admin/plugins/dev-mode` `{on}` (kept in meta `plugins_dev`).

- [ ] Tests: a person's secret is never returned in full (to them or the admin); a second person can't see the first's values; non-admin gets 403 on admin endpoints; server off hides the plugin from `/api/plugins`; turning a person's plugin off stops its home row at once.
- [ ] Fail → implement → pass → commit.

### Task 8: Web app — Settings → Plugins, Admin → Plugins, plugin rows

**Files:** Create `src/shelf/web/js/plugins.js`. Modify `views.js` (Settings group "plugins": "Coming soon" only when `/api/plugins` is empty, otherwise the list), `admin.js` (group "plugins": list, on/off, server settings form, logs, reload, developer mode switch; "Coming soon" note about the store kept), Home rendering of `kind: "plugin"` rows (songs as track rows/cards, albums/artists/playlists as existing cards, cards as a new `.plugin-card`), search rendering of `pluginSections`, `sw.js`.

**Interfaces — produces:** `renderPluginForm(fields, values) -> html` and `readPluginForm(el, fields) -> values` shared by Settings and Admin; switch/number/choice/text/secret/multiline controls in the existing Settings style.

- [ ] Check in a headless browser against a throwaway server with dev mode on and the example plugins (Task 9) installed: Settings shows the list and saves a form; Admin shows status, logs and turns a plugin off; Home shows "Song of the day"; screenshots at desktop and phone widths; no page errors. Mute or close the tab after.
- [ ] Commit.

### Task 9: Example plugins and a test helper

**Files:** Create `plugins/examples/song-of-the-day/`, `plugins/examples/discord-channel/`, `plugins/examples/lyrics-ovh/` (each `plugin.toml`, `plugin.py`, `README.md`, `tests/test_plugin.py`), `src/shelf/plugins/testing.py` (`fake_context(settings=…, server_settings=…, songs=[…], plays=[…])` and a `FakeHttp` that records requests and returns canned answers). Test runner: `tests/test_example_plugins.py` loads each example through the real Host in a temp data dir.

- Song of the day: personal `home_row` picking a song not played in `skip_recent_days` (setting, default 30), stable for the day (seeded by date and user), per-person `job(every="1 day")` tidying store keys older than a year.
- Discord channel: personal `on("song.played")` posting `{"content": "<user> played <title> by <artist>"}` to the person's own webhook URL (secret setting `webhook_url`, must start with `https://discord.com/api/webhooks/`), a route `POST /test` that sends a test message; nothing sent without a URL. (The "Share to Discord" menu action arrives with menu actions in stage 2.)
- Lyrics.ovh: server `lyrics` hook calling `https://api.lyrics.ovh/v1/<artist>/<title>` (server setting `enabled_online`, default on), caching answers 30 days in the shared store.

- [ ] Each example's own tests pass with `fake_context`; `test_example_plugins.py` loads all three through the Host without errors, and the Discord one sends nothing when its URL is empty.
- [ ] Commit, push, FEATURES.md "Unreleased on main" line (plugins core on main, dev mode only, not released).
