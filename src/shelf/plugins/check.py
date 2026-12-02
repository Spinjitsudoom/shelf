"""Check a plugin before it goes to the store (and while writing one):

    python -m shelf.plugins.check path/to/my-plugin

The store's pull-request workflow runs this and posts the report, so the owner's review starts
from it. It fails (exit 1) when the plugin can't be used: plugin.toml is wrong, the folder isn't
named after the id, it doesn't load, its own tests fail, it uses the network without asking, or
one of its pages would leave Shelf (changing its own address, or a link or form aimed outside).
Everything else is a note for the reviewer, not a verdict: things a plugin may well need
(running programs, reading files outside its folder, raw network connections) but that deserve a
careful look.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from . import PERMISSIONS, RESERVED_PERMISSIONS, TOOLKIT, Plugin, manifest as manifests, theme as themes

# What a plugin can import besides the standard library and its own files: what Shelf carries
# (the Windows server has nothing else; see the design's Constraints).
BUNDLED = {"fastapi", "starlette", "pydantic", "anyio", "numpy", "PIL", "mutagen", "certifi", "yt_dlp"}

RISKY_MODULES = {
    "subprocess": "runs other programs",
    "socket": "opens raw network connections (ctx.http is the usual way)",
    "ctypes": "calls native code",
    "pickle": "loads pickled data, which can run code",
    "marshal": "loads Python bytecode",
    "multiprocessing": "starts processes",
    "importlib": "imports modules chosen at run time",
    "sqlite3": "opens SQLite databases (its own storage is ctx.store; a database file is a new thing to look at)",
}
NETWORK_MODULES = ("urllib.request", "http.client", "socket", "requests", "ssl", "smtplib", "ftplib", "imaplib",
                   "poplib", "xmlrpc.client", "urllib3", "httpx", "aiohttp", "websocket", "websockets",
                   "socketserver", "telnetlib", "asyncio.open_connection", "asyncio.start_server",
                   "asyncio.open_unix_connection", "asyncio.start_unix_server")
# asyncio itself is fine; these calls on it (or on its event loop) open connections.
NETWORK_ASYNCIO = ("open_connection", "start_server", "open_unix_connection", "start_unix_server")
NETWORK_LOOP = ("create_connection", "create_server", "create_datagram_endpoint", "create_unix_connection",
                "create_unix_server", "sock_connect")
RISKY_CALLS = {
    "eval": "runs text as code", "exec": "runs text as code", "compile": "compiles text into code",
    "__import__": "imports a module chosen at run time",
    "os.system": "runs a shell command", "os.popen": "runs a shell command",
    "os.remove": "deletes files", "os.unlink": "deletes files", "os.rmdir": "deletes folders",
    "shutil.rmtree": "deletes folders", "os.kill": "stops other processes",
}
RISKY_PREFIXES = {"os.exec": "replaces Shelf with another program", "os.spawn": "runs other programs"}


@dataclass
class Report:
    folder: Path
    name: str = ""
    version: str = ""
    failures: list[str] = field(default_factory=list)   # it can't go in the store like this
    notes: list[str] = field(default_factory=list)      # for the reviewer to look at
    passed: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures

    def markdown(self) -> str:
        title = f"{self.name} {self.version}".strip() or self.folder.name
        lines = [f"## {title}", ""]
        lines += [f"- ✅ {p}" for p in self.passed]
        lines += [f"- ❌ {f}" for f in self.failures]
        lines += ["", "### For the reviewer", ""]
        lines += [f"- {n}" for n in self.notes] or ["- Nothing stood out."]
        lines += ["", "These notes are pointers, not a verdict: read the code itself before approving."]
        return "\n".join(lines) + "\n"


def _own_modules(folder: Path) -> set[str]:
    """Names the plugin can import from its own folder or vendor/."""
    names = set()
    for base in (folder, folder / "vendor"):
        if base.is_dir():
            for p in base.iterdir():
                if p.suffix == ".py":
                    names.add(p.stem)
                elif p.is_dir() and ((p / "__init__.py").exists() or any(p.glob("*.py"))):
                    names.add(p.name)
    return names


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else ""
    return ""


def scan_code(folder: Path) -> list[str]:
    """Notes on what the plugin's own Python files (not vendor/ or tests/) import and call."""
    folder = Path(folder)
    own = _own_modules(folder)
    notes = []
    for path in sorted(folder.rglob("*.py")):
        rel = path.relative_to(folder)
        if rel.parts[0] in ("vendor", "tests") or "__pycache__" in rel.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(rel))
        except SyntaxError as e:
            notes.append(f"`{rel}:{e.lineno}`: doesn't parse ({e.msg})")
            continue
        aliases: dict[str, str] = {}
        for node in ast.walk(tree):
            where = f"`{rel}:{getattr(node, 'lineno', 0)}`"
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
                aliases.update({(a.asname or a.name.split(".")[0]): (a.name if a.asname else a.name.split(".")[0]) for a in node.names})
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
                aliases.update({(a.asname or a.name): f"{node.module}.{a.name}" for a in node.names})
            for mod in mods:
                top = mod.split(".")[0]
                if mod == "shelf.plugins" or mod.startswith("shelf.plugins."):
                    continue
                if top == "shelf":
                    notes.append(f"{where}: imports `{mod}`, Shelf's insides rather than the toolkit; it may break with any Shelf update")
                elif top in RISKY_MODULES:
                    notes.append(f"{where}: imports `{mod}`, which {RISKY_MODULES[top]}")
                elif top not in sys.stdlib_module_names and top not in BUNDLED and top not in own:
                    notes.append(f"{where}: imports `{mod}`, which Shelf doesn't carry; it must be in the plugin's vendor/ folder")
            if isinstance(node, ast.Call):
                name = _dotted(node.func)
                first = name.split(".")[0]
                if first in aliases:  # `from os import system` / `import shutil as sh`
                    name = aliases[first] + name[len(first):]
                why = RISKY_CALLS.get(name) or next((w for p, w in RISKY_PREFIXES.items() if name.startswith(p)), None)
                if why:
                    notes.append(f"{where}: calls `{name}()`, which {why}")
                elif name in ("open", "Path", "pathlib.Path", "io.open") and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and (arg.value.startswith(("/", "~", "\\")) or ":" in arg.value[:3]):
                        notes.append(f"{where}: uses the path `{arg.value}`, outside the plugin's folder")
    return notes


def network_uses(folder: Path) -> list[str]:
    """Where the plugin's own Python files import a network module or call ctx.http."""
    folder = Path(folder)
    found = []
    for path in sorted(folder.rglob("*.py")):
        rel = path.relative_to(folder)
        if rel.parts[0] in ("vendor", "tests") or "__pycache__" in rel.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            for mod in mods:
                if any(mod == n or mod.startswith(n + ".") for n in NETWORK_MODULES):
                    found.append(f"`{rel}:{node.lineno}` imports `{mod}`")
                    break
            if isinstance(node, ast.Attribute) and node.attr == "http" and _dotted(node).split(".")[-2:] == ["ctx", "http"]:
                found.append(f"`{rel}:{node.lineno}` uses `ctx.http`")
            if isinstance(node, ast.Attribute) and ((node.attr in NETWORK_ASYNCIO and _dotted(node.value) == "asyncio")
                                                    or node.attr in NETWORK_LOOP):
                found.append(f"`{rel}:{node.lineno}` uses `{_dotted(node) or node.attr}`")
    return found


# ---- pages: they run sealed and stay in Shelf ----

PAGE_SUFFIXES = (".html", ".htm", ".js", ".mjs")
# What sends the frame to another address. The host closes a page that does ("it left Shelf").
# `location` on its own (not song.location, $location or data-location) or on the window's names.
_LOC = r"(?:\b(?:window|document|self|top|parent|globalThis)\.|(?<![\w$.-]))location"
_LOC_PARTS = r"\.(?:href|search|pathname|host|hostname|protocol|port)"   # not .hash: that stays on the page
_NAVIGATION = [
    (re.compile(_LOC + r"\s*\+?=(?!=)"), "location ="),
    (re.compile(_LOC + _LOC_PARTS + r"\s*\+?=(?!=)"), "location.… ="),
    (re.compile(r"\[\s*['\"`]location['\"`]\s*\](?:" + _LOC_PARTS + r")?\s*\+?=(?!=)"), '["location"] ='),
    (re.compile(_LOC + r"\.(?:assign|replace|reload)\s*\("), "location.assign/replace/reload()"),
    (re.compile(r"\b(?:window|self|globalThis|top|parent)\.open\s*\("), "window.open()"),
    (re.compile(r"\b(?:top|parent)\.location\b"), "top.location"),
    (re.compile(r"<meta\b[^>]*\bhttp-equiv\s*=\s*[\"']?refresh", re.I), '<meta http-equiv="refresh">'),
]
_TAG = re.compile(r"""<(a|area|form|button|input)\b((?:[^>"']|"[^"]*"|'[^']*')*)>""", re.I)   # a ">" in a quoted value doesn't end it
_DECLARED = re.compile(r"\b(?:let|const)\s+$")   # `let location = …` is the page's own variable (a top-level `var location =` navigates)
_ATTR = re.compile(r"""([\w:-]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""")
_OUTSIDE = re.compile(r"\s*(?:https?:|[/\\]{2})", re.I)
_API = re.compile(r"(?<![\w.-])/(?:api|rest)(?![\w.-])[^\s\"'`<>()\\]*")


def _line(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def scan_pages(folder: Path, plugin_id: str) -> tuple[list[str], list[str], int]:
    """(failures, notes, files looked at) for the plugin's pages/ folder: a sealed page mustn't go
    to another address by itself or point a link with a target, or a form, outside Shelf; and it
    reaches Shelf only through the bridge, so other /api addresses are noted."""
    folder = Path(folder)
    pages = folder / "pages"
    failures, notes, seen = [], [], 0
    if not pages.is_dir():
        return failures, notes, seen
    own = f"/api/plugins/{plugin_id}"
    for path in sorted(p for p in pages.rglob("*") if p.is_file() and p.suffix.lower() in PAGE_SUFFIXES):
        rel = path.relative_to(folder).as_posix()
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        seen += 1
        lines = set()
        for pattern, label in _NAVIGATION:
            for m in pattern.finditer(text):
                if label == "location =" and _DECLARED.search(text, max(0, m.start() - 12), m.start()):
                    continue
                line = _line(text, m.start())
                if line in lines:
                    continue
                lines.add(line)
                failures.append(f"`{rel}:{line}`: `{label}` sends the page to another address, and Shelf closes a page "
                                "that does (it left Shelf). Open its other pages with a link or shelf.open({page: …}), "
                                "and outside sites with shelf.openLink(url)")
        for m in _TAG.finditer(text):
            tag = m.group(1).lower()
            attrs = {k.lower(): v.strip("\"'") for k, v in _ATTR.findall(m.group(2))}
            name = {"a": "href", "area": "href", "form": "action"}.get(tag, "formaction")
            value = attrs.get(name)
            if value is None or not _OUTSIDE.match(value) or (tag in ("a", "area") and "target" not in attrs):
                continue
            failures.append(f"`{rel}:{_line(text, m.start())}`: `<{tag} {name}=\"{value}\">` points outside Shelf, which "
                            "a sealed page can't open: use shelf.openLink(url), which asks the person first")
        for m in _API.finditer(text):
            found = m.group(0)
            if found == own or found.startswith(own + "/"):
                continue
            notes.append(f"`{rel}:{_line(text, m.start())}`: uses `{found}`, which isn't one of its own routes "
                         f"(`{own}/…`). A sealed page reaches the rest of Shelf only through the bridge "
                         "(shelf.call, shelf.play, shelf.history…), so this will fail")
    return failures, notes, seen


def check(folder: Path, run_tests: bool = True) -> Report:
    folder = Path(folder).resolve()
    r = Report(folder)
    try:
        m = manifests.read(folder)
    except manifests.ManifestError as e:
        r.failures.append(f"plugin.toml: {e}")
        return r
    r.name, r.version = m.name, m.version
    r.passed.append("plugin.toml reads")
    if folder.name != m.id:
        r.failures.append(f"The folder must be named after the plugin's id: `{m.id}`")
    if not manifests.toolkit_fits(m.toolkit, TOOLKIT):
        r.failures.append(f"It needs toolkit {m.toolkit}; this Shelf has {TOOLKIT}")
    problem = manifests.icon_problem(folder)
    if problem:
        r.failures.append(f"{problem}: the store shows it beside the plugin's name")
    else:
        with (folder / "icon.png").open("rb") as f:
            w = int.from_bytes(f.read(24)[16:20], "big")
        r.passed.append(f"icon.png is {w}×{w}")
    if not m.tags:
        r.failures.append("plugin.toml needs 1 to 5 `tags`: the store lists and filters plugins by them")
    else:
        r.passed.append("Tags: " + ", ".join(m.tags))
    if not m.summary.strip():
        r.notes.append("plugin.toml has no `summary`: the store shows it under the name")
    if not m.what_it_uses.strip():
        r.notes.append("plugin.toml has no `what_it_uses`: people see it before installing and turning it on")

    unknown = [p for p in m.permissions if p not in PERMISSIONS and p not in RESERVED_PERMISSIONS]
    for p in unknown:
        r.failures.append(f"plugin.toml asks for the permission `{p}`, which this toolkit doesn't have (a typo, or it needs a newer Shelf)")
    if not m.legacy and not unknown:
        r.passed.append("Permissions: " + (", ".join(m.permissions) or "none"))
    if not m.legacy and "network" not in m.permissions:
        uses = network_uses(folder)
        if uses:
            r.failures.append('It uses the network without asking for it: add "network" to `permissions` in plugin.toml (' + "; ".join(uses[:5]) + ")")

    css = folder / "theme.css"
    if css.is_file():
        try:
            text = css.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            r.failures.append("theme.css can't be read as UTF-8 text")
        else:
            if themes.clean_css(text, themes.own_path) != themes.normalise_css(text):
                r.failures.append("theme.css loads things from outside its folder: only data: and files under theme/ are allowed, and no @import")
            else:
                r.passed.append("theme.css loads nothing from outside its folder")

    page_failures, page_notes, page_files = scan_pages(folder, m.id)
    r.failures += page_failures
    r.notes += page_notes
    if page_files and not page_failures:
        r.passed.append("Its pages stay in Shelf (no going to other addresses, no links or forms aimed outside)")

    # It loads, as Shelf would load it.
    name = "shelf_plugin_check_" + m.id.replace("-", "_")
    vendor = folder / "vendor"
    if vendor.is_dir():
        sys.path.append(str(vendor))
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(name, folder / "plugin.py", submodule_search_locations=[str(folder)])
        if spec is None or spec.loader is None:
            raise ImportError("There's no plugin.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        plugin = getattr(module, "plugin", None)
        if not isinstance(plugin, Plugin):
            raise ImportError("plugin.py needs `plugin = Plugin()` (from shelf.plugins import Plugin)")
        kinds = sorted({h.kind for h in plugin.hooks})
        r.passed.append(f"It loads ({', '.join(kinds) or 'no hooks'})")
        for name_ in plugin.skipped:
            r.failures.append(f"It uses {name_}, which this toolkit doesn't have (a typo, or it needs a newer Shelf)")
    except BaseException as e:
        r.failures.append("It doesn't load: " + "".join(traceback.format_exception_only(type(e), e)).strip())
    finally:
        for mod in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
            sys.modules.pop(mod, None)

    # Its own tests.
    tests = folder / "tests"
    if not tests.is_dir() or not any(tests.glob("test_*.py")):
        r.notes.append("It has no tests (tests/test_*.py)")
    elif run_tests:
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tests)],
                              cwd=folder, capture_output=True, text=True, timeout=600)
        if done.returncode == 0:
            r.passed.append("Its tests pass: " + (done.stdout.strip().splitlines() or ["ok"])[-1])
        else:
            r.failures.append("Its tests fail:\n\n```\n" + "\n".join((done.stdout + done.stderr).strip().splitlines()[-30:]) + "\n```")

    r.notes += scan_code(folder)
    return r


def main(argv: list[str]) -> int:
    folders = [a for a in argv if not a.startswith("--")]
    if not folders:
        print(__doc__)
        return 2
    reports = [check(Path(f), run_tests="--no-tests" not in argv) for f in folders]
    print("\n".join(r.markdown() for r in reports))
    return 0 if all(r.ok for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
