/* A connection still in its first start (health kind "starting", often an npx download) keeps
   ok=false on the server, but the message says it is not an error yet. The dashboard must not
   paint it red or count it as needing a reconnect (PR #714 review).

       node tests/js/test_conn_health_starting_dot.js
*/
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
// 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
const consoleSrc = fs.readFileSync(path.join(ROOT, "dashboard/console-apps.js"), "utf8");
const accSrc = fs.readFileSync(path.join(ROOT, "dashboard/connect-accounts.js"), "utf8");
const plusSrc = fs.readFileSync(path.join(ROOT, "dashboard/composer-plus.js"), "utf8");
const css = fs.readFileSync(path.join(ROOT, "dashboard/console.css"), "utf8");
let fails = [];
function check(name, cond) { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); }

// Since the accounts became rows (2026-12-14) the dot of one account is decided in accState(), which the health
// refresh feeds: the same rule, read from the function that now owns it (connect-accounts.js, loaded with the page).
const start = accSrc.indexOf("  function accState(");
const body = start === -1 ? "" : accSrc.slice(start, accSrc.indexOf("\n  }\n", start));
check("accState exists in connect-accounts.js and refreshConnHealth still feeds the rows",
  start !== -1 && consoleSrc.includes("async function refreshConnHealth("));
check("a starting connection gets the amber dot (hunk) and never falls through to the red one",
  /kind === "starting"\) dot = "hunk"/.test(body) && /let dot = "herr";/.test(body)
  && body.indexOf('let dot = "herr"') < body.indexOf('kind === "starting"'));
check("a starting connection is not counted as needing a fix",
  /bad: fix \|\| dot === "herr"/.test(body) && /fix = .*rec\.kind === "auth"/.test(body));
check("the amber dot class exists in console.css, for chips and for rows",
  /\.cdot\.hunk\s*\{[^}]*warn/.test(css) && /\.acc-dot\.hunk\s*\{[^}]*warn/.test(css));
check("the + menu does not count a starting connection as needing a reconnect",
  /ok === false && h\[k\]\.kind !== "starting"/.test(plusSrc));
check("the + menu shows a starting connection with the neutral (amber) dot, not the red one",
  /h\.kind === "starting" \? "unknown"/.test(plusSrc));

if (fails.length) { console.log("\nFAIL - test_conn_health_starting_dot: " + fails.length); process.exit(1); }
console.log("\nOK - test_conn_health_starting_dot: all pass");
