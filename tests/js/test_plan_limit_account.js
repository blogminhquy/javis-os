/* The account pill and drop-down of the usage panel, and the API key panel (2026-12-18).

       node tests/js/test_plan_limit_account.js

Picking a model already picked the card, so the panel names the ACCOUNT that runs now, in a full-width pill; with
several accounts the pill opens a drop-down and one tap switches. API cards get the panel too: the key in use, the
balance where the provider gives one, what Javis measured spending.
*/
const fs = require("fs");
const path = require("path");
const L = require("../../dashboard/plan-limit.js");
const PA = require("../../dashboard/plan-account.js");
const ROOT = path.join(__dirname, "../..");
const src = fs.readFileSync(path.join(ROOT, "dashboard/plan-limit.js"), "utf8");
const pa = fs.readFileSync(path.join(ROOT, "dashboard/plan-account.js"), "utf8");
const html = fs.readFileSync(path.join(ROOT, "dashboard/index.html"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "dashboard/style.css"), "utf8");
const vi = require("../../dashboard/i18n/vi.json"), en = require("../../dashboard/i18n/en.json");
let fails = [];
function check(name, cond) { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); }

// ---- which cards get the key panel ----
["openrouter", "anthropic-api", "openai", "gemini", "groq", "deepseek", "ollama"].forEach((p) =>
  check(p + " is an API card with a key panel", L.isApi(p)));
["anthropic-cli", "openai-oauth", "grok-cli", "antigravity-cli", "ollama-local", "", "toString"].forEach((p) =>
  check((p || "(none)") + " is not", !L.isApi(p)));

// ---- a row's name and second line ----
check("a plan account is named by its e-mail first", PA.accName({ email: "a@b.co", label: "Work" }, 0, "plan").text === "a@b.co");
check("then by the name the owner gave it", PA.accName({ email: "", label: "Work" }, 1, "plan").text === "Work");
check("then by its number in the card's order", (() => {
  const n = PA.accName({}, 2, "plan"); return !n.text && n.key === "lim.acc_n" && n.vars.n === 3; })());
check("an API key is named by its label, never by anything that looks like the key", PA.accName({ label: "Main", tail: "…9f2c" }, 0, "api").text === "Main");
check("an unnamed key gets its number", PA.accName({ label: "" }, 0, "api").key === "lim.key_n");
check("second line: the plan of a sign-in, the tail of a key",
  PA.accTier({ plan: "Pro", tail: "x" }, "plan") === "Pro" && PA.accTier({ plan: "Pro", tail: "…9f2c" }, "api") === "…9f2c");

// ---- what a row says, and which rows can be picked ----
const now = 1792960000;
check("a resting account says until when", PA.accState({ resting_until: now + 60 }, now) === "lim.acc_rest");
check("a rest that is over says nothing", PA.accState({ resting_until: now - 60 }, now) === "");
check("switched off", PA.accState({ enabled: false }, now) === "lim.acc_off");
check("signed out", PA.accState({ signed_in: false }, now) === "lim.acc_out");
check("locked by the provider wins over everything", PA.accState({ locked: true, signed_in: false }, now) === "lim.acc_locked");
check("a switched-off or resting account can still be picked (the owner chooses it on purpose)",
  PA.canPick({ enabled: false }) && PA.canPick({ resting_until: now + 60 }));
check("a signed-out or locked one cannot, nor the one already running",
  !PA.canPick({ signed_in: false }) && !PA.canPick({ locked: true }) && !PA.canPick({ current: true }));

// ---- OpenRouter's own key limit as a meter ----
check("no limit on the key: no meter", L.keyMeter({ remaining: 3 }) === null && L.keyMeter(null) === null);
check("a limit: percent used, rounded", (() => { const m = L.keyMeter({ limit: 10, limit_used: 7.6 }); return m.pct === 76 && m.used === 7.6; })());
check("over the limit stays at 100%", L.keyMeter({ limit: 10, limit_used: 12 }).pct === 100);

// ---- wiring ----
check("the panel asks the server for the card's accounts", src.includes('fetch("/plan-limits/account?provider=" + encodeURIComponent(p))'));
check("one tap switches through the server", pa.includes('fetch("/plan-limits/use", { method: "POST", body: fd })'));
check("a switch reads the account list again, and the meters and plan name of a plan card",
  /reload: function \(\) \{ return fetchAcct\(true\)\.then\(function \(\) \{ return BRAIN\[provider\] \? refresh\(true, true\) : null; \}\); \}/.test(src)
  && /menuOpen = false;\s*return s\.reload\(\);/.test(pa));
check("names, e-mails and labels go in as text, never as markup",
  /el\("span", "lim-acc-n", nm\.text \|\| s\.tw\(nm\.key, nm\.vars\)\)/.test(pa) && /function el\(tag, cls, text\) \{[\s\S]*?e\.textContent = text;/.test(pa)
  && !/innerHTML = [^;]*(email|label|nm\.text)/.test(pa));
check("the billing link opens apart, with no opener", pa.includes('l.rel = "noopener noreferrer";') && pa.includes('l.target = "_blank";'));
check("the redraw after a tap waits for the other listeners (the sheet closes on a tap that left the page)",
  pa.includes("function repaintSoon(s) { setTimeout(function () { if (s.popOpen()) s.repaint(); }, 0); }")
  && /menuOpen = !menuOpen; useErr = ""; repaintSoon\(s\)/.test(pa));
check("a single sign-in that names nothing keeps the brand header instead of an empty pill",
  pa.includes('if (kind === "plan" && !multi && !nm.text && !tier) return;'));
check("one account: the pill is plain text, no caret; several: a button with the caret",
  pa.includes('el(multi ? "button" : "div", "lim-acc-btn" + (multi ? "" : " plain"))') && pa.includes("if (multi) { var cv = el("));
check("the drop-down ends with the way to add an account or a key (the Models page)",
  pa.includes('s.tw(kind === "api" ? "lim.key_add" : "lim.acc_add")') && pa.includes('window.JavisNav.go("models")'));
check("the sheet title follows the card", src.includes('api.titleKey = function () { return cur().brain ? "lim.title" : "lim.title_api"; };'));
check("a read forced after a switch waits for the read in flight and asks again (never takes the older answer)",
  src.includes("if (acctBusy) return force ? acctBusy.then(function () { return fetchAcct(true); }) : acctBusy;"));
check("a composer that moves on mid-fetch reads the new card", src.includes("if (provider !== p) return fetchAcct(true);"));
check("the drawing is a lazy group, loaded when the panel opens, not at start-up",
  /"planacct": \[\s*"\/static\/plan-account\.js\?v=\d+"\s*\]/.test(html) && !/<script[^>]*plan-account\.js/.test(html)
  && src.includes('window.JavisNapCham.cho("planacct")'));
check("taps in the panel go to the lazy file only once it drew the pill",
  src.includes("function onAcctClick(e) { var PA = window.JavisPlanAccount; return !!(PA && PA.click(e, ctx())); }"));

// ---- drawing, run for real on a small stand-in for the page (a variable that shadowed the panel state once broke
// every row with a sub line, which no text check saw) ----
function fakeDom() {
  function El(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {}; this.dataset = {}; this.className = "";
    this._text = ""; this.innerHTML = ""; this.hidden = false; this.disabled = false; this.parent = null;
  }
  El.prototype.appendChild = function (c) { c.parent = this; this.children.push(c); return c; };
  El.prototype.setAttribute = function (k, v) { this.attrs[k] = String(v); };
  Object.defineProperty(El.prototype, "textContent", {
    get: function () { return this._text + this.children.map((c) => c.textContent).join(""); },
    set: function (v) { this._text = String(v); this.children = []; } });
  El.prototype.all = function () { return this.children.reduce((a, c) => a.concat([c], c.all()), []); };
  El.prototype.querySelector = function (sel) {
    const cls = sel.replace(/^\./, ""); return this.all().find((e) => e.className.split(" ").indexOf(cls) >= 0) || null; };
  El.prototype.insertAdjacentElement = function (where, el) {
    const sib = this.parent.children; sib.splice(sib.indexOf(this) + 1, 0, el); el.parent = this.parent; };
  El.prototype.insertBefore = function (el) { this.children.unshift(el); el.parent = this; };
  return { createElement: (t) => new El(t), createTextNode: (t) => { const e = new El("#text"); e._text = t; return e; }, El };
}
const dom = fakeDom();
global.document = dom;
global.window = { JavisProviderLogos: { svg: () => "<svg></svg>" } };
delete require.cache[require.resolve("../../dashboard/plan-account.js")];
require("../../dashboard/plan-account.js");
const PAW = global.window.JavisPlanAccount;
const tw = (k, v) => k + (v ? JSON.stringify(v) : "");
const state = (acct) => ({ provider: "openai-oauth", acct, tw, API: L.API, level: L.level, keyMeter: L.keyMeter,
  popOpen: () => true, repaint: () => {}, close: () => {}, reload: () => Promise.resolve() });
const pop = dom.createElement("div");
pop.appendChild(dom.createElement("div")).className = "lim-head";
pop.querySelector(".lim-head").appendChild(dom.createElement("span")).className = "lim-who";
const rows = [{ id: "main", email: "a@b.co", plan: "Pro", signed_in: true, current: true },
  { id: "x", email: "", label: "", plan: "", signed_in: true, resting_until: Date.now() / 1000 + 600, current: false },
  { id: "y", email: "c@d.co", plan: "", signed_in: false, current: false }];
let drew = true;
try { PAW.mount(pop, state({ kind: "plan", accounts: rows })); } catch (e) { drew = false; console.log("     " + e.message); }
const pill = pop.querySelector("lim-acc-btn");
check("the pill draws: logo, e-mail, plan, caret", drew && pill && pill.tagName === "BUTTON" && /a@b\.co· Pro/.test(pill.textContent)
  && !!pop.querySelector("lim-acc-cv"));
check("the header's brand steps aside for the pill", pop.querySelector("lim-who").hidden === true);
PAW.click({ target: { closest: (sel) => (sel === "#limitPop" || sel === "button.lim-acc-btn") ? {} : null } }, state({}));
const pop2 = dom.createElement("div");
pop2.appendChild(dom.createElement("div")).className = "lim-head";
try { PAW.mount(pop2, state({ kind: "plan", accounts: rows })); drew = true; } catch (e) { drew = false; console.log("     " + e.message); }
const menu = pop2.querySelector("lim-acc-menu");
const opts = menu ? menu.children.filter((c) => c.className.indexOf("lim-acc-row") === 0) : [];
check("a tap on the pill opens the drop-down, every row drawn", drew && opts.length === 3);
check("the running row is ticked and says so", opts[0] && opts[0].attrs["aria-selected"] === "true" && /lim\.acc_now/.test(opts[0].textContent));
check("an unnamed row gets its number, a resting row says until when",
  opts[1] && /lim\.acc_n\{"n":2\}/.test(opts[1].textContent) && /lim\.acc_rest/.test(opts[1].textContent) && !opts[1].disabled);
check("a signed-out row cannot be tapped", opts[2] && opts[2].disabled === true && /lim\.acc_out/.test(opts[2].textContent));
check("the last row adds an account", menu && /lim\.acc_add/.test(menu.children[menu.children.length - 1].textContent));
PAW.reset();

// ---- look ----
check("the pill takes the full width (an e-mail does not decide its size)",
  /\.lim-acc-btn \{ display: flex; align-items: center; gap: 10px; width: 100%; min-height: 48px;/.test(css));
check("the caret sits on the right edge", /\.lim-acc-cv \{ flex: none; margin-left: auto;/.test(css));
check("a long e-mail is cut with an ellipsis, never pushed out", /\.lim-acc-n \{ flex: 0 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; \}/.test(css));
check("rows are a thumb tall", /\.lim-acc-row \{[^}]*min-height: 52px;/.test(css) && /\.lim-acc-add \{[^}]*min-height: 48px;/.test(css));

// ---- words ----
const keys = ["lim.title_api", "lim.acc_switch", "lim.key_switch", "lim.acc_n", "lim.key_n", "lim.acc_now", "lim.acc_rest",
  "lim.acc_off", "lim.acc_out", "lim.acc_locked", "lim.acc_add", "lim.key_add", "lim.acc_fail", "lim.bal_left", "lim.bal_of",
  "lim.bal_free", "lim.bal_empty", "lim.key_limit", "lim.spend_today", "lim.spend_month", "lim.spend_est", "lim.bal_link"];
check("every new string in both languages", keys.every((k) => vi[k] && en[k]));
check("no long dash in the new strings", keys.every((k) => !/[\u2013\u2014]/.test(vi[k] + en[k])));

if (fails.length) { console.log("\nFAIL - test_plan_limit_account: " + fails.length); process.exit(1); }
console.log("\nOK - test_plan_limit_account: all pass");
