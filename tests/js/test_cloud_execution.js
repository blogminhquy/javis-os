const assert = require("node:assert/strict");
const { target, select } = require("../../dashboard/cloud-execution.js");
for (const provider of ["openai-oauth", "anthropic-cli", "gemini", "grok-cli", "openai", "anthropic", "openrouter", "ollama"]) {
  const cloud = ["openai-oauth", "anthropic-cli"].includes(provider);
  assert.equal(target(null, cloud), "");
  const a = select(null, "org/a", "main");
  assert.equal(target(a, cloud), cloud ? "cloud" : "local");
  const b = { ...a, base_ref: "develop", target_preference: "local" };
  assert.equal(target(select(b, "org/a"), cloud), "local");
  assert.equal(select(b, "org/a").base_ref, "develop");
  assert.equal(select(b, "org/b").target_preference, "auto");
  assert.equal(target(select(b, ""), cloud), "");
}
const fresh = select(null, "org/app", "main", "local");
assert.equal(target(fresh, true), "local");
const chosen = {...fresh, target_preference:"cloud"};
assert.equal(target(select(chosen, "org/app", "main", "local"), true), "cloud");
assert.equal(target(select(chosen, "org/other", "main", "local"), true), "local");
console.log("8 connection variants, no repo, replacement and preference OK");

// A late history response from turn A must not replace the live status during B.
(async () => {
  const vm = require("node:vm");
  const fs = require("node:fs");
  const note = { replaceChildren(){}, append(...parts) { this.textContent += parts.map(p => p.textContent ?? p).join(""); } };
  const elements = {executionNote: note};
  const page = {
    JavisSessions: {current: () => "s", brain: () => "brain"}, addEventListener() {}, t: key => key,
  };
  const state = {binding:{full_name:"org/app",locked_at:1,effective_target:"cloud"},
    run:{run_id:"A",status:"completed",ci:"red",head_sha:"a".repeat(40),branch:"work",last_seq:2},events:[]};
  const response = {ok:true,json:async () => state};
  const sandbox = { window:page, URLSearchParams, AbortSignal, fetch:async () => response,
    document:{readyState:"loading",addEventListener(){},createElement:() => ({}),getElementById:id => elements[id]} };
  vm.runInNewContext(fs.readFileSync(require.resolve("../../dashboard/cloud-execution.js"),"utf8"),sandbox);
  const ui = page.JavisExecution;
  await ui.reconnect();
  assert.equal(note.textContent, "");  // The checks of the branch are in the dialog.
  let finish;
  sandbox.fetch = () => new Promise(resolve => { finish = resolve; });
  const delayed = ui.reconnect();
  ui.event({session_id:"s",event:{sid:"s",run_id:"B",seq:1,type:"status",payload:{status:"submitted",queued:true}}});
  assert.equal(note.textContent, "execution.queued");
  finish(response);
  await delayed;
  assert.equal(note.textContent, "execution.queued");
  ui.event({session_id:"s",event:{sid:"s",run_id:"B",seq:2,type:"status",payload:{status:"completed"}}});
  ui.event({session_id:"s",event:{sid:"s",run_id:"B",seq:1,type:"status",payload:{status:"submitted",queued:true}}});
  ui.event({session_id:"s",event:{sid:"s",run_id:"A",seq:3,type:"status",payload:{status:"failed"}}});
  assert.equal(note.textContent, "");  // The answer is in the chat, so a finished turn needs no line of its own.

  // A message while a turn runs goes to the server at once, one after the other, and is asked for again when no reply came.
  const posts = [], replies = [], busy = {running: true};
  let slow = null;
  page.JavisUpload = {fit: async atts => { await slow; return atts.map(a => "small-" + a.name); }};
  sandbox.setTimeout = fn => { fn(); return 0; };
  sandbox.fetch = async (url, opts = {}) => {
    if (opts.method !== "POST") return response;
    posts.push([url, JSON.parse(opts.body)]);
    const reply = replies.shift() || {ok:true, mode:"live", steer_id:0, can_now:false};
    if (reply === "offline") throw TypeError("Failed to fetch");
    return {ok:reply.ok, json:async () => reply};
  };
  state.run = {run_id:"C", status:"running", last_seq:1};
  Object.assign(state.binding, {provider:"anthropic-cli"});
  await ui.reconnect();
  let go;
  slow = new Promise(resolve => { go = resolve; });
  const first = ui.more("", "look", busy)("look", [{name:"a.png"}], "c1"), second = ui.more("", "and this", busy)("and this", [], "c2");
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(posts.length, 0);
  go();
  assert.equal((await first).mode, "live");
  await second;
  assert.deepEqual(posts, [["/github/session/s/execution/more", {brain:"brain", message:"look", client_id:"c1", uploads:["small-a.png"]}],
    ["/github/session/s/execution/more", {brain:"brain", message:"and this", client_id:"c2", uploads:[]}]]);
  posts.length = 0;
  replies.push("offline", {ok:true, mode:"after", steer_id:4, can_now:true});
  assert.equal((await ui.more("", "x", busy)("x", [], "c3")).steer_id, 4);
  assert.deepEqual(posts.map(p => p[1].client_id), ["c3", "c3"]);
  // Nobody knows whether the last try got there, so it is never given back to be typed, and sent, a second time.
  replies.push("offline", "offline", "offline", "offline");
  const timers = [], soon = sandbox.setTimeout;
  sandbox.setTimeout = fn => timers.push(fn);
  const lost = ui.more("", "x", busy)("x", [], "c4");
  for (let n = 1; n < 5; n++) {
    while (timers.length < n) await new Promise(setImmediate);
    assert.equal(note.textContent, n < 3 ? "" : "execution.offline");
    timers[n - 1]();
  }
  assert.equal((await lost).mode, "live");
  sandbox.setTimeout = soon;
  assert.deepEqual([note.textContent, new Set(posts.map(p => p[1].client_id)).size], ["", 2]);
  posts.length = 0;
  replies.push({ok:false, code:"tooMany"});
  await assert.rejects(ui.more("", "x", busy)("x", [], "c5"), /tooMany/);
  assert.equal(posts.length, 1);  // An answer is an answer.
  // Refused while it is still in the box, and the next one takes the line away.
  assert.equal(ui.more("", "set password=hunter22", busy), false);
  assert.equal(note.textContent, "execution.sensitive");
  assert.equal(ui.more("command", "/plan", busy), false);
  assert.equal(note.textContent, "execution.command");
  assert.ok(ui.more("", "x", busy));
  assert.equal(ui.more("", "x"), null);  // Nothing runs: an ordinary message.
  assert.equal(ui.more("", "x", {running: false}), null);
  assert.equal(note.textContent, "");
  assert.equal(posts.length, 1);

  // A message still on its way when the page goes away is sent again after a reload, with the same ID.
  const saved = new Map(), box = {value: "", dispatchEvent() {}}, opened = [];
  Object.assign(sandbox, {Event: class {}, sessionStorage: {getItem: k => saved.get(k) ?? null,
    setItem: (k, v) => saved.set(k, v), removeItem: k => saved.delete(k)}});
  elements.chatInput = box;
  page.JavisSessions.open = id => opened.push(id);
  const answer = sandbox.fetch, tick = async () => { for (let n = 0; n < 9; n++) await new Promise(setImmediate); };
  sandbox.fetch = (url, opts = {}) => opts.method === "POST" ? new Promise(() => {}) : answer(url, opts);
  ui.more("", "slow", busy)("slow", [{name:"b.png"}], "c6");
  ui.more("", "behind it", busy)("behind it", [], "c7");
  await tick();
  sandbox.fetch = answer;
  posts.length = 0;
  await ui.reconnect();
  await tick();
  assert.equal(posts.length, 0);  // Not a reload: this page is still waiting for the reply.
  const reload = async () => {
    vm.runInNewContext(fs.readFileSync(require.resolve("../../dashboard/cloud-execution.js"),"utf8"),sandbox);
    await page.JavisExecution.reconnect();
    await tick();
  };
  replies.push({ok:true, mode:"live"}, {ok:false, code:"tooMany"});
  await reload();
  assert.deepEqual(posts.map(p => [p[1].message, p[1].client_id, p[1].uploads]), [["slow", "c6", ["b.png"]], ["behind it", "c7", []]]);
  assert.deepEqual([box.value, note.textContent, opened], ["behind it", "execution.tooMany", ["s"]]);
  // Refused while another chat is open: it waits for its own.
  box.value = "";
  saved.set("javis.execution.outbox.s", JSON.stringify([{brain:"brain", message:"refused", client_id:"c8",
    files:[{name:"a.png", path:"/up/a.png"}]}]));
  const chips = [];
  page.JavisAttach = {addBrainFile: f => chips.push(f.path)};
  replies.push({ok:false, code:"size"});
  let current = "s";
  page.JavisSessions.current = () => current;
  const post = sandbox.fetch;
  sandbox.fetch = async (url, opts = {}) => { if (opts.method === "POST") current = "other"; return post(url, opts); };
  await reload();
  assert.equal(box.value, "");
  current = "s";
  sandbox.fetch = post;
  await page.JavisExecution.reconnect();
  await tick();
  assert.deepEqual([box.value, note.textContent, chips], ["refused", "execution.size", ["/up/a.png"]]);
  assert.equal(saved.size, 0);
  // What the version before kept in the tab goes back into the box, once.
  saved.set("javis.execution.waiting.s", "from before");
  box.value = "typed";
  await reload();
  await reload();
  assert.equal(box.value, "from before\ntyped");
  page.JavisExecution = ui;

  // Messages with a turn of their own go below the answer, on the page and in its copy for a reload.
  const added = [], convo = [["user", "one"], ["user", "two"], ["user", "two"], ["javis", "A1"]]
    .map(([role, text], n) => ({role, text, n}));
  const at = (text, isConnected = true) => ({isConnected, parentNode: {dataset: {text}}});
  const turn = {session_id:"s", ids:[7], client_ids:["c"]};
  sandbox.document.querySelector = () => null;
  const down = (frame, notes) => ui.below(frame, notes, el => added.push(el.dataset.text), convo, () => {});
  down({...turn, session_id:"other"}, {c: at("two")});
  down({session_id:"s", ids:[7]}, {s7: at("two")});  // A chat on this machine has an order of its own.
  down(turn, {c: at("two", false)});
  assert.deepEqual(added, []);
  down(turn, {c: at("two", false), s7: at("two")});  // Drawn again meanwhile, so it is known by its other name.
  assert.deepEqual([added, convo.map(e => e.n)], [["two"], [0, 1, 3, 2]]);
  sandbox.fetch = async () => response;

  // The page learns with the first reply that this turn can be stopped, and redraws the Stop button by itself.
  let redrawn = 0;
  page.JavisSyncActiveUI = () => { redrawn++; };
  assert.ok(ui.unstoppable());
  state.stop = true;
  state.run = {run_id:"G", status:"running", last_seq:1};
  await ui.reconnect();
  assert.ok(!ui.unstoppable() && redrawn === 1);

  // The line is quiet as long as all goes well, and speaks when something is wrong. Also after the page read the turn again.
  const says = async (payload, key) => {
    ui.event({session_id:"s",event:{sid:"s",run_id:"G",seq:++state.run.last_seq,type:"status",payload}});
    assert.equal(note.textContent, key && "execution." + key);
    await ui.reconnect();
    assert.equal(note.textContent, key && "execution." + key);
  };
  for (const status of ["preparing", "submitted", "running"]) {
    state.run.status = status;
    await says({status}, "");
  }
  state.run.status = "needs_input";
  await ui.reconnect();
  assert.equal(note.textContent, "execution.claude_needs_input");  // The same states name Claude in a Claude chat.
  state.run.status = "running";
  Object.assign(state.binding, {provider:"openai-oauth"});
  await says({status:"running", recovering:true}, "recovering");
  await says({status:"running"}, "");
  assert.equal(ui.stopping(), false);
  // Stop: the chat says it itself. A message sent before the turn has really ended goes to the server too, which waits.
  ui.stopped();
  assert.equal(note.textContent, "");
  assert.ok(ui.stopping());
  assert.ok(ui.more("", "after the stop"));
  state.run = {run_id:"G", status:"canceled", last_seq:state.run.last_seq + 1};
  await ui.done("s");
  assert.equal(note.textContent, "");
  assert.equal(ui.stopping(), false);

  // Stop on a dead connection: the server never heard of it, so the turn is shown as running and can be stopped again.
  state.run = {run_id:"Q", status:"running", last_seq:1};
  await ui.reconnect();
  ui.stopped();
  assert.ok(ui.stopping());
  await ui.reconnect();
  assert.ok(!ui.stopping());
  state.stopping = true;
  await ui.reconnect();
  assert.ok(ui.stopping());
  state.stopping = false;

  // The line about a lost connection goes away with the connection back.
  sandbox.fetch = async () => { throw TypeError("Failed to fetch"); };
  await ui.reconnect();
  assert.equal(note.textContent, "execution.network");
  sandbox.fetch = async () => response;
  await ui.reconnect();
  assert.equal(note.textContent, "");

  // A turn on this machine takes more text while it works, as in every other chat.
  Object.assign(state.binding, {effective_target:"local"});
  state.run = {run_id:"L", status:"running", last_seq:1};
  await ui.reconnect();
  assert.equal(ui.more("", "more", busy), null);
  assert.equal(ui.beforeSend("", true, "more"), null);
  assert.equal(note.textContent, "");
  Object.assign(state.binding, {effective_target:"cloud"});

  // Stop before the message was confirmed: nothing else would free the chat again.
  state.run = {run_id:"R", status:"completed", last_seq:1};
  await ui.reconnect();
  const unsent = ui.beforeSend("", false, "hi");
  await ui.claim("s", unsent);
  assert.equal(ui.more("", "hi", busy), null);  // The first one is still on its way.
  assert.equal(ui.beforeSend("", false, "hi"), false);
  assert.equal(note.textContent, "execution.sending");
  ui.stopped();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(note.textContent, "");
  assert.ok(ui.beforeSend("", false, "hi"));
  await ui.release("s");

  // A page that comes back gets the steps it missed, once.
  const steps = [];
  page.JavisCloudSteps = (id, events) => steps.push(...events.map(e => [id, e.type, e.detail || ""]));
  state.run = {run_id:"H", status:"running", last_seq:3};
  state.events = [{sid:"s",run_id:"H",seq:1,type:"status",payload:{status:"running"}},
    {sid:"s",run_id:"H",seq:2,type:"tool_call",payload:{tool:"command_execution",detail:"npm test"}}];
  await ui.reconnect();
  await ui.reconnect();
  assert.deepEqual(steps.filter(s => s[1] === "tool_call"), [["s", "tool_call", "npm test"]]);
  state.events = [];
  state.run = {run_id:"G2", status:"running", last_seq:1};
  await ui.reconnect();

  // The reason of a failed turn is still there after the turn is read again.
  ui.event({session_id:"s",event:{sid:"s",run_id:"G2",seq:2,type:"status",payload:{status:"failed",error:"failed",detail:"why"}}});
  state.run = {run_id:"G2", status:"failed", error:"failed", last_seq:2};
  await ui.reconnect();
  assert.equal(note.textContent, "execution.failed why");

  // A rejected first PUT must never turn a restored Cloud draft into a Local chat.
  page.JavisSessions.current = () => "new";
  page.JavisModelBar = {selection: () => ({provider:"openai-oauth", model:"test"})};
  const info = {picker:true, account_ref:"main", providers:["openai-oauth"], modes:{"openai-oauth":"chat"}, local:true};
  const request = {...chosen, effective_target:"cloud"};
  let inherited = {};
  sandbox.fetch = async (url, opts) => {
    if (opts.method === "PUT") return {ok:false,json:async () => ({code:"ref_changed"})};
    return {ok:true, json:async () => url.startsWith("/github/session/")
      ? {binding:inherited,run:{},events:[]} : {...info}};
  };
  await assert.rejects(ui.claim("new", request), /ref_changed/);
  await ui.release("new", "ref_changed");
  assert.ok(ui.remote());
  inherited = {...fresh, revision:0};
  await ui.reconnect();
  assert.ok(ui.remote());
  assert.equal(ui.pick().full_name, "org/app");
  // Codex needs no setup step: the same draft can be sent again at once, still to Cloud.
  assert.equal(ui.beforeSend(false,false,"draft").effective_target, "cloud");
})().then(places).catch(error => { console.error(error); process.exitCode = 1; });

// A new chat, from the choice of a place to the first message, for each way a model can run in Cloud.
async function places() {
  const vm = require("node:vm");
  const fs = require("node:fs");
  const source = fs.readFileSync(require.resolve("../../dashboard/cloud-execution.js"), "utf8");
  const vi = require("../../dashboard/i18n/vi.json");
  const store = initial => { const m = new Map(Object.entries(initial)); return {
    getItem: k => m.get(k) ?? null, setItem: (k, v) => m.set(k, v), removeItem: k => m.delete(k)}; };
  async function open(provider, local, cap = {}) {
    const opened = [], copied = [], clicks = [], server = {ok: true, run: {}, binding: {}, events: []};
    let id = "";
    const element = tag => ({ tag, children: [], dataset: {}, style: {}, textContent: "", lastChild: {},
      setAttribute(){}, addEventListener(){}, insertAdjacentHTML(){}, remove(){}, dispatchEvent(){}, close(){ this.open = false; },
      showModal(){ this.open = true; }, classList: {toggle(){}}, querySelector: () => null,
      click(){ if (tag === "a") opened.push(this.href); },
      prepend(){}, replaceChildren(...parts){ this.children = parts; this.textContent = ""; },
      append(...parts){ this.children.push(...parts); this.textContent += parts.map(p => p.textContent ?? p).join(""); } });
    const elements = {};
    const page = { JavisSessions: {current: () => id, brain: () => "brain"}, addEventListener(){}, t: key => vi[key] ?? key,
      JavisActs: {copy: async text => { copied.push(text); return true; }},
      JavisModelBar: {selection: () => ({provider, model: "m"})} };
    const info = { ok: true, picker: true, account_ref: "main", providers: ["openai-oauth", "anthropic-cli"], local: true,
      modes: {"openai-oauth": "chat", "anthropic-cli": "chat"}, reason: "", ...cap };
    const sandbox = { window: page, URLSearchParams, JSON, Event: class {}, localStorage: local, sessionStorage: store({}),
      navigator: {clipboard: {writeText: async text => { copied.push(text); }}},
      setTimeout: () => 0,
      fetch: async url => ({ok: true, json: async () => url.startsWith("/github/session/") ? server : {...info}}),
      document: {readyState: "complete", addEventListener: (type, heard) => type === "click" && clicks.push(heard), createElement: element, body: element("body"),
        getElementById: id => elements[id] ??= element(id)} };
    const under = sandbox.document.getElementById("cpUnder");
    under.prepend = child => under.children.unshift(child);
    vm.runInNewContext(source, sandbox);
    assert.equal(under.children.some(child => child.id === "executionProject"), false,
      "The plus menu is the only project picker before a repository is attached");
    await new Promise(resolve => setImmediate(resolve));
    const tick = async () => { for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve)); };
    const dialog = () => elements.executionDialog;
    const all = n => [n, ...(n?.children || []).flatMap(c => typeof c === "string" ? [] : all(c))];
    const find = label => all(dialog()).find(n => n?.onclick && n.children.some(c => c.textContent === vi["execution." + label]));
    const press = async label => { await find(label).onclick(); await tick(); };
    return {sandbox, tick, ui: page.JavisExecution, note: elements.executionNote, opened, copied, dialog, all, find, press, info,
      server, sid: value => { id = value; },
      // Whether a tap on this button of the model bar still reaches the bar.
      tap: button => { let through = true; clicks.forEach(heard => heard({target: {closest: list => list.split(",").includes(button)},
        preventDefault(){}, stopImmediatePropagation(){ through = false; }})); return through; }};
  }
  const PLACES = "javis.execution.place";
  const text = key => vi["execution." + key];

  // With nothing picked before, the chat runs on this machine and says so without a warning line.
  let page = await open("openai-oauth", store({}));
  await page.ui.choose("org/app", "main");
  assert.equal(page.ui.remote(), false);
  assert.equal(page.note.textContent, "");
  assert.equal(page.ui.beforeSend(false, false, "hi").effective_target, "local");

  // A Local tap while the Cloud PUT is still awaiting its response must win.
  page = await open("openai-oauth", store({}));
  const writes = [];
  let releaseCloud;
  page.sandbox.window.JavisSessions.current = () => "saved";
  page.sandbox.fetch = async (url, opts) => {
    if (opts.method !== "PUT") return {ok: true, json: async () => url.startsWith("/github/session/")
      ? {binding: {...fresh, revision: 1}, run: {}} : page.info};
    const data = JSON.parse(opts.body);
    writes.push([data.effective_target, data.revision]);
    if (writes.length === 1) await new Promise(resolve => { releaseCloud = resolve; });
    return {ok: true, json: async () => ({binding: {...data, revision: data.revision + 1}})};
  };
  await page.ui.reconnect();
  page.ui.dialog();
  const places = () => page.all(page.dialog()).filter(n => n?.className === "ex-place");
  places()[1].onclick();
  await page.tick();
  places()[0].onclick();
  releaseCloud();
  await page.tick();
  assert.deepEqual(writes, [["cloud", 1], ["local", 2]]);
  assert.equal(page.ui.beforeSend("", false, "hello").effective_target, "local");

  // A fresh partner chat inherits the repo, shares the picker and explains what travels with the first turn.
  page = await open("openai-oauth", store({[PLACES]: '{"openai-oauth":"cloud"}'}));
  page.sid("partner");
  Object.assign(page.server, {partner: true, binding: {...fresh, revision: 0}});
  await page.ui.reconnect();
  assert.equal(page.note.hidden, true);
  assert.equal(page.note.textContent, "");
  page.ui.dialog();
  assert.ok(page.all(page.dialog()).some(n => n?.textContent === text("partnerSharing")));
  assert.equal(page.ui.beforeSend("voice", false, "review"), false);
  assert.equal(page.note.hidden, false);
  assert.equal(page.note.textContent, text("voice"));
  assert.equal(page.all(page.dialog()).filter(n => n?.className === "ex-place").length, 2);
  assert.equal(page.ui.beforeSend("", false, "review").effective_target, "cloud");
  page.sid("ordinary");
  page.server.partner = false;
  await page.ui.reconnect();
  assert.equal(page.note.hidden, true);

  // Cloud picked once stays picked for that kind of model, and Codex sends at once.
  page = await open("openai-oauth", store({[PLACES]: '{"openai-oauth":"cloud"}'}));
  await page.ui.choose("org/app", "main");
  assert.equal(page.ui.remote(), true);
  assert.equal(page.note.textContent, "");
  assert.equal(page.ui.beforeSend(false, false, "hi").effective_target, "cloud");
  assert.equal(page.opened.length, 0);
  page = await open("anthropic-cli", store({[PLACES]: '{"openai-oauth":"cloud"}'}));
  await page.ui.choose("org/app", "main");
  assert.equal(page.ui.remote(), false);

  // What is missing is named, and the message stays in the box.
  page = await open("openai-oauth", store({[PLACES]: '{"openai-oauth":"cloud"}'}), {reason: "login"});
  await page.ui.choose("org/app", "main");
  assert.ok(page.note.textContent.startsWith(text("login")));
  assert.ok(page.note.children.some(b => b.textContent === text("openModels")));
  assert.equal(page.ui.beforeSend(false, false, "hi"), false);

  // Claude sends at once too, with nothing to set up for the project: any branch, any length, uploads included.
  const claude = {[PLACES]: '{"anthropic-cli":"cloud"}'};
  page = await open("anthropic-cli", store(claude));
  await page.ui.choose("org/app", "dev");
  assert.equal(page.note.textContent, "");
  const sent = page.ui.beforeSend("", false, "x".repeat(9000));
  assert.deepEqual([sent.effective_target, sent.base_ref], ["cloud", "dev"]);
  assert.equal(page.opened.length + page.copied.length, 0);

  // A tap on Cloud is all it takes: the dialog closes by itself. Reopened, it asks for nothing more.
  page = await open("anthropic-cli", store({}));
  await page.ui.choose("org/app", "main");
  assert.equal(page.ui.remote(), false);
  page.ui.dialog();
  page.all(page.dialog()).filter(n => n?.className === "ex-place")[1].onclick();
  await page.tick();
  assert.ok(page.ui.remote());
  assert.equal(page.dialog().open, false);
  page.ui.dialog();
  assert.deepEqual(page.all(page.dialog()).filter(n => n?.onclick && /ex-(row|main)/.test(n.className))
    .map(n => n.children.at(-1).textContent), [text("branch"), text("multi")]);

  // The effort works on Cloud with a newer Codex only. The dialog says so, and only where it matters.
  for (const [provider, effort, target, told] of [["openai-oauth", false, "cloud", true], ["openai-oauth", true, "cloud", false],
    ["openai-oauth", false, "local", false], ["anthropic-cli", true, "cloud", false]]) {
    page = await open(provider, store({}));
    page.sid("saved");
    Object.assign(page.server, {effort, binding: {...chosen, provider, effective_target: target, locked_at: 1, revision: 3}});
    await page.ui.reconnect();
    page.ui.dialog();
    assert.equal(page.all(page.dialog()).some(n => n?.textContent === text("noEffort")), told, [provider, effort, target].join());
    assert.equal(page.note.textContent, "");
    assert.equal(page.tap("#effBtn"), target === "cloud", "the effort can change after the first message, in Cloud only");
    assert.equal(page.tap("#mbOpen"), false, "the model cannot");
  }

  // A pull request from Cloud merges by one press here, on the commit whose checks are on screen.
  for (const ci of ["green", "no_ci", "none", "running", "red", "merged", "stale"]) {
    page = await open("anthropic-cli", store(claude));
    page.sandbox.window.JavisSessions.current = () => "saved";
    const state = {binding: {...chosen, provider: "anthropic-cli", effective_target: "cloud", locked_at: 1, revision: 3},
      run: {run_id: "R", status: "completed", last_seq: 1, branch: "claude/x", head_sha: "a".repeat(40), pr: 4, ci}, events: []};
    const plain = page.sandbox.fetch, posts = [];
    let reply = {ok: false, code: "mergeConflict"};
    page.sandbox.fetch = async (url, opts = {}) => {
      if (opts.method === "POST") { posts.push([url, JSON.parse(opts.body)]); return {ok: reply.ok, json: async () => reply}; }
      return url.startsWith("/github/session/") ? {ok: true, json: async () => state} : plain(url, opts);
    };
    await page.ui.reconnect();
    page.ui.dialog();
    assert.equal(!!page.find("mergePR"), ["green", "no_ci", "none"].includes(ci), ci);
    // The dialog has the pull request and its checks. The line under the composer says nothing about them.
    const shown = page.all(page.dialog()).map(n => n?.textContent || "");
    assert.ok(shown.includes("PR #4") && shown.some(line => line.includes(text("ci_" + ci))), ci);
    assert.equal(page.note.textContent, "");
    if (ci !== "green") continue;
    await page.press("mergePR");
    assert.deepEqual(posts[0], ["/github/session/saved/execution/result",
      {brain: "brain", run_id: "R", branch: "claude/x", sha: "a".repeat(40), merge: true}]);
    assert.ok(page.note.textContent.startsWith(text("mergeConflict")));
    reply = {ok: true, branch: "claude/x", head_sha: "a".repeat(40), pr: 4, ci: "merged"};
    page.ui.dialog();
    await page.press("mergePR");
    assert.ok(page.all(page.dialog()).some(n => n?.textContent?.includes(text("ci_merged"))) && !page.find("mergePR"));
    assert.equal(page.note.textContent, "");
  }

  // What stops Claude has words of its own and the button that fixes it.
  const grant = "https://claude.ai/customize/connectors/integration-github?check_repo=org%2Fapp";
  for (const [error, detail, label, target] of [
    ["claudeRepo", grant, "claudeRepoOpen", grant],
    ["claudeRepo", "javascript:alert(1)", "claudeRepoOpen", "https://claude.ai/customize/connectors"],
    ["claudeRepo", "", "claudeRepoOpen", "https://claude.ai/customize/connectors"],
    ["claudeSetup", "", "claudeSetupOpen", "https://claude.ai/code"],
    ["hookBlocked", "Needs a ticket", "another", ""], ["claudeTool", "", "openModels", ""], ["claudeLimit", "", "", ""], ["noBranch", "", "branch", ""]]) {
    page = await open("anthropic-cli", store(claude));
    page.sandbox.window.JavisSessions.current = () => "saved";
    const taken = error === "hookBlocked" ? {locked_at: 1, effective_target: "cloud"} : {};
    const state = {binding: {...chosen, revision: 3, ...taken},
      run: {run_id: "R", status: "failed", error, last_seq: 1},
      events: [{sid: "saved", run_id: "R", seq: 1, type: "status", payload: {status: "failed", error, detail}}]};
    const plain = page.sandbox.fetch, puts = [];
    page.sandbox.fetch = async (url, opts) => {
      if (opts?.method === "PUT") puts.push(JSON.parse(opts.body));
      return url.startsWith("/github/session/") ? {ok: true, json: async () => state} : plain(url, opts);
    };
    await page.ui.reconnect();
    assert.ok(page.note.textContent.startsWith(text(error === "noBranch" ? "claude_noBranch" : error)), error);
    assert.ok(!page.note.textContent.includes("javascript:") && !page.note.textContent.includes("http"));
    const button = page.note.children.find(b => b.onclick);
    assert.equal(button?.textContent, label ? text(label) : undefined, error);
    if (error === "hookBlocked") {
      assert.ok(page.note.textContent.includes("“Needs a ticket”"));
      page.sandbox.window.newSid = () => "new";
      button.onclick({type: "click"});  // The browser passes the event along. It is not a wish to work on this machine.
      await page.tick();
      assert.deepEqual([puts[0]?.fork_from, puts[0]?.target_preference], ["saved", undefined]);
    }
    if (target) { button.onclick(); assert.deepEqual(page.opened, [target]); }
  }

  // Never substitute the Codex homepage or a guessed web task for a thread.
  const thread = "01234567-89ab-cdef-0123-456789abcdef";
  const desktop = "codex://threads/" + thread;
  const web = "https://chatgpt.com/codex/tasks/task_abc";
  const session = "https://claude.ai/code/session_01abc";
  for (const [provider, run, target, name] of [
    ["anthropic-cli", {status: "running", url: session}, session, "openClaude"],
    ["anthropic-cli", {status: "completed", url: session}, session, "openClaude"],
    ["anthropic-cli", {status: "preparing"}, "", ""],
    ["openai-oauth", {status: "preparing"}, "", ""],
    ["openai-oauth", {status: "running", remote_id: "invalid/path"}, "", ""],
    ["openai-oauth", {status: "running", remote_id: thread}, desktop, "openCodexApp"],
    ["openai-oauth", {status: "completed", remote_id: thread, url: web}, web, "openChatgpt"]]) {
    page = await open(provider, store({[PLACES]: `{"${provider}":"cloud"}`}));
    const chip = page.sandbox.document.getElementById("ghChip"), tray = [], made = page.sandbox.document.createElement;
    chip.append = child => tray.push(child);
    page.sandbox.document.createElement = tag => Object.assign(made(tag), {setAttribute(k, v) { this[k] = v; }});
    page.sid("saved");
    Object.assign(page.server, {binding: {...chosen, provider, effective_target: "cloud", locked_at: 1, revision: 3},
      run: {run_id: "R", last_seq: 1, ...run}});
    await page.ui.reconnect();
    const link = tray.at(-1);
    assert.deepEqual([link?.id, link?.href, link?.title, link?.["aria-label"]], target
      ? ["executionOpen", target, text(name), text(name)] : [undefined, undefined, undefined, undefined], provider + run.status);
    // Every step of the turn draws the line again. The link stays, and with it the focus of a keyboard.
    if (link) {
      const find = page.sandbox.document.getElementById;
      link.parentNode = chip;
      page.sandbox.document.getElementById = id => id === "executionOpen" ? link : find(id);
      await page.ui.reconnect();
      assert.equal(tray.length, 1);
      assert.equal(link.target, target === desktop ? "_self" : "_blank");
      if (target === desktop) {
        page.ui.dialog();
        await page.press("copyThread");
        assert.deepEqual(page.copied, [thread]);
        page.ui.event({session_id: "saved", event: {sid: "saved", run_id: "R2", seq: 1, type: "status", payload: {status: "running"}}});
        assert.equal(link.href, desktop);
        page.ui.event({session_id: "saved", event: {sid: "saved", run_id: "R2", seq: 2, type: "link", payload: {url: web}}});
        assert.equal(link.href, web);
        assert.equal(link.target, "_blank");
      }
    } else {  // The session opens during the turn, and its address comes with an event.
      const codex = provider === "openai-oauth";
      const payload = codex ? {remote_id: thread} : {url: session};
      page.ui.event({session_id: "saved", event: {sid: "saved", run_id: "R", seq: 2, type: "thread", payload}});
      assert.equal(tray.at(-1)?.href, codex ? desktop : session);
    }
    let bubbled = true;
    link?.onclick({stopPropagation() { bubbled = false; }});
    assert.equal(bubbled, !target);  // Else the tray would open its dialog as well.
    assert.equal(page.note.textContent, "");
  }

  // A secret or an attached file never leaves this machine, and each refusal names its own cause.
  page = await open("anthropic-cli", store(claude));
  await page.ui.choose("org/app", "main");
  assert.equal(page.ui.beforeSend(false, false, "API_KEY=abc"), false);
  for (const cause of ["context", "voice", "command"]) {
    assert.equal(page.ui.beforeSend(cause, false, "Read this"), false);
    assert.ok(page.note.textContent.startsWith(text(cause)));
  }
  assert.equal(page.opened.length, 0);
  page = await open("openai-oauth", store({[PLACES]: '{"openai-oauth":"cloud"}'}));
  await page.ui.choose("org/app", "main");
  page.ui.beforeSend("voice", false, "Read this");
  assert.equal(page.ui.beforeSend("", false, "Read this").effective_target, "cloud");
  assert.equal(page.note.textContent, "");  // The note of a refused message does not outlive the next send.

  // Names of secrets in a sentence or in code are no secret.
  for (const [words, sent] of [["Sửa lỗi hết hạn token: tự đăng nhập lại", true], ["sao token == null", true],
    ["đổi token=getToken() nhé", true], ["cookie=req.cookies.sid", true], ["password=hunter2", false],
    ['DB_PASSWORD="P@ss!w0rd"', false], ["password: hunter2", false], ["const token = await login2()", true],
    ["token=self.token\npassword=hunter", false], ["MAX_TOKEN=100000", true],
    ["DB_PASSWORD=${DB_PASSWORD}", true], ["DB_PASSWORD=${PW:-hunter2}", false], ["password: String!", true], ["connect(api_key=api_key, token=None)", true],
    ["dùng glpat-abcdefghijklmnop", false]]) {
    page = await open("openai-oauth", store({[PLACES]: '{"openai-oauth":"cloud"}'}));
    await page.ui.choose("org/app", "main");
    assert.equal(!!page.ui.beforeSend("", false, words), sent, words);
  }

  // Every code the server can answer with has a text, or one that stands in for it.
  const path = require("node:path"), root = path.join(__dirname, "../..");
  const files = fs.readdirSync(path.join(root, "server")).filter(f => /^cloud_.*[.]py$/.test(f)).map(f => "server/" + f);
  const plain = [...source.match(/const PLAIN = {([^}]+)}/)[1].matchAll(/(\w+):/g)].map(m => m[1]);
  for (const file of [...files, "server/routes/cloud.py"]) {
    for (const [, code] of fs.readFileSync(path.join(root, file), "utf8").matchAll(/(?:Conflict|SendError)\("(\w+)"/g)) {
      assert.ok(vi["execution." + code] || plain.includes(code), file + ": " + code);
    }
  }

  // A model bar redraw does not hide the reason.
  page = await open("anthropic-cli", store(claude));
  await page.ui.choose("org/app", "main");
  page.server.run = {run_id: "A", status: "failed", error: "claudeLimit", last_seq: 1};
  page.server.binding = {full_name: "org/app", base_ref: "main", revision: 3, target_preference: "cloud"};
  page.sid("s");
  await page.ui.reconnect();
  await page.tick();
  assert.ok(page.note.textContent.startsWith(text("claudeLimit")));
  page.ui.check();
  await page.tick();
  assert.ok(page.note.textContent.startsWith(text("claudeLimit")));

  // Plain typed text goes to the cloud even when the saved call engine is live and no call is on.
  const shell = fs.readFileSync(require.resolve("../../dashboard/app.js"), "utf8");
  const rule = shell.match(/const cloudRefusal = ([^;]+);/)[1];
  assert.ok(shell.includes("beforeSend(cloudRefusal,") && shell.includes("more(cloudRefusal, msg, turns[savedSessionId])"));
  const refusal = state => vm.runInNewContext(rule, {atts: [], _tuGiong: false, handsFree: false, voiceMode: "live",
    _slash: {type: "passthrough"}, ...state});
  assert.equal(refusal({}), "");
  assert.equal(refusal({atts: [{path: "a.txt"}]}), "context");
  assert.equal(refusal({atts: [{name: "demo.py", path: "/stage/demo.py", url: "/upload/raw?name=demo.py"}]}), "");
  assert.equal(refusal({handsFree: true}), "voice");
  assert.equal(refusal({_slash: {type: "prefix"}}), "command");
  console.log("remembered place, Codex send, missing login, Claude send and its fixes OK");
}
