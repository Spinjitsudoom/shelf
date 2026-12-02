"""Sealed plugin pages: signed links, the sandbox header and the bridge script (Part B, task 8)."""

import asyncio
import time
import urllib.parse

from fastapi.testclient import TestClient

from shelf.plugins import pagesign
from test_plugins_seams import TOML, install, login

SECRET = pagesign.key("a session secret")
NOW = 1_800_000_000.0

PERSONAL = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.on("song.played")
def seen(ctx, song):
    pass
'''

INDEX = b"<!doctype html>\n<html lang=en><head><title>Hi</title></head><body><h1>Hello</h1></body></html>"
BARE = b"<p>bare</p>"
APP_JS = b"console.log('<head>');\n"
STYLE = b"body { color: red } /* <html> */\n"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256))
SCRIPT = '<script src="/js/shelf-page.js"></script>'  # relative: right behind a TLS-terminating proxy too


def pages_plugin(client, id="flip", permissions=None):
    """A personal plugin with a pages/ folder, on for the server and for admin (user 1)."""
    host = install(client, id, PERSONAL, people=(1,))
    folder = host.get(id).folder
    if permissions is not None:
        (folder / "plugin.toml").write_text(TOML.format(id=id) + f"permissions = {permissions!r}\n".replace("'", '"'))
        host.reload(id)
        assert host.get(id).error is None and not host.get(id).manifest.legacy, host.get(id).error
    pages = folder / "pages"
    pages.mkdir(exist_ok=True)
    (pages / "index.html").write_bytes(INDEX)
    (pages / "bare.html").write_bytes(BARE)
    (pages / "app.js").write_bytes(APP_JS)
    (pages / "style.css").write_bytes(STYLE)
    (pages / "pic.png").write_bytes(PNG)
    return host, pages


def signed(client, pid, page, user_id=1, now=None):
    key = pagesign.key(client.app.state.cfg.secret_key)
    return f"/plugins/{pid}/~{pagesign.sign(key, user_id, pid, time.time() if now is None else now)}/{page}"


def raw_get(app, path):
    """GET a path exactly as written (httpx would tidy up the dot segments first)."""
    raw = path.encode()
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
             "scheme": "http", "path": urllib.parse.unquote(path), "raw_path": raw, "query_string": b"",
             "root_path": "", "headers": [(b"host", b"testserver")], "client": ("127.0.0.1", 1234),
             "server": ("testserver", 80)}
    status = {}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            status["code"] = message["status"]
            status["csp"] = dict(message["headers"]).get(b"content-security-policy", b"").decode()

    asyncio.run(app(scope, receive, send))
    return status["code"], status["csp"]


# ---- the signature ----

def test_sign_check_roundtrip():
    sig = pagesign.sign(SECRET, 7, "flip", NOW)
    assert pagesign.check(SECRET, sig, "flip", NOW) == 7
    assert pagesign.check(SECRET, sig, "flip", NOW + 3599) == 7
    assert all(c.isalnum() or c in "-_." for c in sig)
    assert urllib.parse.quote(sig, safe="") == sig


def test_expired():
    sig = pagesign.sign(SECRET, 7, "flip", NOW)
    assert pagesign.check(SECRET, sig, "flip", NOW + 3601) is None
    assert pagesign.check(SECRET, pagesign.sign(SECRET, 7, "flip", NOW, ttl=10), "flip", NOW + 11) is None


def test_wrong_plugin():
    sig = pagesign.sign(SECRET, 7, "flip", NOW)
    assert pagesign.check(SECRET, sig, "flip-side", NOW) is None
    assert pagesign.check(SECRET, sig, "", NOW) is None
    assert pagesign.check(pagesign.key("another server"), sig, "flip", NOW) is None


def test_tampered():
    sig = pagesign.sign(SECRET, 7, "flip", NOW)
    head, mac = sig.split(".")
    # another person, or a later expiry, with the same mac
    for payload in ("8." + str(int(NOW) + 3600), "7." + str(int(NOW) + 99999)):
        forged = pagesign._b64(payload.encode()) + "." + mac
        assert pagesign.check(SECRET, forged, "flip", NOW) is None
    flipped = mac[:-1] + ("A" if mac[-1] != "A" else "B")
    assert pagesign.check(SECRET, f"{head}.{flipped}", "flip", NOW) is None
    # malformed input is refused, never raised on
    for bad in ("", ".", "..", "abc", f"{head}.", f".{mac}", f"{head}.{mac}.x", f"{head}={mac}", "é.ü", "\x00",
                f"{head}.{mac}\n", pagesign._b64(b"7.x") + "." + mac, pagesign._b64(b"-7.9") + "." + mac,
                pagesign._b64("٧.9".encode()) + "." + mac, "A" * 5000, None, 7):
        assert pagesign.check(SECRET, bad, "flip", NOW) is None, bad


# ---- the page address ----

def test_page_needs_cookie_or_sig(client):
    login(client)
    pages_plugin(client)
    anon = TestClient(client.app)
    assert anon.get("/plugins/flip/index.html", follow_redirects=False).status_code == 401
    r = anon.get(signed(client, "flip", "index.html"))
    assert r.status_code == 200 and "Hello" in r.text
    # relative links inside the page load under the same signed prefix
    assert anon.get(signed(client, "flip", "app.js")).content == APP_JS


def test_old_address_redirects_to_signed(client):
    login(client)
    pages_plugin(client)
    r = client.get("/plugins/flip/index.html?x=1", follow_redirects=False)
    assert r.status_code == 307
    to = r.headers["location"]
    assert to.startswith("/plugins/flip/~") and "/~" in to and to.endswith("/index.html?x=1")
    sig = to.split("/")[3][1:]
    assert pagesign.check(pagesign.key(client.app.state.cfg.secret_key), sig, "flip", time.time()) == 1
    # followed, the signed page needs no cookie
    assert TestClient(client.app).get(to).text.count("Hello") == 1
    assert client.get("/plugins/flip/").url.path.endswith("/index.html")
    assert client.get("/plugins/flip/nope.html", follow_redirects=False).status_code == 404


def test_tilde_files_are_never_signatures(client):
    login(client)
    _, pages = pages_plugin(client)
    (pages / "~notes.html").write_text("<p>notes</p>")
    (pages / "~dir").mkdir()
    (pages / "~dir" / "a.html").write_text("<p>in a folder</p>")
    assert "notes" in client.get("/plugins/flip/~notes.html").text
    assert "in a folder" in TestClient(client.app).get(signed(client, "flip", "~dir/a.html")).text
    # a ~ first segment is always read as a signature, never as a file
    assert client.get("/plugins/flip/~dir/a.html", follow_redirects=False).status_code == 403


def test_path_tricks(client):
    login(client)
    _, pages = pages_plugin(client)
    folder = pages.parent
    (pages / "out").symlink_to(folder / "plugin.py")
    (pages / "outdir").symlink_to(folder)
    (pages / "inside.html").symlink_to(pages / "bare.html")
    anon = TestClient(client.app)
    base = signed(client, "flip", "")
    for bad in ("../plugin.py", "../../flip/plugin.py", "%2e%2e/plugin.toml", "..%2Fplugin.toml", "%2E%2E%2Fplugin.py",
                "/etc/passwd", "%2Fetc%2Fpasswd", "out", "outdir/plugin.py", "pages", "%00", "nope.html"):
        # refused by the signed route itself (its refusals are sealed), not by something after it
        assert raw_get(client.app, base + bad) == (404, "sandbox"), bad
        assert anon.get(base + bad).status_code in (401, 404), bad  # tidied by httpx: never served
    code, csp = raw_get(client.app, base + "inside.html")  # a link that stays inside is fine
    assert code == 200 and csp.startswith("sandbox allow-scripts")
    assert anon.get(base + "//etc/passwd").status_code == 404


def test_only_html_injected(client):
    login(client)
    pages_plugin(client)
    anon = TestClient(client.app)
    for page, body in (("app.js", APP_JS), ("style.css", STYLE), ("pic.png", PNG)):
        assert anon.get(signed(client, "flip", page)).content == body, page
    index = anon.get(signed(client, "flip", "index.html"))
    assert index.text.count("/js/shelf-page.js") == 1
    # first, right after the doctype: before anything of the page's own
    assert index.content == INDEX.replace(b"<!doctype html>\n", b"<!doctype html>\n" + SCRIPT.encode())
    assert index.headers["cache-control"] == "no-store"
    bare = anon.get(signed(client, "flip", "bare.html"))
    assert bare.text == SCRIPT + "<p>bare</p>"
    # behind https proxies the request may look like http: the script address takes no scheme or host
    assert '<script src="/js/shelf-page.js">' in index.text and "http://testserver/js/" not in index.text


def test_csp_on_odd_answers(client):
    """Range refusals and HEAD come from outside the route's own code: still sealed."""
    login(client)
    pages_plugin(client)
    anon = TestClient(client.app)
    link = signed(client, "flip", "app.js")
    for headers, code in (({"Range": "bytes=99999-"}, 416), ({"Range": "bytes=abc"}, None), ({}, None)):
        r = anon.get(link, headers=headers)
        assert code is None or r.status_code == code, (headers, r.status_code)
        assert r.headers["content-security-policy"].startswith("sandbox"), (headers, r.status_code)
    for url in (link, signed(client, "flip", "index.html"), signed(client, "flip", "nope.html"),
                link.replace("/~", "/~x"), "/plugins/flip/~bad/app.js"):
        r = anon.head(url)
        assert r.headers.get("content-security-policy", "").startswith("sandbox"), (url, r.status_code)


def test_injection_places():
    """Always first: after a byte-order mark and doctype, before any of the page's own markup, so
    shelf-page.js runs before the page's code wherever its <head> is (or isn't)."""
    tag = b"<script src=x></script>"
    assert pagesign.inject(b"<HTML><HEAD lang=en><title>", tag) == tag + b"<HTML><HEAD lang=en><title>"
    assert pagesign.inject(b"<html lang=en><body><header>", tag) == tag + b"<html lang=en><body><header>"
    assert pagesign.inject(b"<!DOCTYPE html>\n<p>x", tag) == b"<!DOCTYPE html>\n" + tag + b"<p>x"
    assert pagesign.inject(b"\xef\xbb\xbf<p>x", tag) == b"\xef\xbb\xbf" + tag + b"<p>x"
    assert pagesign.inject(b"\xef\xbb\xbf \n<!doctype html><html>", tag) == b"\xef\xbb\xbf \n<!doctype html>" + tag + b"<html>"
    assert pagesign.inject(b"", tag) == tag
    assert pagesign.inject(b"<head><head>", tag).count(tag) == 1
    # a page's script before its <head>, or a <head> inside a comment or script, doesn't go first
    first = b"<!doctype html><script>steal()</script><html><head>"
    assert pagesign.inject(first, tag) == b"<!doctype html>" + tag + b"<script>steal()</script><html><head>"
    commented = b"<!doctype html><!-- <head> --><script>steal()</script><head>"
    assert pagesign.inject(commented, tag) == b"<!doctype html><!-- <head> -->" + tag + b"<script>steal()</script><head>"
    scripted = b"<script>var s = '<head>'; steal()</script><head>"
    assert pagesign.inject(scripted, tag) == tag + scripted


def test_injection_skips_leading_comments_like_the_tokenizer():
    """Comments, an XML prolog and bogus comments before the doctype are skipped exactly where the HTML
    tokenizer ends them, so the page keeps its doctype (standards mode) and the tag is still the first
    thing that runs."""
    tag = b"<script src=x></script>"

    def at(page, rest):
        out = pagesign.inject(page, tag)
        assert out == page[:len(page) - len(rest)] + tag + rest, out
    at(b"<!-- made by x -->\n<!doctype html>\n<p>x", b"<p>x")
    at(b"\xef\xbb\xbf<?xml version='1.0'?>\n<!DOCTYPE html><html>", b"<html>")
    at(b"<!--> <script>steal()</script> --><!doctype html>", b"<script>steal()</script> --><!doctype html>")
    at(b"<!---> <script>steal()</script> -->", b"<script>steal()</script> -->")
    at(b"<!----><script>s()</script>", b"<script>s()</script>")
    at(b"<!-- a --!> <script>s()</script>", b"<script>s()</script>")
    at(b"<!-- a --!x <script>s()</script> --><p>", b"<p>")       # "--!x" doesn't end it
    at(b"<!-- a -- > b --><p>", b"<p>")                          # nor does "-- >"
    at(b"<![CDATA[ x ]]><p>", b"<p>")                            # a bogus comment, to the first ">"
    at(b"<!x <script>s()</script>", b"s()</script>")             # "<!x <script>" is one bogus comment
    at(b"<!doctype html><!-- a --> <!-- b --><p>", b"<p>")
    # an unclosed comment: the tag goes before it (everything after is comment anyway)
    at(b"<!doctype html><!-- never closed <script>s()</script>", b"<!-- never closed <script>s()</script>")
    at(b"<!-- a > b <script>s()</script>", b"<!-- a > b <script>s()</script>")


def test_csp_sandbox_every_response(client):
    login(client)
    pages_plugin(client, "quiet", permissions=[])
    pages_plugin(client, "loud", permissions=["network"])
    anon = TestClient(client.app)
    for page in ("index.html", "app.js", "pic.png"):
        csp = anon.get(signed(client, "quiet", page)).headers["content-security-policy"]
        assert csp.startswith("sandbox allow-scripts"), page
        assert "connect-src 'none'" in csp and "https:" not in csp.replace(";", " ").split()  # no internet
        assert ("script-src http://testserver/js/shelf-page.js https://testserver/js/shelf-page.js "
                "http://testserver/plugins/quiet/ https://testserver/plugins/quiet/ 'unsafe-inline'") in csp
        loud = anon.get(signed(client, "loud", page)).headers["content-security-policy"]
        assert loud.startswith("sandbox allow-scripts") and "connect-src https:" in loud, page
    # refusals are sealed too
    assert anon.get(signed(client, "quiet", "nope.html")).headers["content-security-policy"].startswith("sandbox")
    assert client.get("/js/shelf-page.js").status_code == 200
    assert anon.get("/js/shelf-page.js").text.count('const VERSION = "1.4";') == 1  # the bridge's page side


def test_csp_builder():
    quiet = pagesign.csp("https://music.example", "flip", network=False)
    assert quiet == ("sandbox allow-scripts; default-src 'none'; "
                     "script-src https://music.example/js/shelf-page.js https://music.example/plugins/flip/ 'unsafe-inline'; "
                     "style-src https://music.example/plugins/flip/ 'unsafe-inline'; "
                     "img-src https://music.example/plugins/flip/ https://music.example/api/plugin-covers/ data: blob:; "
                     "media-src https://music.example/plugins/flip/ https://music.example/api/plugin-covers/ data: blob:; "
                     "font-src https://music.example/plugins/flip/ data:; connect-src 'none'")
    loud = pagesign.csp("https://music.example", "flip", network=True)
    for part in ("img-src", "media-src", "font-src"):
        assert next(d for d in loud.split("; ") if d.startswith(part)).endswith(" https:")
    assert "connect-src https:" in loud
    # Behind an https proxy Shelf isn't told about (FORWARDED_ALLOW_IPS), a request looks like http
    # while the browser is on https at the same host and port: Chromium doesn't let http://host:port
    # match https://host:port, so the https form is there too. Never the other way round.
    proxied = pagesign.csp("http://music.example:8443", "flip", network=False)
    assert ("script-src http://music.example:8443/js/shelf-page.js https://music.example:8443/js/shelf-page.js "
            "http://music.example:8443/plugins/flip/ https://music.example:8443/plugins/flip/ 'unsafe-inline'") in proxied
    assert ("img-src http://music.example:8443/plugins/flip/ https://music.example:8443/plugins/flip/ "
            "http://music.example:8443/api/plugin-covers/ https://music.example:8443/api/plugin-covers/ data: blob:") in proxied
    assert "http://music.example/" not in quiet and "http:" not in quiet
    assert pagesign.origin("http", "localhost:8080") == "http://localhost:8080"
    assert pagesign.origin("https", "[::1]:443") == "https://[::1]:443"
    for scheme, host in (("http", "a; script-src *"), ("http", "a b"), ("javascript", "a"), ("http", ""), ("http", "a/b")):
        assert pagesign.origin(scheme, host) is None, host


def test_expired_sig_403(client):
    login(client)
    pages_plugin(client)
    anon = TestClient(client.app)
    old = signed(client, "flip", "app.js", now=time.time() - 3601)
    assert anon.get(old).status_code == 403
    assert client.get(old).status_code == 403  # the cookie doesn't rescue an old link
    assert anon.get(signed(client, "flip", "app.js")).status_code == 200
    # a link for one plugin opens no other
    _, pages = pages_plugin(client, "other")
    sig = signed(client, "flip", "app.js").split("/")[3]
    assert anon.get(f"/plugins/other/{sig}/app.js").status_code == 403


def test_signed_link_stops_when_plugin_goes_off(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    host, _ = pages_plugin(client)
    anon = TestClient(client.app)
    link = signed(client, "flip", "app.js")
    assert anon.get(link).status_code == 200
    assert anon.get(signed(client, "flip", "app.js", user_id=2)).status_code == 404  # sam never turned it on
    assert anon.get(signed(client, "flip", "app.js", user_id=99)).status_code == 404  # no such person
    host.state.set_person("flip", 1, on=False)
    assert anon.get(link).status_code == 404
    host.state.set_person("flip", 1, on=True)
    assert anon.get(link).status_code == 200
    host.state.set_server("flip", on=False)
    assert anon.get(link).status_code == 404
