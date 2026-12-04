package app.shelf.ui.web

import app.shelf.data.Track
import app.shelf.playback.PlayContext
import app.shelf.playback.PlayerUi
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** What the page asked for, through the bridge. */
private class Recorder : ShelfHostActions {
    val calls = mutableListOf<String>()
    /** What playback answers (null: it went ahead); set to hold the answer back with [later]. */
    var playback: String? = null
    var later: ((String?) -> Unit)? = null
    var holding = false
    private fun answer(done: (String?) -> Unit) { if (holding) later = done else done(playback) }
    override fun play(ids: List<Long>, start: Int, shuffle: Boolean, done: (String?) -> Unit) { calls += "play $ids $start $shuffle"; answer(done) }
    override fun queue(ids: List<Long>, next: Boolean, done: (String?) -> Unit) { calls += "queue $ids $next"; answer(done) }
    override fun control(name: String, arg: Double?, done: (String?) -> Unit) { calls += "control $name $arg"; answer(done) }
    override fun open(target: JsonObject) { calls += "open $target" }
    override fun message(text: String) { calls += "message $text" }
    override fun close() { calls += "close" }
    var linkShowing = false
    override fun openLink(url: String): Boolean { if (linkShowing) return false; calls += "openLink $url"; return true }
    override fun refresh(what: String) { calls += "refresh $what" }
    override fun nowPlaying(): JsonObject = buildJsonObject { put("playing", true) }
}

class ShelfHostBridgeTest {
    private val host = Recorder()
    private var now = 10_000L
    private val heights = mutableListOf<Int>()
    private val bridge = ShelfHostBridge(host, onResize = { heights += it }, clock = { now })
    private var nextId = 1

    /** Every reply the bridge sent. */
    private val replies = mutableListOf<JsonObject>()

    /** A raw message; its reply, if one came straight away. */
    private fun raw(b: ShelfHostBridge, text: String?): JsonObject? {
        val before = replies.size
        b.handle(text) { replies += it }
        assertTrue("one reply at most", replies.size - before <= 1)
        return replies.drop(before).firstOrNull()
    }
    private fun raw(text: String?) = raw(bridge, text)

    /** Send `{id, call, args}` as the frame host page does; the reply as JSON. */
    private fun send(call: String, args: String? = null, id: Int = nextId++): JsonObject? =
        raw("""{"id":$id,"call":"$call"${if (args != null) ",\"args\":$args" else ""}}""")

    private fun ok(id: Int, value: String = "null") = Json.parseToJsonElement("""{"id":$id,"ok":true,"value":$value}""")
    private fun refused(id: Int, error: String): JsonObject = buildJsonObject { put("id", id); put("ok", false); put("error", error) }

    @Test fun helloAnswersAndCountsForNothing() {
        assertEquals(ok(0), raw("""{"id":0,"call":"hello"}"""))
        assertEquals(emptyList<String>(), host.calls)
    }

    @Test fun playParsesIdsStartAndShuffle() {
        assertEquals(ok(5), send("play", """{"ids":[3,4,5],"start":1,"shuffle":true}""", id = 5))
        assertEquals(listOf("play [3, 4, 5] 1 true"), host.calls)
    }

    @Test fun playDefaultsToTheFirstSongInOrder() {
        send("play", """{"ids":[7]}""")
        now += 2000
        send("play", """{"ids":[7,8],"start":9}""")  // a start outside the list starts at the top
        assertEquals(listOf("play [7] 0 false", "play [7, 8] 0 false"), host.calls)
    }

    @Test fun playIsAtMostOncePerSecond() {
        send("play", """{"ids":[1]}""")
        now += 400
        assertEquals(refused(9, "too many calls"), send("play", """{"ids":[2]}""", id = 9))
        now += 450
        send("play", """{"ids":[3]}""")
        assertEquals(listOf("play [1] 0 false", "play [3] 0 false"), host.calls)
    }

    /** The page hears about play, queue and control only once the app has checked and gone ahead. */
    @Test fun playbackIsAnsweredWhenTheAppHasFinished() {
        host.holding = true
        assertNull(send("queue", """{"ids":[1]}""", id = 6))
        host.later!!(null)
        assertEquals(ok(6), replies.last())
        val refusal = "liner needs the \"playback\" permission: add it to plugin.toml"
        assertNull(send("control", """{"name":"pause"}""", id = 7))
        host.later!!(refusal)
        assertEquals(refused(7, refusal), replies.last())
        host.later!!(null)  // a second answer is never sent
        assertEquals(2, replies.size)
    }

    @Test fun aPlaybackRefusalReachesThePage() {
        host.playback = "x needs the \"playback\" permission: add it to plugin.toml"
        assertEquals(refused(4, host.playback!!), send("play", """{"ids":[1]}""", id = 4))
    }

    /** A panel-only plugin has no index.html: the check asks about the frame's own page, which exists. */
    @Test fun thePlaybackCheckAsksAboutTheFramesOwnPage() = kotlinx.coroutines.test.runTest {
        val asked = mutableListOf<String>()
        var clock = 0L
        val check = PlaybackCheck({ plugin, page ->
            asked += "$plugin/$page"
            when {
                page == "index.html" -> throw app.shelf.data.ShelfError.Server(404, "No such page")
                plugin == "liner" -> listOf("playback", "history")
                else -> listOf("history")
            }
        }, clock = { clock })
        assertNull(check.check("liner", "notes.html"))
        assertEquals(listOf("liner/notes.html"), asked)
        assertNull(check.check("liner", "notes.html"))  // a yes is kept for a minute
        assertEquals(1, asked.size)
        clock += 61_000
        assertNull(check.check("liner", "notes.html"))
        assertEquals(2, asked.size)
        assertEquals("quiet needs the \"playback\" permission: add it to plugin.toml", check.check("quiet", "panel.html"))
        assertEquals("No such page", check.check("quiet", "index.html"))
    }

    /** Whatever goes wrong while playing, the page gets an answer: its promise never hangs. */
    @Test fun aPlaybackFailureIsAnsweredFailed() = kotlinx.coroutines.test.runTest {
        assertEquals("failed", playbackAnswer({ null }) { error("the player broke") })
        assertEquals("failed", playbackAnswer({ null }) { throw app.shelf.data.ShelfError.Offline() })
        assertEquals("failed", playbackAnswer({ throw IllegalStateException("check broke") }) { null })
        assertEquals("x needs it", playbackAnswer({ "x needs it" }) { error("never run") })
        assertNull(playbackAnswer({ null }) { null })
    }

    @Test fun playingSongsNoneOfWhichAreHereIsAnError() = kotlinx.coroutines.test.runTest {
        var played: Pair<List<Int>, Int>? = null
        val play = { songs: List<Track>, at: Int -> played = songs.map { it.id } to at }
        assertEquals(NO_SONGS, playFromPage(listOf(1, 2), 0, false, { emptyList() }, play))
        assertEquals("None of those songs are in this library", NO_SONGS)  // bridge.js's webAdapter says the same
        assertNull(played)
        // found: from the song asked to start at (the ones not found left out)
        val found = listOf(Track(1, "A", "X", albumId = 1), Track(3, "C", "X", albumId = 1))
        assertNull(playFromPage(listOf(1, 2, 3), 2, false, { found }, play))
        assertEquals(listOf(1, 3) to 1, played)
        // shuffled: the songs in their order, to be played shuffled (the player keeps the order for turning shuffle off)
        assertNull(playFromPage(listOf(1, 2, 3), 2, true, { found }, play))
        assertEquals(listOf(1, 3) to app.shelf.playback.SHUFFLE_ALL, played)
    }

    @Test fun queueingSongsNoneOfWhichAreHereIsAnError() = kotlinx.coroutines.test.runTest {
        var queued: List<Int>? = null
        val queue = { songs: List<Track> -> queued = songs.map { it.id } }
        assertEquals(NO_SONGS, queueFromPage(listOf(1, 2), { emptyList() }, queue))
        assertNull(queued)
        val found = listOf(Track(1, "A", "X", albumId = 1), Track(3, "C", "X", albumId = 1))
        assertNull(queueFromPage(listOf(1, 2, 3), { found }, queue))
        assertEquals(listOf(1, 3), queued)
    }

    @Test fun moreThan500IdsAreRefused() {
        val many = (1..501).joinToString(",", "[", "]")
        assertEquals(refused(1, "bad arguments"), send("play", """{"ids":$many}""", id = 1))
        assertEquals(refused(2, "bad arguments"), send("queue", """{"ids":$many}""", id = 2))
        assertEquals(ok(3), send("queue", """{"ids":${(1..500).joinToString(",", "[", "]")}}""", id = 3))
    }

    @Test fun queueParsesNext() {
        send("queue", """{"ids":[9,10],"next":true}""")
        send("queue", """{"ids":[11]}""")
        assertEquals(listOf("queue [9, 10] true", "queue [11] false"), host.calls)
    }

    @Test fun malformedPlayAndQueueAreRefused() {
        listOf("null", "\"x\"", "[]", "{}", """{"ids":"3"}""", """{"ids":[]}""", """{"ids":["3"]}""", """{"ids":[1.5]}""",
            """{"ids":[-2]}""", """{"ids":[0]}""", """{"ids":[null]}""", """{"ids":[{"id":3}]}""").forEach {
            assertEquals(it, refused(1, "bad arguments"), send("play", it, id = 1)); now += 2000
            assertEquals(it, refused(2, "bad arguments"), send("queue", it, id = 2))
        }
        assertEquals(refused(3, "bad arguments"), send("play", id = 3))  // no args at all
        assertEquals(emptyList<String>(), host.calls)
    }

    @Test fun controlTakesTheFiveNamesAndSeekTakesSeconds() {
        listOf("pause", "resume", "next", "previous").forEach { send("control", """{"name":"$it"}""") }
        send("control", """{"name":"seek","arg":42.5}""")
        assertEquals(listOf("control pause null", "control resume null", "control next null", "control previous null", "control seek 42.5"), host.calls)
    }

    @Test fun otherControlsAndBadSeeksAreRefused() {
        listOf("""{"name":"stop"}""", "{}", """{"name":"seek"}""", """{"name":"seek","arg":-1}""", """{"name":"seek","arg":"30"}""",
            """{"name":3}""").forEach { assertEquals(it, refused(1, "bad arguments"), send("control", it, id = 1)) }
        assertEquals(emptyList<String>(), host.calls)
    }

    @Test fun openTakesAnAlbumPlaylistArtistOrPage() {
        listOf("""{"album":3}""", """{"playlist":7}""", """{"artist":"Kate Bush"}""", """{"page":"other.html"}""", """{"page":"fx/rain.html"}""")
            .forEach { send("open", it) }
        assertEquals(listOf("""open {"album":3}""", """open {"playlist":7}""", """open {"artist":"Kate Bush"}""",
            """open {"page":"other.html"}""", """open {"page":"fx/rain.html"}"""), host.calls)
    }

    @Test fun openRefusesAnythingElse() {
        listOf("3", """{"album":"3"}""", """{"album":-1}""", """{"playlist":2.5}""", """{"artist":""}""", """{"artist":"   "}""",
            """{"page":"../plugin.py"}""", """{"page":"/etc/passwd"}""", """{"page":"https://evil.example/x.html"}""",
            """{"page":"//evil.example/x.html"}""", """{"page":"a\\b.html"}""", """{"user":1}""", """{"page":"javascript:alert(1)"}""")
            .forEach { assertEquals(it, refused(1, "bad arguments"), send("open", it, id = 1)) }
        assertEquals(emptyList<String>(), host.calls)
    }

    @Test fun messagesAreTrimmedAndKeptShort() {
        send("message", """{"text":"  Saved  "}""")
        assertEquals(refused(4, "bad arguments"), send("message", """{"text":"   "}""", id = 4))
        send("message", """{"text":"${"x".repeat(900)}"}""")
        assertEquals(listOf("message Saved", "message " + "x".repeat(500)), host.calls)
    }

    @Test fun aSecondOpenLinkWhileOneIsAskedIsRefused() {
        host.linkShowing = true
        assertEquals(refused(1, "failed"), send("openLink", """{"url":"https://example.com"}""", id = 1))
        assertEquals(emptyList<String>(), host.calls)
    }

    @Test fun refreshTakesLikesOrPlaylists() {
        assertEquals(ok(1), send("refresh", """{"what":"likes"}""", id = 1))
        assertEquals(ok(2), send("refresh", """{"what":"playlists"}""", id = 2))
        assertEquals(refused(3, "bad arguments"), send("refresh", """{"what":"songs"}""", id = 3))
        assertEquals(refused(4, "bad arguments"), send("refresh", null, id = 4))
        assertEquals(listOf("refresh likes", "refresh playlists"), host.calls)
    }

    @Test fun panelHeadersNameThePlugin() {
        fun p(name: String, title: String) = app.shelf.data.PluginPanel("x", "", title, "p.html", pluginName = name)
        assertEquals("Flip Side · Credits", panelHeader(p("Flip Side", "Credits")))
        assertEquals("Flip Side", panelHeader(p("Flip Side", "")))
        assertEquals("Flip Side", panelHeader(p("Flip Side", "Flip Side")))
        assertEquals("Credits", panelHeader(p("", "Credits")))
    }

    @Test fun openLinkOnlyTakesWebAddresses() {
        send("openLink", """{"url":"https://example.com/a?b=1"}""")
        send("openLink", """{"url":"http://example.com"}""")
        listOf("", "javascript:alert(1)", "file:///sdcard/x", "intent://scan/#Intent;end", "content://x", "https://", "ftp://x.org")
            .forEach { assertEquals(it, refused(1, "bad arguments"), send("openLink", """{"url":"$it"}""", id = 1)) }
        assertEquals(listOf("openLink https://example.com/a?b=1", "openLink http://example.com"), host.calls)
    }

    @Test fun closeAndResize() {
        assertEquals(ok(1), send("close", id = 1))
        send("resize", """{"px":300.4}""")
        send("resize", """{"px":-5}""")
        assertEquals(refused(2, "bad arguments"), send("resize", """{"px":"300"}""", id = 2))
        assertEquals(listOf("close"), host.calls)
        assertEquals(listOf(300, 0), heights)
    }

    @Test fun nowPlayingAnswersItsValue() {
        assertEquals(ok(7, """{"playing":true}"""), send("nowPlaying", id = 7))
    }

    @Test fun anUnknownCallIsNotInThisShelf() {
        assertEquals(refused(3, "not in this Shelf"), send("deleteEverything", id = 3))
        assertEquals(refused(4, "not in this Shelf"), raw("""{"id":4}"""))
    }

    /** Without JSON, or without an id to answer to, there's no one to reply to: dropped. */
    @Test fun malformedMessagesAreDropped() {
        listOf(null, "", "nope", "[1]", "3", """{"call":"play","args":{"ids":[1]}}""", """{"id":null,"call":"close"}""",
            """{"id":{"x":1},"call":"close"}""").forEach { assertNull(it, raw(it)) }
        assertEquals(emptyList<String>(), host.calls)
    }

    @Test fun aStringIdIsAnsweredAsIs() {
        assertEquals(Json.parseToJsonElement("""{"id":"a1","ok":true,"value":null}"""), raw("""{"id":"a1","call":"close"}"""))
    }

    @Test fun twentyCallsASecondAtMost() {
        repeat(25) { send("message", """{"text":"m$it"}""") }
        assertEquals(20, host.calls.size)
        assertEquals(refused(99, "too many calls"), send("nowPlaying", id = 99))
        now += 1001
        send("message", """{"text":"later"}""")
        assertEquals("message later", host.calls.last())
    }

    @Test fun anActionThatThrowsIsRefusedNotThrown() {
        val b = ShelfHostBridge(object : ShelfHostActions by host {
            override fun nowPlaying(): JsonObject = error("boom")
        }, clock = { now })
        assertEquals(refused(1, "failed"), raw(b, """{"id":1,"call":"nowPlaying"}"""))
    }

    @Test fun eventsGoAsEventAndData() {
        val m = Json.parseToJsonElement(eventMessage("song", buildJsonObject { put("title", "He said \"hi\"") })).jsonObject
        assertEquals("song", m["event"]!!.jsonPrimitive.content)
        assertEquals("He said \"hi\"", m["data"]!!.jsonObject["title"]!!.jsonPrimitive.content)
    }

    @Test fun nowPlayingSnapshot() {
        val t = Track(7, "Hurt", "Johnny Cash", albumId = 3, duration = 218.0)
        val ui = PlayerUi(current = t, playing = true, positionMs = 61_500, context = PlayContext("American IV", "album/3"))
        val j = nowPlayingJson(ui, device = "Kitchen")
        assertEquals(7, j["song"]!!.jsonObject["id"]!!.jsonPrimitive.content.toInt())
        assertEquals("Hurt", j["song"]!!.jsonObject["title"]!!.jsonPrimitive.content)
        assertEquals(JsonPrimitive(true), j["playing"])
        assertEquals(61.5, j["position"]!!.jsonPrimitive.content.toDouble(), 0.001)
        assertEquals(buildJsonObject { put("album", 3) }, j["from"])
        assertEquals("Kitchen", j["device"]!!.jsonPrimitive.content)
        val idle = nowPlayingJson(PlayerUi(), null)
        assertEquals(JsonNull, idle["song"])
        assertEquals(JsonNull, idle["from"])
    }

    @Test fun fromReadsTheRoute() {
        assertEquals(buildJsonObject { put("playlist", 7) }, playingFrom("playlist/7"))
        assertEquals(buildJsonObject { put("artist", "Kate Bush") }, playingFrom("artist/Kate%20Bush"))
        assertNull(playingFrom("home"))
        assertNull(playingFrom("mix/daily"))
        assertNull(playingFrom(null))
    }

    @Test fun songAndStateEvents() {
        val a = Track(1, "A", "X", albumId = 1); val b = Track(2, "B", "X", albumId = 1)
        val playing = PlayerUi(current = a, playing = true, positionMs = 10_000)
        assertEquals(emptyList<String>(), playerEvents(null, playing, 0))
        // time passing while playing is no event
        assertEquals(emptyList<String>(), playerEvents(playing, playing.copy(positionMs = 11_000), 1000))
        assertEquals(listOf("song"), playerEvents(playing, playing.copy(current = b, positionMs = 0), 1000))
        assertEquals(listOf("state"), playerEvents(playing, playing.copy(playing = false, positionMs = 10_200), 200))
        // a seek
        assertEquals(listOf("state"), playerEvents(playing, playing.copy(positionMs = 90_000), 500))
        val paused = playing.copy(playing = false)
        assertEquals(emptyList<String>(), playerEvents(paused, paused, 5000))
    }

    /** In a private session a plugin page sees nothing playing (a page with the network permission
     * could send what you play out). */
    @Test fun aPrivateSessionShowsPagesNothingPlaying() {
        val t = Track(7, "Hurt", "Johnny Cash", albumId = 3, duration = 218.0)
        val ui = PlayerUi(current = t, playing = true, positionMs = 61_500, context = PlayContext("American IV", "album/3"))
        assertEquals(nowPlayingJson(PlayerUi(), null), nowPlayingJson(ui, "Kitchen", private = true))
        assertEquals(JsonNull, nowPlayingJson(ui, "Kitchen", private = true)["song"])
        assertEquals(JsonPrimitive(7), nowPlayingJson(ui, "Kitchen", private = false)["song"]!!.jsonObject["id"])
    }

    /** No song or state events in a private session; switching it on or off is a song event (nothing / what's playing). */
    @Test fun pageEventsInAPrivateSession() {
        val a = Track(1, "A", "X", albumId = 1); val b = Track(2, "B", "X", albumId = 1)
        val playing = PlayerUi(current = a, playing = true, positionMs = 10_000)
        assertEquals(emptyList<String>(), pageEvents(null, playing, 0, wasPrivate = false, private = true))
        assertEquals(emptyList<String>(), pageEvents(playing, playing.copy(current = b, positionMs = 0), 1000, wasPrivate = true, private = true))
        assertEquals(emptyList<String>(), pageEvents(playing, playing.copy(playing = false), 200, wasPrivate = true, private = true))
        assertEquals(listOf("song"), pageEvents(playing, playing, 100, wasPrivate = false, private = true))
        assertEquals(listOf("song"), pageEvents(playing, playing, 100, wasPrivate = true, private = false))
        // outside a private session: as before
        assertEquals(listOf("song"), pageEvents(playing, playing.copy(current = b, positionMs = 0), 1000, wasPrivate = false, private = false))
        assertEquals(emptyList<String>(), pageEvents(playing, playing.copy(positionMs = 11_000), 1000, wasPrivate = false, private = false))
    }

    @Test fun themeCarriesTheColours() {
        val j = themeJson(app.shelf.ui.theme.ShelfColors.Dark)
        assertEquals(JsonPrimitive(true), j["dark"])
        assertEquals("#1a1d24", j["colors"]!!.jsonObject["tray"]!!.jsonPrimitive.content)
        assertEquals("#8199ff", j["colors"]!!.jsonObject["accent"]!!.jsonPrimitive.content)
        assertEquals("#0f1424", j["colors"]!!.jsonObject["accent_ink"]!!.jsonPrimitive.content)
    }

    @Test fun panelWords() {
        assertEquals("Hide on albums", hideLabel("album"))
        assertEquals("Hide on playlists", hideLabel("playlist"))
        assertEquals("Hide on artists", hideLabel("artist"))
        assertEquals("Hide on Now Playing", hideLabel("now_playing"))
    }
}
