package app.shelf.ui.settings

import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.data.PluginField
import app.shelf.data.PluginInfo
import app.shelf.ui.theme.ShelfTheme
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PluginSettingsTest {
    @get:Rule val rule = createComposeRule()

    private val discord = PluginInfo("discord", "Post to my Discord channel", summary = "Posts what you play.", whatItUses = "Songs you play.",
        on = false, settings = listOf(
            PluginField("url", "Your webhook", "secret"),
            PluginField("days", "Days", "number", default = JsonPrimitive(30), unit = "days"),
            PluginField("loud", "Say the album", "switch"),
        ), values = mapOf("url" to JsonPrimitive(""), "days" to JsonPrimitive(30), "loud" to JsonPrimitive(false)), set = mapOf("url" to true))

    @Test fun nothingInstalledSaysSo() {
        rule.setContent { ShelfTheme { PluginSettings(load = { emptyList() }, save = { _, _, _ -> error("no") }, onPage = { _, _ -> }) } }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("No plugins yet")).fetchSemanticsNodes().isNotEmpty() }
    }

    @Test fun aFailedLoadSaysSo() {
        rule.setContent { ShelfTheme { PluginSettings(load = { throw app.shelf.data.ShelfError.Offline() }, save = { _, _, _ -> error("no") }, onPage = { _, _ -> }) } }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Couldn’t load plugins", substring = true)).fetchSemanticsNodes().isNotEmpty() }
    }

    @Test fun showsItsPictureAndTags() {
        val asked = mutableListOf<String>()
        val withIcon = discord.copy(icon = "/api/plugin-icons/discord?v=1.0.0", tags = listOf("sharing", "discord"))
        val without = PluginInfo("plain", "Plain", summary = "No picture.", tags = listOf("home"))
        rule.setContent {
            ShelfTheme {
                PluginSettings(load = { listOf(withIcon, without) }, save = { _, _, _ -> error("no") }, onPage = { _, _ -> },
                    address = { path -> asked += path; "https://shelf.test$path" })
            }
        }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Post to my Discord channel")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithTag("plugin-icon-discord").assertExists()
        rule.onNodeWithTag("plugin-icon-plain").assertDoesNotExist()  // no icon: no picture
        rule.onNodeWithText("sharing").assertExists()
        rule.onNodeWithText("discord").assertExists()
        rule.onNodeWithText("home").assertExists()
        assertTrue("a picture on the server goes through address()", "/api/plugin-icons/discord?v=1.0.0" in asked)
    }

    @Test fun turnOnAsksThenAllows() {
        val net = app.shelf.data.PluginPermission("network", "Talk to services on the internet.")
        var approved: Triple<String, Boolean?, List<String>>? = null
        rule.setContent {
            ShelfTheme {
                PluginSettings(load = { listOf(discord) },
                    save = { _, _, _ -> throw app.shelf.data.ShelfError.PluginNeedsApproval(listOf(net)) },
                    approve = { id, on, names -> approved = Triple(id, on, names); discord.copy(on = true) }, onPage = { _, _ -> })
            }
        }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Post to my Discord channel")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithTag("plugin-on-discord").performClick()
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Turn on Post to my Discord channel?")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Talk to services on the internet.").assertExists()
        rule.onNodeWithText("Cancel").assertExists()
        rule.onNodeWithTag("plugin-allow").performClick()
        rule.waitUntil(3000) { approved != null }
        assertEquals(Triple("discord", true as Boolean?, listOf("network")), approved)
    }

    /** Like the web's rows: what it may do, under its name (the legacy note instead, for one made before permissions). */
    @Test fun itCanListsItsPermissions() {
        val perms = listOf(app.shelf.data.PluginPermission("history", "See what you've played"),
            app.shelf.data.PluginPermission("network", "Talk to services on the internet"))
        rule.setContent {
            ShelfTheme { PluginSettings(load = { listOf(discord.copy(permissions = perms)) }, save = { _, _, _ -> error("no") },
                approve = { _, _, _ -> error("no") }, onPage = { _, _ -> }) }
        }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Post to my Discord channel")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("It can: See what you've played · Talk to services on the internet").assertExists()
    }

    @Test fun wantsRowAndLegacyNote() {
        val p = discord.copy(on = true, legacy = true, wants = listOf(app.shelf.data.PluginPermission("playback", "Control playback.")))
        var approved: List<String>? = null
        rule.setContent {
            ShelfTheme { PluginSettings(load = { listOf(p) }, save = { _, _, _ -> error("no") },
                approve = { _, on, names -> assertEquals(null, on); approved = names; p.copy(wants = emptyList()) }, onPage = { _, _ -> }) }
        }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Post to my Discord channel")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Made before permissions: it can do everything plugins could before Shelf 1.4.").assertExists()
        rule.onNodeWithText("Post to my Discord channel wants to: Control playback.").assertExists()
        rule.onNodeWithTag("plugin-allow-more-discord").performClick()
        rule.onNodeWithTag("plugin-allow").performClick()
        rule.waitUntil(3000) { approved != null }
        assertEquals(listOf("playback"), approved)
    }

    @Test fun turnOnAndSave() {
        val sent = mutableListOf<Triple<String, Boolean?, Map<String, JsonElement>?>>()
        var current = discord
        rule.setContent {
            ShelfTheme {
                PluginSettings(load = { listOf(current) }, save = { id, on, values ->
                    sent += Triple(id, on, values)
                    current = current.copy(on = on ?: current.on); current
                }, onPage = { _, _ -> })
            }
        }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Post to my Discord channel")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithTag("plugin-on-discord").performClick()
        rule.waitUntil(3000) { sent.isNotEmpty() }
        assertEquals(Triple("discord", true, null), sent.first())
        // the form: the saved secret isn't shown, only that there is one
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Saved: type to change it")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithTag("plugin-field-days").performTextReplacement("12")
        rule.onNodeWithText("Save").performClick()
        rule.waitUntil(3000) { sent.size == 2 }
        val values = sent[1].third!!
        assertEquals("12", (values["days"] as JsonPrimitive).content.removeSuffix(".0"))
        assertTrue("an untouched secret isn't sent back", (values["url"] as JsonPrimitive).content.isEmpty())
    }

    @Test fun aThemeSaysWhereToPickIt() {
        val midnight = PluginInfo("midnight", "Midnight theme", personal = false, theme = true)
        val lyrics = PluginInfo("lyrics-ovh", "Lyrics", personal = false)
        rule.setContent { ShelfTheme { PluginSettings(load = { listOf(midnight, lyrics) }, save = { _, _, _ -> error("no") }, onPage = { _, _ -> }) } }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Pick it in Display")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNode(hasText("On for everyone")).assertExists()
    }

    @Test fun storePluginsAreRemovedNotSwitched() {
        val hello = PluginInfo("hello", "Hello", personal = true, on = true, source = "store")
        val lyrics = PluginInfo("lyrics-ovh", "Lyrics", personal = false, source = "store", everyone = true)
        val removed = mutableListOf<String>()
        var opened = false
        rule.setContent { ShelfTheme { PluginSettings(load = { listOf(hello, lyrics) }, save = { _, _, _ -> error("no") }, onPage = { _, _ -> },
            remove = { removed += it }, onStore = { opened = true }) } }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Hello")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithTag("plugin-on-hello").assertDoesNotExist()  // no switch: installed in the store, removed here
        rule.onNodeWithTag("plugin-remove-lyrics-ovh").assertDoesNotExist()  // on for everyone: an admin's
        rule.onNodeWithTag("plugin-store").performClick()
        assertTrue(opened)
        rule.onNodeWithTag("plugin-remove-hello").performClick()
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Hello")).fetchSemanticsNodes().isEmpty() }
        assertEquals(listOf("hello"), removed)
    }

    @Test fun nothingYetOffersTheStore() {
        var opened = false
        rule.setContent { ShelfTheme { PluginSettings(load = { emptyList() }, save = { _, _, _ -> error("no") }, onPage = { _, _ -> },
            onStore = { opened = true }) } }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("No plugins yet")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithTag("plugin-store").performClick()
        assertTrue(opened)
    }

    /** A panel hidden with "Hide on albums" comes back from here, on every device. */
    @Test fun hiddenPanelsShowAgain() {
        val liner = PluginInfo("liner", "Liner notes", summary = "Notes for albums.", on = true)
        var shown: Pair<String, String>? = null
        rule.setContent {
            ShelfTheme {
                PluginSettings(load = { listOf(liner) }, save = { _, _, _ -> error("no") }, onPage = { _, _ -> },
                    hiddenPanels = { listOf(app.shelf.data.HiddenPanel("liner", "album"), app.shelf.data.HiddenPanel("liner", "now_playing"),
                        app.shelf.data.HiddenPanel("gone", "album")) },
                    showPanel = { p, k -> shown = p to k })
            }
        }
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Hidden on albums")).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Hidden on Now Playing").assertExists()
        rule.onNodeWithTag("plugin-show-liner-album").performClick()
        rule.waitUntil(3000) { shown != null }
        assertEquals("liner" to "album", shown)
        rule.waitUntil(3000) { rule.onAllNodes(hasText("Hidden on albums")).fetchSemanticsNodes().isEmpty() }
        rule.onNodeWithText("Hidden on Now Playing").assertExists()
    }
}
