// ============================================================
// JAVIS OS - Trang Trình duyệt (spec docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt, mockup docs/design/browser-page.html)
//
// A real Chromium runs on the machine that runs Javis (server/browser_panel.py). This page shows its picture and sends
// the owner's clicks and typing back, so the owner can sign in to a site from any device and save that sign-in to
// the Cookies vault for the AI. One WebSocket carries everything live: JPEG frames (binary) and small JSON messages.
//
// console.js calls window.JavisBrowser.render(el) when the page opens and window.JavisBrowser.leave() when it closes.
// The pure helpers at the top (typing diff, picture fit, coordinates, frame parsing) have no DOM and are exported for
// tests/js/test_browser_panel_input.js.
//
// Bookmarks and extensions are their own files, browser-marks.js and browser-exts.js: each is given the helpers of this
// one (helpers() below) and keeps its own state.
// ============================================================
(function () {
  "use strict";

  // ---------------- pure helpers ----------------

  // The hidden text box that catches typing always starts with this one invisible character. Deleting it is how a
  // Backspace on an empty box shows up on phones (their keyboards send no key code), and it stands for "a character
  // on the page before what was typed here".
  var SENT = "​";

  /** What changed in the text box between two reads: how many characters to erase on the page, then what to type.
   *  Keyboards and input methods (Vietnamese Telex on a phone, autocorrect) rewrite the end of the word in place, so
   *  the change is "erase the part after the common start, type the new part". */
  function diffInput(oldV, newV) {
    oldV = String(oldV || ""); newV = String(newV || "");
    var p = 0, n = Math.min(oldV.length, newV.length);
    while (p < n && oldV.charCodeAt(p) === newV.charCodeAt(p)) p++;
    // Never split a surrogate pair (an emoji): step back to its start.
    if (p > 0 && p < oldV.length && /[\uDC00-\uDFFF]/.test(oldV.charAt(p)) && /[\uD800-\uDBFF]/.test(oldV.charAt(p - 1))) p--;
    var removed = oldV.slice(p), added = newV.slice(p);
    // Code points, not UTF-16 units: one Backspace erases one emoji.
    return { back: Array.from(removed).length, text: added.split(SENT).join("") };
  }

  /** Where the page picture sits in the frame at zoom 1: never bigger than its own size, scaled down to fit when the
   *  page is wider (a desktop page on a phone), centred across, at the top. */
  function fitRect(fw, fh, pw, ph) {
    fw = Math.max(1, +fw || 1); fh = Math.max(1, +fh || 1); pw = Math.max(1, +pw || 1); ph = Math.max(1, +ph || 1);
    var s = Math.min(1, fw / pw, fh / ph);
    return { s: s, w: pw * s, h: ph * s, x: (fw - pw * s) / 2, y: 0 };
  }

  /** Keep a zoomed picture covering the frame: no empty band on a side the picture could fill. */
  function clampView(fw, fh, base, z, left, top) {
    var w = base.w * z, h = base.h * z;
    var l = w > fw ? Math.min(0, Math.max(fw - w, left)) : (fw - w) / 2;
    var t = h > fh ? Math.min(0, Math.max(fh - h, top)) : base.y;
    return { left: l, top: t, w: w, h: h };
  }

  /** A point on the screen to a point on the page (CSS pixels of the page), or null outside the picture. */
  function toPage(cx, cy, rect, pw, ph) {
    if (!rect || rect.width <= 0 || rect.height <= 0) return null;
    var fx = (cx - rect.left) / rect.width, fy = (cy - rect.top) / rect.height;
    if (fx < 0 || fy < 0 || fx > 1 || fy > 1) return null;
    return { x: Math.round(fx * pw * 10) / 10, y: Math.round(fy * ph * 10) / 10 };
  }

  /** One binary frame: 4-byte big-endian header length, JSON header, JPEG bytes. */
  function parseFrame(buf) {
    if (!buf || buf.byteLength < 4) return null;
    var dv = new DataView(buf), n = dv.getUint32(0, false);
    if (n <= 0 || 4 + n > buf.byteLength) return null;
    var head;
    try { head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))); } catch (e) { return null; }
    return { head: head, jpeg: new Uint8Array(buf, 4 + n) };
  }

  /** Add an input packet that may wait for the next screen refresh (a move, a scroll step): of a kind, the latest
   *  position is enough and scroll steps add up, so a fast wheel or finger sends one packet a refresh, not ten. */
  function mergeSoft(list, m) {
    var same = function (o) {
      return o.type === m.type && o.kind === m.kind && o.to === m.to && !!o.pressed === !!m.pressed &&
        (o.points || []).length === (m.points || []).length;
    };
    for (var i = 0; i < list.length; i++) {
      if (!same(list[i])) continue;
      list[i] = m.type === "wheel" ? Object.assign({}, m, { dx: list[i].dx + m.dx, dy: list[i].dy + m.dy }) : m;
      return list;
    }
    list.push(m);
    return list;
  }

  function modsOf(e) { return (e.altKey ? 1 : 0) | (e.ctrlKey ? 2 : 0) | (e.metaKey ? 4 : 0) | (e.shiftKey ? 8 : 0); }

  var SPECIAL = { Enter: 13, Tab: 9, Escape: 27, Backspace: 8, Delete: 46, ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39,
    ArrowDown: 40, Home: 36, End: 35, PageUp: 33, PageDown: 34, Insert: 45, F5: 116 };

  /** A key press the page should get as a key (not as typed text), or null. Editing shortcuts carry the editor
   *  command Chromium needs to act on them (Ctrl+A alone only fires the page's key events). */
  function keyFor(e) {
    var mods = modsOf(e), k = e.key || "";
    var cmdKey = (e.ctrlKey || e.metaKey) && !e.altKey;
    if (cmdKey && k.length === 1) {
      var low = k.toLowerCase(), commands = [];
      if (low === "a") commands = ["selectAll"];
      else if (low === "z") commands = [e.shiftKey ? "redo" : "undo"];
      else if (low === "y") commands = ["redo"];
      else if (low === "x") commands = ["cut"];
      return { key: k, code: e.code || "", key_code: low.toUpperCase().charCodeAt(0), mods: mods, commands: commands };
    }
    if (SPECIAL[k]) return { key: k, code: e.code || k, key_code: SPECIAL[k], mods: mods, commands: [] };
    return null;
  }

  /** The address as the bar shows it while not being edited: no "https://", no lone trailing slash. */
  function displayUrl(url) {
    var u = String(url || "");
    if (!u || u === "about:blank") return "";
    return u.replace(/^https:\/\//, "").replace(/^([^/?#]+)\/$/, "$1");
  }

  function hostOf(url) {
    var m = /^[a-z]+:\/\/([^/?#:]+)/i.exec(String(url || ""));
    return m ? m[1] : "";
  }

  /** The start page (an address box in the middle) covers a blank tab Javis opened (the nav's `own`: New tab, the
   *  first tab), until an address typed for that tab is on its way (`going`): from then on the page picture shows,
   *  with its load bar. A blank window a page opened is never covered: the page may have written into it (a receipt,
   *  a print preview). */
  function showsHome(st) {
    var n = st.nav || {}, u = n.url || "";
    return st.state === "live" && !!st.active && !!n.own && !n.crashed && (!u || u === "about:blank") && !st.going;
  }

  /** What a nav message of a tab says about the address sent from it. "page": a page answered, so the typed text is
   *  spent. "loading": on its way. "back": the load ended still blank (a download), or the tab is shown again blank
   *  and idle after another tab, so its start page returns with the text. "wait": the load has not begun yet. */
  function homeAnswer(saw, m, switched) {
    if (m.url && m.url !== "about:blank") return "page";
    if (m.loading) return "loading";
    return saw || switched ? "back" : "wait";
  }

  /** Whether a nav is a New tab arriving: a tab Javis opened that did not exist when New tab was first pressed. */
  function isNewTab(waiting, known, m) {
    return waiting > 0 && !!m.own && !known[m.tab];
  }

  /** What to do when the server closed the socket because its sign-in session ended (code 1008), given the answer
   *  of /auth/status asked a moment later. This device may still be signed in with a newer session (it has just
   *  changed the password): then it connects again. Only a device that is really signed out is told to sign in. */
  function afterSessionEnd(status) {
    return status && status.auth_required && !status.authed ? "signin" : "retry";
  }
  // The close reaches the page a few milliseconds before the answer that carries this device's new cookie, so the
  // question waits, and a "signed out" answer is asked for a second time before it is believed.
  var SESSION_END_WAIT_MS = 1500, SESSION_END_ASKS = 2;

  var api = { SENT: SENT, diffInput: diffInput, fitRect: fitRect, clampView: clampView, toPage: toPage,
    parseFrame: parseFrame, keyFor: keyFor, modsOf: modsOf, displayUrl: displayUrl, hostOf: hostOf,
    mergeSoft: mergeSoft, showsHome: showsHome, homeAnswer: homeAnswer, isNewTab: isNewTab, afterSessionEnd: afterSessionEnd,
    SESSION_END_WAIT_MS: SESSION_END_WAIT_MS, SESSION_END_ASKS: SESSION_END_ASKS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window === "undefined") return;

  // ---------------- page ----------------
  var PHONE_MQ = "(max-width: 860px)";
  var MODE_KEY = "javis.browser.mode";
  var OPEN_KEY = "javis.browser.open";      // a sign-in the Cookies page asked to redo here (login-vault.js)
  var WS_BASE = (location.protocol === "https:" ? "wss" : "ws") + "://" + location.host;
  var ZMAX = 4;

  function tw(k, v) { return window.t ? window.t(k, v) : k; }
  function ic(n, o) { return window.ic ? window.ic(n, o) : ""; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function infoBtn() { return window.JavisInfo ? window.JavisInfo.btn(tw("info.more")) : ""; }
  function infoBody(html) { return window.JavisInfo ? window.JavisInfo.body(html) : '<div class="bw-note">' + html + "</div>"; }
  function brain() {
    try { return (window.currentBrainPath && window.currentBrainPath()) || "brain"; } catch (e) { return "brain"; }
  }
  function locale() { try { return window.JavisI18n.locale(); } catch (e) { return "vi-VN"; } }
  function fmtSize(b) {
    b = +b || 0;
    if (b < 1024 * 1024) return Math.max(1, Math.round(b / 1024)).toLocaleString(locale()) + " KB";
    return (b / 1048576).toLocaleString(locale(), { maximumFractionDigits: 1 }) + " MB";
  }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function dayLabel(sec) {
    var d = new Date(sec * 1000), now = new Date();
    var start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    if (d.getTime() >= start) return tw("brw.today");
    if (d.getTime() >= start - 86400000) return tw("brw.yesterday");
    return d.toLocaleDateString(locale(), { day: "2-digit", month: "2-digit" });
  }
  function fileIcon(name) {
    var ext = (String(name).split(".").pop() || "").toLowerCase();
    if (/^(xlsx?|csv|ods|tsv)$/.test(ext)) return "file-spreadsheet";
    if (/^(pdf|docx?|txt|md|rtf|odt)$/.test(ext)) return "file-text";
    return "file";
  }
  function theme() { return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark"; }
  function savedMode(phone) {
    var m = "";
    try { m = localStorage.getItem(MODE_KEY) || ""; } catch (e) {}
    return m === "desktop" || m === "mobile" ? m : (phone ? "mobile" : "desktop");
  }

  var S = null;   // the open page; null once left

  function fresh(el) {
    return {
      el: el, ws: null, gen: 0, retry: 0, retryTimer: 0, gone: false,
      state: "connecting",          // connecting | live | reconnecting | error | taken | off
      err: null, off: "",
      tabs: [], active: "", nav: {}, login: { site: "", login: null },
      maxTabs: 6, idleMin: 10, mem: null,
      phone: window.matchMedia(PHONE_MQ).matches,
      mode: "desktop", pageW: 0, pageH: 0, gotFrame: false,
      z: 1, left: 0, top: 0,
      dialog: null, pop: "", popData: null, dlNew: false, editable: false,
      soft: [], softRaf: 0,         // moves and scroll steps waiting for the next screen refresh
      typeTo: "",                   // "popup" while an extension's popup has the keyboard
      restarting: false,            // the browser is being opened again (the first extension came)
      homeGo: {},                   // tab id -> {saw}: an address sent from that tab, and whether it began loading
      homeText: {}, homeTab: "",    // what was typed on each tab's start page, and the tab the box now holds
      homeNew: 0, homeKnown: {},    // New tab presses not answered yet, and the tabs there were when it was pressed
      homeLast: "",                 // the newest tab that answered one of them
      homeFocus: false,             // the last New tab is here: its start page takes the keyboard
      homeSubmit: false,            // Go was pressed while New tab was on its way: it goes once the tab is here
      toastTimer: 0, buf: SENT, composing: false, hintShown: false,
      cleanup: [],
    };
  }

  // ---------------- skeleton ----------------
  function render(el) {
    leave();
    _decoding = false; _nextFrame = null;
    S = fresh(el);
    var h = helpers();
    S.marks = window.JavisBrowserMarks(h);
    S.exts = window.JavisBrowserExts(h);
    S.mode = savedMode(S.phone);
    el.innerHTML = '<div class="brw">' +
      '<div class="bw-tb"></div><div class="bw-marks" hidden></div><div class="bw-tabs"></div>' +
      '<div class="bw-frame"><canvas class="bw-canvas" tabindex="-1"></canvas>' +
      '<textarea class="bw-sink" autocapitalize="off" autocomplete="off" autocorrect="off" spellcheck="false" ' +
      'aria-hidden="true" tabindex="-1"></textarea>' + homeHtml() + '<div class="bw-fx"></div></div><div class="bw-over"></div></div>';
    S.root = el.querySelector(".brw");
    S.tb = el.querySelector(".bw-tb");
    S.tabsEl = el.querySelector(".bw-tabs");
    S.marksEl = el.querySelector(".bw-marks");
    S.frame = el.querySelector(".bw-frame");
    S.canvas = el.querySelector(".bw-canvas");
    S.ctx = S.canvas.getContext("2d", { alpha: false });
    S.sink = el.querySelector(".bw-sink");
    S.fx = el.querySelector(".bw-fx");
    S.over = el.querySelector(".bw-over");
    S.home = el.querySelector(".bw-home");
    S.homeIn = S.home.querySelector("input");
    S.sink.value = SENT;
    buildToolbar();
    bindFrame();
    bindChrome();
    S.marks.bind();
    S.exts.bind();
    drawAll();
    connect();
  }

  /** What browser-marks.js and browser-exts.js get to work with. */
  function helpers() {
    return { st: function () { return S; }, live: live, on: on, send: send, soft: soft, go: go, tw: tw, ic: ic, esc: esc,
      toast: toast, head: head, infoBtn: infoBtn, infoBody: infoBody, setHtml: setHtml, openPop: openPop, closePop: closePop,
      drawPop: drawPop, drawFx: drawFx, syncToolbar: syncToolbar, focusSink: focusSink, displayUrl: displayUrl,
      toPage: toPage, modsOf: modsOf, call: call, pickFile: pickFile };
  }
  /** One request to the server: a GET, or a POST of `body` (a form when a file is in it). Always resolves, with
   *  {ok: false, error} when Javis could not be reached. */
  function call(url, body) {
    var opt = {}, keys = Object.keys(body || {});
    if (keys.some(function (k) { return body[k] instanceof Blob; })) {
      opt = { method: "POST", body: new FormData() };
      keys.forEach(function (k) { opt.body.append(k, body[k]); });
    } else if (body) opt = { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(url, opt).then(function (r) { return r.json(); })
      .catch(function () { return { ok: false, error: tw("brw.net_error") }; });
  }
  function pickFile(accept, fn) {
    var inp = document.createElement("input");
    inp.type = "file"; inp.accept = accept;
    inp.onchange = function () { if (inp.files[0] && S) fn(inp.files[0]); };
    inp.click();
  }

  function leave() {
    if (!S) return;
    var s = S;
    S = null;
    s.gone = true;
    clearTimeout(s.retryTimer);
    clearTimeout(s.toastTimer);
    clearTimeout(s.hintTimer);
    cancelAnimationFrame(s.softRaf);
    s.cleanup.forEach(function (fn) { try { fn(); } catch (e) {} });
    if (s.ws) { try { s.ws.close(1000); } catch (e) {} }
  }

  function on(target, ev, fn, opt) {
    target.addEventListener(ev, fn, opt);
    S.cleanup.push(function () { target.removeEventListener(ev, fn, opt); });
  }

  function buildToolbar() {
    var p = S.phone;
    S.root.classList.toggle("bw-phone", p);
    var addr = '<div class="bw-addr"><span class="bw-addr-ic">' + ic("search") + '</span>' +
      '<input type="text" enterkeyhint="go" autocapitalize="off" autocomplete="off" spellcheck="false" ' +
      'aria-label="' + esc(tw("brw.addr_ph")) + '" placeholder="' + esc(tw(p ? "brw.addr_ph_short" : "brw.addr_ph")) + '">' +
      (p ? '<button type="button" class="bw-key" data-act="save" title="' + esc(tw("brw.save_login")) + '">' + ic("key-round") +
        "</button>" : '<button type="button" class="bw-key bw-star" data-mkact="star">' + ic("star") + "</button>") + "</div>";
    if (p) {
      S.tb.innerHTML = btn("back", "arrow-left", "brw.back") + addr +
        '<button type="button" class="bw-tabcount" data-act="tabs" title="' + esc(tw("brw.tabs")) + '"><span>0</span></button>' +
        btn("kbd", "keyboard", "brw.keyboard") + btn("menu", "ellipsis", "brw.more");
    } else {
      S.tb.innerHTML = btn("back", "arrow-left", "brw.back") + btn("forward", "arrow-right", "brw.forward") +
        btn("reload", "rotate-cw", "brw.reload") + addr +
        '<button type="button" class="bw-chip" data-act="save"><span class="bw-chip-ic">' + ic("key-round") + "</span><span>" +
        esc(tw("brw.save_login")) + "</span></button>" +
        '<span class="bw-exts"></span>' + btn("ext", "puzzle", "brw.ext") + btn("dl", "download", "brw.downloads") +
        btn("menu", "ellipsis", "brw.more");
    }
    S.addr = S.tb.querySelector(".bw-addr input");
    S.tabsEl.hidden = p;
  }
  function btn(act, icon, key) {
    return '<button type="button" class="bw-ib" data-act="' + act + '" title="' + esc(tw(key)) + '" aria-label="' +
      esc(tw(key)) + '">' + ic(icon) + "</button>";
  }

  // ---------------- drawing ----------------
  function live() { return S && S.state === "live"; }

  function drawAll() { syncToolbar(); S.marks.drawBar(); S.marks.drawTiles(); drawTabs(); drawFx(); drawPop(); }

  // ---------------- start page ----------------
  // A real input on the dashboard, not a page inside the browser: the phone keyboard, autocorrect off and the Go key
  // all behave as in any address bar, and nothing typed here goes through the page picture.
  function homeHtml() {
    return '<div class="bw-home" hidden><form class="bw-home-in" role="search"><div class="bw-big">' + ic("globe") +
      '</div><div class="bw-home-box">' + ic("search") +
      '<input type="text" enterkeyhint="go" autocapitalize="off" autocomplete="off" spellcheck="false" ' +
      'aria-label="' + esc(tw("brw.home_ph")) + '" placeholder="' + esc(tw("brw.home_ph")) + '">' +
      '<button type="submit" class="bw-home-go" title="' + esc(tw("brw.home_go")) + '" aria-label="' + esc(tw("brw.home_go")) +
      '">' + ic("arrow-right") + '</button></div><div class="bw-tiles" hidden></div></form></div>';
  }
  var NEXT = "+";     // S.homeTab while New tab is on its way: what is typed meanwhile belongs to the last new tab
  function homeShown() {
    return !!S && showsHome({ state: S.state, active: S.active, nav: S.nav, going: !!S.homeGo[S.active] });
  }
  function drawHome() {
    if (!S || !S.home) return;
    // The tab list can name a new active tab before its nav comes: until then the start page stays as it is.
    if (S.state === "live" && (S.nav || {}).tab !== S.active) return;
    var on = homeShown(), ask = on && S.homeFocus;
    // One box, but each tab keeps its own text: another tab's address never carries over into this one. While New
    // tab is on its way (NEXT) the box keeps what is typed, for the new tab (newTabHere).
    if (on && S.homeTab !== S.active && S.homeTab !== NEXT) { S.homeTab = S.active; S.homeIn.value = S.homeText[S.active] || ""; }
    if (ask) S.homeFocus = false;
    if (S.home.hidden === !on && !ask) return;
    S.home.hidden = !on;
    var ae = document.activeElement;
    if (!on) { if (ae === S.homeIn) S.homeIn.blur(); return; }
    // On a computer the box takes the keyboard at once, as a new tab does; on a phone that would push the keyboard up
    // on every visit, so it waits for a tap (or for New tab, which asks for it).
    if (ask || (!S.phone && !S.pop && (!ae || ae === document.body || ae === S.sink || ae === S.canvas ||
        (ae.tagName === "BUTTON" && S.root.contains(ae))))) focusHome();
  }
  /** New tab pressed. Every press empties the box, which keeps the keyboard if a start page is up, and what is typed
   *  until the last of them is answered belongs to that last new tab: never to a tab in between, nor the old one. */
  function askNewTab() {
    if (!S.homeNew) {
      S.homeKnown = {}; S.homeLast = "";
      S.tabs.forEach(function (t) { S.homeKnown[t.id] = 1; });
      if (S.active) S.homeKnown[S.active] = 1;
    }
    S.homeNew++;
    S.homeTab = NEXT; S.homeIn.value = ""; S.homeSubmit = false;
    focusHome();
  }
  function newTabHere(id) {
    S.homeTab = id; S.homeText[id] = S.homeIn.value; S.homeFocus = true;
    if (S.homeSubmit) { S.homeSubmit = false; setTimeout(submitHome, 0); }   // Go was pressed before it came
  }
  /** The pending New tab presses end without a tab for the typed text (a refusal, a new connection). */
  function dropNewTab() {
    S.homeNew = 0; S.homeSubmit = false;
    if (S.homeTab === NEXT) S.homeTab = "";      // the shown tab's own text comes back
  }
  function focusHome() {
    if (!S || !S.homeIn || S.home.hidden) return false;
    if (document.activeElement === S.homeIn) return true;    // already typing there: the caret and text stay
    try { S.homeIn.focus({ preventScroll: true }); } catch (e) { S.homeIn.focus(); }
    S.homeIn.select();      // as in an address bar, typing replaces what is there
    return true;
  }
  /** Forget what belongs to tabs that are gone (closed, or a sleeping tab now woken under a new id). */
  function pruneHome() {
    var ids = {};
    S.tabs.forEach(function (t) { ids[t.id] = 1; });
    [S.homeGo, S.homeText].forEach(function (o) { Object.keys(o).forEach(function (k) { if (!ids[k]) delete o[k]; }); });
  }
  function submitHome() {
    if (!S || !S.homeIn) return;
    var v = S.homeIn.value.trim();
    // Before the new tab is here the server would open the address in the tab New tab was pressed on: it waits.
    if (S.homeTab === NEXT) { S.homeSubmit = !!v; return; }
    if (!v || !go(v)) return;
    S.homeIn.blur();
    if (!S.phone) focusSink();
  }
  /** An address typed in either box: hide the start page for this tab until the browser has an answer. */
  function go(v) {
    if (!S || !live() || !send({ type: "navigate", url: v })) return false;
    S.homeGo[S.active] = { saw: false };
    drawFx();
    return true;
  }

  function syncToolbar() {
    if (!S) return;
    var n = S.nav || {}, okv = live() && !!S.active;
    var q = function (a) { return S.tb.querySelector('[data-act="' + a + '"]'); };
    var set = function (a, dis) { var b = q(a); if (b) b.disabled = !!dis; };
    set("back", !okv || !n.can_back);
    set("forward", !okv || !n.can_forward);
    var r = q("reload");
    if (r) {
      r.disabled = !okv;
      var stop = !!n.loading && !n.crashed;
      r.dataset.act = "reload";
      setHtml(r, ic(stop ? "x" : "rotate-cw"));
      r.title = tw(stop ? "brw.stop" : "brw.reload");
      r.dataset.stop = stop ? "1" : "";
    }
    if (S.addr && document.activeElement !== S.addr) S.addr.value = displayUrl(n.url);
    S.addr.disabled = !live();
    var aic = S.tb.querySelector(".bw-addr-ic");
    setHtml(aic, ic(n.url && /^https:/.test(n.url) ? "lock" : n.url && n.url !== "about:blank" ? "globe" : "search"));
    var lg = S.login && S.login.login, site = S.login && S.login.site;
    var chip = S.tb.querySelector(".bw-chip");
    if (chip) {
      chip.hidden = !live() || !site;
      chip.classList.toggle("bw-on", !!lg);
      chip.classList.toggle("bw-open", S.pop === "save");
      var label = lg ? lg.name : tw("brw.save_login");
      if (chip.lastChild.textContent !== label) chip.lastChild.textContent = label;
      chip.title = lg ? tw("brw.saved_as", { name: lg.name }) : tw("brw.save_login");
    }
    var star = S.tb.querySelector(".bw-star");
    if (star) {
      var saved = S.marks.saved();
      star.hidden = !live() || !S.marks.here();
      star.classList.toggle("bw-on", saved);
      star.title = tw(saved ? "brw.star_edit" : "brw.star");
      star.setAttribute("aria-label", star.title);
    }
    var pins = S.tb.querySelector(".bw-exts");
    if (pins) setHtml(pins, live() ? S.exts.pinned() : "");
    var xb = q("ext");
    if (xb) xb.classList.toggle("bw-open", S.pop === "ext");
    var key = S.phone && S.tb.querySelector(".bw-key");
    if (key) {
      key.hidden = !live() || !site;
      key.classList.toggle("bw-on", !!lg);
      setHtml(key, ic("key-round") + (lg ? '<i class="bw-dot"></i>' : ""));
    }
    var dl = q("dl");
    if (dl) { dl.classList.toggle("bw-open", S.pop === "dl" || S.pop === "clean"); setHtml(dl, ic("download") + (S.dlNew ? '<i class="bw-dot"></i>' : "")); }
    var menu = q("menu");
    if (menu) { menu.classList.toggle("bw-open", S.pop === "menu"); setHtml(menu, ic("ellipsis") + (S.phone && S.dlNew ? '<i class="bw-dot"></i>' : "")); }
    var tc = S.tb.querySelector(".bw-tabcount span");
    if (tc) tc.textContent = String(S.tabs.length);
    var kb = q("kbd");
    if (kb) {
      kb.disabled = !okv;
      kb.classList.toggle("bw-open", document.activeElement === S.sink);
      setHtml(kb, ic("keyboard") + (S.editable && document.activeElement !== S.sink ? '<i class="bw-dot" style="background:var(--green)"></i>' : ""));
    }
  }

  // Rewriting a button's insides between mousedown and mouseup loses the click (the press started on an element that
  // is gone), and focus moves redraw the toolbar right then. So a part is only rewritten when it really changes.
  function setHtml(el, html) {
    if (el && el._bpHtml !== html) { el._bpHtml = html; el.innerHTML = html; }
  }

  // Chromium titles a blank page "about:blank"; here it is a New tab, like the start page it shows.
  function tabTitle(t) { return (t.title !== "about:blank" && t.title) || hostOf(t.url) || tw("brw.new_tab"); }
  function tabIcon(t) {
    return t.loading ? ic("loader-circle", { cls: "bw-spin" }) : t.crashed ? ic("triangle-alert") : ic("globe");
  }

  function drawTabs() {
    if (!S || S.phone) return;
    if (!live()) { setHtml(S.tabsEl, ""); S.tabsEl.hidden = true; return; }
    S.tabsEl.hidden = false;
    setHtml(S.tabsEl, S.tabs.map(function (t) {
      return '<div class="bw-tab' + (t.id === S.active ? " bw-on" : "") + (t.sleeping ? " bw-sleep" : "") + '" data-tab="' +
        esc(t.id) + '" title="' + esc(t.title || t.url) + '">' + tabIcon(t) + '<span class="bw-tt">' + esc(tabTitle(t)) +
        '</span><button type="button" class="bw-x" data-close="' + esc(t.id) + '" title="' + esc(tw("brw.close_tab")) + '">' +
        ic("x") + "</button></div>";
    }).join("") + '<button type="button" class="bw-ib bw-add" data-act="newtab" title="' + esc(tw("brw.new_tab")) + '"' +
      (S.tabs.length >= S.maxTabs ? " disabled" : "") + ">" + ic("plus") + "</button>");
  }

  /** Everything drawn over the page picture: load bar, empty and error states, the other-device veil, page dialogs. */
  function drawFx() {
    if (!S) return;
    drawHome();
    var h = "";
    var n = S.nav || {}, home = !S.home.hidden;
    if (live() && n.loading && !home) h += '<div class="bw-loadbar"></div>';
    if (S.state === "connecting" || (live() && !S.everFrame && !n.crashed && !home)) {
      h += '<div class="bw-empty"><div class="bw-big">' + ic("loader-circle", { cls: "bw-spin" }) + "</div><b>" +
        esc(tw(S.state !== "connecting" ? "common.loading" : S.restarting ? "brw.restarting" : "brw.starting")) + "</b></div>";
    } else if (S.state === "reconnecting") {
      h += '<div class="bw-empty"><div class="bw-big">' + ic("loader-circle", { cls: "bw-spin" }) + "</div><b>" +
        esc(tw("brw.reconnecting")) + "</b></div>";
    } else if (S.state === "error") {
      var e = S.err || {};
      if (e.code === "missing") {
        h += '<div class="bw-empty"><div class="bw-big">' + ic("globe") + "</div><b>" + esc(tw("brw.missing_t")) + "</b><p>" +
          esc(e.message) + '</p><div class="bw-row2"><button type="button" class="bw-btn bw-pri" data-act="tools">' +
          ic("download") + esc(tw("brw.missing_btn")) + "</button></div></div>";
      } else {
        h += '<div class="bw-empty"><div class="bw-big">' + ic("triangle-alert") + "</div><b>" + esc(tw("brw.error_t")) +
          "</b><p>" + esc(e.message || "") + "</p>" + (e.code === "auth" || e.code === "disabled" ? "" :
          '<div class="bw-row2"><button type="button" class="bw-btn bw-pri" data-act="retry">' + ic("rotate-cw") +
          esc(tw("brw.retry")) + "</button></div>") + "</div>";
      }
    } else if (S.state === "off") {
      var why = S.off === "idle" ? tw("brw.off_idle", { min: S.idleMin }) : S.off === "crashed" ? tw("brw.off_crash") : tw("brw.off_manual");
      h += '<div class="bw-empty"><div class="bw-big">' + ic("power") + "</div><b>" + esc(tw("brw.off_t")) + "</b><p>" +
        esc(why) + '</p><div class="bw-row2"><button type="button" class="bw-btn bw-pri" data-act="start">' + ic("power") +
        esc(tw("brw.turn_on")) + "</button></div></div>";
    } else if (live() && n.crashed) {
      h += '<div class="bw-empty"><div class="bw-big">' + ic("triangle-alert") + "</div><b>" + esc(tw("brw.crashed_t")) +
        '</b><div class="bw-row2"><button type="button" class="bw-btn bw-pri" data-act="reload">' + ic("rotate-cw") +
        esc(tw("brw.reload")) + "</button></div></div>";
    }
    if (S.state === "taken") {
      h += '<div class="bw-veil"><div class="bw-card"><div class="bw-big">' + ic("monitor-smartphone") + "</div><b>" +
        esc(tw("brw.other_t")) + "</b><p>" + esc(tw("brw.other_p")) + '</p><button type="button" class="bw-btn bw-pri" ' +
        'data-act="takeback">' + esc(tw("brw.use_here")) + "</button></div></div>";
    }
    if (live() && S.z > 1.01) {
      h += '<button type="button" class="bw-zoom" data-act="unzoom">' + ic("search") + Math.round(S.z * 100) + "% · " +
        esc(tw("brw.zoom_reset")) + "</button>";
    } else if (live() && S.phone && S.mode === "desktop" && S.gotFrame && !S.hintShown && !home) {
      h += '<div class="bw-hint">' + esc(tw("brw.pinch_hint")) + "</div>";
      if (!S.hintTimer) S.hintTimer = setTimeout(function () { if (S) { S.hintShown = true; drawFx(); } }, 5000);
    }
    if (live()) h += S.exts.offerHtml();
    if (S.dialog) h += dialogHtml(S.dialog);
    if (h === S.fxHtml) return;
    S.fxHtml = h;
    var toast = S.fx.querySelector(".bw-toast");
    var typed = S.fx.querySelector(".bw-pagedlg input");
    var keepText = typed && S.dialog ? typed.value : null, hadFocus = typed && document.activeElement === typed;
    S.fx.innerHTML = h;
    if (toast) S.fx.appendChild(toast);
    var dlgIn = S.fx.querySelector(".bw-pagedlg input");
    if (dlgIn && keepText !== null) { dlgIn.value = keepText; if (hadFocus) dlgIn.focus(); }
    if (dlgIn && !S.dialogFocused) { S.dialogFocused = true; dlgIn.focus(); dlgIn.select(); }
  }

  function dialogHtml(d) {
    var host = hostOf((S.tabs.filter(function (t) { return t.id === d.tab; })[0] || {}).url) || hostOf(S.nav.url);
    var b4u = d.kind === "beforeunload";
    var foot = d.kind === "alert" ? '<button type="button" class="bw-btn bw-pri" data-dlg="1">' + esc(tw("brw.ok")) + "</button>" :
      '<button type="button" class="bw-btn" data-dlg="0">' + esc(tw(b4u ? "brw.stay" : "brw.cancel")) + "</button>" +
      '<button type="button" class="bw-btn bw-pri" data-dlg="1">' + esc(tw(b4u ? "brw.leave_page" : "brw.ok")) + "</button>";
    return '<div class="bw-scrim"></div><div class="bw-pagedlg" role="dialog"><div class="bw-from">' + ic("globe") +
      esc(tw("brw.dlg_from", { host: host || "?" })) + '</div><div class="bw-msg">' + esc(b4u ? tw("brw.leave_q") : d.message) +
      "</div>" + (d.kind === "prompt" ? '<input class="bw-field" type="text" value="' + esc(d.default_text || "") + '">' : "") +
      '<div class="bw-actions">' + foot + "</div></div>";
  }

  function toast(msg, opt) {
    if (!S) return;
    opt = opt || {};
    clearTimeout(S.toastTimer);
    var old = S.fx.querySelector(".bw-toast");
    if (old) old.remove();
    var d = document.createElement("div");
    d.className = "bw-toast" + (opt.warn ? " bw-warn" : "");
    d.innerHTML = ic(opt.warn ? "triangle-alert" : "circle-check") + "<span>" + esc(msg) + "</span>" +
      (opt.action ? '<button type="button" class="bw-btn bw-sm" data-toast="1">' + esc(opt.action) + "</button>" : "");
    if (opt.action) d.querySelector("[data-toast]").onclick = function () { d.remove(); opt.run(); };
    S.fx.appendChild(d);
    S.toastTimer = setTimeout(function () { d.remove(); }, opt.action ? 7000 : 4000);
  }

  // ---------------- popovers and sheets ----------------
  function openPop(name, data) {
    if (!S) return;
    if (S.pop === name && !data) return closePop();
    S.pop = name; S.popData = data || {};
    if (name === "dl") S.dlNew = false;
    drawPop(); syncToolbar();
    if (name === "menu") refreshStatus();
    if (name === "dl") loadDownloads();
    if (name === "save") loadSavePreview();
  }
  function closePop() {
    if (!S) return;
    S.pop = ""; S.popData = null;
    drawPop(); syncToolbar();
  }

  function drawPop() {
    if (!S) return;
    if (!S.pop) { S.over.innerHTML = ""; return; }
    // A redraw replaces every element: the box being typed in gets its caret back, a scrolled list stays where it was.
    var ae = document.activeElement, keep = S.over.contains(ae) && ae.dataset.keep, from = keep ? ae.selectionStart : 0;
    var boxNow = S.over.lastElementChild, scrolled = boxNow && S.drawnPop === S.pop ? boxNow.scrollTop : 0;
    S.drawnPop = S.pop;
    var inner = S.pop === "menu" ? menuHtml() : S.pop === "save" ? saveHtml() : S.pop === "dl" ? dlHtml() :
      S.pop === "clean" ? cleanHtml() : S.pop === "tabs" ? tabsSheetHtml() : S.pop === "copy" ? copyHtml() :
      S.pop === "ext" ? S.exts.html() : S.marks.html(S.pop);
    if (S.pop === "clean" || S.pop === "copy") {
      S.over.innerHTML = '<div class="bw-scrim" data-act="closepop"></div><div class="bw-modal">' + inner + "</div>";
    } else if (S.phone) {
      S.over.innerHTML = '<div class="bw-scrim" data-act="closepop"></div><div class="bw-sheet"><div class="bw-grab"></div>' + inner + "</div>";
    } else {
      S.over.innerHTML = '<div class="bw-scrim bw-clear" data-act="closepop"></div><div class="bw-pop">' + inner + "</div>";
      placePop();
    }
    if (scrolled) S.over.lastElementChild.scrollTop = scrolled;
    var typing = keep && S.over.querySelector('[data-keep="' + keep + '"]');
    if (typing) { typing.focus(); try { typing.setSelectionRange(from, from); } catch (e) {} }
    var nm = S.over.querySelector("[data-name]");
    if (nm && S.popData && S.popData.focusName) { S.popData.focusName = false; nm.focus(); nm.select(); }
  }

  function placePop() {
    var pop = S.over.querySelector(".bw-pop");
    if (!pop) return;
    var by = { save: '[data-act="save"]', menu: '[data-act="menu"]', ext: '[data-act="ext"]', mark: ".bw-star",
      marks: S.marksEl.hidden ? '[data-act="menu"]' : '[data-mkact="all"]' };
    var anchor = S.pop === "folder" ? S.popData.at : S.root.querySelector(by[S.pop] || '[data-act="dl"]');
    if (anchor && !anchor.offsetWidth) anchor = null;
    var rr = S.root.getBoundingClientRect();
    var ar = anchor ? anchor.getBoundingClientRect() : { right: rr.right - 12, bottom: rr.top + 56 };
    if (S.pop === "folder") {        // a folder opens under its name, wherever on the bar that is
      pop.style.top = Math.round(ar.bottom - rr.top + 6) + "px";
      pop.style.left = Math.max(12, Math.min(Math.round((ar.left || 0) - rr.left), rr.width - pop.offsetWidth - 12)) + "px";
      return;
    }
    pop.style.top = Math.round(ar.bottom - rr.top + 6) + "px";
    pop.style.right = Math.max(12, Math.round(rr.right - ar.right)) + "px";
  }

  function head(titleKey, extra, info) {
    return '<div class="bw-h"><b>' + esc(tw(titleKey)) + "</b>" + (info ? infoBtn() : "") + (extra || "") +
      '<span class="bw-sp"></span><button type="button" class="bw-ib" data-act="closepop" title="' + esc(tw("brw.close")) + '">' +
      ic("x") + "</button></div>";
  }

  function menuHtml() {
    var n = S.nav || {}, okv = live() && !!S.active, rows = "";
    if (S.phone) {
      rows += mrow("forward", "arrow-right", tw("brw.forward"), !okv || !n.can_forward) +
        mrow("reload", "rotate-cw", tw("brw.reload"), !okv) +
        '<button type="button" class="bw-mrow' + (S.marks.saved() ? " bw-starred" : "") + '" data-mkact="star"' +
        (okv && S.marks.here() ? "" : " disabled") + ">" + ic("star") + '<span class="bw-grow">' +
        esc(tw(S.marks.saved() ? "brw.star_edit" : "brw.star")) + '</span></button><div class="bw-sepl"></div>';
    }
    rows += mrow("marks", "bookmark", tw("brw.marks"), false, count(S.marks.count()));
    if (S.phone) {
      rows += mrow("ext", "puzzle", tw("brw.ext"), false, count(S.exts.count())) +
        mrow("dl", "download", tw("brw.downloads"), false, S.dlNew ? '<i class="bw-dot" style="position:static"></i>' : "");
    }
    rows += '<div class="bw-sepl"></div>';
    rows += '<div class="bw-segrow"><span class="bw-grow">' + esc(tw("brw.view")) + '</span><span class="bw-seg">' +
      '<button type="button" data-mode="desktop" class="' + (S.mode === "desktop" ? "bw-on" : "") + '">' + ic("monitor") +
      esc(tw("brw.view_desktop")) + '</button><button type="button" data-mode="mobile" class="' + (S.mode === "mobile" ? "bw-on" : "") +
      '">' + ic("smartphone") + esc(tw("brw.view_mobile")) + "</button></span></div>" +
      mrow("copy", "copy", tw("brw.copy_sel"), !okv) + mrow("cookies", "cookie", tw("brw.open_cookies"), false) +
      '<div class="bw-sepl"></div><div class="bw-memline"><span>' + esc(S.mem ? tw("brw.mem", { mb: S.mem, n: S.tabs.length, max: S.maxTabs }) :
        tw("brw.mem_tabs", { n: S.tabs.length, max: S.maxTabs })) + "</span>" + infoBtn() + "</div>" +
      infoBody(esc(tw("brw.mem_info", { min: S.idleMin, max: S.maxTabs }))) +
      '<button type="button" class="bw-mrow bw-danger" data-act="poweroff"' + (live() ? "" : " disabled") + ">" + ic("power") +
      '<span class="bw-grow">' + esc(tw("brw.power_off")) + "</span></button>";
    return rows;
  }
  function count(n) { return n ? '<span class="bw-cnt">' + n + "</span>" : ""; }
  function mrow(act, icon, label, dis, tail) {
    return '<button type="button" class="bw-mrow" data-act="' + act + '"' + (dis ? " disabled" : "") + ">" + ic(icon) +
      '<span class="bw-grow">' + esc(label) + "</span>" + (tail || "") + "</button>";
  }

  function tabsSheetHtml() {
    var rows = S.tabs.map(function (t) {
      return '<div class="bw-trow' + (t.id === S.active ? " bw-on" : "") + '" data-tab="' + esc(t.id) + '"><span class="bw-fi">' +
        tabIcon(t) + '</span><div class="bw-grow"><div class="bw-nm">' + esc(tabTitle(t)) + '</div><div class="bw-url">' +
        esc(displayUrl(t.url)) + '</div></div><button type="button" class="bw-act" data-close="' + esc(t.id) + '" title="' +
        esc(tw("brw.close_tab")) + '">' + ic("x") + "</button></div>";
    }).join("");
    return '<div class="bw-h"><b>' + esc(tw("brw.tabs")) + '</b><span class="bw-muted">' + S.tabs.length + "/" + S.maxTabs +
      '</span><span class="bw-sp"></span><button type="button" class="bw-btn bw-sm" data-act="newtab"' +
      (S.tabs.length >= S.maxTabs ? " disabled" : "") + ">" + ic("plus") + esc(tw("brw.new_tab")) + "</button></div>" + rows;
  }

  function copyHtml() {
    return head("brw.copy_title") + '<div class="bw-flabel">' + esc(tw("brw.copy_manual")) + "</div>" +
      '<textarea class="bw-copybox" readonly>' + esc(S.popData.text || "") + "</textarea>" +
      '<div class="bw-actions"><button type="button" class="bw-btn" data-act="closepop">' + esc(tw("brw.close")) + "</button></div>";
  }

  // ---- save sign-in (spec 5.8) ----
  function loadSavePreview() {
    var tab = S.active;
    fetch("/browser/save-login/preview?tab=" + encodeURIComponent(tab)).then(function (r) { return r.json(); }).then(function (d) {
      if (!S || S.pop !== "save") return;
      if (!d.ok) { S.popData = { error: d.error || "error" }; drawPop(); return; }
      var sel = d.selected || (d.matches[0] && d.matches[0].id) || "";
      var picked = {};
      d.sites.forEach(function (s) { picked[s.site] = !!s.checked; });
      S.popData = { pv: d, sel: sel, name: d.site, picked: picked, fold: false };
      drawPop();
    }).catch(function () { if (S && S.pop === "save") { S.popData = { error: tw("brw.net_error") }; drawPop(); } });
  }

  function saveHtml() {
    var p = S.popData || {}, d = p.pv;
    var h = head("brw.save_login", "", true) + infoBody(esc(tw("brw.save_info")));
    if (p.error) return h + '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(p.error) + "</span></div>";
    if (!d) return h + '<div class="bw-note">' + esc(tw("common.loading")) + "</div>";
    h += '<div class="bw-siteline">' + ic("globe") + "<div><b>" + esc(d.site) + "</b><small>" + esc(displayUrl(d.url)) +
      "</small></div></div>";
    if (d.matches.length) {
      d.matches.forEach(function (m) {
        h += '<button type="button" class="bw-radio' + (p.sel === m.id ? " bw-on" : "") + '" data-pick-login="' + esc(m.id) +
          '"><span class="bw-rd"></span><div><b>' + esc(tw("brw.save_update", { name: m.name })) + "</b><small>" +
          esc(m.sites.join(", ")) + "</small></div></button>";
      });
      h += '<button type="button" class="bw-radio' + (!p.sel ? " bw-on" : "") + '" data-pick-login=""><span class="bw-rd"></span>' +
        "<div><b>" + esc(tw("brw.save_new")) + "</b><small>" + esc(tw("brw.save_new_sub")) + "</small></div></button>";
    }
    if (!p.sel) {
      h += '<div class="bw-flabel">' + esc(tw("brw.save_name")) + '</div><input class="bw-field" data-name maxlength="80" value="' +
        esc(p.name || "") + '">';
    }
    var others = d.sites.filter(function (s) { return s.site !== d.site; });
    if (others.length) {
      h += '<button type="button" class="bw-fold' + (p.fold ? " bw-open" : "") + '" data-act="fold">' + ic("chevron-right") +
        esc(tw("brw.save_more_sites")) + '<span class="bw-cnt">' + others.length + "</span></button>";
      if (p.fold) {
        h += others.map(function (s) {
          var on = !!p.picked[s.site];
          return '<div class="bw-srow' + (on ? " bw-picked" : "") + '"><div class="bw-grow">' + esc(s.site) + "<br><small>" +
            esc(tw("brw.n_cookies", { n: s.count })) + '</small></div><button type="button" class="bw-act" data-site="' +
            esc(s.site) + '" title="' + esc(tw(on ? "brw.remove" : "brw.add")) + '">' + ic(on ? "x" : "plus") + "</button></div>";
        }).join("");
      }
    }
    if (d.encryption === false) h += '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(tw("lv.no_crypto")) + "</span></div>";
    else h += '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(tw("brw.save_risk")) + "</span></div>";
    h += '<div class="bw-actions"><button type="button" class="bw-btn bw-pri" data-act="dosave"' +
      (p.busy || d.encryption === false ? " disabled" : "") + ">" + ic("check") + esc(tw(p.busy ? "brw.saving" : "brw.save_btn")) +
      "</button></div>";
    return h;
  }

  function doSave() {
    var p = S.popData || {}, d = p.pv;
    if (!d || p.busy) return;
    var nameEl = S.over.querySelector("[data-name]");
    if (nameEl) p.name = nameEl.value.trim();
    var sites = Object.keys(p.picked).filter(function (k) { return p.picked[k]; });
    if (!sites.length) { toast(tw("brw.save_pick_one"), { warn: true }); return; }
    p.busy = true; drawPop();
    fetch("/browser/save-login", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab: S.active, sites: sites, login_id: p.sel || "", name: p.sel ? "" : (p.name || d.site) }) })
      .then(function (r) { return r.json(); }).then(function (res) {
        if (!S) return;
        if (!res.ok) { p.busy = false; drawPop(); toast(res.error || tw("brw.net_error"), { warn: true }); return; }
        closePop();
        toast(tw("brw.saved"), { action: tw("brw.view_btn"), run: function () { if (window.JavisNav) window.JavisNav.go("logins"); } });
      }).catch(function () { if (S) { p.busy = false; drawPop(); toast(tw("brw.net_error"), { warn: true }); } });
  }

  // ---- downloads (spec 5.9) ----
  function loadDownloads() {
    fetch("/browser/downloads?brain=" + encodeURIComponent(brain())).then(function (r) { return r.json(); }).then(function (d) {
      if (!S || (S.pop !== "dl" && S.pop !== "clean")) return;
      S.dl = d.ok ? d : { files: [], total_bytes: 0, error: d.error };
      if (S.pop === "dl") drawPop();
    }).catch(function () { if (S && S.pop === "dl") { S.dl = { files: [], error: tw("brw.net_error") }; drawPop(); } });
  }

  function dlHtml() {
    var d = S.dl;
    var sum = d && !d.error ? '<span class="bw-muted">' + esc(tw("brw.dl_summary", { n: d.files.length, size: fmtSize(d.total_bytes) })) + "</span>" : "";
    var h = '<div class="bw-h"><b>' + esc(tw("brw.downloads")) + "</b>" + sum + '<span class="bw-sp"></span>' +
      (d && d.files && d.files.length ? '<button type="button" class="bw-btn bw-sm" data-act="clean">' + ic("eraser") +
        esc(tw("brw.dl_clean")) + "</button>" : "") +
      '<button type="button" class="bw-ib" data-act="closepop" title="' + esc(tw("brw.close")) + '">' + ic("x") + "</button></div>";
    if (!d) return h + '<div class="bw-note">' + esc(tw("common.loading")) + "</div>";
    if (d.error) return h + '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(d.error) + "</span></div>";
    if (!d.files.length) h += '<div class="bw-note">' + esc(tw("brw.dl_empty")) + "</div>";
    var last = "", shown = d.files.slice(0, 200), confirmPath = S.popData && S.popData.confirm;
    shown.forEach(function (f) {
      var g = dayLabel(f.mtime);
      if (g !== last) { h += '<div class="bw-dlgrp">' + esc(g) + "</div>"; last = g; }
      var t = new Date(f.mtime * 1000);
      h += '<div class="bw-dlrow"><span class="bw-fi">' + ic(fileIcon(f.name)) + '</span><div class="bw-grow"><div class="bw-nm" title="' +
        esc(f.name) + '">' + esc(f.name) + '</div><div class="bw-mt"><span>' + esc(fmtSize(f.size)) + " · " + pad(t.getHours()) + ":" +
        pad(t.getMinutes()) + "</span>" + (f.in_use ? '<span class="bw-tag">' + ic("link") + esc(tw("brw.in_use")) + "</span>" : "") +
        '</div></div><button type="button" class="bw-act" data-open="' + esc(f.path) + '" title="' + esc(tw("brw.open")) + '">' +
        ic("external-link") + '</button><button type="button" class="bw-act" data-del="' + esc(f.path) + '" title="' +
        esc(tw("brw.delete")) + '">' + ic("trash-2") + "</button></div>";
      if (confirmPath === f.path) {
        h += '<div class="bw-confirm"><span class="bw-grow">' + esc(tw(f.in_use ? "brw.del_confirm_used" : "brw.del_confirm")) +
          '</span><button type="button" class="bw-btn bw-sm" data-act="nodel">' + esc(tw("brw.keep")) + "</button>" +
          '<button type="button" class="bw-btn bw-sm bw-danger" data-dodel="' + esc(f.path) + '">' + esc(tw("brw.delete")) + "</button></div>";
      }
    });
    if (d.files.length > shown.length) h += '<div class="bw-note">' + esc(tw("brw.dl_more", { n: d.files.length - shown.length })) + "</div>";
    if (d.scan_complete === false) h += '<div class="bw-note">' + esc(tw("brw.dl_scan_partial")) + "</div>";
    h += '<div class="bw-foot"><div class="bw-swrow"><span>' + esc(tw("brw.auto_clean")) + "</span>" + infoBtn() +
      '<span class="bw-grow"></span><button type="button" class="bw-sw' + (d.auto_clean_days > 0 ? " bw-on" : "") +
      '" data-act="autoclean" role="switch" aria-checked="' + (d.auto_clean_days > 0) + '" aria-label="' + esc(tw("brw.auto_clean")) +
      '"></button></div>' + infoBody(esc(tw("brw.auto_clean_info"))) +
      '<div class="bw-pathline">' + ic("folder-tree") + esc(d.folder || "attachments/browser") + "</div></div>";
    return h;
  }

  function deleteFile(path) {
    fetch("/browser/downloads/delete", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ brain: brain(), paths: [path] }) }).then(function (r) { return r.json(); }).then(function (res) {
      if (!S) return;
      S.popData = {};
      if (!res.ok || !res.deleted.length) toast(res.error || tw("brw.del_failed"), { warn: true });
      loadDownloads();
    }).catch(function () { if (S) toast(tw("brw.net_error"), { warn: true }); });
  }

  function setAutoClean() {
    var d = S.dl;
    if (!d) return;
    var days = d.auto_clean_days > 0 ? 0 : 30;
    fetch("/browser/downloads/auto-clean", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ days: days }) }).then(function (r) { return r.json(); }).then(function (res) {
      if (!S || !S.dl) return;
      if (res.ok) { S.dl.auto_clean_days = res.auto_clean_days; drawPop(); } else toast(res.error, { warn: true });
    }).catch(function () { if (S) toast(tw("brw.net_error"), { warn: true }); });
  }

  // ---- clean up (spec 5.9): the server works the list out, always ----
  function openClean() { S.pop = "clean"; S.popData = { days: 30, plan: null, show: false }; drawPop(); syncToolbar(); planClean(); }
  function planClean() {
    var p = S.popData, days = p.days;
    p.plan = null; drawPop();
    fetch("/browser/downloads/cleanup", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ brain: brain(), older_than_days: days, dry_run: true }) }).then(function (r) { return r.json(); })
      .then(function (res) {
        if (!S || S.pop !== "clean" || S.popData !== p || p.days !== days) return;
        p.plan = res.ok ? res : { error: res.error || "error" };
        drawPop();
      }).catch(function () { if (S && S.popData === p) { p.plan = { error: tw("brw.net_error") }; drawPop(); } });
  }
  function cleanHtml() {
    var p = S.popData, h = head("brw.clean_title");
    h += '<div class="bw-chips">' + [7, 30, 90, 0].map(function (n) {
      return '<button type="button" class="bw-rchip' + (p.days === n ? " bw-on" : "") + '" data-days="' + n + '"><span class="bw-rd"></span>' +
        esc(n ? tw("brw.older", { n: n }) : tw("brw.all")) + "</button>";
    }).join("") + "</div>";
    var pl = p.plan;
    if (!pl) return h + '<div class="bw-note">' + esc(tw("common.loading")) + "</div>";
    if (pl.error) return h + '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(pl.error) + "</span></div>";
    var kept = pl.kept_in_use ? "<small>" + esc(tw("brw.clean_kept", { n: pl.kept_in_use })) + "</small>" : "";
    if (!pl.files.length) {
      h += '<div class="bw-sum"><b>' + esc(tw("brw.clean_none")) + "</b>" + kept + "</div>";
    } else {
      h += '<div class="bw-sum"><b>' + esc(tw("brw.clean_will", { n: pl.files.length, size: fmtSize(pl.freed_bytes) })) + "</b>" + kept + "</div>" +
        '<button type="button" class="bw-fold' + (p.show ? " bw-open" : "") + '" data-act="showfiles">' + ic("chevron-right") +
        esc(tw("brw.clean_show", { n: pl.files.length })) + "</button>" +
        (p.show ? '<div class="bw-flist">' + pl.files.slice(0, 300).map(function (f) {
          return "<div><span>" + esc(f.name) + "</span><span>" + esc(fmtSize(f.size)) + "</span></div>";
        }).join("") + "</div>" : "");
    }
    h += '<div class="bw-actions"><button type="button" class="bw-btn" data-act="backdl">' + esc(tw("brw.cancel")) + "</button>" +
      (pl.files.length ? '<button type="button" class="bw-btn bw-danger" data-act="doclean"' + (p.busy ? " disabled" : "") + ">" +
        ic("trash-2") + esc(tw("brw.clean_go", { n: pl.files.length })) + "</button>" : "") + "</div>";
    return h;
  }
  function doClean() {
    var p = S.popData;
    if (!p || p.busy || !p.plan || !p.plan.files) return;
    p.busy = true; drawPop();
    fetch("/browser/downloads/cleanup", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ brain: brain(), older_than_days: p.days, dry_run: false,
        only: p.plan.files.map(function (f) { return f.path; }) }) }).then(function (r) { return r.json(); })
      .then(function (res) {
        if (!S) return;
        if (!res.ok) { p.busy = false; drawPop(); toast(res.error, { warn: true }); return; }
        toast(tw("brw.deleted", { n: res.deleted || 0, size: fmtSize(res.freed_bytes) }));
        S.pop = "dl"; S.popData = {}; S.dl = null; drawPop(); syncToolbar(); loadDownloads();
      }).catch(function () { if (S) { p.busy = false; drawPop(); toast(tw("brw.net_error"), { warn: true }); } });
  }

  function refreshStatus() {
    fetch("/browser/status").then(function (r) { return r.json(); }).then(function (d) {
      if (!S || !d.ok) return;
      S.mem = d.mem_mb || null;
      if (S.pop === "menu") drawPop();
    }).catch(function () {});
  }

  // ---------------- connection ----------------
  function connect() {
    if (!S || S.gone) return;
    var gen = ++S.gen;
    var ws;
    try { ws = new WebSocket(WS_BASE + "/ws/browser?brain=" + encodeURIComponent(brain())); } catch (e) { return retryLater(); }
    ws.binaryType = "arraybuffer";
    S.ws = ws;
    ws.onopen = function () { if (S && gen === S.gen) S.retry = 0; };
    ws.onmessage = function (ev) {
      if (!S || gen !== S.gen) return;
      if (typeof ev.data === "string") {
        var m;
        try { m = JSON.parse(ev.data); } catch (e) { return; }
        onMessage(m);
      } else onFrame(ev.data);
    };
    ws.onclose = function (ev) {
      if (!S || gen !== S.gen || S.gone) return;
      S.ws = null;
      S.exts.gone();
      if (ev.code === 1008) { sessionEnded(gen); return; }
      if (S.state === "taken" || S.state === "error") return;
      S.state = "reconnecting"; drawAll();
      retryLater();
    };
  }
  // 1008 = the session that opened this socket ended. This device may hold a newer one (see afterSessionEnd). A
  // question that cannot be asked (network) counts as "try again". `s` is this visit of the page: an answer that
  // comes back after the page was left and opened again belongs to nobody.
  function sessionEnded(gen, asked) {
    var s = S;
    s.state = "reconnecting"; drawAll();
    clearTimeout(s.retryTimer);
    s.retryTimer = setTimeout(function () {
      var mine = function () { return S === s && gen === s.gen && !s.gone; };
      fetch("/auth/status").then(function (r) { return r.json(); }).catch(function () { return null; }).then(function (d) {
        if (!mine()) return;
        if (afterSessionEnd(d) === "retry") { connect(); return; }
        if ((asked || 0) + 1 < SESSION_END_ASKS) { sessionEnded(gen, (asked || 0) + 1); return; }
        s.state = "error"; s.err = { code: "auth", message: tw("brw.signin_needed") }; drawAll();
      });
    }, SESSION_END_WAIT_MS);
  }
  function retryLater() {
    if (!S) return;
    clearTimeout(S.retryTimer);
    var wait = [1000, 2000, 4000, 8000][Math.min(3, S.retry++)];
    S.retryTimer = setTimeout(connect, wait);
  }
  function send(obj) {
    if (!S || !S.ws || S.ws.readyState !== 1) return false;
    // What waits goes first: a click lands where the pointer has got to. Answers to the server do not wait for it.
    if (obj.type !== "ack" && obj.type !== "pong") flushSoft();
    S.ws.send(JSON.stringify(obj));
    return true;
  }
  function flushSoft() {
    var list = S.soft;
    if (!list.length) return;
    S.soft = [];
    list.forEach(function (m) { S.ws.send(JSON.stringify(m)); });
  }
  /** Send a move or a scroll step at the next screen refresh, and only once the line has taken what was sent before:
   *  on a slow upload they add up here instead of queueing in front of the next click. */
  function soft(m) {
    mergeSoft(S.soft, m);
    if (!S.softRaf) S.softRaf = requestAnimationFrame(softTick);
  }
  function softTick() {
    if (!S) return;
    S.softRaf = 0;
    if (!S.ws || S.ws.readyState !== 1) { S.soft = []; return; }
    if (S.ws.bufferedAmount > 1024) { S.softRaf = requestAnimationFrame(softTick); return; }
    flushSoft();
  }
  function sendResize() {
    if (!S || !S.frame) return;
    var w = S.frame.clientWidth, h = S.frame.clientHeight;
    if (w < 50 || h < 50) return;
    send({ type: "resize", w: w, h: h, dpr: window.devicePixelRatio || 1, mode: S.mode, phone: S.phone, theme: theme() });
  }

  function onMessage(m) {
    switch (m.type) {
      case "ping": send({ type: "pong", id: m.id }); break;
      case "restarting":
        S.state = "connecting"; S.restarting = true; S.gotFrame = S.everFrame = false; S.dialog = null;
        S.exts.gone();
        drawAll();
        break;
      case "popup": S.exts.opened(m); break;
      case "popup_closed": S.exts.gone(m.id); break;
      case "hello":
        S.state = "live"; S.restarting = false; S.err = null; S.off = ""; S.homeGo = {}; S.homeFocus = false;
        S.tabs = m.tabs || []; S.active = m.active || ""; S.maxTabs = m.max_tabs || 6; S.idleMin = m.idle_min || 10;
        // A new connection while New tab was on its way: if the new tab came, what was typed (and a Go) is its own.
        var at = S.tabs.filter(function (t) { return t.id === S.active; })[0];
        if (S.homeNew && at && at.own && !S.homeKnown[S.active]) { S.homeNew = 0; newTabHere(S.active); } else dropNewTab();
        pruneHome();
        S.exts.load();
        drawAll();          // first: the tab strip appears and the frame takes its final size
        sendResize();
        if (document.visibilityState === "hidden") send({ type: "pause" });
        handOver();
        break;
      case "tabs":
        S.tabs = m.list || []; S.active = m.active || S.active;
        pruneHome();
        drawTabs(); syncToolbar(); if (S.pop === "tabs") drawPop();
        break;
      case "nav":
        var switched = m.tab !== S.active, sent = S.homeGo[m.tab];
        if (switched) { S.active = m.tab; S.gotFrame = false; }
        S.nav = m;
        if (isNewTab(S.homeNew, S.homeKnown, m)) {
          S.homeKnown[m.tab] = 1; S.homeLast = m.tab;
          if (!--S.homeNew) newTabHere(m.tab);
        }
        if (sent) {
          var answer = homeAnswer(sent.saw, m, switched);
          if (answer === "page") {
            delete S.homeGo[m.tab]; delete S.homeText[m.tab];
            if (S.homeTab === m.tab) S.homeIn.value = "";
          } else if (answer === "loading") sent.saw = true;
          else if (answer === "back") delete S.homeGo[m.tab];
        }
        syncToolbar(); drawFx(); drawTabs();
        break;
      case "login":
        if (m.tab === S.active) { S.login = m; syncToolbar(); }
        break;
      case "dialog":
        S.dialog = m; S.dialogFocused = false; drawFx();
        break;
      case "dialog_closed":
        if (S.dialog && S.dialog.tab === m.tab) { S.dialog = null; drawFx(); }
        break;
      case "download": onDownload(m); break;
      case "focus_editable":
        S.editable = !!m.editable;
        if (S.phone && !S.editable && !S.typeTo && document.activeElement === S.sink) S.sink.blur();
        syncToolbar();
        break;
      case "copy": onCopy(m.text || ""); break;
      case "notice": toast(m.message || "", { warn: true }); break;
      case "error":
        if (S.state !== "live" || m.code === "missing" || m.code === "disabled") {
          S.state = "error"; S.restarting = false; S.err = m; drawAll();
        } else {
          // An address refused before it began to load: its start page comes back with the text. Once it loads, an
          // error is about something else (a download), and the load bar stays.
          var pend = S.homeGo[S.active];
          if (pend && !pend.saw) { delete S.homeGo[S.active]; drawFx(); }
          // A New tab the server refused: once none is left on its way, the text goes to the newest tab that did
          // come, if it is the one on screen, or else the shown tab's own text comes back.
          if (S.homeNew && /^(tab_limit|low_memory|cdp|not_running)$/.test(m.code) && !--S.homeNew) {
            if (S.homeLast && S.homeLast === S.active) newTabHere(S.homeLast); else dropNewTab();
            drawFx();
          }
          toast(m.message || m.code, { warn: true });
        }
        break;
      case "taken_over":
        S.state = "taken"; drawAll();
        break;
      case "closed":
        if (m.reason === "server") { S.state = "reconnecting"; drawAll(); break; }
        S.state = "off"; S.off = m.reason || "manual"; S.tabs = []; S.active = ""; S.nav = {}; S.dialog = null;
        S.login = { site: "", login: null }; S.gotFrame = false;
        S.exts.gone();
        drawAll();
        break;
    }
  }

  // The Cookies page's "Sign in again in the Browser" (login-vault.js) leaves its request here before switching page.
  function handOver() {
    var raw = "";
    try { raw = sessionStorage.getItem(OPEN_KEY) || ""; sessionStorage.removeItem(OPEN_KEY); } catch (e) {}
    if (!raw) return;
    try {
      var o = JSON.parse(raw);
      if (o && typeof o === "object") send({ type: "open", url: String(o.url || ""), login_id: String(o.login_id || ""), fresh: !!o.fresh });
    } catch (e) {}
  }

  function onDownload(m) {
    if (m.state === "done") {
      S.dlNew = S.pop !== "dl";
      syncToolbar();
      toast(tw("brw.dl_done", { name: m.name }), { action: tw("brw.open"), run: function () { openFile(m.path); } });
      if (S.pop === "dl") loadDownloads();
    } else if (m.state === "too_big") toast(tw("brw.dl_too_big", { mb: m.limit_mb }), { warn: true });
    else if (m.state === "cancelled") toast(tw("brw.dl_cancelled", { name: m.name }), { warn: true });
  }
  function openFile(path) { if (path && window.JavisOpenFiles) window.JavisOpenFiles(path); }

  function onCopy(text) {
    if (!text) { toast(tw("brw.copy_empty"), { warn: true }); return; }
    var fallback = function () { S && openPop("copy", { text: text }); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { toast(tw("brw.copied")); }, fallback);
    } else fallback();
  }

  // ---------------- picture ----------------
  var _decoding = false, _nextFrame = null;
  function onFrame(buf) {
    var f = parseFrame(buf);
    if (!f) return;
    if (f.head.popup) { S.exts.frame(f); return; }
    if (_decoding) {
      if (_nextFrame && S) send({ type: "ack", seq: _nextFrame.head.seq });
      _nextFrame = f;
      return;
    }
    drawFrame(f);
  }
  function drawFrame(f) {
    _decoding = true;
    var done = function () {
      _decoding = false;
      if (S) send({ type: "ack", seq: f.head.seq });
      if (_nextFrame) { var n = _nextFrame; _nextFrame = null; drawFrame(n); }
    };
    if (!window.createImageBitmap) { done(); return; }
    createImageBitmap(new Blob([f.jpeg], { type: "image/jpeg" })).then(function (bmp) {
      if (!S) { bmp.close && bmp.close(); return done(); }
      var c = S.canvas;
      if (c.width !== bmp.width || c.height !== bmp.height) { c.width = bmp.width; c.height = bmp.height; }
      S.ctx.drawImage(bmp, 0, 0);
      bmp.close && bmp.close();
      var pw = +f.head.w || S.pageW, ph = +f.head.h || S.pageH;
      var first = !S.gotFrame;
      if (pw !== S.pageW || ph !== S.pageH || first) { S.pageW = pw; S.pageH = ph; S.gotFrame = S.everFrame = true; layout(); }
      if (first) drawFx();
      done();
    }, done);
  }

  function base() { return fitRect(S.frame.clientWidth, S.frame.clientHeight, S.pageW || 1, S.pageH || 1); }
  function layout() {
    if (!S || !S.pageW) return;
    var b = base(), fw = S.frame.clientWidth, fh = S.frame.clientHeight;
    if (S.z <= 1.001) { S.z = 1; S.left = b.x; S.top = b.y; }
    var v = clampView(fw, fh, b, S.z, S.left, S.top);
    S.left = v.left; S.top = v.top;
    var cs = S.canvas.style;
    cs.width = v.w + "px"; cs.height = v.h + "px"; cs.left = v.left + "px"; cs.top = v.top + "px";
  }
  function pagePoint(cx, cy) {
    return toPage(cx, cy, S.canvas.getBoundingClientRect(), S.pageW, S.pageH);
  }
  function scaleNow() { var r = S.canvas.getBoundingClientRect(); return S.pageW ? r.width / S.pageW : 1; }

  // ---------------- mouse ----------------
  var BTN = ["left", "middle", "right"];
  function bindFrame() {
    var c = S.canvas, fr = S.frame;
    on(c, "mousedown", function (e) {
      if (!live()) return;
      e.preventDefault();
      focusSink();
      var p = pagePoint(e.clientX, e.clientY);
      S.mouseDown = !!p;
      if (!p) return;
      S.lastPoint = p;
      send({ type: "mouse", kind: "down", x: p.x, y: p.y, button: BTN[e.button] || "left", clicks: e.detail || 1, mods: modsOf(e) });
    });
    on(window, "mouseup", function (e) {
      if (!live() || !S.mouseDown) return;
      S.mouseDown = false;
      var p = pagePoint(e.clientX, e.clientY) || S.lastPoint;
      if (p) send({ type: "mouse", kind: "up", x: p.x, y: p.y, button: BTN[e.button] || "left", clicks: e.detail || 1, mods: modsOf(e) });
    });
    on(c, "mousemove", function (e) {
      if (!live()) return;
      var p = pagePoint(e.clientX, e.clientY);
      if (!p) return;
      S.lastPoint = p;
      soft({ type: "mouse", kind: "move", x: p.x, y: p.y, pressed: e.buttons > 0, button: e.buttons & 2 ? "right" : "left", mods: modsOf(e) });
    });
    on(c, "contextmenu", function (e) { e.preventDefault(); });
    on(c, "dragstart", function (e) { e.preventDefault(); });
    on(fr, "wheel", function (e) {
      if (!live() || !S.pageW || e.target.closest(".bw-home")) return;
      e.preventDefault();
      var p = pagePoint(e.clientX, e.clientY);
      if (!p) return;
      var k = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? S.pageH : 1, s = scaleNow() || 1;
      soft({ type: "wheel", x: p.x, y: p.y, dx: e.deltaX * k / s, dy: e.deltaY * k / s, mods: modsOf(e) });
    }, { passive: false });
    bindTouch(fr);
    bindSink();
    if (window.ResizeObserver) {
      var t = 0;
      var ro = new ResizeObserver(function () {
        layout();
        S.exts.place();
        clearTimeout(t);
        t = setTimeout(sendResize, 200);
      });
      ro.observe(fr);
      S.cleanup.push(function () { ro.disconnect(); clearTimeout(t); });
    }
  }

  // ---------------- touch (phones and tablets) ----------------
  // Phone mode: one finger goes to the page as touch (it scrolls and taps by itself). Computer mode on a phone: a tap is
  // a click, a drag scrolls (mouse wheel), since a desktop page has no touch handling. Two fingers always zoom the
  // picture here, locally, and while zoomed one finger moves the picture first.
  function bindTouch(fr) {
    var T = null;
    var pts = function (e) { return Array.prototype.map.call(e.touches, function (t) { return { x: t.clientX, y: t.clientY }; }); };
    var mid = function (a, b) { return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; };
    var dist = function (a, b) { return Math.hypot(a.x - b.x, a.y - b.y) || 1; };
    var fr0 = function () { return fr.getBoundingClientRect(); };
    var remote = function (kind, list) {
      var ps = [];
      list.forEach(function (q) { var p = pagePoint(q.x, q.y); if (p) ps.push(p); });
      if (kind !== "end" && !ps.length) return;
      (kind === "move" ? soft : send)({ type: "touch", kind: kind, points: ps, mods: 0 });
    };
    on(fr, "touchstart", function (e) {
      if (!live() || e.target.closest(".bw-empty, .bw-veil, .bw-pagedlg, .bw-toast, .bw-zoom, .bw-offer, .bw-scrim, .bw-home")) return;
      e.preventDefault();
      var p = pts(e);
      if (p.length >= 2) {
        if (T && T.remote) remote("end", []);
        var r = fr0(), m = mid(p[0], p[1]);
        var cv = S.canvas.getBoundingClientRect();
        T = { pinch: true, d0: dist(p[0], p[1]), z0: S.z, u: (m.x - cv.left) / cv.width, v: (m.y - cv.top) / cv.height, r: r };
        S.hintShown = true;
        return;
      }
      T = { x0: p[0].x, y0: p[0].y, x: p[0].x, y: p[0].y, t0: Date.now(), moved: false, remote: false };
      if (S.mode === "mobile" && S.z <= 1.001) { T.remote = true; remote("start", p); }
    }, { passive: false });
    on(fr, "touchmove", function (e) {
      if (!T || !live()) return;
      e.preventDefault();
      var p = pts(e);
      if (T.pinch) {
        if (p.length < 2) return;
        var b = base(), m = mid(p[0], p[1]);
        S.z = Math.max(1, Math.min(ZMAX, T.z0 * dist(p[0], p[1]) / T.d0));
        S.left = (m.x - T.r.left) - T.u * b.w * S.z;
        S.top = (m.y - T.r.top) - T.v * b.h * S.z;
        layout();
        return;
      }
      var dx = p[0].x - T.x, dy = p[0].y - T.y;
      T.x = p[0].x; T.y = p[0].y;
      if (Math.abs(T.x - T.x0) > 8 || Math.abs(T.y - T.y0) > 8) T.moved = true;
      if (T.remote) { remote("move", p); return; }
      if (!T.moved) return;
      if (S.z > 1.001) {
        var oldL = S.left, oldT = S.top;
        S.left += dx; S.top += dy; layout();
        dx -= S.left - oldL; dy -= S.top - oldT;      // what the picture could not take scrolls the page
      }
      if ((dx || dy) && S.mode === "desktop") {
        var q = pagePoint(T.x, T.y), s = scaleNow() || 1;
        if (q) soft({ type: "wheel", x: q.x, y: q.y, dx: -dx / s, dy: -dy / s, mods: 0 });
      }
    }, { passive: false });
    var end = function (e) {
      if (!T) return;
      e.preventDefault();
      if (T.pinch) {
        if (e.touches.length === 0) { T = null; if (S.z <= 1.05) { S.z = 1; layout(); } drawFx(); }
        return;
      }
      if (T.remote) { remote("end", []); T = null; return; }
      if (!T.moved && Date.now() - T.t0 < 600) {
        var p = pagePoint(T.x, T.y);
        if (p) {
          if (S.mode === "mobile") {
            send({ type: "touch", kind: "start", points: [p], mods: 0 });
            send({ type: "touch", kind: "end", points: [], mods: 0 });
          } else {
            send({ type: "mouse", kind: "down", x: p.x, y: p.y, button: "left", clicks: 1, mods: 0 });
            send({ type: "mouse", kind: "up", x: p.x, y: p.y, button: "left", clicks: 1, mods: 0 });
          }
        }
      }
      T = null;
    };
    on(fr, "touchend", end, { passive: false });
    on(fr, "touchcancel", end, { passive: false });
  }

  // ---------------- typing ----------------
  function focusSink() {
    if (!S || !S.sink) return;
    if (document.activeElement !== S.sink) {
      try { S.sink.focus({ preventScroll: true }); } catch (e) { S.sink.focus(); }
    }
  }
  function resetSink() {
    if (!S || S.composing) return;
    S.sink.value = SENT; S.buf = SENT;
    try { S.sink.setSelectionRange(1, 1); } catch (e) {}
  }
  /** Keys and text: to the page, or to the extension popup that is open over it. */
  function sendTyped(m) {
    if (S.typeTo) m.to = S.typeTo;
    send(m);
  }
  function sendKey(k) {
    sendTyped({ type: "key", kind: "down", key: k.key, code: k.code, key_code: k.key_code, mods: k.mods, commands: k.commands });
    sendTyped({ type: "key", kind: "up", key: k.key, code: k.code, key_code: k.key_code, mods: k.mods });
  }
  function flushInput() {
    var v = S.sink.value, d = diffInput(S.buf, v);
    S.buf = v;
    if (d.back) sendTyped({ type: "backspace", count: d.back });
    if (d.text) {
      // A line break typed on a phone keyboard comes as text: it is the Enter key on the page.
      d.text.split("\n").forEach(function (part, i) {
        if (i > 0) sendKey({ key: "Enter", code: "Enter", key_code: 13, mods: 0, commands: [] });
        if (part) sendTyped({ type: "text", text: part });
      });
    }
    if (!S.composing && (v.indexOf(SENT) !== 0 || v.length > 200 || v.indexOf("\n") >= 0)) resetSink();
  }
  function bindSink() {
    var sk = S.sink;
    on(sk, "keydown", function (e) {
      if (!live()) return;
      if (e.isComposing || e.keyCode === 229) return;
      var k = keyFor(e);
      if (!k) return;
      var low = (e.key || "").toLowerCase(), cmd = (e.ctrlKey || e.metaKey) && !e.altKey;
      if (cmd && low === "v") return;                 // the paste event below sends the text
      e.preventDefault();
      if (e.key === "Escape" && S.exts.popupOpen()) { S.exts.closePopup(); return; }
      if (cmd && low === "c") { send({ type: "copy_request" }); return; }
      if (cmd && low === "x") send({ type: "copy_request" });
      sendKey(k);
      resetSink();
    });
    on(sk, "input", function () { if (live()) flushInput(); });
    on(sk, "compositionstart", function () { S.composing = true; });
    on(sk, "compositionend", function () { S.composing = false; if (live()) flushInput(); });
    on(sk, "paste", function (e) {
      e.preventDefault();
      var text = (e.clipboardData && e.clipboardData.getData("text/plain")) || "";
      if (text && live()) sendTyped({ type: "text", text: text.slice(0, 20000) });
    });
    on(sk, "focus", function () { syncToolbar(); });
    on(sk, "blur", function () { resetSink(); syncToolbar(); });
  }

  // ---------------- clicks on the chrome ----------------
  function bindChrome() {
    on(S.root, "click", onClick);
    on(S.root, "auxclick", function (e) {
      var tb = e.button === 1 && e.target.closest(".bw-tab[data-tab]");
      if (tb && live()) { e.preventDefault(); send({ type: "tab_close", tab: tb.dataset.tab }); }
    });
    bindAddr();
    on(S.homeIn, "input", function () { if (S.homeTab && S.homeTab !== NEXT) S.homeText[S.homeTab] = S.homeIn.value; });
    on(S.home, "submit", function (e) { e.preventDefault(); submitHome(); });
    on(S.over, "input", function (e) {
      if (e.target.matches("[data-name]") && S.popData) S.popData.name = e.target.value;
    });
    on(S.over, "keydown", function (e) {
      if (e.key === "Enter" && e.target.matches("[data-name]")) { e.preventDefault(); doSave(); }
    });
    on(S.fx, "keydown", function (e) {
      if (e.key === "Enter" && e.target.closest(".bw-pagedlg")) { e.preventDefault(); answerDialog(true); }
      if (e.key === "Escape" && e.target.closest(".bw-pagedlg")) { e.preventDefault(); answerDialog(false); }
    });
    on(document, "keydown", function (e) { if (e.key === "Escape" && S && S.pop && !e.target.closest(".bw-pagedlg")) closePop(); });
    on(document, "visibilitychange", function () {
      if (!S) return;
      var shown = document.visibilityState !== "hidden";
      if (live()) send({ type: shown ? "resume" : "pause" });
      else if (shown && S.state === "off" && S.off === "idle") { S.state = "connecting"; drawAll(); send({ type: "start" }); }
    });
    on(window, "javis-theme-change", function () { sendResize(); });
    var mq = window.matchMedia(PHONE_MQ);
    var onMq = function () {
      if (!S) return;
      S.phone = mq.matches;
      S.pop = ""; S.popData = null;
      buildToolbar();
      bindAddr();
      drawAll();
    };
    if (mq.addEventListener) { mq.addEventListener("change", onMq); S.cleanup.push(function () { mq.removeEventListener("change", onMq); }); }
  }
  // The address box. The toolbar is rebuilt when the window crosses the phone width, and the new box is bound again
  // (the old one goes with its handlers).
  function bindAddr() {
    var a = S.addr;
    a.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.isComposing) {
        e.preventDefault();
        var v = a.value.trim();
        if (!v || !S || !go(v)) return;
        a.blur();
        if (!S.phone) focusSink();
      } else if (e.key === "Escape") a.blur();
    });
    // Select the whole address on focus, at once: a deferred select would swallow a key typed straight after the click.
    // The mouseup that ends that click would clear the selection again, so that one mouseup is cancelled.
    var fresh = false;
    a.addEventListener("focus", function () {
      var u = S && S.nav && S.nav.url;
      a.value = u && u !== "about:blank" ? u : "";
      try { a.select(); } catch (e) {}
      fresh = true;
    });
    a.addEventListener("mouseup", function (e) { if (fresh) { fresh = false; e.preventDefault(); } });
    a.addEventListener("keydown", function () { fresh = false; }, true);
    a.addEventListener("blur", function () { if (S) a.value = displayUrl(S.nav.url); });
  }

  function answerDialog(accept) {
    var d = S && S.dialog;
    if (!d) return;
    var inp = S.fx.querySelector(".bw-pagedlg input");
    send({ type: "dialog_answer", id: d.id, accept: !!accept, text: inp ? inp.value : "" });
    S.dialog = null; drawFx();
  }

  function setMode(m) {
    if (!S || (m !== "desktop" && m !== "mobile")) return;
    S.mode = m;
    try { localStorage.setItem(MODE_KEY, m); } catch (e) {}
    S.z = 1; S.gotFrame = false;
    sendResize();
    drawAll();
  }

  function onClick(e) {
    if (!S) return;
    var t = e.target;
    if (S.marks.click(t, e) || S.exts.click(t)) return;
    var tabClose = t.closest("[data-close]");
    if (tabClose) { e.stopPropagation(); send({ type: "tab_close", tab: tabClose.dataset.close }); return; }
    var tab = t.closest("[data-tab]");
    if (tab) { send({ type: "tab_switch", tab: tab.dataset.tab }); if (S.pop === "tabs") closePop(); return; }
    var dlg = t.closest("[data-dlg]");
    if (dlg) { answerDialog(dlg.dataset.dlg === "1"); return; }
    var mode = t.closest("[data-mode]");
    if (mode) { setMode(mode.dataset.mode); closePop(); return; }
    var pl = t.closest("[data-pick-login]");
    if (pl && S.popData) {
      S.popData.sel = pl.dataset.pickLogin;
      if (!S.popData.sel) S.popData.focusName = true;
      drawPop(); return;
    }
    var site = t.closest("[data-site]");
    if (site && S.popData && S.popData.picked) { var k = site.dataset.site; S.popData.picked[k] = !S.popData.picked[k]; drawPop(); return; }
    var op = t.closest("[data-open]");
    if (op) { openFile(op.dataset.open); return; }
    var del = t.closest("[data-del]");
    if (del) { S.popData = { confirm: del.dataset.del }; drawPop(); return; }
    var dd = t.closest("[data-dodel]");
    if (dd) { deleteFile(dd.dataset.dodel); return; }
    var days = t.closest("[data-days]");
    if (days && S.popData) { S.popData.days = +days.dataset.days; S.popData.show = false; planClean(); return; }
    var a = t.closest("[data-act]");
    if (!a || a.disabled) return;
    switch (a.dataset.act) {
      case "back": send({ type: "back" }); break;
      case "forward": send({ type: "forward" }); closeIfPhone(); break;
      case "reload": send({ type: a.dataset.stop ? "stop" : "reload" }); closeIfPhone(); break;
      case "newtab":
        if (S.pop === "tabs") closePop();
        if (!send({ type: "tab_new" })) break;
        askNewTab();      // the new tab is blank: its start page takes the keyboard, and what is typed meanwhile
        break;
      case "tabs": openPop("tabs"); break;
      case "menu": openPop("menu"); break;
      case "dl": openPop("dl"); break;
      case "marks": openPop("marks"); break;
      case "ext": openPop("ext"); break;
      case "save": if (live() && S.login.site) openPop("save"); break;
      case "closepop": closePop(); break;
      case "fold": S.popData.fold = !S.popData.fold; drawPop(); break;
      case "dosave": doSave(); break;
      case "clean": openClean(); break;
      case "backdl": S.pop = "dl"; S.popData = {}; drawPop(); syncToolbar(); break;
      case "showfiles": S.popData.show = !S.popData.show; drawPop(); break;
      case "doclean": doClean(); break;
      case "nodel": S.popData = {}; drawPop(); break;
      case "autoclean": setAutoClean(); break;
      case "copy": send({ type: "copy_request" }); closePop(); break;
      case "cookies": closePop(); if (window.JavisNav) window.JavisNav.go("logins"); break;
      case "poweroff":
        closePop();
        fetch("/browser/close", { method: "POST" }).catch(function () {});
        break;
      case "kbd":
        // On the start page the keys belong to its address box: the blank page under it has nothing to type into.
        if (!S.home.hidden) { focusHome(); break; }
        if (document.activeElement === S.sink) S.sink.blur(); else focusSink();
        syncToolbar();
        break;
      case "unzoom": S.z = 1; layout(); drawFx(); break;
      case "start": S.state = "connecting"; drawAll(); if (!send({ type: "start" })) connect(); break;
      case "retry": S.state = "connecting"; S.err = null; drawAll(); if (S.ws) { try { S.ws.close(); } catch (er) {} } S.gen++; connect(); break;
      case "takeback": S.state = "connecting"; drawAll(); S.gen++; connect(); break;
      case "tools": if (window.JavisNav) window.JavisNav.go("plugins"); break;
    }
  }
  function closeIfPhone() { if (S.phone && S.pop) closePop(); }

  window.JavisBrowser = { render: render, leave: leave };
})();
