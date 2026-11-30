import test, { before } from 'node:test';
import assert from 'node:assert/strict';
import worker from '../src/index.js';
import { sign, verify } from '../src/session.js';
import { fakeFetch, useFetch, rsaKey, baseEnv, RAW } from './helpers.js';

let env;
before(async () => { env = baseEnv((await rsaKey()).pem); });

const BASE = 'https://shelf-plugin-store.example.workers.dev';
const SITE = 'https://spinjitsudoom.github.io';
const call = (path, init) => worker.fetch(new Request(BASE + path, init), env);
const fragment = res => new URLSearchParams(new URL(res.headers.get('location')).hash.slice(1));

const NONCE = 'n0nce_from-the-page-0123';

test('/login sends the browser to GitHub with a signed state carrying the page\'s nonce', async () => {
  const res = await call(`/login?nonce=${NONCE}`);
  assert.equal(res.status, 302);
  const to = new URL(res.headers.get('location'));
  assert.equal(to.origin + to.pathname, 'https://github.com/login/oauth/authorize');
  assert.equal(to.searchParams.get('client_id'), 'Iv1.client');
  assert.equal(to.searchParams.get('redirect_uri'), `${BASE}/callback`);
  const state = await verify(to.searchParams.get('state'), env.SESSION_KEY);
  assert.equal(state.kind, 'state');
  assert.equal(state.nonce, NONCE);
});

test('/login refuses a missing or odd nonce', async () => {
  for (const q of ['', '?nonce=', '?nonce=short', `?nonce=${'a'.repeat(65)}`, '?nonce=has%20space%20in%20it%20ok', `?nonce=${NONCE}%26x`]) {
    const res = await call(`/login${q}`);
    assert.equal(res.status, 400, q);
    assert.ok((await res.json()).error, q);
  }
  assert.equal((await call(`/login?nonce=${'a'.repeat(16)}`)).status, 302);
  assert.equal((await call(`/login?nonce=${'a'.repeat(64)}`)).status, 302);
});

async function goodState() {
  const to = new URL((await call(`/login?nonce=${NONCE}`)).headers.get('location'));
  return to.searchParams.get('state');
}

test('/callback exchanges the code, reads the user and hands the page a session', async () => {
  const fake = fakeFetch({
    'POST https://github.com/login/oauth/access_token': { access_token: 'user-token', token_type: 'bearer' },
    'GET /user': { login: 'marlow-dev', avatar_url: 'https://avatars.githubusercontent.com/u/5' },
  });
  useFetch(fake);
  const res = await call(`/callback?code=abc&state=${encodeURIComponent(await goodState())}`);
  assert.equal(res.status, 302);
  const loc = res.headers.get('location');
  assert.ok(loc.startsWith(`${env.SITE_PAGE}#session=`), loc);
  const f = fragment(res);
  assert.equal(f.get('login'), 'marlow-dev');
  assert.equal(f.get('avatar'), 'https://avatars.githubusercontent.com/u/5');
  assert.equal(f.get('nonce'), NONCE);     // the page takes the session only when this is its own
  const s = await verify(f.get('session'), env.SESSION_KEY);
  assert.equal(s.login, 'marlow-dev');
  assert.equal(s.kind, 'session');
  const [exchange, user] = fake.calls;
  assert.equal(exchange.headers.accept, 'application/json');
  assert.deepEqual(exchange.body, { client_id: 'Iv1.client', client_secret: 'client-secret', code: 'abc', redirect_uri: `${BASE}/callback` });
  assert.equal(user.headers.authorization, 'Bearer user-token');
  assert.ok(user.headers['user-agent']);
  assert.ok(!loc.includes('user-token') && !loc.includes('client-secret'));
});

test('/callback with a bad state or code sends the page an error, and no session', async () => {
  const fake = fakeFetch({
    'POST https://github.com/login/oauth/access_token': { error: 'bad_verification_code', error_description: 'The code passed is incorrect or expired.' },
  });
  useFetch(fake);
  const forged = await sign({ kind: 'state' }, 'not-the-key', 600);
  const session = await sign({ kind: 'session', login: 'marlow-dev' }, env.SESSION_KEY, 600);   // a session isn't a state
  const expired = await sign({ kind: 'state' }, env.SESSION_KEY, -1);
  for (const q of [`code=abc&state=${forged}`, `code=abc&state=${session}`, `code=abc&state=${expired}`, 'code=abc', `state=${await goodState()}`, 'error=access_denied']) {
    const res = await call(`/callback?${q}`);
    assert.equal(res.status, 302, q);
    const f = fragment(res);
    assert.ok(f.get('signin-error'), q);
    assert.equal(f.get('session'), null, q);
  }
  assert.equal(fake.calls.length, 0);   // a bad state never reaches GitHub
  const res = await call(`/callback?code=abc&state=${encodeURIComponent(await goodState())}`);
  assert.ok(fragment(res).get('signin-error'));
  assert.ok(!res.headers.get('location').includes('client-secret'));
});

test('CORS answers the site only', async () => {
  const pre = await call('/submit', { method: 'OPTIONS', headers: { Origin: SITE, 'Access-Control-Request-Method': 'POST' } });
  assert.equal(pre.status, 204);
  assert.equal(pre.headers.get('access-control-allow-origin'), SITE);
  assert.match(pre.headers.get('access-control-allow-headers'), /authorization/i);
  const other = await call('/submit', { method: 'OPTIONS', headers: { Origin: 'https://evil.example' } });
  assert.equal(other.status, 403);
  assert.equal(other.headers.get('access-control-allow-origin'), null);
  const post = await call('/submit', { method: 'POST', headers: { Origin: 'https://evil.example', Authorization: 'Bearer x' }, body: '{}' });
  assert.equal(post.status, 403);
});

test('/submit needs a live session', async () => {
  for (const auth of [undefined, 'Bearer nope', `Bearer ${await sign({ kind: 'session', login: 'a' }, env.SESSION_KEY, -1)}`,
    `Bearer ${await sign({ kind: 'state' }, env.SESSION_KEY, 600)}`]) {
    const res = await call('/submit', { method: 'POST', headers: auth ? { Authorization: auth, Origin: SITE } : { Origin: SITE }, body: '{}' });
    assert.equal(res.status, 401);
    assert.equal(res.headers.get('access-control-allow-origin'), SITE);
    assert.match((await res.json()).error, /[Ss]ign in again/);
  }
});

test('/submit turns rule breaks into a sentence with the right status', async () => {
  useFetch(fakeFetch({}));
  const tok = await sign({ kind: 'session', login: 'marlow-dev' }, env.SESSION_KEY);
  const headers = { Authorization: `Bearer ${tok}`, Origin: SITE, 'Content-Type': 'application/json' };
  let res = await call('/submit', { method: 'POST', headers, body: JSON.stringify({ files: [], agree: [true] }) });
  assert.equal(res.status, 400);
  assert.match((await res.json()).error, /both statements/);
  res = await call('/submit', { method: 'POST', headers, body: 'not json' });
  assert.equal(res.status, 400);
  res = await call('/submit', { method: 'POST', headers, body: 'x'.repeat(9_000_000) });
  assert.equal(res.status, 413);
});

test('/submit says so when GitHub can\'t be reached, without details', async () => {
  useFetch(async () => { throw new Error('network down with secret-ish details'); });
  const tok = await sign({ kind: 'session', login: 'marlow-dev' }, env.SESSION_KEY);
  const png = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52, 0, 0, 2, 0, 0, 0, 2, 0, 8, 6, 0, 0, 0]);
  const body = { agree: [true, true], tags: ['home'], notes: '', files: [
    { path: 'x/plugin.toml', base64: Buffer.from('id = "x"\nname = "X"\nversion = "1.0.0"\n').toString('base64') },
    { path: 'x/icon.png', base64: png.toString('base64') },
  ] };
  const orig = console.error; console.error = () => {};
  try {
    const res = await call('/submit', { method: 'POST', headers: { Authorization: `Bearer ${tok}`, Origin: SITE }, body: JSON.stringify(body) });
    assert.equal(res.status, 502);
    const { error } = await res.json();
    assert.match(error, /right now/);
    assert.ok(!error.includes('secret'));
  } finally { console.error = orig; }
});

test('/tags is served with CORS and cached for 120 seconds', async () => {
  const fake = fakeFetch({ [`GET ${RAW}/tags.json`]: ['home'], [`GET ${RAW}/index.json`]: { plugins: [] } });
  useFetch(fake);
  const res = await call('/tags', { headers: { Origin: SITE } });
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('access-control-allow-origin'), SITE);
  assert.match(res.headers.get('cache-control'), /max-age=120/);
  assert.deepEqual(await res.json(), { tags: [{ tag: 'home', count: 0 }] });
  await call('/tags');
  assert.equal(fake.calls.length, 2);    // the second answer came from the cache
});

test('/queue is unavailable, not broken, when GitHub fails', async () => {
  useFetch(async () => new Response('{}', { status: 500 }));
  const orig = console.error; console.error = () => {};
  try {
    const res = await call('/queue', { headers: { Origin: SITE } });
    assert.equal(res.status, 502);
    assert.equal(res.headers.get('access-control-allow-origin'), SITE);
    assert.ok((await res.json()).error);
  } finally { console.error = orig; }
});

test('unknown routes are a 404', async () => {
  assert.equal((await call('/nope')).status, 404);
  assert.equal((await call('/submit')).status, 405);
});
