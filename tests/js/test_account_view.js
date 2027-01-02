/* Viewing Javis as another account, the page's part (2026-12-31; the server's is tests/python/test_account_view.py).

   Runs the real files in a small page model:
   - account-mode.js: every request and the chat socket of a view's page name the view; an owner's page is untouched;
     a page whose view is over, or that a view began over, loads again; what the server held back opens the sheet;
   - account-view.js: the way in and out (where it comes back to, never another site), the bar, the words of the sheet,
     and no sheet for a request nobody pressed for;
   - chat-cache.js: the viewer's own copies wait aside and come back, nobody else ever gets them, the page of a view
     starts empty and leaves nothing behind, and the notifications of this browser are left alone;
   - account-view.css: every full-screen layer of the dashboard starts under the bar.

    node tests/js/test_account_view.js
*/
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const A = require("../../dashboard/account-mode.js");
const V = require("../../dashboard/account-view.js");
const { browser, CHAT_TEXT, CHAT_ID, wait } = require("./test_sign_out_cleanup.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../..", f), "utf8");
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const VIEW = { id: "v-1", user: "an", name: "An", test: false, label: "Staff", from: "owner" };
const LANE = "c3".repeat(12), OTHER = "d4".repeat(12);          // as main._copies_code names an account

// A page: account-mode.js and account-view.js for real, a document that remembers what was put in it.
function page(o) {
  o = Object.assign({ view: VIEW, status: null, answers: {} }, o);
  const sent = [], nodes = [], docEvents = {}, session = new Map(o.session || []), went = [];
  const el = (tag) => {
    const kids = {}, attrs = {}, on = {};
    const n = { tag, innerHTML: "", className: "", disabled: false, attrs, on, setAttribute: (k, v) => { attrs[k] = v; }, getAttribute: (k) => (k in attrs ? attrs[k] : null),
      addEventListener: (e, f) => { on[e] = f; }, remove: () => { nodes.splice(nodes.indexOf(n), 1); }, focus() {},
      querySelector: (s) => (n.innerHTML.includes(s.slice(1)) ? (kids[s] = kids[s] || el(s)) : null) };
    return n;
  };
  const classes = new Set();
  const chatInput = el("textarea"); chatInput.value = o.typed || ""; chatInput.attrs.placeholder = "Say something";
  const body = { firstChild: null, insertBefore: (n) => nodes.push(n), appendChild: (n) => nodes.push(n) };
  const fresh = { version: "1", member: !!o.view, account: o.view ? LANE : "owner", view: o.view || undefined };
  const words = JSON.parse(read("dashboard/i18n/vi.json"));
  const ctx = {
    URL, Response, Headers, Request, Promise, JSON, Object, Array, String, Number, RegExp, Date, Math, console,
    setTimeout: (f, ms) => setTimeout(f, Math.min(ms || 0, 5)),
    location: { href: "https://j.example/", origin: "https://j.example", reload: () => went.push("reload") },
    history: { replaceState: (a, b, to) => went.push(to) },
    sessionStorage: { getItem: (k) => (session.has(k) ? session.get(k) : null), setItem: (k, v) => session.set(k, String(v)), removeItem: (k) => session.delete(k) },
    MutationObserver: class { constructor(f) { this.f = f; } observe(n) { n.seen = this.f; } },
    document: { getElementById: (id) => (id === "javis-fresh" ? { textContent: JSON.stringify(fresh) } : id === "chatInput" ? chatInput : null),
      documentElement: { classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)) } },
      addEventListener: (e, f) => { (docEvents[e] = docEvents[e] || []).push(f); }, removeEventListener() {}, createElement: el, body },
    addEventListener() {},
    t: (k, v) => String(words[k] || k).replace(/\{(\w+)\}/g, (m, x) => (v && x in v ? v[x] : m)),
    ic: (n) => "<svg " + n + ">",
    JavisToast: (m) => went.push("toast " + m),
    fetch: (url, init) => {
      const u = typeof url === "string" ? url : url.url, h = new Headers((init && init.headers) || (typeof url === "object" && url.headers) || {});
      sent.push({ url: u, method: (init && init.method) || "GET", view: h.get("X-Javis-View"), type: h.get("Content-Type"), body: init && init.body });
      const p = new URL(u, "https://j.example").pathname, a = p === "/auth/status" ? [200, o.status || { authed: true, user: o.view ? "an" : "owner", account: fresh.account, view: o.view || undefined }] : o.answers[p] || [200, { ok: true }];
      return Promise.resolve(new Response(JSON.stringify(a[1]), { status: a[0] }));
    },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  ctx.JavisNapCham = { cho: (g) => { if (g === "accountview" && !ctx.JavisAccountView) vm.runInContext(read("dashboard/account-view.js"), ctx); return Promise.resolve(true); } };
  vm.runInContext(read("dashboard/account-mode.js"), ctx);
  const fire = (e, ev) => (docEvents[e] || []).forEach((f) => f(ev || {}));
  return { ctx, sent, nodes, went, session, classes, chatInput, fire, press: () => fire("pointerdown"), ready: async () => { fire("DOMContentLoaded"); await wait(20); } };
}

test("every request of a view's page names the view, with the headers it had", async () => {
  const p = page();
  await p.ready();
  await p.ctx.fetch("/me/sessions?limit=1");
  await p.ctx.fetch("/me/prefs", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await p.ctx.fetch(new Request("https://j.example/me/tasks", { headers: { "X-Own": "1" } }));
  await p.ctx.fetch("https://elsewhere.example/x");
  const by = Object.fromEntries(p.sent.map((s) => [s.url.replace("https://j.example", ""), s]));
  assert.equal(by["/me/sessions?limit=1"].view, "v-1");
  assert.deepEqual([by["/me/prefs"].view, by["/me/prefs"].type, by["/me/prefs"].body, by["/me/prefs"].method], ["v-1", "application/json", "{}", "POST"]);
  assert.equal(by["/me/tasks"].view, "v-1");
  assert.equal(by["https://elsewhere.example/x"].view, null, "another site never hears of it");
  assert.ok(p.classes.has("is-viewing") && p.classes.has("is-member"));
});

test("the owner's own page is as it was: no name on a request, no bar, fetch not wrapped", async () => {
  const p = page({ view: null });
  await p.ready();
  await p.ctx.fetch("/settings");
  assert.equal(p.sent.find((s) => s.url === "/settings").view, null);
  assert.equal(p.ctx.JavisAccount.view(), null);
  assert.ok(!p.classes.has("is-viewing") && !p.nodes.length && !p.ctx.fetch.__memberGuard && !p.ctx.JavisAccountView);
});

test("the socket and the upload name the view too", () => {
  const src = read("dashboard/app.js"), lines = src.slice(src.indexOf("const WS_ORIGIN"), src.indexOf("let ws = null;"));
  const url = (view) => vm.runInNewContext("(() => {" + lines + "return WS_URL; })()", { location: { protocol: "https:", host: "j.example" }, window: { JavisAccount: { view: () => view } }, encodeURIComponent });
  assert.equal(url({ id: "a b" }), "wss://j.example/ws?view=a%20b");
  assert.equal(url(null), "wss://j.example/ws");
  const heads = [], said = [];
  class XHR { constructor() { this.upload = {}; } open() {} setRequestHeader(k, v) { heads.push([k, v]); } send() { this.status = 403; this.responseText = '{"blocked":"view"}'; setImmediate(() => this.onload()); } }
  const ctx = { module: { exports: {} }, window: { JavisAccount: { view: () => VIEW, answered: (b) => said.push(b) } }, setInterval, clearInterval, setTimeout, clearTimeout, Promise, Date, Error, JSON };
  vm.runInNewContext(read("dashboard/chat-upload.js"), ctx);
  return ctx.module.exports.send({}, null, { XHR }).then((r) => {
    assert.deepEqual([heads, said, r.status], [[["X-Javis-View", "v-1"]], [{ blocked: "view" }], 403].map((x) => JSON.parse(JSON.stringify(x))).map((x) => x));
  });
});

test("a page drawn for someone else than the browser now shows loads again, unsent words or not", async () => {
  const on = (view) => ({ authed: true, user: "x", account: "owner", view });
  assert.equal(A.otherView({ view: VIEW }, on(undefined)), true, "the view is over");
  assert.equal(A.otherView({}, on({ id: "v-2" })), true, "a view began over this page");
  assert.equal(A.otherView({ view: VIEW }, on({ id: "v-2" })), true, "another view of the same person");
  assert.equal(A.otherView({ view: VIEW }, on({ id: "v-1" })), false);
  assert.equal(A.otherView({}, on(undefined)), false);
  assert.equal(A.otherView({ view: VIEW }, { authed: false }), false, "signed out: the sign-in form is over the page");
  assert.equal(A.otherView({ view: VIEW }, null), false);
  const over = page({ status: { authed: true, user: "owner", account: "owner" }, typed: "half a sentence" });
  await over.ready();
  assert.deepEqual(over.went, ["reload"]);
  const stale = page({ answers: { "/me/tasks": [409, { blocked: "view_changed" }] } });
  await stale.ready();
  await stale.ctx.fetch("/me/tasks"); await wait(20);
  assert.deepEqual(stale.went, ["reload"]);
  assert.match(read("dashboard/app.js"), /if \(s && s\.authed && window\.JavisAccount\?\.check\) window\.JavisAccount\.check\(s\);/, "asked after a refused socket");
});

test("the bar: whose screen, the group, one way out, and the chat box says whose chat is tried", async () => {
  const p = page({ view: Object.assign({}, VIEW, { name: "An Trần" }), session: [["javis.view.back", '{"back":"/#p=ext:pack&at=person%3Dan","test":"","short":"An"}']] });
  p.chatInput.attrs.placeholder = "Bạn muốn tôi làm điều gì?";
  await p.ready();
  const bar = p.nodes[0];
  assert.equal(bar.className, "view-bar");
  assert.ok(bar.innerHTML.includes("Đang xem như <b>An Trần</b>") && bar.innerHTML.includes("<span>Staff</span>") && bar.innerHTML.includes("Về màn hình của tôi") && bar.innerHTML.includes("Thoát"));
  assert.equal(p.chatInput.attrs.placeholder, "Chat thử như An");
  p.chatInput.setAttribute("placeholder", "Hỏi Javis"); p.chatInput.seen();
  assert.equal(p.chatInput.attrs.placeholder, "Hỏi Javis", "a page's own words for another box stay");
  bar.querySelector(".view-out").onclick.call({}); await wait(20);
  assert.equal(p.sent.at(-1).url, "/view/stop");
  assert.deepEqual(p.went, ["/#p=ext:pack&at=person%3Dan", "reload"]);
  assert.equal(p.session.has("javis.view.back"), false);
});

test("a name is shown as written, never run", async () => {
  const p = page({ view: Object.assign({}, VIEW, { name: "<img src=x onerror=1>", label: '"><script>' }) });
  await p.ready();
  assert.ok(!/<img|<script/.test(p.nodes[0].innerHTML) && p.nodes[0].innerHTML.includes("&lt;img"));
});

test("a press that is held back opens the sheet; a request the page sent by itself says nothing", async () => {
  const p = page({ answers: { "/me/prefs": [403, { blocked: "view", why: "shared" }] }, session: [["javis.view.back", '{"back":"/","test":"/#p=ext:pack&at=test%3Dstaff"}']] });
  await p.ready();
  await p.ctx.fetch("/me/prefs", { method: "POST" }); await wait(20);
  assert.equal(p.nodes.length, 1, "only the bar");
  p.press();
  await p.ctx.fetch("/me/prefs", { method: "POST" }); await wait(20);
  await p.ctx.fetch("/me/prefs", { method: "POST" }); await wait(20);
  assert.equal(p.nodes.length, 2, "one sheet, however many answers");
  const sheet = p.nodes[1];
  assert.ok(sheet.innerHTML.includes("Chưa có gì thay đổi") && sheet.innerHTML.includes("Bạn đang xem như An") && sheet.innerHTML.includes("Bấm thật bằng Người thử"));
  assert.ok(p.classes.has("view-held"), "the page's own notice is not drawn under it");
  sheet.querySelector(".view-ok").onclick();
  p.ctx.JavisAccount.answered({ blocked: "view", why: "shared" }, true); await wait(20);
  assert.equal(p.nodes.length, 2, "a plugin's page says itself that somebody pressed");
  p.nodes[1].querySelector(".view-ok").onclick();
  assert.ok(p.nodes.length === 1 && !p.classes.has("view-held"));
  p.press();
  await p.ctx.fetch("/me/prefs", { method: "POST" }); await wait(20);
  p.nodes[1].querySelector(".view-try").onclick.call({}); await wait(20);
  assert.deepEqual(p.went, ["/#p=ext:pack&at=test%3Dstaff", "reload"], "the second button leaves for the test account");
});

test("the words of the sheet: a person's things, and why a test account is held back", async () => {
  assert.deepEqual(V.words(VIEW, { why: "customer" }), { key: "view.held_person", vars: { name: "An" } });
  const t = { test: true, name: "Test" };
  assert.deepEqual(["customer", "key", "shared", undefined].map((why) => V.words(t, { why }).key),
    ["view.held_customer", "view.held_key", "view.held_shared", "view.held_shared"]);
  const p = page({ view: Object.assign({}, VIEW, { test: true }), answers: { "/me/password": [403, { blocked: "view", why: "key" }] }, session: [["javis.view.back", '{"test":"/x"}']] });
  await p.ready(); p.press();
  await p.ctx.fetch("/me/password", { method: "POST" }); await wait(20);
  assert.ok(!p.nodes[1].innerHTML.includes("view-try"), "a test account has nothing further to try");
});

test("the way in keeps where to come back to, and only an address of this Javis", async () => {
  assert.equal(V.place("/#p=ext:pack&at=person%3Dan"), "/#p=ext:pack&at=person%3Dan");
  for (const bad of ["https://x.example/", "//x.example", "/\\x.example", "javascript:alert(1)", "", null, "/a b"]) assert.equal(V.place(bad), "", String(bad));
  const p = page({ view: null, answers: { "/view/start": [200, { ok: true, view: VIEW }] } });
  await p.ready();
  await p.ctx.JavisAccount.viewAs("an", { label: "Staff", back: "/#p=ext:pack", test: "//evil.example" });
  const sent = p.sent.at(-1);
  assert.deepEqual([sent.url, sent.method, JSON.parse(sent.body)], ["/view/start", "POST", { user_id: "an", label: "Staff" }]);
  assert.deepEqual(JSON.parse(p.session.get("javis.view.back")), { back: "/#p=ext:pack", test: "", short: "" });
  assert.deepEqual(p.went, ["/", "reload"]);
  const no = page({ view: null, answers: { "/view/start": [404, { error: "no such person" }] } });
  await no.ready();
  await no.ctx.JavisAccount.viewAs("x");
  assert.deepEqual([no.went, no.session.size], [["toast no such person"], 0], "refused: nothing changes, and it says why");
});

// ── the copies this browser keeps ──
const keys = (b) => Array.from(b.local.keys()).sort();
const at = (from) => ({ id: "v", from });
const mine = (b) => b.local.get("javis.session.v1") || "";

test("the viewer's own copies wait aside while a view is open, and are back on their next own page", async () => {
  const w = { subscribed: true };
  const b = browser({ getRegistration: async () => ({ pushManager: { getSubscription: async () => ({ unsubscribe: async () => { w.subscribed = false; } }) }, getNotifications: async () => [] }) });
  const own = b.tab();
  await own.chat(CHAT_TEXT);
  const before = mine(b), all = keys(b).filter((k) => k !== "javis.signout");
  assert.ok(before.includes(CHAT_TEXT));
  own.session.set("javis.view.back", "{}");
  const v = b.tab({ account: LANE, view: at("owner"), session: own.session });
  await wait(30);
  assert.equal(mine(b), "", "the page of the view draws nothing of the viewer's");
  assert.equal(b.kept.size, 0);
  assert.equal(own.reloads, 1, "the viewer's other tab stops and loads again, as the view");
  assert.equal(own.session.get("javis.view.back"), "{}", "where to come back to stays in the tab");
  await v.chat("a test question");
  assert.ok(mine(b).includes("a test question"));
  b.tab({ account: LANE, view: at("owner"), session: own.session });
  assert.ok(mine(b).includes("a test question"), "a reload inside the view keeps the view's own");
  // From one view straight to another.
  b.tab({ account: OTHER, view: at("owner") });
  await wait(30);
  assert.equal(mine(b), "");
  b.tab();
  await wait(30);
  assert.equal(mine(b), before, "back on the own page: the open chat is there");
  assert.deepEqual(keys(b).filter((k) => k !== "javis.signout"), all, "and nothing of a view is left, nor the parcel");
  assert.equal(JSON.stringify(Array.from(b.kept.values())).includes("a test question"), false);
  assert.equal(w.subscribed, true, "this browser was the viewer's all along: its notifications go on");
});

test("nobody else ever gets what was put aside", async () => {
  const b = browser();
  await b.tab().chat(CHAT_TEXT);
  b.tab({ account: LANE, view: at("owner") });
  await wait(30);
  assert.ok((b.local.get("javis.aside") || "").includes(CHAT_TEXT));
  b.tab({ account: OTHER });                                    // the session ended and another person signed in
  await wait(30);
  assert.deepEqual(b.leftovers(), [], "gone from the browser");
  b.tab();
  await wait(30);
  assert.equal(mine(b), "", "and it does not come back later");
  // Another person's view page, opened over the owner's copies: not theirs to put aside.
  const c = browser();
  await c.tab().chat(CHAT_TEXT);
  c.tab({ account: LANE, view: at(OTHER) });
  await wait(30);
  assert.deepEqual(c.leftovers(), []);
});

test("signing out takes the parcel too, and a full storage only loses the copies", async () => {
  const b = browser();
  await b.tab().chat(CHAT_TEXT);
  const v = b.tab({ account: LANE, view: at("owner") });
  await v.ctx.JavisChatCache.leave();
  assert.deepEqual(b.leftovers(), []);
  const f = browser();
  await f.tab().chat(CHAT_TEXT);
  f.room.quota = f.used() - 200;
  f.tab({ account: LANE, view: at("owner") });
  await wait(30);
  f.tab();
  await wait(30);
  assert.ok(!f.leftovers().length || mine(f).includes(CHAT_TEXT), "back whole, or not at all");
});

// ── the frame ──
test("every full-screen layer of the dashboard starts under the bar", () => {
  const css = read("dashboard/account-view.css"), listed = new Set();
  for (const m of css.matchAll(/:is\(([^)]*)\)[^{]*\{ top: var\(--view-h\)/g)) m[1].split(",").forEach((s) => listed.add(s.trim()));
  for (const m of css.matchAll(/html\.is-viewing ([.#][\w-]+(?:[ .][\w.-]+)*) \{ (?:top|height)/g)) listed.add(m[1]);
  // --topbar-h moves these; the first is over before the bar is drawn; the rest stand in the middle or at the foot.
  const ok = new Set([".cview", ".tm-side", ".boot-splash", ".hud-top", ".ord-panel", ".nv-confetti", ".view-bar", ".view-sheet"]);
  const layers = [];
  const dir = path.resolve(__dirname, "../../dashboard");
  for (const f of fs.readdirSync(dir).filter((x) => /\.(css|js)$/.test(x))) {
    const src = fs.readFileSync(path.join(dir, f), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    for (const m of src.matchAll(/([^{}"'`;]+)\{([^{}]*position:\s*fixed[^{}]*)\}/g)) {
      if (!/(^|[;\s])(inset:\s*0|top:\s*0)\s*(;|$|px)/.test(m[2])) continue;
      for (const s of m[1].split(",")) layers.push([f, s.replace(/\s+/g, " ").trim()]);
    }
  }
  assert.ok(layers.length > 35, "the reader still finds them: " + layers.length);
  const base = (s) => s.replace(/\[[^\]]*\]/g, "").split(" ").pop();
  const missing = layers.filter(([, s]) => { const b = base(s); return /^[.#]/.test(b) && !listed.has(b) && !listed.has(s) && !ok.has(b) && ![...listed].some((l) => l.split(".")[1] === b.split(".")[1] && b.startsWith(".")); });
  assert.deepEqual(missing, [], "add it to the list in account-view.css, or the bar covers its top");
});

test("in the page: the group is there, the words are in both languages, no long dash", () => {
  const html = read("dashboard/index.html"), lazy = JSON.parse(/<script id="javis-lazy"[^>]*>([\s\S]*?)<\/script>/.exec(html)[1]);
  assert.deepEqual(lazy.accountview.map((x) => x.replace(/\?.*$/, "")), ["/static/account-view.css", "/static/account-view.js"]);
  const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));
  const used = new Set(Array.from((read("dashboard/account-view.js") + read("dashboard/sessions-ui.js")).matchAll(/"(view\.[a-z_]+)"/g), (m) => m[1]));
  assert.ok(used.size >= 13);
  used.forEach((k) => assert.ok(vi[k] && en[k], k));
  for (const f of ["dashboard/account-view.js", "dashboard/account-view.css", "tests/js/test_account_view.js"]) assert.ok(!/[\u2013\u2014]/.test(read(f)), f);
});

(async () => {
  let failed = 0;
  for (const [name, fn] of tests) {
    try { await fn(); console.log("ok   " + name); } catch (e) { failed++; console.log("FAIL " + name + "\n     " + String((e && e.stack) || e).split("\n").slice(0, 14).join("\n     ")); }
  }
  console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
  process.exit(failed ? 1 : 0);
})();
