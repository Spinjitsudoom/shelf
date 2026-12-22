// Shelf for Windows and Linux: a window onto your Shelf server.
//
// The first time, it asks for the server's address (start.html), checks there's a Shelf
// server there and remembers it. After that it opens straight onto the server's web app.
// Playback controls come from the web app's media session: the keyboard's media keys,
// Windows' media overlay and Linux's desktop player controls (MPRIS) all work with it.
// It also sits in the system tray (tray.js), where it can keep playing with the window closed.

const { app, BrowserWindow, ipcMain, Menu, net, session, shell } = require("electron");
const updater = require("./updater");
const trayMod = require("./tray");
const fs = require("node:fs");
const path = require("node:path");

// Connect can start music on this computer from another device, with nobody clicking here.
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
app.setName("Shelf");
if (process.platform === "win32") app.setAppUserModelId("io.github.spinjitsudoom.Shelf");

const START = path.join(__dirname, "start.html");
const settingsFile = () => path.join(app.getPath("userData"), "settings.json");
let win = null;
let tray = null;
let quitting = false; // closing the window really closes it (Quit, or an update installing)

function readSettings() {
  try { return JSON.parse(fs.readFileSync(settingsFile(), "utf8")); } catch { return {}; }
}

function appSettings() {
  return { ...trayMod.DEFAULTS, ...readSettings().app };
}

function writeSettings(patch) {
  const next = { ...readSettings(), ...patch };
  fs.mkdirSync(path.dirname(settingsFile()), { recursive: true });
  fs.writeFileSync(settingsFile(), JSON.stringify(next, null, 2));
  return next;
}

/** What was typed ("192.168.1.20:4533") as a full address, or null. Same rules as the web app. */
function normalize(input) {
  let s = String(input || "").trim();
  if (!s) return null;
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) s = `http://${s}`;
  try {
    const u = new URL(s);
    if (!/^https?:$/.test(u.protocol) || !u.hostname) return null;
    return `${u.origin}${u.pathname.replace(/\/(index\.html)?$/, "")}`;
  } catch {
    return null;
  }
}

/** Null if a Shelf server answers at `url`, else a message to show. */
async function check(url) {
  try {
    const res = await net.fetch(`${url}/api/ping`, { cache: "no-store", signal: AbortSignal.timeout(7000) });
    const body = res.ok ? await res.json().catch(() => null) : null;
    return body?.app === "shelf" ? null : `${url.replace(/^https?:\/\//, "")} answered, but it isn’t a Shelf server.`;
  } catch {
    return `Couldn’t reach ${url.replace(/^https?:\/\//, "")}. Check the address, and that the server is running and on the same network.`;
  }
}

// ---------- moving to the server's secure address (see src/shelf/secure.py) ----------

const PRIVATE_SUFFIXES = [".local", ".lan", ".home", ".internal", ".home.arpa", ".ts.net"];

/** At home or on the tailnet: loopback, LAN, Tailscale's 100.64/10, bare names, .local and such. */
function isPrivate(host) {
  host = host.toLowerCase().replace(/^\[|\]$/g, "").replace(/\.$/, "");
  const v4 = host.match(/^(\d+)\.(\d+)\.(\d+)\.(\d+)$/);
  if (v4) {
    const [a, b] = [Number(v4[1]), Number(v4[2])];
    return a === 10 || a === 127 || a === 0 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168)
      || (a === 169 && b === 254) || (a === 100 && b >= 64 && b <= 127);
  }
  if (host.includes(":")) return host === "::1" || /^f[cd]/.test(host) || /^fe[89ab]/.test(host);
  return host === "localhost" || !host.includes(".") || PRIVATE_SUFFIXES.some((x) => host.endsWith(x));
}

/** On plain http from the internet, and the server has a secure address: move there, signed in.
 * Resolves to the new address, or null to stay. */
async function moveToSecure(server) {
  try {
    const here = new URL(server);
    if (here.protocol !== "http:" || isPrivate(here.hostname)) return null;
    const s = await (await net.fetch(`${server}/api/session`, { cache: "no-store", signal: AbortSignal.timeout(7000) })).json();
    const to = String(s?.secureUrl || "").replace(/\/+$/, "");
    if (!to.startsWith("https://") || new URL(to).hostname === here.hostname || await check(to)) return null;
    const jar = session.defaultSession.cookies;
    for (const c of await jar.get({ url: server, name: "shelf_session" })) {
      await jar.set({ url: to, name: c.name, value: c.value, path: "/", secure: true, httpOnly: true,
        expirationDate: c.expirationDate ?? Date.now() / 1000 + 365 * 86400 });
    }
    writeSettings({ server: to });
    return to;
  } catch {
    return null;
  }
}

function showStart(error = "") {
  const server = (readSettings().server || "").replace(/^https?:\/\//, "");
  win.loadFile(START, { query: { server, error } });
}

function openServer() {
  const { server } = readSettings();
  if (!server) return showStart();
  win.loadURL(`${server}/`);
  moveToSecure(server).then((to) => { if (to && win) win.loadURL(`${to}/`); });
}

const serverOrigin = () => {
  try { return new URL(readSettings().server).origin; } catch { return null; }
};

function showWindow() {
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

/** Run a player command in the web app (the same bridge the Android app uses: native.js). */
function command(name) {
  win?.webContents.executeJavaScript(`window.shelfNative && window.shelfNative.command(${JSON.stringify(name)})`).catch(() => {});
}

function createWindow() {
  const saved = readSettings().bounds;
  // Started with the computer, and asked to start out of the way: only the tray shows.
  const hidden = trayMod.startedAtLogin() && appSettings().startHidden && !!tray?.available;
  win = new BrowserWindow({
    show: !hidden,
    width: saved?.width ?? 1280,
    height: saved?.height ?? 820,
    x: saved?.x,
    y: saved?.y,
    minWidth: 360,
    minHeight: 500,
    title: "Shelf",
    backgroundColor: "#1a1d24",
    autoHideMenuBar: true,
    icon: path.join(__dirname, "icon.svg"),
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      // Keep the clock running while minimised: crossfades and Mix are timed by the page.
      backgroundThrottling: false,
    },
  });
  if (saved?.maximized) win.maximize();

  const remember = () => {
    if (!win || win.isMinimized()) return;
    writeSettings({ bounds: { ...(win.isMaximized() ? readSettings().bounds : win.getBounds()), maximized: win.isMaximized() } });
  };
  win.on("close", (e) => {
    remember();
    // Keep playing in the tray, unless Shelf is quitting or there's no tray to come back from.
    if (!quitting && appSettings().closeToTray && tray?.available) {
      e.preventDefault();
      win.hide();
      trayMod.toldOnce(readSettings, writeSettings);
    }
  });
  // Windows signing out or shutting down: let the window close.
  win.on("session-end", () => { quitting = true; });
  win.on("minimize", () => {
    if (appSettings().minimizeToTray && tray?.available) win.hide();
  });

  // Links to anywhere else (Wikipedia, YouTube, MusicBrainz) open in the browser.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (e, url) => {
    const origin = serverOrigin();
    if (url.startsWith("file:") || (origin && url.startsWith(origin))) return;
    e.preventDefault();
    if (/^https?:/i.test(url)) shell.openExternal(url);
  });
  // The server can't be reached: back to the start screen, saying so.
  win.webContents.on("did-fail-load", (_e, code, _desc, url, isMainFrame) => {
    if (!isMainFrame || code === -3 || url.startsWith("file:")) return; // -3: a load replaced by another
    showStart(`Couldn’t reach ${(readSettings().server || "").replace(/^https?:\/\//, "")}. Is the server running? Try again, or enter another address.`);
  });
  openServer();
}

function buildMenu() {
  // The menu bar stays hidden (Alt shows it); its shortcuts work either way. On a Mac the menu
  // sits at the top of the screen, and needs Edit for copy and paste to work in the app.
  const mac = process.platform === "darwin";
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    ...(mac ? [{ label: "Shelf", submenu: [
      { role: "about" },
      { label: "Change server…", click: () => showStart() },
      { type: "separator" },
      { role: "hide" }, { role: "hideOthers" }, { role: "unhide" },
      { type: "separator" },
      { label: "Quit Shelf", accelerator: "Cmd+Q", click: () => { quitting = true; app.quit(); } },
    ] }, { role: "editMenu" }] : []),
    ...(mac ? [] : [{ label: "Shelf", submenu: [
      { label: "Change server…", click: () => showStart() },
      { type: "separator" },
      { label: "Quit", accelerator: "CmdOrCtrl+Q", click: () => { quitting = true; app.quit(); } },
    ] }]),
    { label: "View", submenu: [
      { role: "reload" },
      { role: "togglefullscreen" },
      { type: "separator" },
      { role: "zoomIn" }, { role: "zoomOut" }, { role: "resetZoom" },
      { type: "separator" },
      { role: "toggleDevTools" },
    ] },
  ]));
}

ipcMain.handle("shelf:connect", async (_e, input) => {
  const url = normalize(input);
  if (!url) return "That doesn’t look like a server address. Try something like 192.168.1.20:4533.";
  const problem = await check(url);
  if (problem) return problem;
  writeSettings({ server: url });
  win.loadURL(`${url}/`);
  return null;
});
ipcMain.on("shelf:change-server", () => showStart());
ipcMain.on("shelf:quit", () => { quitting = true; app.quit(); });
ipcMain.on("shelf:signed-in", (_e, name) => win?.setTitle(name ? `Shelf (${name})` : "Shelf"));
// What's playing (native.js sends it as it changes), for the tray's tooltip and menu.
ipcMain.on("shelf:media-state", (_e, json) => {
  let s = null;
  try { s = JSON.parse(String(json)); } catch { /* ignore */ }
  tray?.nowPlaying(s && { title: String(s.title || ""), artist: String(s.artist || ""), playing: !!s.playing });
});
// The desktop app's own settings, for the web app's Settings page.
ipcMain.handle("shelf:app-settings", () => ({ ...tray.settings(), trayAvailable: tray.available, platform: process.platform }));
ipcMain.handle("shelf:set-app-setting", (_e, key, value) => {
  try {
    return { ...tray.set(String(key), value), trayAvailable: tray.available, platform: process.platform };
  } catch (e) {
    return { error: e.message };
  }
});

// One Shelf at a time: opening it again brings the window forward.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => showWindow());
  app.whenReady().then(() => {
    // Notifications, full screen, copying and protected media; nothing else the page asks for.
    session.defaultSession.setPermissionRequestHandler((_wc, permission, done) => {
      done(["notifications", "fullscreen", "clipboard-sanitized-write", "mediaKeySystem"].includes(permission));
    });
    buildMenu();
    tray = trayMod.create({
      getWindow: () => win,
      show: showWindow,
      quit: () => { quitting = true; app.quit(); },
      readSettings, writeSettings, command,
    });
    createWindow();
    updater.start({
      onReady: (version, install) => tray?.updateReady(version, install),
      beforeInstall: () => { quitting = true; },
    });
  });
  app.on("before-quit", () => { quitting = true; });
  // Mac: clicking the Dock icon brings the window back.
  app.on("activate", () => showWindow());
  app.on("window-all-closed", () => app.quit());
}
