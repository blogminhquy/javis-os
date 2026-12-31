/* "Set your password" screen (2026-12-20, Javis Business v4): an invite link and a first sign-in with a temporary
   password share one screen (dashboard/set-password.js).

       node tests/js/test_set_password.js

   - /invite is the invite mode, any other path the first sign-in; the token comes from the #fragment only, in its
     exact shape (the server never sees it);
   - the link stays in the address until it is used (2026-12-27): a reload or "open in browser" still has it, a link
     opened over the page is read, a cut link says so in words (also when the dictionary arrives late), and once the
     password is set the address is clean and the sign-in name is shown;
   - the fields are checked before sending: the temporary password when it is asked, at least 8 characters, the same
     twice, and not the temporary password again;
   - the sign-in form hands the temporary password just typed to the screen (app.js), and the dashboard loads the
     module before app.js; a member's page may send POST /me/password;
   - the standalone page loads only what it needs, and every screen word is in vi.json and en.json with no em dash. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const S = require("../../dashboard/set-password.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

const TOKEN = "A".repeat(40) + "-_9";
check("the path says which screen", () => {
  assert.equal(S.modeOf("/invite"), "invite");
  assert.equal(S.modeOf("/invite/"), "invite");
  assert.equal(S.modeOf("/invite/" + TOKEN), "first", "the path form is gone");
  assert.equal(S.modeOf("/"), "first");
  assert.equal(S.modeOf(""), "first");
});
check("the token comes from the fragment only, in its exact shape", () => {
  assert.equal(S.tokenOf("#" + TOKEN), TOKEN);
  assert.equal(S.tokenOf(TOKEN), TOKEN);
  assert.equal(S.tokenOf("#short"), "");
  assert.equal(S.tokenOf("#" + TOKEN + "x"), "");
  assert.equal(S.tokenOf(""), "");
});
// The page itself, on a small stand-in for the document (no browser).
function openPage(hash, answers, words) {
  const W = { on: {}, posts: [], url: "/invite" + hash, replaced: "", reloads: 0 };
  function el(tag) {
    const n = { tag, attrs: {}, kids: [], on: {}, value: "", disabled: false, textContent: "", parentNode: null,
      classList: { s: new Set(), add(c) { this.s.add(c); }, contains(c) { return this.s.has(c); } },
      setAttribute(k, v) { n.attrs[k] = v; }, removeAttribute(k) { delete n.attrs[k]; }, focus() {},
      appendChild(k) { k.parentNode = n; n.kids.push(k); return k; },
      addEventListener(tp, f) { n.on[tp] = f; },
      all() { return [].concat(...n.kids.map((k) => [k].concat(k.all()))); },
      querySelectorAll() { return n.all().filter((x) => ["input", "button"].includes(x.tag)); },
      querySelector(q) { return n.all().find((x) => ("." + (x.attrs.class || "").split(" ").join(".")).includes(q)) || null; } };
    Object.defineProperty(n, "type", { get: () => n.attrs.type, set: (v) => { n.attrs.type = v; } });
    Object.defineProperty(n, "isConnected", { get: () => n === host || !!(n.parentNode && n.parentNode.isConnected) });
    let text = "";
    Object.defineProperty(n, "textContent", { get: () => text + n.kids.map((k) => k.textContent).join(""),
      set: (v) => { n.kids.forEach((k) => { k.parentNode = null; }); n.kids = []; text = v; } });
    return n;
  }
  const host = el("main");
  const loc = { pathname: "/invite", search: "", host: "javis.example", get hash() { const i = W.url.indexOf("#"); return i < 0 ? "" : W.url.slice(i); },
                replace(u) { W.replaced = u; }, reload() { W.reloads++; } };
  const root = { location: loc, history: { replaceState(a, b, u) { W.url = u; } }, setTimeout() {},
                 addEventListener(tp, f) { W.on[tp] = f; }, t: (k) => (W.words && W.words[k]) || k };
  W.words = words;
  W.entered = [];
  root.JavisChatCache = { enter(who) { W.entered.push(who); return Promise.resolve(); } };
  const document = { createElement: el, getElementById: (id) => (id === "spHost" ? host : null), currentScript: null };
  const fetch = (url, o) => { W.posts.push(JSON.parse(o.body)); const a = answers.shift();
                              return Promise.resolve({ status: a[0], json: () => Promise.resolve(a[1]) }); };
  require("node:vm").runInNewContext(read("set-password.js"), { window: root, document, fetch, Promise, module: undefined });
  W.host = host;
  W.err = () => host.querySelector(".sp-err");
  W.inputs = () => host.all().filter((x) => x.tag === "input");
  W.open = (h) => { W.url = "/invite" + h; W.on.hashchange(); };
  W.send = async (pw) => { W.inputs().forEach((x) => { x.value = pw; }); host.querySelector(".sp-card").on.submit({ preventDefault() {} });
                           for (let k = 0; k < 8; k++) await new Promise((r) => setImmediate(r)); };
  return W;
}
const later = [];
function acheck(name, fn) { later.push([name, fn]); }
const USED = [400, { ok: false, error: "used" }];
acheck("the link stays in the address until it is used, and the token goes in the body", async () => {
  const W = openPage("#" + TOKEN, [USED, [200, { ok: true, user: "an" }]]);
  assert.equal(W.url, "/invite#" + TOKEN, "a reload or another browser still has it");
  await W.send("longenough");
  assert.deepEqual(W.posts[0], { token: TOKEN, password: "longenough" });
  assert.equal(W.err().textContent, "used");
  await W.send("longenough");
  assert.equal(W.posts[1].token, TOKEN, "kept across retries");
  assert.equal(W.url, "/", "used up: a reload or another browser meets the sign-in form");
});
acheck("once the password is set the page shows the sign-in name, then goes in", async () => {
  const W = openPage("#" + TOKEN, [[200, { ok: true, user: "an" }]]);
  await W.send("longenough");
  assert.equal(W.inputs().length, 0, "the form is gone");
  assert.ok(W.host.all().some((x) => x.tag === "dd" && x.textContent === "an"));
  assert.ok(W.host.all().some((x) => x.tag === "dd" && x.textContent === "javis.example"));
  assert.equal(W.replaced, "", "waits for the tap");
  W.host.querySelector(".sp-btn").on.click({ preventDefault() {} });
  assert.equal(W.replaced, "/");
});
acheck("the chats this browser kept for whoever was here before go as soon as the link is used (test_copies_per_account.js)", async () => {
  const W = openPage("#" + TOKEN, [USED, [200, { ok: true, user: "an", account: "a1b2" }]]);
  await W.send("longenough");
  assert.deepEqual(W.entered, [], "not for a link that did not work");
  await W.send("longenough");
  assert.deepEqual(W.entered, ["a1b2"]);
  assert.equal(W.replaced, "", "before the person goes on");
});
acheck("an older server that names nobody goes straight in", async () => {
  const W = openPage("#" + TOKEN, [[200, { ok: true }]]);
  await W.send("longenough");
  assert.equal(W.replaced, "/");
});
acheck("a new link opened over the page is the one used", async () => {
  const NEW = "B".repeat(43);
  const W = openPage("#" + TOKEN, [USED, [200, { ok: true, user: "an" }]]);
  await W.send("longenough");
  W.open("#" + NEW);
  assert.equal(W.err().textContent, "", "the old refusal is gone");
  await W.send("longenough");
  assert.equal(W.posts[1].token, NEW);
  W.open("#" + TOKEN);
  assert.equal(W.reloads, 1, "after the form is gone, another link starts the page over");
});
acheck("a link opened while the one before is being saved keeps its place", async () => {
  const NEW = "B".repeat(43);
  let W = openPage("#" + TOKEN, [USED]), sending = W.send("longenough");
  W.open("#" + NEW);
  await sending;
  assert.equal(W.err().textContent, "", "the refusal was about the other link");
  W = openPage("#" + TOKEN, [[200, { ok: false, paused: true, error: "x" }]]);
  sending = W.send("longenough");
  W.open("#" + NEW);
  await sending;
  assert.equal(W.err().textContent, "", "so was the pause");
  W = openPage("#" + TOKEN, [[200, { ok: true, user: "an" }]]);
  sending = W.send("longenough");
  W.open("#" + NEW);
  await sending;
  assert.equal(W.url, "/invite#" + NEW, "still to be used");
});
acheck("a link cut short: the fields are off, nothing is sent, the words follow a late dictionary", async () => {
  const W = openPage("#" + TOKEN.slice(0, 30), []);
  assert.ok(W.inputs().every((x) => x.disabled) && W.host.querySelector(".sp-btn").disabled);
  assert.equal(W.err().attrs["data-i18n"], "pw1.err_no_token", "applyDom can fill it in");
  await W.send("longenough");
  assert.equal(W.posts.length, 0);
  W.open("#" + TOKEN);
  assert.ok(W.inputs().every((x) => !x.disabled), "the whole link opens the form");
});
acheck("whoever already has a password finds the way to the sign-in form", async () => {
  const W = openPage("#" + TOKEN, []);
  const a = W.host.querySelector(".sp-out");
  assert.ok(a && a.tag === "a" && a.attrs.href === "/" && a.attrs["data-i18n"] === "pw1.sign_in");
  assert.equal(a.on.click, undefined, "a plain link: someone signed in here stays signed in");
});
check("an invite needs a new password, twice, of 8 characters", () => {
  assert.equal(S.problem(null, "", ""), "pw1.err_empty");
  assert.equal(S.problem(null, "short", "short"), "pw1.err_short");
  assert.equal(S.problem(null, "longenough", "longenougx"), "pw1.err_mismatch");
  assert.equal(S.problem(null, "longenough", "longenough"), "");
  assert.equal(S.problem(null, " longenough ", "longenough"), "", "spaces around are not part of it");
});
check("a first sign-in also needs the temporary password, and a different new one", () => {
  assert.equal(S.problem("", "longenough", "longenough"), "pw1.err_current");
  assert.equal(S.problem("temp1234", "temp1234", "temp1234"), "pw1.err_same");
  assert.equal(S.problem("temp1234", "longenough", "longenough"), "");
});
check("changing one's own password needs the current one, in its own words", () => {
  assert.equal(S.problem("", "longenough", "longenough", "change"), "macc.pw_err_current");
  assert.equal(S.problem("mine12345", "longenough", "longenough", "change"), "");
  assert.equal(S.problem("mine12345", "short", "short", "change"), "pw1.err_short");
});
check("a paused account disables the form and keeps the message", () => {
  const src = read("set-password.js");
  assert.match(src, /if \(d && d\.paused\)/);
  assert.match(src, /x\.disabled = true/);
});
check("the member Account page has a collapsed Security section with the change form", () => {
  const src = read("member-account.js");
  assert.match(src, /securityHtml\(\) \+ dangerHtml\(\)/, "before the danger zone");
  assert.match(src, /var secOpen = false/, "collapsed at first");
  assert.match(src, /mode: "change", onDone: function \(\) \{ toast\(t\("macc\.pw_done"\)\); \}/, "toast, no reload");
  assert.match(src, /info_\.body\(esc\(t\("macc\.pw_info"\)\)\)/, "the note sits behind the (i)");
  const html = read("index.html");
  const lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  const acc = lazy.account.map((u) => u.split("?")[0]);
  assert.ok(acc.indexOf("/static/set-password.js") >= 0 && acc.indexOf("/static/set-password.js") < acc.indexOf("/static/member-account.js"));
  assert.ok(acc.indexOf("/static/set-password.css") >= 0);
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  for (const k of ["macc.security", "macc.pw_title", "macc.pw_current", "macc.pw_info", "macc.pw_done", "macc.pw_err_current"]) {
    assert.ok(vi[k] && en[k], k);
    assert.ok(!/[\u2013\u2014]/.test(vi[k] + en[k]), k);
  }
  assert.equal(vi["macc.pw_title"], "Đổi mật khẩu");
  assert.equal(vi["macc.pw_current"], "Mật khẩu hiện tại");
});
check("the sign-in form hands the temporary password over, loading the screen only then", () => {
  const app = read("app.js");
  assert.match(app, /d\.must_change_password\)/);
  assert.match(app, /JavisSetPassword\.showFirst\(fd\.get\("password"\)\)/);
  assert.match(app, /JavisNapCham\.cho\("setpw"\)/);
  const html = read("index.html");
  const lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  assert.deepEqual(lazy.setpw.map((u) => u.split("?")[0]), ["/static/set-password.css", "/static/set-password.js"]);
  assert.ok(!/<script src="\/static\/set-password\.js/.test(html), "not start-up code");
});
check("a member's page may send POST /me/password", () => {
  assert.ok(require("../../dashboard/account-mode.js").routeOk("POST", "/me/password"));
});
check("the standalone page loads its words, its style and the screen", () => {
  const page = read("set-password.html");
  for (const f of ["/static/i18n/index.js", "/static/set-password.js", "/static/set-password.css", "/static/style.css",
                   "/static/fonts/fonts.css"]) assert.ok(page.includes(f), f);
  assert.ok(page.includes('id="spHost"'));
  assert.ok(page.includes("javis.theme"), "follows the saved theme");
});
check("every screen word is in both dictionaries, with no em dash", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  const src = read("set-password.js");
  const keys = Array.from(new Set(src.match(/pw1\.[a-z_]+/g)));
  assert.ok(keys.length >= 15, String(keys.length));
  for (const k of keys) {
    assert.ok(vi[k] && en[k], k);
    assert.ok(!/[\u2013\u2014]/.test(vi[k] + en[k]), k);
  }
  assert.equal(vi["pw1.title"], "Đặt mật khẩu của bạn");
  assert.equal(vi["pw1.submit"], "Lưu và vào Javis");
  assert.ok(!/một lần/.test(vi["pw1.lead_first"]) && /until you set your own/.test(en["pw1.lead_first"]),
    "the temporary password works until replaced");
  assert.ok(!/[\u2013\u2014]/.test(src + read("set-password.css") + read("set-password.html")));
});

(async () => {
for (const [name, fn] of later) {
  try { await fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}
if (failed) { console.error(`\n${failed} failed`); process.exit(1); }
console.log("\nALL OK");
})();
