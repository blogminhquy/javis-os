/* task-cards.js - tasks people give each other in a team chat (2026-12-31, the owner: "có thể giao việc cho nhau qua phía
 * team"). The Team page (teams.js) calls these; the task itself lives in the person's own list (server/member_tasks.py) and
 * the form is the one of the Tasks page (tasks.js openGive), so there is one store and one form.
 *
 * - `slot(m, team)`   the card of a task message (`meta.kind` "task"): who gave whom what, when it is due, how far it is.
 *                     The state is read from the server, not kept in the message, so one card stays true and the chat gets
 *                     no new line for every change.
 * - `look(team, cb)`  asks (at most once a minute) whom the viewer may give a task in this team; `cb` runs when that changed.
 * - `may(team)`       true once the answer names somebody.
 * - `open(o)`         the form over the chat: `{team, text, person}`.
 *
 * The socket's `team_task` frame (app.js, event `javis:team-task`) says which cards changed. Without the feature the server
 * answers 404: no button, and an old card is a plain line. Pure parts are tested in node (tests/js/test_task_cards.js).
 */
(function (root) {
  "use strict";
  var FRESH = 60000, PER = 60;
  var teams = {}, timer = null, want = {};

  function t(k, v) { return root.t ? root.t(k, v) : k; }
  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"); }
  function ic(n) { try { return root.ic ? root.ic(n) : ""; } catch (e) { return ""; } }
  function box(team) { return teams[team] || (teams[team] = { cards: {}, give: [], names: {}, faces: {}, at: 0, off: false, busy: false }); }

  // ---------- pure ----------
  function refsOf(m) {
    var x = m && m.meta && m.meta.kind === "task" && m.meta.task;
    return ((x && x.refs) || []).filter(function (r) { return r && r[0] && r[1]; }).map(function (r) { return r[0] + ":" + r[1]; });
  }
  var LOOK = { stuck: ["need", "nv.tm.stuck"], back: ["need", "nv.tm.back"], doing: ["doing", "nv.tm.doing"], done: ["done", "nv.tm.done"] };
  function chipOf(c) { return LOOK[c.state] || (c.over ? ["need", "nv.tm.over"] : ["", "nv.tm.todo"]); }
  function dayOf(iso, today) {
    if (!iso) return "";
    if (iso === today) return t("nv.d.today_low");
    var p = iso.split("-");
    return +p[2] + "/" + +p[1] + (p[0] !== String(today).slice(0, 4) ? "/" + p[0] : "");
  }
  function dueOf(c, today) {
    if (c.repeat || !(c.date || c.time)) return "";
    var d = dayOf(c.date, today);
    return t("nv.tm.due", { t: c.time ? c.time + (d ? " " + d : "") : d });
  }
  function faceHtml(c) {
    var M = root.JavisTasksTeam && root.JavisTasksTeam._model;
    return '<span class="tt-face"' + (M ? ' style="--fc:' + M.colorOf(c.person) + '"' : "") + ' aria-hidden="true">'
      + (c.avatar ? '<img src="' + esc(c.avatar) + '" alt="">' : esc((String(c.name || "?")[0] || "?").toUpperCase())) + "</span>";
  }
  function cardHtml(m, b) {
    var refs = refsOf(m), all = refs.map(function (r) { return b.cards[r]; }), here = all.filter(function (c) { return c && !c.gone; });
    var said = '<p class="tt-said">' + ic("list-checks") + "<span>" + esc(m.content) + "</span></p>";
    if (!here.length) return said + (all.length && all.every(function (c) { return c && c.gone; }) ? '<p class="tt-gone">' + esc(t("nv.tm.card_gone")) + "</p>" : "");
    var first = here[0], due = dueOf(first, b.today), one = here.length === 1;
    return said + '<p class="tt-title">' + esc(first.title) + "</p>" + (due ? '<p class="tt-due">' + ic("clock") + "<span>" + esc(due) + "</span></p>" : "")
      + here.map(function (c) {
        var look = chipOf(c), open = c.sees || c.mine, tag = open ? "button" : "div";
        var own = c.title !== first.title ? '<span class="tt-own">' + esc(c.title) + "</span>" : "";
        return "<" + tag + (open ? ' type="button" data-tt-open="' + esc((c.mine ? "m:" : "t:" + c.person + ":m:") + c.id) + '"' : "") + ' class="tt-row' + (one ? " one" : "") + '">'
          + faceHtml(c) + '<span class="tt-who"><span class="tt-name">' + esc(c.name) + "</span>" + own + '</span><span class="tt-chip ' + look[0] + '">' + esc(t(look[1])) + "</span>"
          + (open ? ic("chevron-right") : "") + "</" + tag + ">" + (c.why ? '<p class="tt-why">' + esc(c.why) + "</p>" : "");
      }).join("");
  }
  var pure = { refsOf: refsOf, cardHtml: cardHtml, dueOf: dueOf, chipOf: chipOf };
  if (typeof module !== "undefined" && module.exports) module.exports = pure;
  if (!root || typeof document === "undefined") return;

  // ---------- asking the server ----------
  function ask(team, refs) {
    var set = want[team] || (want[team] = {});
    refs.forEach(function (r) { set[r] = 1; });
    if (!timer) timer = setTimeout(flush, 30);
  }
  function flush() {
    timer = null;
    var now = want; want = {};
    Object.keys(now).forEach(function (team) {
      var refs = Object.keys(now[team]);
      do { read(team, refs.splice(0, PER)); } while (refs.length);
    });
  }
  async function read(team, refs) {
    var b = box(team), had = b.give.length > 0;
    b.at = Date.now();
    var d = null, status = 0;
    try {
      var r = await fetch("/team-tasks/cards?team=" + encodeURIComponent(team) + "&refs=" + encodeURIComponent(refs.join(",")), { credentials: "same-origin" });
      status = r.status; d = await r.json();
    } catch (e) { d = null; }
    if (!d || !d.ok) {
      if (status === 404 || status === 403) { b.off = true; b.give = []; }
      if (had !== b.give.length > 0 && b.cb) b.cb();
      return;
    }
    b.off = false; b.today = d.today; b.give = d.give || []; b.names = d.names || {}; b.faces = d.faces || {};
    (d.cards || []).forEach(function (c) { b.cards[c.ref.join(":")] = c; });
    fill(team);
    if (had !== b.give.length > 0 && b.cb) b.cb();
  }
  // The cards on screen, written again in place: the chat's own list is left alone, so nothing scrolls.
  function fill(team) {
    var b = box(team);
    document.querySelectorAll(".tt-card").forEach(function (el) {
      if (el.dataset.team !== team || !el.__tt) {
        if (el.dataset.team !== team) return;
        try { el.__tt = JSON.parse(el.dataset.m); } catch (e) { return; }
      }
      var html = cardHtml(el.__tt, b);
      if (el.__html !== html) { el.innerHTML = html; el.__html = html; }
    });
  }

  function slot(m, team, hit) {
    var refs = refsOf(m), b = box(team);
    var miss = refs.filter(function (r) { return !b.cards[r]; });
    if (miss.length && !b.off) ask(team, miss);
    if (b.off || !refs.length) return '<div class="tm-sys" data-mid="' + esc(m.id) + '">' + esc(m.content) + "</div>";
    var kept = { content: m.content, meta: { kind: "task", task: { refs: m.meta.task.refs } } };
    return '<div class="tt-card' + (hit ? " tm-msg-hit" : "") + '" data-mid="' + esc(m.id) + '" data-team="' + esc(team) + '" data-m="' + esc(JSON.stringify(kept)) + '">' + cardHtml(kept, b) + "</div>";
  }
  function look(team, cb) {
    var b = box(team);
    b.cb = cb || b.cb;
    if (Date.now() - b.at < (b.off ? 5 * FRESH : FRESH)) return;
    b.at = Date.now();
    ask(team, Object.keys(b.cards).slice(-PER));
  }
  function may(team) { return !!(teams[team] && teams[team].give.length); }

  function group(name, fn) { if (root.JavisNapCham) root.JavisNapCham.goi(name, fn); else fn(); }
  function open(o) {
    var b = box(o.team);
    group("nhiemvu", function () {
      if (root.JavisTasks) root.JavisTasks.openGive({ team: o.team, text: o.text || "", person: o.person || "", give: b.give, names: b.names, faces: b.faces, done: o.done });
    });
  }
  // The task on the Tasks page: the person's own list for whoever does it, "Of the team" for whoever watches it.
  async function openTask(id) {
    try { root.Alpine.store("nav").go("tasks"); } catch (e) { return false; }
    for (var i = 0; i < 150; i++) {
      var T = root.JavisTasks;
      if (T && T.ready && T.ready()) {
        var ok = await T.openItem(id);
        if (!ok && root.JavisToast) root.JavisToast(t("nv.link_missing"), true);
        return ok;
      }
      await new Promise(function (r) { setTimeout(r, 100); });
    }
    return false;
  }

  document.addEventListener("click", function (e) {
    var a = e.target && e.target.closest && e.target.closest("[data-tt-open]");
    if (a) { e.preventDefault(); openTask(a.dataset.ttOpen); }
  });
  root.addEventListener("javis:team-task", function (e) {
    var d = (e && e.detail) || {}, b = teams[d.team_id];
    if (!b) return;
    var refs = (d.refs || []).map(function (r) { return r.join(":"); }).filter(function (r) { return b.cards[r]; });
    if (refs.length) ask(d.team_id, refs);
  });
  root.addEventListener("javis:team-event", function (e) {   // back online: what changed meanwhile was sent to nobody
    if (!e.detail || e.detail.type !== "team_resync") return;
    Object.keys(teams).forEach(function (k) { teams[k].at = 0; if (document.querySelector('.tt-card[data-team="' + (root.CSS ? CSS.escape(k) : k) + '"]')) look(k); });
  });

  root.JavisTeamTask = { slot: slot, look: look, may: may, open: open, openTask: openTask, fill: fill, _pure: pure };
})(typeof window !== "undefined" ? window : null);
