package app.shelf.playback

import app.shelf.data.Track
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AutoplayTest {
    private fun t(id: Int) = Track(id, "Song $id", "Band", albumId = 1)

    @Test fun addsFreshSimilarSongs() {
        val queue = (1..300).toList()
        // 150 is among the last 200 played, so it's left out; 50 is older, so it can come back.
        val similar = listOf(t(150), t(50)) + (1000 until 1040).map(::t)
        val picked = autoplayPick(queue, similar, repeatOff = true)
        assertEquals(10, picked.size)
        assertEquals(50, picked.first().id)
        assertTrue(picked.none { it.id == 150 })
    }

    @Test fun noAutoplayWithRepeatOrOffline() {
        assertEquals(emptyList<Track>(), autoplayPick(listOf(1, 2), listOf(t(3)), repeatOff = false))
        assertEquals(emptyList<Track>(), autoplayPick(listOf(1, 2), emptyList(), repeatOff = true)) // offline: nothing came back
    }

    /** What the server is told: the songs you chose, the last ones played, and what's queued. */
    @Test fun contextFromQueue() {
        // 1, 2, 3 chosen; 4 an episode; 5..9 Autoplay's; playing 8, with 9 still to come
        val q = listOf(QueueSong(1, false, false), QueueSong(2, false, false), QueueSong(3, false, false), QueueSong(4, false, true)) +
            (5..9).map { QueueSong(it, true, false) }
        val ctx = autoplayContext(q, current = 7)
        assertEquals(listOf(1, 2, 3), ctx.anchor)
        assertEquals(listOf(5, 6, 7, 8), ctx.trail)
        assertEquals((1..9).toList(), ctx.queued)
    }

    @Test fun contextKeepsTheLastThreeChosenAndTwoHundredQueued() {
        val q = (1..250).map { QueueSong(it, it % 2 == 0, false) }
        val ctx = autoplayContext(q, current = 249)
        assertEquals(listOf(245, 247, 249), ctx.anchor)
        assertEquals(listOf(247, 248, 249, 250), ctx.trail)
        assertEquals((51..250).toList(), ctx.queued)
    }
}
