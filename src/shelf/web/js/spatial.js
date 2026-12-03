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

// Gap between two ranges (0 when they overlap), and how much they overlap (0 when they don't).
const gap = (aLo, aHi, bLo, bHi) => Math.max(0, bLo - aHi, aLo - bHi);
const overlap = (aLo, aHi, bLo, bHi) => Math.max(0, Math.min(aHi, bHi) - Math.max(aLo, bLo));

// Index of the item to move to from `from`, or -1 if nothing lies that way.
// Left and right stay in `from`'s row (one's middle within the other's height): at a row's end
// there's nothing. Up and down keep to `from`'s column if something in it lies no further than the
// next row, else (an uneven last row, a short row) take the next row's nearest item. Of the
// nearest line of items that way, the one most in line with `from` wins, then the nearest, then
// the first in reading order (so from a wide song row up into a row of buttons it's the first one).
export function pickNext(from, items, dir) {
  if (!from) return items.length ? 0 : -1;
  const horizontal = dir === "left" || dir === "right";
  const lo = (r) => (horizontal ? r.top : r.left); // the span across the move
  const hi = (r) => (horizontal ? r.bottom : r.right);
  const within = (v, r) => lo(r) <= v && v <= hi(r);
  const along = (r) => Math.max(0, dir === "right" ? r.left - from.right : dir === "left" ? from.left - r.right
    : dir === "down" ? r.top - from.bottom : from.top - r.bottom);
  let ahead = [];
  items.forEach((item, i) => { if (beyond(from, item, dir) > 1) ahead.push(i); });
  const size = (r) => (horizontal ? r.right - r.left : r.bottom - r.top); // along the move
  const nearest = (list) => list.reduce((m, i) => (along(items[i]) < along(items[m]) ? i : m));
  if (horizontal) {
    ahead = ahead.filter((i) => within((lo(items[i]) + hi(items[i])) / 2, from) || within((lo(from) + hi(from)) / 2, items[i]));
  } else if (ahead.length) {
    // The column only as far as the next row: a far item in it doesn't skip a short row on the way.
    // (The next row is past `from`'s own: an item level with it, a little lower, isn't one.)
    const past = ahead.filter((i) => along(items[i]) > 0);
    const next = items[nearest(past.length ? past : ahead)];
    const column = ahead.filter((i) => overlap(lo(from), hi(from), lo(items[i]), hi(items[i])) > 0);
    if (column.length && along(items[nearest(column)]) <= along(next) + size(next)) ahead = column;
  }
  if (!ahead.length) return -1;
  // The nearest line: everything about as near as the nearest item (within half its size).
  const r0 = items[nearest(ahead)];
  const reach = along(r0) + size(r0) / 2;
  const line = ahead.filter((i) => along(items[i]) <= reach);
  const share = (r) => overlap(lo(from), hi(from), lo(r), hi(r)) / Math.max(1, Math.min(hi(from) - lo(from), hi(r) - lo(r)));
  const first = (r) => (horizontal ? [r.top, r.left] : [r.left, r.top]);
  const better = (a, b) => {
    const s = share(a) - share(b);
    if (Math.abs(s) > 0.01) return s > 0;
    const g = gap(lo(from), hi(from), lo(a), hi(a)) - gap(lo(from), hi(from), lo(b), hi(b));
    if (g) return g < 0;
    const [a1, a2] = first(a), [b1, b2] = first(b);
    return a1 !== b1 ? a1 < b1 : a2 < b2;
  };
  return line.reduce((best, i) => (better(items[i], items[best]) ? i : best));
}

// Index of the item whose middle is nearest the point { x, y }, or -1 if there are none.
export function closestTo(point, items) {
  let best = -1, bestDist = Infinity;
  items.forEach((r, i) => {
    const d = Math.hypot(centreX(r) - point.x, centreY(r) - point.y);
    if (d < bestDist) { best = i; bestDist = d; }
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
