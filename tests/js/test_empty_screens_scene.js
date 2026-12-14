/* The mountain scene behind the other empty starting screens (2026-12-13).

       node tests/js/test_empty_screens_scene.js

   Owner: every empty starting screen gets the backdrop of a new chat: a partner chat before its first message, the Team
   page with no team, no team picked or an empty team chat, and the Chatbot page with no conversation open. The Javis
   screen keeps its neural network. It is a backdrop only, painted as background layers of panes that had none, so
   nothing is added to the page, nothing moves and nothing is restacked. */
const fs = require("fs");
const path = require("path");

const R = (f) => fs.readFileSync(path.join(__dirname, "..", "..", f), "utf8");
const CSS = R("dashboard/console.css");

const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  -> " + JSON.stringify(extra)));
  if (!cond) fails.push(name);
}

const start = CSS.indexOf("/* ===== The same scene behind the other empty starting screens");
check("console.css has the block", start > 0);
const part = (start > 0 ? CSS.slice(start) : "").replace(/\/\*[\s\S]*?\*\//g, "");
const rules = [];
part.replace(/([^{}]+)\{([^{}]*)\}/g, (m, sel, body) => { rules.push({ sel: sel.replace(/@media[^{]*\{/, "").trim().replace(/\s+/g, " "), body: body.trim() }); return m; });
check("there are rules to judge", rules.length >= 4, rules.length);   // 2026-12-14: the keyboard rule is gone, see the end

// ---- where it shows ---------------------------------------------------------------------------------------------
const PARTNER = ".ws-main:not(.edit-on):not(.onboard-on):has(> .ws-slot > #chatArea:empty)";
const TEAM_CHAT = ".tm-chat:not(.edit-on):has(> .tm-msgs > .tm-empty-chat)";
const TEAM_NONE = ".tm-page:has(> .tm-list .tm-guide) > .tm-chat:not(.edit-on)";
const CHATBOT = ".ht-wrap .ht-thread:has(> .ht-thread-empty)";
const paints = rules.filter(r => /^background:/.test(r.body) && !/^background: none;$/.test(r.body));
const painted = paints.map(r => r.sel).join(", ");
for (const [name, sel] of [["a partner chat with no message", PARTNER], ["a team chat with no message, or no team picked", TEAM_CHAT],
  ["the Team page with no team", TEAM_NONE], ["the Chatbot page with no conversation open", CHATBOT]])
  check("shows behind " + name, painted.indexOf(sel) >= 0, painted);
check("every screen waits for its empty state", rules.every(r => /:has\(/.test(r.sel)), rules.filter(r => !/:has\(/.test(r.sel)).map(r => r.sel));
check("never on the Javis screen or the Chat page from here", !/\.hud\b|#graph|\.chatpage|\.chat-hello/.test(part));
check("off while a file is edited beside the chat, and during a partner's first-run guide",
  paints.every(r => r.sel.split(", ").every(s => /\.ht-thread/.test(s) || /:not\(\.edit-on\)/.test(s))) && PARTNER.indexOf(":not(.onboard-on)") > 0);

// The markers these selectors lean on are still what the pages draw.
check("teams.js still marks an empty chat and the first-team guide", /tm-empty tm-empty-chat/.test(R("dashboard/teams.js")) && /class="tm-guide"/.test(R("dashboard/teams.js")));
check("conversations.js still marks the empty thread", /ht-empty ht-thread-empty/.test(R("dashboard/conversations.js")));
check("the partner chat still sits in .ws-slot", /class="ws-slot" id="wsSlot"/.test(R("dashboard/workspace.js")));
check("inbox-v5.css still clears the Chatbot pane, which is why .ht-wrap leads that selector",
  /\.ib-v5 \.ht-thread \{[^}]*background: none/.test(R("dashboard/inbox-v5.css")));

// ---- a backdrop only --------------------------------------------------------------------------------------------
const props = new Set();
rules.forEach(r => r.body.split(";").map(d => d.split(":")[0].trim()).filter(Boolean).forEach(p => props.add(p)));
check("only background properties are set: nothing moves or restacks", [...props].every(p => /^background(-size|-position)?$/.test(p)), [...props]);
check("no extra element is drawn", !/::before|::after/.test(part));

// ---- one copy of the pictures ------------------------------------------------------------------------------------
const count = (re) => (CSS.match(re) || []).length;
check("each picture file is fetched from one place in the stylesheet (the stars once more for the Chat page's own layer)",
  count(/url\(\/static\/chat-scene-dark\.svg/g) === 1 && count(/url\(\/static\/chat-scene-light\.svg/g) === 1 && count(/url\(\/static\/chat-stars\.svg/g) === 2);
check("the sun and the moon are written once each", count(/data:image\/svg\+xml,%3Csvg xmlns='http:\/\/www\.w3\.org\/2000\/svg' viewBox='0 0 100 100'/g) === 2);
check("the light theme has a sun and no stars", /:root\[data-theme="light"\] \{ --scene-hills: url\(\/static\/chat-scene-light\.svg\?v=\d+\); --scene-stars: none;/.test(CSS));
check("every painted screen uses the shared pictures", paints.every(r => /var\(--scene-hills\)/.test(r.body) && /var\(--scene-sun\)/.test(r.body) && /var\(--scene-stars\)/.test(r.body)));

// ---- the composer stays readable ---------------------------------------------------------------------------------
const withComposer = paints.find(r => r.sel.indexOf(PARTNER) >= 0);
check("above a composer the hills fade into the page colour first", !!withComposer && /^background: linear-gradient\(transparent \d+%, var\(--bg\) \d+%\)/.test(withComposer.body));
check("a narrow pane crops the scene instead of squeezing it", paints.every(r => /max\(100%, 1100px\)/.test(r.body)));

// ---- it steps aside -----------------------------------------------------------------------------------------------
// 2026-12-14 (owner): the picture stays while the first message is typed on a phone and goes only once it is sent, so
// the keyboard no longer clears it (it did the day before). A short window without the keyboard still does.
const none = rules.filter(r => /^background: none;$/.test(r.body));
check("the phone keyboard no longer takes the picture away", !none.some(r => /body\.kb-open /.test(r.sel)), none.map(r => r.sel));
const short = none[0];
check("a short window takes it away everywhere, with selectors as strong as the ones that paint",
  none.length === 1 && [PARTNER, TEAM_CHAT, TEAM_NONE, CHATBOT].every(s => short.sel.indexOf(s) >= 0) && /@media \(max-height: 560px\)/.test(part), short && short.sel);
check("where one can type, the short-window rule stands down while the keyboard is up (a phone's window is short then)",
  !!short && short.sel.indexOf("body:not(.kb-open) " + PARTNER) >= 0 && short.sel.indexOf("body:not(.kb-open) " + TEAM_CHAT) >= 0);

if (fails.length) { console.log("\nFAILED: " + fails.length); process.exit(1); }
console.log("\nALL PASS");
