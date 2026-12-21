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
  const note = { replaceChildren(){}, append(...parts) { this.textContent += parts.join(""); } };
  const elements = {executionNote: note, executionProject: {lastChild:{}}};
  const page = {
    JavisSessions: {current: () => "s", brain: () => "brain"}, addEventListener() {}, t: key => key,
  };
  const state = {binding:{full_name:"org/app",locked_at:1,effective_target:"cloud"},
    run:{run_id:"A",status:"completed",ci:"red",last_seq:2},events:[]};
  const response = {ok:true,json:async () => state};
  const sandbox = { window:page, URLSearchParams, fetch:async () => response,
    document:{readyState:"loading",addEventListener(){},getElementById:id => elements[id]} };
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
  assert.equal(note.textContent, "execution.completed");

  sandbox.fetch = async () => response;
  sandbox.Event = class {};
  elements.chatInput = {dispatchEvent(){}};
  const delivered = [];
  const queue = text => ui.enqueue(text, false, (msg, send) => delivered.push([msg, send]));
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

  // A rejected first PUT must never turn a restored Cloud draft into a Local chat.
  page.JavisSessions.current = () => "new";
  page.JavisModelBar = {selection: () => ({provider:"openai-oauth", model:"test"})};
  sandbox.document.createElement = () => ({});
  const info = {picker:true, account_ref:"main", providers:["openai-oauth"], local:true};
  const request = {...chosen, setup_id:"f".repeat(32), effective_target:"cloud"};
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
  assert.equal(ui.beforeSend(false,false,"draft"), false);
})().catch(error => { console.error(error); process.exitCode = 1; });
