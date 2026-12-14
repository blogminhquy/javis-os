// The Apps page draws the accounts of a service as rows, one template for any count (2026-12-14).
// Before this a service with forty accounts was a cloud of forty chips with no order, no search down to an
// account and no way to act on several at once. Runs dashboard/connect-accounts.js in a vm: the rows live in that
// file, which loads with the Apps page (lazy group "packs") and not when the app opens.
//
//     node tests/js/test_connect_account_rows.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..", "..");
const SRC = fs.readFileSync(path.join(ROOT, "dashboard", "console.js"), "utf8");
const ACC = fs.readFileSync(path.join(ROOT, "dashboard", "connect-accounts.js"), "utf8");
const HTML = fs.readFileSync(path.join(ROOT, "dashboard", "index.html"), "utf8");
const CSS = fs.readFileSync(path.join(ROOT, "dashboard", "console.css"), "utf8");
const VI = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const EN = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  " + JSON.stringify(extra)));
  if (!cond) fails++;
}
function grab(sig, end) {
  const start = SRC.indexOf(sig);
  if (start < 0) return "";
  const stop = end || "\n  }\n";
  return SRC.slice(start, SRC.indexOf(stop, start) + stop.length);
}
// The real permission table of console.js, which the rows borrow through the kit.
const PERM_META = vm.runInNewContext("(function () { const esc = (s) => s; const window = { t: (k) => k };\n"
  + grab("  const PERM_META = {", "\n  };\n") + "\nreturn PERM_META; })()");
check("the permission table is found in console.js", !!(PERM_META && PERM_META.full && PERM_META.safe && PERM_META.readonly));

const used = [];
const posted = [];
const modal = { nodes: {}, querySelector(sel) { return (this.nodes[sel] = this.nodes[sel] || { textContent: "", remove() {} }); } };
const win = {
  t: (k, o) => { used.push(k); return k + (o ? ":" + Object.keys(o).map(x => o[x]).join(",") : ""); },
  ic: (n) => "<i " + n + ">",
  JavisConsoleKit: {
    esc: (s) => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"),
    infoBtn: () => "<button info>",
    infoBody: (h) => "<div info>" + h + "</div>",
    WARN_ICON: "<i warn>",
    X_ICON: "<i x>", PERM_META: PERM_META, iconInner: () => "<i logo>", safeHref: (u) => u,
    connModal: (html) => { modal.html = html; return modal; }, mHead: (h) => "<h>" + h + "</h>", closeConnModal: () => { modal.closed = true; },
    postJson: async (url, body) => { posted.push([url, body]); return { ok: !/busy/.test(body.id) }; },
  },
};
vm.runInNewContext(ACC, { window: win, document: { activeElement: null } });
const A = win.JavisConnAccounts;
check("connect-accounts.js loads alone and exports the rows", !!(A && A.card && A.wire && A.cards && A.title && A.fold));
const ctx = { accFold: A.fold, accState: A.state, accSort: A.sort, accPlan: A.plan, accRow: A.row, connectorCard: A.card };

const acc = (id, label, more) => Object.assign({ id: id, label: label, enabled: true, perm: "full", connector_id: "shop" }, more || {});
const con = { id: "shop", name: "Shop API", description: "Orders and stock" };

// ── accent-free search key ──
check("search key drops Vietnamese accents and the letter d with a stroke",
  ctx.accFold("Bếp Mộc Đà Nẵng") === "bep moc da nang", ctx.accFold("Bếp Mộc Đà Nẵng"));

// ── health of one account ──
const st = (c, rec, loaded) => ctx.accState(c, rec, loaded === undefined ? true : loaded);
const a = acc("a", "A");
check("before the first health answer an enabled account keeps the plain green dot", st(a, undefined, false).dot === "on");
check("no record after the answer: amber, not an error", st(a, undefined).dot === "hunk" && !st(a, undefined).bad);
check("a working account is green and needs nothing", st(a, { ok: true }).dot === "hok" && !st(a, { ok: true }).bad);
check("a first start is amber and is not counted as needing a fix",
  st(a, { ok: false, kind: "starting" }).dot === "hunk" && !st(a, { ok: false, kind: "starting" }).bad
  && !st(a, { ok: false, kind: "starting" }).fix);
check("an expired sign-in is red, needs a fix and can be fixed in one tap",
  st(a, { ok: false, kind: "auth" }).dot === "herr" && st(a, { ok: false, kind: "auth" }).fix && st(a, { ok: false, kind: "auth" }).bad);
check("a sign-in about to expire still works but is offered the fix",
  st(a, { ok: true, expires_soon: true }).dot === "hok" && st(a, { ok: true, expires_soon: true }).fix
  && st(a, { ok: true, expires_soon: true }).soon);
check("any other failure is red and counted, with no one-tap fix",
  st(a, { ok: false, kind: "net" }).bad && !st(a, { ok: false, kind: "net" }).fix);
check("a paused account shows the paused dot and is not counted",
  st(acc("p", "P", { enabled: false }), { ok: false, kind: "net" }).dot === "off" && !st(acc("p", "P", { enabled: false }), { ok: false, kind: "net" }).bad);
const own = acc("o", "Own link", { connector_id: "custom", url: "https://x.example/mcp", enabled: false });
check("a paused link the owner added that answers 401 still gets Sign in",
  st(own, { ok: false, kind: "auth" }).fix && st(own, { ok: false, kind: "auth" }).own);

// ── order ──
const mixed = [acc("1", "Shop 10"), acc("2", "Shop 2"), acc("3", "Zeta", { is_default: true }),
  acc("4", "Alpha", { enabled: false }), acc("5", "Mango")];
const health = { 5: { ok: false, kind: "auth" } };
const order = ctx.accSort(mixed, health, true).map(x => x.c.label);
check("order: to fix first, then the default, then by name with numbers in number order, paused last",
  order.join("|") === "Mango|Zeta|Shop 2|Shop 10|Alpha", order);

// ── which rows a card shows ──
const many = Array.from({ length: 12 }, (_, i) => acc("m" + i, i < 3 ? "Bếp Mộc " + i : "Store " + i));
let plan = ctx.accPlan(con, many, { health: {}, loaded: true, open: {}, q: "" });
check("twelve accounts: five rows and a show-all toggle", plan.rows.length === 5 && plan.fold && !plan.open, plan.rows.length);
plan = ctx.accPlan(con, many, { health: {}, loaded: true, open: { shop: true }, q: "" });
check("opened: every row, still with the toggle to fold back", plan.rows.length === 12 && plan.fold && plan.open);
check("five accounts or fewer never fold", !ctx.accPlan(con, many.slice(0, 5), { health: {}, loaded: true, open: {}, q: "" }).fold);
const sick = {};
many.slice(0, 7).forEach(c => { sick[c.id] = { ok: false, kind: "auth" }; });
plan = ctx.accPlan(con, many, { health: sick, loaded: true, open: {}, q: "" });
check("accounts that need a fix are never folded away", plan.rows.length === 7 && plan.rows.every(x => x.st.bad), plan.rows.length);
plan = ctx.accPlan(con, many, { health: {}, loaded: true, open: {}, q: "bep moc" });
check("a query lists the matching accounts, typed without accents, and folds nothing",
  plan.rows.length === 3 && !plan.fold && plan.rows.every(x => /Bếp Mộc/.test(x.c.label)), plan.rows.length);
plan = ctx.accPlan(con, many, { health: {}, loaded: true, open: {}, q: "shop api" });
check("a query that names the service leaves its card as it is", plan.rows.length === 5 && plan.fold);
check("a query that matches nothing hides the card",
  ctx.accPlan(con, many, { health: {}, loaded: true, open: {}, q: "zzz" }) === null
  && ctx.connectorCard(con, many, { health: {}, loaded: true, open: {}, picked: {}, q: "zzz" }) === "");

// ── the card ──
const view = (more) => Object.assign({ health: {}, loaded: true, open: {}, picked: {}, q: "" }, more || {});
const one = ctx.connectorCard(con, [acc("s", "Solo", { is_default: true })], view());
check("one account: no tick box, no default mark, the permission still written",
  !/type="checkbox"/.test(one) && !one.includes("acc-star") && one.includes('class="acc-perm full"'), one);
const two = ctx.connectorCard(con, [acc("x", "X"), acc("y", "Y")], view());
check("two accounts: a tick box on each row, no select-mode button to press first",
  (two.match(/type="checkbox"/g) || []).length === 2 && !two.includes("acc-bulk"));
check("no bulk bar and no toggle means no foot at all", !two.includes("acc-foot"));
const big = ctx.connectorCard(con, many, view());
check("a long card has the show-all toggle with the full count",
  big.includes("data-acc-toggle") && big.includes("cs.cn_show_all:12") && (big.match(/class="acc-row[ "]/g) || []).length === 5);
check("the foot does not stick while the card is folded and nothing is ticked", !big.includes("acc-foot stick"));
const ticked = ctx.connectorCard(con, many, view({ picked: { m0: true, m1: true } }));
check("ticking rows brings the bar: count, select all, permission, pause, delete last and in the danger style",
  ticked.includes("cs.cn_bulk_n:2") && ticked.includes('data-bulk="all"') && ticked.includes("cs.cn_bulk_all:12")
  && ticked.indexOf('data-bulk="perm"') < ticked.indexOf('data-bulk="pause"')
  && ticked.indexOf('data-bulk="pause"') < ticked.indexOf('class="mp-btn danger" data-bulk="del"'), ticked.slice(-900));
check("the foot sticks once rows are ticked", ticked.includes("acc-foot stick"));
check("every ticked account paused: the bar offers Resume",
  ctx.connectorCard(con, [acc("x", "X", { enabled: false }), acc("y", "Y")], view({ picked: { x: true } })).includes("cs.cn_menu_resume"));
check("the description sits behind (i), the head shows the count line",
  big.includes("<div info>Orders and stock") && big.includes('class="acc-sum"') && big.includes("cs.cn_acc_count:12"));
const sum = ctx.connectorCard(con, [acc("x", "X"), acc("y", "Y", { enabled: false }), acc("z", "Z")],
  view({ health: { x: { ok: false, kind: "auth" } } }));
check("the count line says how many need a fix and how many are paused",
  sum.includes("cs.cn_sum_fix:1") && sum.includes("cs.cn_sum_off:1"));

// ── one row ──
const row = (c, rec) => ctx.accRow({ c: c, rec: rec, st: ctx.accState(c, rec, true) }, false, false, true);
check("each permission level carries its own class, an unknown one reads as full access",
  row(acc("r", "R", { perm: "readonly" })).includes('class="acc-perm readonly"')
  && row(acc("r", "R", { perm: "safe" })).includes('class="acc-perm safe"')
  && row(acc("r", "R", { perm: "weird" })).includes('class="acc-perm full"'));
const broken = row(acc("b", "B"), { ok: false, kind: "auth" });
check("an expired sign-in puts Reconnect on the row itself", broken.includes('data-fix="b"') && broken.includes("cs.cn_reconnect"));
check("the owner's own link gets Sign in there", row(own, { ok: false, kind: "auth" }).includes("cs.cn_sign_in"));
check("a paused row says so", row(acc("p", "P", { enabled: false })).includes("cs.cn_h_off") && row(acc("p", "P", { enabled: false })).includes("acc-row off"));
check("the menu button is a real button with a name for screen readers",
  /<button type="button" class="acc-more" data-conn="b"[^>]*aria-label="cs\.cn_acc_menu:B"/.test(broken));
const evil = row(acc('"><img src=x onerror=1>', '<img src=x onerror=alert(1)>'));
check("an account name or id cannot inject markup", !evil.includes("<img") && evil.includes("&lt;img"), evil.slice(0, 200));

// ── the wired list: one handler on the list, the page's own actions passed in ──
function fakeList() {
  return { innerHTML: "", contains: () => true, querySelector: () => null, querySelectorAll: () => [] };
}
const hit = (data) => ({ target: { closest: () => ({ dataset: data, closest: () => ({ dataset: { con: "shop" } }) }) } });
const calls = [];
const accs = [acc("g1", "G1"), acc("g2", "G2", { enabled: false }), acc("g3", "G3")];
const ownAcc = acc("o1", "Own", { connector_id: "custom", url: "https://x.example/mcp" });
const pageView = { open: {}, picked: {}, health: { g1: { ok: false, kind: "auth" }, o1: { ok: false, kind: "auth" } }, loaded: true, q: "" };
const list = fakeList();
const wired = A.wire(list, {
  el: "EL", view: pageView, conns: accs.concat([ownAcc]), groups: { shop: accs, custom: [ownAcc] },
  byId: { shop: con, custom: { id: "custom", name: "Custom" } }, conOf: (cid) => (cid === "shop" ? con : { id: cid, name: cid }), ctx: "CTX",
  add: function () { calls.push(["add", arguments.length, arguments[1], arguments[3]]); },
  menu: function () { calls.push(["menu", arguments[1].id, arguments[3]]); },
  signIn: function () { calls.push(["signIn", arguments[1].id]); },
  reconnect: function () { calls.push(["reconnect", arguments.length, arguments[1].id, arguments[2]]); },
  perm: function () { calls.push(["perm", arguments[1].map(c => c.id).join(), arguments[2]]); },
  reload: () => { calls.push(["reload"]); },
});
check("wire returns the redraw and the health callback", typeof wired.draw === "function" && typeof wired.onHealth === "function");
check("draw paints the cards and counts them", (wired.draw(), list.innerHTML.includes('data-con="shop"') && list.innerHTML.includes('data-con="custom"')));
(async () => {
  await list.onclick(hit({ fix: "g1" }));
  check("Reconnect on a row is the one-tap sign-in: the account and its service, no page context",
    JSON.stringify(calls.pop()) === JSON.stringify(["reconnect", 3, "g1", con]), calls);
  await list.onclick(hit({ fix: "o1" }));
  check("a link the owner added goes to its own sign-in", JSON.stringify(calls.pop()) === JSON.stringify(["signIn", "o1"]));
  await list.onclick(hit({ conn: "g3" }));
  check("the row menu gets the page context", JSON.stringify(calls.pop()) === JSON.stringify(["menu", "g3", "CTX"]));
  await list.onclick(hit({ addacc: "shop" }));
  check("Add account opens the add flow of that service", JSON.stringify(calls.pop()) === JSON.stringify(["add", 4, con, "CTX"]));
  list.onchange({ target: { closest: () => ({ checked: true, dataset: { ck: "g1" } }) } });
  list.onchange({ target: { closest: () => ({ checked: true, dataset: { ck: "g2" } }) } });
  check("a tick is kept in the view and the bar appears", pageView.picked.g1 && pageView.picked.g2 && list.innerHTML.includes("acc-bulk"));
  await list.onclick(hit({ bulk: "perm" }));
  check("the bulk permission button hands the ticked accounts to the permission box",
    JSON.stringify(calls.pop()) === JSON.stringify(["perm", "g1,g2", con]));
  await list.onclick(hit({ bulk: "pause" }));
  check("bulk pause toggles only the accounts that are on, clears the ticks and reloads the page",
    posted.length === 1 && posted[0][0] === "/connect/toggle" && posted[0][1].id === "g1"
    && !pageView.picked.g1 && !pageView.picked.g2 && JSON.stringify(calls.pop()) === JSON.stringify(["reload"]), posted);
  await list.onclick(hit({ bulk: "all" }));
  check("select all ticks every account of the card", ["g1", "g2", "g3"].every(id => pageView.picked[id]));
  await list.onclick(hit({ bulk: "clear" }));
  check("the X of the bar unticks them", !Object.keys(pageView.picked).length);

  // Bulk delete: asks first, then the 30-day trash for each, and names what could not go.
  posted.length = 0;
  pageView.picked = { g1: true, busy9: true };
  A.openBulkDelete([acc("g1", "G1"), acc("busy9", "Busy")], pageView, () => calls.push(["reload"]));
  check("the bulk delete asks first, with a keep button and a delete button",
    modal.html.includes("cs.cn_bulk_keep") && modal.html.includes("cs.cn_bulk_del_go") && posted.length === 0);
  await modal.nodes["#bdGo"].onclick();
  check("deleting several accounts uses the 30-day trash, never the permanent delete",
    posted.length === 2 && posted.every(p => p[0] === "/connect/delete" && p[1].hard === false && p[1].purge_audit === false), posted);
  check("an account that could not be deleted is named, keeps its tick, and the page still reloads",
    !pageView.picked.g1 && pageView.picked.busy9 && /cs\.cn_bulk_del_failed:1 Busy/.test(modal.nodes["#bdNote"].innerHTML)
    && JSON.stringify(calls.pop()) === JSON.stringify(["reload"]), modal.nodes["#bdNote"]);
  finish();
})();

function finish() {
// ── where the code lives, styles, strings ──
check("connect-accounts.js loads with the Apps page, not when the app opens",
  /"packs": \[[^\]]*"\/static\/connect-accounts\.js\?v=\d+"/.test(HTML) && !/<script (?:defer )?src="\/static\/connect-accounts\.js/.test(HTML)
  && /mcp: \["packs"\]/.test(SRC));
check("a redraw from outside the page waits for the file too",
  /async function renderConnect\(el\) \{[\s\S]{0,700}if \(!window\.JavisConnAccounts && window\.JavisNapCham\) await window\.JavisNapCham\.cho\("packs"\);/.test(SRC));
check("console.js lends its actions to the rows and keeps none of their code",
  SRC.includes("add: openAddFlow, menu: openAccountMenu, signIn: signInOwn, reconnect: reconnectAccount, perm: openPermPicker,")
  && !SRC.includes("function accRow(") && !SRC.includes("function connectorCard("));
check("the rows are wired once on the list, so a redraw keeps them working",
  ACC.includes("connList.onclick = ") && ACC.includes("connList.onchange = ")
  && ACC.includes('closest("[data-addacc],[data-conn],[data-fix],[data-acc-toggle],[data-bulk]")'));
check("a search counts the cards left after the redraw", ACC.includes('connList.querySelectorAll(".conn-card").length'));
check("ticks do not outlive the query they were made under", /A\.fold\(q\) !== A\.fold\(view\.q\)\) view\.picked = \{\}/.test(SRC));
check("full access for several accounts still goes through the risk box",
  /function openPermPicker\([\s\S]{0,1200}if \(p === "full"\) return openFullAck\(el, list, con\)/.test(SRC));
const phone = CSS.slice(CSS.indexOf(".acc-add { width: 44px"));
check("rows: reading text at 15px or more, name at 16px",
  /\.acc-name \{[^}]*font-size: 16px/.test(CSS) && /\.acc-sub \{[^}]*font-size: 15px/.test(CSS) && /\.acc-perm \{[^}]*font-size: 15px/.test(CSS));
check("permission colours follow the warning levels", /\.acc-perm \{[^}]*var\(--red\)/.test(CSS)
  && /\.acc-perm\.safe \{[^}]*var\(--warn-ink\)/.test(CSS) && /\.acc-perm\.readonly \{[^}]*var\(--link-ink\)/.test(CSS));
check("phone: 44px touch targets and the permission under the name",
  /\.acc-more \{ width: 44px; height: 44px; \}/.test(phone) && /\.acc-perm-col, \.acc-wide \{ display: none; \}/.test(phone)
  && /\.acc-bulk \.mp-btn \{[^}]*min-height: 44px/.test(phone));
const keys = Array.from(new Set(used.filter(k => k.startsWith("cs.cn_") || k.startsWith("common.") || k.startsWith("app."))))
  .concat(["cs.cn_st_expired", "cs.cn_st_expiring", "cs.cn_st_failed", "cs.cn_bulk_del_head", "cs.cn_bulk_del_note",
    "cs.cn_bulk_keep", "cs.cn_bulk_del_go", "cs.cn_bulk_del_failed", "cs.cn_bulk_more", "cs.cn_bulk_perm"]);
const missing = keys.filter(k => !VI[k] || !EN[k]);
check("every string the rows use exists in vi and en", missing.length === 0, missing);
check("no em or en dash in the new strings", !/[\u2013\u2014]/.test(keys.map(k => VI[k] + EN[k]).join("") + ACC));

if (fails) { console.log("\nFAIL - test_connect_account_rows: " + fails); process.exit(1); }
console.log("\nOK - test_connect_account_rows");
}
