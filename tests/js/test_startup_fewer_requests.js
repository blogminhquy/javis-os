/* Fewer requests when the app opens and while it stays open (2026-12-13).

       node tests/js/test_startup_fewer_requests.js

   Measured on a cold start: /settings and /connect/health each went out twice, 0.1 s apart, and every refresh of the
   rail made three requests. What this pins:

     - a read that carries its own timeout joins the same read when it left a moment ago (fetch-gop.js); its timeout
       ends its own wait only, and an old request is never joined;
     - the engine banner's read at start-up can be shared, its later polls still ask for the newest answer;
     - the rail refreshes with one request and keeps every mark when that request fails. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.join(__dirname, "../..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// ───────── fetch-gop.js: the real wrapper on a fake window ─────────
function gop(delayMs) {
  const net = [];
  const win = new EventTarget();
  Object.assign(win, {
    location: { origin: "https://j.example" },
    fetch: (url, init) => {
      net.push({ url, signal: !!(init && init.signal) });
      return new Promise((ok, fail) => {
        const t = setTimeout(() => ok(new Response(JSON.stringify({ n: net.length }), { status: 200, headers: { "Content-Type": "application/json" } })), delayMs);
        if (init && init.signal) init.signal.addEventListener("abort", () => { clearTimeout(t); fail(new DOMException("aborted", "AbortError")); });
      });
    },
  });
  const ctx = vm.createContext({ window: win, location: win.location, Response, CustomEvent, URL, Promise, Date, setTimeout, DOMException, document: {} });
  vm.runInContext(read("dashboard/fetch-gop.js"), ctx);
  return { win, net };
}

async function sharing() {
  // 1. The start-up case: a plain read, then the same read with a timeout while the first is on its way.
  let g = gop(40);
  const plain = g.win.fetch("/settings");
  await wait(5);
  const ac = new AbortController();
  const timed = g.win.fetch("/settings", { signal: ac.signal });
  const [a, b] = await Promise.all([plain.then((r) => r.json()), timed.then((r) => r.json())]);
  check("a read with a timeout joins the same read that just left: one request", g.net.length === 1, g.net);
  check("both callers get the answer, each its own copy", a.n === 1 && b.n === 1);

  // 2. The timeout ends that caller's wait only.
  g = gop(60);
  const first = g.win.fetch("/settings");
  await wait(5);
  const ac2 = new AbortController();
  const second = g.win.fetch("/settings", { signal: ac2.signal });
  ac2.abort();
  let err = null;
  try { await second; } catch (e) { err = e; }
  check("its own timeout still ends its wait, with fetch's abort error", !!err && err.name === "AbortError", err && err.name);
  check("...and never cancels the read the others wait for", (await (await first).json()).n === 1 && g.net.length === 1 && !g.net[0].signal);

  // 3. A signal that is already aborted never waits.
  g = gop(30);
  g.win.fetch("/settings").catch(() => {});
  const dead = new AbortController(); dead.abort();
  let err2 = null;
  try { await g.win.fetch("/settings", { signal: dead.signal }); } catch (e) { err2 = e; }
  check("an already aborted read fails at once", !!err2 && err2.name === "AbortError");

  // 4. Nothing on its way: the caller with a timeout keeps its own request, signal and all.
  g = gop(10);
  const ac3 = new AbortController();
  await (await g.win.fetch("/settings", { signal: ac3.signal })).json();
  check("with nothing on its way it asks on its own, with its signal", g.net.length === 1 && g.net[0].signal === true, g.net);

  // 5. A request that has been out for longer than the sharing window may be stuck: not joined.
  g = gop(1900);
  const slow = g.win.fetch("/settings");
  await wait(1650);
  const ac4 = new AbortController();
  const late = g.win.fetch("/settings", { signal: ac4.signal });
  await wait(20);
  check("an old request is not joined: the caller with a timeout asks again", g.net.length === 2 && g.net[1].signal === true, g.net);
  await Promise.all([slow, late]);

  // 6. A read that asks for the newest answer still goes alone.
  g = gop(20);
  const p1 = g.win.fetch("/connect/health");
  const p2 = g.win.fetch("/connect/health", { cache: "no-store" });
  await Promise.all([p1, p2]);
  check("no-store still gets its own request", g.net.length === 2);
  g = gop(20);
  await Promise.all([g.win.fetch("/connect/health"), g.win.fetch("/connect/health")]);
  check("two plain reads of the connection health share one request", g.net.length === 1);
}

// ───────── console.js: the engine banner ─────────
function banner() {
  const con = read("dashboard/console.js");
  const a = con.indexOf("async function refreshEngineBanner(shared)"), z = con.indexOf("function drawEngineBanner()", a);
  const fn = con.slice(a, z);
  check("the banner's read can be shared only when asked to",
    a > 0 && /fetch\("\/connect\/health", shared === true \? undefined : \{ cache: "no-store" \}\)/.test(fn));
  check("the start-up read is the shared one, the 90 s poll asks for the newest answer",
    /\n    refreshEngineBanner\(true\);\n    setInterval\(refreshEngineBanner, 90000\);/.test(con));
  check("no other caller passes an argument by accident", (con.match(/refreshEngineBanner\(/g) || []).length === 2);
}

// ───────── rail-unread.js: one request, marks kept on failure ─────────
async function rail() {
  const store = { unread: {}, active: "home" };
  const urls = [];
  let answer = { ok: true, chat: 2, workspace: 1, teams: 0 };
  const win = { Alpine: { store: () => store }, JavisSessions: { brain: () => "b" },
    JavisChatSide: { unreadSkipQuery: () => "&skip=s1" }, addEventListener() {} };
  const doc = { visibilityState: "visible", addEventListener() {} };
  const fetch = (url, init) => { urls.push([url, init && init.cache]);
    return Promise.resolve(answer === null ? { ok: false } : { ok: true, json: () => Promise.resolve(answer) }); };
  new Function("window", "document", "fetch", "setTimeout", "clearTimeout", "setInterval", read("dashboard/rail-unread.js"))(
    win, doc, fetch, () => 0, () => {}, () => 0);
  const refresh = () => { win.JavisRailUnread.refresh(); return new Promise((r) => setImmediate(() => setImmediate(r))); };

  await refresh();
  check("one request per refresh, with the brain and the chats on screen", urls.length === 1 && urls[0][0] === "/rail/summary?brain=b&skip=s1", urls);
  check("it always asks for the newest counts", urls[0][1] === "no-store");
  check("the dots come from that one answer",
    store.unread.chat === true && store.unread.workspace === true && store.unread.teams === false);

  answer = null;
  await refresh();
  check("a failed request keeps every mark", store.unread.chat === true && store.unread.workspace === true);

  answer = { ok: true, teams: 3 };   // the server could not count the chats
  await refresh();
  check("a part the server left out keeps its mark, the others update",
    store.unread.chat === true && store.unread.workspace === true && store.unread.teams === true);

  answer = { ok: true, chat: 0, workspace: 0, teams: 0 };
  await refresh();
  check("everything read: every mark goes away", !store.unread.chat && !store.unread.workspace && !store.unread.teams);

  // 2026-12-14 (owner): Tasks carries no mark, whatever an old server still sends.
  answer = { ok: true, chat: 0, workspace: 0, teams: 0, tasks: 7 };
  await refresh();
  check("a number for Tasks is ignored: no mark and no count on the rail", store.unread.tasks === undefined && store.counts === undefined);

  const same = store.unread;
  await refresh();
  check("an unchanged answer does not redraw the rail", store.unread === same);

  store.active = "chat";
  answer = { ok: true, chat: 1, workspace: 0, teams: 0 };
  await refresh();
  check("the page on screen gets no dot", !store.unread.chat);
}

(async () => {
  await sharing();
  banner();
  await rail();
  console.log(fails.length ? "\nFAILED (" + fails.length + ")" : "\nALL PASS");
  process.exit(fails.length ? 1 : 0);
})();
