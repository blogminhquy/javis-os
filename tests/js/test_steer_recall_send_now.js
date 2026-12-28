// 2026-12-28: a message sent while Javis works has two buttons until it is read (take back, send now), and the status
// box shown while tools run keeps one size. Runs the real functions of app.js on a small fake page.
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const R = path.join(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(R, f), "utf8");
const app = read("dashboard/app.js"), css = read("dashboard/style.css");
const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));

let fails = 0;
function check(name, ok, detail) { console.log((ok ? "ok   " : "FAIL ") + name + (ok || detail === undefined ? "" : `  [${JSON.stringify(detail)}]`)); if (!ok) fails++; }

// ---- status box ----
const rule = (sel) => { const m = css.match(new RegExp("(?:^|\\n)" + sel.replace(/[.]/g, "\\.") + "\\s*\\{([^}]*)\\}")); return m ? m[1] : ""; };
check("status box: fixed width and one fixed height", /width:\s*min\(100%/.test(rule(".msg-activity .act-bubble")) && /[^-]height:\s*38px/.test(rule(".msg-activity .act-bubble")), rule(".msg-activity .act-bubble"));
check("status box: a long name is cut with dots on one line", /text-overflow:\s*ellipsis/.test(rule(".act-text")) && /white-space:\s*nowrap/.test(rule(".act-text")), rule(".act-text"));
check("status box: drawing it again plays no slide-in", /\.msg-activity\s*\{[^}]*animation:\s*none/.test(css));

// ---- the two buttons ----
class El {
  constructor() { this.kids = []; this.on = {}; this.attrs = {}; this.className = ""; this.textContent = ""; this.innerHTML = ""; this.disabled = false; this.parent = null; }
  appendChild(k) { k.parent = this; this.kids.push(k); return k; }
  remove() { if (this.parent) this.parent.kids = this.parent.kids.filter((k) => k !== this); this.parent = null; }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(n, f) { this.on[n] = f; }
  querySelectorAll() { return this.kids; }
}
const cut = (from, to) => { const a = app.indexOf(from), b = app.indexOf(to, a); if (a < 0 || b < 0) throw new Error("not found: " + from); return app.slice(a, b); };
function page(answer) {
  const chat = new El(), calls = [], notices = [], goal = [];
  const ctx = {
    document: { createElement: () => new El() }, Icons: { ic: (n) => n }, escapeHtml: (s) => s, encodeURIComponent,
    fetch: async (url, o) => { calls.push([url, o.method]); if (answer instanceof Error) throw answer; return { ok: true, json: async () => answer }; },
    ghiChuThoang: (s) => notices.push(s), persistSession() {}, notifySessions() {}, console,
    window: { t: (k) => k, JavisLenh: { nextRoundNow: (s, on) => goal.push(on), dropAddition: (...a) => goal.push(a) } },
  };
  vm.createContext(ctx);
  vm.runInContext("const _steerMsgs = new Map(), _boSungEl = {}, _phienCache = new Map(); let convo = [];"
    + cut("function armSteer(id, m, canNow) {", "// A round of a /goal ended")
    + ";globalThis.api = { armSteer, disarmSteer, steerAct, removeSteerMessage, waiting: () => _steerMsgs.size, convo: () => convo, _boSungEl };", ctx);
  const add = (id, over, canNow) => {
    const div = chat.appendChild(new El()), note = div.appendChild(new El()), entry = { role: "user", text: "hi" };
    ctx.api.convo().push(entry); ctx.api._boSungEl["s" + id] = note;
    ctx.api.armSteer(id, { div, note, entry, sid: "S1", text: "hi", goal: false, ...over }, canNow);
    return { div, note, buttons: () => (div.kids[1] ? div.kids[1].kids : []) };
  };
  return { ctx, chat, calls, notices, goal, add, api: ctx.api };
}

(async () => {
  let p = page({ ok: true }), m = p.add(5, {}, true);
  check("a waiting message has both buttons, each with a name for screen readers",
    m.buttons().length === 2 && m.buttons().map((b) => b.attrs["aria-label"]).join() === "app.steer_now_tip,app.steer_recall");
  check("no turn to cut: only the X", page({}).add(5, {}, false).buttons().length === 1);
  await p.api.steerAct(5, "recall");
  check("X: asks the server, then the message leaves the chat and the copy kept for a reload",
    p.calls[0].join() === "/sessions/S1/steer/5/recall,POST" && !p.chat.kids.length && !p.api.convo().length && !p.api.waiting(), p.calls);

  p = page({ ok: false, code: "late" }); m = p.add(6, {}, true);
  await p.api.steerAct(6, "recall");
  check("X too late: said plainly, the message stays, its buttons go",
    p.notices.join() === "app.steer_late" && p.chat.kids.length === 1 && m.note.textContent === "app.steer_read" && !m.buttons().length, p.notices);

  p = page({ ok: true }); m = p.add(7, {}, true);
  await p.api.steerAct(7, "now");
  check("send now: the message stays and says it is being read", p.calls[0][0].endsWith("/steer/7/now") && p.chat.kids.length === 1
    && m.note.textContent === "app.steer_now_doing" && !m.buttons().length);

  p = page(new Error("offline")); m = p.add(8, {}, true);
  await p.api.steerAct(8, "recall");
  check("network down: nothing changes, the buttons can be pressed again",
    p.notices.join() === "app.steer_act_err" && m.buttons().length === 2 && m.buttons().every((b) => !b.disabled) && p.chat.kids.length === 1);

  p = page({ ok: true }); p.add(9, { goal: true }, true);
  await p.api.steerAct(9, "recall");
  check("a message of a /goal leaves the goal too", JSON.stringify(p.goal) === JSON.stringify([["S1", "hi", false]]), p.goal);

  check("read, running or dropped: the buttons go", /\(data\.ids \|\| \[\]\)\.forEach\(disarmSteer\)/.test(app));
  const panel = read("dashboard/inbox-agent-chat.js");
  check("the inbox agent panel has the same two actions", /recall/.test(panel) && /"now"/.test(panel) && /steer-btn/.test(panel));
  const keys = ["app.steer_now", "app.steer_now_tip", "app.steer_recall", "app.steer_now_doing", "app.steer_late", "app.steer_now_late",
    "app.steer_act_err", "ib.ag_steer_now_doing", "ib.ag_steer_late", "ib.ag_steer_now_late"];
  check("strings in both languages, no long dashes", keys.every((k) => vi[k] && en[k] && !/[\u2013\u2014]/.test(vi[k] + en[k])));

  if (fails) { console.log(`\n${fails} FAILED`); process.exit(1); }
  console.log("\nPASS");
})();
