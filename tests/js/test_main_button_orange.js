/* The app's main button (.s-btn) is the brand's solid orange, in both themes.

       node tests/js/test_main_button_orange.js

   It was violet while every other main button (the bell's Open, a task's Run) was orange, so "the one thing to do
   here" had two colours. The owner chose orange for all of them (2026-12-13). What this pins:

     - .s-btn takes its fill and its text from --accent-solid and --on-accent, not from a colour of its own;
     - that pair passes WCAG AA (4.5:1) in the dark theme and in the light theme, computed from the token values;
     - the violet solid tokens are gone, so no new button can quietly pick them up again. */
const fs = require("fs");
const path = require("path");
const CSS = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "style.css"), "utf8");
const ALL = ["style.css", "console.css", "inbox-v5.css", "inbox-compact.css"]
  .map((f) => fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", f), "utf8")).join("\n");

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

const rule = (CSS.match(/^\.s-btn \{([^}]*)\}/m) || [])[1] || "";
check("the .s-btn rule is found", rule.length > 0);
check("its fill is the solid brand orange", /background: var\(--accent-solid\);/.test(rule), rule.slice(0, 90));
check("its text is the token made for that fill", /(^|[; ])color: var\(--on-accent\);/.test(rule), rule.slice(0, 90));
check("the violet solid tokens are gone everywhere", !/--accent2-solid|--on-accent2/.test(ALL));

// The token values of the two themes, in file order: the dark defaults first, then the light theme.
const vals = (name) => { const out = []; CSS.replace(new RegExp("^\\s*" + name + ":\\s*(#[0-9a-fA-F]{6})\\b", "gm"), (m, v) => { out.push(v); return m; }); return out; };
const solid = vals("--accent-solid"), on = vals("--on-accent");
check("both themes define the fill and its text colour", solid.length === 2 && on.length === 2, JSON.stringify([solid, on]));
const lum = (hex) => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
const ratio = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
if (solid.length === 2 && on.length === 2) {
  ["dark", "light"].forEach((theme, i) => {
    const r = ratio(solid[i], on[i]);
    check(theme + " theme: text on the main button passes AA (" + r.toFixed(2) + ":1)", r >= 4.5, solid[i] + " / " + on[i]);
  });
}

console.log();
if (fails.length) {
  console.log("FAILED " + fails.length + ": " + fails.join(", "));
  process.exit(1);
}
console.log("OK - test_main_button_orange: all pass");
