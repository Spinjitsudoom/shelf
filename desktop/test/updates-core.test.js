// node --test desktop/test  (no Electron needed)
const test = require("node:test");
const assert = require("node:assert");
const { newer, macAsset } = require("../app/updates-core");

test("newer compares versions", () => {
  assert.equal(newer("1.0.14", "1.0.13"), true);
  assert.equal(newer("v1.1.0", "1.0.99"), true);
  assert.equal(newer("1.0.13", "1.0.13"), false);
});

test("the Mac update is the release's .dmg", () => {
  const assets = [
    { name: "Shelf-Setup-1.0.14.exe", browser_download_url: "https://x/exe" },
    { name: "Shelf-1.0.14-mac.dmg", browser_download_url: "https://x/dmg" },
    { name: "shelf_1.0.14_amd64.deb", browser_download_url: "https://x/deb" },
  ];
  assert.deepEqual(macAsset(assets), { name: "Shelf-1.0.14-mac.dmg", url: "https://x/dmg" });
  assert.equal(macAsset([{ name: "Shelf-Setup-1.0.14.exe" }]), null);
});

test("the Mac update ignores the zip", () => {
  const assets = [{ name: "Shelf-1.0.14-mac.zip", browser_download_url: "https://x/zip" },
                  { name: "Shelf-1.0.14-mac.dmg", browser_download_url: "https://x/dmg" }];
  assert.equal(macAsset(assets).url, "https://x/dmg");
});
