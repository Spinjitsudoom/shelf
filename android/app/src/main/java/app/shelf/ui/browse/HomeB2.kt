package app.shelf.ui.browse

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.layout.layout
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.shelf.data.Album
import app.shelf.data.HomeRow
import app.shelf.data.LibrarySource
import app.shelf.data.Track
import app.shelf.ui.common.SectionTitle
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.albumColor
import app.shelf.ui.theme.Shelf as Theme

/** Home B2 (docs/superpowers/specs/2026-12-21-home-b2-design.md), the same sections as the web app. */

private val WHY = mapOf("crowd" to "Listeners pair them", "sound" to "Sounds alike", "era" to "Same era",
    "genre" to "Same genre", "together" to "Played together here")

/** Shelf Radio: a dial of the songs you played last (three on a phone); the knob or a song plays its radio. */
@Composable
fun ShelfRadio(seeds: List<Track>, crowd: Boolean, onRadio: (Track) -> Unit) {
    val dial = seeds.take(3)
    var on by remember(dial) { mutableIntStateOf(0) }
    val tuned = dial.getOrNull(on) ?: return
    Surface(color = Theme.colors.sleeve, shape = RoundedCornerShape(14.dp),
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp).border(1.dp, Theme.colors.rule, RoundedCornerShape(14.dp))) {
        Column(Modifier.padding(start = 18.dp, end = 18.dp, top = 18.dp, bottom = 12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("SHELF RADIO", fontSize = 12.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = 1.2.sp, color = Theme.colors.ink2)
                    Text("Tuned to ${tuned.title}", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Black,
                        color = Theme.colors.ink, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(if (crowd) "Plays on from your own shelf, steered by what you play and what other listeners pair together."
                         else "Plays on from your own shelf, steered by what you play.",
                        style = MaterialTheme.typography.bodyMedium, color = Theme.colors.ink2)
                }
                Spacer(Modifier.width(12.dp))
                Surface(onClick = { onRadio(tuned) }, shape = CircleShape, color = Theme.colors.cobalt,
                    modifier = Modifier.size(68.dp).border(5.dp, Theme.colors.rule, CircleShape).semantics { contentDescription = "Play ${tuned.title} radio" }) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(painterResource(app.shelf.R.drawable.ic_play), null, Modifier.size(30.dp), tint = Theme.colors.cobaltInk)
                    }
                }
            }
            Spacer(Modifier.height(14.dp))
            // The dial: a tuning scale behind the songs, a needle over the one it's tuned to.
            val tick = Theme.colors.rule
            Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(Theme.colors.tray)) {
                Canvas(Modifier.matchParentSize()) {
                    val n = 30
                    for (i in 0..n) {
                        val x = 10.dp.toPx() + (size.width - 20.dp.toPx()) * i / n
                        val h = if (i % 5 == 0) 22.dp.toPx() else 12.dp.toPx()
                        drawLine(tick, Offset(x, 8.dp.toPx()), Offset(x, 8.dp.toPx() + h), strokeWidth = 2.dp.toPx())
                    }
                }
                Row(Modifier.fillMaxWidth().padding(start = 6.dp, end = 6.dp, top = 6.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                    dial.forEachIndexed { i, t ->
                        Column(Modifier.weight(1f, fill = false).clip(RoundedCornerShape(6.dp))
                            .clickable { on = i; onRadio(t) }.padding(horizontal = 6.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                            Box(Modifier.width(3.dp).height(30.dp).background(if (i == on) Theme.colors.cobalt else Color.Transparent, RoundedCornerShape(2.dp)))
                            Text(t.title, fontSize = 14.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                color = if (i == on) Theme.colors.ink else Theme.colors.ink2, modifier = Modifier.padding(vertical = 8.dp))
                        }
                    }
                }
            }
        }
    }
}

/** Turns its content a quarter turn, taking the turned size: a spine's title running down it. */
private fun Modifier.sideways() = this
    .layout { m, c ->
        val p = m.measure(c.copy(minWidth = 0, minHeight = 0, maxWidth = c.maxHeight, maxHeight = c.maxWidth))
        layout(p.height, p.width) { p.place(-(p.width - p.height) / 2, (p.width - p.height) / 2) }
    }
    .rotate(90f)

/** On your shelf: the first two face out, the rest as spines standing on a plank. */
@Composable
fun ShelfStand(source: LibrarySource, albums: List<Album>, onAlbum: (Int) -> Unit) {
    SectionTitle("On your shelf")
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.spacedBy(3.dp)) {
            albums.forEach { a ->
                val color = albumColor(a.color, a.title)
                if (a.face) {
                    Box(Modifier.padding(horizontal = 6.dp).clickable { onAlbum(a.id) }.semantics { contentDescription = "${a.title} by ${a.artist}" }) {
                        CaseCover(source.coverUrl(a.id, a.cover, 320), a.title, color, Modifier.size(132.dp))
                    }
                } else {
                    Box(Modifier.width(34.dp).height((128 + (a.id * 37) % 22).dp).clip(RoundedCornerShape(2.dp)).background(color)
                        .clickable { onAlbum(a.id) }.semantics { contentDescription = "${a.title} by ${a.artist}" }
                        .padding(vertical = 10.dp), contentAlignment = Alignment.TopCenter) {
                        Text(a.title, fontSize = 12.sp, fontWeight = FontWeight.ExtraBold, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            color = if (color.luminance() > 0.36f) Color(0xFF14161B) else Color.White, modifier = Modifier.sideways())
                    }
                }
            }
        }
        Box(Modifier.fillMaxWidth().padding(horizontal = 16.dp).height(10.dp).clip(RoundedCornerShape(2.dp)).background(Theme.colors.rule))
    }
}

/** Because you played …: the best pick you've never played, big, then the rest with their reasons. */
@Composable
fun PlayedRow(source: LibrarySource, row: HomeRow, onAlbum: (Int) -> Unit, onPlayAlbum: (Int) -> Unit, used: () -> Unit) {
    val f = row.albums.firstOrNull() ?: return
    SectionTitle(row.title ?: "Because you played")
    Surface(onClick = { used(); onAlbum(f.id) }, color = Theme.colors.sleeve, shape = RoundedCornerShape(12.dp),
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
        Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
            CaseCover(source.coverUrl(f.id, f.cover, 320), f.title, albumColor(f.color, f.title), Modifier.size(112.dp))
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(if (f.why == "crowd") "Listeners’ first pick" else "Top pick", fontSize = 13.sp, fontWeight = FontWeight.Bold, color = Theme.colors.cobalt)
                Text(f.title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.ExtraBold, color = Theme.colors.ink,
                    maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text("${f.artist} · ${if (f.played) "you’ve played it before" else "on your shelf, never played"}",
                    style = MaterialTheme.typography.bodySmall, color = Theme.colors.ink2, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Spacer(Modifier.height(8.dp))
                Button(onClick = { used(); onPlayAlbum(f.id) }, colors = ButtonDefaults.buttonColors(containerColor = Theme.colors.cobalt, contentColor = Theme.colors.cobaltInk)) {
                    Icon(painterResource(app.shelf.R.drawable.ic_play), null, Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Play")
                }
            }
        }
    }
    Column(Modifier.padding(top = 6.dp)) {
        row.albums.drop(1).take(5).forEach { a ->
            Row(Modifier.fillMaxWidth().clickable { used(); onAlbum(a.id) }.padding(horizontal = 16.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically) {
                CaseCover(source.coverUrl(a.id, a.cover, 160), a.title, albumColor(a.color, a.title), Modifier.size(48.dp))
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(a.title, fontWeight = FontWeight.Bold, color = Theme.colors.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(a.artist, style = MaterialTheme.typography.bodySmall, color = Theme.colors.ink2, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                WHY[a.why]?.let { Text(it, fontSize = 12.sp, color = Theme.colors.ink2, modifier = Modifier.padding(start = 8.dp)) }
            }
        }
    }
}
