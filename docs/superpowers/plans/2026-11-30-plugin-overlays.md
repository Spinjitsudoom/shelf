# Plugin overlays (toolkit 1.1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A plugin's menu entry can open an album, playlist or artist screen and play one of its
pages over it as a see-through overlay. The Flip Side uses this.

**Architecture:**
- The server keeps two new answer fields, `overlay` and `open`, after making them safe.
- The web app shows the overlay with a new `overlay.js` module (a full-window iframe). This also
  covers the desktop app and Lite.
- Native Android shows it with a new `PluginOverlay` composable (a transparent WebView).
- Pages end the overlay with `parent.postMessage("shelf:overlay-done", "*")`.

**Tech Stack:** Python/FastAPI and pytest for the server; vanilla ES modules for the web app; Kotlin
and Jetpack Compose for Android; headless Chromium to check the pages.

**Spec:** `docs/superpowers/specs/2026-11-30-plugin-overlays-design.md`

## Global Constraints

- Toolkit `TOOLKIT = "1.1"`. Shelf version `2.1.0` everywhere it is declared:
  - `pyproject.toml`
  - `src/shelf/__init__.py`
  - `desktop/package.json`
  - `android/app/build.gradle.kts`, with versionCode `20100`
  - `packaging/flatpak/...metainfo.xml`
  - `src/shelf/web/whatsnew.json`
- The done message is exactly the string `"shelf:overlay-done"`.
- The time limit is exactly 30 seconds. The fade-out takes 400 ms.
- `open` allows only `{"album": int}`, `{"playlist": int}` and `{"artist": str}`. A `bool` is not an
  int.
- When both are present, `overlay` wins over `page`. `message` and `songs` still apply first.
- The Flip Side never names the show. Its `toolkit` stays `">=1.0, <2"`.
- Work on branch `plugin-overlays` in Shelf's repository. The plugin has its own repository at
  `/var/mnt/nas/Projects/Shelf plugins/flip-side`.

## Review Focus

- A second overlay while one is showing replaces it. The old iframe, timer and listeners are gone.
- Navigating with `open` while the overlay starts: the overlay must survive the route change it
  caused. Only a later change, made by the person, closes it.
- An overlay page that fails to load (404) or never posts done is still closed by the 30-second
  limit, and ✕ works throughout.
- A `postMessage("shelf:overlay-done")` from a different window (another iframe, or the app
  itself) must not close the overlay.
- The person is on the Now Playing screen on Android when the entry runs: `open` must leave Now
  Playing (`nowPlaying = false`), as the page path already does.

---

### Task 1: Server, toolkit 1.1, docs, version

**Files:**
- Modify: `src/shelf/plugins/seams.py` (`action_answer`)
- Modify: `src/shelf/plugins/__init__.py` (`TOOLKIT`, `menu_action` docstring)
- Modify: `docs/plugins/guide.md` (new "Overlays" section under "Menu entries")
- Regenerate: `docs/plugins/reference.md` with `python -m shelf.plugins.reference`
- Modify: every version location in the Global Constraints, and `tests/test_secure.py` if it pins
  the version
- Add the 2.1.0 entry to `src/shelf/web/whatsnew.json`. Under "new": "Plugin overlays: a plugin can
  play a short full-screen moment over an album or playlist."
- Test: `tests/test_plugins_overlay.py` (new)

**Interfaces:**
- Produces: `action_answer(library, answer) -> dict` with the optional keys `overlay: str` and
  `open: dict`, alongside `message`, `page` and `songs`.

- [ ] **Step 1: Write the failing tests** in `tests/test_plugins_overlay.py`, using `NoLibrary`
  from `test_plugins_stage2` (or a local equivalent):
  - `test_overlay_and_open_are_kept`: `{"overlay": "o.html", "open": {"album": 3}, "page": "index.html"}`
    comes back unchanged.
  - `test_blank_overlay_is_index`: `{"overlay": ""}` gives `{"overlay": "index.html"}`.
  - `test_bad_overlay_dropped`: `{"overlay": "../x"}` gives `{}`.
  - `test_open_kinds`: `{"playlist": 2}` and `{"artist": "Kate Bush"}` are kept. These give `{}`:
    - `{"song": 1}`
    - `{"page": "x"}`
    - `{"album": "3"}`
    - `{"album": True}`
    - `{"artist": 5}`
    - `{"album": 1, "playlist": 2}`
    - `"album"`
  - `test_toolkit_is_1_1`: `shelf.plugins.TOOLKIT == "1.1"`.
- [ ] **Step 2:** Run `uv run pytest tests/test_plugins_overlay.py -q`, with
  `UV_PROJECT_ENVIRONMENT=$HOME/.local/share/shelf/venv`. Expected: fails.
- [ ] **Step 3: Implement** in `action_answer`:
  - `overlay` goes through `_page`.
  - `open` is kept only if it's a one-key dict whose key is in `{"album": int, "playlist": int,
    "artist": str}` and whose value has exactly that type (bool excluded).
  - Set `TOOLKIT = "1.1"`.
- [ ] **Step 4: Run the tests.** Expected: they pass. Then run the plugin suites
  (`uv run pytest tests -q -k plugins`). Expected: all pass. A test pinning "1.0" is updated to
  "1.1", with a ruling.
- [ ] **Step 5: Docs and version.** The guide's Overlays section says:
  - what `overlay` and `open` do;
  - that the page has a transparent `html, body`;
  - that it ends with `parent.postMessage("shelf:overlay-done", "*")`;
  - to keep it under about 10 seconds; the app closes it after 30;
  - that ✕, Esc and Back close it;
  - that taps and clicks go through it to Shelf's screen, so it can't have buttons of its own;
  - to send `page` too, for older apps.

  Then regenerate the reference and bump the versions.
- [ ] **Step 6: Commit** with the message "Toolkit 1.1: overlay and open in menu answers".

### Task 2: Web app overlay

**Files:**
- Create: `src/shelf/web/js/overlay.js`
- Modify: `src/shelf/web/js/plugins.js` (`pluginMenuItems` run handler)
- Modify: `src/shelf/web/style.css` (`.plugin-overlay` styles, z-index 100: above the current top
  of 90)
- Check: `/tmp/.../scratchpad/overlay-harness.html`. This is not committed.

**Interfaces:**
- Produces:
  - `showOverlay(src: string, { timeout = 30000 } = {}) -> void`
  - `closeOverlay() -> void`
- `plugins.js` calls `showOverlay(`/plugins/${encodeURIComponent(plugin)}/${page}`)`. The page path
  is encoded segment by segment, as `pluginPageView` does.
- Hashes for `open`:
  - `#/album/<id>`
  - `#/playlist/<id>`
  - `artistHref(name)` from views.js, or the same `#/artist/${encodeURIComponent(name)}`

- [ ] **Step 1: Write the harness check.**
  - **Setup:** a page that imports `overlay.js` and calls `showOverlay` on a child page. The child
    posts `"shelf:overlay-done"` after 300 ms.
  - **Assertions** (written into `document.title`, then read with `--dump-dom`):
    1. the overlay exists right after `showOverlay`;
    2. `window.postMessage("shelf:overlay-done")` from the parent itself doesn't close it;
    3. the child's done message closes it, once the fade is over (within 1 s);
    4. a second `showOverlay` while one is open leaves exactly one `.plugin-overlay`;
    5. Esc closes it;
    6. a `timeout: 500` overlay closes by itself;
    7. a `hashchange` fired *during* `showOverlay`'s first tick doesn't close it, but a later one
       does;
    8. clicks go through: with the overlay showing, `document.elementFromPoint` at the window's
       centre is the harness's own button underneath (not the iframe or wrapper), and a click
       there reaches it. At the ✕'s centre, it is the ✕.
- [ ] **Step 2:** Run it in headless Chromium. Expected: fails, because `overlay.js` doesn't exist.
- [ ] **Step 3: Implement `overlay.js`.**
  - **The layer:** a fixed full-window wrapper, `.plugin-overlay`, holding an `<iframe
    allow="autoplay" referrerpolicy="same-origin">` with a transparent background, and a ✕
    `<button aria-label="Close">`. The wrapper and iframe have `pointer-events: none`, and the ✕
    has `pointer-events: auto`, so everything but the ✕ is clicked through.
  - **Closing:** on
    - a `message` whose `e.source === iframe.contentWindow && e.data === "shelf:overlay-done"`;
    - ✕;
    - Esc;
    - a `hashchange` after the first animation frame;
    - the timeout.

    It fades opacity to 0 over 400 ms, then removes the wrapper and all listeners and timers.
  - **Replacing:** a new `showOverlay` closes the old one at once, without the fade.
- [ ] **Step 4: Wire `plugins.js`.** After `message` and `songs`:
  - if `r.open`, set `location.hash`;
  - then, if `r.overlay`, call `showOverlay(...)`;
  - else if `r.page`, open the page as now.
- [ ] **Step 5: Run the harness.** Expected: all 8 assertions pass.
- [ ] **Step 6: Commit** with the message "Web: plugin overlays".

### Task 3: Android overlay

**Files:**
- Modify: `android/app/src/main/java/app/shelf/data/Models.kt`. `PluginActionResult` gains
  `val overlay: String? = null` and `val open: PluginOpen? = null`, where
  `@Serializable data class PluginOpen(val album: Int? = null, val playlist: Int? = null, val artist: String? = null)`.
- Create: `android/app/src/main/java/app/shelf/ui/web/PluginOverlay.kt`
- Modify: `android/app/src/main/java/app/shelf/ui/AppNav.kt`. This covers `runPluginAction`, a new
  `var overlay by remember { mutableStateOf<String?>(null) }` (the path), and calling
  `PluginOverlay` inside the root `Box` while `overlay` is set.

**Interfaces:**
- Produces:
  `@Composable fun PluginOverlay(server: String, token: String?, path: String, onDone: () -> Unit)`.
  `path` is `plugins/<id>/<page>`, encoded segment by segment as `web/plugin/{id}/{page}` does.
  It draws nothing in Compose itself. It adds a native view layer above the app and removes it
  when it leaves.

- [ ] **Step 1: Build `PluginOverlay`.**
  - **Why not an `AndroidView`:** Compose gives a touch only to the topmost thing under the
    finger. It never passes an unused touch down to what's beneath, so an `AndroidView` overlay
    would block every tap even with the WebView refusing it.
  - **The layer:** in a `DisposableEffect(path)`, it finds the activity's
    `android.R.id.content` `FrameLayout` (via `LocalView.current.rootView`). It adds a
    `FrameLayout` there, `MATCH_PARENT`, above the `ComposeView`, and removes it in `onDispose`.
    The layer isn't clickable or focusable.
  - **Clicking through:** the WebView is a small subclass whose `dispatchTouchEvent` returns
    `false`. A `FrameLayout` then offers the touch to the next child down, which is Compose, so
    taps, scrolls and Play all reach the app.
  - **The ✕:** an `ImageButton` in the layer's top end corner, below the status bar (from
    `ViewCompat` insets). It's the only part of the layer that takes a tap.
  - **The view:** a full-screen WebView in that layer. It gets:
    - the cookie set as in `WebPageScreen`;
    - JavaScript and DOM storage on;
    - `settings.mediaPlaybackRequiresUserGesture = false`;
    - `setBackgroundColor(TRANSPARENT)`;
    - `addJavascriptInterface(object { @JavascriptInterface fun done() = post { onDone() } }, "ShelfOverlay")`.
  - **The done script:** in `onPageStarted` and `onPageFinished`, `evaluateJavascript` adds a
    `message` listener that calls `ShelfOverlay.done()` when `e.data === "shelf:overlay-done"`.
    Adding it twice is harmless.
  - **Other ways out:** the ✕, `BackHandler { onDone() }`, and
    `LaunchedEffect(path) { delay(30_000); onDone() }`.
  - **Fading:** closing runs `layer.animate().alpha(0f).setDuration(400)`, then removes the layer
    and destroys the WebView. Taps still go through during the fade.
- [ ] **Step 2: Wire `runPluginAction`.** After `message` and `songs`:
  - with `r.open`, set `nowPlaying = false` and navigate to `Routes.album`, `Routes.playlist` or
    `Routes.artist`;
  - with `r.overlay`, set `overlay` to the path;
  - otherwise, with `r.page`, do what it does now.
- [ ] **Step 3: Build.** Run `cd android && ./gradlew assembleDebug`. Expected: BUILD SUCCESSFUL.
  The SDK is at `~/.local/share/android-build/sdk`. If the NAS share breaks Gradle, build from a
  local copy, and record a ruling. On a phone, check that Play and scrolling work with the overlay
  showing, and that ✕ and Back close it.
- [ ] **Step 4: Commit** with the message "Android: plugin overlays".

### Task 4: The Flip Side 0.2.0

This task is in the plugin's own repository.

**Files:**
- Create: `pages/effects.js`. It's the shared engine, moved out of `index.html`:
  - `sound(on)`, `thunder`, `buzz`, `boom`;
  - `bolt`, `flash`, `shake`, `spores`;
  - `logo(text)`;
  - `sizeLayers()`, `later()`, `clearLater()`.
- Modify: `pages/index.html`, so it imports `effects.js` and behaves the same as before.
- Create: `pages/overlay.html`.
- Modify: `plugin.py`, `plugin.toml` (version `0.2.0`), `README.md`, `tests/test_flip_side.py`.

**Interfaces:**
- Consumes the server answer fields from Task 1.
- Menu entries:
  - `play_album`, "Play with the effect", on album: answers
    `{"songs": [...], "overlay": "overlay.html", "open": {"album": id}, "page": "index.html"}`.
  - `play_playlist`, "Play with the effect", on playlist: answers
    `{"overlay": "overlay.html", "open": {"playlist": id}, "page": "index.html"}`. It replaces
    `open_playlist`.
  - `choose_album` and `choose_playlist`, "Choose an effect…": save `now` as before, and answer
    `{"page": "index.html"}`.

- [ ] **Step 1: Update the tests.**
  - Album and playlist answers match the shapes above.
  - The choose entries save `now` and answer page only.
  - All existing `/now` and `/effect` tests still pass.
- [ ] **Step 2: Run them.** Expected: the new ones fail.
- [ ] **Step 3: Implement** the hooks.
- [ ] **Step 4: Run them.** Expected: they pass.
- [ ] **Step 5: Build `overlay.html`.**
  - **The page:** transparent `html, body`. It fetches `/now` and runs the effect over the
    transparent page.
  - **Storm:** a dim storm sky fades in to about 85%.
  - **Flip:** a black layer flickers between 0 and 0.85, then the red world rotates in.
  - **Then the title card:** `logo(title)` and the subtitle, held for 1.5 s.
  - **Fading out:** everything fades out over 600 ms, then the page calls
    `parent.postMessage("shelf:overlay-done", "*")`.
  - **Taps:** there's no tap-to-skip. Taps go through to Shelf's page, and the app's ✕ ends it.
  - **Reduced motion:** the title card fades in and out only.
  - **If `/now` fails:** it posts done at once.
- [ ] **Step 6: Check both pages in headless Chromium.**
  - **The overlay:** inside a parent harness page that records the done message, for each effect
    and for reduced motion. Expected: done arrives within 12 s, with no console errors.
  - **The full page:** the earlier stub-server check still renders the list and buttons.
- [ ] **Step 7: Store check and copies.** Run `python -m shelf.plugins.check .`. Expected: it
  passes. Then refresh `store-upload/flip-side/` and `~/.local/share/shelf/plugins-dev/flip-side/`
  with the six essential files, plus `pages/overlay.html` and `pages/effects.js`.
- [ ] **Step 8: Commit** with the message "0.2.0: overlays".

### Task 5: Shelf release notes

- [ ] **Step 1:** In `docs/FEATURES.md`, add a 2.1.0 line for plugin overlays, in the style of the
  existing entries.
- [ ] **Step 2:** Run the full server suite: `uv run pytest tests -q`. Expected: all pass, or only
  failures that already failed on `main` (checked by running the same failing tests on `main`).
- [ ] **Step 3: Commit** with the message "FEATURES: 2.1.0".
