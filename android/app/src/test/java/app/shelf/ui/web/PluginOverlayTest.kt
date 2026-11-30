package app.shelf.ui.web

import app.shelf.ui.Routes
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class PluginOverlayTest {
    @Test fun pluginFilesAreEncodedPartByPart() {
        assertEquals("plugins/flip-side/overlay.html", Routes.pluginFile("flip-side", "overlay.html"))
        assertEquals("plugins/flip-side/fx/a%20b.html", Routes.pluginFile("flip-side", "/fx/a b.html"))
        assertEquals("plugins/x/index.html", Routes.pluginFile("x", ""))
    }

    @Test fun theWrapperFramesThePageAndPassesDoneOn() {
        val html = overlayWrapper("plugins/flip-side/overlay.html")
        assertTrue(html.contains("""<iframe src="/plugins/flip-side/overlay.html""""))
        assertTrue(html.contains("background:transparent"))
        assertTrue(html.contains("e.data===\"shelf:overlay-done\")ShelfOverlay.done()"))
        // only the framed page may end it
        assertTrue(html.contains("e.source===document.querySelector(\"iframe\").contentWindow"))
    }

    @Test fun aQuoteCantLeaveTheSrc() {
        assertTrue(!overlayWrapper("plugins/x/a\"b.html").contains("a\"b"))
    }
}
