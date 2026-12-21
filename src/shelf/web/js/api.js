// Thin fetch wrapper with a small cache so moving around the app is instant.
// Cached pages show immediately and refresh quietly in the background.
// A 401 anywhere sends the app back to the sign-in screen.
// With no connection, requests fail with status 0 and the app switches to offline mode:
// downloaded albums, playlists and Favourites still open, from what was saved with them.

import { keepForLater, offline } from "./offline.js";
import { unreachable } from "./unreachable.js";

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

export class ApiError extends Error {
  constructor(status, message, detail) { super(message); this.status = status; this.detail = detail; }
}

export let isOffline = false;

function setOffline(on) {
  if (on === isOffline) return;
  isOffline = on;
  document.body.classList.toggle("offline", on);
  window.dispatchEvent(new CustomEvent("connection-changed", { detail: { offline: on } }));
}

async function request(method, path, body, { signal } = {}) {
  let res;
  try {
    res = await fetch(`api/${path}`, {
      method,
      signal, // a request no longer wanted (a newer search) is called off
      credentials: "same-origin",
      // A Blob (a picture) goes as it is; anything else as JSON.
      headers: body ? { "Content-Type": body instanceof Blob ? body.type || "application/octet-stream" : "application/json" } : undefined,
      body: body ? (body instanceof Blob ? body : JSON.stringify(body)) : undefined,
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err; // called off, not offline
    setOffline(true);
    throw new ApiError(0, "You’re offline");
  }
  // A proxy or the phone itself may answer for an unreachable server; Shelf's own 502 says why
  // something it asked didn't answer (unreachable.js).
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    const text = await res.text().catch(() => "");
    if (unreachable(res.status, text)) {
      setOffline(true);
      throw new ApiError(0, "Can’t reach the server");
    }
    setOffline(false);
    throw new ApiError(res.status, JSON.parse(text).detail);
  }
  setOffline(false);
  if (res.status === 401 && path !== "login" && path !== "logout") {
    onUnauthorized();
    throw new ApiError(401, "Not signed in");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch { /* not JSON */ }
    const raw = detail; // kept whole: a 409 for a plugin says what needs approving
    // A request the server didn't understand (422) says why as a list: say it in words instead,
    // usually because the server is an older Shelf than this page.
    if (typeof detail !== "string") detail = res.status === 422 ? "The server didn’t understand this. It may need updating to the latest Shelf." : "Something went wrong on the server";
    throw new ApiError(res.status, detail, raw);
  }
  return res.json();
}

/** Offline: what was saved with a downloaded album, playlist or Favourites, if it was. */
function savedOr(err, key) {
  if (err.status === 0) {
    const data = offline.data(key);
    if (data) return structuredCloneSafe(data);
  }
  throw err;
}
const structuredCloneSafe = (x) => JSON.parse(JSON.stringify(x));

const cache = new Map(); // path -> { at, promise }

/** Stale-while-revalidate GET: returns cached data at once, refreshes it if older than maxAge. */
function cached(path, maxAge = 30_000) {
  const hit = cache.get(path);
  const now = Date.now();
  if (hit) {
    if (now - hit.at > maxAge) {
      const fresh = request("GET", path);
      fresh.then(() => cache.set(path, { at: Date.now(), promise: fresh }), () => {});
    }
    return hit.promise;
  }
  const promise = request("GET", path);
  cache.set(path, { at: now, promise });
  promise.catch(() => cache.delete(path));
  return promise;
}

export const isCached = (path) => cache.has(path);
export function invalidate(prefix = "") {
  for (const key of cache.keys()) if (key.startsWith(prefix)) cache.delete(key);
}

/** Playlist edits refresh every list of playlists on screen. */
const podcastsChanged = () => window.dispatchEvent(new CustomEvent("podcasts-changed"));

async function changed(promise) {
  const r = await promise;
  invalidate("playlists");
  window.dispatchEvent(new CustomEvent("playlists-changed"));
  return r;
}

/** Send the listens kept for later (the server just took one, so it's taking them again). */
const sendKeptPlays = () => offline.flushPlays((id, at, priv) => api.playedAt(id, at, priv)).catch(() => {});

export const api = {
  session: () => request("GET", "session"),
  login: (username, password) => request("POST", "login", { username, password }),
  setup: (username, password) => request("POST", "setup", { username, password }),
  changePassword: (current, next) => request("PUT", "me/password", { current, new: next }),
  users: () => request("GET", "users"),
  createUser: (body) => request("POST", "users", body),
  editUser: (id, body) => request("PATCH", `users/${id}`, body),
  signOutUser: (id) => request("POST", `users/${id}/signout`),
  deleteUser: (id) => request("DELETE", `users/${id}`),
  adminOverview: () => request("GET", "admin/overview"),
  adminPauses: () => request("GET", "admin/pauses"),
  tagSearch: (q, signal) => request("GET", `admin/tags/search?q=${encodeURIComponent(q)}`, undefined, { signal }),
  tagArtists: () => request("GET", "admin/tags/artists"),
  tagArtist: (name) => request("GET", `admin/tags/artist?name=${encodeURIComponent(name)}`),
  tagAlbum: (id) => request("GET", `admin/tags/album/${id}`),
  tagFill: () => request("GET", "admin/tags/musicbrainz"),
  tagFillSwitch: (on) => request("PUT", "admin/tags/musicbrainz", { on }),
  tagMusicBrainz: (id, release) => request("GET", `admin/tags/album/${id}/musicbrainz${release ? `?release=${encodeURIComponent(release)}` : ""}`),
  tagGenres: () => request("GET", "admin/tags/genres"),
  tagSaveAlbum: (id, body) => request("POST", `admin/tags/album/${id}`, body),
  tagRenamePreview: (name, to) => request("GET", `admin/tags/rename?name=${encodeURIComponent(name)}&to=${encodeURIComponent(to)}`),
  tagRename: (name, to) => request("POST", "admin/tags/rename", { name, to }),
  tagJob: () => request("GET", "admin/tags/job"),
  tagStageCover: (file) => request("POST", "admin/tags/cover", file),
  tagStageCoverMbid: (mbid) => request("POST", "admin/tags/cover/mbid", { mbid }),
  genres: () => request("GET", "me/genres"),
  words: (q) => request("GET", `words?q=${encodeURIComponent(q)}`),
  // New picks make today's mixes again (the server keys them by your picks).
  saveGenres: (picks) => request("PUT", "me/genres", { picks }).then((r) => { invalidate("mixes"); return r; }),
  genresAsked: () => request("POST", "me/genres/asked"),
  checkUpdate: () => request("POST", "admin/update/check"),
  updateServer: () => request("POST", "admin/update"),
  setWatchFolder: (path) => request("PATCH", "admin/watch", { path }),
  backUpNow: () => request("POST", "admin/backups"),
  libraryHealth: () => request("GET", "admin/health"),
  findMissingCovers: () => request("POST", "admin/covers/find-missing"),
  coverCandidates: (albumId) => request("GET", `admin/covers/${albumId}/candidates`),
  useCover: (albumId, mbid) => changed(request("POST", `admin/covers/${albumId}`, { mbid })),
  dropFoundCover: (albumId) => changed(request("DELETE", `admin/covers/${albumId}`)),
  listKeptCoversAgain: () => request("DELETE", "admin/covers-kept"),
  setBackupFolder: (folder) => request("PATCH", "admin/backups", { folder }),
  restoreBackup: (name) => request("POST", `admin/backups/${encodeURIComponent(name)}/restore`),
  setLastfmKeys: (key, secret) => request("PATCH", "admin/lastfm", { key, secret }),
  lastfmStart: () => request("POST", "me/lastfm/start"),
  lastfmFinish: () => request("POST", "me/lastfm/finish"),
  lastfmDisconnect: () => request("DELETE", "me/lastfm"),
  subsonic: () => request("GET", "me/subsonic"),
  subsonicOn: () => request("POST", "me/subsonic"),
  subsonicOff: () => request("DELETE", "me/subsonic"),
  apiKeys: () => request("GET", "me/apikeys"),
  newApiKey: (name) => request("POST", "me/apikeys", { name }),
  removeApiKey: (id) => request("DELETE", `me/apikeys/${id}`),
  autoUpdate: (enabled) => request("PATCH", "admin/update/auto", { enabled }),
  clearSignins: (address) => request("DELETE", `admin/signins${address ? `?address=${encodeURIComponent(address)}` : ""}`),
  logout: () => { invalidate(); return request("POST", "logout"); },
  library: () => request("GET", "library"),
  rescan: () => { invalidate(); return request("POST", "scan"); },
  setBackgroundWork: (mode) => request("PATCH", "admin/background", { mode }),
  home: () => request("GET", "home"),
  homeUsed: (row) => request("POST", "home/used", { row }),
  podcasts: () => request("GET", "podcasts"),
  podcast: (id) => request("GET", `podcasts/${id}`),
  podcastSearch: (q, { live = false } = {}) => request("GET", `podcasts/search?q=${encodeURIComponent(q)}${live ? "&live=1" : ""}`),
  previewPodcast: (feedUrl) => request("POST", "podcasts/preview", { feedUrl }),
  followPodcast: (feedUrl) => request("POST", "podcasts", { feedUrl }).then((r) => { podcastsChanged(); return r; }),
  unfollowPodcast: (id) => request("DELETE", `podcasts/${id}`).then((r) => { podcastsChanged(); return r; }),
  refreshPodcast: (id) => request("POST", `podcasts/${id}/refresh`),
  markEpisode: (eid, finished) => request("PUT", `podcasts/episodes/${eid}`, { finished }),
  saveEpisode: (eid, on) => request(on ? "PUT" : "DELETE", `podcasts/episodes/${eid}/saved`).then((r) => { podcastsChanged(); return r; }),
  savedEpisodes: () => request("GET", "podcasts/saved"),
  albums: (sort = "artist") => cached(`albums?sort=${encodeURIComponent(sort)}`),
  artistAlbums: (name) => cached(`albums?artist=${encodeURIComponent(name)}`),
  // Each track carries its album's loudness, for album-mode volume normalization.
  album: (id) => cached(`albums/${id}`, 120_000).then((a) => {
    for (const t of a.tracks) { t.albumLufs = a.albumLufs; t.albumPeak = a.albumPeak; }
    return a;
  }, (e) => savedOr(e, `album:${id}`)),
  albumCached: (id) => isCached(`albums/${id}`),
  artists: () => cached("artists"),
  search: (q) => request("GET", `search?q=${encodeURIComponent(q)}`),
  randomTracks: (artist) => request("GET", `tracks/random?limit=200${artist ? `&artist=${encodeURIComponent(artist)}` : ""}`),
  lyrics: (id) => cached(`tracks/${id}/lyrics`, 600_000),
  video: (id) => cached(`tracks/${id}/video`, 600_000),
  recommendations: (id, seed = 0, limit = 10) => request("GET", `playlists/${id}/recommendations?seed=${seed}&limit=${limit}`),
  artist: (name) => request("GET", `artist?name=${encodeURIComponent(name)}`),
  /** Follow (on) or unfollow an artist; the Library redraws to match. */
  followArtist: async (name, on) => {
    const r = await request(on ? "PUT" : "DELETE", `artist/follow?name=${encodeURIComponent(name)}`);
    invalidate("artists");
    window.dispatchEvent(new CustomEvent("follows-changed", { detail: { name, following: r.following } }));
    return r;
  },
  artistAbout: (name) => cached(`artist/about?name=${encodeURIComponent(name)}`, 3_600_000),
  artistVideos: (name) => cached(`artist/videos?name=${encodeURIComponent(name)}`, 3_600_000),
  playlists: () => cached("playlists", 5_000),
  playlist: (id) => request("GET", `playlists/${id}`).catch((e) => savedOr(e, `playlist:${id}`)),
  createPlaylist: (body = {}) => changed(request("POST", "playlists", body)),
  previewRules: (rules) => request("POST", "smart/preview", { rules }),
  parties: () => request("GET", "parties"),
  startParty: () => request("POST", "party"),
  endParty: () => request("DELETE", "party"),
  party: (host) => request("GET", `party/${host}`),
  joinParty: (host) => request("POST", `party/${host}/join`),
  leaveParty: (host) => request("POST", `party/${host}/leave`),
  partyAdd: (host, trackIds) => request("POST", `party/${host}/add`, { trackIds }),
  partySkip: (host) => request("POST", `party/${host}/skip`),
  stats: (period = "year") => request("GET", `stats?period=${encodeURIComponent(period)}&tz=${-new Date().getTimezoneOffset()}`),
  makePlaylist: (prompt, size = 30) => request("POST", "playlists/make", { prompt, size }),
  importPlaylists: (text, filename = "") => request("POST", "playlists/import", { text, filename }),
  editPlaylist: (id, body) => changed(request("PATCH", `playlists/${id}`, body)),
  deletePlaylist: (id) => changed(request("DELETE", `playlists/${id}`)),
  addToPlaylist: (id, trackIds, { suggested = false } = {}) => changed(request("POST", `playlists/${id}/tracks`, { trackIds, suggested })),
  /** `priv`: in a private session (still teaches your suggestions). */
  skipped: (id, priv) => request("POST", `tracks/${id}/skipped${priv ? "?private=1" : ""}`).catch(() => {}),
  makeShare: (kind, id, days) => request("POST", "shares", { kind, id, days }),
  myShares: () => request("GET", "shares"),
  stopShare: (token) => request("DELETE", `shares/${encodeURIComponent(token)}`),
  setSharing: (enabled) => request("PATCH", "admin/shares", { enabled }),
  adminSecure: () => request("GET", "admin/secure"),
  webhooks: () => request("GET", "admin/webhooks"),
  addWebhook: (body) => request("POST", "admin/webhooks", body),
  testWebhook: (id) => request("POST", `admin/webhooks/${id}/test`),
  removeWebhook: (id) => request("DELETE", `admin/webhooks/${id}`),
  setSecure: (url) => request("PUT", "admin/secure", { url }),
  setFunnel: (on) => request("POST", "admin/secure/tailscale", { on }),
  resumeAt: (id) => request("GET", `tracks/${id}/resume`),
  keepPlace: (id, position) => request("PUT", `tracks/${id}/resume`, { position: Math.max(0, position) }).catch(() => {}),
  removeFromPlaylist: (id, entryId) => changed(request("DELETE", `playlists/${id}/tracks/${entryId}`)),
  removeMissing: (id, missingId) => changed(request("DELETE", `playlists/${id}/missing/${missingId}`)),
  reorderPlaylist: (id, entryIds) => changed(request("PUT", `playlists/${id}/order`, { entryIds })),
  /** Autoplay: songs to follow `id`, matched to the songs you chose (`anchor`) and the ones
   * just played (`trail`), leaving out what's `queued`. */
  similar: (id, { anchor = [], trail = [], queued = [], limit = 10 } = {}) => request("GET",
    `tracks/${id}/similar?limit=${limit}&anchor=${anchor.join(",")}&trail=${trail.join(",")}&queued=${queued.join(",")}`),
  setTransition: (pid, entryId, setting) => {
    const { preset = "auto", ...parts } = typeof setting === "string" ? { preset: setting } : setting;
    return request("PUT", `playlists/${pid}/tracks/${entryId}/transition`, { style: preset, ...parts });
  },
  peaks: (id, start, end) => cached(`tracks/${id}/peaks?start=${start.toFixed(2)}&end=${end.toFixed(2)}`, 3_600_000),
  suggest: (trackIds, { exclude = [], seed = 0, limit = 10 } = {}) => request("POST", "suggest", { trackIds, exclude, seed, limit }),
  recentTracks: (limit = 50) => request("GET", `tracks/recent?limit=${limit}`),
  followPlaylist: (id) => changed(request("PUT", `playlists/${id}/follow`)),
  unfollowPlaylist: (id) => changed(request("DELETE", `playlists/${id}/follow`)),
  sharedPlaylists: () => request("GET", "playlists-shared"),
  activity: () => request("GET", "activity"),
  people: () => request("GET", "people"),
  plugins: () => request("GET", "plugins"),
  setMyPlugin: (id, body) => request("PUT", `plugins/${encodeURIComponent(id)}/me`, body),
  pluginRoute: (id, path) => request("GET", `plugins/${encodeURIComponent(id)}/${String(path).replace(/^\/+/, "")}`),
  adminPlugins: () => request("GET", "admin/plugins"),
  setAdminPlugin: (id, body) => request("PUT", `admin/plugins/${encodeURIComponent(id)}`, body),
  pluginsDevMode: (on) => request("PUT", "admin/plugins/dev-mode", { on }),
  pluginsReload: () => request("POST", "admin/plugins/reload"),
  pluginStore: (fresh = false) => request("GET", `admin/plugins/store${fresh ? "?fresh=1" : ""}`),
  installPlugin: (id, approve) => request("POST", `admin/plugins/store/${encodeURIComponent(id)}/install`, approve ? { approve } : undefined),
  removePlugin: (id, data) => request("DELETE", `admin/plugins/${encodeURIComponent(id)}${data ? "?data=1" : ""}`),
  pluginsAutoUpdate: (on) => request("PUT", "admin/plugins/store/auto-update", { on }),
  pluginsPeopleInstall: (on) => request("PUT", "admin/plugins/store/people", { on }),
  // The store for everyone: install for yourself (the server's copy reused), remove yours.
  storeList: (fresh = false) => request("GET", `plugins/store${fresh ? "?fresh=1" : ""}`),
  getPlugin: (id, approve) => request("POST", `plugins/store/${encodeURIComponent(id)}/install`, approve ? { approve } : undefined),
  dropPlugin: (id) => request("DELETE", `plugins/store/${encodeURIComponent(id)}/mine`),
  pluginActions: (on) => request("GET", `plugin-actions?on=${on}`),
  pluginScreens: () => request("GET", "plugin-screens"),
  pluginScreenOpened: (on, body) => request("POST", `plugin-screens/${on}`, body),
  pluginSidebar: () => request("GET", "plugin-sidebar"),
  pluginPanelsHidden: () => request("GET", "plugin-panels/hidden"),
  hidePluginPanel: (plugin, kind, hidden) => request("PUT", "plugin-panels/hidden", { plugin, kind, hidden }),
  runPluginAction: (plugin, action, body) => request("POST", `plugin-actions/${encodeURIComponent(plugin)}/${encodeURIComponent(action)}`, body),
  pluginThemes: () => request("GET", "plugin-themes"),
  profile: (id) => request("GET", `profile/${id}`),
  blend: (id) => request("GET", `blend/${id}`),
  editMe: (body) => request("PATCH", "me", body),
  releases: () => cached("releases", 300_000),
  requests: () => request("GET", "requests"),
  addRequest: (body) => request("POST", "requests", body),
  requestLookup: (params) => request("GET", `requests/lookup?${new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== ""))}`),
  removeRequest: (id) => request("DELETE", `requests/${id}`),
  resolveRequest: (id, status) => request("PATCH", `requests/${id}`, { status }),
  checkReleases: () => { invalidate("releases"); return request("POST", "releases/check"); },
  cd: () => request("GET", "cd"),
  cdRead: () => request("POST", "cd/read"),
  cdRip: (body) => request("POST", "cd/rip", body),
  cdCancel: () => request("POST", "cd/cancel"),
  cdEject: () => request("POST", "cd/eject"),
  djNext: (body) => request("POST", "dj/next", body),
  djLink: (body) => request("POST", "dj/link", body),
  djPrepare: (body) => request("POST", "dj/prepare", body),
  djRequest: (body) => request("POST", "dj/request", body),
  djFeedback: (body) => request("POST", "dj/feedback", body),
  djInstall: (model) => request("POST", `dj/builtin/${model}`),
  djNatural: () => request("POST", "dj/natural"),
  djRemove: (model) => request("DELETE", `dj/builtin/${model}`),
  adminCrowd: () => request("GET", "admin/crowd"),
  editAdminCrowd: (body) => request("PATCH", "admin/crowd", body),
  djSettings: () => request("GET", "dj/settings"),
  editDjSettings: (body) => request("PATCH", "dj/settings", body),
  djSample: () => request("POST", "dj/sample"),
  mixes: () => request("GET", "mixes"),
  mix: (key) => request("GET", `mixes/${encodeURIComponent(key)}`),
  browse: () => request("GET", "browse"),
  browsePage: (genre, decade) => request("GET", `browse/page?${new URLSearchParams({ ...(genre ? { genre } : {}), ...(decade ? { decade } : {}) })}`),
  radio: (kind, value) => request("GET", `radio?${kind}=${encodeURIComponent(value)}`),
  likes: () => request("GET", "likes").catch((e) => savedOr(e, "liked")),
  folders: () => request("GET", "folders"),
  browseFolders: (path) => request("GET", `folders/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`),
  addFolder: (path, replace = null) => { invalidate(); return request("POST", "folders", { path, replace }); },
  removeFolder: (path) => { invalidate(); return request("DELETE", `folders?path=${encodeURIComponent(path)}`); },
  likedIds: () => request("GET", "likes/ids"),
  like: (id) => request("PUT", `likes/${id}`),
  unlike: (id) => request("DELETE", `likes/${id}`),
  clearHistory: () => request("DELETE", "history"),
  storage: () => request("GET", "storage"),
  clearStorage: () => request("POST", "storage/clear"),
  // A listen that couldn't be sent (offline, or trouble on the way) is kept and sent later, with
  // when it happened; only the server's "no" for good (keepForLater) lets it go.
  /** `priv`: in a private session: counts for you, hidden from others, not scrobbled. */
  played: (id, priv) => request("POST", `tracks/${id}/played${priv ? "?private=1" : ""}`)
    .then((r) => { sendKeptPlays(); return r; }, (e) => { if (keepForLater(e)) return offline.queuePlay(id, priv); }),
  playedAt: (id, at, priv) => request("POST", `tracks/${id}/played?at=${at}${priv ? "&private=1" : ""}`),
  streamUrl: (id, q) => `api/tracks/${id}/stream?q=${q}`,
};
