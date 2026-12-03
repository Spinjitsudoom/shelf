package app.shelf.ui

import android.view.KeyEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ControllerKeysTest {
    @Test fun playerButtonsMapToActions() {
        assertEquals(PadAction.TOGGLE, padAction(KeyEvent.KEYCODE_BUTTON_START))
        assertEquals(PadAction.PREVIOUS, padAction(KeyEvent.KEYCODE_BUTTON_L1))
        assertEquals(PadAction.NEXT, padAction(KeyEvent.KEYCODE_BUTTON_R1))
        assertEquals(PadAction.NOW_PLAYING, padAction(KeyEvent.KEYCODE_BUTTON_SELECT))
        assertEquals(PadAction.SEARCH, padAction(KeyEvent.KEYCODE_BUTTON_Y))
    }

    @Test fun androidsOwnKeysStayAndroids() {
        assertNull(padAction(KeyEvent.KEYCODE_DPAD_LEFT))
        assertNull(padAction(KeyEvent.KEYCODE_BUTTON_A))
        assertNull(padAction(KeyEvent.KEYCODE_BUTTON_B))
    }
}
