package app.shelf.ui.browse

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class TilesTest {
    @Test fun whiteTextStaysReadable() {
        for (hex in listOf("#ffffff", "#f3c64a", "#9cd3ff", "#2c4fd0", "#000000", "#d8d1c0")) {
            assertTrue(hex, Tiles.contrast(Tiles.color(hex, "Rock"), 0xffffff) >= 4.5)
        }
        assertEquals(0x2c4fd0, Tiles.color("#2c4fd0", "x")) // dark enough already: kept
    }

    @Test fun noColourGivesASteadyOneFromTheName() {
        assertEquals(Tiles.color(null, "Rock"), Tiles.color("nonsense", "Rock"))
        assertNotEquals(Tiles.color(null, "Rock"), Tiles.color(null, "Jazz"))
        assertTrue(Tiles.contrast(Tiles.color(null, "Jazz"), 0xffffff) >= 4.5)
    }

    @Test fun sameColoursAsTheWeb() {
        // tiles.js gives these for the same input (tests/js/tiles.test.mjs keeps them in step).
        assertEquals(0x2c4fd0, Tiles.color("#2c4fd0", "Albums"))
        assertEquals(0x886f29, Tiles.color("#f3c64a", "Rock"))
        assertEquals(0x853279, Tiles.color(null, "Rock"))
        assertEquals(0x2e7a74, Tiles.color(null, "Jazz"))
        assertEquals(0x6f6f6f, Tiles.color("#ffffff", "x"))
    }
}
