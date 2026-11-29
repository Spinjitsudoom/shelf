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

    /** Send what's kept with [send], oldest first. Offline again (or signed out) stops and keeps
     * the rest for later; a play the server refuses is dropped. Returns how many were sent. */
    suspend fun flush(send: suspend (trackId: Int, at: Double) -> Unit): Int {
        var sent = 0
        while (true) {
            val next = all().firstOrNull() ?: return sent
            try {
                send(next.first, next.second)
                sent++
            } catch (e: ShelfError.Offline) {
                return sent
            } catch (e: ShelfError.SignedOut) {
                return sent
            } catch (e: ShelfError) {
                // refused (the song's gone, say): drop it
            }
            synchronized(lock) { write(all().drop(1)) }
        }
    }

    private fun write(list: List<Pair<Int, Double>>) = save(list.joinToString("\n") { "${it.first},${it.second}" })

    companion object { const val MAX = 5000 }
}
