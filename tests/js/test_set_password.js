/* "Set your password" screen (2026-12-20, Javis Business v4): an invite link and a first sign-in with a temporary
   password share one screen (dashboard/set-password.js).

       node tests/js/test_set_password.js

   - /invite/<token> is the invite mode, any other path the first sign-in; the token is taken only in its exact shape;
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
  assert.equal(S.modeOf("/invite/" + TOKEN), "invite");
  assert.equal(S.modeOf("/"), "first");
  assert.equal(S.modeOf(""), "first");
});
check("the token is taken only in its exact shape", () => {
  assert.equal(S.tokenOf("/invite/" + TOKEN), TOKEN);
  assert.equal(S.tokenOf("/invite/short"), "");
  assert.equal(S.tokenOf("/invite/" + TOKEN + "/x"), "");
  assert.equal(S.tokenOf("/"), "");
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
  assert.equal(vi["pw1.lead_first"], "Mật khẩu tạm chỉ dùng được một lần, hãy đặt mật khẩu riêng.");
  assert.ok(!/[\u2013\u2014]/.test(src + read("set-password.css") + read("set-password.html")));
});

if (failed) { console.error(`\n${failed} failed`); process.exit(1); }
console.log("\nALL OK");
