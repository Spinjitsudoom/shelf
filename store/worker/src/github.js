// GitHub as the store's app: the app's JWT (RS256 via WebCrypto), installation tokens, and a
// small REST helper. Tokens never go into error messages.

import { b64url } from './session.js';

export const API = 'https://api.github.com';
export const USER_AGENT = 'shelf-plugin-store';

export class GhError extends Error {
  // `detail`: GitHub's own reason (its message and errors), for the Worker's log.
  constructor(method, path, status, detail = '') {
    super(`GitHub ${method} ${path.split('?')[0]}: ${status}${detail ? ` ${detail}` : ''}`);
    this.status = status;
  }
}

// GitHub's reason from an error answer, short: {"message", "errors"} as one line.
async function reason(res) {
  try {
    const text = (await res.text()).slice(0, 2000);
    try {
      const j = JSON.parse(text);
      return [j.message, ...(Array.isArray(j.errors) ? j.errors.map(e => e?.message || [e?.field, e?.code].filter(Boolean).join(' ')) : [])]
        .filter(Boolean).join('; ').slice(0, 300);
    } catch {
      return text.replace(/\s+/g, ' ').slice(0, 300);
    }
  } catch {
    return '';
  }
}

const enc = new TextEncoder();

function derLength(n) {
  if (n < 128) return [n];
  const out = [];
  for (; n > 0; n >>= 8) out.unshift(n & 0xff);
  return [0x80 | out.length, ...out];
}

// GitHub hands out PKCS#1 ("BEGIN RSA PRIVATE KEY"); WebCrypto takes PKCS#8. Wrap it if needed.
function pkcs8(pem) {
  const text = String(pem).replace(/\\n/g, '\n');
  const der = Uint8Array.from(atob(text.replace(/-----[^-]+-----/g, '').replace(/\s+/g, '')), c => c.charCodeAt(0));
  if (!/BEGIN RSA PRIVATE KEY/.test(text)) return der;
  const rsaAlg = [0x30, 0x0d, 0x06, 0x09, 0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x01, 0x01, 0x05, 0x00];
  const inner = [0x02, 0x01, 0x00, ...rsaAlg, 0x04, ...derLength(der.length), ...der];
  return Uint8Array.from([0x30, ...derLength(inner.length), ...inner]);
}

export async function appJwt(env) {
  const key = await crypto.subtle.importKey('pkcs8', pkcs8(env.APP_PRIVATE_KEY),
    { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['sign']);
  const now = Math.floor(Date.now() / 1000);
  const part = obj => b64url(enc.encode(JSON.stringify(obj)));
  const unsigned = `${part({ alg: 'RS256', typ: 'JWT' })}.${part({ iat: now - 60, exp: now + 540, iss: String(env.APP_ID) })}`;
  const sig = new Uint8Array(await crypto.subtle.sign('RSASSA-PKCS1-v1_5', key, enc.encode(unsigned)));
  return `${unsigned}.${b64url(sig)}`;
}

// What each token may do, and no more (the app's own permissions are the most a token can have).
// The inbox: write the submission's files and branch; a branch that brings in the store's
// changed workflow files needs `workflows` too, and so does syncing the inbox with them.
export const INBOX_PERMISSIONS = { contents: 'write', workflows: 'write' };
// The store: read main, open, update, label and close pull requests. It never writes code.
export const STORE_PERMISSIONS = { contents: 'read', pull_requests: 'write', issues: 'write', checks: 'read' };
// The queue only reads pull requests and their checks.
export const QUEUE_PERMISSIONS = { pull_requests: 'read', checks: 'read' };

// A token acting as the app on one repository ("owner/name") it's installed on, and only that
// one, with only `permissions` ({name: 'read' | 'write'}).
export async function installationToken(env, repo, permissions) {
  if (!permissions || typeof permissions !== 'object' || !Object.keys(permissions).length) {
    throw new Error('installationToken needs the permissions the token is for');
  }
  const jwt = await appJwt(env);
  const { id } = await gh(jwt, 'GET', `/repos/${repo}/installation`);
  const { token } = await gh(jwt, 'POST', `/app/installations/${id}/access_tokens`,
    { repositories: [repo.split('/')[1]], permissions });
  return token;
}

// One GitHub REST call. Resolves to the decoded JSON (null for an empty answer); throws GhError
// with the status when GitHub says no.
export async function gh(token, method, path, body) {
  const headers = {
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': USER_AGENT,
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const res = await fetch(API + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!res.ok) throw new GhError(method, path, res.status, await reason(res));
  const text = await res.text();
  return text ? JSON.parse(text) : null;
}

// A public file of the store's main branch (owners.json, index.json, tags.json), or `fallback`
// when it isn't there yet.
export async function storeFile(env, name, fallback) {
  const res = await fetch(`https://raw.githubusercontent.com/${env.STORE_REPO}/main/${name}`,
    { headers: { 'User-Agent': USER_AGENT } });
  if (res.status === 404) return fallback;
  if (!res.ok) throw new GhError('GET', `raw/${name}`, res.status);
  return res.json();
}
