package app.shelf.playback

import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import kotlin.random.Random

/** The app's shuffle button to the player service (a session command, so it keeps its place among the other commands): `mode` is a [ShuffleMode]'s ordinal. */
const val SHUFFLE_MODE_COMMAND = "app.shelf.SHUFFLE_MODE"
/** In the session's extras: smart shuffle is on. */
const val SMART_SHUFFLE_EXTRA = "smartShuffle"

/** Off, shuffle, smart shuffle (the shuffle button steps through them in that order, as on the web). */
enum class ShuffleMode { OFF, ON, SMART; val next get() = entries[(ordinal + 1) % entries.size] }

/**
 * Shuffle as on the web (player.js): the queue itself is put in a random order, the playing song
 * first, so the list shown is the order the songs play in (and can be dragged); shuffle off puts
 * the order from before back, with songs added meanwhile after it. The player's own shuffle
 * switch stays the sign that it's on (the notification, the car and Connect show and change it)
 * but plays the list as it stands: the decks are given Media3's unshuffled order.
 *
 * Shuffled means [original] is kept: switching shuffle on with no original shuffles now; with one
 * (a queue put back after a restart, or handed over already shuffled) it's in its order already.
 *
 * Smart shuffle is shuffle plus a song that fits after every [SMART_EVERY] still to come, marked
 * (Track.smart) until kept; [wantSuggestions] asks the server for them, and they come back to
 * [mixIn]. Shuffle off, or back to plain shuffle, takes the ones not played out again.
 */
class QueueShuffle(private val random: Random = Random.Default) {
    /** The queue's order before shuffling (song ids), while shuffled. */
    var original: List<String>? = null

    /** Smart shuffle is on (with shuffle). */
    var smart = false
        set(on) { if (field != on) { field = on; onSmart(on) } }

    /** Told when [smart] changes (the service tells the screens). */
    var onSmart: (Boolean) -> Unit = {}

    /** Smart shuffle wants this many songs to mix into the player's queue (the service asks the server, then calls [mixIn]). */
    var wantSuggestions: (Player, count: Int) -> Unit = { _, _ -> }

    fun mode(p: Player) = when { !p.shuffleModeEnabled -> ShuffleMode.OFF; smart -> ShuffleMode.SMART; else -> ShuffleMode.ON }

    /** The player's shuffle switch moved (from anywhere): shuffle the queue, or put it back. */
    fun follow(p: Player) {
        val ids = ids(p)
        if (p.shuffleModeEnabled && original == null) {
            if (ids.isEmpty()) return
            original = ids
            arrange(p, shuffledOrder(ids.size, p.currentMediaItemIndex, random))
            if (smart) ask(p)
        } else if (!p.shuffleModeEnabled && original != null) {
            smart = false
            dropSuggestions(p)
            val before = original!!
            original = null
            arrange(p, restoredOrder(ids(p), before, p.currentMediaItemIndex))
        } else if (!p.shuffleModeEnabled) smart = false
    }

    /** The shuffle button in the app: off, shuffle or smart shuffle (see [ShuffleMode]). */
    fun setMode(p: Player, mode: ShuffleMode) {
        when (mode) {
            ShuffleMode.OFF -> p.shuffleModeEnabled = false // follow puts it all back
            ShuffleMode.ON -> if (smart) { smart = false; dropSuggestions(p) } else p.shuffleModeEnabled = true
            ShuffleMode.SMART -> {
                smart = true
                if (p.shuffleModeEnabled && original != null) ask(p) else p.shuffleModeEnabled = true // follow shuffles, then asks
            }
        }
    }

    /**
     * A new queue was put in: it starts in its own order. [shuffled]: shuffle it now ([alreadyArranged]:
     * it's in its shuffled order already, as another device hands over its queue, with its Smart
     * shuffle songs when [smart]), else shuffle goes off. Smart shuffle stays on for a queue that's
     * shuffled (as on the web), and [smart] turns it on.
     */
    fun newQueue(p: Player, shuffled: Boolean, alreadyArranged: Boolean = false, smart: Boolean = false) {
        original = if (shuffled && alreadyArranged) ids(p) else null
        if (!shuffled) { this.smart = false; p.shuffleModeEnabled = false; return }
        if (alreadyArranged) this.smart = smart else if (smart) this.smart = true
        if (p.shuffleModeEnabled) follow(p) else p.shuffleModeEnabled = true // the switch's event shuffles it
    }

    /** Songs the server suggested: one after every [SMART_EVERY] songs to come (any mixed in before go first). */
    fun mixIn(p: Player, picks: List<MediaItem>) {
        if (!smart || !p.shuffleModeEnabled || picks.isEmpty()) return
        val cur = p.currentMediaItemIndex
        val n = p.mediaItemCount
        if (cur < 0 || cur + 1 >= n) return
        val rest = (cur + 1 until n).map { p.getMediaItemAt(it) }.filter { !it.isSmart() }
        val mixed = interleave(rest, picks.map { it.markedSmart(true) })
        p.removeMediaItems(cur + 1, n)
        p.addMediaItems(mixed)
    }

    /** Smart shuffle went off: the suggestions not played go (one playing now stays). */
    fun dropSuggestions(p: Player) {
        val cur = p.currentMediaItemIndex
        for (i in p.mediaItemCount - 1 downTo 0) if (i != cur && p.getMediaItemAt(i).isSmart()) p.removeMediaItem(i)
    }

    private fun ask(p: Player) {
        val n = suggestionsFor(p)
        if (n > 0) wantSuggestions(p, n)
    }

    companion object {
        /** Smart shuffle: a suggestion after every this many songs (as SMART_EVERY in player.js). */
        const val SMART_EVERY = 3

        fun ids(p: Player): List<String> = (0 until p.mediaItemCount).map { p.getMediaItemAt(it).mediaId }

        /** How many suggestions the songs to come take (as the web: one per [SMART_EVERY], at most 40). */
        fun suggestionsFor(p: Player): Int {
            val cur = p.currentMediaItemIndex
            val upcoming = (cur + 1 until p.mediaItemCount).count { val m = p.getMediaItemAt(it); !m.isSmart() && !m.isAutoplay() }
            return minOf(40, (upcoming + SMART_EVERY - 1) / SMART_EVERY)
        }

        /** [rest] with one of [picks] after every [SMART_EVERY] of it (picks left over aren't used). */
        fun <T> interleave(rest: List<T>, picks: List<T>): List<T> {
            val left = ArrayDeque(picks)
            return rest.flatMapIndexed { i, t -> if ((i + 1) % SMART_EVERY == 0 && left.isNotEmpty()) listOf(t, left.removeFirst()) else listOf(t) }
        }

        /** The playing song first, then the others in a random order (as queue positions). */
        fun shuffledOrder(count: Int, current: Int, random: Random): List<Int> {
            if (count == 0) return emptyList()
            val cur = current.coerceIn(0, count - 1)
            return listOf(cur) + (0 until count).filter { it != cur }.shuffled(random)
        }

        /**
         * The queue (song ids, in playing order) put back in [original]'s order; songs not in it
         * (added while shuffled) after, in their order. A song in twice is matched in turn. The
         * playing song ([current]), when it isn't in the order from before (added, or a suggestion
         * playing), goes first, so the list plays on after it rather than end there.
         */
        fun restoredOrder(ids: List<String>, original: List<String>, current: Int = -1): List<Int> {
            val free = HashMap<String, ArrayDeque<Int>>()
            ids.forEachIndexed { i, id -> free.getOrPut(id) { ArrayDeque() }.addLast(i) }
            val order = original.mapNotNull { free[it]?.removeFirstOrNull() }
            val taken = order.toHashSet()
            val added = ids.indices.filter { it !in taken }
            return if (current in added) listOf(current) + order + (added - current) else order + added
        }

        /**
         * Puts the queue in [order] (queue positions) without stopping the playing song: the songs
         * around it are taken out and put back in place, in a few steps rather than one move per song.
         */
        fun arrange(p: Player, order: List<Int>) {
            val n = p.mediaItemCount
            if (order.size != n || n < 2) return
            val cur = p.currentMediaItemIndex
            val at = order.indexOf(cur)
            if (at < 0 || order == (0 until n).toList()) return
            val items: List<MediaItem> = (0 until n).map { p.getMediaItemAt(it) }
            val before = order.subList(0, at).map { items[it] }
            val after = order.subList(at + 1, n).map { items[it] }
            if (cur + 1 < n) p.removeMediaItems(cur + 1, n)
            if (cur > 0) p.removeMediaItems(0, cur)
            if (before.isNotEmpty()) p.addMediaItems(0, before)
            if (after.isNotEmpty()) p.addMediaItems(after)
        }
    }
}
