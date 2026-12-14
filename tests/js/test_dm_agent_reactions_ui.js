// The assistant of a 1:1 chat reacts to the owner's message (owner, 2026-11-30): read-only chips under the owner's bubble.
//
//     python tests/run.py --js dm_agent_reactions_ui -v
//
// chat-reactions.js with a minimal fake DOM: the chip row (same chips as the Team chat), the `chat_agent_reaction` frame
// finding the owner bubble by id or right before the answer of the same turn, and the kept copy (convo) getting the chips
// so a reload draws them again. Plus the wiring in app.js, style.css and index.html.
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const D = path.join(ROOT, "dashboard");
const JR = require(path.join(D, "reactions.js"));
const appJs = fs.readFileSync(path.join(D, "app.js"), "latin1");
const css = fs.readFileSync(path.join(D, "style.css"), "utf8");
const indexHtml = fs.readFileSync(path.join(D, "index.html"), "utf8");

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + String(extra).slice(0, 300)));
  if (!cond) fails++;
}

// ───────────── a tiny DOM ─────────────
function node(cls) {
  const el = {
    dataset: {}, classes: cls ? cls.split(" ") : [], kids: [], parentNode: null, prev: null,
    classList: { contains: function (c) { return el.classes.indexOf(c) >= 0; } },
    get firstElementChild() { return this.kids[0] || null; },
    get previousElementSibling() { return this.prev; },
    appendChild: function (n) { n.parentNode = this; const last = this.kids[this.kids.length - 1]; if (last) last.next = n; this.kids.push(n); },
    insertBefore: function (n, ref) { const i = ref ? this.kids.indexOf(ref) : -1; n.parentNode = this; if (i < 0) this.kids.push(n); else this.kids.splice(i, 0, n); },
    replaceChild: function (n, o) { this.kids[this.kids.indexOf(o)] = n; n.parentNode = this; },
    removeChild: function (o) { this.kids.splice(this.kids.indexOf(o), 1); },
    querySelector: function (sel) {
      if (sel === ".jr-user-agents") return this.kids.find((k) => k.isRow) || null;
      return null;
    },
    get nextSibling() { return this.next || null; },
    rowHtml: function () { const r = this.kids.find((k) => k.isRow); return r ? r.html : ""; },
  };
  return el;
}
global.document = {
  createElement: function () {
    return { set innerHTML(v) { this.firstChild = { isRow: true, html: v, parentNode: null }; } };
  },
};
const chat = [];   // the open chat, top to bottom
function push(el) { el.prev = chat[chat.length - 1] || null; chat.push(el); return el; }
function bubbleOf(el) { const b = node("bubble"); el.appendChild(b); return el; }
const fakeRoot = {
  addEventListener: function () {},
  querySelector: function (sel) {
    const m = /^\.msg-user\[data-mid="([^"]*)"\]\[data-sid="([^"]*)"\]$/.exec(sel);
    if (m) return chat.find((e) => e.classList.contains("msg-user") && e.dataset.mid === m[1] && e.dataset.sid === m[2]) || null;
    return null;
  },
  querySelectorAll: function (sel) {
    if (sel === ".msg-user") return chat.filter((e) => e.classList.contains("msg-user"));
    const m = /^\.msg-javis\[data-mid="([^"]*)"\]$/.exec(sel);
    if (m) return chat.filter((e) => e.classList.contains("msg-javis") && e.dataset.mid === m[1]);
    return [];
  },
};
const CR = require(path.join(D, "chat-reactions.js"));
let changes = 0;
CR.init({ root: fakeRoot, brain: function () { return "brain"; }, onChange: function () { changes++; } });

const list = [{ agent_key: "ag_1", name: "Lan", source_kind: "member", value: "love", reasons: [], comment: "" }];
const row = CR.agentRowHtml(list);
check("chip row: the assistant's name and emoji, the Team chat's chips", row.includes('class="jr-user-agents"')
  && row.includes("jr-react-agent") && row.includes("Lan") && row.includes(JR.emojiOf("love").emoji), row);
check("no emoji: no row", CR.agentRowHtml([]) === "" && CR.agentRowHtml([{ name: "Lan", value: null }]) === "");

// The live turn: the owner bubble has no id yet; the answer got its id from turn_saved.
const u = push(bubbleOf(node("msg msg-user")));
const a = push(bubbleOf(node("msg msg-javis")));
CR.attach(a, { sid: "s1", mid: 51, reaction: null });
const kept = { role: "user", text: "Cảm ơn em" };
let asked = null;
const drew = CR.onFrame({ type: "chat_agent_reaction", session_id: "s1", message_id: 50, answer_id: 51, agent_reactions: list },
  { isOpen: true, entryFor: function (mid, ans) { asked = [mid, ans]; return kept; } });
check("frame: the owner bubble right before the answer gets the chips and the message id",
  drew === true && u.dataset.mid === "50" && u.dataset.sid === "s1" && u.rowHtml().includes("Lan"), u.rowHtml());
check("frame: the kept copy gets them too, so a reload draws them",
  kept.mid === 50 && kept.agentReactions === list && asked && asked[0] === 50 && asked[1] === 51 && changes > 0);
check("the chips sit right after the bubble", u.kids[1] && u.kids[1].isRow);

// A second frame for the same message (another tab changed it): redrawn in place, by id.
const list2 = [{ agent_key: "ag_1", name: "Lan", source_kind: "member", value: "haha", reasons: [], comment: "" }];
CR.onFrame({ type: "chat_agent_reaction", session_id: "s1", message_id: 50, answer_id: 51, agent_reactions: list2 }, { isOpen: true });
check("same message again: one row, redrawn", u.kids.filter((k) => k.isRow).length === 1 && u.rowHtml().includes(JR.emojiOf("haha").emoji));

// Another chat's frame never touches this one; an emoji with no answer lands on the open chat's last owner bubble.
const u2 = push(bubbleOf(node("msg msg-user")));
check("another chat: nothing drawn", CR.onFrame({ type: "chat_agent_reaction", session_id: "s9", message_id: 60, answer_id: 61,
  agent_reactions: list }, { isOpen: false }) === false && !u2.dataset.mid);
check("no answer (emoji only) in the open chat: the last owner bubble",
  CR.onFrame({ type: "chat_agent_reaction", session_id: "s1", message_id: 52, answer_id: 0, agent_reactions: list },
    { isOpen: true }) === true && u2.dataset.mid === "52");

// A voice draft (spoken while the turn runs) is never the message reacted to.
const d = push(bubbleOf(node("msg msg-user msg-nhap-giong")));
check("emoji only, a voice draft last: the draft is skipped",
  CR.onFrame({ type: "chat_agent_reaction", session_id: "s1", message_id: 53, answer_id: 0, agent_reactions: list },
    { isOpen: true }) === false && !d.dataset.mid);

// ───────────── wiring ─────────────
check("app.js routes the frame to onAgentFrame with the kept copy", /data\.type === "chat_agent_reaction"/.test(appJs)
  && /onAgentFrame\(data, \{ isOpen: isActive, entryFor: isActive \? userEntryFor : null \}\)/.test(appJs));
check("app.js draws the chips from history and from the kept copy",
  /markUser\(el, \{ sid: sidCua, mid: m\.id, list: _ar \}\)/.test(appJs) && /t\.agentReactions/.test(appJs));
check("style.css: the Zalo-style pill on the owner's bubble edge, with its who-reacted card",
  /\.msg-user > \.jr-user-agents\s*\{[^}]*height: 0/.test(css) && /\.jr-react-pill\s*\{/.test(css)
  && /\.jr-react-agent:focus \.jr-react-who\s*\{/.test(css));
check("appendUserMessage returns its bubble (history and reload draw on it)",
  /chatAppend\(div\); scrollBottom\(true\);\n  return div;/.test(appJs));
check("a `replace` frame updates the turn's kept answer, and an empty one drops the bubble",
  /if \(data\.replace && t && !\(data\.content \|\| ""\)\.trim\(\)\)/.test(appJs)
  && /if \(t && t\.rec && data\.replace\) \{ t\.rec\.text = _ghi;/.test(appJs));
check("the cache fingerprint sees the assistant's emoji", /m\.agent_reactions \? JSON\.stringify\(m\.agent_reactions\)/.test(appJs));
{
  // The speaker never reads Javis's hidden blocks or an assistant's marker lines.
  const voiceJs = fs.readFileSync(path.join(D, "voice.js"), "utf8");
  const body = voiceJs.slice(voiceJs.indexOf("_cleanForTTS(text) {"));
  const fn = new Function("text", body.slice(body.indexOf("return text"), body.indexOf("\n  }\n")));
  const said = fn("Dạ em cảm ơn anh.\nJAVIS_REACT: love\nJAVIS_LESSON: x\n<!-- JAVIS_REACT: wow -->\nHết <!-- JAVIS_AS");
  check("voice: no marker read aloud", !/JAVIS|love|wow/.test(said) && /cảm ơn anh/.test(said) && /Hết/.test(said), said);
}
// At least these versions, not exactly: a later change to any of these files bumps its version again (like style.css
// in the connected Pages search), and that must not turn this check red.
const ver = (name) => Number((indexHtml.match(new RegExp(name.replace(".", "\\.") + "\\?v=(\\d+)")) || [])[1] || 0);
check("index.html: new cache versions", ver("chat-reactions.js") >= 8 && ver("app.js") >= 167
  && ver("style.css") >= 186 && ver("voice.js") >= 30,
  JSON.stringify({ reactions: ver("chat-reactions.js"), app: ver("app.js"), style: ver("style.css"), voice: ver("voice.js") }));

console.log(fails ? `\n${fails} FAIL` : "\nOK");
process.exit(fails ? 1 : 0);
