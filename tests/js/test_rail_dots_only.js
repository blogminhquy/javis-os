/* The rail marks unread things with a red dot and nothing else (owner, 2026-12-14).
   For one day (0.721.0) the Tasks entry carried a number: jobs waiting for the owner. The owner found it noise: the dot on
   Chat, Partners and Team is enough, and Tasks needs no signal at all. This pins that the number is gone from every
   layer, so it does not come back by accident. */
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
let fails = 0;
const check = (name, ok, detail) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok || !detail ? "" : "  " + detail)); if (!ok) fails++; };

const html = read("dashboard/index.html"), css = read("dashboard/console.css"), con = read("dashboard/console.js");
const rail = read("dashboard/rail-unread.js"), tasks = read("dashboard/tasks.js");

const item = html.slice(html.indexOf('<button class="rail-item"'), html.indexOf("</button>", html.indexOf('<button class="rail-item"')));
// 2026-12-21: plus the lock of a locked item (server/locked_slots.py), drawn on that item only.
check("a rail entry is an icon, a label and the dot", /class="rail-ico"/.test(item) && /class="rail-lbl"/.test(item)
  && /class="rail-dot" x-show="\$store\.nav\.unread\[it\.id\]"/.test(item) && (item.match(/<span /g) || []).length === 4
  && /class="rail-lock" x-show="it\.locked"/.test(item), item);
check("no number next to an entry, in markup or styles", !/rail-count/.test(html) && !/rail-count/.test(css));
check("the menu's state holds the dots only", /unread: \{\},\n\s+groupUnread\(g\) \{ return !!\(g && g\.items && g\.items\.some\(it => this\.unread\[it\.id\]\)\); \},/.test(con)
  && !/countText|countLabel|counts: \{\}/.test(con));
const code = rail.slice(rail.indexOf("(function () {"));
check("the rail script marks Chat, Partners and Team, and never Tasks",
  /chat: has\("chat"\)/.test(code) && /workspace: has\("workspace"\)/.test(code) && /teams: has\("teams"\)/.test(code)
  && !/tasks/.test(code) && !/st\.counts/.test(code));
check("the Tasks page no longer pokes the rail after an answer", !/JavisRailUnread/.test(tasks));
const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));
check("the count's wording is gone, the dot's stays", !("nav.count.tasks" in vi) && !("nav.count.tasks" in en) && !!vi["nav.unread"] && !!en["nav.unread"]);
check("the server no longer counts for it", !/kanban\/waiting/.test(read("server/tasks.py")) && !/count_waiting_owner/.test(read("server/task_store.py"))
  && !/count_waiting_owner/.test(read("server/main.py")));

if (fails) { console.log("\n" + fails + " FAILED"); process.exit(1); }
console.log("\nALL PASS");
