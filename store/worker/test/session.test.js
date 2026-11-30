import test from 'node:test';
import assert from 'node:assert/strict';
import { createPrivateKey } from 'node:crypto';
import { sign, verify } from '../src/session.js';
import { appJwt, installationToken, gh } from '../src/github.js';
import { fakeFetch, useFetch, rsaKey, baseEnv, tokenRoutes, STORE } from './helpers.js';

test('session round trip, expiry and tampering', async () => {
  const t = await sign({ login: 'marlow-dev' }, 'k', 60);
  assert.equal((await verify(t, 'k')).login, 'marlow-dev');
  assert.equal(await verify(t + 'x', 'k'), null);
  assert.equal(await verify(await sign({ login: 'a' }, 'k', -1), 'k'), null);
});

test('a session signed with another key, or reshaped, is refused', async () => {
  const t = await sign({ login: 'marlow-dev' }, 'k');
  assert.equal(await verify(t, 'other'), null);
  const [body, mac] = t.split('.');
  const forged = Buffer.from(JSON.stringify({ login: 'Spinjitsudoom', exp: 9e9 })).toString('base64url');
  assert.equal(await verify(`${forged}.${mac}`, 'k'), null);
  for (const bad of ['', 'x', 'a.b.c', `${body}.`, `.${mac}`, null, undefined, 42]) {
    assert.equal(await verify(bad, 'k'), null);
  }
});

test('a session lasts 12 hours by default', async () => {
  const t = await sign({ login: 'marlow-dev' }, 'k');
  const { exp } = await verify(t, 'k');
  const left = exp - Date.now() / 1000;
  assert.ok(left > 43200 - 5 && left <= 43200, `exp is ${left}s away`);
});

test('the app JWT is RS256, signed by the app key, issued by the app id, under 10 minutes', async () => {
  const { pem, publicKey } = await rsaKey();
  const jwt = await appJwt(baseEnv(pem));
  const [h, p, s] = jwt.split('.');
  assert.deepEqual(JSON.parse(Buffer.from(h, 'base64url')), { alg: 'RS256', typ: 'JWT' });
  const claims = JSON.parse(Buffer.from(p, 'base64url'));
  const now = Math.floor(Date.now() / 1000);
  assert.equal(claims.iss, '123456');
  assert.ok(claims.iat <= now - 59 && claims.iat >= now - 61);
  assert.ok(claims.exp > now && claims.exp - claims.iat <= 600);
  const ok = await crypto.subtle.verify('RSASSA-PKCS1-v1_5', publicKey, Buffer.from(s, 'base64url'),
    new TextEncoder().encode(`${h}.${p}`));
  assert.ok(ok);
});

test('the key GitHub hands out (PKCS#1) works too, with or without escaped newlines', async () => {
  const { pem, publicKey } = await rsaKey();
  const pkcs1 = createPrivateKey(pem).export({ type: 'pkcs1', format: 'pem' });
  for (const key of [pkcs1, pkcs1.replace(/\n/g, '\\n')]) {
    const jwt = await appJwt(baseEnv(key));
    const [h, p, s] = jwt.split('.');
    assert.ok(await crypto.subtle.verify('RSASSA-PKCS1-v1_5', publicKey, Buffer.from(s, 'base64url'),
      new TextEncoder().encode(`${h}.${p}`)));
  }
});

test('an installation token comes from the repository\'s installation, with a User-Agent on every call', async () => {
  const { pem } = await rsaKey();
  const fake = fakeFetch(tokenRoutes());
  useFetch(fake);
  assert.equal(await installationToken(baseEnv(pem), STORE, { pull_requests: 'read' }), 'store-token');
  assert.deepEqual(fake.calls.map(c => `${c.method} ${c.path}`),
    [`GET /repos/${STORE}/installation`, 'POST /app/installations/11/access_tokens']);
  // the token covers only this repository, and only what it's asked for
  assert.deepEqual(fake.calls[1].body, { repositories: ['shelf-plugins'], permissions: { pull_requests: 'read' } });
  for (const c of fake.calls) {
    assert.match(c.headers.authorization, /^Bearer ey/);
    assert.ok(c.headers['user-agent']);
  }
});

test('an installation token always names its permissions', async () => {
  const { pem } = await rsaKey();
  const fake = fakeFetch(tokenRoutes());
  useFetch(fake);
  await assert.rejects(installationToken(baseEnv(pem), STORE), /permissions/);
  await assert.rejects(installationToken(baseEnv(pem), STORE, {}), /permissions/);
  assert.equal(fake.calls.length, 0);
});

test('gh sends the token and JSON, and a failed call throws with its status', async () => {
  const fake = fakeFetch({
    'POST /repos/a/b/issues/1/labels': { status: 200, json: [{ name: 'update' }] },
    'GET /repos/a/b/pulls/9': { status: 404, json: { message: 'Not Found' } },
  });
  useFetch(fake);
  assert.deepEqual(await gh('tok', 'POST', '/repos/a/b/issues/1/labels', { labels: ['update'] }), [{ name: 'update' }]);
  assert.equal(fake.calls[0].headers.authorization, 'Bearer tok');
  assert.deepEqual(fake.calls[0].body, { labels: ['update'] });
  await assert.rejects(gh('tok', 'GET', '/repos/a/b/pulls/9'), e => e.status === 404 && !/tok/.test(e.message));
});
