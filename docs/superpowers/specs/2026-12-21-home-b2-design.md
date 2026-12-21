# Home, B2 layout ("Press play, Shelf's own look")

Status: draft for the owner's approval, 2026-12-21.
Mockup: https://claude.ai/artifact/6FcXpcNwwNxWybS6NECe4m (artboard "B2 · Press play, Shelf's own look").

## Why

Crowd picks (2026-12-21-crowd-picks-design.md) now know how about 87% of the owner's library relates, while
only about 1,200 of 65,000 songs have ever been played. The owner asked to redo Home "to better suit the new
algorithm". Of two layouts they liked B (one-press radio at the top) but found it "too similar to Spotify",
so B2 keeps B's order and gives each part a look of its own, built on Shelf's name: a shelf of CDs and records.

Success: opening Home, one press starts good music; what you love is in reach; and the never-played part of
the shelf shows up with a reason you can read.

## Goals

- **Shelf Radio** at the top: one press plays an endless station from your shelf; a dial picks where it starts.
- **On your shelf**: what you play most, as a physical shelf (a few covers face out, the rest as spines).
- **Made for you**: the same mixes, drawn as sleeves with the record sliding out.
- **Because you played "<album>"**: one big pick plus a short list, each with a plain reason
  ("Listeners pair them", "Sounds alike", "Same era", "Same genre").
- **New on the shelf**: Recently added, renamed.
- The same layout on the web app, the desktop player (same page), Shelf Lite (WebView) and the native
  Android app (android parity rule).

## Non-goals

- No change to how recommendations are scored, beyond reporting which part of the score was biggest.
- No change to mixes, Discover, radio's song choice, or the Browse pages.
- No real turning of a dial (no drag gesture); the dial is a row of buttons drawn as a dial.

## Anti-goals

- Looking like Spotify: no 2×3 / 3×2 quick-tile grid, no coloured "banner" hero, no identical square
  carousel for every row.
- Reasons that lie: a reason shown must be the part of the score that actually was biggest.
- Losing anything Home does today without a place for it (see "What happens to today's rows").

## Approaches considered

1. **A, "Your shelf, discovered"**: today's Home plus new crowd rows ("Waiting on your shelf", two
   "Because you played"). Most discovery on screen; looks like today, so like Spotify.
2. **B, "Press play"**: big station card, 6 quick tiles, mixes, one "Because you played" row. The owner liked
   the shape but found it too like Spotify.
3. **B2** (picked by the owner): B's order, with the radio dial, the shelf of spines, sleeve mixes and the
   feature-plus-list pick row.

## The page, top to bottom

Header stays as today: "Home", the greeting, the week's listening line linking to stats (hidden in console).

### 1. Shelf Radio (replaces today's hero)

- Label "SHELF RADIO", a title, one line of text, a round play knob, and a dial: tick marks with up to
  5 song names along it as buttons and a needle on the chosen one.
- **Dial songs** (the seeds): your most recently played distinct songs, one per artist, newest first, up to 5
  (phone: 3). A song you skipped in under 30 s doesn't count.
- **Something is playing or paused**: title "Tuned to <song>", the needle on it (added to the dial if it isn't
  one), the knob shows play/pause and resumes or pauses what's there. This keeps today's hero job (resume).
- **Nothing loaded**: title "Tuned to <first seed>"; the knob starts that song's radio
  (`/api/radio?track=<id>`, already crowd-aware through `_recommend`).
- **Pressing a dial song** moves the needle and starts that song's radio straight away (one press, as the
  layout's name says).
- **New listener with no plays**: no dial; title "Shelf Radio", text "Plays your whole shelf, one song
  leading to the next", knob plays Shuffle everything (today's welcome hero action).
- Body text: "Plays on from your own shelf, steered by what you play and what other listeners pair together."
  When crowd picks are off: "…steered by what you play." (no listener claim).

### 2. On your shelf (replaces "Recently played" and "Most played")

- Albums you play most (plays in the last 90 days, at least 2), then the recently played ones not already
  in, up to 16.
- The first 2 stand face out (cover art), the rest are spines: a narrow upright bar in the album's colour
  with the title running down it; height varies a little per album (from its id, so it doesn't jump).
- Spine colour: the album's `color`; with none, a colour made from the album id from a fixed muted palette.
  Title text white or near-black, whichever reads better on that colour.
- A shelf plank under them. Scrolls sideways when it doesn't fit. Tap or A = open the album; long-press
  or menu = the album's usual menu (play, queue…).
- Hidden when you have fewer than 3 played albums (a new listener sees "New on the shelf" higher instead).

### 3. Made for you

- Today's mixes and Discover (and the DJ card when the AI DJ is on), each drawn as a sleeve with a record
  half out to the right; the record's label takes the mix colour. Same taps as today.

### 4. Because you played "<album>"

- Seed album: the one you played most in the last 7 days (else 30 days); none: no row.
- Picks: `_recommend` from that album's songs over the library, folded to albums with `like_albums`, other
  artists only, up to 6 albums.
- **Feature**: the best pick you've never played, else the best pick. Big cover, a small line ("Listeners'
  first pick" when its biggest reason is crowd, else "Top pick"), title, "<artist> · on your shelf, never
  played" (or "· last played <when>").
- **List**: the next 4–5 picks, each: small cover, title, artist, and its reason on the right.
- **Reasons**: `_recommend` gains an optional `why=True` that adds `_why` to each pick: the name of the
  largest single part of that song's score among crowd ("Listeners pair them"), sound ("Sounds alike"),
  era ("Same era"), genre ("Same genre"), played-together ("Played together here"). An album's reason is
  the reason of its best song.
- A second row (another seed album) only when it would show at least 4 albums; at most 2 rows.

### 5. New on the shelf

- Today's "Recently added", renamed, same data and covers.

### What happens to today's rows

| Today | B2 |
|---|---|
| Now playing / last played / welcome hero | Shelf Radio (section 1) |
| Recently played, Most played | On your shelf |
| Recently added | New on the shelf |
| Made for you, New from your artists, podcasts, plugin rows | Stay |
| More like <artist>, Because you like <genre>, Haven't heard these in a while, From artists you follow | Stay, below, in the learned order |

Sections 1–3 are fixed at the top. "Because you played" joins the learned order with a base weight just
under "mixes" (new kind `played`); everything after keeps today's learned order (`home.py`).

## Constraints

- Server: FastAPI, `/api/home` keeps every key it returns today (older apps read them), and adds
  `radio` (seeds), `shelf` (albums with `face`), and `played:<albumId>` rows (`kind: "played"`, with
  `seed`, `feature`, `picks` each carrying `why`).
- Console/controller mode: every dial song, spine and pick is a real button and reachable by the D-pad in
  reading order; the dial scrolls, it never traps focus.
- Light and dark themes both: plank and dial use theme colours; spines use album colours.
- Phone width: the dial shows 3 songs; spines and sleeves scroll sideways; feature stacks above the list.
- Speed: Home already makes "More like" rows once per person per day and caches them; "Because you played"
  uses the same cache keyed on the seed album, so Home doesn't get slower on repeat visits.
- Android: `HomeScreen.kt` draws the same sections in Compose from the same JSON; Shelf Lite gets it
  through the web page.
- Service worker cache version bumps with the web change.

## Left to the builder

- Exact sizes, spacing and tick count, within the mockup's look.
- The muted fallback palette for spines.
- How the needle moves (instant or a short slide that respects Reduce Motion).
- Test layout, following the existing Home and recommendation tests.
