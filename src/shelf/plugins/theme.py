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
from typing import Callable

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


# ---------- theme.css: nothing from outside the plugin's theme/ folder ----------

_HEX = re.compile(r"[0-9a-fA-F]{1,6}")
_IMAGE_FUNCS = ("image-set", "-webkit-image-set", "image", "src", "cross-fade", "-webkit-cross-fade")


_OWN = re.compile(r"^theme/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*[A-Za-z0-9_-][A-Za-z0-9._-]*$")
_STR = r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'"
_WS = " \t\n\r\f"


def own_path(value: str) -> bool:
    """A url() value that points into the plugin's theme/ folder (relative to /plugins/<id>/theme.css).
    An allowlist: plain names only, so no encoding, whitespace, query or dot-segment tricks."""
    v = value.strip(_WS)
    return bool(_OWN.match(v)) and not {".", ".."} & set(v.split("/"))


def _is_ident_char(c: str) -> bool:
    return c.isalnum() or c in "-_\\" or ord(c) > 127


def _unescape(raw: str) -> str:
    """Resolve CSS escapes (\\74 , \\t) the way a browser would."""
    out, i = [], 0
    while i < len(raw):
        c = raw[i]
        if c != "\\" or i + 1 >= len(raw):
            out.append(c)
            i += 1
            continue
        m = _HEX.match(raw, i + 1)
        if m:
            code = int(m.group(), 16)
            out.append(chr(code if 0 < code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF else 0xFFFD))
            i = m.end()
            if i < len(raw) and raw[i] in " \t\n\r\f":
                i += 1
        elif raw[i + 1] == "\n":
            i += 2
        else:
            out.append(raw[i + 1])
            i += 2
    return "".join(out)


def _string_end(text: str, i: int) -> int:
    """Index just past the string starting at text[i] (a quote)."""
    q, j = text[i], i + 1
    while j < len(text):
        if text[j] == "\\":
            j += 2
        elif text[j] == q:
            return j + 1
        elif text[j] == "\n":
            return j
        else:
            j += 1
    return len(text)


def _close_paren(text: str, i: int) -> int:
    """Index just past the ')' matching the '(' just before i."""
    depth, j = 1, i
    while j < len(text):
        c = text[j]
        if c in "\"'":
            j = _string_end(text, j)
            continue
        if c == "\\":
            j += 2
            continue
        if text.startswith("/*", j):
            k = text.find("*/", j + 2)
            j = len(text) if k < 0 else k + 2
            continue
        depth += (c == "(") - (c == ")")
        j += 1
        if depth == 0:
            return j
    return len(text)


def _statement_end(text: str, i: int) -> int:
    """Past the ';' ending the rule or declaration at i (stops before a '}')."""
    j = i
    while j < len(text):
        c = text[j]
        if c in "\"'":
            j = _string_end(text, j)
        elif c == "\\":
            j += 2
        elif c == "(":
            j = _close_paren(text, j + 1)
        elif c == ";":
            return j + 1
        elif c == "}":
            return j
        else:
            j += 1
    return len(text)


def _url_allowed(value: str, own: Callable[[str], bool]) -> bool:
    v = value.strip(_WS)
    return v[:5].lower() == "data:" or bool(v and own(v))


def _ident_end(text: str, j: int) -> int:
    """Index just past the identifier starting at text[j]; a hex escape swallows one whitespace after it."""
    n = len(text)
    while j < n and _is_ident_char(text[j]):
        if text[j] == "\\":
            j += 1
            m = _HEX.match(text, j)
            if m:
                j = m.end()
                if j < n and text[j] in _WS:
                    j += 1
                continue
        j += 1
    return j


def normalise_css(text: str) -> str:
    """The preprocessing a browser does first: CRLF, CR and FF become LF, NUL becomes U+FFFD."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").replace("\0", "�")


def clean_css(text: str, own: Callable[[str], bool]) -> str:
    """theme.css with everything that could load from outside removed: @import rules, url()s that
    aren't data: or own(path), and expression( / -moz-binding. CSS escapes are resolved before matching."""
    text = normalise_css(text)
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("/*", i):
            k = text.find("*/", i + 2)
            k = n if k < 0 else k + 2
            out.append(text[i:k])
            i = k
        elif c in "\"'":
            k = _string_end(text, i)
            out.append(text[i:k])
            i = k
        elif c == "@":
            j = _ident_end(text, i + 1)
            if _unescape(text[i + 1:j]).lower() == "import":
                i = _statement_end(text, j)
            else:
                out.append("@")
                i += 1
        elif _is_ident_char(c):
            j = _ident_end(text, i)
            raw = text[i:j]
            name = _unescape(raw).lower()
            if name == "-moz-binding":
                i = _statement_end(text, j)
                continue
            if j < n and text[j] == "(" and name == "url":
                k = j + 1
                while k < n and text[k] in _WS:
                    k += 1
                if k < n and text[k] in "\"'":
                    end = _close_paren(text, j + 1)
                    b = text[k:end - 1] if text[end - 1:end] == ")" else text[k:end]
                    q = _string_end(b, 0)
                    value = _unescape(b[1:q - 1] if b[q - 1:q] == b[0] else b[1:q])
                    ok = b[q:].strip(_WS) == "" and _url_allowed(value, own)
                else:
                    # Unquoted: a browser reads to the first unescaped ')', with no comments or strings inside.
                    e = k
                    while e < n and text[e] != ")":
                        e += 2 if text[e] == "\\" else 1
                    end = min(e + 1, n)
                    inner = text[j + 1:e].strip(_WS)
                    bad = any(ch in "\"'(" or ch in _WS or ord(ch) < 32 or ord(ch) == 127 for ch in inner)
                    ok = not bad and e < n and _url_allowed(_unescape(inner), own)
                out.append(text[i:end] if ok else 'url("")')
                i = end
            elif j < n and text[j] == "(" and (name == "expression" or name in _IMAGE_FUNCS):
                end = _close_paren(text, j + 1)
                body = text[j + 1:end - 1] if end > j + 1 and text[end - 1] == ")" else text[j + 1:end]
                if name != "expression":  # expression() is dropped
                    # Blunt on purpose: any escape, any function but url(), or any bare string blanks the lot.
                    funcs = {f.lower() for f in re.findall(r"([\w-]+)\s*\(", _unescape(body))}
                    cleaned = clean_css(body, own)
                    left = re.sub(r"url\((?:\"[^\"]*\"|[^\"')]*)\)", "", cleaned, flags=re.I)
                    if "\\" in body or funcs - {"url"} or "'" in left or '"' in left:
                        out.append('url("")')
                    else:
                        out.append(raw + "(" + cleaned + ")")
                i = end
            else:
                out.append(raw)
                i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)
