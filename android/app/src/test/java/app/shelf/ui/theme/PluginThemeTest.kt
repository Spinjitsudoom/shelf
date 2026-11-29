package app.shelf.ui.theme

import androidx.compose.ui.graphics.Color
import app.shelf.data.PluginAction
import app.shelf.ui.common.pluginMenuItems
import org.junit.Assert.assertEquals
import org.junit.Test

class PluginThemeTest {
    @Test fun aThemeReplacesTheColoursItGives() {
        val c = ShelfColors.from(mapOf("tray" to "#0b0d14", "accent" to "#9b8cff", "ink" to "not a colour"), ShelfColors.Dark)
        assertEquals(Color(0xff0b0d14), c.tray)
        assertEquals(Color(0xff9b8cff), c.cobalt)
        assertEquals(ShelfColors.Dark.ink, c.ink)  // a bad colour keeps Shelf's own
        assertEquals(ShelfColors.Dark.sleeve, c.sleeve)  // and so does one it doesn't give
        assertEquals(true, c.dark)
    }

    @Test fun pluginActionsBecomeMenuEntries() {
        val ran = mutableListOf<String>()
        val items = pluginMenuItems(listOf(PluginAction("discord", "share", "Share to Discord"))) { ran += it.action }
        assertEquals(listOf("Share to Discord"), items.map { it.label })
        items.single().run()
        assertEquals(listOf("share"), ran)
    }
}
