/* The customer inbox of an account that is not the owner (C6, 2026-12-20).

       node tests/js/test_member_inbox.js

   - member-inbox.js: the pure helpers (who may reply, the side of a message, the member routes it calls, whether the
     server gave an inbox at all), and it calls no owner route.
   - rail-layout.js: the Chatbot page opens for a member only once the server said it holds an inbox; nothing else can
     be opened that way, and an account without one keeps Chat and Account only.
   - console.js hands a member's Chatbot page to member-inbox.js and loads only its own lazy group.
   - every word it shows is in both dictionaries. No em dash. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const M = require("../../dashboard/member-inbox.js");
const L = require("../../dashboard/rail-layout.js");
const A = require("../../dashboard/account-mode.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); } catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

check("only level reply opens the reply box", () => {
  assert.equal(M.canReply("reply"), true);
  assert.equal(M.canReply("view"), false);
  assert.equal(M.canReply(""), false);
  assert.equal(M.canReply(undefined), false);
});
check("the side of a message follows the inbox's CSS contract", () => {
  assert.equal(M.sideOf("customer"), "khach");
  assert.equal(M.sideOf("ai"), "bot");
  assert.equal(M.sideOf("human"), "nguoi");
  assert.equal(M.sideOf("system"), "hethong");
});
check("the urls are the member routes, with the search encoded", () => {
  assert.equal(M.listUrl("", 0, 40), "/me/customer-inbox?limit=40");
  assert.equal(M.listUrl("Thu Trang&x", 40, 40), "/me/customer-inbox?limit=40&offset=40&q=Thu%20Trang%26x");
  assert.equal(M.messagesUrl(12, 0, 40), "/me/customer-inbox/12/messages?limit=40");
  assert.equal(M.messagesUrl(12, 99, 40), "/me/customer-inbox/12/messages?limit=40&before=99");
  for (const u of [M.listUrl("a", 3), M.messagesUrl(1, 2)]) assert.ok(A.routeOk("GET", u.split("?")[0]), u);
  assert.ok(A.routeOk("POST", "/me/customer-inbox/12/reply"));
});
check("an inbox is there only when the server names a channel account", () => {
  assert.equal(M.hasInbox({ ok: true, accounts: [{ id: "telegram:1", level: "view" }] }), true);
  assert.equal(M.hasInbox({ ok: true, accounts: [] }), false);
  assert.equal(M.hasInbox(null), false);
  assert.equal(M.hasInbox({ ok: false, error: "x", accounts: [{}] }), false);
});
check("member-inbox.js asks no owner route", () => {
  const src = read("member-inbox.js");
  // Every address it writes starts with the member inbox route ("/messages?..." and "/reply" are its tails).
  const urls = (src.match(/"\/[a-z][^"]*"/g) || []).filter((u) => !/^"\/(messages|reply)\b/.test(u));
  assert.ok(urls.length >= 2);
  for (const u of urls) assert.ok(u.indexOf("/me/customer-inbox") === 1, u);
  assert.ok(!/\/conversations/.test(src.replace(/conversations\.js/g, "")));
});

check("the Chatbot page opens for a member only after the server says so", () => {
  L.setMemberExtra([]);
  assert.equal(L.memberPage("conversations"), false);
  L.setMemberExtra(L.memberInboxPages({ ok: true, accounts: [{ id: "telegram:1" }] }));
  assert.equal(L.memberPage("conversations"), true);
  assert.deepEqual(L.memberGroups([{ id: "viec", ids: ["tasks", "workspace", "teams", "conversations"] }]),
    [{ id: "viec", ids: ["conversations"] }]);
  L.setMemberExtra(L.memberInboxPages({ ok: true, accounts: [] }));
  assert.equal(L.memberPage("conversations"), false);
});
check("no other page can be opened that way", () => {
  L.setMemberExtra(["tasks", "settings", "conversations", "mcp"]);
  assert.equal(L.memberPage("tasks"), false);
  assert.equal(L.memberPage("settings"), false);
  assert.equal(L.memberPage("conversations"), true);
  L.setMemberExtra([]);
});

check("console.js hands a member's Chatbot page to member-inbox.js, in its own lazy group", () => {
  const src = read("console.js");
  assert.ok(/id === "conversations" && isMember\(\) \? \["memberinbox"\] : NHOM_TRANG\[id\]/.test(src));
  assert.ok(/if \(id === "conversations" && isMember\(\)\) return renderMemberInbox\(el\);/.test(src));
  assert.ok(src.indexOf('fetch("/me/customer-inbox?limit=1"') > 0);
  const html = read("index.html");
  const lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  assert.ok(lazy.memberinbox.some((f) => f.indexOf("/static/member-inbox.js") === 0));
  assert.ok(!lazy.memberinbox.some((f) => f.indexOf("conversations.js") >= 0));
});

check("every word is in both dictionaries", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  const src = read("member-inbox.js");
  const keys = new Set((src.match(/t\("([a-z_.]+)"/g) || []).map((m) => m.slice(3, -1)));
  assert.ok(keys.size > 5);
  for (const k of keys) { assert.ok(vi[k], "vi " + k); assert.ok(en[k], "en " + k); }
});
check("no em dash", () => {
  for (const f of ["member-inbox.js", "member-inbox.css"]) assert.ok(read(f).indexOf("\u2014") < 0, f);
});

if (failed) { console.error(failed + " failed"); process.exit(1); }
console.log("ALL PASS");
