const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const source = name => fs.readFileSync(path.join(__dirname, "../../dashboard", name + ".js"), "utf8");
const tick = () => new Promise(r => setImmediate(r));

function browser(saveData = false) {
  const files = [], timers = [], store = new Map();
  const groups = { congviec: ["/static/work.js?v=1"], teams: ["/static/team.js?v=1"],
    packs: ["/static/packs.js?v=1"], apps: ["/static/apps.js?v=1"],
    settings: ["/static/settings.js?v=1"], usage: ["/static/usage.js?v=1"] };
  const blocks = { "javis-lazy": groups, "javis-fresh": {version: "1", assets: {
    "core.js": "00000000", "usage.js": "00000000", "settings.js": "00000000"
  }} };
  const ctx = {
    localStorage: {getItem: k => store.get(k), setItem: (k,v) => store.set(k,v), removeItem: k => store.delete(k)},
    navigator: {connection: {saveData}}, TextEncoder, URL, Response, CustomEvent, AbortController,
    location: {origin: "http://local"}, setInterval() {}, setTimeout: (fn, ms) => timers.push([fn,ms]),
    document: {readyState: "complete", addEventListener() {},
      getElementById: id => blocks[id] && {textContent: JSON.stringify(blocks[id])},
      createElement: () => ({}), body: {appendChild: el => {files.push(el.src); el.onload();}}},
    addEventListener() {}, dispatchEvent() {}, fetch: async url => { files.push("read " + url); return new Response(""); }
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  return {ctx, files, timers, run: name => vm.runInContext(source(name), ctx)};
}

async function main() {
  const a = browser(true);
  a.run("nap-cham");
  for (const [fn] of a.timers.splice(0)) fn();
  for (const [fn] of a.timers.splice(0)) fn();
  await tick();
  assert.deepEqual(a.files, [], "data saver must skip speculative downloads");
  await a.ctx.JavisNapCham.cho("teams");
  assert.deepEqual(a.files, ["/static/team.js?v=1"]);

  const chat = browser(true);
  const loads = [];
  chat.ctx.JavisNapCham = {cho: key => loads.push(key)};
  chat.run("chat-card-loader");
  const render = raw => chat.ctx.JavisCard.replaceIn(raw, String, {});
  render("Normal chat with [x] inline");
  assert.deepEqual(loads, []);
  const checklist = "- [ ] Book ticket\n- [x] Pick date";
  assert.equal(render(checklist), checklist);
  assert.deepEqual(loads, ["visuals"], "plain Markdown checklists need controls even with data saver");

  const b = browser();
  b.run("freshness");
  b.run("nap-cham");
  b.timers.find(t => t[1] === 1200)[0]();
  await tick();
  assert.deepEqual(b.files, ["read /static/core.js?v=00000000"], "checking the shell must not download lazy assets");
  await b.ctx.JavisNapCham.cho("usage");
  await tick();
  assert.ok(b.files.includes("read /static/usage.js?v=00000000"), "check a lazy file when first used");
  b.ctx.JavisNapCham.remember(["settings"]);
  b.files.length = 0;
  b.run("nap-cham");
  b.timers.filter(t => t[1] === 600).at(-1)[0]();
  b.timers.at(-1)[0]();
  await tick();
  assert.equal(b.files[0], "/static/settings.js?v=1", "a previous visit changes idle load priority");

  const normal = browser();
  normal.run("nap-cham");
  for (let i = 0; i < 10 && normal.timers.length; i++) {
    normal.timers.shift()[0]();
    await tick();
  }
  assert.ok(normal.files.includes("/static/apps.js?v=1") && normal.files.includes("/static/packs.js?v=1"),
    "a first Apps visit should not pay for both groups on a fast connection");
  assert.ok(!normal.files.includes("/static/usage.js?v=1"));

  const member = browser();
  member.run("nap-cham");
  member.ctx.JavisNapCham.remember(["settings"]);
  member.ctx.JavisAccount = {member: () => true};
  for (let i = 0; i < 10 && member.timers.length; i++) {
    member.timers.shift()[0]();
    await tick();
  }
  assert.ok(!member.files.includes("/static/settings.js?v=1"), "a member should not prefetch the owner's pages");
  const c = browser();
  let count = 0, finish;
  c.ctx.fetch = async u => {
    count++;
    if (u === "/skills?brain=old" && !finish) return new Promise(resolve => {finish = resolve;});
    return new Response('{"value":1}');
  };
  c.run("fetch-gop");
  const cache = c.ctx.JavisFetchGop;
  for (let i=0; i<6; i++) {
    cache.pageStart("p" + i);
    await c.ctx.fetch("/skills?brain=" + i);
  }
  // Views such as Terminal do not need a data slot of their own.
  for (let i = 0; i < 5; i++) cache.pageStart("empty-" + i);
  cache.pageStart("p5");
  const before = count;
  await c.ctx.fetch("/skills?brain=5");
  assert.equal(count, before, "reuse a recent visit");
  await c.ctx.fetch("/skills?brain=0");
  assert.equal(count, before + 1, "evict the oldest page");
  const slow = c.ctx.fetch("/skills?brain=old");
  cache.forget();
  finish(new Response("{}"));
  await slow;
  assert.deepEqual(await (await c.ctx.fetch("/skills?brain=old")).json(), {value:1}, "ignore late reads after invalidation");

  const large = browser();
  let now = 10000, reads = 0;
  const limit = 1024 * 1024, updates = [];
  large.ctx.Date = { now: () => now };
  large.ctx.dispatchEvent = event => { if (event.type === "javis:page-data") updates.push(event.detail.page); };
  large.ctx.fetch = async () => new Response("x".repeat(limit + reads++));
  large.run("fetch-gop");
  const visit = () => large.ctx.JavisFetchGop.pageStart("skills");
  const get = async () => (await large.ctx.fetch("/skills?brain=b")).text();
  visit();
  assert.equal((await get()).length, limit);
  now += 3000;
  visit();
  assert.equal((await get()).length, limit, "serve the previous copy while checking for changes");
  for (let i = 0; !updates.length && i < 50; i++) await tick();
  assert.deepEqual(updates, ["skills"], "refresh a stale view even when the new reply exceeds the cache limit");
  await tick();
  assert.equal((await get()).length, limit + 2, "do not retain the oversized reply");
}
main().catch(e => { console.error(e); process.exitCode = 1; });
