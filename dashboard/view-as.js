/* view-as.js - the owner reads a person's chats, read-only (T9, Javis Business v4, 2026-12-20).

   Standalone page (dashboard/view-as.html), opened as /view-as?id=<account id>; the plugin that manages people links
   to it. Two owner routes feed it: GET /accounts/{id}/sessions (the chat list, paged by `next`) and
   GET /accounts/{id}/sessions/{sid}/messages (one chat, older pages by the `before` cursor it returns). Every read is logged
   on the server and the person gets a notice in their bell (view_as.py). Nothing here sends, edits or marks read.

   Layout: a top row (name, "View only", the (i)), then the chat list and the open chat side by side on a computer, one
   at a time on a phone (860px and below) with a Back button. Messages are plain text (textContent), the person's on the
   right, Javis's on the left. Pure helpers (idFromSearch, channelName) are tested in node (tests/js/test_view_as.js).
   No em dash here. */
(function (root) {
  "use strict";

  function idFromSearch(search) {
    var m = /[?&]id=([^&#]*)/.exec(String(search || ""));
    var id = m ? decodeURIComponent(m[1].replace(/\+/g, " ")).trim().toLowerCase() : "";
    return /^[a-z0-9][a-z0-9_-]{0,39}$/.test(id) ? id : "";
  }
  var CHANNELS = { web: "Web", telegram: "Telegram", zalo: "Zalo" };
  function channelName(ch) {
    var c = String(ch || "web");
    return CHANNELS[c] || c.charAt(0).toUpperCase() + c.slice(1);
  }

  // The latest request wins: every new chat opened (or Back) takes a new ticket, and a response whose ticket is no longer
  // the current one is dropped, so a slow answer for the chat tapped first never replaces the one tapped last.
  function latestGate() {
    var n = 0;
    return { next: function () { return ++n; }, current: function (ticket) { return ticket === n; } };
  }

  var api = { idFromSearch: idFromSearch, channelName: channelName, latestGate: latestGate };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  function t(key, vars) { return root.t ? root.t(key, vars) : key; }
  function svg(paths, size) {
    return '<svg width="' + (size || 20) + '" height="' + (size || 20) + '" viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      paths + "</svg>";
  }
  // Lucide icons, inline: the standalone page loads no icon set.
  var ICONS = {
    info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    lock: '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    back: '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
  };
  // info-tip.js draws its (i) and close buttons with window.ic when there is one.
  if (typeof root.ic !== "function") root.ic = function (name) { return ICONS[name] ? svg(ICONS[name], 16) : ""; };

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function locale() { return root.JavisI18n && root.JavisI18n.locale ? root.JavisI18n.locale() : "vi-VN"; }
  function when(ts) {
    if (!ts) return "";
    try {
      var d = new Date(Number(ts) * 1000), now = new Date();
      var sameDay = d.toDateString() === now.toDateString();
      return sameDay ? d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })
        : d.toLocaleDateString(locale(), { day: "numeric", month: "numeric" }) + " " +
          d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    } catch (e) { return ""; }
  }

  var host = document.getElementById("vaHost");
  if (!host) return;
  var S = { id: idFromSearch(root.location && root.location.search), account: null, sessions: [], next: null,
            listErr: "", listBusy: false, open: null, chat: null, chatErr: "", chatBusy: false };

  function get(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok || !d || d.ok === false) throw new Error((d && d.error) || t("vas.err"));
        return d;
      });
    });
  }
  function base() { return "/accounts/" + encodeURIComponent(S.id) + "/sessions"; }

  function loadList(more) {
    if (S.listBusy || !S.id) return;
    S.listBusy = true;
    S.listErr = "";
    var url = base() + "?limit=30";
    if (more && S.next) url += "&before_ts=" + encodeURIComponent(S.next.before_ts) + "&before_id=" + encodeURIComponent(S.next.before_id);
    draw();
    get(url).then(function (d) {
      S.account = d.account || S.account;
      S.sessions = more ? S.sessions.concat(d.sessions || []) : (d.sessions || []);
      S.next = d.next || null;
    }).catch(function (e) { S.listErr = e.message; })
      .then(function () { S.listBusy = false; draw(); });
  }
  var chatGate = latestGate();
  function loadChat(sid, older) {
    // Older messages of the open chat: one page at a time. A new chat always goes, and wins over anything in flight.
    if (older && (S.chatBusy || !S.chat)) return;
    var ticket = older ? null : chatGate.next();
    S.chatBusy = true;
    S.chatErr = "";
    if (!older) { S.open = sid; S.chat = null; }
    var url = base() + "/" + encodeURIComponent(sid) + "/messages?limit=40";
    var cur = older && S.chat.before;
    if (cur) url += "&before_ts=" + encodeURIComponent(cur.ts) + "&before_id=" + encodeURIComponent(cur.id);
    var chatAtStart = S.chat;
    draw();
    function stale() { return older ? S.chat !== chatAtStart || S.open !== sid : !chatGate.current(ticket); }
    get(url).then(function (d) {
      if (stale()) return;
      if (older) {
        S.chat.messages = (d.messages || []).concat(S.chat.messages);
        S.chat.has_more = d.has_more;
        S.chat.before = d.before || null;
      } else {
        S.chat = { session: d.session || {}, messages: d.messages || [], has_more: d.has_more, total: d.total || 0,
                   before: d.before || null };
      }
    }).catch(function (e) { if (!stale()) S.chatErr = e.message; })
      .then(function () {
        if (stale()) return;
        S.chatBusy = false;
        draw();
        if (!older) { var box = host.querySelector(".va-msgs"); if (box) box.scrollTop = box.scrollHeight; }
      });
  }

  function topHtml() {
    var name = (S.account && S.account.name) || S.id;
    var locked = S.account && S.account.status && S.account.status !== "active";
    var back = S.open ? '<button type="button" class="va-back" data-act="back" aria-label="' + esc(t("vas.back")) +
      '" title="' + esc(t("vas.back")) + '">' + svg(ICONS.back, 22) + "</button>" : "";
    var who = { name: name };
    var info = root.JavisInfo ? root.JavisInfo.btn(t("vas.info_label")) +
      root.JavisInfo.body("<p>" + esc(t("vas.info_read", who)) + "</p><p>" + esc(t("vas.info_told", who)) + "</p>") : "";
    return '<header class="va-top">' + back +
      '<span class="va-avatar" aria-hidden="true">' + esc((name || "?").charAt(0).toUpperCase()) + "</span>" +
      '<div class="va-who"><div class="va-name">' + esc(name) + "</div>" +
      '<div class="va-state">' + svg(ICONS.lock, 16) + "<span>" + esc(t("vas.read_only")) + "</span>" +
      (locked ? '<span class="va-dot">·</span><span>' + esc(t("vas.locked")) + "</span>" : "") + info + "</div></div>" +
      "</header>";
  }
  function listHtml() {
    if (!S.id) return '<p class="va-note">' + esc(t("vas.no_id")) + "</p>";
    var rows = S.sessions.map(function (s) {
      var meta = [when(s.updated_at), s.brain_name, channelName(s.channel), t("vas.msgs", { n: s.msg_count || 0 })]
        .filter(Boolean).join(" · ");
      return '<li><button type="button" class="va-row' + (S.open === s.id ? " on" : "") + '" data-sid="' + esc(s.id) + '">' +
        '<span class="va-row-title">' + esc(s.title || t("vas.untitled")) + "</span>" +
        '<span class="va-row-meta">' + esc(meta) + "</span></button></li>";
    }).join("");
    var tail = S.listBusy ? '<p class="va-note">' + esc(t("vas.loading")) + "</p>"
      : S.listErr ? '<p class="va-err" role="alert">' + esc(S.listErr) + '</p><button type="button" class="va-more" data-act="retry-list">' + esc(t("vas.retry")) + "</button>"
      : !S.sessions.length ? '<p class="va-note">' + esc(t("vas.empty")) + "</p>"
      : S.next ? '<button type="button" class="va-more" data-act="more">' + esc(t("vas.more")) + "</button>" : "";
    return '<ul class="va-rows">' + rows + "</ul>" + tail;
  }
  function chatHtml() {
    if (!S.open) return '<p class="va-note va-pick">' + esc(t("vas.pick")) + "</p>";
    if (!S.chat) {
      return S.chatErr ? '<p class="va-err" role="alert">' + esc(S.chatErr) + '</p><button type="button" class="va-more" data-act="retry-chat">' + esc(t("vas.retry")) + "</button>"
        : '<p class="va-note">' + esc(t("vas.loading")) + "</p>";
    }
    var s = S.chat.session, name = (S.account && S.account.name) || S.id;
    var meta = [s.brain_name, channelName(s.channel), t("vas.msgs", { n: S.chat.total })].filter(Boolean).join(" · ");
    var older = S.chat.has_more ? '<button type="button" class="va-more va-older" data-act="older">' +
      esc(S.chatBusy ? t("vas.loading") : t("vas.older")) + "</button>" : "";
    var msgs = S.chat.messages.map(function (m) {
      var mine = m.role === "user";
      return '<div class="va-msg ' + (mine ? "va-user" : "va-ai") + '"><div class="va-msg-head">' +
        esc(mine ? name : t("vas.javis")) + '<span class="va-msg-time">' + esc(when(m.ts)) + "</span></div>" +
        '<div class="va-msg-text">' + esc(m.content || "") + "</div></div>";
    }).join("");
    return '<div class="va-chat-head"><div class="va-chat-title">' + esc(s.title || t("vas.untitled")) + "</div>" +
      '<div class="va-row-meta">' + esc(meta) + "</div></div>" +
      '<div class="va-msgs">' + older + (msgs || '<p class="va-note">' + esc(t("vas.empty_chat")) + "</p>") +
      (S.chatErr ? '<p class="va-err" role="alert">' + esc(S.chatErr) + "</p>" : "") + "</div>";
  }
  function draw() {
    var keep = host.querySelector(".va-msgs");
    var fromBottom = keep ? keep.scrollHeight - keep.scrollTop : 0;
    var listBox = host.querySelector(".va-list");
    var listTop = listBox ? listBox.scrollTop : 0;
    document.title = ((S.account && S.account.name) || S.id || "Javis") + " · " + t("vas.read_only");
    host.className = "va-page" + (S.open ? " va-in-chat" : "");
    host.innerHTML = topHtml() + '<main class="va-main"><section class="va-list" aria-label="' + esc(t("vas.list_label")) + '">' +
      listHtml() + '</section><section class="va-chat" aria-live="polite">' + chatHtml() + "</section></main>";
    var box = host.querySelector(".va-msgs");
    if (box && fromBottom) box.scrollTop = box.scrollHeight - fromBottom;
    var lb = host.querySelector(".va-list");
    if (lb) lb.scrollTop = listTop;
  }

  host.addEventListener("click", function (ev) {
    var row = ev.target.closest && ev.target.closest("[data-sid]");
    if (row) { loadChat(row.getAttribute("data-sid"), false); return; }
    var b = ev.target.closest && ev.target.closest("[data-act]");
    if (!b) return;
    var act = b.getAttribute("data-act");
    if (act === "more") loadList(true);
    else if (act === "retry-list") loadList(false);
    else if (act === "older") loadChat(S.open, true);
    else if (act === "retry-chat") loadChat(S.open, false);
    else if (act === "back") { chatGate.next(); S.open = null; S.chat = null; S.chatErr = ""; S.chatBusy = false; draw(); }
  });
  root.addEventListener("javis:i18n", draw);
  draw();
  loadList(false);
})(typeof window !== "undefined" ? window : null);
