import time

from fastapi.testclient import TestClient

from test_plugins_seams import install, login, wait_for

API = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.route("GET", "/hello")
def hello(ctx, request):
    return {"hi": ctx.user["name"], "q": request["query"].get("x")}

@plugin.route("POST", "/songs/{song_id}")
def song(ctx, request, song_id):
    return {"song": song_id, "body": request["json"]}
'''


def test_routes(client):
    login(client)
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    install(client, "api", API, people=(1,))
    assert client.get("/api/plugins/api/hello?x=1").json() == {"hi": "admin", "q": "1"}
    assert client.post("/api/plugins/api/songs/7", json={"a": 1}).json() == {"song": "7", "body": {"a": 1}}
    assert client.get("/api/plugins/api/nope").status_code == 404
    assert client.get("/api/plugins/missing/hello").status_code == 404
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    assert sam.get("/api/plugins/api/hello").status_code == 403  # sam didn't turn it on
    assert TestClient(client.app).get("/api/plugins/api/hello").status_code == 401


def test_pages_stay_inside_the_plugin(client):
    login(client)
    host = install(client, "api", API, people=(1,))
    pages = host.get("api").folder / "pages"
    pages.mkdir()
    (pages / "index.html").write_text("<h1>Hello</h1>")
    r = client.get("/plugins/api/index.html")
    assert r.status_code == 200 and "Hello" in r.text
    for bad in ("../plugin.toml", "%2e%2e/plugin.toml", "..%2Fplugin.py", "/etc/passwd"):
        assert client.get(f"/plugins/api/{bad}").status_code == 404, bad


JOBS = '''
from shelf.plugins import Plugin
plugin = Plugin()

@plugin.job(every="5 min")
def tick(ctx):
    ctx.shared_store.set("ticks", ctx.shared_store.get("ticks", 0) + 1)

@plugin.job(every="1 h", per_person=True)
def mine(ctx):
    ctx.store.set("mine", ctx.user["name"])

@plugin.job(every="1 day")
def broken(ctx):
    raise RuntimeError("job went wrong")
'''


def test_jobs_run_in_a_background_process(client):
    login(client)
    host = install(client, "jobs", JOBS, people=(1,))
    scheduler = client.app.state.plugin_jobs
    now = time.time()
    scheduler.tick(now)
    assert wait_for(lambda: host.state.store_get("jobs", 0, "ticks") == 1, 20)
    assert wait_for(lambda: host.state.store_get("jobs", 1, "mine") == "admin", 20)
    assert wait_for(lambda: any("job went wrong" in line["message"] for line in host.state.logs("jobs")), 20)
    scheduler.tick(now + 60)  # not due again yet
    time.sleep(1)
    assert host.state.store_get("jobs", 0, "ticks") == 1
