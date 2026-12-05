// A page that stays open for days (the desktop player kept in the tray, a pinned tab) keeps the
// app it first loaded, while new features come with the server's updates. When the server says
// it runs another version, the page loads again, at a moment it can't get in the way: nothing
// playing on this device and nobody using the page for a while. The service worker fetches the
// network first, so that load brings the new app (and its What's new).

export const IDLE_MS = 2 * 60_000; // nobody has touched the page for this long
const CHECK_MS = 10 * 60_000; // asks the server at least this often
const THROTTLE_MS = 60_000; // and at most this often when something nudges it (back in view, reconnected)
const TICK_MS = 30_000;
// Use of the page: pointer, keys, the wheel, and a controller's presses (they click and move focus).
const USE = ["pointerdown", "keydown", "wheel", "touchstart", "click", "focusin"];

/**
 * Watches for a newer server. `version` is the one this page came with; `playing()` says whether
 * this device is playing. Returns `check()` (ask now, at most once a minute) and `stop()`.
 */
export function watchServerVersion({
  version,
  playing,
  ping = () => fetch("api/ping", { cache: "no-store" }).then((r) => r.json()),
  reload = () => location.reload(),
  now = Date.now,
  target = globalThis,
  timers = true,
}) {
  let newer = false;
  let lastUse = now();
  let lastCheck = now(); // the page just loaded: it is the server's version
  let busy = false;
  const used = () => { lastUse = now(); };
  for (const type of USE) target.addEventListener?.(type, used, { capture: true, passive: true });

  const tryReload = () => {
    if (newer && !playing() && now() - lastUse >= IDLE_MS) { stop(); reload(); }
  };
  async function ask() {
    if (busy) return;
    busy = true;
    lastCheck = now();
    try {
      const s = await ping();
      if (s?.version && version && s.version !== version) newer = true;
    } catch { /* offline or restarting: next time */ }
    busy = false;
    tryReload();
  }
  const check = () => (newer ? tryReload() : now() - lastCheck >= THROTTLE_MS ? ask() : undefined);
  const tick = () => (newer ? tryReload() : now() - lastCheck >= CHECK_MS ? ask() : undefined);

  const onVisible = () => { if (target.document?.visibilityState === "visible") check(); };
  target.document?.addEventListener?.("visibilitychange", onVisible);
  const timer = timers ? setInterval(tick, TICK_MS) : 0;
  function stop() {
    clearInterval(timer);
    for (const type of USE) target.removeEventListener?.(type, used, { capture: true });
    target.document?.removeEventListener?.("visibilitychange", onVisible);
  }
  return { check, tick, stop, get newer() { return newer; } };
}
