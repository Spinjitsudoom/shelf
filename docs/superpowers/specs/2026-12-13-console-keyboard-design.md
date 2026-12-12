# Console keyboard, PS4 style

## Why

The owner wants the controller keyboard (console mode: web app and desktop player) to feel like
the PS4's on-screen keyboard. Gyro aiming was considered and dropped by the owner.

## What the owner approved (2026-12-13)

```
 ┌──────────────────────────────────────────────────────────────────┐
 │ metall|                                                          │
 │  metallica    metal church    metalcore            ↑ suggestions │
 ├────────────────────────────────────────────────┬─────────────────┤
 │  1  2  3  4  5  6  7  8  9  0                  │ [ ⌫        □ ]  │
 │  q  w  e  r  t  y  u  i  o  p                  │ [ ◀ L1 ][ R1 ▶ ]│
 │  a  s  d  f  g  h  j  k  l  '                  │ [ Clear       ] │
 │  ⇧  z  x  c  v  b  n  m  ,  .                  │                 │
 │ [ &@# R2 ][ ⇧ L2 ][   Space   △ ][ - ][ / ]    │ [ Done  OPTIONS]│
 └────────────────────────────────────────────────┴─────────────────┘
```

- The number row is always on screen, and ' , . - / sit on the letter page. R2 (or the &@# key)
  swaps the letters for the other symbols; the number row stays.
- Bigger keys. The action keys (backspace, cursor left and right, Clear, Done) are a column on
  the right.
- Word suggestions above the keys finish the word being typed, from the library's names
  (artists, albums, song titles, genres). The D-pad reaches them; picking one replaces the word.
  None in password fields or number fields.
- The keys show the controller's own buttons: PlayStation symbols (□ △ L1 L2 R2 OPTIONS) when a
  DualShock 4 or DualSense is connected, Xbox names (X Y LB LT RT Start) otherwise.
- The buttons don't move: □/X backspace, △/Y space, L1/R1 cursor, L2/LT capitals, R2/RT symbols,
  OPTIONS/Start Done, B closes.

## Not

- No gyro (owner, 2026-12-13).
- Not the native Android app: it uses the phone's own keyboard.

## Builder's calls

- Suggestions come from a new `GET /api/words?q=` (up to 5): names with a word starting with the
  typed word, artists first, then albums, genres, songs; shorter names first. Shown from 2 letters.
- The PlayStation look is picked from the pad's id (Sony's vendor id 054c, or "DualSense",
  "DualShock", "Wireless Controller"). Steam Input presents a PlayStation pad as an Xbox one, so
  through Steam the Xbox names show.
- The ⇧ key and the &@# key do what L2 and R2 do.
- The keyboard stays within the existing height limit (40 % of a 1280×800 window).
