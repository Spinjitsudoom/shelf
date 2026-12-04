package app.shelf.playback

import androidx.media3.session.CommandButton
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.data.Track
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class LikeButtonTest {
    private val song = Track(7, "Song", "Band", albumId = 1)

    @Test fun aHeartForTheSongPlaying() {
        val b = likeButtons(song, liked = false).single()
        assertEquals(CommandButton.ICON_HEART_UNFILLED, b.icon)
        assertEquals("Add to Favourites", b.displayName)
        assertEquals(LIKE_COMMAND, b.sessionCommand?.customAction)
        assertEquals(CommandButton.SLOT_FORWARD_SECONDARY, b.slots[0])
    }

    @Test fun filledWhenItsInFavourites() {
        val b = likeButtons(song, liked = true).single()
        assertEquals(CommandButton.ICON_HEART_FILLED, b.icon)
        assertEquals("Remove from Favourites", b.displayName)
    }

    @Test fun noneForAnEpisodeOrNothingPlaying() {
        assertTrue(likeButtons(null, liked = false).isEmpty())
        assertTrue(likeButtons(song.copy(kind = "episode", podcastId = 1, episodeId = 2), liked = false).isEmpty())
    }
}
