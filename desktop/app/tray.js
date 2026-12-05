// The app's place in the system tray, and the settings that go with it: start with the
// computer, start hidden, and keep playing in the tray when the window is closed or minimised.
//
// Settings live in the app's settings.json next to the server address. The tray menu and the
// web app's Settings page ("Desktop app", through window.ShelfDesktop) both change them.

const { app, Menu, Notification, Tray, nativeImage } = require("electron");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const FLATPAK = !!process.env.FLATPAK_ID || fs.existsSync("/.flatpak-info");
const APP_ID = "io.github.spinjitsudoom.Shelf";

/** What each setting is when it was never set. */
const DEFAULTS = { openAtLogin: false, startHidden: true, closeToTray: true, minimizeToTray: false };

/** Added to the command when the computer starts Shelf, so it can start hidden. */
const HIDDEN_ARG = "--hidden";

// ---------- starting with the computer ----------

/** The autostart entry on Linux: ~/.config/autostart, the same file every desktop reads. In the
 * Flatpak the real one is reachable through the xdg-config/autostart permission. */
function autostartFile() {
  const base = FLATPAK ? path.join(os.homedir(), ".config") : (process.env.XDG_CONFIG_HOME || path.join(os.homedir(), ".config"));
  return path.join(base, "autostart", `${APP_ID}.desktop`);
}

function linuxCommand() {
  if (FLATPAK) return `flatpak run ${APP_ID} ${HIDDEN_ARG}`;
  const exe = process.env.APPIMAGE || process.execPath;
  return `"${exe.replace(/(["\\`$])/g, "\\$1")}" ${HIDDEN_ARG}`;
}

/** Whether the computer started Shelf as someone signed in (so it may start hidden). */
function startedAtLogin() {
  if (process.argv.includes(HIDDEN_ARG)) return true;
  // macOS doesn't pass arguments to login items; it says so itself (where it still can).
  return process.platform === "darwin" && !!app.getLoginItemSettings().wasOpenedAtLogin;
}

function getOpenAtLogin() {
  if (process.platform === "linux") return fs.existsSync(autostartFile());
  return app.getLoginItemSettings({ args: [HIDDEN_ARG] }).openAtLogin;
}

/** Turns starting with the computer on or off. Throws with a message to show if it can't. */
function setOpenAtLogin(on) {
  if (process.platform !== "linux") {
    app.setLoginItemSettings({ openAtLogin: on, args: [HIDDEN_ARG] });
    return;
  }
  const file = autostartFile();
  if (!on) { fs.rmSync(file, { force: true }); return; }
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, [
    "[Desktop Entry]",
    "Type=Application",
    "Name=Shelf",
    "Comment=Music player for your Shelf server",
    `Exec=${linuxCommand()}`,
    `Icon=${APP_ID}`,
    "Terminal=false",
    "X-GNOME-Autostart-enabled=true",
    "",
  ].join("\n"));
}

// ---------- the tray ----------

function create({ getWindow, show, quit, readSettings, writeSettings, command }) {
  const settings = () => ({ ...DEFAULTS, ...readSettings().app, openAtLogin: getOpenAtLogin() });
  let now = null; // what's playing, from the web app: { title, artist, playing }
  let update = null; // a downloaded update: { version, install }
  let tray = null;

  const set = (key, value) => {
    if (key === "startup") { // "no", "yes" or "minimized", as Spotify puts it
      if (!["no", "yes", "minimized"].includes(value)) throw new Error(`Start up how? ${value}`);
      setOpenAtLogin(value !== "no");
      if (value !== "no") writeSettings({ app: { ...readSettings().app, startHidden: value === "minimized" } });
    } else if (!(key in DEFAULTS)) {
      throw new Error(`No such setting: ${key}`);
    } else if (key === "openAtLogin") {
      setOpenAtLogin(!!value);
    } else {
      writeSettings({ app: { ...readSettings().app, [key]: !!value } });
    }
    refresh();
    return settings();
  };

  function menu() {
    const s = settings();
    const change = (key, value) => {
      try { set(key, value); } catch (e) { tell("Couldn’t change that", e.message); refresh(); }
    };
    const toggle = (label, key) => ({ label, type: "checkbox", checked: !!s[key], click: (item) => change(key, item.checked) });
    const startup = !s.openAtLogin ? "no" : s.startHidden ? "minimized" : "yes";
    const start = (label, value) => ({ label, type: "radio", checked: startup === value, click: () => change("startup", value) });
    return Menu.buildFromTemplate([
      ...(now?.title ? [{ label: `${now.title}${now.artist ? ` – ${now.artist}` : ""}`.slice(0, 80), enabled: false }, { type: "separator" }] : []),
      { label: now?.playing ? "Pause" : "Play", enabled: !!now, click: () => command("toggle") },
      { label: "Next", enabled: !!now, click: () => command("next") },
      { label: "Previous", enabled: !!now, click: () => command("prev") },
      { type: "separator" },
      { label: "Show Shelf", click: show },
      ...(update ? [{ label: `Restart to update to Shelf ${update.version}`, click: update.install }] : []),
      { type: "separator" },
      { label: "Open after signing in to the computer", submenu: [start("Minimised", "minimized"), start("Yes", "yes"), start("No", "no")] },
      toggle("Close button minimises to the tray", "closeToTray"),
      toggle("Minimise button hides in the tray", "minimizeToTray"),
      { type: "separator" },
      { label: "Quit Shelf", click: quit },
    ]);
  }

  function refresh() {
    if (!tray) return;
    tray.setToolTip(now?.title ? `${now.title}${now.artist ? ` – ${now.artist}` : ""}` : "Shelf");
    tray.setContextMenu(menu());
  }

  try {
    // A Mac menu-bar icon is a black-and-clear "template" that macOS colours to fit the bar.
    const icon = nativeImage.createFromPath(path.join(__dirname, process.platform === "darwin" ? "trayTemplate.png" : "tray.png"));
    if (process.platform === "darwin") icon.setTemplateImage(true);
    tray = new Tray(icon);
    // A click shows the window (or hides it when it's in front); Linux opens the menu instead.
    tray.on("click", () => {
      const w = getWindow();
      if (w && w.isVisible() && w.isFocused() && process.platform === "win32") w.hide();
      else show();
    });
    refresh();
  } catch (e) {
    console.warn("No tray:", e?.message || e);
    tray = null;
  }

  return {
    settings,
    set,
    /** Whether there's a tray to hide in (some Linux desktops have none). */
    get available() { return !!tray; },
    nowPlaying(state) { now = state; refresh(); },
    /** A downloaded update: the menu offers to restart into it. */
    updateReady(version, install) { update = { version, install }; refresh(); },
  };
}

let told = false;
function tell(title, body) {
  if (Notification.isSupported()) new Notification({ title, body, silent: true }).show();
}

/** Said once, the first time closing the window leaves Shelf in the tray. */
function toldOnce(readSettings, writeSettings) {
  if (told || readSettings().toldTray) return;
  told = true;
  writeSettings({ toldTray: true });
  tell("Shelf is still playing", "It’s in the tray. Quit from there, or change this in Settings.");
}

module.exports = { create, DEFAULTS, HIDDEN_ARG, toldOnce, startedAtLogin };
