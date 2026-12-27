/* chat-acts.js - the small row under each chat message (time, Rewind, Quote, Copy, Pin, Read aloud), and the message
   helpers the main chat and the Team chat share. The row is hidden until a hover, or a tap on a phone (.acts-on).
   Clicks are wired in app.js; what is here runs under node too: tests/js/test_chat_acts.js. */
(function () {
  "use strict";

  var THU_KEY = ["cact.thu_cn", "cact.thu_2", "cact.thu_3", "cact.thu_4", "cact.thu_5",
    "cact.thu_6", "cact.thu_7"];

  // Under node there is no window: no icon, so the logic can be tested without the icon layer.
  var ic = (typeof window !== "undefined" && window.ic) ? window.ic : function () { return ""; };

  // Words come from the dictionary; node reads vi.json itself.
  function tw(khoa) {
    if (typeof window !== "undefined" && window.t) return window.t(khoa);
    try { return require("./i18n/vi.json")[khoa] || khoa; } catch (e) { return khoa; }
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function pad2(n) { return (n < 10 ? "0" : "") + n; }

  // An old message without a time shows none: never make one up from the clock.
  function toDate(ts) {
    if (!ts) return null;
    var d = new Date(ts);
    return isNaN(d.getTime()) ? null : d;
  }

  function fmtTime(ts) {
    var d = toDate(ts);
    return d ? pad2(d.getHours()) + ":" + pad2(d.getMinutes()) : "";
  }

  function fmtDay(d) { return pad2(d.getDate()) + "/" + pad2(d.getMonth() + 1) + "/" + d.getFullYear(); }

  // The label under a message: "16:31" today, "22:58 · 22/12/2026" on any other day (a phone has no hover to show the
  // full time in `title`). `now` is for tests only.
  function fmtWhen(ts, now) {
    var d = toDate(ts);
    if (!d) return "";
    var today = fmtDay(now === undefined ? new Date() : new Date(now)) === fmtDay(d);
    return fmtTime(ts) + (today ? "" : " · " + fmtDay(d));
  }

  // The time label of one message, for the main chat (.msg-time) and Team (.tm-time); "" when it has no time.
  // `data-when` lets refreshTimes write the label again once the day changes.
  function timeHtml(ts, cls, now) {
    var d = toDate(ts);
    return d ? '<span class="' + cls + '" data-when="' + d.getTime() + '" title="' + esc(fmtTimeFull(ts)) + '">' +
      esc(fmtWhen(ts, now)) + "</span>" : "";
  }

  // Yesterday's "22:58" still on a page left open past midnight gets its date.
  function refreshTimes(root, now) {
    var els = root && root.querySelectorAll ? root.querySelectorAll("[data-when]") : [];
    for (var i = 0; i < els.length; i++) {
      var label = fmtWhen(Number(els[i].getAttribute("data-when")), now);
      if (label && els[i].textContent !== label) els[i].textContent = label;
    }
  }

  function fmtTimeFull(ts) {
    var d = toDate(ts);
    return d ? tw(THU_KEY[d.getDay()]) + ", " + fmtDay(d) + " " + fmtTime(ts) : "";
  }

  // role: "user" | "javis". An answer has no "ask again" button: it sat next to Copy, and one slip ran the whole turn
  // again. Rewind on the question does that job.
  // canResend=false when the message has no words to send again (a picture alone): no Rewind, no Quote. Left out: both show.
  function actsHtml(role, ts, canResend) {
    var time = timeHtml(ts, "msg-time");
    // Rewind: deletes this message and everything below, the question goes back in the box to edit or send again.
    var send = "";
    if (canResend !== false && role === "user") {
      send = '<button class="msg-act" type="button" data-act="rewind" title="' + esc(tw("cact.rewind")) + '">↺</button>';
    }
    // Quote puts the words above the box to ask a follow-up.
    var quote = (role === "user" && canResend === false) ? "" :
      '<button class="msg-act" type="button" data-act="quote" title="' + esc(tw("cact.quote")) + '">' + ic("quote") + '</button>';
    // Pin (into the chat's outline) and Read aloud. Pin shows once the answer is saved (CSS .msg-javis[data-mid]).
    var them = role === "javis"
      ? '<button class="msg-act" type="button" data-act="pin" title="' + esc(tw("cact.pin")) + '">' + ic("pin") + '</button>' +
        '<button class="msg-act" type="button" data-act="speak" title="' + esc(tw("cact.speak")) + '">' + ic("volume-2") + '</button>'
      : "";
    return '<div class="msg-acts">' + time + send + quote +
      '<button class="msg-act" type="button" data-act="copy" title="' + esc(tw("cact.copy")) + '">⧉</button>' +
      them + "</div>";
  }

  function isUserMsg(el) {
    return !!(el && el.classList && el.classList.contains("msg-user"));
  }

  // Copy text to the clipboard, shared by the main chat, the Team chat and the code block Copy button. The clipboard
  // API needs a secure context; on plain HTTP (a LAN or a VPS without https) or with the permission blocked it falls back
  // to a hidden textarea and execCommand. Resolves true when the text was copied, false when every way failed; never
  // rejects. `doc`/`nav`/`win` are for tests only.
  function copy(text, env) {
    env = env || {};
    var doc = env.doc || (typeof document !== "undefined" ? document : null);
    var nav = env.nav || (typeof navigator !== "undefined" ? navigator : null);
    var win = env.win || (typeof window !== "undefined" ? window : {});
    var s = String(text == null ? "" : text);
    function fallback() {
      if (!doc || !doc.body) return false;
      var ok = false;
      var ta = doc.createElement("textarea");
      ta.value = s; ta.style.cssText = "position:fixed;opacity:0";
      doc.body.appendChild(ta); ta.select();
      try { ok = doc.execCommand("copy") !== false; } catch (e) { ok = false; }
      ta.remove();
      return ok;
    }
    try {
      if (nav && nav.clipboard && nav.clipboard.writeText && win.isSecureContext) {
        return Promise.resolve(nav.clipboard.writeText(s)).then(function () { return true; }, fallback);
      }
    } catch (e) { /* fall through to the textarea */ }
    return Promise.resolve().then(fallback);
  }

  // Enter in a chat composer, shared by the main chat and the Team chat.
  //  - A Vietnamese IME (or any IME) can fire keydown Enter before compositionend; sending and clearing the box then
  //    lets the browser commit the composed letters into the cleared box. Some browsers report isComposing unreliably,
  //    so the caller also tracks compositionstart/compositionend itself (trackComposition) and passes that flag.
  //  - A touch screen (the MAIN pointer is a finger) keeps Enter as a new line like every messaging app: an on-screen
  //    keyboard has no Shift+Enter, so sending on Enter would make a multi-line message impossible. Measured with
  //    pointer: coarse, not screen width, so a touch laptop with a mouse still sends on Enter.
  //  - Unless a hardware keyboard types (an iPad reports pointer: coarse anyway): hardwareKeyboard below.
  //  - Shift+Enter is always a new line; Cmd/Ctrl+Enter always sends.
  // `win` is for tests only.
  function touchMain(win) {
    win = win || (typeof window !== "undefined" ? window : null);
    try { return !!(win && win.matchMedia && win.matchMedia("(pointer: coarse)").matches); } catch (e) { return false; }
  }
  function enterSends(e, composing, win) {
    if (!e || composing || e.isComposing || e.keyCode === 229) return false;
    if (e.key !== "Enter" || e.shiftKey) return false;
    if (e.metaKey || e.ctrlKey) return true;
    return !touchMain(win) || hardwareKeyboard(win);
  }

  // Issue #2486: a hardware keyboard on a touch device. Both must hold: (1) a keyboard or trackpad is attached
  // ((any-pointer: fine), or a key no on-screen keyboard sends; not arrows, not Shift on capitals) and (2) no
  // on-screen keyboard is up (viewport not 150px shorter than the tallest seen at this width).
  var HW_ONLY_KEYS = { Shift: 1, Control: 1, Alt: 1, Meta: 1, Tab: 1, Escape: 1, CapsLock: 1 };
  var SOFT_KB_MIN_PX = 150;
  var kb = { hwKey: false, tallest: {} };
  function noteKey(e) {
    if (e && (HW_ONLY_KEYS[e.key] || e.metaKey || e.ctrlKey || e.altKey)) kb.hwKey = true;
  }
  function viewportHeight(win) {
    var vv = win && win.visualViewport;
    return vv && vv.height ? vv.height * (vv.scale || 1) : 0;
  }
  function noteViewport(win) {
    win = win || (typeof window !== "undefined" ? window : null);
    var h = viewportHeight(win), w = String(Math.round((win && win.innerWidth) || 0));
    if (h && !(kb.tallest[w] >= h)) kb.tallest[w] = h;
    return { h: h, tallest: kb.tallest[w] || 0 };
  }
  function softKeyboardUp(win) {
    var m = noteViewport(win);
    return !!m.h && m.tallest - m.h > SOFT_KB_MIN_PX;
  }
  function anyFinePointer(win) {
    try { return !!(win && win.matchMedia && win.matchMedia("(any-pointer: fine)").matches); } catch (e) { return false; }
  }
  function hardwareKeyboard(win) {
    win = win || (typeof window !== "undefined" ? window : null);
    return (kb.hwKey || anyFinePointer(win)) && !softKeyboardUp(win);
  }
  if (typeof document !== "undefined" && document.addEventListener) {
    document.addEventListener("keydown", noteKey, true);
    var vvNow = typeof window !== "undefined" && window.visualViewport;
    noteViewport();
    if (vvNow && vvNow.addEventListener) vvNow.addEventListener("resize", function () { noteViewport(); });
  }

  // Watch compositionstart/compositionend on `root` (the input itself, or a container whose inputs get redrawn: the
  // events bubble). Returns a function that says whether an IME composition is running now.
  function trackComposition(root) {
    var on = false;
    if (root && root.addEventListener) {
      root.addEventListener("compositionstart", function () { on = true; });
      root.addEventListener("compositionend", function () { on = false; });
    }
    return function () { return on; };
  }

  // The text the user has selected INSIDE `el` (a chat message), trimmed; "" when nothing is selected there. Quoting a
  // message with part of it selected quotes just that part (main chat and Team chat). `win` is for tests only.
  function selectedIn(el, win) {
    win = win || (typeof window !== "undefined" ? window : null);
    try {
      var sel = win && win.getSelection && win.getSelection();
      if (el && sel && !sel.isCollapsed && sel.rangeCount && el.contains(sel.getRangeAt(0).commonAncestorContainer)) {
        return String(sel.toString() || "").trim();
      }
    } catch (e) { /* no selection API */ }
    return "";
  }

  // Long messages the user wrote collapse to ten lines with "Show more" (main chat and Team chat): more than CLAMP_LINES
  // lines or CLAMP_CHARS characters. The text sits in `.utext` (class `clamped` while collapsed) and the toggle is a
  // `button.clamp-more` in the same bubble; one delegated listener below handles every chat container.
  var CLAMP_LINES = 10, CLAMP_CHARS = 900;
  function isLongText(text) {
    var s = String(text == null ? "" : text);
    return !!s && (s.split("\n").length > CLAMP_LINES || s.length > CLAMP_CHARS);
  }
  function clampButtonHtml(open) {
    return '<button class="clamp-more" type="button">' + esc(tw(open ? "app.show_less" : "app.show_more")) + "</button>";
  }
  // Open or close the long message the button belongs to. Returns true when it is open after the click.
  function toggleClamp(btn) {
    var host = (btn.closest && btn.closest(".bubble, .tm-bubble")) || btn.parentNode;
    var u = host && host.querySelector(".utext");
    if (!u) return false;
    u.classList.toggle("clamped");
    var open = !u.classList.contains("clamped");
    btn.textContent = tw(open ? "app.show_less" : "app.show_more");
    return open;
  }
  if (typeof document !== "undefined" && document.addEventListener) {
    document.addEventListener("click", function (e) {
      var t = e.target;
      if (t && t.classList && t.classList.contains("clamp-more")) toggleClamp(t);
    });
  }

  // Right after midnight, and when the page comes back (a sleeping phone or laptop runs no timer).
  if (typeof document !== "undefined" && document.addEventListener) {
    (function atMidnight() {
      var n = new Date(), next = new Date(n.getFullYear(), n.getMonth(), n.getDate() + 1, 0, 0, 1);
      var timer = setTimeout(function () { refreshTimes(document); atMidnight(); }, next - n);
      if (timer && timer.unref) timer.unref();   // node tests: do not keep the process open
    })();
    document.addEventListener("visibilitychange", function () { if (!document.hidden) refreshTimes(document); });
  }

  var API = {
    copy: copy,
    isLongText: isLongText,
    clampButtonHtml: clampButtonHtml,
    toggleClamp: toggleClamp,
    selectedIn: selectedIn,
    enterSends: enterSends,
    touchMain: touchMain,
    hardwareKeyboard: hardwareKeyboard,
    noteKey: noteKey,
    noteViewport: noteViewport,
    _resetKeyboard: function () { kb.hwKey = false; kb.tallest = {}; },
    trackComposition: trackComposition,
    fmtTime: fmtTime,
    fmtTimeFull: fmtTimeFull,
    fmtWhen: fmtWhen,
    timeHtml: timeHtml,
    refreshTimes: refreshTimes,
    actsHtml: actsHtml,
    isUserMsg: isUserMsg,
  };

  if (typeof window !== "undefined") window.JavisActs = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})();
