package app.shelf.ui.search

import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import app.shelf.ui.browse.browseSections
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import app.shelf.R
import app.shelf.data.ShelfApi
import app.shelf.data.Track
import app.shelf.playback.PlayContext
import app.shelf.ui.common.ArtistAvatar
import app.shelf.ui.common.Load
import app.shelf.ui.common.SectionTitle
import app.shelf.ui.common.TrackRow
import app.shelf.ui.common.fmtTime
import app.shelf.ui.common.plural
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.albumColor
import app.shelf.ui.theme.Shelf
import kotlinx.coroutines.launch

/** Something opened from search, kept to open again from "Recent searches". */
@kotlinx.serialization.Serializable
internal data class RecentItem(val kind: String, val id: Int = 0, val name: String = "", val title: String, val sub: String,
                               val albumId: Int? = null, val cover: String? = null, val covers: List<app.shelf.data.CoverRef> = emptyList(),
                               val track: Track? = null) {
    val key get() = "$kind:${if (kind == "artist") name else id}"
}

private val recentJson = kotlinx.serialization.json.Json { ignoreUnknownKeys = true }

/** The last few searches, and the things opened from search, kept on this phone. */
private class Recent(context: Context) {
    private val prefs = context.getSharedPreferences("search", Context.MODE_PRIVATE)
    fun all(): List<String> = prefs.getString("recent", "")!!.split('\n').filter { it.isNotBlank() }
    fun add(q: String) = prefs.edit().putString("recent", (listOf(q.trim()) + all().filter { it != q.trim() }).take(8).joinToString("\n")).apply()
    fun items(): List<RecentItem> = prefs.getString("recentItems", "")!!.split('\n').filter { it.isNotBlank() }
        .mapNotNull { runCatching { recentJson.decodeFromString(RecentItem.serializer(), it) }.getOrNull() }
    fun addItem(it: RecentItem) = prefs.edit().putString("recentItems",
        (listOf(it) + items().filter { x -> x.key != it.key }).take(12).joinToString("\n") { x -> recentJson.encodeToString(RecentItem.serializer(), x) }).apply()
    fun clear() = prefs.edit().remove("recent").remove("recentItems").apply()
}

/** What the filter chips can show. */
private val FILTERS = listOf("all" to "All", "songs" to "Songs", "artists" to "Artists", "albums" to "Albums",
    "playlists" to "Playlists", "people" to "Profiles", "podcasts" to "Podcasts")

@Composable
fun SearchScreen(api: ShelfApi, onPlay: (List<Track>, Int, PlayContext) -> Unit, onAlbum: (Int) -> Unit, onArtist: (String) -> Unit,
                 onShow: (Int) -> Unit = {}, say: (String) -> Unit = {}, onPlaylist: (Int) -> Unit = {}, onProfile: (Int) -> Unit = {},
                 pluginLinks: app.shelf.ui.common.PluginLinks? = null, onBrowse: (String) -> Unit = {}) {
    // Browse all's tiles, under the search box while nothing is typed.
    var tiles by remember { mutableStateOf<app.shelf.data.BrowseAll?>(null) }
    LaunchedEffect(Unit) { tiles = try { api.browse() } catch (e: app.shelf.data.ShelfError) { null } }
    val vm: SearchViewModel = viewModel(factory = viewModelFactory { initializer { SearchViewModel(api::search) } })
    val query by vm.query.collectAsStateWithLifecycle()
    val results by vm.results.collectAsStateWithLifecycle()
    val recent = Recent(LocalContext.current)
    var recentList by remember { mutableStateOf(recent.all()) }
    val focus = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    LaunchedEffect(Unit) { if (query.isEmpty()) focus.requestFocus() }
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    // Shows to follow, from the podcast directory: asked a moment after typing stops.
    var toFollow by remember { mutableStateOf<List<app.shelf.data.PodcastResult>>(emptyList()) }
    var adding by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(query) {
        toFollow = emptyList()
        val q = query.trim()
        if (q.length < 3) return@LaunchedEffect
        kotlinx.coroutines.delay(600)
        toFollow = try { api.podcastSearch(q, live = true).results.filter { !it.following }.take(8) } catch (e: app.shelf.data.ShelfError) { emptyList() }
    }
    fun remember(q: String) { if (q.isNotBlank()) { recent.add(q); recentList = recent.all() } }
    var recentItems by remember { mutableStateOf(recent.items()) }
    var filter by remember { mutableStateOf("all") }
    LaunchedEffect(query) { if (query.isBlank()) filter = "all" }
    fun songContext() = PlayContext(if (query.isBlank()) "Search" else "Search: $query", "search")
    /** Opens (or plays) something found, and keeps it among the recent searches. */
    fun open(it: RecentItem) {
        remember(query)
        recent.addItem(it); recentItems = recent.items()
        when (it.kind) {
            "artist" -> onArtist(it.name)
            "album" -> onAlbum(it.id)
            "playlist" -> onPlaylist(it.id)
            "person" -> onProfile(it.id)
            "podcast" -> onShow(it.id)
            "track" -> it.track?.let { t -> onPlay(listOf(t), 0, songContext()) }
        }
    }

    Column(Modifier.fillMaxSize()) {
        Column(Modifier.statusBarsPadding().padding(start = 16.dp, end = 16.dp, top = 18.dp, bottom = 8.dp)) {
            Text("Search", style = MaterialTheme.typography.displayMedium, color = Shelf.colors.ink)
            Spacer(Modifier.height(12.dp))
            TextField(
                value = query, onValueChange = vm::onQuery, singleLine = true,
                placeholder = { Text("Songs, albums, artists and podcasts", color = Shelf.colors.ink2) },
                leadingIcon = { Icon(painterResource(R.drawable.ic_search), null, tint = Shelf.colors.ink2) },
                trailingIcon = if (query.isNotEmpty()) { { IconButton(onClick = { vm.onQuery("") }) { Icon(painterResource(R.drawable.ic_close), "Clear", tint = Shelf.colors.ink2) } } } else null,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                keyboardActions = KeyboardActions(onSearch = { remember(query); keyboard?.hide() }),
                shape = RoundedCornerShape(12.dp),
                colors = TextFieldDefaults.colors(focusedContainerColor = Shelf.colors.sleeve, unfocusedContainerColor = Shelf.colors.sleeve,
                    focusedIndicatorColor = androidx.compose.ui.graphics.Color.Transparent, unfocusedIndicatorColor = androidx.compose.ui.graphics.Color.Transparent,
                    cursorColor = Shelf.colors.cobalt, focusedTextColor = Shelf.colors.ink, unfocusedTextColor = Shelf.colors.ink),
                modifier = Modifier.fillMaxWidth().focusRequester(focus),
            )
        }
        when (val r = results) {
            null -> LazyColumn(Modifier.fillMaxSize()) {
                if (recentList.isNotEmpty() || recentItems.isNotEmpty()) {
                    item {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            SectionTitle("Recent searches", Modifier.weight(1f))
                            androidx.compose.material3.TextButton(onClick = { recent.clear(); recentList = emptyList(); recentItems = emptyList() }) { Text("Clear", color = Shelf.colors.ink2) }
                        }
                    }
                    items(recentItems, key = { "r" + it.key }) { it -> FoundRow(it, api) { open(it) } }
                    items(recentList) { q ->
                        Row(Modifier.fillMaxWidth().clickable { vm.onQuery(q) }.padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Icon(painterResource(R.drawable.ic_clock), null, tint = Shelf.colors.ink2, modifier = Modifier.size(20.dp))
                            Spacer(Modifier.width(14.dp))
                            Text(q, style = MaterialTheme.typography.bodyLarge, color = Shelf.colors.ink)
                        }
                    }
                } else if (tiles == null) item {
                    Text("Find anything on your shelf.", style = MaterialTheme.typography.bodyLarge, color = Shelf.colors.ink2, modifier = Modifier.padding(16.dp))
                }
                if (tiles != null) browseSections(tiles, { c -> c?.let { api.coverUrl(it.albumId, it.cover, 160) } }, onBrowse)
                item { androidx.compose.foundation.layout.Spacer(Modifier.padding(12.dp)) }
            }
            Load.Loading -> Box(Modifier.fillMaxSize().padding(top = 40.dp), contentAlignment = Alignment.TopCenter) {
                CircularProgressIndicator(color = Shelf.colors.cobalt, strokeWidth = 3.dp)
            }
            is Load.Failed -> Text("Couldn’t search. Check the connection and try again.", style = MaterialTheme.typography.bodyMedium,
                color = Shelf.colors.ink2, modifier = Modifier.padding(16.dp))
            is Load.Ready -> {
                val res = r.value
                val has = mapOf("songs" to res.tracks.size, "artists" to res.artists.size, "albums" to res.albums.size,
                    "playlists" to res.playlists.size, "people" to res.people.size, "podcasts" to res.podcasts.size + res.episodes.size)
                val all = filter == "all"
                fun shows(kind: String) = all || filter == kind
                LazyColumn(Modifier.fillMaxSize()) {
                    if (!res.isEmpty) item {
                        androidx.compose.foundation.lazy.LazyRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 16.dp),
                            horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(8.dp)) {
                            items(FILTERS.filter { (k, _) -> k == "all" || (has[k] ?: 0) > 0 || k == filter }) { (k, label) ->
                                androidx.compose.material3.FilterChip(selected = filter == k, onClick = { filter = k }, label = { Text(label) },
                                    colors = androidx.compose.material3.FilterChipDefaults.filterChipColors(selectedContainerColor = Shelf.colors.ink,
                                        selectedLabelColor = Shelf.colors.tray, labelColor = Shelf.colors.ink))
                            }
                        }
                    }
                    if (res.isEmpty) item {
                        Text("Nothing on the shelf matches “$query”.", style = MaterialTheme.typography.bodyLarge, color = Shelf.colors.ink2, modifier = Modifier.padding(16.dp))
                    }
                    if (all) topResult(res, query)?.let { top ->
                        item { SectionTitle("Top result") }
                        item { TopCard(recentOf(top), api) { open(recentOf(top)) } }
                    }
                    val songs = if (all) res.tracks.take(4) else res.tracks
                    if (shows("songs") && songs.isNotEmpty()) item {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            SectionTitle("Songs", Modifier.weight(1f))
                            if (all && res.tracks.size > 4) androidx.compose.material3.TextButton(onClick = { filter = "songs" }) { Text("Show all", color = Shelf.colors.ink2) }
                        }
                    }
                    // A song from search plays on its own; Autoplay carries on with similar songs, as on Spotify.
                    if (shows("songs")) itemsIndexed(songs, key = { _, t -> "t${t.id}" }) { _, t ->
                        TrackRow(null, t.title, "${t.artist}, ${t.album}", fmtTime(t.duration),
                            { open(recentOf(FoundTrack(t))) },
                            coverUrl = api.coverUrl(t.albumId, t.cover, 160), coverColor = albumColor(null, t.album), track = t)
                    }
                    fun section(kind: String, title: String, list: List<Found>) {
                        if (!shows(kind) || list.isEmpty()) return
                        item { SectionTitle(title) }
                        items(list.map(::recentOf), key = { "$kind:" + it.key }) { it -> FoundRow(it, api) { open(it) } }
                    }
                    section("artists", "Artists", res.artists.map(::FoundArtist))
                    section("albums", "Albums", res.albums.map(::FoundAlbum))
                    section("playlists", "Playlists", res.playlists.map(::FoundPlaylist))
                    section("people", "Profiles", res.people.map(::FoundPerson))
                    section("podcasts", "Podcasts", res.podcasts.map(::FoundPodcast))
                    if (shows("podcasts") && res.episodes.isNotEmpty()) item { SectionTitle("Episodes") }
                    if (shows("podcasts")) items(res.episodes, key = { "e${it.id}" }) { e ->
                        app.shelf.ui.browse.EpisodeRow(e, api, { tracks, i, ctx -> remember(query); onPlay(tracks, i, ctx) }, { done ->
                            scope.launch { try { api.markEpisode(e.episodeId, done); vm.refresh() } catch (x: app.shelf.data.ShelfError) { say(x.message ?: "Couldn’t reach the server") } }
                        }, withShow = true, onShow = onShow, api = api, say = say)
                    }
                    // What plugins found (their own sections), after Shelf's own.
                    if (all) itemsIndexed(res.pluginSections, key = { i, it -> "ps:$i:${it.plugin}:${it.title}" }) { _, sec -> // two may share a title
                        val links = pluginLinks ?: app.shelf.ui.common.PluginLinks(onPlay, onAlbum, onArtist, onPlaylist, { _, _ -> }, { _, _ -> })
                        app.shelf.ui.common.PluginRow(sec.asRow(), { id, v, size -> api.coverUrl(id, v, size) }, links, onUsed = { remember(query) }, address = api::address)
                    }
                    if (shows("podcasts") && toFollow.isNotEmpty()) item { SectionTitle("Podcasts to follow") }
                    if (shows("podcasts")) items(toFollow, key = { "f" + it.feedUrl }) { p ->
                        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                            // The show itself opens it: its episodes, to play before following.
                            Row(Modifier.weight(1f).clickable(enabled = adding == null, onClickLabel = "See the episodes") {
                                adding = "open:" + p.feedUrl
                                scope.launch { remember(query); app.shelf.ui.browse.previewShow(api, p, onShow, say); adding = null }
                            }, verticalAlignment = Alignment.CenterVertically) {
                                Box(Modifier.size(52.dp)) { CaseCover(p.image, p.title, albumColor(null, p.title)) }
                                Spacer(Modifier.width(14.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(p.title, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                    Text(if (adding == "open:" + p.feedUrl) "Opening…" else listOf("Podcast", p.author).filter { it.isNotBlank() }.joinToString(", "),
                                        style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                }
                            }
                            Spacer(Modifier.width(8.dp))
                            androidx.compose.material3.OutlinedButton(enabled = adding == null, onClick = {
                                adding = p.feedUrl
                                scope.launch {
                                    try { val show = api.followPodcast(p.feedUrl); say("Following ${show.title}. It’s in your library now"); remember(query); onShow(show.id) }
                                    catch (e: app.shelf.data.ShelfError) { say(e.message ?: "Couldn’t add that show") }
                                    adding = null
                                }
                            }) { Text(if (adding == p.feedUrl) "Adding…" else "Follow", color = Shelf.colors.ink) }
                        }
                    }
                    item { Spacer(Modifier.height(24.dp)) }
                }
            }
        }
    }
}

/** Something found, as it's shown and kept among recent searches. */
internal fun recentOf(f: Found): RecentItem = when (f) {
    is FoundArtist -> RecentItem("artist", name = f.artist.name, title = f.artist.name, sub = "Artist", albumId = f.artist.coverAlbumId, cover = f.artist.cover)
    is FoundTrack -> RecentItem("track", f.track.id, title = f.track.title, sub = "Song • ${f.track.artist}", albumId = f.track.albumId, cover = f.track.cover, track = f.track)
    is FoundAlbum -> RecentItem("album", f.album.id, title = f.album.title, sub = "Album • ${f.album.artist}", albumId = f.album.id, cover = f.album.cover)
    is FoundPlaylist -> RecentItem("playlist", f.playlist.id, title = f.playlist.name,
        sub = if (f.playlist.mine) "Playlist • Yours" else "Playlist • By ${f.playlist.owner?.username ?: "someone"}", covers = f.playlist.covers)
    is FoundPerson -> RecentItem("person", f.person.id, title = f.person.username, sub = "Profile")
    is FoundPodcast -> RecentItem("podcast", f.show.id, title = f.show.title,
        sub = listOf("Podcast", f.show.author).filter { it.isNotBlank() }.joinToString(" • "), albumId = f.show.albumId, cover = f.show.cover)
}

/** The picture beside something found: round for artists and people. */
@Composable
private fun FoundArt(it: RecentItem, api: ShelfApi, modifier: Modifier = Modifier) {
    val color = albumColor(null, it.title)
    when (it.kind) {
        "person" -> ArtistAvatar(null, it.title, color, modifier)
        "artist" -> ArtistAvatar(it.albumId?.let { id -> api.coverUrl(id, it.cover, 320) }, it.title, color, modifier)
        "playlist" -> app.shelf.ui.common.MosaicCover(it.covers.mapNotNull { c -> api.coverUrl(c.albumId, c.cover, 160) }, it.title, color, modifier)
        else -> Box(modifier) { CaseCover(it.albumId?.let { id -> api.coverUrl(id, it.cover, 320) }, it.title, color) }
    }
}

@Composable
private fun FoundRow(it: RecentItem, api: ShelfApi, onClick: () -> Unit) =
    ResultRow(it.title, it.sub, onClick) { FoundArt(it, api, Modifier.size(52.dp)) }

/** The top result: a big card with its picture, name and what it is. */
@Composable
private fun TopCard(it: RecentItem, api: ShelfApi, onClick: () -> Unit) {
    Column(Modifier.padding(horizontal = 16.dp).fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Shelf.colors.sleeve)
        .clickable(onClick = onClick).padding(18.dp)) {
        FoundArt(it, api, Modifier.size(96.dp))
        Spacer(Modifier.height(14.dp))
        Text(it.title, style = MaterialTheme.typography.headlineMedium, color = Shelf.colors.ink, maxLines = 2, overflow = TextOverflow.Ellipsis)
        Spacer(Modifier.height(6.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            val (kind, rest) = it.sub.split(" • ", limit = 2).let { p -> p[0] to p.getOrNull(1) }
            Text(kind, style = MaterialTheme.typography.labelLarge, color = Shelf.colors.ink,
                modifier = Modifier.clip(RoundedCornerShape(50)).background(Shelf.colors.tray).padding(horizontal = 10.dp, vertical = 3.dp))
            if (rest != null) Text("  $rest", style = MaterialTheme.typography.bodyMedium, color = Shelf.colors.ink2, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun ResultRow(title: String, subtitle: String, onClick: () -> Unit, cover: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(52.dp)) { cover() }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}
