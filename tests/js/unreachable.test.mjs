import test from "node:test";
import assert from "node:assert/strict";

import { unreachable } from "../../src/shelf/web/js/unreachable.js";

// Shelf answers 502 when MusicBrainz, Last.fm, a podcast or a plugin doesn't: that's Shelf saying
// why, not Shelf being away. Only an answer that isn't Shelf's (a proxy's page, the phone's)
// means the server can't be reached.

test("Shelf's own 502 is a message, not being offline", () => {
  assert.equal(unreachable(502, '{"detail":"MusicBrainz can’t be reached right now"}'), false);
});

test("a proxy's 502, 503 or 504 page means the server can't be reached", () => {
  for (const status of [502, 503, 504]) {
    assert.equal(unreachable(status, "<html><body>Bad Gateway</body></html>"), true);
    assert.equal(unreachable(status, ""), true);
  }
});

test("JSON without Shelf's detail is still someone else's answer", () => {
  assert.equal(unreachable(503, '{"error":"upstream down"}'), true);
});

test("other answers are never 'unreachable'", () => {
  assert.equal(unreachable(500, "<html></html>"), false);
  assert.equal(unreachable(404, '{"detail":"Not found"}'), false);
});
