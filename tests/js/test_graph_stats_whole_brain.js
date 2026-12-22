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

// The real code of app.js: the state and the two writers of the line, the lines that take a graph answer, and the
// whole handler of the live channel (/ws/graph). The handler runs against the real JavisGraph of graph.js.
const a = APP.indexOf("let _graphStatsCuoi = null;");
const b = APP.indexOf("const graphSource = document.getElementById(\"graphSource\");");
const block = a !== -1 && b > a ? APP.slice(a, b) : "";
const take = (APP.match(/^\s*_graphRest = \{ n: [^;]*;\n\s*veGraphStats\(stats\.total_notes, stats\.total_links\);/m) || [""])[0];
const h0 = APP.indexOf("graphWs.onmessage = (e) => {");
const h1 = h0 === -1 ? -1 : APP.indexOf("\n  };", h0);
const handler = h0 !== -1 && h1 > h0 ? APP.slice(h0, h1 + 5) : "";
check("found the statistics block, the load lines and the live handler in app.js", !!block && !!take && !!handler);

// graph.js under node, with a stand-in for the force-graph library that only keeps the data it is given.
let clock = 1000;
const store = {};
global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } };
global.performance = { now: () => clock };
global.window = global;
global.document = { createElement: () => ({ getContext: () => null }) };
global.window.dispatchEvent = () => {};
global.window.addEventListener = () => {};
require(path.join(ROOT, "dashboard", "graph.js"));
const JavisGraph = global.window.JavisGraph;
function fakeLib() {
  const g = { data: { nodes: [], links: [] } };
  const api = new Proxy({}, {
    get(_t, name) {
      if (name === "graphData") return (d) => { if (d === undefined) return g.data; g.data = d; return api; };
      if (name === "zoom") return () => 1;
      if (name === "d3Force") return () => ({ strength() { return this; }, distance() { return this; } });
      if (name === "then") return undefined;
      return () => api;
    },
  });
  g.api = api;
  return g;
}

// One page: the real graph holding `answer`, the real line, the real live handler.
async function page(lang, answer) {
  const dict = require(path.join(ROOT, "dashboard", "i18n", lang + ".json"));
  const lib = fakeLib();
  global.window.ForceGraph = () => () => lib.api;
  global.fetch = async () => ({ ok: true, json: async () => JSON.parse(JSON.stringify(answer)) });
  const javisGraph = new JavisGraph({ clientWidth: 800, clientHeight: 600, style: {}, addEventListener() {} });
  const data = await javisGraph.load("source=brain");
  const graphStats = { textContent: "", classList: { add() {}, remove() {} } };
  const listeners = {};
  const win = {
    t: (key, vars) => String(dict[key] || key).replace(/\{(\w+)\}/g, (m0, k) => (vars && vars[k] != null ? String(vars[k]) : m0)),
    addEventListener: (name, fn) => { listeners[name] = fn; },
  };
  const api = new Function("window", "graphStats", "javisGraph", "setTimeout",
    block +
    "\nconst graphWs = {};\n" + handler +
    "\nreturn {" +
    "  load: function (stats) {" + take + " }," +
    "  live: function (msg) { graphWs.onmessage({ data: JSON.stringify(msg) }); }," +
    "  rest: function () { return _graphRest; } };")(win, graphStats, javisGraph, () => 0);
  api.load(data.stats || {});
  return { api, graphStats, listeners, lib, javisGraph };
}
function ring(n) {
  const nodes = [], edges = [];
  for (let i = 0; i < n; i++) { nodes.push({ id: "n" + i, label: "n" + i, links: 2, path: "brain/wiki/n" + i + ".md" }); edges.push({ source: "n" + i, target: "n" + ((i + 1) % n) }); }
  return { nodes, edges };
}
const add = (id, targets, isNew) => ({ type: "graph_add", node: { id, label: id, links: (targets || []).length, path: "brain/wiki/" + id + ".md" }, linkTargets: targets || [], isNew });

(async () => {
  if (!(block && take && handler)) return;
  // A brain under the limit: the line is what it always was.
  let g = ring(12);
  let p = await page("vi", { ...g, stats: { total_notes: 12, total_links: 12, orphans: 0, hidden: 0, all_notes: 12, all_links: 12, trimmed: 0, scan_capped: false } });
  check("whole brain drawn: the usual line", p.graphStats.textContent === "12 Node · 12 Link", p.graphStats.textContent);
  // An existing note that the graph does not hold yet is edited: with the whole brain drawn it joins, as before.
  p.api.live(add("old", ["n1"], false));
  check("whole brain drawn: an edited note the graph lacks still joins it", p.lib.data.nodes.length === 13 && p.lib.data.links.length === 13);
  p.api.live(add("fresh", ["n2"], true));
  check("whole brain drawn: a new note updates the line", p.graphStats.textContent === "14 Node · 14 Link", p.graphStats.textContent);

  // An answer from a server that does not send the new fields yet (a page newer than its server) still works.
  p = await page("vi", { ...g, stats: { total_notes: 12, total_links: 12 } });
  check("answer without the new fields: the usual line", p.graphStats.textContent === "12 Node · 12 Link", p.graphStats.textContent);

  // A brain above the limit: its real numbers, then how many notes are drawn.
  g = ring(20);
  const part = { total_notes: 20, total_links: 20, all_notes: 25, all_links: 21, trimmed: 5, scan_capped: false };
  p = await page("vi", { ...g, stats: part });
  check("part of the brain drawn (vi): real numbers plus the drawn count",
    p.graphStats.textContent === "25 Node · 21 Link · đang vẽ 20", p.graphStats.textContent);
  check("the line never shows the drawn count as the brain's size", !/^20 Node/.test(p.graphStats.textContent));

  // A note that is in the brain but off the picture is saved again (it links into the picture). It is already counted
  // with the rest: joining the picture would count it, and its link, twice.
  p.api.live(add("off-picture", ["n3"], false));
  check("an old note left off the picture does not join it on an edit",
    p.lib.data.nodes.length === 20 && p.lib.data.links.length === 20 && !p.lib.data.nodes.some((n) => n.id === "off-picture"));
  check("and the line stays right", p.graphStats.textContent === "25 Node · 21 Link · đang vẽ 20", p.graphStats.textContent);
  // A note on the picture is edited: still updated in place.
  p.api.live(add("n4", ["n9"], false));
  check("a note on the picture is still updated on an edit", p.lib.data.nodes.length === 20 && p.lib.data.links.length === 21);

  // A note created while the page is open: one more in the brain and one more drawn, after the edits above.
  p.api.live(add("born", ["n5"], true));
  check("a new note appears on a partial picture", p.lib.data.nodes.some((n) => n.id === "born") && p.lib.data.nodes.length === 21);
  check("new note: the brain and the picture each grow by one, nothing counted twice",
    p.graphStats.textContent === "26 Node · 23 Link · đang vẽ 21", p.graphStats.textContent);

  // The language file arriving later redraws the same numbers.
  p.graphStats.textContent = "";
  p.listeners["javis:i18n"]();
  check("language event redraws the remembered line", p.graphStats.textContent === "26 Node · 23 Link · đang vẽ 21", p.graphStats.textContent);

  // Loading a small brain afterwards forgets the rest of the big one, in the line and in the graph.
  g = ring(3);
  p.api.load({ total_notes: 3, total_links: 3, all_notes: 3, all_links: 3, trimmed: 0 });
  check("switching to a small brain: nothing left over from the big one",
    p.graphStats.textContent === "3 Node · 3 Link" && p.api.rest().n === 0 && p.api.rest().l === 0, p.graphStats.textContent);
  global.fetch = async () => ({ ok: true, json: async () => ({ ...g, stats: { total_notes: 3, total_links: 3, all_notes: 3, all_links: 3, trimmed: 0 } }) });
  await p.javisGraph.load("source=brain");
  p.api.live(add("old-again", ["n1"], false));
  check("the same graph object, now holding a whole brain, takes edited notes again", p.lib.data.nodes.length === 4);

  // The scan itself stopped at its guard: the brain holds at least that many, and the line says so like the picker.
  g = ring(20);
  p = await page("en", { ...g, stats: { total_notes: 20, total_links: 20, all_notes: 50000, all_links: 99, trimmed: 49980, scan_capped: true } });
  check("scan guard hit: a plus after the note count (en)", p.graphStats.textContent === "50000+ Nodes · 99 Links · drawing 20", p.graphStats.textContent);
  p = await page("en", { ...g, stats: part });
  check("part of the brain drawn (en)", p.graphStats.textContent === "25 Nodes · 21 Links · drawing 20", p.graphStats.textContent);
})().then(finish, (e) => { console.log("FAIL the test itself threw: " + (e && e.stack || e)); fails++; finish(); });

function finish() {
for (const lang of ["vi", "en"]) {
  const d = require(path.join(ROOT, "dashboard", "i18n", lang + ".json"));
  const s = d["app.graph_stats_part"] || "";
  check(lang + ": the new line has all three numbers", ["{n}", "{l}", "{drawn}"].every(k => s.includes(k)), s);
}
check("no long dash in this test file", !fs.readFileSync(__filename, "utf8").includes(String.fromCharCode(0x2014)) &&
  !fs.readFileSync(__filename, "utf8").includes(String.fromCharCode(0x2013)));

console.log(fails ? fails + " FAILED" : "all ok");
process.exit(fails ? 1 : 0);
}
