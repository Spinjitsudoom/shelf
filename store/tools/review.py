"""The check's report on a plugin pull request: who sent it, who owns it, and new tags.

    PR_AUTHOR=login PR_BODY=text python3 -I tools/review.py [--plugins DIR] <plugin-id>...

--plugins is where the pull request's plugins/<id>/plugin.toml files were copied to (read as
data); the default is plugins/ in the current folder. owners.json, index.json and tags.json
are read from the current folder, which the workflow takes from the base branch.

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


def _sibling(name: str):
    """Another of the store's tools, from this same folder (the base branch's, never the pull request's)."""
    spec = importlib.util.spec_from_file_location(f"store_{name}", Path(__file__).with_name(f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def review(root: Path, changed_ids: list[str], sender: str, store_owner: str = STORE_OWNER,
           plugins_dir: Path | None = None) -> tuple[bool, str]:
    owners = _json(root / "owners.json", {})
    listed = {p["id"]: p for p in _json(root / "index.json", {"plugins": []})["plugins"]}
    known_tags = set(_json(root / "tags.json", []))
    for p in listed.values():
        known_tags.update(p.get("tags", []))
    plugins_dir = plugins_dir or root / "plugins"
    normal_tags = _sibling("publish").normal_tags
    ok = True
    lines = []
    if not sender:
        return False, "Can't tell who sent this pull request, so it can't be checked.\n"
    for pid in changed_ids:
        owner = owners.get(pid) or (store_owner if pid in listed else None)
        if owner is None:
            lines.append(f"- Sent by @{sender} (new plugin: {sender} will own `{pid}`)")
        elif owner.lower() == sender.lower():  # GitHub logins ignore case
            lines.append(f"- Sent by @{sender} (owner of `{pid}`)")
        else:
            ok = False
            lines.append(f"- `{pid}` belongs to @{owner}; only @{owner} can send new versions of it")
        try:
            m = tomllib.loads((plugins_dir / pid / "plugin.toml").read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue  # the plugin checker reports an unreadable manifest
        version = m.get("version")
        if version and any(v.get("version") == version for v in listed.get(pid, {}).get("versions", [])):
            ok = False
            lines.append(f"- Version {version} of `{pid}` is already published: change `version` in plugin.toml")
        tags = normal_tags(m.get("tags"))  # as they'll be published
        if tags:
            lines.append(f"- Tags: {', '.join(tags)}")
            lines += [f"  - New tag: {t}" for t in tags if t not in known_tags]
    return ok, "## Sender and ownership\n\n" + "\n".join(lines) + "\n"


if __name__ == "__main__":
    who_sent = _sibling("submitter").who_sent
    sender = who_sent({"user": {"login": os.environ.get("PR_AUTHOR", "")}, "body": os.environ.get("PR_BODY", "")})
    args = sys.argv[1:]
    plugins = None
    if args[:1] == ["--plugins"]:
        plugins, args = Path(args[1]), args[2:]
    ok, md = review(Path("."), args, sender, plugins_dir=plugins)
    print(md)
    sys.exit(0 if ok else 1)
