// A plugin overlay: one of a plugin's pages, played over the whole app for a short moment.
// Clicks, taps and scrolling go through it to the app underneath; only its ✕ takes a click (and
// the approval bar, if the page asks for something the person could allow).
// The page is sealed, like every plugin page (js/bridge.js). It ends when the page calls
// shelf.close() or posts "shelf:overlay-done", on ✕, Esc, going to another screen, or after the
// time limit, and fades away.

import { mountPluginFrame } from "./bridge.js";

export const DONE = "shelf:overlay-done";
const FADE = 400;

let current = null;   // { wrap, cleanup }

/** Show one of a plugin's pages ({plugin, page}) over the app. A second overlay replaces the first. */
export function showOverlay({ plugin, page }, { timeout = 30000, adapter } = {}) {
  closeOverlay(true);
  const wrap = document.createElement("div");
  wrap.className = "plugin-overlay";
  const stage = document.createElement("div");
  stage.className = "plugin-overlay-stage";
  const close = document.createElement("button");
  close.className = "plugin-overlay-close";
  close.type = "button";
  close.setAttribute("aria-label", "Close");
  close.textContent = "✕";
  wrap.append(stage, close);
  document.body.append(wrap);

  // `open` may have just changed the address for the screen underneath: that change is ours.
  // Only a different address after this one (the person going elsewhere) closes the overlay.
  const startHash = location.hash;
  let mounted = null;
  const me = {
    wrap,
    cleanup() {
      clearTimeout(timer);
      window.removeEventListener("message", onMessage);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("hashchange", onHash);
      mounted?.destroy();
    },
  };
  const done = () => { if (current === me) closeOverlay(); };
  const onMessage = (e) => { if (mounted && e.source === mounted.frame.contentWindow && e.data === DONE) done(); };
  const onKey = (e) => { if (e.key === "Escape") done(); };
  const onHash = () => { if (location.hash !== startHash) done(); };
  const timer = setTimeout(done, timeout);
  close.addEventListener("click", done);
  window.addEventListener("message", onMessage);
  window.addEventListener("keydown", onKey);
  window.addEventListener("hashchange", onHash);
  current = me;

  const options = { plugin, page, slot: "overlay", onClose: done };
  if (adapter) options.adapter = adapter;
  mountPluginFrame(stage, options).then((m) => {
    if (current === me) mounted = m;
    else m.destroy(); // closed while it was being set up
  }, () => done());
}

/** Close the overlay showing now (if any): fading out, or at once. */
export function closeOverlay(now = false) {
  if (!current) return;
  const { wrap, cleanup } = current;
  current = null;
  if (now) { cleanup(); wrap.remove(); return; }
  wrap.classList.add("closing");
  setTimeout(() => { cleanup(); wrap.remove(); }, FADE);
}
