## Shelf 2.1.2: plugins ask first, and their pages are sealed

**Plugins now ask before they do things.** Each plugin lists what it needs: seeing what you've played and liked, changing your playlists and likes, controlling what's playing, showing effects over the app, or talking to services on the internet. You see that list in plain words, and say yes, before it turns on. If an update asks for more, the plugin keeps running with what you allowed, and Settings → Plugins shows what it wants, with an Allow button. Plugins made before this keep working, marked "Made before permissions".

**Plugin pages are sealed.** A plugin's pages, effects and panels now run closed off from the rest of Shelf. They can't see your sign-in, Shelf's other pages or its storage, and unless the plugin asked to they can't fetch or load anything from the internet. They reach Shelf only through a small set of calls that check the plugin's permissions. A page that sends itself elsewhere is noticed, closed and logged (the admin sees it in the plugin's log), and the store review checks for it.

**Plugin panels and sidebar entries.** A plugin can now add a panel to album, playlist and artist pages and to Now Playing (liner notes, say), and an entry in the sidebar (in the Android app, in the Library list). A panel's menu hides that plugin's panels on that kind of page, and Settings → Plugins shows them again.

**Themes can't load anything from outside.** A theme's extra styling may use only its own pictures and fonts.

**Update the Android app together with the server.** Older Android apps open plugin pages sealed but without the new calls, so pages that use their plugin's own features (the Flip Side's, for one) don't work there until the app is updated. **Update Shelf Lite too:** its part of sealing plugin pages ships in the Lite app itself, so a Lite that hasn't been updated loses some of the plugin pages' protections until it is.

**For plugin writers (toolkit 1.4):** plugins you already have keep working. Without a `permissions` list a plugin keeps everything it could do before, and a page that calls its own routes with `fetch("/api/plugins/<id>/…")` still works. A page that called any other part of Shelf's API directly stops working: use the bridge instead (`shelf.call`, `shelf.play`, `shelf.store` and the rest). A page can't change its own address any more: link between your pages or use `shelf.open`, and open outside sites with `shelf.openLink`. `localStorage` doesn't last in a sealed page, so keep things with `shelf.store`. `python -m shelf.plugins.check` now fails a plugin that uses the network without asking, and a page that would leave Shelf. See "Permissions", "Sealed pages and the bridge" and "Panels and the sidebar" in the [plugin guide](https://github.com/Spinjitsudoom/shelf/blob/main/docs/plugins/guide.md).

## Also new in 2.1.2: plugin effects when you open a page

**Open a playlist, and its effect plays.** A plugin can now play its moment the instant you open an album, playlist or artist, with nothing to press. The Flip Side 0.4.0 uses this: open a playlist you gave its own effect and the storm plays over it, then fades away. In its settings you choose when: when you open it, when it starts playing, or both. The same playlist never plays twice within a minute. On Android, an effect now also closes when you go to another page, as it already did on the web. For plugin writers this is toolkit 1.3: `@plugin.screen_opened` (see "Overlays when a page opens" in the [plugin guide](https://github.com/Spinjitsudoom/shelf/blob/main/docs/plugins/guide.md)).

## Also new: plugin effects on cue (2.1.1)

**A plugin's moment can now play by itself.** When an album, playlist or artist starts playing, however you started it, a plugin can play its overlay over Shelf without a menu tap. The Flip Side 0.3.0 uses this: give a playlist its own effect once, and the storm rolls in whenever that playlist starts. It plays on the device that's playing, only while Shelf is on screen, and never more than once a minute. As before, taps go straight through and its ✕ ends it. For plugin writers this is toolkit 1.2: the `play.started` event and `ctx.actions.overlay` (see "Overlays on cue" in the [plugin guide](https://github.com/Spinjitsudoom/shelf/blob/main/docs/plugins/guide.md)).

## Also new since 2.0: plugin overlays (2.1.0)

**Plugins can play a short moment over Shelf itself.** A plugin's menu entry can now open an album, playlist or artist and play a short moment over it: a storm, a reveal, a celebration. The moment then fades away and leaves Shelf's own screen. You can keep using Shelf while it plays, because taps and scrolling go straight through. Press its ✕ to end it early. This works in the web app, the desktop players, Shelf Lite and the Android app. For plugin writers, this is toolkit 1.1 (see "Overlays" in the [plugin guide](https://github.com/Spinjitsudoom/shelf/blob/main/docs/plugins/guide.md)). Plugins written for 1.0 keep working.

## Also since 2.0: an important fix for the watch folder (2.1.0)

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
