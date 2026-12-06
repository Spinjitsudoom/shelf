"""What the host side of the page bridge asks the server for (Part B, task 10): a frame's signed
link and permissions, the plugin's store, signed cover links and the person's own grants. A sealed
page itself never reaches /api: it has no cookie, and its requests say Origin: null."""

import urllib.parse

from fastapi.testclient import TestClient

from shelf.plugins import PERMISSION_TEXT
from test_plugins_permissions import LYRICS, declare
from test_plugins_sealed import INDEX, pages_plugin
from test_plugins_seams import install, login


def frame(c, pid, page=None):
    return c.get(f"/api/plugin-frames/{pid}" + (f"?page={urllib.parse.quote(page)}" if page else ""))


def names(items):
    return [i["name"] for i in items]


def sam(client):
    """A second person (user 2), signed in on their own client."""
    assert client.post("/api/users", json={"username": "sam", "password": "sam-pass"}).status_code in (200, 201)
    c = TestClient(client.app)
    login(c, "sam", "sam-pass")
    return c


def server_plugin(client, pid="srvp", perms='["playback", "network"]'):
    """A plugin with server parts (lyrics) and a page, on for the server only."""
    install(client, pid, LYRICS, people=())
    host = declare(client, pid, perms)
    pages = host.get(pid).folder / "pages"
    pages.mkdir(exist_ok=True)
    (pages / "index.html").write_bytes(INDEX)
    return host


# ---- frame info ----

def test_frame_info(client):
    login(client)
    host, _ = pages_plugin(client, permissions=["history", "playback", "network"])
    host.state.grant("flip", 1, ["playback", "network"])
    r = frame(client, "flip")
    assert r.status_code == 200
    info = r.json()
    assert info["src"].startswith("/plugins/flip/~") and info["src"].endswith("/index.html")
    assert info["permissions"] == ["playback", "network"]  # the effective set, in PERMISSIONS order
    assert info["missing"] == [{"name": "history", "text": PERMISSION_TEXT["history"]}]
    assert info["name"] == "flip" and info["toolkit"] == "1.5"
    assert info["coverSig"]
    # the link it hands out opens the page with no cookie at all
    assert TestClient(client.app).get(info["src"]).status_code == 200
    assert frame(client, "flip", "bare.html").json()["src"].endswith("/bare.html")


def test_frame_info_only_its_own_pages(client):
    login(client)
    pages_plugin(client)
    for page in ("nope.html", "../plugin.py", "/etc/passwd", "../plugin.toml"):
        assert frame(client, "flip", page).status_code == 404, page
    assert frame(client, "nobody").status_code == 404


def test_frame_info_404_when_off(client):
    """Review Focus 2: turned off while a page is open, the next bridge request fails, not hangs."""
    login(client)
    host, _ = pages_plugin(client)
    assert frame(client, "flip").status_code == 200
    assert client.put("/api/plugin-store/flip/k", json={"value": 1}).status_code == 204
    assert client.put("/api/plugins/flip/me", json={"on": False}).status_code == 200
    assert frame(client, "flip").status_code == 404
    assert client.get("/api/plugin-store/flip/k").status_code == 404
    assert client.get("/api/plugin-store/flip/k?shared=1").status_code == 404
    assert client.put("/api/plugin-store/flip/k", json={"value": 2}).status_code == 404
    assert client.post("/api/plugin-grants/flip", json={"approve": []}).status_code == 404
    assert client.post("/api/plugin-frames/flip/left").status_code == 404
    assert host.state.store_get("flip", 1, "k") == 1  # nothing written after it went off
    # on for them again, but the admin switched it off for the server
    host.state.set_person("flip", 1, on=True)
    assert frame(client, "flip").status_code == 200
    host.state.set_server("flip", on=False)
    assert frame(client, "flip").status_code == 404
    assert client.get("/api/plugin-store/flip/k").status_code == 404


def test_frame_info_not_for_people_without_it(client):
    login(client)
    pages_plugin(client)  # on for admin only
    other = sam(client)
    assert frame(other, "flip").status_code == 404
    assert other.get("/api/plugin-store/flip/k").status_code == 404
    assert other.put("/api/plugin-store/flip/k", json={"value": 1}).status_code == 404
    assert other.post("/api/plugin-grants/flip", json={"approve": ["history"]}).status_code == 404
    assert TestClient(client.app).get("/api/plugin-frames/flip").status_code == 401


# ---- the store ----

def test_store_roundtrip(client):
    login(client)
    host, _ = pages_plugin(client)
    assert client.get("/api/plugin-store/flip/a.key:1").json() == {"value": None}
    value = {"list": [1, 2, "three"], "on": True, "x": None}
    assert client.put("/api/plugin-store/flip/a.key:1", json={"value": value}).status_code == 204
    assert client.get("/api/plugin-store/flip/a.key:1").json() == {"value": value}
    assert client.get("/api/plugin-store/flip/a.key:1?shared=0").json() == {"value": value}
    assert host.state.store_get("flip", 1, "a.key:1") == value  # the same store as ctx.store
    assert host.state.store_get("flip", 0, "a.key:1") is None  # never the shared one
    # another person with it on has their own
    other = sam(client)
    host.state.set_person("flip", 2, on=True)
    assert other.get("/api/plugin-store/flip/a.key:1").json() == {"value": None}
    assert other.put("/api/plugin-store/flip/a.key:1", json={"value": "sam's"}).status_code == 204
    assert client.get("/api/plugin-store/flip/a.key:1").json() == {"value": value}


def test_store_shared_read_only(client):
    login(client)
    host, _ = pages_plugin(client)
    host.state.store_set("flip", 0, "count", 5)
    assert client.get("/api/plugin-store/flip/count?shared=1").json() == {"value": 5}
    assert client.get("/api/plugin-store/flip/count").json() == {"value": None}
    r = client.put("/api/plugin-store/flip/count?shared=1", json={"value": 6})
    assert r.status_code == 403 and r.json()["detail"] == "Pages read the shared store; writes stay in Python"
    assert host.state.store_get("flip", 0, "count") == 5


def test_store_limits(client):
    login(client)
    host, _ = pages_plugin(client)
    assert client.put("/api/plugin-store/flip/big", json={"value": "x" * (101 * 1024)}).status_code == 413
    assert client.put("/api/plugin-store/flip/ok", json={"value": "x" * (99 * 1024)}).status_code == 204
    assert host.state.store_get("flip", 1, "big") is None
    for key in ("..%2Fx", "a%20b", "x" * 101, "%C3%A9", "a%2Fb"):
        assert client.put(f"/api/plugin-store/flip/{key}", json={"value": 1}).status_code == 422, key
        assert client.get(f"/api/plugin-store/flip/{key}").status_code == 422, key
    assert client.put("/api/plugin-store/flip/" + "x" * 100, json={"value": 1}).status_code == 204
    # the body is {"value": …}
    assert client.put("/api/plugin-store/flip/k", content=b"not json").status_code == 400
    assert client.put("/api/plugin-store/flip/k", json=[1]).status_code == 400
    assert client.put("/api/plugin-store/flip/k", json={}).status_code == 400
    assert client.get("/api/plugin-store/flip/k?shared=2").status_code == 422


# ---- grants ----

def test_server_part_plugin_needs_own_grant(client):
    login(client)
    host = server_plugin(client)
    r = client.put("/api/admin/plugins/srvp", json={"approve": ["playback", "network"]})
    assert r.status_code == 200
    assert host.state.granted("srvp", 0) == {"playback", "network"}
    other = sam(client)
    info = frame(other, "srvp").json()
    assert info["missing"] == [{"name": "playback", "text": PERMISSION_TEXT["playback"]}]
    assert info["permissions"] == ["network"]  # the admin's approval never covers sam's playback
    r = other.post("/api/plugin-grants/srvp", json={"approve": ["playback"]})
    assert r.status_code == 200 and r.json()["missing"] == [] and r.json()["permissions"] == ["playback", "network"]
    info = frame(other, "srvp").json()
    assert info["missing"] == [] and info["permissions"] == ["playback", "network"]
    assert host.state.granted("srvp", 2) == {"playback"}
    assert host.state.granted("srvp", 0) == {"playback", "network"}  # the server's row untouched
    # admin (user 1) still hasn't approved for themselves
    assert names(frame(client, "srvp").json()["missing"]) == ["playback"]


def test_server_part_needs_the_server_grant_too(client):
    """A person's Allow can't hand a server plugin's page what the admin never approved."""
    login(client)
    host = server_plugin(client)
    host.state.grant("srvp", 0, ["network"])
    other = sam(client)
    assert other.post("/api/plugin-grants/srvp", json={"approve": ["playback"]}).status_code == 200
    assert frame(other, "srvp").json()["permissions"] == ["network"]


def test_server_part_missing_lists_only_what_the_server_allows(client):
    """A server plugin's page doesn't ask for personal data the server's approval leaves out: it couldn't take effect."""
    login(client)
    host = server_plugin(client)
    host.state.grant("srvp", 0, ["network"])
    other = sam(client)
    assert frame(other, "srvp").json()["missing"] == []
    host.state.grant("srvp", 0, ["network", "playback"])
    assert names(frame(other, "srvp").json()["missing"]) == ["playback"]


def test_grants_only_what_it_asks_for(client):
    login(client)
    host, _ = pages_plugin(client, permissions=["history"])
    host.state.grant("flip", 1, [])
    r = client.post("/api/plugin-grants/flip", json={"approve": ["playback", "edit_library", "nonsense", "history"]})
    assert r.status_code == 200 and r.json()["permissions"] == ["history"] and r.json()["missing"] == []
    assert host.state.granted("flip", 1) == {"history"}
    # nothing to approve is fine (no 409: the bar grants what's approved)
    assert client.post("/api/plugin-grants/flip", json={"approve": []}).status_code == 200
    assert host.state.granted("flip", 1) == {"history"}


# ---- covers ----

def test_cover_sig(client):
    login(client)
    pages_plugin(client)
    info = frame(client, "flip").json()
    album = next(a for a in client.get("/api/albums").json() if a["cover"])
    song = client.get(f"/api/albums/{album['id']}").json()["tracks"][0]
    anon = TestClient(client.app)  # what a sealed page is: no cookie
    good = f"plugin=flip&sig={info['coverSig']}"
    r = anon.get(f"/api/plugin-covers/album/{album['id']}?{good}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp" and r.content[:4] == b"RIFF"
    assert r.content == client.get(f"/api/albums/{album['id']}/cover").content
    assert anon.get(f"/api/plugin-covers/song/{song['id']}?{good}").status_code == 200
    page_sig = info["src"].split("/~")[1].split("/")[0]
    for bad in ("", "plugin=flip", f"sig={info['coverSig']}", "plugin=flip&sig=nope",
                f"plugin=other&sig={info['coverSig']}", f"plugin=flip&sig={page_sig}"):
        assert anon.get(f"/api/plugin-covers/album/{album['id']}?{bad}").status_code == 403, bad
    assert anon.get(f"/api/plugin-covers/artist/1?{good}").status_code == 404
    assert anon.get(f"/api/plugin-covers/song/999999?{good}").status_code == 404
    # it stops working when the plugin does
    client.put("/api/plugins/flip/me", json={"on": False})
    assert anon.get(f"/api/plugin-covers/album/{album['id']}?{good}").status_code == 404


# ---- sealed frames can't use the API ----

def test_origin_null_refused(client):
    login(client)
    pages_plugin(client)
    song = client.get("/api/tracks/random?limit=1").json()[0]
    sealed = {"Origin": "null"}
    assert client.post(f"/api/tracks/{song['id']}/played", headers=sealed).status_code == 403
    assert client.post("/api/plugin-grants/flip", json={"approve": []}, headers=sealed).status_code == 403
    assert client.put("/api/plugin-store/flip/k", json={"value": 1}, headers=sealed).status_code == 403
    assert client.get("/api/albums", headers=sealed).status_code == 403
    for spelling in ("NULL", " null ", "Null"):
        assert client.get("/api/albums", headers={"Origin": spelling}).status_code == 403, spelling
    assert client.get("/rest/ping", params={"u": "admin", "p": "hunter2", "f": "json"}, headers=sealed).status_code == 403
    assert client.post("/api/login", json={"username": "admin", "password": "hunter2"}, headers=sealed).status_code == 403
    assert client.post(f"/api/tracks/{song['id']}/played", headers={"Origin": "http://testserver"}).status_code in (200, 204)
    assert client.post(f"/api/tracks/{song['id']}/played").status_code in (200, 204)
    assert client.get("/api/albums").status_code == 200
    # Shelf Lite's first screen is a file:// page asking whether an address is a Shelf server
    assert client.get("/api/ping", headers=sealed).status_code == 200


# ---- a page that left Shelf ----

def test_left_logs_it(client):
    login(client)
    host, _ = pages_plugin(client)
    assert client.post("/api/plugin-frames/flip/left").status_code == 204
    assert any("left Shelf" in line["message"] and line["level"] == "warn" for line in host.state.logs("flip"))
    # the plugin's own address space is its own: a route of its called /left still reaches it
    assert client.post("/api/plugins/flip/left").status_code == 404  # this plugin has no such route


# ---- the store's size per plugin and person ----

def fill(host, pid, user_id, rows):
    with host.state.db() as conn:
        conn.executemany("INSERT INTO plugin_store(plugin, user_id, key, value, updated) VALUES (?, ?, ?, ?, 0)",
                         [(pid, user_id, k, v) for k, v in rows])


def test_store_caps_keys(client):
    login(client)
    host, _ = pages_plugin(client)
    fill(host, "flip", 1, [(f"k{i}", "1") for i in range(1000)])
    assert client.put("/api/plugin-store/flip/one-more", json={"value": 1}).status_code == 413
    assert client.put("/api/plugin-store/flip/k5", json={"value": 2}).status_code == 204  # changing one is fine
    assert host.state.store_get("flip", 1, "k5") == 2
    other = sam(client)
    host.state.set_person("flip", 2, on=True)
    assert other.put("/api/plugin-store/flip/one-more", json={"value": 1}).status_code == 204  # per person


def test_store_caps_total_size(client):
    login(client)
    host, _ = pages_plugin(client)
    chunk = '"' + "x" * (100 * 1024 - 2) + '"'  # 100 KB of JSON
    fill(host, "flip", 1, [(f"big{i}", chunk) for i in range(102)])  # 10,444,800 bytes of the 10 MB
    assert client.put("/api/plugin-store/flip/more", json={"value": "y" * (30 * 1024)}).status_code == 204
    assert client.put("/api/plugin-store/flip/again", json={"value": "y" * (30 * 1024)}).status_code == 413
    assert client.put("/api/plugin-store/flip/big0", json={"value": "small"}).status_code == 204  # shrinking is fine
    assert client.put("/api/plugin-store/flip/again", json={"value": "y" * (30 * 1024)}).status_code == 204


# ---- behind a signing-in proxy: never for a cross-site or sealed request ----

def proxied(tmp_path, library):
    from shelf.app import create_app
    from shelf.config import Config
    cfg = Config(music_dirs=[library], data_dir=tmp_path / "data", password="hunter2", online_lyrics=False,
                 music_videos=False, artist_info=False, analyze_tempo=False,
                 proxy_user_header="Remote-User", proxy_trusted=["10.0.0.0/8"])
    app = create_app(cfg, start_scanner=False)
    app.state.scanner.run_once()
    return TestClient(app, client=("10.1.2.3", 5000))


def test_proxy_sign_in_refused_for_sealed_and_cross_site(tmp_path, library):
    proxy = proxied(tmp_path, library)
    sam_ = {"Remote-User": "sam"}
    json_ = {"f": "json"}
    ok = lambda r: r.status_code == 200 and r.json()["subsonic-response"]["status"] == "ok"
    # the web app itself and Subsonic apps behind the proxy
    assert proxy.get("/api/albums", headers=sam_ | {"Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert proxy.get("/api/albums", headers=sam_ | {"Origin": "http://testserver"}).status_code == 200
    assert ok(proxy.get("/rest/getStarred2", params=json_, headers=sam_))
    assert ok(proxy.get("/rest/getStarred2", params=json_, headers=sam_ | {"Sec-Fetch-Site": "same-origin"}))
    assert proxy.get("/api/session", headers=sam_ | {"Sec-Fetch-Site": "none"}).json()["signedIn"] is True
    # a sealed page: Origin null
    for path in ("/rest/getStarred2", "/rest/createPlaylist?name=x", "/rest/star?id=1"):
        assert proxy.get(path, params=json_, headers=sam_ | {"Origin": "null"}).status_code == 403, path
    # a no-cors GET (an <img> or <audio>) from another site or a sealed page: no Origin, but cross-site
    cross = sam_ | {"Sec-Fetch-Site": "cross-site"}
    for path in ("/rest/star?id=1", "/rest/scrobble?id=1", "/rest/getStarred2"):
        r = proxy.get(path, params=json_, headers=cross)
        assert not ok(r), path
        assert r.json()["subsonic-response"]["error"]["code"] in (10, 40), path  # not signed in
    assert proxy.get("/api/albums", headers=cross).status_code == 401
    assert proxy.get("/api/session", headers=cross).json()["signedIn"] is False
    assert proxy.get("/api/session", headers=sam_ | {"Sec-Fetch-Site": "Cross-Site "}).json()["signedIn"] is False
    # their own Subsonic password still works cross-site (it isn't the proxy's word)
    assert proxy.post("/api/users", headers=sam_ | {"Remote-User": "admin"},
                      json={"username": "pat", "password": "pat-pass"}).status_code in (200, 201)
    assert ok(proxy.get("/rest/ping", params=json_ | {"u": "pat", "p": "pat-pass"}, headers={"Sec-Fetch-Site": "cross-site"}))
    # Shelf Lite's file:// first screen
    assert proxy.get("/api/ping", headers={"Origin": "null"}).status_code == 200


# ---- what the web host side uses for shelf.play / shelf.queue and shelf.history.plays (task 11) ----

def test_tracks_by_id(client):
    login(client)
    assert client.get("/api/tracks?ids=").json() == []
    got = client.get("/api/tracks?ids=3,1,999,3")
    assert got.status_code == 200
    assert [t["id"] for t in got.json()] == [3, 1, 3]  # in the order asked, unknown ids left out
    assert got.json()[1]["title"] and got.json()[1]["albumId"]
    assert client.get("/api/tracks?ids=1,x").status_code == 422
    assert TestClient(client.app).get("/api/tracks?ids=1").status_code == 401


def test_history_plays(client):
    login(client)
    assert client.get("/api/history").json() == []
    assert client.post("/api/tracks/2/played").status_code == 200
    plays = client.get("/api/history").json()
    assert [p["song"]["id"] for p in plays] == [2] and plays[0]["at"] > 0
    assert client.get(f"/api/history?since={plays[0]['at'] + 1}").json() == []
    assert client.get("/api/history?limit=0").status_code == 422
    other = sam(client)
    assert other.get("/api/history").json() == []  # only your own


def test_signed_page_files_load_from_a_sealed_page(client):
    """A sealed page's origin is opaque: its module scripts and fonts are cross-origin requests."""
    login(client)
    pages_plugin(client)
    src = frame(client, "flip").json()["src"]
    page = TestClient(client.app).get(src.replace("index.html", "app.js"), headers={"Origin": "null"})
    assert page.status_code == 200 and page.headers["access-control-allow-origin"] == "*"
    assert "credentials" not in str(page.headers).lower()


# ---- the bridge's way to a plugin's own routes, and only those (task 11, fix round 2) ----

ROUTES = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.route("GET", "/ping")
def ping(ctx, request):
    return {"pong": True, "query": request["query"]}

@plugin.route("POST", "/echo/{word}")
def echo(ctx, request, word):
    return {"word": word, "got": request["json"]}

@plugin.route("PUT", "/me")
def mine(ctx, request):
    return {"plugin's own": "me"}
'''


def test_plugin_routes_reach_only_plugin_routes(client):
    login(client)
    host = install(client, "routed", ROUTES)
    (host.get("routed").folder / "plugin.toml").write_text(
        'id = "routed"\nname = "routed"\nversion = "1.0.0"\nauthor = "t"\ntoolkit = ">=1.0, <2"\npermissions = ["history", "playback"]\n')
    host.reload("routed")
    host.state.grant("routed", 1, ["history"])
    assert client.get("/api/plugin-routes/routed/ping?x=1").json() == {"pong": True, "query": {"x": "1"}}
    assert client.post("/api/plugin-routes/routed/echo/hi", json={"a": 1}).json() == {"word": "hi", "got": {"a": 1}}
    # Shelf's own PUT /api/plugins/<id>/me (turn on, approve, settings) is never reached this way
    r = client.put("/api/plugin-routes/routed/me", json={"on": True, "approve": ["playback"]})
    assert r.status_code == 200 and r.json() == {"plugin's own": "me"}
    r = client.put("/api/plugin-routes/routed/%6De", json={"approve": ["playback"]})
    assert r.json() == {"plugin's own": "me"}
    assert host.state.granted("routed", 1) == frozenset({"history"})  # nothing approved
    assert client.get("/api/plugin-routes/routed/nope").status_code == 404
    assert client.delete("/api/plugin-routes/routed/ping").status_code == 404
    # a plugin without a /me route: 404, not the host's endpoint
    install(client, "plain", "from shelf.plugins import Plugin\nplugin = Plugin()\n@plugin.route('GET', '/x')\ndef x(ctx, r):\n    return 1\n")
    assert client.put("/api/plugin-routes/plain/me", json={"on": False}).status_code == 404
    assert host.state.person("plain", 1)[0] is True
    # the same people may use it as through /api/plugins/<id>/…
    assert TestClient(client.app).get("/api/plugin-routes/routed/ping").status_code == 401
    assert sam(client).get("/api/plugin-routes/routed/ping").status_code in (403, 404)
    assert client.get("/api/plugin-routes/nobody/ping").status_code == 404
    host.state.set_person("routed", 1, on=False)
    assert client.get("/api/plugin-routes/routed/ping").status_code in (403, 404)
