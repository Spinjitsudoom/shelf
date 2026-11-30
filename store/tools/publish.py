"""Build the store's zips and index.json from the reviewed sources in plugins/.

    python tools/publish.py --base-url https://raw.githubusercontent.com/Spinjitsudoom/shelf-plugins/main

Runs on main after the owner merges a pull request (.github/workflows/publish.yml), so every
zip is built from exactly the code that was reviewed. For each plugins/<id>/ it builds
zips/<id>-<version>.zip (the same bytes every time: files in order, fixed dates, no
__pycache__, tests or dotfiles), takes its SHA-256 and lists it in index.json. Versions
already published stay listed; a published version is never rebuilt with different files
(change the version in plugin.toml instead).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import re
import sys
import tomllib
import zipfile
from pathlib import Path

ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
VERSION = re.compile(r"^\d+(\.\d+){0,2}$")
SKIP_DIRS = {"__pycache__", "tests", ".git", ".github"}


class PublishError(Exception):
    pass


def files_of(folder: Path) -> list[Path]:
    out = []
    for p in sorted(folder.rglob("*")):
        rel = p.relative_to(folder)
        if p.is_symlink():
            raise PublishError(f"{folder.name}: {rel} is a link; plugins can't carry links")
        if not p.is_file() or any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts):
            continue
        if p.suffix in (".pyc", ".pyo"):
            continue
        out.append(p)
    return out


def build_zip(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files_of(folder):
            info = zipfile.ZipInfo(p.relative_to(folder).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    return buf.getvalue()


def manifest(folder: Path) -> dict:
    try:
        m = tomllib.loads((folder / "plugin.toml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PublishError(f"{folder.name}: there's no plugin.toml") from None
    except tomllib.TOMLDecodeError as e:
        raise PublishError(f"{folder.name}: plugin.toml can't be read: {e}") from None
    for need in ("id", "name", "version", "author", "toolkit"):
        if not isinstance(m.get(need), str) or not m[need].strip():
            raise PublishError(f"{folder.name}: plugin.toml needs {need}")
    if m["id"] != folder.name or not ID.match(m["id"]):
        raise PublishError(f"{folder.name}: the folder must be named after the plugin's id ({m['id']})")
    if not VERSION.match(m["version"]):
        raise PublishError(f"{folder.name}: version {m['version']!r} should be like 1.2.0")
    return m


def publish(root: Path, base_url: str, today: str | None = None) -> list[str]:
    """Bring zips/ and index.json up to date with plugins/. Returns what was newly published."""
    today = today or dt.date.today().isoformat()
    index_path = root / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {"format": 1, "plugins": []}
    listed = {p["id"]: p for p in index["plugins"]}
    (root / "zips").mkdir(exist_ok=True)
    new = []
    for folder in sorted(p for p in (root / "plugins").iterdir() if p.is_dir()):
        m = manifest(folder)
        data = build_zip(folder)
        sha = hashlib.sha256(data).hexdigest()
        name = f"{m['id']}-{m['version']}.zip"
        entry = listed.setdefault(m["id"], {"id": m["id"], "versions": []})
        entry.update(name=m["name"], author=m["author"], summary=m.get("summary", ""),
                     what_it_uses=m.get("what_it_uses", ""), homepage=m.get("homepage", ""))
        have = next((v for v in entry["versions"] if v["version"] == m["version"]), None)
        if have:
            if have["sha256"] != sha:
                raise PublishError(f"{m['id']} {m['version']} is already published with other files: change its version in plugin.toml")
            continue
        (root / "zips" / name).write_bytes(data)
        entry["versions"].append({"version": m["version"], "toolkit": m["toolkit"], "url": f"{base_url.rstrip('/')}/zips/{name}",
                                  "sha256": sha, "size": len(data), "published": today})
        new.append(f"{m['id']} {m['version']}")
    index["plugins"] = sorted(listed.values(), key=lambda p: p["id"])
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    return new


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".", help="the store repository (has plugins/)")
    ap.add_argument("--base-url", required=True, help="where zips/ is served from")
    args = ap.parse_args()
    try:
        done = publish(Path(args.root), args.base_url)
    except PublishError as e:
        print(f"::error::{e}")
        sys.exit(1)
    print("\n".join(f"Published {d}" for d in done) or "Nothing new to publish")
