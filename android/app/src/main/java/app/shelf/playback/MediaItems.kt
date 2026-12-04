package app.shelf.playback

import android.os.Bundle
import androidx.core.net.toUri
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import app.shelf.data.LibrarySource
import app.shelf.data.ShelfApi
import app.shelf.data.Track
import kotlinx.serialization.json.Json

private val json = Json { ignoreUnknownKeys = true }
private const val TRACK = "shelf.track"
private const val CONTEXT = "shelf.context"

/** A song as the player plays it: streamed from the server (or from its download, when there is one), with what the notification and
 * lock screen show, and the song itself and where it was played from carried along. A stream's quality is picked again as it
 * loads (pickQuality), so the address carries the song's format. */
fun Track.toMediaItem(api: ShelfApi, quality: String, context: PlayContext?, downloaded: String? = null): MediaItem =
    toControllerItem(api, context).buildUpon().setUri(downloaded ?: (api.streamUrl(id, quality) + "#pick=" + (codec ?: ""))).build()

/** The same item without its stream address (what a screen hands the player service, which
 * adds the address itself). */
fun Track.toControllerItem(source: LibrarySource, context: PlayContext?): MediaItem =
    toControllerItem(source.coverUrl(albumId, cover, 512), context)

/** The same, with the cover's address given (or none). */
fun Track.toControllerItem(coverUrl: String?, context: PlayContext?): MediaItem {
    val extras = Bundle().apply {
        putString(TRACK, json.encodeToString(Track.serializer(), this@toControllerItem))
        context?.let { putString(CONTEXT, json.encodeToString(PlayContext.serializer(), it)) }
    }
    val meta = MediaMetadata.Builder()
        .setTitle(title).setArtist(artist).setAlbumTitle(album).setAlbumArtist(albumArtist)
        .setArtworkUri(coverUrl?.toUri())
        .setDurationMs((duration * 1000).toLong())
        .setTrackNumber(trackNo).setDiscNumber(discNo)
        .setIsPlayable(true).setIsBrowsable(false).setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
        .setExtras(extras)
        .build()
    return MediaItem.Builder().setMediaId(id.toString()).setMediaMetadata(meta).build()
}

fun MediaItem.track(): Track? = mediaMetadata.extras?.getString(TRACK)?.let { runCatching { json.decodeFromString(Track.serializer(), it) }.getOrNull() }

fun MediaItem.playContext(): PlayContext? =
    mediaMetadata.extras?.getString(CONTEXT)?.let { runCatching { json.decodeFromString(PlayContext.serializer(), it) }.getOrNull() }

/** Whether Autoplay added this song (rather than you choosing it). The mark is on the song itself. */
fun MediaItem.isAutoplay(): Boolean = track()?.autoplay == true

/** The same item, its song marked as added by Autoplay (stream address and all kept). */
fun MediaItem.markedAutoplay(): MediaItem = withTrack { it.copy(autoplay = true) }

fun MediaItem.isSmart(): Boolean = track()?.smart == true

/** The same item, its song marked as a Smart shuffle suggestion or (kept) not. */
fun MediaItem.markedSmart(on: Boolean): MediaItem = withTrack { it.copy(smart = on) }

/** The same item (stream address and all) with its song changed. */
private fun MediaItem.withTrack(change: (Track) -> Track): MediaItem {
    val t = track() ?: return this
    val extras = Bundle(mediaMetadata.extras ?: Bundle()).apply { putString(TRACK, json.encodeToString(Track.serializer(), change(t))) }
    return buildUpon().setMediaMetadata(mediaMetadata.buildUpon().setExtras(extras).build()).build()
}
