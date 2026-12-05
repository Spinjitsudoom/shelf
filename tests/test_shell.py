"""The app's code and styles under an address that changes when they do (shell.py).

Opening Shelf asked the server about each of its ~50 files to see if it had changed: instant at
home, a wait over the internet. index.html now names them under v/<build>/, where <build> is a
fingerprint of the files, and those are kept by the browser for good: a new Shelf has a new
fingerprint, so new addresses. Only index.html is asked about each time.
"""

import os
import re
import time

from shelf.shell import Shell


def build_of(html: str) -> str:
    m = re.search(r'src="v/([0-9a-f]+)/js/main\.js"', html)
    assert m, html[:400]
    return m.group(1)


def test_index_names_the_files_under_their_fingerprint(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"
    build = build_of(r.text)
    assert f'href="v/{build}/style.css"' in r.text
    assert f'href="v/{build}/fonts/fonts.css"' in r.text
    assert f'href="v/{build}/fonts/archivo-latin.woff2"' in r.text  # the preload matches fonts.css's url()
    assert 'href="manifest.webmanifest"' in r.text  # the installed app's address stays put
    assert client.get("/index.html").text == r.text


def test_index_answers_not_modified(client):
    r = client.get("/")
    again = client.get("/", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304
    assert client.head("/").status_code == 200


def test_fingerprinted_files_are_kept_for_good(client):
    build = build_of(client.get("/").text)
    r = client.get(f"/v/{build}/js/main.js")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.text == client.get("/js/main.js").text
    css = client.get(f"/v/{build}/style.css")
    assert css.headers["content-type"].startswith("text/css")
    assert client.get(f"/v/{build}/fonts/archivo-latin.woff2").status_code == 200


def test_an_old_fingerprint_gets_todays_file_but_not_for_good(client):
    r = client.get("/v/0123456789ab/js/main.js")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-cache"


def test_nothing_outside_the_app(client, tmp_path):
    build = build_of(client.get("/").text)
    assert client.get(f"/v/{build}/..%2F..%2Fapp.py").status_code == 404
    assert client.get(f"/v/{build}/js/nothing.js").status_code == 404
    shell = Shell(tmp_path)
    (tmp_path / "a.js").write_text("x")
    assert shell.file("../a.js") is None
    assert shell.file("/etc/passwd") is None
    assert shell.file("a.js") == (tmp_path / "a.js").resolve()


def test_the_fingerprint_follows_the_files(tmp_path):
    (tmp_path / "js").mkdir()
    (tmp_path / "index.html").write_text('<script type="module" src="js/main.js"></script>')
    main = tmp_path / "js" / "main.js"
    main.write_text("one")
    now = [1000.0]
    shell = Shell(tmp_path, clock=lambda: now[0])
    first = shell.build()
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert shell.build() == first
    main.write_text("two")
    os.utime(main, (time.time() + 5, time.time() + 5))
    assert shell.build() == first, "looks at the files at most once a second"
    now[0] += 2
    second = shell.build()
    assert second != first
    assert f'src="v/{second}/js/main.js"' in shell.index()[0]
    # The same files elsewhere (another server of the same version) have the same fingerprint.
    other = tmp_path.parent / (tmp_path.name + "-copy")
    (other / "js").mkdir(parents=True)
    (other / "index.html").write_text((tmp_path / "index.html").read_text())
    (other / "js" / "main.js").write_text("two")
    assert Shell(other).build() == second
