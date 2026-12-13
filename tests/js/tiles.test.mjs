import test from "node:test";
import assert from "node:assert/strict";
import { contrast, genreHref, LIBRARY_TILES, sliceLabel, tileColor } from "../../src/shelf/web/js/tiles.js";

test("tile colours keep white text readable", () => {
  for (const hex of ["#ffffff", "#f3c64a", "#9cd3ff", "#2c4fd0", "#000000", "#d8d1c0"]) {
    const c = tileColor(hex, "Rock");
    assert.match(c, /^#[0-9a-f]{6}$/);
    assert.ok(contrast(c, "#ffffff") >= 4.5, `${hex} -> ${c}`);
  }
  assert.equal(tileColor("#2c4fd0", "x"), "#2c4fd0"); // dark enough already: kept
});

test("no album colour: a steady colour from the name", () => {
  assert.equal(tileColor(null, "Rock"), tileColor(undefined, "Rock"));
  assert.notEqual(tileColor(null, "Rock"), tileColor(null, "Jazz"));
  assert.ok(contrast(tileColor("nonsense", "Jazz"), "#ffffff") >= 4.5);
});

test("page addresses keep awkward genres", () => {
  assert.equal(genreHref("r&b"), "#/genre/r%26b");
  assert.equal(genreHref("hip hop", 1990), "#/genre/hip%20hop?decade=1990");
  assert.equal(genreHref(null, 1980), "#/decade/1980");
  assert.equal(decodeURIComponent(genreHref("r&b").split("/")[2]), "r&b");
});

test("slice words", () => {
  assert.equal(sliceLabel({ genre: "rock", decade: null, title: "Rock" }), "rock");
  assert.equal(sliceLabel({ genre: "rock", decade: 1990, title: "90s Rock" }), "90s rock");
  assert.equal(sliceLabel({ genre: null, decade: 1990, title: "1990s" }), "1990s");
});

test("your library's tiles", () => {
  assert.deepEqual(LIBRARY_TILES.map((t) => t.title),
    ["Albums", "Artists", "Playlists", "Podcasts", "Made for you", "New releases", "Recently added", "Friend activity"]);
  for (const t of LIBRARY_TILES) assert.ok(t.href.startsWith("#/") && t.icon.startsWith("i-") && contrast(tileColor(t.color, t.title), "#ffffff") >= 4.5);
});
