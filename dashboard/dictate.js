/* dictate.js - the ear of every mic that turns speech into text (0.176.0). composer-dictate.js draws it on the chat
   boxes, editor-dictate.js in the note editor. NOT the voice call (voice.js): no turn taking, nothing read aloud.

   Engines, picked per press (plan):
   - Web Speech (Chrome, Edge, Safari): live text while speaking, one language only.
   - An ear (GET /voice/ear says "upload"): the recording goes to POST /stt on stop, where a speech model hears it. Its
     text is better, above all for Vietnamese with English in it, so it wins over the browser's.
   - A computer runs both side by side. A PHONE lets only ONE thing capture the mic (0.339.0): with an ear it only
     records, without one it only runs Web Speech (no level meter).
   Then POST /stt/fix rewrites the sentence in context (server/transcript_fix.py), `quick` when an ear heard it. It gets
   both hearings: when they agree the words stay (server/heard_words.py), and what one dropped may be whole in the
   other. Any trouble keeps the words as heard.

   What browsers do, learned on real devices:
   - iOS opens a mic only during a tap (0.419.0): the ear is asked in the background and remembered (localStorage), so
     a press never waits for the network first. iOS also gets one utterance per run; restarts string them together.
   - Chrome on some Android phones hands every result back as the WHOLE sentence so far (2026-11-05): the text is
     rebuilt from the whole result list on every event (buildRun).
   - rec.stop() may never answer, onstop may never fire, /stt may hang: every wait has a limit (0.409.0). A second
     stop forces the end, X closes the bar at once.
   - In the background (2026-11-08) a recognizer run the browser cuts is parked and starts again when the page is
     back; a recorder the phone stops keeps its audio as a segment and a new one opens on return.
   - A recognizer may die, or end the moment it starts, again and again: a live recording goes on without it.
   - An ear that does not answer is asked again (RETRY_MS). Still nothing: the browser's words land, or the note says
     the words were not written down ("ear", "ear_part"). A phone then runs the browser's recognizer for a while.
   - The recorder runs TAIL_MS longer than the press on stop: the end of the last word used to be cut.

   localStorage "javis.debug.dictate" = "1" prints the results and how long each step took. joinText and buildRun are
   pure so node tests can run them. */
(function () {
  "use strict";

  // The words go after what was already typed, separated by one space (none when the box was empty or already ends
  // in whitespace).
  function joinText(base, spoken) {
    base = String(base == null ? "" : base);
    spoken = String(spoken == null ? "" : spoken).trim();
    if (!spoken) return base;
    if (!base) return spoken;
    return base + (/\s$/.test(base) ? "" : " ") + spoken;
  }

  // Words only, for comparing two pieces: case, punctuation and spacing differ between drafts of the same sentence.
  function wordsOf(s) {
    return String(s == null ? "" : s).toLowerCase().replace(/[.,!?;:\u2026"\u201c\u201d]/g, " ").replace(/\s+/g, " ").trim();
  }

  // The run's text from its whole result list (`results[i][0].transcript`, `results[i].isFinal`). With `android`, a
  // neighbour that repeats the entry before it is skipped, and one that grows it replaces it. Known limit: "có" then
  // "có lẽ tôi đi" is read as one sentence grown.
  function buildRun(results, android) {
    var out = [];
    var n = results && results.length ? results.length : 0;
    for (var i = 0; i < n; i++) {
      var r = results[i];
      var t = String((r && r[0] && r[0].transcript) || "").trim();
      if (!t) continue;
      if (android && out.length) {
        var prev = wordsOf(out[out.length - 1]), cur = wordsOf(t);
        if (cur === prev) continue;
        if (prev && cur.indexOf(prev + " ") === 0) { out[out.length - 1] = t; continue; }
      }
      out.push(t);
    }
    return out.reduce(joinText, "");
  }

  // Set localStorage "javis.debug.dictate" to "1" to print each result list in the console: the shape real phones
  // send is what decides the rules above.
  function debugOn() {
    try { return typeof localStorage !== "undefined" && localStorage.getItem("javis.debug.dictate") === "1"; }
    catch (e) { return false; }
  }

  function langTag() {
    try {
      var l = (document.documentElement.getAttribute("lang") || "").toLowerCase();
      if (l.indexOf("en") === 0) return "en-US";
    } catch (e) { /* node */ }
    return "vi-VN";
  }

  function pageHidden() {
    try { return typeof document !== "undefined" && !!document.hidden; } catch (e) { return false; }
  }

  // Restarts of a run the browser ended by itself. iOS ends a run after every utterance, so the cap is generous; the
  // composer stops the whole recording after five minutes anyway.
  var MAX_RESTARTS = 200;
  var MAX_RUSHED = 5;   // runs in a row that ended at once: this browser's recognizer is not going to listen

  // How long a run waits for the browser before it ends by itself (0.409.0): onend after rec.stop(), onstop after
  // MediaRecorder.stop(), and the answer of POST /stt.
  var END_WAIT_MS = 1500;
  var STT_WAIT_MS = 45000;
  // The waits before an ear that did not answer is asked again. The second only when no browser text can stand in.
  var RETRY_MS = [1000, 4000];
  var TAIL_MS = 250;
  // How long a phone leaves an ear alone that did not answer.
  var EAR_REST_MS = 300000;
  function wait(ms) { return new Promise(function (done) { setTimeout(done, ms); }); }

  // Speech needs far less than the browser's default recording bitrate (about 128 kbit/s in Chrome): 32 kbit/s Opus
  // is what voice messages use, the ear hears it just as well, and the upload is about a quarter of the size.
  // Only where the browser records Opus and not on iOS, whose recorder (AAC in mp4) is left exactly as it was.
  // `MR` and `nav` are injectable for node tests. Returns undefined for "construct it as before".
  var SPEECH_BITRATE = 32000;
  function recorderOptions(MR, nav) {
    MR = MR || (typeof MediaRecorder !== "undefined" ? MediaRecorder : null);
    try {
      if (!MR || isIOS(nav) || typeof MR.isTypeSupported !== "function") return undefined;
      if (!MR.isTypeSupported("audio/webm;codecs=opus")) return undefined;
      return { mimeType: "audio/webm;codecs=opus", audioBitsPerSecond: SPEECH_BITRATE };
    } catch (e) { return undefined; }
  }

  // The last answer of GET /voice/ear survives a reload (2026-11-22, see the note at the top). Only "upload" or "".
  var EAR_KEY = "javis.dictate.ear";
  function storedEar() {
    try {
      var v = typeof localStorage !== "undefined" ? localStorage.getItem(EAR_KEY) : null;
      return v === "upload" || v === "" ? v : null;
    } catch (e) { return null; }
  }
  function storeEar(v) {
    try { if (typeof localStorage !== "undefined") localStorage.setItem(EAR_KEY, v); } catch (e) { /* private mode */ }
  }

  var earKind = storedEar();   // cached answer of GET /voice/ear: "upload", "" (none) or null (not asked yet)
  var earAt = 0;        // asked again after a minute, so a key added on the Models page counts without a reload
  var earDownAt = 0;    // when a press got no answer from it
  function askEar() {
    var fresh = earKind !== null && earAt > 0 && Date.now() - earAt < 60000;
    if (fresh || typeof fetch !== "function") return Promise.resolve(earKind || "");
    return fetch("/voice/ear", { credentials: "same-origin" }).then(function (r) { return r.json(); })
      .then(function (j) {
        earKind = j && j.kind === "upload" ? "upload" : ""; earAt = Date.now(); storeEar(earKind); return earKind;
      },
        // A network hiccup is not "the server has no ear": keep what we knew (0.419.0).
        function () { if (earKind === null) earKind = ""; earAt = Date.now(); return earKind; });
  }

  // Ask in the background so a press finds the answer already there and can open the mic inside the tap (0.419.0).
  // 2026-11-22: right away as well, not only 1.5 seconds after load: a press in the first seconds needs it too.
  function warmEar() { try { askEar(); } catch (e) { /* the next press asks again */ } }
  if (typeof document !== "undefined" && typeof window !== "undefined" && window.addEventListener) {
    setTimeout(warmEar, 0);
    window.addEventListener("load", function () { setTimeout(warmEar, 1500); });
    document.addEventListener("visibilitychange", function () { if (!document.hidden) warmEar(); });
  }

  function recognizer() {
    return (typeof window !== "undefined" && (window.SpeechRecognition || window.webkitSpeechRecognition)) || null;
  }

  // iPhone, iPad (iPadOS reports itself as a Mac with touch) or Android. `nav` is injectable for node tests.
  function isIOS(nav) {
    nav = nav || (typeof navigator !== "undefined" ? navigator : {});
    var ua = String(nav.userAgent || "");
    return /iP(hone|ad|od)/.test(ua) || (nav.platform === "MacIntel" && (nav.maxTouchPoints || 0) > 1);
  }
  function isAndroid(nav) {
    nav = nav || (typeof navigator !== "undefined" ? navigator : {});
    return /Android/i.test(String(nav.userAgent || ""));
  }
  function isPhone(nav) {
    nav = nav || (typeof navigator !== "undefined" ? navigator : {});
    return isIOS(nav) || /Android/i.test(String(nav.userAgent || ""));
  }

  // Which engines one press runs: { speech, record, meter }. A computer runs Web Speech and the recorder side by
  // side; a phone runs exactly one capture (see the 0.339.0 note at the top). Pure, for node tests.
  function plan(o) {
    var canRecord = !!(o.ear === "upload" && o.mediaRecorder);
    if (!o.phone) return { speech: !!o.speech, record: canRecord, meter: !!o.wantMeter };
    if (canRecord) return { speech: false, record: true, meter: !!o.wantMeter };
    return { speech: !!o.speech, record: false, meter: false };
  }

  // The empty text box says what is going on, on a layer over it: its own placeholder belongs to chat-suggest.js.
  // `who` is the recording it is about: only one that starts takes the line away from another box.
  var hintEl = null, hintBox = null, hintHost = null, hintWho = null;
  function hint(box, st, who) {
    if (hintWho !== who && (hintWho ? st !== "opening" : st === "idle")) return;
    if (hintEl) hintEl.remove();
    if (hintBox) hintBox.classList.remove("dict-blank");
    if (hintHost) hintHost.style.position = "";
    hintEl = hintBox = hintHost = hintWho = null;
    if (!box || !box.parentNode || st === "idle" || box.value) return;
    var host = box.parentNode, cs = getComputedStyle(box), key = "dict.hint_" + st;
    // Placed against the box's own row, so a line that shows up above the row does not leave the hint behind.
    if (getComputedStyle(host).position === "static") { host.style.position = "relative"; hintHost = host; }
    hintEl = document.createElement("div");
    hintEl.className = "dict-hint";
    hintEl.setAttribute("role", "status");
    hintEl.textContent = window.t ? window.t(key) : key;
    ["font", "padding", "lineHeight", "textAlign"].forEach(function (p) { hintEl.style[p] = cs[p]; });
    hintEl.style.top = (box.offsetTop + box.clientTop) + "px";
    hintEl.style.left = (box.offsetLeft + box.clientLeft) + "px";
    hintEl.style.width = box.clientWidth + "px";
    hintBox = box;
    hintWho = who;
    box.classList.add("dict-blank");
    host.insertBefore(hintEl, box.nextSibling);
  }

  // opts: onText(text, final) gets the WHOLE spoken text so far; onState("listening" | "transcribing" | "idle");
  // session() (optional) the id of the chat the words go to, sent with the recording so the server hears with the ear
  // of the model that chat runs on; box() (optional) the text box the words go to, for hint();
  // onError(code), see errorKey: "nothing" only when no other error was reported, "ear" when a recording was made and
  // nobody wrote it down, "ear_part" when a piece of it is missing (the caller must not send that text by itself);
  // onStream(stream | null) when given also opens the mic for a level meter
  // even without an upload ear (0.230.0); onHeard("sound" | "silence" | "result") the recognizer's own events
  // (2026-11-22), for a wave when there is no mic stream to measure. Returns { start, stop, cancel, active, busy, hint }.
  function create(opts) {
    opts = opts || {};
    var rec = null, media = null, stream = null, chunks = [], on = false, spoken = "", cancelled = false;
    var finishing = false;
    // 2026-11-13: set by stop(). `early` is the recording already on its way to the ear while the recognizer closes;
    // `busyShown` says the caller was already told "transcribing"; `stopAt` times the steps for the debug line.
    // `closing`: stop was pressed and the recognizer has not closed yet, so a new recording must not start.
    var early = null, busyShown = false, stopAt = 0, closing = false;
    // Background (2026-11-08): recorder audio cut off by the phone, a recognizer run parked until the page is visible.
    var segments = [], parked = false, SRnow = null, planNow = null, mime = "audio/webm";
    var opened = false, recAt = 0, dataAt = 0;   // the mic is really open; when the recorder started and gave its audio
    var said = "idle";
    var show = function (s) { said = s; try { if (opts.box) hint(opts.box(), s, opts); } catch (e) { /* only a hint */ } };
    var state = function (s) { opened = s === "listening"; if (opts.onState) opts.onState(s); show(s); };
    var reported = false;   // an error was already shown for this press: "nothing" would only hide it
    var deaf = false;   // recognizer died, recorder on: a partial draft is not sent (#2195)
    var rushed = 0;     // recognizer runs in a row that ended at once
    // The recorder hears everything by itself: it goes on whatever happens to the recognizer.
    var recording = function () { return !!(planNow && planNow.record && media); };
    var err = function (c) {
      if (c === "nothing" && reported) return;
      reported = true;
      if (opts.onError) opts.onError(c);
    };

    function stopStream() {
      if (stream) {
        try { stream.getTracks().forEach(function (t) { t.stop(); }); } catch (e) {}
        if (opts.onStream) opts.onStream(null);
      }
      stream = null;
    }

    // Stops the recorder a moment after the press and has every segment heard, in order (2026-11-08):
    // { text, other: what an ear wrote that does not match the browser's words, lost: a segment nobody wrote down }.
    function hear() {
      var m = media, ms = m && m.state === "recording" ? api.tailMs : 0;
      if (!ms) return stopRecorder().then(uploadAll);
      return wait(ms).then(function () { return media === m ? stopRecorder().then(uploadAll) : {}; });
    }

    function uploadAll(segs) {
      var out = { text: "", other: "", lost: false };
      // The browser's words cover the whole recording: next to one piece of it they would look like another sentence.
      var draft = deaf || segs.length > 1 ? "" : spoken;
      return segs.reduce(function (p, seg) {
        return p.then(function () { return upload(seg, draft, 0); }).then(function (r) {
          out.text = joinText(out.text, r.text);
          out.other = joinText(out.other, r.other);
          out.lost = out.lost || !!r.lost;
        });
      }, Promise.resolve()).then(function () { return out; });
    }

    function upload(seg, draft, tried) {
      var blob = seg.blob;
      if (blob.size < 2000 || cancelled) return Promise.resolve({});
      var fd = new FormData();
      var ext = /mp4/.test(blob.type) ? "m4a" : /ogg/.test(blob.type) ? "ogg" : "webm";
      fd.append("file", blob, "voice." + ext);
      fd.append("lang", "auto");
      fd.append("draft", draft);
      fd.append("seconds", String(Math.round(seg.seconds)));
      // The chat being dictated into (2026-11-08): a partner's chat hears with the ear of that partner's own model.
      var sid = chatId();
      if (sid) fd.append("session", sid);
      var ctl = typeof AbortController !== "undefined" ? new AbortController() : null, late = false;
      var t = ctl ? setTimeout(function () { late = true; try { ctl.abort(); } catch (e) {} }, STT_WAIT_MS) : 0;
      return fetch("/stt", { method: "POST", body: fd, credentials: "same-origin", signal: ctl ? ctl.signal : undefined })
        .then(function (r) { return r.json(); })
        .then(function (d) { return d || {}; }, function () { return { ly_do: late ? "late" : "loi" }; })
        .then(function (d) {
          clearTimeout(t);
          var why = d.ly_do || "loi";
          if (d.ok) return { text: String(d.text || "").trim() };
          if (why === "khong_nghe_ro" || why === "rong") return {};
          if (why === "lech_ban_nhap") return { other: String(d.other || "") };
          if (why !== "loi" || cancelled || tried >= (draft ? 1 : RETRY_MS.length)) return { lost: true };
          return wait(RETRY_MS[tried]).then(function () { return upload(seg, draft, tried + 1); });
        });
    }

    // Opens the mic when something needs it: the recorder (upload ear) or the caller's level meter.
    function openMic(record, noMeter, quiet) {
      if (typeof navigator === "undefined" || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        return Promise.resolve(false);
      }
      if (record && typeof MediaRecorder === "undefined") record = false;
      var meter = !!opts.onStream && !noMeter;
      if (!record && !meter) return Promise.resolve(false);
      return navigator.mediaDevices.getUserMedia({ audio: true }).then(function (s) {
        stream = s; chunks = [];
        if (meter) opts.onStream(s);
        if (record) {
          var ro = recorderOptions();
          // A browser that refuses the options still records, at its own default.
          try { media = ro ? new MediaRecorder(s, ro) : new MediaRecorder(s); }
          catch (e) { media = new MediaRecorder(s); }
          mime = media.mimeType || mime;
          media.ondataavailable = function (e) { if (e.data && e.data.size) { chunks.push(e.data); dataAt = Date.now(); } };
          media.start();
          recAt = Date.now();
        }
        return true;
      }, function () { if (record && !quiet) err("denied"); return false; });
    }

    // What the current recorder holds becomes one finished segment.
    function bank(m) {
      if (chunks.length) segments.push({ blob: new Blob(chunks, { type: (m && m.mimeType) || mime }),
        seconds: Math.max(0, dataAt - recAt) / 1000 });
      chunks = [];
    }

    // Resolves to every segment recorded in this run (2026-11-08: a recorder the phone already stopped in the
    // background still hands over its audio instead of losing it).
    function stopRecorder() {
      return new Promise(function (resolve) {
        var all = function () { var s = segments; segments = []; return s; };
        if (!media || media.state === "inactive") { bank(media); media = null; stopStream(); resolve(all()); return; }
        var m = media, done = false;
        var end = function () {
          if (done) return;
          done = true;
          stopStream();
          bank(m);
          resolve(all());
          media = null;
        };
        m.onstop = end;
        // Some phones never fire onstop: keep what was recorded so far instead of waiting forever.
        setTimeout(end, END_WAIT_MS);
        try { m.stop(); } catch (e) { end(); }
      });
    }

    function chatId() {
      try { return String(opts.session() || ""); } catch (e) { return ""; }
    }

    // The last step of every recording (2026-11-06): the model rewrites the sentence with the chat as context.
    // `quick` (2026-11-22): the ear heard it, so only a model that answers in a second polishes it.
    // `other`: what the second recognizer wrote for the same recording.
    function polish(text, quick, other) {
      if (!text || opts.polish === false) return Promise.resolve(text);
      var ctx = [];
      try { ctx = typeof opts.context === "function" ? (opts.context() || []) : []; } catch (e) { ctx = []; }
      return polishText(text, ctx, quick ? QUICK_POLISH_WAIT_MS : 0, quick, other, chatId());
    }

    function heard(kind) {
      if (!opts.onHeard) return;
      try { opts.onHeard(kind); } catch (e) { /* a drawing problem never stops the recording */ }
    }

    function finish() {
      if (finishing) return;
      closing = false;
      parked = false;
      if (typeof document !== "undefined" && document.removeEventListener) {
        document.removeEventListener("visibilitychange", onVisible);
      }
      var sent = early;
      early = null;
      var hadRecorder = !!sent || !!media || segments.length > 0 || chunks.length > 0;
      on = false;
      if (cancelled || (!hadRecorder && !spoken)) {
        stopRecorder();
        // Nothing was heard and nothing can listen again: say so instead of closing the bar in silence.
        if (!cancelled) { err("nothing"); earDownAt = 0; }
        state("idle");
        return;
      }
      finishing = true;
      if (!busyShown) state("transcribing");
      busyShown = true;
      if (!stopAt) stopAt = Date.now();
      // The recording stop() already sent, else stop and send it now (a run that ended by itself).
      var heard = sent || (hadRecorder ? hear() : Promise.resolve({}));
      heard.then(function (h) {
        if (debugOn()) { try { console.debug("[dictate] heard after " + (Date.now() - stopAt) + " ms"); } catch (x) {} }
        if (cancelled) return "";
        // The ear's text when there is one (a speech model: quick polish only), else what the browser heard.
        var draft = deaf ? "" : spoken, byEar = !!h.text && !(h.lost && draft);
        var text = byEar ? h.text : spoken;
        if (h.lost) {
          if (!text) err("ear"); else if (!draft) err("ear_part");
          if (!h.text) earDownAt = Date.now();
        }
        if (!text) return "";
        return polish(text, byEar, byEar ? spoken : h.text || h.other);
      }).then(function (text) {
        finishing = false;
        if (debugOn()) { try { console.debug("[dictate] ready after " + (Date.now() - stopAt) + " ms"); } catch (x) {} }
        if (cancelled) return;   // cancel() already reported idle
        if (text) opts.onText && opts.onText(text, true);
        else err("nothing");
        state("idle");
      });
    }

    // One recognizer run. Browsers end a run on their own (silence, about a minute); until stop, a new run starts
    // and keeps the words heard so far.
    function runRecognizer(SR, kept, restarts) {
      var r = new SR();
      rec = r;
      r.lang = langTag();
      // iOS cannot run a continuous session (an endless "recording", no text; 0.59.x): one utterance per run there.
      r.continuous = !isIOS();
      r.interimResults = true;
      var fatal = false, android = isAndroid(), startedAt = Date.now(), interrupted = false, quiet = false;
      r.onresult = function (e) {
        if (cancelled || rec !== r) return;
        if (debugOn()) {
          try {
            var shape = [];
            for (var k = 0; k < e.results.length; k++) shape.push([e.results[k][0].transcript, !!e.results[k].isFinal]);
            console.debug("[dictate] resultIndex=" + e.resultIndex, JSON.stringify(shape));
          } catch (x) {}
        }
        // The whole list, every time: words kept from earlier runs, then this run's text.
        spoken = joinText(kept, buildRun(e.results, android));
        heard("result");
        if (opts.onText) opts.onText(spoken, false);
        show(on ? "listening" : said);
      };
      // The recognizer's own sense of sound, for a wave on a phone that has no mic stream to measure (2026-11-22).
      r.onsoundstart = r.onspeechstart = function () { if (rec === r && !cancelled) heard("sound"); };
      r.onsoundend = r.onspeechend = function () { if (rec === r && !cancelled) heard("silence"); };
      r.onerror = function (e) {
        // The page is in the background: the browser cut the run, the owner did nothing wrong (2026-11-08).
        var why = e && e.error;
        if (pageHidden() && why !== "service-not-allowed") { interrupted = true; return; }
        if (!why || why === "no-speech" || why === "aborted") return;
        fatal = true;
        // A live recorder hears it all: record on, no live text (#2127), no draft (#2195).
        if (recording() && why !== "not-allowed") quiet = deaf = true;
        else err(why === "service-not-allowed" ? "service" : why === "not-allowed" ? "denied" : "failed");
      };
      r.onend = function () {
        if (rec !== r) return;
        rec = null;
        if (quiet && on && !cancelled) return;
        if (on && !cancelled && !fatal) {
          // Cut off in the background, or ended at once: wait for the page to come back instead of looping.
          if (pageHidden() && (interrupted || Date.now() - startedAt < 1000)) { parked = true; return; }
          rushed = Date.now() - startedAt < 500 ? rushed + 1 : 0;
          if (restarts < MAX_RESTARTS && !(rushed >= MAX_RUSHED && recording())) {
            try { runRecognizer(SR, spoken, restarts + 1); return; }
            catch (x) { rec = null; if (pageHidden()) { parked = true; return; } }
          }
          // 2026-12-27: one that ends the moment it starts, again and again (no speech service in this browser,
          // another page using it), took the healthy recording down with it a third of a second after the press.
          if (recording()) { deaf = true; return; }
          if (rushed >= MAX_RUSHED && !spoken) err("unsupported");   // not "speak closer to the mic"
        }
        finish();
      };
      r.start();
    }

    function start() {
      if (on || finishing || closing) return;
      on = true; spoken = ""; cancelled = false; reported = false; deaf = false; rushed = 0;
      segments = []; parked = false; planNow = null;
      early = null; busyShown = false; stopAt = 0; closing = false; opened = false;
      var SR = recognizer();
      SRnow = SR;
      if (typeof document !== "undefined" && document.addEventListener) {
        document.removeEventListener("visibilitychange", onVisible);
        document.addEventListener("visibilitychange", onVisible);
      }
      // A known answer, however old, is used NOW so the mic opens inside the tap; the refresh only serves the next
      // press (0.419.0, see the note at the top). No answer yet counts as "no ear": the browser's recognizer.
      // An ear that just failed on a phone rests: only one engine runs there, so its silence would lose this press too.
      show("opening");
      go(SR && isPhone() && Date.now() - earDownAt < EAR_REST_MS ? "" : earKind || "");
      warmEar();

      function go(ear) {
        if (!on) return;
        var p = plan({ phone: isPhone(), ear: ear, speech: !!SR, wantMeter: !!opts.onStream,
          mediaRecorder: typeof MediaRecorder !== "undefined" });
        planNow = p;
        if (!p.speech && !p.record) { on = false; err("unsupported"); state("idle"); return; }
        // Web Speech alone (a phone without an ear): start it right here, still inside the tap, not a promise later.
        if (!p.record && !p.meter) {
          try { runRecognizer(SR, "", 0); state("listening"); }
          catch (x) { rec = null; on = false; err("failed"); state("idle"); }
          return;
        }
        var micUp = openMic(p.record, !p.meter);
        micUp.then(function () {
          if (!on) { stopRecorder(); return; }
          if (!p.speech) {
            if (!media) { on = false; stopRecorder(); state("idle"); return; }
            state("listening"); return;
          }
          try { runRecognizer(SR, "", 0); state("listening"); }
          catch (x) { rec = null; on = false; stopRecorder(); err("failed"); state("idle"); }
        });
      }
    }

    function streamLive() {
      try {
        return !!stream && stream.getTracks().some(function (t) { return t.readyState !== "ended"; });
      } catch (e) { return false; }
    }

    // The phone stopped the recorder or cut the mic while the page was away: keep that audio as a segment and record
    // on in a new one (2026-11-08).
    function resumeRecorder() {
      if (!planNow || !planNow.record || finishing) return;
      if (media && media.state !== "inactive" && streamLive()) return;
      var old = media;
      media = null;
      // A recorder still running on a dead mic hands over its last piece of audio before it is banked.
      new Promise(function (done) {
        if (!old || old.state === "inactive") { done(); return; }
        old.onstop = done;
        setTimeout(done, END_WAIT_MS);
        try { old.stop(); } catch (e) { done(); }
      }).then(function () {
        bank(old);
        if (!on || cancelled || finishing) return;
        stopStream();
        return openMic(true, !planNow.meter, true).then(function () { if (!on || cancelled) stopRecorder(); });
      });
    }

    // Back from the background: pick up where the browser left off, no press needed.
    function onVisible() {
      if (pageHidden() || !on || cancelled || finishing) return;
      resumeRecorder();
      if (parked && SRnow && !rec) {
        parked = false;
        try { runRecognizer(SRnow, spoken, 0); } catch (x) { rec = null; on = false; finish(); }
      }
    }

    // A second press while the browser still owes onend forces the end (0.409.0).
    function stop() {
      if (!on) {
        if (rec && !finishing) { var r0 = rec; rec = null; r0.onend = null; try { r0.abort(); } catch (e) {} finish(); }
        return;
      }
      if (!opened) { cancel(); return; }   // the mic was still opening: nothing was recorded
      on = false;
      stopAt = Date.now();
      if (!rec) { finish(); return; }
      var r = rec;
      try { r.stop(); } catch (e) { rec = null; finish(); return; }
      // The browser now takes up to END_WAIT_MS to close the recognizer. Do not make the owner watch a running timer
      // meanwhile, and do not let the recording wait for it either (2026-11-13): show "transcribing" now, and send the
      // audio to the ear now. finish() picks both up when the recognizer has closed.
      busyShown = true;
      closing = true;
      state("transcribing");
      if (media || segments.length > 0 || chunks.length > 0) early = hear();
      // iOS sometimes never answers stop() with onend: end the run ourselves, keeping the words heard so far.
      setTimeout(function () {
        if (rec !== r) return;
        rec = null; r.onend = null;
        try { r.abort(); } catch (e) {}
        finish();
      }, END_WAIT_MS);
    }

    // Drops everything: nothing more reaches onText, the recording is not uploaded.
    function cancel() {
      if (!on && !finishing && !rec) return;   // a stopped run still waiting for its last result counts
      cancelled = true;
      on = false;
      // The pending upload sees `cancelled` and drops its text; the bar closes now instead of waiting for it.
      if (finishing) { state("idle"); return; }
      var r = rec;
      rec = null;
      if (r) { r.onend = null; try { r.abort(); } catch (e) {} }
      finish();
    }

    return { start: start, stop: stop, cancel: cancel, active: function () { return on; },
      busy: function () { return finishing || closing; },
      // The text box was drawn anew: say it again on the new one.
      hint: function () { show(said); } };
  }

  // A phone, not a tablet: iPhone, iPod or an Android phone. Only computers and tablets show the words in the box while
  // speaking; a phone keeps them for the end (owner, 2026-11-05).
  function isPhoneUA(nav) {
    nav = nav || (typeof navigator !== "undefined" ? navigator : {});
    return /iPhone|iPod|Android.*Mobile/i.test(String(nav.userAgent || ""));
  }

  // How long the rewrite may take before the words go in as heard. A subscription brain (Claude Code, Codex) starts a
  // CLI for it, which takes a few seconds; an API key answers in about one.
  var POLISH_WAIT_MS = 25000;
  // After an ear (2026-11-22): the server asks no CLI then, so a longer wait would only mean a stuck network.
  var QUICK_POLISH_WAIT_MS = 12000;

  // The whole recording rewritten by the server (POST /stt/fix with `final`, server/transcript_fix.py), in the context
  // of a few recent messages. Any failure or no answer in time gives the words back unchanged. Every chat screen's mic.
  // `other`: a second hearing of the same recording to compare with. `session`: the chat, whose vendor rewrites it.
  function polishText(text, context, waitMs, quick, other, session) {
    var raw = String(text == null ? "" : text);
    if (!raw.trim() || typeof fetch !== "function") return Promise.resolve(raw);
    var ctl = typeof AbortController !== "undefined" ? new AbortController() : null;
    var timer = 0, gaveUp = false;
    var late = new Promise(function (resolve) {
      timer = setTimeout(function () { gaveUp = true; try { if (ctl) ctl.abort(); } catch (e) {} resolve(raw); },
        waitMs || POLISH_WAIT_MS);
    });
    var req;
    try {
      req = fetch("/stt/fix", { method: "POST", credentials: "same-origin", signal: ctl ? ctl.signal : undefined,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: raw, final: true, quick: !!quick, other: other || undefined, session: session || undefined,
          context: (context || []).slice(-6) }) });
    } catch (e) { clearTimeout(timer); return Promise.resolve(raw); }
    var asked = Promise.resolve(req).then(function (r) { return r.json(); })
      .then(function (d) { clearTimeout(timer); return !gaveUp && d && d.ok && d.text ? String(d.text) : raw; },
        function () { clearTimeout(timer); return raw; });
    return Promise.race([asked, late]);
  }

  // The last messages of a chat as plain text, oldest first, for the rewrite's context. `root` is the message list,
  // `selector` matches one message's text. Each is cut to 300 characters; pure apart from DOM reads.
  function recentMessages(root, selector, n) {
    var out = [];
    try {
      if (!root || !root.querySelectorAll) return out;
      var nodes = root.querySelectorAll(selector);
      for (var i = Math.max(0, nodes.length - (n || 4)); i < nodes.length; i++) {
        var t = String(nodes[i].innerText || nodes[i].textContent || "").replace(/\s+/g, " ").trim();
        if (t) out.push(t.length > 300 ? t.slice(0, 300) + "..." : t);
      }
    } catch (e) { return out; }
    return out;
  }

  // The i18n key of the "nothing was heard" note (2026-11-22). A phone with no ear ran the browser's recognizer, which
  // an iPhone app often cannot use at all: the note says how to give the phone a model that listens. `nav` and `ear`
  // are injectable for node tests.
  function nothingKey(nav, ear) {
    ear = ear === undefined ? earKind : ear;
    return isPhone(nav) && ear !== "upload" ? "dict.nothing_phone" : "dict.nothing";
  }

  // The i18n key of an onError code, the same words on every screen. Safari on an iPhone has no padlock in the address
  // bar, so its two notes say where its switches really are (0.419.0).
  function errorKey(code) {
    var ios = isIOS() ? "_ios" : "";
    return code === "denied" || code === "service" ? "dict." + code + ios : code === "nothing" ? nothingKey()
      : /^(unsupported|ear|ear_part)$/.test(code) ? "dict." + code : "dict.failed";
  }

  // The ear the last press found: "upload" (a model listens again on stop), "" (browser text only) or null.
  var api = { create: create, joinText: joinText, buildRun: buildRun, polishText: polishText,
    recentMessages: recentMessages, isPhoneUA: isPhoneUA, plan: plan, isPhone: isPhone, isIOS: isIOS,
    isAndroid: isAndroid, recorderOptions: recorderOptions, nothingKey: nothingKey,
    errorKey: errorKey, tailMs: TAIL_MS, retryMs: RETRY_MS,
    ear: function () { return earKind; }, warm: askEar };
  if (typeof window !== "undefined") window.JavisDictate = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
