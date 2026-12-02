// The on-screen keyboard (console mode): docked at the bottom of the screen for typing into a field
// with the controller, search first. It types into the field itself and says "input", so the
// field's own handlers (the Search page's live search) run as they do for real typing. The field
// isn't focused meanwhile, so no system keyboard shows. gamepad.js moves it and sends it buttons.

import { consoleOn } from "./console.js";

const ROWS = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"];

let root = null;  // #osk while it's open
let field = null; // the field it types into
let caret = 0;    // where the next letter goes in it
let page = "";    // the page it opened on

const pageKey = () => location.hash.split("?")[0] || "#/";

export const keyboardOpen = () => !!root;
export const keyboardRoot = () => root;

// ---------- typing ----------

/** Puts `text` in place of the field's characters from `start` to `end`, as typing would. */
function edit(text, start, end) {
  const value = field.value;
  try {
    field.setRangeText(text, start, end, "end");
  } catch { // a field without a text cursor (number, email): the text is put together by hand
    field.value = value.slice(0, start) + text + value.slice(end);
  }
  caret = Math.min(start + text.length, field.value.length);
  field.dispatchEvent(new Event("input", { bubbles: true }));
  show();
}

const at = () => Math.min(caret, field.value.length);
const type = (text) => edit(text, at(), at());
const backspace = () => { if (at() > 0) edit("", at() - 1, at()); };
const clear = () => edit("", 0, field.value.length);
const moveCaret = (by) => { caret = Math.max(0, Math.min(field.value.length, at() + by)); show(); };

/** Done (Search on a search box): what Enter does in the field, then closed. */
function done() {
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", bubbles: true, cancelable: true }));
  closeKeyboard();
}

/** The typed text over the keys, with where the cursor is (the field above shows no cursor). */
function show() {
  if (!root) return;
  const value = field.type === "password" ? "•".repeat(field.value.length) : field.value;
  const [before, after] = root.querySelectorAll(".osk-text span");
  before.textContent = value.slice(0, at());
  after.textContent = value.slice(at());
}

// ---------- the keys ----------

const key = (ch) => `<button class="btn osk-key" type="button" data-key="${ch}">${ch}</button>`;

function draw() {
  const search = field.type === "search";
  root = document.createElement("div");
  root.id = "osk";
  root.className = "osk";
  root.setAttribute("role", "group");
  root.setAttribute("aria-label", "Keyboard");
  root.innerHTML = `
    <div class="osk-text" aria-hidden="true"><span></span><i class="osk-caret"></i><span></span></div>
    ${ROWS.map((row) => `<div class="osk-row">${[...row].map(key).join("")}</div>`).join("")}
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
  show();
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
    page = pageKey();
    draw();
    addEventListener("shelf:console", consoleChanged);
    addEventListener("hashchange", pageChanged);
  }
  // The field stays in sight above the keys.
  if (field.getBoundingClientRect().bottom > root.getBoundingClientRect().top) field.scrollIntoView({ block: "center" });
  root.querySelector('[data-key="q"]').focus({ preventScroll: true, focusVisible: true });
}

/** Closes it; the text stays. Out of console mode, the field takes the focus to go on typing. */
export function closeKeyboard() {
  if (!root) return;
  removeEventListener("shelf:console", consoleChanged);
  removeEventListener("hashchange", pageChanged);
  root.remove();
  root = null;
  const was = field;
  field = null;
  if (!consoleOn() && was.isConnected) was.focus({ preventScroll: true });
}

/** The rows of keys, top to bottom. */
const rows = () => [...root.querySelectorAll(".osk-row")].map((r) => [...r.querySelectorAll("button")]);

/** Moves between the keys: along the row, or to the nearest key above or below; round at the edges. */
export function keyboardMove(dir) {
  if (!root) return;
  const grid = rows();
  let r = grid.findIndex((row) => row.includes(document.activeElement));
  let next;
  if (r < 0) {
    next = root.querySelector('[data-key="q"]');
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

/** The controller's other buttons on the keyboard: X ⌫, Y space, Start Done, LB / RB the cursor. */
export function keyboardButton(name) {
  if (!root) return false;
  if (name === "x") backspace();
  else if (name === "y") type(" ");
  else if (name === "start") done();
  else if (name === "lb") moveCaret(-1);
  else if (name === "rb") moveCaret(1);
  else return false;
  return true;
}
