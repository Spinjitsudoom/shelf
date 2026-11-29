// The parts of updating that don't need Electron (tested with node --test desktop/test).

const parse = (v) => String(v).replace(/^v/i, "").split(".").map((n) => parseInt(n, 10) || 0);

/** Whether version a is newer than b ("1.0.14" > "1.0.13"). */
function newer(a, b) {
  const x = parse(a), y = parse(b);
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
  return false;
}

/** The Mac download among a GitHub release's files: its universal .dmg. */
function macAsset(assets) {
  const a = (assets || []).find((x) => /-mac\.dmg$/i.test(x.name || ""));
  return a ? { name: a.name, url: a.browser_download_url } : null;
}

module.exports = { newer, macAsset };
