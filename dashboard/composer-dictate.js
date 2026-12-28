/* composer-dictate.js - "record, it becomes text": the dictation bar of every chat box (0.230.0).

   One bar for the main chat (a partner's chat too), a team, the customer reply box and the agent discussion. Each had
   grown its own way to record (2026-12-27), so what the owner sees and presses while recording lives here only; a
   screen calls attach() with its boxes. The button row turns into the bar: X drops the recording, a meter shows the mic
   level, a timer runs, the square stops and leaves the text in the box, Send stops and sends in one press. Nothing is
   sent by itself. The speech work is dictate.js. fmtTime, levelOf, waveLevel and enterSendsFrom are pure (node tests).

   - A computer writes the words into the box while speaking, a phone only at the end (2026-11-06, Android phones resend
     the whole sentence on every result). The rewritten sentence lands once, when the run is idle; X drops everything.
   - Phone keyboard trap (0.409.0): on a page iOS has slid up for the keyboard, a tap lands away from where the button
     is drawn. On a touch screen the box gives up focus while recording and cannot take it back, stop does not pop the
     keyboard, and mobile-chat.js slides the page back once the keyboard is down.
   - Enter while recording stops and sends (2026-11-05), from the text box, the page itself or the composer's buttons;
     X and stop reached with Tab keep their own meaning, another field keeps its Enter.
   - The timer and the wave start when the mic is really open ("opening" until then): words said before that were never
     recorded. Without a mic stream to measure, the recognizer's own events move the wave (2026-11-22): a wave that
     never moves means the phone is not hearing.
   - A screen may redraw its composer at any moment (the customer chat, every few seconds): it calls redraw() and the
     same bar moves into the new markup. A composer that left the screen for good stops the recording.
   - One recording at a time: starting in another box stops the first, whose words still land in their own box. */
(function () {
  "use strict";

  var MAX_SECONDS = 300;   // a voice note, not a meeting recorder: stop by itself after 5 minutes

  function fmtTime(sec) {
    sec = Math.max(0, Math.floor(Number(sec) || 0));
    var s = sec % 60;
    return Math.floor(sec / 60) + ":" + (s < 10 ? "0" : "") + s;
  }

  // Loudness of one time-domain frame (bytes, 128 = silence) as 0..1. The square root lifts quiet speech so it still
  // draws a visible bar, and the floor keeps room hiss flat.
  function levelOf(bytes) {
    if (!bytes || !bytes.length) return 0;
    var sum = 0;
    for (var i = 0; i < bytes.length; i++) { var x = (bytes[i] - 128) / 128; sum += x * x; }
    var v = Math.sqrt(Math.sqrt(sum / bytes.length)) * 1.6 - 0.12;
    return v < 0 ? 0 : v > 1 ? 1 : v;
  }

  // Whether Enter pressed on `target` while recording means "stop and send". `els` holds the composer's own elements
  // ({ input, cancel, stop }), `card` is the composer card. Pure apart from DOM reads, so node tests can run it.
  function enterSendsFrom(target, els, card) {
    if (!target || target === els.input) return true;
    if (target === els.cancel || target === els.stop) return false;
    var tag = String(target.tagName || "").toUpperCase();
    if (tag === "BODY" || tag === "HTML") return true;
    return !!(card && card.contains && card.contains(target));
  }

  // One bar of the wave when there is no mic stream to measure (2026-11-22): from the recognizer's events, not the mic.
  // `voice` the recognizer says it hears sound now, `since` ms since its last result. A soft wobble, never random, so
  // the same moment always draws the same bar.
  function waveLevel(voice, since, now) {
    var on = voice || (since >= 0 && since < 700);
    if (!on) return 0;
    var wobble = Math.abs(Math.sin(now / 97)) * 0.45 + Math.abs(Math.sin(now / 41)) * 0.25;
    return Math.min(1, 0.3 + wobble);
  }

  var pure = { fmtTime: fmtTime, levelOf: levelOf, waveLevel: waveLevel, enterSendsFrom: enterSendsFrom,
    MAX_SECONDS: MAX_SECONDS };
  if (typeof module !== "undefined" && module.exports) module.exports = pure;
  if (typeof document === "undefined") return;
  window.JavisComposerDictate = pure;

  function tw(k) { return window.t ? window.t(k) : k; }
  // A finger, not a mouse: no Shift+Enter, an on-screen keyboard that comes up with focus.
  function touch() {
    try { return !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches); } catch (e) { return false; }
  }
  // Drop the focus of the text box so iOS puts the keyboard away and the page settles before the bar is used.
  function letGo(inp) {
    if (inp && touch() && document.activeElement === inp) { try { inp.blur(); } catch (e) {} }
  }
  function $(id) { return document.getElementById(id); }

  function shown(el) { return !!el && (!el.getClientRects || el.getClientRects().length > 0); }

  var audio = null;     // one AudioContext for every box: iOS allows only a few
  var current = null;   // the box recording now: Enter and Esc go to it

  // iOS only lets an AudioContext run when it is made inside the press, not when the mic stream arrives a moment later
  // (a flat meter, 0.339.0), and reports "interrupted" after another app took the audio: resume on any state but running.
  function wakeAudio() {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (AC && !audio) audio = new AC();
      if (audio && audio.state !== "running" && audio.resume) audio.resume();
    } catch (e) {}
  }

  // A chat box with a dictation mic. `o`, where `key` is what o.key() said when the recording started:
  //   key()          which chat is open (a team, a customer): the words belong to the chat they were said in
  //   host(key)      the row holding the box and its buttons, null when that chat is no longer on screen
  //   input(key)     the text box, null when it is no longer on screen
  //   sendBtn        selector of the send button inside the host: the bar goes right before it
  //   mic            selector of the mic inside the host
  //   bar()          the bar already in the page (the main chat); without it a copy of that bar is put in the host
  //   send(key, from)  send what is in the box; false when it could not. `from`: the chat open when Send was pressed
  //   note(i18nKey)  tell the owner in the screen's own way
  //   context(), session()  see dictate.js
  //   busy()         the i18n key of why the mic cannot be used now, or ""
  //   keep(text, key)  the words when their box is no longer on screen
  //   changed(key)   the state changed (the screen redraws what depends on it)
  // Returns { on, start, stop, toggle, sendNow, cancel, drop, redraw }; on(key) also asks for which chat.
  function attach(o) {
    // state: "idle" | "opening" (the mic is not open yet) | "listening" | "transcribing"
    var S = { dict: null, state: "idle", key: "", base: "", heard: "", sendAfter: false, dropped: false, bar: null,
      startedAt: 0, clock: null, src: null, analyser: null, buf: null, raf: 0, levels: [], lastPush: 0, voice: false,
      resultAt: 0 };
    var me = { on: on, start: start, stop: stop, toggle: toggle,
      sendNow: sendNow, cancel: cancel, drop: drop, redraw: redraw, onKey: onKey, input: input };

    // Recording; with `key`, recording for that chat.
    function on(key) { return S.state !== "idle" && (key === undefined || key === S.key); }
    function input() { return o.input(S.key); }
    function part(name) { return S.bar && S.bar.querySelector(".dict-" + name); }

    function write(value) {
      var inp = input();
      if (!inp) { if (o.keep) o.keep(value, S.key); return; }
      inp.value = value;
      // Every screen grows its box, keeps the draft and shows the right button on "input".
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      inp.scrollTop = inp.scrollHeight;
    }

    // ───────────── level meter ─────────────

    function onStream(stream) {
      stopMeter();
      if (!stream) return;
      try {
        wakeAudio();
        if (!audio) return;
        S.src = audio.createMediaStreamSource(stream);
        S.analyser = audio.createAnalyser();
        S.analyser.fftSize = 512;
        S.buf = new Uint8Array(S.analyser.fftSize);
        S.src.connect(S.analyser);
      } catch (e) { S.src = null; S.analyser = null; }
    }

    function stopMeter() {
      try { if (S.src) S.src.disconnect(); } catch (e) {}
      S.src = null; S.analyser = null;
    }

    function draw(now) {
      S.raf = 0;
      if (S.state !== "listening") return;
      var cv = part("wave");
      if (cv && cv.clientWidth) {
        if (now - S.lastPush > 70) {
          if (S.analyser) {
            S.analyser.getByteTimeDomainData(S.buf);
            S.levels.push(levelOf(S.buf));
          } else {
            // No mic stream (a phone on the browser's recognizer): the recognizer's own events move the wave.
            S.levels.push(waveLevel(S.voice, S.resultAt ? Date.now() - S.resultAt : -1, now));
          }
          S.lastPush = now;
        }
        var dpr = window.devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight || 28;
        if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
          cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
        }
        var g = cv.getContext("2d");
        g.setTransform(dpr, 0, 0, dpr, 0, 0);
        g.clearRect(0, 0, w, h);
        g.fillStyle = getComputedStyle(cv).color;
        var step = 5, slots = Math.floor(w / step);
        if (S.levels.length > slots) S.levels.splice(0, S.levels.length - slots);
        var empty = slots - S.levels.length;
        for (var i = 0; i < slots; i++) {
          var lv = i < empty ? 0 : S.levels[i - empty];
          var bh = Math.max(2, lv * (h - 2));
          g.globalAlpha = lv > 0 ? 1 : 0.45;
          g.fillRect(i * step + 1.5, (h - bh) / 2, 2, bh);
        }
        g.globalAlpha = 1;
      }
      S.raf = requestAnimationFrame(draw);
    }

    // ───────────── clock ─────────────

    function tick() {
      var sec = (Date.now() - S.startedAt) / 1000;
      var el = part("time");
      if (el) el.textContent = fmtTime(sec);
      // Too long, or its composer left the screen: nobody can press stop there, and the mic must not stay open.
      var host = o.host(S.key);
      if (S.dict && S.state === "listening" && (sec >= MAX_SECONDS || !host || host.isConnected === false)) S.dict.stop();
    }

    function stopClock() {
      if (S.clock) clearInterval(S.clock);
      S.clock = null;
      if (S.raf) cancelAnimationFrame(S.raf);
      S.raf = 0;
    }

    // ───────────── the bar ─────────────

    function makeBar() {
      var page = $("dictBar");
      var bar = o.bar ? o.bar() : page && page.cloneNode(true);
      if (!bar || S.bar === bar) return;
      if (!o.bar) {
        [bar].concat([].slice.call(bar.querySelectorAll("[id]"))).forEach(function (el) { el.removeAttribute("id"); });
      }
      S.bar = bar;
      part("cancel").addEventListener("click", cancel);
      part("stop").addEventListener("click", stop);
    }

    // The composer as the state wants it. Safe to repeat: a screen that redrew its composer calls it again (redraw).
    function drawState(st) {
      var host = o.host(S.key), inp = input(), busy = part("busy"), stopB = part("stop"), on = st !== "idle";
      if (host) {
        if (on && !o.bar && S.bar && S.bar.parentNode !== host) host.insertBefore(S.bar, host.querySelector(o.sendBtn));
        host.classList.toggle("dictating", on);
        host.classList.toggle("dict-opening", st === "opening");
        host.classList.toggle("dict-busy-on", st === "transcribing");
        var mic = host.querySelector(o.mic);
        if (mic) mic.setAttribute("aria-pressed", on ? "true" : "false");
      }
      if (busy) busy.hidden = st !== "transcribing";
      if (stopB) stopB.disabled = st === "transcribing";
      // Typing now would be overwritten by the next result.
      if (inp) inp.readOnly = on;
      if (st === "listening" && !S.clock) {
        S.startedAt = Date.now();
        tick();
        S.clock = setInterval(tick, 250);
        if (!S.raf) S.raf = requestAnimationFrame(draw);
      }
      if (st !== "listening") stopClock();
      if (!on) {
        stopMeter();
        if (!o.bar && S.bar) { S.bar.remove(); S.bar = null; }
      }
      if (o.changed) o.changed(S.key);
    }

    function redraw() {
      if (!on()) return;
      drawState(S.state);
      if (S.dict && S.dict.hint) S.dict.hint();
    }

    function finished() {
      var send = S.sendAfter, D = window.JavisDictate;
      S.dict = null;
      S.sendAfter = false;
      // The rewritten sentence (or the words as heard when the rewrite failed) lands now, in one piece.
      var words = S.heard;
      S.heard = "";
      if (words && D) write(D.joinText(S.base, words));
      var newest = current === me;
      if (newest) current = null;
      var inp = input();
      if (!inp || S.dropped) return;
      if (send && inp.value.trim() && o.send(S.key, S.sentFrom) !== false) return;
      // A phone keeps the keyboard down: it would cover the text and start the trap described at the top. One tap on
      // the box brings it up when the owner wants to edit. Another box already recording keeps the focus where it is.
      if (touch() || !newest) return;
      try { inp.focus(); var n = inp.value.length; inp.setSelectionRange(n, n); } catch (e) {}
    }

    function start() {
      var D = window.JavisDictate;
      if (!D) { o.note("dict.unsupported"); return; }
      if (on()) return;
      var why = o.busy ? o.busy() : "";
      if (why) { o.note(why); return; }
      if (current) current.stop();
      current = me;
      S.key = o.key ? o.key() : "";
      var inp = input();
      letGo(inp);
      S.base = inp ? inp.value : "";
      S.heard = "";
      S.sendAfter = S.dropped = false;
      S.levels = [];
      S.voice = false;
      S.resultAt = 0;
      var live = !(D.isPhoneUA && D.isPhoneUA());
      S.dict = D.create({
        // A computer shows the words in the box while speaking; the final (rewritten) text is written by finished().
        onText: function (text, final) {
          if (S.state === "idle") return;
          S.heard = String(text || "");
          if (!final && live && S.state === "listening") write(D.joinText(S.base, S.heard));
        },
        context: o.context,
        box: function () { return input(); },
        onHeard: function (kind) {
          if (kind === "result") S.resultAt = Date.now();
          else S.voice = kind === "sound";
        },
        session: o.session,
        onState: function (st) {
          var was = S.state;
          S.state = st;
          drawState(st);
          if (st === "idle" && was !== "idle") finished();
        },
        onError: function (code) {
          // Speech was lost: what is in the box is read before it goes out, also what was typed before.
          S.sendAfter = false;
          o.note(D.errorKey(code));
        },
        onStream: onStream
      });
      wakeAudio();
      makeBar();
      // Show the bar at once; it counts as listening when the mic is open.
      S.state = "opening";
      drawState("opening");
      S.dict.start();
    }

    // The mic is hidden while its own box records. Pressed all the same, another chat's words are still being written.
    function toggle() {
      if (S.state === "transcribing") o.note("dict.busy");
      else if (on()) stop();
      else start();
    }

    // While the mic is still opening, stop drops the run (dictate.js).
    function stop() { if (S.dict && S.state !== "transcribing") S.dict.stop(); }

    function sendNow() {
      if (!S.dict) return;
      S.sendAfter = true;
      S.sentFrom = o.key ? o.key() : "";
      stop();
    }

    // X: the box goes back to what was typed.
    function cancel() {
      if (!S.dict) return;
      var base = S.base;
      S.sendAfter = false;
      S.heard = "";
      write(base);
      S.dict.cancel();
      write(base);
    }

    // The owner left this chat, or a call needs the mic: the recording ends, the box keeps what it shows, and nothing
    // takes the focus.
    function drop() {
      if (!S.dict) return;
      S.sendAfter = false;
      S.heard = "";
      S.dropped = true;
      S.dict.cancel();
    }

    // Enter stops and sends at once, Esc drops the recording (and does not stop a running answer, close a panel or
    // leave the chat, which is what Esc does otherwise).
    function onKey(e) {
      var host = o.host(S.key);
      if (!shown(host)) return;
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); return; }
      // Enter follows the chat's own rule (JavisActs.enterSends): a phone's Enter stays a new line here too.
      var sends = window.JavisActs ? window.JavisActs.enterSends(e, false) : e.key === "Enter" && !e.shiftKey;
      // Not only from the text box: the focus usually sits on the page (see the note at the top).
      if (sends && enterSendsFrom(e.target, { input: input(), cancel: part("cancel"), stop: part("stop") }, host)) {
        e.preventDefault(); e.stopPropagation(); sendNow();
      }
    }

    return me;
  }
  pure.attach = attach;

  window.addEventListener("keydown", function (e) { if (current) current.onKey(e); }, true);
  // While recording the box only shows the words; on a phone a tap must not focus it again (keyboard, AutoFill).
  document.addEventListener("focusin", function (e) { if (current && current.on() && e.target === current.input()) letGo(e.target); });
  // Switching tab or app does not stop the recording (2026-11-08, dictate.js picks up what the browser cut). Only the
  // meter wakes up again here: iOS suspends its AudioContext while the page is away.
  document.addEventListener("visibilitychange", function () { if (!document.hidden && current) wakeAudio(); });

  // ───────────── the main chat (a partner's chat too) ─────────────

  function initMain() {
    var card = $("hudVoice"), btn = $("dictBtn");
    if (!card || !btn) return;
    var sid = function () { return (window.JavisChatApi && window.JavisChatApi.sid && window.JavisChatApi.sid()) || ""; };
    var main = attach({
      key: sid,
      host: function () { return card; },
      input: function () { return $("chatInput"); },
      bar: function () { return $("dictBar"); },
      sendBtn: "#sendBtn", mic: "#dictBtn",
      note: function (key) { try { if (window.JavisNoteFlash) window.JavisNoteFlash(tw(key)); } catch (e) {} },
      // The last messages, for the rewrite's context.
      context: function () {
        var D = window.JavisDictate;
        return D && D.recentMessages ? D.recentMessages($("chatArea"), ".msg-user:not(.msg-nhap-giong) .utext, .msg-javis > .bubble", 4) : [];
      },
      // The open chat is heard and rewritten by its own model's vendor; a chat not started yet by the picker's.
      session: function () { return sid() || "on:" + window.JavisModelBar.selection().provider; },
      busy: function () {
        var v = $("voiceBtn");
        return v && (v.classList.contains("handsfree") || v.classList.contains("in-call")) ? "dict.in_call" : "";
      },
      // One box for every chat, so what is in it moves along to the chat opened meanwhile, but never goes out there.
      send: function (key, from) {
        var b = $("sendBtn");
        if (!b || b.disabled || from !== sid()) return false;
        b.click();
      }
    });
    btn.addEventListener("click", main.toggle);
    // Send while recording: stop, wait for the final text, then send it. Captured on the card so app.js's own send
    // handler never sees a half-heard sentence.
    card.addEventListener("click", function (e) {
      if (!main.on() || !(e.target && e.target.closest && e.target.closest("#sendBtn"))) return;
      e.preventDefault(); e.stopPropagation();
      main.sendNow();
    }, true);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initMain);
  else initMain();
})();
