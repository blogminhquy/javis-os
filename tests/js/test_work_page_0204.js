// 0.204.0: Webhooks get their own page under Work (the Scheduled page itself became the Tasks page in 0.422.0 and its
// code left console.js in 0.426.0); "Read all" in the notification panel reads both tabs and dims when done.
const fs = require("fs");
const path = require("path");
const R = path.join(__dirname, "../..");
const read = (f) => fs.readFileSync(path.join(R, f), "utf8");
const cons = read("dashboard/console.js");
const uia = read("dashboard/ui-actions.js");
const tgt = read("server/ui_targets.py");
const viec = read("dashboard/chat-viec.js");
const noti = read("dashboard/notifications.js");
const css = read("dashboard/style.css");
const vi = JSON.parse(read("dashboard/i18n/vi.json"));
const en = JSON.parse(read("dashboard/i18n/en.json"));

let fails = 0;
function check(name, ok) { console.log((ok ? "ok   " : "FAIL ") + name); if (!ok) fails++; }

// 2026-12-13 (owner, rail regrouped): Work is the four daily pages now, and Webhooks sits with the other ways in.
check("webhooks in the Connections group", /id: "ket_noi",[^\n]*ids: \["mcp", "packs", "channels", "logins", "webhooks"\]/.test(cons));
check("webhooks page has an icon, meta and a renderer",
  /webhooks: "webhook"/.test(cons) && /if \(id === "webhooks"\) return renderWebhooks\(el\);/.test(cons)
  && /"tasks", "webhooks", "chatbots"/.test(cons));
check("page lists agree (console, ui-actions, ui_targets)",
  /"tasks", "webhooks", "learn"/.test(cons) && /"tasks", "webhooks", "learn"/.test(uia) && /"tasks", "webhooks", "learn"/.test(tgt));
check("webhook cards in chat open the Webhooks page", /if \(kind === "webhook"\) return "webhooks";/.test(viec));
check("the Scheduled page no longer mounts webhooks", !/JavisWebhooks\.mount\(el\.querySelector\("#whSection"\),\s*\{ brains: \(\) => allBrains/.test(cons));
const keys = ["page.webhooks.label", "page.webhooks.sub"];
check("strings in both languages", keys.every((k) => vi[k] && en[k]));
check("no long dashes in the new strings", keys.every((k) => !/[–—]/.test(vi[k] + en[k])));

// 2026-11-29 (owner): one list with a filter; "Read all" reads what the filter shows, and dims when that is empty.
const fnOf = (name) => { const at = noti.indexOf("  function " + name + "("); return at < 0 ? "" : noti.slice(at, noti.indexOf("\n  }\n", at)); };
const ma = fnOf("markAll");
check("Read all reads what the filter shows", /if \(f === "all"\)/.test(ma) && /docThu\(\{ all: true \}, ids\)/.test(ma)
  && /else readItems\(state\.thu\.filter\(function \(x\) \{ return !x\.filtered && catOf\(x\) === f; \}\)\);/.test(ma)
  && /docThu\(\{ ids: ids \}, ids\)/.test(fnOf("readItems")) && /guiDaDoc\(\{ all: true \}\)/.test(ma) && !/return;/.test(ma));
const panel = read("dashboard/bell-panel.js");
check("Read all is disabled when the filter has nothing unread", /ra\.disabled = here === 0;/.test(panel));
check("Read all is a 14px button, dimmed when disabled", /#notificationReadAll \{[^}]*font-size: 14px/.test(css) && /#notificationReadAll:disabled \{[^}]*opacity: \.55/.test(css));

if (fails) { console.log(`\n${fails} FAILED`); process.exit(1); }
console.log("\nPASS");
