package app.shelf.ui.web

import kotlinx.serialization.json.doubleOrNull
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
 * for shape (and rate) by [ShelfHostBridge], on the main thread.
 */
interface ShelfHostActions {
    /** Playback: each calls `done` once, with null when it went ahead, or the error to answer the page with
     * (the app checks again that the plugin may control playback before anything plays). */
    fun play(ids: List<Long>, start: Int, shuffle: Boolean, done: (error: String?) -> Unit)
    fun queue(ids: List<Long>, next: Boolean, done: (error: String?) -> Unit)
    /** pause, resume, next, previous, or seek (to `arg` seconds). */
    fun control(name: String, arg: Double?, done: (error: String?) -> Unit)
    /** One of {"album": id}, {"playlist": id}, {"artist": name} or {"page": "other.html"} (the plugin's own). */
    fun open(target: JsonObject)
    fun message(text: String)
    /** Reload what the app keeps of the person's "likes" or "playlists" (a page changed them). */
    fun refresh(what: String)
    fun close()
    /** An http(s) address: ask the person, then open it in the browser. False when a question is already showing (this one is dropped). */
    fun openLink(url: String): Boolean
    /** {song, playing, position, from, device}: see [nowPlayingJson]. */
    fun nowPlaying(): JsonObject
}

/** The calls to whichever [ShelfHostActions] `get` gives now (a frame outlives the composition that made it). */
class ForwardingHost(private val get: () -> ShelfHostActions) : ShelfHostActions {
    override fun play(ids: List<Long>, start: Int, shuffle: Boolean, done: (String?) -> Unit) = get().play(ids, start, shuffle, done)
    override fun queue(ids: List<Long>, next: Boolean, done: (String?) -> Unit) = get().queue(ids, next, done)
    override fun control(name: String, arg: Double?, done: (String?) -> Unit) = get().control(name, arg, done)
    override fun open(target: JsonObject) = get().open(target)
    override fun message(text: String) = get().message(text)
    override fun close() = get().close()
    override fun openLink(url: String) = get().openLink(url)
    override fun refresh(what: String) = get().refresh(what)
    override fun nowPlaying(): JsonObject = get().nowPlaying()
}

private const val MAX_IDS = 500
private const val MAX_MESSAGE = 500
private const val CALLS_PER_SECOND = 20
private const val PLAY_EVERY_MS = 800L
private val CONTROLS = setOf("pause", "resume", "next", "previous", "seek")

/**
 * The app's side of `ShelfHost`, the frame host page's line to the app (plugin-frame.html, served by
 * the server, with bridge.js's Android adapter).
 *
 * **Transport.** `ShelfHost` is an androidx.webkit web message listener, given only to frames whose
 * origin is exactly the server's (`scheme://host[:port]`, [originRule]) and answered only from the main
 * frame. A sealed plugin page runs in a sandboxed, opaque-origin frame, so it never gets the object.
 *
 * **Protocol** (all messages are JSON text):
 * - Page → app: `ShelfHost.postMessage(JSON.stringify({id, call, args}))`.
 *   - `id` is a number or string, echoed in the reply; a message without one (or that isn't a JSON
 *     object) is dropped unanswered.
 *   - The host page sends `{"id": 0, "call": "hello"}` as soon as it loads, so the app has its reply
 *     proxy for events; the app answers `{"id": 0, "ok": true, "value": null}` and then sends `theme`.
 *   - `call` and `args` (an object; leave it out where there's none):
 *
 *     | call | args | value |
 *     |---|---|---|
 *     | `hello` | – | null |
 *     | `play` | `{"ids": [3, 4], "start": 0, "shuffle": false}` (start, shuffle optional) | null |
 *     | `queue` | `{"ids": [3, 4], "next": true}` (next optional, default false) | null |
 *     | `control` | `{"name": "pause"\|"resume"\|"next"\|"previous"\|"seek", "arg": 42.5}` (arg: seconds, seek only) | null |
 *     | `open` | `{"album": 3}` \| `{"playlist": 7}` \| `{"artist": "Name"}` \| `{"page": "other.html"}` | null |
 *     | `message` | `{"text": "Saved"}` | null |
 *     | `close` | – | null |
 *     | `resize` | `{"px": 300}` (CSS px; panels) | null |
 *     | `openLink` | `{"url": "https://…"}` (the app asks "Open <host>?") | null |
 *     | `refresh` | `{"what": "likes"\|"playlists"}` (the app reloads them; the host page sends it without waiting for the answer) | null |
 *     | `nowPlaying` | – | `{song, playing, position, from, device}` ([nowPlayingJson]) |
 *
 * - App → page, through the reply proxy of the first message (hello):
 *   - replies `{"id": <same>, "ok": true, "value": …}` or `{"id": <same>, "ok": false, "error": "…"}`, where error
 *     is `"not in this Shelf"` (unknown call), `"bad arguments"` (including more than 500 ids), `"too many calls"`,
 *     `"failed"`, or for play, queue and control `"<plugin> needs the \"playback\" permission: add it to plugin.toml"`;
 *   - events `{"event": "song"|"state"|"theme", "data": {…}}` ([eventMessage]): song and state carry the
 *     nowPlaying value, theme carries [themeJson].
 *
 * Play, queue and control are answered once the app has checked again that the plugin may control
 * playback (bridge.js checks first) and has the songs; every other call is answered at once. As defence
 * in depth this keeps the same rate limits as the page side, per frame: 20 calls a second, and `play` at
 * most once every 800 ms (the page side's 1/s is the real limit; the slack absorbs timing jitter). Messages arrive on the main thread, where [handle] runs the actions.
 */
class ShelfHostBridge(
    private val actions: ShelfHostActions,
    private val onResize: (Int) -> Unit = {},
    /** The host page said hello: it can take events now (the app sends theme). */
    private val onHello: () -> Unit = {},
    private val clock: () -> Long = { System.nanoTime() / 1_000_000 },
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

    /**
     * One message from the frame host page. Its answer goes to [reply], once: at once for most calls, when
     * the app has finished for play, queue and control. Nothing is answered when there's no one to answer
     * (not a JSON object, or no id).
     */
    fun handle(message: String?, reply: (JsonObject) -> Unit) {
        val m = parseObject(message) ?: return
        val id = (m["id"] as? JsonPrimitive)?.takeIf { it !is JsonNull } ?: return
        fun ok(value: JsonElement = JsonNull) = reply(buildJsonObject { put("id", id); put("ok", true); put("value", value) })
        fun no(error: String) = reply(buildJsonObject { put("id", id); put("ok", false); put("error", error) })
        var answered = false
        /** Playback's answer, whenever it comes (only the first counts). */
        val done: (String?) -> Unit = { error -> if (!answered) { answered = true; if (error == null) ok() else no(error) } }
        val call = (m["call"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return no("not in this Shelf")
        if (call == "hello") { onHello(); return ok() }
        if (call !in CALLS) return no("not in this Shelf")
        val args = m["args"] as? JsonObject ?: JsonObject(emptyMap())
        // Shape first, so a malformed call costs nothing against the limits. Each returns its value, or
        // null when it answers by itself through `done`.
        val run: (() -> JsonElement?)? = when (call) {
            "play" -> ids(args)?.let { ids ->
                val start = (args["start"] as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull?.takeIf { it >= 0 && it < ids.size }?.toInt() ?: 0
                val shuffle = (args["shuffle"] as? JsonPrimitive)?.booleanOrNull ?: false
                fun(): JsonElement? { actions.play(ids, start, shuffle, done); return null }
            }
            "queue" -> ids(args)?.let { ids ->
                val next = (args["next"] as? JsonPrimitive)?.booleanOrNull ?: false
                fun(): JsonElement? { actions.queue(ids, next, done); return null }
            }
            "control" -> (args["name"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.takeIf { it in CONTROLS }?.let { name ->
                if (name != "seek") fun(): JsonElement? { actions.control(name, null, done); return null }
                else (args["arg"] as? JsonPrimitive)?.takeIf { !it.isString }?.doubleOrNull?.takeIf { it.isFinite() && it >= 0 }
                    ?.let { s -> fun(): JsonElement? { actions.control(name, s, done); return null } }
            }
            "open" -> openTarget(args)?.let { target -> fun(): JsonElement? { actions.open(target); return JsonNull } }
            "message" -> (args["text"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim()?.take(MAX_MESSAGE)?.takeIf { it.isNotBlank() }
                ?.let { t -> fun(): JsonElement? { actions.message(t); return JsonNull } }
            "close" -> fun(): JsonElement? { actions.close(); return JsonNull }
            "resize" -> (args["px"] as? JsonPrimitive)?.takeIf { !it.isString }?.doubleOrNull?.takeIf { it.isFinite() }
                ?.let { px -> fun(): JsonElement? { onResize(px.toInt().coerceIn(0, 10_000)); return JsonNull } }
            "openLink" -> webAddress((args["url"] as? JsonPrimitive)?.takeIf { it.isString }?.content)
                ?.let { u -> fun(): JsonElement? { if (!actions.openLink(u)) throw IllegalStateException("a link is already asked"); return JsonNull } }
            "refresh" -> (args["what"] as? JsonPrimitive)?.takeIf { it.isString }?.content?.takeIf { it in REFRESHES }
                ?.let { w -> fun(): JsonElement? { actions.refresh(w); return JsonNull } }
            else -> fun(): JsonElement? = actions.nowPlaying()  // nowPlaying
        }
        if (run == null) return no("bad arguments")
        if (!allowed() || (call == "play" && !playAllowed())) return no("too many calls")
        val value = try { run() } catch (e: Exception) { return done("failed") }
        if (value != null) ok(value)
    }

    private companion object {
        val json = Json { ignoreUnknownKeys = true }
        val CALLS = setOf("play", "queue", "control", "open", "message", "close", "resize", "openLink", "refresh", "nowPlaying")
        val REFRESHES = setOf("likes", "playlists")

        fun parseObject(text: String?): JsonObject? =
            text?.takeIf { it.length <= 100_000 }?.let { runCatching { json.parseToJsonElement(it) as? JsonObject }.getOrNull() }

        /** Whole positive numbers, at most as many as a page may play at once; anything else and the call is refused. */
        fun ids(o: JsonObject): List<Long>? {
            val list = o["ids"] as? JsonArray ?: return null
            if (list.isEmpty() || list.size > MAX_IDS) return null
            return list.map { e -> (e as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull?.takeIf { it > 0 } ?: return null }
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

/**
 * The app's own check that a plugin may control playback (bridge.js on the frame host page checks first;
 * this is defence in depth). It asks the server about the frame's own page, since a plugin needn't have
 * an index.html (`permissions` is GET /api/plugin-frames/<id>?page=…), and remembers a yes for a minute.
 * [check] gives null when allowed, else the error for the page.
 */
class PlaybackCheck(
    private val permissions: suspend (plugin: String, page: String) -> List<String>,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    private val allowedAt = HashMap<String, Long>()

    suspend fun check(plugin: String, page: String): String? {
        allowedAt[plugin]?.let { if (clock() - it < 60_000) return null }
        val perms = try { permissions(plugin, page) } catch (e: app.shelf.data.ShelfError) {
            allowedAt.remove(plugin); return e.message ?: "failed"
        }
        if ("playback" !in perms) { allowedAt.remove(plugin); return "$plugin needs the \"playback\" permission: add it to plugin.toml" }
        allowedAt[plugin] = clock()
        return null
    }
}

/**
 * A page's playback call, answered: [allowed] first (null: go ahead, else its error), then [block] (null:
 * done, else its error). Anything thrown on the way is "failed", so the page's promise never hangs.
 */
suspend fun playbackAnswer(allowed: suspend () -> String?, block: suspend () -> String?): String? =
    try { allowed() ?: block() }
    catch (e: kotlinx.coroutines.CancellationException) { throw e }
    catch (e: Exception) { "failed" }

/** The answer to a page asking to play or queue songs of which none are in the library (the web's words too). */
const val NO_SONGS = "None of those songs are in this library"

/**
 * A page's `play`: the songs found (by [find], in the order asked, unknown ones left out) go to [play]
 * from the one asked to start at, or shuffled from the top. [NO_SONGS] when none are found.
 */
suspend fun playFromPage(ids: List<Long>, start: Int, shuffle: Boolean, find: suspend (List<Long>) -> List<Track>,
                         play: (songs: List<Track>, at: Int) -> Unit): String? {
    val songs = find(ids)
    if (songs.isEmpty()) return NO_SONGS
    if (shuffle) play(songs, app.shelf.playback.SHUFFLE_ALL)
    else play(songs, songs.indexOfFirst { it.id.toLong() == ids.getOrNull(start) }.coerceAtLeast(0))
    return null
}

/** A page's `queue`: the songs found (in the order asked) go to [queue]. [NO_SONGS] when none are found. */
suspend fun queueFromPage(ids: List<Long>, find: suspend (List<Long>) -> List<Track>, queue: (songs: List<Track>) -> Unit): String? {
    val songs = find(ids)
    if (songs.isEmpty()) return NO_SONGS
    queue(songs)
    return null
}

/** An event (song, state, theme) for the frame host page, which passes it to the plugin's page: `{"event", "data"}`. */
fun eventMessage(event: String, data: JsonObject): String = buildJsonObject { put("event", event); put("data", data) }.toString()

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

/** What's playing, for `shelf.nowPlaying()` and the song and state events: {song, playing, position, from, device}.
 * [private]: in a private session pages see nothing playing (one that can reach the internet could send it out). */
fun nowPlayingJson(ui: PlayerUi, device: String?, private: Boolean = false): JsonObject =
    if (private) nowPlayingJson(PlayerUi(), null) else buildJsonObject {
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

/**
 * [playerEvents] as plugin pages get them: none in a private session, and a "song" event when one is
 * switched on (pages see the music stop) or off (what's playing now).
 */
fun pageEvents(before: PlayerUi?, now: PlayerUi, elapsedMs: Long, wasPrivate: Boolean, private: Boolean): List<String> = when {
    before == null -> emptyList()
    private != wasPrivate -> listOf("song")
    private -> emptyList()
    else -> playerEvents(before, now, elapsedMs)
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
