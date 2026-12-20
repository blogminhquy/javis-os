/* "Set your password" screen (2026-12-20, Javis Business v4): an invite link and a first sign-in with a temporary
   password share one screen (dashboard/set-password.js).

       node tests/js/test_set_password.js

   - /invite is the invite mode, any other path the first sign-in; the token comes from the #fragment only, in its
     exact shape (the server never sees it);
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
check("the page drops the token from the address bar and posts it in the body", () => {
  const src = read("set-password.js");
  assert.match(src, /history\.replaceState\(null, "", loc\.pathname/);
  assert.match(src, /\{ token: token, password: pass\.input\.value \}/);
  assert.match(src, /tokenOf\(loc\.hash\)/);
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
check("an invite page without its token never posts and says to open the link again", () => {
  const src = read("set-password.js");
  const guard = src.indexOf('if (mode === "invite" && !token) { err.textContent = t("pw1.err_no_token"); return; }');
  assert.ok(guard > 0, "the submit guard");
  assert.ok(guard < src.indexOf("fetch(url,"), "before any request");
  assert.match(src, /if \(mode === "invite" && !token\) err\.textContent = t\("pw1\.err_no_token"\);/, "said at load too");
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  assert.equal(vi["pw1.err_no_token"], "Mở lại link trong tin nhắn của bạn.");
  assert.equal(en["pw1.err_no_token"], "Open the link from your message again.");
});
check("the token read at load is kept across retries (set once, never cleared)", () => {
  const src = read("set-password.js");
  assert.equal((src.match(/\btoken = /g) || []).length, 1, "one assignment, at load");
  assert.ok(!/root\.location\.reload\(\)[^;]*;\s*\/\/ weak/.test(src));
  assert.match(src, /ready\(\(d && d\.error\)/, "a refused password re-enables the same form");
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

if (failed) { console.error(`\n${failed} failed`); process.exit(1); }
console.log("\nALL OK");
