const assert = require("node:assert/strict");
const read = name => require("node:fs").readFileSync(require("node:path").join(__dirname, "../../dashboard", name), "utf8");
const js = read("resources.js");
const css = read("resources.css");
for (const lang of ["en", "vi"]) {
  const t = JSON.parse(read("i18n/" + lang + ".json"));
  for (const id of ["codex", "claude", "grok", "agy"]) {
    assert.ok(t["res.g_" + id]);
    assert.ok(css.includes("--mr-g-" + id + ":"));
  }
  for (const key of ["sessions", "database", "images", "cache", "total", "over", "limit"]) {
    assert.ok(t["res.ai_" + key]);
  }
}
assert.ok(js.includes("g.parts") && js.includes("g.over"));
