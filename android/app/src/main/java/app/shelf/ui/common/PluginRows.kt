package app.shelf.ui.common

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import app.shelf.data.HomeRow
import app.shelf.data.PluginCard
import app.shelf.data.Track
import app.shelf.playback.PlayContext
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.albumColor
import app.shelf.ui.theme.Shelf
import coil3.compose.AsyncImage

/** What tapping things in a plugin's row does: the app hands these in (Home, search). */
class PluginLinks(
    val onPlay: (List<Track>, Int, PlayContext) -> Unit,
    val onAlbum: (Int) -> Unit,
    val onArtist: (String) -> Unit,
    val onPlaylist: (Int) -> Unit,
    val onPage: (plugin: String, page: String) -> Unit,   // one of the plugin's pages, in the web view
    val onRoute: (plugin: String, path: String) -> Unit,  // its route: songs to play, or a message
)

/**
 * A plugin's row on Home (or its section in search), drawn from the server's JSON alone, so a
 * new plugin needs no app update: songs, albums, artists, playlists or free-form cards.
 * `cover(albumId, version, size)` gives a cover's address.
 */
@Composable
fun PluginRow(row: HomeRow, cover: (Int, String?, Int) -> String?, links: PluginLinks, onUsed: () -> Unit = {},
              address: (String) -> String = { it }) {
    val plugin = row.plugin ?: return
    val title = row.title ?: return
    Column {
        SectionTitle(title)
        if (!row.subtitle.isNullOrBlank()) Text(row.subtitle, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2,
            modifier = Modifier.padding(start = 16.dp, bottom = 6.dp))
        when {
            row.songs.isNotEmpty() -> Shelf(row.songs) { t ->
                // A song from a plugin plays on its own, and Autoplay carries on.
                CoverCard(t.title, t.artist, onClick = { onUsed(); links.onPlay(listOf(t), 0, PlayContext(title, "home")) }) {
                    CaseCover(cover(t.albumId, t.cover, 320), t.album, albumColor(null, t.album))
                }
            }
            row.albums.isNotEmpty() -> Shelf(row.albums) { a ->
                CoverCard(a.title, a.artist, onClick = { onUsed(); links.onAlbum(a.id) }) {
                    CaseCover(cover(a.id, a.cover, 320), a.title, albumColor(a.color, a.title))
                }
            }
            row.artists.isNotEmpty() -> Shelf(row.artists) { a ->
                CoverCard(a.name, "Artist", onClick = { onUsed(); links.onArtist(a.name) }) {
                    ArtistAvatar(a.coverAlbumId?.let { cover(it, a.cover, 320) }, a.name, albumColor(null, a.name))
                }
            }
            row.playlists.isNotEmpty() -> Shelf(row.playlists) { p ->
                CoverCard(p.name, p.owner?.takeIf { !p.mine }?.let { "By ${it.username}" } ?: plural(p.trackCount, "song"),
                    onClick = { onUsed(); links.onPlaylist(p.id) }) {
                    MosaicCover(p.covers.mapNotNull { cover(it.albumId, it.cover, 160) }, p.name, albumColor(null, p.name))
                }
            }
            row.cards.isNotEmpty() -> Shelf(row.cards) { c ->
                CoverCard(c.title, c.subtitle.ifBlank { null }, onClick = { onUsed(); follow(plugin, title, c, links) }) { CardArt(c, address) }
            }
        }
    }
}

/** Where a card goes: an album, artist or playlist, a song to play, a page, or a route. Anything else: nowhere. */
private fun follow(plugin: String, title: String, c: PluginCard, links: PluginLinks) {
    val (kind, value) = c.link?.entries?.singleOrNull()?.let { it.key to it.value.content } ?: return
    when (kind) {
        "album" -> value.toIntOrNull()?.let(links.onAlbum)
        "artist" -> links.onArtist(value)
        "playlist" -> value.toIntOrNull()?.let(links.onPlaylist)
        "song" -> c.song?.let { links.onPlay(listOf(it), 0, PlayContext(title, "home")) }
        "page" -> links.onPage(plugin, value)
        "route" -> links.onRoute(plugin, value)
    }
}

/** A card's picture (one on the server, "/plugins/…", made whole by `address`), or its first letter on a colour of its own. */
@Composable
private fun CardArt(c: PluginCard, address: (String) -> String) {
    val shape = RoundedCornerShape(8.dp)
    Box(Modifier.fillMaxSize().clip(shape).background(albumColor(null, c.title)), contentAlignment = Alignment.Center) {
        Text(c.title.take(1).uppercase(), style = MaterialTheme.typography.displaySmall, color = Color.White)
        if (!c.image.isNullOrBlank()) AsyncImage(if (c.image.startsWith("/")) address(c.image) else c.image, null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
    }
}
