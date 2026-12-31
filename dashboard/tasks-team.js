/* tasks-team.js - the third tab of the Tasks page, "Of the team", and what a person sees of a task given to it
 * (2026-12-31; the owner chose it from pictures, "Làm tab theo hình"). Server: server/member_tasks.py.
 *
 * tasks.js owns the page: its state, its pickers, its form and its layers. This file draws the parts about people and
 * handles their buttons. It is made once with the helpers of tasks.js (`create(C)`); `C.S()` is the page's state.
 *
 * - One card per person: what they are doing now, stuck and late first. A tap opens all their open tasks.
 * - Red means it needs you (stuck, handed back, late), blue is being done, green is done.
 * - A task the person wrote for itself says "Tự ghi" and can only be answered; one that was given says nothing about who
 *   gave it (the owner's choice, Dec 21).
 *
 * Tasks here carry ids of their own, "t:<account>:<id in tasks.js>", so nothing of the page's own lists mixes with them.
 * The model is pure and tested under node (tests/js/test_tasks_team.js).
 */
(function () {
  "use strict";

  var NEED = { stuck: 1, back: 1 };

  // ---------- model (pure) ----------
  // The state that counts for one row: a repeat carries it only on the day it was set, which the server already checked.
  function stateOf(it, today) {
    var s = (it.raw && it.raw.state) || "";
    if (!s || it.appt || it.st === "done" || it.st === "cancel") return "";
    if (s === "back") return it.raw.repeat && it.over ? "" : "back";
    return it.raw.repeat ? (it.date === today ? s : "") : s;
  }
  function dayOf(sec) { var d = new Date(sec * 1000), p = function (n) { return String(n).padStart(2, "0"); }; return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()); }
  function sum(rows, today) {
    var w = rows.filter(function (r) { return !r.appt; }), open = w.filter(function (r) { return r.st !== "done" && r.st !== "cancel"; });
    var f = function (t) { return open.filter(t); };
    var o = {
      stuck: f(function (r) { return NEED[r.state]; }), doing: f(function (r) { return r.state === "doing"; }),
      over: f(function (r) { return r.over && r.state !== "back"; }),
      todo: f(function (r) { return !r.state && !r.over && (r.date === today || !r.date); }),
      later: f(function (r) { return !r.state && !r.over && r.date > today; }),
      done: w.filter(function (r) { return r.st === "done" && (r.raw.repeat ? r.date === today : !!r.doneAt && dayOf(r.doneAt) === today); }),
      appts: rows.filter(function (r) { return r.appt && r.st !== "done"; }), open: open.length
    };
    // "Done today 3/6": what was due by today, being done or finished today. A task with no date waits, it is not late.
    o.due = f(function (r) { return r.state || r.over || r.date === today; }).length;
    o.all = o.due + o.done.length;
    o.need = f(function (r) { return NEED[r.state] || r.over; }).length;
    return o;
  }
  function rank(s) { return s.stuck.length ? 0 : s.over.length ? 1 : s.doing.length ? 2 : s.due ? 3 : 4; }
  // `mineModel` of tasks.js turns the stored tasks of one person into rows, the same way it does for "Mine".
  // `hidden`: ids taken away a moment ago, with their undo still open.
  function build(board, today, hm, mineModel, hidden) {
    var b = board || {}, names = b.names || {}, byId = {}, gone = hidden || {};
    var people = (b.people || []).map(function (p, i) {
      var rows = mineModel({ tasks: p.tasks || [] }, today, hm).items.map(function (it) {
        var r = Object.assign({}, it, { id: "t:" + p.id + ":" + it.id, src: "team", pid: p.id, who: "", may: !!it.raw.may, given: !!it.raw.given });
        r.state = stateOf(r, today);
        byId[r.id] = r;
        return r;
      }).filter(function (r) { return !gone[r.id]; });
      // A repeat that is not due today has only dated rows: a link names the task itself and opens the nearest one.
      rows.forEach(function (r) { var k = "t:" + p.id + ":m:" + r.raw.id; if (!byId[k]) byId[k] = r; });
      return { id: p.id, name: names[p.id] || p.id, teams: p.teams || [], open: p.open !== false, full: !!p.full, rows: rows, sum: sum(rows, today), at: i };
    });
    people.sort(function (a, c) { return rank(a.sum) - rank(c.sum) || a.name.localeCompare(c.name) || a.at - c.at; });
    var need = 0; people.forEach(function (p) { need += p.sum.need; });
    return { on: !!b.on, me: b.me || "", people: people, byId: byId, teams: b.teams || [], give: b.give || [], names: names, faces: b.faces || {}, need: need,
      show: !!b.on && (people.length > 0 || (b.give || []).length > 0) };
  }
  function byDue(a, b) { var k = function (r) { return (r.date || "9999") + (r.time || "99"); }; return k(a) < k(b) ? -1 : k(a) > k(b) ? 1 : 0; }
  var COLORS = ["#c5566e", "#4f8f3c", "#3d86b0", "#2d8f80", "#5b7bd5", "#9a62c2", "#b7791f", "#8a5a44"];
  function colorOf(id) { var h = 0; String(id).split("").forEach(function (c) { h = (h * 31 + c.charCodeAt(0)) >>> 0; }); return COLORS[h % COLORS.length]; }

  var model = { build: build, sum: sum, rank: rank, stateOf: stateOf, byDue: byDue, colorOf: colorOf };
  if (typeof module !== "undefined" && module.exports) module.exports = model;
  if (typeof window === "undefined") return;

  // ---------- drawing ----------
  function create(C) {
    var esc = C.esc, tw = C.tw, ic = C.ic;
    var B = function () { return C.S().tm || { people: [], teams: [], give: [], names: {}, faces: {}, byId: {}, need: 0 }; };
    var person = function (id) { return B().people.find(function (p) { return p.id === id; }) || null; };
    var nameOf = function (id) { return B().names[id] || id; };
    var LISTS = [["t-all", "users", "nv.tm.all", "c-all"], ["t-stuck", "hand", "nv.tm.stuck", "c-over"], ["t-over", "clock-alert", "nv.tm.over", "c-over"],
      ["t-doing", "loader-circle", "nv.tm.doing", "c-run"], ["t-today", "sun", "nv.tm.today", "c-today"], ["t-done", "circle-check", "nv.tm.done", "c-done"]];

    function face(id, px) {
      var n = String(nameOf(id) || "?").trim(), url = B().faces[id];
      return '<span class="nv-face" style="--fs:' + px + "px;--fc:" + colorOf(id) + '" aria-hidden="true">' + esc((n[0] || "?").toUpperCase())
        + (url ? '<img src="' + esc(url) + '" alt="" loading="lazy" onerror="this.remove()">' : "") + "</span>";
    }
    function at(sec) { var d = new Date(sec * 1000), day = C.isoOf(d); return (day === C.today() ? "" : C.shortDate(day) + " ") + C.hmOf(d); }
    function q() { return (C.S().q || "").trim().toLowerCase(); }
    function hit(p, r) { var s = q(); return !s || p.name.toLowerCase().indexOf(s) >= 0 || !!r && r.title.toLowerCase().indexOf(s) >= 0; }
    function team() { return C.S().tg || ""; }
    function people(tid) {
      return B().people.filter(function (p) { return (!tid || p.teams.indexOf(tid) >= 0) && (hit(p) || p.rows.some(function (r) { return hit(p, r); })); });
    }
    function rowsOf(v) {
      var out = [], key = { "t-stuck": ["stuck"], "t-over": ["over"], "t-doing": ["doing"], "t-done": ["done"], "t-today": ["stuck", "over", "doing", "todo"] }[v] || [];
      people(C.isPhone() ? team() : "").forEach(function (p) {
        var seen = {};
        key.forEach(function (k) { p.sum[k].forEach(function (r) { if (!seen[r.id] && hit(p, r) && (k !== "todo" || r.date)) { seen[r.id] = 1; out.push(r); } }); });
      });
      return out;
    }
    function total(k) { return people(C.isPhone() ? team() : "").reduce(function (n, p) { return n + p.sum[k].length; }, 0); }

    function strip() {
      return '<div class="nv-pu"><div class="nv-hs nv-pus nv-tst">' + [["stuck", "hand", "nv.tm.stuck"], ["over", "clock-alert", "nv.tm.over"], ["doing", "loader-circle", "nv.tm.doing"], ["done", "circle-check", "nv.tm.done"]].map(function (x) {
        var n = total(x[0]);
        return '<button type="button" class="nv-hs-t k-' + x[0] + (n ? "" : " off") + '" data-pl="t-' + x[0] + '">' + ic(x[1]) + "<b>" + n + "</b><span>" + esc(tw(x[2])) + "</span></button>";
      }).join("") + "</div></div>";
    }
    function chips() {
      if (!B().teams.length) return "";
      return '<div class="nv-tchips" role="group" aria-label="' + esc(tw("nv.tm.teams")) + '">' + [{ id: "", name: tw("nv.tm.whole") }].concat(B().teams).map(function (t) {
        return '<button type="button" class="nv-tchip" data-act="tm-chip" data-v="' + esc(t.id) + '" aria-pressed="' + (team() === t.id) + '">' + esc(t.name) + "</button>";
      }).join("") + "</div>";
    }
    function teamNames(p) { return p.teams.map(function (id) { var t = B().teams.find(function (x) { return x.id === id; }); return t ? t.name : ""; }).filter(Boolean).join(", ") || (B().teams.length ? tw("nv.tm.no_team") : ""); }
    function flags(p) {
      var s = p.sum, back = s.stuck.filter(function (r) { return r.state === "back"; }).length;
      return (s.stuck.length > back ? '<span class="nv-tg r">' + esc(tw("nv.tm.stuck")) + "</span>" : "") + (back ? '<span class="nv-tg r">' + esc(tw("nv.tm.back")) + "</span>" : "")
        + (s.over.length ? '<span class="nv-tg r">' + esc(tw("nv.tm.over_n", { n: s.over.length })) + "</span>" : "");
    }
    function nowLine(p) {
      var s = p.sum, r = s.stuck[0] || s.doing[0];
      if (!p.open) return '<span class="nv-pnow none">' + ic("lock") + "<span>" + esc(tw("nv.tm.locked")) + "</span></span>";
      if (r) return '<span class="nv-pnow">' + stIcon(r) + "<span>" + esc(r.title) + "</span></span>" + (r.raw.why ? '<span class="nv-pwhy">' + esc(r.raw.why) + "</span>" : "");
      return '<span class="nv-pnow none"><span>' + esc(tw(s.due ? "nv.tm.not_started" : s.done.length ? "nv.tm.all_done" : "nv.tm.nothing")) + "</span></span>";
    }
    function card(p) {
      var s = p.sum, cnt = s.all ? '<span class="nv-pcnt" title="' + esc(tw("nv.tm.done_today")) + '">' + ic("circle-check") + s.done.length + "/" + s.all + "</span>" : "", att = s.need ? " att" : "";
      if (C.isPhone()) return '<button type="button" class="nv-pp' + att + '" data-pl="p:' + esc(p.id) + '">' + face(p.id, 40) + '<span class="nv-ppb"><span class="nv-ppn"><b>' + esc(p.name) + "</b>" + flags(p) + cnt + "</span>" + nowLine(p) + "</span>" + ic("chevron-right", "nv-chev") + "</button>";
      return '<button type="button" class="nv-pp' + att + '" data-view="p:' + esc(p.id) + '">' + face(p.id, 38) + '<span class="nv-ppn"><b>' + esc(p.name) + "</b><small>" + esc(teamNames(p)) + '</small></span><span class="nv-ppb">' + nowLine(p) + '</span><span class="nv-ppf">' + flags(p) + "</span>" + (cnt || "<span></span>") + ic("chevron-right", "nv-chev") + "</button>";
    }
    function plist(tid) {
      var L = people(tid);
      return L.length ? '<div class="nv-pps">' + L.map(card).join("") + "</div>" : '<div class="nv-empty">' + esc(tw(q() ? "nv.empty.list" : B().people.length ? "nv.tm.empty_team" : "nv.tm.empty")) + "</div>";
    }

    // ---- one task ----
    function stIcon(r) {
      if (r.appt) return ic("calendar", "c-week");
      return r.st === "done" ? ic("circle-check", "c-ok") : r.state === "stuck" ? ic("hand", "c-over") : r.state === "back" ? ic("undo-2", "c-over") : r.state === "doing" ? ic("loader-circle", "c-run") : '<span class="nv-ring"></span>';
    }
    function tag(r) {
      var t = r.raw || {};
      if (r.state === "stuck") return '<span class="nv-tg r">' + esc(tw("nv.tm.stuck_at", { t: at(t.state_at) })) + "</span>";
      if (r.state === "back") return '<span class="nv-tg r">' + esc(tw("nv.tm.back_at", { t: at(t.state_at) })) + "</span>";
      if (r.state === "doing") return '<span class="nv-tg b">' + esc(tw("nv.tm.doing_at", { t: at(t.state_at) })) + "</span>";
      return "";
    }
    function due(r) {
      if (r.st === "done") return r.doneAt ? '<span class="nv-due">' + ic("clock") + esc(tw("nv.tm.done_at", { t: at(r.doneAt) })) + "</span>" : "";
      if (r.over) return '<span class="nv-due c-over">' + ic("clock-alert") + esc(tw("nv.tm.due", { t: C.shortDate(r.date) })) + "</span>";
      if (!r.date || (r.date === C.today() && !r.time)) return "";
      var t = r.date === C.today() ? r.time : C.shortDate(r.date) + (r.time ? " " + r.time : "");
      return '<span class="nv-due">' + ic("clock") + esc(r.appt ? t : tw("nv.tm.due", { t: t })) + "</span>";
    }
    function row(r, named) {
      var S = C.S(), subs = r.raw.subs || [], n = subs.filter(function (x) { return x.done; }).length;
      var m = (named ? '<span class="nv-tby">' + face(r.pid, 18) + esc(nameOf(r.pid)) + "</span>" : "") + tag(r) + due(r) + (r.rep ? "<span>" + ic("repeat") + esc(r.rep) + "</span>" : "")
        + (r.given ? "" : '<span class="nv-tg">' + esc(tw("nv.tm.self")) + "</span>");
      return '<div class="nv-item' + (r.st === "done" ? " done" : r.state === "doing" ? " run" : r.state ? " stk" : "") + '"><div class="nv-rw"><button type="button" class="nv-row nv-trow' + (r.st === "done" ? " done" : "") + (S.sel === r.id ? " sel" : "") + '" data-open="' + esc(r.id) + '"><span class="nv-st">' + stIcon(r) + '</span><span class="nv-body"><span class="nv-ti">' + esc(r.title) + "</span>"
        + (m ? '<div class="nv-meta">' + m + "</div>" : "")
        + (subs.length && r.st !== "done" ? '<span class="nv-tbar"><span class="nv-bar"><i style="width:' + Math.round(n * 100 / subs.length) + '%"></i></span>' + n + "/" + subs.length + "</span>" : "") + "</span></button></div></div>";
    }
    function sec(key, L, named, cls) { return L.length ? '<div class="nv-day' + (cls || "") + '">' + esc(tw(key)) + " <span>" + L.length + "</span></div>" + L.slice().sort(byDue).map(function (r) { return row(r, named); }).join("") : ""; }
    function doneFold(L) {
      var S = C.S();
      return L.length ? '<button type="button" class="nv-fold" data-act="fold" aria-expanded="' + !!S.showDone + '">' + ic("chevron-right") + esc(tw("nv.done_n", { n: L.length })) + "</button>"
        + (S.showDone ? L.slice().sort(function (a, b) { return b.doneAt - a.doneAt; }).map(function (r) { return row(r); }).join("") : "") : "";
    }
    function personHtml(id) {
      var p = person(id);
      if (!p) return '<div class="nv-empty">' + esc(tw("nv.tm.gone")) + "</div>";
      var s = p.sum, pick = function (L) { return L.filter(function (r) { return hit(p, r) || !q(); }); };
      var done = p.rows.filter(function (r) { return r.st === "done" && !r.appt && (!r.raw.repeat || r.date === C.today()); });
      var late = s.over.filter(function (r) { return !r.state; });
      return '<div class="nv-phead">' + face(id, 44) + '<div class="nv-phb"><div class="nv-phl"><span>' + esc(teamNames(p)) + "</span><span>" + esc(tw("nv.tm.done_today")) + " <b>" + s.done.length + "/" + s.all + '</b></span></div><div class="nv-bar ok"><i style="width:' + (s.all ? Math.round(s.done.length * 100 / s.all) : 0) + '%"></i></div></div></div>'
        + sec("nv.tm.stuck", pick(s.stuck)) + sec("nv.tm.doing", pick(s.doing)) + sec("nv.tm.over", pick(late), false, " over-h") + sec("nv.tm.todo", pick(s.todo)) + sec("nv.tm.appts", pick(s.appts)) + sec("nv.tm.later", pick(s.later))
        + (s.open || s.appts.length ? "" : '<div class="nv-empty">' + esc(tw("nv.tm.nothing_open")) + "</div>") + doneFold(done);
    }
    function title(v) {
      if (v.indexOf("p:") === 0) return nameOf(v.slice(2));
      if (v.indexOf("g:") === 0) { var t = B().teams.find(function (x) { return x.id === v.slice(2); }); return t ? t.name : ""; }
      var L = LISTS.find(function (x) { return x[0] === v; });
      return L ? tw(L[2]) : "";
    }
    // The list on the right (wide) or the screen a phone opened.
    function view(v) {
      if (v.indexOf("p:") === 0) return (C.isPhone() ? "" : '<div class="nv-vh"><h2>' + esc(title(v)) + "</h2></div>") + personHtml(v.slice(2));
      if (v === "t-all" || v.indexOf("g:") === 0) return plist(v === "t-all" ? "" : v.slice(2));
      var L = rowsOf(v);
      return (C.isPhone() ? "" : '<div class="nv-vh"><h2>' + esc(title(v)) + "</h2></div>")
        + (L.length ? L.sort(v === "t-done" ? function (a, b) { return b.doneAt - a.doneAt; } : byDue).map(function (r) { return row(r, true); }).join("") : '<div class="nv-empty">' + esc(tw({ "t-stuck": "nv.tm.e_stuck", "t-over": "nv.empty.over", "t-doing": "nv.tm.e_doing", "t-done": "nv.empty.done" }[v] || "nv.empty.list")) + "</div>");
    }
    function home() { return strip() + chips() + plist(team()); }
    function side(li) {
      var S = C.S(), n = { "t-all": B().people.length, "t-stuck": total("stuck"), "t-over": total("over"), "t-doing": total("doing"), "t-today": rowsOf("t-today").length, "t-done": "" };
      return LISTS.map(function (L) { return li(ic(L[1], L[3]), tw(L[2]), n[L[0]], L[0], (L[0] === "t-stuck" || L[0] === "t-over") && n[L[0]]); }).join("")
        + (B().teams.length ? '<div class="nv-sec"><span>' + esc(tw("nv.tm.teams")) + "</span></div>" + B().teams.map(function (t) {
          return li(ic("users"), t.name, B().people.filter(function (p) { return p.teams.indexOf(t.id) >= 0; }).length, "g:" + t.id);
        }).join("") : "")
        + '<div class="nv-sec"><span>' + esc(tw("nv.tm.people")) + "</span></div>" + B().people.map(function (p) { return li(face(p.id, 24), p.name, p.sum.open, "p:" + p.id, false); }).join("");
    }
    function known(v) { return v.indexOf("p:") === 0 ? !!person(v.slice(2)) : v.indexOf("g:") === 0 ? B().teams.some(function (t) { return "g:" + t.id === v; }) : LISTS.some(function (L) { return L[0] === v; }); }

    // ---- the history of a task, and its state, for both sides ----
    var LOG = { given: ["user-plus", "nv.tm.l_given"], start: ["play", "nv.tm.l_start"], pause: ["pause", "nv.tm.l_pause"], stuck: ["hand", "nv.tm.stuck"], done: ["check", "nv.tm.l_done"], reopen: ["rotate-cw", "nv.tm.l_reopen"],
      reply: ["message-circle", ""], back: ["undo-2", "nv.tm.l_back"], due: ["calendar", "nv.tm.l_due"], edit: ["pencil", "nv.tm.l_edit"] };
    function dueText(s) { var p = String(s || "").split(" "); return p[0] ? C.dayLabel(p[0]) + (p[1] ? ", " + p[1] : "") : tw("nv.d.none"); }
    function log(raw, names, me) {
      var L = (raw.log || []).slice().reverse();
      if (!L.length) return "";
      return '<div class="nv-sec2 nv-tlog"><div class="nv-cap">' + esc(tw("nv.tm.log")) + "</div>" + L.map(function (e, i) {
        var d = LOG[e.what] || LOG.edit, tx = e.text || "", who = e.by === me ? tw("nv.tm.you") : (names || {})[e.by] || "";
        var line = e.what === "reply" ? "<b>" + esc(who) + ":</b> " + esc(tx) : esc(tw(d[1])) + (e.what === "due" ? ": " + esc(dueText(tx)) : tx && (i || tx !== raw.why) ? ": " + esc(tx) : "");   // the box above says the last reason
        return '<div class="nv-lg' + (!i && (e.what === "stuck" || e.what === "back") ? " r" : "") + '">' + ic(d[0]) + "<span>" + line + "</span><time>" + esc(at(e.at)) + "</time></div>";
      }).join("") + "</div>";
    }
    function whyBox(raw, state) {
      if (!raw.why || !NEED[state]) return "";
      return '<div class="nv-twhy"><small>' + ic(state === "back" ? "undo-2" : "hand") + esc(tw(state === "back" ? "nv.tm.back_at" : "nv.tm.stuck_since", { t: at(raw.state_at) })) + "</small><span>" + esc(raw.why) + "</span></div>";
    }
    function replyBox(id, label) {
      return '<form class="nv-trep" data-treply="' + esc(id) + '"><input name="text" maxlength="1000" autocomplete="off" placeholder="' + esc(label) + '" aria-label="' + esc(label) + '" enterkeyhint="send"><button type="submit" aria-label="' + esc(tw("nv.send")) + '">' + ic("send") + "</button></form>";
    }
    function btn(act, id, icon, key, cls) { return '<button type="button" class="nv-btn' + (cls ? " " + cls : "") + '" data-act="' + act + '" data-id="' + esc(id) + '">' + ic(icon) + esc(tw(key)) + "</button>"; }
    function subsRead(t) {
      var L = t.subs || [];
      return L.length ? '<div class="nv-sec2 nv-subs">' + L.map(function (x) { return '<div class="nv-sub' + (x.done ? " done" : "") + '"><span class="nv-ck sm' + (x.done ? " on" : "") + '" aria-hidden="true">' + (x.done ? ic("check") : "") + '</span><span class="nv-subt">' + esc(x.t) + "</span></div>"; }).join("") + "</div>" : "";
    }
    function kv(icon, key, value) { return '<div class="nv-kv"><span>' + ic(icon) + esc(tw(key)) + "</span><span>" + esc(value) + "</span></div>"; }

    // A task of someone else, opened from the tab.
    function detail(r, phone) {
      var t = r.raw, done = r.st === "done", back = r.state === "back", h;
      h = r.may ? '<div class="nv-dhead nv-mhead"><textarea class="nv-titleed" data-ttitle="' + esc(r.id) + '" rows="1" maxlength="300" aria-label="' + esc(tw("nv.f.what")) + '">' + esc(t.title) + "</textarea></div>"
        : '<div class="nv-dhead"><h3>' + esc(t.title) + "</h3></div>";
      var chips_ = (done ? due(r) : r.state === "doing" ? tag(r) : r.over ? due(r) : "") + (r.given ? "" : '<span class="nv-tg">' + esc(tw("nv.tm.self")) + "</span>");
      if (chips_) h += '<div class="nv-meta nv-tchs">' + chips_ + "</div>";
      h += whyBox(t, r.state) + replyBox(r.id, tw("nv.tm.reply_to", { n: nameOf(r.pid) }));
      if (r.may && !done && !r.appt) h += '<div class="nv-acts two">' + (back ? btn("tm-again", r.id, "rotate-cw", "nv.tm.again") : btn("pick-date", r.id, "calendar", "nv.tm.redue")) + btn("tm-to", r.id, "arrow-right-left", "nv.tm.reperson") + "</div>";
      h += '<div class="nv-sec2">' + kv("clock", r.appt ? "nv.k.when" : "nv.tm.due_k", t.date || r.date ? C.whenIso(r.date, t.time) : tw("nv.d.none")) + (t.repeat ? kv("repeat", "nv.k.repeat", C.repHuman(t.repeat)) : "") + (t.location ? kv("map-pin", "nv.ap.where", t.location) : "") + "</div>";
      h += subsRead(t);
      if (r.may) h += '<div class="nv-sec2"><textarea class="nv-ta" data-tnotes="' + esc(r.id) + '" placeholder="' + esc(tw("nv.tm.notes_ph")) + '" aria-label="' + esc(tw("nv.tm.notes_ph")) + '">' + esc(t.notes || "") + "</textarea></div>";
      else if (t.notes) h += '<div class="nv-sec2"><div class="nv-res">' + esc(t.notes) + "</div></div>";
      h += log(t, B().names, B().me);
      if (!phone && menu(r).length) h += '<div class="nv-sec2"><div class="nv-acts">' + C.menuButtons(r) + "</div></div>";
      return h;
    }
    function menu(r) {
      if (!r.may) return [];
      var out = [];
      if (!r.appt && r.state !== "back") out.push(r.st === "done" ? ["tm-uncheck", "rotate-cw", "nv.tm.reopen"] : ["tm-check", "check", "nv.tm.check"]);
      if (r.appt) out.push(["tm-to", "arrow-right-left", "nv.tm.reperson"]);
      out.push(["tm-del", "trash-2", "nv.tm.take_back"]);
      return out;
    }

    // ---- the person's own side (an account that is not the owner) ----
    function mine(it, phone, base) {
      var t = it.raw, S = C.S(), st = stateOf(it, C.today()), done = it.sc ? it.doneToday : it.st === "done", h;
      if (!t.given) h = base;
      else {
        h = '<div class="nv-dhead"><h3>' + esc(t.title) + "</h3></div>";
        h += '<div class="nv-meta nv-tchs">' + mineTags(it) + (it.over ? due(it) : "") + "</div>";
      }
      var acts = "";
      if (!done && !it.appt) {
        acts = btn("check", it.id, "check", "nv.a.done", "okb") + (st === "doing" ? btn("my-stuck", it.id, "hand", "nv.tm.stuck", "stb") : it.sc || (t.repeat && it.date !== C.today()) ? "" : btn("my-start", it.id, "play", st ? "nv.tm.go_on" : "nv.tm.start"));
      }
      var top = whyBox(t, st) + (acts ? '<div class="nv-acts two">' + acts + "</div>" : "");
      if (!t.given) return base.split("<!--state-->").join(top) + log(t, S.my.names, S.my.me);
      h += top + '<div class="nv-sec2">' + kv("clock", it.appt ? "nv.k.when" : "nv.tm.due_k", it.date ? C.whenIso(it.date, t.time) : tw("nv.d.none")) + (t.repeat ? kv("repeat", "nv.k.repeat", C.repHuman(t.repeat)) : "") + (t.location ? kv("map-pin", "nv.ap.where", t.location) : "") + "</div>"
        + (t.notes ? '<div class="nv-sec2"><div class="nv-res">' + esc(t.notes) + "</div>" + C.noteLinks(t) + "</div>" : "") + (it.appt ? "" : C.subsHtml(t))
        + replyBox(it.id, tw("nv.tm.ask")) + (done ? "" : '<div class="nv-sec2"><div class="nv-acts">' + btn("my-back", it.id, "undo-2", "nv.tm.hand_back", "sm") + "</div></div>") + log(t, S.my.names, S.my.me);
      return h;
    }
    function mineTags(it) {
      var t = it.raw || {};
      if (t.given) return '<span class="nv-tg' + (t.fresh ? " n" : "") + '">' + esc(tw(t.fresh ? "nv.tm.fresh" : "nv.tm.given")) + "</span>";
      return t.private ? '<span class="nv-tg">' + ic("lock") + esc(tw("nv.tm.private")) + "</span>" : "";
    }
    // Under a row that is being done or stuck: its two buttons.
    function mineBtns(it, st) {
      return '<div class="nv-two">' + btn("check", it.id, "check", "nv.a.done", "okb") + (st === "doing" ? btn("my-stuck", it.id, "hand", "nv.tm.stuck", "stb") : btn("my-start", it.id, "play", "nv.tm.go_on")) + "</div>";
    }
    function whySheet(sh) {
      var stuck = sh.to === "stuck";
      return C.sheetFrame(tw(stuck ? "nv.tm.stuck_q" : "nv.tm.hand_back"), '<form class="nv-sheet-b" data-twhy="' + esc(sh.id) + '"><textarea class="nv-ta" name="why" required maxlength="1000" placeholder="' + esc(tw(stuck ? "nv.tm.stuck_ph" : "nv.tm.back_ph")) + '" aria-label="' + esc(tw(stuck ? "nv.tm.stuck_q" : "nv.tm.back_ph")) + '"></textarea>'
        + '<div class="nv-acts end"><button type="button" class="nv-btn ghost" data-act="sheetclose">' + esc(tw("nv.cancel")) + '</button><button type="submit" class="nv-btn ' + (stuck ? "pri" : "danger") + '">' + esc(tw(stuck ? "nv.tm.stuck_go" : "nv.tm.hand_back")) + "</button></div></form>");
    }

    // ---- choosing people ----
    // For the form: any number, each gets a task of its own. For a task: the one it goes to.
    function givable() { return B().give.map(function (g) { return g.id; }); }
    function picked(f) {
      return '<div class="nv-pick2">' + (f.people || []).map(function (id) {
        return '<span class="nv-pk">' + face(id, 30) + esc(nameOf(id)) + '<button type="button" data-act="tm-drop" data-id="' + esc(id) + '" aria-label="' + esc(tw("nv.tm.drop", { n: nameOf(id) })) + '">' + ic("x") + "</button></span>";
      }).join("") + '<button type="button" class="nv-addp" data-act="tm-people" data-id="new">' + ic("plus") + esc(tw((f.people || []).length ? "nv.tm.add_more" : "nv.tm.choose")) + "</button></div>";
    }
    function peopleSheet(sh) {
      var one = sh.id !== "new", it = one ? C.find(sh.id) : null, s = (sh.q || "").toLowerCase(), cur = one ? [] : C.S().form.people || [];
      var L = givable().filter(function (id) { return !it || id !== it.pid; }).sort(function (a, b) { return nameOf(a).localeCompare(nameOf(b)); });
      var many = L.length > 8;
      var rows = L.filter(function (id) { return !s || nameOf(id).toLowerCase().indexOf(s) >= 0; }).map(function (id) {
        var on = cur.indexOf(id) >= 0;
        return '<button type="button" class="nv-mi" data-act="' + (one ? "tm-move" : "tm-pick") + '" data-id="' + esc(sh.id) + '" data-v="' + esc(id) + '"' + (one ? "" : ' role="checkbox" aria-checked="' + on + '"') + ">" + face(id, 32) + '<span class="nv-lbl">' + esc(nameOf(id)) + "</span>" + (on ? ic("check", "c-ok") : "") + "</button>";
      }).join("");
      return C.sheetFrame(tw(one ? "nv.tm.reperson" : "nv.tm.choose"), '<div class="nv-sheet-b">'
        + (many ? '<div class="nv-search nv-nlq">' + ic("search") + '<input type="search" data-tpq="1" autocomplete="off" placeholder="' + esc(tw("nv.tm.find")) + '" aria-label="' + esc(tw("nv.tm.find")) + '" value="' + esc(sh.q || "") + '"></div>' : "")
        + '<div class="nv-tpl">' + (rows || '<div class="nv-empty">' + esc(tw("nv.tm.nobody")) + "</div>") + "</div>"
        + (one ? "" : '<div class="nv-acts end"><button type="button" class="nv-btn pri" data-act="sheetclose">' + esc(tw("nv.tm.pick_ok")) + "</button></div>") + "</div>");
    }

    // ---- buttons ----
    function post(op, r, more) { return C.postJSON("/team-tasks/" + op, Object.assign({ person: r.pid, id: r.raw.id }, more || {})); }
    // A task that left this person (moved, taken back) closes what shows it.
    function leave() { var S = C.S(); S.sel = null; if (S.phone.screen === "detail") S.phone = S.phone.from ? { screen: "list", list: S.phone.from } : { screen: "home" }; }
    async function act(a, id, el) {
      var S = C.S(), r = id && id !== "new" ? C.find(id) : null, f = S.form;
      switch (a) {
        case "tm-chip": S.tg = el.dataset.v; return C.render();
        case "tm-people": C.keepFormText(); S.sheet = { kind: "people", id: "new" }; return C.renderLayer();
        case "tm-pick": { var p = (f.people || []).slice(), i = p.indexOf(el.dataset.v); if (i >= 0) p.splice(i, 1); else p.push(el.dataset.v); f.people = p; f.err = ""; return C.renderLayer(); }
        case "tm-drop": C.keepFormText(); f.people = (f.people || []).filter(function (x) { return x !== id; }); return C.renderLayer();
        case "tm-to": S.sheet = { kind: "people", id: id }; return C.renderLayer();
        case "tm-move": { S.sheet = null; var to = el.dataset.v; leave(); return C.act(post("move", r, { to: to }), tw("nv.tm.ok_moved", { n: nameOf(to) })); }
        case "tm-again": return C.act(post("again", r), tw("nv.tm.ok_given", { n: nameOf(r.pid) }));
        case "tm-check": case "tm-uncheck": S.sheet = null; return C.act(post(a.slice(3), r, { date: r.raw.repeat ? r.date : "" }), tw(a === "tm-check" ? "nv.ok.done" : "nv.ok.undone", { t: r.title }), function () { return post(a === "tm-check" ? "uncheck" : "check", r, { date: r.raw.repeat ? r.date : "" }); });
        case "tm-del": S.sheet = null; leave(); return C.later(id, tw("nv.tm.ok_taken"), function () { return post("delete", r); });
        case "my-start": return C.act(C.mine({ __url: "/me/tasks/state", id: r.raw.id, state: "doing" }), "");
        case "my-stuck": case "my-back": S.sheet = { kind: "why", id: id, to: a.slice(3) }; C.renderLayer(); setTimeout(function () { var w = S.root.querySelector("[data-twhy] textarea"); if (w) w.focus(); }, 0); return;
      }
    }
    // A new date or repeat from the shared pickers.
    function repick(r, patch) {
      var t = r.raw, body = {};
      if ("date" in patch) { body.date = patch.date; body.time = patch.date ? patch.time || "" : ""; }
      if ("rule" in patch) body.repeat = patch.rule;
      C.S().sheet = null;
      return C.act(post("update", r, body), tw("nv.saved"), r.state === "back" ? null : function () { return post("update", r, { date: t.date || null, time: t.time || "", repeat: t.repeat || null }); });
    }
    function change(el) {
      var id = el.dataset.ttitle || el.dataset.tnotes, r = C.find(id), v = el.value.trim();
      if (!r || (el.dataset.ttitle && !v)) return;
      return C.act(post("update", r, el.dataset.ttitle ? { title: v } : { notes: el.value }), tw("nv.saved"));
    }
    async function submit(form) {
      var S = C.S();
      if (form.dataset.treply) {
        var inp = form.querySelector("input"), text = inp.value.trim(), r = C.find(form.dataset.treply);
        if (!text || !r) { inp.focus(); return; }
        return C.act(r.src === "team" ? post("reply", r, { text: text }) : C.mine({ __url: "/me/tasks/reply", id: r.raw.id, text: text }), tw("nv.tm.ok_reply"));
      }
      var it = C.find(form.dataset.twhy), why = form.querySelector("textarea").value.trim(), to = S.sheet && S.sheet.to;
      if (!it || !why) return;
      S.sheet = null;
      if (to === "back") { leave(); return C.act(C.mine({ __url: "/me/tasks/back", id: it.raw.id, text: why }), tw("nv.tm.ok_back")); }
      return C.act(C.mine({ __url: "/me/tasks/state", id: it.raw.id, state: "stuck", why: why }), tw("nv.tm.ok_stuck"));
    }

    return { face: face, nameOf: nameOf, view: view, home: home, side: side, title: title, known: known, detail: detail, menu: menu, mine: mine, mineTags: mineTags, mineBtns: mineBtns,
      stateOf: function (it) { return stateOf(it, C.today()); }, picked: picked, givable: givable, peopleSheet: peopleSheet, whySheet: whySheet, act: act, repick: repick, change: change, submit: submit };
  }

  window.JavisTasksTeam = { create: create, _model: model };
})();
