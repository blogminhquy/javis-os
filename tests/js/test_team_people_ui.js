// G1: a signed-in person's message on the owner's Team page is a named chat bubble, never an unattributed system line.
//
//     python tests/run.py --js team_people_ui -v
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const TM = require(path.join(ROOT, "dashboard", "teams.js"));
const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));
const css = fs.readFileSync(path.join(ROOT, "dashboard", "console.css"), "utf8");

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + extra));
  if (!cond) fails++;
}

check("the person mark has a label in both languages", !!vi["teams.person"] && !!en["teams.person"]);
const ctx = { members: [], authors: {} };
const m = { id: 41, ts: 1, author_kind: "member", author_ref: "lan", author_name: "Lan <b>x</b>",
  content: "Xin duyệt: chuyển 50 triệu\n<img src=x>", meta: {} };
let h = TM.messageHtml(m, ctx);
check("a person's message is a chat bubble, not a system line", h.includes("tm-msg-person") && h.includes("tm-bubble")
  && !h.includes("tm-sys"), h);
check("it names the sender, escaped, with the person mark", h.includes("Lan &lt;b&gt;x&lt;/b&gt;")
  && h.includes("tm-person") && h.includes(vi["teams.person"]) && !h.includes("<b>x</b>"), h);
check("its text is plain and escaped", h.includes("&lt;img src=x&gt;") && !h.includes("<img src=x>"), h);
check("no reaction and no pin on a person's message", !h.includes("data-decision") && !h.includes("tm-react"), h);
check("reply and copy stay", h.includes('data-reply="41"') && h.includes('data-copy="41"'), h);
h = TM.messageHtml({ id: 42, author_kind: "member", author_ref: "lan", content: "hi", meta: {} }, ctx);
check("without a stored name the account id is shown", h.includes(">lan<"), h);
h = TM.messageHtml({ id: 43, author_kind: "system", content: "Xin duyệt", meta: {} }, ctx);
check("control: a real system line is still a system line", h.includes("tm-sys"), h);
const prev = TM.previewText({ last: { author_kind: "member", author: "Lan", text: "Xin duyệt: chuyển 50 triệu" } }, []);
check("the team list preview names the person", prev.indexOf("Lan: ") === 0, prev);
const ref = TM.replyRefHtml({ id: 50, reply_to: 41, author_kind: "agent", author_ref: "ag", content: "ok" },
  { byId: { 41: m }, members: [], authors: {} });
check("a reply quoting a person names them", ref.includes("Lan &lt;b&gt;x&lt;/b&gt;") && !ref.includes(vi["teams.system"]), ref);
const found = TM.searchResultsHtml([{ id: 41, ts: 1, author_kind: "member", author_ref: "lan", author_name: "Lan",
  snippet: "Xin duyệt" }], [], "duyệt");
check("a search hit names the person", found.includes(">Lan<") && !found.includes(vi["teams.system"]), found);
check("the person's name and mark are at least 16px", /\.tm-msg-person \.tm-head, \.tm-msg-person \.tm-who \{ font-size: 16px; \}/
  .test(css) && /\.tm-person \{[^}]*font-size: 16px/.test(css));

if (fails) { console.log(fails + " FAIL"); process.exit(1); }
console.log("all team people UI checks passed");
