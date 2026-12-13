package app.shelf

import android.content.Intent
import android.view.KeyEvent
import androidx.test.core.app.ApplicationProvider
import app.shelf.playback.PlaybackService
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * The widget's skip buttons go straight to the player service: Media3's MediaButtonReceiver drops
 * every key but play on Android 8 and later ("Ignore key event that is not a `play` command"),
 * so previous and next sent through it did nothing. Play/pause still goes through it, so it
 * starts Shelf when it's closed, like headphone buttons.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class WidgetButtonsTest {
    private val context = ApplicationProvider.getApplicationContext<android.content.Context>()

    private fun keyOf(i: Intent): Int {
        @Suppress("DEPRECATION")
        return (i.getParcelableExtra<KeyEvent>(Intent.EXTRA_KEY_EVENT))!!.keyCode
    }

    @Test fun skipsGoToThePlayerService() {
        for (code in listOf(KeyEvent.KEYCODE_MEDIA_PREVIOUS, KeyEvent.KEYCODE_MEDIA_NEXT)) {
            val p = shadowOf(NowPlayingWidget.button(context, code))
            assertTrue("$code: a service intent", p.isServiceIntent || p.isForegroundServiceIntent)
            assertEquals(PlaybackService::class.java.name, p.savedIntent.component!!.className)
            assertEquals(Intent.ACTION_MEDIA_BUTTON, p.savedIntent.action)
            assertEquals(code, keyOf(p.savedIntent))
        }
    }

    @Test fun playPauseStartsShelfLikeHeadphones() {
        val p = shadowOf(NowPlayingWidget.button(context, KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE))
        assertTrue(p.isBroadcastIntent)
        assertEquals(KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, keyOf(p.savedIntent))
    }
}
