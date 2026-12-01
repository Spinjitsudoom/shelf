"""Sealed plugin pages: their signed links, the bridge script put into their HTML, and the
Content-Security-Policy every one of their files is served with.

A plugin page runs in a sandboxed frame with an opaque origin, so it has no cookie. Its files load
through a short-lived link instead, `/plugins/<id>/~<sig>/<path>`. The signature opens only that
plugin's pages/ folder, for one person, for an hour. It isn't a session.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re

TTL = 3600  # seconds a signed link works for
_MAC_BYTES = 16  # 128 bits of HMAC-SHA256

_SIG = re.compile(r"[A-Za-z0-9_-]{4,64}\.[A-Za-z0-9_-]{22}")  # what sign() makes, and nothing longer
_PAYLOAD = re.compile(r"([1-9][0-9]{0,17})\.([0-9]{1,15})")  # "<user id>.<expiry>", ASCII digits only


def key(secret_key: str | bytes) -> bytes:
    """The page-signing key, derived from the server's session secret (never the secret itself)."""
    raw = secret_key.encode() if isinstance(secret_key, str) else secret_key
    return hmac.new(raw, b"plugin-pages", hashlib.sha256).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _mac(secret: bytes, payload: str, plugin: str) -> str:
    # payload holds no newline, so (person, expiry, plugin) can't be read two ways
    return _b64(hmac.new(secret, f"{payload}\n{plugin}".encode(), hashlib.sha256).digest()[:_MAC_BYTES])


def sign(secret: bytes, user_id: int, plugin: str, now: float, ttl: int = TTL) -> str:
    """A signature letting `user_id` load `plugin`'s pages until now + ttl. URL-safe as it is."""
    payload = f"{int(user_id)}.{int(now) + int(ttl)}"
    return f"{_b64(payload.encode('ascii'))}.{_mac(secret, payload, plugin)}"


def check(secret: bytes, sig, plugin, now: float) -> int | None:
    """The person a signature is for, or None when it's malformed, forged, for another plugin or
    out of date. Never raises."""
    if not isinstance(sig, str) or not isinstance(plugin, str) or not _SIG.fullmatch(sig):
        return None
    head, mac = sig.split(".")
    try:
        payload = base64.urlsafe_b64decode(head + "=" * (-len(head) % 4)).decode("ascii")
    except (ValueError, UnicodeDecodeError):
        return None
    found = _PAYLOAD.fullmatch(payload)
    if not found or _b64(payload.encode("ascii")) != head:  # only the one spelling sign() writes
        return None
    if not hmac.compare_digest(mac.encode("ascii"), _mac(secret, payload, plugin).encode("ascii")):
        return None
    if now >= int(found[2]):
        return None
    return int(found[1])


# ---- what a page is served with ----

_HOST = re.compile(r"(?:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.?|\[[0-9A-Fa-f:.]+\])(?::[0-9]{1,5})?")


def origin(scheme: str, host: str) -> str | None:
    """scheme://host for the policy and the script address, or None when either looks wrong (the
    Host header must not be able to add anything to the policy)."""
    if scheme not in ("http", "https") or not host or not _HOST.fullmatch(host):
        return None
    return f"{scheme}://{host}"


def csp(origin: str, plugin: str, network: bool) -> str:
    """The Content-Security-Policy for every file of a plugin's pages. `sandbox allow-scripts` seals
    the page however it's opened; the rest keeps it to its own files, the bridge script and, with the
    `network` permission, https."""
    own = f"{origin}/plugins/{plugin}/"
    net = " https:" if network else ""
    images = f"{own} {origin}/api/plugin-covers/ data: blob:{net}"
    return "; ".join([
        "sandbox allow-scripts",
        "default-src 'none'",
        f"script-src {origin}/js/shelf-page.js {own} 'unsafe-inline'",
        f"style-src {own} 'unsafe-inline'",
        f"img-src {images}",
        f"media-src {images}",
        f"font-src {own} data:{net}",
        "connect-src https:" if network else "connect-src 'none'",
    ])


_HEAD = re.compile(rb"<head(?:\s[^>]*)?>", re.IGNORECASE)
_HTML = re.compile(rb"<html(?:\s[^>]*)?>", re.IGNORECASE)
_LEAD = re.compile(rb"(?:\xef\xbb\xbf)?\s*(?:<!doctype[^>]*>\s*)?", re.IGNORECASE)


def inject(html: bytes, tag: bytes) -> bytes:
    """`tag` put into a page once: right after <head…>, else after <html…>, else before the first
    element (after any byte-order mark and doctype). Nothing else changes. This is only how the
    bridge arrives; the policy above is what keeps a page sealed, wherever the tag lands."""
    found = _HEAD.search(html) or _HTML.search(html)
    at = found.end() if found else _LEAD.match(html).end()
    return html[:at] + tag + html[at:]
