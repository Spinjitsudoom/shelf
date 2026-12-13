// The tag editor in Admin: the Edit tags group (search, Browse all artists) and its own pages,
// every artist, one artist (with Rename), and an album's editor. Edits are written into the
// music files by the server (tagedit.py). Admin tools stay in Admin: nothing here shows in
// the rest of Shelf (owner, 2026-12-12).

import { api, invalidate } from "./api.js";
import { esc, plural, toast } from "./util.js";
import { pickCover } from "./coverpick.js";
import { pickRelease } from "./releasepick.js";
import { row } from "./views.js";

const ONLY_ADMINS = `<div class="page"><div class="empty"><strong>Only admins can open this</strong>Ask the person who runs this server. <a href="#/" style="text-decoration:underline">Go home</a></div></div>`;
const CHUNK = 200; // artists drawn at a time as the list scrolls
const POLL_MS = 500;

const artistHref = (name) => `#/admin/tags/artist/${encodeURIComponent(name)}`;
const albumHref = (id, song) => `#/admin/tags/album/${id}${song ? `?song=${song}` : ""}`;
/** An album's cover (or its plain square when it has none), for the artist page. */
const coverImg = (id, version, title, size = 320) => version
  ? `<img class="tags-art" src="api/albums/${id}/cover?size=${size}&v=${version}" alt="" loading="lazy">`
  : `<span class="tags-art tags-art-none" aria-hidden="true">${esc((title || "?").trim()[0] || "?")}</span>`;
const back = (href, label) => `<a class="back-link" href="${href}"><svg><use href="#i-back"/></svg>${esc(label)}</a>`;

// ---------- the Edit tags group in Admin ----------

/** The group's search: albums, songs and artists, each opening its page. */
export function mountTagSearch(box) {
  box.innerHTML = `
    <p class="people-note">Fix a song’s or an album’s details. The changes are written into the music files, so other apps see them too.</p>
    <div class="tags-find">
      <label class="set-search tags-search">
        <svg aria-hidden="true"><use href="#i-search"/></svg>
        <input type="search" placeholder="Search songs and albums" aria-label="Search songs and albums to edit" autocomplete="off">
      </label>
      <a class="btn" href="#/admin/tags/artists">Browse all artists</a>
    </div>
    <div class="tags-results"></div>
    <div class="tags-mbfill"></div>`;
  mountFill(box.querySelector(".tags-mbfill"));
  const input = box.querySelector("input");
  const out = box.querySelector(".tags-results");
  let timer = 0, asked = 0, pending = null;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    pending?.abort(); // typing on calls off the search still on its way
    const q = input.value.trim();
    if (!q) { out.innerHTML = ""; return; }
    timer = setTimeout(async () => {
      const n = ++asked;
      pending = new AbortController();
      const r = await api.tagSearch(q, pending.signal).catch((e) => (e?.name === "AbortError" ? undefined : null));
      if (n !== asked || r === undefined) return;
      out.innerHTML = resultsHtml(r);
    }, 300);
  });
}

const FIELD_NAMES = { title: "Title", artist: "Artist", albumArtist: "Album artist", trackNo: "Track number",
  discNo: "Disc", year: "Year", genre: "Genre", album: "Album" };

/** The pass after scans that fills missing details from MusicBrainz: its switch, how it's going,
 *  and the changes it made. */
function mountFill(box) {
  let timer = 0, shown = "";
  box.innerHTML = `${row("Fill in missing details from MusicBrainz",
    `After each scan, albums with an empty year, genre, album artist, track number or title are looked up, and when MusicBrainz surely has the same album, the empty ones are written into the files. Nothing already filled in is changed.<br><span class="tags-mbfill-status"></span>`,
    `<button class="switch" type="button" role="switch" data-mbfill aria-checked="true" aria-label="Fill in missing details from MusicBrainz"></button>`)}
    <details class="tags-mbfill-recent" hidden><summary>Recent changes from MusicBrainz</summary><ul></ul></details>`;
  const status = box.querySelector(".tags-mbfill-status");
  const recent = box.querySelector(".tags-mbfill-recent");
  const list = recent.querySelector("ul");
  // Updated in place every few seconds while it runs: the list stays open, scrolled where it was.
  const draw = (s) => {
    box.querySelector("[data-mbfill]").setAttribute("aria-checked", String(s.on));
    status.textContent = s.running ? `Looking up ${s.done} of ${plural(s.total, "album")}…`
      : !s.online ? "Online lookups are off on this server (artist_info in its settings), so this doesn’t run." : "";
    status.hidden = !status.textContent;
    const html = s.recent.map((c) =>
      `<li><strong>${esc(c.title)}</strong> ${esc(FIELD_NAMES[c.field] || c.field)}: ${c.old ? esc(c.old) : "<i>empty</i>"} → ${esc(c.new ?? "")}<span class="health-path">${esc(c.path)}</span></li>`).join("");
    if (html !== shown) {
      const top = list.scrollTop;
      list.innerHTML = html;
      list.scrollTop = top;
      shown = html;
    }
    recent.hidden = !s.recent.length;
    clearTimeout(timer);
    if (s.running) timer = setTimeout(() => { if (box.isConnected) load(); }, 3000);
  };
  const load = () => api.tagFill().then(draw).catch(() => { status.textContent = ""; });
  box.addEventListener("click", async (e) => {
    const sw = e.target.closest("[data-mbfill]");
    if (!sw) return;
    const on = sw.getAttribute("aria-checked") !== "true";
    sw.setAttribute("aria-checked", String(on));
    try { draw(await api.tagFillSwitch(on)); } catch (err) { toast(err.message || "Couldn’t change that"); load(); }
  });
  load();
}

function resultsHtml(r) {
  if (!r) return `<p class="people-note">Couldn’t search right now.</p>`;
  const part = (title, items) => items.length ? `<h3 class="row-title-plain">${title}</h3><ul class="tags-hits">${items.join("")}</ul>` : "";
  const html = [
    part("Albums", r.albums.map((a) => `<li><a class="tags-hit" href="${albumHref(a.id)}">${esc(a.title)}<span>${esc(a.artist)}${a.year ? ` · ${a.year}` : ""} · ${plural(a.songs, "song")}</span></a></li>`)),
    part("Songs", r.songs.map((s) => `<li><a class="tags-hit" href="${albumHref(s.albumId, s.id)}">${esc(s.title)}<span>${esc(s.artist)} · ${esc(s.album)}</span></a></li>`)),
    part("Artists", r.artists.map((a) => `<li><a class="tags-hit" href="${artistHref(a.name)}">${esc(a.name)}<span>${plural(a.albums, "album")}</span></a></li>`)),
  ].join("");
  return html || `<p class="people-note">Nothing found.</p>`;
}

// ---------- the pages ----------

/** #/admin/tags/…: every artist, one artist, or an album's editor. */
export async function tagsView(el, route, { session, dialog, guard }) {
  if (!session.user?.admin) { el.innerHTML = ONLY_ADMINS; return null; }
  if (route.page === "artists") return artistsPage(el);
  if (route.page === "artist") return artistPage(el, route.artist, dialog);
  return albumPage(el, route.id, route.song, dialog, guard);
}

async function artistsPage(el) {
  const all = await api.tagArtists();
  el.innerHTML = `
    <div class="page tags-page">
      ${back("#/admin?g=tags", "Admin")}
      <header class="page-head"><h1 class="page-title">All artists</h1></header>
      <div class="tags-tools">
        <div class="tags-tools-row">
          <input class="tags-filter" type="search" placeholder="Filter artists" aria-label="Filter artists" autocomplete="off">
          <span class="tags-count"></span>
        </div>
        <nav class="tags-letters" aria-label="Jump to a letter"></nav>
      </div>
      <ul class="tags-artists"></ul>
      <div class="tags-more" aria-hidden="true"></div>
    </div>`;
  const list = el.querySelector(".tags-artists");
  const more = el.querySelector(".tags-more");
  const letters = el.querySelector(".tags-letters");
  const letterOf = (name) => { const c = name.trim()[0]?.toUpperCase() ?? "#"; return /[A-Z]/.test(c) ? c : "#"; };
  let shown = [], drawn = 0;
  const drawMore = (upTo = drawn + CHUNK) => {
    const add = shown.slice(drawn, upTo);
    let last = drawn ? letterOf(shown[drawn - 1].name) : null;
    list.insertAdjacentHTML("beforeend", add.map((a) => {
      const l = letterOf(a.name);
      const head = l !== last ? `<li class="tags-letter" id="tags-letter-${l}">${l}</li>` : "";
      last = l;
      const what = a.albums ? `${plural(a.albums, "album")} · ${plural(a.songs, "song")}` : `${plural(a.songs, "song")} on others’ albums`;
      return `${head}<li><a class="tags-artist" href="${artistHref(a.name)}"><b>${esc(a.name)}</b><span>${what}</span></a></li>`;
    }).join(""));
    drawn += add.length;
  };
  const filter = () => {
    const q = el.querySelector(".tags-filter").value.trim().toLowerCase();
    shown = q ? all.filter((a) => a.name.toLowerCase().includes(q)) : all;
    list.innerHTML = "";
    drawn = 0;
    drawMore();
    el.querySelector(".tags-count").textContent = plural(shown.length, "artist");
    const have = [...new Set(shown.map((a) => letterOf(a.name)))];
    letters.innerHTML = have.map((l) => `<button type="button" class="tags-jump" data-letter="${l}">${l}</button>`).join("");
  };
  letters.addEventListener("click", (e) => {
    const l = e.target.closest("[data-letter]")?.dataset.letter;
    if (!l) return;
    const at = shown.findIndex((a) => letterOf(a.name) === l);
    if (at >= drawn) drawMore(at + CHUNK);
    el.querySelector(`#tags-letter-${CSS.escape(l)}`)?.scrollIntoView({ block: "start" });
  });
  el.querySelector(".tags-filter").addEventListener("input", filter);
  const seen = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting) && drawn < shown.length) drawMore();
  });
  seen.observe(more);
  filter();
  return () => seen.disconnect();
}

async function artistPage(el, name, dialog) {
  let a;
  try {
    a = await api.tagArtist(name);
  } catch (e) {
    el.innerHTML = `<div class="page">${back("#/admin/tags/artists", "All artists")}<div class="empty"><strong>No songs credit ${esc(name)}</strong>${esc(e.message || "")}</div></div>`;
    return null;
  }
  el.innerHTML = `
    <div class="page tags-page">
      ${back("#/admin/tags/artists", "All artists")}
      <header class="page-head tags-head"><h1 class="page-title">${esc(a.name)}</h1>
        <button class="btn tags-rename" type="button">Rename artist</button></header>
      <div class="tags-job" hidden></div>
      <p class="people-note">${[a.albums.length ? plural(a.albums.length, "album") : "", a.otherSongs.length ? `${plural(a.otherSongs.length, "song")} on other albums` : ""].filter(Boolean).join(" · ")}</p>
      ${a.albums.length ? `<h3 class="row-title-plain">Albums</h3><ul class="tags-tiles">${a.albums.map((x) =>
        `<li><a class="tags-tile" href="${albumHref(x.id)}">${coverImg(x.id, x.cover, x.title)}<b>${esc(x.title)}</b><span>${x.year ?? "No year"} · ${plural(x.songs, "song")}</span></a></li>`).join("")}</ul>` : ""}
      ${a.otherSongs.length ? `<h3 class="row-title-plain">Songs on other albums</h3><ul class="tags-songs">${a.otherSongs.map((s) =>
        `<li><a class="tags-song" href="${albumHref(s.albumId, s.id)}">${coverImg(s.albumId, s.cover, s.album, 96)}<span><b>${esc(s.title)}</b>${esc(s.album)}</span></a></li>`).join("")}</ul>` : ""}
    </div>`;
  el.querySelector(".tags-rename").addEventListener("click", async () => {
    const v = await dialog({
      title: `Rename ${a.name}`,
      text: "The new name is written into every song that credits them, as artist and album artist.",
      fields: [{ name: "to", label: "New name", value: a.name }],
      confirm: "Next",
    });
    const to = v?.to?.trim();
    if (!to || to === a.name) return;
    const p = await api.tagRenamePreview(a.name, to);
    const join = p.merges ? ` ${to} already has ${plural(p.merges, "album")}: these join them.` : "";
    const ok = await dialog({
      title: `Rename ${a.name} to ${to}?`,
      text: `Changes ${plural(p.songs, "song")} in ${plural(p.albums, "album")}.${join}`,
      confirm: "Rename",
    });
    if (!ok) return;
    const box = el.querySelector(".tags-job");
    let state;
    try {
      state = await runJob(api.tagRename(a.name, to), box);
    } catch (e) {
      toast(e.message || "Couldn’t rename");
      return;
    }
    invalidate();
    if (state.failed.length) return; // the list of files it couldn't write stays on this page
    toast(`Renamed to ${to}`);
    location.hash = artistHref(to);
  });
  return null;
}

const ALBUM_FIELDS = [["album", "Album"], ["albumArtist", "Album artist"], ["year", "Year"], ["genre", "Genre"]];
const SONG_FIELDS = [["trackNo", "#"], ["title", "Title"], ["artist", "Artist"], ["discNo", "Disc"], ["genre", "Genre"]];
const NUMBERS = new Set(["year", "trackNo", "discNo"]);
const SONG_NAMES = { trackNo: "Track number", title: "Title", artist: "Artist", discNo: "Disc", genre: "Genre" };
/** A field's MusicBrainz button: an album field's, or a song column's (fills every song). */
const mbButton = (field, label, column = false) =>
  `<button class="tags-mb" type="button" data-mb="${field}"${column ? ' data-column="1"' : ""} title="Fill from MusicBrainz"
    aria-label="Fill ${esc(label)}${column ? " of every song" : ""} from MusicBrainz">MB</button>`;
const COVER_MAX = 20 * 1024 * 1024;

async function albumPage(el, id, pick, dialog, guard) {
  const [a, genres] = await Promise.all([api.tagAlbum(id), api.tagGenres().catch(() => [])]);
  let failed = [];
  let staged = null; // a picked cover waiting for Save: { cover, image } from the server
  const coverHtml = (album) => {
    const src = staged?.image || (album.cover ? `api/albums/${id}/cover?size=320&v=${album.cover}` : "");
    return src ? `<img src="${esc(src)}" alt="Cover of ${esc(album.album)}">` : `<span>No cover</span>`;
  };
  const showCover = () => {
    const box = el.querySelector(".tags-cover");
    box.innerHTML = coverHtml(a);
    box.classList.toggle("changed", !!staged);
  };
  const input = (field, value, label, song = null) => `<input class="tags-input${NUMBERS.has(field) ? " tags-num" : ""}" data-field="${field}"${song ? ` data-song="${song}"` : ""}
      value="${esc(value ?? "")}" data-was="${esc(value ?? "")}" aria-label="${esc(label)}" autocomplete="off" spellcheck="false"
      ${NUMBERS.has(field) ? 'inputmode="numeric" maxlength="4"' : 'maxlength="500"'}${field === "genre" ? ' list="tags-genres"' : ""}>`;
  const draw = (album) => {
    el.innerHTML = `
      <div class="page tags-page tags-album">
        ${back(artistHref(album.albumArtist), album.albumArtist)}
        <header class="page-head"><h1 class="page-title">Edit tags</h1></header>
        <datalist id="tags-genres">${genres.map((g) => `<option value="${esc(g)}">`).join("")}</datalist>
        <div class="tags-album-head">
          <div class="tags-cover">${coverHtml(album)}</div>
          <div class="tags-album-main">
            <div class="tags-album-fields">
              ${ALBUM_FIELDS.map(([f, label]) => `<div class="field"><span class="tags-label">${label}${mbButton(f, label)}</span>${input(f, album[f], label)}</div>`).join("")}
            </div>
            <div class="tags-cover-tools">
              <button class="btn btn-small" type="button" data-tags="upload">Upload a picture</button>
              <button class="btn btn-small" type="button" data-tags="musicbrainz">Find on MusicBrainz</button>
              <input class="tags-cover-file" type="file" accept="image/jpeg,image/png,image/webp" hidden>
            </div>
          </div>
        </div>
        <p class="people-note">Album, album artist, year and genre are written into every song on it. A new cover goes into the album’s folder as cover.jpg, and into its songs that have no picture of their own. <b>MB</b> fills a field from MusicBrainz (a column’s fills every song); nothing is written until you save.</p>
        <div class="tags-table-wrap"><table class="tags-table">
          <thead><tr>${SONG_FIELDS.map(([f, label]) => `<th><span class="tags-label">${label}${mbButton(f, SONG_NAMES[f], true)}</span></th>`).join("")}<th></th></tr></thead>
          <tbody>${album.songs.map((s) => `<tr data-song="${s.id}"${s.id === pick ? ' class="picked"' : ""}>
            ${SONG_FIELDS.map(([f, label]) => `<td>${input(f, s[f], `${label}: ${s.title}`, s.id)}</td>`).join("")}
            <td class="tags-format">${esc(s.format)}</td></tr>`).join("")}</tbody>
        </table></div>
        <div class="tags-job" hidden></div>
        ${failed.length ? failedHtml(failed) : ""}
        <div class="tags-actions">
          <button class="btn" type="button" data-tags="cancel">Cancel</button>
          <button class="btn btn-primary tags-save" type="button" disabled>Save</button>
        </div>
      </div>`;
    el.querySelector("tr.picked")?.scrollIntoView({ block: "center" });
    count();
  };
  const changedInputs = () => [...el.querySelectorAll(".tags-input")].filter((i) => i.value.trim() !== i.dataset.was);
  const count = () => {
    const changed = changedInputs();
    el.querySelectorAll(".tags-input").forEach((i) => i.classList.toggle("changed", changed.includes(i)));
    const albumWide = changed.some((i) => !i.dataset.song);
    const songs = albumWide ? el.querySelectorAll("tr[data-song]").length : new Set(changed.map((i) => i.dataset.song)).size;
    const save = el.querySelector(".tags-save");
    save.disabled = !changed.length && !staged;
    save.textContent = staged ? (changed.length ? `Save cover and ${plural(songs, "song")}` : "Save cover")
      : changed.length ? `Save ${plural(songs, "song")}` : "Save";
    guard(changed.length || staged ? () => dialog({ title: "Leave without saving?", text: "The changes on this album aren’t saved.", confirm: "Leave", danger: true }) : null);
  };
  const body = () => {
    const out = { album: {}, songs: {} };
    for (const i of changedInputs()) {
      const v = i.value.trim();
      if (i.dataset.song) (out.songs[i.dataset.song] ??= {})[i.dataset.field] = v;
      else out.album[i.dataset.field] = v;
    }
    if (staged) out.cover = staged.cover;
    return out;
  };
  // MusicBrainz's details for this album, once its release is settled (the first button press).
  let mb = null;
  const fill = async (button) => {
    const field = button.dataset.mb;
    const column = button.dataset.column === "1";
    if (!mb) {
      button.disabled = true;
      try {
        let r = await api.tagMusicBrainz(id);
        if (r.choices) r = await pickRelease(a.album, r.choices, (release) => api.tagMusicBrainz(id, release));
        if (!r) return;
        mb = r;
      } catch (err) {
        toast(err.message || "Couldn’t reach MusicBrainz");
        return;
      } finally { button.disabled = false; }
    }
    const set = (i, v) => { if (v !== null && v !== undefined && v !== "") i.value = String(v); };
    if (!column) {
      const v = mb.album[field];
      if (v === null || v === undefined || v === "") { toast(`MusicBrainz has no ${field === "albumArtist" ? "album artist" : field} for this album`); return; }
      set(el.querySelector(`.tags-input[data-field="${field}"]:not([data-song])`), v);
    } else {
      const inputs = [...el.querySelectorAll(`.tags-input[data-field="${field}"][data-song]`)];
      let filled = 0;
      for (const i of inputs) {
        const v = mb.songs[i.dataset.song]?.[field];
        if (v !== null && v !== undefined && v !== "") { set(i, v); filled++; }
      }
      if (!filled) toast(field === "discNo" ? "This release has one disc" : `MusicBrainz has no ${SONG_NAMES[field].toLowerCase()} for these songs`);
      else if (filled < inputs.length) toast(`Filled ${filled} of ${plural(inputs.length, "song")}: the rest aren’t on ${mb.release.title}`);
    }
    count();
  };
  const off = new AbortController(); // the page's box is shared by every page: these go when it's left
  const useCover = (picked) => { staged = picked; showCover(); count(); };
  el.addEventListener("input", (e) => { if (e.target.matches(".tags-input")) count(); }, { signal: off.signal });
  el.addEventListener("change", async (e) => {
    if (!e.target.matches(".tags-cover-file")) return;
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > COVER_MAX) { toast("That picture is too big (20 MB at most)"); return; }
    try {
      useCover(await api.tagStageCover(file));
    } catch (err) { toast(err.message || "Couldn’t use that picture"); }
  }, { signal: off.signal });
  el.addEventListener("click", async (e) => {
    if (e.target.closest("[data-tags=cancel]")) { staged = null; draw(a); return; }
    const mbPress = e.target.closest("[data-mb]");
    if (mbPress) { fill(mbPress); return; }
    if (e.target.closest("[data-tags=upload]")) { el.querySelector(".tags-cover-file").click(); return; }
    if (e.target.closest("[data-tags=musicbrainz]")) {
      pickCover(id, a.album, { onPick: async ({ mbid }) => useCover(await api.tagStageCoverMbid(mbid)) });
      return;
    }
    const save = e.target.closest(".tags-save");
    if (!save) return;
    const bad = changedInputs().find((i) => NUMBERS.has(i.dataset.field) && i.value.trim() && !/^\d{1,4}$/.test(i.value.trim()));
    if (bad) { toast(`${bad.getAttribute("aria-label")} must be a number`); bad.focus(); return; }
    if (changedInputs().some((i) => i.dataset.field === "title" && !i.value.trim())) { toast("A song needs a title"); return; }
    save.disabled = true;
    let state;
    try {
      state = await runJob(api.tagSaveAlbum(id, body()), el.querySelector(".tags-job"));
    } catch (err) {
      toast(err.message || "Couldn’t save");
      count();
      return;
    }
    invalidate();
    failed = state.failed;
    staged = null;
    guard(null);
    Object.assign(a, await api.tagAlbum(id));
    draw(a);
    toast(failed.length ? `Saved, but ${plural(failed.length, "file")} couldn’t be written` : "Saved");
  }, { signal: off.signal });
  draw(a);
  return () => { off.abort(); guard(null); };
}

function failedHtml(failed) {
  return `<div class="tags-failed" role="alert"><h3 class="row-title-plain">Couldn’t write ${plural(failed.length, "file")}</h3>
    <ul>${failed.map((f) => `<li><strong>${esc(f.title || f.path)}</strong> ${esc(f.reason)}<span class="health-path">${esc(f.path)}</span></li>`).join("")}</ul></div>`;
}

/** Start a job (the request), show how it goes in `box`, and resolve with how it ended. */
async function runJob(started, box) {
  let state = await started;
  box.hidden = false;
  const show = () => {
    box.innerHTML = state.running
      ? `<p class="people-note">Writing ${state.done} of ${plural(state.total, "file")}…</p><progress max="${state.total || 1}" value="${state.done}"></progress>`
      : state.failed.length ? failedHtml(state.failed) : "";
  };
  show();
  while (state.running) {
    await new Promise((r) => setTimeout(r, POLL_MS));
    state = await api.tagJob();
    show();
  }
  if (!state.failed.length) box.hidden = true;
  return state;
}
