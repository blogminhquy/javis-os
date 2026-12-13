/* "Discuss with Agent" panel of the Chatbot inbox: no row of ready-made questions above the box.

       node tests/js/test_inbox_agent_no_quick_chips.js

   The owner asked for the four suggestion chips to go (2026-12-13): they took a row of a narrow panel, and the line in
   the empty panel already says what the agent can be asked. This file keeps the row from coming back in pieces: the
   markup, its click handler, its styles and its dictionary keys all go together, and the box itself stays. */
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const JS = read("dashboard/inbox-agent-chat.js");
const CSS = read("dashboard/inbox-v5.css") + read("dashboard/inbox-compact.css");
const VI = JSON.parse(read("dashboard/i18n/vi.json"));
const EN = JSON.parse(read("dashboard/i18n/en.json"));

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// The markup the panel is mounted with: from the first row to the footer.
const a = JS.indexOf("box.innerHTML =\n      '<div class=\"ag-head\"></div>'");
const b = JS.indexOf("ib.ag_foot", a);
check("the panel markup is found", a !== -1 && b > a);
const mount = JS.slice(a, b);
check("no row of suggestion chips in the panel", !/ag-chips|ag-qc/.test(mount));
check("the messages are followed by the call bar and the box, nothing between",
  /'<div class="ag-msgs" aria-live="polite"><\/div>' \+\s*(\/\/[^\n]*\n\s*)*'<div class="call-bar ag-callbar" hidden>/.test(mount), mount.slice(0, 600));
check("the box, the mic, the file button and Send are still there",
  /<textarea rows="1"/.test(mount) && /ag-mic/.test(mount) && /ag-plus/.test(mount) && /ag-send/.test(mount));
check("no chip code left behind (list, click handler, disabling)", !/\bQUICK\b/.test(JS) && !/ag-qc|ag-chips/.test(JS));
check("no chip styles left behind", !/\.ag-chips|\.ag-qc/.test(CSS));
const left = Object.keys(VI).concat(Object.keys(EN)).filter((k) => /^ib\.ag_(quick|q\d)/.test(k));
check("no chip labels left in the dictionaries", left.length === 0, left.join(","));
// What the agent can be asked is still said, by the line of the empty panel.
check("the empty panel still says what to ask", JS.indexOf('"ib.ag_empty"') !== -1 && !!VI["ib.ag_empty"] && !!EN["ib.ag_empty"]);

console.log();
if (fails.length) {
  console.log("FAILED " + fails.length + ": " + fails.join(", "));
  process.exit(1);
}
console.log("OK - test_inbox_agent_no_quick_chips: all pass");
