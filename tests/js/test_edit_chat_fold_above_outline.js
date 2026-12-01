/* The fold button of the chat column beside an open file must sit above the chat outline strip.

       node tests/js/test_edit_chat_fold_above_outline.js

   Bug (2026-11-30): with a file open on the Chat page, the chat column moves to the right and gets a fold button in its
   top-right corner (.cedit-thu-btn, console.js). The chat outline strip (#chatMarks, chat-marks.js) runs the full height
   of that same right edge. The button had z-index 3 and the strip 4, so the strip covered the button: hovering it opened
   the outline list and a click never reached the button. Reproduced in Chromium with elementFromPoint.

   Both live in the same stacking context (the transcript has no z-index), so the button's z-index must stay above the
   strip's. */
const fs = require("fs");
const path = require("path");

const D = (f) => fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", f), "utf8");
const CON = D("console.js");
const CSS = D("style.css");

let fails = [];
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails.push(name);
}

const marks = CSS.match(/#chatMarks\s*\{[^}]*z-index:\s*(\d+)/);
check("#chatMarks has a z-index", !!marks);
const btn = CON.match(/\.chatpage-main\.edit-on > \.chatpage-slot > \.cedit-thu-btn\{[^}]*z-index:\s*(\d+)/);
check(".cedit-thu-btn has a z-index", !!btn);
if (marks && btn) {
  check("fold button (" + btn[1] + ") sits above the outline strip (" + marks[1] + ")",
    parseInt(btn[1], 10) > parseInt(marks[1], 10));
}
// The outline list (.cm-hop) lives inside #chatMarks, whose sticky z-index makes a stacking context, so its own z-index
// cannot lift it over the button. If someone takes that z-index off #chatMarks this test must be revisited.
check("#chatMarks is sticky (its own stacking context)", /#chatMarks\s*\{[^}]*position:\s*sticky/.test(CSS));

if (fails.length) { console.error("\n" + fails.length + " FAIL"); process.exit(1); }
console.log("\nOK - the edit-mode chat fold button is clickable over the outline strip");
