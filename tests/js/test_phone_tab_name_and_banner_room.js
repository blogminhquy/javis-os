/* Two phone fixes that came out of comparing the app with the redesign sample (2026-12-13).

       node tests/js/test_phone_tab_name_and_banner_room.js

   1. Chatbot page: the page title is hidden on a phone and the four tabs were bare icons, so nothing on screen said
      which tab one is on. The tab in use now shows its name; the other three stay icons.
   2. Header: with no model connected AND something on the status line, the red banner kept its whole sentence and the
      status line was squeezed into an empty pill beside the bell. The banner now steps back to its icon in that case.

   Source contracts on the two style sheets: a browser check measured them (banner 34px wide with a 16px icon while a
   notice shows, 260px with its sentence alone; the tab in use shows its name at 390px). */
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const IC = read("dashboard/inbox-compact.css");
const CSS = read("dashboard/console.css");
const CV = read("dashboard/conversations.js");

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// ---- 1. the tab in use shows its name ----
const a = IC.indexOf("@media (max-width: 640px) {\n  .ht-page .ht-title { display: none; }");
const phone = a < 0 ? "" : IC.slice(a, IC.indexOf("\n}\n", a));
check("the phone block of the Chatbot page is found", phone.length > 0);
check("the page title is still hidden on a phone (why the tab must say where one is)", /\.ht-page \.ht-title \{ display: none; \}/.test(phone));
check("the other tabs keep their name for screen readers only", /\.ht-page \.ht-tab-t \{ position: absolute; width: 1px; height: 1px;/.test(phone));
check("the tab in use shows its name",
  /\.ht-page \.ht-tab\.on \.ht-tab-t \{[^}]*position: static;[^}]*width: auto;[^}]*height: auto;[^}]*clip: auto;/.test(phone));
check("it comes after the rule that hides the names, so it wins",
  phone.indexOf(".ht-page .ht-tab.on .ht-tab-t") > phone.indexOf(".ht-page .ht-tab-t { position: absolute"));
check("only the tab in use spends the width, the other three share the rest equally",
  /\.ht-page \.ht-tabs \{ display: flex; \}/.test(phone) && /\.ht-page \.ht-tab \{ flex: 1 1 0; min-width: 0; \}/.test(phone)
  && /\.ht-page \.ht-tab\.on \{ flex: 0 0 auto;/.test(phone));
check("its unread badge sits after the name instead of floating over it", /\.ht-page \.ht-tab\.on \.ht-badge \{ position: static;/.test(phone));
check("the tab markup still marks the tab in use and carries the name", /class="ht-tab' \+ \(t === _tab \? " on" : ""\)/.test(CV) && /<span class="ht-tab-t">/.test(CV));

// ---- 2. the banner leaves room for the status line ----
const b = CSS.indexOf(".hud-center-title:has(.status-line > :not([hidden])) .engine-banner {");
check("the banner has a rule for a busy status line", b !== -1);
const before = CSS.lastIndexOf("@media", b), rule = CSS.slice(b, CSS.indexOf("}", b));
check("only on a phone", /^@media \(max-width: 700px\) \{/.test(CSS.slice(before, before + 40)), CSS.slice(before, before + 40));
check("there the banner is its icon only: fixed width, no text", /flex: none;/.test(rule) && /width: 34px;/.test(rule) && /font-size: 0;/.test(rule), rule);
check("the icon keeps a real size (font-size 0 would shrink an em-sized icon to nothing)",
  /\.hud-center-title:has\(\.status-line > :not\(\[hidden\]\)\) \.engine-banner svg \{[^}]*width: 16px; height: 16px;/.test(CSS));
check("alone, the banner still shows its sentence (the old phone rule is kept)",
  /@media \(max-width: 700px\) \{ \.engine-banner \{ max-width: 70vw; font-size: 11\.5px; \} \}/.test(CSS));

console.log();
if (fails.length) {
  console.log("FAILED " + fails.length + ": " + fails.join(", "));
  process.exit(1);
}
console.log("OK - test_phone_tab_name_and_banner_room: all pass");
