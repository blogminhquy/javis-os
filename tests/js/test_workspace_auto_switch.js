// Partners page, the Auto switch on a card (2026-12-22): the switch shows what the save answered, at once.
//
//     python tests/run.py --js workspace_auto_switch -v
//
// Before, the save's answer was thrown away and the card was redrawn from the copy read earlier, so the switch
// only moved once the whole list had been read again: late on a slow server, never when that read failed. The
// real workspace.js and resonance-agent.js run here under node with a minimal fake page, as in test_workspace.js.
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + extra));
  if (!cond) fails++;
}
function tick() { return new Promise(function (r) { setTimeout(r, 0); }); }

// `reloadOnChange`: answer the change event the way the open page does, with a list read that leaves BEFORE the
// caller of toggleAgent gets its result (the page's listener only does this while the page is shown).
let reloadOnChange = false, clock = 1000000;
global.window = { t: function (k) { return k; }, ic: function () { return ""; }, addEventListener: function () {},
  removeEventListener: function () {}, performance: { now: function () { return clock; } },
  dispatchEvent: function (e) { if (reloadOnChange && e.type === "javis:resonance-agents-changed") window.JavisWorkspace.loadResonance(); },
  matchMedia: function () { return { matches: false }; },
  JavisSessions: { brain: function () { return brainNow; } }, confirm: function () { return true; } };
global.CustomEvent = function (type) { this.type = type; };
global.document = { getElementById: function () { return null; }, createElement: function () {
  return { classList: { add: function () {}, remove: function () {} }, appendChild: function () {} }; },
  body: { classList: { add: function () {}, remove: function () {} } } };
global.localStorage = { getItem: function () { return null; }, setItem: function () {} };
let brainNow = "brain";

const RA = require(path.join(ROOT, "dashboard", "resonance-agent.js"));
require(path.join(ROOT, "dashboard", "workspace.js"));
const W = window.JavisWorkspace;
const S = W.state();

// One fake server: the save answers what `save` holds; the list read answers when the test lets it.
let save = null, saves = [], reads = [];
global.fetch = function (url, init) {
  if (String(url).indexOf("/resonance/agents/toggle") === 0) {
    saves.push(JSON.parse(init.body));
    if (save === "down") return Promise.reject(new Error("network"));
    return Promise.resolve({ status: save.status, json: function () { return Promise.resolve(save.body); } });
  }
  return new Promise(function (resolve, reject) {
    reads.push({ url: String(url), answer: function (body) { resolve({ json: function () { return Promise.resolve(body); } }); },
                 fail: function () { reject(new Error("network")); } });
  });
};
function row(slug, enabled, more) {
  return Object.assign({ slug: slug, name: "Name " + slug, support: "full", registered: true, agent_key: "ag_" + slug,
    enabled: enabled, status: "active", config_version: 3, goals_open: 2, reviewer: null, pack: "", pack_name: "" }, more || {});
}
function fresh(rows) {
  S.rs = {}; rows.forEach(function (r) { S.rs[r.slug] = r; });
  S.rsSaving = {}; S.rsKept = {}; S.rsAsked = 0; S.rsShown = 0; S.tagNote = null;
  saves = []; reads = [];
}
function isOn(slug) { return /ws-rs-toggle"[^>]* checked/.test(RA.rowToggleHtml(S.rs[slug], {})); }

(async function () {
  // ───────────── the save's answer reaches the caller ─────────────
  save = { status: 200, body: { ok: true, agent: { agent_key: "ag_1", slug: "a", status: "active", enabled: true, config_version: 4 } } };
  let r = await RA.toggleAgent("a", true);
  check("accepted save: the answer carries the assistant as the server saved it",
        r.ok && r.agent && r.agent.enabled === true && r.agent.config_version === 4, JSON.stringify(r));
  save = { status: 409, body: { ok: false, error: "needs confirmation", agent: { agent_key: "ag_1", slug: "a", status: "missing", enabled: true } } };
  r = await RA.toggleAgent("a", true);
  check("refused save: the real state named beside the refusal comes along too",
        !r.ok && r.error === "needs confirmation" && r.agent && r.agent.status === "missing", JSON.stringify(r));
  save = { status: 200, body: { ok: true, agent: null, session: null } };
  r = await RA.toggleAgent("a", false);
  check("accepted save that names no assistant: agent is null, not undefined", r.ok && r.agent === null, JSON.stringify(r));
  save = "down";
  r = await RA.toggleAgent("a", true);
  check("request that never arrived: not ok and no assistant", !r.ok && !r.agent, JSON.stringify(r));

  // ───────────── turning on: the switch moves when the save answers, with no list read at all ─────────────
  fresh([row("a", false, { registered: false, agent_key: null, status: "unregistered", config_version: null }), row("b", true)]);
  save = { status: 200, body: { ok: true, agent: { agent_key: "ag_new", slug: "a", status: "active", enabled: true, config_version: 1 } } };
  check("before: the card of `a` is off", !isOn("a") && isOn("b"));
  check("setAuto starts the save", W.setAuto("a", true) === true && saves.length === 1 && saves[0].slug === "a" && saves[0].enabled === true);
  check("while the save is out: the card is locked and still shows the old state (only the server's yes changes it)",
        S.rsSaving.a === true && !isOn("a"));
  check("a second press while the save is out sends nothing", W.setAuto("a", true) === false && saves.length === 1);
  await tick();
  check("the save answered: the card is on, although the list was never read again", isOn("a") && reads.length === 0,
        JSON.stringify(S.rs.a));
  check("the saved fields are taken from the answer", S.rs.a.registered === true && S.rs.a.agent_key === "ag_new"
        && S.rs.a.status === "active" && S.rs.a.config_version === 1);
  check("what the save does not speak of stays as read (name, open goals, support)",
        S.rs.a.name === "Name a" && S.rs.a.goals_open === 2 && S.rs.a.support === "full");
  check("the card is unlocked, the other card is untouched, no error line", !S.rsSaving.a && isOn("b") && S.tagNote === null);

  // ───────────── turning off ─────────────
  save = { status: 200, body: { ok: true, agent: { agent_key: "ag_b", slug: "b", status: "active", enabled: false, config_version: 4 } } };
  S.rs.b.goals_open = 0;
  W.setAuto("b", false);
  await tick();
  check("turning off: the card is off when the save answers", !isOn("b") && S.rs.b.config_version === 4 && !S.rsSaving.b);
  fresh([row("c", true, { goals_open: 0 })]);
  save = { status: 200, body: { ok: true, agent: null, session: null } };
  W.setAuto("c", false);
  await tick();
  check("turning off an assistant the server never registered: accepted without a row, the card is off", !isOn("c"));

  // ───────────── a save that fails ─────────────
  fresh([row("a", false)]);
  save = "down";
  W.setAuto("a", true);
  await tick();
  check("request that never arrived: the card keeps its state, is unlocked, and the reason is shown",
        !isOn("a") && !S.rsSaving.a && S.tagNote && S.tagNote.loi === true, JSON.stringify(S.tagNote));
  fresh([row("b", true, { goals_open: 0 })]);
  W.setAuto("b", false);
  await tick();
  check("turning off, request that never arrived: the card stays on (nothing is known to have changed)",
        isOn("b") && !S.rsSaving.b && S.tagNote && S.tagNote.loi === true);
  fresh([row("a", false)]);
  save = { status: 409, body: { ok: false, error: "x", agent: { agent_key: "ag_a", slug: "a", status: "missing", enabled: true } } };
  W.setAuto("a", true);
  await tick();
  check("refused because the assistant needs confirming: the card becomes the confirm button at once",
        S.rs.a.status === "missing" && RA.rowToggleHtml(S.rs.a, {}).includes("ws-rs-confirm") && S.tagNote && S.tagNote.loi === true);

  // ───────────── an answer for rows that are no longer on screen ─────────────
  fresh([row("a", false)]);
  S.rsSaving.a = true;
  W.afterToggle("a", { ok: true, error: "", agent: { agent_key: "ag_a", status: "active", enabled: true, config_version: 9 } }, false);
  check("the page shows another list by then: the card is unlocked, its row is left alone",
        !S.rsSaving.a && S.rs.a.enabled === false && !S.rsKept.a);
  fresh([row("a", false)]);
  save = { status: 200, body: { ok: true, agent: { agent_key: "ag_a", slug: "a", status: "active", enabled: true, config_version: 4 } } };
  W.setAuto("a", true);
  brainNow = "other";   // the brain is switched while the save is out; this brain has an assistant of the same name
  await tick();
  check("the brain was switched while the save was out: the answer does not touch the rows now shown",
        S.rs.a.enabled === false && !S.rsSaving.a);
  brainNow = "brain";

  // ───────────── list reads that come back in another order than they left ─────────────
  fresh([row("a", false), row("b", false)]);
  const p1 = W.loadResonance(), p2 = W.loadResonance();
  check("two reads are out, numbered in the order they left", reads.length === 2 && S.rsAsked === 2);
  reads[1].answer({ agents: [row("a", true), row("b", true)] });
  check("the later read answers first and is shown", (await p2) === true && isOn("a") && isOn("b"));
  reads[0].answer({ agents: [row("a", false), row("b", false)] });
  check("the earlier read answers last: dropped, the newer state stays", (await p1) === false && isOn("a") && isOn("b"));
  const p3 = W.loadResonance();
  reads[2].fail();
  check("a read that fails keeps the copy on screen", (await p3) === true && isOn("a") && isOn("b"));
  const p4 = W.loadResonance(), p5 = W.loadResonance();
  reads[4].fail();
  await p5;
  reads[3].answer({ agents: [row("a", false), row("b", true)] });
  check("the newest read failed: an older one that did answer is still shown", (await p4) === true && !isOn("a") && isOn("b"));

  // ───────────── a list read that left before the save answered must not undo the switch ─────────────
  fresh([row("a", false), row("b", false)]);
  const early = W.loadResonance();          // asked before the save answered: the server may have read `a` as off
  save = { status: 200, body: { ok: true, agent: { agent_key: "ag_a", slug: "a", status: "active", enabled: true, config_version: 4 } } };
  W.setAuto("a", true);
  await tick();
  check("the save answered first: on", isOn("a"));
  reads[0].answer({ agents: [row("a", false, { goals_open: 7 }), row("b", true)] });
  await early;
  check("the earlier read lands with the old state: the switch stays on, the rest of the read is taken",
        isOn("a") && S.rs.a.goals_open === 7 && isOn("b"), JSON.stringify(S.rs.a));
  const late = W.loadResonance();           // asked after the save answered: this is the server's word
  reads[1].answer({ agents: [row("a", false), row("b", true)] });
  await late;
  check("a read asked after the save is believed, also when it says the switch is off again", !isOn("a") && !S.rsKept.a);
  check("takeResonance by hand: same rules", (function () {
    fresh([row("a", false)]);
    S.rsAsked = 5;
    W.afterToggle("a", { ok: true, error: "", agent: { agent_key: "ag_a", status: "active", enabled: true, config_version: 4 } });
    const kept = W.takeResonance(5, { agents: [row("a", false)] }) === true && isOn("a") && !!S.rsKept.a;
    const dropped = W.takeResonance(4, { agents: [row("a", false)] }) === false && isOn("a");
    const believed = W.takeResonance(6, { agents: [row("a", false)] }) === true && !isOn("a") && !S.rsKept.a;
    return kept && dropped && believed;
  })());
  check("a kept switch whose assistant is gone from the list adds no row", (function () {
    fresh([row("a", false)]);
    W.afterToggle("a", { ok: true, error: "", agent: { agent_key: "ag_a", status: "active", enabled: true, config_version: 4 } });
    W.takeResonance(0, { agents: [row("b", true)] });
    return !S.rs.a && isOn("b");
  })());

  // ───────────── the read that the save itself starts ─────────────
  const savedOn = { agent_key: "ag_a", slug: "a", status: "active", enabled: true, config_version: 4 };
  fresh([row("a", false)]);
  reloadOnChange = true;
  save = { status: 200, body: { ok: true, agent: savedOn } };
  W.setAuto("a", true);
  await tick();
  check("the save's own read left before the page took the save's answer", reads.length === 1 && S.rsKept.a && S.rsKept.a.asked === 1);
  reads[0].answer({ agents: [row("a", false)] });      // answered from a copy taken before the save (same version)
  await tick();
  check("that read answers with a copy older than the save: the switch stays on", isOn("a"));
  W.takeResonance(1, { agents: [row("a", false, { config_version: 4 })] });
  check("only a HIGHER version is newer than the save: at the same version the saved state stands", isOn("a"));
  fresh([row("a", false)]);
  W.setAuto("a", true);
  await tick();
  reads[0].answer({ agents: [row("a", false, { config_version: 5 })] });   // someone else switched it off right after
  await tick();
  check("that read holds a newer version than the save answered: the read is believed", !isOn("a") && S.rs.a.config_version === 5);
  fresh([row("a", false)]);
  W.setAuto("a", true);
  await tick();
  reads[0].answer({ agents: [row("a", false, { agent_key: "ag_other", config_version: 9 })] });
  await tick();
  check("a higher version of ANOTHER registration says nothing about this save: the switch stays on", isOn("a"));
  fresh([row("a", false)]);
  save = { status: 409, body: { ok: false, error: "x", agent: { agent_key: "ag_a", slug: "a", status: "missing", enabled: true, config_version: 4 } } };
  W.setAuto("a", true);
  await tick();
  check("a refusal is shown at once but not kept over reads", S.rs.a.status === "missing" && !S.rsKept.a);
  reads[0].answer({ agents: [row("a", true, { config_version: 4 })] });
  await tick();
  check("so the read after a refusal is what the card shows", S.rs.a.status === "active" && isOn("a"));
  reloadOnChange = false;

  // ───────────── the page was built again while the save was out ─────────────
  function anything() {
    const p = new Proxy(function () {}, {
      get: function (t, k) { return k === Symbol.toPrimitive ? function () { return ""; } : k === "length" ? 0
        : k === "classList" ? { add: function () {}, remove: function () {}, toggle: function () {}, contains: function () { return false; } } : p; },
      set: function () { return true; }, apply: function () { return p; } });
    return p;
  }
  fresh([row("a", false)]);
  save = { status: 200, body: { ok: true, agent: savedOn } };
  W.setAuto("a", true);
  try { W.render(anything(), {}); } catch (e) { /* the fake page cannot be drawn to the end; the build counter moved first */ }
  try { W.roi(); } catch (e) { /* leaving the page again, same fake */ }
  S.el = null;
  S.rs = { a: row("a", false) };   // the rows of the new build
  await tick();
  check("the page was built again while the save was out: the answer frees the switch and leaves the new rows alone",
        S.rs.a.enabled === false && !S.rsSaving.a && !S.rsKept.a, JSON.stringify(S.rs.a));

  // ───────────── the browser answers the question by itself ─────────────
  const realNow = Date.now;
  Date.now = function () { return 5; };   // the wall clock is not what is measured: it may step back
  fresh([row("a", false)]);
  window.confirm = function () { return false; };            // no dialog is shown: "no" at once
  check("the question is refused at once: nothing is sent", W.setAuto("a", true) === false && saves.length === 0 && !S.rsSaving.a);
  check("and the page says why nothing changed", S.tagNote && S.tagNote.loi === true
        && S.tagNote.msg === "resonance.t0_confirm_blocked", JSON.stringify(S.tagNote));
  fresh([row("a", false)]);
  window.confirm = function () { clock += 2500; return false; };   // a person reads it and presses Cancel
  check("a person answers no: nothing is sent and no such line", W.setAuto("a", true) === false && saves.length === 0
        && S.tagNote === null);
  fresh([row("a", false)]);
  window.confirm = function () { clock += 2500; return true; };
  save = { status: 200, body: { ok: true, agent: { agent_key: "ag_a", slug: "a", status: "active", enabled: true, config_version: 4 } } };
  W.setAuto("a", true);
  Date.now = realNow;
  await tick();
  check("a person answers yes: saved and on", saves.length === 1 && isOn("a"));

  // ───────────── texts ─────────────
  const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
  const en = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));
  const LONG = [String.fromCharCode(0x2014), String.fromCharCode(0x2013)];
  check("the new line exists in both languages, without long dashes", ["resonance.t0_confirm_blocked"].every(function (k) {
    return vi[k] && en[k] && vi[k] !== en[k] && LONG.every(function (d) { return (vi[k] + en[k]).indexOf(d) < 0; });
  }));
  check("no long dash in this test file", LONG.every(function (d) { return fs.readFileSync(__filename, "utf8").indexOf(d) < 0; }));
  process.exit(fails ? 1 : 0);
})();
