/* 2026-12-30: what an account that runs a brain made says so on the owner's pages, and why it sleeps (server/made_by.py).

       node tests/js/test_maker_line.js

   - a record with no maker (every one, on an install without such accounts) adds nothing;
   - the maker's name is text, never markup; vi and en hold the words, at 16px, with no long dash;
   - the chatbot card and the bot account card draw the same lines (the Apps rows: test_connect_account_rows.js). */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}
const CB = read("chatbots.js"), CV = read("conversations.js"), CSS = read("console.css");
const VI = JSON.parse(read("i18n/vi.json")), EN = JSON.parse(read("i18n/en.json"));
const from = CB.indexOf("  function makerLine(rec) {"), src = CB.slice(from, CB.indexOf("\n  }\n", from) + 4);
const line = (dict) => vm.runInNewContext("(function () {" + src + "\nreturn makerLine; })()", {
  ic: (n) => "<i " + n + ">", esc: (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;"),
  window: { t: (k, v) => String(dict[k] || k).replace(/\{(\w+)\}/g, (m, x) => (v && x in v ? v[x] : m)) } });

check("the owner's own things add nothing", () => {
  assert.equal(line(VI)({ name: "Shop" }), "");
  assert.equal(line(VI)(null), "");
});
check("one an account made names it", () => {
  const html = line(VI)({ maker: { name: "Lan", asleep: "" } });
  assert.ok(html.includes("Do Lan tạo") && !html.includes("mk-asleep"), html);
  assert.ok(line(EN)({ maker: { name: "Lan", asleep: "" } }).includes("Made by Lan"));
  assert.ok(!line(VI)({ maker: { name: "<img>", asleep: "left" } }).includes("<img"));
});
check("one that sleeps says why and what wakes it", () => {
  const left = line(VI)({ maker: { name: "Lan", asleep: "left" } }), gone = line(EN)({ maker: { name: "Lan", asleep: "gone" } });
  assert.ok(left.includes("mk-asleep") && left.includes("Lan không còn quản trị bộ não này") && left.includes(VI["mk.take"]), left);
  assert.ok(gone.includes("its brain was deleted") && gone.includes(EN["mk.take"]), gone);
});
check("both cards draw it", () => {
  assert.ok(CB.includes("        makerLine(b) +"));
  assert.ok(CB.includes("window.JavisMakerLine = makerLine;"));
  assert.ok(CV.includes('(window.JavisMakerLine ? window.JavisMakerLine(a) : "")'));
});
check("words in both languages, readable, no long dash", () => {
  Object.keys(VI).filter((k) => k.startsWith("mk.")).concat(["sec.ev.brain_changed_by_account"]).forEach((k) => {
    assert.ok(VI[k] && EN[k], k);
    assert.ok(!/[\u2013\u2014]/.test(VI[k] + EN[k]), k);
  });
  assert.ok(/\.mk-line \{[^}]*font-size: 16px/.test(CSS) && /\.mk-use \{[^}]*font-size: 16px/.test(CSS));
});
if (failed) { console.error(`\n${failed} FAILED`); process.exit(1); }
console.log("\nALL OK");
