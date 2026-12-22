// Each view renders into <main id="view"> and registers the track list it shows, so a
// click on any row can start playback from that list.

import { api } from "./api.js";
import { offline } from "./offline.js";
import { currentServer } from "./server.js";
import { detectDevice } from "./connect.js";
import { likeButton, likes } from "./likes.js";
import { gripHtml } from "./queuedrag.js";
import { episodeRow, previewShow, wireEpisodes } from "./podcasts.js";
import { group, shell, wire } from "./settingsnav.js";
import { mountGenreSettings } from "./genres.js";
import { applyPluginTheme, mountMyPlugins, pluginClick, pluginSection } from "./plugins.js";
import { STYLE_LABEL, describe as describeTransition, isCustom, normalize as normalizeTransition } from "./transitions.js";
import { EQ_BANDS, EQ_PRESETS, IS_IOS, QUALITY_LABELS, qualityDetail, settings } from "./settings.js";
import {
  applyAlbumColor, caseHtml, coverUrl, drawTicket, esc, fallbackColor, fmtAdded, fmtLength, fmtListening, fmtTime, keyBadge, playlistCover, plural, quality, store, toast,
} from "./util.js";
import { LIBRARY_TILES, genreHref, sliceLabel, tileColor } from "./tiles.js";

export const ctx = { tracks: [], context: null };
/** What's switched on for this server (set at sign-in). */
export const features = { crowd: false };

export const artistHref = (name) => `#/artist/${encodeURIComponent(name)}`;

/** A credit with each of its artists linked: "Aerosmith & Yungblud" is two links, one to
 *  each artist's page. `names` is the server's split of the credit. */
export function artistLinks(credit, names) {
  const list = names?.length ? names : [credit];
  const link = (n, text = n) => `<a href="${artistHref(n)}">${esc(text)}</a>`;
  if (list.length === 1) return link(list[0], credit || list[0]);
  const low = (credit || "").toLowerCase();
  let pos = 0, out = "";
  for (const n of list) {
    const i = low.indexOf(n.toLowerCase(), pos);
    if (i < 0) return list.map((x) => link(x)).join(", ");
    out += esc(credit.slice(pos, i)) + link(n, credit.slice(i, i + n.length));
    pos = i + n.length;
  }
  return out + esc(credit.slice(pos));
}

/** A song's artists, each a link to their page (an episode's show isn't an artist). */
export const songArtists = (t) => (t.kind === "episode" || !t.artist ? esc(t.artist || "") : artistLinks(t.artist, t.artists));

/** "Go to <artist>" menu items, one per artist of a credit. */
export const artistItems = (names) => names.map((n) => (
  { label: `Go to ${n}`, icon: "i-artists", run: () => { location.hash = artistHref(n); } }));

function setTracks(tracks, context) {
  ctx.tracks = tracks;
  ctx.context = context;
}

export function albumCard(a, { showArtist = true, sub: given } = {}) {
  const sub = given ? esc(given) : showArtist
    ? `${artistLinks(a.artist, a.artists)}${a.year ? `, ${a.year}` : ""}`
    : `${a.year ?? ""}${a.year ? ", " : ""}${plural(a.trackCount, "song")}`;
  return `
    <div class="album-card" data-album="${a.id}" data-artist="${esc(a.artist)}" data-artists="${esc(JSON.stringify(a.artists ?? [a.artist]))}">
      <div class="card-art">
        <a href="#/album/${a.id}" aria-label="${esc(a.title)} by ${esc(a.artist)}">${caseHtml(a)}</a>
        <button class="card-play" type="button" data-action="play-album" data-id="${a.id}" aria-label="Play ${esc(a.title)}">
          <svg><use href="#i-play"/></svg>
        </button>
      </div>
      <div class="card-title"><a href="#/album/${a.id}">${esc(a.title)}</a></div>
      <div class="card-sub">${sub}</div>
    </div>`;
}

function trackRow(t, i, { withArt = false } = {}) {
  const sub = withArt
    ? `${songArtists(t)}, ${esc(t.album)}`
    : t.artist && t.albumArtist && t.artist.toLowerCase() !== t.albumArtist.toLowerCase() ? songArtists(t) : "";
  return `
    <div class="track-row${withArt ? " with-art" : ""}" tabindex="0" data-index="${i}" data-track="${t.id}">
      ${withArt ? caseHtml(t, { size: 160, cls: "case-sm" }) : `<span class="num">${t.trackNo ?? i + 1}</span>`}
      <span class="t-main"><span class="t-title">${esc(t.title)}</span>${sub ? `<span class="t-sub">${sub}</span>` : ""}</span>
      <span class="row-actions">
        ${likeButton(t)}
        <button class="icon-btn desk" type="button" data-action="play-next" data-index="${i}" aria-label="Play next" title="Play next"><svg><use href="#i-next-up"/></svg></button>
        <button class="icon-btn desk" type="button" data-action="add-queue" data-index="${i}" aria-label="Add to queue" title="Add to queue"><svg><use href="#i-plus"/></svg></button>
        <button class="icon-btn" type="button" data-action="menu-track" data-index="${i}" aria-label="More options for ${esc(t.title)}" aria-haspopup="menu"><svg><use href="#i-more"/></svg></button>
      </span>
      <span class="dur">${fmtTime(t.duration)}</span>
    </div>`;
}

function rowShelf(title, albums, { href, showArtist = true, row } = {}) {
  if (!albums.length) return "";
  return `
    <section class="row-section"${row ? ` data-row="${esc(row)}"` : ""}>
      <div class="row-head">
        <h2 class="section-title">${esc(title)}</h2>
        ${href ? `<a class="see-all" href="${href}">See all</a>` : ""}
      </div>
      <div class="row-shelf">${albums.map((a) => albumCard(a, { showArtist })).join("")}</div>
    </section>`;
}

/** "today", "yesterday", "3 days ago", else the date: when something last happened (the artist page). */
function ago(ts) {
  const days = Math.floor((Date.now() / 1000 - ts) / 86400);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  return new Date(ts * 1000).toLocaleDateString(undefined, { month: "long", day: "numeric" });
}

// ---------- home ----------

export async function homeView(el, player) {
  const stale = drawTicket();
  // Home doesn't wait for the mixes: when they're being made it draws without them, and
  // "Made for you" fills in when they come (they took 37 s on the owner's server).
  let made = null;
  const madeP = api.mixes().catch(() => []).then((m) => (made = m));
  const [home, rel] = await Promise.all([api.home(), api.releases().catch(() => null)]);
  if (stale()) return; // another page opened while this one loaded
  const yearAgo = new Date(Date.now() - 365 * 86400_000).toISOString().slice(0, 10);
  const fresh = (rel?.releases ?? []).filter((r) => r.date >= yearAgo);
  setTracks([], null);
  if (!home.added.length) {
    el.innerHTML = `<div class="page"><header class="page-head"><h1 class="page-title">Home</h1></header>${emptyLibrary()}</div>`;
    return;
  }
  const cur = player.current?.kind === "episode" ? null : player.current;
  const onShelf = home.shelf?.length >= 3;
  const week = home.week.plays
    ? `${plural(home.week.plays, "song")}, ${fmtListening(home.week.seconds)} of listening this week`
    : "Nothing played this week yet";
  // The rows in the order the server picked from your taste and what you use (home.py).
  const rows = (home.rows ?? []).map((r) => {
    if (r.key === "mixes") return `<section class="row-section" data-row="mixes">
        <div class="row-head"><h2 class="section-title">Made for you</h2></div>
        <div class="row-shelf" data-made>${made ? made.map(mixCard).join("") : mixWaiting()}</div>
      </section>`;
    if (r.key === "releases") return fresh.length ? `<section class="row-section" data-row="releases">
        <div class="row-head"><h2 class="section-title">New from your artists</h2><a class="see-all" href="#/releases">See all</a></div>
        <div class="row-shelf">${fresh.map((r) => releaseCard(r)).join("")}</div>
      </section>` : "";
    if (r.key === "podcasts") return `<section class="row-section" data-row="podcasts">
        <div class="row-head"><h2 class="section-title">${esc(r.title)}</h2><a class="see-all" href="#/podcasts">See all</a></div>
        <div class="row-shelf">${r.episodes.map((e, i) => `
          <div class="album-card ep-card">
            <div class="card-art"><button type="button" class="ep-card-play" data-home-ep="${i}" aria-label="Play ${esc(e.title)}">${caseHtml(e)}<span class="card-play" aria-hidden="true"><svg><use href="#i-play"/></svg></span></button></div>
            <div class="card-title"><button type="button" class="link-btn" data-home-ep="${i}">${esc(e.title)}</button></div>
            <div class="card-sub"><a href="#/podcast/${e.podcastId}">${esc(e.album)}</a>${e.position > 0 && e.duration ? ` · ${esc(fmtLength(Math.max(60, e.duration - e.position)))} left` : ""}</div>
          </div>`).join("")}</div>
      </section>`;
    if (r.kind === "plugin") return pluginSection(r, r.key);
    if (r.kind === "played") return playedHtml(r);
    if (onShelf && (r.key === "recent" || r.key === "top")) return ""; // they're on the shelf
    const albums = r.albums;
    const href = r.key === "added" ? "#/albums?sort=added" : undefined;
    return rowShelf(r.title, albums, { href, row: r.key });
  }).join("");

  el.innerHTML = `
    <div class="page">
      <header class="page-head">
        <div><h1 class="page-title">Home</h1><p class="page-sub not-console"><a class="home-stats" href="#/stats" title="Your listening">${week}</a></p></div>
      </header>
      ${radioHtml(home.stations, cur, player.playing, player.context?.href)}
      ${onShelf ? shelfHtml(home.shelf) : ""}
      ${rows}
    </div>`;
  // Opening something from a row teaches Home to put that row higher (in a private session too: it's only your own Home).
  el.querySelector(".page").addEventListener("click", (e) => {
    if (e.target.closest("[data-plugin-at]")) { pluginClick(e, (at) => home.rows.find((r) => r.key === at), player); return; }
    const row = e.target.closest("[data-row]");
    if (row && e.target.closest("a, button")) api.homeUsed(row.dataset.row).catch(() => {});
    const ep = e.target.closest("[data-home-ep]");
    if (ep) {
      const t = home.rows.find((r) => r.key === "podcasts").episodes[Number(ep.dataset.homeEp)];
      player.playList([t], 0, { context: { label: t.album, href: `#/podcast/${t.podcastId}` } });
    }
  });
  wireDial(el, player, home.stations);
  if (!made) madeP.then((m) => {
    const shelf = el.querySelector("[data-made]");
    if (!stale() && shelf) shelf.innerHTML = m.map(mixCard).join("");
  });
}

// ---------- Home B2 (docs/superpowers/specs/2026-12-21-home-b2-design.md) ----------

const WHY = { crowd: "Listeners pair them", sound: "Sounds alike", era: "Same era", genre: "Same genre", together: "Played together here" };

/** Shelf Radio: a dial of the songs you played last; one press plays that song's radio. Something
 * loaded already? The dial is tuned to it and the knob plays or pauses it (the old hero's job). */
// ---------- Shelf Radio's dial (docs/superpowers/specs/2026-12-21-radio-dial-design.md) ----------
// A band switch (Genres, Decades) over a dial that turns: drag it, scroll it sideways, use the arrow
// keys or tap a station. Resting on a station for a moment plays it; passing one plays nothing.

const DIAL_KEY = "shelf.radioDial"; // { band, genres: station key, decades: station key } on this device
const DIAL_REST = 550;
const dialStep = () => (innerWidth < 700 ? 124 : 160);

/** The bands with a station besides Your station (or Your station alone, when that's all there is). */
function dialBands(stations) {
  const out = {};
  for (const b of ["genres", "decades"]) if ((stations?.[b] ?? []).some((s) => s.key !== "you")) out[b] = stations[b];
  if (!Object.keys(out).length && stations?.genres?.length) out.genres = stations.genres;
  return out;
}

function dialSaved() {
  try { return JSON.parse(localStorage.getItem(DIAL_KEY)) || {}; } catch { return {}; }
}

/** Where the dial stands: the remembered band and station, else the first band's first stop. */
function dialPlace(bands) {
  const names = Object.keys(bands), saved = dialSaved();
  const band = names.includes(saved.band) ? saved.band : names[0];
  const where = Object.fromEntries(names.map((b) => [b, Math.max(0, bands[b].findIndex((s) => s.key === saved[b]))]));
  return { names, band, where };
}

function stationRadio(s) {
  return s.key === "you" ? ["track", s.track] : s.genre ? ["genre", s.genre] : ["decade", s.decade];
}

function stationHref(s) {
  const [kind, value] = stationRadio(s);
  return `#/radio/${kind}/${encodeURIComponent(value)}`;
}

function stationTitle(s, live, playing) {
  const name = s.key === "you" ? "your station" : s.name;
  return `${live && !playing ? "Paused on" : "Tuned to"} ${name}`;
}

function stationLine(s) {
  if (s.key === "you") return features.crowd
    ? "Picks up from what you played last, steered by what you play and what other listeners pair together."
    : "Picks up from what you played last, steered by what you play.";
  const who = s.artists?.length ? `: ${s.artists.join(", ")},` : "";
  return `${s.name} from your shelf${who} and ${features.crowd ? "what other listeners play with them" : "what sits well beside them"}.`;
}

function radioHtml(stations, cur, playing, playingHref) {
  const bands = dialBands(stations);
  const { names, band, where } = dialPlace(bands);
  if (!names.length) return `
    <section class="home-radio" data-row="radio" aria-label="Shelf Radio">
      <div class="radio-top">
        <div class="radio-text"><p class="radio-kind">Shelf Radio</p><h2 class="radio-title">Your whole shelf</h2>
          <p class="radio-line">Plays your whole shelf, one song leading to the next.</p></div>
        <button class="radio-knob" type="button" data-action="shuffle-all" aria-label="Shuffle everything"><svg><use href="#i-play"/></svg></button>
      </div>
    </section>`;
  const s = bands[band][where[band]];
  const live = playingHref === stationHref(s);
  return `
    <section class="home-radio" data-row="radio" aria-label="Shelf Radio">
      <div class="radio-top">
        <div class="radio-text">
          <p class="radio-kind">Shelf Radio</p>
          <h2 class="radio-title">${esc(stationTitle(s, live, playing))}</h2>
          <p class="radio-line">${esc(stationLine(s))}</p>
          <p class="radio-now">${nowHtml(live, cur)}</p>
        </div>
        ${knobHtml(s, live, playing)}
      </div>
      ${names.length > 1 ? `<div class="radio-bands" role="radiogroup" aria-label="Band">${names.map((b) => `
        <button type="button" role="radio" data-band="${b}" aria-checked="${b === band}">${b === "genres" ? "Genres" : "Decades"}</button>`).join("")}
      </div>` : ""}
      <div class="radio-dial" data-dial tabindex="0" role="slider" aria-label="Tuning dial" aria-valuetext="${esc(s.name)}">
        <div class="dial-track"></div><div class="dial-needle" aria-hidden="true"></div>
      </div>
    </section>`;
}

function knobHtml(s, live, playing) {
  return live
    ? `<button class="radio-knob" type="button" data-action="toggle" aria-label="${playing ? "Pause" : "Play"}"><svg><use href="#${playing ? "i-pause" : "i-play"}"/></svg></button>`
    : `<button class="radio-knob" type="button" data-dial-play aria-label="Play ${esc(s.name)}"><svg><use href="#i-play"/></svg></button>`;
}

function nowHtml(live, cur) {
  return live && cur ? `Now playing <b>${esc(cur.title)}</b> · ${esc(cur.artist ?? "")}` : "";
}

/** A new song started: Shelf Radio's card follows it in place (main.js), so Home isn't drawn again
 *  and the dial stays where it was turned. */
export function radioTrack(view) {
  view.querySelector("[data-dial]")?.shelfTrack?.();
}

/** Play and pause, on Shelf Radio's card while it plays the tuned station (main.js, on the player's state). */
export function syncRadio(view, playing) {
  const knob = view.querySelector('.home-radio [data-action="toggle"]');
  if (!knob) return;
  knob.setAttribute("aria-label", playing ? "Pause" : "Play");
  knob.innerHTML = `<svg><use href="#${playing ? "i-pause" : "i-play"}"/></svg>`;
  const title = view.querySelector(".radio-title");
  if (title && !title.classList.contains("static"))
    title.textContent = title.textContent.replace(/^(Paused on|Tuned to) /, playing ? "Tuned to " : "Paused on ");
}

function wireDial(el, player, stations) {
  const root = el.querySelector("[data-dial]");
  if (!root) return;
  const bands = dialBands(stations);
  let { band, where } = dialPlace(bands);
  let pos = where[band], timer = 0, wheelT = 0, drag = null, dragged = false;
  const track = root.querySelector(".dial-track"), title = el.querySelector(".radio-title");
  const list = () => bands[band];
  const nearest = () => Math.round(Math.max(0, Math.min(list().length - 1, pos)));

  function draw() {
    const w = dialStep(), st = list();
    track.innerHTML = `<div class="dial-ticks" style="left:${-w * 2}px;width:${(st.length + 3) * w}px;--maj:${w / 2}px;--min:${w / 10}px"></div>`
      + st.map((s, i) => `<button type="button" tabindex="-1" class="dial-station${s.key === "you" ? " home" : ""}" style="left:${i * w}px" data-i="${i}">${esc(s.name)}</button>`).join("");
    el.querySelectorAll("[data-band]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.band === band)));
    move(pos, false, true);
  }

  function move(p, ease = false, quiet = false) {
    const st = list();
    pos = Math.max(-0.4, Math.min(st.length - 0.6, p));
    track.classList.toggle("ease", ease);
    track.style.transform = `translateX(${root.clientWidth / 2 - pos * dialStep()}px)`;
    const n = nearest(), off = Math.abs(pos - n);
    track.querySelectorAll(".dial-station").forEach((e) => e.classList.toggle("on", Number(e.dataset.i) === n && off < 0.2));
    root.setAttribute("aria-valuetext", st[n].name);
    if (quiet) return;
    clearTimeout(timer);
    title.classList.add("static");
    title.textContent = off > 0.2 ? "Between stations" : `Tuning to ${st[n].name}…`;
  }

  function remember() {
    const saved = dialSaved();
    saved.band = band;
    saved[band] = list()[where[band]].key;
    try { localStorage.setItem(DIAL_KEY, JSON.stringify(saved)); } catch { /* private mode: not remembered */ }
  }

  function settle() {
    const n = nearest();
    move(n, true);
    where[band] = n;
    remember();
    timer = setTimeout(() => tune(list()[n]), DIAL_REST);
  }

  async function tune(s, again = false) {
    const href = stationHref(s);
    title.classList.remove("static");
    el.querySelector(".radio-line").textContent = stationLine(s);
    if (!again && player.context?.href === href) { // already on: carry on
      title.textContent = stationTitle(s, true, player.playing);
      return;
    }
    title.textContent = stationTitle(s, false, true);
    const [kind, value] = stationRadio(s);
    const m = await api.radio(kind, value).catch((e) => { toast(e.message); return null; });
    if (m?.tracks?.length && list()[nearest()] === s) player.playList(m.tracks, 0, { context: { label: m.name, href } });
  }

  // Dragging: it only takes hold once it has moved, so a tap on a station still taps it.
  root.addEventListener("pointerdown", (e) => {
    if (e.button) return;
    drag = { x: e.clientX, p: pos, t: performance.now(), v: 0, moved: false, id: e.pointerId };
  });
  root.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x;
    if (!drag.moved) {
      if (Math.abs(dx) < 6) return;
      drag.moved = true;
      root.setPointerCapture(drag.id);
      root.classList.add("grab");
    }
    const now = performance.now(), p = drag.p - dx / dialStep();
    drag.v = (p - pos) / Math.max(1, now - drag.t) * 1000;
    drag.t = now;
    move(p);
  });
  const letGo = () => {
    if (drag?.moved) {
      root.classList.remove("grab");
      move(pos + Math.max(-3, Math.min(3, drag.v * 0.12)));
      settle();
      dragged = true;
      setTimeout(() => { dragged = false; });
    }
    drag = null;
  };
  root.addEventListener("pointerup", letGo);
  root.addEventListener("pointercancel", letGo);
  root.addEventListener("click", (e) => {
    const b = e.target.closest(".dial-station");
    if (b && !dragged) { move(Number(b.dataset.i), true); settle(); }
  });
  // Sideways scrolling or Shift+wheel turns it; a plain wheel scrolls the page as usual.
  root.addEventListener("wheel", (e) => {
    const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.shiftKey ? e.deltaY : 0;
    if (!d) return;
    e.preventDefault();
    move(pos + d / dialStep());
    clearTimeout(wheelT);
    wheelT = setTimeout(settle, 140);
  }, { passive: false });
  root.addEventListener("keydown", (e) => {
    const to = { ArrowLeft: nearest() - 1, ArrowRight: nearest() + 1, Home: 0, End: list().length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    move(Math.max(0, Math.min(list().length - 1, to)), true);
    settle();
  });
  el.querySelectorAll("[data-band]").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.band === band) return;
    band = b.dataset.band;
    pos = where[band];
    draw();
    settle();
  }));
  const card = el.querySelector(".home-radio");
  card.addEventListener("click", (e) => { if (e.target.closest("[data-dial-play]")) tune(list()[nearest()], true); });
  root.shelfTrack = () => {
    const s = list()[where[band]], live = player.context?.href === stationHref(s);
    const cur = player.current?.kind === "episode" ? null : player.current;
    card.querySelector(".radio-knob").outerHTML = knobHtml(s, live, player.playing);
    card.querySelector(".radio-now").innerHTML = nowHtml(live, cur);
    if (!title.classList.contains("static")) title.textContent = stationTitle(s, live, player.playing);
  };
  const sized = new ResizeObserver(() => { if (root.isConnected) move(pos, false, true); else sized.disconnect(); });
  sized.observe(root);
  draw();
}

/** On your shelf: covers standing on a plank, what you play most first. */
function shelfHtml(albums) {
  const item = (a) => `data-album="${a.id}" data-artist="${esc(a.artist)}" data-artists="${esc(JSON.stringify(a.artists ?? [a.artist]))}" data-title="${esc(a.title)}"`;
  return `
    <section class="row-section home-shelf" data-row="shelf">
      <div class="row-head"><h2 class="section-title">On your shelf</h2></div>
      <p class="row-sub">What you keep coming back to</p>
      <div class="shelf-stand">
        ${albums.map((a) => `<a class="shelf-item shelf-face" href="#/album/${a.id}" ${item(a)} aria-label="${esc(a.title)} by ${esc(a.artist)}">${caseHtml(a, { size: 320 })}</a>`).join("")}
      </div>
      <div class="shelf-plank" aria-hidden="true"></div>
    </section>`;
}

/** Because you played …: the best pick you've never played, big, then the rest with their reasons. */
function playedHtml(r) {
  const [f, ...rest] = r.albums;
  if (!f) return "";
  const item = (a) => `data-album="${a.id}" data-artist="${esc(a.artist)}" data-artists="${esc(JSON.stringify(a.artists ?? [a.artist]))}" data-title="${esc(a.title)}"`;
  return `
    <section class="row-section home-played" data-row="${esc(r.key)}">
      <div class="row-head"><h2 class="section-title">${esc(r.title)}</h2></div>
      <div class="played-grid">
        <div class="played-feature shelf-item" ${item(f)}>
          <a class="played-art" href="#/album/${f.id}" aria-label="${esc(f.title)} by ${esc(f.artist)}">${caseHtml(f, { size: 320 })}</a>
          <div class="played-text">
            <p class="played-kind">${f.why === "crowd" ? "Listeners’ first pick" : "Top pick"}</p>
            <h3 class="played-title"><a href="#/album/${f.id}">${esc(f.title)}</a></h3>
            <p class="played-sub">${artistLinks(f.artist, f.artists)} · ${f.played ? "you’ve played it before" : "on your shelf, never played"}</p>
            <button class="btn btn-primary" type="button" data-action="play-album" data-id="${f.id}"><svg><use href="#i-play"/></svg>Play</button>
          </div>
        </div>
        <ol class="played-list">
          ${rest.slice(0, 5).map((a) => `
            <li class="played-row shelf-item" ${item(a)}>
              <a class="played-thumb" href="#/album/${a.id}" aria-label="${esc(a.title)} by ${esc(a.artist)}">${caseHtml(a, { size: 120 })}</a>
              <div class="played-names"><a href="#/album/${a.id}">${esc(a.title)}</a><span>${esc(a.artist)}</span></div>
              ${WHY[a.why] ? `<span class="played-why">${WHY[a.why]}</span>` : ""}
            </li>`).join("")}
        </ol>
      </div>
    </section>`;
}

// ---------- albums ----------

const SORTS = [
  ["artist", "Artist"],
  ["title", "Title"],
  ["year", "Year"],
  ["added", "Recently added"],
];

export async function albumsView(el, sortParam) {
  const stale = drawTicket();
  if (sortParam && SORTS.some(([k]) => k === sortParam)) store.set("albumSort", sortParam);
  const sort = store.get("albumSort", "artist");
  const albums = await api.albums(sort);
  if (stale()) return; // another page opened while this one loaded
  setTracks([], null);
  if (!albums.length) {
    el.innerHTML = `<div class="page"><header class="page-head"><h1 class="page-title">Albums</h1></header>${emptyLibrary()}</div>`;
    return;
  }
  el.innerHTML = `
    <div class="page">
      <header class="page-head">
        <div>
          <h1 class="page-title">Albums</h1>
          <p class="page-sub">${plural(albums.length, "album")} on the shelf</p>
        </div>
        <div class="head-tools">
          <div class="segmented" role="group" aria-label="Sort albums by">
            ${SORTS.map(([k, label]) => `<button type="button" data-action="sort" data-sort="${k}" aria-pressed="${k === sort}">${label}</button>`).join("")}
          </div>
          <button class="btn" type="button" data-action="shuffle-all"><svg><use href="#i-shuffle"/></svg>Shuffle all</button>
        </div>
      </header>
      <div class="shelf">${albums.map((a) => albumCard(a)).join("")}</div>
    </div>`;
}

function emptyLibrary() {
  return `
    <div class="empty">
      <strong>Your shelf is empty</strong>
      <span class="admin-only not-console">Add the folder where your music is in the
      <a href="#/admin" style="text-decoration:underline">admin dashboard</a>. New rips are picked up automatically every few minutes.</span>
      <span class="not-admin">Ask the person who runs this server to add the music folders.</span>
    </div>`;
}

// ---------- album ----------

export async function albumView(el, id) {
  const stale = drawTicket();
  const a = await api.album(id);
  if (stale()) return; // another page opened while this one loaded
  setTracks(a.tracks, { label: a.title, href: `#/album/${a.id}` });
  const multiDisc = new Set(a.tracks.map((t) => t.discNo ?? 1)).size > 1;
  let lastDisc = null;
  const rows = a.tracks.map((t, i) => {
    let label = "";
    const d = t.discNo ?? 1;
    if (multiDisc && d !== lastDisc) {
      label = `<div class="disc-label">Disc ${d}</div>`;
      lastDisc = d;
    }
    return label + trackRow(t, i);
  }).join("");

  const q = quality(a.tracks);
  const facts = [a.year, plural(a.trackCount, "song"), fmtLength(a.duration)].filter(Boolean).join(", ");

  el.innerHTML = `
    <div class="album-page">
      <section class="album-hero">
        <div class="album-hero-inner">
          <a class="back-link" href="#/albums" data-action="back"><svg><use href="#i-back"/></svg>Back</a>
          ${caseHtml(a, { size: 640, lazy: false, sizes: "(max-width: 760px) 72vw, 280px" })}
          <div>
            <h1 class="album-title${titleFit(a.title)}">${esc(a.title)}</h1>
            <span class="album-artist">${artistLinks(a.artist, a.artists)}</span>
            <p class="album-facts">${esc(facts)}${a.genre ? `<br>${esc(a.genre)}` : ""}</p>
            ${q ? `<p class="album-quality"><span class="badge${q.lossless ? " lossless" : ""}">${esc(q.label)}</span><span>${esc(q.detail)}</span></p>` : ""}
            <div class="album-actions">
              <button class="btn btn-album" type="button" data-action="play-list"><svg><use href="#i-play"/></svg>Play</button>
              <button class="btn squeeze" type="button" data-action="shuffle-list"><svg><use href="#i-shuffle"/></svg><span class="btn-text">Shuffle</span></button>
              <button class="btn squeeze" type="button" data-action="add-all"><svg><use href="#i-plus"/></svg><span class="btn-text">Add to queue</span></button>
              ${downloadButton("album", a.id)}
            </div>
          </div>
        </div>
      </section>
      <div class="plugin-panels"></div>
      <div class="tracklist">
        <div class="track-head" aria-hidden="true"><span>#</span><span>Title</span><span></span><span><svg><use href="#i-clock"/></svg></span></div>
        ${rows}
      </div>
      <div class="album-more" id="album-more"></div>
    </div>`;
  applyAlbumColor(el, a.color);

  // More by this artist (each artist of a shared album), filled in without holding up the page.
  const names = a.artists?.length ? a.artists : [a.artist];
  Promise.all(names.map((n) => api.artistAlbums(n).catch(() => []))).then((lists) => {
    const slot = el.querySelector("#album-more");
    if (!slot || stale()) return; // another album's page has one too
    slot.innerHTML = names.map((n, i) => {
      const more = lists[i].filter((x) => x.id !== a.id);
      return more.length ? rowShelf(`More by ${n}`, more, { href: artistHref(n), showArtist: names.length > 1 }) : "";
    }).join("");
  });
}

// ---------- playlists ----------

function playlistRow(t, i) {
  return `
    <div class="track-row pl-row${t.entryId ? "" : " liked-row"}" tabindex="0" data-index="${i}" data-track="${t.id}"${t.entryId ? ` data-entry="${t.entryId}"` : ""}>
      <span class="num">${i + 1}</span>
      <span class="pl-main">${caseHtml(t, { size: 160, cls: "case-sm", sizes: "40px" })}
        <span class="t-main"><span class="t-title">${esc(t.title)}</span><span class="t-sub">${songArtists(t)}${t.byLine ? `<span class="pl-by"> • ${esc(t.byLine)}</span>` : ""}</span></span></span>
      <span class="pl-bpm">${t.bpm ?? ""}</span>
      <span class="pl-key">${keyBadge(t)}</span>
      <a class="pl-album" href="#/album/${t.albumId}">${esc(t.album)}</a>
      <span class="pl-added">${fmtAdded(t.addedAt)}</span>
      <span class="row-actions">
        ${likeButton(t)}
        <button class="icon-btn" type="button" data-action="menu-track" data-index="${i}" aria-label="More options for ${esc(t.title)}" aria-haspopup="menu"><svg><use href="#i-more"/></svg></button>
      </span>
      <span class="dur">${fmtTime(t.duration)}</span>
    </div>`;
}

/** An imported song the library doesn't have (yet): in its place, never played. */
function missingRow(m, canEdit) {
  const asked = m.request === "open" ? `<a class="pl-miss-req not-console" href="#/requests">Asked for</a>`
    : m.request === "declined" ? "Request declined" : "";
  return `
    <div class="track-row pl-row pl-missing" data-missing="${m.id}" title="Not in the library yet. It fills in when the music arrives.">
      <span class="num" aria-hidden="true">–</span>
      <span class="pl-main"><span class="pl-miss-case" aria-hidden="true"></span>
        <span class="t-main"><span class="t-title">${esc(m.title)}</span><span class="t-sub"><span class="pl-miss-tag">Missing</span>${esc(m.artist || "")}${asked ? ` • ${asked}` : ""}</span></span></span>
      <span class="pl-bpm"></span>
      <span class="pl-key"></span>
      <span class="pl-album">${esc(m.album || "")}</span>
      <span class="pl-added">${fmtAdded(m.addedAt)}</span>
      <span class="row-actions">${canEdit ? `<button class="icon-btn not-console" type="button" data-action="pl-missing-remove" data-missing="${m.id}" data-title="${esc(m.title)}" aria-label="Remove ${esc(m.title)} from this playlist" title="Remove"><svg><use href="#i-close"/></svg></button>` : ""}</span>
      <span class="dur">${m.duration ? fmtTime(m.duration) : ""}</span>
    </div>`;
}

/** Mix: the pill under a song saying how it hands over to the next one. */
function transitionPill(t, nxt, i) {
  const setting = normalizeTransition(t.transition);
  const custom = isCustom(setting);
  return `
    <div class="mix-gap">
      <button class="mix-pill${setting.preset === "auto" && !custom ? "" : " set"}" type="button" data-action="pl-transition" data-index="${i}"
        title="${esc(describeTransition(t, nxt, setting))}. Select to edit."><svg><use href="#${custom ? "i-edit" : "i-mix"}"/></svg>${STYLE_LABEL[setting.preset]}</button>
    </div>`;
}

/** One playlist. `find` keeps the "add songs" search filled in across re-renders. */
export async function playlistView(el, id, { find = "" } = {}) {
  const stale = drawTicket();
  const p = await api.playlist(id);
  if (stale()) return; // another page opened while this one loaded
  const tracks = p.tracks;
  const gaps = p.missingSongs || [];
  const gapsAt = (k) => gaps.filter((m) => m.after === k).map((m) => missingRow(m, p.canEdit)).join("");
  setTracks(tracks, { label: p.name, href: `#/playlist/${p.id}`, mix: p.mix, playlistId: p.id, canEdit: p.canEdit, shared: p.shared });
  const facts = [
    p.mine ? "" : `By ${esc(p.owner.username)}`,
    tracks.length ? `${plural(tracks.length, "song")}, ${fmtLength(p.duration)}` : p.smart ? "No songs fit these rules right now" : "No songs yet",
    gaps.length ? `${gaps.length} missing` : "",
    p.mine && p.shared && p.followers ? plural(p.followers, "follower") : "",
  ].filter(Boolean).join(", ");
  const kind = p.smart ? (p.shared ? "Public smart playlist" : "Smart playlist")
    : p.shared === 2 ? "Collaborative playlist" : p.shared === 1 ? "Public playlist" : "Playlist";
  // On a collaborative playlist, who added each song.
  if (p.shared === 2) for (const t of tracks) t.byLine = t.addedBy ? `Added by ${t.addedBy}` : "";
  el.innerHTML = `
    <div class="album-page playlist-page" data-playlist="${p.id}">
      <section class="album-hero pl-hero">
        <div class="album-hero-inner">
          <a class="back-link" href="#/playlists" data-action="back"><svg><use href="#i-back"/></svg>Back</a>
          ${playlistCover(p, { size: 320, cls: "pl-cover-lg" })}
          <div>
            <p class="hero-kind">${p.shared ? `<svg class="kind-icon"><use href="#${p.shared === 2 ? "i-people" : "i-globe"}"/></svg>` : ""}${kind}</p>
            <h1 class="album-title${titleFit(p.name)}">${p.mine ? `<button class="pl-name not-console" type="button" data-action="pl-edit" title="Edit details">${esc(p.name)}</button><span class="console-only">${esc(p.name)}</span>` : esc(p.name)}</h1>
            ${p.description ? `<p class="pl-desc">${esc(p.description)}</p>` : ""}
            ${p.smart ? `<p class="pl-desc pl-rules">${esc(p.rulesText)}.</p>` : ""}
            <p class="album-facts">${facts}</p>
            <div class="album-actions">
              ${tracks.length ? `
                <button class="btn btn-primary" type="button" data-action="play-list"><svg><use href="#i-play"/></svg>Play</button>
                <button class="btn squeeze" type="button" data-action="shuffle-list"><svg><use href="#i-shuffle"/></svg><span class="btn-text">Shuffle</span></button>` : ""}
              ${p.canEdit ? `<button class="btn squeeze not-console" type="button" data-action="pl-addpanel"><svg><use href="#i-plus"/></svg><span class="btn-text">Add</span></button>` : ""}
              ${p.smart && p.mine ? `<button class="btn squeeze not-console" type="button" data-action="pl-rules" title="Edit the rules that pick the songs"><svg><use href="#i-edit"/></svg><span class="btn-text">Edit rules</span></button>` : ""}
              ${p.mine ? "" : `<button class="btn follow-btn" type="button" data-action="pl-follow" aria-pressed="${p.following}">${p.following ? "Following" : "Follow"}</button>`}
              ${tracks.length ? downloadButton("playlist", p.id) : ""}
              ${tracks.length > 1 && p.mine ? `<button class="btn squeeze mix-toggle" type="button" data-action="pl-mix" aria-pressed="${p.mix}"
                title="${p.mix ? "Mix is on: songs blend into each other like a DJ set" : "Play this playlist as a DJ-style mix"}"><svg><use href="#i-mix"/></svg><span class="btn-text">Mix</span></button>` : ""}
              ${p.mine ? `<button class="icon-btn" type="button" data-action="pl-menu" aria-label="More options for this playlist" aria-haspopup="menu"><svg><use href="#i-more"/></svg></button>` : ""}
            </div>
          </div>
        </div>
      </section>
      <div class="plugin-panels"></div>
      <div class="tracklist pl-tracks${tempoCls(tracks)}" data-playlist="${p.id}">
        ${tracks.length || gaps.length ? `
          <div class="track-head pl-head" aria-hidden="true"><span>#</span><span>Title</span><span class="pl-bpm">BPM</span><span class="pl-key">Key</span><span class="pl-album">Album</span><span class="pl-added">Date added</span><span></span><span><svg><use href="#i-clock"/></svg></span></div>
          ${gapsAt(0)}${tracks.map((t, i) => playlistRow(t, i) + (p.mix && i < tracks.length - 1 ? transitionPill(t, tracks[i + 1], i) : "") + gapsAt(i + 1)).join("")}` : ""}
      </div>
      ${tracks.length && p.canEdit ? `<div class="pl-findmore not-console"><button class="text-btn" type="button" data-action="pl-findmore" aria-expanded="${find ? "true" : "false"}">Find more</button></div>` : ""}
      <section class="pl-find not-console"${(tracks.length && !find) || !p.canEdit ? " hidden" : ""}>
        <h2 class="section-title">Let’s find something for your playlist</h2>
        <label class="search-box">
          <span class="sr-only">Search for songs to add</span>
          <svg><use href="#i-search"/></svg>
          <input id="pl-find" type="search" placeholder="Search for songs" value="${esc(find)}" autocomplete="off">
        </label>
        <div id="pl-find-results"></div>
      </section>
      ${tracks.length && p.canEdit ? `<section class="pl-recs not-console" id="pl-recs" aria-labelledby="pl-recs-title">
        <h2 class="pl-recs-title" id="pl-recs-title">Recommended</h2>
        <p class="page-sub">Based on what’s in this playlist</p>
        <div id="pl-recs-list"><p class="page-sub">Finding songs…</p></div>
        <div class="pl-recs-foot"><button class="text-btn" type="button" data-action="pl-refresh">Refresh</button></div>
      </section>` : ""}
    </div>`;

  // Tint the header with the first album's color, as album pages are.
  if (p.covers[0]) api.album(p.covers[0].albumId).then((a) => { if (el.querySelector(`[data-playlist="${p.id}"]`)) applyAlbumColor(el, a.color); }).catch(() => {});
  const input = el.querySelector("#pl-find");
  const out = el.querySelector("#pl-find-results");
  let timer;
  const run = async () => {
    const q = input.value.trim();
    if (!q) { out.innerHTML = ""; return; }
    const r = await api.search(q);
    if (input.value.trim() !== q) return;
    out.innerHTML = r.tracks.length ? r.tracks.slice(0, 20).map((t) => `
      <div class="track-row with-art pl-add-row" data-track="${t.id}">
        ${caseHtml(t, { size: 160, cls: "case-sm" })}
        <span class="t-main"><span class="t-title">${esc(t.title)}</span><span class="t-sub">${songArtists(t)}, ${esc(t.album)}</span></span>
        <span></span>
        <button class="btn btn-small" type="button" data-action="pl-add" data-track="${t.id}">Add</button>
      </div>`).join("") : `<p class="page-sub">No songs match “${esc(q)}”.</p>`;
  };
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => run().catch(() => {}), 180); });
  if (find) await run();
  if (tracks.length && p.canEdit) await drawRecommendations(el, p.id, recSeed);
  return p;
}

let recSeed = 0;
export const refreshRecommendations = (el, id) => drawRecommendations(el, id, ++recSeed);

async function drawRecommendations(el, id, seed) {
  const slot = el.querySelector("#pl-recs-list");
  if (!slot) return;
  const recs = await api.recommendations(id, seed).catch(() => []);
  if (!el.contains(slot)) return;
  slot.innerHTML = recs.length ? recs.map((t) => `
    <div class="track-row pl-row pl-rec" data-track="${t.id}">
      <span class="num"></span>
      <span class="pl-main">${caseHtml(t, { size: 160, cls: "case-sm", sizes: "40px" })}
        <span class="t-main"><span class="t-title">${esc(t.title)}</span><span class="t-sub">${songArtists(t)}</span></span></span>
      <span class="pl-bpm">${t.bpm ?? ""}</span>
      <span class="pl-key">${keyBadge(t)}</span>
      <a class="pl-album" href="#/album/${t.albumId}">${esc(t.album)}</a>
      <span class="pl-added"></span>
      <span></span>
      <button class="btn btn-small" type="button" data-action="pl-add" data-track="${t.id}" data-suggested="1">Add</button>
    </div>`).join("") : `<p class="page-sub">Everything in your library that fits is already here.</p>`;
}

// ---------- liked songs ----------

export function likedCover(cls = "") {
  return `<span class="pl-cover liked-cover ${cls}"><svg><use href="#i-heart"/></svg></span>`;
}

export async function likedView(el) {
  const stale = drawTicket();
  const tracks = await api.likes();
  if (stale()) return; // another page opened while this one loaded
  setTracks(tracks, { label: "Favourites", href: "#/liked" });
  const secs = tracks.reduce((n, t) => n + (t.duration || 0), 0);
  el.innerHTML = `
    <div class="album-page playlist-page liked-page">
      <section class="album-hero pl-hero">
        <div class="album-hero-inner">
          <a class="back-link" href="#/playlists" data-action="back"><svg><use href="#i-back"/></svg>Back</a>
          ${likedCover("pl-cover-lg")}
          <div>
            <p class="hero-kind">Playlist</p>
            <h1 class="album-title">Favourites</h1>
            <p class="album-facts">${tracks.length ? `${plural(tracks.length, "song")}, ${fmtLength(secs)}` : "No songs yet"}</p>
            ${tracks.length ? `<div class="album-actions">
              <button class="btn btn-primary" type="button" data-action="play-list"><svg><use href="#i-play"/></svg>Play</button>
              <button class="btn squeeze" type="button" data-action="shuffle-list"><svg><use href="#i-shuffle"/></svg><span class="btn-text">Shuffle</span></button>
              ${downloadButton("liked")}
            </div>` : ""}
          </div>
        </div>
      </section>
      <div class="tracklist pl-tracks${tempoCls(tracks)}">
        ${tracks.length ? `
          <div class="track-head pl-head" aria-hidden="true"><span>#</span><span>Title</span><span class="pl-bpm">BPM</span><span class="pl-key">Key</span><span class="pl-album">Album</span><span class="pl-added">Date added</span><span></span><span><svg><use href="#i-clock"/></svg></span></div>
          ${tracks.map(playlistRow).join("")}`
          : `<div class="empty"><strong>Songs you like will appear here</strong>Save songs by tapping the heart next to them.</div>`}
      </div>
    </div>`;
  applyAlbumColor(el, "#4a3ae0");
}

export async function playlistsView(el) {
  const stale = drawTicket();
  const list = await api.playlists();
  if (stale()) return; // another page opened while this one loaded
  setTracks([], null);
  el.innerHTML = `
    <div class="page">
      <nav class="lib-plugins plugin-places" aria-label="Plugins" hidden></nav>
      <header class="page-head">
        <div>
          <h1 class="page-title">Playlists</h1>
          <p class="page-sub">${list.length ? plural(list.length, "playlist") : "Make a playlist to mix songs from any album."}</p>
        </div>
        <div class="head-tools not-console"><button class="btn" type="button" data-action="pl-import"><svg><use href="#i-download"/></svg>Import</button><button class="btn" type="button" data-action="pl-make"><svg><use href="#i-sparkle"/></svg>Make a playlist</button><button class="btn" type="button" data-action="pl-smart-new"><svg><use href="#i-shuffle-smart"/></svg>Smart playlist</button><button class="btn btn-primary" type="button" data-action="pl-new"><svg><use href="#i-plus"/></svg>New playlist</button></div>
      </header>
      ${list.length || likes.count ? `<div class="shelf">
        <a class="pl-card" href="#/liked">
          ${likedCover()}
          <span class="card-title">Favourites</span>
          <span class="card-sub">${plural(likes.count, "song")}</span>
        </a>${list.map((p) => `
        <a class="pl-card" href="#/playlist/${p.id}" data-playlist="${p.id}">
          ${playlistCover(p, { size: 320 })}
          <span class="card-title">${esc(p.name)}</span>
          <span class="card-sub">${plural(p.trackCount, "song")}</span>
        </a>`).join("")}</div>` : ""}
    </div>`;
}

// ---------- artists ----------

export async function artistsView(el) {
  const stale = drawTicket();
  const artists = await api.artists();
  if (stale()) return; // another page opened while this one loaded
  setTracks([], null);
  if (!artists.length) {
    el.innerHTML = `<div class="page"><header class="page-head"><h1 class="page-title">Artists</h1></header>${emptyLibrary()}</div>`;
    return;
  }
  el.innerHTML = `
    <div class="page">
      <header class="page-head">
        <div>
          <h1 class="page-title">Artists</h1>
          <p class="page-sub">${plural(artists.length, "artist")}</p>
        </div>
      </header>
      <div class="artist-list">
        ${artists.map((ar) => `
          <a class="artist-row" href="${artistHref(ar.name)}">
            ${caseHtml({ id: ar.coverAlbumId, cover: ar.cover, title: ar.name }, { size: 160, sizes: "64px" })}
            <span><span class="artist-name">${esc(ar.name)}</span><br>
            <span class="artist-count">${plural(ar.albums, "album")}, ${plural(ar.tracks, "song")}</span></span>
          </a>`).join("")}
      </div>
    </div>`;
}

const KIND_LABEL = { album: "Album", ep: "EP", single: "Single", compilation: "Compilation" };
const DISCOGRAPHY = [
  ["popular", "Popular releases", () => true],
  ["album", "Albums", (a) => a.kind === "album"],
  ["single", "Singles and EPs", (a) => a.kind === "single" || a.kind === "ep"],
  ["compilation", "Compilations", (a) => a.kind === "compilation"],
];
const POPULAR_SHOWN = 5;

function popularRow(t, i) {
  return `
    <div class="track-row pop-row" tabindex="0" data-index="${i}" data-track="${t.id}"${i >= POPULAR_SHOWN ? " data-extra" : ""}>
      <span class="num">${i + 1}</span>
      <span class="pl-main">${caseHtml(t, { size: 160, cls: "case-sm", sizes: "40px" })}
        <span class="t-main"><span class="t-title">${esc(t.title)}</span>${t.albumArtist && t.artist.toLowerCase() !== t.albumArtist.toLowerCase() ? `<span class="t-sub">${songArtists(t)}</span>` : ""}</span></span>
      <span class="pop-plays">${t.plays ? plural(t.plays, "play") : ""}</span>
      <span class="row-actions">
        ${likeButton(t)}
        <button class="icon-btn desk" type="button" data-action="add-queue" data-index="${i}" aria-label="Add to queue" title="Add to queue"><svg><use href="#i-plus"/></svg></button>
        <button class="icon-btn" type="button" data-action="menu-track" data-index="${i}" aria-label="More options for ${esc(t.title)}" aria-haspopup="menu"><svg><use href="#i-more"/></svg></button>
      </span>
      <span class="dur">${fmtTime(t.duration)}</span>
    </div>`;
}

const releaseSub = (a) => [a.year, KIND_LABEL[a.kind] ?? "Album"].filter(Boolean).join(", ");

function drawDiscography(slot, albums, which, all) {
  const [, , keep] = DISCOGRAPHY.find(([k]) => k === which) ?? DISCOGRAPHY[0];
  let list = albums.filter(keep);
  if (which === "popular") list = [...list].sort((a, b) => (b.plays - a.plays) || ((b.year ?? 0) - (a.year ?? 0)));
  slot.className = all ? "shelf" : "row-shelf";
  slot.innerHTML = list.map((a) => albumCard(a, { sub: releaseSub(a) })).join("");
}

/** Videos whose owners only allowed them on YouTube itself (see main.js), noted for 30 days. */
const YT_ONLY_DAYS = 30;
export const youTubeOnlyList = () =>
  store.get("ytOnly", []).filter((x) => Array.isArray(x) && Date.now() - x[1] < YT_ONLY_DAYS * 86_400_000);
export const youTubeOnly = () => new Set(youTubeOnlyList().map(([id]) => id));

export function videoCard(v) {
  const external = youTubeOnly().has(v.videoId);
  const inner = `
    <span class="vthumb"><img src="https://i.ytimg.com/vi/${encodeURIComponent(v.videoId)}/mqdefault.jpg" alt="" loading="lazy">
      <span class="vplay"><svg><use href="#${external ? "i-video" : "i-play"}"/></svg></span></span>
    <span class="card-title">${esc(v.title)}</span>
    <span class="card-sub">${external ? "Plays on YouTube" : v.duration ? fmtTime(v.duration) : esc(v.artist)}</span>`;
  return external
    ? `<a class="vcard" href="https://www.youtube.com/watch?v=${encodeURIComponent(v.videoId)}" target="_blank" rel="noopener" data-video="${esc(v.videoId)}" data-title="${esc(v.title)}">${inner}</a>`
    : `<button class="vcard" type="button" data-action="play-video" data-video="${esc(v.videoId)}" data-title="${esc(v.title)}" data-duration="${v.duration ?? ""}">${inner}</button>`;
}

export async function artistView(el, name) {
  const stale = drawTicket();
  const aboutP = api.artistAbout(name).catch(() => ({ found: false }));
  const data = await api.artist(name);
  // Wait a moment for the photo so the page usually draws once; it fades in if it's slower.
  const early = await Promise.race([aboutP, new Promise((r) => setTimeout(() => r(null), 350))]);
  if (stale()) return; // another page opened while this one loaded
  const { stats, albums, popular } = data;
  const display = data.name;
  setTracks(popular, { label: display, href: artistHref(display) });

  const facts = [plural(stats.albums, albums.length && albums.every((a) => a.kind === "album") ? "album" : "release"),
    plural(stats.songs, "song"), stats.duration ? fmtLength(stats.duration) : null].filter(Boolean).join(", ");
  const listened = stats.plays ? `Their songs have been played ${plural(stats.plays, "time")}` : "Nobody has played their songs yet";
  const chips = DISCOGRAPHY.filter(([k, , keep]) => k === "popular" || albums.some(keep));
  const latest = albums[0];
  const topAlbum = [...albums].sort((a, b) => b.plays - a.plays)[0];

  el.innerHTML = `
    <div class="album-page artist-page">
      <header class="artist-hero" id="artist-hero">
        <div class="artist-hero-photo" aria-hidden="true"></div>
        <div class="artist-hero-text">
          <a class="back-link" href="#/artists" data-action="back"><svg><use href="#i-back"/></svg>Back</a>
          <h1 class="artist-title">${esc(display)}</h1>
          <p class="artist-facts">${esc(facts)}<span class="artist-listened">${esc(listened)}</span></p>
        </div>
      </header>
      <div class="artist-body">
        <div class="plugin-panels"></div>
        <div class="album-actions artist-actions">
          <button class="big-play" type="button" data-action="play-list" aria-label="Play ${esc(display)}" title="Play"${popular.length ? "" : " disabled"}><svg><use href="#i-play"/></svg></button>
          <button class="icon-btn artist-shuffle" type="button" data-action="shuffle-artist" data-artist="${esc(display)}" aria-label="Shuffle ${esc(display)}" title="Shuffle"><svg><use href="#i-shuffle"/></svg></button>
          <button class="btn" type="button" data-action="artist-radio" data-artist="${esc(display)}"><svg><use href="#i-radio"/></svg>Artist radio</button>
          <button class="btn follow-btn" type="button" data-action="follow-artist" data-artist="${esc(display)}" aria-pressed="${!!data.following}" title="Followed artists and their albums make up your library">${data.following ? "Following" : "Follow"}</button>
        </div>

        ${popular.length ? `<section class="artist-section">
          <h2 class="section-title">Popular</h2>
          <div class="pop-list" id="pop-list">${popular.map(popularRow).join("")}</div>
          ${popular.length > POPULAR_SHOWN ? `<button class="see-more" type="button" id="pop-more" aria-expanded="false">See more</button>` : ""}
        </section>` : ""}

        ${albums.length ? `<div class="artist-pair">
          ${topAlbum?.plays ? `<section class="artist-section">
            <h2 class="section-title">Your listening</h2>
            <a class="pair-card" href="#/album/${topAlbum.id}">
              <span class="pair-art round">${caseHtml(topAlbum, { size: 320, sizes: "96px" })}</span>
              <span class="pair-text"><b>${plural(stats.songsPlayed, "song")} played</b>
                <span>Most played: ${esc(topAlbum.title)}</span>
                ${stats.lastPlayed ? `<span>Last played ${ago(stats.lastPlayed)}</span>` : ""}</span>
            </a>
          </section>` : ""}
          <section class="artist-section">
            <h2 class="section-title">Latest release</h2>
            <a class="pair-card" href="#/album/${latest.id}">
              <span class="pair-art">${caseHtml(latest, { size: 320, sizes: "96px" })}</span>
              <span class="pair-text"><b>${esc(latest.title)}</b><span>${esc(releaseSub(latest))}</span><span>${plural(latest.trackCount, "song")}, ${fmtLength(latest.duration)}</span></span>
            </a>
          </section>
        </div>

        <section class="artist-section">
          <div class="row-head">
            <h2 class="section-title">Discography</h2>
            ${albums.length > 5 ? `<button class="see-all" type="button" id="disco-all" aria-expanded="false">Show all</button>` : ""}
          </div>
          ${chips.length > 2 ? `<div class="chips disco-chips" role="group" aria-label="Show">${chips.map(([k, label], i) =>
            `<button class="chip" type="button" data-disco="${k}" aria-pressed="${i === 0}">${label}</button>`).join("")}</div>` : ""}
          <div id="disco"></div>
        </section>` : ""}

        <section class="artist-section" id="artist-videos" hidden></section>

        ${data.playlists.length ? `<section class="artist-section">
          <h2 class="section-title">Featuring ${esc(display)}</h2>
          <div class="row-shelf">${data.playlists.map((p) => `
            <a class="pl-card" href="#/playlist/${p.id}" data-playlist="${p.id}">
              ${playlistCover(p, { size: 320 })}
              <span class="card-title">${esc(p.name)}</span>
              <span class="card-sub">${plural(p.artistCount, "song")} by ${esc(display)}</span>
            </a>`).join("")}</div>
        </section>` : ""}

        ${data.appearsOn.length ? `<section class="artist-section">
          <h2 class="section-title">Appears on</h2>
          <div class="row-shelf">${data.appearsOn.map((a) => albumCard(a)).join("")}</div>
        </section>` : ""}

        <section class="artist-section" id="artist-missing" hidden></section>

        <section class="artist-section" id="artist-about" hidden></section>
      </div>
    </div>`;

  // Not on your shelf: this artist's other albums and EPs (from MusicBrainz), when known.
  api.releases().then((r) => {
    if (stale()) return; // that slot is another artist's now
    const mine = r.releases.filter((x) => x.artist.toLowerCase() === display.toLowerCase());
    const slot = el.querySelector("#artist-missing");
    if (!slot || !mine.length) return;
    slot.hidden = false;
    slot.innerHTML = `<div class="row-head"><h2 class="section-title">Not on your shelf</h2><a class="see-all" href="#/releases">See all</a></div>
      <div class="row-shelf">${mine.map((r) => releaseCard(r)).join("")}</div>`;
  }).catch(() => {});

  const hero = el.querySelector("#artist-hero");
  applyAlbumColor(el, topAlbum?.color ?? latest?.color);

  // Popular: five songs, "See more" shows ten.
  el.querySelector("#pop-more")?.addEventListener("click", (e) => {
    const open = el.querySelector("#pop-list").classList.toggle("open");
    e.currentTarget.textContent = open ? "Show less" : "See more";
    e.currentTarget.setAttribute("aria-expanded", String(open));
  });

  // Discography: one row, or all of it; the chips filter by kind of release.
  const disco = el.querySelector("#disco");
  if (disco) {
    let which = "popular";
    let all = false;
    const draw = () => drawDiscography(disco, albums, which, all);
    draw();
    el.querySelector(".disco-chips")?.addEventListener("click", (e) => {
      const chip = e.target.closest("[data-disco]");
      if (!chip) return;
      which = chip.dataset.disco;
      el.querySelectorAll("[data-disco]").forEach((c) => c.setAttribute("aria-pressed", String(c === chip)));
      draw();
    });
    el.querySelector("#disco-all")?.addEventListener("click", (e) => {
      all = !all;
      e.currentTarget.textContent = all ? "Show less" : "Show all";
      e.currentTarget.setAttribute("aria-expanded", String(all));
      draw();
    });
  }

  // The photo, the page's color and the About card, from Wikipedia.
  const showAbout = (a) => {
    if (!a?.found || !el.contains(hero) || stale()) return;
    if (a.image) {
      hero.classList.add("has-photo");
      hero.querySelector(".artist-hero-photo").style.backgroundImage = `url('${a.image}')`;
      if (a.color) applyAlbumColor(el, a.color);
    }
    const slot = el.querySelector("#artist-about");
    slot.hidden = false;
    slot.innerHTML = `
      <h2 class="section-title">About</h2>
      <a class="about-card${a.image ? " has-photo" : ""}" href="${esc(a.url ?? "#")}" target="_blank" rel="noopener">
        ${a.image ? `<span class="about-photo" style="background-image:url('${esc(a.image)}')"></span>` : ""}
        <span class="about-text">
          ${a.description ? `<b class="about-desc">${esc(a.description)}</b>` : ""}
          <span class="about-bio">${esc(a.extract)}</span>
          <span class="about-more">Read more on Wikipedia</span>
        </span>
      </a>`;
  };
  if (early) showAbout(early);
  else aboutP.then(showAbout);

  // The artist's music videos on YouTube.
  api.artistVideos(display).then((list) => {
    if (stale()) return;
    const slot = el.querySelector("#artist-videos");
    if (!slot || !list.length) return;
    slot.hidden = false;
    slot.innerHTML = `
      <h2 class="section-title">Music videos</h2>
      <div class="video-slot video-host" id="artist-video" hidden></div>
      <div class="row-shelf video-shelf">${list.map(videoCard).join("")}</div>`;
  }).catch(() => {});
}

// ---------- search ----------

let searchTimer;
// ---------- search ----------

const SEARCH_FILTERS = [
  ["all", "All"], ["songs", "Songs"], ["artists", "Artists"], ["albums", "Albums"],
  ["playlists", "Playlists"], ["people", "Profiles"], ["podcasts", "Podcasts"],
];
export const RECENT_KEY = "recentSearches";
const recentKey = (r) => `${r.kind}:${r.id ?? r.name}`;

/** Something picked from search, for "Recent searches": a card that opens (or plays) it again. */
export function rememberSearch(item) {
  const list = store.get(RECENT_KEY, []).filter((r) => recentKey(r) !== recentKey(item));
  store.set(RECENT_KEY, [item, ...list].slice(0, 12));
}

const roundCase = (ar, size = 320) => caseHtml({ id: ar.coverAlbumId, cover: ar.cover, title: ar.name }, { size, cls: "case-round" });

/** The art, title, line under it and link of anything search finds. */
export function searchItem(kind, x) {
  switch (kind) {
    case "artist": return { kind, name: x.name, title: x.name, sub: "Artist", href: artistHref(x.name), art: roundCase(x), coverAlbumId: x.coverAlbumId, cover: x.cover };
    case "album": return { kind, id: x.id, title: x.title, sub: `Album • ${x.artist}`, href: `#/album/${x.id}`, art: caseHtml(x), cover: x.cover, artist: x.artist, color: x.color };
    case "track": return { kind, id: x.id, title: x.title, sub: `Song • ${x.artist}`, href: `#/album/${x.albumId}`, art: caseHtml(x), track: x };
    case "playlist": return { kind, id: x.id, title: x.name, sub: x.mine ? "Playlist • Yours" : `Playlist • By ${x.owner.username}`, href: `#/playlist/${x.id}`, art: playlistCover(x, { size: 320 }), covers: x.covers, mine: x.mine, owner: x.owner };
    case "person": return { kind, id: x.id, title: x.username, sub: "Profile", href: `#/user/${x.id}`, art: personDisc(x.username) };
    case "podcast": return { kind, id: x.id, title: x.title, sub: `Podcast${x.author ? ` • ${x.author}` : ""}`, href: `#/podcast/${x.id}`, art: caseHtml({ id: x.albumId, cover: x.cover, title: x.title }), albumId: x.albumId, cover: x.cover, author: x.author };
  }
}

/** A recent search as it was saved (art is redrawn: covers change their version). */
export function recentItem(r) {
  switch (r.kind) {
    case "artist": return searchItem("artist", r);
    case "album": return searchItem("album", { ...r, title: r.title });
    case "track": return searchItem("track", r.track);
    case "playlist": return searchItem("playlist", { ...r, name: r.title });
    case "person": return searchItem("person", { id: r.id, username: r.title });
    case "podcast": return searchItem("podcast", { ...r, title: r.title });
  }
  return null;
}

/** What gets saved for a picked item: enough to draw it again. */
export const savedItem = ({ art, href, ...rest }) => rest;

/** The best match for the words typed. The library comes first (artists, then songs, then
 * albums): a name that's exactly the words beats one starting with them, which beats one with
 * a word starting with them. Playlists, people and podcasts win only on an exact name, or when
 * nothing in the library matched by name. */
export function topResult(r, q) {
  const f = (s) => (s || "").toLocaleLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").trim();
  const want = f(q);
  const score = (name) => {
    const n = f(name);
    return n === want ? 4 : n.startsWith(want) ? 3 : n.split(/[\s\-–(/&,.]+/).some((w) => w.startsWith(want)) ? 2 : n.includes(want) ? 1 : 0;
  };
  const pick = (options) => {
    let best = null, bestScore = 0;
    for (const o of options.filter(Boolean)) { const sc = score(o[2]); if (sc > bestScore) { best = o; bestScore = sc; } }
    return [best, bestScore];
  };
  const [lib, libScore] = pick([
    r.artists[0] && ["artist", r.artists[0], r.artists[0].name],
    r.tracks[0] && ["track", r.tracks[0], r.tracks[0].title],
    r.albums[0] && ["album", r.albums[0], r.albums[0].title],
  ]);
  const [other, otherScore] = pick([
    r.people?.[0] && ["person", r.people[0], r.people[0].username],
    r.playlists?.[0] && ["playlist", r.playlists[0], r.playlists[0].name],
    r.podcasts?.[0] && ["podcast", r.podcasts[0], r.podcasts[0].title],
  ]);
  let best = (other && (otherScore === 4 && libScore < 4 || !lib)) ? other : lib;
  // Nothing matched by name (a nickname or a spelling mistake found it): the first of each kind.
  best ??= [
    r.artists[0] && ["artist", r.artists[0]], r.tracks[0] && ["track", r.tracks[0]], r.albums[0] && ["album", r.albums[0]],
    r.playlists?.[0] && ["playlist", r.playlists[0]], r.people?.[0] && ["person", r.people[0]], r.podcasts?.[0] && ["podcast", r.podcasts[0]],
  ].find(Boolean);
  return best ? searchItem(best[0], best[1]) : null;
}

function itemCard(it, { recent = false } = {}) {
  const round = it.kind === "artist" || it.kind === "person";
  const rec = esc(JSON.stringify(savedItem(it)));
  return `
    <div class="search-card${round ? " round" : ""}" data-recent="${rec}">
      <div class="card-art">
        <a class="search-card-art" href="${esc(it.href)}" aria-label="${esc(it.title)}"${it.kind === "track" ? ` data-play-track` : ""}>${it.art}</a>
        ${playButton(it)}
        ${recent ? `<button class="icon-btn search-forget" type="button" data-forget="${esc(recentKey(it))}" aria-label="Remove ${esc(it.title)} from recent searches" title="Remove"><svg><use href="#i-close"/></svg></button>` : ""}
      </div>
      <a class="card-title" href="${esc(it.href)}"${it.kind === "track" ? ` data-play-track` : ""}>${esc(it.title)}</a>
      <div class="card-sub">${esc(it.sub)}</div>
    </div>`;
}

function playButton(it) {
  const label = `Play ${esc(it.title)}`;
  const icon = `<svg><use href="#i-play"/></svg>`;
  switch (it.kind) {
    case "album": return `<button class="card-play" type="button" data-action="play-album" data-id="${it.id}" aria-label="${label}">${icon}</button>`;
    case "artist": return `<button class="card-play" type="button" data-action="shuffle-artist" data-artist="${esc(it.title)}" aria-label="${label}">${icon}</button>`;
    case "playlist": return `<button class="card-play" type="button" data-action="play-playlist" data-id="${it.id}" aria-label="${label}">${icon}</button>`;
    case "track": return `<button class="card-play" type="button" data-play-track aria-label="${label}">${icon}</button>`;
    default: return "";
  }
}

const cardRow = (title, items, filter) => items.length ? `
  <section class="row-section">
    <div class="row-head"><h2 class="section-title">${title}</h2>${filter ? `<button class="see-all" type="button" data-filter="${filter}">Show all</button>` : ""}</div>
    <div class="row-shelf">${items.map((it) => itemCard(it)).join("")}</div>
  </section>` : "";

export async function searchView(el, query, player) {
  const stale = drawTicket();
  setTracks([], null);
  let filter = new URLSearchParams(location.hash.split("?")[1] || "").get("f") || "all";
  if (!SEARCH_FILTERS.some(([k]) => k === filter)) filter = "all";
  el.innerHTML = `
    <div class="page search-page">
      <label class="search-box">
        <span class="sr-only">Search your library and podcasts</span>
        <svg><use href="#i-search"/></svg>
        <input id="search-input" type="search" placeholder="What do you want to play?" value="${esc(query)}" autocomplete="off" enterkeyhint="search">
      </label>
      <div class="search-chips" id="search-chips" role="group" aria-label="Show only"></div>
      <div id="search-results"></div>
      <div id="search-podcasts"></div>
    </div>`;
  const input = el.querySelector("#search-input");
  const chips = el.querySelector("#search-chips");
  const results = el.querySelector("#search-results");
  const online = el.querySelector("#search-podcasts");
  let episodes = [];
  let last = null; // the latest answer, redrawn when the filter changes
  wireEpisodes(results, () => episodes, player, () => run());

  const playTrack = (t) => player.playList([t], 0, { context: { label: `Search: ${input.value.trim() || t.title}`, href: "#/search", single: true }, autoplay: true });

  // Picking something remembers it; a song's card plays it.
  results.addEventListener("click", (e) => {
    if (e.target.closest("[data-plugin-at]")) { pluginClick(e, (at) => last?.pluginSections?.[Number(at.slice(1))], player); return; }
    const forget = e.target.closest("[data-forget]");
    if (forget) {
      store.set(RECENT_KEY, store.get(RECENT_KEY, []).filter((r) => recentKey(r) !== forget.dataset.forget));
      drawEmpty();
      return;
    }
    if (e.target.closest("[data-clear-recent]")) { store.set(RECENT_KEY, []); drawEmpty(); return; }
    const f = e.target.closest("[data-filter]");
    if (f) { setFilter(f.dataset.filter); return; }
    const card = e.target.closest("[data-recent]");
    if (card) {
      const it = JSON.parse(card.dataset.recent);
      rememberSearch(it);
      if (e.target.closest("[data-play-track]")) { e.preventDefault(); playTrack(it.track); }
      return;
    }
    const row = e.target.closest(".track-row[data-index]");
    if (row && !e.target.closest("button")) {
      const t = ctx.tracks[Number(row.dataset.index)];
      if (t) rememberSearch(savedItem(searchItem("track", t)));
    }
  });
  chips.addEventListener("click", (e) => {
    const b = e.target.closest("[data-filter]");
    if (b) setFilter(b.dataset.filter);
  });
  function setFilter(f) {
    filter = f;
    const q = input.value.trim();
    history.replaceState(null, "", `#/search?q=${encodeURIComponent(q)}${f !== "all" ? `&f=${f}` : ""}`);
    if (last) draw(last, q);
    el.closest(".view")?.scrollTo?.({ top: 0 });
  }

  // Shows to follow, from the podcast directory (or the show behind a pasted link): asked a
  // moment after typing stops, so the shelf's own results never wait for it.
  let found = [];
  const lookOnline = async (q) => {
    if (filter !== "all" && filter !== "podcasts") { online.innerHTML = ""; return; }
    const r = await api.podcastSearch(q, { live: true }).catch(() => ({ results: [] }));
    if (input.value.trim() !== q) return;
    found = (r.results || []).filter((x) => !x.following).slice(0, 8);
    online.innerHTML = found.length ? `<h2 class="section-title">Podcasts to follow</h2>
      <ul class="pod-result-list">${found.map((x, i) => `
        <li class="pod-result">
          <button class="pod-result-open" type="button" data-preview-pod="${i}" aria-label="${esc(`See the episodes of ${x.title}`)}">
            <span class="pod-result-art" aria-hidden="true">${x.image ? `<img src="${esc(x.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}</span>
            <span class="pod-result-text"><b>${esc(x.title)}</b><span>${esc(["Podcast", x.author].filter(Boolean).join(" · "))}</span></span>
          </button>
          <button class="btn btn-small" type="button" data-follow-pod="${i}">Follow</button>
        </li>`).join("")}</ul>` : "";
  };
  online.addEventListener("click", async (e) => {
    const open = e.target.closest("[data-preview-pod]");
    if (open) { previewShow(found[Number(open.dataset.previewPod)], open); return; }
    const b = e.target.closest("[data-follow-pod]");
    if (!b) return;
    b.disabled = true;
    b.textContent = "Adding…";
    try {
      const show = await api.followPodcast(found[Number(b.dataset.followPod)].feedUrl);
      toast(`Following ${show.title}. It’s in your library now`);
      await run();
    } catch (err) { toast(err.message); b.disabled = false; b.textContent = "Follow"; }
  });

  // Nothing typed: what you picked from search lately, and things to browse.
  let tiles = null;
  async function drawEmpty() {
    chips.innerHTML = "";
    online.innerHTML = "";
    last = null;
    setTracks([], null);
    const recent = store.get(RECENT_KEY, []).map(recentItem).filter(Boolean);
    const draw = () => {
      if (input.value.trim()) return;
      results.innerHTML = `
        ${recent.length ? `<section class="row-section">
          <div class="row-head"><h2 class="section-title">Recent searches</h2><button class="see-all" type="button" data-clear-recent>Clear</button></div>
          <div class="row-shelf">${recent.map((it) => itemCard(it, { recent: true })).join("")}</div>
        </section>` : ""}
        <h2 class="section-title browse-all-title">Browse all</h2>
        ${browseSections(tiles)}`;
    };
    draw();
    if (!tiles) { tiles = await api.browse().catch(() => ({})); draw(); }
  }

  function draw(r, q) {
    const shows = r.podcasts ?? [];
    const playlists = r.playlists ?? [];
    const people = r.people ?? [];
    episodes = r.episodes ?? [];
    const has = { songs: r.tracks.length, artists: r.artists.length, albums: r.albums.length, playlists: playlists.length, people: people.length, podcasts: shows.length + episodes.length };
    chips.innerHTML = SEARCH_FILTERS.filter(([k]) => k === "all" || has[k] || k === filter).map(([k, label]) =>
      `<button class="chip" type="button" data-filter="${k}" aria-pressed="${k === filter}">${label}</button>`).join("");
    if (!Object.values(has).some(Boolean) && !(r.pluginSections ?? []).length) {
      setTracks([], null);
      results.innerHTML = `<div class="empty"><strong>Nothing on your shelf matches “${esc(q)}”</strong>Check the spelling, or try fewer words.<span class="not-console"> Not on the shelf at all? <a href="#/requests?artist=${encodeURIComponent(q)}" style="text-decoration:underline">Request it</a>.</span></div>`;
      return;
    }
    const songs = filter === "all" ? r.tracks.slice(0, 4) : r.tracks;
    // single: a song from search plays on its own, and Autoplay carries on with similar ones.
    setTracks(songs, { label: `Search: ${q}`, href: `#/search?q=${encodeURIComponent(q)}`, single: true });
    const songList = songs.map((t, i) => trackRow(t, i, { withArt: true })).join("");
    const showsHtml = shows.length ? `<h2 class="section-title">Podcasts</h2><div class="shelf">${shows.map((sh) => itemCard(searchItem("podcast", sh))).join("")}</div>` : "";
    const episodesHtml = episodes.length ? `<h2 class="section-title">Episodes</h2><ul class="ep-list">${episodes.map((e, i) => episodeRow(e, i, { withShow: true })).join("")}</ul>` : "";
    const grid = (kind, list) => `<div class="shelf search-grid">${list.map((x) => itemCard(searchItem(kind, x))).join("")}</div>`;
    if (filter === "all") {
      const top = topResult(r, q);
      results.innerHTML = `
        <div class="search-top">
          ${top ? `<section class="search-top-result">
            <h2 class="section-title">Top result</h2>
            <div class="top-card${top.kind === "artist" || top.kind === "person" ? " round" : ""}" data-recent="${esc(JSON.stringify(savedItem(top)))}">
              <a class="top-card-art" href="${esc(top.href)}"${top.kind === "track" ? " data-play-track" : ""} aria-label="${esc(top.title)}">${top.art}</a>
              <a class="top-card-title" href="${esc(top.href)}"${top.kind === "track" ? " data-play-track" : ""}>${esc(top.title)}</a>
              <span class="top-card-sub"><span class="top-kind">${esc(top.sub.split(" • ")[0])}</span>${top.sub.includes(" • ") ? ` ${esc(top.sub.split(" • ").slice(1).join(" • "))}` : ""}</span>
              ${playButton(top)}
            </div>
          </section>` : ""}
          ${songs.length ? `<section class="search-top-songs">
            <div class="row-head"><h2 class="section-title">Songs</h2>${r.tracks.length > 4 ? `<button class="see-all" type="button" data-filter="songs">Show all</button>` : ""}</div>
            <div>${songList}</div>
          </section>` : ""}
        </div>
        ${cardRow("Artists", r.artists.map((x) => searchItem("artist", x)), r.artists.length > 6 && "artists")}
        ${cardRow("Albums", r.albums.map((x) => searchItem("album", x)), r.albums.length > 6 && "albums")}
        ${cardRow("Playlists", playlists.map((x) => searchItem("playlist", x)), playlists.length > 6 && "playlists")}
        ${cardRow("Profiles", people.map((x) => searchItem("person", x)), people.length > 6 && "people")}
        ${showsHtml}${episodesHtml}
        ${(r.pluginSections ?? []).map((sec, i) => pluginSection(sec, `s${i}`)).join("")}`;
      return;
    }
    const none = (what) => `<div class="empty"><strong>No ${what} match “${esc(q)}”</strong>Try All to see everything that does.</div>`;
    results.innerHTML = {
      songs: () => r.tracks.length ? `<div class="search-songs">${songList}</div>` : none("songs"),
      artists: () => r.artists.length ? grid("artist", r.artists) : none("artists"),
      albums: () => r.albums.length ? `<div class="shelf">${r.albums.map((a) => albumCard(a)).join("")}</div>` : none("albums"),
      playlists: () => playlists.length ? grid("playlist", playlists) : none("playlists"),
      people: () => people.length ? grid("person", people) : none("profiles"),
      podcasts: () => shows.length || episodes.length ? showsHtml + episodesHtml : none("podcasts"),
    }[filter]();
  }

  let onlineTimer = 0;
  const run = async () => {
    if (stale()) return; // left the page (a search typed just before still comes here)
    const q = input.value.trim();
    history.replaceState(null, "", q ? `#/search?q=${encodeURIComponent(q)}${filter !== "all" ? `&f=${filter}` : ""}` : "#/search");
    clearTimeout(onlineTimer);
    if (!q) { await drawEmpty(); return; }
    onlineTimer = setTimeout(() => lookOnline(q), 600);
    const r = await api.search(q);
    if (stale() || input.value.trim() !== q) return; // left the page, or a newer query is on its way
    last = r;
    draw(r, q);
  };
  input.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => run().catch((e) => toast(e.message)), 180);
  });
  await run();
  if (!matchMedia("(max-width: 760px)").matches || !query) input.focus({ preventScroll: true });
}

// ---------- queue ----------

export function queueView(el, player) {
  const cur = player.current;
  const next = player.upNext;
  setTracks([], null); // queue rows map to queue positions, not a fresh list
  if (!cur) {
    el.innerHTML = `
      <div class="page">
        <header class="page-head"><h1 class="page-title">Queue</h1></header>
        <div class="empty"><strong>Nothing queued</strong>Play an album or song and it shows up here, along with whatever comes next.</div>
      </div>`;
    return;
  }
  const offset = player.index + 1;
  const left = next.reduce((n, t) => n + (t.duration || 0), 0);
  const qrow = (t, qi, actions) => `
    <div class="track-row with-art${qi === player.index ? ` playing${player.playing ? "" : " paused"}` : ""}" data-queue-index="${qi}" data-track="${t.id}" tabindex="0">
      ${caseHtml(t, { size: 160, cls: "case-sm" })}
      <span class="t-main"><span class="t-title">${t.smart ? `<svg class="smart-mark" aria-label="Smart shuffle suggestion"><use href="#i-sparkle"/></svg>` : ""}${esc(t.title)}</span><span class="t-sub">${songArtists(t)}, ${esc(t.album)}</span></span>
      <span class="row-actions always">${t.smart && qi > player.index ? `<button class="icon-btn" type="button" data-action="keep-smart" data-queue-index="${qi}" aria-label="Keep ${esc(t.title)} in the queue" title="Keep it"><svg><use href="#i-check"/></svg></button>` : ""}${actions}</span>
      <span class="dur">${fmtTime(t.duration)}</span>
    </div>`;
  el.innerHTML = `
    <div class="page">
      <header class="page-head">
        <div>
          <h1 class="page-title">Queue</h1>
          ${player.context ? `<p class="page-sub">Playing from <a href="${esc(player.context.href)}" style="text-decoration:underline">${esc(player.context.label)}</a></p>` : ""}
        </div>
        ${next.length ? `<div class="head-tools"><button class="btn" type="button" data-action="clear-queue">Clear up next</button></div>` : ""}
      </header>
      <h2 class="section-title" style="margin-top:0">Now playing</h2>
      ${qrow(cur, player.index, "")}
      <h2 class="section-title">Up next${next.length ? `, ${plural(next.length, "song")}, ${fmtLength(left)}` : ""}</h2>
      ${next.length ? next.map((t, i) => (t.autoplay && !next[i - 1]?.autoplay ? `<h2 class="section-title">Autoplay: similar songs from your library</h2>` : "") + qrow(t, offset + i, `
          <button class="icon-btn" type="button" data-action="remove-queue" data-queue-index="${offset + i}" aria-label="Remove ${esc(t.title)} from the queue"><svg><use href="#i-close"/></svg></button>${gripHtml(t, offset + i)}`)).join("")
        : `<p class="page-sub">That’s the last song${player.repeat === "all" ? ". Repeat is on, so the queue starts over after it." : "."}</p>`}
    </div>`;
}

// ---------- settings ----------

const sw = (key, label) =>
  `<button class="switch" type="button" role="switch" data-setting="${key}" aria-checked="${!!settings.get(key)}" aria-label="${esc(label)}"></button>`;

const select = (key, options, label) => `
  <select class="select" data-setting="${key}" aria-label="${esc(label)}">
    ${options.map(([v, text]) => `<option value="${v}"${settings.get(key) === v ? " selected" : ""}>${esc(text)}</option>`).join("")}
  </select>`;

const seg = (key, options, label, value = settings.get(key)) => `
  <div class="segmented" role="group" aria-label="${esc(label)}">
    ${options.map(([v, text]) => `<button type="button" data-setting="${key}" data-value="${v}" aria-pressed="${v === value}">${esc(text)}</button>`).join("")}
  </div>`;

export const row = (title, desc, control, attrs = "") => `
  <div class="setting" ${attrs}>
    <div><h3>${title}</h3>${desc ? `<p>${desc}</p>` : ""}</div>
    <div class="setting-control">${control}</div>
  </div>`;

export const fmtBytes = (n) => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.round(n / 1e3)} KB`;
export const crossfadeLabel = (s) => (s > 0 ? `${s} s` : "Off");
export const balanceLabel = (b) => Math.abs(b) < 0.025 ? "Center" : `${b < 0 ? "Left" : "Right"} ${Math.round(Math.abs(b) * 100)}`;

export function eqSummary() {
  if (!settings.get("eqEnabled")) return "Off";
  return settings.get("eqPreset") === "Custom" ? "Custom" : settings.get("eqPreset");
}

const IOS_NOTE = `<p class="note">On iPhone and iPad, volume normalization, crossfade, mono, balance and the mixer send
  music through the browser’s sound processing. If music stops when your screen locks, turn these off.</p>`;

const SETTINGS_GROUPS = [
  ["account", "Account"],
  ["privacy", "Privacy and sharing"],
  ["apps", "Connected apps"],
  ["quality", "Audio quality"],
  ["playback", "Playback"],
  ["genres", "Your genres"],
  ["sound", "Sound"],
  ["downloads", "Downloads"],
  ["display", "Display"],
  ["device", "This device"],
  ["desktop", "Startup and window", true], // the Windows and Linux app only
  ["shortcuts", "Keyboard shortcuts"],
  ["plugins", "Plugins"],
  ["about", "About"],
];

export async function settingsView(el, player, { user, version }) {
  const stale = drawTicket();
  const lib = await api.library();
  if (stale()) return; // another page opened while this one loaded
  setTracks([], null);
  const theme = store.get("theme", "system");
  const measuring = lib.loudnessMeasured < lib.tracks
    ? `<br>Measuring song loudness: ${lib.loudnessMeasured} of ${lib.tracks} done. Songs not measured yet play at their usual volume.` : "";
  const server = currentServer().replace(/^https?:\/\//, "");
  const qualityOptions = Object.entries(QUALITY_LABELS);
  const cf = settings.get("crossfade");
  const DEVICE = "This device only";

  el.innerHTML = shell("Settings", SETTINGS_GROUPS, { cls: "user-settings" });
  const page = wire(el, el);
  page.body.innerHTML = `
    ${group("account", "Account", `
      ${row(`Signed in as ${esc(user?.username ?? "")}${user?.admin ? ` <span class="tag">Admin</span>` : ""}`,
        "Your Favourites, playlists and listening history are your own. Other people on this server have theirs.",
        `<a class="btn" href="#/user/${user?.id}">Profile</a><button class="btn" type="button" data-action="change-password"><svg><use href="#i-key"/></svg>Change password</button>`)}
      ${row("Server", `Connected to <b>${esc(server)}</b>.`, `<button class="btn" type="button" data-action="change-server">Change server</button>`)}
      ${user?.admin ? row("Admin dashboard", "Add people, manage music folders, rescan the library and see how the server is doing.",
        `<a class="btn" href="#/admin"><svg><use href="#i-admin"/></svg>Open dashboard</a>`) : ""}
      ${row("Sign out", "Signs you out on this device only.", `<button class="btn" type="button" data-action="logout">Sign out</button>`)}`)}

    ${group("privacy", "Privacy and sharing", `
      ${row("Share what I listen to", "People on this server see what you’re playing in Friend activity and on your profile, and can make a Blend with you. Private sessions are never shown.",
        `<button class="switch" type="button" role="switch" data-action="share-activity" aria-checked="${user?.shareActivity !== false}" aria-label="Share what I listen to"></button>`)}
      ${row("Private session", "Songs you play on this device still count for you (history, Home, your mixes) but nobody else sees them, and they aren’t sent to Last.fm or ListenBrainz.", sw("privateSession", "Private session"))}
      ${row("Listening history", "Clears your Recently played and Most played, on all your devices.", `<button class="btn" type="button" data-action="clear-history">Clear history</button>`)}
      ${user?.shareLinks ? row("Share links", "Links you’ve made to songs, albums and playlists, which anyone with the link can listen to. See them, copy them or stop them.",
        `<button class="btn" type="button" data-action="share-links">Manage links</button>`) : ""}`)}

    ${group("apps", "Connected apps", `
      ${row("ListenBrainz", user?.listenbrainz
        ? `Your listens go to ListenBrainz as <b>${esc(user.listenbrainz)}</b>.`
        : "Keep a record of everything you play on listenbrainz.org, the open alternative to Last.fm. Sends the artist, title and album of each song you play.",
        user?.listenbrainz
          ? `<button class="btn" type="button" data-action="lb-disconnect">Disconnect</button>`
          : `<button class="btn" type="button" data-action="lb-connect">Connect</button>`)}
      ${row("Last.fm", user?.lastfm
        ? `Your listens go to Last.fm as <b>${esc(user.lastfm)}</b>.`
        : user?.lastfmAvailable
          ? "Scrobble everything you play to your Last.fm profile. Sends the artist, title and album of each song you play."
          : user?.admin ? "To scrobble to Last.fm, first add a Last.fm API account in the admin dashboard." : "An admin can set up Last.fm on this server, then you can scrobble to it.",
        user?.lastfm
          ? `<button class="btn" type="button" data-action="lfm-disconnect">Disconnect</button>`
          : user?.lastfmAvailable ? `<button class="btn" type="button" data-action="lfm-connect">Connect</button>` : "")}
      ${row("Other music apps", user?.subsonic
        ? "Apps made for Subsonic, like Symfonium, Feishin and Substreamer, can play from Shelf with your app password."
        : "Play your music here from apps made for Subsonic, like Symfonium, Feishin, Substreamer and DSub. Setting up makes an app password to sign in to them with.",
        user?.subsonic
          ? `<button class="btn btn-small" type="button" data-action="subsonic-off">Turn off</button>
             <button class="btn" type="button" data-action="subsonic-show">Show details</button>`
          : `<button class="btn" type="button" data-action="subsonic-on">Set up</button>`)}
      ${row("API keys", "Some newer apps sign in with a key instead of a username and password. Make one for each app, and remove it to sign that app out.",
        `<button class="btn" type="button" data-action="api-keys">Manage keys</button>`)}`)}

    ${group("quality", "Audio quality", `
      ${row("Wi-Fi streaming", `<span data-detail="wifiQuality">${qualityDetail("wifiQuality", settings.get("wifiQuality"))}</span>`, select("wifiQuality", qualityOptions, "Wi-Fi streaming quality"))}
      ${row("Mobile data streaming", `<span data-detail="cellularQuality">${qualityDetail("cellularQuality", settings.get("cellularQuality"))}</span>. Used when your device reports it’s on mobile data; iPhones don’t, so they use the Wi-Fi setting.`, select("cellularQuality", qualityOptions, "Mobile data streaming quality"))}
      ${row("Auto-adjust quality", "Steps the quality down if the connection can’t keep up, so music doesn’t stop to buffer.", sw("autoAdjust", "Auto-adjust quality"))}`, { scope: DEVICE })}

    ${group("playback", "Playback", `
      ${row("Gapless playback", "Starts the next song with no break, so live albums and songs that run together sound as they should.", sw("gapless", "Gapless playback"))}
      ${row("Crossfade", "Fades each song into the next.", `
        <div class="range-row"><input type="range" class="range" min="0" max="12" step="1" value="${cf}" data-setting="crossfade" aria-label="Crossfade length"><output data-out="crossfade">${crossfadeLabel(cf)}</output></div>`)}
      ${row("Crossfade within albums", "Off keeps albums played in order seamless, the way they were mastered.", sw("crossfadeAlbums", "Crossfade within albums"), 'data-requires="crossfade"')}
      ${row("Autoplay", "When your queue ends, keep playing similar songs from your library.", sw("autoplay", "Autoplay"))}
      ${row("Mono audio", "Plays the left and right channels through both speakers.", sw("mono", "Mono audio"))}`, { scope: DEVICE })}

    ${group("genres", "Your genres", `<div id="genres-settings"></div>`)}

    ${group("sound", "Sound", `
      ${row("Volume normalization", `Plays every song at the same loudness. Albums played in order keep their own dynamics.${measuring}`, sw("normalize", "Volume normalization"))}
      ${row("Volume level", "Loud can slightly reduce dynamics in quiet songs.", seg("loudness", [["loud", "Loud"], ["normal", "Normal"], ["quiet", "Quiet"]], "Volume level"), 'data-requires="normalize"')}
      ${row("Mixer", `Equalizer and balance. <span data-detail="eq">Equalizer: ${esc(eqSummary())}</span>`, `<a class="btn" href="#/mixer"><svg><use href="#i-eq"/></svg>Open mixer</a>`)}
      ${IS_IOS ? IOS_NOTE : ""}`, { scope: DEVICE })}

    ${group("downloads", "Downloads", `
      ${row("Download quality", "For new downloads. Very high sounds like the original to most ears at a fraction of the size.",
        select("downloadQuality", qualityOptions.filter(([k]) => k !== "auto"), "Download quality"))}
      ${row("On this device", `<span data-detail="downloads">${plural(offline.count(), "song")} downloaded.</span>`,
        `<a class="btn" href="#/downloads"><svg><use href="#i-download"/></svg>See downloads</a>
         <button class="btn" type="button" data-action="downloads-clear" ${offline.list().length ? "" : "disabled"}>Remove all</button>`)}`, { scope: DEVICE })}

    ${group("display", "Display", `
      ${row("Appearance", "Follow your device, or always use light or dark.", seg("theme", [["system", "Device"], ["light", "Light"], ["dark", "Dark"]], "Appearance", theme))}
      <div id="plugin-theme-row"></div>
      ${row("Format", "Your shelf as CDs in jewel cases, or as records in their sleeves.",
        seg("shelfFormat", [["cd", "CD"], ["vinyl", "Vinyl"]], "Format"))}
      ${row("Spinning disc", "The CD (or record) turns on Now Playing while music plays.", sw("spinDisc", "Spinning disc"))}
      ${matchMedia("(prefers-reduced-motion: reduce)").matches ? row("Spin anyway",
        "This device asks for less motion (on Windows, Animation effects is off), so the disc stays still. Turn this on to let it turn anyway.",
        sw("spinAnyway", "Spin anyway"), 'data-requires="spinDisc"') : ""}`, { scope: DEVICE })}

    ${group("device", "This device", `
      ${row("Device name", "How this device appears when you pick where to play from another one.",
        `<input type="text" class="text-input" data-setting="deviceName" maxlength="60" value="${esc(settings.get("deviceName") || "")}" placeholder="${esc(detectDevice().name)}" aria-label="Device name">`)}`)}

    ${group("desktop", "Startup and window", `<div id="desktop-settings"></div>`, { scope: "This computer", hidden: true })}

    ${group("shortcuts", "Keyboard shortcuts", `
      <dl class="shortcuts">
        <div><dt><kbd>Space</kbd></dt><dd>Play or pause</dd></div>
        <div><dt><kbd>←</kbd> <kbd>→</kbd></dt><dd>Back or forward 10 seconds</dd></div>
        <div><dt><kbd>Shift</kbd> + <kbd>←</kbd> <kbd>→</kbd></dt><dd>Previous or next song</dd></div>
        <div><dt><kbd>/</kbd></dt><dd>Search</dd></div>
        <div><dt><kbd>Esc</kbd></dt><dd>Close Now Playing or a menu</dd></div>
      </dl>`)}

    ${group("plugins", "Plugins", `<div id="plugins-settings"></div>`)}

    ${group("about", "About", `
      <div class="stats">
        <div class="stat"><b>${lib.albums}</b><span>albums</span></div>
        <div class="stat"><b>${lib.artists}</b><span>artists</span></div>
        <div class="stat"><b>${lib.tracks}</b><span>songs</span></div>
        <div class="stat"><b>${Math.round(lib.duration / 3600)}</b><span>hours of music</span></div>
      </div>
      ${row(`Shelf ${esc(version ?? "")}`, "What changed in this version and the ones before it.",
        `<button class="btn" type="button" data-action="whats-new">What’s new</button>`)}`)}`;
  refreshSettings(el);
  page.apply();
  desktopSettings(el.querySelector("#desktop-settings"), page);
  mountMyPlugins(el.querySelector("#plugins-settings"), row).then(() => page.apply());
  mountGenreSettings(el.querySelector("#genres-settings"), api).then(() => page.apply());
  pluginThemeChoice(el.querySelector("#plugin-theme-row")).then(() => page.apply());
  // #/settings?g=apps opens at that group (the Android app links to its connected apps)
  const g = new URLSearchParams(location.hash.split("?")[1] || "").get("g");
  if (g) requestAnimationFrame(() => el.querySelector(`.set-link[data-goto="${CSS.escape(g)}"]`)?.click());
  return () => page.stop();
}

/** Display → Theme: Shelf's own colours or a theme plugin's (only shown when there are some). */
async function pluginThemeChoice(box) {
  if (!box) return;
  const themes = await api.pluginThemes().catch(() => []);
  if (!themes.length) return;
  const now = store.get("pluginThemeData", null)?.plugin ?? "";
  box.innerHTML = row("Theme", "Colours from a theme plugin, for this device.", `
    <select class="select" id="plugin-theme-pick" aria-label="Theme">
      <option value="">Shelf</option>
      ${themes.map((t) => `<option value="${esc(t.plugin)}"${t.plugin === now ? " selected" : ""}>${esc(t.name)}</option>`).join("")}
    </select>`);
  box.querySelector("#plugin-theme-pick").addEventListener("change", (e) => {
    applyPluginTheme(themes.find((t) => t.plugin === e.target.value) || null);
  });
}

/** The Windows and Linux app's own settings: whether it opens when you sign in to the computer,
 * and what its close and minimise buttons do. Only there when the page is open in the desktop
 * app (window.ShelfDesktop, desktop/app/preload.js). */
async function desktopSettings(box, page) {
  const app = window.ShelfDesktop;
  if (!box || !app?.getAppSettings) return;
  let s = await app.getAppSettings().catch(() => null);
  if (!s) return;
  const toggle = (key, label) => `<button class="switch" type="button" role="switch" data-desktop="${key}" aria-checked="${!!s[key]}" aria-label="${esc(label)}"></button>`;
  const noTray = s.trayAvailable ? "" : " Your desktop has no system tray, so Shelf can’t hide there.";
  const draw = () => {
    const now = !s.openAtLogin ? "no" : s.startHidden ? "minimized" : "yes";
    box.innerHTML = `
      ${row("Open Shelf automatically after you sign in to the computer", "Minimised starts it in the system tray, ready to play, without opening the window.",
        `<select class="select" data-desktop-startup aria-label="Open Shelf automatically after you sign in">
          ${[["minimized", "Minimised"], ["yes", "Yes"], ["no", "No"]].map(([v, t]) => `<option value="${v}"${now === v ? " selected" : ""}>${t}</option>`).join("")}
        </select>`)}
      ${row("Close button should minimise Shelf to the tray", `The music carries on, and Shelf waits in the system tray. Quit from the tray icon’s menu.${noTray}`, toggle("closeToTray", "Close button should minimise Shelf to the tray"))}
      ${row("Minimise button hides Shelf in the tray", "Minimising leaves the taskbar free: Shelf is in the system tray instead.", toggle("minimizeToTray", "Minimise button hides Shelf in the tray"))}`;
  };
  draw();
  page?.toggleGroup("desktop", true);
  const save = async (key, value) => {
    const next = await app.setAppSetting(key, value).catch((err) => ({ error: err.message }));
    if (next?.error) { toast(next.error); draw(); return; }
    s = next;
    draw();
    page?.apply();
  };
  box.addEventListener("click", (e) => {
    const b = e.target.closest("[data-desktop]");
    if (b && !b.disabled) save(b.dataset.desktop, b.getAttribute("aria-checked") !== "true");
  });
  box.addEventListener("change", (e) => {
    if (e.target.matches("[data-desktop-startup]")) save("startup", e.target.value);
  });
}

/** Bring switches, outputs and dependent rows in line with current settings, without a re-render. */
export function refreshSettings(el) {
  el.querySelectorAll('.switch[data-setting]').forEach((b) => b.setAttribute("aria-checked", String(!!settings.get(b.dataset.setting))));
  el.querySelectorAll('[data-setting][data-value]').forEach((b) => {
    if (b.dataset.setting !== "theme") b.setAttribute("aria-pressed", String(settings.get(b.dataset.setting) === b.dataset.value));
  });
  el.querySelectorAll("[data-requires]").forEach((r) => {
    const on = !!settings.get(r.dataset.requires);
    r.classList.toggle("disabled", !on);
    r.querySelectorAll("button, input, select").forEach((c) => { c.disabled = !on; });
  });
  for (const key of ["wifiQuality", "cellularQuality"]) {
    const d = el.querySelector(`[data-detail="${key}"]`);
    if (d) d.textContent = qualityDetail(key, settings.get(key));
  }
  const cfr = el.querySelector('input[data-setting="crossfade"]');
  if (cfr) cfr.style.setProperty("--pct", `${(settings.get("crossfade") / 12) * 100}%`);
  const out = el.querySelector('[data-out="crossfade"]');
  if (out) out.textContent = crossfadeLabel(settings.get("crossfade"));
  const eq = el.querySelector('[data-detail="eq"]');
  if (eq) eq.textContent = `Equalizer: ${eqSummary()}`;
}

// ---------- mixer ----------

export function mixerView(el) {
  setTracks([], null);
  const gains = settings.get("eqGains");
  const preset = settings.get("eqPreset");
  const bal = settings.get("balance");
  el.innerHTML = `
    <div class="page mixer">
      <a class="back-link" href="#/settings" data-action="back"><svg><use href="#i-back"/></svg>Back</a>
      <header class="page-head">
        <div><h1 class="page-title">Mixer</h1><p class="page-sub">Shape the sound on this device.</p></div>
        <label class="switch-label">Equalizer ${sw("eqEnabled", "Equalizer")}</label>
      </header>

      <section class="eq-panel" id="eq-panel">
        <div class="eq-top">
          <label class="sr-only" for="eq-preset">Preset</label>
          <select class="select" id="eq-preset">
            ${preset === "Custom" ? `<option value="Custom" selected>Custom</option>` : ""}
            ${Object.keys(EQ_PRESETS).map((name) => `<option value="${esc(name)}"${name === preset ? " selected" : ""}>${esc(name)}</option>`).join("")}
          </select>
          <button class="btn" type="button" data-action="eq-reset">Reset</button>
        </div>
        <div class="eq-graph"><canvas id="eq-canvas" aria-label="Equalizer curve. Drag the points to adjust each band." role="img"></canvas></div>
        <div class="faders">
          ${EQ_BANDS.map((f, i) => `
            <div class="fader">
              <output id="eq-out-${i}">${fmtDb(gains[i])}</output>
              <div class="fader-slot"><input type="range" class="vfader" min="-12" max="12" step="0.5" value="${gains[i]}" data-band="${i}" aria-label="${f >= 1000 ? `${f / 1000} kHz` : `${f} Hz`}" aria-valuetext="${fmtDb(gains[i])} decibels"></div>
              <span class="fader-freq">${f >= 1000 ? `${f / 1000}k` : f}</span>
            </div>`).join("")}
        </div>
      </section>

      <h2 class="settings-section">Balance</h2>
      <div class="balance-row">
        <span>L</span>
        <input type="range" class="range balance" min="-1" max="1" step="0.05" value="${bal}" data-setting="balance" aria-label="Balance" aria-valuetext="${balanceLabel(bal)}">
        <span>R</span>
        <output data-out="balance">${balanceLabel(bal)}</output>
      </div>
      ${row("Mono audio", "Plays the left and right channels through both speakers.", sw("mono", "Mono audio"))}
      ${IS_IOS ? IOS_NOTE : ""}
    </div>`;
}

/** Long page titles (a deluxe edition, radio for a long song name) are set smaller. */
const titleFit = (t = "") => (t.length > 64 ? " longest" : t.length > 38 ? " longer" : t.length > 22 ? " long" : "");

/** Lists where no song has a measured tempo or key drop those two columns. */
const tempoCls = (tracks) => (tracks.some((t) => t.bpm || t.camelot) ? "" : " no-tempo");

export const fmtDb = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(Math.abs(v) % 1 ? 1 : 0)}`;

// ---------- loading placeholders ----------

export function skeleton(kind) {
  if (kind === "album") {
    return `<div class="album-page"><section class="album-hero"><div class="album-hero-inner"><span class="skel-line short"></span><span class="case skel"></span><div><div class="skel-line big"></div><div class="skel-line short"></div></div></div></section></div>`;
  }
  const cards = Array.from({ length: 12 }, () => `<div class="album-card"><span class="case skel"></span><div class="skel-line"></div><div class="skel-line short"></div></div>`).join("");
  return `<div class="page"><header class="page-head"><div class="skel-line big"></div></header><div class="shelf">${cards}</div></div>`;
}


// ---------- downloads ----------

const dlKey = (kind, id) => (kind === "liked" ? "liked" : `${kind}:${id}`);

/** The download button: an arrow in a ring that fills as the songs arrive. */
export function downloadButton(kind, id = "") {
  return `<button class="icon-btn dl-btn" type="button" data-action="download" data-kind="${kind}" data-id="${id}" data-dl="${dlKey(kind, id)}"
    aria-pressed="false" aria-label="Download" title="Download"><svg class="dl-ring" viewBox="0 0 36 36" aria-hidden="true">
      <circle class="dl-track" cx="18" cy="18" r="15.5"/><circle class="dl-fill" cx="18" cy="18" r="15.5" pathLength="100"/>
      <path class="dl-arrow" d="M18 11v12m-5-5 5 5 5-5"/></svg></button>`;
}

/** Bring download buttons and the downloaded marks on song rows in line with what's saved. */
export function refreshDownloads(root = document) {
  root.querySelectorAll(".dl-btn").forEach((b) => {
    const st = offline.state(b.dataset.dl);
    const done = st.saved && !st.downloading;
    b.classList.toggle("saved", st.saved);
    b.classList.toggle("busy", st.saved && st.downloading);
    b.style.setProperty("--dl", String(Math.round(st.progress * 100)));
    b.setAttribute("aria-pressed", String(st.saved));
    const label = !st.saved ? "Download" : done ? "Downloaded. Select to remove the download"
      : `Downloading, ${st.done} of ${st.total} songs`;
    b.setAttribute("aria-label", label);
    b.title = !st.saved ? "Download" : done ? (st.failed ? `Downloaded, except ${plural(st.failed, "song")} that couldn’t be saved` : "Remove download") : `Downloading ${st.done} of ${st.total}`;
  });
  root.querySelectorAll(".track-row[data-track]").forEach((r) => r.classList.toggle("dl", offline.has(Number(r.dataset.track))));
}

function downloadRow(c) {
  const st = offline.state(c.key);
  const href = c.kind === "liked" ? "#/liked" : c.kind === "episode" ? "#/episodes" : `#/${c.kind}/${c.id}`;
  const art = c.kind === "liked" ? likedCover("lib-cover")
    : c.kind === "playlist" ? playlistCover(c.data, { cls: "lib-cover" })
    : c.kind === "episode" ? caseHtml({ id: c.data.albumId, cover: c.data.cover, title: c.data.album }, { size: 160, cls: "case-sm", sizes: "56px" })
    : caseHtml(c.data, { size: 160, cls: "case-sm", sizes: "56px" });
  const what = c.kind === "album" ? `Album, ${esc(c.data.artist)}` : c.kind === "episode" ? `Episode, ${esc(c.data.album)}`
    : `Playlist, ${plural(c.trackIds.length, "song")}`;
  const status = st.downloading ? `Downloading ${st.done} of ${st.total}` : st.failed ? `${plural(st.failed, "song")} couldn’t be saved` : "";
  return `
    <div class="dl-row">
      <a class="dl-link" href="${href}">
        ${art}
        <span class="lib-text"><span class="lib-name">${esc(c.title)}</span><span class="lib-sub">${what}${status ? `<span class="dl-status">${status}</span>` : ""}</span></span>
      </a>
      ${downloadButton(c.kind, c.id)}
    </div>`;
}

/** "12 songs and 2 episodes" */
function onDevice(list) {
  const episodes = list.filter((c) => c.kind === "episode" && offline.has(c.data?.id)).length;
  const songs = offline.count() - episodes;
  return [songs || !episodes ? plural(songs, "song") : "", episodes ? plural(episodes, "episode") : ""].filter(Boolean).join(" and ");
}

/** Everything downloaded to this device. It's also what Home shows with no connection. */
export async function downloadsView(el) {
  const stale = drawTicket();
  await offline.ready;
  if (stale()) return; // another page opened while this one loaded
  setTracks([], null);
  const list = offline.list();
  const bytes = await offline.usage();
  if (stale()) return;
  const pending = offline.pending;
  el.innerHTML = `
    <div class="page downloads">
      <header class="page-head"><h1 class="page-title">Downloads</h1></header>
      <p class="dl-summary">${list.length
        ? `${onDevice(list)} on this device, ${fmtBytes(bytes)}.${pending ? ` ${pending} more still to download.` : ""}`
        : ""}</p>
      ${list.length ? `<div class="dl-list">${list.map(downloadRow).join("")}</div>` : `
        <div class="empty"><strong>Nothing downloaded yet</strong>
          Use the download button on an album, a playlist, Favourites or a podcast episode to keep it on this device and play it with no connection.</div>`}
    </div>`;
  refreshDownloads(el);
}


// ---------- made for you ----------

/** A mix's cover: its albums, with a band in the mix's colour carrying its name. */
// A mix is a tape: a cassette with a hand-written label in the mix's colour, lying on the
// card insert that shows its albums. The reels turn while it plays (and when pointed at).
const TAPE_SHELL = `<svg class="tape-shell" viewBox="0 0 200 126" aria-hidden="true">
  <rect class="t-body" x="1" y="1" width="198" height="124" rx="9"/>
  <path class="t-foot" d="M40 125 49 97h102l9 28z"/>
  <g class="t-screw"><circle cx="9" cy="9" r="3"/><circle cx="191" cy="9" r="3"/><circle cx="9" cy="117" r="3"/><circle cx="191" cy="117" r="3"/><circle cx="100" cy="117" r="2.6"/></g>
  <g class="t-hole"><circle cx="64" cy="111" r="4.2"/><circle cx="136" cy="111" r="4.2"/><rect x="93" y="101" width="14" height="7" rx="2"/></g>
  <rect class="t-paper" x="13" y="8" width="174" height="82" rx="4"/>
  <rect class="t-band" x="13" y="48" width="174" height="30"/>
  <path class="t-rule" d="M24 41h152"/>
  <text class="t-side" x="21" y="24">A</text>
  <text class="t-print" x="179" y="22" text-anchor="end">C90</text>
  <rect class="t-window" x="48" y="52" width="104" height="22" rx="11"/>
  <circle class="t-pack" cx="72" cy="63" r="10.5"/><circle class="t-pack" cx="128" cy="63" r="7.2"/>
  <g class="t-reel" style="--x:72px"><circle cx="72" cy="63" r="5.6"/><path d="M72 58.6v2M72 65.4v2M68.2 60.8l1.7 1M74.1 64.2l1.7 1M68.2 65.2l1.7-1M74.1 61.8l1.7-1"/></g>
  <g class="t-reel" style="--x:128px"><circle cx="128" cy="63" r="5.6"/><path d="M128 58.6v2M128 65.4v2M124.2 60.8l1.7 1M130.1 64.2l1.7 1M124.2 65.2l1.7-1M130.1 61.8l1.7-1"/></g>
  <rect class="t-glass" x="48" y="52" width="104" height="9" rx="4.5"/>
</svg>`;

export function mixCover(m, { cls = "", size = 160, href = m.key ? `#/mix/${m.key}` : "" } = {}) {
  const c = (m.covers || []).slice(0, 4);
  const img = (x) => `<img src="${coverUrl(x.albumId, x.cover, Math.min(size, 160))}" alt="" loading="lazy" decoding="async">`;
  const len = m.name.length; // long names (radio for a long song title) are written smaller
  const fit = len > 30 ? " longer" : len > 14 ? " long" : "";
  return `<span class="mix-cover mix-tape ${cls}" style="--mix:${esc(m.color)}" data-href="${esc(href)}">
    <span class="tape-card">${c.map(img).join("")}</span>
    <span class="tape">${TAPE_SHELL}<span class="tape-title${fit}"><span>${esc(m.name)}</span></span></span>
  </span>`;
}

// "Made for you" while the mixes are still being made: three blank tapes.
function mixWaiting() {
  return `<div class="mix-waiting" role="status" aria-label="Making your mixes">${`
    <div class="album-card mix-card" aria-hidden="true"><div class="card-art"></div>
      <div class="card-title">&nbsp;</div><div class="card-sub">&nbsp;</div></div>`.repeat(3)}</div>`;
}

function mixCard(m) {
  return `
    <div class="album-card mix-card">
      <div class="card-art">
        <a href="#/mix/${m.key}" aria-label="${esc(m.name)}">${mixCover(m)}</a>
        <button class="card-play" type="button" data-action="play-mix" data-key="${m.key}" aria-label="Play ${esc(m.name)}"><svg><use href="#i-play"/></svg></button>
      </div>
      <div class="card-title"><a href="#/mix/${m.key}">${esc(m.name)}</a></div>
      <div class="card-sub">${esc(m.description)}</div>
    </div>`;
}

/** A Shelf Mix, On Repeat, Discover and the rest, or song or artist radio. */
export async function mixView(el, route) {
  const stale = drawTicket();
  const m = route.blend ? await api.blend(route.blend)
    : route.radio ? await api.radio(route.radio, route.value)
    : await api.mix(route.key);
  if (stale()) return; // another page opened while this one loaded
  const href = route.blend ? `#/blend/${route.blend}` : route.radio ? `#/radio/${route.radio}/${encodeURIComponent(route.value)}` : `#/mix/${m.key}`;
  // A Blend says whose taste each song comes from.
  if (m.kind === "blend") for (const t of m.tracks) t.byLine = t.blendFor === "you" ? "For you" : t.blendFor === "them" ? `For ${m.with}` : "For both of you";
  setTracks(m.tracks, { label: m.name, href });
  ctx.mix = m;
  const secs = m.tracks.reduce((n, t) => n + (t.duration || 0), 0);
  const kind = route.radio ? "Radio" : m.kind === "blend" ? "Blend" : m.kind === "daily" ? "Made for you" : "Playlist";
  el.innerHTML = `
    <div class="album-page playlist-page mix-page">
      <section class="album-hero pl-hero">
        <div class="album-hero-inner">
          <a class="back-link" href="#/" data-action="back"><svg><use href="#i-back"/></svg>Back</a>
          ${mixCover(m, { cls: "pl-cover-lg", size: 320, href })}
          <div>
            <p class="hero-kind">${kind}</p>
            <h1 class="album-title${titleFit(m.name)}">${esc(m.name)}</h1>
            <p class="pl-desc">${esc(m.description)}</p>
            ${m.kind === "blend" && m.match != null ? `<p class="blend-match"><b>${m.match}%</b> taste match</p>` : ""}
            <p class="album-facts">${plural(m.tracks.length, "song")}, ${fmtLength(secs)}${m.kind === "daily" || m.kind === "blend" ? ", new every day" : ""}</p>
            <div class="album-actions">
              <button class="btn btn-primary" type="button" data-action="play-list"><svg><use href="#i-play"/></svg>Play</button>
              <button class="btn squeeze" type="button" data-action="shuffle-list"><svg><use href="#i-shuffle"/></svg><span class="btn-text">Shuffle</span></button>
              <button class="btn squeeze" type="button" data-action="mix-save"><svg><use href="#i-plus"/></svg><span class="btn-text">Save as playlist</span></button>
            </div>
          </div>
        </div>
      </section>
      <div class="tracklist pl-tracks${tempoCls(m.tracks)}">
        <div class="track-head pl-head" aria-hidden="true"><span>#</span><span>Title</span><span class="pl-bpm">BPM</span><span class="pl-key">Key</span><span class="pl-album">Album</span><span class="pl-added"></span><span></span><span><svg><use href="#i-clock"/></svg></span></div>
        ${m.tracks.map(playlistRow).join("")}
      </div>
    </div>`;
  applyAlbumColor(el, /^#[0-9a-f]{6}$/i.test(m.color) ? m.color : null);
}

// ---------- Browse all, Made for you, and the genre and decade pages (browse.py) ----------

const tileArt = (cover, icon) => cover?.cover
  ? `<img src="${coverUrl(cover.albumId, cover.cover, 160)}" alt="" loading="lazy" decoding="async">`
  : icon ? `<svg aria-hidden="true"><use href="#${icon}"/></svg>` : "";

function browseTile({ href, title, color, cover, icon }) {
  return `<a class="browse-tile" href="${esc(href)}" style="--tile:${tileColor(color, title)}">
    <span class="browse-name">${esc(title)}</span>${tileArt(cover, icon)}</a>`;
}

const tileGrid = (tiles) => `<div class="browse-grid">${tiles.map(browseTile).join("")}</div>`;

/** Your library, Genres and Decades (Browse all, and under the search box). */
function browseSections(data) {
  const lib = data?.library ?? {};
  const library = LIBRARY_TILES.map((t) => ({ ...t, cover: lib[t.cover]?.cover, color: t.color }));
  const genres = (data?.genres ?? []).map((g) => ({ href: genreHref(g.genre), title: g.name, color: g.color, cover: g.cover }));
  const decades = (data?.decades ?? []).map((d) => ({ href: genreHref(null, d.decade), title: d.name, color: d.color, cover: d.cover }));
  return `
    <section class="browse-section"><h2 class="section-title">Your library</h2>${tileGrid(library)}</section>
    ${genres.length ? `<section class="browse-section"><h2 class="section-title">Genres</h2>${tileGrid(genres)}</section>` : ""}
    ${decades.length ? `<section class="browse-section"><h2 class="section-title">Decades</h2>${tileGrid(decades)}</section>` : ""}`;
}

export async function browseView(el) {
  const stale = drawTicket();
  setTracks([], null);
  const data = await api.browse().catch(() => null);
  if (stale()) return;
  el.innerHTML = `<div class="page browse-page"><header class="page-head"><h1 class="page-title">Browse all</h1></header>${browseSections(data)}</div>`;
}

export async function madeView(el) {
  const stale = drawTicket();
  setTracks([], null);
  const list = await api.mixes();
  if (stale()) return;
  el.innerHTML = `<div class="page made-page"><header class="page-head"><h1 class="page-title">Made for you</h1></header>
    ${list.length ? `<div class="shelf">${list.map(mixCard).join("")}</div>`
      : `<div class="empty"><strong>Nothing made for you yet</strong>Play some music and your mixes turn up here.</div>`}</div>`;
}

/** One row of cards; Show all opens the rest in place. */
const expandRow = (title, cards, id) => cards.length ? `
  <section class="row-section" data-row="${id}">
    <div class="row-head"><h2 class="section-title">${title}</h2>${cards.length > 6 ? `<button class="see-all" type="button" data-expand="${id}" aria-expanded="false">Show all</button>` : ""}</div>
    <div class="row-shelf">${cards.join("")}</div>
  </section>` : "";

export async function genreView(el, route, player) {
  const stale = drawTicket();
  const p = await api.browsePage(route.genre, route.decade);
  if (stale()) return;
  const href = genreHref(p.genre, p.decade);
  const words = sliceLabel(p);
  const context = { label: p.title, href };
  setTracks(p.tracks, context);
  const color = tileColor(p.color, p.title);
  const slices = p.slices.map((s) => ({ href: genreHref(s.genre, s.decade), title: s.name, color: s.color, cover: s.cover }));
  const near = p.near.map((g) => ({ href: genreHref(g.genre), title: g.name, color: g.color, cover: g.cover }));
  el.innerHTML = `
    <div class="genre-page" style="--tile:${color}">
      <section class="genre-hero">
        <a class="back-link" href="#/browse" data-action="back"><svg><use href="#i-back"/></svg>Back</a>
        <p class="hero-kind">${p.kind}</p>
        <h1 class="genre-title">${esc(p.title)}</h1>
        <p class="genre-facts">${plural(p.songs, "song")} on your shelf</p>
        <div class="album-actions">
          ${p.mixes.length ? `<button class="btn btn-primary" type="button" data-action="play-mix" data-key="${esc(p.mixes[0].key)}"><svg><use href="#i-play"/></svg>Play</button>` : ""}
          <button class="btn genre-shuffle" type="button" data-genre-shuffle><svg><use href="#i-shuffle"/></svg>Shuffle</button>
        </div>
        ${p.cover ? `<img class="genre-hero-cover" src="${coverUrl(p.cover.albumId, p.cover.cover, 320)}" alt="" decoding="async">` : ""}
      </section>
      <div class="page genre-body">
        ${p.mixes.length ? `<section class="row-section"><div class="row-head"><h2 class="section-title">Mixes from your ${esc(words)}</h2></div>
          <div class="row-shelf">${p.mixes.map(mixCard).join("")}</div></section>` : ""}
        ${expandRow(`Top ${esc(words)} artists`, p.artists.map((a) => itemCard(searchItem("artist", a))), "artists")}
        ${expandRow(`${esc(p.title)} albums`, p.albums.map((a) => albumCard(a)), "albums")}
        ${p.tracks.length ? `<section class="row-section genre-songs"><div class="row-head"><h2 class="section-title">Top ${esc(words)} songs</h2></div>
          <div>${p.tracks.map((t, i) => trackRow(t, i, { withArt: true })).join("")}</div></section>` : ""}
        ${slices.length ? `<section class="browse-section"><h2 class="section-title">${esc(p.title)} by ${p.genre ? "decade" : "genre"}</h2>${tileGrid(slices)}</section>` : ""}
        ${near.length ? `<section class="browse-section"><h2 class="section-title">Near ${esc(words)}</h2>${tileGrid(near)}</section>` : ""}
      </div>
    </div>`;
  const page = el.querySelector(".genre-page");
  page.addEventListener("click", (e) => {
    if (e.target.closest("[data-genre-shuffle]")) {
      player.playList(p.shuffle, 0, { shuffle: true, context });
      return;
    }
    const more = e.target.closest("[data-expand]");
    if (more) {
      const row = page.querySelector(`[data-row="${more.dataset.expand}"] .row-shelf, [data-row="${more.dataset.expand}"] .shelf`);
      const open = row.classList.toggle("shelf");
      row.classList.toggle("row-shelf", !open);
      more.setAttribute("aria-expanded", String(open));
      more.textContent = open ? "Show less" : "Show all";
    }
  });
}

// ---------- people ----------

const whenAgo = (ts) => {
  const m = Math.round((Date.now() / 1000 - ts) / 60);
  if (m < 2) return "just now";
  if (m < 60) return `${m} min`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} hr`;
  const d = Math.round(h / 24);
  return d < 7 ? `${d} d` : `${Math.round(d / 7)} wk`;
};

export const personDisc = (name) => {
  const parts = name.trim().split(/\s+/);
  const ini = (parts.length > 1 ? parts[0][0] + parts[parts.length - 1][0] : name.slice(0, 2)).toUpperCase();
  return `<span class="person-disc" style="--disc:${fallbackColor(name)}" aria-hidden="true"><span>${esc(ini)}</span></span>`;
};

function activityRow(a, canBlend) {
  const live = a.now;
  const t = live?.track ?? a.last?.track;
  const ctxLink = live?.context?.href && live.context.label
    ? `<a class="act-context" href="${esc(live.context.href)}">${esc(live.context.label)}</a>` : `<a class="act-context" href="#/album/${t.albumId}">${esc(t.album)}</a>`;
  const status = live?.playing
    ? `<span class="act-live"><span class="eq-bars" aria-hidden="true"><i></i><i></i><i></i></span>Listening now${live.device ? ` on ${esc(live.device)}` : ""}</span>`
    : `<span class="act-when">${a.last ? whenAgo(live ? Date.now() / 1000 : a.last.at) : ""}</span>`;
  return `
    <li class="act-row">
      <a href="#/user/${a.user.id}" tabindex="-1">${personDisc(a.user.username)}</a>
      <span class="act-text">
        <a class="act-name" href="#/user/${a.user.id}">${esc(a.user.username)}</a>
        <button class="act-track" type="button" data-action="act-play" data-track="${t.id}" title="Play ${esc(t.title)}">${esc(t.title)} <span>• ${esc(t.artist)}</span></button>
        ${ctxLink}
      </span>
      <span class="act-side">${status}
        ${canBlend ? `<a class="btn btn-small" href="#/blend/${a.user.id}"><svg><use href="#i-blend"/></svg>Blend</a>` : ""}</span>
    </li>`;
}

/** Friend activity: what the other people here are playing, and Blends with them. */
export async function peopleView(el) {
  const stale = drawTicket();
  const [activity, people, shared, parties] = await Promise.all([api.activity(), api.people(), api.sharedPlaylists().catch(() => []),
    api.parties().catch(() => [])]);
  if (stale()) return; // another page opened while this one loaded
  setTracks([], null);
  ctx.activity = activity;
  const quiet = people.filter((p) => !activity.some((a) => a.user.id === p.id));
  el.innerHTML = `
    <div class="page people-page">
      <header class="page-head"><div><h1 class="page-title">Friend activity</h1>
        <p class="page-sub">${people.length ? "What everyone on this server is playing" : "Nobody else uses this server yet"}</p></div></header>
      <section class="party-strip">
        ${parties.map((p) => `<a class="party-card" href="#/party/${p.host.id}"><svg><use href="#i-people"/></svg>
          <span><b>${p.mine ? "Your party" : `${esc(p.host.username)}’s party`}</b><small>${p.people} ${p.people === 1 ? "person" : "people"} there${p.joined ? ", you’re in" : ""}</small></span>
          <span class="btn btn-small">${p.mine || p.joined ? "Open" : "Join"}</span></a>`).join("")}
        ${people.length && !parties.some((p) => p.mine) ? `<button class="btn" type="button" data-action="party-start"><svg><use href="#i-plus"/></svg>Start a party</button>
          <p class="page-sub party-hint">Everyone here can join what you’re playing, add songs and vote to skip.</p>` : ""}
      </section>
      ${activity.length ? `<ul class="act-list">${activity.map((a) => activityRow(a, people.find((p) => p.id === a.user.id)?.canBlend)).join("")}</ul>` : ""}
      ${quiet.length ? `<h2 class="section-title people-quiet-title">Also here</h2>
        <ul class="act-list">${quiet.map((p) => `
          <li class="act-row"><a href="#/user/${p.id}" tabindex="-1">${personDisc(p.username)}</a>
            <span class="act-text"><a class="act-name" href="#/user/${p.id}">${esc(p.username)}</a><span class="act-when">${p.canBlend ? "Hasn’t played anything yet" : "Keeps their listening to themselves"}</span></span>
            <span class="act-side">${p.canBlend ? `<a class="btn btn-small" href="#/blend/${p.id}"><svg><use href="#i-blend"/></svg>Blend</a>` : ""}</span>
          </li>`).join("")}</ul>` : ""}
      ${shared.length ? `<section class="row-section">
        <div class="row-head"><h2 class="section-title">Shared playlists</h2></div>
        <div class="shelf">${shared.map((p) => `
          <a class="pl-card" href="#/playlist/${p.id}" data-playlist="${p.id}">
            ${playlistCover(p)}
            <span class="card-title">${esc(p.name)}</span>
            <span class="card-sub">By ${esc(p.owner.username)}${p.shared === 2 ? ", collaborative" : ""}</span>
          </a>`).join("")}</div>
      </section>` : ""}
      ${!people.length ? `<div class="empty"><strong>It’s just you so far</strong>An admin can add people from the admin dashboard. Then you’ll see what they’re playing here, and can make a Blend together.</div>` : ""}
    </div>`;
}


// ---------- profiles ----------

/** Someone on this server: their public playlists and, if they share their listening, what
 * they've played most this month. */
export async function profileView(el, id) {
  const stale = drawTicket();
  const p = await api.profile(id);
  if (stale()) return; // another page opened while this one loaded
  setTracks(p.topTracks, { label: `${p.username}’s top songs`, href: `#/user/${p.id}` });
  const lists = p.playlists;
  el.innerHTML = `
    <div class="page profile-page">
      <header class="profile-head">
        ${personDisc(p.username)}
        <div>
          <p class="hero-kind">Profile</p>
          <h1 class="profile-name">${esc(p.username)}</h1>
          <p class="page-sub">${plural(lists.length, "public playlist")}${p.isMe ? " • This is how others see you" : ""}</p>
          <div class="album-actions">
            ${p.canBlend ? `<a class="btn btn-primary" href="#/blend/${p.id}"><svg><use href="#i-blend"/></svg>Make a Blend</a>` : ""}
            ${p.isMe ? `<a class="btn" href="#/settings"><svg><use href="#i-settings"/></svg>Settings</a>` : ""}
          </div>
        </div>
      </header>
      ${p.topArtists.length ? `<section class="row-section">
        <div class="row-head"><h2 class="section-title">Top artists this month</h2></div>
        <div class="row-shelf">${p.topArtists.map((ar) => `
          <div class="search-card round">
            <div class="card-art">
              <a class="search-card-art" href="${artistHref(ar.name)}" aria-label="${esc(ar.name)}">${caseHtml({ id: ar.coverAlbumId, cover: ar.cover, title: ar.name }, { cls: "case-round" })}</a>
              <button class="card-play" type="button" data-action="shuffle-artist" data-artist="${esc(ar.name)}" aria-label="Play ${esc(ar.name)}"><svg><use href="#i-play"/></svg></button>
            </div>
            <a class="card-title" href="${artistHref(ar.name)}">${esc(ar.name)}</a>
            <div class="card-sub">Artist</div>
          </div>`).join("")}</div>
      </section>` : ""}
      ${p.topTracks.length ? `<section>
        <h2 class="section-title">Top songs this month</h2>
        <div class="track-list">${p.topTracks.map((t, i) => trackRow(t, i, { withArt: true })).join("")}</div>
      </section>` : ""}
      ${lists.length ? `<section class="row-section">
        <div class="row-head"><h2 class="section-title">Public playlists</h2></div>
        <div class="shelf">${lists.map((pl) => `
          <a class="pl-card" href="#/playlist/${pl.id}" data-playlist="${pl.id}">
            ${playlistCover(pl, { size: 320 })}
            <span class="card-title">${esc(pl.name)}</span>
            <span class="card-sub">${plural(pl.trackCount, "song")}${pl.shared === 2 ? ", collaborative" : ""}</span>
          </a>`).join("")}</div>
      </section>` : ""}
      ${!lists.length && !p.topTracks.length ? `<div class="empty"><strong>${p.isMe ? "Nothing here yet" : `${esc(p.username)} hasn’t shared anything yet`}</strong>${p.isMe
        ? "Make a playlist public (its ⋯ menu, Share) and it shows here. Your top artists and songs show here too while “Share what I listen to” is on in Settings."
        : p.sharesListening ? "Their public playlists and what they play most show up here." : "They keep their listening to themselves."}</div>` : ""}
    </div>`;
}


// ---------- new releases ----------

const RELEASE_TYPE = { Album: "Album", EP: "EP", Single: "Single" };

/** An album or EP by one of your artists that isn't on the shelf: its cover links to MusicBrainz. */
function releaseCard(r, asked) {
  const year = r.date.slice(0, 4);
  const url = `https://musicbrainz.org/release-group/${r.mbid}`;
  const ask = { artist: r.artist, album: r.title, artistId: r.artistId || null, albumId: r.mbid, year: Number(year) || null, type: r.type };
  return `
    <div class="album-card release-card">
      <div class="card-art">
        <a href="${url}" target="_blank" rel="noopener" aria-label="${esc(r.title)} on MusicBrainz">
          <span class="case release-case" style="--case-bg:${fallbackColor(r.title)}"><span class="no-art">${esc(r.title)}</span>
            <img src="api/releases/${r.mbid}/cover" alt="" loading="lazy" onerror="this.remove()" onload="this.classList.add('ld')"></span>
        </a>
      </div>
      <div class="card-title"><a href="${url}" target="_blank" rel="noopener">${esc(r.title)}</a></div>
      <div class="card-sub"><a href="${artistHref(r.artist)}">${esc(r.artist)}</a>, ${year}${r.type !== "Album" ? `, ${RELEASE_TYPE[r.type] ?? r.type}` : ""}</div>
      ${asked ? `<span class="release-ask asked">Requested</span>`
    : `<button class="release-ask not-console" type="button" data-action="request-release" data-ask="${esc(JSON.stringify(ask))}">Request</button>`}
    </div>`;
}

/** Everything your artists have out that isn't on the shelf, newest first, by artist. */
export async function releasesView(el, { admin = false } = {}) {
  const stale = drawTicket();
  const [r, wanted] = await Promise.all([api.releases(), api.requests().catch(() => null)]);
  if (stale()) return; // another page opened while this one loaded
  const asked = new Set((wanted?.requests ?? []).filter((q) => q.status === "open" && q.albumId).map((q) => q.albumId));
  setTracks([], null);
  const byArtist = new Map();
  for (const x of r.releases) {
    if (!byArtist.has(x.artist)) byArtist.set(x.artist, []);
    byArtist.get(x.artist).push(x);
  }
  const when = r.checkedAt ? new Date(r.checkedAt * 1000).toLocaleDateString(undefined, { day: "numeric", month: "long" }) : null;
  el.innerHTML = `
    <div class="page releases-page"${r.state?.running ? " data-running" : ""}>
      <header class="page-head"><div>
        <h1 class="page-title">Not on your shelf</h1>
        <p class="page-sub">${r.off ? "Turned off on this server (artist_info in config.toml)."
          : r.state?.running ? `Checking MusicBrainz: ${r.state.checked} of ${r.state.total} artists…`
          : when ? `Albums and EPs by your artists that you don’t have yet, from MusicBrainz. Checked ${when}.`
          : "Shelf checks MusicBrainz for your artists’ albums once a day. The first check is on its way."}</p></div>
        <div class="head-tools"><a class="btn not-console" href="#/requests">Requests</a>${admin && !r.off ? `<button class="btn" type="button" data-action="releases-check" ${r.state?.running ? "disabled" : ""}>Check now</button>` : ""}</div>
      </header>
      ${[...byArtist].map(([artist, list]) => `
        <section class="row-section">
          <div class="row-head"><h2 class="section-title"><a href="${artistHref(artist)}">${esc(artist)}</a></h2><span class="page-sub">${plural(list.length, "release")}</span></div>
          <div class="row-shelf">${list.map((x) => releaseCard(x, asked.has(x.mbid))).join("")}</div>
        </section>`).join("") || (when ? `<div class="empty"><strong>You have it all</strong>Every album and EP your artists have out is on your shelf.</div>` : "")}
    </div>`;
}


// ---------- your listening (stats) and Wrapped ----------

const PERIOD_LABEL = { month: "This month", year: "This year", all: "All time" };
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const titleCase = (s) => s.replace(/\b\w/g, (c) => c.toUpperCase());
const fmtDay = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const hoursText = (min) => (min >= 120 ? `${Math.round(min / 60).toLocaleString()} hours` : plural(min, "minute"));

/** Bars for plays by hour or weekday, the busiest one marked. */
function bars(counts, labels, cls) {
  const top = Math.max(1, ...counts);
  const peak = counts.indexOf(Math.max(...counts));
  return `<div class="stat-bars ${cls}" role="img" aria-label="${esc(labels.map((l, i) => `${l}: ${counts[i]}`).join(", "))}">${counts.map((n, i) => `
    <span class="stat-bar${i === peak && n ? " peak" : ""}"><span style="height:${Math.round((n / top) * 100)}%"></span><small>${esc(labels[i])}</small></span>`).join("")}</div>`;
}

function listenerKind(hours) {
  const at = (from, to) => hours.slice(from, to).reduce((a, b) => a + b, 0);
  const total = hours.reduce((a, b) => a + b, 0) || 1;
  if ((at(22, 24) + at(0, 4)) / total > 0.3) return "a night owl: a lot of your listening happens after 10 pm";
  if (at(5, 10) / total > 0.3) return "an early bird: a lot of your listening happens before 10 am";
  const peak = hours.indexOf(Math.max(...hours));
  return `most often listening around ${peak === 0 ? "midnight" : peak === 12 ? "noon" : peak < 12 ? `${peak} am` : `${peak - 12} pm`}`;
}

export async function statsView(el, period = "year") {
  const stale = drawTicket();
  const s = await api.stats(period);
  if (stale()) return; // another page opened while this one loaded
  const tracks = [...s.topSongs, ...s.onThisDay];
  setTracks(tracks, { label: "Your top songs", href: "#/stats" });
  const periods = ["month", "year", "all", ...s.years.slice(1).map(String)];
  const label = PERIOD_LABEL[period] ?? period;
  const year = s.years[0];
  const hours = Array.from({ length: 24 }, (_, h) => (h % 6 === 0 ? `${h}` : ""));
  const empty = !s.plays;
  el.innerHTML = `
    <div class="page stats-page">
      <header class="page-head"><div><h1 class="page-title">Your listening</h1>
        <p class="page-sub">${empty ? "Nothing played in this period yet" : `${hoursText(s.minutes)} of music: ${plural(s.plays, "play")} of ${plural(s.songs, "song")} by ${plural(s.artists, "artist")}.`}</p></div>
        ${year ? `<a class="btn btn-primary" href="#/wrapped/${year}"><svg><use href="#i-sparkle"/></svg>Your ${year} Wrapped</a>` : ""}
      </header>
      <div class="chips stats-periods">${periods.map((p) => `<a class="chip" href="#/stats?period=${p}" aria-pressed="${p === period}">${esc(PERIOD_LABEL[p] ?? p)}</a>`).join("")}</div>
      ${s.currentStreak || s.longestStreak ? `<p class="stats-streak">${s.currentStreak > 1 ? `You’ve listened ${s.currentStreak} days in a row.` : s.currentStreak ? "You’ve listened today." : "No streak going right now."}
        ${s.longestStreak > 1 ? `Your longest run ${period === "all" ? "ever" : period === "month" ? "this month" : period === "year" ? "this year" : `in ${period}`}: ${s.longestStreak} days.` : ""}</p>` : ""}
      ${empty ? "" : `
      <div class="stats-grid">
        <section class="stats-block"><h2 class="section-title">Top artists</h2>
          <ol class="stats-rank">${s.topArtists.map((a) => `<li><a href="#/artist/${encodeURIComponent(a.name)}">${esc(a.name)}</a><span>${plural(a.plays, "play")}</span></li>`).join("")}</ol>
        </section>
        <section class="stats-block"><h2 class="section-title">When you listen</h2>
          <p class="stats-note">You’re ${listenerKind(s.hours)}.</p>
          ${bars(s.hours, hours, "hours")}
          ${bars(s.weekdays, WEEKDAYS, "weekdays")}
          ${s.busiestDay ? `<p class="stats-note">Busiest day: ${esc(fmtDay(s.busiestDay.date))}, ${plural(s.busiestDay.plays, "play")}.</p>` : ""}
        </section>
      </div>
      <section class="row-section"><div class="row-head"><h2 class="section-title">Top songs</h2>
        <button class="see-all" type="button" data-action="play-top" data-count="${s.topSongs.length}">Play them</button></div>
        <div class="track-list stats-songs">${s.topSongs.map((t, i) => trackRow(t, i, { withArt: true }).replace('<span class="t-sub">', `<span class="t-sub">${plural(t.plays, "play")}, `)).join("")}</div>
      </section>
      ${rowShelf("Top albums", s.topAlbums)}
      ${s.topGenres.length ? `<section class="row-section"><h2 class="section-title">Top genres</h2>
        <div class="chips">${s.topGenres.map((g) => `<span class="chip stats-chip">${esc(titleCase(g.name))}<small>${g.plays}</small></span>`).join("")}</div></section>` : ""}
      ${s.newArtists.length && period !== "all" ? `<section class="row-section"><h2 class="section-title">New to you ${esc(label.toLowerCase())}</h2>
        <p class="stats-note">${plural(s.newArtists.length, "artist")} you hadn’t played before.</p>
        <div class="chips">${s.newArtists.slice(0, 24).map((a) => `<a class="chip" href="#/artist/${encodeURIComponent(a)}">${esc(a)}</a>`).join("")}</div></section>` : ""}`}
      ${s.onThisDay.length ? `<section class="row-section"><h2 class="section-title">On this day, a year ago</h2>
        <div class="track-list">${s.onThisDay.map((t, i) => trackRow(t, s.topSongs.length + i, { withArt: true })).join("")}</div></section>` : ""}
    </div>`;
}

/** Your year in music: one card at a time. */
export async function wrappedView(el, year) {
  const stale = drawTicket();
  const s = await api.stats(String(year));
  if (stale()) return; // another page opened while this one loaded
  setTracks(s.topSongs, { label: `Your top songs of ${year}`, href: `#/wrapped/${year}` });
  const top = s.topArtists[0];
  const cards = !s.plays ? [`<h2>Nothing played in ${year}</h2><p>Play some music and come back.</p>`] : [
    `<p class="w-kicker">${year}, in music</p><h2>You listened for ${hoursText(s.minutes)}.</h2><p>${plural(s.plays, "play")} of ${plural(s.songs, "song")} by ${plural(s.artists, "artist")}.</p>`,
    top && `<p class="w-kicker">Your artist of the year</p><h2>${esc(top.name)}</h2><p>${plural(top.plays, "play")}, ${hoursText(top.minutes)} together.</p>
      ${s.topArtists.length > 1 ? `<ol class="w-list">${s.topArtists.slice(1, 5).map((a) => `<li>${esc(a.name)}</li>`).join("")}</ol>` : ""}`,
    s.topSongs.length && `<p class="w-kicker">Your top songs</p><ol class="w-list w-songs">${s.topSongs.slice(0, 5).map((t) => `<li><b>${esc(t.title)}</b><span>${esc(t.artist)}, ${plural(t.plays, "play")}</span></li>`).join("")}</ol>`,
    s.topGenres.length && `<p class="w-kicker">What it sounded like</p><h2>${esc(titleCase(s.topGenres[0].name))}</h2>
      ${s.topGenres.length > 1 ? `<p>Then ${esc(s.topGenres.slice(1, 4).map((g) => titleCase(g.name)).join(", "))}.</p>` : ""}`,
    s.newArtists.length && `<p class="w-kicker">New to you</p><h2>${plural(s.newArtists.length, "artist")} you hadn’t played before</h2><p>${esc(s.newArtists.slice(0, 6).join(", "))}${s.newArtists.length > 6 ? " and more" : ""}.</p>`,
    `<p class="w-kicker">When you listened</p><h2>You’re ${listenerKind(s.hours).split(":")[0]}.</h2>
      ${s.busiestDay ? `<p>Your busiest day was ${esc(fmtDay(s.busiestDay.date))}, with ${plural(s.busiestDay.plays, "play")}.</p>` : ""}
      ${s.longestStreak > 1 ? `<p>Longest run: ${s.longestStreak} days in a row.</p>` : ""}`,
    `<p class="w-kicker">That was ${year}</p><h2>Play your top songs</h2><p><button class="btn btn-primary" type="button" data-action="play-list"><svg><use href="#i-play"/></svg>Play</button></p>`,
  ].filter(Boolean);
  el.innerHTML = `
    <div class="page wrapped-page">
      <a class="back-link" href="#/stats"><svg><use href="#i-back"/></svg>Your listening</a>
      <div class="w-deck" data-at="0">
        ${cards.map((c, i) => `<section class="w-card w-c${i % 5}" ${i ? "hidden" : ""} aria-label="${i + 1} of ${cards.length}">${c}</section>`).join("")}
      </div>
      <div class="w-nav">
        <button class="btn" type="button" data-action="wrapped-step" data-step="-1">Back</button>
        <span class="w-count">1 of ${cards.length}</span>
        <button class="btn btn-primary" type="button" data-action="wrapped-step" data-step="1">Next</button>
      </div>
    </div>`;
}

/** Wrapped: show the card `step` away from the current one. */
export function wrappedStep(el, step) {
  const deck = el.querySelector(".w-deck");
  if (!deck) return;
  const cards = [...deck.children];
  const at = Math.min(cards.length - 1, Math.max(0, Number(deck.dataset.at) + step));
  deck.dataset.at = String(at);
  cards.forEach((c, i) => { c.hidden = i !== at; });
  el.querySelector(".w-count").textContent = `${at + 1} of ${cards.length}`;
}


// ---------- party mode ----------

/** Someone's party: what's playing, vote to skip, up next, and songs to add. Redrawn every few seconds. */
export async function partyView(el, host) {
  const stale = drawTicket();
  const p = await api.party(host);
  if (!p.joined) await api.joinParty(host);
  if (stale()) return; // another page opened while this one loaded
  // A guest plays along (Play here), unless they turned it off at this party.
  if (!p.isHost && store.get("party", null)?.host !== host) store.set("party", { host, playHere: true });
  const playHere = !p.isHost && !!store.get("party", null)?.playHere;
  const now = p.nowPlaying;
  const prior = el.querySelector("#party-find")?.value ?? "";
  setTracks(p.upNext, { label: `${p.host.username}’s party`, href: `#/party/${host}` });
  el.innerHTML = `
    <div class="page party-page" data-host="${host}">
      <header class="page-head"><div><h1 class="page-title">${p.isHost ? "Your party" : `${esc(p.host.username)}’s party`}</h1>
        <p class="page-sub">${esc(p.members.join(", "))}</p>
        ${p.isHost ? "" : `<label class="party-here"><button class="switch" type="button" role="switch" data-action="party-here" aria-checked="${playHere}" aria-label="Play here"></button>
          <span><b>Play here</b><small>Hear it on this device, in step with ${esc(p.host.username)}. Turn it off when you’re in the same room.</small></span></label>`}</div>
        ${p.isHost ? `<button class="btn" type="button" data-action="party-end">End party</button>`
                   : `<button class="btn" type="button" data-action="party-leave">Leave party</button>`}
      </header>
      ${now ? `<section class="party-now">
        ${caseHtml(now, { size: 320, cls: "party-case" })}
        <div><p class="hero-kind">${p.playing ? "Playing now" : "Paused"}</p>
          <h2 class="party-title">${esc(now.title)}</h2><p class="page-sub">${esc(now.artist)}, ${esc(now.album ?? "")}</p>
          <p><button class="btn${p.youVoted ? "" : " btn-primary"}" type="button" data-action="party-skip"${p.youVoted ? " disabled" : ""}>
            <svg><use href="#i-next"/></svg>${p.youVoted ? "You voted to skip" : "Vote to skip"}</button>
            <span class="party-votes">${p.votes} of ${p.needed} ${p.needed === 1 ? "vote" : "votes"} to skip</span></p></div>
      </section>` : `<div class="empty"><strong>Nothing’s playing yet</strong>${p.isHost ? "Play something on any of your devices, and it plays here." : `When ${esc(p.host.username)} plays something, it shows here.`}</div>`}
      <section class="row-section"><h2 class="section-title">Add songs</h2>
        <label class="search-box"><span class="sr-only">Search for songs to add</span><svg><use href="#i-search"/></svg>
          <input id="party-find" type="search" placeholder="Search for a song" autocomplete="off" value="${esc(prior)}"></label>
        <div id="party-found" class="track-list"></div>
      </section>
      ${p.upNext.length ? `<section class="row-section"><h2 class="section-title">Up next</h2>
        <div class="track-list">${p.upNext.map((t, i) => trackRow(t, i, { withArt: true })).join("")}</div></section>` : ""}
    </div>`;
  const input = el.querySelector("#party-find");
  const out = el.querySelector("#party-found");
  let timer;
  const run = async () => {
    const q = input.value.trim();
    if (!q) { out.innerHTML = ""; return; }
    const r = await api.search(q);
    if (input.value.trim() !== q) return;
    out.innerHTML = r.tracks.length ? r.tracks.slice(0, 12).map((t) => `
      <div class="track-row with-art pl-add-row" data-track="${t.id}">
        ${caseHtml(t, { size: 160, cls: "case-sm" })}
        <span class="t-main"><span class="t-title">${esc(t.title)}</span><span class="t-sub">${songArtists(t)}, ${esc(t.album)}</span></span>
        <span></span>
        <button class="btn btn-small" type="button" data-action="party-add" data-track="${t.id}">Add</button>
      </div>`).join("") : `<p class="page-sub">No songs match “${esc(q)}”.</p>`;
  };
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => run().catch(() => {}), 180); });
  if (prior) { input.focus(); await run().catch(() => {}); }
}
