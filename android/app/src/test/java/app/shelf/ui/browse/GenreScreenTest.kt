package app.shelf.ui.browse

import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.data.ShelfApi
import app.shelf.data.Track
import app.shelf.playback.PlayContext
import app.shelf.ui.SignedOutHandler
import app.shelf.ui.theme.ShelfTheme
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class GenreScreenTest {
    @get:Rule val rule = createComposeRule()

    private fun song(id: Int, title: String) = """{"id":$id,"title":"$title","artist":"Iron","album":"Iron Album","albumId":1,"duration":200}"""

    /** A server whose Rock page has a mix, an artist, an album, two songs, its 80s and Metal near it. */
    private val requested = mutableListOf<String>()
    private val api = ShelfApi("http://shelf.test/".toHttpUrl(), { "token" }, OkHttpClient.Builder().addInterceptor { chain ->
        val url = chain.request().url
        requested += url.encodedPath + (url.encodedQuery?.let { "?$it" } ?: "")
        val body = """{"kind":"Genre","title":"Rock","genre":"rock","songs":21,"color":"#884422",
            "mixes":[{"key":"g.mix.0.cm9jaw","name":"Rock Mix","description":"The rock you play most","kind":"daily"}],
            "artists":[{"name":"Iron","coverAlbumId":1}],
            "albums":[{"id":1,"title":"Iron Album","artist":"Iron","year":1985}],
            "tracks":[${song(1, "Forge")},${song(2, "Anvil")}],
            "slices":[{"genre":"rock","decade":1980,"name":"80s Rock","songs":21}],
            "near":[{"genre":"metal","name":"Metal","songs":21}],
            "shuffle":[${song(2, "Anvil")},${song(1, "Forge")},${song(3, "Rivet")}]}"""
        Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
            .body(body.toResponseBody("application/json".toMediaType())).build()
    }.build())

    private fun show(onPlay: (List<Track>, Int, PlayContext) -> Unit = { _, _, _ -> }, onOpen: (String) -> Unit = {}, onMix: (String) -> Unit = {}) {
        rule.setContent {
            ShelfTheme {
                GenreScreen("rock", null, api, FakeLibrary(), onPlay, onMix, {}, {}, onOpen, {}, SignedOutHandler {})
            }
        }
        rule.waitUntil(5000) { rule.onAllNodes(hasText("Mixes from your rock")).fetchSemanticsNodes().isNotEmpty() }
    }

    @Test fun asksForTheGenreAndShowsItsRows() {
        show()
        assertEquals("/api/browse/page?genre=rock", requested.first())
        rule.onNodeWithText("Rock Mix").assertExists()
        rule.onNodeWithText("Top rock artists").assertExists()
        rule.onNodeWithTag("genre-page").performScrollToNode(hasText("Top rock songs"))
        rule.onNodeWithText("Forge").assertExists()
    }

    @Test fun shufflePlaysTheShuffledSongs() {
        var played: Triple<List<Track>, Int, PlayContext>? = null
        show(onPlay = { t, i, c -> played = Triple(t, i, c) })
        rule.onNodeWithText("Shuffle").performClick()
        assertEquals(listOf("Anvil", "Forge", "Rivet"), played!!.first.map { it.title })
        assertEquals("Rock", played!!.third.label)
    }

    @Test fun mixCardOpensTheMix() {
        var opened: String? = null
        show(onMix = { opened = it })
        rule.onNodeWithText("Rock Mix").performClick()
        assertEquals("g.mix.0.cm9jaw", opened)
    }

    @Test fun decadeAndNearTilesOpenTheirPages() {
        val opened = mutableListOf<String>()
        show(onOpen = { opened += it })
        rule.onNodeWithTag("genre-page").performScrollToNode(hasText("80s Rock"))
        rule.onNodeWithText("80s Rock").performClick()
        rule.onNodeWithTag("genre-page").performScrollToNode(hasText("Metal"))
        rule.onNodeWithText("Metal").performClick()
        assertEquals(listOf("genre/rock?decade=1980", "genre/metal"), opened)
    }
}
