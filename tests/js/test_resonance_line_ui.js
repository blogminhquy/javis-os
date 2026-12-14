// The goal card in chat is ONE status line (dashboard/chat-resonance.js, owner decision 2026-12-14).
//
//     python tests/run.py --js resonance_line_ui -v
//
// Chat shows what the work is, its state and a chevron that opens the details in place. Nothing in the line asks for
// approval, an older card of the same goal is hidden, and the assistant panel keeps its own view.
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const RS = require(path.join(ROOT, "dashboard", "chat-resonance.js"));
const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));
const css = fs.readFileSync(path.join(ROOT, "dashboard", "style.css"), "utf8");

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + extra));
  if (!cond) fails++;
}

const base = { goal_id: "g1", revision: 3, status: "active", run_state: "running", block_reason: "", fit: "unknown",
  understanding: "Viết <b>báo cáo</b> tuần", budget_calls: 6, calls_used: 1,
  assumptions: ["Dùng số liệu tuần này"], directives: [{ field: "constraint", key: "k", text: "không quá một trang" }],
  criteria: [{ id: "c1", evaluator: "artifact_contract", verdict: "unknown", description: "Có file báo cáo" }] };

// ───────────── the line itself ─────────────
const line = RS.lineHtml(base);
check("one line: name of the block, what the work is, its state", line.includes(vi["resonance.line_title"])
  && line.includes("báo cáo") && line.includes(vi["resonance.st_running"]), line);
check("one line: text from the model is escaped", !line.includes("<b>báo cáo</b>") && line.includes("&lt;b&gt;"));
check("one line: no action button, no approval question, no list of assumptions or constraints",
  !/class="rs-act/.test(line) && !/fit_ok|fit_no|out_ok|approve_scope/.test(line)
  && !line.includes("Dùng số liệu tuần này") && !line.includes("không quá một trang"), line);
check("one line: a chevron button opens the details and says so to a screen reader",
  /class="rs-tog rs-row-tog" data-tog="expand" aria-expanded="false" aria-label="[^"]+"/.test(line), line);
check("one line: a running goal is not shown as a warning", !line.includes("rs-state-warn"));
const stuck = RS.lineHtml(Object.assign({}, base, { run_state: "blocked", block_reason: "engine_blocked" }));
check("one line: stuck work shows its state in the warning colour", stuck.includes("rs-state-warn")
  && stuck.includes(vi["resonance.st_engine_blocked"]), stuck);
const done = RS.lineHtml(Object.assign({}, base, { status: "succeeded" }));
check("one line: finished work says done, no warning", done.includes(vi["resonance.st_succeeded"])
  && !done.includes("rs-state-warn"));
check("one line: a note from the last action shows under it", RS.lineHtml(base, "Đã ghi nhận").includes("Đã ghi nhận"));
check("the new wording exists in both languages, without a long dash", vi["resonance.line_title"] && en["resonance.line_title"]
  && ![0x2013, 0x2014].some((c) => (vi["resonance.line_title"] + en["resonance.line_title"]).includes(String.fromCharCode(c))));
check("wording of the removed approval buttons is gone from both dictionaries",
  ["resonance.btn_fit_ok", "resonance.btn_fit_no", "resonance.fit_confirmed", "resonance.see_latest"]
    .every((k) => !(k in vi) && !(k in en)));

// ───────────── an unconfirmed understanding is not a question any more ─────────────
check("an unconfirmed understanding does not count as waiting for the owner", !RS.canChu(base));
const open = RS.viewHtml(base, "", { open: true, chat: true });
check("details: stop, pause and drop stay reachable, with a way back to one line", open.includes('data-act="pause"')
  && open.includes('data-act="cancel"') && open.includes('data-act="drop"') && open.includes('data-tog="collapse"'), open);
check("details: no button asks whether the understanding is right", !/data-act="fit_(ok|no)"/.test(open));
const askOpen = RS.viewHtml(Object.assign({}, base, { source_drift: { path: "a.md" } }), "", { open: true, chat: true });
check("details in chat can always be folded back, even when something waits for the owner",
  askOpen.includes('data-tog="collapse"'));

// ───────────── drawing in the page: newest chat card is a line, older ones hidden, panel unchanged ─────────────
function el(cls) {
  const cl = new Set(cls.split(" "));
  return { className: cls, innerHTML: "x", _open: false,
    classList: { toggle(k, on) { if (on) cl.add(k); else cl.delete(k); }, contains: (k) => cl.has(k) },
    has: (k) => cl.has(k) };
}
const older = el("rs-card"), newest = el("rs-card"), panel = el("rs-card rsa-card");
global.document = { querySelectorAll: () => [older, newest, panel] };
RS.render(newest, base, "");
check("chat: the newest card of a goal is the status line", newest.innerHTML.includes("rs-row") && newest.has("rs-one")
  && !newest.has("rs-old") && !/class="rs-act/.test(newest.innerHTML), newest.innerHTML.slice(0, 200));
check("chat: an older card of the same goal is hidden and empty", older.has("rs-old") && older.innerHTML === ""
  && !older.has("rs-one"));
check("assistant panel: keeps its own view, not the chat line", panel.innerHTML.includes("rs-head")
  && !panel.innerHTML.includes("rs-row") && !panel.has("rs-one") && !panel.has("rs-old"));
newest._open = true;
RS.render(newest, base, "");
check("chat: an opened card shows the details and drops the one-line look", newest.innerHTML.includes('data-act="cancel"')
  && newest.innerHTML.includes('data-tog="collapse"') && !newest.has("rs-one"));
delete global.document;

// ───────────── styles ─────────────
check("styles: the hidden older card and the line exist", /\.rs-card\.rs-old \{ display: none; \}/.test(css)
  && css.includes(".rs-row {") && css.includes(".rs-row-text {"));
const tog = (css.match(/\.rs-tog\.rs-row-tog \{[^}]*\}/) || [""])[0];
check("styles: the chevron is a 44px tap target", /width: 44px/.test(tog) && /height: 44px/.test(tog), tog);
check("styles: the line reads at 16px", /\.rs-card\.rs-one \{[^}]*font-size: 16px/.test(css));

console.log(fails ? `\n${fails} FAIL` : "\nOK");
process.exit(fails ? 1 : 0);
