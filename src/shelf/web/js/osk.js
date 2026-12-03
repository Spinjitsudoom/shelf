// The on-screen keyboard (console mode): docked at the bottom of the screen for typing into a field
// with the controller, search first. It types into the field itself and says "input", so the
// field's own handlers (the Search page's live search) run as they do for real typing. The field
// isn't focused meanwhile, so no system keyboard shows. gamepad.js moves it and sends it buttons.

import { consoleOn } from "./console.js";
import { esc } from "./util.js";

// Two pages, as on a console: the letters (LT for capitals), and RT for the digits and the symbols
// names and addresses need (AC/DC, Guns N' Roses, P!nk, Mr. Brightside, Jay-Z, a@b.c).
const LETTERS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"];
const SYMBOLS = ["1234567890", ".-'&/:@_!?"];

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
}

const at = () => Math.min(caret, text().length);
const type = (insert) => edit(insert, at(), at());
const backspace = () => { if (at() > 0) edit("", at() - 1, at()); };
const clear = () => edit("", 0, text().length);
const moveCaret = (by) => { caret = Math.max(0, Math.min(text().length, at() + by)); show(); };

/** Done (Search on a search box): what Enter does in the field, then closed. A made-up Enter
 *  doesn't send a form as a real one does: unless something took it, the form is sent here
 *  (not from a textarea, where Enter makes a new line and never sends the form). */
function done() {
  const form = field.localName === "textarea" ? null : field.form;
  const unhandled = field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", bubbles: true, cancelable: true }));
  closeKeyboard();
  if (unhandled && form?.isConnected) form.requestSubmit();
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

/** The rows of keys, top to bottom. */
const rows = () => [...root.querySelectorAll(".osk-row")].map((r) => [...r.querySelectorAll("button")]);

/** The page's keys (letters in the case LT set, or the symbols) and the hints for LT and RT. The
 *  focus stays on the same row and column where the page has one (the bottom row is always there). */
function drawKeys() {
  const grid = rows();
  const r = grid.findIndex((row) => row.includes(document.activeElement));
  const c = r < 0 ? 0 : grid[r].indexOf(document.activeElement);
  const bottom = r === grid.length - 1;
  const chars = symbols ? SYMBOLS : LETTERS.map((row) => (caps ? row.toUpperCase() : row));
  root.querySelector(".osk-keys").innerHTML =
    chars.map((row) => `<div class="osk-row">${[...row].map(key).join("")}</div>`).join("");
  const hint = root.querySelector(".osk-hint");
  hint.querySelector(".osk-caps").classList.toggle("on", caps);
  hint.querySelector(".osk-page").textContent = symbols ? "ABC" : "&123";
  if (r < 0) return;
  const now = rows();
  const row = bottom ? now.at(-1) : now[Math.min(r, now.length - 2)];
  row[Math.min(c, row.length - 1)].focus({ preventScroll: true, focusVisible: true });
}

function draw() {
  const search = field.type === "search";
  root = document.createElement("div");
  root.id = "osk";
  root.className = "osk";
  root.setAttribute("role", "group");
  root.setAttribute("aria-label", "Keyboard");
  root.innerHTML = `
    <div class="osk-top">
      <div class="osk-text" aria-hidden="true"><span></span><i class="osk-caret"></i><span></span></div>
      <div class="osk-hint" aria-hidden="true">
        <span class="osk-caps"><b>LT</b> Caps</span><span><b>RT</b> <span class="osk-page"></span></span>
      </div>
    </div>
    <div class="osk-keys"></div>
    <div class="osk-row">
      <button class="btn osk-key osk-space" type="button" data-key=" ">Space</button>
      <button class="btn osk-key osk-wide" type="button" data-osk="backspace" aria-label="Backspace">⌫</button>
      <button class="btn osk-key osk-wide" type="button" data-osk="clear">Clear</button>
      <button class="btn btn-primary osk-key osk-wide" type="button" data-osk="done">${search ? "Search" : "Done"}</button>
    </div>`;
  root.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || !field) return;
    if (b.dataset.key !== undefined) type(b.dataset.key);
    else if (b.dataset.osk === "backspace") backspace();
    else if (b.dataset.osk === "clear") clear();
    else if (b.dataset.osk === "done") done();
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
  rows()[0][0].focus({ preventScroll: true, focusVisible: true });
}

/** Closes it; the text stays. Out of console mode, the field takes the focus to go on typing. */
export function closeKeyboard() {
  if (!root) return;
  removeEventListener("shelf:console", consoleChanged);
  removeEventListener("hashchange", pageChanged);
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
