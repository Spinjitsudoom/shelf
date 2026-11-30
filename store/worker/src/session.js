// Signed tokens (HMAC-SHA256 via WebCrypto): the 12-hour session the page keeps in
// sessionStorage, and the sign-in's state. A token is base64url(JSON) "." base64url(MAC); the
// JSON carries `exp` (seconds). No cookies anywhere.

const enc = new TextEncoder();

export function b64url(bytes) {
  let s = '';
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function unb64url(text) {
  if (!/^[A-Za-z0-9_-]*$/.test(text)) throw new Error('not base64url');
  const s = atob(text.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (text.length % 4)) % 4));
  return Uint8Array.from(s, c => c.charCodeAt(0));
}

function hmacKey(key) {
  return crypto.subtle.importKey('raw', enc.encode(key), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);
}

export async function sign(payload, key, ttlSeconds = 43200) {
  const body = b64url(enc.encode(JSON.stringify({ ...payload, exp: Math.floor(Date.now() / 1000) + ttlSeconds })));
  const mac = new Uint8Array(await crypto.subtle.sign('HMAC', await hmacKey(key), enc.encode(body)));
  return `${body}.${b64url(mac)}`;
}

// The payload, or null when the token is malformed, tampered with or expired.
export async function verify(token, key) {
  try {
    if (typeof token !== 'string') return null;
    const parts = token.split('.');
    if (parts.length !== 2 || !parts[0] || !parts[1]) return null;
    const [body, mac] = parts;
    // crypto.subtle.verify compares in constant time
    if (!await crypto.subtle.verify('HMAC', await hmacKey(key), unb64url(mac), enc.encode(body))) return null;
    const payload = JSON.parse(new TextDecoder().decode(unb64url(body)));
    if (!payload || typeof payload !== 'object' || !(payload.exp > Date.now() / 1000)) return null;
    return payload;
  } catch {
    return null;
  }
}
