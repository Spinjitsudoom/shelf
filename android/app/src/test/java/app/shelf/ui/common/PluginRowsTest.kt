package app.shelf.ui.common

import androidx.compose.foundation.layout.Column
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.data.HomeRow
import app.shelf.data.PluginCard
import app.shelf.data.Track
import app.shelf.ui.theme.ShelfTheme
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PluginRowsTest {
    @get:Rule val rule = createComposeRule()

    private val hurt = Track(7, "Hurt", "Johnny Cash", albumId = 3)
    private val songs = HomeRow("plugin:sotd:Song of the day", "plugin", "Song of the day", plugin = "sotd", songs = listOf(hurt))
    private val cards = HomeRow("plugin:x:Cards", "plugin", "Picks", plugin = "x", cards = listOf(
        PluginCard("To the album", link = mapOf("album" to JsonPrimitive(3))),
        PluginCard("x".repeat(200), subtitle = "no picture, a long name"),
    ))

    @Test fun drawsRowsAndFollowsLinks() {
        var album: Int? = null
        var played: Track? = null
        val links = PluginLinks(onPlay = { t, _, _ -> played = t.single() }, onAlbum = { album = it }, onArtist = {}, onPlaylist = {},
            onPage = { _, _ -> }, onRoute = { _, _ -> })
        rule.setContent { ShelfTheme { Column { PluginRow(songs, { _, _, _ -> null }, links); PluginRow(cards, { _, _, _ -> null }, links) } } }
        rule.onNodeWithText("Song of the day").assertExists()
        rule.onNodeWithText("Picks").assertExists()
        rule.onNodeWithText("To the album").performClick()
        assertEquals(3, album)
        rule.onNodeWithText("Hurt").performClick()
        assertEquals(7, played?.id)
        rule.onNodeWithText("no picture, a long name").assertExists()
    }

    @Test fun pageButtonRunsAPluginsEntry() {
        var ran: Triple<String, String, Int?>? = null
        val menus = PluginMenus(mapOf("album" to listOf(app.shelf.data.PluginAction("p", "shout", "Shout about it"))),
            run = { a, on, id, _ -> ran = Triple(a.action, on, id) })
        rule.setContent { ShelfTheme { androidx.compose.runtime.CompositionLocalProvider(LocalPluginMenus provides menus) {
            Column { PluginActionsButton("album", id = 3); PluginActionsButton("playlist", id = 4) } } } }
        rule.onNodeWithContentDescription("Plugins").performClick()  // only the album has entries: one button
        rule.onNodeWithText("Shout about it").performClick()
        assertEquals(Triple("shout", "album", 3), ran)
    }
}
