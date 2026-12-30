// Paid Store packs on the dashboard (2026-12-22).
//
//     node tests/js/test_paid_pack_card.js
//
// Calls the real functions of packs.js: the card of a paid pack offers Buy (the shop link with this install's id and
// the way back) and "I have bought it" instead of Install until a code is saved, then Install, with Change and Remove
// code in the details window; the code form refuses a mistyped code before it reaches the server; the shop's `#license-code=` link is asked about once
// and saved only on yes. Plus the console.js hook that clears the fragment, the locked "Staff" page handing over to
// the Store card, the strings in both dictionaries and the 48px buttons. And (2026-12-31) an installed pack whose newest
// version nobody could tell never reads "this is the latest": it says what to do, with one button for it.
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}

const win = { ic: (n) => "<svg data-i=\"" + n + "\"></svg>", Alpine: { store: () => ({ go() {} }) } };
const MODAL = { el: null };
const doc = {
  getElementById: (id) => (id === "packModal" ? MODAL.el : null), querySelector: () => null, querySelectorAll: () => [],
  createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, querySelectorAll: () => [], appendChild() {} }),
  body: { appendChild(el) { if (el && el.id === "packModal") MODAL.el = el; } },
};
const oldAlpine = globalThis.Alpine;
globalThis.Alpine = win.Alpine;
globalThis.location = { origin: "https://javis.example.vn", pathname: "/", search: "", hash: "" };
const SRC = fs.readFileSync(path.join(ROOT, "dashboard", "packs.js"), "utf8");
new Function("window", fs.readFileSync(path.join(ROOT, "dashboard", "pack-details.js"), "utf8"))(win);
new Function("window", "document", "fetch", SRC)(win, doc, () => Promise.resolve({}));
const P = win.JavisPacks || {};
const VI = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const EN = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));
const IID = "0123456789abcdef0123456789abcdef";

// ---- the code and the link ----
check("a code is upper-cased and stripped", P.licenseCode(" jb-ab12-cd34 ") === "JB-AB12-CD34");
["JB-AB12", "XX-AB12-CD34", "JB-AB12-CD345", "", null].forEach(x =>
  check("not a code: " + JSON.stringify(x), P.licenseCode(x) === ""));
check("fragment alone", P.licenseFromHash("#license-code=JB-AB12-CD34") === "JB-AB12-CD34");
check("fragment after the Store page link", P.licenseFromHash("#p=packs#license-code=jb-ab12-cd34") === "JB-AB12-CD34");
check("fragment as a second part", P.licenseFromHash("#p=packs&license-code=JB-AB12-CD34") === "JB-AB12-CD34");
check("a broken fragment is ignored", P.licenseFromHash("#license-code=%E0%A4%A") === ""
  && P.licenseFromHash("#license-code=<script>") === "" && P.licenseFromHash("#p=packs") === "");

const href = P.buyHref("https://my.javisos.com/buy?product=javis.business", IID, "https://javis.example.vn/#p=packs");
check("Buy carries the install id and the way back",
  href === "https://my.javisos.com/buy?product=javis.business&install=" + IID
    + "&return=" + encodeURIComponent("https://javis.example.vn/#p=packs"), href);
check("Buy never leaves the shop host", P.buyHref("https://evil.example/buy", IID, "") === ""
  && P.buyHref("https://my.javisos.com.evil.example/buy", IID, "") === "" && P.buyHref("javascript:x", IID, "") === "");
check("Buy needs a real install id", P.buyHref("https://my.javisos.com/buy", "nope", "") === "");
const hijack = P.buyHref("https://my.javisos.com/buy?product=x&install=ffffffffffffffffffffffffffffffff&return=https://evil.example/&install=1",
  IID, "https://javis.example.vn/#p=packs");
const hq = new URL(hijack).searchParams;
check("Buy drops an install or return the catalog link already had", hq.getAll("install").length === 1
  && hq.get("install") === IID && hq.getAll("return").length === 1 && hq.get("return") === "https://javis.example.vn/#p=packs"
  && hq.get("product") === "x" && hijack.indexOf("evil") < 0, hijack);
check("Buy takes the shop host in any letter case", P.buyHref("https://MY.JavisOS.com/buy", IID, "").indexOf("install=" + IID) > 0);
check("Buy refuses another port, a login or a fragment", P.buyHref("https://my.javisos.com:8443/buy", IID, "") === ""
  && P.buyHref("https://a:b@my.javisos.com/buy", IID, "") === "" && P.buyHref("https://my.javisos.com/buy#x", IID, "") === ""
  && P.buyHref("http://my.javisos.com/buy", IID, "") === "");

// ---- the card ----
const pack = (o) => Object.assign({ id: "javis.business", kind: "bundle", name: { vi: "Javis Business" },
  description: { vi: "d" }, tier: "code", verified: true, nguon: "kho", author: { name: "Javis" }, version: "1.0.0",
  download: { url: "https://api.javisos.com/api/packs/javis.business/1.0.0.zip", sha256: "a".repeat(64) },
  paid: { product: "javis.business", buy_url: "https://my.javisos.com/buy?product=javis.business" } }, o);
const d = P.markPaid({ license: { code_saved: false }, install_id: IID, packs: [pack({})] });
const before = P.theKho(d.packs[0]);
check("no code yet: Buy is the main button, with the install id", /class="kho-btn kho-btn-chinh kho-btn-ma" data-kho-buy/.test(before)
  && before.indexOf("install=" + IID) >= 0 && before.indexOf('target="_blank"') >= 0
  && before.indexOf(VI["store.signin.buy_named"].replace("{name}", "Javis Business")) >= 0, before);
check("no code yet: \"I have bought it\" on the card too, as a line of text (the key form is one step further)",
  /class="kho-link" data-kho-act="signin"/.test(before) && before.indexOf(VI["store.signin.have_bought"]) >= 0
  && before.indexOf("Buy") < 0);
const beforeInside = P.detailsBody(d.packs[0]), beforeFoot = P.detailsFoot(d.packs[0]);
check("no code yet: the details window offers both as well", /data-kho-act="signin"/.test(beforeInside)
  && /class="mp-btn primary" data-kho-buy/.test(beforeFoot) && beforeFoot.indexOf("install=" + IID) >= 0
  && beforeFoot.indexOf('data-kho-act="cai"') < 0, beforeFoot);
check("no code yet: no Install button", before.indexOf('data-kho-act="cai"') < 0);
const noLink = P.theKho(Object.assign(pack({ paid: { product: "javis.business", buy_url: "" } }), { install_id: IID }));
check("no shop link: \"I have bought it\" becomes the main button", noLink.indexOf("data-kho-buy") < 0
  && /kho-btn kho-btn-chinh kho-btn-ma" data-kho-act="signin"/.test(noLink), noLink);

const saved = P.markPaid({ license: { code_saved: true }, install_id: IID, packs: [pack({})] }).packs[0];
const after = P.theKho(saved);
check("code saved: Install is back, through the usual path", after.indexOf('data-kho-act="cai"') >= 0);
check("code saved: Change and Remove are not on the card", !/data-kho-act="(?:doima|xoama)"/.test(after));
const inside = P.detailsBody(saved);
check("code saved: the details window says so, with Change and Remove", inside.indexOf(VI["store.paid.saved"]) >= 0
  && /data-kho-act="doima"/.test(inside) && /data-kho-act="xoama"/.test(inside));
check("code saved: Remove is the very last thing in the window, in red with its own icon",
  inside.lastIndexOf("data-kho-act=") === inside.indexOf('data-kho-act="xoama"')
  && /kho-btn-ma-xoa" data-kho-act="xoama"[^>]*><svg data-i="trash-2">/.test(inside), inside);
check("code saved: no Buy and no code in the page", (after + inside + P.detailsFoot(saved)).indexOf("data-kho-buy") < 0
  && (after + inside).indexOf("JB-") < 0);
const instPack = Object.assign(pack({ installed: true, installed_version: "1.0.0" }), { code_saved: false });
const inst = P.theKho(instPack);
check("installed with no code: \"I have bought it\" in the details, nothing extra on the card",
  /data-kho-act="signin"/.test(P.detailsBody(instPack, { runs_code: true })) && !/data-kho-act="signin"/.test(inst)
  && inst.indexOf("data-kho-buy") < 0);
// 2026-12-24: the core's built-in entry (server/paid_packs.py) when the index does not list the pack: no version and no
// fingerprint yet, the shop link with no query. Same card: Buy with the install id, then "I have bought it".
const builtin = P.markPaid({ license: { code_saved: false }, install_id: IID, packs: [pack({ version: "", catalog: "builtin",
  download: { url: "https://api.javisos.com/api/packs/javis.business/latest.zip", sha256: "" },
  paid: { product: "javis.business", buy_url: "https://my.javisos.com/buy" } })] }).packs[0];
const bcard = P.theKho(builtin);
check("built-in entry: Buy opens the shop with the install id", bcard.indexOf("https://my.javisos.com/buy?install=" + IID) >= 0
  && /data-kho-act="signin"/.test(bcard) && bcard.indexOf('data-kho-act="cai"') < 0 && bcard.indexOf(" · v") < 0, bcard);

// ---- installed, and the newest version is not known (`latest_check`, server/paid_packs.py) ----
const here = (how, o) => P.markPaid({ license: { code_saved: how !== "no_code" }, install_id: IID, packs: [pack(Object.assign({
  installed: true, installed_version: "0.14.1", version: "", latest_check: how }, o))] }).packs[0];
const LATEST = VI["store.installed_latest"].replace("{ver}", "0.14.1");
const said = (k) => VI["store.unchecked." + k].replace("{ver}", "0.14.1");
const mainOf = (html) => (/<div class="kho-nut"><button class="([^"]*)" data-kho-act="([a-z]+)"[^>]*>([^<]*)</.exec(html) || []).slice(1);
[["signin", "signin", "store.signin.again"], ["no_code", "signin", "store.signin.have_bought"], ["ended", "shop", "store.paid.open_shop"],
 ["offline", "go", "store.btn.uninstall"]].forEach(([why, act, label]) => {
  const g = here(why), html = P.theKho(g), body = P.detailsBody(g, { runs_code: true }), foot = P.detailsFoot(g);
  check(why + ": the card says it, and never that this is the latest", html.indexOf(said(why)) >= 0 && html.indexOf(LATEST) < 0
    && body.indexOf(said(why)) >= 0 && body.indexOf(LATEST) < 0, html);
  check(why + ": the main button is the one way on", mainOf(html)[1] === act && mainOf(html)[2] === VI[label], mainOf(html));
  check(why + ": the details window has the same button, and Uninstall", foot.indexOf('data-kho-act="' + act + '"') >= 0
    && foot.indexOf('data-kho-act="go"') >= 0, foot);
  check(why + ": sign-in is offered once in the window, not twice", (body + foot).split('data-kho-act="signin"').length === (act === "signin" ? 2 : 1));
});
check("signin: the window says the code stopped working, no green tick, and keeps Change and Remove",
  P.detailsBody(here("signin")).indexOf(VI["store.paid.stale"]) >= 0 && P.detailsBody(here("signin")).indexOf(VI["store.paid.saved"]) < 0
  && /doima[^]*xoama/.test(P.detailsBody(here("signin"))));
check("a good answer still says it plainly", P.theKho(here("ok", { version: "0.14.1" })).indexOf(LATEST) >= 0
  && mainOf(P.theKho(here("ok", { version: "0.14.1" })))[1] === "go");
const keptNew = P.theKho(here("offline", { version: "0.19.1" }));
check("offline with an older answer that has a newer version: the update is still offered", mainOf(keptNew)[1] === "cai"
  && keptNew.indexOf(said("offline")) < 0);
check("offline with an older answer that has the same version: not called the latest",
  P.theKho(here("offline", { version: "0.14.1" })).indexOf(LATEST) < 0);
check("a pack that is off keeps Turn on as its main button", mainOf(P.theKho(here("signin", { enabled: false })))[1] === "bat"
  && P.theKho(here("signin", { enabled: false })).indexOf(said("signin")) >= 0);
check("not installed: the same card as before", P.theKho(here("signin", { installed: false, installed_version: "" })).indexOf("kho-daicai") < 0
  && P.uncheckedWhy(here("signin", { installed: false, installed_version: "" })) === "");
const bare = { id: "acme.x", kind: "tool", name: { vi: "X" }, nguon: "kho", paid: {}, version: "", installed: true, installed_version: "1.0.0" };
check("a free pack the catalog gives no version for: only \"installed\", nothing to press", P.uncheckedWhy(bare) === ""
  && P.theKho(bare).indexOf(VI["store.installed_here"]) >= 0 && P.theKho(bare).indexOf("kho-daicai can") < 0
  && P.theKho(bare).indexOf(VI["store.installed_latest"].split("{ver}")[1]) < 0 && mainOf(P.theKho(bare))[1] === "go");

const free = P.theKho({ id: "acme.x", kind: "tool", name: { vi: "X" }, nguon: "kho", paid: {}, version: "1.0.0" });
check("a free pack is untouched", free.indexOf("kho-btn-ma") < 0 && free.indexOf('data-kho-act="cai"') >= 0);
check("a free pack has no code part in its details",
  !/kho-btn-ma|signin/.test(P.detailsBody({ id: "acme.x", kind: "tool", name: { vi: "X" }, nguon: "kho", paid: {}, version: "1.0.0" })));

(async () => {
  // ---- saving ----
  const posts = [];
  const post = (url, body) => { posts.push([url, body]); return Promise.resolve({ ok: true, code_saved: !!body.code }); };
  let r = await P.saveLicenseCode("JB-12", post);
  check("a mistyped code never reaches the server", !r.ok && r.error === VI["store.paid.format"] && posts.length === 0);
  r = await P.saveLicenseCode("jb-ab12-cd34", post);
  check("a good code is posted in its one form", r.ok && posts[0][0] === "/packs/license-code" && posts[0][1].code === "JB-AB12-CD34");
  r = await P.saveLicenseCode("", post);
  check("an empty code clears", r.ok && posts[1][1].code === "");

  // ---- the shop's way back ----
  posts.length = 0;
  let asked = 0;
  let res = await P.acceptLicenseLink("#p=packs", { ask: () => { asked++; return Promise.resolve(true); }, post });
  check("no code in the link: nothing asked", res === "none" && asked === 0 && posts.length === 0);
  let shown = null;
  res = await P.acceptLicenseLink("#license-code=JB-AB12-CD34", { ask: (o) => { shown = o; return Promise.resolve(false); }, post });
  check("the owner is asked first, and no means nothing saved", res === "declined" && posts.length === 0);
  check("the question shows only part of the code", shown && shown.than.indexOf("JB-AB12-") >= 0 && shown.than.indexOf("CD34") < 0, shown);
  res = await P.acceptLicenseLink("#p=packs#license-code=JB-AB12-CD34", { ask: () => Promise.resolve(true), post });
  check("yes saves it once", res === "saved" && posts.length === 1 && posts[0][1].code === "JB-AB12-CD34");

  let replaceShown = null;
  await P.acceptLicenseLink("#license-code=JB-AB12-CD34", { saved: true, ask: (o) => { replaceShown = o; return Promise.resolve(false); }, post });
  check("a code already saved: the question says the new one replaces it", replaceShown
    && replaceShown.than.indexOf(VI["store.paid.link_replace"]) >= 0 && shown.than.indexOf(VI["store.paid.link_replace"]) < 0);
  check("the question does not claim where the link came from", [shown.tieu, shown.canhTieu, shown.than,
    VI["store.paid.link_title"], VI["store.paid.link_q"], VI["store.paid.link_body"], EN["store.paid.link_title"],
    EN["store.paid.link_q"], EN["store.paid.link_body"]].every(t => String(t).indexOf("my.javisos.com") < 0));

  // ---- licence errors: one heading, neutral words ----
  P.licenseError(pack({}), { ok: false, license: "refused", error: "Mã không dùng được cho gói này nữa, xem ở my.javisos.com" });
  const refusedHtml = MODAL.el ? MODAL.el.innerHTML : "";
  check("403: the shop link, no Enter code, the server's words once", refusedHtml.indexOf('id="pkGiaHan"') >= 0
    && refusedHtml.indexOf("pkNhapLai") < 0 && refusedHtml.split("xem ở my.javisos.com").length === 2
    && refusedHtml.indexOf(VI["store.paid.open_shop"]) >= 0, refusedHtml);
  check("no repeated heading in the error", refusedHtml.indexOf("pkm-canh-tieu") < 0
    && refusedHtml.indexOf(VI["store.err.title"]) < 0 && !/hết hạn|expired/i.test(refusedHtml));
  P.licenseError(pack({}), { ok: false, license: "wrong", error: "Mã chưa đúng." });
  check("401: a button to type the code again", MODAL.el.innerHTML.indexOf('id="pkNhapLai"') >= 0
    && MODAL.el.innerHTML.indexOf("pkGiaHan") < 0);

  // ---- the update-all path marks paid packs too ----
  const fetched = { ok: true, license: { code_saved: true }, install_id: IID, packs: [pack({ installed: true })] };
  const win2 = { ic: () => "", Alpine: win.Alpine };
  new Function("window", "document", "fetch", SRC)(win2, doc, () => Promise.resolve({ json: () => Promise.resolve(fetched) }));
  const list = await win2.JavisPacks.freshForUpdateAll([{ id: "javis.business" }]);
  check("freshForUpdateAll marks the paid pack", fetched.packs[0].code_saved === true && fetched.packs[0].install_id === IID, list);

  // ---- the fragment leaves the address bar first ----
  const replaced = [];
  globalThis.history = { replaceState: (a, b, url) => { replaced.push(url); globalThis.location.hash = ""; } };
  globalThis.location.hash = "#p=packs#license-code=JB-AB12-CD34";
  let urlWhenAsked = null;
  await P.acceptLicenseLink(globalThis.location.hash, { ask: () => { urlWhenAsked = globalThis.location.hash; return Promise.resolve(false); }, post });
  check("the code is out of the URL before the owner is asked", replaced.length === 1 && replaced[0] === "/" && urlWhenAsked === "", replaced);
  delete globalThis.history;

  // ---- console.js hook ----
  const CON = fs.readFileSync(path.join(ROOT, "dashboard", "console.js"), "utf8");
  const at = CON.indexOf("license-(?:code|handoff)=/.test(h)");
  const block = CON.slice(at, at + 900);
  check("console.js routes the link to the Store", at > 0 && block.indexOf("acceptLicenseLink(h)") >= 0
    && block.indexOf('go("packs")') >= 0);
  check("console.js never runs it for a member", block.indexOf("if (isMember()) return;") >= 0
    && block.indexOf("if (isMember()) return;") < block.indexOf("acceptLicenseLink"));
  check("console.js clears the code from the address bar before the member check and the lazy load",
    block.indexOf("dropLicenseFragment();") >= 0 && block.indexOf("dropLicenseFragment();") < block.indexOf("isMember()")
    && block.indexOf("dropLicenseFragment();") < block.indexOf("JavisNapCham"));
  const helperAt = CON.indexOf("function dropLicenseFragment()");
  const helper = CON.slice(helperAt, helperAt + 300);
  check("...with replaceState, only for a licence fragment", helperAt > 0 && helper.indexOf("history.replaceState(") > 0
    && helper.indexOf("LICENSE_FRAGMENT.test(") > 0 && /const LICENSE_FRAGMENT = \/\(\?:\^#\|\[#&\]\)license-\(\?:code\|handoff\)=\//.test(CON));
  check("...and the comment does not promise the browser history is clean",
    /browser's own list of visited addresses may\s+(?:\/\/\s*)?still hold/.test(CON) && /browser's own list of visited addresses may\s+(?:\/\/\s*)?still hold/.test(SRC));

  // ---- the locked Staff page hands over to the Store card ----
  const node = () => ({ innerHTML: "", hidden: false, _c: {}, querySelector(sel) { return this._c[sel] || (this._c[sel] = node()); } });
  const lwin = { t: (k) => k, ic: () => "" };
  new Function("window", fs.readFileSync(path.join(ROOT, "dashboard", "locked-page.js"), "utf8"))(lwin);
  let opened = null;
  const el = node();
  lwin.JavisLockedPage.render(el, { slot: "staff", state: "upgrade", upgradeUrl: "https://javisos.com/business",
    store: true, pack: "javis.business" }, { store: (p) => { opened = p; }, back() {} });
  const acts = el._c[".lockpg-actions"];
  check("the locked page draws Upgrade as a button to the Store card", acts.innerHTML.indexOf("lockpg-store") >= 0
    && acts.innerHTML.indexOf("<a ") < 0, acts.innerHTML);
  acts._c[".lockpg-store"].onclick();
  check("...which opens that pack's card", opened === "javis.business");
  const el2 = node();
  lwin.JavisLockedPage.render(el2, { slot: "staff", state: "upgrade", upgradeUrl: "https://javisos.com/business" }, {});
  check("a pack not sold from the Store keeps the outside link", el2._c[".lockpg-actions"].innerHTML.indexOf("<a ") >= 0);
  const RAIL = fs.readFileSync(path.join(ROOT, "dashboard", "rail-layout.js"), "utf8");
  check("rail-layout.js passes store and pack on", /store: x\.store === true/.test(RAIL) && /pack: \/\^\[a-z0-9\]/.test(RAIL));

  // ---- strings and style ----
  const keys = Object.keys(VI).filter(k => /^store\.(paid|unchecked)\./.test(k)).concat("store.signin.again");
  check("every new string is in vi and en", keys.length >= 15 && keys.every(k => VI[k] && EN[k]), keys.filter(k => !EN[k]));
  check("no long dash in the new strings", keys.every(k => !/[\u2013\u2014]/.test(VI[k] + EN[k])));
  check("the form explanation sits behind the (i)", /infoBody\(esc\(tw\("store\.paid\.form_info"\)\)\)/.test(SRC));
  const CSS = fs.readFileSync(path.join(ROOT, "dashboard", "console.css"), "utf8");
  check("the paid buttons are 48px with 16px words", /\.kho-nut \.kho-btn-ma \{[^}]*min-height: 48px[^}]*font-size: 16px/.test(CSS));
  check("the licence error text is 17px", /\.pkm-canh\.kho-ma-canh \{ font-size: 17px; \}/.test(CSS));

  globalThis.Alpine = oldAlpine;
  console.log("");
  if (fails.length) {
    console.log("FAIL - test_paid_pack_card: " + fails.length + ": " + fails.join("; "));
    process.exit(1);
  }
  console.log("OK - test_paid_pack_card");
})();
