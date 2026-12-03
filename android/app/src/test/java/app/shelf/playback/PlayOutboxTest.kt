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
        assertEquals(listOf(Kept(7, 1000.0), Kept(8, 1060.5)), box().all())
    }

    /** A listen in a private session keeps that with it, so it's sent as private later too. */
    @Test fun keepsPrivatePlaysPrivate() = runTest {
        box().add(7, 1000.0, private = true)
        box().add(8, 1060.0)
        assertEquals(listOf(Kept(7, 1000.0, true), Kept(8, 1060.0, false)), box().all())
        val sent = mutableListOf<Kept>()
        box().flush { id, at, private -> sent += Kept(id, at, private) }
        assertEquals(listOf(Kept(7, 1000.0, true), Kept(8, 1060.0, false)), sent)
    }

    /** Lines kept by an older app ("id,at") still read, as not private. */
    @Test fun readsOldLinesAsNotPrivate() {
        saved = "7,1000.0\n8,1060.0,1"
        assertEquals(listOf(Kept(7, 1000.0, false), Kept(8, 1060.0, true)), box().all())
    }

    /** Oldest first, each with its own time; offline again stops and keeps the rest. */
    @Test fun sendsOldestFirstAndStopsWhenOffline() = runTest {
        val b = box()
        b.add(7, 1000.0); b.add(8, 1060.0); b.add(9, 1120.0)
        val sent = mutableListOf<Pair<Int, Double>>()
        val n = b.flush { id, at, _ -> if (id == 8) throw ShelfError.Offline(); sent += id to at }
        assertEquals(1, n)
        assertEquals(listOf(7 to 1000.0), sent)
        assertEquals(listOf(Kept(8, 1060.0), Kept(9, 1120.0)), box().all())
        assertEquals(2, box().flush { id, at, _ -> sent += id to at })
        assertEquals(emptyList<Kept>(), box().all())
    }

    /** A play the server refuses (the song's gone) is dropped, not tried for ever. */
    @Test fun dropsWhatTheServerRefuses() = runTest {
        val b = box()
        b.add(7, 1000.0); b.add(8, 1060.0)
        b.flush { id, _, _ -> if (id == 7) throw ShelfError.Server(404, "Track not found") }
        assertEquals(emptyList<Kept>(), box().all())
    }

    /** Signed out: keep everything for when they sign in again. */
    @Test fun keepsPlaysWhenSignedOut() = runTest {
        val b = box()
        b.add(7, 1000.0)
        b.flush { _, _, _ -> throw ShelfError.SignedOut() }
        assertEquals(listOf(Kept(7, 1000.0)), box().all())
    }

    /** Trouble on the way (a proxy or the server failing, 502, 400 from a mobile network's proxy): keep it and stop, to try again later. */
    @Test fun keepsPlaysOnServerTrouble() = runTest {
        val b = box()
        b.add(7, 1000.0); b.add(8, 1060.0)
        assertEquals(0, b.flush { _, _, _ -> throw ShelfError.Server(502, "Bad gateway") })
        assertEquals(listOf(Kept(7, 1000.0), Kept(8, 1060.0)), box().all())
        b.flush { _, _, _ -> throw ShelfError.Server(400, "Bad request") }
        assertEquals(listOf(Kept(7, 1000.0), Kept(8, 1060.0)), box().all())
    }

    /** A listen or skip in a private session goes only to a server that keeps it private; an older
     * one would make it public, so then it isn't sent (as before). Others always go, without asking. */
    @Test fun privateOnlyToServersThatKeepItPrivate() = runTest {
        var asked = 0
        assertEquals(true, shouldSend(false) { asked++; false })
        assertEquals(0, asked)
        assertEquals(true, shouldSend(true) { true })
        assertEquals(false, shouldSend(true) { false })
    }

    /** A kept private listen for a server that turns out to be older is dropped, not sent as an ordinary one. */
    @Test fun keptPrivatePlaysForAnOlderServerAreDropped() = runTest {
        val b = box()
        b.add(7, 1000.0, private = true); b.add(8, 1060.0)
        val sent = mutableListOf<Kept>()
        b.flush { id, at, private -> if (shouldSend(private) { false }) sent += Kept(id, at, private) }
        assertEquals(listOf(Kept(8, 1060.0)), sent)
        assertEquals(emptyList<Kept>(), box().all())
    }

    /** What's kept for later and what's dropped: only a song the server doesn't have (404) or a play it can't take (422) goes. */
    @Test fun whatIsKeptForLater() {
        assertEquals(true, keepForLater(ShelfError.Offline()))
        assertEquals(true, keepForLater(ShelfError.SignedOut()))
        assertEquals(true, keepForLater(ShelfError.Server(500, "x")))
        assertEquals(true, keepForLater(ShelfError.Server(403, "x")))
        assertEquals(true, keepForLater(ShelfError.NotShelf()))
        assertEquals(false, keepForLater(ShelfError.Server(404, "Track not found")))
        assertEquals(false, keepForLater(ShelfError.Server(422, "x")))
    }
}
