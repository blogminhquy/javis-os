/* member-background.js - the Tasks page of an account that is not the owner: "My tasks" (C7, Javis Business
   v4, 2026-12-20; a card on the Account page until 2026-12-27, when it became the Tasks item of the menu).

   An account whose permission provider grants background work makes reminders, one-off jobs and (at level "loop")
   loops from its chat (javis_schedule, javis_task). The owner's Tasks page (tasks.js) stays the owner's and none of its
   routes open here; this page is the account's own small window on its own items:
   - one card, title "My tasks" with a closed (i) saying what lands here and where results go;
   - one row per item, newest kinds first (loops, reminders, jobs): an icon for the kind, the name, one line of when
     or what state (a pause shows its reason under the name), a switch for a loop (its own on/off) or a reminder
     (running, paused), and a cancel button that asks once, in place;
   - a button to the chat, where new work is asked for; nothing yet: one quiet line with an example;
   - the menu shows the page while the account holds a level or still has items (console.js loadMemberPages). With
     neither left while it is open, the page says who can grant it.

   2026-12-31: an account that keeps tasks of its own (server/member_tasks.py, `tasks` in the menu's answer) gets the
   whole Tasks page (tasks.js) and this list becomes its tab "Của Javis" (`inside`).

   Routes: GET /me/background, POST /me/background/cancel, POST /me/background/switch (server/routes/account_background.py).
   console.js draws the page (JavisMemberBackground.render). The pure helpers and the drawn page are tested in node
   (tests/js/test_member_background.js). No em dash here. */
(function (root) {
  "use strict";

  // The rows of the card, in order: loops, reminders, then jobs. Each row: {kind, id, brain, title, line, sw, on, why}.
  function rowsOf(data) {
    data = data || {};
    var out = [];
    (data.loops || []).forEach(function (x) {
      out.push({ kind: "loop", id: x.id, brain: x.brain, title: x.title, sw: true, on: !!x.enabled,
                 every: x.interval_min, why: x.paused_reason || "" });
    });
    (data.reminders || []).forEach(function (x) {
      out.push({ kind: "reminder", id: x.id, brain: x.brain, title: x.title, sw: true, on: x.status === "pending",
                 repeat: x.cron_human || "", when: x.due_human || "", why: x.paused_reason || "" });
    });
    (data.tasks || []).forEach(function (x) {
      // A job handed over from someone who left waits off until read: its switch lets it run (2026-12-22).
      out.push({ kind: "task", id: x.id, brain: x.brain, title: x.title, sw: !!x.handover, on: false, status: x.status || "",
                 handover: !!x.handover });
    });
    return out;
  }
  // A job may still be cancelled while it is not finished.
  function cancellable(row) {
    return row.kind !== "task" || ["done", "cancelled", "archived"].indexOf(row.status) < 0;
  }
  // The menu item and the list: the account may make background work, or still has items (paused ones it may cancel).
  function show(level, count) { return level === "reminder" || level === "loop" || count > 0; }

  var api = { rowsOf: rowsOf, cancellable: cancellable, show: show };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  function t(key, vars) { return root.t ? root.t(key, vars) : key; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function ic(name) { try { return root.ic ? root.ic(name) : ""; } catch (e) { return ""; } }
  function toast(msg, bad) { try { if (root.JavisToast) root.JavisToast(msg, bad); } catch (e) {} }

  var ICON = { loop: "repeat", reminder: "alarm-clock", task: "list-checks" };
  var CANCEL = { loop: "mbg.cancel_loop", reminder: "mbg.cancel_reminder", task: "mbg.cancel_task" };
  // A job's state, in words (the Kanban columns).
  var STATUS = { triage: "mbg.st.triage", todo: "mbg.st.todo", ready: "mbg.st.ready", running: "mbg.st.running",
                 review: "mbg.st.review", blocked: "mbg.st.blocked", done: "mbg.st.done", cancelled: "mbg.st.cancelled" };
  var host = null, state = { level: "", rows: [] }, got = false, failed = false, asking = "", busy = "";

  async function call(url, body) {
    try {
      var r = await fetch(url, body ? { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { credentials: "same-origin" });
      var d = await r.json().catch(function () { return {}; });
      return { ok: r.ok && d && d.ok !== false, data: d || {} };
    } catch (e) { return { ok: false, data: { error: t("mbg.err") } }; }
  }
  function key(row) { return row.kind + ":" + row.id; }
  function lineOf(row) {
    if (row.why) return row.why;
    if (row.handover) return t("mbg.handover");
    if (row.kind === "loop") return row.on ? t("mbg.every", { n: row.every }) : t("mbg.off");
    if (row.kind === "reminder") return row.on ? (row.repeat || (row.when ? t("mbg.next", { w: row.when }) : "")) : t("mbg.paused");
    return t(STATUS[row.status] || "mbg.st.triage");
  }
  function rowHtml(row) {
    var k = key(row), off = busy === k ? " disabled" : "";
    var sw = row.sw ? '<button type="button" class="mb-sw" role="switch" aria-checked="' + row.on + '" aria-label="' +
      esc(row.on ? t("mbg.turn_off") : t("mbg.turn_on")) + '" data-bsw="' + esc(k) + '"' + off + "><span></span></button>" : "";
    var tail = asking === k
      ? '<div class="ma-pair mb-ask"><button type="button" class="ma-btn ghost" data-bno="1">' + esc(t("macc.cancel")) +
        '</button><button type="button" class="ma-btn dan" data-bgo="' + esc(k) + '"' + off + ">" + esc(t(CANCEL[row.kind])) +
        "</button></div>"
      : (cancellable(row) ? '<button type="button" class="mb-x" aria-label="' + esc(t(CANCEL[row.kind])) + '" data-bx="' +
        esc(k) + '"' + off + ">" + ic("x") + "</button>" : "");
    return '<div class="ma-row mb-row"><span class="mb-ic">' + ic(ICON[row.kind]) + '</span><div class="ma-tx"><b>' +
      esc(row.title) + "</b><small" + (row.why ? ' class="mb-why"' : "") + ">" + esc(lineOf(row)) + "</small></div>" +
      sw + (asking === k ? "" : tail) + "</div>" + (asking === k ? tail : "");
  }
  function draw() {
    if (!host) return;
    if (!show(state.level, state.rows.length)) {
      host.innerHTML = '<section class="ma-card mb-card"><p class="ma-muted">' +
        esc(t(got ? "mbg.none" : failed ? "mbg.err" : "common.loading")) + "</p></section>";
      return;
    }
    var info = root.JavisInfo;
    host.innerHTML = '<section class="ma-card mb-card"><div class="ma-card-h">' + ic("clock") + '<div class="ma-nm">' +
      esc(t("mbg.title")) + "</div>" + (info ? info.btn(t("info.more")) : "") + "</div>" +
      (info ? info.body(esc(t(state.level === "loop" ? "mbg.info_loop" : "mbg.info"))) : "") +
      (state.rows.length ? '<div class="ma-rows">' + state.rows.map(rowHtml).join("") + "</div>"
        : '<p class="ma-muted mb-empty">' + esc(t("mbg.empty")) + "</p>") +
      (state.level ? '<button type="button" class="ma-btn ' + (state.rows.length ? "ghost" : "pri") + '" data-bchat="1">' + ic("message-circle") + "<span>" +
        esc(t("mbg.ask")) + "</span></button>" : "") + "</section>";
  }
  async function load() {
    var r = await call("/me/background");
    if (r.ok) { state = { level: r.data.level || "", rows: rowsOf(r.data) }; got = true; }
    failed = !got;
    draw();
  }
  function find(k) { return state.rows.filter(function (r) { return key(r) === k; })[0]; }
  async function act(k, fn) {
    var row = find(k);
    if (!row) return;
    busy = k; draw();
    var r = await fn(row);
    busy = ""; asking = "";
    if (!r.ok) toast(r.data.error || t("mbg.err"), true);
    await load();
  }
  function onClick(e) {
    var b = e.target.closest("button[data-bsw], button[data-bx], button[data-bgo], button[data-bno], button[data-bchat]");
    if (!b || !host.contains(b) || b.disabled) return;
    if (b.dataset.bchat) { try { root.JavisNav.go("chat"); } catch (err) {} return; }
    if (b.dataset.bno) { asking = ""; return draw(); }
    if (b.dataset.bx) { asking = b.dataset.bx; return draw(); }
    if (b.dataset.bgo) {
      return act(b.dataset.bgo, function (row) {
        return call("/me/background/cancel", { kind: row.kind, brain: row.brain, id: row.id });
      });
    }
    if (b.dataset.bsw) {
      return act(b.dataset.bsw, function (row) {
        return call("/me/background/switch", { kind: row.kind, brain: row.brain, id: row.id, on: !row.on });
      });
    }
  }

  // Draws the list into `el`, a page of its own or the tab of the Tasks page.
  function into(el) {
    el.innerHTML = '<div class="ma-page"><div></div></div>';
    host = el.querySelector(".ma-page > div");
    asking = "";
    host.addEventListener("click", onClick);
    draw();
    return load();
  }
  // The Tasks page of the account: the full page when it keeps tasks of its own, else this list alone.
  var page = null, full = false;
  async function render(el) {
    page = el; full = false; host = null;
    el.innerHTML = '<div class="pg-loading pg-page">' + esc(t("common.loading")) + "</div>";
    var r = await call("/me/background?menu=1");
    if (r.ok && r.data.tasks && root.JavisNapCham) await root.JavisNapCham.cho(["nhiemvu"]);
    if (page !== el || el.isConnected === false) return;      // another page was opened meanwhile: console.js gave it a new node
    if (!r.ok || !r.data.tasks || !root.JavisTasks) return into(el);
    full = true;
    el.innerHTML = "";
    var cv = document.getElementById("cview");
    if (cv) cv.classList.add("cview-nv");            // the page carries its own title, as for the owner
    return root.JavisTasks.mount(el);
  }

  // Back on the tab: a job may have finished, a reminder may have gone out.
  function again() { if (host && host.isConnected && !document.hidden && !asking && !busy) load(); }
  document.addEventListener("visibilitychange", again);
  if (root.addEventListener) root.addEventListener("javis:i18n", draw);

  root.JavisMemberBackground = {
    render: render,            // the Tasks page
    inside: into,
    // The account's rights changed while the page is open (console.js loadMemberPages).
    refresh: function () { return full && page && page.isConnected ? render(page) : load(); },
  };
})(typeof window !== "undefined" ? window : null);
