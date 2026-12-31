/* A browser that goes from one account to another shows each person only what they kept themselves (2026-12-31).

   A new staff member opened an invite link in a browser where the owner was still signed in, and the dashboard drew the
   owner's last chat beside an empty chat list: the copy came from this browser's own storage, nothing in it said whose
   it was, and only the Sign out button ever removed it. The server refused that chat all along; the page did not ask.

   The real code runs in the browser model of test_sign_out_cleanup.js (tabs that share localStorage and IndexedDB).
   `opens(t)` is what a page does with what it finds when it loads: the chat it draws, the messages it would send again,
   the chats it draws from memory, the goals it lists.

   Pinned, for every way in:
   - an invite link in the next tab, with the owner's dashboard open: that tab stores nothing more and reloads at once,
     and the new member starts on a new, empty chat. The same link in the owner's own tab, then Back;
   - the sign-in form after the session before ended, a temporary password, one member after another, the owner after a
     member, and copies kept by a version before this rule;
   - the same account keeps its open chat across a reload, a sign-in turned off included, and finds it again after its
     session ended and it signed back in;
   - a page nobody is signed in to draws nothing, stores nothing and removes nothing; so does sw.js's kept copy of the
     owner's page in front of a member;
   - what another tab stored in the very instant of the change is not drawn either;
   - device settings stay; folders and unsaved text of the account before stay but are shown to nobody else.

    node tests/js/test_copies_per_account.js
*/
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { browser, line, fnSrc, read, wait, APP, SETPW, CHAT_TEXT, CHAT_ID, MARK } = require("./test_sign_out_cleanup.js");
const A = require("../../dashboard/account-mode.js");

const OF = "javis.copies.of";
const AN = "a1".repeat(12), BINH = "b2".repeat(12);         // two members, as main._copies_code names them
const MINE = "my own first question";
let failed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

// What the page does with this browser's copies while it starts.
async function opens(t) {
  t.run([
    "var drawn = [], pinnedNote = null, pendingAttachments = [], chatInput = { value: '' }, sessionOpenSeq = 0, _lastBrain = '';",
    "convo = []; savedSessionId = null;",
    "function _safeDraw(f, m) { drawn.push(m.content); } function datMoiTinCu() {} function notifySessions() {} function syncActiveUI() {}",
    "function scrollBottom() {} function ghimDay() {} function renderChips() {}",
    line(APP, /^const PIN_KEY = [^\n]*$/m), fnSrc(APP, "restoreSession"), fnSrc(APP, "_pinSave"), fnSrc(APP, "_pinRestore"),
    line(APP, /^try \{ const a = JSON\.parse\(localStorage\.getItem\(UNACKED_KEY\)[^\n]*$/m).replace("var a =", "const a ="),
    "restoreSession(); _pinRestore();",
  ].join("\n"));
  t.ctx.goals.doc();
  const kept = await t.ctx.JavisChatCache.all();
  const seen = { chat: Array.from(t.ctx.drawn), session: t.ctx.savedSessionId, resend: t.ctx._unacked.map((u) => u.msg), pin: t.ctx.pinnedNote,
    kept: kept.map((r) => r.id), goals: t.ctx.goals.ds().map((g) => g.dk || g.id), partner: t.ctx.localStorage.getItem("javis_ws_last_chat") };
  return JSON.parse(JSON.stringify(seen));
}
const EMPTY = { chat: [], session: null, resend: [], pin: null, kept: [], goals: [], partner: null };
const pin = (t) => t.run("pinnedNote = { name: 'prices.md', rel: 'prices.md', abs: '/srv/owner/prices.md', brain: 'b' }; _pinSave();");
// The owner at work: a chat, a goal, a partner's chat, a message not confirmed yet, an open file.
async function ownerAtWork(b, account) {
  const t = b.tab({ account });
  await opens(t);
  await t.chat(CHAT_TEXT);
  pin(t);
  return t;
}
// The set-password page after an invite link worked, as set-password.js does it.
const redeemed = (t, account) => t.run("(function (root) {\n" + line(SETPW, /^ {2}var STAMP = "";\n[^\n]*$/m) + "\n" + fnSrc(SETPW, "enterAs") + "\n"
  + fnSrc(SETPW, "withCopies") + "\nreturn enterAs(" + JSON.stringify(account) + "); })(window)");

test("the model: the owner's page finds everything it kept when it loads again", async () => {
  const b = browser(), t = await ownerAtWork(b);
  const again = await opens(b.tab({ session: t.session }));
  assert.deepEqual(again.chat, [CHAT_TEXT]);
  assert.equal(again.session, CHAT_ID);
  assert.deepEqual([again.resend, again.kept, again.goals.length, again.pin.name], [[CHAT_TEXT], [CHAT_ID], 1, "prices.md"]);
  assert.ok(again.partner.includes(CHAT_ID));
});

test("invite link in the next tab: the owner's open tab lets go at once, the member starts empty", async () => {
  const b = browser(), owner = await ownerAtWork(b), link = b.tab({ bare: true });
  await redeemed(link, AN);
  await wait(80);
  assert.equal(owner.reloads, 1, "the owner's tab reloads before the member even goes on");
  assert.deepEqual(b.leftovers(), []);
  await owner.chat(CHAT_TEXT + " (an answer that still arrived)");
  assert.deepEqual(b.leftovers(), [], "and stores nothing more");
  const member = b.tab({ account: AN, session: link.session });
  assert.deepEqual(await opens(member), EMPTY);
  assert.equal(member.reloads, 0);
  await member.chat(MINE);
  assert.deepEqual((await opens(b.tab({ account: AN }))).chat, [MINE], "a reload comes back to the member's own chat");
});

test("invite link in the owner's own tab: Back does not bring the owner's chat back", async () => {
  const b = browser(), owner = await ownerAtWork(b);
  owner.hold();                                                 // the page sleeps in the browser's own memory
  await redeemed(b.tab({ bare: true }), AN);
  assert.deepEqual(await opens(b.tab({ account: AN })), EMPTY);
  owner.events.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true }));
  assert.equal(owner.reloads, 1);
  owner.release();
  await wait(20);
  assert.equal(owner.reloads, 1, "once");
});

test("a tab the phone had frozen reloads when it is looked at again", async () => {
  const b = browser(), owner = await ownerAtWork(b);
  owner.hold();
  b.tab({ account: AN });
  owner.pageEvents.dispatchEvent(new Event("visibilitychange"));
  assert.equal(owner.reloads, 1);
});

for (const [way, session] of [["the sign-in form after the owner's session ended, in the same tab", true], ["a temporary password, in a new tab", false]]) {
  test("sign-in with no sign-out before it (" + way + ")", async () => {
    const b = browser(), owner = await ownerAtWork(b);
    owner.run('sessionStorage.setItem("javis.execution.outbox.x", JSON.stringify([{ message: "for the owner only" }]))');
    const form = b.tab({ account: "", session: owner.session });
    assert.deepEqual(await opens(form), { ...EMPTY, partner: b.local.get("javis_ws_last_chat") }, "the page behind the form draws nothing");
    const member = b.tab({ account: AN, session: session ? owner.session : undefined });
    assert.deepEqual(await opens(member), EMPTY);
    assert.deepEqual(b.leftovers(), []);
    assert.equal(member.session.has("javis.execution.outbox.x"), false, "nor what the tab itself held");
  });
}

test("a page nobody is signed in to stores nothing and removes nothing: the owner signs back in to the same chat", async () => {
  const b = browser(), owner = await ownerAtWork(b);
  const before = JSON.stringify([...b.local, ...b.kept]), form = b.tab({ account: "", session: owner.session });
  await opens(form);
  await form.chat("typed on the sign-in page");
  assert.equal(JSON.stringify([...b.local, ...b.kept]), before);
  assert.deepEqual((await opens(b.tab({ session: owner.session }))).chat, [CHAT_TEXT]);
  assert.equal(owner.reloads, 0);
});

test("one member after another, then the owner: each starts on a new chat", async () => {
  const b = browser();
  await ownerAtWork(b, AN);
  assert.deepEqual(await opens(b.tab({ account: BINH })), EMPTY);
  await b.tab({ account: BINH }).chat(MINE);
  assert.deepEqual(await opens(b.tab({ account: "owner" })), EMPTY);
  assert.equal(b.local.get(OF), "owner");
});

test("copies from before this rule name nobody: the owner keeps them, a member never sees them", async () => {
  const legacy = async () => {
    const b = browser(), t = await ownerAtWork(b);
    b.local.delete(OF); t.session.clear();
    b.local.forEach((v, k) => { if (/"who":/.test(v)) b.local.set(k, v.replace(/,"who":"[^"]*"/g, "")); });
    b.kept.forEach((r) => { delete r.who; });
    assert.ok(!JSON.stringify([...b.local, ...b.kept]).includes('"who"'));
    return b;
  };
  assert.deepEqual((await opens((await legacy()).tab())).chat, [CHAT_TEXT]);
  const b = await legacy(), old = b.tabs[0], member = b.tab({ account: AN });
  assert.deepEqual(await opens(member), EMPTY);
  assert.deepEqual(b.leftovers(), []);
  await wait(40);
  assert.equal(old.reloads, 1, "an open tab of the version before hears it the way it hears a sign-out");
});

test("sign-in turned off (always the owner's page) goes on as before", async () => {
  const b = browser();
  await ownerAtWork(b);
  for (let i = 0; i < 3; i++) assert.deepEqual((await opens(b.tab())).chat, [CHAT_TEXT]);
  assert.equal(b.tabs[0].reloads, 0);
  assert.equal(b.local.has(MARK), false, "no other tab is told to reload");
});

test("sw.js's kept copy of the owner's page, in front of a member: nothing drawn, stored or removed", async () => {
  const b = browser(), member = b.tab({ account: AN });
  await opens(member);
  await member.chat(MINE);
  const before = b.local.get("javis.session.v1"), kept = b.tab({ account: "owner", fromStore: true });
  assert.deepEqual((await opens(kept)).chat, []);
  assert.equal(kept.ctx.JavisChatCache.held(), true);
  await kept.chat("typed while the server restarts");
  assert.equal(b.local.get("javis.session.v1"), before);
  assert.deepEqual((await opens(b.tab({ account: AN }))).chat, [MINE]);
  assert.equal(member.reloads, 0);
  const b2 = browser();
  await ownerAtWork(b2);
  assert.deepEqual((await opens(b2.tab({ fromStore: true }))).chat, [CHAT_TEXT], "the owner still sees the open chat during a restart");
});

test("what the owner's tab stored in the very instant of the change is not drawn", async () => {
  const b = browser(), owner = await ownerAtWork(b);
  owner.staleMark = b.local.get(MARK) || null;                  // its process has not seen the change yet
  owner.hold();
  const member = b.tab({ account: AN });
  await owner.chat(CHAT_TEXT);
  assert.ok(b.leftovers().includes("javis.session.v1"), "(the model) it does store it");
  const seen = await opens(member);
  assert.deepEqual([seen.chat, seen.session, seen.resend, seen.kept], [[], null, [], []]);
});

test("settings of the device stay, everything else of ours goes, what is not ours is not touched", async () => {
  const b = browser();
  await ownerAtWork(b);
  const stay = { "javis.theme": "dim", "javis.textSize": "l", "javis.ui_lang": "vi", "javis.voice": "on", "javis_hud_left_w": "300",
    "javis-fresh-version": "1", "javis.brains": '[{"name":"x","path":"/srv/x"}]', "somebody.else": "1" };
  const go = { "javis.graphSource": "path:/srv/owner", "javis_last_page": "vault", "javis.inbox.filters": "{}", "javis.a_key_added_later": "1",
    "javis.chat.imageHosts": '["x"]' };
  Object.entries({ ...stay, ...go }).forEach(([k, v]) => b.local.set(k, v));
  b.tab({ account: AN });
  assert.deepEqual(Object.keys(stay).filter((k) => b.local.get(k) !== stay[k]), []);
  assert.deepEqual(Object.keys(go).filter((k) => b.local.has(k)), []);
});

test("folders outside the brains are listed to the owner only", () => {
  const list = (member, held) => {
    const added = [], ctx = { localStorage: { getItem: () => '[{"name":"x","path":"/srv/x"}]' }, JSON,
      graphSource: { querySelector: () => null, querySelectorAll: () => [], appendChild: (g) => added.push(g) },
      document: { createElement: () => ({ dataset: {}, appendChild() {} }) } };
    ctx.window = { t: (k) => k, JavisAccount: { member: () => member }, JavisChatCache: { held: () => held } };
    vm.runInNewContext(fnSrc(APP, "loadCustomBrains") + "\nloadCustomBrains();", ctx);
    return added.length;
  };
  assert.deepEqual([list(false, false), list(true, false), list(false, true)], [1, 0, 0]);
});

test("unsaved text of a file stays in the browser but is offered to its own account only", async () => {
  const src = read("dashboard/editor-autosave.js");
  const editor = (t) => { t.run("var module = { exports: {} };\n" + src + "\nvar E = module.exports; module = undefined;"); };
  const b = browser(), owner = b.tab();
  editor(owner);
  owner.run('localStorage.setItem("javis.draft.old", JSON.stringify({ base: E.hash("disk"), text: "from before", ts: Date.now() }));');
  owner.run('window.typed = "words not saved yet"; var ed = E.attach({ key: "b|a.md", original: "disk", baseline: "disk", get: () => typed, save: () => Promise.resolve(false), sources: [], delay: 1 }); ed.poke(); ed.close();');
  await wait(40);
  assert.equal(JSON.parse(b.local.get("javis.draft.b|a.md")).who, "owner");
  const restored = (t, key) => { editor(t); t.run('window.back = null; E.attach({ key: ' + JSON.stringify(key) + ', original: "disk", baseline: "disk", get: () => back || "disk", apply: (x) => { back = x; }, save: () => Promise.resolve(true), sources: [] });'); return t.ctx.back; };
  assert.equal(restored(b.tab({ account: AN }), "b|a.md"), null);
  assert.equal(restored(b.tab({ account: AN }), "old"), null);
  assert.ok(b.local.has("javis.draft.b|a.md"), "still there");
  assert.equal(restored(b.tab(), "b|a.md"), "words not saved yet");
  assert.equal(restored(b.tab(), "old"), "from before");
});

test("the first set-up signs in without a reload: that page keeps chats from then on", async () => {
  const b = browser(), t = b.tab({ account: "" });
  await t.chat("before");
  assert.equal(b.local.has("javis.session.v1"), false);
  t.ctx.JavisChatCache.signedIn("owner");
  await t.chat(MINE);
  assert.deepEqual((await opens(b.tab())).chat, ["before", MINE]);
  t.ctx.JavisChatCache.signedIn(AN);
  assert.equal(b.local.get(OF), "owner", "a page that has an account never changes it in place");
});

test("the page asks for itself again when another account is signed in than the one it was made for", () => {
  const on = (account) => ({ authed: true, user: "x", account });
  assert.equal(A.otherAccount(AN, on(BINH)), true);
  assert.equal(A.otherAccount("", on("owner")), true, "a page kept from the sign-in screen");
  assert.equal(A.otherAccount(AN, on(AN)), false);
  assert.equal(A.otherAccount(AN, { authed: false, account: "" }), false, "signed out: the sign-in form is over the page");
  assert.equal(A.otherAccount(undefined, on(AN)), false);
  assert.equal(A.otherAccount(AN, { authed: true }), false);
  assert.equal(A.otherAccount(AN, null), false);
  const src = read("dashboard/account-mode.js");
  assert.match(src, /otherAccount\(fresh && fresh\.account, s\)[^;]*kept\.held\(\)[^;]*reloadOnce\(\)\) return state;/);
});

test("in the page: the check runs before every reader, and app.js tells it when a first set-up signed in", () => {
  const html = read("dashboard/index.html"), at = (f) => html.indexOf("/static/" + f + "?v=");
  assert.ok(at("account-mode.js") > 0 && at("account-mode.js") < at("chat-cache.js"));
  for (const f of ["nap-cham.js", "rail-layout.js", "app.js", "console.js"]) assert.ok(at("chat-cache.js") < at(f), f);
  assert.match(fnSrc(APP, "initAuthGate").replace(/\s+/g, " "), /if \(s\.authed\) \{ _authedThisPage = true; window\.JavisChatCache\?\.signedIn\?\.\(s\.account\);/);
  for (const f of ["dashboard/chat-cache.js", "dashboard/sw.js", "tests/js/test_copies_per_account.js"]) {
    assert.ok(!/[\u2013\u2014]/.test(fs.readFileSync(path.join(__dirname, "..", "..", f), "utf8")), f + " has a long dash");
  }
});

(async () => {
  for (const [name, fn] of tests) {
    try { await fn(); console.log("ok   " + name); } catch (e) { failed++; console.log("FAIL " + name + "\n     " + String(e && e.stack || e).split("\n").slice(0, 12).join("\n     ")); }
  }
  console.log(failed ? "\nFAILED (" + failed + ")" : "\nALL PASS");
  process.exit(failed ? 1 : 0);
})();
