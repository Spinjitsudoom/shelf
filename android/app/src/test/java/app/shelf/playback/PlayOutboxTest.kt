package app.shelf.playback

import app.shelf.data.ShelfError
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

class PlayOutboxTest {
    /** Storage in memory, standing in for the phone's preferences. */
    private var saved = ""
    private fun box() = PlayOutbox({ saved }, { saved = it })

    @Test fun keepsPlaysAcrossRestarts() {
        box().add(7, 1000.0)
        box().add(8, 1060.5)
        assertEquals(listOf(7 to 1000.0, 8 to 1060.5), box().all())
    }

    /** Oldest first, each with its own time; offline again stops and keeps the rest. */
    @Test fun sendsOldestFirstAndStopsWhenOffline() = runTest {
        val b = box()
        b.add(7, 1000.0); b.add(8, 1060.0); b.add(9, 1120.0)
        val sent = mutableListOf<Pair<Int, Double>>()
        val n = b.flush { id, at -> if (id == 8) throw ShelfError.Offline(); sent += id to at }
        assertEquals(1, n)
        assertEquals(listOf(7 to 1000.0), sent)
        assertEquals(listOf(8 to 1060.0, 9 to 1120.0), box().all())
        assertEquals(2, box().flush { id, at -> sent += id to at })
        assertEquals(emptyList<Pair<Int, Double>>(), box().all())
    }

    /** A play the server refuses (the song's gone) is dropped, not tried for ever. */
    @Test fun dropsWhatTheServerRefuses() = runTest {
        val b = box()
        b.add(7, 1000.0); b.add(8, 1060.0)
        b.flush { id, _ -> if (id == 7) throw ShelfError.Server(404, "Track not found") }
        assertEquals(emptyList<Pair<Int, Double>>(), box().all())
    }

    /** Signed out: keep everything for when they sign in again. */
    @Test fun keepsPlaysWhenSignedOut() = runTest {
        val b = box()
        b.add(7, 1000.0)
        b.flush { _, _ -> throw ShelfError.SignedOut() }
        assertEquals(listOf(7 to 1000.0), box().all())
    }
}
