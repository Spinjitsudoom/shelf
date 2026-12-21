# Home loads without waiting (short design)

Status: approved by the owner on 2026-12-21 ("lets do it" to options 1–3).

## Why

On the owner's server (65,811 songs, sound measuring still catching up after the move to
Linux), Home and the mixes both took 37.4 s at 19:07, three minutes after a measuring batch.
Warm, they take 0.2 s and 0.02 s. The time all goes into remaking mixes and Home's rows
from nothing, and the apps wait for both before drawing anything.

- `measured` in the mixes' key moved every 500 newly measured songs: about every 30 minutes
  while the server measures its backlog (~470 songs a batch, days of it).
- Each scan changes the songs, so the crowd numbers and other shared lists are worked out
  again on the next visit.
- `mixes.library_stamp(count)` was `count // max(50, count // 50)`: about 50 for any library
  over 2,500 songs, so a library that grew a lot never got new mixes before the next day.

## What changes

1. **Show what's ready, remake behind it.** When a person's mixes are out of date only because
   of the library or the day (not their own likes, turned-down songs or genre picks), the last
   mixes they had are served at once and new ones are made in the background, one maker per
   person. Their own changes still remake mixes before answering, as now.
2. **Made ahead after scans and measuring.** The half-hourly maker (`_warm_mixes`) also wakes
   after every scan and after each measuring run, and warms Home (by asking for it) as well
   as the mixes, for everyone seen this month.
3. **Coarser and correct stamps.** `measured` moves every tenth of the library measured
   (`mixes.measured_stamp`). `library_stamp` moves every 50 songs below 2,500 songs, then
   every ~2% of the library.
4. **The apps don't wait for mixes.** Web and Android draw Home when `/api/home` answers and
   put "Made for you" in when `/api/mixes` does.

## Approaches considered

- Serve stale + remake in background (chosen): no waiting except the very first visit after a
  restart, and the code stays where it is.
- Only make the remaking faster (caching version info, crowd lookups): about a third off a
  cold load, still tens of seconds on the server. Left for later (option 4).
- Remake only on a schedule, never on request: mixes could lag hours behind a like.

## Left to the builder

Placeholder look of "Made for you" while it loads; log wording.
