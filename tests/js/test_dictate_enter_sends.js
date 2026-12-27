/* Enter while dictating stops and sends in one press (owner 2026-11-05), in the main chat, the customer inbox and the
   Team chat. Before, pressing the mic left the focus on the page (the main chat hides the mic while recording, the
   inbox redraws it), so Enter landed on <body> and did nothing: stop had to be pressed first.

       node tests/js/test_dictate_enter_sends.js
*/
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = f => fs.readFileSync(path.join(ROOT, f), "utf8");
const fails = [];
function check(name, cond) { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); }

// ───────────── main chat: which focused element turns Enter into "stop and send" ─────────────
const CD = require(path.join(ROOT, "dashboard/composer-dictate.js"));
const inCard = new Set();
const card = { contains: el => inCard.has(el) };
const el = (tagName, id, inside) => { const e = { tagName, id: id || "" }; if (inside) inCard.add(e); return e; };
const own = { input: el("TEXTAREA", "chatInput", true), cancel: el("BUTTON", "dictCancel", true), stop: el("BUTTON", "dictStop", true) };

check("Enter in the text box sends", CD.enterSendsFrom(own.input, own, card) === true);
check("Enter with the focus on the page (mic hidden while recording) sends",
  CD.enterSendsFrom(el("BODY"), own, card) === true && CD.enterSendsFrom(el("HTML"), own, card) === true);
check("Enter with no target at all sends", CD.enterSendsFrom(null, own, card) === true);
check("Enter on the mic or the send button of the composer sends",
  CD.enterSendsFrom(el("BUTTON", "dictBtn", true), own, card) === true
  && CD.enterSendsFrom(el("BUTTON", "sendBtn", true), own, card) === true);
check("X and stop reached with Tab keep their own meaning",
  CD.enterSendsFrom(own.cancel, own, card) === false
  && CD.enterSendsFrom(own.stop, own, card) === false);
check("another field elsewhere on the page keeps its Enter",
  CD.enterSendsFrom(el("INPUT", "searchBox"), own, card) === false
  && CD.enterSendsFrom(el("BUTTON", "navLink"), own, card) === false);

const cdSrc = read("dashboard/composer-dictate.js");
check("the keydown listener uses enterSendsFrom, not only the text box",
  /enterSendsFrom\(e\.target, \{ input: input\(\), cancel: part\("cancel"\), stop: part\("stop"\) \}, host\)/.test(cdSrc)
  && !/sends && e\.target === \$\("chatInput"\)/.test(cdSrc));
check("Enter still follows the phone rule (JavisActs.enterSends)", /JavisActs\.enterSends\(e, false\)/.test(cdSrc));

// ───────────── customer inbox, team chat, agent discussion: the same listener (test_dictate_same_bar.js runs it) ─────────────
check("one listener on the window serves the box recording now, whichever screen it is on",
  /window\.addEventListener\("keydown", function \(e\) \{ if \(current\) current\.onKey\(e\); \}, true\);/.test(cdSrc));
const conv = read("dashboard/conversations.js"), teams = read("dashboard/teams.js"), agent = read("dashboard/inbox-agent-chat.js");
check("inbox: send while recording waits for the last words, then the real send runs",
  /if \(dictOn\(c\)\) \{ _dict\.sendNow\(\); return; \}/.test(conv) && /send: function \(\) \{ gui\(_conv\); \}/.test(conv));
check("team: send while recording stops and waits instead of sending a half-heard sentence",
  /if \(dict && dict\.on\(\)\) \{ dict\.sendNow\(\); return; \}/.test(teams) && /send: function \(\) \{ send\(\); \}/.test(teams));
check("agent discussion: the same",
  /if \(dictOn\(c\.id\)\) dict\.sendNow\(\);/.test(agent) && /send: function \(id\) \{[^\n]*send\(cv, b\.value\); \}/.test(agent));

if (fails.length) { console.log("\n" + fails.length + " failed"); process.exit(1); }
console.log("\nall ok");
