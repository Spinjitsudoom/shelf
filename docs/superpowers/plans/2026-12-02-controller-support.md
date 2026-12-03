# Controller Support and Console Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Drive Shelf's web app (desktop player, browsers) with a game controller, switching into a simplified, bigger "console mode" with a pop-up keyboard and a small controller settings page; give the native Android app the controller's player buttons.

**Architecture:** Two pure, DOM-free modules (`spatial.js` picks the nearest item in a direction; `padmap.js` turns gamepad snapshots into actions with repeat timing) are unit-tested with `node --test`. `console.js` owns the `body.console` class, its on/off rules, doubled-input suppression and the controller settings page; `gamepad.js` polls the Gamepad API and acts on the page (focus, back, player); `osk.js` is the on-screen keyboard. All console looks are CSS under `body.console`; the normal layout doesn't change. Android maps controller keys in `MainActivity.dispatchKeyEvent` to player actions collected in `AppNav`.

**Tech Stack:** Vanilla ES modules (no build step), CSS, Gamepad API; headless Chromium over CDP for browser checks (pytest); Kotlin/Compose + JUnit for Android.

**Spec:** docs/superpowers/specs/2026-12-02-controller-support-design.md

## Global Constraints

- No change to the normal layout: every console look hangs off `body.console`; mouse/touch/keyboard users never see it.
- Console mode only when the window is wider than 760 px (`matchMedia("(min-width: 761px)")`); narrower, the controller still moves focus and works the player, layout unchanged.
- On when a controller button is pressed or a stick passes the dead zone (0.5); off on a trusted mouse click (`pointerdown` mouse/pen), a touch, or a non-modifier key from a physical keyboard. Mouse movement alone never switches it off.
- Doubled input: trusted clicks/key presses within 150 ms of a controller press are the controller's: they neither switch console mode off nor act a second time.
- Repeat on hold: first repeat after 400 ms, then every 120 ms.
- Seek step 10 s (or 30 s from console settings); volume step 5 % (0.05).
- Console settings are per device, in `settings` (settings.js, localStorage): `padMove: "stick" | "dpad"` (default `"stick"`), `consoleStart: false`, `seekStep: 10`.
- Plugin frames are never entered: one item the focus passes over (no `focus()` into an iframe); A does nothing on them. Plugin overlays never take the focus.
- No new visual language: existing focus ring (`:focus-visible`, `--cobalt`), existing button/setting-row styles, only bigger.
- Every new web file goes into sw.js `SHELL`, and the cache name is bumped (`shelf-shell-v104` → `v105`).
- Browser checks use a temporary data folder and generated tones only (never real music folders), Chromium with `--mute-audio`, and stop their server by its own process (never `pkill -f`).
- Commit and push to main after each task (owner's standing rule).

## Review Focus

1. Controller left connected on a desktop, never touched → console mode must stay off (Task 3 check `untouched_pad_stays_normal`).
2. Steam/AntiMicroX sending a mouse click with A → one activation, console mode stays on (Task 3 check `doubled_click_ignored`).
3. A page with nothing focusable (empty Downloads, an error page) → B still goes back; the move controls do nothing and don't throw (Task 4 check `empty_page_b_goes_back`).
4. The on-screen keyboard open when console mode turns off (mouse click) → keyboard closes, the typed text stays in the field (Task 5 check `keyboard_closes_on_mouse`).
5. A grabbed slider when B or a route change happens → released, nothing stuck in grab (Task 4 check `grab_released_on_b`).

---

### Task 1: `spatial.js`, the nearest item in a direction

**Files:**
- Create: `src/shelf/web/js/spatial.js`
- Create: `tests/js/spatial.test.mjs`
- Modify: `.github/workflows/tests.yml` (the step after `node --test desktop/test/*.test.js`: add `node --test tests/js/`)

**Interfaces:**
- Produces:
  - `pickNext(from: Rect | null, items: Rect[], dir: "up"|"down"|"left"|"right"): number` — index into `items`, or -1. `Rect` is `{left, top, right, bottom}` (a DOMRect works). `from == null` → 0 if items non-empty, else -1.
  - `pageTarget(from: Rect, items: Rect[], dir: "up"|"down", pageHeight: number): number` — index, or -1 when nothing lies that way.

- [ ] **Step 1: Write the failing tests** in `tests/js/spatial.test.mjs` (import `../../src/shelf/web/js/spatial.js`; helper `r(x, y, w = 100, h = 100)`):
  - `3x3 grid, right from the middle picks the middle-right` (grid at x/y 0,120,240): `pickNext(mid, grid, "right") === index of (240,120)`.
  - `down from top-left picks the one straight below, not the diagonal`.
  - `nothing that way gives -1`: right from (240,120) → -1.
  - `a wide bar below is reachable`: items = grid + `{left:0, top:400, right:1000, bottom:460}`; down from (240,240) → the bar.
  - `off-axis distance counts more than on-axis`: from (0,0), items `A = r(300, 0)` and `B = r(120, 260)`; right → A.
  - `overlapping rows count as aligned`: from `r(0,0,100,40)`, items `r(150,20,100,40)` and `r(130,200,100,40)`; right → the first.
  - `null from picks the first`: `pickNext(null, grid, "down") === 0`; `pickNext(null, [], "down") === -1`.
  - `pageTarget down jumps about a page`: a 1-column list of 30 rows 50 px tall, from row 2, `pageHeight 500` → row 11 or 12 (assert `>= 10 && <= 12`); from row 28 → 29 (the last); from row 29 → -1.
  - `pageTarget up mirrors down`: from row 20 → between 9 and 11.

- [ ] **Step 2: Run them and see them fail**
  Run: `node --test tests/js/`
  Expected: FAIL, `Cannot find module …/spatial.js`.

- [ ] **Step 3: Implement `pickNext` and `pageTarget`** in `src/shelf/web/js/spatial.js` (no DOM access; header comment saying it's pure and tested by `tests/js/spatial.test.mjs`).
  Candidates for a direction: items whose centre lies beyond `from`'s centre in that direction by more than 1 px. Score = `along + 3 * across`, where `along` = gap from `from`'s leading edge to the item's near edge (0 if they overlap on that axis) and `across` = gap between the two rects' ranges on the other axis (0 if they overlap). Ties: smaller centre-to-centre distance. `pageTarget`: among items beyond `from` in that direction, the one whose top is closest to `from.top ± 0.9 * pageHeight`, preferring overlap with `from`'s horizontal range; if none reaches that far, the farthest one that way.

- [ ] **Step 4: Run them and see them pass**
  Run: `node --test tests/js/`
  Expected: all `spatial` tests pass.

- [ ] **Step 5: Commit and push**
  `git add src/shelf/web/js/spatial.js tests/js/spatial.test.mjs .github/workflows/tests.yml && git commit -m "Controller: pick the nearest item in a direction (spatial.js)" && git push`

---

### Task 2: `padmap.js`, controller snapshots into actions

**Files:**
- Create: `src/shelf/web/js/padmap.js`
- Create: `tests/js/padmap.test.mjs`

**Interfaces:**
- Produces:
  - `BUTTON = { A: 0, B: 1, X: 2, Y: 3, LB: 4, RB: 5, LT: 6, RT: 7, SELECT: 8, START: 9, UP: 12, DOWN: 13, LEFT: 14, RIGHT: 15 }` (standard mapping); left stick axes 0/1, right stick 2/3.
  - `createPadReader({ deadZone = 0.5, scrollDeadZone = 0.2, firstRepeat = 400, repeat = 120 } = {})` → `{ step(pad, now, opts) }`.
  - `step(pad: {buttons: {pressed: boolean, value: number}[], axes: number[]}, now: number, { moveWith = "stick", dpadMoves = false } = {})` → `{ actions: Action[], used: boolean }`.
  - `Action` is one of: `{type: "move", dir}` (dir `"up"|"down"|"left"|"right"`), `{type: "seek", dir: -1|1}`, `{type: "volume", dir: -1|1}`, `{type: "scroll", x, y}` (each -1..1, 0 inside `scrollDeadZone`; emitted every step while the right stick is out), `{type: "button", name}` with name in `"a","b","x","y","start","select","lb","rb","lt","rt"` (press edge only; LT/RT count as pressed when `value > 0.5`).
  - Roles: `moveWith "stick"`: left stick → move; D-pad left/right → seek -1/+1, up/down → volume +1/-1 (up is louder). `moveWith "dpad"`: D-pad → move; left stick left/right → seek, up/down → volume. `dpadMoves: true` (keyboard, menu or dialog open): both D-pad and left stick → move. move/seek/volume fire on the press edge and repeat while held (400 ms, then every 120 ms). A stick direction is its dominant axis past `deadZone`.
  - `used` is true when any button has a press edge this step or either stick is past `deadZone`.

- [ ] **Step 1: Write the failing tests** in `tests/js/padmap.test.mjs` (helper `pad({press: [...indices], axes: [...]})` building 17 buttons and 4 axes):
  - `A press gives one button action, holding gives no more`: step at t=0 with A → `[{type:"button", name:"a"}]`, `used: true`; t=16 and t=1000 still held → `[]`.
  - `left stick right moves, then repeats on the schedule`: axes[0]=0.9 at t=0 → one move right; t=399 → none; t=400 → one; t=519 → none; t=520 → one.
  - `stick inside the dead zone does nothing`: axes[0]=0.3 → `{actions: [], used: false}`.
  - `D-pad right seeks forward by default, up is louder`: RIGHT → `{type:"seek", dir:1}`; UP → `{type:"volume", dir:1}`.
  - `dpadMoves turns the D-pad into moves`: RIGHT with `{dpadMoves: true}` → `{type:"move", dir:"right"}`.
  - `moveWith dpad swaps the roles`: RIGHT with `{moveWith:"dpad"}` → move right; axes[0]=0.9 with `{moveWith:"dpad"}` → seek 1.
  - `LT counts by its value`: buttons[6] `{pressed:false, value:0.8}` → `{type:"button", name:"lt"}` once.
  - `right stick scrolls every step`: axes[3]=0.6 at t=0 and t=16 → each step has `{type:"scroll", x:0, y:0.6}` (y passed through; x 0 inside its dead zone).
  - `releasing and pressing again fires again`: A at t=0, released t=16, pressed t=32 → second action at t=32.

- [ ] **Step 2: Run them and see them fail**
  Run: `node --test tests/js/`
  Expected: `padmap` tests FAIL (module missing); `spatial` still passes.

- [ ] **Step 3: Implement `createPadReader`** in `src/shelf/web/js/padmap.js` (pure; keeps the previous step's pressed set and per-direction hold start/last-fire times).

- [ ] **Step 4: Run them and see them pass**
  Run: `node --test tests/js/`
  Expected: all pass.

- [ ] **Step 5: Commit and push**
  `git commit -m "Controller: turn controller state into actions with hold-to-repeat (padmap.js)"` (add both files), `git push`.

---

### Task 3: Console mode (`console.js`), its rail, its look, and its settings page

**Files:**
- Create: `src/shelf/web/js/console.js`
- Create: `tests/browser/harness.py` (moved from `tests/browser/sealed_check.py`: `free_port`, `port_free`, `make_track`, `Server`, `Browser`; `sealed_check.py` imports them, behaviour unchanged)
- Create: `tests/browser/console_check.py`
- Modify: `src/shelf/web/js/settings.js` (`DEFAULTS`: `padMove: "stick"`, `consoleStart: false`, `seekStep: 10`)
- Modify: `src/shelf/web/index.html` (`.tabbar`: add a Podcasts link `href="#/podcasts" data-nav="podcasts"` and a controller-settings link `href="#/console-settings" data-nav="console-settings" aria-label="Controller settings"` with the gear icon, both `class="console-only"`; use existing icons)
- Modify: `src/shelf/web/js/main.js` (`parseRoute`: `case "console-settings": return { name: "console-settings", nav: "console-settings" }`; `drawRoute`: `consoleSettingsView(view)`; call `mountConsole()`; at the end of `render()` dispatch `window` event `"shelf:rendered"` with `detail: { key }`)
- Modify: `src/shelf/web/style.css` (a `/* ---------- console mode ---------- */` section)
- Modify: `src/shelf/web/sw.js` (add `js/console.js`, `js/spatial.js`, `js/padmap.js`; cache `shelf-shell-v105`)

**Interfaces:**
- Produces (console.js):
  - `consoleOn(): boolean`
  - `setConsole(on: boolean): void` — adds/removes `console` on `<body>`; refuses "on" below 761 px; dispatches `window` event `"shelf:console"` with `detail: { on }` only when the state changes.
  - `markPad(now = performance.now()): void` — a controller press just happened.
  - `fromPad(e: Event): boolean` — `e.isTrusted` and within 150 ms of the last `markPad`.
  - `mountConsole(): void` — applies `consoleStart` at start; capture-phase `window` listeners: trusted `click`/`pointerdown`/`mousedown`/`keydown`/`contextmenu` that are `fromPad(e)` get `preventDefault()` + `stopImmediatePropagation()` (doubled input); otherwise a mouse/pen/touch `pointerdown` or a non-modifier trusted `keydown` calls `setConsole(false)`; leaving the ≥761 px width turns it off.
  - `consoleSettingsView(view: HTMLElement): void` — the "Controller" page: Move with (Left stick / D-pad → `padMove`), Start in console mode (`consoleStart`), Seek step (10 s / 30 s → `seekStep`), and a Mixer row linking `#/mixer`; built from the existing Settings row/toggle/select markup and classes, so it looks like Settings.
- Produces (harness.py): the same `Server`, `Browser` (`eval`, `send`, `wait`, `pump`, `close`), `free_port`, `port_free`, `make_track` sealed_check uses today.
- Produces (console_check.py): a pytest module run by name like sealed_check (skipped without `chromium-browser`), with a gamepad stub injected via `Page.addScriptToEvaluateOnNewDocument`: `window.__pad = {buttons: 17 × {pressed:false, value:0}, axes:[0,0,0,0], connected:true, mapping:"standard", index:0}`, `navigator.getGamepads = () => [window.__pad]`, and helpers `__press(i)`, `__release(i)`, `__stick(axis, v)` (each also dispatches `gamepadconnected` once). Later tasks add checks to this file.

- [ ] **Step 1: Move the helpers** into `tests/browser/harness.py`; make `sealed_check.py` import them.
  Run: `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q -p no:cacheprovider tests/browser/sealed_check.py -s`
  Expected: passes as before.

- [ ] **Step 2: Write the failing checks** in `tests/browser/console_check.py` (1280×800 window; a test server and two tones as in sealed_check). Until Task 4 wires the controller, the checks drive `setConsole`/`markPad` through `import("/js/console.js")` in `eval`:
  - `console_class_and_rail`: `setConsole(true)` → `document.body.classList.contains("console")`; the `.tabbar` is visible and has 7 links including Podcasts and Controller settings; `.topbar`, `#library` and `#btn-npv` aren't visible; the `.console-only` links are hidden after `setConsole(false)`.
  - `narrow_window_refuses`: at 700×800 (`Emulation.setDeviceMetricsOverride`), `setConsole(true)` leaves the class off.
  - `mouse_click_turns_off`: on, then a CDP `Input.dispatchMouseEvent` press/release → off.
  - `doubled_click_ignored`: on, `markPad()`, then a CDP click at once → still on, and a click listener on the clicked element saw nothing; a CDP click 300 ms later → off.
  - `untouched_pad_stays_normal`: page loads with the stub connected and nothing pressed, wait 1 s → class off.
  - `console_settings_page`: `#/console-settings` shows "Move with", "Start in console mode", "Seek step" and a link to `#/mixer`; changing Move with to D-pad stores `padMove: "dpad"` in `localStorage.settings`.
  - `start_in_console`: with `consoleStart: true` in `localStorage.settings`, a reload comes up with the class on.

- [ ] **Step 3: Run and see them fail**
  Run: `… uv run pytest -q -p no:cacheprovider tests/browser/console_check.py -s`
  Expected: FAIL (`/js/console.js` 404).

- [ ] **Step 4: Implement** console.js, the settings defaults, the tabbar links, the route, the `shelf:rendered` event, sw.js, and the console CSS. CSS decisions:
  - `.console-only { display: none }`; under `body.console` they show.
  - `body.console`: the `.tabbar` becomes a vertical rail at the left (Controller settings at its bottom); hide `.topbar`, `#library`, both `.resizer`s, `#npv`, and in the player bar `#btn-npv`, `#btn-queue`, `.dj-skip`, `.dj-req`, the Mixer link, `#btn-fullscreen`; keep cover/title, shuffle, prev/play/next, repeat, seek, lyrics, sleep, devices, volume (undo `.hide-mobile` hiding is not needed: ≥761 px only).
  - Bigger: scale the app area about 1.35× (Chromium `zoom` on `#app` is acceptable); track rows hide their secondary buttons except like and ⋯.
  - The focus ring under `body.console`: same colour, 3 px; also applied to `.pad-focus` (Task 4 marks plugin frames with it).
  - Don't touch anything outside `body.console` (and `.console-only`).

- [ ] **Step 5: Run and see them pass**
  Run: the console_check command above, then `node --test tests/js/` and `for f in src/shelf/web/js/*.js src/shelf/web/sw.js; do node --check "$f"; done`
  Expected: all pass.

- [ ] **Step 6: Commit and push**
  `git commit -m "Console mode: the class, its on/off rules, the rail, bigger look, controller settings page"`, `git push`.

---

### Task 4: `gamepad.js`, the controller working the page

**Files:**
- Create: `src/shelf/web/js/gamepad.js`
- Modify: `src/shelf/web/js/main.js` (call `mountGamepad({...})` after the transport exists)
- Modify: `src/shelf/web/sw.js` (add `js/gamepad.js`; the cache name stays `shelf-shell-v105`, already bumped in Task 3 and not yet released)
- Modify: `tests/browser/console_check.py`

**Interfaces:**
- Consumes: `pickNext`, `pageTarget` (Task 1); `createPadReader`, `BUTTON` (Task 2); `consoleOn`, `setConsole`, `markPad` (Task 3); `closeMenu`, `menuOpen` (menu.js); `settings` (settings.js); `keyboardOpen`, `openKeyboard`, `closeKeyboard`, `keyboardMove`, `keyboardButton`, `keyboardRoot` (Task 5; until Task 5 lands, guard with optional calls — Task 5 replaces the guards).
- Produces: `mountGamepad(actions: { transport, player, syncVolume(): void, openNowPlaying(): void, closeNowPlaying(): void, nowPlayingOpen(): boolean }): () => void`.

Behaviour (decided here, so the implementer doesn't guess):
- Polls `navigator.getGamepads()` on `requestAnimationFrame` while a pad is present and `document.visibilityState === "visible"`; starts on `gamepadconnected` or if a pad is already there at mount; stops when none. Uses the first non-null pad. `step(...).used` → `markPad()` and `setConsole(true)` (which refuses below 761 px).
- `dpadMoves` is true when the keyboard, the menu layer (`#menu-layer:not([hidden])`) or a `dialog[open]` is the top layer; `moveWith` from `settings.get("padMove")`.
- Top layer: keyboard root → `#menu-layer` (not hidden) → last `dialog[open]` → `#nowplaying` (not hidden) → `#app`. Items: visible, enabled `a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"]), iframe` inside it, excluding anything in `[hidden]`, `[inert]`, `.console-only` while console is off, and plugin overlays.
- The "current" item is `document.activeElement` when it's inside the layer, else the gamepad's own remembered element (iframes). Moving: `pickNext(currentRect, rects, dir)`; nothing current → the first item in `#view` (or the layer's first). Normal elements get `focus({ preventScroll: true, focusVisible: true })`; iframes are never focused: blur the active element and mark the iframe with class `pad-focus`. Remove `pad-focus` from the previous one. Then `scrollIntoView({ block: "nearest", inline: "nearest" })`.
- Buttons:
  - a: grabbed slider → let go; `input[type=range]` → grab (class `pad-grab`, move along its axis changes it by `max(step, (max - min) / 40)`, dispatching `input` then `change`; `.vfader` is vertical); text field (`input` of type text/search/url/email/number/password, or `textarea`) → `openKeyboard(el)` when `consoleOn()`, else `el.focus()`; iframe → nothing; else `el.click()`.
  - b: grabbed → let go; keyboard open → `closeKeyboard()`; `menuOpen()` → `closeMenu(true)`; `dialog[open]` → `requestClose()` (fallback `close()`); `nowPlayingOpen()` → `closeNowPlaying()`; else if `location.hash` isn't `""`/`"#/"` → `history.back()`.
  - x: the item's own menu: a ⋯/menu button inside the focused element or its `.track-row` (the existing `[data-action$="menu"]` / `[data-action="menu-track"]` buttons) is clicked; otherwise a `contextmenu` MouseEvent at the element's centre.
  - y: `location.hash = "#/search"`; after the next `shelf:rendered`, `openKeyboard(#search-input)` (console on) or focus it.
  - start → `transport.toggle()`; select → `nowPlayingOpen() ? closeNowPlaying() : openNowPlaying()`; lb/rb → `transport.prev()` / `transport.next()`; lt/rt → move to `pageTarget(..., "up"/"down", innerHeight)`.
  - With the keyboard open, `keyboardButton(name)` gets x, y, start, lb, rb first; true means handled.
- seek → `transport.seek(transport.position + dir * settings.get("seekStep"))`; volume → `player.setVolume(clamp(player.volume + dir * 0.05, 0, 1))` then `syncVolume()`.
- scroll → `scrollBy` on the nearest scrollable ancestor of the current item (else `#view`), at `y * 1200` px per second of frame time (same for x).
- Moves with a grabbed slider along its axis adjust it; across its axis they let go and move.
- On `shelf:rendered`: let go of any grab; if `consoleOn()`, focus the remembered item for that `detail.key` (matched by its `href` or `data-*` id attributes, stored per key when it was activated), else the first item in `#view`.

- [ ] **Step 1: Write the failing checks** (driving the stub pad):
  - `press_turns_console_on`: `__press(A)` → class on.
  - `stick_moves_focus`: on Home, stick right → `document.activeElement` changes to the item to the right (compare rects).
  - `a_opens_album`: focus an album card, A → hash `#/album/…`; then B → back on Home with the same card focused.
  - `b_closes_layers`: open a track menu with X → `#menu-layer` visible; B → hidden and focus back on the row; Select → Now Playing open; B → closed.
  - `player_buttons`: Start toggles `player.playing` (check the play button's aria-label changes); RB → next song title; D-pad up → volume up 0.05 (from 0.5).
  - `grab_released_on_b`: on `#/mixer`, focus a `.vfader`, A → it has `.pad-grab`; stick up → its value rises; B → no `.pad-grab`, the value stays changed, and the page didn't go back.
  - `empty_page_b_goes_back`: `#/downloads` with none, B → previous page; stick moves don't throw (no console errors).
  - `swap_roles`: with `padMove: "dpad"`, D-pad right moves focus and stick right seeks.

- [ ] **Step 2: Run and see them fail** (console_check command). Expected: the new checks FAIL.

- [ ] **Step 3: Implement** gamepad.js and wire it in main.js (`nowPlayingOpen: () => !$("nowplaying").hidden`, `syncVolume` is main.js's existing function).

- [ ] **Step 4: Run and see them pass**, plus `node --test tests/js/`, `node --check` on all web JS, and `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q` (full server suite stays green). Mute/close test audio.

- [ ] **Step 5: Commit and push**
  `git commit -m "Controller: move by direction, A/B/X/Y, player buttons, sliders, page jumps (gamepad.js)"`, `git push`.

---

### Task 5: `osk.js`, the pop-up keyboard

**Files:**
- Create: `src/shelf/web/js/osk.js`
- Modify: `src/shelf/web/js/gamepad.js` (replace Task 4's guards with real imports)
- Modify: `src/shelf/web/style.css` (keyboard styles, under the console section)
- Modify: `src/shelf/web/sw.js` (add `js/osk.js`)
- Modify: `tests/browser/console_check.py`

**Interfaces:**
- Produces:
  - `openKeyboard(input: HTMLInputElement | HTMLTextAreaElement): void` — docks `#osk` at the bottom of the screen (field and results above stay visible), focuses its first letter key; the field itself is not focused (so no system keyboard).
  - `closeKeyboard(): void` — removes it, keeps the text, returns focus to the field's position (focus the field only if console mode is off).
  - `keyboardOpen(): boolean`, `keyboardRoot(): HTMLElement | null`.
  - `keyboardMove(dir): void` — moves between keys by row/column, wrapping at the edges.
  - `keyboardButton(name: string): boolean` — x backspace, y space, start Done, lb/rb text cursor left/right; true when handled.
- Layout: rows `1234567890`, `qwertyuiop`, `asdfghjkl`, `zxcvbnm`, then Space, ⌫, Clear, and Done (labelled "Search" when the field is `type=search`). Real `<button>`s with the existing button classes, bigger.
- Typing uses `setRangeText` at the field's caret and dispatches a bubbling `input` event, so the search page's live search runs. Done dispatches a bubbling `keydown` `Enter` on the field, then closes. Closes on `shelf:console` with `on: false`, and on `hashchange` to another page.

- [ ] **Step 1: Write the failing checks:**
  - `y_opens_search_keyboard`: Y → hash `#/search`, `#osk` visible, focus on a key.
  - `typing_searches`: type "tone" with moves + A presses (or by clicking the key buttons through `eval`) → `#search-input.value === "tone"` and a search result row shows "Tone".
  - `keyboard_buttons`: X removes the last letter, Y adds a space, LB then a letter inserts it before the last character.
  - `keyboard_wraps`: on `q`, D-pad left → `p` (D-pad moves while the keyboard is open).
  - `keyboard_closes_on_mouse`: keyboard open with text "ab", a CDP mouse click 300 ms later → `#osk` gone, console off, field still "ab".
  - `b_closes_keyboard_first`: keyboard open, B → keyboard closed, still on `#/search`.

- [ ] **Step 2: Run and see them fail.** Expected: new checks FAIL.

- [ ] **Step 3: Implement** osk.js and the gamepad.js hooks.

- [ ] **Step 4: Run and see them pass**, plus `node --test tests/js/` and `node --check` on web JS.

- [ ] **Step 5: Commit and push**
  `git commit -m "Console mode: pop-up keyboard for search and text fields (osk.js)"`, `git push`.

---

### Task 6: Android, the controller's player buttons

**Files:**
- Create: `android/app/src/main/java/app/shelf/ui/ControllerKeys.kt`
- Create: `android/app/src/test/java/app/shelf/ui/ControllerKeysTest.kt`
- Modify: `android/app/src/main/java/app/shelf/MainActivity.kt` (override `dispatchKeyEvent`)
- Modify: `android/app/src/main/java/app/shelf/ui/AppNav.kt` (collect the actions; apply `padFocus()` to track rows, album/playlist/artist cards and the mini-player's buttons)

**Interfaces:**
- Produces:
  - `enum class PadAction { TOGGLE, PREVIOUS, NEXT, NOW_PLAYING, SEARCH }`
  - `fun padAction(keyCode: Int): PadAction?` — `KEYCODE_BUTTON_START`→TOGGLE, `KEYCODE_BUTTON_L1`→PREVIOUS, `KEYCODE_BUTTON_R1`→NEXT, `KEYCODE_BUTTON_SELECT`→NOW_PLAYING, `KEYCODE_BUTTON_Y`→SEARCH; anything else null (D-pad, A, B stay Android's own).
  - `object ControllerKeys { val actions: SharedFlow<PadAction>; fun emit(a: PadAction): Boolean }` (a `MutableSharedFlow(extraBufferCapacity = 8)`).
  - `fun Modifier.padFocus(): Modifier` — a 2 dp outline in Shelf's accent colour while focused and `LocalInputModeManager.current.inputMode == InputMode.Keyboard`; nothing in touch mode.
- MainActivity: on `ACTION_DOWN` with `repeatCount == 0` and a non-null `padAction`, `ControllerKeys.emit(...)` and return true; `ACTION_UP` of those keys also returns true; everything else goes to `super`.
- AppNav: `LaunchedEffect(Unit) { ControllerKeys.actions.collect { … } }`: TOGGLE → `player?.toggle()`, PREVIOUS → `player?.previous()`, NEXT → `player?.next()`, NOW_PLAYING → toggle the existing `nowPlaying` state (only when something is playing), SEARCH → `nav.navigateTab(Routes.SEARCH)` (close Now Playing first).

- [ ] **Step 1: Write the failing test** `ControllerKeysTest`: each of the five key codes maps as above; `KEYCODE_DPAD_LEFT`, `KEYCODE_BUTTON_A`, `KEYCODE_BUTTON_B` → null.
- [ ] **Step 2: Run it and see it fail**
  Run: `cd android && JAVA_HOME=~/.local/share/android-build/jdk sh gradlew --no-daemon testDebugUnitTest --tests 'app.shelf.ui.ControllerKeysTest'`
  Expected: compile failure (`padAction` unresolved).
- [ ] **Step 3: Implement** ControllerKeys.kt, MainActivity, AppNav.
- [ ] **Step 4: Run the whole Android suite**
  Run: `cd android && JAVA_HOME=~/.local/share/android-build/jdk sh gradlew --no-daemon testDebugUnitTest assembleDebug`
  Expected: BUILD SUCCESSFUL, all tests pass.
- [ ] **Step 5: Commit and push**
  `git commit -m "Android: controller player buttons (Start, LB/RB, Select, Y) and a focus outline for D-pad use"`, `git push`.

---

### Task 7: Docs, notes and a full run

**Files:**
- Modify: `docs/FEATURES.md` (an "Unreleased: controller support and console mode" entry: what each button does, console mode rules, settings keys, files, tests)
- Modify: `packaging/release-notes.md` (an "Unreleased" section for users: plug in a controller, console mode, the keyboard, the Controller settings page, Android buttons; mention Steam/JoyToKey are fine to leave on)
- Modify: `README.md` only if it lists features per area (add one line)

- [ ] **Step 1: Write the docs** (plain words, like the existing notes; no version number: the owner picks it at release).
- [ ] **Step 2: Full run**
  Run: `node --test tests/js/`; `for f in src/shelf/web/js/*.js src/shelf/web/sw.js desktop/app/*.js; do node --check "$f"; done`; `UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest -q`; `… pytest -q -p no:cacheprovider tests/browser/console_check.py tests/browser/sealed_check.py -s`; the Android command from Task 6.
  Expected: everything passes.
- [ ] **Step 3: Commit and push**
  `git commit -m "Docs: controller support and console mode"`, `git push`.

---

## Round 2: from hands-on testing (2026-12-03)

Added after the owner tried console mode and a tester drove it with a simulated controller (report:
`.superpowers/sdd/console-ux-report.md`, screenshots in the session scratchpad). Spec additions:
"Additions after the first build" in the design. Calls made by Claude, told to the owner: the player
bar is off the focus path in console mode (its controls are on buttons; Now Playing has the rest);
every card and song row is one stop (A opens/plays, X menu); the rail is a zone entered only with Left.
Task 7 (docs) runs after these.

### Task 8: One stop per card, the rail as its own zone, the player bar off the path

**Files:** Modify `src/shelf/web/js/gamepad.js` (and `spatial.js` only if a pure helper is needed, with
node tests); Test `tests/browser/console_check.py` (extend the test library to a few albums so grids are
real: at least 6 albums by 3 artists, 4+ songs each).

**Interfaces:** Consumes Tasks 1–5. Produces in gamepad.js: `STOP` (a selector list of one-stop
containers) and the rule that inside a stop container nothing else is a candidate.

Decided:
- **One-stop containers** (console mode or pad in use): album cards, mix cards, playlist/artist/podcast
  cards, the Home hero, the search top result, recommended rows, and every song row (`.track-row`) on any
  page. The container (or its primary link) is the one candidate; inner links/buttons aren't. A =
  its primary action (open the album/playlist/artist; play the song for a song row, as a click on the row
  does now); X = its menu (the row's/card's existing menu; cards use the contextmenu path).
- **Player bar off the path** in console mode: nothing in `#player` is a candidate (the mouse still uses
  it). Down from the last row stays put.
- **Invisible items aren't candidates:** computed `opacity: 0` (on the element or an ancestor up to the
  layer), `visibility: hidden`, or zero size. (Fixes the sticky header's hidden Play button being the
  first focus.)
- **The rail is a zone:** from the page, only Left can enter the rail (and only from items at the left
  edge of the view: when no page item lies to the left); Up/Down/Right from the page never pick a rail
  item. In the rail, Up/Down move within it; Right returns to the item that was focused on the page
  before entering the rail (else the first page item).
- **First focus on a page:** the first visible item in reading order in `#view` (an album page's Play
  button, then Shuffle, then track 1).

Checks (console_check): `album_card_is_one_stop` (Down from a Home album card to the card below is one
press; Right one press to the next card); `song_row_is_one_stop`; `x_on_card_opens_menu_with_play`;
`player_bar_never_focused` (walk Down 40 times from Home's top: no focused element inside `#player`);
`hidden_items_skipped` (album page first focus is visible, has non-zero opacity, is the Play button);
`rail_only_by_left` (Down from album page's first item never lands in `.tabbar`; Left from a left-edge
card enters the rail; Right comes back to that card).

### Task 9: Navigation edges

**Files:** Modify `src/shelf/web/js/gamepad.js`, `src/shelf/web/js/spatial.js` (+ `tests/js/spatial.test.mjs`
for pure rules); Test `tests/browser/console_check.py`.

Decided:
- **Row ends:** Right at the end of a row with nothing to its right in that row stays put (no jump to the
  next row or "See all"); the same for Left at the start (unless the rail rule applies).
- **Uneven last row:** Down with no candidate overlapping the current column picks the nearest item in the
  next row below (the row whose top is the smallest distance below), not nothing.
  (`pickNext` gets this as a fallback; node test.)
- **LT/RT** jump among stop containers only (cards/rows), never links or sliders.
- **After a right-stick scroll**, if the focused item is outside the view, the next move starts from the
  stop nearest the middle of what's visible instead of jumping back.
- **Closing Now Playing** (Select or B) puts the focus back on what was focused before it opened.
- **B never leaves Shelf:** when there's no in-app page to go back to (opened straight on a page), B goes
  to Home instead of `history.back()`; on Home it does nothing.

Checks: `row_end_stays`, `uneven_last_row_reachable`, `page_jump_lands_on_cards`,
`scroll_then_move_from_view`, `now_playing_close_restores_focus`, `b_on_first_page_goes_home`.

### Task 10: Look: Now Playing sideways, a stronger ring, readable text, 720p, fewer heavy links

**Files:** Modify `src/shelf/web/style.css` (console section), `src/shelf/web/index.html` only if Now
Playing needs a wrapper, `src/shelf/web/js/main.js`/`views.js` only to mark heavy links; Test
`tests/browser/console_check.py`.

Decided:
- **Now Playing (console):** two columns: the cover left, sized to the window height minus margins
  (never cut); title, artists, seek bar, time, buttons on the right, vertically centred; no scrolling at
  1920×1080 or 1280×720. Lyrics/queue toggles stay reachable. The normal layout's Now Playing unchanged.
- **Focus ring (console):** 4 px cobalt plus a 2 px light outer ring (so it shows on white buttons and
  dark covers); `.pad-grab` keeps its doubled look, thicker.
- **Text:** in console mode no text smaller than ~20 px on screen at 1080p after zoom (rail labels,
  secondary lines, times).
- **720p:** the rail fits (smaller icons/labels or two-line spacing reduced at heights < 800 px); Home's
  first row isn't cut.
- **Heavy links hidden in console mode:** the Home stats link and the Playlists page's Import/new
  buttons, and any other link into the non-goal pages found on the console pages.

Checks: `now_playing_fits` at 1920×1080 and 1280×720 (cover, seek, play button rects all inside the
viewport; no scroll height overflow); `focus_ring_visible_on_white` (computed outline width ≥ 4 px);
`rail_fits_720`; `no_heavy_links_in_console` (no visible `a[href^="#/stats"]`, `#/requests`, `#/admin`,
`#/store` in console mode).

### Task 11: Console-style keyboard (caps on LT, symbols on RT)

**Files:** Modify `src/shelf/web/js/osk.js`, `src/shelf/web/style.css`; Test
`tests/browser/console_check.py`.

Decided (spec "Additions"): letters page = QWERTY rows only (q–p, a–l, z–m) plus Space, ⌫, Clear,
Done; **LT** toggles capitals (keys show the case; typing follows it; it stays on until toggled, like
caps lock); **RT** swaps to the symbols page (digits 1–0, then `. - ' & / : @ _ ! ?`) and back, keeping
focus on the same row/column where possible. The separate digit and punctuation rows on the letters
page go. X/Y/Start/LB/RB/B as before. The keyboard is shorter (target ≤ 40 % of a 1280×800 window).

Checks: update the existing keyboard checks (typing "ac/dc …" now uses RT for symbols);
`lt_types_capitals`; `rt_symbols_page`; `keyboard_height` (≤ 40 % of the window).
