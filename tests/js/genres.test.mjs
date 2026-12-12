import test from "node:test";
import assert from "node:assert/strict";
import { nextPick, pickLabel } from "../../src/shelf/web/js/genres.js";

test("A genre chip cycles neither, More, Less, neither", () => {
  assert.equal(nextPick(0), 1);
  assert.equal(nextPick(1), -1);
  assert.equal(nextPick(-1), 0);
  assert.equal(nextPick(undefined), 1);
});

test("Each pick says what it is", () => {
  assert.equal(pickLabel(1), "More");
  assert.equal(pickLabel(-1), "Less");
  assert.equal(pickLabel(0), "");
});
