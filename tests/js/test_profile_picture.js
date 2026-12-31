/* Each signed-in person's own profile picture (2026-12-20, dashboard/profile-picture.js).

       node tests/js/test_profile_picture.js

   - the picture is WebP at quality 0.85; only when toBlob did not hand back a real WebP is it encoded again as JPEG;
   - no picture shows the first letter of the name, as a capital;
   - only an address in the shape profile_picture.url gives ever reaches an <img> (account-mode.js, teams.js);
   - the card loads lazily with the Account page (group "account"), never at start-up, and both Account pages draw it;
   - every screen word is in vi.json and en.json; no em or en dash in the new files. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const P = require("../../dashboard/profile-picture.js");
const A = require("../../dashboard/account-mode.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

check("a real WebP blob is kept", () => {
  assert.equal(P.encodeFormat({ type: "image/webp", size: 1200 }), "webp");
});
check("a browser without a WebP encoder (PNG back), or no blob, falls back to JPEG", () => {
  assert.equal(P.encodeFormat({ type: "image/png", size: 9000 }), "jpeg");
  assert.equal(P.encodeFormat(null), "jpeg");
  assert.equal(P.encodeFormat({ type: "" }), "jpeg");
});
check("the quality is 0.85 and the encoder asks for WebP first", () => {
  assert.equal(P.QUALITY, 0.85);
  const src = read("profile-picture.js");
  assert.match(src, /toBlob\([\s\S]*?"image\/webp", QUALITY\)/);
  assert.match(src, /"image\/jpeg", QUALITY/);
});
check("initials: first letter as a capital, Vietnamese letters too, ? for none", () => {
  assert.equal(P.initial("lan"), "L");
  assert.equal(P.initial("  đức anh"), "Đ");
  assert.equal(P.initial(""), "?");
  assert.equal(P.initial(null), "?");
});
check("only a server-shaped address is taken as the picture", () => {
  const ok = "/accounts/lan/avatar?v=0123456789abcdef0123";
  assert.equal(A.avatarUrl(ok), ok);
  assert.equal(A.avatarUrl("/accounts/owner/avatar?v=0123456789abcdef0123"), "/accounts/owner/avatar?v=0123456789abcdef0123");
  for (const bad of ["javascript:alert(1)", "https://x.test/a.png", '/accounts/lan/avatar?v=0123456789abcdef0123" onerror="x',
                     "/avatars/0123456789abcdef0123.webp", "/accounts/LAN/avatar?v=0123456789abcdef0123", "", null, 7]) {
    assert.equal(A.avatarUrl(bad), "", String(bad));
  }
});
check("the three routes are in the member page's list", () => {
  for (const k of ["POST /me/avatar", "POST /me/avatar/remove", "GET /accounts/{user_id}/avatar"]) {
    assert.ok(A.MEMBER_ROUTES.includes(k), k);
    assert.ok(A.routeOk(k.split(" ")[0], k.split(" ")[1].replace("{user_id}", "lan")), k);
  }
});
check("the card loads with the Account page, not at start-up", () => {
  const html = read("index.html");
  const groups = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  assert.ok(groups.account.some((f) => f.startsWith("/static/profile-picture.js")));
  assert.ok(groups.account.some((f) => f.startsWith("/static/profile-picture.css")));
  assert.ok(groups.account.findIndex((f) => f.startsWith("/static/profile-picture.js")) <
            groups.account.findIndex((f) => f.startsWith("/static/member-account.js")));
  assert.ok(!/<script src="\/static\/profile-picture\.js/.test(html));
});
check("both Account pages draw the card", () => {
  assert.match(read("member-account.js"), /JavisProfilePicture\.render\(pp,/);
  assert.match(read("console.js"), /JavisProfilePicture\.render\(\s*document\.getElementById\("acProfile"\)/);
});
check("the menu's Account item follows the picture", () => {
  const con = read("console.js");
  assert.match(con, /defineProperty\(RAIL_BY_ID\.account, "icon"/);
  assert.match(read("profile-picture.js"), /Alpine\.store\("nav"\)\.i18nTick\+\+/);
  assert.match(read("index.html"), /x-html="\(\$store\.nav\.i18nTick, it\.icon\)"/);
});
check("a person's message on the Teams page shows their picture when the server sends one", () => {
  const src = read("teams.js");
  assert.match(read("team-people.js"), /K\.personAva\(who, m\.author_avatar\)/);
  assert.match(src, /personAva: personAvaHtml/);
  assert.match(src, /A\.avatarUrl\(url\)/, "the address is checked by account-mode.js, not a copy of its rule");
});
check("only the route's own refusals are shown as they come; a guard's 401 or 403 is the general error", () => {
  assert.match(read("profile-picture.js"), /if \(!\(r\.ok && d\.ok !== false\) && !d\.code\) d = \{ error: t\("pp\.err"\) \}/);
});
check("the camera is drawn by the card itself, not added to the start-up icon set", () => {
  assert.ok(!/"camera"/.test(read("icons.manifest.json")) && !/"camera":/.test(read("vendor/lucide-icons.js")));
  assert.ok(!/ic\("camera"\)/.test(read("profile-picture.js")));
});
check("a redraw keeps the last message; opening the page starts without it", () => {
  const src = read("profile-picture.js");
  assert.match(src, /if \(o && o\.fresh\) \{ msg = ""; bad = false; \}/);
  assert.match(read("member-account.js"), /fresh: ppFresh/);
  assert.match(read("member-account.js"), /"data-row", "data-pp"\]/);
});
check("every screen word is in both dictionaries", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  const keys = new Set();
  const src = read("profile-picture.js");
  for (const m of src.matchAll(/t\("(pp\.[a-z0-9_]+)"/g)) keys.add(m[1]);
  ["pp.change", "pp.add"].forEach((k) => keys.add(k));
  keys.add("pp.role_owner");
  assert.ok(keys.size >= 10);
  for (const k of keys) { assert.ok(vi[k], "vi " + k); assert.ok(en[k], "en " + k); }
});
check("no em or en dash in the new files", () => {
  for (const f of ["profile-picture.js", "profile-picture.css"]) assert.ok(!/[\u2013\u2014]/.test(read(f)), f);
});

if (failed) { console.error(failed + " failed"); process.exit(1); }
console.log("ALL OK");
