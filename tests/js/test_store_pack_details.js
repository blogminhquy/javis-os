// "See details" on every Store card (2026-12-28).
//
//     node tests/js/test_store_pack_details.js
//
// Calls the real functions of packs.js and pack-details.js: every card ends with one row of two buttons whatever the pack
// offers; the window shows what the server read (powers, tools by level, contents), says nothing it does not know about a
// pack that is not installed, survives a failed read, and never draws a late answer over another pack.
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const read = (...p) => fs.readFileSync(path.join(ROOT, ...p), "utf8");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}

const win = { ic: (n) => "<svg data-i=\"" + n + "\"></svg>", Alpine: { store: () => ({ go() {} }) },
  JavisInfo: { btn: () => '<button class="info-i"></button>', body: (h) => '<div class="info-body" hidden>' + h + '</div>' } };
// A page with one dialog: packs.js writes its HTML, `#pkDetails` lives as long as the HTML holds it.
const DLG = { el: null, box: null };
function dialog() {
  let html = "";
  return { style: {}, classList: { add() {}, remove() {} }, querySelectorAll: () => [],
    querySelector: (s) => (s === ".pkm-chan" ? { querySelectorAll: () => [] } : null),
    get innerHTML() { return html; },
    set innerHTML(v) {
      html = v;
      const retry = { onclick: null };
      DLG.box = v.indexOf('id="pkDetails"') < 0 ? null
        : { innerHTML: "", retry: retry, querySelectorAll: () => [],
            querySelector(s) { return s === "[data-details-retry]" && this.innerHTML.indexOf("data-details-retry") >= 0 ? retry : null; } };
    } };
}
const doc = {
  getElementById: (id) => (id === "packModal" ? DLG.el : id === "pkDetails" ? DLG.box : null),
  querySelector: () => null, querySelectorAll: () => [], createElement: dialog,
  body: { appendChild(el) { if (el && el.id === "packModal") DLG.el = el; } },
};
const oldAlpine = globalThis.Alpine;
globalThis.Alpine = win.Alpine;
globalThis.location = { origin: "https://javis.example.vn", pathname: "/", search: "", hash: "" };
const SRC = read("dashboard", "packs.js");
new Function("window", read("dashboard", "pack-details.js"))(win);
new Function("window", "document", "fetch", SRC)(win, doc, () => Promise.resolve({}));
const P = win.JavisPacks || {};
const VI = JSON.parse(read("dashboard", "i18n", "vi.json"));
const EN = JSON.parse(read("dashboard", "i18n", "en.json"));

const pack = (o) => Object.assign({ id: "acme.x", kind: "tool", name: { vi: "Gói X" }, description: { vi: "Mô tả gói" },
  tier: "data", verified: true, nguon: "kho", author: { name: "Acme" }, version: "3.0.0" }, o);
const paid = { product: "acme.x", buy_url: "https://my.javisos.com/buy" };
const IID = "0123456789abcdef0123456789abcdef";
const acts = (html) => (html.match(/data-kho-(?:act="\w+"|buy)/g) || []).map(x => x.replace(/data-kho-|act=|"/g, ""));

// ---- the card: one row, the main button and See details ----
const STATES = {
  "not installed": [pack({}), "cai"],
  "installed": [pack({ installed: true, enabled: true, installed_version: "3.0.0", previous_version: "2.0.0" }), "go"],
  "an update waiting": [pack({ installed: true, enabled: true, installed_version: "2.0.0", previous_version: "1.0.0" }), "cai"],
  "off": [pack({ installed: true, enabled: false, installed_version: "3.0.0" }), "bat"],
  "in another brain": [pack({ installed: true, enabled: true, installed_version: "3.0.0", add_to_brain: true }), "addbrain"],
  "a service of Javis": [pack({ nguon: "app", installed: true, version: "" }), "coreoff"],
  "a removed service of Javis": [pack({ nguon: "app", installed: false, version: "" }), "coreon"],
  "paid, no code": [pack({ paid: paid, install_id: IID }), "buy"],
  "paid, no code and no shop link": [pack({ paid: { product: "acme.x", buy_url: "" } }), "signin"],
  "paid, code saved": [pack({ paid: paid, code_saved: true, installed: true, enabled: true, installed_version: "3.0.0",
    previous_version: "2.0.0" }), "go"],
  "paid, installed without a code": [pack({ paid: paid, installed: true, enabled: true, installed_version: "3.0.0" }), "go"],
};
Object.keys(STATES).forEach(name => {
  const [g, main] = STATES[name];
  const card = P.theKho(g);
  const rows = card.split('<div class="kho-nut">');
  check("card, " + name + ": one row, the main button then See details", rows.length === 2
    && acts(rows[1]).join() === main + ",details", acts(rows[rows.length - 1]));
  check("card, " + name + ": the window's footer starts the same main action",
    acts(P.detailsFoot(g)).slice(-1)[0] === (name === "paid, no code and no shop link" ? undefined : main)
    || name === "paid, no code and no shop link", acts(P.detailsFoot(g)));
});
check("a waiting update reads Update, with the version as its title and in the status line",
  P.theKho(STATES["an update waiting"][0]).indexOf(">" + VI["store.btn.update"] + "</button>") >= 0
  && P.theKho(STATES["an update waiting"][0]).indexOf('title="' + VI["store.btn.update_to"].replace("{ver}", "3.0.0") + '"') >= 0);
["an update waiting", "off", "in another brain"].forEach(name =>
  check("Uninstall stays one step away while the main button is something else: " + name,
    acts(P.detailsFoot(STATES[name][0]))[0] === "go"));
check("off, with its assistants in another brain: Install in this brain is still in reach",
  acts(P.detailsFoot(pack({ installed: true, enabled: false, installed_version: "3.0.0", add_to_brain: true }))).join() === "go,addbrain,bat");
check("Uninstall removes the pack that is on the machine, also under its old id",
  /if \(act === "go"\) return hopGo\(el, g\.replaces_installed \|\| g\.id\);/.test(SRC));
check("a service of Javis has no Uninstall of a pack", acts(P.detailsFoot(STATES["a service of Javis"][0])).join() === "coreoff");

// ---- the window: what the server read ----
const INFO = {
  ok: true, installed: true, runs_code: true, has_plugins: true, manages_access: true, open_address: true, tool_hooks: true,
  connectors: [{ id: "c", name: "Dịch vụ C", tools: { readonly: ["c_list", "get_*"], safe: ["c_note"], full: [] } }],
  channels: ["zalo"], pages: ["Nhân viên"],
  brain_items: { agents: ["Chăm sóc khách"], workflows: ["Rà soát"], skills: ["Bán hàng"] },
  tools: [{ name: "x_read", about: "Đọc <b>danh sách</b>.", level: "readonly" }, { name: "x_send", about: "Gửi tin.", level: "full" },
          { name: "x_old", about: "", level: "" }],
};
const mine = STATES["installed"][0];
const full = P.detailsBody(mine, INFO);
["store.details.right.code", "store.details.right.access", "store.details.right.customers", "store.details.right.address",
 "store.details.right.hooks"].forEach(k => check("a power has its line: " + k, full.indexOf(VI[k]) >= 0));
check("the full warning about code sits behind the (i)",
  full.indexOf('<div class="info-body" hidden>' + VI["store.inspect.code.body"]) >= 0);
check("tools are grouped by level, each with the words of its own page", full.indexOf(VI["cs.pl_perm_readonly"]) >= 0
  && full.indexOf(VI["cs.pl_perm_full"]) >= 0 && full.indexOf(VI["cs.cn_perm_safe"]) >= 0
  && full.indexOf('pkd-lv full') > 0 && full.indexOf('pkd-lv safe') > 0);
check("a tool shows what it does and its name, escaped", full.indexOf("Đọc &lt;b&gt;danh sách&lt;/b&gt;.") >= 0
  && full.indexOf("<code>x_read</code>") >= 0 && full.indexOf("<b>danh sách</b>") < 0);
check("a level that is not known says so", full.indexOf(VI["store.details.level_unknown"]) >= 0);
const level = (html, word) => html.split("<details").find(x => x.indexOf(word) >= 0) || "";
check("a name pattern gives no count, exact names do", level(full, "get_*").indexOf("pkd-count") < 0
  && level(full, "c_note").indexOf("pkd-count") >= 0);
check("more than three tools: every level starts closed", full.indexOf("<details class=\"pkd-level\" open") < 0);
check("up to three tools: they are open", P.detailsBody(mine, Object.assign({}, INFO, { connectors: [],
  tools: INFO.tools.slice(0, 2) })).split("<details class=\"pkd-level\" open").length === 3);
check("the contents name the page, connection, channel, partner, workflow and skill",
  ["Nhân viên", "Dịch vụ C", "zalo", "Chăm sóc khách", "Rà soát", "Bán hàng"].every(x => full.indexOf(x) >= 0));
const same = P.detailsBody(mine, { runs_code: false, brain_items: { agents: ["Gói X"] } });
check("a single partner named like the pack is not listed again", same.indexOf(VI["store.details.has.agents"]) < 0);
check("no code: said plainly, with no warning behind an (i)", same.indexOf(VI["store.details.right.no_code"]) >= 0
  && same.indexOf(VI["store.inspect.code.body"]) < 0);
const noTools = P.detailsBody(mine, { runs_code: true, has_plugins: true, tools: [], connectors: [] });
check("a pack with code and no tools says it adds none", noTools.indexOf(VI["store.details.no_tools"]) >= 0
  && noTools.indexOf(VI["store.details.tools"] + "</span>") < 0);

// ---- installed but not running: what is missing may simply be unread ----
const partial = P.detailsBody(mine, { complete: false, runs_code: false, has_plugins: true, tools: [], connectors: [] });
check("a pack that is not running says the list may be incomplete, and denies nothing",
  partial.indexOf(VI["store.details.partial"]) >= 0 && partial.indexOf(VI["store.details.right.no_code"]) < 0
  && partial.indexOf(VI["store.details.no_tools"]) < 0);
check("a running pack has no such line", full.indexOf(VI["store.details.partial"]) < 0
  && noTools.indexOf(VI["store.details.partial"]) < 0);

// ---- not installed: only what the catalog says ----
const outside = P.detailsBody(pack({ tier: "code", provides: { connectors: ["one", "two"], channels: ["channels/pancake.py"] } }));
check("not installed: runs code, its connections and its channel come from the catalog",
  outside.indexOf(VI["store.details.right.code"]) >= 0 && outside.indexOf("one, two") >= 0 && outside.indexOf(" pancake<") >= 0
  && outside.indexOf(VI["store.details.right.customers"]) >= 0, outside);
check("not installed: no tools part, no guess, and where the full list appears",
  outside.indexOf(VI["store.details.tools"]) < 0 && outside.indexOf(VI["store.details.no_tools"]) < 0
  && outside.indexOf(VI["store.details.right.access"]) < 0 && outside.indexOf(VI["store.details.before_install"]) >= 0);

// ---- opening it ----
(async () => {
  const asked = [];
  const wired = [];
  const wire = (root) => wired.push(root);
  await P.openDetails(mine, wire, (u) => { asked.push(u); return Promise.resolve(INFO); });
  check("an installed pack is read from the server", asked.join() === "/packs/details?id=acme.x", asked);
  check("...and drawn, with its buttons wired in the body and the footer", DLG.box.innerHTML.indexOf("x_read") >= 0 && wired.length >= 2);
  await P.openDetails(pack({ installed: true, replaces_installed: "acme.old" }), wire, (u) => { asked.push(u); return Promise.resolve(INFO); });
  check("a pack that takes the place of an old one is asked for under the installed id", asked[1] === "/packs/details?id=acme.old", asked[1]);
  await P.openDetails(STATES["a service of Javis"][0], wire, (u) => { asked.push(u); return Promise.resolve(INFO); });
  check("a service of Javis is asked for as one", asked[2] === "/packs/details?id=acme.x&app=1", asked[2]);
  await P.openDetails(pack({}), wire, (u) => { asked.push(u); return Promise.resolve(INFO); });
  check("a pack that is not installed asks nothing", asked.length === 3 && DLG.box.innerHTML.indexOf(VI["store.details.before_install"]) >= 0);

  let n = 0;
  await P.openDetails(mine, wire, () => { n++; return Promise.resolve(n === 1 ? null : INFO); });
  const failed = DLG.box.innerHTML;
  check("a failed read says so, keeps what is known and offers Retry", failed.indexOf(VI["store.details.failed"]) >= 0
    && failed.indexOf("Mô tả gói") >= 0 && failed.indexOf('data-kho-act="lui"') >= 0 && !!DLG.box.retry.onclick);
  await DLG.box.retry.onclick();
  check("Retry reads again", n === 2 && DLG.box.innerHTML.indexOf("x_read") >= 0);

  await P.openDetails(mine, wire, () => Promise.resolve({ ok: true, installed: false }));
  check("a card that says installed never reads like one before the install", DLG.box.innerHTML.indexOf(VI["store.details.failed"]) >= 0
    && DLG.box.innerHTML.indexOf(VI["store.details.before_install"]) < 0);

  let answer;
  const slow = P.openDetails(mine, wire, () => new Promise(r => { answer = r; }));
  check("while it reads, the window says so", DLG.box.innerHTML.indexOf(VI["sess.loading"]) >= 0);
  await P.openDetails(pack({ id: "acme.y", name: { vi: "Gói Y" }, description: { vi: "Mô tả Y" } }), wire);
  answer(INFO);
  await slow;
  check("a late answer never lands in another pack's window", DLG.box.innerHTML.indexOf("Mô tả Y") >= 0
    && DLG.box.innerHTML.indexOf("x_read") < 0);

  check("a button in the window closes it first, then does what it does on the card",
    /if \(act === "details"\) return openDetails\(g, wire\);\s+if \(root !== host\) dong\(\);/.test(SRC));

  // ---- loading order, icons, strings, style ----
  const index = read("dashboard", "index.html");
  const at = index.indexOf('"/static/pack-details.js?v=');
  check("pack-details.js loads with the Store, before packs.js", at > index.indexOf('"packs": [')
    && at < index.indexOf('"/static/packs.js?v='));
  const icons = new Set(read("dashboard", "icons.manifest.json").match(/"[a-z0-9-]+"/g).map(x => x.slice(1, -1)));
  const used = (read("dashboard", "pack-details.js").match(/(?:row|line|section)\((?:h, )?(?:code\s*\? )?"([a-z0-9-]+)"/g) || [])
    .map(x => /"([a-z0-9-]+)"/.exec(x)[1]).concat(["history", "undo-2", "refresh-cw", "trash-2", "key-round", "mail"]);
  check("every icon of the window is in the icon set", used.length > 12 && used.every(x => icons.has(x)), used.filter(x => !icons.has(x)));
  const keys = Object.keys(VI).filter(k => k.indexOf("store.details.") === 0).concat(["store.btn.details", "store.btn.update"]);
  check("every new string is in vi and en", keys.length >= 24 && keys.every(k => VI[k] && EN[k]), keys.filter(k => !EN[k]));
  check("no new string runs over 100 characters", keys.every(k => VI[k].length <= 100 && EN[k].length <= 100));
  check("no long dash in the new strings", keys.every(k => !/[\u2013\u2014]/.test(VI[k] + EN[k])));
  check("placeholders match between vi and en", keys.every(k =>
    (VI[k].match(/\{\w+\}/g) || []).join() === (EN[k].match(/\{\w+\}/g) || []).join()));
  const CSS = read("dashboard", "console.css");
  check("the two card buttons share the row, 44px tall, words on one line",
    /\.kho-the \.kho-nut \.kho-btn \{[^}]*flex: 1 1 0[^}]*min-height: 44px[^}]*white-space: nowrap/.test(CSS));
  check("the window reads at 16px and a level row is 48px to tap", /\.pkm-than\.pkd \{[^}]*font-size: 16px/.test(CSS)
    && /\.pkd-level > summary \{[^}]*min-height: 48px/.test(CSS));

  globalThis.Alpine = oldAlpine;
  console.log("");
  if (fails.length) {
    console.log("FAIL - test_store_pack_details: " + fails.length + ": " + fails.join("; "));
    process.exit(1);
  }
  console.log("OK - test_store_pack_details");
})();
