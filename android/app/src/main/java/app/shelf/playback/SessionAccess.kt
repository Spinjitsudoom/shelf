package app.shelf.playback

import android.os.Bundle
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSession.ConnectionResult
import androidx.media3.session.SessionCommand

/**
 * What a controller may do with the session: everything a player does, the heart (the
 * notification, the system's controls, the car), and for this app's own screens the shuffle
 * mode too. [own] is whether the controller is this app.
 *
 * Built from Media3's defaults, never from super.onConnect: in Media3 1.11 that is a placeholder
 * with no commands at all (only recognised when returned untouched), and copying it left every
 * controller without Play (2026-12-05: nothing the owner picked would play).
 */
fun acceptController(session: MediaSession, own: Boolean): ConnectionResult {
    val defaults = if (session is MediaLibraryService.MediaLibrarySession) ConnectionResult.DEFAULT_SESSION_AND_LIBRARY_COMMANDS
        else ConnectionResult.DEFAULT_SESSION_COMMANDS
    val commands = defaults.buildUpon().add(likeCommand)
    if (own) commands.add(SessionCommand(SHUFFLE_MODE_COMMAND, Bundle.EMPTY))
    return ConnectionResult.AcceptedResultBuilder(session)
        .setAvailableSessionCommands(commands.build())
        .setAvailablePlayerCommands(ConnectionResult.DEFAULT_PLAYER_COMMANDS)
        .build()
}
