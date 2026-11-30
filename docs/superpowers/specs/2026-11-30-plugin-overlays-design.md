# Plugin overlays (toolkit 1.1): design

## Why

The Flip Side plugin plays thunder, lightning and upside-down effects for an album or playlist. On
its own page, though, a playlist shows only its name, covers and song count, with no songs and no
Play or Shuffle, because plugins can't read a playlist's songs or press play. The owner wants the
effect to play **over Shelf's own album or playlist screen** and then fade away, leaving the real
page with its songs and buttons. Other plugins could use the same thing for any short full-screen
moment: a celebration when a playlist is finished, a reveal, a short animation.

## Goals

- A menu entry can answer with an **overlay**: one of the plugin's pages, shown over the whole app
  with a see-through background. It ends when the page says it's done, when the person closes it,
  or after a time limit.
- An overlay can be **clicked through**. Taps, clicks and scrolling go straight through it to
  Shelf's screen underneath, so the person can press Play or scroll the songs while it's still
  playing. Only its ✕ takes a tap.
- A menu entry can say which screen to **open** underneath (an album, playlist or artist), so the
  overlay fades away onto that screen.
- This works in the web app (and so the desktop app and Shelf Lite, which run it) and in the
  native Android app.
- Apps that don't know overlays yet still work: they open the page full-screen as they do now.
- The Flip Side moves to overlays.

## Non-goals and anti-goals

- No way for plugins to change or draw *inside* Shelf's screens: an overlay is a layer above them.
- No reading of playlist songs for plugins (turned down earlier: the real page underneath shows them).
- No buttons or taps inside an overlay. It's for looking at, not using, because every tap goes
  through it. Anything interactive belongs on the plugin's full page.
- An overlay must never trap anyone. There's always a way out (✕, Esc or Back), and it closes by
  itself after 30 seconds.
- Nothing about the overlay should slow or interrupt playback.

## Approaches considered

1. **An overlay field in menu answers, shown by each app (chosen).** Small for the server, and one
   component each in the web and Android apps. Old apps keep working through the `page` fallback.
2. **Have the plugin page navigate the app itself** (`parent.location.hash = …` from the page).
   Turned down: it works only in the web app, the effect can't sit over the real page, and it ties
   plugins to the web app's addresses.
3. **Read the songs in the plugin and copy the playlist screen.** Turned down: it's a lookalike
   that would drift from Shelf's real page and still couldn't press play.

## The toolkit (1.1)

`TOOLKIT = "1.1"`. Shelf's version goes to 2.1.0. Plugins written for 1.0 keep working.

A menu entry's answer may add:

- `"overlay": "<page>"`: one of the plugin's pages, with the same rules as `page` (no `..`; blank
  means index.html).
- `"open": {"album": id} | {"playlist": id} | {"artist": "name"}`: the screen to go to first. It's
  checked like a Card link, limited to those three kinds. Anything else is dropped.

How apps handle the answer:

- `message` and `songs` still work as before, and come first.
- With `open`, the app goes to that screen.
- With `overlay`, the app shows that page over everything and ignores `page`.
- Apps that know nothing of overlays use `page`. A plugin should send both, so everyone sees
  something.

`seams.action_answer` keeps `overlay` and `open`, after making them safe. The reference and guide
gain an **Overlays** section. That section says the overlay page:

- draws on a transparent `<html>`/`<body>`;
- ends itself with `parent.postMessage("shelf:overlay-done", "*")` (the same line works in every
  app);
- should finish within about 10 seconds;
- is closed by the app after 30 seconds no matter what.

## Web app

These parts apply to the web app, the desktop app and Shelf Lite.

The handler in `plugins.js` (`pluginMenuItems`):

- If `r.open` is set, it goes to that screen with the app's usual address for it.
- If `r.overlay` is set, it calls a new `showOverlay(pluginId, page)`. Otherwise it opens `r.page`
  as now.

`showOverlay`:

- **The layer:** a fixed, full-window `<iframe>` with a transparent background, `allow="autoplay"`
  and `referrerpolicy="same-origin"`, above everything (player bar and menus too). Only one at a
  time: a new overlay replaces an old one.
- **Clicking through:** the layer and its iframe have `pointer-events: none`, so every click,
  tap and scroll reaches the app underneath. The iframe never takes focus, so the app still hears
  Esc.
- **The ✕ button:** a small button in the top corner, with `pointer-events: auto`, closes it. So
  do Esc and going to another address. Pressing Play or scrolling doesn't close it.
- **Closing:** a message `"shelf:overlay-done"` whose `event.source` is that iframe's window closes
  it. Messages from anything else are ignored.
- **The time limit:** it closes after 30 seconds no matter what.
- **The fade:** closing fades the layer out over 400 ms, then removes it.
- **Sound:** the iframe is the same origin as the app, and the person has just tapped the menu, so
  browsers let the page play sound.

## Android (native app)

In `AppNav.kt` `runPluginAction`:

- **Opening:** `r.open` goes to the album, playlist or artist route.
- **The overlay:** `r.overlay` sets an `overlay` state, `(pluginId, page)`. It shows a full-screen
  `WebView` with a transparent background (`setBackgroundColor(TRANSPARENT)`), signed in the same
  way `WebPageScreen` is. Media doesn't need a tap (`mediaPlaybackRequiresUserGesture = false`).
- **Clicking through:** the WebView is *not* drawn inside Compose. Compose gives a touch only to
  the topmost thing under the finger, so an `AndroidView` overlay would swallow every tap even if
  the WebView refused it. Instead the overlay is a `FrameLayout` added to the activity's content
  view (`android.R.id.content`), above the `ComposeView`. Its WebView's `dispatchTouchEvent`
  returns `false`, and the layer isn't clickable, so the touch falls through to the app
  underneath. The ✕ is a small button inside that layer, and it's the only part that takes a tap.
- **Closing:** a JavaScript interface, `ShelfOverlay.done()`. A short script added when the page
  loads turns the page's `postMessage("shelf:overlay-done")` into that call (in a top-level WebView,
  `parent` is the page itself). The ✕ button, Back (a Compose `BackHandler` while it's showing),
  and the 30-second limit also close it. Closing fades the layer's alpha out, then removes it.
- **Older apps:** the `ApiModels` answer gains `overlay` and `open`, and older app versions simply
  ignore them.

## The Flip Side (plugin, 0.2.0)

`toolkit` stays `>=1.0, <2`. A 1.0 server drops the new fields and the plugin falls back to its
full page.

**The pages:**
- **Shared engine:** `pages/effects.js` holds the sound, bolts, flash, shake, spores and the logo
  title. Both pages use it.
- **The overlay:** `pages/overlay.html` is transparent. It plays the effect over the real screen,
  shows the logo-style title card for about 1.5 seconds, fades everything out, then posts
  `shelf:overlay-done`. Taps go through it to the real page; the app's ✕ ends it early.
  - **Storm:** the storm sky fades in over the page, lightning strikes, the screen shakes, there's a
    big flash, then the title card.
  - **Flip:** a dark layer flickers over the real page, so Shelf's own screen seems to flicker.
    Then the red upside-down world turns in, and the title card comes up the right way round.
  - **Storm then flip:** the storm, then the biggest strike drops you into the red world, then the
    title card.
  - **Reduced motion:** the title card fades in and out, with nothing else.
- **The full page:** `pages/index.html` stays the full page. It's the fallback for old apps, and
  it's where an effect is set for one item and the effects are previewed.

**The menu entries:**
- **Albums, "Play with the effect":** answers `{songs, overlay: "overlay.html", open: {album: id},
  page: "index.html"}`.
- **Playlists, "Play with the effect":** answers `{overlay: "overlay.html", open: {playlist: id},
  page: "index.html"}`. Its label now matches the album's; the person presses Play on the real
  page.
- **Albums and playlists, "Choose an effect…":** a new entry. It saves `now` and answers
  `{page: "index.html"}`, which shows the effect picker on the full page.

`/now` and `/effect` stay as they are. The overlay reads `/now` for the effect, the sounds setting
and the title.

## Testing

- **Server:** tests for `action_answer`:
  - keeps a good `overlay` and `open`;
  - drops `..` pages, unknown `open` kinds and wrong id types;
  - keeps `page` beside `overlay`;
  - TOOLKIT is 1.1.
- **Web:** the app's existing JS tests, where they exist, for:
  - the handler choosing the overlay over the page;
  - messages from other windows being ignored;
  - the overlay closing on done, on ✕, on Esc and after the time limit;
  - clicks going through: `document.elementFromPoint` in the middle of the window finds the app's
    own element, not the iframe, while the ✕ still finds the ✕.
- **Android:** a check by hand that a tap on Play and a scroll work while the overlay is showing.
- **Android:** builds, plus a check by hand on a phone or emulator.
- **Plugin:** the menu answers in its tests (overlay, open, page). The overlay page is checked in a
  headless browser inside a stand-in parent page that records the `done` message.

## Left to the builder

- Exact overlay z-order names and CSS, the ✕ styling, and the fade timing within 300–500 ms.
- Whether Android adds the done-script at document start (androidx.webkit) or after the page loads.
- Version strings for the Android app and FEATURES.md wording.
