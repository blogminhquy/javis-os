/* Member essentials (2026-12-17): the history column, the bell, the app version and the dashboard language for a
   signed-in account that is not the owner, all over its own routes.

       node tests/js/test_member_essentials.js

   - notifications.js and bell-panel.js run for real on a minimal fake page as a member: they read /me/inbox, mark read
     through /me/inbox/read (one, all, the chat on screen), react to the socket's "inbox" frame, and never ask the
     owner's /inbox, /notifications or push routes. The ... menu holds "mark read" only.
   - app.js reads one chat through /me/sessions for a member and /sessions for the owner (_sessBase, run in a vm).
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
  assert.ok(b.sent.some(([u, body]) => u === "/me/inbox/read" && body === '{"id":"a1"}'));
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

// ---- 4. sessions-ui.js: the history column over the member routes ----
check("sessions-ui.js: member list, rename, delete over /me/sessions; owner-only parts left out", () => {
  const s = read("sessions-ui.js");
  const M = "(window.JavisAccount && window.JavisAccount.member())";
  assert.ok(s.includes('function sessUrl(id) { return (' + M + ' ? "/me/sessions/" : "/sessions/") + encodeURIComponent(id); }'));
  assert.ok(s.includes(M + ' ? await fetch("/me/sessions?brain=" + encodeURIComponent(b) + "&limit="'), "the list");
  assert.ok(s.includes('fetch(sessUrl(s.id) + "/delete", { method: "POST" })'), "delete");
  assert.equal(s.split('fetch(sessUrl(s.id) + "/rename", { method: "POST", body: fd })').length - 1, 2, "rename from the menu and in the row");
  assert.ok(s.includes("function projectsOnFor(channel) { return !" + M + " &&"), "no projects");
  assert.ok(s.includes("async function loadProjects() {\n    if (" + M + ") return;"), "no /projects read");
  assert.ok(s.includes("if (!sid || readTimers[sid] || " + M + ") return;"), "no unread marks");
  assert.ok(s.includes("if (" + M + ') return smItem("rename", "pencil", "sess.rename") + smSep() + smItem("delete", "trash-2", "common.delete", { danger: true });'),
    "the row menu: rename and delete");
  assert.ok(s.includes("var gonNhe = !!o.chiHoiThoai || " + M + ";"), "the compact column: no Files tab");
  assert.ok(s.includes("(" + M + " ? '' : '<input class=\"cside-search\""), "no search (an owner route)");
  assert.ok(s.includes("if (!" + M + " && window.JavisGithubRepos"), "no GitHub icons");
  assert.ok(s.includes("if " + M + ' html = "";'), "no file drawer or share button in the title bar");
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
  assert.ok(/Alpine\.store\("nav"\)\.go\("tasks"\);\s+if \(!pageOpen\("tasks"\)\) return false;/.test(c), "task link");
  assert.ok(/Alpine\.store\("nav"\)\.go\("conversations"\);[\s\S]{0,160}if \(!pageOpen\("conversations"\)\) return false;/.test(c), "Inbox link");
  const ml = c.slice(c.indexOf("  function memberLang(me) {"), c.indexOf("  // The box that orders the menu"));
  assert.ok(ml.includes("I.setLang(mine)") && ml.includes('fetch("/me/prefs", { method: "POST"') && ml.includes("JSON.stringify({ ui_lang: pick })"));
  assert.ok(!ml.includes("saveSetting"), "never the owner's settings");
  assert.ok(c.includes("memberLang(me);"), "read at load with the menu order");
});

Promise.all(pending).then(() => {
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL PASS");
});
