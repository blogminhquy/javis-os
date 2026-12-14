/* 2026-12-14 (owner): two menu items under the Connections group were renamed so no item repeats its group's name.
   The page that was "Kết nối" / "Connections" is "Ứng dụng" / "Apps" and wears the app grid icon; the page that was
   "Tích hợp" / "Integrations" is "Webhook & API" in both languages. Page ids, links and the group name stay.

   What this pins:
   1. the two labels, in both languages, and the group label left alone;
   2. the Apps page wears the grid icon, which ships in the icon file;
   3. the rail is wide enough for the longest label;
   4. the words people say or type to open a page reach the same pages under the new names, old names included;
   5. nothing the app shows or says still sends the owner to a page under its old name. */
"use strict";
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const read = (...p) => fs.readFileSync(path.join(ROOT, ...p), "utf8");
let failed = 0;
function check(name, ok) {
  console.log((ok ? "ok   " : "FAIL ") + name);
  if (!ok) failed++;
}

const VI = JSON.parse(read("dashboard", "i18n", "vi.json"));
const EN = JSON.parse(read("dashboard", "i18n", "en.json"));
const CON = read("dashboard", "console.js");
const CSS = read("dashboard", "console.css");
const ICONS = read("dashboard", "vendor", "lucide-icons.js");
const TARGETS = read("server", "ui_targets.py");

// 1. labels
check("the Apps page label, both languages", VI["page.mcp.label"] === "Ứng dụng" && EN["page.mcp.label"] === "Apps");
check("the Webhook & API page label, both languages",
  VI["page.webhooks.label"] === "Webhook & API" && EN["page.webhooks.label"] === "Webhook & API");
check("the group keeps its name", VI["nav.group.ket_noi"] === "Kết nối" && EN["nav.group.ket_noi"] === "Connections");
check("no item repeats its group's name",
  VI["page.mcp.label"] !== VI["nav.group.ket_noi"] && EN["page.mcp.label"] !== EN["nav.group.ket_noi"]);

// 2. icon
check("the Apps page wears the grid icon", /\n\s+mcp: "layout-grid",/.test(CON));
check("the grid icon ships in the icon file", /"layout-grid":/.test(ICONS));
check("the Webhook & API page keeps the webhook icon", /\n\s+webhooks: "webhook",/.test(CON));

// 3. rail width
const railW = Number((CSS.match(/--rail-w: (\d+)px;/) || [])[1]);
check("the rail is at least 176px wide", railW >= 176);

// 4. spoken and typed page names
const alias = (k) => (TARGETS.match(new RegExp('"' + k + '": "([a-z]+)"')) || [])[1];
check("new names open the Apps page", alias("ung dung") === "mcp" && alias("apps") === "mcp");
check("the old name still opens the Apps page", alias("ket noi") === "mcp");
check("new and old names open the Webhook & API page",
  alias("webhook & api") === "webhooks" && alias("tich hop") === "webhooks" && alias("integrations") === "webhooks");

// 5. no shipped text sends the owner to the old page names
function walk(dir, exts, out) {
  for (const f of fs.readdirSync(path.join(ROOT, dir), { withFileTypes: true })) {
    if (f.name === "node_modules" || f.name === "vendor" || f.name === "__pycache__") continue;
    const rel = path.join(dir, f.name);
    if (f.isDirectory()) walk(rel, exts, out);
    else if (exts.some((e) => f.name.endsWith(e))) out.push(rel);
  }
  return out;
}
const OLD = /[Tt]rang (?:\*\*|")?Kết nối(?! lại)|Connections[ -]page|[Tt]rang (?:\*\*|")?Tích hợp|Integrations page/;
// claude_sdk_engine.py is a byte-pinned qualified source (see test_claude_cho_viec_nen_0453.py): its two slow-source
// hints keep the old page name until that file is next qualified, so it is left out here.
const PINNED = path.join("server", "claude_sdk_engine.py");
const stale = [];
for (const f of [...walk("dashboard", [".js", ".json", ".html", ".css"], []), ...walk("server", [".py"], []),
  ...walk("system", [".py", ".md", ".json"], []), ...walk("cli", [".py"], [])]) {
  if (f === PINNED) continue;
  const m = read(f).match(OLD);
  if (m) stale.push(f + ": " + m[0]);
}
if (stale.length) console.log(stale.slice(0, 10).join("\n"));
check("no shipped text names the pages by their old names", stale.length === 0);

if (failed) {
  console.log("\nFAILED " + failed);
  process.exit(1);
}
console.log("\nOK - test_menu_apps_webhook_api: all pass");
