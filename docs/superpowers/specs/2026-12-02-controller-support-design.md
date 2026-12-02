# Controller support and console mode (design)

## Why

The owner uses Shelf on an HTPC from bed and wants to drive it with a game controller instead of a
mouse and keyboard. The current layout is made for phones and desktops; with a controller in hand it
should switch to a **console mode**: the same app, simplified, with bigger targets, easy from across
the room. Typing a search needs a **pop-up keyboard** (owner's explicit ask).

Success: from bed, with only a controller, the owner can find music (browse or search), play it, and
control playback without reaching for the mouse, and the normal layout is untouched for mouse, touch
and keyboard users.

## Goals

- Works in every place the web app runs: the desktop player (Electron, Windows/Linux/Mac), browsers,
  Edge on Xbox, Shelf Lite (WebView). Standard controllers (Xbox, PlayStation, generic) through the
  Gamepad API's "standard" mapping.
- Console mode switches on by itself when the controller is used, and off when the mouse or keyboard
  is used.
- Move by direction (nearest item that way), not Tab order.
- A pop-up on-screen keyboard for text fields in console mode, search first.
- Native Android app: the controller's player buttons (owner's parity rule; see Android below).

## Non-goals

- No change to the normal layout. Everything in console mode hangs off one body class.
- No separate console screens (rejected approach 2 below).
- No remapping screen, no settings switch for console mode, no on-screen button hints.
- No console layout in the native Android app in this project (possible later, if the owner wants it on
  a TV box).
- Heavy pages aren't offered in console mode: Admin, the plugin store, Requests, Your listening/Wrapped,
  the full Settings, playlist editing, imports. (Console mode has its own small settings page and the
  Mixer instead, below.) They stay a mouse away.

## Anti-goals (a failure even if it works)

- A mouse/touch/keyboard user ever seeing console mode, or a controller left plugged in on a desktop
  flipping the layout by itself without being touched.
- Getting stuck: a place the controller can't leave (a menu it can't close, a page with nothing
  focusable, the keyboard it can't dismiss).
- Breaking the plugin seal to reach inside plugin pages.

## Approaches

1. **Same pages, dressed for the couch (chosen by the owner).** A `console` class on `<body>` makes the
   existing screens bigger and calmer, hides the extras, turns the existing tab bar into a short
   left rail and uses the full-screen Now Playing. Every fix and new feature reaches console mode for
   free. Limit: simplification is mostly hiding and resizing, not redesign.
2. Separate console screens (new home, album, artist, playlist, search, Now Playing on the same API).
   Free to lay out for the couch, but a second copy of the app to keep in step. Rejected.
3. (Earlier round) mapping the controller to keys or a mouse pointer with Steam Input / AntiMicroX /
   JoyToKey: nothing to build, but Tab-by-Tab or pointer driving is what the owner wants to avoid.

## Design

### Controller input: `src/shelf/web/js/gamepad.js`

- Started from main.js. Listens for `gamepadconnected` / `gamepaddisconnected`; polls
  `navigator.getGamepads()` on `requestAnimationFrame` only while a pad is connected and the page is
  visible (`document.visibilityState`). Browsers only report a pad after a button is pressed, which
  suits the anti-goal above.
- Button map (standard mapping; the same everywhere, since using the controller means console mode):

  (Console settings can swap the left stick and D-pad roles; the table is the default.)

  | Control | Does |
  |---|---|
  | Left stick | move the focus to the nearest item in that direction; holding repeats (first after ~400 ms, then ~120 ms) |
  | Right stick | scroll the scrollable area under the focus, speed by how far it's pushed |
  | D-pad left / right | seek back / forward 10 s |
  | D-pad up / down | volume up / down 5 % |
  | A | activate the focused item (click); on a text field, open the on-screen keyboard |
  | B | back: close the on-screen keyboard / open menu / dialog / overlay / Now Playing if one is open, else `history.back()`; on Home with nothing open, nothing |
  | X | the focused item's menu (its ⋯ button, or the context menu a right-click opens) |
  | Y | search: go to `#/search` and open the keyboard on its box |
  | Start (Menu) | play / pause |
  | Select (View) | open / close Now Playing |
  | LB / RB | previous / next song |
  | LT / RT | page up / page down: jump the focus about a screen up/down in the current list or grid |

  **Inside a menu, a dialog or the on-screen keyboard the D-pad moves the focus too** (there is nothing to
  seek there), as does the left stick. Holding a D-pad direction repeats there like the stick.
- Seek and volume go through the same `player` (Connect Controller) the keyboard shortcuts use, so
  with another device playing they act on that device.
- **Doubled input (my call):** Steam's desktop controller layout, AntiMicroX/JoyToKey, Android WebView
  (A as Enter/D-pad centre, B as system Back) and Edge on Xbox (controller as a pointer) can send a
  mouse click or key press for the same physical press the Gamepad API reports. Clicks and key presses
  arriving within ~150 ms of a controller press are treated as the controller's: they don't switch
  console mode off and aren't acted on a second time (A doesn't activate twice, B doesn't go back
  twice).
- Reuse what exists: B sends an Escape keydown to the open thing that already handles Escape
  (menus, overlay.js, Now Playing via main.js); `<dialog>`s are closed directly (a synthetic key
  doesn't fire their cancel), with the same effect as their cancel/close button.

### Moving the focus

- Only the top layer can take focus: the on-screen keyboard if open, else an open menu (menu.js
  layer), else an open `<dialog>`, else the full-screen Now Playing if open,
  else the page (rail, main view, player bar).
- Candidates: visible, enabled focusables in that layer (`a[href]`, `button`, `input`, `select`,
  `textarea`, `[tabindex]:not([tabindex="-1"])`, track rows, plugin `<iframe>`s as one item). Pick the
  one in the pressed direction with the smallest distance, off-axis distance weighted more. Nothing
  focused (or the focus is outside the layer) → the first item of the layer (main view's first item
  on a page). Moving brings the item into view (`scrollIntoView({block: "nearest"})`).
- After navigating to a new page, focus its first item, so A works straight away. Going back restores
  the focus to the item you opened, when it's still there.
- The outline: the existing `:focus-visible` ring, made a little thicker in console mode so it reads from
  across the room. If a browser doesn't show `:focus-visible` for script focus, mark the element so the
  same rule applies (`focus({focusVisible: true})` where supported).

### Console mode: `body.console`

- **On** when a controller button is pressed or a stick moves past the dead zone (~0.5). **Off** on a
  mouse click, a touch, or a non-modifier key from a physical keyboard. Mouse movement alone doesn't
  switch (a bumped mouse in bed shouldn't). Not remembered across reloads unless console settings' "Start in
  console mode" is on: by default the app starts normal and the first controller press switches it. Switching keeps the page you're on.
- Applies to the shell, all in CSS under `body.console` plus small JS hooks where needed:
  - **Rail:** the existing `.tabbar` (Home, Albums, Artists, Search, Playlists) becomes a vertical
    rail on the left, with Podcasts added (console only). The top bar, Your Library sidebar,
    resizers and the side Now Playing panel are hidden.
  - **Bigger:** text, covers, rows and buttons scale up (aim ~1.3–1.5×, readable from ~3 m on a
    1080p TV; Chromium's `zoom` on the app area is acceptable if it's the cleanest).
  - **Player bar:** keeps cover/title, previous/play/next, seek, volume, lyrics, sleep timer and
    devices, shuffle and repeat; hides DJ, Mixer, the side-panel and queue toggles, full screen
    (Queue stays reachable from Now Playing).
  - **Now Playing:** Select and the player bar's cover open the full-screen Now Playing (`#nowplaying`),
    never the side panel.
  - **Pages:** Home, Search, Albums, Artists, Playlists, Podcasts, album / artist / playlist / podcast
    pages, Lyrics and Queue as they are, bigger, with secondary buttons in track rows hidden (the menu
    on X still offers everything). Home keeps its cover rows; non-cover extras may be hidden.
  - **Heavy pages** (non-goals list) aren't linked in console mode. Reached anyway (an old link,
    the back stack), they show normally; no blocking.
- Plugin rows and panels show as they do now (bigger). **Plugin pages and panels are view-only from
  the controller (my call):** each sealed frame is one item the focus passes over; A does nothing
  inside it, and focus never enters the frame (no stuck controller, no toolkit change, the seal
  stays). Controller input for plugins could be a later toolkit message.
- **Plugin overlays are skipped (my call),** as they are for the mouse: they never take focus, the
  controller keeps working the app underneath (the owner's click-through rule), and they close on
  their own or with the mouse's ✕.
- **Wide screens only (my call):** console mode switches on only when the window is wider than 760 px
  (the phone breakpoint). Narrower (a phone with a controller), the controller still moves the
  focus and works the player, but the layout stays the phone one.

### Console settings (owner's ask) and the Mixer

- A small settings page for console mode, `#/console-settings`, at the bottom of the rail (gear icon,
  existing styles). Stored per device (localStorage, like Display's device-only settings). Options:
  - **Move with:** Left stick (D-pad seeks and changes volume) / D-pad (left stick seeks and changes
    volume). Swaps the two roles everywhere, including the keyboard and menus. Default: left stick.
  - **Start in console mode** when Shelf opens (off by default; when on, the app opens in console mode
    and still leaves it on a mouse click / touch / key).
  - **Seek step:** 10 s / 30 s (default 10 s). *(Builder may drop this one if it complicates things;
    the owner asked for "different options such as" the swap and the Mixer.)*
  - **Mixer:** a row that opens the existing Mixer page (`#/mixer`), so the EQ, balance and crossfade
    can be set from bed.
- **Sliders with the controller** (needed by the Mixer, also the seek/volume bars): a focused slider is
  passed over by the move control like any item. **A grabs it:** then the move control along its axis
  changes its value (vertical faders up/down, horizontal sliders left/right) and the outline shows it's
  grabbed (existing focus ring, a second ring or thicker; no new look); A or B lets go. Nothing traps:
  B always lets go.

### On-screen keyboard: `src/shelf/web/js/osk.js`

- In console mode, A on a text field (or Y) opens it docked at the bottom of the screen, leaving the
  field and the results above it visible. Search results update as you type (it types into the field
  and fires `input` events, so the search page's existing live search works).
- Keys: a–z in QWERTY rows, a row of 0–9, and space, backspace, clear, and Done (Search on a search
  field). Big keys, same look as the app (no new visual language: existing button styles, bigger).
- Controller on the keyboard: D-pad or left stick move between keys (wrapping at the edges), A types,
  X backspace, Y space, Start = Done/Search (runs what Enter would), B closes it keeping the text,
  LB/RB move the text cursor. Holding a direction repeats.
- Closes on Done, B, or switching out of console mode (then the system keyboard / real keyboard
  takes over as usual).
- Used for any text field reached in console mode, but search is the one that must be good.

### Android (native app)

- Compose already moves focus with a D-pad and system Back is B; that stays as is (Android's D-pad
  focus isn't replaced by volume/seek: Compose relies on it to move).
- (The console settings page is web-only, part of console mode.)
- Add the player buttons in new key handling in `MainActivity` (it has none today): Start play/pause, L1/R1 previous/next,
  Select Now Playing, Y search. Make sure the focused item shows a visible highlight in the screens a
  controller reaches (only when a controller/D-pad is used; no change for touch).
- Shelf Lite and Edge on Xbox are **best effort, untested (my call)**: they get the web code and the
  doubled-input rule; no Lite-specific native work. Must-pass targets: the desktop player on Windows
  (the owner's HTPC), Linux and Mac, and desktop browsers. (The owner uses the native app, not Lite.)

### Testing

- Headless Chromium checks (tests/browser/) with a stubbed `navigator.getGamepads`: console mode on/off
  rules, directional moves on a real page, B closing a menu/dialog/Now Playing, the keyboard typing a
  search that shows results, nothing focusable never traps. Mute/close test audio.
- Unit tests for the pure parts (nearest-item choice, repeat timing, key map) where they can run
  without a browser.
- Android: unit tests for the key mapping; a Redmi check with a controller if one can be connected.

## Left to the builder

Exact weights for the nearest-item choice, repeat and scroll speeds, the dead zone, the console scale
factor and spacing, which Home extras to hide, how the rail draws (existing tab bar styles, bigger),
and how page up/down picks its target.

## Additions after the first build (owner, 2026-12-03)

- **Now Playing fits the TV.** At 1.35× the full-screen Now Playing ran off the screen (cover cut at
  the top, play button at the bottom). In console mode it's laid out sideways: the cover on the left,
  as tall as the screen allows; title, artists, seek bar and buttons beside it on the right; nothing
  scrolls. The normal layout's Now Playing is unchanged.
- **A console-style keyboard.** As on Xbox/PlayStation: letters in QWERTY rows; **LT** toggles capitals
  (the letter keys show the case); **RT** swaps the letter page for a symbols page (digits and the
  punctuation `. - ' & / : @ _ ! ?`) and back; X backspace, Y space, Start done, LB/RB move the
  cursor, B closes (as before). The separate digit and punctuation rows go, so the keyboard takes much
  less of the screen.

