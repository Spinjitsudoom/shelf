// Browse all's tiles and the genre and decade pages' addresses (browse.py on the server). This
// file imports nothing so its rules can be tested on their own.

/** Your library's tiles on Browse all. `cover`: which of the server's library covers it shows. */
export const LIBRARY_TILES = [
  { title: "Albums", href: "#/albums", color: "#2c4fd0", icon: "i-albums", cover: "albums" },
  { title: "Artists", href: "#/artists", color: "#8c3b9c", icon: "i-artists", cover: "artists" },
  { title: "Playlists", href: "#/playlists", color: "#1e6b52", icon: "i-playlist" },
  { title: "Podcasts", href: "#/podcasts", color: "#c2410c", icon: "i-podcast" },
  { title: "Made for you", href: "#/made", color: "#7a3db8", icon: "i-mix" },
  { title: "New releases", href: "#/releases", color: "#2a5db0", icon: "i-disc" },
  { title: "Recently added", href: "#/albums?sort=added", color: "#1e6f5c", icon: "i-albums", cover: "recent" },
  { title: "Friend activity", href: "#/people", color: "#b4235a", icon: "i-people" },
];

const rgb = (hex) => { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
const hex = (c) => `#${c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("")}`;
const lum = (h) => {
  const [r, g, b] = rgb(h).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

/** WCAG contrast between two #rrggbb colours. */
export function contrast(a, b) {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

/** A colour from a name, the same every time (no album colour to go by). */
function fromName(name) {
  let h = 0;
  for (const ch of String(name ?? "")) h = (h * 31 + ch.codePointAt(0)) >>> 0;
  const hue = h % 360, s = 0.45, l = 0.36;
  const k = (n) => (n + hue / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1));
  return hex([f(0), f(8), f(4)].map((v) => v * 255));
}

/** A tile's colour: its album's, darkened until white text on it reads (4.5:1). */
export function tileColor(albumHex, name) {
  let c = /^#[0-9a-f]{6}$/i.test(albumHex ?? "") ? albumHex.toLowerCase() : fromName(name);
  for (let i = 0; i < 40 && contrast(c, "#ffffff") < 4.5; i++) c = hex(rgb(c).map((v) => v * 0.92));
  return c;
}

/** The page of a genre, a decade, or both. */
export function genreHref(genre, decade = null) {
  if (!genre) return `#/decade/${decade}`;
  return `#/genre/${encodeURIComponent(genre)}${decade ? `?decade=${decade}` : ""}`;
}

/** How a page's subject reads in a sentence: "rock", "90s rock", "1990s". */
export const sliceLabel = (p) => (p.genre ? p.title.toLowerCase() : p.title);
