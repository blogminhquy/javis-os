/* 2026-12-31: the Partners page of an account that is not the owner is the owner's own page (workspace.js), with the
   difference in one file (workspace-member.js). Before, accounts had a plain list of their own.

       node tests/js/test_workspace_member.js

   - rows / elsewhere: the server's one answer as the page keeps it; a brain it may not open holds nothing; a partner a
     Sub Brain reads from its main brain is not named twice;
   - cards: a partner it may only use shows what it is, never its instructions; a workflow its steps; text is escaped;
   - list, open and delete run for real (cut out of workspace.js) with an account signed in: only /me/ routes are asked,
     every write sends the concrete brain folder, a workflow opens no chat, the row menu offers only what the item allows;
   - no owner's page is changed: M() is null for the owner;
   - loaded before workspace.js in the same lazy group, member routes listed, words in both languages. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const W = require("../../dashboard/workspace-member.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");
const WS = read("workspace.js"), ST = read("studio.js"), MINE = read("workspace-member.js");

let failed = 0;
const jobs = [];
function check(name, fn) { jobs.push([name, fn]); }
const cut = (a, b) => { const i = WS.indexOf(a), j = WS.indexOf(b, i); assert.ok(i >= 0 && j > i, "cut " + a); return WS.slice(i, j); };

const ANSWER = { ok: true, brain_path: "/b/Lan", can: { agent: true, workflow: false }, agents: [
  { slug: "ban-hang", name: "Ban hang", unread: 2, last_chat_at: 50, running: false, inherited: true, home: "Shop" },
  { slug: "moi", name: "Moi", unread: 0, last_chat_at: 0, running: true, edit: true, delete: true, pending: true, home: "Lan" }],
  workflows: [{ slug: "chay", name: "Chay", status: "active" }, { slug: "nhap", name: "Nhap", status: "draft" },
    { slug: "cua-minh", name: "Cua minh", status: "draft", mine: true }] };

check("the list: unread and running marks by partner, active workflows and its own drafts", () => {
  const r = W.rows(ANSWER, "brain");
  assert.equal(r.brain, "/b/Lan");
  assert.deepEqual(r.un, { "ban-hang": { n: 2, last_at: 50 } });
  assert.deepEqual(r.jc, { moi: { chatting: true } });
  assert.deepEqual(r.workflows.map((w) => w.slug), ["chay", "cua-minh"]);
  assert.equal(r.can.agent, true);
});
check("a brain it may not open holds nothing; any other bad answer is an error the page can retry", () => {
  const r = W.rows({ ok: false, error: "no" }, "brain");
  assert.deepEqual([r.agents, r.workflows, r.can], [[], [], {}]);
  assert.throws(() => W.rows({ error: "server" }, "b"));
  assert.throws(() => W.rows(null, "b"));
});
check("partners of its other brains, the shared one once", () => {
  const all = { agents: [{ slug: "ban-hang", home: "Shop", brain_path: "/b/Shop", brain_ui: "brain" },
    { slug: "ban-hang", home: "Kho", brain_path: "/b/Kho", brain_ui: "path:/b/Kho" },      // another one, under the same file name
    { slug: "moi", home: "Kho", brain_path: "/b/Kho", brain_ui: "path:/b/Kho" }, { slug: "x", home: "Lan", brain_path: "/b/Lan", brain_ui: "path:/b/Lan" },
    { slug: "y", home: "Kho", brain_path: "/b/Kho", brain_ui: "" }] };
  assert.deepEqual(W.elsewhere(all, "/b/Lan", ANSWER.agents).map((x) => x.home + "/" + x.slug), ["Kho/ban-hang", "Kho/moi"]);
  assert.deepEqual(W.elsewhere(null, "/b/Lan", []), []);
});
check("the card of a partner it may only use: what it is, escaped, nothing else", () => {
  const h = W.cardHtml({ slug: "a", name: "<b>A</b>", role: "Tu van", tags: ["Sale"], skill_names: ["Bao gia"], prompt: "BI MAT" });
  assert.ok(h.includes("&lt;b&gt;A&lt;/b&gt;") && h.includes("Tu van") && h.includes("Sale") && h.includes("Bao gia"));
  assert.ok(!h.includes("BI MAT") && !h.includes("<b>A"));
});
check("a workflow: steps, and a partner only when the server named one", () => {
  const h = W.workflowHtml({ name: "Chot <i>", steps: [{ name: "Doc", agent: "ban-hang" }, { name: "", agent: "" }] }, (s) => ({ slug: s, name: "Ban hang" }));
  assert.equal(h.split('class="ws-who"').length - 1, 1);
  assert.ok(h.includes("ws.step_n") && h.includes("ws.member_wf_owner") && !h.includes("<i>"));
  assert.ok(W.workflowHtml({ name: "A", pending: true }, () => null).includes("ws.member_wf_pending"));
});

// ---- workspace.js with an account signed in -----------------------------------------------------------------------------
function page(extra) {
  const asked = [], sent = [], opened = [];
  const answer = (url) => {
    const p = url.split("?")[0];
    if (p === "/me/agents") return url.includes("brain=*") ? { agents: [] } : JSON.parse(JSON.stringify(ANSWER));
    if (p === "/me/sessions") return { sessions: (extra && extra.sessions) || [] };
    if (p === "/me/sessions/new") return { ok: true, id: "new1" };
    return { ok: true };
  };
  const fetch = async (url, o) => {
    asked.push((o && o.method || "GET") + " " + url.split("?")[0]);
    if (o && o.body) sent.push([url, JSON.parse(o.body)]);
    return { ok: true, json: async () => answer(url) };
  };
  const win = { JavisAccount: { member: () => !(extra && extra.owner), user: () => "lan" }, fetch };
  const mod = { exports: {} };
  vm.runInNewContext(MINE, { window: win, fetch, module: mod, encodeURIComponent, JSON, Object, Array, String });
  let cur = null;
  win.JavisSessions = { open: async (id) => { opened.push(id); cur = id; }, current: () => cur, new() { cur = null; }, blank() {} };
  const ctx = vm.createContext({ window: win, fetch, console, setTimeout, clearTimeout, encodeURIComponent, JSON, Promise, String, Array,
    document: { getElementById: () => null }, brain: () => "brain", confirm: () => true, active: true, opening: 0, ready: false, daTai: false,
    lanDung: 1, wantFresh: false, unreadSkip: () => "", sapXep: (x) => x, veDanhSach() {}, veTrai() {}, veKhoiDau() {}, veGiua() {}, vePhai() {},
    veLoi: (m) => { throw new Error("veLoi " + m); }, clearOpenError() {}, luuViTri() {}, ganCongHuong() {}, veBuoc() {}, chonSan() {},
    chonMacDinh() {}, phaiDaVeCho: () => true, conDangXem: () => true, t: (k) => k, esc: String, ic: () => "", dongMenu() {},
    nutMenu: (i, text, act) => "[" + act + "]", _phienGanNhat: {}, dangChon: () => null, chatReady(v) { ctx.ready = v; }, api: async () => { throw new Error("owner route"); },
    fd: (o) => o, loadResonance: async () => false, loadJobCounts: async () => false, loadUnread: async () => false, loadAcc() {},
    S: { loai: "agent", chon: {}, sessionCuaPhien: {}, agents: [], workflows: [], other: [], can: {}, meBrain: "" } });
  vm.runInContext([cut("  function M() {", "  function avatar("), cut("  function whose() {", "  function danhSach()"), cut("  function kenh(", "  function dangChon()"),
    cut("  var meAsked = 0", "  // ---------- what accounts made"), cut("  function veMenuGoc(", "  function gioTat("),
    cut("  async function pinMine(", "  async function datMeta("), cut("  async function xoaMuc(", "  // The settings form of an account"),
    cut("  function memberForm() {", "  // The default choice, settled"), cut("  async function moPhien(", "  async function chayQuyTrinh()")].join("\n"), ctx);
  return { ctx, asked, sent, opened };
}
check("the list, a chat and a delete ask only the account's own routes, with the brain's folder", async () => {
  const p = page();
  assert.equal(await p.ctx.taiDanhSach(), true);
  assert.equal(p.ctx.S.meBrain, "/b/Lan");
  const item = p.ctx.S.agents[0];
  assert.equal(p.ctx.kenh(item), "member-agent:ban-hang");
  assert.equal(await p.ctx.moPhien(item, false), true);
  assert.deepEqual(p.opened, ["new1"]);
  await p.ctx.pinMine(item, true);
  await p.ctx.xoaMuc(p.ctx.S.agents[1]);
  assert.ok(p.asked.every((x) => / \/me\//.test(x)), p.asked.join());
  assert.deepEqual(p.sent.map((x) => [x[0], x[1].brain]), [["/me/sessions/new", "/b/Lan"], ["/me/agents/pin", "/b/Lan"], ["/me/agents/delete", "/b/Lan"]]);
});
check("two lists on their way: the older answer never replaces the newer one", async () => {
  const p = page(), late = [];
  const M = p.ctx.window.JavisWorkspaceMember;
  M.load = () => new Promise((go) => late.push(go));
  const one = p.ctx.taiDanhSach(), two = p.ctx.taiDanhSach(), row = (slug) => ({ brain: "/b/Lan", can: {}, un: {}, jc: {}, agents: [{ slug }], workflows: [] });
  late[1](row("sau")); await two;
  late[0](row("truoc")); await one;
  assert.deepEqual(p.ctx.S.agents.map((a) => a.slug), ["sau"]);
});
check("a page drawn again for another brain keeps nothing of the last one, and offers no New before its list", () => {
  const frame = cut("  function render(el, opts) {", "// Ô tìm KHÔNG mở sẵn"), foot = cut('<div class="ws-left-foot">', "</button>");
  assert.ok(frame.includes('S.meBrain = ""; S.can = {};') && frame.indexOf("S.meBrain") < frame.indexOf("el.innerHTML"));
  assert.ok(foot.includes('id="wsNew"\' + (M() ? " hidden" : "") + \'>'), foot);
});
check("the owner's empty groups kept in this browser are not an account's", () => {
  const p = page(), src = cut("  var KHOA_NHOM_TRONG", "  function luuNhomTrong(");
  p.ctx.localStorage = { getItem: () => JSON.stringify({ "brain|agent": ["Nhom cua chu"] }) };
  vm.runInContext(src, p.ctx);
  assert.equal(p.ctx.docNhomTrong().length, 0);
  p.ctx.window.JavisAccount.member = () => false;
  assert.equal(p.ctx.docNhomTrong().length, 1);
});
check("its newest chat with the partner opens, not a new one", async () => {
  const p = page({ sessions: [{ id: "old1" }] });
  await p.ctx.taiDanhSach();
  await p.ctx.moPhien(p.ctx.S.agents[0], false);
  assert.deepEqual(p.opened, ["old1"]);
  assert.equal(p.sent.length, 0);
  assert.deepEqual(Object.keys(p.ctx._phienGanNhat), ["brain|member-agent:ban-hang|lan"], "remembered for this account only");
});
check("a workflow opens no chat and the box stays locked", async () => {
  const p = page();
  await p.ctx.taiDanhSach();
  p.ctx.S.loai = "workflow";
  const n = p.asked.length;
  assert.equal(await p.ctx.moPhien(p.ctx.S.workflows[0], false), true);
  assert.deepEqual([p.asked.length - n, p.opened.length, p.ctx.ready], [0, 0, false]);
});
check("the row menu: pin for all, edit and delete only where the server says so", async () => {
  const p = page();
  await p.ctx.taiDanhSach();
  const menu = (item) => { const m = { innerHTML: "", querySelector: () => ({}) }; p.ctx.veMenuGoc(item, m); return (m.innerHTML.match(/\[\w+\]/g) || []).join(""); };
  assert.equal(menu(p.ctx.S.agents[0]), "[ghim]");
  assert.equal(menu(p.ctx.S.agents[1]), "[ghim][sua][xoa]");
});
check("the owner's page is as it was: M() is null, its own channels, no whose", () => {
  const p = page({ owner: true });
  assert.equal(p.ctx.M(), null);
  assert.equal(p.ctx.kenh({ slug: "a" }), "agent:a");
  assert.equal(p.ctx.khoaGanNhat({ slug: "a" }), "brain|agent:a");
  assert.equal(p.ctx.memberForm(), undefined);
});
check("the settings form of an account: its own routes, no model, documents or picture upload", () => {
  assert.ok(ST.includes("const mem = opts.member;"));
  assert.ok(ST.includes('d = await mem.load(a ? a.slug : "")') && ST.includes("mem ? await mem.save({"));
  assert.ok(ST.includes('${mem ? "" : `<label for="agAssets">') && ST.includes('${mem ? `<div class="dim ag-member-note">'));
  assert.ok(ST.includes("look.eyeSize = avatar.eyeSize || 1;"), "back to the usual eye size is saved too");
  const css = read("console.css");
  assert.ok(/\.ws-onboard \{[^}]*justify-content: safe center/.test(css), "a long workflow keeps its top in reach");
  ["#wsImport", "#wsStore", "#wsFiles", "#wsAcc", ".ws-proj-host", '.ws-rtabs [data-rtab="viec"]', ".agent-editor .aa-upload"].forEach((s) =>
    assert.ok(css.includes(".is-member " + s), s));
});
check("loaded before workspace.js, for a member too; the old page is gone", () => {
  const lazy = JSON.parse(read("index.html").match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  const g = lazy.congviec.map((u) => u.split("?")[0]);
  assert.ok(g.indexOf("/static/workspace-member.js") >= 0 && g.indexOf("/static/workspace-member.js") < g.indexOf("/static/workspace.js"));
  const con = read("console.js");
  assert.ok(!/MEMBER_VIEWS = \{[^}]*workspace:/.test(con) && con.includes('if (id === "workspace") return renderWorkspace(el);'));
  assert.ok(!read("member-agents.js").includes("JavisMemberAgents"));
});
check("a notice of its chat with a partner opens that partner", () => {
  assert.ok(read("notifications.js").includes("if (item.session_id && !congSuCuaThu(item)) moPhien(item.session_id);"));
});
check("its routes are member routes, its picture comes from its own route", () => {
  const src = read("account-mode.js");
  ["GET /me/agents/get", "POST /me/agents/save", "POST /me/agents/pin", "GET /me/agents/avatar/{name}", "GET /me/chat-search",
    "POST /me/sessions/{session_id}/read"].forEach((r) => assert.ok(src.includes('"' + r + '"'), r));
  assert.ok(read("agent-avatar.js").includes("window.JavisAccount.member() ? '/me/agents/avatar/' : '/avatars/'"));
});
check("every word in both languages, no long dashes", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  const keys = new Set((MINE + WS + ST).match(/\bws\.(?:member_[a-z_]+|elsewhere)\b/g));
  assert.ok(keys.size >= 8, String(keys.size));
  keys.forEach((k) => assert.ok(vi[k] && en[k], k));
  assert.ok(!/[\u2013\u2014]/.test(MINE));
});

(async () => {
  for (const [name, fn] of jobs) {
    try { await fn(); console.log("ok   " + name); }
    catch (e) { console.error("FAIL " + name + ": " + (e.stack || e.message).split("\n").slice(0, 3).join(" | ")); failed++; }
  }
  console.log(failed ? "\n" + failed + " FAILED" : "\nALL PASS");
  process.exit(failed ? 1 : 0);
})();
