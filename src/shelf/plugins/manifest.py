"""A plugin's description file, plugin.toml: who it is, which toolkit versions it works with, what
it does with your data, and its two settings forms (each person's, and the server's).

    id = "song-of-the-day"        # lowercase letters, digits and dashes
    name = "Song of the Day"
    version = "1.0.0"
    author = "someone"
    toolkit = ">=1.0, <2"
    summary = "…"
    what_it_uses = "Your listening history."
    homepage = "https://…"        # optional

    [[settings]]                  # each person's own
    key = "skip_recent_days"
    label = "Don't pick songs I played in the last"
    type = "number"               # text, secret, number, switch, choice, multiline
    default = 30
    unit = "days"                 # optional: help, choices, unit, min, max

    [[server_settings]]           # one set for the server, filled in by the admin
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

TYPES = ("text", "secret", "number", "switch", "choice", "multiline")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


class ManifestError(ValueError):
    """What's wrong with a plugin.toml (or with settings given for it), in plain words."""


@dataclass
class Field:
    key: str
    label: str
    type: str
    default: object = None
    help: str = ""
    choices: list[str] = field(default_factory=list)
    unit: str = ""
    min: float | None = None
    max: float | None = None

    def json(self) -> dict:
        return {"key": self.key, "label": self.label, "type": self.type, "default": None if self.type == "secret" else self.default,
                "help": self.help, "choices": self.choices, "unit": self.unit, "min": self.min, "max": self.max}


@dataclass
class Manifest:
    id: str
    name: str
    version: str
    author: str
    toolkit: str
    summary: str = ""
    what_it_uses: str = ""
    homepage: str = ""
    settings: list[Field] = field(default_factory=list)
    server_settings: list[Field] = field(default_factory=list)


def _fields(raw, where: str) -> list[Field]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ManifestError(f"{where} must be a list of [[{where}]] entries")
    out, seen = [], set()
    for i, f in enumerate(raw):
        if not isinstance(f, dict):
            raise ManifestError(f"{where} #{i + 1} isn't a table")
        key, label, kind = f.get("key"), f.get("label"), f.get("type")
        if not isinstance(key, str) or not KEY.match(key):
            raise ManifestError(f"{where} #{i + 1} needs a key made of letters, digits and _")
        if key in seen:
            raise ManifestError(f"{where} has the key {key} twice")
        seen.add(key)
        if not isinstance(label, str) or not label.strip():
            raise ManifestError(f"{where} {key} needs a label")
        if kind not in TYPES:
            raise ManifestError(f"{where} {key} has type {kind!r}; it must be one of {', '.join(TYPES)}")
        choices = [str(c) for c in f.get("choices", [])]
        if kind == "choice" and not choices:
            raise ManifestError(f"{where} {key} is a choice with no choices")
        out.append(Field(key=key, label=label.strip(), type=kind, default=f.get("default"), help=str(f.get("help", "")),
                         choices=choices, unit=str(f.get("unit", "")), min=f.get("min"), max=f.get("max")))
    return out


def read(folder: Path) -> Manifest:
    """The plugin.toml in `folder`, checked. Raises ManifestError saying what's wrong."""
    path = Path(folder) / "plugin.toml"
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ManifestError("There's no plugin.toml") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ManifestError(f"plugin.toml can't be read: {e}") from None
    for need in ("id", "name", "version", "author", "toolkit"):
        if not isinstance(raw.get(need), str) or not raw[need].strip():
            raise ManifestError(f"plugin.toml needs {need}")
    if not ID.match(raw["id"]):
        raise ManifestError("The id must be lowercase letters, digits and dashes, like song-of-the-day")
    try:
        toolkit_fits(raw["toolkit"])
    except ValueError as e:
        raise ManifestError(f"toolkit {raw['toolkit']!r} isn't a version range: {e}") from None
    return Manifest(id=raw["id"], name=raw["name"].strip(), version=raw["version"].strip(), author=raw["author"].strip(),
                    toolkit=raw["toolkit"].strip(), summary=str(raw.get("summary", "")), what_it_uses=str(raw.get("what_it_uses", "")),
                    homepage=str(raw.get("homepage", "")), settings=_fields(raw.get("settings"), "settings"),
                    server_settings=_fields(raw.get("server_settings"), "server_settings"))


def _version(v: str) -> tuple[int, ...]:
    parts = v.strip().split(".")
    if not all(p.isdigit() for p in parts):
        raise ValueError(f"{v!r} isn't a version")
    return tuple(int(p) for p in parts) + (0,) * (3 - len(parts))


def toolkit_fits(spec: str, version: str = "1.0") -> bool:
    """Whether toolkit `version` is in a range like ">=1.0, <2" (>=, >, <=, <, ==; commas mean and)."""
    have = _version(version)
    for part in (p.strip() for p in spec.split(",") if p.strip()):
        m = re.match(r"^(>=|<=|==|>|<)\s*([\d.]+)$", part)
        if not m:
            raise ValueError(f"{part!r} isn't like >=1.0")
        op, want = m.group(1), _version(m.group(2))
        ok = {">=": have >= want, "<=": have <= want, "==": have == want, ">": have > want, "<": have < want}[op]
        if not ok:
            return False
    return True


def defaults(fields: list[Field]) -> dict:
    """Each setting's starting value."""
    return clean(fields, {})


def clean(fields: list[Field], values: dict) -> dict:
    """`values` made to fit the form: known keys only, numbers and switches turned into numbers and
    switches, numbers kept within min/max, missing ones from their default. A choice that isn't
    offered raises ManifestError."""
    out = {}
    for f in fields:
        v = values.get(f.key, f.default)
        if f.type == "number":
            if v in (None, ""):  # left blank: back to the default
                v = f.default
            try:
                v = float(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                raise ManifestError(f"{f.label}: a number, please") from None
            if v is not None:
                if f.min is not None:
                    v = max(v, f.min)
                if f.max is not None:
                    v = min(v, f.max)
                v = int(v) if float(v).is_integer() else v
        elif f.type == "switch":
            v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on") if v is not None else False
        elif f.type == "choice":
            v = f.choices[0] if v is None else str(v)
            if v not in f.choices:
                raise ManifestError(f"{f.label}: {v!r} isn't one of {', '.join(f.choices)}")
        else:
            v = "" if v is None else str(v)[:20000]
        out[f.key] = v
    return out
