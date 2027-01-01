/* Member dashboard (2026-12-17): an account that is not the owner sees only what it can use, with no refused request.

       node tests/js/test_member_dashboard.js

   - rail-layout.js: a member's menu is Chat, Account and the plugin items the server allowed; the owner's is unchanged.
   - account-mode.js: routeOk says which routes a member may call; for a member page (the server's javis-fresh hint)
     fetch answers an owner route with a 403 without sending it and lets member routes through; the owner's fetch is
     never wrapped.
   - console.js: a page a member cannot use, opened by link (#p=), voice or a saved last page, shows the "only the owner"
     line with a way back to Chat; a member lands on Chat; the member start-up sends no owner read (engine banner,
     version, settings, vault tree), and the polling modules skip their owner reads.
   - the words are in both dictionaries, the line uses 17px text and a 48px button. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const L = require("../../dashboard/rail-layout.js");
const A = require("../../dashboard/account-mode.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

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

// The app's groups as console.js declares them (RAIL_GROUPS ids), read from the source so this test follows it.
const consoleSrc = read("console.js");
const GROUPS = [];
consoleSrc.replace(/\{ id: "(\w+)", get label\(\) \{ return t\("nav\.group\.\w+"\); \},\s+icon: GICON\.\w+,\s+ids: \[([^\]]*)\]/g, (m, id, ids) => {
  GROUPS.push({ id, ids: ids.split(",").map(s => s.trim().replace(/"/g, "")).filter(Boolean) });
  return m;
});

check("console.js still declares the five groups this test reads", () => {
  assert.deepEqual(GROUPS.map(g => g.id), ["viec", "bo_nao", "nang_luc", "ket_noi", "he_thong"]);
});
check("a member's menu: Account, and each plugin item the server allowed, nothing else", () => {
  const plugins = L.pluginItems([{ id: "ext:team", path: "/ext/team/", label: "Team", group: "viec" }]);
  const got = L.memberGroups(L.groupIds(GROUPS, plugins));
  const flat = got.reduce((a, g) => a.concat(g.ids), []);
  assert.deepEqual(flat, ["ext:team", "account"]);
  assert.deepEqual(got.map(g => g.id), GROUPS.map(g => g.id), "groups keep their place, some empty");
});
check("the member pages are Chat and Account; Teams waits for a member screen", () => {
  assert.deepEqual(L.MEMBER_PAGES, ["chat", "account"]);
  ["chat", "account", "ext:team"].forEach(id => assert.ok(L.memberPage(id), id));
  ["home", "settings", "teams", "tasks", "files", "models", "ext:", "ext:../x", "", null].forEach(id => assert.ok(!L.memberPage(id), String(id)));
});
check("the owner's menu is exactly the app's groups (no member filter on the owner)", () => {
  assert.deepEqual(L.groupIds(GROUPS, []), GROUPS.map(g => ({ id: g.id, ids: g.ids })));
  assert.ok(/if \(!isMember\(\)\) return true;/.test(consoleSrc), "pageOpen is true for the owner");
  assert.ok(consoleSrc.includes("return isMember() ? L.memberGroups(out) : out;"), "only a member's groups are filtered");
});

check("routeOk: member and public routes pass, owner routes do not", () => {
  [["GET", "/me/prefs"], ["POST", "/me/prefs"], ["GET", "/me/teams/t1/messages"], ["POST", "/upload"], ["HEAD", "/auth/status"],
    ["GET", "/ui/plugin-menu"], ["GET", "/static/console.js"], ["GET", "/ext/team/"], ["GET", "/"],
    // member essentials (2026-12-17)
    ["GET", "/app-version"], ["GET", "/sw.js"], ["GET", "/me/sessions"], ["GET", "/me/sessions/abc"], ["POST", "/me/sessions/new"],
    ["GET", "/me/sessions/abc/messages"], ["POST", "/me/sessions/abc/rename"], ["POST", "/me/sessions/abc/delete"],
    // model and effort in the chat box (2026-12-31)
    ["GET", "/me/chat/models"], ["GET", "/me/chat/route"], ["GET", "/me/sessions/abc/meta"], ["POST", "/me/sessions/abc/model"],
    ["POST", "/me/sessions/abc/reasoning"],
    ["GET", "/me/inbox"], ["POST", "/me/inbox/read"]].forEach(([m, p]) => assert.ok(A.routeOk(m, p), m + " " + p));
  [["GET", "/settings"], ["GET", "/sessions"], ["DELETE", "/me/prefs"], ["GET", "/me/teams/a/b/messages"], ["GET", "/inbox"],
    ["POST", "/inbox/read"], ["GET", "/sessions/abc"], ["POST", "/me/sessions/abc/pin"], ["GET", "/chat/route"], ["GET", "/provider/models"], ["POST", "/sessions/abc/model"],
    ["POST", "/batch"], ["POST", "/auth/setup"], ["GET", "/static"]].forEach(([m, p]) => assert.ok(!A.routeOk(m, p), m + " " + p));
});

// Load account-mode.js as the browser would, with or without the server's member hint.
function loadPage(member) {
  const sent = [];
  const realFetch = function (input) { sent.push(String(input)); return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(member ? { authed: true, user: "lan" } : { authed: true, user: "owner" }) }); };
  const classes = new Set();
  const win = {
    fetch: realFetch,
    location: { href: "http://host/", origin: "http://host" },
  };
  const ctx = {
    window: win, URL, Promise, JSON, String, Response: class { constructor(body, init) { this.body = body; this.status = init.status; this.ok = false; } },
    location: win.location,
    document: {
      getElementById: (id) => id === "javis-fresh" ? { textContent: JSON.stringify(member ? { version: "1", member: true } : { version: "1" }) } : null,
      documentElement: { classList: { toggle: (c, on) => { if (on) classes.add(c); else classes.delete(c); } } },
    },
  };
  ctx.window.window = win;
  vm.createContext(ctx);
  vm.runInContext(read("account-mode.js").replace("typeof window !== \"undefined\" ? window : null", "window"), ctx);
  return { win, sent, realFetch, classes };
}

check("a member page: owner routes answer 403 without being sent, member routes are sent", async () => {
  const pg = loadPage(true);
  assert.ok(pg.win.JavisAccount.member(), "known at once from the page");
  assert.ok(pg.classes.has("is-member"));
  const r = await pg.win.fetch("/settings");
  assert.equal(r.status, 403);
  await pg.win.fetch("/notifications", { method: "GET" });
  await pg.win.fetch("/me/prefs");
  await pg.win.fetch("/me/prefs", { method: "POST" });
  await pg.win.fetch("https://elsewhere.example/settings");
  assert.deepEqual(pg.sent.filter(u => u !== "/auth/status"), ["/me/prefs", "/me/prefs", "https://elsewhere.example/settings"]);
  assert.deepEqual(JSON.parse(JSON.stringify(pg.win.JavisAccount.held())), ["GET /settings", "GET /notifications"]);
});
check("the owner's page: fetch is never wrapped, nothing is held", async () => {
  const pg = loadPage(false);
  await pg.win.JavisAccount.ready;
  assert.equal(pg.win.fetch, pg.realFetch);
  assert.ok(!pg.win.JavisAccount.member());
  assert.ok(!pg.classes.has("is-member"));
  assert.equal(pg.win.JavisAccount.held().length, 0);
});

check("index.html: account-mode.js runs right after fetch-gop.js, before every file that calls the server", () => {
  const html = read("index.html");
  const tags = [];
  html.replace(/<script (?:defer )?src="\/static\/([\w./-]+\.js)/g, (m, f) => { tags.push(f); return m; });
  assert.equal(tags.indexOf("account-mode.js"), tags.indexOf("fetch-gop.js") + 1, tags.slice(0, 6).join(","));
});

check("console.js: a page a member cannot use shows the owner-only line, by link, voice or saved page", () => {
  assert.ok(/if \(!pageOpen\(id\)\) \{\s+_refusedPage = id;\s+if \(MEMBER_VIEWS\[id\] \|\| id === "workspace"\) loadMemberPages\(\);[^\n]*\s+id = OWNER_ONLY_PAGE; tab = null;/.test(consoleSrc), "navigateTo, the one door of every page change");
  assert.ok(consoleSrc.includes("if (id === OWNER_ONLY_PAGE || !pageOpen(id)) return renderOwnerOnly(el);"), "renderPage, also on a redraw");
  assert.ok(consoleSrc.includes('let id = isMember() ? "chat" : "home";'), "a member lands on Chat");
  assert.ok(consoleSrc.includes('<p data-i18n="\' + k + \'">') && consoleSrc.includes('? "rail.owner_only" : "common.loading"') && /data-i18n="rail\.back_to_chat"/.test(consoleSrc));
  assert.ok(consoleSrc.includes('if (b) b.onclick = () => Alpine.store("nav").go("chat");'), "the way back to Chat");
  assert.ok(consoleSrc.includes("const top = RAIL_TOP.filter(pageOpen)") && consoleSrc.includes(".filter(i => pageOpen(i.id));"));
});
check("console.js boot: a member sends no engine banner, version, settings or vault tree read", () => {
  const boot = consoleSrc.slice(consoleSrc.indexOf("  function boot() {"), consoleSrc.indexOf("window.JavisConsoleKit = {"));
  assert.ok(consoleSrc.includes("if (!b || (window.JavisAccount && window.JavisAccount.member())) return;"), "the engine banner reads nothing for a member");
  assert.ok(boot.includes('if (!member) fetch("/version")'));
  assert.ok(boot.includes("if (!member) renderVaultTree();"));
  assert.ok(/graphEnabled = false;\s+recomputeGraph\(\);\s+runDeepLink\(\);\s+return;\s+\}\s+freshSettings\(\)/.test(boot)
    && boot.indexOf("if (member) {") < boot.indexOf("graphEnabled = false;"), "no settings read: the member branch returns first");
  assert.ok(boot.includes("if (nav.opened && mine.indexOf(nav.opened) < 0) nav.opened = mine[0] || \"\";"), "a group it has is open");
});
check("the polling modules skip their owner reads for a member; freshness asks its member routes", () => {
  // 2026-12-17 (member essentials): /app-version and /sw.js are member routes, so a member's page checks for a new
  // version and registers the service worker like the owner's.
  const f = read("freshness.js");
  assert.ok(f.includes("if (daBao || document.hidden) return;") && !/m\.member/.test(f));
  assert.ok(/function kiemSom\(lan\) \{\s+fetch\("\/app-version"/.test(f));
  assert.ok(f.includes('if ("serviceWorker" in navigator && window.isSecureContext) {'));
  const M = "window.JavisAccount && window.JavisAccount.member()";
  // 2026-12-31: Team is a page of theirs too, so its dot asks their own route, and only once the page is in their menu.
  const u = read("rail-unread.js");
  assert.ok(u.includes("if (" + M + ") return refreshMember(st);") && u.indexOf("return refreshMember(st);") < u.indexOf('getJson("/rail/summary'));
  assert.ok(/function refreshMember\(st\) \{[^}]*memberPage\("teams"\)[\s\S]*?getJson\("\/me\/teams\/unread"\)/.test(u));
  assert.ok(read("status-line.js").includes("if (" + M + ") return;"));
  // The bell reads the member's own inbox (tests/js/test_member_essentials.js runs it).
  const n = read("notifications.js");
  assert.ok(n.includes(M + ' ? fetch("/me/inbox?limit=40"'));
  assert.ok(n.includes("if ((" + M + ") || state.loading"), "no news feed for a member");
});
check("words in both dictionaries; 17px text, 48px button; owner-only widgets hidden by html.is-member", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  assert.equal(vi["rail.owner_only"], "Trang này chỉ chủ máy dùng được.");
  assert.equal(en["rail.owner_only"], "Only the owner can use this page.");
  assert.ok(vi["rail.back_to_chat"] && en["rail.back_to_chat"]);
  const css = read("console.css");
  assert.ok(/\.owner-only \{[^}]*font-size: 17px;/.test(css));
  assert.ok(/\.owner-only-back \{[^}]*min-height: 48px;[^}]*font-size: 17px;/.test(css));
  // #2763: + stays for a member and opens the file picker directly; the owner's menu behind it does not.
  assert.ok(!css.includes(".is-member #plusBtn") && /classList\.contains\("is-member"\)\) \{ if \(window\.JavisAttach\) window\.JavisAttach\.pick\(\); return; \}/
    .test(read("composer-plus.js")));
  ["#plusMenu", "#limitBtn", "#voiceBtn", "#javisPet", "#notiFilterBtn", "#notificationPush"].forEach(s =>
    assert.ok(css.includes(".is-member " + s), s));
  // 2026-12-31: the model and Effort chips are a member's too (tests/js/test_member_model_picker.js).
  [".mb-chip", "#mbOpen", "#effBtn", "#cpUnder"].forEach(s => assert.ok(!css.includes(".is-member " + s), s));
  // Member essentials (2026-12-17): the bell, the history column with its New chat, the drawer button and the reset
  // button are a member's too.
  ["#notificationTrigger", "#notificationPanel", "#chatPageSide", ".cp-side-toggle", "#resetBtn", ".cside-new"].forEach(s =>
    assert.ok(!css.includes(".is-member " + s), s));
});

Promise.all(pending).then(() => {
  if (failed) { console.error(failed + " failed"); process.exit(1); }
  console.log("ALL PASS");
});
