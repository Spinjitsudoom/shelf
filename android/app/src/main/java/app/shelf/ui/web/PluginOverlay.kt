package app.shelf.ui.web

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.MotionEvent
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.platform.LocalView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import kotlinx.coroutines.delay

/** How long an overlay may play before Shelf closes it, and how long it takes to fade away. */
const val OVERLAY_LIMIT_MS = 30_000L
private const val FADE_MS = 400L

/**
 * A plugin's overlay page (`path` is `plugins/<id>/<page>`), played over the whole app.
 *
 * Touches go through it to the app underneath; only its ✕ takes a tap. That's why it isn't drawn
 * in Compose: Compose gives a touch only to the topmost thing under the finger, so an AndroidView
 * would swallow every tap. Instead a native layer goes on the activity's content view, above the
 * ComposeView, and refuses touches, so Android offers them to Compose next.
 *
 * It ends when the page posts "shelf:overlay-done", on ✕ or Back, or after [OVERLAY_LIMIT_MS].
 */
@Composable
fun PluginOverlay(server: String, token: String?, path: String, onDone: () -> Unit) {
    val view = LocalView.current
    val done by rememberUpdatedState(onDone)
    BackHandler { done() }
    LaunchedEffect(path) { delay(OVERLAY_LIMIT_MS); done() }
    DisposableEffect(path) {
        val content = view.rootView.findViewById<ViewGroup>(android.R.id.content)
        val top = ViewCompat.getRootWindowInsets(view)?.getInsets(WindowInsetsCompat.Type.statusBars())?.top ?: 0
        val layer = OverlayLayer(view.context, server, token, path, top) { done() }
        content?.addView(layer, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        onDispose { layer.fadeAway() }
    }
}

/** The page the overlay WebView loads: the plugin's page in a see-through iframe, and the done message passed on. */
internal fun overlayWrapper(path: String): String = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>html,body{margin:0;height:100%;background:transparent;overflow:hidden}
iframe{position:fixed;inset:0;width:100%;height:100%;border:0;background:transparent;color-scheme:normal}</style></head>
<body><iframe src="/${path.replace("\"", "%22")}" allow="autoplay" referrerpolicy="same-origin"></iframe>
<script>addEventListener("message",function(e){if(e.source===document.querySelector("iframe").contentWindow&&e.data==="shelf:overlay-done")ShelfOverlay.done()})</script>
</body></html>"""

@SuppressLint("SetJavaScriptEnabled", "ViewConstructor")
private class OverlayLayer(ctx: Context, server: String, token: String?, path: String, statusBar: Int,
                           private val onDone: () -> Unit) : FrameLayout(ctx) {
    private val web: WebView
    private var gone = false

    init {
        isClickable = false
        isFocusable = false
        if (token != null) {
            CookieManager.getInstance().setCookie(server, "shelf_session=$token; path=/")
            CookieManager.getInstance().flush()
        }
        web = object : WebView(ctx) {
            // Every touch goes through to the app underneath.
            override fun dispatchTouchEvent(ev: MotionEvent) = false
        }.apply {
            isFocusable = false
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            setBackgroundColor(Color.TRANSPARENT)
            addJavascriptInterface(object {
                @JavascriptInterface fun done() { post { onDone() } }
            }, "ShelfOverlay")
            // An overlay stays put: it never navigates the whole view away.
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = request.isForMainFrame
            }
            loadDataWithBaseURL("${server.trimEnd('/')}/", overlayWrapper(path), "text/html", "utf-8", null)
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
