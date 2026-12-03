package app.shelf.ui

import android.view.KeyEvent
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.input.InputMode
import androidx.compose.ui.platform.LocalInputModeManager
import androidx.compose.ui.unit.dp
import app.shelf.ui.theme.Shelf
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow

/** What a controller's player buttons do. */
enum class PadAction { TOGGLE, PREVIOUS, NEXT, NOW_PLAYING, SEARCH }

/** The player button for a key code; the D-pad, A and B stay Android's own (null). */
fun padAction(keyCode: Int): PadAction? = when (keyCode) {
    KeyEvent.KEYCODE_BUTTON_START -> PadAction.TOGGLE
    KeyEvent.KEYCODE_BUTTON_L1 -> PadAction.PREVIOUS
    KeyEvent.KEYCODE_BUTTON_R1 -> PadAction.NEXT
    KeyEvent.KEYCODE_BUTTON_SELECT -> PadAction.NOW_PLAYING
    KeyEvent.KEYCODE_BUTTON_Y -> PadAction.SEARCH
    else -> null
}

/** Carries controller presses from the activity to the app's navigation. */
object ControllerKeys {
    private val flow = MutableSharedFlow<PadAction>(extraBufferCapacity = 8)
    val actions: SharedFlow<PadAction> = flow.asSharedFlow()
    fun emit(a: PadAction): Boolean = flow.tryEmit(a)
}

/** A 2 dp accent outline while focused with a D-pad or controller; nothing when touching. */
fun Modifier.padFocus(): Modifier = composed {
    var focused by remember { mutableStateOf(false) }
    val keyboard = LocalInputModeManager.current.inputMode == InputMode.Keyboard
    onFocusChanged { focused = it.isFocused }
        .then(if (focused && keyboard) Modifier.border(2.dp, Shelf.colors.cobalt, RoundedCornerShape(8.dp)) else Modifier)
}
