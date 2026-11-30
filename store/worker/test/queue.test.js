import test, { before } from 'node:test';
import assert from 'node:assert/strict';
import { queue, prStatus } from '../src/queue.js';
import { tags } from '../src/tags.js';
import { fakeFetch, useFetch, rsaKey, baseEnv, tokenRoutes, STORE, INBOX, RAW } from './helpers.js';

let env;
before(async () => { env = baseEnv((await rsaKey()).pem); });

const run = (status, conclusion = null, name = 'check') => ({ name, status, conclusion });
const review = (state, commit_id = 'head', at = '2026-11-29T12:00:00Z') => ({ state, commit_id, submitted_at: at });

test('queue statuses', () => {
  assert.equal(prStatus([], [], 'head'), 'checking');                                        // nothing has started yet
  assert.equal(prStatus([run('in_progress')], [], 'head'), 'checking');
  assert.equal(prStatus([run('completed', 'success'), run('queued')], [], 'head'), 'checking');
  assert.equal(prStatus([run('completed', 'action_required')], [], 'head'), 'checking');      // waiting for the owner to let it run
  assert.equal(prStatus([run('completed', 'success'), run('completed', 'failure')], [], 'head'), 'failed');
  assert.equal(prStatus([run('completed', 'timed_out')], [], 'head'), 'failed');
  assert.equal(prStatus([run('completed', 'success'), run('completed', 'skipped')], [], 'head'), 'ready');
  assert.equal(prStatus([run('completed', 'success')], [review('CHANGES_REQUESTED')], 'head'), 'changes');
  assert.equal(prStatus([run('completed', 'failure')], [review('CHANGES_REQUESTED')], 'head'), 'changes');
  // sent again since the owner asked: the request was about older code
  assert.equal(prStatus([run('completed', 'success')], [review('CHANGES_REQUESTED', 'old')], 'head'), 'ready');
  // a later approval, or a comment, after asking for changes
  assert.equal(prStatus([run('completed', 'success')],
    [review('CHANGES_REQUESTED', 'head', '2026-11-29T10:00:00Z'), review('APPROVED', 'head', '2026-11-29T11:00:00Z')], 'head'), 'ready');
  assert.equal(prStatus([run('completed', 'success')],
    [review('CHANGES_REQUESTED', 'head', '2026-11-29T10:00:00Z'), review('COMMENTED', 'head', '2026-11-29T11:00:00Z')], 'head'), 'changes');
});

const bot = 'shelf-plugin-store[bot]';
const pulls = [
  {
    number: 12, html_url: `https://github.com/${STORE}/pull/12`, title: 'Add Last.fm scrobbler 1.0.0',
    user: { login: bot, avatar_url: 'https://avatars.githubusercontent.com/in/1' },
    body: 'Notes\n\n<!-- submitted-by: marlow-dev -->\n<!-- plugin: lastfm-scrobbler 1.0.0 -->',
    head: { ref: 'marlow-dev/lastfm-scrobbler-1.0.0', sha: 'aaa', repo: { full_name: INBOX } }, created_at: '2026-11-29T10:00:00Z',
  },
  {
    number: 14, html_url: `https://github.com/${STORE}/pull/14`, title: 'Add vinyl crackle',
    user: { login: 'tapedeck', avatar_url: 'https://avatars.githubusercontent.com/u/7' },
    body: '<!-- submitted-by: marlow-dev -->',                     // only the app's own line counts
    head: { ref: 'main', sha: 'bbb', repo: { full_name: 'tapedeck/shelf-plugins' } }, created_at: '2026-11-30T09:00:00Z',
  },
];

function queueRoutes() {
  return {
    ...tokenRoutes(),
    [`GET /repos/${STORE}/pulls?state=open&per_page=100&page=1`]: pulls,
    [`GET /repos/${STORE}/commits/aaa/check-runs?per_page=100`]: { total_count: 1, check_runs: [run('completed', 'success')] },
    [`GET /repos/${STORE}/pulls/12/reviews?per_page=100`]: [review('CHANGES_REQUESTED', 'aaa')],
    [`GET /repos/${STORE}/commits/bbb/check-runs?per_page=100`]: { total_count: 1, check_runs: [run('completed', 'failure')] },
    [`GET /repos/${STORE}/pulls/14/reviews?per_page=100`]: [],
  };
}

test('the queue lists open pull requests with sender, image and status', async () => {
  const fake = fakeFetch(queueRoutes()); useFetch(fake);
  const { items } = await queue(env);
  assert.deepEqual(items, [
    {
      number: 12, url: `https://github.com/${STORE}/pull/12`, title: 'Add Last.fm scrobbler 1.0.0',
      id: 'lastfm-scrobbler', version: '1.0.0', sender: 'marlow-dev', avatar: 'https://github.com/marlow-dev.png',
      icon: `https://raw.githubusercontent.com/${INBOX}/aaa/plugins/lastfm-scrobbler/icon.png`,
      status: 'changes', opened: '2026-11-29T10:00:00Z',
    },
    {
      number: 14, url: `https://github.com/${STORE}/pull/14`, title: 'Add vinyl crackle',
      id: null, version: null, sender: 'tapedeck', avatar: 'https://github.com/tapedeck.png',
      icon: null, status: 'failed', opened: '2026-11-30T09:00:00Z',
    },
  ]);
  for (const c of fake.calls.filter(c => c.path.startsWith(`/repos/${STORE}/`) && !c.path.endsWith('/installation'))) {
    assert.equal(c.headers.authorization, 'Bearer store-token');
  }
  // the queue only reads: its token can't write anything
  assert.deepEqual(fake.calls.find(c => c.path.endsWith('/access_tokens')).body,
    { repositories: ['shelf-plugins'], permissions: { pull_requests: 'read', checks: 'read' } });
});

test('the id and version of a direct pull request come from its branch when it follows the pattern', async () => {
  const one = [{ ...pulls[1], head: { ref: 'tapedeck/vinyl-crackle-0.2', sha: 'bbb', repo: { full_name: 'tapedeck/shelf-plugins' } } }];
  useFetch(fakeFetch({ ...queueRoutes(), [`GET /repos/${STORE}/pulls?state=open&per_page=100&page=1`]: one }));
  const [item] = (await queue(env)).items;
  assert.equal(item.id, 'vinyl-crackle');
  assert.equal(item.version, '0.2');
  assert.equal(item.icon, 'https://raw.githubusercontent.com/tapedeck/shelf-plugins/bbb/plugins/vinyl-crackle/icon.png');
});

test('tags in use: the starter list and the tags of listed plugins, most used first', async () => {
  const index = { format: 1, plugins: [
    { id: 'a', tags: ['lyrics', 'vinyl'] }, { id: 'b', tags: ['lyrics'] }, { id: 'c' },
  ] };
  useFetch(fakeFetch({ [`GET ${RAW}/tags.json`]: ['home', 'lyrics', 'stats'], [`GET ${RAW}/index.json`]: index }));
  assert.deepEqual(await tags(env), { tags: [
    { tag: 'lyrics', count: 2 }, { tag: 'vinyl', count: 1 }, { tag: 'home', count: 0 }, { tag: 'stats', count: 0 },
  ] });
});
