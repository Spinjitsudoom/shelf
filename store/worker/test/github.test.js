import test from 'node:test';
import assert from 'node:assert/strict';
import { gh, GhError } from '../src/github.js';
import { fakeFetch, useFetch } from './helpers.js';

test("a refused GitHub call carries GitHub's reason, for the Worker's log", async () => {
  useFetch(fakeFetch({
    'POST /repos/a/b/pulls': { status: 422, json: { message: 'Validation Failed', errors: [{ resource: 'PullRequest', code: 'custom', message: 'No commits between a:main and c:x' }, { field: 'head', code: 'invalid' }] } },
    'GET /repos/a/b': { status: 404, json: undefined },
  }));
  await assert.rejects(gh('t', 'POST', '/repos/a/b/pulls', {}), e => e instanceof GhError && e.status === 422
    && e.message === 'GitHub POST /repos/a/b/pulls: 422 Validation Failed; No commits between a:main and c:x; head invalid');
  await assert.rejects(gh('t', 'GET', '/repos/a/b'), e => e instanceof GhError && e.message === 'GitHub GET /repos/a/b: 404');
});
