/* The rail (left menu) after the 2026-12-13 regroup.

       node tests/js/test_rail_groups_daily_first.js

   Owner decisions pinned here: the daily pages sit in one "Work" group at the top, share links live under Brain,
   Webhooks under Connections, System stays at the foot. 2026-12-14 (owner): one group is open at a time, opening one
   folds the others, and the open group is remembered. Runs the real store code against a fake localStorage. */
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
check("Work holds the daily pages and Sharing (2026-12-21)", byId.viec.ids.join() === "tasks,workspace,teams,conversations,share");
check("Brain holds the neural network, files and learning", byId.bo_nao.ids.join() === "home,files,learn");
check("Connections holds Webhooks", byId.ket_noi.ids.includes("webhooks") && !byId.viec.ids.includes("webhooks"));
check("System is the only group at the foot", groups.filter(g => g.foot).map(g => g.id).join() === "he_thong");
check("System includes machine resources after models", byId.he_thong.ids.join() === "models,resources,settings,account");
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

// 2026-12-14 (owner): one group open at a time. Opening a group folds the others (the day before, each group folded
// on its own and Work and Brain both started open).
let ls = fakeStorage();
let s = makeStore(ls, G);
check("first visit: Work is open, the rest folded", openIds(s) === "viec");
check("nothing is saved until a group is opened or folded", !("javis_rail_open_one" in ls.dump()));

s.toggleGroup("L:bo_nao");
check("opening Brain folds Work", openIds(s) === "bo_nao");
s.toggleGroup("L:he_thong");
check("opening System folds Brain: the foot group follows the same rule", openIds(s) === "he_thong");
check("the open group is saved", ls.dump().javis_rail_open_one === "he_thong");

s = makeStore(ls, G);
check("the open group survives a reload", openIds(s) === "he_thong");

s.toggleGroup("L:he_thong");
check("a tap on the open group folds it, leaving every group folded", openIds(s) === "");
check("all folded is saved too", ls.dump().javis_rail_open_one === "");
s = makeStore(ls, G);
check("all folded survives a reload", openIds(s) === "");

s.openGroup = "L:ket_noi";
check("opening a page reveals its group", openIds(s) === "ket_noi");
check("the revealed group is remembered", ls.dump().javis_rail_open_one === "ket_noi");
s.openGroup = "L:bo_nao";
check("revealing another group folds the first", openIds(s) === "bo_nao");

s.toggleGroup("L:nang_luc", true);
check("a forced open (voice command) opens the group and folds the others", openIds(s) === "nang_luc");
s.toggleGroup("L:nang_luc", true);
check("forcing open twice keeps it open", openIds(s) === "nang_luc");
s.toggleGroup("L:viec", false);
check("forcing a folded group shut leaves the open one alone", openIds(s) === "nang_luc");
s.toggleGroup("L:nowhere");
check("an unknown group is ignored", openIds(s) === "nang_luc");

s = makeStore(fakeStorage({ javis_rail_open_one: "gone_group" }), G);
check("a saved group that no longer exists folds everything instead of breaking", openIds(s) === "");
s = makeStore(fakeStorage({ javis_rail_open: '{"bo_nao":true,"he_thong":true}' }), G);
check("the value of the old model is ignored: back to the default", openIds(s) === "viec");
s = makeStore({ getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } }, G);
check("blocked storage starts on the default", openIds(s) === "viec");
s.toggleGroup("L:nang_luc");
check("blocked storage still opens and folds for this visit", openIds(s) === "nang_luc");

// The page restored at start-up shows its group; Chat has no group and keeps the one open last.
const boot = SRC.slice(SRC.indexOf("function khoiPhucTrang()"), SRC.indexOf("function navigateTo(id)"));
check("start-up reveals the landing page's group and has no fallback group for Chat",
  /const landGroup = groupLabelOf\(id\); if \(landGroup\) store\.openGroup = landGroup;/.test(boot) && !/groupLabelOf\("home"\)/.test(boot));

// ---- System stays on screen when the menu is longer than the window ---------------------------------------------
const sticky = CSS.match(/@media \(min-width: 861px\) \{\s*\.rail-group\.foot \{([^}]*)\}/);
check("on a computer the foot group sticks to the bottom of the list", !!sticky && /position: sticky/.test(sticky[1]) && /bottom:/.test(sticky[1]));
check("the stuck group has a solid background, so the list does not show through", !!sticky && /background:[^;]*var\(--bg\)/.test(sticky[1]));
check("the template asks the store whether a group is open", !/openGroup ===/.test(R("dashboard/index.html")) && !/openGroup ===/.test(SRC));

if (fails.length) { console.log("\nFAILED: " + fails.length); process.exit(1); }
console.log("\nALL PASS");
