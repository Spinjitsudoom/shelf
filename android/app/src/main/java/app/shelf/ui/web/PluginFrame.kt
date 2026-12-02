package app.shelf.ui.web

import android.annotation.SuppressLint
import android.graphics.Color
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import app.shelf.R
import app.shelf.data.PluginPanel
import app.shelf.ui.theme.Shelf
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.serialization.json.JsonObject
import okhttp3.HttpUrl
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/** Panels start this tall (dp, which is a page's CSS px), grow with their page up to [PANEL_MAX_SHARE] of the screen. */
const val PANEL_START_DP = 160
const val PANEL_MAX_SHARE = 0.6f
/** At most this many panels on one screen, in plugin-name order (the server sends them so). */
const val MAX_PANELS = 3

/** The server's address with a path that ends in "/" (so relative addresses resolve under it). */
private fun base(server: String): HttpUrl? = server.trim().let { if (it.endsWith("/")) it else "$it/" }.toHttpUrlOrNull()

/** The frame host page for one of a plugin's pages: `plugin-frame.html?plugin=…&page=…&slot=…&item=…` on the server. */
fun frameUrl(server: String, plugin: String, page: String, slot: String, item: JsonObject?, kind: String? = null): String {
    val b = base(server) ?: return "about:blank"
    return b.newBuilder().addPathSegment("plugin-frame.html")
        .addQueryParameter("plugin", plugin)
        .addQueryParameter("page", page.trimStart('/').ifBlank { "index.html" })
        .addQueryParameter("slot", slot)
        .apply { if (slot == "panel" && !kind.isNullOrBlank()) addQueryParameter("kind", kind) }
        .apply { if (item != null) addQueryParameter("item", item.toString()) }
        .build().toString()
}

/**
 * Whether a frame may go to `url`. The whole view stays on the frame host page; the frame inside it
 * may only hold this plugin's own signed pages (`/plugins/<id>/~<sig>/…`) or a blank page. Nothing
 * from another site, another plugin or the rest of Shelf.
 */
fun mayLoad(server: String, plugin: String, url: String, mainFrame: Boolean): Boolean {
    if (!mainFrame && (url == "about:blank" || url == "about:srcdoc")) return true
    val b = base(server) ?: return false
    val u = url.toHttpUrlOrNull() ?: return false
    if (u.scheme != b.scheme || u.host != b.host || u.port != b.port) return false
    if (mainFrame) return u.encodedPath == b.encodedPath + "plugin-frame.html" && u.queryParameter("plugin") == plugin
    val own = b.newBuilder().addPathSegment("plugins").addPathSegment(plugin).build().encodedPath + "/~"
    return u.encodedPath.startsWith(own) && ".." !in u.pathSegments
}

/** An event for the frames: its name (song, state) and data. */
data class HostEvent(val event: String, val data: JsonObject)

/** What plugin frames need from the app around them. */
class PluginFrames(
    val server: String,
    val token: String?,
    /** The app's side of `ShelfHost` for one of a plugin's frames (its page); `onClose` is what `shelf.close()` does there. */
    val host: (plugin: String, page: String, onClose: () -> Unit) -> ShelfHostActions,
    /** The player's song and state events, for every open frame. */
    val events: Flow<HostEvent> = emptyFlow(),
    /** The panels on a screen, by [panelKey]: filled when the screen opens. */
    val panels: (key: String) -> List<PluginPanel> = { emptyList() },
    /** Plugins' names, by id, for the panels' headers. */
    val names: Map<String, String> = emptyMap(),
    /** Hide a plugin's panel on every page of this kind. */
    val hide: (plugin: String, kind: String) -> Unit = { _, _ -> },
)

val LocalPluginFrames = compositionLocalOf<PluginFrames?> { null }

/** The key a screen's panels are kept under: "album:3", "playlist:7", "artist:Kate Bush", "now_playing". */
fun panelKey(kind: String, id: Int? = null, name: String? = null): String = when {
    id != null -> "$kind:$id"
    name != null -> "$kind:$name"
    else -> kind
}

/**
 * The rule for who gets `ShelfHost`: exactly the server's origin, `scheme://host[:port]` (no port when it's
 * the scheme's own). A sealed plugin page's frame has an opaque origin, so it never matches.
 */
fun originRule(server: String): String? {
    val b = base(server) ?: return null
    val host = if (':' in b.host) "[${b.host}]" else b.host
    return "${b.scheme}://$host" + if (b.port != HttpUrl.defaultPort(b.scheme)) ":${b.port}" else ""
}

/** Whether this phone's WebView can give `ShelfHost` to the frame host page alone (web message listeners). */
fun framesSupported(): Boolean = runCatching { WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) }.getOrDefault(false)

/** Shown instead of a plugin's frame on a WebView too old to keep the page sealed. */
const val UPDATE_WEBVIEW = "Update Android System WebView to see this plugin"
/** Shown instead of a plugin's frame when the server has no frame host page (older than toolkit 1.4). */
const val NEEDS_NEWER_SERVER = "This needs a newer Shelf server"
/** Shown instead of a plugin's frame when its host page couldn't be loaded at all. */
const val FRAME_FAILED = "Couldn’t open this plugin’s page"

/**
 * What a failed load means for a plugin's frame: the note to show instead of it, or null to carry on.
 * Only the frame host page itself (the main frame) counts: a plugin page inside it, or one of its files,
 * is bridge.js's to handle. A 404 for the host page is a server from before it existed.
 */
fun frameFailure(mainFrame: Boolean, status: Int?): String? = when {
    !mainFrame -> null
    status == 404 -> NEEDS_NEWER_SERVER
    status != null && status < 400 -> null
    else -> FRAME_FAILED
}

/** The app's sign-in for a WebView on the server, with the attributes the server gives it itself. */
fun sessionCookie(server: String, token: String): String =
    "shelf_session=$token; path=/; SameSite=Lax; HttpOnly" + if (server.trim().startsWith("https://", ignoreCase = true)) "; Secure" else ""

/**
 * A frame host page's line to the app: [ShelfHostBridge] answers its messages, and events go back
 * through the reply proxy of its latest message (it says hello on load). Main frame only.
 */
internal class FrameLink(private val bridge: ShelfHostBridge) : WebViewCompat.WebMessageListener {
    private var proxy: JavaScriptReplyProxy? = null

    override fun onPostMessage(view: WebView, message: WebMessageCompat, sourceOrigin: android.net.Uri, isMainFrame: Boolean,
                               replyProxy: JavaScriptReplyProxy) {
        if (!isMainFrame) return
        proxy = replyProxy
        // Answers may come later (playback waits for the app's own checks), on the main thread too.
        bridge.handle(runCatching { message.data }.getOrNull()) { reply -> runCatching { replyProxy.postMessage(reply.toString()) } }
    }

    /** An event for the page (song, state, theme); dropped until the page has said hello. */
    fun emit(event: String, data: JsonObject) { runCatching { proxy?.postMessage(eventMessage(event, data)) } }
}

/**
 * Sets up a WebView to hold a sealed frame host page: signed in, no file access, never navigating away,
 * `ShelfHost` for the server's origin only. Null (and nothing set up) when the WebView can't do that
 * ([framesSupported]) or the server's address makes no origin rule.
 */
@SuppressLint("SetJavaScriptEnabled", "RequiresFeature")
internal fun sealFrame(web: WebView, server: String, token: String?, plugin: String, bridge: ShelfHostBridge,
                       onFailed: (note: String) -> Unit = {}): FrameLink? {
    if (!framesSupported()) return null
    val origin = originRule(server) ?: return null
    val link = FrameLink(bridge)
    try { WebViewCompat.addWebMessageListener(web, "ShelfHost", setOf(origin), link) }
    catch (e: IllegalArgumentException) { android.util.Log.w("ShelfPlugin", "No ShelfHost for $origin: ${e.message}"); return null }
    if (token != null) {
        CookieManager.getInstance().setCookie(server, sessionCookie(server, token))
        CookieManager.getInstance().flush()
    }
    // Inspectable from a computer (chrome://inspect) in debug builds only.
    WebView.setWebContentsDebuggingEnabled(app.shelf.BuildConfig.DEBUG)
    web.settings.javaScriptEnabled = true
    web.settings.domStorageEnabled = true
    web.settings.mediaPlaybackRequiresUserGesture = false
    web.settings.allowFileAccess = false
    web.settings.allowContentAccess = false
    web.settings.setSupportMultipleWindows(false)
    web.setBackgroundColor(Color.TRANSPARENT)
    web.webViewClient = object : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
            !mayLoad(server, plugin, request.url.toString(), request.isForMainFrame)
        // The host page itself didn't load (an older server has none: "Not Found"): say why instead.
        override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: android.webkit.WebResourceResponse) {
            frameFailure(request.isForMainFrame, response.statusCode)?.let(onFailed)
        }
        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: android.webkit.WebResourceError) {
            frameFailure(request.isForMainFrame, null)?.let(onFailed)
        }
    }
    web.webChromeClient = object : android.webkit.WebChromeClient() {
        override fun onConsoleMessage(m: android.webkit.ConsoleMessage): Boolean {
            if (m.messageLevel() == android.webkit.ConsoleMessage.MessageLevel.ERROR)
                android.util.Log.w("ShelfPlugin", "$plugin: ${m.message()} (${m.sourceId()}:${m.lineNumber()})")
            return true
        }
    }
    return link
}

/**
 * One of a plugin's pages, sealed: a WebView on the server's frame host page, which holds the page in
 * a sandboxed frame and talks to the app through `ShelfHost` ([host]). `slot` is page, panel or
 * overlay; `item` is what a panel is about ({"id": 3}, {"name": "Kate Bush"}). The page's own height
 * requests come to [onHeight] (CSS px, which are dp here). The player's events reach it from
 * [PluginFrames.events], and the app's colours whenever they change.
 */
@Composable
fun PluginFrame(server: String, token: String?, plugin: String, page: String, slot: String, item: JsonObject?,
                host: ShelfHostActions, modifier: Modifier = Modifier, onHeight: (Int) -> Unit = {}, kind: String? = null) {
    val current by rememberUpdatedState(host)
    val height by rememberUpdatedState(onHeight)
    val events = LocalPluginFrames.current?.events
    val colors = Shelf.colors
    val theme by rememberUpdatedState(themeJson(colors))
    if (!remember { framesSupported() }) {
        // Too old to keep the page sealed: no frame at all.
        Text(UPDATE_WEBVIEW, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2,
            modifier = Modifier.padding(16.dp).testTag("plugin-update-webview"))
        LaunchedEffect(Unit) { height(56) }
        return
    }
    var link by remember { mutableStateOf<FrameLink?>(null) }
    var hello by remember { mutableIntStateOf(0) }
    var failed by remember { mutableStateOf<String?>(null) }
    val url = remember(server, plugin, page, slot, item, kind) { frameUrl(server, plugin, page, slot, item, kind) }
    failed?.let { note ->
        Text(note, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2,
            modifier = Modifier.padding(16.dp).testTag("plugin-frame-failed"))
        LaunchedEffect(note) { height(56) }
        return
    }
    key(url) {
        AndroidView(
            modifier = modifier,
            factory = { ctx ->
                WebView(ctx).apply {
                    // Without this the WebView is "wrap content" and gives the page a 0 px tall window.
                    layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                    val l = sealFrame(this, server, token, plugin,
                        ShelfHostBridge(ForwardingHost { current }, onResize = { height(it) }, onHello = { hello++ }),
                        onFailed = { note -> if (failed == null) failed = note })
                    if (l != null) { tag = l; link = l; loadUrl(url) }
                }
            },
            onRelease = { view -> val own = view.tag; view.destroy(); if (link === own) link = null },
        )
    }
    // The colours: once the host page has said hello, and again when they change.
    LaunchedEffect(link, hello, colors) { if (hello > 0) link?.emit("theme", theme) }
    LaunchedEffect(link, events) {
        val l = link ?: return@LaunchedEffect
        events?.collect { e -> l.emit(e.event, e.data) }
    }
}

/**
 * The panels plugins show on a screen (album, playlist, artist, now_playing), each under a small header
 * with its plugin's name and a ⋯ menu to hide it on every page of this kind. A panel's page loads only
 * once it's been on screen; it starts [PANEL_START_DP] tall and follows its page's height, up to
 * [PANEL_MAX_SHARE] of the screen. A page that asks for no height (or closes) leaves no gap.
 */
@Composable
fun PluginPanels(kind: String, item: JsonObject?, panels: List<PluginPanel>, modifier: Modifier = Modifier) {
    val frames = LocalPluginFrames.current ?: return
    if (panels.isEmpty()) return
    Column(modifier.fillMaxWidth()) {
        panels.take(MAX_PANELS).forEach { p -> key(p.plugin, p.page) { Panel(frames, kind, item, p) } }
    }
}

/** A panel's header: "Name · Title", just the name when the title is empty or the same, the title for an older server that sends no name. */
fun panelHeader(p: PluginPanel, known: String? = null): String {
    val name = p.pluginName.ifBlank { known.orEmpty() }
    return when {
        name.isBlank() -> p.title.ifBlank { p.plugin }
        p.title.isBlank() || p.title == name -> name
        else -> "$name · ${p.title}"
    }
}

/** A screen's panels as the app found them when it opened ([PluginFrames.panels]). */
@Composable
fun ScreenPanels(kind: String, id: Int? = null, name: String? = null) {
    val frames = LocalPluginFrames.current ?: return
    val item = when {
        id != null -> kotlinx.serialization.json.buildJsonObject { put("id", kotlinx.serialization.json.JsonPrimitive(id)) }
        name != null -> kotlinx.serialization.json.buildJsonObject { put("name", kotlinx.serialization.json.JsonPrimitive(name)) }
        else -> null
    }
    PluginPanels(kind, item, frames.panels(panelKey(kind, id, name)))
}

@Composable
private fun Panel(frames: PluginFrames, kind: String, item: JsonObject?, p: PluginPanel) {
    var seen by remember { mutableStateOf(false) }
    var closed by remember { mutableStateOf(false) }
    var px by remember { mutableIntStateOf(PANEL_START_DP) }
    var menu by remember { mutableStateOf(false) }
    if (closed) return
    val most = (LocalConfiguration.current.screenHeightDp * PANEL_MAX_SHARE).toInt()
    val tall = px.coerceIn(0, most)
    Column(Modifier.fillMaxWidth().testTag("plugin-panel-${p.plugin}")) {
        if (tall > 0) Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp, top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(panelHeader(p, frames.names[p.plugin]), style = MaterialTheme.typography.labelLarge,
                color = Shelf.colors.ink2, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            Box {
                IconButton(onClick = { menu = true }) { Icon(painterResource(R.drawable.ic_more), "More", tint = Shelf.colors.ink2) }
                DropdownMenu(menu, { menu = false }, containerColor = Shelf.colors.sleeve) {
                    DropdownMenuItem({ Text(hideLabel(kind)) }, { menu = false; frames.hide(p.plugin, kind) })
                }
            }
        }
        Box(Modifier.fillMaxWidth().height(tall.dp).onGloballyPositioned { if (!seen && it.boundsInWindow().height > 0f) seen = true }) {
            if (seen) PluginFrame(frames.server, frames.token, p.plugin, p.page, "panel", item,
                host = frames.host(p.plugin, p.page) { closed = true }, modifier = Modifier.fillMaxWidth().height(tall.dp),
                onHeight = { px = it }, kind = kind)
        }
    }
}
