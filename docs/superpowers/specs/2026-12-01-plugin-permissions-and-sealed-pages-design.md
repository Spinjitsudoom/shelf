# Plugin permissions, graceful upgrades, sealed pages, slots and the page bridge (toolkit 1.4)

Date: 2026-12-01. Status: design, waiting for the owner's approval.

## Why

The owner wants the plugin toolkit to fit almost any plugin idea, including ones nobody has
thought of yet. The approach is to stop adding one hook per idea, and add a few general building
blocks that combine. This design covers the first two:

1. **Permissions and graceful upgrades.** A plugin says up front what it needs. A plugin written
   for a newer Shelf still works on an older one, minus the parts that one can't do.
2. **Slots and the page bridge.** A plugin page can show up in more places in the app. Pages get a
   small `shelf` object to play, queue, follow what's playing, open screens and keep data.

The owner also chose to **lock pages down**: "I don't want anyone maliciously inserting code that
can cause harm."

### What's wrong today

- Plugin pages (`/plugins/<id>/<page>`) are served from Shelf's own address and run with the
  person's sign-in (the `shelf_session` cookie). A page can call any `/api/...` address the person
  can, and for an admin that includes managing users. The store review (`shelf.plugins.check`)
  only looks at Python, so nothing checks pages.
- If a plugin uses an event or hook this Shelf doesn't know (for example `plugin.on("x")`), the
  call raises and the whole plugin fails to load. It should only lose that one part.
- Plugin pages appear in only two places: as a full page, and as an overlay.

## Goals

- **Sealed pages.** Every plugin page (full pages, overlays and the new slots) runs in a sandboxed
  frame that can't use the person's sign-in. It reaches Shelf only through the bridge.
- **Existing pages keep working.** The Flip Side calls its own `/api/plugins/flip-side/...`
  addresses with `fetch`, and must keep working without changes.
- **Permissions.** Declared in `plugin.toml`, shown before anyone turns a plugin on, and enforced
  in Python (`ctx`) and in the bridge.
- **Graceful upgrades.** Hooks, events, answer keys, permissions and bridge calls that a Shelf
  doesn't know are skipped. They don't break the plugin.
- **Slots.** A panel on album, playlist and artist pages, a panel in Now Playing, and an entry in
  the sidebar.
- **Android parity, done cheaply.** The bridge is written once in JavaScript and served by the
  server. The native app hosts it in a WebView and supplies a handful of native calls.

## Non-goals

These are for later steps:

- the background ambient layer and the theme and ambient work (step 4);
- library writes, such as tags and imports (step 5);
- contribution points (step 6);
- signed links that outside services can call (step 7).

This design only reserves the permission names those steps will use.

**Plugin themes' `theme.css`** isn't a page, but it's injected straight into the app, so it falls
under "locked down" too (my call, from the builder check). CSS can't run code, but `url()` and
`@import` can fetch from outside and leak what's on screen. In this design, the server filters
`theme.css` before serving it:

- it drops `@import`;
- it drops any `url()` that isn't `data:` or a file in the plugin's own folder;
- it drops `expression(` and `-moz-binding`, for old engines.

`check` fails a theme that relies on them. The rest of themes stays with the theme step.

Also not in this design:

- **Sandboxing plugin Python.** It can't be done properly inside one Python process. Server-side
  code stays protected by store review, made stronger by `check` (below).
- **A separate address for plugin pages.** Shelf runs on one address (Tailscale, the person's own
  https), so this was ruled out.

## Anti-goals

Any of these would make this a failure even if it technically works:

- A sealed page that can still get the person's session some other way: cookies, a token in a
  URL that outlives its use, or reaching `parent`'s DOM.
- A bridge that becomes a back door to the whole API. It forwards only to the plugin's own routes
  and the listed calls, and nothing else.
- Old plugins breaking, or prompting everyone again, just because 1.4 arrived.
- Behaviour that differs between web and Android, apart from things a platform truly can't do.

## Constraints

- Web, desktop (Electron) and Shelf Lite all run the same web app. The native Android app
  (`app.shelf`, Kotlin) is separate. Every change ships on both, in the same piece of work.
- The session cookie is `httponly`, `samesite=lax`. A sandboxed frame without `allow-same-origin`
  has an opaque origin, so its own requests (scripts, css and images from its folder) won't carry
  the cookie. Page files therefore need their own access: signed links (below).
- The toolkit only adds things in 1.x. This becomes **toolkit 1.4**. The Shelf version number is
  decided at release; the owner has corrected that before, so don't assume a minor bump.
- Classic code only, no AI.

## Approaches considered

1. **Sealed frames plus a postMessage bridge (chosen).** Pages run in
   `<iframe sandbox="allow-scripts ...">` without `allow-same-origin`. Their files come through
   short-lived signed links. Everything else goes through the bridge, which checks permissions and
   forwards only to the plugin's own routes. This works the same in browsers, Electron, Shelf Lite
   and an Android WebView.
2. **A separate address for plugin pages** (another hostname or port). This is the textbook
   answer, but it breaks Shelf's one-address setups (Tailscale Funnel, own https). Ruled out.
3. **Same address, with suspect requests blocked** (by Referer, Sec-Fetch headers or CSP). A page
   on the same address can reach `parent.document` and call the app's own code, so blocking can't
   truly contain it. Ruled out.

The owner picked **locked down**, and approach 1 is the only one that delivers it on this setup.

---

## Part A: permissions and graceful upgrades

### Permissions in plugin.toml

```toml
permissions = ["history", "network", "playback"]
```

| Name | What it allows | What people see |
|---|---|---|
| `history` | `ctx.library.plays`, `ctx.library.likes`, `ctx.library.playlists` / `playlist_for`; bridge `history` calls | "See what you've played and liked, and your playlists" |
| `my_music` | `ctx.actions.make_playlist`, `add_to_playlist`, `like`; the same through the bridge | "Make and change your playlists and likes" |
| `playback` | Bridge `play`, `queue`, `pause`, `resume`, `next`, `previous`, `seek` | "Control what's playing" |
| `overlay` | `ctx.actions.overlay`, `{"overlay": …}` answers (menu, `screen_opened`) | "Show effects over the app" |
| `network` | `ctx.http`, and pages reaching the internet | "Talk to services on the internet" |

Always allowed, with no permission:

- reading the library's songs, albums and artists, and search;
- the plugin's own storage and files;
- `ctx.actions.message`;
- its own routes;
- following what's playing through the bridge. A page someone is looking at is already part of
  what they're doing.

**Reserved names:** `edit_library`, `import` and `outside_links` (later steps). A Shelf that doesn't
know a permission name ignores it.

**Plugins with no `permissions` key** were made before 1.4. They get exactly what 1.3 allowed,
which is every permission above. They're labelled "Made before permissions: it can do everything
plugins could before Shelf 1.4." This keeps the Flip Side and the store plugins working with no
new prompts.

### Approving

- **Personal parts.** Whenever a plugin gets turned on for someone, they see its permission list
  and confirm first. That covers three places:
  - the switch in Settings → Plugins (web);
  - the native switch in Android's settings (`SettingsScreen.kt`, `setMyPlugin`), which gets its
    own native dialog;
  - the store's Install button, which already turns the plugin on for the person installing it.
    The install dialog is where they confirm.

  Shelf records what they approved (person, plugin, list). The turn-on and install endpoints take
  the approved list, and refuse when it doesn't cover what the plugin declares.
- **Server parts.** The admin approves when installing or turning on server parts. **The admin's
  approval never covers another person's data** (my call, from the builder check). Plugins with
  server parts show their pages to everyone, so someone can open a page of a plugin they never
  turned on. For that person, the bridge refuses `history`, `my_music` and `playback` calls until
  they approve. The host shows a bar above the page: "<Plugin> wants to: … [Allow]". Always-allowed
  calls work without approval.
- **An update that asks for more** (my call). The plugin keeps running for that person with what
  they already approved, so calls needing the new permission are refused. Settings → Plugins
  shows "<Plugin> wants to: …" with Allow. The admin sees the same for server parts. Nothing is
  silently granted.
- **The store page** lists permissions too, next to "It uses:". The admin's install dialog stops
  saying "with the same access as Shelf itself" for pages; Python still runs on the server, and
  the dialog says that plainly.

### Enforcement

- **Python side.** `Context` gets the approved set. Each guarded call checks it and raises
  `PermissionError("<plugin> needs the \"network\" permission: add it to plugin.toml")`. A raised
  `PermissionError` inside a hook is logged like any other failure.
- **Answers.** An answer needing a permission the plugin lacks (an `{"overlay"}` answer without
  `overlay`) is dropped and logged.
- **Bridge side.** The host refuses guarded calls the same way: the promise is rejected with the
  same message.
- **Store review.** `shelf.plugins.check` fails a plugin when Python uses `urllib.request`,
  `http.client`, `socket` or similar without declaring `network`. It notes (for the reviewer) any
  use of `sqlite3`, or opening paths outside the plugin's folder. Python can't be sealed, so this
  is a review aid, and the design says so plainly in the guide.

### Graceful upgrades

- **Unknown events and hooks.**
  - `plugin.on("some.future.event")` on Shelf 1.4+ logs "needs a newer Shelf: some.future.event"
    once, and adds nothing. It no longer raises.
  - `Plugin.__getattr__` turns unknown hook decorators (`plugin.future_hook(...)`) into no-ops that
    log the same way.
  - Typos are caught by `shelf.plugins.check`, which knows the latest names and fails on unknown
    ones, and by the live-reload log in developer mode.
- **Feature checks.**
  - `shelf.plugins.supports("panel")` checks for a name.
  - `shelf.plugins.toolkit_at_least("1.4")` checks the version.
  - `ctx.toolkit` holds the version string.
- **Answers.** Unknown keys in any answer are ignored. This is already mostly true; make it a
  stated rule and test it.
- **Bridge.**
  - `shelf.version` holds the toolkit version.
  - `shelf.can("queue")` checks a call.
  - An unknown call rejects with "not in this Shelf".
- **Store.** The store page shows "Needs Shelf X or newer", worked out from the lower bound of the
  plugin's `toolkit` range.
- **Guide.** The guide recommends `toolkit = ">=1.0, <2"` together with feature checks, over
  raising the lower bound.

Older Shelf servers (1.3 and before) still refuse unknown names; that can't be changed after the
fact. The guide says so: if you need 1.3 servers, raise your lower bound or guard with `hasattr`.

---

## Part B: sealed pages, slots and the page bridge

### Sealed frames

- **The frame.** Every plugin page is shown in `<iframe sandbox="allow-scripts" allow="autoplay">`.
  Leaving out `allow-same-origin` gives it an opaque origin, so it can't touch cookies, `parent`
  or the app's storage. This covers full pages, overlays, panels and sidebar pages.
  - No `allow-popups` (my call): a popup could carry data out, and one that escaped the sandbox
    would load the page unsealed. No `allow-top-navigation` either.
  - Outside links go through `shelf.openLink(url)`. The host asks "Open example.com?" and opens
    it in the browser.
- **Sealed even outside a frame** (my call). Every page response also carries
  `Content-Security-Policy: sandbox allow-scripts`, so a signed page stays sealed however it's
  loaded: an old app, or a link pasted into a tab.
  - The cost: Android apps from before 1.4 load plugin pages sealed but with no bridge host. Pages
    that call their own routes, like the Flip Side's, stop working there until the app updates.
  - The Android update ships in the same release, so that window is short. Safety wins.
- **A page sending its own frame to another address.** CSP can't stop this on the web; Android
  can, by refusing it in `shouldOverrideUrlLoading`. It's the one way a deliberately bad page
  could still send something out. The defences:
  - The host notices a frame that loaded a document without the bridge handshake. It removes the
    frame and logs "left Shelf" against the plugin for the admin.
  - `check` fails pages that assign to `location`, or have `<a target>` or `<form action>`
    pointing outside.
  - Store review.

  The `network` permission's description says it honestly: "Talk to services on the internet,
  from its pages and from its code on the server. Server code is checked when it's reviewed for
  the store."
- **Signed links.** The frame's `src` is `/plugins/<id>/~<sig>/<path>`. `sig` is an HMAC over
  (person, plugin, expiry) with a server secret, and expiry is about 1 hour (my call).
  - The plugin-page endpoint accepts either the cookie (old address form, which now just
    redirects to a signed one) or a valid `sig`.
  - Relative links inside the page (`style.css`, `pic.png`) resolve under the same signed prefix,
    so they load without the cookie.
  - The signature only opens the plugin's own `pages/` folder. It isn't a session.
- **The bridge script.** HTML responses from `pages/` get one `<script>` at the start of `<head>`:
  the bridge's page side, `shelf.js`. Nothing else in the page changes.
- **Content Security Policy.** Each page response carries one.
  - Without `network`: `connect-src` is limited to nothing outside the bridge, and images, media
    and fonts come only from its own signed prefix, `data:` and `blob:`.
  - With `network`: https is allowed for those too.
  - Exact directives are for the builder to settle by testing in Chromium and the Android WebView
    (opaque-origin `'self'` behaves differently across engines).
- **Storage inside the frame.** `localStorage` throws in an opaque origin. The page side catches
  that and points people to `shelf.store` (below) in the guide and the console message.

### Old pages keep working

The page side of `shelf.js` patches `window.fetch`. A request for `/api/plugins/<own id>/...`
(relative or absolute) is sent through the bridge, and the page gets back a real `Response` with
the status, headers and body. `credentials` is ignored.

Anything else under `/api/` rejects with an explanation. `parent.postMessage("shelf:overlay-done")`
already works across origins, and keeps working.

The Flip Side's `index.html` and `overlay.html` must work unchanged. That's a test.

### The bridge

The **page side** is `window.shelf`, from `shelf.js`. Every call returns a promise.

```js
shelf.version                       // "1.4"
shelf.can("queue")                  // true / false
shelf.context                       // { slot, kind, item, user: { name }, theme: { dark, colors } }

// its own routes (same as fetch("/api/plugins/<id>/…"), but shorter)
await shelf.call("GET", "/now")
await shelf.call("POST", "/effect", { name: "rain" })

// its own storage for this person (same store as ctx.store), and the shared one (ctx.shared_store)
await shelf.store.get("key", fallback);  await shelf.store.set("key", value)
await shelf.shared.get("key", fallback)  // pages read the shared store; writes stay in Python

// what's playing, always allowed
await shelf.nowPlaying()            // { song, playing, position, from: {album|playlist|artist}|null, device }
shelf.on("song", fn)                // a new song
shelf.on("state", fn)               // play/pause/seek
shelf.on("theme", fn)               // the app's colours changed

// needs "playback"
await shelf.play(songIds, { start: 0, shuffle: false })
await shelf.queue(songIds, { next: true })
await shelf.pause(); shelf.resume(); shelf.next(); shelf.previous(); shelf.seek(seconds)

// needs "history"
await shelf.history.plays({ since, limit }); await shelf.history.likes()

// needs "my_music"
await shelf.like(songId); await shelf.addToPlaylist(playlistId, songIds)

// the app around it, always allowed
shelf.open({ album: 3 } | { playlist: 7 } | { artist: "Kate Bush" } | { page: "other.html" })
shelf.openLink("https://…")         // asks the person first, then opens it in the browser
shelf.message("Saved")             // a toast, like ctx.actions.message
shelf.close()                       // overlays and panels: done (same as "shelf:overlay-done")
shelf.cover({ album: 3 })           // a cover for <img>: resolves to a URL the page can use
shelf.resize(px)                    // panels; called automatically from a ResizeObserver on <body>
```

The **host side** is one module, `js/bridge.js`. It is used by the web app and served by the
server for Android:

- It matches every message to its frame (`e.source === frame.contentWindow`). Each frame gets a
  random channel id, and messages without it are ignored.
- It checks the call against the approved permissions, which come from the server with the
  frame's signed link.
- It forwards `call` only to `/api/plugins/<that plugin's id>/...`, with the cookie, and forwards
  `store` to a small new set of addresses: `GET/PUT /api/plugin-store/<id>/<key>`, personal or
  shared, the shared one read-only.
- It hands playback, `open`, `message` and `cover` to an **adapter**:
  - the web adapter maps them to `Player` (`playList`, `addToQueue`, `playNext`, `pause`, …), the
    router (`location.hash`) and `toast`;
  - the Android adapter maps them to a `ShelfHost` JavaScript interface in Kotlin.
- When the playing device is another one (Connect), playback calls go through Connect the way the
  app's own buttons do.
- It limits rates: 20 calls a second per frame, and `play` at most once a second (my calls). That
  way a stuck page can't flood the server or the player.

**Covers.** `shelf.cover` returns a short-lived signed cover link, like the page links. The
builder can instead hand over image data for the page to make its own `blob:` link, if signed
cover links turn out awkward. The page must never get the cookie.

### Slots

There are three places, each just a sealed frame plus the bridge:

```python
@plugin.panel(on="album", title="Liner notes")     # on: album, playlist, artist, now_playing
def notes(ctx, item):
    return {"page": "notes.html"}                   # or None: no panel here

plugin.sidebar("Flip Side", page="index.html")      # an entry in the app's sidebar / places list
```

**Panels.**

- Where they show:
  - on album, playlist and artist pages, below the header and above the song list;
  - in Now Playing, below the controls, as a scrolling section.
- How Shelf asks:
  - It asks when the page opens, in the same round trip as `screen_opened`.
    `POST /api/plugin-screens/{on}` answers `{"overlay"?, "plugin"?, "panels": [{"plugin",
    "title", "page", "src"}]}`, where `src` is the signed link. Older apps ignore `panels`.
  - `GET /api/plugin-screens` lists a kind when either hook is there.
  - For `now_playing`, Shelf asks once when Now Playing opens. The page follows songs through
    `shelf.on("song")`, and hides itself with `shelf.resize(0)` if it has nothing to show.
- Size and limits (my calls):
  - They start 160 px tall and grow with the page, up to 60% of the screen height.
  - Each has a small header with the plugin's name and a "Hide on albums" entry (or playlists,
    artists, Now Playing). It hides that plugin's panel on every page of that kind for that person,
    is kept on the server so it's the same on every device, and is undone in Settings → Plugins.
    *(My call.)*
  - At most 3 panels per screen, in plugin-name order.
  - Frames load only when scrolled into view.
- Failures: a panel whose page fails to load, or that never calls the bridge, still shows (it's
  just a page). A hook that times out or raises means no panel.

**Sidebar entries.**

- Each one opens the full page view, which is now sealed.
- `GET /api/plugin-sidebar` lists them for this person.
- Web: in the sidebar under the library entries.
- Android: wherever the app lists places, such as the library tabs or the drawer. Placement is
  the builder's call, kept consistent with the app.

**Full pages and overlays** now use the same sealed frame and bridge. On Android, `PluginOverlay`
and `WebPageScreen`'s plugin-page use load the server-hosted frame page (below) instead of their
own wrapper HTML.

### Android

- The server serves `/plugin-frame.html?plugin=<id>&page=<path>&slot=<kind>&ctx=<json>`. It's a
  tiny page holding the sealed `<iframe>` and the host-side `bridge.js`, with the Android adapter
  chosen when `window.ShelfHost` exists.
- Kotlin adds one `ShelfHost` JavaScript interface:
  - `play(json)`, `queue(json)`, `control(name, arg)`, `open(json)`, `message(text)`, `close()`;
  - `nowPlaying()` for a snapshot;
  - `resize(px)` for panels.
  - Kotlin sends the frame `song`, `state` and `theme` events through
    `evaluateJavascript("shelfHost.emit(...)")`.
- Places it's used:
  - panels on album, playlist and artist screens and in Now Playing: an `AndroidView` WebView,
    lazily created and sized from `resize`;
  - the sidebar entry;
  - the full page (replacing `WebPageScreen` for plugin pages);
  - the overlay (`OverlayLayer` loads `plugin-frame.html` and stays touch-through).
- Permissions UI: the native app has its own turn-on switch (`SettingsScreen.kt`, `setMyPlugin`),
  so it gets a native approval dialog, a native "wants to: … Allow" row for updates, and a way to
  show hidden panel kinds again. The store opens in a WebView, so its install dialog comes from
  the web app.

## What the server gains

- `manifest.py`: `permissions` (a list of strings; unknown names kept but unused, with a warning
  from `check`), and a `legacy` flag when the key is absent.
- `state.py`: approved permissions per (plugin, person), with person 0 for server parts.
- `context.py`: the approved set, guarded calls, and `ctx.toolkit`.
- `__init__.py`: `panel`, `sidebar`, `supports`, `toolkit_at_least`, lenient unknown events and
  hooks, and `TOOLKIT = "1.4"`.
- `app.py`:
  - signed page links, and the bridge script injected into page HTML;
  - CSP headers;
  - `/plugin-frame.html`;
  - `/api/plugin-store/...`, `/api/plugin-sidebar` and panels in `/api/plugin-screens`;
  - hidden panel kinds per person (a small table, plus an endpoint to hide and show);
  - the `theme.css` filter;
  - approval endpoints (`POST /api/plugins/{id}/approve` with the list);
  - the old unsigned page address redirecting to a signed one.
- `check.py`: network use without `network` fails the check, unknown hook, event or permission
  names fail it, and the new notes.
- `reference.py` regenerated, `testing.py` fakes (`fake_context(permissions=…)`, a
  `FakeBridge`-style helper is the builder's call), and the guide gets new sections: Permissions,
  Sealed pages and the bridge, Panels and the sidebar, Working on older Shelf servers.

## Testing

- **Server (pytest):**
  - signature valid, expired, wrong person and wrong plugin;
  - a page can't be fetched without a cookie or signature;
  - bridge-script injection;
  - CSP with and without `network`;
  - permission checks on every guarded `ctx` call;
  - unknown events and hooks skipped and logged;
  - `check` failures;
  - panels in the screens answer;
  - approve endpoints, and an update asking for more;
  - legacy plugins keep everything;
  - store endpoints, personal and shared, with the shared one read-only from pages;
  - the reference regenerated.
- **Headless Chromium** (`--mute-audio`): a sealed test page can't read `parent.document`,
  `document.cookie` or `/api/me`; its own `fetch("/api/plugins/<id>/x")` works; `shelf.play`
  without `playback` is refused, and with it plays (muted). The Flip Side pages load and run
  unchanged.
- **Android unit tests:** the `ShelfHost` message parsing, the panel answer models and the
  sidebar API.
- **Redmi checks,** batched for the owner: a panel on an album, the Now Playing panel, the
  sidebar entry, the Flip Side overlay still touch-through, and `shelf.play` from a page.

## Left to the builder (decided while building)

- **Exact CSP directives.** Every file under a signed link is served with:

  ```
  sandbox allow-scripts; default-src 'none';
  script-src <o>/js/shelf-page.js <o>/plugins/<id>/ 'unsafe-inline';
  style-src <o>/plugins/<id>/ 'unsafe-inline';
  img-src <o>/plugins/<id>/ <o>/api/plugin-covers/ data: blob: [https:];
  media-src <o>/plugins/<id>/ <o>/api/plugin-covers/ data: blob: [https:];
  font-src <o>/plugins/<id>/ data: [https:];
  connect-src 'none'            (with network: connect-src https:)
  ```

  - `<o>` is the request's own scheme and Host, checked so a Host header can't add anything.
    `'self'` isn't used: in a sandboxed (opaque-origin) document it doesn't mean the server in
    every engine. The `[https:]` parts are there only with `network`.
  - An http `<o>` is also listed as https at the same host and port. Behind an https proxy that
    Shelf wasn't told to trust (`FORWARDED_ALLOW_IPS`), the request looks like http while the
    browser is on https, and Chromium doesn't let `http://host:8443` cover `https://host:8443`.
    Checked in headless Chromium behind a TLS proxy (Task 16): with the Host kept (Caddy, or nginx
    with `proxy_set_header Host $host` as docs/docker.md says) pages load whether or not the proxy
    is trusted, on 443 and on other ports. A proxy that rewrites Host to the backend's address
    isn't supported (Connect doesn't work there either).
  - `'unsafe-inline'` stays: inline scripts are common in plugin pages (the Flip Side's), and what
    seals a page is the sandbox and `connect-src`, not the script list.
  - Every other answer under a signed link (404, 403, 400, 416, HEAD) carries at least `sandbox`.
    Page files also get `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and
    `Access-Control-Allow-Origin: *` (a sealed page's module scripts and fonts load as
    `Origin: null` requests; the signature is what guards them). HTML is `no-store`.
- **The bridge script's place.** `/js/shelf-page.js` goes first in every HTML file: after a
  byte-order mark and doctype, before any of the page's own markup, not "at the start of
  `<head>`". A `<head>` can sit inside a comment or a script, or come after a script of the
  page's, which would then run before the bridge. A comment before the doctype isn't skipped.
- **Cover delivery: signed links.** `shelf.cover` resolves to
  `/api/plugin-covers/<album|song>/<id>?plugin=<id>&sig=<coverSig>[&size=]`. The signature binds
  person, plugin and expiry (an hour) under its own key, so it can't open pages and a page link
  can't fetch covers. Album and song covers only. The host fetches a new signature after 50
  minutes. Pages use it in a plain `<img>` only: `connect-src` blocks `fetch()`, and `crossorigin`
  would make it a CORS request.
- **The sidebar entry on Android:** in the Library screen's list of places, after Favourites and
  Your Episodes, as a "Plugin" row with a sparkle icon. On the web it's in the desktop sidebar
  under the library entries, and on phone-width screens in the Library tab.
- **Panels and the screen hook share a round trip, not a hook call.** `POST
  /api/plugin-screens/{on}` answers the overlay and the panels together; `screen_opened` and
  `panel` run as separate hook calls, each with its own short wait. Now Playing asks for panels
  only.
- **How the page side reports errors.** The page script is `shelf-page.js` (the spec's
  `shelf.js`). A refused call rejects its promise with an `Error` carrying the reason (the
  permission words, "not in this Shelf", "too many calls", or the route's own error); nothing is
  thrown synchronously. The console gets one "needs a newer Shelf: <name>" per unknown event, one
  hint about `shelf.store` when a page touches `localStorage`, and a warning when a link can't be
  opened. The host warns "<plugin>: its page …, so Shelf closed it (it left Shelf)" and reports
  it to `POST /api/plugin-frames/<id>/left` for the admin's log.
- **One release or two:** Parts A and B are both on main, written up as one "toolkit 1.4"
  release (release notes, What's new and FEATURES). The Android app's plugin frames need the
  server's `plugin-frame.html`, so the Android app and the server go out together. The owner
  picks the version number.
