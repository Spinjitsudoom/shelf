// Finds the nearest item in a direction, for moving focus with a controller.
// Pure maths on rectangles, no DOM access; tested by tests/js/spatial.test.mjs.

const centreX = (r) => (r.left + r.right) / 2;
const centreY = (r) => (r.top + r.bottom) / 2;

// How far past `from`'s centre the item's centre lies in this direction (positive = beyond).
function beyond(from, item, dir) {
  if (dir === "right") return centreX(item) - centreX(from);
  if (dir === "left") return centreX(from) - centreX(item);
  if (dir === "down") return centreY(item) - centreY(from);
  return centreY(from) - centreY(item);
}

// Gap between two ranges (0 when they overlap).
const gap = (aLo, aHi, bLo, bHi) => Math.max(0, bLo - aHi, aLo - bHi);

// Index of the item to move to from `from`, or -1 if nothing lies that way.
export function pickNext(from, items, dir) {
  if (!from) return items.length ? 0 : -1;
  const horizontal = dir === "left" || dir === "right";
  let best = -1, bestScore = Infinity, bestDist = Infinity;
  items.forEach((item, i) => {
    if (beyond(from, item, dir) <= 1) return;
    let along, across;
    if (horizontal) {
      along = dir === "right" ? Math.max(0, item.left - from.right) : Math.max(0, from.left - item.right);
      across = gap(from.top, from.bottom, item.top, item.bottom);
    } else {
      along = dir === "down" ? Math.max(0, item.top - from.bottom) : Math.max(0, from.top - item.bottom);
      across = gap(from.left, from.right, item.left, item.right);
    }
    const score = along + 3 * across;
    const dist = Math.hypot(centreX(item) - centreX(from), centreY(item) - centreY(from));
    if (score < bestScore || (score === bestScore && dist < bestDist)) {
      best = i; bestScore = score; bestDist = dist;
    }
  });
  return best;
}

// Index of the item about a page up or down from `from`, or -1 if nothing lies that way.
export function pageTarget(from, items, dir, pageHeight) {
  let cands = [];
  items.forEach((item, i) => { if (beyond(from, item, dir) > 1) cands.push(i); });
  if (!cands.length) return -1;
  const aligned = cands.filter((i) => gap(from.left, from.right, items[i].left, items[i].right) === 0);
  if (aligned.length) cands = aligned;
  const want = from.top + (dir === "down" ? 1 : -1) * 0.9 * pageHeight;
  let best = cands[0];
  for (const i of cands) {
    if (Math.abs(items[i].top - want) < Math.abs(items[best].top - want)) best = i;
  }
  return best;
}
