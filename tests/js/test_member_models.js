/* The Models page of an account that is not the owner (2026-12-27, dashboard/member-models.js).

       node tests/js/test_member_models.js

   - what a card and an account row say about themselves; the switch for background work is locked while automatic
     already lands on the card;
   - drawn: the person's order with MAIN, fallbacks and the shared badge; a shared account has its holder's name from
     the plugin, no quota ring and no ⋯ when it stands alone; a card the owner sets shows its model locked; nothing of
     the machine (versions, Disconnect, keys); a person with nothing yet is told what to do;
   - in the menu once a plugin runs AI accounts for staff, in its own lazy group, with its routes in the member list;
   - the owner's page and this one share the rows and sheets of models-panel.js;
   - every word is in vi.json and en.json. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const M = require("../../dashboard/member-models.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");
const VI = JSON.parse(read("i18n/vi.json")), EN = JSON.parse(read("i18n/en.json"));

let failed = 0;
async function check(name, fn) {
  try { await fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}
const NOW = 1800000000;
const acc = (o) => Object.assign({ id: "a", mine: false, state: "ready", until: 0, chat: false, bg: false }, o);
const card = (o) => Object.assign({ id: "anthropic-cli", label: "Claude Code", kind: "cli", model: "", reasoning: "high", default: "",
  follow: true, granted: true, move: true, ready: true, until: 0, accounts: [], signin: true }, o);

// The page drawn by the real files on a stand-in document: its markup, and what it did.
async function drawn(view, plugin) {
  const win = { t: (k, v) => String(VI[k] || k).replace(/\{(\w+)\}/g, (m, x) => (v && x in v ? v[x] : m)), ic: (n) => "<i " + n + ">",
    addEventListener() {}, innerWidth: 390, JavisModelsOrder: { bindDrag() {}, move: (l) => l },
    JavisConsoleKit: { esc: (s) => String(s == null ? "" : s).replace(/</g, "&lt;"), infoBtn: () => "(i)", infoBody: (x) => "[" + x + "]", X_ICON: "x",
                       LOC: () => "vi-VN", toast() {} },
    JavisAiSlot: { staff: async () => plugin || null } };
  const el = () => ({ className: "", innerHTML: "", isConnected: true, dataset: {}, style: {}, classList: { add() {}, remove() {}, toggle() {} },
    querySelectorAll: () => [], querySelector: () => null, appendChild(k) { this.kid = k; }, addEventListener() {}, setAttribute() {} });
  const doc = { createElement: el, addEventListener() {}, body: el(), querySelector: () => null };
  const ctx = { window: win, document: doc, console, setTimeout, clearTimeout, URL, location: { href: "" }, history: {}, t: win.t, ic: win.ic,
    fetch: async () => ({ ok: true, json: async () => view }) };
  vm.createContext(ctx);
  vm.runInContext(read("models-panel.js"), ctx);
  vm.runInContext(read("member-models.js"), ctx);
  const host = el();
  await win.JavisMemberModels.render(host);
  return host.kid.innerHTML;
}
const part = (html, a, b) => { const i = html.indexOf(a); return html.slice(i, b ? html.indexOf(b, i + 1) : undefined); };

(async () => {
  await check("a card says how many accounts run, or that none does", () => {
    assert.deepEqual(M.cardLine(card({ accounts: [acc(), acc({ id: "b" })] }), NOW), { cls: "on", key: "models.acct_ready", and: "models.cs_acct", vars: { n: 2 } });
    assert.equal(M.cardLine(card({ accounts: [acc()] }), NOW).and, "models.cs_acct1");
    assert.equal(M.cardLine(card({ accounts: [acc(), acc({ state: "out" })] }), NOW).key, "models.cs_part_acct");
    assert.equal(M.cardLine(card({ id: "openrouter", accounts: [acc()] }), NOW).and, "mmod.key_shared");
    assert.deepEqual(M.cardLine(card({ accounts: [acc({ state: "out" })] }), NOW), { cls: "off", key: "mmod.none_ready" });
    assert.deepEqual(M.cardLine(card({ until: NOW + 60, accounts: [acc({ state: "rest" })] }), NOW), { cls: "rest", key: "models.cs_rest", at: NOW + 60 });
    assert.equal(M.cardLine(card({ ready: false }), NOW).cls, "off");
    assert.equal(M.cardLine(card({ ready: false, accounts: [acc()] }), NOW).cls, "off", "the card cannot run, whatever a row says");
  });
  await check("a row says its state in words", () => {
    assert.deepEqual(["ready", "rest", "lock", "out", "off", "down"].map((s) => M.rowLine(acc({ state: s })).key),
      ["models.acct_ready", "models.acct_rest", "mmod.locked", "models.pacct_out", "models.acct_off", "mmod.down"]);
    assert.equal(M.rowLine(acc({ state: "out", token_until: 5 })).key, "models.cs_tok_out");
  });
  await check("shared: only when every account of the card is someone else's", () => {
    assert.equal(M.allShared(card({ accounts: [acc(), acc()] })), true);
    assert.equal(M.allShared(card({ accounts: [acc(), acc({ mine: true })] })), false);
    assert.equal(M.allShared(card()), false);
  });
  await check("the background switch is locked while automatic already lands on the card", () => {
    assert.deepEqual(M.bgSwitch({ card: "a", picked: "" }, "a"), { on: true, lock: true, key: "mmod.bg_auto" });
    assert.deepEqual(M.bgSwitch({ card: "a", picked: "a" }, "a"), { on: true, lock: false, key: "mmod.bg_off" });
    assert.deepEqual(M.bgSwitch({ card: "a", picked: "" }, "b"), { on: false, lock: false, key: "" });
    // Picked "b", which cannot run now: its switch stays on and can be turned off, the stand-in is not "automatic".
    assert.deepEqual(M.bgSwitch({ card: "a", picked: "b" }, "b"), { on: true, lock: false, key: "mmod.bg_away" });
    assert.deepEqual(M.bgSwitch({ card: "a", picked: "b" }, "a"), { on: false, lock: false, key: "" });
  });

  const view = { ok: true, on: true, chat: "anthropic-cli", first: "anthropic-cli", background: { may: true, card: "anthropic-cli", picked: "" }, nguong: {},
    more: [{ id: "grok-cli", label: "xAI Grok Build CLI" }, { id: "openai-oauth", label: "OpenAI" }], cards: [
      card({ accounts: [acc({ id: "s1", chat: true }), acc({ id: "o1", mine: true, label: "Gmail cua Tam", token_until: 9, token_days: 300 })] }),
      card({ id: "openrouter", label: "OpenRouter", kind: "api", model: "x/y", granted: false, signin: false, accounts: [acc({ id: "k1", bg: false })] })] };
  const plugin = { may: ["grok-cli"], card() {}, data: { usable: [{ key: "anthropic-cli|s1", provider: "anthropic-cli", name: "Goi <chung>" },
    { key: "openrouter|s1", provider: "openrouter", name: "Khac" }], accounts: [{ key: "anthropic-cli|o1", provider: "anthropic-cli", mine: true, own_name: "" }] } };
  await check("drawn: the order, its badges, one tab", async () => {
    const h = await drawn(view, plugin), claude = part(h, '<div class="prov-card ord-card main', '<div class="prov-card ord-card"'), or = part(h, '<div class="prov-card ord-card"', "cview-section");
    assert.ok(claude.includes("MAIN") && claude.includes(VI["models.badge_bg"]) && !claude.includes("mmod-sh"));
    assert.ok(or.includes(VI["models.ord_backup"].replace("{n}", "1")) && or.includes("mmod-sh"));
    assert.equal(h.split('class="mtab').length - 1, 2, "the bar and its one tab");
  });
  await check("drawn: a lent account has its holder's name, no ring; the own one has a ring and a menu", async () => {
    const h = await drawn(view, plugin), a = part(h, 'data-id="s1"', "</li>"), b = part(h, 'data-id="o1"', "</li>");
    assert.ok(a.includes("Goi &lt;chung>") && !a.includes("data-ring") && !a.includes("Khac"));
    assert.ok(b.includes("Gmail cua Tam") && b.includes('data-ring="anthropic-cli"') && b.includes("data-acct-menu"));
  });
  await check("drawn: a lent account that stands alone has no menu, unless this person picks who uses it", async () => {
    assert.ok(!part(await drawn(view, plugin), 'data-id="k1"', "</li>").includes("data-acct-menu"));
    const admin = { may: [], card() {}, data: { accounts: [{ key: "openrouter|k1", provider: "openrouter", name: "K", may_share: true }] } };
    assert.ok(part(await drawn(view, admin), 'data-id="k1"', "</li>").includes("data-acct-menu"));
  });
  await check("drawn: a card the owner sets shows its model locked, with one line saying so", async () => {
    const p = part(await drawn(view, plugin), 'data-panel="openrouter"');
    assert.ok(/data-ordpop="model"[^>]* disabled/.test(p) && /data-ordpop="eff"[^>]* disabled/.test(p) && p.includes(VI["mmod.model_locked"]) && p.includes("x/y"));
    assert.ok(!/data-ordpop="model"[^>]* disabled/.test(part(await drawn(view, plugin), 'data-panel="anthropic-cli"', 'data-panel="openrouter"')));
  });
  await check("drawn: nothing of the machine: no version, update, Disconnect, key or local model", async () => {
    const h = await drawn(view, plugin);
    for (const k of ["models.upd_h", "models.disconnect", "models.tab_local", "models.h_aux"]) assert.ok(!VI[k] || !h.includes(VI[k]), k);
    assert.ok(!/data-disccard|data-addkey|data-dis\b|updFold|auxChange/.test(h));
  });
  await check("drawn: only the vendors this person may sign in to are offered", async () => {
    const h = await drawn(view, plugin);
    assert.ok(h.includes('data-staff-add="grok-cli"') && !h.includes('data-staff-add="openai-oauth"'));
    assert.ok(!(await drawn(view, null)).includes("data-staff-add"));
  });
  await check("drawn: no background right, no switch and no badge", async () => {
    const h = await drawn(Object.assign({}, view, { background: { may: false, card: "", picked: "" } }), plugin);
    assert.ok(!h.includes("data-bgsw") && !h.includes(VI["models.badge_bg"]) && !h.includes(VI["mmod.acc_note_bg"]));
  });
  await check("drawn: nothing yet, and the page off", async () => {
    const none = Object.assign({}, view, { cards: [], more: [] });
    assert.ok((await drawn(none, plugin)).includes(VI["mmod.empty"]));
    const add = await drawn(Object.assign({}, none, { more: view.more }), plugin);
    assert.ok(add.includes(VI["mmod.empty_add"]) && !/id="mmodOff" hidden/.test(add), "the list of vendors is open");
    assert.ok((await drawn({ ok: true, on: false, cards: [], more: [] }, null)).includes(VI["mmod.off"]));
  });

  await check("in the menu once a plugin runs AI accounts for staff, never the owner's page", () => {
    const L = require("../../dashboard/rail-layout.js"), src = read("console.js");
    const sys = [{ id: "he_thong", ids: ["models", "resources", "settings", "account"] }];
    L.setMemberExtra([]);
    assert.equal(L.memberPage("models"), false);
    L.setMemberExtra(["models"]);
    assert.deepEqual(L.memberGroups(sys)[0].ids.filter((x) => x !== "account"), ["models"]);
    L.setMemberExtra([]);
    assert.ok(src.includes('ask("models", "/me/ai-accounts", d => !!d.on)'));
    assert.ok(/models: \["membermodels", "models", "JavisMemberModels"\]/.test(src));
    assert.ok(src.indexOf("if (MEMBER_VIEWS[id] && isMember())") < src.indexOf('if (id === "models" ||'));
  });
  await check("its own lazy group, none of the owner's page in it; the routes are member routes", () => {
    const html = read("index.html"), lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
    const mine = lazy.membermodels.map((u) => u.split("?")[0].replace("/static/", ""));
    assert.deepEqual(mine, ["ai-share-slot.css", "ai-share-slot.js", "models-order.js", "models-panel.css", "models-panel.js", "member-models.css", "member-models.js"]);
    for (const u of lazy.membermodels) assert.ok(!lazy.models.some((x) => x.split("?")[0] === u.split("?")[0] && x !== u), "one version of " + u);
    const mode = read("account-mode.js");
    assert.ok(mode.includes('"GET /me/models"') && mode.includes('"POST /me/models"'));
  });
  await check("a member's own model button is not hidden with the owner's composer chips", () =>
    assert.ok(read("console.css").includes(".is-member .mb-chip:not(.ord-mchip)")));
  await check("no text under 16px, the shared sheets included", () => {
    const css = read("member-models.css");
    assert.ok([...css.matchAll(/font-size:\s*(\d+)px/g)].every((m) => +m[1] >= 16));
    for (const x of [".ord-sheet-head small", ".ord-ms", ".mb-prov", ".mb-empty", ".eff-ends"]) assert.ok(new RegExp("\\.is-member [^{]*" + x.replace(/\./g, "\\.")).test(css), x);
  });
  await check("saves go one at a time, a refusal is always said, and the last answer is drawn", async () => {
    const said = [], sent = [], host = {};
    const again = (o) => Object.assign({}, view, o);
    let gate = null, pageEl = null;
    const el = () => ({ className: "", innerHTML: "", isConnected: true, dataset: {}, style: {}, classList: { add() {}, remove() {}, toggle() {} },
      querySelectorAll: (q) => (q === "[data-bgsw]" && pageEl ? [pageEl.sw] : q === "[data-mv]" && pageEl ? [pageEl.mv] : []), querySelector: () => null, appendChild(k) { this.kid = k; }, addEventListener() {}, setAttribute() {} });
    const win = { t: (k) => k, ic: () => "", addEventListener() {}, innerWidth: 390, JavisModelsOrder: { bindDrag() {}, move: require(require("path").join(__dirname, "..", "..", "dashboard", "models-order.js")).move },
      JavisConsoleKit: { esc: String, infoBtn: () => "", infoBody: String, X_ICON: "", LOC: () => "vi-VN", toast: (m, bad) => said.push([m, !!bad]) } };
    const doc = { createElement: el, addEventListener() {}, body: el(), querySelector: () => null };
    const answers = [{ ok: false, error: "no" }, again({ background: { may: true, card: "x", picked: "x" } })];
    const ctx = { window: win, document: doc, console, setTimeout, clearTimeout, URL, location: { href: "" }, history: {}, t: win.t, ic: win.ic,
      fetch: async (u, o) => { if (!o || o.method !== "POST") return { json: async () => view };
        sent.push(JSON.parse(o.body)); const a = answers.shift(); await new Promise((r) => { gate = r; }); return { json: async () => a }; } };
    vm.createContext(ctx);
    vm.runInContext(read("models-panel.js"), ctx); vm.runInContext(read("member-models.js"), ctx);
    host.appendChild = (k) => { host.kid = k; pageEl = k; k.sw = { dataset: { bgsw: "openrouter" }, checked: true };
      k.mv = { dataset: { mv: "prov", mvId: view.cards[0].id, d: "1" } }; };
    await win.JavisMemberModels.render(host);
    const tick = () => new Promise((r) => setTimeout(r, 5));
    pageEl.sw.onchange(); pageEl.sw.checked = false; pageEl.sw.onchange(); await tick();
    assert.equal(sent.length, 1, "the second waits for the first");
    gate(); await tick(); assert.deepEqual(said, [["no", true]]); assert.equal(sent.length, 2);
    gate(); await tick(); assert.deepEqual(sent, [{ background: "openrouter" }, { background: "" }]); assert.equal(said.length, 1);
    // An arrow pressed during a save waits for it and moves that card from where the save left it. A plugin that throws
    // while the page is drawn stops neither the page nor the next save.
    const [a, b, c] = ["a", "b", "c"].map((id) => Object.assign({}, view.cards[0], { id, move: true }));
    answers.push(again({ cards: [b, a, c] }), again({ cards: [b, c, a] }));
    win.JavisAiSlot = { staff: async () => ({ may: [], card: () => { throw new Error("plugin"); } }) };
    pageEl.mv.dataset.mvId = "a"; sent.length = 0;
    const was = view.cards; view.cards = [a, b, c]; await win.JavisMemberModels.render(host);
    pageEl.mv.dataset.mvId = "a";
    pageEl.sw.onchange(); pageEl.mv.onclick(); await tick(); assert.equal(sent.length, 1);
    gate(); await tick(); assert.deepEqual(sent[1], { order: ["b", "c", "a"] });
    gate(); await tick(); view.cards = was; assert.equal(said.length, 1);
  });
  await check("every word is in vi.json and en.json, with the same blanks", () => {
    const src = read("member-models.js"), keys = new Set([...src.matchAll(/"((?:mmod|models|eff|lim|aislot|common)\.[a-z0-9_.]+)"/g)].map((m) => m[1]));
    assert.ok(keys.size > 40, String(keys.size));
    const holes = (s) => (s.match(/\{\w+\}/g) || []).sort().join();
    for (const k of keys) { assert.ok(VI[k], "vi " + k); assert.ok(EN[k], "en " + k); assert.equal(holes(VI[k]), holes(EN[k]), k); }
    for (const k of Object.keys(VI).filter((x) => x.startsWith("mmod."))) assert.ok(keys.has(k), "unused " + k);
  });
  await check("no em dash", () => ["member-models.js", "member-models.css"].forEach((f) => assert.ok(!/[\u2013\u2014]/.test(read(f)))));
  if (failed) { console.error("\nFAILED " + failed); process.exit(1); }
  console.log("\nALL OK");
})();
