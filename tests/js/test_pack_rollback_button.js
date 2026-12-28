// "Back to the previous version" in the details window of a Store card (E3a; on the card itself until 2026-12-28).
//
//     node tests/js/test_pack_rollback_button.js
//
// Calls the real `detailsBody`, `theKho` and `rollbackPack` of packs.js: the button shows only for an installed Store
// pack that has a kept version, names that version, never sits on the card, asks once, and posts to /packs/rollback only when the owner says yes. Plus the warning on the
// consent screen for an unverified pack, the strings in both dictionaries and the 48px style.
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}

const win = { ic: (n) => "<svg data-i=\"" + n + "\"></svg>", Alpine: { store: () => ({ go() {} }) } };
const doc = {
  getElementById: () => null, querySelector: () => null, querySelectorAll: () => [],
  createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, querySelectorAll: () => [], appendChild() {} }),
  body: { appendChild() {} },
};
const oldAlpine = globalThis.Alpine;
globalThis.Alpine = win.Alpine;
const SRC = fs.readFileSync(path.join(ROOT, "dashboard", "packs.js"), "utf8");
new Function("window", fs.readFileSync(path.join(ROOT, "dashboard", "pack-details.js"), "utf8"))(win);
new Function("window", "document", "fetch", SRC)(win, doc, () => Promise.resolve({}));
const P = win.JavisPacks || {};
const VI = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const EN = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));

check("packs.js exposes rollbackPack", typeof P.rollbackPack === "function");

const pack = (o) => Object.assign({ id: "acme.x", kind: "tool", name: { vi: "X" }, description: { vi: "d" },
  tier: "data", verified: true, nguon: "kho", author: { name: "Javis" }, version: "3.0.0" }, o);

// While the pack is still being read (null) and after a failed read, what the catalog knows stays in reach.
const details = (g) => [null, { failed: true }, { runs_code: false }].map(info => P.detailsBody(g, info));
const kept = pack({ installed: true, installed_version: "3.0.0", previous_version: "2.0.0" });
check("an installed pack with a kept version offers it in its details, with the version",
  details(kept).every(h => h.indexOf('data-kho-act="lui"') >= 0 && h.indexOf(VI["store.btn.rollback"]) >= 0
    && h.indexOf("v2.0.0") >= 0), details(kept)[0]);
check("the card itself has no such button", P.theKho(kept).indexOf('data-kho-act="lui"') < 0);
check("the button reuses the secondary style and has its 48px class",
  /class="kho-btn kho-btn-phu kho-btn-lui"/.test(details(kept)[0]));
check("no kept version: no button",
  details(pack({ installed: true, installed_version: "3.0.0", previous_version: "" })).every(h => h.indexOf("kho-btn-lui") < 0));
check("not installed: no button, even if a kept version is reported",
  P.detailsBody(pack({ installed: false, previous_version: "2.0.0" })).indexOf("kho-btn-lui") < 0);
check("an app connector never shows it",
  details(pack({ nguon: "app", installed: true, previous_version: "2.0.0" })).every(h => h.indexOf("kho-btn-lui") < 0));

(async () => {
  const posts = [];
  const post = (url, body) => { posts.push([url, body]); return Promise.resolve({ ok: true, version: "2.0.0" }); };
  let asked = null;
  const g = pack({ installed: true, installed_version: "3.0.0", previous_version: "2.0.0" });

  let r = await P.rollbackPack(g, post, (o) => { asked = o; return Promise.resolve(false); });
  check("it asks before doing anything", asked && /2\.0\.0/.test(asked.tieu) && /3\.0\.0/.test(asked.than), asked);
  check("saying no posts nothing", r.huy === true && posts.length === 0);

  let n = 0;
  r = await P.rollbackPack(g, post, () => { n++; return Promise.resolve(true); });
  check("asks exactly once", n === 1);
  check("saying yes posts the pack id to /packs/rollback",
    r.ok && posts.length === 1 && posts[0][0] === "/packs/rollback" && posts[0][1].id === "acme.x", posts);

  r = await P.rollbackPack(pack({ installed: true, previous_version: "1.0.0", replaces_installed: "acme.old" }),
    post, () => Promise.resolve(true));
  check("a pack that replaced an old id rolls back under the installed id", posts[1][1].id === "acme.old", posts);

  r = await P.rollbackPack(g, () => Promise.resolve({ ok: false }), () => Promise.resolve(true));
  check("a failure without a message gets the localized one", r.ok === false && r.error === VI["store.rollback_failed"], r);

  check("the click handler calls rollbackPack for the button", /act === "lui"[\s\S]{0,80}rollbackPack\(g\)/.test(SRC));
  check("the consent screen warns about an unverified pack",
    /d\.signature && d\.signature\.state === "unverified"/.test(SRC) && /store\.inspect\.unverified\.body/.test(SRC));

  const keys = ["store.btn.rollback", "store.details.previous", "store.details.use_previous", "store.rollback.title", "store.rollback.body", "store.rollback.yes",
                "store.rollback_failed", "store.inspect.unverified.title", "store.inspect.unverified.body",
                "sec.ev.pack_signature_refused", "sec.ev.pack_rolled_back"];
  check("every new string is in vi and en", keys.every(k => VI[k] && EN[k]), keys.filter(k => !VI[k] || !EN[k]));
  check("the dialog says the data stays as the newer version left it",
    /Dữ liệu/.test(VI["store.rollback.body"]) && /data/.test(EN["store.rollback.body"])
    && /older version may not read it/.test(EN["store.rollback.body"]));
  check("the button reads as asked", VI["store.btn.rollback"] === "Quay lại bản trước"
    && EN["store.btn.rollback"] === "Back to the previous version");

  const CSS = fs.readFileSync(path.join(ROOT, "dashboard", "console.css"), "utf8");
  check("console.css gives the button 48px", /\.kho-nut \.kho-btn-lui \{[^}]*min-height: 48px/.test(CSS));

  globalThis.Alpine = oldAlpine;
  console.log("");
  if (fails.length) {
    console.log("FAIL - test_pack_rollback_button: " + fails.length + ": " + fails.join("; "));
    process.exit(1);
  }
  console.log("OK - test_pack_rollback_button");
})();
