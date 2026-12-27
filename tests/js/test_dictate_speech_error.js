/* A browser speech-recognition error does not end a recording the ear is still making (#2127).

       node tests/js/test_dictate_speech_error.js

   A computer with an upload ear runs Web Speech (live text) and the recorder side by side. Chrome's recognizer can
   fail on its own ("network"), then fires onend. Before the fix that error showed "failed" and onend called finish(),
   which stopped and uploaded the recorder before the owner pressed stop. Pins:
   - "network" then onend with a live recorder: no error, still listening, the recorder still running, nothing sent;
   - stop then sends the recording once, goes transcribing, lands the ear's text and ends idle;
   - that recording goes without the browser's draft: the draft stopped at the error, and the server rejected an ear
     text that went on past it as "not matching the draft", keeping the cut sentence instead (#2195);
   - a run with no error still sends its draft;
   - with no recorder (Web Speech only) the same error still ends the run with "failed";
   - "not-allowed" still ends the run with "denied", even with a recorder;
   - a recognizer that ends at once, again and again, or whose service is off, leaves the recording alone (2026-12-27). */
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const fails = [];
function check(name, cond, got) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || got === undefined ? "" : "  -> " + JSON.stringify(got)));
  if (!cond) fails.push(name);
}
const tick = () => new Promise(r => setTimeout(r, 0));
const settle = async () => { for (let i = 0; i < 12; i++) await tick(); };

const PC = { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36" };

let runs = [], recorders = [], calls = [], drafts = [], ear = "upload";
class FakeSR {
  constructor() { runs.push(this); }
  start() {}
  stop() { setTimeout(() => this.onend && this.onend(), 0); }
  abort() {}
  say(text) { this.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: text }], { isFinal: false })] }); }
  fail(code) { this.onerror && this.onerror({ error: code }); this.onend && this.onend(); }
}
class Rec {
  constructor() { this.state = "inactive"; this.mimeType = "audio/webm"; recorders.push(this); }
  start() { this.state = "recording"; this.ondataavailable({ data: new Blob([new Uint8Array(4000)]) }); }
  stop() { this.state = "inactive"; setTimeout(() => this.onstop && this.onstop(), 0); }
}
Object.defineProperty(globalThis, "navigator", {
  value: Object.assign({}, PC, { mediaDevices: { getUserMedia: () => Promise.resolve({ getTracks: () => [{ stop() {} }] }) } }),
  configurable: true, writable: true,
});
global.window = { SpeechRecognition: FakeSR };
global.MediaRecorder = Rec;
const json = v => Promise.resolve({ json: () => Promise.resolve(v) });
global.fetch = (url, init) => {
  url = String(url);
  if (/\/stt$/.test(url)) drafts.push(init.body.get("draft"));
  if (url.indexOf("/voice/ear") !== -1) return json({ kind: ear });
  if (url.indexOf("/stt/fix") !== -1) { calls.push("fix"); return json({ ok: true, text: "Javis đã nghe hết rồi." }); }
  if (url.indexOf("/stt") !== -1) { calls.push("stt"); return json({ ok: true, text: "javis đã nghe hết rồi" }); }
  return json({});
};
function fresh() {
  delete require.cache[require.resolve(path.join(ROOT, "dashboard/dictate.js"))];
  // No tail after stop here: test_dictate_no_lost_words.js covers it.
  return Object.assign(require(path.join(ROOT, "dashboard/dictate.js")), { tailMs: 0 });
}
async function begin(kind) {
  runs = []; recorders = []; calls = []; drafts = []; ear = kind;
  const D = fresh(), out = { states: [], texts: [], errors: [] };
  await D.warm();
  out.d = D.create({ onText: (t, f) => out.texts.push([t, !!f]), onState: s => out.states.push(s),
    onError: c => out.errors.push(c) });
  out.d.start(); await settle();
  return out;
}
const last = a => a[a.length - 1];

(async () => {
  // 1. A computer with an ear: the recognizer fails on its own, the recording goes on.
  let t = await begin("upload");
  check("Web Speech and the recorder both run", runs.length === 1 && recorders.length === 1 && last(t.states) === "listening");
  runs[0].say("javis đã nghe");
  runs[0].fail("network"); await settle();
  check("a network error shows no failure while the recorder runs", t.errors.length === 0);
  check("still listening after the recognizer ended", last(t.states) === "listening" && t.d.active());
  check("the recorder is still recording", recorders.length === 1 && recorders[0].state === "recording");
  check("nothing was sent to the ear yet", calls.length === 0);
  check("the recognizer was not started again", runs.length === 1);
  t.d.stop(); await settle();
  check("stop sends the recording once", calls.filter(c => c === "stt").length === 1);
  check("stop goes transcribing, then idle",
    t.states.filter(s => s === "transcribing").length === 1 && last(t.states) === "idle");
  check("the ear's text lands as the final text", last(t.texts)[1] && last(t.texts)[0] === "Javis đã nghe hết rồi.");
  check("still no error after stop", t.errors.length === 0);
  check("the partial draft is not sent with the recording (#2195)", drafts.length === 1 && drafts[0] === "", drafts);

  // 1b. No error: the draft goes with the recording, as before.
  t = await begin("upload");
  runs[0].say("javis đã nghe hết rồi");
  t.d.stop(); await settle();
  check("no error: the draft is sent with the recording", drafts.length === 1 && drafts[0] === "javis đã nghe hết rồi", drafts);

  // 2. Web Speech only (no ear): the same error still ends the run with "failed".
  t = await begin("");
  check("no ear: no recorder", runs.length === 1 && recorders.length === 0);
  runs[0].fail("network"); await settle();
  check("no ear: the network error shows failed", t.errors.indexOf("failed") !== -1);
  check("no ear: the run ends idle", last(t.states) === "idle" && !t.d.active());

  // 3. The mic is refused: the run ends even with a recorder.
  t = await begin("upload");
  runs[0].fail("not-allowed"); await settle();
  check("not-allowed still shows denied", t.errors.indexOf("denied") !== -1);
  check("not-allowed still ends the run", !t.d.active() && recorders[0].state === "inactive" && last(t.states) !== "listening");

  // 4. A recognizer that ends the moment it starts, every time and with no error (a browser without the speech service,
  // another page using it): the recording goes on without live text instead of ending a third of a second later.
  const endAtOnce = async () => { for (let i = 0; i < 400 && runs.length > i; i++) { runs[i].onend(); } await settle(); };
  t = await begin("upload");
  await endAtOnce();
  check("a recognizer that keeps ending at once does not end the recording", t.d.active() && last(t.states) === "listening"
    && recorders[0].state === "recording" && !t.errors.length && !calls.length, t);
  check("it is not started over and over", runs.length <= 10, runs.length);
  t.d.stop(); await settle();
  check("the ear still writes it all down", last(t.texts)[0] === "Javis đã nghe hết rồi." && last(t.states) === "idle");
  check("without a draft of what the recognizer missed", drafts.length === 1 && drafts[0] === "", drafts);

  // ... and with nothing else to listen with, the note says the browser cannot do it, not "speak closer to the mic".
  t = await begin("");
  await endAtOnce();
  check("no ear: the run ends and names the browser", t.errors.join() === "unsupported" && last(t.states) === "idle", t.errors);

  // A recognizer that listened for a while and ended (a silence) starts again as before.
  const realNow = Date.now;
  t = await begin("upload");
  for (let i = 0; i < 20; i++) { Date.now = () => realNow() + (i + 1) * 9000; runs[i].onend(); }
  Date.now = realNow;
  check("a long recording with pauses keeps its live text", runs.length === 21 && last(t.states) === "listening", runs.length);
  t.d.cancel(); await settle();

  // 5. The speech service is switched off on a computer whose recorder runs: the same, no error.
  t = await begin("upload");
  runs[0].fail("service-not-allowed"); await settle();
  check("a speech service that is off does not end the recording either", t.d.active() && !t.errors.length && recorders[0].state === "recording");
  t.d.cancel(); await settle();

  console.log(fails.length ? "\nFAILED (" + fails.length + ")" : "\nALL PASS");
  process.exit(fails.length ? 1 : 0);
})();
