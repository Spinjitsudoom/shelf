# Running the store

Notes for the store's owner: how `main` is protected, how publishing gets past that, and what
the GitHub App needs. Do these once, when the repository is set up (and again if the app or
the key changes).

## The two checks

Every pull request runs two workflows. Their check names are what the ruleset requires, so
they must match exactly:

| Check name | Workflow | Runs on | What it does |
|---|---|---|---|
| `Check plugin` | `.github/workflows/check.yml` | `pull_request` | Loads the changed plugins with Shelf's checker and runs their tests. Runs the pull request's code, with no secrets and a read-only token. |
| `Sender and ownership` | `.github/workflows/review.yml` | `pull_request_target` | Who sent it, who owns the id, new tags, a version already published, and that nothing outside `plugins/<id>/` changes. Always the base branch's workflow and `tools/`, so a pull request can't change it; the pull request's files are only read as data. |

## Protecting main: a ruleset

Settings → Rules → Rulesets → New ruleset → New branch ruleset:

1. Name `main`, Enforcement status **Active**, Target branches: **Include default branch**.
2. Rules:
   - **Restrict deletions** and **Block force pushes**.
   - **Require a pull request before merging** (0 approvals is fine: you are the reviewer).
   - **Require status checks to pass**: add `Check plugin` and `Sender and ownership` (both
     from GitHub Actions).
3. Bypass list:
   - **Deploy keys**, Always allow: the Publish workflow pushes its "Publish plugins" commit
     with the store's deploy key (below).
   - **Repository admin**, For pull requests only: so you can merge your own maintenance pull
     requests (`owners.json`, `tags.json`, the README, `tools/`), which "Sender and ownership"
     turns down because they change more than a plugin folder.

## The publishing key

Publish (`.github/workflows/publish.yml`) checks out and pushes `main` with an SSH deploy key,
not the workflow's own token (which the ruleset would stop).

1. Make a key, with no passphrase:
   `ssh-keygen -t ed25519 -N "" -C "shelf-plugins publish" -f publish_key`
2. Settings → Deploy keys → Add deploy key: title `Publish`, paste `publish_key.pub`, tick
   **Allow write access**.
3. Settings → Secrets and variables → Actions → New repository secret: name
   `PUBLISH_DEPLOY_KEY`, value the whole of `publish_key` (the private half).
4. Delete both files from your computer.

Only `publish.yml` uses the secret, and it runs on pushes to `main` and when started by hand
from the Actions tab, never on pull request code. `review.yml` runs on `pull_request_target`,
where secrets are available, but it runs nothing from the pull request and doesn't use them;
`check.yml` runs on `pull_request`, which gets no secrets for a fork's pull request.

The push from the deploy key starts workflows again, but Publish only runs for changes under
`plugins/`, and its own commit changes `zips/`, `icons/`, `index.json` and `owners.json`.

## Who owns what

`owners.json` maps each id to the GitHub login that first sent it (logins are compared without
regard to case, and kept as first written). Publish finds the sender of each plugin it's about
to publish from the merged pull request that last changed its folder. It stops with an error,
and publishes nothing, when:

- someone other than the owner sent a new version: merge only the owner's, or change the owner
  in `owners.json` (a pull request of your own) if the id has really changed hands;
- there was a pull request but its sender can't be told (a bot other than the store's app, or
  the app's pull request without its `submitted-by` line): put the right owner in
  `owners.json`, then run Publish again from the Actions tab.

A plugin you push without a pull request is yours (`Spinjitsudoom`, shown as official).

## The GitHub App's permissions (for Task 7's app manifest)

The app "Shelf Plugin Store" is installed on the store and on the inbox fork only. Repository
permissions:

- **Contents: write**: the inbox's submission branches.
- **Workflows: write**: a submission branch starts from the store's `main`, so when the store's
  workflow files have changed the branch (and syncing the inbox with "merge upstream") brings
  those changes in, which GitHub only allows with this permission.
- **Pull requests: write**, **Issues: write** (labels and comments), **Checks: read** (the
  queue), **Metadata: read**.

No account permissions: sign-in only learns who the developer is. The Worker never uses all of
these at once: each token it asks for names its own (`store/worker/src/github.js`): the inbox's
can write contents and workflow files, the store's reads `main` and handles pull requests, the
queue's only reads.

If the app's name, and so its bot's login, isn't `shelf-plugin-store`, set it in two places:
the Worker's `APP_SLUG` (`store/worker/wrangler.toml`) and an Actions variable
`STORE_APP_SLUG` on the store (Settings → Secrets and variables → Actions → Variables). Only a
pull request opened by `<slug>[bot]` has its `submitted-by` line believed.
