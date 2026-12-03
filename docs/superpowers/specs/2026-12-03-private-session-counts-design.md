# Private session still counts (design, short)

## Why

The owner had Private session on in the Android app and found their phone's listens never counted:
a private session currently records nothing (no play, no skip). The owner wants a private session
to keep their listening **to themselves**, not to throw it away: "the play count should go up even
with a private session", and it "should still feed mixes and recommendations".

## Decided (owner, 2026-12-03)

A play in a private session:
- **counts for the listener:** play counts (artist pages, albums), their Recently played / history,
  Home, Your listening and Wrapped, mixes and recommendations (skips in a private session count for
  suggestions too);
- **adds to anonymous totals everyone sees:** artist and album play counts are everyone's plays
  added up, and private plays are in them (owner, 2026-12-03); nothing there says who played;
- **is hidden from everyone else as yours:** Friend activity, the listener's profile (top songs/artists),
  Blends with other people, and any other place one person sees another's listening;
- **doesn't leave the server, except to the listener's own webhooks:** not sent to Last.fm /
  ListenBrainz, not passed to plugins (no `played`, `song.started`, `song.paused`, `play.started` or
  `song.skipped` events, and left out of plugins' history). The listener's own webhooks do get
  private plays and a private session's Connect playing/paused (owner, 2026-12-03: a webhook is that
  person's own choice).

"Share what I listen to" (account-wide) is unchanged: off still hides everything from others.

## Approaches

1. **Mark the play (chosen).** The client sends the play with `private=1`; the server stores it in
   `plays` with a `private` flag; every place others see listening skips flagged plays; scrobbling and
   webhooks skip them. The listener's own views read all plays.
2. Keep two tables (plays and private plays): every own-listening query would need a union. Rejected.
3. Client keeps private plays locally: then counts and mixes wouldn't see them. Rejected (the ask).

## Design

- **Database:** `plays.private INTEGER NOT NULL DEFAULT 0` (added the way db.py adds `user_id`).
- **API:** `POST /api/tracks/{id}/played?private=1` (also with `at`); `POST /api/tracks/{id}/skipped`
  accepts the same and is recorded as normal (skips are only used for suggestions). Old clients
  sending nothing private stay as today.
- **Server:** queries that show one person's listening to another person exclude `private = 1`:
  Friend activity, profile pages (`/api/profile/{id}`), Blends, the Connect/now-playing presence if it
  reads plays, Admin's per-person listening if shown to others (an admin seeing counts is fine).
  `scrobbler.queue` and plugin events skip private plays; `_tell_played` sends them to the
  listener's webhooks only (`Sender.emit(..., plugins=False)`).
  Everything a person sees about their own listening includes them.
- **Clients:** web player (player.js) and Android (PlaybackService: counter and skips) send plays and
  skips in a private session with `private=1` instead of not sending them. Offline-kept plays carry
  the flag (web offline.js queue, Android PlayOutbox lines gain a third field; old two-field lines
  read as not private).
- **Words:** Private session's description on web and Android: "Songs you play on this device still
  count for you (history, Home, your mixes) but nobody else sees them, and they aren't sent to
  Last.fm or ListenBrainz." (Exact copy may be tightened; it must say both halves.)

## Left to the builder

Finding every "others see it" query (grep for `FROM plays` / `JOIN plays` and check each), the exact
migration, test layout.
