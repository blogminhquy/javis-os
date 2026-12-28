/* One dictation bar for every chat box (2026-12-27).

       node tests/js/test_dictate_same_bar.js

   The main chat had a bar with X, a wave, a timer, stop and send, while the team chat, the customer reply box and the
   agent discussion only turned the mic red: no way to drop a recording, no sign of being heard, other keys, other
   labels. All of it now comes from composer-dictate.js attach(). Two parts:
   - attach() driven with a small fake page and a fake engine: the bar, redraws, keys, leaving the chat, two boxes;
   - the screens: each one uses attach() and none keeps a recorder, a label or a look of its own. */
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = f => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const fails = [];
function check(name, cond, got) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || got === undefined ? "" : "  -> " + JSON.stringify(got)));
  if (!cond) fails.push(name);
}

// ───────────── a page just real enough ─────────────
function node(tag, cls, id) {
  const set = new Set((cls || "").split(" ").filter(Boolean)), on = {};
  const n = {
    tagName: tag.toUpperCase(), id: id || "", kids: [], parentNode: null, attrs: {}, value: "", hidden: false, disabled: false,
    readOnly: false, textContent: "", scrollTop: 0, scrollHeight: 9, events: [], visible: true,
    classList: { add: c => set.add(c), remove: c => set.delete(c), contains: c => set.has(c),
      toggle(c, yes) { if (yes) set.add(c); else set.delete(c); } },
    setAttribute(k, v) { this.attrs[k] = v; },
    removeAttribute(k) { if (k === "id") this.id = ""; delete this.attrs[k]; },
    addEventListener(t, f) { (on[t] = on[t] || []).push(f); },
    dispatchEvent(e) { this.events.push(e.type); (on[e.type] || []).forEach(f => f.call(this, e)); },
    click() { this.dispatchEvent({ type: "click", target: this }); },
    append(...ks) { ks.forEach(k => { k.remove(); k.parentNode = this; this.kids.push(k); }); return this; },
    insertBefore(k, ref) { k.remove(); k.parentNode = this; const i = this.kids.indexOf(ref); this.kids.splice(i < 0 ? this.kids.length : i, 0, k); },
    remove() { if (this.parentNode) this.parentNode.kids = this.parentNode.kids.filter(x => x !== this); this.parentNode = null; },
    all() { return this.kids.reduce((a, k) => a.concat(k, k.all()), []); },
    matches(sel) { return sel === "[id]" ? !!this.id : sel[0] === "." ? set.has(sel.slice(1)) : sel[0] === "#" ? this.id === sel.slice(1) : this.tagName === sel.toUpperCase(); },
    querySelector(sel) { return this.all().find(k => k.matches(sel)) || null; },
    querySelectorAll(sel) { return this.all().filter(k => k.matches(sel)); },
    contains(x) { return x === this || this.all().includes(x); },
    cloneNode() { const c = node(tag, [...set].join(" "), this.id); c.hidden = this.hidden; this.kids.forEach(k => c.append(k.cloneNode(true))); return c; },
    getClientRects() { return this.visible ? [1] : []; },
    focus() { document.activeElement = this; }, blur() { if (document.activeElement === this) document.activeElement = null; },
    setSelectionRange() {},
  };
  return n;
}
const pageBar = node("div", "dict-bar", "dictBar").append(node("button", "dict-cancel", "dictCancel"), node("canvas", "dict-wave", "dictWave"),
  node("span", "dict-busy", "dictBusy"), node("span", "dict-time", "dictTime"), node("button", "dict-stop", "dictStop"));
const heard = { window: {}, document: {} };
const listen = where => (t, f) => { (heard[where][t] = heard[where][t] || []).push(f); };
let phone = false, clock = 1000, ticks = [];
global.Event = function (type) { this.type = type; };
global.document = { readyState: "complete", hidden: false, activeElement: null, addEventListener: listen("document"),
  getElementById: id => id === "dictBar" ? pageBar : null };
const engines = [];
const D = require(path.join(ROOT, "dashboard/dictate.js"));
global.window = {
  addEventListener: listen("window"), matchMedia: () => ({ matches: phone }),
  JavisDictate: { joinText: D.joinText, isPhoneUA: () => phone, errorKey: c => "dict." + c,
    create(opts) {
      const e = { opts, started: 0, stopped: 0, cancelled: 0, hints: 0, start() { this.started++; }, stop() { this.stopped++; },
        cancel() { this.cancelled++; opts.onState("idle"); }, hint() { this.hints++; } };
      engines.push(e);
      return e;
    } },
};
Date.now = () => clock;
global.setInterval = f => { ticks.push(f); return f; };
global.clearInterval = f => { ticks = ticks.filter(x => x !== f); };
global.requestAnimationFrame = () => 1;
global.cancelAnimationFrame = () => {};
const C = require(path.join(ROOT, "dashboard/composer-dictate.js"));

// A chat box like the screens draw it: a row with a "+", the text box, a mic and Send.
function screen(key) {
  const s = { key, sent: [], notes: [], kept: [], busy: "", changed: [] };
  s.draw = () => {
    const typed = s.input ? s.input.value : "";
    s.row = node("div", "row").append(node("button", "plus"), s.input = node("textarea"), s.mic = node("button", "mic"), s.send = node("button", "send"));
    s.input.value = typed;
  };
  s.draw();
  s.rec = C.attach({ key: () => s.key, host: k => k === s.key && !s.gone ? s.row : null, input: k => k === s.key && !s.gone ? s.input : null,
    sendBtn: ".send", mic: ".mic", send: k => { s.sent.push([k, s.input.value]); }, note: k => s.notes.push(k), busy: () => s.busy,
    keep: (t, k) => s.kept.push([k, t]), changed: k => s.changed.push(k), context: () => [] });
  return s;
}
const press = (key, target) => {
  const e = { key, target: target || node("body"), stopped: false, preventDefault() {}, stopPropagation() { this.stopped = true; } };
  heard.window.keydown.forEach(f => f(e));
  return e.stopped;
};
const last = a => a[a.length - 1];
const say = (e, live, final) => { e.opts.onState("listening"); if (live) e.opts.onText(live, false); if (final) { e.opts.onState("transcribing"); e.opts.onText(final, true); } };

// ───────────── the bar ─────────────
{
  const s = screen("a");
  s.input.value = "Ghi chú:";
  s.rec.toggle();
  let bar = s.row.querySelector(".dict-bar");
  check("the bar goes into the row right before Send", !!bar && s.row.kids.indexOf(bar) === s.row.kids.indexOf(s.send) - 1);
  check("it is a copy: no id twice in the page, the main chat keeps its own", !!bar && bar !== pageBar && !bar.id && !bar.querySelector("[id]") && pageBar.id === "dictBar");
  check("opening: the row says so, the box is read only, the mic is pressed", ["dictating", "dict-opening"].every(c => s.row.classList.contains(c))
    && s.input.readOnly && s.mic.attrs["aria-pressed"] === "true" && ticks.length === 0);
  const e = last(engines);
  say(e, "tôi bị");
  check("listening: the clock runs, the box follows the words after the typed ones, and the screen hears of it",
    ticks.length === 1 && !s.row.classList.contains("dict-opening") && s.input.value === "Ghi chú: tôi bị" && s.input.events.includes("input"));
  clock += 65000; ticks[0]();
  check("the timer", bar.querySelector(".dict-time").textContent === "1:05");

  // The customer chat rebuilds its composer every few seconds.
  s.draw();
  s.rec.redraw();
  check("a redraw: the same bar, still running, in the new row", s.row.querySelector(".dict-bar") === bar && s.row.classList.contains("dictating")
    && s.input.readOnly && s.input.value === "Ghi chú: tôi bị" && ticks.length === 1 && e.hints === 1);

  bar.querySelector(".dict-stop").click();
  check("the square stops", e.stopped === 1);
  e.opts.onState("transcribing");
  check("writing: the wave makes room for the words, stop is done", s.row.classList.contains("dict-busy-on") && !bar.querySelector(".dict-busy").hidden
    && bar.querySelector(".dict-stop").disabled && ticks.length === 0);
  s.rec.toggle();
  check("the mic pressed meanwhile says what is going on", s.notes.join() === "dict.busy" && engines.length === 1);
  e.opts.onText("Tôi bị lỗi.", true);
  e.opts.onState("idle");
  check("done: the rewritten words, the row as it was, nothing sent, the focus back in the box", s.input.value === "Ghi chú: Tôi bị lỗi."
    && !s.row.querySelector(".dict-bar") && !s.row.classList.contains("dictating") && !s.input.readOnly && !s.sent.length
    && s.mic.attrs["aria-pressed"] === "false" && document.activeElement === s.input);
  s.rec.redraw();
  check("a redraw with nothing recording leaves the row alone", !s.row.querySelector(".dict-bar"));
  check("the screen was told of every step", s.changed.length >= 4 && s.changed.every(k => k === "a"));

  s.rec.toggle();
  say(last(engines), "bỏ câu này");
  s.row.querySelector(".dict-cancel").click();
  check("X puts back what was typed", s.input.value === "Ghi chú: Tôi bị lỗi." && last(engines).cancelled === 1 && !s.rec.on());
}

// ───────────── keys ─────────────
{
  const s = screen("a");
  check("no recording: the keys are left alone", !press("Enter") && !press("Escape"));
  s.rec.start();
  let e = last(engines);
  say(e, "gửi luôn");
  check("Enter in another field of the page is not ours", !press("Enter", node("input")) && e.stopped === 0);
  s.row.visible = false;
  check("Enter with the chat out of sight is not ours", !press("Enter") && e.stopped === 0);
  s.row.visible = true;
  check("Enter stops, nothing is sent yet", press("Enter") && e.stopped === 1 && !s.sent.length);
  e.opts.onState("transcribing"); e.opts.onText("Gửi luôn.", true); e.opts.onState("idle");
  check("then the rewritten words are sent, once, in their chat", JSON.stringify(s.sent) === '[["a","Gửi luôn."]]', s.sent);

  s.input.value = "";
  s.rec.start(); e = last(engines); say(e, "một nửa");
  s.rec.sendNow();
  e.opts.onError("ear_part");
  e.opts.onText("Một nửa", true); e.opts.onState("idle");
  check("a text with a piece missing is never sent by itself", s.sent.length === 1 && s.input.value === "Một nửa" && last(s.notes) === "dict.ear_part");

  // Typed first, then a piece of speech nobody wrote down: half a message must not go to a customer alone.
  for (const code of ["ear", "failed", "nothing"]) {
    s.input.value = "Dạ giá là";
    s.rec.start(); e = last(engines); say(e); s.rec.sendNow();
    e.opts.onError(code); e.opts.onState("transcribing"); e.opts.onState("idle");
    check("error " + code + ": what was typed stays in the box, unsent", s.sent.length === 1 && s.input.value === "Dạ giá là", s.sent);
  }
  s.input.value = "Một nửa";

  s.rec.start(); say(last(engines), "thôi");
  check("Esc drops the recording and goes no further", press("Escape") && s.input.value === "Một nửa" && last(engines).cancelled === 1);
  s.input.value = "";
  s.rec.start(); e = last(engines); s.rec.sendNow(); e.opts.onError("nothing"); e.opts.onState("idle");
  check("nothing heard: nothing is sent", s.sent.length === 1);
}

// ───────────── leaving the chat, two boxes, a phone ─────────────
{
  const s = screen("a");
  s.rec.start();
  let e = last(engines);
  say(e, "nói dở");
  s.gone = true;
  ticks[0]();
  check("its composer left the screen: the mic does not stay open", e.stopped === 1);
  e.opts.onText("Nói dở.", true); e.opts.onState("idle");
  check("... and the words are kept for the chat they were said in", JSON.stringify(last(s.kept)) === '["a","Nói dở."]', s.kept);

  // Another page of the app: the panel is still there for the code, but no longer in the document.
  const d = screen("d");
  d.rec.start(); e = last(engines); say(e, "nói dở");
  d.row.isConnected = true; ticks[0]();
  check("its row is on the page: the recording goes on", e.stopped === 0);
  d.row.isConnected = false; ticks[0]();
  check("its row was taken out of the page: the mic does not stay open", e.stopped === 1);
  e.opts.onText("Nói dở.", true); e.opts.onState("idle");
  check("... and the words still land in its box", d.input.value === "Nói dở.");

  const t = screen("t");
  t.rec.start(); say(last(engines), "đang nói");
  document.activeElement = null;
  t.rec.drop();
  check("drop: no more recording, the box keeps what it shows, the focus is not taken", !t.rec.on() && t.input.value === "đang nói"
    && last(engines).cancelled === 1 && document.activeElement === null);

  t.busy = "ib.ag_call_busy_mic";
  const n = engines.length;
  t.rec.toggle();
  check("a call has the mic: the reason, no recording", last(t.notes) === "ib.ag_call_busy_mic" && engines.length === n);

  const x = screen("x"), y = screen("y");
  x.rec.start(); const ex = last(engines); say(ex, "ô thứ nhất");
  y.rec.start(); const ey = last(engines);
  check("one recording at a time: a second box stops the first", ex.stopped === 1 && ey.started === 1);
  say(ey, "ô thứ hai");
  document.activeElement = null;
  ex.opts.onText("Ô thứ nhất.", true); ex.opts.onState("idle");
  check("the first box still gets its words and does not take the focus", x.input.value === "Ô thứ nhất." && document.activeElement === null);
  check("on(key) answers for one chat", y.rec.on("y") && !y.rec.on("x"));
  press("Enter");
  check("Enter goes to the box recording now", ey.stopped === 1);
  ey.opts.onState("idle");

  phone = true;
  const p = screen("p");
  p.input.focus();
  p.rec.start(); e = last(engines);
  check("phone: the keyboard is put away", document.activeElement === null);
  p.input.focus(); heard.document.focusin.forEach(f => f({ target: p.input }));
  check("phone: a tap on the box does not bring it back while recording", document.activeElement === null);
  say(e, "chưa hiện");
  check("phone: nothing in the box while speaking", p.input.value === "");
  clock += C.MAX_SECONDS * 1000 + 1; ticks[0]();
  check("five minutes: it stops by itself", e.stopped === 1);
  e.opts.onText("Hiện lúc cuối.", true); e.opts.onState("idle");
  check("phone: the words land at the end, the keyboard stays down", p.input.value === "Hiện lúc cuối." && document.activeElement === null);
}

// ───────────── every screen ─────────────
const SCREENS = { "teams.js": /JavisComposerDictate/, "conversations.js": /JavisComposerDictate/, "inbox-agent-chat.js": /JavisComposerDictate/ };
Object.keys(SCREENS).forEach(f => {
  const src = read(f);
  check(f + ": records through the shared bar", SCREENS[f].test(src) && /\bC\.attach\(\{/.test(src));
  check(f + ": keeps no recorder and no red mic of its own", !/\bD[a-z]?\.create\(/.test(src) && !/is-rec/.test(src));
  check(f + ": the mic wears the main chat's label", src.includes('t("dict.btn")') || src.includes('tw("dict.btn")'));
});
check("a redraw hands the new composer to the bar", /if \(dict\) dict\.redraw\(\);/.test(read("teams.js")) && /if \(_dict\) _dict\.redraw\(\);/.test(read("conversations.js"))
  && /if \(dict\) dict\.redraw\(\);/.test(read("inbox-agent-chat.js")));
check("customer box: no recording on top of a message still on its way out", /busy: function \(\) \{ return _dangGui \? "dict\.sending" : ""; \}/.test(read("conversations.js")));
check("Send while recording stops first, on every screen", /if \(dict && dict\.on\(\)\) \{ dict\.sendNow\(\); return; \}/.test(read("teams.js"))
  && /if \(dictOn\(c\)\) \{ _dict\.sendNow\(\); return; \}/.test(read("conversations.js"))
  && /if \(dictOn\(c\.id\)\) dict\.sendNow\(\);/.test(read("inbox-agent-chat.js")));
// The `session` function each screen hands over, run with what the screen would know at that moment.
const sessionOf = (file, names, values) => {
  const m = /\n      session: (function \(\) \{[\s\S]*?\}),?\n(?=      (?:busy|context|\/\/)|    \}\))/.exec(read(file));
  return m ? String(new Function(...names, "return (" + m[1] + ")();")(...values)) : "no session function in " + file;
};
const win = { JavisModelBar: { selection: () => ({ provider: "anthropic-cli", model: "sonnet" }) } };
const mainOf = sid => sessionOf("composer-dictate.js", ["sid", "window"], [() => sid, win]);
const talkOf = state => sessionOf("inbox-agent-chat.js", ["st", "dictFor"], [() => state, 7]);
check("the main chat names itself, so its own model hears and rewrites", mainOf("chat-1") === "chat-1", mainOf("chat-1"));
check("... with no message yet: the vendor in the model picker", mainOf("") === "on:anthropic-cli", mainOf(""));
const RUNS = { provider: "anthropic-cli", model: "sonnet", own_model: false };
check("the agent discussion names the vendor it runs on, also once it has messages",
  talkOf({ sid: "", mode: RUNS }) === "on:anthropic-cli" && talkOf({ sid: "talk-1", mode: RUNS }) === "on:anthropic-cli", talkOf({ sid: "talk-1", mode: RUNS }));
check("... and nothing when there is no agent", talkOf({ sid: "", mode: null }) === "" && talkOf({ sid: "", mode: {} }) === "");
const css = read("style.css");
check("CSS: one rule shows the bar, the text takes the first line and every other button steps aside", /\n\.dictating \.dict-bar \{ display: flex; \}/.test(css)
  && /\.tm-row\.dictating > textarea, \.ib-cin\.dictating > textarea \{ order: -1; flex: 1 0 100%; \}/.test(css)
  && /\.tm-row\.dictating > :not\(textarea, \.dict-hint, \.dict-bar, \.tm-send\),\s*\.ib-cin\.dictating > :not\(textarea, \.dict-hint, \.dict-bar, \.ht-send\) \{ display: none; \}/.test(css));
check("CSS: no red breathing mic left on the chat boxes", !/(tm|ib)-mic\.is-rec/.test(read("console.css") + read("inbox-compact.css") + read("inbox-v5.css")));
["vi", "en"].forEach(l => {
  const d = JSON.parse(read("i18n/" + l + ".json"));
  check(l + ".json: one set of labels", ["dict.btn", "dict.stop", "dict.cancel", "dict.busy", "dict.sending"].every(k => d[k])
    && !Object.keys(d).some(k => /^(teams|ib)\.mic(_|$)/.test(k)));
});

if (fails.length) { console.log("\nFAIL - test_dictate_same_bar: " + fails.length); process.exit(1); }
console.log("\nOK - test_dictate_same_bar: all pass");
