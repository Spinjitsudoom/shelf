package app.shelf.data

import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test

class ShelfApiTest {
    private val server = MockWebServer()
    private var token: String? = null
    private lateinit var api: ShelfApi

    @Before fun setUp() {
        server.start(java.net.InetAddress.getByName("127.0.0.1"), 0)
        api = ShelfApi(server.url("/"), { token }, OkHttpClient())
    }

    @After fun tearDown() = server.close()

    private fun json(body: String, code: Int = 200) =
        server.enqueue(MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").body(body).build())

    private fun fixture(name: String) = javaClass.classLoader!!.getResource("fixtures/$name")!!.readText()

    @Test fun pingReturnsVersion() = runTest {
        json("""{"app":"shelf","version":"0.6.0"}""")
        assertEquals("0.6.0", api.ping())
    }

    @Test fun pingRejectsNonShelf() = runTest {
        json("""{"app":"something-else"}""")
        try { api.ping(); fail("should throw") } catch (e: ShelfError.NotShelf) { }
    }

    @Test fun loginSendsJsonAndStoresToken() = runTest {
        json("""{"ok":true,"user":{"id":2,"username":"Listener","admin":true},"token":"tok123"}""")
        val (tok, user) = api.login("Listener", "pw")
        assertEquals("tok123", tok)
        assertEquals("Listener", user.username)
        val req = server.takeRequest()
        assertEquals("/api/login", req.url.encodedPath)
        val body = Json.parseToJsonElement(req.body!!.utf8()).jsonObject
        assertEquals("Listener", body["username"]!!.jsonPrimitive.content)
        assertEquals("pw", body["password"]!!.jsonPrimitive.content)
    }

    @Test fun requestsCarryBearerToken() = runTest {
        token = "abc"
        json(fixture("home.json"))
        api.home()
        assertEquals("Bearer abc", server.takeRequest().headers["Authorization"])
    }

    @Test fun unauthorizedIsSignedOut() = runTest {
        json("""{"detail":"Not signed in"}""", 401)
        try { api.home(); fail("should throw") } catch (e: ShelfError.SignedOut) { }
    }

    @Test fun serverErrorCarriesDetail() = runTest {
        json("""{"detail":"Too many tries. Try again in 15 minutes."}""", 429)
        try { api.login("a", "b"); fail("should throw") } catch (e: ShelfError.Server) {
            assertEquals(429, e.code)
            assertEquals("Too many tries. Try again in 15 minutes.", e.message)
        }
    }

    @Test fun networkFailureIsOffline() = runTest {
        server.close()
        try { api.home(); fail("should throw") } catch (e: ShelfError.Offline) { }
    }

    @Test fun parsesFixtures() = runTest {
        json(fixture("session.json")); assertTrue(api.session().signedIn)
        json(fixture("home.json")); assertTrue(api.home().added.isNotEmpty())
        json(fixture("albums.json")); assertTrue(api.albums().isNotEmpty())
        json(fixture("album.json")); val album = api.album(1); assertTrue(album.tracks.isNotEmpty()); assertEquals(album.trackCount, album.tracks.size)
        json(fixture("artist.json")); assertEquals("Black Sabbath", api.artist("Black Sabbath").name)
        json(fixture("artists.json")); assertTrue(api.artists().isNotEmpty())
        json(fixture("playlists.json")); assertTrue(api.playlists().isNotEmpty())
        json(fixture("playlist.json")); api.playlist(1)
        json(fixture("mixes.json")); val mixes = api.mixes(); assertTrue(mixes.isNotEmpty())
        json(fixture("mix.json")); assertTrue(api.mix(mixes[0].key).tracks.isNotEmpty())
        json(fixture("likes.json")); api.likes()
    }

    @Test fun artistNameIsEncoded() = runTest {
        json(fixture("artist.json"))
        api.artist("Aerosmith & Yungblud")
        assertEquals("Aerosmith & Yungblud", server.takeRequest().url.queryParameter("name"))
    }

    @Test fun coverUrlNullWithoutVersion() {
        assertNull(api.coverUrl(5, null, 320))
        assertEquals(server.url("/api/albums/5/cover?size=320&v=abc").toString(), api.coverUrl(5, "abc", 320))
    }

    @Test fun streamUrlCarriesQuality() {
        assertEquals(server.url("/api/tracks/7/stream?q=high").toString(), api.streamUrl(7, "high"))
    }

    @Test fun normalizeServerCases() {
        assertEquals("http://192.168.1.20:4533", normalizeServer("192.168.1.20:4533"))
        assertEquals("https://x.ts.net", normalizeServer("https://x.ts.net/"))
        assertEquals("http://shelf.home/music", normalizeServer(" shelf.home/music/index.html "))
        assertNull(normalizeServer("ftp://x"))
        assertNull(normalizeServer(""))
        assertNull(normalizeServer("http://"))
    }

    private fun summary(id: Int, name: String) = """{"id":$id,"name":"$name","trackCount":0,"duration":0,"covers":[],"canEdit":true}"""

    @Test fun createPlaylistSendsName() = runTest {
        json(summary(7, "Road trip"))
        assertEquals(7, api.createPlaylist("Road trip").id)
        val req = server.takeRequest()
        assertEquals("POST", req.method); assertEquals("/api/playlists", req.url.encodedPath)
        assertEquals("Road trip", Json.parseToJsonElement(req.body!!.utf8()).jsonObject["name"]!!.jsonPrimitive.content)
    }

    @Test fun addToPlaylistSendsTrackIds() = runTest {
        json(summary(7, "Road trip"))
        api.addToPlaylist(7, listOf(3, 4))
        val req = server.takeRequest()
        assertEquals("/api/playlists/7/tracks", req.url.encodedPath)
        assertEquals("[3,4]", Json.parseToJsonElement(req.body!!.utf8()).jsonObject["trackIds"].toString())
    }

    @Test fun reorderSendsEntryIdsInNewOrder() = runTest {
        assertEquals(listOf(20, 10, 30), moveItem(listOf(10, 20, 30), from = 1, to = 0))
        assertEquals(listOf(20, 30, 10), moveItem(listOf(10, 20, 30), from = 0, to = 2))
        json("""{"ok":true}""")
        api.reorderPlaylist(7, listOf(20, 10, 30))
        val req = server.takeRequest()
        assertEquals("PUT", req.method); assertEquals("/api/playlists/7/order", req.url.encodedPath)
        assertEquals("[20,10,30]", Json.parseToJsonElement(req.body!!.utf8()).jsonObject["entryIds"].toString())
    }

    @Test fun removeAndDeleteUseDelete() = runTest {
        json("""{"ok":true}"""); api.removeFromPlaylist(7, 99)
        server.takeRequest().let { assertEquals("DELETE", it.method); assertEquals("/api/playlists/7/tracks/99", it.url.encodedPath) }
        json("""{"ok":true}"""); api.deletePlaylist(7)
        server.takeRequest().let { assertEquals("DELETE", it.method); assertEquals("/api/playlists/7", it.url.encodedPath) }
    }

    @Test fun radioByTrackAndArtist() = runTest {
        json(fixture("mix.json")); api.radio(track = 12)
        assertEquals("12", server.takeRequest().url.queryParameter("track"))
        json(fixture("mix.json")); api.radio(artist = "Black Sabbath")
        assertEquals("Black Sabbath", server.takeRequest().url.queryParameter("artist"))
    }

    @Test fun playlistTracksCarryEntryIds() = runTest {
        json("""{"id":1,"name":"P","tracks":[{"id":5,"title":"T","artist":"A","albumId":2,"entryId":44}]}""")
        assertEquals(44, api.playlist(1).tracks.first().entryId)
    }

    @Test fun lyricsParseEveryKind() = runTest {
        json("""{"kind":"synced","lines":[{"t":1.5,"text":"Hello"}],"source":"file"}""")
        json("""{"kind":"plain","text":"Words","source":"lrclib"}""")
        json("""{"kind":"none","source":null,"searchedOnline":true}""")
        val synced = api.lyrics(7)
        assertEquals("/api/tracks/7/lyrics", server.takeRequest().url.encodedPath)
        assertEquals(listOf(LyricLine(1.5, "Hello")), synced.lines)
        assertEquals("Words", api.lyrics(7).text)
        assertEquals("none", api.lyrics(7).kind)
    }

    @Test fun videoParses() = runTest {
        json("""{"found":true,"videoId":"abc123XYZ_-","title":"Dream On (Official Video)","channel":"Aerosmith"}""")
        json("""{"found":false}""")
        val v = api.video(7)
        assertEquals("/api/tracks/7/video", server.takeRequest().url.encodedPath)
        assertEquals("abc123XYZ_-", v.videoId)
        assertTrue(v.found)
        assertEquals(false, api.video(8).found)
    }

    @Test fun peopleAndBlend() = runTest {
        json("""[{"id":2,"username":"Sam","canBlend":true},{"id":3,"username":"Kit","canBlend":false}]""")
        json("""{"key":"blend-2","kind":"blend","name":"Listener + Sam","with":"Sam","description":"A Blend of your tastes. You’re a 72% taste match",
            "match":72,"color":"#d6336c","tracks":[{"id":5,"title":"A","artist":"B","albumId":1,"blendFor":"both"}],"covers":[],"trackCount":1}""")
        json("""[{"user":{"id":2,"username":"Sam"},"now":{"track":{"id":5,"title":"A","artist":"B","albumId":1},"playing":true,"context":{"label":"Rock","href":"#/mix/x"},"device":"Desk"},
            "last":null,"sort":1}]""")
        assertEquals(listOf("Sam" to true, "Kit" to false), api.people().map { it.username to it.canBlend })
        val b = api.blend(2)
        assertEquals("/api/blend/2", server.takeRequest().let { server.takeRequest() }.url.encodedPath)
        assertEquals("Listener + Sam", b.name); assertEquals(listOf(5), b.tracks.map { it.id })
        val a = api.activity().single()
        assertEquals("Sam", a.user.username); assertEquals("Desk", a.now!!.device); assertTrue(a.now!!.playing)
    }

    @Test fun privateBlendSaysSo() = runTest {
        json("""{"detail":"Kit keeps their listening to themselves"}""", code = 403)
        try { api.blend(3); fail("expected an error") } catch (e: ShelfError.Server) {
            assertEquals(403, e.code); assertEquals("Kit keeps their listening to themselves", e.message)
        }
    }

    @Test fun makePlaylistSendsPrompt() = runTest {
        json("""{"name":"Metal, high energy","understood":["Heavy Metal","high energy"],"trackIds":[4,8,15]}""")
        val made = api.makePlaylist("metal, high energy")
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/api/playlists/make", req.url.encodedPath)
        assertEquals("""{"prompt":"metal, high energy","size":30}""", req.body!!.utf8())
        assertEquals(MadePlaylist("Metal, high energy", listOf("Heavy Metal", "high energy"), listOf(4, 8, 15)), made)

        json("""{"name":"Mix","id":3,"trackCount":3}""")
        api.createPlaylist("Mix", listOf(4, 8, 15), description = "Made by Shelf: Heavy Metal.")
        assertEquals("""{"name":"Mix","trackIds":[4,8,15],"description":"Made by Shelf: Heavy Metal."}""", server.takeRequest().body!!.utf8())
    }

    @Test fun statsParse() = runTest {
        json("""{"period":"year","plays":3,"minutes":12,"songs":2,"artists":1,
            "topArtists":[{"name":"Band","plays":3,"minutes":12}],
            "topSongs":[{"id":4,"title":"Closer","artist":"Band","albumId":5,"duration":200,"plays":2}],
            "topAlbums":[{"id":5,"title":"First","artist":"Band","plays":3}],
            "topGenres":[{"name":"heavy metal","plays":3}],"hours":[0,0,0,0,0,0,0,0,0,0,0,0,3,0,0,0,0,0,0,0,0,0,0,0],
            "weekdays":[3,0,0,0,0,0,0],"busiestDay":{"date":"2026-11-10","plays":3},"currentStreak":1,"longestStreak":1,
            "newArtists":["Band"],"onThisDay":[],"years":[2026]}""")
        val s = api.stats("year", tzMinutes = 60)
        server.takeRequest().url.let { assertEquals("/api/stats?period=year&tz=60", it.encodedPath + "?" + it.encodedQuery) }
        assertEquals(2, s.topSongs.single().plays)
        assertEquals(3, s.topAlbums.single().plays)
        assertEquals(BusiestDay("2026-11-10", 3), s.busiestDay)
        assertEquals(listOf(2026), s.years)
    }

    @Test fun partyCalls() = runTest {
        json("""[{"host":{"id":1,"username":"admin"},"people":2,"joined":true,"mine":false}]""")
        assertEquals(PartySummary(ActivityUser(1, "admin"), people = 2, joined = true), api.parties().single())
        json("""{"host":{"id":1,"username":"admin"},"isHost":false,"joined":true,"members":["admin","sam"],
            "nowPlaying":{"id":4,"title":"Closer","artist":"Band","albumId":5},"playing":true,
            "upNext":[{"id":6,"title":"Late","artist":"Band","albumId":5}],"votes":1,"needed":2,"youVoted":true}""")
        server.takeRequest()
        val st = api.party(1)
        assertEquals("/api/party/1", server.takeRequest().url.encodedPath)
        assertEquals("Closer", st.nowPlaying?.title); assertEquals(listOf("admin", "sam"), st.members); assertEquals(2, st.needed)
        json("""{"added":1,"at":1}""")
        api.partyAdd(1, listOf(6))
        server.takeRequest().let { assertEquals("/api/party/1/add", it.url.encodedPath); assertEquals("""{"trackIds":[6]}""", it.body!!.utf8()) }
        json("""{"skipped":false,"votes":1,"needed":2}""")
        assertEquals(SkipVote(false, 1, 2), api.partySkip(1))
    }

    @Test fun playlistMixSwitch() = runTest {
        json("""{}""")
        api.setPlaylistMix(9, true)
        val req = server.takeRequest()
        assertEquals("PATCH", req.method)
        assertEquals("/api/playlists/9", req.url.encodedPath)
        assertEquals("""{"mix":true}""", req.body!!.utf8())
    }

    @Test fun setTransitionSendsBody() = runTest {
        json("""{"ok":true,"transition":{"preset":"swap","bars":4.0}}""")
        api.setTransition(9, 55, app.shelf.playback.TransitionChoice("swap", bars = 4.0))
        val req = server.takeRequest()
        assertEquals("PUT", req.method)
        assertEquals("/api/playlists/9/tracks/55/transition", req.url.encodedPath)
        assertEquals("""{"style":"swap","bars":4.0}""", req.body!!.utf8())
    }

    @Test fun searchReadsPlaylistsAndPeople() = runTest {
        json("""{"artists":[{"name":"Arctic Monkeys","albums":1,"coverAlbumId":2,"cover":"1ef39922f8"}],"albums":[],"tracks":[],
            "podcasts":[],"episodes":[],
            "playlists":[{"id":1,"name":"Monkey business","description":null,"trackCount":12,"duration":2800.5,
              "covers":[{"albumId":2,"cover":"1ef39922f8"}],"createdAt":1.0,"updatedAt":2.0,"mix":false,"smart":null,"rulesText":null,
              "shared":1,"mine":false,"canEdit":false,"owner":{"id":2,"username":"Etienne"},"following":false,"followers":0}],
            "people":[{"id":2,"username":"Etienne","playlists":1}]}""")
        val r = api.search("monk")
        assertEquals(2, r.artists.single().coverAlbumId)
        val p = r.playlists.single()
        assertEquals("Etienne", p.owner?.username)
        assertEquals(false, p.mine)
        assertEquals(1, p.shared)
        assertEquals(SearchPerson(2, "Etienne", 1), r.people.single())
        assertEquals(false, r.isEmpty)
    }

    @Test fun oldServerSearchStillReads() = runTest {
        json("""{"artists":[],"albums":[],"tracks":[]}""")
        val r = api.search("x")
        assertTrue(r.playlists.isEmpty() && r.people.isEmpty() && r.isEmpty)
    }

    @Test fun profileParses() = runTest {
        json("""{"id":2,"username":"Etienne","isMe":false,"sharesListening":true,"canBlend":true,
            "playlists":[{"id":1,"name":"Monkey business","trackCount":12,"covers":[],"shared":1,"mine":false,"owner":{"id":2,"username":"Etienne"}}],
            "topArtists":[{"name":"3 Doors Down","plays":4,"coverAlbumId":1,"cover":"aa"}],
            "topTracks":[{"id":7,"title":"Pages","artist":"3 Doors Down","album":"3 Doors Down","albumId":1,"duration":227.0,"plays":2}]}""")
        val p = api.profile(2)
        assertEquals("/api/profile/2", server.takeRequest().target)
        assertEquals("Etienne", p.username)
        assertTrue(p.canBlend && p.sharesListening && !p.isMe)
        assertEquals("Monkey business", p.playlists.single().name)
        assertEquals("3 Doors Down", p.topArtists.single().name)
        assertEquals(2, p.topTracks.single().plays)
    }

    /** An offline listen goes with when it happened. */
    @Test fun playedSendsItsTime() = runTest {
        json("""{"ok":true}""")
        api.played(7, 1700000000.5)
        assertEquals("/api/tracks/7/played?at=1700000000.500", server.takeRequest().target)
        json("""{"ok":true}""")
        api.played(8)
        assertEquals("/api/tracks/8/played", server.takeRequest().target)
    }

    // ---------- plugins (stage 2) ----------

    @Test fun homeReadsPluginRows() = runTest {
        json("""{"rows":[{"key":"plugin:sotd:Song of the day","kind":"plugin","plugin":"sotd","title":"Song of the day","subtitle":"Something new",
            "songs":[{"id":7,"title":"Hurt","artist":"Johnny Cash","albumId":3}]},
          {"key":"plugin:x:Cards","kind":"plugin","plugin":"x","title":"Cards","subtitle":null,
            "cards":[{"title":"Go","subtitle":"there","image":null,"link":{"album":3}},{"title":"Play","subtitle":"","image":"https://i/x.jpg","link":{"song":7},
              "song":{"id":7,"title":"Hurt","artist":"Johnny Cash","albumId":3}}]}]}""")
        val rows = api.home().rows
        assert(rows[0].kind == "plugin" && rows[0].songs.single().title == "Hurt" && rows[0].subtitle == "Something new")
        val cards = rows[1].cards
        assertEquals(3, cards[0].link?.get("album")?.content?.toInt())
        assertEquals("Hurt", cards[1].song?.title)
    }

    @Test fun pluginsSettingsActionsThemes() = runTest {
        json("""[{"id":"discord","name":"Discord","version":"1.0.0","author":"a","summary":"Posts.","whatItUses":"Songs.","homepage":"",
            "personal":true,"error":null,"on":true,"serverOn":true,
            "settings":[{"key":"url","label":"Webhook","type":"secret","default":null,"help":"","choices":[],"unit":"","min":null,"max":null},
                        {"key":"days","label":"Days","type":"number","default":30,"help":"","choices":[],"unit":"days","min":1,"max":365}],
            "values":{"url":"","days":30},"set":{"url":true},"pages":["index.html"]}]""")
        val p = api.plugins().single()
        assertEquals(listOf("secret", "number"), p.settings.map { it.type })
        assertEquals(true, p.set["url"])
        json("""[{"plugin":"discord","action":"share","label":"Share to Discord"}]""")
        assertEquals("Share to Discord", api.pluginActions("song").single().label)
        server.takeRequest() // the plugins list
        assertEquals("/api/plugin-actions?on=song", server.takeRequest().target)
        json("""{"message":"Shared","songs":[{"id":7,"title":"Hurt","artist":"Johnny Cash","albumId":3}]}""")
        val r = api.runPluginAction("discord", "share", "song", id = 7)
        assertEquals("Shared", r.message)
        assertEquals(7, r.songs.single().id)
        json("""[{"plugin":"midnight","name":"Midnight","dark":{"tray":"#0b0d14"},"light":{},"css":null}]""")
        assertEquals("#0b0d14", api.pluginThemes().single().dark["tray"])
    }

    @Test fun pluginOverlayAnswers() = runTest {
        json("""{"overlay":"overlay.html","open":{"playlist":4},"page":"index.html"}""")
        val r = api.runPluginAction("flip-side", "play_playlist", "playlist", id = 4)
        assertEquals("overlay.html", r.overlay)
        assertEquals(4, r.open?.playlist)
        assertEquals(null, r.open?.album)
        assertEquals("index.html", r.page)
        json("""{"message":"Hi"}""")  // a server from before toolkit 1.1
        val old = api.runPluginAction("p", "a", "song", id = 1)
        assertEquals(null, old.overlay)
        assertEquals(null, old.open)
    }

    @Test fun pluginScreens() = runTest {
        json("""{"on":["playlist"]}""")
        assertEquals(listOf("playlist"), api.pluginScreens())
        json("""{"plugin":"flip-side","overlay":"overlay.html"}""")
        val r = api.pluginScreenOpened("playlist", id = 3)
        assertEquals("flip-side", r.plugin)
        assertEquals("overlay.html", r.overlay)
        server.takeRequest()
        val sent = server.takeRequest()
        assertEquals("/api/plugin-screens/playlist", sent.target)
        assertEquals("""{"id":3}""", sent.body!!.utf8())
        json("{}")
        assertEquals(null, api.pluginScreenOpened("artist", name = "Kate Bush").overlay)
        json("""{"detail":"Not Found"}""", 404)  // a server from before toolkit 1.3
        assertEquals(emptyList<String>(), api.pluginScreens())
    }

    @Test fun oldServersHaveNoPlugins() = runTest {
        repeat(3) { json("""{"detail":"Not Found"}""", 404) }
        assertEquals(emptyList<PluginInfo>(), api.plugins())
        assertEquals(emptyList<PluginAction>(), api.pluginActions("song"))
        assertEquals(emptyList<PluginTheme>(), api.pluginThemes())
    }

    /** A plugin's route can answer a bare list of songs, an object, or something else entirely: none of them crash. */
    @Test fun pluginRouteAnswersOfAnyShape() = runTest {
        json("""[{"id":7,"title":"Hurt","artist":"Johnny Cash","albumId":3}]""")
        assertEquals(7, api.pluginRoute("p", "go").songs.single().id)
        json("""{"message":"Hi","songs":[7,8]}""")
        assertEquals("Hi", api.pluginRoute("p", "go").message)
        json("""{"songs":[{"id":9,"title":"Snuff","artist":"Slipknot","albumId":4}]}""")
        assertEquals(9, api.pluginRoute("p", "go").songs.single().id)
        json(""""just text"""")
        assertEquals(PluginActionResult(), api.pluginRoute("p", "go"))
    }

    /** An answer that doesn't fit is an error the screens already handle, not a crash. */
    @Test fun nonsenseAnswersAreShelfErrors() = runTest {
        json("""{"message":["not","text"]}""")
        try { api.runPluginAction("p", "a", "song", id = 1); throw AssertionError("no error") }
        catch (e: ShelfError.Server) { assertEquals("The server’s answer didn’t make sense", e.message) }
    }

    @Test fun serverRelativeAddresses() {
        assert(api.address("/plugins/x/art.png").endsWith("/plugins/x/art.png"))
        assert(api.address("plugins/x/art.png") == api.address("/plugins/x/art.png"))
    }

    @Test fun setMyPluginNeedsApproval() = runTest {
        json("""{"detail":{"needs":[{"name":"network","text":"Talk to services on the internet."}],"plugin":"p","name":"P"}}""", 409)
        try { api.setMyPlugin("p", on = true); fail("should throw") }
        catch (e: ShelfError.PluginNeedsApproval) {
            assertEquals(listOf(PluginPermission("network", "Talk to services on the internet.")), e.needs)
        }
    }

    @Test fun setMyPluginSendsApprove() = runTest {
        json("""{"id":"p","name":"P","on":true}""")
        api.setMyPlugin("p", on = true, approve = listOf("network"))
        val body = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
        assertEquals("network", body["approve"]!!.jsonArray[0].jsonPrimitive.content)
    }

    @Test fun pluginInfoParsesOldAndNewServers() {
        val j = Json { ignoreUnknownKeys = true }
        val old = j.decodeFromString(PluginInfo.serializer(), """{"id":"p","name":"P"}""")
        assertEquals(emptyList<PluginPermission>(), old.wants); assertEquals(false, old.legacy)
        val new = j.decodeFromString(PluginInfo.serializer(), """{"id":"p","name":"P","legacy":true,"permissions":[{"name":"a","text":"b"}],"wants":[{"name":"a","text":"b"}]}""")
        assertEquals(true, new.legacy); assertEquals(1, new.permissions.size); assertEquals("a", new.wants[0].name)
    }

    // ---------- sealed pages: panels, sidebar entries (toolkit 1.4) ----------

    @Test fun pluginPanelsAnswer() = runTest {
        json("""{"plugin":"flip-side","overlay":"overlay.html","panels":[{"plugin":"liner","name":"album","title":"Liner notes",
            "page":"notes.html","src":"/plugins/liner/~sig/notes.html"}]}""")
        val r = api.pluginScreenOpened("album", id = 3)
        assertEquals("overlay.html", r.overlay)
        assertEquals(PluginPanel("liner", "album", "Liner notes", "notes.html", "/plugins/liner/~sig/notes.html"), r.panels.single())
        // Now Playing needs no body
        json("""{"panels":[]}""")
        assertEquals(emptyList<PluginPanel>(), api.pluginScreenOpened("now_playing").panels)
        server.takeRequest()
        val sent = server.takeRequest()
        assertEquals("/api/plugin-screens/now_playing", sent.target)
        assertEquals("{}", sent.body!!.utf8())
        // an older server's answer has no panels
        json("""{"plugin":"flip-side","overlay":"overlay.html"}""")
        assertEquals(emptyList<PluginPanel>(), api.pluginScreenOpened("playlist", id = 1).panels)
        // a panel missing its title still reads
        json("""{"panels":[{"plugin":"p","page":"a.html"}]}""")
        assertEquals("a.html", api.pluginScreenOpened("artist", name = "X").panels.single().page)
    }

    @Test fun pluginSidebar() = runTest {
        json("""[{"plugin":"flip-side","name":"Flip Side","title":"Flip Side","page":"index.html"}]""")
        assertEquals(listOf(PluginSidebarEntry("flip-side", "Flip Side", "Flip Side", "index.html")), api.pluginSidebar())
        assertEquals("/api/plugin-sidebar", server.takeRequest().target)
        json("""{"detail":"Not Found"}""", 404)  // a server from before toolkit 1.4
        assertEquals(emptyList<PluginSidebarEntry>(), api.pluginSidebar())
    }

    @Test fun hiddenPanels() = runTest {
        json("""[{"plugin":"liner","kind":"album"},{"plugin":"liner","kind":"now_playing"}]""")
        assertEquals(listOf(HiddenPanel("liner", "album"), HiddenPanel("liner", "now_playing")), api.hiddenPanels())
        assertEquals("/api/plugin-panels/hidden", server.takeRequest().target)
        json("""{"ok":true}""")
        api.hidePanel("liner", "album", true)
        val put = server.takeRequest()
        assertEquals("PUT", put.method)
        assertEquals("/api/plugin-panels/hidden", put.target)
        assertEquals(Json.parseToJsonElement("""{"plugin":"liner","kind":"album","hidden":true}"""), Json.parseToJsonElement(put.body!!.utf8()))
        json("""{"detail":"Not Found"}""", 404)
        assertEquals(emptyList<HiddenPanel>(), api.hiddenPanels())
    }

    @Test fun pluginFrameInfo() = runTest {
        json("""{"src":"/plugins/p/~s/index.html","permissions":["playback","overlay"],"missing":[{"name":"history","text":"See"}],
            "name":"P","toolkit":"1.4","coverSig":"x"}""")
        val f = api.pluginFrame("p", "fx/a b.html")
        assertEquals(listOf("playback", "overlay"), f.permissions)
        assertEquals("history", f.missing.single().name)
        assertEquals("/api/plugin-frames/p?page=fx%2Fa%20b.html", server.takeRequest().target)
    }

    /** A page plays songs by id: each is found, in the order asked, and ones the server doesn't know are left out. */
    @Test fun songsById() = runTest {
        // the server answers in the order asked, leaving out ids it doesn't know (here: 404)
        val asked = mutableListOf<String>()
        server.dispatcher = object : mockwebserver3.Dispatcher() {
            override fun dispatch(request: mockwebserver3.RecordedRequest): MockResponse {
                asked += request.target
                val ids = request.url.queryParameter("ids")!!.split(",").map { it.toInt() }.filter { it != 404 }
                return MockResponse.Builder().addHeader("Content-Type", "application/json").body(
                    ids.joinToString(",", "[", "]") { """{"id":$it,"title":"T$it","artist":"A","albumId":1}""" }).build()
            }
        }
        val got = api.songs(listOf(5, 404, 3, 5))
        assertEquals(listOf(5, 3, 5), got.map { it.id })
        assertEquals("T3", got[1].title)
        assertEquals(listOf("/api/tracks?ids=5%2C404%2C3"), asked)
    }

    /** Long lists go a few hundred at a time, each address within the server's 4000 characters. */
    @Test fun songsByIdInChunks() = runTest {
        val asked = mutableListOf<List<Int>>()
        server.dispatcher = object : mockwebserver3.Dispatcher() {
            override fun dispatch(request: mockwebserver3.RecordedRequest): MockResponse {
                val ids = request.url.queryParameter("ids")!!.split(",").map { it.toInt() }
                asked += ids
                return MockResponse.Builder().addHeader("Content-Type", "application/json").body(
                    ids.joinToString(",", "[", "]") { """{"id":$it,"title":"T$it","artist":"A","albumId":1}""" }).build()
            }
        }
        val ids = (1..900).toList()
        assertEquals(ids, api.songs(ids).map { it.id })
        assertEquals(listOf(400, 400, 100), asked.map { it.size })
        // ten-digit ids: the characters, not the count, set the size
        val big = (1..400).map { 1_000_000_000 + it }
        assertTrue(idChunks(big).all { c -> c.joinToString(",").length <= 3900 })
        assertEquals(big, idChunks(big).flatten())
        assertEquals(2, idChunks(big).size)
    }

    /** A private session's listens and skips carry the flag. */
    @Test fun privatePlaysAndSkipsSayPrivate() = runTest {
        json("""{"ok":true}""")
        api.played(7, private = true)
        assertEquals("/api/tracks/7/played?private=1", server.takeRequest().target)
        json("""{"ok":true}""")
        api.played(7, 1700000000.5, private = true)
        assertEquals("/api/tracks/7/played?at=1700000000.500&private=1", server.takeRequest().target)
        json("""{"ok":true}""")
        api.skipped(7, private = true)
        assertEquals("/api/tracks/7/skipped?private=1", server.takeRequest().target)
    }

    /** A server that says so keeps private plays private; asked once per server. */
    @Test fun serverSaysItTakesPrivatePlays() = runTest {
        json("""{"signedIn":true,"version":"2.1.3","features":{"dj":false,"privatePlays":true}}""")
        assertTrue(api.takesPrivatePlays())
        assertTrue(api.takesPrivatePlays())
        assertEquals(1, server.requestCount)
    }

    /** An older server doesn't say so (it would store a private play as an ordinary, shared one). */
    @Test fun anOlderServerDoesntTakePrivatePlays() = runTest {
        json("""{"signedIn":true,"version":"2.1.2","features":{"dj":false}}""")
        assertEquals(false, api.takesPrivatePlays())
        val older = ShelfApi(server.url("/"), { token }, OkHttpClient())
        json("""{"signedIn":true,"version":"1.0.0"}""")
        assertEquals(false, older.takesPrivatePlays())
    }

    /** Offline: not known yet, so the caller keeps the listen for later. */
    @Test fun notKnowingWhileOfflineThrows() = runTest {
        server.close()
        try { api.takesPrivatePlays(); fail("should throw") } catch (e: ShelfError.Offline) { }
    }

    @Test fun anOlderServerHasNoSongsById() = runTest {
        json("""{"detail":"Not Found"}""", 404)
        assertEquals(emptyList<Track>(), api.songs(listOf(1, 2)))
    }
}
