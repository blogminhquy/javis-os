/* Dictation: no words lost between the mic and the text box, two hearings for the rewrite (2026-12-27).

       node tests/js/test_dictate_no_lost_words.js

   Drives dictate.js with fake browser engines. Pins:
   - POST /stt carries the length of the recording, and the draft only when there is one segment;
   - POST /stt/fix carries the second hearing: the browser's words beside the ear's text, or the ear's text when the
     server set it aside for the browser's words;
   - an ear that does not answer is asked again; still nothing means the browser's words, or an error that says the
     words were not written down, never "nothing was heard";
   - a phone whose ear did not answer uses the browser's recognizer on the next press;
   - a segment nobody wrote down is reported ("ear_part"), and no screen sends such a text by itself;
   - the recorder runs a moment longer than the press on stop;
   - the bar counts as listening when the mic is open, and stop before that drops the run;
   - the empty text box says which step it is. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const fails = [];
function check(name, cond, got) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond ? "" : "  -> " + JSON.stringify(got)));
  if (!cond) fails.push(name);
}
const wait = ms => new Promise(r => setTimeout(r, ms));
const settle = async () => { for (let i = 0; i < 25; i++) await wait(0); };
const last = a => a[a.length - 1];

const PC = { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36" };
const IPHONE = { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15", platform: "iPhone", maxTouchPoints: 5 };

let runs, recorders, posts, fixes, answers, micGate, listeners = {};
class SR {
  constructor() { runs.push(this); }
  start() {}
  stop() { setTimeout(() => this.onend && this.onend(), 0); }
  abort() {}
  say(text) { this.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: text }], { isFinal: true })] }); }
}
class Rec {
  constructor() { this.state = "inactive"; this.mimeType = "audio/webm"; recorders.push(this); }
  start() { this.state = "recording"; }
  stop() { this.state = "inactive"; setTimeout(() => this.give(), 0); }
  give() { this.ondataavailable({ data: new Blob([new Uint8Array(4000)]) }); this.onstop && this.onstop(); }
}
function setNav(nav) {
  Object.defineProperty(globalThis, "navigator", {
    value: Object.assign({}, nav, { mediaDevices: { getUserMedia: () => micGate.then(() => {
      const track = { readyState: "live", stop() { this.readyState = "ended"; } };
      return { getTracks: () => [track], track };
    }) } }), configurable: true, writable: true });
}
// A page just real enough for hint(): one text box in a row.
function node(tag) {
  const cls = new Set();
  return { tag, style: {}, kids: [], attrs: {}, value: "", textContent: "", offsetTop: 3, offsetLeft: 5, clientTop: 0, clientLeft: 0,
    clientWidth: 300, parentNode: null, nextSibling: null,
    classList: { add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c) },
    setAttribute(k, v) { this.attrs[k] = v; },
    insertBefore(n) { n.parentNode = this; this.kids.push(n); },
    remove() { const p = this.parentNode; if (p) p.kids = p.kids.filter(x => x !== this); this.parentNode = null; } };
}
global.getComputedStyle = () => ({ position: "static", font: "16px x", padding: "8px", lineHeight: "24px", textAlign: "left" });
global.document = { hidden: false, documentElement: { getAttribute: () => "vi" }, createElement: node,
  addEventListener(t, f) { (listeners[t] = listeners[t] || []).push(f); },
  removeEventListener(t, f) { listeners[t] = (listeners[t] || []).filter(x => x !== f); } };
global.window = { SpeechRecognition: SR, t: k => k };
global.MediaRecorder = Rec;
const json = v => Promise.resolve({ json: () => Promise.resolve(v) });
global.fetch = (url, init) => {
  url = String(url);
  if (url.indexOf("/voice/ear") !== -1) return json({ kind: "upload" });
  if (url.indexOf("/stt/fix") !== -1) { const b = JSON.parse(init.body); fixes.push(b); return json({ ok: true, text: "[" + b.text + "]" }); }
  posts.push(init.body);
  const a = answers.length > 1 ? answers.shift() : answers[0];
  return a === "down" ? Promise.reject(new Error("network")) : a === "html" ? Promise.resolve({ json: () => Promise.reject(new Error("not json")) }) : json(a);
};

let D;
async function press(nav, more, keep) {
  runs = []; recorders = []; posts = []; fixes = [];
  micGate = Promise.resolve();
  setNav(nav);
  if (!keep) {
    delete require.cache[require.resolve(path.join(ROOT, "dashboard/dictate.js"))];
    D = require(path.join(ROOT, "dashboard/dictate.js"));
    await D.warm();
    D.tailMs = 0; D.retryMs[0] = 0; D.retryMs[1] = 0;
  }
  const out = { states: [], texts: [], errors: [] };
  out.d = D.create(Object.assign({ onText: (t, f) => out.texts.push([t, !!f]), onState: s => out.states.push(s),
    onError: c => out.errors.push(c), onStream: () => {} }, more));
  out.d.start(); await settle();
  return out;
}

(async () => {
  // 1. A computer: the ear's text wins, the browser's words go along as the second hearing.
  answers = [{ ok: true, text: "Check inventory giúp anh." }];
  let t = await press(PC);
  runs[0].say("check in vento giúp anh");
  await wait(30);
  t.d.stop(); await settle();
  check("the recording says how long it is", /^\d+$/.test(posts[0].get("seconds")), posts[0].get("seconds"));
  check("one segment: the draft goes with it", posts[0].get("draft") === "check in vento giúp anh");
  check("the rewrite reads the ear's text and the browser's words",
    fixes.length === 1 && fixes[0].text === "Check inventory giúp anh." && fixes[0].other === "check in vento giúp anh" && fixes[0].quick === true, fixes);

  // 2. The server set the ear's text aside: the browser's words are the sentence, the ear's text the second hearing.
  answers = [{ ok: false, ly_do: "lech_ban_nhap", other: "Check inventory giúp anh." }];
  t = await press(PC);
  runs[0].say("chết in ven tô giúp anh");
  t.d.stop(); await settle();
  check("a set-aside hearing is not thrown away",
    fixes.length === 1 && fixes[0].text === "chết in ven tô giúp anh" && fixes[0].other === "Check inventory giúp anh." && fixes[0].quick === false, fixes);

  // 3. A dropped upload is sent again.
  answers = ["down", { ok: true, text: "Nghe được rồi." }];
  t = await press(PC);
  runs[0].say("nghe được rồi");
  t.d.stop(); await settle();
  check("an upload the network dropped is sent again and lands", posts.length === 2 && last(t.texts)[0] === "[Nghe được rồi.]" && !t.errors.length, t);

  // 4. The ear stays down on a computer: the browser's words land, no error.
  answers = ["html"];
  t = await press(PC);
  runs[0].say("câu trình duyệt nghe");
  t.d.stop(); await settle();
  check("ear down, computer: asked twice, then the browser's words land",
    posts.length === 2 && last(t.texts)[0] === "[câu trình duyệt nghe]" && !t.errors.length && fixes[0].other === undefined, [posts.length, t]);

  // 5. The ear stays down on a phone: asked three times, and the note is not "nothing was heard".
  answers = [{ ok: false, ly_do: "loi" }];
  t = await press(IPHONE);
  check("phone with an ear: records only", recorders.length === 1 && runs.length === 0);
  t.d.stop(); await settle();
  check("ear down, phone: asked three times", posts.length === 3, posts.length);
  check("ear down, phone: the error says the words were not written down", t.errors.join() === "ear" && last(t.states) === "idle", t);
  // The next press must be able to write: the browser's recognizer.
  t = await press(IPHONE, null, true);
  check("the next press on that phone uses the browser's recognizer", runs.length === 1 && recorders.length === 0);
  runs[0].say("lần này có chữ");
  t.d.stop(); await settle();
  check("... and its words land", last(t.texts)[0] === "[lần này có chữ]");
  t = await press(IPHONE, null, true);
  t.d.stop(); await settle();
  t = await press(IPHONE, null, true);
  check("a browser press that heard nothing goes back to the ear", runs.length === 0 && recorders.length === 1);
  t.d.cancel(); await settle();

  // 6. The ear answered but heard no speech: that is "nothing", asked once.
  answers = [{ ok: false, ly_do: "khong_nghe_ro" }];
  t = await press(IPHONE);
  t.d.stop(); await settle();
  check("no speech in the recording: 'nothing', no second upload", t.errors.join() === "nothing" && posts.length === 1, [t.errors, posts.length]);

  // 7. Two segments on a phone, one of them lost: the rest lands and the owner is told.
  answers = [{ ok: true, text: "Đoạn một." }, { ok: false, ly_do: "thieu_key" }];
  t = await press(IPHONE);
  document.hidden = true;
  recorders[0].state = "inactive"; recorders[0].give();
  document.hidden = false;
  (listeners.visibilitychange || []).slice().forEach(f => f()); await settle();
  t.d.stop(); await settle();
  check("a lost segment: the rest lands and it is reported", t.errors.join() === "ear_part" && last(t.texts)[0] === "[Đoạn một.]" && posts.length === 2, t);
  check("several segments: no draft next to a piece", posts.every(p => p.get("draft") === ""));

  // 8. The tail: the recorder still runs right after stop, then it is heard.
  answers = [{ ok: true, text: "Trọn câu." }];
  t = await press(IPHONE);
  D.tailMs = 40;
  t.d.stop();
  check("stop: transcribing at once, the recorder still catches the last word", last(t.states) === "transcribing" && recorders[0].state === "recording", t.states);
  await wait(90); await settle();
  check("... then it is stopped and heard", recorders[0].state === "inactive" && last(t.texts)[0] === "[Trọn câu.]");
  D.tailMs = 40;
  t = await press(IPHONE, null, true);
  t.d.stop(); t.d.cancel(); await wait(90); await settle();
  check("X during the tail drops the recording", !t.texts.length && last(t.states) === "idle" && posts.length === 0);

  // 9. The mic takes a while to open.
  let open;
  const gate = new Promise(r => { open = r; });
  runs = []; recorders = []; posts = [];
  setNav(PC); micGate = gate; D.tailMs = 0;
  t = { states: [], errors: [] };
  t.d = D.create({ onState: s => t.states.push(s), onError: c => t.errors.push(c), onStream: () => {} });
  t.d.start(); await settle();
  check("not listening while the mic is still opening", t.states.length === 0, t.states);
  t.d.stop(); await settle();
  check("stop before the mic is open drops the run, no error", last(t.states) === "idle" && !t.errors.length, t);
  open(); await settle();
  check("... and the mic does not start recording afterwards", !recorders.some(r => r.state === "recording") && last(t.states) === "idle");

  // 10. The empty box says which step it is.
  const row = node("div"), box = node("textarea");
  row.kids.push(box); box.parentNode = row;
  const said = () => row.kids.filter(k => k.className === "dict-hint").map(k => k.textContent).join("|");
  let go;
  micGate = new Promise(r => { go = r; });
  answers = [{ ok: true, text: "Xong." }];
  const steps = [];
  let d = D.create({ box: () => box, onStream: () => {}, onState: () => {}, onText: (x, f) => { if (!f) box.value = x; } });
  d.start(); steps.push(said());
  go(); await settle(); steps.push(said());
  check("the box's own placeholder steps aside", box.classList.contains("dict-blank"));
  last(runs).say("chữ"); steps.push(said());
  box.value = "";
  d.stop(); steps.push(said());
  await settle(); steps.push(said());
  check("the box says: opening, listening, nothing once words are in it, writing, nothing",
    steps.join() === "dict.hint_opening,dict.hint_listening,,dict.hint_transcribing,", steps);
  check("... and gives the placeholder back", !box.classList.contains("dict-blank"));

  // Two boxes: the first one's words are still being written when a second one starts to record.
  const row2 = node("div"), box2 = node("textarea");
  row2.kids.push(box2); box2.parentNode = row2;
  const said2 = () => row2.kids.filter(k => k.className === "dict-hint").map(k => k.textContent).join("|");
  let heard;
  box.value = "";
  const slow = new Promise(r => { heard = r; }), quick = globalThis.fetch;
  globalThis.fetch = (...a) => slow.then(() => quick(...a));
  answers = [{ ok: true, text: "Xong." }];
  d = D.create({ box: () => box, onStream: () => {}, onState: () => {}, onText: () => {} });
  d.start(); await settle();
  const first = last(runs);
  d.stop(); first.say("muộn");
  check("words that arrive after stop do not turn the line back to listening", said() === "dict.hint_transcribing", said());
  await settle();
  const d2 = D.create({ box: () => box2, onStream: () => {}, onState: () => {}, onText: () => {} });
  d2.start(); await settle();
  const before = said2();
  d.hint();
  check("drawn anew while another box records: that one keeps its line", said2() === before && said() === "", [said(), said2()]);
  heard(); await settle();
  check("a box that ends leaves the line of the box recording now", !d.busy() && before === "dict.hint_listening" && said2() === before, [before, said2()]);
  d2.cancel(); await settle();
  check("... which goes away with its own recording", said2() === "");
  globalThis.fetch = quick;

  // 11. Every screen: the words of the notes, the hint, and no half sentence sent by itself.
  const read = f => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
  setNav(PC);
  check("error codes map to their notes", ["ear", "ear_part", "denied", "service", "unsupported", "failed", "odd"].map(D.errorKey).join()
    === "dict.ear,dict.ear_part,dict.denied,dict.service,dict.unsupported,dict.failed,dict.failed");
  for (const lang of ["vi", "en"]) {
    const dict = JSON.parse(read("i18n/" + lang + ".json"));
    check(lang + ".json has the new texts", ["ear", "ear_part", "hint_opening", "hint_listening", "hint_transcribing"].every(k => dict["dict." + k]));
  }
  // The one recorder of every chat box (test_dictate_same_bar.js runs it).
  const bar = read("composer-dictate.js");
  check("composer-dictate.js: the shared notes and the hint in the box", /\.errorKey\(code\)/.test(bar) && /box: function \(\)/.test(bar));
  check("composer-dictate.js: a text with a piece missing is not sent by itself", /onError: function \(code\) \{[^}]*\bS\.sendAfter = false;/.test(bar)
    && !/if \([^)]*\) S\.sendAfter = false/.test(bar));
  for (const f of ["teams.js", "conversations.js", "inbox-agent-chat.js"]) check(f + ": records through it", /\bC\.attach\(\{/.test(read(f)));
  check("composer: opening is its own state, the clock starts at listening",
    /drawState\("opening"\)/.test(read("composer-dictate.js")) && /if \(st === "listening" && !S\.clock\)/.test(read("composer-dictate.js")));

  console.log(fails.length ? "\nFAILED (" + fails.length + ")" : "\nALL PASS");
  process.exit(fails.length ? 1 : 0);
})();
