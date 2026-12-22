# Shelf: what it is and everything it does

A reference for anyone (or any Claude session) working on this project. The user-facing pitch
lives in README.md; this is the complete inventory, with the file that owns each feature, plus
the project's standing decisions. Update it when features land or decisions change.

Last updated: 2026-11-12, after v0.7.8 shipped.

## The shape of the project

- **What:** a self-hosted music server for the owner's CD rips, with the features of a big
  streaming app, for a household of accounts. Public repo: github.com/Spinjitsudoom/shelf,
  AGPL-3.0-or-later. Latest release: **v2.1.6** (2026-12-14).
- **Server:** Python 3 + FastAPI + SQLite, in `src/shelf/`. Runs on Windows (installer,
  PyInstaller + Inno Setup) and Linux (`install.sh`: uv + systemd user service). ffmpeg does all
  audio work; Essentia analyses where available (not on Windows — `dsp.py` is the numpy fallback).
- **Web app:** plain ES modules, no framework or build step, in `src/shelf/web/` (`js/*.js`,
  one `style.css`, `index.html`, service worker `sw.js` — bump its `shelf-shell-vNN` cache name
  on every web change). Desktop three-pane layout; phones get a tab bar. PWA, installable.
- **Android:** two apps in `android/` — **Shelf** (`app.shelf`, native Kotlin + Compose +
  Media3) and **Shelf Lite** (`app.shelf.lite`, a thin WebView wrapper). minSdk 26.
  versionCode = major*10000 + minor*100 + patch.
- **Desktop player:** Electron wrapper in `desktop/`, shipped as Windows installer, .deb and
  Flatpak. Tray icon (`desktop/app/tray.js`) with play/pause/next/previous (the Android bridge's
  `mediaState` in, `shelfNative.command` out) and settings in its menu and in the web app's
  Settings → Startup and window (`ShelfDesktop.getAppSettings/setAppSetting`): open after signing in
  No/Yes/Minimised (`startup` → Windows login item or `~/.config/autostart` file with `--hidden`),
  close button minimises to tray (on by default; notifies once), minimise button hides in tray.
- **Tests:** `tests/` (pytest, ~250) and `android/app/src/test` (~200). CI runs tests on every
  push; a `v*` tag builds and publishes everything (`.github/workflows/release.yml`).

## Library and files (server)

- **Scanning** (`scanner.py`, `tags.py`, `db.py`): walks the music folders, reads tags, watches
  for changes; incremental rescans. Folders are managed in Settings (`folders.py`).
- **Covers** (`covers.py`): lookup, resizing, caching, per-album accent colour.
  **Cover finder** (`coverfix.py`): fills missing/small covers from MusicBrainz + Cover Art Archive.
- **Shared credits** (`credits.py`): "A & B" tags split into both artists' pages. Bands named
  after a leader ("Bob Marley & The Wailers", "Mumford & Sons") stay one artist; "feat." and
  commas split first.
- **Genres** (`genres.py`): the tag's genres plus the artist's from MusicBrainz.
- **Search forgives** (`fuzzy.py`, used by `/api/search` and Subsonic search2/3): a word that's
  nowhere in the library also looks for the closest library words (Damerau–Levenshtein, 1 letter
  off under 6 letters, 2 above; found by symmetric delete over two sorted numpy arrays), and a word
  that's an artist's nickname finds that artist: initials of 3+ letters (MCR), the name run
  together (ACDC), and MusicBrainz aliases (A7X), fetched with the genres (`releases.py`,
  `inc=genres+aliases`). Plain matches sort first. The index is rebuilt in the background after
  each scan or MusicBrainz check; searches meanwhile use the previous one.
- **Getting music in:** browser uploads incl. ZIPs (`uploads.py`), a watch folder that files
  dropped music by its tags (`watch.py`), CD ripping on the server's drive (`ripper.py`; on Windows the first CD/DVD drive letter, the installer's
  bundled cd-paranoia from MSYS2 via `packaging/windows/fetch_cdparanoia.py`, disc check/eject through
  kernel32; `python -m shelf.ripper check` reports what it sees),
  **playlist import** (`imports.py`): Spotify/YouTube playlist links (public pages, first 100
  songs), M3U/PLS/XSPF/CSV/Spotify-data-JSON/pasted text, fuzzy-matched against the library.
  **Songs the library doesn't have stay in the playlist, marked missing** (`missing.py`, table
  `playlist_missing`, positions interleaved with `playlist_tracks`; detail JSON `missingSongs`
  with `after` = real songs before it; web + Android show them greyed in place, removable; never
  played, invisible to Subsonic). Each asks for its album in Requests as the importer (note "For
  the playlist ‘X’"): the album the import named (CSV/files), else the one MusicBrainz says the
  song first came out on (`missing.album_of`: studio album > EP > single > compilations, official
  first; background thread, needs `artist_info`; "A - B" text tried both ways round), else the
  artist alone (only when artist and title came apart, never from a video title). On the shelf
  already → no request; asked already → linked to that request. A scan swaps a missing song for
  the real one in the same place (`missing.fill`, before `requests.fulfil`). Reordering keeps
  missing songs after the song they followed. Clients send `songs` (in order, `trackId` or the
  import's `song`) to POST /api/playlists; old apps sending `trackIds` still work.
- **Library health** (`health.py`, admin): same artist+title duplicates; fake lossless
  (`lossy.py`, spectral cutoff < 19 kHz); **the same recording under another name**
  (`fingerprint.py`, Chromaprint via ffmpeg, bit-error threshold 0.07) — report only, never
  changes files.
- **Analysis in the background:** loudness/ReplayGain (`loudness.py`, EBU R128), tempo + key
  (`analysis.py` Essentia / `dsp.py` numpy), "sounds like" fingerprint (`sound.py`, ~50 numbers),
  waveform peaks for the transition editor (`peaks.py`).

## Playing

- **Streaming:** original quality by default; transcodes (AAC 96/128/192/320) picked at load
  time (`transcode.py`); Android falls back to 320k AAC when the phone lacks a FLAC/ALAC decoder.
  A first-time transcode is sent as it's made (fragmented MP4); the server writes the song's length
  into its header in place (`set_duration`; same byte count, also fixed in older cached copies), so
  players show the length and resume after a dropped connection instead of treating it as live
  radio. Android falls back to the library's length, and its scrubber stays put on such streams
  (they can only be played through).
- **Queue:** add/next, Smart Shuffle suggestions, clear-up-next, autoplay of similar songs when
  it runs out; reorder by dragging on Android (`QueueMove.kt`) and on the web
  (`queuedrag.js`, since 0.7.7) — moves relay over Connect when another device plays.
- **Mix transitions:** beat-matched crossfades with a DJ-style editor over both waveforms
  (`transitions.js`, `transition-editor.js`, `dsp` on Android in `Transition.kt`/`Decks.kt`).
- **Connect** (`connect.py`, web `connect.js`, Android `connect/`): every open Shelf is a
  device; play on one, control from another; queue and position hand over between devices.
- **Party mode** (`party.py`): others join "X's party", add songs, vote to skip.
- **Podcasts** (`podcasts.py`, web `podcasts.js`, Android `PodcastScreens.kt`): follow shows by name
  (Apple's free podcast directory, `itunes.apple.com/search`) or by pasting a link: the RSS feed,
  a Podbean show page (`<name>.podbean.com` → `feed.podbean.com/<name>/feed.xml`), an Apple
  Podcasts page (lookup API), or any page with `<link rel=alternate type=application/rss+xml>`.
  Feeds are stored once (`podcasts`, `episodes`), followed per person (`podcast_subs`), checked
  every 2 h while followed (`Refresher`), and dropped when nobody follows them and nobody kept an
  episode of them. **Your Episodes** (`episode_saves`, `/api/podcasts/saved`, web `#/episodes`,
  Android `YourEpisodesScreen`): a bookmark on each episode keeps it there; a download button
  keeps it on the device (web IndexedDB collection kind "episode", Android `Downloadable` kind
  "episode") and saves it too; taking an episode out deletes its download. Pinned in the Library
  under Favourites, with Unplayed / Downloaded / In progress filters and Recently added or
  Release date order; offline it lists what's downloaded. **Episodes are
  tracks with ids ≥ 1,000,000,000** (`EP_BASE` + episode id) and show artwork is album
  `SHOW_BASE` + show id, so queue, Connect, lock screen, Android downloads and resume work
  unchanged; `/api/tracks/{id}/stream` proxies the audio from the host (Range passed through),
  `/resume` keeps the place in `episode_state` (near the end = finished), and played/skipped are
  no-ops, so podcasts stay out of stats and recommendations. Only public-internet addresses are
  fetched (redirects re-checked). No crossfade into or out of an episode; no Favourites or
  playlists for episodes. Woven into the rest of the app rather than kept on its own page: the
  main search (web and Android) also finds your shows and their episodes, plus "Podcasts to
  follow" from the directory with a one-tap Follow (`/api/podcasts/search?live=1`, a moment
  after typing stops, cached an hour, only when online lookups — `artist_info` — are on); Your
  Library lists followed shows with a Podcasts chip and "Find a podcast" (web and Android); Home's
  "Your podcasts" row shows episodes in progress, new ones from the last two weeks, and otherwise
  the newest unheard episode of each show. There's no Podcasts button any more: the page (`#/podcasts`) is
  reached from Home's "See all" and the Library's "Find a podcast". A link pasted into search is
  always read, even with online lookups off.
- **Extras:** per-device equalizer + mixer screen with live spectrum (`mixer.js`,
  `EqualizerScreen.kt`), visualizer (`visualizer.js`, `Visualizer.kt`), sleep timer, lyrics
  (`lyrics.py`: LRCLIB and tags, synced where possible), music videos via YouTube lookup
  (`videos.py`), resume points for tracks ≥ 15 min (`resume.py`), volume normalization,
  skip-on-error, crossfade-safe shuffle order.
- **Offline** (web `offline.js`, Android `downloads/`): download albums, playlists, Favourites;
  plays with no connection.

## Recommendations (classic algorithms, plus one trained table by the owner's choice: no AI models on servers)

- **Crowd picks** (`crowd.py`, 2026-12-21; spec `docs/superpowers/specs/2026-12-21-crowd-picks-design.md`,
  plan `docs/superpowers/plans/2026-12-21-crowd-picks.md`): "listeners who play this also play", from
  ListenBrainz's public listens (CC0). Trained on the owner's PC by `tools/crowd/` (implicit ALS, 64 dims,
  the 2,000,000 most heard songs, each listener's 500 most played), published as `crowd-<date>.bin` +
  `crowd-latest.json` on the rolling **pre-release** `crowd-data` (never "latest": the update check and
  install.sh read that). File: JSON header line, sorted int64 song-key hashes (`crowd.key_hash`: blake2b-8 of
  `versions.info().key`, none for "#" keys or no artist), int8 vectors; `versions.KEY_VERSION` must match.
  Servers download it a minute after start and daily, whatever `check_updates` says (containers turn that
  off and still get the list) (`crowd.ensure`: sha256 + size checked, `.part` then
  rename, one previous kept, a name must be `crowd-<8 digits>.bin`), keep only the library's songs
  (`library_vectors`, cached per file and `songs_rev`), and `_recommend` adds `CROWD_WEIGHT` 2.5 × closeness
  (`sound.nearest`'s rule) beside sound (3) and together (2.5). On unless meta `crowd_enabled` = "0"; Admin →
  Crowd picks (`GET/PATCH /api/admin/crowd`: enabled, status, known/songs, file). Nothing is uploaded; people
  who connect ListenBrainz feed the next list. First list: 3.55B listens to 2026-12-20, 116k listeners; the
  owner's library 87% known; held-out hidden song in the top 50 of 2M: 7.1% (most played: 0.9%).

- **Made for you** (`mixes.py`): Shelf Mixes, On Repeat, Rediscover, Discover; song and artist
  radio. Matched on sound fingerprint, artist, genre, tempo, key.
- **Home B2 (2026-12-21, 2.1.7; specs 2026-12-21-home-b2-design.md, -radio-dial-design.md):** Shelf
  Radio at the top is a dial that turns (views.js `radioHtml`/`wireDial`, Android `RadioDial` in
  HomeB2.kt): a Genres / Decades switch over a scale sliding under a needle; drag, swipe, sideways
  scroll or Shift+wheel (a plain wheel scrolls the page), arrow keys, or tap a station; resting ~550 ms
  plays it, passing plays nothing, and the station already playing isn't restarted. Stations come from
  `/api/home` → `stations` (`browse.dial_stations`: Browse's genre and decade tiles, genres in
  `browse.DIAL_GENRES` order around the sound, decades oldest first, three top artists each), Your
  station (song radio from the last song you played) first when you have plays. `/api/radio?genre=` /
  `?decade=` plays a slice's songs you play most and its songs that sit beside them ("Metal Radio",
  "80s Radio"). The band and station are kept per device (localStorage / SharedPreferences
  `shelf.radioDial`). In console mode left/right on the focused dial turn it; LB/RB still skip songs.
  Below it: On your shelf (covers on a plank: most played these 3 months, then recent), Made for
  you, "Because you played <album>" (a feature plus a list, each with its reason from
  `_recommend(why=True)`), New on the shelf, then the taste rows.
- **Home shaped by taste** (`home.py`, `/api/home` → `rows`): "More like <artist>" rows for two
  of your top four artists (plays with a 30-day half-life, likes, +3 for a followed artist; a
  different pair each day), filled by `_recommend` and cached per person per day; "From artists you
  follow" (added in the last month first, then least played). The row order is a base weight
  per row plus how often you come back to it (`home_taps`, POST `/api/home/used`, once per half hour
  at most, two-week half-life; sent in a private session too, as it's only your own Home). Little listening yet (< 20 plays in
  30 days): Recently added moves up. Web and Android draw rows in the server's order; offline
  Android falls back to the fixed rows.
- **Mood mixes** (`moods.py`): Workout, Chill, Party, Feel Good, Melancholy, Heavy.
- **Together** (`together.py`): co-occurrence from shared playlists and listening sessions;
  Blends and Friend activity.
- **Feedback** (`feedback.py`): skips (< 30 s) and removed suggestions teach the recommenders.
- **Playlist from words** (`playlist_maker.py`): "metal, high energy" → matched against what
  Shelf knows, no LLM.
- **Smart playlists** (`smart.py`): rule-based, re-evaluated on open.
- **New releases** (`releases.py`): albums the owner's artists have out that the shelf lacks.
- **Stats + Wrapped** (`stats.py`): listening stats in the listener's own time zone, yearly
  Wrapped.

## People and accounts

- **Auth** (`auth.py`): accounts with per-user Favourites, playlists, history, devices; admin
  role; per-user app passwords for Subsonic.
- **Sharing:** shared/collaborative playlists; **share links** (`shares.py`): public, optional
  expiry, off until an admin enables.
- **Scrobbling:** ListenBrainz per user (`scrobble.py`); Last.fm support exists (`lastfm.py`)
  but is **deferred** — no API keys yet. AcoustID is likewise deferred.
- **Following artists** (`follows.py`): a Follow button on the artist page (web and Android);
  stored as the Subsonic artist star (`stars` table, kind 'artist', folded name), so starring an
  artist in a Subsonic app is the same thing. Once you follow anyone, **Your Library** (web side
  panel, Android Library tab) keeps to playlists, followed artists and their albums; until then it
  shows everything with a hint. Web: the library's sort menu has "What you follow / Everything on
  the server" (per device), and right-clicking an artist there offers Unfollow. Android: "Show
  everything" next to the Library title. The web Albums/Artists pages still show the whole shelf.
- **Requests** (`requests.py`, web `requests.js`, Android opens it in a web view from the "Request music" button on Home):
  anyone asks for an artist or one album, with an optional note; the whole household sees the
  list. Refused when it's already on the shelf or someone already asked. Admins mark requests done,
  declined or open again; a scan that brings the music marks matching requests done by itself.
  You withdraw your own; admins can withdraw anyone's. Reached from the top bar, the account menu,
  an empty search and the "Not on your shelf" page (each album there has a one-tap Request).
  **Linked to MusicBrainz:** while typing, the form suggests artists, then the picked artist's
  official albums/EPs (`release-group-status=website-default`, no bootlegs) or albums by title;
  a picked one stores its MusicBrainz ids, year and type, shows its cover and links to it.
  Lookups go through `releases.mb()`, the one shared, rate-limited MusicBrainz caller; they're off
  with `artist_info`, and typing a name MusicBrainz doesn't know still makes a request.
- **Artist pages** (`artists.py`): Wikipedia biography + photo (name only is sent out).

## Admin and operations

- **Admin dashboard** (web `admin.js`): people, services, library health, fingerprint progress,
  database backups (`backups.py`, daily), server updates (`updates.py`, checks GitHub every 6 h,
  one-click update), secure address, webhooks.
- **Secure address** (`secure.py`, web `secure.js`, Android `SecureMove.kt`): Tailscale
  Funnel/own-https so nothing crosses the internet in the clear; apps migrate to the new
  address by themselves. *Owner still has to press Turn on after updating the Windows server,
  then close the router's 4533 port forward.* Never run `tailscale funnel` on the dev Linux box.
- **Webhooks** (`webhooks.py`, web `webhooks.js`, admin-only): POST JSON to any URL on
  playing / paused / played / library events; optional HMAC-SHA256 signature
  (`X-Shelf-Signature`); listening events only for the admin's own account. Built for Home
  Assistant.
- **Subsonic API** (`subsonic.py`, `subsonic_more.py`): `/rest`, so Symfonium, Feishin, Substreamer,
  DSub work. Every Subsonic/OpenSubsonic call is answered (checked against the spec repo
  opensubsonic/open-subsonic-api, 2026-11): podcasts are Shelf's own (channel `pc-<id>`, episode
  `pe-<id>`, streamId = EP_BASE + id; "download" = keep in Your Episodes), shares are share links
  (with a description; one item per link), accounts, internet radio (`radio_stations`, admins add),
  chat (`chat_messages`), generated avatars, `search` v1. OpenSubsonic extensions: formPost,
  songLyrics, apiKeyAuthentication (`api_keys`, sha256 only; Settings → API keys), indexBasedQueue,
  playbackReport (counts a play once at half / 4 min of real listening), sonicSimilarity (sound.py
  fingerprints; findSonicPath walks from one song's sound to the other's), transcodeOffset,
  transcoding (getTranscodeDecision/getTranscodeStream; params `<codec>-<kbps>`),
  getPodcastEpisode, topSongsByArtistId. `stream` converts live to mp3/opus/aac/flac
  (`transcode.live`) and honours timeOffset; plain AAC without an offset still uses the cached
  copies. getSimilarSongs and artist info's similar artists use the sound fingerprints when
  measured. Songs/albums carry the OpenSubsonic fields; the less common tags (MusicBrainz ids,
  composers, ISRC, labels, release type, original year, explicit, moods) are read into
  `tracks.extra` / `albums.extra` (scan v4). Jukebox and videos say no (Connect is Shelf's way).
- **What's new** (`whatsnew.json`, web `whatsnew.js`, Android `whatsnew/`): shown once after an
  update; every release needs a top entry matching `__version__` (a test enforces it).

## Android specifics

Lock-screen controls, home-screen widget (`NowPlayingWidget.kt`), swipe-to-skip, tape/CD cover
art styles, onboarding, in-app updater (`update/` — MIUI needed a special flow, fixed in 0.7.6),
share-target for Spotify/YouTube playlist links (`ShareActivity.kt`), WebView screens for web-only
pages (`ui/web/`). Media3 quirk: `adb shell media dispatch` crashes 1.11.1 — test with the app's
own buttons. Don't install anything on the Nexus 10 (serial R32D204ZH6J); the test phone is the
Redmi 9.

## Standing decisions and conventions

- **Branding:** the app's own names are "Favourites" and "Shelf Mix"; otherwise generic
  Spotify-like labels are kept **on purpose**.
- **Writing style:** plain, user-facing language everywhere — commit messages, UI copy, release
  notes, docstrings ("the same recording under another name", not "audio-fingerprint dedup").
- **Workflow:** commit and push every change; work autonomously; **ask before releases and
  anything irreversible** — a tag push needs the owner's explicit "publish".
- **Removed:** the AI DJ (2.1.7, owner's call 2026-12-22: even the best voice an old server can run
  sounded robotic, and Shelf is for old computers). `leftovers.py` deletes its downloads (tts,
  tts-chatterbox, llm, dj-voice in the data folder) at startup; `init_db` drops `dj_feedback`,
  the `dj_*` settings and cached artist notes. Don't bring it back without a new decision.
- **Shelved:** Discord activity (spec in
  `docs/superpowers/specs/2026-11-10-discord-activity-design.md`, nothing built).
- **Specs:** `docs/superpowers/specs/` holds the native-Android design and the Discord design.
- **Release steps:** bump the six version spots (`src/shelf/__init__.py`, `pyproject.toml`,
  `uv.lock`, `desktop/package.json`, `desktop/package-lock.json` ×2,
  `android/app/build.gradle.kts`), add the whatsnew entry, then
  `git tag -a vX.Y.Z -m "Shelf X.Y.Z" && git push origin vX.Y.Z`. The release publishes only
  if every build succeeds (10 assets). A manual `workflow_dispatch` run builds without
  publishing.
- **Dev quirks (this machine):** venv on local disk
  (`UV_PROJECT_ENVIRONMENT=~/.local/share/shelf/venv UV_LINK_MODE=copy uv run pytest`, full run
  ~140 s); Android builds with `JAVA_HOME=~/.local/share/android-build/jdk sh gradlew`; dev
  server on port 4533 via `run.sh`; dev library in "/var/mnt/Drive J/Recording test"; headless
  Chromium on CDP port 9333 for web checks (real `Input.dispatchMouseEvent` clicks, JS
  `.click()` can't start audio); Electron needs `env -u ELECTRON_RUN_AS_NODE`.

## Not built / open

- **Casting** (Chromecast / DLNA / Sonos): waiting on which devices the owner has.
- **iOS:** options discussed (Subsonic apps now; PWA; sideloaded .ipa; TestFlight needs the
  $99 account) — waiting on the owner's choice.
- **Phone checks pending:** podcasts, Requests, following artists and the taste-shaped Home
  have only been checked in a browser, not on the Redmi. (Playlist import and the share target
  were checked on the Redmi on 2026-11-12.)
- **Waiting on the owner:** Last.fm API key and secret; whether AcoustID auto-tagging is wanted
  and how far it may go; whether admins should be told when a request comes in.
- **Unreleased (main): server pauses, quieter scans, dotted names.** Owner (2026-12-15) saw Admin →
  Server speed list a 0.3–1.7 s pause every ~10 minutes on the Windows server, nearly all "somewhere
  Shelf couldn't see". The log put every one in or just after the 10-minute scan; they weren't new
  (20–39 an hour before 2.1.6, 3–9 after). "Not seen" means the watcher thread was stopped too: one
  C call holding Python's lock (reproduced with a big `list.sort` in `tests/test_pauses.py`). Not
  reproduced off the server (its database copy, the real app, Windows-like switch interval: no pause),
  and py-spy on the live server was refused, so: `pauses.py` now sets `faulthandler.dump_traceback_later`
  every half pause (fires 1.5 pauses + 2 beats after), reads the dump when the pause ends and records
  its stacks with `frozen: true` (Admin says "Every part of Shelf stopped…"); the next report names
  the cause. Scans did 25–50 s of needless work every time: `_walk` now notes each folder's picture
  names, so album covers come from the scan's own listing (`covers.pick_folder_image`; was a second
  scandir of all 4,447 album folders, ~14 s), and a scan with no song added/changed/moved/gone and the
  same folders and pictures skips `rebuild_albums` (`scanner._albums_done`, in memory: always after a
  restart, and at least hourly, `ALBUMS_AT_LEAST_EVERY`). Also found: FastAPI runs `jsonable_encoder`
  on the event loop for dict answers (one pause was in it), and `/api/mixes` takes 5 s even on a fast
  PC. Dotted names: "...Baby One More Time", "...Like Clockwork", "...And Justice for All.mp3" (31
  names in the owner's library, all music) were skipped as hidden (`_walk` skipped every leading
  dot). The Metallica folders are "…And Justice for All (…)" with U+2026, not a dot (Windows'
  console showed it as "."), so only the songs in them were left out. `scanner._hidden`: on Windows a dot
  hides nothing, Windows' Hidden/System flag does (Syncthing's `.stversions`); elsewhere a dot hides
  unless the name starts "..." or has a space (titles; `.Trash-1000`, `.recycle`, `.git` have none;
  the owner moved the server to Linux the same day); `._` Mac shadow copies and tag edits' `.…shelf-edit.…` copies never count.
  Songs Windows marks hidden without a dot are still listed, as before (nothing leaves the library).
- **Unreleased (main): signing in with a controller.** Owner (2026-12-19): no keyboard came up on the
  sign-in screen. `#login` sits beside `#app`, and `gamepad.js` `topLayer()` only looked in the app,
  so A on its fields did nothing; it's now a layer of its own (after the keyboard). On it the on-screen
  keyboard asks no names of the library (`/api/words` is refused before signing in, which reset the
  screen), Y does nothing, and Done (Start) goes on to the form's next empty required or password
  field (`osk.js` `nextToFill`: username, then password, then setup's "again") before it sends the
  form. `tests/browser/console_check.py::test_sign_in_with_the_controller`.
- **2.1.6 (released 2026-12-14): no mouse pointer in console mode.** Owner asked (2026-12-07). The root
  gets `no-cursor` (style.css: `cursor: none` on everything) when console mode comes on and at
  every controller press; a mouse that really moves (`movementX/Y`, not the browser's moves of
  nothing on a page change) shows it, and 3 s still hides it again (`CURSOR_IDLE_MS`,
  console.js). Off out of console mode. Web and desktop only (no console layout on Android).
  `tests/browser/console_check.py::test_pointer_hidden_in_console`.
- **2.1.6 (released 2026-12-14): edit tags in Admin.** Owner (2026-12-12): tags come from ArtiSync, but
  quick fixes from Shelf; edits go into the files; admin tools stay in Admin (no entries in album
  pages or song menus). Spec `docs/superpowers/specs/2026-12-12-tag-editor-design.md`, plan
  `docs/superpowers/plans/2026-12-12-tag-editor.md`. `tagwrite.py` `write_tags(path, changes)`:
  copy to `.<stem>.shelf-edit<ext>` (the scanner skips `.shelf-edit.` names on every system), write only the changed
  fields with mutagen (ID3 keeps v2.3/v2.4, track/disc totals kept, Vorbis album-artist aliases
  dropped), read back (`tags._read_mutagen`) and check, `os.replace`; `TagWriteError.reason` for
  the admin ("In use: try again in a moment" on Windows' refusal, can't write in this folder,
  drive full, can't tag this kind of file). `tagedit.py`: `album_edits`, `rename_edits` (shared
  credits via `credits.replace_name`; writes the album artist into songs whose album artist came
  from the artist folder), `rename_preview`, `TagJob` (one at a time, holds `ScanManager.hold()`,
  then `scanner.rescan_paths` keeping ids and measurements, album re-key keeping the album's id:
  plays, album stars, `carry_cover`; renamed artist's follows move; `credits.refresh`), table
  `tag_edits` (who, when, file, field, old, new). API `/api/admin/tags/{search,artists,artist,
  album/{id},genres,rename,job}`. Web `tagedit.js`: Admin group Edit tags (`mountTagSearch`),
  `#/admin/tags/artists` (filter, A–Z, drawn 200 at a time), `#/admin/tags/artist/<name>`
  (Rename with a count and a merge note), `#/admin/tags/album/<id>?song=` (album fields, song
  table, genre suggestions, "Save N songs", failures listed); main.js asks before leaving a page
  with unsaved changes (`leaveGuard`); `#/admin?g=<group>` opens Admin at a group. Android: none
  (its Admin is the web page). Tests `tests/test_tagwrite.py`, `test_tagedit.py`,
  `test_tagedit_api.py`, `tests/browser/tags_check.py`. Tried on a copy of a real FLAC and a
  made MP3 with cover, lyrics, comment and TXXX frames: only the asked fields changed.
- **2.1.6 (released 2026-12-14): album covers in the tag editor.** Owner (2026-12-13): cover.jpg in the
  album's folder, and the picture into the songs without one. Spec
  `docs/superpowers/specs/2026-12-13-tag-editor-cover-design.md`, plan
  `docs/superpowers/plans/2026-12-13-tag-editor-cover.md`. `albumcover.py`: `prepare` (JPEG q90,
  ≤1500 px), `place` (every `cover.*` in the album folder, and what a disc folder would show
  first, moved to `<data>/covers-replaced/`; then `cover.jpg`), `shares_folder` (then
  `coverfix.save` for the album instead). `tagwrite.embed_cover` (ID3 APIC, MP4 covr, FLAC
  picture, Ogg METADATA_BLOCK_PICTURE; ASF/APE refused) over the shared `_safely` copy-check-
  replace. `TagJob.start(..., cover=CoverEdit)`: folder picture, art-less songs, found/kept cover
  for the album dropped, `tag_edits` row field `cover`. Cover revisions: table `cover_revs`,
  `covers.version/bump/load_revs`, so a cover.jpg replaced at the same path gets a new `?v=`.
  API `POST /api/admin/tags/cover` (raw picture, 20 MB) and `/cover/mbid`, `GET
  /api/admin/tags/cover/{token}` (staged in `<data>/tag-covers`, a day), save body `cover`.
  Web: cover thumbnail and buttons on the album page ("Save cover"), `coverpick.js` (the
  MusicBrainz chooser, shared with Library health). Android: none. Tests `test_albumcover.py`,
  `test_cover_revs.py`, additions to `test_tagwrite.py`, `test_tagedit_api.py`, `tags_check.py`.
- **2.1.6 (released 2026-12-14): song details from MusicBrainz.** Owner (2026-12-13): a button per field
  in the tag editor, and missing fields filled after scans, written straight into the files (the
  owner's pick over "Shelf only" and "a review list"). Spec
  `docs/superpowers/specs/2026-12-13-musicbrainz-tags-design.md`, plan
  `docs/superpowers/plans/2026-12-13-musicbrainz-tags.md`. `mbtags.py`: `search` (releases),
  `fetch` (tracks, discs, the group's first release year), `group_genres`, `pair` (by disc+number,
  else title; a track wanted twice: neither), `is_sure`/`find_sure` (score ≥ 90, base title and
  artist (credits.names) the same, track count = songs, every length within 3 s; up to 3
  fetched), `spell_genre` (the library's spelling). `mbfill.py`: the album's release (Album Id
  tag, picked, remembered in `mb_albums`), `details`, `gaps`/`fill_edits` (empty fields only; a
  disc only on several-disc releases; never the album title), `Filler` (after every scan when
  `artist_info` is on and the Admin switch, meta `mb_fill`, is; signature of the songs kept after
  its own writes; Busy/network: album left for the next pass; writes through `TagJob` as user 0,
  waiting for it). `ScanManager.hold` now makes measuring give way at its next song (`_wanted`),
  so tag writes don't wait out a measuring turn. API `GET /api/admin/tags/album/{id}/musicbrainz
  [?release=]`, `GET|PUT /api/admin/tags/musicbrainz`. Web: an MB button per album field and song
  column, `releasepick.js` (the release chooser), the switch, progress and recent changes in the
  Edit tags group. Android: none (Admin is web). Tests `test_mbtags.py`, `test_mbtags_api.py`,
  `test_mbfill.py`, `tags_check.py`.
  Then (owner, 2026-12-13, MusicBrainz answering "busy" a lot): `releases.AGENT` is now
  `Shelf/<version> ( https://github.com/Spinjitsudoom/shelf )` (MusicBrainz's asked-for form with a
  contact); `releases.urgent()` puts requests someone waits for (the MB buttons, the cover
  chooser, a disc put in the ripper) ahead of background ones, which keep out of the way for 3 s
  after; the Admin list of changes updates in place (stays open and scrolled while the pass runs).
- **2.1.6 (released 2026-12-14): Browse all, genre and decade pages.** Owner (2026-12-13, from a mockup:
  the genre page is the two versions combined). Spec
  `docs/superpowers/specs/2026-12-13-browse-genres-design.md`. The grid button in the top search
  bar opens `#/browse` (it opened Albums): Your library (Albums, Artists, Playlists, Podcasts, Made
  for you, New releases, Recently added, Friend activity), Genres (broad genres with ≥ 20 songs,
  most first) and Decades (≥ 20 songs, oldest first); each tile its lead album's colour (darkened
  to 4.5:1 for white text, `tiles.js` `tileColor`) with that cover tilted in the corner; the same
  tiles under an empty search box (they replaced the per-mix tiles). `#/made`: every mix of the
  day. `#/genre/<genre>`, `#/decade/<year>`, `#/genre/<genre>?decade=<year>`: header (colour
  fading into the page, lead cover tilted, Play = its Mix, Shuffle = 100 of its songs), Mixes
  from your <x> (Mix, Deep Cuts, New in, Favourites; each a normal mix under key
  `g.<kind>.<decade|0>.<base64url genre>` through `/api/mixes/{key}`, so mix pages, play context
  and saving work everywhere), top artists and albums (30, Show all), top 10 songs, by decade /
  by genre cards, Near <x> (broader, narrower, then broad genres sharing artists).
  Server `browse.py` (pure) + `/api/browse`, `/api/browse/page`; cached per person, day, library
  change and hearts. Android: the tiles under the search box (its own library tiles: Your
  library, Favourites, Podcasts, Made for you, New releases (web page), Friend activity),
  `MadeForYouScreen`, `GenreScreen` (`ui/browse/BrowseScreens.kt`, `Tiles.kt`), routes `made`,
  `genre/{genre}?decade=`, `decade/{decade}`; Connect keeps a genre page's decade. Tests
  `test_browse.py`, `test_browse_api.py`, `tests/js/tiles.test.mjs`, `tests/browser/browse_check.py`,
  Android `TilesTest`, `ConnectMessagesTest`.
- **2.1.6 (released 2026-12-14): Edit tags quick on a big library.** Owner (2026-12-13): on the server
  (51,000 songs) All artists took 3-6 s, an artist's page 4-13 s, searches 13-29 s (piled up).
  `tagedit.artist_index(conn)`: every credited name (folded) with its album keys and song ids,
  kept until `library_rev` changes or `credits.refresh` relearns names; All artists, search and
  an artist's page read it (the page fetches only that artist's albums and songs by key/id, no
  longer the whole library sorted). The search box calls off the search on its way when typing
  on (`api.request(..., { signal })`). The MusicBrainz pass writes 20 albums (or 2 minutes'
  worth) per tag job instead of one, each job re-reading all albums (3-4 s on the server); turned
  off mid-pass it writes nothing more. Fake 47,000-song library: artist page 189 → 2 ms.
  Layout (owner approved the mockup): All artists in as many columns as fit (grid, letters
  across), the count beside the filter, "N songs on others' albums" for featured-only names; an
  artist's page shows their albums as covers (year, songs) and their songs on other albums with
  the album's small cover (`/api/admin/tags/artist` gives `cover` for both).
- **2.1.6 (released 2026-12-14): the console keyboard, PS4 style.** Owner (2026-12-13): like the PS4's
  on-screen keyboard; gyro aiming considered and dropped. Spec
  `docs/superpowers/specs/2026-12-13-console-keyboard-design.md`. `osk.js`: number row always on,
  letters with ' , . - / (RT: the other symbols, number row kept), side column (⌫ beside the
  numbers, ◀ ▶ beside q–p, Clear, Done), Caps and &@# keys doing LT/RT, suggestions strip above
  (`GET /api/words?q=`, `words.py`: names with a word starting with the typed one, artists then
  albums, genres, songs, 5 at most, from 2 letters; never for password or number fields; an answer
  for a changed word dropped); each key shows the pad's button (`padmap.padFamily`: Sony vendor
  054c / DualSense / DualShock / "Wireless Controller" → □ △ L1 R1 L2 R2 OPTIONS, else X Y LB RB LT
  RT Start). Keys 38 px, up to 900 px wide; the height limit went from 40 % to 50 % of a 1280×800
  window (console zoom ×1.35 and two more rows). Tests `tests/test_words.py`,
  `tests/js/padmap.test.mjs`, the keyboard checks in `tests/browser/console_check.py`.
- **2.1.6 (released 2026-12-14): genre picks.** Owner (2026-12-12): people pick genres for better
  recommendations; picks steer Home, Mixes and Autoplay; Less means "play it less", not "never";
  built as a lean on every song (not "picks count as plays"). Spec
  `docs/superpowers/specs/2026-12-12-genre-picks-design.md`, plan
  `docs/superpowers/plans/2026-12-12-genre-picks.md`. `picks.py`: `UMBRELLAS` (22 broad genres,
  shown at ≥20 songs; narrower ones ≥5 songs, up to 24), `matches` (whole words after
  `genres.norm`), `lean_of` (most specific pick wins, equal ones that disagree cancel; More
  +1.5, Less −3.0), `song_lean` (Autoplay: no Less on the chosen songs' genres), `artist_mult`
  (Mixes: ×1.5 / ×0.3), `picker`. Table `genre_picks(user_id, genre, lean, at)`,
  `users.genres_asked`; `/api/me/genres` (GET, PUT replaces all, 300 max), `POST
  /api/me/genres/asked`; `genresAsked` in the session's user. `_recommend(picks=True)` adds the
  lean (Blend passes `picks=False`); `mixes.daily_mixes(lean=)`; mixes and Home's row caches are
  keyed by the picks' stamp, so a change shows at once. Home: `genre:<g>` rows "Because you like
  <Name>" (`home.genre_seeds`, at most 3 a day, `GENRE_ROW_MIN` 4 albums, base 44 under "More
  like"), Rediscover leaves out albums mostly Less, "More like" seeds skip Less artists outside
  your top two. Web `genres.js` (first-run dialog after What's new, Settings group "Your
  genres", saves 600 ms after a tap). Android `ui/settings/GenresScreen.kt` (`GenresFirstRun`
  from AppNav, `GenresSettings` in Settings; `User.genresAsked` defaults true so an older server
  never asks); Home rows need nothing new. Tests `tests/test_picks.py`, `test_picks_api.py`,
  `test_mixes.py`, `test_home_taste.py`, `tests/js/genres.test.mjs`,
  `tests/browser/genres_check.py`, Android `GenresTest`. Follow-ups: a library with no broad
  genre to offer reports `genresAsked` true (`_genres_to_pick`, once per library state) so the
  apps don't ask the server at every start; a Less artist counts for each name of a shared credit
  (`home.leaning_less`); genre names at most 100 characters; the first-run picker checked with a
  controller (A on a genre, D-pad to the next and to Done).
- **2.1.6 (released 2026-12-14): the controller leaves Shelf alone while another window has the focus.**
  Owner (2026-12-12): playing a game with Shelf open, the pad kept working Shelf too (the desktop
  player runs with `backgroundThrottling: false`, and a browser tab still on screen keeps its rAF).
  gamepad.js passes `away: !document.hasFocus()` to the pad reader; padmap.js then fires nothing
  and doesn't count as use (console mode stays off), and what was held while away (buttons,
  either stick) stays quiet back in Shelf till it's let go. Android needs nothing (key events
  only reach the app in front). `tests/js/padmap.test.mjs` ("away"),
  `tests/browser/console_check.py::test_pad_ignored_while_another_window_has_focus`.
- **2.1.6 (released 2026-12-14): playlists keep their songs through moves and unplugged drives.** Owner
  (2026-12-07): moving the music or unplugging the drive emptied playlists. Cause: a scan deletes
  tracks it can't see, and `playlist_tracks` (likes, plays too) cascade; a folder listing that
  failed (`_walk_folder` swallowed OSError) or a music folder that stayed but listed nothing
  counted as every song gone. Now: `missing.keep` turns a leaving song's playlist entries into
  `playlist_missing` rows in place (artist/title/album/duration/old path, date added, added_by,
  `transition`, `suggested`; the last two are new columns), and `missing.fill` after the scan
  puts the real song back (path tail first, so moved folders match exactly; keeps the date
  added). The scan keeps songs under folders it couldn't list (`_walk(..., failed)`) and under
  a music folder that listed no songs at all, logging how many. Seen on the owner's server
  2026-12-07 22:52: the drives stopped answering, listing took 1,186 s and the scan removed
  38,121 of 38,150 songs (restored from a backup at 23:06). `tests/test_playlists_keep_songs.py`.
  **Moves are followed** (owner: "the amount of plays also gets lost"): plays aren't cascaded
  but keep a dead track_id. `scanner._follow_moves` pairs a song gone with one new this scan by
  `_signature` (size, title, artist, length to the second); the old row takes the new path
  (same id: plays, likes, resume points, playlists, measurements, fingerprints kept), its plays'
  `album_key` follows, and an album that moved whole takes its `covers_kept` row and found cover
  file along. Log line "Scan: … >N moved". `tests/test_scan_moves.py`. On the server 538 of 889
  plays were already orphaned by earlier moves; backups name 239 of their 458 old ids.
- **2.1.6 (released 2026-12-14): an exit screen in console mode.** Owner (2026-12-07): no way out of
  console mode with the controller. The rail ends with Exit (a button, `data-console-exit`; the
  rail's styles take `:is(a, button)`, and its short items now apply below 900 px tall so eight
  fit at 800), and B on Home opens the same screen (`openExit`, console.js; gamepad.js `back`).
  In the desktop player: "Exit Shelf?" with Close Shelf first (`ShelfDesktop.quit` →
  `shelf:quit`, which quits for good rather than to the tray, so Steam sees it end), Leave
  console mode, Cancel. In a browser: "Close Shelf?" with Close this tab first (`window.close`;
  owner 2026-12-08). Browsers only let a page close a tab a script opened or one with a single
  history entry, so if the tab is still there 300 ms later the screen comes back saying to
  press Ctrl+W (⌘W on a Mac), with Leave console mode and Cancel.
  An older desktop player without `quit` gets the browser's version. Checks in
  `console_check.py` (`test_exit_screen_*`, `test_rail_fits`).
- **2.1.5 (released 2026-12-07): a playlists plugin setting (toolkit 1.5).** Owner wanted The Flip Side's
  effect to play whenever a chosen playlist opens, chosen in Settings only. New setting type
  `playlists` (`manifest.py`: personal settings only, always starts `[]`, `playlist_ids()` cleans a
  list or text to positive ids, no repeats, at most 500). Plugin code gets `list[int]`; the apps get
  text `"1,3"` (`app.py` `_masked`) because Android before 2.1.5 reads every value with
  `jsonPrimitive` and an array would crash its Settings. Web (`plugins.js` `pluginForm`) and
  Android (`PluginSettings.kt`) draw a ticklist of the person's playlists.
- **2.1.4 (released 2026-12-06): opening Shelf asks only for the page.** Each open
  revalidated all ~50 shell files (`no-cache`): instant at home, a wait over the internet.
  `shell.py`: `/` and `/index.html` are served with js/, fonts/ and style.css renamed to
  `v/<build>/…`, where `<build>` is 12 hex of a sha256 over the web folder's files (rechecked by
  stat at most once a second, so editing in dev works). `/v/<build>/…` answers `public,
  max-age=31536000, immutable`; an old build gets today's file, `no-cache`. Modules import
  relatively, so they stay under one prefix. index.html keeps its ETag/`no-cache` (304s).
  sw.js v107 precaches the fingerprinted names (reads the build from `./`) and drops other
  builds' copies once it sees a new one. Browser checks must import the page's own modules
  (`new URL('x.js', document.querySelector('script[type=module]').src)`), not `/js/x.js`, which
  is a second copy. `tests/test_shell.py`, `tests/browser/shell_check.py` (nothing but `/` reaches
  the server on a second open; opens with the server gone).
- **2.1.5 (released 2026-12-07): lighter on old machines.** Also in it: the plugin playlists setting (toolkit 1.5, above), podcast previews, the "sounds like" memory fix, Home/Mixes made once, storage sizes from one listing, the Android "Now playing" channel. The owner's Windows server
  scanned for 200–585 s every 10 min and kept C: at 100%: their Robocopy G:→H: copy flooded
  Windows' file cache (restarted with `/J`), and an open Admin page read the 141 MB songs table
  six times every 15 s, refreshes piling up. Scans list folders with `os.scandir` and check
  covers by name (`scanner._walk`, `covers.find_folder_image`), mtimes within 0.01 s count as
  the same, and the "Scan:" log line says where the time went (`ScanResult.parts`); now 3–5 s.
  Fingerprints live in their own table (`fingerprints`; songs table 141→42 MB on the owner's
  library); Admin/Library/Mixes counts read the covering index `tracks_numbers`; Admin refreshes
  every 30 s, one at a time; numpy uses one maths thread (`shelf.one_maths_thread`, about half the
  CPU for the same answer); covers' sizes are kept (`cover_sizes`, `covers.size_of`, measured after
  scans) so Library health no longer reads every cover after a restart (was 272 s). **Library
  catalog** (`catalog.py`; spec `docs/superpowers/specs/2026-12-06-library-catalog-design.md`, plan
  `docs/superpowers/plans/2026-12-06-library-catalog.md`): one compact copy of the songs in memory
  (`Song`, `song["field"]` like a row; sound numbers as bytes) for Home, Mixes, Autoplay, radio,
  similar, suggestions, making a playlist and Blend; triggers count changes (`library_rev`) and
  stamp changed songs (`tracks.rev`, `db.CATALOG_FIELDS`), so a refresh reads one row when nothing
  changed (0.4 ms) and only the changed songs otherwise; restores drop it. Same answers on the
  owner's library copy (33 recorded, fixed time and seeds). Measured there: memory after Home and
  Mixes 562→431 MB (peak 697→434), Mixes 4.3→3.3 s CPU, Home 2.0→1.9 s; the catalog holds 53 MB.
  Targets missed (under 300 MB, half the CPU, catalog under 25 MB): the scoring loop over every
  song, not loading, is most of the CPU, and the sound numbers alone are 16 MB of the catalog.
  Also: Shelf's own 502 (MusicBrainz busy) is shown as its message instead of "Can't reach the
  server" and offline mode (`web/js/unreachable.js`); "Use the album's own" works while MusicBrainz
  is still being asked and says when there was nothing to undo (`hadFound`). After merging, the
  owner found the button left the album listed (a small own cover is still small) and kept seeing
  "MusicBrainz can't be reached": "Use the album's own" now keeps the album's cover as it is
  (`covers_kept`, by album key and cover source): Library health stops listing it under No cover or
  Small covers until its cover changes, Find covers skips it, picking a cover forgets it, and
  "List them again" (`DELETE /api/admin/covers-kept`) undoes them all. The "can't be reached"
  was MusicBrainz's 503 for more than one request a second: the cover dialog, Find covers and the
  ripper went around the gate the new-release checks used, so they collided. Every MusicBrainz
  request now goes through `releases.mb_fetch` (1.1 s apart, a busy answer waited out 2/5/8 s and
  tried again), and one that stays busy says so (503 "MusicBrainz is busy right now"). Cover
thumbnails are made once when several requests ask for the same one at once (`covers._making`,
one lock per thumbnail, unique temp names): the server's log had 1,090 "WinError 32" missing covers.
- **2.1.4 (released 2026-12-06): Server speed (Admin).** Owner asked for optimizations;
  most requests answered in ~2 ms on the Windows server, but three froze 0.4–1.8 s, even trivial
  ones: something holding up the event loop. `pauses.py` ticks on the loop every 50 ms; a watcher
  thread notices when it's 0.3 s late and records the loop's stack and what other threads were
  busy with (`sys._current_frames`). Requests over 1 s are listed too (the `timed` middleware).
  `GET /api/admin/pauses`; Admin → Server speed lists them, with "Copy details" (a dialog to
  copy by hand on plain http). In memory, the last 30 since start. Android's Admin is this page.
  Next: read what the owner's server records, then fix the cause. `tests/test_pauses.py`.
- **2.1.4 (released 2026-12-06): text travels compressed.** Nothing was gzipped: the app is
  970 KB (288 KB gzipped) and the JSON lists likewise. `compress.py` (outermost middleware)
  gzips only what's known to be text (text/*, JSON, JS, SVG, +json/+xml), level 6, bodies over
  128 KB off the loop; never a Range request, a 206, HEAD, event streams, or anything already
  encoded, so songs and seeking are untouched. ETags turn weak when packed (StaticFiles still
  answers 304). `tests/test_compress.py`.
- **2.1.4 (released 2026-12-06): Spin anyway.** Owner: at work the disc never turned, with
  Spinning disc on. The stylesheet stops it when the device asks for less motion (Windows with
  Animation effects off). Display now shows "Spin anyway" (`spinAnyway`, body `spin-anyway`) on
  such a device only; Spinning disc off still wins. Android the same when animations are off
  (`Settings.spinAnyway`; Disc.kt turns by the frame clock, which the animation scale doesn't
  stop). `tests/browser/spin_check.py`.
- **2.1.4 (released 2026-12-06): updates reach a page left open.** Owner: the desktop app
  "updated" but nothing new showed. Two causes: closing the window hides it in the tray, so the
  downloaded installer (which runs on quit) never ran; and the page kept the app it loaded days
  before, while new features come from the server. Desktop: the update notification (click) and
  the tray's "Restart to update to Shelf X" call `quitAndInstall` (updater.js `onReady`,
  `beforeInstall` lets the window close). Web: `freshness.js` asks `/api/ping` (on reconnect, back
  in view, a pause, every 10 min) and reloads once the server's version differs, with nothing
  playing here and the page untouched for 2 minutes (`tests/js/freshness.test.mjs`).
- **2.1.4 (released 2026-12-06): controllers in the Linux Flatpak.** The Flatpak saw no
  controller: it had only `--device=dri`, and Chromium finds gamepads through udev's data. It now
  has `--device=all` (Ubuntu's Flatpak in the release job is older than 1.15.6, which added
  `input`) and `--filesystem=/run/udev:ro`. Tried on the owner's PC (DualSense) with the same
  as an override. The .deb and other players need nothing.
- **2.1.3 (released 2026-12-04): controller support and console mode** (spec
  `docs/superpowers/specs/2026-12-02-controller-support-design.md`, incl. "Additions after the first
  build"; plan `docs/superpowers/plans/2026-12-02-controller-support.md`, incl. "Round 2"). Web, desktop
  players and Shelf Lite get the web code; Edge on Xbox and Lite are best effort, untested.
  **Files:** `js/padmap.js` (pure: snapshots to actions, hold-to-repeat 400 ms then 120 ms, dead zone
  0.5; `tests/js/padmap.test.mjs`), `js/spatial.js` (pure: nearest item in a direction, column rule,
  row ends, uneven last row; `tests/js/spatial.test.mjs`), `js/gamepad.js` (polls `getGamepads()` on
  rAF only while a pad is connected and the page visible; focus, one-stop containers, zones,
  buttons), `js/console.js` (console mode on/off rules, the Controller page `#/console-settings`),
  `js/osk.js` (the pop-up keyboard), console section of `style.css` under `body.console`. Checks:
  `tests/browser/console_check.py` (headless Chromium, stubbed `navigator.getGamepads`),
  `sealed_check.py` still guards the plugin seal.
  **Buttons (standard mapping):** left stick moves (first repeat 400 ms, then 120 ms); D-pad left/right
  seeks (`seekStep`, 10 s or 30 s), up/down volume 5 %; right stick scrolls under the focus; A
  activates (a text field opens the keyboard; a slider is grabbed, then the move control changes it,
  A or B lets go); B back (closes keyboard/menu/dialog/Now Playing first, else back in the app, else
  Home; never leaves Shelf; nothing on Home); X the item's menu (a card with no menu of its own lists
  what's inside); Y search + keyboard; Start play/pause; Select Now Playing open/close (focus returns
  to what it was); LB/RB previous/next; LT/RT jump about a screen among cards and rows. In menus,
  dialogs and the keyboard the D-pad moves too. With Settings "Move with: D-pad" the stick and D-pad
  swap roles everywhere.
  **Console mode (`body.console`):** on at the first button press or stick push, only when the window
  is wider than 760 px (narrower, the pad still moves focus and works the player but the layout stays
  the phone one); off on a mouse click, touch or non-modifier key; mouse movement alone doesn't; keeps
  the page; not remembered unless "Start in console mode"; the click that leaves it is swallowed (the
  layout changes under the pointer). Doubled input: clicks and keys within ~150 ms of a pad press, or
  while a pad button is held or a stick pushed (they can arrive before the next frame reads the pad),
  are treated as the pad's (no mode switch, not acted on twice), so Steam Input, JoyToKey and
  Android's WebView key events can stay on. "Pad in use" (pages move the focus to their first item
  for it) lasts 60 s after the last pad action, and ends at once on a mouse click or touch that isn't
  the pad's, or when console mode is left. Layout: the tab bar becomes a left rail
  (plus Podcasts and a Controller cog; fits at 720p), bigger text (nothing under ~20 px), a two-tone
  focus ring (4 px cobalt plus a light outer ring; a held slider doubles it), top bar, library
  sidebar, resizers, side panel and the player bar's extras hidden, Now Playing full screen and
  sideways (cover left, controls right, no scrolling at 1920x1080 or 1280x720), heavy pages
  (Admin, store, Requests, stats, Settings, playlist import/new) not linked. **Focus rules:**
  one stop per album/mix/playlist/artist/podcast card, the Home hero, the search top result and every
  song row (A opens or plays it, X its menu); the player bar is off the path; items that are
  invisible (opacity 0, hidden, zero size) are skipped; the rail is a zone entered only with Left from
  the left edge (Right returns to where you were); Left/Right at a row's end stay put; Up/Down keep
  to the column only as far as the next row; the first focus on a page is its main buttons (an
  album's Play, `.album-actions`) where it has them, else its first visible item (`#view`); after a
  right-stick scroll the next move starts from what's on screen. Plugin pages and
  panels are one item the focus passes over (view-only, the seal is kept); overlays never take focus.
  **Keyboard:** QWERTY rows, LT toggles capitals (stays on), RT swaps to a digits and
  `. - ' & / : @ _ ! ?` page, X backspace, Y space, Start done/search, LB/RB cursor, B closes (text
  kept), Select does nothing while it's open; Done sends the field's form when nothing took the Enter; typing fires `input` so live search works; number fields stay numbers; at most 40 % of a
  1280x800 window. **Controller page:** `padMove` (stick/dpad), `consoleStart`, `seekStep` (10/30, a
  number), a link to the Mixer; all per device in the app's settings storage.
  **Android (native):** `ui/ControllerKeys.kt` `padAction`: Start toggle, L1/R1 previous/next, Select
  Now Playing, Y search (D-pad, A and B stay Android's own); `Modifier.padFocus()` draws a 2 dp
  outline only in keyboard input mode; unit test `ControllerKeysTest`. No console layout on Android.
  **Also unreleased, Android:** a listen that couldn't be sent is kept with its time and sent later
  unless the server answered 404 or 422 (the song's gone); the app's log says why a listen wasn't
  sent (`Listen of <id> not sent (kept for later|dropped): …`, and "Sent N kept listens"); Private
  session's text now says what it does (still counts for you, hidden from others, not sent to
  Last.fm/ListenBrainz).
- **2.1.3 (released 2026-12-04): album versions first** (spec
  `docs/superpowers/specs/2026-12-03-album-versions-and-anchored-autoplay-design.md`; owner: "I keep
  getting live versions"). `versions.py` reads a song's version from its title's extra parts (a
  bracketed part not at the start, or after a spaced dash) and its album's title: `kind` → live
  ("(Live …)", "[Live]", "- Live …", "(Recorded Live)", "(BBC/Peel Session)"; "live" only as a
  performance: at the part's start or after a separator, alone or + at/in/from <place>, on <x>,
  a year, version/session/…; not "(Where We Live)", "(Live On)", "(Live in My Head)"; albums "Live",
  "Live!", "Live: …", "Live 1993", "Live at/in/from/on/after …", "Live and Dangerous/Loud/…" (not "Live
  and Let Die", "Live On", "Live, Laugh, Love"), "… Live" unless a verb ("Long Live", "Where We
  Live"), "in Concert"), demo ("Demo", "Rough Mix", "Alternate Take", "Outtake", "Rehearsal"; albums
  "… Demos"), remix ("… Remix", "… Mix" except the album-version mixes "Original/Album/Stereo/Mono/
  Radio/2018 Mix" and reissue remixes "2017 Remix", "Stereo/Mono Remix", "Steven Wilson Remix",
  "Dolby Atmos Mix", "Remixed 2009"; "Dub", "Extended/Club Version", a DJ mix's "(Mixed)"; albums
  "Remixes", judged on the album's own name so "Animals (2018 Remix)" isn't), acoustic ("Acoustic",
  "Unplugged", "Stripped"; albums "MTV Unplugged", "Acoustic", "… Acoustic", "Acoustic Sessions", not
  "Acoustic Soul"); remasters, edits and feat. aren't versions; a word in the song's own name isn't
  ("Live Forever"). Full-width brackets count (NFKC). `base` is the title without its
  version/remaster/feat. parts ("Song (Part 2)" stays its own song), folded in any script (Latin
  accents dropped, other scripts' marks kept: Unicode letters, digits and marks stay, so Hindi vowel
  signs and Thai tone marks count); `song_key` = first credited artist ("&"/"+" read as
  "and") + base; a title with no letters/digits or a generic one ("Intro", "Outro", "Interlude",
  "Skit", "Untitled", "Hidden/Bonus Track", with a number) is never the same song as another.
  `versions.info` works a song's kind and key out once per track id (while title/album/artist stay
  the same). `_recommend` (Autoplay, radio, daily mixes, Discover, Blends, playlist suggestions,
  Smart Shuffle): order = album versions that fit, versions that fit, then Autoplay's songs outside
  the fence (album versions first) (controller ruling, 2026-12-03: a fitting live song beats a jump
  to another genre); versions keep to the same per-album/per-artist/own-artist caps. Which kinds
  are fair game: `fair=` the songs the person chose (Autoplay: the anchor, else the seed; song
  radio: the seed, not its padding;), else `versions.common_kinds(mine)`, a kind more than half of
  `mine` is (a playlist of live songs; an artist's one live album doesn't count). One version per
  song, none of a song in `mine` or `taken` (Autoplay passes the whole queue and trail). Artist
  radio's own third: album versions first (unless most of theirs are another kind), each song
  once, and no other version of them in the rest. Autoplay keeps the order (`_version`/`_far`
  markers; its small-library top-up also a song once, versions last). Mood mixes keep their own
  one-version rule. No client change.
- **2.1.3 (released 2026-12-04): Autoplay stays near where you started** (same spec; owner:
  "switch to one genre and it slowly starts switching me to something else"; owner chose anchoring
  over a strict genre fence). `autoplay.fits` takes `anchor` (`autoplay.Anchor`: the chosen songs'
  mean energy, genres, genre words) and `sounds_like_anchor`; `near_anchor`: energy within
  `ANCHOR_REACH` 0.30 of the chosen songs (when both measured) as well as `ENERGY_STEP` 0.20 of the
  songs just played, and when the chosen songs have genres, a candidate with genres must share a
  genre or genre word with them or sound close to them (`sound.nearest` to the chosen songs ≥
  `ANCHOR_SOUND` 0.6), so "Hurt" can still lead to a quiet metal song that really sounds alike.
  Untagged songs pass the genre part. Songs that don't fit still come after all that fit. `similar`
  passes `anchor=chosen or [seed]` (old apps: the seed is the anchor).
- **2.1.4 (released 2026-12-06): Autoplay stays in the family, search finds the song typed**
  (spec `docs/superpowers/specs/2026-12-06-autoplay-and-search-tuning-design.md`, its
  "Calibration" section has the owner-library results; owner: Seger → Creedence, Smokie, Elvis,
  Cash, Fleetwood Mac; Snoop → Dre, Eminem, 50 Cent; Metallica → Linkin Park, Sabaton).
  `autoplay.specificity`: a genre/word held by > `COMMON_SHARE` 0.15 of artists with genres
  (only with ≥ 20 such artists, each real artist once: `artist_genre_sets` splits credits) is
  common: weighted 0.15 in `_recommend`, never lets a song past the fence or anchor.
  `artist_eras`/`era_key`: earliest album year (1920..now) per first credited artist; anchor era
  gap 15 years, 25 with a specific shared genre, 10 when the chosen songs have no specific genre.
  `autoplay.backed`: the fence follows genres ≥ 2 and ≥ 20% of the whole session's artists plus
  the chosen songs' (`followed` = context + queue). Sound no longer crosses genre fences (the
  2.1.3 `ANCHOR_SOUND` escape is gone); songs with no telling genre rank lower. `genres.song_genres`
  gives a shared credit each artist's MusicBrainz genres. Search: `searchrank.py` (`track_key`,
  `album_key`), `/api/search` ranks up to 1500 candidates: plain matches, not only via album, songs
  *by* the named artist, title fit, album version unless the search names a kind, plays, copies
  (hits), year. Known limits: Black Sabbath ("classic rock") can follow Seger; compilation-only
  artists get a late era. Server-side only: the apps use the same endpoints.
- **2.1.3 (released 2026-12-04): a private session still counts for you** (spec
  `docs/superpowers/specs/2026-12-03-private-session-counts-design.md`). The apps send listens and
  skips in a private session with `?private=1` (`plays.private`); they count for the listener
  (history, Home, stats/Wrapped, mixes, suggestions) and in anonymous totals (artist and album play
  counts); hidden from others: Friend activity, profiles, Blends, the artist page's "last played"
  (others see only shared plays), share links to smart playlists, and the shared co-listening model
  (`together.py`); plugins get nothing (no `song.played`/`song.started`/`song.paused`/`play.started`/
  `song.skipped`, history and `not_played_by` leave them out, and plugin pages and panels see nothing
  playing: `nowPlaying()` empty, no song/state events, web `privateSessionOf`, Android `pageEvents`; a
  Now Playing panel's `context.item` is null, web `nowPlayingItem`, and switching Private session opens
  the web's Now Playing panels anew); not scrobbled to ListenBrainz/Last.fm;
  the listener's own webhooks do get them (played, and Connect playing/paused; owner's call: a
  webhook is their own choice). Offline-kept plays keep the flag (web offline.js, Android
  `PlayOutbox` lines "id,at,1"). Web parity with Android's listen fix: a listen is kept on any failure
  except the server's 404/422 (`keepForLater` in offline.js, as Android's), and kept ones are sent after
  the next listen the server takes (and on reconnecting, as before); only listens actually sent are
  counted in "Added N songs…". `/api/session` says `features.privatePlays`; Android sends a
  private play or skip only to a server that says so (an older one would make it public), else
  nothing, as before. Home-row use is sent in a private session too (your own Home only).
- **2.1.3 (released 2026-12-04): fixes and Android shuffle.** Pages: `render()` takes a ticket
  (`newDraw`/`drawTicket` in util.js) as the address changes; each view checks it after its loads and
  stands down if another page opened since (Home redrawing for a new song, or an album's cover morph a
  frame late, no longer draws over Settings; `tests/browser/pages_check.py`). Android shuffle works as
  player.js: the decks use `UnshuffledShuffleOrder`, `QueueShuffle` puts the queue itself in a random
  order (playing song first) and back (songs added after), the queue can be dragged while shuffled,
  a new queue starts unshuffled, Shuffle buttons pass `SHUFFLE_ALL`; the order before is saved
  (`QueueSnapshot.original`) and sent over Connect. Smart shuffle on Android: the app's button sends
  `SHUFFLE_MODE_COMMAND` (off/on/smart), the service says it's on in the session extras, suggestions
  from `/api/suggest` one per three to come (`Track.smart`, sparkle, keep with a check); "smart" over
  Connect both ways. A heart in the Android notification (session media button preferences,
  `LIKE_COMMAND`, `LikeButton.kt`) toggles Favourites for the song playing.
- **2.1.2, toolkit 1.4** (released 2026-12-02 together with toolkit 1.3 below). Spec `docs/superpowers/specs/2026-12-01-plugin-permissions-and-sealed-pages-design.md` (its "Left to the builder" records the final CSP, covers, placements), plan `docs/superpowers/plans/2026-12-01-plugin-permissions-and-sealed-pages.md`. Owner's words: "I don't want anyone maliciously inserting code that can cause harm." **Part A, permissions:** `permissions = [...]` in plugin.toml (`history`, `my_music`, `playback`, `overlay`, `network`; `edit_library`, `import`, `outside_links` reserved, grant nothing; no key = legacy, gets the five frozen in `LEGACY_PERMISSIONS` (a permission added later is never handed to legacy plugins or old turn-ons), labelled "Made before permissions"); grants per (plugin, person) in `plugins/state.py`/`grants.py` (person 0 for server parts), a grant row on every turn-on; guarded `ctx` calls raise `PermissionError('<plugin> needs the "<name>" permission: add it to plugin.toml')`; approval dialog when turning on or installing (web, and native Android `PluginSettings`), "wants to: … Allow" rows after an update asks for more (keeps running with what was approved); unknown hooks/events skipped with "needs a newer Shelf: <name>" in the log, `supports()`, `toolkit_at_least()`, `ctx.toolkit`; `TOOLKIT = "1.4"`. The `theme.css` filter (`plugins/theme.py` `clean_css`): only `url(theme/…)` and `data:`, no `@import`, no `#` fragments, image functions strict; files at `/plugins/<id>/theme/`. **Part B, sealed pages:** pages load from signed links `/plugins/<id>/~<sig>/<path>` (`plugins/pagesign.py`: HMAC of person, plugin, expiry, 3600 s; the old plain address redirects), every answer under one carries `Content-Security-Policy: sandbox allow-scripts; …` (own files, `/js/shelf-page.js`, signed covers, `data:`/`blob:`, https only with `network`; an http origin also listed as https, for https proxies Shelf wasn't told to trust), HTML gets `<script src="/js/shelf-page.js">` first (after BOM, leading comments/XML prolog/bogus comments as the HTML tokenizer ends them, and doctype, so standards mode is kept). Frames are `sandbox="allow-scripts" allow="autoplay"`. The bridge: page side `web/js/shelf-page.js` (`window.shelf`: call, store, shared, nowPlaying, on, play/queue/pause/resume/next/previous/seek, history, like, addToPlaylist, open, openLink, message, close, cover, resize; old `fetch("/api/plugins/<id>/…")` mapped through it, other /api refused, in-memory localStorage stand-in), host side `web/js/bridge.js` (`mountPluginFrame`, MessagePort handshake, one hello per document, 20 calls/s, play once a second, approval bar, a guarded call re-asks frame info when it's over 30 s old and closes the frame (no report) when the plugin was turned off, webAdapter/androidAdapter, frames that load another document are removed and reported to `POST /api/plugin-frames/<id>/left` "left Shelf"). Server: `GET /api/plugin-frames/<id>?page=` (src, permissions, missing, coverSig), `/api/plugin-routes/<id>/…` (dispatch to the plugin's own routes only), `GET/PUT /api/plugin-store/<id>/<key>` (shared read-only; 1000 keys / 10 MB per person), `/api/plugin-covers/<album|song>/<id>?plugin=&sig=`, `/api/plugin-grants/<id>`; `Origin: null` refused on /api and /rest (except /api/ping); proxy sign-in refused for cross-site and sealed requests. Panels and sidebar: `@plugin.panel(on=album|playlist|artist|now_playing, title)`, `plugin.sidebar(title, page)`; `POST /api/plugin-screens/{on}` answers `panels` beside the overlay, `GET /api/plugin-sidebar`, `GET/PUT /api/plugin-panels/hidden`; web panels in `plugins.js` (160 px start, ≤60% of the height, ≤3 per screen in plugin-name order, lazy, "Hide on …" menu), sidebar entries in the desktop sidebar and the phone Library tab; Android loads `web/plugin-frame.html` (the bridge's host page with androidAdapter; `ShelfHost` is an androidx.webkit web message listener given only to the server's exact origin, never a JS interface, so sealed opaque-origin frames never get it; a 404 for the host page from an older server shows "This needs a newer Shelf server", overlays just close) for pages, panels, sidebar entries (Library places list) and overlays (no approval bar on overlays). `python -m shelf.plugins.check` fails network use without `network` (urllib.request, http.client, socket, requests, ssl, smtplib, ftplib, imaplib, poplib, xmlrpc.client, urllib3, httpx, aiohttp, websocket(s), socketserver, telnetlib, asyncio connections, `ctx.http`), unknown permissions/hooks/events, and pages that would leave Shelf (`location =`/`+=` bare or on window/document/self/top/parent/globalThis, `["location"] =`, `location.href =`, `location.assign/replace(`, `window.open(`, `top.location`, refresh `<meta>`, `<a target>`/`<area target>`/`<form action>`/`formaction` aimed at `http(s):` or `//`; not `song.location`, `let location`, `data-location`), and notes `/api/` addresses other than the plugin's own. Final-review fixes (2026-12-02): Admin → Plugins has the "wants to … Allow" row for server parts (approves row 0); the store page shows "It can" from the index's optional `permissions` (per version, else per plugin; nothing when absent; store.py passes it through); a server plugin's page never lists in `missing` what the server's grant lacks; sw.js never caches `/plugins/` (theme files aside) and drops copies an older one kept; the web's plugin entries carry a sign-out generation so a refresh in flight can't bring them back; the native app's embedded web settings (`?embed`) don't open plugin pages (no player there). Android: Settings → Plugins shows "It can: …"; session cookie `SameSite=Lax; HttpOnly` (+ `Secure` on https); `queue` with no songs found answers "None of those songs are in this library" like the web. Shelf Lite: `ShellCache` fetches and keeps only the shell's own files (`ShellPaths.isShell`: /, index.html, style.css, manifest, sw.js, whatsnew.json, js/ except shelf-page.js, fonts/, icons/, sounds/; tested by `android-lite/test/app/shelf/ShellPathsTest.java`, run by build.sh), purging older copies once; `ShelfAndroid` reaches every frame, so `changeServerWith(token)`/`mediaStateWith(token, json)` take a per-load token handed to the main frame (`window.shelfAndroidToken`, then `shelfNative.resend()`), and the old one-argument calls work only for pages without index.html's `shelf-android-token` meta tag (older servers). Guide: Permissions, Sealed pages and the bridge (with the bridge table), Panels and the sidebar, Working on older Shelf servers; SECURITY.md has a Plugins section. Checked in headless Chromium (`tests/browser/sealed_check.py`, and behind a TLS proxy once by hand); phone checks passed on the Redmi 2026-12-02 in the native app (approval dialog, album and Now Playing panels with song changes, sidebar page, album effect, Play from a page, refusals, and the seal inside the WebView); overlay tap-through, Shelf Lite and the older-server note weren't checked on a phone.
- **2.1.2** (released 2026-12-02): overlays when a page opens, toolkit 1.3 (owner, 2026-12-01: "trigger an effect as soon as I click on the playlist"). New personal hook `@plugin.screen_opened(on=album|playlist|artist)` (SCREEN_KINDS) gets the item and answers `{overlay}` or None. `GET /api/plugin-screens` → `{on: [...]}` (which kinds this person's plugins want; apps ask only for those), `POST /api/plugin-screens/{on}` `{id|name}` → `{plugin, overlay}` or `{}` (404 for things the person can't see; `seams.screen_answer` asks side by side with the provider limit, a failing plugin plays nothing). Web: `pluginScreenOpened(route)` from `render()` only when the address changes (not on redraws), plays only if still on that page and visible. Android: `LaunchedEffect(entry?.id)` in AppNav for `album/{id}`, `playlist/{id}`, `artist/{name}`; Android overlays now also close when you go to another page (`overlayOn` = the back-stack entry they play over). The Flip Side 0.4.0 (toolkit >=1.3): setting `when` (When I open it, default / When it starts playing / Both / Never), the same item never twice within 60 s (`shown` in the store; menu entries mark it too).
- **2.1.1** (2026-11-30): overlays on cue, toolkit 1.2 (owner, 2026-11-30: "play the overlay set on a playlist without triggering it myself"). New personal event `play.started`: the Connect hub's `on_play(track, device, context)` (beside `on_change`, `app.state.make_hub`) feeds `seams.Cues`, which fires when the playing context (`state.context.href`, parsed by `seams.played_from` into `{album|playlist|artist}`; mixes/radio/search don't count) differs from the last song's, or a new song of the same thing starts after 10 quiet minutes; the next song or a resume isn't a start. `Events.play_started` looks up the item off the event loop (album, `playlist_for` the person, or `{name}`) and sends `{from, label, item, song, device}`. New `ctx.actions.overlay(page)` → `Hub.overlay`: only the active (playing) device, at most one a minute per person (`Hub.OVERLAY_GAP`), message `{type: overlay, plugin, page}`; web `connect.js` shows it only when the tab is visible, Android `ConnectClient.overlays` → AppNav shows `PluginOverlay` only when RESUMED. `testing.FakeActions.overlays`. The Flip Side 0.3.0 (toolkit >=1.2) plays an item's own effect when it starts (setting `auto`, on by default); 0.2.0 stays for older servers.
- **2.1.0** (2026-11-30): plugin overlays, toolkit 1.1 (spec docs/superpowers/specs/2026-11-30-plugin-overlays-design.md). A menu answer may add `open` (`{album: id}`, `{playlist: id}` or `{artist: name}`, checked by `seams._open`) and `overlay` (one of the plugin's pages, checked like `page`); `page` stays the fallback for older apps. Overlays are clicked through (owner, 2026-11-30): web `js/overlay.js` `showOverlay` is a see-through same-origin iframe with `pointer-events: none` (z-index 85: over menus, under toasts), only its ✕ takes clicks; it closes on the page's `parent.postMessage("shelf:overlay-done")` from that iframe only, ✕, Esc, a later address change (not the one `open` made) and after 30 s, fading 400 ms (checked in headless Chromium, including `elementFromPoint` going through). Android `ui/web/PluginOverlay.kt` is a native `FrameLayout` on `android.R.id.content` above the ComposeView (a Compose overlay would swallow touches), whose WebView returns false from `dispatchTouchEvent`; it loads a wrapper page (`overlayWrapper`) framing the plugin page so `parent.postMessage` reaches `ShelfOverlay.done()`; ✕, Back and 30 s close it. Touch-through on a phone not yet checked. The Flip Side 0.2.0 (its own repo, `/var/mnt/nas/Projects/Shelf plugins/flip-side`; handed to the owner in ~/Downloads/flip-side to submit) uses it: `pages/overlay.html` over the real screen, effects shared in `pages/effects.js`, a Choose an effect… entry.
- **2.0.1** (never released on its own; shipped in 2.1.0): the watch folder never deletes anything, and skips a watch folder that overlaps a music folder (`watch.overlaps`, checked on every pass; `place_audio`/`place_image`/`place_zip` `keep=True`).
- **2.0.0** (2026-11-30): plugins (stages 1–4) and the plugin store; earlier "unreleased" notes below now shipped in it: the Android app keeps listens made offline and sends them later with their time (`PlayOutbox`, as the web's offline.js), plugins designed (docs/superpowers/specs/2026-11-29-plugins-design.md) and stage 1 built, developer mode only (src/shelf/plugins/: manifest, state, toolkit, host, seams, library, jobs/runner, testing; web plugins.js; examples in plugins/examples/; the apps still say Coming soon until a plugin is on). Stage 2 (apps) built too: menu actions (`@plugin.menu_action`, `/api/plugin-actions`), `ctx.actions.message` (Connect hub notices), themes (`theme.toml` colour sets + optional `theme.css`, `/api/plugin-themes`, chosen per device in Display; Midnight example); Android draws plugin rows/cards/sections (PluginRows.kt), Settings → Plugins with native forms (PluginSettings.kt), menu actions (song menu; a ✨ button on album, artist and playlist pages, `PluginActionsButton` via `LocalPluginMenus`), notices as snackbars (each once: `ConnectClient.notices` SharedFlow), theme colours (ShelfColors.from; the kept theme refreshed from the server at start and dropped when its plugin is gone, `freshPluginTheme`). A blank page from a plugin means its index.html; two rows with one title get their own keys. Stage 3 (store) built: `plugins/store.py` reads the store's `index.json` (config `plugin_store_url`, env `SHELF_PLUGIN_STORE`; default the `Spinjitsudoom/shelf-plugins` repo's raw main, which doesn't exist yet: owner to OK creating it), offers the newest version whose toolkit fits, installs only listed versions whose SHA-256 matches (safe unzip: no absolute paths, `..` or links, 2,000 files / 200 MB), into `plugins/<id>/<version>/` with no restart; a fresh install is on for the server; updates load the new version then delete the old (a broken update keeps the old); remove (optionally with its data); checks every 6 h and installs updates by themselves if the admin chose (`plugins_auto_update`). Endpoints `/api/admin/plugins/store`, `…/store/{id}/install`, `…/store/auto-update`, `DELETE /api/admin/plugins/{id}?data=1`. Each person installs store plugins for themselves (owner, 2026-11-30): `/api/plugins/store` (listing with `mine`/`everyone`), `POST /api/plugins/store/{id}/install` (reuses the server's files when someone has it), `DELETE …/{id}/mine` (the last person out deletes the files, settings kept); plugins with server parts are admin-only (learnt on first download, meta `plugins_for_everyone`); admin switch `plugins_people_install` (on by default); store plugins in Settings have Remove instead of a switch, themes are each person's; Android Settings → Plugins has Remove and "Open the plugin store" (web view `?embed#/store`). The store is its own page, `#/store` (web `storeView`, admins only): a grid of plugin cards with search, All/Installed/Updates and tag chips; `#/store/<id>` shows one plugin (icon, author and avatar, Official, what it uses, the settings it asks for, version/date/size) with Install/Update/Remove. Admin → Plugins keeps the installed plugins, updates by themselves and developer mode, with an "Open the plugin store" button; Android reaches it through its Admin web page. Settings → Plugins says "No plugins yet" instead of Coming soon (web and Android). `python -m shelf.plugins.check <folder>`: the store's checker (manifest, loads, its tests; notes risky imports/calls for the reviewer). `store/` is the seed of the store repository (README, PR check and publish workflows, issue form, `tools/publish.py` building deterministic zips + index.json; tested in tests/test_store_publish.py). Android also loads server-relative plugin card images, and plugin form edits survive scrolling Settings. Stage 4 in-repo parts built: developer guide `docs/plugins/guide.md`, toolkit reference `docs/plugins/reference.md` generated by `python -m shelf.plugins.reference` (a test keeps it current), starter plugin `plugins/template/my-plugin` (Home row, menu entry, route + page, tests; tested inside Shelf too), `testing.fake_context` records actions in `ctx.done`. Still to do with the owner's OK: create the store and template repositories on GitHub, a store page on the owner's site, announce. **1.0.13** (2026-11-30): Mac player (`desktop-mac` job: universal dmg and a zip of Shelf.app, ad-hoc signed, `npm test` + a launch check in CI; menu-bar template icon, Edit menu, Dock reopens; updates: `updater.macCheck` downloads the dmg to Downloads and opens it, `updates-core.js` tested with `node --test desktop/test`; no Mac server, owner's call). Native Android level with the web (owner's standing rule, 2026-11-29): Autoplay sends anchor/trail/queued and takes 10 (`Autoplay.kt` `autoplayContext`, queue items marked `shelf.autoplay`); search has a top result (`TopResult.kt`, the web's rule), filter chips, playlists and profiles, recent things opened; `ProfileScreen` (`user/{id}`, the web's address) from search, People and Settings; Settings in the web's groups with "This device only", Connected apps opening the web Settings at `#/settings?g=apps`. Autoplay drifts slowly (`autoplay.py`, `/api/tracks/{id}/similar?anchor=&trail=&queued=`): matched to the last 3 songs you chose plus the last 4 played; the fence follows the feel: a measured song fits when its energy (`sound.energy`) is within 0.20 of the songs just played, whatever its genre (genre only nudges); unmeasured songs use the genre fence (shared genre or genre word, or sounds very alike); songs outside it come after all that fits; skips your last 48 h of plays and queued songs; artists heard lately score lower; no artist twice within 4 songs; web and Android take 10 at a time. The top bar's search box drops down a list on every page (`searchdrop.js`; Enter or a suggested search opens the Search page): suggested searches (your Enter-searches in localStorage `searchQueries`, then library names starting with the words), then the top result and a few songs/artists/albums/playlists/people/podcasts; ↑/↓, Enter, Esc; + adds a song to the queue; recent searches when empty; an ✕ clears; `/` focuses it. Settings and Admin are grouped (`settingsnav.js`: `shell`/`group`/`wire`; a side menu that follows the scroll, chips on phones, a search box that filters rows; groups say "This device only"; admin redraws only the groups so the search survives refreshes). Spotify-style search (web `searchView`: filter chips with `&f=`, Top result, 4 songs beside it, rows of artists/albums/playlists/profiles, recent searches in localStorage, Browse tiles of your mixes); `/api/search` also returns `playlists` (yours + public/collaborative, by name, description or owner) and `people`; profile pages `#/user/{id}` (`/api/profile/{id}`: public playlists, and top artists/songs this month when they share listening), linked from Friend activity and the account menu (Profile); artist names in song rows, the queue and the player bar are links (title → album; on phones taps still play/open); desktop tray + start-on-login + close/minimise to tray (Flatpak gains StatusNotifierWatcher + xdg-config/autostart). CD ripping on Windows servers (`ripper.device()`/`paranoia()`/`windows_*`, cd-paranoia bundled in `cdparanoia\`, release.yml checks the installed copy against a mounted disc image); release notes and README no longer say tempo/key is missing on Windows. Not yet tried with a real audio CD on Windows. **1.0.12** (2026-11-23): a song played from search plays on its own, then Autoplay (web `ctx.context.single` + `playList(..., {autoplay})`, Android SearchScreen); Autoplay (`/api/tracks/{id}/similar`) picks like song radio (`_goes_with`), other albums first; recommendations also tie genres sharing a word (`genres.words`) and the same era; compose.yaml and compose.zimaos.yaml attached to releases. **1.0.11** (2026-11-22): mood mixes use genres (moods.GENRES lean table), cohesion to the best fits, softer key/tempo, best fits first, one version per song; artist About/photo from one batched Wikipedia query (redirects, Wikidata photo, thumbnail first, old misses retried; artists.LOOKUP); Android Show all next to an artist's releases; native Android app checks for updates when it comes to the front (at most every 6 h; MIUI rarely runs the background job), and the background job no longer skips early runs (`Updater.JOB_GAP`). **1.0.10** (2026-11-19): Android artist page filters releases (Popular/Albums/Singles and EPs/Compilations chips, ArtistScreen.kt); playlist imports keep to the song's artist (no same-named songs by others), skip covers/karaoke/tribute videos unless on the artist's own channel, and an artist's name no longer counts as their song of that name ("Green Day - She") (`imports.py`). **1.0.9** (2026-11-16): band names like "Bob Marley & The Wailers" and "Mumford & Sons" stay one artist (`credits._groups`). **1.0.8** (2026-11-16): Discord/Slack webhooks get chat messages (`webhooks.style`/`message`; Discord answered 400 to plain JSON), search results no longer stuck behind the page placeholder when search is slow (main.js render; reproduced and checked in headless Chromium), search index built at startup. **1.0.7** (2026-11-16): fuzzy search, spelling mistakes and band nicknames (`fuzzy.py`; server tests, tried on the local library). **1.0.6** (2026-11-15): converted streams carry the song's
  length (Android's bar no longer sits at 0:00 on mobile data, and a dropped connection no longer
  stalls or restarts the song; the bar's fallback checked on the Redmi). **1.0.5** (2026-11-14): imported playlists keep missing
  songs (marked missing, filled in by a scan) and request their albums (web checked in headless
  Chromium, Android compiles + unit tests, not tried on the Redmi). **1.0.4** (2026-11-13, hotfix): https trusts certifi's authorities as well as the system's (`trust.py`, installed in `shelf.main`; Windows lacked ISRG Root X2, so Cover Art Archive covers failed). **1.0.3** (2026-11-13): request covers retried after slow answers (only a real 404 is remembered a week), artist photos on artist requests. **1.0.2** (2026-11-13) fixed what a code review found (measuring held up scans, ffmpeg stalls, proxy sign-in for Connect and email names). **1.0.1** (2026-11-13) shipped complete Subsonic/OpenSubsonic support (see Admin and operations), API keys in Settings,
  big-library speed and memory work, a Docker image (`Dockerfile`, `compose.yaml`, `compose.zimaos.yaml` (ZimaOS/CasaOS App Store), `docker/config.toml`,
  `.github/workflows/docker.yml` publishes amd64+arm64 to ghcr.io/spinjitsudoom/shelf on release tags; guide in
  docs/docker.md; ARM builds skip Essentia and use the dsp engine; ~1.2 GB, mostly Debian's ffmpeg),
  sign-in through a reverse proxy (`proxyauth.py`: `proxy_user_header` + `proxy_trusted`, believed only from the
  connecting address, noted before X-Forwarded-For is applied by `proxyauth.wrap` in `shelf.main`; new names get
  accounts; also Subsonic requests with no credentials), Subsonic music folders (`musicFolderId` on artists,
  indexes, album lists, random, by genre, search), and nosniff + referrer-policy headers on every response,
  hardening from a review: Subsonic createUser/updateUser/deleteUser/changePassword need the account's own
  password (`p=`) or the proxy, never an app password or API key (`Params.signed_in_with`); ids too big for
  SQLite are "not found" (Subsonic and a FastAPI OverflowError handler); getAvatar doesn't reveal who exists;
  tests/test_fuzz.py throws junk at every Subsonic call and the main web pages; SECURITY.md. Checked
  2026-11-12 against the OpenSubsonic OpenAPI schemas (opensubsonic/open-subsonic-api, openapi/): all 45
  read calls tried match (a throwaway jsonschema script, not in the repo), and the admin's "Measuring songs" setting (any time / only at night / never,
  `background.py`; measuring runs under a `background.Turn`, which ends a run when a scan is wanted, the scan
  interval is up, the hours end or the server stops, so scans are never held up; the rest is measured next run).
- **Scale (measured 2026-11-12 on a made-up 100,000-song library, fully "measured"):** full scan 23 s, unchanged
  rescan 2.5 s; every page under 0.6 s except the first Mixes of the day (5 s, made ahead of time in the
  background by `_warm_mixes`) and first Home of the day (1.4 s). Peak memory ~500 MB (was ~890): whole-library
  queries use `db.TRACK_COLUMNS` (every column but `fp`, the 2 KB duplicate fingerprint; tests/test_scale.py
  keeps it in step with the table). The "sounds like" matrix is kept once (`sound.library_vectors`).
- **Home doesn't wait (2026-12-21, 2.1.7):** on the owner's 65,811-song server, Home and mixes took 37 s
  together when remade from nothing. Now mixes out of date only because of the day or the library are
  served as they were while new ones are made behind them (`_made_for_you`; the person's own likes,
  turned-down songs and genre picks still remake them before answering); `_warm_mixes` also wakes after
  every scan and measuring run (`Scanner.after_scan`, `after_measuring`) and warms Home too; mixes move
  every tenth of the library measured (`mixes.measured_stamp`, was every 500 songs) and every ~2% of the
  library (`mixes.library_stamp`, which used to be about 50 for any library over 2,500 songs). Web and
  Android draw Home first and fill "Made for you" in when the mixes come (three pulsing blank tapes meanwhile).
  Generator and benchmark scripts were throwaway (scratchpad), not in the repo. 1.0.0 (2026-11-12) shipped Your Episodes, episode downloads, Request music on Home, tabs going back to their first page and a Back button that never goes missing.
