import test from "node:test";
import assert from "node:assert/strict";

// What webAdapter's subscribe touches in a page (the theme watch), stood in for here.
globalThis.document = { documentElement: { dataset: {} }, head: {} };
globalThis.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
globalThis.getComputedStyle = () => ({ getPropertyValue: () => "" });
globalThis.MutationObserver = class { observe() {} disconnect() {} };

const { webAdapter, privateSessionOf } = await import("../../src/shelf/web/js/bridge.js");

const NOTHING = { song: null, playing: false, position: 0, from: null, device: null };

/** A player playing "Hurt", and settings with a private-session switch. */
function setup(privateSession = false) {
  const player = new EventTarget();
  Object.assign(player, { current: { id: 7, title: "Hurt", artist: "Johnny Cash", album: "American IV" },
                          playing: true, position: 12, context: { href: "#/album/3" }, self: { name: "Laptop" } });
  const values = { privateSession };
  const listeners = new Set();
  const settings = {
    get: (k) => values[k],
    set(patch) { Object.assign(values, patch); for (const fn of listeners) fn(patch); },
    onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
  const events = [];
  const adapter = webAdapter(player, privateSessionOf(settings));
  const stop = adapter.subscribe((event, data) => events.push([event, data]));
  return { player, settings, adapter, events, stop };
}

test("a plugin page sees what's playing outside a private session", () => {
  const { adapter, player, events, stop } = setup(false);
  assert.equal(adapter.nowPlaying().song.id, 7);
  player.current = { id: 8, title: "One" };
  player.dispatchEvent(new Event("track"));
  assert.deepEqual(events.map(([e, d]) => [e, d.song?.id]), [["song", 8]]);
  stop();
});

test("in a private session a plugin page sees nothing playing and gets no song events", () => {
  const { adapter, player, events, stop } = setup(true);
  assert.deepEqual(adapter.nowPlaying(), NOTHING);
  player.current = { id: 8, title: "One" };
  player.dispatchEvent(new Event("track"));
  player.dispatchEvent(new Event("state"));
  assert.deepEqual(events, []);
  stop();
});

test("switching a private session on or off tells the pages", () => {
  const { adapter, settings, events, stop } = setup(false);
  settings.set({ privateSession: true });
  assert.deepEqual(events.pop(), ["song", NOTHING]);
  assert.deepEqual(adapter.nowPlaying(), NOTHING);
  settings.set({ volume: 0.5 }); // another setting: nothing
  assert.deepEqual(events, []);
  settings.set({ privateSession: false });
  assert.equal(events.pop()[1].song.id, 7);
  stop();
  settings.set({ privateSession: true }); // unsubscribed: nothing more
  assert.deepEqual(events, []);
});

test("an adapter made without a private-session source shares as before", () => {
  const player = new EventTarget();
  Object.assign(player, { current: { id: 7, title: "Hurt" }, playing: true, position: 0, context: null, self: null });
  assert.equal(webAdapter(player).nowPlaying().song.id, 7);
});

test("a Now Playing panel is opened on the playing song, or on nothing in a private session", async () => {
  const { nowPlayingItem } = await import("../../src/shelf/web/js/bridge.js");
  const { player, settings, stop } = setup(false);
  const privacy = privateSessionOf(settings);
  assert.equal(nowPlayingItem(player, privacy).id, 7);
  settings.set({ privateSession: true });
  assert.equal(nowPlayingItem(player, privacy), null);
  player.current = null;
  settings.set({ privateSession: false });
  assert.equal(nowPlayingItem(player, privacy), null);
  stop();
});
