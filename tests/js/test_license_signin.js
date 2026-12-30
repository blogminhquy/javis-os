// Paid Store packs: "I bought it or have a code": the purchase email sign-in (2026-12-22), and the one field that also
// takes a key or a gift code (2026-12-31).
//
//     node tests/js/test_license_signin.js
//
// Calls the real functions of packs.js on a small fake page (no jsdom in the repo: the fake keeps the HTML given to the
// dialog and hands out one stub per id found in it). What must hold:
//   - the first field checks the shape before anything is sent; a key is saved and installed from there, a gift code asks
//     for the email next and goes along with both calls;
//   - the code step: six boxes, six digits send by themselves (typed, pasted or filled in one box), "Send again" only
//     after 60 seconds, a wrong code keeps the boxes with one sentence under them;
//   - "Move to this machine?" with the last time and the moves left, then the move call;
//   - after sign-in the checklist, the usual install path (catalog, /packs/install-url with the catalog fingerprint,
//     the consent screen, then the open step) and the done screen with a button to the feature's page;
//   - every error kind is one plain sentence; the shop's `#license-handoff=` is cleared before anything, asked once,
//     and sent only on yes; console.js clears it before the member check and the lazy load;
//   - the locked page offers "I have bought it"; strings in vi and en; 48px buttons, 17px body, nothing under 16px.
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail).slice(0, 400)));
  if (!cond) fails.push(name);
}

// ---- the fake page ----
const els = {};
let focused = "";
function stub(id) {
  return { id, value: "", hidden: false, disabled: false, textContent: "", onclick: null, oninput: null, onpaste: null,
           onkeydown: null, focus() { focused = id; } };
}
function makeEl() {
  return {
    id: "", className: "", _html: "", onclick: null, style: {}, isConnected: true,
    classList: { add() {}, remove() {} }, querySelectorAll: () => [], appendChild() {},
    set innerHTML(h) {
      this._html = h;
      if (this.id !== "packModal") return;
      Object.keys(els).forEach(k => delete els[k]);
      (h.match(/ id="[^"]+"/g) || []).forEach(x => { const id = x.slice(5, -1); els[id] = stub(id); });
    },
    get innerHTML() { return this._html; },
  };
}
const MODAL = { el: null };
const doc = {
  getElementById: (id) => (id === "packModal" ? MODAL.el : (els[id] || null)),
  querySelector: () => null, querySelectorAll: () => [],
  createElement: () => makeEl(),
  body: { appendChild(el) { if (el && el.id === "packModal") { MODAL.el = el; el.innerHTML = el._html; } } },
};
const navs = [];
const win = { ic: (n) => "<svg data-i=\"" + n + "\"></svg>", Alpine: { store: () => ({ go(id) { navs.push(id); } }) },
              JavisNav: { go(id) { navs.push(id); } } };
const oldAlpine = globalThis.Alpine;
globalThis.Alpine = win.Alpine;
globalThis.location = { origin: "https://javis.example.vn", pathname: "/", search: "", hash: "" };
const SRC = fs.readFileSync(path.join(ROOT, "dashboard", "packs.js"), "utf8");
new Function("window", "document", "fetch", SRC)(win, doc, () => Promise.resolve({ json: () => Promise.resolve({}) }));
const P = win.JavisPacks || {};
const VI = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const EN = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));
const html = () => (MODAL.el ? MODAL.el.innerHTML : "");
const tick = () => new Promise(r => setTimeout(r, 0));
const say = (k, vars) => String(VI[k]).replace(/\{(\w+)\}/g, (m, n) => (vars && vars[n] != null ? String(vars[n]) : m));

const pack = (o) => Object.assign({ id: "javis.business", kind: "bundle", name: { vi: "Javis Business" },
  description: { vi: "d" }, tier: "code", verified: true, nguon: "kho", author: { name: "Javis" }, version: "1.0.0",
  download: { url: "https://api.javisos.com/api/packs/javis.business/1.0.0.zip", sha256: "a".repeat(64) },
  paid: { product: "javis.business", buy_url: "https://my.javisos.com/buy?product=javis.business" } }, o);

// A fake server: every POST is recorded and answered from `answers[url]` (a value or a function of the body).
function server(answers, extra) {
  const posts = [];
  const gets = [];
  let menuCalls = 0;
  const deps = Object.assign({
    post: (url, body) => {
      posts.push([url, body]);
      const a = answers[url];
      return Promise.resolve(typeof a === "function" ? a(body) : (a === undefined ? { ok: false } : a));
    },
    get: (url) => {
      gets.push(url);
      if (url.indexOf("/packs/store") === 0) {
        return Promise.resolve({ ok: true, license: { code_saved: true }, install_id: "0123456789abcdef0123456789abcdef",
                                 packs: [pack({ installed: false })] });
      }
      if (url === "/ui/plugin-menu") {
        menuCalls++;
        // Locked before the install; the pack's item shows up on the second read after it.
        if (menuCalls === 1) return Promise.resolve({ items: [], locked: [{ id: "lock:staff", slot: "staff", pack: "javis.business" }] });
        if (menuCalls === 2) return Promise.resolve({ items: [], locked: [] });
        return Promise.resolve({ items: [{ id: "ext:javis-business", unlocks: "staff" }], locked: [] });
      }
      return Promise.resolve(null);
    },
    wait: () => Promise.resolve(),
  }, extra || {});
  return { deps, posts, gets };
}

(async () => {
  // ---- shapes ----
  check("email: trimmed and lower-cased", P.emailShape("  Lan@CongTyMau.VN ") === "lan@congtymau.vn");
  ["", "lan", "lan@", "@x.vn", "lan@x", "lan x@y.vn", "lan@x..vn", "<a>@x.vn", "a@" + "x".repeat(250) + ".vn", null].forEach(x =>
    check("not an email: " + JSON.stringify(x), P.emailShape(x) === ""));
  check("email: an apostrophe in the name part is fine", P.emailShape("O'Brien@company.com") === "o'brien@company.com");
  const NONCE = "Abc_def-123456789012345678901234567890123ab";
  check("handoff nonce alone", P.handoffFromHash("#license-handoff=" + NONCE) === NONCE);
  check("handoff nonce after the Store page link", P.handoffFromHash("#p=packs#license-handoff=" + NONCE) === NONCE);
  check("a bad nonce is ignored", P.handoffFromHash("#license-handoff=short") === ""
    && P.handoffFromHash("#license-handoff=<script>aaaaaaaaaaaaaaaa") === "" && P.handoffFromHash("#p=packs") === "");

  // ---- every kind is one plain sentence ----
  const kinds = ["bad_email", "bad_code", "bad_token", "bad_request", "wrong_code", "code_expired", "too_many_tries", "no_plan",
    "ended", "locked", "link_expired", "throttled", "network", "failed", "not_listed", "gift_wrong", "gift_off", "gift_expired",
    "gift_full", "gift_used", "gift_rate"];
  kinds.forEach(k => check("kind " + k + " has its sentence", P.signinError({ ok: false, kind: k }) === VI["store.signin.err." + k]));
  const lim = P.signinError({ ok: false, kind: "move_limit", next_move_at: 1797900000 });
  check("move_limit names the date", /\d{2}\/\d{2}\/\d{4}/.test(lim) && lim.indexOf("{date}") < 0, lim);
  check("move_limit without a date still reads", P.signinError({ ok: false, kind: "move_limit" }) === VI["store.signin.err.move_limit_nodate"]);
  check("no answer at all reads network", P.signinError({ ok: false, error: "TypeError: Failed to fetch" }) === VI["store.signin.err.network"]);
  check("the session check keeps its own words", P.signinError({ ok: false, need_password: false, error: "Cần đăng nhập" }) === "Cần đăng nhập");

  // ---- step 1: the email ----
  let srv = server({ "/packs/license-signin/start": { ok: true } });
  let now = 1000000;
  srv.deps.now = () => now;
  P.signIn(pack({}), srv.deps);
  check("email step: the title names the pack", html().indexOf(say("store.signin.title", { name: "Javis Business" })) >= 0, html());
  check("first step: one field for an email, a key or a gift code, and Continue", !!els.sgnEmail && !!els.sgnSend
    && (html().match(/<input /g) || []).length === 1 && html().indexOf('inputmode="email"') >= 0
    && html().indexOf(VI["store.signin.next"]) >= 0 && html().indexOf(VI["store.signin.any_label"]) >= 0);
  check("email step: the longer explanation sits behind the (i)", html().indexOf('class="info-body"') >= 0
    && html().indexOf(VI["store.signin.any_info"]) > html().indexOf('class="info-body"'));
  check("first step: no second way to look for", !els.sgnKey && (html().match(/<button /g) || []).length === 3, html());
  check("email step: the field has focus", focused === "sgnEmail");
  els.sgnEmail.value = "lan@";
  await els.sgnSend.onclick();
  check("a bad email is refused on the page, nothing sent", srv.posts.length === 0 && els.sgnError.hidden === false
    && els.sgnError.textContent === VI["store.signin.err.bad_any"]);
  els.sgnEmail.value = " Lan@CongTyMau.vn ";
  await els.sgnSend.onclick();
  await tick();
  check("Send code posts the email once, in one form", srv.posts.length === 1 && srv.posts[0][0] === "/packs/license-signin/start"
    && srv.posts[0][1].email === "lan@congtymau.vn" && Object.keys(srv.posts[0][1]).join() === "email", srv.posts);

  // ---- step 2: the code ----
  check("code step: sent to the email", html().indexOf(say("store.signin.sent_to", { email: "lan@congtymau.vn" })) >= 0);
  check("code step: six boxes, numeric, the first takes the phone's one-time code",
    [0, 1, 2, 3, 4, 5].every(i => !!els["sgnC" + i]) && !els.sgnC6 && (html().match(/inputmode="numeric"/g) || []).length === 6
    && /id="sgnC0"[^>]*autocomplete="one-time-code"/.test(html()));
  check("code step: Send again waits 60 seconds", els.sgnRetry.disabled === true
    && els.sgnRetry.textContent === say("store.signin.resend_in", { s: 60 }), els.sgnRetry);
  check("code step: the first box has focus", focused === "sgnC0");
  now += 61000;
  P.signinState().tick();
  check("after 60 seconds Send again is open", els.sgnRetry.disabled === false && els.sgnRetry.textContent === VI["store.signin.resend"]);
  await els.sgnRetry.onclick();
  await tick();
  check("Send again asks for a new code", srv.posts.length === 2 && srv.posts[1][0] === "/packs/license-signin/start"
    && srv.posts[1][1].email === "lan@congtymau.vn");
  check("...and waits again", els.sgnRetry.disabled === true);

  // typed one by one: nothing goes out before the sixth digit
  let verifyAnswer = { ok: false, kind: "wrong_code" };
  srv = server({ "/packs/license-signin/start": { ok: true }, "/packs/license-signin/verify": () => verifyAnswer });
  srv.deps.now = () => now;
  P.signIn(pack({}), srv.deps);
  els.sgnEmail.value = "lan@congtymau.vn";
  await els.sgnSend.onclick();
  await tick();
  "48291".split("").forEach((d, i) => { els["sgnC" + i].value = d; els["sgnC" + i].oninput(); });
  check("five digits: nothing sent yet, focus moves on", srv.posts.length === 1 && focused === "sgnC5");
  els.sgnC5.value = "3";
  els.sgnC5.oninput();
  await tick();
  check("the sixth digit sends the code by itself", srv.posts.length === 2 && srv.posts[1][0] === "/packs/license-signin/verify"
    && srv.posts[1][1].code === "482913" && srv.posts[1][1].email === "lan@congtymau.vn", srv.posts);
  check("a wrong code: the boxes stay with one sentence", !!els.sgnC0 && html().indexOf(VI["store.signin.err.wrong_code"]) >= 0
    && (html().match(/class="sgn-error"/g) || []).length === 1);
  els.sgnC2.value = "x";
  els.sgnC2.oninput();
  check("a letter is not kept", els.sgnC2.value === "");

  // pasted
  await els.sgnC0.onpaste({ clipboardData: { getData: () => " 482 913 " }, preventDefault() {} });
  await tick();
  check("a pasted code fills the boxes and sends", srv.posts.length === 3 && srv.posts[2][1].code === "482913");
  // filled into one box (the phone's one-time code)
  verifyAnswer = { ok: false, kind: "code_expired" };
  els.sgnC0.value = "123456";
  els.sgnC0.oninput();
  await tick();
  check("six digits in one box spread out and send", srv.posts.length === 4 && srv.posts[3][1].code === "123456");
  check("an expired code says to send again", html().indexOf(VI["store.signin.err.code_expired"]) >= 0);
  els.sgnChangeEmail.onclick();
  check("Change email goes back with the email kept", !!els.sgnEmail && /id="sgnEmail"[^>]*value="lan@congtymau.vn"/.test(html()));

  // ---- move to this machine ----
  verifyAnswer = { ok: false, kind: "other_machine", last_seen: 1797800000, moves_left: 2, move_token: "MoveTok_0123456789abcdef" };
  let moveAnswer = { ok: false, kind: "move_limit", next_move_at: 1797900000 };
  srv = server({ "/packs/license-signin/start": { ok: true }, "/packs/license-signin/verify": () => verifyAnswer,
                 "/packs/license-signin/move": () => moveAnswer });
  P.signIn(pack({}), srv.deps);
  els.sgnEmail.value = "lan@congtymau.vn";
  await els.sgnSend.onclick();
  els.sgnC0.value = "482913";
  els.sgnC0.oninput();
  await tick();
  check("other machine: asks Move to this machine?", html().indexOf(VI["store.signin.move_title"]) >= 0
    && html().indexOf(say("store.signin.moves_left", { n: 2 })) >= 0 && /\d{2}\/\d{2}\/\d{4}/.test(html())
    && !!els.sgnMoveYes && !!els.sgnCancel, html());
  check("...with Move and Cancel only", html().indexOf(VI["store.signin.move_yes"]) >= 0 && srv.posts.every(p => p[0] !== "/packs/license-signin/move"));
  await els.sgnMoveYes.onclick();
  await tick();
  check("Move sends the move token", srv.posts.some(p => p[0] === "/packs/license-signin/move" && p[1].move_token === "MoveTok_0123456789abcdef"));
  check("move limit: one sentence, no Start over", html().indexOf(VI["store.signin.err.move_limit"].split("{date}")[0]) >= 0
    && !els.sgnStartOver && !!els.sgnCloseBtn);

  // ---- signed in: checklist, the usual install path, done ----
  moveAnswer = { ok: true, product: "javis.business", seats: 10, paid_until: 1797900000, token: "JM-should-never-be-here" };
  let consentArgs = null;
  const snapshots = [];
  srv = server({ "/packs/license-signin/start": { ok: true }, "/packs/license-signin/verify": () => verifyAnswer,
                 "/packs/license-signin/move": () => moveAnswer,
                 "/packs/install-url": { ok: true, id: "javis.business", sha256: "a".repeat(64), tier: "code" } },
               { consent: (d, el, tuTep, tuy) => { consentArgs = { d, tuy }; } });
  const realWait = srv.deps.wait;
  srv.deps.wait = () => { snapshots.push(html()); return realWait(); };
  P.signIn(pack({}), srv.deps);
  els.sgnEmail.value = "lan@congtymau.vn";
  await els.sgnSend.onclick();
  els.sgnC0.value = "482913";
  els.sgnC0.oninput();
  await tick();
  await els.sgnMoveYes.onclick();
  for (let i = 0; i < 5; i++) await tick();
  const urlPost = srv.posts.find(p => p[0] === "/packs/install-url");
  check("the catalog is read again after sign-in", srv.gets.some(u => u.indexOf("/packs/store?refresh=1") === 0), srv.gets);
  check("the usual download path, with the catalog fingerprint", urlPost && urlPost[1].url === pack({}).download.url
    && urlPost[1].expect_sha256 === "a".repeat(64), urlPost);
  check("then the same consent screen as any Store install", !!consentArgs && consentArgs.d._tin && consentArgs.d._tin.id === "javis.business"
    && typeof consentArgs.tuy.sauKhiCai === "function");
  check("nothing is installed without that screen", srv.posts.every(p => p[0] !== "/packs/install"));
  await consentArgs.tuy.sauKhiCai({ ok: true });
  for (let i = 0; i < 5; i++) await tick();
  const during = snapshots[0] || "";
  check("checklist while opening: account and download done, open in progress",
    /data-sgn-step="account" data-sgn-state="done"/.test(during) && /data-sgn-step="download" data-sgn-state="done"/.test(during)
    && /data-sgn-step="open" data-sgn-state="doing"/.test(during), during);
  check("checklist words", during.indexOf(VI["store.signin.step.account"]) >= 0
    && during.indexOf(say("store.signin.step.download", { name: "Javis Business" })) >= 0 && during.indexOf(VI["store.signin.step.open"]) >= 0);
  check("done: the pack is open, with the plan", html().indexOf(say("store.signin.done_title", { name: "Javis Business" })) >= 0
    && html().indexOf(say("store.signin.plan", { seats: 10, date: "" }).trim()) >= 0, html());
  check("done: a button to the Staff page", !!els.sgnOpenPage && html().indexOf(say("store.signin.open_page", { page: VI["lock.staff.label"] })) >= 0);
  check("no token anywhere on screen", [html(), during].concat(snapshots).every(h => h.indexOf("JM-") < 0));
  els.sgnOpenPage.onclick();
  check("...which opens the pack's own page", navs[navs.length - 1] === "ext:javis-business", navs);

  // already installed (a code saved later): straight to done
  srv = server({ "/packs/license-signin/start": { ok: true },
                 "/packs/license-signin/verify": { ok: true, product: "javis.business", seats: 3, paid_until: 1797900000 } });
  srv.deps.get = (url) => url.indexOf("/packs/store") === 0
    ? Promise.resolve({ ok: true, license: { code_saved: true }, packs: [pack({ installed: true })] })
    : Promise.resolve({ items: [{ id: "ext:javis-business", unlocks: "staff" }], locked: [] });
  P.signIn(pack({ installed: true }), srv.deps);
  els.sgnEmail.value = "lan@congtymau.vn";
  await els.sgnSend.onclick();
  els.sgnC0.value = "482913";
  els.sgnC0.oninput();
  for (let i = 0; i < 6; i++) await tick();
  check("an installed pack is not downloaded again", srv.posts.every(p => p[0] !== "/packs/install-url")
    && html().indexOf(say("store.signin.done_title", { name: "Javis Business" })) >= 0);

  // a download refused
  srv = server({ "/packs/license-signin/start": { ok: true },
                 "/packs/license-signin/verify": { ok: true, product: "javis.business", seats: 3, paid_until: 1797900000 },
                 "/packs/install-url": { ok: false, stage: "download", error: "Không tải được (502)" } });
  P.signIn(pack({}), srv.deps);
  els.sgnEmail.value = "lan@congtymau.vn";
  await els.sgnSend.onclick();
  els.sgnC0.value = "482913";
  els.sgnC0.oninput();
  for (let i = 0; i < 6; i++) await tick();
  check("a failed download: the step marked, the server's sentence, Close", /data-sgn-step="download" data-sgn-state="fail"/.test(html())
    && html().indexOf("Không tải được (502)") >= 0 && !!els.sgnCloseBtn);

  // ---- plan errors: one sentence and the one way on ----
  for (const k of ["no_plan", "ended", "locked"]) {
    srv = server({ "/packs/license-signin/start": { ok: true }, "/packs/license-signin/verify": { ok: false, kind: k } });
    P.signIn(pack({}), srv.deps);
    els.sgnEmail.value = "lan@congtymau.vn";
    await els.sgnSend.onclick();
    els.sgnC0.value = "482913";
    els.sgnC0.oninput();
    await tick();
    check(k + ": one sentence and the shop", html().indexOf(VI["store.signin.err." + k]) >= 0 && !!els.sgnShop
      && /id="sgnShop" href="https:\/\/my\.javisos\.com\/" target="_blank" rel="noopener noreferrer"/.test(html())
      && !els.sgnC0, html());
  }
  srv = server({ "/packs/license-signin/start": { ok: false, kind: "throttled" } });
  P.signIn(pack({}), srv.deps);
  els.sgnEmail.value = "lan@congtymau.vn";
  await els.sgnSend.onclick();
  check("throttled on send: the sentence under the field", els.sgnError.textContent === VI["store.signin.err.throttled"] && !!els.sgnEmail);

  // closing stops everything
  let late = null;
  srv = server({ "/packs/license-signin/start": () => new Promise(r => { late = r; }) });
  P.signIn(pack({}), srv.deps);
  els.sgnEmail.value = "lan@congtymau.vn";
  const pending = els.sgnSend.onclick();
  els.sgnCancel.onclick();
  const closedHtml = html();
  late({ ok: true });
  await pending;
  check("closed while waiting: a late answer draws nothing", html() === closedHtml && P.signinState().closed === true);

  // ---- a gift code: the email next, then the same 6-digit code (2026-12-31) ----
  check("gift code: any way of typing it", ["JAVIS-ABCD-EFGH-2345", "javis abcd efgh 2345", "abcdefgh2345", " JAVISABCDEFGH2345 "]
    .every(x => P.giftCode(x) === "JAVIS-ABCD-EFGH-2345"));
  check("not a gift code", ["JB-AB12-CD34", "JAVIS-ABCD-EFGH", "JAVIS-ABCD-EFGH-1234", "lan@congtymau.vn", "", null].every(x => P.giftCode(x) === ""));
  const GIFT = "JAVIS-ABCD-EFGH-2345";
  let startAnswer = { ok: true };
  let giftVerify = { ok: true, product: "javis.business", seats: 10, paid_until: 1797900000, gift: "used" };
  const giftServer = () => {
    const v = server({ "/packs/license-signin/start": () => startAnswer, "/packs/license-signin/verify": () => giftVerify });
    v.deps.get = (url) => url.indexOf("/packs/store") === 0
      ? Promise.resolve({ ok: true, license: { code_saved: true }, packs: [pack({ installed: true })] })
      : Promise.resolve({ items: [{ id: "ext:javis-business", unlocks: "staff" }], locked: [] });
    return v;
  };
  srv = giftServer();
  P.signIn(pack({}), srv.deps);
  els.sgnEmail.value = "javis abcd efgh 2345";
  await els.sgnSend.onclick();
  check("gift: nothing sent yet, the email is asked with the code in view", srv.posts.length === 0 && !!els.sgnGiftEmail
    && html().indexOf(GIFT) >= 0 && html().indexOf(VI["store.signin.gift_title"]) >= 0
    && html().indexOf(VI["store.signin.gift_note"]) >= 0 && focused === "sgnGiftEmail", html());
  els.sgnGiftEmail.value = "lan";
  await els.sgnSend.onclick();
  check("gift: a bad email is refused on the page", srv.posts.length === 0 && els.sgnError.textContent === VI["store.signin.err.bad_email"]);
  els.sgnGiftEmail.value = " Lan@CongTyMau.vn";
  await els.sgnSend.onclick();
  check("gift: the email and the code go together", srv.posts.length === 1 && srv.posts[0][0] === "/packs/license-signin/start"
    && srv.posts[0][1].email === "lan@congtymau.vn" && srv.posts[0][1].gift === GIFT && !!els.sgnC0, srv.posts);
  els.sgnChangeEmail.onclick();
  check("gift: Change email keeps the gift code", !!els.sgnGiftEmail && html().indexOf(GIFT) >= 0
    && /id="sgnGiftEmail"[^>]*value="lan@congtymau.vn"/.test(html()));
  els.sgnGiftEmail.value = "lan@congtymau.vn";    // the fake page does not read `value` out of the HTML
  await els.sgnSend.onclick();
  els.sgnC0.value = "482913";
  els.sgnC0.oninput();
  for (let i = 0; i < 6; i++) await tick();
  const gv = srv.posts.find(p => p[0] === "/packs/license-signin/verify");
  check("gift: verify carries the gift code too", gv && gv[1].gift === GIFT && gv[1].code === "482913" && gv[1].email === "lan@congtymau.vn", srv.posts);
  check("gift: done, with the plan and nothing about a kept code", html().indexOf(say("store.signin.done_title", { name: "Javis Business" })) >= 0
    && html().indexOf(VI["store.signin.gift_kept"]) < 0, html());

  giftVerify = Object.assign({}, giftVerify, { gift: "kept" });
  const throughGift = async () => {
    srv = giftServer();
    P.signIn(pack({}), srv.deps);
    els.sgnEmail.value = GIFT;
    await els.sgnSend.onclick();
    els.sgnGiftEmail.value = "lan@congtymau.vn";
    await els.sgnSend.onclick();
    if (!els.sgnC0) return;
    els.sgnC0.value = "482913";
    els.sgnC0.oninput();
    for (let i = 0; i < 6; i++) await tick();
  };
  await throughGift();
  check("gift: an email that already has a plan is told the code was not used", html().indexOf(VI["store.signin.gift_kept"]) >= 0, html());
  for (const k of ["gift_wrong", "gift_off", "gift_expired", "gift_full", "gift_rate"]) {
    startAnswer = { ok: false, kind: k };
    await throughGift();
    check(k + ": back at the first field, the code still in it, one sentence", !!els.sgnEmail && !els.sgnC0
      && /id="sgnEmail"[^>]*value="JAVIS-ABCD-EFGH-2345"/.test(html()) && html().indexOf(VI["store.signin.err." + k]) >= 0, html());
  }
  startAnswer = { ok: true };
  giftVerify = { ok: false, kind: "gift_full" };
  await throughGift();
  check("a gift code that filled up meanwhile: the same way back", !!els.sgnEmail && html().indexOf(VI["store.signin.err.gift_full"]) >= 0);
  startAnswer = { ok: false, kind: "network" };
  await throughGift();
  check("gift: no answer stays on the email step", !!els.sgnGiftEmail && els.sgnError.textContent === VI["store.signin.err.network"]);
  srv = giftServer();
  P.signIn(pack({}), srv.deps);
  els.sgnEmail.value = GIFT;
  await els.sgnSend.onclick();
  els.sgnChangeGift.onclick();
  check("gift: Change gift code goes back to the first field", !!els.sgnEmail && /value="JAVIS-ABCD-EFGH-2345"/.test(html()));
  startAnswer = { ok: true };
  els.sgnEmail.value = "lan@congtymau.vn";
  await els.sgnSend.onclick();
  check("...and an email typed instead carries no gift code", srv.posts.length === 1 && !("gift" in srv.posts[0][1]), srv.posts);

  // a saved key goes on to the install, the same checklist as the email sign-in (0.795.0 closed the form and stopped)
  const byKey = async (answers, extra) => {
    const v = server(Object.assign({ "/packs/license-code": { ok: true, code_saved: true } }, answers), extra);
    P.signIn(pack({}), v.deps);
    els.sgnEmail.value = "jb-ab12-cd34";
    await els.sgnSend.onclick();
    return v;
  };
  const READY = { ok: true, id: "javis.business", sha256: "a".repeat(64), tier: "code" };
  let agree = null;
  srv = await byKey({ "/packs/install-url": READY }, { consent: (d, el, t, o) => { agree = o; } });
  check("key: the code is saved, then the pack is fetched with the catalog fingerprint",
    srv.posts.map(p => p[0]).join() === "/packs/license-code,/packs/install-url" && srv.posts[0][1].code === "JB-AB12-CD34"
    && srv.posts[1][1].expect_sha256 === "a".repeat(64), srv.posts);
  check("key: the usual consent screen is asked", !!agree && typeof agree.sauKhiCai === "function");
  check("key: the first row says the code is in, not that an account was checked",
    html().indexOf(VI["store.paid.saved"]) >= 0 && html().indexOf(VI["store.signin.step.account"]) < 0, html());
  await agree.sauKhiCai();
  check("key: installed, the page the pack opens is offered", !!els.sgnOpenPage, html());

  srv = await byKey({ "/packs/install-url": { ok: false, stage: "download", license: "wrong", error: "Mã chưa đúng." } });
  check("key refused by the cloud: the reason and Change code", html().indexOf("Mã chưa đúng.") >= 0 && !!els.pkNhapLai, html());
  srv = await byKey({ "/packs/install-url": { ok: false, stage: "download", license: "refused", error: "Mã hết hạn." } });
  check("key no longer valid: the reason, the shop link and Change code", html().indexOf("Mã hết hạn.") >= 0
    && !!els.pkGiaHan && !!els.pkNhapLai, html());
  // a pack already installed: the code is still checked, and nothing is installed again
  const here = { get: (url) => Promise.resolve(url.indexOf("/packs/store") === 0
    ? { ok: true, license: { code_saved: true }, packs: [pack({ installed: true })] } : { items: [], locked: [] }) };
  srv = await byKey({ "/packs/install-url": { ok: false, stage: "download", license: "wrong", error: "Mã chưa đúng." } }, here);
  check("installed pack, wrong key: never told it is open", html().indexOf("Mã chưa đúng.") >= 0 && !!els.pkNhapLai
    && html().indexOf(say("store.signin.done_title", { name: "Javis Business" })) < 0, html());
  let again = 0, said = "";
  win.JavisToast = (m) => { said = m; };
  srv = await byKey({ "/packs/install-url": READY }, Object.assign({ consent: () => { again++; } }, here));
  check("installed pack, good key: says it is saved, installs nothing", said === VI["store.paid.saved"] && again === 0
    && P.signinState().closed === true);
  srv = await byKey({ "/packs/install-url": { ok: false, stage: "download", error: "Không tải được (502)" } }, here);
  check("installed pack, key not checked: the reason is shown, not only that it is saved",
    html().indexOf("Không tải được (502)") >= 0 && P.signinState().closed === false, html());
  srv = await byKey({}, { get: () => Promise.resolve(null) });
  check("no answer from the catalog: reads network, not that the Store lacks the pack",
    html().indexOf(VI["store.signin.err.network"]) >= 0 && html().indexOf(VI["store.signin.err.not_listed"]) < 0, html());
  // "Change code" after a refusal goes on to the install too
  {
    let first = true, asked = false;
    const v = await byKey({ "/packs/install-url": () => {
      if (!first) return READY;
      first = false;
      return { ok: false, stage: "download", license: "wrong", error: "Mã chưa đúng." };
    } }, { consent: () => { asked = true; } });
    const flow = els.pkNhapLai.onclick();
    els.pkMa.value = "JB-CD34-EF56";
    await els.pkMaLuu.onclick();
    await flow;
    check("Change code after a refusal: the new code is saved and the install asked", asked
      && v.posts.filter(p => p[0] === "/packs/license-code").pop()[1].code === "JB-CD34-EF56", v.posts);
  }
  // the shop's #license-code= link goes on to the install
  {
    let asked = false;
    const v = server({ "/packs/license-code": { ok: true, code_saved: true }, "/packs/install-url": READY });
    await P.acceptLicenseLink("#license-code=JB-AB12-CD34", Object.assign({}, v.deps, { saved: false,
      ask: () => Promise.resolve(true), consent: () => { asked = true; } }));
    for (let i = 0; i < 5; i++) await tick();
    check("the shop's code link: saved, then the install is asked", asked, v.posts);
  }
  check("the card's Enter and Change code run the same flow",
    /act === "nhapma" \|\| act === "doima"\) return enterCode\(g\);/.test(SRC));
  // Enter pressed twice while the first save is on its way
  {
    const v = server({ "/packs/license-code": { ok: true, code_saved: true }, "/packs/install-url": READY });
    P.signIn(pack({}), v.deps);
    els.sgnEmail.value = "JB-AB12-CD34";
    const box = els.sgnEmail;
    box.onkeydown({ key: "Enter" });
    box.onkeydown({ key: "Enter" });
    await tick();
    check("Enter twice saves once", v.posts.filter(p => p[0] === "/packs/license-code").length === 1, v.posts);
  }
  srv = await byKey({ "/packs/install-url": { ok: false, stage: "download", error: "Không tải được (502)" } });
  check("key saved, download failed: the reason stays on screen", html().indexOf("Không tải được (502)") >= 0 && !!els.sgnCloseBtn, html());
  srv = await (async () => {
    const v = server({ "/packs/license-code": { ok: false, error: "Cần đăng nhập" } });
    P.signIn(pack({}), v.deps);
    els.sgnEmail.value = "JB-AB12-CD34";
    await els.sgnSend.onclick();
    return v;
  })();
  check("key not saved: the field stays with the reason, the button works again, nothing is fetched",
    els.sgnError.textContent === "Cần đăng nhập" && els.sgnError.hidden === false && els.sgnSend.disabled === false
    && srv.posts.length === 1, srv.posts);

  // ---- the shop's way back ----
  const replaced = [];
  globalThis.history = { replaceState: (a, b, url) => { replaced.push(url); globalThis.location.hash = ""; } };
  globalThis.location.hash = "#p=packs#license-handoff=" + NONCE;
  srv = server({ "/packs/license-signin/handoff": { ok: false, kind: "link_expired" } });
  let hashWhenAsked = null, shown = null;
  let res = await P.acceptHandoffLink(globalThis.location.hash, Object.assign({}, srv.deps, {
    ask: (o) => { hashWhenAsked = globalThis.location.hash; shown = o; return Promise.resolve(false); } }));
  check("handoff: the nonce leaves the address bar before the question", replaced.length === 1 && replaced[0] === "/" && hashWhenAsked === "");
  check("handoff: asked once, no means nothing sent", res === "declined" && srv.posts.length === 0);
  check("handoff: the question", shown && shown.canhTieu === say("store.signin.handoff_q", { name: "Javis Business" })
    && shown.than.indexOf(VI["store.signin.handoff_body"]) >= 0 && shown.co === VI["store.signin.handoff_yes"], shown);
  check("handoff: a saved key is said to be replaced", shown && shown.than.indexOf(VI["store.signin.handoff_replace"]) >= 0);
  shown = null;
  await P.acceptHandoffLink("#license-handoff=" + NONCE, Object.assign({}, srv.deps, {
    get: () => Promise.resolve({ ok: true, license: { code_saved: false }, packs: [pack({ installed: false })] }),
    ask: (o) => { shown = o; return Promise.resolve(false); } }));
  check("handoff: nothing saved, no replace sentence", shown && shown.than.indexOf(VI["store.signin.handoff_replace"]) < 0);
  globalThis.location.hash = "#license-handoff=" + NONCE;
  res = await P.acceptHandoffLink(globalThis.location.hash, Object.assign({}, srv.deps, { ask: () => Promise.resolve(true) }));
  check("handoff: yes sends the nonce once", srv.posts.length === 1 && srv.posts[0][0] === "/packs/license-signin/handoff"
    && srv.posts[0][1].nonce === NONCE && Object.keys(srv.posts[0][1]).join() === "nonce");
  check("handoff refused: one sentence and Start over", res === "link_expired" && html().indexOf(VI["store.signin.err.link_expired"]) >= 0
    && !!els.sgnStartOver);
  res = await P.acceptHandoffLink("#license-handoff=bad", Object.assign({}, srv.deps, { ask: () => Promise.resolve(true) }));
  check("handoff: a bad nonce asks nothing", res === "none" && srv.posts.length === 1);
  srv = server({ "/packs/license-signin/handoff": { ok: true, product: "javis.business", seats: 10, paid_until: 1797900000 },
                 "/packs/install-url": { ok: true, id: "javis.business", sha256: "a".repeat(64) } },
               { consent: (d, el, t, tuy) => tuy.sauKhiCai({ ok: true }) });
  res = await P.acceptHandoffLink("#license-handoff=" + NONCE, Object.assign({}, srv.deps, { ask: () => Promise.resolve(true) }));
  for (let i = 0; i < 6; i++) await tick();
  check("handoff accepted: the same checklist to the done screen", res === "signed_in"
    && html().indexOf(say("store.signin.done_title", { name: "Javis Business" })) >= 0);
  delete globalThis.history;

  // ---- console.js: the handoff fragment is cleared first, members never get past it ----
  const CON = fs.readFileSync(path.join(ROOT, "dashboard", "console.js"), "utf8");
  const at = CON.indexOf("license-(?:code|handoff)=/.test(h)");
  const block = CON.slice(at, at + 900);
  check("console.js routes the handoff to the Store", at > 0 && block.indexOf("acceptHandoffLink(h)") >= 0 && block.indexOf('go("packs")') >= 0);
  check("console.js clears it before the member check and the lazy load", block.indexOf("dropLicenseFragment();") >= 0
    && block.indexOf("dropLicenseFragment();") < block.indexOf("isMember()") && block.indexOf("dropLicenseFragment();") < block.indexOf("JavisNapCham"));
  check("console.js never runs it for a member", block.indexOf("if (isMember()) return;") < block.indexOf("acceptHandoffLink"));
  check("the fragment rule covers code and handoff", /const LICENSE_FRAGMENT = \/\(\?:\^#\|\[#&\]\)license-\(\?:code\|handoff\)=\//.test(CON)
    && /license-\(\?:code\|handoff\)=/.test(SRC));
  check("console.js gives the Store a way to reload the menu", /window\.JavisReloadPluginMenu = \(\) => \{ if \(!isMember\(\)\) loadPluginMenu\(\); \}/.test(CON));

  // ---- the locked page offers "I have bought it" ----
  const node = () => ({ innerHTML: "", hidden: false, _c: {}, querySelector(sel) { return this._c[sel] || (this._c[sel] = node()); } });
  const lwin = { t: (k) => VI[k] || k, ic: () => "" };
  new Function("window", fs.readFileSync(path.join(ROOT, "dashboard", "locked-page.js"), "utf8"))(lwin);
  let signedFor = null;
  const el = node();
  lwin.JavisLockedPage.render(el, { slot: "staff", state: "upgrade", upgradeUrl: "https://javisos.com/business", store: true,
    pack: "javis.business" }, { store() {}, signin: (p) => { signedFor = p; }, back() {} });
  const acts = el._c[".lockpg-actions"];
  check("locked page: Buy Javis Business, then I have bought it", acts.innerHTML.indexOf(VI["lock.buy"]) >= 0
    && acts.innerHTML.indexOf(VI["store.signin.have_bought"]) > acts.innerHTML.indexOf(VI["lock.buy"]), acts.innerHTML);
  acts._c[".lockpg-signin"].onclick();
  check("...which opens the sign-in for that pack", signedFor === "javis.business");
  check("console.js passes the sign-in to the locked page", /signin: \(pack\) => \{/.test(CON) && CON.indexOf("signInPack(pack)") > 0);

  // ---- strings and style ----
  const keys = Object.keys(VI).filter(k => k.indexOf("store.signin.") === 0).concat(["lock.buy"]);
  check("every new string is in vi and en", keys.length >= 45 && keys.every(k => VI[k] && EN[k]), keys.filter(k => !EN[k]));
  check("no long dash in the new strings", keys.every(k => !/[\u2013\u2014]/.test(VI[k] + EN[k])));
  check("only the (i) text runs over 100 characters", keys.filter(k => VI[k].length > 100 || EN[k].length > 100).join() === "store.signin.any_info");
  check("placeholders match between vi and en", keys.every(k => (VI[k].match(/\{\w+\}/g) || []).sort().join() === (EN[k].match(/\{\w+\}/g) || []).sort().join()));
  const CSS = fs.readFileSync(path.join(ROOT, "dashboard", "console.css"), "utf8");
  check("dialog buttons are 48px, 16px words, one line", /\.pkm-chan \.mp-btn\.sgn-btn \{[^}]*min-height: 48px[^}]*font-size: 16px[^}]*white-space: nowrap/.test(CSS));
  check("the dialog body is 17px", /\.pkm-than\.sgn \{[^}]*font-size: 17px/.test(CSS));
  check("the key link and the checklist rows are 48px", /\.sgn-link \{[^}]*min-height: 48px[^}]*white-space: nowrap/.test(CSS)
    && /\.sgn-row \{[^}]*min-height: 48px/.test(CSS));
  const sgnRules = CSS.match(/\.(?:sgn-[a-z-]+|pkm-than\.sgn|pkm-canh\.sgn-ask|kho-link)[^{]*\{[^}]*\}/g) || [];
  const small = sgnRules.filter(r => (r.match(/font-size:\s*(\d+)px/g) || []).some(f => parseInt(f.replace(/\D/g, ""), 10) < 16));
  check("nothing under 16px in the sign-in rules", sgnRules.length > 10 && small.length === 0, small);
  check("the six boxes fit a phone: one row of six that can shrink", /\.sgn-boxes \{[^}]*repeat\(6, minmax\(0, 1fr\)\)/.test(CSS));
  check("the email field is 48px and 17px", /\.sgn-input \{[^}]*min-height: 48px[^}]*font-size: 17px/.test(CSS));

  globalThis.Alpine = oldAlpine;
  const st = P.signinState();
  if (st && st.timer) clearInterval(st.timer);
  console.log("");
  if (fails.length) {
    console.log("FAIL - test_license_signin: " + fails.length + ": " + fails.join("; "));
    process.exit(1);
  }
  console.log("OK - test_license_signin");
  process.exit(0);
})();
