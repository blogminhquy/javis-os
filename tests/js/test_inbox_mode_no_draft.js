/* The "who replies" bar of a chat has no "Javis soạn" button any more (owner 2026-12-02).

       node tests/js/test_inbox_mode_no_draft.js

   The composer's own button already has Javis write a draft, and the bar needed the room. A chat that is already in
   "Javis soạn" mode still shows that button, so its mode can be seen and left. Same on the phone sheet.
*/
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..", "..");
const win = { t: (k) => k };
const ctx = { window: win, console, String, Object, Array, Number, JSON };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ROOT, "dashboard/inbox-v5.js"), "utf8"), ctx);
const V = win.JavisInboxV5;
const I = (n) => "[" + n + "]";

const fails = [];
const check = (name, cond, extra) => { console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra ? "  [" + extra + "]" : "")); if (!cond) fails.push(name); };

const chat = (mode) => ({ bot_id: "b1", ai_allowed: true, mode });
const barAi = V.modeBarHtml(chat("ai"), I);
check("the bar offers A.I. replies and I reply", /data-m="ai"/.test(barAi) && /data-m="human"/.test(barAi), barAi);
check("the bar has no Javis drafts button", !/data-m="draft"/.test(barAi), barAi);
check("same for a chat the owner handles", !/data-m="draft"/.test(V.modeBarHtml(chat("human"), I)));
const barDraft = V.modeBarHtml(chat("draft"), I);
check("a chat already in drafts mode still shows it, pressed, so it can be left",
  /data-m="draft" aria-pressed="true"/.test(barDraft) && /data-m="ai"/.test(barDraft), barDraft);
const sheet = V.modeSheetHtml(chat("ai"), I);
check("the phone sheet has no Javis drafts row either", !/data-m="draft"/.test(sheet) && /data-m="ai"/.test(sheet), sheet);
check("the phone sheet keeps it for a chat in that mode", /data-m="draft"/.test(V.modeSheetHtml(chat("draft"), I)));

if (fails.length) { console.log("\nFAIL - test_inbox_mode_no_draft: " + fails.length); process.exit(1); }
console.log("\nOK - test_inbox_mode_no_draft: all pass");
