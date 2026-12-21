/* Signing out takes every chat copy out of the browser, in every open tab (2026-12-21).

   The sign-out buttons already removed some keys, but a page still held the chat in memory and wrote it back: the tab
   that signed out, between its reload call and the new document, and every other open tab, whose socket stays open,
   at its next message. Goals, typed messages not yet confirmed and the lists of batched reads were never removed.

   Everything here runs the real code in a small model of one browser: tabs are vm contexts that share one
   localStorage and one IndexedDB store, and a write in one tab reaches the others as a `storage` event.

   Pinned:
   - each sign-out button (Settings window, Account page, the set-password screen) leaves no chat text and no chat id
     behind, and other keys stay;
   - a message that lands after the sign-out, in the same tab before its document is replaced, stores nothing;
   - a second tab stores nothing either and reloads; what it stored in the instant before it heard is removed;
   - with localStorage full the tab that signed out still stores nothing afterwards;
   - a tab that hears late (frozen by the phone) reloads without removing what a newer sign-in has kept since;
   - a page loaded after the sign-out keeps chats as before (an install with sign-in turned off goes on working).

    node tests/js/test_sign_out_cleanup.js
*/
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const fails = [];
const check = (name, cond, extra) => {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra !== undefined ? "  " + JSON.stringify(extra) : ""));
  if (!cond) fails.push(name);
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const APP = read("dashboard/app.js"), WS = read("dashboard/workspace.js"), CONSOLE = read("dashboard/console.js");
const SETPW = read("dashboard/set-password.js");

// A whole function, by its name, out of a source file (its closing brace sits at the indent of its first line).
function fnSrc(src, name) {
  const start = src.indexOf("function " + name + "(");
  if (start < 0) throw new Error("missing " + name);
  const head = src.lastIndexOf("\n", start) + 1;
  const indent = src.slice(head, start).replace(/\S.*$/, "");
  return src.slice(head, src.indexOf("\n" + indent + "}", start) + indent.length + 2);
}
function line(src, re) {
  const m = re.exec(src);
  if (!m) throw new Error("missing " + re);
  return m[0].replace(/^\s*(const|let) /, "var ");
}
function between(src, from, a, b) {
  const at = src.indexOf(a, src.indexOf(from));
  if (at < 0) throw new Error("missing " + a);
  return src.slice(at, src.indexOf(b, at) + b.length);
}
// The three sign-out handlers, as written.
const HANDLERS = {
  "Settings window": "(async () => {" + between(APP, 'getElementById("logoutBtn")', 'await fetch("/auth/logout"', "location.reload();") + "})()",
  "Account page": "(async () => {" + between(CONSOLE, "lo.onclick = async", 'await fetch("/auth/logout"', "location.reload();") + "})()",
  "set-password screen": "(function (root) { return " +
    between(SETPW, 'querySelector(".sp-out")', 'fetch("/auth/logout"', 'root.location.replace("/"); })') + "; })(window)",
};

const CHAT_TEXT = "the customer's phone number is 0900";
const CHAT_ID = "aaaaaa111111", OTHER_ID = "zzzzzz999999";
const MARK = "javis.signout";

// One browser: every tab shares `local` (localStorage) and `kept` (the IndexedDB store). `clock.skew` moves every
// tab's Date.now(), to let ten seconds pass without waiting for them.
function browser() {
  const local = new Map(), kept = new Map(), tabs = [], clock = { skew: 0 };

  function tab() {
    const events = new EventTarget();
    const t = { reloads: 0, held: null, staleMark: undefined, full: false, net: [] };
    const announce = (key, oldValue, newValue) => tabs.forEach((o) => {
      if (o === t) return;
      const fire = () => o.events.dispatchEvent(Object.assign(new Event("storage"), { key, oldValue, newValue }));
      if (o.held) o.held.push(fire); else setImmediate(fire);
    });
    const storage = {
      get length() { return local.size; },
      key: (i) => { const k = Array.from(local.keys())[i]; return k === undefined ? null : k; },
      // staleMark: this tab's process has not seen the other tab's write yet (real browsers copy storage per process).
      getItem: (k) => (k === MARK && t.staleMark !== undefined ? t.staleMark : (local.has(k) ? local.get(k) : null)),
      setItem: (k, v) => { if (t.full) throw new Error("QuotaExceededError"); const old = local.has(k) ? local.get(k) : null; local.set(k, String(v)); announce(k, old, String(v)); },
      removeItem: (k) => { if (!local.has(k)) return; const old = local.get(k); local.delete(k); announce(k, old, null); },
    };
    const db = {
      objectStoreNames: { contains: () => true }, createObjectStore() {},
      transaction() {
        const tr = {};
        const st = {
          put: (r) => { kept.set(r.id, r); }, delete: (id) => { kept.delete(id); }, clear: () => { kept.clear(); },
          getAll: () => { const q = { result: Array.from(kept.values()) }; setImmediate(() => q.onsuccess && q.onsuccess()); return q; },
        };
        tr.objectStore = () => st;
        setImmediate(() => setImmediate(() => tr.oncomplete && tr.oncomplete()));
        return tr;
      },
    };
    class TabDate extends Date { static now() { return Date.now() + clock.skew; } }
    const ctx = {
      localStorage: storage, Date: TabDate, Map, JSON, Promise, Math, Response, CustomEvent, Event, URL, TextDecoder,
      encodeURIComponent, parseInt, clearTimeout, document: {}, navigator: {},
      setTimeout: (f, ms) => setTimeout(f, (ms || 0) / 50),      // the 2.5 s recording window passes in 50 ms
      indexedDB: { open() { const r = { result: db }; setImmediate(() => r.onsuccess && r.onsuccess()); return r; } },
      location: { origin: "https://j.example", reload() { t.reloads++; }, replace() { t.reloads++; } },
      addEventListener: (n, f) => events.addEventListener(n, f), dispatchEvent: (e) => events.dispatchEvent(e),
      fetch: (url, init) => {
        t.net.push(((init && init.method) || "GET") + " " + url);
        if (url === "/batch") return Promise.resolve(new Response("no", { status: 500 }));
        return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "Content-Type": "application/json" } }));
      },
      currentBrainPath: () => "b",
    };
    ctx.window = ctx;
    vm.createContext(ctx);
    // The page's own scripts, in the order index.html loads them.
    vm.runInContext(read("dashboard/fetch-gop.js"), ctx);
    vm.runInContext(read("dashboard/chat-cache.js"), ctx);
    ctx.module = { exports: {} }; ctx.document = undefined;     // the store only: the goal bar needs a real page
    vm.runInContext(read("dashboard/chat-goal.js"), ctx);
    ctx.goals = ctx.module.exports;
    delete ctx.module; ctx.document = {};
    // app.js: the main chat's snapshot, the unconfirmed messages, the kept chats.
    vm.runInContext([line(APP, /^const SESSION_KEY = [^\n]*$/m), line(APP, /^const UNACKED_KEY = [^\n]*$/m),
      line(APP, /^const _PHIEN_CACHE_MAX = [^\n]*$/m), "var _phienCache = new Map(), convo = [], savedSessionId = null, _tinCu = null, _unacked = [];",
      fnSrc(APP, "persistSession"), fnSrc(APP, "recordTurn"), fnSrc(APP, "_saveUnacked"), fnSrc(APP, "_ghiCachePhien")].join("\n"), ctx);
    // workspace.js: the partner view and the chat each partner opened in.
    vm.runInContext([line(WS, /^ {2}var LAST_CHAT_KEY = [^\n]*$/m), line(WS, /^ {2}var VI_TRI_KEY = [^\n]*$/m),
      'var _phienGanNhat = {}, _phienTruoc = null, S = { loai: "agent" }; function brain() { return "b"; } function dangChon() { return { slug: "vu" }; }',
      fnSrc(WS, "luuViTri"), fnSrc(WS, "rememberChat")].join("\n"), ctx);
    t.ctx = ctx; t.events = events;
    t.run = (code) => vm.runInContext(code, ctx);
    // Everything a page stores about a chat, through the functions the page itself calls.
    t.chat = async (text) => {
      t.run("savedSessionId = " + JSON.stringify(CHAT_ID) + ";");
      ctx.recordTurn("user", text);
      t.run("_unacked = [{ sid: " + JSON.stringify(CHAT_ID) + ", msg: " + JSON.stringify(text) + " }]; _saveUnacked();");
      ctx._ghiCachePhien(CHAT_ID, { id: CHAT_ID, messages: [{ role: "user", content: text }] });
      ctx.luuViTri(CHAT_ID);
      ctx.rememberChat("b|agent:vu", CHAT_ID);
      ctx.goals.them({ sid: CHAT_ID, brain: "b", dk: text, toiDa: 3 }, Date.now());
      ctx.JavisFetchGop.visit("chat", { sid: CHAT_ID });
      await ctx.fetch("/sessions/" + CHAT_ID + "/meta");
      await ctx.fetch("/sessions/" + OTHER_ID + "/meta");        // another chat read in the same moment: stored by id
      await wait(80);                                            // the recording window, then IndexedDB
    };
    t.hold = () => { t.held = []; };
    t.release = () => { const q = t.held || []; t.held = null; q.forEach((f) => f()); };
    tabs.push(t);
    return t;
  }
  // What is left that names or quotes a chat: keys and stored chats holding the text or either chat id.
  function leftovers() {
    const out = [];
    const tells = (s) => s.indexOf(CHAT_TEXT) >= 0 || s.indexOf(CHAT_ID) >= 0 || s.indexOf(OTHER_ID) >= 0;
    local.forEach((v, k) => { if (tells(k + " " + v)) out.push(k); });
    kept.forEach((v, k) => { if (tells(JSON.stringify(v))) out.push("indexedDB:" + k); });
    return out.sort();
  }
  return { tab, local, kept, clock, leftovers };
}

// (the page's first moment, "boot", was still recording when the chat was read, so its list names the chats too)
const WRITTEN = ["indexedDB:" + CHAT_ID, "javis.batch.boot", "javis.batch.chat", "javis.goals.v1", "javis.session.v1", "javis.unacked.v1",
  "javis_workspace_view", "javis_ws_last_chat"];

async function everyButton() {
  for (const name of Object.keys(HANDLERS)) {
    const b = browser(), a = b.tab();
    b.local.set("javis.voice", "on");
    await a.chat(CHAT_TEXT);
    if (name === "Settings window") {
      check("before the sign-out the page keeps the chat in eight places", JSON.stringify(b.leftovers()) === JSON.stringify(WRITTEN), b.leftovers());
    }
    await a.run(HANDLERS[name]);
    check("sign-out (" + name + "): no chat text and no chat id is left in this browser",
      b.leftovers().length === 0 && a.net.includes("POST /auth/logout") && a.reloads === 1, { left: b.leftovers(), net: a.net, reloads: a.reloads });
    check("sign-out (" + name + "): keys that are not about a chat stay", b.local.get("javis.voice") === "on" && !!b.local.get(MARK));
    // The document is not replaced yet and the socket is still open: an answer arrives.
    await a.chat(CHAT_TEXT + " (late answer)");
    check("sign-out (" + name + "): a message that lands before the page is replaced stores nothing", b.leftovers().length === 0, b.leftovers());
  }
}

// localStorage refuses every write (full, or blocked) while IndexedDB still works: the sign-out mark cannot be
// written, so the tab that signed out must remember on its own that it left.
async function storageFull() {
  const b = browser(), a = b.tab();
  a.full = true;
  await a.chat(CHAT_TEXT);
  check("(the model) with localStorage full the chat is still kept in IndexedDB", JSON.stringify(b.leftovers()) === JSON.stringify(["indexedDB:" + CHAT_ID]), b.leftovers());
  await a.run(HANDLERS["Settings window"]);
  await a.chat(CHAT_TEXT + " (late answer)");
  check("with localStorage full, signing out still empties IndexedDB and a late message stores nothing",
    b.leftovers().length === 0 && a.reloads === 1, b.leftovers());
}

async function secondTab() {
  const b = browser(), a = b.tab(), other = b.tab();
  await a.chat(CHAT_TEXT);
  await a.run(HANDLERS["Account page"]);
  await wait(20);
  check("a second tab hears the sign-out and reloads", other.reloads === 1 && other.ctx.JavisChatCache.left(), other.reloads);
  await other.chat(CHAT_TEXT + " (to the other tab)");
  check("a message that reaches the second tab afterwards stores nothing", b.leftovers().length === 0, b.leftovers());

  // The worst order: the second tab has not heard yet, and its copy of storage has not caught up, when a message lands.
  const b2 = browser(), a2 = b2.tab(), slow = b2.tab();
  await a2.chat(CHAT_TEXT);
  slow.hold(); slow.staleMark = null;
  await a2.run(HANDLERS["Settings window"]);
  await slow.chat(CHAT_TEXT + " (before it heard)");
  check("(the model) a tab that has not heard yet can still store the chat", b2.leftovers().length > 0, b2.leftovers());
  slow.staleMark = undefined; slow.release();
  await wait(20);
  check("what the second tab stored in the instant before it heard is removed, and it reloads",
    b2.leftovers().length === 0 && slow.reloads === 1, { left: b2.leftovers(), reloads: slow.reloads });
}

async function lateTab() {
  const b = browser(), a = b.tab(), frozen = b.tab();
  await a.chat(CHAT_TEXT);
  frozen.hold();                                   // the phone froze this tab: it runs nothing and hears nothing
  await a.run(HANDLERS["Settings window"]);
  const next = b.tab();                            // the page after the reload, signed in again
  await next.chat(CHAT_TEXT);
  check("a page loaded after the sign-out keeps chats as before",
    !next.ctx.JavisChatCache.left() && JSON.stringify(b.leftovers()) === JSON.stringify(WRITTEN), b.leftovers());
  b.clock.skew = 11000;                            // the frozen tab wakes eleven seconds later
  await frozen.chat(CHAT_TEXT + " (from the page that slept)");
  const before = JSON.stringify(Array.from(b.local.entries())) + JSON.stringify(Array.from(b.kept.values()));
  frozen.release();
  await wait(20);
  const after = JSON.stringify(Array.from(b.local.entries())) + JSON.stringify(Array.from(b.kept.values()));
  check("a tab that hears late reloads, writes nothing of its own and leaves the newer sign-in's chats alone",
    frozen.reloads === 1 && before === after && after.indexOf("from the page that slept") < 0
      && JSON.stringify(b.leftovers()) === JSON.stringify(WRITTEN), { reloads: frozen.reloads, left: b.leftovers() });
}

function wiring() {
  const cc = read("dashboard/chat-cache.js");
  const outs = (APP + CONSOLE + SETPW).match(/fetch\("\/auth\/logout"/g) || [];
  const leaves = (APP + CONSOLE + SETPW).match(/JavisChatCache\.leave\(\)/g) || [];
  check("every sign-out in the dashboard goes through the one step", outs.length === 3 && leaves.length === 3, { outs: outs.length, leaves: leaves.length });
  check("no sign-out button removes keys by a list of its own", !/removeItem\(k\)/.test(between(APP, 'getElementById("logoutBtn")', "await fetch", "location.reload();"))
    && !/removeItem/.test(between(CONSOLE, "lo.onclick = async", "await fetch", "location.reload();")));
  const html = read("dashboard/index.html");
  const at = html.indexOf("/static/chat-cache.js?v=");
  check("chat-cache.js loads with the page, before app.js", at > 0 && at < html.indexOf("/static/app.js?v="));
  for (const f of ["dashboard/chat-cache.js", "tests/js/test_sign_out_cleanup.js"]) {
    const s = f === "dashboard/chat-cache.js" ? cc : read(f);
    check(f + " has no long dash", s.indexOf(String.fromCharCode(0x2014)) < 0 && s.indexOf(String.fromCharCode(0x2013)) < 0);
  }
}

everyButton().then(storageFull).then(secondTab).then(lateTab).then(wiring).then(() => {
  if (fails.length) { console.log("\nFAIL - test_sign_out_cleanup: " + fails.length); process.exit(1); }
  console.log("\nOK - test_sign_out_cleanup: all pass");
  process.exit(0);
}, (e) => { console.log("FAIL crashed: " + (e && e.stack || e)); process.exit(1); });
