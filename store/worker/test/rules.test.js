import test from 'node:test';
import assert from 'node:assert/strict';
import { normalTag, checkTags, cleanFiles, pngSize, checkIcon, readToml, setTags } from '../src/rules.js';
import { b64, png } from './helpers.js';

const f = (path, text = 'x') => ({ path, base64: b64(text) });

test('tags are normalised, deduped and capped', () => {
  assert.deepEqual(checkTags(['Last FM', ' Lyrics', 'lyrics']).tags, ['last-fm', 'lyrics']);
  assert.match(checkTags(['a', 'b', 'c', 'd', 'e', 'f']).error, /at most 5/);
});

test('tag rules: 1 to 5, lowercase letters, digits and dashes, at most 20 characters', () => {
  assert.equal(normalTag('  Last__FM  '), 'last-fm');
  assert.equal(checkTags(['home']).error, null);
  assert.match(checkTags([]).error, /1 to 5/);
  assert.match(checkTags(['', '  ']).error, /1 to 5/);
  assert.match(checkTags('home').error, /list/);
  assert.match(checkTags(['-nope']).error, /lowercase letters, digits and dashes/);
  assert.match(checkTags(['a'.repeat(21)]).error, /at most 20 characters/);
  assert.match(checkTags(['vinyl!']).error, /lowercase letters/);
  assert.match(checkTags([3]).error, /list/);
});

test('junk is left out and paths are checked', () => {
  const r = cleanFiles([f('my/plugin.toml'), f('my/.git/HEAD'), f('my/__pycache__/x.pyc'), f('my/.DS_Store')]);
  assert.deepEqual(r.files.map(x => x.path), ['plugin.toml']);
  assert.match(cleanFiles([f('a/x'), f('b/y')]).error, /one folder/);
  assert.match(cleanFiles([f('a/../x')]).error, /path/);
});

test('compiled Python (.pyc, .pyo) is left out wherever it is, like the store\'s zips', () => {
  const r = cleanFiles([f('my/plugin.toml'), f('my/plugin.pyc'), f('my/lib/x.pyo'), f('my/lib/x.py'), f('my/notes.pyc.txt')]);
  assert.equal(r.error, null);
  assert.deepEqual(r.files.map(x => x.path), ['plugin.toml', 'lib/x.py', 'notes.pyc.txt']);
});

test('junk is left out before the paths are checked, so odd names inside it don\'t stop a send', () => {
  const r = cleanFiles([f('my/plugin.toml'), f('my/.git/refs/odd\\name'), f('my/.venv/lib/../../x'),
    f('my/__pycache__/a\u0001b'), f('/.git/x'), f('my/.DS_Store')]);
  assert.equal(r.error, null);
  assert.deepEqual(r.files.map(x => x.path), ['plugin.toml']);
  assert.match(cleanFiles([f('my/plugin.toml'), f('my/../x')]).error, /path/);   // a real file's path still counts
  assert.match(cleanFiles([f('my/plugin.toml'), f('my/./x')]).error, /path/);
});

test('the folder is the id, and files carry their bytes', () => {
  const r = cleanFiles([f('my-plugin/plugin.toml', 'id = "my-plugin"'), f('my-plugin/pages/index.html', '<p>')]);
  assert.equal(r.error, null);
  assert.equal(r.id, 'my-plugin');
  assert.deepEqual(r.files.map(x => x.path), ['plugin.toml', 'pages/index.html']);
  assert.equal(new TextDecoder().decode(r.files[1].bytes), '<p>');
});

test('bad paths are refused', () => {
  for (const p of ['/etc/passwd', 'a/./x', 'a//x', 'a/b/..', 'C:/x/y', 'a\\..\\x', 'a/x\u0000y', 'a/']) {
    assert.match(cleanFiles([f(p)]).error ?? '', /path/, p);
  }
  assert.match(cleanFiles([f('plugin.toml')]).error, /one folder/);
  assert.match(cleanFiles([f('a/x'), f('a/x')]).error, /twice/);
  assert.match(cleanFiles([{ path: 'a/x', base64: '***' }]).error, /couldn't be read/);
  assert.match(cleanFiles([{ path: 'a/x' }]).error, /couldn't be read/);
  assert.match(cleanFiles([]).error, /folder/);
  assert.match(cleanFiles('nope').error, /folder/);
  assert.match(cleanFiles([f('.venv/x')]).error, /folder/);   // nothing left once the junk is out
});

test('at most 300 files and 5 MB, counted without the junk', () => {
  const many = Array.from({ length: 301 }, (_, i) => f(`a/f${i}`));
  const r = cleanFiles(many);
  assert.match(r.error, /300/);
  assert.equal(r.tooBig, true);
  const junk = Array.from({ length: 400 }, (_, i) => f(`a/.git/objects/${i}`));
  assert.equal(cleanFiles([f('a/plugin.toml'), ...junk]).error, null);
  const big = { path: 'a/big.bin', base64: Buffer.alloc(5_000_001).toString('base64') };
  const r2 = cleanFiles([big]);
  assert.match(r2.error, /5 MB/);
  assert.equal(r2.tooBig, true);
  assert.equal(cleanFiles([{ path: 'a/ok.bin', base64: Buffer.alloc(4_000_000).toString('base64') }]).error, null);
});

test('icon rules', () => {
  assert.deepEqual(pngSize(png(512, 300)), [512, 300]);
  assert.equal(pngSize(new TextEncoder().encode('GIF89a')), null);
  assert.equal(checkIcon(undefined), "There's no icon.png");
  assert.equal(checkIcon(new TextEncoder().encode('GIF89a')), "icon.png isn't a PNG");
  assert.equal(checkIcon(png(300, 200)), 'icon.png must be square (it\'s 300×200)');
  assert.equal(checkIcon(png(128, 128)), 'icon.png must be at least 256×256 (it\'s 128×128)');
  assert.equal(checkIcon(png(512, 512, 500_001)), 'icon.png must be at most 500 KB (it\'s 501 KB)');
  assert.equal(checkIcon(png(512, 512)), null);
});

const TOML = `# a plugin
id = "lastfm-scrobbler"
name = "Last.fm \\"scrobbler\\""
version = '1.0.0'
author = "Marlow"
summary = """
id = "not-this"
"""
tags = ["Lyrics", "home"]  # mine

[[settings]]
key = "user"
tags = ["not-these"]
`;

test('readToml reads triple-quoted strings, basic and literal, over several lines', () => {
  const text = 'id = \'\'\'x\'\'\'\nname = """\nMulti \\\n   line \\u00e9"""\nversion = """1.0"""\nsummary = \'\'\'\nraw \\n\nkept\'\'\'\ntags = ["a"]\n';
  assert.deepEqual(readToml(text), { id: 'x', name: 'Multi line \u00e9', version: '1.0', tags: ['a'] });
});

test('readToml reads the flat keys before the first table', () => {
  assert.deepEqual(readToml(TOML), { id: 'lastfm-scrobbler', name: 'Last.fm "scrobbler"', version: '1.0.0', tags: ['Lyrics', 'home'] });
  assert.deepEqual(readToml('id = "x"\r\nversion = "2"\r\n'), { id: 'x', name: undefined, version: '2', tags: undefined });
  assert.deepEqual(readToml('tags = [\n  "a",\n  "b",\n]\nid = "y"\n').id, 'y');
});

test('setTags replaces the tags line, or adds one before the first table', () => {
  const out = setTags(TOML, ['lyrics', 'last-fm']);
  assert.match(out, /^tags = \["lyrics", "last-fm"\]$/m);
  assert.deepEqual(readToml(out).tags, ['lyrics', 'last-fm']);
  assert.match(out, /tags = \["not-these"\]/);   // the table's own key stays
  const none = 'id = "x"\nversion = "1.0.0"\n\n[[settings]]\nkey = "a"\n';
  const added = setTags(none, ['home']);
  assert.equal(added, 'id = "x"\nversion = "1.0.0"\ntags = ["home"]\n\n[[settings]]\nkey = "a"\n');
  const multi = 'id = "x"\ntags = [\n  "a",\n  "b",\n]\nversion = "1"\n';
  assert.equal(setTags(multi, ['c']), 'id = "x"\ntags = ["c"]\nversion = "1"\n');
});
