# Plugins stage 3 — the store

Spec: docs/superpowers/specs/2026-11-29-plugins-design.md ("The store", "Lifecycle", "Stages").
Owner was asleep when this was planned ("do what needs to be done"); the GitHub repository
itself and the store page on the owner's site are outward-facing, so they wait for the owner's
OK. Everything else is built and tested against a local copy of the store.

## Decisions (builder's, recorded for the owner)

- **Where the store lives:** a GitHub repository `Spinjitsudoom/shelf-plugins`. Its seed is kept
  in this repo at `store/` until the owner creates it. Shelf reads
  `https://raw.githubusercontent.com/Spinjitsudoom/shelf-plugins/main/index.json`
  (config `plugin_store_url` overrides it; file:// works, for testing).
- **Review flow:** a developer opens a pull request adding `plugins/<id>/` (the source). CI runs
  `python -m shelf.plugins.check plugins/<id>` and posts the report. The owner reviews the source
  and merges. On main, a workflow builds `zips/<id>-<version>.zip` from the merged source, takes
  its SHA-256 and writes `index.json`. So the zip is always built from exactly the reviewed code.
  An issue form ("Submit a plugin": a link to the code) is there for people who don't do pull
  requests; the owner brings those in by hand.
- **index.json:** `{"format": 1, "plugins": [{id, name, author, summary, what_it_uses, homepage,
  versions: [{version, toolkit, url, sha256, size, published}]}]}`. Shelf offers the newest
  version whose toolkit range fits; others show "Needs a newer Shelf".
- **Install:** only ids and versions the index lists; download (cap 50 MB), check SHA-256,
  unpack safely (no absolute paths, `..`, links; at most 2,000 files and 200 MB unpacked; one
  top folder is stripped) into `plugins/<id>/.new-<version>`, check plugin.toml (id and version
  must match the listing), move to `plugins/<id>/<version>/`, load. A fresh install turns it on
  for the server (the admin chose it); people still turn on personal plugins themselves.
  If it doesn't load, the new folder is removed and the old version stays.
- **Update:** the same install with the newer version; once it loads, older version folders
  are deleted. Settings and data carry over (they're keyed by id).
- **Remove:** store plugins only (developer ones live in plugins-dev). Deletes `plugins/<id>/`.
  "Remove and delete its data" also forgets settings, storage and log.
- **Update checks:** the store is read every 6 hours (with Shelf's own update check loop
  timing) and when Admin → Plugins opens (cached 10 min). Admin shows "Update to x.y".
  "Install plugin updates by themselves" (off by default) installs them at the check.
- **Checker (`shelf.plugins.check`):** inside Shelf so developers run the same check locally.
  Hard failures: plugin.toml invalid, it doesn't load, its tests fail. Flags for the reviewer:
  imports beyond the standard library, Shelf's bundled packages, `shelf.plugins` and its own
  folder/vendor; risky calls (subprocess, os.system/popen/exec*, eval/exec/compile,
  `__import__`/importlib, socket, ctypes, pickle/marshal loads, open() on an absolute path,
  shutil.rmtree, os.remove outside its folder can't be told statically so any os.remove/unlink
  is flagged). Markdown report; exit 1 on hard failures.
- **Apps:** Admin → Plugins on the web gets the store list (install, update, remove, auto
  updates). Android's Admin is the web page, so it comes along. With no plugins, Settings →
  Plugins on web and Android stops saying "Coming soon" and says no plugins are installed yet.

## Steps

1. `shelf.plugins.store`: index fetch/parse/cache, listing, install/update/remove, safe unzip,
   auto updates; tests with a local index and zips (bad hash, wrong id, traversal, too big,
   failed load keeps the old version, update drops old folder, remove with/without data).
2. Endpoints: `GET /api/admin/plugins/store`, `POST /api/admin/plugins/store/{pid}/install`,
   `DELETE /api/admin/plugins/{pid}?data=1`, `PUT /api/admin/plugins/store/auto-update`;
   `update` on each admin item; background check. Tests.
3. Web Admin → Plugins store UI; Settings wording; sw.js bump. Headless check.
4. Android Settings wording (empty list). Tests.
5. `shelf.plugins.check` + tests.
6. `store/` seed: README, index.json, workflows (check on PR, publish on main), issue form,
   `tools/publish.py` (build zips + index) with tests; the four examples as first entries.
7. Docs (FEATURES), full suites, review, fixes, push.
