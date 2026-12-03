package app.shelf.playback

import app.shelf.data.ShelfError

/**
 * Listens made while the server can't be reached (playing downloads, no signal), kept on the
 * phone with when they happened and sent once it's back, oldest first, as the web app does
 * (offline.js queuePlay/flushPlays). The server takes them up to 60 days back.
 *
 * Kept as text lines "trackId,at" in the phone's preferences ([load]/[save]), with ",1" after a
 * listen made in a private session (lines kept by older apps have no third field: not private).
 */
class PlayOutbox(private val load: () -> String, private val save: (String) -> Unit) {
    private val lock = Any()

    fun all(): List<Kept> = synchronized(lock) {
        load().lineSequence().mapNotNull { line ->
            val parts = line.split(',').takeIf { it.size in 2..3 } ?: return@mapNotNull null
            Kept(parts[0].toIntOrNull() ?: return@mapNotNull null, parts[1].toDoubleOrNull() ?: return@mapNotNull null,
                parts.getOrNull(2) == "1")
        }.toList()
    }

    fun add(trackId: Int, at: Double, private: Boolean = false) = synchronized(lock) {
        // A few thousand is weeks of offline listening; past that, the oldest go.
        write((all() + Kept(trackId, at, private)).takeLast(MAX))
    }

    /** Send what's kept with [send], oldest first. Anything [keepForLater] keeps (offline, signed
     * out, trouble on the way) stops and keeps the rest for later; a play the server refuses for
     * good is dropped. Returns how many were sent. */
    suspend fun flush(send: suspend (trackId: Int, at: Double, private: Boolean) -> Unit): Int {
        var sent = 0
        while (true) {
            val next = all().firstOrNull() ?: return sent
            try {
                send(next.trackId, next.at, next.private)
                sent++
            } catch (e: ShelfError) {
                if (keepForLater(e)) return sent
                // refused for good (the song's gone, say): drop it
            }
            synchronized(lock) { write(all().drop(1)) }
        }
    }

    private fun write(list: List<Kept>) =
        save(list.joinToString("\n") { "${it.trackId},${it.at}${if (it.private) ",1" else ""}" })

    companion object { const val MAX = 5000 }
}

/** A listen kept for later: the song, when (seconds since 1970), and whether it was in a private session. */
data class Kept(val trackId: Int, val at: Double, val private: Boolean = false)

/**
 * Whether to send a listen or skip at all: one from a private session goes only to a server that keeps
 * it private ([takesPrivate]); an older server would make it public, so then nothing is sent (as
 * before). Anything else goes without asking.
 */
suspend fun shouldSend(private: Boolean, takesPrivate: suspend () -> Boolean): Boolean = !private || takesPrivate()

/**
 * Whether a listen that couldn't be sent is kept to send later. Only the server's own "no" for
 * good goes: the song isn't there any more (404) or the play can't be taken (422). Anything else
 * (no connection, signed out, a server or proxy error: some mobile networks put plain-http
 * requests through a proxy that turns them away) is kept, so a listen is never lost to a bad
 * moment on the way.
 */
fun keepForLater(e: Throwable): Boolean = !(e is ShelfError.Server && e.code in setOf(404, 422))
