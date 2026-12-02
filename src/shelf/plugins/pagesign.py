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
    `network` permission, https.

    An http origin is also allowed as https at the same host and port: behind an https proxy that
    Shelf wasn't told to trust (FORWARDED_ALLOW_IPS), the request looks like http while the browser
    is on https, and Chromium doesn't count http://host:port as covering https://host:port."""
    bases = [origin] + (["https://" + origin[len("http://"):]] if origin.startswith("http://") else [])

    def at(path: str) -> str:
        return " ".join(base + path for base in bases)

    own = at(f"/plugins/{plugin}/")
    net = " https:" if network else ""
    images = f"{own} {at('/api/plugin-covers/')} data: blob:{net}"
    return "; ".join([
        "sandbox allow-scripts",
        "default-src 'none'",
        f"script-src {at('/js/shelf-page.js')} {own} 'unsafe-inline'",
        f"style-src {own} 'unsafe-inline'",
        f"img-src {images}",
        f"media-src {images}",
        f"font-src {own} data:{net}",
        "connect-src https:" if network else "connect-src 'none'",
    ])


# A byte-order mark, then any run of white space (as HTML counts it), comments, bogus comments (an XML
# prolog "<?xml …?>", "<!…>") and the doctype: nothing that runs. Each ends exactly where the HTML
# tokenizer ends it: a comment at "<!-->", "<!--->", or the first "-->" / "--!>"; a bogus comment and a
# doctype ("<!doctype …>" is "<!" + not "--") at the first ">". An unclosed "<!--" stops the skipping, so
# the tag lands before it. Skipping them keeps a page that starts with a comment in standards mode.
_LEAD = re.compile(rb"(?:\xef\xbb\xbf)?(?:[ \t\n\f\r]+|<!--(?:-?>|[\s\S]*?--!?>)|<\?[^>]*>|<!(?!--)[^>]*>)*")


def inject(html: bytes, tag: bytes) -> bytes:
    """`tag` put into a page once, first: after any byte-order mark, leading comments and doctype,
    before any of the page's own markup. Not after the first <head…>: that could be inside a comment or a script, or
    come after a script of the page's, which would then run before the bridge. A script before
    <html> lands in the head the browser makes, and the page's own <html>/<head> tags still work.
    Nothing else changes. This is only how the bridge arrives; the policy above is what keeps a
    page sealed, wherever the tag lands."""
    at = _LEAD.match(html).end()
    return html[:at] + tag + html[at:]
