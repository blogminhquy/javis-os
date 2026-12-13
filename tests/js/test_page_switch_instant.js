/* Changing page swaps the content at once: no View Transition on the document (2026-12-13).

       node tests/js/test_page_switch_instant.js

   Measured in a real browser on a simulated phone (CPU slowed 4 times, 16 page changes, twice): with
   document.startViewTransition around the swap the new page was settled after 490 ms, without it after 76 ms, with
   three times fewer long tasks. The transition snapshots the whole document, so every element of the app is restyled
   twice and the new page is held back meanwhile; a shorter fade (0.1 s) measured the same 505 ms, because the cost is
   the snapshot and not the fade. navigateTo is a closure inside console.js with no seam to run it alone, so this reads
   the source; the browser numbers are in the pull request. */
const fs = require("fs");
const path = require("path");
const DASH = path.join(__dirname, "..", "..", "dashboard");

const fails = [];
const check = (name, cond) => { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); };

const con = fs.readFileSync(path.join(DASH, "console.js"), "utf8");
const nav = (con.match(/\n  function navigateTo\(id\) \{[\s\S]*?\n  \}\n/) || [""])[0];
check("found navigateTo", nav.length > 500);
check("CANARY: navigateTo runs the swap directly", /\n    swap\(\);\n  \}\n$/.test(nav));
check("navigateTo starts no view transition", !/startViewTransition/.test(nav));
check("the swap is still one function, with the old page cleaned up first",
  /const swap = \(\) => \{\n\s*const leave = _pageLeave; _pageLeave = null;/.test(nav));

// Nothing else in the dashboard may wrap a page change in a transition either, and no stylesheet may time one.
const own = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
  if (e.isDirectory()) return e.name === "vendor" ? [] : own(path.join(dir, e.name));
  return /\.(js|css|html)$/.test(e.name) && !/\.min\./.test(e.name) ? [path.join(dir, e.name)] : [];
});
const files = own(DASH);
check("the dashboard sources were found", files.length > 100);
const starters = files.filter((f) => /\.startViewTransition\s*\(/.test(fs.readFileSync(f, "utf8")));
check("CANARY: no dashboard file starts a view transition (" + (starters.map((f) => path.basename(f)).join(", ") || "none") + ")",
  starters.length === 0);
const styled = files.filter((f) => /::view-transition|view-transition-name/.test(fs.readFileSync(f, "utf8")));
check("no stylesheet styles a view transition (" + (styled.map((f) => path.basename(f)).join(", ") || "none") + ")",
  styled.length === 0);

if (fails.length) { console.log("\n" + fails.length + " FAILED: " + fails.join("; ")); process.exit(1); }
console.log("\nall ok");
