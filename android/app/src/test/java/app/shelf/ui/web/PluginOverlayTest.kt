package app.shelf.ui.web

import app.shelf.ui.Routes
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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

    @Test fun theFrameHostPageCarriesPluginPageSlotAndItem() {
        val u = frameUrl("http://192.168.1.20:4533", "flip-side", "fx/a b.html", "panel", buildJsonObject { put("id", 3) }).toHttpUrl()
        assertEquals("/plugin-frame.html", u.encodedPath)
        assertEquals("flip-side", u.queryParameter("plugin"))
        assertEquals("fx/a b.html", u.queryParameter("page"))
        assertEquals("panel", u.queryParameter("slot"))
        assertEquals("""{"id":3}""", u.queryParameter("item"))
        assertEquals(null, u.queryParameter("kind"))
        assertEquals("album", frameUrl("http://h:1", "x", "", "panel", null, "album").toHttpUrl().queryParameter("kind"))
        assertEquals(null, frameUrl("http://h:1", "x", "", "overlay", null, "album").toHttpUrl().queryParameter("kind"))
        val o = frameUrl("https://shelf.example/music/", "x", "", "overlay", null).toHttpUrl()
        assertEquals("/music/plugin-frame.html", o.encodedPath)
        assertEquals("index.html", o.queryParameter("page"))
        assertEquals(null, o.queryParameter("item"))
    }

    /** ShelfHost is given only to pages from exactly the server's origin: never to a sealed (opaque-origin) frame. */
    @Test fun shelfHostIsForTheServersOriginOnly() {
        assertEquals("http://192.168.1.20:4533", originRule("http://192.168.1.20:4533"))
        assertEquals("https://shelf.example", originRule("https://shelf.example/music/"))
        assertEquals("http://shelf.local", originRule("http://shelf.local:80"))
        assertEquals("https://h.example:8443", originRule("https://H.example:8443"))
        assertEquals("http://[::1]:4533", originRule("http://[::1]:4533"))
        assertEquals(null, originRule("not a server"))
    }

    /** A server from before the frame host page answers 404 for it: say so, rather than show "Not Found". */
    @Test fun aMissingHostPageMeansAnOlderServer() {
        assertEquals(NEEDS_NEWER_SERVER, frameFailure(mainFrame = true, status = 404))
        assertEquals(FRAME_FAILED, frameFailure(mainFrame = true, status = 500))
        assertEquals(FRAME_FAILED, frameFailure(mainFrame = true, status = null))  // couldn't connect at all
        // the plugin's own page inside (or a file of it) is bridge.js's to handle
        assertEquals(null, frameFailure(mainFrame = false, status = 404))
        assertEquals(null, frameFailure(mainFrame = false, status = null))
    }

    /** The app's sign-in carries the attributes the server gives it: never readable by a page's script. */
    @Test fun theSessionCookieMatchesTheServers() {
        assertEquals("shelf_session=t0k; path=/; SameSite=Lax; HttpOnly", sessionCookie("http://192.168.1.20:4533", "t0k"))
        assertEquals("shelf_session=t0k; path=/; SameSite=Lax; HttpOnly; Secure", sessionCookie("https://shelf.example/music/", "t0k"))
    }

    @Test fun theFrameNeverNavigatesAway() {
        val s = "http://192.168.1.20:4533"
        // the host page itself, and the plugin's own signed pages inside it
        assertTrue(mayLoad(s, "flip-side", "$s/plugin-frame.html?plugin=flip-side&page=index.html&slot=page", mainFrame = true))
        assertTrue(mayLoad(s, "flip-side", "$s/plugins/flip-side/~abc123/index.html", mainFrame = false))
        assertTrue(mayLoad(s, "flip-side", "about:blank", mainFrame = false))
        // the whole view away: anywhere else, even on the same server
        assertFalse(mayLoad(s, "flip-side", "$s/plugins/flip-side/~abc123/index.html", mainFrame = true))
        assertFalse(mayLoad(s, "flip-side", "$s/", mainFrame = true))
        // the host page, but for another plugin (or none)
        assertFalse(mayLoad(s, "flip-side", "$s/plugin-frame.html?plugin=other&page=index.html&slot=page", mainFrame = true))
        assertFalse(mayLoad(s, "flip-side", "$s/plugin-frame.html?page=index.html", mainFrame = true))
        assertFalse(mayLoad(s, "flip-side", "https://evil.example/plugin-frame.html", mainFrame = true))
        assertFalse(mayLoad(s, "flip-side", "about:blank", mainFrame = true))
        // a frame to another site, another plugin, or Shelf's own pages
        assertFalse(mayLoad(s, "flip-side", "https://evil.example/x.html", mainFrame = false))
        assertFalse(mayLoad(s, "flip-side", "$s/plugins/other/~abc123/index.html", mainFrame = false))
        assertFalse(mayLoad(s, "flip-side", "$s/plugins/flip-side/index.html", mainFrame = false))
        assertFalse(mayLoad(s, "flip-side", "$s/api/me", mainFrame = false))
        assertFalse(mayLoad(s, "flip-side", "http://192.168.1.20:9999/plugins/flip-side/~a/index.html", mainFrame = false))
        assertFalse(mayLoad(s, "flip-side", "intent://x#Intent;end", mainFrame = false))
        assertFalse(mayLoad(s, "flip-side", "javascript:alert(1)", mainFrame = false))
        assertFalse(mayLoad(s, "flip-side", "not a url", mainFrame = false))
        // under a path
        assertTrue(mayLoad("https://h.example/music", "x", "https://h.example/music/plugin-frame.html?plugin=x", mainFrame = true))
        assertFalse(mayLoad("https://h.example/music", "x", "https://h.example/plugin-frame.html?plugin=x", mainFrame = true))
    }
}
