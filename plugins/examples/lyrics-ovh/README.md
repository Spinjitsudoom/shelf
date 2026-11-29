# Lyrics from lyrics.ovh

An example Shelf plugin: lyrics from [lyrics.ovh](https://lyrics.ovh) for songs Shelf has none
for (the song's own files and LRCLIB are tried first).

- **Uses:** `@plugin.lyrics` (a server part: on for everyone once the admin turns it on), a
  server setting, `ctx.http`, and the shared storage (`ctx.shared_store`) to remember answers.
- **Test it:** `pytest plugins/examples/lyrics-ovh`
