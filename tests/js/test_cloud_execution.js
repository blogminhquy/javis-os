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
