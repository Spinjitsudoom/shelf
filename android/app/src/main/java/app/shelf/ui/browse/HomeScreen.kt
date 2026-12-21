package app.shelf.ui.browse

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import app.shelf.data.Home
import app.shelf.data.HomeRow
import app.shelf.data.LibrarySource
import app.shelf.data.MixSummary
import app.shelf.ui.SignedOutHandler
import app.shelf.ui.common.CoverCard
import app.shelf.ui.common.Load
import app.shelf.ui.common.LoadContent
import app.shelf.ui.common.SectionTitle
import app.shelf.ui.common.Shelf
import app.shelf.ui.common.rememberLoad
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.TapeCover
import app.shelf.ui.covers.albumColor
import java.time.LocalTime
import app.shelf.ui.theme.Shelf as Theme

/** `mixes`: null while they are still being made (Home doesn't wait for them). */
private data class HomeData(val home: Home, val mixes: List<MixSummary>?)

private fun greeting(name: String?): String {
    val h = LocalTime.now().hour
    val part = when { h < 5 -> "Good night"; h < 12 -> "Good morning"; h < 18 -> "Good afternoon"; else -> "Good evening" }
    return name?.let { "$part, ${it.substringBefore(' ')}" } ?: part
}

@Composable
fun HomeScreen(source: LibrarySource, username: String?, onAlbum: (Int) -> Unit, onMix: (String) -> Unit, onPlayAlbum: (Int) -> Unit, signedOut: SignedOutHandler,
               onSettings: () -> Unit = {}, onPeople: (() -> Unit)? = null, onStats: (() -> Unit)? = null,
               onRowUsed: ((String) -> Unit)? = null, onPlayEpisode: ((app.shelf.data.Episode) -> Unit)? = null,
               onPodcast: ((Int) -> Unit)? = null, onRequest: (() -> Unit)? = null,
               pluginRow: (@Composable (HomeRow, () -> Unit) -> Unit)? = null,
               onRadio: ((app.shelf.data.Track) -> Unit)? = null,
               onStation: ((app.shelf.data.Station, Boolean) -> Unit)? = null,
               radioRoute: String? = null, radioPlaying: Boolean = false, onRadioToggle: () -> Unit = {}) {
    // Home and the mixes load side by side: Home draws as soon as it's here, and "Made for you"
    // fills in when the mixes are (making them took 37 s on the owner's server).
    val (state, retry) = rememberLoad("home") { source.home() }
    val (made, retryMade) = rememberLoad("home-mixes") { source.mixes() }
    LoadContent(state, { retry(); retryMade() }, signedOut) { h ->
        val d = HomeData(h, when (made) { is Load.Ready -> made.value; is Load.Failed -> emptyList(); Load.Loading -> null })
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                Row(Modifier.statusBarsPadding().padding(start = 16.dp, end = 4.dp, top = 18.dp, bottom = 6.dp), verticalAlignment = Alignment.Top) {
                    Column(Modifier.weight(1f)) {
                        Text("Home", style = MaterialTheme.typography.displayMedium, color = Theme.colors.ink)
                        Text(greeting(username), style = MaterialTheme.typography.bodyLarge, color = Theme.colors.ink2)
                    }
                    if (onStats != null) androidx.compose.material3.IconButton(onClick = onStats) {
                        androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(app.shelf.R.drawable.ic_stats), "Your listening", tint = Theme.colors.ink)
                    }
                    if (onPeople != null) androidx.compose.material3.IconButton(onClick = onPeople) {
                        androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(app.shelf.R.drawable.ic_artists), "People", tint = Theme.colors.ink)
                    }
                    androidx.compose.material3.IconButton(onClick = onSettings) {
                        androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(app.shelf.R.drawable.ic_settings), "Settings", tint = Theme.colors.ink)
                    }
                }
                // Missing something? Ask for an artist or album.
                if (onRequest != null) androidx.compose.material3.OutlinedButton(onClick = onRequest, modifier = Modifier.padding(start = 16.dp, top = 4.dp, bottom = 4.dp)) {
                    androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(app.shelf.R.drawable.ic_plus), null, Modifier.size(18.dp), tint = Theme.colors.ink)
                    Spacer(Modifier.width(8.dp))
                    Text("Request music", color = Theme.colors.ink)
                }
            }
            // Home B2: Shelf Radio in place of "Jump back in" (offline, or an older server, keeps that).
            val radio = d.home.radio.isNotEmpty() && onRadio != null
            val dial = onStation != null && (d.home.stations.genres.isNotEmpty() || d.home.stations.decades.isNotEmpty())
            if (dial) item(key = "radio") {
                RadioDial(d.home.stations, d.home.crowd, radioRoute, radioPlaying, onRadioToggle) { s, again -> onRowUsed?.invoke("radio"); onStation!!(s, again) }
            } else if (radio) item(key = "radio") { ShelfRadio(d.home.radio, d.home.crowd) { t -> onRowUsed?.invoke("radio"); onRadio!!(t) } }
            val onShelf = d.home.shelf.size >= 3
            if (onShelf) item(key = "shelf") { ShelfStand(source, d.home.shelf) { onRowUsed?.invoke("shelf"); onAlbum(it) } }
            if (!radio && !dial) d.home.recent.firstOrNull()?.let { a ->
                item {
                    SectionTitle("Jump back in")
                    Surface(onClick = { onAlbum(a.id) }, color = Theme.colors.sleeve, shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
                        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                            CaseCover(source.coverUrl(a.id, a.cover, 320), a.title, albumColor(a.color, a.title), Modifier.size(84.dp))
                            Spacer(Modifier.width(14.dp))
                            Column(Modifier.weight(1f)) {
                                Text(a.title, style = MaterialTheme.typography.titleLarge, color = Theme.colors.ink, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                Text(a.artist, style = MaterialTheme.typography.bodyMedium, color = Theme.colors.ink2, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        }
                    }
                }
            }
            // The rows in the order the server picked from your taste and use; offline (or an
            // older server) there's no order, so the usual few.
            val rows = d.home.rows.ifEmpty {
                listOf(HomeRow("mixes"), HomeRow("added", title = "New on the shelf", albums = d.home.added),
                    HomeRow("rediscover", title = "Rediscover", albums = d.home.rediscover))
            }
            rows.forEach { row ->
                val used = { onRowUsed?.invoke(row.key); Unit }
                if (row.key == "mixes") {
                    val mixes = d.mixes
                    if (mixes == null || mixes.isNotEmpty()) item(key = row.key) {
                        SectionTitle("Made for you")
                        if (mixes == null) MixesWaiting()
                        else Shelf(mixes) { m ->
                            CoverCard(m.name, m.description, onClick = { used(); onMix(m.key) }) {
                                TapeCover(m.name, albumColor(m.color, m.name), m.covers.mapNotNull { source.coverUrl(it.albumId, it.cover, 160) })
                            }
                        }
                    }
                    return@forEach
                }
                if (row.kind == "plugin") {  // a plugin's row: drawn from the server's JSON (PluginRows.kt)
                    if (pluginRow != null) item(key = row.key) { pluginRow(row, used) }
                    return@forEach
                }
                if (row.key == "podcasts") {
                    if (row.episodes.isNotEmpty() && onPlayEpisode != null) item(key = row.key) {
                        SectionTitle(row.title ?: "Your podcasts")
                        Shelf(row.episodes) { e ->
                            CoverCard(e.title, e.album, onClick = { used(); onPlayEpisode(e) }) {
                                CaseCover(source.coverUrl(e.albumId, e.cover, 320), e.album, albumColor(null, e.album))
                            }
                        }
                    }
                    return@forEach
                }
                if (row.kind == "played") {  // Because you played …
                    item(key = row.key) { PlayedRow(source, row, onAlbum, onPlayAlbum, used) }
                    return@forEach
                }
                if (onShelf && (row.key == "recent" || row.key == "top")) return@forEach  // they're on the shelf
                // "Jump back in" already shows the latest of Recently played.
                val albums = if (row.key == "recent" && !radio) row.albums.drop(1) else row.albums
                if (albums.isNotEmpty() && row.title != null) item(key = row.key) {
                    SectionTitle(row.title)
                    Shelf(albums) { a ->
                        CoverCard(a.title, a.artist, onClick = { used(); onAlbum(a.id) }) {
                            CaseCover(source.coverUrl(a.id, a.cover, 320), a.title, albumColor(a.color, a.title))
                        }
                    }
                }
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
}

/** "Made for you" while the mixes are still being made: three blank tapes, gently pulsing. */
@Composable
private fun MixesWaiting() {
    val pulse by rememberInfiniteTransition(label = "mixes")
        .animateFloat(1f, 0.45f, infiniteRepeatable(tween(800), RepeatMode.Reverse), label = "pulse")
    Row(Modifier.padding(horizontal = 16.dp).semantics { contentDescription = "Making your mixes" },
        horizontalArrangement = Arrangement.spacedBy(14.dp)) {
        repeat(3) {
            Box(Modifier.size(148.dp).alpha(pulse).clip(RoundedCornerShape(8.dp)).background(Theme.colors.sleeve))
        }
    }
}
