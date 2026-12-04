package app.shelf.playback

import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import kotlin.random.Random

/**
 * Shuffle as on the web (player.js): the queue itself is put in a random order, the playing song
 * first, so the list shown is the order the songs play in (and can be dragged); shuffle off puts
 * the order from before back, with songs added meanwhile after it. The player's own shuffle
 * switch stays the sign that it's on (the notification, the car and Connect show and change it)
 * but plays the list as it stands: the decks are given Media3's unshuffled order.
 *
 * Shuffled means [original] is kept: switching shuffle on with no original shuffles now; with one
 * (a queue put back after a restart, or handed over already shuffled) it's in its order already.
 */
class QueueShuffle(private val random: Random = Random.Default) {
    /** The queue's order before shuffling (song ids), while shuffled. */
    var original: List<String>? = null

    /** The player's shuffle switch moved (from anywhere): shuffle the queue, or put it back. */
    fun follow(p: Player) {
        val ids = ids(p)
        if (p.shuffleModeEnabled && original == null) {
            if (ids.isEmpty()) return
            original = ids
            arrange(p, shuffledOrder(ids.size, p.currentMediaItemIndex, random))
        } else if (!p.shuffleModeEnabled && original != null) {
            val before = original!!
            original = null
            arrange(p, restoredOrder(ids, before))
        }
    }

    /**
     * A new queue was put in: it starts in its own order. [shuffled]: shuffle it now ([alreadyArranged]:
     * it's in its shuffled order already, as another device hands over its queue), else shuffle goes off.
     */
    fun newQueue(p: Player, shuffled: Boolean, alreadyArranged: Boolean = false) {
        original = if (shuffled && alreadyArranged) ids(p) else null
        if (!shuffled) { p.shuffleModeEnabled = false; return }
        if (p.shuffleModeEnabled) follow(p) else p.shuffleModeEnabled = true // the switch's event shuffles it
    }

    companion object {
        fun ids(p: Player): List<String> = (0 until p.mediaItemCount).map { p.getMediaItemAt(it).mediaId }

        /** The playing song first, then the others in a random order (as queue positions). */
        fun shuffledOrder(count: Int, current: Int, random: Random): List<Int> {
            if (count == 0) return emptyList()
            val cur = current.coerceIn(0, count - 1)
            return listOf(cur) + (0 until count).filter { it != cur }.shuffled(random)
        }

        /**
         * The queue (song ids, in playing order) put back in [original]'s order; songs not in it
         * (added while shuffled) after, in their order. A song in twice is matched in turn.
         */
        fun restoredOrder(ids: List<String>, original: List<String>): List<Int> {
            val free = HashMap<String, ArrayDeque<Int>>()
            ids.forEachIndexed { i, id -> free.getOrPut(id) { ArrayDeque() }.addLast(i) }
            val order = original.mapNotNull { free[it]?.removeFirstOrNull() }
            val taken = order.toHashSet()
            return order + ids.indices.filter { it !in taken }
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
