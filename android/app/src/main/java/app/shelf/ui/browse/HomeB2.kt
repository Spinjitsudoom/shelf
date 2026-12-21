package app.shelf.ui.browse

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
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
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.layout
import androidx.compose.ui.graphics.Color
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
import kotlinx.coroutines.launch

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

/** On your shelf: covers standing on a plank, what you play most first. */
@Composable
fun ShelfStand(source: LibrarySource, albums: List<Album>, onAlbum: (Int) -> Unit) {
    SectionTitle("On your shelf")
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            albums.forEach { a ->
                Box(Modifier.clickable { onAlbum(a.id) }.semantics { contentDescription = "${a.title} by ${a.artist}" }) {
                    CaseCover(source.coverUrl(a.id, a.cover, 320), a.title, albumColor(a.color, a.title), Modifier.size(124.dp))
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

// ---------- Shelf Radio's dial (docs/superpowers/specs/2026-12-21-radio-dial-design.md) ----------

private const val DIAL_REST_MS = 550L
private val DIAL_STEP = 124.dp

/** Shelf Radio as a dial: a Genres / Decades switch over a scale that turns under a needle. Swipe it or
 *  tap a station; resting on one for a moment plays it ([onStation], `again` false: skipped when it's
 *  already playing). The knob plays the tuned station, or pauses it ([onToggle]) when it's the one on. */
@Composable
fun RadioDial(stations: app.shelf.data.Stations, crowd: Boolean, playingRoute: String?, playing: Boolean, onToggle: () -> Unit,
              onStation: (app.shelf.data.Station, Boolean) -> Unit) {
    val all = mapOf("genres" to stations.genres, "decades" to stations.decades)
    val bands = all.filterValues { b -> b.any { it.key != "you" } }.ifEmpty { all.filterValues { it.isNotEmpty() }.entries.take(1).associate { it.key to it.value } }
    if (bands.isEmpty()) return
    val prefs = androidx.compose.ui.platform.LocalContext.current.getSharedPreferences("shelf.radioDial", android.content.Context.MODE_PRIVATE)
    var band by remember(bands.keys) { mutableStateOf(prefs.getString("band", null)?.takeIf { it in bands } ?: bands.keys.first()) }
    val list = bands.getValue(band)
    val start = list.indexOfFirst { it.key == prefs.getString(band, null) }.coerceAtLeast(0)
    val pos = remember(band, list) { androidx.compose.animation.core.Animatable(start.toFloat()) }
    var moving by remember { mutableStateOf(false) }
    var rest by remember { mutableIntStateOf(0) }  // a new rest after each turn: the station plays after DIAL_REST_MS
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    val nearest = pos.value.roundToIntIn(list.indices)
    val tuned = list[nearest]
    val live = playingRoute == tuned.route

    fun settle(to: Int = pos.value.roundToIntIn(list.indices)) {
        scope.launch {
            pos.animateTo(to.toFloat(), androidx.compose.animation.core.spring(dampingRatio = 0.85f, stiffness = 300f))
            prefs.edit().putString("band", band).putString(band, list[to].key).apply()
            moving = false
            rest++
        }
    }
    androidx.compose.runtime.LaunchedEffect(rest) {
        if (rest == 0) return@LaunchedEffect  // opening Home plays nothing
        kotlinx.coroutines.delay(DIAL_REST_MS)
        if (!moving) onStation(list[pos.value.roundToIntIn(list.indices)], false)
    }

    Surface(color = Theme.colors.sleeve, shape = RoundedCornerShape(14.dp),
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp).border(1.dp, Theme.colors.rule, RoundedCornerShape(14.dp))) {
        Column(Modifier.padding(start = 18.dp, end = 18.dp, top = 18.dp, bottom = 14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("SHELF RADIO", fontSize = 12.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = 1.2.sp, color = Theme.colors.ink2)
                    val off = kotlin.math.abs(pos.value - nearest)
                    val name = if (tuned.key == "you") "your station" else tuned.name
                    Text(when {
                        moving && off > 0.2f -> "Between stations"
                        moving -> "Tuning to ${tuned.name}…"
                        live && !playing -> "Paused on $name"
                        else -> "Tuned to $name"
                    }, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Black,
                        color = if (moving) Theme.colors.ink2 else Theme.colors.ink, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(stationLine(tuned, crowd), style = MaterialTheme.typography.bodyMedium, color = Theme.colors.ink2)
                }
                Spacer(Modifier.width(12.dp))
                Surface(onClick = { if (live) onToggle() else onStation(tuned, true) }, shape = CircleShape, color = Theme.colors.cobalt,
                    modifier = Modifier.size(68.dp).border(5.dp, Theme.colors.rule, CircleShape)
                        .semantics { contentDescription = if (live && playing) "Pause" else "Play ${tuned.name}" }) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(painterResource(if (live && playing) app.shelf.R.drawable.ic_pause else app.shelf.R.drawable.ic_play), null,
                            Modifier.size(30.dp), tint = Theme.colors.cobaltInk)
                    }
                }
            }
            if (bands.size > 1) Row(Modifier.padding(top = 16.dp).clip(RoundedCornerShape(10.dp)).background(Theme.colors.tray).padding(4.dp),
                horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                bands.keys.forEach { b ->
                    val on = b == band
                    Surface(onClick = { if (!on) { band = b; prefs.edit().putString("band", b).apply(); moving = false; rest++ } },  // its own place, then plays
                        shape = RoundedCornerShape(7.dp), color = if (on) Theme.colors.cobalt else Color.Transparent,
                        modifier = Modifier.semantics { contentDescription = if (b == "genres") "Genres" else "Decades" }) {
                        Text(if (b == "genres") "GENRES" else "DECADES", fontSize = 13.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = 0.8.sp,
                            color = if (on) Theme.colors.cobaltInk else Theme.colors.ink2, modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp))
                    }
                }
            }
            Spacer(Modifier.height(10.dp))
            // The scale slides under a fixed needle; swiping turns it, letting go snaps to a station.
            val tick = Theme.colors.rule
            val needle = Theme.colors.cobalt
            val velocity = remember { androidx.compose.ui.input.pointer.util.VelocityTracker() }
            androidx.compose.foundation.layout.BoxWithConstraints(Modifier.fillMaxWidth().height(88.dp).clip(RoundedCornerShape(8.dp))
                .background(Theme.colors.tray)
                .pointerInput(band, list) {
                    val step = DIAL_STEP.toPx()
                    detectHorizontalDragGestures(
                        onDragStart = { velocity.resetTracking(); moving = true },
                        onDragEnd = {
                            val fling = (-velocity.calculateVelocity().x / step * 0.12f).coerceIn(-3f, 3f)
                            settle((pos.value + fling).roundToIntIn(list.indices))
                        },
                        onDragCancel = { settle() },
                    ) { change, dx ->
                        velocity.addPosition(change.uptimeMillis, change.position)
                        change.consume()
                        scope.launch { pos.snapTo((pos.value - dx / step).coerceIn(-0.4f, list.size - 0.6f)) }
                    }
                }
                .semantics { contentDescription = "Tuning dial, ${tuned.name}" }) {
                val centre = constraints.maxWidth / 2f
                Canvas(Modifier.matchParentSize()) {
                    val step = DIAL_STEP.toPx()
                    val first = kotlin.math.floor(pos.value - centre / step).toInt() - 1
                    val last = kotlin.math.ceil(pos.value + centre / step).toInt() + 1
                    for (s in first * 10..last * 10) {
                        val x = centre + (s / 10f - pos.value) * step
                        val major = s % 5 == 0
                        drawLine(tick, Offset(x, 8.dp.toPx()), Offset(x, 8.dp.toPx() + if (major) 26.dp.toPx() else 14.dp.toPx()),
                            strokeWidth = if (major) 2.dp.toPx() else 1.dp.toPx())
                    }
                    drawLine(needle, Offset(centre, 4.dp.toPx()), Offset(centre, 50.dp.toPx()), strokeWidth = 3.dp.toPx())
                }
                list.forEachIndexed { i, s ->
                    val on = i == nearest && kotlin.math.abs(pos.value - i) < 0.2f
                    Text(s.name, fontSize = 13.sp, fontWeight = FontWeight.Bold, maxLines = 1,
                        color = when { s.key == "you" -> Theme.colors.cobalt; on -> Theme.colors.ink; else -> Theme.colors.ink2 },
                        modifier = Modifier
                            .layout { m, c ->
                                val p = m.measure(c.copy(minWidth = 0))
                                val x = centre + (i - pos.value) * DIAL_STEP.toPx() - p.width / 2f
                                layout(p.width, p.height) { p.place(x.toInt(), 52.dp.roundToPx()) }
                            }
                            .clip(RoundedCornerShape(6.dp))
                            .clickable { moving = true; settle(i) }
                            .padding(horizontal = 6.dp, vertical = 4.dp))
                }
            }
        }
    }
}

private fun Float.roundToIntIn(range: IntRange): Int = kotlin.math.round(this).toInt().coerceIn(range.first, range.last)

private fun stationLine(s: app.shelf.data.Station, crowd: Boolean): String = when {
    s.key == "you" -> if (crowd) "Picks up from what you played last, steered by what you play and what other listeners pair together."
                      else "Picks up from what you played last, steered by what you play."
    else -> "${s.name} from your shelf${if (s.artists.isNotEmpty()) ": " + s.artists.joinToString(", ") + "," else ""} and " +
        (if (crowd) "what other listeners play with them." else "what sits well beside them.")
}
