/* The failed-check card acts in the web chat itself (chat-viec.js, 2026-12-15).

       node tests/js/test_check_card_chat.js

   Owner: the card with the points and the buttons lived only in an assistant's Jobs tab, while the chat got text and
   reply buttons that sent a message for the AI (slow, a model turn, sometimes misread). Now the chat's "kiem" job card
   (chat-check-card.js, lazy group "checkcard") reads the job's live state (GET /kanban/task/acceptance), shows what the job did, the points with tick boxes and
   the two buttons, which post to the same route as the Jobs tab. A pick made anywhere fires
   `javis:agent-jobs-changed` and every such card on screen reads its job again. A job no chat gave lands in another
   chat: the chat on screen gets one line with a button to it. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const D = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const VI = JSON.parse(D(path.join("i18n", "vi.json")));
const EN = JSON.parse(D(path.join("i18n", "en.json")));

const fails = [];
const check = (name, cond, them) => {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && them ? "  [" + String(them).slice(0, 500) + "]" : ""));
  if (!cond) fails.push(name);
};

// ---- a stand-in browser: window events, fetch, FormData ----
const listeners = {};
global.window = {
  addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
  dispatchEvent: (e) => { (listeners[e.type] || []).forEach((fn) => fn(e)); return true; },
};
global.CustomEvent = function (type) { this.type = type; };
const boxes = [];
global.document = { querySelectorAll: (sel) => (sel === ".viec-kiem-box[data-id]" ? boxes : []) };
global.FormData = function () { this.data = {}; this.append = (k, v) => { this.data[k] = v; }; };
let server = null;
const calls = [];
global.fetch = (url, opts) => {
  calls.push({ url, method: (opts && opts.method) || "GET", body: opts && opts.body ? opts.body.data : null });
  return Promise.resolve({ json: () => Promise.resolve(server(url, opts)) });
};
const tick = (ms) => new Promise((r) => setTimeout(r, ms || 0));

const V = require("../../dashboard/chat-viec.js");
const C = require("../../dashboard/chat-check-card.js");

function fakeMsg() {
  const cls = new Set(["msg-javis"]);
  const box = {
    _html: "", _on: {}, _id: "",
    get innerHTML() { return this._html; }, set innerHTML(v) { this._html = String(v); },
    getAttribute: (k) => (k === "data-id" ? box._id : null),
    addEventListener: (ev, fn) => { box._on[ev] = fn; },
    querySelector: () => null,
  };
  const bubble = {
    _html: "<p>• 1 bài đăng sai nhóm</p>",
    insertAdjacentHTML(where, h) {
      this._html = where === "afterbegin" ? h + this._html : this._html + h;
      const m = h.match(/class="viec-kiem-box" data-id="([^"]*)"/);
      if (m) { box._id = m[1]; boxes.push(box); }
    },
    querySelector: (sel) => (sel === ".viec-kiem-box" && box._id ? box : sel === ".viec-head" ? {} : null),
  };
  const msg = {
    classList: { add: (c) => cls.add(c), contains: (c) => cls.has(c), remove: (c) => cls.delete(c) },
    querySelector: (sel) => (sel === ".bubble" ? bubble : null),
    _cls: cls, _box: box, _bubble: bubble,
  };
  return msg;
}
const click = (box, what) => box._on.click({ target: { closest: () => ({ disabled: false, getAttribute: () => what }) } });
const tickBox = (box, i, on) => box._on.change({ target: { classList: { contains: (c) => c === "viec-kiem-ck" },
  getAttribute: () => String(i), checked: on } });

const WAITING = { ok: true, id: "t_7", title: "Đăng gói bài", state: "waiting", retried: true,
  did: "Đã đăng 14 bài lên nhóm. " + "Chi tiết từng bài nằm trong báo cáo. ".repeat(6),
  points: [{ text: "1 bài đăng sai nhóm", detail: "post #14055 vào nhóm B", minor: false },
    { text: "1 bình luận đăng trễ 3 phút", detail: "", minor: true }] };

(async () => {
  // ---- 1. the pure parts ----
  let h = C.html(WAITING, {});
  check("what the job did comes first, folded to three lines with Show all", h.indexOf("viec-kiem-did viec-kiem-clamp") > 0
    && h.indexOf(VI["ajobs.ask.did_l"]) < h.indexOf(VI["ajobs.ask.check_head"]) && h.indexOf('data-k="more"') > 0, h);
  check("each point has a tick box, the minor one a chip", (h.match(/class="viec-kiem-ck"/g) || []).length === 2
    && h.indexOf(VI["ajobs.ask.minor"]) > 0, h);
  check("details stay folded behind a toggle", h.indexOf("post #14055") < 0 && h.indexOf('data-k="detail"') > 0, h);
  check("nothing ticked: Use the result is the main button and comes first",
    /viec-kiem-btn pri" data-k="accept"/.test(h) && h.indexOf('data-k="accept"') < h.indexOf('data-k="fix"'), h);
  check("a note is optional, behind a link; the self-fix shows as a soft chip",
    h.indexOf('data-k="box"') > 0 && h.indexOf("viec-kiem-o") < 0 && h.indexOf(VI["ajobs.ask.check_retried"]) > 0, h);
  h = C.html(WAITING, { pick: [0], detail: true, box: true, draft: "<b>x</b>" });
  check("one point ticked: Redo 1 point becomes the main button, first",
    /viec-kiem-btn pri" data-k="fix"/.test(h) && h.indexOf(VI["ajobs.ask.fix_n"].replace("{n}", "1")) > 0
    && h.indexOf('data-k="fix"') < h.indexOf('data-k="accept"'), h);
  check("details open, the note box is there, text escaped", h.indexOf("post #14055") > 0
    && h.indexOf("&lt;b&gt;x&lt;/b&gt;</textarea>") > 0 && h.indexOf("<b>x") < 0, h);
  check("busy: every control is disabled", (C.html(WAITING, { busy: true }).match(/disabled/g) || []).length >= 4);
  check("an error shows as an alert", C.html(WAITING, { err: "mất mạng" }).indexOf('role="alert">mất mạng') > 0);
  check("a decided job shows one line, no buttons", C.html({ state: "accepted" }, {}).indexOf(VI["viec.kiem_s_accepted"]) > 0
    && C.html({ state: "accepted" }, {}).indexOf("data-k=") < 0
    && C.html({ state: "redo" }, {}).indexOf(VI["viec.kiem_s_redo"]) > 0
    && C.html({ state: "other" }, {}).indexOf("viec-kiem-khac") > 0, C.html({ state: "accepted" }, {}));
  const pts = WAITING.points;
  check("the note lists only the ticked points when some are ticked",
    C.note(pts, [0], " sửa nhóm ") === VI["ajobs.ask.fix_only"] + "\n- 1 bài đăng sai nhóm (post #14055 vào nhóm B)\n\nsửa nhóm",
    JSON.stringify(C.note(pts, [0], " sửa nhóm ")));
  check("all or none ticked: only the owner's words", C.note(pts, [0, 1], "") === "" && C.note(pts, [], "x") === "x");

  // ---- 2. mounted: load, tick, send, the other cards follow ----
  let state = Object.assign({}, WAITING);
  server = (url, opts) => {
    if (opts && opts.method === "POST") { state = { ok: true, id: "t_7", state: "redo" }; return { ok: true, status: "ready", orchestration: "off" }; }
    return state;
  };
  const a = fakeMsg(), b = fakeMsg();
  V.ve(a, { kind: "task", status: "kiem", title: "Đăng gói bài", id: "t_7" });
  V.ve(b, { kind: "task", status: "kiem", title: "Đăng gói bài", id: "t_7" });
  check("the card asks the job's live state by id", calls.length === 2 && calls[0].url === "/kanban/task/acceptance?id=t_7"
    && calls[0].method === "GET", JSON.stringify(calls));
  check("until it answers, the stored text stays", !a._cls.has("viec-kiem-live") && a._box.innerHTML === "");
  await tick();
  check("live: the card draws the points and hides the stored copy", a._cls.has("viec-kiem-live")
    && a._box.innerHTML.indexOf("viec-kiem-ck") > 0, a._box.innerHTML);
  tickBox(a._box, 0, true);
  check("a tick redraws with Redo 1 point", a._box.innerHTML.indexOf(VI["ajobs.ask.fix_n"].replace("{n}", "1")) > 0);
  click(a._box, "fix");
  const post = calls[calls.length - 1];
  check("Redo posts straight to the acceptance route, no brain, the ticked point in the note",
    post.method === "POST" && post.url === "/kanban/task/acceptance" && post.body.id === "t_7" && post.body.decision === "fix"
    && post.body.brain === "" && post.body.note.indexOf("1 bài đăng sai nhóm") > 0
    && post.body.note.indexOf("bình luận") < 0, JSON.stringify(post));
  check("while it sends, the buttons are disabled", /data-k="fix" disabled/.test(a._box.innerHTML), a._box.innerHTML);
  await tick(400);
  check("after the pick every card of the job reads it again and says it was sent back",
    a._box.innerHTML.indexOf(VI["viec.kiem_s_redo"]) > 0 && b._box.innerHTML.indexOf(VI["viec.kiem_s_redo"]) > 0,
    a._box.innerHTML + " | " + b._box.innerHTML);
  check("AI self-running off: the card says the job only waits in the queue",
    a._box.innerHTML.indexOf(VI["ajobs.ask.ok_board_off"]) > 0, a._box.innerHTML);

  // A pick on the Jobs tab or the Tasks page fires the same event: an open card follows.
  state = Object.assign({}, WAITING);
  const c = fakeMsg();
  V.ve(c, { kind: "task", status: "kiem", title: "x", id: "t_7" });
  await tick();
  state = { ok: true, id: "t_7", state: "accepted" };
  window.dispatchEvent(new CustomEvent("javis:agent-jobs-changed"));
  await tick(400);
  check("a pick made elsewhere turns the card into Result used", c._box.innerHTML.indexOf(VI["viec.kiem_s_accepted"]) > 0,
    c._box.innerHTML);

  // A job deleted since, or no network: the stored text stays as it was.
  server = () => ({ ok: false, error: "Job not found" });
  const d = fakeMsg();
  V.ve(d, { kind: "task", status: "kiem", title: "x", id: "t_gone" });
  await tick();
  check("a job that is gone leaves the stored text", !d._cls.has("viec-kiem-live") && d._box.innerHTML === "");
  const e = fakeMsg();
  V.ve(e, { kind: "task", status: "kiem", title: "x" });
  check("no job id, no live card", !e._box._id);

  // ---- 3. the wiring around it ----
  const CSS = D("style.css"), APP = D("app.js"), TASKS = D("tasks.js"), AJ = D("agent-jobs.js"), HTML = D("index.html");
  const lazy = JSON.parse((HTML.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
  check("the card's code is a lazy group, not part of the start-up bundle",
    (lazy.checkcard || []).some((u) => /^\/static\/chat-check-card\.js\?v=\d+$/.test(u))
    && !/<script (?:defer )?src="\/static\/chat-check-card\.js/.test(HTML), JSON.stringify(lazy.checkcard));
  check("chat-viec.js fetches the group the first time such a card is drawn",
    /window\.JavisNapCham\.goi\("checkcard", function \(\) \{ if \(window\.JavisCheckCard\) window\.JavisCheckCard\.bind\(msgEl, viec\)/.test(D("chat-viec.js")));
  check("the stored copy hides once the live card is drawn, never before",
    /\.msg-viec\.viec-kiem-live \.bubble > :not\(\.viec-head\):not\(\.viec-kiem-box\) \{ display: none; \}/.test(CSS));
  check("phone sizes: 16px text, 22px tick boxes, 44px buttons", /\.viec-kiem-box \{[^}]*font-size: 16px/.test(CSS)
    && /\.viec-kiem-ck \{[^}]*width: 22px; height: 22px/.test(CSS) && /\.viec-kiem-btn \{[^}]*min-height: 44px/.test(CSS));
  check("a failed-check card is amber, not green", /\.msg-viec\.viec-kiem \.bubble \{ border-left-color: var\(--warn-line\)/.test(CSS)
    && /\.viec-kiem \.viec-head \.viec-ico \{ color: var\(--warn-ink\)/.test(CSS));
  check("the Tasks page announces its acceptance picks", /case "accok":[^\n]*\.then\(jobsChanged\)/.test(TASKS)
    && /case "accfix":[^\n]*\.then\(jobsChanged\)/.test(TASKS) && /function jobsChanged[\s\S]{0,120}javis:agent-jobs-changed/.test(TASKS));
  check("the Jobs tab announces them too (changed())", /function changed\(\)[\s\S]{0,120}javis:agent-jobs-changed/.test(AJ));
  check("a card landing in another chat leaves a line here with a button to it",
    /\} else \{\s*try \{ nudgeCheck\(data\.session_id, data\.content \|\| ""\); \} catch \(e\) \{\}/.test(APP)
    && /function nudgeCheck\(sid, content\) \{[\s\S]{0,900}v\.status !== "kiem"[\s\S]{0,900}openStoredSession\(sid\)/.test(APP), "");
  check("new code reaches the browser (cache versions bumped)", /chat-viec\.js\?v=8"/.test(HTML)
    && Number((HTML.match(/\/static\/app\.js\?v=(\d+)"/) || [])[1]) >= 168
    && Number((HTML.match(/style\.css\?v=(\d+)"/) || [])[1]) >= 189 && Number((HTML.match(/\/static\/tasks\.js\?v=(\d+)"/) || [])[1]) >= 13);
  const keys = ["viec.kiem_s_accepted", "viec.kiem_s_redo", "viec.kiem_s_done", "viec.kiem_s_other", "viec.kiem_s_closed",
    "viec.kiem_note_ph", "viec.kiem_nudge", "viec.kiem_nudge_open"];
  check("every new line has Vietnamese and English", keys.every((k) => VI[k] && EN[k]), keys.filter((k) => !VI[k] || !EN[k]));
  check("no em or en dash in the new lines", keys.every((k) => !/[\u2013\u2014]/.test(VI[k] + EN[k])));

  if (fails.length) { console.log("\n" + fails.length + " FAIL"); process.exit(1); }
  console.log("\nOK");
})();
