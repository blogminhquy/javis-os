/* tasks.js - the Tasks page ("Nhiệm vụ", 0.422.0). Spec: docs/dev/2026-10-nhiem-vu-spec.md.
 *
 * One page replaces the old Kanban and Recurring work pages. Phase 1 draws the "Javis does" tab from data
 * the server already keeps: Kanban jobs, reminders, loops and page watches, plus incidents for the
 * "Run errors" list. Everything is merged in the browser by pure functions (`model`, tested under node);
 * `mount(el)` fetches, draws and wires the actions.
 *
 * Desktop: a sticky left column (smart lists, assistants) and the list on the right, a drawer for details.
 * Phone: TickTick style drill-down (home with the lists, a list screen, a detail screen), only the tab row sticks.
 *
 * 2026-12-31: a third tab "Of the team" (tasks-team.js, server/member_tasks.py), for the owner and whoever is in charge
 * of people. The same page serves an account that is not the owner (`S.mem`): its own list ("Mine", GET /me/tasks), its
 * own background work (member-background.js) instead of the owner's Javis tab, and the third tab when it sees people.
 */
(function () {
  "use strict";

  // ---------- small helpers ----------
  function tw(key, vars) {
    var s = (typeof window !== "undefined" && window.t) ? window.t(key, vars) : key;
    if (vars) s = String(s).replace(/\{(\w+)\}/g, function (m, k) { return Object.prototype.hasOwnProperty.call(vars, k) ? String(vars[k]) : m; });
    return s;
  }
  function esc(t) {
    return String(t == null ? "" : t).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; });
  }
  function ic(name, cls) { return (typeof window !== "undefined" && window.ic) ? window.ic(name, cls ? { cls: cls } : undefined) : ""; }
  var pad2 = function (n) { return String(n).padStart(2, "0"); };
  function isoOf(d) { return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()); }
  function hmOf(d) { return pad2(d.getHours()) + ":" + pad2(d.getMinutes()); }
  function addDays(iso, n) { var d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return isoOf(d); }
  function LOC() { return (typeof window !== "undefined" && window.JavisI18n && window.JavisI18n.locale && window.JavisI18n.locale()) || "vi-VN"; }

  // ---------- model: merge the sources into items, recurring jobs and failures (pure) ----------
  var CORE = "javis-core";   // Javis Core's slug in GET /agents (server/javis_core.py SLUG)
  var FIN = { done: 1, cancel: 1 };

  function agentOf(card) {
    var m = card && card.metadata, a = m && m.agent;
    if (a && a.slug) return a.slug;
    var k = String((card && card.idempotency_key) || "");
    var mm = k.match(/^agent:([^:]+):/);
    return mm ? mm[1] : CORE;
  }
  // 0.429.0: a job a chatbot made belongs to the bot's assistant, or to the bot itself when that assistant is not in
  // this brain. src.bots is GET /tasks/bots ({bots, jobs: {"r:<id>"|"l:<slug>"|"k:<id>": bot id}}).
  // a reminder or loop made in a partner chat names that assistant (`agent`) and belongs to it.
  function botWho(src) {
    var B = src.bots || {}, bots = {}, known = {}, jobs = B.jobs || {};
    (B.bots || []).forEach(function (b) { bots[b.id] = b; });
    (src.agents || []).forEach(function (a) { known[a.slug] = 1; });
    return function (key, createdBy, agent) {
      if (agent && known[agent]) return agent;
      var cb = String(createdBy || ""), b = bots[jobs[key] || (cb.indexOf("bot:") === 0 ? cb.slice(4) : "")];
      if (!b) return CORE;
      return b.agent && known[b.agent] ? b.agent : "bot:" + b.id;
    };
  }
  function kanbanState(c, now) {
    var s = c.status;
    if (s === "running") return "run";
    if (s === "review") return "ask";
    if (s === "blocked") {
      var k = c.block_kind || "";
      if (k === "needs_input" || k === "capability" || k === "acceptance_failed" || k === "handover") return "ask";
      if (k === "cancelled") return "cancel";
      return "calm";
    }
    if (s === "done") return "done";
    if (s === "cancelled" || s === "archived") return "cancel";
    if (c.not_before && c.not_before > now) return "sched";
    return "queue";
  }
  function stamp(sec) {
    if (!sec) return { date: null, time: "" };
    var d = new Date(sec * 1000);
    return { date: isoOf(d), time: hmOf(d) };
  }
  function everyMin(m) {
    m = Number(m || 0);
    if (!m) return "";
    if (m % 1440 === 0) return m === 1440 ? tw("nv.rep.daily") : tw("nv.rep.every_days", { n: m / 1440 });
    if (m % 60 === 0) return m === 60 ? tw("nv.rep.hourly") : tw("nv.rep.every_hours", { n: m / 60 });
    return tw("nv.rep.every_min", { n: m });
  }
  function repText(r) {
    if (r.cron_human) return r.cron_human;
    return everyMin(r.repeat_min);
  }

  // sources: {kanban, viec, rems, watch, incidents, loopLog}. Returns {items, recurring, fails, log, ask, orch, waiting}.
  function model(src, nowSec) {
    var now = nowSec || Math.floor(Date.now() / 1000);
    var today = isoOf(new Date(now * 1000));
    var items = [], recurring = [], fails = [], log = [];
    var kb = src.kanban || {}, ops = kb.operations || {}, whoOf = botWho(src);
    var seen = {};
    ["active", "attention", "queue", "handled", "history"].forEach(function (k) {
      (ops[k] || []).forEach(function (c) {
        if (!c || seen[c.id]) return;
        seen[c.id] = 1;
        var st = kanbanState(c, now);
        // Finished: the day it finished. Open with a start time (not_before): that time, so one held past its time is overdue.
        var when = st === "done" || st === "cancel" ? (c.updated_at || c.created_at) : (c.not_before || 0);
        var ts = stamp(when);
        var md = c.metadata || {};
        var it = {
          id: "k:" + c.id, src: "kanban", ref: c.id, title: c.title || c.intent || "", desc: c.intent || "",
          who: agentOf(c) === CORE ? whoOf("k:" + c.id, c.created_by) : agentOf(c), st: st, date: ts.date || (FIN[st] ? null : today), time: ts.time, rep: "",
          result: c.result || "", reason: c.block_reason || "", blockKind: c.block_kind || "", status: c.status,
          // A queued job of an account that may not start it now: why it waits (server words, already translated).
          held: st === "queue" || st === "sched" ? String(c.held || "") : "",
          needsApproval: !!c.needs_approval, unverified: (c.status === "done" || c.status === "review") && String(md.acceptance_check || "") === "unverified",
          took: Number(md.run_seconds || 0), at: when || c.created_at || 0, raw: c
        };
        items.push(it);
        if (st === "done" || st === "cancel") log.push({ at: it.at, title: it.title, text: it.result, who: it.who, ok: st === "done", ref: it.id });
        if (st === "calm" && (c.block_kind === "transient" || c.block_kind === "limit")) {
          fails.push({ id: "kf:" + c.id, ref: it.id, title: it.title, at: c.updated_at || now, why: c.block_reason || "", open: true, self: true });
        }
      });
    });
    var brains = (src.viec && src.viec.brains) || [];
    var brainPath = src.brain || "";
    var mine = brains.filter(function (b) { return !brainPath || b.path === brainPath || b.name === brainPath || (brainPath === "brain" && b.is_default); });
    if (!mine.length && brains.length) mine = brains.filter(function (b) { return b.is_default; });
    mine.forEach(function (b) {
      (b.reminders || []).forEach(function (r) {
        var rep = repText(r), paused = r.status === "paused", ts = stamp(r.due_at);
        var title = r.label || r.text || "";
        var mode = r.mode === "notify" ? "remind" : "do", rwho = whoOf("r:" + r.id, r.created_by, r.agent);
        if (rep) {
          // Issue 1480: runs skipped because an earlier one was late or long show next to the schedule.
          var sc = rep + (Number(r.missed_total) > 0 ? " · " + tw("nv.rep.missed", { n: Number(r.missed_total) }) : "");
          recurring.push({ id: "r:" + r.id, src: "reminder", ref: r.id, title: title, who: rwho, sc: sc, next: r.due_at || 0,
            on: !paused, running: !!r.running, mode: mode, raw: r });
        }
        if (paused) return;
        items.push({ id: "r:" + r.id, src: "reminder", ref: r.id, title: title, desc: r.text || "", who: rwho,
          st: r.running ? "run" : "sched", date: ts.date, time: ts.time, rep: rep, mode: mode,
          result: r.result || "", reason: r.error || "", at: r.due_at || 0, raw: r });
      });
      (b.loops || []).forEach(function (lp) {
        var paused = !!lp.auto_paused_reason, lwho = whoOf("l:" + lp.slug, "", lp.agent);
        recurring.push({ id: "l:" + lp.slug, src: "loop", ref: lp.slug, title: lp.name || lp.slug, who: lwho,
          sc: everyMin(lp.interval_min), next: lp.next_run || 0, on: !!lp.enabled && !paused,
          running: !!lp.running, mode: "do", raw: lp });
        if (lp.enabled && lp.next_run && !paused) {
          var t2 = stamp(lp.next_run);
          items.push({ id: "l:" + lp.slug, src: "loop", ref: lp.slug, title: lp.name || lp.slug, desc: "", who: lwho,
            st: lp.running ? "run" : "sched", date: t2.date, time: t2.time, rep: everyMin(lp.interval_min),
            mode: "do", result: lp.last_summary || "", reason: "", at: lp.next_run, raw: lp });
        }
        if (paused || Number(lp.fail_streak || 0) >= 2) {
          fails.push({ id: "lf:" + lp.slug, ref: "l:" + lp.slug, title: lp.name || lp.slug, at: lp.last_run || now,
            why: lp.auto_paused_reason || lp.last_status || "", open: true, self: !paused });
        }
      });
    });
    var hist = (src.rems && src.rems.history) || [];
    hist.forEach(function (r) {
      if (r.status !== "done" && r.status !== "failed") return;
      var ts = stamp(r.fired_at);
      var title = r.label || r.text || "", hwho = whoOf("r:" + r.id, r.created_by, r.agent);
      if (r.status === "done") {
        items.push({ id: "rh:" + r.id, src: "reminder", ref: r.id, title: title, desc: r.text || "", who: hwho, st: "done",
          date: ts.date, time: ts.time, rep: "", mode: r.mode === "notify" ? "remind" : "do", result: r.result || "", reason: "",
          at: r.fired_at || 0, raw: r });
      }
      log.push({ at: r.fired_at || 0, title: title, text: r.result || r.error || "", who: hwho, ok: r.status === "done", ref: "rh:" + r.id });
      if (r.status === "failed") fails.push({ id: "rf:" + r.id, ref: "rh:" + r.id, title: title, at: r.fired_at || now, why: r.error || "", open: false });
    });
    ((src.watch && src.watch.watches) || []).forEach(function (w) {
      var on = w.status !== "paused";
      recurring.push({ id: "w:" + w.id, src: "watch", ref: w.id, title: w.title || w.url || "", who: CORE,
        sc: everyMin(w.interval_min), next: w.next_at || 0, on: on, running: false, mode: "do", raw: w });
      if (Number(w.fail_streak || 0) > 0) fails.push({ id: "wf:" + w.id, ref: "w:" + w.id, title: w.title || w.url || "", at: w.last_at || now, why: w.last_error || "", open: true, self: true });
    });
    ((src.incidents && src.incidents.incidents) || []).forEach(function (inc) {
      if (brainPath && inc.brain && inc.brain !== brainPath && !String(brainPath).endsWith(String(inc.brain))) return;
      var open = inc.status !== "resolved";
      fails.push({ id: "i:" + inc.id, ref: "", inc: inc.id, title: inc.title || inc.source || "", at: inc.last_at || inc.at || now,
        why: inc.message || inc.error || "", open: open, needYou: inc.status === "needs_you" });
    });
    ((src.loopLog && src.loopLog.entries) || []).forEach(function (e) {
      var m = String(e).match(/^##\s*\[([^\]]+)\]\s*([^\n]*)\n?([\s\S]*)$/);
      if (m) log.push({ at: 0, when: m[1], title: m[2], text: m[3].trim(), who: whoOf("l:" + m[2].split(" \u00b7 ")[0].trim()), ok: !/l\u1ed7i|error/i.test(m[2]), ref: "" });
    });
    // Overdue: a job that should have started before today and has not.
    items.forEach(function (it) { it.over = !FIN[it.st] && it.st !== "run" && !!it.date && it.date < today; });
    fails.sort(function (a, b) { return b.at - a.at; });
    log.sort(function (a, b) { return (b.at || 0) - (a.at || 0); });
    var ask = items.filter(function (i) { return i.st === "ask"; });
    var orch = kb.orchestration || "off";
    var waiting = items.filter(function (i) { return i.src === "kanban" && i.st === "queue"; }).length;
    return { items: items, recurring: recurring, fails: fails, log: log, ask: ask, orch: orch, waiting: waiting, today: today, now: now };
  }

  // Which list an item belongs to, by list id (pure).
  function inList(it, list, today) {
    if (list === "all") return !FIN[it.st];
    if (list === "nodate") return !FIN[it.st] && !it.date;
    if (list.indexOf("proj:") === 0) return (it.tags || (it.proj ? [it.proj] : [])).indexOf(list.slice(5)) >= 0 && !FIN[it.st];
    if (list === "today") return it.date === today;
    if (list === "week") return !FIN[it.st] && !!it.date && it.date > today && it.date <= addDays(today, 8);
    if (list === "over") return !!it.over;
    if (list === "done") return FIN[it.st] && it.st === "done";
    if (list.indexOf("who:") === 0) return it.who === list.slice(4) && !FIN[it.st];
    return false;
  }
  function byTime(a, b) {
    var ka = (a.date || "9999") + (a.time || "99"), kb = (b.date || "9999") + (b.time || "99");
    return ka < kb ? -1 : ka > kb ? 1 : 0;
  }
  // Recurring jobs on the user's day timeline: by next run, switched off last.
  function byTimeline(list) {
    return list.slice().sort(function (a, b) {
      var ka = (a.on ? "a" : "z") + String(a.next || 9e12).padStart(14, "0"), kb = (b.on ? "a" : "z") + String(b.next || 9e12).padStart(14, "0");
      return ka < kb ? -1 : ka > kb ? 1 : 0;
    });
  }
  // How a Javis job is scheduled on the server from the repeat picker (pure): a cron where cron can say it,
  // otherwise a fixed step (repeat_min) from a start time. rule = {unit: min|hour|day|week|month|year, n, days}.
  function javisSchedule(rule, date, time) {
    var hm = String(time || "08:00").split(":"), h = Number(hm[0]) || 0, m = Number(hm[1]) || 0;
    var at = (date || isoOf(new Date())) + "T" + pad2(h) + ":" + pad2(m);
    if (!rule) return { at: at };
    var n = Math.max(1, rule.n || 1), d = new Date((date || isoOf(new Date())) + "T12:00:00");
    if (rule.unit === "min") return { repeat_min: n, at: at };
    if (rule.unit === "hour") return { repeat_min: n * 60, at: at };
    if (rule.unit === "day") return n === 1 ? { cron: m + " " + h + " * * *" } : { repeat_min: n * 1440, at: at };
    if (rule.unit === "week") {
      var days = rule.days && rule.days.length ? rule.days.slice().sort() : [d.getDay()];
      return n === 1 ? { cron: m + " " + h + " * * " + days.join(",") } : { repeat_min: n * 7 * 1440, at: at };
    }
    if (rule.unit === "month") return { cron: m + " " + h + " " + d.getDate() + " " + (n === 1 ? "*" : "*/" + n) + " *" };
    if (rule.unit === "year") return { cron: m + " " + h + " " + d.getDate() + " " + (d.getMonth() + 1) + " *" };
    return { at: at };
  }
  // A cron expression from the simple repeat choice of the add form (pure).
  function cronFor(rep, date, time) {
    var hm = String(time || "08:00").split(":"), h = Number(hm[0]) || 0, m = Number(hm[1]) || 0;
    var d = date ? new Date(date + "T12:00:00") : new Date();
    if (rep === "daily") return m + " " + h + " * * *";
    if (rep === "weekdays") return m + " " + h + " * * 1-5";
    if (rep === "weekly") return m + " " + h + " * * " + d.getDay();
    if (rep === "monthly") return m + " " + h + " " + d.getDate() + " * *";
    return "";
  }

  // ---------- the owner's own tasks (tab "Mine", 0.423.0) ----------
  function dayNum(iso) { return Math.round(new Date(iso + "T12:00:00Z").getTime() / 86400000); }
  function wdOf(iso) { return new Date(iso + "T12:00:00Z").getUTCDay(); }
  // Whether a repeat rule {unit, n, days} anchored on `start` falls on day `iso` (pure).
  function occursOn(rep, start, iso) {
    if (!rep || !start || iso < start) return false;
    var n = Math.max(1, rep.n || 1), d0 = dayNum(start), d = dayNum(iso);
    if (rep.unit === "day") return (d - d0) % n === 0;
    if (rep.unit === "week") {
      var days = rep.days && rep.days.length ? rep.days : [wdOf(start)];
      if (days.indexOf(wdOf(iso)) < 0) return false;
      var w0 = Math.floor((d0 + 3) / 7), w = Math.floor((d + 3) / 7);   // weeks start on Monday
      return (w - w0) % n === 0;
    }
    var s = start.split("-").map(Number), x = iso.split("-").map(Number);
    // A day that a month does not have (the 31st, Feb 29) falls on that month's last day.
    var last = new Date(Date.UTC(x[0], x[1], 0)).getUTCDate(), dayOk = s[2] === x[2] || (s[2] > last && x[2] === last);
    if (rep.unit === "month") return dayOk && ((x[0] - s[0]) * 12 + (x[1] - s[1])) % n === 0;
    if (rep.unit === "year") return s[1] === x[1] && dayOk && (x[0] - s[0]) % n === 0;
    return false;
  }
  function nextOcc(rep, start, from) {
    for (var i = 0, d = from < start ? start : from; i < 800; i++, d = addDays(d, 1)) if (occursOn(rep, start, d)) return d;
    return null;
  }
  // The latest occurrence before `today`, or null (pure).
  function prevOcc(rep, start, today) {
    for (var i = 0, d = addDays(today, -1); i < 800 && d >= start; i++, d = addDays(d, -1)) if (occursOn(rep, start, d)) return d;
    return null;
  }
  // Literal keys (the i18n test reads them from the source): weekday short names 0 = Sunday, and repeat units.
  var WD_KEYS = ["nv.wd.sun", "nv.wd.mon", "nv.wd.tue", "nv.wd.wed", "nv.wd.thu", "nv.wd.fri", "nv.wd.sat"];
  var RP_KEYS = { min: "nv.rp.u_min", hour: "nv.rp.u_hour", day: "nv.rp.u_day", week: "nv.rp.u_week", month: "nv.rp.u_month", year: "nv.rp.u_year" };
  function repHuman(rep, time) {
    if (!rep) return "";
    var n = rep.n || 1, at = time ? " " + tw("nv.rep.at", { t: time }) : "", s;
    if (rep.unit === "day") s = n === 1 ? tw("nv.rep.daily") : tw("nv.rep.every_days", { n: n });
    else if (rep.unit === "week") {
      var names = (rep.days || []).slice().sort(function (a, b) { return ((a + 6) % 7) - ((b + 6) % 7); }).map(function (d) { return tw(WD_KEYS[d]); });
      s = (n === 1 ? tw("nv.rep.weekly") : tw("nv.rep.every_weeks", { n: n })) + (names.length ? " (" + names.join(", ") + ")" : "");
    } else if (rep.unit === "month") s = n === 1 ? tw("nv.rep.monthly") : tw("nv.rep.every_months", { n: n });
    else s = n === 1 ? tw("nv.rep.yearly") : tw("nv.rep.every_years", { n: n });
    return s + at;
  }
  // Items for the "Mine" tab from GET /my-tasks (pure). A repeating task gives its next occurrence from today,
  // plus its latest missed occurrence (overdue, tickable) when that one was not done.
  // An appointment on `date` from `time` to `end`: "past" once it ended, "live" while it runs, else "todo" (pure).
  function apptState(date, time, end, today, nowHM) {
    if (!date || date < today) return date ? "past" : "todo";
    if (date > today) return "todo";
    if (end && nowHM >= end) return "past";
    if (time && nowHM >= time) return "live";
    return "todo";
  }
  // 0.463.0: a task's tags (several allowed; a store from before keeps one `project`), its subtasks in the order
  // they are drawn (open ones first, ticked ones sink to the bottom, each keeps its stored index), and the links in
  // its notes ([[note]] to the brain, plain https:// links). All pure.
  function tagsOf(t) {
    if (t && Array.isArray(t.tags)) return t.tags.filter(function (x, i, a) { return x && a.indexOf(x) === i; });
    return t && t.project ? [t.project] : [];
  }
  function subOrder(subs) {
    var L = (subs || []).map(function (x, i) { return i; });
    return L.filter(function (i) { return !subs[i].done; }).concat(L.filter(function (i) { return subs[i].done; }));
  }
  function linksIn(text) {
    var out = [], seen = {}, s = String(text || ""), m;
    var WL = /\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]+))?\]\]/g, URL = /https?:\/\/[^\s<>"'\])]+/g;
    while ((m = WL.exec(s))) {
      var tg = m[1].trim(); if (!tg || seen["w:" + tg]) continue; seen["w:" + tg] = 1;
      out.push({ wiki: true, target: tg, label: (m[2] || "").trim() || tg.split("/").pop().replace(/\.md$/i, "") });
    }
    while ((m = URL.exec(s))) {
      var u = m[0].replace(/[.,;:!?]+$/, ""); if (seen["u:" + u]) continue; seen["u:" + u] = 1;
      out.push({ wiki: false, url: u, label: u.replace(/^https?:\/\/(www\.)?/, "").slice(0, 40) });
    }
    return out;
  }
  function mineModel(store, today, nowHM) {
    var items = [], recurring = [], hm = nowHM || "00:00";
    var start = function (t) { return t.date || (t.created_at ? isoOf(new Date(t.created_at * 1000)) : today); };
    ((store && store.tasks) || []).forEach(function (t) {
      var base = { src: "mine", ref: t.id, title: t.title, desc: t.notes || "", who: "me", proj: tagsOf(t)[0] || "", tags: tagsOf(t), time: t.time || "",
        kind: t.kind || "task", fromJavis: !!t.from_javis, raw: t, end: t.end || "" };
      if (t.kind === "appt") {
        // Appointments are not ticked: they turn "past" on their own once their time is over.
        // A time skipped on purpose ("Skip this time") is not shown; the next one is.
        var skA = t.skip_dates || {}, nextA = function (from) { var d = nextOcc(t.repeat, start(t), from); for (var g = 0; d && skA[d] && g < 50; g++) d = nextOcc(t.repeat, start(t), addDays(d, 1)); return d; };
        var first = t.repeat ? nextA(today) : t.date;
        var occs = [first];
        if (t.repeat && first === today && apptState(today, t.time, t.end, today, hm) === "past") occs.push(nextA(addDays(today, 1)));
        occs.forEach(function (d, i) {
          if (!d) return;
          var as = apptState(d, t.time, t.end, today, hm);
          items.push(Object.assign({}, base, { id: i || !t.repeat ? (i ? "mn:" + t.id + ":" + d : "m:" + t.id) : (d === today ? "m:" + t.id : "mn:" + t.id + ":" + d),
            date: d, st: as === "past" ? "done" : "todo", live: as === "live", appt: true, rep: t.repeat ? repHuman(t.repeat) : "", occ: d, over: false }));
        });
        if (t.repeat) recurring.push(Object.assign({}, base, { id: "m:" + t.id, sc: repHuman(t.repeat, t.time), nextDate: first, on: true, appt: true, habit: false }));
        return;
      }
      if (!t.repeat) {
        var done = t.status === "done";
        items.push(Object.assign({}, base, { id: "m:" + t.id, date: t.date || null, st: done ? "done" : t.status === "cancelled" ? "cancel" : "todo",
          doneAt: t.done_at || 0, over: !done && !!t.date && t.date < today && t.kind !== "appt" }));
        return;
      }
      var st0 = start(t), dd = t.done_dates || {};
      var next = nextOcc(t.repeat, st0, today), skd = t.skip_dates || {};
      for (var sg = 0; next && skd[next] && !dd[next] && sg < 50; sg++) next = nextOcc(t.repeat, st0, addDays(next, 1));
      recurring.push(Object.assign({}, base, { id: "m:" + t.id, sc: repHuman(t.repeat, t.time), nextDate: next, on: true,
        habit: !!(t.habit && !t.habit.off), doneToday: !!dd[today], sched: occursOn(t.repeat, st0, today) }));
      // Today's occurrence keeps the task's own id (its row ticks today); a later one gets its own id with its date.
      if (next) items.push(Object.assign({}, base, { id: next === today ? "m:" + t.id : "mn:" + t.id + ":" + next, date: next, st: next === today && dd[today] ? "done" : "todo",
        rep: repHuman(t.repeat), occ: next, over: false }));
      var miss = prevOcc(t.repeat, st0, today);
      if (miss && !dd[miss] && !(t.skip_dates || {})[miss] && t.kind !== "appt") items.push(Object.assign({}, base, { id: "mo:" + t.id + ":" + miss, date: miss, st: "todo",
        rep: repHuman(t.repeat), occ: miss, over: true }));
      Object.keys(dd).forEach(function (d) {
        if (d !== today) items.push(Object.assign({}, base, { id: "md:" + t.id + ":" + d, date: d, st: "done", rep: repHuman(t.repeat), occ: d, doneAt: dd[d].at || 0, over: false }));
      });
    });
    // 0.427.0: read-only events from a connected Google Calendar sit next to the appointments.
    ((store && store.gcal) || []).forEach(function (e) {
      var c = calWhen(e);
      if (!c.date) return;
      var as = apptState(c.date, c.time, c.end, today, hm);
      items.push({ id: "g:" + e.id, src: "gcal", ref: e.id, title: e.title, desc: "", who: "me", proj: "", time: c.time, end: c.end, kind: "appt",
        raw: { location: e.location || "", link: e.link || "", source: e.source || "", all_day: !!e.all_day }, appt: true, gcal: true,
        date: c.date, st: as === "past" ? "done" : "todo", live: as === "live", rep: "", occ: c.date, over: false });
    });
    return { items: items, recurring: recurring };
  }
  // Local date and times of a calendar event: an all-day one has no time, a timed one is read in the browser's zone.
  function calWhen(e) {
    if (e.all_day || /^\d{4}-\d{2}-\d{2}$/.test(e.start || "")) return { date: String(e.start || "").slice(0, 10), time: "", end: "" };
    var a = new Date(e.start), b = e.end ? new Date(e.end) : null;
    if (isNaN(a)) return { date: "", time: "", end: "" };
    var endHm = b && !isNaN(b) ? (isoOf(b) === isoOf(a) ? hmOf(b) : "23:59") : "";
    return { date: isoOf(a), time: hmOf(a), end: endHm };
  }

  // ---------- habits (0.424.0) ----------
  // A habit is a repeating task of mine with `habit` set. Only SCHEDULED days count: a day the repeat does not fall
  // on is a rest day (no freeze, no break, no count). One missed session freezes the streak; a second missed
  // session in a row loses it; doing the next session thaws it. Weekly once is then counted by weeks, monthly by months.
  function habitOn(t) { return !!(t && t.repeat && t.habit && !t.habit.off); }
  function habitCalc(t, today) {
    if (!t || !t.repeat || !t.habit) return null;
    var anchor = t.date || t.habit.start || today, from = t.habit.start && t.habit.start > anchor ? t.habit.start : anchor;
    var dd = t.done_dates || {}, days = {}, cur = 0, best = 0, miss = 0, prev = null;
    for (var i = 0, d = from; i < 1500 && d <= today; i++, d = addDays(d, 1)) {
      if (!occursOn(t.repeat, anchor, d)) { days[d] = "r"; continue; }
      if (d === today && !dd[d]) { days[d] = "todo"; break; }
      if (dd[d]) { cur++; miss = 0; days[d] = "f"; }
      else if (++miss === 1) days[d] = "i";
      else { days[d] = "x"; if (prev && days[prev] === "i") days[prev] = "x"; cur = 0; }
      if (cur > best) best = cur;
      prev = d;
    }
    var rest = days[today] === "r", last = prev && prev !== today ? prev : null;
    return { cur: cur, best: best, days: days, rest: rest, last: last, next: nextOcc(t.repeat, anchor, addDays(today, 1)), anchor: anchor,
      frozen: !!(last && days[last] === "i" && (days[today] === "todo" || rest)), doneToday: days[today] === "f", by: dd };
  }
  // The time of day the owner usually ticks it (median of the last 30 ticks), "" when there are fewer than 3.
  function usualTime(t) {
    var ats = Object.keys(t.done_dates || {}).sort().slice(-30).map(function (k) { return Number((t.done_dates[k] || {}).at || 0); })
      .filter(function (x) { return x > 0; }).map(function (x) { var d = new Date(x * 1000); return d.getHours() * 60 + d.getMinutes(); }).sort(function (a, b) { return a - b; });
    if (ats.length < 3) return "";
    var m = ats[Math.floor(ats.length / 2)];
    return pad2(Math.floor(m / 60)) + ":" + pad2(m % 60);
  }
  var MILES = [7, 14, 30, 50, 100, 200, 365, 500, 1000];
  // The head of the Habits list: today x/y, frozen, longest streak, this week's rate, and the mascot's lines (pure).
  function habitStats(tasks, today) {
    var H = (tasks || []).filter(habitOn), wd = (new Date(today + "T12:00:00").getDay() + 6) % 7, mon = addDays(today, -wd);
    var due = 0, done = 0, ice = 0, wkDone = 0, wkAll = 0, top = null, rest = [];
    H.forEach(function (t) {
      var k = habitCalc(t, today);
      if (k.rest && !k.frozen) rest.push(t);
      if (!k.rest) due++;
      if (k.doneToday) done++;
      if (k.frozen) ice++;
      if (!top || k.cur > top.k.cur) top = { t: t, k: k };
      for (var d = mon; d <= today; d = addDays(d, 1)) { var st = k.days[d]; if (!st || st === "todo" || st === "r") continue; wkAll++; if (st === "f") wkDone++; }
    });
    return { H: H, due: due, done: done, ice: ice, top: top, rest: rest, wk: wkAll ? Math.round(wkDone * 100 / wkAll) : 0 };
  }
  // The mascot's lines. 0.427.0: today's lines written by Core (GET /my-tasks `coach`) win over the fixed ones; they
  // carry {placeholders} filled here with the live numbers, so a line stays true as ticks come in during the day.
  function fillLine(s, v) { return String(s).replace(/\{(\w+)\}/g, function (m, k) { return v[k] != null ? String(v[k]) : m; }); }
  function habitLines(st, today, coach) {
    var M = [], short = function (s) { return String(s).replace(/\s+\d+\s*\S+$/, "").toLowerCase(); };
    var C = coach && coach.date === today ? coach : null, H = (C && C.head) || {}, CH = (C && C.habits) || {};
    var say = function (key, k, v) { return H[key] ? fillLine(H[key], v) : tw(k, v); };
    st.H.forEach(function (t) {
      var k = habitCalc(t, today);
      if (!k.frozen) return;
      var v = { name: short(t.title), last: dayWord(k.last, today), next: k.rest ? dayWord(k.next, today) : tw("nv.d.today_low"), n: k.cur };
      M.push({ mood: "suspicious", tx: CH[t.id] && CH[t.id].frozen ? fillLine(CH[t.id].frozen, v) : tw("nv.h.say.frozen", v) });
    });
    if (st.due && st.done === st.due) M.push({ mood: "love", tx: say("all", "nv.h.say.all", { n: st.due }) });
    else if (st.done) M.push({ mood: "excited", tx: say("part", "nv.h.say.part", { done: st.done, due: st.due, left: st.due - st.done }) });
    if (st.top && st.top.k.cur) {
      var nx = MILES.find(function (m) { return m > st.top.k.cur; });
      if (nx) M.push({ mood: nx - st.top.k.cur <= 3 ? "gang" : "wink", tx: say("mile", "nv.h.say.mile", { left: nx - st.top.k.cur, name: short(st.top.t.title), n: nx }) });
    }
    if (st.rest.length) M.push({ mood: "sleepy", tx: say("rest", "nv.h.say.rest", { names: st.rest.map(function (t) { return short(t.title); }).join(", ") }) });
    if (st.wk >= 80) M.push({ mood: "happy", tx: say("week", "nv.h.say.week", { n: st.wk }) });
    if (!M.length) M.push({ mood: "curious", tx: say("start", "nv.h.say.start", {}) });
    return M;
  }
  function dayWord(iso, today) {
    if (!iso) return "";
    if (iso === today) return tw("nv.d.today_low");
    if (iso === addDays(today, -1)) return tw("nv.d.yday_low");
    if (iso === addDays(today, 1)) return tw("nv.d.tom_low");
    return tw(WD_KEYS[new Date(iso + "T12:00:00").getDay()]) + " " + Number(iso.slice(8)) + "/" + Number(iso.slice(5, 7));
  }

  // ---------- "Nhịp hôm nay": clean days, priorities and the strip above my lists (pure) ----------
  // Owner, 2026-11-04: no task is left lying around. A day is CLEAN when every task due that day was handled (done,
  // moved or deleted), nothing overdue is left and at least one thing got done. A day left unclean freezes the chain;
  // clearing its leftovers the next day thaws it; two unclean days in a row lose it. An empty day neither adds nor breaks.
  // `store.clean.days` ({iso: "c" | "i" | "e" | "x"}) is the server's verdict up to yesterday; today is judged live here.
  // One star a day (owner, 2026-11-06: "mỗi ngày lựa chọn 1 ngôi sao hy vọng thôi"): three was too many to choose
  // between. Starring another task of that day moves the star there instead of refusing.
  var STAR_MAX = 1, MILES_T = [10, 25, 50, 100, 200, 500, 1000];
  function isTaskItem(i) { return !!i && i.src === "mine" && !i.appt && !(i.raw && habitOn(i.raw)); }
  // A star belongs to the day of its task (owner, 2026-11-05: "I star tomorrow's tasks ahead of time"), so each day has
  // its own STAR_MAX slots: tomorrow's stars never fill today's, and starring tomorrow's task keeps it on tomorrow.
  function starsOn(me, day) {
    return ((me && me.items) || []).filter(function (i) { return i.src === "mine" && !i.appt && i.date === day && i.id.indexOf("md:") !== 0 && i.raw && i.raw.star; });
  }
  function pulseCalc(me, store, today) {
    var I = ((me && me.items) || []).filter(isTaskItem);
    var over = I.filter(function (i) { return i.over && !FIN[i.st]; });
    var td = I.filter(function (i) { return i.date === today && i.id.indexOf("md:") !== 0; });
    var tdOpen = td.filter(function (i) { return !FIN[i.st]; });
    var star = starsOn(me, today);
    var doneToday = I.filter(function (i) { return i.st === "done" && (i.date === today || (i.doneAt && isoOf(new Date(i.doneAt * 1000)) === today)); }).length;
    var clean = !over.length && !tdOpen.length && doneToday > 0;
    var days = (store && store.clean && store.clean.days) || {}, run = 0, best = 0;
    Object.keys(days).filter(function (k) { return k < today; }).sort().forEach(function (k) {
      if (days[k] === "x") run = 0; else if (days[k] === "c") { run++; if (run > best) best = run; }
    });
    var cur = run + (clean ? 1 : 0);
    var H = ((store && store.tasks) || []).filter(habitOn), hDue = 0, hDone = 0;
    H.forEach(function (t) { var k = habitCalc(t, today); if (!k.rest) hDue++; if (k.doneToday) hDone++; });
    return { over: over, today: td, todayOpen: tdOpen, todayDone: td.length - tdOpen.length, star: star,
      starDone: star.filter(function (i) { return FIN[i.st]; }).length, doneToday: doneToday, clean: clean, left: over.length + tdOpen.length,
      frozen: days[addDays(today, -1)] === "i" && over.length > 0 && !clean, cur: cur, best: Math.max(best, cur), days: days,
      hN: H.length, hDue: hDue, hDone: hDone };
  }

  var model_ = { pulseCalc: pulseCalc, starsOn: starsOn, isTaskItem: isTaskItem, apptState: apptState, habitCalc: habitCalc, habitStats: habitStats, habitLines: habitLines, usualTime: usualTime, model: model, mineModel: mineModel, occursOn: occursOn, nextOcc: nextOcc, prevOcc: prevOcc, repHuman: repHuman, inList: inList, tagsOf: tagsOf, subOrder: subOrder, linksIn: linksIn, byTime: byTime, byTimeline: byTimeline, cronFor: cronFor, javisSchedule: javisSchedule, kanbanState: kanbanState, addDays: addDays };
  if (typeof module !== "undefined" && module.exports) { module.exports = model_; return; }

  // ---------- page ----------
  var LISTS_AI = [["all", "list", "nv.l.all", "c-all"], ["today", "sun", "nv.l.today", "c-today"], ["week", "calendar", "nv.l.week", "c-week"],
    ["over", "clock-alert", "nv.l.over", "c-over"], ["rep", "repeat", "nv.l.rep", "c-rep"], ["err", "triangle-alert", "nv.l.err", "c-err"],
    ["done", "circle-check", "nv.l.done", "c-done"], ["log", "scroll-text", "nv.l.log", "c-log"]];
  var LISTS_ME = [["all", "list", "nv.l.all", "c-all"], ["today", "sun", "nv.l.today", "c-today"], ["week", "calendar", "nv.l.week", "c-week"],
    ["over", "clock-alert", "nv.l.over", "c-over"], ["nodate", "inbox", "nv.l.nodate", "c-nodate"], ["rep", "repeat", "nv.l.rep", "c-rep"],
    ["habit", "flame", "nv.l.habit", "c-habit"], ["done", "circle-check", "nv.l.done", "c-done"]];
  var COLORS = ["#ef4444", "#f97316", "#eab308", "#22c55e", "#14b8a6", "#3b82f6", "#8b5cf6", "#ec4899", "#64748b"];
  var PAGE = 6;
  var LS = "javis.nv.";
  function lsGet(k, d) { try { var v = localStorage.getItem(LS + k); return v == null ? d : v; } catch (e) { return d; } }
  function lsSet(k, v) { try { localStorage.setItem(LS + k, v); } catch (e) { /* private mode */ } }

  var S = null;   // page state, one mounted page at a time

  function brain() { return (typeof window !== "undefined" && window.currentBrainPath) ? window.currentBrainPath() : "brain"; }
  async function getJSON(url) {
    try { var r = await fetch(url, { cache: "no-store" }); return r.ok ? await r.json() : null; } catch (e) { return null; }
  }
  // A failed request (404 from an older server, 500) answers {"detail": ...} without "ok", which act() read as success.
  async function asResult(r) {
    var j = await r.json().catch(function () { return {}; });
    if (!r.ok && (!j || j.ok === undefined)) j = { ok: false, error: (j && typeof j.detail === "string" && j.detail) || ("HTTP " + r.status) };
    return j;
  }
  async function postForm(url, fields) {
    var fd = new FormData();
    Object.keys(fields || {}).forEach(function (k) { if (fields[k] != null) fd.append(k, fields[k]); });
    try { return asResult(await fetch(url, { method: "POST", body: fd })); } catch (e) { return { ok: false, error: String(e) }; }
  }
  async function postJSON(url, body) {
    try { return asResult(await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })); }
    catch (e) { return { ok: false, error: String(e) }; }
  }
  // The same changes on an account's own list (server/routes/member_tasks.py).
  var OWN = { "/my-tasks": "new", "/my-tasks/update": "update", "/my-tasks/check": "check", "/my-tasks/uncheck": "uncheck", "/my-tasks/delete": "delete",
    "/my-tasks/restore": "restore", "/my-tasks/project": "tag", "/my-tasks/project/delete": "tag_delete", "/my-tasks/mark": "over_clear" };
  function mine(body) {
    var u = body.__url;
    if (S && S.mem && OWN[u]) {
      // Undo of a delete: the server kept the task, the page only names it.
      return postJSON("/me/tasks/" + OWN[u], u === "/my-tasks/restore" ? { id: (body.task || {}).id } : Object.assign({}, body, { __url: undefined }));
    }
    return postJSON(u, Object.assign({ brain: brain() }, body, { __url: undefined }));
  }
  // The parts about people (tasks-team.js), made once with what they need of this page.
  var TM = null;
  function crew() {
    if (!TM && window.JavisTasksTeam) TM = window.JavisTasksTeam.create({ S: function () { return S; }, esc: esc, tw: tw, ic: ic, isoOf: isoOf, hmOf: hmOf, today: today, isPhone: isPhone,
      shortDate: shortDate, dayLabel: dayLabel, whenIso: whenIso, repHuman: repHuman, find: function (id) { return find(id); }, sheetFrame: sheetFrame, menuButtons: menuButtons, subsHtml: subsHtml,
      noteLinks: noteLinks, postJSON: postJSON, mine: mine, act: act, later: later, render: render, renderLayer: renderLayer, keepFormText: keepFormText });
    return TM;
  }
  function buildTeam() { S.tm = S.board && window.JavisTasksTeam ? window.JavisTasksTeam._model.build(S.board, today(), hmOf(new Date()), mineModel, S.hidden) : null; }
  function hasTeam() { return !!(S.tm && S.tm.show); }
  function canGive() { return !!(S.tm && S.tm.give.length); }

  // 2026-11-05: what the page last showed, kept when the page closes, so coming back draws it at once and refreshes behind
  // it (before, every visit was a blank "Loading" until nine requests had all answered). Same brain and fresh only.
  var LAST = null;
  var LAST_MAX_MS = 10 * 60 * 1000;
  function keepLast() {
    if (!S || !S.ai || S.only) return;
    LAST = { brain: brain(), at: Date.now(), day: isoOf(new Date()), agents: S.agents, bots: S.bots, brains: S.brains, notify: S.notify,
      ai: S.ai, my: S.my, me: S.me, gcal: S.gcal, calAt: S.calAt, board: S.board, bg: S.bg };
  }
  function useLast() {
    if (!LAST || LAST.brain !== brain() || Date.now() - LAST.at > LAST_MAX_MS || LAST.day !== isoOf(new Date())) return false;
    ["agents", "bots", "brains", "notify", "ai", "my", "me", "gcal", "calAt", "board", "bg"].forEach(function (k) { S[k] = LAST[k]; });
    applyHidden();
    S.loaded = true;
    return true;
  }

  async function load() {
    if (S.only) return;
    if (S.mem) return loadMem();
    var b = brain(), enc = encodeURIComponent(b);
    var st = S;
    var res = await Promise.all([
      getJSON("/kanban?brain=" + enc + "&history=40"), getJSON("/viec/all"), getJSON("/reminders?brain=" + enc),
      getJSON("/watch?brain=" + enc), getJSON("/incidents?limit=50"), getJSON("/loops/log?brain=" + enc + "&limit=60"),
      S.agents ? Promise.resolve(null) : getJSON("/agents?brain=" + enc + "&prompt=0&system=1"),
      getJSON("/my-tasks?brain=" + enc), getJSON("/tasks/bots?brain=" + enc), getJSON("/schedules/this-machine"),
      getJSON("/team-tasks")
    ]);
    if (!S || S !== st) return;   // the page closed (or opened again) while these were on their way
    if (res[6]) S.agents = (res[6].agents || res[6] || []).filter(function (a) { return a && a.slug; });
    S.brains = ((res[1] && res[1].brains) || []).map(function (x) { return { name: x.label || x.name, path: x.path, def: x.is_default }; });
    S.notify = (res[2] && res[2].notify) || {};
    if (res[8]) S.bots = res[8];
    if (res[9]) S.runsHere = res[9].runs !== false;
    S.ai = model({ kanban: res[0] || {}, viec: res[1] || {}, rems: res[2] || {}, watch: res[3] || {}, incidents: res[4] || {}, loopLog: res[5] || {}, brain: b,
      bots: S.bots || {}, agents: S.agents || [] });
    S.my = res[7] && res[7].ok ? res[7] : (S.my || { tasks: [], projects: [] });
    if (res[7] && res[7].ok && window.JavisChecklist) window.JavisChecklist.sync(b, S.my.tasks);
    if (res[7] && res[7].ok) S.ovAdd = 0;   // the server's over_clears now includes the ones marked since
    S.me = mineModel(Object.assign({}, S.my, { gcal: S.gcal || [] }), S.ai.today, hmOf(new Date()));
    if (!S.calAt || Date.now() - S.calAt > 300000) { S.calAt = Date.now(); loadCal(); }
    if (res[10] && res[10].ok) S.board = res[10];
    applyHidden();
    S.loaded = true;
    keepLast();
  }
  // An account that is not the owner: its own list, its background work (only whether there is any) and who it may see.
  async function loadMem() {
    var st = S, res = await Promise.all([getJSON("/me/tasks"), getJSON("/team-tasks"), S.bg == null ? getJSON("/me/background") : Promise.resolve(null)]);
    if (!S || S !== st) return;
    if (res[2]) S.bg = !!(res[2].level || (res[2].reminders || []).length || (res[2].loops || []).length || (res[2].tasks || []).length);
    S.ai = model({ kanban: {}, viec: {}, rems: {}, watch: {}, incidents: {}, loopLog: {}, brain: "", bots: {}, agents: [] });
    S.my = res[0] && res[0].ok ? res[0] : (S.my || { tasks: [], projects: [] });
    if (res[0] && res[0].ok) S.ovAdd = 0;
    S.me = mineModel(S.my, S.ai.today, hmOf(new Date()));
    if (res[1] && res[1].ok) S.board = res[1];
    applyHidden();
    S.loaded = true;
    keepLast();
  }
  // 0.427.0: Google Calendar events (read-only) arrive after the page is up, then the Mine lists redraw.
  async function loadCal() {
    var r = await getJSON("/my-tasks/calendar?brain=" + encodeURIComponent(brain()) + "&days=14");
    if (!S || !r || !r.connected) return;
    S.gcal = r.events || [];
    S.me = mineModel(Object.assign({}, S.my, { gcal: S.gcal }), S.ai.today, hmOf(new Date()));
    applyHidden();
    render();
  }
  // The model of the open tab: the "Mine" lists or the "Javis does" lists.
  function M() { return S.tab === "me" ? S.me : S.ai; }
  function today() { return S.ai.today; }
  // Items removed with "undo" still pending stay hidden until the server confirms.
  function applyHidden() {
    var h = S.hidden;
    [S.ai, S.me].forEach(function (m) {
      if (!m) return;
      m.items = m.items.filter(function (i) { return !h[i.id] && !h[i.id.split(":").slice(0, 2).join(":")]; });
      m.recurring = m.recurring.filter(function (r) { return !h[r.id]; });
    });
    if (S.ai) buildTeam();
  }

  function schedulePoll() {
    if (!S) return;
    clearTimeout(S.poll);
    var busy = S.ai && (S.ai.items.some(function (i) { return i.st === "run"; }) || S.ai.recurring.some(function (r) { return r.running; }));
    S.poll = setTimeout(async function () {
      if (!S) return;
      if (!document.body.contains(S.root)) { unmount(); return; }
      if (document.hidden || S.sheet || S.layer || S.sel || (window.JavisTaskStats && window.JavisTaskStats.isEditing())) { schedulePoll(); return; }
      await load(); if (!S) return; render(); schedulePoll();
    }, busy ? 5000 : 30000);
  }

  // ---------- toast + undo ----------
  var toastT = null;
  function toast(msg, undo) {
    var t = document.querySelector(".nv-toast");
    if (!t) { t = document.createElement("div"); t.className = "nv-toast"; t.setAttribute("role", "status"); document.body.appendChild(t); }
    // Owner, 2026-11-04: the message on the left, Undo and a close (x) on the right, evenly spaced.
    t.innerHTML = '<span class="nv-toastt">' + esc(msg) + "</span>" + (undo ? '<button type="button" class="nv-undo">' + esc(tw("nv.undo")) + "</button>" : "")
      + '<button type="button" class="nv-toastx" aria-label="' + esc(tw("nv.close")) + '">' + ic("x") + "</button>";
    t.hidden = false;
    var b = t.querySelector(".nv-undo");
    if (b) b.onclick = function () { t.hidden = true; undo(); };
    t.querySelector(".nv-toastx").onclick = function () { t.hidden = true; clearTimeout(toastT); };
    clearTimeout(toastT);
    toastT = setTimeout(function () { t.hidden = true; }, undo ? 6000 : 3500);
  }
  // Actions the server cannot take back wait 6 s so "Undo" can cancel them before the server is told.
  function later(id, msg, commit) {
    var st = S;
    st.hidden[id] = 1; applyHidden(); render();
    var done = false;
    // Issue 2061 (2026-12-02): leaving the page sets S to null; the commit still runs, but the page it belonged to is
    // gone, so nothing more is drawn ("Cannot read properties of null (reading 'hidden')").
    var timer = setTimeout(async function () {
      done = true; var r = await commit(); delete st.hidden[id];
      if (r && r.ok === false) toast(r.error || tw("nv.err.generic"));
      if (S !== st) return;
      await load(); if (S === st) render();
    }, 6000);
    toast(msg, function () { if (done) return; clearTimeout(timer); delete st.hidden[id]; if (S === st) load().then(function () { if (S === st) render(); }); });
  }
  function jobsChanged(r) {
    try { window.dispatchEvent(new CustomEvent("javis:agent-jobs-changed")); } catch (e) { /* node */ }
    return r;
  }
  async function act(promise, okMsg, undo) {
    // "Nhịp hôm nay": what the day looked like before, so the change can be celebrated (clean day, overdue cleared, milestone).
    var b0 = S.me && S.ai ? pulse() : null, t0 = Number((S.my && S.my.done_total) || 0);
    var r = await promise;
    if (r && r.ok === false) { toast(r.error || tw("nv.err.generic")); return r; }
    await load(); render(); schedulePoll();
    if (okMsg) toast(okMsg, undo ? function () { Promise.resolve(undo(r)).then(function () { return load(); }).then(render); } : null);
    S.lastCel = b0 ? celebrate(b0, t0) : false;
    return r;
  }

  // ---------- pieces ----------
  function botOf(slug) {
    var id = String(slug || "").indexOf("bot:") === 0 ? slug.slice(4) : "";
    return id ? ((S.bots && S.bots.bots) || []).find(function (b) { return b.id === id; }) || { id: id, name: id } : null;
  }
  function agentName(slug) {
    if (slug === CORE) return "Javis Core";
    if (slug === "me") return tw("nv.me");
    if (botOf(slug)) return botOf(slug).name;
    var a = (S.agents || []).find(function (x) { return x.slug === slug; });
    return a ? (a.name || slug) : slug;
  }
  function avatar(slug, size) {
    var bt = botOf(slug), px = size || 18;
    if (bt) return '<span class="nv-av nv-botav" style="width:' + px + "px;height:" + px + 'px">' + ic(bt.icon || "headset") + "</span>";
    var a = (S.agents || []).find(function (x) { return x.slug === slug; }) || { slug: slug };
    if (window.JavisAvatar && window.JavisAvatar.html) {
      try { return window.JavisAvatar.html(a, size || 18, "idle"); } catch (e) { /* fall through */ }
    }
    return '<span class="nv-av" style="width:' + (size || 18) + "px;height:" + (size || 18) + 'px"></span>';
  }
  function proj(id) { return ((S.my && S.my.projects) || []).find(function (p) { return p.id === id; }) || null; }
  // 0.463.0: a tag as a small tinted chip; the list of a task's tags minus the one whose list is open.
  function tagChip(id) { var p = proj(id); return p ? '<span class="nv-tagc" style="--tc:' + esc(p.color) + '">' + esc(p.name) + "</span>" : ""; }
  function tagChips(tags) { return (tags || []).filter(function (x) { return S.view !== "proj:" + x; }).map(tagChip).join(""); }
  function tagMark(color) { return '<span class="nv-tagic" style="color:' + esc(color) + '">' + ic("tag") + "</span>"; }
  function dayLabel(iso) {
    var t = today();
    if (iso === t) return tw("nv.d.today");
    if (iso === addDays(t, 1)) return tw("nv.d.tom");
    if (iso === addDays(t, -1)) return tw("nv.d.yday");
    var d = new Date(iso + "T12:00:00");
    return d.toLocaleDateString(LOC(), { weekday: "long", day: "numeric", month: "numeric" });
  }
  function shortDate(iso) { var d = new Date(iso + "T12:00:00"); return d.getDate() + "/" + (d.getMonth() + 1); }
  function whenText(sec) { var d = new Date(sec * 1000); return dayLabel(isoOf(d)) + ", " + hmOf(d); }
  function whenIso(date, time) { return date ? dayLabel(date) + (time ? ", " + time : ", " + tw("nv.f.no_time_low")) : tw("nv.d.none"); }
  function stIcon(it) {
    if (it.st === "run") return ic("loader-circle", "nv-spin c-run");
    if (it.st === "ask") return ic("circle-alert", "c-ask");
    if (it.st === "calm") return ic("hourglass", "c-calm");
    if (it.st === "done") return ic("circle-check", "c-ok");
    if (it.st === "cancel") return ic("circle-x", "c-mute");
    return '<span class="nv-ring"></span>';
  }
  function ck(it) {
    if (it.st === "done") return '<span class="nv-ck on" data-act="uncheck" data-id="' + esc(it.id) + '" role="checkbox" aria-checked="true" tabindex="0" aria-label="' + esc(tw("nv.a.uncheck")) + '">' + ic("check") + "</span>";
    return '<span class="nv-ck' + (it.src === "mine" && starOn(it) ? " star" : "") + '" data-act="check" data-id="' + esc(it.id) + '" role="checkbox" aria-checked="false" tabindex="0" aria-label="' + esc(tw("nv.a.check", { t: it.title })) + '"></span>';
  }
  function chip(it) {
    if (it.over) return '<span class="nv-chip c-over">' + esc(tw("nv.st.over", { d: shortDate(it.date) })) + "</span>";
    if (it.unverified && it.st === "done") return '<span class="nv-chip s-ask">' + esc(tw("nv.st.unverified")) + "</span>";
    var k = { run: "nv.st.run", ask: "nv.st.ask", calm: "nv.st.calm", queue: "nv.st.queue", cancel: "nv.st.cancel" }[it.st];
    return k ? '<span class="nv-chip s-' + it.st + '">' + esc(tw(k)) + "</span>" : "";
  }
  function meta(it) {
    var parts = [];
    if (it.rep) parts.push(ic("repeat") + esc(it.rep));
    else if (it.mode === "remind") parts.push(ic("bell") + esc(tw("nv.mode.remind")));
    if (it.src === "mine") {
      if (it.fromJavis) parts.push(avatar(CORE, 14) + esc(tw("nv.from_javis")));
    } else parts.push(avatar(it.who, 14) + esc(agentName(it.who)));
    if (it.took) parts.push(esc(tw("nv.took", { n: Math.max(1, Math.round(it.took / 60)) })));
    // "Moved n times" sits with the tags on one line (owner, 2026-11-04: chips in one compact row).
    var mv = it.src === "mine" && !FIN[it.st] && it.raw && (it.raw.moves || 0) >= 2 ? '<span class="nv-tagc nv-movc">' + esc(tw("nv.pu.moved_n", { n: it.raw.moves })) + "</span>" : "";
    var extra = it.src === "mine" ? subBadge(it) + (S.mem && !FIN[it.st] ? crew().mineTags(it) : "") + tagChips(it.tags) + mv : "";
    // Phone (owner, 2026-11-04: one left edge): the time / due date leaves its own column and leads the meta line.
    var tm = phoneWhen(it);
    if (it.src === "mine" && it.raw && habitOn(it.raw) && it.id === "m:" + it.raw.id) {
      var hk = habitCalc(it.raw, today());
      if (hk.cur) extra = '<span class="nv-hmeta' + (hk.frozen ? " ice" : "") + '" title="' + esc(tw(hk.frozen ? "nv.pu.h_meta_ice" : "nv.pu.h_meta", { n: hk.cur })) + '">' + (hk.frozen ? ic("snowflake") : FLAME) + hk.cur + "</span>" + extra;
    }
    return parts.length || extra || tm ? '<div class="nv-meta">' + tm + parts.map(function (p) { return "<span>" + p + "</span>"; }).join("") + extra + "</div>" : "";
  }
  function phoneWhen(it) {
    if (it.over && it.date) return '<span class="nv-mtm c-over">' + ic("clock-alert") + esc(tw("nv.pu.due", { d: shortDate(it.date) })) + (it.time ? " " + esc(it.time) : "") + "</span>";
    return it.time ? '<span class="nv-mtm">' + ic("clock") + esc(it.time) + (it.end ? "-" + esc(it.end) : "") + "</span>" : "";
  }
  function runBtn(it, phone) {
    if (it.src === "mine" || it.src === "gcal") return "";
    var cls = phone ? "nv-go" : "nv-rgo";
    if (it.st === "run") return '<button type="button" class="' + cls + ' busy" data-act="stop" data-id="' + esc(it.id) + '" aria-label="' + esc(tw("nv.a.stop")) + '" title="' + esc(tw("nv.a.stop_t")) + '">' + ic("square") + "</button>";
    if (FIN[it.st] || it.st === "ask") return "";
    return '<button type="button" class="' + cls + '" data-act="run" data-id="' + esc(it.id) + '" aria-label="' + esc(tw("nv.a.run")) + '" title="' + esc(tw("nv.a.run_t")) + '">' + ic("play") + "</button>";
  }
  function apptColor(it) { if (it.gcal) return "#4285f4"; var p = proj(it.proj); return p ? p.color : "var(--accent)"; }
  function overlaps(it) {
    if (!it.appt || it.st === "done" || !it.time || !it.end) return false;
    return S.me.items.some(function (o) { return o !== it && o.appt && o.st !== "done" && o.date === it.date && o.time && o.end && o.time < it.end && it.time < o.end; });
  }
  function apptChip(it) {
    if (it.live) return '<span class="nv-chip s-run">' + esc(tw("nv.ap.live")) + "</span>";
    if (it.st === "done") return '<span class="nv-chip">' + esc(tw("nv.ap.past")) + "</span>";
    if (overlaps(it)) return '<span class="nv-chip s-ask">' + esc(tw("nv.ap.clash")) + "</span>";
    return "";
  }
  // 0.463.0: subtasks of my task. The badge in the row shows done/all and folds the list open under the row.
  function subsLive(it) { return it.src === "mine" && !it.appt && it.raw && (it.raw.subs || []).length && it.id.indexOf("md:") !== 0; }
  function subBadge(it) {
    if (!subsLive(it)) return "";
    var L = it.raw.subs, n = L.filter(function (x) { return x.done; }).length, open = !!(S.subOpen || {})[it.raw.id];
    return '<span class="nv-subb' + (n === L.length ? " ok" : "") + '" data-act="subfold" data-id="' + esc(it.raw.id) + '" role="button" tabindex="0" aria-expanded="' + open + '" aria-label="' + esc(tw("nv.sub.fold", { a: n, b: L.length })) + '">'
      + ic("list-checks") + n + "/" + L.length + ic(open ? "chevron-up" : "chevron-down") + "</span>";
  }
  function subRow(t, i, edit) {
    var x = t.subs[i];
    var box = '<span class="nv-ck sm' + (x.done ? " on" : "") + '" data-act="subck" data-id="' + esc(t.id) + '" data-v="' + i + '" role="checkbox" aria-checked="' + !!x.done + '" tabindex="0" aria-label="' + esc(tw("nv.sub.ck", { t: x.t })) + '">' + (x.done ? ic("check") : "") + "</span>";
    if (!edit) return '<div class="nv-sub' + (x.done ? " done" : "") + '">' + box + '<span class="nv-subt">' + esc(x.t) + "</span></div>";
    return '<div class="nv-sub' + (x.done ? " done" : "") + '">' + box + '<input class="nv-subt" data-subt="' + esc(t.id) + '" data-v="' + i + '" value="' + esc(x.t) + '" aria-label="' + esc(tw("nv.sub.name")) + '" enterkeyhint="done">'
      + '<button type="button" class="nv-subx" data-act="subdel" data-id="' + esc(t.id) + '" data-v="' + i + '" aria-label="' + esc(tw("nv.sub.del")) + '" title="' + esc(tw("nv.sub.del")) + '">' + ic("x") + "</button></div>";
  }
  function subFold(it) {
    if (!subsLive(it) || !(S.subOpen || {})[it.raw.id]) return "";
    var t = it.raw;
    return '<div class="nv-subl">' + subOrder(t.subs).map(function (i) { return subRow(t, i, false); }).join("") + "</div>";
  }
  function subsHtml(t) {
    var L = t.subs || [], n = L.filter(function (x) { return x.done; }).length, h = '<div class="nv-sec2 nv-subs">';
    if (L.length) h += '<div class="nv-subh">' + ic("list-checks") + "<span>" + esc(tw("nv.sub.title")) + "</span><b>" + n + "/" + L.length + '</b></div><div class="nv-subbar"><i style="width:' + Math.round(n * 100 / L.length) + '%"></i></div>';
    h += subOrder(L).map(function (i) { return subRow(t, i, true); }).join("");
    return h + '<form class="nv-subadd" data-msubadd="' + esc(t.id) + '">' + ic("plus") + '<input placeholder="' + esc(tw("nv.sub_ph")) + '" aria-label="' + esc(tw("nv.sub_ph")) + '" enterkeyhint="done"></form></div>';
  }
  // 0.463.0: tags under the title (chips and "+ Tags"), and the links found in the notes, under them.
  function tagRow(t, target) {
    return '<div class="nv-tagrow">' + tagsOf(t).map(tagChip).join("") + '<button type="button" class="nv-tagadd" data-act="tagpick" data-id="' + esc(target) + '">' + ic("plus") + esc(tw("nv.t.add")) + "</button></div>";
  }
  function notesPh() { return tw(S.mem ? "nv.tm.my_notes_ph" : "nv.notes_ph"); }
  function noteLinks(t) {
    // An account has no Files page: web links only, nothing to attach.
    if (S.mem) {
      var W = linksIn(t.notes).filter(function (l) { return !l.wiki; });
      return W.length ? '<div class="nv-links">' + W.map(function (l) { return '<a class="nv-lnk" href="' + esc(l.url) + '" target="_blank" rel="noopener" title="' + esc(l.url) + '">' + ic("link") + esc(l.label) + "</a>"; }).join("") + "</div>" : "";
    }
    return '<div class="nv-links">' + linksIn(t.notes).map(function (l) {
      if (l.wiki) return '<a href="#open=' + esc(encodeURIComponent(l.target)) + '" class="jv-wikilink nv-lnk" data-vault-path="' + esc(l.target) + '" title="' + esc(tw("nv.ln.open", { t: l.target })) + '">' + ic(linkIcon(l.target)) + esc(l.label) + "</a>";
      return '<a class="nv-lnk" href="' + esc(l.url) + '" target="_blank" rel="noopener" title="' + esc(l.url) + '">' + ic("link") + esc(l.label) + "</a>";
    }).join("") + '<button type="button" class="nv-lnkadd" data-act="notelink" data-id="' + esc(t.id) + '">' + ic("plus") + esc(tw("nv.ln.add")) + "</button>"
      + '<label class="nv-lnkadd' + (S.upBusy === t.id ? " busy" : "") + '">' + ic(S.upBusy === t.id ? "loader-circle" : "paperclip", S.upBusy === t.id ? "nv-spin" : "") + esc(tw(S.upBusy === t.id ? "nv.ln.uploading" : "nv.ln.upload"))
      + '<input type="file" multiple hidden data-nfile="' + esc(t.id) + '"' + (S.upBusy ? " disabled" : "") + "></label></div>";
  }
  function linkIcon(target) {
    if (/\.(png|jpe?g|gif|webp|avif|bmp|svg)$/i.test(target)) return "image";
    if (!/\.[a-z0-9]{1,6}$/i.test(target) || /\.md$/i.test(target)) return "file-text";
    return "paperclip";
  }
  // The brain's folder as the Files page sees it (searches and uploads speak in paths under it).
  async function brainHome() {
    var enc = encodeURIComponent(brain());
    if (S.nlHome == null || S.nlHomeB !== enc) { var hl = await getJSON("/files/list?brain=" + enc); S.nlHome = (hl && hl.home) || ""; S.nlHomeB = enc; }
    return S.nlHome ? String(S.nlHome).replace(/\\/g, "/").replace(/\/+$/, "") : "";
  }
  // 0.463.0: files uploaded from a task's notes go to task-files/<year-month>/ in the brain, kept for good (attachments/
  // is a cache the server clears after 30 days), and the notes get a [[path]] link to each one.
  async function uploadToNotes(tid, files) {
    var t = mineTask(tid); if (!t || !files || !files.length || S.upBusy || S.mem) return;
    var home = await brainHome(), dir = "task-files/" + today().slice(0, 7), added = [], err = "";
    S.upBusy = tid; renderLayer(); renderPhone();
    for (var i = 0; i < files.length; i++) {
      var fd = new FormData();
      fd.append("file", files[i], files[i].name || "file");
      fd.append("brain", brain());
      fd.append("path", (home ? home + "/" : "") + dir);
      try {
        var r = await fetch("/files/upload", { method: "POST", body: fd, credentials: "same-origin" }), j = await r.json().catch(function () { return {}; });
        if (!r.ok || !j.ok) { err = j.error || tw("nv.err.generic"); continue; }
        var rel = String(j.path || "").replace(/\\/g, "/");
        if (home && rel.indexOf(home + "/") === 0) rel = rel.slice(home.length + 1);
        added.push("[[" + rel + "]]");
      } catch (e) { err = String(e); }
    }
    S.upBusy = null;
    if (!added.length) { render(); toast(err || tw("nv.err.generic")); return; }
    var ta = S.root.querySelector('[data-mnotes="' + tid + '"]'), cur = ta ? ta.value : (t.notes || "");
    await act(mine({ __url: "/my-tasks/update", id: tid, notes: cur + (cur && !/\n$/.test(cur) ? "\n" : "") + added.join("\n") }),
      err ? err : tw("nv.ln.uploaded", { n: added.length }));
  }
  function row(it) {
    if (it.appt) {
      var t = it.raw, ai = apptIcons(it), an = (ai.match(/nv-tri1/g) || []).length;
      return '<div class="nv-item"><div class="nv-rw' + (it.src === "mine" || it.gcal ? ' mine" style="--n:' + an : "") + '"><button type="button" class="nv-row appt' + (it.st === "done" ? " done" : "") + (it.live ? " live" : "") + (S.sel === it.id ? " sel" : "") + '" data-open="' + esc(it.id) + '">'
        + '<span class="nv-tm">' + esc(it.time || (it.gcal ? tw("nv.g.allday") : "")) + (it.end ? "<small>" + esc(it.end) + "</small>" : "") + '</span><span class="nv-st"><i class="nv-abar" style="background:' + esc(apptColor(it)) + '"></i></span>'
        + '<span class="nv-body"><span class="nv-ti">' + esc(it.title) + '</span><div class="nv-meta">' + phoneWhen(it) + (it.gcal ? "<span>" + ic("calendar") + esc(tw("nv.g.src")) + "</span>" : "") + (t.location ? "<span>" + ic("map-pin") + esc(t.location) + "</span>" : "")
        + (it.rep ? "<span>" + ic("repeat") + esc(it.rep) + "</span>" : "") + (t.remind && t.remind !== "0" ? "<span>" + ic("bell") + esc(tw("nv.ap.before", { n: t.remind })) + "</span>" : "")
        + (t.prep ? "<span>" + avatar(CORE, 14) + esc(tw("nv.ap.prep_short")) + "</span>" : "") + tagChips(it.tags) + "</div></span>"
        + '<span class="nv-chipcol">' + apptChip(it) + "</span></button>"
        + (it.src === "mine" || it.gcal ? '<span class="nv-ra">' + ai + "</span>" : '<button type="button" class="nv-dots" data-act="menu" data-id="' + esc(it.id) + '" aria-label="' + esc(tw("nv.a.more")) + '">' + ic("ellipsis") + "</button>") + "</div></div>";
    }
    var time = it.over ? '<span class="c-over">' + esc(shortDate(it.date)) + "</span>" + (it.time ? "<small>" + esc(it.time) + "</small>" : "") : esc(it.time || "");
    var lead = it.src === "mine" ? (habitOn(it.raw) && it.id === "m:" + it.raw.id ? habitCk(it.raw) : ck(it)) : stIcon(it);
    var task = isTaskItem(it) && it.id.indexOf("md:") !== 0 && !FIN[it.st], hOver = habitOver(it);
    // Inside the overdue box (or the Overdue list) of my tab the red date on the left already says it: no "Overdue d/m" chip.
    var chips = (task || hOver) && it.over && S.inOver ? "" : chip(it);
    // Bold only carries weight when it is rare (owner, 2026-11-04): a priority, an overdue task or one waiting on the owner.
    var imp = !FIN[it.st] && (starOn(it) || it.over || it.st === "ask");
    // Icons sit flush right on every row (owner, 2026-11-04): no empty slot where a row has no star.
    var sb = task ? starBtn(it) : "";
    var icons = task ? triIcons(it) : hOver ? habitOverIcons(it) : "", nIcons = (task ? triN(it) : hOver ? 2 : 0) + (sb ? 1 : 0), mst = "";
    if (S.mem && it.src === "mine") {
      // A person's own row carries one button, Start; what is being done or stuck shows its two buttons under it.
      mst = FIN[it.st] ? "" : crew().stateOf(it);
      sb = ""; icons = !FIN[it.st] && !mst && it.id === "m:" + it.raw.id && !habitOn(it.raw) && (!it.raw.repeat || it.date === today()) ? startBtn(it) : ""; nIcons = icons ? 1 : 0;
    }
    return '<div class="nv-item' + (imp ? " imp" : "") + (FIN[it.st] ? " done" : "") + (mst === "doing" ? " run" : mst ? " stk" : "") + '"><div class="nv-rw' + (it.src === "mine" ? " mine" + (S.mem && icons ? " go" : "") + '" style="--n:' + nIcons : "") + '"><button type="button" class="nv-row' + (FIN[it.st] ? " done" : "") + (imp ? " imp" : "") + (S.sel === it.id ? " sel" : "") + '" data-open="' + esc(it.id) + '">'
      + '<span class="nv-tm">' + time + '</span><span class="nv-st">' + lead + "</span>"
      + '<span class="nv-body"><span class="nv-ti">' + esc(it.title) + "</span>" + meta(it)
      + (it.st === "ask" && it.reason ? '<span class="nv-note c-ask">' + esc(it.reason) + "</span>" : "")
      + (it.unverified && it.st !== "calm" && !it.reason ? '<span class="nv-note c-ask">' + esc(tw("nv.acc.unverified")) + "</span>" : "")
      + (it.st === "calm" && it.reason ? '<span class="nv-note">' + esc(it.reason) + "</span>" : "")
      + (it.held ? '<span class="nv-note">' + esc(it.held) + "</span>" : "") + "</span>"
      + (chips ? '<span class="nv-chipcol">' + chips + "</span>" : "") + "</button>"
      + (it.src === "mine" ? '<span class="nv-ra">' + icons + sb + "</span>"
        : runBtn(it) + '<button type="button" class="nv-dots" data-act="menu" data-id="' + esc(it.id) + '" aria-label="' + esc(tw("nv.a.more")) + '">' + ic("ellipsis") + "</button>") + "</div>"
      + subFold(it) + (mst ? crew().mineBtns(it, mst) : "") + "</div>";
  }
  function startBtn(it) {
    return '<button type="button" class="nv-go nv-start" data-act="my-start" data-id="' + esc(it.id) + '" aria-label="' + esc(tw("nv.tm.start") + ": " + it.title) + '" title="' + esc(tw("nv.tm.start")) + '">' + ic("play") + "</button>";
  }
  // "Nhịp hôm nay": the star of a priority task (at most STAR_MAX on its day) and the three ways out of an overdue one.
  // A star shows on today's and later tasks; a past day's star is spent (an overdue task starts over unstarred).
  function starOn(it) { return !!(it && it.raw && it.raw.star && it.date && it.date >= today()); }
  function starBtn(it) {
    // No star on repeats or habits (owner, 2026-11-04): a priority is a choice for one day, a repeat comes back every day
    // and would keep the day's one star forever. Routines already have their own pull (streak, reminder).
    if (it.raw.repeat || it.id.indexOf("mo:") === 0 || it.id.indexOf("mn:") === 0) return "";
    var on = starOn(it);
    return '<button type="button" class="nv-starb' + (on ? " on" : "") + '" data-act="star" data-id="' + esc(it.id) + '" aria-pressed="' + on + '" aria-label="' + esc(tw(on ? "nv.pu.unstar" : "nv.pu.star", { t: it.title })) + '" title="' + esc(tw(on ? "nv.pu.unstar_t" : "nv.pu.star_t")) + '">' + ic("star") + "</button>";
  }
  // An overdue task needs no extra buttons (owner, 2026-11-04: as few as possible): the tick already means done; Move and
  // Delete are icons left of the star, which keeps the rightmost column on every row. My tab has no "..." menu: everything
  // it held (edit, give to Javis, move to another brain, delete) is in the task's details, one tap on the row.
  // Every open task of mine (owner, 2026-11-04): Move and Delete as icons, left of the star. A repeat moves or skips only
  // this time and deletes the whole repeat; a missed one also offers Skip.
  // An appointment (owner, 2026-11-05): Move and Delete like a task; a repeating one also Skip this time (Move and Skip
  // touch only that time, Delete removes the whole repeat). A calendar event (read-only) opens in its calendar.
  function apptIcons(it) {
    var b = function (act_, icon, key, cls) { return '<button type="button" class="nv-starb nv-tri1' + (cls ? " " + cls : "") + '" data-act="' + act_ + '" data-id="' + esc(it.id) + '" aria-label="' + esc(tw(key) + ": " + it.title) + '" title="' + esc(tw(key)) + '">' + ic(icon) + "</button>"; };
    if (it.gcal) return it.raw && /^https:\/\//.test(it.raw.link || "") ? b("m-gopen", "external-link", "nv.g.open") : "";
    if (it.src !== "mine" || it.st === "done") return "";
    if (it.raw.repeat) return b("tri-skip", "skip-forward", "nv.pu.t_skip") + b("tri-move", "calendar", "nv.pu.t_move_once") + b("m-del", "trash-2", "nv.pu.t_del_rep", "bad");
    return b("tri-move", "calendar", "nv.pu.t_move") + b("m-del", "trash-2", "nv.pu.t_del", "bad");
  }
  function triN(it) { return it.raw.repeat ? 3 : 2; }
  // A missed time of a habit (owner, 2026-11-06): Skip this time and Delete, like any overdue repeat. No Move: a habit
  // lives on its schedule, a one-off copy on another day would not count for its streak.
  function habitOver(it) { return it.src === "mine" && it.over && !FIN[it.st] && !!it.raw && habitOn(it.raw) && it.id.indexOf("mo:") === 0; }
  function habitOverIcons(it) {
    var b = function (act_, icon, key, cls) { return '<button type="button" class="nv-starb nv-tri1' + (cls ? " " + cls : "") + '" data-act="' + act_ + '" data-id="' + esc(it.id) + '" aria-label="' + esc(tw(key) + ": " + it.title) + '" title="' + esc(tw(key)) + '">' + ic(icon) + "</button>"; };
    return b("tri-skip", "skip-forward", "nv.pu.t_skip") + b("m-del", "trash-2", "nv.pu.t_del_rep", "bad");
  }
  function triIcons(it) {
    var b = function (act_, icon, key, cls) { return '<button type="button" class="nv-starb nv-tri1' + (cls ? " " + cls : "") + '" data-act="' + act_ + '" data-id="' + esc(it.id) + '" aria-label="' + esc(tw(key) + ": " + it.title) + '" title="' + esc(tw(key)) + '">' + ic(icon) + "</button>"; };
    if (it.raw.repeat) return b("tri-skip", "skip-forward", "nv.pu.t_skip") + b("tri-move", "calendar", "nv.pu.t_move_once") + b("m-del", "trash-2", "nv.pu.t_del_rep", "bad");
    return b("tri-move", "calendar", "nv.pu.t_move") + b("m-del", "trash-2", "nv.pu.t_del", "bad");
  }
  function repRow(r, phone) {
    var lead, nx, sw = "";
    if (r.src === "mine" && r.appt) {
      lead = '<i class="nv-abar" style="background:' + esc(apptColor(r)) + '"></i>';
      nx = r.nextDate ? tw("nv.rep.next", { t: whenIso(r.nextDate, r.time) }) : "";
    } else if (r.src === "mine") {
      lead = r.doneToday ? '<span class="nv-ck on" data-act="uncheck" data-id="' + esc(r.id) + '" role="checkbox" aria-checked="true" tabindex="0" aria-label="' + esc(tw("nv.a.uncheck")) + '">' + ic("check") + "</span>"
        : '<span class="nv-ck" data-act="check" data-id="' + esc(r.id) + '" role="checkbox" aria-checked="false" tabindex="0" aria-label="' + esc(tw("nv.a.check", { t: r.title })) + '"></span>';
      nx = r.doneToday ? tw("nv.rep.done_today") + (r.nextDate ? " · " + tw("nv.rep.next", { t: whenIso(nextAfter(r), r.time) }) : "") : r.nextDate ? tw("nv.rep.next", { t: whenIso(r.nextDate, r.time) }) : "";
    } else {
      lead = r.running
        ? '<button type="button" class="' + (phone ? "nv-go" : "nv-rgo") + ' busy" data-act="rstop" data-id="' + esc(r.id) + '" aria-label="' + esc(tw("nv.a.stop")) + '" title="' + esc(tw("nv.a.stop_t")) + '">' + ic("square") + "</button>"
        : '<button type="button" class="' + (phone ? "nv-go" : "nv-rgo") + '" data-act="rrun" data-id="' + esc(r.id) + '" aria-label="' + esc(tw("nv.a.run")) + '" title="' + esc(r.on ? tw("nv.a.run_t") : tw("nv.a.off")) + '"' + (r.on ? "" : " disabled") + ">" + ic("play") + "</button>";
      nx = !r.on ? tw("nv.rep.off") : r.running ? tw("nv.st.run") : r.next ? tw("nv.rep.next", { t: whenText(r.next) }) : "";
      sw = '<button type="button" class="nv-sw" role="switch" aria-checked="' + r.on + '" aria-label="' + esc(r.on ? tw("nv.a.pause") : tw("nv.a.resume")) + '" data-act="rtog" data-id="' + esc(r.id) + '"><span></span></button>';
    }
    return '<div class="nv-rrow' + (r.on ? "" : " off") + '">' + lead + '<button type="button" class="nv-grow" data-open="' + esc(r.id) + '"><span class="nv-ti">' + esc(r.title) + '</span><span class="nv-sc">' + esc(r.sc) + '</span><span class="nv-nx">' + esc(nx) + "</span></button>"
      + sw + (r.src === "mine" ? "" : '<button type="button" class="nv-dots" data-act="menu" data-id="' + esc(r.id) + '" aria-label="' + esc(tw("nv.a.more")) + '">' + ic("ellipsis") + "</button>") + "</div>";
  }
  function nextAfter(r) { var t = r.raw; return nextOcc(t.repeat, t.date || today(), addDays(today(), 1)) || r.nextDate; }
  function groupByDay(list, desc) {
    var g = {}, keys = [];
    list.forEach(function (i) { var k = i.date || "~"; if (!g[k]) { g[k] = []; keys.push(k); } g[k].push(i); });
    keys.sort(); if (desc) keys.reverse();
    return keys.map(function (k) { return [k, g[k].sort(byTime)]; });
  }
  function dayHead(k, extra) { return '<div class="nv-day">' + (k === "~" ? esc(tw("nv.d.none")) : esc(dayLabel(k)) + " <span>" + esc(shortDate(k)) + "</span>") + (extra || "") + "</div>"; }

  // ---------- list views ----------
  function q() { return (S.q || "").trim().toLowerCase(); }
  function matchQ(it) { var s = q(); return !s || (it.title + " " + (it.desc || "") + " " + agentName(it.who)).toLowerCase().indexOf(s) >= 0; }
  function items(list) { return M().items.filter(function (i) { return inList(i, list, today()) && matchQ(i); }); }
  function lists() { return S.tab === "me" ? LISTS_ME : LISTS_AI; }
  // 2026-11-04 (owner): no more "Move all to today". Every overdue task of mine is handled one by one: done, moved or deleted.
  function overBtn() { return ""; }
  function overBlock() {
    var L = items("over");
    if (!L.length) return "";
    if (S.tab === "me") {
      S.inOver = true;
      var rows = L.sort(byTime).map(row).join("");
      S.inOver = false;
      return '<div class="nv-overbox"><div class="nv-day over-h">' + ic("clock-alert") + esc(tw("nv.l.over")) + " <span>" + L.length + '</span></div><div class="nv-oversub">' + esc(tw("nv.pu.over_sub")) + "</div>" + rows + "</div>";
    }
    return '<div class="nv-day over-h">' + esc(tw("nv.l.over")) + " <span>" + L.length + "</span></div>" + L.sort(byTime).map(row).join("");
  }
  function viewTitle(v) {
    if (S.tab === "team") return crew().title(v);
    if (v === "stats") return tw(S.tab === "me" ? "nv.sta.title_me" : "nv.sta.title_ai");
    if (v.indexOf("who:") === 0) return agentName(v.slice(4));
    if (v.indexOf("proj:") === 0) { var p = proj(v.slice(5)); return p ? p.name : ""; }
    var L = lists().find(function (x) { return x[0] === v; });
    return L ? tw(L[2]) : "";
  }
  function emptyKey(v) {
    if (S.tab === "me") return { today: "nv.empty.me_today", over: "nv.empty.over", rep: "nv.empty.me_rep", done: "nv.empty.done", nodate: "nv.empty.nodate" }[v] || "nv.empty.list";
    return { today: "nv.empty.today", over: "nv.empty.over", rep: "nv.empty.rep", done: "nv.empty.done" }[v] || "nv.empty.list";
  }
  function statsCtx() { return { tab: S.tab, brain: brain(), redraw: function () { if (S) render(); }, avatar: avatar }; }
  // Reminders and loops sync to every machine; this switch (kept per machine) stops them firing here too.
  function hereRow() {
    var on = S.runsHere !== false;
    return '<div class="nv-ask" role="status">' + ic(on ? "play" : "pause", "c-ask") + '<span class="nv-ask-t">' + esc(tw(on ? "nv.here.on" : "nv.here.off"))
      + '</span><button type="button" class="nv-btn sm" data-act="here" data-v="' + (on ? "0" : "1") + '">' + esc(tw(on ? "nv.here.stop" : "nv.here.start")) + "</button></div>";
  }
  // What is being done comes first on a person's own today: the one task, with its buttons, then the rest.
  function memToday() {
    var T = items("today"), open = T.filter(function (i) { return !FIN[i.st]; }), done = T.filter(function (i) { return FIN[i.st]; }), over = items("over");
    var now = open.concat(over).filter(function (i) { return crew().stateOf(i); }), rest = open.filter(function (i) { return now.indexOf(i) < 0; }).sort(byTime);
    over = over.filter(function (i) { return now.indexOf(i) < 0; });
    // One with no date that was started belongs here too.
    items("nodate").forEach(function (i) { if (crew().stateOf(i)) now.push(i); });
    var h = "";
    if (now.length) h += '<div class="nv-day">' + esc(tw("nv.tm.doing")) + "</div>" + now.map(row).join("");
    if (over.length) { S.inOver = true; h += '<div class="nv-day over-h">' + ic("clock-alert") + esc(tw("nv.l.over")) + " <span>" + over.length + "</span></div>" + over.sort(byTime).map(row).join(""); S.inOver = false; }
    if (rest.length) h += '<div class="nv-day">' + esc(tw("nv.tm.todo")) + " <span>" + rest.length + "</span></div>" + rest.map(row).join("");
    if (!now.length && !over.length && !rest.length) h += T.some(isTaskItem) ? cleanCard() : emptyMine("today");
    if (done.length) h += '<button type="button" class="nv-fold" data-act="fold" aria-expanded="' + !!S.showDone + '">' + ic("chevron-right") + esc(tw("nv.done_n", { n: done.length })) + "</button>" + (S.showDone ? done.sort(byTime).map(row).join("") : "");
    return h;
  }
  function viewHtml(v) {
    if (S.tab === "team") return crew().view(v);
    if (S.mem && S.tab === "ai") return '<div class="nv-mbg"></div>';
    var h = '<div class="nv-vh"><h2>' + esc(viewTitle(v)) + "</h2>" + (v === "over" ? overBtn() : "") + "</div>";
    var me = S.tab === "me";
    if (me && v !== "habit" && v !== "stats") h += pulseHtml(v);
    var empty = me && v !== "done" && v !== "rep" ? emptyMine(v) : '<div class="nv-empty">' + esc(tw(emptyKey(v))) + "</div>";
    if (v === "rep") {
      var R = byRepTimeline(M().recurring.filter(function (r) { return !r.habit && (!q() || r.title.toLowerCase().indexOf(q()) >= 0); }));
      if (!me) h += hereRow();
      return h + (R.length ? R.map(function (r) { return repRow(r); }).join("") : empty);
    }
    if (v === "habit") return h + habitView();
    if (v === "stats") return h + (window.JavisTaskStats ? window.JavisTaskStats.html(statsCtx()) : "");
    if (S.mem && v === "today") return h + memToday();
    if (v === "err") return h + failsHtml();
    if (v === "log") return h + logHtml();
    if (v === "today") {
      var T = items("today"), open = T.filter(function (i) { return !FIN[i.st]; }), done = T.filter(function (i) { return FIN[i.st]; });
      h += overBlock();
      // Priorities first (owner, 2026-11-04): the starred tasks of today, then the rest.
      var stars = me ? open.filter(starOn).sort(byTime) : [];
      open = open.filter(function (i) { return stars.indexOf(i) < 0; });
      if (stars.length) h += '<div class="nv-day nv-gstar">' + ic("star") + esc(tw("nv.pu.g_star")) + " <span>" + stars.length + "</span></div>" + stars.map(row).join("");
      var plan = open.filter(function (i) { return !i.time; }), timed = open.filter(function (i) { return i.time; });
      if (plan.length && timed.length) h += '<div class="nv-day">' + esc(tw("nv.d.in_day")) + "</div>" + plan.map(row).join("") + '<div class="nv-day">' + esc(tw("nv.d.timed")) + "</div>" + timed.sort(byTime).map(row).join("");
      else if (open.length) h += (stars.length ? '<div class="nv-day">' + esc(tw("nv.pu.g_rest")) + "</div>" : "") + open.sort(byTime).map(row).join("");
      else if (!stars.length && !(me && items("over").length)) h += empty;
      // Only habits today and no task: still suggest something to do.
      if (me && open.length && !T.some(isTaskItem) && !items("over").length) h += empty;
      if (me && !open.length && !stars.length && items("over").length === 0 && T.some(isTaskItem)) h += cleanCard();
      if (done.length) h += '<button type="button" class="nv-fold" data-act="fold" aria-expanded="' + !!S.showDone + '">' + ic("chevron-right") + esc(tw("nv.done_n", { n: done.length })) + "</button>" + (S.showDone ? done.sort(byTime).map(row).join("") : "");
      return h;
    }
    if (v === "done") {
      var D = items("done");
      return h + (D.length ? groupByDay(D, true).map(function (g) { return dayHead(g[0]) + g[1].map(row).join(""); }).join("") : empty);
    }
    if (v === "nodate") { var N = items("nodate"); return h + (N.length ? N.map(row).join("") : empty); }
    var L = items(v);
    if (v === "all") { h += overBlock(); L = L.filter(function (i) { return !i.over; }); }
    if (v === "over") {
      S.inOver = me;
      var oh = L.length ? groupByDay(L).map(function (g) { return dayHead(g[0]) + g[1].map(row).join(""); }).join("") : me ? overClearCard() : empty;
      S.inOver = false;
      return h + oh;
    }
    if (!L.length && !(v === "all" && items("over").length)) return h + empty;
    return h + groupByDay(L).map(function (g) { return dayHead(g[0]) + g[1].map(row).join(""); }).join("");
  }
  function byRepTimeline(list) {
    if (S.tab !== "me") return byTimeline(list);
    return list.slice().sort(function (a, b) {
      var ka = (a.nextDate || "9999") + (a.time || "99"), kb = (b.nextDate || "9999") + (b.time || "99");
      return ka < kb ? -1 : ka > kb ? 1 : 0;
    });
  }
  function failsHtml() {
    var open = S.ai.fails.filter(function (f) { return f.open; }), past = S.ai.fails.filter(function (f) { return !f.open && f.at > S.ai.now - 7 * 86400; });
    var h = '<div class="nv-day">' + esc(tw("nv.err.open")) + " <span>" + open.length + "</span></div>";
    h += open.length ? open.map(failRow).join("") : '<div class="nv-empty">' + esc(tw("nv.err.none")) + "</div>";
    h += '<div class="nv-day">' + esc(tw("nv.err.past")) + "</div>";
    h += past.length ? past.map(failRow).join("") : '<div class="nv-empty">' + esc(tw("nv.err.none_past")) + "</div>";
    return h;
  }
  function failRow(f) {
    var when = new Date(f.at * 1000);
    return '<div class="nv-frow"' + (f.ref ? ' data-open="' + esc(f.ref) + '" role="button" tabindex="0"' : "") + ">" + (f.open ? ic("circle-alert", "c-ask") : ic("circle-check", "c-ok"))
      + '<span class="nv-body"><span class="nv-ti">' + esc(f.title) + '</span><span class="nv-note">' + esc(f.why) + "</span>"
      + (f.self ? '<span class="nv-note">' + esc(tw("nv.err.self")) + "</span>" : "") + "</span>"
      + '<span class="nv-when">' + esc(dayLabel(isoOf(when)) + " " + hmOf(when)) + "</span>"
      + (f.inc && f.open ? '<button type="button" class="nv-btn sm" data-act="resolve" data-id="' + esc(f.inc) + '">' + esc(tw("nv.a.resolve")) + "</button>" : "") + "</div>";
  }
  function logHtml() {
    var L = S.ai.log.slice(0, 80).filter(function (e) { return !q() || (e.title + " " + e.text).toLowerCase().indexOf(q()) >= 0; });
    if (!L.length) return '<div class="nv-empty">' + esc(tw("nv.empty.log")) + "</div>";
    return L.map(function (e) {
      var when = e.at ? (function () { var d = new Date(e.at * 1000); return dayLabel(isoOf(d)) + " " + hmOf(d); })() : (e.when || "");
      return '<details class="nv-log"><summary>' + (e.ok ? ic("circle-check", "c-ok") : ic("circle-alert", "c-ask")) + '<span class="nv-ti">' + esc(e.title) + '</span><span class="nv-when">' + esc(when) + "</span></summary>"
        + '<div class="nv-logtx">' + esc(e.text || tw("nv.log.empty")) + "</div></details>";
    }).join("");
  }
  function askBar() {
    if (S.tab !== "ai" || S.mem) return "";
    var A = S.ai.ask, h = "";
    if (A.length) {
      var a = A[0];
      h += '<div class="nv-ask" role="status">' + ic("circle-alert", "c-ask") + '<button type="button" class="nv-ask-t" data-open="' + esc(a.id) + '"><b>' + esc(a.title) + ":</b> " + esc(a.reason || tw("nv.st.ask")) + "</button>"
        + (A.length > 1 ? '<span class="nv-ask-n">+' + (A.length - 1) + "</span>" : "") + "</div>";
    }
    // 0.426.0: with no report channel, reminders and loops still run on time but their results reach no one. Say so.
    var nt = S.notify || {}, bad = nt.ok === false, warn = !bad && nt.warn;
    if ((bad || warn) && S.ai.recurring.length) {
      h += '<div class="nv-ask" role="alert">' + ic("triangle-alert", "c-ask") + '<span class="nv-ask-t"><b>' + esc(tw(bad ? "nv.nochan.head" : "nv.chanerr.head")) + ":</b> "
        + esc(bad ? (nt.error || tw("nv.nochan.body")) : nt.warn) + '</span><button type="button" class="nv-btn sm" data-act="gochan">' + esc(tw("nv.nochan.go")) + "</button></div>";
    }
    if (S.ai.orch === "off" && S.ai.waiting) {
      h += '<div class="nv-ask" role="status">' + ic("pause", "c-ask") + '<span class="nv-ask-t">' + esc(tw("nv.orch.waiting", { n: S.ai.waiting })) + '</span><button type="button" class="nv-btn sm pri" data-act="orch" data-v="auto">' + esc(tw("nv.orch.on")) + "</button></div>";
    }
    return h;
  }

  // ---------- side column ----------
  function counts() {
    var c = {};
    lists().forEach(function (L) {
      var v = L[0];
      c[v] = v === "habit" ? M().recurring.filter(function (r) { return r.habit; }).length
        : v === "rep" ? M().recurring.filter(function (r) { return r.on && !r.habit; }).length : v === "err" ? S.ai.fails.filter(function (f) { return f.open; }).length
        : v === "log" ? "" : v === "done" ? items("done").length : items(v).filter(function (i) { return !FIN[i.st]; }).length;
    });
    return c;
  }
  function pins(kind) { try { return JSON.parse(lsGet("pins." + kind, "[]")) || []; } catch (e) { return []; } }
  function agentsList() {
    var P = pins("who"), busy = {};
    S.ai.items.forEach(function (i) { if (!FIN[i.st]) busy[i.who] = (busy[i.who] || 0) + 1; });
    var A = (S.agents || []).slice();
    if (!A.some(function (a) { return a.slug === CORE; })) A.unshift({ slug: CORE, name: "Javis Core" });
    // A chatbot whose assistant is not in this brain gets its own row once it owns a job (0.429.0).
    var owned = {};
    S.ai.items.concat(S.ai.recurring).forEach(function (i) { owned[i.who] = 1; });
    ((S.bots && S.bots.bots) || []).forEach(function (b) { if (owned["bot:" + b.id]) A.push({ slug: "bot:" + b.id, name: b.name }); });
    A.sort(function (a, b) { return (P.indexOf(b.slug) >= 0) - (P.indexOf(a.slug) >= 0) || (busy[b.slug] || 0) - (busy[a.slug] || 0); });
    return { list: A.map(function (a) { return { id: a.slug, name: a.name || a.slug, n: busy[a.slug] || 0, pin: P.indexOf(a.slug) >= 0, view: "who:" + a.slug, mark: avatar(a.slug, 18) }; }) };
  }
  function projectsList() {
    var busy = {};
    S.me.items.forEach(function (i) { if (!FIN[i.st] && i.proj) busy[i.proj] = (busy[i.proj] || 0) + 1; });
    var P = ((S.my && S.my.projects) || []).filter(function (p) { return !S.hidden["p:" + p.id]; }).slice();
    P.sort(function (a, b) { return (!!b.pinned - !!a.pinned) || ((a.order || 0) - (b.order || 0)); });
    return { list: P.map(function (p) { return { id: p.id, name: p.name, n: busy[p.id] || 0, pin: !!p.pinned, view: "proj:" + p.id, mark: tagMark(p.color), proj: true }; }) };
  }
  function groupHtml(phone) {
    var me = S.tab === "me", G = me ? projectsList() : agentsList(), more = me ? S.moreProj : S.moreWho, shown = more ? G.list : G.list.slice(0, PAGE);
    var h = '<div class="nv-sec"><span>' + esc(me ? tw("nv.projects") : tw("nv.agents")) + "</span>" + (me ? '<button type="button" class="nv-secb" data-act="pnew" aria-label="' + esc(tw("nv.p.new")) + '" title="' + esc(tw("nv.p.new")) + '">' + ic("plus") + "</button>" : "") + "</div>";
    if (phone) h += '<div class="nv-pcards">';
    h += shown.map(function (x) {
      if (phone) return '<button type="button" class="nv-pl" data-pl="' + esc(x.view) + '">' + x.mark + '<span class="nv-lbl">' + esc(x.name) + '</span><span class="nv-n">' + (x.n || "") + "</span>" + ic("chevron-right", "nv-chev") + "</button>";
      return '<div class="nv-lirow"' + (x.proj ? ' draggable="true" data-tagdrag="' + esc(x.id) + '"' : "") + '><button type="button" class="nv-li' + (S.view === x.view ? " on" : "") + '" data-view="' + esc(x.view) + '">' + x.mark + '<span class="nv-lbl">' + esc(x.name) + '</span><span class="nv-n">' + (x.n || "") + "</span></button>"
        + '<button type="button" class="nv-pin' + (x.pin ? " on" : "") + '" data-act="pin" data-id="' + esc(x.id) + '" data-v="' + (x.proj ? "proj" : "who") + '" aria-pressed="' + x.pin + '" aria-label="' + esc(x.pin ? tw("nv.a.unpin") : tw("nv.a.pin")) + '">' + ic("pin") + "</button>"
        + (x.proj ? '<button type="button" class="nv-pin" data-act="pmenu" data-id="' + esc(x.id) + '" aria-label="' + esc(tw("nv.a.more")) + '">' + ic("ellipsis") + "</button>" : "") + "</div>";
    }).join("");
    if (phone) h += "</div>";
    if (me && !G.list.length) h += '<button type="button" class="nv-more" data-act="pnew">' + ic("plus") + "<span>" + esc(tw("nv.p.new")) + "</span></button>";
    if (G.list.length > PAGE) h += '<button type="button" class="nv-more" data-act="' + (me ? "moreproj" : "morewho") + '">' + ic(more ? "chevron-up" : "chevron-down") + "<span>" + esc(more ? tw("nv.less") : tw("nv.more_n", { n: G.list.length - PAGE })) + "</span></button>";
    if (!me) h += '<div class="nv-orch"><span>' + ic("bot") + esc(tw("nv.orch.label")) + '</span><button type="button" class="nv-sw" role="switch" aria-checked="' + (S.ai.orch !== "off") + '" aria-label="' + esc(tw("nv.orch.label")) + '" data-act="orch" data-v="' + (S.ai.orch === "off" ? "auto" : "off") + '"><span></span></button></div>';
    return h;
  }
  function sideHtml() {
    var h = '<div class="nv-title">' + esc(tw("nv.title")) + "</div>";
    if (S.tab === "team") return h + crew().side(function (mark, name, n, view, warn) {
      return '<button type="button" class="nv-li' + (S.view === view ? " on" : "") + '" data-view="' + esc(view) + '">' + mark + '<span class="nv-lbl">' + esc(name) + '</span><span class="nv-n' + (warn ? " warn" : "") + '">' + (n || "") + "</span></button>";
    });
    if (S.mem && S.tab === "ai") return h;
    var c = counts();
    h += lists().map(function (L) {
      var n = c[L[0]];
      return '<button type="button" class="nv-li' + (S.view === L[0] ? " on" : "") + '" data-view="' + L[0] + '">' + ic(L[1], L[3]) + '<span class="nv-lbl">' + esc(tw(L[2])) + '</span><span class="nv-n' + ((L[0] === "over" || L[0] === "err") && n ? " warn" : "") + '">' + (n || "") + "</span></button>";
    }).join("");
    // 0.428.0: Stats closes the lists of both tabs.
    if (!S.mem) h += '<div class="nv-sep"></div><button type="button" class="nv-li' + (S.view === "stats" ? " on" : "") + '" data-view="stats">' + ic("chart-column", S.tab === "me" ? "c-stme" : "c-stai") + '<span class="nv-lbl">' + esc(tw("nv.sta.menu")) + "</span></button>";
    return h + groupHtml(false);
  }
  function tabsHtml() {
    var nMe = S.me.items.filter(function (i) { return !FIN[i.st] && !i.over && (i.date === today() || !i.date); }).length;
    var nAi = S.ai.items.filter(function (i) { return !FIN[i.st]; }).length, team = hasTeam(), T = [];
    var tab = function (id, lead, key, n, cls) {
      return '<button type="button" role="tab" data-act="tab" data-v="' + id + '" aria-selected="' + (S.tab === id) + '" class="' + (S.tab === id ? "on" : "") + '">' + lead + "<span>" + esc(tw(key)) + "</span>" + (n === "" ? "" : '<span class="nv-n' + (cls || "") + '">' + n + "</span>") + "</button>";
    };
    // 2026-11-04 (owner): short labels "Của Javis" / "Của tôi"; mine has no icon, only its count.
    // 0.428.0: Javis's tasks first (owner: opening the page shows what Javis is doing), then mine.
    if (!S.mem || S.bg) T.push(tab("ai", team && isPhone() ? "" : S.mem ? jmini() : avatar(CORE, 18), "nv.tab.ai_s", S.mem ? "" : nAi));
    T.push(tab("me", "", "nv.tab.me_s", nMe));
    // 2026-12-31: the red number is how many tasks need someone: stuck, handed back or late.
    if (team) T.push(tab("team", "", "nv.tab.team_s", S.tm.need || "", " nv-need"));
    return T.length < 2 ? "" : '<div class="nv-tabs' + (T.length > 2 ? " three" : "") + '" role="tablist">' + T.join("") + "</div>";
  }
  // ---------- draw only what changed, and only the layout on screen (2026-11-13) ----------
  // Measured on a phone-speed CPU with 170 tasks: one draw of the page writes 340 KB of HTML and blocks the page for
  // about 0.39 s. The page drew twice on every opening (the copy of the last visit, then the fresh answer, nearly always
  // the same), again on every poll (every 30 s, every 5 s while a task runs) and built the wide AND the phone layout
  // each time although only one is ever on screen.
  //
  // put(el, html) writes unless `html` is exactly what the last draw wrote into `el` AND nobody has touched the page
  // since. The second half matters: a click may change the page by hand ahead of the server (the tick of a checkbox),
  // and the draw that follows must put the server's truth back even when its HTML equals the last one. Every click,
  // key, edit, drop or paste inside the page sets S.touched (see mount), so only the passive draws (the poll, the fresh
  // answer behind the instant draw) can skip.
  // `keep`: a list. The task at the top of the screen stays where it is across the write (see holdRow below).
  function put(el, html, keep) {
    if (!el) return false;
    if (!S.touched && el.__nvHtml === html) return false;
    var at = keep ? holdRow(el) : null;
    el.innerHTML = html;
    el.__nvHtml = html;
    if (at) backToRow(el, at);
    return true;
  }
  // A redraw makes every card a new one. The cards above the screen then count with the height tasks.css assumes for a
  // card not drawn yet (content-visibility), no longer with their real one, so a list read halfway down would jump by
  // the difference. So the first task on screen is noted before the write and put back at the same height after it.
  // Nothing to do while the start of the list is on screen (the usual case: nothing above can shift).
  function scrollerOf(el) {
    for (var p = el.parentElement; p; p = p.parentElement) {
      var o = getComputedStyle(p).overflowY;
      if ((o === "auto" || o === "scroll") && p.scrollHeight > p.clientHeight + 1) return p;
    }
    return null;   // the window scrolls
  }
  function holdRow(el) {
    if (!el.getBoundingClientRect || typeof getComputedStyle !== "function") return null;
    var sc = scrollerOf(el), edge = sc ? sc.getBoundingClientRect().top : 0;
    if (el.getBoundingClientRect().top >= edge) return null;
    var rows = el.querySelectorAll("[data-open]"), lo = 0, hi = rows.length - 1, hit = -1;
    while (lo <= hi) {   // the rows stand in order: find the first one that reaches below the top edge
      var mid = (lo + hi) >> 1;
      if (rows[mid].getBoundingClientRect().bottom > edge) { hit = mid; hi = mid - 1; } else lo = mid + 1;
    }
    if (hit < 0) return null;
    var id = rows[hit].getAttribute("data-open"), nth = 0;
    for (var i = 0; i < hit; i++) if (rows[i].getAttribute("data-open") === id) nth++;   // the same task can stand twice
    return { sc: sc, id: id, nth: nth, y: rows[hit].getBoundingClientRect().top };
  }
  function backToRow(el, at) {
    var rows = el.querySelectorAll("[data-open]"), seen = 0;
    for (var i = 0; i < rows.length; i++) {
      if (rows[i].getAttribute("data-open") !== at.id) continue;
      if (seen++ < at.nth) continue;
      var d = rows[i].getBoundingClientRect().top - at.y;
      if (Math.abs(d) >= 1) { if (at.sc) at.sc.scrollTop += d; else window.scrollBy(0, d); }
      return;
    }
  }
  var SEARCH_WAIT_MS = 110;
  // The layouts switch at this width in tasks.css (.nv-desk / .nv-phone).
  function isPhone() { return window.innerWidth <= 760; }
  function renderDesk() {
    var D = S.root.querySelector(".nv-desk");
    put(D.querySelector(".nv-side"), sideHtml());
    put(D.querySelector(".nv-top"), tabsHtml());
    put(D.querySelector(".nv-askbox"), askBar());
    D.querySelector(".nv-search").hidden = S.view === "stats" || !!(S.mem && S.tab === "ai");   // 0.429.0: nothing to search on Stats
    var ph = tw(S.tab === "team" ? "nv.tm.search_ph" : "nv.search_ph"), qi = D.querySelector("#nvQ");
    if (qi.placeholder !== ph) { qi.placeholder = ph; qi.setAttribute("aria-label", ph); }
    put(D.querySelector(".nv-view"), viewHtml(S.view), true);
    fillBg(D);
    fitSide();
  }
  // An account's background work is drawn by its own small module into the tab (member-background.js).
  function fillBg(box) {
    var h = box.querySelector(".nv-mbg");
    if (h && !h.firstChild && window.JavisMemberBackground) window.JavisMemberBackground.inside(h);
  }
  // The layout that is not on screen holds nothing: no hidden copy of the list to build, parse and keep in memory.
  function clearDesk() {
    var D = S.root.querySelector(".nv-desk");
    put(D.querySelector(".nv-side"), ""); put(D.querySelector(".nv-view"), "");
  }
  function clearPhone() { put(S.root.querySelector(".nv-phone .nv-pbody"), ""); }
  function fitSide() {
    var s = S && S.root.querySelector(".nv-side");
    if (!s || window.innerWidth <= 760) return;
    var top = s.getBoundingClientRect().top;
    s.style.maxHeight = (window.innerHeight - Math.max(12, top) - 12) + "px";
  }

  // ---------- phone ----------
  function phoneHtml() {
    var P = S.phone;
    var bar = function (title, more) { return '<div class="nv-pbar"><button type="button" class="nv-back" data-pback="1" aria-label="' + esc(tw("nv.back")) + '">' + ic("chevron-left") + '</button><span class="nv-ptitle">' + esc(title) + "</span>" + (more || "<span></span>") + "</div>"; };
    if (S.mem && S.tab === "ai") return '<div class="nv-ppad"><div class="nv-mbg"></div></div>';
    if (P.screen === "detail") {
      var it = find(P.id);
      if (it && it.src === "team") return bar(crew().nameOf(it.pid), menuDefs(it).length ? '<button type="button" class="nv-back" data-act="menu" data-id="' + esc(it.id) + '" aria-label="' + esc(tw("nv.a.more")) + '">' + ic("ellipsis") + "</button>" : "") + '<div class="nv-ppad">' + detailHtml(it, true) + "</div>";
      var more = it && menuDefs(it).length ? '<button type="button" class="nv-back" data-act="menu" data-id="' + esc(it.id) + '" aria-label="' + esc(tw("nv.a.more")) + '">' + ic("ellipsis") + "</button>" : "";
      return bar(it ? (it.src === "gcal" ? tw("nv.g.src") : it.src === "mine" ? (proj(it.proj) || {}).name || tw("nv.tab.me") : agentName(it.who)) : "", more) + '<div class="nv-ppad">' + (it ? detailHtml(it, true) : "") + "</div>";
    }
    if (P.screen === "list") {
      var body = viewHtml(P.list).replace(/^<div class="nv-vh">[\s\S]*?<\/div>/, "");
      return bar(viewTitle(P.list)) + '<div class="nv-ppad">' + (P.list === "over" ? overBtn() : "") + body + "</div>";
    }
    if (S.tab === "team") return '<div class="nv-ppad">' + crew().home() + "</div>";
    var c = counts();
    var h = '<div class="nv-ppad">' + askBar() + (S.tab === "me" ? pulseHtml("home") : "") + '<div class="nv-pcards">';
    h += lists().map(function (L) { return '<button type="button" class="nv-pl" data-pl="' + L[0] + '">' + ic(L[1], L[3]) + '<span class="nv-lbl">' + esc(tw(L[2])) + '</span><span class="nv-n">' + (c[L[0]] || "") + "</span>" + ic("chevron-right", "nv-chev") + "</button>"; }).join("")
      + (S.mem ? "" : '<button type="button" class="nv-pl" data-pl="stats">' + ic("chart-column", S.tab === "me" ? "c-stme" : "c-stai") + '<span class="nv-lbl">' + esc(tw("nv.sta.menu")) + '</span><span class="nv-n"></span>' + ic("chevron-right", "nv-chev") + "</button>");
    return h + "</div>" + groupHtml(true) + "</div>";
  }
  function renderPhone() {
    var el = S.root.querySelector(".nv-phone");
    put(el.querySelector(".nv-ptabs"), tabsHtml());
    put(el.querySelector(".nv-pbody"), phoneHtml(), true);
    fillBg(el);
    var te = el.querySelector(".nv-titleed"); if (te) fitTA(te);
  }

  // ---------- detail ----------
  function find(id) {
    if (!S.ai || !id) return null;
    if (id.indexOf("t:") === 0) return (S.tm && S.tm.byId[id]) || null;
    var pools = id.indexOf("m") === 0 || id.indexOf("g:") === 0 ? [S.me] : [S.ai];
    for (var i = 0; i < pools.length; i++) {
      var m = pools[i];
      // A repeating job has both a recurring entry and an item under the same id: the entry wins (schedule, switch).
      var hit = m.recurring.find(function (r) { return r.id === id; }) || m.items.find(function (x) { return x.id === id; });
      if (hit) return hit;
    }
    return null;
  }
  function kv(label, value) { return '<div class="nv-kv"><span>' + esc(label) + "</span><span>" + value + "</span></div>"; }
  // The add form's tags: chips of the chosen ones and "+ Tags", which opens the same picker as the details.
  function formTags(f) {
    return '<div class="nv-fld"><span>' + esc(tw("nv.k.project")) + "</span>" + tagRow({ tags: f.tags || [] }, "new") + "</div>";
  }
  var DURS = [15, 30, 45, 60, 90, 120, 180, 240];
  var REMS = ["0", "5", "15", "30", "60"];
  var LVL = { suggest: "nv.lp.m_suggest", auto: "nv.lp.m_auto", full: "nv.lp.m_full" };
  var LP_NOTE = { suggest: "cs.si_level_note_suggest", auto: "cs.si_level_note_auto", full: "cs.si_level_note_full" };
  function toMin(hm) { var p = String(hm || "0:0").split(":"); return Number(p[0]) * 60 + Number(p[1] || 0); }
  function fromMin(m) { m = Math.max(0, Math.min(23 * 60 + 59, m)); return pad2(Math.floor(m / 60)) + ":" + pad2(m % 60); }
  function durTxt(m) { return m >= 60 ? tw("nv.ap.h", { h: Math.floor(m / 60) }) + (m % 60 ? " " + tw("nv.ap.m", { m: m % 60 }) : "") : tw("nv.ap.m", { m: m }); }
  function durSelect(cur, attr) {
    var L = DURS.indexOf(cur) >= 0 ? DURS : DURS.concat([cur]).sort(function (a, b) { return a - b; });
    return '<select class="nv-psel" ' + attr + ' aria-label="' + esc(tw("nv.ap.dur")) + '">' + L.map(function (m) { return '<option value="' + m + '"' + (m === cur ? " selected" : "") + ">" + esc(durTxt(m)) + "</option>"; }).join("") + "</select>";
  }
  function remSelect(cur, attr) {
    return '<select class="nv-psel" ' + attr + ' aria-label="' + esc(tw("nv.ap.remind")) + '">' + REMS.map(function (v) { return '<option value="' + v + '"' + (String(cur || "15") === v ? " selected" : "") + ">" + esc(v === "0" ? tw("nv.ap.no_remind") : tw("nv.ap.before", { n: v })) + "</option>"; }).join("") + "</select>";
  }
  function apptDetail(it, phone) {
    var t = it.raw, dur = Math.max(5, toMin(t.end) - toMin(t.time));
    var h = '<div class="nv-dhead nv-mhead"><i class="nv-abar big" style="background:' + esc(apptColor(it)) + '"></i><textarea class="nv-titleed" data-mtitle="' + esc(t.id) + '" rows="1" aria-label="' + esc(tw("nv.ap.what")) + '">' + esc(t.title) + "</textarea></div>"
      + (apptChip(it) ? "<div>" + apptChip(it) + "</div>" : "") + tagRow(t, t.id);
    h += '<div class="nv-sec2">'
      + '<button type="button" class="nv-kv nv-kvb" data-act="pick-date" data-id="' + esc(it.id) + '"><span>' + ic("clock") + esc(tw("nv.ap.start")) + "</span><span>" + esc(whenIso(it.date, t.time)) + "</span></button>"
      + '<label class="nv-kv"><span>' + ic("hourglass") + esc(tw("nv.ap.dur")) + "</span>" + durSelect(dur, 'data-adur="' + esc(t.id) + '"') + "</label>"
      + kv(tw("nv.ap.end"), esc(t.end || ""))
      + '<label class="nv-kv"><span>' + ic("bell") + esc(tw("nv.ap.remind")) + "</span>" + remSelect(t.remind, 'data-arem="' + esc(t.id) + '"') + "</label>"
      + '<label class="nv-kv"><span>' + ic("map-pin") + esc(tw("nv.ap.where")) + '</span><input class="nv-psel" data-aloc="' + esc(t.id) + '" value="' + esc(t.location || "") + '" placeholder="' + esc(tw("nv.ap.where_ph")) + '"></label>'
      + '<button type="button" class="nv-kv nv-kvb" data-act="pick-rep" data-id="' + esc(it.id) + '"><span>' + ic("repeat") + esc(tw("nv.k.repeat")) + "</span><span>" + esc(t.repeat ? repHuman(t.repeat) : tw("nv.f.rep_none")) + "</span></button></div>";
    if (t.prep) h += '<div class="nv-sec2"><div class="nv-from">' + avatar(CORE, 16) + esc(tw("nv.ap.prep_set")) + '</div><div class="nv-res">' + esc(t.prep) + "</div></div>";
    h += '<div class="nv-sec2"><textarea class="nv-ta" data-mnotes="' + esc(t.id) + '" placeholder="' + esc(notesPh()) + '" aria-label="' + esc(notesPh()) + '">' + esc(t.notes || "") + "</textarea>" + noteLinks(t) + "</div>";
    if (!phone) h += '<div class="nv-sec2"><div class="nv-acts">' + menuButtons(it) + "</div></div>";
    return h;
  }
  function mineDetail(it, phone) {
    if (it.appt && !(S.mem && it.raw.given)) return apptDetail(it, phone);
    if (S.mem && it.raw.given) return crew().mine(it, phone, "");
    var t = it.raw, rep = !!t.repeat, occ = it.occ || null, done = it.sc ? it.doneToday : it.st === "done";
    var h = '<div class="nv-dhead nv-mhead">' + (habitOn(t) ? habitCk(t, "big") : it.sc ? (done ? '<span class="nv-ck on big" data-act="uncheck" data-id="' + esc(it.id) + '" role="checkbox" aria-checked="true" tabindex="0" aria-label="' + esc(tw("nv.a.uncheck")) + '">' + ic("check") + "</span>" : '<span class="nv-ck big" data-act="check" data-id="' + esc(it.id) + '" role="checkbox" aria-checked="false" tabindex="0" aria-label="' + esc(tw("nv.a.check", { t: it.title })) + '"></span>') : ck(it).replace('class="nv-ck', 'class="nv-ck big'))
      + '<textarea class="nv-titleed" data-mtitle="' + esc(t.id) + '" rows="1" aria-label="' + esc(tw("nv.f.what")) + '">' + esc(t.title) + "</textarea></div>" + tagRow(t, t.id) + (S.mem ? "<!--state-->" : "");
    if (t.from_javis) h += '<div class="nv-from">' + avatar(CORE, 16) + esc(tw("nv.from_javis_long")) + "</div>";
    h += '<div class="nv-sec2">'
      + '<button type="button" class="nv-kv nv-kvb" data-act="pick-date" data-id="' + esc(it.id) + '"><span>' + ic("clock") + esc(tw("nv.k.when")) + "</span><span>" + esc(whenIso(occ && rep ? occ : t.date, t.time)) + "</span></button>"
      + '<button type="button" class="nv-kv nv-kvb" data-act="pick-rep" data-id="' + esc(it.id) + '"><span>' + ic("repeat") + esc(tw("nv.k.repeat")) + "</span><span>" + esc(rep ? repHuman(t.repeat) : tw("nv.f.rep_none")) + "</span></button>"
      + (rep && t.kind !== "appt" ? '<div class="nv-kv"><span>' + ic("flame", "c-habit") + esc(tw("nv.h.is_habit")) + '</span><button type="button" class="nv-sw" role="switch" aria-checked="' + habitOn(t) + '" aria-label="' + esc(tw("nv.h.is_habit")) + '" data-act="htog" data-id="m:' + esc(t.id) + '"><span></span></button></div>' : "") + "</div>";
    var acts = (done ? "" : '<button type="button" class="nv-btn pri" data-act="check" data-id="' + esc(it.id) + '">' + ic("check") + esc(tw("nv.a.done")) + "</button>")
      + '<button type="button" class="nv-btn" data-act="tojavis" data-id="' + esc(it.id) + '">' + avatar(CORE, 16) + esc(tw("nv.a.tojavis")) + "</button>";
    if (S.mem) {
      // Of its own list: nobody but the person sees a private task, not even as a number.
      var sw = function (icon, key, on, act_) { return '<div class="nv-kv"><span>' + ic(icon) + esc(tw(key)) + '</span><button type="button" class="nv-sw" role="switch" aria-checked="' + on + '" aria-label="' + esc(tw(key)) + '" data-act="' + act_ + '" data-id="' + esc(it.id) + '"><span></span></button></div>'; };
      h = h.replace(/<\/div>$/, (habitOn(t) ? "" : sw("lock", "nv.tm.private_l", !!t.private, "my-priv")) + (rep || done ? "" : sw("star", "nv.tm.star_l", starOn(it), "star")) + "</div>");
      acts = "";
    }
    h += subsHtml(t);
    if (acts) h += '<div class="nv-sec2"><div class="nv-acts">' + acts + "</div></div>";
    h += '<div class="nv-sec2"><textarea class="nv-ta" data-mnotes="' + esc(t.id) + '" placeholder="' + esc(notesPh()) + '" aria-label="' + esc(notesPh()) + '">' + esc(t.notes || "") + "</textarea>" + noteLinks(t) + "</div>";
    if (habitOn(t)) h += '<div class="nv-sec2">' + streakCard(t) + "</div>";
    if (!phone) h += '<div class="nv-sec2"><div class="nv-acts">' + menuButtons(it) + "</div></div>";
    return S.mem ? crew().mine(it, phone, h) : h;
  }
  // A Google Calendar event: read-only here, edited in Google.
  function gcalDetail(it, phone) {
    var t = it.raw;
    var h = '<div class="nv-dhead nv-mhead"><i class="nv-abar big" style="background:' + esc(apptColor(it)) + '"></i><h3>' + esc(it.title) + "</h3></div>"
      + (apptChip(it) ? "<div>" + apptChip(it) + "</div>" : "")
      + '<div class="nv-sec2">' + kv(tw("nv.ap.start"), esc(t.all_day ? dayLabel(it.date) + ", " + tw("nv.g.allday") : whenIso(it.date, it.time)))
      + (it.end ? kv(tw("nv.ap.end"), esc(it.end)) : "") + (t.location ? kv(tw("nv.ap.where"), esc(t.location)) : "")
      + kv(tw("nv.g.from"), esc(t.source || tw("nv.g.src"))) + "</div>"
      + '<div class="nv-sec2"><div class="nv-from">' + ic("lock") + esc(tw("nv.g.readonly")) + "</div></div>";
    if (!phone && t.link) h += '<div class="nv-sec2"><div class="nv-acts">' + menuButtons(it) + "</div></div>";
    return h;
  }
  function detailHtml(it, phone) {
    if (it.src === "gcal") return gcalDetail(it, phone);
    if (it.src === "team") return crew().detail(it, phone);
    if (it.src === "mine") return mineDetail(it, phone);
    var isRep = !!it.sc;
    var r = isRep ? it : S.ai.recurring.find(function (x) { return x.id === it.id; });
    var dchip = isRep ? "" : chip(it) + (it.unverified && it.st !== "done" ? '<span class="nv-chip s-ask">' + esc(tw("nv.st.unverified")) + "</span>" : "");
    var h = '<div class="nv-dhead">' + dchip + "<h3>" + esc(it.title) + "</h3>" + (it.desc && it.desc !== it.title ? '<div class="nv-desc">' + esc(it.desc) + "</div>" : "") + "</div>";
    var acts = "";
    if (isRep) {
      acts = it.running ? '<button type="button" class="nv-btn" data-act="rstop" data-id="' + esc(it.id) + '">' + ic("square") + esc(tw("nv.a.stop")) + "</button>"
        : '<button type="button" class="nv-btn pri" data-act="rrun" data-id="' + esc(it.id) + '"' + (it.on ? "" : " disabled") + ">" + ic("play") + esc(tw("nv.a.run")) + "</button>";
    } else if (it.st === "run") acts = '<button type="button" class="nv-btn" data-act="stop" data-id="' + esc(it.id) + '">' + ic("square") + esc(tw("nv.a.stop")) + "</button>";
    else if (it.src === "kanban" && it.st === "ask" && it.blockKind === "capability") acts = '<button type="button" class="nv-btn pri" data-act="grant" data-id="' + esc(it.id) + '">' + ic("key-round") + esc(tw("nv.a.grant")) + "</button>";
    // 2026-11-08: the acceptance check failed the result. Nothing to answer, so two choices instead of a reply box.
    // 2026-12-15: "Use the result" leads (a fix round already failed once), the same order as the assistant's card.
    else if (it.src === "kanban" && it.st === "ask" && it.blockKind === "acceptance_failed") acts = '<button type="button" class="nv-btn pri" data-act="accok" data-id="' + esc(it.id) + '">' + ic("check") + esc(tw("nv.a.accok")) + '</button><button type="button" class="nv-btn" data-act="accfix" data-id="' + esc(it.id) + '">' + ic("rotate-cw") + esc(tw("nv.a.accfix")) + "</button>";
    else if (it.src === "kanban" && it.st === "ask" && it.status === "review") acts = '<button type="button" class="nv-btn pri" data-act="approve" data-id="' + esc(it.id) + '">' + ic("check") + esc(tw("nv.a.approve")) + "</button>";
    // 2026-12-22: work handed over from someone who left waits for the owner to read it, then Run lets it go on.
    else if (it.src === "kanban" && it.st === "ask" && it.blockKind === "handover") acts = '<button type="button" class="nv-btn pri" data-act="run" data-id="' + esc(it.id) + '">' + ic("play") + esc(tw("nv.a.run")) + "</button>";
    else if (!FIN[it.st] && it.st !== "ask") acts = '<button type="button" class="nv-btn pri" data-act="run" data-id="' + esc(it.id) + '">' + ic("play") + esc(it.st === "calm" ? tw("nv.a.retry") : tw("nv.a.run")) + "</button>";
    var prog = isRep ? (it.on ? tw("nv.rep.next", { t: it.next ? whenText(it.next) : "-" }) : tw("nv.rep.off"))
      : it.st === "done" ? (it.result || tw("nv.log.empty")) : it.st === "ask" ? (it.reason || tw("nv.st.ask")) : it.st === "calm" ? (it.reason || tw("nv.st.calm"))
      : it.st === "run" ? tw("nv.st.run") : it.st === "cancel" ? tw("nv.st.cancel") : it.st === "queue" ? tw("nv.prog.queue") : tw("nv.prog.sched");
    var warn = it.unverified ? '<div class="nv-note c-ask">' + esc(tw("nv.acc.unverified")) + "</div>" : "";
    h += '<div class="nv-sec2"><div class="nv-cap">' + esc(it.st === "done" ? tw("nv.cap.result") : it.blockKind === "acceptance_failed" && it.st === "ask" ? tw("nv.acc.cap") : tw("nv.cap.progress")) + '</div>' + warn + '<div class="nv-res">' + esc(prog) + "</div>" + (acts ? '<div class="nv-acts">' + acts + "</div>" : "") + "</div>";
    // 2026-11-21: steps only the owner can do (listen, approve, upload a file past a tool's cap), set aside by the
    // specifier or the checker instead of failing the job over them.
    var left = !isRep && it.src === "kanban" ? ((it.raw && it.raw.metadata) || {}).handoff : null;
    if (left && left.length) {
      h += '<div class="nv-sec2"><div class="nv-cap">' + esc(tw("nv.handoff.cap")) + '</div><ul class="nv-left">'
        + left.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul></div>";
    }
    if (!isRep && it.src === "kanban" && it.st === "ask" && it.blockKind === "needs_input") {
      h += '<form class="nv-sec2 nv-answer" data-answer="' + esc(it.id) + '"><label class="nv-cap" for="nvAns">' + esc(tw("nv.answer")) + '</label><textarea id="nvAns" class="nv-ta" required></textarea><div class="nv-acts"><button type="submit" class="nv-btn pri">' + esc(tw("nv.send")) + "</button></div></form>";
    }
    var info = "";
    if (!isRep && it.date) info += kv(tw("nv.k.when"), esc(dayLabel(it.date) + (it.time ? ", " + it.time : "")));
    if (r) info += kv(tw("nv.k.repeat"), esc(r.sc));
    info += kv(tw("nv.k.who"), '<span class="nv-who">' + avatar(it.who, 16) + esc(agentName(it.who)) + "</span>");
    info += kv(tw("nv.k.how"), esc(it.mode === "remind" ? tw("nv.mode.remind") : tw("nv.mode.do")));
    // 0.426.0: the permission level a reminder or loop runs at, as the old Scheduled cards showed it.
    var lvl = it.src === "loop" ? (it.raw || {}).mode : it.src === "reminder" && it.mode !== "remind" ? ((it.raw || {}).muc_quyen || "full") : "";
    if (lvl) info += kv(tw("nv.lp.mode"), '<span class="nv-lvl' + (lvl === "full" ? " full" : "") + '">' + esc(tw(LVL[lvl] || LVL.full)) + "</span>");
    info += kv(tw("nv.k.kind"), esc(tw({ kanban: "nv.src.kanban", reminder: "nv.src.reminder", loop: "nv.src.loop", watch: "nv.src.watch" }[it.src] || "nv.src.kanban")));
    if (r) info += '<div class="nv-kv"><span>' + esc(tw("nv.k.on")) + '</span><button type="button" class="nv-sw" role="switch" aria-checked="' + r.on + '" aria-label="' + esc(tw("nv.k.on")) + '" data-act="rtog" data-id="' + esc(r.id) + '"><span></span></button></div>';
    h += '<div class="nv-sec2">' + info + "</div>";
    if (it.st === "done" && it.src === "kanban") {
      h += '<form class="nv-sec2 nv-answer" data-follow="' + esc(it.id) + '"><label class="nv-cap" for="nvFu">' + esc(tw("nv.follow")) + '</label><textarea id="nvFu" class="nv-ta" placeholder="' + esc(tw("nv.follow_ph")) + '" required></textarea><div class="nv-acts"><button type="submit" class="nv-btn pri">' + esc(tw("nv.send")) + "</button></div></form>";
    }
    if (!phone) h += '<div class="nv-sec2"><div class="nv-acts">' + menuButtons(it) + "</div></div>";
    return h;
  }
  function drawerHtml(it) {
    return '<div class="nv-scrim" data-act="close"></div><aside class="nv-drawer" role="dialog" aria-modal="true" aria-label="' + esc(tw("nv.detail")) + '">'
      + '<div class="nv-dh"><span>' + (it.src === "team" ? crew().face(it.pid, 26) + esc(crew().nameOf(it.pid)) : it.src === "mine" || it.src === "gcal" ? ic("circle-user") + esc(tw("nv.tab.me")) : esc(tw("nv.detail"))) + '</span><button type="button" class="nv-x" data-act="close" aria-label="' + esc(tw("nv.close")) + '">' + ic("x") + "</button></div>" + detailHtml(it) + "</aside>";
  }

  // ---------- menu ⋯ ----------
  function menuDefs(it) {
    var isRep = !!it.sc, src = it.src, out = [];
    if (src === "gcal") return it.raw && it.raw.link ? [["gopen", "external-link", "nv.g.open"]] : [];
    if (src === "team") return crew().menu(it);
    if (S.mem) return it.raw.given ? [] : [["edit", "pencil", "nv.a.edit"], ["del", "trash-2", "nv.a.del"]];
    if (src === "mine") {
      if (it.id.indexOf("mo:") === 0 || it.id.indexOf("md:") === 0) return [["open", "pencil", "nv.a.edit"]];
      out.push(["edit", "pencil", "nv.a.edit"]);
      if (!it.appt) out.push(["tojavis", "bot", "nv.a.tojavis"]);
      if ((S.brains || []).length > 1) { out.push(["move", "arrow-right-left", "nv.a.move"]); out.push(["copy", "copy", "nv.a.copy"]); }
      out.push(["del", "trash-2", "nv.a.del"]);
      return out;
    }
    if ((src === "reminder" && (isRep || !FIN[it.st])) || src === "loop") out.push(["edit", "pencil", "nv.a.edit"]);
    if (isRep && src === "reminder") out.push(["skip", "skip-forward", "nv.a.skip"]);
    if (isRep) out.push(["rtog", it.on ? "pause" : "play", it.on ? "nv.a.pause" : "nv.a.resume"]);
    if (!isRep && (src === "kanban" || src === "reminder") && !FIN[it.st]) out.push(["cancel", "circle-x", "nv.a.cancel"]);
    if ((src === "kanban" || src === "reminder") && !FIN[it.st] && it.st !== "run") out.push(["tome", "circle-user", "nv.a.tome"]);
    if ((src === "reminder" || src === "loop") && !FIN[it.st] && (S.brains || []).length > 1) out.push(["move", "arrow-right-left", "nv.a.move"]);
    out.push(["del", "trash-2", "nv.a.del"]);
    return out;
  }
  function menuButtons(it) {
    // The drawer of my task already has "Give to Javis" next to Done.
    return menuDefs(it).filter(function (m) { return !(it.src === "mine" && m[0] === "tojavis"); }).map(function (m) { return '<button type="button" class="nv-btn sm' + (m[0] === "del" ? " ghost danger" : "") + '" data-act="m-' + m[0] + '" data-id="' + esc(it.id) + '">' + ic(m[1]) + esc(tw(m[2])) + "</button>"; }).join("");
  }

  // ---------- sheets: menu, brains, project, date picker, repeat picker ----------
  function sheetFrame(title, body) {
    return '<div class="nv-sheet-scrim" data-act="sheetclose"></div><div class="nv-sheet" role="dialog" aria-modal="true" aria-label="' + esc(title) + '"><div class="nv-sheet-h"><b>' + esc(title) + '</b><button type="button" class="nv-x" data-act="sheetclose" aria-label="' + esc(tw("nv.close")) + '">' + ic("x") + "</button></div>" + body + "</div>";
  }
  function sheetHtml() {
    var sh = S.sheet;
    if (!sh) return "";
    if (sh.kind === "date") return sheetFrame(tw("nv.k.when"), datePickerHtml(sh));
    if (sh.kind === "rep") return sheetFrame(tw("nv.k.repeat"), repPickerHtml(sh));
    if (sh.kind === "project") return sheetFrame(sh.id ? tw("nv.p.edit") : tw("nv.p.new"), projectFormHtml(sh));
    if (sh.kind === "pmenu") {
      var p = proj(sh.id); if (!p) return "";
      var nb = tagNeighbours(p.id);
      return sheetFrame(p.name, '<div class="nv-sheet-b"><button type="button" class="nv-mi" data-act="pedit" data-id="' + esc(p.id) + '">' + ic("pencil") + esc(tw("nv.p.edit")) + "</button>"
        + (nb.up ? '<button type="button" class="nv-mi" data-act="pmove" data-id="' + esc(p.id) + '" data-v="-1">' + ic("arrow-up") + esc(tw("nv.t.up")) + "</button>" : "")
        + (nb.down ? '<button type="button" class="nv-mi" data-act="pmove" data-id="' + esc(p.id) + '" data-v="1">' + ic("arrow-down") + esc(tw("nv.t.down")) + "</button>" : "")
        + '<button type="button" class="nv-mi danger" data-act="pdel" data-id="' + esc(p.id) + '">' + ic("trash-2") + esc(tw("nv.p.del")) + "</button></div>");
    }
    if (sh.kind === "tags") {
      var cur = sh.id === "new" ? (S.form.tags || []) : tagsOf(mineTask(sh.id) || {}), P = projectsList().list;
      return sheetFrame(tw("nv.t.pick"), '<div class="nv-sheet-b">' + (P.length ? P.map(function (x) {
        var on = cur.indexOf(x.id) >= 0;
        return '<button type="button" class="nv-mi nv-tagmi" data-act="tagtog" data-id="' + esc(sh.id) + '" data-v="' + esc(x.id) + '" role="checkbox" aria-checked="' + on + '">' + x.mark + '<span class="nv-lbl">' + esc(x.name) + "</span>" + (on ? ic("check", "c-ok") : "") + "</button>";
      }).join("") : '<div class="nv-empty">' + esc(tw("nv.t.none")) + "</div>")
        + '<form class="nv-subadd nv-tagnew" data-tagnew="' + esc(sh.id) + '">' + ic("plus") + '<input placeholder="' + esc(tw("nv.t.new_ph")) + '" aria-label="' + esc(tw("nv.t.new_ph")) + '" enterkeyhint="done"></form></div>');
    }
    if (sh.kind === "people") return crew().peopleSheet(sh);
    if (sh.kind === "why") return crew().whySheet(sh);
    if (sh.kind === "clean") return sheetFrame(tw("nv.pu.cs_title"), cleanSheetHtml());
    if (sh.kind === "morning") return sheetFrame(tw("nv.pu.m_title"), morningHtml());
    if (sh.kind === "cel") return celHtml(sh);
    if (sh.kind === "stuck") return stuckHtml(sh);
    if (sh.kind === "note") {
      return sheetFrame(tw("nv.ln.title"), '<div class="nv-sheet-b"><div class="nv-search nv-nlq">' + ic("search") + '<input type="search" data-nlq="' + esc(sh.id) + '" autocomplete="off" placeholder="' + esc(tw("nv.ln.ph")) + '" aria-label="' + esc(tw("nv.ln.ph")) + '" value="' + esc(sh.q || "") + '"></div>'
        + '<div class="nv-nlres">' + noteResults(sh) + "</div></div>");
    }
    var it = find(sh.id);
    if (!it) return "";
    if (sh.kind === "move" || sh.kind === "copy") {
      var others = (S.brains || []).filter(function (b) { return b.path !== brain() && !(brain() === "brain" && b.def); });
      return sheetFrame(it.title, '<div class="nv-sheet-b">' + others.map(function (b) { return '<button type="button" class="nv-mi" data-act="' + sh.kind + '-to" data-id="' + esc(it.id) + '" data-v="' + esc(b.path) + '">' + ic("brain") + esc(b.name) + "</button>"; }).join("") + "</div>");
    }
    return sheetFrame(it.title, '<div class="nv-sheet-b">' + menuDefs(it).map(function (m) { return '<button type="button" class="nv-mi' + (m[0] === "del" ? " danger" : "") + '" data-act="m-' + m[0] + '" data-id="' + esc(it.id) + '">' + ic(m[1]) + esc(tw(m[2])) + "</button>"; }).join("") + "</div>");
  }
  // A new tag takes the first colour no tag uses yet (blue first, the old default), then cycles.
  function freeColor() {
    var used = ((S.my && S.my.projects) || []).map(function (p) { return String(p.color).toLowerCase(); });
    var order = COLORS.slice(5).concat(COLORS.slice(0, 5));
    return order.find(function (c) { return used.indexOf(c) < 0; }) || order[used.length % order.length];
  }
  function mineTask(id) { return ((S.my && S.my.tasks) || []).find(function (x) { return x.id === id; }) || null; }
  // Move up/down only inside its group: pinned tags stay above the others.
  function tagNeighbours(id) {
    var L = projectsList().list, i = L.findIndex(function (x) { return x.id === id; });
    return { L: L, i: i, up: i > 0 && L[i - 1].pin === L[i].pin, down: i >= 0 && i < L.length - 1 && L[i + 1].pin === L[i].pin };
  }
  function reorderTags(ids) { return act(mine({ __url: "/my-tasks/project", order_ids: ids }), tw("nv.t.moved")); }
  function noteResults(sh) {
    if (!sh.q) return "";
    if (!sh.res) return '<div class="nv-empty pg-loading">' + esc(tw("common.loading")) + "</div>";
    if (!sh.res.length) return '<div class="nv-empty">' + esc(tw("nv.ln.none")) + "</div>";
    return sh.res.map(function (r) {
      return '<button type="button" class="nv-mi" data-act="nlpick" data-id="' + esc(sh.id) + '" data-v="' + esc(r.target) + '">' + ic("file-text") + '<span class="nv-lbl">' + esc(r.name) + '<small class="nv-nlp">' + esc(r.path) + "</small></span></button>";
    }).join("");
  }
  var NOTE_EXT = /\.(md|markdown|txt|pdf|html?|csv|docx?|xlsx?|pptx?|png|jpe?g|gif|webp|svg)$/i;
  // A note is linked by its name ([[Note]], the way the chat and the editor resolve it); any other file by its path.
  async function searchNotes(id, q) {
    var enc = encodeURIComponent(brain()), h0 = await brainHome();
    var r = await getJSON("/files/search?brain=" + enc + "&q=" + encodeURIComponent(q) + "&limit=40");
    if (!S || !S.sheet || S.sheet.kind !== "note" || S.sheet.q !== q) return;
    var home = h0 ? h0 + "/" : "";
    // Only what a person opens to read (notes, documents, images), not the app's own data files.
    S.sheet.res = ((r && r.items) || []).filter(function (x) { return x && x.type !== "dir" && x.path && NOTE_EXT.test(x.name || x.path); }).map(function (x) {
      var path = String(x.path).replace(/\\/g, "/"); if (home && path.indexOf(home) === 0) path = path.slice(home.length);
      var name = x.name || path.split("/").pop(), md = /\.md$/i.test(name);
      return { name: md ? name.replace(/\.md$/i, "") : name, path: path, target: md ? name.replace(/\.md$/i, "") : path };
    }).slice(0, 20);
    var box = S.root.querySelector(".nv-nlres"); if (box) box.innerHTML = noteResults(S.sheet);
  }
  function projectFormHtml(sh) {
    return '<form class="nv-pform" data-pform="1"><input class="nv-inp" id="nvPName" required placeholder="' + esc(tw("nv.p.name_ph")) + '" value="' + esc(sh.name || "") + '" aria-label="' + esc(tw("nv.p.name_ph")) + '">'
      + '<div class="nv-colors" role="radiogroup" aria-label="' + esc(tw("nv.p.color")) + '">' + COLORS.map(function (c) { return '<button type="button" role="radio" class="nv-color' + (sh.color === c ? " on" : "") + '" style="background:' + c + '" data-act="pcol" data-v="' + c + '" aria-checked="' + (sh.color === c) + '" aria-label="' + c + '"></button>'; }).join("") + "</div>"
      + '<div class="nv-acts end"><button type="button" class="nv-btn ghost" data-act="sheetclose">' + esc(tw("nv.cancel")) + '</button><button type="submit" class="nv-btn pri">' + esc(tw("nv.save")) + "</button></div></form>";
  }
  // Date picker: icon-only quick picks (no date first), a Monday-first month, a 30-minute time list plus "other time".
  function datePickerHtml(sh) {
    var d = sh.d, t = today(), mon = (function () { var x = new Date(t + "T12:00:00"); var k = (8 - x.getDay()) % 7 || 7; return addDays(t, k); })();
    var quick = [["", "inbox", "nv.dp.none"], [t, "sun", "nv.d.today"], [addDays(t, 1), "sunrise", "nv.d.tom"], [mon, "calendar", "nv.dp.monday"]];
    var h = '<div class="nv-dpq">' + quick.map(function (x) { return '<button type="button" class="nv-dpb' + ((d.date || "") === x[0] ? " on" : "") + '" data-act="dp-set" data-v="' + x[0] + '" aria-label="' + esc(tw(x[2])) + '" title="' + esc(tw(x[2])) + '">' + ic(x[1]) + "</button>"; }).join("") + "</div>";
    var vm = d.vm, first = new Date(vm + "-01T12:00:00"), lead = (first.getDay() + 6) % 7, nd = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
    h += '<div class="nv-dpm"><button type="button" class="nv-x" data-act="dp-mon" data-v="-1" aria-label="' + esc(tw("nv.dp.prev")) + '">' + ic("chevron-left") + "</button><b>" + esc(first.toLocaleDateString(LOC(), { month: "long", year: "numeric" })) + '</b><button type="button" class="nv-x" data-act="dp-mon" data-v="1" aria-label="' + esc(tw("nv.dp.next")) + '">' + ic("chevron-right") + "</button></div>";
    h += '<div class="nv-dpg">' + [1, 2, 3, 4, 5, 6, 0].map(function (k) { return '<span class="nv-dpw">' + esc(tw(WD_KEYS[k])) + "</span>"; }).join("");
    for (var i = 0; i < lead; i++) h += "<span></span>";
    for (var n = 1; n <= nd; n++) {
      var iso = vm + "-" + pad2(n);
      h += '<button type="button" class="nv-dpd' + (iso === d.date ? " on" : "") + (iso === t ? " tdy" : "") + (iso < t ? " past" : "") + '" data-act="dp-set" data-v="' + iso + '">' + n + "</button>";
    }
    h += "</div>";
    var times = '<option value="">' + esc(tw("nv.f.no_time")) + "</option>";
    for (var k = 0; k < 48; k++) { var tt = pad2(Math.floor(k / 2)) + ":" + (k % 2 ? "30" : "00"); times += '<option' + (tt === d.time ? " selected" : "") + ">" + tt + "</option>"; }
    if (d.time && !/:(00|30)$/.test(d.time)) times += "<option selected>" + esc(d.time) + "</option>";
    h += '<div class="nv-dpt"><label>' + ic("clock") + '<select class="nv-inp" data-dp="time"' + (d.date ? "" : " disabled") + ">" + times + '</select></label><input type="time" class="nv-inp" data-dp="other" aria-label="' + esc(tw("nv.dp.other")) + '" title="' + esc(tw("nv.dp.other")) + '"' + (d.date ? "" : " disabled") + "></div>";
    return h + '<div class="nv-acts two"><button type="button" class="nv-btn ghost" data-act="dp-clear">' + esc(tw("nv.dp.clear")) + '</button><button type="button" class="nv-btn pri" data-act="dp-ok">' + esc(tw("nv.dp.ok")) + "</button></div>";
  }
  // Repeat picker: "Every [n] [unit]", weekday circles for weeks. Minutes and hours only for Javis jobs.
  function repPickerHtml(sh) {
    var r = sh.r, units = sh.javis ? ["min", "hour", "day", "week", "month", "year"] : ["day", "week", "month", "year"];
    var h = '<div class="nv-rp"><span>' + esc(tw("nv.rp.every")) + '</span><input type="number" class="nv-inp nv-rpn" min="1" max="365" value="' + (r.n || 1) + '" data-rp="n" aria-label="' + esc(tw("nv.rp.n")) + '"><select class="nv-inp" data-rp="unit" aria-label="' + esc(tw("nv.rp.unit")) + '">'
      + units.map(function (u) { return '<option value="' + u + '"' + (r.unit === u ? " selected" : "") + ">" + esc(tw(RP_KEYS[u])) + "</option>"; }).join("") + "</select></div>";
    if (r.unit === "week") {
      h += '<div class="nv-wds">' + [1, 2, 3, 4, 5, 6, 0].map(function (d) { var on = (r.days || []).indexOf(d) >= 0; return '<button type="button" class="nv-wd' + (on ? " on" : "") + '" data-act="rp-day" data-v="' + d + '" aria-pressed="' + on + '">' + esc(tw(WD_KEYS[d])) + "</button>"; }).join("") + "</div>";
    }
    return h + '<div class="nv-acts two"><button type="button" class="nv-btn ghost" data-act="rp-clear">' + esc(tw("nv.rp.clear")) + '</button><button type="button" class="nv-btn pri" data-act="rp-ok">' + esc(tw("nv.dp.ok")) + "</button></div>";
  }

  // ---------- habits: list head, mascot, checkbox, streak card (0.424.0) ----------
  // The mascot is Javis's own star (dashboard/pet.js): all feeling sits in the eyes, no mouth.
  var PET_STAR = "M145 81 Q160 59.4 175 81 L177.9 85.1 Q195.8 110.7 225.8 119.9 L230.6 121.3 Q255.7 128.9 239.8 149.8 L236.8 153.8 Q217.9 178.8 218.5 210.1 L218.6 215.1 Q219.1 241.4 194.3 232.8 L189.6 231.1 Q160 220.8 130.4 231.1 L125.7 232.8 Q100.9 241.4 101.4 215.1 L101.5 210.1 Q102.1 178.8 83.2 153.8 L80.2 149.8 Q64.3 128.9 89.4 121.3 L94.2 119.9 Q124.2 110.7 142.1 85.1 Z";
  var PET_EYES = {
    neutral: '<ellipse rx="7.2" ry="17.5"/>', curious: '<ellipse cy="-2" rx="8.4" ry="21"/>', excited: '<ellipse cy="-1" rx="9.2" ry="22.5"/>',
    happy: '<path class="pl" d="M-9 6 Q0 -7 9 6"/>', sleepy: '<path class="pl" d="M-9 6 H9"/>',
    // 2026-11-04 (owner): both half-closed eyes on one level; the old 5px step read as a lopsided face.
    suspicious: '<path class="pl" d="M-9 -1 H9"/>',
    wink: ['<path class="pl" d="M-9 3 Q0 -7 9 3"/>', '<ellipse rx="7.2" ry="17.5"/>'],
    love: '<path d="M0 11 C-15 0 -13 -13 -5.5 -13 C-2 -13 0 -10 0 -7.5 C0 -10 2 -13 5.5 -13 C13 -13 15 0 0 11 Z"/>',
    gang: ['<path class="pl" d="M-8 -9 L6 0 L-8 9"/>', '<path class="pl" d="M8 -9 L-6 0 L8 9"/>']
  };
  // Javis's own star, small and still (owner, 2026-11-04: "Javis" in the add form shows the star, not an avatar).
  function jmini() {
    return '<svg class="nv-jmini" viewBox="56 50 208 200" aria-hidden="true"><path d="' + PET_STAR + '" fill="#fd6100"/><g fill="#201e1e"><ellipse cx="145" cy="156" rx="9" ry="20"/><ellipse cx="175" cy="156" rx="9" ry="20"/></g></svg>';
  }
  function jstar(mood) {
    var e = PET_EYES[mood] || PET_EYES.neutral, L = typeof e === "string" ? e : e[0], R = typeof e === "string" ? e : e[1];
    // Eyes centred on the star, with a light glance (4px) toward the bubble when they are open; lines stay centred.
    var flat = /sleepy|love/.test(mood), dx = flat || mood === "suspicious" ? 0 : 4, dy = flat ? 6 : mood === "suspicious" ? 1 : -4;
    return '<svg class="nv-star m-' + mood + '" viewBox="56 50 208 200" aria-hidden="true"><path d="' + PET_STAR + '" fill="#fd6100"/><g class="je"><g transform="translate(' + (145 + dx) + " " + (160 + dy) + ')">' + L + '</g><g transform="translate(' + (175 + dx) + " " + (160 + dy) + ')">' + R + "</g></g>"
      // Sleepy (owner, 2026-11-04): a small "z Z" drifting up over the head.
      + (mood === "sleepy" ? '<g class="zz"><text class="z1" x="206" y="100">z</text><text class="z2" x="226" y="72">Z</text></g>' : "") + "</svg>";
  }
  var FLAME = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5c.6 3.4 5.5 6 5.5 11.2A5.6 5.6 0 0 1 12 19.5a5.6 5.6 0 0 1-5.5-5.8c0-2.6 1.4-4.2 2.6-5.4.2 1.8 1 2.9 2.2 3.4C11 9 11 5.6 12 2.5z"/></svg>';
  // The tick of a habit: a ring; an icy dot while frozen; a dashed ring on a rest day; a flame when done.
  function habitCk(t, cls) {
    var k = habitCalc(t, today()), on = k.doneToday, ice = !on && k.frozen;
    if (k.rest && !on) return '<span class="nv-hck rest' + (cls ? " " + cls : "") + (ice ? " ice" : "") + '" data-act="hrest" data-id="m:' + esc(t.id) + '" role="img" aria-label="' + esc(tw("nv.h.rest_aria", { t: t.title })) + '" title="' + esc(tw("nv.h.rest_t")) + '"><i class="hx-ring' + (ice ? " icy" : "") + '"></i></span>';
    var lit = on && S.lit && S.lit.id === t.id ? S.lit : null;
    var fx = lit ? (lit.ice ? '<i class="hx-ring icy hx-melt"></i>' : "") + '<i class="hx-wave"></i>' : "";
    return '<span class="nv-hck' + (cls ? " " + cls : "") + (on ? " on" : ice ? " ice" : "") + (lit ? " lit" + (lit.ice ? " thaw" : "") : "") + '" data-act="' + (on ? "uncheck" : "check") + '" data-id="m:' + esc(t.id) + '" role="checkbox" aria-checked="' + on + '" tabindex="0" aria-label="' + esc(on ? tw("nv.a.uncheck") : tw("nv.h.tick", { t: t.title })) + '" title="' + esc(on ? tw("nv.h.lit_t") : ice ? tw("nv.h.ice_t") : tw("nv.h.tick_t")) + '">'
      + (on ? FLAME : '<i class="hx-ring' + (ice ? " icy" : "") + '"></i>') + fx + "</span>";
  }
  function stkBadge(t) {
    var k = habitCalc(t, today()); if (!k || !k.cur) return "";
    return '<span class="nv-stkb' + (k.frozen ? " ice" : k.doneToday || k.rest ? "" : " dim") + '">' + (k.frozen ? ic("snowflake") : FLAME) + k.cur + "</span>";
  }
  function habitHead() {
    var st = habitStats(S.my.tasks, today()); if (!st.H.length) return "";
    var M = habitLines(st, today(), S.my.coach), i = (S.hmsg || 0) % M.length;
    var wkc = st.wk >= 80 ? "ok" : st.wk >= 50 ? "mid" : st.wk > 0 ? "low" : "off";
    var tile = function (icon, cls, v, lb) { return '<div class="nv-hs-t ' + cls + '">' + icon + "<b>" + esc(v) + "</b><span>" + esc(lb) + "</span></div>"; };
    var h = '<div class="nv-hs">' + tile(FLAME, st.due && st.done === st.due ? "f" : "f off", st.due ? st.done + "/" + st.due : tw("nv.h.rest_short"), tw("nv.d.today"))
      + tile(ic("snowflake"), st.ice ? "i" : "i off", st.ice, tw("nv.h.frozen")) + tile(ic("trophy"), st.top && st.top.k.cur ? "tr" : "tr off", st.top ? st.top.k.cur : 0, tw("nv.h.longest"))
      + tile(ic("circle-check"), wkc, st.wk + "%", tw("nv.h.week")) + "</div>";
    if (!S.hmsgHide) {
      h += '<div class="nv-talk">' + jstar(M[i].mood) + '<div class="nv-bub" aria-live="polite"><span class="nv-bubs">' + M.map(function (m, n) { return '<span class="nv-bubt' + (n === i ? " on" : "") + '"' + (n === i ? "" : ' aria-hidden="true"') + ">" + esc(m.tx) + "</span>"; }).join("") + "</span>"
        + (M.length > 1 ? '<button type="button" class="nv-bubn" data-act="hmsg" aria-label="' + esc(tw("nv.h.next_line")) + '">' + M.map(function (_, n) { return "<i" + (n === i ? ' class="on"' : "") + "></i>"; }).join("") + ic("chevron-right") + "</button>" : "")
        + '</div><button type="button" class="nv-x nv-bubx" data-act="hmsgx" aria-label="' + esc(tw("nv.h.hide_line")) + '">' + ic("x") + "</button></div>";
    }
    return h;
  }
  function habitRow(r) {
    var t = r.raw, k = habitCalc(t, today());
    var nx = k.rest && !k.doneToday ? tw("nv.h.rest_today") + (k.next ? " · " + tw("nv.rep.next", { t: whenIso(k.next, t.time) }) : "")
      : k.doneToday ? tw("nv.rep.done_today") + (k.next ? " · " + tw("nv.rep.next", { t: whenIso(k.next, t.time) }) : "") : tw("nv.rep.next", { t: whenIso(today(), t.time) });
    return '<div class="nv-rrow habit">' + habitCk(t, "big") + '<button type="button" class="nv-grow" data-open="' + esc(r.id) + '"><span class="nv-ti">' + esc(r.title) + stkBadge(t) + '</span><span class="nv-sc">' + esc(r.sc) + '</span><span class="nv-nx">' + esc(nx) + "</span></button>"
      + "</div>";
  }
  function habitView() {
    var H = S.me.recurring.filter(function (r) { return r.habit && (!q() || r.title.toLowerCase().indexOf(q()) >= 0); });
    var key = function (r) { var t = r.raw, k = habitCalc(t, today()); return (k.rest && !k.doneToday ? "1" : "0") + (usualTime(t) || t.time || "99:99"); };
    H.sort(function (a, b) { return key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0; });
    return habitHead() + (H.length ? H.map(habitRow).join("") : '<div class="nv-empty">' + esc(tw("nv.h.empty")) + "</div>");
  }
  // The streak card under a habit's details: big number, three tiles, a month calendar (rest days thread the chain),
  // the reminder choice, and what Javis has learned about it.
  function streakCard(t) {
    var k = habitCalc(t, today()); if (!k) return "";
    var td = today(), off = S.stkOff || 0, base = new Date(td + "T12:00:00"); base.setDate(1); base.setMonth(base.getMonth() + off);
    var Y = base.getFullYear(), Mo = base.getMonth(), first = isoOf(base), nDays = new Date(Y, Mo + 1, 0).getDate(), lead = (base.getDay() + 6) % 7;
    var startM = (t.habit.start || k.anchor).slice(0, 7), canPrev = first.slice(0, 7) > startM, canNext = off < 0;
    var near = function (d, dir) { for (var x = addDays(d, dir), n = 0; n < 40; x = addDays(x, dir), n++) { var st = k.days[x]; if (st === undefined) return dir > 0 ? "end" : null; if (st !== "r") return st; } return null; };
    var inChain = function (d) { var st = k.days[d]; if (st === "f" || st === "i") return true; if (st !== "r") return false; var a = near(d, -1), b2 = near(d, 1); return (a === "f" || a === "i") && (b2 === "f" || b2 === "i" || b2 === "todo" || b2 === "end"); };
    var cells = "", nDone = 0, nIce = 0, anyJ = false;
    for (var i = 0; i < lead; i++) cells += '<span class="sd e"></span>';
    for (var n = 1; n <= nDays; n++) {
      var d = first.slice(0, 8) + pad2(n), st = k.days[d], wd = (lead + n - 1) % 7, jv = k.by[d] && k.by[d].by === "javis";
      if (st === "f") { nDone++; if (jv) anyJ = true; }
      if (st === "i") nIce++;
      var cls = "sd";
      if (inChain(d)) {
        cls += " " + (st === "r" ? "rs" : st);
        if (!(wd > 0 && n > 1 && inChain(addDays(d, -1)))) cls += " l";
        if (!(wd < 6 && n < nDays && inChain(addDays(d, 1)))) cls += " rr";
      } else if (st === "x") cls += " x";
      else if (!st) cls += occursOn(t.repeat, k.anchor, d) ? " fu" : " fu off";
      else if (st === "r") cls += " off";
      if (d === td) cls += " tdy";
      var edit = (d === td && st !== "r") || (d === k.last);
      var lab = tw(st === "f" ? (jv ? "nv.h.c_done_j" : "nv.h.c_done") : st === "i" ? "nv.h.c_ice" : st === "x" ? "nv.h.c_lost" : st === "todo" ? "nv.h.c_todo" : st === "r" ? "nv.h.c_rest" : "nv.h.c_later", { d: n + "/" + (Mo + 1) });
      cells += (edit ? '<button type="button" class="' + cls + '" data-act="hday" data-id="m:' + esc(t.id) + '" data-v="' + d + '" aria-label="' + esc(lab) + '" title="' + esc(lab) + '">' : '<span class="' + cls + '" title="' + esc(lab) + '">') + n + (jv ? '<i class="jv"></i>' : "") + (edit ? "</button>" : "</span>");
    }
    var nx = k.rest ? k.next : td;
    var msg = k.frozen ? '<div class="nv-stk-msg">' + ic("snowflake") + "<span>" + esc(tw("nv.h.frozen_msg", { last: dayWord(k.last, td), next: dayWord(nx, td) })) + "</span></div>" : "";
    var hb = t.habit, ut = usualTime(t);
    var remind = '<label class="nv-kv"><span>' + ic("bell") + esc(tw("nv.h.remind")) + '</span><select class="nv-psel" data-hrem="' + esc(t.id) + '" aria-label="' + esc(tw("nv.h.remind")) + '">'
      + [["auto", "nv.h.r_auto"], ["time", "nv.h.r_time"], ["off", "nv.h.r_off"]].map(function (o) { return '<option value="' + o[0] + '"' + (hb.remind === o[0] ? " selected" : "") + ">" + esc(tw(o[1])) + "</option>"; }).join("") + "</select></label>";
    if (hb.remind === "time") {
      var opts = ""; for (var j = 0; j < 48; j++) { var tt = pad2(Math.floor(j / 2)) + ":" + (j % 2 ? "30" : "00"); opts += "<option" + (tt === hb.at ? " selected" : "") + ">" + tt + "</option>"; }
      remind += '<label class="nv-kv"><span>' + ic("clock") + esc(tw("nv.h.at")) + '</span><select class="nv-psel" data-hat="' + esc(t.id) + '" aria-label="' + esc(tw("nv.h.at")) + '">' + opts + "</select></label>";
    }
    if (hb.remind === "auto") {
      var plan = k.doneToday ? tw("nv.h.ai_done") : k.frozen ? tw("nv.h.ai_ice", { t: autoAt(t, k) }) : k.rest ? tw("nv.h.ai_rest") : tw("nv.h.ai_plan", { t: autoAt(t, k) });
      remind += '<div class="nv-ai">' + avatar(CORE, 20) + "<span>" + esc((ut ? tw("nv.h.ai_usual", { t: ut }) + " " : "") + plan) + "</span></div>";
    }
    return '<div class="nv-stk' + (k.frozen ? " frozen" : "") + (k.doneToday || (k.rest && !k.frozen) ? " lit" : "") + '">'
      + '<div class="nv-stk-top"><div><div class="nv-stk-n">' + k.cur + '</div><div class="nv-stk-l">' + esc(tw("nv.h.days_lit")) + '</div></div><span class="nv-stk-big">' + (k.frozen ? ic("snowflake") : FLAME) + "</span></div>"
      + msg + '<div class="nv-stk-tiles"><div><b>' + nDone + "</b><span>" + esc(tw("nv.h.t_done")) + "</span></div><div><b>" + nIce + "</b><span>" + esc(tw("nv.h.frozen")) + "</span></div><div><b>" + k.best + "</b><span>" + esc(tw("nv.h.longest")) + "</span></div></div>"
      + '<div class="nv-stk-mh"><b>' + esc(base.toLocaleDateString(LOC(), { month: "long", year: "numeric" })) + '</b><span><button type="button" class="nv-x" data-act="hmon" data-v="-1" aria-label="' + esc(tw("nv.dp.prev")) + '"' + (canPrev ? "" : " disabled") + ">" + ic("chevron-left") + '</button><button type="button" class="nv-x" data-act="hmon" data-v="1" aria-label="' + esc(tw("nv.dp.next")) + '"' + (canNext ? "" : " disabled") + ">" + ic("chevron-right") + "</button></span></div>"
      + '<div class="nv-stk-cal">' + [1, 2, 3, 4, 5, 6, 0].map(function (w) { return '<span class="wh">' + esc(tw(WD_KEYS[w])) + "</span>"; }).join("") + cells + "</div>"
      + (anyJ ? '<div class="nv-stk-leg"><i class="jv"></i>' + esc(tw("nv.h.by_javis")) + "</div>" : "")
      + '<div class="nv-stk-rem">' + remind + "</div></div>";
  }
  // When "Javis reminds on its own" nudges today: an hour after the usual time (or the set time), earlier while frozen.
  function autoAt(t, k) {
    var base = usualTime(t) || t.time || t.habit.at || "21:00", m = Number(base.slice(0, 2)) * 60 + Number(base.slice(3, 5));
    m = k && k.frozen ? Math.max(6 * 60, m - 30) : Math.min(23 * 60, m + 30);
    return pad2(Math.floor(m / 60)) + ":" + pad2(m % 60);
  }

  // 0.426.0: the reminder options the old Scheduled page had (level, call, read aloud, remember last), only when
  // the job will be a reminder: it has a time or a repeat, or only reminds, or is a reminder being edited.
  function remOpts(f) {
    if (f.script || (!f.edit && !f.date && !f.rule && f.mode !== "remind")) return "";   // a script job keeps its own type
    var box = function (k, label) { return '<label class="nv-prep"><input type="checkbox" data-act="fset" data-k="' + k + '" data-v="' + (f[k] ? "" : "1") + '"' + (f[k] ? " checked" : "") + "><span>" + esc(tw(label)) + "</span></label>"; };
    var lv = f.mq || "full";
    return (f.mode === "do" ? '<div class="nv-fld"><span>' + esc(tw("nv.lp.mode")) + "</span>" + '<div class="nv-seg" role="group">' + [["suggest", "nv.lp.m_suggest"], ["auto", "nv.lp.m_auto"], ["full", "nv.lp.m_full"]].map(function (o) { return '<button type="button" data-act="fset" data-k="mq" data-v="' + o[0] + '" aria-pressed="' + (lv === o[0]) + '">' + esc(tw(o[1])) + "</button>"; }).join("") + "</div>"
        + '<small class="nv-hint' + (lv === "full" ? " full" : "") + '" role="status">' + esc(tw(LP_NOTE[lv])) + "</small></div>" : "")
      + '<div class="nv-fld nv-opts">' + box("call", "nv.f.call") + box("speak", "nv.f.speak") + (f.mode === "do" ? box("last", "nv.f.last") : "") + "</div>";
  }

  // 0.426.0: a job queued right away keeps the old board's "review the result when done" box, its explanation behind (i).
  function jobOpts(f) {
    if (f.edit || f.date || f.rule || f.mode !== "do") return "";
    var J = window.JavisInfo, more = tw("info.more");
    return '<div class="nv-fld nv-opts"><div class="nv-apr"><label class="nv-prep"><input type="checkbox" data-act="fset" data-k="appr" data-v="' + (f.appr ? "" : "1") + '"' + (f.appr ? " checked" : "") + "><span>" + esc(tw("kanban.need_approve")) + "</span></label>"
      + (J ? J.btn(more) : "") + "</div>" + (J ? J.body(esc(tw("kanban.need_approve_info"))) : "") + "</div>";
  }

  // ---------- add form ----------
  function formHtml() {
    var f = S.form, me = f.who === "me", staff = f.who === "staff";
    // 2026-12-31: "Someone else" beside me and Javis, once there is somebody to give a task to. In a team chat only that.
    var whoSeg = function () {
      var L = [["me", "nv.me", ic("circle-user")]];
      if (!S.mem && f.kind !== "appt") L.push(["ai", "nv.javis", jmini()]);
      if (canGive()) L.push(["staff", S.mem ? "nv.tm.other" : "nv.tm.staff", ic("users")]);
      return (f.team || L.length < 2 ? "" : '<div class="nv-fld"><span>' + esc(tw("nv.f.who")) + "</span>" + seg("who", L) + "</div>") + (staff ? '<div class="nv-fld">' + (f.team ? "<span>" + esc(tw("nv.f.who")) + "</span>" : "") + crew().picked(f) + "</div>" : "");
    };
    var privBox = S.mem && me ? '<label class="nv-prep"><input type="checkbox" data-act="fset" data-k="priv" data-v="' + (f.priv ? "" : "1") + '"' + (f.priv ? " checked" : "") + "><span>" + esc(tw("nv.tm.private_long")) + "</span></label>" : "";
    var seg = function (key, opts) { return '<div class="nv-seg" role="group">' + opts.map(function (o) { return '<button type="button" data-act="fset" data-k="' + key + '" data-v="' + o[0] + '" aria-pressed="' + (f[key] === o[0]) + '">' + (o[2] || "") + esc(tw(o[1])) + "</button>"; }).join("") + "</div>"; };
    var repTxt = f.rule ? (f.rule.unit === "min" || f.rule.unit === "hour" ? tw(f.rule.unit === "min" ? "nv.rep.every_min" : "nv.rep.every_hours", { n: f.rule.n || 1 }) : repHuman(f.rule)) : tw("nv.f.rep_none");
    var head = '<div class="nv-scrim" data-act="close"></div><div class="nv-modal" role="dialog" aria-modal="true" aria-labelledby="nvFormT"><form data-form="1">'
      + '<div class="nv-mh"><h3 id="nvFormT">' + esc(f.loop ? tw("nv.lp.edit") : f.edit ? tw("nv.f.edit") : staff ? tw("nv.tm.give") : f.kind === "appt" ? tw("nv.ap.new") : me ? tw("nv.f.new_me") : tw("nv.f.new")) + '</h3><button type="button" class="nv-x" data-act="close" aria-label="' + esc(tw("nv.close")) + '">' + ic("x") + "</button></div>"
      + (f.edit || f.loop ? "" : '<div class="nv-seg nv-kindseg" role="group">' + [["task", "circle-check", "nv.ap.k_task"], ["appt", "calendar", "nv.ap.k_appt"]].map(function (o) { return '<button type="button" data-act="fset" data-k="kind" data-v="' + o[0] + '" aria-pressed="' + ((f.kind || "task") === o[0]) + '">' + ic(o[1]) + esc(tw(o[2])) + "</button>"; }).join("") + "</div>");
    if (f.loop) {
      // 0.426.0: a loop's own fields, the ones the old Scheduled page let the owner edit by hand.
      return head + '<label class="nv-fld"><span>' + esc(tw("nv.lp.name")) + '</span><input class="nv-inp" id="nvLn" required value="' + esc(f.name || "") + '"></label>'
        + '<label class="nv-fld"><span>' + esc(tw("nv.lp.body")) + '</span><textarea class="nv-ta" id="nvW" required>' + esc(f.text || "") + "</textarea></label>"
        + '<div class="nv-fld"><span>' + esc(tw("nv.lp.mode")) + "</span>" + seg("lmode", [["suggest", "nv.lp.m_suggest"], ["auto", "nv.lp.m_auto"], ["full", "nv.lp.m_full"]])
        + '<small class="nv-hint' + ((f.lmode || "full") === "full" ? " full" : "") + '" role="status">' + esc(tw(LP_NOTE[f.lmode] || LP_NOTE.full)) + "</small></div>"
        + '<label class="nv-fld"><span>' + esc(tw("nv.lp.every")) + '</span><input class="nv-inp" id="nvIv" type="number" min="5" step="5" inputmode="numeric" value="' + esc(f.iv || "60") + '"></label>'
        + (f.err ? '<div class="nv-ferr" role="alert">' + esc(f.err) + "</div>" : "")
        + '<div class="nv-acts end"><button type="button" class="nv-btn ghost" data-act="close">' + esc(tw("nv.cancel")) + '</button><button type="submit" class="nv-btn pri">' + esc(tw("nv.save")) + "</button></div></form></div>";
    }
    if (f.kind === "appt") {
      var dur = Number(f.dur || 60);
      return head + '<label class="nv-fld"><span>' + esc(tw("nv.ap.what")) + '</span><input class="nv-inp" id="nvW" required placeholder="' + esc(tw("nv.ap.what_ph")) + '" value="' + esc(f.text || "") + '"></label>' + (canGive() ? whoSeg() : "")
        + '<div class="nv-fld"><span>' + esc(tw("nv.ap.start")) + '</span><button type="button" class="nv-pick" data-act="pick-date" data-id="new">' + ic("clock") + '<span class="nv-lbl">' + esc(whenIso(f.date, f.time)) + "</span>" + ic("chevron-right") + "</button></div>"
        + '<div class="nv-row2"><label class="nv-fld"><span>' + esc(tw("nv.ap.dur")) + "</span>" + durSelect(dur, 'id="nvDur"').replace('class="nv-psel"', 'class="nv-inp"') + "</label>"
        + '<label class="nv-fld"><span>' + esc(tw("nv.ap.remind")) + "</span>" + remSelect(f.remind || "15", 'id="nvRem"').replace('class="nv-psel"', 'class="nv-inp"') + "</label></div>"
        + '<div class="nv-row2"><div class="nv-fld"><span>' + esc(tw("nv.k.repeat")) + '</span><button type="button" class="nv-pick" data-act="pick-rep" data-id="new">' + ic("repeat") + '<span class="nv-lbl">' + esc(repTxt) + "</span>" + ic("chevron-right") + "</button></div>"
        + "</div>" + (staff ? "" : formTags(f)) + privBox
        + '<details class="nv-more2"' + (f.loc ? " open" : "") + "><summary>" + ic("map-pin") + esc(tw("nv.ap.where")) + '</summary><input class="nv-inp" id="nvLoc" placeholder="' + esc(tw("nv.ap.where_ph")) + '" value="' + esc(f.loc || "") + '"></details>'
        + (S.mem || staff ? "" : '<label class="nv-prep"><input type="checkbox" id="nvPrep"' + (f.prep ? " checked" : "") + ' data-act="fset" data-k="prep" data-v="' + (f.prep ? "" : "1") + '">' + avatar(CORE, 18) + "<span>" + esc(tw("nv.ap.prep")) + "</span></label>")
        + (f.prep && !S.mem && !staff ? '<input class="nv-inp" id="nvPrepT" placeholder="' + esc(tw("nv.ap.prep_ph")) + '" value="' + esc(f.prepT || "") + '">' : "")
        + (f.err ? '<div class="nv-ferr" role="alert">' + esc(f.err) + "</div>" : "")
        + '<div class="nv-acts end"><button type="button" class="nv-btn ghost" data-act="close">' + esc(tw("nv.cancel")) + '</button><button type="submit" class="nv-btn pri">' + esc(tw(staff ? "nv.f.give" : "nv.ap.add")) + "</button></div></form></div>";
    }
    return head
      + '<label class="nv-fld"><span>' + esc(tw("nv.f.what")) + '</span><textarea class="nv-ta" id="nvW" required placeholder="' + esc(me ? tw("nv.f.what_ph_me") : staff ? tw("nv.tm.what_ph") : tw("nv.f.what_ph")) + '">' + esc(f.text || "") + "</textarea></label>"
      + (f.edit ? "" : whoSeg())
      + (me || staff || f.script ? "" : '<div class="nv-fld"><span>' + esc(tw("nv.k.how")) + "</span>" + seg("mode", [["do", "nv.mode.do"], ["remind", "nv.mode.remind"]]) + "</div>")
      + '<div class="nv-row2"><div class="nv-fld"><span>' + esc(tw(staff ? "nv.tm.due_f" : "nv.k.when")) + '</span><button type="button" class="nv-pick" data-act="pick-date" data-id="new">' + ic("clock") + '<span class="nv-lbl">' + esc(f.date ? whenIso(f.date, f.time) : me || staff ? tw("nv.d.none") : tw("nv.f.asap")) + "</span>" + ic("chevron-right") + "</button></div>"
      + '<div class="nv-fld"><span>' + esc(tw("nv.k.repeat")) + '</span><button type="button" class="nv-pick" data-act="pick-rep" data-id="new"' + (f.edit && f.cronLocked ? " disabled" : "") + ">" + ic("repeat") + '<span class="nv-lbl">' + esc(repTxt) + "</span>" + ic("chevron-right") + "</button></div></div>"
      + (me && f.rule && f.rule.unit !== "min" && f.rule.unit !== "hour" ? '<div class="nv-fld"><span>' + esc(tw("nv.h.kind")) + "</span>" + seg("habit", [["", "nv.l.rep", ic("repeat")], ["1", "nv.l.habit", ic("flame", "c-habit")]]) + "</div>" : "")
      + (me ? formTags(f) + privBox : staff ? "" : remOpts(f) + jobOpts(f))
      + (f.err ? '<div class="nv-ferr" role="alert">' + esc(f.err) + "</div>" : "")
      + '<div class="nv-acts end"><button type="button" class="nv-btn ghost" data-act="close">' + esc(tw("nv.cancel")) + '</button><button type="submit" class="nv-btn pri">' + esc(f.edit ? tw("nv.save") : me ? tw("nv.f.add") : tw("nv.f.give")) + "</button></div></form></div>";
  }
  function openForm(it) {
    if (it && it.src === "loop") {
      var lp = it.raw || {};
      S.form = { loop: it.ref, name: lp.name || it.ref, text: lp.body || "", lmode: lp.mode || "full", iv: String(lp.interval_min || 60) };
    } else if (it && it.src === "reminder") {
      var raw = it.raw || {}, ts = stamp(raw.due_at);
      S.form = { edit: it.ref, who: "ai", text: raw.text || it.title, mode: raw.mode === "notify" ? "remind" : "do", date: ts.date, time: ts.time, rule: null, cronLocked: !!(raw.cron || raw.repeat_min),
        mq: raw.muc_quyen || "full", call: raw.call ? "1" : "", speak: raw.speak ? "1" : "", last: raw.remember_last ? "1" : "", script: raw.mode === "script" };
    } else {
      var inHabit = S.tab === "me" && (S.view === "habit" || (S.phone.screen === "list" && S.phone.list === "habit"));
      // On the team's tab the form gives a task to someone; opened from a person's page, to that person.
      var at = S.phone.screen === "list" ? String(S.phone.list) : S.view, to = S.tab === "team" && canGive();
      S.form = { who: to ? "staff" : S.tab !== "ai" || S.mem ? "me" : "ai", people: to && at.indexOf("p:") === 0 && crew().givable().indexOf(at.slice(2)) >= 0 ? [at.slice(2)] : [], cid: cid(),
        text: "", mode: "do", date: to ? today() : null, time: "", rule: inHabit ? { unit: "day", n: 1 } : null, habit: inHabit ? "1" : "",
        tags: S.view.indexOf("proj:") === 0 ? [S.view.slice(5)] : (S.phone.screen === "list" && String(S.phone.list).indexOf("proj:") === 0 ? [S.phone.list.slice(5)] : []) };
    }
    S.layer = "form"; renderLayer();
    var w = S.root.querySelector("#nvW"); if (w) w.focus();
  }
  function cid() { return "g" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10); }
  function keepFormText() {
    if (!S.form) return;
    var g = function (sel) { return S.root.querySelector(sel); };
    if (g("#nvW")) S.form.text = g("#nvW").value;
    if (g("#nvDur")) S.form.dur = g("#nvDur").value;
    if (g("#nvRem")) S.form.remind = g("#nvRem").value;
    if (g("#nvLoc")) S.form.loc = g("#nvLoc").value;
    if (g("#nvPrepT")) S.form.prepT = g("#nvPrepT").value;
    if (g("#nvLn")) S.form.name = g("#nvLn").value;
    if (g("#nvIv")) S.form.iv = g("#nvIv").value;
  }
  async function submitForm() {
    keepFormText();
    var f = S.form, txt = (f.text || "").trim();
    if (!txt) return;
    var b = brain(), r, rule = f.rule && f.rule.unit !== "min" && f.rule.unit !== "hour" ? f.rule : null, given = f.who === "staff";
    if (given) {
      if (!(f.people || []).length) { f.err = tw("nv.tm.need_person"); renderLayer(); return; }
      if (f.kind === "appt" && (!f.date || !f.time)) { f.err = tw("nv.ap.need_time"); renderLayer(); return; }
      var names = f.people.map(crew().nameOf);
      r = await postJSON("/team-tasks/give", Object.assign({ people: f.people, title: txt, date: f.date || null, time: f.date ? f.time || "" : "", repeat: rule, client_id: f.cid },
        f.kind === "appt" ? { kind: "appt", end: fromMin(toMin(f.time) + Number(f.dur || 60)), remind: String(f.remind || "15"), location: f.loc || "" } : {}, f.team ? { team: f.team, say: true } : {}));
      f.done = names.length > 1 ? tw("nv.tm.ok_given_n", { n: names.length }) : tw("nv.tm.ok_given", { n: names[0] });
    } else if (f.loop) {
      r = await postForm("/loops", { brain: b, slug: f.loop, name: (f.name || "").trim() || f.loop, body: txt, mode: f.lmode || "full",
        interval_min: String(Math.max(5, Number(f.iv) || 60)) });
    } else if (f.edit) {
      var fields = f.script ? { id: f.edit, brain: b, text: txt } : { id: f.edit, brain: b, text: txt, mode: f.mode === "remind" ? "notify" : "task", muc_quyen: f.mq || "full",
        call: f.call ? "true" : "false", speak: f.speak ? "true" : "false", remember_last: f.mode === "do" && f.last ? "true" : "false" };
      if (!f.cronLocked && f.date) fields.at = f.date + "T" + (f.time || "08:00");
      r = await postForm("/reminders/update", fields);
    } else if (f.kind === "appt") {
      if (!f.date || !f.time) { f.err = tw("nv.ap.need_time"); renderLayer(); return; }
      var end = fromMin(toMin(f.time) + Number(f.dur || 60));
      r = await mine({ __url: "/my-tasks", private: S.mem && f.priv ? true : undefined, kind: "appt", title: txt, date: f.date, time: f.time, end: end, remind: String(f.remind || "15"),
        location: f.loc || "", repeat: f.rule && f.rule.unit !== "min" && f.rule.unit !== "hour" ? f.rule : null, tags: f.tags || [],
        prep: f.prep && !S.mem ? (f.prepT || tw("nv.ap.prep_default")) : "" });
      if (r && r.ok !== false && f.prep && !S.mem) {
        // "Ask Javis to prepare": a reminder that does the job 30 minutes before the start.
        var at = fromMin(toMin(f.time) - 30);
        await createReminder((f.prepT || tw("nv.ap.prep_default")) + " (" + txt + ", " + f.date + " " + f.time + ")", "do", f.date, at, null);
      }
    } else if (f.who === "me") {
      var myRule = f.rule && f.rule.unit !== "min" && f.rule.unit !== "hour" ? f.rule : null;
      r = await mine({ __url: "/my-tasks", private: S.mem && f.priv ? true : undefined, title: txt, date: f.date || (myRule && f.habit ? today() : null), time: f.date ? f.time : "", repeat: myRule, tags: f.tags || [],
        habit: myRule && f.habit ? { start: today(), remind: "auto" } : null });
    } else if (!f.date && !f.rule && f.mode === "do") {
      r = await postForm("/kanban/task", { brain: b, title: txt.slice(0, 120), intent: txt, priority: 2, needs_approval: f.appr ? "1" : "0" });
    } else {
      r = await createReminder(txt, f.mode, f.date, f.time, f.rule, { muc_quyen: f.mq || "full", call: !!f.call, speak: !!f.speak, remember_last: f.mode === "do" && !!f.last });
      if (r === null) return;
    }
    if (!S) return;
    if (r && r.ok === false) { f.err = r.error || tw("nv.err.generic"); renderLayer(); return; }
    if (S.only) { closeGive(r); toast(f.done); return; }
    S.layer = null; S.form = null; renderLayer();
    toast(given ? f.done : f.edit || f.loop ? tw("nv.saved") : f.kind === "appt" ? tw("nv.ap.added") : f.who === "me" ? (f.habit && f.rule ? tw("nv.h.added") : tw("nv.f.added")) : tw("nv.f.given"));
    await load(); render(); schedulePoll();
  }
  async function createReminder(txt, mode, date, time, rule, opts) {
    var body = Object.assign({ brain: brain(), text: txt, label: txt.slice(0, 80), mode: mode === "remind" ? "notify" : "task", muc_quyen: "full", created_by: "dashboard" },
      opts || {}, javisSchedule(rule, date || today(), time || "08:00"));
    var r = await postJSON("/reminders", body);
    if (r && r.ok === false && r.can_force) {
      if (!window.confirm(r.error + "\n\n" + tw("nv.f.force"))) return null;
      body.allow_no_channel = true;
      r = await postJSON("/reminders", body);
    }
    return r;
  }

  // ---------- pickers state ----------
  function pickTarget(id) {
    if (id === "new") return { date: S.form.date, time: S.form.time, rule: S.form.rule, javis: S.form.who === "ai" };
    var it = find(id), t = it && it.raw;
    return { date: (it.occ && t.repeat ? it.occ : t.date) || null, time: t.time || "", rule: t.repeat || null, javis: false, task: t };
  }
  async function applyPick(id, patch) {
    if (id === "new") { Object.assign(S.form, patch); S.sheet = null; renderLayer(); return; }
    if (S.sheet && S.sheet.once) return moveMissed(id, patch);
    var it = find(id); if (!it) return;
    if (it.src === "team") return crew().repick(it, patch);
    var t = it.raw, before = { date: t.date, time: t.time, repeat: t.repeat };
    var body = { __url: "/my-tasks/update", id: t.id };
    if ("date" in patch) { body.date = patch.date; body.time = patch.date ? patch.time || "" : ""; }
    // A starred task moved to another day keeps its star only while that day still has a free slot.
    if (t.star && "date" in patch && patch.date !== t.date && (!patch.date || starsOn(S.me, patch.date).length >= STAR_MAX)) { body.star = false; before.star = true; }
    if (t.kind === "appt" && "date" in patch) {
      // An appointment keeps its length when its start moves.
      if (!patch.date || !patch.time) { S.sheet = null; toast(tw("nv.ap.need_time")); renderLayer(); return; }
      body.end = fromMin(toMin(patch.time) + Math.max(5, toMin(t.end) - toMin(t.time)));
    }
    if ("rule" in patch) { body.repeat = patch.rule; if (patch.rule && !t.date && !body.date) body.date = today(); }
    S.sheet = null;
    await act(mine(body), tw("nv.saved"), function () { return mine(Object.assign({ __url: "/my-tasks/update", id: t.id, date: before.date, time: before.time, repeat: before.repeat }, before.star ? { star: true } : {})); });
  }

  // Moving a missed repeat moves only that time: a one-off copy on the chosen day, and the missed day is skipped.
  async function moveMissed(id, patch) {
    var it = find(id); if (!it) return;
    var t = it.raw, day = mineRef(id).date || it.occ || today(), sk = Object.assign({}, t.skip_dates || {}); sk[day] = 1;
    S.sheet = null;
    var made = null;
    var body = { __url: "/my-tasks", title: t.title, date: patch.date || null, time: patch.date ? patch.time || "" : "", tags: tagsOf(t) };
    if (t.kind === "appt") {
      // The moved time of an appointment stays an appointment: same length, place and reminder.
      if (!patch.date || !patch.time) { renderLayer(); toast(tw("nv.ap.need_time")); return; }
      Object.assign(body, { kind: "appt", end: fromMin(toMin(patch.time) + Math.max(5, toMin(t.end || t.time) - toMin(t.time) || 60)), location: t.location || "", remind: t.remind || "" });
    }
    await act(mine(body).then(function (r) {
      made = r; return mine({ __url: "/my-tasks/update", id: t.id, skip_dates: sk });
    }), patch.date ? tw("nv.pu.ok_move_once", { d: dayLabel(patch.date).toLowerCase() }) : tw("nv.pu.ok_move_once_none"), function () {
      return Promise.all([mine({ __url: "/my-tasks/update", id: t.id, skip_dates: t.skip_dates || {} }), made && made.task ? mine({ __url: "/my-tasks/delete", id: made.task.id }) : null]);
    });
  }

  // ---------- actions ----------
  function mineRef(id) { var p = id.split(":"); return { id: p[1], date: p[2] || "" }; }
  async function doAct(a, id, el) {
    var b = brain(), it = id ? find(id) : null;
    if (/^(m-)?(tm|my)-/.test(a) && a !== "my-priv") return crew().act(a.replace(/^m-/, ""), id, el);
    switch (a) {
      case "my-priv": return act(mine({ __url: "/my-tasks/update", id: it.raw.id, private: !it.raw.private }), tw(it.raw.private ? "nv.tm.priv_off" : "nv.tm.priv_on"));
      case "check": case "uncheck": {
        var m = mineRef(id), t = it && it.raw, date = m.date || (t && t.repeat ? (it.occ || today()) : "");
        if (t && t.repeat && it.sc) date = today();
        var on = a === "check";
        if (on && t && habitOn(t) && date === today()) {
          // A habit ticked today lights up: a short flat pop (thawing first when it was frozen) and one short buzz.
          var hk = habitCalc(t, today());
          if (hk.rest) return doAct("hrest", id);
          S.lit = { id: t.id, ice: hk.frozen }; S.hmsg = 0;
          // Thawing cracks the ice (blue shards) before the flame; lighting throws orange sparks.
          sfx(hk.frozen ? "thaw" : "lit");
          if (el && el.getBoundingClientRect) { var hb = el.getBoundingClientRect(); burst(hb.left + hb.width / 2, hb.top + hb.height / 2, false, hk.frozen ? "ice" : "fire"); }
          try { if (navigator.vibrate) navigator.vibrate(12); } catch (e) { /* not on desktop */ }
          clearTimeout(S.litT); S.litT = setTimeout(function () { if (S) { S.lit = null; render(); } }, 700);
          var res = await act(mine({ __url: "/my-tasks/check", id: m.id, date: date }), "", null);
          if (res && res.ok !== false) { var k2 = habitCalc(res.task, today()); toast((hk.frozen ? tw("nv.h.thawed") + " " : "") + tw("nv.h.lit", { n: k2.cur }), function () { mine({ __url: "/my-tasks/uncheck", id: m.id, date: date }).then(load).then(render); }); }
          return;
        }
        if (on && it && isTaskItem(it)) return checkWithReward(it, id, m, date, el);
        return act(mine({ __url: on ? "/my-tasks/check" : "/my-tasks/uncheck", id: m.id, date: date }), on ? tw("nv.ok.done", { t: it ? it.title : "" }) : tw("nv.ok.undone"),
          function () { return mine({ __url: on ? "/my-tasks/uncheck" : "/my-tasks/check", id: m.id, date: date }); });
      }
      case "run":
        if (!it) return;
        if (it.src === "kanban") return act(postForm("/kanban/run", { brain: b, id: it.ref }), tw("nv.ok.run"));
        if (it.src === "reminder") return act(postForm("/reminders/run-now", { brain: b, id: it.ref }), tw("nv.ok.run"));
        if (it.src === "loop") return act(postForm("/loops/run-now", { brain: b, slug: it.ref }), tw("nv.ok.run"));
        return;
      case "stop":
        if (!it) return;
        if (it.src === "kanban") return act(postForm("/kanban/task/cancel", { brain: b, id: it.ref }), tw("nv.ok.stop"));
        if (it.src === "reminder") return act(postForm("/reminders/stop", { id: it.ref }), tw("nv.ok.stop"));
        if (it.src === "loop") return act(postForm("/loops/stop", { brain: b }), tw("nv.ok.stop"));
        return;
      case "rrun":
        if (!it) return;
        if (it.src === "reminder") return act(postForm("/reminders/run-now", { brain: b, id: it.ref }), tw("nv.ok.run"));
        if (it.src === "loop") return act(postForm("/loops/run-now", { brain: b, slug: it.ref }), tw("nv.ok.run"));
        if (it.src === "watch") return act(postJSON("/watch/action", { id: it.ref, action: "check_now", brain: b }), tw("nv.ok.run"));
        return;
      case "rstop": return doAct("stop", id);
      case "rtog": case "m-rtog": {
        var r = S.ai.recurring.find(function (x) { return x.id === id; });
        if (!r) return;
        S.sheet = null;
        var wasOn = r.on;
        return act(toggleRep(r, !wasOn), wasOn ? tw("nv.ok.paused") : tw("nv.ok.resumed"), function () { return toggleRep(r, wasOn); });
      }
      case "m-gopen": S.sheet = null; if (it && it.raw && /^https:\/\//.test(it.raw.link || "")) window.open(it.raw.link, "_blank", "noopener"); return renderLayer();
      case "m-skip": S.sheet = null; return act(postForm("/reminders/skip", { brain: b, id: it.ref }), tw("nv.ok.skip"));
      case "m-edit":
        S.sheet = null;
        if (it.src === "mine") { S.sel = window.innerWidth > 760 ? it.id.replace(/^m[odn]:([^:]+):.*$/, "m:$1") : S.sel; renderLayer(); if (window.innerWidth <= 760) openDetail(it.id); var te = S.root.querySelector(".nv-titleed"); if (te) te.focus(); return; }
        S.sel = null; renderLayer(); return openForm(it);
      case "m-open": S.sheet = null; return openDetail("m:" + mineRef(id).id);
      case "m-cancel":
        S.sheet = null; S.sel = null;
        if (it.src === "kanban") return later(id, tw("nv.ok.cancelled"), function () { return postForm("/kanban/task/cancel", { brain: b, id: it.ref }); });
        return later(id, tw("nv.ok.cancelled"), function () { return postForm("/reminders/cancel", { brain: b, id: it.ref }); });
      case "m-del":
        S.sheet = null; S.sel = null;
        if (it.src === "mine") {
          return act(mine({ __url: "/my-tasks/delete", id: it.raw.id }), tw("nv.ok.deleted"), function (res) { return mine({ __url: "/my-tasks/restore", task: res.task }); });
        }
        return later(id, tw("nv.ok.deleted"), function () {
          if (it.src === "kanban") return postForm("/kanban/task/delete", { brain: b, id: it.ref });
          if (it.src === "reminder") return postForm("/reminders/delete", { brain: b, id: it.ref });
          if (it.src === "loop") return postForm("/loops/delete", { brain: b, slug: it.ref });
          return postJSON("/watch/action", { id: it.ref, action: "delete", brain: b });
        });
      case "m-move": case "m-copy": S.sheet = { kind: a.slice(2), id: id }; return renderLayer();
      case "move-to": case "copy-to": {
        var to = el.dataset.v; S.sheet = null; S.sel = null;
        if (it.src === "mine") return act(mine({ __url: "/my-tasks/move", id: it.raw.id, from_brain: b, to_brain: to, copy: a === "copy-to" }), a === "copy-to" ? tw("nv.ok.copied") : tw("nv.ok.moved"));
        if (it.src === "reminder") return act(postForm("/reminders/move", { id: it.ref, from_brain: b, to_brain: to }), tw("nv.ok.moved"));
        if (it.src === "loop") return act(postForm("/loops/move", { slug: it.ref, from_brain: b, to_brain: to }), tw("nv.ok.moved"));
        return;
      }
      case "tojavis": case "m-tojavis": return giveToJavis(it);
      case "m-tome": return takeFromJavis(it);
      case "grant":
        if (!window.confirm(tw("kanban.confirm_grant"))) return;
        return act(postForm("/kanban/task/grant", { brain: b, id: it.ref }), tw("nv.ok.granted"));
      case "approve": return act(postForm("/kanban/task/move", { brain: b, id: it.ref, status: "done" }), tw("nv.ok.approved"));
      // jobsChanged: the chat's failed-check card reads its job again.
      case "accfix": return act(postForm("/kanban/task/acceptance", { brain: b, id: it.ref, decision: "fix" }), tw("nv.ok.accfix")).then(jobsChanged);
      case "accok": return act(postForm("/kanban/task/acceptance", { brain: b, id: it.ref, decision: "accept" }), tw("nv.ok.accok")).then(jobsChanged);
      case "resolve": return act(postJSON("/incidents/resolve", { id: id }), tw("nv.ok.resolved"));
      case "here": return act(postForm("/schedules/this-machine", { runs: el.dataset.v }), el.dataset.v === "1" ? tw("nv.here.start_ok") : tw("nv.here.stop_ok"));
      case "gochan": if (window.JavisNav && window.JavisNav.go) window.JavisNav.go("channels"); return;
      case "orch": return act(postForm("/kanban/orchestration", { brain: b, mode: el.dataset.v }), el.dataset.v === "off" ? tw("nv.orch.off_ok") : tw("nv.orch.on_ok"));
      case "overall": {
        var L = S.me.items.filter(function (i) { return i.over && i.id.indexOf("m:") === 0; });
        var prev = L.map(function (i) { return { id: i.raw.id, date: i.raw.date }; });
        await Promise.all(prev.map(function (x) { return mine({ __url: "/my-tasks/update", id: x.id, date: today() }); }));
        return act(Promise.resolve({ ok: true }), tw("nv.ok.moved_all", { n: L.length }), function () { return Promise.all(prev.map(function (x) { return mine({ __url: "/my-tasks/update", id: x.id, date: x.date }); })); });
      }
      case "hrest": { var hk3 = habitCalc(it.raw, today()); toast(tw("nv.h.rest_toast") + (hk3 && hk3.next ? " " + tw("nv.h.next_session", { d: dayWord(hk3.next, today()) }) : "")); return; }
      case "hday": {
        var td = el.dataset.v, tt = it.raw, isOn = !!(tt.done_dates || {})[td];
        S.hmsg = 0;
        return act(mine({ __url: isOn ? "/my-tasks/uncheck" : "/my-tasks/check", id: tt.id, date: td }), isOn ? tw("nv.ok.undone") : tw("nv.h.filled", { d: dayWord(td, today()) }));
      }
      case "hmon": S.stkOff = Math.min(0, (S.stkOff || 0) + Number(el.dataset.v)); return renderLayer(), renderPhone();
      case "hmsg": S.hmsg = (S.hmsg || 0) + 1; return render();
      case "hmsgx": S.hmsgHide = true; lsSet("hmsgx", today()); toast(tw("nv.h.hidden_today")); return render();
      case "htog": {
        var th = it.raw, hb = th.habit;
        var next = habitOn(th) ? Object.assign({}, hb, { off: true }) : hb ? Object.assign({}, hb, { off: false }) : { start: today(), remind: "auto" };
        if (next.off === false) delete next.off;
        return act(mine({ __url: "/my-tasks/update", id: th.id, habit: next }), habitOn(th) ? tw("nv.h.to_rep") : hb ? tw("nv.h.back_habit") : tw("nv.h.to_habit"),
          function () { return mine({ __url: "/my-tasks/update", id: th.id, habit: hb || null }); });
      }
      case "pmove": {
        var nb = tagNeighbours(id), j = nb.i + Number(el.dataset.v), ids = nb.L.map(function (x) { return x.id; });
        if (j < 0 || j >= ids.length) return;
        ids.splice(j, 0, ids.splice(nb.i, 1)[0]);
        await reorderTags(ids);
        if (S.sheet && S.sheet.kind === "pmenu") renderLayer();
        return;
      }
      case "tagpick": if (id === "new") keepFormText(); S.sheet = { kind: "tags", id: id }; return renderLayer();
      case "tagtog": {
        var tv = el.dataset.v;
        if (id === "new") { var ft = (S.form.tags || []).slice(), fi = ft.indexOf(tv); if (fi >= 0) ft.splice(fi, 1); else ft.push(tv); S.form.tags = ft; return renderLayer(); }
        var tt0 = mineTask(id); if (!tt0) return;
        var tg0 = tagsOf(tt0), ti = tg0.indexOf(tv); if (ti >= 0) tg0.splice(ti, 1); else tg0.push(tv);
        return act(mine({ __url: "/my-tasks/update", id: id, tags: tg0 }), "");
      }
      case "subfold": S.subOpen = S.subOpen || {}; S.subOpen[id] = !S.subOpen[id]; return render();
      case "subck": case "subdel": {
        var st0 = mineTask(id); if (!st0) return;
        var si = Number(el.dataset.v), old = (st0.subs || []).map(function (x) { return { t: x.t, done: !!x.done }; });
        var nsub = a === "subck" ? old.map(function (x, k) { return k === si ? { t: x.t, done: !x.done } : x; }) : old.filter(function (x, k) { return k !== si; });
        return act(mine({ __url: "/my-tasks/update", id: id, subs: nsub }), a === "subdel" ? tw("nv.sub.deleted") : "",
          a === "subdel" ? function () { return mine({ __url: "/my-tasks/update", id: id, subs: old }); } : null);
      }
      case "notelink": S.sheet = { kind: "note", id: id, q: "" }; renderLayer(); setTimeout(function () { var i = S.root.querySelector("[data-nlq]"); if (i) i.focus(); }, 0); return;
      case "nlpick": {
        var nt = mineTask(id); if (!nt) return;
        var ta = S.root.querySelector('[data-mnotes="' + id + '"]'), cur = ta ? ta.value : (nt.notes || "");
        S.sheet = null;
        if (linksIn(cur).some(function (l) { return l.wiki && l.target === el.dataset.v; })) { renderLayer(); toast(tw("nv.ln.added")); return; }
        return act(mine({ __url: "/my-tasks/update", id: id, notes: cur +(cur && !/\n$/.test(cur) ? "\n" : "") + "[[" + el.dataset.v + "]]" }), tw("nv.ln.added"));
      }
      case "pnew": S.sheet = { kind: "project", id: "", name: "", color: COLORS[5] }; renderLayer(); setTimeout(function () { var i = S.root.querySelector("#nvPName"); if (i) i.focus(); }, 0); return;
      case "pmenu": S.sheet = { kind: "pmenu", id: id }; return renderLayer();
      case "pedit": { var p = proj(id); S.sheet = { kind: "project", id: id, name: p.name, color: p.color }; return renderLayer(); }
      case "pcol": S.sheet.name = S.root.querySelector("#nvPName").value; S.sheet.color = el.dataset.v; return renderLayer();
      case "pdel": {
        S.sheet = null;
        if (S.view === "proj:" + id) S.view = "all";
        return later("p:" + id, tw("nv.p.deleted"), function () { return mine({ __url: "/my-tasks/project/delete", id: id }); });
      }
      case "pin": {
        if (el.dataset.v === "proj") { var pp = proj(id); return act(mine({ __url: "/my-tasks/project", id: id, pinned: !pp.pinned }), ""); }
        var P = pins("who"), i = P.indexOf(id); if (i >= 0) P.splice(i, 1); else P.push(id); lsSet("pins.who", JSON.stringify(P)); render(); return;
      }
      // ---- "Nhịp hôm nay" ----
      case "star": {
        var sk = it && it.raw; if (!sk) return;
        if (starOn(it)) return act(mine({ __url: "/my-tasks/update", id: sk.id, star: false }), "");
        // The star counts for the task's own day. Only an undated or overdue task is brought to today to be starred.
        var bring = (!it.date || it.date < today()) && !sk.repeat, sday = bring ? today() : it.date;
        // The day already has its star: it moves to this task (undo puts it back).
        var prevStars = starsOn(S.me, sday).filter(function (x) { return x.raw.id !== sk.id; }).map(function (x) { return x.raw.id; });
        var sbody = { __url: "/my-tasks/update", id: sk.id, star: true };
        if (bring) sbody.date = today();
        buzz(10);
        var quiet = S.sheet && S.sheet.kind === "morning";
        var starJob = Promise.all(prevStars.map(function (pid) { return mine({ __url: "/my-tasks/update", id: pid, star: false }); })).then(function () { return mine(sbody); });
        var starMsg = prevStars.length ? tw("nv.pu.ok_star_moved", { t: it.title }) : bring && !quiet ? tw("nv.pu.ok_star_today", { t: it.title }) : "";
        return act(starJob, starMsg, prevStars.length || bring ? function () {
          return Promise.all([mine(Object.assign({ __url: "/my-tasks/update", id: sk.id, star: false }, bring ? { date: sk.date, time: sk.time } : {}))]
            .concat(prevStars.map(function (pid) { return mine({ __url: "/my-tasks/update", id: pid, star: true }); })));
        } : null);
      }
      case "tri-move":
        if (it && it.raw.repeat) { var mt = it.raw, md0 = it.over ? today() : addDays(it.occ && it.occ > today() ? it.occ : today(), 1); S.sheet = { kind: "date", id: id, once: true, d: { date: md0, time: mt.time || "", vm: md0.slice(0, 7) } }; return renderLayer(); }
        if (it && !it.appt && (it.raw.moves || 0) >= 2) { S.sheet = { kind: "stuck", id: id }; return renderLayer(); }
        return doAct("pick-date", id, el);
      case "tri-skip": {
        // Skip (owner, 2026-11-04): a deliberate "not this time". The repeat jumps to its next time; the skipped time
        // counts as handled for the clean day but never as done, so it lights no fire.
        var sr = mineRef(id), st1 = it.raw, sday = sr.date || it.occ || today(), skd = Object.assign({}, st1.skip_dates || {}); skd[sday] = 1;
        var s0 = st1.date || today(), nx1 = nextOcc(st1.repeat, s0, addDays(sday < today() ? today() : sday, 1));
        for (var sg1 = 0; nx1 && skd[nx1] && sg1 < 50; sg1++) nx1 = nextOcc(st1.repeat, s0, addDays(nx1, 1));
        return act(mine({ __url: "/my-tasks/update", id: st1.id, skip_dates: skd }), nx1 ? tw("nv.pu.ok_skip_next", { d: dayLabel(nx1).toLowerCase() }) : tw("nv.pu.ok_skip"),
          function () { return mine({ __url: "/my-tasks/update", id: st1.id, skip_dates: st1.skip_dates || {} }); });
      }
      case "stk-today": {
        var s1 = it.raw, slot = pulse().star.length < STAR_MAX; S.sheet = null;
        return act(mine({ __url: "/my-tasks/update", id: s1.id, date: today(), star: slot || !!s1.star }), tw(slot ? "nv.pu.ok_stuck_star" : "nv.pu.ok_stuck_today"),
          function () { return mine({ __url: "/my-tasks/update", id: s1.id, date: s1.date, star: !!s1.star }); });
      }
      case "stk-split": {
        var s2 = it.raw; S.sheet = null;
        await act(mine({ __url: "/my-tasks/update", id: s2.id, date: today() }), "");
        openDetail("m:" + s2.id);
        setTimeout(function () { var si = S && S.root.querySelector('[data-msubadd="' + s2.id + '"] input'); if (si) si.focus(); }, 60);
        toast(tw("nv.pu.ok_split")); return;
      }
      case "stk-del": return doAct("m-del", id, el);
      case "stk-move": return doAct("pick-date", id, el);
      case "pu-clean": S.sheet = { kind: "clean" }; return renderLayer();
      case "pu-today": return goList("today");
      case "pu-habit": return goList("habit");
      case "pu-star": {
        goList("today");
        var gs = visibleRoot().querySelector(".nv-gstar");
        if (gs) gs.scrollIntoView({ behavior: "smooth", block: "center" }); else toast(tw("nv.pu.star_hint", { n: STAR_MAX }));
        return;
      }
      case "pmsg": S.pmsg = (S.pmsg || 0) + 1; return render();
      case "pmsgx": S.pmsgHide = true; lsSet("pmsgx", today()); toast(tw("nv.h.hidden_today")); return render();
      case "sug": {
        var sg = (S.sugs || [])[Number(el.dataset.v)]; if (!sg) return;
        S.sugDone = S.sugDone || {}; S.sugDone[sg.t] = 1;
        await act(mine({ __url: "/my-tasks", title: sg.t, date: sg.d, tags: sg.tags || [] }), tw("nv.pu.ok_added", { t: sg.t }), null);
        buzz(10); popStar(tw("nv.pu.sp_first"), "excited"); return;
      }
      case "plan-tom": S.sheet = null; S.celQ = []; openForm(null); S.form.date = addDays(today(), 1); return renderLayer();
      case "pick-date": {
        var tg = pickTarget(id), base = tg.date || today();
        S.sheet = { kind: "date", id: id, d: { date: tg.date, time: tg.time, vm: base.slice(0, 7) } }; return renderLayer();
      }
      case "pick-rep": {
        var tg2 = pickTarget(id), wd = new Date((tg2.date || today()) + "T12:00:00").getDay();
        S.sheet = { kind: "rep", id: id, javis: tg2.javis, r: tg2.rule ? JSON.parse(JSON.stringify(tg2.rule)) : { unit: "day", n: 1, days: [wd] } }; return renderLayer();
      }
      case "dp-set": S.sheet.d.date = el.dataset.v || null; if (!S.sheet.d.date) S.sheet.d.time = ""; if (S.sheet.d.date) S.sheet.d.vm = S.sheet.d.date.slice(0, 7); return renderLayer();
      case "dp-mon": { var x = new Date(S.sheet.d.vm + "-15T12:00:00"); x.setMonth(x.getMonth() + Number(el.dataset.v)); S.sheet.d.vm = isoOf(x).slice(0, 7); return renderLayer(); }
      case "dp-clear": return applyPick(S.sheet.id, { date: null, time: "" });
      case "dp-ok": return applyPick(S.sheet.id, { date: S.sheet.d.date, time: S.sheet.d.time });
      case "rp-day": { var dd = Number(el.dataset.v), rr = S.sheet.r; rr.days = rr.days || []; var k = rr.days.indexOf(dd); if (k >= 0) { if (rr.days.length > 1) rr.days.splice(k, 1); } else rr.days.push(dd); return renderLayer(); }
      case "rp-clear": return applyPick(S.sheet.id, { rule: null });
      case "rp-ok": { var rr2 = S.sheet.r; if (rr2.unit !== "week") delete rr2.days; return applyPick(S.sheet.id, { rule: rr2 }); }
    }
  }
  function toggleRep(r, on) {
    var b = brain();
    if (r.src === "reminder") return postForm("/reminders/pause", { brain: b, id: r.ref, paused: on ? "0" : "1" });
    if (r.src === "loop") return postForm("/loops/toggle", { brain: b, slug: r.ref });
    return postJSON("/watch/action", { id: r.ref, action: on ? "resume" : "pause", brain: b });
  }
  // "Give to Javis": a dated task becomes a reminder that does the job, an undated one a Kanban job; mine goes away.
  async function giveToJavis(it) {
    var t = it.raw; S.sheet = null; S.sel = null;
    var r = t.date || t.repeat ? await createReminder(t.title + (t.notes ? "\n" + t.notes : ""), "do", t.date, t.time, t.repeat)
      : await postForm("/kanban/task", { brain: brain(), title: t.title.slice(0, 120), intent: t.title + (t.notes ? "\n" + t.notes : ""), priority: 2 });
    if (!r || r.ok === false) { if (r) toast(r.error || tw("nv.err.generic")); return; }
    var del = await mine({ __url: "/my-tasks/delete", id: t.id, handoff: true });
    await load(); render();
    toast(tw("nv.ok.tojavis"), function () {
      var cancel = t.date || t.repeat ? postForm("/reminders/delete", { brain: brain(), id: r.id }) : postForm("/kanban/task/delete", { brain: brain(), id: r.id });
      Promise.all([cancel, mine({ __url: "/my-tasks/restore", task: del.task })]).then(load).then(render);
    });
  }
  // "Do it myself": the Javis job becomes my task (same title and date), the Javis job is cancelled after the undo window.
  async function takeFromJavis(it) {
    S.sheet = null; S.sel = null;
    var raw = it.raw || {}, ts = it.src === "reminder" ? stamp(raw.due_at) : { date: it.date, time: it.time };
    var r = await mine({ __url: "/my-tasks", title: it.desc && it.desc.length < 300 ? it.desc : it.title, date: ts.date || null, time: ts.time || "", from_javis: true });
    if (!r || r.ok === false) { toast((r && r.error) || tw("nv.err.generic")); return; }
    var b = brain();
    later(it.id, tw("nv.ok.tome"), function () {
      return it.src === "kanban" ? postForm("/kanban/task/cancel", { brain: b, id: it.ref }) : postForm("/reminders/cancel", { brain: b, id: it.ref });
    });
    var t = document.querySelector(".nv-toast .nv-undo");
    if (t) { var prevUndo = t.onclick; t.onclick = function () { prevUndo(); mine({ __url: "/my-tasks/delete", id: r.task.id }).then(load).then(render); }; }
  }

  // ---------- "Nhịp hôm nay": strip, rewards, clean days (owner, 2026-11-04) ----------
  function pulse() { return pulseCalc(S.me, S.my, today()); }
  function overClears() { return Number((S.my && S.my.clean && S.my.clean.over_clears) || 0) + (S.ovAdd || 0); }
  function visibleRoot() { return window.innerWidth <= 760 ? S.root.querySelector(".nv-phone") : S.root.querySelector(".nv-desk"); }
  function goList(v) {
    if (window.innerWidth <= 760) { S.phone = { screen: "list", list: v }; S.view = v; render(); window.scrollTo(0, 0); return; }
    setView(v);
  }
  function shortTitle(s) { s = String(s || ""); return s.length > 36 ? s.slice(0, 34).replace(/\s+\S*$/, "") + "..." : s; }
  function ringSvg(pct) {
    var C = 2 * Math.PI * 9, from = S.ringAt == null ? pct : S.ringAt;
    return '<svg class="nv-pring" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" class="rb"/><circle cx="12" cy="12" r="9" class="rf" transform="rotate(-90 12 12)" stroke-dasharray="'
      + C.toFixed(2) + '" stroke-dashoffset="' + (C * (1 - from)).toFixed(2) + '" data-to="' + (C * (1 - pct)).toFixed(2) + '" data-pct="' + pct + '"/></svg>';
  }
  // The four tiles (clean days, priorities, today, habits) and Javis's line for the open list.
  function pulseHtml(v) {
    var p = pulse(), n = p.today.length, pct = n ? p.todayDone / n : 0;
    var tile = function (k, cls, icon, val, label, aria) {
      return '<button type="button" class="nv-hs-t nv-put ' + cls + '" data-act="pu-' + k + '" data-pk="' + k + '" aria-label="' + esc(aria) + '">' + icon + "<b>" + esc(val) + "</b><span>" + esc(label) + "</span></button>";
    };
    var h = '<div class="nv-pu"><div class="nv-hs nv-pus">'
      + tile("clean", p.frozen ? "i" : p.clean ? "f glow" : p.cur ? "f" : "f off", p.frozen ? ic("snowflake") : FLAME, p.cur, tw(p.frozen ? "nv.pu.k_frozen" : "nv.pu.k_clean"), tw("nv.pu.k_clean_aria", { n: p.cur }))
      + tile("star", p.star.length ? "st" + (p.starDone === p.star.length ? " full" : "") : "st off", ic("star"), p.star.length ? p.starDone + "/" + p.star.length : "0", tw(p.star.length ? "nv.pu.k_star" : "nv.pu.k_star0"), tw("nv.pu.k_star_aria", { a: p.starDone, b: p.star.length }))
      + tile("today", !n ? "rg off" : pct === 1 ? "rg ok" : "rg", ringSvg(pct), n ? p.todayDone + "/" + n : "0", tw("nv.d.today"), tw("nv.pu.k_today_aria", { a: p.todayDone, b: n }))
      + tile("habit", !p.hN ? "f off" : p.hDue && p.hDone === p.hDue ? "f glow" : p.hDue ? "f" : "f off", FLAME, !p.hN ? "0" : p.hDue ? p.hDone + "/" + p.hDue : tw("nv.h.rest_short"), tw("nv.l.habit"), tw("nv.pu.k_habit_aria", { a: p.hDone, b: p.hDue }))
      + "</div>";
    if (!S.pmsgHide) {
      var L = pulseLines(v, p), i = (S.pmsg || 0) % L.length;
      h += '<div class="nv-talk">' + jstar(L[i].mood) + '<div class="nv-bub" aria-live="polite"><span class="nv-bubs">' + L.map(function (m, k) { return '<span class="nv-bubt' + (k === i ? " on" : "") + '"' + (k === i ? "" : ' aria-hidden="true"') + ">" + esc(m.tx) + "</span>"; }).join("") + "</span>"
        + (L.length > 1 ? '<button type="button" class="nv-bubn" data-act="pmsg" aria-label="' + esc(tw("nv.h.next_line")) + '">' + L.map(function (_, k) { return "<i" + (k === i ? ' class="on"' : "") + "></i>"; }).join("") + ic("chevron-right") + "</button>" : "")
        + '</div><button type="button" class="nv-x nv-bubx" data-act="pmsgx" aria-label="' + esc(tw("nv.h.hide_line")) + '">' + ic("x") + "</button></div>";
    }
    return h + "</div>";
  }
  // What the star says on top of each list: about that list, true to the numbers right now.
  function pulseLines(v, p) {
    var L = [], add = function (mood, key, vars) { L.push({ mood: mood, tx: tw(key, vars) }); };
    if (p.clean) add("love", "nv.pu.say.clean", { n: p.cur });
    if (v === "over") {
      if (!p.over.length) add("happy", "nv.pu.say.over_none");
      else {
        add("curious", "nv.pu.say.over", { n: p.over.length });
        var mv = p.over.find(function (i) { return (i.raw.moves || 0) >= 2; });
        if (mv) add("suspicious", "nv.pu.say.stuck", { t: shortTitle(mv.title), n: mv.raw.moves });
      }
    } else if (v === "week") {
      var W = items("week").filter(isTaskItem), g = {};
      W.forEach(function (i) { g[i.date] = (g[i.date] || 0) + 1; });
      var busy = Object.keys(g).sort(function (a, b) { return g[b] - g[a] || (a < b ? -1 : 1); })[0];
      if (W.length) add("wink", "nv.pu.say.week", { n: g[addDays(today(), 1)] || 0, d: dayLabel(busy), k: g[busy] });
      else add("curious", "nv.pu.say.week_none");
    } else if (v === "nodate") {
      var nd = items("nodate").filter(isTaskItem).length;
      if (nd) add("curious", "nv.pu.say.nodate", { n: nd }); else add("happy", "nv.pu.say.nodate_none");
    } else if (v === "rep") {
      var R = S.me.recurring.filter(function (r) { return !r.habit && r.nextDate; }).sort(function (a, b) { return (a.nextDate + (a.time || "99")) < (b.nextDate + (b.time || "99")) ? -1 : 1; })[0];
      if (R) add("wink", "nv.pu.say.rep", { t: shortTitle(R.title), w: whenIso(R.nextDate, R.time).toLowerCase() });
    } else if (v === "done") {
      var wk0 = addDays(today(), -((new Date(today() + "T12:00:00").getDay() + 6) % 7)), D = items("done").filter(function (i) { return i.src === "mine" && i.date >= wk0; }).length;
      add("happy", "nv.pu.say.done_week", { n: D });
      var tot = Number((S.my && S.my.done_total) || 0), nx = MILES_T.find(function (x) { return x > tot; });
      if (nx) add(nx - tot <= 3 ? "gang" : "excited", "nv.pu.say.mile", { n: tot, left: nx - tot, m: nx });
    } else {
      if (p.frozen) add("suspicious", "nv.pu.say.frozen", { n: p.over.length });
      else if (p.over.length) add("curious", "nv.pu.say.over_first", { n: p.over.length });
      if (p.left && !p.clean) add(p.left <= 2 ? "gang" : "wink", "nv.pu.say.left", { n: p.left });
      var so = p.star.filter(function (i) { return !FIN[i.st]; });
      if (so.length) add("excited", "nv.pu.say.star_next", { t: shortTitle(so[0].title) });
      else if (!p.star.length && p.todayOpen.length) add("curious", "nv.pu.say.star_none", { n: STAR_MAX });
      if (!p.today.length && !p.over.length) add("curious", "nv.pu.say.empty");
    }
    if (!L.length) add("happy", "nv.pu.say.keep");
    return L;
  }
  // An empty list of mine: the star suggests a few tasks from what it knows (a tag with nothing open, the next in a
  // series done a week ago, an appointment coming up). Nothing is created until the owner taps one.
  function suggestions(v) {
    var out = [], td = today(), I = S.me.items, open = I.filter(function (i) { return isTaskItem(i) && !FIN[i.st]; });
    var d = v === "week" ? addDays(td, 1) : td;
    var P = projectsList().list.filter(function (p) { return !open.some(function (i) { return (i.tags || []).indexOf(p.id) >= 0; }); });
    if (v.indexOf("proj:") === 0) P = P.filter(function (p) { return p.id === v.slice(5); });
    if (P.length) out.push({ t: tw("nv.pu.sug_next", { p: P[0].name }), why: tw("nv.pu.sug_next_why", { p: P[0].name }), tags: [P[0].id], d: d });
    var now = Date.now() / 1000, wk = I.filter(function (i) { return isTaskItem(i) && i.st === "done" && i.doneAt && Math.abs((now - i.doneAt) / 86400 - 7) < 1.5; })[0];
    if (wk) {
      var nt = String(wk.title).replace(/(\d+)(\D*)$/, function (m0, num, rest) { return (Number(num) + 1) + rest; });
      if (!open.some(function (i) { return i.title === nt; })) out.push({ t: nt, why: tw(nt !== wk.title ? "nv.pu.sug_series_why" : "nv.pu.sug_again_why", { t: wk.title }), tags: wk.tags || [], d: d });
    }
    var ap = I.filter(function (i) { return i.appt && i.st !== "done" && (i.date === td || i.date === addDays(td, 1)); }).sort(byTime)[0];
    if (ap) out.push({ t: tw("nv.pu.sug_prep", { t: ap.title }), why: tw("nv.pu.sug_prep_why", { d: dayLabel(ap.date).toLowerCase(), h: ap.time || "" }), tags: ap.tags || [], d: td });
    return out.filter(function (s) { return !(S.sugDone || {})[s.t]; }).slice(0, 3);
  }
  function emptyMine(v) {
    var nodate = v === "nodate", G = nodate ? [] : suggestions(v);
    S.sugs = G;
    var h = '<div class="nv-pue">' + jstar(nodate ? "happy" : "curious") + "<b>" + esc(tw({ today: "nv.pu.e_today", week: "nv.pu.e_week", nodate: "nv.pu.e_nodate", over: "nv.pu.e_over" }[v] || "nv.pu.e_all")) + "</b>"
      + "<span>" + esc(tw(nodate ? "nv.pu.e_nodate_sub" : "nv.pu.e_sub")) + "</span>";
    if (!nodate) {
      if (G.length) h += '<div class="nv-sugs"><div class="nv-cap">' + esc(tw("nv.pu.sug_cap")) + "</div>" + G.map(function (s, i) {
        return '<button type="button" class="nv-sug" data-act="sug" data-v="' + i + '"><span class="nv-sugp">' + ic("plus") + '</span><span class="nv-sugt"><b>' + esc(s.t) + "</b><small>" + esc(s.why) + '</small></span><span class="nv-sugg">' + esc(tw("nv.pu.sug_add")) + "</span></button>";
      }).join("") + "</div>";
      h += '<form class="nv-puq" data-puq="' + esc(v) + '"><input class="nv-inp" placeholder="' + esc(tw("nv.pu.q_ph")) + '" aria-label="' + esc(tw("nv.pu.q_ph")) + '" enterkeyhint="done"><button type="submit" class="nv-btn pri" aria-label="' + esc(tw("nv.f.add_any")) + '">' + ic("plus") + "</button></form>";
    }
    return h + "</div>";
  }
  function cleanCard() { var p = pulse(); return '<div class="nv-pok">' + FLAME + "<div><b>" + esc(tw("nv.pu.c_clean")) + "</b><span>" + esc(tw("nv.pu.ok_today", { n: p.cur })) + "</span></div></div>"; }
  function overClearCard() { return '<div class="nv-pok">' + ic("trophy") + "<div><b>" + esc(tw("nv.pu.c_over")) + "</b><span>" + esc(tw("nv.pu.ok_over", { n: overClears() })) + "</span></div></div>"; }

  // The clean-days sheet: the chain, today's status, the rules, 4 weeks of days and the badges.
  function cleanSheetHtml() {
    var p = pulse(), td = today(), h = '<div class="nv-sheet-b nv-cs"><div class="nv-stk ' + (p.frozen ? "frozen" : p.cur ? "lit" : "") + '"><div class="nv-stk-top"><div><div class="nv-stk-n">' + p.cur + '</div><div class="nv-stk-l">' + esc(tw("nv.pu.cs_label")) + '</div></div><span class="nv-stk-big">' + (p.frozen ? ic("snowflake") : FLAME) + "</span></div></div>";
    var stt = p.frozen ? tw("nv.pu.cs_frozen", { n: p.over.length }) : p.clean ? tw("nv.pu.cs_clean") : p.left ? tw(p.doneToday ? "nv.pu.cs_left" : "nv.pu.cs_left1", { n: p.left }) : tw("nv.pu.cs_empty");
    h += '<div class="nv-cst ' + (p.frozen ? "i" : p.clean ? "f" : "") + '">' + esc(stt) + "</div>";
    h += '<ul class="nv-csr"><li>' + esc(tw("nv.pu.r1")) + "</li><li>" + esc(tw("nv.pu.r2")) + "</li><li>" + esc(tw("nv.pu.r3")) + "</li><li>" + esc(tw("nv.pu.r4")) + "</li></ul>";
    var mon = addDays(td, -((new Date(td + "T12:00:00").getDay() + 6) % 7) - 21);
    h += '<div class="nv-csg">' + [1, 2, 3, 4, 5, 6, 0].map(function (k) { return '<span class="w">' + esc(tw(WD_KEYS[k])) + "</span>"; }).join("");
    for (var i = 0; i < 28; i++) {
      var d = addDays(mon, i), s = d < td ? (p.days[d] || "e") : d === td ? (p.clean ? "c" : "t") : "f";
      var lab = tw({ c: "nv.pu.d_c", i: "nv.pu.d_i", e: "nv.pu.d_e", x: "nv.pu.d_x", t: "nv.pu.d_t", f: "nv.pu.d_f" }[s]);
      h += '<span class="cd ' + s + (d === td ? " tdy" : "") + '" role="img" aria-label="' + esc(shortDate(d) + ", " + lab) + '" title="' + esc(shortDate(d) + ", " + lab) + '">' + (s === "c" ? FLAME : s === "i" ? ic("snowflake") : esc(String(Number(d.slice(8))))) + "</span>";
    }
    h += '</div><div class="nv-csl"><span><i class="c"></i>' + esc(tw("nv.pu.d_c")) + '</span><span><i class="i"></i>' + esc(tw("nv.pu.d_i")) + '</span><span><i class="e"></i>' + esc(tw("nv.pu.d_e")) + '</span><span><i class="x"></i>' + esc(tw("nv.pu.d_x")) + "</span></div>";
    var tot = Number((S.my && S.my.done_total) || 0), B = [
      [p.best >= 7, "nv.pu.b7", p.best >= 7 ? tw("nv.pu.b_got") : tw("nv.pu.b_best", { n: p.best })], [overClears() > 0, "nv.pu.bover", tw("nv.pu.b_times", { n: overClears() })],
      [tot >= 50, "nv.pu.b50", tot >= 50 ? tw("nv.pu.b_got") : tw("nv.pu.b_left", { n: 50 - tot })], [p.best >= 30, "nv.pu.b30", tw("nv.pu.b_best", { n: p.best })]];
    h += '<div class="nv-cap">' + esc(tw("nv.pu.badges")) + '</div><div class="nv-csb">' + B.map(function (b) { return '<div class="bd' + (b[0] ? "" : " lock") + '">' + ic("trophy") + "<span><b>" + esc(tw(b[1])) + "</b><small>" + esc(b[2]) + "</small></span></div>"; }).join("") + "</div>";
    return h + "</div>";
  }
  // Morning (first visit of the day to my tab, with tasks and no star yet): pick the 3 that matter most.
  function morning(force) {
    if (!S || !S.me || S.mem) return;
    var p = pulse();
    if (!force && (lsGet("morning", "") === today() || !(p.todayOpen.length + p.over.length) || p.star.length)) return;
    S.sheet = { kind: "morning" }; renderLayer();
  }
  function morningHtml() {
    // Only one-off tasks can be a priority (repeats and habits never carry a star).
    var p = pulse(), C = p.over.concat(p.todayOpen).concat(items("nodate").filter(isTaskItem).slice(0, 2))
      .filter(function (i) { return !i.raw.repeat; });
    return '<div class="nv-sheet-b nv-morn"><div class="nv-talk">' + jstar("excited") + '<div class="nv-bub">' + esc(tw("nv.pu.m_ask", { n: STAR_MAX })) + "</div></div>"
      + '<div class="nv-mcount">' + ic("star") + esc(tw("nv.pu.m_count", { a: p.star.length, b: STAR_MAX })) + "</div>"
      + C.map(function (i) {
        var on = starOn(i), when = !i.date ? tw("nv.d.none") : i.over ? tw("nv.st.over", { d: shortDate(i.date) }) : tw("nv.d.today") + (i.time ? ", " + i.time : "");
        return '<div class="nv-mrow' + (on ? " on" : "") + '"><span class="nv-grow"><span class="nv-ti">' + esc(i.title) + '</span><span class="nv-nx">' + esc(when) + "</span></span>" + starBtn(i) + "</div>";
      }).join("") + '<div class="nv-acts end"><button type="button" class="nv-btn pri" data-act="sheetclose">' + ic("sunrise") + esc(tw("nv.pu.m_go")) + "</button></div></div>";
  }
  // Moving a task for the third time: settle it instead.
  function stuckHtml(sh) {
    var it = find(sh.id); if (!it) return "";
    var b = function (a, icon, key, cls) { return '<button type="button" class="nv-mi' + (cls ? " " + cls : "") + '" data-act="' + a + '" data-id="' + esc(it.id) + '">' + ic(icon) + esc(tw(key)) + "</button>"; };
    return sheetFrame(it.title, '<div class="nv-sheet-b"><div class="nv-talk nv-stuck">' + jstar("suspicious") + '<div class="nv-bub">' + esc(tw("nv.pu.stuck_q", { n: it.raw.moves, k: it.raw.moves + 1 })) + "</div></div>"
      + b("stk-today", "zap", "nv.pu.stk_today") + b("stk-split", "list-checks", "nv.pu.stk_split") + b("stk-del", "trash-2", "nv.pu.stk_del", "danger") + b("stk-move", "calendar", "nv.pu.stk_move") + "</div>");
  }
  // Celebrations, one at a time: clean day, overdue cleared, a milestone of finished tasks.
  function celebrate(b0, t0) {
    if (!S || !S.me || S.tab !== "me") return false;
    var a = pulse(), tot = Number((S.my && S.my.done_total) || 0), Q = [], cleared = b0.over.length > 0 && !a.over.length;
    if (cleared) { S.ovAdd = (S.ovAdd || 0) + 1; mine({ __url: "/my-tasks/mark", kind: "over_clear" }); }
    if (a.clean && !b0.clean) Q.push({ kind: "cel", type: "clean", badge: cleared, thaw: b0.frozen });
    else if (cleared) Q.push({ kind: "cel", type: "over", thaw: b0.frozen });
    var mile = MILES_T.find(function (x) { return t0 < x && tot >= x; });
    if (mile) Q.push({ kind: "cel", type: "mile", n: mile });
    if (!Q.length) return false;
    S.celQ = Q; setTimeout(nextCel, 350); return true;
  }
  function nextCel() {
    if (!S || !S.celQ || !S.celQ.length) return;
    S.sheet = S.celQ.shift(); renderLayer();
    // The celebration owns the screen: no pop-up star or toast on top of its buttons.
    var pp = document.querySelector(".nv-pop"), tt = document.querySelector(".nv-toast");
    if (pp) pp.hidden = true;
    if (tt) { tt.hidden = true; clearTimeout(toastT); }
    if (S.sheet.type !== "over") confetti();
    sfx(S.sheet.thaw ? "thaw" : "cel");
    buzz([12, 60, 18]);
  }
  function celHtml(sh) {
    var p = pulse(), body = "", btn = function (a, key, cls) { return '<button type="button" class="nv-btn' + (cls ? " " + cls : "") + '" data-act="' + a + '">' + esc(tw(key)) + "</button>"; };
    if (sh.type === "clean") body = '<span class="nv-celi f">' + FLAME + '</span><div class="nv-celn">' + p.cur + '</div><div class="nv-cell">' + esc(tw("nv.pu.cs_label")) + "</div><h3>" + esc(tw("nv.pu.c_clean")) + "</h3><p>" + esc(tw(sh.thaw ? "nv.pu.c_clean_thaw" : "nv.pu.c_clean_sub")) + "</p>"
      + (sh.badge ? '<div class="nv-celb">' + ic("trophy") + esc(tw("nv.pu.c_badge", { n: overClears() })) + "</div>" : "") + '<div class="nv-acts col">' + btn("plan-tom", "nv.pu.c_plan", "pri") + btn("sheetclose", "nv.pu.c_later", "ghost") + "</div>";
    else if (sh.type === "over") body = '<span class="nv-celi tr">' + ic("trophy") + "</span><h3>" + esc(tw("nv.pu.c_over")) + "</h3><p>" + esc(tw("nv.pu.ok_over", { n: overClears() })) + "</p>"
      + (sh.thaw ? '<div class="nv-celb i">' + ic("snowflake") + esc(tw("nv.pu.c_thaw", { n: p.cur })) + "</div>" : "") + (p.todayOpen.length ? "<p>" + esc(tw("nv.pu.c_over_left", { n: p.todayOpen.length })) + "</p>" : "") + '<div class="nv-acts col">' + btn("sheetclose", "nv.pu.c_go", "pri") + "</div>";
    else body = jstar("love") + "<h3>" + esc(tw("nv.pu.c_mile", { n: sh.n })) + "</h3><p>" + esc(tw("nv.pu.c_mile_sub", { n: sh.n, m: MILES_T.find(function (x) { return x > sh.n; }) || sh.n * 2 })) + '</p><div class="nv-celb">' + ic("trophy") + esc(tw("nv.pu.c_mile_badge", { n: sh.n })) + '</div><div class="nv-acts col">' + btn("sheetclose", "nv.pu.c_yay", "pri") + "</div>";
    return '<div class="nv-sheet-scrim" data-act="sheetclose"></div><div class="nv-sheet nv-cel" role="dialog" aria-modal="true" aria-label="' + esc(tw("nv.pu.c_aria")) + '">' + body + "</div>";
  }
  // Ticking one of my tasks: the tick pops right away (sparks, a short buzz; gold stars for a priority), then the server.
  async function checkWithReward(it, id, m, date, el) {
    var scope = (el && el.closest(".nv-desk, .nv-phone, .nv-layer")) || visibleRoot(), cks = scope.querySelectorAll(".nv-ck"), box = null, star = starOn(it);
    for (var i = 0; i < cks.length; i++) if (cks[i].dataset.id === id) { box = cks[i]; break; }
    if (box) {
      box.classList.add("on", "pop"); box.innerHTML = ic("check");
      var rw = box.closest(".nv-rw"); if (rw) { var rr = rw.querySelector(".nv-row"); if (rr) rr.classList.add("done"); }
      var bx = box.getBoundingClientRect(); burst(bx.left + bx.width / 2, bx.top + bx.height / 2, star);
    }
    sfx(star ? "star" : "tick");
    buzz(star ? [10, 40, 14] : 12);
    await new Promise(function (res) { setTimeout(res, 450); });
    var r = await act(mine({ __url: "/my-tasks/check", id: m.id, date: date }), "", null);
    if (S && r && r.ok === false) render();          // not ticked after all (no network, or somebody else's screen is viewed)
    if (!r || r.ok === false || !S) return r;
    var p1 = pulse();
    toast(star ? tw("nv.pu.ok_star", { a: p1.starDone, b: p1.star.length }) : tw("nv.ok.done", { t: it.title }), function () { mine({ __url: "/my-tasks/uncheck", id: m.id, date: date }).then(load).then(render); });
    // A surprise now and then (always the first time a session ticks): a variable reward keeps it fun.
    if (!S.lastCel && (!S.puTicked || Math.random() < 0.3)) {
      S.puTicked = true;
      var lines = [p1.left ? tw("nv.pu.sp_left", { t: shortTitle(it.title), n: p1.left }) : "", tw("nv.pu.sp_count", { n: p1.doneToday }),
        (it.raw.moves || 0) ? tw("nv.pu.sp_moved", { n: it.raw.moves }) : "", it.over ? tw("nv.pu.sp_over") : "", star ? tw("nv.pu.sp_star") : "", tw("nv.pu.sp_step")].filter(Boolean);
      setTimeout(function () { popStar(lines[Math.floor(Math.random() * lines.length)], ["happy", "excited", "love", "wink"][Math.floor(Math.random() * 4)]); }, 150);
    }
    return r;
  }
  // ---- sounds (owner, 2026-11-06: "nút tích nghe thật đã tai, nút phá băng cũng vậy") ----
  // The synth lives in ui-sound.js with the on/off switch beside the light/dark one; nothing plays when it is off.
  function sfx(kind) { try { if (window.JavisSound) window.JavisSound.play(kind); } catch (e) { /* no sound is fine */ } }
  // ---- effects (all of them skipped with reduced motion) ----
  function calm() { return window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches; }
  function buzz(p) { try { if (navigator.vibrate) navigator.vibrate(p); } catch (e) { /* desktop */ } }
  function burst(x, y, star, cls) {
    if (calm()) return;
    var n = cls === "ice" ? 12 : star ? 9 : 7;
    for (var i = 0; i < n; i++) {
      var s = document.createElement("span"), a = Math.PI * 2 * i / n + Math.random() * 0.5, r = (star ? 40 : cls === "ice" ? 36 : 26) + Math.random() * 16;
      s.className = "nv-spark" + (star ? " st" : "") + (cls ? " " + cls : ""); s.style.left = x + "px"; s.style.top = y + "px";
      s.style.setProperty("--dx", (Math.cos(a) * r).toFixed(1) + "px"); s.style.setProperty("--dy", (Math.sin(a) * r).toFixed(1) + "px");
      if (star) s.innerHTML = ic("star");
      document.body.appendChild(s); setTimeout(function (el) { el.remove(); }.bind(null, s), 760);
    }
  }
  function confetti() {
    if (calm()) return;
    var c = document.createElement("canvas"), dpr = window.devicePixelRatio || 1;
    c.className = "nv-confetti"; document.body.appendChild(c);
    var W = c.width = innerWidth * dpr, H = c.height = innerHeight * dpr, ctx = c.getContext("2d"), P = [], cols = ["#f97316", "#eab308", "#22c55e", "#3b82f6", "#ec4899", "#fd6100"];
    for (var i = 0; i < 150; i++) P.push({ x: W / 2 + (Math.random() - 0.5) * W * 0.25, y: H * 0.38, vx: (Math.random() - 0.5) * 17 * dpr, vy: (-Math.random() * 15 - 5) * dpr, s: (5 + Math.random() * 5) * dpr, r: Math.random() * 6, vr: (Math.random() - 0.5) * 0.35, c: cols[i % cols.length] });
    var t0 = performance.now();
    (function f(t) {
      ctx.clearRect(0, 0, W, H);
      P.forEach(function (q) { q.vy += 0.42 * dpr; q.x += q.vx; q.y += q.vy; q.vx *= 0.985; q.r += q.vr; ctx.save(); ctx.translate(q.x, q.y); ctx.rotate(q.r); ctx.fillStyle = q.c; ctx.fillRect(-q.s / 2, -q.s / 4, q.s, q.s / 2); ctx.restore(); });
      if (t - t0 < 2400) requestAnimationFrame(f); else c.remove();
    })(t0);
  }
  var popT = null;
  function popStar(text, mood) {
    var el = document.querySelector(".nv-pop");
    if (!el) { el = document.createElement("div"); el.className = "nv-pop nv-root"; el.setAttribute("aria-live", "polite"); document.body.appendChild(el); }
    el.innerHTML = jstar(mood || "excited") + '<div class="nv-popb">' + esc(text) + "</div>";
    el.hidden = false; el.classList.remove("in"); void el.offsetWidth; el.classList.add("in");
    clearTimeout(popT); popT = setTimeout(function () { el.hidden = true; }, 3600);
  }
  function shake(k) {
    S.root.querySelectorAll('[data-pk="' + k + '"]').forEach(function (t) { t.classList.remove("shake"); void t.offsetWidth; t.classList.add("shake"); });
  }
  // After each draw: the today ring fills from where it was, and a tile whose number changed gives a little bump.
  function pulseMotion() {
    var rf = S.root.querySelectorAll(".nv-pring .rf");
    if (rf.length) {
      requestAnimationFrame(function () { requestAnimationFrame(function () { rf.forEach(function (c) { c.setAttribute("stroke-dashoffset", c.getAttribute("data-to")); }); }); });
      S.ringAt = Number(rf[0].getAttribute("data-pct"));
    }
    var prev = S.puPrev || {}, next = {};
    S.root.querySelectorAll(".nv-put").forEach(function (t) {
      var k = t.dataset.pk, v = t.querySelector("b").textContent + "|" + t.className.replace(/\s*(bump|shake)/g, "");
      if (prev[k] != null && prev[k] !== v) t.classList.add("bump");
      next[k] = v;
    });
    S.puPrev = next;
  }

  // ---------- render + events ----------
  function renderLayer() {
    var L = S.root.querySelector(".nv-layer");
    var it = S.sel && window.innerWidth > 760 ? find(S.sel) : null;
    L.innerHTML = (S.layer === "form" ? formHtml() : it ? drawerHtml(it) : "") + sheetHtml();
    var te = L.querySelector(".nv-titleed"); if (te) fitTA(te);
  }
  function fitTA(el) { el.style.height = "auto"; el.style.height = el.scrollHeight + "px"; }
  function render() {
    if (!S || !S.ai) return;
    if (S.only) return renderLayer();
    var phone = isPhone();
    if (phone) { clearDesk(); renderPhone(); } else { renderDesk(); clearPhone(); }
    renderLayer(); pulseMotion();
    S.phoneDrawn = phone;
    S.touched = false;
  }
  // The window crossed the width where the layouts switch: the one now on screen has not been drawn yet.
  function onResize() {
    fitSide();
    if (S && S.ai && S.phoneDrawn !== undefined && S.phoneDrawn !== isPhone()) render();
  }
  function markTouched() { if (S) S.touched = true; }
  function setView(v) { S.view = v; S.sel = null; lsSet("view." + S.tab, v); render(); }
  // A remembered list that is gone (a deleted tag, a person who left, a tab without lists): the first one.
  function fixView() {
    if (S.tab === "team" && !hasTeam()) { S.tab = S.mem ? "me" : "ai"; S.view = lsGet("view." + S.tab, "today"); S.phone = { screen: "home" }; }
    if (S.tab === "team") { if (!crew().known(S.view)) S.view = "t-all"; return; }
    if ((S.view !== "stats" || S.mem) && !lists().some(function (L) { return L[0] === S.view; }) && S.view.indexOf(S.tab === "me" ? "proj:" : "who:") !== 0) S.view = "today";
  }
  function setTab(tab) {
    S.tab = tab; lsSet("tab", tab);
    S.view = lsGet("view." + tab, "today");
    fixView();
    S.sel = null; S.phone = { screen: "home" }; render();
    if (tab === "me") morning(false);
  }
  function openDetail(oid) {
    if (window.innerWidth <= 760) { S.phone = { screen: "detail", id: oid, from: S.phone.screen === "list" ? S.phone.list : "" }; render(); window.scrollTo(0, 0); }
    else { S.sel = oid; render(); }
  }

  function onClick(e) {
    var t = e.target;
    var a = t.closest("[data-act]");
    if (a && S.root.contains(a)) {
      var act_ = a.dataset.act, id = a.dataset.id;
      if (act_ === "close" && S.only) { closeGive(null); return; }
      if (act_ === "close") { S.sel = null; S.layer = null; S.form = null; renderLayer(); return; }
      if (act_ === "sheetclose") {
        if (S.sheet && S.sheet.kind === "cel" && S.celQ && S.celQ.length) { nextCel(); return; }
        if (S.sheet && S.sheet.kind === "morning") lsSet("morning", today());
        S.sheet = null; renderLayer(); return;
      }
      if (act_ === "menu") { S.sheet = { kind: "menu", id: id }; renderLayer(); return; }
      if (act_ === "fold") { S.showDone = !S.showDone; render(); return; }
      if (act_ === "tab") { setTab(a.dataset.v); return; }
      if (act_ === "morewho" || act_ === "moreproj") { var k = act_ === "morewho" ? "moreWho" : "moreProj"; S[k] = !S[k]; lsSet(k, S[k] ? "1" : ""); render(); return; }
      if (act_ === "fset") { keepFormText(); S.form[a.dataset.k] = a.dataset.v;
        if (a.dataset.k === "kind" && a.dataset.v === "appt") { if (S.form.who !== "staff") S.form.who = "me"; if (!S.form.date) S.form.date = today(); if (!S.form.time) S.form.time = fromMin(Math.ceil((toMin(hmOf(new Date())) + 30) / 30) * 30); } if (a.dataset.k === "who" && a.dataset.v !== "ai" && S.form.rule && (S.form.rule.unit === "min" || S.form.rule.unit === "hour")) S.form.rule = null; renderLayer(); return; }
      if (act_ === "new") { openForm(null); return; }
      if (act_ === "st-range") { if (window.JavisTaskStats) window.JavisTaskStats.openRange(a, statsCtx()); return; }
      if (act_ === "st-mins") { if (window.JavisTaskStats) window.JavisTaskStats.toggleMinutes(statsCtx()); return; }
      if (act_ === "st-give") { var gi = find(id); if (gi) { giveToJavis(gi).then(function () { if (window.JavisTaskStats) window.JavisTaskStats.refresh(); render(); }); } return; }
      if (act_ === "pick-date" || act_ === "pick-rep") { if (id === "new") keepFormText(); }
      doAct(act_, id, a);
      return;
    }
    var v = t.closest("[data-view]"); if (v) { setView(v.dataset.view); return; }
    var pl = t.closest("[data-pl]"); if (pl) { S.phone = { screen: "list", list: pl.dataset.pl }; S.view = pl.dataset.pl; render(); window.scrollTo(0, 0); return; }
    var pb = t.closest("[data-pback]"); if (pb) { S.phone = S.phone.screen === "detail" && S.phone.from ? { screen: "list", list: S.phone.from } : { screen: "home" }; render(); return; }
    var o = t.closest("[data-open]");
    if (o) { var oid = o.dataset.open; if (find(oid)) openDetail(oid); }
  }
  async function onChange(e) {
    var el = e.target;
    if (!S.root.contains(el)) return;
    if (el.dataset.adur) { var at1 = S.my.tasks.find(function (x) { return x.id === el.dataset.adur; }); return act(mine({ __url: "/my-tasks/update", id: at1.id, end: fromMin(toMin(at1.time) + Number(el.value)) }), tw("nv.saved")); }
    if (el.dataset.arem) return act(mine({ __url: "/my-tasks/update", id: el.dataset.arem, remind: el.value }), tw("nv.saved"));
    if (el.dataset.aloc) return act(mine({ __url: "/my-tasks/update", id: el.dataset.aloc, location: el.value.trim() }), tw("nv.saved"));
    if (el.dataset.hrem || el.dataset.hat) {
      var ht = S.my.tasks.find(function (x) { return x.id === (el.dataset.hrem || el.dataset.hat); }); if (!ht) return;
      var nh = Object.assign({}, ht.habit, el.dataset.hrem ? { remind: el.value } : { at: el.value });
      return act(mine({ __url: "/my-tasks/update", id: ht.id, habit: nh }), nh.remind === "off" ? tw("nv.h.r_off_ok") : nh.remind === "auto" ? tw("nv.h.r_auto_ok") : tw("nv.h.r_time_ok", { t: nh.at || "21:00" }));
    }
    if (el.dataset.dp === "time") { S.sheet.d.time = el.value; return; }
    if (el.dataset.dp === "other") { if (el.value) { S.sheet.d.time = el.value; renderLayer(); } return; }
    if (el.dataset.rp === "unit") { S.sheet.r.unit = el.value; if (el.value === "week" && !(S.sheet.r.days || []).length) S.sheet.r.days = [new Date().getDay()]; renderLayer(); return; }
    if (el.dataset.rp === "n") { S.sheet.r.n = Math.max(1, Math.min(365, Number(el.value) || 1)); return; }
    if (el.dataset.ttitle || el.dataset.tnotes) return crew().change(el);
    if (el.dataset.nfile) { var fl = Array.prototype.slice.call(el.files || []); el.value = ""; return uploadToNotes(el.dataset.nfile, fl); }
    if (el.dataset.subt) {
      var t = mineTask(el.dataset.subt); if (!t) return;
      var k = Number(el.dataset.v), txt = el.value.trim();
      // Emptying a subtask's name deletes it.
      var subs = (t.subs || []).map(function (x, i) { return i === k ? { t: txt, done: !!x.done } : { t: x.t, done: !!x.done }; }).filter(function (x) { return x.t; });
      return act(mine({ __url: "/my-tasks/update", id: t.id, subs: subs }), "");
    }
    if (el.dataset.mtitle) { var v = el.value.trim(); if (v) return act(mine({ __url: "/my-tasks/update", id: el.dataset.mtitle, title: v }), tw("nv.saved")); return; }
    if (el.dataset.mnotes) return act(mine({ __url: "/my-tasks/update", id: el.dataset.mnotes, notes: el.value }), tw("nv.saved"));
  }
  async function onSubmit(e) {
    var f = e.target;
    if (!S.root.contains(f)) return;
    e.preventDefault();
    var b = brain();
    if (f.dataset.form) return submitForm();
    if (f.dataset.treply || f.dataset.twhy) return crew().submit(f);
    if (f.dataset.puq) {
      var qi = f.querySelector("input"), qt = qi.value.trim(); if (!qt) { qi.focus(); return; }
      var qv = f.dataset.puq, qd = qv === "nodate" ? null : qv === "week" ? addDays(today(), 1) : today();
      await act(mine({ __url: "/my-tasks", title: qt, date: qd, tags: qv.indexOf("proj:") === 0 ? [qv.slice(5)] : [] }), tw("nv.f.added"));
      buzz(10); popStar(tw("nv.pu.sp_first"), "excited"); return;
    }
    if (f.dataset.stmins && window.JavisTaskStats) return window.JavisTaskStats.saveMinutes(f, statsCtx());
    if (f.dataset.pform) {
      var name = S.root.querySelector("#nvPName").value.trim(); if (!name) return;
      var sh = S.sheet; S.sheet = null;
      return act(mine({ __url: "/my-tasks/project", id: sh.id || undefined, name: name, color: sh.color }), sh.id ? tw("nv.saved") : tw("nv.p.created"));
    }
    if (f.dataset.tagnew) {
      var tn = f.querySelector("input").value.trim(); if (!tn) return;
      var tid = f.dataset.tagnew, cr = await mine({ __url: "/my-tasks/project", name: tn, color: freeColor() });
      if (!cr || cr.ok === false) { toast((cr && cr.error) || tw("nv.err.generic")); return; }
      if (tid === "new") { S.form.tags = (S.form.tags || []).concat([cr.project.id]); await load(); renderLayer(); }
      else { var tk = mineTask(tid); await act(mine({ __url: "/my-tasks/update", id: tid, tags: tagsOf(tk || {}).concat([cr.project.id]) }), tw("nv.p.created")); }
      var ni = S.root.querySelector("[data-tagnew] input"); if (ni) ni.focus();
      return;
    }
    if (f.dataset.msubadd) {
      var inp = f.querySelector("input"), txt = inp.value.trim(); if (!txt) return;
      var t = S.my.tasks.find(function (x) { return x.id === f.dataset.msubadd; }); if (!t) return;
      await act(mine({ __url: "/my-tasks/update", id: t.id, subs: (t.subs || []).concat([{ t: txt, done: false }]) }), "");
      var again = S.root.querySelector('[data-msubadd="' + t.id + '"] input'); if (again) again.focus();
      return;
    }
    if (f.dataset.answer) { var it = find(f.dataset.answer); return act(postForm("/kanban/task/answer", { brain: b, id: it.ref, answer: f.querySelector("textarea").value }), tw("nv.ok.sent")); }
    if (f.dataset.follow) { var it2 = find(f.dataset.follow); return act(postForm("/kanban/task/followup", { brain: b, id: it2.ref, text: f.querySelector("textarea").value }), tw("nv.ok.sent")); }
  }
  function onKey(e) {
    if (!S) return;
    if (e.key === "Escape" && S.only) { if (S.sheet) { S.sheet = null; renderLayer(); } else closeGive(null); return; }
    if (e.key === "Escape" && (S.sel || S.layer || S.sheet)) { S.sel = null; S.layer = null; S.sheet = null; renderLayer(); return; }
    var c = e.target.closest && e.target.closest(".nv-root [role=checkbox], .nv-root .nv-subb");
    if (c && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); c.click(); }
    if (e.key === "Enter" && e.target.dataset && e.target.dataset.subt) { e.preventDefault(); e.target.blur(); }
  }
  function onInput(e) {
    if (e.target.classList && e.target.classList.contains("nv-titleed")) fitTA(e.target);
    if (e.target.dataset && e.target.dataset.tpq && S.sheet) {
      S.sheet.q = e.target.value; renderLayer();
      var pq = S.root.querySelector("[data-tpq]"); if (pq) { pq.focus(); pq.setSelectionRange(pq.value.length, pq.value.length); }
      return;
    }
    if (e.target.dataset && e.target.dataset.nlq != null && S.sheet && S.sheet.kind === "note") {
      var q2 = e.target.value.trim(); S.sheet.q = q2; S.sheet.res = null;
      var box = S.root.querySelector(".nv-nlres"); if (box) box.innerHTML = noteResults(S.sheet);
      clearTimeout(S.nlT); if (q2) S.nlT = setTimeout(function () { searchNotes(S.sheet.id, q2); }, 250);
    }
  }
  // Paste or drop files into a task's notes, like the chat box: they upload and get linked.
  function onPasteFiles(e) {
    var ta = e.target && e.target.dataset && e.target.dataset.mnotes ? e.target : null; if (!ta) return;
    var dt = e.clipboardData || e.dataTransfer, files = dt && dt.files ? Array.prototype.slice.call(dt.files) : [];
    if (!files.length) return;
    e.preventDefault();
    uploadToNotes(ta.dataset.mnotes, files);
  }
  // 0.463.0: drag a tag in the side column to put it in another place (phone: Move up/down in its menu).
  function onDrag(e) {
    var row_ = e.target.closest && e.target.closest("[data-tagdrag]");
    if (e.type === "dragstart") { if (!row_) return; S.drag = row_.dataset.tagdrag; e.dataTransfer.effectAllowed = "move"; try { e.dataTransfer.setData("text/plain", S.drag); } catch (x) { /* old browsers */ } return; }
    if (!S.drag) return;
    S.root.querySelectorAll(".nv-lirow.drop").forEach(function (x) { x.classList.remove("drop"); });
    if (e.type === "dragend") { S.drag = null; return; }
    if (!row_) return;
    e.preventDefault();
    if (e.type === "dragover") { row_.classList.add("drop"); return; }
    var from = S.drag, to = row_.dataset.tagdrag; S.drag = null;
    if (from === to) return;
    var ids = projectsList().list.map(function (x) { return x.id; });
    ids.splice(ids.indexOf(to), 0, ids.splice(ids.indexOf(from), 1)[0]);
    reorderTags(ids);
  }

  async function mount(el) {
    if (S) unmount();
    var tab = "ai";   // 0.428.0: the page always opens on Javis's tasks; each tab still remembers its list
    S = { root: el, tab: tab, view: lsGet("view." + tab, "today"), q: "", sel: null, layer: null, sheet: null, form: null, hidden: {}, showDone: false,
      hmsgHide: lsGet("hmsgx", "") === isoOf(new Date()), pmsgHide: lsGet("pmsgx", "") === isoOf(new Date()), moreWho: lsGet("moreWho", "") === "1", moreProj: lsGet("moreProj", "") === "1", phone: { screen: "home" }, agents: null, ai: null, me: null, my: null, subOpen: {} };
    // An account that is not the owner opens on what it has to do today.
    S.mem = !!(window.JavisAccount && window.JavisAccount.member && window.JavisAccount.member());
    if (S.mem) { S.tab = "me"; S.view = "today"; S.phone = { screen: "list", list: "today" }; S.pmsgHide = true; }
    var legacy = lsGet("view", "");   // the old Scheduled link sets "rep" for the Javis tab
    if (legacy) { try { localStorage.removeItem(LS + "view"); } catch (e2) { /* ignore */ } if (legacy === "rep") { S.tab = "ai"; S.view = "rep"; } }
    el.classList.add("nv-root");
    el.innerHTML = '<div class="nv-desk"><nav class="nv-side" aria-label="' + esc(tw("nv.title")) + '"></nav><section class="nv-main"><div class="nv-top"></div>'
      + '<div class="nv-search">' + ic("search") + '<input type="search" id="nvQ" autocomplete="off" placeholder="' + esc(tw("nv.search_ph")) + '" aria-label="' + esc(tw("nv.search_ph")) + '"></div>'
      + '<div class="nv-askbox"></div><div class="nv-view"><div class="nv-empty">' + esc(tw("common.loading")) + "</div></div></section></div>"
      + '<div class="nv-phone"><div class="nv-ptabs"></div><div class="nv-pbody"></div></div>'
      + '<button type="button" class="nv-fab" data-act="new" aria-label="' + esc(tw("nv.f.add_any")) + '" title="' + esc(tw("nv.f.add_any")) + '">' + ic("plus") + "</button><div class=\"nv-layer\"></div>";
    el.addEventListener("click", onClick);
    el.addEventListener("change", onChange);
    el.addEventListener("submit", onSubmit);
    el.addEventListener("input", onInput);
    ["dragstart", "dragover", "drop", "dragend"].forEach(function (k) { el.addEventListener(k, onDrag); });
    el.addEventListener("paste", onPasteFiles);
    el.addEventListener("drop", onPasteFiles);
    // Anything the user does inside the page makes the next draw a full one (see put()).
    ["click", "change", "submit", "input", "keydown", "dragstart", "drop", "paste"].forEach(function (k) { el.addEventListener(k, markTouched, true); });
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", onResize);
    document.addEventListener("scroll", fitSide, { passive: true, capture: true });   // the page scrolls inside #cviewBody
    // The list follows the search box a moment after the last key, not on every key (2026-11-13): each redraw of a long
    // list held the page long enough for the next letter to appear late. The wait is short enough to feel immediate.
    el.querySelector("#nvQ").addEventListener("input", function (e) {
      S.q = e.target.value;
      clearTimeout(S.qT);
      S.qT = setTimeout(function () { if (S && S.root === el) put(S.root.querySelector(".nv-view"), viewHtml(S.view)); }, SEARCH_WAIT_MS);
    });
    // Seen this page a moment ago: draw that at once, then refresh behind it.
    if (useLast()) { try { fixView(); render(); } catch (e) { S.ai = null; } }
    await load();
    if (!S || S.root !== el) return;
    fixView();
    // An open drawer or sheet from the instant draw stays as it is; the next poll redraws once it closes.
    if (!(S.sheet || S.layer || S.sel)) render();
    schedulePoll();
  }
  function unmount() {
    if (!S) return;
    keepLast();
    if (S.only) { closeGive(null); return; }
    clearTimeout(S.poll);
    clearTimeout(S.qT);
    document.removeEventListener("keydown", onKey);
    window.removeEventListener("resize", onResize);
    document.removeEventListener("scroll", fitSide, { capture: true });
    S = null;
  }

  // Javis opens a Kanban job on screen (ui-actions.js, action open_task): Javis tab, details of that job.
  function show(ref) { return openItem("k:" + String(ref || "").replace(/^k:/, "")); }
  // A `#task=<id>` link (console.js runDeepLink) opens one item: a Kanban job (k:), a reminder (r:) or one of the
  // owner's own tasks (m:). It picks the tab the item lives on, reloads once when the item is not in the lists yet
  // (made a moment ago), and answers false when this brain has no such item.
  async function openItem(id) {
    if (!S || !S.ai) return false;
    id = String(id || "");
    var tab = id.indexOf("m:") === 0 ? "me" : id.indexOf("t:") === 0 ? "team" : "ai";
    if ((S.mem && tab === "ai") || (tab === "team" && !hasTeam())) return false;
    if (S.tab !== tab) setTab(tab);
    if (!find(id)) { await load(); if (!S) return false; }
    if (!find(id)) return false;
    // The morning sheet setTab("me") may have raised would sit on top of the item the link asked for.
    if (S.sheet && S.sheet.kind === "morning") S.sheet = null;
    openDetail(id);
    return true;
  }

  function invalidateMine(b) {
    if (LAST && LAST.brain === b) LAST = null;
    if (S && brain() === b) load().then(render);
  }
  // ---------- giving a task from somewhere else (a team chat): this page's own form, over whatever is on screen ----------
  // o: {team, text, person, give: [account ids], names, faces, done(answer | null)}. The Tasks page itself is not open then.
  function openGive(o) {
    if (S) unmount();
    var el = document.createElement("div");
    el.className = "nv-root nv-only";
    el.innerHTML = '<div class="nv-layer"></div>';
    document.body.appendChild(el);
    var none = { items: [], recurring: [], fails: [], ask: [], today: isoOf(new Date()) };
    S = { root: el, only: o, tab: "team", view: "t-all", q: "", sel: null, sheet: null, hidden: {}, phone: { screen: "home" }, ai: none, me: none, my: { tasks: [], projects: [] },
      mem: !!(window.JavisAccount && window.JavisAccount.member && window.JavisAccount.member()) };
    S.tm = { on: true, show: true, me: "", people: [], byId: {}, teams: [], need: 0, give: (o.give || []).map(function (id) { return { id: id, team: o.team }; }), names: o.names || {}, faces: o.faces || {} };
    S.form = { who: "staff", team: o.team, people: o.person && (o.give || []).indexOf(o.person) >= 0 ? [o.person] : [], text: String(o.text || "").slice(0, 300), mode: "do", date: today(), time: "", rule: null, habit: "", tags: [], cid: cid() };
    S.layer = "form";
    el.addEventListener("click", onClick);
    el.addEventListener("change", onChange);
    el.addEventListener("submit", onSubmit);
    el.addEventListener("input", onInput);
    document.addEventListener("keydown", onKey);
    renderLayer();
    var w = el.querySelector("#nvW"); if (w) w.focus();
  }
  function closeGive(answer) {
    var o = S.only, el = S.root;
    document.removeEventListener("keydown", onKey);
    S = null;
    el.remove();
    if (o.done) o.done(answer);
  }

  window.JavisTasks = { mount: mount, unmount: unmount, show: show, ready: function () { return !!(S && S.ai && !S.only); }, openGive: openGive, openItem: openItem, invalidateMine: invalidateMine, morning: function (force) { return morning(force); }, _model: model_ };
})();
