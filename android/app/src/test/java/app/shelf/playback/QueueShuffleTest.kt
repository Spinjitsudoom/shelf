package app.shelf.playback

import android.os.Looper
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.ShuffleOrder
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.data.Track
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf
import kotlin.random.Random

/** Shuffle as on the web: the queue itself in a random order, the playing song first, and back again. */
@RunWith(AndroidJUnit4::class)
class QueueShuffleTest {
    // As the service makes its decks: shuffled or not, the list plays in order.
    private val p = ExoPlayer.Builder(ApplicationProvider.getApplicationContext()).setLooper(Looper.getMainLooper()).build()
        .apply { setShuffleOrder(ShuffleOrder.UnshuffledShuffleOrder(0)) }
    private val shuffle = QueueShuffle(Random(7))
    /** The service follows the switch from wherever it's moved. */
    private val follows = object : Player.Listener {
        override fun onEvents(player: Player, events: Player.Events) {
            if (events.contains(Player.EVENT_SHUFFLE_MODE_ENABLED_CHANGED)) shuffle.follow(player)
        }
    }.also { p.addListener(it) }

    @After fun tearDown() = p.release()

    private fun item(id: Int) = Track(id, "Song $id", "Band", albumId = 1, duration = 200.0).toControllerItem(null as String?, null)
        .buildUpon().setUri("http://x/$id").build()
    private fun ids() = (0 until p.mediaItemCount).map { p.getMediaItemAt(it).track()!!.id }
    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private fun load(n: Int, at: Int) { p.setMediaItems((1..n).map(::item), at, 30_000); p.prepare(); idle() }

    @Test fun shuffledOrderPutsThePlayingSongFirst() {
        val order = QueueShuffle.shuffledOrder(10, 4, Random(1))
        assertEquals(4, order.first())
        assertEquals((0 until 10).toSet(), order.toSet())
        assertEquals(10, order.size)
        assertNotEquals("shuffled", (0 until 10).toList() - 4, order.drop(1))
        assertEquals(emptyList<Int>(), QueueShuffle.shuffledOrder(0, 0, Random(1)))
    }

    @Test fun restoredOrderKeepsSongsAddedAndForgetsSongsTakenOut() {
        // Shuffled [c, a, d, b]; then e added, a taken out, and c in twice.
        val now = listOf("c", "d", "b", "e", "c")
        assertEquals(listOf(0, 2, 4, 1, 3), QueueShuffle.restoredOrder(now, listOf("a", "c", "b", "c", "d")))
        assertEquals(listOf(0, 1), QueueShuffle.restoredOrder(listOf("x", "y"), emptyList()))
    }

    @Test fun shuffleOnShufflesTheQueueItselfAndKeepsTheSongPlaying() {
        load(8, at = 3) // song 4 playing
        p.shuffleModeEnabled = true
        idle()
        val now = ids()
        assertEquals("the playing song comes first", 4, now.first())
        assertEquals(0, p.currentMediaItemIndex)
        assertEquals(4, p.currentMediaItem!!.track()!!.id)
        assertTrue("still where it was in the song", p.currentPosition >= 30_000)
        assertEquals((1..8).toSet(), now.toSet())
        assertNotEquals((1..8).toList(), now)
        assertEquals("the next song is the next in the list", 1, p.nextMediaItemIndex)
        assertEquals((1..8).map { it.toString() }, shuffle.original)
    }

    @Test fun shuffleOffPutsTheOrderBackWithSongsAddedAfter() {
        load(6, at = 2) // song 3 playing
        p.shuffleModeEnabled = true
        idle()
        p.addMediaItems(listOf(item(9))) // added while shuffled
        p.removeMediaItem(ids().indexOf(5)) // and one taken out
        idle()
        p.shuffleModeEnabled = false
        idle()
        assertEquals(listOf(1, 2, 3, 4, 6, 9), ids())
        assertEquals(3, p.currentMediaItem!!.track()!!.id)
        assertEquals(2, p.currentMediaItemIndex)
        assertNull(shuffle.original)
    }

    @Test fun aQueueSavedShuffledIsntShuffledAgain() {
        load(5, at = 0)
        shuffle.original = listOf("5", "4", "3", "2", "1") // as restore() puts it back
        p.shuffleModeEnabled = true
        idle()
        assertEquals(listOf(1, 2, 3, 4, 5), ids())
        p.shuffleModeEnabled = false
        idle()
        assertEquals(listOf(5, 4, 3, 2, 1), ids())
    }

    @Test fun aNewQueueStartsInItsOwnOrder() {
        load(5, at = 0)
        p.shuffleModeEnabled = true
        idle()
        load(4, at = 1) // a song tapped in another album
        shuffle.newQueue(p, shuffled = false)
        idle()
        assertFalse(p.shuffleModeEnabled)
        assertEquals(listOf(1, 2, 3, 4), ids())
        assertNull(shuffle.original)
    }

    @Test fun aQueueHandedOverShuffledKeepsItsOrder() {
        load(5, at = 2)
        shuffle.newQueue(p, shuffled = true, alreadyArranged = true)
        idle()
        assertTrue(p.shuffleModeEnabled)
        assertEquals(listOf(1, 2, 3, 4, 5), ids())
    }

    @Test fun aQueueToShuffleIsShuffledEvenWhenShuffleWasOn() {
        p.shuffleModeEnabled = true
        idle()
        load(8, at = 5)
        shuffle.newQueue(p, shuffled = true)
        idle()
        assertTrue(p.shuffleModeEnabled)
        assertEquals(6, ids().first())
        assertNotEquals((1..8).toList(), ids())
        assertEquals((1..8).map { it.toString() }, shuffle.original)
    }

    // ---- smart shuffle ----

    private val asked = mutableListOf<Int>()
    init { shuffle.wantSuggestions = { _, n -> asked += n } }
    private fun smartIds() = (0 until p.mediaItemCount).filter { p.getMediaItemAt(it).isSmart() }.map { ids()[it] }

    @Test fun interleavePutsOneAfterEveryThree() {
        assertEquals(listOf(1, 2, 3, 90, 4, 5, 6, 91, 7), QueueShuffle.interleave(listOf(1, 2, 3, 4, 5, 6, 7), listOf(90, 91, 92)))
        assertEquals(listOf(1, 2), QueueShuffle.interleave(listOf(1, 2), listOf(90)))
    }

    @Test fun restoredOrderPutsAPlayingSongFromOutsideFirst() {
        // Song x (a suggestion, or added) is playing when shuffle goes off: the list plays on after it.
        assertEquals(listOf(1, 0, 2), QueueShuffle.restoredOrder(listOf("b", "x", "a"), listOf("b", "a"), current = 1))
        assertEquals(listOf(0, 2, 1), QueueShuffle.restoredOrder(listOf("b", "x", "a"), listOf("b", "a"), current = 0))
    }

    @Test fun smartShuffleShufflesAsksAndMixesIn() {
        load(9, at = 0) // eight songs to come
        shuffle.setMode(p, ShuffleMode.SMART)
        idle()
        assertTrue(p.shuffleModeEnabled)
        assertTrue(shuffle.smart)
        assertEquals(ShuffleMode.SMART, shuffle.mode(p))
        assertEquals("one for every three to come", listOf(3), asked)
        val shuffled = ids()
        shuffle.mixIn(p, listOf(item(50), item(51), item(52)))
        idle()
        val now = ids()
        assertEquals(shuffled.first(), now.first())
        assertEquals(listOf(50, 51), smartIds()) // after the 3rd and 6th; the 3rd pick has no place
        assertEquals(50, now[4]); assertEquals(51, now[8])
        assertEquals(shuffled, now - setOf(50, 51))
    }

    @Test fun backToPlainShuffleTakesTheSuggestionsOut() {
        load(7, at = 0)
        shuffle.setMode(p, ShuffleMode.SMART)
        idle()
        val shuffled = ids()
        shuffle.mixIn(p, listOf(item(50), item(51)))
        idle()
        shuffle.setMode(p, ShuffleMode.ON)
        idle()
        assertTrue(p.shuffleModeEnabled)
        assertFalse(shuffle.smart)
        assertEquals(shuffled, ids())
    }

    @Test fun shuffleOffTakesTheSuggestionsOutButNotTheOnePlaying() {
        load(7, at = 0)
        shuffle.setMode(p, ShuffleMode.SMART)
        idle()
        shuffle.mixIn(p, listOf(item(50), item(51)))
        idle()
        p.seekTo(ids().indexOf(50), 0) // the first suggestion is playing
        idle()
        shuffle.setMode(p, ShuffleMode.OFF)
        idle()
        assertFalse(p.shuffleModeEnabled)
        assertFalse(shuffle.smart)
        assertEquals(listOf(50, 1, 2, 3, 4, 5, 6, 7), ids())
        assertEquals(0, p.currentMediaItemIndex)
    }

    @Test fun aQueueHandedOverInSmartShuffleKeepsItsSuggestions() {
        p.setMediaItems(listOf(item(3), item(1), item(2), item(60).markedSmart(true)), 0, 0); p.prepare(); idle()
        shuffle.newQueue(p, shuffled = true, alreadyArranged = true, smart = true)
        idle()
        assertTrue(shuffle.smart)
        assertEquals(listOf(3, 1, 2, 60), ids())
        assertEquals(emptyList<Int>(), asked)
    }

    @Test fun aSongTappedTurnsSmartShuffleOff() {
        load(5, at = 0)
        shuffle.setMode(p, ShuffleMode.SMART)
        idle()
        load(3, at = 0)
        shuffle.newQueue(p, shuffled = false)
        idle()
        assertFalse(shuffle.smart)
        assertFalse(p.shuffleModeEnabled)
    }
}
