// Claude Code card: Connect Claude works on every machine (owner's report 2026-11-30).
//
//     node tests/js/test_claude_signin_windows.js
//
// The owner's screenshot: "Not signed in", and under Connect Claude "This machine cannot get the token automatically".
// The card drew Connect Claude from `auth_token_auto`, which /claude/status never sent, so Windows (no pseudo-terminal)
// got a `setup-token` button that could only fail. Checked here, by pressing the real buttons:
//   1. Windows: Connect Claude is the full `claude auth login`, Paste a token stays one button away;
//   2. a Claude Code too old to sign in: an amber row, and the wait says it is being updated;
//   3. step 1 of Connect Claude failing on Linux: "Use a token instead" instead of a dead end.
//
// Test style: the harness of test_claude_login_then_token.js (the REAL card functions in a vm with a stub DOM).
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..", "..");
// 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
const SRC = fs.readFileSync(path.join(ROOT, "dashboard", "console-models.js"), "utf8");
const VI = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const EN = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));

const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra ? "  [" + extra + "]" : ""));
  if (!cond) fails.push(name);
}

function grab(head) {
  const i = SRC.indexOf(head);
  if (i === -1) return "";
  return SRC.slice(i, SRC.indexOf("\n  }\n", i) + 4);
}
const fnCard = grab("async function refreshClaudeCard(");
const fnUpd = grab("function drawClaudeUpdate(");
const fnBox = grab("function claudeTokenBox(");
const fnBind = grab("function bindClaudeToken(");
const iFlows = SRC.indexOf("  const CLAUDE_FLOWS");
const fnFlows = iFlows < 0 ? "" : SRC.slice(iFlows, SRC.indexOf("\n  }\n", SRC.indexOf("async function startClaudeToken", iFlows)) + 4);
check("the card's functions are in console-models.js", !!(fnCard && fnUpd && fnBox && fnBind && fnFlows));

// ---- stub DOM: one node per id and per data- attribute, made again on every render ----
// Redrawing a node drops what was inside it, like the browser: everything a render made after the node's own id (the
// card's markup nests that way) or made by the node's earlier render.
function makeDom() {
  const byId = {}, byAttr = {}, made = new Map();   // node -> [render html, position]
  function drop(self) {
    for (const map of [byId, byAttr]) {
      for (const [k, n] of Object.entries(map)) {
        if (!made.has(n)) continue;   // the page's own nodes, drawn before the card
        const [html, at] = made.get(n);
        const own = html.indexOf('id="' + self.id + '"');
        if (html === self._html || (own >= 0 && at > own)) delete map[k];
      }
    }
  }
  function node(id) {
    return {
      id, className: "", textContent: "", value: "", disabled: false, hidden: false, onclick: null,
      style: {}, isConnected: true, _html: "",
      set innerHTML(v) {
        drop(this);
        this._html = v = String(v);
        for (const m of v.matchAll(/id="([^"]+)"/g)) { byId[m[1]] = node(m[1]); made.set(byId[m[1]], [v, m.index]); }
        for (const m of v.matchAll(/(data-[a-z-]+)="/g)) { byAttr[m[1]] = node(m[1]); made.set(byAttr[m[1]], [v, m.index]); }
      },
      get innerHTML() { return this._html; },
      querySelector(sel) {
        if (sel.startsWith("#")) return byId[sel.slice(1)] || null;
        const m = /^\[(data-[a-z-]+)\]$/.exec(sel);
        return m ? (byAttr[m[1]] || null) : null;
      },
      closest() { return null; },
      addEventListener() {},
      focus() {},
      insertAdjacentHTML(where, v) { this.innerHTML = this._html + v; },
    };
  }
  const el = node("page");
  for (const id of ["cliStatus", "cliAction", "cliUpd"]) byId[id] = node(id);
  return { el, byId, byAttr };
}

function load(answers) {
  const calls = { fetch: [], render: 0 };
  const ctx = {
    t: (k, v) => k + (v ? JSON.stringify(v) : ""),
    esc: (s) => String(s == null ? "" : s),
    SECRET_ATTRS: (SRC.match(/const SECRET_ATTRS = '([^']+)'/) || [])[1],   // key boxes are masked text (2026-12-06)
    safeHref: (u) => u,
    Icons: { warn: (s) => "WARN:" + s },
    CHECK_ICON: "",
    LOC: () => "en-US",
    infoBtn: () => '<button class="info-i"></button>',
    infoBody: (h) => '<div class="info-body">' + h + "</div>",
    renderModelsCloudTab: () => { calls.render++; },
    takeAcctName: () => "",
    savePlanName: async () => {},
    ic: (n) => '<svg data-ic="' + n + '"></svg>',
    acctNameTag: () => "",
    acctLine: () => "",
    acctNameField: () => "",
    saveSetting: async () => ({ ok: true }),
    setTimeout: () => 0,
    clearTimeout: () => {},
    window: { addEventListener() {}, removeEventListener() {} },
    document: { hidden: false, addEventListener() {}, removeEventListener() {} },
    FormData: class { append(k, v) { this[k] = v; } },
    fetch: async (url, init) => {
      calls.fetch.push(url);
      const a = answers[url.split("?")[0]];
      return { json: async () => (typeof a === "function" ? a() : a || { ok: true }) };
    },
  };
  vm.createContext(ctx);
  vm.runInContext([fnUpd, fnBox, fnBind, fnFlows, fnCard].join("\n")
    + "\nthis.refreshClaudeCard = refreshClaudeCard; this.CLAUDE_FLOWS = CLAUDE_FLOWS;", ctx);
  return { ctx, calls };
}

const LINK = { ok: true, url: "https://claude.ai/oauth/authorize?x=1" };
const tick = () => new Promise((r) => setImmediate(r));
async function press(btn) { await btn.onclick(); for (let i = 0; i < 5; i++) await tick(); }
const WIN = { connected: false, auth_mode: "subscription", auth_token_auto: false, auth_login_first: false, cap_nhat: {} };

(async () => {
  // ---- 1. Windows: Connect Claude runs the full sign-in, never setup-token ----
  {
    const { ctx, calls } = load({ "/claude/status": WIN, "/claude/login-start": LINK, "/claude/login-code": { ok: true } });
    const { el, byId, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    const h = byId.cliAction.innerHTML;
    check("CANARY: Windows still has Connect Claude", !!byAttr["data-tok-get"] && h.includes("models.tok_connect"));
    check("and Paste a token as its own button", !!byAttr["data-tok-paste"]);
    check("the paste box stays folded until that button is pressed", /id="cliTokPaste" hidden/.test(h));
    check("the (i) gives the steps for this machine", h.includes("models.tok_info_manual") && !h.includes("models.tok_info_manual_on")
      && !h.includes("models.tok_info\""));
    await press(byAttr["data-tok-get"]);
    check("CANARY: Connect Claude on Windows starts `claude auth login`, not setup-token",
      calls.fetch.includes("/claude/login-start") && !calls.fetch.includes("/claude/token/start"), calls.fetch.join(","));
    const s = byId.cliTok.innerHTML;
    check("its step names the claude.ai connectors, with no step 1 of 2", s.includes("models.conn_s1_first")
      && !s.includes("models.tok_step1"));
    byId.cliTokCode.value = "code-1";
    await press(byId.cliTokCodeBtn);
    check("the code finishes the sign-in, no token step after it",
      calls.fetch.includes("/claude/login-code") && !calls.fetch.includes("/claude/token/start") && calls.render === 1);
  }
  {
    const { ctx } = load({ "/claude/status": { ...WIN, connected: true } });
    const { el, byId, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    check("Windows, signed in, no token: Paste a token, no setup-token button",
      !!byAttr["data-tok-paste"] && !byAttr["data-tok-get"]);
    check("its (i) does not say to click Connect Claude (there is no such button here)",
      byId.cliAction.innerHTML.includes("models.tok_info_manual_on"));
  }
  {
    const { ctx } = load({ "/claude/status": { ...WIN, auth_mode: "token", auth_token: { set: true, tail: "Q9zK" },
      auth_connectors: false } });
    const { el, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    check("Windows, token saved: a new token is pasted (no Get a new token that cannot run)",
      !!byAttr["data-tok-paste"] && !byAttr["data-tok-get"]);
  }

  // ---- 2. A Claude Code too old to sign in: updated in the background, the card asks again every few seconds ----
  {
    let waitMsg = "", n = 0;
    const box = {};
    const { ctx, calls } = load({ "/claude/status": { ...WIN, auth_token_auto: true, auth_login_first: true,
      cli_outdated: true, cli_version: "2.1.40" },
      "/claude/login-start": () => {
        n++;
        if (n < 3) return { ok: false, updating: true, version: "2.1.40", error: "updating" };
        waitMsg = box.msg && box.msg.textContent;
        return { ...LINK, cli_updated: { from: "2.1.40", to: "2.1.332" } };
      } });
    const waits = [];
    ctx.setTimeout = (fn, ms) => { if (ms === 4000) { waits.push(ms); fn(); } return 1; };
    const { el, byId, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    check("CANARY: the gate shows the old version in an amber row",
      /prov-tok-row warn[\s\S]*models\.cc_old\{"v":"2\.1\.40"\}/.test(byId.cliAction.innerHTML), byId.cliAction.innerHTML);
    box.msg = byId.cliTokMsg;
    await press(byAttr["data-tok-get"]);
    check("CANARY: while it updates, the card asks again every 4 s instead of holding one long request",
      n === 3 && waits.length === 2, JSON.stringify({ n, waits }));
    check("and says Claude Code is being updated first", /models\.cc_upd_first/.test(waitMsg || ""), waitMsg);
    check("the sign-in step then says the update is done", byId.cliTok.innerHTML.includes("models.cc_upd_signin")
      && byId.cliTok.innerHTML.includes("2.1.332") && calls.fetch.includes("/claude/login-start"));
  }
  {
    const { ctx } = load({ "/claude/status": { ...WIN, auth_token_auto: true, auth_login_first: true } });
    const { el, byId } = makeDom();
    await ctx.refreshClaudeCard(el);
    check("a recent Claude Code: no amber row", !byId.cliAction.innerHTML.includes("models.cc_old"));
  }

  // ---- 3. Step 1 failing on Linux: the token is one button away ----
  const LINUX = { ...WIN, auth_token_auto: true, auth_login_first: true };
  {
    const { ctx, calls } = load({ "/claude/status": LINUX, "/claude/login-start": { ok: false, error: "no link" },
      "/claude/token/start": LINK });
    const { el, byId, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    await press(byAttr["data-tok-get"]);
    check("a step 1 that cannot start says why", /WARN:no link/.test(byId.cliTokMsg.innerHTML || ""));
    check("CANARY: and offers Use a token instead", !!byAttr["data-tok-skip"] && byId.cliTokMsg.innerHTML.includes("models.tok_skip"));
    await press(byAttr["data-tok-skip"]);
    check("which runs setup-token alone (no step header)", calls.fetch.includes("/claude/token/start")
      && !byId.cliTok.innerHTML.includes("models.tok_step"));
  }
  {
    const { ctx } = load({ "/claude/status": LINUX, "/claude/login-start": { ok: false, outdated: true, error: "too old" } });
    const { el, byId, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    await press(byAttr["data-tok-get"]);
    check("a CLI too old for `claude auth login` still gets the token detour (setup-token works on it)",
      /WARN:too old/.test(byId.cliTokMsg.innerHTML || "") && !!byAttr["data-tok-skip"]);
  }
  {
    const { ctx, calls } = load({ "/claude/status": LINUX, "/claude/login-start": LINK,
      "/claude/login-poll": { ended: true, error: "ended" }, "/claude/token/start": LINK });
    ctx.setTimeout = (fn) => { ctx._next = fn; return 1; };
    const { el, byId, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    await press(byAttr["data-tok-get"]);
    await ctx._next();
    for (let i = 0; i < 5; i++) await tick();
    check("a step 1 that ended says why and offers the token", /WARN:ended/.test(byId.cliTokMsg2.innerHTML || "")
      && !!byAttr["data-tok-skip"]);
    await press(byAttr["data-tok-skip"]);
    check("Use a token instead starts setup-token", calls.fetch.includes("/claude/token/start"));
  }
  {
    const { ctx } = load({ "/claude/status": LINUX, "/claude/login-start": LINK, "/claude/login-code": { ok: false, error: "bad" } });
    const { el, byId, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    await press(byAttr["data-tok-get"]);
    byId.cliTokCode.value = "x";
    await press(byId.cliTokCodeBtn);
    check("a refused step 1 code: a new link, and the token as the other way", !!byAttr["data-tok-again"]
      && !!byAttr["data-tok-skip"]);
  }
  {
    const { ctx } = load({ "/claude/status": { ...LINUX, auth_login_first: false }, "/claude/token/start": { ok: false, error: "x" } });
    const { el, byAttr } = makeDom();
    await ctx.refreshClaudeCard(el);
    await press(byAttr["data-tok-get"]);
    check("the token's own failure has no token detour", !byAttr["data-tok-skip"]);
  }

  // ---- 4. Adding an extra account waits for the update the same way (no 60 s request that times out) ----
  {
    const i = SRC.indexOf("async function planLogin(");
    const body = i < 0 ? "" : SRC.slice(i, SRC.indexOf("\n    }\n", i));
    check("the extra-account sheet asks again while Claude Code updates", /for \(;;\) \{[\s\S]*\/plan-accounts\/login-start[\s\S]*r\.updating[\s\S]*setTimeout\(res, 4000\)/.test(body));
  }

  // ---- 5. Strings ----
  const KEYS = ["models.tok_info_manual", "models.tok_info_manual_on", "models.cc_old", "models.cc_upd_first", "models.cc_upd_signin", "models.tok_skip"];
  for (const [lang, tr] of [["vi", VI], ["en", EN]]) {
    check(lang + ": the new lines are translated", KEYS.every((k) => tr[k]));
    check(lang + ": no em or en dash in them", KEYS.every((k) => !/[\u2013\u2014]/.test(tr[k] || "")));
    check(lang + ": the lines outside (i) stay short", ["models.cc_old", "models.cc_upd_first", "models.cc_upd_signin",
      "models.tok_skip"].every((k) => (tr[k] || "").length <= 100));
  }

  console.log();
  if (fails.length) { console.log("FAILED " + fails.length + ": " + fails.join(" | ")); process.exit(1); }
  console.log("All passed");
})();
