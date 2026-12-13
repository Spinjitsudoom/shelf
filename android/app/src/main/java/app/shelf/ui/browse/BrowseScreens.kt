package app.shelf.ui.browse

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import app.shelf.R
import app.shelf.data.BrowseAll
import app.shelf.data.BrowsePage
import app.shelf.data.CoverRef
import app.shelf.data.LibrarySource
import app.shelf.data.ShelfApi
import app.shelf.data.ShelfError
import app.shelf.playback.PlayContext
import app.shelf.playback.SHUFFLE_ALL
import app.shelf.ui.Routes
import app.shelf.ui.SignedOutHandler
import app.shelf.ui.common.ArtistAvatar
import app.shelf.ui.common.CoverCard
import app.shelf.ui.common.LoadContent
import app.shelf.ui.common.SectionTitle
import app.shelf.ui.common.Shelf
import app.shelf.ui.common.TrackRow
import app.shelf.ui.common.fmtTime
import app.shelf.ui.common.plural
import app.shelf.ui.common.rememberLoad
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.TapeCover
import app.shelf.ui.covers.albumColor
import app.shelf.ui.padFocus
import app.shelf.ui.theme.ArchivoDisplay
import app.shelf.ui.theme.Shelf as Theme
import coil3.compose.AsyncImage
import kotlinx.coroutines.launch

/** One tile on Browse all: a name on a colour, with a cover (or an icon) tilted in its corner. */
data class Tile(val title: String, val color: String?, val cover: String?, val icon: Int?, val route: String)

/** Your library's tiles in the app (its own places: the Library tab holds albums, artists and playlists). */
private val LIBRARY = listOf(
    Triple("Your library", "#2c4fd0", R.drawable.ic_library) to (Routes.LIBRARY to "albums"),
    Triple("Favourites", "#8c3b9c", R.drawable.ic_heart_filled) to (Routes.FAVOURITES to null),
    Triple("Podcasts", "#c2410c", R.drawable.ic_podcast) to (Routes.PODCASTS to null),
    Triple("Made for you", "#7a3db8", R.drawable.ic_sparkle) to (Routes.MADE to null),
    Triple("New releases", "#2a5db0", R.drawable.ic_album_go) to (Routes.RELEASES to null),
    Triple("Friend activity", "#b4235a", R.drawable.ic_artists) to (Routes.PEOPLE to null),
)

@Composable
fun BrowseTileCard(t: Tile, onOpen: (String) -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(10.dp)
    Box(modifier.aspectRatio(16f / 10f).padFocus().clip(shape).background(Color(0xff000000.toInt() or Tiles.color(t.color, t.title)))
        .clickable { onOpen(t.route) }.testTag("browse-tile")) {
        if (t.cover != null) {
            AsyncImage(t.cover, null, contentScale = ContentScale.Crop,
                modifier = Modifier.align(Alignment.BottomEnd).offset(x = 14.dp, y = 6.dp).fillMaxWidth(0.42f).aspectRatio(1f)
                    .rotate(25f).shadow(6.dp, RoundedCornerShape(4.dp)).clip(RoundedCornerShape(4.dp)))
        } else if (t.icon != null) {
            Icon(painterResource(t.icon), null, tint = Color.White.copy(alpha = .5f),
                modifier = Modifier.align(Alignment.BottomEnd).offset(x = 8.dp, y = 4.dp).fillMaxWidth(0.38f).aspectRatio(1f).rotate(25f))
        }
        Text(t.title, style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.ExtraBold), color = Color.White,
            maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(12.dp).fillMaxWidth(0.75f))
    }
}

/** Tiles two to a row, in a list. */
fun LazyListScope.tileGrid(key: String, tiles: List<Tile>, onOpen: (String) -> Unit) {
    itemsIndexed(tiles.chunked(2), key = { i, _ -> "$key-$i" }) { _, pair ->
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            pair.forEach { BrowseTileCard(it, onOpen, Modifier.weight(1f)) }
            if (pair.size == 1) Spacer(Modifier.weight(1f))
        }
    }
}

/** Your library, Genres and Decades (under the search box while nothing is typed). */
fun LazyListScope.browseSections(data: BrowseAll?, cover: (CoverRef?) -> String?, onOpen: (String) -> Unit) {
    item(key = "browse-title") { SectionTitle("Browse all") }
    item(key = "browse-library") { Text("Your library", style = MaterialTheme.typography.titleMedium, color = Theme.colors.ink2, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) }
    tileGrid("library", LIBRARY.map { (look, place) ->
        val (title, color, icon) = look
        Tile(title, color, place.second?.let { cover(data?.library?.get(it)?.cover) }, icon, place.first)
    }, onOpen)
    if (!data?.genres.isNullOrEmpty()) {
        item(key = "browse-genres") { SectionTitle("Genres") }
        tileGrid("genres", data!!.genres.map { Tile(it.name, it.color, cover(it.cover), null, Routes.genre(it.genre, null)) }, onOpen)
    }
    if (!data?.decades.isNullOrEmpty()) {
        item(key = "browse-decades") { SectionTitle("Decades") }
        tileGrid("decades", data!!.decades.map { Tile(it.name, it.color, cover(it.cover), null, Routes.genre(null, it.decade)) }, onOpen)
    }
}

/** Every mix of the day in one place. */
@Composable
fun MadeForYouScreen(source: LibrarySource, onMix: (String) -> Unit, onBack: () -> Unit, signedOut: SignedOutHandler) {
    val (state, retry) = rememberLoad("made") { source.mixes() }
    LoadContent(state, retry, signedOut, onBack) { mixes ->
        Box(Modifier.fillMaxSize()) {
            LazyVerticalGrid(GridCells.Adaptive(150.dp), Modifier.fillMaxSize().statusBarsPadding(),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(start = 16.dp, end = 16.dp, top = 56.dp, bottom = 24.dp),
                horizontalArrangement = Arrangement.spacedBy(14.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
                item(span = { androidx.compose.foundation.lazy.grid.GridItemSpan(maxLineSpan) }) {
                    Text("Made for you", style = MaterialTheme.typography.displayMedium, color = Theme.colors.ink)
                }
                if (mixes.isEmpty()) item(span = { androidx.compose.foundation.lazy.grid.GridItemSpan(maxLineSpan) }) {
                    Text("Nothing made for you yet. Play some music and your mixes turn up here.", style = MaterialTheme.typography.bodyLarge, color = Theme.colors.ink2)
                }
                items(mixes, key = { it.key }) { m ->
                    CoverCard(m.name, m.description, width = 170.dp, onClick = { onMix(m.key) }) {
                        TapeCover(m.name, albumColor(m.color, m.name), m.covers.mapNotNull { source.coverUrl(it.albumId, it.cover, 160) })
                    }
                }
            }
            IconButton(onClick = onBack, modifier = Modifier.statusBarsPadding().padding(4.dp)) {
                Icon(painterResource(R.drawable.ic_back), contentDescription = "Back", tint = Theme.colors.ink)
            }
        }
    }
}

/** How a page's subject reads in a sentence: "rock", "90s rock", "1990s". */
fun sliceWords(p: BrowsePage) = if (p.genre != null) p.title.lowercase() else p.title

/** A genre's page, a decade's, or both ("90s Rock"): its mixes, artists, albums, songs, and pages near it. */
@Composable
fun GenreScreen(genre: String?, decade: Int?, api: ShelfApi, source: LibrarySource, onPlay: OnPlay, onMix: (String) -> Unit, onAlbum: (Int) -> Unit,
                onArtist: (String) -> Unit, onOpen: (String) -> Unit, onBack: () -> Unit, signedOut: SignedOutHandler, say: (String) -> Unit = {}) {
    val (state, retry) = rememberLoad("genre", genre, decade) { api.browsePage(genre, decade) }
    val scope = rememberCoroutineScope()
    LoadContent(state, retry, signedOut, onBack) { p ->
        val color = Color(0xff000000.toInt() or Tiles.color(p.color, p.title))
        val deep = lerp(color, Color.Black, 0.22f)
        val route = Routes.genre(p.genre, p.decade)
        val ctx = PlayContext(p.title, route)
        val words = sliceWords(p)
        val cover = { c: CoverRef? -> c?.let { api.coverUrl(it.albumId, it.cover, 320) } }
        Box(Modifier.fillMaxSize()) {
            LazyColumn(Modifier.fillMaxSize().testTag("genre-page")) {
                item(key = "hero") {
                    Box(Modifier.fillMaxWidth().background(Brush.verticalGradient(listOf(color, deep)))) {
                        cover(p.cover)?.let {
                            AsyncImage(it, null, contentScale = ContentScale.Crop, modifier = Modifier.align(Alignment.TopEnd).statusBarsPadding()
                                .padding(top = 40.dp, end = 18.dp).size(112.dp).rotate(14f).shadow(10.dp, RoundedCornerShape(6.dp)).clip(RoundedCornerShape(6.dp)))
                        }
                        Column(Modifier.statusBarsPadding().padding(top = 56.dp, start = 20.dp, end = 20.dp, bottom = 22.dp)) {
                            Text(p.kind.uppercase(), style = MaterialTheme.typography.labelMedium, color = Color.White.copy(alpha = .85f))
                            Text(p.title, style = MaterialTheme.typography.displayMedium.copy(fontFamily = ArchivoDisplay), color = Color.White,
                                modifier = Modifier.fillMaxWidth(0.66f))
                            Spacer(Modifier.height(4.dp))
                            Text("${plural(p.songs, "song")} on your shelf", style = MaterialTheme.typography.bodyMedium, color = Color.White.copy(alpha = .85f))
                            Spacer(Modifier.height(16.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                                if (p.mixes.isNotEmpty()) Button(onClick = {
                                    val first = p.mixes[0]
                                    scope.launch {
                                        try {
                                            val m = source.mix(first.key)
                                            onPlay(m.tracks, 0, PlayContext(m.name, Routes.mix(m.key)))
                                        } catch (e: ShelfError) { say(e.message ?: "Couldn’t reach the server") }
                                    }
                                }, colors = ButtonDefaults.buttonColors(containerColor = Color.White, contentColor = Color(0xff1c2029))) {
                                    Icon(painterResource(R.drawable.ic_play), null, Modifier.size(20.dp)); Spacer(Modifier.width(8.dp)); Text("Play")
                                }
                                OutlinedButton(onClick = { onPlay(p.shuffle, SHUFFLE_ALL, ctx) }, enabled = p.shuffle.isNotEmpty(),
                                    colors = ButtonDefaults.outlinedButtonColors(contentColor = Color.White)) {
                                    Icon(painterResource(R.drawable.ic_shuffle), null, Modifier.size(20.dp)); Spacer(Modifier.width(8.dp)); Text("Shuffle")
                                }
                            }
                        }
                    }
                    Box(Modifier.fillMaxWidth().height(48.dp).background(Brush.verticalGradient(listOf(deep, Theme.colors.tray))))
                }
                if (p.mixes.isNotEmpty()) {
                    item(key = "mixes") {
                        SectionTitle("Mixes from your $words")
                        Shelf(p.mixes) { m ->
                            CoverCard(m.name, m.description, onClick = { onMix(m.key) }) {
                                TapeCover(m.name, albumColor(m.color, m.name), m.covers.mapNotNull { source.coverUrl(it.albumId, it.cover, 160) })
                            }
                        }
                    }
                }
                if (p.artists.isNotEmpty()) item(key = "artists") {
                    SectionTitle("Top $words artists")
                    Shelf(p.artists) { a ->
                        CoverCard(a.name, "Artist", width = 128.dp, onClick = { onArtist(a.name) }) {
                            ArtistAvatar(a.coverAlbumId?.let { api.coverUrl(it, a.cover, 320) }, a.name, albumColor(null, a.name), Modifier.fillMaxSize())
                        }
                    }
                }
                if (p.albums.isNotEmpty()) item(key = "albums") {
                    SectionTitle("${p.title} albums")
                    Shelf(p.albums) { a ->
                        CoverCard(a.title, listOfNotNull(a.artist, a.year?.toString()).joinToString(", "), onClick = { onAlbum(a.id) }) {
                            CaseCover(api.coverUrl(a.id, a.cover, 320), a.title, albumColor(a.color, a.title), Modifier.fillMaxSize())
                        }
                    }
                }
                if (p.tracks.isNotEmpty()) {
                    item(key = "songs") { SectionTitle("Top $words songs") }
                    itemsIndexed(p.tracks, key = { i, t -> "song-$i-${t.id}" }) { i, t ->
                        TrackRow(null, t.title, "${t.artist}, ${t.album}", fmtTime(t.duration), onClick = { onPlay(p.tracks, i, ctx) },
                            coverUrl = source.coverUrl(t.albumId, t.cover, 160), coverColor = app.shelf.ui.covers.fallbackColor(t.album), track = t)
                    }
                }
                if (p.slices.isNotEmpty()) {
                    item(key = "slices") { SectionTitle("${p.title} by ${if (p.genre != null) "decade" else "genre"}") }
                    tileGrid("slices", p.slices.map { Tile(it.name, it.color, cover(it.cover), null, Routes.genre(it.genre, it.decade)) }, onOpen)
                }
                if (p.near.isNotEmpty()) {
                    item(key = "near") { SectionTitle("Near $words") }
                    tileGrid("near", p.near.map { Tile(it.name, it.color, cover(it.cover), null, Routes.genre(it.genre, null)) }, onOpen)
                }
                item(key = "end") { Spacer(Modifier.height(24.dp)) }
            }
            IconButton(onClick = onBack, modifier = Modifier.statusBarsPadding().padding(4.dp)) {
                Icon(painterResource(R.drawable.ic_back), contentDescription = "Back", tint = Color.White)
            }
        }
    }
}
