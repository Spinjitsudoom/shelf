package app.shelf.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.DeserializationStrategy
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException

/** Talks to one Shelf server's API (src/shelf/app.py), signed in with [tokenProvider]'s token. */
class ShelfApi(private val base: HttpUrl, private val tokenProvider: () -> String?, private val client: OkHttpClient) : LibrarySource, LikesApi {
    private val json = Json { ignoreUnknownKeys = true; coerceInputValues = true; explicitNulls = false }

    suspend fun ping(): String {
        val body = try { call("api/ping", JsonObject.serializer()) } catch (e: ShelfError.Server) { throw ShelfError.NotShelf() }
            catch (e: kotlinx.serialization.SerializationException) { throw ShelfError.NotShelf() }
        if (body["app"]?.jsonPrimitive?.content != "shelf") throw ShelfError.NotShelf()
        return body["version"]?.jsonPrimitive?.content ?: ""
    }

    suspend fun session(): Session = call("api/session", Session.serializer())

    @Volatile private var privatePlays = false

    /** Whether this server keeps a private session's listens private ([ServerFeatures.privatePlays]).
     * A yes is kept; a no is asked again next time (the server may have been updated since). Throws
     * (offline, say) when it can't be asked. */
    suspend fun takesPrivatePlays(): Boolean = privatePlays || session().features.privatePlays.also { privatePlays = it }

    /** Sign in; returns the token to send from now on, and who signed in. */
    suspend fun login(username: String, password: String): Pair<String, User> {
        val body = buildJsonObject { put("username", username); put("password", password) }
        val r = call("api/login", LoginResult.serializer(), body.toString().toRequestBody(JSON))
        return r.token to r.user
    }

    override suspend fun home(): Home = call("api/home", Home.serializer())
    override suspend fun albums(sort: String): List<Album> = call("api/albums?sort=$sort", ListSerializer(Album.serializer()))
    override suspend fun album(id: Int): AlbumDetail = call("api/albums/$id", AlbumDetail.serializer())
    suspend fun lyrics(id: Int): Lyrics = call("api/tracks/$id/lyrics", Lyrics.serializer())
    /** Autoplay: songs to follow song [id], matched to what [ctx] says you chose and just played, leaving out what's queued. */
    suspend fun similar(id: Int, ctx: app.shelf.playback.AutoplayContext? = null, limit: Int = 10): List<Track> =
        call(url("api/tracks/$id/similar").newBuilder().addQueryParameter("limit", "$limit").apply {
            if (ctx != null) {
                addQueryParameter("anchor", ctx.anchor.joinToString(","))
                addQueryParameter("trail", ctx.trail.joinToString(","))
                addQueryParameter("queued", ctx.queued.joinToString(","))
            }
        }.build(), ListSerializer(Track.serializer()))
    /** Smart shuffle: songs that fit [trackIds] (the queue), none of [exclude]; [seed] varies the pick. */
    suspend fun suggest(trackIds: List<Int>, exclude: List<Int>, seed: Int, limit: Int): List<Track> =
        call("api/suggest", ListSerializer(Track.serializer()), buildJsonObject {
            putJsonArray("trackIds") { trackIds.take(500).forEach { add(it) } }
            putJsonArray("exclude") { exclude.forEach { add(it) } }
            put("seed", seed); put("limit", limit)
        }.toString().toRequestBody(JSON))
    // Podcasts: follow shows, see their episodes, mark them played.
    suspend fun podcasts(): PodcastsHome = call("api/podcasts", PodcastsHome.serializer())
    suspend fun podcast(id: Int): PodcastShow = call("api/podcasts/$id", PodcastShow.serializer())
    /** `live`: asked while someone types in the main search (the server only looks online when that's allowed). */
    suspend fun podcastSearch(q: String, live: Boolean = false): PodcastSearch =
        call(url("api/podcasts/search").newBuilder().addQueryParameter("q", q).apply { if (live) addQueryParameter("live", "1") }.build(),
            PodcastSearch.serializer(), method = "GET")
    /** A show from search, to see and play its episodes before following it. */
    suspend fun previewPodcast(feedUrl: String): PodcastShow =
        call("api/podcasts/preview", PodcastShow.serializer(), buildJsonObject { put("feedUrl", feedUrl) }.toString().toRequestBody(JSON))
    suspend fun followPodcast(feedUrl: String): PodcastShow =
        call("api/podcasts", PodcastShow.serializer(), buildJsonObject { put("feedUrl", feedUrl) }.toString().toRequestBody(JSON))
    suspend fun unfollowPodcast(id: Int) = send("DELETE", "api/podcasts/$id")
    suspend fun refreshPodcast(id: Int): PodcastShow = call("api/podcasts/$id/refresh", PodcastShow.serializer(), "{}".toRequestBody(JSON))
    suspend fun markEpisode(episodeId: Int, finished: Boolean) =
        send("PUT", "api/podcasts/episodes/$episodeId", buildJsonObject { put("finished", finished) }.toString())
    /** Keep an episode in Your Episodes, or take it out. */
    suspend fun saveEpisode(episodeId: Int, on: Boolean) = send(if (on) "PUT" else "DELETE", "api/podcasts/episodes/$episodeId/saved")
    suspend fun savedEpisodes(): List<Episode> = call("api/podcasts/saved", SavedEpisodes.serializer()).episodes

    /** Something on Home was opened from this row; rows that get used move up. */
    suspend fun homeUsed(row: String) = send("POST", "api/home/used", buildJsonObject { put("row", row) }.toString())
    // Genre picks: More or Less of a genre steers mixes, Home and Autoplay (src/shelf/picks.py).
    suspend fun genres(): GenrePicks = call("api/me/genres", GenrePicks.serializer())
    /** Replaces every pick at once (and counts as having been asked). */
    suspend fun saveGenres(picks: Map<String, Int>): GenrePicks =
        call(url("api/me/genres"), GenrePicks.serializer(),
            buildJsonObject { put("picks", buildJsonObject { picks.forEach { (g, v) -> put(g, v) } }) }.toString().toRequestBody(JSON),
            method = "PUT")
    /** The picker was offered at first sign-in and skipped. */
    suspend fun genresAsked() = send("POST", "api/me/genres/asked", "{}")
    suspend fun setShareActivity(on: Boolean) = send("PATCH", "api/me", buildJsonObject { put("shareActivity", on) }.toString())
    suspend fun people(): List<Person> = call("api/people", ListSerializer(Person.serializer()))
    suspend fun profile(id: Int): Profile = call("api/profile/$id", Profile.serializer())

    // ---- plugins ----

    /** An older server without plugins answers 404: that's just "none". */
    private suspend fun <T> orNone(none: T, block: suspend () -> T): T =
        try { block() } catch (e: ShelfError.Server) { if (e.code == 404) none else throw e }

    suspend fun plugins(): List<PluginInfo> = orNone(emptyList()) { call("api/plugins", ListSerializer(PluginInfo.serializer())) }

    /** Remove a plugin you installed from the store (the last person to remove it takes its files with them). */
    suspend fun dropPlugin(id: String) {
        call(url("api/plugins/store").newBuilder().addPathSegment(id).addPathSegment("mine").build(), JsonElement.serializer(),
            "".toRequestBody(JSON), method = "DELETE")
    }

    suspend fun setMyPlugin(id: String, on: Boolean? = null, values: Map<String, kotlinx.serialization.json.JsonElement>? = null,
                                approve: List<String>? = null): PluginInfo {
        val body = buildJsonObject {
            if (on != null) put("on", on)
            if (values != null) put("values", kotlinx.serialization.json.JsonObject(values))
            if (approve != null) put("approve", kotlinx.serialization.json.JsonArray(approve.map { kotlinx.serialization.json.JsonPrimitive(it) }))
        }
        return call(url("api/plugins").newBuilder().addPathSegment(id).addPathSegment("me").build(), PluginInfo.serializer(),
            body.toString().toRequestBody(JSON), method = "PUT")
    }

    suspend fun pluginActions(on: String): List<PluginAction> =
        orNone(emptyList()) { call(url("api/plugin-actions").newBuilder().addQueryParameter("on", on).build(), ListSerializer(PluginAction.serializer()), method = "GET") }

    /** Which pages (album, playlist, artist) a plugin wants to hear about when they open (toolkit 1.3). */
    suspend fun pluginScreens(): List<String> = orNone(emptyList()) { call("api/plugin-screens", PluginScreens.serializer()).on }

    /** A page (album, playlist, artist) or Now Playing ("now_playing", no id or name) just opened: the overlay a
     * plugin answers with, if any, and the panels to show on it. */
    suspend fun pluginScreenOpened(on: String, id: Int? = null, name: String? = null): PluginScreenAnswer {
        val body = buildJsonObject { if (id != null) put("id", id); if (name != null) put("name", name) }
        return call(url("api/plugin-screens").newBuilder().addPathSegment(on).build(), PluginScreenAnswer.serializer(),
            body.toString().toRequestBody(JSON))
    }

    /** The plugins' entries among the Library's places (toolkit 1.4; none from an older server). */
    suspend fun pluginSidebar(): List<PluginSidebarEntry> =
        orNone(emptyList()) { call("api/plugin-sidebar", ListSerializer(PluginSidebarEntry.serializer())) }

    /** The panels this person hid, by plugin and kind of page. */
    suspend fun hiddenPanels(): List<HiddenPanel> =
        orNone(emptyList()) { call("api/plugin-panels/hidden", ListSerializer(HiddenPanel.serializer())) }

    /** Hide a plugin's panel on every page of this kind (or show it again), on every device. */
    suspend fun hidePanel(plugin: String, kind: String, hidden: Boolean) =
        send("PUT", "api/plugin-panels/hidden", buildJsonObject { put("plugin", plugin); put("kind", kind); put("hidden", hidden) }.toString())

    /** What one of a plugin's pages may do for this person (its permissions), as its frame host page sees it. */
    suspend fun pluginFrame(plugin: String, page: String = "index.html"): PluginFrameInfo =
        call(url("api/plugin-frames").newBuilder().addPathSegment(plugin).addQueryParameter("page", page).build(),
            PluginFrameInfo.serializer(), method = "GET")

    /**
     * Songs by id, in the order asked (a plugin page's play and queue), leaving out ones the server doesn't know
     * (`GET /api/tracks?ids=…`, a few hundred at a time to keep each address short). None from an older server.
     */
    suspend fun songs(ids: List<Int>): List<Track> {
        val found = HashMap<Int, Track>()
        for (chunk in idChunks(ids.distinct())) {
            val got = orNone(emptyList()) {
                call(url("api/tracks").newBuilder().addQueryParameter("ids", chunk.joinToString(",")).build(),
                    ListSerializer(Track.serializer()), method = "GET")
            }
            got.forEach { found[it.id] = it }
        }
        return ids.mapNotNull { found[it] }
    }

    suspend fun runPluginAction(plugin: String, action: String, on: String, id: Int? = null, name: String? = null): PluginActionResult {
        val body = buildJsonObject { put("on", on); if (id != null) put("id", id); if (name != null) put("name", name) }
        return call(url("api/plugin-actions").newBuilder().addPathSegment(plugin).addPathSegment(action).build(), PluginActionResult.serializer(),
            body.toString().toRequestBody(JSON))
    }

    /** A plugin's own address (a card's route link): its songs to play, or a message. */
    suspend fun pluginRoute(plugin: String, path: String): PluginActionResult = routeAnswer(
        call(url("api/plugins").newBuilder().addPathSegment(plugin).addPathSegments(path.trimStart('/')).build(), JsonElement.serializer(), method = "GET"))

    /** A route answers whatever its plugin likes: a list of songs, {message, page, songs}, or something else (nothing to do). */
    private fun routeAnswer(got: JsonElement): PluginActionResult = runCatching {
        when (got) {
            is kotlinx.serialization.json.JsonArray -> PluginActionResult(songs = json.decodeFromJsonElement(ListSerializer(Track.serializer()), got))
            is JsonObject -> json.decodeFromJsonElement(PluginActionResult.serializer(), got)
            else -> PluginActionResult()
        }
    }.getOrElse {
        // Songs as ids, say: keep the message (or page) if there's one.
        val o = got as? JsonObject
        fun text(k: String) = (o?.get(k) as? kotlinx.serialization.json.JsonPrimitive)?.takeIf { it.isString }?.content
        PluginActionResult(message = text("message"), page = text("page"))
    }

    suspend fun pluginThemes(): List<PluginTheme> = orNone(emptyList()) { call("api/plugin-themes", ListSerializer(PluginTheme.serializer())) }

    /** A plugin page's address, for the in-app web view. */
    fun pluginPageUrl(plugin: String, page: String): String =
        url("plugins").newBuilder().addPathSegment(plugin).addPathSegments(page.trimStart('/')).build().toString()
    suspend fun blend(otherId: Int): MixDetail = call("api/blend/$otherId", MixDetail.serializer())
    // ---- party mode ----
    suspend fun parties(): List<PartySummary> = call("api/parties", ListSerializer(PartySummary.serializer()))
    /** Start a party; returns the host's id (yours), to open it. */
    suspend fun startParty(): Int = call("api/party", JsonObject.serializer(), "{}".toRequestBody(JSON))["host"].toString().toInt()
    suspend fun endParty() { send("DELETE", "api/party") }
    suspend fun party(host: Int): PartyStatus = call(url("api/party/$host"), PartyStatus.serializer(), null, "GET")
    suspend fun joinParty(host: Int) { send("POST", "api/party/$host/join") }
    suspend fun leaveParty(host: Int) { send("POST", "api/party/$host/leave") }
    suspend fun partyAdd(host: Int, trackIds: List<Int>) { send("POST", "api/party/$host/add", buildJsonObject { putJsonArray("trackIds") { trackIds.forEach { add(it) } } }.toString()) }
    suspend fun partySkip(host: Int): SkipVote = call("api/party/$host/skip", SkipVote.serializer(), "{}".toRequestBody(JSON))

    suspend fun activity(): List<Activity> = call("api/activity", ListSerializer(Activity.serializer()))
    suspend fun video(id: Int): VideoInfo = call("api/tracks/$id/video", VideoInfo.serializer())
    override suspend fun artists(): List<ArtistSummary> = call("api/artists", ListSerializer(ArtistSummary.serializer()))
    override suspend fun artist(name: String): ArtistPage = call(url("api/artist").newBuilder().addQueryParameter("name", name).build(), ArtistPage.serializer())
    override suspend fun playlists(): List<PlaylistSummary> = call("api/playlists", ListSerializer(PlaylistSummary.serializer()))
    override suspend fun playlist(id: Int): PlaylistDetail = call("api/playlists/$id", PlaylistDetail.serializer())
    override suspend fun likes(): List<Track> = call("api/likes", ListSerializer(Track.serializer()))
    override suspend fun mixes(): List<MixSummary> = call("api/mixes", ListSerializer(MixSummary.serializer()))
    override suspend fun mix(key: String): MixDetail = call(url("api/mixes").newBuilder().addPathSegment(key).build(), MixDetail.serializer())

    override suspend fun likeIds(): List<Int> = call("api/likes/ids", ListSerializer(Int.serializer()))
    override suspend fun like(trackId: Int) { send("PUT", "api/likes/$trackId") }
    override suspend fun unlike(trackId: Int) { send("DELETE", "api/likes/$trackId") }

    suspend fun search(q: String): SearchResults = call(url("api/search").newBuilder().addQueryParameter("q", q).build(), SearchResults.serializer())

    // ---- playlists ----
    suspend fun createPlaylist(name: String, trackIds: List<Int> = emptyList(), description: String? = null): PlaylistSummary =
        call("api/playlists", PlaylistSummary.serializer(), body {
            put("name", name); putJsonArray("trackIds") { trackIds.forEach { add(it) } }; description?.let { put("description", it) }
        })
    /** An imported playlist: its songs in order, the library's and the missing ones (kept, and their albums asked for). */
    suspend fun createImported(name: String, description: String, songs: List<ImportedSong>): PlaylistSummary =
        call("api/playlists", PlaylistSummary.serializer(), body {
            put("name", name); put("description", description)
            putJsonArray("songs") {
                songs.forEach { s ->
                    val t = s.track
                    if (t != null) add(buildJsonObject { put("trackId", t.id) })
                    else s.song?.let { add(json.encodeToJsonElement(WantedSong.serializer(), it)) }
                }
            }
        })
    /** Songs for a playlist from a few words ("metal, high energy"); a ShelfError.Server says why not. */
    suspend fun makePlaylist(prompt: String, size: Int = 30): MadePlaylist =
        call("api/playlists/make", MadePlaylist.serializer(), body { put("prompt", prompt); put("size", size) })
    /** A playlist from a Spotify or YouTube link, a playlist file or a list of songs, found in the library (nothing saved). */
    suspend fun importPlaylists(text: String, filename: String = ""): ImportResult =
        call("api/playlists/import", ImportResult.serializer(), body { put("text", text); put("filename", filename) })
    suspend fun editPlaylist(id: Int, name: String? = null, description: String? = null) =
        send("PATCH", "api/playlists/$id", buildJsonObject { name?.let { put("name", it) }; description?.let { put("description", it) } }.toString())
    suspend fun deletePlaylist(id: Int) = send("DELETE", "api/playlists/$id")
    suspend fun setTransition(playlistId: Int, entryId: Int, choice: app.shelf.playback.TransitionChoice) =
        send("PUT", "api/playlists/$playlistId/tracks/$entryId/transition", choice.body().toString())
    suspend fun setPlaylistMix(id: Int, on: Boolean) = send("PATCH", "api/playlists/$id", buildJsonObject { put("mix", on) }.toString())
    suspend fun addToPlaylist(id: Int, trackIds: List<Int>): PlaylistSummary =
        call("api/playlists/$id/tracks", PlaylistSummary.serializer(), body { putJsonArray("trackIds") { trackIds.forEach { add(it) } } })
    suspend fun removeFromPlaylist(id: Int, entryId: Int) = send("DELETE", "api/playlists/$id/tracks/$entryId")
    suspend fun removeMissing(id: Int, missingId: Int) = send("DELETE", "api/playlists/$id/missing/$missingId")
    suspend fun reorderPlaylist(id: Int, entryIds: List<Int>) =
        send("PUT", "api/playlists/$id/order", buildJsonObject { putJsonArray("entryIds") { entryIds.forEach { add(it) } } }.toString())

    /** Browse all's tiles: genres, decades, and covers for Your library's. */
    suspend fun browse(): BrowseAll = call("api/browse", BrowseAll.serializer())

    /** A genre's page, a decade's, or both ("90s Rock"). */
    suspend fun browsePage(genre: String?, decade: Int?): BrowsePage = call(url("api/browse/page").newBuilder().apply {
        genre?.let { addQueryParameter("genre", it) }; decade?.let { addQueryParameter("decade", it.toString()) }
    }.build(), BrowsePage.serializer())

    /** Song or artist radio: the seed, then songs from across the library that fit it. */
    suspend fun radio(track: Int? = null, artist: String? = null, genre: String? = null, decade: Int? = null): MixDetail =
        call(url("api/radio").newBuilder().apply {
            track?.let { addQueryParameter("track", it.toString()) }; artist?.let { addQueryParameter("artist", it) }
            genre?.let { addQueryParameter("genre", it) }; decade?.let { addQueryParameter("decade", it.toString()) }
        }.build(), MixDetail.serializer())

    private fun body(build: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit) = buildJsonObject(build).toString().toRequestBody(JSON)

    /** Your listening for a period ("month", "year", "all" or a year), in this phone's time zone. */
    suspend fun stats(period: String, tzMinutes: Int = java.util.TimeZone.getDefault().getOffset(System.currentTimeMillis()) / 60_000): ListeningStats =
        call(url("api/stats").newBuilder().addQueryParameter("period", period).addQueryParameter("tz", tzMinutes.toString()).build(),
            ListeningStats.serializer())

    /** Moved on before 30 seconds of it: suggestions learn from skips ([private]: in a private session). */
    suspend fun skipped(trackId: Int, private: Boolean = false) {
        send("POST", "api/tracks/$trackId/skipped${if (private) "?private=1" else ""}")
    }

    /** A link anyone can listen to `kind` ("track", "album" or "playlist") with, for `days` (null: until stopped). */
    suspend fun makeShare(kind: String, id: Int, days: Int?): ShareLink =
        call("api/shares", ShareLink.serializer(), buildJsonObject { put("kind", kind); put("id", id); put("days", days) }.toString().toRequestBody(JSON))

    /** A path on this server ("/s/…") as a whole address, to send to someone. */
    fun linkFor(path: String): String = url(path.removePrefix("/")).toString()

    /** Where you stopped in a long track, in seconds (0: from the start). */
    suspend fun resumeAt(trackId: Int): Double =
        call("api/tracks/$trackId/resume", JsonObject.serializer())["position"]?.let { (it as? kotlinx.serialization.json.JsonPrimitive)?.content?.toDoubleOrNull() } ?: 0.0

    /** Keep your place in a long track (the server forgets it at the start or the end). */
    suspend fun keepPlace(trackId: Int, seconds: Double) {
        send("PUT", "api/tracks/$trackId/resume", """{"position":${seconds.coerceAtLeast(0.0)}}""")
    }

    /** A listen (for history, mixes and recommendations); [at] (seconds since 1970) for one made offline and sent later.
     * [private]: in a private session: it counts for you, but others don't see it and it isn't scrobbled. */
    suspend fun played(trackId: Int, at: Double? = null, private: Boolean = false) {
        call(url("api/tracks/$trackId/played").newBuilder().apply {
            if (at != null) addQueryParameter("at", "%.3f".format(java.util.Locale.ROOT, at))
            if (private) addQueryParameter("private", "1")
        }.build(),
            JsonObject.serializer(), ByteArray(0).toRequestBody(null))
    }

    /** An album cover at `size` px, or null when the album has none. */
    override fun coverUrl(albumId: Int, version: String?, size: Int): String? =
        version?.let { url("api/albums/$albumId/cover?size=$size&v=$it").toString() }

    /** A server-relative address ("/plugins/x/art.png") made whole; images from it carry the sign-in (AppContainer). */
    fun address(path: String): String = url(path.trimStart('/')).toString()

    fun streamUrl(trackId: Int, quality: String): String = url("api/tracks/$trackId/stream?q=$quality").toString()

    /** Follow (on) or unfollow an artist: followed artists and their albums make up the Library. */
    suspend fun followArtist(name: String, on: Boolean) {
        call(url("api/artist/follow").newBuilder().addQueryParameter("name", name).build(), JsonObject.serializer(),
            "{}".toRequestBody(JSON), if (on) "PUT" else "DELETE")
    }

    /** A request whose answer isn't needed (PUT, DELETE, PATCH, POST): errors still throw. */
    private suspend fun send(method: String, path: String, body: String? = null) {
        call(url(path), JsonObject.serializer(), (body ?: "{}").toRequestBody(JSON), method)
    }

    private fun url(path: String): HttpUrl = base.resolve(path) ?: throw IllegalArgumentException(path)

    private suspend fun <T> call(path: String, type: DeserializationStrategy<T>, post: RequestBody? = null): T = call(url(path), type, post)

    private suspend fun <T> call(target: HttpUrl, type: DeserializationStrategy<T>, post: RequestBody? = null, method: String = "POST"): T = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(target).apply {
            tokenProvider()?.let { header("Authorization", "Bearer $it") }
            if (post != null) method(method, post)
        }.build()
        val res = try { client.newCall(req).execute() } catch (e: IOException) { throw ShelfError.Offline(e) }
        res.use {
            val text = try { it.body.string() } catch (e: IOException) { throw ShelfError.Offline(e) }
            when {
                it.code == 401 -> throw ShelfError.SignedOut()
                it.code == 409 && needs(text) != null -> throw ShelfError.PluginNeedsApproval(needs(text)!!)
                !it.isSuccessful -> throw ShelfError.Server(it.code, detail(text) ?: "The server said no (${it.code})")
                else -> try { json.decodeFromString(type, text) }
                    catch (e: IllegalArgumentException) { throw ShelfError.Server(it.code, "The server’s answer didn’t make sense") } // SerializationException is one
            }
        }
    }

    /** A plugin's 409: `{"detail": {"needs": [{"name", "text"}]}}`; any other 409 is an ordinary error. */
    private fun needs(text: String): List<PluginPermission>? = try {
        val d = (json.parseToJsonElement(text) as? JsonObject)?.get("detail") as? JsonObject
        d?.get("needs")?.let { json.decodeFromJsonElement(PluginNeeds.serializer(), JsonObject(mapOf("needs" to it))).needs }
    } catch (e: Exception) { null }

    private fun detail(text: String): String? = try {
        (json.parseToJsonElement(text) as? JsonObject)?.get("detail")?.let { d -> (d as? kotlinx.serialization.json.JsonPrimitive)?.content }
    } catch (e: Exception) { null }

    companion object {
        private val JSON = "application/json".toMediaType()
    }
}

/** Ids in groups for `GET /api/tracks?ids=`: at most 400 each, and each list at most 3900 characters (the server takes 4000). */
fun idChunks(ids: List<Int>, most: Int = 400, chars: Int = 3900): List<List<Int>> {
    val out = mutableListOf<List<Int>>()
    var cur = mutableListOf<Int>()
    var len = 0
    for (id in ids) {
        val add = id.toString().length + if (cur.isEmpty()) 0 else 1
        if (cur.isNotEmpty() && (cur.size >= most || len + add > chars)) { out += cur; cur = mutableListOf(); len = 0 }
        len += id.toString().length + if (cur.isEmpty()) 0 else 1
        cur += id
    }
    if (cur.isNotEmpty()) out += cur
    return out
}

/** What was typed ("192.168.1.20:4533", "shelf.home/") as a full address, or null. The same rules as the web app's server.js. */
fun normalizeServer(input: String): String? {
    var s = input.trim()
    if (s.isEmpty()) return null
    if (!Regex("^[a-z][a-z0-9+.-]*://", RegexOption.IGNORE_CASE).containsMatchIn(s)) s = "http://$s"
    val u = s.toHttpUrlOrNull() ?: return null
    if (u.host.isEmpty()) return null
    val defaultPort = HttpUrl.defaultPort(u.scheme)
    val origin = "${u.scheme}://${u.host}" + (if (u.port != defaultPort) ":${u.port}" else "")
    return origin + u.encodedPath.replace(Regex("/(index\\.html)?$"), "")
}
