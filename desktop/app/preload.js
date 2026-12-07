// What the desktop app offers the pages it shows, as window.ShelfDesktop. Shelf's web app
// uses it the way it uses the Android app's bridge: to change server, and to say who's signed in.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("ShelfDesktop", {
  /** Check `url` is a Shelf server, remember it and open it. Resolves to an error message, or null. */
  connect: (url) => ipcRenderer.invoke("shelf:connect", url),
  /** Same, for the web app's own server picker (it has already checked the server). */
  setServer: (url) => ipcRenderer.invoke("shelf:connect", url),
  /** Back to the start screen to type another server address. */
  changeServer: () => ipcRenderer.send("shelf:change-server"),
  /** Close the app for good (console mode's Exit): not to the tray, whatever the close button does. */
  quit: () => ipcRenderer.send("shelf:quit"),
  signedIn: (name) => ipcRenderer.send("shelf:signed-in", String(name || "")),
  /** What's playing, as JSON (the same as the Android app gets): shown by the tray icon. */
  mediaState: (json) => ipcRenderer.send("shelf:media-state", String(json)),
  /** The desktop app's own settings: start with the computer, start hidden, close and minimise to the tray. */
  getAppSettings: () => ipcRenderer.invoke("shelf:app-settings"),
  /** Change one of them: a switch (true/false), or "startup" ("no", "yes" or "minimized").
   * Resolves to all of them again, or { error }. */
  setAppSetting: (key, value) => ipcRenderer.invoke("shelf:set-app-setting", String(key), typeof value === "string" ? value : !!value),
});
