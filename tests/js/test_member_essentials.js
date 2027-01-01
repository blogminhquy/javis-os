/* Member essentials (2026-12-17): the history column, the bell, the app version and the dashboard language for a
   signed-in account that is not the owner, all over its own routes.

       node tests/js/test_member_essentials.js

   - notifications.js and bell-panel.js run for real on a minimal fake page as a member: they read /me/inbox, mark read
     through /me/inbox/read (one, all, the chat on screen), react to the socket's "inbox" frame, and never ask the
     owner's /inbox, /notifications or push routes. The ... menu holds "mark read" only.
   - app.js reads one chat through /me/sessions for a member and /sessions for the owner (_urlPhien, run in a vm).
   - fetch-gop.js on a member's page sends no POST /batch and records nothing, even with the owner's list stored.
   - sessions-ui.js points the history column at /me/sessions with the owner-only parts left out, and always draws New
     chat (the column template holds it before the list is asked for, so a failed list keeps it).
   - console.js: a member's saved page it cannot open lands on Chat; task and Inbox links stop at the "only the owner"
     line; its language comes from /me/prefs and saves there. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const VI = JSON.parse(read("i18n/vi.json"));

let failed = 0;
const pending = [];
function check(name, fn) {
  try {
    const r = fn();
    if (r && typeof r.then === "function") {
      pending.push(r.then(() => console.log("ok   " + name), (e) => { console.error("FAIL " + name + ": " + e.message); failed++; }));
      return;
    }
    console.log("ok   " + name);
  } catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}
const tick = () => new Promise((r) => setTimeout(r, 20));

// ---- 1. The member bell, run for real ----
function memberBell() {
  const els = {};
  const el = (id) => els[id] || (els[id] = {
    id, hidden: false, innerHTML: "", textContent: "", disabled: false, dataset: {}, className: "", _h: {},
    classList: { toggle() {}, add() {}, remove() {} }, addEventListener(ev, fn) { (this._h[ev] = this._h[ev] || []).push(fn); },
    setAttribute() {}, querySelector: () => null, querySelectorAll: () => [],
  });
  const store = {};
  const sent = [];
  let items = [
    { id: "a1", kind: "report", title: "Named in Team X", body: "x", ts: 2, read: false, session_id: "s-own" },
    { id: "a2", kind: "report", title: "Second notice", body: "y", ts: 1, read: false, session_id: "" },
  ];
  const opened = [];
  const win = {
    document: { readyState: "complete", hidden: false, getElementById: el, addEventListener() {} },
    localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    location: { search: "", pathname: "/", origin: "http://x" }, history: { replaceState() {} },
    addEventListener() {}, setTimeout, clearTimeout, Promise, JSON, Date, Math, URL, URLSearchParams, Set, Array, Object, String, Number,
    CustomEvent: function () {}, dispatchEvent() {},
    t: (k, p) => { let s = VI[k] || k; if (p) Object.keys(p).forEach((n) => { s = s.replace("{" + n + "}", p[n]); }); return s; },
    ic: (n) => '<svg data-ic="' + n + '"></svg>',
    JavisAccount: { member: () => true },
    JavisSessions: { open: (id) => opened.push(id) },
    JavisPush: { batDuoc: () => true, dangBat: () => Promise.resolve(false), thietBi: () => Promise.resolve([]) },
    fetch: (url, opt) => {
      sent.push([url, opt && opt.body]);
      let d = {};
      if (url.startsWith("/me/inbox?")) d = { items, unread: items.filter((x) => !x.read).length };
      else if (url === "/me/inbox/read") {
        const b = JSON.parse((opt && opt.body) || "{}");
        items.forEach((x) => { if (b.all || b.id === x.id || (b.session_id && x.session_id === b.session_id)) x.read = true; });
        d = { ok: true, unread: items.filter((x) => !x.read).length };
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve(d) });
    },
  };
  win.window = win;
  vm.createContext(win);
  vm.runInContext(read("bell-panel.js"), win);
  vm.runInContext(read("notifications.js"), win);
  return { win, el, sent, opened };
}

check("member bell: its own items over /me/inbox, nothing of the owner's routes", async () => {
  const b = memberBell();
  await tick();
  const urls = b.sent.map(([u]) => u);
  assert.ok(urls.includes("/me/inbox?limit=40"), urls.join(","));
  assert.ok(!urls.some((u) => /^\/(inbox|notifications|push)/.test(u)), urls.join(","));
  assert.ok(b.el("notificationTrigger")._h.click, "the bell opens for a member");
  const h = b.el("notificationList").innerHTML;
  assert.ok(h.includes("Named in Team X") && h.includes("Second notice"), h.slice(0, 200));
  assert.equal(b.el("notificationBadge").textContent, "2");
});

check("member bell: the ... menu holds mark read only; read one, read all, the chat on screen", async () => {
  const b = memberBell();
  await tick();
  const panel = b.el("notificationPanel");
  const click = (target) => panel._h.click.forEach((fn) => fn({ target, stopPropagation() {} }));
  // Open the ... of a1, then read the menu it draws.
  const row = { dataset: { row: "inbox:a1" } };
  click({ closest: (sel) => (sel === "[data-row]" ? row : sel === "[data-noti-more]" ? {} : null) });
  const h = b.el("notificationList").innerHTML;
  const pop = h.slice(h.indexOf('class="noti-pop"'));
  assert.ok(pop.includes('data-pa="read"') && !pop.includes('data-pa="delete"') && !pop.includes('data-pa="needed"'), pop.slice(0, 300));
  assert.ok(!h.includes("data-noti-go"), "no owner-style main button on a member's notice");
  click({ closest: (sel) => (sel === "[data-row]" ? row : sel === "[data-pa]" ? { dataset: { pa: "read" } } : null) });
  await tick();
  assert.ok(b.sent.some(([u, body]) => u === "/me/inbox/read" && body === '{"ids":["a1"]}'));
  b.win.JavisInbox.docPhien("s-own");
  await tick();
  b.el("notificationReadAll")._h.click.forEach((f) => f());
  await tick();
  assert.ok(b.sent.some(([u, body]) => u === "/me/inbox/read" && String(body).includes('"all":true')));
  assert.ok(!b.sent.some(([u]) => u === "/inbox/read"), "never the owner's read route");
});

check("member bell: a press opens its own chat; the socket's inbox frame refreshes through /me/inbox", async () => {
  const b = memberBell();
  await tick();
  const panel = b.el("notificationPanel");
  panel._h.click.forEach((fn) => fn({ target: { closest: (sel) => (sel === "[data-row]" ? { dataset: { row: "inbox:a1" } } : null) }, stopPropagation() {} }));
  await tick();
  assert.deepEqual(b.opened, ["s-own"]);
  const before = b.sent.filter(([u]) => u === "/me/inbox?limit=40").length;
  b.win.JavisInbox.refresh();
  await tick();
  assert.equal(b.sent.filter(([u]) => u === "/me/inbox?limit=40").length, before + 1);
  // app.js routes the frame to that refresh (or to docPhien for the chat on screen).
  const app = read("app.js");
  assert.ok(/if \(data\.type === "inbox"\) \{[\s\S]{0,600}window\.JavisInbox\.refresh\(\);/.test(app));
});

// ---- 2. app.js: one chat's routes ----
check("app.js reads a member's chat through /me/sessions, the owner's through /sessions", () => {
  const app = read("app.js");
  const src = app.slice(app.indexOf("function _urlPhien(id) {"));
  const fn = src.slice(0, src.indexOf("\n}\n") + 3);
  for (const [win, want] of [[{ JavisAccount: { member: () => true } }, "/me/sessions/a%20b?limit=30&tools=0"],
    [{ JavisAccount: { member: () => false } }, "/sessions/a%20b?limit=30&tools=0"], [undefined, "/sessions/a%20b?limit=30&tools=0"]]) {
    const ctx = { encodeURIComponent, TIN_MOI_LUOT: 30 };
    if (win) ctx.window = win;
    vm.createContext(ctx);
    vm.runInContext(fn + "; this.out = _urlPhien('a b');", ctx);
    assert.equal(ctx.out, want);
  }
  const M = '${(typeof window !== "undefined" && window.JavisAccount && window.JavisAccount.member() ? "/me" : "")}';
  assert.ok(app.includes("const u = `" + M + "/sessions/${encodeURIComponent(st.sid)}/messages?limit="), "older messages");
  assert.ok(app.includes("await fetch(`" + M + "/sessions/${encodeURIComponent(sid)}?limit=1`)"), "the stale check");
});

// ---- 3. fetch-gop.js: no POST /batch on a member's page ----
function batchPage(member) {
  const sent = [];
  const store = { "javis.batch.boot": JSON.stringify(["/settings", "/agents", "/skills"]) };
  const win = {
    fetch: (url, opt) => { sent.push([String(url), opt && opt.method]); return Promise.resolve({ ok: true, status: 200, headers: { get: () => "" }, json: () => Promise.resolve({}), text: () => Promise.resolve(""), clone() { return this; } }); },
    localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    location: { origin: "http://x", href: "http://x/" },
    document: { getElementById: (id) => (id === "javis-fresh" ? { textContent: JSON.stringify(member ? { member: true } : {}) } : null), createElement: () => ({}) },
    setTimeout, clearTimeout, Promise, JSON, Date, Math, URL, Object, Array, String, Response: function () {},
    addEventListener() {}, dispatchEvent() {}, Event: function () {}, CustomEvent: function () {},
  };
  win.window = win;
  vm.createContext(win);
  vm.runInContext(read("fetch-gop.js"), win);
  return { win, sent, store };
}
check("fetch-gop.js: a member's page sends no POST /batch and keeps the owner's stored list", async () => {
  const m = batchPage(true);
  m.win.JavisFetchGop.visit("chat", { sid: "x" });
  await tick();
  assert.ok(!m.sent.some(([u]) => u === "/batch"), JSON.stringify(m.sent));
  assert.equal(m.store["javis.batch.boot"], JSON.stringify(["/settings", "/agents", "/skills"]));
  const o = batchPage(false);
  await tick();
  assert.ok(o.sent.some(([u, meth]) => u === "/batch" && meth === "POST"), "the owner's page still batches");
});

check("push.js: no presence report on a member's page (sendBeacon passes the fetch net)", () => {
  const p = read("push.js");
  assert.ok(/function startPresence\(\) \{\s+\/\/[^\n]*\n\s+if \(window\.JavisAccount && window\.JavisAccount\.member\(\)\) return;/.test(p));
});

// ---- 3b. account-mode.js: a page drawn as the wrong account reloads once ----
const A = require("../../dashboard/account-mode.js");
check("needsReload: only a real answer that differs from the page's hint", () => {
  assert.equal(A.needsReload(true, null), false, "no answer: never");
  assert.equal(A.needsReload(true, { authed: true, user: "lan" }), false);
  assert.equal(A.needsReload(false, { authed: true, user: "owner" }), false);
  assert.equal(A.needsReload(true, { authed: true, user: "owner" }), true, "member page, owner signed in");
  assert.equal(A.needsReload(false, { authed: true, user: "lan" }), true, "owner page (offline copy), member signed in");
});
function modePage(hint, answers, typed) {
  const timers = [], reloads = [], store = {};
  let calls = 0;
  const win = {
    location: { href: "http://h/", origin: "http://h", reload: () => reloads.push(1) },
    fetch: () => { const a = answers[Math.min(calls++, answers.length - 1)]; return a ? Promise.resolve({ ok: true, json: () => Promise.resolve(a) }) : Promise.reject(new TypeError("down")); },
  };
  const ctx = {
    window: win, URL, Promise, JSON, String, Number, Date, Math, location: win.location,
    setTimeout: (fn) => timers.push(fn),
    sessionStorage: { getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = String(v); } },
    Response: class { constructor(b, i) { this.status = i.status; } },
    document: {
      getElementById: (id) => (id === "javis-fresh" ? { textContent: JSON.stringify(hint ? { member: true } : {}) }
        : id === "chatInput" && typed ? { value: typed } : null),
      documentElement: { classList: { toggle() {} } },
    },
  };
  win.window = win;
  vm.createContext(ctx);
  vm.runInContext(read("account-mode.js").replace('typeof window !== "undefined" ? window : null', "window"), ctx);
  return { win, timers, reloads, calls: () => calls, store };
}
check("first /auth/status read fails: asked again later, and a mismatch reloads once", async () => {
  // An owner page (the offline copy) while a member is signed in: down, down, then the real answer.
  const p = modePage(false, [null, null, { authed: true, user: "lan" }]);
  await p.win.JavisAccount.ready;
  await tick();
  assert.equal(p.reloads.length, 0, "no answer yet: no reload");
  assert.equal(p.timers.length, 1, "a retry is scheduled");
  p.timers.shift()();
  await tick();
  assert.equal(p.reloads.length, 0);
  p.timers.shift()();
  await tick();
  assert.equal(p.reloads.length, 1, "the real mode differs: one reload");
  // The same page again within the minute does not loop.
  const q = modePage(false, [{ authed: true, user: "lan" }]);
  q.store["javis.account.reloaded"] = String(Date.now());
  Object.assign(q.store, p.store);
  const st = await q.win.JavisAccount.ready;
  assert.equal(q.reloads.length, 0, "already reloaded a moment ago");
  assert.equal(st.member, true, "then it simply follows the real answer");
});
check("a mismatch while the chat box holds unsent text: no reload, the real mode applies", async () => {
  const p = modePage(false, [null, { authed: true, user: "lan" }], "half a sentence");
  await p.win.JavisAccount.ready;
  p.timers.shift()();
  await tick();
  assert.equal(p.reloads.length, 0, "unsent text is never lost to a reload");
  assert.equal(p.win.JavisAccount.member(), true);
});
check("a matching answer after a failed read: no reload, the page keeps its mode", async () => {
  const p = modePage(true, [null, { authed: true, user: "lan" }]);
  await p.win.JavisAccount.ready;
  p.timers.shift()();
  await tick();
  assert.equal(p.reloads.length, 0);
  assert.equal(p.win.JavisAccount.member(), true);
});

// ---- 4. sessions-ui.js: the history column over the member routes ----
check("sessions-ui.js: member list, rename, delete over /me/sessions; owner-only parts left out", () => {
  const s = read("sessions-ui.js");
  const M = "(window.JavisAccount && window.JavisAccount.member())";
  assert.ok(s.includes('function sessUrl(id) { return (' + M + ' ? "/me/sessions/" : "/sessions/") + encodeURIComponent(id); }'));
  assert.ok(s.includes('await fetch("/me/sessions?brain=" + encodeURIComponent(b) + "&channel=" + encodeURIComponent(kenh || "web") +'), "the list");
  assert.ok(s.includes('fetch(sessUrl(s.id) + "/delete", { method: "POST" })'), "delete");
  assert.equal(s.split('fetch(sessUrl(s.id) + "/rename", { method: "POST", body: fd })').length - 1, 2, "rename from the menu and in the row");
  assert.ok(s.includes("function projectsOnFor(channel) { return !" + M + " &&"), "no projects");
  assert.ok(s.includes("async function loadProjects() {\n    if (" + M + ") return;"), "no /projects read");
  assert.ok(s.includes('fetch(sessUrl(sid) + "/read", { method: "POST" })'), "its own read mark (2026-12-31)");
  assert.ok(s.includes("if (" + M + ') return smItem("rename", "pencil", "sess.rename") + smSep() + smItem("delete", "trash-2", "common.delete", { danger: true });'),
    "the row menu: rename and delete");
  assert.ok(s.includes("var gonNhe = !!o.chiHoiThoai || " + M + ";"), "the compact column: no Files tab");
  assert.ok(s.includes('? "/me/chat-search?q=" : "/sessions/search?q=")'), "its own search route (2026-12-31)");
  assert.ok(s.includes("if (!" + M + " && window.JavisGithubRepos"), "no GitHub icons");
  assert.ok(s.includes("if " + M + ' html = "";'), "no file drawer or share button in the title bar");
});
check("sessions-ui.js: a member's list follows the server's cursor past any count (load more reaches every chat)", async () => {
  const s = read("sessions-ui.js");
  const a = s.indexOf("  var cached = null;   // {brain, project, kenh, arch");
  const block = s.slice(a, s.indexOf("  /** Gắn cột lịch sử vào một khung.", a));
  const all = []; for (let i = 0; i < 250; i++) all.push({ id: "c" + String(i).padStart(3, "0") });
  const asked = [];
  const fetch = (url) => {
    asked.push(url);
    const u = new URL(url, "http://h");
    const lim = Number(u.searchParams.get("limit")), before = u.searchParams.get("before_id");
    const start = before ? all.findIndex((x) => x.id === before) + 1 : 0;
    const rows = all.slice(start, start + lim);
    const more = start + lim < all.length;
    return Promise.resolve({ json: () => Promise.resolve({ sessions: rows, has_more: more,
      next: more ? { before_ts: 1, before_id: rows[rows.length - 1].id } : null }) });
  };
  const run = new Function("fetch", "window",
    "var kenhLoc = '', PAGE = 20, shown = 220; function brain() { return 'brain'; } function listProject() { return ''; }\n" +
    "function chanQuery() { return ''; }\n" + block + "\nreturn fetchList;")(fetch, { JavisAccount: { member: () => true } });
  const c = await run();
  assert.equal(c.items.length, 221, "what it shows plus one, past the old 200 cap");
  assert.deepEqual(c.items.slice(-2).map((x) => x.id), ["c219", "c220"], "in order, no gap or repeat");
  assert.ok(asked.length === 3 && asked.every((u) => u.startsWith("/me/sessions?brain=brain&channel=web&limit=")), asked.join(" "));
  assert.ok(asked[1].includes("&before_id=c099") && asked[2].includes("&before_id=c199"), "the cursor of each page");
});
check("New chat: always drawn for a member, before and whatever the list answers", () => {
  const s = read("sessions-ui.js");
  const mount = s.slice(s.indexOf("  function mount(container, opts) {"), s.indexOf("  function chatSearchAttrs()"));
  const gon = mount.slice(mount.indexOf("if (gonNhe) {"), mount.indexOf("side.classList.remove(\"cside-gon\")"));
  assert.ok(gon.indexOf('<button class="cside-new"') >= 0 && gon.indexOf('<button class="cside-new"') < gon.indexOf("loadList();"),
    "the template holds New chat before the list is asked for");
  assert.ok(/listEl\.innerHTML = '<div class="cside-empty">' \+ esc\(window\.t\("sess\.load_err"\)\)/.test(s), "a failed list only fills the list");
  assert.ok(/if \(window\.JavisSessions\) window\.JavisSessions\.new\(\);/.test(s), "New chat clears to a fresh chat (id minted on send)");
  const css = read("console.css");
  [".cside-new", "#chatPageSide", ".cp-side-toggle", "#resetBtn"].forEach((x) => assert.ok(!css.includes(".is-member " + x), x));
});

// ---- 5. console.js ----
check("console.js: saved page, task and Inbox links, and the member's language", () => {
  const c = read("console.js");
  assert.ok(c.includes('if ((resolved === "chat" || resolved === "workspace") && pageOpen(resolved)) id = resolved;'),
    "a saved page a member cannot open lands on Chat");
  assert.ok(/Alpine\.store\("nav"\)\.go\("tasks"\);\s+if \(isMember\(\)\) return false;/.test(c), "task link");
  assert.ok(/Alpine\.store\("nav"\)\.go\("conversations"\);\s+if \(isMember\(\)\) return false;/.test(c), "Inbox link");
  const ml = c.slice(c.indexOf("  function memberLang(me) {"), c.indexOf("  // The box that orders the menu"));
  assert.ok(ml.includes("I.init(mine)") && ml.includes("await I.init(pick)") && ml.includes('fetch("/me/prefs", { method: "POST"')
    && ml.includes("JSON.stringify({ ui_lang: pick })"));
  assert.ok(!/I\.setLang\(/.test(ml.replace(/\/\/[^\n]*/g, "")), "never the browser's shared language key (the owner's on a shared device)");
  // JavisI18n.init applies a language without saving it; setLang is the one that saves (i18n/index.js).
  const i18n = read("i18n/index.js");
  const init = i18n.slice(i18n.indexOf("  function init(ma) {"), i18n.indexOf("  function _nenTaiLai()"));
  assert.ok(!init.includes("_ghi_luu(") && /function setLang\(ma\) \{\s+if \(!ma\) return Promise\.resolve\(_lang\);\s+_ghi_luu\(ma\);/.test(i18n));
  assert.ok(!ml.includes("saveSetting"), "never the owner's settings");
  assert.ok(c.includes("memberLang(me);"), "read at load with the menu order");
});

Promise.all(pending).then(() => {
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL PASS");
});
