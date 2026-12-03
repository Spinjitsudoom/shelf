import test from "node:test";
import assert from "node:assert/strict";

// What api.js and offline.js touch in a page, stood in for here (no IndexedDB: nothing is stored).
globalThis.window = new EventTarget();
globalThis.document = { body: { classList: { toggle() {} } } };

const { api } = await import("../../src/shelf/web/js/api.js");
const { offline, keepForLater } = await import("../../src/shelf/web/js/offline.js");

const kept = [];
offline.queuePlay = async (id, priv = false) => { kept.push([id, priv]); };
let flushes = 0;
offline.flushPlays = async () => { flushes++; return 0; };

/** The server (or what's on the way to it) answers every request with `status`; 0: no answer at all. */
function answer(status) {
  globalThis.fetch = async () => {
    if (!status) throw new TypeError("Failed to fetch");
    return { status, ok: status < 300, statusText: "", json: async () => ({ detail: "no" }) };
  };
}

test("keepForLater: only the server's own no for good (404, 422) lets a listen go", () => {
  for (const status of [0, 401, 403, 500, 503]) assert.equal(keepForLater({ status }), true, status);
  for (const status of [404, 422]) assert.equal(keepForLater({ status }), false, status);
  assert.equal(keepForLater(new Error("something else")), true);
});

test("a listen the server couldn't take is kept for later, with its private flag", async () => {
  for (const status of [0, 500, 403, 401]) {
    kept.length = 0;
    answer(status);
    await api.played(7, true);
    assert.deepEqual(kept, [[7, true]], `status ${status}`);
  }
});

test("a listen the server took, or refused for good, isn't kept", async () => {
  for (const status of [200, 404, 422]) {
    kept.length = 0;
    answer(status);
    await api.played(7, false);
    assert.deepEqual(kept, [], `status ${status}`);
  }
});

test("a listen sent: the kept ones follow it (the server is taking them again)", async () => {
  answer(200);
  flushes = 0;
  await api.played(7, false);
  assert.equal(flushes, 1);
  answer(500);
  await api.played(7, false);
  assert.equal(flushes, 1, "sent the kept ones after a listen that wasn't");
});
