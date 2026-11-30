// A submission from the store page's form, turned into a pull request on the store: the files
// go as one commit on <login>/<id>-<version> in the inbox fork, and the pull request comes from
// there, so submitted code never runs with the store's own permissions.

import { cleanFiles, readToml, checkIcon, checkTags, setTags, ID, VERSION } from './rules.js';
import { gh, GhError, installationToken, storeFile, INBOX_PERMISSIONS, STORE_PERMISSIONS } from './github.js';
import { openPulls, fromInbox, senderOf, pluginOf } from './queue.js';

export const OPEN_MAX = 3;
// Images and other non-text files each take one request to GitHub, and the Worker may make 50
// per call on Cloudflare's free plan (up to 26 go to everything else, replacing an older
// version's pull request included). Text goes inline.
export const MAX_BINARY_FILES = 24;
const NOTES_MAX = 4000;

export class SubmitError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

const no = (status, message) => { throw new SubmitError(status, message); };

// The file as text when it's UTF-8 (kept byte for byte, a BOM included), else null.
function asText(bytes) {
  try {
    const text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes);
    return text.includes('\u0000') ? null : text;
  } catch {
    return null;
  }
}

// The hidden lines come first (the store reads the first submitted-by line), then who sent it,
// then the developer's notes as a quote under a heading, so they can't pass for either. `<!--`
// in the notes is escaped as well.
function prBody(login, id, version, notes) {
  const said = String(notes ?? '').slice(0, NOTES_MAX).replace(/<!--/g, '&lt;!--').trim();
  const lines = [
    `<!-- submitted-by: ${login} -->`,
    `<!-- plugin: ${id} ${version} -->`,
    '',
    `Sent by @${login} through the store's form. Comments on the review show up here, and GitHub emails @${login} about them.`,
  ];
  if (said) lines.push('', 'Notes from the developer:', '', ...said.split(/\r?\n/).map(l => (l.trim() ? `> ${l}` : '>')));
  return lines.join('\n');
}

// body: {files: [{path, base64}], tags: [...], notes, agree: [true, true]}, from a signed-in
// `login`. Resolves to {number, url, updated}; throws SubmitError(status, sentence).
export async function submit(env, login, body) {
  body = body && typeof body === 'object' ? body : {};
  const { agree } = body;
  if (!Array.isArray(agree) || agree.length !== 2 || !agree.every(a => a === true)) {
    no(400, 'Tick both statements before sending.');
  }

  const clean = cleanFiles(body.files);
  if (clean.error) no(clean.tooBig ? 413 : 400, clean.error);
  const byPath = new Map(clean.files.map(f => [f.path, f]));

  const tomlFile = byPath.get('plugin.toml');
  if (!tomlFile) no(400, "There's no plugin.toml in the folder.");
  const tomlText = asText(tomlFile.bytes);
  if (tomlText === null) no(400, "plugin.toml isn't UTF-8 text.");
  const m = readToml(tomlText);
  for (const key of ['id', 'name', 'version']) if (!m[key]?.trim()) no(400, `plugin.toml needs ${key}.`);
  if (m.id !== clean.id) no(400, `The folder must be named after the plugin's id (${m.id.slice(0, 40)}).`);
  if (!ID.test(m.id)) no(400, `The id "${m.id}" must be lowercase letters, digits and dashes.`);
  if (!VERSION.test(m.version)) no(400, `The version in plugin.toml should be like 1.2.0 (it's "${m.version.slice(0, 40)}").`);

  const iconError = checkIcon(byPath.get('icon.png')?.bytes);
  if (iconError) no(400, `${iconError}.`);
  const picked = checkTags(body.tags === undefined ? m.tags ?? [] : body.tags);
  if (picked.error) no(400, picked.error);

  // The chosen tags go into plugin.toml, so the reviewed source, the zip and the listing agree.
  const files = clean.files.map(f => {
    const text = f.path === 'plugin.toml' ? setTags(tomlText, picked.tags) : asText(f.bytes);
    return { ...f, text };
  });
  const binary = files.filter(f => f.text === null).length;
  if (binary > MAX_BINARY_FILES) {
    no(413, `The folder has ${binary} images or other non-text files, and the form can send at most ${MAX_BINARY_FILES}: open a pull request on the store instead.`);
  }

  // Ownership and versions, from the store's public records.
  const [owners, index] = await Promise.all([
    storeFile(env, 'owners.json', {}),
    storeFile(env, 'index.json', { plugins: [] }),
  ]);
  const owner = owners && typeof owners[m.id] === 'string' ? owners[m.id] : null;
  if (owner && owner.toLowerCase() !== login.toLowerCase()) {
    no(403, `This plugin id belongs to @${owner}: only @${owner} can send new versions of it.`);
  }
  const listed = (Array.isArray(index?.plugins) ? index.plugins : []).find(p => p.id === m.id);
  if (listed?.versions?.some(v => v.version === m.version)) {
    no(409, `Version ${m.version} is already published: change \`version\` in plugin.toml.`);
  }

  // At most 3 waiting submissions per account, and one per id: an open one for another version of
  // this id is replaced by this one (so it doesn't count).
  const store = env.STORE_REPO;
  const inbox = env.INBOX_REPO;
  const storeToken = await installationToken(env, store, STORE_PERMISSIONS);
  const open = (await openPulls(storeToken, store)).filter(pr => fromInbox(env, pr));
  const branch = `${login}/${m.id}-${m.version}`;
  const mine = open.filter(pr => senderOf(env, pr)?.toLowerCase() === login.toLowerCase());
  const waiting = mine.filter(pr => pluginOf(env, pr)?.id !== m.id);
  if (waiting.length >= OPEN_MAX) {
    no(429, `You have ${waiting.length} submissions waiting for review: send this one once one of them is merged or closed.`);
  }
  const existing = open.find(pr => pr.head.ref === branch);
  const replaced = mine.filter(pr => pluginOf(env, pr)?.id === m.id && pr.head.ref !== branch);

  // One commit on the branch, starting from the store's main. The inbox is synced first so it
  // holds main's objects (a fork shares them anyway, so a failed sync isn't fatal by itself).
  const inboxToken = await installationToken(env, inbox, INBOX_PERMISSIONS);
  let stale = false;
  try {
    await gh(inboxToken, 'POST', `/repos/${inbox}/merge-upstream`, { branch: 'main' });
  } catch (e) {
    if (!(e instanceof GhError)) throw e;
    stale = true;
    console.error(`merge-upstream of ${inbox}: ${e.message}`);
  }
  const main = (await gh(storeToken, 'GET', `/repos/${store}/git/ref/heads/main`)).object.sha;
  const mainTree = (await gh(storeToken, 'GET', `/repos/${store}/git/commits/${main}`)).tree.sha;
  const entries = [];
  for (const f of files) {
    if (f.text !== null) {
      entries.push({ path: f.path, mode: '100644', type: 'blob', content: f.text });
    } else {
      const blob = await gh(inboxToken, 'POST', `/repos/${inbox}/git/blobs`, { content: f.base64, encoding: 'base64' });
      entries.push({ path: f.path, mode: '100644', type: 'blob', sha: blob.sha });
    }
  }
  // The plugin's folder as a tree of its own, then put in place of plugins/<id>/ whole, so files
  // a new version dropped don't linger from the published one.
  const folder = await gh(inboxToken, 'POST', `/repos/${inbox}/git/trees`, { tree: entries });
  const root = await gh(inboxToken, 'POST', `/repos/${inbox}/git/trees`, {
    base_tree: mainTree,
    tree: [{ path: `plugins/${m.id}`, mode: '040000', type: 'tree', sha: folder.sha }],
  });
  const name = m.name.replace(/\s+/g, ' ').trim().slice(0, 100);
  const title = listed ? `Update ${name} to ${m.version}` : `Add ${name} ${m.version}`;
  const commit = await gh(inboxToken, 'POST', `/repos/${inbox}/git/commits`, {
    message: `${title}\n\nSent by ${login} through the store's form.`,
    tree: root.sha,
    parents: [main],
  });
  try {
    try {
      await gh(inboxToken, 'POST', `/repos/${inbox}/git/refs`, { ref: `refs/heads/${branch}`, sha: commit.sha });
    } catch (e) {
      if (!(e instanceof GhError) || e.status !== 422) throw e;   // the branch is there from an earlier send
      await gh(inboxToken, 'PATCH', `/repos/${inbox}/git/refs/heads/${branch}`, { sha: commit.sha, force: true });
    }
  } catch (e) {
    // The inbox couldn't be synced, and now the branch can't be written: most likely the store's
    // main moved on (its workflow files, say) and the inbox hasn't caught up yet.
    if (stale && e instanceof GhError) {
      console.error(`branch ${branch} after a failed sync: ${e.message}`);
      no(502, "The store's inbox is out of date; try again in a few minutes.");
    }
    throw e;
  }

  // The pull request: a new one, or the open one for this branch brought up to date.
  const text = prBody(login, m.id, m.version, body.notes);
  const pr = existing
    ? await gh(storeToken, 'PATCH', `/repos/${store}/pulls/${existing.number}`, { title, body: text })
    : await gh(storeToken, 'POST', `/repos/${store}/pulls`, {
      title, head: `${inbox.split('/')[0]}:${branch}`, base: 'main', body: text,
      // GitHub's default (true) asks to let the store's maintainers push to the inbox's
      // branch; the inbox is an organisation's fork, so it refuses: "Fork collab can't be
      // granted by someone without permission". The service updates the branch itself.
      maintainer_can_modify: false,
    });
  try {
    await gh(storeToken, 'POST', `/repos/${store}/issues/${pr.number}/labels`, { labels: [listed ? 'update' : 'new plugin'] });
  } catch (e) {
    if (!(e instanceof GhError)) throw e;
    console.error(`label #${pr.number}: ${e.message}`);   // the pull request stands without it
  }
  // The sender's open one for another version of this id: closed, pointing at this one.
  for (const old of replaced) {
    try {
      await gh(storeToken, 'POST', `/repos/${store}/issues/${old.number}/comments`, { body: `Replaced by #${pr.number}` });
      await gh(storeToken, 'PATCH', `/repos/${store}/pulls/${old.number}`, { state: 'closed' });
      await gh(inboxToken, 'DELETE', `/repos/${inbox}/git/refs/heads/${old.head.ref}`);
    } catch (e) {
      if (!(e instanceof GhError)) throw e;
      console.error(`replacing #${old.number}: ${e.message}`);   // the new pull request stands
    }
  }
  return { number: pr.number, url: pr.html_url, updated: Boolean(existing) };
}
