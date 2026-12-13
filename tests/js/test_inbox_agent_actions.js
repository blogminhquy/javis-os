// Action cards in the inbox "Bàn với Agent" panel (2026-12-13).
//
//   node tests/js/test_inbox_agent_actions.js
//
// The panel only reads; what should be done comes as a card the owner reads, edits, gives a permission level and runs
// with a click. The card's drawing runs here for real (its functions are lifted out of the panel's file), the wiring
// around it is read from the source.
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const AG = read("dashboard/inbox-agent-chat.js");
const CSS = read("dashboard/inbox-v5.css");
const COMPACT = read("dashboard/inbox-compact.css");
const vi = JSON.parse(read("dashboard/i18n/vi.json"));
const en = JSON.parse(read("dashboard/i18n/en.json"));

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra ? "  [" + extra + "]" : ""));
  if (!ok) fails++;
}
const fn = (src, head) => { const i = src.indexOf(head); return i < 0 ? "" : src.slice(i, src.indexOf("\n  }\n", i) + 4); };

// ---- the card, drawn for real ----
const start = AG.indexOf("  var ACT_ICON = ");
const body = AG.slice(start, AG.indexOf("\n", AG.indexOf("  var LV_DESC = ")) + 1) +
  ["  function whenValue(w) {", "  function levelName(v) {", "  function actDoneText(kind, d) {", "  function actionHtml(part, i, mi, c) {"]
    .map((h) => fn(AG, h) || h.replace(/\{$/, "{ throw new Error('missing'); }")).join("\n");
const S = { edits: {}, actWhen: {}, actLevel: {}, running: "" };
const esc = (x) => String(x == null ? "" : x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const ctx = {
  D: { esc, ic: (n) => "[" + n + "]" },
  t: (k, p) => { let s = vi[k] || k; Object.keys(p || {}).forEach((x) => { s = s.split("{" + x + "}").join(p[x]); }); return s; },
  st: () => S,
};
vm.createContext(ctx);
vm.runInContext(body + "\nthis.actionHtml = actionHtml; this.whenValue = whenValue;", ctx);
const draw = (part) => ctx.actionHtml(Object.assign({ type: "action", key: "0123456789abcdef", title: "", when: "", level: "", state: "new" }, part), 1, 2, { id: 7 });

check("a time the agent wrote fills the picker", ctx.whenValue("2026-12-20 9:05") === "2026-12-20T09:05" &&
  ctx.whenValue("2026-12-20T09:05") === "2026-12-20T09:05" && ctx.whenValue("sáng mai") === "", ctx.whenValue("2026-12-20 9:05"));
let h = draw({ kind: "task", title: "Kiểm kho", do: "Kiểm tồn kho cho khách <b>Tâm</b>", level: "full" });
check("a task card: its words in an editable box, escaped", /<textarea class="ag-q ag-edit"[^>]*>Kiểm tồn kho cho khách &lt;b&gt;Tâm&lt;\/b&gt;<\/textarea>/.test(h), h);
check("its time, empty meaning now", /<input type="datetime-local" class="ag-act-when" value="">/.test(h) && h.includes(vi["ib.ag_act_when_now"]));
check("the three levels, each saying what it allows", (h.match(/class="ag-level-r"/g) || []).length === 3 &&
  h.includes(vi["ib.ag_lv_full_d"]) && h.includes(vi["ib.ag_lv_suggest_d"]) && h.includes(vi["ib.ag_lv_auto_d"]), h);
check("full access proposed by the agent is never preselected: the lightest is, with a note",
  /value="suggest" checked/.test(h) && !/value="full" checked/.test(h) && h.includes(vi["ib.ag_act_full_hint"]), h);
let h2 = draw({ kind: "task", do: "x", level: "auto" });
check("a lighter level proposed by the agent is preselected", /value="auto" checked/.test(h2) && !h2.includes(vi["ib.ag_act_full_hint"]), h2);
S.actLevel["0123456789abcdef"] = "full";
h2 = draw({ kind: "task", do: "x", level: "full" });
check("full access once the owner picks it, and the note goes", /value="full" checked/.test(h2) && !h2.includes(vi["ib.ag_act_full_hint"]), h2);
S.actLevel = {};
check("radio groups are per card", /name="ag-lv-7-2-1"/.test(h));
check("its button hands the job over, Skip beside it", h.includes(vi["ib.ag_act_run_task"]) && /class="s-btn ag-run"/.test(h) &&
  /class="s-btn-ghost ag-adrop"/.test(h));
h = draw({ kind: "task", do: "x" });
check("no level from the agent: the lightest is checked", /value="suggest" checked/.test(h), h);
S.actLevel["0123456789abcdef"] = "auto"; S.actWhen["0123456789abcdef"] = "2026-12-21T08:00"; S.edits["0123456789abcdef"] = "đã sửa";
h = draw({ kind: "task", do: "x", level: "full" });
check("what the owner changed survives a redraw: words, time, level",
  />đã sửa<\/textarea>/.test(h) && /value="2026-12-21T08:00"/.test(h) && /value="auto" checked/.test(h), h);
S.actLevel = {}; S.actWhen = {}; S.edits = {};
h = draw({ kind: "remind", do: "Gọi khách", when: "2026-12-20 09:30" });
check("a reminder: a time, no level", /value="2026-12-20T09:30"/.test(h) && !/ag-level-r/.test(h) && h.includes(vi["ib.ag_act_run_remind"]) &&
  !h.includes(vi["ib.ag_act_when_now"]), h);
h = draw({ kind: "note", do: "Khách thích giao sáng" });
check("a note: no time, no level", !/ag-act-when/.test(h) && !/ag-level-r/.test(h) && h.includes(vi["ib.ag_act_run_note"]), h);
S.running = "0123456789abcdef";
h = draw({ kind: "task", do: "x" });
check("while it runs every field and button is held", /ag-edit"[^>]*disabled/.test(h) && /ag-act-when"[^>]*disabled/.test(h) &&
  /class="s-btn ag-run" disabled/.test(h) && h.includes(vi["ib.ag_act_running"]), h);
S.running = "";
h = draw({ kind: "task", do: "x", state: "done", done: { text: "Kiểm kho thật", level: "full", orchestration: "off" } });
check("a task that ran: the words that ran and its level, no buttons", h.includes("Kiểm kho thật") && !/ag-run|ag-edit|ag-adrop/.test(h) &&
  h.includes(ctx.t("ib.ag_act_task_done", { level: vi["ib.ag_lv_full"] })), h);
check("and when the board does not run jobs, it says so", h.includes(vi["ib.ag_act_queued"]));
h = draw({ kind: "task", do: "x", state: "done", done: { text: "x", level: "auto", orchestration: "auto" } });
check("not when it does", !h.includes(vi["ib.ag_act_queued"]));
h = draw({ kind: "task", do: "x", state: "done", done: { text: "x", level: "suggest", due_human: "08:00 21/12/2026", orchestration: "off" } });
check("a task set for later says when, and nothing about the board yet",
  h.includes(ctx.t("ib.ag_act_task_later", { when: "08:00 21/12/2026", level: vi["ib.ag_lv_suggest"] })) && !h.includes(vi["ib.ag_act_queued"]), h);
h = draw({ kind: "remind", do: "x", state: "done", done: { text: "x", due_human: "09:30 20/12/2026" } });
check("a reminder that was set says when", h.includes(ctx.t("ib.ag_act_remind_done", { when: "09:30 20/12/2026" })), h);
h = draw({ kind: "note", do: "x", state: "dropped" });
check("a skipped card can be taken back", h.includes(vi["ib.ag_act_dropped"]) && /class="ag-link ag-aundo"/.test(h) && !/ag-run/.test(h), h);

// ---- the wiring ----
check("in a call, a new card is read out as a proposal to press, one that ran is not read again",
  /if \(p\.type === "action"\) return p\.state === "new" \? t\("ib\.ag_call_action"\)/.test(fn(AG, "  function spokenOf(msg) {")) &&
  vi["ib.ag_call_action"] && en["ib.ag_call_action"]);
check("the answer's action parts are drawn as cards", /if \(part\.type === "action"\) return actionHtml\(part, i, mi, c\);/.test(AG));
const ra = fn(AG, "  async function runAction(c, mi, pi, text, when, level) {");
check("the button sends the card's key with the words, time and level the owner left",
  /"\/conversations\/" \+ c\.id \+ "\/agent-chat\/action"/.test(ra) && /key: part\.key, action: "run", kind: part\.kind, text: words/.test(ra) &&
  /level: part\.kind === "task" \? \(level \|\| "suggest"\) : ""/.test(ra), ra.slice(0, 200));
check("a reminder with no time is caught before it is sent", /part\.kind === "remind" && !when\) \{ D\.toast\(t\("ib\.ag_act_need_when"\)\); return; \}/.test(ra));
check("one run at a time, and a refusal reloads the discussion to show what is true",
  /if \(!part \|\| !part\.key \|\| !words \|\| s\.running\) return;/.test(ra) && /D\.toast\(t\("ib\.ag_act_err", \{ err: e\.message \}\)\);\s*load\(c\);/.test(ra));
check("a note refreshes the profile shown beside the chat", /if \(part\.kind === "note" && D\.onProfile\) D\.onProfile\(c\);/.test(ra));
check("clicks: run with the card's time and checked level, skip, undo",
  /else if \(b\.classList\.contains\("ag-run"\)\) \{\s*var wi = card\.querySelector\("\.ag-act-when"\), lr = card\.querySelector\("\.ag-level-r:checked"\);\s*runAction\(c, mi, pi, words, wi \? wi\.value : "", lr \? lr\.value : ""\);/.test(AG) &&
  /ag-adrop"\)\) dropAction\(c, mi, pi, false\)/.test(AG) && /ag-aundo"\)\) dropAction\(c, mi, pi, true\)/.test(AG));
const rf = fn(AG, "  function refresh(c) {");
check("a job running now: the open panel reads the discussion again every 20 seconds for 30 minutes, not while busy or editing",
  /if \(part\.kind === "task" && d\.done && !d\.done\.due_human && d\.done\.orchestration === "auto"\) s\.jobWait = Date\.now\(\);/.test(ra) &&
  /Date\.now\(\) - s\.jobWait > 1800000 \|\| Date\.now\(\) - \(s\.jobPoll \|\| 0\) < 20000\) return;/.test(rf) &&
  /if \(s\.busy \|\| s\.sending \|\| s\.loading \|\| s\.running\) return;/.test(rf) && /a\.closest\("\.ag-card"\)\) return;/.test(rf) &&
  /load\(c\);/.test(rf), rf);
check("the time and level the owner picks are kept per card",
  /contains\("ag-act-when"\)\) \{ actField\(ed, "actWhen", ed\.value\); return; \}/.test(AG) &&
  /contains\("ag-level-r"\)\) \{ actField\(box, "actLevel", box\.value\); return; \}/.test(AG) && /actWhen: \{\}, actLevel: \{\}, running: ""/.test(AG));

// ---- looks and words ----
check("16px and a 44px time picker on a phone, compact on a computer",
  /\.ag-act-when \{[^}]*min-height: 44px;[^}]*font-size: 16px;/.test(CSS) && /\.ag-act-title, \.ag-when, \.ag-act-when, \.ag-act-hint \{ font-size: 14px; \}/.test(COMPACT) &&
  /\.ag-act-hint \{[^}]*font-size: 16px;/.test(CSS));
check("full access is marked as a warning", /\.ag-level label:has\(input\[value="full"\]:checked\) \{ border-color: var\(--warn-line\);/.test(CSS));
const keys = Object.keys(vi).filter((k) => k.startsWith("ib.ag_act_") || k.startsWith("ib.ag_lv_"));
check("every card word in both languages", keys.length >= 26 && keys.every((k) => en[k]), keys.filter((k) => !en[k]).join(","));
check("the panel's info tells the owner about the cards", vi["ib.ag_info"].includes("chỉ chạy khi bạn bấm") && en["ib.ag_info"].includes("runs only when you press it"));
const words = keys.concat(["ib.ag_info"]).map((k) => vi[k] + en[k]).join("") + body;
check("no long dashes", !/[\u2013\u2014]/.test(words));

console.log(fails ? "\nFAIL - test_inbox_agent_actions: " + fails : "\nOK - test_inbox_agent_actions: all pass");
process.exit(fails ? 1 : 0);
