/* Chatbot inbox, empty state: only the illustration on top is large and faded.

       node tests/js/test_inbox_empty_state_icons.js

   The rule that sizes the illustration was written as `.ht-empty svg`, a descendant selector, so it also caught every
   other icon inside the block: the (i) help icon next to the sentence and the plug icon inside the "Add channel" button
   were drawn at 34px and half transparent. On a phone the (i) then wrapped under the sentence and the button looked
   broken. The rule now targets the direct child only; this file keeps it that way and keeps the nested icons nested. */
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const CSS = read("dashboard/console.css");
const CV = read("dashboard/conversations.js");

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// Every rule whose selector list sizes an svg inside .ht-empty.
const rules = [];
CSS.replace(/([^{}]+)\{([^{}]*)\}/g, function (m, sel, body) {
  sel.replace(/\/\*[\s\S]*?\*\//g, "").split(",").forEach(function (s) {
    s = s.trim();
    if (/\.ht-empty\b/.test(s) && /svg$/.test(s)) rules.push({ sel: s, body: body });
  });
  return m;
});
const big = rules.filter((r) => /width:\s*34px/.test(r.body));
check("the 34px illustration rule exists", big.length === 1, JSON.stringify(rules.map((r) => r.sel)));
check("it targets the direct child only", big.length === 1 && /^\.ht-empty\s*>\s*svg$/.test(big[0].sel), big[0] && big[0].sel);
check("no descendant rule enlarges or fades every svg in the block",
  !rules.some((r) => /^\.ht-empty\s+svg$/.test(r.sel)), JSON.stringify(rules.map((r) => r.sel)));

// The nested icons this protects are still there, and the illustration is still the first child.
const at = CV.indexOf("box.innerHTML = '<div class=\"ht-empty\">' + ic(\"messages-square\")");
check("the empty inbox opens with the illustration as a direct child", at !== -1);
const blk = CV.slice(at, at + 1200);
check("the help icon sits inside the sentence", /'<b>'[^;]*infoBtn\(\)[^;]*'<\/b>'/.test(blk));
check("the Add channel button carries its own icon", /class="s-btn ht-mo-kenh"[^;]*ic\("plug"\)/.test(blk));
check("the sentence and its help icon share one centred line",
  /\.ht-empty b\s*\{[^}]*display:\s*inline-flex[^}]*align-items:\s*center/.test(CSS));

console.log();
if (fails.length) {
  console.log("FAILED " + fails.length + ": " + fails.join(", "));
  process.exit(1);
}
console.log("OK - test_inbox_empty_state_icons: all pass");
