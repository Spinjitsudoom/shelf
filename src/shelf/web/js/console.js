// Console mode: the app laid out for a controller across the room (a rail on the left, bigger
// everything, a simpler player bar). The look is all in style.css under body.console; this
// switches it on and off, and draws its settings page (#/console-settings).

import { settings } from "./settings.js";
import { group } from "./settingsnav.js";
import { row } from "./views.js";
import { esc } from "./util.js";
import { padHeld } from "./padmap.js";

const WIDE = matchMedia("(min-width: 761px)"); // narrower, the phone layout stays
const DOUBLED_MS = 150; // a click or key this soon after a controller press came from the controller too
const CURSOR_IDLE_MS = 3000; // a mouse moved in console mode shows its pointer this long after it stops
const MODIFIERS = new Set(["Shift", "Control", "Alt", "AltGraph", "Meta", "OS", "Super", "Hyper", "Fn", "FnLock",
  "CapsLock", "NumLock", "ScrollLock", "Symbol", "SymbolLock"]);

let lastPad = -Infinity;
let mounted = false;
let cursorTimer = 0;

export const consoleOn = () => document.body.classList.contains("console");

// The last few times console mode switched (or wouldn't), newest first, with what did it: shown on
// the Controller page, since what a controller sends alongside its presses differs by machine.
const changes = [];

function note(text) {
  if (changes[0]?.text === text) changes[0].at = new Date();
  else changes.unshift({ at: new Date(), text });
  changes.length = Math.min(changes.length, 8);
  showChanges();
}

/** The mouse pointer hidden (console mode, the controller in use) or shown. */
function hideCursor(hide) {
  clearTimeout(cursorTimer);
  document.documentElement.classList.toggle("no-cursor", hide && consoleOn());
}

/** Console mode on or off; on only in a wide window. Says "shelf:console" when it changes.
 *  [why] says what did it, for the Controller page. */
export function setConsole(on, why = "") {
  const next = !!on && WIDE.matches;
  if (on && !next && !consoleOn()) note(`Not on: the page is ${innerWidth} px wide (console mode needs over 760)`);
  if (next === consoleOn()) return;
  document.body.classList.toggle("console", next);
  hideCursor(next);
  note(`${next ? "On" : "Off"}${why ? `: ${why}` : ""}`);
  dispatchEvent(new CustomEvent("shelf:console", { detail: { on: next } }));
}

/** A controller press just happened. */
export function markPad(now = performance.now()) {
  lastPad = now;
  hideCursor(true);
}

/** The controller the app reads (gamepad.js reads the first one there too). */
function pad() {
  for (const p of navigator.getGamepads?.() ?? []) if (p) return p;
  return null;
}

/** True for a real event that came with a controller press (some controllers also click or type):
 *  soon after one, or while it's held (its click or key can come before the app reads the press). */
export function fromPad(e) {
  if (!e.isTrusted) return false;
  if (performance.now() - lastPad <= DOUBLED_MS) return true;
  const p = pad();
  return !!p && padHeld(p);
}

/** Starts in console mode if asked to, and leaves it for the mouse, a touch or the keyboard. */
export function mountConsole() {
  if (mounted) return;
  mounted = true;
  if (settings.get("consoleStart")) setConsole(true, "Start in console mode");

  // The controller already did what this event would do: it goes no further.
  const doubled = (e) => {
    if (!fromPad(e)) return false;
    e.preventDefault();
    e.stopImmediatePropagation();
    return true;
  };
  // The click that leaves console mode only leaves it: the layout changes under the pointer, so
  // whatever is there now isn't what was clicked.
  let swallow = false;
  addEventListener("click", (e) => {
    if (doubled(e) || !swallow || !e.isTrusted) return;
    swallow = false;
    e.preventDefault();
    e.stopImmediatePropagation();
  }, true);
  for (const type of ["mousedown", "contextmenu"]) addEventListener(type, doubled, true);
  addEventListener("pointerdown", (e) => {
    swallow = false;
    if (doubled(e)) return;
    if (!e.isTrusted || !["mouse", "pen", "touch"].includes(e.pointerType) || !consoleOn()) return;
    setConsole(false, `a ${e.pointerType} press`);
    swallow = true;
  }, true);
  addEventListener("keydown", (e) => {
    swallow = false; // a key's own click (Enter on a button) isn't the pointer's
    if (doubled(e)) return;
    if (e.isTrusted && !MODIFIERS.has(e.key)) setConsole(false, `the key ${e.key === " " ? "Space" : e.key}${e.code && e.code !== e.key ? ` (${e.code})` : ""}`);
  }, true);
  // The pointer stays hidden in console mode. A mouse that moves shows it (to click out of console
  // mode); still for a few seconds, or a controller press, and it hides again. Only real movement:
  // the browser also sends moves of nothing when the page changes under a still pointer.
  addEventListener("pointermove", (e) => {
    if (!e.isTrusted || e.pointerType !== "mouse" || !consoleOn() || !(e.movementX || e.movementY)) return;
    hideCursor(false);
    cursorTimer = setTimeout(() => hideCursor(true), CURSOR_IDLE_MS);
  }, { capture: true, passive: true });
  addEventListener("click", (e) => { if (e.target.closest?.("[data-console-exit]")) openExit(); });
  WIDE.addEventListener("change", () => { if (!WIDE.matches) setConsole(false, "the page got narrow"); });
}

/** The exit screen (the rail's Exit, or B on Home): close Shelf, leave console mode, or stay.
 *  In the desktop player Close Shelf quits the app (which Steam or a TV launcher then sees end).
 *  In a browser it closes the tab, which a browser only allows for some tabs (one opened by a
 *  script, or with no history to go back to): when it refuses, the screen comes back saying how
 *  to close the tab by hand. */
export function openExit({ refused = false } = {}) {
  if (document.querySelector("dialog.exit-dialog")) return;
  const app = typeof window.ShelfDesktop?.quit === "function";
  const keys = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘W" : "Ctrl+W";
  const d = document.createElement("dialog");
  d.className = "dialog exit-dialog";
  d.innerHTML = `
    <form method="dialog">
      <h2>${refused ? "This tab stays open" : app ? "Exit Shelf?" : "Close Shelf?"}</h2>
      ${refused ? `<p>Your browser doesn't let Shelf close this tab. Press ${keys}, or close it from the browser.</p>` : ""}
      <div class="exit-choices">
        ${refused ? "" : `<button class="btn btn-primary" type="button" data-exit="quit" autofocus>${app ? "Close Shelf" : "Close this tab"}</button>`}
        <button class="btn${refused ? " btn-primary" : ""}" type="button" data-exit="leave"${refused ? " autofocus" : ""}>Leave console mode</button>
        <button class="btn" type="button" data-exit="stay">Cancel</button>
      </div>
    </form>`;
  d.addEventListener("click", (e) => {
    const choice = e.target.closest("[data-exit]")?.dataset.exit;
    if (!choice) return;
    d.close();
    if (choice === "quit") app ? window.ShelfDesktop.quit() : closeTab();
    else if (choice === "leave") setConsole(false, "the exit screen");
  });
  d.addEventListener("close", () => d.remove());
  document.body.append(d);
  d.showModal();
}

/** Close the tab; a browser that won't just leaves it open (and says so in its console), so a
 *  moment later, still here, the exit screen says how to close it. */
function closeTab() {
  window.close();
  setTimeout(() => { if (!window.closed) openExit({ refused: true }); }, 300);
}

// A select like Settings' own; `attr` is data-setting (the app stores it) or data-console (this page does).
const choice = (attr, key, options, label, value = String(settings.get(key))) => `
  <select class="select" ${attr}="${key}" aria-label="${esc(label)}">
    ${options.map(([v, text]) => `<option value="${v}"${value === v ? " selected" : ""}>${esc(text)}</option>`).join("")}
  </select>`;

/** The Controller page: how the controller moves, starting in console mode, the seek step and the Mixer. */
export function consoleSettingsView(view) {
  view.innerHTML = `
    <div class="page set-page console-settings">
      <header class="page-head"><div><h1 class="page-title">Controller</h1>
        <p class="page-sub">How Shelf works with a game controller on this device.</p></div></header>
      <div class="settings">
        ${group("controller", "Controls", `
          ${row("Move with", "The other one seeks and changes the volume.",
            choice("data-setting", "padMove", [["stick", "Left stick"], ["dpad", "D-pad"]], "Move with"))}
          ${row("Start in console mode", "Shelf opens in console mode. A mouse click, a touch or a key still leaves it.",
            `<button class="switch" type="button" role="switch" data-setting="consoleStart" aria-checked="${!!settings.get("consoleStart")}" aria-label="Start in console mode"></button>`)}
          ${row("Seek step", "How far one press seeks.", choice("data-console", "seekStep", [["10", "10 s"], ["30", "30 s"]], "Seek step"))}
          ${row("Mixer", "The equalizer, balance and crossfade.", `<a class="btn" href="#/mixer"><svg><use href="#i-eq"/></svg>Open the Mixer</a>`)}`,
          { scope: "This device only" })}
        ${group("controller-seen", "What Shelf sees", `
          ${row("Controllers", "The first one is the one Shelf reads.", `<span class="pad-seen" id="pad-seen"></span>`)}
          ${row("Console mode lately", "When it switched, and what did it.", `<span class="pad-seen" id="console-changes"></span>`)}`,
          { scope: "This device only" })}
      </div>
    </div>`;
  showChanges();
  showPads();
  const timer = setInterval(() => { if (!view.querySelector("#pad-seen")) clearInterval(timer); else showPads(); }, 1000);
  // The seek step is a number of seconds (the app's own select handler would keep it as text).
  view.querySelector('[data-console="seekStep"]').addEventListener("change", (e) => {
    settings.set({ seekStep: Number(e.target.value) });
  });
}

const clock = (d) => d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

function showChanges() {
  const el = document.getElementById("console-changes");
  if (!el) return;
  el.innerHTML = changes.length
    ? changes.map((c) => `<span>${esc(clock(c.at))}  ${esc(c.text)}</span>`).join("")
    : "<span>No switches since Shelf opened.</span>";
}

function showPads() {
  const el = document.getElementById("pad-seen");
  if (!el) return;
  const pads = [...(navigator.getGamepads?.() ?? [])].filter(Boolean);
  const html = pads.length
    ? pads.map((p) => `<span>${esc(p.id)} · ${esc(p.mapping || "non-standard buttons")}${padHeld(p) ? " · pressed" : ""}</span>`).join("")
    : "<span>None yet (press a button: browsers show a controller only after one).</span>";
  if (el.innerHTML !== html) el.innerHTML = html;
}
