"""Who sent the plugins a merged pull request changed.

    python tools/submitter.py <commit-sha>

Prints one `id=login` line per plugin folder the pull request touched, for publish.py's
--submitter. Prints nothing when the commit has no pull request (a push by hand).
Needs GITHUB_TOKEN and GITHUB_REPOSITORY in the environment.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request

SUBMITTED_BY = re.compile(r"<!--\s*submitted-by:\s*([A-Za-z0-9-]+)\s*-->")


def who_sent(pr: dict) -> str:
    """The sender: the `submitted-by` line when the store's app opened the pull request, else its author.

    A bot with no such line is unknown: returns "".
    """
    login = pr["user"]["login"]
    if login.endswith("[bot]"):
        found = SUBMITTED_BY.search(pr.get("body") or "")
        return found.group(1) if found else ""
    return login


def pairs(pr: dict, files: list[dict]) -> list[str]:
    sender = who_sent(pr)
    ids = []
    for f in files:
        parts = f["filename"].split("/")
        if len(parts) > 2 and parts[0] == "plugins" and parts[1] not in ids:
            ids.append(parts[1])
    return [f"{i}={sender}" for i in sorted(ids)]


def lookup(repo: str, sha: str, get) -> list[str]:
    """get(path) returns the decoded JSON of a GitHub API path."""
    prs = get(f"/repos/{repo}/commits/{sha}/pulls")
    if not prs:
        return []
    pr = prs[0]
    return pairs(pr, get(f"/repos/{repo}/pulls/{pr['number']}/files?per_page=100"))


def api_get(path: str):
    req = urllib.request.Request("https://api.github.com" + path, headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


if __name__ == "__main__":
    print("\n".join(lookup(os.environ["GITHUB_REPOSITORY"], sys.argv[1], api_get)))
