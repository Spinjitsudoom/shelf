"""The plugin store: only what it lists, only when the hash matches, installed safely."""

import hashlib
import io
import json
import stat
import zipfile

import pytest

from shelf.plugins import store as stores
from shelf.plugins.store import Store, StoreError
from test_plugins_seams import login

CODE = "from shelf.plugins import Plugin\nplugin = Plugin()\n"


def toml(pid="hello", version="1.0.0", toolkit=">=1.0, <2"):
    return f'id = "{pid}"\nname = "Hello"\nversion = "{version}"\nauthor = "tests"\ntoolkit = "{toolkit}"\n'


def a_zip(files: dict, top: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(f"{top}/{name}" if top else name, text)
    return buf.getvalue()


class FakeStore:
    """A store on this computer: the index and its zips, by address."""

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.plugins: list[dict] = []
        self.asked: list[str] = []

    def add(self, pid, version, data, toolkit=">=1.0, <2", sha=None):
        url = f"https://store.test/zips/{pid}-{version}.zip"
        self.files[url] = data
        entry = next((p for p in self.plugins if p["id"] == pid), None)
        if entry is None:
            entry = {"id": pid, "name": pid.title(), "author": "tests", "summary": "Says hello.", "what_it_uses": "Nothing.", "versions": []}
            self.plugins.append(entry)
        entry["versions"].append({"version": version, "toolkit": toolkit, "url": url,
                                  "sha256": sha or hashlib.sha256(data).hexdigest(), "size": len(data)})

    def fetch(self, url, limit):
        self.asked.append(url)
        if url == "https://store.test/index.json":
            return json.dumps({"format": 1, "plugins": self.plugins}).encode()
        if url not in self.files:
            raise StoreError("Couldn’t reach the plugin store (404)")
        if len(self.files[url]) > limit:
            raise StoreError("That download is too big")
        return self.files[url]


@pytest.fixture
def shop(client):
    login(client)
    fake = FakeStore()
    meta = {}
    s = Store(client.app.state.cfg.data_dir, client.app.state.plugins, "https://store.test/index.json",
              meta.get, meta.__setitem__, fetch=fake.fetch)
    return s, fake


def test_install_update_remove(shop, client):
    s, fake = shop
    host = client.app.state.plugins
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    [item] = s.listing()
    assert (item["id"], item["version"], item["installed"], item["fits"], item["update"]) == ("hello", "1.0.0", None, True, False)

    assert s.install("hello", turn_on=True) == "1.0.0"
    loaded = host.get("hello")
    assert loaded.plugin is not None and loaded.source == "store" and loaded.folder.name == "1.0.0"
    assert host.state.server("hello")[0] is True  # a fresh install is on for the server
    host.state.set_person("hello", 1, on=True, settings={"x": 1})

    fake.add("hello", "1.1.0", a_zip({"plugin.toml": toml(version="1.1.0"), "plugin.py": CODE}, top="hello"))
    assert s.updates() == {}  # the list is kept 10 minutes…
    s.index(fresh=True)
    assert s.updates() == {"hello": "1.1.0"}
    assert s.install("hello") == "1.1.0"
    assert host.get("hello").folder.name == "1.1.0"
    assert sorted(p.name for p in (s.root / "hello").iterdir()) == ["1.1.0"]  # the old one's gone
    assert host.state.person("hello", 1) == (True, {"x": 1})  # settings carry over
    assert s.updates() == {}

    s.remove("hello")
    assert host.get("hello") is None and not (s.root / "hello").exists()
    assert host.state.person("hello", 1)[0] is True  # kept, unless asked
    s.install("hello")
    s.remove("hello", data=True)
    assert host.state.person("hello", 1) == (False, {})
    with pytest.raises(StoreError):
        s.remove("hello")


def test_only_what_the_store_reviewed(shop, client):
    s, fake = shop
    good = a_zip({"plugin.toml": toml(), "plugin.py": CODE})
    fake.add("hello", "1.0.0", good, sha="0" * 64)
    with pytest.raises(StoreError, match="doesn’t match"):
        s.install("hello")
    assert client.app.state.plugins.get("hello") is None and not (s.root / "hello" / "1.0.0").exists()
    with pytest.raises(StoreError, match="isn’t in the store"):
        s.install("other")


def test_the_download_must_be_what_was_listed(shop):
    s, fake = shop
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(pid="sneaky"), "plugin.py": CODE}))
    with pytest.raises(StoreError, match="not hello 1.0.0"):
        s.install("hello")
    fake.plugins.clear()
    fake.add("hello", "2.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    with pytest.raises(StoreError, match="not hello 2.0.0"):
        s.index(fresh=True) and s.install("hello")


def test_needs_a_newer_shelf(shop):
    s, fake = shop
    fake.add("hello", "3.0.0", a_zip({"plugin.toml": toml(version="3.0.0", toolkit=">=9.0"), "plugin.py": CODE}), toolkit=">=9.0")
    [item] = s.listing()
    assert item["fits"] is False and item["needs"] == ">=9.0"
    with pytest.raises(StoreError, match="newer Shelf"):
        s.install("hello")
    # An older version that fits is offered instead.
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    [item] = s.listing(fresh=True)
    assert item["fits"] and item["version"] == "1.0.0"


def test_a_broken_update_keeps_the_old_version(shop, client):
    s, fake = shop
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    s.install("hello")
    fake.add("hello", "1.1.0", a_zip({"plugin.toml": toml(version="1.1.0"), "plugin.py": "raise RuntimeError('oops')\n"}))
    s.index(fresh=True)
    with pytest.raises(StoreError, match="couldn’t start: RuntimeError: oops"):
        s.install("hello")
    item = client.app.state.plugins.get("hello")
    assert item.folder.name == "1.0.0" and item.plugin is not None
    assert sorted(p.name for p in (s.root / "hello").iterdir()) == ["1.0.0"]


@pytest.mark.parametrize("name", ["../evil.py", "/etc/evil", "C:/evil", "a/../../evil"])
def test_no_files_outside_its_folder(tmp_path, name):
    with pytest.raises(StoreError, match="outside its folder"):
        stores.unpack(a_zip({"plugin.toml": toml(), name: "x"}), tmp_path / "p")
    assert not (tmp_path / "evil.py").exists()


def test_no_links_and_limits(tmp_path, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "/etc/passwd")
    with pytest.raises(StoreError, match="link"):
        stores.unpack(buf.getvalue(), tmp_path / "a")
    monkeypatch.setattr(stores, "MAX_FILES", 2)
    with pytest.raises(StoreError, match="too many files"):
        stores.unpack(a_zip({"a": "1", "b": "2", "c": "3"}), tmp_path / "b")
    monkeypatch.setattr(stores, "MAX_UNPACKED", 10)
    with pytest.raises(StoreError, match="too big"):
        stores.unpack(a_zip({"a": "x" * 11}), tmp_path / "c")
    with pytest.raises(StoreError, match="isn’t a zip"):
        stores.unpack(b"not a zip", tmp_path / "d")


def test_one_top_folder_is_the_plugin(tmp_path):
    stores.unpack(a_zip({"plugin.toml": toml(), "pages/index.html": "<p>"}, top="hello-main"), tmp_path / "p")
    assert (tmp_path / "p" / "plugin.toml").is_file() and (tmp_path / "p" / "pages" / "index.html").is_file()


def test_bad_listings_are_left_out():
    got = stores.parse_index(json.dumps({"plugins": [
        {"id": "Bad Id", "versions": [{"version": "1", "toolkit": ">=1", "url": "u", "sha256": "a"}]},
        {"id": "no-versions", "versions": []},
        {"id": "bad-range", "versions": [{"version": "1", "toolkit": "soon", "url": "u", "sha256": "a"}]},
        {"id": "bad-version", "versions": [{"version": "../../x", "toolkit": ">=1.0", "url": "u", "sha256": "a"},
                                           {"version": "1.0.0-beta", "toolkit": ">=1.0", "url": "u", "sha256": "a"}]},
        {"id": "good", "name": "Good", "versions": [{"version": "1.2.0", "toolkit": ">=1.0", "url": "u", "sha256": "AB"},
                                                    {"version": "1.10.0", "toolkit": ">=1.0", "url": "u2", "sha256": "cd"}]},
        "nonsense",
    ]}))
    assert [p["id"] for p in got] == ["good"]
    assert [v["version"] for v in got[0]["versions"]] == ["1.10.0", "1.2.0"] and got[0]["versions"][1]["sha256"] == "ab"
    with pytest.raises(StoreError):
        stores.parse_index("not json")
    assert stores.parse_index('{"plugins": 5}') == [] and stores.parse_index("[]") == []
    assert stores.parse_index('{"plugins": [{"id": "x", "versions": 3}]}') == []


def test_unreachable_store_keeps_the_last_list(shop):
    s, fake = shop
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    assert len(s.listing()) == 1
    s._fetch = lambda url, limit: (_ for _ in ()).throw(StoreError("Couldn’t reach the plugin store (offline)"))
    assert len(s.listing(fresh=True)) == 1 and "offline" in s.error
    fresh = Store(s.root.parent, s.host, s.url, dict().get, lambda k, v: None, fetch=s._fetch)
    with pytest.raises(StoreError, match="offline"):
        fresh.listing()
    assert fresh.updates() == {}


def test_updates_by_themselves(shop, client):
    s, fake = shop
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    s.install("hello")
    fake.add("hello", "1.1.0", a_zip({"plugin.toml": toml(version="1.1.0"), "plugin.py": CODE}))
    assert s.check() == []  # off by default
    assert s.installed("hello") == "1.0.0"
    s.set_auto(True)
    assert s.auto() and s.check() == ["hello"]
    assert s.installed("hello") == "1.1.0"


def test_admin_store_endpoints(client):
    login(client)
    fake = FakeStore()
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    s = client.app.state.plugin_store
    s.url, s._fetch = "https://store.test/index.json", fake.fetch

    got = client.get("/api/admin/plugins/store").json()
    assert [p["id"] for p in got["plugins"]] == ["hello"] and got["error"] is None
    r = client.post("/api/admin/plugins/store/hello/install").json()
    assert r["installed"] == "1.0.0"
    [p] = r["plugins"]
    assert (p["id"], p["source"], p["serverOn"], p["update"]) == ("hello", "store", True, None)
    assert client.get("/api/plugins").json()[0]["id"] == "hello"  # people see it now

    fake.add("hello", "1.1.0", a_zip({"plugin.toml": toml(version="1.1.0"), "plugin.py": CODE}))
    assert client.get("/api/admin/plugins/store?fresh=1").json()["plugins"][0]["update"] is True
    assert client.get("/api/admin/plugins").json()["plugins"][0]["update"] == "1.1.0"
    assert client.post("/api/admin/plugins/store/hello/install").json()["installed"] == "1.1.0"

    assert client.put("/api/admin/plugins/store/auto-update", json={"on": True}).json()["autoUpdate"] is True
    r = client.post("/api/admin/plugins/store/nope/install")
    assert r.status_code == 400 and "isn’t in the store" in r.json()["detail"]
    assert client.delete("/api/admin/plugins/hello?data=1").json()["plugins"] == []
    assert client.delete("/api/admin/plugins/hello").status_code == 400

    # Only admins.
    client.post("/api/users", json={"username": "sam", "password": "sam-pass"})
    from fastapi.testclient import TestClient
    sam = TestClient(client.app)
    login(sam, "sam", "sam-pass")
    assert sam.get("/api/admin/plugins/store").status_code == 403
    assert sam.post("/api/admin/plugins/store/hello/install").status_code == 403
    assert sam.delete("/api/admin/plugins/hello").status_code == 403


def test_store_unreachable_says_so(client):
    login(client)
    s = client.app.state.plugin_store
    s._fetch = lambda url, limit: (_ for _ in ()).throw(StoreError("Couldn’t reach the plugin store (offline)"))
    got = client.get("/api/admin/plugins/store").json()
    assert got["plugins"] == [] and "offline" in got["error"]


@pytest.mark.parametrize("pid", ["..", ".", "", "a/../..", "Hello"])
def test_remove_only_takes_plugin_ids(shop, pid):
    s, _ = shop
    (s.root / "other").mkdir(parents=True)  # so plugins/.. exists
    marker = s.root.parent / "keep.txt"
    marker.write_text("x")
    with pytest.raises(StoreError):
        s.remove(pid)
    assert marker.exists()


def test_remove_endpoint_refuses_odd_names(client):
    login(client)
    marker = client.app.state.cfg.data_dir / "keep.txt"
    marker.write_text("x")
    (client.app.state.cfg.data_dir / "plugins" / "other").mkdir(parents=True)
    assert client.delete("/api/admin/plugins/..").status_code in (400, 404, 405)
    assert client.delete("/api/admin/plugins/%2E%2E").status_code in (400, 404, 405)
    assert marker.exists() and (client.app.state.cfg.data_dir).is_dir()


# ---- images and tags ----

def index_with(**extra) -> str:
    """An index with one plugin; `extra` adds the newer per-plugin fields (icon, tags, author_avatar…)."""
    entry = {"id": "hello", "name": "Hello", "author": "tests", "summary": "Says hello.",
             "versions": [{"version": "1.0.0", "toolkit": ">=1.0, <2", "url": "u", "sha256": "ab"}]} | extra
    return json.dumps({"format": 1, "plugins": [entry]})


def test_index_keeps_icon_tags_and_drops_bad_tags():
    [p] = stores.parse_index(index_with(icon="https://x/i.png", tags=["home", "BAD TAG!", "lyrics"],
                                        author_avatar="https://avatars.test/u/1"))
    assert p["icon"] == "https://x/i.png" and p["tags"] == ["home", "lyrics"]
    assert p["author_avatar"] == "https://avatars.test/u/1"


def test_old_index_without_new_fields_still_lists():
    [p] = stores.parse_index(index_with())  # no icon/tags/author_avatar keys
    assert p["icon"] == "" and p["tags"] == [] and p["author_avatar"] == ""


ODD_ADDRESSES = ["javascript:alert(1)", "data:image/png;base64,AAAA", "/etc/passwd", 5, None, ["https://x/i.png"],
                 "http://x/i.png", "https://x/i.png\n", "JavaScript:alert(1)"]


@pytest.mark.parametrize("icon", ODD_ADDRESSES)
def test_odd_icons_are_left_out(icon):
    """Pictures and links only from https addresses: no plain http (mixed content, cleartext on
    Android), no javascript: or data:, nothing after the address."""
    [p] = stores.parse_index(index_with(icon=icon, author_avatar=icon, homepage=icon))
    assert p["icon"] == "" and p["author_avatar"] == "" and p["homepage"] == ""


def test_https_homepage_is_kept():
    [p] = stores.parse_index(index_with(homepage="https://example.test/hello"))
    assert p["homepage"] == "https://example.test/hello"


def test_odd_tags_are_left_out():
    [p] = stores.parse_index(index_with(tags="home"))
    assert p["tags"] == []
    [p] = stores.parse_index(index_with(tags=["home\n", "a", 5, None, "a", "b", "c", "d", "e", "f", "x" * 21]))
    assert p["tags"] == ["a", "b", "c", "d", "e"]  # valid ones only, once each, at most 5


def test_store_listing_and_installed_plugins_carry_icon_and_tags(client):
    login(client)
    fake = FakeStore()
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml() + 'tags = ["home"]\n', "plugin.py": CODE}))
    fake.plugins[0] |= {"icon": "https://store.test/icons/hello.png", "tags": ["home", "stats"]}
    s = client.app.state.plugin_store
    s.url, s._fetch = "https://store.test/index.json", fake.fetch

    [listed] = client.get("/api/admin/plugins/store").json()["plugins"]
    assert listed["icon"] == "https://store.test/icons/hello.png" and listed["tags"] == ["home", "stats"]
    client.post("/api/admin/plugins/store/hello/install")
    # No icon.png in its folder: the store's picture; its tags are its own plugin.toml's.
    [p] = client.get("/api/admin/plugins").json()["plugins"]
    assert p["icon"] == "https://store.test/icons/hello.png" and p["tags"] == ["home"]
    assert client.get("/api/plugins").json()[0]["icon"] == "https://store.test/icons/hello.png"
    assert client.get("/api/plugin-icons/hello").status_code == 404


def test_the_listing_carries_what_the_store_page_shows(shop):
    s, fake = shop
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    entry = fake.plugins[0]
    entry.update(official=True, author_avatar="https://github.com/someone.png",
                 settings=["Your webhook", 5, "x" * 500], server_settings=["API key"])
    entry["versions"][0]["published"] = "2026-11-30"
    [item] = s.listing()
    assert item["official"] is True and item["authorAvatar"] == "https://github.com/someone.png"
    assert item["settings"] == ["Your webhook", "x" * 120] and item["serverSettings"] == ["API key"]
    assert item["published"] == "2026-11-30" and item["size"] > 0
    # Odd values from someone else's index are left out.
    entry.update(official="yes", author_avatar="javascript:alert(1)", settings="nope")
    [item] = s.listing(fresh=True)
    assert item["official"] is False and item["authorAvatar"] == "" and item["settings"] == []


def test_the_listing_says_what_it_asks_for_when_the_store_does(shop):
    """The store page shows "It can: …" before installing, from the index: the version's list,
    else the plugin's; nothing when the index doesn't say (an older store)."""
    from shelf.plugins import PERMISSION_TEXT
    s, fake = shop
    fake.add("hello", "1.0.0", a_zip({"plugin.toml": toml(), "plugin.py": CODE}))
    [item] = s.listing()
    assert item["permissions"] is None
    fake.plugins[0]["permissions"] = ["network", "History", "teleport", 5, "network"]
    [item] = s.listing(fresh=True)
    assert item["permissions"] == [{"name": "history", "text": PERMISSION_TEXT["history"]},
                                   {"name": "network", "text": PERMISSION_TEXT["network"]}]
    fake.plugins[0]["versions"][0]["permissions"] = []        # the version says: nothing
    [item] = s.listing(fresh=True)
    assert item["permissions"] == []
    fake.plugins[0]["permissions"] = "network"                # odd: as if unsaid
    del fake.plugins[0]["versions"][0]["permissions"]
    [item] = s.listing(fresh=True)
    assert item["permissions"] is None
