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
    permissions = ["history", "network"]   # history, my_music, playback, overlay, network; no key = made before permissions

    [[settings]]                  # each person's own
    key = "skip_recent_days"
    label = "Don't pick songs I played in the last"
    type = "number"               # text, secret, number, switch, choice, multiline, playlists
    default = 30
    unit = "days"                 # optional: help, choices, unit, min, max

    [[server_settings]]           # one set for the server, filled in by the admin
"""

from __future__ import annotations

import re
import struct
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

TYPES = ("text", "secret", "number", "switch", "choice", "multiline", "playlists")
MAX_PLAYLISTS = 500   # ids a playlists setting keeps
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
# Words Shelf uses for its own addresses under /api/plugins/ (/api/plugins/store/<id>/install …):
# a plugin with one of these ids would share them.
RESERVED_IDS = frozenset({"store"})
KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,19}$")
TAGS_MAX = 5
ICON_MIN = 256
ICON_MAX_BYTES = 500_000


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
        default = None if self.type == "secret" else "" if self.type == "playlists" else self.default
        return {"key": self.key, "label": self.label, "type": self.type, "default": default,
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
    tags: list[str] = field(default_factory=list)
    settings: list[Field] = field(default_factory=list)
    server_settings: list[Field] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)  # as written, lowercase, no repeats
    legacy: bool = False                                  # no `permissions` key at all

    @property
    def wants(self) -> frozenset[str]:
        """The permissions this plugin asks for: the frozen legacy set when legacy, else the known ones it lists."""
        from . import LEGACY_PERMISSIONS, PERMISSIONS
        return frozenset(LEGACY_PERMISSIONS) if self.legacy else frozenset(self.permissions) & frozenset(PERMISSIONS)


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
        if kind == "playlists" and where != "settings":
            raise ManifestError(f"{where} {key}: playlists is for each person's own settings ([[settings]])")
        choices = [str(c) for c in f.get("choices", [])]
        if kind == "choice" and not choices:
            raise ManifestError(f"{where} {key} is a choice with no choices")
        out.append(Field(key=key, label=label.strip(), type=kind, default=[] if kind == "playlists" else f.get("default"), help=str(f.get("help", "")),
                         choices=choices, unit=str(f.get("unit", "")), min=f.get("min"), max=f.get("max")))
    return out


def normal_tag(text: str) -> str:
    """A tag typed loosely ("Last FM", "  Lyrics") as it's kept: lowercase, trimmed, spaces and underscores as dashes."""
    return re.sub(r"[ _]+", "-", str(text).strip().lower())


def _tags(raw) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(t, str) for t in raw):
        raise ManifestError("plugin.toml `tags` must be a list of words, like tags = [\"home\", \"lyrics\"]")
    out = []
    for t in map(normal_tag, raw):
        if t not in out:
            out.append(t)
    if len(out) > TAGS_MAX:
        raise ManifestError(f"plugin.toml has more than {TAGS_MAX} tags: at most {TAGS_MAX} tags")
    for t in out:
        if not TAG.match(t):
            raise ManifestError(f"Tag '{t}' must be lowercase letters, digits and dashes, at most 20 characters")
    return out


PERMISSION_NAME = re.compile(r"^[a-z_]{1,32}$")


def _permissions(raw) -> list[str]:
    bad = ManifestError('plugin.toml `permissions` must be a list of names, like permissions = ["network"]')
    if not isinstance(raw, list) or not all(isinstance(p, str) for p in raw):
        raise bad
    out = []
    for p in (p.strip().lower() for p in raw):
        if not PERMISSION_NAME.match(p):
            raise bad
        if p not in out:
            out.append(p)
    return out


def icon_problem(folder: Path) -> str | None:
    """What's wrong with the folder's icon.png as a sentence, or None when it's fine."""
    path = Path(folder) / "icon.png"
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            head = f.read(24)
    except OSError:
        return "There's no icon.png"
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return "icon.png isn't a PNG"
    w, h = struct.unpack(">II", head[16:24])
    if w != h:
        return f"icon.png must be square (it's {w}×{h})"
    if w < ICON_MIN:
        return f"icon.png must be at least {ICON_MIN}×{ICON_MIN} (it's {w}×{h})"
    if size > ICON_MAX_BYTES:
        return f"icon.png must be at most {ICON_MAX_BYTES // 1000} KB (it's {-(-size // 1000)} KB)"
    return None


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
    if raw["id"] in RESERVED_IDS:
        raise ManifestError(f"The id {raw['id']!r} is a word Shelf uses for its own addresses: pick another, like {raw['id']}-plus")
    try:
        toolkit_fits(raw["toolkit"])
    except ValueError as e:
        raise ManifestError(f"toolkit {raw['toolkit']!r} isn't a version range: {e}") from None
    return Manifest(id=raw["id"], name=raw["name"].strip(), version=raw["version"].strip(), author=raw["author"].strip(),
                    toolkit=raw["toolkit"].strip(), summary=str(raw.get("summary", "")), what_it_uses=str(raw.get("what_it_uses", "")),
                    homepage=str(raw.get("homepage", "")), tags=_tags(raw.get("tags")), settings=_fields(raw.get("settings"), "settings"),
                    server_settings=_fields(raw.get("server_settings"), "server_settings"),
                    permissions=_permissions(raw["permissions"]) if "permissions" in raw else [], legacy="permissions" not in raw)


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


def playlist_ids(v) -> list[int]:
    """A playlists setting's value as plugin code gets it: positive ids, no repeats, in order, at most
    MAX_PLAYLISTS. Takes a list (other things in it are dropped) or the text the apps show ("1,3")."""
    if isinstance(v, str):
        raw = [int(d) for d in re.findall(r"\d+", v)]
    elif isinstance(v, (list, tuple)):
        raw = [int(x) for x in v if isinstance(x, (int, float)) and not isinstance(x, bool) and float(x).is_integer()]
    else:
        raw = []
    return list(dict.fromkeys(i for i in raw if i > 0))[:MAX_PLAYLISTS]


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
        elif f.type == "playlists":
            v = playlist_ids(v)
        elif f.type == "choice":
            v = f.choices[0] if v is None else str(v)
            if v not in f.choices:
                raise ManifestError(f"{f.label}: {v!r} isn't one of {', '.join(f.choices)}")
        else:
            v = "" if v is None else str(v)[:20000]
        out[f.key] = v
    return out
