/* The header status line (2026-11-29).

       node tests/js/test_status_line.js

   Owner, 29/11/2026: the empty middle of the header becomes a status line like a phone's. Background work fills it,
   a new notice slides over it (text only), an appointment about to start counts down on it. What this pins:
     - which inbox items slide down (rule 1: unread and not filtered; rule 2: not the chat on screen; each judged once);
     - three or more at once become one line (rule 3);
     - the countdown picks the soonest appointment not started yet and rounds minutes up;
     - the wiring: the line sits in the header, the pill is no longer above the composer, status-line.js loads lazily
       and learns the inbox it missed, a reminder from "Mine" opens its task on the Tasks page;
     - the words exist in both languages, with no long dash. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}

const SL = require(path.join(ROOT, "dashboard/status-line.js"));

// ---- which notices slide down ----
const seen = new Set();
const items = [
  { id: "a", read: false, session_id: "s1", title: "Reel RV-46 posted" },
  { id: "b", read: true, title: "Already read" },
  { id: "c", read: false, filtered: true, title: "Kept quiet by Javis Core" },
  { id: "d", read: false, session_id: "open", title: "Result of the chat on screen" },
  { id: "e", read: false, hidden: true, title: "An answer shown by the chat's own dot" },
  { id: "f", read: false, source: "mytask", dedup: "appt:m_1:2026-11-29", title: "15 minutes: K9 call" },
];
const got = SL.pickNew(items, seen, "open").map((x) => x.id);
check("only unread, unfiltered notices of other chats slide down", JSON.stringify(got) === '["a","f"]', got);
check("every item is judged once", SL.pickNew(items, seen, "").length === 0 && seen.size === items.length);
check("no chat on screen: a chat's result slides down too",
  SL.pickNew([{ id: "g", read: false, session_id: "open" }], new Set(), "").length === 1);

// ---- rule 3: gather ----
let q = [{ id: 1 }, { id: 2 }];
let p = SL.plan(q);
check("one or two waiting: shown one at a time", p.kind === "one" && p.items[0].id === 1 && q.length === 1);
q = [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }, { id: 5 }];
p = SL.plan(q);
check("three or more waiting: one line for all of them", p.kind === "group" && p.items.length === 5 && q.length === 0);
check("nothing waiting: nothing to show", SL.plan([]) === null);
check("the group starts at three", SL.GROUP_AT === 3);

// ---- countdown ----
const NOW = 1_800_000_000_000;
check("minutes left round up", SL.minutesLeft(NOW / 1000 + 61, NOW) === 2 && SL.minutesLeft(NOW / 1000 + 720, NOW) === 12);
check("never below zero", SL.minutesLeft(NOW / 1000 - 30, NOW) === 0);
const appts = [{ id: "x", start_ts: NOW / 1000 - 10 }, { id: "late", start_ts: NOW / 1000 + 900 }, { id: "soon", start_ts: NOW / 1000 + 300 }];
check("the soonest appointment not started yet", SL.nextAppt(appts, NOW).id === "soon");
check("none left: nothing to count", SL.nextAppt([{ start_ts: NOW / 1000 - 1 }], NOW) === null);

// ---- wiring ----
const html = read("dashboard/index.html");
const head = html.slice(html.indexOf('<header class="hud-top">'), html.indexOf("</header>"));
check("the status line sits in the header, with the pill, the countdown and the notice",
  /id="statusLine"/.test(head) && /id="bgStrip"/.test(head) && /id="statusAppt"/.test(head) && /id="statusNotice"[^>]*aria-live="polite"/.test(head));
check("the pill is no longer above the composer", (html.match(/id="bgStrip"/g) || []).length === 1);
const lazy = JSON.parse((html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
check("status-line.js loads lazily, not at start-up",
  (lazy.statusline || []).some((u) => /\/static\/status-line\.js/.test(u)) && !/<script src="\/static\/status-line\.js/.test(html));
const sl = read("dashboard/status-line.js");
check("it learns the inbox it missed while it was not loaded", /window\.JavisInbox\.items\(\)/.test(sl) && /if \(!primed\)/.test(sl));
check("a notice stays 8 seconds, 6 on a phone", /HOLD_MS = 8000/.test(sl) && /HOLD_PHONE_MS = 6000/.test(sl));
check("the pointer on a notice holds it", /addEventListener\("mouseenter", pause\)/.test(sl) && /addEventListener\("mouseleave", resume\)/.test(sl));
check("the X hides it early, a press opens it", /closest\("\[data-stl-x\]"\)\) \{ hide\(\); return; \}/.test(sl) && /inbox\.openItem\(p\.items\[0\]\.id\)/.test(sl));
check("a group opens the bell", /if \(p\.kind === "group"\) \{ if \(inbox\.open\) inbox\.open\(\); return; \}/.test(sl));
check("the bell's count nods when a notice slides back", /function bumpBell\(\)/.test(sl) && /classList\.add\("bump"\)/.test(sl));
check("nothing slides down while the bell is open", /window\.JavisInbox\.isOpen\(\)\) return;/.test(sl));
check("the countdown asks the server once a minute", /fetch\("\/my-tasks\/next"/.test(sl) && /APPT_POLL_MS = 60000/.test(sl));

const noti = read("dashboard/notifications.js");
check("the inbox tells the status line what it loaded", /new CustomEvent\("javis:inbox", \{ detail: \{ items: state\.thu \} \}\)/.test(noti));
const ref = (noti.match(/var m = (\/\^\(\?:appt\|task\|habit\):[^;]+\/)\.exec/) || [])[1];
const re = ref ? new Function("return " + ref)() : null;
check("a reminder from Mine names its task (#task=m:<id>)", !!re && re.exec("appt:m_12ab:2026-11-29")[1] === "m_12ab"
  && re.exec("habit:m_x:2026-11-29")[1] === "m_x" && re.exec("agenda:2026-11-29") === null, ref);
check("a reminder from Mine opens the Tasks page, not Javis Core",
  /var my = myTaskRef\(item\);\s*if \(my\) \{/.test(noti) && noti.indexOf("var my = myTaskRef(item);") < noti.indexOf('hoiCore("inbox", item.id)'));
check("it opens the task once the lazy Tasks page has its data", /nv\.ready\(\) && typeof nv\.openItem === "function"/.test(noti));

const strip = read("dashboard/background-strip.js");
check("a stalled job shows a warning triangle instead of the dot", /var mark = stall \? WARN_SVG/.test(strip));
check("the pop-up has a one-press switch for self-driving", /fetch\("\/kanban\/orchestration"/.test(strip) && /fd\.append\("mode", "auto"\)/.test(strip));
check("the pill keeps a short form for the countdown's chip", /class="bg-pill-short"/.test(strip));

const css = read("dashboard/style.css");
check("the pop-up drops down, no wider than 760px", /\.status-line \.bg-pop \{[^}]*top: calc\(100% \+ 4px\);[^}]*max-width: 760px/.test(css));
check("on a phone the notice covers the whole header row",
  /@media \(max-width: 860px\) \{[\s\S]*?\.status-notice \{\s*position: fixed;/.test(css));
const ccss = read("dashboard/console.css");
check("on a phone the header shows the status line between the menu and the bell",
  /\.hud-center-title \{ flex: 1 1 auto; min-width: 0; justify-content: flex-start; \}/.test(ccss) && !/\.hud-center-title \{ display: none; \}/.test(ccss));

check("the bell is an icon at every width, still named for screen readers",
  /@media \(min-width: 861px\) \{\s*\.notification-trigger-label \{ display: none; \}/.test(css)
  && /id="notificationTrigger"[^>]*aria-label="[^"]+" data-i18n-aria="top\.notifications"/.test(html));

// ---- words ----
const vi = JSON.parse(read("dashboard/i18n/vi.json"));
const en = JSON.parse(read("dashboard/i18n/en.json"));
const keys = ["sl.more", "sl.hide", "sl.left_min", "sl.left_now", "sl.appt_hint", "bgs.age_short_now", "bgs.age_short_min",
  "bgs.age_short_hour", "bgs.chip_mine_short", "bgs.short_run", "bgs.short_stall", "bgs.meta_stall", "bgs.open_short",
  "bgs.warn_short", "bgs.turn_on", "noti.read_all_mine", "noti.read_all_news", "noti.read_all_done_mine",
  "noti.read_all_done_news", "noti.read_all_left_news", "noti.read_all_left_mine"];
check("every word in both languages", keys.every((k) => vi[k] && en[k]), keys.filter((k) => !vi[k] || !en[k]));
check("counted words have a Vietnamese .one, so a single item never falls back to English",
  ["sl.more", "bgs.short_run", "bgs.short_stall", "noti.read_all_done_mine"].every((k) => vi[k + ".one"] && en[k + ".one"]));
check("no long dash in the new words", keys.every((k) => !/[–—]/.test(vi[k] + en[k])));

console.log("");
if (fails.length) { console.log("FAIL - test_status_line: " + fails.length); process.exit(1); }
console.log("OK - test_status_line: all pass");
