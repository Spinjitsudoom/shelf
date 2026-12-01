package app.shelf.ui.browse

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import kotlinx.coroutines.launch
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import app.shelf.R
import app.shelf.data.Album
import app.shelf.data.LibrarySource
import app.shelf.playback.PlayContext
import app.shelf.ui.SignedOutHandler
import app.shelf.ui.Routes
import app.shelf.ui.common.CoverCard
import app.shelf.ui.common.LoadContent
import app.shelf.ui.common.SectionTitle
import app.shelf.ui.common.Shelf
import app.shelf.ui.common.TrackRow
import app.shelf.ui.common.fmtTime
import app.shelf.ui.common.heroBrush
import app.shelf.ui.common.plural
import app.shelf.ui.common.rememberLoad
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.albumColor
import app.shelf.ui.theme.ArchivoDisplay
import app.shelf.ui.theme.Shelf as Theme

/** The kinds of release the artist page can show on their own, as on the web's Discography. */
private enum class Releases(val label: String, val keep: (Album) -> Boolean) {
    Popular("Popular", { true }),
    Albums("Albums", { it.kind == null || it.kind == "album" }),
    Singles("Singles and EPs", { it.kind == "single" || it.kind == "ep" }),
    Compilations("Compilations", { it.kind == "compilation" }),
}

private fun releaseSub(a: Album): String =
    listOfNotNull(a.year?.toString(), when (a.kind) { "ep" -> "EP"; "single" -> "Single"; "compilation" -> "Compilation"; else -> "Album" })
        .joinToString(", ")

@Composable
fun ArtistScreen(name: String, source: LibrarySource, onPlay: OnPlay, onAlbum: (Int) -> Unit, onBack: () -> Unit, signedOut: SignedOutHandler,
                 onRadio: (() -> Unit)? = null, onFollow: (suspend (Boolean) -> Unit)? = null) {
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    val (state, retry) = rememberLoad(name) { source.artist(name) }
    LoadContent(state, retry, signedOut, onBack) { a ->
        val color = a.albums.firstOrNull()?.let { albumColor(it.color, it.title) } ?: albumColor(null, a.name)
        val ctx = PlayContext(a.name, Routes.artist(a.name))
        val popular = a.popular.take(5)
        var following by androidx.compose.runtime.remember(a) { androidx.compose.runtime.mutableStateOf(a.following) }
        // Only the kinds this artist has; with just one kind there's nothing to pick.
        val kinds = Releases.entries.filter { it == Releases.Popular || a.albums.any(it.keep) }
        var which by androidx.compose.runtime.saveable.rememberSaveable(a.name) { androidx.compose.runtime.mutableStateOf(Releases.Popular.name) }
        // "Show all": every release in a grid down the page, instead of one row to scroll sideways.
        var all by androidx.compose.runtime.saveable.rememberSaveable(a.name) { androidx.compose.runtime.mutableStateOf(false) }
        val cardWidth = ((androidx.compose.ui.platform.LocalConfiguration.current.screenWidthDp - 32 - 14) / 2).coerceIn(120, 240).dp
        val showing = Releases.valueOf(which).let { k ->
            val list = a.albums.filter(k.keep)
            if (k == Releases.Popular) list.sortedWith(compareByDescending<Album> { it.plays }.thenByDescending { it.year ?: 0 }) else list
        }
        Box(Modifier.fillMaxSize()) {
            LazyColumn(Modifier.fillMaxSize()) {
                item {
                    Column(Modifier.fillMaxWidth().background(heroBrush(color, Theme.colors.tray)).statusBarsPadding().padding(start = 20.dp, end = 20.dp, top = 96.dp, bottom = 16.dp)) {
                        Text(a.name, style = pageTitleStyle(a.name).copy(fontFamily = ArchivoDisplay), color = Theme.colors.ink)
                        Text(listOf(plural(a.albums.size, "release"), plural(a.popular.size.coerceAtLeast(popular.size), "popular song")).joinToString(", "),
                            style = MaterialTheme.typography.bodyMedium, color = Theme.colors.ink2)
                        Spacer(Modifier.height(16.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            Button(onClick = { if (a.popular.isNotEmpty()) onPlay(a.popular, 0, ctx) }, enabled = a.popular.isNotEmpty(),
                                colors = ButtonDefaults.buttonColors(containerColor = Theme.colors.cobalt, contentColor = Theme.colors.cobaltInk)) {
                                Icon(painterResource(R.drawable.ic_play), null, Modifier.size(20.dp)); Spacer(Modifier.size(8.dp)); Text("Play")
                            }
                            if (onRadio != null) androidx.compose.material3.OutlinedButton(onClick = onRadio) {
                                Icon(painterResource(R.drawable.ic_radio), null, Modifier.size(20.dp), tint = Theme.colors.ink); Spacer(Modifier.size(8.dp)); Text("Radio", color = Theme.colors.ink)
                            }
                            if (onFollow != null) androidx.compose.material3.OutlinedButton(onClick = {
                                val on = !following
                                following = on
                                scope.launch { try { onFollow(on) } catch (e: app.shelf.data.ShelfError) { following = !on } }
                            }, border = androidx.compose.foundation.BorderStroke(1.dp, if (following) Theme.colors.cobalt else Theme.colors.ink2)) {
                                Text(if (following) "Following" else "Follow", color = if (following) Theme.colors.cobalt else Theme.colors.ink)
                            }
                            app.shelf.ui.common.PluginActionsButton("artist", name = name)
                        }
                    }
                }
                item(key = "plugin-panels") { app.shelf.ui.web.ScreenPanels("artist", name = name) }
                if (popular.isNotEmpty()) item { SectionTitle("Popular") }
                itemsIndexed(popular) { i, t ->
                    TrackRow(null, t.title, t.album, fmtTime(t.duration), { onPlay(popular, i, ctx) },
                        coverUrl = source.coverUrl(t.albumId, t.cover, 160), coverColor = albumColor(null, t.album), track = t)
                }
                if (a.albums.isNotEmpty()) item {
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(end = 8.dp)) {
                        SectionTitle("Releases", Modifier.weight(1f))
                        if (a.albums.size > 2) androidx.compose.material3.TextButton(onClick = { all = !all }) {
                            Text(if (all) "Show less" else "Show all", color = Theme.colors.cobalt)
                        }
                    }
                    if (kinds.size > 2) LazyRow(contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 16.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(bottom = 8.dp)) {
                        items(kinds) { k ->
                            FilterChip(selected = which == k.name, onClick = { which = k.name }, label = { Text(k.label) },
                                colors = FilterChipDefaults.filterChipColors(selectedContainerColor = Theme.colors.cobalt,
                                    selectedLabelColor = Theme.colors.cobaltInk, labelColor = Theme.colors.ink))
                        }
                    }
                    if (!all) androidx.compose.runtime.key(which) { Shelf(showing) { al ->
                        CoverCard(al.title, releaseSub(al), onClick = { onAlbum(al.id) }) {
                            CaseCover(source.coverUrl(al.id, al.cover, 320), al.title, albumColor(al.color, al.title))
                        }
                    } }
                }
                if (all) itemsIndexed(showing.chunked(2), key = { i, _ -> "releases-$which-$i" }) { _, pair ->
                    Row(Modifier.padding(horizontal = 16.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        for (al in pair) CoverCard(al.title, releaseSub(al), width = cardWidth, onClick = { onAlbum(al.id) }) {
                            CaseCover(source.coverUrl(al.id, al.cover, 480), al.title, albumColor(al.color, al.title))
                        }
                    }
                }
                if (a.appearsOn.isNotEmpty()) item {
                    SectionTitle("Appears on")
                    Shelf(a.appearsOn) { al ->
                        CoverCard(al.title, al.artist, onClick = { onAlbum(al.id) }) {
                            CaseCover(source.coverUrl(al.id, al.cover, 320), al.title, albumColor(al.color, al.title))
                        }
                    }
                }
                item { Spacer(Modifier.height(24.dp)) }
            }
            // On a solid circle: it stays easy to see over the coloured header and the list scrolling under it.
            IconButton(onClick = onBack, modifier = Modifier.statusBarsPadding().padding(8.dp),
                colors = androidx.compose.material3.IconButtonDefaults.iconButtonColors(containerColor = Theme.colors.sleeve.copy(alpha = .85f))) {
                Icon(painterResource(R.drawable.ic_back), contentDescription = "Back", tint = Theme.colors.ink)
            }
        }
    }
}
