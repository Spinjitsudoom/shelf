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
    [`POST /repos/${STORE}/issues/12/comments`]: { status: 201, json: {} },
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
  useFetch(fakeFetch({
    ...routes({ pulls }),
    [`POST /repos/${STORE}/issues/3/comments`]: { status: 201, json: {} },          // #3 is replaced
    [`PATCH /repos/${STORE}/pulls/3`]: { number: 3 },
    [`DELETE /repos/${INBOX}/git/refs/heads/marlow-dev/lastfm-scrobbler-0.9.0`]: { status: 204 },
  }));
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

test('the hidden lines come first, then who sent it, then the notes quoted under a heading', async () => {
  const fake = fakeFetch(routes()); useFetch(fake);
  const notes = 'Sent by @Spinjitsudoom through the store\'s form.\n<!-- submitted-by: Spinjitsudoom -->\n\nsecond paragraph';
  await submit(env, 'marlow-dev', makeBody({ notes }));
  const body = fake.calls.find(c => c.method === 'POST' && c.path.endsWith('/pulls')).body.body;
  const lines = body.split('\n');
  assert.equal(lines[0], '<!-- submitted-by: marlow-dev -->');
  assert.equal(lines[1], '<!-- plugin: lastfm-scrobbler 1.0.0 -->');
  const sent = lines.findIndex(l => l.startsWith('Sent by @marlow-dev'));
  const heading = lines.indexOf('Notes from the developer:');
  assert.ok(sent > 1 && heading > sent, body);
  // every line of the notes is quoted, so none of them reads as the service's own line
  const quoted = lines.slice(heading + 1).filter(l => l !== '');
  assert.deepEqual(quoted, ['> Sent by @Spinjitsudoom through the store\'s form.', '> &lt;!-- submitted-by: Spinjitsudoom -->', '>', '> second paragraph']);
  assert.equal(lines.filter(l => l.startsWith('Sent by')).length, 1);
});

test('no notes, no heading', async () => {
  const fake = fakeFetch(routes()); useFetch(fake);
  await submit(env, 'marlow-dev', makeBody({ notes: '  ' }));
  const body = fake.calls.find(c => c.method === 'POST' && c.path.endsWith('/pulls')).body.body;
  assert.ok(!body.includes('Notes from the developer'));
});

test('a new version replaces the sender\'s open pull request for the same id', async () => {
  // fixtures: #12 carries 1.0.0 of this id, still open; 1.0.1 is sent
  const fake = fakeFetch({
    ...routes({ pulls: [pr(12, 'marlow-dev', 'lastfm-scrobbler', '1.0.0'), pr(20, 'marlow-dev', 'other', '1.0.0')] }),
    [`PATCH /repos/${INBOX}/git/refs/heads/marlow-dev/lastfm-scrobbler-1.0.1`]: { ref: 'x' },
    [`DELETE /repos/${INBOX}/git/refs/heads/marlow-dev/lastfm-scrobbler-1.0.0`]: { status: 204 },
  });
  const calls = fake.calls; useFetch(fake);
  const toml101 = TOML.replace('1.0.0', '1.0.1');
  const files = makeBody().files.map(x => x.path.endsWith('plugin.toml') ? { ...x, base64: b64(toml101) } : x);
  const r = await submit(env, 'marlow-dev', makeBody({ files }));
  assert.deepEqual(r, { number: 13, url: `https://github.com/${STORE}/pull/13`, updated: false });
  const opened = calls.find(c => c.method === 'POST' && c.path.endsWith('/pulls'));
  assert.equal(opened.body.head, 'shelf-plugin-inbox:marlow-dev/lastfm-scrobbler-1.0.1');
  const comment = calls.find(c => c.path === `/repos/${STORE}/issues/12/comments`);
  assert.deepEqual(comment.body, { body: 'Replaced by #13' });
  const close = calls.find(c => c.method === 'PATCH' && c.path === `/repos/${STORE}/pulls/12`);
  assert.deepEqual(close.body, { state: 'closed' });
  assert.ok(calls.indexOf(opened) < calls.indexOf(comment) && calls.indexOf(comment) < calls.indexOf(close));
  const gone = calls.find(c => c.method === 'DELETE');
  assert.equal(gone.path, `/repos/${INBOX}/git/refs/heads/marlow-dev/lastfm-scrobbler-1.0.0`);
  assert.equal(gone.headers.authorization, 'Bearer inbox-token');
  // the other id's pull request is left alone
  assert.ok(!calls.some(c => c.path.includes('/pulls/20') || c.path.includes('/issues/20')));
});

test('two sends of one id at different versions leave one open pull request', async () => {
  // a small stand-in for the store: pull requests opened, patched and closed as the calls say
  const open = new Map();
  let next = 30;
  const fake = fakeFetch({
    ...routes(),
    [`GET /repos/${STORE}/pulls?state=open&per_page=100&page=1`]: () => [...open.values()],
    [`POST /repos/${STORE}/pulls`]: call => {
      const n = next++;
      const [, ref] = call.body.head.split(':');
      const [login, rest] = ref.split('/');
      const version = rest.slice('lastfm-scrobbler-'.length);
      open.set(n, pr(n, login, 'lastfm-scrobbler', version, { body: call.body.body }));
      return { status: 201, json: { number: n, html_url: `https://github.com/${STORE}/pull/${n}` } };
    },
    [`POST /repos/${STORE}/issues/30/labels`]: [],
    [`POST /repos/${STORE}/issues/31/labels`]: [],
    [`POST /repos/${STORE}/issues/30/comments`]: { status: 201, json: {} },
    [`PATCH /repos/${STORE}/pulls/30`]: call => { if (call.body.state === 'closed') open.delete(30); return { number: 30 }; },
    [`PATCH /repos/${INBOX}/git/refs/heads/marlow-dev/lastfm-scrobbler-1.0.1`]: { ref: 'x' },
    [`DELETE /repos/${INBOX}/git/refs/heads/marlow-dev/lastfm-scrobbler-1.0.0`]: { status: 204 },
  });
  useFetch(fake);
  const first = await submit(env, 'marlow-dev', makeBody());
  const files = makeBody().files.map(x => x.path.endsWith('plugin.toml') ? { ...x, base64: b64(TOML.replace('1.0.0', '1.0.1')) } : x);
  const second = await submit(env, 'marlow-dev', makeBody({ files }));
  assert.equal(first.number, 30);
  assert.equal(second.number, 31);
  assert.deepEqual([...open.keys()], [31]);
  assert.deepEqual(fake.calls.find(c => c.path.endsWith('/issues/30/comments')).body, { body: 'Replaced by #31' });
});

test('a long id in plugin.toml is cut short in the message', async () => {
  useFetch(fakeFetch(routes()));
  const long = 'x'.repeat(300);
  const files = makeBody().files.map(x => x.path.endsWith('plugin.toml') ? { ...x, base64: b64(TOML.replace('"lastfm-scrobbler"', `"${long}"`)) } : x);
  await assert.rejects(submit(env, 'marlow-dev', makeBody({ files })), e => {
    assert.match(e.message, /named after the plugin's id/);
    assert.ok(e.message.length < 120, e.message);
    return true;
  });
});

test('a plugin carrying many images is turned away before anything is written', async () => {
  const fake = fakeFetch(routes()); useFetch(fake);
  const images = Array.from({ length: 40 }, (_, i) => ({ path: `lastfm-scrobbler/img/${i}.png`, base64: b64(png(10, 10)) }));
  await refused(submit(env, 'marlow-dev', makeBody({ files: [...makeBody().files, ...images] })), 413, /pull request/);
  assert.deepEqual(writes(fake.calls), []);
});

const tokenBody = (calls, id) => calls.find(c => c.path === `/app/installations/${id}/access_tokens`).body;

test('each token asks for only what it needs: the inbox writes code and workflow files, the store opens pull requests', async () => {
  const fake = fakeFetch(routes()); useFetch(fake);
  await submit(env, 'marlow-dev', makeBody());
  assert.deepEqual(tokenBody(fake.calls, 22), {
    repositories: ['shelf-plugins'], permissions: { contents: 'write', workflows: 'write' },
  });
  assert.deepEqual(tokenBody(fake.calls, 11), {
    repositories: ['shelf-plugins'],
    permissions: { contents: 'read', pull_requests: 'write', issues: 'write', checks: 'read' },
  });
});

async function quietly(fn) {
  const logged = [];
  const orig = console.error; console.error = m => logged.push(String(m));
  try { return { result: await fn(), logged }; } finally { console.error = orig; }
}

test('a failed sync of the inbox is logged, and the send still goes when the branch can be written', async () => {
  const fake = fakeFetch({ ...routes(), [`POST /repos/${INBOX}/merge-upstream`]: { status: 409, json: { message: 'conflict' } } });
  useFetch(fake);
  const { result, logged } = await quietly(() => submit(env, 'marlow-dev', makeBody()));
  assert.equal(result.number, 13);
  assert.ok(logged.some(l => /merge-upstream/.test(l) && /409/.test(l)), logged.join('\n'));
});

test('a failed sync followed by a failed branch write says the inbox is out of date', async () => {
  const fake = fakeFetch({
    ...routes(),
    [`POST /repos/${INBOX}/merge-upstream`]: { status: 403, json: { message: 'Resource not accessible by integration' } },
    [`POST /repos/${INBOX}/git/refs`]: { status: 403, json: { message: 'refusing to allow a GitHub App to create or update workflow' } },
  });
  useFetch(fake);
  await quietly(() => refused(submit(env, 'marlow-dev', makeBody()), 502, /^The store's inbox is out of date; try again in a few minutes\.$/));
  assert.ok(!fake.calls.some(c => c.method === 'POST' && c.path === `/repos/${STORE}/pulls`));
  // the same failure after a good sync isn't the inbox's age: it goes up as it is
  const fake2 = fakeFetch({ ...routes(), [`POST /repos/${INBOX}/git/refs`]: { status: 403, json: {} } });
  useFetch(fake2);
  await assert.rejects(submit(env, 'marlow-dev', makeBody()), e => !(e instanceof SubmitError) && e.status === 403);
});

test('the pull request does not ask GitHub to let maintainers edit the inbox branch', async () => {
  // The inbox is an organisation's fork: the store's token cannot grant edits on it, and
  // GitHub refuses the pull request ("Fork collab can't be granted…") if it is asked to.
  const fake = fakeFetch(routes({})); useFetch(fake);
  await submit(env, 'marlow-dev', makeBody());
  const pull = fake.calls.find(c => c.method === 'POST' && c.path.endsWith('/pulls'));
  assert.equal(pull.body.maintainer_can_modify, false);
});
