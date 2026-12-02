package app.shelf.playback

import app.shelf.data.ShelfError

/**
 * Listens made while the server can't be reached (playing downloads, no signal), kept on the
 * phone with when they happened and sent once it's back, oldest first, as the web app does
 * (offline.js queuePlay/flushPlays). The server takes them up to 60 days back.
 *
 * Kept as text lines "trackId,at" in the phone's preferences ([load]/[save]).
 */
class PlayOutbox(private val load: () -> String, private val save: (String) -> Unit) {
    private val lock = Any()

    fun all(): List<Pair<Int, Double>> = synchronized(lock) {
        load().lineSequence().mapNotNull { line ->
            val (id, at) = line.split(',').takeIf { it.size == 2 } ?: return@mapNotNull null
            (id.toIntOrNull() ?: return@mapNotNull null) to (at.toDoubleOrNull() ?: return@mapNotNull null)
        }.toList()
    }

    fun add(trackId: Int, at: Double) = synchronized(lock) {
        // A few thousand is weeks of offline listening; past that, the oldest go.
        write((all() + (trackId to at)).takeLast(MAX))
    }

    /** Send what's kept with [send], oldest first. Anything [keepForLater] keeps (offline, signed
     * out, trouble on the way) stops and keeps the rest for later; a play the server refuses for
     * good is dropped. Returns how many were sent. */
    suspend fun flush(send: suspend (trackId: Int, at: Double) -> Unit): Int {
        var sent = 0
        while (true) {
            val next = all().firstOrNull() ?: return sent
            try {
                send(next.first, next.second)
                sent++
            } catch (e: ShelfError) {
                if (keepForLater(e)) return sent
                // refused for good (the song's gone, say): drop it
            }
            synchronized(lock) { write(all().drop(1)) }
        }
    }

    private fun write(list: List<Pair<Int, Double>>) = save(list.joinToString("\n") { "${it.first},${it.second}" })

    companion object { const val MAX = 5000 }
}

/**
 * Whether a listen that couldn't be sent is kept to send later. Only the server's own "no" for
 * good goes: the song isn't there any more (404) or the play can't be taken (422). Anything else
 * (no connection, signed out, a server or proxy error: some mobile networks put plain-http
 * requests through a proxy that turns them away) is kept, so a listen is never lost to a bad
 * moment on the way.
 */
fun keepForLater(e: Throwable): Boolean = !(e is ShelfError.Server && e.code in setOf(404, 422))
