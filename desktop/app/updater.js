// Keeping the desktop player up to date, in the background.
//
// Every six hours (and shortly after starting) it looks at Shelf's latest GitHub release.
// - Windows installer and .deb: electron-updater downloads the new version quietly. Closing the
//   window only hides Shelf in the tray, so the notification (click it) and the tray menu offer to
//   restart into it now; otherwise it installs when Shelf quits (the .deb asks for your password
//   then, as installing a package does).
// - Flatpak: the app can't replace itself from inside its sandbox, so it downloads the new
//   bundle and asks Flatpak on the computer to install it (flatpak-spawn --host). The new
//   version starts the next time Shelf is opened.
// - Mac: the app isn't signed with an Apple Developer account, so macOS won't let it replace
//   itself. It downloads the new .dmg to Downloads, says so, and opens it: drag Shelf into
//   Applications to replace the old one. (A file the app downloads itself isn't quarantined
//   the way a browser download is, so it opens without the "unidentified developer" block.)
// Either way a notification says when an update is ready.

const { app, net, Notification, shell } = require("electron");
const { newer, macAsset } = require("./updates-core");
const { execFile } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const REPO = "Spinjitsudoom/shelf";
const CHECK_MS = 6 * 60 * 60 * 1000;
const FLATPAK = !!process.env.FLATPAK_ID || fs.existsSync("/.flatpak-info");

function notify(title, body, onClick) {
  if (!Notification.isSupported()) return;
  const n = new Notification({ title, body, silent: true });
  if (onClick) n.on("click", onClick);
  n.show();
}

/** `onReady(version, install)`: a downloaded update is waiting (Windows, .deb); `install()` restarts into it. */
function start({ onReady = () => {}, beforeInstall = () => {} } = {}) {
  if (!app.isPackaged || process.env.SHELF_NO_UPDATES) return;
  const check = process.platform === "darwin" ? macCheck : FLATPAK ? flatpakCheck : nativeCheck(onReady, beforeInstall);
  setTimeout(check, 15_000);
  setInterval(check, CHECK_MS);
}

/** Windows (NSIS) and .deb: electron-updater, from the release's latest*.yml. */
function nativeCheck(onReady, beforeInstall) {
  const { autoUpdater } = require("electron-updater");
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.logger = null;
  let told = "";
  // Restarts into the new version: the window must really close, not hide in the tray.
  const install = () => {
    beforeInstall();
    setImmediate(() => autoUpdater.quitAndInstall(true, true)); // quietly, then open Shelf again
  };
  autoUpdater.on("before-quit-for-update", beforeInstall);
  autoUpdater.on("update-downloaded", (info) => {
    if (told === info.version) return;
    told = info.version;
    onReady(info.version, install);
    notify(`Shelf ${info.version} is ready`, "Click to restart Shelf and update now. Or use the tray menu, or quit Shelf, later.", install);
  });
  autoUpdater.on("error", (e) => console.warn("Update check failed:", e?.message || e));
  return () => autoUpdater.checkForUpdates().catch(() => {});
}

/** Flatpak: download the new bundle and have the computer's Flatpak install it. */
let flatpakBusy = false;
let flatpakDone = "";
async function flatpakCheck() {
  if (flatpakBusy) return;
  flatpakBusy = true;
  try {
    const res = await net.fetch(`https://api.github.com/repos/${REPO}/releases/latest`, {
      headers: { Accept: "application/vnd.github+json" },
    });
    if (!res.ok) return;
    const rel = await res.json();
    const latest = String(rel.tag_name || "").replace(/^v/i, "");
    if (!latest || latest === flatpakDone || !newer(latest, app.getVersion())) return;
    const asset = (rel.assets || []).find((a) => a.name.endsWith(".flatpak"));
    if (!asset) return;
    const dir = process.env.XDG_CACHE_HOME || path.join(app.getPath("home"), ".cache");
    fs.mkdirSync(dir, { recursive: true });
    const file = path.join(dir, asset.name);
    const data = await net.fetch(asset.browser_download_url);
    if (!data.ok) return;
    fs.writeFileSync(file, Buffer.from(await data.arrayBuffer()));
    // Installed for this user or for everyone? Update it the same way.
    const info = fs.readFileSync("/.flatpak-info", "utf8");
    const scope = /app-path=.*\/\.local\/share\/flatpak\//.test(info) ? "--user" : "--system";
    await new Promise((resolve, reject) => execFile("flatpak-spawn",
      ["--host", "flatpak", "install", scope, "--reinstall", "--noninteractive", "-y", file],
      { timeout: 10 * 60_000 }, (err, _out, stderr) => (err ? reject(new Error(stderr || err.message)) : resolve())));
    fs.rmSync(file, { force: true });
    flatpakDone = latest;
    notify(`Shelf ${latest} is installed`, "It starts the next time you open Shelf.");
  } catch (e) {
    console.warn("Flatpak update failed:", e?.message || e);
  } finally {
    flatpakBusy = false;
  }
}

/** Mac: download the new .dmg to Downloads and open it, for the person to drag into Applications. */
let macBusy = false;
let macDone = "";
async function macCheck() {
  if (macBusy) return;
  macBusy = true;
  try {
    const res = await net.fetch(`https://api.github.com/repos/${REPO}/releases/latest`, {
      headers: { Accept: "application/vnd.github+json" },
    });
    if (!res.ok) return;
    const rel = await res.json();
    const latest = String(rel.tag_name || "").replace(/^v/i, "");
    if (!latest || latest === macDone || !newer(latest, app.getVersion())) return;
    const asset = macAsset(rel.assets);
    if (!asset) return;
    const file = path.join(app.getPath("downloads"), asset.name);
    if (!fs.existsSync(file)) {
      const data = await net.fetch(asset.url);
      if (!data.ok) return;
      fs.writeFileSync(`${file}.part`, Buffer.from(await data.arrayBuffer()));
      fs.renameSync(`${file}.part`, file);
    }
    macDone = latest;
    const open = () => shell.openPath(file);
    notify(`Shelf ${latest} is downloaded`, "Open it and drag Shelf into Applications to replace this version.", open);
    open();
  } catch (e) {
    console.warn("Mac update failed:", e?.message || e);
  } finally {
    macBusy = false;
  }
}

module.exports = { start, newer };
