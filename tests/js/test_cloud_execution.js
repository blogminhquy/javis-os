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
  assert.match(note.textContent, /CI red/);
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
})().catch(error => { console.error(error); process.exitCode = 1; });
