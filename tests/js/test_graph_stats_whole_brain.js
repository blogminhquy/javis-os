// The graph's statistics line says the brain's real numbers when the picture holds only part of it (2026-12-22).
//
//   node tests/js/test_graph_stats_whole_brain.js
//
// Above the server's draw limit the graph answer carries the best-connected notes only, with `stats.all_notes`,
// `stats.all_links` and `stats.trimmed` beside the drawn `total_*`. The line used to print the drawn numbers alone, so
// a brain of 5,000 notes read "2000 Node", as if it had stopped growing there. This runs the real lines of app.js.
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const APP = fs.readFileSync(path.join(ROOT, "dashboard", "app.js"), "utf8");
let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra !== undefined ? "  [" + extra + "]" : ""));
  if (!cond) fails++;
}

// The real code: the state and the two writers of the line, the line that takes a graph answer, the live-update rule.
const a = APP.indexOf("let _graphStatsCuoi = null;");
const b = APP.indexOf("const graphSource = document.getElementById(\"graphSource\");");
const block = a !== -1 && b > a ? APP.slice(a, b) : "";
const take = (APP.match(/^\s*_graphRest = \{ n: [^\n]*\n\s*veGraphStats\(stats\.total_notes, stats\.total_links\);/m) || [""])[0];
const live = (APP.match(/^\s*if \(!m\.isNew && _graphRest\.n > 0\) _graphRest\.n--;/m) || [""])[0];
check("found the statistics block, the load lines and the live-update rule in app.js", !!block && !!take && !!live);

function page(lang) {
  const dict = require(path.join(ROOT, "dashboard", "i18n", lang + ".json"));
  const graphStats = { textContent: "" };
  const listeners = {};
  const window = {
    t: (key, vars) => String(dict[key] || key).replace(/\{(\w+)\}/g, (m0, k) => (vars && vars[k] != null ? String(vars[k]) : m0)),
    addEventListener: (name, fn) => { listeners[name] = fn; },
  };
  const api = new Function("window", "graphStats",
    block +
    "\nreturn {" +
    "  load: function (stats) {" + take + " }," +
    "  liveNote: function (m, s) {" + live + " veGraphStats(s.nodes, s.links); }," +
    "  rest: function () { return _graphRest; } };")(window, graphStats);
  return { api, graphStats, listeners, window, dict };
}

if (block && take && live) {
  // A brain under the limit: the line is what it always was.
  let p = page("vi");
  p.api.load({ total_notes: 1200, total_links: 3400, orphans: 10, hidden: 0, all_notes: 1200, all_links: 3400, trimmed: 0 });
  check("whole brain drawn: the usual line", p.graphStats.textContent === "1200 Node · 3400 Link", p.graphStats.textContent);

  // An answer from a server that does not send the new fields yet (a page newer than its server) still works.
  p = page("vi");
  p.api.load({ total_notes: 7, total_links: 3 });
  check("answer without the new fields: the usual line", p.graphStats.textContent === "7 Node · 3 Link", p.graphStats.textContent);

  // A brain above the limit: its real numbers, then how many notes are drawn.
  p = page("vi");
  p.api.load({ total_notes: 2000, total_links: 5088, all_notes: 10025, all_links: 29511, trimmed: 8025 });
  check("part of the brain drawn (vi): real numbers plus the drawn count",
    p.graphStats.textContent === "10025 Node · 29511 Link · đang vẽ 2000", p.graphStats.textContent);
  check("the line never shows the bare limit as the brain's size", !/^2000 Node/.test(p.graphStats.textContent));

  // A note created while the page is open: one more in the brain and one more drawn.
  p.api.liveNote({ isNew: true }, { nodes: 2001, links: 5089 });
  check("new note arrives live: both numbers grow by one",
    p.graphStats.textContent === "10026 Node · 29512 Link · đang vẽ 2001", p.graphStats.textContent);
  // A note that was in the brain but off the picture is edited and joins the picture: the brain did not grow.
  p.api.liveNote({ isNew: false }, { nodes: 2002, links: 5089 });
  check("an old note joins the picture: the brain's count stays, the drawn count grows",
    p.graphStats.textContent === "10026 Node · 29512 Link · đang vẽ 2002", p.graphStats.textContent);

  // The language file arriving later redraws the same numbers.
  p.graphStats.textContent = "";
  p.listeners["javis:i18n"]();
  check("language event redraws the remembered line",
    p.graphStats.textContent === "10026 Node · 29512 Link · đang vẽ 2002", p.graphStats.textContent);

  // Loading a small brain afterwards forgets the rest of the big one.
  p.api.load({ total_notes: 3, total_links: 2, all_notes: 3, all_links: 2, trimmed: 0 });
  check("switching to a small brain: nothing left over from the big one",
    p.graphStats.textContent === "3 Node · 2 Link" && p.api.rest().n === 0 && p.api.rest().l === 0, p.graphStats.textContent);

  const e = page("en");
  e.api.load({ total_notes: 2000, total_links: 5088, all_notes: 10025, all_links: 29511, trimmed: 8025 });
  check("part of the brain drawn (en)", e.graphStats.textContent === "10025 Nodes · 29511 Links · drawing 2000", e.graphStats.textContent);
}

for (const lang of ["vi", "en"]) {
  const d = require(path.join(ROOT, "dashboard", "i18n", lang + ".json"));
  const s = d["app.graph_stats_part"] || "";
  check(lang + ": the new line has all three numbers", ["{n}", "{l}", "{drawn}"].every(k => s.includes(k)), s);
}
check("no long dash in this test file", !fs.readFileSync(__filename, "utf8").includes(String.fromCharCode(0x2014)) &&
  !fs.readFileSync(__filename, "utf8").includes(String.fromCharCode(0x2013)));

console.log(fails ? fails + " FAILED" : "all ok");
process.exit(fails ? 1 : 0);
