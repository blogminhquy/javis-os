/* 2026-12-27: the pages the server opens for a member (Chatbot, Partners, Tasks) are known one answer after the menu
   is drawn. What that late answer has to put right, run with console.js's own code:

       node tests/js/test_member_menu_late.js

   - the group that was open last unfolds once it has its items (boot fell back to the only group with one), never over
     a group the person opened meanwhile or a page they are on;
   - a link to one of these pages (#p=tasks, #task=...) says "loading" and then opens the page; a page that stays the
     owner's still says so;
   - a right given or taken while its page is open redraws the page. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const src = fs.readFileSync(path.resolve(__dirname, "../../dashboard/console.js"), "utf8");
const cut = (from, to) => { const a = src.indexOf(from), b = src.indexOf(to, a); assert.ok(a >= 0 && b > a, from); return src.slice(a, b); };

let failed = 0;
async function check(name, fn) {
  try { await fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

// opened: the group boot opened; saved: the group open last; fell: boot fell back; has: the pages the server opens
function page({ active = "chat", opened = "he_thong", saved = "viec", fell = true, refused = "" }) {
  let extra = [];
  const el = { innerHTML: "", querySelector: () => null }, went = [], drawn = [], pages = [];
  const nav = { active, opened, i18nTick: 0, go(id) { went.push(id); this.active = id; } };
  const answers = {};
  const ctx = { console, OWNER_ONLY_PAGE: "owner-only", esc: String, ic: () => "", body: () => el,
    Alpine: { store: () => nav }, renderPage: (id) => pages.push(id), railOpenSaved: () => saved, _railTick() {},
    pageOpen: (id) => id === "chat" || id === "account" || extra.includes(id),
    railGroupIds: () => [{ id: "viec", ids: ["workspace", "tasks"].filter((x) => extra.includes(x)) }, { id: "he_thong", ids: ["account"] }],
    fetch: async (url) => ({ ok: true, json: async () => (url.includes("background") ? { shown: answers.tasks }
      : url.includes("agents") ? { agents: answers.workspace ? [1] : [] } : { accounts: [] }) }) };
  ctx.window = { t: (k) => k, JavisAccount: { ready: Promise.resolve({ member: true }) }, JavisRailLayout: { setMemberExtra: (x) => { extra = x; } },
    JavisMemberBackground: { refresh: () => drawn.push(1) } };
  vm.createContext(ctx);
  vm.runInContext(cut("  const _memberHas = {};", "  // Its rights can change while it is signed in") + cut("  function renderOwnerOnly(el) {", "  function khoiPhucTrang()")
    + `\n_railFell = ${JSON.stringify(fell ? opened : "")}; _refusedPage = ${JSON.stringify(refused)};`
    + "\nthis.load = loadMemberPages; this.refusedLine = renderOwnerOnly;", ctx);
  return { nav, el, went, drawn, pages, refusedLine: () => ctx.refusedLine(el), load: (has) => { Object.assign(answers, has); return ctx.load(); } };
}

(async () => {
  await check("the group open last unfolds once Tasks is in it", async () => {
    const p = page({});
    await p.load({ tasks: true });
    assert.equal(p.nav.opened, "viec");
  });
  await check("... also when the right comes later", async () => {
    const p = page({});
    await p.load({});
    assert.equal(p.nav.opened, "he_thong", "nothing in it yet");
    await p.load({ tasks: true });
    assert.equal(p.nav.opened, "viec");
  });
  await check("... not over a group the person opened or folded, nor away from the page they are on", async () => {
    for (const how of [{ fell: false }, { opened: "", fell: false }, { active: "account" }, { saved: "" }]) {
      const p = page(how), was = p.nav.opened;
      await p.load({ tasks: true });
      assert.equal(p.nav.opened, was, JSON.stringify(how));
    }
  });
  await check("a link to Tasks waits for the answer, then opens the page", async () => {
    const p = page({ active: "owner-only", refused: "tasks" });
    p.refusedLine();
    assert.ok(p.el.innerHTML.includes("common.loading") && !p.el.innerHTML.includes("rail.owner_only"));
    await p.load({ tasks: true });
    assert.deepEqual(p.went, ["tasks"]);
  });
  await check("a page that stays the owner's says so once the answer is in", async () => {
    for (const refused of ["tasks", "settings"]) {
      const p = page({ active: "owner-only", refused });
      p.refusedLine();
      await p.load({ workspace: true });
      assert.deepEqual(p.went, []);
      assert.ok(p.el.innerHTML.includes("rail.owner_only"), refused);
    }
  });
  await check("a right taken or given back while Tasks is open redraws it, an unchanged one does not", async () => {
    const p = page({});
    await p.load({ tasks: true });
    p.nav.active = "tasks";
    await p.load({ tasks: true });
    assert.equal(p.drawn.length, 0);
    await p.load({ tasks: false });
    assert.equal(p.drawn.length, 1);
    await p.load({ tasks: true });
    assert.deepEqual([p.drawn.length, p.pages], [1, ["tasks"]], "given back: drawn from the start");
  });
  await check("the owner-only line is not drawn again under a finger on its button", async () => {
    const p = page({ active: "owner-only", refused: "settings" });
    await p.load({});
    p.el.innerHTML = "as it was";
    await p.load({});
    assert.equal(p.el.innerHTML, "as it was");
  });
  await check("boot remembers the group it fell back to", () => {
    assert.ok(src.includes("if (nav.opened !== was) _railFell = nav.opened;"));
  });
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL OK");
})();
