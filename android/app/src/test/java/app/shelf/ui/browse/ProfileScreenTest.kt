package app.shelf.ui.browse

import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.data.ShelfApi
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
class ProfileScreenTest {
    @get:Rule val rule = createComposeRule()

    private fun server(body: String) = ShelfApi("http://shelf.test/".toHttpUrl(), { "token" }, OkHttpClient.Builder().addInterceptor { chain ->
        Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
            .body(body.toResponseBody("application/json".toMediaType())).build()
    }.build())

    @Test fun profileShowsPlaylistsAndTopSongs() {
        val api = server("""{"id":2,"username":"Etienne","isMe":false,"sharesListening":true,"canBlend":true,
            "playlists":[{"id":5,"name":"Monkey business","trackCount":12,"mine":false,"shared":1}],
            "topArtists":[{"name":"3 Doors Down"}],
            "topTracks":[{"id":7,"title":"Pages","artist":"3 Doors Down","album":"3 Doors Down","albumId":1,"duration":227.0}]}""")
        var playlist: Int? = null
        var blend: Int? = null
        rule.setContent { ShelfTheme { ProfileScreen(2, api, { _, _, _ -> }, { playlist = it }, {}, { blend = it }, {}, SignedOutHandler {}) } }
        rule.waitUntil(5000) { rule.onAllNodes(hasText("Etienne")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Pages").assertExists()
        rule.onNodeWithText("3 Doors Down", substring = false).assertExists()
        rule.onNodeWithText("Make a Blend").performClick()
        assertEquals(2, blend)
        rule.onNodeWithText("Monkey business").performClick()
        assertEquals(5, playlist)
    }

    @Test fun emptyProfileSaysSo() {
        val api = server("""{"id":3,"username":"Sam","sharesListening":false}""")
        rule.setContent { ShelfTheme { ProfileScreen(3, api, { _, _, _ -> }, {}, {}, {}, {}, SignedOutHandler {}) } }
        rule.waitUntil(5000) { rule.onAllNodes(hasText("Sam")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Sam hasn’t shared anything yet", substring = true).assertExists()
    }
}
