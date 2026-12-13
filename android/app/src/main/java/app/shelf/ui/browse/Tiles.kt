package app.shelf.ui.browse

import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow

/** Browse all's tile colours (as the web's tiles.js): the album's colour, darkened until white
 *  text on it reads (4.5:1), or a steady colour from the name when there's none. */
object Tiles {
    private fun channel(v: Int): Double { val c = v / 255.0; return if (c <= 0.03928) c / 12.92 else ((c + 0.055) / 1.055).pow(2.4) }
    private fun lum(rgb: Int) = 0.2126 * channel(rgb shr 16 and 255) + 0.7152 * channel(rgb shr 8 and 255) + 0.0722 * channel(rgb and 255)

    /** WCAG contrast between two 0xRRGGBB colours. */
    fun contrast(a: Int, b: Int): Double { val x = lum(a); val y = lum(b); return (max(x, y) + 0.05) / (min(x, y) + 0.05) }

    private fun parse(hex: String?): Int? = hex?.takeIf { Regex("^#[0-9a-fA-F]{6}$").matches(it) }?.substring(1)?.toInt(16)

    private fun fromName(name: String): Int {
        var h = 0L
        name.codePoints().forEach { h = (h * 31 + it) and 0xffffffffL }
        val hue = (h % 360).toDouble(); val s = 0.45; val l = 0.36
        val a = s * min(l, 1 - l)
        fun f(n: Int): Int { val k = (n + hue / 30) % 12; return Math.round((l - a * max(-1.0, min(min(k - 3, 9 - k), 1.0))) * 255).toInt() }
        return (f(0) shl 16) or (f(8) shl 8) or f(4)
    }

    /** The tile colour as 0xRRGGBB. */
    fun color(albumHex: String?, name: String): Int {
        var c = parse(albumHex) ?: fromName(name)
        var i = 0
        while (i++ < 40 && contrast(c, 0xffffff) < 4.5) {
            c = (Math.round((c shr 16 and 255) * 0.92).toInt() shl 16) or (Math.round((c shr 8 and 255) * 0.92).toInt() shl 8) or Math.round((c and 255) * 0.92).toInt()
        }
        return c
    }

}
