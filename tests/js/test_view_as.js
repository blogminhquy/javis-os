/* The owner's read-only view of a person's chats (T9, 2026-12-20, dashboard/view-as.js).

       node tests/js/test_view_as.js

   - the account id comes from ?id= in its exact shape, anything else is no account;
   - opening another chat while one loads shows the one tapped last (latestGate);
   - channel names are shown as their proper names;
   - the page calls only the two owner read routes, never a route that writes, and draws messages as text;
   - every vas.* key it uses is in vi.json and en.json, and nothing has an em dash. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const V = require("../../dashboard/view-as.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

check("the account id comes from ?id=", () => {
  assert.equal(V.idFromSearch("?id=lan"), "lan");
  assert.equal(V.idFromSearch("?x=1&id=Lan_2"), "lan_2");
  assert.equal(V.idFromSearch("?id=../etc"), "");
  assert.equal(V.idFromSearch("?id="), "");
  assert.equal(V.idFromSearch(""), "");
  assert.equal(V.idFromSearch("?id=" + "a".repeat(41)), "");
});

check("channels by their names", () => {
  assert.equal(V.channelName("web"), "Web");
  assert.equal(V.channelName("telegram"), "Telegram");
  assert.equal(V.channelName("zalo"), "Zalo");
  assert.equal(V.channelName(""), "Web");
  assert.equal(V.channelName("messenger"), "Messenger");
});

check("the latest request wins", () => {
  const g = V.latestGate();
  const first = g.next();
  const second = g.next();
  assert.equal(g.current(first), false, "the chat tapped first is stale");
  assert.equal(g.current(second), true);
  g.next();                                  // Back
  assert.equal(g.current(second), false);
});

const js = read("view-as.js");
check("a new chat is never dropped while another loads, and stale answers are ignored", () => {
  const body = js.slice(js.indexOf("function loadChat"), js.indexOf("function topHtml"));
  assert.ok(/if \(older && \(S\.chatBusy/.test(body), "only an older page waits for the one in flight");
  assert.ok(/chatGate\.next\(\)/.test(body) && /if \(stale\(\)\) return;/.test(body));
  assert.ok(/act === "back"\) \{ chatGate\.next\(\)/.test(js), "Back drops what is in flight");
});
check("only the two read routes, and only GET", () => {
  const urls = js.match(/"\/[a-z][^"]*"/g) || [];
  assert.deepEqual([...new Set(urls)].sort(), ['"/accounts/"', '"/messages?limit=40"', '"/sessions"'], urls.join(" "));
  assert.ok(!/method\s*:/.test(js), "the page sends no POST");
});

check("messages are escaped text, never raw HTML from the server", () => {
  assert.ok(/esc\(m\.content/.test(js));
  assert.ok(!/innerHTML\s*=\s*[^;]*m\.content/.test(js));
});

check("every vas.* key is in both dictionaries", () => {
  const vi = JSON.parse(read("i18n/vi.json"));
  const en = JSON.parse(read("i18n/en.json"));
  const keys = [...new Set(js.match(/"vas\.[a-z_]+"/g).map((k) => k.slice(1, -1)))];
  assert.ok(keys.length > 10);
  for (const k of keys) {
    assert.ok(vi[k], "vi: " + k);
    assert.ok(en[k], "en: " + k);
  }
});

check("no em dash", () => {
  for (const f of ["view-as.js", "view-as.css", "view-as.html"]) assert.ok(!read(f).includes("\u2014"), f);
});

if (failed) { console.error(failed + " FAILED"); process.exit(1); }
console.log("ALL OK");
