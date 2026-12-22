## Shelf 2.1.7: a new Home with Shelf Radio, and crowd picks

**Shelf Radio, at the top of Home.** Switch between Genres and Decades and turn the dial: drag it, swipe it, scroll sideways, use the arrow keys or tap a station. Rest on a station for a moment and it plays, endless music from your shelf in that genre or decade; turning past stations plays nothing. Your station, the first stop, picks up from what you played last. Home opens on the station you last tuned to, paused: opening Home never starts music by itself. On a controller, left and right turn the dial. Android too.

**On your shelf, and Because you played.** Under Shelf Radio, the albums you keep coming back to stand face out on a shelf. Because you played picks albums that go with the one you played most this week, each with its reason (Listeners pair them, Sounds alike, Same era…), and puts the best one you've never played first. Recently added is now New on the shelf.

**Crowd picks.** Mixes, Autoplay, radio and Home now also know which songs people tend to play together, learned from ListenBrainz's public listening data (millions of listens, CC0). Your server downloads the list (about 145 MB) and checks for a new one once a day; only your own songs' part of it is kept in memory. Nothing about your library or your listening leaves your server. Admin has a switch, and says how many of your songs the list knows.

**Home opens faster.** Home no longer waits for your mixes: it shows straight away and Made for you fills in when they're ready. Mixes and Home are also made ahead of time after every scan, and a new song no longer redraws Home.

**Sign in with a controller.** In console mode the on-screen keyboard now comes up on the sign-in screen; Start after your name goes on to the password, and again signs you in.

**The AI DJ is gone.** The experimental AI DJ has been taken out: even the best voice an older server can run sounded robotic, and Shelf is made to run well on older computers. The first time 2.1.7 starts, it deletes what the DJ downloaded (its voices and language model) and its settings. Shelf Radio stays.

**Fixed**
- Albums and songs whose names start with dots, like "...Baby One More Time" and ".And Justice for All", were left out of the library. On Windows only files Windows marks hidden are skipped now; on Linux and macOS a dotted name with a space in it counts as a title.
- Scans that find nothing new no longer work out every album again (that kept a big library's server busy for up to a minute every ten minutes).
- Adding a lot of music at once now refreshes your mixes.
- Admin's Server speed now says what the server was doing even when it stopped answering entirely.

## Shelf 2.1.4: Autoplay stays with your music, search finds the song you typed

**Autoplay stays with your music.** Autoplay now keeps to the kind of music you started from, and the artists of about the same time: after Bob Seger, the likes of Creedence, Elvis, Johnny Cash and Fleetwood Mac; after Snoop Dogg, Dr. Dre and Eminem; after Metallica, Sabaton and Linkin Park. Genres that most of the library shares ("rock") no longer let anything through, and an album credited to several artists now has each artist's genres.

**Search finds the song you typed.** "night moves bob seger" puts Night Moves first, "numb" puts Numb before Number Ones, the album version comes before live and demo ones (unless you type "live"), and searching an artist lists their own songs, their best known first, before songs that only mention them. Spelling mistakes still find the song.

**Android: songs you pick play again.** Since 2.1.3, picking a song in the Android app didn't start it. Fixed.

**Faster over the internet.** Shelf now sends its pages and the library's lists compressed (the app itself goes from about 970 KB to under 300 KB), and the browser keeps the app's files instead of asking the server about each of its 50 files every time Shelf opens. Songs are sent as before.

**Spin anyway.** When a computer or phone asks for less motion (on Windows, with Animation effects off), the CD and the record on Now Playing stood still even with Spinning disc on. Settings, Display now offers Spin anyway on such a device. Android too.

**Server speed (Admin).** A new Admin section lists every moment the server stopped answering for a third of a second or more, with what it was doing, and requests that took over a second. Copy details gives it as text.

**Updates that actually go in.** The desktop app now installs the update it downloaded when you click its notification or choose Restart to update in the tray menu (closing the window only hides Shelf, so before, the update never ran). And a Shelf left open for days reloads itself onto the server's new version once nothing is playing and nobody is using it.

**Controllers in the Linux Flatpak.** The Flatpak can now see game controllers. The Controller page also lists the controllers Shelf sees and what last switched console mode on or off.

## Shelf 2.1.3: use Shelf with a game controller

**Plug in a controller and Shelf turns into console mode.** Press any button and the app changes for the couch: bigger text and covers, a short menu down the left (Home, Albums, Artists, Search, Playlists, Podcasts and a Controller page), and a full-screen Now Playing laid out sideways so the cover and the buttons both fit on a TV. Touch the mouse, tap the screen or press a key and it goes back to the normal layout. It only switches on in a window wider than a phone, and it keeps the page you were on. Pages made for a desk (Admin, the plugin store, Requests, your stats and the full Settings) aren't offered in console mode; they're a mouse click away.

**What the buttons do.** The left stick moves from one thing to the next in the direction you push (it takes one press per card or song row). The D-pad seeks (left and right, 10 seconds) and changes the volume (up and down). A opens or plays what's selected, B goes back or closes whatever is open, X opens its menu, Y goes to Search, Start plays and pauses, Select opens and closes Now Playing, LB and RB are previous and next song, and LT and RT jump a screen up or down. The right stick scrolls. To reach the menu on the left, press Left from the edge of the page. The player bar at the bottom is skipped (its buttons are all on Now Playing). On a slider (the Mixer's faders, say), A picks it up, the stick moves it, and A or B lets go.

**A keyboard on screen.** A on a search box (or Y) opens a keyboard at the bottom, and the results update as you type. LT switches capital letters on and off, RT swaps between letters and a page of numbers and punctuation. X is backspace, Y is space, Start is Done, LB and RB move the cursor, and B closes it.

**Controller settings** (the cog at the bottom of the menu, kept on each device): choose whether the left stick or the D-pad moves (the other one seeks and changes the volume), start Shelf already in console mode, seek 10 or 30 seconds, and open the Mixer.

**Steam, JoyToKey and the like can stay on.** If a program turns your controller into keys or clicks as well, the doubled press is ignored. In an ordinary browser, the first song may need one click before it will play (a browser rule); the desktop player doesn't.

**On Android,** a controller's Start plays and pauses, LB and RB are previous and next, Select opens Now Playing and Y opens Search, and what's selected gets an outline when you use a controller or D-pad. Touch looks the same as before.

**A private session still counts for you.** What you play in a private session now stays in your own history, Home, mixes and stats, but other people don't see it (Friend activity, profiles, Blends), plugins don't get it, and it isn't sent to Last.fm or ListenBrainz. Android's Private session setting now says so. Update the server before the Android app.

**Album versions first.** Autoplay, radio, your mixes and suggestions now play the album version of a song, and keep live, demo, remix and acoustic versions until the album versions that fit run out, unless you chose one of those yourself (start from a live song, or a playlist of mostly live songs, and live songs are fair game). A reissue's new mix ("2017 Remix") counts as the album version. A song is also suggested only once, in one version, and never one that's already playing, queued or just played in another version. Titles in any language work the same way.

**Autoplay stays near where you started.** Each song Autoplay picks still follows the feel of what just played, but it also has to stay close to the songs you chose to start with, so an hour of country can no longer creep step by step into rap. A song from another genre still gets in when it really sounds like what you chose.

**No more Home over another page.** Now and then Shelf showed Home (or the albums grid) while the address said Settings or another page. It happened when a page that was still loading arrived after you had already moved on: Home redrawing for a new song, or an album page's cover sliding back into the grid. A page that's no longer the one you asked for now stops instead of drawing over it, and it doesn't change which songs a tap plays from either. The same goes for an artist page's extra rows, a search typed just before leaving Search, and the Admin page's live numbers.

**Shuffle on Android works as on the computer.** Turning shuffle on now shuffles the queue itself, with the song that's playing first, so the queue you see is the order the songs play in, and you can drag songs around in it while shuffled. Turning it off puts the order back (songs you added meanwhile go after). Before, Android kept a hidden order of its own, and could stop after a song or two. A Shuffle button on an album or playlist turns shuffle on and keeps the album's order for when you turn it off, and tapping a song plays from there in order, as on the computer. Android also gets **Smart shuffle**: tap shuffle a second time and a song that fits is mixed in after every three, marked with a sparkle in the queue, with a check to keep one. A third tap turns shuffle off and takes the suggestions you didn't play out again. It works over Connect too, both ways.

**A heart in Android's notification.** The music notification (and the lock screen, Android's media controls and the car) now has a heart for the song playing: tap it to add the song to Favourites, or take it out. It fills in for a song that's already there, and it works for music playing on another device you're controlling too. Podcast episodes don't get one.

**Smaller fixes.** New releases on Home and artist pages no longer say "Requested" when you haven't asked for them. Android's Private session setting now says plainly what it does.

**Android keeps a listen it couldn't send.** If sending a listen failed because of a network or server problem (some mobile networks put plain-http requests through a proxy), the app now keeps it with the time you played it and sends it later. Only a song the server no longer has drops it. The app's log says why a listen wasn't sent.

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
- **Windows:** `Shelf-Server-Setup-….exe`. Shelf Server sits in the notification area; the first time, Shelf opens in your browser and asks you to make the admin account.

**The player** (to listen on a device; connects to your server):
- **Android:** `Shelf-….apk`
- **Windows:** `Shelf-Setup-….exe`
- **Linux:** `shelf_…_amd64.deb` (Debian, Ubuntu, Mint) or `Shelf-….flatpak` (any distribution: `flatpak install --user Shelf-….flatpak`)
- **Mac:** `Shelf-…-mac.dmg` (open it, drag Shelf into Applications) or `Shelf-…-mac.zip` (unzips to `Shelf.app`). Apple Silicon and Intel. It isn't signed by Apple, so the first time: **System Settings → Privacy & Security → Open Anyway** (macOS 14 and older: right-click Shelf → Open).
- **Any browser:** just open your server's address.
