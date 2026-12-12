// Genre picks (picks.py on the server): tap a genre once for More, again for Less, again for
// neither. More plays it more in your mixes, Home and Autoplay; Less plays it less. Offered once
// at first sign-in (the broad genres only) and kept in Settings → Your genres (each broad genre
// opens to the narrower ones the library has). This file imports nothing so its rules can be
// tested on their own: the pages hand it `api`.

export const nextPick = (v) => (v === 1 ? -1 : v === -1 ? 0 : 1);
export const pickLabel = (v) => (v === 1 ? "More" : v === -1 ? "Less" : "");

export const GENRES_NOTE = "More plays it more in your mixes, Home and Autoplay. Less plays it less; music you choose yourself always plays.";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const chipHtml = (g) => `
  <button type="button" class="genre-chip" data-genre="${esc(g.genre)}" data-name="${esc(g.name)}" data-pick="${g.pick || 0}" aria-pressed="${!!g.pick}"
    aria-label="${esc(g.name)}${g.pick ? `: ${pickLabel(g.pick)}` : ""}">
    <span class="genre-mark" aria-hidden="true">${g.pick === 1 ? "+" : g.pick === -1 ? "−" : ""}</span>${esc(g.name)}<span class="genre-state">${pickLabel(g.pick)}</span>
  </button>`;

function setChip(b, pick) {
  const name = b.dataset.name;
  b.dataset.pick = String(pick);
  b.setAttribute("aria-pressed", String(!!pick));
  b.setAttribute("aria-label", pick ? `${name}: ${pickLabel(pick)}` : name);
  b.querySelector(".genre-mark").textContent = pick === 1 ? "+" : pick === -1 ? "−" : "";
  b.querySelector(".genre-state").textContent = pickLabel(pick);
}

/** The picks shown in `el`, as {genre: 1 | -1}. */
function picksIn(el, start) {
  const out = { ...start };
  el.querySelectorAll(".genre-chip").forEach((b) => {
    const v = Number(b.dataset.pick);
    if (v) out[b.dataset.genre] = v; else delete out[b.dataset.genre];
  });
  return out;
}

/** Draw the chips into `el`; `narrower`: each broad genre opens to its narrower ones. Calls
 *  `onChange(picks)` after each tap. */
export function mountPicker(el, data, { narrower = false, onChange = () => {} } = {}) {
  const groups = data.umbrellas.map((u) => `
    <div class="genre-group">
      <div class="genre-top">${chipHtml(u)}${narrower && u.narrower.length ? `
        <button type="button" class="icon-btn genre-more" data-genre="${esc(u.genre)}" aria-expanded="false"
          aria-label="More kinds of ${esc(u.name)}" title="More kinds of ${esc(u.name)}"><svg><use href="#i-down"/></svg></button>` : ""}</div>
      ${narrower && u.narrower.length ? `<div class="genre-narrower" data-for="${esc(u.genre)}" hidden>${u.narrower.map(chipHtml).join("")}</div>` : ""}
    </div>`).join("");
  const other = narrower && data.other?.length ? `
    <h3 class="genre-other-title">Other picks</h3>
    <p class="genre-other-note">Genres you picked that aren’t in the library any more.</p>
    <div class="genre-chips">${data.other.map(chipHtml).join("")}</div>` : "";
  el.innerHTML = `<div class="genre-chips${narrower ? " genre-tree" : ""}">${groups}</div>${other}`;
  el.addEventListener("click", (e) => {
    const more = e.target.closest(".genre-more");
    if (more) {
      const box = el.querySelector(`.genre-narrower[data-for="${CSS.escape(more.dataset.genre)}"]`);
      box.hidden = !box.hidden;
      more.setAttribute("aria-expanded", String(!box.hidden));
      return;
    }
    const chip = e.target.closest(".genre-chip");
    if (!chip) return;
    setChip(chip, nextPick(Number(chip.dataset.pick)));
    onChange(picksIn(el, {}));
  });
}

/** Settings → Your genres: the picker, saved a moment after each tap. */
export async function mountGenreSettings(box, api) {
  let data;
  try { data = await api.genres(); } catch { box.innerHTML = `<p class="muted">Couldn’t load your genres.</p>`; return; }
  if (!data.umbrellas.length && !data.other.length) {
    box.innerHTML = `<p class="genre-note">${GENRES_NOTE}</p><p class="muted">Your library doesn’t have genres to pick from yet. They come from the songs’ genre tags.</p>`;
    return;
  }
  box.innerHTML = `<p class="genre-note">${GENRES_NOTE}</p><div class="genre-picker"></div><p class="genre-saved muted" aria-live="polite"></p>`;
  const saved = box.querySelector(".genre-saved");
  let timer = 0;
  mountPicker(box.querySelector(".genre-picker"), data, {
    narrower: true,
    onChange: (picks) => {
      saved.textContent = "";
      clearTimeout(timer);
      timer = setTimeout(() => {
        api.saveGenres(picks).then(() => { saved.textContent = "Saved"; }, () => { saved.textContent = "Couldn’t save. Try again."; });
      }, 600);
    },
  });
}

let asking = false;

/** First sign-in: offer the broad genres once (Done saves, Skip or closing counts as asked).
 *  Waits for another dialog (What's new) to close first. */
export async function maybeAskGenres(session, api) {
  if (asking || !session.user || session.user.genresAsked === true) return; // a fresh sign-in may not say: ask the server
  asking = true;
  try {
    const data = await api.genres().catch(() => null);
    if (!data || data.asked || !data.umbrellas.length) return; // nothing to pick from yet: ask another time
    const other = document.querySelector("dialog[open]");
    if (other) await new Promise((done) => other.addEventListener("close", done, { once: true }));
    const d = document.createElement("dialog");
    d.className = "dialog genres-first";
    d.innerHTML = `
      <form method="dialog">
        <h2>What do you like?</h2>
        <p class="genre-note">Tap a genre once for more of it, twice for less. Your mixes, Home and Autoplay lean that way. You can change these any time in Settings.</p>
        <div class="genre-picker"></div>
        <div class="dialog-actions">
          <button class="btn" value="skip">Skip</button>
          <button class="btn btn-primary" value="ok">Done</button>
        </div>
      </form>`;
    document.body.append(d);
    let picks = {};
    mountPicker(d.querySelector(".genre-picker"), { umbrellas: data.umbrellas.map((u) => ({ ...u, narrower: [] })), other: [] },
      { onChange: (p) => { picks = p; } });
    d.addEventListener("close", () => {
      const done = d.returnValue === "ok" ? api.saveGenres(picks) : api.genresAsked();
      done.then(() => { session.user.genresAsked = true; }, () => {});
      d.remove();
    }, { once: true });
    d.showModal();
    d.querySelector(".genre-chip")?.focus();
  } finally {
    asking = false;
  }
}
