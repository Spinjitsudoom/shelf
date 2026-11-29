"""A plugin's theme (theme.toml): colour sets for dark and light, which every app can apply, and
optionally theme.css for the web and desktop apps.

    name = "Midnight"

    [dark]                    # any of: tray sleeve ink ink2 rule accent accent_ink
    tray = "#0b0d14"
    accent = "#9b8cff"

    [light]
    tray = "#f4f1ff"

A colour that isn't #rrggbb, or a key Shelf doesn't know, is left out: the apps use their own
colour for anything a theme doesn't give.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

KEYS = ("tray", "sleeve", "ink", "ink2", "rule", "accent", "accent_ink")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def read(folder: Path) -> dict | None:
    """{"name", "dark": {…}, "light": {…}, "css": bool}, or None when there's no usable theme."""
    path = Path(folder) / "theme.toml"
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return None
    sets = {}
    for mode in ("dark", "light"):
        given = raw.get(mode) if isinstance(raw.get(mode), dict) else {}
        sets[mode] = {k: v.lower() for k, v in given.items() if k in KEYS and isinstance(v, str) and HEX.match(v)}
    if not sets["dark"] and not sets["light"]:
        return None
    name = raw.get("name") if isinstance(raw.get("name"), str) and raw["name"].strip() else Path(folder).name
    return {"name": name.strip()[:60], **sets, "css": (Path(folder) / "theme.css").is_file()}
