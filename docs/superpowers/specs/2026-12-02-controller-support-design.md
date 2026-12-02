# Controller support (design, short)

## Why

The owner uses Shelf on an HTPC from bed and wants to drive it with a game controller instead of a
mouse and keyboard. **No UI changes**: the screens stay exactly as they are; the controller moves the
focus outline Shelf already draws for the keyboard (`:focus-visible`, the cobalt ring in style.css).

## Goals

- Every screen of the web app (so the desktop player, any browser, Edge on Xbox) works from a
  standard controller (Xbox / PlayStation / generic, the browser's "standard" mapping).
- Move between things by direction, not Tab order: the nearest focusable item that way.
- Player buttons work from anywhere without moving the focus.
- The native Android app gets the same player buttons (owner's parity rule).

## Non-goals and anti-goals

- No new layout, TV mode, bigger tiles, on-screen hints or settings switch. (Anti-goal: anything a
  mouse or touch user would notice.)
- No on-screen keyboard of our own: typing (search, forms) uses the system's (Steam's, Windows'
  touch keyboard, Android's).
- No remapping screen.

## Approaches

1. **Built into the web app with the Gamepad API (chosen by the owner).** One module reads the
   controller and moves focus spatially; the desktop player, browsers and Shelf Lite share it.
2. Map the controller to keys outside Shelf (Steam Input, AntiMicroX, JoyToKey). Nothing to build, but
   only Tab moves focus, one item at a time: painful on a grid of albums.
3. Controller as mouse pointer (same tools). Works anywhere, fiddly: what the owner wants to avoid.

## Design

**Web: `src/shelf/web/js/gamepad.js`, started from main.js.**
- Listens for `gamepadconnected`; polls `navigator.getGamepads()` on `requestAnimationFrame` only
  while a pad is connected and the page is visible. Does nothing until a button or stick is used.
- Buttons (standard mapping):
  | Button | Does |
  |---|---|
  | D-pad / left stick | move focus to the nearest focusable item in that direction; holding repeats (first after ~400 ms, then ~120 ms) |
  | A | activate the focused item (click; on a text field, focus it so the system keyboard can type) |
  | B | back: close the open menu / dialog / overlay / Now Playing if one is open, else `history.back()` |
  | X | the focused item's menu (as a right-click / its ⋯ button) |
  | Y | search (same as `/`) |
  | Start | play / pause |
  | LB / RB | previous / next song |
  | LT / RT | seek back / forward 10 s |
  | Right stick | scroll the page under the focus |
  | Select (View) | open / close Now Playing |
- **Where focus can go:** only the top layer: an open menu, else an open `<dialog>`, else an open
  overlay, else Now Playing if open, else the page (sidebar, main view, player bar).
- **Spatial move:** candidates are visible, enabled focusables (`a[href]`, `button`, `input`,
  `select`, `textarea`, `[tabindex]:not([tabindex="-1"])`, track rows) in that layer; pick the one in
  the pressed direction with the smallest distance, weighting off-axis distance more heavily. Nothing
  focused yet → the first item of the main view. Moving brings the item into view
  (`scrollIntoView({block: "nearest"})`). On a range input, left/right change its value instead.
- **The outline must show** for controller moves: focus the same way the keyboard does, so the
  existing `:focus-visible` ring appears (if a browser won't show it for script focus, mark the
  element in a way the existing rule already covers; no new look).
- Reuse what exists: B sends Escape where the open thing already handles it (menus, overlays, Now
  Playing), closes `<dialog>`s directly; player buttons call the same `transport` the keyboard uses.
- Plugin frames (sealed, cross-origin) can't be reached inside; focus treats a frame as one item.

**Android (native app).** Compose already moves focus with a D-pad and system Back is B. Add the
player buttons in the activity's key handling: Start / `KEYCODE_BUTTON_START` play/pause, L1/R1
previous/next, L2/R2 seek 10 s, Y search, Select Now Playing. Make sure focused items show a
highlight where Compose's default doesn't (only where a controller is used: no change for touch).

## Left to the builder

Exact weights for picking the nearest item, repeat timings, stick dead zone (~0.5), how tests fake a
gamepad (a stub `navigator.getGamepads` in a headless browser check), and which Compose screens need a
focus highlight.
