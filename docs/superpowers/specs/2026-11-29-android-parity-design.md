# Android at the same level as the web and desktop apps — design

Approved by the owner on 2026-11-29 ("lets do it"). Standing rule from now on: every web or
desktop feature and fix also goes into the native Android app (`android/`, app.shelf).

## What's missing on Android (from 2026-11-29's web work)

| Web | Android today |
|---|---|
| Autoplay sends the songs you chose, the last 4 played and the queue; 10 at a time | asks for 40 with the song only; queue items don't say which came from Autoplay |
| Search: playlists and profiles, top result, filter chips, recent searches with things opened | artists, albums, songs, podcasts as plain lists; recent searches as words only |
| Profile pages (`#/user/{id}`, `/api/profile/{id}`) | none |
| Settings in groups (web order) with "This device only" | six other groups, no labels; no ListenBrainz/Last.fm/other apps/API keys |

Already level: artist names in Now Playing are links. Not applicable on a phone: the top-bar
search dropdown (the Search screen already shows results as you type), the desktop tray and
start-on-login settings.

## Approach

One way fits: native Compose screens and Kotlin code mirroring the web behaviour, using the
server endpoints that already exist. (A web view for search or profiles would undo the native
app's point.) Connected-app settings, which Android never had, open the web Settings page in
the app's web view at that group, as the admin dashboard already does.

## Design

1. **Autoplay.** Queue items carry an `autoplay` mark (MediaItem extras). When the last song
   starts, Android sends anchor (last 3 non-Autoplay songs up to the current one), trail (last
   4 up to the current one) and queued (last 200) to `/api/tracks/{id}/similar?limit=10`, and
   adds up to 10 new songs marked as Autoplay.
2. **Search.** Results gain playlists (yours, public and collaborative) and profiles. A top
   result card leads (same rule as the web's `topResult`: library first; exact name beats
   name-starts-with beats a word starting with it; playlists/people/podcasts only on an exact
   name or when the library matched nothing by name). Filter chips: All, Songs, Artists,
   Albums, Playlists, Profiles, Podcasts (only those with results, plus All). "All" shows the
   top result, 4 songs, then each kind; a chip shows that kind in full. Recent searches keep
   things you opened (artist, album, playlist, profile, podcast, song) as well as words.
3. **Profiles.** A screen `profile/{id}`: name and disc, public playlists count, Make a Blend
   (when they share listening and it isn't you), top artists and top songs this month, public
   playlists. Reached from search, from Friend activity names, and a Profile row in Settings.
4. **Settings.** Groups in the web's order: Account (signed in, Profile, server, admin, sign
   out), Privacy and sharing, Connected apps (opens the web Settings at that group), Audio
   quality, Playback, Sound, Downloads, Display, This device, About. Groups that only affect
   this phone say "This device only". No search box (the phone list is short). The web
   Settings page learns `#/settings?g=<group>` to open at a group.

## Not changing

Shelf Lite (it shows the web app, so it has all of this already); server endpoints (all
exist); desktop-only settings.

## Tests

Unit: the Autoplay context from a queue; the top-result rule; the new JSON fields parse.
Compose (Robolectric): search shows a playlist and a profile, chips filter, a profile screen
shows playlists and top songs. Then a build installed on the Redmi for the owner to try.
