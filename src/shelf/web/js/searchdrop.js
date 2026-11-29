// The top bar's search box drops a list down as you type: searches it could mean, then the
// songs, artists, albums, playlists and people that match, to open (or play) straight away.
// Up and down move through it, Enter opens the highlighted one or the full results. With
// nothing typed it shows what you picked from search lately.
//
// On the Search page the page itself shows the results, so the list stays out of the way there.

import { api } from "./api.js";
import { caseHtml, esc, playlistCover, store, toast } from "./util.js";
import { personDisc, RECENT_KEY, recentItem, rememberSearch, savedItem, searchItem, topResult } from "./views.js";

const QUERIES_KEY = "searchQueries"; // words searched for with Enter, newest first
const fold = (s) => (s || "").toLocaleLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").trim();

export function rememberQuery(q) {
  q = q.trim();
  if (!q) return;
  const list = store.get(QUERIES_KEY, []).filter((x) => fold(x) !== fold(q));
  store.set(QUERIES_KEY, [q, ...list].slice(0, 30));
}

/** Small art for a row of the list. */
function art(it) {
  switch (it.kind) {
    case "artist": return caseHtml({ id: it.coverAlbumId, cover: it.cover, title: it.title }, { size: 160, cls: "case-sm case-round" });
    case "person": return personDisc(it.title);
    case "playlist": return playlistCover({ covers: it.covers }, { size: 96 });
    case "track": return caseHtml(it.track, { size: 160, cls: "case-sm" });
    case "album": return caseHtml({ id: it.id, cover: it.cover, title: it.title, color: it.color }, { size: 160, cls: "case-sm" });
    case "podcast": return caseHtml({ id: it.albumId, cover: it.cover, title: it.title }, { size: 160, cls: "case-sm" });
  }
  return "";
}

const KIND_ICON = { track: "i-note", album: "i-albums", artist: "i-artists", playlist: "i-playlist", person: "i-people", podcast: "i-podcast" };

/** Searches the words could mean: what you searched before that starts the same way, then
 * names on the shelf that start with them (or have a word that does). The words themselves first. */
function suggestions(q, r) {
  const want = fold(q);
  const starts = (name) => { const n = fold(name); return n.startsWith(want) || n.split(/[\s\-–(/&,.]+/).some((w) => w.startsWith(want)); };
  const names = [
    ...store.get(QUERIES_KEY, []),
    ...(r ? [...r.artists.map((a) => a.name), ...r.tracks.map((t) => t.title), ...r.albums.map((a) => a.title), ...(r.playlists ?? []).map((p) => p.name)] : []),
  ];
  const out = [q.trim().toLocaleLowerCase()];
  const seen = new Set([fold(q)]);
  for (const n of names) {
    const k = fold(n);
    if (seen.has(k) || !starts(n) || k.length > 60) continue;
    seen.add(k);
    out.push(n.toLocaleLowerCase());
    if (out.length === 4) break;
  }
  return out;
}

/** The things to open: the top result, then a few of each kind. */
function picks(r, q) {
  const out = [];
  const seen = new Set();
  const add = (it) => { if (it && !seen.has(`${it.kind}:${it.id ?? it.title}`)) { seen.add(`${it.kind}:${it.id ?? it.title}`); out.push(it); } };
  add(topResult(r, q));
  r.tracks.slice(0, 3).forEach((t) => add(searchItem("track", t)));
  r.artists.slice(0, 2).forEach((a) => add(searchItem("artist", a)));
  r.albums.slice(0, 2).forEach((a) => add(searchItem("album", a)));
  (r.playlists ?? []).slice(0, 2).forEach((p) => add(searchItem("playlist", p)));
  (r.people ?? []).slice(0, 1).forEach((p) => add(searchItem("person", p)));
  (r.podcasts ?? []).slice(0, 1).forEach((p) => add(searchItem("podcast", p)));
  return out.slice(0, 8);
}

/** `input` is the top bar's box; `onSearchPage()` says whether the Search page is showing;
 * `go(q)` opens the full results. Returns { close }. */
export function mountSearchDrop(input, player, { onSearchPage, go }) {
  const wrap = input.closest(".top-search");
  const panel = document.createElement("div");
  panel.className = "search-drop";
  panel.id = "search-drop";
  panel.setAttribute("role", "listbox");
  panel.setAttribute("aria-label", "Search suggestions");
  panel.hidden = true;
  wrap.append(panel);
  input.setAttribute("aria-controls", panel.id);
  input.setAttribute("aria-autocomplete", "list");

  const clear = document.createElement("button");
  clear.type = "button";
  clear.className = "icon-btn top-search-clear";
  clear.setAttribute("aria-label", "Clear search");
  clear.title = "Clear";
  clear.innerHTML = `<svg><use href="#i-close"/></svg>`;
  clear.hidden = true;
  input.after(clear);

  let rows = []; // what each row does, in order: { type: "query", q } | { type: "item", it }
  let active = -1;
  let asked = 0; // the newest search sent, so an older answer doesn't overwrite it
  let timer = 0;
  let last = null; // { q, r }

  const open = () => { panel.hidden = false; input.setAttribute("aria-expanded", "true"); wrap.classList.add("dropped"); };
  const close = () => {
    panel.hidden = true;
    active = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    wrap.classList.remove("dropped");
  };

  const hint = `<div class="sd-hint" aria-hidden="true"><kbd>↑</kbd><kbd>↓</kbd> Navigate<span></span><kbd>Enter</kbd> Search</div>`;
  const queryRow = (q, i, icon = "i-search") => `
    <div class="sd-row sd-query" role="option" id="sd-${i}" data-row="${i}">
      <span class="sd-icon"><svg><use href="#${icon}"/></svg></span><span class="sd-text">${esc(q)}</span>
    </div>`;
  const itemRow = (it, i) => `
    <div class="sd-row sd-item${it.kind === "artist" || it.kind === "person" ? " round" : ""}" role="option" id="sd-${i}" data-row="${i}">
      <span class="sd-art">${art(it)}</span>
      <span class="sd-text"><b>${esc(it.title)}</b><small><svg aria-hidden="true"><use href="#${KIND_ICON[it.kind] ?? "i-note"}"/></svg>${esc(it.sub)}</small></span>
      ${it.kind === "track" ? `<button class="icon-btn sd-add" type="button" data-add="${i}" aria-label="Add ${esc(it.title)} to the queue" title="Add to queue"><svg><use href="#i-plus"/></svg></button>` : ""}
    </div>`;

  function drawEmpty() {
    const recent = store.get(RECENT_KEY, []).map(recentItem).filter(Boolean).slice(0, 6);
    const queries = store.get(QUERIES_KEY, []).slice(0, 4);
    rows = [...queries.map((q) => ({ type: "query", q })), ...recent.map((it) => ({ type: "item", it }))];
    if (!rows.length) { close(); return; }
    let i = 0;
    panel.innerHTML = `${hint}<div class="sd-label">Recent searches</div>
      ${queries.map((q) => queryRow(q, i++, "i-clock")).join("")}
      ${recent.map((it) => itemRow(it, i++)).join("")}`;
    active = -1;
    open();
  }

  function draw(q, r) {
    const sugg = suggestions(q, r);
    const items = r ? picks(r, q) : [];
    rows = [...sugg.map((s) => ({ type: "query", q: s })), ...items.map((it) => ({ type: "item", it }))];
    let i = 0;
    panel.innerHTML = `${hint}
      ${sugg.map((s) => queryRow(s, i++)).join("")}
      ${items.map((it) => itemRow(it, i++)).join("")}
      ${r && !items.length ? `<div class="sd-none">Nothing on your shelf matches “${esc(q)}”</div>` : ""}`;
    active = -1;
    open();
  }

  function highlight(i) {
    active = i;
    panel.querySelectorAll(".sd-row").forEach((el) => el.classList.toggle("active", Number(el.dataset.row) === i));
    const el = panel.querySelector(`#sd-${i}`);
    if (el) { input.setAttribute("aria-activedescendant", el.id); el.scrollIntoView({ block: "nearest" }); }
    else input.removeAttribute("aria-activedescendant");
  }

  function choose(i) {
    const row = rows[i];
    if (!row) return;
    if (row.type === "query") {
      input.value = row.q;
      close();
      rememberQuery(row.q);
      go(row.q);
      return;
    }
    const it = row.it;
    rememberSearch(savedItem(it));
    if (input.value.trim()) rememberQuery(input.value);
    close();
    input.blur();
    if (it.kind === "track") {
      const q = input.value.trim();
      player.playList([it.track], 0, { context: { label: q ? `Search: ${q}` : it.title, href: q ? `#/search?q=${encodeURIComponent(q)}` : "#/search", single: true }, autoplay: true });
    } else {
      location.hash = it.href;
    }
  }

  async function lookUp(q) {
    const n = ++asked;
    const r = await api.search(q).catch(() => null);
    if (n !== asked || input.value.trim() !== q || onSearchPage() || document.activeElement !== input) return;
    last = { q, r };
    draw(q, r);
  }

  function update() {
    const q = input.value.trim();
    clear.hidden = !input.value;
    clearTimeout(timer);
    if (onSearchPage()) { close(); return; }
    if (!q) { asked++; drawEmpty(); return; }
    // the typed words show at once; what they find follows a moment later
    draw(q, last && fold(last.q) === fold(q) ? last.r : null);
    timer = setTimeout(() => lookUp(q), 140);
  }

  input.addEventListener("input", update);
  input.addEventListener("focus", () => { if (!onSearchPage()) update(); });
  input.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== input) close(); }, 120));
  input.addEventListener("keydown", (e) => {
    if (panel.hidden) {
      if (e.key === "Enter" && input.value.trim()) { rememberQuery(input.value); go(input.value.trim()); }
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const n = rows.length;
      if (!n) return;
      highlight(e.key === "ArrowDown" ? (active + 1) % n : active <= 0 ? n - 1 : active - 1);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (active >= 0) choose(active);
      else if (input.value.trim()) { const q = input.value.trim(); rememberQuery(q); close(); go(q); }
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
    }
  });
  // Keep the box focused while clicking in the list.
  panel.addEventListener("mousedown", (e) => e.preventDefault());
  panel.addEventListener("mousemove", (e) => {
    const row = e.target.closest("[data-row]");
    if (row && Number(row.dataset.row) !== active) highlight(Number(row.dataset.row));
  });
  panel.addEventListener("click", (e) => {
    const add = e.target.closest("[data-add]");
    if (add) {
      const it = rows[Number(add.dataset.add)]?.it;
      if (it?.track) { player.addToQueue([it.track]); toast(`Added ${it.title} to the queue`); }
      return;
    }
    const row = e.target.closest("[data-row]");
    if (row) choose(Number(row.dataset.row));
  });
  clear.addEventListener("mousedown", (e) => e.preventDefault());
  clear.addEventListener("click", () => {
    input.value = "";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
  });
  document.addEventListener("pointerdown", (e) => { if (!wrap.contains(e.target)) close(); });
  window.addEventListener("hashchange", () => { close(); clear.hidden = !input.value; });

  return { close, sync: () => { clear.hidden = !input.value; } };
}
