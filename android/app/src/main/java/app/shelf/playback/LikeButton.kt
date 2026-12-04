package app.shelf.playback

import android.os.Bundle
import androidx.media3.session.CommandButton
import androidx.media3.session.SessionCommand
import app.shelf.data.Track

/** The heart in the notification (and the lock screen, the system's media controls and the car): likes the song playing. */
const val LIKE_COMMAND = "app.shelf.LIKE"

val likeCommand = SessionCommand(LIKE_COMMAND, Bundle.EMPTY)

/**
 * The session's buttons beside the usual ones: a heart for the song playing, filled when it's in
 * Favourites. None for a podcast episode, or with nothing playing.
 */
fun likeButtons(track: Track?, liked: Boolean): List<CommandButton> {
    if (track == null || track.isEpisode) return emptyList()
    return listOf(
        CommandButton.Builder(if (liked) CommandButton.ICON_HEART_FILLED else CommandButton.ICON_HEART_UNFILLED)
            .setDisplayName(if (liked) "Remove from Favourites" else "Add to Favourites")
            .setSessionCommand(likeCommand)
            // After Next where there's room for it (the notification, Android 13's controls); else in the overflow.
            .setSlots(CommandButton.SLOT_FORWARD_SECONDARY, CommandButton.SLOT_OVERFLOW)
            .build(),
    )
}
