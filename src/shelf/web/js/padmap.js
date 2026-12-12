// Turns controller snapshots into actions, with hold-to-repeat.
// Pure: no DOM, no Gamepad polling; tested by tests/js/padmap.test.mjs.

// Standard Gamepad API mapping. Left stick is axes 0/1, right stick 2/3.
export const BUTTON = { A: 0, B: 1, X: 2, Y: 3, LB: 4, RB: 5, LT: 6, RT: 7, SELECT: 8, START: 9, UP: 12, DOWN: 13, LEFT: 14, RIGHT: 15 };

const NAMED = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "START", "SELECT"];

const isDown = (b) => !!b && (b.pressed || b.value > 0.5);

// The direction a stick points (its dominant axis past the dead zone), or null.
function stickDir(x, y, deadZone) {
  if (Math.max(Math.abs(x), Math.abs(y)) <= deadZone) return null;
  if (Math.abs(x) >= Math.abs(y)) return x > 0 ? "right" : "left";
  return y > 0 ? "down" : "up";
}

// Seek and volume actions for a direction (up is louder).
function seekOrVolume(dir) {
  if (dir === "left" || dir === "right") return { type: "seek", dir: dir === "right" ? 1 : -1 };
  return { type: "volume", dir: dir === "up" ? 1 : -1 };
}

const moveAction = (dir) => ({ type: "move", dir });

/** Something on the pad is held right now: a button, or a stick (either) past the dead zone. */
export function padHeld(pad, deadZone = 0.5) {
  const axes = pad.axes || [];
  return (pad.buttons || []).some(isDown) || [0, 1, 2, 3].some((i) => Math.abs(axes[i] || 0) > deadZone);
}

export function createPadReader({ deadZone = 0.5, scrollDeadZone = 0.2, firstRepeat = 400, repeat = 120 } = {}) {
  let down = new Set();      // buttons held last step
  let holds = new Map();     // repeating action key -> { action, next } (next = when it fires again)
  let quietScroll = false;   // the right stick was out while away: no scrolling till it's let go

  // `away`: the window isn't the focused one (a game has it). The pad is still read, so what is
  // held then is known, but nothing fires, and what was held stays quiet till it's let go.
  function step(pad, now, { moveWith = "stick", dpadMoves = false, away = false } = {}) {
    const quietLeft = (dir) => away
      || [moveAction(dir), seekOrVolume(dir)].some((a) => holds.get(JSON.stringify(a))?.next === Infinity);
    const buttons = pad.buttons || [];
    const axes = pad.axes || [];
    const actions = [];
    let used = false;

    // Plain buttons: press edge only.
    const nowDown = new Set();
    buttons.forEach((b, i) => { if (isDown(b)) nowDown.add(i); });
    for (const name of NAMED) {
      const i = BUTTON[name];
      if (!away && nowDown.has(i) && !down.has(i)) {
        actions.push({ type: "button", name: name.toLowerCase() });
        used = true;
      }
    }
    for (const i of [BUTTON.UP, BUTTON.DOWN, BUTTON.LEFT, BUTTON.RIGHT]) {
      if (!away && nowDown.has(i) && !down.has(i)) used = true;
    }
    down = nowDown;

    // Repeating actions wanted this step, keyed so a held one keeps its timer.
    const wanted = new Map();
    const want = (action) => wanted.set(JSON.stringify(action), action);
    const padDir = nowDown.has(BUTTON.UP) ? "up" : nowDown.has(BUTTON.DOWN) ? "down"
      : nowDown.has(BUTTON.LEFT) ? "left" : nowDown.has(BUTTON.RIGHT) ? "right" : null;
    const leftDir = stickDir(axes[0] || 0, axes[1] || 0, deadZone);
    const stickMoves = dpadMoves || moveWith === "stick";
    const padMoves = dpadMoves || moveWith === "dpad";
    if (leftDir) {
      if (!quietLeft(leftDir)) used = true;
      want(stickMoves ? moveAction(leftDir) : seekOrVolume(leftDir));
    }
    if (padDir) want(padMoves ? moveAction(padDir) : seekOrVolume(padDir));

    const rightDir = stickDir(axes[2] || 0, axes[3] || 0, deadZone);
    if (rightDir && !away && !quietScroll) used = true;

    const next = new Map();
    for (const [key, action] of wanted) {
      const held = holds.get(key);
      if (away || held?.next === Infinity) {
        next.set(key, { next: Infinity }); // held since away: quiet till let go
      } else if (!held) {
        actions.push(action);
        next.set(key, { next: now + firstRepeat });
      } else if (now >= held.next) {
        actions.push(action);
        next.set(key, { next: held.next + repeat > now ? held.next + repeat : now + repeat });
      } else {
        next.set(key, held);
      }
    }
    holds = next;

    // Right stick scrolls on every step while it is out of its small dead zone.
    const sx = Math.abs(axes[2] || 0) < scrollDeadZone ? 0 : axes[2];
    const sy = Math.abs(axes[3] || 0) < scrollDeadZone ? 0 : axes[3];
    if (!sx && !sy) quietScroll = false;
    else if (away) quietScroll = true;
    if ((sx || sy) && !quietScroll) actions.push({ type: "scroll", x: sx, y: sy });

    return { actions, used };
  }

  return { step };
}

/** Which buttons' names to show for a pad: "playstation" for Sony's (vendor 054c: DualShock 4,
 *  DualSense), "xbox" for the rest. Steam Input shows a PlayStation pad as an Xbox one. */
export function padFamily(id) {
  return /054c|dualsense|dualshock|playstation|wireless controller/i.test(id || "") ? "playstation" : "xbox";
}
