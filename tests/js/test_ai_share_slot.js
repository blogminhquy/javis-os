/* The place a plugin gets on the cards of the Models page (dashboard/ai-share-slot.js, `mountCards`).

       node tests/js/test_ai_share_slot.js

   - a plugin with `JBAI.decorate` gets the account section of each card, once, and draws no list of its own;
   - a plugin without it draws its list under the core's rows, and the core's "Add account" goes only when that list
     has one (Antigravity is added by the core on every plugin);
   - two redraws close together: the answer of the first, landing last, writes nothing. */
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
  console.log("\nALL OK");
})().catch((e) => { console.error("FAIL " + e.message); process.exit(1); });
