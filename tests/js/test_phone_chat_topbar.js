/* Phone chat top bar, one look on the Chat, Coding and Partners pages (2026-12-27).
 *
 * The Chat page kept its buttons, the chat's name, the project chip and the outline button on ONE row: on a 360px screen the
 * name had about 40px left and read "K...". Now both pages have two rows: the buttons, then the name with the outline button
 * at the right end. Run: node tests/js/test_phone_chat_topbar.js
 */
const fs = require("fs"), path = require("path");
const D = path.join(__dirname, "..", "..", "dashboard");
const read = (f) => fs.readFileSync(path.join(D, f), "utf8");
const CSS = read("console.css"), CONSOLE = read("console.js"), CODING = read("coding.js"), WS = read("workspace.js");
const fails = [];
const check = (name, ok, got) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok || got === undefined ? "" : " | " + got)); if (!ok) fails.push(name); };
const px = (s, re) => { const m = s.match(re); return m ? parseFloat(m[1]) : NaN; };

const from = CSS.indexOf("/* Phone chat top bar (2026-12-27)");
check("the block is there", from !== -1);
const block = CSS.slice(from, CSS.indexOf("\n}\n", from) + 3);
check("it is for phones only", /^\/\*[\s\S]*?\*\/\n@media \(max-width:860px\) \{/.test(block));
const rule = (sel) => { const i = block.indexOf("  " + sel + " {"); return i < 0 ? "" : block.slice(i, block.indexOf("}", i) + 1); };

// ---- the Chat and Coding pages: a grid of two rows ----
const BAR = ".chatpage-main > .chatpage-bar", bar = rule(BAR);
const areas = (bar.match(/grid-template-areas:([^;]+);/) || [])[1] || "";
const rows = (areas.match(/"[^"]+"/g) || []).map((r) => r.replace(/"/g, "").split(/\s+/));
check("two rows", rows.length === 2, areas);
check("the first row is the buttons, the project chip at its right edge", (rows[0] || []).join(" ") === "side chips chips", areas);
check("the second row is the name, then the outline button at the right end", (rows[1] || []).join(" ") === "name name marks", areas);
check("the Tab key follows the rows", /reading-flow:grid-rows;/.test(bar));
check("the name takes the room that is left and may shrink", /grid-template-columns:auto minmax\(0,1fr\) auto;/.test(bar));
for (const [who, area] of [[".cp-side-toggle", "side"], [".proj-chip-host", "chips"], ["#chatMarks", "marks"], [".cp-conv-host", "name"]])
  check(who + " stands in '" + area + "'", rule(BAR + " > " + who).includes("grid-area:" + area + ";"));
check("the base rules sit in a later sheet with one class, so these need two to win",
  /\n    \.chatpage-bar\{ display:flex;/.test(CONSOLE) && /\n      \.chatpage-bar\{ gap:6px;/.test(CONSOLE));
check("a phone on its side keeps one row: the height is for the messages and the composer",
  CSS.slice(from).includes('@media (min-width:600px) and (max-width:860px) and (max-height:500px) {\n  ' + BAR
    + ' { grid-template-columns:auto minmax(0,1fr) auto auto; grid-template-areas:"side name chips marks"; }'));
check("the Coding page has the same bar, and its error line gets a row of its own",
  /class="chatpage-bar"/.test(CODING) && /class="cp-conv-host"/.test(CODING) && rule(BAR + " > .cd-err").includes("grid-column:1 / -1;"));
check("an open file hides the name row, not the button that opens the drawer",
  rule(".chatpage-main.edit-on > .chatpage-bar > :is(.cp-conv-host, #chatMarks)").includes("display:none;"));
check("the Partners page keeps its row of buttons, then the partner's name with the slot of the outline button",
  /<div class="ws-bar">[\s\S]+?<div class="ws-idrow">[\s\S]{0,260}id="wsIdentity"[\s\S]{0,200}class="ws-marks-host"/.test(WS));

// ---- one look for both ----
const buttons = rule(".chatpage-bar > .cp-side-toggle, .chatpage-bar .cts-btn, .ws-bar > .ws-ico, .ws-bar > #wsFiles");
check("the buttons of both pages share one rule", !!buttons);
const size = px(buttons, /width:(\d+)px/), high = px(buttons, /[^-]height:(\d+)px/);
check("they are square", size > 0 && size === high, size + "x" + high);
const [up, reach, down] = ((block.match(/\.ws-bar \.proj-chip::after \{[^}]*inset:-(\d+)px -(\d+)px -(\d+)px;/) || []).slice(1)).map(Number);
check("a thumb hits 44px each way", size + 2 * reach >= 44 && size + up + down >= 44, [size, up, reach, down].join(", "));
check("the reach down stops where the name row begins", down <= px(bar, /gap:(\d+)px/), down);
const gaps = [px(bar, /gap:\d+px (\d+)px/), px(CSS, /@media \(max-width:860px\) \{\n  \.ws-bar \{[^}]*gap:(\d+)px/),
  px(rule(".chatpage-bar .proj-chip-host"), /gap:\d+px (\d+)px/)];
check("and never the button next to it: the gaps are as wide as two reaches", gaps.every((g) => g >= 2 * reach), gaps.join(", "));
const below = px(bar, /padding:0 0 (\d+)px;/);
check("no tap area of the name row covers what is below the bar", [px(rule(".chatpage-bar .cp-conv::after"), /inset:0 0 -(\d+)px/),
  px(block, /\.ws-marks-host > #chatMarks \.cm-nut::after \{[^}]*inset:0 0 -(\d+)px/)].every((d) => d <= below), below);
check("the project chip looks the same on both", !!rule(".chatpage-bar .proj-chip, .ws-bar .proj-chip"));
const marks = rule(".chatpage-bar > #chatMarks .cm-nut, .ws-marks-host > #chatMarks .cm-nut");
check("the outline button too, inside its row and not pushed over the first message", /top:0; right:0;/.test(marks), marks);
check("the notice of an archived chat has a row of its own and grows with its words", /order:1; height:auto;/.test(rule(".chatpage-bar .cs-arch-chip")));
check("a name reads at 16px on both", /font-size:16px;/.test(rule(".ws-id strong")) && !/font/.test(rule(".chatpage-bar .cp-conv").replace("font-weight", ""))
  && /\.cp-conv\{[^}]*font:500 16px/.test(CONSOLE));

console.log(fails.length ? "\nFAILED " + fails.length + ": " + fails.join("; ") : "\nOK");
process.exit(fails.length ? 1 : 0);
