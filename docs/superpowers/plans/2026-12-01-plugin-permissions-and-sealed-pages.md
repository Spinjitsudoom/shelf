# Plugin permissions, sealed pages, slots and the bridge: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Toolkit 1.4. Plugins declare permissions that people approve. Plugins built for newer Shelf versions degrade gracefully instead of failing. Every plugin page runs in a sealed frame that reaches Shelf only through a `shelf` bridge. Pages can appear as panels (album, playlist, artist, Now Playing) and as sidebar entries, on web and native Android.

**Architecture:**
- **Part A (tasks 1–7)** is server-side and UI. It covers permissions (in the manifest, approval in state, enforcement in `ctx`, approval dialogs) and graceful upgrades.
- **Part B (tasks 8–16)** builds sealed frames:
  - signed page links;
  - a CSP sandbox header;
  - an injected page-side `shelf-page.js`;
  - a host-side `bridge.js` with web and Android adapters;
  - panels and the sidebar on top.
- **Android parity:** Android loads a server-hosted `/plugin-frame.html` in a WebView, so the bridge is written once, in JS. Kotlin supplies a `ShelfHost` JS interface.

**Tech Stack:**
- Python 3 / FastAPI / SQLite (`src/shelf`);
- vanilla ES modules (`src/shelf/web/js`);
- Kotlin / Compose / WebView (`android/app/src/main/java/app/shelf`).

**Spec:** `docs/superpowers/specs/2026-12-01-plugin-permissions-and-sealed-pages-design.md`. Read it first; this plan argues from it.

## Global Constraints

**Running things**
- Server tests: `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider <files>`. The full suite takes ~7 min and currently has 543 passing.
- Android tests: `cd android && JAVA_HOME=~/.local/share/android-build/jdk sh gradlew testDebugUnitTest -q`.
- After changing any docstring on `Plugin` or `ctx`, regenerate the reference: `uv run python -m shelf.plugins.reference > docs/plugins/reference.md` (a test checks it).
- Headless browser checks: `chromium-browser --headless=new --no-sandbox --disable-gpu --mute-audio …`.
- Stop test servers by port (`ss -ltnp`, then kill the pid), never with `pkill -f`. Never point a test server at real music folders.

**Versions and parity**
- `TOOLKIT = "1.4"`. Toolkit changes are additive only; nothing existing is renamed or removed.
- Shelf's own version number is decided at release by the owner. Don't bump it.
- Every web change has its Android counterpart in the same task or the paired one: tasks 6↔7 and 13/14↔15.
- Commit and push to `main` after each task, ending each message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

**Permission names and wording**

| Name | Shown text |
|---|---|
| `history` | "See what you've played and liked, and your playlists" |
| `my_music` | "Make and change your playlists and likes" |
| `playback` | "Control what's playing" |
| `overlay` | "Show effects over the app" |
| `network` | "Talk to services on the internet. Pages are kept off the internet; plugin code that runs on the server is checked when it's reviewed for the store." |

- Reserved names: `edit_library`, `import`, `outside_links`. They're accepted but grant nothing.
- No `permissions` key means a legacy plugin, which gets all five. Label: "Made before permissions: it can do everything plugins could before Shelf 1.4."

**Exact messages and limits**
- Python refusal: `PermissionError(f'{plugin} needs the "{name}" permission: add it to plugin.toml')`.
- Bridge refusals use the same text.
- An unknown bridge call rejects with `"not in this Shelf"`.
- Unknown hook or event: log `needs a newer Shelf: <name>` once per plugin load.
- Sandbox: frames use `sandbox="allow-scripts"` and `allow="autoplay"`, never `allow-same-origin`, `allow-popups` or `allow-top-navigation`. Page responses carry the `Content-Security-Policy` directive `sandbox allow-scripts`.
- Signed page links last 3600 s.
- Bridge rate limits: 20 calls/s per frame, and `play` at most once per second.
- Panels start 160 px tall, grow to at most 60% of the viewport height, show at most 3 per screen in plugin-name order, and load lazily when scrolled into view.
- Panel kinds: `album`, `playlist`, `artist`, `now_playing`.

## Review Focus

1. **A page left open past its signed link's expiry.** Its later file loads return 403, while bridge calls keep working because they're host-side. Remounting the frame gets a fresh link. *(Test in Task 8: expired → 403; Task 11: remount fetches a new `src`.)*
2. **A person turns a plugin off, or an admin switches it off, while its panel or page is open.** The next bridge `call` or `store` request gets 404 or 403, and the page sees a rejected promise, not a hang. *(Test in Task 10.)*
3. **Path tricks under the signed prefix:** `~sig/../plugin.py`, `%2e%2e`, an absolute path, or a symlink out of `pages/`. All 404. *(Test in Task 8.)*
4. **Script injection only touches HTML.** `.js`, `.css` and images are byte-identical to the files on disk. An HTML file with no `<head>` still gets the script, before its first element. *(Test in Task 8.)*
5. **A legacy plugin whose update adds `permissions`.** For people who had it on, it keeps running with what they had, and Settings shows "wants to" for the new ones, without being switched off. *(Test in Task 5.)*

---

## Part A: permissions and graceful upgrades

### Task 1: Permissions in plugin.toml

**Files:**
- Modify: `src/shelf/plugins/manifest.py` (the `Manifest` dataclass, `read`, the module docstring).
- Modify: `src/shelf/plugins/__init__.py`. Add constants and export them in `__all__`.
- Test: `tests/test_plugins_permissions.py` (new).

**Interfaces:**
- Produces:
  - in `shelf.plugins`: `PERMISSIONS: tuple[str, ...] = ("history", "my_music", "playback", "overlay", "network")`, `RESERVED_PERMISSIONS = ("edit_library", "import", "outside_links")` and `PERMISSION_TEXT: dict[str, str]` (the shown text above);
  - on `Manifest`: `permissions: list[str]` (as written, normalised to lowercase and de-duplicated), `legacy: bool` (True when the key is absent) and `wants: frozenset[str]`. `wants` is a property: `PERMISSIONS` when legacy, otherwise declared ∩ `PERMISSIONS`.

- [ ] **Step 1: Write failing tests.**
  - `test_permissions_read`: given `permissions = ["network", "History"]`, `m.permissions == ["network", "history"]`, `not m.legacy` and `m.wants == {"network", "history"}`.
  - `test_no_key_is_legacy`: `m.legacy` and `m.wants == set(PERMISSIONS)`.
  - `test_unknown_and_reserved_kept_but_grant_nothing`: given `["import", "teleport"]`, `m.wants == frozenset()`.
  - `test_bad_shape`: `permissions = "network"` raises `ManifestError` naming permissions.
- [ ] **Step 2: Run them.** `… pytest tests/test_plugins_permissions.py`. Expect FAIL.
- [ ] **Step 3: Implement.** Parse in `read()`. Validate a list of strings matching `^[a-z_]{1,32}$` after lowercasing; anything else raises `ManifestError('plugin.toml `permissions` must be a list of names, like permissions = ["network"]')`.
- [ ] **Step 4: Run them.** Expect PASS. Then run `tests/test_plugins*.py`. Expect PASS.
- [ ] **Step 5: Commit.** "Plugin permissions in plugin.toml"

### Task 2: Remembering approvals

**Files:**
- Modify: `src/shelf/db.py` (add a table next to `plugin_users`, line ~190).
- Modify: `src/shelf/plugins/state.py`.
- Test: `tests/test_plugins_permissions.py`.

**Interfaces:**
- Produces:
  - table `plugin_grants(plugin TEXT, user_id INTEGER, perms TEXT /*json list*/, PRIMARY KEY(plugin,user_id))`. `user_id` 0 is the server's grant.
  - `State.granted(plugin: str, user_id: int) -> frozenset[str] | None`. None means never recorded.
  - `State.grant(plugin: str, user_id: int, perms: Iterable[str]) -> None`. This replaces the stored set.
  - `forget()` also clears `plugin_grants`.
  - In a new module `src/shelf/plugins/grants.py`: `effective(manifest, state, plugin_id, user_id: int | None) -> frozenset[str]` and `missing(manifest, state, plugin_id, user_id: int | None) -> list[str]`, sorted in `PERMISSIONS` order. A server part uses grant row 0.
    - Legacy manifest: `wants` (all five), no grant needed.
    - Declared manifest with a grant row: `wants ∩ granted`.
    - Declared manifest with **no** row, and the person (or, for row 0, the server) is already on:
      `wants`. Only turn-ons from before 1.4 can be in this state, because Task 5 always writes a
      row. It's what keeps an update that adds `permissions` from switching anyone off
      (Review Focus 5).
    - Declared manifest, no row, not on: the empty set.

- [ ] **Step 1: Write failing tests.**
  - `test_grant_roundtrip`: `grant("p",1,["network"])`, then `granted("p",1) == {"network"}`; `granted("p",2) is None`.
  - `test_effective_rules`: a legacy manifest returns all five with no grant. A declared `["network","playback"]` manifest granted `["network"]` returns `{"network"}`, and `missing == ["playback"]`.
  - `test_existing_users_keep_legacy_rights`: a person is on (`set_person(on=True)`) with no grant row, and the manifest declares `["network"]`. `effective == {"network"}` and `missing == []`.
  - `test_forget_clears_grants`.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement** the table (`CREATE TABLE IF NOT EXISTS`), the State methods and `grants.py`.
- [ ] **Step 4: Run.** Expect PASS.
- [ ] **Step 5: Commit.** "Remember which permissions each person approved"

### Task 3: Enforcing permissions in ctx

**Files:**
- Modify: `src/shelf/plugins/context.py`:
  - `Context.__init__` gains `permissions: frozenset[str] = frozenset(PERMISSIONS)` and `toolkit: str = TOOLKIT`;
  - `_PersonLibrary`, `_PersonActions` and `Http` get guards.
- Modify: `src/shelf/plugins/host.py`. `context()` passes `grants.effective(...)`.
- Modify: `src/shelf/plugins/seams.py`. Drop `overlay` from `action_answer` and `screen_answer` results when the plugin lacks `overlay`; this needs the plugin's effective set, so pass `perms` in.
- Modify: `src/shelf/plugins/testing.py`. `fake_context(..., permissions: Iterable[str] | None = None)`, where None means all.
- Test: `tests/test_plugins_permissions.py`.

**Interfaces:**
- Consumes: `grants.effective` (Task 2).
- Produces:
  - `ctx.permissions: frozenset[str]` and `ctx.toolkit: str`;
  - guarded calls raise the exact `PermissionError` text from Global Constraints:
    - `history`: `ctx.library.plays/likes/playlists/playlist_for`;
    - `my_music`: `ctx.actions.make_playlist/add_to_playlist/like`;
    - `overlay`: `ctx.actions.overlay`;
    - `network`: `ctx.http.request` (and therefore `get`/`post`).
  - `ctx.library.songs/song/albums/album/artist/search` and `ctx.actions.message` stay unguarded.

- [ ] **Step 1: Write failing tests**, using `fake_context(permissions=[...])`:
  - `test_http_needs_network`: `pytest.raises(PermissionError, match='needs the "network" permission')`.
  - `test_history_guarded`: `plays()` raises without it, and works with it.
  - `test_my_music_guarded`.
  - `test_overlay_guarded`.
  - `test_reading_songs_is_free`: `ctx.library.songs()` works with no permissions.
  - `test_overlay_answer_dropped_without_permission`: install a plugin (use `install` from `test_plugins_seams`) with `permissions = []` whose `screen_opened` returns an overlay. `POST /api/plugin-screens/playlist` → `{}`.
  - `test_ctx_toolkit`: `ctx.toolkit == shelf.plugins.TOOLKIT`.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.** Use one helper, `_need_perm(self, name)`, on each wrapper. `Http` takes an `allowed: bool` and a plugin name. The message uses `ctx.plugin`.
- [ ] **Step 4: Run** the new tests, then all `tests/test_plugins*.py`. Expect PASS. Existing plugins are legacy, so nothing else changes.
- [ ] **Step 5: Commit.** "Plugins only do what they were allowed to"

### Task 4: Graceful upgrades

**Files:**
- Modify: `src/shelf/plugins/__init__.py`:
  - `TOOLKIT = "1.4"`;
  - `on()` stops raising for unknown events;
  - add `Plugin.__getattr__`, `supports()` and `toolkit_at_least()`.
- Modify: `src/shelf/plugins/seams.py` / `host.py` if needed, so `skipped` names get logged once at load: host logs `plugin.skipped` after import.
- Modify: `tests/test_plugins_screens.py:34-35`. Assert `"1.4"`.
- Test: `tests/test_plugins_upgrades.py` (new).

**Interfaces:**
- Produces:
  - `Plugin.skipped: list[str]`, the unknown names asked for;
  - `shelf.plugins.supports(name: str) -> bool`. True for known hook method names (`on`, `home_row`, …, `panel`, `sidebar` once Task 12 lands) and for known event names;
  - `shelf.plugins.toolkit_at_least(v: str) -> bool`;
  - `Plugin.__getattr__(name)` returns a decorator factory that records `name` in `skipped` and returns the function unchanged. It must raise `AttributeError` for dunder names, so pickling and copying still work.

- [ ] **Step 1: Write failing tests.**
  - `test_unknown_event_is_skipped`: `p.on("song.teleported")(fn)` returns `fn`, `p.hooks == []` and `p.skipped == ["song.teleported"]`.
  - `test_unknown_hook_is_skipped`: `@p.future_thing(on="x")` → `fn` is unchanged and `"future_thing" in p.skipped`.
  - `test_dunder_still_raises`: `pytest.raises(AttributeError): p.__nope__`.
  - `test_supports`: `supports("on")` and `supports("song.played")`; `not supports("future_thing")`.
  - `test_toolkit_at_least`: `toolkit_at_least("1.3")` and `toolkit_at_least("1.4")`; `not toolkit_at_least("1.5")`.
  - `test_skipped_logged_on_load`: install a plugin using `plugin.on("x.y")`. It loads (`item.plugin is not None`), and its log contains `needs a newer Shelf: x.y`.
  - `test_unknown_answer_keys_ignored`: a menu action returning `{"message": "hi", "sparkles": 1}` → `{"message": "hi"}`.
  - `test_toolkit_is_1_4`.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.** `menu_action(on=…)` and `screen_opened(on=…)` keep raising for bad kinds. Those are typos in a known hook, not future names. Update `test_plugins_screens.py::test_toolkit_is_1_3` to 1.4.
- [ ] **Step 4: Run** `tests/test_plugins*.py`. Expect PASS.
- [ ] **Step 5: Commit.** "Toolkit 1.4: unknown hooks and events are skipped, supports() and toolkit_at_least()"

### Task 5: Approval in the turn-on, install and admin endpoints

**Files:**
- Modify: `src/shelf/app.py`:
  - `PluginChange` gains `approve: list[str] | None = None`;
  - `my_plugin` (`PUT /api/plugins/{pid}/me`, ~line 4576);
  - `plugin_store_get` (`POST /api/plugins/store/{pid}/install`, ~4611; body `{approve}`);
  - `admin_plugin_install` (~4684);
  - `PUT /api/admin/plugins/{pid}` (~4738);
  - `_person_item` and `_admin_item`.
- Test: `tests/test_plugins_permissions.py`.

**Interfaces:**
- Consumes: `grants.missing` and `State.grant`.
- Produces:
  - Turning on (`on: true`) or installing without an `approve` list covering `missing(...)` returns **409** with `{"detail": {"needs": [{"name", "text"}...], "plugin", "name"}}`, and nothing is turned on.
  - With a covering `approve` list, the endpoint grants `wants ∩ approve` and goes ahead.
  - On an already-on plugin, `PUT …/me` with just `{"approve": [...]}` adds those to the grant. This is the "wants to: Allow" flow.
  - Admin endpoints grant row 0 for server parts.
  - Store install downloads with `turn_on=False` first. On a 409, a download made for nobody is removed (reuse `_last_one_out` logic).
  - `_person_item` and `_admin_item` gain `permissions: [{"name","text"}]` (wants), `legacy: bool` and `wants: [{"name","text"}]` (the missing ones, for an already-on plugin).

- [ ] **Step 1: Write failing tests.**
  - `test_turn_on_needs_approval`: `PUT /api/plugins/p/me {"on": true}` → 409 with `needs` names `["network"]`, and the plugin is still off. With `{"on": true, "approve": ["network"]}` → 200, on, and `granted == {"network"}`.
  - `test_legacy_needs_no_approval`: 200 straight away.
  - `test_update_asks_for_more` (Review Focus 5):
    1. Turn on a legacy plugin.
    2. Rewrite its plugin.toml with `permissions = ["network", "playback"]` and reload.
    3. It's still on, and `GET /api/plugins` shows `wants` = `[]`. Legacy users keep it all, per Task 2's rule.
    4. Then, for a declared plugin granted `["network"]` whose update adds `playback`, `wants` = `["playback"]`. After `PUT …/me {"approve": ["playback"]}`, `wants` is `[]`.
  - `test_store_install_needs_approval`: use the existing store test fixtures in `tests/test_plugins_store*.py`. A first call → 409; a second call with `approve` → installed and on.
  - `test_admin_approval_is_server_row_only`: an admin turning on server parts grants row 0. `grants.missing(m, state, pid, user_id=2)` still lists the personal-data permissions for person 2.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_plugins*.py`. Expect PASS.
- [ ] **Step 5: Commit.** "Turning a plugin on asks for its permissions"

### Task 6: Approval UI on the web

**Files:**
- Modify: `src/shelf/web/js/plugins.js`:
  - the turn-on toggle (~line 179);
  - the store install and update buttons (~285);
  - the admin install;
  - the plugin rows (~165, ~264), which show permissions and the "wants to" row.
- Modify: `src/shelf/web/js/api.js`. `setMyPlugin` passes `approve`; the store install posts `{approve}`.
- Modify: `src/shelf/web/style.css`. Small additions only.
- Modify: `src/shelf/web/sw.js`. Bump the cache version.
- Also change the admin install text at `plugins.js:218`. Replace "with the same access as Shelf itself" with: "Its pages are sealed off and can only use what you approve. Its Python code runs on this server and was reviewed before it was listed."

**Interfaces:**
- Consumes: Task 5's 409 shape and its item fields.
- Produces: `confirmPermissions(plugin: {name}, needs: [{name,text}]) -> Promise<string[] | null>`, a dialog exported from `plugins.js` (Task 11 reuses it for the bar's Allow).
  - The dialog title is "Turn on <name>?" (or "Install <name>?"), followed by one line per permission, then Cancel and Allow.
  - A legacy plugin shows the legacy label under its summary.

- [ ] **Step 1: Implement.** On a 409 with `needs`, show `confirmPermissions`. On Allow, retry with `approve`. For a plugin with non-empty `wants`, the row shows "<name> wants to: …" with an Allow button that calls `setMyPlugin(id, {approve})`.
- [ ] **Step 2: Check it headless.**
  1. Start a dev server on a spare port with a temp data dir and a test plugin declaring `["network"]`.
  2. Load `#/settings?g=apps` and click the toggle. The dialog shows "Talk to services on the internet…".
  3. Allow. The toggle is on.
  4. Use `--dump-dom` with a small injected script, or Playwright if it's present.
  5. Stop the server by port.
- [ ] **Step 3: Commit.** "Web: approve a plugin's permissions when turning it on or installing it"

### Task 7: Approval UI on Android, check.py and Part A docs

**Files:**
- Modify: `android/app/src/main/java/app/shelf/data/Models.kt`. `PluginInfo` gains `permissions: List<PluginPermission> = emptyList()`, `legacy: Boolean = false` and `wants: List<PluginPermission> = emptyList()`. Add `@Serializable data class PluginPermission(val name: String, val text: String)` and `PluginNeeds(val needs: List<PluginPermission>)`.
- Modify: `android/.../data/ShelfApi.kt:95`. `setMyPlugin(id, on, values, approve: List<String>? = null)`. On HTTP 409 it throws `PluginNeedsApproval(needs: List<PluginPermission>)`.
- Modify: `android/.../ui/settings/PluginSettings.kt` and `SettingsScreen.kt:142`. Catch `PluginNeedsApproval`, then show an `AlertDialog` with the same title, lines and buttons as Task 6. Show the "wants to" row with Allow.
- Modify: `src/shelf/plugins/check.py`:
  - **Failure:** the plugin imports `urllib.request`, `http.client`, `socket`, `requests` or `ssl`, or calls `ctx.http`, without `network` (legacy plugins pass).
  - **Failure:** unknown names in `permissions`; `plugin.on("<unknown>")`; `plugin.<unknown>(` decorators. Use AST and the current `PERSONAL_EVENTS`/`SERVER_EVENTS` and hook names.
  - **Note:** `sqlite3` imported.
- Modify: `docs/plugins/guide.md`. New sections: "Permissions (toolkit 1.4)" and "Working on older Shelf servers". Regenerate `docs/plugins/reference.md`.
- Test: `android/app/src/test/.../ShelfApiTest.kt` (`setMyPluginNeedsApproval` parses the 409 `detail.needs`), `tests/test_plugins_check.py` (or the existing check tests file).

- [ ] **Step 1: Write failing tests.**
  - Python: `test_check_network_without_permission_fails`, `test_check_legacy_network_passes`, `test_check_unknown_event_fails`, `test_check_unknown_permission_fails`, `test_check_sqlite_noted`.
  - Kotlin: `setMyPluginNeedsApproval`.
- [ ] **Step 2: Run both.** Expect FAIL.
- [ ] **Step 3: Implement**, including the docs and the reference regeneration.
- [ ] **Step 4: Run** server `tests/test_plugins*.py` and the Android unit tests. Expect PASS. Run `python -m shelf.plugins.check "/var/mnt/nas/Projects/Shelf plugins/flip-side"`. Expect it to pass, since it's legacy.
- [ ] **Step 5: Commit.** "Android approval dialog; check.py knows permissions; guide"

---

## Part B: sealed pages, slots and the bridge

### Task 8: Signed page links, the sandbox header and script injection

**Files:**
- Create: `src/shelf/plugins/pagesign.py`.
- Modify: `src/shelf/app.py`. `plugin_page` (~line 4811) becomes:
  - `GET /plugins/{pid}/~{sig}/{path:path}`, served when the signature checks out;
  - the old `GET /plugins/{pid}/{path:path}`, which needs the cookie and redirects with **307** to the signed form.

  `theme.css` keeps its own route.
- Create: `src/shelf/web/js/shelf-page.js`. Only a stub in this task, `window.shelf = {version: "1.4"}`, so injection can be tested. It's served publicly as a static file (it holds no secrets).
- Test: `tests/test_plugins_sealed.py` (new).

**Interfaces:**
- Produces:
  - `pagesign.sign(secret: bytes, user_id: int, plugin: str, now: float, ttl: int = 3600) -> str`. URL-safe: base64 of `f"{user_id}.{expiry}"` plus a truncated HMAC-SHA256.
  - `pagesign.check(secret: bytes, sig: str, plugin: str, now: float) -> int | None`, the user id.
  - The secret is derived from the app's existing session secret key (`auth` uses `secret_key`), with `hmac.new(key, b"plugin-pages", sha256)`.
  - The served page:
    - HTML (`.html`/`.htm`) gets `<script src="{origin}/js/shelf-page.js"></script>` inserted after `<head…>`. If there's no `<head>`, it goes after `<html…>`; if neither exists, at the start.
    - Every response, whatever its type, carries `Content-Security-Policy: sandbox allow-scripts; <network-dependent directives>`.
    - Without `network`: `default-src 'none'; script-src {origin}/js/shelf-page.js {origin}/plugins/{pid}/ 'unsafe-inline'; style-src {origin}/plugins/{pid}/ 'unsafe-inline'; img-src {origin}/plugins/{pid}/ {origin}/api/plugin-covers/ data: blob:; media-src (same as img); font-src {origin}/plugins/{pid}/ data:; connect-src 'none'`.
    - With `network`: additionally `https:` in img, media, font and connect.
    - Exact directives can be adjusted after Task 16's browser check; record the final ones in the spec's builder notes.
  - `_page_src(pid: str, page: str, user_id: int) -> str` in `app.py` returns `/plugins/<pid>/~<sig>/<page>`. Tasks 10, 11 and 13 use it.

- [ ] **Step 1: Write failing tests.**
  - `test_sign_check_roundtrip`, `test_expired` (`now + 3601` → None), `test_wrong_plugin`, and `test_tampered`.
  - `test_page_needs_cookie_or_sig`: no cookie and no signature → 401. A valid signature with no cookie → 200.
  - `test_old_address_redirects_to_signed`: 307, and the `Location` header contains `/~`.
  - `test_path_tricks` (Review Focus 3): `~sig/../plugin.py`, `~sig/%2e%2e/plugin.toml`, `~sig//etc/passwd`, and a symlink in `pages/` pointing out. Each → 404.
  - `test_only_html_injected` (Review Focus 4): the bytes of `app.js` equal the file on disk. `index.html` contains `/js/shelf-page.js` once, right after `<head>`. A headless `bare.html` gets it at the start.
  - `test_csp_sandbox_every_response`: the header starts with `sandbox allow-scripts` for html, js and png. Without `network`, `connect-src 'none'` appears; with it, `https:` appears.
  - `test_expired_sig_403` (Review Focus 1).
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.** Inject by reading the file and doing a regex insert. Set `Cache-Control: no-store` on HTML.
- [ ] **Step 4: Run** `tests/test_plugins*.py`. Expect PASS. Existing page tests may need updating to the redirect; follow it.
- [ ] **Step 5: Commit.** "Plugin pages: signed links, sandbox header, bridge script"

### Task 9: theme.css filtered

**Files:**
- Modify: `src/shelf/plugins/theme.py`. Add `clean_css(text: str, own: Callable[[str], bool]) -> str`.
- Modify: `src/shelf/app.py`. `plugin_theme_css` (~4800) serves `clean_css(...)` instead of `FileResponse`.
- Modify: `src/shelf/plugins/check.py`. A theme whose `clean_css` output differs from its input fails with "theme.css loads things from outside its folder".
- Test: `tests/test_plugins_theme_css.py` (new).

**Interfaces:**
- Produces: `clean_css`.
  - It drops `@import …;` rules.
  - It replaces `url(x)` with `url("")` unless x is `data:` or a relative path under `theme/` (no `..`, no leading `/`).
  - Those files are served by a new `GET /plugins/{pid}/theme/{path}`, with cookie auth like `theme.css`, and the path is checked to stay inside `<folder>/theme/`. A relative `url()` resolves against `/plugins/{pid}/theme.css`, so it lands there.
  - It drops `expression(` and `-moz-binding`.

- [ ] **Step 1: Write failing tests.**
  - `test_import_dropped`.
  - `test_outside_url_blanked`: `url(https://x/a.png)`, `url("//x/a")`, and `url(/api/me)` all become `url("")`.
  - `test_own_and_data_kept`: `url(theme/bg.png)` and `url(data:image/png;base64,AA)` are unchanged.
  - `test_escapes_dont_sneak`: `url(ht\74ps://x)` and `u\72l(https://x)` are blanked too. Normalise CSS escapes before matching.
  - `test_check_flags_theme`.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expect PASS.
- [ ] **Step 5: Commit.** "Plugin themes can't load anything from outside"

### Task 10: Server endpoints the bridge needs

**Files:**
- Modify: `src/shelf/app.py`.
- Test: `tests/test_plugins_bridge_api.py` (new).

**Interfaces:**
- Consumes: `_page_src` (Task 8) and `grants.effective/missing` (Task 2).
- Produces:
  - `GET /api/plugin-frames/{pid}?page=<path>` → `{"src", "permissions": [names], "missing": [{"name","text"}], "name", "toolkit"}`. It returns 404 when the person may not use the plugin, following the same rule as today's `plugin_page`: personal plugins must be on for them, and server-part plugins must be shown to them. `missing` lists the personal-data permissions (`history`, `my_music`, `playback`) the person hasn't granted. For server-part plugins this is checked against the person's own row, not row 0, per the spec.
  - `GET /api/plugin-store/{pid}/{key}?shared=0|1` → `{"value": …}` (null when absent).
  - `PUT /api/plugin-store/{pid}/{key}` with body `{"value": …}` → 204. It's personal only; `shared=1` → 403 "Pages read the shared store; writes stay in Python". Key: `^[A-Za-z0-9_.:-]{1,100}$`. Values up to 100 KB of JSON, else 413.
  - `GET /api/plugin-covers/{kind}/{id}?sig=<pagesign for the plugin>`. The bridge's covers are signed links to the existing cover image. `kind` is `album` or `song`.
  - `POST /api/plugin-grants/{pid}` with `{"approve": [...]}` grants for this person. The bar's Allow uses it, and it's the same logic as Task 5.

- [ ] **Step 1: Write failing tests.**
  - `test_frame_info`: `src` starts with `/plugins/p/~`, and `permissions` matches the effective set.
  - `test_frame_info_404_when_off` (Review Focus 2): after the person turns the plugin off, frame-info and store calls → 404.
  - `test_store_roundtrip` and `test_store_shared_read_only`.
  - `test_store_limits`: a 101 KB value → 413; the key `../x` → 422.
  - `test_server_part_plugin_needs_own_grant`: an admin grants row 0 for `playback`, and person 2's `missing` still has `playback`. After `POST /api/plugin-grants/{pid}`, it's empty.
  - `test_cover_sig`: no or bad `sig` → 403; a valid one → image bytes.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expect PASS.
- [ ] **Step 5: Commit.** "Endpoints for sealed pages: frame info, store, covers, grants"

### Task 11: The bridge (page side and web host side)

**Files:**
- Modify: `src/shelf/web/js/shelf-page.js`. The full page-side API.
- Create: `src/shelf/web/js/bridge.js`. The host side, plus `webAdapter`.
- Modify: `src/shelf/web/js/plugins.js` (`pluginPageView`, ~line 518) and `src/shelf/web/js/overlay.js` (`showOverlay`). Both now mount through `mountPluginFrame`.
- Modify: the callers in `main.js`, `connect.js` and `plugins.js`. They pass `{plugin, page}` instead of a src string. Keep `DONE` handling.
- Modify: `src/shelf/web/style.css` (the approval bar and the panel header) and `sw.js` (add `bridge.js`, bump the version).

**Interfaces:**
- Consumes: Task 10's endpoints and `confirmPermissions` (Task 6).
- **Page side** (`window.shelf`). Exactly the spec's list, plus `openLink(url)`:
  - `version`, `can(name)`, `context`, `call(method, path, body)`;
  - `store.get/set` and `shared.get`;
  - `nowPlaying()` and `on("song"|"state"|"theme", fn)`;
  - `play`, `queue`, `pause`, `resume`, `next`, `previous` and `seek`;
  - `history.plays/likes`;
  - `like` and `addToPlaylist`;
  - `open`, `openLink`, `message`, `close`, `cover` and `resize`.
- **Protocol.**
  - Messages: page → host `{shelf: 1, ch, id, call, args}`; host → page `{shelf: 1, ch, id, ok, value | error}`; events `{shelf: 1, ch, event, data}`.
  - Handshake: on load, the page sends `{shelf: 1, hello: true}`. The host answers `{shelf: 1, welcome: true, ch, context, permissions, version}`, then filters by `ch` and by `e.source === frame.contentWindow`.
- **Fetch patch.** `window.fetch` sends requests for `/api/plugins/<own id>/…` (relative or absolute) through `call`, and returns `new Response(body, {status, headers})`. Other `/api/` requests reject with `TypeError("Plugin pages reach Shelf through shelf.call; see the guide")`. Everything else uses the native fetch.
- **localStorage.** Access is wrapped so the throw is caught; it logs one console hint pointing to `shelf.store`.
- **Host side.**
  - `mountPluginFrame(container: HTMLElement, {plugin: string, page: string, slot: "page"|"overlay"|"panel", item?: object, adapter}) -> Promise<{frame, destroy(): void}>`.
    - It fetches frame info, builds `<iframe sandbox="allow-scripts" allow="autoplay">`, and enforces permissions and rate limits.
    - It shows the approval bar when `missing` is non-empty and a guarded call arrives: "<name> wants to: … [Allow]". Allow → `POST /api/plugin-grants`, then retry.
    - Watchdog: if a `load` event fires without a `hello` within 3 s, it removes the frame and `POST /api/plugins/{pid}/left` (log "left Shelf"; add this one-line endpoint in this task).
    - `openLink` asks `confirm("Open <host>?")`, then `window.open(url, "_blank", "noopener")` from the host.
  - `webAdapter(player) -> Adapter`, where `Adapter = {play(ids, opts), queue(ids, opts), control(name, arg), nowPlaying(), open(target), message(text), subscribe(emit) -> unsubscribe}`.
    - Mapping: `Player.playList`, `addToQueue`/`playNext`, `pause`/`play`/`next`/`prev`/`seek`, `location.hash`, `toast`.
    - Songs are fetched by id through the existing api.
    - When Connect has another active device, route through Connect's existing remote-control helpers, the same ones the app's buttons use.
- **Rate limits:** as in Global Constraints. Beyond the limit → reject `"too many calls"`.

- [ ] **Step 1: Write the browser check script** `tests/browser/sealed_check.py` (pytest-skipped when `chromium-browser` is missing). It starts a temp server with a fixture plugin `tests/fixtures/sealer/` whose `pages/probe.html` tries to:
  - read `parent.document`;
  - read `document.cookie`;
  - `fetch('/api/me')`;
  - `fetch('/api/plugins/sealer/ping')`;
  - `shelf.store.set/get`;
  - `shelf.play([id])` without `playback`.

  It writes the results into `document.title` as JSON. The check loads `#/plugins/sealer/probe.html` with `--dump-dom --mute-audio` and asserts:
  - `parent`: blocked;
  - `cookie`: `""`;
  - `me`: rejected;
  - `ping`: `{"pong": true}`;
  - `store`: round-trips;
  - `play`: rejected with the `playback` message.
- [ ] **Step 2: Run it.** Expect FAIL.
- [ ] **Step 3: Implement** `shelf-page.js`, `bridge.js` and `webAdapter`, and switch `pluginPageView` and `showOverlay` to them.
- [ ] **Step 4: Run the browser check.** Expect PASS. Also load the Flip Side (copy `/var/mnt/nas/Projects/Shelf plugins/flip-side` into the temp server's `plugins-dev`). Confirm that `index.html` shows its effects list, which means `fetch(API + "/now")` worked through the patch, and that the overlay page closes on `shelf:overlay-done`.
- [ ] **Step 5: Run** `tests/test_plugins*.py`. Expect PASS.
- [ ] **Step 6: Commit.** "Sealed plugin pages on the web, with the shelf bridge"

### Task 12: Panels and the sidebar (server)

**Files:**
- Modify: `src/shelf/plugins/__init__.py`:
  - add `PANEL_KINDS = ("album","playlist","artist","now_playing")`;
  - add `Plugin.panel(on: str, title: str)` (kind `"panel"`, name = `on`, `options={"title"}`);
  - add `Plugin.sidebar(title: str, page: str)` (kind `"sidebar"`, name = `title`, `options={"page"}`; it's data, so no `fn`: store `fn=None`);
  - add docstrings;
  - extend `supports`.
- Modify: `src/shelf/plugins/seams.py`. Add `panel_answers(host, user_id, on, item, src_for) -> list[dict]`, and extend `screen_kinds` to include kinds with panel hooks.
- Modify: `src/shelf/db.py` and `state.py`. Add table `plugin_hidden(user_id, plugin, kind, PRIMARY KEY(...))` and `State.hidden(user_id) -> set[tuple[str,str]]` and `State.hide(user_id, plugin, kind, hidden: bool)`.
- Modify: `src/shelf/app.py`:
  - `POST /api/plugin-screens/{on}` accepts `now_playing` (no body needed: item `{}`). It answers `{..existing overlay keys.., "panels": [{"plugin","name","title","page","src"}]}`, with at most 3 panels, in plugin-name order, hidden kinds left out. A missing or failed hook means no panel.
  - `GET /api/plugin-sidebar` → `[{"plugin","name","title","page"}]`.
  - `PUT /api/plugin-panels/hidden` with body `{plugin, kind, hidden}`.
  - `GET /api/plugin-panels/hidden` → `[{plugin, kind}]`.
- Modify: `src/shelf/plugins/reference.py`. Add hook order entries `panel` and `sidebar`. Regenerate the reference.
- Test: `tests/test_plugins_panels.py` (new).

**Interfaces:**
- Produces: the endpoints above. `panel` hooks follow the same rules as `screen_opened`: personal, time-limited, and answering `{"page": "…"}` or None.

- [ ] **Step 1: Write failing tests.**
  - `test_panel_kinds_checked`: `panel(on="song")` raises.
  - `test_album_panel_in_screen_answer`: `panels[0]["page"] == "notes.html"`, and `src` starts with `/plugins/`.
  - `test_now_playing_panel`.
  - `test_at_most_three_in_name_order`: four plugins → three, sorted by name.
  - `test_hidden_kind_left_out`, then shown again after unhiding.
  - `test_failed_or_none_means_no_panel`.
  - `test_sidebar_listed_only_for_people_with_it_on`.
  - `test_screen_kinds_include_panels`.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_plugins*.py`, including the reference test. Expect PASS.
- [ ] **Step 5: Commit.** "Toolkit 1.4: panels and sidebar entries"

### Task 13: Panels and the sidebar (web)

**Files:**
- Modify: `src/shelf/web/js/views.js`. In `albumView` (~256), `playlistView` (~364) and `artistView` (~621), add a `<div class="plugin-panels">` after the header, before the song list.
- Modify: `src/shelf/web/js/npv.js` (`mountPanel`, ~25). Add a panels section below the controls.
- Modify: `src/shelf/web/js/plugins.js`:
  - `pluginScreenOpened(route)` now also returns `panels`;
  - add `renderPanels(el, panels, {kind, item, player})`. It uses an IntersectionObserver to mount lazily through `mountPluginFrame(slot: "panel")`. The header is the plugin name plus a ⋯ menu with "Hide on albums" / "playlists" / "artists" / "Now Playing", which calls `PUT /api/plugin-panels/hidden`;
  - add `refreshSidebar()`.
- Modify: `src/shelf/web/index.html` (a container in the sidebar, after the playlists section, ~line 131) and `main.js` (call `refreshSidebar` alongside `refreshPluginActions`, and route `#/plugins/<id>/<page>` as today).
- Modify: the Settings → Plugins rows in `plugins.js`. List hidden kinds with "Show again".
- Modify: `style.css` (`.plugin-panels`, `.plugin-panel`, header and sizing; `min-height: 160px`, `max-height: 60vh`) and `sw.js` (bump).

**Interfaces:**
- Consumes: Task 12's endpoints and Task 11's `mountPluginFrame`.

- [ ] **Step 1: Extend** `tests/browser/sealed_check.py` with a fixture `panel(on="album")` page that calls `shelf.resize(300)` and writes `shelf.context.item.id` into its title. Assert the panel iframe exists on `#/album/<id>`, is 300 px tall, and that its context `item.id` equals the album id.
- [ ] **Step 2: Run it.** Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run it.** Expect PASS. Then the full browser check.
- [ ] **Step 5: Commit.** "Web: plugin panels on album, playlist, artist and Now Playing; sidebar entries"

### Task 14: The frame host page for Android

**Files:**
- Create: `src/shelf/web/plugin-frame.html`. It contains a full-size sealed frame container. It imports `js/bridge.js` and mounts with the `androidAdapter` when `window.ShelfHost` exists. It reads `plugin`, `page`, `slot` and `item` (JSON) from the query.
- Modify: `src/shelf/web/js/bridge.js`. Add `androidAdapter()`:
  - calls map to `ShelfHost.play(json)`, `queue(json)`, `control(name, arg)`, `open(json)`, `message(text)`, `close()`, `resize(px)`, `openLink(url)` and `nowPlaying() -> json string`;
  - it exposes `window.shelfHost.emit(event, dataJson)` for Kotlin to push `song`, `state` and `theme` events.

  Confirmation for `openLink` is native on Android: Kotlin shows the dialog.
- Modify: `sw.js`. Leave `plugin-frame.html` out of the cache.
- Test: extend the browser check with `tests/fixtures/frame-host-test.html`, served only by the test server. It defines a stub `window.ShelfHost` that records calls, then loads `plugin-frame.html?plugin=sealer&page=probe.html&slot=page` in the same window (via `location.replace`, keeping the stub through `sessionStorage`, or by having plugin-frame.html accept the adapter from `window.opener`; the builder chooses). Assert that `shelf.play` reaches the stub when `playback` is granted.

- [ ] **Step 1: Write the check.**
- [ ] **Step 2: Run it.** Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run it.** Expect PASS.
- [ ] **Step 5: Commit.** "plugin-frame.html: the bridge's host page for the Android app"

### Task 15: Android: sealed frames, panels, sidebar and overlay

**Files:**
- Create: `android/.../ui/web/PluginFrame.kt`:
  - `@Composable fun PluginFrame(server: String, token: String?, plugin: String, page: String, slot: String, item: JsonObject?, host: ShelfHostActions, modifier: Modifier, onHeight: (Int) -> Unit = {})`;
  - it uses a WebView loading `"$server/plugin-frame.html?..."`, with the cookie set as in `WebPageScreen`;
  - `shouldOverrideUrlLoading` returns `true` for every request that isn't the frame host page (no navigating away);
  - it uses `addJavascriptInterface(ShelfHostBridge(host), "ShelfHost")`.
- Create: `android/.../ui/web/ShelfHostBridge.kt`:
  - `interface ShelfHostActions { fun play(ids: List<Long>, start: Int, shuffle: Boolean); fun queue(ids: List<Long>, next: Boolean); fun control(name: String, arg: Double?); fun open(target: JsonObject); fun message(text: String); fun close(); fun openLink(url: String); fun nowPlaying(): JsonObject }`;
  - `class ShelfHostBridge(actions): @JavascriptInterface` methods that parse JSON (kotlinx) and post to the main thread;
  - `fun emitJs(event: String, data: JsonObject): String`, which builds the `shelfHost.emit(...)` script.
- Modify: `android/.../ui/web/PluginOverlay.kt`. `OverlayLayer` loads `plugin-frame.html?slot=overlay` instead of `overlayWrapper`, keeping `dispatchTouchEvent = false`. `ShelfOverlay.done` becomes `ShelfHost.close`. Delete `overlayWrapper`.
- Modify: `android/.../ui/AppNav.kt:403`. Plugin pages use `PluginFrame(slot="page")` instead of `WebPageScreen`. `Routes.pluginFile` keeps building paths, now passed as plugin and page. Add the sidebar entries to the library places list in `ui/browse/LibraryScreen.kt`, from `GET /api/plugin-sidebar`.
- Modify: `android/.../ui/browse/DetailScreens.kt` (the album and playlist headers), `ArtistScreen.kt` and `ui/player/NowPlayingScreen.kt`. A panels section: `PluginPanels(kind, item, panels)` where each panel is a `PluginFrame(slot="panel")`. The height starts at 160 dp and follows `onHeight`, capped at 60% of the screen. Panels are only composed when visible (LazyColumn items already are). A header row carries the plugin name and a ⋯ menu with "Hide on albums" and the rest.
- Modify: `android/.../data/Models.kt` and `ShelfApi.kt`:
  - `PluginScreenAnswer` gains `panels: List<PluginPanel> = emptyList()`;
  - add `PluginPanel(plugin, name, title, page, src)`;
  - add `pluginSidebar()`, `hidePanel(plugin, kind, hidden)` and `hiddenPanels()`;
  - `pluginScreenOpened` supports `now_playing`.
- Modify: `android/.../ui/settings/PluginSettings.kt`. Hidden kinds get "Show again".
- `ShelfHostActions` implementation in `AppNav.kt`: map to the existing player controller (play/queue by ids via `ShelfApi` song lookups), navigation for `open`, a snackbar for `message`, and an `AlertDialog` "Open <host>?" for `openLink`. Push `song` and `state` events from the player state flow, and `theme` from the theme state, via `evaluateJavascript(emitJs(...))`.
- Tests: `android/app/src/test/.../ShelfHostBridgeTest.kt` (parses `play`/`queue`/`control`/`open` JSON, ignores malformed input, and `emitJs` escapes quotes) and `ShelfApiTest` (`pluginPanelsAnswer`, `pluginSidebar`, `hiddenPanels`).

- [ ] **Step 1: Write the failing Kotlin tests.**
- [ ] **Step 2: Run** `gradlew testDebugUnitTest`. Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expect PASS. Then run `sh android/build.sh` (or the project's debug build command from the memory notes) to make sure it compiles.
- [ ] **Step 5: Commit.** "Android: sealed plugin frames, panels, sidebar entries and overlays through the bridge"

### Task 16: Page checks in check.py, final browser pass, docs

**Files:**
- Modify: `src/shelf/plugins/check.py`. Scan `pages/**/*.html` and `*.js` with regexes:
  - fail on `location =`, `location.href =`, `location.assign(`, `location.replace(`, `window.open(` and `top.location`;
  - fail on `<a … target=` or `<form … action=` pointing to `http(s):` or `//`;
  - note any `/api/` string not under `/api/plugins/<id>/`.
- Modify: `docs/plugins/guide.md`. New sections: "Sealed pages and the bridge", "Panels and the sidebar", and a bridge reference table. Update the Pages and routes example (`shelf.call`, with the `fetch` note), the Overlays sections (`shelf.close()`, keeping `shelf:overlay-done` documented) and the Themes section (outside urls are dropped).
- Modify: `docs/FEATURES.md`. Add a "Not released yet" entry for toolkit 1.4. Prepend the release notes (`packaging/release-notes.md`) and add a `whatsnew.json` top entry, under the heading the owner gives at release time. Use a placeholder version heading `## Unreleased: toolkit 1.4` that the release step renames.
- Modify: the spec's "Left to the builder" section. Record the final CSP directives and the cover choice.
- Test: `tests/test_plugins_check.py` (`test_page_navigation_fails`, `test_page_external_form_fails`, `test_page_other_api_noted`).

- [ ] **Step 1: Write the failing tests.**
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement**, along with the docs.
- [ ] **Step 4: Run the full server suite** (~7 min) and expect everything to pass. Then the browser check, the Android unit tests, and `python -m shelf.plugins.check` on the Flip Side, which should pass with no failures.
- [ ] **Step 5: Commit.** "check.py reviews plugin pages; guide and notes for toolkit 1.4"
- [ ] **Step 6: Phone checks for the owner (batched).** List these in the final message:
  1. Turning on a plugin shows the permission dialog.
  2. An album panel.
  3. A Now Playing panel.
  4. A sidebar entry.
  5. The Flip Side overlay is still touch-through.
  6. A page's Play button plays.
