# Plugins Stage 2 (Apps) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Plugins reach every app: menu actions, messages and themes everywhere, and the native Android app shows plugin Home rows, search sections, cards, Settings → Plugins with native forms, plugin pages, menu actions, messages and theme colours — with no Android update needed for a new plugin.

**Architecture:** The server gains three toolkit pieces (menu actions, `ctx.actions.message`, themes) and endpoints for them; messages ride on the existing per-person Connect hub as `notice` messages. The web app adds them to its menus and Display settings. The Android app gets generic renderers driven entirely by the server's JSON.

**Tech Stack:** Python/FastAPI, plain-JS web app, Kotlin/Compose (Android), pytest, JUnit + Robolectric.

**Spec:** `docs/superpowers/specs/2026-11-29-plugins-design.md` (Apps section; stage 2)

## Global Constraints

- Toolkit stays 1.x: everything here is added, nothing changed.
- Menu actions on: `song`, `album`, `playlist`, `artist`. A tap answers `{"message"?: str, "page"?: str, "songs"?: [ids or songs]}`.
- Messages reach only the person's own open apps (their Connect hub), as `notice {text}`; no phone push.
- Themes: a plugin's `theme.toml` gives `[dark]` and/or `[light]` colour sets with the keys `tray sleeve ink ink2 rule accent accent_ink` (`#rrggbb`), and optionally `theme.css` for web/desktop only. The theme choice is per device (Display, "This device only") — *decided by Claude*: Display settings are per device in every app today.
- Android: no new native screens per plugin; everything is drawn from the server's JSON. Plugin pages open in the app's web view.
- Android tests: `cd android && JAVA_HOME=~/.local/share/android-build/jdk sh gradlew testDebugUnitTest` (never with `-Ppreview`).
- Server tests and web rules as in stage 1 (sw.js cache bump and SHELL list).
- Stable Home row keys: `plugin:<id>:<hook name>` (stage 1 minor #11), so rows can be ordered by use like Shelf's own.

## Review Focus

- A menu action on an item the person can't see (someone's private playlist id typed in): refused, the plugin never called.
- A theme with a missing or malformed colour: falls back to Shelf's own colour for that key, never an unreadable screen.
- Messages for a person with no open apps: dropped quietly; for a person with several devices: each shows it once.
- Android with an older server (no `/api/plugins`, no plugin fields): Settings shows "Coming soon", Home and search unchanged, nothing crashes.
- A plugin card or row with no picture, a very long title, or an unknown link kind on Android: drawn sensibly, tapping does nothing harmful.

---

### Task 1: Server — menu actions and messages

**Files:** `src/shelf/plugins/__init__.py` (`menu_action`), `src/shelf/plugins/context.py` (`actions.message`), `src/shelf/plugins/seams.py` (stable keys; `menu_actions`, `run_menu_action`), `src/shelf/app.py` (endpoints; message delivery through the hub), `src/shelf/connect.py` (`Hub.notice_all(text)`). Test `tests/test_plugins_stage2.py`.

**Interfaces — produces:**
- `@plugin.menu_action(label, on="song"|"album"|"playlist"|"artist")` → Hook kind `menu_action`, personal; the function gets `(ctx, item)` where item is the song/album/playlist summary/artist as the apps get it.
- `ctx.actions.message(text)` → shown on this person's open apps.
- `GET /api/plugin-actions?on=song` → `[{"plugin", "action": "<hook name>", "label"}]` for this person.
- `POST /api/plugin-actions/{plugin}/{action}` body `{"on": "song", "id": 7}` (artist: `"name"`) → checks the person may see the item, calls the hook (15 s) → `{"message"?, "page"?, "songs"?: [songs]}` (ids rebuilt from the library); 404 unknown, 403 not on.
- Home row keys become `plugin:<id>:<hook name>`.

- [ ] Tests: listed only for people who turned it on; a song action gets the song and its answer's message comes back; songs answered as ids come back as songs; a private playlist of someone else → 404 without calling the hook; `ctx.actions.message` reaches the person's hub (a test hub with a fake device records the notice) and nobody else's.
- [ ] Fail → implement → pass (and full suite) → commit.

### Task 2: Server — themes

**Files:** `src/shelf/plugins/theme.py` (read `theme.toml`), `src/shelf/plugins/host.py` (keep each plugin's theme), `src/shelf/app.py` (`GET /api/plugin-themes`, `GET /plugins/{id}/theme.css`), `plugins/examples/midnight/` (example theme plugin with tests). Test `tests/test_plugins_stage2.py`.

**Interfaces — produces:**
- `theme.read(folder) -> dict | None`: `{"name", "dark": {key: "#rrggbb"}, "light": {...}, "css": bool}`; unknown keys dropped, bad colours dropped (Review Focus), at least one set required.
- `GET /api/plugin-themes` → `[{"plugin", "id": "<plugin id>", "name", "dark", "light", "css": "/plugins/<id>/theme.css" | null}]` for plugins on for the server (a theme needs no personal switch: picking it is the choice).

- [ ] Tests: a theme with a bad colour keeps the good ones; a plugin without theme.toml isn't listed; theme.css served only when present and the plugin's on.
- [ ] Fail → implement → pass → commit.

### Task 3: Web app — menu actions, messages, themes

**Files:** `src/shelf/web/js/plugins.js` (fetch and cache actions per kind for a minute; run one; apply a theme), `js/main.js` (song, album, playlist and artist menus add plugin actions; answers: message → toast, page → plugin page, songs → play), `js/views.js` (Display: "Theme" choice — Shelf + plugin themes; per device), `js/util.js` or `main.js` startup (apply the chosen theme: CSS variables `--tray --sleeve --ink --ink-2 --rule --cobalt` + `--cobalt-ink` if used, and the plugin's css link), `style.css`, `sw.js`.

- [ ] Browser check on a throwaway server with the examples plus a test menu action plugin: the action shows in a song's menu and its message toasts; picking the Midnight theme recolours the app and survives a reload; switching back restores Shelf's colours; no page errors. Commit.

### Task 4: Android — models and API

**Files:** `android/.../data/Models.kt`, `data/ShelfApi.kt`. Test `data/ShelfApiTest.kt`.

**Interfaces — produces:** `HomeRow` gains `plugin: String? = null, subtitle: String? = null, songs: List<Track> = emptyList(), artists: List<ArtistSummary> = emptyList(), playlists: List<PlaylistSummary> = emptyList(), cards: List<PluginCard> = emptyList()`; `PluginCard(title, subtitle = "", image: String? = null, link: Map<String, JsonPrimitive>? = null, song: Track? = null)`; `SearchResults.pluginSections: List<PluginSection>` (`plugin, title, subtitle` + the same lists); `PluginField(key, label, type, default: JsonElement? = null, help = "", choices = emptyList(), unit = "", min: Double? = null, max: Double? = null)`; `PluginInfo(id, name, version, summary, whatItUses, personal, on, settings: List<PluginField>, values: Map<String, JsonElement>, set: Map<String, Boolean>, pages: List<String>, error: String?)`; `PluginAction(plugin, action, label)`; `PluginActionResult(message: String? = null, page: String? = null, songs: List<Track> = emptyList())`; `PluginTheme(plugin, name, dark: Map<String,String> = emptyMap(), light: Map<String,String> = emptyMap())`. `ShelfApi`: `plugins()`, `setMyPlugin(id, on: Boolean? = null, values: Map<String, JsonElement>? = null)`, `pluginActions(on)`, `runPluginAction(plugin, action, on, id: Int? = null, name: String? = null)`, `pluginRoute(plugin, path)` (GET, returns `PluginActionResult`), `pluginThemes()`. Old servers: 404 on these → empty lists (not errors).

- [ ] Tests: each parses JSON copied from Task 1–2 answers; a 404 from an old server gives empty lists.
- [ ] Fail → implement → pass → commit.

### Task 5: Android — plugin rows, cards and search sections

**Files:** Create `ui/common/PluginRows.kt` (`PluginRow(row, api, onPlay, onAlbum, onArtist, onPlaylist, onPluginPage, say)`: songs as cards that play one song + Autoplay, albums as album cards, artists round, playlists mosaic, cards with picture or initial-on-colour, title ≤ 2 lines). Modify `ui/browse/HomeScreen.kt` (rows with `kind == "plugin"`), `ui/search/SearchScreen.kt` (pluginSections after the rest in All), `ui/AppNav.kt` (route `web/plugin/{id}/{page}` → WebPageScreen `?embed`-less path `/plugins/<id>/<page>`). Card links: album/artist/playlist navigate; song plays `card.song`; page opens the web view; route calls `pluginRoute` and plays its songs or shows its message.

- [ ] Compose tests (Robolectric): a Home with a plugin songs row and a cards row draws both titles; tapping a card with an album link calls onAlbum; a card with no image and a 200-character title doesn't crash; search shows a plugin section.
- [ ] Fail → implement → pass → commit.

### Task 6: Android — Settings → Plugins

**Files:** Create `ui/settings/PluginSettings.kt` (the list and a native form: text, secret (masked, "Saved: type to change it"), number with unit, switch, choice, multiline; Save). Modify `ui/settings/SettingsScreen.kt` (the Plugins group: "Coming soon" when the list is empty, else the list), `ui/AppNav.kt` (pages).

- [ ] Compose tests: an empty list shows Coming soon; a plugin's switch calls `setMyPlugin(on = true)`; filling the form and Save sends the values; a secret field never shows its value.
- [ ] Fail → implement → pass → commit.

### Task 7: Android — menu actions, messages, themes

**Files:** `ui/AppNav.kt` song menu (+ album/playlist/artist menus where the app has them) adds `pluginActions(kind)` (cached a minute), runs them, shows message / opens page / plays songs; `connect/ConnectBridge.kt` (or where the listener lives) shows `notice` texts as a snackbar (they're currently ignored); `ui/theme/Theme.kt` (`ShelfTheme(dark, plugin: PluginTheme?)` builds `ShelfColors` from the theme's set, falling back per key); `settings/SettingsStore.kt` (`pluginTheme: String = ""`); `ui/settings/SettingsScreen.kt` Display (Theme: Shelf + plugin themes).

- [ ] Unit test for `ShelfColors.from(theme set, base)` (bad colour → base's); Compose test: the song menu lists a plugin action and its message is said; a notice from Connect reaches `say`.
- [ ] Fail → implement → pass → full Android suite → commit.

### Task 8: Build, phone, docs

- [ ] Full server suite; full Android suite; `assembleRelease`; install on the Redmi if connected (the owner taps Install), else leave the APK ready and say so.
- [ ] FEATURES.md "Unreleased on main"; push.
