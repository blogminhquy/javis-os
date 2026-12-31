/* member-inbox.js - the customer inbox of an account that is not the owner (C6, Javis Business v4, 2026-12-20).

   The owner's Chatbot page (conversations.js) holds the whole inbox, its bots and their channels, on ~50 owner routes.
   An account the owner gave a customer inbox gets one tab of it, "Bot inbox": the chats of the channel accounts its
   permission provider allows, read only ("view") or with a reply box ("reply"), per channel account. Nothing else of
   the owner's page (taking a chat over, tags, notes, blocking, the A.I. draft, files) is there.

   It draws with the inbox's own classes (.ht-page, .ht-item, .ht-msg, .ib-cin from console.css, inbox-v5.css and
   inbox-compact.css), so it looks like the owner's inbox, and talks to the three member routes only:
   GET /me/customer-inbox, GET /me/customer-inbox/{id}/messages, POST /me/customer-inbox/{id}/reply.
   The live feed is the owner's, so the open page asks again every POLL_MS while it is on screen.

   Loaded with the lazy group "memberinbox"; console.js hands a member's "conversations" page here. The pure helpers
   are tested in node (tests/js/test_member_inbox.js). No em dash here. */
(function (root) {
  "use strict";

  var PAGE = 40;
  var MSG_PAGE = 40;
  var POLL_MS = 15000;

  // Pure helpers --------------------------------------------------------------------------------------------------

  function canReply(level) { return level === "reply"; }
  // The CSS side of a message, as conversations.js names it (a contract with every inbox stylesheet).
  function sideOf(senderType) {
    return senderType === "customer" ? "khach" : senderType === "ai" ? "bot" : senderType === "human" ? "nguoi" : "hethong";
  }
  function listUrl(q, offset, limit) {
    var p = ["limit=" + (limit || PAGE)];
    if (offset) p.push("offset=" + offset);
    if (q) p.push("q=" + encodeURIComponent(q));
    return "/me/customer-inbox?" + p.join("&");
  }
  function messagesUrl(id, before, limit) {
    return "/me/customer-inbox/" + encodeURIComponent(id) + "/messages?limit=" + (limit || MSG_PAGE) +
      (before ? "&before=" + before : "");
  }
  // Who wrote a message, as the page labels it: this account ("You"), another staff account (its stored name), the
  // owner (a person of the business with no account mark), the bot (its name), a customer (only in a group).
  // `tr` is the translator (t).
  function senderLabel(m, me, group, tr) {
    if (m.by_user) return m.by_user === me ? tr("mi.you") : String(m.sender_name || m.by_user);
    if (m.sender_type === "human") return tr("mi.owner");
    if (m.sender_type === "customer") return group ? String(m.sender_name || "") : "";
    return String(m.sender_name || "");
  }
  // A quiet refresh reads at most the first 100 rows again: the rows loaded further down (by "See more") stay.
  function mergeQuiet(items, fresh) {
    items = items || []; fresh = fresh || [];
    if (items.length <= fresh.length) return fresh;
    var seen = {};
    fresh.forEach(function (c) { seen[c.id] = true; });
    return fresh.concat(items.slice(fresh.length).filter(function (c) { return !seen[c.id]; }));
  }
  // The conversation id of a holder's bell link ("me-inbox:<id>", channel_holder.LINK_PREFIX), 0 for anything else.
  function linkConv(channel) {
    var m = /^me-inbox:([1-9][0-9]{0,11})$/.exec(String(channel == null ? "" : channel));
    return m ? parseInt(m[1], 10) : 0;
  }
  // Does the answer of GET /me/customer-inbox give this account any inbox at all.
  function hasInbox(answer) { return !!(answer && answer.ok && answer.accounts && answer.accounts.length); }

  var api = { canReply: canReply, sideOf: sideOf, listUrl: listUrl, messagesUrl: messagesUrl, hasInbox: hasInbox,
    senderLabel: senderLabel, mergeQuiet: mergeQuiet, linkConv: linkConv, POLL_MS: POLL_MS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  // Page ----------------------------------------------------------------------------------------------------------

  function t(k, o) { return root.t ? root.t(k, o) : k; }
  function ic(name) { try { return root.ic ? root.ic(name) : ""; } catch (e) { return ""; } }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function when(ts) {
    if (!ts) return "";
    var d = new Date(Number(ts) * 1000), now = new Date();
    try {
      return d.toDateString() === now.toDateString()
        ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
        : d.toLocaleDateString([], { day: "2-digit", month: "2-digit" });
    } catch (e) { return ""; }
  }
  // The (i) button and its closed explanation (info-tip.js), next to a label that already names the subject.
  function infoBtn() { var J = root.JavisInfo; return J && J.btn ? J.btn(t("info.more")) : ""; }
  function infoBody(html) { var J = root.JavisInfo; return J && J.body ? J.body(html) : ""; }
  async function getJson(url, init) {
    var r = await fetch(url, Object.assign({ credentials: "same-origin" }, init || {}));
    var d = null;
    try { d = await r.json(); } catch (e) { d = null; }
    return { ok: r.ok && !!d && d.ok !== false, status: r.status, data: d || {} };
  }

  var S = null;   // the state of the page on screen

  function fresh(host) {
    return { host: host, items: [], accounts: [], q: "", more: false, next: 0, open: 0, conv: null, msgs: [],
      olderMore: false, err: "", sendErr: "", sending: false, timer: 0, gen: 0 };
  }

  // An account that runs a brain (member-brain.js) sets its chatbots up on its Settings page: a way there from here.
  function setupTab() {
    var L = root.JavisRailLayout;
    return L && L.memberPage("settings") ? '<button type="button" class="ht-tab mi-setup" title="' + esc(t("mbr.setup")) + '">' +
      ic("headset") + ' <span class="ht-tab-t">' + esc(t("mbr.setup")) + '</span></button>' : "";
  }

  function render(host) {
    stop();
    S = fresh(host);
    host.innerHTML =
      '<div class="cview-section ht-page mi-page">' +
        '<div class="ht-top">' +
          '<div class="ht-title">' + ic("messages-square") + ' <span>' + esc(t("page.conversations.label")) + '</span></div>' +
          '<div class="ht-tabs"><button type="button" class="ht-tab on" aria-current="page" title="' + esc(t("mi.tab")) + '">' +
            ic("messages-square") + ' <span class="ht-tab-t">' + esc(t("mi.tab")) + '</span></button>' + setupTab() + '</div>' +
        '</div>' +
        '<div class="ht-tab-body">' +
          '<div class="ht-wrap ib-v5">' +
            '<div class="ht-body">' +
              '<div class="ht-listcol">' +
                '<div class="ib-lhead"><div class="ib-srow"><span class="ib-swrap">' + ic("search") +
                  '<input class="ht-search" type="search" placeholder="' + esc(t("mi.search_ph")) + '" aria-label="' +
                  esc(t("mi.search_ph")) + '"></span></div></div>' +
                '<div class="ht-list"><div class="ht-empty">' + esc(t("common.loading")) + '</div></div>' +
              '</div>' +
              '<div class="ht-thread"><div class="ht-empty ht-thread-empty">' + ic("messages-square") +
                '<div>' + esc(t("ht.chon_mot")) + '</div></div></div>' +
            '</div>' +
          '</div>' +
        '</div>' +
      '</div>';
    var setup = host.querySelector(".mi-setup");
    if (setup) setup.onclick = function () { try { root.JavisNav.go("settings"); } catch (e) {} };
    var s = host.querySelector(".ht-search"), typing = 0;
    s.oninput = function () {
      clearTimeout(typing);
      typing = setTimeout(function () { S.q = s.value.trim(); loadList(false); }, 300);
    };
    loadList(false);
    S.timer = setInterval(tick, POLL_MS);
    if (wantOpen) { var w = wantOpen; wantOpen = 0; openConv(w); }
  }

  // A bell notice opens one chat (notifications.js): on the page now, at once; else once the page is drawn.
  var wantOpen = 0;
  function openId(id) {
    id = Number(id) || 0;
    if (id <= 0) return;
    if (alive()) { openConv(id); return; }
    wantOpen = id;
  }

  function alive() { return !!(S && S.host && document.body.contains(S.host)); }
  function stop() { if (S && S.timer) clearInterval(S.timer); }
  function tick() {
    if (!alive()) { stop(); return; }
    if (document.hidden) return;
    loadList(true);
    if (S.open) loadMessages(true);
  }

  async function loadList(quiet) {
    var gen = ++S.gen, want = quiet ? Math.max(PAGE, Math.min(S.items.length, 100)) : PAGE;
    var r = await getJson(listUrl(S.q, 0, want)).catch(function () { return { ok: false, data: {} }; });
    if (!alive() || gen !== S.gen) return;
    if (!r.ok) { if (!quiet) { S.err = r.data.error || t("mi.err_load"); drawList(); } return; }
    S.err = "";
    var fresh = r.data.items || [];
    S.accounts = r.data.accounts || [];
    if (quiet && S.items.length > fresh.length && r.data.has_more) {
      S.items = mergeQuiet(S.items, fresh);       // keeps "See more" where it was
    } else {
      S.items = fresh;
      S.more = !!r.data.has_more;
      S.next = r.data.next_offset || 0;
    }
    drawList();
  }

  async function loadMore() {
    if (!S.more || S.loadingMore) return;
    S.loadingMore = true;
    var r = await getJson(listUrl(S.q, S.next, PAGE)).catch(function () { return { ok: false, data: {} }; });
    S.loadingMore = false;
    if (!alive() || !r.ok) return;
    var seen = {};
    S.items.forEach(function (c) { seen[c.id] = true; });
    (r.data.items || []).forEach(function (c) { if (!seen[c.id]) S.items.push(c); });
    S.more = !!r.data.has_more;
    S.next = r.data.next_offset || 0;
    drawList();
  }

  function avatar(c) {
    var grp = c.chat_type === "group";
    var ch = String(c.name || "?").trim().charAt(0).toUpperCase() || "?";
    return '<span class="ht-item-ava' + (grp ? " g" : "") + '" aria-hidden="true">' + (grp ? ic("users") : esc(ch)) + '</span>';
  }

  function drawList() {
    var box = S.host.querySelector(".ht-list");
    if (!box) return;
    if (S.err) { box.innerHTML = '<div class="ht-empty">' + ic("triangle-alert") + '<b>' + esc(S.err) + '</b></div>'; return; }
    if (!S.items.length) {
      box.innerHTML = '<div class="ht-empty">' + ic("messages-square") + '<b>' + esc(t(S.q ? "ht.khong_khop" : "mi.empty")) + '</b></div>';
      return;
    }
    var many = S.accounts.length > 1;
    box.innerHTML = S.items.map(function (c) {
      var pre = c.last_sender_type === "ai" ? t("ib.pre_ai") + " " : "";
      return '<button type="button" class="ht-item' + (c.id === S.open ? " on" : "") + (c.unread_count ? " unread" : "") +
          '" data-id="' + esc(c.id) + '" title="' + esc(many ? c.account_name : "") + '">' + avatar(c) +
        '<span class="ht-item-text">' +
          '<span class="ht-item-top"><strong>' + esc(c.name) + '</strong>' +
            (canReply(c.level) ? "" : '<span class="mi-lock" title="' + esc(t("mi.view_only")) + '" aria-label="' +
              esc(t("mi.view_only")) + '">' + ic("lock") + '</span>') +
            '<small class="ht-item-time">' + esc(when(c.last_message_at)) + '</small></span>' +
          '<span class="ht-item-sub"><small><span class="ib-pre">' + esc(pre) + '</span>' + esc(window.JavisZaloStyle ? window.JavisZaloStyle.plain(c.last_message) : c.last_message) + '</small>' +
            (c.unread_count ? '<span class="ht-badge">' + esc(c.unread_count) + '</span>' : "") + '</span>' +
          (many ? '<span class="ht-item-sub mi-acc"><small>' + esc(c.account_name) + '</small></span>' : "") +
        '</span></button>';
    }).join("") + (S.more ? '<div class="ht-more"><button type="button" class="s-btn-ghost ht-more-b">' + esc(t("ht.xem_them")) +
      '</button></div>' : "");
    box.querySelectorAll(".ht-item").forEach(function (b) {
      b.onclick = function () { openConv(Number(b.dataset.id)); };
    });
    var more = box.querySelector(".ht-more-b");
    if (more) more.onclick = loadMore;
  }

  function openConv(id) {
    S.open = id; S.conv = S.items.filter(function (c) { return c.id === id; })[0] || { id: id, name: "" };
    S.msgs = []; S.sendErr = "";
    var wrap = S.host.querySelector(".ht-wrap");
    if (wrap) wrap.classList.add("thread-on");
    drawList();
    drawThread(true);
    loadMessages(false);
  }

  function closeConv() {
    S.open = 0; S.conv = null; S.msgs = [];
    var wrap = S.host.querySelector(".ht-wrap");
    if (wrap) wrap.classList.remove("thread-on");
    var th = S.host.querySelector(".ht-thread");
    if (th) th.innerHTML = '<div class="ht-empty ht-thread-empty">' + ic("messages-square") + '<div>' + esc(t("ht.chon_mot")) + '</div></div>';
    drawList();
  }

  function sameKey(m) { return [m.id, m.text]; }

  async function loadMessages(quiet, before) {
    var id = S.open;
    var r = await getJson(messagesUrl(id, before || 0)).catch(function () { return { ok: false, data: {} }; });
    if (!alive() || S.open !== id) return;
    if (!r.ok) {
      if (r.status === 404 || r.status === 403) { closeConv(); loadList(true); return; }   // taken back meanwhile
      if (!quiet) { S.sendErr = r.data.error || t("mi.err_load"); drawThread(false); }
      return;
    }
    S.conv = r.data.conversation || S.conv;
    if (before) {
      S.msgs = (r.data.messages || []).concat(S.msgs);
      S.olderMore = !!r.data.has_more;
      drawThread(false, true);
      return;
    }
    var msgs = r.data.messages || [];
    var last = S.msgs.length ? S.msgs[S.msgs.length - 1].id : null;
    // A recalled message keeps its id and loses its words, so the words count too, not only the newest id.
    var shown = JSON.stringify(S.msgs.slice(-msgs.length).map(sameKey));
    var changed = !quiet || !msgs.length || msgs[msgs.length - 1].id !== last || JSON.stringify(msgs.map(sameKey)) !== shown;
    if (!quiet) S.olderMore = !!r.data.has_more;
    if (changed) {
      // A quiet refresh keeps the older pages already read when the newest message is still there.
      S.msgs = quiet && S.msgs.length > msgs.length ? S.msgs.slice(0, S.msgs.length - msgs.length).concat(msgs) : msgs;
      drawThread(false);
    }
  }

  function messageHtml(m) {
    var side = sideOf(m.sender_type);
    var me = root.JavisAccount && root.JavisAccount.user ? root.JavisAccount.user() : "";
    var who = senderLabel(m, me, !!(S.conv && S.conv.chat_type === "group"), t);
    var body = m.message_type && m.message_type !== "text" && !m.text ? '<span class="ht-loai">' + ic("paperclip") + ' ' +
      esc(m.message_type) + '</span>' : esc(m.sender_type === "ai" && root.JavisZaloStyle ? root.JavisZaloStyle.plain(m.text) : m.text);
    return '<div class="ht-msg ' + side + '"><div class="ht-bubble">' + body + '</div>' +
      '<div class="ht-msg-h">' + (who ? esc(who) + ' · ' : '') + esc(when(m.created_at)) + '</div></div>';
  }

  function composeHtml(c) {
    if (!canReply(c.level)) {
      return '<div class="ht-foot mi-viewonly">' + ic("lock") + ' <span>' + esc(t("mi.view_only")) + '</span>' +
        infoBtn() + infoBody(esc(t("mi.view_only_info"))) + '</div>';
    }
    return '<div class="ht-compose"><div class="ib-cbox">' +
      (S.sendErr ? '<div class="mi-err" role="alert">' + ic("triangle-alert") + ' ' + esc(S.sendErr) + '</div>' : "") +
      '<div class="ib-cin"><textarea rows="1" placeholder="' + esc(t("mi.send_ph")) + '" aria-label="' + esc(t("mi.send_ph")) + '"></textarea>' +
      '<button type="button" class="s-btn ht-send ib-icon-btn" title="' + esc(t("ht.gui")) + '" aria-label="' + esc(t("ht.gui")) + '"' +
        (S.sending ? " disabled" : "") + '>' + ic("send") + '</button></div></div></div>';
  }

  function drawThread(loading, keepTop) {
    var box = S.host.querySelector(".ht-thread");
    var c = S.conv;
    if (!box || !c) return;
    var old = box.querySelector(".ib-cin textarea");
    var typed = old ? old.value : "", focused = !!(old && document.activeElement === old);
    var list = box.querySelector(".ht-msgs");
    var atEnd = !list || list.scrollHeight - list.scrollTop - list.clientHeight < 80;
    var fromEnd = list ? list.scrollHeight - list.scrollTop : 0;
    box.innerHTML =
      '<div class="ht-head">' +
        '<button type="button" class="s-btn-ghost ht-back" aria-label="' + esc(t("ib.back")) + '">' + ic("arrow-left") + '</button>' +
        avatar(c) +
        '<div class="ht-head-text"><span class="ib-hname"><strong>' + esc(c.name) + '</strong></span>' +
          '<small>' + esc(c.account_name || c.channel) + (c.chat_type === "group" ? ' · ' + esc(t("ht.nhom")) : "") + '</small></div>' +
      '</div>' +
      '<div class="ht-msgs">' +
        (S.olderMore ? '<button type="button" class="ht-older">' + esc(t("ht.tin_cu")) + '</button>' : "") +
        (loading ? '<div class="ht-empty">' + esc(t("common.loading")) + '</div>' : S.msgs.map(messageHtml).join("")) +
      '</div>' +
      composeHtml(c);
    box.querySelector(".ht-back").onclick = closeConv;
    var older = box.querySelector(".ht-older");
    if (older) older.onclick = function () { if (S.msgs.length) loadMessages(false, S.msgs[0].id); };
    var m = box.querySelector(".ht-msgs");
    if (m) m.scrollTop = keepTop ? m.scrollHeight - fromEnd : atEnd ? m.scrollHeight : m.scrollHeight - fromEnd;
    var ta = box.querySelector(".ib-cin textarea");
    if (ta) {
      ta.value = typed;
      if (focused) ta.focus();
      ta.onkeydown = function (e) {
        var touch = root.matchMedia && root.matchMedia("(pointer: coarse)").matches;
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !touch) { e.preventDefault(); send(); }
      };
    }
    var b = box.querySelector(".ht-send");
    if (b) b.onclick = send;
  }

  async function send() {
    var ta = S.host.querySelector(".ht-thread .ib-cin textarea");
    var text = ta ? ta.value.trim() : "";
    if (!text || S.sending || !S.conv) return;
    var id = S.conv.id;
    S.sending = true; S.sendErr = "";
    var r = await getJson("/me/customer-inbox/" + encodeURIComponent(id) + "/reply", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text }),
    }).catch(function () { return { ok: false, data: {} }; });
    S.sending = false;
    if (!alive() || S.open !== id) return;
    if (!r.ok) { S.sendErr = r.data.error || t("mi.err_send"); drawThread(false); return; }
    if (ta) ta.value = "";
    var now = S.host.querySelector(".ht-thread .ib-cin textarea");
    if (now) now.value = "";
    await loadMessages(false);
    loadList(true);
  }

  root.JavisMemberInbox = Object.assign(api, { render: render, openId: openId });
})(typeof window !== "undefined" ? window : null);
