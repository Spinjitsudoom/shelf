# Console keyboard (PS4 style) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Rework the console on-screen keyboard (osk.js) to the approved PS4-style layout with word suggestions and controller-matched button labels.

**Architecture:** `padmap.js` gains `padFamily(id)`; the server gains `GET /api/words`; `osk.js` draws the new layout, reads the family from the connected pad, and fetches suggestions for the word at the cursor.

**Tech Stack:** plain ES modules, FastAPI, pytest, node:test, headless Chromium checks.

**Spec:** docs/superpowers/specs/2026-12-13-console-keyboard-design.md

## Global Constraints

- Keyboard height ≤ 40 % of a 1280×800 window (existing check `test_keyboard_height`).
- Button mapping unchanged: X ⌫, Y space, LB/RB cursor, LT caps, RT symbols, Start Done, B close.
- Commit and push each task to main; no Co-Authored-By trailer. Bump sw.js CACHE.

## Review Focus

1. Typing in a dialog field (lifted above the keys) still works with the taller keyboard: existing `test_keyboard_uncovers_dialog_field`.
2. A suggestion for a password field must never be fetched: browser check on a password field.
3. Slow /api/words answers arriving after more typing must not replace the newer word: suggestions are dropped when the word changed meanwhile.
4. Number fields: digits on the always-shown number row work: existing `test_keyboard_number_field`.
5. A pad id that isn't Sony's shows Xbox names (the test stub): new check.

---

### Task 1: padFamily

**Files:** Modify `src/shelf/web/js/padmap.js`; Test `tests/js/padmap.test.mjs`

- [ ] Test: `padFamily("Wireless Controller (STANDARD GAMEPAD Vendor: 054c Product: 09cc)")`, `padFamily("054c-0ce6-DualSense Wireless Controller")` and `padFamily("DualShock 4")` → `"playstation"`; `padFamily("Xbox 360 Controller (XInput STANDARD GAMEPAD)")`, `padFamily("Test pad (STANDARD GAMEPAD)")`, `padFamily("")` → `"xbox"`. Run `node --test tests/js/` (FAIL), implement, run (PASS), commit.

### Task 2: GET /api/words

**Files:** Create `src/shelf/words.py`; Modify `src/shelf/app.py`; Test `tests/test_words.py`

**Produces:** `words.index(rows, artist_genres) -> Index` and `Index.complete(prefix, n=5) -> list[str]`; route `GET /api/words?q=` (signed in) → `{"words": [...]}`; `q` under 2 letters → `[]`.

- [ ] Tests (unit, on dict rows): artists before albums before genres before songs; a word inside a name matches ("church" → "Metal Church"); case-insensitive and accent-folded (`videos.fold`); duplicates once; at most 5; shorter first within a kind. API test on the `client` fixture: `/api/words?q=op` → includes "Opening"; `q=o` → `[]`.
- [ ] FAIL, implement (sorted (word, rank, len, name) list + bisect on the prefix; rebuilt when the catalog snapshot changes), PASS, commit.

### Task 3: The new keyboard

**Files:** Modify `src/shelf/web/js/osk.js`, `src/shelf/web/style.css`, `src/shelf/web/sw.js`, `src/shelf/web/js/api.js` (`words(q)`); Test `tests/browser/console_check.py`

- [ ] Update the keyboard checks to the new layout, then run (FAIL):
  - opening: focus on `q`; rows: number row, q-row, a-row, z-row, bottom row (5); letter page shows `1234567890` and `',.-/`; `&:@_!?` only after RT.
  - side column: from `p`, RIGHT → `[data-osk=left]`; the ⌫ key sits on the number row.
  - labels: stub pad shows "LT" on the ⇧ key and "Start" on Done; with the stub's id set to a DualSense id before load, "L2" and "OPTIONS".
  - suggestions: type "op" → a `.osk-suggest` button "opening"; UP from the number row reaches it; A on it makes the field "opening"; none in a password field (no /api/words request).
  - height ≤ 320 px on both pages.
- [ ] Implement, run the whole console_check (PASS), screenshot letters and symbols pages, commit.

### Task 4: Docs

- [ ] README Game controller section and FEATURES 2.1.6 entry; run the full suite in the background; commit.
