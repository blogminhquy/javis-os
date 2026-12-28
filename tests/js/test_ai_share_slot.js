/* The place a plugin gets on the cards of the Models page (dashboard/ai-share-slot.js, `mountCards`).

       node tests/js/test_ai_share_slot.js

   - a plugin with `JBAI.decorate` gets the account section of each card, once, and draws no list of its own;
   - a plugin without it draws its list under the core's rows, and the core's "Add account" goes only when that list
     has one (Antigravity is added by the core on every plugin);
   - two redraws close together: the answer of the first, landing last, writes nothing;
   - a person's own Models page (`staff`): the plugin's data and the cards they may sign in on; the plugin writes on the
     core's rows, and one that cannot gets a list of its own in their place, with one "Add account". */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const SRC = fs.readFileSync(path.resolve(__dirname, "../../dashboard/ai-share-slot.js"), "utf8");

const tick = () => new Promise((r) => setImmediate(r));
async function settle() { for (let i = 0; i < 12; i++) await tick(); }

function page(cards, JBAI) {
  const secs = {};
  cards.forEach((c) => {
    const add = { hidden: false };
    secs[c.id] = { add, kids: [], appendChild(k) { this.kids.push(k); },
                   querySelector: (q) => (q === "[data-addacc]" ? add : null) };
  });
  const el = { isConnected: true, querySelectorAll: () => [],
               querySelector: (q) => { const id = /data-panel="([^"]+)"/.exec(q)[1];
                                       return secs[id] ? { querySelector: () => secs[id] } : null; } };
  const root = { JBAI, t: (k) => k };
  const node = () => ({ appendChild() {}, innerHTML: "", querySelector(q) { return q === '[data-jb="add"]' && this.adds ? {} : null; } });
  const doc = { createElement: (tag) => { const n = node(); if (tag === "div") doc.last = n; return n; },
                head: { appendChild(s) { setImmediate(() => s.onload()); } } };
  vm.runInNewContext(SRC, { window: root, document: doc, setTimeout, Promise, Date, encodeURIComponent, console,
    fetch: () => Promise.resolve({ json: () => Promise.resolve({ ok: true, on: true, script: "/ext/javis.business/ai.js", cards }) }) });
  return { el, secs, slot: root.JavisAiSlot };
}
const CARDS = [{ id: "anthropic-cli", signin: true }, { id: "antigravity-cli", signin: true }];

(async () => {
  let calls = [];
  let P = page(CARDS, { load: () => Promise.resolve({ supported: true }),
                        decorate: (sec, id, data, h) => calls.push([id, h.signin]) });
  assert.equal(await P.slot.mountCards(P.el), true);
  assert.deepEqual(calls, [["anthropic-cli", true], ["antigravity-cli", true]]);
  assert.ok(CARDS.every((c) => P.secs[c.id].kids.length === 0), "no second list");
  console.log("ok   a plugin with decorate writes on the core's rows");

  P = page(CARDS, { load: () => Promise.resolve({ supported: true }), accounts: () => ({}) });
  // The plugin's list of Claude Code has an add button, the one of Antigravity has none.
  P.secs["anthropic-cli"].appendChild = function (k) { this.kids.push(k); k.adds = true; };
  assert.equal(await P.slot.mountCards(P.el), true);
  assert.equal(P.secs["anthropic-cli"].kids.length, 1);
  assert.equal(P.secs["anthropic-cli"].add.hidden, true, "one add button");
  assert.equal(P.secs["antigravity-cli"].add.hidden, false, "the core's own stays");
  console.log("ok   a plugin without decorate keeps its list, and a card it cannot add to keeps the core's button");

  calls = [];
  const waits = [];
  P = page(CARDS.slice(0, 1), { load: () => new Promise((r) => waits.push(r)), decorate: (s, id, d) => calls.push(d.n) });
  const one = P.slot.mountCards(P.el); await settle();
  const two = P.slot.mountCards(P.el); await settle();
  waits[1]({ supported: true, n: 2 }); await settle();
  waits[0]({ supported: true, n: 1 });
  assert.deepEqual([await one, await two], [false, true]);
  assert.deepEqual(calls, [2]);
  console.log("ok   an older answer landing last writes nothing");

  const mine = (id, rows) => {
    const add = { hidden: false }, list = { hidden: false }, kids = [];
    return { add, list, kids, insertBefore(k) { kids.push(k); },
             querySelector: (q) => (q === "[data-addacc]" ? add : q === ".ord-accts" ? (rows ? list : null) : null) };
  };
  calls = [];
  const data = { supported: true, own_accounts: true, may_add: ["anthropic-cli", "openrouter"] };
  P = page(CARDS.concat({ id: "openrouter", signin: false }), { load: () => Promise.resolve(data),
    decorateStaff: (sec, id, d, h) => calls.push([id, h.signin, d === data, typeof h.again]) });
  let S = await P.slot.staff();
  assert.equal(JSON.stringify(S.may), '["anthropic-cli"]', "the core signs in there and the plugin allows it");
  let a = mine("anthropic-cli", true), g = mine("antigravity-cli", true);
  S.card(a, "anthropic-cli", () => {}); S.card(g, "antigravity-cli", () => {});
  assert.deepEqual(calls, [["anthropic-cli", true, true, "function"], ["antigravity-cli", false, true, "function"]]);
  assert.deepEqual([a.add.hidden, g.add.hidden, a.list.hidden], [false, true, false]);
  console.log("ok   a person's page: the plugin writes on the core's rows, and adding is offered only where allowed");

  P = page(CARDS, { load: () => Promise.resolve(data), accounts: () => ({}) });
  S = await P.slot.staff(); a = mine("anthropic-cli", true); S.card(a, "anthropic-cli", () => {});
  assert.deepEqual([a.list.hidden, a.add.hidden, a.kids.length], [true, true, 1]);
  console.log("ok   an older plugin draws its own list in place of the core's rows");

  P = page(CARDS, { load: () => Promise.resolve({ supported: false }) });
  assert.equal(await P.slot.staff(), null);
  P = page(CARDS, { load: () => Promise.reject(new Error("offline")) });
  assert.equal(await P.slot.staff(), null);
  console.log("ok   no data from the plugin: the page keeps the core's part");
  console.log("\nALL OK");
})().catch((e) => { console.error("FAIL " + e.message); process.exit(1); });
