/* The number next to Tasks on the rail (2026-12-13).

       node tests/js/test_rail_tasks_count.js

   Owner: a count next to Tasks, none next to Chatbot. Runs the real rail-unread.js against a fake server and the real
   store helpers, then checks the markup, the wording and the style. The server side (which jobs count) is in
   tests/python/test_rail_tasks_count.py. */
const fs = require("fs");
const path = require("path");

const R = (f) => fs.readFileSync(path.join(__dirname, "..", "..", f), "utf8");
const SRC = R("dashboard/console.js");
const HTML = R("dashboard/index.html");
const CSS = R("dashboard/console.css");
const VI = JSON.parse(R("dashboard/i18n/vi.json"));
const EN = JSON.parse(R("dashboard/i18n/en.json"));

const fails = [];
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails.push(name);
}

// ---- rail-unread.js against a fake server ----------------------------------------------------------------------
function boot(answers) {
  const store = { unread: {}, counts: {}, active: "home" };
  const urls = [];
  const timers = [];
  const win = {
    Alpine: { store: () => store },
    JavisSessions: { brain: () => "my brain" },
    addEventListener() {},
  };
  const doc = { visibilityState: "visible", addEventListener() {} };
  const fetch = (url) => {
    urls.push(url);
    const key = Object.keys(answers).find(k => url.indexOf(k) === 0);
    const body = key ? answers[key] : null;
    return Promise.resolve(body === null ? { ok: false } : { ok: true, json: () => Promise.resolve(body) });
  };
  new Function("window", "document", "fetch", "setTimeout", "clearTimeout", "setInterval", R("dashboard/rail-unread.js"))(
    win, doc, fetch, (fn) => { timers.push(fn); return timers.length; }, () => {}, () => 0);
  return { store, urls, answers, refresh: () => { win.JavisRailUnread.refresh(); return new Promise(r => setImmediate(() => setImmediate(r))); } };
}

(async () => {
  // 2026-12-13: the rail's marks travel in ONE request (GET /rail/summary), no longer three.
  const A = { "/rail/summary": { ok: true, chat: 0, workspace: 0, teams: 0, tasks: 3 } };
  const b = boot(A);
  await b.refresh();
  check("the count is asked for the open brain, in the rail's one request",
    b.urls.length === 1 && b.urls[0] === "/rail/summary?brain=my%20brain");
  check("three jobs waiting: Tasks shows 3", b.store.counts.tasks === 3);
  check("no other entry gets a number", Object.keys(b.store.counts).join() === "tasks");
  check("a number is not an unread dot", !b.store.unread.tasks);

  const same = b.store.counts;
  await b.refresh();
  check("an unchanged count does not redraw the rail", b.store.counts === same);

  A["/rail/summary"] = null;
  await b.refresh();
  check("a failed request keeps the last number", b.store.counts.tasks === 3);

  A["/rail/summary"] = { ok: true, chat: 0, workspace: 0, teams: 0 };
  await b.refresh();
  check("an answer without the count (the server could not count) keeps the last number", b.store.counts.tasks === 3);

  A["/rail/summary"] = { ok: true, chat: 0, workspace: 0, teams: 0, tasks: 0 };
  await b.refresh();
  check("nothing waiting: the number goes away", !b.store.counts.tasks);

  A["/rail/summary"] = { ok: true, chat: 0, workspace: 0, teams: 0, tasks: "abc" };
  await b.refresh();
  check("a broken answer counts as zero", !b.store.counts.tasks);

  // ---- the store helpers, real code ----------------------------------------------------------------------------
  const a = SRC.indexOf("counts: {},"), z = SRC.indexOf("get groups()", a);
  check("the store code is where this test expects it", a > 0 && z > a);
  const t = (k, v) => (EN[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m));
  const st = new Function("t", "return { unread: {}, i18nTick: 0, " + SRC.slice(a, z) + "};")(t);
  st.counts = { tasks: 3 };
  check("3 reads 3", st.countText("tasks") === "3");
  check("the label says what the number means", st.countLabel("tasks") === "3 jobs waiting for you");
  st.counts = { tasks: 120 };
  check("a big number is capped at 99+", st.countText("tasks") === "99+" && st.countLabel("tasks").indexOf("120") === 0);
  st.counts = {};
  check("no number, no text and no label", st.countText("tasks") === "" && st.countLabel("tasks") === "" && st.countLabel("conversations") === "");
  st.counts = { tasks: 2 };
  check("a folded group shows a dot when an entry inside has a number", st.groupUnread({ items: [{ id: "tasks" }] }) && !st.groupUnread({ items: [{ id: "teams" }] }));

  // ---- markup, wording, style ----------------------------------------------------------------------------------
  check("the entry draws the number with its label for screen readers",
    /class="rail-count" x-show="\$store\.nav\.counts\[it\.id\]" x-text="\$store\.nav\.countText\(it\.id\)" role="img"\s+:aria-label="\$store\.nav\.countLabel\(it\.id\)"/.test(HTML));
  const keys = (d) => Object.keys(d).filter(k => k.indexOf("nav.count.") === 0).join();
  check("only Tasks has a count wording, in both languages (none for Chatbot)", keys(VI) === "nav.count.tasks" && keys(EN) === "nav.count.tasks");
  check("the wording carries the number", VI["nav.count.tasks"].includes("{n}") && EN["nav.count.tasks"].includes("{n}"));
  const rule = (CSS.match(/\n\.rail-count \{([^}]*)\}/) || [])[1] || "";
  check("the number is a solid accent pill with readable text", /background: var\(--accent-solid\)/.test(rule) && /color: var\(--on-accent\)/.test(rule));
  check("the collapsed rail keeps the number on the icon", /\.rail\.collapsed \.rail-item \.rail-count \{ position: absolute;/.test(CSS));
  check("the Tasks page refreshes the number after it loads", /JavisRailUnread\.refresh\(\)/.test(R("dashboard/tasks.js")));

  if (fails.length) { console.log("\nFAILED: " + fails.length); process.exit(1); }
  console.log("\nALL PASS");
})();
