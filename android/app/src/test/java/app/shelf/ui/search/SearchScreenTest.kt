package app.shelf.ui.search

import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.data.ShelfApi
import app.shelf.data.Track
import app.shelf.playback.PlayContext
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
class SearchScreenTest {
    @get:Rule val rule = createComposeRule()

    /** A server in memory that answers every search with three songs. */
    private val api = ShelfApi("http://shelf.test/".toHttpUrl(), { "token" }, OkHttpClient.Builder().addInterceptor { chain ->
        val songs = listOf("Ocean Eyes", "Ocean Drive", "Oceans").mapIndexed { i, t ->
            """{"id":${i + 1},"title":"$t","artist":"Band $i","album":"Album $i","albumId":${i + 1},"duration":200}"""
        }
        Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
            .body("""{"tracks":[${songs.joinToString(",")}]}""".toResponseBody("application/json".toMediaType())).build()
    }.build())

    /** A song from search plays on its own, so Autoplay carries on with similar songs, not the other results. */
    @Test fun searchedSongPlaysOnItsOwn() {
        var played: Triple<List<Track>, Int, PlayContext>? = null
        rule.setContent { ShelfTheme { SearchScreen(api, { t, i, c -> played = Triple(t, i, c) }, {}, {}) } }
        rule.onNode(hasSetTextAction()).performTextInput("ocean")
        rule.waitUntil(5000) { rule.onAllNodes(hasText("Ocean Drive")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Ocean Drive").performClick()
        assertEquals(listOf("Ocean Drive"), played!!.first.map { it.title })
        assertEquals(0, played!!.second)
        assertEquals("Search: ocean", played!!.third.label)
    }

    /** A server that finds an artist, a song, someone's public playlist and that person. */
    private val social = ShelfApi("http://shelf.test/".toHttpUrl(), { "token" }, OkHttpClient.Builder().addInterceptor { chain ->
        val body = """{"artists":[{"name":"Arctic Monkeys","albums":1}],
            "tracks":[{"id":1,"title":"Arabella","artist":"Arctic Monkeys","album":"AM","albumId":2,"duration":207}],
            "playlists":[{"id":5,"name":"Monkey business","trackCount":12,"mine":false,"shared":1,"owner":{"id":2,"username":"Etienne"}}],
            "people":[{"id":2,"username":"Etienne","playlists":1}]}"""
        Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
            .body(body.toResponseBody("application/json".toMediaType())).build()
    }.build())

    @Test fun showsPlaylistsAndProfiles() {
        var profile: Int? = null
        var playlist: Int? = null
        rule.setContent { ShelfTheme { SearchScreen(social, { _, _, _ -> }, {}, {}, onPlaylist = { playlist = it }, onProfile = { profile = it }) } }
        rule.onNode(hasSetTextAction()).performTextInput("monk")
        rule.waitUntil(5000) { rule.onAllNodes(hasText("Monkey business")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Top result").assertExists()
        assertEquals(2, rule.onAllNodes(hasText("Profiles")).fetchSemanticsNodes().size) // the chip and the section
        rule.onNodeWithText("Monkey business").performClick()
        assertEquals(5, playlist)
        rule.onAllNodes(hasText("Etienne") and hasClickAction()).onFirst().performClick()
        assertEquals(2, profile)
    }

    @Test fun chipShowsOnlySongs() {
        rule.setContent { ShelfTheme { SearchScreen(social, { _, _, _ -> }, {}, {}) } }
        rule.onNode(hasSetTextAction()).performTextInput("monk")
        rule.waitUntil(5000) { rule.onAllNodes(hasText("Monkey business")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNode(hasText("Songs") and hasClickAction()).performClick()
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Monkey business")).fetchSemanticsNodes().isEmpty() }
        rule.onNodeWithText("Arabella").assertExists()
    }

    @Test fun showsPluginSections() {
        val withSections = ShelfApi("http://shelf.test/".toHttpUrl(), { "token" }, OkHttpClient.Builder().addInterceptor { chain ->
            val body = """{"tracks":[{"id":1,"title":"Arabella","artist":"Arctic Monkeys","album":"AM","albumId":2,"duration":207}],
                "pluginSections":[{"plugin":"bandcamp","title":"On Bandcamp","subtitle":null,"cards":[{"title":"Buy AM","subtitle":"","image":null,"link":null}]}]}"""
            Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
                .body(body.toResponseBody("application/json".toMediaType())).build()
        }.build())
        rule.setContent { ShelfTheme { SearchScreen(withSections, { _, _, _ -> }, {}, {}) } }
        rule.onNode(hasSetTextAction()).performTextInput("am")
        rule.waitUntil(5000) { rule.onAllNodes(hasText("On Bandcamp")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Buy AM").assertExists()
    }
}
