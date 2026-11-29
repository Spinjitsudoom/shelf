package app.shelf.ui.search

import app.shelf.data.Owner
import app.shelf.data.PlaylistSummary
import app.shelf.data.SearchArtist
import app.shelf.data.SearchPerson
import app.shelf.data.SearchResults
import app.shelf.data.Track
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TopResultTest {
    private val monkeys = SearchArtist("Arctic Monkeys", 1)
    private val business = PlaylistSummary(1, "Monkey business", mine = false, owner = Owner(2, "Etienne"))

    /** A name with a word starting "monk" (the library) beats a playlist whose name starts with it. */
    @Test fun artistBeatsPlaylistOnPrefix() {
        val r = SearchResults(artists = listOf(monkeys), tracks = listOf(Track(1, "Arabella", "Arctic Monkeys", albumId = 2)), playlists = listOf(business))
        assertEquals(FoundArtist(monkeys), topResult(r, "monk"))
    }

    /** Someone's exact name wins when nothing in the library is named that. */
    @Test fun exactPersonWins() {
        val person = SearchPerson(2, "Etienne", 1)
        val r = SearchResults(playlists = listOf(business), people = listOf(person))
        assertEquals(FoundPerson(person), topResult(r, "etienne"))
    }

    /** An exact song title beats an artist whose name only contains the words. */
    @Test fun exactSongBeatsArtist() {
        val song = Track(5, "Fireside", "Arctic Monkeys", albumId = 2)
        val r = SearchResults(artists = listOf(SearchArtist("Fireside Band")), tracks = listOf(song))
        assertEquals(FoundTrack(song), topResult(r, "Fireside"))
    }

    @Test fun nothing() = assertNull(topResult(SearchResults(), "zzz"))
}
