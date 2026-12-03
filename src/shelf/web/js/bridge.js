// The host side of the plugin bridge (toolkit 1.4). A plugin page is sealed: it runs in
// <iframe sandbox="allow-scripts">, with an opaque origin and no cookie, and reaches Shelf only by
// posting messages to the app around it (js/shelf-page.js is its side). This module shows those
// frames and answers their messages:
//
// - It takes one hello from its own frame (e.source), carrying a port the page made. Calls and
//   answers go over that port only, with the frame's random channel, so a document the frame
//   loads later (another address) can never use the bridge.
// - It checks each call against the permissions the server gave with the frame's signed link, and
//   shows an approval bar for one the person could still allow. Before a guarded call (playback,
//   history, my_music) it asks the server again when what it knows is over 30 s old, so a plugin
//   turned off (or a permission taken back) since stops there; a plugin that's off is closed.
// - Pages write their own routes as /api/plugins/<id>/…; it sends them only to
//   /api/plugin-routes/<that plugin>/… (the plugin's routes and nothing else of Shelf's), and their
//   storage only to /api/plugin-store/<that plugin>/…, signed in as the person.
// - It limits rates: 20 calls a second from one frame, and play at most once a second.
// - Playback, opening things, toasts and the app's colours go to an adapter: webAdapter (below) in
//   the web app, androidAdapter (below) on plugin-frame.html, the Android app's host page.
// - A frame gets one document. One that loads another, says hello twice, or never says hello
//   within 3 s is taken away and the server notes it ("left Shelf"); a full page is shown again
//   from a fresh signed link. Links between a plugin's own pages go through shelf.open.
//
// It imports nothing at load time, so a host page with no app around it can use it too.

const VERSION = "1.4";
const PER_SECOND = 20;     // calls one frame may make in a second
const PLAY_GAP = 1000;     // ms between plays, across all of one plugin's frames
const HELLO_WAIT = 3000;   // ms a loaded frame has to have said hello, and that its page loaded
const STABLE = 10000;      // ms a page has to stay put before it may be shown again twice more
const COVER_AGE = 50 * 60 * 1000; // cover links are signed for an hour: fetch a new signature before that
const PERMS_AGE = 30 * 1000; // a guarded call first asks again what the frame may do, when that's older than this
const CONTEXT_WAIT = 1500; // ms the welcome waits for the person's name and colours; they follow if slower
const LINK_GAP = 2000;     // ms after one "Open …?" question before another
const MAX_SONGS = 500;
const METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"];
// What each guarded call needs. Everything else is always allowed.
const GUARDED = {
  play: "playback", queue: "playback", pause: "playback", resume: "playback", next: "playback",
  previous: "playback", seek: "playback",
  "history.plays": "history", "history.likes": "history",
  like: "my_music", addToPlaylist: "my_music",
};

const enc = encodeURIComponent;
const refusal = (plugin, name) => `${plugin} needs the "${name}" permission: add it to plugin.toml`;
const isId = (x) => Number.isSafeInteger(x) && x > 0;

const lastPlay = new Map(); // plugin -> when it last played (performance.now)
let asking = false, askedAt = -Infinity; // an "Open …?" question, for every frame

let defaultAdapter = null;
/** The adapter frames use when the caller doesn't pass one (the web app sets webAdapter at start). */
export function useAdapter(adapter) { defaultAdapter = adapter; }

async function why(res) {
  try {
    const d = (await res.json()).detail;
    if (typeof d === "string") return d;
  } catch { /* not JSON */ }
  return res.status === 404 ? "This plugin isn't on for you" : `Shelf answered ${res.status}`;
}

/** Shelf's own API, signed in as the person (the frame never is). */
async function apiJson(method, path, body) {
  const res = await fetch(new URL(`api/${path}`, document.baseURI), {
    method, credentials: "same-origin",
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const err = new Error(await why(res));
    err.status = res.status;
    throw err;
  }
  return res.status === 204 ? null : res.json();
}

function channel() {
  return [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** One of the plugin's own routes. Pages write /api/plugins/<id>/<path>; the bridge sends them to
 *  /api/plugin-routes/<id>/<path>, which runs the plugin's routes and nothing else (Shelf's own
 *  /api/plugins/<id>/me and /api/plugins/store/… are out of reach), and never outside it. */
function ownUrl(plugin, path) {
  const base = new URL(`api/plugin-routes/${enc(plugin)}/`, document.baseURI);
  const raw = String(path ?? "").replace(/^\/+/, "");
  if (raw.includes("\\")) throw new Error("Not one of this plugin's addresses");
  const url = new URL(raw, base);
  if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname)) throw new Error("Not one of this plugin's addresses");
  for (const part of url.pathname.slice(base.pathname.length).split("/")) {
    let plain = part;
    try { plain = decodeURIComponent(part); } catch { /* left as it is */ }
    if (plain === "." || plain === ".." || plain.includes("/") || plain.includes("\\")) throw new Error("Not one of this plugin's addresses");
  }
  url.hash = "";
  return url;
}

function songIds(ids) {
  if (!Array.isArray(ids) || !ids.length || ids.length > MAX_SONGS || !ids.every(isId)) {
    throw new Error(`Songs are given as a list of 1 to ${MAX_SONGS} song ids`);
  }
  return ids;
}

function storeKey(key) {
  key = String(key);
  if (!/^[A-Za-z0-9_.:-]{1,100}$/.test(key) || key === "." || key === "..") {
    throw new Error("A store key is 1 to 100 letters, digits, _ . : or - (and not . or ..)");
  }
  return enc(key);
}

/** Where shelf.open may go: an album, playlist or artist, or another of the plugin's own pages. */
function target(plugin, t) {
  if (!t || typeof t !== "object") throw new Error("open takes {album}, {playlist}, {artist} or {page}");
  if (t.album != null) { if (!isId(t.album)) throw new Error("album is an album id"); return { album: t.album }; }
  if (t.playlist != null) { if (!isId(t.playlist)) throw new Error("playlist is a playlist id"); return { playlist: t.playlist }; }
  if (t.artist != null) {
    if (typeof t.artist !== "string" || !t.artist.trim() || t.artist.length > 300) throw new Error("artist is an artist's name");
    return { artist: t.artist };
  }
  if (t.page != null) {
    const page = String(t.page);
    if (!page || page.length > 300 || page.startsWith("/") || /[\\:?#]/.test(page) || page.split("/").some((p) => p === ".." || p === ".")) {
      throw new Error("page is one of the plugin's own pages, like other.html");
    }
    return { plugin, page };
  }
  throw new Error("open takes {album}, {playlist}, {artist} or {page}");
}

/** One "Open …?" question at a time, and not again straight after: a page can't nag. */
async function askToOpen(open, url) {
  if (asking || performance.now() - askedAt < LINK_GAP) throw new Error("Wait a moment before opening another link");
  asking = true;
  try { return await open(url); } finally { asking = false; askedAt = performance.now(); }
}

function webOpenLink(url) {
  if (!confirm(`Open ${url.host}?`)) return false;
  window.open(url.href, "_blank", "noopener");
  return true;
}

const REMOUNTS = 2; // a full page that keeps leaving is shown again at most this often in a row, then closed

/**
 * Show one of a plugin's pages, sealed, in `container`, and answer its bridge calls.
 * slot: "page" (a full page), "overlay" (over the app) or "panel" (on an album, playlist, artist or
 * Now Playing; `item` is what it's on and `kind` its kind). `onClose` runs on shelf.close() (and when
 * an overlay's page leaves Shelf); `onResize(px)` after a panel's height changes. `ask: false` shows
 * no approval bar (somewhere the person can't tap it): a call it lacks the permission for is refused.
 * Resolves to {frame, destroy}; `frame` is the one showing now. Rejects when the plugin isn't on for
 * the person (or the page doesn't exist).
 *
 * The frame gets one document. If it loads another (the page sent it elsewhere, wherever to), or
 * says hello a second time, Shelf reports it ("left Shelf") and takes the frame away: a full page
 * is shown again from a fresh signed link (at most twice in a row; a page that then stays put for
 * 10 s starts afresh), an overlay or panel is closed.
 */
export async function mountPluginFrame(container, options = {}) {
  let current = null, closed = false, remounts = 0;
  const handle = {
    frame: null,
    destroy() { closed = true; current?.destroy(); },
  };
  async function show() {
    const m = await mountOnce(container, options, gone, () => { remounts = 0; }, off);
    if (closed) { m.destroy(); return; }
    current = m;
    handle.frame = m.frame;
  }
  async function gone(name) {
    if (closed) return;
    if (options.slot === "overlay") { options.onClose?.(); return; }
    if ((options.slot ?? "page") === "page" && remounts < REMOUNTS) {
      remounts++;
      try { await show(); return; } catch { /* turned off since: say so below */ }
    }
    const note = document.createElement("p");
    note.className = "plugin-left";
    note.textContent = `${name}'s page left Shelf, so Shelf closed it.`;
    container.append(note);
  }
  // The plugin was turned off (or the person may no longer use it) while its page was open.
  function off(name) {
    if (closed) return;
    closed = true;
    if (options.slot === "overlay") { options.onClose?.(); return; }
    const note = document.createElement("p");
    note.className = "plugin-left";
    note.textContent = `${name} isn't on for you any more, so Shelf closed its page.`;
    container.append(note);
  }
  await show();
  return handle;
}

async function mountOnce(container, { plugin, page = "index.html", slot = "page", item = null, kind = null,
                                      adapter = defaultAdapter, onClose = null, onResize = null, ask = true } = {}, gone, stable, off) {
  const frameInfo = () => apiJson("GET", `plugin-frames/${enc(plugin)}?page=${enc(page)}`);
  // The person's name and the app's colours, asked for alongside the frame's own details.
  const base = Promise.resolve().then(() => adapter?.context?.()).then((b) => b || {}, () => ({}));
  let info = await frameInfo();
  let refreshing = null; // one frame-info request at a time (new cover signatures, fresh permissions)
  let infoAt = Date.now();
  let perms = new Set(info.permissions || []);
  let missing = info.missing || [];
  const ch = channel();
  const declined = new Set();   // asked and said no to, while this frame is open
  const pending = new Map();    // permission -> calls waiting for Allow
  const times = [];
  let hellos = 0, loads = 0, loaded = false, welcomed = false, dead = false, watchdog = 0, settled = 0, steady = 0;
  let bar = null, unsubscribe = null;
  let port = null; // the page's own port, from its hello: calls and answers go over it only

  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-scripts");
  frame.setAttribute("allow", "autoplay");
  frame.setAttribute("referrerpolicy", "same-origin");
  frame.title = info.name || plugin;
  if (slot === "page") frame.className = "plugin-frame";
  if (slot === "panel") frame.className = "plugin-panel-frame";
  if (slot === "overlay") { frame.tabIndex = -1; frame.setAttribute("allowtransparency", "true"); }
  frame.src = info.src; // set before it's in the document, so there's no blank page to load first

  const toFrame = (msg) => { if (!dead) port?.postMessage(msg); };
  const emit = (event, data) => { if (hellos) toFrame({ shelf: 1, ch, event, data }); };

  // What the frame may do now, from the server. A 404 means the plugin isn't on for the person any
  // more: the frame goes (nothing is reported: the page did nothing wrong) and the call fails.
  function refreshInfo() {
    refreshing ??= frameInfo().then((fresh) => {
      info = { ...info, coverSig: fresh.coverSig };
      infoAt = Date.now();
      const before = [...perms].join();
      perms = new Set(fresh.permissions || []);
      missing = fresh.missing || [];
      if ([...perms].join() !== before) emit("permissions", [...perms]);
    }, (err) => {
      if (err?.status === 404) turnedOff();
      throw err;
    }).finally(() => { refreshing = null; });
    return refreshing;
  }
  function turnedOff() {
    if (dead) return;
    destroy();
    off?.(info.name || plugin);
  }
  // A 404 from the plugin's routes or store may just be its own answer: ask the frame info to be sure.
  const checkOn = (status) => { if (status === 404) refreshInfo().catch(() => {}); };

  // A slow server never holds the page up: after CONTEXT_WAIT the welcome goes without the
  // person's name and colours, and they follow as a "context" event.
  async function welcome() {
    const context = (b) => ({ slot, kind, item, user: b.user ?? null, theme: b.theme ?? null });
    const quick = await Promise.race([base, new Promise((r) => setTimeout(() => r(null), CONTEXT_WAIT))]);
    if (dead) return;
    toFrame({ shelf: 1, welcome: true, ch, version: VERSION, permissions: [...perms], context: context(quick || {}) });
    welcomed = true;
    checkLoaded();
    if (!quick) base.then((b) => emit("context", context(b)));
    if (!unsubscribe && adapter?.subscribe) unsubscribe = adapter.subscribe(emit);
  }

  // ---- the approval bar: "<name> wants to: … [Allow]" for a permission it asks for but hasn't got ----
  function drawBar() {
    const names = [...pending.keys()];
    if (!names.length) { bar?.remove(); bar = null; return; }
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "plugin-approve";
      bar.setAttribute("role", "group");
      container.prepend(bar);
    }
    const text = document.createElement("span");
    text.textContent = `${info.name} wants to: ${names.map((n) => missing.find((m) => m.name === n)?.text ?? n).join(" · ")}`;
    const allow = document.createElement("button");
    allow.type = "button";
    allow.className = "btn btn-small btn-primary";
    allow.dataset.allow = "";
    allow.textContent = "Allow";
    allow.addEventListener("click", async () => {
      allow.disabled = true; // one question at a time
      try { await allowNow(names); } finally { allow.disabled = false; }
    });
    const no = document.createElement("button");
    no.type = "button";
    no.className = "btn btn-small";
    no.dataset.decline = "";
    no.textContent = "Not now";
    no.addEventListener("click", declineAll);
    bar.replaceChildren(text, allow, no);
  }

  function settle(name, error) {
    const waiting = pending.get(name) || [];
    pending.delete(name);
    for (const w of waiting) error ? w.reject(error) : w.resolve();
  }

  async function allowNow(names) {
    const needs = names.map((n) => missing.find((m) => m.name === n)).filter(Boolean);
    let approve = needs.map((n) => n.name);
    if (adapter?.confirm) {
      const said = await adapter.confirm({ id: plugin, name: info.name }, needs);
      if (!said?.length) return; // the bar stays
      approve = approve.filter((n) => said.includes(n));
    }
    if (dead || !approve.length) return;
    try {
      const got = await apiJson("POST", `plugin-grants/${enc(plugin)}`, { approve }); // only what was allowed
      perms = new Set(got.permissions || []);
      missing = got.missing || [];
    } catch (err) {
      for (const n of approve) settle(n, err);
      drawBar();
      return;
    }
    emit("permissions", [...perms]);
    for (const n of approve) settle(n, perms.has(n) ? null : new Error(refusal(plugin, n)));
    drawBar();
  }

  function declineAll() {
    for (const n of [...pending.keys()]) { declined.add(n); settle(n, new Error(refusal(plugin, n))); }
    drawBar();
  }

  function approval(name) {
    if (!ask || declined.has(name) || !missing.some((m) => m.name === name)) return Promise.reject(new Error(refusal(plugin, name)));
    return new Promise((resolve, reject) => {
      if (!pending.has(name)) pending.set(name, []);
      pending.get(name).push({ resolve, reject });
      drawBar();
    });
  }

  // ---- the calls ----
  const stored = (method, path, body) => apiJson(method, path, body).catch((err) => { checkOn(err?.status); throw err; });
  const control = (name, arg) => { if (!adapter?.control) throw new Error("not in this Shelf"); return adapter.control(name, arg); };
  const calls = new Map(Object.entries({
    async fetch(req) { // the page's own fetch("/api/plugins/<id>/…"), whole
      const method = String(req?.method || "GET").toUpperCase();
      if (!METHODS.includes(method)) throw new Error(`Plugin routes don't take ${method}`);
      const body = method === "GET" || method === "HEAD" || req.body == null ? undefined : String(req.body);
      const res = await fetch(ownUrl(plugin, req?.path), {
        method, credentials: "same-origin", body,
        headers: req?.type && body !== undefined ? { "Content-Type": String(req.type) } : undefined,
      });
      checkOn(res.status);
      const type = res.headers.get("content-type");
      return { status: res.status, statusText: res.statusText, headers: type ? { "content-type": type } : {}, body: await res.text() };
    },
    async call(method, path, body) {
      method = String(method || "GET").toUpperCase();
      if (!METHODS.includes(method)) throw new Error(`Plugin routes don't take ${method}`);
      const send = body != null && method !== "GET" && method !== "HEAD";
      const res = await fetch(ownUrl(plugin, path), {
        method, credentials: "same-origin",
        headers: send ? { "Content-Type": "application/json" } : undefined,
        body: send ? JSON.stringify(body) : undefined,
      });
      checkOn(res.status);
      if (!res.ok) throw new Error(await why(res));
      const text = await res.text();
      return text ? JSON.parse(text) : null;
    },
    "store.get": async (key) => (await stored("GET", `plugin-store/${enc(plugin)}/${storeKey(key)}`)).value,
    "store.set": async (key, value) => { await stored("PUT", `plugin-store/${enc(plugin)}/${storeKey(key)}`, { value: value ?? null }); },
    "shared.get": async (key) => (await stored("GET", `plugin-store/${enc(plugin)}/${storeKey(key)}?shared=1`)).value,
    nowPlaying: () => adapter?.nowPlaying?.() ?? { song: null, playing: false, position: 0, from: null, device: null },
    async play(ids, opts) {
      if (!adapter?.play) throw new Error("not in this Shelf");
      const start = Number.isSafeInteger(opts?.start) && opts.start >= 0 ? opts.start : 0;
      await adapter.play(songIds(ids), { start, shuffle: !!opts?.shuffle, from: info.name });
    },
    async queue(ids, opts) {
      if (!adapter?.queue) throw new Error("not in this Shelf");
      await adapter.queue(songIds(ids), { next: !!opts?.next });
    },
    pause: () => control("pause"),
    resume: () => control("resume"),
    next: () => control("next"),
    previous: () => control("previous"),
    seek(seconds) {
      if (!Number.isFinite(seconds) || seconds < 0) throw new Error("seek takes a number of seconds");
      return control("seek", seconds);
    },
    "history.plays": (opts) => {
      const q = new URLSearchParams();
      if (Number.isFinite(opts?.since)) q.set("since", String(opts.since));
      if (Number.isSafeInteger(opts?.limit)) q.set("limit", String(Math.max(1, Math.min(opts.limit, 20000))));
      const query = q.toString();
      return apiJson("GET", `history${query ? `?${query}` : ""}`);
    },
    "history.likes": () => apiJson("GET", "likes"),
    async like(songId) {
      if (!isId(songId)) throw new Error("like takes a song id");
      await apiJson("PUT", `likes/${songId}`);
      adapter?.refresh?.("likes");
    },
    async addToPlaylist(playlistId, ids) {
      if (!isId(playlistId)) throw new Error("addToPlaylist takes a playlist id");
      const r = await apiJson("POST", `playlists/${playlistId}/tracks`, { trackIds: songIds(ids) });
      adapter?.refresh?.("playlists");
      return r;
    },
    async open(t) {
      if (!adapter?.open) throw new Error("not in this Shelf");
      await adapter.open(target(plugin, t));
    },
    async openLink(link) {
      let url;
      try { url = new URL(String(link)); } catch { throw new Error("openLink takes a full https:// or http:// address"); }
      if (url.protocol !== "https:" && url.protocol !== "http:") throw new Error("openLink takes a full https:// or http:// address");
      return !!(await askToOpen(adapter?.openLink ? (u) => adapter.openLink(u.href) : webOpenLink, url));
    },
    message(text) { adapter?.message?.(String(text ?? "").slice(0, 300)); },
    close() { adapter?.close?.(); onClose?.(); },
    async cover(what) {
      const kind = what?.album != null ? "album" : what?.song != null ? "song" : null;
      const id = kind && what[kind];
      if (!isId(id)) throw new Error("cover takes {album: id} or {song: id}");
      if (Date.now() - infoAt > COVER_AGE) await refreshInfo(); // a panel open for a long time: a new signature first
      const url = new URL(`api/plugin-covers/${kind}/${id}`, document.baseURI);
      url.searchParams.set("plugin", plugin);
      url.searchParams.set("sig", info.coverSig);
      if (Number.isSafeInteger(what.size)) url.searchParams.set("size", String(Math.max(32, Math.min(what.size, 2000))));
      return url.href;
    },
    resize(px) {
      if (!Number.isFinite(px) || px < 0) throw new Error("resize takes a height in pixels");
      if (slot === "panel") {
        const h = Math.round(Math.min(px, window.innerHeight * 0.6));
        frame.style.height = `${h}px`;
        frame.hidden = h === 0;
      }
      adapter?.resize?.(px);
      onResize?.(px);
    },
  }));

  function overLimit(call) {
    const now = performance.now();
    while (times.length && now - times[0] >= 1000) times.shift();
    if (times.length >= PER_SECOND) return true;
    if (call === "play") {
      if (now - (lastPlay.get(plugin) ?? -Infinity) < PLAY_GAP) return true;
      lastPlay.set(plugin, now);
    }
    times.push(now);
    return false;
  }

  async function answer(id, call, args) {
    try {
      if (overLimit(call)) throw new Error("too many calls");
      const fn = calls.get(call);
      if (!fn) throw new Error("not in this Shelf");
      const need = GUARDED[call];
      if (need && Date.now() - infoAt > PERMS_AGE) await refreshInfo(); // turned off or taken back since?
      if (dead) throw new Error("The page closed");
      if (need && !perms.has(need)) await approval(need);
      const value = await fn(...args);
      toFrame({ shelf: 1, ch, id, ok: true, value: value ?? null });
    } catch (err) {
      toFrame({ shelf: 1, ch, id, ok: false, error: String(err?.message || err) });
    }
  }

  // Only a hello arrives on the window, and only one, carrying the page's port.
  const onMessage = (e) => {
    if (dead || !e.source || e.source !== frame.contentWindow) return;
    const d = e.data;
    if (!d || typeof d !== "object" || d.shelf !== 1 || d.hello !== true) return;
    if (hellos) { left("said hello again"); return; }
    if (!e.ports?.[0]) return;
    hellos = 1;
    port = e.ports[0];
    port.onmessage = onCall;
    welcome();
    steady = setTimeout(() => { if (!dead) stable?.(); }, STABLE);
  };
  const onCall = (e) => {
    const d = e.data;
    if (dead || !d || typeof d !== "object" || d.shelf !== 1 || d.ch !== ch) return;
    if (d.loaded === true) { loaded = true; return; } // its own document finished loading
    if (typeof d.call !== "string" || !Number.isSafeInteger(d.id)) return;
    answer(d.id, d.call, Array.isArray(d.args) ? d.args : []);
  };

  // The page sent its frame somewhere else: the frame goes, and the server notes it.
  function left(why) {
    if (dead) return;
    console.warn(`${plugin}: its page ${why}, so Shelf closed it (it left Shelf)`);
    fetch(new URL(`api/plugin-frames/${enc(plugin)}/left`, document.baseURI), { method: "POST", credentials: "same-origin" }).catch(() => {});
    destroy();
    gone?.(info.name || plugin);
  }
  // The frame's first load must be its page's (which said hello and, over its port, that it
  // loaded): a page that sends its frame elsewhere before it has finished loading is caught too.
  // The page can only say it loaded once it has its welcome, so that wait starts at the later of
  // the frame's load and the welcome: a slow server doesn't close a good page.
  const onLoad = () => {
    loads++;
    if (loads > 1) { left("loaded another address"); return; }
    watchdog = setTimeout(() => { if (!hellos) left("loaded without Shelf's bridge"); }, HELLO_WAIT);
    checkLoaded();
  };
  function checkLoaded() {
    if (loaded || !welcomed || !loads || settled) return;
    settled = setTimeout(() => { if (!loaded) left("loaded another address before it finished loading"); }, HELLO_WAIT);
  }

  function destroy() {
    if (dead) return;
    dead = true;
    clearTimeout(watchdog);
    clearTimeout(settled);
    clearTimeout(steady);
    window.removeEventListener("message", onMessage);
    frame.removeEventListener("load", onLoad);
    try { unsubscribe?.(); } catch { /* already gone */ }
    for (const n of [...pending.keys()]) settle(n, new Error("The page closed"));
    try { port?.close(); } catch { /* gone */ }
    bar?.remove();
    frame.remove();
  }

  window.addEventListener("message", onMessage);
  frame.addEventListener("load", onLoad);
  container.append(frame);
  return { frame, destroy };
}

// ---------- the web app's adapter ----------

const THEME_VARS = { tray: "--tray", sleeve: "--sleeve", ink: "--ink", ink2: "--ink-2", rule: "--rule", accent: "--cobalt", accent_ink: "--cobalt-ink" };

function appTheme() {
  const root = document.documentElement;
  const set = root.dataset.theme;
  const dark = set === "dark" || (set !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  const css = getComputedStyle(root);
  const colors = {};
  for (const [name, v] of Object.entries(THEME_VARS)) colors[name] = css.getPropertyValue(v).trim();
  return { dark, colors };
}

function fromContext(c) {
  const m = /^#\/(album|playlist|artist)\/(.+)$/.exec(c?.href || "");
  if (!m) return null;
  if (m[1] === "artist") { try { return { artist: decodeURIComponent(m[2]) }; } catch { return null; } }
  const id = Number(m[2]);
  return Number.isSafeInteger(id) ? { [m[1]]: id } : null;
}

const songOf = (t) => ({ id: t.id, title: t.title ?? "", artist: t.artist ?? "", artists: t.artists ?? null, album: t.album ?? "",
                         albumId: t.albumId ?? null, duration: t.duration ?? null, kind: t.kind || "song" });

/** What a plugin page is told while nothing plays, and in a private session. */
const NOTHING_PLAYING = () => ({ song: null, playing: false, position: 0, from: null, device: null });

/** A private session, from the app's settings (passed in: this module imports nothing): whether
 *  it's on, and a way to hear it switched. */
export const privateSessionOf = (settings) => ({
  on: () => !!settings.get("privateSession"),
  onChange: (fn) => settings.onChange((patch) => { if ("privateSession" in patch) fn(); }),
});

/** What a Now Playing panel is opened on: the playing song, or nothing in a private session
 *  (`privacy` as privateSessionOf). */
export const nowPlayingItem = (player, privacy = null) => (privacy?.on() ? null : player.current ?? null);

/** The web app's adapter: `player` is the Connect controller, so when another device is playing,
 *  playback goes to it the way the app's own buttons do. `privacy` (privateSessionOf): in a private
 *  session plugin pages see nothing playing and get no song or state events, so a page that can
 *  reach the internet can't send out what you play. */
export function webAdapter(player, privacy = null) {
  let me = null;
  const hidden = () => !!privacy?.on();
  const songs = async (ids) => {
    const found = await apiJson("GET", `tracks?ids=${ids.join(",")}`);
    if (!found.length) throw new Error("None of those songs are in this library");
    return found;
  };
  const nowPlaying = () => {
    if (hidden()) return NOTHING_PLAYING();
    const t = player.current;
    const device = player.remoteMode ? player.activeDevice?.name : player.self?.name;
    return { song: t ? songOf(t) : null, playing: !!player.playing, position: Number(player.position) || 0,
             from: fromContext(player.context), device: device ?? null };
  };
  return {
    async play(ids, { start = 0, shuffle = false, from = "" } = {}) {
      const tracks = await songs(ids);
      const first = tracks.findIndex((t) => t.id === ids[start]);
      player.playList(tracks, Math.max(0, first), { shuffle, context: { label: from || "A plugin", href: location.hash } });
    },
    async queue(ids, { next = false } = {}) {
      const tracks = await songs(ids);
      if (next) player.playNext(tracks);
      else player.addToQueue(tracks);
    },
    control(name, arg) {
      switch (name) {
        case "pause": return void player.pause();
        case "resume": return void player.play();
        case "next": return void player.next();
        case "previous": return void player.prev();
        case "seek": return void player.seek(arg);
        default: throw new Error("not in this Shelf");
      }
    },
    nowPlaying,
    open(t) {
      const to = t.album != null ? `#/album/${t.album}` : t.playlist != null ? `#/playlist/${t.playlist}`
        : t.artist != null ? `#/artist/${enc(t.artist)}` : `#/plugin/${enc(t.plugin)}/${t.page.split("/").map(enc).join("/")}`;
      if (location.hash !== to) location.hash = to;
    },
    message(text) { import("./util.js").then((m) => m.toast(text)); },
    confirm(plugin, needs) {
      return import("./plugins.js").then((m) => m.confirmPermissions(plugin, needs, `Allow ${plugin.name}?`));
    },
    refresh(what) {
      if (what === "likes") import("./likes.js").then((m) => m.likes.load(true));
      if (what === "playlists") {
        import("./api.js").then((m) => { m.invalidate("playlists"); window.dispatchEvent(new CustomEvent("playlists-changed")); });
      }
    },
    async context() {
      me ??= apiJson("GET", "session").then((s) => (s?.user ? { name: s.user.username } : null), () => null);
      return { user: await me, theme: appTheme() };
    },
    subscribe(emit) {
      let song = player.current?.id ?? null;
      let pos = Number(player.position) || 0, at = performance.now();
      let theme = JSON.stringify(appTheme());
      const state = () => {
        pos = Number(player.position) || 0;
        at = performance.now();
        if (!hidden()) emit("state", { playing: !!player.playing, position: pos });
      };
      const onTrack = () => {
        const id = player.current?.id ?? null;
        if (id === song) return;
        song = id;
        if (!hidden()) emit("song", nowPlaying());
      };
      const onTime = () => { // a seek shows as a jump in the time
        const now = performance.now(), p = Number(player.position) || 0;
        const expected = pos + (player.playing ? (now - at) / 1000 : 0);
        pos = p;
        at = now;
        if (Math.abs(p - expected) > 1.5 && !hidden()) emit("state", { playing: !!player.playing, position: p });
      };
      // A private session switched on: pages see the music stop; off: what's playing now.
      const offPrivacy = privacy?.onChange?.(() => emit("song", nowPlaying()));
      const onTheme = () => {
        const t = appTheme(), s = JSON.stringify(t);
        if (s !== theme) { theme = s; emit("theme", t); }
      };
      player.addEventListener("track", onTrack);
      player.addEventListener("state", state);
      player.addEventListener("time", onTime);
      const watch = new MutationObserver(onTheme);
      watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
      watch.observe(document.head, { childList: true });
      const scheme = matchMedia("(prefers-color-scheme: dark)");
      scheme.addEventListener("change", onTheme);
      return () => {
        offPrivacy?.();
        player.removeEventListener("track", onTrack);
        player.removeEventListener("state", state);
        player.removeEventListener("time", onTime);
        watch.disconnect();
        scheme.removeEventListener("change", onTheme);
      };
    },
  };
}

// ---------- the Android app's adapter ----------

const HOST_WAIT = 15000; // ms the app has to answer a call (playback waits for its own check) before it fails
const APP_EVENTS = new Set(["song", "state", "theme"]);

/** A small "Allow <name>?" question listing what it would be allowed, for a host page without the
 *  web app's (plugins.js's) dialog. Resolves to the names allowed, or null. */
function askAllow(plugin, needs) {
  return new Promise((resolve) => {
    const el = (tag, cls, text) => {
      const e = document.createElement(tag);
      if (cls) e.className = cls;
      if (text != null) e.textContent = text;
      return e;
    };
    const d = el("dialog", "dialog perm-dialog");
    const form = el("form");
    form.method = "dialog";
    const list = el("ul", "perm-list");
    for (const n of needs) list.append(el("li", null, n.text ?? n.name));
    const actions = el("div", "dialog-actions");
    const cancel = el("button", "btn", "Cancel");
    cancel.type = "button";
    cancel.value = "cancel";
    const ok = el("button", "btn btn-primary", "Allow");
    ok.type = "submit";
    ok.value = "ok";
    actions.append(cancel, ok);
    form.append(el("h2", null, `Allow ${plugin.name}?`), list, actions);
    d.append(form);
    let result = null;
    cancel.addEventListener("click", () => d.close("cancel"));
    form.addEventListener("submit", (e) => { e.preventDefault(); result = needs.map((n) => n.name); d.close("ok"); });
    d.addEventListener("close", () => { d.remove(); resolve(result); });
    document.body.append(d);
    d.showModal();
  });
}

/**
 * The Android app's adapter, for plugin-frame.html in the app's WebView. `host` is the app's
 * `ShelfHost` (a web message listener, given only to the server's own origin; see ShelfHostBridge.kt):
 * messages to it are JSON text {id, call, args}, and it answers through `host.onmessage` with
 * {id, ok, value | error}, or sends events {event: "song" | "state" | "theme", data}. It says hello
 * (id 0) at once, so the app can send events.
 *
 * Only playback, opening things, toasts, closing, height, links out and what's playing go to the app;
 * everything else (the page's own routes, its store, history, likes, covers) stays on the host page's
 * own requests, signed in by the cookie the app set. The app's errors reach the page word for word;
 * a call it doesn't answer within HOST_WAIT fails rather than hangs.
 */
export function androidAdapter(host = window.ShelfHost) {
  if (!host || typeof host.postMessage !== "function") throw new Error("This page is for the Shelf app");
  let nextId = 1, closed = false, me = null, theme = null, gotTheme;
  const CLOSE_RETRY = 1000; // ms before asking the app to close again, once, when it didn't take
  const firstTheme = new Promise((r) => { gotTheme = r; });
  const waiting = new Map(); // id -> {resolve, reject, timer}
  const listeners = new Set();

  host.onmessage = (e) => {
    let m;
    try { m = JSON.parse(typeof e?.data === "string" ? e.data : ""); } catch { return; }
    if (!m || typeof m !== "object") return;
    if (typeof m.event === "string") {
      if (!APP_EVENTS.has(m.event)) return;
      const data = m.data ?? null;
      if (m.event === "theme" && data && typeof data === "object") { theme = data; gotTheme(data); }
      for (const fn of [...listeners]) { try { fn(m.event, data); } catch (err) { console.error(err); } }
      return;
    }
    const w = waiting.get(m.id);
    if (!w) return;
    waiting.delete(m.id);
    clearTimeout(w.timer);
    if (m.ok === true) w.resolve(m.value ?? null);
    else w.reject(new Error(typeof m.error === "string" && m.error ? m.error : "failed"));
  };

  function ask(call, args, id = nextId++) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { waiting.delete(id); reject(new Error("The app didn't answer")); }, HOST_WAIT);
      waiting.set(id, { resolve, reject, timer });
      try {
        host.postMessage(JSON.stringify(args === undefined ? { id, call } : { id, call, args }));
      } catch {
        clearTimeout(timer);
        waiting.delete(id);
        reject(new Error("failed"));
      }
    });
  }
  const quietly = (p) => { p.catch(() => {}); };

  quietly(ask("hello", undefined, 0)); // first, so the app can answer and send events (it sends theme next)

  // Once, however it's asked for; when the app refuses, once more a moment later, and after that a
  // later close may try again.
  function close(retry = true) {
    if (closed) return;
    closed = true;
    ask("close").catch(() => {
      closed = false;
      if (retry) setTimeout(() => close(false), CLOSE_RETRY);
    });
  }

  return {
    play: (ids, { start = 0, shuffle = false } = {}) => ask("play", { ids, start, shuffle }),
    queue: (ids, { next = false } = {}) => ask("queue", { ids, next }),
    control: (name, arg) => ask("control", arg === undefined ? { name } : { name, arg }),
    nowPlaying: () => ask("nowPlaying"),
    open: (t) => ask("open", t.page != null ? { page: t.page } : t),
    message(text) { if (String(text).trim()) quietly(ask("message", { text: String(text) })); },
    close: () => close(),
    resize(px) { quietly(ask("resize", { px })); },
    // The app asks the person ("Open <host>?") and opens it; it doesn't say what they answered.
    openLink: (url) => ask("openLink", { url }).then(() => true),
    confirm: askAllow,
    // The app's own likes or playlists changed under it (an app without this call answers "not in this Shelf").
    refresh(what) { if (what === "likes" || what === "playlists") quietly(ask("refresh", { what })); },
    async context() {
      me ??= apiJson("GET", "session").then((s) => (s?.user ? { name: s.user.username } : null), () => null);
      const t = theme ?? await Promise.race([firstTheme, new Promise((r) => setTimeout(() => r(null), 1000))]);
      return { user: await me, theme: t };
    },
    subscribe(emit) {
      listeners.add(emit);
      return () => listeners.delete(emit);
    },
  };
}
