import test from "node:test";
import assert from "node:assert/strict";
import { pickNext, pageTarget } from "../../src/shelf/web/js/spatial.js";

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
