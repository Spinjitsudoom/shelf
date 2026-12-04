package app.shelf.playback

import android.content.ComponentName
import android.content.Context
import android.os.Handler
import android.os.Looper
import androidx.core.content.ContextCompat
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import app.shelf.data.LibrarySource
import app.shelf.data.Track
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** What the screens show about the music. */
data class PlayerUi(
    val current: Track? = null, val previous: Track? = null, val next: Track? = null,
    val playing: Boolean = false, val positionMs: Long = 0, val durationMs: Long = 0,
    val queue: List<Track> = emptyList(), val index: Int = -1, val context: PlayContext? = null,
    val shuffle: Boolean = false, val repeat: Int = Player.REPEAT_MODE_OFF,
    /** Smart shuffle (with [shuffle]): songs that fit are mixed in, marked (Track.smart). */
    val smart: Boolean = false,
    /** Another device is playing; this queue is that device's (in its playing order, even shuffled). */
    val remote: Boolean = false,
    /** The scrubber can move within the song (not in a stream that can only be played through). */
    val seekable: Boolean = true,
)

/**
 * How long the playing song is: what the player found in the stream, or else what the library
 * says (a song converted while it's sent can't say how long it is, so the player may not know).
 */
fun shownDuration(playerMs: Long, track: Track?): Long =
    if (playerMs != androidx.media3.common.C.TIME_UNSET && playerMs > 0) playerMs
    else ((track?.duration ?: 0.0) * 1000).toLong().coerceAtLeast(0)

/** As the start to [PlayerConnection.play]: play the list shuffled (the Shuffle buttons). */
const val SHUFFLE_ALL = -1

/** The screens' line to the player service: its state as a flow, and the buttons. */
class PlayerConnection(context: Context, private val source: () -> LibrarySource?) {
    private val _state = MutableStateFlow(PlayerUi())
    val state: StateFlow<PlayerUi> = _state
    private var controller: MediaController? = null
    private val main = Handler(Looper.getMainLooper())

    private val listener = object : Player.Listener {
        override fun onEvents(player: Player, events: Player.Events) = refresh()
    }

    /** While playing, the position moves on; this keeps the scrubber and mini player's line current. */
    private val tick = object : Runnable {
        override fun run() {
            controller?.let { if (it.isPlaying) _state.value = _state.value.copy(positionMs = it.currentPosition, durationMs = shownDuration(it.duration, _state.value.current)) }
            main.postDelayed(this, 500)
        }
    }

    init {
        val token = SessionToken(context, ComponentName(context, PlaybackService::class.java))
        val future = MediaController.Builder(context, token).setListener(object : MediaController.Listener {
            override fun onExtrasChanged(controller: MediaController, extras: android.os.Bundle) = refresh() // smart shuffle on or off
        }).buildAsync()
        future.addListener({
            runCatching { future.get() }.getOrNull()?.let { c ->
                controller = c
                c.addListener(listener)
                refresh()
                main.post(tick)
            }
        }, ContextCompat.getMainExecutor(context))
    }

    private fun refresh() {
        val c = controller ?: return
        val queue = (0 until c.mediaItemCount).mapNotNull { c.getMediaItemAt(it).track() }
        val i = c.currentMediaItemIndex
        _state.value = PlayerUi(
            current = c.currentMediaItem?.track(),
            previous = if (c.hasPreviousMediaItem()) c.getMediaItemAt(c.previousMediaItemIndex).track() else null,
            next = if (c.hasNextMediaItem()) c.getMediaItemAt(c.nextMediaItemIndex).track() else null,
            playing = c.playWhenReady && c.playbackState != Player.STATE_ENDED,
            positionMs = c.currentPosition, durationMs = shownDuration(c.duration, c.currentMediaItem?.track()),
            queue = queue, index = i, context = c.currentMediaItem?.playContext(),
            shuffle = c.shuffleModeEnabled, repeat = c.repeatMode,
            smart = c.shuffleModeEnabled && c.sessionExtras.getBoolean(SMART_SHUFFLE_EXTRA),
            remote = c.deviceInfo.playbackType == androidx.media3.common.DeviceInfo.PLAYBACK_TYPE_REMOTE,
            // Another device seeks its own copy; here, only once the stream says it can.
            seekable = c.deviceInfo.playbackType == androidx.media3.common.DeviceInfo.PLAYBACK_TYPE_REMOTE || c.isCurrentMediaItemSeekable,
        )
    }

    /**
     * Play [tracks] from [index], in order (shuffle goes off, as on the web), or with [SHUFFLE_ALL]
     * shuffled: shuffle on, a random song first, and the list's order kept for when it's turned off.
     */
    fun play(tracks: List<Track>, index: Int, context: PlayContext) {
        val c = controller ?: return
        val src = source() ?: return
        if (tracks.isEmpty()) return
        val shuffled = index == SHUFFLE_ALL
        // Another device plays (it shuffles with a button that steps through its modes): it gets the list shuffled.
        if (shuffled && _state.value.remote) return play(tracks.shuffled(), 0, context)
        val smart = _state.value.smart // smart shuffle stays on, as on the web
        if (shuffled) setShuffleMode(ShuffleMode.OFF) // so switching it on below always reaches the service, whatever it was
        c.setMediaItems(tracks.map { it.toControllerItem(src, context) }, if (shuffled) tracks.indices.random() else index, 0)
        if (shuffled) setShuffleMode(if (smart) ShuffleMode.SMART else ShuffleMode.ON) // the service shuffles the new queue, this song first
        c.prepare()
        c.play()
    }

    /** Right after the song that's playing. */
    fun playNext(tracks: List<Track>) {
        val c = controller ?: return
        val src = source() ?: return
        val items = tracks.map { it.toControllerItem(src, null) }
        if (c.mediaItemCount == 0) { c.setMediaItems(items); c.prepare(); c.play() } else c.addMediaItems(c.currentMediaItemIndex + 1, items)
    }

    /** At the end of the queue. */
    fun addToQueue(tracks: List<Track>) {
        val c = controller ?: return
        val src = source() ?: return
        val items = tracks.map { it.toControllerItem(src, null) }
        if (c.mediaItemCount == 0) { c.setMediaItems(items); c.prepare(); c.play() } else c.addMediaItems(items)
    }

    /**
     * A song's Mix transition changed (in a playlist that may be playing): the queue's copy follows, so the next
     * handover uses it. Not while controlling another device (that device's queue is its own).
     */
    fun updateTransition(entryId: Int, transition: kotlinx.serialization.json.JsonElement) {
        val c = controller ?: return
        val src = source() ?: return
        if (c.deviceInfo.playbackType == androidx.media3.common.DeviceInfo.PLAYBACK_TYPE_REMOTE) return
        for (i in 0 until c.mediaItemCount) {
            val item = c.getMediaItemAt(i)
            val t = item.track() ?: continue
            if (t.entryId == entryId) c.replaceMediaItem(i, t.copy(transition = transition).toControllerItem(src, item.playContext()))
        }
    }

    /** Party mode: one step of following the host (see [follow]); `tracks` is their song and what's next. */
    fun followHost(step: Step, tracks: List<Track>, context: PlayContext) {
        val c = controller ?: return
        if (step.load && tracks.isNotEmpty()) {
            val src = source() ?: return
            c.setMediaItems(tracks.map { it.toControllerItem(src, context) }, 0, ((step.seekTo ?: 0.0) * 1000).toLong())
            c.prepare()
        } else step.seekTo?.let { c.seekTo((it * 1000).toLong()) }
        when (step.play) { true -> c.play(); false -> c.pause(); null -> if (step.load) c.pause() }
    }

    fun toggle() { controller?.let { if (it.playWhenReady) it.pause() else { if (it.playbackState == Player.STATE_IDLE) it.prepare(); it.play() } } }
    fun next() { controller?.seekToNextMediaItem() }
    /** Back to the start of the song, or the song before when near its start (like every player). */
    fun previous() { controller?.seekToPrevious() }
    /** Within the song (a stream that can't be moved within would start again, so it's left alone). */
    fun seekTo(ms: Long) { if (_state.value.seekable) controller?.seekTo(ms) }
    /** Move a song still to come (see [queueMove]); on another device, Connect carries it there. */
    fun moveItem(from: Int, to: Int) { controller?.let { c -> queueMove(c.mediaItemCount, c.currentMediaItemIndex, from, to)?.let { (f, t) -> c.moveMediaItem(f, t) } } }
    fun skipTo(index: Int) { controller?.let { it.seekTo(index, 0); it.play() } }
    /** Off → shuffle → smart shuffle → off, as on the web. */
    fun toggleShuffle() {
        val s = _state.value
        setShuffleMode(when { !s.shuffle -> ShuffleMode.ON; !s.smart -> ShuffleMode.SMART; else -> ShuffleMode.OFF }, button = true)
    }

    /** Off, shuffle or smart shuffle, by the service (it also tells the device being controlled). */
    private fun setShuffleMode(mode: ShuffleMode, button: Boolean = false) {
        val c = controller ?: return
        val cmd = androidx.media3.session.SessionCommand(SHUFFLE_MODE_COMMAND, android.os.Bundle.EMPTY)
        if (!c.isSessionCommandAvailable(cmd)) { c.shuffleModeEnabled = mode != ShuffleMode.OFF; return }
        c.sendCustomCommand(cmd, android.os.Bundle().apply { putInt("mode", mode.ordinal); putBoolean("button", button) })
    }

    /** Keep a smart shuffle suggestion: it becomes an ordinary song in the queue. */
    fun keepSuggestion(index: Int) {
        val c = controller ?: return
        val src = source() ?: return
        if (index !in 0 until c.mediaItemCount) return
        val item = c.getMediaItemAt(index)
        val t = item.track()?.takeIf { it.smart } ?: return
        c.replaceMediaItem(index, t.copy(smart = false).toControllerItem(src, item.playContext()))
    }
    fun cycleRepeat() { controller?.let { it.repeatMode = when (it.repeatMode) { Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL; Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE; else -> Player.REPEAT_MODE_OFF } } }

    fun release() {
        main.removeCallbacksAndMessages(null)
        controller?.release()
        controller = null
    }
}
