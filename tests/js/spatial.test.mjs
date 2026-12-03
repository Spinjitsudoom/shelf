import test from "node:test";
import assert from "node:assert/strict";
import { closestTo, pickNext, pageTarget } from "../../src/shelf/web/js/spatial.js";

const r = (x, y, w = 100, h = 100) => ({ left: x, top: y, right: x + w, bottom: y + h });

// 3x3 grid at 0, 120, 240; index = row * 3 + col
const grid = [];
for (const y of [0, 120, 240]) for (const x of [0, 120, 240]) grid.push(r(x, y));

test("3x3 grid, right from the middle picks the middle-right", () => {
  assert.equal(pickNext(grid[4], grid, "right"), 5);
});

test("down from top-left picks the one straight below, not the diagonal", () => {
  assert.equal(pickNext(grid[0], grid, "down"), 3);
});

test("nothing that way gives -1", () => {
  assert.equal(pickNext(grid[5], grid, "right"), -1);
});

test("a wide bar below is reachable", () => {
  const bar = { left: 0, top: 400, right: 1000, bottom: 460 };
  const items = [...grid, bar];
  assert.equal(pickNext(grid[8], items, "down"), items.length - 1);
});

test("off-axis distance counts more than on-axis", () => {
  const items = [r(300, 0), r(120, 260)];
  assert.equal(pickNext(r(0, 0), items, "right"), 0);
});

test("overlapping rows count as aligned", () => {
  const items = [r(150, 20, 100, 40), r(130, 200, 100, 40)];
  assert.equal(pickNext(r(0, 0, 100, 40), items, "right"), 0);
});

test("null from picks the first", () => {
  assert.equal(pickNext(null, grid, "down"), 0);
  assert.equal(pickNext(null, [], "down"), -1);
});

const rows = Array.from({ length: 30 }, (_, i) => r(0, i * 50, 300, 50));

test("pageTarget down jumps about a page", () => {
  const a = pageTarget(rows[2], rows, "down", 500);
  assert.ok(a >= 10 && a <= 12, `got ${a}`);
  assert.equal(pageTarget(rows[28], rows, "down", 500), 29);
  assert.equal(pageTarget(rows[29], rows, "down", 500), -1);
});

test("pageTarget up mirrors down", () => {
  const a = pageTarget(rows[20], rows, "up", 500);
  assert.ok(a >= 9 && a <= 11, `got ${a}`);
});

// ---------- edges (rows, columns, uneven rows) ----------

test("right at a row's end stays put: not the next row, not a link above it", () => {
  const row = [r(0, 100), r(120, 100), r(240, 100)];
  const items = [...row, r(300, 60, 60, 20), r(0, 240), r(120, 240), r(240, 240), r(360, 240)];
  assert.equal(pickNext(row[2], items, "right"), -1);
  assert.equal(pickNext(row[0], items, "left"), -1);
  assert.equal(pickNext(row[1], items, "right"), 2);
});

test("down with nothing in the column picks the next row's nearest item, not a farther row", () => {
  const items = [r(0, 0), r(120, 0), r(240, 0), r(0, 120), r(150, 300, 80, 100)];
  assert.equal(pickNext(items[2], items, "down"), 3);
});

test("down with nothing below at all gives -1", () => {
  assert.equal(pickNext(grid[7], grid.slice(0, 7), "down"), -1);
});

test("from a wide row up to a line of buttons: the first of them, even if another sits lower", () => {
  const row = { left: 0, top: 300, right: 1000, bottom: 370 };
  const buttons = [r(400, 200, 120, 54), r(540, 200, 150, 54), r(700, 200, 200, 54), r(920, 200, 60, 60)];
  const items = [r(400, 60, 110, 28), ...buttons, row];
  assert.equal(pickNext(row, items, "up"), 1);
});

test("down from a wide field to a row of chips: the first chip", () => {
  const field = { left: 0, top: 0, right: 860, bottom: 70 };
  const chips = [r(0, 90, 57, 43), r(68, 90, 91, 43), r(170, 90, 101, 43)];
  assert.equal(pickNext(field, [field, ...chips], "down"), 1);
});

test("down prefers the item in the column over a nearer one off to the side", () => {
  const chip = r(0, 90, 57, 43);
  const showAll = r(960, 190, 73, 27);
  const top = r(0, 190, 650, 360);
  assert.equal(pickNext(chip, [showAll, top], "down"), 1);
});

test("right into a column of rows beside a tall card: the top row in it, not a far link", () => {
  const card = { left: 0, top: 190, right: 650, bottom: 550 };
  const rows = [0, 1, 2, 3].map((i) => r(690, 240 + i * 76, 980, 76));
  const showAll = r(1600, 195, 73, 27);
  assert.equal(pickNext(card, [card, showAll, ...rows], "right"), 2);
  assert.equal(pickNext(rows[2], [card, showAll, ...rows], "left"), 0);
});

test("closestTo picks the item whose middle is nearest the point", () => {
  assert.equal(closestTo({ x: 170, y: 300 }, grid), 7);
  assert.equal(closestTo({ x: 0, y: 0 }, []), -1);
});

test("down keeps to the column only near by: a far item in the column doesn't skip the short row below", () => {
  const from = r(900, 0); // the end of a long row
  const items = [r(0, 120), r(120, 120), r(240, 120), r(0, 240), r(120, 240), r(920, 400, 60, 20)];
  assert.equal(pickNext(from, items, "down"), 2);
});

test("an item level with from, just a little lower, isn't the next row: down still keeps to the column", () => {
  const next = r(652, 693, 34, 34); // a player button
  const link = r(76, 713, 83, 15); // the artist link beside it, a little lower
  const tabs = [0, 1, 2, 3, 4].map((i) => r(i * 140, 749, 140, 51));
  assert.equal(pickNext(next, [link, ...tabs], "down"), 5);
});
