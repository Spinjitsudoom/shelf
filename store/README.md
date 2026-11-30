# Shelf plugin store

The plugins listed here can be installed on any [Shelf](https://github.com/Spinjitsudoom/shelf)
server from **Admin → Plugins**. Every one was read and tested before it was listed.

## For people running Shelf

Open Admin → Plugins on your server, pick a plugin and press Install. Each person on the server
then turns it on (and sets it up) in their own Settings → Plugins, on any of their devices.
Plugins run on your server with the same access as Shelf itself, which is why each one is
reviewed first.

## Sending a plugin

The easiest way is the form at <https://spinjitsudoom.github.io/my-portfolio/plugins.html>:
sign in with GitHub, drop your plugin's folder on it and send. Or do it by hand, with a pull
request:

1. Write it against the Shelf plugin toolkit (`shelf.plugins`). The examples in Shelf's
   repository (`plugins/examples/`) are a good start.
2. Check it the way the store will: `python -m shelf.plugins.check path/to/your-plugin`.
3. Open a pull request that adds (or updates) **only** `plugins/<your-id>/`: its
   `plugin.toml`, `icon.png`, `plugin.py`, and whatever else it carries (`pages/`, `vendor/`, `tests/`,
   `README.md`, `theme.toml`). Don't add zips or touch `index.json`: those are built after
   review.
4. The check runs on the pull request, and its report is in the run's summary. The owner then
   reads the code. When it's merged, the store builds the zip from exactly that code, and
   servers can install it within minutes.

If pull requests aren't your thing, use the form above instead.

### Its image

Put an `icon.png` in the plugin's folder: a PNG, square, at least 256×256 (512×512 is a good
size) and no bigger than 500 KB. The check fails without it.

### Tags

Add `tags` to `plugin.toml`: one to five, each made of lowercase letters, digits and dashes
(at most 20 characters, like `home` or `last-fm`). Pick existing ones on the form or make your
own; new tags are approved with the plugin.

### Updates

Change `version` in `plugin.toml` and open a pull request as before. A version that has been
published never changes, so every fix needs a new version. Servers see the update in Admin
(or install it by themselves, if their admin chose that).

### What gets a plugin turned down

- Code that's minified, obfuscated or downloads more code to run later.
- Sending anything anywhere that `what_it_uses` doesn't say.
- Mining, ads, tracking, or anything harmful to the server or the people using it.
- Reaching into Shelf's insides instead of the toolkit, when the toolkit can do it.
- Libraries Shelf doesn't carry that aren't in the plugin's own `vendor/` folder.

## How it works

- `plugins/<id>/`: each plugin's reviewed source.
- `zips/<id>-<version>.zip` and `index.json`: built by `tools/publish.py` on main
  (`.github/workflows/publish.yml`), with each zip's SHA-256. Shelf installs only what
  `index.json` lists, and only when the download's hash matches.
