// Tags already in use: the store's starter list (tags.json) plus every tag on a listed plugin,
// with how many listed plugins carry each. A tag only on a waiting submission isn't here: it
// becomes public once a plugin carrying it is published.

import { storeFile } from './github.js';

export async function tags(env) {
  const [starter, index] = await Promise.all([
    storeFile(env, 'tags.json', []),
    storeFile(env, 'index.json', { plugins: [] }),
  ]);
  const counts = new Map();
  for (const t of Array.isArray(starter) ? starter : starter?.tags ?? []) {
    if (typeof t === 'string') counts.set(t, 0);
  }
  for (const p of Array.isArray(index?.plugins) ? index.plugins : []) {
    for (const t of new Set(Array.isArray(p.tags) ? p.tags : [])) {
      if (typeof t === 'string') counts.set(t, (counts.get(t) ?? 0) + 1);
    }
  }
  const list = [...counts].map(([tag, count]) => ({ tag, count }));
  list.sort((a, b) => b.count - a.count || (a.tag < b.tag ? -1 : a.tag > b.tag ? 1 : 0));
  return { tags: list };
}
