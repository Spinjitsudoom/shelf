package app.shelf.ui.player

import android.provider.Settings
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import app.shelf.R
import app.shelf.data.LibrarySource
import app.shelf.data.Track
import app.shelf.playback.PlayerConnection
import app.shelf.playback.PlayerUi
import app.shelf.ui.common.ArtistLinks
import app.shelf.ui.common.fmtTime
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.albumColor
import app.shelf.ui.covers.fallbackColor
import app.shelf.ui.theme.Shelf
import androidx.media3.common.Player

/** Now Playing: the album's colour behind it, the case with its CD turning, and every control. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NowPlayingScreen(state: PlayerUi, source: LibrarySource, player: PlayerConnection, onArtist: (String) -> Unit, onContext: (String) -> Unit, onClose: () -> Unit,
                     liked: Boolean = false, onLike: () -> Unit = {}, lyrics: (suspend (Int) -> app.shelf.data.Lyrics)? = null,
                     device: String? = null, onDevices: (() -> Unit)? = null,
                     sleep: app.shelf.playback.SleepState? = null, onSleep: (() -> Unit)? = null,
                     video: (suspend (Int) -> app.shelf.data.VideoInfo)? = null, onVisualizer: (() -> Unit)? = null,
                     /** Plugins' panels (toolkit 1.4): below the controls, scrolled to past them. */
                     panels: (@Composable () -> Unit)? = null) {
    val t = state.current ?: return onClose()
    // The album's own colour (the song doesn't carry it), fetched once per album.
    val color by produceState(fallbackColor(t.album), t.albumId) {
        value = runCatching { source.album(t.albumId) }.getOrNull()?.let { albumColor(it.color, it.title) } ?: fallbackColor(t.album)
    }
    var queueOpen by remember { mutableStateOf(false) }
    // The visualizer: on this phone's own playing (not as a remote), unless animations are off.
    val vizOn = app.shelf.settings.LocalSettings.current.visualizer
    val still = android.provider.Settings.Global.getFloat(androidx.compose.ui.platform.LocalContext.current.contentResolver,
        android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
    val levels = rememberSpectrum(vizOn && !still && state.playing && !state.remote)
    var showLyrics by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf(false) }
    val cover = { tr: Track -> source.coverUrl(tr.albumId, tr.cover, 640) }

    val backdrop = Brush.verticalGradient(listOf(color.copy(alpha = .85f), Shelf.colors.tray), endY = 2400f)
    val body: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit = {
        Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onClose) { Icon(painterResource(R.drawable.ic_back), "Close", tint = Shelf.colors.ink, modifier = Modifier.rotate(-90f)) }
            Column(Modifier.weight(1f).clickable(enabled = state.context != null) { state.context?.let { onContext(it.route) } },
                horizontalAlignment = Alignment.CenterHorizontally) {
                Text("Playing from", style = MaterialTheme.typography.labelSmall, color = Shelf.colors.ink2)
                Text(state.context?.label ?: t.album, style = MaterialTheme.typography.titleSmall, color = Shelf.colors.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            if (lyrics != null) IconButton(onClick = { showLyrics = !showLyrics }) {
                Icon(painterResource(R.drawable.ic_mic), if (showLyrics) "Hide lyrics" else "Lyrics", tint = if (showLyrics) Shelf.colors.cobalt else Shelf.colors.ink)
            }
            if (onVisualizer != null) IconButton(onClick = onVisualizer) {
                Icon(painterResource(R.drawable.ic_stats), if (vizOn) "Visualizer on" else "Visualizer off", tint = if (vizOn) Shelf.colors.cobalt else Shelf.colors.ink2)
            }
            IconButton(onClick = { queueOpen = true }) { Icon(painterResource(R.drawable.ic_queue), "Queue", tint = Shelf.colors.ink) }
        }
        Spacer(Modifier.height(18.dp))
        if (showLyrics && lyrics != null) LyricsPanel(t.id, state.positionMs, lyrics, player::seekTo, Modifier.fillMaxWidth().aspectRatio(1f))
        else SwipeToSkip(
            previous = state.previous?.let { p -> { Deck(p, cover(p), false, Modifier.fillMaxSize()) } },
            current = { Deck(t, cover(t), state.playing, Modifier.fillMaxSize(), levels = levels, ringColor = Shelf.colors.ink) },
            next = state.next?.let { n -> { Deck(n, cover(n), false, Modifier.fillMaxSize()) } },
            onPrevious = player::previous, onNext = player::next,
            modifier = Modifier.fillMaxWidth().aspectRatio(1f),
        )
        Spacer(Modifier.weight(1f))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(t.title, style = MaterialTheme.typography.headlineSmall, color = Shelf.colors.ink, maxLines = 2, overflow = TextOverflow.Ellipsis)
                if (t.isEpisode) Text(t.album, style = MaterialTheme.typography.bodyLarge, color = Shelf.colors.ink2,
                    modifier = Modifier.clickable { onContext("podcast/${t.podcastId}") })
                else ArtistLinks(t.artist, t.artists, onArtist, style = MaterialTheme.typography.bodyLarge)
            }
            if (!t.isEpisode) IconButton(onClick = onLike) { // Favourites hold songs
                Icon(painterResource(if (liked) R.drawable.ic_heart_filled else R.drawable.ic_heart),
                    if (liked) "Remove from Favourites" else "Add to Favourites", tint = if (liked) Shelf.colors.cobalt else Shelf.colors.ink2)
            }
        }
        Spacer(Modifier.height(12.dp))
        Scrubber(state, player)
        Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = player::toggleShuffle) {
                Icon(painterResource(if (state.smart) R.drawable.ic_shuffle_smart else R.drawable.ic_shuffle),
                    when { state.smart -> "Smart shuffle: on (tap to turn off)"; state.shuffle -> "Shuffle: on (tap for smart shuffle)"; else -> "Shuffle" },
                    tint = if (state.shuffle) Shelf.colors.cobalt else Shelf.colors.ink2)
            }
            IconButton(onClick = player::previous, modifier = Modifier.size(56.dp)) { Icon(painterResource(R.drawable.ic_prev), "Previous", tint = Shelf.colors.ink, modifier = Modifier.size(32.dp)) }
            FilledIconButton(onClick = player::toggle, modifier = Modifier.size(76.dp), shape = CircleShape,
                colors = IconButtonDefaults.filledIconButtonColors(containerColor = Shelf.colors.ink, contentColor = Shelf.colors.tray)) {
                Icon(painterResource(if (state.playing) R.drawable.ic_pause else R.drawable.ic_play), if (state.playing) "Pause" else "Play", Modifier.size(34.dp))
            }
            IconButton(onClick = player::next, modifier = Modifier.size(56.dp)) { Icon(painterResource(R.drawable.ic_next), "Next", tint = Shelf.colors.ink, modifier = Modifier.size(32.dp)) }
            IconButton(onClick = player::cycleRepeat) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(painterResource(R.drawable.ic_repeat), "Repeat", tint = if (state.repeat != Player.REPEAT_MODE_OFF) Shelf.colors.cobalt else Shelf.colors.ink2)
                    if (state.repeat == Player.REPEAT_MODE_ONE) Text("1", style = MaterialTheme.typography.labelSmall, color = Shelf.colors.cobalt)
                }
            }
        }
        if (onDevices != null) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onDevices) {
                Icon(painterResource(R.drawable.ic_devices), "Play on another device", tint = if (device != null) Shelf.colors.cobalt else Shelf.colors.ink2)
            }
            // The device's name gives way (with "…") so the buttons after it always fit.
            if (device != null) Text("Playing on $device", style = MaterialTheme.typography.labelLarge, color = Shelf.colors.cobalt,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false).clickable(onClick = onDevices))
            Spacer(Modifier.weight(0.001f))
            // The song's music video, in the YouTube app, from where the song is (the song pauses).
            val clip by produceState<app.shelf.data.VideoInfo?>(null, t.id) { value = video?.let { runCatching { it(t.id) }.getOrNull() } }
            val context = LocalContext.current
            clip?.videoId?.takeIf { clip?.found == true }?.let { id ->
                IconButton(onClick = {
                    if (state.playing) player.toggle()
                    youtubeIntents(id, (state.positionMs / 1000).toInt()).firstOrNull { runCatching { context.startActivity(it) }.isSuccess }
                }) { Icon(painterResource(R.drawable.ic_video), "Watch the video", tint = Shelf.colors.ink2) }
            }
            if (onSleep != null) Row(Modifier.clickable(onClick = onSleep).padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (sleep?.endsAt != null) Text(sleepLabel(sleep).substringAfter(": "), style = MaterialTheme.typography.labelMedium, color = Shelf.colors.cobalt,
                    modifier = Modifier.padding(end = 6.dp))
                Icon(painterResource(R.drawable.ic_clock), sleepLabel(sleep), tint = if (sleep != null) Shelf.colors.cobalt else Shelf.colors.ink2)
            }
        }
        Spacer(Modifier.height(10.dp))
    }
    val inset = Modifier.statusBarsPadding().navigationBarsPadding().padding(horizontal = 22.dp)
    if (panels == null) Column(Modifier.fillMaxSize().background(backdrop).then(inset), content = body)
    else BoxWithConstraints(Modifier.fillMaxSize().background(backdrop)) {
        // The player fills the screen as always; the panels are below it, a scroll away.
        val screen = maxHeight
        Column(Modifier.fillMaxSize().then(Modifier.verticalScroll(androidx.compose.foundation.rememberScrollState()))) {
            Column(Modifier.fillMaxWidth().height(screen).then(inset), content = body)
            panels()
            Spacer(Modifier.navigationBarsPadding().height(16.dp))
        }
    }

    if (queueOpen) {
        ModalBottomSheet(onDismissRequest = { queueOpen = false }, containerColor = Shelf.colors.sleeve) {
            Text("Queue", style = MaterialTheme.typography.headlineSmall, color = Shelf.colors.ink, modifier = Modifier.padding(horizontal = 20.dp, vertical = 6.dp))
            QueueList(state.queue, state.index,
                onPlay = { player.skipTo(it) }, onMove = { f, t -> player.moveItem(f, t) },
                onKeep = if (state.remote) null else player::keepSuggestion,
                leading = { q -> CaseCover(source.coverUrl(q.albumId, q.cover, 160), q.album, fallbackColor(q.album), Modifier.size(44.dp)) },
                modifier = Modifier.height(480.dp))
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Scrubber(state: PlayerUi, player: PlayerConnection) {
    var dragging by remember { mutableStateOf<Float?>(null) }
    val dur = state.durationMs.coerceAtLeast(1)
    val value = dragging ?: (state.positionMs.toFloat() / dur).coerceIn(0f, 1f)
    val ink = Shelf.colors.ink
    // A thin line with a round handle that grows while it's held.
    // A song the server sends as a converted stream plays through: it can't be moved within.
    Slider(value = value, onValueChange = { dragging = it }, onValueChangeFinished = { dragging?.let { player.seekTo((it * dur).toLong()) }; dragging = null },
        enabled = state.seekable, modifier = Modifier.height(28.dp),
        thumb = {
            Box(Modifier.size(28.dp), contentAlignment = Alignment.Center) {
                Box(Modifier.size(if (dragging != null) 18.dp else 12.dp).background(ink, CircleShape))
            }
        },
        track = { st ->
            Canvas(Modifier.fillMaxWidth().height(4.dp)) {
                val y = size.height / 2; val w = 3.dp.toPx()
                val frac = ((st.value - st.valueRange.start) / (st.valueRange.endInclusive - st.valueRange.start)).coerceIn(0f, 1f)
                drawLine(ink.copy(alpha = .22f), Offset(0f, y), Offset(size.width, y), w, androidx.compose.ui.graphics.StrokeCap.Round)
                drawLine(ink, Offset(0f, y), Offset(size.width * frac, y), w, androidx.compose.ui.graphics.StrokeCap.Round)
            }
        })
    Row(Modifier.fillMaxWidth()) {
        Text(fmtTime(value * dur / 1000.0), style = MaterialTheme.typography.labelSmall, color = Shelf.colors.ink2)
        Spacer(Modifier.weight(1f))
        Text(fmtTime(dur / 1000.0), style = MaterialTheme.typography.labelSmall, color = Shelf.colors.ink2)
    }
}

