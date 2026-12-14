# PyInstaller recipe for Shelf Server on Windows. Run from the repository root:
#   pyinstaller --noconfirm packaging/windows/shelf-server.spec
# It makes dist/Shelf Server/ with two programs: "Shelf Server.exe" (the tray icon people
# start) and shelf-server.exe (the server it runs without a window). ffmpeg goes in
# dist/Shelf Server/ffmpeg/ separately (see the release workflow).
import importlib.util
import pkgutil
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = SPECPATH + "/../.."

# Plugins (src/shelf/plugins) may use any of Python's standard library, not just what Shelf
# imports, so all of it goes in, bar the GUI, test and packaging tools. Listed from the files
# (nothing imported); checked after the build by shelf.plugins.stdlib_check.
SKIP = {"tkinter", "turtle", "turtledemo", "idlelib", "test", "lib2to3", "ensurepip", "venv", "pydoc_data",
        "this", "antigravity", "__phello__", "_pyrepl"}


def stdlib_modules():
    out = []
    for name in sorted(sys.stdlib_module_names - SKIP):
        if name.startswith("_"):
            continue
        spec = importlib.util.find_spec(name)
        if spec is None:
            continue  # not on this system (Unix-only modules on Windows)
        out.append(name)
        if spec.submodule_search_locations:
            for m in pkgutil.walk_packages(spec.submodule_search_locations, name + ".", onerror=lambda _: None):
                if ".test" not in m.name and not m.name.rsplit(".", 1)[-1].startswith("_"):
                    out.append(m.name)
    return out


STDLIB = stdlib_modules()

server = Analysis(
    [ROOT + "/packaging/windows/server_entry.py"],
    pathex=[ROOT + "/src"],
    datas=collect_data_files("shelf") + collect_data_files("certifi"),  # the web app; Mozilla's authorities (trust.py)
    hiddenimports=collect_submodules("shelf") + collect_submodules("uvicorn") + STDLIB,
    excludes=["tkinter", "essentia"],
)
tray = Analysis(
    [ROOT + "/packaging/windows/tray.py"],
    pathex=[ROOT + "/src", ROOT + "/packaging/windows"],
    datas=[(ROOT + "/desktop/build/icon.png", ".")],
    hiddenimports=["pystray._win32", "shelf.updates"],
    excludes=["tkinter"],
)

server_exe = EXE(
    PYZ(server.pure), server.scripts, [], exclude_binaries=True,
    name="shelf-server", icon=ROOT + "/desktop/build/icon.ico", console=True,
)
tray_exe = EXE(
    PYZ(tray.pure), tray.scripts, [], exclude_binaries=True,
    name="Shelf Server", icon=ROOT + "/desktop/build/icon.ico", console=False,
)
COLLECT(
    server_exe, server.binaries, server.datas,
    tray_exe, tray.binaries, tray.datas,
    name="Shelf Server",
)
