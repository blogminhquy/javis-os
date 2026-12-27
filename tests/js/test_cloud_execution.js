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

// A late history response from turn A must not replace the live status or revive A's CI during B.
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
  const sandbox = { window:page, URLSearchParams, fetch:async () => response,
    document:{readyState:"loading",addEventListener(){},createElement:() => ({}),getElementById:id => elements[id]} };
  vm.runInNewContext(fs.readFileSync(require.resolve("../../dashboard/cloud-execution.js"),"utf8"),sandbox);
  const ui = page.JavisExecution;
  await ui.reconnect();
  assert.match(note.textContent, /execution[.]ci_red/);
  let finish;
  sandbox.fetch = () => new Promise(resolve => { finish = resolve; });
  const delayed = ui.reconnect();
  ui.event({session_id:"s",event:{sid:"s",run_id:"B",seq:1,type:"status",payload:{status:"submitted"}}});
  assert.equal(note.textContent, "execution.submitted");
  finish(response);
  await delayed;
  assert.equal(note.textContent, "execution.submitted");
  ui.event({session_id:"s",event:{sid:"s",run_id:"B",seq:2,type:"status",payload:{status:"completed"}}});
  ui.event({session_id:"s",event:{sid:"s",run_id:"B",seq:1,type:"status",payload:{status:"submitted"}}});
  ui.event({session_id:"s",event:{sid:"s",run_id:"A",seq:3,type:"status",payload:{status:"failed"}}});
  assert.equal(note.textContent, "");  // The answer is in the chat, so a finished turn needs no line of its own.

  sandbox.fetch = async () => response;
  sandbox.Event = class {};
  elements.chatInput = {dispatchEvent(){}};
  const delivered = [];
  const queue = text => ui.enqueue(text, "", (msg, send) => delivered.push([msg, send]));
  state.run = {run_id:"C", status:"running", last_seq:1};
  await ui.reconnect();
  assert.ok(queue("after C"));
  state.run = {run_id:"C", status:"failed", last_seq:2};
  await ui.reconnect(); // turn_done was lost
  assert.deepEqual(delivered, [["after C",false]]);
  state.run = {run_id:"D", status:"running", last_seq:1};
  await ui.reconnect();
  assert.ok(queue("after D"));
  state.run = {run_id:"E", status:"completed", last_seq:2};
  await ui.done("s");
  assert.deepEqual(delivered[1], ["after D",false]);
  state.run = {run_id:"F", status:"submitted", last_seq:1};
  await ui.reconnect();
  assert.ok(queue("after F"));
  state.run = {run_id:"F", status:"completed", last_seq:2};
  await ui.done("s");
  assert.deepEqual(delivered[2], ["after F",true]);
  assert.equal(delivered.length,3);

  // The page learns with the first reply that this turn can be stopped, and redraws the Stop button by itself.
  let redrawn = 0;
  page.JavisSyncActiveUI = () => { redrawn++; };
  assert.ok(ui.unstoppable());
  state.stop = true;
  state.run = {run_id:"G", status:"running", last_seq:1};
  await ui.reconnect();
  assert.ok(!ui.unstoppable() && redrawn === 1);

  // What the line says while the turn goes on, also after the page read the turn again.
  const says = async (payload, key) => {
    ui.event({session_id:"s",event:{sid:"s",run_id:"G",seq:++state.run.last_seq,type:"status",payload}});
    assert.equal(note.textContent, "execution." + key);
    await ui.reconnect();
    assert.equal(note.textContent, "execution." + key);
  };
  // The same states name Claude in a Claude chat.
  Object.assign(state.binding, {provider:"anthropic-cli"});
  await says({status:"running"}, "claude_running");
  state.run.status = "needs_input";
  await ui.reconnect();
  assert.equal(note.textContent, "execution.claude_needs_input");
  state.run.status = "running";
  Object.assign(state.binding, {provider:"openai-oauth"});
  await says({status:"running", recovering:true}, "recovering");
  await says({status:"running"}, "running");
  assert.equal(ui.stopping(), false);
  // Stop: said at once, and a message sent before the turn has really ended waits for it instead of coming back.
  ui.stopped();
  assert.equal(note.textContent, "execution.stopping");
  assert.ok(ui.stopping());
  assert.ok(queue("after the stop"));
  state.run = {run_id:"G", status:"canceled", last_seq:state.run.last_seq + 1};
  await ui.done("s");
  assert.deepEqual(delivered.pop(), ["after the stop", true]);
  assert.equal(ui.stopping(), false);

  // Claude asks for a permission on its own page. The turn goes on, so it can still be stopped.
  Object.assign(state.binding, {provider:"anthropic-cli"});
  state.run = {run_id:"P", status:"running", last_seq:0};
  await ui.reconnect();
  ui.event({session_id:"s",event:{sid:"s",run_id:"P",seq:1,type:"status",payload:{status:"running",asking:true}}});
  assert.equal(note.textContent, "execution.claude_needs_input");
  assert.ok(!ui.unstoppable());
  Object.assign(state.binding, {provider:"openai-oauth"});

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
  assert.equal(note.textContent, "execution.running");

  // A waiting message is shown, can be taken back, and a refused second one leaves no line behind.
  const box = {value: "", dispatchEvent(){}};
  elements.chatInput = box;
  let buttons = [];
  sandbox.document.createElement = () => ({});
  note.append = function (...parts) { buttons.push(...parts.filter(p => p.onclick)); this.textContent += parts.map(p => p.textContent ?? p).join(""); };
  buttons = [];
  assert.ok(queue("fix the footer too"));
  assert.ok(note.textContent.includes("fix the footer too"));
  buttons.find(b => b.textContent === "execution.waitingEdit").onclick();
  assert.equal(box.value, "fix the footer too");
  box.value = "";
  // A secret is refused while it is still in the box, not once its turn comes.
  assert.ok(queue("set password=hunter22"));
  assert.equal(note.textContent, "execution.sensitive");
  const before = delivered.length;
  assert.ok(queue("one") && queue("two"));
  state.run = {run_id:"Q", status:"completed", last_seq:2};
  await ui.done("s");
  assert.deepEqual(delivered.slice(before), [["one", true]]);
  assert.equal(note.textContent, "");

  // A turn on this machine takes more text while it works, as in every other chat.
  Object.assign(state.binding, {effective_target:"local"});
  state.run = {run_id:"L", status:"running", last_seq:1};
  await ui.reconnect();
  assert.equal(ui.enqueue("more", "", () => {}), false);
  assert.equal(ui.beforeSend("", true, "more"), null);
  assert.equal(note.textContent, "");
  Object.assign(state.binding, {effective_target:"cloud"});

  // Stop before the message was confirmed: nothing else would free the chat again.
  state.run = {run_id:"R", status:"completed", last_seq:1};
  await ui.reconnect();
  const unsent = ui.beforeSend("", false, "hi");
  await ui.claim("s", unsent);
  assert.equal(ui.beforeSend("", false, "hi"), false);
  assert.equal(note.textContent, "execution.sending");
  ui.stopped();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(note.textContent, "");
  assert.ok(ui.beforeSend("", false, "hi"));
  await ui.release("s");

  // The page is loaded again while a message waits and the owner already types: both texts are kept.
  const kept = new Map([["javis.execution.waiting.s", "one"]]);
  sandbox.sessionStorage = {getItem: k => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: k => kept.delete(k)};
  box.value = "two";
  await ui.reconnect();
  await ui.reconnect();
  assert.equal(box.value, "one\ntwo");
  assert.equal(kept.size, 0);
  box.value = "";
  delete sandbox.sessionStorage;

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
  async function open(provider, local, cap = {}, link = {}) {
    const opened = [], copied = [], asked = [], server = {ok: true, run: {}, binding: {}, events: []};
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
      fetch: async (url, opts = {}) => {
        if (url.startsWith("/github/session/")) return {ok: true, json: async () => server};
        if (!url.startsWith("/github/claude-link")) return {ok: true, json: async () => ({...info})};
        if (opts.method) asked.push([opts.method, url, JSON.parse(opts.body)]);
        const reply = link.answer?.(url, opts) || {ok: true, ...link};
        return {ok: reply.ok !== false, json: async () => reply};
      },
      document: {readyState: "complete", addEventListener(){}, createElement: element, body: element("body"),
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
    const says = label => all(dialog()).some(n => n?.textContent === vi["execution." + label]);
    return {sandbox, tick, ui: page.JavisExecution, note: elements.executionNote, opened, copied, asked, dialog, all, find, press, says, info,
      server, link, sid: value => { id = value; }};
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
  assert.equal(page.opened.length + page.copied.length + page.asked.length, 0);

  // A tap on Cloud is all it takes: the dialog closes by itself. Reopened, it offers the link as an extra.
  page = await open("anthropic-cli", store({}));
  await page.ui.choose("org/app", "main");
  assert.equal(page.ui.remote(), false);
  page.ui.dialog();
  page.all(page.dialog()).filter(n => n?.className === "ex-place")[1].onclick();
  await page.tick();
  assert.ok(page.ui.remote());
  assert.equal(page.dialog().open, false);
  page.ui.dialog();
  assert.equal(page.find("linkStart").className, "ex-row");
  assert.equal(page.find("linkDone"), undefined);
  page.info.linked = true;
  await page.ui.check();
  page.ui.dialog();
  assert.ok(page.find("linkDone") && !page.find("linkStart"));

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
    assert.ok(page.note.textContent.includes("PR #4"));
    if (ci === "merged") assert.ok(page.note.textContent.includes(text("ci_merged")));
    if (ci !== "green") continue;
    await page.press("mergePR");
    assert.deepEqual(posts[0], ["/github/session/saved/execution/result",
      {brain: "brain", run_id: "R", branch: "claude/x", sha: "a".repeat(40), merge: true}]);
    assert.ok(page.note.textContent.startsWith(text("mergeConflict")));
    reply = {ok: true, branch: "claude/x", head_sha: "a".repeat(40), pr: 4, ci: "merged"};
    page.ui.dialog();
    await page.press("mergePR");
    assert.ok(page.note.textContent.includes(text("ci_merged")) && !page.find("mergePR"));
    assert.ok(!page.note.textContent.includes(text("mergeConflict")));
  }

  // What stops Claude has words of its own and the button that fixes it, on the chat that is free again.
  const grant = "https://claude.ai/customize/connectors/integration-github?check_repo=org%2Fapp";
  for (const [error, detail, label, target] of [
    ["claudeRepo", grant, "claudeRepoOpen", grant],
    ["claudeRepo", "javascript:alert(1)", "claudeRepoOpen", "https://claude.ai/customize/connectors"],
    ["claudeRepo", "", "claudeRepoOpen", "https://claude.ai/customize/connectors"],
    ["claudeSetup", "", "claudeSetupOpen", "https://claude.ai/code"],
    ["claudeTool", "", "openModels", ""], ["claudeLimit", "", "", ""], ["noBranch", "", "branch", ""]]) {
    page = await open("anthropic-cli", store(claude));
    page.sandbox.window.JavisSessions.current = () => "saved";
    const state = {binding: {...chosen, revision: 3}, run: {run_id: "R", status: "failed", error, last_seq: 1},
      events: [{sid: "saved", run_id: "R", seq: 1, type: "status", payload: {status: "failed", error, detail}}]};
    const plain = page.sandbox.fetch;
    page.sandbox.fetch = async (url, opts) => url.startsWith("/github/session/")
      ? {ok: true, json: async () => state} : plain(url, opts);
    await page.ui.reconnect();
    assert.ok(page.note.textContent.startsWith(text(error === "noBranch" ? "claude_noBranch" : error)), error);
    assert.ok(!page.note.textContent.includes("javascript:") && !page.note.textContent.includes("http"));
    const button = page.note.children.find(b => b.onclick);
    assert.equal(button?.textContent, label ? text(label) : undefined, error);
    if (target) { button.onclick(); assert.deepEqual(page.opened, [target]); }
  }

  // Linking: the four steps, the values to copy, and what the server says when a pasted value is wrong.
  const setup = {file: "missing", pull: "", linked: false, domain: "javis.example", variables: "JAVIS_CLOUD_URL=u\nJAVIS_CLOUD_KEY=k",
    prompt: "Carry it out"};
  page = await open("anthropic-cli", store(claude), {}, setup);
  await page.ui.choose("org/app", "main");
  page.ui.dialog();
  await page.press("linkStart");
  for (const [label, value] of [["linkCopyDomain", setup.domain], ["linkCopyVars", setup.variables], ["linkCopyPrompt", setup.prompt]]) {
    await page.press(label);
    assert.equal(page.copied.pop(), value);
  }
  const beforeRefresh = page.all(page.dialog()).filter(n => n?.tag === "input");
  beforeRefresh[0].value = "address";
  beforeRefresh[1].value = "test-key";
  setup.file = "pull"; setup.pull = "https://github.com/org/app/pull/1";
  await page.press("linkFileAdd");
  assert.deepEqual(page.asked.pop(), ["POST", "/github/claude-link/file", {full_name: "org/app"}]);
  assert.ok(page.all(page.dialog()).some(n => n?.href === setup.pull));
  setup.answer = (url, opts) => opts.method === "PUT" ? {ok: false, code: "linkKey"} : null;
  const fields = page.all(page.dialog()).filter(n => n?.tag === "input");
  assert.deepEqual(fields.map(f => f.type), ["url", "password"]);
  assert.deepEqual(fields.map(f => f.value), ["address", "test-key"]);
  fields[0].value = "address"; fields[1].value = "wrong";
  await page.press("linkSave");
  assert.deepEqual(page.asked.pop(), ["PUT", "/github/claude-link", {full_name: "org/app", address: "address", token: "wrong"}]);
  assert.ok(page.says("linkKey") && page.dialog().open);
  setup.answer = null;
  page.info.linked = true;
  await page.press("linkSave");
  assert.equal(page.dialog().open, false);
  assert.equal(fields[1].value, "");
  assert.equal(page.note.textContent, "");
  assert.equal(page.ui.beforeSend(false, false, "hi").effective_target, "cloud");
  assert.equal(page.opened.length, 0);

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

  // Why a model bar redraw does not hide the reason, and what linking again looks like after Claude refused the token.
  page = await open("anthropic-cli", store(claude), {mode: "chat", linked: true}, {file: "ready", linked: true, domain: "d", variables: "v", prompt: "p"});
  await page.ui.choose("org/app", "main");
  page.server.run = {run_id: "A", status: "failed", error: "linkToken", last_seq: 1};
  page.server.binding = {full_name: "org/app", base_ref: "main", revision: 3, target_preference: "cloud"};
  page.sid("s");
  await page.ui.reconnect();
  await page.tick();
  assert.ok(page.note.textContent.startsWith(text("linkToken")));
  page.ui.check();
  await page.tick();
  assert.ok(page.note.textContent.startsWith(text("linkToken")));
  page.note.children.find(c => c.onclick).onclick();
  await page.tick();
  assert.ok(page.says("linkToken") && page.find("linkSave") && !page.says("linkDone"));
  await page.press("linkSave");
  assert.equal(page.note.textContent, "");
  // A report file from an earlier Javis is offered an update, also while everything is linked.
  page.link.old = true;
  page.ui.dialog();
  await page.press("linkDone");
  await page.press("linkFileUpdate");
  assert.deepEqual(page.asked.pop(), ["POST", "/github/claude-link/file", {full_name: "org/app"}]);
  // Unlinking takes a second tap.
  page.asked.length = 0;
  await page.press("linkRemove");
  assert.equal(page.asked.length, 0);
  await page.press("linkRemoveSure");
  assert.deepEqual(page.asked.pop(), ["PUT", "/github/claude-link", {full_name: "org/app", remove: true}]);

  // Plain typed text goes to the cloud even when the saved call engine is live and no call is on.
  const shell = fs.readFileSync(require.resolve("../../dashboard/app.js"), "utf8");
  const rule = shell.match(/const cloudRefusal = ([^;]+);/)[1];
  assert.ok(shell.includes("beforeSend(cloudRefusal,") && shell.includes("enqueue(msg, cloudRefusal,"));
  const refusal = state => vm.runInNewContext(rule, {atts: [], _tuGiong: false, handsFree: false, voiceMode: "live",
    _slash: {type: "passthrough"}, ...state});
  assert.equal(refusal({}), "");
  assert.equal(refusal({atts: [{path: "a.txt"}]}), "context");
  assert.equal(refusal({atts: [{name: "demo.py", path: "/stage/demo.py", url: "/upload/raw?name=demo.py"}]}), "");
  assert.equal(refusal({handsFree: true}), "voice");
  assert.equal(refusal({_slash: {type: "prefix"}}), "command");
  console.log("remembered place, Codex send, missing login, Claude send and its fixes OK");
}
