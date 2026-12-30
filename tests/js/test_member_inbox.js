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
check("who wrote a message: you, another staff member, the owner, the bot, a customer only in a group", () => {
  const tr = (k) => ({ "mi.you": "You", "mi.owner": "Owner" })[k] || k;
  assert.equal(M.senderLabel({ sender_type: "human", by_user: "lan", sender_name: "Lan" }, "lan", false, tr), "You");
  assert.equal(M.senderLabel({ sender_type: "human", by_user: "minh", sender_name: "Minh Tran" }, "lan", false, tr), "Minh Tran");
  assert.equal(M.senderLabel({ sender_type: "human", sender_name: "Bạn" }, "lan", false, tr), "Owner");
  assert.equal(M.senderLabel({ sender_type: "ai", sender_name: "Bot" }, "lan", false, tr), "Bot");
  assert.equal(M.senderLabel({ sender_type: "customer", sender_name: "Thu" }, "lan", false, tr), "");
  assert.equal(M.senderLabel({ sender_type: "customer", sender_name: "Thu" }, "lan", true, tr), "Thu");
});
check("a quiet refresh keeps the rows loaded past the first page it reads again", () => {
  const old = Array.from({ length: 150 }, (_, i) => ({ id: i + 1, v: "old" }));
  const fresh = [{ id: 999, v: "new" }].concat(Array.from({ length: 99 }, (_, i) => ({ id: i + 1, v: "new" })));
  const got = M.mergeQuiet(old, fresh);
  assert.equal(got.length, 150);
  assert.equal(got[0].id, 999);
  assert.equal(new Set(got.map((c) => c.id)).size, 150);
  assert.deepEqual(M.mergeQuiet(old.slice(0, 10), fresh.slice(0, 20)), fresh.slice(0, 20));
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
  L.setMemberExtra(M.hasInbox({ ok: true, accounts: [{ id: "telegram:1" }] }) ? ["conversations"] : []);
  assert.equal(L.memberPage("conversations"), true);
  assert.deepEqual(L.memberGroups([{ id: "viec", ids: ["tasks", "workspace", "teams", "conversations"] }]),
    [{ id: "viec", ids: ["conversations"] }]);
  L.setMemberExtra(M.hasInbox({ ok: true, accounts: [] }) ? ["conversations"] : []);
  assert.equal(L.memberPage("conversations"), false);
});
check("no other page can be opened that way", () => {
  L.setMemberExtra(["webhooks", "channels", "conversations", "mcp"]);
  assert.equal(L.memberPage("webhooks"), false);
  assert.equal(L.memberPage("channels"), false);
  assert.equal(L.memberPage("settings"), false);      // opens only once the server says so (test_member_brain.js)
  assert.equal(L.memberPage("conversations"), true);
  L.setMemberExtra([]);
});

check("console.js hands a member's Chatbot page to member-inbox.js, in its own lazy group", () => {
  const src = read("console.js");
  assert.ok(src.includes("get: () => [MEMBER_VIEWS[id][isMember() ? 0 : 1]]"), "the owner keeps its own group");
  assert.ok(src.includes('if (MEMBER_VIEWS[id] && isMember()) return window[MEMBER_VIEWS[id][2]]?.render(el);'));
  assert.ok(/conversations: \["memberinbox", "hoithoai", "JavisMemberInbox"\]/.test(src));
  assert.ok(src.includes('ask("conversations", "/me/customer-inbox?limit=1", d => (d.accounts || []).length > 0)'));
  const html = read("index.html");
  const lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  assert.ok(lazy.memberinbox.some((f) => f.indexOf("/static/member-inbox.js") === 0));
  assert.ok(!lazy.memberinbox.some((f) => f.indexOf("conversations.js") >= 0));
});

check("the owner's inbox names the staff member on a reply an account sent", () => {
  const src = read("conversations.js");
  assert.ok(src.includes('var staff = t.metadata && t.metadata.by_user ? String(t.metadata.by_user) : "";'));
  assert.ok(src.includes('if (t.sender_type === "human" && staff) return String(t.sender_name || "").trim() || staff;'));
});
check("a holder's bell link names one chat", () => {
  assert.equal(M.linkConv("me-inbox:42"), 42);
  assert.equal(M.linkConv("me-inbox:0"), 0);
  assert.equal(M.linkConv("me-inbox:4x"), 0);
  assert.equal(M.linkConv("chatbot-chat:42"), 0);
  assert.equal(M.linkConv(null), 0);
  const src = read("member-inbox.js");
  assert.ok(src.includes("openId: openId"));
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
