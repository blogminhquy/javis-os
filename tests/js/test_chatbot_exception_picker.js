/* Per-chat exceptions of the bot form: nothing pre-picked, nothing added or removed by a stray tap.

       node tests/js/test_chatbot_exception_picker.js

   Owner decided 28/11/2026: rebuild the exceptions so nobody is picked by mistake, with an easier search. The old
   section was a <select> that always showed its first chat next to an Add button: it read as already
   picked, so one press of Add added the wrong person. Now (the 21/11 anti-misclick pattern of the repo picker):
     - "Add a chat" opens a search; nothing is listed or picked before that;
     - each result is a button with a +, one tap adds it and the search closes;
     - a saved row does nothing on tap, only its X removes it;
     - the search box is type="text" (type="search" draws a second X next to ours);
     - (2026-12-09) each row shows the chat's id under the name and the search finds a chat by its id, since
       two people can share a display name while the exception matches the id. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const CB = fs.readFileSync(path.join(ROOT, "dashboard", "chatbots.js"), "utf8");
const CSS = fs.readFileSync(path.join(ROOT, "dashboard", "style.css"), "utf8");
const VI = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const EN = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));

const fails = [];
const check = (name, cond) => { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); };
const between = (src, a, b) => { const i = src.indexOf(a); const j = src.indexOf(b, i + 1); return i < 0 || j < 0 ? "" : src.slice(i, j); };

// The section's markup and its code.
const HTML = between(CB, "// 6. Per-chat exceptions", "// No language picker");
const JS = between(CB, "// ---- Per-chat exceptions (0.172.0, rebuilt 2026-11-28)", "// ---- Chế độ lên tiếng trong nhóm");
check("the section and its code are found", HTML.length > 200 && JS.length > 1000);

// 1. Nothing pre-picked.
check("no <select> to pick a chat in the section (only the level of a saved row)",
  !/<select id=/.test(HTML) && !/cbNlPick/.test(CB));
check("no Add button next to a picker any more", !/cbNlAdd/.test(CB));
check("an Add a chat button opens the search", /id="cbNlOpen"/.test(HTML) && /#cbNlOpen"\)\.onclick = openExcSearch/.test(JS));
check("the search starts closed", /id="cbNlFind" hidden/.test(HTML));
check("the search box is type=text, so the browser draws no second X",
  /type="text" id="cbNlQ"/.test(HTML) && !/type="search" id="cbNlQ"/.test(HTML));
check("Esc closes the search, Enter never submits the form",
  /ev\.key === "Escape"[\s\S]{0,120}closeExcSearch\(\)/.test(JS) && /ev\.key === "Enter"\) ev\.preventDefault\(\)/.test(JS));

// 2. One tap on a result adds it, then the search closes.
check("each result is a button marked with a +", /class="cb-nl-hit"/.test(JS) && /cb-nl-plus/.test(JS));
check("a tap on a result adds that chat", /h\.onclick = function \(\) \{ addException\(h\.dataset\.k\); \}/.test(JS));
const ADD = between(JS, "function addException(", "async function loadExcChats(");
check("adding closes the search and outlines the new row",
  /closeExcSearch\(\)/.test(ADD) && /excFlash = k/.test(ADD) && /\.cb-nl-row\.is-new\s*\{/.test(CSS));
check("a chat already added is never added twice", /excRows\.some\(function \(e\) \{ return excKey\(e\) === k; \}\)\) return/.test(ADD));
check("a new row starts at the level the form shows, not a raised one", /muc_quyen: giaTri\("cbMuc"\)/.test(ADD));

// 3. Only the X removes a saved row.
const DRAW = between(JS, "function drawExceptions(", "function drawExcResults(");
check("a saved row has no tap handler of its own", !/r\.onclick|\.cb-nl-row"\)\.onclick/.test(DRAW));
check("its X removes it", /\.cb-nl-x"\)\.onclick = function/.test(DRAW) && /excRows\.splice/.test(DRAW));

// 4. Empty states say why, and every new word exists in both languages.
for (const k of ["cb.nl_add", "cb.nl_find_ph", "cb.nl_close", "cb.nl_muc", "cb.nl_no_acc", "cb.nl_none", "cb.nl_none_q",
                 "cb.nl_already", "cb.nl_all_added", "cb.nl_add_ten", "cb.nl_bo_ten"]) {
  check(`${k} is used and in vi.json and en.json`, CB.includes(`"${k}"`) && !!VI[k] && !!EN[k]);
}
check("the hint no longer says the wait is personal Zalo only",
  !/chỉ có tác dụng ở Zalo cá nhân/.test(VI["cb.hint_ngoai_le"]) && !/only works on personal Zalo/.test(EN["cb.hint_ngoai_le"]));

// 5. Groups too (2026-12-05): Person and Group tabs on top of the search, and a group never passes for one person.
check("the search has a Person tab and a Group tab, starting on Person",
  /id="cbNlTabs"/.test(HTML) && /class="cb-nl-tab on" data-t="private"/.test(HTML) &&
  /class="cb-nl-tab" data-t="group"/.test(HTML) && /var excTab = "private"/.test(JS));
check("the list loads the kind of the open tab, and keeps only that kind",
  /"&chat_type=" \+ encodeURIComponent\(excTab\)/.test(JS) && /c\.loai === excTab && c\.tk/.test(JS) &&
  !/chat_type=private/.test(JS));
check("switching tab reloads the list and says what the box looks for",
  /\.cb-nl-tab"\)\.forEach\(function \(t\) \{\s*t\.onclick/.test(JS) && /"cb\.nl_find_group_ph"/.test(JS));
check("a row's key holds its kind, so a group never collides with a person of the same id",
  /function excKey\(e\) \{ return e\.account_id \+ "\\n" \+ excKind\(e\) \+ "\\n" \+ e\.chat_id; \}/.test(JS));
check("a group added from the list is saved as a group", /if \(c\.loai === "group"\) row\.chat_type = "group"/.test(ADD));
check("a group row has no wait field (the wait is a private-chat setting)",
  /\(grp \? '' : '<label class="cb-nl-f cb-nl-f-cho">/.test(DRAW) && /if \(waitInput\) waitInput\.oninput/.test(DRAW));
check("a group row says it is a group", /grp \? window\.t\("cb\.nl_tab_group"\)/.test(DRAW));
check("raising a group asks its own question (every member gets the level)",
  /confirm\(window\.t\("cb\.xn_ngoai_le_group"/.test(CB) && /MỌI thành viên/.test(VI["cb.xn_ngoai_le_group"]) &&
  /EVERY member/.test(EN["cb.xn_ngoai_le_group"]));
for (const k of ["cb.nl_tab_person", "cb.nl_tab_group", "cb.nl_find_group_ph", "cb.nl_none_group", "cb.nl_none_group_q",
                 "cb.nl_already_group", "cb.nl_all_added_group", "cb.xn_ngoai_le_group"]) {
  check(`${k} is used and in vi.json and en.json`, CB.includes(`"${k}"`) && !!VI[k] && !!EN[k]);
}
check("the hint no longer says every group keeps the bot's level",
  !/mọi nhóm vẫn theo mức chung/.test(VI["cb.hint_ngoai_le"]) && !/every group keeps/.test(EN["cb.hint_ngoai_le"]));

// 6. Phone sizes: 16px text in the search, rows and fields; 44px targets.
check("search box and row fields are 16px and 44px tall",
  /input\.cb-nl-q \{[^}]*min-height: 44px[^}]*font-size: 16px/.test(CSS) &&
  /\.cb-nl-f select, \.cb-form \.cb-nl-f input \{ min-height: 44px; font-size: 16px; \}/.test(CSS));
check("the X buttons are 44px", /\.cb-nl-x, \.cb-nl-close \{[^}]*width: 44px; height: 44px/.test(CSS));
check("the Person / Group tabs are 44px tall with 16px text",
  /button\.cb-nl-tab \{[^}]*min-height: 44px[^}]*font: 500 16px/.test(CSS));

// 7. The id under the name (2026-12-09): same-name people stay apart, and the search finds a chat by its id.
const IDLINE = between(JS, "function excIdLine(", "function drawExceptions(");
const IDTEXT = between(CB, "function idText(", "function gioNgan(");
check("the id text goes through cb.nl_id, escaped, with a no-break space so the label stays with its number",
  /esc\(window\.t\("cb\.nl_id", \{ id: id \}\)\)\.replace\(\/ \/g, "&nbsp;"\)/.test(IDTEXT));
check("the id line uses that text, and draws nothing when the name already is the id",
  /String\(id\) !== String\(name\)/.test(IDLINE) && /class="cb-nl-id">' \+ idText\(id\)/.test(IDLINE));
check("a search result shows its id under the name", /esc\(name\) \+ '<\/span>' \+ excIdLine\(name, c\.id\)/.test(JS));
check("a saved exception shows its id under the name", /excIdLine\(name, e\.chat_id\)/.test(DRAW));
const PK = between(CB, "function vePk()", "async function taiChats()");
check("the people and groups picker shows the id under the name too",
  /class="cb-pk-id">' \+ idText\(c\.id\)/.test(PK) &&
  /String\(name\) !== String\(c\.id\)/.test(PK));
check("cb.nl_id is in both languages with its {id}", /\{id\}/.test(VI["cb.nl_id"] || "") && /\{id\}/.test(EN["cb.nl_id"] || ""));
check("the search boxes and the empty results say a name or an ID",
  /ID/.test(VI["cb.nl_find_ph"]) && /ID/.test(EN["cb.nl_find_ph"]) && /ID/.test(VI["cb.nl_find_group_ph"]) &&
  /ID/.test(EN["cb.nl_find_group_ph"]) && /ID/.test(VI["cb.nl_none_q"]) && /ID/.test(EN["cb.nl_none_q"]) &&
  /ID/.test(VI["cb.nl_none_group_q"]) && /ID/.test(EN["cb.nl_none_group_q"]) &&
  /ID/.test(VI["cb2.pk_tim"]) && /ID/.test(EN["cb2.pk_tim"]));
check("the id is never cut (it wraps instead of ending in an ellipsis)",
  /\.cb-nl-who \.cb-nl-id \{[^}]*white-space: normal[^}]*overflow-wrap: anywhere/.test(CSS) &&
  /\.cb-pk-id \{[^}]*overflow-wrap: anywhere/.test(CSS));
const LABEL = between(JS, "function excLabelName(", "function drawExceptions(");
check("button labels carry the id too, so a screen reader tells same-name rows apart",
  /String\(id\) !== String\(name\) \? name \+ " \(" \+ window\.t\("cb\.nl_id", \{ id: id \}\) \+ "\)" : name/.test(LABEL) &&
  /window\.t\("cb\.nl_add_ten", \{ name: excLabelName\(name, c\.id\) \}\)/.test(JS) &&
  (DRAW.match(/window\.t\("cb\.nl_bo_ten", \{ name: excLabelName\(name, e\.chat_id\) \}\)/g) || []).length === 2);
check("on a phone the waiting badge of the people picker wraps, leaving the id its line",
  /@media \(max-width: 420px\) \{\s*\.cb-pk-li \.cb-bd \{[^}]*white-space: normal/.test(CSS));
check("a long name in a saved row never widens the form past a phone screen",
  /\.cb-nl-list \{[^}]*grid-template-columns: minmax\(0, 1fr\)/.test(CSS));

if (fails.length) { console.log(`\nFAIL ${fails.length}: ${fails.join(", ")}`); process.exit(1); }
console.log("\nOK - test_chatbot_exception_picker: all pass");
