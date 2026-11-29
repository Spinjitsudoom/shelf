package app.shelf.ui.browse

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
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
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import app.shelf.R
import app.shelf.data.ShelfApi
import app.shelf.data.Track
import app.shelf.playback.PlayContext
import app.shelf.ui.SignedOutHandler
import app.shelf.ui.common.ArtistAvatar
import app.shelf.ui.common.LoadContent
import app.shelf.ui.common.MosaicCover
import app.shelf.ui.common.SectionTitle
import app.shelf.ui.common.TrackRow
import app.shelf.ui.common.fmtTime
import app.shelf.ui.common.plural
import app.shelf.ui.common.rememberLoad
import app.shelf.ui.covers.albumColor
import app.shelf.ui.theme.Shelf

/** Someone on this server: their public playlists and, if they share their listening, the artists
 * and songs they've played most this month (as on the web, #/user/{id}). Your own shows you what
 * others see. */
@Composable
fun ProfileScreen(id: Int, api: ShelfApi, onPlay: (List<Track>, Int, PlayContext) -> Unit, onPlaylist: (Int) -> Unit, onArtist: (String) -> Unit,
                  onBlend: (Int) -> Unit, onBack: () -> Unit, signedOut: SignedOutHandler) {
    val (state, retry) = rememberLoad("profile/$id") { api.profile(id) }
    LoadContent(state, retry, signedOut, onBack) { p ->
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                Row(Modifier.statusBarsPadding().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = onBack) { Icon(painterResource(R.drawable.ic_back), "Back", tint = Shelf.colors.ink) }
                }
            }
            item {
                Column(Modifier.padding(horizontal = 16.dp)) {
                    ArtistAvatar(null, p.username, albumColor(null, p.username), Modifier.size(132.dp))
                    Spacer(Modifier.height(14.dp))
                    Text("Profile", style = MaterialTheme.typography.labelLarge, color = Shelf.colors.ink2)
                    Text(p.username, style = MaterialTheme.typography.displaySmall, color = Shelf.colors.ink, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(plural(p.playlists.size, "public playlist") + if (p.isMe) " • This is how others see you" else "",
                        style = MaterialTheme.typography.bodyMedium, color = Shelf.colors.ink2)
                    if (p.canBlend) Button(onClick = { onBlend(p.id) }, modifier = Modifier.padding(top = 14.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = Shelf.colors.cobalt, contentColor = Shelf.colors.cobaltInk)) { Text("Make a Blend") }
                }
            }
            if (p.topArtists.isNotEmpty()) {
                item { SectionTitle("Top artists this month", Modifier.padding(top = 12.dp)) }
                item {
                    LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                        items(p.topArtists, key = { it.name }) { a ->
                            Column(Modifier.width(120.dp).clickable { onArtist(a.name) }) {
                                ArtistAvatar(a.coverAlbumId?.let { api.coverUrl(it, a.cover, 320) }, a.name, albumColor(null, a.name), Modifier.size(120.dp))
                                Text(a.name, style = MaterialTheme.typography.titleSmall, color = Shelf.colors.ink, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.padding(top = 8.dp))
                                Text("Artist", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                            }
                        }
                    }
                }
            }
            if (p.topTracks.isNotEmpty()) {
                item { SectionTitle("Top songs this month", Modifier.padding(top = 12.dp)) }
                itemsIndexed(p.topTracks, key = { _, t -> "t${t.id}" }) { i, t ->
                    TrackRow(null, t.title, "${t.artist}, ${t.album}", fmtTime(t.duration),
                        { onPlay(p.topTracks, i, PlayContext("${p.username}’s top songs", "profile/${p.id}")) },
                        coverUrl = api.coverUrl(t.albumId, t.cover, 160), coverColor = albumColor(null, t.album), track = t)
                }
            }
            if (p.playlists.isNotEmpty()) {
                item { SectionTitle("Public playlists", Modifier.padding(top = 12.dp)) }
                items(p.playlists, key = { "p${it.id}" }) { pl ->
                    Row(Modifier.fillMaxWidth().clickable { onPlaylist(pl.id) }.padding(horizontal = 16.dp, vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                        MosaicCover(pl.covers.mapNotNull { api.coverUrl(it.albumId, it.cover, 160) }, pl.name, albumColor(null, pl.name), Modifier.size(52.dp))
                        Spacer(Modifier.width(14.dp))
                        Column(Modifier.weight(1f)) {
                            Text(pl.name, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(plural(pl.trackCount, "song") + if (pl.shared == 2) ", collaborative" else "", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                        }
                    }
                }
            }
            if (p.playlists.isEmpty() && p.topTracks.isEmpty()) item {
                Text(
                    if (p.isMe) "Nothing here yet. Make a playlist public and it shows here, and so do your top artists and songs while “Share what I play” is on in Settings."
                    else if (p.sharesListening) "${p.username} hasn’t shared anything yet. Their public playlists and what they play most show up here."
                    else "${p.username} hasn’t shared anything yet. They keep their listening to themselves.",
                    style = MaterialTheme.typography.bodyMedium, color = Shelf.colors.ink2, modifier = Modifier.padding(16.dp))
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
}
