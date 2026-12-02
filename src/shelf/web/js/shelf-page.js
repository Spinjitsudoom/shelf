// The page side of the plugin bridge (toolkit 1.4), put by Shelf at the start of every plugin page
// it serves. A plugin page is sealed: it runs in a sandboxed frame with no cookie, no Shelf storage
// and no way to the app around it. It reaches Shelf only through window.shelf, which sends each call
// to the app (js/bridge.js), where the plugin's permissions and rate limits are checked.
//
// Old pages keep working: fetch("/api/plugins/<own id>/…") goes through the bridge and gets a real
// Response back; other /api addresses are refused with a pointer to shelf.call. localStorage, which
// a sealed page can't have, is kept in memory instead, with one console hint to use shelf.store.
// Links to the plugin's other pages open through shelf.open, and links out through shelf.openLink:
// a frame that loads another document is closed by the host.
(() => {
  "use strict";
  if (window.shelf && typeof window.shelf.call === "function") return;

  const VERSION = "1.4";
  const NO_API = "Plugin pages reach Shelf through shelf.call; see the guide";
  const ALONE = "This page needs Shelf around it: open it from Shelf";
  const here = new URL(location.href);
  const ORIGIN = here.origin; // the server's address (the document's own origin is opaque)
  const own = /^\/plugins\/([^/]+)\/~[^/]+\//.exec(here.pathname);
  const PID = own ? decodeURIComponent(own[1]) : "";
  const PREFIX = `/api/plugins/${PID}/`;
  const host = window.parent; // kept before the page's own code runs
  const nativeFetch = window.fetch;
  // Calls and answers go over a port this script makes and hands the host with its hello. The
  // port belongs to this document: if the frame goes to another address, that document has no
  // port, and the host closes the frame when it loads (or says hello).
  // The port, the channel and the means to use them stay in here, taken before the page's own code
  // runs, so the page can't catch them by changing MessagePort, MessageEvent or Object later.
  const link = typeof MessageChannel === "function" ? new MessageChannel() : null;
  const port = link && link.port1;
  const apply = Reflect.apply;
  const portPost = link ? MessagePort.prototype.postMessage : null;
  const dataOf = link ? Object.getOwnPropertyDescriptor(MessageEvent.prototype, "data").get : null;
  const hasOwn = Object.prototype.hasOwnProperty;
  const field = (o, k) => (apply(hasOwn, o, [k]) ? o[k] : undefined); // never a getter the page added
  const toHost = (msg) => apply(portPost, port, [msg]);

  let ch = null;          // the channel the host gave this page
  let context = null;
  let permissions = [];
  let alone = host === window || !port;
  let nextId = 1;
  const waiting = new Map(); // call id -> { resolve, reject }
  let queued = [];           // calls made before the host answered
  const listeners = { song: new Set(), state: new Set(), theme: new Set() };
  const warned = new Set();
  let finished = false; // this document has loaded; the host hears it over the port
  // What each guarded call needs (as the host checks it), so shelf.can("play") works too.
  const GUARDED = {
    play: "playback", queue: "playback", pause: "playback", resume: "playback", next: "playback",
    previous: "playback", seek: "playback", "history.plays": "history", "history.likes": "history",
    like: "my_music", addToPlaylist: "my_music",
  };

  const toError = (e) => new Error(typeof e === "string" ? e : (e && e.message) || "The bridge said no");

  function send(call, args) {
    if (alone) return Promise.reject(new Error(ALONE));
    return new Promise((resolve, reject) => {
      const id = nextId++;
      waiting.set(id, { resolve, reject });
      const msg = { shelf: 1, id, call, args };
      if (ch) toHost({ ...msg, ch });
      else queued.push(msg);
    });
  }

  function giveUp() { // no host answered: everything waiting fails rather than hangs
    alone = true;
    queued = [];
    for (const [, w] of waiting) w.reject(new Error(ALONE));
    waiting.clear();
  }

  if (port) port.onmessage = (e) => {
    if (alone) return;
    const d = apply(dataOf, e, []);
    if (!d || typeof d !== "object" || field(d, "shelf") !== 1) return;
    if (field(d, "welcome") === true) {
      if (ch || typeof field(d, "ch") !== "string") return;
      ch = field(d, "ch");
      const c = field(d, "context");
      context = c && typeof c === "object" ? c : null;
      const p = field(d, "permissions");
      permissions = Array.isArray(p) ? p.slice() : [];
      clearTimeout(lonely);
      for (const m of queued) toHost({ ...m, ch });
      queued = [];
      if (finished) toHost({ shelf: 1, ch, loaded: true });
      if (context && field(context, "slot") === "panel") watchSize();
      return;
    }
    if (!ch || field(d, "ch") !== ch) return;
    const event = field(d, "event"), data = field(d, "data");
    if (typeof event === "string") {
      if (event === "permissions" && Array.isArray(data)) { permissions = data.slice(); return; }
      if (event === "context" && data && typeof data === "object") { context = data; return; }
      if (event === "theme" && context) context = { ...context, theme: data };
      for (const fn of (apply(hasOwn, listeners, [event]) ? listeners[event] : [])) {
        try { fn(data); } catch (err) { console.error(err); }
      }
      return;
    }
    const id = field(d, "id");
    const w = waiting.get(id);
    if (!w) return;
    waiting.delete(id);
    if (field(d, "ok")) w.resolve(field(d, "value"));
    else w.reject(toError(field(d, "error")));
  };

  const lonely = alone ? 0 : setTimeout(giveUp, 10000);
  if (!alone) host.postMessage({ shelf: 1, hello: true }, "*", [link.port2]); // an opaque origin can't be named
  addEventListener("load", () => {
    finished = true;
    if (ch && !alone) toHost({ shelf: 1, ch, loaded: true });
  }, { once: true });

  // ---- the size of a panel follows its page ----
  function watchSize() {
    let last = -1, timer = 0;
    const measure = () => {
      timer = 0;
      const h = Math.ceil(document.documentElement.scrollHeight);
      if (h !== last) { last = h; send("resize", [h]).catch(() => {}); }
    };
    const start = () => {
      if (typeof ResizeObserver !== "function" || !document.body) return;
      new ResizeObserver(() => { if (!timer) timer = setTimeout(measure, 150); }).observe(document.body);
      measure();
    };
    if (document.body) start();
    else addEventListener("DOMContentLoaded", start, { once: true });
  }

  // ---- window.shelf ----
  const list = (x) => (Array.isArray(x) ? x : [x]);
  const orElse = (fallback) => (v) => (v === null || v === undefined ? (fallback === undefined ? null : fallback) : v);

  const shelf = {
    version: VERSION,
    // A permission ("playback") or a call ("play", "history.plays"); calls nothing guards are always allowed.
    can: (name) => (Object.prototype.hasOwnProperty.call(GUARDED, name) ? permissions.includes(GUARDED[name])
      : CALLS.has(name) || permissions.includes(name)),
    get context() { return context; },
    call: (method, path, body) => send("call", [String(method || "GET").toUpperCase(), String(path || "/"),
                                                body === undefined ? null : body]),
    store: {
      get: (key, fallback) => send("store.get", [String(key)]).then(orElse(fallback)),
      set: (key, value) => send("store.set", [String(key), value === undefined ? null : value]).then(() => undefined),
    },
    shared: {
      get: (key, fallback) => send("shared.get", [String(key)]).then(orElse(fallback)),
    },
    nowPlaying: () => send("nowPlaying", []),
    on(name, fn) {
      const set = listeners[name];
      if (!set) {
        if (!warned.has(name)) { warned.add(name); console.warn(`needs a newer Shelf: ${name}`); }
        return () => {};
      }
      set.add(fn);
      return () => set.delete(fn);
    },
    play: (songIds, opts) => send("play", [list(songIds), opts || {}]),
    queue: (songIds, opts) => send("queue", [list(songIds), opts || {}]),
    pause: () => send("pause", []),
    resume: () => send("resume", []),
    next: () => send("next", []),
    previous: () => send("previous", []),
    seek: (seconds) => send("seek", [Number(seconds)]),
    history: {
      plays: (opts) => send("history.plays", [opts || {}]),
      likes: () => send("history.likes", []),
    },
    like: (songId) => send("like", [songId]),
    addToPlaylist: (playlistId, songIds) => send("addToPlaylist", [playlistId, list(songIds)]),
    open: (target) => send("open", [target]),
    openLink: (url) => send("openLink", [String(url)]),
    message: (text) => send("message", [String(text)]),
    close: () => send("close", []),
    cover: (what) => send("cover", [what]),
    resize: (px) => send("resize", [Math.round(Number(px))]),
  };
  const CALLS = new Set(["call", "store.get", "store.set", "shared.get", "nowPlaying", "open", "openLink", "message",
                         "close", "cover", "resize", ...Object.keys(GUARDED)]);
  Object.freeze(shelf.store); Object.freeze(shelf.shared); Object.freeze(shelf.history);
  Object.defineProperty(window, "shelf", { value: Object.freeze(shelf), configurable: false, writable: false });

  // ---- links: the frame never goes anywhere by itself ----
  // A page that loads another document is closed by the host, so a link to another of the
  // plugin's pages opens through the host (shelf.open, with a fresh signed link), and a link to
  // the internet through shelf.openLink (the host asks first).
  const SIGNED = own ? own[0] : null; // "/plugins/<id>/~<sig>/"
  addEventListener("click", (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (!a || a.hasAttribute("download")) return;
    let url;
    try { url = new URL(a.href, location.href); } catch { return; }
    const target = (a.getAttribute("target") || "").toLowerCase();
    if (url.origin === ORIGIN && SIGNED && url.pathname.startsWith(SIGNED) && (!target || target === "_self")) {
      if (url.pathname === here.pathname && url.search === here.search && url.hash) return; // a place on this page
      e.preventDefault();
      let page = url.pathname.slice(SIGNED.length);
      try { page = decodeURIComponent(page); } catch { /* as it is */ }
      shelf.open({ page: page || "index.html" }).catch((err) => console.warn(err.message));
    } else if (url.protocol === "https:" || url.protocol === "http:") {
      if (url.origin === ORIGIN) return; // Shelf's own addresses: the sandbox and the server deal with those
      e.preventDefault();
      shelf.openLink(url.href).catch((err) => console.warn(err.message));
    }
  });

  // ---- fetch: its own routes through the bridge, the rest of /api refused ----
  async function viaBridge(req, url) {
    const body = req.method === "GET" || req.method === "HEAD" ? null : await req.text();
    let r;
    try {
      r = await send("fetch", [{ method: req.method, path: url.pathname.slice(PREFIX.length) + url.search,
                                 body, type: req.headers.get("content-type") }]);
    } catch (err) {
      throw new TypeError(err.message); // what fetch throws when it can't get an answer
    }
    const empty = req.method === "HEAD" || [101, 204, 205, 304].includes(r.status);
    return new Response(empty ? null : r.body, { status: r.status, statusText: r.statusText || "", headers: r.headers || {} });
  }

  window.fetch = function fetch(input, init) {
    let req, url;
    try {
      req = new Request(input, init); // a string, URL or Request; relative ones against this page
      url = new URL(req.url);
    } catch {
      return nativeFetch.apply(window, arguments);
    }
    if (url.origin === ORIGIN) {
      if (PID && url.pathname.startsWith(PREFIX)) return viaBridge(req, url); // credentials don't matter here
      if (url.pathname === "/api" || url.pathname.startsWith("/api/") || url.pathname.startsWith("/rest/")) {
        return Promise.reject(new TypeError(NO_API));
      }
    }
    return nativeFetch.apply(window, arguments);
  };

  // ---- localStorage: a sealed page has none; keep it in memory, and say where to keep things ----
  let hinted = false;
  const hint = () => {
    if (hinted) return;
    hinted = true;
    console.info("This plugin page is sealed, so localStorage only lasts until it closes. Keep things with shelf.store (see the guide).");
  };
  function memoryStorage() {
    const m = new Map();
    return {
      get length() { hint(); return m.size; },
      key: (i) => { hint(); return [...m.keys()][i] ?? null; },
      getItem: (k) => { hint(); return m.has(String(k)) ? m.get(String(k)) : null; },
      setItem: (k, v) => { hint(); m.set(String(k), String(v)); },
      removeItem: (k) => { hint(); m.delete(String(k)); },
      clear: () => { hint(); m.clear(); },
    };
  }
  try { void document.cookie; } catch { // sealed: no cookies, so an old page reading them sees none
    try { Object.defineProperty(document, "cookie", { configurable: true, get: () => "", set: () => {} }); } catch { /* left */ }
  }
  for (const name of ["localStorage", "sessionStorage"]) {
    try { void window[name]; continue; } catch { /* sealed: it throws */ }
    const store = memoryStorage();
    try {
      Object.defineProperty(window, name, { configurable: true, enumerable: true, get() { hint(); return store; } });
    } catch { /* left as it is */ }
  }
})();
