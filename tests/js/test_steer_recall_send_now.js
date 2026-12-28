// 2026-12-28: a message sent while Javis works has two buttons until it is read (take back, send now), and the status
// box shown while tools run keeps one size. Runs the real steer-acts.js on a small fake page.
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
const acts = read("dashboard/steer-acts.js");
function page(answer) {
  const chat = new El(), calls = [], notices = [], goal = [], convo = [], notes = {}, changed = [];
  const g = { state: "running", them: ["old", "hi"], moi: true, vong: 3, toiDa: 3 };
  const ctx = {
    document: { createElement: () => new El() }, Icons: { ic: (n) => n }, escapeHtml: (s) => s, encodeURIComponent, console,
    fetch: async (url, o) => { calls.push([url, o?.method]); if (answer instanceof Error) throw answer; return { ok: true, json: async () => answer }; },
    window: { t: (k) => k, JavisLenh: { goalOf: () => g, goalCap: 20, saveGoals: () => goal.push({ ...g, them: [...g.them] }) } },
  };
  vm.createContext(ctx);
  vm.runInContext(acts, ctx);
  const api = ctx.window.JavisSteerActs({ chatArea: chat, notes, notice: (s) => notices.push(s), sameText: (s) => s,
    sid: () => "S1", convo: () => convo, changed: (s) => changed.push(s) });
  const add = (id, over, canNow) => {
    const div = chat.appendChild(new El()), note = div.appendChild(new El()), entry = { role: "user", text: "hi" };
    convo.push(entry); notes["s" + id] = note;
    api.arm(id, { div, note, entry, sid: "S1", text: "hi", goal: false, ...over }, canNow);
    return { div, note, buttons: () => (div.kids[1] ? div.kids[1].kids : []) };
  };
  return { chat, calls, notices, goal, add, api, convo, changed };
}

(async () => {
  let p = page({ ok: true }), m = p.add(5, {}, true);
  check("a waiting message has both buttons, each with a name for screen readers",
    m.buttons().length === 2 && m.buttons().map((b) => b.attrs["aria-label"]).join() === "app.steer_now_tip,app.steer_recall");
  check("no turn to cut: only the X", page({}).add(5, {}, false).buttons().length === 1);
  await p.api.act(5, "recall");
  check("X: asks the server, then the message leaves the chat and the copy kept for a reload",
    p.calls[0].join() === "/sessions/S1/steer/5/recall,POST" && !p.chat.kids.length && !p.convo.length && p.changed.join() === "S1", p.calls);

  // Javis started again while messages waited: they are known by their text, under new numbers. What a Cloud turn left
  // undone is said, and nothing of it reads "read".
  const list = { items: [{ id: 91, text: "A", can_now: true }], dropped: [{ text: "B", failed: true }, { text: "C", failed: false }] };
  p = page(list);
  p.chat.querySelectorAll = () => [];
  const [a, b, c, d] = ["A", "B", "C", "D"].map((text, n) => p.add(n + 1, { text }, true));
  await p.api.redraw("S1");
  check("after a restart a waiting message keeps its buttons, under its new number", a.buttons().length === 2);
  await p.api.act(91, "recall");
  check("and they mean this message", p.calls.at(-1)[0] === "/sessions/S1/steer/91/recall", p.calls);
  check("a message that a Cloud turn ended without is not called read",
    [b, c, d].map((x) => x.note.textContent).join() === "app.steer_failed,app.steer_dropped,app.steer_read" && !b.buttons().length);

  p = page({ ok: false, code: "late" }); m = p.add(6, {}, true);
  await p.api.act(6, "recall");
  check("X too late: said plainly, the message stays, its buttons go",
    p.notices.join() === "app.steer_late" && p.chat.kids.length === 1 && m.note.textContent === "app.steer_read" && !m.buttons().length, p.notices);

  p = page({ ok: true }); m = p.add(7, {}, true);
  await p.api.act(7, "now");
  check("send now: the message stays and says it is being read", p.calls[0][0].endsWith("/steer/7/now") && p.chat.kids.length === 1
    && m.note.textContent === "app.steer_now_doing" && !m.buttons().length);

  p = page(new Error("offline")); m = p.add(8, {}, true);
  await p.api.act(8, "recall");
  check("network down: nothing changes, the buttons can be pressed again",
    p.notices.join() === "app.steer_act_err" && m.buttons().length === 2 && m.buttons().every((b) => !b.disabled) && p.chat.kids.length === 1);

  p = page({ ok: true }); p.add(9, { goal: true }, true);
  await p.api.act(9, "recall");
check("a message of a /goal leaves the goal too", p.goal.length === 1 && p.goal[0].them.join() === "old" && p.goal[0].moi === false, p.goal);
  p = page({ ok: true }); p.add(10, { goal: true }, true);
  await p.api.act(10, "now");
  check("send now in a /goal: the next round starts at once and one is allowed", p.goal[0].tiepNgay === true && p.goal[0].toiDa === 4, p.goal);
  p = page({ ok: false, code: "late" }); p.add(11, { goal: true }, true);
  await p.api.act(11, "now");
  check("too late in a /goal: the round goes on as usual", p.goal[1].tiepNgay === false, p.goal);
  check("chat-lenh.js lends the goal", /goalOf: mucTieuCua, goalCap: GOAL_TRAN, saveGoals/.test(read("dashboard/chat-lenh.js")));

  check("read, running or dropped: the buttons go", /steerActs\("disarm", data\.ids\)/.test(app)
    && (() => { const x = page({}), y = x.add(1, {}, true); x.api.disarm([1]); return !y.buttons().length; })());
  check("the buttons' code is fetched on demand, and calls reach it in order", /"steeracts": \[\s*"\/static\/steer-acts\.js/.test(read("dashboard/index.html"))
    && !/<script[^>]*steer-acts\.js/.test(read("dashboard/index.html")) && /_steerActs\.then\(a => a\[op\]\(\.\.\.args\)\)/.test(app));
  const panel = read("dashboard/inbox-agent-chat.js");
  check("the inbox agent panel has the same two actions", /recall/.test(panel) && /"now"/.test(panel) && /steer-btn/.test(panel));
  const keys = ["app.steer_now", "app.steer_now_tip", "app.steer_recall", "app.steer_now_doing", "app.steer_late", "app.steer_now_late",
    "app.steer_act_err", "ib.ag_steer_now_doing", "ib.ag_steer_late", "ib.ag_steer_now_late"];
  check("strings in both languages, no long dashes", keys.every((k) => vi[k] && en[k] && !/[\u2013\u2014]/.test(vi[k] + en[k])));

  if (fails) { console.log(`\n${fails} FAILED`); process.exit(1); }
  console.log("\nPASS");
})();
