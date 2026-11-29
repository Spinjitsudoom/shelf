# Song of the Day

An example Shelf plugin: a row on Home with one song from your shelf you haven't heard in a
while, a new one each day.

- **Uses:** `@plugin.home_row`, a person's setting (`skip_recent_days`), the plugin's storage
  (`ctx.store`), `ctx.library.songs(not_played_by=…)`, and a per-person daily job.
- **Try it:** copy this folder into `<Shelf data>/plugins-dev/`, turn on developer mode in
  Admin → Plugins, turn it on for the server, then for yourself in Settings → Plugins.
- **Test it:** `pytest plugins/examples/song-of-the-day`
