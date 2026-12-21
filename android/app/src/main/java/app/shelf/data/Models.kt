package app.shelf.data

import kotlinx.serialization.Serializable

// What the server sends (src/shelf/app.py: album_json, track_json, …). Fields the app doesn't
// use are ignored, so a newer server doesn't break an older app.

@Serializable data class User(val id: Int, val username: String, val admin: Boolean = false, val shareActivity: Boolean = true,
                                val shareLinks: Boolean = false,
                                /** Offered the genre picker yet; an older server doesn't say, and never asks. */
                                val genresAsked: Boolean = true)

/** A genre in the picker (src/shelf/picks.py): [pick] 1 is More, -1 Less, 0 neither. */
@Serializable data class GenreChoice(val genre: String, val name: String, val songs: Int = 0, val pick: Int = 0,
                                       val narrower: List<GenreChoice> = emptyList())

/** The genre picker: the library's broad genres (each with its narrower ones), picks shown
 * nowhere else ([other]: genres gone from the library), and whether it was offered. */
@Serializable data class GenrePicks(val umbrellas: List<GenreChoice> = emptyList(), val other: List<GenreChoice> = emptyList(),
                                      val asked: Boolean = true) {
    /** Every pick, as the server takes them. */
    fun picks(): Map<String, Int> = (umbrellas + umbrellas.flatMap { it.narrower } + other)
        .filter { it.pick != 0 }.associate { it.genre to it.pick }
}

/** A share link just made (see ShareLinks). */
@Serializable data class ShareLink(val token: String, val path: String, val title: String = "", val expiresAt: Double? = null)

@Serializable data class Session(val setup: Boolean = false, val signedIn: Boolean = false, val user: User? = null, val version: String = "",
                                  val secureUrl: String? = null, val features: ServerFeatures = ServerFeatures())

/** What this server can do that an older one can't. [privatePlays]: it keeps a private session's
 * listens to their listener (an older one would store them as ordinary, shared, scrobbled plays). */
@Serializable data class ServerFeatures(val dj: Boolean = false, val privatePlays: Boolean = false)

@Serializable data class LoginResult(val token: String, val user: User)

@Serializable
data class Album(
    val id: Int, val title: String, val artist: String, val artists: List<String> = emptyList(),
    val year: Int? = null, val genre: String? = null, val trackCount: Int = 0, val duration: Double = 0.0,
    val color: String? = null, val cover: String? = null,
    val plays: Int = 0, // in stats: how often it was played
    val kind: String? = null, // on an artist page: "album", "ep", "single" or "compilation"
    val face: Boolean = false, // Home's "On your shelf": stands face out (else as a spine)
    val why: String? = null,   // Home's "Because you played": crowd, sound, era, genre or together
    val played: Boolean = true, // Home's "Because you played": you've played it before
)

@Serializable
data class AlbumDetail(
    val id: Int, val title: String, val artist: String, val artists: List<String> = emptyList(),
    val year: Int? = null, val genre: String? = null, val trackCount: Int = 0, val duration: Double = 0.0,
    val color: String? = null, val cover: String? = null, val tracks: List<Track> = emptyList(),
)

@Serializable
data class Track(
    val id: Int, val title: String, val artist: String, val artists: List<String> = emptyList(),
    val album: String = "", val albumId: Int, val albumArtist: String? = null, val cover: String? = null,
    val trackNo: Int? = null, val discNo: Int? = null, val duration: Double = 0.0, val codec: String? = null,
    val bits: Int? = null, val sampleRate: Int? = null, val lufs: Double? = null, val peak: Double? = null,
    val entryId: Int? = null, // its place in a playlist (to remove or move it)
    val bpm: Int? = null, val camelot: String? = null, // for Mix: tempo and key
    val mix: app.shelf.playback.MixPoints? = null,     // for Mix: where it starts, ends, and its beats
    val transition: kotlinx.serialization.json.JsonElement? = null, // in a Mix playlist: how it hands over to the next song
    val plays: Int = 0, // in stats: how often it was played
    val kind: String? = null, // "episode": a podcast episode (podcastId, episodeId), not a song from the library
    val podcastId: Int? = null, val episodeId: Int? = null,
    val autoplay: Boolean = false, // added by Autoplay, not chosen (as the web marks it, so Connect and the saved queue keep it)
    val smart: Boolean = false, // mixed in by Smart shuffle, not chosen (marked as the web marks it), until kept
) {
    val isEpisode get() = kind == "episode"
}

@Serializable data class ArtistSummary(val name: String, val albums: Int = 0, val tracks: Int = 0, val coverAlbumId: Int? = null, val cover: String? = null,
                                        val following: Boolean = false)

@Serializable
data class ArtistPage(
    val name: String, val albums: List<Album> = emptyList(), val popular: List<Track> = emptyList(),
    val appearsOn: List<Album> = emptyList(), val following: Boolean = false,
)

@Serializable data class CoverRef(val albumId: Int, val cover: String? = null)

@Serializable
data class PlaylistSummary(
    val id: Int, val name: String, val description: String? = null, val trackCount: Int = 0,
    val duration: Double = 0.0, val covers: List<CoverRef> = emptyList(), val canEdit: Boolean = false,
    val missing: Int = 0, // imported songs not in the library yet
    val mine: Boolean = true, val shared: Int = 0, val owner: Owner? = null, // whose it is; shared: 1 public, 2 collaborative
)

/** Whose a playlist is. */
@Serializable data class Owner(val id: Int, val username: String)

/** An imported song the library doesn't have yet: shown in its place (after [after] real songs), never played. */
@Serializable
data class MissingSong(
    val id: Int, val after: Int = 0, val title: String = "", val artist: String = "", val album: String? = null,
    val duration: Double? = null, val request: String? = null, // its album's request: open, done, declined
)

@Serializable
data class PlaylistDetail(
    val id: Int, val name: String, val description: String? = null, val trackCount: Int = 0,
    val duration: Double = 0.0, val covers: List<CoverRef> = emptyList(), val canEdit: Boolean = false,
    val tracks: List<Track> = emptyList(), val mix: Boolean = false, // Mix: songs hand over like a DJ set
    val rulesText: String? = null, // a smart playlist: its rules in words (its songs come from them)
    val missingSongs: List<MissingSong> = emptyList(),
)

/** A Browse all tile, or a card on a genre or decade page (browse.py): a genre, a decade, or both. */
@Serializable data class BrowseTile(val genre: String? = null, val decade: Int? = null, val name: String = "", val songs: Int = 0,
                                    val color: String? = null, val cover: CoverRef? = null)

/** A cover and colour for one of Your library's tiles. */
@Serializable data class TileArt(val cover: CoverRef? = null, val color: String? = null)

@Serializable data class BrowseAll(val genres: List<BrowseTile> = emptyList(), val decades: List<BrowseTile> = emptyList(),
                                   val library: Map<String, TileArt?> = emptyMap())

/** A genre's or decade's page: its mixes, artists, albums, songs, and the pages near it. */
@Serializable
data class BrowsePage(
    val kind: String = "Genre", val title: String, val genre: String? = null, val decade: Int? = null, val songs: Int = 0,
    val color: String? = null, val cover: CoverRef? = null, val mixes: List<MixSummary> = emptyList(),
    val artists: List<ArtistSummary> = emptyList(), val albums: List<Album> = emptyList(), val tracks: List<Track> = emptyList(),
    val slices: List<BrowseTile> = emptyList(), val near: List<BrowseTile> = emptyList(), val shuffle: List<Track> = emptyList(),
)

@Serializable
data class MixSummary(
    val key: String, val name: String, val description: String = "", val color: String? = null,
    val kind: String = "", val covers: List<CoverRef> = emptyList(),
)

@Serializable
data class MixDetail(
    val key: String, val name: String, val description: String = "", val color: String? = null,
    val kind: String = "", val covers: List<CoverRef> = emptyList(), val tracks: List<Track> = emptyList(),
)

@Serializable data class Home(val recent: List<Album> = emptyList(), val added: List<Album> = emptyList(), val rediscover: List<Album> = emptyList(),
                              val rows: List<HomeRow> = emptyList(),
                              val radio: List<Track> = emptyList(),  // Shelf Radio's dial: the songs you played last
                              val shelf: List<Album> = emptyList(),  // On your shelf
                              val crowd: Boolean = false,  // crowd picks are on (Shelf Radio says so)
                              val stations: Stations = Stations())  // Shelf Radio's dial (an older server: none)

/** One stop on Shelf Radio's dial: "you" (radio from [track], what you played last), a genre or a decade. */
@Serializable data class Station(val key: String, val name: String, val genre: String? = null, val decade: Int? = null,
                                 val track: Int? = null, val artists: List<String> = emptyList()) {
    /** The radio's route, as its PlayContext carries it. */
    val route: String get() = when {
        track != null -> "radio/track/$track"
        genre != null -> "radio/genre/${android.net.Uri.encode(genre)}"
        else -> "radio/decade/$decade"
    }
}

@Serializable data class Stations(val genres: List<Station> = emptyList(), val decades: List<Station> = emptyList())

/** One row of Home, in the order the server put them (taste and use). "mixes" and "releases" carry no albums.
 * A plugin's row (kind "plugin") holds one of songs, albums, artists, playlists or cards. */
@Serializable data class HomeRow(val key: String, val kind: String = "", val title: String? = null, val albums: List<Album> = emptyList(),
                                 val artist: String? = null, val episodes: List<Episode> = emptyList(),
                                 val plugin: String? = null, val subtitle: String? = null, val songs: List<Track> = emptyList(),
                                 val artists: List<ArtistSummary> = emptyList(), val playlists: List<PlaylistSummary> = emptyList(),
                                 val cards: List<PluginCard> = emptyList(),
                                 val seed: Album? = null)  // "Because you played": the album it's from

/** A plugin's free-form card: where tapping it goes is its link ({"album": 3}, {"artist": "…"}, {"playlist": 5},
 * {"song": 7} with the song itself, {"page": "…"} or {"route": "/…"}). */
@Serializable data class PluginCard(val title: String, val subtitle: String = "", val image: String? = null,
                                    val link: Map<String, kotlinx.serialization.json.JsonPrimitive>? = null, val song: Track? = null)

/** A plugin's section in search: the same contents as a plugin row. */
@Serializable data class PluginSection(val plugin: String, val title: String, val subtitle: String? = null,
                                       val songs: List<Track> = emptyList(), val albums: List<Album> = emptyList(),
                                       val artists: List<ArtistSummary> = emptyList(), val playlists: List<PlaylistSummary> = emptyList(),
                                       val cards: List<PluginCard> = emptyList()) {
    fun asRow() = HomeRow("plugin-search:$plugin:$title", "plugin", title, albums, plugin = plugin, subtitle = subtitle, songs = songs,
        artists = artists, playlists = playlists, cards = cards)
}

/** One field of a plugin's settings form. */
@Serializable data class PluginField(val key: String, val label: String, val type: String, val default: kotlinx.serialization.json.JsonElement? = null,
                                     val help: String = "", val choices: List<String> = emptyList(), val unit: String = "",
                                     val min: Double? = null, val max: Double? = null)

/** One thing a plugin asks to do, in the words shown to the person (name is the permission, text what it means). */
@Serializable data class PluginPermission(val name: String, val text: String)
@Serializable data class PluginNeeds(val needs: List<PluginPermission> = emptyList())

/** A plugin as this person sees it in Settings: their own switch and settings (secrets never come back: `set` says which have one). */
@Serializable data class PluginInfo(val id: String, val name: String, val version: String = "", val summary: String = "",
                                    val whatItUses: String = "", val personal: Boolean = true, val on: Boolean = false,
                                    val settings: List<PluginField> = emptyList(),
                                    val values: Map<String, kotlinx.serialization.json.JsonElement> = emptyMap(),
                                    val set: Map<String, Boolean> = emptyMap(), val pages: List<String> = emptyList(), val error: String? = null,
                                    val icon: String? = null, val tags: List<String> = emptyList(),
                                    val theme: Boolean = false,  // a theme: picked in Display, not switched on here
                                    val source: String = "",  // "store" (each person installs it for themselves) or "dev"
                                    val everyone: Boolean = false,  // on for the whole server (lyrics, covers): an admin's
                                    val permissions: List<PluginPermission> = emptyList(),  // what it asks for (toolkit 1.4)
                                    val legacy: Boolean = false,  // made before permissions: it can do everything
                                    val wants: List<PluginPermission> = emptyList())  // asked for since you turned it on, not yet allowed

/** An entry a plugin adds to a menu. */
@Serializable data class PluginAction(val plugin: String, val action: String, val label: String)

/** What a plugin's menu entry (or route) answered: a message to show, a page to open, songs to play. */
@Serializable data class PluginActionResult(val message: String? = null, val page: String? = null, val songs: List<Track> = emptyList(),
                                             val overlay: String? = null, val open: PluginOpen? = null)

/** Pages a plugin wants to hear about opening, and its answer when one does (toolkit 1.3). */
@Serializable data class PluginScreens(val on: List<String> = emptyList())
@Serializable data class PluginScreenAnswer(val plugin: String? = null, val overlay: String? = null,
                                            val panels: List<PluginPanel> = emptyList())  // toolkit 1.4; older servers send none

/** A plugin's panel on an album, playlist, artist or Now Playing (toolkit 1.4). `name` is the kind of page; `src` its
 * signed link, which the app doesn't use: its frame host page asks for a fresh one each time it opens. */
@Serializable data class PluginPanel(val plugin: String, val name: String = "", val title: String = "", val page: String,
                                     val src: String = "",
                                     val pluginName: String = "")

/** A plugin's entry among the Library's places: it opens the plugin's page (toolkit 1.4). */
@Serializable data class PluginSidebarEntry(val plugin: String, val name: String = "", val title: String = "", val page: String)

/** A plugin's panel this person hid on one kind of page (album, playlist, artist or now_playing). */
@Serializable data class HiddenPanel(val plugin: String, val kind: String)

/** What a plugin's page may do for this person (GET /api/plugin-frames/<id>), and what they could still allow. */
@Serializable data class PluginFrameInfo(val src: String = "", val permissions: List<String> = emptyList(),
                                         val missing: List<PluginPermission> = emptyList(), val name: String = "", val toolkit: String = "")

/** The screen a plugin's menu answer opens (toolkit 1.1): one of an album, a playlist or an artist. */
@Serializable data class PluginOpen(val album: Int? = null, val playlist: Int? = null, val artist: String? = null)

/** A theme plugin's colours (tray sleeve ink ink2 rule accent accent_ink, as #rrggbb). */
@Serializable data class PluginTheme(val plugin: String, val name: String, val dark: Map<String, String> = emptyMap(),
                                     val light: Map<String, String> = emptyMap())

/** A podcast episode, with its notes and how far you are; it plays as a Track (asTrack). */
@Serializable data class Episode(
    val id: Int, val episodeId: Int, val podcastId: Int, val title: String, val album: String = "", val albumId: Int,
    val cover: String? = null, val duration: Double = 0.0, val codec: String? = null, val published: Double? = null,
    val description: String = "", val position: Double = 0.0, val finished: Boolean = false,
    val saved: Boolean = false, val savedAt: Double? = null,
) {
    fun asTrack() = Track(id = id, title = title, artist = album, artists = listOf(album), album = album, albumId = albumId,
        albumArtist = album, cover = cover, duration = duration, codec = codec, kind = "episode", podcastId = podcastId, episodeId = episodeId)
}

@Serializable data class PodcastShow(
    val id: Int, val title: String, val author: String = "", val description: String = "", val link: String? = null,
    val feedUrl: String = "", val albumId: Int, val cover: String? = null, val episodes: Int = 0, val unplayed: Int = 0,
    val latest: Double? = null, val following: Boolean = true, val error: String? = null,
    val episodeList: List<Episode> = emptyList(), val new: Int = 0,
)

@Serializable data class PodcastsHome(val shows: List<PodcastShow> = emptyList(),
                                      @kotlinx.serialization.SerialName("continue") val going: List<Episode> = emptyList(),
                                      val new: List<Episode> = emptyList(), val saved: Int = 0)

@Serializable data class SavedEpisodes(val episodes: List<Episode> = emptyList())

@Serializable data class PodcastResult(val title: String, val author: String = "", val feedUrl: String, val image: String? = null,
                                       val episodes: Int? = null, val following: Boolean = false, val id: Int? = null)

@Serializable data class PodcastSearch(val results: List<PodcastResult> = emptyList(), val error: String? = null)

@Serializable data class SearchArtist(val name: String, val albums: Int = 0, val coverAlbumId: Int? = null, val cover: String? = null)

/** Someone on this server found by search, with how many public playlists they have. */
@Serializable data class SearchPerson(val id: Int, val username: String, val playlists: Int = 0)

@Serializable
data class SearchResults(val artists: List<SearchArtist> = emptyList(), val albums: List<Album> = emptyList(), val tracks: List<Track> = emptyList(),
                         val podcasts: List<PodcastShow> = emptyList(), val episodes: List<Episode> = emptyList(),
                         val playlists: List<PlaylistSummary> = emptyList(), val people: List<SearchPerson> = emptyList(),
                         val pluginSections: List<PluginSection> = emptyList()) {
    val isEmpty get() = artists.isEmpty() && albums.isEmpty() && tracks.isEmpty() && podcasts.isEmpty() && episodes.isEmpty() &&
        playlists.isEmpty() && people.isEmpty() && pluginSections.isEmpty()
}

/** Someone's page: their public playlists and, if they share their listening, what they played most this month. */
@Serializable
data class Profile(
    val id: Int, val username: String, val isMe: Boolean = false, val sharesListening: Boolean = false, val canBlend: Boolean = false,
    val playlists: List<PlaylistSummary> = emptyList(), val topArtists: List<ArtistSummary> = emptyList(), val topTracks: List<Track> = emptyList(),
)

/** One timed line of lyrics: [t] seconds into the song. */
@Serializable
data class LyricLine(val t: Double, val text: String = "")

/** A song's lyrics: [kind] is synced (timed [lines]), plain ([text]), instrumental, or none. */
@Serializable
data class Lyrics(val kind: String = "none", val lines: List<LyricLine> = emptyList(), val text: String? = null)

/** A song's official video on YouTube, if the server found one. */
@Serializable
data class VideoInfo(val found: Boolean = false, val videoId: String? = null, val title: String? = null, val channel: String? = null)

/** Someone else on this server (for Blend). */
@Serializable data class Person(val id: Int, val username: String, val canBlend: Boolean = false)

@Serializable data class ActivityUser(val id: Int, val username: String)
@Serializable data class ActivityContext(val label: String = "", val href: String? = null)
@Serializable data class NowListening(val track: Track, val playing: Boolean = false, val context: ActivityContext? = null, val device: String? = null)
@Serializable data class LastListened(val track: Track, val at: Double = 0.0)

/** Friend activity: what someone is playing now, or played last. */
@Serializable data class Activity(val user: ActivityUser, val now: NowListening? = null, val last: LastListened? = null)

/** A playlist made from a few words: its name, what was understood, and the songs (not saved yet). */
@Serializable
data class MadePlaylist(val name: String, val understood: List<String> = emptyList(), val trackIds: List<Int> = emptyList())

/** A playlist from elsewhere (POST /api/playlists/import): each song, with the library's song for it if there is one. */
/** What an imported song asked for; one the library doesn't have is kept in the playlist, marked missing. */
@Serializable data class WantedSong(
    val artist: String = "", val title: String = "", val album: String = "", val duration: Double? = null,
    val text: String = "", val path: String = "",
)
@Serializable data class ImportedSong(val want: String, val track: Track? = null, val song: WantedSong? = null)
@Serializable data class ImportedPlaylist(val name: String, val found: Int = 0, val songs: List<ImportedSong> = emptyList())
@Serializable data class ImportResult(val playlists: List<ImportedPlaylist> = emptyList(), val linked: Boolean = false)

/** Your listening (GET /api/stats): one period's totals, tops, when, streaks, and On this day. */
@Serializable data class StatArtist(val name: String, val plays: Int = 0, val minutes: Int = 0)
@Serializable data class StatGenre(val name: String, val plays: Int = 0)
@Serializable data class BusiestDay(val date: String, val plays: Int = 0)
@Serializable
data class ListeningStats(
    val period: String = "year", val plays: Int = 0, val minutes: Int = 0, val songs: Int = 0, val artists: Int = 0,
    val topArtists: List<StatArtist> = emptyList(), val topSongs: List<Track> = emptyList(), val topAlbums: List<Album> = emptyList(),
    val topGenres: List<StatGenre> = emptyList(), val hours: List<Int> = List(24) { 0 }, val weekdays: List<Int> = List(7) { 0 },
    val busiestDay: BusiestDay? = null, val currentStreak: Int = 0, val longestStreak: Int = 0,
    val newArtists: List<String> = emptyList(), val onThisDay: List<Track> = emptyList(), val years: List<Int> = emptyList(),
)

/** Party mode: a party going on, and one party's state (what's playing, up next, the skip votes). */
@Serializable data class PartySummary(val host: ActivityUser, val people: Int = 1, val joined: Boolean = false, val mine: Boolean = false)
@Serializable
data class PartyStatus(
    val host: ActivityUser, val isHost: Boolean = false, val joined: Boolean = false, val members: List<String> = emptyList(),
    val nowPlaying: Track? = null, val playing: Boolean = false, val position: Double = 0.0, val upNext: List<Track> = emptyList(),
    val votes: Int = 0, val needed: Int = 1, val youVoted: Boolean = false,
)
@Serializable data class SkipVote(val skipped: Boolean = false, val votes: Int = 0, val needed: Int = 1)
