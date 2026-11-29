package app.shelf.ui.search

import app.shelf.data.Album
import app.shelf.data.PlaylistSummary
import app.shelf.data.PodcastShow
import app.shelf.data.SearchArtist
import app.shelf.data.SearchPerson
import app.shelf.data.SearchResults
import app.shelf.data.Track
import java.text.Normalizer

/** Something search found, of any kind. */
sealed interface Found
data class FoundArtist(val artist: SearchArtist) : Found
data class FoundTrack(val track: Track) : Found
data class FoundAlbum(val album: Album) : Found
data class FoundPlaylist(val playlist: PlaylistSummary) : Found
data class FoundPerson(val person: SearchPerson) : Found
data class FoundPodcast(val show: PodcastShow) : Found

private fun fold(s: String) = Normalizer.normalize(s.lowercase(), Normalizer.Form.NFKD).replace(Regex("\\p{M}+"), "").trim()
private val WORDS = Regex("[\\s\\-–(/&,.]+")

/** How well a name matches the words: 4 exactly, 3 starting with them, 2 a word starting with them, 1 containing them. */
private fun score(name: String, want: String): Int {
    val n = fold(name)
    return when {
        n == want -> 4
        n.startsWith(want) -> 3
        n.split(WORDS).any { it.startsWith(want) } -> 2
        want in n -> 1
        else -> 0
    }
}

/**
 * The best match for the words typed, as the web app picks it (views.js topResult). The library
 * comes first (artists, then songs, then albums); playlists, people and podcasts win only on an
 * exact name, or when nothing in the library matched by name. Nothing matched by name (a
 * nickname or a spelling mistake found it): the first of each kind, in that order.
 */
fun topResult(r: SearchResults, q: String): Found? {
    val want = fold(q)
    fun best(options: List<Pair<Found, String>>): Pair<Found?, Int> {
        var top: Found? = null
        var topScore = 0
        for ((f, name) in options) { val s = score(name, want); if (s > topScore) { top = f; topScore = s } }
        return top to topScore
    }
    val (lib, libScore) = best(listOfNotNull(
        r.artists.firstOrNull()?.let { FoundArtist(it) to it.name },
        r.tracks.firstOrNull()?.let { FoundTrack(it) to it.title },
        r.albums.firstOrNull()?.let { FoundAlbum(it) to it.title },
    ))
    val (other, otherScore) = best(listOfNotNull(
        r.people.firstOrNull()?.let { FoundPerson(it) to it.username },
        r.playlists.firstOrNull()?.let { FoundPlaylist(it) to it.name },
        r.podcasts.firstOrNull()?.let { FoundPodcast(it) to it.title },
    ))
    if (other != null && ((otherScore == 4 && libScore < 4) || lib == null)) return other
    if (lib != null) return lib
    return r.artists.firstOrNull()?.let { FoundArtist(it) } ?: r.tracks.firstOrNull()?.let { FoundTrack(it) }
        ?: r.albums.firstOrNull()?.let { FoundAlbum(it) } ?: r.playlists.firstOrNull()?.let { FoundPlaylist(it) }
        ?: r.people.firstOrNull()?.let { FoundPerson(it) } ?: r.podcasts.firstOrNull()?.let { FoundPodcast(it) }
}
