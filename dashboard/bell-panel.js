/* bell-panel.js - what the bell's panel shows (2026-11-29).

   Owner, 29/11/2026: "gom chung vào và có nút lọc", then "fancy, đẹp, đơn giản và dễ hiểu", and on a phone "nhìn text
   được nhiều hơn": the three tabs (Mine / News / Filter) became ONE list grouped by day, with a filter button.
     - Four kinds, a coloured dot each: needs you (red), job results (green), reminders (blue), news from Javis (purple).
     - One column per notice: a small line (dot, kind, time, unread dot, the ... button), then the title and the line
       under it across the whole width. A notice that needs you carries its main button.
     - The ... menu holds what used to sit on the card: mark read, "useful, keep telling me" / "no need to tell me this
       kind" (Javis Core learns from them, /inbox/react), delete (news: hide).
     - The filter menu ends with Javis Core's two views: the notices it kept quiet, and its settings (each group's mode,
       rules, undo), which were the Filter tab.
   Read notices still leave the list (0.408.0), with a "Show N read" link at the bottom.

   notifications.js owns the data, the counts and every action; it calls JavisBellPanel.draw(api) whenever the open
   panel must be drawn. This file only draws and wires the clicks, and loads lazily (nap-cham.js group "bellpanel"). */
(function () {
  "use strict";
  var CATS = ["all", "need", "done", "remind", "news"];
  var PAGE_SIZE = 20;   // a long list shows 20 at a time, "Load N more" under it (design-style.md: 20 a page)
  var GROUPS = ["reminder", "suggest", "question", "chatbot", "connection", "incident", "job", "agent", "team", "answer", "cost",
    "update", "other"];
  var MODES = ["all", "important", "urgent", "off"];
  // Full keys spelled out, so the i18n check finds every one of them.
  var GROUP_KEY = { reminder: "noti.grp_reminder", question: "noti.grp_question", chatbot: "noti.grp_chatbot",
    connection: "noti.grp_connection", incident: "noti.grp_incident", job: "noti.grp_job", agent: "noti.grp_agent",
    suggest: "noti.grp_suggest",
    team: "noti.grp_team", answer: "noti.grp_answer", cost: "noti.grp_cost", update: "noti.grp_update", other: "noti.grp_other" };
  var MODE_KEY = { all: "noti.mode_all", important: "noti.mode_important", urgent: "noti.mode_urgent", off: "noti.mode_off" };
  var BUDGETS = [5, 8, 12, 20, 0];
  var CAT_KEY = { all: "noti.cat_all", need: "noti.cat_need", done: "noti.cat_done", remind: "noti.cat_remind", news: "noti.cat_news" };
  var CAT_SHORT = { need: "noti.cs_need", done: "noti.cs_done", remind: "noti.cs_remind", news: "noti.cs_news" };
  var CAT_SUB = { all: "noti.cd_all", need: "noti.cd_need", done: "noti.cd_done", remind: "noti.cd_remind", news: "noti.cd_news" };
  var NEWS_KIND = { update: "noti.kind_update", community: "noti.kind_community", marketing: "noti.kind_marketing",
    security: "noti.kind_security" };

  var A = null;   // the api notifications.js hands over on each draw
  function t(k, v) { return window.t(k, v); }
  function esc(v) { return A.esc(v); }
  function icon(n) { return typeof window.ic === "function" ? window.ic(n) : ""; }
  function byId(id) { return document.getElementById(id); }

  // A news item's date ("2026-11-29", or "29/11/2026 14:05") as epoch seconds; 0 when there is none.
  function newsTs(item) {
    var s = String(item.published_at || "");
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
    if (m) return new Date(+m[1], +m[2] - 1, +m[3], 12).getTime() / 1000;
    m = /^(\d{2})\/(\d{2})\/(\d{4})(?:\s+(\d{2}):(\d{2}))?/.exec(s);
    if (m) return new Date(+m[3], +m[2] - 1, +m[1], +(m[4] || 12), +(m[5] || 0)).getTime() / 1000;
    return 0;
  }
  // "Today", "Yesterday" or "Earlier" for a timestamp in seconds.
  function dayOf(ts) {
    if (!ts) return "noti.day_older";
    var d = new Date(ts * 1000), now = new Date();
    var start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    if (d.getTime() >= start) return "noti.day_today";
    if (d.getTime() >= start - 86400000) return "noti.day_yesterday";
    return "noti.day_older";
  }

  // The rows of the list view: unread inbox notices and news (all of them with "Show read"), of the chosen kind.
  function rows(S, filtered) {
    var out = [];
    S.thu.forEach(function (x) {
      if (!!x.filtered !== filtered) return;
      if (!filtered && S.f !== "all" && A.catOf(x) !== S.f) return;
      out.push({ src: "inbox", it: x, ts: Number(x.ts) || 0, unread: !x.read, cat: A.catOf(x) });
    });
    if (!filtered && (S.f === "all" || S.f === "news")) {
      S.items.forEach(function (x) {
        if (S.an.has(String(x.id))) return;
        out.push({ src: "news", it: x, ts: newsTs(x), unread: A.chuaDoc(x), cat: "news" });
      });
    }
    out.sort(function (a, b) { return b.ts - a.ts; });
    return out;
  }

  function goLabel(it) {
    if (it.channel === "store:updates") return t("noti.go_store");
    if (/^locked:/.test(String(it.channel || ""))) return t("noti.go_lock");
    if (/^(?:chatbot-chat|me-inbox):/.test(String(it.channel || ""))) return t("noti.go_reply");
    if (it.source === "mytask" || it.source === "habit") return t("noti.go_task");
    return t(it.session_id ? "noti.go_chat" : "noti.go_core");
  }

  function rowHtml(r, S) {
    var it = r.it, news = r.src === "news";
    var kind = news ? t(NEWS_KIND[it.kind] || "noti.kind_update") : t(CAT_SHORT[r.cat]);
    var title = news ? (it.title || t("noti.card_untitled")) : (A.plainLinks(it.title) || t("noti.msg_title"));
    var sub = news ? (it.summary || "") : A.dongPhu(it);
    var time = news ? (it.published_at || "") : A.thoiGian(it.ts);
    var key = r.src + ":" + it.id;
    var why = !news && it.filtered ? (it.why === "repeat" ? "noti.why_repeat" : it.why === "muted" ? "noti.why_muted" : "noti.why_mode") : "";
    var pop = S.pop === key ? popHtml(r) : "";
    return '<article class="noti-row c-' + r.cat + (r.unread ? " unread" : "") + (news ? " news" : "") + '" tabindex="0" role="button" data-row="' +
      esc(key) + '"><div class="noti-row-top">' + (news ? icon("sparkles") : '<span class="noti-kd"></span>') +
      '<span class="noti-kn">' + esc(kind) + "</span>" + (time ? '<span class="noti-time">· ' + esc(time) + "</span>" : "") +
      '<span class="noti-sp"></span>' + (r.unread ? '<span class="noti-udot" aria-label="' + esc(t("noti.unread_dot")) + '"></span>' : "") +
      '<button type="button" class="noti-more" data-noti-more aria-haspopup="menu" aria-expanded="' + (S.pop === key) + '" aria-label="' +
      esc(t("noti.more")) + '" title="' + esc(t("noti.more")) + '">' + (icon("ellipsis") || "&middot;&middot;&middot;") + "</button></div>" +
      '<div class="noti-row-t">' + esc(title) + "</div>" + (sub ? '<div class="noti-row-s">' + esc(sub) + "</div>" : "") +
      (why ? '<span class="noti-why">' + esc(t(why)) + "</span>" : "") +
      (!news && r.cat === "need" && r.unread && !A.member() ? '<div class="noti-row-act"><button type="button" class="noti-go" data-noti-go>' +
        esc(goLabel(it)) + "</button></div>" : "") +
      (!news && S.note[it.id] ? '<p class="noti-react-note">' + esc(S.note[it.id]) + "</p>" : "") + pop + "</article>";
  }

  function popHtml(r) {
    var it = r.it, b = function (act, ic, label, on) {
      return '<button type="button" role="menuitem" data-pa="' + act + '"' + (on ? ' class="on"' : "") + ">" + icon(ic) + esc(label) + "</button>";
    };
    if (r.src === "news") {
      return '<div class="noti-pop" role="menu">' + (r.unread ? b("read", "check", t("noti.mk_read")) : "") +
        b("hide", "eye-off", t("noti.mk_hide")) + "</div>";
    }
    // A member's notice (2026-12-17): only "mark read"; Javis Core's feedback and delete are the owner's routes.
    if (A.member()) return '<div class="noti-pop" role="menu">' + b("read", "check", t("noti.mk_read")) + "</div>";
    var re = it.reaction || {};
    return '<div class="noti-pop" role="menu">' + (r.unread ? b("read", "check", t("noti.mk_read")) : "") +
      b("needed", "bell", t("noti.mk_useful"), re.axis === "needed") + b("not_needed", "bell-off", t("noti.mk_mute"), re.axis === "not_needed") +
      '<button type="button" role="menuitem" class="red" data-pa="delete">' + icon("trash-2") + esc(t("noti.dismiss")) + "</button></div>";
  }

  function head(key) {
    return '<div class="noti-sub-head"><button type="button" class="noti-text-btn" data-noti-back>' + icon("chevron-left") +
      esc(t("noti.back")) + "</button><b>" + esc(t(key)) + "</b></div>";
  }

  function listHtml(S) {
    var filtered = S.view === "filtered";
    var all = rows(S, filtered);
    // Javis Core files the notices it quiets as already read, so its view lists them all, read or not.
    var show = all.filter(function (r) { return filtered || r.unread || S.xemDaDoc; });
    var nRead = filtered ? 0 : all.filter(function (r) { return !r.unread; }).length;
    var h = (filtered ? head("noti.filtered_title") : "") +
      (S.flash ? '<p class="noti-flash" role="status">' + esc(S.flash) + "</p>" : "");
    if (!show.length) {
      h += '<div class="noti-empty"><span class="noti-empty-ic">' + icon("check") + "</span><b>" +
        esc(t(filtered ? "noti.filtered_empty" : "noti.empty_title")) + "</b>" +
        (filtered ? "" : "<span>" + esc(t(S.f === "all" ? "noti.empty_all" : "noti.empty_cat")) + "</span>") + "</div>";
    } else {
      var day = "", limit = S.limit || PAGE_SIZE;
      show.slice(0, limit).forEach(function (r) {
        var d = dayOf(r.ts);
        if (d !== day) { h += '<div class="noti-day">' + esc(t(d)) + "</div>"; day = d; }
        h += rowHtml(r, S);
      });
      if (show.length > limit) {
        h += '<button class="noti-load-more" id="notificationLoadMore" type="button">' +
          esc(t("noti.load_more", { count: Math.min(PAGE_SIZE, show.length - limit) })) + "</button>";
      }
    }
    if (S.xemDaDoc || nRead) {
      h += '<button class="noti-text-btn noti-read-toggle" type="button" data-noti-xemdadoc>' +
        esc(S.xemDaDoc ? t("noti.hide_read") : t("noti.show_read", { count: nRead })) + "</button>";
    }
    return h;
  }

  function menuHtml(S) {
    var nQuiet = S.thu.filter(function (x) { return x.filtered; }).length;
    var opt = function (attr, cls, ic, label, sub, n, on) {
      return '<button type="button" role="menuitemradio" aria-checked="' + !!on + '" class="noti-opt ' + cls + (on ? " on" : "") + '" ' + attr + ">" +
        '<span class="noti-opt-ic">' + icon(ic) + '</span><span class="noti-opt-t">' + esc(label) + "<small>" + esc(sub) + "</small></span>" +
        (n ? '<span class="noti-opt-n">' + n + "</span>" : "") + "</button>";
    };
    var IC = { all: "list", need: "circle-alert", done: "circle-check", remind: "alarm-clock", news: "sparkles" };
    return CATS.map(function (c) {
      return opt('data-f="' + c + '"', "c-" + c, IC[c], t(CAT_KEY[c]), t(CAT_SUB[c]), A.unreadOf(c), S.f === c && S.view === "list");
    }).join("") + '<div class="noti-opt-sep"></div>' +
      opt("data-noti-filtered", "c-quiet", "bell-off", t("noti.m_filtered"), t("noti.m_filtered_d"), nQuiet, S.view === "filtered") +
      opt("data-noti-settings", "c-quiet", "settings", t("noti.m_settings"), t("noti.m_settings_d"), 0, S.view === "filter") +
      opt("data-noti-updates", "c-quiet", "scroll-text", t("noti.m_updates"), t("noti.m_updates_d"), 0, false);
  }

  // ---- Javis Core's settings (the old Filter tab): each group's mode, rules, recent changes with undo ----
  async function loadPolicy() {
    var st = fetch("/push/stats", { cache: "no-store" }).then(function (r) { return r.json(); }).catch(function () { return null; });
    var prefs = fetch("/settings").then(function (r) { return r.json(); }).catch(function () { return null; });
    try { A.state.policy = await (await fetch("/notify/policy", { cache: "no-store" })).json(); } catch (e) { A.state.policy = { ok: false }; }
    A.state.pushStats = await st;
    var p = await prefs;
    A.state.pushPrefs = (p && p.push) || {};
    A.render();
  }
  // Push options moved here from the bell's footer (owner, 2026-11-30: one switch there, the rest out of the way):
  // ring for every answer, and send a test to every device. "Hide the text" was dropped the same day (owner: "không
  // cần"); it only shows for someone who had turned it on, so they can still turn it off.
  function pushPrefsHtml() {
    if (!window.JavisPush || !window.JavisPush.batDuoc()) return "";
    var pp = A.state.pushPrefs || {};
    var box = function (attr, label, on) {
      return '<label class="noti-fg"><span class="noti-fg-n">' + esc(label) + '</span><input type="checkbox" ' + attr + (on ? " checked" : "") + "></label>";
    };
    return "<h5>" + esc(t("noti.push")) + "</h5>" +
      (pp.preview === "hidden" ? box("data-push-hide", t("noti.push_hide"), true) : "") +
      box("data-push-every", t("noti.push_every"), pp.turn_done === "all") +
      '<div class="noti-fg"><span class="noti-fg-n noti-push-test-note" data-push-test-note>' + esc(t("noti.push_test_hint")) +
      '</span><button type="button" class="noti-text-btn primary" data-push-test>' + esc(t("noti.push_test")) + "</button></div>";
  }
  async function pushTest(btn) {
    var note = btn.parentNode && btn.parentNode.querySelector("[data-push-test-note]");
    btn.disabled = true;
    var r = await window.JavisPush.thu();
    btn.disabled = false;
    if (note) {
      note.textContent = r.ok ? t("noti.push_test_ok", { count: r.so || 1 }) : (r.error || t("noti.push_test_err"));
      note.classList.toggle("loi", !r.ok);
    }
  }
  function pushStatsHtml() {
    var ps = A.state.pushStats;
    if (!ps || !ps.ok) return "";
    var line = esc(t("noti.push_week", { sent: ps.sent, rate: Math.round((ps.open_rate || 0) * 100) }));
    var today = ps.budget ? esc(t("noti.push_today", { n: ps.today, max: ps.budget })) : "";
    var least = (ps.least_opened || []).map(function (k) {
      return "<li><span>" + esc(k.label) + " <small>" + esc(t("noti.push_opened", { o: k.opened, n: k.sent })) + "</small></span></li>";
    }).join("");
    var opts = BUDGETS.map(function (b) {
      return '<option value="' + b + '"' + (ps.budget === b ? " selected" : "") + ">" +
        esc(b ? t("noti.push_budget_n", { n: b }) : t("noti.push_budget_none")) + "</option>";
    }).join("");
    return '<p class="noti-push-stat">' + line + (today ? "<br>" + today : "") + "</p>" +
      '<label class="noti-fg"><span class="noti-fg-n">' + esc(t("noti.push_budget")) + "</span>" +
      '<select data-push-budget="1">' + opts + "</select></label>" +
      '<label class="noti-fg"><span class="noti-fg-n">' + esc(t("noti.push_digest", { times: (ps.digest_times || []).join(", ") })) + "</span>" +
      '<input type="checkbox" data-push-digest="1"' + (ps.digest ? " checked" : "") + "></label>" +
      (least ? "<h5>" + esc(t("noti.push_least")) + '</h5><ul class="noti-fl">' + least + "</ul>" : "") +
      "<h5>" + esc(t("noti.groups_title")) + "</h5>";
  }
  function savePush(data) {
    var f = new FormData(); f.append("section", "push"); f.append("data", JSON.stringify(data));
    fetch("/settings", { method: "POST", body: f }).then(function () { return loadPolicy(); }).catch(function () {});
  }
  async function postPolicy(url, body) {
    try {
      var r = await (await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
      if (r && r.ok) A.state.policy = r;
    } catch (e) {}
    A.render();
  }
  function settingsHtml() {
    var p = A.state.policy, h = head("noti.filter_title");
    var info = window.JavisInfo ? window.JavisInfo.pair(esc(t("noti.filter_info")), t("noti.filter_info_l")) : "";
    if (!p) { loadPolicy(); return h + '<div class="noti-loading pg-loading">' + esc(t("noti.loading")) + "</div>"; }
    if (!p.ok) return h + '<div class="noti-empty">' + esc(t("noti.load_fail")) + "</div>";
    var byG = {};
    (p.groups || []).forEach(function (g) { byG[g.group] = g; });
    var groups = GROUPS.filter(function (g) { return byG[g]; }).map(function (g) {
      var cur = byG[g];
      return '<label class="noti-fg"><span class="noti-fg-n">' + esc(t(GROUP_KEY[g])) +
        (cur.set_by === "core" ? "<small>" + esc(t("noti.by_core")) + "</small>" : "") + "</span>" +
        '<select data-grp="' + g + '">' + MODES.map(function (m) {
          return '<option value="' + m + '"' + (cur.mode === m ? " selected" : "") + ">" + esc(t(MODE_KEY[m])) + "</option>";
        }).join("") + "</select></label>";
    }).join("");
    var rules = (p.rules || []).map(function (r) {
      return "<li><span>" + esc(r.label || r.sig) + " <small>" + esc(t(r.rule === "mute" ? "noti.rule_mute" : "noti.rule_always")) +
        "</small></span>" + '<button type="button" class="noti-text-btn" data-rule="' + esc(r.key) + '">' + esc(t("noti.rule_remove")) + "</button></li>";
    }).join("");
    var changes = (p.changes || []).slice(0, 10).map(function (c) {
      return "<li><span>" + esc(c.text || "") + "</span>" + (c.undone ? "<small>" + esc(t("noti.undone")) + "</small>"
        : '<button type="button" class="noti-text-btn" data-undo="' + esc(c.id) + '">' + esc(t("noti.undo")) + "</button>") + "</li>";
    }).join("");
    var none = '<p class="noti-fl-empty">' + esc(t("noti.none")) + "</p>";
    return h + '<div class="noti-filter">' + info + pushPrefsHtml() + pushStatsHtml() + groups +
      "<h5>" + esc(t("noti.rules_title")) + "</h5>" + (rules ? '<ul class="noti-fl">' + rules + "</ul>" : none) +
      "<h5>" + esc(t("noti.changes_title")) + "</h5>" + (changes ? '<ul class="noti-fl">' + changes + "</ul>" : none) + "</div>";
  }
  function wireSettings(list) {
    var pb = list.querySelector("select[data-push-budget]");
    if (pb) pb.addEventListener("change", function () { savePush({ daily_budget: parseInt(pb.value, 10) || 0 }); });
    var pd = list.querySelector("input[data-push-digest]");
    if (pd) pd.addEventListener("change", function () { savePush({ digest: pd.checked ? "on" : "off" }); });
    var ph = list.querySelector("input[data-push-hide]");
    if (ph) ph.addEventListener("change", function () { savePush({ preview: ph.checked ? "hidden" : "full" }); });
    var pe = list.querySelector("input[data-push-every]");
    if (pe) pe.addEventListener("change", function () { savePush({ turn_done: pe.checked ? "all" : "long" }); });
    list.querySelectorAll("select[data-grp]").forEach(function (sel) {
      sel.addEventListener("change", function () { postPolicy("/notify/policy/group", { group: sel.dataset.grp, mode: sel.value }); });
    });
  }

  // ---- drawing ----
  function draw(api) {
    A = api;
    var S = A.state, list = byId("notificationList");
    if (!list) return;
    var btn = byId("notiFilterBtn"), label = byId("notiFilterLabel"), menu = byId("notiFilterMenu");
    var cat = S.view === "list" ? S.f : "all";
    if (btn) {
      btn.className = "noti-filter-btn c-" + cat;
      btn.setAttribute("aria-expanded", S.menu ? "true" : "false");
    }
    if (label) label.textContent = S.view === "filtered" ? t("noti.m_filtered") : S.view === "filter" ? t("noti.m_settings") : t(CAT_KEY[S.f]);
    if (menu) { menu.hidden = !S.menu; menu.innerHTML = S.menu ? menuHtml(S) : ""; fitMenu(menu); }
    var ra = byId("notificationReadAll");
    if (ra) {
      var here = A.unreadOf(S.f);
      ra.hidden = S.view !== "list";
      ra.disabled = here === 0;
      ra.textContent = t(S.f === "all" ? "noti.read_all_f" : "noti.read_all_cat");
    }
    if (S.view === "filter") { list.innerHTML = settingsHtml(); wireSettings(list); }
    else list.innerHTML = listHtml(S);
    wire();
    // Redrawing replaces the pressed button: keep the keyboard where it was (the open ... menu, or its button after).
    var f = S.pop ? list.querySelector(".noti-pop button") : S.focusKey ? list.querySelector('[data-row="' + S.focusKey + '"] [data-noti-more]') : null;
    S.focusKey = "";
    if (f && f.focus) f.focus();
  }

  // The panel is only as tall as its list, and it clips what spills out: with few notices the filter menu was cut off
  // and could not scroll (owner, 30/11/2026). While the menu is open the panel takes its full height (.menu-open) and
  // the menu scrolls inside whatever room is left under its button.
  function fitMenu(menu) {
    var panel = byId("notificationPanel");
    if (panel && panel.classList) panel.classList.toggle("menu-open", !menu.hidden);
    if (!menu.style) return;
    menu.style.maxHeight = "";
    if (menu.hidden || !panel || !menu.getBoundingClientRect) return;
    var room = panel.getBoundingClientRect().bottom - menu.getBoundingClientRect().top - 10;
    if (room > 120) menu.style.maxHeight = Math.floor(room) + "px";
  }

  function find(key) {
    var i = key.indexOf(":"), src = key.slice(0, i), id = key.slice(i + 1);
    var pool = src === "news" ? A.state.items : A.state.thu;
    var it = pool.filter(function (x) { return String(x.id) === id; })[0];
    return it ? { src: src, it: it } : null;
  }

  // One set of listeners on the panel, attached once; every click is routed by what it hit.
  var wired = false;
  function wire() {
    if (wired) return;
    var panel = byId("notificationPanel");
    if (!panel) return;
    wired = true;
    panel.addEventListener("click", function (e) {
      var S = A.state, tg = e.target;
      var hit = function (sel) { return tg.closest ? tg.closest(sel) : null; };
      if (hit("#notiFilterBtn")) { S.menu = !S.menu; S.pop = null; A.render(); return; }
      var f = hit("[data-f]");
      if (f) { A.setFilter(f.dataset.f); return; }
      if (hit("[data-noti-filtered]")) { A.setView("filtered"); return; }
      if (hit("[data-noti-settings]")) { S.policy = null; A.setView("filter"); return; }
      if (hit("[data-noti-updates]")) { S.menu = false; A.openUpdates(); return; }
      if (hit("[data-push-test]")) { pushTest(hit("[data-push-test]")); return; }
      if (hit("[data-noti-back]")) { A.setView("list"); return; }
      if (hit("[data-noti-xemdadoc]")) { S.xemDaDoc = !S.xemDaDoc; A.render(); return; }
      if (hit("#notificationLoadMore")) { S.limit = (S.limit || PAGE_SIZE) + PAGE_SIZE; A.render(); return; }
      var rule = hit("[data-rule]");
      if (rule) { postPolicy("/notify/policy/rule", { key: rule.dataset.rule, rule: "" }); return; }
      var undo = hit("[data-undo]");
      if (undo) { postPolicy("/notify/policy/undo", { id: undo.dataset.undo }); return; }
      var row = hit("[data-row]");
      var closing = S.menu && !hit("#notiFilterMenu");
      if (closing) { S.menu = false; A.render(); if (!row) return; }
      if (!row) { if (S.pop) { S.pop = null; A.render(); } return; }
      var key = row.dataset.row, x = find(key);
      if (!x) return;
      if (hit("[data-noti-more]")) { e.stopPropagation(); S.pop = S.pop === key ? null : key; A.render(); return; }
      var pa = hit("[data-pa]");
      if (pa) {
        S.pop = null;
        var act = pa.dataset.pa;
        if (act === "read") { if (x.src === "news") A.markRead(x.it.id); else A.readInboxItem(x.it); }
        else if (act === "hide") A.anTin(x.it.id);
        else if (act === "delete") A.xoaThu(x.it);
        else A.guiPhanHoi(x.it, act);
        return;
      }
      if (hit(".noti-pop")) return;
      S.pop = null;
      if (x.src === "news") A.openItem(x.it); else A.moThu(x.it);
    });
    panel.addEventListener("keydown", function (e) {
      var S = A.state;
      if (e.key === "Escape" && (S.menu || S.pop)) {
        e.stopPropagation();
        S.focusKey = S.pop || "";
        S.menu = false; S.pop = null; A.render();
        if (!S.focusKey && byId("notiFilterBtn")) byId("notiFilterBtn").focus();
        return;
      }
      var row = e.target.closest && e.target.closest("[data-row]");
      if (!row || e.target !== row || (e.key !== "Enter" && e.key !== " ")) return;
      e.preventDefault();
      var x = find(row.dataset.row);
      if (x) { if (x.src === "news") A.openItem(x.it); else A.moThu(x.it); }
    }, true);
  }

  window.JavisBellPanel = { draw: draw, _newsTs: newsTs, _dayOf: dayOf };
})();
