// 2026-12-14: window.JavisToast was called in seven places and set nowhere. Every call was guarded, so the notices were
// silently dropped (a warning after a model account was added, the "auto project on / off" confirmation, a refused
// rename). This pins: the helper is set once, in a file the app loads at start-up; it draws a notice; a sentence stays
// long enough to read; and the notice is not squeezed into half the screen.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..", "..");
const DASH = path.join(ROOT, "dashboard");
const read = (f) => fs.readFileSync(path.join(DASH, f), "utf8");

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  " + JSON.stringify(extra)));
  if (!cond) fails++;
}

// ── set once, where every caller can count on it ──
const files = fs.readdirSync(DASH).filter(f => f.endsWith(".js"));
const callers = files.filter(f => /window\.JavisToast\(/.test(read(f)));
const setters = files.filter(f => /window\.JavisToast\s*=[^=]/.test(read(f)));
check("something still calls window.JavisToast (else this test guards nothing)", callers.length > 0, callers);
check("window.JavisToast is set in exactly one file", setters.length === 1, setters);
const html = read("index.html");
const eager = [...html.matchAll(/<script[^>]+src="\/static\/([^"?]+\.js)/g)].map(m => m[1]);
check("that file loads when the app opens, so a lazy page never finds the helper missing", eager.includes(setters[0]), setters);

const con = read("console.js");
check("it is the toast of console.js", /\n  window\.JavisToast = toast;\n/.test(con));
check("console.js calls its own toast directly: no guard that could hide a notice",
  !/window\.JavisToast\(/.test(con));
check("opening a note on a phone says why nothing opens", con.includes('toast(window.t("cs.note_mobile_off"));'));
check("a refused rename is said as an error", con.includes("if (renameError) { toast(renameError, true); return; }"));
const models = read("console-models.js");
check("the Models page takes the toast from the kit and uses it for both notices",
  /postJson, toast,\n  \} = K;/.test(models) && models.includes("if (r.warn) toast(r.warn, true);")
  && models.includes('if (!r || !r.ok) toast((r && r.error) || t("app.err_cap"), true);') && !models.includes("JavisToast"));
check("the kit hands the toast over", /window\.JavisConsoleKit = \{[\s\S]*?\btoast, saveSetting,/.test(con));

// ── every message a caller shows exists in both languages ──
const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
["cs.note_mobile_off", "sess.auto_project_on", "sess.auto_project_off", "sess.auto_project_fail", "fedit.dl_tap_again"].forEach(k =>
  check("text " + k + " exists in Vietnamese and English", !!vi[k] && !!en[k]));
check("the text of the old alert fallback is gone with the fallback", !("cs.note_mobile_off_alert" in vi) && !("cs.note_mobile_off_alert" in en));

// ── the real function, run against a small fake page ──
const start = con.indexOf("  let _toastTimer = 0;\n  function toast(text, isError) {");
const end = con.indexOf("\n  }\n", start) + 5;
check("the toast function is found", start > 0 && end > start);
const timers = [];
const body = { kids: [], appendChild(n) { this.kids.push(n); n.parent = this; return n; } };
function makeNode(tag) {
  return { tag, attrs: {}, style: {}, id: "", className: "", textContent: "", innerHTML: "", parent: null, kids: [],
    appendChild(c) { this.kids.push(c); c.parent = this; return c; },
    setAttribute(k, v) { this.attrs[k] = v; }, remove() { if (this.parent) this.parent.kids = this.parent.kids.filter(x => x !== this); } };
}
// The chat box: absent, at the foot of the screen, or in the middle of it (an empty chat on a wide screen).
let chatBox = null;
const boxAt = (top, bottom) => ({ getClientRects: () => [1], getBoundingClientRect: () => ({ top, bottom, left: 200, width: 1000 }) });
// What the browser would report for the lines of a wrapped notice (empty: one line).
let lineWidths = [];
const sandbox = {
  document: { body, createElement: makeNode,
    getElementById: (id) => id === "hudVoice" ? chatBox : (body.kids.find(n => n.id === id) || null),
    createRange: () => ({ selectNodeContents() {}, getClientRects: () => lineWidths.map(width => ({ width })) }) },
  window: { innerHeight: 800, t: (k) => "T:" + k },
  setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; }, clearTimeout: () => {},
};
const toast = vm.runInNewContext("(function () { const WARN_ICON = '<svg warn>', X_ICON = '<svg x>';\n" + con.slice(start, end)
  + "\nreturn toast; })()", sandbox);

toast("Saved");
check("a notice is drawn with the shared look", body.kids.length === 1 && body.kids[0].className === "mp-toast" && body.kids[0].textContent === "Saved");
check("a plain notice is announced politely and leaves after 2.5 s", body.kids[0].attrs.role === "status" && timers[0].ms === 2500, timers[0]);
toast("Could not save", true);
const err = body.kids[0];
check("a second notice replaces the first", body.kids.length === 1 && err.className === "mp-toast is-error");
check("an error is announced as an alert and stays 5 s", err.attrs.role === "alert" && timers[1].ms === 5000, timers[1]);
// Owner, 2026-12-14: the solid red block was hard on the eye. An error is a dark card: mark, sentence, close button.
check("an error is not painted as a red block", !err.style.background);
check("an error is a warning mark, the sentence, then a close button",
  err.kids.length === 3 && err.kids[0].className === "mp-toast-ico" && err.kids[0].innerHTML === "<svg warn>"
  && err.kids[1].className === "mp-toast-text" && err.kids[1].textContent === "Could not save"
  && err.kids[2].tag === "button" && err.kids[2].className === "mp-toast-x" && err.kids[2].type === "button", err.kids.map(k => k.className));
check("the sentence is set as text, never as HTML", err.kids[1].innerHTML === "");
check("the close button has a name for a screen reader", err.kids[2].attrs["aria-label"] === "T:common.close");
err.kids[2].onclick();
check("the close button removes the notice", body.kids.length === 0);
toast("x".repeat(100));
check("a sentence stays long enough to read (60 ms a character)", timers[2].ms === 6000, timers[2]);
toast("x".repeat(500), true);
check("no notice stays more than 9 s", timers[3].ms === 9000, timers[3]);
toast(null);
check("an empty call draws an empty notice instead of throwing", body.kids.length === 1 && body.kids[0].textContent === "");
timers[timers.length - 1].fn();
check("the notice removes itself", body.kids.length === 0);

// ── where it sits ──
toast("Saved");
check("with no chat box on the page the notice keeps its place from the style sheet", !body.kids[0].style.bottom && !body.kids[0].style.left);
chatBox = boxAt(650, 790);
toast("Saved");
check("with the chat box at the foot of the screen it sits 10px above it, centred on it",
  body.kids[0].style.bottom === "160px" && body.kids[0].style.left === "700px", body.kids[0].style);
chatBox = boxAt(300, 440);
toast("Saved");
check("a chat box in the middle of the screen does not pull the notice up there", !body.kids[0].style.bottom);
chatBox = null;
lineWidths = [180, 222.4];
toast("Two lines");
check("a plain notice that wraps is as wide as its longest line", body.kids[0].style.width === "259px", body.kids[0].style);
lineWidths = [200];
toast("One line");
check("a one-line notice is left to its own width", !body.kids[0].style.width);
lineWidths = [180, 222];
toast("Error on two lines", true);
check("an error card keeps the width of its style", !body.kids[0].style.width);
lineWidths = [];

// ── as wide as its words, not half the screen ──
const css = read("style.css");
const rule = (css.match(/\n\.mp-toast \{[^}]*\}/) || [""])[0];
check("the notice is centred from left: 50%", /left: 50%/.test(rule) && /translateX\(-50%\)/.test(rule), rule);
check("so it sizes to its words (a box at left: 50% is otherwise capped at half the screen)", /width: max-content/.test(rule), rule);
check("and stays inside the screen with a margin", /max-width: min\(calc\(100vw - 32px\), 560px\)/.test(rule) && /box-sizing: border-box/.test(rule), rule);
check("several lines keep readable corners (no 999px pill cutting the text)", !/border-radius: 999px/.test(rule) && /text-align: center/.test(rule), rule);
check("the text is at least 15px", /font-size: 15px/.test(rule), rule);
const errRule = (css.match(/\n\.mp-toast\.is-error \{[^}]*\}/) || [""])[0];
check("an error card reads from the left, can be tapped, and is not red", /text-align: left/.test(errRule) && /pointer-events: auto/.test(errRule)
  && /display: flex/.test(errRule) && !/danger|#b42318|--red/.test(errRule), errRule);
check("its close button is a 40px target", /\.mp-toast-x \{[^}]*width: 40px; height: 40px;/.test(css));

// ── one toast for the app ──
const chat = read("chat-render.js");
check("the chat's notice about a local file is the same toast, not a copy of it",
  /function localToast\(text, isError\) \{\n    if \(typeof window !== "undefined" && window\.JavisToast\) window\.JavisToast\(text, isError\);\n  \}/.test(chat)
  && !chat.includes("jvLocalToast"));

console.log(fails ? "\nFAIL - test_javis_toast_defined: " + fails : "\nOK - test_javis_toast_defined");
process.exit(fails ? 1 : 0);
