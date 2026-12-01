"""Writes the toolkit reference (docs/plugins/reference.md) from the toolkit's own docstrings:

    python -m shelf.plugins.reference > docs/plugins/reference.md

A test checks the file in the repository matches, so the reference never drifts from the code.
"""

from __future__ import annotations

import inspect

from . import PERSONAL_EVENTS, SERVER_EVENTS, TOOLKIT, Card, Cover, HomeRow, Lyrics, Plugin, check, manifest, testing, theme
from .context import Context, Http, Library, Log, Response, Store, _PersonActions, _PersonLibrary


def _sig(fn, drop_self: bool = True) -> str:
    params = list(inspect.signature(fn).parameters.values())
    if drop_self and params and params[0].name == "self":
        params = params[1:]
    return "(" + ", ".join(str(p) for p in params) + ")"


def _doc(obj) -> str:
    return inspect.cleandoc(obj.__doc__ or "").strip()


def _methods(cls, names=None, prefix="") -> list[str]:
    out = []
    for name, fn in inspect.getmembers(cls, inspect.isfunction):
        if name.startswith("_") or (names and name not in names):
            continue
        out.append(f"#### `{prefix}{name}{_sig(fn)}`\n")
        if _doc(fn):
            out.append(_doc(fn) + "\n")
    return out


def render() -> str:
    lines = [
        f"# Shelf plugin toolkit {TOOLKIT}: reference",
        "",
        "Generated from the toolkit's code by `python -m shelf.plugins.reference`; the guide",
        "(guide.md) explains how the pieces fit together.",
        "",
        "## The toolkit",
        "",
        _doc(__import__("shelf.plugins", fromlist=["x"])),
        "",
        "## `Plugin`: hooks",
        "",
        _doc(Plugin),
        "",
    ]
    order = ["on", "home_row", "autoplay", "search", "lyrics", "cover", "menu_action", "screen_opened", "panel", "sidebar", "route", "job"]
    for name in order:
        fn = getattr(Plugin, name)
        lines += [f"### `@plugin.{name}{_sig(fn)}`", "", _doc(fn), ""]
    lines += ["### Events", "", "For each person who turned the plugin on: " + ", ".join(f"`{e}`" for e in PERSONAL_EVENTS) + ".",
              "", "For the server: " + ", ".join(f"`{e}`" for e in SERVER_EVENTS) + ".", ""]
    lines += ["## What hooks hand back", ""]
    for fn in (HomeRow, Card, Lyrics, Cover):
        lines += [f"### `{fn.__name__}{_sig(fn, False)}`", "", _doc(fn), ""]
    lines += ["## `ctx`", "", _doc(Context), ""]
    lines += ["### `ctx.library`", "", _doc(Library), "",
              "Songs, albums and playlists come as the apps get them (plain dicts). `plays`, `likes` and",
              "`playlists` are the person's the hook runs for (empty in server parts).", ""]
    lines += _methods(Library, names={"songs", "song", "albums", "album", "artist", "search"}, prefix="ctx.library.")
    lines += _methods(_PersonLibrary, prefix="ctx.library.")
    lines += ["### `ctx.actions`", "", "Changes made for the person the hook runs for (not in server parts).", ""]
    lines += _methods(_PersonActions, prefix="ctx.actions.")
    lines += ["### `ctx.store` and `ctx.shared_store`", "", _doc(Store), "",
              "`ctx.store` is this person's; `ctx.shared_store` is one for the whole server.", ""]
    lines += _methods(Store, prefix="ctx.store.")
    lines += ["### `ctx.http`", "", _doc(Http), ""]
    lines += _methods(Http, prefix="ctx.http.")
    lines += ["A `Response` has `status`, `headers`, `body` (bytes), `text` and `json()`.", ""]
    lines += ["### `ctx.log`", "", "Lines in the plugin's log, shown to the admin in Admin → Plugins.", ""]
    lines += _methods(Log, prefix="ctx.log.")
    lines += ["## plugin.toml", "", _doc(manifest).split("\n\n")[0], "", "Setting types: " +
              ", ".join(f"`{t}`" for t in manifest.TYPES) + ".", ""]
    example = [line[4:] for line in _doc(theme).splitlines() if line.startswith("    ") or not line.strip()]
    example = "\n".join(example).strip().splitlines()
    lines += ["## theme.toml", "", "```toml", *example, "```", "",
              "Colour keys: " + ", ".join(f"`{k}`" for k in theme.KEYS) + ".", ""]
    lines += ["## What a plugin can import", "",
              "The Python standard library, `shelf.plugins`, its own files and `vendor/` folder, and what Shelf carries: " +
              ", ".join(f"`{m}`" for m in sorted(check.BUNDLED, key=str.casefold)) + ".", ""]
    lines += ["## Testing: `shelf.plugins.testing`", "", _doc(testing), ""]
    for fn in (testing.load, testing.fake_context, testing.song):
        lines += [f"### `{fn.__name__}{_sig(fn, False)}`", "", _doc(fn), ""]
    lines += ["## Checking: `python -m shelf.plugins.check`", "", _doc(check), ""]
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    print(render(), end="")
