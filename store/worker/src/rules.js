// The store's rules for a submitted folder, its image and its tags. Pure functions, no I/O.
// The same rules live in Shelf (src/shelf/plugins/manifest.py, the real checker) and in the
// website's form (plugins.html copies this file's rules): keep the three in step.

export const TAG = /^[a-z0-9][a-z0-9-]{0,19}$/;
export const TAGS_MAX = 5;
export const ICON_MIN = 256;
export const ICON_MAX_BYTES = 500_000;
export const MAX_FILES = 300;
export const MAX_BYTES = 5_000_000;
export const ID = /^[a-z0-9][a-z0-9-]{0,62}$/;
export const VERSION = /^\d+(\.\d+){0,2}$/;

// ---- Tags ----

// A tag typed loosely ("Last FM", "  Lyrics") as it's kept: lowercase, trimmed, spaces and
// underscores as dashes.
export function normalTag(s) {
  return String(s).trim().toLowerCase().replace(/[ _]+/g, '-');
}

export function checkTags(list) {
  if (!Array.isArray(list) || !list.every(t => typeof t === 'string')) {
    return { tags: [], error: 'Tags must be a list of words, like ["home", "lyrics"].' };
  }
  const tags = [];
  for (const t of list.map(normalTag)) if (t && !tags.includes(t)) tags.push(t);
  if (!tags.length) return { tags, error: 'Pick 1 to 5 tags.' };
  if (tags.length > TAGS_MAX) return { tags, error: `A plugin has at most ${TAGS_MAX} tags (this one has ${tags.length}).` };
  const bad = tags.find(t => !TAG.test(t));
  if (bad) return { tags, error: `Tag '${bad}' must be lowercase letters, digits and dashes, at most 20 characters` };
  return { tags, error: null };
}

// ---- The folder ----

// Dotfiles and dot-folders (.git, .venv, .DS_Store), __pycache__, and compiled Python (.pyc, .pyo)
// anywhere, as the store's publish.py leaves them out of the zip; "." and ".." are path mistakes,
// not junk, and are refused.
const isJunk = part => (part.startsWith('.') && part !== '.' && part !== '..') || part === '__pycache__';
const junkPath = p => typeof p === 'string' && (p.split(/[/\\]/).some(isJunk) || /\.py[co]$/.test(p));

function goodPath(p) {
  if (typeof p !== 'string' || !p || p.length > 1000) return false;
  if (p.includes('\\') || /[\x00-\x1f\x7f]/.test(p) || /^[A-Za-z]:/.test(p)) return false;
  return p.split('/').every(part => part && part !== '.' && part !== '..');
}

function decode(base64) {
  if (typeof base64 !== 'string' || base64.length % 4 || !/^[A-Za-z0-9+/]*={0,2}$/.test(base64)) return null;
  const s = atob(base64);
  const bytes = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) bytes[i] = s.charCodeAt(i);
  return bytes;
}

const show = p => JSON.stringify(String(p).slice(0, 200));

// files: [{path, base64}] as the page sends them, every path under the plugin's folder.
// Leaves out dotfiles, __pycache__ and .pyc/.pyo files (.git/, .venv/, .DS_Store) first, so odd names inside
// them don't matter, then checks the paths and limits, and strips the folder:
// {id: <folder>, files: [{path, base64, bytes}], error, tooBig}.
export function cleanFiles(files) {
  const fail = (error, tooBig = false) => ({ id: null, files: [], error, tooBig });
  if (!Array.isArray(files) || !files.length) return fail("Drop your plugin's folder first.");
  const kept = files.filter(f => !junkPath(f && f.path));
  for (const f of kept) {
    const p = f && f.path;
    if (!goodPath(p)) return fail(`${show(p)} isn't a path the store can take: no "..", "." or absolute paths.`);
  }
  if (!kept.length) return fail("Drop your plugin's folder first: there's nothing in it to send.");
  const id = kept[0].path.split('/')[0];
  if (kept.some(f => !f.path.includes('/') || f.path.split('/')[0] !== id)) {
    return fail("Every file must sit in one folder named after the plugin's id.");
  }
  if (kept.length > MAX_FILES) return fail(`The folder has ${kept.length} files: at most ${MAX_FILES} can be sent.`, true);
  const out = [];
  const seen = new Set();
  let total = 0;
  for (const f of kept) {
    const path = f.path.slice(id.length + 1);
    if (seen.has(path)) return fail(`${show(f.path)} is in the folder twice.`);
    seen.add(path);
    const bytes = decode(f.base64);
    if (!bytes) return fail(`${show(f.path)} couldn't be read.`);
    total += bytes.length;
    if (total > MAX_BYTES) return fail(`The folder is over 5 MB: at most 5 MB can be sent.`, true);
    out.push({ path, base64: f.base64, bytes });
  }
  return { id, files: out, error: null, tooBig: false };
}

// ---- The image ----

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

export function pngSize(bytes) {
  if (!bytes || bytes.length < 24 || PNG_SIGNATURE.some((b, i) => bytes[i] !== b)) return null;
  if (String.fromCharCode(...bytes.slice(12, 16)) !== 'IHDR') return null;
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  return [v.getUint32(16), v.getUint32(20)];
}

// The sentence saying what's wrong with icon.png's bytes, or null when it's fine.
export function checkIcon(bytes) {
  if (!bytes) return "There's no icon.png";
  const size = pngSize(bytes);
  if (!size) return "icon.png isn't a PNG";
  const [w, h] = size;
  if (w !== h) return `icon.png must be square (it's ${w}×${h})`;
  if (w < ICON_MIN) return `icon.png must be at least ${ICON_MIN}×${ICON_MIN} (it's ${w}×${h})`;
  if (bytes.length > ICON_MAX_BYTES) return `icon.png must be at most ${ICON_MAX_BYTES / 1000} KB (it's ${Math.ceil(bytes.length / 1000)} KB)`;
  return null;
}

// ---- plugin.toml (just enough of TOML for the flat keys before the first table) ----

const KEY = /([A-Za-z0-9_.-]+|"[^"\n]*"|'[^'\n]*')[ \t]*=[ \t]*/y;

const ESCAPES = { b: '\b', t: '\t', n: '\n', f: '\f', r: '\r', e: '\x1b', '"': '"', '\\': '\\' };

// A basic string's text with its escapes turned into what they stand for. In a multi-line one, a
// backslash at the end of a line joins it to the next, dropping the spaces and line breaks between.
function unquoteBasic(inner, multiline = false) {
  let out = '';
  for (let i = 0; i < inner.length; i++) {
    const c = inner[i];
    if (c !== '\\') { out += c; continue; }
    const next = inner[i + 1];
    let m;
    if (multiline && (m = /^\\[ \t]*\r?\n[ \t\r\n]*/.exec(inner.slice(i)))) { i += m[0].length - 1; continue; }
    if (next in ESCAPES) { out += ESCAPES[next]; i++; continue; }
    if ((m = /^\\(?:u([0-9A-Fa-f]{4})|U([0-9A-Fa-f]{8}))/.exec(inner.slice(i)))) {
      const code = parseInt(m[1] ?? m[2], 16);
      out += code <= 0x10ffff ? String.fromCodePoint(code) : m[0];
      i += m[0].length - 1;
      continue;
    }
    out += c;
  }
  return out;
}

// The end of the value starting at text[i] (strings, arrays and inline tables can span lines).
function valueEnd(text, i) {
  for (const q of ['"""', "'''"]) {
    if (text.startsWith(q, i)) {
      const j = text.indexOf(q, i + 3);
      return j < 0 ? text.length : j + 3;
    }
  }
  if (text[i] === '"') {
    for (let j = i + 1; j < text.length && text[j] !== '\n'; j++) {
      if (text[j] === '\\') j++;
      else if (text[j] === '"') return j + 1;
    }
    return text.length;
  }
  if (text[i] === "'") {
    const j = text.indexOf("'", i + 1);
    return j < 0 ? text.length : j + 1;
  }
  if (text[i] === '[' || text[i] === '{') {
    let depth = 0;
    for (let j = i; j < text.length; j++) {
      const c = text[j];
      if (c === '"' || c === "'") j = valueEnd(text, j) - 1;
      else if (c === '#') while (j + 1 < text.length && text[j + 1] !== '\n') j++;
      else if (c === '[' || c === '{') depth++;
      else if ((c === ']' || c === '}') && --depth === 0) return j + 1;
    }
    return text.length;
  }
  const nl = text.indexOf('\n', i);
  return nl < 0 ? text.length : nl;
}

// A multi-line string drops a line break straight after its opening quotes.
const firstBreak = inner => inner.replace(/^\r?\n/, '');

function parseValue(raw) {
  let m;
  if (raw.length >= 6 && raw.startsWith('"""') && raw.endsWith('"""')) return unquoteBasic(firstBreak(raw.slice(3, -3)), true);
  if (raw.length >= 6 && raw.startsWith("'''") && raw.endsWith("'''")) return firstBreak(raw.slice(3, -3));
  if ((m = /^"((?:[^"\\\n]|\\.)*)"$/.exec(raw))) return unquoteBasic(m[1]);
  if ((m = /^'([^'\n]*)'$/.exec(raw))) return m[1];
  if (raw.startsWith('[') && raw.endsWith(']')) {
    const items = [];
    let rest = raw.slice(1, -1);
    for (;;) {
      rest = rest.replace(/^(?:\s|,|#[^\n]*)+/, '');
      if (!rest) return items;
      if ((m = /^"((?:[^"\\\n]|\\.)*)"/.exec(rest))) items.push(unquoteBasic(m[1]));
      else if ((m = /^'([^'\n]*)'/.exec(rest))) items.push(m[1]);
      else return undefined;   // not a list of strings
      rest = rest.slice(m[0].length);
    }
  }
  return undefined;
}

// The top-level `key = value` entries: [{key, value, start, end}], start/end spanning whole lines.
function entries(text) {
  const out = [];
  let i = 0;
  while (i < text.length) {
    const c = text[i];
    if (c === ' ' || c === '\t' || c === '\r' || c === '\n') { i++; continue; }
    if (c === '#') { const nl = text.indexOf('\n', i); i = nl < 0 ? text.length : nl; continue; }
    if (c === '[') break;                                   // the first table: the flat keys are over
    KEY.lastIndex = i;
    const m = KEY.exec(text);
    if (!m) break;
    const start = text.lastIndexOf('\n', i - 1) + 1;
    const vStart = i + m[0].length;
    const vEnd = valueEnd(text, vStart);
    let end = text.indexOf('\n', vEnd);
    if (end < 0) end = text.length;
    if (text[end - 1] === '\r') end--;
    let raw = text.slice(vStart, vEnd);
    if (!/^["'[{]/.test(raw)) raw = raw.replace(/#.*$/, '');   // a bare value's own comment
    raw = raw.trim();
    out.push({ key: m[1].replace(/^["']|["']$/g, ''), value: parseValue(raw), start, end });
    i = end;
  }
  return out;
}

export function readToml(text) {
  const found = {};
  for (const e of entries(String(text))) if (!(e.key in found)) found[e.key] = e.value;
  const str = v => (typeof v === 'string' ? v : undefined);
  return {
    id: str(found.id),
    name: str(found.name),
    version: str(found.version),
    tags: Array.isArray(found.tags) ? found.tags : undefined,
  };
}

// plugin.toml with its `tags = [...]` line replaced by these tags, or added after the flat keys.
export function setTags(tomlText, tags) {
  const text = String(tomlText);
  const line = `tags = [${tags.map(t => JSON.stringify(t)).join(', ')}]`;
  const all = entries(text);
  const have = all.find(e => e.key === 'tags');
  if (have) return text.slice(0, have.start) + line + text.slice(have.end);
  if (!all.length) return `${line}\n${text}`;
  const after = all[all.length - 1].end;
  return `${text.slice(0, after)}\n${line}${text.slice(after)}`;
}
