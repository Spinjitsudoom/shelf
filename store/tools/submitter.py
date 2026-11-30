"""Who sent each plugin that's waiting to be published.

    python tools/submitter.py [--root DIR]

A plugin is waiting when the version in its plugins/<id>/plugin.toml isn't in index.json yet.
For each one, the sender is found from the last commit that touched plugins/<id>/ and the
pull request that brought that commit into main. Prints one `id=login` line per waiting
plugin that came through a pull request, for publish.py's --submitter: `id=` (no login) when
there is a pull request but who sent it can't be told, which publish.py refuses. Prints no
line for a plugin with no pull request (the store owner's own push).

Needs GITHUB_TOKEN and GITHUB_REPOSITORY in the environment, and the store's whole history
(fetch-depth: 0). STORE_APP_SLUG names the store's GitHub App (default shelf-plugin-store):
only its bot's `submitted-by` line is believed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tomllib
import urllib.request
from pathlib import Path

SUBMITTED_BY = re.compile(r"<!--\s*submitted-by:\s*([A-Za-z0-9-]+)\s*-->")
DEFAULT_APP_SLUG = "shelf-plugin-store"


def who_sent(pr: dict, app_slug: str | None = None) -> str:
    """The sender: the `submitted-by` line when the store's own app opened the pull request, else its author.

    Any other bot, or the store's app with no such line, is unknown: returns "".
    """
    slug = app_slug or os.environ.get("STORE_APP_SLUG") or DEFAULT_APP_SLUG
    login = pr["user"]["login"]
    if login == f"{slug}[bot]":
        found = SUBMITTED_BY.search(pr.get("body") or "")
        return found.group(1) if found else ""
    if login.endswith("[bot]"):
        return ""
    return login


def pending(root: Path) -> list[str]:
    """The plugin ids whose plugin.toml version isn't published yet (an unreadable one is left to publish.py)."""
    index_path = root / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {"plugins": []}
    published = {(p.get("id"), v.get("version")) for p in index.get("plugins", []) for v in p.get("versions", [])}
    out = []
    for folder in sorted(p for p in (root / "plugins").iterdir() if p.is_dir()):
        try:
            version = tomllib.loads((folder / "plugin.toml").read_text(encoding="utf-8")).get("version")
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            continue
        if isinstance(version, str) and (folder.name, version) not in published:
            out.append(folder.name)
    return out


def last_commit(root: Path, pid: str) -> str:
    """The last commit on the checked-out branch that changed plugins/<pid>/."""
    return subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%H", "--", f"plugins/{pid}"],
                          check=True, capture_output=True, text=True).stdout.strip()


def sender_of(repo: str, sha: str, get) -> str | None:
    """Who sent the merged pull request that brought commit `sha` in: None when there's no pull
    request (a push by hand), "" when there is one but its sender can't be told."""
    prs = get(f"/repos/{repo}/commits/{sha}/pulls") or []
    if not prs:
        return None
    merged = [pr for pr in prs if pr.get("merged_at")]
    return who_sent(merged[0]) if merged else ""


def lookup(repo: str, root: Path, get) -> list[str]:
    """get(path) returns the decoded JSON of a GitHub API path."""
    out = []
    for pid in pending(root):
        sha = last_commit(root, pid)
        if not sha:
            continue
        sender = sender_of(repo, sha, get)
        if sender is not None:
            out.append(f"{pid}={sender}")
    return out


def api_get(path: str):
    req = urllib.request.Request("https://api.github.com" + path, headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".", help="the store repository (has plugins/ and index.json)")
    args = ap.parse_args()
    print("\n".join(lookup(os.environ["GITHUB_REPOSITORY"], Path(args.root), api_get)))
