package app.shelf.ui.web

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.MotionEvent
import android.view.ViewGroup
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.TextView
import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import app.shelf.ui.theme.Shelf
import kotlinx.coroutines.delay

/** How long an overlay may play before Shelf closes it, and how long it takes to fade away. */
const val OVERLAY_LIMIT_MS = 30_000L
private const val FADE_MS = 400L

/**
 * A plugin's overlay page, played over the whole app: the server's frame host page holding it sealed,
 * talking to the app through `ShelfHost` ([host]).
 *
 * Touches go through it to the app underneath; only its ✕ takes a tap. That's why it isn't drawn
 * in Compose: Compose gives a touch only to the topmost thing under the finger, so an AndroidView
 * would swallow every tap. Instead a native layer goes on the activity's content view, above the
 * ComposeView, and refuses touches, so Android offers them to Compose next.
 *
 * It ends when the page calls `shelf.close()` (or posts "shelf:overlay-done", which the frame host
 * page turns into the same), on ✕ or Back, or after [OVERLAY_LIMIT_MS].
 */
@Composable
fun PluginOverlay(server: String, token: String?, plugin: String, page: String, host: ShelfHostActions, onDone: () -> Unit) {
    val view = LocalView.current
    val done by rememberUpdatedState(onDone)
    val current by rememberUpdatedState(host)
    val events = LocalPluginFrames.current?.events
    val colors = Shelf.colors
    var layer by remember { mutableStateOf<OverlayLayer?>(null) }
    var hello by remember { mutableIntStateOf(0) }
    if (!remember { framesSupported() }) {
        // Too old to keep the page sealed: no overlay, just a word on why.
        LaunchedEffect(plugin, page) { current.message(UPDATE_WEBVIEW); done() }
        return
    }
    BackHandler { done() }
    LaunchedEffect(plugin, page) { delay(OVERLAY_LIMIT_MS); done() }
    DisposableEffect(plugin, page) {
        val content = view.rootView.findViewById<ViewGroup>(android.R.id.content)
        val top = ViewCompat.getRootWindowInsets(view)?.getInsets(WindowInsetsCompat.Type.statusBars())?.top ?: 0
        // shelf.close() from the page (and overlay-done, which the host page turns into close) ends it, like ✕.
        val bridge = ShelfHostBridge(object : ShelfHostActions by ForwardingHost({ current }) { override fun close() = done() },
            onHello = { hello++ })
        val l = OverlayLayer(view.context, server, token, plugin, page, bridge, top) { done() }
        content?.addView(l, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        layer = l
        onDispose { layer = null; l.fadeAway() }
    }
    LaunchedEffect(layer, hello, colors) { if (hello > 0) layer?.emit("theme", themeJson(colors)) }
    LaunchedEffect(layer, events) {
        val l = layer ?: return@LaunchedEffect
        events?.collect { e -> l.emit(e.event, e.data) }
    }
}

@SuppressLint("ViewConstructor")
private class OverlayLayer(ctx: Context, server: String, token: String?, plugin: String, page: String, bridge: ShelfHostBridge,
                           statusBar: Int, private val onDone: () -> Unit) : FrameLayout(ctx) {
    private val web: WebView
    private var link: FrameLink? = null
    private var gone = false

    init {
        isClickable = false
        isFocusable = false
        web = object : WebView(ctx) {
            // Every touch goes through to the app underneath.
            override fun dispatchTouchEvent(ev: MotionEvent) = false
        }.apply {
            isFocusable = false
            // An overlay whose host page can't load (an older server) just closes, without a word.
            link = sealFrame(this, server, token, plugin, bridge, onFailed = { if (!gone) onDone() })
            if (link != null) loadUrl(frameUrl(server, plugin, page, "overlay", null))
        }
        addView(web, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))

        val d = resources.displayMetrics.density
        val size = (36 * d).toInt()
        val close = TextView(ctx).apply {
            text = "✕"
            setTextColor(Color.WHITE)
            textSize = 16f
            gravity = Gravity.CENTER
            contentDescription = "Close"
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(0x8C000000.toInt()) }
            isClickable = true
            setOnClickListener { onDone() }
        }
        addView(close, LayoutParams(size, size, Gravity.TOP or Gravity.END).apply {
            topMargin = statusBar + (12 * d).toInt()
            marginEnd = (12 * d).toInt()
        })
    }

    /** Hand the frame host page an event (song, state, theme). */
    fun emit(event: String, data: kotlinx.serialization.json.JsonObject) { if (!gone) link?.emit(event, data) }

    /** Fade out, then leave and free the WebView. Touches still go through while it fades. */
    fun fadeAway() {
        if (gone) return
        gone = true
        animate().alpha(0f).setDuration(FADE_MS).withEndAction {
            (parent as? ViewGroup)?.removeView(this)
            web.destroy()
        }.start()
    }
}
