// The review queue: open pull requests on the store, with who sent each, its image and where
// its review stands. Also the reading of pull requests that submit.js shares.

import { gh, installationToken, QUEUE_PERMISSIONS } from './github.js';

// The Worker may make 50 requests per call on Cloudflare's free plan: 3 to start, 2 per entry.
export const QUEUE_MAX = 20;

const FAILED = new Set(['failure', 'timed_out', 'cancelled', 'startup_failure']);

// Open pull requests on a repository, newest first (up to 300).
export async function openPulls(token, repo) {
  const all = [];
  for (let page = 1; page <= 3; page++) {
    const batch = await gh(token, 'GET', `/repos/${repo}/pulls?state=open&per_page=100&page=${page}`);
    all.push(...batch);
    if (batch.length < 100) break;
  }
  return all;
}

// Opened by this store's app (rather than by a person, or another bot).
export function byApp(env, pr) {
  const login = pr?.user?.login ?? '';
  return env.APP_SLUG ? login === `${env.APP_SLUG}[bot]` : login.endsWith('[bot]');
}

export function fromInbox(env, pr) {
  return byApp(env, pr) && pr.head?.repo?.full_name?.toLowerCase() === String(env.INBOX_REPO).toLowerCase();
}

// Who sent it: the hidden `submitted-by` line when the app opened it, else its author (like the
// store's tools/submitter.py). null when the app's pull request has no such line.
export function senderOf(env, pr) {
  if (!byApp(env, pr)) return pr?.user?.login ?? null;
  const m = /<!--\s*submitted-by:\s*([A-Za-z0-9-]+)\s*-->/.exec(pr.body ?? '');
  return m ? m[1] : null;
}

// {id, version} of the plugin it carries: from the app's hidden `plugin` line, else from a
// branch named like <login>/<id>-<version>. null when neither says.
export function pluginOf(env, pr) {
  let m;
  if (byApp(env, pr) && (m = /<!--\s*plugin:\s*([a-z0-9][a-z0-9-]*)\s+(\d+(?:\.\d+){0,2})\s*-->/.exec(pr.body ?? ''))) {
    return { id: m[1], version: m[2] };
  }
  if ((m = /^[^/]+\/([a-z0-9][a-z0-9-]*)-(\d+(?:\.\d+){0,2})$/.exec(pr?.head?.ref ?? ''))) return { id: m[1], version: m[2] };
  return null;
}

// checking | failed | ready | changes, from the head commit's check runs and the reviews.
export function prStatus(checkRuns, reviews, headSha) {
  const decisions = (reviews ?? [])
    .filter(r => ['APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'].includes(r.state))
    .sort((a, b) => String(a.submitted_at).localeCompare(String(b.submitted_at)));
  const last = decisions.at(-1);
  // changes asked for this very code; once sent again, the request was about older code
  if (last?.state === 'CHANGES_REQUESTED' && last.commit_id === headSha) return 'changes';
  const runs = checkRuns ?? [];
  // action_required: a fork's run waits for the owner to let it start
  if (!runs.length || runs.some(r => r.status !== 'completed' || r.conclusion === 'action_required')) return 'checking';
  if (runs.some(r => FAILED.has(r.conclusion))) return 'failed';
  return 'ready';
}

export async function queue(env) {
  const store = env.STORE_REPO;
  const token = await installationToken(env, store, QUEUE_PERMISSIONS);
  const pulls = (await openPulls(token, store)).slice(0, QUEUE_MAX);
  const items = await Promise.all(pulls.map(async pr => {
    const [runs, reviews] = await Promise.all([
      gh(token, 'GET', `/repos/${store}/commits/${pr.head.sha}/check-runs?per_page=100`),
      gh(token, 'GET', `/repos/${store}/pulls/${pr.number}/reviews?per_page=100`),
    ]);
    const plugin = pluginOf(env, pr);
    const sender = senderOf(env, pr);
    const headRepo = pr.head?.repo?.full_name;
    return {
      number: pr.number,
      url: pr.html_url,
      title: pr.title,
      id: plugin?.id ?? null,
      version: plugin?.version ?? null,
      sender,
      avatar: sender ? `https://github.com/${sender}.png` : null,
      // the branch's own image, by commit so the address is exact and the branch name can't confuse it
      icon: plugin && headRepo ? `https://raw.githubusercontent.com/${headRepo}/${pr.head.sha}/plugins/${plugin.id}/icon.png` : null,
      status: prStatus(runs?.check_runs, reviews, pr.head.sha),
      opened: pr.created_at,
    };
  }));
  return { items };
}
