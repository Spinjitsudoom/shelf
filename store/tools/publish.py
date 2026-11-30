"""Build the store's zips and index.json from the reviewed sources in plugins/.

    python tools/publish.py --base-url https://raw.githubusercontent.com/Spinjitsudoom/shelf-plugins/main

Runs on main after the owner merges a pull request (.github/workflows/publish.yml), so every
zip is built from exactly the code that was reviewed. For each plugins/<id>/ it builds
zips/<id>-<version>.zip (files in order, fixed dates and modes, no
__pycache__, tests or dotfiles), takes its SHA-256 and lists it in index.json. Versions
already published stay listed; a published version is never rebuilt with different files
(change the version in plugin.toml instead). A version counts as unchanged when its files are
the same, even if this computer compresses them into other zip bytes than the one that
published it.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import re
import shutil
import sys
import tomllib
import zipfile
from pathlib import Path

ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
VERSION = re.compile(r"^\d+(\.\d+){0,2}$")
SKIP_DIRS = {"__pycache__", "tests", ".git", ".github"}
TAGS_MAX = 5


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


def normal_tags(raw) -> list[str]:
    """plugin.toml's tags as the store keeps them, the way Shelf reads them (shelf.plugins.manifest.normal_tag):
    lowercase, trimmed, runs of spaces and underscores as one dash; duplicates and non-words dropped, at most 5."""
    out = []
    for t in raw if isinstance(raw, list) else []:
        if not isinstance(t, str):
            continue
        t = re.sub(r"[ _]+", "-", t.strip().lower())
        if t and t not in out:
            out.append(t)
    return out[:TAGS_MAX]


def labels(raw) -> list[str]:
    """The labels of a [[settings]] or [[server_settings]] list, for the store page's details."""
    return [f["label"].strip() for f in raw if isinstance(f, dict) and isinstance(f.get("label"), str)
            and f["label"].strip()] if isinstance(raw, list) else []


def same_login(a: str, b: str) -> bool:
    """GitHub logins ignore case."""
    return a.lower() == b.lower()


def build_zip(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files_of(folder):
            info = zipfile.ZipInfo(p.relative_to(folder).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    return buf.getvalue()


def same_files(zip_path: Path, folder: Path) -> bool:
    """Whether a published zip holds exactly the files the plugin's folder would go out with now."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            inside = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
    except (OSError, zipfile.BadZipFile):
        return False
    return inside == {p.relative_to(folder).as_posix(): p.read_bytes() for p in files_of(folder)}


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


def publish(root: Path, base_url: str, today: str | None = None, submitters: dict[str, str] | None = None,
            store_owner: str = "Spinjitsudoom") -> list[str]:
    """Bring zips/, icons/, owners.json and index.json up to date with plugins/. Returns what was newly published.

    submitters maps a plugin id to the login that sent it (from the merged pull request; "" when
    there was a pull request but its sender can't be told: refused unless owners.json already
    names the id's owner, set by hand). The first sender
    owns an id for good, kept as first written; with no pull request the store owner does. A new
    version sent by anyone but the id's owner is refused.
    """
    today = today or dt.date.today().isoformat()
    index_path = root / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {"format": 1, "plugins": []}
    listed = {p["id"]: p for p in index["plugins"]}
    owners_path = root / "owners.json"
    owners = json.loads(owners_path.read_text()) if owners_path.exists() else {}
    submitters = submitters or {}
    base = base_url.rstrip("/")
    (root / "zips").mkdir(exist_ok=True)
    new = []
    for folder in sorted(p for p in (root / "plugins").iterdir() if p.is_dir()):
        m = manifest(folder)
        if not (folder / "icon.png").is_file():
            raise PublishError(f"{m['id']}: needs icon.png")
        data = build_zip(folder)
        sha = hashlib.sha256(data).hexdigest()
        name = f"{m['id']}-{m['version']}.zip"
        entry = listed.setdefault(m["id"], {"id": m["id"], "versions": []})
        entry.update(name=m["name"], author=m["author"], summary=m.get("summary", ""),
                     what_it_uses=m.get("what_it_uses", ""), homepage=m.get("homepage", ""),
                     tags=normal_tags(m.get("tags")), settings=labels(m.get("settings")),
                     server_settings=labels(m.get("server_settings")))
        have = next((v for v in entry["versions"] if v["version"] == m["version"]), None)
        if have:
            published = root / "zips" / name
            if published.is_file() and hashlib.sha256(published.read_bytes()).hexdigest() != have["sha256"]:
                raise PublishError(f"zips/{name} isn't what index.json lists for it (sha256 {have['sha256']}): "
                                   "put the published zip back")
            # The same files are the same version, even when this computer's zlib compresses them
            # into other bytes than the one that published it did (zlib and zlib-ng differ).
            if have["sha256"] != sha and not same_files(published, folder):
                raise PublishError(f"{m['id']} {m['version']} is already published with other files: change its version in plugin.toml")
            continue
        if m["id"] in submitters:
            sender = submitters[m["id"]]
            owner = owners.get(m["id"])
            if not sender and not owner:
                # The sender stays unknown on every run (it's the same last commit), so the way out
                # is an owner written into owners.json by hand, which is then used.
                raise PublishError(f"{m['id']}: can't tell who sent it (the pull request has no known sender); "
                                   "set its owner in owners.json by hand, then run Publish again")
            if sender and owner and not same_login(owner, sender):
                raise PublishError(f"{m['id']} belongs to {owner}, but {sender} sent {m['version']}: "
                                   "only its owner can send new versions (or change owners.json by hand)")
        (root / "zips" / name).write_bytes(data)
        (root / "icons").mkdir(exist_ok=True)
        icon_name = f"{m['id']}-{m['version']}.png"
        shutil.copyfile(folder / "icon.png", root / "icons" / icon_name)
        entry["icon"] = f"{base}/icons/{icon_name}"
        owners.setdefault(m["id"], submitters.get(m["id"], store_owner))
        entry["versions"].append({"version": m["version"], "toolkit": m["toolkit"], "url": f"{base}/zips/{name}",
                                  "sha256": sha, "size": len(data), "published": today})
        new.append(f"{m['id']} {m['version']}")
    for pid, entry in listed.items():
        login = owners.get(pid, store_owner)
        entry.update(author=login, author_avatar=f"https://github.com/{login}.png", official=same_login(login, store_owner))
    owners_path.write_text(json.dumps(dict(sorted(owners.items())), indent=2) + "\n")
    index["plugins"] = sorted(listed.values(), key=lambda p: p["id"])
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    return new


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".", help="the store repository (has plugins/)")
    ap.add_argument("--base-url", required=True, help="where zips/ is served from")
    ap.add_argument("--submitter", action="append", default=[], metavar="ID=LOGIN",
                    help="who sent a plugin in the merged pull request (repeatable)")
    ap.add_argument("--store-owner", default="Spinjitsudoom")
    args = ap.parse_args()
    try:
        done = publish(Path(args.root), args.base_url,
                       submitters=dict(s.split("=", 1) for s in args.submitter if "=" in s), store_owner=args.store_owner)
    except PublishError as e:
        print(f"::error::{e}")
        sys.exit(1)
    print("\n".join(f"Published {d}" for d in done) or "Nothing new to publish")
