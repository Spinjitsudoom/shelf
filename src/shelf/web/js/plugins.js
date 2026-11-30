// Plugins in the web app: what they add to Home and search (songs, albums, artists, playlists
// or cards), their settings forms (each person's in Settings, the server's in Admin), and their
// pages, shown inside the app at #/plugin/<id>/<page>.

import { api } from "./api.js";
import { caseHtml, esc, fallbackColor, playlistCover, plural, store, toast } from "./util.js";
import { albumCard, artistHref, personDisc } from "./views.js";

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

/** A plugin's settings form, in Settings' style. `have`: secrets that already have a value. */
export function pluginForm(fields, values = {}, have = {}) {
  return fields.map((f) => {
    const id = `pf-${f.key}`;
    const v = values[f.key];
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
    out[f.key] = f.type === "switch" ? c.getAttribute("aria-checked") === "true" : f.type === "number" ? (c.value === "" ? null : Number(c.value)) : c.value;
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
  const comingSoon = row("Plugins", "No plugins on this server yet. Plugins add new things to Shelf: your admin installs them from the Shelf plugin store (Admin → Plugins), then you turn on and set up the ones you want, on every device.", "");
  const draw = () => {
    box.innerHTML = !list.length ? comingSoon : list.map((p) => `
      <div class="plugin-item" data-plugin="${esc(p.id)}">
        ${pluginRow(p, `${esc(p.name)}`, `${esc(p.summary)}${p.whatItUses ? `<br><span class="plugin-uses">It uses: ${esc(p.whatItUses)}</span>` : ""}`,
          p.personal ? `<button class="switch" type="button" role="switch" data-plugin-on aria-checked="${p.on}" aria-label="Use ${esc(p.name)}"></button>`
            : p.theme ? `<a class="btn btn-small" href="#/settings?g=display">Pick it in Display</a>` : `<span class="tag">On for everyone</span>`)}
        ${p.on && p.settings.length ? `<div class="plugin-form">${pluginForm(p.settings, p.values, p.set)}
          <div class="plugin-actions"><button class="btn btn-primary" type="button" data-plugin-save>Save</button></div></div>` : ""}
        ${p.on && p.pages.length ? `<p class="plugin-pages">${p.pages.map((pg) => `<a class="btn btn-small" href="#/plugin/${encodeURIComponent(p.id)}/${encodeURIComponent(pg)}">${esc(pg.replace(/\.html$/, "").replace(/^index$/, "Open"))}</a>`).join("")}</p>` : ""}
      </div>`).join("");
  };
  draw();
  wireSwitches(box);
  box.addEventListener("click", async (e) => {
    const item = e.target.closest("[data-plugin]");
    if (!item) return;
    const p = list.find((x) => x.id === item.dataset.plugin);
    try {
      if (e.target.closest("[data-plugin-on]")) {
        const got = await api.setMyPlugin(p.id, { on: !p.on });
        list = list.map((x) => (x.id === p.id ? got : x));
        draw();
        refreshPluginActions();
        toast(got.on ? `${got.name} is on for you` : `${got.name} is off`);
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

export function mountAdminPlugins(box, row, dialog) {
  let data = null;
  let shop = null; // the store's list: {plugins, error, checkedAt}
  const storeHtml = () => {
    if (!shop) return `<p class="people-note">Looking at the plugin store…</p>`;
    const button = (p) => {
      if (p.developer) return `<span class="tag tag-quiet">Your developer copy</span>`;
      if (!p.fits) return `<span class="tag tag-quiet" title="It needs toolkit ${esc(p.needs)}">Needs a newer Shelf</span>`;
      if (p.update) return `<button class="btn btn-small btn-primary" type="button" data-store-install="${esc(p.id)}">Update to ${esc(p.version)}</button>`;
      if (p.installed) return `<span class="tag tag-quiet">Installed</span>`;
      return `<button class="btn btn-small btn-primary" type="button" data-store-install="${esc(p.id)}">Install</button>`;
    };
    return `
      ${shop.error ? `<p class="plugin-error">${esc(shop.error)}</p>` : ""}
      ${!shop.plugins.length && !shop.error ? `<p class="people-note">No plugins in the store yet.</p>` : ""}
      <div class="plugin-store">${shop.plugins.map((p) => `
        <div class="plugin-store-item">
          <div class="plugin-store-top">
            ${pluginIcon(p)}
            <div class="plugin-store-text">
              <b>${esc(p.name)}</b> <span class="tag tag-quiet">${esc(p.version)}</span>
              <small>${p.author ? `by ${esc(p.author)}` : ""}${p.homepage ? ` · <a href="${esc(p.homepage)}" target="_blank" rel="noopener">More</a>` : ""}</small>
              <p>${esc(p.summary)}</p>
              ${pluginTags(p)}
              ${p.whatItUses ? `<p class="plugin-uses">It uses: ${esc(p.whatItUses)}</p>` : ""}
            </div>
          </div>
          <div class="plugin-store-do">${button(p)}</div>
        </div>`).join("")}</div>`;
  };
  const draw = () => {
    if (!data) { box.innerHTML = `<p class="people-note">Loading…</p>`; return; }
    box.innerHTML = `
      ${row("Plugin store", "Every plugin here was reviewed before it was listed. Installing one adds it to this server; each person then turns on and sets up the ones they want.",
        `<button class="btn btn-small" type="button" data-store-fresh>Check again</button>`)}
      ${storeHtml()}
      ${row("Install plugin updates by themselves", "Shelf looks at the store every six hours. Otherwise updates wait here for you.",
        `<button class="switch" type="button" role="switch" data-plugins-auto aria-checked="${data.autoUpdate}" aria-label="Install plugin updates by themselves"></button>`)}
      ${row("Developer mode", `Loads plugins from the <b>plugins-dev</b> folder in Shelf’s data folder, and reloads them when their files change. For building and trying your own plugins; they aren’t reviewed. Toolkit ${esc(data.toolkit)}.`,
        `<button class="switch" type="button" role="switch" data-plugins-dev aria-checked="${data.devMode}" aria-label="Developer mode"></button>`)}
      ${data.plugins.length ? `<div class="plugin-admin-head"><b>On this server</b><button class="btn btn-small" type="button" data-plugins-reload>Reload plugins</button></div>` : ""}
      ${data.plugins.map((p) => `
        <div class="plugin-item" data-plugin="${esc(p.id)}">
          ${pluginRow(p, `${esc(p.name)} <span class="tag tag-quiet">${esc(p.version)}${p.source === "dev" ? " · developer" : ""}</span>`,
            `${esc(p.summary)}${p.error ? `<br><b class="plugin-error">Couldn’t load: ${esc(p.error)}</b>` : ""}${p.offReason ? `<br><b class="plugin-error">${esc(p.offReason)}</b>` : ""}
             <br><span class="plugin-uses">${whoUses(p)}${p.whatItUses ? ` · It uses: ${esc(p.whatItUses)}` : ""}</span>`,
            p.error ? "" : `<button class="switch" type="button" role="switch" data-plugin-server aria-checked="${p.serverOn}" aria-label="${esc(p.name)} on this server"></button>`)}
          ${p.source === "store" ? `<p class="plugin-pages">
            ${p.update ? `<button class="btn btn-small btn-primary" type="button" data-store-install="${esc(p.id)}">Update to ${esc(p.update)}</button>` : ""}
            <button class="btn btn-small" type="button" data-plugin-remove>Remove</button></p>` : ""}
          ${p.serverOn && p.serverSettings.length ? `<div class="plugin-form">${pluginForm(p.serverSettings, p.values, p.set)}
            <div class="plugin-actions"><button class="btn btn-primary" type="button" data-plugin-save>Save</button></div></div>` : ""}
          ${p.log.length ? `<details class="plugin-log"><summary>Log (${p.log.length})</summary><ul>${p.log.map((l) =>
            `<li class="log-${esc(l.level)}"><span>${esc(when(l.at))}</span> ${esc(l.message)}</li>`).join("")}</ul></details>` : ""}
        </div>`).join("")}`;
  };
  const load = async () => { data = await api.adminPlugins().catch(() => null) ?? data; draw(); };
  const loadStore = async (fresh = false) => { shop = await api.pluginStore(fresh).catch((e) => ({ plugins: [], error: e.message })); draw(); };
  const install = async (id) => {
    const p = shop?.plugins.find((x) => x.id === id) ?? data.plugins.find((x) => x.id === id);
    const updating = !!(p?.installed || p?.source === "store");
    const done = await dialog({
      title: updating ? `Update ${p?.name ?? id}?` : `Install ${p?.name ?? id}?`,
      text: `${p?.whatItUses ? `It uses: ${p.whatItUses} ` : ""}Plugins run on this server with the same access as Shelf itself; every plugin in the store was reviewed before it was listed.`,
      confirm: updating ? "Update" : "Install",
      submit: () => api.installPlugin(id),
    });
    if (!done) return;
    data = done;
    const got = done.plugins?.find((x) => x.id === id);
    toast(updating ? `${p?.name ?? id} is up to date` : `${p?.name ?? id} is installed. ${got ? nextStep(got) : ""}`);
    refreshPluginActions();
    await loadStore();
  };
  const remove = async (p) => {
    const v = await dialog({
      title: `Remove ${p.name}?`,
      text: "It stops for everyone on this server straight away.",
      fields: [{ name: "data", label: "Also delete its settings and data", type: "checkbox", hint: "Otherwise they’re kept, in case you install it again." }],
      confirm: "Remove", danger: true,
      submit: async (v) => { data = await api.removePlugin(p.id, v.data); return v; },
    });
    if (!v) return;
    draw();
    toast(`Removed ${p.name}`);
    refreshPluginActions();
    loadStore();
  };
  draw();
  load();
  loadStore();
  wireSwitches(box);
  box.addEventListener("click", async (e) => {
    try {
      if (e.target.closest("[data-store-fresh]")) { shop = null; draw(); await loadStore(true); await load(); return; }
      const inst = e.target.closest("[data-store-install]");
      if (inst) { await install(inst.dataset.storeInstall); return; }
      if (e.target.closest("[data-plugins-auto]")) { data = await api.pluginsAutoUpdate(!data.autoUpdate); draw(); return; }
      if (e.target.closest("[data-plugins-dev]")) { data = await api.pluginsDevMode(!data.devMode); draw(); return; }
      if (e.target.closest("[data-plugins-reload]")) { data = await api.pluginsReload(); draw(); toast("Plugins reloaded"); return; }
      const item = e.target.closest("[data-plugin]");
      if (!item) return;
      const p = data.plugins.find((x) => x.id === item.dataset.plugin);
      if (e.target.closest("[data-plugin-remove]")) {
        await remove(p);
      } else if (e.target.closest("[data-plugin-server]")) {
        const got = await api.setAdminPlugin(p.id, { on: !p.serverOn });
        data.plugins = data.plugins.map((x) => (x.id === p.id ? got : x));
        draw();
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

// ---------- a plugin's page, inside the app ----------

export function pluginPageView(el, id, page) {
  el.innerHTML = `
    <div class="page plugin-page">
      <iframe class="plugin-frame" src="/plugins/${encodeURIComponent(id)}/${page.split("/").map(encodeURIComponent).join("/")}"
        title="${esc(id)}" referrerpolicy="same-origin"></iframe>
    </div>`;
}

// ---------- menu actions ----------

const KINDS = ["song", "album", "playlist", "artist"];
const actions = Object.fromEntries(KINDS.map((k) => [k, []]));

/** Ask which plugin entries this person's menus have (at sign-in, every minute, and after Settings changes). */
export async function refreshPluginActions() {
  await Promise.all(KINDS.map(async (k) => { actions[k] = await api.pluginActions(k).catch(() => []); }));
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
        if (r.page) location.hash = `#/plugin/${encodeURIComponent(a.plugin)}/${r.page}`;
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
