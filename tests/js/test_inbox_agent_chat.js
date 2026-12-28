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
  /var infoB = box\.querySelector\("\.ib-info-btn"\);\s*if \(infoB\) infoB\.onclick = function \(\) \{ openPanel\("info"\); \};/.test(vt) && /openPanel\("agent"\)/.test(vt) &&
  /if \(infoOpen\(\) && _infoTab === tab\) \{ setInfo\(false\); return; \}/.test(fn(CV, "  function openPanel(tab) {")));
check("the panel head holds the two tabs (only with a bot), then the close button",
  /tabBtn\("info", "user-round", t\("ib\.info"\)\) \+ tabBtn\("agent", "messages-square", t\("ib\.ag_tab"\)\)/.test(CV) &&
  /role="tab" data-tab="/.test(CV));
const pa = fn(CV, "  function paintAgentTab(p, c) {");
check("the agent tab is drawn once per chat and kept across the chat's 5-second redraws",
  /var kept = p\.querySelector\('\.ag-pane\[data-conv="' \+ c\.id \+ '"\]'\);/.test(pa) && /if \(kept\) \{ A\.refresh\(c\); return; \}/.test(pa));
check("a message sent from a reply card shows in the chat at once",
  /onSent: function \(\) \{ refreshChat\(\); \}/.test(pa) && !/onDraft/.test(pa));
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
check("a turn streams its stages, as Javis soạn", /\/agent-chat", \{ method: "POST", body: D\.fd\(\{ text: words, stream: "1",/.test(AG) &&
  /D\.readStream\(r,/.test(AG));
// ---- + and Stop (2026-11-30, third pass) ----
check("+ and its picker live in the box (iOS keeps a picker that is in the page), with the reply box's chips",
  AG.includes('class="s-btn-ghost ib-plus ag-plus"') && AG.includes('<input type="file" class="ag-plus-in" hidden multiple>') &&
  AG.includes('class="ib-files ag-files"') && /addFiles\(c, Array\.prototype\.slice\.call\(plusIn\.files/.test(AG));
check("files go to /upload and their staged paths ride with the message",
  /fetch\("\/upload", \{ method: "POST"/.test(AG) && /files: atts\.length \? JSON\.stringify\(atts\.map\(function \(a\) \{ return a\.path; \}\)\)/.test(AG));
check("a pasted picture joins the files", /ta\.onpaste = function \(e\)/.test(AG) && /addFiles\(c, items\)/.test(AG));
check("a file still uploading or failed holds the send back, never dropped silently",
  /\{ D\.toast\(t\("ib\.ag_att_wait"\)\); return; \}/.test(AG) && /\{ D\.toast\(t\("ib\.ag_att_failed"\)\); return; \}/.test(AG));
check("the owner's bubble shows the files it carried", /filesSentHtml\(m\.files\)/.test(AG));
const ps = fn(AG, "  function paintSend(id) {");
check("while the agent answers, Send turns into Stop (square, red) and calls the stop route",
  /D\.ic\("square"\)/.test(ps) && /classList\.toggle\("is-stop", stop\)/.test(ps) &&
  /if \(st\(c\.id\)\.busy && !hasDraft\(c\.id\)\) stop\(c\); else send\(c, ta\.value\);/.test(AG) && /agent-chat\/stop", \{ method: "POST" \}/.test(AG) &&
  /\.ib-v5 \.ib-cin \.ag-send\.is-stop \{ background: var\(--red\);/.test(CSS));
check("a stopped turn says so instead of showing an error", /b\.code === "stopped"/.test(AG) && /"ib\.ag_stopped"/.test(AG));
check("the + and Stop labels exist in both languages",
  ["ib.ag_stop", "ib.ag_stopping", "ib.ag_stopped", "ib.ag_att_wait", "ib.ag_att_failed", "ib.ag_att_max"].every((k) => vi[k] && en[k]));
check("explicit confirmation before sharing a rule with all customers",
  AG.includes('action === "save" && where === "all" && !window.confirm(t("ib.ag_confirm_all"))') &&
  vi["ib.ag_confirm_all"] && en["ib.ag_confirm_all"]);
check("reply card: Send to the customer and Copy; rule card: every customer or this one, Save, Dismiss, Undo",
  /agent-chat\/send/.test(AG) && !/agent-chat\/reply/.test(AG) && /agent-chat\/rule/.test(AG) && !/value="all" checked/.test(AG) && /value="one" checked/.test(AG) && /where: where \|\| "one"/.test(AG) &&
  /ag-undo/.test(AG) && /ag-copy/.test(AG));
check("the long explanation sits behind (i)", /J\.body\(D\.esc\(t\("ib\.ag_info"\)\)\)/.test(AG));
check("the panel says when the chat has no bot or the bot has no agent", /"ib\.ag_no_bot" : "ib\.ag_no_agent"/.test(AG));

check("the Javis Gate block stays last in the context block list (its label reads it from the end)",
  /const _KHOI_NGU_CANH = \[[^\]]*"\[CUSTOMER CHAT:", "\[GỬI QUA JAVIS GATE:"\];/.test(read("dashboard/app.js")));
check("Info lists this chat's own rules, each removed with its X",
  /'<div class="ib-sec ib-rules">/.test(CV) && /agent-chat\/rule", \{ method: "POST", body: fd\(\{ text: r\.text, action: "undo" \}\) \}\)/.test(CV));
// The reply card (2026-11-30, second pass): edited in place, sent from the card, then kept faded with a Sent mark.
const ph = fn(AG, "  function partHtml(part, i, mi, c) {");
const sc = fn(AG, "  async function sendCard(c, mi, pi, text, learn) {");
check("the reply card is edited in place, what is typed kept per card across redraws",
  /<textarea class="ag-q ag-edit"/.test(ph) && /s0\.edits\[k\] != null \? s0\.edits\[k\] : part\.text/.test(ph) &&
  /st\(c\.id\)\.edits\[part\.key\] = ed\.value;/.test(AG));
check("Send sends the words in the card with the card's key, not the agent's first version",
  /var words = ed \? ed\.value : part\.text;/.test(AG) &&
  /if \(b\.classList\.contains\("ag-sendc"\)\) sendCard\(c, mi, pi, words, !!\(lc && lc\.checked\)\);/.test(AG) &&
  /D\.fd\(\{ text: words, key: part\.key, learn: learn \? "1" : "" \}\)/.test(sc));
// "Bot học câu này" on the card (2026-12-13), as on the inbox's own draft.
check("the card has Bot học câu này, ticked by default, unticking kept per card across redraws",
  /'<label class="ag-learn" title="' \+ D\.esc\(t\("ib\.dr_learn_t"\)\)/.test(ph) && /\(learnOff \? "" : " checked"\)/.test(ph) &&
  /var learnOff = !!\(k && s0\.noLearn && s0\.noLearn\[k\]\);/.test(ph) && /st\(c\.id\)\.noLearn\[part\.key\] = true;/.test(AG) &&
  /\.ag-learn \{ display: inline-flex;[^}]*min-height: 44px; \}/.test(CSS));
check("after the send the notice says whether the bot learned it",
  /if \(learn\) said \+= " " \+ t\(d\.learned \? "ib\.ag_learned" : "ib\.ag_not_learned"\);/.test(sc) &&
  !!vi["ib.ag_learned"] && !!vi["ib.ag_not_learned"] && !!en["ib.ag_learned"] && !!en["ib.ag_not_learned"]);
check("the panel's (i) says the agent only reads and the bot learns only what is saved or ticked",
  vi["ib.ag_info"].includes("Agent chỉ đọc") && vi["ib.ag_info"].includes("Bot học câu này") &&
  vi["ib.ag_info"].includes("bot không tự học gì") && !vi["ib.ag_info"].includes("tự học từ những cuộc bàn") &&
  en["ib.ag_info"].includes("only reads") && en["ib.ag_info"].includes("Bot learns this"));
check("one send at a time; a refusal reloads the discussion",
  /if \(!part \|\| !part\.key \|\| !words \|\| s\.sending\) return;/.test(sc) && /load\(c\);/.test(sc));
check("once sent the card stays, faded, with the words that went out and a Sent mark",
  /'<div class="ag-card ag-reply sent"/.test(ph) && /part\.sent_text \|\| part\.text/.test(ph) && /"ib\.ag_sent"\)\) \+/.test(ph) &&
  /\.ag-reply\.sent \{ opacity: \.62;/.test(CSS) && /q\.state = "sent"; q\.sent_text = d\.sent_text;/.test(sc));
check("on a comment thread the card says its Send replies publicly under the comment",
  /isPublic: function \(x\) \{ return isComment\(x\); \}/.test(pa) && /pub \? "ib\.ag_send_pub" : "ib\.ag_send"/.test(ph) &&
  /pub \? "ib\.ag_sent_pub" : "ib\.ag_sent"/.test(ph) && vi["ib.ag_send_pub"] === "Trả lời công khai" && !!en["ib.ag_sent_pub"]);
check("a card being edited keeps its caret when the list is drawn again",
  /back\.focus\(\{ preventScroll: true \}\); back\.setSelectionRange\(edAt\[0\], edAt\[1\]\);/.test(fn(AG, "  function paintMsgs(id) {")));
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
// "Message privately" with no private chat yet (2026-11-30, second pass): the chat pane becomes that private chat, apart
// from the comment thread, and says nothing was sent privately yet; no line over the comment's reply box any more.
const pvh = fn(CV, "  function privateViewHtml(c, p) {");
check("Message privately with no private chat yet turns the pane into that private chat, not a line over the reply box",
  /box\.innerHTML = pv \? privateViewHtml\(c, pv\) \+ veCompose\(c\) :/.test(vt) && /var pv = privOn\(c\);/.test(vt) &&
  /\(priv \? "" : cmtTargetHtml\(c, rep\)\)/.test(CV) && !/ht-cmt-target' \+ \(priv/.test(CV));
check("the private chat view says plainly that nothing was sent privately, by the owner or the A.I.",
  /t\("ht\.priv_none", \{ name: name \}\)/.test(pvh) && /t\("ht\.priv_none_d"\)/.test(pvh) &&
  /cả từ bạn lẫn A\.I\./.test(vi["ht.priv_none_d"] || "") && /the A\.I\./.test(en["ht.priv_none_d"] || ""));
check("it names the person, the network and the comment it answers, with the (i) on how private messages work",
  /chipOf\(dm\)/.test(pvh) && /t\("ht\.priv_from", \{ name: name \}\)/.test(pvh) && /infoBody\(esc\(t\("ht\.priv_how"\)\)\)/.test(pvh));
check("its back arrow returns to the comment thread (on every width), not out of the chat",
  /\.ht-back"\)\.onclick = pv \? closePrivate : dongThread;/.test(vt) &&
  /\.ib-v5 \.ht-priv-head \.ht-back \{ display: inline-flex;/.test(read("dashboard/inbox-compact.css")) &&
  /_privFor = null;\s*_dauVetTin = "";\s*veThread\(\);/.test(fn(CV, "  function closePrivate() {")));
check("opening another chat or going back to the list closes it",
  /_privFor = null; _cmtReply = null; _msheet = false; dropMic\(\); \}/.test(fn(CV, "  async function mo(id) {")) &&
  /_infoN = false; _msheet = false; _privFor = null; _cmtReply = null;/.test(fn(CV, "  function dongThread() {")));
check("the private chat view never shows the thread's comments: new ones wait, older ones are not loaded into it",
  /if \(moi\.length && !privOn\(_conv\)\) chenTin\(moi\);/.test(CV) &&
  /if \(_chon !== id \|\| privOn\(_conv\)\) \{ _dangTaiCu = false; return; \}/.test(fn(CV, "  async function taiCu() {")));
check("the public answer box and each private message box keep their own words: switching never carries them over",
  /data-box="' \+ esc\(boxKeyOf\(c\)\) \+ '"/.test(CV) &&
  /function boxKeyOf\(c\) \{ var p = privOn\(c\); return \(c && c\.id\) \+ \(p \? ":priv:" \+ p\.cid : ":pub"\); \}/.test(CV) &&
  /if \(keyCu !== keyMoi\) \{/.test(vt) && /if \(keyCu\) \{ if \(nhapDo\) _boxText\[keyCu\] = nhapDo; else delete _boxText\[keyCu\]; \}/.test(vt) &&
  /nhapDo = _boxText\[keyMoi\] \|\| "";/.test(vt));
check("a chat's typed words stay with that chat: another chat or the list keeps them for its return",
  /stashBox\(\);\s*var th = _host\.querySelector\("\.ht-thread"\);/.test(fn(CV, "  async function mo(id) {")) &&
  /stashBox\(\);\s*var th = _host\.querySelector\("\.ht-thread"\);/.test(fn(CV, "  function dongThread() {")));
check("switching between the comment and its private view stops a recording, so dictated words stay in their box",
  /dropMic\(\);\s*_privFor = null;/.test(fn(CV, "  function closePrivate() {")) &&
  /dropMic\(\);\s*_cmtReply = null;\s*_privFor = \{/.test(fn(CV, "  async function cmtPrivate(c, mid) {")));
const gs = fn(CV, "  async function gui(c) {");
check("words that went out leave their box even if the owner left while they were sending (no second send on return)",
  /var boxKey = ta\.getAttribute\("data-box"\) \|\| "";/.test(gs) && /clearSent\(boxKey, txt\);\s*ta\.value = "";/.test(gs) &&
  /clearSent\(boxKey, txt\);\s*txt = ""; ta\.value = "";/.test(gs) &&
  /if \(String\(_boxText\[key\] \|\| ""\)\.trim\(\) === w\) delete _boxText\[key\];/.test(fn(CV, "  function clearSent(key, sent) {")));
check("answer now: a failed send's words go back to that chat's box, never to a box shown meanwhile",
  /var boxAt = boxKeyOf\(c\);/.test(fn(CV, "  async function askNow(c) {")) &&
  /if \(ta && ta\.getAttribute\("data-box"\) === boxAt\) ta\.value = d\.text; else _boxText\[boxAt\] = String\(d\.text\);/.test(CV));
const air = fn(CV, "  async function aiReply(c, lenh, kind) {");
check("the A.I.'s words go to the box it was asked from; another box showing meanwhile is never filled or cleared",
  /var boxAt = boxKeyOf\(c\);/.test(air) && /var same = !!\(ta && ta\.getAttribute\("data-box"\) === boxAt\);/.test(air) &&
  /else if \(kind === "ask"\) _boxText\[boxAt\] = String\(d\.text \|\| ""\);/.test(air) && /if \(same\) ta\.value = "";/.test(air) &&
  !/if \(ta\) ta\.value = "";/.test(air));
check("an older private message written into the thread is one line that opens the private chat",
  /data-cmt-open="/.test(rm) && !/'<div class="ht-priv"/.test(CV));

// ---- sending more while the agent answers (2026-12-06, the main chat's rule) ----
check("words or a file in the box turn Stop back into Send while the agent answers; an empty box brings Stop back",
  /var more = !!s\.busy && !s\.stopping && \(hasDraft\(id\) \|\| dictOn\(id\)\);/.test(ps) && /var stop = !!s\.busy && !more/.test(ps) &&
  /"ib\.ag_steer_send"/.test(ps) && /if \(s\.busy\) paintSend\(c\.id\);/.test(AG) && /paintSend\(id\);\n  \}/.test(fn(AG, "  function paintAtts(id) {")));
const sd = fn(AG, "  async function send(c, text, follow, spoken) {");
check("Send while the agent answers goes to the work in progress, not a second turn",
  /if \(s\.busy && !follow\) \{ steer\(c, text, spoken\); return; \}/.test(sd) &&
  /fetch\("\/conversations\/" \+ c\.id \+ "\/agent-chat\/steer"/.test(fn(AG, "  async function steer(c, text, spoken) {")));
check("its bubble says what became of it: read, run next, being done, or dropped by Stop",
  /ev\.type === "steer_read" \|\| ev\.type === "steer_turn"/.test(sd) && /steerState\(s, b\.dropped, "dropped"\);/.test(sd) &&
  /'<div class="ag-steer-note">'/.test(AG) && /\.ag-steer-note \{/.test(CSS));
check("an answer the server gives before running what was sent meanwhile is drawn above those messages",
  /if \(ev\.type === "answer" && ev\.body && ev\.body\.message\) \{ placeAnswer\(s, ev\.body\.message\);/.test(sd) &&
  /\["sent", "live", "after", "now"\]\.indexOf\(m\.steer\.state\) < 0/.test(fn(AG, "  function placeAnswer(s, msg) {")));
check("sent in the moment the answer ended: it goes next as its own message, never lost",
  /s\.later\.push\(m\);/.test(AG) && /send\(c, later\.map\(function \(m\) \{ return m\.steer\.body; \}\)\.join\("\\n\\n"\), later\);/.test(sd));
const sk = ["ib.ag_steer_send", "ib.ag_steer_sent", "ib.ag_steer_live", "ib.ag_steer_after", "ib.ag_steer_read", "ib.ag_steer_turn",
  "ib.ag_steer_dropped", "ib.ag_steer_failed"];
check("the send-more words in both languages", sk.every((k) => vi[k] && en[k]), sk.filter((k) => !vi[k] || !en[k]).join(","));

// ---- typing (2026-12-06: the box lagged) ----
check("typing measures nothing per key: CSS field-sizing where the browser has it, one read per frame elsewhere",
  /CSS\.supports\("field-sizing", "content"\)/.test(AG) && /ta\.oninput = function \(\) \{ s\.typed = ta\.value; growTyping\(ta\);/.test(AG) &&
  /@supports \(field-sizing: content\) \{ \.ag-compose \.ib-cin textarea \{ field-sizing: content; \} \}/.test(CSS));
check("the panel is its own layout island, so a keystroke never lays out the inbox beside it",
  /\.ag-pane \{[^}]*contain: strict;/.test(CSS));

// ---- model and effort of this discussion (2026-12-06, the main chat's chips) ----
check("two chips under the box open the main chat's own model list and effort slider, not a copy of them",
  /'<div class="ag-modes" hidden>'/.test(AG) && /window\.JavisModelList\.render\(o\)/.test(fn(AG, "  function openModel(c) {")) &&
  /E\.mount\(body, \{/.test(fn(AG, "  function openEffort(c) {")) && /\.ag-modes \{/.test(CSS));
const sm = fn(AG, "  async function setMode(c, change) {");
check("a pick goes to this discussion only, and an empty pick follows the agent again",
  /"\/conversations\/" \+ c\.id \+ "\/agent-chat\/mode"/.test(sm) && /back\.push\("model"\)/.test(sm) &&
  /back\.push\("effort"\)/.test(sm) && /body\.follow = back\.join\(","\)/.test(sm));
check("the slider saves the level it rests on, not every stop it passes while dragged",
  /me\.timer = setTimeout\(me\.flush, 350\);/.test(fn(AG, "  function openEffort(c) {")));
check("the chips read 16px in the panel (the search box too: an iPhone zooms into a smaller one)",
  /\.ag-mode \{[^}]*font-size: 16px;/.test(CSS) && /\.ag-modes \.mb-item, \.ag-modes \.mb-search, \.ag-modes \.mb-follow \{ font-size: 16px; \}/.test(CSS));
const mk = ["ib.ag_mode_model", "ib.ag_mode_eff", "ib.ag_mode_model_agent", "ib.ag_mode_model_own", "ib.ag_mode_eff_agent",
  "ib.ag_mode_eff_own", "ib.ag_mode_follow", "ib.ag_mode_follow_eff", "ib.ag_mode_failed"];
check("the chip words in both languages", mk.every((k) => vi[k] && en[k]), mk.filter((k) => !vi[k] || !en[k]).join(","));

// ---- a call with the agent (2026-12-06) ----
const APP = read("dashboard/app.js");
const cs = fn(AG, "  function callStart(c) {");
check("Call talks hands-free with the agent: the owner's own voice settings, the main chat's call ended first",
  /'<button type="button" class="ag-mode ag-call"/.test(AG) && /new Voice\(\{/.test(cs) && /if \(main\) \{ try \{ main\.click\(\); \}/.test(cs) &&
  /window\.JavisVoiceMode\.voice/.test(cs) && /window\.JavisVoiceMode = \{ refresh: napCaiDatGiong, get: \(\) => voiceMode, voice \};/.test(APP));
check("the mic opens inside the tap (an iPhone allows it only there), the screen stays awake",
  /v\.startListening\(false\);/.test(cs) && /JavisScreenAwake\.hold\(\)/.test(cs));
check("a finished sentence is sent as the owner's message, and while the agent works it reaches the work in progress",
  /send\(callConv\(me\.id\), words, null, true\);/.test(cs) && /if \(s\.busy && !follow\) \{ steer\(c, text, spoken\); return; \}/.test(AG));
check("a spoken message leaves what is typed in the box and the waiting files alone",
  /if \(!follow && !spoken\) \{/.test(fn(AG, "  async function send(c, text, follow, spoken) {")) &&
  /var atts = spoken \? \[\] :/.test(fn(AG, "  async function steer(c, text, spoken) {")));
check("the answer is read aloud (proposed messages and rules said as such), a failure is said too, then it listens again",
  /callAnswer\(s\.id, msg\);/.test(fn(AG, "  function placeAnswer(s, msg) {")) && /callAnswer\(c\.id, null, s\.err\);/.test(AG) &&
  /"ib\.ag_call_reply"/.test(fn(AG, "  function spokenOf(msg) {")) && /listenSoon\(me, 250\);/.test(cs));
check("one mic at a time: a call in the main chat ends this one first (capture phase), leaving the panel hangs up",
  /document\.addEventListener\("click", function \(e\) \{\s*if \(CALL && [^}]*closest\("#voiceBtn"\)\) callEnd\(\);\s*\}, true\);/.test(AG) &&
  /classList\.contains\("in-call"\)/.test(fn(AG, "  function mainCallBtn() {")) && /if \(me\.gone >= 2\) \{ callEnd\(\); return; \}/.test(cs));
check("app.js, loaded when the app opens, only exposes its voice: no call code there", !/JavisMainVoice|javis:main-call/.test(APP + AG));
check("the call bar is the main chat's, readable at 16px, wrapping on a phone instead of cutting its status",
  /'<div class="call-bar ag-callbar" hidden><\/div>/.test(AG) && /\.ag-callbar \{[^}]*font-size: 16px;[^}]*flex-wrap: wrap;/.test(CSS));
const ck = ["ib.ag_call", "ib.ag_call_title", "ib.ag_call_thinking", "ib.ag_call_speaking", "ib.ag_call_cut", "ib.ag_call_reply",
  "ib.ag_call_rule", "ib.ag_call_err", "ib.ag_call_unsupported", "ib.ag_call_mic", "ib.ag_call_busy_mic"];
check("the call words in both languages", ck.every((k) => vi[k] && en[k]), ck.filter((k) => !vi[k] || !en[k]).join(","));

// ---- words ----
const keys = ["ib.ag_tab", "ib.ag_open", "ib.ag_info", "ib.ag_send", "ib.ag_sent", "ib.ag_sent_took", "ib.ag_edit", "ib.ag_save", "ib.ag_all", "ib.ag_one", "ht.cmt_reply",
  "ht.cmt_priv_to", "ht.cmt_priv_open", "ags.where_customers", "ht.priv_back", "ht.priv_from", "ht.priv_none", "ht.priv_none_d"];
check("every new label in both languages", keys.every((k) => vi[k] && en[k]), keys.filter((k) => !vi[k] || !en[k]).join(","));
check("the agent tab and the card's Send are named as approved", vi["ib.ag_tab"] === "Bàn với Agent" && vi["ib.ag_send"] === "Gửi khách" &&
  vi["ib.ag_sent"] === "Đã gửi khách" && !vi["ib.ag_use"] && !en["ib.ag_use"]);

console.log(fails ? "\nFAIL - test_inbox_agent_chat: " + fails : "\nOK - test_inbox_agent_chat: all pass");
process.exit(fails ? 1 : 0);
