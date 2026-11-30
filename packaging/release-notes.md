## Shelf 2.1.0: plugin overlays

**Plugins can play a short moment over Shelf itself.** A plugin's menu entry can now open an album, playlist or artist and play a short moment over it: a storm, a reveal, a celebration. The moment then fades away and leaves Shelf's own screen. You can keep using Shelf while it plays, because taps and scrolling go straight through. Press its ✕ to end it early. This works in the web app, the desktop players, Shelf Lite and the Android app. For plugin writers, this is toolkit 1.1 (see "Overlays" in the [plugin guide](https://github.com/Spinjitsudoom/shelf/blob/main/docs/plugins/guide.md)). Plugins written for 1.0 keep working.

## Also in 2.1.0: an important fix for the watch folder

**If you use a watch folder, update.** Until now, the watch folder deleted a song when Shelf couldn't read its tags, or when the library already had a file with its name and size. And if the watch folder was (or was inside, or held) a music folder, it renamed each song and then deleted it as a "copy" of itself, emptying the folder within minutes. Now the watch folder never deletes anything: those songs stay where they are. A watch folder that overlaps a music folder is left alone (checked every time, not only when it's set). In Admin, make sure your watch folder is a folder of its own, outside your music folders.

## What’s new in Shelf 2.0

**Plugins.** Plugins add new things to Shelf: rows on Home, entries in song, album and playlist menus, lyrics sources, colour themes and pages of their own. They run on your server and work in every app, Android included, with nothing extra to install on a phone.

- **The plugin store:** Settings → Plugins → Open the plugin store. Every plugin there was read and tested before it was listed. Each person installs the ones they want; the server keeps one copy of each. Plugins that change things for everyone (like a lyrics source) are installed by an admin, who can also turn off installing for everyone else in Admin → Plugins.
- **Themes:** install a theme plugin, then pick it in Settings → Display on each device.
- **For developers:** the [plugin guide](https://github.com/Spinjitsudoom/shelf/blob/main/docs/plugins/guide.md), a starter plugin, four examples and a developer mode. Submit plugins to the [store](https://github.com/Spinjitsudoom/shelf-plugins).

**Also:** songs played on Android without a connection now count (they're sent once you're back online), and scanning a music folder on a network drive no longer holds up likes, settings and installs.

## Which file do I need?

**The server** (where your music lives; one per household):
- **Linux:** run `curl -fsSL https://raw.githubusercontent.com/Spinjitsudoom/shelf/main/install.sh | bash`. It needs ffmpeg.
- **Docker:** `compose.yaml` (any system), or `compose.zimaos.yaml` to paste into the ZimaOS or CasaOS App Store. See [docs/docker.md](https://github.com/Spinjitsudoom/shelf/blob/main/docs/docker.md).
- **Windows:** `Shelf-Server-Setup-….exe`. Shelf Server sits in the notification area; the first time, Shelf opens in your browser and asks you to make the admin account. On Windows, the DJ isn't available.

**The player** (to listen on a device; connects to your server):
- **Android:** `Shelf-….apk`
- **Windows:** `Shelf-Setup-….exe`
- **Linux:** `shelf_…_amd64.deb` (Debian, Ubuntu, Mint) or `Shelf-….flatpak` (any distribution: `flatpak install --user Shelf-….flatpak`)
- **Mac:** `Shelf-…-mac.dmg` (open it, drag Shelf into Applications) or `Shelf-…-mac.zip` (unzips to `Shelf.app`). Apple Silicon and Intel. It isn't signed by Apple, so the first time: **System Settings → Privacy & Security → Open Anyway** (macOS 14 and older: right-click Shelf → Open).
- **Any browser:** just open your server's address.
