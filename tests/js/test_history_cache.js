/* The history column keeps one list per history and never draws an answer into the wrong one (2026-12-14).

       node tests/js/test_history_cache.js

   Before: one kept list for the whole app, so every switch between assistants on the Partners page showed
   "Loading…" until the server answered, and an answer that came back late (the owner had already clicked another
   assistant) was drawn into the column on screen: assistant A's chats under assistant B.

   The cache and loadList of dashboard/sessions-ui.js run for real here, with a network that answers when told to. */
const fs = require("fs");
const path = require("path");
const SRC = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "sessions-ui.js"), "utf8");

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra !== undefined ? "  " + JSON.stringify(extra) : ""));
  if (!ok) fails++;
}

function cut(from, to) {
  const a = SRC.indexOf(from), b = SRC.indexOf(to, a);
  if (a < 0 || b < 0) throw new Error("sessions-ui.js changed shape: " + from);
  return SRC.slice(a, b);
}
const cacheBlock = cut("  var cached = null;   // {brain, project, kenh, arch", "  /** Gắn cột lịch sử vào một khung.");
const loadBlock = cut("  var listRequest = 0;", "  // 2026-11-09: the engine badge on each chat row");

function harness() {
  const env = { brain: "brain", project: "", drawn: [], rows: 0, html: "", calls: [] };
  env.listEl = {
    querySelector: () => (env.rows ? {} : null),
    set innerHTML(v) { env.html = v; env.rows = 0; },
    get innerHTML() { return env.html; },
  };
  const fetch = (url) => new Promise((resolve, reject) => { env.calls.push({ url, resolve, reject }); });
  const api = new Function("env", "fetch", "window",
    "var kenhLoc = '', PAGE = 20, shown = 20, listEl = env.listEl;\n" +
    "function brain() { return env.brain; } function listProject() { return env.project; }\n" +
    "function chanQuery() { return kenhLoc ? '&channel=' + encodeURIComponent(kenhLoc) : ''; }\n" +
    "function esc(x) { return String(x); }\n" +
    "function renderList(items, more) { env.drawn.push(items.map(function (x) { return x.id; })); env.rows = items.length; env.html = 'rows'; }\n" +
    cacheBlock + loadBlock +
    "\nreturn { load: loadList, drop: dropLists, kept: kept, archCount: function () { return archCount; }," +
    " cached: function () { return cached; }," +
    " mount: function (k) { kenhLoc = k; drawnKey = ''; archView = false; env.rows = 0; env.html = ''; } };")(
    env, fetch, { t: (k) => k });
  // Answer the oldest waiting request for `channel` ("" = the Chat page) with chats named after `tag`.
  env.answer = async (channel, tag, n, archived) => {
    const want = channel ? "&channel=" + encodeURIComponent(channel) : null;
    const i = env.calls.findIndex((c) => (want ? c.url.includes(want) : !c.url.includes("&channel=")));
    if (i < 0) throw new Error("no request waiting for " + (channel || "chat page"));
    const c = env.calls.splice(i, 1)[0];
    const sessions = [];
    for (let k = 0; k < (n || 2); k++) sessions.push({ id: tag + k, unread: false });
    c.resolve({ json: async () => ({ sessions, archived_count: archived || 0 }) });
    await new Promise((r) => setImmediate(r));
  };
  return { env, api };
}
const last = (env) => env.drawn[env.drawn.length - 1];

(async () => {
  // ---- first visit, then coming back ----
  let { env, api } = harness();
  api.mount("agent:a");
  let p = api.load();
  check("first visit of an assistant: the loading line, nothing drawn yet", /pg-loading/.test(env.html) && !env.drawn.length);
  await env.answer("agent:a", "a", 2, 7); await p;
  check("its answer is drawn", String(last(env)) === "a0,a1" && api.archCount() === 7);

  api.mount("agent:b");
  p = api.load();
  check("another assistant, never opened: loading again", /pg-loading/.test(env.html));
  await env.answer("agent:b", "b", 2, 1); await p;
  check("its own chats are drawn", String(last(env)) === "b0,b1" && api.archCount() === 1);

  api.mount("agent:a");
  const before = env.drawn.length;
  p = api.load();
  check("back to the first assistant: its chats are on screen before the server answers",
    env.drawn.length === before + 1 && String(last(env)) === "a0,a1" && !/pg-loading/.test(env.html), env.drawn);
  check("with its own archived count", api.archCount() === 7);
  check("and the server is still asked", env.calls.length === 1 && env.calls[0].url.includes("agent%3Aa"));
  await env.answer("agent:a", "A", 3); await p;
  check("the fresh answer replaces the kept one", String(last(env)) === "A0,A1,A2");

  // ---- an answer that comes back after the owner moved on ----
  ({ env, api } = harness());
  api.mount("agent:a");
  const pa = api.load();
  api.mount("agent:b");                       // clicked another assistant before A answered
  const pb = api.load();
  await env.answer("agent:a", "a"); await pa;
  check("a late answer is NOT drawn into the other assistant's column", env.drawn.length === 0, env.drawn);
  check("the archived count of the column on screen is not overwritten", api.archCount() === 0);
  await env.answer("agent:b", "b"); await pb;
  check("the column shows its own chats", env.drawn.length === 1 && String(last(env)) === "b0,b1");
  api.mount("agent:a");
  api.load();
  check("the late answer was still kept for its own assistant", String(last(env)) === "a0,a1");

  // ---- two loads of the same history, answers out of order ----
  ({ env, api } = harness());
  api.mount("");
  const p1 = api.load(), p2 = api.load();
  const second = env.calls.pop(), first = env.calls.pop();
  second.resolve({ json: async () => ({ sessions: [{ id: "new" }], archived_count: 0 }) });
  await p2;
  first.resolve({ json: async () => ({ sessions: [{ id: "old" }], archived_count: 0 }) });
  await p1;
  check("the older answer never overwrites the newer one", String(last(env)) === "new" && env.drawn.length === 1, env.drawn);

  // ---- the filter changes while rows of the old filter are on screen ----
  ({ env, api } = harness());
  api.mount("");
  p = api.load(); await env.answer("", "all"); await p;
  env.project = "p1";
  p = api.load();
  check("a project never opened: the rows on screen stay until the answer (no flash of Loading)",
    env.rows === 2 && !/pg-loading/.test(env.html) && String(last(env)) === "all0,all1");
  await env.answer("", "p"); await p;
  env.project = "";
  p = api.load();
  check("back to all chats: the kept list paints at once over the project's rows", String(last(env)) === "all0,all1");
  await env.answer("", "all"); await p;

  // ---- a change to any chat forgets every kept list ----
  api.drop();
  check("after pin / move / rename / archive / delete nothing is kept", api.kept.size === 0 && api.cached() === null);

  // ---- bounded ----
  ({ env, api } = harness());
  for (let i = 0; i < 40; i++) {
    api.mount("agent:n" + i);
    p = api.load(); await env.answer("agent:n" + i, "n" + i + "-"); await p;
  }
  check("at most 24 histories are kept, the newest ones", api.kept.size === 24 &&
    [...api.kept.values()].every((c) => Number(c.kenh.slice(7)) >= 16), api.kept.size);

  // ---- a failed load ----
  ({ env, api } = harness());
  api.mount("agent:x");
  p = api.load();
  env.calls.pop().reject(new Error("offline"));
  await p;
  check("a failed first load says so", /sess\.load_err/.test(env.html));

  console.log(fails ? "\nFAIL - test_history_cache: " + fails : "\nOK - test_history_cache");
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
