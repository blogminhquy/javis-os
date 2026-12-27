/* C7 (2026-12-20): "My background work", the Tasks page of an account that is not the owner (2026-12-27; a card on its
   Account page before).

       node tests/js/test_member_background.js

   - rows come in the order loops, reminders, jobs; a loop or reminder has a switch, a job does not unless it was
     handed over and waits to be read;
   - a paused item shows as off whatever its stored state, and a finished job cannot be cancelled;
   - the page is in the menu once the server says so, and is the member's own, never the owner's tasks.js;
   - drawn: a level with no item shows the example and the way to the chat, no level and no item says who can grant it,
     a failed read says so;
   - the module is in the lazy group "account" before member-account.js, its routes are in the member list, and every
     screen word is in vi.json and en.json. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const B = require("../../dashboard/member-background.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

const data = {
  tasks: [{ id: "t_1", brain: "/b/Shop", title: "Gom don", status: "running" },
          { id: "t_2", brain: "/b/Shop", title: "Xong", status: "done" }],
  reminders: [{ id: "r_1", brain: "/b/Shop", title: "Uong nuoc", status: "pending", due_human: "08:00 21/12" },
              { id: "r_2", brain: "/b/Shop", title: "Dung", status: "paused", paused_reason: "Paused: level" }],
  loops: [{ id: "doc-tin", brain: "/b/Lan", title: "Doc tin", enabled: true, interval_min: 120 },
          { id: "held", brain: "/b/Lan", title: "Held", enabled: true, interval_min: 60, paused_reason: "Paused: locked" }],
};

check("rows: loops, then reminders, then jobs", () => {
  assert.deepEqual(B.rowsOf(data).map((r) => r.kind + ":" + r.id),
    ["loop:doc-tin", "loop:held", "reminder:r_1", "reminder:r_2", "task:t_1", "task:t_2"]);
});
check("a loop and a reminder have a switch, a job does not", () => {
  const rows = B.rowsOf(data);
  assert.deepEqual(rows.map((r) => r.sw), [true, true, true, true, false, false]);
});
check("a loop's switch follows its own on/off; a hold shows its reason under the name", () => {
  const rows = B.rowsOf(data);
  assert.equal(rows[0].on, true);
  assert.equal(rows[1].on, true);
  assert.equal(rows[1].why, "Paused: locked");
  assert.equal(rows[3].on, false);
  assert.equal(rows[3].why, "Paused: level");
});
check("a job handed over from someone who left has a switch, off, and says so (2026-12-22)", () => {
  const rows = B.rowsOf({ tasks: [{ id: "t_9", brain: "Shop", title: "Gom", status: "blocked", handover: true }] });
  assert.equal(rows[0].sw, true);
  assert.equal(rows[0].on, false);
  assert.equal(rows[0].handover, true);
  assert.ok(read("member-background.js").includes('"mbg.handover"'));
});
check("each kind has its own cancel label", () => {
  const src = read("member-background.js");
  for (const k of ["mbg.cancel_loop", "mbg.cancel_reminder", "mbg.cancel_task"]) assert.ok(src.includes('"' + k + '"'), k);
});
check("a finished job cannot be cancelled, a running one can", () => {
  const rows = B.rowsOf(data);
  assert.equal(B.cancellable(rows[4]), true);
  assert.equal(B.cancellable(rows[5]), false);
  assert.equal(B.cancellable(rows[0]), true);
});
check("the list shows for a level, or for items left over", () => {
  assert.equal(B.show("reminder", 0), true);
  assert.equal(B.show("loop", 0), true);
  assert.equal(B.show("", 0), false);
  assert.equal(B.show("", 2), true);
  assert.deepEqual(B.rowsOf(null), []);
});
check("loaded in the lazy group 'account', before member-account.js", () => {
  const html = read("index.html");
  const a = html.indexOf('"/static/member-background.js'), b = html.indexOf('"/static/member-account.js');
  assert.ok(a > 0 && b > a);
});
check("a Tasks page of its own, in the menu once the server says so", () => {
  const L = require("../../dashboard/rail-layout.js"), src = read("console.js");
  const viec = [{ id: "viec", ids: ["tasks", "workspace", "teams"] }];
  L.setMemberExtra([]);
  assert.equal(L.memberPage("tasks"), false);
  L.setMemberExtra(["tasks"]);
  assert.deepEqual(L.memberGroups(viec), [{ id: "viec", ids: ["tasks"] }]);
  L.setMemberExtra([]);
  assert.ok(src.includes('ask("tasks", "/me/background?menu=1", d => !!d.shown)'));
  assert.ok(src.includes("get: () => [MEMBER_VIEWS[id][isMember() ? 0 : 1]]"), "the owner keeps its own group");
  assert.ok(src.includes('if (MEMBER_VIEWS[id] && isMember()) return window[MEMBER_VIEWS[id][2]]?.render(el);'));
  assert.ok(/tasks: \["account", "nhiemvu", "JavisMemberBackground"\]/.test(src));
  assert.ok(src.indexOf('if (MEMBER_VIEWS[id] && isMember())') < src.indexOf('if (id === "tasks") {'));
  assert.ok(!read("member-account.js").includes("JavisMemberBackground"));
});
check("its routes are in the member list of account-mode.js", () => {
  const src = read("account-mode.js");
  for (const r of ["GET /me/background", "POST /me/background/cancel", "POST /me/background/switch"]) {
    assert.ok(src.includes('"' + r + '"'), r);
  }
});
check("every screen word is in vi.json and en.json", () => {
  const src = read("member-background.js");
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  const keys = new Set([...src.matchAll(/t\("(mbg\.[a-z_.]+)"/g)].map((m) => m[1]).filter((k) => !k.endsWith(".")));
  for (const st of ["triage", "todo", "ready", "running", "review", "blocked", "done", "cancelled"]) keys.add("mbg.st." + st);
  for (const k of ["mbg.cancel_loop", "mbg.cancel_reminder", "mbg.cancel_task", "mbg.none", "mbg.err"]) keys.add(k);
  assert.ok(keys.size > 8);
  for (const k of keys) { assert.ok(vi[k], "vi " + k); assert.ok(en[k], "en " + k); }
});
check("no em dash", () => assert.ok(!read("member-background.js").includes("\u2014")));

// The page drawn by the real file on a stand-in document.
async function drawn(answer) {
  const vm = require("node:vm");
  const vi = JSON.parse(read("i18n/vi.json")), went = [];
  let click = null;
  const host = { innerHTML: "", isConnected: true, contains: () => true, addEventListener: (n, fn) => { if (n === "click") click = fn; } };
  const win = { t: (k, v) => String(vi[k] || k).replace(/\{(\w+)\}/g, (m, x) => (v && x in v ? v[x] : m)), ic: (n) => "<i " + n + ">",
    addEventListener() {}, JavisNav: { go: (id) => went.push(id) } };
  const ctx = { window: win, document: { addEventListener() {}, hidden: false }, console,
    fetch: async () => { if (!answer) throw new Error("offline"); return { ok: true, json: async () => answer }; } };
  vm.runInNewContext(read("member-background.js"), ctx);
  await win.JavisMemberBackground.render({ set innerHTML(x) { this.h = x; }, querySelector: () => host });
  return { html: host.innerHTML, went, press: (data) => click({ target: { closest: () => ({ dataset: data, disabled: false }) } }) };
}
(async () => {
  const vi = JSON.parse(read("i18n/vi.json"));
  const empty = await drawn({ ok: true, level: "reminder", loops: [], reminders: [], tasks: [] });
  check("a level and no item: the example and a button to the chat", () => {
    assert.ok(empty.html.includes(vi["mbg.empty"]) && empty.html.includes(vi["mbg.ask"]));
    empty.press({ bchat: "1" });
    assert.deepEqual(empty.went, ["chat"]);
  });
  const full = await drawn(Object.assign({ ok: true, level: "loop" }, data));
  check("items are listed, with a switch and a cancel button", () => {
    assert.ok(full.html.includes("Doc tin") && full.html.includes('data-bsw="loop:doc-tin"') && full.html.includes('data-bx="task:t_1"'));
    assert.ok(!full.html.includes(vi["mbg.empty"]));
  });
  const taken = await drawn({ ok: true, level: "", loops: [], reminders: [], tasks: [] });
  check("no level and no item: who can grant it, no button to a chat that would refuse", () => {
    assert.ok(taken.html.includes(vi["mbg.none"]) && !taken.html.includes("data-bchat"));
  });
  const off = await drawn(null);
  check("a read that failed says so, not that nothing is allowed", () => {
    assert.ok(off.html.includes(vi["mbg.err"]) && !off.html.includes(vi["mbg.none"]));
  });
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL OK");
})();
