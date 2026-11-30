import test, { before } from 'node:test';
import assert from 'node:assert/strict';
import { submit, SubmitError } from '../src/submit.js';
import { fakeFetch, useFetch, rsaKey, baseEnv, tokenRoutes, b64, png, STORE, INBOX, RAW } from './helpers.js';

let env;
before(async () => { env = baseEnv((await rsaKey()).pem); });

const TOML = 'id = "lastfm-scrobbler"\nname = "Last.fm scrobbler"\nversion = "1.0.0"\nauthor = "Marlow"\ntoolkit = ">=1.0, <2"\n\n[[settings]]\nkey = "user"\n';

function makeBody(over = {}) {
  return {
    files: [
      { path: 'lastfm-scrobbler/plugin.toml', base64: b64(TOML) },
      { path: 'lastfm-scrobbler/plugin.py', base64: b64('def setup(ctx):\n    pass\n') },
      { path: 'lastfm-scrobbler/icon.png', base64: b64(png(512, 512)) },
      { path: 'lastfm-scrobbler/.git/HEAD', base64: b64('ref: refs/heads/main') },
    ],
    tags: ['Last FM', 'stats'],
    notes: 'First version.',
    agree: [true, true],
    ...over,
  };
}

const bot = 'shelf-plugin-store[bot]';
function pr(number, login, id, version, extra = {}) {
  const branch = `${login}/${id}-${version}`;
  return {
    number, html_url: `https://github.com/${STORE}/pull/${number}`, title: `Add ${id} ${version}`,
    user: { login: bot }, body: `Notes\n\n<!-- submitted-by: ${login} -->\n<!-- plugin: ${id} ${version} -->`,
    head: { ref: branch, sha: `sha${number}`, repo: { full_name: INBOX } }, created_at: '2026-11-29T10:00:00Z',
    ...extra,
  };
}

// Everything a successful new submission calls; tests override parts.
function routes({ owners = {}, index = { format: 1, plugins: [] }, pulls = [], refExists = false } = {}) {
  let blob = 0, tree = 0;
  return {
    ...tokenRoutes(),
    [`GET ${RAW}/owners.json`]: owners,
    [`GET ${RAW}/index.json`]: index,
    [`GET /repos/${STORE}/pulls?state=open&per_page=100&page=1`]: pulls,
    [`POST /repos/${INBOX}/merge-upstream`]: { merge_type: 'fast-forward' },
    [`GET /repos/${STORE}/git/ref/heads/main`]: { object: { sha: 'main-sha' } },
    [`GET /repos/${STORE}/git/commits/main-sha`]: { sha: 'main-sha', tree: { sha: 'main-tree' } },
    [`POST /repos/${INBOX}/git/blobs`]: () => ({ status: 201, json: { sha: `blob${++blob}` } }),
    [`POST /repos/${INBOX}/git/trees`]: () => ({ status: 201, json: { sha: `tree${++tree}` } }),
    [`POST /repos/${INBOX}/git/commits`]: { status: 201, json: { sha: 'new-commit' } },
    [`POST /repos/${INBOX}/git/refs`]: refExists ? { status: 422, json: { message: 'Reference already exists' } } : { status: 201, json: {} },
    [`PATCH /repos/${INBOX}/git/refs/heads/marlow-dev/lastfm-scrobbler-1.0.0`]: { ref: 'x' },
    [`POST /repos/${STORE}/pulls`]: { status: 201, json: { number: 13, html_url: `https://github.com/${STORE}/pull/13` } },
    [`PATCH /repos/${STORE}/pulls/12`]: { number: 12, html_url: `https://github.com/${STORE}/pull/12` },
    [`POST /repos/${STORE}/issues/13/labels`]: [],
    [`POST /repos/${STORE}/issues/12/labels`]: [],
  };
}

async function refused(promise, status, re) {
  await assert.rejects(promise, e => {
    assert.ok(e instanceof SubmitError, `not a SubmitError: ${e}`);
    assert.equal(e.status, status);
    assert.match(e.message, re);
    return true;
  });
}

const writes = calls => calls.filter(c => c.method !== 'GET' && !c.path.includes('access_tokens'));

test('both statements must be ticked', async () => {
  const fake = fakeFetch(routes()); useFetch(fake);
  await refused(submit(env, 'marlow-dev', makeBody({ agree: [true, false] })), 400, /both statements/);
  await refused(submit(env, 'marlow-dev', makeBody({ agree: undefined })), 400, /both statements/);
  assert.equal(fake.calls.length, 0);
});

test('the folder must be named after the id, carry a plugin.toml and a good icon, and 1 to 5 tags', async () => {
  useFetch(fakeFetch(routes()));
  const files = makeBody().files;
  await refused(submit(env, 'marlow-dev', makeBody({ files: files.map(x => ({ ...x, path: x.path.replace('lastfm-scrobbler/', 'other/') })) })),
    400, /named after the plugin's id \(lastfm-scrobbler\)/);
  await refused(submit(env, 'marlow-dev', makeBody({ files: files.filter(x => !x.path.endsWith('plugin.toml')) })), 400, /no plugin.toml/);
  await refused(submit(env, 'marlow-dev', makeBody({ files: files.filter(x => !x.path.endsWith('icon.png')) })), 400, /no icon.png/);
  await refused(submit(env, 'marlow-dev', makeBody({ tags: ['a', 'b', 'c', 'd', 'e', 'f'] })), 400, /at most 5/);
  const badVersion = files.map(x => x.path.endsWith('plugin.toml') ? { ...x, base64: b64(TOML.replace('1.0.0', '1.0.0/../x')) } : x);
  await refused(submit(env, 'marlow-dev', makeBody({ files: badVersion })), 400, /version/);
});

test('too many files is a 413', async () => {
  useFetch(fakeFetch(routes()));
  const many = Array.from({ length: 301 }, (_, i) => ({ path: `lastfm-scrobbler/f${i}`, base64: b64('x') }));
  await refused(submit(env, 'marlow-dev', makeBody({ files: many })), 413, /300/);
});

test('someone else\'s id is refused', async () => {
  const fake = fakeFetch(routes({ owners: { 'lastfm-scrobbler': 'tapedeck' } })); useFetch(fake);
  await refused(submit(env, 'marlow-dev', makeBody()), 403, /^This plugin id belongs to @tapedeck/);
  assert.deepEqual(writes(fake.calls), []);
});

test('the owner of an id is matched without regard to case', async () => {
  const index = { format: 1, plugins: [{ id: 'lastfm-scrobbler', name: 'Last.fm scrobbler', versions: [{ version: '0.9.0' }] }] };
  const fake = fakeFetch(routes({ owners: { 'lastfm-scrobbler': 'Marlow-Dev' }, index })); useFetch(fake);
  const r = await submit(env, 'marlow-dev', makeBody());
  assert.equal(r.number, 13);
  const pull = fake.calls.find(c => c.method === 'POST' && c.path.endsWith('/pulls'));
  assert.equal(pull.body.title, 'Update Last.fm scrobbler to 1.0.0');
  const label = fake.calls.find(c => c.path.endsWith('/issues/13/labels'));
  assert.deepEqual(label.body, { labels: ['update'] });
});

test('an already published version is refused', async () => {
  const index = { format: 1, plugins: [{ id: 'lastfm-scrobbler', versions: [{ version: '1.0.0' }] }] };
  const fake = fakeFetch(routes({ owners: { 'lastfm-scrobbler': 'marlow-dev' }, index })); useFetch(fake);
  await refused(submit(env, 'marlow-dev', makeBody()), 409, /^Version 1\.0\.0 is already published: change `version` in plugin\.toml/);
  assert.deepEqual(writes(fake.calls), []);
});

test('a fourth waiting submission is refused', async () => {
  const pulls = [pr(1, 'marlow-dev', 'a', '1.0.0'), pr(2, 'marlow-dev', 'b', '1.0.0'), pr(3, 'marlow-dev', 'c', '2.0')];
  const fake = fakeFetch(routes({ pulls })); useFetch(fake);
  await refused(submit(env, 'marlow-dev', makeBody()), 429, /^You have 3 submissions waiting for review/);
  assert.deepEqual(writes(fake.calls), []);
});

test('only the sender\'s own pull requests from the inbox, for other ids, count towards the 3', async () => {
  const pulls = [
    pr(1, 'marlow-dev', 'a', '1.0.0'),
    pr(2, 'marlow-dev', 'b', '1.0.0'),
    pr(3, 'marlow-dev', 'lastfm-scrobbler', '0.9.0'),                          // the same id
    pr(4, 'someone', 'c', '1.0.0'),                                            // someone else
    pr(5, 'marlow-dev', 'd', '1.0.0', { user: { login: 'mallory' }, head: { ref: 'x', sha: 's', repo: { full_name: 'mallory/shelf-plugins' } } }),
  ];
  useFetch(fakeFetch(routes({ pulls })));
  const r = await submit(env, 'marlow-dev', makeBody());
  assert.equal(r.updated, false);
});

test('sending again updates the open pull request', async () => {
  // fixtures: an open PR whose head is marlow-dev/lastfm-scrobbler-1.0.0
  const fake = fakeFetch(routes({ pulls: [pr(12, 'marlow-dev', 'lastfm-scrobbler', '1.0.0')], refExists: true }));
  const calls = fake.calls; useFetch(fake);
  const r = await submit(env, 'marlow-dev', makeBody());
  assert.equal(r.updated, true); assert.ok(calls.some(c => c.method === 'PATCH' && c.path.endsWith('/pulls/12')));
  assert.deepEqual(r, { number: 12, url: `https://github.com/${STORE}/pull/12`, updated: true });
  const ref = calls.find(c => c.method === 'PATCH' && c.path.includes('/git/refs/'));
  assert.deepEqual(ref.body, { sha: 'new-commit', force: true });
  assert.ok(!calls.some(c => c.method === 'POST' && c.path.endsWith('/pulls')));
});

test('a new submission opens a pull request with the marker and mention', async () => {
  const fake = fakeFetch(routes()); const calls = fake.calls; useFetch(fake);
  const r = await submit(env, 'marlow-dev', makeBody());
  const pr = calls.find(c => c.method === 'POST' && c.path.endsWith('/pulls'));
  assert.match(pr.body.body, /<!-- submitted-by: marlow-dev -->/); assert.match(pr.body.body, /@marlow-dev/);
  assert.equal(pr.body.head, 'shelf-plugin-inbox:marlow-dev/lastfm-scrobbler-1.0.0');   // inbox org:branch
  assert.equal(pr.body.base, 'main');
  assert.equal(pr.body.title, 'Add Last.fm scrobbler 1.0.0');
  assert.match(pr.body.body, /First version\./);
  assert.deepEqual(r, { number: 13, url: `https://github.com/${STORE}/pull/13`, updated: false });
  const label = calls.find(c => c.path.endsWith('/issues/13/labels'));
  assert.deepEqual(label.body, { labels: ['new plugin'] });
});

test('the commit holds the cleaned folder with the chosen tags, starts from the store\'s main, on the inbox', async () => {
  const fake = fakeFetch(routes()); const calls = fake.calls; useFetch(fake);
  await submit(env, 'marlow-dev', makeBody());
  const sync = calls.findIndex(c => c.path === `/repos/${INBOX}/merge-upstream`);
  assert.ok(sync >= 0);
  assert.deepEqual(calls[sync].body, { branch: 'main' });
  // binary files go up as blobs; text goes inline in the plugin's tree
  const blobs = calls.filter(c => c.path.endsWith('/git/blobs'));
  assert.deepEqual(blobs.map(c => c.body), [{ content: b64(png(512, 512)), encoding: 'base64' }]);
  const [sub, root] = calls.filter(c => c.path.endsWith('/git/trees'));
  assert.equal(sub.body.base_tree, undefined);
  const entries = Object.fromEntries(sub.body.tree.map(e => [e.path, e]));
  assert.deepEqual(Object.keys(entries).sort(), ['icon.png', 'plugin.py', 'plugin.toml']);
  assert.deepEqual(entries['icon.png'], { path: 'icon.png', mode: '100644', type: 'blob', sha: 'blob1' });
  assert.match(entries['plugin.toml'].content, /^tags = \["last-fm", "stats"\]$/m);
  assert.match(entries['plugin.toml'].content, /\[\[settings\]\]\nkey = "user"/);
  assert.deepEqual(root.body, { base_tree: 'main-tree', tree: [{ path: 'plugins/lastfm-scrobbler', mode: '040000', type: 'tree', sha: 'tree1' }] });
  const commit = calls.find(c => c.path.endsWith('/git/commits') && c.method === 'POST');
  assert.deepEqual(commit.body.parents, ['main-sha']);
  assert.equal(commit.body.tree, 'tree2');
  const ref = calls.find(c => c.method === 'POST' && c.path.endsWith('/git/refs'));
  assert.deepEqual(ref.body, { ref: 'refs/heads/marlow-dev/lastfm-scrobbler-1.0.0', sha: 'new-commit' });
  // the inbox is written with the inbox's token, the store with the store's
  for (const c of calls.filter(c => c.path.startsWith(`/repos/${INBOX}/git`) || c.path.endsWith('merge-upstream'))) {
    assert.equal(c.headers.authorization, 'Bearer inbox-token', c.path);
  }
  for (const c of calls.filter(c => c.path.startsWith(`/repos/${STORE}/`) && !c.path.endsWith('/installation'))) {
    assert.equal(c.headers.authorization, 'Bearer store-token', c.path);
  }
});

test('notes can\'t fake the hidden lines', async () => {
  const fake = fakeFetch(routes()); useFetch(fake);
  await submit(env, 'marlow-dev', makeBody({ notes: 'hi <!-- submitted-by: Spinjitsudoom --> there' }));
  const body = fake.calls.find(c => c.method === 'POST' && c.path.endsWith('/pulls')).body.body;
  assert.deepEqual(body.match(/<!--[^>]*-->/g), ['<!-- submitted-by: marlow-dev -->', '<!-- plugin: lastfm-scrobbler 1.0.0 -->']);
});

test('a plugin carrying many images is turned away before anything is written', async () => {
  const fake = fakeFetch(routes()); useFetch(fake);
  const images = Array.from({ length: 40 }, (_, i) => ({ path: `lastfm-scrobbler/img/${i}.png`, base64: b64(png(10, 10)) }));
  await refused(submit(env, 'marlow-dev', makeBody({ files: [...makeBody().files, ...images] })), 413, /pull request/);
  assert.deepEqual(writes(fake.calls), []);
});
