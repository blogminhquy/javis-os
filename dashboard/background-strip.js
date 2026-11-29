/* background-strip.js - the "running in the background" pill.
 *
 * Why (owner, 2026-08-06): background work left no trace in the chat, so there was no telling whether it ran at all.
 * The pill answers one question, "is something running for me right now": green dot while work really runs, amber
 * when work was handed over but sits in the queue because self-driving is off (the case people misread as running),
 * nothing at all otherwise. Reminders waiting for their time never show (2026-08-07: "nine reminders is noise").
 * One line, details in a pop-up on a press (2026-10-15). Since 2026-11-29 it lives in the header status line across
 * the whole width, the pop-up drops down under it (status-line.js shares the line).
 */
(function () {
  "use strict";

  // Words from the dictionary: window.t in a browser; under node (tests) `window` is undeclared, so ask with typeof
  // and read vi.json directly.
  function tw(khoa, bien) {
    if (typeof window !== "undefined" && window.t) return window.t(khoa, bien);
    try {
      var s = require("./i18n/vi.json")[khoa] || khoa;
      return String(s).replace(/\{(\w+)\}/g, function (m, ten) {
        return (bien && bien[ten] != null) ? String(bien[ten]) : m;
      });
    } catch (e) { return khoa; }
  }

  var POLL_LIVE_MS = 6000;    // dải đang hiện việc: theo sát, trạng thái đổi từng nhịp
  var POLL_QUIET_MS = 20000;  // không có gì để hiện: vẫn hỏi nhưng thưa, đỡ quấy máy chủ
  var POLL_HIDDEN_MS = 60000; // tab ẩn: quay lại là hỏi ngay một nhát nên để rất thưa
  var MAX_CHIP = 4;           // dải là chỗ liếc mắt; muốn xem hết thì có nút sang trang Việc
  var timer = null, inflight = false, lastKey = "", dangHien = false, dangChay = false;

  // Dictionary keys, looked up at draw time (the file also loads under node).
  var NHAN = {
    running: "bgs.status.running", review: "bgs.status.review", blocked: "bgs.status.blocked",
    ready: "bgs.status.ready", todo: "bgs.status.todo", triage: "bgs.status.triage",
    enabled: "bgs.status.enabled", pending: "bgs.status.pending"
  };
  var LOAI = { task: "bgs.kind.task", loop: "bgs.kind.loop", reminder: "bgs.kind.reminder",
               job: "bgs.kind.job" };
  function nhan(x) { return NHAN[x] ? tw(NHAN[x]) : x; }
  function loai(x) { return LOAI[x] ? tw(LOAI[x]) : x; }

  /* Phần QUYẾT ĐỊNH tách thành hàm thuần: không đụng DOM nên test bằng node được, và mọi luật
     "hiện hay không, hiện cái gì" nằm gọn một chỗ thay vì rải trong lúc dựng HTML. */
  function quyetDinh(d) {
    var data = d || {};
    var items = data.items || [];
    // Máy chủ đời trước không gửi `level` - suy lại từ hai con số đếm, đừng ẩn nhầm dải.
    var muc = data.level || (data.running_count ? "run"
      : (data.stalled_count ? "stall" : "idle"));
    if (!items.length || (muc !== "run" && muc !== "stall")) {
      return { hien: false, muc: "idle", dau: "", chips: [], them: 0, warn: "" };
    }

    var chips = items.filter(function (x) {
      return muc === "run" ? x.status === "running" : !!x.stalled;
    });
    if (!chips.length) chips = items;   // máy chủ cũ không đánh dấu `stalled`
    var them = Math.max(0, chips.length - MAX_CHIP);
    chips = chips.slice(0, MAX_CHIP);

    var dau;
    if (muc === "run") dau = tw("bgs.dau_run", { count: data.running_count || chips.length });
    else dau = tw("bgs.dau_stall", { count: data.stalled_count || chips.length });
    var cua_toi = 0;
    for (var i = 0; i < chips.length; i++) if (chips[i].mine) cua_toi++;
    if (cua_toi) dau += " · " + tw("bgs.cua_hoi_thoai", { count: cua_toi });

    var warn = "";
    if (muc === "stall") {
      warn = tw("bgs.warn_xep_hang", { muc: data.orchestration || "off" });
    }
    // Việc lên viên thuốc: việc của chính hội thoại này trước, vì người dùng vừa giao nó ở đây.
    var chinh = chips[0];
    for (var j = 0; j < chips.length; j++) if (chips[j].mine) { chinh = chips[j]; break; }
    var tong = muc === "run" ? (data.running_count || chips.length) : (data.stalled_count || chips.length);
    return { hien: true, muc: muc, dau: dau, chips: chips, them: them, warn: warn,
             chinh: chinh, con: Math.max(0, tong - 1) };
  }

  /* "đã chạy bao lâu" cho một việc đang chạy. `at` là giây (máy chủ), `bayGio` là mili-giây. */
  function tuoi(at, bayGio) {
    var giay = Math.max(0, Math.floor(((bayGio || Date.now()) / 1000) - (Number(at) || 0)));
    if (!at || giay < 60) return tw("bgs.age_now");
    var phut = Math.floor(giay / 60);
    if (phut < 60) return tw("bgs.age_min", { n: phut });
    return tw("bgs.age_hour", { h: Math.floor(phut / 60), m: phut % 60 });
  }

  /* The short age the top status line shows (2026-11-29): "12 min", "1 h 7 min", "just started". */
  function shortAge(at, nowMs) {
    var sec = Math.max(0, Math.floor(((nowMs || Date.now()) / 1000) - (Number(at) || 0)));
    if (!at || sec < 60) return tw("bgs.age_short_now");
    var min = Math.floor(sec / 60);
    if (min < 60) return tw("bgs.age_short_min", { n: min });
    return tw("bgs.age_short_hour", { h: Math.floor(min / 60), m: min % 60 });
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { quyetDinh: quyetDinh, tuoi: tuoi, shortAge: shortAge };
  if (typeof document === "undefined") return;   // chạy bằng node (test): chỉ lấy hàm thuần

  function el() { return document.getElementById("bgStrip"); }

  function sid() {
    try { return (window.JavisSessions && window.JavisSessions.current()) || ""; }
    catch (e) { return ""; }
  }

  function brain() {
    try { return (window.JavisSessions && window.JavisSessions.brain()) || "brain"; }
    catch (e) { return "brain"; }
  }

  function esc(t) {
    return String(t == null ? "" : t).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  var moPop = false;          // khung chi tiết đang mở: giữ nguyên qua các nhịp hỏi máy chủ

  function hide() {
    var e = el();
    if (e) { e.hidden = true; e.innerHTML = ""; }
    lastKey = "";
    dangHien = false;
    moPop = false;
  }

  function datPop(mo) {
    var e = el();
    if (!e) return;
    moPop = !!mo;
    var pop = e.querySelector(".bg-pop"), pill = e.querySelector(".bg-pill");
    if (pop) pop.hidden = !moPop;
    if (pill) pill.setAttribute("aria-expanded", moPop ? "true" : "false");
    if (moPop) capNhatTuoi();
  }

  function capNhatTuoi() {
    var e = el();
    if (!e) return;
    var ds = e.querySelectorAll(".bg-age[data-at]");
    for (var i = 0; i < ds.length; i++) ds[i].textContent = shortAge(ds[i].getAttribute("data-at"));
  }

  document.addEventListener("click", function (ev) {
    var e = el();
    if (moPop && e && !e.contains(ev.target)) datPop(false);
  });
  document.addEventListener("keydown", function (ev) {
    if (moPop && ev.key === "Escape") {
      datPop(false);
      var pill = el() && el().querySelector(".bg-pill");
      if (pill) pill.focus();
    }
  });

  // The warning triangle a stalled job shows in place of the green dot (owner, 2026-11-29: no "not running" tag, the
  // icon says it).
  var WARN_SVG = '<svg class="bg-warn-ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5 2.5 20h19L12 3.5Z"/>' +
    '<path d="M12 10v4.5M12 17.2v.3"/></svg>';

  function goTasks() {
    datPop(false);
    try { window.Alpine.store("nav").go("kanban"); } catch (err) { location.hash = "#p=kanban"; }
  }

  // "Turn on self-driving" in the stalled pop-up: the same switch the Tasks page has, one press here.
  function turnOn(btn) {
    btn.disabled = true;
    var fd = new FormData();
    fd.append("brain", brain());
    fd.append("mode", "auto");
    fetch("/kanban/orchestration", { method: "POST", body: fd, credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d || !d.ok) { btn.disabled = false; return; }
        lastKey = "";
        refresh();
      })
      .catch(function () { btn.disabled = false; });
  }

  var lastData = null;   // the last answer drawn, to draw it again when the dictionary arrives
  /* 2026-11-29 (owner): the pill lives in the top status line, across its whole width, not above the composer. One
     line: dot (or a warning triangle), the main job, how long it has run on the right, "+N", a caret. The pop-up drops
     down under it, one line per job. `.bg-pill-short` is what shows when an appointment countdown takes the line
     (status-line.js) and the pill shrinks to a chip on the right. */
  function render(d) {
    var e = el();
    if (!e) return;
    lastData = d;
    try { if (window.JavisOrb) window.JavisOrb.setBackground((d && d.running_count) || 0); } catch (err) {}
    try { if (window.JavisOrb && window.JavisOrb.setVoiceJobs) window.JavisOrb.setVoiceJobs((d && d.voice_count) || 0); } catch (err) {}
    var q = quyetDinh(d);
    if (!q.hien) { hide(); return; }

    var key = JSON.stringify([q.muc, q.dau, q.them, q.chips.map(function (x) {
      return [x.kind, x.id, x.status, x.mine, x.title].join("|");
    })]);
    dangHien = true;
    if (key === lastKey) { capNhatTuoi(); return; }
    lastKey = key;

    var stall = q.muc === "stall";
    var mark = stall ? WARN_SVG : '<span class="bg-dot" aria-hidden="true"></span>';
    var c = q.chinh || {};
    var chu = c.title || q.dau;
    var tong = stall ? q.chips.length + q.them : q.con + 1;
    var hang = q.chips.map(function (x) {
      var on = x.status === "running";
      var right = on ? '<span class="bg-age" data-at="' + esc(x.at || 0) + '">' + esc(shortAge(x.at)) + "</span>"
        : '<span class="bg-row-st">' + esc(nhan(x.status)) + "</span>";
      return '<li class="bg-row' + (x.mine ? " mine" : "") + (on ? " on" : "") + '" title="' +
        esc(loai(x.kind) + " · " + nhan(x.status) + ": " + x.title) + '">' +
        (stall ? WARN_SVG : '<span class="bg-dot" aria-hidden="true"></span>') +
        '<span class="bg-row-title">' + esc(x.title) + "</span>" +
        (x.mine ? '<span class="bg-row-mine">' + esc(tw("bgs.chip_mine_short")) + "</span>" : "") + right + "</li>";
    }).join("");
    if (q.them) hang += '<li class="bg-row bg-row-more">' + esc(tw("bgs.chip_more", { so: q.them })) + "</li>";

    e.hidden = false;
    e.className = "bg-strip bg-" + q.muc;
    e.innerHTML =
      '<button type="button" class="bg-pill" aria-haspopup="dialog" aria-controls="bgPop" aria-expanded="false"' +
      ' title="' + esc(q.dau + " · " + tw("bgs.pill_hint")) + '">' + mark +
      '<span class="bg-pill-txt">' + esc(chu) + "</span>" +
      '<span class="bg-pill-short">' + esc(tw(stall ? "bgs.short_stall" : "bgs.short_run", { count: tong })) + "</span>" +
      '<span class="bg-pill-n">' + tong + "</span>" +
      (stall ? '<span class="bg-pill-meta">' + esc(tw("bgs.meta_stall")) + "</span>"
        : (c.at ? '<span class="bg-pill-meta bg-age" data-at="' + esc(c.at) + '">' + esc(shortAge(c.at)) + "</span>" : "")) +
      (!stall && q.con ? '<span class="bg-pill-more">+' + q.con + "</span>" : "") +
      '<span class="bg-caret" aria-hidden="true"></span></button>' +
      '<div class="bg-pop" id="bgPop" role="dialog" aria-label="' + esc(q.dau) + '" hidden>' +
      '<div class="bg-pop-head"><b>' + esc(q.dau) + '</b><button type="button" class="bg-link">' +
      esc(tw("bgs.open_short")) + "</button></div>" +
      '<ul class="bg-list">' + hang + "</ul>" +
      (q.warn ? '<div class="bg-warn"><span>' + esc(tw("bgs.warn_short")) + '</span><button type="button" class="bg-warn-btn">' +
        esc(tw("bgs.turn_on")) + "</button></div>" : "") + "</div>";

    var pill = e.querySelector(".bg-pill");
    if (pill) pill.onclick = function (ev) { ev.stopPropagation(); datPop(!moPop); };
    var link = e.querySelector(".bg-link");
    if (link) link.onclick = goTasks;
    var on = e.querySelector(".bg-warn-btn");
    if (on) on.onclick = function (ev) { ev.stopPropagation(); turnOn(on); };
    if (moPop) datPop(true);
  }

  function refresh() {
    var e = el();
    if (!e || inflight) return null;
    var s = sid();
    inflight = true;
    var url = "/background?brain=" + encodeURIComponent(brain()) +
      "&chat_id=" + encodeURIComponent(s ? "web:" + s : "");
    return fetch(url, { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (d && d.ok) render(d); })
      .catch(function () { /* mất mạng thì giữ nguyên dải cũ, đừng nháy */ })
      .then(function () { inflight = false; });
  }

  function tick() {
    if (timer) { clearTimeout(timer); timer = null; }
    // Next poll AFTER the answer: its pace depends on `dangHien`, known only once drawn.
    var hen = function () {
      if (!dangChay) return;
      timer = setTimeout(tick, document.hidden ? POLL_HIDDEN_MS
        : (dangHien ? POLL_LIVE_MS : POLL_QUIET_MS));
    };
    var p = refresh();
    if (p && p.then) p.then(hen, hen); else hen();
  }

  function start() { if (!dangChay) { dangChay = true; tick(); } }
  function stop() {
    dangChay = false;
    if (timer) { clearTimeout(timer); timer = null; }
  }

  document.addEventListener("visibilitychange", function () {
    // Back on the tab: ask at once, a stale count reads as "not running again".
    if (!document.hidden) tick();
  });

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
  // 2026-11-12: the strip's words come from the dictionary, and its first answer can arrive before the dictionary
  // does (a slow phone, a server that has just restarted). Drawn then, it showed bare keys such as `bgs.dau_stall`
  // until its next poll; draw the same answer again as soon as the words are there, and on a language change.
  window.addEventListener("javis:i18n", function () { if (lastData) render(lastData); });

  // Đổi hội thoại thì dải cũ không còn đúng nữa: xoá ngay rồi hỏi lại, đừng để chip của phiên
  // trước nằm lại vài giây trên phiên mới.
  window.JavisBackground = {
    refresh: refresh,
    reset: function () { hide(); refresh(); },
    start: start,
    stop: stop
  };
})();
