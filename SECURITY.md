# Security

## Reporting a problem

If you find a way into someone's Shelf, their music or their accounts, please report it
privately: on GitHub, open the **Security** tab of this repository and choose **Report a
vulnerability**. Please don't open a public issue for it.

Say what you found, how to make it happen, and which version of Shelf. You'll get an answer,
and a fix in a new release, as soon as it can be done.

## What's supported

Only the latest release gets security fixes. The server tells its admin when there's a new one
(or, in Docker, pull the new image).

## How Shelf keeps things safe

- Passwords are kept only as scrypt hashes. Eight wrong passwords from one address lock it out
  for up to 15 minutes.
- Apps made for Subsonic sign in with an app password or an API key, never the account's own
  password. Neither can change accounts: that needs the account password.
- API keys are kept only as SHA-256 fingerprints and are shown once, when made.
- Share links open only what was shared, can run out, and are off until an admin turns them on.
- Podcast feeds and episodes are fetched only from the public internet, never from addresses
  inside your network.
- A reverse proxy's sign-in header is believed only from the proxy's own addresses.
- Shelf never sends your music anywhere. What it does look up online (lyrics, artist details,
  music videos, podcasts, new releases) can be turned off in config.toml.

For using Shelf away from home, Tailscale (see the README) or HTTPS through a reverse proxy
(see docs/docker.md) keep passwords from crossing the internet in the clear.

## Plugins

- A plugin's Python code runs on the server with Shelf's own access, so every plugin in the
  store is read and tested before it's listed. Install plugins from the store, or from people
  you trust.
- A plugin says what it needs (its permissions), and each person sees that list and approves it
  before turning the plugin on. Asking for something it didn't declare is refused.
- Plugin pages are sealed. They run in a sandboxed frame with no cookie and no way into Shelf's
  pages or storage, and they load only their own files: without the `network` permission they
  can't fetch or load anything from the internet. A page that sends itself elsewhere is noticed,
  closed and logged (the admin sees it in the plugin's log), and the store review checks for it.
  They reach Shelf only through the bridge, which checks the plugin's permissions and limits how
  often it's called.
- A theme's CSS can load only the theme's own files.
- **Signing in through a reverse proxy? Keep browsers up to date.** Shelf doesn't take the
  proxy's word for requests made by a sealed page or by another website, which it recognises by
  `Origin: null` or `Sec-Fetch-Site: cross-site`. Browsers that don't send `Sec-Fetch-Site`
  (Safari before 16.4, Firefox before 90) leave a gap there: another site, or a sealed page, could
  make the proxy sign in a plain image or link request. It can't read the answer, but a Subsonic
  address that changes something with a plain GET (starring a song, for example) could still
  happen. Signing in with Shelf's own accounts (no proxy sign-in) isn't affected.
