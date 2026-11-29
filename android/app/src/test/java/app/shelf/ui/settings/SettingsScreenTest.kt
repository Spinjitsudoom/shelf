package app.shelf.ui.settings

import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performScrollToNode
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.shelf.AppContainer
import app.shelf.ui.theme.ShelfTheme
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SettingsScreenTest {
    @get:Rule val rule = createComposeRule()

    /** The same groups, in the same order, as Settings on the web; the phone-only ones say so. */
    @Test fun groupsAsOnTheWeb() {
        val c = AppContainer(ApplicationProvider.getApplicationContext())
        rule.setContent { ShelfTheme { SettingsScreen(c, "1.0", {}, {}, {}) } }
        val groups = listOf("Account", "Privacy and sharing", "Connected apps", "Audio quality", "Playback", "Sound", "Downloads", "Display", "This device", "Plugins", "About")
        val tops = groups.map { g ->
            rule.onNodeWithTag("settings").performScrollToNode(hasText(g))
            rule.onNodeWithTag("group-$g").fetchSemanticsNode().positionInRoot.y to g
        }
        // each group comes after the one before it (scrolling moves them, so compare one pair at a time)
        for (i in 1 until groups.size) {
            rule.onNodeWithTag("settings").performScrollToNode(hasText(groups[i]))
            val before = rule.onNodeWithTag("group-${groups[i - 1]}").fetchSemanticsNode().positionInRoot.y
            val after = rule.onNodeWithTag("group-${groups[i]}").fetchSemanticsNode().positionInRoot.y
            assertTrue("${groups[i - 1]} before ${groups[i]}", before < after)
        }
        assertTrue(tops.size == groups.size)
        rule.onNodeWithTag("settings").performScrollToNode(hasText("Playback"))
        rule.onNodeWithTag("scope-Playback", useUnmergedTree = true).assertExists()
    }
}
