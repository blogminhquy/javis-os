/* 2026-12-22: handed channels on the Account page of an account that is not the owner, its Partners page in the menu (the
   page itself: test_workspace_member.js), and the page slots a pack draws into (page-slots.js).

       node tests/js/test_member_agents.js

   - a bot's nicks read as one line, and its current partner stays in the list (not offered) when it may not use it;
   - a page slot script is only a .js under /ext/<plugin>/;
   - member-agents.js loads in the lazy group "account" before member-account.js, page-slots.js before
     inbox-channels.js, the routes are member routes, and every screen word is in vi.json and en.json. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const A = require("../../dashboard/member-agents.js");
const P = require("../../dashboard/page-slots.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

check("a Partners page of its own, in the menu once the server lists something it may use", () => {
  const L = require("../../dashboard/rail-layout.js"), src = read("console.js");
  L.setMemberExtra([]);
  assert.equal(L.memberPage("workspace"), false);
  L.setMemberExtra(["workspace"]);
  assert.deepEqual(L.memberGroups([{ id: "viec", ids: ["tasks", "workspace", "teams"] }]), [{ id: "viec", ids: ["workspace"] }]);
  L.setMemberExtra([]);
  assert.ok(src.includes('ask("workspace", "/me/agents?brain=*&first=1"'));
  assert.ok(src.includes("get: () => [MEMBER_VIEWS[id][isMember() ? 0 : 1]]"), "the owner keeps its own group");
  assert.ok(src.includes('if (MEMBER_VIEWS[id] && isMember()) return window[MEMBER_VIEWS[id][2]]?.render(el);'));
});
check("a bot's nicks on one line", () => {
  assert.equal(A.accountsLine({ accounts: [{ id: "1", label: "@shop" }, { id: "2", label: "" }] }), "@shop, 2");
  assert.equal(A.accountsLine({}), "");
});
check("the current partner stays, not offered, when it may not use it", () => {
  const ch = A.agentChoices({ agent_slug: "ke-toan", agents: [{ slug: "ban-hang", name: "Ban hang" }] });
  assert.deepEqual(ch, [{ slug: "ke-toan", name: "ke-toan", locked: true }, { slug: "ban-hang", name: "Ban hang" }]);
  assert.deepEqual(A.agentChoices({ agent_slug: "ban-hang", agents: [{ slug: "ban-hang" }] }),
    [{ slug: "ban-hang", name: "ban-hang" }]);
});
check("page slot scripts only under /ext/<plugin>/", () => {
  assert.ok(P.safeSrc("/ext/javis.business/kenh.js"));
  ["/ext/x/../y.js", "/ext/x//y.js", "/ext/x/y.css", "https://e.com/x.js", "/static/x.js", "", null].forEach((s) =>
    assert.ok(!P.safeSrc(s), String(s)));
});
check("loaded where they are drawn", () => {
  const html = read("index.html");
  const lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  const acc = lazy.account.map(u => u.split("?")[0]);
  assert.ok(acc.indexOf("/static/member-agents.js") >= 0 && acc.indexOf("/static/member-agents.js") <
    acc.indexOf("/static/member-account.js"));
  const ht = lazy.hoithoai.map(u => u.split("?")[0]);
  assert.ok(ht.indexOf("/static/page-slots.js") >= 0 && ht.indexOf("/static/page-slots.js") <
    ht.indexOf("/static/inbox-channels.js"));
  assert.ok(read("inbox-channels.js").includes('JavisPageSlots.fill("chatbot.channel_account"'));
});
check("member routes", () => {
  const src = read("account-mode.js");
  ["GET /me/agents", "POST /me/agents/delete", "GET /me/channel-bots", "POST /me/channel-bots/{bot_id}"].forEach((r) =>
    assert.ok(src.includes('"' + r + '"'), r));
});
check("every screen word in both languages", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  // Every key the cards ask for, whatever its namespace (mag., macc., info.), and the owner's "Made by accounts" card.
  const keys = new Set((read("member-agents.js").match(/\bt\("([a-z_]+\.[a-z_.]+)"/g) || []).map(m => m.slice(3, -1)));
  assert.ok(keys.size >= 8, String(keys.size));
  keys.forEach((k) => { assert.ok(vi[k] && en[k], k); });
  const ws = new Set((read("workspace.js").match(/\bt\("(wsacc\.[a-z_]+)"/g) || []).map(m => m.slice(3, -1)));
  assert.ok(ws.size >= 8, String(ws.size));
  ws.forEach((k) => { assert.ok(vi[k] && en[k], k); });
  // A word added to one language only is caught too.
  Object.keys(vi).filter(k => /^(mag|wsacc)\./.test(k)).forEach((k) => assert.ok(en[k], "en " + k));
  Object.keys(en).filter(k => /^(mag|wsacc)\./.test(k)).forEach((k) => assert.ok(vi[k], "vi " + k));
});
check("no long dashes", () => {
  ["member-agents.js", "page-slots.js"].forEach((f) => assert.ok(!/[\u2013\u2014]/.test(read(f)), f));
});

// The channel card as the browser draws it, with the vi dictionary, then a language switch to en (2026-12-22: a
// screenshot showed English words; the account itself was set to English, and this pins that the card follows the
// dictionary in use and redraws on "javis:i18n").
async function drawnCard() {
  const vm = require("node:vm");
  const dicts = { vi: JSON.parse(read("i18n/vi.json")), en: JSON.parse(read("i18n/en.json")) };
  let lang = "vi", answer = null;
  const listeners = {}, on = {}, sent = [], said = [];
  const fill = (s, v) => String(s).replace(/\{(\w+)\}/g, (m, k) => (v && k in v ? v[k] : m));
  const bots = [{ id: "b1", name: "Bot shop", enabled: true, accounts: [{ id: "1", label: "@shop" }], agent_slug: "cu", agents: [{ slug: "cu", name: "Cu" }] }];
  const win = {
    t: (k, v) => fill(dicts[lang][k] || k, v),
    addEventListener: (n, f) => { (listeners[n] = listeners[n] || []).push(f); },
    fetch: async (url, opt) => (opt && opt.body && sent.push([url, JSON.parse(opt.body)]), opt && opt.body && answer) || ({ ok: true, status: 200, json: async () => ({ ok: true, bots }) }),
  };
  win.window = win;
  const ctx = vm.createContext({ window: win, document: {}, fetch: win.fetch, console });
  vm.runInContext(read("member-agents.js"), ctx);
  win.JavisToast = (m) => said.push(m);
  const el = { innerHTML: "", addEventListener: (n, f) => { on[n] = f; }, contains: () => true };
  win.JavisMemberBots.mount(el);
  await new Promise(r => setTimeout(r, 20));
  const vi = el.innerHTML;
  lang = "en";
  (listeners["javis:i18n"] || []).forEach(f => f());
  const en = el.innerHTML;
  answer = { ok: false, status: 403, json: async () => ({ ok: false, error: "Refused, and why" }) };
  on.click({ target: { closest: () => ({ dataset: { bsw: "b1" }, disabled: false }) } });
  await new Promise(r => setTimeout(r, 20));
  bots.length = 0;
  await win.JavisMemberBots.refresh();
  return { vi, en, sent, said, none: el.innerHTML };
}
drawnCard().then(({ vi, en, sent, said, none }) => {
  check("the switch sends the new state, and a refusal says why", () => {
    assert.equal(JSON.stringify(sent), JSON.stringify([["/me/channel-bots/b1", { enabled: false }]]));
    assert.deepEqual(Array.from(said), ["Refused, and why"]);
  });
  check("nothing handed any more: the card is not drawn", () => assert.equal(none, ""));
  check("the card speaks Vietnamese when vi is in use", () => {
    ["Kênh bạn phụ trách", "Cộng sự trả lời khách", "@shop"].forEach(w => assert.ok(vi.includes(w), w));
    ["Channels you look after", "mag."].forEach(w => assert.ok(!vi.includes(w), w));
  });
  check("a language switch redraws it", () => {
    ["Channels you look after", "Partner answering customers"].forEach(w => assert.ok(en.includes(w), w));
    assert.ok(read("member-account.js").includes('addEventListener("javis:i18n"'));
  });
  if (failed) { console.error(`\n${failed} FAILED`); process.exit(1); }
  console.log("\nALL OK");
});
