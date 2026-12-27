/* The mic in the Chatbot reply box (2026-11-05): speak instead of typing, the words land in the box, nothing is sent
   by itself. It is the main chat's dictation bar (composer-dictate.js, run by test_dictate_same_bar.js); here: how the
   reply box is wired to it.

       node tests/js/test_inbox_mic.js
*/
"use strict";
const fs = require("fs");
const path = require("path");
const D = path.join(__dirname, "..", "..", "dashboard");
const CV = fs.readFileSync(path.join(D, "conversations.js"), "utf8");
const CSS = fs.readFileSync(path.join(D, "inbox-compact.css"), "utf8");
const HTML = fs.readFileSync(path.join(D, "index.html"), "utf8");
const VI = JSON.parse(fs.readFileSync(path.join(D, "i18n", "vi.json"), "utf8"));
const EN = JSON.parse(fs.readFileSync(path.join(D, "i18n", "en.json"), "utf8"));
const Dict = require(path.join(D, "dictate.js"));

const fails = [];
const check = (name, cond) => { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); };

const comp = CV.slice(CV.indexOf("  function veCompose(c) {"), CV.indexOf("  async function gui(c) {"));
check("the reply box draws the mic next to the A.I. and Send buttons", /ib-mic" title="' \+ esc\(t\("dict\.btn"\)\)/.test(comp) &&
  comp.indexOf("ib-mic") < comp.indexOf("ib-ask") && comp.indexOf("ib-mic") < comp.indexOf("ht-send"));
check("the mic shows for every chat, with or without a bot (not inside the laBot branch)",
  /'"><\/textarea>' \+\s*\n\s*'<button type="button" class="s-btn-ghost ib-mic"/.test(comp));

const vt = CV.slice(CV.indexOf("  function veThread() {"), CV.indexOf("  // The phone's \"who replies\" sheet"));
check("the redraw wires the mic and gives the new box to a recording that is on",
  /mic\.onclick = toggleMic;\s*if \(_dict\) _dict\.redraw\(\);/.test(vt));

const tm = CV.slice(CV.indexOf("  function toggleMic() {"), CV.indexOf("  function dropMic() {"));
check("it uses the shared bar, with the open chat's last messages as context",
  /C\.attach\(\{/.test(tm) && /sendBtn: "\.ht-send", mic: "\.ib-mic"/.test(tm) && /recentMessages\(m, "\.ht-msg:not\(\.ht-react\) \.ht-bubble", 4\)/.test(tm));
check("words only land in the chat the recording started in",
  /key: function \(\) \{ return _chon; \}/.test(tm) && /return _chon === key \? replyBox\(\) : null;/.test(tm) && /input: box,/.test(tm));
check("nothing is sent unless Send was pressed", /send: function \(\) \{ gui\(_conv\); \}/.test(tm) && !/gui\(/.test(tm.replace("gui(_conv);", "")));
check("errors use the screen's own note, in the shared words", /note: function \(key\) \{ setNote\(window\.t\(key\), true\); \}/.test(tm));

const g = CV.slice(CV.indexOf("  async function gui(c) {"), CV.indexOf("  async function gui(c) {") + 300);
check("Send while listening stops first, then sends the final text", /if \(dictOn\(c\)\) \{ _dict\.sendNow\(\); return; \}/.test(g));
check("opening another chat, closing it or leaving the page drops the recording",
  /_msheet = false; dropMic\(\); \}/.test(CV) && /function dongThread\(\) \{\s*\n\s*dropMic\(\);/.test(CV) && /closeRowMenu\(false\); dropMic\(\); return;/.test(CV));

check("labels exist in both languages", ["dict.btn", "dict.stop", "dict.busy"].every((k) => VI[k] && EN[k] && VI[k] !== EN[k]));
check("the mic is styled like the other icons of the box", /\.ib-v5 \.ib-cin \.ib-mic \{/.test(CSS) && /\.ib-v5 \.ib-cin \.ib-mic svg \{ width: 18px; height: 18px; \}/.test(CSS));
check("dictate.js is on the page that hosts the Chatbot", /\/static\/dictate\.js/.test(HTML) && /\/static\/conversations\.js/.test(HTML));
check("joinText appends after a typed start", Dict.joinText("Dạ chị", "em gửi ạ") === "Dạ chị em gửi ạ" && Dict.joinText("", " xin chào ") === "xin chào");

const dashes = [String.fromCharCode(0x2014), String.fromCharCode(0x2013)];
check("no em or en dash in the new code, strings or this test", ![fs.readFileSync(__filename, "utf8"), tm,
  VI["dict.btn"], VI["dict.stop"], VI["dict.busy"], EN["dict.btn"], EN["dict.stop"], EN["dict.busy"]]
  .some((t) => dashes.some((d) => t.indexOf(d) >= 0)));

if (fails.length) { console.log("FAIL - test_inbox_mic: " + fails.length + " loi: " + fails.join("; ")); process.exit(1); }
console.log("OK - test_inbox_mic: tat ca pass");
