# Playlist picker setting (toolkit 1.5) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `playlists` plugin setting (each person ticks their own playlists), drawn in Settings →
Plugins on web and Android; The Flip Side 0.3.0 plays its effect when a ticked playlist opens.

**Architecture:** The server adds the type to the manifest and `clean()`, keeps the value as a list
of ints for plugin code, and sends it to the apps as an id string (`"1,3"`) so older Android apps
don't crash. The web form and the Android form each draw a ticklist from the person's playlists.
The plugin uses toolkit 1.3's `screen_opened` with a 120-second replay guard.

**Tech Stack:** Python/FastAPI + pytest; vanilla ES modules; Kotlin/Compose; headless Chromium.

**Spec:** `docs/superpowers/specs/2026-12-06-playlist-picker-design.md`

## Global Constraints

- `TOOLKIT = "1.5"`. Shelf `2.2.0` everywhere `2.1.4` is declared: `pyproject.toml`,
  `src/shelf/__init__.py`, `desktop/package.json` and `desktop/package-lock.json` (both entries),
  `packaging/flatpak/io.github.spinjitsudoom.Shelf.metainfo.xml` (new release line, keep the old),
  `android/app/build.gradle.kts` (`2.2.0`, versionCode `20200`, and its comment), whatsnew.json
  (new entry).
- Type name exactly `"playlists"`. Plugin code sees `list[int]`; apps see `str` like `"1,3"`, empty `""`.
- At most 500 ids; no repeats; order kept; `bool` is not an int.
- `playlists` in `[[server_settings]]` raises `ManifestError`.
- Flip Side: version `0.3.0`, `toolkit = ">=1.5, <2"`, `permissions = ["overlay"]`, setting key
  `play_on_open`, replay guard `120` seconds, store key `last_open` with keys `"playlist:<id>"`.
  Never names the show.
- Work on branch `playlist-picker` in Shelf's repo. The plugin repo is
  `/var/mnt/nas/Projects/Shelf plugins/flip-side` (branch `main`).
- Python for tests: `$HOME/.local/share/shelf/venv/bin/python` (the repo's `.venv` is empty on the NAS).

## Review Focus

- An Android app from before 2.2 opening Settings → Plugins: every value must be a JSON primitive
  (string for `playlists`), or `jsonPrimitive` crashes it. Its save sends `"1,3"` back.
- A stored value from before (missing key, or junk) must clean to `[]`, never raise and reset the
  person's other settings to defaults (`host._clean` falls back to defaults on any ManifestError).
- The web Save on a plugin with no playlists loaded (request failed) must not wipe the saved ticks.
- Going Back to a ticked playlist within 120 s plays nothing; "Open with the effect" followed by
  the app's screen-opened question plays one effect, not two.
- The overlay page with a cover that fails to load shows no broken-image icon.

---

### Task 1: Server, toolkit 1.5, docs, version

**Files:**
- Modify: `src/shelf/plugins/__init__.py` (TOOLKIT), `src/shelf/plugins/manifest.py` (`TYPES`,
  `_fields`, `Field.json`, `clean`), `src/shelf/app.py:4710` (`_masked`), `src/shelf/plugins/check.py`
  if it lists types, `docs/plugins/guide.md`, `docs/plugins/reference.md` (regenerate), versions,
  `src/shelf/web/whatsnew.json`, `docs/FEATURES.md`
- Test: `tests/test_plugins_playlists_setting.py` (new)

**Interfaces:**
- Produces: setting `type == "playlists"`; `clean()` → `list[int]`; API values → `"1,3"`;
  `Field.json()["default"] == ""` for this type. PUT `/api/plugins/{id}/me` accepts list or string.

- [ ] **Step 1: Write the failing tests** in `tests/test_plugins_playlists_setting.py`:
  - `test_clean_takes_lists_and_strings`: `clean([F], {"p": [3, 1, 3, True, 2.0, 2.5, "x"]})["p"] == [3, 1, 2]`;
    `{"p": "1, 3,,x7"}` → `[1, 3, 7]`; `{}` → `[]`; `{"p": None}` → `[]`; `{"p": {"a": 1}}` → `[]`;
    `{"p": list(range(600))}` → length 500.
  - `test_playlists_not_in_server_settings`: a manifest with it under `[[server_settings]]` raises
    `ManifestError` matching `"each person"`.
  - `test_field_json_default_is_text`: `Field.json()["default"] == ""` even with `default = [1]`.
  - `test_apps_get_ids_as_text` (API, reuse `tests/test_plugins_api.py`'s client fixture pattern
    with a dev plugin that has a `playlists` setting): after PUT `values: {"p": [4, 2]}` the answer's
    `values["p"] == "4,2"`; after PUT `{"p": "9"}` it's `"9"`; `ctx.settings["p"] == [9]` via
    `plugin_host.context(...)`.
  - `test_toolkit_is_1_5`: `TOOLKIT == "1.5"`.
- [ ] **Step 2: Run** `$PY -m pytest tests/test_plugins_playlists_setting.py -q`. Expected: FAIL
  (unknown type / toolkit 1.4).
- [ ] **Step 3: Implement.** Add `"playlists"` to `TYPES`; in `_fields` reject it when `where` is
  `server_settings` (`f"{where} {key}: playlists is for each person's own settings"`); default `[]`.
  `clean()` branch per the constraints (strings: `re.findall(r"\d+")`). `_masked`: for this type,
  `shown[key] = ",".join(map(str, v))`. `Field.json`: default `""` for this type. TOOLKIT `"1.5"`.
- [ ] **Step 4: Run** the new tests and `tests/test_plugins_manifest.py tests/test_plugins_api.py
  tests/test_plugins_toolkit.py tests/test_plugins_check.py`. Expected: PASS (update any test
  asserting `"1.4"`).
- [ ] **Step 5: Docs and version.** Guide: settings types gain `playlists` (example from the spec,
  "a list of playlist ids in `ctx.settings`", toolkit 1.5, personal settings only); toolkit
  versions paragraph gains "1.5 added the `playlists` setting" and "This is toolkit **1.5**";
  `shelf.version` row `"1.5"` if the bridge reports TOOLKIT. Regenerate the reference the way its
  header says. All versions to 2.2.0 per Global Constraints; whatsnew entry ("Plugins can let you
  tick your playlists in their settings"); FEATURES line.
- [ ] **Step 6: Commit** `Toolkit 1.5: a playlists setting (2.2.0)`.

### Task 2: Web form

**Files:**
- Modify: `src/shelf/web/js/plugins.js` (`pluginForm`, `readPluginForm`, `mountMyPlugins`),
  `src/shelf/web/style.css` (picker rules, after `.plugin-form`)
- Test: headless Chromium harness in the scratchpad that imports `plugins.js` and renders a form.

**Interfaces:**
- Consumes: values `"1,3"` from Task 1.
- Produces: `pluginForm(fields, values, have, { playlists = null } = {})`;
  `readPluginForm` → `number[]` for `playlists`.

- [ ] **Step 1: Write the harness** asserting: with playlists `[{id:1,name:"A",trackCount:1},{id:3,…},{id:5,…}]`
  and value `"1,3"`, boxes 1 and 3 are ticked; "2 chosen"; ticking 5 → `readPluginForm` gives
  `[1, 3, 5]` and the count says "3 chosen"; `playlists: []` shows "You haven't made any
  playlists yet."; `playlists: null` (failed load) shows "Couldn't load your playlists." and
  `readPluginForm` omits the key (so Save keeps the saved ticks).
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement** as the spec's Web section and the mockup: `.plugin-field.picker` full
  width, `.pick-list` scroll box, `<label class="pick">` with checkbox (`data-pick-id`), 
  `playlistCover(p, {size: 36})`, name and "1 song"/"N songs"; the list element carries
  `data-plugin-field`. Count updates on change. `mountMyPlugins` fetches `api.playlists()` once,
  only when a plugin in the list has a `playlists` field; on failure passes `null`.
- [ ] **Step 4: Run the harness** in light and dark; screenshot. Expected: PASS, looks like the mockup.
- [ ] **Step 5: Commit** `Web: the playlists setting, a ticklist in Settings → Plugins`.

### Task 3: Android form

**Files:**
- Modify: `android/app/src/main/java/app/shelf/ui/settings/PluginSettings.kt`,
  `android/app/src/main/java/app/shelf/ui/settings/SettingsScreen.kt`

**Interfaces:**
- Consumes: values `"1,3"`; `LibrarySource.playlists(): List<PlaylistSummary>`; `MosaicCover`.

- [ ] **Step 1: Implement.** `PluginSettings(..., playlists: suspend () -> List<PlaylistSummary>? = { null })`,
  loaded once when any plugin has a `playlists` field (failure → null). The field's text stays
  the id string. `Field` gains a `"playlists"` branch: rows of `Checkbox`, `MosaicCover`
  (36 dp, from the summary's covers via `address`), name and "N songs"; "N chosen" below; empty
  and failed-load words as on the web. `value()`: `"playlists"` → `JsonArray` of ints parsed from
  the text. SettingsScreen passes `{ a?.playlists() }`.
- [ ] **Step 2: Build** `cd android && ./gradlew assembleDebug`. Expected: BUILD SUCCESSFUL.
- [ ] **Step 3: Commit** `Android: the playlists setting`.

### Task 4: The Flip Side 0.3.0, release checks

**Files (plugin repo):** `plugin.toml`, `plugin.py`, `pages/index.html`, `pages/overlay.html`,
`pages/effects.js` (if covers are drawn there), `README.md`, `tests/test_flip_side.py`

**Interfaces:**
- Consumes: `ctx.settings["play_on_open"]: list[int]`; `screen_opened`; `shelf.cover({album})`.

- [ ] **Step 1: Write the failing tests:**
  - `test_settings_defaults` → `{"effect": "Storm then flip", "sounds": True, "play_on_open": []}`.
  - `test_opening_a_ticked_playlist_plays_the_effect`: settings `play_on_open=[3]`,
    `plugin.call("screen_opened", "playlist", ctx, PLAYLIST) == {"overlay": "overlay.html"}` and `/now`
    is that playlist.
  - `test_unticked_playlist_plays_nothing` → `None`.
  - `test_back_within_two_minutes_plays_nothing`: patch the plugin's clock; second call at +119 s
    → `None`; at +121 s → overlay.
  - `test_open_with_the_effect_counts`: `open_playlist` then `screen_opened` at once → `None`.
  - `test_choose_entries_and_effect_route_are_gone`: no hook named `choose_album`,
    `choose_playlist` or route `POST /effect`.
  - `test_now_keeps_album_ids_for_covers`: `/now["coverAlbums"] == [7, 9]` for PLAYLIST, `[7]` for
    the album; no `covers`, no `own`.
  - Drop the tests of the removed features.
  (Check how `plugin.call` names a `screen_opened` hook in `shelf.plugins.testing`; use that.)
- [ ] **Step 2: Run** `$PY -m pytest tests -q` in the plugin repo. Expected: FAIL.
- [ ] **Step 3: Implement** per the spec's Flip Side section. Pages: covers via
  `await shelf.cover({album: id})`, `<img>` removed on `error`; `index.html` loses the
  per-item effect buttons and the POST.
- [ ] **Step 4: Run** pytest, then `$PY -m shelf.plugins.check .` with Shelf's branch on the path.
  Expected: PASS, nothing for a reviewer beyond the overlay permission.
- [ ] **Step 5: Headless look** at `overlay.html` and `index.html` with a stub `window.shelf`
  (`cover` resolving to a data: PNG, `call` serving `/now`). Expected: covers shown, no console errors
  beyond AudioContext autoplay.
- [ ] **Step 6: Commit** in the plugin repo `0.3.0: play on chosen playlists, covers through the bridge`;
  copy the six store files to `store-upload/flip-side/` and `~/.local/share/shelf/plugins-dev/flip-side/`.
- [ ] **Step 7: Full suite** in Shelf: `$PY -m pytest tests -q`. Expected: all pass.
