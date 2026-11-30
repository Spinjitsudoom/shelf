# My plugin

A starting point for a Shelf plugin. See Shelf's plugin guide (docs/plugins/guide.md in
Shelf's repository) for everything a plugin can do.

1. Copy this folder into `plugins-dev/` in your Shelf data folder, and turn on Admin → Plugins →
   Developer mode. Shelf reloads it whenever you save a file.
2. Rename the folder and the `id` in plugin.toml together.
3. Test it: `python -m pytest tests`. Check it the way the store will:
   `python -m shelf.plugins.check .`
