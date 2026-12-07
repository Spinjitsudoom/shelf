// Plugins in the web app: what they add to Home and search (songs, albums, artists, playlists
// or cards), their settings forms (each person's in Settings, the server's in Admin), and their
// pages, shown inside the app at #/plugin/<id>/<page>.

import { api } from "./api.js";
import { caseHtml, drawTicket, esc, fallbackColor, playlistCover, plural, store, toast } from "./util.js";
import { albumCard, artistHref, personDisc } from "./views.js";
import { showOverlay } from "./overlay.js";
import { openMenu } from "./menu.js";
import { mountPluginFrame, privateSessionOf, webAdapter } from "./bridge.js";
import { settings } from "./settings.js";

// ---------- what plugins add to Home and search ----------

/** A plugin's row or search section: `r` has one of songs, albums, artists, playlists or cards.
 * `at` names it for clicks (data-plugin-at). */
export function pluginItems(r, at) {
  const card = (art, title, sub, attrs, round = false) => `
    <div class="search-card${round ? " round" : ""}" ${attrs}>
      <div class="card-art"><a class="search-card-art" ${attrs.includes("href=") ? "" : 'href="#" '}${attrs}>${art}</a></div>
      <a class="card-title" ${attrs.includes("href=") ? "" : 'href="#" '}${attrs}>${esc(title)}</a>
      <div class="card-sub">${esc(sub)}</div>
    </div>`;
  if (r.songs) return r.songs.map((t, i) => card(caseHtml(t), t.title, t.artist, `data-plugin-at="${at}" data-plugin-song="${i}"`)).join("");
  if (r.albums) return r.albums.map((a) => albumCard(a)).join("");
  if (r.artists) return r.artists.map((a) => card(caseHtml({ id: a.coverAlbumId, cover: a.cover, title: a.name }, { cls: "case-round" }),
    a.name, "Artist", `href="${artistHref(a.name)}"`, true)).join("");
  if (r.playlists) return r.playlists.map((p) => card(playlistCover(p, { size: 320 }), p.name,
    p.owner && !p.mine ? `By ${p.owner.username}` : plural(p.trackCount, "song"), `href="#/playlist/${p.id}"`)).join("");
  if (r.cards) return r.cards.map((c, i) => `
    <div class="search-card plugin-card" data-plugin-at="${at}" data-plugin-card="${i}">
      <div class="card-art"><a class="search-card-art" href="#" data-plugin-at="${at}" data-plugin-card="${i}">
        <span class="plugin-card-art" style="--tile:${fallbackColor(c.title)}">${c.image ? `<img src="${esc(c.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : `<span>${esc(c.title.slice(0, 1))}</span>`}</span>
      </a></div>
      <a class="card-title" href="#" data-plugin-at="${at}" data-plugin-card="${i}">${esc(c.title)}</a>
      <div class="card-sub">${esc(c.subtitle || "")}</div>
    </div>`).join("");
  return "";
}

/** A plugin's row (or section) on Home and in search. */
export function pluginSection(r, at) {
  return `<section class="row-section" data-row="${esc(r.key || "")}">
    <div class="row-head"><h2 class="section-title">${esc(r.title)}</h2>${r.subtitle ? `<span class="page-sub">${esc(r.subtitle)}</span>` : ""}</div>
    <div class="row-shelf">${pluginItems(r, at)}</div>
  </section>`;
}

/** Clicks on what plugins added: `find(at)` gives back the row or section. Returns true when handled. */
export async function pluginClick(e, find, player) {
  const el = e.target.closest("[data-plugin-at]");
  if (!el) return false;
  const r = find(el.dataset.pluginAt);
  if (!r) return false;
  e.preventDefault();
  if (el.dataset.pluginSong != null) {
    const t = r.songs[Number(el.dataset.pluginSong)];
    player.playList([t], 0, { context: { label: r.title, href: location.hash }, autoplay: true });
    return true;
  }
  const c = r.cards?.[Number(el.dataset.pluginCard)];
  const link = c?.link;
  if (!link) return true;
  if (link.album != null) location.hash = `#/album/${link.album}`;
  else if (link.artist != null) location.hash = artistHref(link.artist);
  else if (link.playlist != null) location.hash = `#/playlist/${link.playlist}`;
  else if (link.song != null) {
    if (c.song) player.playList([c.song], 0, { context: { label: r.title, href: location.hash }, autoplay: true });
  } else if (link.page != null) location.hash = `#/plugin/${encodeURIComponent(r.plugin)}/${String(link.page).replace(/^\/+/, "")}`;
  else if (link.route != null) {
    try {
      const got = await api.pluginRoute(r.plugin, link.route);
      const songs = Array.isArray(got) ? got : got?.songs;
      if (songs?.length) player.playList(songs, 0, { context: { label: c.title, href: location.hash } });
      else if (got?.message) toast(got.message);
    } catch (err) { toast(err.message); }
  }
  return true;
}

// ---------- settings forms ----------

/** A playlists setting (toolkit 1.5): the person's playlists to tick. The value comes as text ("1,3");
 * `playlists` is their list, [] when they have none, or null when it couldn't be loaded. With no list
 * to tick there's no field to read, so saving keeps the ticks already saved. */
function playlistsField(f, v, playlists) {
  const picked = new Set(String(v ?? "").split(",").map(Number).filter((n) => n > 0));
  const body = playlists == null ? `<p class="pick-note">Couldn’t load your playlists.</p>`
    : !playlists.length ? `<p class="pick-note">You haven’t made any playlists yet.</p>`
    : `<div class="pick-list" data-plugin-field="${esc(f.key)}" role="group" aria-label="${esc(f.label)}">${playlists.map((p) => `
        <label class="pick"><input type="checkbox" data-pick-id="${Number(p.id)}"${picked.has(p.id) ? " checked" : ""}>
          ${playlistCover(p, { size: 36, cls: "pick-art" })}
          <span class="pick-text"><b>${esc(p.name)}</b><small>${plural(p.trackCount ?? 0, "song")}</small></span></label>`).join("")}
      </div><p class="pick-note" data-pick-count>${playlists.filter((p) => picked.has(p.id)).length} chosen</p>`;
  return `<div class="setting plugin-field plugin-picker"><div><h3>${esc(f.label)}</h3>${f.help ? `<p>${esc(f.help)}</p>` : ""}</div>${body}</div>`;
}

/** Keeps each playlists field's "N chosen" up to date as boxes are ticked. Call once per container. */
export function wirePickers(el) {
  el.addEventListener("change", (e) => {
    const list = e.target.closest?.(".pick-list");
    const count = list?.parentElement.querySelector("[data-pick-count]");
    if (count) count.textContent = `${list.querySelectorAll("[data-pick-id]:checked").length} chosen`;
  });
}

/** A plugin's settings form, in Settings' style. `have`: secrets that already have a value.
 * `playlists`: the person's playlists, for a playlists setting (see playlistsField). */
export function pluginForm(fields, values = {}, have = {}, { playlists = null } = {}) {
  return fields.map((f) => {
    const id = `pf-${f.key}`;
    const v = values[f.key];
    if (f.type === "playlists") return playlistsField(f, v, playlists);
    let control;
    switch (f.type) {
      case "switch":
        control = `<button class="switch" type="button" role="switch" data-plugin-field="${esc(f.key)}" aria-checked="${!!v}" aria-label="${esc(f.label)}"></button>`;
        break;
      case "choice":
        control = `<select class="select" data-plugin-field="${esc(f.key)}" aria-label="${esc(f.label)}">${f.choices.map((c) =>
          `<option${c === v ? " selected" : ""}>${esc(c)}</option>`).join("")}</select>`;
        break;
      case "number":
        control = `<span class="plugin-number"><input class="text-input" type="number" id="${id}" data-plugin-field="${esc(f.key)}" value="${v ?? ""}"
          ${f.min != null ? `min="${f.min}"` : ""} ${f.max != null ? `max="${f.max}"` : ""} aria-label="${esc(f.label)}">${f.unit ? `<span>${esc(f.unit)}</span>` : ""}</span>`;
        break;
      case "multiline":
        control = `<textarea class="text-input" rows="4" id="${id}" data-plugin-field="${esc(f.key)}" aria-label="${esc(f.label)}">${esc(v ?? "")}</textarea>`;
        break;
      case "secret":
        control = `<input class="text-input" type="password" id="${id}" data-plugin-field="${esc(f.key)}" autocomplete="off"
          placeholder="${have[f.key] ? "Saved: type to change it" : ""}" aria-label="${esc(f.label)}">`;
        break;
      default:
        control = `<input class="text-input" type="text" id="${id}" data-plugin-field="${esc(f.key)}" value="${esc(v ?? "")}" aria-label="${esc(f.label)}">`;
    }
    return `<div class="setting plugin-field"><div><h3>${esc(f.label)}</h3>${f.help ? `<p>${esc(f.help)}</p>` : ""}</div><div class="setting-control">${control}</div></div>`;
  }).join("");
}

/** What a form holds now, for saving (an empty secret keeps the saved one). */
export function readPluginForm(el, fields) {
  const out = {};
  for (const f of fields) {
    const c = el.querySelector(`[data-plugin-field="${CSS.escape(f.key)}"]`);
    if (!c) continue;
    out[f.key] = f.type === "playlists" ? [...c.querySelectorAll("[data-pick-id]:checked")].map((x) => Number(x.dataset.pickId))
      : f.type === "switch" ? c.getAttribute("aria-checked") === "true" : f.type === "number" ? (c.value === "" ? null : Number(c.value)) : c.value;
  }
  return out;
}

function wireSwitches(el) {
  el.addEventListener("click", (e) => {
    const s = e.target.closest(".switch[data-plugin-field]");
    if (s) s.setAttribute("aria-checked", String(s.getAttribute("aria-checked") !== "true"));
  });
}

// ---------- a plugin's picture and tags (Settings, Admin and the store's list) ----------

/** Its picture, 40px and rounded (its own icon.png on this server, or the store's); nothing when it has none. */
const pluginIcon = (p) => p.icon
  ? `<img class="plugin-icon" src="${esc(p.icon)}" alt="" width="40" height="40" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : "";

/** Its tags as small pills, under the summary. */
const pluginTags = (p) => p.tags?.length
  ? `<span class="plugin-tags">${p.tags.map((t) => `<span class="tag tag-quiet">${esc(t)}</span>`).join("")}</span>` : "";

/** Inside the Android app's embedded settings (?embed): plugin pages open in the app instead. */
const embedded = () => document.documentElement.classList.contains("embedded");

const LEGACY_LABEL = "Made before permissions: it can do everything plugins could before Shelf 1.4.";

/** Its permissions, one line each (and the legacy label), for the rows in Settings and Admin. */
const pluginPerms = (p) => p.legacy ? `<span class="plugin-uses">${esc(LEGACY_LABEL)}</span>`
  : p.permissions?.length ? `<span class="plugin-uses">It can: ${p.permissions.map((x) => esc(x.text)).join(" · ")}</span>` : "";

/** Asks whether to allow what a plugin needs. Resolves with the permission names to approve, or null.
 * `title` defaults to "Turn on <name>?". */
export function confirmPermissions(plugin, needs, title = `Turn on ${plugin.name}?`) {
  return new Promise((resolve) => {
    const d = document.createElement("dialog");
    d.className = "dialog perm-dialog";
    d.innerHTML = `
      <form method="dialog">
        <h2>${esc(title)}</h2>
        <ul class="perm-list">${needs.map((n) => `<li>${esc(n.text)}</li>`).join("")}</ul>
        ${plugin.legacy ? `<p class="plugin-uses">${esc(LEGACY_LABEL)}</p>` : ""}
        <div class="dialog-actions">
          <button class="btn" type="button" value="cancel">Cancel</button>
          <button class="btn btn-primary" type="submit" value="ok">Allow</button>
        </div>
      </form>`;
    document.body.append(d);
    let result = null;
    d.querySelector('[value="cancel"]').addEventListener("click", () => d.close("cancel"));
    d.addEventListener("close", () => { d.remove(); resolve(result); });
    d.querySelector("form").addEventListener("submit", (e) => { e.preventDefault(); result = needs.map((n) => n.name); d.close("ok"); });
    d.showModal();
  });
}

/** Runs `go(approve)`; if the server answers 409 with permissions to approve, asks and tries again.
 * Throws an Error("Cancelled") when the person says no. */
export async function withApproval(plugin, go, title) {
  try { return await go(undefined); } catch (err) {
    const needs = err.status === 409 && err.detail?.needs;
    if (!needs?.length) throw err;
    const approve = await confirmPermissions({ ...plugin, name: err.detail.name || plugin.name }, needs, title);
    if (!approve) throw new Error("Nothing was allowed, so nothing changed.");
    return go(approve);
  }
}

/** "<name> wants to: …" with an Allow button, for a plugin that gained permissions in an update. */
const wantsRow = (p) => p.wants?.length ? `<p class="plugin-wants"><span>${esc(p.name)} wants to: ${p.wants.map((x) => esc(x.text)).join(" · ")}</span> <button class="btn btn-small btn-primary" type="button" data-plugin-allow>Allow</button></p>` : "";

/** A plugin in Settings or Admin: its picture, then a settings row's name and text (and tags), then its control. */
const pluginRow = (p, title, desc, control) => `
  <div class="setting plugin-row">
    ${pluginIcon(p)}
    <div class="plugin-row-text"><h3>${title}</h3>${desc ? `<p>${desc}</p>` : ""}${pluginTags(p)}</div>
    <div class="setting-control">${control}</div>
  </div>`;

// ---------- Settings → Plugins (each person's) ----------

export async function mountMyPlugins(box, row) {
  if (!box) return;
  let list = await api.plugins().catch(() => []);
  let hidden = await api.pluginPanelsHidden().catch(() => []);
  // The person's playlists, for a plugin with a playlists setting: loaded once, when one is on (null: couldn't).
  let playlists;
  const loadPlaylists = async () => {
    if (playlists !== undefined || !list.some((p) => p.on && p.settings.some((f) => f.type === "playlists"))) return;
    playlists = await api.playlists().catch(() => null);
  };
  await loadPlaylists();
  const hiddenRow = (p) => {
    const mineHidden = hidden.filter((h) => h.plugin === p.id && KIND_WORDS[h.kind]);
    return mineHidden.length ? `<p class="plugin-hidden">${mineHidden.map((h) => `<span>Hidden on ${esc(KIND_WORDS[h.kind])} <button class="text-btn" type="button" data-panel-show="${esc(h.kind)}">Show again</button></span>`).join("")}</p>` : "";
  };
  const store = row("Plugin store", list.length ? "Find more plugins, reviewed before they were listed." :
    "You haven’t got any plugins yet. They add new things to Shelf: rows on Home, entries in menus, colour themes and more, on every device.",
    `<a class="btn btn-small btn-primary" href="#/store">Open the plugin store</a>`);
  // Plugins from the store are each person's: installed there, removed here. The ones on for
  // everyone (lyrics, covers) and the admin's developer ones keep their switch or tag.
  const mine = (p) => p.source === "store" && !p.everyone;
  const control = (p) => mine(p) ? `<button class="btn btn-small" type="button" data-plugin-drop>Remove</button>`
    : p.personal ? `<button class="switch" type="button" role="switch" data-plugin-on aria-checked="${p.on}" aria-label="Use ${esc(p.name)}"></button>`
    : p.theme ? `<a class="btn btn-small" href="#/settings?g=display">Pick it in Display</a>` : `<span class="tag">On for everyone</span>`;
  const draw = () => {
    box.innerHTML = store + list.map((p) => `
      <div class="plugin-item" data-plugin="${esc(p.id)}">
        ${pluginRow(p, `${esc(p.name)}`, `${esc(p.summary)}${p.whatItUses ? `<br><span class="plugin-uses">It uses: ${esc(p.whatItUses)}</span>` : ""}${pluginPerms(p) ? `<br>${pluginPerms(p)}` : ""}`, control(p))}
        ${wantsRow(p)}
        ${hiddenRow(p)}
        ${p.on && p.settings.length ? `<div class="plugin-form">${pluginForm(p.settings, p.values, p.set, { playlists })}
          <div class="plugin-actions"><button class="btn btn-primary" type="button" data-plugin-save>Save</button></div></div>` : ""}
        ${(p.on && p.pages.length && !embedded()) || (mine(p) && p.theme) ? `<p class="plugin-pages">${mine(p) && p.theme ? `<a class="btn btn-small" href="#/settings?g=display">Pick it in Display</a>` : ""}${p.on && !embedded() ? p.pages.map((pg) => `<a class="btn btn-small" href="#/plugin/${encodeURIComponent(p.id)}/${encodeURIComponent(pg)}">${esc(pg.replace(/\.html$/, "").replace(/^index$/, "Open"))}</a>`).join("") : ""}</p>` : ""}
      </div>`).join("");
  };
  draw();
  wireSwitches(box);
  wirePickers(box);
  box.addEventListener("click", async (e) => {
    const item = e.target.closest("[data-plugin]");
    if (!item) return;
    const p = list.find((x) => x.id === item.dataset.plugin);
    try {
      const show = e.target.closest("[data-panel-show]");
      if (show) {
        await api.hidePluginPanel(p.id, show.dataset.panelShow, false);
        hidden = hidden.filter((h) => !(h.plugin === p.id && h.kind === show.dataset.panelShow));
        draw();
        toast("It will show on those screens again");
        return;
      }
      if (e.target.closest("[data-plugin-on]")) {
        const got = p.on ? await api.setMyPlugin(p.id, { on: false })
          : await withApproval(p, (approve) => api.setMyPlugin(p.id, approve ? { on: true, approve } : { on: true }));
        list = list.map((x) => (x.id === p.id ? got : x));
        await loadPlaylists();
        draw();
        refreshPluginActions();
        toast(got.on ? `${got.name} is on for you` : `${got.name} is off`);
      } else if (e.target.closest("[data-plugin-allow]")) {
        const approve = await confirmPermissions(p, p.wants, `Allow ${p.name}?`);
        if (!approve) return;
        const got = await api.setMyPlugin(p.id, { approve });
        list = list.map((x) => (x.id === p.id ? got : x));
        draw();
        toast(`${got.name} can now do what it asked`);
      } else if (e.target.closest("[data-plugin-drop]")) {
        await api.dropPlugin(p.id);
        list = list.filter((x) => x.id !== p.id);
        shopCache = null; // the store page shows it as not yours any more
        draw();
        refreshPluginActions();
        toast(`Removed ${p.name}. Your settings for it are kept if you install it again.`);
      } else if (e.target.closest("[data-plugin-save]")) {
        const got = await api.setMyPlugin(p.id, { values: readPluginForm(item, p.settings) });
        list = list.map((x) => (x.id === p.id ? got : x));
        draw();
        toast("Saved");
      }
    } catch (err) { toast(err.message); }
  });
}

// ---------- Admin → Plugins ----------

const when = (ts) => new Date(ts * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** Who a plugin on this server is for, in Admin: people who turned it on, a theme to pick, or everyone. */
const whoUses = (p) => p.personal ? `${plural(p.people, "person").replace("persons", "people")} turned it on`
  : p.theme ? "People pick it in Settings → Display" : "On for everyone once it’s on";

/** What happens after installing it. */
const nextStep = (p) => p.personal ? "People turn it on in Settings → Plugins."
  : p.theme ? "People pick it in Settings → Display." : "It’s on for everyone now.";

/** Install (or update) a store plugin, after saying what it uses. Resolves with Admin's plugin list, or null. */
async function installFlow(dialog, p) {
  const updating = !!(p.installed || p.source === "store");
  const done = await dialog({
    title: updating ? `Update ${p.name}?` : `Install ${p.name}?`,
    text: `${p.whatItUses ? `It uses: ${p.whatItUses} ` : ""}Its pages are sealed off and can only use what you approve. Its Python code runs on this server and was reviewed before it was listed.`,
    confirm: updating ? "Update" : "Install",
    submit: () => withApproval(p, (approve) => api.installPlugin(p.id, approve), `${updating ? "Update" : "Install"} ${p.name}?`),
  });
  if (!done) return null;
  const got = done.plugins?.find((x) => x.id === p.id);
  toast(updating ? `${p.name} is up to date` : `${p.name} is installed. ${got ? nextStep(got) : ""}`);
  refreshPluginActions();
  return done;
}

/** Remove a store plugin (asking whether its data goes too). Resolves with Admin's plugin list, or null. */
async function removeFlow(dialog, p) {
  let after = null;
  const v = await dialog({
    title: `Remove ${p.name}?`,
    text: "It stops for everyone on this server straight away.",
    fields: [{ name: "data", label: "Also delete its settings and data", type: "checkbox", hint: "Otherwise they’re kept, in case you install it again." }],
    confirm: "Remove", danger: true,
    submit: async (v) => { after = await api.removePlugin(p.id, v.data); return v; },
  });
  if (!v) return null;
  toast(`Removed ${p.name}`);
  refreshPluginActions();
  return after;
}

export function mountAdminPlugins(box, row, dialog) {
  let data = null;
  let updates = 0; // waiting in the store
  const draw = () => {
    if (!data) { box.innerHTML = `<p class="people-note">Loading…</p>`; return; }
    box.innerHTML = `
      ${row("Plugin store", `Plugins reviewed before they were listed. People install the ones they want for themselves; the server keeps one copy of each.${updates ? ` <b>${plural(updates, "update")} waiting.</b>` : ""}`,
        `<a class="btn btn-small btn-primary" href="#/store">Open the plugin store</a>`)}
      ${row("Let people install plugins from the store", "Each person installs the plugins they want for themselves; a plugin someone already has is ready straight away. Plugins that change things for everyone (lyrics, covers) are only ever installed by an admin.",
        `<button class="switch" type="button" role="switch" data-plugins-people aria-checked="${data.peopleInstall}" aria-label="Let people install plugins from the store"></button>`)}
      ${row("Install plugin updates by themselves", "Shelf looks at the store every six hours. Otherwise updates wait here for you.",
        `<button class="switch" type="button" role="switch" data-plugins-auto aria-checked="${data.autoUpdate}" aria-label="Install plugin updates by themselves"></button>`)}
      ${row("Developer mode", `Loads plugins from the <b>plugins-dev</b> folder in Shelf’s data folder, and reloads them when their files change. For building and trying your own plugins; they aren’t reviewed. Toolkit ${esc(data.toolkit)}.`,
        `<button class="switch" type="button" role="switch" data-plugins-dev aria-checked="${data.devMode}" aria-label="Developer mode"></button>`)}
      ${data.plugins.length ? `<div class="plugin-admin-head"><b>On this server</b><button class="btn btn-small" type="button" data-plugins-reload>Reload plugins</button></div>` : ""}
      ${data.plugins.map((p) => `
        <div class="plugin-item" data-plugin="${esc(p.id)}">
          ${pluginRow(p, `${esc(p.name)} <span class="tag tag-quiet">${esc(p.version)}${p.source === "dev" ? " · developer" : ""}</span>`,
            `${esc(p.summary)}${p.error ? `<br><b class="plugin-error">Couldn’t load: ${esc(p.error)}</b>` : ""}${p.offReason ? `<br><b class="plugin-error">${esc(p.offReason)}</b>` : ""}
             <br><span class="plugin-uses">${whoUses(p)}${p.whatItUses ? ` · It uses: ${esc(p.whatItUses)}` : ""}</span>${pluginPerms(p) ? `<br>${pluginPerms(p)}` : ""}`,
            p.error ? "" : `<button class="switch" type="button" role="switch" data-plugin-server aria-checked="${p.serverOn}" aria-label="${esc(p.name)} on this server"></button>`)}
          ${wantsRow(p)}
          ${p.source === "store" ? `<p class="plugin-pages">
            ${p.update ? `<button class="btn btn-small btn-primary" type="button" data-store-install="${esc(p.id)}">Update to ${esc(p.update)}</button>` : ""}
            <button class="btn btn-small" type="button" data-plugin-remove>Remove</button></p>` : ""}
          ${p.serverOn && p.serverSettings.length ? `<div class="plugin-form">${pluginForm(p.serverSettings, p.values, p.set)}
            <div class="plugin-actions"><button class="btn btn-primary" type="button" data-plugin-save>Save</button></div></div>` : ""}
          ${p.log.length ? `<details class="plugin-log"><summary>Log (${p.log.length})</summary><ul>${p.log.map((l) =>
            `<li class="log-${esc(l.level)}"><span>${esc(when(l.at))}</span> ${esc(l.message)}</li>`).join("")}</ul></details>` : ""}
        </div>`).join("")}`;
  };
  const load = async () => {
    data = await api.adminPlugins().catch(() => null) ?? data;
    updates = data?.plugins.filter((p) => p.update).length ?? 0;
    draw();
  };
  draw();
  load();
  wireSwitches(box);
  box.addEventListener("click", async (e) => {
    try {
      const inst = e.target.closest("[data-store-install]");
      if (inst) {
        const p = data.plugins.find((x) => x.id === inst.dataset.storeInstall);
        const done = await installFlow(dialog, { ...p, installed: p.version });
        if (done) { data = done; updates = data.plugins.filter((x) => x.update).length; draw(); }
        return;
      }
      if (e.target.closest("[data-plugins-people]")) { data = await api.pluginsPeopleInstall(!data.peopleInstall); draw(); return; }
      if (e.target.closest("[data-plugins-auto]")) { data = await api.pluginsAutoUpdate(!data.autoUpdate); draw(); return; }
      if (e.target.closest("[data-plugins-dev]")) { data = await api.pluginsDevMode(!data.devMode); draw(); return; }
      if (e.target.closest("[data-plugins-reload]")) { data = await api.pluginsReload(); draw(); toast("Plugins reloaded"); return; }
      const item = e.target.closest("[data-plugin]");
      if (!item) return;
      const p = data.plugins.find((x) => x.id === item.dataset.plugin);
      if (e.target.closest("[data-plugin-remove]")) {
        const after = await removeFlow(dialog, p);
        if (after) { data = after; draw(); }
      } else if (e.target.closest("[data-plugin-server]")) {
        const got = p.serverOn ? await api.setAdminPlugin(p.id, { on: false })
          : await withApproval(p, (approve) => api.setAdminPlugin(p.id, approve ? { on: true, approve } : { on: true }));
        data.plugins = data.plugins.map((x) => (x.id === p.id ? got : x));
        draw();
      } else if (e.target.closest("[data-plugin-allow]")) {
        const approve = await confirmPermissions(p, p.wants, `Allow ${p.name} on this server?`);
        if (!approve) return;
        const got = await api.setAdminPlugin(p.id, { approve });
        data.plugins = data.plugins.map((x) => (x.id === p.id ? got : x));
        draw();
        toast(`${got.name} can now do what it asked`);
      } else if (e.target.closest("[data-plugin-save]")) {
        const got = await api.setAdminPlugin(p.id, { values: readPluginForm(item, p.serverSettings) });
        data.plugins = data.plugins.map((x) => (x.id === p.id ? got : x));
        draw();
        toast("Saved");
      }
    } catch (err) { toast(err.message); }
  });
  return { refresh: load };
}

// ---------- the plugin store: its own page (#/store, #/store/<id>) ----------

let shopCache = null; // the store's list, kept while moving between the grid and a plugin
let shopAt = 0;

const fmtSize = (n) => !n ? "" : n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
const fmtDay = (d) => { const t = d && Date.parse(d); return t ? new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : ""; };

/** What can be done with a store plugin here, for this person: install it, update it (admins), or why not. */
function storeAction(p, big = false) {
  const cls = `btn ${big ? "" : "btn-small "}btn-primary`;
  if (p.developer) return `<span class="tag tag-quiet">Your developer copy is loaded</span>`;
  if (!p.fits) return `<span class="tag tag-quiet" title="It needs toolkit ${esc(p.needs)}">Needs a newer Shelf</span>`;
  if (p.update) return `<button class="${cls}" type="button" data-store-update="${esc(p.id)}">Update to ${esc(p.version)}</button>`;
  if (p.mine) return `<span class="tag">${p.everyone ? "On for everyone" : "Installed"}</span>`;
  if (p.everyone && !shopCache?.admin) return `<span class="tag tag-quiet" title="It changes things for everyone on this server">An admin installs this one</span>`;
  if (!shopCache?.mayInstall) return `<span class="tag tag-quiet" title="Your admin has turned off installing plugins">Ask your admin</span>`;
  return `<button class="${cls}" type="button" data-store-install="${esc(p.id)}">Install</button>`;
}

/** Install a plugin for yourself (the server's copy if someone already has it). */
async function getFlow(dialog, p) {
  const done = await dialog({
    title: `Install ${p.name}?`,
    text: `${p.whatItUses ? `It uses: ${p.whatItUses} ` : ""}Its pages are sealed off and can only use what you approve. Its Python code runs on this server and was reviewed before it was listed.`,
    confirm: "Install",
    submit: () => withApproval(p, (approve) => api.getPlugin(p.id, approve), `Install ${p.name}?`),
  });
  if (!done) return null;
  const got = done.plugins?.find((x) => x.id === p.id);
  toast(got?.theme ? `${p.name} is installed: pick it in Settings → Display.`
    : got?.everyone ? `${p.name} is installed, for everyone on this server.`
    : `${p.name} is installed. Set it up in Settings → Plugins.`);
  refreshPluginActions();
  return done;
}

const storeIcon = (p, size) => p.icon
  ? `<img class="store-icon" src="${esc(p.icon)}" alt="" width="${size}" height="${size}" loading="lazy" referrerpolicy="no-referrer" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'store-icon store-icon-letter',textContent:${JSON.stringify((p.name || "?")[0].toUpperCase())}}))">`
  : `<span class="store-icon store-icon-letter" style="width:${size}px;height:${size}px">${esc((p.name || "?")[0].toUpperCase())}</span>`;

const byline = (p) => `<span class="store-by">${p.authorAvatar ? `<img src="${esc(p.authorAvatar)}" alt="" width="18" height="18" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}${p.author ? `<span class="store-by-name">by ${esc(p.author)}</span>` : ""}${p.official ? ` <span class="tag store-official" title="Made by Shelf’s author">Official</span>` : ""}</span>`;

/** The plugin store page, for everyone: a grid to search and filter, or one plugin's details.
 * Each person installs plugins for themselves; admins also update and remove them for the server. */
export async function storeView(el, { id = null, dialog, admin }) {
  const stale = drawTicket();
  let filter = { words: "", tag: "", show: "all" };
  const load = async (fresh = false) => {
    shopCache = await api.storeList(fresh).catch((e) => ({ plugins: [], mayInstall: false,
      // a server older than this page has no store for everyone yet
      error: e.status === 404 ? "This server is running an older Shelf than this page: restart or update it to use the plugin store." : e.message }));
    shopAt = Date.now();
  };
  if (!shopCache || Date.now() - shopAt > 60_000) {
    el.innerHTML = `<div class="page"><header class="page-head"><h1 class="page-title">Plugin store</h1></header><p class="people-note">Looking at the plugin store…</p></div>`;
    await load();
    if (stale()) return null; // another page opened while this one loaded
  }

  const grid = () => {
    const all = shopCache.plugins;
    const tags = [...new Set(all.flatMap((p) => p.tags || []))].sort();
    const w = filter.words.trim().toLowerCase();
    const shown = all.filter((p) => (!filter.tag || p.tags?.includes(filter.tag))
      && (filter.show === "all" || (filter.show === "installed" ? p.mine : p.update))
      && (!w || [p.name, p.summary, p.author, ...(p.tags || [])].join(" ").toLowerCase().includes(w)));
    const updates = all.filter((p) => p.update).length;
    el.innerHTML = `
      <div class="page store-page">
        <header class="page-head">
          <div><h1 class="page-title">Plugin store</h1>
            <p class="page-sub">Every plugin here was read and tested before it was listed. Install the ones you want: they’re yours, on every device${admin ? "" : ", and nobody else’s until they install them too"}.</p></div>
          <div class="store-head-actions">
            <a class="btn btn-small" href="#/settings?g=plugins">Your plugins</a>
            ${admin ? `<a class="btn btn-small" href="#/admin?g=plugins">On this server</a>
            <button class="btn btn-small" type="button" data-store-fresh>Check again</button>` : ""}
          </div>
        </header>
        ${shopCache.error ? `<p class="plugin-error">${esc(shopCache.error)}</p>` : ""}
        <div class="store-tools">
          <input class="text-input store-search" type="search" placeholder="Search plugins" aria-label="Search plugins" value="${esc(filter.words)}">
          <div class="chips" role="group" aria-label="Show">
            <button class="chip" type="button" data-store-show="all" aria-pressed="${filter.show === "all"}">All</button>
            <button class="chip" type="button" data-store-show="installed" aria-pressed="${filter.show === "installed"}">Yours</button>
            ${updates ? `<button class="chip" type="button" data-store-show="updates" aria-pressed="${filter.show === "updates"}">Updates (${updates})</button>` : ""}
          </div>
        </div>
        ${tags.length ? `<div class="chips store-tags" role="group" aria-label="Tags">${tags.map((t) =>
          `<button class="chip" type="button" data-store-tag="${esc(t)}" aria-pressed="${filter.tag === t}">${esc(t)}</button>`).join("")}</div>` : ""}
        ${!all.length && !shopCache.error ? `<p class="people-note">No plugins in the store yet.</p>` : ""}
        ${all.length && !shown.length ? `<p class="people-note">No plugins match.</p>` : ""}
        <div class="store-grid">${shown.map((p) => `
          <article class="store-card" data-store-open="${esc(p.id)}" tabindex="0" aria-label="${esc(p.name)}">
            <div class="store-card-top">${storeIcon(p, 56)}
              <div><h3>${esc(p.name)}</h3>${byline(p)}</div></div>
            <p class="store-summary">${esc(p.summary)}</p>
            ${pluginTags(p)}
            <div class="store-card-foot"><span class="store-version">${esc(p.version)}</span>${storeAction(p)}</div>
          </article>`).join("")}</div>
      </div>`;
    const search = el.querySelector(".store-search");
    search.addEventListener("input", () => {
      filter.words = search.value;
      const at = search.selectionStart;
      grid();
      const again = el.querySelector(".store-search");
      again.focus();
      again.setSelectionRange(at, at);
    });
  };

  const detail = (p) => {
    el.innerHTML = `
      <div class="page store-page store-detail">
        <a class="back-link" href="#/store"><svg><use href="#i-back"/></svg>Plugin store</a>
        <header class="store-detail-head">
          ${storeIcon(p, 112)}
          <div>
            <h1 class="page-title">${esc(p.name)}</h1>
            <p class="page-sub">${byline(p)}</p>
            <div class="store-detail-do">${storeAction(p, true)}
              ${p.mine && !p.everyone && !p.developer ? `<button class="btn" type="button" data-store-drop="${esc(p.id)}">Remove</button>` : ""}
              ${admin && p.installed && !p.developer ? `<button class="btn" type="button" data-store-remove="${esc(p.id)}">Remove from the server</button>` : ""}
              ${p.homepage ? `<a class="btn" href="${esc(p.homepage)}" target="_blank" rel="noopener">Its homepage</a>` : ""}</div>
          </div>
        </header>
        <p class="store-detail-summary">${esc(p.summary)}</p>
        ${pluginTags(p)}
        <dl class="store-facts">
          ${p.whatItUses ? `<dt>What it uses</dt><dd>${esc(p.whatItUses)}</dd>` : ""}
          ${p.permissions?.length ? `<dt>It can</dt><dd>${p.permissions.map((x) => esc(x.text)).join(" · ")}</dd>` : ""}
          ${p.settings?.length ? `<dt>What each person sets</dt><dd>${p.settings.map(esc).join(" · ")}</dd>` : ""}
          ${p.serverSettings?.length ? `<dt>What you set for the server</dt><dd>${p.serverSettings.map(esc).join(" · ")}</dd>` : ""}
          ${p.installed && !p.mine ? `<dt>On this server</dt><dd>Someone here has it already, so installing it is instant.</dd>` : ""}
          <dt>Version</dt><dd>${esc(p.version)}${p.installed && p.installed !== p.version ? ` (this server has ${esc(p.installed)})` : ""}${p.published ? `, ${esc(fmtDay(p.published))}` : ""}${p.size ? ` · ${esc(fmtSize(p.size))}` : ""}</dd>
          ${!p.fits ? `<dt>Needs</dt><dd>A newer Shelf (toolkit ${esc(p.needs)})</dd>` : ""}
        </dl>
        <p class="people-note">Its pages are sealed off and can only use what you approve. Its Python code runs on this server and was reviewed before it was listed.</p>
      </div>`;
  };

  const draw = () => {
    const p = id && shopCache.plugins.find((x) => x.id === id);
    if (id && !p) {
      el.innerHTML = `<div class="page"><a class="back-link" href="#/store"><svg><use href="#i-back"/></svg>Plugin store</a>
        <p class="people-note">That plugin isn’t in the store${shopCache.error ? " (the store can’t be reached right now)" : ""}.</p></div>`;
    } else if (p) detail(p);
    else grid();
  };
  draw();

  el.onclick = async (e) => {
    try {
      if (e.target.closest("[data-store-fresh]")) { await load(true); draw(); toast("The store is up to date"); return; }
      const show = e.target.closest("[data-store-show]");
      if (show) { filter.show = show.dataset.storeShow; grid(); return; }
      const tag = e.target.closest("[data-store-tag]");
      if (tag) { filter.tag = filter.tag === tag.dataset.storeTag ? "" : tag.dataset.storeTag; grid(); return; }
      const inst = e.target.closest("[data-store-install]");
      if (inst) {
        const p = shopCache.plugins.find((x) => x.id === inst.dataset.storeInstall);
        const done = p && await getFlow(dialog, p);
        if (done) { shopCache = done; shopAt = Date.now(); draw(); }
        return;
      }
      const upd = e.target.closest("[data-store-update]");
      if (upd) {
        const p = shopCache.plugins.find((x) => x.id === upd.dataset.storeUpdate);
        if (p && await installFlow(dialog, p)) { await load(); draw(); }
        return;
      }
      const drop = e.target.closest("[data-store-drop]");
      if (drop) {
        const p = shopCache.plugins.find((x) => x.id === drop.dataset.storeDrop);
        shopCache = await api.dropPlugin(p.id);
        shopAt = Date.now();
        refreshPluginActions();
        draw();
        toast(`Removed ${p.name}. Your settings for it are kept if you install it again.`);
        return;
      }
      const rm = e.target.closest("[data-store-remove]");
      if (rm) {
        const p = shopCache.plugins.find((x) => x.id === rm.dataset.storeRemove);
        if (p && await removeFlow(dialog, p)) { await load(); draw(); }
        return;
      }
      const card = e.target.closest("[data-store-open]");
      if (card && !e.target.closest("a, button")) location.hash = `#/store/${encodeURIComponent(card.dataset.storeOpen)}`;
    } catch (err) { toast(err.message); }
  };
  el.onkeydown = (e) => {
    const card = e.target.closest?.("[data-store-open]");
    if (card && (e.key === "Enter" || e.key === " ") && e.target === card) {
      e.preventDefault();
      location.hash = `#/store/${encodeURIComponent(card.dataset.storeOpen)}`;
    }
  };
  return () => { el.onclick = null; el.onkeydown = null; }; // the page area is shared: leave it as found
}

// ---------- a plugin's page, inside the app ----------

/** A plugin's page, sealed (js/bridge.js). Returns what closes it when the person goes elsewhere. */
export function pluginPageView(el, id, page) {
  if (embedded()) { // the Android app's own settings, embedded: its player never starts here, so the page opens in the app
    el.innerHTML = `<div class="page"><div class="empty"><strong>Open this in the app</strong>A plugin's pages open from Settings → Plugins in the Shelf app.</div></div>`;
    return () => {};
  }
  el.innerHTML = `<div class="page plugin-page"></div>`;
  const box = el.firstElementChild;
  let gone = false, mounted = null;
  mountPluginFrame(box, { plugin: id, page, slot: "page" }).then((m) => {
    if (gone) m.destroy();
    else mounted = m;
  }, (err) => {
    if (!gone) box.innerHTML = `<div class="empty"><strong>Couldn’t open this page</strong>${esc(err.message)}. <a href="#/settings" style="text-decoration:underline">Settings → Plugins</a></div>`;
  });
  return () => { gone = true; mounted?.destroy(); };
}

// ---------- menu actions ----------

const KINDS = ["song", "album", "playlist", "artist"];
const actions = Object.fromEntries(KINDS.map((k) => [k, []]));

let asking = Promise.resolve();  // the latest refreshPluginActions: a page opened straight after sign-in waits for it
let screenKinds = new Set();   // pages a plugin wants to hear about when they open (toolkit 1.3)
let generation = 0;            // bumped on sign-out: answers to an older refresh are dropped

/** Ask which plugin entries this person's menus have (at sign-in, every minute, and after Settings changes). */
export async function refreshPluginActions() {
  const gen = generation;
  asking = Promise.all([
    ...KINDS.map(async (k) => { const got = await api.pluginActions(k).catch(() => []); if (gen === generation) actions[k] = got; }),
    api.pluginScreens().then((r) => r?.on ?? [], () => []).then((on) => { if (gen === generation) screenKinds = new Set(on); }),
    refreshSidebar(),
  ]);
  await asking;
}

let lastScreen = null; // { key, promise }: the answer for the page that just opened

const KIND_WORDS = { album: "albums", playlist: "playlists", artist: "artists", now_playing: "Now Playing" };

/** An album, playlist or artist page just opened: play an overlay a plugin answers with. Shelf
 *  only asks when one of this person's plugins wants that kind of page, and plays it only if the
 *  person is still on that page and Shelf is on screen. Returns what the answer holds for the page's
 *  panels, as a promise of the list (empty when none). */
export function pluginScreenOpened(route) {
  const body = route.name === "artist" ? { name: route.artist } : { id: route.id };
  const at = location.hash;
  const promise = asking.then(() => screenKinds.has(route.name) ? api.pluginScreenOpened(route.name, body) : null).then((r) => {
    if (r?.overlay && location.hash === at && document.visibilityState === "visible") showOverlay({ plugin: r.plugin, page: r.overlay });
    return r?.panels ?? [];
  }, () => []);
  lastScreen = { key: at.split("?")[0], promise };
  return promise;
}

/** The panels for the page on screen: from the answer to its opening, or asked for now. */
export function pluginPanelsFor(route) {
  const key = location.hash.split("?")[0];
  if (lastScreen?.key === key) return lastScreen.promise;
  const body = route.name === "artist" ? { name: route.artist } : { id: route.id };
  return asking.then(() => screenKinds.has(route.name) ? api.pluginScreenOpened(route.name, body) : null).then((r) => r?.panels ?? [], () => []);
}

/** The panels for Now Playing. */
export function nowPlayingPanels() {
  return asking.then(() => screenKinds.has("now_playing") ? api.pluginScreenOpened("now_playing") : null).then((r) => r?.panels ?? [], () => []);
}

/** "Name · Title": the plugin's name, then the panel's heading when it says something else. */
const panelName = (p) => {
  const name = p.pluginName || p.plugin, title = p.title || "";
  return !title || title === name ? name : p.pluginName ? `${name} · ${title}` : title;
};

/** Put a screen's panels (the server's answer, at most three) in `el`. Each is mounted when it is
 *  scrolled into view. `item` is what the screen is about ({id}, {name}, or the playing song).
 *  Returns what takes them all away. */
export function renderPanels(el, panels, { kind, item, player }) {
  el.innerHTML = "";
  const live = new Set(); // mounted frames' handles
  const watchers = [];
  let gone = false;
  for (const p of panels.slice(0, 3)) {
    const box = document.createElement("section");
    box.className = "plugin-panel";
    box.dataset.plugin = p.plugin;
    box.innerHTML = `<header class="plugin-panel-head"><h3>${esc(panelName(p))}</h3>
      <button class="icon-btn" type="button" data-panel-menu aria-label="Options for ${esc(panelName(p))}" aria-haspopup="menu"><svg><use href="#i-more"/></svg></button></header>
      <div class="plugin-panel-body"></div>`;
    el.append(box);
    const body = box.querySelector(".plugin-panel-body");
    let handle = null;
    box.querySelector("[data-panel-menu]").addEventListener("click", (e) => {
      e.stopPropagation();
      openMenu({ at: e.currentTarget, heading: panelName(p), items: Object.entries(KIND_WORDS).map(([k, words]) => ({
        label: `Hide on ${words}`, icon: "i-close",
        run: async () => {
          try {
            await api.hidePluginPanel(p.plugin, k, true);
            if (k === kind) {
              if (handle) { handle.destroy(); live.delete(handle); }
              box.remove();
              if (!el.children.length) el.hidden = true;
            }
            toast(`${panelName(p)} is hidden on ${words}. Settings → Plugins brings it back.`);
          } catch (err) { toast(err.message); }
        },
      })) });
    });
    const mount = () => {
      if (gone) return;
      box.classList.add("ready");
      mountPluginFrame(body, { plugin: p.plugin, page: p.page, slot: "panel", item, kind, adapter: webAdapter(player, privateSessionOf(settings)),
        onResize: (px) => { box.classList.toggle("empty", px === 0); } }).then((m) => {
        if (gone || !box.isConnected) m.destroy();
        else { handle = m; live.add(m); }
      }, (err) => { body.innerHTML = `<p class="plugin-left">${esc(err.message)}</p>`; });
    };
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) { io.disconnect(); mount(); }
    }, { rootMargin: "120px" });
    io.observe(box);
    watchers.push(io);
  }
  el.hidden = !el.children.length;
  return () => {
    gone = true;
    watchers.forEach((w) => w.disconnect());
    live.forEach((m) => m.destroy());
    live.clear();
    el.innerHTML = "";
  };
}

/** The panels on the album, playlist or artist page just drawn in `view`. Returns what takes them away. */
export function mountScreenPanels(view, route, player) {
  const el = view.querySelector(".plugin-panels");
  if (!el || !["album", "playlist", "artist"].includes(route.name)) return null;
  let off = null, closed = false;
  pluginPanelsFor(route).then((panels) => {
    if (closed || !el.isConnected || !panels.length) return;
    const item = route.name === "artist" ? { name: route.artist } : { id: route.id };
    off = renderPanels(el, panels, { kind: route.name, item, player });
  });
  return () => { closed = true; off?.(); };
}

/** The sidebar entries of this person's plugins, under the playlists. */
let sidebarHtml = "";

/** Draw the entries into every place that lists them (the library aside, and the phone Library tab). */
export function fillSidebars() {
  for (const box of document.querySelectorAll(".lib-plugins")) {
    box.innerHTML = sidebarHtml;
    box.hidden = !sidebarHtml;
  }
}

/** Forget this person's plugin entries (signing out, or another person signing in). */
export function clearPluginEntries() {
  generation++; // a refresh still on its way belongs to whoever was signed in
  sidebarHtml = "";
  screenKinds = new Set();
  for (const k of KINDS) actions[k] = [];
  lastScreen = null;
  fillSidebars();
}

export async function refreshSidebar() {
  const gen = generation;
  const list = await api.pluginSidebar().catch(() => null);
  if (!list || gen !== generation) return;
  sidebarHtml = list.map((e) => `<a class="lib-plugin" href="#/plugin/${encodeURIComponent(e.plugin)}/${esc(String(e.page).split("/").map(encodeURIComponent).join("/"))}" title="${esc(e.title)}">
    <svg><use href="#i-sparkle"/></svg><span>${esc(e.title)}</span></a>`).join("");
  fillSidebars();
}

/** The plugin entries for a menu: `target` is {id} (song, album, playlist) or {name} (artist). */
export function pluginMenuItems(kind, target, player) {
  const list = actions[kind] ?? [];
  if (!list.length) return [];
  return ["sep", ...list.map((a) => ({
    label: a.label, icon: "i-sparkle",
    run: async () => {
      try {
        const r = await api.runPluginAction(a.plugin, a.action, { on: kind, ...target });
        if (r.message) toast(r.message);
        if (r.songs?.length) player.playList(r.songs, 0, { context: { label: a.label, href: location.hash } });
        const open = r.open && (r.open.album != null ? `#/album/${r.open.album}`
          : r.open.playlist != null ? `#/playlist/${r.open.playlist}`
          : r.open.artist ? artistHref(r.open.artist) : null);
        if (open && location.hash !== open) location.hash = open;
        if (r.overlay) showOverlay({ plugin: a.plugin, page: r.overlay });
        else if (r.page) location.hash = `#/plugin/${encodeURIComponent(a.plugin)}/${r.page}`;
      } catch (err) { toast(err.message); }
    },
  }))];
}

// ---------- themes (chosen per device) ----------

const VARS = { tray: "--tray", sleeve: "--sleeve", ink: "--ink", ink2: "--ink-2", rule: "--rule", accent: "--cobalt", accent_ink: "--cobalt-ink" };
// The strip behind the panels (--base: top bar, gaps, player) follows the theme's page colour,
// a shade darker as Shelf's own is, so a theme never sits in Shelf's grey frame.
const block = (set) => Object.entries(set || {}).filter(([k]) => VARS[k]).map(([k, v]) => `${VARS[k]}: ${v};`).join(" ")
  + (set?.tray ? ` --base: color-mix(in srgb, ${set.tray} 88%, #000);` : "");

/** Use a plugin's theme on this device (null: Shelf's own colours). Kept, so it applies at once next time. */
export function applyPluginTheme(theme) {
  document.getElementById("plugin-theme")?.remove();
  document.getElementById("plugin-theme-css")?.remove();
  store.set("pluginThemeData", theme || null);
  if (!theme) return;
  const style = document.createElement("style");
  style.id = "plugin-theme";
  style.textContent = `:root { ${block(theme.light)} }
    @media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { ${block(theme.dark)} } }
    :root[data-theme="dark"] { ${block(theme.dark)} }`;
  document.head.append(style);
  if (theme.css) {
    const link = document.createElement("link");
    link.id = "plugin-theme-css";
    link.rel = "stylesheet";
    link.href = theme.css.replace(/^\//, "");
    document.head.append(link);
  }
}

/** At start: the kept theme straight away, then brought up to date (or dropped, if its plugin went off). */
export async function startPluginTheme() {
  const kept = store.get("pluginThemeData", null);
  if (!kept) return;
  applyPluginTheme(kept);
  const all = await api.pluginThemes().catch(() => null);
  if (all) applyPluginTheme(all.find((t) => t.plugin === kept.plugin) || null);
}
