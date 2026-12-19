// The on-screen keyboard (console mode): docked at the bottom of the screen for typing into a field
// with the controller, search first. Laid out like a console's (owner, 2026-12-13): the number row
// always there, the action keys in a column on the right, names from the library suggested above
// the keys, and each key naming the controller's own button (PlayStation's or Xbox's). It types into the field itself and says "input", so the
// field's own handlers (the Search page's live search) run as they do for real typing. The field
// isn't focused meanwhile, so no system keyboard shows. gamepad.js moves it and sends it buttons.

import { api } from "./api.js";
import { consoleOn } from "./console.js";
import { padFamily } from "./padmap.js";
import { esc } from "./util.js";

// The number row stays; under it two pages, as on a console: the letters (LT for capitals) with
// what names and addresses use most (' , . and - / on the bottom row), and RT for the other symbols
// (AC/DC, Guns N' Roses, P!nk, Mr. Brightside, Jay-Z, a@b.c).
const NUMBERS = "1234567890";
const LETTERS = ["qwertyuiop", "asdfghjkl'", "zxcvbnm,."];
const SYMBOLS = ["!@#$%^&*()", "_+=:;\"?\\|`", "<>[]{}~€£"];

// The controller's buttons, as each kind of pad names them.
const GLYPHS = {
  xbox: { backspace: "X", left: "LB", right: "RB", caps: "LT", page: "RT", space: "Y", done: "Start" },
  playstation: { backspace: "□", left: "L1", right: "R1", caps: "L2", page: "R2", space: "△", done: "OPTIONS" },
};
let glyphs = GLYPHS.xbox;

/** The pad in use (the one touched last): its kind of buttons. */
function padGlyphs() {
  const pads = [...(navigator.getGamepads?.() ?? [])].filter((p) => p?.connected);
  const pad = pads.sort((a, b) => b.timestamp - a.timestamp)[0];
  return GLYPHS[padFamily(pad?.id)];
}

let root = null;  // #osk while it's open
let field = null; // the field it types into
let caret = 0;    // where the next letter goes in it
let draft = null; // in a field without a text cursor (number, email), the text typed so far
let page = "";    // the page it opened on
let room = null;  // { box, saved }: the styles changed to keep the field in sight above the keys
let caps = false;    // LT: capitals, until LT again (each opening starts without)
let symbols = false; // RT: the digits and symbols page rather than the letters

const pageKey = () => location.hash.split("?")[0] || "#/";

export const keyboardOpen = () => !!root;
export const keyboardRoot = () => root;
export const keyboardField = () => field;

// ---------- typing ----------

const text = () => draft ?? field.value;
const NUMBER_SO_FAR = /^-?\d*\.?\d*$/; // a number, or the start of one

/** Puts `insert` in place of the text from `start` to `end`, as typing would. */
function edit(insert, start, end) {
  const now = text();
  const next = now.slice(0, start) + insert + now.slice(end);
  if (field.type === "number" && !NUMBER_SO_FAR.test(next)) return; // a key that would make it no number
  if (draft === null) {
    field.setRangeText(insert, start, end, "end");
  } else { // no text cursor: the field takes the text when it's a value it can hold ("1." isn't yet)
    draft = next;
    const was = field.value;
    field.value = next;
    if (field.value !== next) field.value = was;
  }
  caret = start + insert.length;
  field.dispatchEvent(new Event("input", { bubbles: true }));
  show();
  suggestSoon();
}

const at = () => Math.min(caret, text().length);
const type = (insert) => edit(insert, at(), at());
const backspace = () => { if (at() > 0) edit("", at() - 1, at()); };
const clear = () => edit("", 0, text().length);
const moveCaret = (by) => { caret = Math.max(0, Math.min(text().length, at() + by)); show(); suggestSoon(); };

// ---------- suggestions ----------

let suggestTimer = 0;

/** The word the cursor is at the end of. */
const wordAt = () => text().slice(0, at()).match(/[^\s]*$/)[0];

/** Names from the library that finish the word (not for a password or a number, nor on the sign-in
 *  screen, where the server refuses until you're in), a moment after the last key; an answer for
 *  a word that has changed since is dropped. */
function suggestSoon() {
  clearTimeout(suggestTimer);
  const word = wordAt();
  if (!root || field.type === "password" || field.type === "number" || field.closest(".login") || word.length < 2) {
    drawSuggestions([]);
    return;
  }
  suggestTimer = setTimeout(() => {
    api.words(word).then((r) => {
      if (!root || wordAt() !== word) return; // typed on since
      const before = text().slice(0, at()).toLocaleLowerCase();
      drawSuggestions(r.words.filter((w) => !before.endsWith(w.toLocaleLowerCase()))); // not what's there already
    }, () => {});
  }, 150);
}

function drawSuggestions(list) {
  const row = root?.querySelector(".osk-suggest-row");
  if (!row) return;
  const had = row.contains(document.activeElement);
  row.innerHTML = list.map((w) => `<button class="btn osk-suggest" type="button" data-suggest="${esc(w)}">${esc(w)}</button>`).join("");
  if (had) rows()[0]?.[0]?.focus({ preventScroll: true, focusVisible: true });
}

/** Where `name` would start in the text before the cursor: at the earliest word from which what's
 *  typed is how the name begins ("metal ch" and "Metal Church": both words), else the last word. */
function startOf(name) {
  const before = text().slice(0, at());
  const lower = name.toLocaleLowerCase();
  for (let i = 0; i < before.length; i++) {
    if ((i === 0 || /\s/.test(before[i - 1])) && lower.startsWith(before.slice(i).toLocaleLowerCase())) return i;
  }
  return at() - wordAt().length;
}

/** A suggestion in place of what's typed of it; the focus back on the number row. */
function takeSuggestion(name) {
  edit(name, startOf(name), at());
  const numbers = root.querySelector('.osk-board .osk-row [data-key="1"]');
  numbers?.focus({ preventScroll: true, focusVisible: true });
}

/** Done (Search on a search box): what Enter does in the field, then closed. A made-up Enter
 *  doesn't send a form as a real one does: unless something took it, the form is sent here
 *  (not from a textarea, where Enter makes a new line and never sends the form). */
function done() {
  const form = field.localName === "textarea" ? null : field.form;
  const next = nextToFill(form);
  if (next) { closeKeyboard(); openKeyboard(next); return; }
  const unhandled = field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", bubbles: true, cancelable: true }));
  closeKeyboard();
  if (unhandled && form?.isConnected) form.requestSubmit();
}

/** In a form, the next field still to fill in after this one (the password after the username):
 *  Done goes on to it, as a console's Next does, instead of sending the form half filled. */
function nextToFill(form) {
  if (!form) return null;
  const all = [...form.elements];
  return all.slice(all.indexOf(field) + 1).find((el) => el.localName === "input" && !el.readOnly && !el.disabled
    && !el.value && (el.required || el.type === "password") && el.checkVisibility()) ?? null;
}

/** The typed text over the keys, with where the cursor is (the field above shows no cursor). */
function show() {
  if (!root) return;
  const value = field.type === "password" ? "•".repeat(text().length) : text();
  const [before, after] = root.querySelectorAll(".osk-text span");
  before.textContent = value.slice(0, at());
  after.textContent = value.slice(at());
}

// ---------- the keys ----------

const key = (ch) => `<button class="btn osk-key" type="button" data-key="${esc(ch)}">${esc(ch)}</button>`;
const glyph = (name) => `<b class="osk-glyph" aria-hidden="true">${esc(glyphs[name])}</b>`;
const action = (name, label, cls = "") =>
  `<button class="btn osk-key osk-action ${cls}" type="button" data-osk="${name}" aria-label="${esc(label)}">${
    name === "backspace" ? "⌫" : name === "left" ? "◀" : name === "right" ? "▶" : esc(label)}${glyphs[name] ? glyph(name) : ""}</button>`;

/** The rows of keys, top to bottom: the suggestions (when there are any), then the board's. */
const rows = () => [...root.querySelectorAll(".osk-suggest-row, .osk-board .osk-row")]
  .map((r) => [...r.querySelectorAll("button")]).filter((r) => r.length);

/** The board: the number row, the page's three rows (letters in the case LT set, or the symbols),
 *  the bottom row; the side column beside them. The focus stays on the same row and column. */
function drawKeys() {
  const board = root.querySelector(".osk-board");
  const old = [...board.querySelectorAll(".osk-row")].map((r) => [...r.querySelectorAll("button")]);
  const r = old.findIndex((row) => row.includes(document.activeElement));
  const c = r < 0 ? 0 : old[r].indexOf(document.activeElement);
  const page = symbols ? SYMBOLS : LETTERS.map((row) => (caps ? row.toUpperCase() : row));
  const search = field.type === "search";
  const side = [
    action("backspace", "Backspace"),
    `${action("left", "Cursor left")}${action("right", "Cursor right")}`,
    action("clear", "Clear"),
    "",
    action("done", search ? "Search" : "Done", "btn-primary osk-done"),
  ];
  const main = [
    [...NUMBERS].map(key).join(""),
    [...page[0]].map(key).join(""),
    [...page[1]].map(key).join(""),
    `${action("caps", "Caps", `osk-caps${caps ? " on" : ""}`)}${[...page[2]].map(key).join("")}`,
    `${action("page", symbols ? "ABC" : "&@#", "osk-page")}${action("space", "Space", "osk-space").replace("<button ", `<button data-key=" " `)}${key("-")}${key("/")}`,
  ];
  board.innerHTML = main.map((m, i) => `<div class="osk-row"><div class="osk-main">${m}</div><div class="osk-side">${side[i]}</div></div>`).join("");
  if (r < 0) return;
  const now = [...board.querySelectorAll(".osk-row")].map((row) => [...row.querySelectorAll("button")]);
  const row = now[r];
  row[Math.min(c, row.length - 1)].focus({ preventScroll: true, focusVisible: true });
}

function draw() {
  glyphs = padGlyphs();
  root = document.createElement("div");
  root.id = "osk";
  root.className = "osk";
  root.setAttribute("role", "group");
  root.setAttribute("aria-label", "Keyboard");
  root.innerHTML = `
    <div class="osk-text" aria-hidden="true"><span></span><i class="osk-caret"></i><span></span></div>
    <div class="osk-suggest-row osk-row" aria-label="Suggestions"></div>
    <div class="osk-board"></div>`;
  root.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || !field) return;
    if (b.dataset.key !== undefined) type(b.dataset.key);
    else if (b.dataset.suggest !== undefined) takeSuggestion(b.dataset.suggest);
    else if (b.dataset.osk === "backspace") backspace();
    else if (b.dataset.osk === "clear") clear();
    else if (b.dataset.osk === "done") done();
    else if (b.dataset.osk === "left") moveCaret(-1);
    else if (b.dataset.osk === "right") moveCaret(1);
    else if (b.dataset.osk === "space") type(" ");
    else if (b.dataset.osk === "caps") { caps = !caps; drawKeys(); }
    else if (b.dataset.osk === "page") { symbols = !symbols; drawKeys(); }
  });
  // In a modal dialog, it goes in the dialog (anything outside one is out of reach).
  (field.closest("dialog[open]") ?? document.body).append(root);
  drawKeys();
  show();
}

// ---------- the field in sight ----------

/** The box that scrolls `el` up and down. */
function scroller(el) {
  for (let n = el.parentElement; n && n !== document.body; n = n.parentElement) {
    if (/auto|scroll/.test(getComputedStyle(n).overflowY)) return n;
  }
  return document.scrollingElement;
}

/** Keeps the field above the keys: a dialog is lifted clear of them, a page gets room below its
 *  end; then the field is scrolled up into what's left. Undone by unmakeRoom. */
function makeRoom() {
  const keys = root.getBoundingClientRect().height;
  const dialog = field.closest("dialog[open]");
  const box = dialog ?? scroller(field);
  const zoom = box.currentCSSZoom || 1; // its own pixels are this many of the screen's
  const saved = dialog ? { marginBottom: box.style.marginBottom, maxHeight: box.style.maxHeight }
    : { paddingBottom: box.style.paddingBottom };
  room = { box, saved };
  if (dialog) {
    box.style.marginBottom = `${keys / zoom}px`;
    box.style.maxHeight = `${(innerHeight - keys) / zoom - 16}px`;
  } else {
    box.style.paddingBottom = `${parseFloat(getComputedStyle(box).paddingBottom) + keys / zoom}px`;
  }
  const under = field.getBoundingClientRect().bottom - root.getBoundingClientRect().top + 12;
  if (under > 0) {
    const s = scroller(field);
    s.scrollBy({ top: under / (s.currentCSSZoom || 1), behavior: "instant" });
  }
}

function unmakeRoom() {
  if (!room) return;
  Object.assign(room.box.style, room.saved);
  room = null;
}

// ---------- open and close ----------

const consoleChanged = (e) => { if (!e.detail?.on) closeKeyboard(); };
const pageChanged = () => { if (pageKey() !== page) closeKeyboard(); };

/** Opens the keyboard on `input`, with the focus on its first letter key. */
export function openKeyboard(input) {
  if (root && field !== input) closeKeyboard();
  if (!root) {
    field = input;
    caret = input.value.length;
    draft = input.selectionStart === null ? input.value : null; // null: it has a text cursor
    page = pageKey();
    caps = symbols = false;
    draw();
    makeRoom();
    addEventListener("shelf:console", consoleChanged);
    addEventListener("hashchange", pageChanged);
  }
  root.querySelector('.osk-board [data-key="q"]').focus({ preventScroll: true, focusVisible: true });
}

/** Closes it; the text stays. Out of console mode, the field takes the focus to go on typing. */
export function closeKeyboard() {
  if (!root) return;
  removeEventListener("shelf:console", consoleChanged);
  removeEventListener("hashchange", pageChanged);
  clearTimeout(suggestTimer);
  root.remove();
  root = null;
  unmakeRoom();
  const was = field;
  field = null;
  if (!consoleOn() && was.isConnected) was.focus({ preventScroll: true });
}

/** Moves between the keys: along the row, or to the nearest key above or below; round at the edges. */
export function keyboardMove(dir) {
  if (!root) return;
  const grid = rows();
  let r = grid.findIndex((row) => row.includes(document.activeElement));
  let next;
  if (r < 0) {
    next = grid[0][0];
  } else if (dir === "left" || dir === "right") {
    const row = grid[r];
    next = row[(row.indexOf(document.activeElement) + (dir === "right" ? 1 : row.length - 1)) % row.length];
  } else {
    const mid = (el) => { const b = el.getBoundingClientRect(); return (b.left + b.right) / 2; };
    const x = mid(document.activeElement);
    r = (r + (dir === "down" ? 1 : grid.length - 1)) % grid.length;
    next = grid[r].reduce((best, el) => (Math.abs(mid(el) - x) < Math.abs(mid(best) - x) ? el : best));
  }
  next.focus({ preventScroll: true, focusVisible: true });
}

/** The controller's other buttons on the keyboard: X ⌫, Y space, Start Done, LB / RB the cursor,
 *  LT capitals on and off, RT the symbols page and back. */
export function keyboardButton(name) {
  if (!root) return false;
  if (name === "lt") { caps = !caps; drawKeys(); }
  else if (name === "rt") { symbols = !symbols; drawKeys(); }
  else if (name === "x") backspace();
  else if (name === "y") type(" ");
  else if (name === "start") done();
  else if (name === "lb") moveCaret(-1);
  else if (name === "rb") moveCaret(1);
  else return false;
  return true;
}
