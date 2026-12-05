// Keeps the app shell available offline and quick to open. Never caches /api (music, covers
// and library data always come live from the server).
const CACHE = "shelf-shell-v106";
const SHELL = ["./", "style.css", "js/main.js", "js/api.js", "js/player.js", "js/views.js", "js/util.js", "js/menu.js", "js/settings.js", "js/audio.js", "js/mixer.js", "js/connect.js", "js/lyrics.js", "js/library.js", "js/npv.js", "js/video.js", "js/likes.js", "js/transitions.js", "js/transition-editor.js", "js/server.js", "js/admin.js", "js/native.js", "js/offline.js", "js/sleep.js",
  "js/smart.js", "js/resume.js", "js/sharelinks.js", "js/apikeys.js", "js/whatsnew.js", "js/secure.js", "js/importer.js", "js/webhooks.js", "js/queuedrag.js", "js/requests.js", "js/podcasts.js", "js/dj.js", "js/party.js", "js/visualizer.js", "js/settingsnav.js", "js/searchdrop.js", "js/plugins.js", "js/overlay.js", "js/shelf-page.js", "js/bridge.js", "js/console.js", "js/spatial.js", "js/padmap.js", "js/gamepad.js", "js/osk.js", "js/freshness.js", "sounds/sting.m4a", "fonts/fonts.css", "fonts/archivo-latin.woff2", "fonts/caveat-latin.woff2",
  "manifest.webmanifest", "icons/icon.svg", "icons/icon-192.png"];

/** A plugin's pages and files under /plugins/ (signed, sealed and short-lived: never kept) or
 *  plugin-frame.html. A colour theme's theme.css and theme/ files are the app's look, kept like the shell. */
const pluginFile = (url) => (/\/plugins\//.test(url.pathname) && !/\/plugins\/[^/]+\/theme(?:\.css$|\/)/.test(url.pathname))
  || url.pathname.endsWith("/plugin-frame.html");

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => caches.open(CACHE)) // a plugin's signed page an older copy of this kept: gone
      .then((c) => c.keys().then((reqs) => Promise.all(reqs.filter((r) => pluginFile(new URL(r.url))).map((r) => c.delete(r)))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.includes("/api/")) return;
  if (pluginFile(url)) return; // plugin pages (signed, sealed) and the Android app's host page: always fresh, never kept
  // Network first so updates show immediately; fall back to the cached shell when offline.
  e.respondWith(
    fetch(e.request)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(e.request, copy));
        }
        return res;
      })
      .catch(() => caches.match(e.request).then((r) => r || caches.match("./"))),
  );
});
