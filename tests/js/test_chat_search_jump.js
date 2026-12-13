/* A chat-history search result opens the chat at the message that matched (#2231).

       node tests/js/test_chat_search_jump.js

   Before, the click opened the chat at its newest message, so in a long chat the match sat pages up. What this pins:
     - the history list hands the hit (its time and snippet) to chat-search-jump.js, loaded on demand;
     - app.js stamps each stored message it draws with its time, and lets a jump stop the open's pin to the bottom
       (a late animation frame otherwise pulled the view back down after the jump);
     - the jump loads older pages until the hit is drawn, lands on the right message, marks the word through
       quote-jump.js when it is there and flashes the message when it is not. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}

// The body of `function <name>(` in `src`, braces matched.
function fnSource(src, name) {
  const at = src.indexOf("function " + name + "(");
  if (at < 0) return "";
  let i = src.indexOf("{", at), depth = 0;
  for (; i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}" && --depth === 0) return src.slice(at, i + 1);
  }
  return "";
}

const APP = read("dashboard/app.js");
const UI = read("dashboard/sessions-ui.js");
const HTML = read("dashboard/index.html");

// ---- 1. The history list hands the hit over ----
const click = UI.slice(UI.indexOf("async function doSearch(q)"), UI.indexOf("async function xoaHan("));
check("a search result opens the chat through chat-search-jump.js, with the hit and the query",
  /JavisNapCham/.test(click) && /\.goi\("chatjump", function \(\) \{ return window\.JavisChatJump \? window\.JavisChatJump\.openAt\(s\.id, h, q\) : openSession\(s\.id\); \}\)/.test(click), click.slice(-900));
check("...and still opens the chat plainly when the hit has no time or the loader is missing",
  /if \(!N \|\| !h\.ts\) return openSession\(s\.id\);/.test(click));
const lazy = JSON.parse((HTML.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
check("chat-search-jump.js loads on demand (lazy group chatjump), not at start-up",
  (lazy.chatjump || []).some((u) => /^\/static\/chat-search-jump\.js\?v=/.test(u)) && !/<script[^>]+chat-search-jump\.js/.test(HTML), lazy.chatjump);

// ---- 2. app.js: the stored time on each drawn message, the pin a jump can stop ----
const draw = fnSource(APP, "veTinDaLuu");
check("each stored user and assistant message drawn carries its time",
  /appendUserMessage\([^\n]*\);\n\s*stampTs\(el, m\);/.test(draw) && /appendJavisMessage\([^\n]*\);\n\s*stampTs\(el, m\);/.test(draw));
{
  const stampTs = new Function(fnSource(APP, "stampTs") + "; return stampTs;")();
  const el = { dataset: {} };
  stampTs(el, { ts: 1765432100.123456 });
  check("stampTs writes the server's epoch seconds as they are", el.dataset.ts === "1765432100.123456", el.dataset);
  const none = { dataset: {} };
  stampTs(none, { ts: 0 });
  stampTs(null, { ts: 5 });
  check("...and nothing for a message without a time", !("ts" in none.dataset));
}
check("JavisSessions exposes older() and hold() for the jump",
  /older: loadOlderPage, hold: \(\) => \{ _pinStop = sessionOpenSeq; chatScroll\.setStuck\(false\); \}/.test(APP));
check("a tapped quote loads older pages through the same function", /loadOlder: loadOlderPage,/.test(APP));

// ghimDay run with a fake animation frame queue.
function pinRig(seq) {
  const frames = [];
  let scrolls = 0;
  const env = { seq: seq };
  const ghimDay = new Function("env", "chatArea", "scrollBottom", "requestAnimationFrame",
    "let sessionOpenSeq = env.seq; " + (APP.match(/let _pinStop = [^;]+;/) || ["let _pinStop = 0;"])[0] +
    " env.stop = (t) => { _pinStop = t; };\n" + fnSource(APP, "ghimDay") + "\nreturn ghimDay;")(
    env, { addEventListener() {}, removeEventListener() {} }, () => { scrolls++; }, (f) => frames.push(f));
  return { env, ghimDay, frames, scrolls: () => scrolls, step() { const f = frames.shift(); if (f) f(); } };
}
{
  const r = pinRig(3);
  r.ghimDay(3, 60000);
  r.step();
  check("an open still pins the view to the bottom", r.scrolls() === 1 && r.frames.length === 1);
  r.env.stop(3);
  r.step();
  check("a jump to a search hit stops that open's pin: no later frame pulls the view down", r.scrolls() === 1 && r.frames.length === 0);
  const f5 = pinRig(0);
  f5.ghimDay(0, 60000);
  f5.step();
  check("the pin of the chat restored at start-up (ticket 0) is not stopped by default", f5.scrolls() === 1 && f5.frames.length === 1);
}

// ---- 3. chat-search-jump.js ----
const JUMP = require("../../dashboard/chat-search-jump.js");
check("termOf: the first word the server marked", JUMP.termOf("… nói về >>>bánh<<< mì và >>>bánh<<< bao", "banh") === "bánh");
check("termOf: the query when the snippet has no marks (LIKE search)", JUMP.termOf("plain text", " giá vàng ") === "giá vàng");
check("pick: the message at that time", JUMP.pick([10, 20, 30], 20) === 1);
check("pick: a hit between two drawn messages (a tool step) lands on the one before", JUMP.pick([10, 20, 30], 25) === 1);
check("pick: a hit older than everything drawn lands on the first", JUMP.pick([10, 20, 30], 5) === 0);
check("pick: a time rounded to the millisecond still matches", JUMP.pick(["10", "20.1234", "30"], 20.12345) === 1);
check("pick: two messages saved in the same millisecond, the exact one wins",
  JUMP.pick([10, 20.0001, 20.0003, 30], 20.0001) === 1 && JUMP.pick([10, 20.0001, 20.0003, 30], 20.0003) === 2);
check("pick: nothing drawn", JUMP.pick([], 5) === -1);

// A chat of 120 messages at t = 1000 + i, 30 drawn when it opens, 30 more per older page.
function rig(opts) {
  opts = opts || {};
  const all = [];
  for (let i = 0; i < 120; i++) {
    const cls = new Set();
    all.push({
      i, dataset: { ts: String(1000 + i) }, scrolled: 0,
      classList: { add: (c) => cls.add(c), remove: (c) => cls.delete(c), contains: (c) => cls.has(c) },
      get offsetWidth() { return 1; },
      querySelector: () => null,
      scrollIntoView() { this.scrolled++; },
    });
  }
  let from = 120, cur = null;
  const log = { opened: [], holds: 0, older: 0 };
  const area = { querySelectorAll: (sel) => (sel === ".msg[data-ts]" ? all.slice(from) : []) };
  global.document = { getElementById: (id) => (id === "chatArea" ? area : null) };
  global.window = {
    JavisSessions: {
      open: async (id) => { log.opened.push(id); cur = id; from = 90; },
      current: () => cur,
      hold: () => { log.holds++; },
      older: async () => {
        log.older++;
        if (opts.switchAway && log.older === 1) cur = "other";
        if (from === 0) return false;
        from = Math.max(0, from - 30);
        return true;
      },
    },
    JavisQuoteJump: opts.quoteJump,
  };
  return { all, log };
}
(async () => {
  let r = rig();
  let ok = await JUMP.openAt("s1", { ts: 1005, snippet: "x" }, "x");
  check("openAt opens the chat, then stops its pin to the bottom", ok && r.log.opened[0] === "s1" && r.log.holds >= 1, r.log);
  check("...loads older pages until the hit is drawn (3 pages back), no more", r.log.older === 3, r.log);
  check("...and lands on the message that matched (no quote-jump here: scrolled and flashed)",
    r.all[5].scrolled === 1 && r.all[5].classList.contains("quote-flash"));

  r = rig();
  await JUMP.openAt("s1", { ts: 1100.5 }, "q");
  check("a hit already on screen loads nothing and lands on the message before a tool step",
    r.log.older === 0 && r.all[100].scrolled === 1, r.log);

  r = rig({ switchAway: true });
  ok = await JUMP.openAt("s1", { ts: 1002 }, "q");
  check("another chat opened while pages load: nothing is scrolled", !ok && r.all.every((m) => !m.scrolled));

  r = rig();
  await JUMP.openAt("s1", {}, "q");
  check("a hit without a time just opens the chat", r.log.opened[0] === "s1" && r.log.older === 0 && r.all.every((m) => !m.scrolled));

  // With quote-jump: the word is marked in the matched message (searched first), no flash.
  const seen = {};
  const quoteJump = {
    fold: (s) => String(s).toLowerCase(), visible: (s) => s,
    locate: (cands, needle) => { seen.cands = cands.map((c) => c.i); seen.needle = needle; return { el: cands[0] }; },
    go: async (o) => { seen.go = o; return true; },
  };
  r = rig({ quoteJump });
  await JUMP.openAt("s1", { ts: 1100, snippet: "… có >>>Bánh<<< mì" }, "banh");
  check("the matched word is handed to quote-jump.js, the hit's message searched first",
    seen.needle === "bánh" && seen.cands[0] === 100 && seen.cands.length === 3 && seen.go && seen.go.quote === "Bánh", seen);
  check("...which marks it instead of a flash", !r.all[100].scrolled && !r.all[100].classList.contains("quote-flash"));

  const missing = Object.assign({}, quoteJump, { locate: () => null, go: async () => { seen.goMissing = true; return false; } });
  r = rig({ quoteJump: missing });
  await JUMP.openAt("s1", { ts: 1100, snippet: ">>>bánhmì<<<" }, "banh");
  check("word not in the message: no quote-jump \"not found\" note, the message is flashed",
    !seen.goMissing && r.all[100].scrolled === 1 && r.all[100].classList.contains("quote-flash"));

  console.log(fails.length ? "\nFAILED (" + fails.length + "): " + fails.join(" | ") : "\nALL PASS");
  process.exit(fails.length ? 1 : 0);
})().catch((e) => { console.log("FAIL threw: " + (e && e.stack)); process.exit(1); });
