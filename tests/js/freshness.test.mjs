import test from "node:test";
import assert from "node:assert/strict";

import { IDLE_MS, watchServerVersion } from "../../src/shelf/web/js/freshness.js";

// A page kept open (the desktop player in the tray) loads the server's new app once it's updated,
// but only with nothing playing and nobody using the page.

function page({ server = "2.1.3", playing = false } = {}) {
  const t = { now: 1_000_000, playing, server, reloads: 0, asked: 0, listeners: {} };
  const target = {
    addEventListener: (type, fn) => { t.listeners[type] = fn; },
    removeEventListener: (type) => { delete t.listeners[type]; },
  };
  t.watch = watchServerVersion({
    version: "2.1.2",
    playing: () => t.playing,
    ping: async () => { t.asked++; return { app: "shelf", version: t.server }; },
    reload: () => { t.reloads++; },
    now: () => t.now,
    target,
    timers: false,
  });
  t.later = (ms) => { t.now += ms; };
  t.use = () => t.listeners.pointerdown?.();
  return t;
}
const settle = () => new Promise((r) => setTimeout(r, 0));

test("loads the new app once the server is newer, nothing plays and nobody is using the page", async () => {
  const t = page();
  t.later(IDLE_MS);
  t.watch.check();
  await settle();
  assert.equal(t.asked, 1);
  assert.equal(t.reloads, 1);
});

test("waits while music plays, then loads when it stops", async () => {
  const t = page({ playing: true });
  t.later(IDLE_MS);
  t.watch.check();
  await settle();
  assert.equal(t.reloads, 0);
  assert.ok(t.watch.newer);
  t.playing = false;
  t.watch.check(); // the pause
  assert.equal(t.reloads, 1);
  assert.equal(t.asked, 1, "the server isn't asked again once it's known");
});

test("waits while someone is using the page", async () => {
  const t = page();
  t.later(IDLE_MS);
  t.use();
  t.watch.check();
  await settle();
  assert.equal(t.reloads, 0);
  t.later(IDLE_MS / 2);
  t.watch.tick();
  assert.equal(t.reloads, 0);
  t.later(IDLE_MS / 2);
  t.watch.tick();
  assert.equal(t.reloads, 1);
});

test("the same version, or no answer, changes nothing", async () => {
  const t = page({ server: "2.1.2" });
  t.later(IDLE_MS);
  t.watch.check();
  await settle();
  assert.equal(t.reloads, 0);
  assert.equal(t.watch.newer, false);
});

test("asks at most once a minute when nudged, and every ten minutes by itself", async () => {
  const t = page({ server: "2.1.2" });
  t.watch.check(); // just loaded: no need
  assert.equal(t.asked, 0);
  t.later(61_000);
  t.watch.check();
  t.watch.check();
  await settle();
  assert.equal(t.asked, 1);
  t.later(5 * 60_000);
  t.watch.tick();
  assert.equal(t.asked, 1);
  t.later(5 * 60_000);
  t.watch.tick();
  await settle();
  assert.equal(t.asked, 2);
});
