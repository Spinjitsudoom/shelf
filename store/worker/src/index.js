// The store's submission service (a Cloudflare Worker). Routes:
//   GET  /login?nonce=<the page's> -> GitHub's sign-in page for the store's app
//   GET  /callback  -> back to the store page with a session and the nonce (or the reason sign-in failed) in the fragment
//   GET  /tags      -> tags in use, cached 120 s
//   GET  /queue     -> open pull requests and their status, cached 120 s
//   POST /submit    -> the form's plugin as a pull request (Authorization: Bearer <session>)
// Only the store page's origin may call it from a browser (CORS). No cookies: the page keeps the
// session in sessionStorage.

import { sign, verify } from './session.js';
import { gh, USER_AGENT } from './github.js';
import { submit, SubmitError } from './submit.js';
import { queue } from './queue.js';
import { tags } from './tags.js';

const CACHE_SECONDS = 120;
const STATE_SECONDS = 600;
const MAX_BODY = 8_000_000;   // 5 MB of files, as base64, and the rest of the form

const memo = new Map();

// fn's answer, kept for 120 s; a failure isn't kept.
function cached(key, fn) {
  const hit = memo.get(key);
  if (hit && hit.until > Date.now()) return hit.value;
  const value = fn();
  memo.set(key, { value, until: Date.now() + CACHE_SECONDS * 1000 });
  value.catch(() => memo.delete(key));
  return value;
}

function cors(env) {
  return { 'Access-Control-Allow-Origin': env.SITE_ORIGIN, Vary: 'Origin' };
}

function json(env, data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...cors(env), ...headers },
  });
}

function redirect(to) {
  return new Response(null, { status: 302, headers: { Location: String(to), 'Cache-Control': 'no-store' } });
}

// The page sends a nonce it keeps in sessionStorage; it comes back with the session, and the
// page takes the session only when it's its own (so nobody can sign a browser in as someone else).
const NONCE = /^[A-Za-z0-9_-]{16,64}$/;

async function login(request, env) {
  const url = new URL(request.url);
  const nonce = url.searchParams.get('nonce');
  if (!nonce || !NONCE.test(nonce)) {
    return json(env, { error: 'Sign in from the store page.' }, 400);
  }
  const state = await sign({ kind: 'state', nonce }, env.SESSION_KEY, STATE_SECONDS);
  const to = new URL('https://github.com/login/oauth/authorize');
  to.searchParams.set('client_id', env.CLIENT_ID);
  to.searchParams.set('redirect_uri', `${url.origin}/callback`);
  to.searchParams.set('state', state);
  return redirect(to);
}

async function callback(request, env) {
  const url = new URL(request.url);
  const back = params => redirect(`${env.SITE_PAGE}#${new URLSearchParams(params)}`);
  const fail = message => back({ 'signin-error': message });
  if (url.searchParams.get('error')) return fail('Sign-in was cancelled.');
  const state = await verify(url.searchParams.get('state'), env.SESSION_KEY);
  if (state?.kind !== 'state' || !NONCE.test(state.nonce ?? '')) return fail("Sign-in took too long, or didn't start on the store page: please sign in again.");
  const code = url.searchParams.get('code');
  if (!code) return fail('GitHub sent no sign-in code: please sign in again.');
  try {
    const res = await fetch('https://github.com/login/oauth/access_token', {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json', 'User-Agent': USER_AGENT },
      body: JSON.stringify({ client_id: env.CLIENT_ID, client_secret: env.CLIENT_SECRET, code, redirect_uri: `${url.origin}/callback` }),
    });
    const token = res.ok ? (await res.json()).access_token : null;
    if (!token) return fail("GitHub didn't accept the sign-in: please sign in again.");
    const user = await gh(token, 'GET', '/user');
    if (typeof user?.login !== 'string') return fail("GitHub didn't say who you are: please sign in again.");
    const avatar = user.avatar_url || `https://github.com/${user.login}.png`;
    const session = await sign({ kind: 'session', login: user.login, avatar }, env.SESSION_KEY);
    return back({ session, login: user.login, avatar, nonce: state.nonce });
  } catch (e) {
    console.error(`callback: ${e.message}`);
    return fail("Sign-in isn't possible right now: please try again in a few minutes.");
  }
}

async function send(request, env) {
  const origin = request.headers.get('Origin');
  if (origin && origin !== env.SITE_ORIGIN) return json(env, { error: 'Sending is only possible from the store page.' }, 403);
  const bearer = /^Bearer (\S+)$/.exec(request.headers.get('Authorization') ?? '');
  const session = bearer ? await verify(bearer[1], env.SESSION_KEY) : null;
  if (session?.kind !== 'session' || typeof session.login !== 'string') {
    return json(env, { error: 'Your sign-in has run out: sign in again to send.' }, 401);
  }
  const tooBig = () => json(env, { error: 'The folder is over 5 MB: at most 5 MB can be sent.' }, 413);
  if (Number(request.headers.get('Content-Length')) > MAX_BODY) return tooBig();
  const text = await request.text();
  if (text.length > MAX_BODY) return tooBig();
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    return json(env, { error: "The form's data couldn't be read: reload the page and try again." }, 400);
  }
  try {
    return json(env, await submit(env, session.login, body));
  } catch (e) {
    if (e instanceof SubmitError) return json(env, { error: e.message }, e.status);
    console.error(`submit by ${session.login}: ${e.message}`);
    return json(env, { error: "Sending isn't possible right now: please try again in a few minutes." }, 502);
  }
}

async function listing(env, name, fn) {
  try {
    const data = await cached(`${name} ${env.STORE_REPO}`, () => fn(env));
    return json(env, data, 200, { 'Cache-Control': `public, max-age=${CACHE_SECONDS}` });
  } catch (e) {
    console.error(`${name}: ${e.message}`);
    return json(env, { error: "The store can't be reached right now." }, 502);
  }
}

const ROUTES = {
  '/login': ['GET', login],
  '/callback': ['GET', callback],
  '/tags': ['GET', (request, env) => listing(env, 'tags', tags)],
  '/queue': ['GET', (request, env) => listing(env, 'queue', queue)],
  '/submit': ['POST', send],
};

export default {
  async fetch(request, env) {
    const route = ROUTES[new URL(request.url).pathname];
    if (request.method === 'OPTIONS') {
      if (!route || request.headers.get('Origin') !== env.SITE_ORIGIN) return new Response(null, { status: 403 });
      return new Response(null, {
        status: 204,
        headers: {
          ...cors(env),
          'Access-Control-Allow-Methods': 'GET, POST',
          'Access-Control-Allow-Headers': 'Authorization, Content-Type',
          'Access-Control-Max-Age': '86400',
        },
      });
    }
    if (!route) return json(env, { error: 'Not found.' }, 404);
    if (request.method !== route[0] && !(route[0] === 'GET' && request.method === 'HEAD')) {
      return json(env, { error: 'Not allowed.' }, 405, { Allow: route[0] });
    }
    return route[1](request, env);
  },
};
