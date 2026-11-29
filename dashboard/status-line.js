/* status-line.js - the header status line (2026-11-29).
 *
 * Owner, 29/11/2026: the empty middle of the header becomes a status line, like a phone's. Three layers share it:
 *   - background work (background-strip.js draws #bgStrip): the whole line while something runs;
 *   - a new notice (#statusNotice): slides over the whole line, text only (no tag, no Open button, so the most text
 *     fits), stays 8 seconds (6 on a phone, where it covers the menu and the bell too), stands still while the pointer
 *     is on it, then slides away and the bell's count nods;
 *   - an appointment about to start (#statusAppt): from its reminder until it starts the line counts it down
 *     ("K9 team call · 19:30 · in 12 min") and the work pill shrinks to a chip on the right.
 *
 * Which notices slide down (the owner approved these rules on the design page):
 *   1. only what rings the bell's "Mine" tab: unread, not filtered by Javis Core or by "Not needed". News (releases)
 *      lives in /notifications, not the inbox, so it never slides;
 *   2. not a result of the chat the owner is looking at: it already landed in that chat;
 *   3. three or more waiting at once become one line, "5 new: a · b · c", that opens the bell.
 * A press on a notice opens it like the bell does (its chat, or the task on the Tasks page for a reminder from "Mine");
 * the X hides it early and leaves it unread in the bell.
 */
(function () {
  "use strict";

  var HOLD_MS = 8000;
  var HOLD_PHONE_MS = 6000;
  var GATHER_MS = 600;      // notices a moment apart are gathered before deciding "one" or "a group"
  var GROUP_AT = 3;
  var NEXT_GAP_MS = 550;
  var APPT_POLL_MS = 60000;
  var APPT_TICK_MS = 15000;

  /* Pure parts, tested under node (tests/js/test_status_line.js). */

  // The inbox items that are new notices for the line. `seen` collects every id met, so each item is judged once.
  function pickNew(items, seen, viewingSid) {
    var out = [];
    (items || []).forEach(function (x) {
      if (!x || x.id == null) return;
      var id = String(x.id);
      if (seen.has(id)) return;
      seen.add(id);
      if (x.read || x.filtered || x.hidden) return;                              // rule 1
      if (viewingSid && x.session_id && String(x.session_id) === String(viewingSid)) return;   // rule 2
      out.push(x);
    });
    return out;
  }

  // What to show next from the waiting queue (it is emptied as it is shown). Rule 3: three or more become one line.
  function plan(queue) {
    if (!queue || !queue.length) return null;
    if (queue.length >= GROUP_AT) return { kind: "group", items: queue.splice(0, queue.length) };
    return { kind: "one", items: [queue.shift()] };
  }

  // Whole minutes left until an appointment starts (rounded up, so "in 1 min" until the very start).
  function minutesLeft(startTs, nowMs) {
    return Math.max(0, Math.ceil((Number(startTs) * 1000 - nowMs) / 60000));
  }

  // The appointment the line counts down: the soonest one that has not started yet.
  function nextAppt(items, nowMs) {
    var list = (items || []).filter(function (x) { return x && Number(x.start_ts) * 1000 > nowMs; });
    list.sort(function (a, b) { return a.start_ts - b.start_ts; });
    return list[0] || null;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { pickNew: pickNew, plan: plan, minutesLeft: minutesLeft, nextAppt: nextAppt, GROUP_AT: GROUP_AT };
  }
  if (typeof document === "undefined") return;

  function t(key, vars) { return window.t ? window.t(key, vars) : key; }
  function byId(id) { return document.getElementById(id); }
  function esc(v) {
    return String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }
  function phone() { return !!(window.matchMedia && window.matchMedia("(max-width: 860px)").matches); }

  // The chat the owner is looking at right now: the open session, only while the chat is on screen.
  function viewingSid() {
    if (document.hidden) return "";
    try {
      var nav = window.Alpine && window.Alpine.store("nav");
      if (nav && nav.active && nav.active !== "home" && nav.active !== "chat") return "";
    } catch (e) {}
    try { return (window.JavisSessions && window.JavisSessions.current()) || ""; } catch (e) { return ""; }
  }

  var seen = new Set(), primed = false, queue = [], gatherTimer = null;
  var showing = null, holdTimer = null, holdLeft = 0, holdStart = 0, hideTimer = null;

  function onInbox(ev) {
    var items = (ev && ev.detail && ev.detail.items) || [];
    if (!primed) {
      // The first load only learns what is already there: an old unread notice is in the bell, not news.
      items.forEach(function (x) { if (x && x.id != null) seen.add(String(x.id)); });
      primed = true;
      return;
    }
    var fresh = pickNew(items, seen, viewingSid());
    if (fresh.some(function (x) { return x.source === "mytask"; })) pollAppt();
    if (!fresh.length) return;
    // The owner has the bell open: the notice is right there in the list.
    if (window.JavisInbox && window.JavisInbox.isOpen && window.JavisInbox.isOpen()) return;
    // Oldest first, so they show in the order they came.
    fresh.sort(function (a, b) { return (a.ts || 0) - (b.ts || 0); });
    queue = queue.concat(fresh);
    clearTimeout(gatherTimer);
    gatherTimer = setTimeout(pump, GATHER_MS);
  }

  function pump() {
    if (showing || document.hidden) return;
    // Judged again at show time: the tab may have been hidden when they came (rule 2 could not apply) or the owner
    // may have read them since.
    var vs = viewingSid(), have = (window.JavisInbox && window.JavisInbox.items && window.JavisInbox.items()) || [];
    queue = queue.filter(function (x) {
      var now = have.filter(function (y) { return String(y.id) === String(x.id); })[0];
      return !(now && now.read) && !(vs && x.session_id && String(x.session_id) === String(vs));
    });
    var p = plan(queue);
    if (!p) return;
    show(p);
  }

  function noticeHtml(p) {
    var x = '<button type="button" class="stl-x" data-stl-x aria-label="' + esc(t("sl.hide")) + '" title="' +
      esc(t("sl.hide")) + '">&times;</button><span class="stl-bar" aria-hidden="true"></span>';
    if (p.kind === "group") {
      var titles = p.items.map(function (it) { return lines(it).title; }).join(" · ");
      return '<span class="stl-count">' + esc(t("sl.more", { count: p.items.length })) + '</span>' +
        '<span class="stl-txt" title="' + esc(titles) + '">' + esc(titles) + "</span>" + x;
    }
    var l = lines(p.items[0]);
    return '<span class="stl-txt" title="' + esc(l.title + (l.sub ? ". " + l.sub : "")) + '"><b>' + esc(l.title) + "</b>" +
      (l.sub ? "&nbsp;&nbsp;" + esc(l.sub) : "") + "</span>" + x;
  }
  function lines(item) {
    if (window.JavisInbox && window.JavisInbox.lines) return window.JavisInbox.lines(item);
    return { title: String((item && item.title) || ""), sub: String((item && item.summary) || "") };
  }

  function show(p) {
    var n = byId("statusNotice");
    if (!n) return;
    clearTimeout(hideTimer);
    showing = p;
    n.innerHTML = noticeHtml(p);
    n.hidden = false;
    n.tabIndex = 0;
    n.classList.remove("show", "paused");
    holdLeft = phone() ? HOLD_PHONE_MS : HOLD_MS;
    n.style.setProperty("--stl-hold", holdLeft + "ms");
    void n.offsetWidth;   // let the browser draw the closed state first, so the slide plays
    n.classList.add("show");
    hold();
  }
  function hold() { clearTimeout(holdTimer); holdStart = Date.now(); holdTimer = setTimeout(hide, holdLeft); }
  function pause() {
    if (!showing) return;
    clearTimeout(holdTimer);
    holdLeft = Math.max(500, holdLeft - (Date.now() - holdStart));
    var n = byId("statusNotice");
    if (n) n.classList.add("paused");
  }
  function resume() {
    if (!showing) return;
    var n = byId("statusNotice");
    if (n) n.classList.remove("paused");
    hold();
  }
  function hide() {
    clearTimeout(holdTimer);
    if (!showing) return;
    showing = null;
    var n = byId("statusNotice");
    if (n) {
      n.classList.remove("show", "paused");
      hideTimer = setTimeout(function () { if (!showing) { n.hidden = true; n.innerHTML = ""; } }, 420);
    }
    bumpBell();
    setTimeout(pump, NEXT_GAP_MS);
  }
  function bumpBell() {
    var b = byId("notificationBadge");
    if (!b || b.hidden) return;
    b.classList.remove("bump");
    void b.offsetWidth;
    b.classList.add("bump");
  }
  function openShowing() {
    var p = showing;
    if (!p) return;
    hide();
    var inbox = window.JavisInbox;
    if (!inbox) return;
    if (p.kind === "group") { if (inbox.open) inbox.open(); return; }
    if (inbox.openItem) inbox.openItem(p.items[0].id);
  }

  /* Appointment countdown. */
  var appts = [];
  function pollAppt() {
    fetch("/my-tasks/next", { cache: "no-store", credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) { appts = (d && d.ok && Array.isArray(d.items)) ? d.items : []; drawAppt(); })
      .catch(function () {});
  }
  var CLOCK = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>';
  function drawAppt() {
    var el = byId("statusAppt"), line = byId("statusLine");
    if (!el || !line) return;
    var now = Date.now(), a = nextAppt(appts, now);
    if (!a) {
      if (!el.hidden) { el.hidden = true; el.innerHTML = ""; }
      line.classList.remove("has-appt");
      return;
    }
    var left = minutesLeft(a.start_ts, now);
    el.hidden = false;
    el.title = t("sl.appt_hint");
    el.dataset.id = a.id || "";
    el.dataset.brain = a.brain_ui || "";
    el.innerHTML = CLOCK + '<span class="sa-title">' + esc(a.title) + '</span><span class="sa-at">' + esc(a.time) +
      '</span><span class="sa-left">' + esc(left > 0 ? t("sl.left_min", { n: left }) : t("sl.left_now")) + "</span>";
    line.classList.add("has-appt");
  }

  function init() {
    var n = byId("statusNotice"), a = byId("statusAppt");
    if (!n) return;
    // This file loads lazily (nap-cham.js), often after the inbox's first load: learn what is already there.
    var have = window.JavisInbox && window.JavisInbox.items && window.JavisInbox.items();
    if (have) onInbox({ detail: { items: have } });
    window.addEventListener("javis:inbox", onInbox);
    n.addEventListener("click", function (e) {
      e.stopPropagation();
      if (e.target && e.target.closest && e.target.closest("[data-stl-x]")) { hide(); return; }
      openShowing();
    });
    n.addEventListener("keydown", function (e) {
      if (e.target !== n) return;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openShowing(); }
      if (e.key === "Escape") hide();
    });
    n.addEventListener("mouseenter", pause);
    n.addEventListener("mouseleave", resume);
    n.addEventListener("focusin", pause);
    n.addEventListener("focusout", resume);
    if (a) a.addEventListener("click", function () {
      if (window.JavisInbox && window.JavisInbox.openTask) window.JavisInbox.openTask(a.dataset.id, a.dataset.brain);
    });
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) return;
      pollAppt();
      clearTimeout(gatherTimer);
      gatherTimer = setTimeout(pump, GATHER_MS);
    });
    window.addEventListener("javis:i18n", drawAppt);
    pollAppt();
    setInterval(function () { if (!document.hidden) pollAppt(); }, APPT_POLL_MS);
    setInterval(drawAppt, APPT_TICK_MS);
  }

  window.JavisStatusLine = { hide: hide, refreshAppt: pollAppt };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
