package app.shelf.playback

import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.data.ShelfApi
import app.shelf.data.Track
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class MediaItemsTest {
    private val api = ShelfApi("http://192.168.1.20:4533/".toHttpUrl(), { null }, OkHttpClient())
    private val track = Track(12, "Wherever I May Roam", "Metallica", album = "The Black Album", albumId = 5, cover = "abc", duration = 404.0)
    private val ctx = PlayContext("The Black Album", "album/5")

    @Test fun mapsMetadataAndArtwork() {
        val item = track.toMediaItem(api, "original", ctx)
        assertEquals("12", item.mediaId)
        assertEquals("http://192.168.1.20:4533/api/tracks/12/stream?q=original", item.localConfiguration!!.uri.toString().substringBefore("#pick="))
        assertEquals("Wherever I May Roam", item.mediaMetadata.title)
        assertEquals("Metallica", item.mediaMetadata.artist)
        assertEquals("The Black Album", item.mediaMetadata.albumTitle)
        assertEquals("http://192.168.1.20:4533/api/albums/5/cover?size=512&v=abc", item.mediaMetadata.artworkUri.toString())
        assertEquals(404_000L, item.mediaMetadata.durationMs)
    }

    @Test fun trackAndContextRoundTrip() {
        val item = track.toMediaItem(api, "high", ctx)
        assertEquals(track, item.track())
        assertEquals(ctx, item.playContext())
    }

    @Test fun downloadedSongPlaysFromItsDownload() {
        // A downloaded song plays from the address it was downloaded with (the copy on the phone), whatever the quality setting is now.
        val downloaded = "http://192.168.1.20:4533/api/tracks/12/stream?q=original"
        assertEquals(downloaded, track.toMediaItem(api, "low", ctx, downloaded).localConfiguration!!.uri.toString())
        assertEquals("http://192.168.1.20:4533/api/tracks/12/stream?q=low", track.toMediaItem(api, "low", ctx, null).localConfiguration!!.uri.toString().substringBefore("#pick="))
    }

    /** Autoplay's songs are marked; anything else (a restored queue too) counts as chosen. */
    @Test fun autoplayMark() {
        val item = Track(7, "Song", "Band", albumId = 1).toControllerItem(null as String?, null)
        org.junit.Assert.assertFalse(item.isAutoplay())
        val marked = item.markedAutoplay()
        org.junit.Assert.assertTrue(marked.isAutoplay())
        assertEquals(7, marked.track()?.id)
        org.junit.Assert.assertTrue(marked.track()!!.autoplay) // the mark is on the song itself, for the queue store and Connect
        // the stream address survives being marked
        val api = ShelfApi("http://shelf.test/".toHttpUrl(), { "t" }, OkHttpClient())
        val streamed = Track(8, "Song", "Band", albumId = 1).toMediaItem(api, "original", null).markedAutoplay()
        assertEquals(Track(8, "Song", "Band", albumId = 1).toMediaItem(api, "original", null).localConfiguration?.uri, streamed.localConfiguration?.uri)
    }
}
