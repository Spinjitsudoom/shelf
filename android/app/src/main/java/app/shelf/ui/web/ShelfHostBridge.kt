package app.shelf.ui.web

import android.webkit.JavascriptInterface
import app.shelf.data.Track
import app.shelf.playback.PlayerUi
import app.shelf.ui.theme.ShelfColors
import androidx.compose.ui.graphics.toArgb
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put

/**
 * What a plugin's sealed page may ask of the app, through its frame host page (plugin-frame.html on the
 * server, whose bridge.js checks the plugin's permissions first). Every call arrives already checked
 * for shape by [ShelfHostBridge], on the main thread.
 */
interface ShelfHostActions {
    fun play(ids: List<Long>, start: Int, shuffle: Boolean)
    fun queue(ids: List<Long>, next: Boolean)
    /** pause, resume, next, previous, or seek (to `arg` seconds). */
    fun control(name: String, arg: Double?)
    /** One of {"album": id}, {"playlist": id}, {"artist": name} or {"page": "other.html"} (the plugin's own). */
    fun open(target: JsonObject)
    fun message(text: String)
    fun close()
    /** An http(s) address: ask the person, then open it in the browser. */
    fun openLink(url: String)
    /** {song, playing, position, from, device}: see [nowPlayingJson]. Asked on the page's thread, not the main one. */
    fun nowPlaying(): JsonObject
}

/** The calls to whichever [ShelfHostActions] `get` gives now (a frame outlives the composition that made it). */
class ForwardingHost(private val get: () -> ShelfHostActions) : ShelfHostActions {
    override fun play(ids: List<Long>, start: Int, shuffle: Boolean) = get().play(ids, start, shuffle)
    override fun queue(ids: List<Long>, next: Boolean) = get().queue(ids, next)
    override fun control(name: String, arg: Double?) = get().control(name, arg)
    override fun open(target: JsonObject) = get().open(target)
    override fun message(text: String) = get().message(text)
    override fun close() = get().close()
    override fun openLink(url: String) = get().openLink(url)
    override fun nowPlaying(): JsonObject = get().nowPlaying()
}

private const val MAX_IDS = 500
private const val MAX_MESSAGE = 500
private const val CALLS_PER_SECOND = 20
private const val PLAY_EVERY_MS = 1000L
private val CONTROLS = setOf("pause", "resume", "next", "previous", "seek")

private val mainThread by lazy { android.os.Handler(android.os.Looper.getMainLooper()) }

/**
 * The `ShelfHost` JavaScript interface the frame host page calls. It reads each call's JSON, drops
 * anything malformed, keeps to the same rate limits as the page side (20 calls a second, `play` at
 * most once a second) and hands the rest to [actions] on the main thread.
 *
 * Android puts this object in every frame of the WebView, the sealed plugin page's too, so none of
 * this may trust its caller: the app checks the plugin's permissions again where it matters (playback).
 */
class ShelfHostBridge(
    private val actions: ShelfHostActions,
    private val onResize: (Int) -> Unit = {},
    private val clock: () -> Long = { System.nanoTime() / 1_000_000 },
    private val post: (() -> Unit) -> Unit = { block -> mainThread.post(block) },
) {
    private val recent = ArrayDeque<Long>()
    private var lastPlay = Long.MIN_VALUE

    /** Within the rate limit (and counted), or not. */
    @Synchronized private fun allowed(): Boolean {
        val now = clock()
        while (recent.isNotEmpty() && now - recent.first() >= 1000) recent.removeFirst()
        if (recent.size >= CALLS_PER_SECOND) return false
        recent.addLast(now)
        return true
    }

    @Synchronized private fun playAllowed(): Boolean {
        val now = clock()
        if (lastPlay != Long.MIN_VALUE && now - lastPlay < PLAY_EVERY_MS) return false
        lastPlay = now
        return true
    }

    private fun act(block: (ShelfHostActions) -> Unit) {
        if (!allowed()) return
        post { runCatching { block(actions) } }
    }

    @JavascriptInterface fun play(json: String?) {
        val o = parseObject(json) ?: return
        val ids = ids(o) ?: return
        val start = (o["start"] as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull?.takeIf { it >= 0 && it < ids.size }?.toInt() ?: 0
        val shuffle = (o["shuffle"] as? JsonPrimitive)?.booleanOrNull ?: false
        if (!playAllowed()) return
        act { it.play(ids, start, shuffle) }
    }

    @JavascriptInterface fun queue(json: String?) {
        val o = parseObject(json) ?: return
        val ids = ids(o) ?: return
        val next = (o["next"] as? JsonPrimitive)?.booleanOrNull ?: false
        act { it.queue(ids, next) }
    }

    @JavascriptInterface fun control(name: String?) = control(name, Double.NaN)

    @JavascriptInterface fun control(name: String?, arg: Double) {
        if (name !in CONTROLS) return
        val seconds = if (name == "seek") arg.takeIf { it.isFinite() && it >= 0 } ?: return else null
        act { it.control(name!!, seconds) }
    }

    @JavascriptInterface fun open(json: String?) {
        val target = openTarget(parseObject(json) ?: return) ?: return
        act { it.open(target) }
    }

    @JavascriptInterface fun message(text: String?) {
        val t = text?.trim()?.take(MAX_MESSAGE)?.takeIf { it.isNotBlank() } ?: return
        act { it.message(t) }
    }

    @JavascriptInterface fun close() = act { it.close() }

    @JavascriptInterface fun resize(px: Double) {
        if (!px.isFinite()) return
        val h = px.toInt().coerceIn(0, 10_000)
        post { onResize(h) }
    }

    @JavascriptInterface fun openLink(url: String?) {
        val u = webAddress(url) ?: return
        act { it.openLink(u) }
    }

    @JavascriptInterface fun nowPlaying(): String = runCatching { actions.nowPlaying().toString() }.getOrDefault("{}")

    private companion object {
        val json = Json { ignoreUnknownKeys = true }

        fun parseObject(text: String?): JsonObject? =
            text?.takeIf { it.length <= 100_000 }?.let { runCatching { json.parseToJsonElement(it) as? JsonObject }.getOrNull() }

        /** Whole positive numbers, as many as a page may play at once; anything else and the call is dropped. */
        fun ids(o: JsonObject): List<Long>? {
            val list = o["ids"] as? JsonArray ?: return null
            if (list.isEmpty()) return null
            return list.take(MAX_IDS).map { e -> (e as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull?.takeIf { it > 0 } ?: return null }
        }

        fun positive(e: JsonElement?): Long? = (e as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull?.takeIf { it in 1..Int.MAX_VALUE }

        /** A page of the plugin's own: a relative path inside its pages, nothing that leaves them. */
        private val PAGE = Regex("^[^/\\\\:?#\\u0000-\\u001f][^\\\\:?#\\u0000-\\u001f]{0,199}$")

        fun openTarget(o: JsonObject): JsonObject? {
            positive(o["album"])?.let { return buildJsonObject { put("album", it) } }
            positive(o["playlist"])?.let { return buildJsonObject { put("playlist", it) } }
            (o["artist"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim()?.takeIf { it.isNotEmpty() && it.length <= 300 }
                ?.let { return buildJsonObject { put("artist", it) } }
            (o["page"] as? JsonPrimitive)?.takeIf { it.isString }?.content
                ?.takeIf { PAGE.matches(it) && it.split('/').none { part -> part == ".." || part == "." || part.isEmpty() } }
                ?.let { return buildJsonObject { put("page", it) } }
            return null
        }

        fun webAddress(url: String?): String? {
            val u = url?.trim()?.takeIf { it.length <= 4000 } ?: return null
            val parsed = runCatching { java.net.URI(u) }.getOrNull() ?: return null
            if (parsed.scheme?.lowercase() !in setOf("http", "https") || parsed.host.isNullOrEmpty()) return null
            return u
        }
    }
}

/** The script that hands an event (song, state, theme) to the frame host page, which passes it to the plugin's page. */
fun emitJs(event: String, data: JsonObject): String =
    "window.shelfHost&&shelfHost.emit(${safeJs(JsonPrimitive(event).toString())},${safeJs(data.toString())})"

/** JSON is JavaScript, except that older engines end a string at these two line breaks. */
private fun safeJs(json: String) = json.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

private val trackJson = Json { explicitNulls = false; encodeDefaults = false }

/** Where the music is playing from, as a page sees it: {"album": 3}, {"playlist": 7}, {"artist": "Name"} or null. */
fun playingFrom(route: String?): JsonObject? {
    val parts = route?.split('/', limit = 2)?.takeIf { it.size == 2 } ?: return null
    return when (parts[0]) {
        "album", "playlist" -> parts[1].toIntOrNull()?.let { id -> buildJsonObject { put(parts[0], id) } }
        "artist" -> runCatching { java.net.URLDecoder.decode(parts[1].replace("+", "%2B"), "UTF-8") }.getOrNull()
            ?.takeIf { it.isNotBlank() }?.let { n -> buildJsonObject { put("artist", n) } }
        else -> null
    }
}

/** What's playing, for `shelf.nowPlaying()` and the song and state events: {song, playing, position, from, device}. */
fun nowPlayingJson(ui: PlayerUi, device: String?): JsonObject = buildJsonObject {
    put("song", ui.current?.let { trackJson.encodeToJsonElement(Track.serializer(), it) } ?: JsonNull)
    put("playing", ui.playing)
    put("position", ui.positionMs / 1000.0)
    put("from", playingFrom(ui.context?.route) ?: JsonNull)
    put("device", device)
}

/**
 * The events a change in the player makes: "song" when the song changes, "state" on play, pause or a
 * seek (the position somewhere other than where playing on would have taken it). Time passing is neither.
 */
fun playerEvents(before: PlayerUi?, now: PlayerUi, elapsedMs: Long): List<String> {
    if (before == null) return emptyList()
    if (before.current?.id != now.current?.id) return listOf("song")
    val expected = before.positionMs + if (before.playing) elapsedMs else 0
    return if (before.playing != now.playing || kotlin.math.abs(now.positionMs - expected) > 2500) listOf("state") else emptyList()
}

private fun hex(c: androidx.compose.ui.graphics.Color) = "#%06x".format(c.toArgb() and 0xffffff)

/** The app's colours, for `shelf.context.theme` and the theme event: {dark, colors: {tray sleeve ink ink2 rule accent accent_ink}}. */
fun themeJson(c: ShelfColors): JsonObject = buildJsonObject {
    put("dark", c.dark)
    put("colors", buildJsonObject {
        put("tray", hex(c.tray)); put("sleeve", hex(c.sleeve)); put("ink", hex(c.ink)); put("ink2", hex(c.ink2))
        put("rule", hex(c.rule)); put("accent", hex(c.cobalt)); put("accent_ink", hex(c.cobaltInk))
    })
}

/** The words for the pages a panel shows on. */
fun panelPlaces(kind: String) = when (kind) {
    "album" -> "albums"; "playlist" -> "playlists"; "artist" -> "artists"; "now_playing" -> "Now Playing"; else -> kind
}

/** A panel's menu entry: "Hide on albums", "Hide on Now Playing"… */
fun hideLabel(kind: String) = "Hide on ${panelPlaces(kind)}"
