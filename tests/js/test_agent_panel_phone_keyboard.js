// "Bàn với Agent" on a phone with the keyboard up (2026-12-10).
//
//   node tests/js/test_agent_panel_phone_keyboard.js
//
// The panel kept every row while the owner typed: the composer was pushed under the keyboard and clipped, the caret sat
// in the clipped part (no caret on screen), the list lost the newest message, and iOS slid the whole page looking for
// the caret, so taps landed beside their buttons and the page looked frozen. These checks pin the fix.
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const AG = read("dashboard/inbox-agent-chat.js");
const CSS = read("dashboard/inbox-v5.css");

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra ? "  [" + extra + "]" : ""));
  if (!ok) fails++;
}

// The phone block of inbox-v5.css (max-width: 900px) that holds the agent panel's keyboard rules.
const phone = (() => {
  const i = CSS.indexOf("@media (max-width: 900px) {\n  .ib-v5 .ht-info.ag-on { width: 100%; }");
  return i < 0 ? "" : CSS.slice(i, CSS.indexOf("\n}\n", i));
})();
check("the agent panel has its phone block", phone.length > 0);

// ---- typing: only the name, the messages and the box stay ----
// The quick-question row (.ag-chips) is gone from the panel (2026-12-13), so there is nothing of it left to hide.
for (const sel of [".ag-ctx", ".ag-modes", ".ag-foot", ".ag-head small", ".ag-head .ag-swap"]) {
  check("typing with the keyboard up hides " + sel, phone.includes("body.kb-open .ag-pane.is-typing " + sel));
}
check("typing with the keyboard up hides the panel's tab row",
  phone.includes("body.kb-open .ht-info.ag-on:has(> .ag-pane.is-typing) > .ib-ih-tabs"));
check("the rules only apply while the keyboard is up (body.kb-open), never on a computer",
  !/^\s*\.ag-pane\.is-typing/m.test(CSS));

// ---- the box fits what is left of the screen, so the caret stays visible ----
check("every inbox reply box is capped to a share of the visible height while the keyboard is up",
  /body\.kb-open \.ib-v5 \.ib-cin textarea \{ max-height: max\(72px, calc\(var\(--vv-h, 100dvh\) \* 0\.28\)\); \}/.test(phone));
check("the cap is stronger than the compact sheet's 200px rule",
  // body.kb-open .ib-v5 .ib-cin textarea (0,3,2) beats .ib-v5 .ib-cin textarea (0,2,1) wherever it is loaded.
  /\.ib-v5 \.ib-cin textarea \{[^}]*max-height: 200px/.test(read("dashboard/inbox-compact.css")));

// ---- the flag ----
const wire = AG.slice(AG.indexOf("  function wire(box, c) {"), AG.indexOf("    // Issue 2049"));
check("the box's focus sets .is-typing on the pane",
  /ta\.addEventListener\("focus", function \(\) \{ clearTimeout\(box\._typingOff\); box\.classList\.add\("is-typing"\); \}\);/.test(wire));
check("the flag leaves a moment after the focus, so Send does not move under the finger",
  /ta\.addEventListener\("blur"[\s\S]{0,160}setTimeout\(function \(\) \{ box\.classList\.remove\("is-typing"\); \}, 300\)/.test(wire));

// ---- the list follows the newest message ----
check("the list remembers whether it was read to the end", /msgs\._atEnd = msgs\.scrollHeight - msgs\.scrollTop - msgs\.clientHeight < 80;/.test(wire));
check("when the list gets shorter it stays at the end, unless a reply card is being edited",
  /new ResizeObserver\(function \(\) \{[\s\S]{0,200}if \(!msgs\._atEnd \|\| \(a && a\.classList && a\.classList\.contains\("ag-edit"\) && msgs\.contains\(a\)\)\) return;\s*msgs\.scrollTop = msgs\.scrollHeight;/.test(wire));

if (fails) { console.log("\n" + fails + " FAIL"); process.exit(1); }
console.log("\nOK - test_agent_panel_phone_keyboard: all pass");
