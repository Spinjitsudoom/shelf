package app.shelf.playback

import app.shelf.data.Track

/**
 * Autoplay, as the web app does it: when the queue is about to run out (and repeat is off), add
 * up to 10 similar songs from the library that weren't among the last 200 played.
 */
fun autoplayPick(queueIds: List<Int>, similar: List<Track>, repeatOff: Boolean): List<Track> {
    if (!repeatOff) return emptyList()
    val recent = queueIds.takeLast(200).toSet()
    return similar.filter { it.id !in recent }.distinctBy { it.id }.take(10)
}

/** A song in the queue, as Autoplay sees it: whether Autoplay added it, and whether it's a podcast episode. */
data class QueueSong(val id: Int, val autoplay: Boolean, val episode: Boolean)

/** What the server matches Autoplay's next songs to (see the server's /api/tracks/{id}/similar):
 * [anchor] the last songs you chose yourself, [trail] the last ones played, [queued] what's in the queue. */
data class AutoplayContext(val anchor: List<Int>, val trail: List<Int>, val queued: List<Int>)

/** The context from the queue, with [current] the index of the song playing: anchor is the last 3
 * songs you chose (not Autoplay's) up to it, trail the last 4 up to it, queued the last 200. Episodes
 * are left out of anchor and trail: songs follow songs. */
fun autoplayContext(items: List<QueueSong>, current: Int): AutoplayContext {
    val sofar = items.take(current + 1).filter { !it.episode }
    return AutoplayContext(
        anchor = sofar.filter { !it.autoplay }.takeLast(3).map { it.id },
        trail = sofar.takeLast(4).map { it.id },
        queued = items.takeLast(200).map { it.id },
    )
}
