/* D6 screen (2026-12-17): the Account page of an account that is not the owner links its Telegram and Zalo chats.

       node tests/js/test_member_account.js

   - the code shows as "482 913" with a ten-minute countdown "9:52";
   - each channel card is in one of six states, and a channel the owner did not switch on is "off" whatever else;
   - the Telegram button opens the owner's bot on t.me, only with a real Telegram username; Zalo has no link;
   - the page is drawn by member-account.js in the lazy group "account", and only for a member;
   - one chat unlinks at once, "Unlink every chat" asks once; every screen word is in vi.json and en.json. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const M = require("../../dashboard/member-account.js");
const read = (f) => fs.readFileSync(path.resolve(__dirname, "../../dashboard", f), "utf8");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { console.error("FAIL " + name + ": " + e.message); failed++; }
}

check("the code reads in two groups of three", () => {
  assert.equal(M.spaced("482913"), "482 913");
  assert.equal(M.spaced("12"), "12");
});
check("the countdown reads minutes and seconds", () => {
  assert.equal(M.clock(592), "9:52");
  assert.equal(M.clock(600), "10:00");
  assert.equal(M.clock(5), "0:05");
  assert.equal(M.clock(-3), "0:00");
});
check("a card is in one of six states", () => {
  const on = { allowed: true, bot_on: true };
  assert.equal(M.cardState({ allowed: false, bot_on: true }, [{}], { expires: 99 }, 0), "off", "not switched on wins");
  assert.equal(M.cardState(on, [], { expires: 100 }, 50), "code");
  assert.equal(M.cardState(on, [], { expires: 100 }, 150), "dead");
  assert.equal(M.cardState({ allowed: true, bot_on: false }, [], null, 0), "down");
  assert.equal(M.cardState(on, [{ chat_id: "1" }], null, 0), "links");
  assert.equal(M.cardState(on, [], null, 0), "start");
  assert.equal(M.cardState(undefined, [], null, 0), "off");
});
check("Open Telegram goes to the owner's bot, only with a real username", () => {
  assert.equal(M.botLink("telegram", { username: "JavisNhaMinh_bot" }), "https://t.me/JavisNhaMinh_bot");
  assert.equal(M.botLink("telegram", { username: "@JavisNhaMinh_bot" }), "https://t.me/JavisNhaMinh_bot");
  assert.equal(M.botLink("telegram", { username: "" }), "");
  assert.equal(M.botLink("telegram", { username: "x\" onclick=\"y" }), "");
  assert.equal(M.botLink("zalo", { username: "JavisNhaMinh_bot", name: "Javis" }), "", "Zalo has no link, only its name");
});
check("the member's page loads lazily and only for a member", () => {
  const html = read("index.html");
  const lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
  // 2026-12-20: the profile picture card (profile-picture.css/js) and the password form of the Security section
  // (set-password.css/js) load with it, before member-account.js draws them; so does "My background work"
  // (member-background.js, C7), the place a plugin draws the member's AI accounts (ai-share-slot.css/js, 2026-12-22),
  // and since 2026-12-22 the partners and handed channels cards (member-agents.js).
  assert.deepEqual(lazy.account.map(u => u.split("?")[0]), ["/static/member-account.css", "/static/profile-picture.css",
    "/static/set-password.css", "/static/profile-picture.js", "/static/set-password.js", "/static/member-background.js",
    "/static/ai-share-slot.css", "/static/ai-share-slot.js", "/static/member-agents.js", "/static/member-account.js"]);
  assert.ok(!/<script src="\/static\/member-account\.js/.test(html), "not start-up code");
  const con = read("console.js");
  assert.ok(/if \(who && who\.member\) \{[\s\S]{0,200}JavisNapCham\.cho\("account"\)[\s\S]{0,700}JavisMemberAccount\.render\(el\)/.test(con));
});
check("one chat unlinks at once; every chat asks once, in place", () => {
  const src = read("member-account.js");
  assert.ok(src.includes("if (b.dataset.unlink) return unlink(b.dataset.unlink, b.dataset.chat);"), "no question for one chat");
  assert.ok(src.includes('if (b.dataset.all === "ask") { askAll = true; return draw(); }'));
  assert.ok(src.includes('if (b.dataset.all === "go") return unlinkAll();'));
  assert.ok(!/confirm\(|alert\(|prompt\(/.test(src), "no browser dialog");
});
check("the code's ten minutes and the link poll", () => {
  const src = read("member-account.js");
  assert.ok(src.includes("(r.data.expires_in || 600) * 1000"));
  assert.ok(src.includes("setInterval(poll, 4000)") && src.includes("linksOf(ch).length > c.had"), "a new chat shows up by itself");
});
check("every word of the page is in both dictionaries", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  const keys = new Set();
  read("member-account.js").replace(/t\("(macc\.[\w.]+)"/g, (m, k) => { if (!k.endsWith("_")) keys.add(k); });
  [1, 2, 3, 4, 5].forEach(i => keys.add("macc.tip_" + i));
  assert.ok(keys.size > 25, keys.size);
  for (const k of keys) {
    assert.ok(vi[k] && en[k], k);
    assert.ok(!/[\u2013\u2014]/.test(vi[k] + en[k]), k);
  }
});
check("sizes: body 17px, nothing under 16px, buttons 48px", () => {
  const css = read("member-account.css");
  const sizes = [...css.matchAll(/font-size:\s*(\d+)px/g)].map(m => +m[1]);
  assert.ok(sizes.length && Math.min(...sizes) >= 16, sizes);
  assert.ok(/\.ma-page \{[^}]*font-size: 17px/.test(css));
  assert.ok(/\.ma-btn \{[^}]*min-height: 48px/.test(css));
  assert.ok(!/#[0-9a-f]{3,8}\b/i.test(css.replace(/\/\*[\s\S]*?\*\//g, "")), "colours only from variables");
});
// 2026-12-24: a staff account had no way to sign out. The real page code runs on a small fake page.
async function signOutPage(answer) {
  const log = [], toasts = [];
  let click = null, html = "";
  const page = { isConnected: true, contains: () => true, querySelector: () => null, setAttribute() {},
    addEventListener(kind, fn) { if (kind === "click") click = fn; },
    get innerHTML() { return html; }, set innerHTML(h) { html = h; } };
  const root = { t: (k) => k, ic: (n) => "<svg " + n + ">", JavisToast: (m, bad) => toasts.push([m, bad]),
    JavisChatCache: { leave: async () => { log.push("chats"); } }, location: { reload: () => log.push("reload") } };
  const fetch = async (url, o) => {
    if (url !== "/auth/logout") return { ok: true, json: async () => ({ ok: true, name: "Lan", links: [], channels: {} }) };
    log.push(o.method + " " + url);
    if (answer === "offline") throw new Error("offline");
    return { ok: true, json: async () => ({ ok: true }) };
  };
  new Function("window", "document", "fetch", "module", read("member-account.js"))(root,
    { createElement: () => page, activeElement: null }, fetch, undefined);
  await root.JavisMemberAccount.render({ appendChild() {} });
  const b = { disabled: false, dataset: { out: "1" } };
  click({ target: { closest: (sel) => (sel.includes("button[data-out]") ? b : null) } });
  await new Promise(r => setTimeout(r, 5));
  return { html, log, toasts, b };
}
(async () => {
  const done = await signOutPage("ok");
  check("a staff account has a Sign out button near the top of the page", () => {
    assert.ok(done.html.includes('data-out="1"') && done.html.includes("cs.ac_logout"));
    assert.ok(done.html.indexOf('data-out="1"') < done.html.indexOf('class="ma-st"'), "above the channel cards");
  });
  check("signing out ends the session, then drops the kept chats, then shows the sign-in screen", () =>
    assert.deepEqual(done.log, ["POST /auth/logout", "chats", "reload"]));
  const off = await signOutPage("offline");
  check("a failed sign-out stays on the page, says so and can be pressed again", () => {
    assert.deepEqual(off.log, ["POST /auth/logout"]);
    assert.deepEqual(off.toasts, [["macc.net_err", true]]);
    assert.equal(off.b.disabled, false);
  });
  process.exit(failed ? 1 : 0);
})();
