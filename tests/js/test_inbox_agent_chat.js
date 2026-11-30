// "Bàn với Agent" and the comment-thread fixes on the Conversations page (owner, 2026-11-30).
//
//   node tests/js/test_inbox_agent_chat.js
//
// The approved mockup: tabs "Thông tin | Bàn với Agent" where the panel title was, a quick button in the chat head, a
// wider panel for the agent tab, reply and rule cards whose buttons the owner presses. Comment threads: the customer's
// name on every comment, Reply and Message privately under each one, a private message living in the private chat.
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const CV = read("dashboard/conversations.js");
const AG = read("dashboard/inbox-agent-chat.js");
const CSS = read("dashboard/inbox-v5.css");
const HTML = read("dashboard/index.html");
const LIST = read("dashboard/chat-list.js");
const vi = JSON.parse(read("dashboard/i18n/vi.json"));
const en = JSON.parse(read("dashboard/i18n/en.json"));

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra ? "  [" + extra + "]" : ""));
  if (!ok) fails++;
}
const fn = (src, head) => { const i = src.indexOf(head); return i < 0 ? "" : src.slice(i, src.indexOf("\n  }\n", i) + 4); };

// ---- loading ----
const lazy = HTML.indexOf('"/static/inbox-agent-chat.js'), conv = HTML.indexOf('"/static/conversations.js');
check("the agent tab's file loads with the Conversations page, before conversations.js", lazy > 0 && lazy < conv);

// ---- the head and the panel ----
const vt = CV.slice(CV.indexOf("  function veThread() {"), CV.indexOf("  // The phone's \"who replies\" sheet"));
check("a quick button in the chat head, only when the chat has a bot, with a spoken label",
  /\(c\.bot_id \? '<button type="button" class="s-btn-ghost ib-agent-btn" aria-expanded="'/.test(vt) &&
  /aria-label="' \+ esc\(window\.t\("ib\.ag_open"\)\)/.test(vt));
check("Info and the quick button each open their own tab; the button of the tab showing closes the panel",
  /\.ib-info-btn"\)\.onclick = function \(\) \{ openPanel\("info"\); \};/.test(vt) && /openPanel\("agent"\)/.test(vt) &&
  /if \(infoOpen\(\) && _infoTab === tab\) \{ setInfo\(false\); return; \}/.test(fn(CV, "  function openPanel(tab) {")));
check("the panel head holds the two tabs (only with a bot), then the close button",
  /tabBtn\("info", "user-round", t\("ib\.info"\)\) \+ tabBtn\("agent", "messages-square", t\("ib\.ag_tab"\)\)/.test(CV) &&
  /role="tab" data-tab="/.test(CV));
const pa = fn(CV, "  function paintAgentTab(p, c) {");
check("the agent tab is drawn once per chat and kept across the chat's 5-second redraws",
  /var kept = p\.querySelector\('\.ag-pane\[data-conv="' \+ c\.id \+ '"\]'\);/.test(pa) && /if \(kept\) \{ A\.refresh\(c\); return; \}/.test(pa));
check("a proposed message becomes the chat's waiting draft, and a narrow screen shows the chat again",
  /onDraft: function \(\) \{ if \(narrow\(\)\) setInfo\(false\); refreshChat\(\); \}/.test(pa));
check("other ways into Info (tags, the phone's sheet) open the Info tab",
  /_tagErr = ""; _infoTab = "info"; setInfo\(true\);/.test(CV) && /ib-mso-info"\)\) \{ _infoTab = "info"; setInfo\(true\); \}/.test(CV));
check("the agent tab is wider", /\.ib-v5 \.ht-info\.ag-on \{ width: 420px;/.test(CSS));

// ---- the agent module ----
check("its box is the shared reply box: list continuation (chat-list.js) covers it", AG.includes('<div class="ib-cin">') &&
  AG.includes("<textarea") && LIST.includes(".ib-cin textarea"));
check("Enter follows the main chat (JavisActs.enterSends), the mic goes through JavisDictate",
  /A\.enterSends\(e, composing\(\)\)/.test(AG) && /window\.JavisDictate/.test(AG));
check("no robot icon in the inbox: the agent's own icon or the A.I. sparkles", !/ic\("bot"\)/.test(AG) && /"sparkles"/.test(AG));
const face = fn(AG, "  function agentFace(id, size) {");
check("the head and every answer show the agent's own face (JavisAvatar, its slug and avatar), not the bot's icon first",
  /A\.html\(\{ slug: a\.slug, avatar: a\.avatar \|\| undefined \}, size, "idle"\)/.test(face) &&
  face.indexOf("A.html(") < face.indexOf("bot_icon") && /agentFace\(c\.id, 38\)/.test(AG) && /agentFace\(c\.id, 24\)/.test(AG) &&
  /agentFace\(s\.id, 24\)/.test(AG));
check("the face fills its box without the tinted tile; small faces stand still",
  /\.ag-ava\.is-face \{ background: none;/.test(CSS) && /\.ag-ava\.is-face \.agent-avatar svg \{ width: 100%; height: 100%; \}/.test(CSS) &&
  /\.ag-ava\.sm\.is-face \.aa-eyes \{ animation: none; \}/.test(CSS));
check("every opening of the tab reads the agent again, so a face changed on the Partners page shows without a reload",
  /if \(!s\.loading\) load\(c\);/.test(fn(AG, "  function mount(box, c, deps) {")) && !/if \(!s\.loaded && !s\.loading\) load\(c\);/.test(AG));
check("the 5-second redraw keeps an unchanged head, and the running turn's tick only updates its words",
  /if \(h\._drawn !== html\) \{ h\._drawn = html; h\.innerHTML = html; \}/.test(AG) &&
  /stage\.textContent = workStage\(s\);/.test(fn(AG, "  function paintWork(id) {")));
check("a turn streams its stages, as Javis soạn", /\/agent-chat", \{ method: "POST", body: D\.fd\(\{ text: words, stream: "1" \}\)/.test(AG) &&
  /D\.readStream\(r,/.test(AG));
check("reply card: Put in the reply box and Copy; rule card: every customer or this one, Save, Dismiss, Undo",
  /agent-chat\/reply/.test(AG) && /agent-chat\/rule/.test(AG) && /value="all" checked/.test(AG) && /value="one"/.test(AG) &&
  /ag-undo/.test(AG) && /ag-copy/.test(AG));
check("the long explanation sits behind (i)", /J\.body\(D\.esc\(t\("ib\.ag_info"\)\)\)/.test(AG));
check("the panel says when the chat has no bot or the bot has no agent", /"ib\.ag_no_bot" : "ib\.ag_no_agent"/.test(AG));

check("the Javis Gate block stays last in the context block list (its label reads it from the end)",
  /const _KHOI_NGU_CANH = \[[^\]]*"\[CUSTOMER CHAT:", "\[GỬI QUA JAVIS GATE:"\];/.test(read("dashboard/app.js")));
check("Info lists this chat's own rules, each removed with its X",
  /'<div class="ib-sec ib-rules">/.test(CV) && /agent-chat\/rule", \{ method: "POST", body: fd\(\{ text: r\.text, action: "undo" \}\) \}\)/.test(CV));
check("the head counts at most the 30 messages a turn carries", /Math\.min\(Number\(c\.message_count\) \|\| 0, 30\)/.test(AG));

// ---- comment threads ----
const rm = fn(CV, "  function renderMessage(t) {");
check("a comment thread names who wrote each comment", /var cmtThread = !!\(_conv && isComment\(_conv\)\);/.test(rm) &&
  /_conv\.chat_type !== "group" && !cmtThread\) who = "";/.test(rm));
check("Reply and Message privately under every customer comment", /cmtThread && side === "khach" \? cmtActsHtml\(t\)/.test(rm) &&
  /data-cmt-reply="/.test(CV) && /data-cmt-priv="/.test(CV));
check("Reply sends with the comment it answers",
  /fd\(rep \? \{ text: txt, reply_to: rep\.mid \} : \{ text: txt \}\)/.test(CV));
check("Message privately opens the private chat when there is one, else starts it there",
  /\/private-chat\?comment_id=/.test(CV) && /if \(d && d\.dm_conversation_id\) \{ await mo\(d\.dm_conversation_id\); return; \}/.test(CV) &&
  /comment_id: priv\.cid/.test(CV) && /await mo\(openDm\);/.test(CV));
check("an older private message written into the thread is one line that opens the private chat",
  /data-cmt-open="/.test(rm) && !/'<div class="ht-priv"/.test(CV));

// ---- words ----
const keys = ["ib.ag_tab", "ib.ag_open", "ib.ag_info", "ib.ag_use", "ib.ag_save", "ib.ag_all", "ib.ag_one", "ht.cmt_reply",
  "ht.cmt_priv_to", "ht.cmt_priv_open", "ags.where_customers"];
check("every new label in both languages", keys.every((k) => vi[k] && en[k]), keys.filter((k) => !vi[k] || !en[k]).join(","));
check("the agent tab is named as approved", vi["ib.ag_tab"] === "Bàn với Agent" && vi["ib.ag_use"] === "Đưa vào ô trả lời");

console.log(fails ? "\nFAIL - test_inbox_agent_chat: " + fails : "\nOK - test_inbox_agent_chat: all pass");
process.exit(fails ? 1 : 0);
