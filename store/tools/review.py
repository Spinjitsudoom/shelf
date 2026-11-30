"""The check's report on a plugin pull request: who sent it, who owns it, and new tags.

    PR_AUTHOR=login PR_BODY=text python tools/review.py <plugin-id>...

Prints markdown (the workflow appends it to the run's summary) and exits 1 when the pull
request can't be accepted: the plugin belongs to someone else, or the version is already
published. The ids are the plugin folders the pull request changes.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tomllib
from pathlib import Path

STORE_OWNER = "Spinjitsudoom"


def _who_sent():
    spec = importlib.util.spec_from_file_location("store_submitter", Path(__file__).with_name("submitter.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.who_sent


def _json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def review(root: Path, changed_ids: list[str], sender: str, store_owner: str = STORE_OWNER) -> tuple[bool, str]:
    owners = _json(root / "owners.json", {})
    listed = {p["id"]: p for p in _json(root / "index.json", {"plugins": []})["plugins"]}
    known_tags = set(_json(root / "tags.json", []))
    for p in listed.values():
        known_tags.update(p.get("tags", []))
    ok = True
    lines = []
    if not sender:
        return False, "Can't tell who sent this pull request, so it can't be checked.\n"
    for pid in changed_ids:
        owner = owners.get(pid) or (store_owner if pid in listed else None)
        if owner is None:
            lines.append(f"- Sent by @{sender} (new plugin: {sender} will own `{pid}`)")
        elif owner == sender:
            lines.append(f"- Sent by @{sender} (owner of `{pid}`)")
        else:
            ok = False
            lines.append(f"- `{pid}` belongs to @{owner}; only @{owner} can send new versions of it")
        try:
            m = tomllib.loads((root / "plugins" / pid / "plugin.toml").read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue  # the plugin checker reports an unreadable manifest
        version = m.get("version")
        if version and any(v.get("version") == version for v in listed.get(pid, {}).get("versions", [])):
            ok = False
            lines.append(f"- Version {version} of `{pid}` is already published: change `version` in plugin.toml")
        tags = [t for t in m.get("tags", []) if isinstance(t, str)]
        if tags:
            lines.append(f"- Tags: {', '.join(tags)}")
            lines += [f"  - New tag: {t}" for t in tags if t not in known_tags]
    return ok, "## Sender and ownership\n\n" + "\n".join(lines) + "\n"


if __name__ == "__main__":
    who_sent = _who_sent()
    sender = who_sent({"user": {"login": os.environ.get("PR_AUTHOR", "")}, "body": os.environ.get("PR_BODY", "")})
    ok, md = review(Path("."), sys.argv[1:], sender)
    print(md)
    sys.exit(0 if ok else 1)
