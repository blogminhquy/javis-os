// 2026-12-31: the model and Effort chips of the chat box for an account that is not the owner. It is the owner's picker
// (model-picker.js, model-list.js, effort-slider.js) on the account's own routes: only the cards the owner granted, and a
// lock with one sentence where the choice is the owner's.
//
//     node tests/js/test_member_model_picker.js
"use strict";
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm"), assert = require("node:assert/strict");
const read = (f) => fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", f), "utf8");
let failed = 0;
const tests = [];
const check = (name, fn) => tests.push([name, fn]);

function el(id) {
  const kids = {}, classes = new Set();
  return { id, hidden: true, innerHTML: "", textContent: "", title: "", style: {}, dataset: {}, offsetLeft: 0, attrs: {},
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { if (on) classes.add(c); else classes.delete(c); } },
    setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute() {}, insertBefore(n) { kids["." + n.className] = n; },
    querySelector(s) { return kids[s] || (s === ".mb-caret" ? (kids[s] = { innerHTML: "▾" }) : null); }, focus() {} };
}

const CARDS = [{ id: "openrouter", label: "OpenRouter", configured: true, is_main: true, reasoning: "high" },
  { id: "groq", label: "Groq", configured: true, is_main: false, reasoning: "low" }];

// A page with the chips of the chat box. `answer(url, form)` overrides a route.
function page({ member = true, cards = CARDS, sid = null, answer } = {}) {
  const els = {}, doc = {}, win = {}, calls = [], mounts = [], notes = [];
  ["mbModelTxt", "mbOpen", "effTxt", "effBtn", "mbPop", "effPop"].forEach((id) => { els[id] = el(id); });
  const env = { sid, cards, calls, mounts, notes, els, meta: {}, route: {}, setBrain(f) { sb.JavisSessions.brain = f; } };
  const main = () => env.cards[0];
  const sb = {
    console, FormData, setTimeout, clearTimeout, URLSearchParams,
    document: { readyState: "loading", addEventListener(k, f) { (doc[k] = doc[k] || []).push(f); }, getElementById: (id) => els[id] || null,
      createElement: () => ({ setAttribute() {} }), documentElement: {}, activeElement: null },
    matchMedia: () => ({ matches: false }), addEventListener(k, f) { win[k] = f; }, t: (k) => k, ic: (n) => "<svg " + n + ">",
    JavisAccount: member === null ? undefined : { member: () => member },
    JavisSessions: { current: () => env.sid, brain: () => "path:/b" }, JavisAttach: { note: (k) => notes.push(k) },
    JavisPlanLimit: { setProvider() {}, refresh() {}, close() {} },
    fetch: async (url, init) => {
      const form = init && init.body && init.body.entries ? Object.fromEntries(init.body) : init && init.body ? JSON.parse(init.body) : null;
      calls.push([(init && init.method) || "GET", url, form]);
      const own = answer && await answer(url, form, env);
      if (own) return own;
      const ok = (v) => ({ ok: true, json: async () => JSON.parse(JSON.stringify(v)) });
      if (/\/settings$|\/me\/chat\/models$/.test(url)) {
        return ok({ model: { providers: env.cards, main: { provider: main().id, model: "own/big", mine: main().configured }, reasoning: "high", routing: { defaults: {} } } });
      }
      if (/\/chat\/route/.test(url)) return ok(env.route);
      if (/\/meta$/.test(url)) return ok(env.meta);
      if (/models\?provider=/.test(url)) return ok({ models: ["a/one", "b/two"] });
      return ok({ ok: true });
    },
  };
  sb.window = sb;
  vm.createContext(sb);
  vm.runInContext(read("model-list.js"), sb);
  sb.JavisEffortSlider = { isLocked: () => false, lockedLevel: () => "", mount: (e, o) => { mounts.push(o); return { destroy() {}, focus() {} }; } };
  vm.runInContext(read("model-picker.js"), sb);
  env.bar = sb.JavisModelBar;
  env.init = sb.initModelBar;
  env.refresh = () => win["javis:sessions-changed"]({ detail: {} });
  env.tap = async (sel, data) => {
    const hit = { dataset: data || {}, id: sel.slice(1) };
    for (const f of doc.click) await f({ target: { closest: (s) => (s.split(", ").includes(sel) || (data && s === "#mbPop") ? hit : null) } });
    await settle();
  };
  return env;
}
const settle = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setImmediate(r)); };
const urls = (p) => p.calls.map((c) => c[1]);

check("granted: the chips read the person's own routes and never an owner's", async () => {
  const p = page({ sid: "s1" });
  p.meta = { pinned_provider: "groq", pinned_model: "b/two", pin_ok: true, pinned_reasoning: "low",
    route: { provider: "groq", model: "b/two", fallback: false, reasoning: "low", limited: {} } };
  await p.init();
  assert.equal(p.els.mbModelTxt.textContent, p.bar.prettyModel("b/two"));
  assert.equal(p.els.effTxt.textContent, "eff.low");
  await p.tap("#mbOpen");
  assert.match(p.els.mbPop.innerHTML, /data-prov="groq" data-model="b\/two"/);
  assert.match(p.els.mbPop.innerHTML, /OpenRouter/);
  await p.tap(".mb-item", { prov: "openrouter", model: "a/one" });
  await p.tap("#effBtn");
  await p.mounts.at(-1).onChange("medium");
  p.bar.noteStamped("s1");
  await settle();
  const wrong = urls(p).filter((u) => !u.startsWith("/me/"));
  assert.deepEqual(wrong, []);
  assert.deepEqual(p.calls.filter((c) => c[0] === "POST").map((c) => [c[1], c[2]]), [
    ["/me/sessions/s1/model", { brain: "path:/b", provider: "openrouter", model: "a/one" }],
    ["/me/sessions/s1/reasoning", { level: "medium", brain: "path:/b" }]]);
  assert.equal(p.mounts.at(-1).locked, false);
  assert.equal(p.mounts.at(-1).fast, false, "Fast mode is the install's switch");
  assert.equal(p.els.mbOpen.querySelector(".mb-caret").innerHTML, "▾");
});

check("no grant: both chips show what runs with a lock, and a tap says whose choice it is", async () => {
  const p = page({ cards: [Object.assign({}, CARDS[0], { configured: false })] });
  p.route = { provider: "openrouter", model: "own/big", fallback: false, reasoning: "high", limited: {} };
  await p.init();
  assert.equal(p.els.mbModelTxt.textContent, p.bar.prettyModel("own/big"));
  for (const id of ["mbOpen", "effBtn"]) assert.match(p.els[id].querySelector(".mb-caret").innerHTML, /lock/, id);
  await p.tap("#mbOpen");
  assert.match(p.els.mbPop.innerHTML, /mb-note[\s\S]*mpick\.owner_picks/);
  assert.doesNotMatch(p.els.mbPop.innerHTML, /mb-search|mb-item|data-goto/);
  await p.tap("#effBtn");
  assert.equal(p.mounts.at(-1).locked, true);
  assert.equal(p.mounts.at(-1).lockedKey, "mpick.owner_picks");
  assert.ok(!urls(p).some((u) => /models\?provider=/.test(u)), "asks for no list");
  // The owner turns it on while this page is open: the next tap shows the list.
  p.cards = CARDS;
  await p.tap("#effBtn");
  await p.tap("#mbOpen");
  assert.match(p.els.mbPop.innerHTML, /mb-item/);
  assert.equal(p.els.mbOpen.querySelector(".mb-caret").innerHTML, "▾");
});

check("a card that runs without being theirs: the list is open, its effort is not", async () => {
  const p = page({ cards: [Object.assign({}, CARDS[0], { configured: false }), CARDS[1]] });
  await p.init();
  await p.tap("#mbOpen");
  assert.match(p.els.mbPop.innerHTML, /Groq/);
  assert.doesNotMatch(p.els.mbPop.innerHTML, /OpenRouter/);
  assert.equal(p.els.mbOpen.querySelector(".mb-caret").innerHTML, "▾");
  assert.match(p.els.effBtn.querySelector(".mb-caret").innerHTML, /lock/);
});

check("one row goes back to a model that is the owner's choice, in a chat and before it", async () => {
  const cards = [Object.assign({}, CARDS[0], { configured: false }), CARDS[1]];
  const p = page({ sid: "s8", cards });
  await p.init();
  await p.tap("#mbOpen");
  assert.doesNotMatch(p.els.mbPop.innerHTML, /mb-follow/, "nothing to go back from");
  await p.tap(".mb-item", { prov: "groq", model: "b/two" });
  await p.tap("#mbOpen");
  assert.match(p.els.mbPop.innerHTML, /mb-follow[\s\S]*mpick\.follow_default[\s\S]*mb-prov/);
  await p.tap(".mb-follow", {});
  assert.deepEqual(p.calls.filter((c) => c[0] === "POST").at(-1), ["POST", "/me/sessions/s8/model", { brain: "path:/b", provider: "", model: "" }]);
  assert.equal(p.els.mbModelTxt.textContent, p.bar.prettyModel("own/big"));
  const q = page({ cards });
  await q.init();
  await q.tap(".mb-item", { prov: "groq", model: "b/two" });
  await q.tap("#effBtn");
  await q.mounts.at(-1).onChange("ultra");
  await q.tap(".mb-follow", {});
  q.sid = "s9";
  assert.equal(q.bar.claimPending("s9"), undefined, "nothing left to save");
  const own = page();
  await own.init();
  await own.tap(".mb-item", { prov: "groq", model: "b/two" });
  await own.tap("#mbOpen");
  assert.doesNotMatch(own.els.mbPop.innerHTML, /mb-follow/, "a model of their own is in the list");
});

check("an effort picked first goes to the brain of its message, even when another one is opened meanwhile", async () => {
  for (const member of [true, null]) {
    let brain = "path:/a";
    const p = page({ member });
    p.setBrain(() => brain);
    await p.init();
    await p.tap("#effBtn");
    await p.mounts.at(-1).onChange("low");
    p.sid = "s10";
    const saving = p.bar.claimPending("s10");
    brain = "path:/b";
    await saving;
    assert.equal(p.calls.filter((c) => /reasoning$/.test(c[1])).at(-1)[2].brain, "path:/a");
  }
});

check("a page that could not read the grants says nothing about them", async () => {
  const p = page({ answer: async (u) => { if (u === "/me/chat/models") throw new Error("offline"); } });
  await p.init();
  await p.tap("#mbOpen");
  assert.doesNotMatch(p.els.mbPop.innerHTML, /owner_picks/);
});

check("a new chat: the first message waits for the model, then the effort", async () => {
  const p = page();
  await p.init();
  assert.equal(p.bar.claimPending("s0"), undefined, "nothing picked: nothing to wait for");
  await p.tap(".mb-item", { prov: "groq", model: "b/two" });
  assert.equal(p.els.effTxt.textContent, "eff.low", "the effort of the card picked");
  await p.tap("#effBtn");
  await p.mounts.at(-1).onChange("ultra");
  p.sid = "s2";
  assert.equal(await p.bar.claimPending("s2"), true);
  assert.deepEqual(p.calls.filter((c) => c[0] === "POST").map((c) => c[1]), ["/me/sessions/s2/model", "/me/sessions/s2/reasoning"]);
  const q = page();
  await q.init();
  await q.tap("#effBtn");
  await q.mounts.at(-1).onChange("low");
  q.sid = "s3";
  assert.equal(await q.bar.claimPending("s3"), true);
  assert.deepEqual(q.calls.at(-1), ["POST", "/me/sessions/s3/reasoning", { level: "low", brain: "path:/b" }]);
});

check("a refused model keeps the message, and a refused effort is said and undone", async () => {
  const p = page({ answer: async (u) => (/\/model$|\/reasoning$/.test(u) ? { ok: false, json: async () => ({ ok: false }) } : null) });
  await p.init();
  await p.tap(".mb-item", { prov: "groq", model: "b/two" });
  p.sid = "s4";
  assert.equal(await p.bar.claimPending("s4"), false);
  await p.refresh();
  await p.tap("#effBtn");
  await p.mounts.at(-1).onChange("ultra");
  await settle();
  assert.deepEqual(p.notes, ["mpick.save_failed"]);
  assert.equal(p.els.effTxt.textContent, "eff.high");
});

check("the grant taken back in an open chat: the chip follows the turn", async () => {
  const p = page({ sid: "s5" });
  p.meta = { pinned_provider: "groq", pinned_model: "b/two", pin_ok: true };
  await p.init();
  p.meta = { pinned_provider: null, pinned_model: null, pin_ok: false, route: { provider: "openrouter", model: "own/big", fallback: false, reasoning: "high" } };
  p.bar.noteRoute("s5", { provider: "openrouter", model: "own/big", selected_provider: "openrouter", fallback: false, pin_ok: false });
  await settle();
  assert.equal(p.els.mbModelTxt.textContent, p.bar.prettyModel("own/big"));
  assert.ok(p.els.mbOpen.classList.contains("is-pin-broken"));
  assert.match(p.els.mbModelTxt.title, /mpick\.pin_off_title/);
});

check("on a card that stands in, the effort is saved on the person's own Models page", async () => {
  const p = page({ sid: "s6" });
  p.meta = { route: { provider: "groq", model: "b/two", fallback: true, selected_provider: "openrouter", reason: "quota", reasoning: "low" } };
  await p.init();
  await p.tap("#effBtn");
  await p.mounts.at(-1).onChange("high");
  assert.deepEqual(p.calls.find((c) => c[0] === "POST"), ["POST", "/me/models", { card: { provider: "groq", reasoning: "high" } }]);
  const q = page({ sid: "s6", answer: async (u) => (u === "/me/models" ? { ok: false } : null) });
  q.meta = p.meta;
  await q.init();
  await q.tap("#effBtn");
  await q.mounts.at(-1).onChange("high");
  assert.deepEqual(q.notes, ["mpick.save_failed"]);
  assert.equal(q.els.effTxt.textContent, "eff.low", "a refused save does not stay on the chip");
});

check("the owner's picker still reads the owner's routes", async () => {
  for (const member of [false, null]) {
    const p = page({ member, sid: "s7", cards: [Object.assign({}, CARDS[0], { reasoning: undefined })] });
    await p.init();
    await p.tap("#mbOpen");
    await p.tap(".mb-item", { prov: "openrouter", model: "a/one" });
    await p.tap("#effBtn");
    assert.ok(p.mounts.at(-1).fast && p.mounts.at(-1).locked === false && !p.mounts.at(-1).lockedKey);
    assert.ok(urls(p).every((u) => !u.startsWith("/me/")), urls(p).join(" "));
    assert.ok(urls(p).includes("/settings") && urls(p).includes("/sessions/s7/model"));
  }
});

check("words and looks: both dictionaries, 16px, no ring for a member, no owner route left in the net", () => {
  const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
  for (const k of ["mpick.owner_picks", "mpick.pin_off_title"]) assert.ok(vi[k] && en[k] && vi[k].length <= 100 && en[k].length <= 100, k);
  assert.match(read("style.css"), /\.mb-note \{[^}]*font-size: 16px;/);
  assert.match(read("style.css"), /\.is-member \.cp-sheet \.eff-pop \.eff-locked \{ font-size: 16px;/);
  const small = /\.is-member #cpChips > \.mb-chip, \.is-member #cpChips > \.cp-eff,[^{]*\.mb-item, \.mb-prov[^{]*\.eff-head, \.eff-ends[^{]*\{ font-size: 16px; \}/;
  assert.match(read("style.css"), small);
  assert.match(read("console.css"), /\.is-member #limitBtn/);
  assert.match(read("plan-limit.js"), /function setProvider\(p, m\) \{\s*if \(member\(\)\) return;/);
  const A = require("../../dashboard/account-mode.js");
  for (const [m, u] of [["GET", "/me/chat/models"], ["GET", "/me/chat/route"], ["GET", "/me/sessions/x/meta"], ["POST", "/me/sessions/x/model"],
    ["POST", "/me/sessions/x/reasoning"], ["GET", "/me/models"]]) assert.ok(A.routeOk(m, u), u);
});

(async () => {
  for (const [name, fn] of tests) {
    try { await fn(); console.log("ok   " + name); } catch (e) { failed++; console.log("FAIL " + name + ": " + (e.stack || e).split("\n").slice(0, 14).join("\n     ")); }
  }
  console.log(failed ? "\nFAILED " + failed : "\nALL PASS");
  process.exit(failed ? 1 : 0);
})();
