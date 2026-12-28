// The brain picker drawn by Javis, in the owner's order (0.431.0, dashboard/brain-picker.js).
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const BP = require("../../dashboard/brain-picker.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); process.exitCode = 1; }
}
check("moving a brain up or down keeps every other brain", () => {
  assert.deepEqual(BP.moveItem(["a", "b", "c", "d"], 3, 1), ["a", "d", "b", "c"]);
  assert.deepEqual(BP.moveItem(["a", "b", "c"], 0, 2), ["b", "c", "a"]);
  assert.deepEqual(BP.moveItem(["a", "b", "c"], 1, -5), ["b", "a", "c"]);   // clamped to the top
  assert.deepEqual(BP.moveItem(["a", "b"], 5, 0), ["a", "b"]);              // bad index: unchanged
});
check("the saved order is the list of folder names, no duplicates", () => {
  const order = BP.orderFromOptions([{ brainName: "OPC" }, { brainName: "Brain Default" }, { brainName: "" }, { brainName: "OPC" }]);
  assert.deepEqual(order, ["OPC", "Brain Default"]);
});
check("the native select stays the source of truth", () => {
  const src = read("brain-picker.js");
  assert.ok(src.includes('document.getElementById("graphSource")'));
  assert.ok(src.includes('sel.dispatchEvent(new Event("change", { bubbles: true }))'), "picking fires the select's change");
  assert.ok(src.includes('fetch("/brains/order"'), "the order is saved on the server, for every device");
});
check("brains-ui keeps the server's order, Brain Default included", () => {
  const src = read("brains-ui.js");
  assert.ok(src.includes("const opt = b.is_default && defOpt ? defOpt : document.createElement(\"option\");"));
  assert.ok(src.includes("opt.dataset.notes"));
});
check("brain-picker.js loads after brains-ui.js", () => {
  const html = read("index.html");
  const at = html.indexOf("/static/brain-picker.js?v=");
  assert.ok(at > html.indexOf("/static/brains-ui.js?v=") && at > html.indexOf("/static/app.js?v="));
});
check("every other brain has a star that makes it the default; the default shows a filled star", () => {
  const src = read("brain-picker.js");
  assert.ok(src.includes('actBtn("default", "star", t("bpick.make_default"'), "a star button on non-default rows");
  assert.ok(src.includes('icon("star", { cls: "ic-fill" })'), "a filled star mark on the default row");
  assert.ok(src.includes("root.JavisBrains.setDefault(edit.value)"), "the form calls brains-ui's setDefault");
  assert.ok(src.includes(': t("bpick.delete", null, "Delete"), isDefault || hasKids);'), "the default row's delete stays disabled");
});
check("the delete form says what a delete would stop", () => {
  const src = read("brain-picker.js");
  assert.ok(src.includes('fetch("/brains/ties?brain=" + encodeURIComponent(mine.value))'));
  assert.ok(src.includes("tiesHtml(edit.ties)"));
});
check("brains-ui exposes setDefault and posts it to the server", () => {
  const src = read("brains-ui.js");
  assert.ok(src.includes('post("/brains/default", { brain: value })'));
  assert.ok(/window\.JavisBrains = \{[^}]*setDefault/.test(src));
});

// Sub brains (F1, 2026-12-16): nested under their main brain.
const B = (brainName, parent, extra) => Object.assign({ brainName, parent: parent || "", group: "" }, extra || {});
check("sub brains sit under their main brain, in the order given", () => {
  const list = [B("Default"), B("Tet", "Shop"), B("Shop"), B("Home"), B("TikTok", "Shop"), B("Notes", "Default")];
  const units = BP.groupBrains(list);
  assert.deepEqual(units.map((u) => u.x.brainName), ["Default", "Shop", "Home"]);
  assert.deepEqual(units[1].kids.map((k) => k.brainName), ["Tet", "TikTok"]);
  assert.deepEqual(units[0].kids.map((k) => k.brainName), ["Notes"]);
  assert.deepEqual(BP.flattenGroups(units).map((x) => x.brainName), ["Default", "Notes", "Shop", "Tet", "TikTok", "Home"]);
});
check("a sub brain whose main is missing, nested or outside stays on the top level", () => {
  const list = [B("A"), B("Lost", "Gone"), B("Sub", "A"), B("Deep", "Sub"), B("", "", { group: "Outside" }), B("Odd", "X"),
    B("X", "", { group: "Outside" })];
  const units = BP.groupBrains(list);
  assert.deepEqual(units.map((u) => u.x.brainName), ["A", "Lost", "Deep", "", "Odd", "X"]);
  assert.deepEqual(units[0].kids.map((k) => k.brainName), ["Sub"]);
  assert.equal(BP.flattenGroups(units).length, list.length, "no brain drops out");
});
check("fifty sub brains collapse into one line until opened", () => {
  const list = [B("Shop")].concat(Array.from({ length: 50 }, (_, i) => B("p" + i, "Shop")));
  const units = BP.groupBrains(list);
  assert.equal(units.length, 1);
  assert.equal(units[0].kids.length, 50);
  const src = read("brain-picker.js");
  assert.ok(src.includes("if (!isOpen) return html;"), "a closed group draws only its toggle line");
  assert.ok(src.includes("if (cur0.parent) openGroups[cur0.parent] = true;"), "only the group holding the brain in use opens");
});
check("a sub brain has no star and a main brain with sub brains cannot be deleted", () => {
  const src = read("brain-picker.js");
  assert.ok(src.includes(': x.parent ? "" : actBtn("default", "star"'));
  assert.ok(src.includes('t("bpick.no_delete_main"'));
});
check("New brain asks main or sub, and sends the main brain's folder", () => {
  const src = read("brain-picker.js");
  assert.ok(src.includes('whereBtn("main"') && src.includes('whereBtn("sub"'));
  assert.ok(src.includes('data-in="parent"'));
  assert.ok(src.includes("root.JavisBrains.create(edit.text, under)"));
  const ui = read("brains-ui.js");
  assert.ok(ui.includes("async function create(name, parent)") && ui.includes("if (parent) fields.parent = parent;"));
  assert.ok(ui.includes('opt.dataset.parent = b.parent || "";'), "the list carries each brain's main brain");
});
check("every new text has a Vietnamese and an English line, without long dashes", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  const keys = ["info_btn", "info_1", "info_2", "info_3", "no_delete_main", "where", "where_main", "where_sub", "parent",
    "in_main", "kids.one", "kids.other", "kid_add", "created_sub"].map((k) => "bpick." + k);
  for (const k of keys) {
    assert.ok(vi[k] && en[k], k);
    assert.ok(!/[\u2013\u2014]/.test(vi[k] + en[k]), k);
  }
  assert.ok(vi["bpick.kids.other"].includes("{n}") && en["bpick.kids.one"] === "{n} sub brain");
});
check("the (i) text opens in the app's popup, not inside the panel", () => {
  const src = read("brain-picker.js");
  assert.ok(src.includes("infoSlot.innerHTML = J.btn(lang);") && src.includes('insertAdjacentHTML("afterend", J.body('));
  assert.ok(src.includes('e.target.closest(".info-pop")) return;'), "Escape in the popup closes only the popup");
});
check("a redraw keeps keyboard focus and waits for a press to end", () => {
  const src = read("brain-picker.js");
  assert.ok(src.includes("var spot = key ? '[data-in=\"' + key + '\"]' : focusSpot(fa);"));
  assert.ok(src.includes("if (open && !reorder) drawSoon();"), "count answers redraw through drawSoon");
  assert.ok(src.includes("if (!drawWanted || pressing) return;"));
});
check("dragging a group is measured by its main brain's row", () => {
  assert.ok(read("brain-picker.js").includes('(r.querySelector(".bp-row") || r).getBoundingClientRect()'));
});
// E2 (2026-12-17): an account that is not the owner sees only its granted brains and changes none of them.
check("an account reads whether it may only read a brain, or the sub brain is its own", () => {
  assert.equal(BP.accessTag({ writable: "0", parent: "" }), "read");
  assert.equal(BP.accessTag({ writable: "0", parent: "Main" }), "read");
  assert.equal(BP.accessTag({ writable: "1", parent: "Main" }), "yours");
  assert.equal(BP.accessTag({ writable: "1", parent: "" }), "");
  assert.equal(BP.accessTag({ writable: "", parent: "Main" }), "", "the owner sees no tag");
  assert.equal(BP.accessTag({ writable: "1", parent: "Main", own: "1" }), "yours", "the account's own Sub Brain");
  assert.equal(BP.accessTag({ writable: "", parent: "Main", own: "1" }), "", "the owner sees no tag, own or not");
});
check("an account gets no create, upload, folder, export, rename, star, delete or reorder", () => {
  const src = read("brain-picker.js");
  assert.ok(src.includes("if (isMember()) return \"\";"), "no row buttons");
  assert.ok(src.includes("footEl.hidden = isMember() ||"), "no New brain, Upload, outside folder");
  assert.ok(src.includes("headBtn.hidden = isMember() ||"), "no Reorder");
  assert.ok(src.includes("isMember() ? \"\" : '<button type=\"button\" class=\"bp-kid-add\""), "no Add a sub brain");
  assert.ok(src.includes("if (o.disabled || (member && o.dataset.custom)) return;"), "no outside folder, no hidden default");
  const ui = read("brains-ui.js");
  assert.ok(ui.includes('fetch((await isMember()) ? "/me/brains" : "/brains")'), "its list is its own route");
  assert.ok(ui.includes("defOpt.hidden = defOpt.disabled = !granted;"), "Brain Default only when granted");
});
// 2026-12-23: brains are closed to each other for coworkers (server/brain_wall.py); the owner opens one here.
check("the rename form carries the switch that opens a brain to the others' coworkers", () => {
  const src = read("brain-picker.js"), ui = read("brains-ui.js");
  assert.ok(src.includes('data-in="\' + what + \'"') && src.includes('box("share", x.shared,') && src.includes("+ shareHtml(x) +"));
  assert.ok(src.includes(".managed; }).length < 2) return \"\";"), "not shown while Javis has one brain");
  assert.ok(src.includes('/^share(-chats)?$/.test(e.target.getAttribute("data-in") || "")) { setShared(e.target); return; }'), "takes effect at once, without Save");
  // #2743: customer chats and bot logs are a switch of their own, there only while the brain is open.
  assert.ok(src.includes('(x.shared ? box("share-chats", x.chats,'));
  assert.ok(src.includes('mine.wantIn === "share-chats" ? "chats" : ""'));
  assert.ok(ui.includes('opt.dataset.sharedChats = b.shared_chats ? "1" : "";'));
  assert.ok(src.includes("var openTag = x.shared && !isMember() ?"), "a brain that is open says so in its row");
  assert.ok(ui.includes('post("/brains/share", { brain: value, on: on ? "1" : "", what: what || "" })'));
  assert.ok(ui.includes('opt.dataset.shared = b.shared ? "1" : "";'));
  assert.ok(/window\.JavisBrains = \{[^}]*share/.test(ui));
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  for (const k of ["share", "share_hint", "share_soft", "share_failed", "shared", "rename_share", "share_chats", "share_chats_hint", "shared_chats"].map((x) => "bpick." + x)) {
    assert.ok(vi[k] && en[k], k);
    assert.ok(!/[\u2013\u2014]/.test(vi[k] + en[k]), k);
  }
});
if (process.exitCode) process.exit(process.exitCode);
