// Pick an album's cover from what MusicBrainz has: Library health's "Choose cover" (which can
// also go back to the album's own) and the tag editor's "Find on MusicBrainz".

import { api } from "./api.js";
import { esc } from "./util.js";

/** Open the chooser. `onPick({ mbid })` (or `{ own: true }`, offered when `own`) does the work;
 *  the chooser closes when it resolves and shows its error when it throws. */
export async function pickCover(albumId, title, { own = false, onPick }) {
  const d = document.createElement("dialog");
  d.className = "dialog cover-dialog";
  d.innerHTML = `<form method="dialog"><h2>A cover for ${esc(title)}</h2>
    <p class="cover-status">Looking on MusicBrainz…</p><div class="cover-grid"></div>
    <div class="dialog-actions">${own ? `<button class="btn" type="button" data-cover="own">Use the album’s own</button>` : ""}<button class="btn" value="cancel">Close</button></div></form>`;
  document.body.append(d);
  d.addEventListener("close", () => d.remove());
  d.showModal();
  const status = d.querySelector(".cover-status");
  // Listening from the start: "Use the album's own" works while MusicBrainz is still being asked
  // (slow when it's busy, or while Find missing covers is running).
  d.addEventListener("click", async (e) => {
    const mine = e.target.closest('[data-cover="own"]');
    const pick = e.target.closest(".cover-pick");
    if (!mine && !pick) return;
    status.textContent = mine ? "Going back to the album’s own cover…" : "Downloading the cover…";
    try {
      await onPick(mine ? { own: true } : { mbid: pick.dataset.mbid });
      d.close();
    } catch (err) { status.textContent = err.message; }
  });
  try {
    const found = await api.coverCandidates(albumId);
    status.textContent = found.length ? "Pick the one that’s this album. It’s downloaded at full size." : "MusicBrainz has nothing under that title and artist.";
    d.querySelector(".cover-grid").innerHTML = found.map((c) => `
      <button class="cover-pick" type="button" data-mbid="${esc(c.mbid)}">
        <img src="${esc(c.image)}" alt="" loading="lazy" onerror="this.closest('.cover-pick').hidden = true">
        <span><b>${esc(c.title)}</b>${esc(c.artist)}${c.year ? `, ${c.year}` : ""}${c.type ? ` (${esc(c.type)})` : ""}</span>
      </button>`).join("");
  } catch (err) { if (d.open) status.textContent = err.message; }
}
