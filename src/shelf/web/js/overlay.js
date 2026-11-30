// A plugin overlay: one of a plugin's pages, played over the whole app for a short moment.
// Clicks, taps and scrolling go through it to the app underneath; only its ✕ takes a click.
// It ends when the page posts "shelf:overlay-done", on ✕, Esc, going to another screen, or
// after the time limit, and fades away.

export const DONE = "shelf:overlay-done";
const FADE = 400;

let current = null;   // { wrap, frame, cleanup }

/** Show `src` (a plugin page's address) over the app. A second overlay replaces the first. */
export function showOverlay(src, { timeout = 30000 } = {}) {
  closeOverlay(true);
  const wrap = document.createElement("div");
  wrap.className = "plugin-overlay";
  const frame = document.createElement("iframe");
  frame.title = "Plugin overlay";
  frame.tabIndex = -1;
  frame.setAttribute("allow", "autoplay");
  frame.setAttribute("referrerpolicy", "same-origin");
  frame.setAttribute("allowtransparency", "true");
  frame.src = src;
  const close = document.createElement("button");
  close.className = "plugin-overlay-close";
  close.type = "button";
  close.setAttribute("aria-label", "Close");
  close.textContent = "✕";
  wrap.append(frame, close);
  document.body.append(wrap);

  // `open` may have just changed the address for the screen underneath: that change is ours.
  // Only a different address after this one (the person going elsewhere) closes the overlay.
  const startHash = location.hash;
  const onMessage = (e) => { if (e.source === frame.contentWindow && e.data === DONE) closeOverlay(); };
  const onKey = (e) => { if (e.key === "Escape") closeOverlay(); };
  const onHash = () => { if (location.hash !== startHash) closeOverlay(); };
  const timer = setTimeout(() => closeOverlay(), timeout);
  close.addEventListener("click", () => closeOverlay());
  window.addEventListener("message", onMessage);
  window.addEventListener("keydown", onKey);
  window.addEventListener("hashchange", onHash);

  current = {
    wrap,
    cleanup() {
      clearTimeout(timer);
      window.removeEventListener("message", onMessage);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("hashchange", onHash);
    },
  };
}

/** Close the overlay showing now (if any): fading out, or at once. */
export function closeOverlay(now = false) {
  if (!current) return;
  const { wrap, cleanup } = current;
  current = null;
  cleanup();
  if (now) { wrap.remove(); return; }
  wrap.classList.add("closing");
  setTimeout(() => wrap.remove(), FADE);
}
