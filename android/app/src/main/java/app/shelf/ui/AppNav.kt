package app.shelf.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import androidx.activity.compose.BackHandler
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import kotlinx.coroutines.launch
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.background
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.shelf.AppContainer
import app.shelf.playback.PlayerConnection
import app.shelf.playback.PlayerUi
import app.shelf.ui.player.MiniPlayer
import app.shelf.ui.player.NowPlayingScreen
import app.shelf.data.LibrarySource
import app.shelf.ui.browse.AlbumScreen
import app.shelf.ui.browse.ArtistScreen
import app.shelf.ui.browse.PodcastScreen
import app.shelf.ui.browse.PodcastsScreen
import app.shelf.ui.browse.FavouritesScreen
import app.shelf.ui.browse.HomeScreen
import app.shelf.ui.browse.LibraryScreen
import app.shelf.ui.browse.MixScreen
import app.shelf.ui.browse.OnPlay
import app.shelf.ui.browse.PlaylistScreen
import app.shelf.R
import app.shelf.ui.theme.Shelf

/** A screen that finds the sign-in no longer works calls this (back to sign-in, same server). */
fun interface SignedOutHandler { fun signedOut() }

object Routes {
    const val HOME = "home"
    const val LIBRARY = "library"
    const val FAVOURITES = "favourites"
    const val SETTINGS = "settings"
    const val SEARCH = "search"
    const val ADMIN = "web/admin"
    const val REQUESTS = "web/requests"
    const val STORE = "web/store"  // the plugin store: the server's page, in the app
    const val CONNECTED_APPS = "web/settings/apps"
    const val EQUALIZER = "settings/eq"
    const val PEOPLE = "people"
    const val STATS = "stats"
    const val PODCASTS = "podcasts"
    const val EPISODES = "episodes"
    fun podcast(id: Int) = "podcast/$id"
    fun wrapped(year: Int) = "wrapped/$year"
    fun blend(id: Int) = "blend/$id"
    fun album(id: Int) = "album/$id"
    fun artist(name: String) = "artist/${android.net.Uri.encode(name)}"
    fun playlist(id: Int) = "playlist/$id"
    fun profile(id: Int) = "user/$id"
    /** A plugin page's address on the server, `plugins/<id>/<page>`, each part encoded. */
    fun pluginFile(id: String, page: String) = "plugins/${android.net.Uri.encode(id)}/" +
        page.trimStart('/').ifBlank { "index.html" }.split('/').joinToString("/") { android.net.Uri.encode(it) }
    fun pluginPage(id: String, page: String) = "web/plugin/${android.net.Uri.encode(id)}/${android.net.Uri.encode(page.trimStart('/').ifBlank { "index.html" })}" // blank is its index
    fun mix(key: String) = "mix/${android.net.Uri.encode(key)}"
    const val MADE = "made"
    const val RELEASES = "web/releases"
    /** A genre's page, a decade's, or both: the web's addresses (#/genre/rock?decade=1990, #/decade/1990). */
    fun genre(genre: String?, decade: Int?) = if (genre == null) "decade/$decade"
        else "genre/${android.net.Uri.encode(genre)}" + (decade?.let { "?decade=$it" } ?: "")
    fun trackRadio(id: Int) = "radio/track/$id"
    fun artistRadio(name: String) = "radio/artist/${android.net.Uri.encode(name)}"
}

private data class Tab(val route: String, val label: String, val icon: Int)
private val TABS = listOf(Tab(Routes.HOME, "Home", R.drawable.ic_home), Tab(Routes.SEARCH, "Search", R.drawable.ic_search), Tab(Routes.LIBRARY, "Library", R.drawable.ic_library))

/** The signed-in app: screens, the mini player above the bottom bar, and the bar itself. */
@Composable
fun AppNav(container: AppContainer, signedOut: SignedOutHandler, player: PlayerConnection? = null,
           onChangeServer: () -> Unit = {}, onSignOut: () -> Unit = {}) {
    val source: LibrarySource = remember(container.api) { container.api?.let { app.shelf.downloads.OfflineSource(it, container.downloads.index) } } ?: return
    val nav = rememberNavController()
    val playing by (player?.state ?: kotlinx.coroutines.flow.MutableStateFlow(PlayerUi())).collectAsStateWithLifecycle()
    var nowPlaying by rememberSaveable { mutableStateOf(false) }
    var overlay by remember { mutableStateOf<Pair<String, String>?>(null) } // a plugin overlay (plugin, page) playing over the app
    var overlayOn by remember { mutableStateOf<String?>(null) } // the page it plays over: going elsewhere closes it
    fun showOverlay(plugin: String, page: String) { overlay = plugin to page; overlayOn = nav.currentBackStackEntry?.id }
    val onPlay: OnPlay = { tracks, index, ctx -> player?.play(tracks, index, ctx) }
    val cover = { t: app.shelf.data.Track -> source.coverUrl(t.albumId, t.cover, 160) }
    BackHandler(enabled = nowPlaying) { nowPlaying = false }
    val snackbar = remember { androidx.compose.material3.SnackbarHostState() }
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    val say: (String) -> Unit = { msg -> scope.launch { snackbar.currentSnackbarData?.dismiss(); snackbar.showSnackbar(msg) } }
    val likes by container.likes.ids.collectAsStateWithLifecycle()
    val connectUi by container.connect.ui.collectAsStateWithLifecycle()
    val playingOn = if (connectUi.remote) connectUi.activeDevice?.name?.ifBlank { "Web browser" } else null
    var devicesOpen by remember { mutableStateOf(false) }
    val sleepState by container.sleep.state.collectAsStateWithLifecycle()
    var sleepOpen by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { container.likes.refresh() }
    // On plain http from the internet, and the server has a secure address: move there.
    LaunchedEffect(Unit) { container.moveToSecure()?.let { say("Shelf now connects securely, at ${it.removePrefix("https://")}") } }
    LaunchedEffect(container.store.token) { container.connect.nudge() } // signed in: join the other devices now
    var menu by remember { mutableStateOf<Pair<app.shelf.data.Track, (() -> Unit)?>?>(null) }
    var adding by remember { mutableStateOf<app.shelf.data.Track?>(null) }
    var playlists by remember { mutableStateOf<List<app.shelf.data.PlaylistSummary>?>(null) }
    val api = container.api
    // Plugins: their menu entries for songs, albums, artists and playlists (asked again every minute,
    // and straight after a plugin is turned on or off in Settings), and their messages as snackbars.
    var pluginActions by remember { mutableStateOf(emptyMap<String, List<app.shelf.data.PluginAction>>()) }
    var pluginTick by remember { androidx.compose.runtime.mutableIntStateOf(0) }
    var screenKinds by remember { mutableStateOf(emptySet<String>()) }  // pages a plugin wants to hear about opening
    var sidebar by remember { mutableStateOf(emptyList<app.shelf.data.PluginSidebarEntry>()) } // plugins' places in the Library
    var pluginNames by remember { mutableStateOf(emptyMap<String, String>()) }  // for panels' headers
    // The panels on each screen as it opened ("album:3", "now_playing"…), from the same answer as its overlay.
    val panelsByKey = remember { androidx.compose.runtime.mutableStateMapOf<String, List<app.shelf.data.PluginPanel>>() }
    LaunchedEffect(api, pluginTick) {
        if (api != null) pluginNames = runCatching { api.plugins().associate { it.id to it.name } }.getOrDefault(pluginNames)
        while (api != null) {
            pluginActions = listOf("song", "album", "artist", "playlist").associateWith { k ->
                runCatching { api.pluginActions(k) }.getOrDefault(pluginActions[k].orEmpty()) }
            screenKinds = runCatching { api.pluginScreens().toSet() }.getOrDefault(screenKinds)
            sidebar = runCatching { api.pluginSidebar() }.getOrDefault(sidebar)
            kotlinx.coroutines.delay(60_000)
        }
    }
    val songActions = pluginActions["song"].orEmpty()
    /** Run a plugin's menu entry: say its message, play its songs, open its page. */
    fun runPluginAction(act: app.shelf.data.PluginAction, on: String, id: Int?, name: String?) {
        val a = api ?: return
        scope.launch {
            try {
                val r = a.runPluginAction(act.plugin, act.action, on, id = id, name = name)
                r.message?.let(say)
                if (r.songs.isNotEmpty()) onPlay(r.songs, 0, app.shelf.playback.PlayContext(act.label, "home"))
                val open = r.open?.let { o ->
                    o.album?.let { Routes.album(it) } ?: o.playlist?.let { Routes.playlist(it) } ?: o.artist?.takeIf { it.isNotBlank() }?.let { Routes.artist(it) }
                }
                if (open != null) {
                    nowPlaying = false
                    nav.navigate(open) { launchSingleTop = true }
                }
                if (r.overlay != null) showOverlay(act.plugin, r.overlay)
                else r.page?.let { nowPlaying = false; nav.navigate(Routes.pluginPage(act.plugin, it)) }
            } catch (e: app.shelf.data.ShelfError) { say(e.message ?: "The plugin didn't answer") }
        }
    }
    val pluginMenus = app.shelf.ui.common.PluginMenus(pluginActions, ::runPluginAction, refresh = { pluginTick++ })
    LaunchedEffect(Unit) { container.connect.notices.collect { say(it) } }
    // A controller's player buttons (Start, LB/RB, Select, Y).
    LaunchedEffect(Unit) {
        ControllerKeys.actions.collect { a ->
            when (a) {
                PadAction.TOGGLE -> player?.toggle()
                PadAction.PREVIOUS -> player?.previous()
                PadAction.NEXT -> player?.next()
                PadAction.NOW_PLAYING -> if (nowPlaying) nowPlaying = false else if (player != null && playing.current != null) nowPlaying = true
                PadAction.SEARCH -> { nowPlaying = false; nav.navigateTab(Routes.SEARCH) }
            }
        }
    }
    // A plugin's overlay on cue (something started playing on this phone): only while the app is on screen.
    val lifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(Unit) {
        container.connect.overlays.collect { o ->
            if (lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED)) showOverlay(o.plugin, o.page)
        }
    }
    // ---- plugin pages, panels and overlays: sealed frames, and the app's side of their ShelfHost ----
    var linkAsk by remember { mutableStateOf<String?>(null) }  // a page's openLink, waiting for the person to say yes
    // The app's own check that a plugin may control playback (bridge.js checks first), about the frame's own page.
    val playbackCheck = remember(api) {
        app.shelf.ui.web.PlaybackCheck({ plugin, page -> api?.pluginFrame(plugin, page)?.permissions ?: emptyList() })
    }
    /** Songs by id, in that order: from the queue when they're in it, else from the server. */
    suspend fun songsFor(ids: List<Long>): List<app.shelf.data.Track> {
        val wanted = ids.filter { it <= Int.MAX_VALUE }.map { it.toInt() }
        val known = player?.state?.value?.queue.orEmpty().associateBy { it.id }
        val missing = wanted.filter { it !in known }.distinct()
        val found = if (missing.isEmpty() || api == null) emptyMap() else api.songs(missing).associateBy { it.id }
        return wanted.mapNotNull { known[it] ?: found[it] }
    }
    fun playingDevice(): String? = container.connect.ui.value.let { u -> if (u.remote) u.activeDevice?.name?.ifBlank { "Web browser" } else null }
    /** What one of a plugin's frames (page, panel or overlay, showing `page`) can ask of the app; `onClose` is what
     * shelf.close() does there. Playback answers the page only once it's checked and done. */
    fun pluginHost(plugin: String, page: String, onClose: () -> Unit): app.shelf.ui.web.ShelfHostActions = object : app.shelf.ui.web.ShelfHostActions {
        val from get() = app.shelf.playback.PlayContext(pluginNames[plugin] ?: plugin, "home")
        /** Check playback is allowed, then do it; the page hears the outcome through `done`. */
        /** Check, then run `block` (null: done, else its error); the page always hears back (playbackAnswer). */
        fun playback(done: (String?) -> Unit, block: suspend (PlayerConnection) -> String?) {
            val p = player ?: return done("failed")
            if (api == null) return done("failed")  // signed out: nothing to check with
            scope.launch {
                done(app.shelf.ui.web.playbackAnswer({ playbackCheck.check(plugin, page) }) {
                    try { block(p) } catch (e: app.shelf.data.ShelfError) { say(e.message ?: "Couldn’t reach the server"); "failed" }
                })
            }
        }
        override fun play(ids: List<Long>, start: Int, shuffle: Boolean, done: (String?) -> Unit) = playback(done) { p ->
            app.shelf.ui.web.playFromPage(ids, start, shuffle, ::songsFor) { songs, at -> p.play(songs, at, from) }
                ?.also { say("Couldn’t find those songs") }
        }
        override fun queue(ids: List<Long>, next: Boolean, done: (String?) -> Unit) = playback(done) { p ->
            app.shelf.ui.web.queueFromPage(ids, ::songsFor) { songs -> if (next) p.playNext(songs) else p.addToQueue(songs) }
        }
        override fun control(name: String, arg: Double?, done: (String?) -> Unit) = playback(done) { p ->
            val playingNow = p.state.value.playing
            when (name) {
                "pause" -> if (playingNow) p.toggle()
                "resume" -> if (!playingNow) p.toggle()
                "next" -> p.next()
                "previous" -> p.previous()
                "seek" -> arg?.let { p.seekTo((it * 1000).toLong()) }
            }
            null
        }
        override fun open(target: kotlinx.serialization.json.JsonObject) {
            fun text(k: String) = (target[k] as? kotlinx.serialization.json.JsonPrimitive)?.content
            val route = text("album")?.toIntOrNull()?.let { Routes.album(it) }
                ?: text("playlist")?.toIntOrNull()?.let { Routes.playlist(it) }
                ?: text("artist")?.let { Routes.artist(it) }
                ?: text("page")?.let { Routes.pluginPage(plugin, it) }
                ?: return
            nowPlaying = false
            runCatching { nav.navigate(route) { launchSingleTop = true } }
        }
        override fun message(text: String) = say(text)
        override fun close() = onClose()
        override fun openLink(url: String): Boolean { if (linkAsk != null) return false; linkAsk = url; return true }
        override fun refresh(what: String) {
            when (what) {
                "likes" -> scope.launch { container.likes.refresh() }
                // The Library reloads its playlists whenever it opens; the add-to-playlist sheet's list is reloaded here.
                "playlists" -> if (adding != null) scope.launch { playlists = try { source.playlists() } catch (e: app.shelf.data.ShelfError) { emptyList() } } else playlists = null
            }
        }
        override fun nowPlaying(): kotlinx.serialization.json.JsonObject =
            app.shelf.ui.web.nowPlayingJson(player?.state?.value ?: PlayerUi(), playingDevice(),
                private = container.settings.settings.value.privateSession)
    }
    /** "Hide on albums" (and the rest): gone from every page of that kind, on every device, until Settings → Plugins. */
    fun hidePanel(plugin: String, kind: String) {
        val a = api ?: return
        scope.launch {
            try {
                a.hidePanel(plugin, kind, true)
                panelsByKey.keys.filter { it == kind || it.startsWith("$kind:") }.forEach { k -> panelsByKey[k] = panelsByKey[k].orEmpty().filter { it.plugin != plugin } }
                say("Hidden on ${app.shelf.ui.web.panelPlaces(kind)}. Settings → Plugins can show it again.")
            } catch (e: app.shelf.data.ShelfError) { say(e.message ?: "Couldn’t change that") }
        }
    }
    // The player's song and state events, for every open frame (none in a private session).
    val hostEvents = remember(player) {
        val states = player?.state ?: return@remember kotlinx.coroutines.flow.emptyFlow<app.shelf.ui.web.HostEvent>()
        val privacy = container.settings.settings
        kotlinx.coroutines.flow.flow {
            var before: PlayerUi? = null
            var wasPrivate = false
            var at = 0L
            kotlinx.coroutines.flow.combine(states, privacy) { s, set -> s to set.privateSession }.collect { (now, private) ->
                val t = android.os.SystemClock.elapsedRealtime()
                val events = app.shelf.ui.web.pageEvents(before, now, t - at, wasPrivate, private)
                before = now; wasPrivate = private; at = t
                if (events.isNotEmpty()) {
                    val data = app.shelf.ui.web.nowPlayingJson(now, playingDevice(), private)
                    events.forEach { emit(app.shelf.ui.web.HostEvent(it, data)) }
                }
            }
        }
    }
    // Kept between recompositions (AppNav recomposes as the song plays): what it reads (panels, the host's
    // state) is read when used, so only the server, sign-in and names make a new one.
    val frames = remember(container.store.server, container.store.token, hostEvents, pluginNames) {
        app.shelf.ui.web.PluginFrames(container.store.server ?: "", container.store.token, ::pluginHost, hostEvents,
            panels = { panelsByKey[it].orEmpty() }, names = pluginNames, hide = ::hidePanel)
    }
    // Now Playing opened: a plugin's panels for it, asked once each time.
    LaunchedEffect(nowPlaying, screenKinds, api) {
        val a = api ?: return@LaunchedEffect
        if (!nowPlaying || "now_playing" !in screenKinds) return@LaunchedEffect
        panelsByKey["now_playing"] = try { a.pluginScreenOpened("now_playing").panels } catch (e: app.shelf.data.ShelfError) { emptyList() }
    }
    // A plugin theme kept on this phone: its server's current colours, or dropped once its plugin is gone.
    LaunchedEffect(api) {
        if (api == null || container.settings.settings.value.pluginTheme == null) return@LaunchedEffect
        val list = try { api.pluginThemes() } catch (e: app.shelf.data.ShelfError) { null }
        container.settings.update { it.copy(pluginTheme = app.shelf.settings.freshPluginTheme(it.pluginTheme, list)) }
    }
    // Party mode, as a guest: follow the host's playing here (wherever in the app you are).
    val partyJoin by container.party.collectAsStateWithLifecycle()
    androidx.compose.runtime.LaunchedEffect(partyJoin, api) {
        val join = partyJoin ?: return@LaunchedEffect
        val a = api ?: return@LaunchedEffect
        while (true) {
            try {
                val s = a.party(join.host)
                if (join.playHere && !s.isHost && player != null) {
                    val ui = player.state.value
                    val step = app.shelf.playback.follow(
                        app.shelf.playback.Here(ui.current?.id, ui.positionMs / 1000.0, ui.playing),
                        app.shelf.playback.Here(s.nowPlaying?.id, s.position, s.playing))
                    if (step != app.shelf.playback.Step()) {
                        player.followHost(step, listOfNotNull(s.nowPlaying) + s.upNext, app.shelf.playback.PlayContext("${s.host.username}’s party", "party/${join.host}"))
                    }
                }
            } catch (e: app.shelf.data.ShelfError.Server) {
                if (e.code == 404) { container.party.value = null; say("The party has ended"); return@LaunchedEffect }
            } catch (_: app.shelf.data.ShelfError) { /* a moment offline: try again */ }
            kotlinx.coroutines.delay(3000)
        }
    }
    val failed = "Couldn’t save that. Check the connection and try again."
    LaunchedEffect(adding) { if (adding != null) playlists = try { source.playlists() } catch (e: app.shelf.data.ShelfError) { emptyList() } }
    val actions = remember { app.shelf.ui.common.SongActions(open = { t, remove -> menu = t to remove }) }
    val context = androidx.compose.ui.platform.LocalContext.current
    val me by androidx.compose.runtime.produceState<app.shelf.data.User?>(null, api) { value = runCatching { api?.session()?.user }.getOrNull() }
    val shareOn = me?.shareLinks == true
    // After an update: what's new and what's fixed, once.
    var whatsNew by remember { mutableStateOf(container.whatsNew.pending()) }
    val shareLinks = remember(shareOn, api) { app.shelf.ui.common.ShareLinks(shareOn, api, context, scope, say) }
    // Importing a playlist: from the Library, or a link shared to Shelf from another app.
    var importing by remember { mutableStateOf<String?>(null) }
    val sharedLink by container.sharedImport.collectAsStateWithLifecycle()
    LaunchedEffect(sharedLink, api) {
        val link = sharedLink ?: return@LaunchedEffect
        if (api == null) return@LaunchedEffect
        container.sharedImport.value = null
        importing = link
    }
    importing?.let { start -> api?.let { a -> androidx.compose.runtime.key(start) {
        app.shelf.ui.common.ImportPlaylistDialog(start, { id, v -> source.coverUrl(id, v, 160) },
            onFind = { t, f -> a.importPlaylists(t, f) },
            onMake = { name, description, songs -> a.createImported(name, description, songs).id },
            onDone = { made ->
                importing = null
                if (made.size == 1) { say("Made “${made[0].second}”"); nav.navigate(Routes.playlist(made[0].first)) }
                else { say("Imported ${app.shelf.ui.common.plural(made.size, "playlist")}"); nav.navigateTab(Routes.LIBRARY) }
            },
            onDismiss = { importing = null })
    } } }
    CompositionLocalProvider(app.shelf.ui.common.LocalSongActions provides actions, app.shelf.downloads.LocalDownloads provides container.downloads,
        app.shelf.ui.common.LocalShareLinks provides shareLinks, app.shelf.ui.web.LocalPluginFrames provides frames) {
    Box(Modifier.fillMaxSize()) {
    val entry by nav.currentBackStackEntryAsState()
    val current = entry?.destination?.route
    // An album, playlist or artist page opened: a plugin may play an overlay over it (toolkit 1.3).
    // Going to another page closes an overlay playing over the last one.
    LaunchedEffect(entry?.id) {
        val e = entry ?: return@LaunchedEffect
        if (overlay != null && e.id != overlayOn) overlay = null
        val a = api ?: return@LaunchedEffect
        val opened = when (e.destination.route) {
            "album/{id}" -> Triple("album", e.arguments?.getInt("id"), null)
            "playlist/{id}" -> Triple("playlist", e.arguments?.getInt("id"), null)
            "artist/{name}" -> Triple("artist", null, e.arguments?.getString("name"))
            else -> null
        } ?: return@LaunchedEffect
        if (opened.first !in screenKinds) return@LaunchedEffect
        val r = runCatching { a.pluginScreenOpened(opened.first, opened.second, opened.third) }.getOrNull() ?: return@LaunchedEffect
        panelsByKey[app.shelf.ui.web.panelKey(opened.first, opened.second, opened.third)] = r.panels
        if (r.plugin != null && r.overlay != null && nav.currentBackStackEntry?.id == e.id &&
            lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED)) showOverlay(r.plugin, r.overlay)
    }
    // The tab you're in: the last one you went to, or the one you're back on (with Back). An album
    // opened from the Library still belongs to the Library.
    var tab by rememberSaveable { mutableStateOf(Routes.HOME) }
    LaunchedEffect(current) { if (TABS.any { it.route == current }) tab = current!! }
    Scaffold(
        containerColor = Shelf.colors.tray,
        snackbarHost = { androidx.compose.material3.SnackbarHost(snackbar) },
        bottomBar = {
            // Web pages (the admin dashboard, requests) have their own layout: the whole screen is theirs.
            if (current?.startsWith("web/") != true) Column {
                if (player != null && playing.current != null) {
                    MiniPlayer(playing, cover, player::toggle, player::next, player::previous, { nowPlaying = true }, device = playingOn)
                }
                NavigationBar(containerColor = Shelf.colors.sleeve) {
                    TABS.forEach { t ->
                        NavigationBarItem(
                            selected = tab == t.route,
                            onClick = {
                                // The tab you're already in: back to its first page. Another tab: where you left it.
                                if (tab == t.route && current != t.route) { if (!nav.popBackStack(t.route, inclusive = false)) nav.navigateTab(t.route) }
                                else if (tab != t.route) { tab = t.route; nav.navigateTab(t.route) }
                            },
                            icon = { Icon(painterResource(t.icon), contentDescription = null) },
                            label = { Text(t.label, style = MaterialTheme.typography.labelMedium) },
                            colors = NavigationBarItemDefaults.colors(selectedIconColor = Shelf.colors.cobalt, selectedTextColor = Shelf.colors.cobalt,
                                indicatorColor = Shelf.colors.cobalt.copy(alpha = .14f), unselectedIconColor = Shelf.colors.ink2, unselectedTextColor = Shelf.colors.ink2),
                        )
                    }
                }
            }
        },
    ) { inner ->
        androidx.compose.runtime.CompositionLocalProvider(app.shelf.ui.common.LocalPluginMenus provides pluginMenus) {
        NavHost(nav, startDestination = Routes.HOME, modifier = Modifier.padding(inner)) {
            // A podcast's artwork is an "album" to the player: opening it opens the show.
            val openAlbum = { id: Int -> nav.navigate(if (id >= 1_000_000_000) Routes.podcast(id - 1_000_000_000) else Routes.album(id)) }
            val openArtist = { name: String -> nav.navigate(Routes.artist(name)) }
            val back: () -> Unit = { nav.popBackStack() }
            // What tapping things in plugins' rows does (PluginRows.kt).
            val pluginLinks = app.shelf.ui.common.PluginLinks(onPlay, openAlbum, openArtist, { nav.navigate(Routes.playlist(it)) },
                onPage = { id, page -> nav.navigate(Routes.pluginPage(id, page)) },
                onRoute = { id, path -> api?.let { a -> scope.launch {
                    try {
                        val r = a.pluginRoute(id, path)
                        if (r.songs.isNotEmpty()) onPlay(r.songs, 0, app.shelf.playback.PlayContext(r.message ?: "Plugin", "home"))
                        else r.message?.let(say)
                    } catch (e: app.shelf.data.ShelfError) { say(e.message ?: "The plugin didn't answer") }
                } } })
            composable(Routes.HOME) {
                HomeScreen(source, container.store.username, openAlbum, { nav.navigate(Routes.mix(it)) }, openAlbum, signedOut,
                    onSettings = { nav.navigate(Routes.SETTINGS) }, onPeople = api?.let { { nav.navigate(Routes.PEOPLE) } },
                    onStats = api?.let { { nav.navigate(Routes.STATS) } },
                    onPlayEpisode = { e -> onPlay(listOf(e.asTrack()), 0, app.shelf.playback.PlayContext(e.album, Routes.podcast(e.podcastId))) },
                    onPodcast = { nav.navigate(Routes.podcast(it)) },
                    onRequest = api?.let { { nav.navigate(Routes.REQUESTS) } },
                    // Your own Home's order only, so sent in a private session too.
                    onRowUsed = api?.let { a -> { row: String -> scope.launch { runCatching { a.homeUsed(row) } } } },
                    pluginRow = { row, used -> app.shelf.ui.common.PluginRow(row, source::coverUrl, pluginLinks, onUsed = used,
                        address = { path -> api?.address(path) ?: path }) },
                    // Shelf Radio: a song's radio, played straight away.
                    onRadio = api?.let { a -> { t: app.shelf.data.Track -> scope.launch {
                        runCatching { a.radio(track = t.id) }.onSuccess { m ->
                            onPlay(m.tracks, 0, app.shelf.playback.PlayContext(m.name, "radio/track/${t.id}"))
                        }
                    }; Unit } },
                    // Shelf Radio's dial: a station, unless it's already the one playing (`again`: the knob).
                    onStation = api?.let { a -> { s: app.shelf.data.Station, again: Boolean ->
                        if (again || playing.context?.route != s.route) scope.launch {
                            runCatching { a.radio(track = s.track, genre = s.genre, decade = s.decade) }
                                .onSuccess { m -> if (m.tracks.isNotEmpty()) onPlay(m.tracks, 0, app.shelf.playback.PlayContext(m.name, s.route)) }
                                .onFailure { e -> say(e.message ?: "Couldn’t start that station") }
                        }
                        Unit
                    } },
                    radioRoute = playing.context?.route, radioPlaying = playing.playing, onRadioToggle = { player?.toggle() })
            }
            composable(Routes.SEARCH) {
                app.shelf.ui.search.SearchScreen(container.api!!, onPlay, openAlbum, openArtist, onShow = { nav.navigate(Routes.podcast(it)) }, say = say,
                    onPlaylist = { nav.navigate(Routes.playlist(it)) }, onProfile = { nav.navigate(Routes.profile(it)) }, pluginLinks = pluginLinks,
                    onBrowse = { r -> if (r == Routes.LIBRARY) nav.navigateTab(r) else nav.navigate(r) })
            }
            composable(Routes.LIBRARY) {
                LibraryScreen(source, { nav.navigate(Routes.FAVOURITES) }, { nav.navigate(Routes.playlist(it)) }, openAlbum, openArtist, signedOut,
                    onNewPlaylist = api?.let { a -> { name: String -> scope.launch {
                        try { val p = a.createPlaylist(name); nav.navigate(Routes.playlist(p.id)) } catch (e: app.shelf.data.ShelfError) { say(failed) }
                    } } },
                    onMakePlaylist = api?.let { a -> { words: String ->
                        try {
                            val made = a.makePlaylist(words)
                            val p = a.createPlaylist(made.name, made.trackIds, "Made by Shelf: ${made.understood.joinToString(", ")}.")
                            say("Made “${made.name}” with ${app.shelf.ui.common.plural(made.trackIds.size, "song")}")
                            nav.navigate(Routes.playlist(p.id))
                            null
                        } catch (e: app.shelf.data.ShelfError.Server) { e.message } catch (e: app.shelf.data.ShelfError) { failed }
                    } },
                    onImport = api?.let { { importing = "" } },
                    podcasts = api?.let { a -> { a.podcasts() } }, onShow = { nav.navigate(Routes.podcast(it)) },
                    onFindPodcasts = api?.let { { nav.navigate(Routes.PODCASTS) } },
                    onEpisodes = api?.let { { nav.navigate(Routes.EPISODES) } },
                    pluginPlaces = sidebar, onPluginPlace = { e -> nav.navigate(Routes.pluginPage(e.plugin, e.page)) })
            }
            if (api != null) {
                composable(Routes.PODCASTS) {
                    PodcastsScreen(api, source, { nav.navigate(Routes.podcast(it)) }, onPlay, signedOut, say)
                }
                composable(Routes.EPISODES) {
                    app.shelf.ui.browse.YourEpisodesScreen(api, source, container.store.username, onPlay, { nav.navigate(Routes.podcast(it)) }, back, signedOut, say)
                }
                composable("podcast/{id}", listOf(navArgument("id") { type = NavType.IntType })) {
                    PodcastScreen(it.arguments!!.getInt("id"), api, source, onPlay, back, signedOut, say)
                }
            }
            composable(Routes.FAVOURITES) { FavouritesScreen(source, onPlay, back, signedOut) }
            composable("album/{id}", listOf(navArgument("id") { type = NavType.IntType })) {
                AlbumScreen(it.arguments!!.getInt("id"), source, onPlay, openArtist, back, signedOut)
            }
            composable("artist/{name}") {
                val name = it.arguments!!.getString("name")!!
                ArtistScreen(name, source, onPlay, openAlbum, back, signedOut, onRadio = api?.let { { nav.navigate(Routes.artistRadio(name)) } },
                    onFollow = api?.let { a -> { on: Boolean ->
                        try {
                            a.followArtist(name, on)
                            say(if (on) "$name is in your library now" else "$name is out of your library")
                        } catch (e: app.shelf.data.ShelfError) { say(e.message ?: "Couldn’t reach the server"); throw e }
                    } })
            }
            composable("playlist/{id}", listOf(navArgument("id") { type = NavType.IntType })) {
                PlaylistScreen(it.arguments!!.getInt("id"), source, onPlay, back, signedOut, api = api, say = say,
                    onTransition = { e, tr -> player?.updateTransition(e, tr) })
            }
            if (api != null) {
                composable(Routes.STATS) {
                    app.shelf.ui.stats.StatsScreen(api, onPlay, openAlbum, openArtist, { nav.navigate(Routes.wrapped(it)) }, back, signedOut)
                }
                composable("wrapped/{year}", listOf(navArgument("year") { type = NavType.IntType })) {
                    app.shelf.ui.stats.WrappedScreen(api, it.arguments!!.getInt("year"), onPlay, back, signedOut)
                }
                composable(Routes.PEOPLE) {
                    app.shelf.ui.browse.PeopleScreen(api, { nav.navigate(Routes.blend(it)) }, openAlbum, back, signedOut, onParty = { nav.navigate("party/$it") },
                        onProfile = { nav.navigate(Routes.profile(it)) })
                }
                composable("user/{id}", listOf(navArgument("id") { type = NavType.IntType })) {
                    app.shelf.ui.browse.ProfileScreen(it.arguments!!.getInt("id"), api, onPlay, { id -> nav.navigate(Routes.playlist(id)) }, openArtist,
                        { id -> nav.navigate(Routes.blend(id)) }, back, signedOut)
                }
                composable("party/{host}", listOf(navArgument("host") { type = NavType.IntType })) {
                    app.shelf.ui.browse.PartyScreen(api, it.arguments!!.getInt("host"), back, say, container.party)
                }
                composable("blend/{id}", listOf(navArgument("id") { type = NavType.IntType })) {
                    app.shelf.ui.browse.BlendScreen(it.arguments!!.getInt("id"), api, onPlay, back, signedOut)
                }
                composable("radio/track/{id}", listOf(navArgument("id") { type = NavType.IntType })) {
                    app.shelf.ui.browse.RadioScreen(it.arguments!!.getInt("id"), null, api, onPlay, back, signedOut)
                }
                composable("radio/artist/{name}") {
                    app.shelf.ui.browse.RadioScreen(null, it.arguments!!.getString("name")!!, api, onPlay, back, signedOut)
                }
                composable("radio/genre/{genre}") {  // Shelf Radio's genre stations
                    app.shelf.ui.browse.RadioScreen(null, null, api, onPlay, back, signedOut, genre = it.arguments!!.getString("genre")!!)
                }
                composable("radio/decade/{decade}", listOf(navArgument("decade") { type = NavType.IntType })) {
                    app.shelf.ui.browse.RadioScreen(null, null, api, onPlay, back, signedOut, decade = it.arguments!!.getInt("decade"))
                }
            }
            composable("mix/{key}") { MixScreen(it.arguments!!.getString("key")!!, source, onPlay, back, signedOut) }
            composable(Routes.MADE) { app.shelf.ui.browse.MadeForYouScreen(source, { nav.navigate(Routes.mix(it)) }, back, signedOut) }
            if (api != null) {
                composable("genre/{genre}?decade={decade}", listOf(navArgument("genre") { type = NavType.StringType },
                    navArgument("decade") { type = NavType.IntType; defaultValue = 0 })) {
                    app.shelf.ui.browse.GenreScreen(it.arguments!!.getString("genre"), it.arguments!!.getInt("decade").takeIf { d -> d > 0 }, api, source,
                        onPlay, { k -> nav.navigate(Routes.mix(k)) }, openAlbum, openArtist, { r -> nav.navigate(r) }, back, signedOut, say)
                }
                composable("decade/{decade}", listOf(navArgument("decade") { type = NavType.IntType })) {
                    app.shelf.ui.browse.GenreScreen(null, it.arguments!!.getInt("decade"), api, source,
                        onPlay, { k -> nav.navigate(Routes.mix(k)) }, openAlbum, openArtist, { r -> nav.navigate(r) }, back, signedOut, say)
                }
            }
            composable(Routes.SETTINGS) {
                app.shelf.ui.settings.SettingsScreen(container, app.shelf.BuildConfig.VERSION_NAME, onChangeServer, onSignOut, back,
                    onAdmin = { nav.navigate(Routes.ADMIN) }, onEqualizer = { nav.navigate(Routes.EQUALIZER) },
                    onProfile = { nav.navigate(Routes.profile(it)) }, onConnectedApps = { nav.navigate(Routes.CONNECTED_APPS) },
                    onPluginPage = { id, page -> nav.navigate(Routes.pluginPage(id, page)) }, say = say,
                    onStore = { nav.navigate(Routes.STORE) })
            }
            composable("web/plugin/{id}/{page}") { entry ->
                // A plugin's page, sealed in its frame host page; shelf.close() goes back.
                val id = entry.arguments!!.getString("id")!!
                val page = entry.arguments!!.getString("page")!!
                Box(Modifier.fillMaxSize().background(Shelf.colors.tray).statusBarsPadding()) {
                    app.shelf.ui.web.PluginFrame(container.store.server ?: "", container.store.token, id, page, "page", null,
                        host = pluginHost(id, page) { if (nav.currentBackStackEntry?.id == entry.id) back() }, modifier = Modifier.fillMaxSize())
                }
            }
            composable(Routes.CONNECTED_APPS) {
                // ListenBrainz, Last.fm, Subsonic apps and API keys live in the web app's Settings
                app.shelf.ui.web.WebPageScreen(container.store.server ?: "", container.store.token, "?embed#/settings?g=apps", back)
            }
            composable(Routes.EQUALIZER) {
                app.shelf.ui.settings.EqualizerScreen(container, back)
            }
            composable(Routes.ADMIN) {
                app.shelf.ui.web.WebPageScreen(container.store.server ?: "", container.store.token, "?embed#/admin", back)
            }
            composable(Routes.STORE) {
                // Leaving the store: menus may have new plugin entries (Settings reloads its list by itself).
                androidx.compose.runtime.DisposableEffect(Unit) { onDispose { pluginMenus.refresh() } }
                app.shelf.ui.web.WebPageScreen(container.store.server ?: "", container.store.token, "?embed#/store", back)
            }
            composable(Routes.REQUESTS) {
                app.shelf.ui.web.WebPageScreen(container.store.server ?: "", container.store.token, "?embed#/requests", back)
            }
            composable(Routes.RELEASES) {
                // New releases from the artists you follow that aren't on the shelf: the web app's page
                app.shelf.ui.web.WebPageScreen(container.store.server ?: "", container.store.token, "?embed#/releases", back)
            }
        }
        }
    }
    AnimatedVisibility(nowPlaying && player != null && playing.current != null,
        enter = slideInVertically { it }, exit = slideOutVertically { it }) {
        Box(Modifier.fillMaxSize().background(Shelf.colors.tray)) {
            NowPlayingScreen(playing, source, player!!,
                liked = playing.current?.id in likes,
                onLike = { playing.current?.let { t -> container.likes.toggle(t.id, say) } },
                onArtist = { nowPlaying = false; nav.navigate(Routes.artist(it)) },
                // a page the web has and the app doesn't (from music started on the web): stay put rather than crash
                onContext = { route -> nowPlaying = false; runCatching { nav.navigate(route) } },
                onClose = { nowPlaying = false },
                lyrics = api?.let { a -> { id: Int -> a.lyrics(id) } },
                device = playingOn, onDevices = { devicesOpen = true },
                sleep = sleepState, onSleep = { sleepOpen = true },
                video = api?.let { a -> { id: Int -> a.video(id) } },
                onVisualizer = { container.settings.update { it.copy(visualizer = !it.visualizer) } },
                panels = panelsByKey["now_playing"]?.takeIf { it.isNotEmpty() }?.let { list ->
                    { app.shelf.ui.web.PluginPanels("now_playing", null, list) } })
        }
    }
    overlay?.let { (plugin, page) ->
        androidx.compose.runtime.key(plugin, page) {
            app.shelf.ui.web.PluginOverlay(container.store.server ?: "", container.store.token, plugin, page,
                pluginHost(plugin, page) { overlay = null }) { overlay = null }
        }
    }
    linkAsk?.let { url ->
        // A page's shelf.openLink: the person says yes first, then the browser opens it.
        androidx.compose.material3.AlertDialog(onDismissRequest = { linkAsk = null },
            title = { Text("Open ${android.net.Uri.parse(url).host ?: url}?") },
            text = { Text(url, style = MaterialTheme.typography.bodySmall) },
            confirmButton = { androidx.compose.material3.TextButton(onClick = {
                linkAsk = null
                runCatching { context.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(url))) }
            }) { Text("Open") } },
            dismissButton = { androidx.compose.material3.TextButton(onClick = { linkAsk = null }) { Text("Cancel") } })
    }
    menu?.let { (t, remove) ->
        val liked = t.id in likes
        val items = buildList {
            add(app.shelf.ui.common.MenuItem("Play next", R.drawable.ic_next_up) { player?.playNext(listOf(t)); say("“${t.title}” plays next") })
            add(app.shelf.ui.common.MenuItem("Add to queue", R.drawable.ic_queue) { player?.addToQueue(listOf(t)); say("Added “${t.title}” to the queue") })
            if (!t.isEpisode) add(app.shelf.ui.common.MenuItem(if (liked) "Remove from Favourites" else "Add to Favourites", R.drawable.ic_heart) {
                container.likes.toggle(t.id, say); say(if (liked) "Removed from Favourites" else "Added to Favourites") })
            if (api != null && !t.isEpisode) {
                add(app.shelf.ui.common.MenuItem("Add to playlist…", R.drawable.ic_playlist) { playlists = null; adding = t })
                add(app.shelf.ui.common.MenuItem("Song radio", R.drawable.ic_radio) { nowPlaying = false; nav.navigate(Routes.trackRadio(t.id)) })
                if (shareOn) add(app.shelf.ui.common.MenuItem("Share link", R.drawable.ic_link) { shareLinks.share("track", t.id, t.title, t.artist) })
            }
            if (remove != null) add(app.shelf.ui.common.MenuItem("Remove from this playlist", R.drawable.ic_trash) { remove() })
            add(app.shelf.ui.common.MenuItem("Go to album", R.drawable.ic_album_go) { nowPlaying = false; nav.navigate(Routes.album(t.albumId)) })
            t.artists.ifEmpty { listOf(t.artist) }.forEach { a ->
                add(app.shelf.ui.common.MenuItem("Go to $a", R.drawable.ic_artists) { nowPlaying = false; nav.navigate(Routes.artist(a)) })
            }
            if (api != null && !t.isEpisode) addAll(app.shelf.ui.common.pluginMenuItems(songActions) { act -> runPluginAction(act, "song", t.id, null) })
        }
        app.shelf.ui.common.SongMenu(t, source.coverUrl(t.albumId, t.cover, 160), items) { menu = null }
    }
    if (whatsNew.isNotEmpty()) app.shelf.whatsnew.WhatsNewDialog(whatsNew, admin = me?.admin == true, onDismiss = { whatsNew = emptyList() })
    // First sign-in: what do you like? (once, after What's new; an older server never asks)
    var genresFirst by remember { mutableStateOf<app.shelf.data.GenrePicks?>(null) }
    LaunchedEffect(me, api) {
        if (me?.genresAsked == false && api != null)
            genresFirst = runCatching { api.genres() }.getOrNull()?.takeIf { !it.asked && it.umbrellas.isNotEmpty() }
    }
    genresFirst?.let { g ->
        if (whatsNew.isEmpty()) app.shelf.ui.settings.GenresFirstRun(g) { picks ->
            genresFirst = null
            scope.launch { runCatching { if (picks != null) api?.saveGenres(picks) else api?.genresAsked() } }
        }
    }
    if (sleepOpen) app.shelf.ui.player.SleepSheet(container.sleep, sleepState, say) { sleepOpen = false }
    if (devicesOpen) app.shelf.ui.player.DevicesSheet(connectUi, onPick = { id ->
        val u = connectUi
        val playingNowhere = u.activeId == null || u.devices.none { it.id == u.activeId }
        if (!u.connected) say("Can’t reach the server to see your other devices")
        else if (id != u.activeId && !(id == u.selfId && playingNowhere)) {
            // This phone's queue goes along when the server has none (nothing's playing anywhere else).
            val snap = if (!u.remote && playing.queue.isNotEmpty()) app.shelf.connect.Snapshot(playing.queue, playing.index.coerceAtLeast(0),
                playing.positionMs / 1000.0, playing.playing, playing.shuffle,
                when (playing.repeat) { androidx.media3.common.Player.REPEAT_MODE_ALL -> "all"; androidx.media3.common.Player.REPEAT_MODE_ONE -> "one"; else -> "off" },
                playing.context?.let { app.shelf.connect.WebContext(it.label, app.shelf.connect.webHref(it.route)) }, playing.smart) else null
            container.connect.send(app.shelf.connect.transferMessage(id, snap))
        }
    }, onDismiss = { devicesOpen = false })
    adding?.let { t ->
        if (api != null) app.shelf.ui.common.AddToPlaylistSheet(playlists, { p -> p.covers.mapNotNull { source.coverUrl(it.albumId, it.cover, 160) } },
            onPick = { p -> scope.launch { try { api.addToPlaylist(p.id, listOf(t.id)); say("Added to ${p.name}") } catch (e: app.shelf.data.ShelfError) { say(failed) } } },
            onNew = { name -> scope.launch { try { api.createPlaylist(name, listOf(t.id)); say("Added to $name") } catch (e: app.shelf.data.ShelfError) { say(failed) } } },
            onDismiss = { adding = null })
    }
    }
    }
}

/** Switching tabs keeps one copy of each tab, with its scroll position. */
private fun NavHostController.navigateTab(route: String) = navigate(route) {
    popUpTo(graph.findStartDestination().id) { saveState = true }
    launchSingleTop = true
    restoreState = true
}

