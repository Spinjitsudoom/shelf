import test from "node:test";
import assert from "node:assert/strict";
import { createPadReader, padHeld, BUTTON } from "../../src/shelf/web/js/padmap.js";

// Build a pad snapshot: 17 buttons, 4 axes. `press` is a list of button indices.
function pad({ press = [], axes = [0, 0, 0, 0], values = {} } = {}) {
  const buttons = Array.from({ length: 17 }, (_, i) => ({ pressed: press.includes(i), value: press.includes(i) ? 1 : 0 }));
  for (const [i, v] of Object.entries(values)) buttons[i] = { pressed: false, value: v };
  return { buttons, axes };
}

test("A press gives one button action, holding gives no more", () => {
  const r = createPadReader();
  const held = pad({ press: [BUTTON.A] });
  assert.deepEqual(r.step(held, 0), { actions: [{ type: "button", name: "a" }], used: true });
  assert.deepEqual(r.step(held, 16).actions, []);
  assert.deepEqual(r.step(held, 1000).actions, []);
});

test("left stick right moves, then repeats on the schedule", () => {
  const r = createPadReader();
  const p = pad({ axes: [0.9, 0, 0, 0] });
  const move = [{ type: "move", dir: "right" }];
  assert.deepEqual(r.step(p, 0).actions, move);
  assert.deepEqual(r.step(p, 399).actions, []);
  assert.deepEqual(r.step(p, 400).actions, move);
  assert.deepEqual(r.step(p, 519).actions, []);
  assert.deepEqual(r.step(p, 520).actions, move);
});

test("stick inside the dead zone does nothing", () => {
  const r = createPadReader();
  assert.deepEqual(r.step(pad({ axes: [0.3, 0, 0, 0] }), 0), { actions: [], used: false });
});

test("D-pad right seeks forward by default, up is louder", () => {
  const r = createPadReader();
  assert.deepEqual(r.step(pad({ press: [BUTTON.RIGHT] }), 0).actions, [{ type: "seek", dir: 1 }]);
  const r2 = createPadReader();
  assert.deepEqual(r2.step(pad({ press: [BUTTON.UP] }), 0).actions, [{ type: "volume", dir: 1 }]);
  assert.deepEqual(r2.step(pad({ press: [BUTTON.UP] }), 400).actions, [{ type: "volume", dir: 1 }]);
});

test("dpadMoves turns the D-pad into moves", () => {
  const r = createPadReader();
  assert.deepEqual(r.step(pad({ press: [BUTTON.RIGHT] }), 0, { dpadMoves: true }).actions, [{ type: "move", dir: "right" }]);
});

test("dpadMoves moves with the stick too, without doubling up", () => {
  const r = createPadReader();
  const p = pad({ press: [BUTTON.RIGHT], axes: [0.9, 0, 0, 0] });
  assert.deepEqual(r.step(p, 0, { dpadMoves: true }).actions, [{ type: "move", dir: "right" }]);
});

test("moveWith dpad swaps the roles", () => {
  const r = createPadReader();
  assert.deepEqual(r.step(pad({ press: [BUTTON.RIGHT] }), 0, { moveWith: "dpad" }).actions, [{ type: "move", dir: "right" }]);
  const r2 = createPadReader();
  const p = pad({ axes: [0.9, 0, 0, 0] });
  assert.deepEqual(r2.step(p, 0, { moveWith: "dpad" }).actions, [{ type: "seek", dir: 1 }]);
  assert.deepEqual(r2.step(p, 400, { moveWith: "dpad" }).actions, [{ type: "seek", dir: 1 }]);
  assert.deepEqual(r2.step(p, 450, { moveWith: "dpad" }).actions, []);
});

test("stick up/down is volume with moveWith dpad (up is louder)", () => {
  const r = createPadReader();
  assert.deepEqual(r.step(pad({ axes: [0, -0.9, 0, 0] }), 0, { moveWith: "dpad" }).actions, [{ type: "volume", dir: 1 }]);
});

test("LT counts by its value", () => {
  const r = createPadReader();
  const p = pad({ values: { [BUTTON.LT]: 0.8 } });
  assert.deepEqual(r.step(p, 0).actions, [{ type: "button", name: "lt" }]);
  assert.deepEqual(r.step(p, 16).actions, []);
});

test("right stick scrolls every step", () => {
  const r = createPadReader();
  const p = pad({ axes: [0, 0, 0.1, 0.6] });
  const scroll = [{ type: "scroll", x: 0, y: 0.6 }];
  assert.deepEqual(r.step(p, 0).actions, scroll);
  assert.deepEqual(r.step(p, 16).actions, scroll);
});

test("used stays true every step a stick is out", () => {
  const r = createPadReader();
  const p = pad({ axes: [0.9, 0, 0, 0] });
  r.step(p, 0);
  assert.equal(r.step(p, 16).used, true);
});

test("releasing and pressing again fires again", () => {
  const r = createPadReader();
  const a = pad({ press: [BUTTON.A] });
  assert.equal(r.step(a, 0).actions.length, 1);
  assert.deepEqual(r.step(pad(), 16).actions, []);
  assert.deepEqual(r.step(a, 32).actions, [{ type: "button", name: "a" }]);
});

test("padHeld: a button down or a stick past the dead zone right now", () => {
  assert.equal(padHeld(pad()), false);
  assert.equal(padHeld(pad({ press: [BUTTON.A] })), true);
  assert.equal(padHeld(pad({ press: [BUTTON.DOWN] })), true);
  assert.equal(padHeld(pad({ values: { [BUTTON.RT]: 0.6 } })), true); // a trigger pulled
  assert.equal(padHeld(pad({ values: { [BUTTON.RT]: 0.3 } })), false); // resting on it
  assert.equal(padHeld(pad({ axes: [0, -0.8, 0, 0] })), true);
  assert.equal(padHeld(pad({ axes: [0, 0, 0.9, 0] })), true); // the right stick
  assert.equal(padHeld(pad({ axes: [0.3, 0.4, 0, 0] })), false); // inside the dead zone
  assert.equal(padHeld({ buttons: [], axes: [] }), false);
});

test("away: steps while the window isn't focused fire nothing", () => {
  const r = createPadReader();
  assert.deepEqual(r.step(pad({ press: [BUTTON.A] }), 0, { away: true }), { actions: [], used: false });
  assert.deepEqual(r.step(pad({ axes: [0.9, 0, 0.9, 0] }), 16, { away: true }), { actions: [], used: false });
});

test("away: what was held while away stays quiet back in the window until let go", () => {
  const r = createPadReader();
  const held = pad({ press: [BUTTON.A, BUTTON.RIGHT], axes: [0.9, 0, 0, 0] });
  r.step(held, 0, { away: true });
  assert.deepEqual(r.step(held, 16).actions, []);
  assert.deepEqual(r.step(held, 5000).actions, []); // no repeats either
  r.step(pad(), 5016); // let go
  assert.deepEqual(r.step(pad({ press: [BUTTON.A] }), 5032).actions, [{ type: "button", name: "a" }]);
  assert.deepEqual(r.step(pad({ axes: [0.9, 0, 0, 0] }), 5048).actions, [{ type: "move", dir: "right" }]);
});

test("away: a stick held from the game doesn't scroll or count as use back in the window", () => {
  const r = createPadReader();
  const held = pad({ axes: [0.9, 0, 0, 0.9] });
  r.step(held, 0, { away: true });
  assert.deepEqual(r.step(held, 16), { actions: [], used: false });
  r.step(pad(), 32); // let go
  assert.deepEqual(r.step(pad({ axes: [0, 0, 0, 0.9] }), 48), { actions: [{ type: "scroll", x: 0, y: 0.9 }], used: true });
});

test("A PlayStation pad is told apart by its id; anything else gets Xbox names", async () => {
  const { padFamily } = await import("../../src/shelf/web/js/padmap.js");
  for (const id of ["Wireless Controller (STANDARD GAMEPAD Vendor: 054c Product: 09cc)", "054c-0ce6-DualSense Wireless Controller", "DualShock 4"])
    assert.equal(padFamily(id), "playstation", id);
  for (const id of ["Xbox 360 Controller (XInput STANDARD GAMEPAD)", "Test pad (STANDARD GAMEPAD)", "", undefined])
    assert.equal(padFamily(id), "xbox", String(id));
});
