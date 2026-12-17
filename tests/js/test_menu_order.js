/* D7 screen (2026-12-17): an account that is not the owner arranges its own menu.

       node tests/js/test_menu_order.js

   - applyOrder sorts inside each group only; groups keep their order; a page the saved list does not name stays,
     after the ones it names; with no list the menu is the app's order;
   - orderToSave stores nothing when the order is the app's own, so "Back to the default order" clears it;
   - the reorder box takes groups, a locked Chat row and the default-order link, moves rows only inside a group, and
     keeps both drag and 48px up/down arrows; the old one-list use is unchanged;
   - console.js reads the order only for a member, applies it to the rail on load, and the Account page row opens it. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const L = require("../../dashboard/rail-layout.js");
const R = require("../../dashboard/reorder-dialog.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}
const G = [
  { id: "viec", ids: ["tasks", "workspace", "teams", "conversations"] },
  { id: "bo_nao", ids: ["home", "files", "learn", "share"] },
  { id: "he_thong", ids: ["models", "resources", "settings", "account", "ext:team"] },
];

check("no saved order: the app's order", () => {
  assert.equal(L.applyOrder(G, null), G);
  assert.equal(L.applyOrder(G, []), G);
});
check("the saved order sorts inside each group, groups stay where they are", () => {
  const got = L.applyOrder(G, ["workspace", "conversations", "tasks", "teams", "files", "home", "learn", "share"]);
  assert.deepEqual(got.map(g => g.id), ["viec", "bo_nao", "he_thong"]);
  assert.deepEqual(got[0].ids, ["workspace", "conversations", "tasks", "teams"]);
  assert.deepEqual(got[1].ids, ["files", "home", "learn", "share"]);
  assert.deepEqual(got[2].ids, G[2].ids, "a group the list does not name keeps its order");
});
check("an item can never be moved into another group", () => {
  const got = L.applyOrder(G, ["models", "tasks"]);
  assert.ok(got[0].ids.includes("tasks") && !got[0].ids.includes("models"));
  assert.ok(got[2].ids.indexOf("models") === 0);
});
check("a page added later stays in its group, after the named ones", () => {
  const got = L.applyOrder(G, ["teams", "tasks"]);
  assert.deepEqual(got[0].ids, ["teams", "tasks", "workspace", "conversations"]);
});
check("names the list carries that no group has are ignored", () => {
  const got = L.applyOrder(G, ["gone-page", "account", "ext:old"]);
  assert.deepEqual(got[2].ids, ["account", "models", "resources", "settings", "ext:team"]);
});
check("the app's own order saves as nothing", () => {
  assert.deepEqual(L.orderToSave(G, G), []);
  const moved = L.applyOrder(G, ["workspace"]);
  assert.deepEqual(L.orderToSave(moved, G).slice(0, 4), ["workspace", "tasks", "teams", "conversations"]);
});
check("the box flattens its groups in order", () => {
  assert.deepEqual(R.flatIds([{ items: [{ id: "a" }, { id: "b" }] }, { items: [{ id: "c" }] }]), ["a", "b", "c"]);
  assert.deepEqual(R.flatIds([]), []);
});
check("the box: groups, a locked row, the default link, rows moved inside their group", () => {
  const src = read("reorder-dialog.js");
  assert.ok(src.includes("var grouped = Array.isArray(o.groups);"));
  assert.ok(src.includes("work[g].items = moveItem(work[g].items, i, i + d);"), "arrows move inside the group");
  assert.ok(src.includes('dragRow(e, sub || list, function (from, to) { work[g].items = moveItem(work[g].items, from, to); }'), "drag inside the group");
  assert.ok(src.includes('data-ro-reset="1"') && src.includes("work = cloneGroups(o.defaults);"), "Back to the default order");
  assert.ok(src.includes('class="bp-row ro-fixed"') && src.includes('icon("lock")'), "Chat locked first");
  assert.ok(src.includes("'<div class=\"ro-hint\">' + esc(o.hint || t(\"reorder.hint\"))"), "the one-list box is unchanged");
  const css = read("console.css");
  assert.ok(/\.ro-box\.ro-grouped \.bp-arrow \{ width: 48px; height: 48px;/.test(css), "48px arrows");
  assert.ok(/\.ro-box\.ro-grouped \.bp-grip \{ width: 48px; height: 48px;/.test(css), "48px handle");
  assert.ok(/\.ro-save \{ min-height: 48px;/.test(css));
});
check("console.js: only a member's order, applied to the rail on load, opened from the Account page", () => {
  const src = read("console.js");
  assert.ok(/async function loadMenuOrder\(\) \{\s+const who = window\.JavisAccount \? await window\.JavisAccount\.ready : null;\s+if \(!who \|\| !who\.member\) return;/.test(src), "the owner keeps the app's order");
  assert.ok(src.includes("loadMenuOrder();    // D7"), "read at boot");
  assert.ok(src.includes("const out = useOrder && _menuOrder ? L.applyOrder(base, _menuOrder) : base;"), "the rail uses it");
  assert.ok(src.includes('id: "menu-order", onClick: openMenuOrder'), "the Account page row opens the box");
  assert.ok(src.includes("body: JSON.stringify({ menu_order: order.length ? order : null })"), "saved per account, cleared at default");
});
check("every word in both dictionaries", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  ["reorder.save", "reorder.reset", "reorder.locked", "menu_order.title", "menu_order.always_first", "menu_order.saved",
   "menu_order.tip_1", "menu_order.tip_2", "menu_order.tip_3"].forEach(k => {
    assert.ok(vi[k] && en[k], k);
    assert.ok(!/[\u2013\u2014]/.test(vi[k] + en[k]), k);
  });
});
process.exit(failed ? 1 : 0);
