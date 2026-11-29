# Android Parity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The native Android app gets the web's new Autoplay context, search (playlists, profiles, top result, chips, recent items), profile pages and grouped Settings.

**Architecture:** Pure Kotlin functions for the logic (Autoplay context, top result) with unit tests; Compose screens for search, profile and settings with Robolectric tests; data models extended for the server's existing JSON.

**Tech Stack:** Kotlin, Jetpack Compose, Media3, kotlinx.serialization, OkHttp; JUnit + Robolectric 4.17.

**Spec:** `docs/superpowers/specs/2026-11-29-android-parity-design.md`

## Global Constraints

- Build/test: `cd android && JAVA_HOME=~/.local/share/android-build/jdk sh gradlew testDebugUnitTest` (never with `-Ppreview`).
- Autoplay: anchor = last 3 non-Autoplay songs up to the current one; trail = last 4 up to the current one; queued = last 200; limit 10.
- Filter chip labels and order: All, Songs, Artists, Albums, Playlists, Profiles, Podcasts.
- Settings group order: Account, Privacy and sharing, Connected apps, Audio quality, Playback, Sound, Downloads, Display, This device, About; device-only groups say "This device only".
- Copy follows the app's plain style (no jargon); British spellings as elsewhere in the app ("Favourites", "Minimise").

## Review Focus

- Old queue items restored from disk (QueueStore) have no `autoplay` mark: they count as chosen, never crash.
- Podcast episodes in the queue: excluded from anchor/trail ids.
- A server older than this (no `playlists`/`people` in search, no `/api/profile`): search still works; the profile screen shows an error, not a crash.
- Search results arriving after the query changed: never shown for the wrong words (existing ViewModel rule kept).
- A profile with nothing shared: an empty-state line, not a blank screen.

---

### Task 1: Autoplay context

**Files:**
- Modify: `android/app/src/main/java/app/shelf/playback/Autoplay.kt`, `playback/MediaItems.kt`, `playback/PlaybackService.kt` (`autoplayIfLast`), `data/ShelfApi.kt` (`similar`)
- Test: `android/app/src/test/java/app/shelf/playback/AutoplayTest.kt`

**Interfaces:**
- Produces: `data class AutoplayContext(val anchor: List<Int>, val trail: List<Int>, val queued: List<Int>)`; `fun autoplayContext(items: List<QueueSong>, current: Int): AutoplayContext` where `data class QueueSong(val id: Int, val autoplay: Boolean, val episode: Boolean)`; `autoplayPick(...)` takes 10; `ShelfApi.similar(id: Int, ctx: AutoplayContext? = null, limit: Int = 10)`; `MediaItem.isAutoplay(): Boolean`; `playableItem(track, context, autoplay = false)`.

- [ ] Tests: `contextFromQueue` (anchor skips autoplay and episodes, last 3; trail last 4 up to current; queued last 200), `picksTen`.
- [ ] Run, see them fail (unresolved `autoplayContext`).
- [ ] Implement; mark Autoplay items in extras (key `autoplay`); `autoplayIfLast` builds the context from the player's items and calls `similar(seed.id, ctx)`.
- [ ] Run AutoplayTest and MediaItemsTest: pass. Commit.

### Task 2: Models and API

**Files:**
- Modify: `data/Models.kt`, `data/ShelfApi.kt`
- Test: `android/app/src/test/java/app/shelf/data/ShelfApiTest.kt`

**Interfaces:**
- Produces: `PlaylistSummary` gains `mine: Boolean = true, shared: Int = 0, owner: Owner? = null` (`@Serializable data class Owner(val id: Int, val username: String)`); `SearchArtist` gains `coverAlbumId: Int? = null, cover: String? = null`; `SearchResults` gains `playlists: List<PlaylistSummary> = emptyList(), people: List<SearchPerson> = emptyList()` (`SearchPerson(id, username, playlists: Int = 0)`), and `isEmpty` counts them; `@Serializable data class Profile(val id: Int, val username: String, val isMe: Boolean = false, val sharesListening: Boolean = false, val canBlend: Boolean = false, val playlists: List<PlaylistSummary> = emptyList(), val topArtists: List<ArtistSummary> = emptyList(), val topTracks: List<Track> = emptyList())`; `ShelfApi.profile(id: Int): Profile`.

- [ ] Test `searchReadsPlaylistsAndPeople` and `profileParses` against JSON copied from the server's real answers (fields as in `app.py` `/api/search`, `/api/profile/{id}`).
- [ ] Fail, implement, pass, commit.

### Task 3: Top result and search screen

**Files:**
- Create: `ui/search/TopResult.kt`
- Modify: `ui/search/SearchScreen.kt`, `ui/AppNav.kt` (pass `onPlaylist`, `onProfile`)
- Test: `ui/search/TopResultTest.kt`, `ui/search/SearchScreenTest.kt`

**Interfaces:**
- Produces: `sealed interface Found` with `FoundArtist(SearchArtist)`, `FoundTrack(Track)`, `FoundAlbum(Album)`, `FoundPlaylist(PlaylistSummary)`, `FoundPerson(SearchPerson)`, `FoundPodcast(PodcastShow)`; `fun topResult(r: SearchResults, q: String): Found?` (the web's rule, see spec item 2); `SearchScreen(..., onPlaylist: (Int) -> Unit = {}, onProfile: (Int) -> Unit = {})`. Recent items stored in the existing `search` prefs as JSON lines under key `recentItems` (max 12), words stay under `recent`.

- [ ] TopResultTest: `artistBeatsPlaylistOnPrefix` ("monk": Arctic Monkeys over "Monkey business"), `exactPersonWins` ("etienne" when the library matches nothing by name), `nothing` → null.
- [ ] SearchScreenTest: `showsPlaylistsAndProfiles` (fake server answering with one playlist and one person; both sections show; tapping the person calls onProfile), `chipShowsOnlySongs`.
- [ ] Fail, implement (top result card, chips row, sections, recent items), pass, commit.

### Task 4: Profile screen

**Files:**
- Create: `ui/browse/ProfileScreen.kt`
- Modify: `ui/AppNav.kt` (`Routes.profile(id)`, `composable("profile/{id}")`), `ui/browse/PeopleScreen.kt` (names open the profile), `ui/settings/SettingsScreen.kt` (Profile button in Account)
- Test: `ui/browse/BrowseScreensTest.kt`

**Interfaces:**
- Consumes: `ShelfApi.profile` (Task 2).
- Produces: `ProfileScreen(id: Int, api: ShelfApi, onPlay, onPlaylist: (Int) -> Unit, onArtist: (String) -> Unit, onBlend: (Int) -> Unit, onBack: () -> Unit, signedOut: SignedOutHandler)`.

- [ ] Test `profileShowsPlaylistsAndTopSongs` and `emptyProfileSaysSo`.
- [ ] Fail, implement, pass, commit.

### Task 5: Settings in the web's groups

**Files:**
- Modify: `ui/settings/SettingsScreen.kt`, `ui/AppNav.kt` (route `web/settings/{group}`), `src/shelf/web/js/views.js` (`#/settings?g=` opens that group), `src/shelf/web/sw.js`
- Test: Compose test in `ui/settings/SettingsScreenTest.kt` (new): group titles appear in order; "This device only" on Playback.

- [ ] Test, fail, regroup (Section gains a `scope` label), Connected apps row opens `?embed#/settings?g=apps`, web reads `g` and jumps to the group; pass; commit.

### Task 6: Build, install, docs

- [ ] Full unit suite: `sh gradlew testDebugUnitTest` → BUILD SUCCESSFUL.
- [ ] `sh gradlew assembleRelease`, install on the Redmi (`adb -s d44407270407 install -r …`; the owner taps Install).
- [ ] FEATURES.md "Unreleased on main" line; commit and push.
