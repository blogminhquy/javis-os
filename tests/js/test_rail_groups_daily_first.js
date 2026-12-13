/* The rail (left menu) after the 2026-12-13 regroup.

       node tests/js/test_rail_groups_daily_first.js

   Owner decisions pinned here: the daily pages sit in one "Work" group at the top, share links live under Brain,
   Webhooks under Connections, System stays at the foot. Work and Brain are open on a first visit, each group folds
   on its own, and a fold made by hand is remembered. Runs the real store code against a fake localStorage. */
const fs = require("fs");
const path = require("path");

const R = (f) => fs.readFileSync(path.join(__dirname, "..", "..", f), "utf8");
const SRC = R("dashboard/console.js");
const CSS = R("dashboard/console.css");
const VI = JSON.parse(R("dashboard/i18n/vi.json"));
const EN = JSON.parse(R("dashboard/i18n/en.json"));

const fails = [];
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails.push(name);
}

// ---- the groups, in order -------------------------------------------------------------------------------------
const block = SRC.slice(SRC.indexOf("const RAIL_GROUPS = ["), SRC.indexOf("const RAIL_OPEN_KEY"));
const groups = [...block.matchAll(/\{ id: "(\w+)",[^\n]*ids: \[([^\]]*)\]([^\n]*)\}/g)]
  .map(m => ({ id: m[1], ids: m[2].split(",").map(s => s.trim().replace(/"/g, "")), foot: /foot: true/.test(m[3]) }));
const byId = Object.fromEntries(groups.map(g => [g.id, g]));

check("five groups, Work first and System last", groups.map(g => g.id).join() === "viec,bo_nao,nang_luc,ket_noi,he_thong");
check("Work holds the daily pages", byId.viec.ids.join() === "tasks,workspace,teams,conversations");
check("Brain holds the neural network, files, learning and share links", byId.bo_nao.ids.join() === "home,files,learn,share");
check("Connections holds Webhooks", byId.ket_noi.ids.includes("webhooks") && !byId.viec.ids.includes("webhooks"));
check("System is the only group at the foot", groups.filter(g => g.foot).map(g => g.id).join() === "he_thong");
check("System keeps models, settings and account", byId.he_thong.ids.join() === "models,settings,account");
const all = groups.flatMap(g => g.ids);
check("no page sits in two groups", new Set(all).size === all.length);
check("the group is called Work in both languages", VI["nav.group.viec"] === "Làm việc" && EN["nav.group.viec"] === "Work");

// ---- the same ids for voice commands and the server ------------------------------------------------------------
const want = groups.map(g => g.id).join();
const ui = (R("dashboard/ui-actions.js").match(/var GROUPS = \[([^\]]*)\]/) || [])[1] || "";
const py = (R("server/ui_targets.py").match(/^GROUPS = \(([^)]*)\)/m) || [])[1] || "";
const flat = (s) => s.replace(/["'\s]/g, "");
check("ui-actions.js lists the same groups in the same order", flat(ui) === want);
check("server/ui_targets.py lists the same groups in the same order", flat(py) === want);

// ---- open and fold, with the real store code -------------------------------------------------------------------
const head = SRC.slice(SRC.indexOf("const RAIL_OPEN_KEY"), SRC.indexOf("const RAIL_BY_ID"));
const a = SRC.indexOf("opened: railOpenSaved()");
const b = SRC.indexOf("collapsed: (() =>", a);
const c = SRC.indexOf("isOpen(label) {", a);
const d = SRC.indexOf("toggleCollapsed() {", c);
check("the store code is where this test expects it", a > 0 && b > a && c > b && d > c);
const makeStore = new Function("localStorage", "RAIL_GROUPS", head + "return {" + SRC.slice(a, b) + SRC.slice(c, d) + "};");

function fakeStorage(init) {
  const m = Object.assign({}, init);
  return { getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); }, dump: () => m };
}
const G = groups.map(g => ({ id: g.id, label: "L:" + g.id }));
const openIds = (s) => G.filter(g => s.isOpen(g.label)).map(g => g.id).join();

let ls = fakeStorage();
let s = makeStore(ls, G);
check("first visit: Work and Brain are open, the rest folded", openIds(s) === "viec,bo_nao");
check("nothing is saved until the owner folds something", !("javis_rail_open" in ls.dump()));

s.toggleGroup("L:bo_nao");
check("folding Brain leaves Work open (groups fold on their own)", openIds(s) === "viec");
s.toggleGroup("L:he_thong");
check("opening System keeps Work open", openIds(s) === "viec,he_thong");
check("only the folds made by hand are saved", ls.dump().javis_rail_open === '{"bo_nao":false,"he_thong":true}');

s = makeStore(ls, G);
check("the folds survive a reload", openIds(s) === "viec,he_thong");

s.openGroup = "L:ket_noi";
check("opening a page reveals its group", s.isOpen("L:ket_noi"));
check("a revealed group is not saved", ls.dump().javis_rail_open === '{"bo_nao":false,"he_thong":true}');
s.openGroup = "L:bo_nao";
check("opening a page never undoes a fold made by hand", !s.isOpen("L:bo_nao"));

s.toggleGroup("L:bo_nao", true);
check("a forced open (voice command) opens the group and is saved", s.isOpen("L:bo_nao") && JSON.parse(ls.dump().javis_rail_open).bo_nao === true);
s.toggleGroup("L:bo_nao", true);
check("forcing open twice keeps it open", s.isOpen("L:bo_nao"));
s.toggleGroup("L:nowhere");
check("an unknown group is ignored", !s.isOpen("L:nowhere"));

s = makeStore(fakeStorage({ javis_rail_open: "{broken" }), G);
check("a damaged saved value falls back to the defaults", openIds(s) === "viec,bo_nao");
s = makeStore({ getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } }, G);
s.toggleGroup("L:nang_luc");
check("blocked storage still folds for this visit", openIds(s) === "viec,bo_nao,nang_luc");

// ---- System stays on screen when the menu is longer than the window ---------------------------------------------
const sticky = CSS.match(/@media \(min-width: 861px\) \{\s*\.rail-group\.foot \{([^}]*)\}/);
check("on a computer the foot group sticks to the bottom of the list", !!sticky && /position: sticky/.test(sticky[1]) && /bottom:/.test(sticky[1]));
check("the stuck group has a solid background, so the list does not show through", !!sticky && /background:[^;]*var\(--bg\)/.test(sticky[1]));
check("the template folds by group, with no single-open state left", !/openGroup ===/.test(R("dashboard/index.html")) && !/openGroup ===/.test(SRC));

if (fails.length) { console.log("\nFAILED: " + fails.length); process.exit(1); }
console.log("\nALL PASS");
