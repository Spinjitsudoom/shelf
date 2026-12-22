// The controller working the page: reads the game controller every frame while one is there and
// turns its buttons and sticks into focus moves, clicks, back, menus and the player's buttons.
// The maths is in spatial.js (where to move) and padmap.js (what was pressed, with repeats).

import { closestTo, pageTarget, pickNext } from "./spatial.js";
import { createPadReader } from "./padmap.js";
import { consoleOn, fromPad, markPad, openExit, setConsole } from "./console.js";
import { closeMenu, menuOpen, openMenu } from "./menu.js";
import { settings } from "./settings.js";
import * as keyboard from "./osk.js";

const ITEMS = 'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"]), iframe';
const TEXT_TYPES = new Set(["text", "search", "url", "email", "number", "password", "tel"]);
const MENU_BUTTON = '[data-action$="menu"], [data-action="menu-track"]';
// One stop each for the controller: a card, the Home hero, the search top result, a song row. What's
// inside (the cover's ▶, the title and artist links, a row's heart and ⋯) isn't a stop: A does the
// stop's main thing and X opens its menu. (A missing song's row keeps its own buttons: it has no main thing.)
export const STOP = [".album-card", ".search-card", ".search-top-result", ".hero:not(.hero-welcome)",
  ".track-row:not(.pl-missing)"].join(", ");
// The item a stop is reached by when it doesn't take the focus itself: its cover link (or button),
// else its button (Add on a recommended song); else its first item.
const PRIMARY = ".card-art > :is(a, button), .hero-art, .top-card-art, button";
const RECENT_MS = 60_000; // the controller counts as in use this long after its last press
const SCROLL_SPEED = 1200; // px a second with the right stick pushed all the way
const VOLUME_STEP = 0.05;
const POINTERS = new Set(["mouse", "pen", "touch"]);

const $ = (id) => document.getElementById(id);
const pageKey = () => location.hash.split("?")[0] || "#/";

let acts = null;          // what mountGamepad was given: transport, player, Now Playing
let padEl = null;         // an item the focus doesn't go into (a plugin frame, a field typed in), marked instead
let typingIn = null;      // the field the on-screen keyboard was opened on
let grabbed = null;       // the slider A took hold of
let afterRender = null;   // { key, run }: to do once that page is drawn (Y's search box)
const opened = new Map(); // page key -> { sel, nth }: the item A activated there, to come back to
let lastFocus = null;     // { key, sel, nth }: the page item focused last, found again when the page redraws
let lastUsed = -Infinity; // when the controller was last pressed or pushed
let railFrom = null;      // the page item Left went into the rail from, for Right to come back to (gone with its page)
let scrolledBox = null;   // what the right stick scrolled last, until the focus next moves
let npFrom = null;        // { key, el, place }: what the controller was on when it opened Now Playing
let moving = null;        // { el, items }: while focusItem focuses el, picked from items

const padRecent = () => performance.now() - lastUsed < RECENT_MS;

/** A field to type in (an input's type is "text" when it has none); not one that's read-only. */
const isText = (el) => !el.readOnly
  && (el.localName === "textarea" || (el.localName === "input" && TEXT_TYPES.has(el.type)));

/** What takes the focus now: the keyboard, the sign-in screen (it sits outside the app), a menu,
 *  a dialog, Now Playing, else the page. */
function topLayer() {
  const keys = keyboard.keyboardRoot();
  if (keys) return keys;
  if (!$("login").hidden) return $("login");
  if (!$("menu-layer").hidden) return $("menu-layer");
  const dialogs = document.querySelectorAll("dialog[open]");
  if (dialogs.length) return dialogs[dialogs.length - 1];
  if (!$("nowplaying").hidden) return $("nowplaying");
  return $("app");
}

/** The items in `root` the controller can move to: none hidden, see-through (a sticky bar faded
 *  out, a ▶ shown only on hover) or without a size. */
function itemsIn(root) {
  return [...root.querySelectorAll(ITEMS)].filter((el) => {
    if (el.matches(":disabled") || el.closest("[hidden], [inert], .plugin-overlay")) return false;
    if (!el.checkVisibility({ visibilityProperty: true, opacityProperty: true })) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
}

/** Where an item is for moving: the whole card or row it stands for, else itself. */
const boxOf = (el) => ((padRecent() && el.closest(STOP)) || el).getBoundingClientRect();

/** What the controller moves among in `root`: one item per stop (with the controller in use, as
 *  it is whenever it moves), and in console mode nothing in the player bar (its buttons are on the
 *  controller; the mouse still has it). */
function candidates(root) {
  const items = itemsIn(root);
  const player = consoleOn() ? $("player") : null;
  const stops = padRecent();
  const inside = new Map(); // stop -> its items
  const out = [];
  for (const el of items) {
    if (player?.contains(el)) continue;
    const stop = stops && el.closest(STOP);
    if (!stop || !root.contains(stop)) { out.push(el); continue; }
    if (!inside.has(stop)) { inside.set(stop, []); out.push(stop); } // in its place below
    inside.get(stop).push(el);
  }
  return out.map((el) => {
    const its = inside.get(el);
    return !its || its.includes(el) ? el : its.find((i) => i.matches(PRIMARY)) ?? its[0];
  });
}

/** The candidate standing for `el`: itself, or the one item of the stop it's in. */
function itemFor(el, items) {
  if (!el || items.includes(el)) return el ?? null;
  const stop = el.closest?.(STOP);
  return stop ? items.find((i) => stop.contains(i)) ?? null : null;
}

/** The item the controller is on: the focused one (or its stop's), or the frame it marked. A
 *  focused item that has faded out since (a sticky bar's Play as the bar hides) still counts. */
function current(items) {
  const active = document.activeElement;
  return itemFor(active, items) ?? (padEl && items.includes(padEl) ? padEl : null)
    ?? (active && topLayer().contains(active) && faded(active) ? active : null);
}

/** Still there, but see-through. */
const faded = (el) => el.matches(ITEMS) && el.checkVisibility({ visibilityProperty: true })
  && !el.checkVisibility({ opacityProperty: true });

/** Where a page starts: its own main buttons (an album's Play) if it has them, else its first item. */
function firstOnPage(items) {
  const page = items.filter((el) => $("view").contains(el));
  return page.find((el) => el.closest(".album-actions")) ?? page[0] ?? null;
}

/** Where to start with nothing focused: the page's first item, else the layer's. */
const firstOf = (items) => firstOnPage(items) ?? items[0] ?? null;

// The rail: the tab bar down the side in console mode (in a narrow window it's the bottom navigation, moved through like the rest).
const rail = () => (consoleOn() ? document.querySelector(".tabbar") : null);

/** The controller is on `el` without it taking the focus (it shows the focus ring all the same). */
function mark(el) {
  if (padEl && padEl !== el) padEl.classList.remove("pad-focus");
  document.activeElement?.blur?.();
  el.classList.add("pad-focus");
  padEl = el;
}

/** The controller onto `el`, one of `items` (the candidates it was picked from, when known:
 *  where it is is then worked out from them, not from a second look at the whole page). */
function focusItem(el, items = null) {
  scrolledBox = null;
  if (padEl && padEl !== el) { padEl.classList.remove("pad-focus"); padEl = null; }
  if (el.localName === "iframe") mark(el); // a plugin's frame is passed over, never entered
  else {
    moving = items && { el, items };
    try { el.focus({ preventScroll: true, focusVisible: true }); } finally { moving = null; }
  }
  el.scrollIntoView({ block: "nearest", inline: "nearest" });
}

/** Typing in a field: the on-screen keyboard in console mode, else the field's own focus. */
function typeIn(el) {
  if (!consoleOn()) { el.focus(); return; }
  typingIn = el;
  keyboard.openKeyboard(el);
}

/** The keyboard just closed (B, Done): the controller is back on its field, still without a
 *  system keyboard, unless what Done did went somewhere else. */
function keyboardClosed() {
  const el = typingIn;
  typingIn = null;
  const active = document.activeElement;
  if (consoleOn() && el?.isConnected && (!active || active === document.body)) mark(el);
}

// ---------- sliders ----------

function letGo() {
  grabbed?.classList.remove("pad-grab");
  grabbed = null;
}

/** Moves a slider one notch (a fortieth of its range at least), as dragging it would. */
function nudge(input, sign) {
  const min = input.min === "" ? 0 : Number(input.min);
  const max = input.max === "" ? 100 : Number(input.max);
  const by = Math.max(Number(input.step) || 0, (max - min) / 40);
  input.value = String(Number(input.value) + sign * by);
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new Event("change", { bubbles: true }));
}

/** Picks a select's next option (round to the first after the last), as choosing it would. */
function nextOption(select) {
  const options = [...select.options].filter((o) => !o.disabled);
  if (options.length < 2) return;
  select.value = options[(options.indexOf(select.selectedOptions[0]) + 1) % options.length].value;
  select.dispatchEvent(new Event("input", { bubbles: true }));
  select.dispatchEvent(new Event("change", { bubbles: true }));
}

// ---------- moving ----------

function move(dir) {
  if (keyboard.keyboardOpen()) { keyboard.keyboardMove(dir); return; }
  if (grabbed) {
    const upright = grabbed.classList.contains("vfader");
    const along = upright ? dir === "up" || dir === "down" : dir === "left" || dir === "right";
    if (along) { nudge(grabbed, dir === "up" || dir === "right" ? 1 : -1); return; }
    letGo();
  }
  // Shelf Radio's dial: left and right turn it (up and down leave it).
  const dial = document.activeElement?.closest?.("[data-dial]");
  if (dial && (dir === "left" || dir === "right")) {
    dial.dispatchEvent(new KeyboardEvent("keydown", { key: dir === "left" ? "ArrowLeft" : "ArrowRight", bubbles: true }));
    return;
  }
  const items = candidates(topLayer());
  let from = current(items);
  if (!from) { const first = firstOf(items); if (first) focusItem(first, items); return; }
  const seen = inSight(from, items); // scrolled away from: start in what's on screen instead
  from = seen ?? from;
  const next = railMove(from, items, dir) ?? nearest(from, zone(from, items), dir)
    ?? (dir === "left" ? enterRail(from, items) : null) ?? seen;
  if (next) focusItem(next, items);
}

/** The item nearest `from` that way (left and right stay in its row), or null. */
const nearest = (from, items, dir) => items[pickNext(boxOf(from), items.map(boxOf), dir)] ?? null;

/** The part of the screen `el` shows in: the window cut down by every box around it that clips. */
function shownArea(el) {
  const area = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
  for (let n = el.parentElement; n && n !== document.body; n = n.parentElement) {
    const s = getComputedStyle(n);
    if (s.overflowX === "visible" && s.overflowY === "visible") continue;
    const r = n.getBoundingClientRect();
    area.left = Math.max(area.left, r.left); area.top = Math.max(area.top, r.top);
    area.right = Math.min(area.right, r.right); area.bottom = Math.min(area.bottom, r.bottom);
  }
  return area;
}

/** `el`'s middle is on screen. */
function onScreen(el) {
  const r = el.getBoundingClientRect(), a = shownArea(el);
  const x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2;
  return x >= a.left && x <= a.right && y >= a.top && y <= a.bottom;
}

/** After the right stick scrolled `from` out of sight: the card or row (else item) nearest the
 *  middle of what's on screen now, on `from`'s side of the rail. Null when there's no need. */
function inSight(from, items) {
  if (!scrolledBox?.isConnected || onScreen(from)) return null;
  const shown = zone(from, items).filter(onScreen);
  const stops = shown.filter((el) => el.closest(STOP));
  const pool = stops.length ? stops : shown;
  const r = scrolledBox.getBoundingClientRect(), a = shownArea(scrolledBox);
  const box = { left: Math.max(r.left, a.left), top: Math.max(r.top, a.top), right: Math.min(r.right, a.right), bottom: Math.min(r.bottom, a.bottom) };
  return pool[closestTo({ x: (box.left + box.right) / 2, y: (box.top + box.bottom) / 2 }, pool.map(boxOf))] ?? null;
}

/** The items on `from`'s side of the rail: the rail is its own zone. */
function zone(from, items) {
  const r = rail();
  const inRail = !!r?.contains(from);
  return items.filter((el) => !!r?.contains(el) === inRail);
}

/** In the rail, Right goes back to the page item it was entered from (else the page's first);
 *  Left goes nowhere. Up and Down stay in it (zone). */
function railMove(from, items, dir) {
  if (!rail()?.contains(from) || (dir !== "left" && dir !== "right")) return null;
  if (dir === "left") return from;
  const back = itemFor(railFrom?.isConnected ? railFrom : null, items);
  return back && !rail().contains(back) ? back : firstOnPage(items) ?? from;
}

/** Left at the start of a row on the page: into the rail, at the item level with the focus. */
function enterRail(from, items) {
  const r = rail();
  if (!r || r.contains(from)) return null;
  const inRail = items.filter((el) => r.contains(el));
  const box = boxOf(from);
  const next = inRail[closestTo({ x: box.left, y: (box.top + box.bottom) / 2 }, inRail.map(boxOf))] ?? null;
  if (next) railFrom = from;
  return next;
}

/** LT / RT: about a screen up or down in the list or grid, from card to card or row to row
 *  (never a link or a slider). */
function page(dir) {
  letGo();
  const items = candidates(topLayer());
  let from = current(items);
  if (!from) { const first = firstOf(items); if (first) focusItem(first, items); return; }
  const seen = inSight(from, items);
  from = seen ?? from;
  const pool = zone(from, items).filter((el) => el.closest(STOP));
  const next = pool[pageTarget(boxOf(from), pool.map(boxOf), dir, innerHeight)] ?? seen;
  if (next) focusItem(next, items);
}

/** The nearest box around `el` that scrolls along this axis, else the page. */
function scroller(el, axis) {
  for (let n = el; n && n !== document.body; n = n.parentElement) {
    const overflow = getComputedStyle(n)[axis === "y" ? "overflowY" : "overflowX"];
    const room = axis === "y" ? n.scrollHeight > n.clientHeight : n.scrollWidth > n.clientWidth;
    if (room && (overflow === "auto" || overflow === "scroll")) return n;
  }
  return $("view");
}

/** The right stick: scroll what's around the focus, by how far it's pushed. */
function scroll(x, y, seconds) {
  // Every frame while it's pushed, so no list of items: just where the focus is.
  const active = document.activeElement;
  const from = active && active !== document.body && topLayer().contains(active) ? active
    : padEl?.isConnected ? padEl : $("view");
  for (const [axis, v] of [["x", x], ["y", y]]) {
    if (!v) continue;
    const box = scroller(from, axis);
    const by = (v * SCROLL_SPEED * seconds) / (box.currentCSSZoom || 1); // a zoomed box scrolls in its own pixels
    box.scrollBy({ [axis === "x" ? "left" : "top"]: by, behavior: "instant" });
    scrolledBox = box;
  }
}

// ---------- buttons ----------

/** The item's ident for coming back to it: its link, else its id and data-* attributes. */
function ident(el) {
  const attrs = el.hasAttribute("href") ? [["href", el.getAttribute("href")]]
    : [...el.attributes].filter((a) => a.name === "id" || a.name.startsWith("data-")).map((a) => [a.name, a.value]);
  return attrs.length ? el.localName + attrs.map(([n, v]) => `[${n}="${CSS.escape(v)}"]`).join("") : null;
}

/** Where a page item is, to find it again after the page is drawn anew: { sel, nth, row, rowNth },
 *  or null. `row`: the Home row it's in (rows move as they're used, so the same album can be the
 *  first link to it on the page one time and the third the next). `items`: the candidates it's
 *  among, when the caller has them (the page's, or a layer's around it). */
function placeOf(el, items = candidates($("view"))) {
  const view = $("view");
  const item = itemFor(el, items);
  const sel = item && view.contains(item) && ident(item);
  if (!sel) return null;
  const same = items.filter((i) => view.contains(i) && i.matches(sel));
  const section = item.closest("[data-row]");
  const row = section && view.contains(section) ? section.dataset.row : null;
  return { sel, nth: same.indexOf(item), row, rowNth: row ? same.filter((i) => section.contains(i)).indexOf(item) : -1 };
}

/** That item on the page now, if it's there: in the same row first, when it was in one. */
function findPlace(items, place) {
  const matches = place ? items.filter((el) => el.matches(place.sel)) : [];
  if (place?.row) {
    const inRow = matches.filter((el) => el.closest("[data-row]")?.dataset.row === place.row);
    if (inRow.length) return inRow[place.rowNth] ?? inRow[0];
  }
  return matches[place?.nth] ?? matches[0] ?? null;
}

/** A: let go of a slider, take hold of one, step a list, type in a field, or click. */
function activate() {
  if (grabbed) { letGo(); return; }
  const items = candidates(topLayer());
  const el = current(items);
  if (!el || el.localName === "iframe") return;
  if (el.matches("input[type=range]")) {
    grabbed = el;
    el.classList.add("pad-grab");
    return;
  }
  if (el.localName === "select") { // a native list can't be opened from a script: A steps through it
    nextOption(el);
    return;
  }
  if (isText(el)) { typeIn(el); return; }
  const place = placeOf(el, items);
  if (place) opened.set(pageKey(), place);
  el.click();
}

/** Going back stays in Shelf: the page before is this app's (opened straight on a page, there's none). */
function canGoBack() {
  const nav = window.navigation;
  if (!nav?.currentEntry) return true; // no way to tell: as the browser's Back would
  const before = nav.entries()[nav.currentEntry.index - 1];
  if (!before?.url) return false;
  const url = new URL(before.url);
  return url.origin === location.origin && url.pathname === location.pathname;
}

/** B: let go, or close the top thing, or go back (to Home when there's no page before; from Home,
 *  in console mode, the exit screen). */
function back() {
  if (grabbed) { letGo(); return; }
  if (keyboard.keyboardOpen()) { keyboard.closeKeyboard(); return; }
  if (menuOpen()) { closeMenu(true); return; }
  const dialogs = document.querySelectorAll("dialog[open]");
  if (dialogs.length) {
    const d = dialogs[dialogs.length - 1];
    if (d.requestClose) d.requestClose();
    else d.close();
    return;
  }
  if (acts.nowPlayingOpen()) { closeNowPlaying(); return; }
  if (location.hash === "" || location.hash === "#/") { if (consoleOn()) openExit(); return; }
  if (canGoBack()) history.back();
  else location.hash = "#/";
}

/** Select: Now Playing (when there's a song), remembering what the controller was on. */
function openNowPlaying() {
  const items = candidates(topLayer());
  const el = current(items);
  npFrom = el && acts.player.current ? { key: pageKey(), el, place: placeOf(el, items) } : null;
  acts.openNowPlaying();
}

/** Closing Now Playing: the focus goes back where it was (or to the same item, if the page was drawn anew). */
function closeNowPlaying() {
  acts.closeNowPlaying();
  const was = npFrom;
  npFrom = null;
  if (!was || was.key !== pageKey()) return; // gone to another page meanwhile: its own first focus stands
  const el = was.el.isConnected && !$("nowplaying").contains(was.el) ? was.el : findPlace(candidates($("view")), was.place);
  if (el) focusItem(el);
}

/** X: the focused item's own menu (its ⋯ button, or the one a right-click opens); a stop without
 *  one lists what's inside it instead. */
function itemMenu() {
  if (menuOpen()) return;
  const el = current(candidates(topLayer()));
  if (!el) return;
  const stop = el.closest(STOP);
  const button = el.matches(MENU_BUTTON) ? el : (stop ?? el).querySelector(MENU_BUTTON);
  if (button) { button.click(); return; }
  const r = el.getBoundingClientRect();
  const unhandled = el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2,
    clientX: (r.left + r.right) / 2, clientY: (r.top + r.bottom) / 2 }));
  if (unhandled && stop && !menuOpen()) insideMenu(stop, el);
}

/** A menu of what's inside a stop (a card's ▶ and ✕, the hero's Play, a Request button, artist
 *  links), each doing what clicking it does: nothing in a stop is out of the controller's reach. */
function insideMenu(stop, el) {
  const href = el.getAttribute("href");
  const labels = new Set();
  const items = [...stop.querySelectorAll(ITEMS)]
    .filter((i) => i !== el && !i.matches(":disabled") && !i.closest("[hidden], [inert]")
      && i.checkVisibility({ visibilityProperty: true }) // a ▶ shown only on hover counts
      && !(href && i.getAttribute("href") === href)) // the title link goes where the stop goes
    .map((i) => ({
      label: (i.getAttribute("aria-label") || i.textContent).trim().replace(/\s+/g, " "),
      icon: i.querySelector("svg use")?.getAttribute("href")?.slice(1) || "i-forward",
      run: () => i.click(),
    }))
    .filter((it) => it.label && !labels.has(it.label) && labels.add(it.label));
  if (!items.length) return;
  const title = stop.querySelector(".card-title, .top-card-title, .hero-title")?.textContent.trim() || el.getAttribute("aria-label") || "";
  openMenu({ at: el, header: { title }, items });
}

/** Y: the Search page, typing in its box. */
function search() {
  if (!$("login").hidden) return; // nothing to search before signing in
  const type = () => { if ($("search-input")) typeIn($("search-input")); };
  if (pageKey() === "#/search") { type(); return; }
  afterRender = { key: "#/search", run: type };
  location.hash = "#/search";
}

function button(name) {
  const typing = keyboard.keyboardOpen();
  if (typing && name === "select") return; // Now Playing would open under the keys
  if (typing && ["x", "y", "start", "lb", "rb", "lt", "rt"].includes(name) && keyboard.keyboardButton(name)) {
    if (!keyboard.keyboardOpen()) keyboardClosed();
    else typingIn = keyboard.keyboardField(); // Done went on to the form's next field
    return;
  }
  pressed(name);
  if (typing && !keyboard.keyboardOpen()) keyboardClosed();
}

function pressed(name) {
  const { transport } = acts;
  if (name === "a") activate();
  else if (name === "b") back();
  else if (name === "x") itemMenu();
  else if (name === "y") search();
  else if (name === "start") transport.toggle();
  else if (name === "select") (acts.nowPlayingOpen() ? closeNowPlaying() : openNowPlaying());
  else if (name === "lb") transport.prev();
  else if (name === "rb") transport.next();
  else if (name === "lt") page("up");
  else if (name === "rt") page("down");
}

function act(action, seconds) {
  const { transport, player } = acts;
  if (action.type === "move") move(action.dir);
  else if (action.type === "button") button(action.name);
  else if (action.type === "scroll") scroll(action.x, action.y, seconds);
  else if (action.type === "seek") transport.seek(transport.position + action.dir * (Number(settings.get("seekStep")) || 10));
  else if (action.type === "volume") {
    const v = Math.min(1, Math.max(0, player.volume + action.dir * VOLUME_STEP));
    player.setVolume(Math.round(v * 100) / 100);
    acts.syncVolume();
  }
}

// ---------- a page drawn ----------

let lastKey = null;
function rendered(e) {
  letGo();
  const key = e.detail?.key;
  const redraw = key === lastKey;
  lastKey = key;
  if (afterRender) {
    const { key: want, run } = afterRender;
    if (key === want) { afterRender = null; run(); return; }
    if (pageKey() !== want) afterRender = null; // gone somewhere else meanwhile
  }
  // Only for someone using the controller (console mode or not): nobody else's focus moves.
  if (!padRecent() || keyboard.keyboardOpen()) return;
  // The same page drawn again (a song changed on Home): the focus stays where it is outside it,
  // and goes back to the same item if it was in it.
  const active = document.activeElement;
  if (redraw && active && active !== document.body && !$("view").contains(active)) return;
  const items = candidates($("view"));
  const el = (redraw && lastFocus?.key === key ? findPlace(items, lastFocus) : null)
    ?? findPlace(items, opened.get(key)) ?? firstOnPage(items);
  if (el) focusItem(el, items);
}

// ---------- polling ----------

/** Start reading the controller. Returns a function that stops it. */
export function mountGamepad(actions) {
  acts = actions;
  let reader = createPadReader();
  let raf = 0;
  let last = 0;

  const pad = () => {
    for (const p of navigator.getGamepads?.() ?? []) if (p) return p;
    return null;
  };

  function frame(now) {
    raf = 0;
    const p = pad();
    if (!p || document.visibilityState !== "visible") return; // stops; a connect or the page showing again restarts it
    raf = requestAnimationFrame(frame); // first, so an action that throws doesn't stop the controller
    const seconds = last ? Math.min(0.1, (now - last) / 1000) : 0;
    last = now;
    const dpadMoves = keyboard.keyboardOpen() || menuOpen() || !!document.querySelector("dialog[open]");
    // Another window has the focus (a game, the desktop player behind it): the pad is the game's.
    const away = !document.hasFocus();
    const { actions: todo, used } = reader.step(p, now, { moveWith: settings.get("padMove"), dpadMoves, away });
    if (used) { markPad(now); setConsole(true, "a controller press"); }
    if (used || todo.length) lastUsed = now; // a held direction's repeats are the controller in use too
    for (const action of todo) act(action, seconds);
  }

  function start() {
    if (raf || document.visibilityState !== "visible" || !pad()) return;
    last = 0;
    raf = requestAnimationFrame(frame);
  }
  const disconnected = () => { reader = createPadReader(); }; // a fresh one: nothing held
  // Something else took the focus (the mouse, the app): the frame mark goes. While the controller
  // is in use, a page item taking the focus is remembered for when the page redraws.
  const focused = (e) => {
    if (padEl && e.target !== padEl) { padEl.classList.remove("pad-focus"); padEl = null; }
    if (!padRecent()) return;
    const place = moving?.el === e.target ? placeOf(e.target, moving.items) : placeOf(e.target);
    if (place) lastFocus = { key: pageKey(), ...place };
  };

  // The mouse, a touch or the keyboard took over (console mode left, or the mouse anywhere): the
  // controller isn't in use any more, so pages drawn from now on leave the focus alone.
  const handedOver = () => { lastUsed = -Infinity; };
  const pointer = (e) => { if (e.isTrusted && POINTERS.has(e.pointerType) && !fromPad(e)) handedOver(); };
  const consoleChanged = (e) => { if (!e.detail?.on) handedOver(); };

  addEventListener("gamepadconnected", start);
  addEventListener("gamepaddisconnected", disconnected);
  document.addEventListener("visibilitychange", start);
  addEventListener("shelf:rendered", rendered);
  document.addEventListener("focusin", focused);
  addEventListener("pointerdown", pointer, true);
  addEventListener("shelf:console", consoleChanged);
  start();
  return () => {
    removeEventListener("gamepadconnected", start);
    removeEventListener("gamepaddisconnected", disconnected);
    document.removeEventListener("visibilitychange", start);
    removeEventListener("shelf:rendered", rendered);
    document.removeEventListener("focusin", focused);
    removeEventListener("pointerdown", pointer, true);
    removeEventListener("shelf:console", consoleChanged);
    cancelAnimationFrame(raf);
    raf = 0;
    letGo();
  };
}
