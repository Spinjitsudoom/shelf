package app.shelf.playback

import android.os.Looper
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.session.MediaSession
import androidx.media3.session.SessionCommand
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.After
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * What a controller (the app's own screens, the notification, the car) may do with the session.
 * On 2026-12-05 the owner couldn't play anything they picked: Media3 1.11's default onConnect
 * gives a placeholder with no commands at all, and copying it into our own answer left every
 * controller without Play.
 */
@RunWith(AndroidJUnit4::class)
class SessionAccessTest {
    private val player = ExoPlayer.Builder(ApplicationProvider.getApplicationContext()).setLooper(Looper.getMainLooper()).build()
    private val session = MediaSession.Builder(ApplicationProvider.getApplicationContext(), player).setId("test").build()

    @After fun tearDown() { session.release(); player.release() }

    @Test fun everyoneMayPlay() {
        for (own in listOf(true, false)) {
            val r = acceptController(session, own)
            assertTrue(r.isAccepted)
            for (c in listOf(Player.COMMAND_PLAY_PAUSE, Player.COMMAND_PREPARE, Player.COMMAND_CHANGE_MEDIA_ITEMS,
                             Player.COMMAND_SET_MEDIA_ITEM, Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SET_SHUFFLE_MODE)) {
                assertTrue("command $c (own=$own)", r.availablePlayerCommands.contains(c))
            }
            assertTrue(r.availableSessionCommands.contains(SessionCommand.COMMAND_CODE_SESSION_SET_RATING))
        }
    }

    @Test fun everyoneMayPressTheHeart() {
        assertTrue(acceptController(session, own = true).availableSessionCommands.contains(likeCommand))
        assertTrue(acceptController(session, own = false).availableSessionCommands.contains(likeCommand))
    }

    @Test fun onlyTheAppSetsTheShuffleMode() {
        val shuffle = SessionCommand(SHUFFLE_MODE_COMMAND, android.os.Bundle.EMPTY)
        assertTrue(acceptController(session, own = true).availableSessionCommands.contains(shuffle))
        assertFalse(acceptController(session, own = false).availableSessionCommands.contains(shuffle))
    }
}
