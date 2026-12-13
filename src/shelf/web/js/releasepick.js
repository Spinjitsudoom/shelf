// Which MusicBrainz release an album is, when Shelf isn't sure: the tag editor's MusicBrainz
// buttons open this on their first press.

import { esc } from "./util.js";

/** Show `choices` (from the server's search) and resolve with `load(release id)`'s answer for
 *  the one picked, or null when closed. A failed load shows its error and lets them pick again. */
export function pickRelease(title, choices, load) {
  return new Promise((resolve) => {
    const d = document.createElement("dialog");
    d.className = "dialog release-dialog";
    const line = (c) => [c.artist, c.year, c.country, c.format, c.tracks ? `${c.tracks} track${c.tracks === 1 ? "" : "s"}` : ""]
      .filter(Boolean).map((x) => esc(String(x))).join(" · ");
    d.innerHTML = `<form method="dialog"><h2>Which is ${esc(title)}?</h2>
      <p class="release-status">${choices.length ? "Pick the release that matches the album: its details fill the fields." : "MusicBrainz doesn’t know this album."}</p>
      <ul class="release-list">${choices.map((c) => `<li><button class="release-pick" type="button" data-release="${esc(c.id)}">
        <b>${esc(c.title)}</b><span>${line(c)}</span></button></li>`).join("")}</ul>
      <div class="dialog-actions"><button class="btn" value="cancel">Close</button></div></form>`;
    document.body.append(d);
    let result = null;
    d.addEventListener("close", () => { d.remove(); resolve(result); });
    const status = d.querySelector(".release-status");
    d.addEventListener("click", async (e) => {
      const pick = e.target.closest(".release-pick");
      if (!pick) return;
      status.textContent = "Reading that release…";
      d.querySelectorAll(".release-pick").forEach((b) => { b.disabled = true; });
      try {
        result = await load(pick.dataset.release);
        d.close();
      } catch (err) {
        status.textContent = err.message || "Couldn’t read that release";
        d.querySelectorAll(".release-pick").forEach((b) => { b.disabled = false; });
      }
    });
    d.showModal();
  });
}
