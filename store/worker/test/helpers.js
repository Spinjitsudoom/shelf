// Shared test helpers: a fake fetch that records calls and answers from fixtures, a tiny PNG,
// base64, and a real RSA key for the GitHub App's JWT.

export const STORE = 'Spinjitsudoom/shelf-plugins';
export const INBOX = 'shelf-plugin-inbox/shelf-plugins';
export const RAW = `https://raw.githubusercontent.com/${STORE}/main`;

// routes: {"GET /repos/x/y": answer, "GET https://raw…/owners.json": answer}. An answer is a JSON
// value (status 200), {status, json} or a function (call) -> either. Paths on api.github.com are
// matched with their query; other URLs in full. An unmatched call fails the test.
export function fakeFetch(routes) {
  const calls = [];
  const fetch = async (input, init = {}) => {
    const url = new URL(typeof input === 'string' ? input : input.url);
    const method = (init.method || 'GET').toUpperCase();
    const headers = Object.fromEntries(new Headers(init.headers || {}).entries());
    const path = url.host === 'api.github.com' ? url.pathname + url.search : url.href;
    let body = init.body;
    if (typeof body === 'string' && headers['content-type']?.includes('json')) body = JSON.parse(body);
    const call = { method, path, url: url.href, headers, body };
    calls.push(call);
    let answer = routes[`${method} ${path}`];
    if (answer === undefined) throw new Error(`unexpected call: ${method} ${path}`);
    if (typeof answer === 'function') answer = await answer(call);
    const { status = 200, json } = answer && typeof answer === 'object' && 'status' in answer ? answer : { json: answer };
    return new Response(json === undefined ? null : JSON.stringify(json), {
      status, headers: { 'content-type': 'application/json' },
    });
  };
  return { fetch, calls };
}

export function useFetch(fake) {
  globalThis.fetch = fake.fetch;
}

export function b64(data) {
  const bytes = typeof data === 'string' ? new TextEncoder().encode(data) : data;
  return Buffer.from(bytes).toString('base64');
}

// A minimal PNG: the signature and an IHDR chunk, enough for its size to be read.
export function png(w, h, pad = 0) {
  const b = new Uint8Array(33 + pad);
  b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
  const v = new DataView(b.buffer);
  v.setUint32(16, w);
  v.setUint32(20, h);
  b.set([8, 6, 0, 0, 0], 24);
  return b;
}

export async function rsaKey() {
  const pair = await crypto.subtle.generateKey(
    { name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' },
    true, ['sign', 'verify']);
  const der = Buffer.from(await crypto.subtle.exportKey('pkcs8', pair.privateKey)).toString('base64');
  const pem = `-----BEGIN PRIVATE KEY-----\n${der.match(/.{1,64}/g).join('\n')}\n-----END PRIVATE KEY-----\n`;
  return { pem, publicKey: pair.publicKey };
}

export function baseEnv(pem) {
  return {
    STORE_REPO: STORE, INBOX_REPO: INBOX, APP_SLUG: 'shelf-plugin-store',
    SITE_ORIGIN: 'https://spinjitsudoom.github.io',
    SITE_PAGE: 'https://spinjitsudoom.github.io/my-portfolio/plugins.html',
    APP_ID: '123456', APP_PRIVATE_KEY: pem, CLIENT_ID: 'Iv1.client', CLIENT_SECRET: 'client-secret', SESSION_KEY: 'session-key',
  };
}

// The calls that turn the app's key into installation tokens for the store and the inbox.
export function tokenRoutes() {
  return {
    [`GET /repos/${STORE}/installation`]: { id: 11 },
    [`GET /repos/${INBOX}/installation`]: { id: 22 },
    'POST /app/installations/11/access_tokens': { status: 201, json: { token: 'store-token' } },
    'POST /app/installations/22/access_tokens': { status: 201, json: { token: 'inbox-token' } },
  };
}
