package app.shelf.ui.web

import app.shelf.data.Track
import app.shelf.playback.PlayContext
import app.shelf.playback.PlayerUi
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** What the page asked for, through the bridge. */
private class Recorder : ShelfHostActions {
    val calls = mutableListOf<String>()
    override fun play(ids: List<Long>, start: Int, shuffle: Boolean) { calls += "play $ids $start $shuffle" }
    override fun queue(ids: List<Long>, next: Boolean) { calls += "queue $ids $next" }
    override fun control(name: String, arg: Double?) { calls += "control $name $arg" }
    override fun open(target: JsonObject) { calls += "open $target" }
    override fun message(text: String) { calls += "message $text" }
    override fun close() { calls += "close" }
    override fun openLink(url: String) { calls += "openLink $url" }
    override fun nowPlaying(): JsonObject = buildJsonObject { put("playing", true) }
}

class ShelfHostBridgeTest {
    private val host = Recorder()
    private var now = 10_000L
    private var heights = mutableListOf<Int>()
    // Straight through (no main thread in a unit test), on a clock the test moves.
    private val bridge = ShelfHostBridge(host, onResize = { heights += it }, clock = { now }, post = { it() })

    @Test fun playParsesIdsStartAndShuffle() {
        bridge.play("""{"ids":[3,4,5],"start":1,"shuffle":true}""")
        assertEquals(listOf("play [3, 4, 5] 1 true"), host.calls)
    }

    @Test fun playDefaultsToTheFirstSongInOrder() {
        bridge.play("""{"ids":[7]}""")
        assertEquals(listOf("play [7] 0 false"), host.calls)
    }

    @Test fun aStartOutsideTheListStartsAtTheTop() {
        bridge.play("""{"ids":[7,8],"start":9}""")
        assertEquals(listOf("play [7, 8] 0 false"), host.calls)
    }

    @Test fun playIsAtMostOncePerSecond() {
        bridge.play("""{"ids":[1]}""")
        now += 400
        bridge.play("""{"ids":[2]}""")
        now += 700
        bridge.play("""{"ids":[3]}""")
        assertEquals(listOf("play [1] 0 false", "play [3] 0 false"), host.calls)
    }

    @Test fun queueParsesNext() {
        bridge.queue("""{"ids":[9,10],"next":true}""")
        bridge.queue("""{"ids":[11]}""")
        assertEquals(listOf("queue [9, 10] true", "queue [11] false"), host.calls)
    }

    @Test fun malformedPlayAndQueueAreIgnored() {
        listOf(null, "", "nope", "[]", "{}", """{"ids":"3"}""", """{"ids":[]}""", """{"ids":["3"]}""", """{"ids":[1.5]}""",
            """{"ids":[-2]}""", """{"ids":[0]}""", """{"ids":[null]}""", """{"ids":[{"id":3}]}""").forEach {
            bridge.play(it); now += 2000
            bridge.queue(it)
        }
        assertTrue(host.calls.toString(), host.calls.isEmpty())
    }

    @Test fun controlTakesTheFiveNamesAndSeekTakesSeconds() {
        bridge.control("pause")
        bridge.control("resume")
        bridge.control("next")
        bridge.control("previous")
        bridge.control("seek", 42.5)
        assertEquals(listOf("control pause null", "control resume null", "control next null", "control previous null", "control seek 42.5"), host.calls)
    }

    @Test fun otherControlsAndBadSeeksAreIgnored() {
        bridge.control("stop")
        bridge.control(null)
        bridge.control("seek", Double.NaN)
        bridge.control("seek", -1.0)
        bridge.control("seek", Double.POSITIVE_INFINITY)
        assertTrue(host.calls.toString(), host.calls.isEmpty())
    }

    @Test fun openTakesAnAlbumPlaylistArtistOrPage() {
        bridge.open("""{"album":3}""")
        bridge.open("""{"playlist":7}""")
        bridge.open("""{"artist":"Kate Bush"}""")
        bridge.open("""{"page":"other.html"}""")
        bridge.open("""{"page":"fx/rain.html"}""")
        assertEquals(listOf("""open {"album":3}""", """open {"playlist":7}""", """open {"artist":"Kate Bush"}""",
            """open {"page":"other.html"}""", """open {"page":"fx/rain.html"}"""), host.calls)
    }

    @Test fun openIgnoresAnythingElse() {
        listOf(null, "", "3", """{"album":"3"}""", """{"album":-1}""", """{"playlist":2.5}""", """{"artist":""}""", """{"artist":"   "}""",
            """{"page":"../plugin.py"}""", """{"page":"/etc/passwd"}""", """{"page":"https://evil.example/x.html"}""",
            """{"page":"//evil.example/x.html"}""", """{"page":"a\\b.html"}""", """{"user":1}""", """{"page":"javascript:alert(1)"}""")
            .forEach { bridge.open(it) }
        assertTrue(host.calls.toString(), host.calls.isEmpty())
    }

    @Test fun messagesAreTrimmedAndKeptShort() {
        bridge.message("  Saved  ")
        bridge.message("   ")
        bridge.message(null)
        bridge.message("x".repeat(900))
        assertEquals(listOf("message Saved", "message " + "x".repeat(500)), host.calls)
    }

    @Test fun openLinkOnlyTakesWebAddresses() {
        bridge.openLink("https://example.com/a?b=1")
        bridge.openLink("http://example.com")
        listOf(null, "", "javascript:alert(1)", "file:///sdcard/x", "intent://scan/#Intent;end", "content://x", "https://", "ftp://x.org")
            .forEach { bridge.openLink(it) }
        assertEquals(listOf("openLink https://example.com/a?b=1", "openLink http://example.com"), host.calls)
    }

    @Test fun closeAndResize() {
        bridge.close()
        bridge.resize(300.4)
        bridge.resize(-5.0)
        bridge.resize(Double.NaN)
        assertEquals(listOf("close"), host.calls)
        assertEquals(listOf(300, 0), heights)
    }

    @Test fun nowPlayingAnswersJson() {
        assertEquals("""{"playing":true}""", bridge.nowPlaying())
    }

    @Test fun twentyCallsASecondAtMost() {
        repeat(25) { bridge.message("m$it") }
        assertEquals(20, host.calls.size)
        now += 1001
        bridge.message("later")
        assertEquals("message later", host.calls.last())
    }

    @Test fun anActionThatThrowsDoesNotReachThePage() {
        val b = ShelfHostBridge(object : ShelfHostActions by host {
            override fun nowPlaying(): JsonObject = error("boom")
            override fun message(text: String) = error("boom")
        }, clock = { now }, post = { it() })
        assertEquals("{}", b.nowPlaying())
        b.message("hi") // no exception
    }

    @Test fun emitJsEscapesQuotes() {
        val js = emitJs("song", buildJsonObject { put("title", "He said \"hi\"</script> ") })
        assertTrue(js, js.startsWith("window.shelfHost&&shelfHost.emit(\"song\","))
        assertTrue(js, js.contains("""He said \"hi\""""))
        assertFalse(js, js.contains(" "))
        assertTrue(js, js.contains("\\u2028"))
        // The event name can't break out of its string either.
        assertTrue(emitJs("a\"b", JsonObject(emptyMap())).contains("\"a\\\"b\""))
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
        assertEquals("null", idle["song"].toString())
        assertEquals("null", idle["from"].toString())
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
