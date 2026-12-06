# Playlist picker setting (toolkit 1.5) and The Flip Side 0.3.0

## Why

The Flip Side should play its effect by itself whenever the person opens one of the playlists
they chose, so the effect feels like part of those playlists. The owner wants the choice made
in Settings → Plugins only: no extra buttons or menu entries elsewhere for it.

Plugin settings can't do that today. The six setting types (text, secret, number, switch,
choice, multiline) have fixed choices written in `plugin.toml`, so a plugin can't offer "tick
your own playlists". Toolkit 1.3's `screen_opened` already lets a plugin play an overlay when a
page opens; what's missing is the picker.

## Goals

- A new setting type, `playlists`: each person ticks any of their own playlists. Every app draws
  it in Settings → Plugins (web, and with it desktop and Shelf Lite; native Android).
- The plugin's code gets the ticked playlists as a list of ids in `ctx.settings[key]`.
- The Flip Side 0.3.0 uses it: opening a ticked playlist plays the effect over it.
- Fix The Flip Side's covers on sealed pages (Shelf 2.1.2+ blocks `/api/albums/…/cover` in
  plugin pages; `shelf.cover()` is the way).

## Non-goals and anti-goals

- No album picker, no artist picker. Only playlists (YAGNI; albums lists are huge).
- No per-playlist effect. One effect, the person's default, everywhere.
- No effect when a chosen playlist *starts playing* (`play.started`). Only on opening its page.
- Anti-goal: an older Android app crashing on Settings → Plugins because of the new type.
- Anti-goal: the effect replaying when the person goes Back to the playlist moments later.

## Approaches considered

1. **A `playlists` setting type in Shelf (chosen).** A proper ticklist; saved by id, so renaming
   a playlist doesn't break it. Costs a Shelf release (2.2.0) on server, web and Android, and
   the plugin needs toolkit 1.5 (older servers refuse an unknown setting type).
2. **A multiline setting of playlist names.** Works on today's servers, but typos and renames
   quietly break it. Rejected: the owner wants a clean settings screen.
3. **A switch on a plugin page ("Play every time I open this").** Rejected by the owner: no
   buttons outside Settings.

## Shelf 2.2.0, toolkit 1.5

### plugin.toml

```toml
[[settings]]
key = "play_on_open"
label = "Play the effect when I open"
type = "playlists"
help = "Tick the playlists that get the effect every time you open them."
```

- Allowed in `[[settings]]` only. In `[[server_settings]]` it's a ManifestError ("playlists is
  for each person's own settings"): the server has no person whose playlists to list.
- Default is always the empty list; a `default` in the file is ignored.

### Values

- In plugin code, `ctx.settings["play_on_open"]` is a list of ints (playlist ids), no repeats, in
  the order given, at most 500. `testing.fake_context(settings={"play_on_open": [3]})` works too.
- `clean()` accepts a list (ints kept; bools, floats that aren't whole, and anything else
  dropped) or a string, from which it takes every run of digits (`"1, 3"` → `[1, 3]`). Anything
  else becomes `[]`. It never raises for this type.
- **To the apps the value travels as a string of ids, `"1,3"`** (empty: `""`), and the field's
  `default` is sent as `""`. Apps send back either a list of ints or that string. This keeps
  Android apps from before 2.2 working: they read every value with `jsonPrimitive` (an array
  would crash Settings), show the type they don't know as a plain text box holding `1,3`, and
  saving sends the string back unchanged.
- Ids are not checked against the person's playlists on save. A deleted playlist's id just never
  matches; the apps' pickers show only playlists that exist, and the next save drops it.

### Web app (`plugins.js`)

- `pluginForm(fields, values, have, { playlists })` draws a `playlists` field as the mockup does:
  full-width row, label and help on top, then a bordered list (max-height about 236 px,
  scrolling) of the person's playlists, each a `<label>` with a checkbox, `playlistCover(p, {size: 36})`,
  the name and "N songs"; under it "N chosen". No playlists: "You haven't made any playlists yet."
- `mountMyPlugins` loads `api.playlists()` once, only if a shown plugin has a `playlists` field.
- `readPluginForm` gives the ticked ids as a list of ints, in the list's order.
- The mockup: https://claude.ai/artifact/NchL2cxdfaaX4e3M7PE1px

### Android (`PluginSettings.kt`)

- `PluginSettings` gains `playlists: suspend () -> List<PlaylistSummary>`; SettingsScreen passes
  the library's `playlists()`.
- A `playlists` field keeps its text as the id string (`"1,3"`), so the existing text-map state
  and saver stay as they are. It draws a column of rows: checkbox, `MosaicCover` (36 dp), name and
  "N songs", then "N chosen". `value()` sends the ids as a JSON array of ints.
- Loading playlists fails or none: the same words as the web.

### Docs

Guide: the settings types list gains `playlists`, with a short example and the note that the
value is a list of ids and the type needs toolkit 1.5. Toolkit versions paragraph: 1.5 added the
`playlists` setting. Reference regenerated. check.py knows the type. Version 2.2.0 everywhere
2.1.4 is declared (Android versionCode 20200); whatsnew and FEATURES entries.

## The Flip Side 0.3.0

- `plugin.toml`: version 0.3.0, `toolkit = ">=1.5, <2"`, `permissions = ["overlay"]`. Settings:
  - `effect` (choice, as now; help "Used whenever an effect plays.")
  - `sounds` (switch, as now)
  - `play_on_open` (playlists, as above)
- **Removed:** the "Choose an effect…" menu entries, `POST /effect`, per-item effects (the
  `effects` store key is no longer read), and the "Use for this album/playlist" buttons on
  `index.html`. `/now` drops `own`.
- **Kept:** "Play with the effect" (albums) and "Open with the effect" (playlists), unchanged.
- **New:** `@plugin.screen_opened(on="playlist")`. If the playlist's id is in
  `ctx.settings["play_on_open"]` and the effect hasn't played on that playlist from this hook in
  the last 120 seconds, keep the playlist as `now`, note the time in the store (`last_open`,
  keyed `"playlist:<id>"`), and answer `{"overlay": "overlay.html"}`. Otherwise `None`.
  Opening it with "Open with the effect" counts too: that answer also notes the time, so the
  app's screen-opened question right after it doesn't play a second one.
- **Covers:** `now` keeps album ids (`coverAlbums: [id, …]`) instead of cover addresses, and the
  pages get each address with `shelf.cover({album: id})`. A cover that fails to load is removed
  rather than shown broken.
- README: Settings → Plugins → tick playlists; the menu entries; no "Choose an effect…".
- Refresh `store-upload/flip-side/` and `plugins-dev/flip-side/`.

## Testing

- Server: `clean()` for the type (list, string, junk, bools, repeats, over 500); server-settings
  refusal; the apps' view sends `"1,3"` and default `""`; saving a list and saving a string both
  store ints; toolkit is 1.5; check.py accepts the type.
- Web: a headless Chromium check of the form: list drawn, ticks read back as ints, "N chosen",
  empty state.
- Android: `./gradlew assembleDebug`; the person tries it on their phone.
- Plugin: pytest for `screen_opened` (ticked, not ticked, within 120 s, after 120 s, after "Open
  with the effect"), the removed entries are gone, store check, headless look at the overlay
  with covers from a stub `shelf.cover`.

## Left to the builder

Exact copy of empty and error states beyond what's written, CSS details matching the mockup, and
the Android row layout within the Settings look.
