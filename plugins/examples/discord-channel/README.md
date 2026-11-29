# Post to my Discord channel

An example Shelf plugin: each song you play is posted to a Discord channel of yours, through
that channel's webhook.

- **Uses:** `@plugin.on("song.played")`, a secret setting (the webhook address), `ctx.http`,
  `ctx.log`, and a route (`POST /api/plugins/discord-channel/test`) to send a test message.
- **Why a channel and not your Discord status:** a server can't set your Discord profile's
  "Listening to" status; that needs the Discord app on the same computer.
- **Test it:** `pytest plugins/examples/discord-channel`
