/* 2026-12-30: the Settings page of an account that runs a brain (dashboard/member-brain.js).

       node tests/js/test_member_brain.js

   - the menu shows Settings for a member only once the server names a brain it runs; the owner's Settings page and its
     lazy group are what they were;
   - what a save sends: every field of the form, never one the server keeps for the owner, hours only when changed;
   - a bot the owner keeps is drawn with a lock and nothing to press; words from the server never become markup;
   - every tab and box draws in both languages, and every word is in vi.json and en.json. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const B = require("../../dashboard/member-brain.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

const lazy = JSON.parse(read("index.html").match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
check("a member's Settings page only once the server names a brain; the owner keeps its own", () => {
  const L = require("../../dashboard/rail-layout.js"), src = read("console.js");
  L.setMemberExtra([]);
  assert.equal(L.memberPage("settings"), false);
  L.setMemberExtra(["settings"]);
  assert.equal(L.memberPage("settings"), true);
  ["mcp", "channels", "chatbots", "logs"].forEach((p) => assert.equal(L.memberPage(p), false, p));
  L.setMemberExtra([]);
  assert.ok(src.includes('ask("settings", "/me/brain/managed", d => (d.brains || []).length > 0)'));
  assert.ok(src.includes('settings: ["memberbrain", "settings", "JavisMemberBrain"]'));
  assert.ok(src.includes('settings: ["settings"], pet: ["settings"], logs: ["settings"]'));
  const mine = lazy.memberbrain.map((u) => u.split("?")[0]);
  assert.deepEqual(mine, ["/static/member-account.css", "/static/member-brain.css", "/static/member-brain.js"]);
  assert.ok(lazy.account.includes(lazy.memberbrain[0]), "one version of the shared stylesheet");
  assert.ok(!read("index.html").includes('<script src="/static/member-brain.js'), "not in the start-up code");
});
check("only member routes", () => {
  const src = read("member-brain.js"), mode = read("account-mode.js");
  const urls = new Set((src.match(/"\/me\/brain\/[a-z]+/g) || []).map((u) => u.slice(1)));
  assert.deepEqual([...urls].sort(), ["/me/brain/bots", "/me/brain/channels", "/me/brain/connections", "/me/brain/managed", "/me/brain/settings"]);
  assert.ok(!/"\/(?!me\/brain)[a-z]+\//.test(src), "no other route");
  urls.forEach((u) => assert.ok(mode.includes(" " + u), u));
});
check("the brain on screen", () => {
  const list = [{ path: "/b/A" }, { path: "/b/B" }];
  assert.equal(B.pickBrain(list, "/b/B").path, "/b/B");
  assert.equal(B.pickBrain(list, "/b/gone").path, "/b/A");
  assert.equal(B.pickBrain([], "/b/A"), null);
});
check("the state of a bot", () => {
  assert.equal(B.stateOf({ enabled: true, state: "running" })[0], "on");
  assert.equal(B.stateOf({ enabled: false, state: "off" })[0], "off");
  assert.equal(B.stateOf({ enabled: true, state: "error" })[0], "error");
  assert.equal(B.stateOf({ enabled: true, state: "running", last_failed: true })[0], "failed");
  assert.equal(B.stateOf({ enabled: false, state: "asleep" })[0], "asleep");
});
check("an account another bot serves is shown, not offered", () => {
  const rows = B.accountChoices([{ id: "a", label: "A", taken: true }, { id: "b", external_id: "bot_b" }, { id: "c", taken: true }],
    { accounts: [{ id: "a" }] });
  assert.deepEqual(rows.map((r) => [r.id, r.name, r.on, r.off]), [["a", "A", true, false], ["b", "bot_b", false, false], ["c", "c", false, true]]);
});
const FORM = { name: " Shop ", agent_slug: "ban-hang", level: "read_docs", account_ids: ["a"], audience: "nhom", reply_when: "mention",
  groups: ["-1"], people: [], from: "", to: "" };
check("what a save sends is only what the server lets this account change", () => {
  const body = B.botBody(FORM, null);
  assert.deepEqual(body, { name: "Shop", agent_slug: "ban-hang", muc_quyen: "read_docs", account_ids: ["a"], audience: "nhom",
    reply_when: "mention", groups: ["-1"], people: [] });
  const open = fs.readFileSync(path.resolve(__dirname, "../../server/brain_admin.py"), "utf8").match(/BOT_FIELDS = \(([\s\S]*?)\)\n/)[1];
  Object.keys(B.botBody({ ...FORM, audience: "all", confirm_all: true, from: "08:00", to: "20:00" }, null))
    .forEach((k) => assert.ok(open.includes('"' + k + '"'), k));
});
check("hours are sent only when changed, and keep what the form does not show", () => {
  const bot = { gio_truc: { tu: "08:00", den: "20:00", wait_minutes: 5 } };
  assert.ok(!("gio_truc" in B.botBody({ ...FORM, from: "08:00", to: "20:00" }, bot)));
  assert.deepEqual(B.botBody({ ...FORM, from: "09:00", to: "20:00" }, bot).gio_truc, { tu: "09:00", den: "20:00", wait_minutes: 5 });
  assert.deepEqual(B.botBody({ ...FORM, from: "", to: "" }, { gio_truc: { tu: "08:00", den: "20:00" } }).gio_truc, {});
  assert.ok(!("gio_truc" in B.botBody({ ...FORM, from: "09:00", to: "10:00" }, { gio_truc: { week: [] } })), "a window per day is not touched");
});
check("what is missing", () => {
  assert.equal(B.botMissing({ ...FORM, name: " " }), "mbr.need_name");
  assert.equal(B.botMissing({ ...FORM, agent_slug: "" }), "mbr.need_partner");
  assert.equal(B.botMissing({ ...FORM, audience: "all" }), "mbr.need_all");
  assert.equal(B.botMissing({ ...FORM, from: "08:00" }), "cb.gio_thieu");
  assert.equal(B.botMissing(FORM), "");
});
check("every word in both languages", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json")), src = read("member-brain.js");
  const keys = new Set((src.match(/"([a-z0-9]+\.[a-z_]+)"/g) || []).map((m) => m.slice(1, -1)).filter((k) => !/_$/.test(k)));
  assert.ok(keys.size > 60, String(keys.size));
  B.TABS.forEach((x) => keys.add("mbr.tab_" + x[0]));
  ["on", "off", "starting", "error", "failed", "asleep"].forEach((s) => keys.add("mbr.st_" + s));
  ["suggest", "read_docs"].forEach((s) => keys.add("mbr.level_" + s));
  keys.forEach((k) => { assert.ok(vi[k], "vi " + k); assert.ok(en[k], "en " + k); });
  Object.keys(vi).filter((k) => /^mbr\./.test(k)).forEach((k) => {
    assert.ok(en[k], "en " + k);
    assert.ok(keys.has(k) || k === "mbr.setup", "nobody uses " + k);
  });
});
check("no long dashes, nothing under 16px", () => {
  ["member-brain.js", "member-brain.css"].forEach((f) => assert.ok(!/[\u2013\u2014]/.test(read(f)), f));
  (read("member-brain.css").match(/font-size: (\d+)px/g) || []).forEach((m) => assert.ok(+m.match(/\d+/)[0] >= 16, m));
});

// The page as the browser draws it.
const EVIL = '<img src=x onerror=1>';
const ANSWERS = {
  "/me/brain/managed": { ok: true, brains: [{ path: "/b/Shop", name: "Shop" }, { path: "/b/Kho", name: "Kho" }] },
  "/me/brain/bots": { ok: true, partners: [{ slug: "ban-hang", name: "Bán hàng" }], levels: [{ id: "suggest", label: "Chỉ đọc" }, { id: "read_docs", label: "Đọc tài liệu" }],
    accounts: [{ id: "acc", label: "Bot shop", channel_label: "Telegram" }],
    bots: [{ id: "b1", name: EVIL, enabled: true, state: "running", agent_slug: "ban-hang", agent_name: "Bán hàng", accounts: [{ id: "acc" }], audience: "chon",
      groups: ["-1"], people: [], muc_quyen: "suggest", reply_when: "mention", gio_truc: {}, waiting: [{ id: "-2" }], kept: "" },
    { id: "b2", name: "Bot chủ", enabled: true, kept: "level", agent_name: "Bán hàng" }] },
  "/me/brain/bots/b1/chats": { ok: true, names: { "-1": "Nhóm cũ" }, chats: [{ id: "-2", group: true, name: "Nhóm mới", waiting: true }] },
  "/me/brain/bots/b1/log": { ok: true, gaps: [{ q: "ship?", times: 3 }], turns: [{ ts: 1, user_name: "Khách", hoi: "giá?", dap: "100k" }, { ts: 2, hoi: "x", failed: true }], sums: {} },
  "/me/brain/channels": { ok: true, channels: [{ id: "telegram", label: "Telegram", how: "Nhắn @BotFather" }, { id: "slack", label: "Slack", how: "" }],
    accounts: [{ id: "acc", label: "Bot shop", channel: "telegram", channel_label: "Telegram", external_id: "shopbot", editable: true, asleep: true }] },
  "/me/brain/connections": { ok: true, catalog: [{ id: "cloudflare", name: "Cloudflare", description: "DNS", default_perm: "safe", guide: "Bước 1", fields: [{ key: "api_token", label: "API token" }] }],
    connections: [{ id: "c1", connector_id: "cloudflare", connector: "Cloudflare", label: "CF", enabled: true, ok: true, perm: "readonly", saved: ["api_token"] },
      { id: "c2", connector_id: "cloudflare", connector: "Cloudflare", label: "CF cũ", enabled: false, asleep: true, ok: null, perm: "safe", saved: [] }] },
  "/me/brain/settings": { ok: true, name: "Shop", keeps_memories: true, memories: 12 },
};
(async () => {
  const dicts = { vi: JSON.parse(read("i18n/vi.json")), en: JSON.parse(read("i18n/en.json")) };
  let lang = "vi";
  const on = {}, sent = [], win = {
    t: (k, v) => String(dicts[lang][k] || k).replace(/\{(\w+)\}/g, (m, x) => (v && x in v ? v[x] : m)),
    addEventListener: (n, f) => { on[n] = f; }, JavisToast: () => {},
  };
  const host = { innerHTML: "", contains: () => true, querySelector: () => null, querySelectorAll: () => [], scrollIntoView() {} };
  const doc = { body: { contains: () => true }, addEventListener: (n, f) => { on[n] = f; } };
  const fetchIt = async (url, opt) => {
    if (opt && opt.body) sent.push([url, JSON.parse(opt.body)]);
    return { ok: true, status: 200, json: async () => ANSWERS[url.split("?")[0]] || { ok: true } };
  };
  vm.runInContext(read("member-brain.js"), vm.createContext({ window: win, document: doc, fetch: fetchIt, console, encodeURIComponent }));
  const rest = () => new Promise((r) => setTimeout(r, 10));
  const press = async (act, id) => { on.click({ target: { closest: () => ({ dataset: { act, id }, disabled: false }) } }); await rest(); return host.innerHTML; };
  const seen = {};
  const whole = (name, html, words) => check(name + " is drawn", () => {
    seen[name] = html;
    assert.ok(!/undefined|\[object|mbr\.|cb2\.|NaN/.test(html), (html.match(/.{30}(undefined|\[object|mbr\.|cb2\.|NaN).{30}/) || [""])[0]);
    words.forEach((w) => assert.ok(html.includes(w), w));
    assert.equal((html.match(/<section/g) || []).length, (html.match(/<\/section>/g) || []).length);
    assert.equal((html.match(/<div/g) || []).length, (html.match(/<\/div>/g) || []).length, "every box is closed");
  });
  win.JavisMemberBrain.render(host); await rest();
  whole("the chatbots", host.innerHTML, ["Chatbot của bộ não", "Chủ máy giữ", "1 chờ cho phép", 'data-brain="1"', "Thêm chatbot"]);
  check("a name from the server is text", () => assert.ok(!host.innerHTML.includes(EVIL) && host.innerHTML.includes("&lt;img")));
  check("a bot the owner keeps has nothing to press", () => assert.ok(!host.innerHTML.includes('data-id="b2"')));
  whole("a bot", await press("bot", "b1"), ["Nhóm mới", "Nhóm cũ", "Chờ bạn cho phép", "Đọc tài liệu", "Xoá chatbot", 'type="time"']);
  whole("deleting", await press("ask"), ["Giữ lại", 'data-act="delete" data-id="b1"']);
  whole("trying", await press("try"), ["Tin của khách", "Không có gì được gửi ra ngoài"]);
  await press("close");
  whole("the history", await press("log"), ["giá?", "100k", "3 lần", "khách chưa nhận câu trả lời"]);
  await press("close"); await press("close");
  whole("a new bot", await press("bot"), ["Chọn cộng sự", "Lưu chatbot rồi chọn ở đây"]);
  check("a new bot with no name is not sent", () => assert.equal(sent.length, 0));
  await press("save");
  check("and says why", () => { assert.equal(sent.length, 0); assert.ok(host.innerHTML.includes("Đặt tên cho chatbot.")); });
  whole("the bot accounts", await press("tab", "channels"), ["Bot shop", "Đang nghỉ", "Thêm tài khoản bot"]);
  whole("an account", await press("account", "acc"), ["Đổi token", 'type="text" data-secret', "Xoá tài khoản"]);
  await press("close");
  whole("a new account", await press("account"), ["Telegram", "Slack", "Token của bot"]);
  whole("the apps", await press("tab", "apps"), ["Ứng dụng của bộ não", "Đang chạy", "Đang nghỉ", "Chỉ dùng trong bộ não này"]);
  whole("the services", await press("addapp"), ["Cloudflare", "DNS"]);
  whole("a new app", await press("service", "cloudflare"), ["API token", "data-secret", "Cách lấy khoá", "Xem và ghi nháp"]);
  await press("close"); await press("close");
  whole("an app", await press("app", "c1"), ["Đã lưu, để trống là giữ nguyên", "Gỡ ứng dụng", "Kiểm tra kết nối"]);
  whole("the brain", await press("tab", "brain"), ["Cài đặt bộ não", "Đang có 12 ghi nhớ"]);
  await press("memories");
  check("a switch sends one thing about this brain", () => assert.deepEqual(sent.pop(), ["/me/brain/settings", { brain: "/b/Shop", keeps_memories: false }]));
  lang = "en"; on["javis:i18n"]();
  whole("the brain in English", host.innerHTML, ["Brain settings", "Channels"]);
  if (failed) { console.error(`\n${failed} FAILED`); process.exit(1); }
  console.log("\nALL OK");
})();
