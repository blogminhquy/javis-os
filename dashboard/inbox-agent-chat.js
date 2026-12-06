/* inbox-agent-chat.js - the "Bàn với Agent" tab of the Conversations page's right panel (owner, 2026-11-30).

   The owner, looking at a customer's chat, talks to the agent the chatbot speaks as: asks how to handle the customer,
   has it write a message, teaches it a rule. Approved on an HTML mockup the same day (tabs "Thông tin | Bàn với Agent"
   where the panel title was, a quick button in the chat head, a wider panel for this tab, reply and rule cards).

   Server: server/inbox_agent_chat.py (GET/POST /conversations/<id>/agent-chat, .../reply, .../rule). conversations.js
   owns the panel and its tabs and calls `JavisInboxAgent.mount(el, conv, deps)` to draw this tab's body into `el`;
   the state of each discussion (messages, the turn running, what is typed) lives here per conversation, so the
   5-second redraw of the chat and switching tabs never lose it.

   The composer follows the shared chat box rules (docs/quy-uoc-dev.md "Khung chat"): the `.ib-cin textarea` box, so
   chat-list.js continues numbered lists; Enter as the main chat (JavisActs.enterSends); the mic through JavisDictate;
   + and the file chips of the customer reply box (.ib-plus, .ib-files), files uploaded to /upload as the main chat does
   (pasting a picture works too); while the agent answers, Send turns into Stop (the main chat's red stop button).
   Under the box, the model and effort chips of this discussion (2026-12-06) open the main chat's model list and slider. */
(function () {
  "use strict";

  var S = {};                // conversation id -> { loaded, loading, agent, reason, messages, busy, stage, start, typed, err,
                             //   edits: {reply card key -> the owner's words}, sending: the key of the card going out,
                             //   atts: [{name, kind, size, url, path, busy, err, file}] waiting above the box,
                             //   stopping: Stop pressed, stopped: the last turn ended by Stop,
                             //   later: messages sent while busy that reached no turn (it had just ended), run next }
  // A message sent while the agent answers (2026-12-06, as the main chat): `m.steer = {id, state, body, err}`, state
  // sent -> live | after (server's answer) -> read | turn, or dropped (Stop) | failed.
  var STEER_KEYS = { sent: "ib.ag_steer_sent", live: "ib.ag_steer_live", after: "ib.ag_steer_after", read: "ib.ag_steer_read",
    turn: "ib.ag_steer_turn", dropped: "ib.ag_steer_dropped", failed: "ib.ag_steer_failed" };
  var MAX_FILES = 10;                   // inbox_agent_chat.MAX_FILES
  var MAX_FILE = 25 * 1024 * 1024;      // as the customer reply box
  var STAGES = { read: "ib.aiw_read", think: "ib.aiw_think", tool: "ib.aiw_tool", write: "ib.aiw_write" };
  var QUICK = [["ib.ag_q1", "ib.ag_q1_t"], ["ib.ag_q2", "ib.ag_q2_t"], ["ib.ag_q3", "ib.ag_q3_t"], ["ib.ag_q4", "", "ib.ag_q4_fill"]];
  var D = null;              // the deps of the last mount (helpers from conversations.js)
  var tick = null;

  function t(k, p) { return window.t ? window.t(k, p) : k; }
  // The agent's face (2026-11-30): the avatar picked on its card on the Partners page, drawn by JavisAvatar (the Javis
  // shape and colours, or the uploaded picture), so the panel shows the agent the owner talks to rather than its bot's
  // icon. Until the agent is known, or without the drawer, the bot's icon or the A.I. sparkles (no robot icon in the
  // inbox, owner's rule). `size` 38 for the head, 24 beside each answer.
  function agentFace(id, size) {
    var a = st(id).agent, A = window.JavisAvatar, sm = size < 30 ? " sm" : "";
    if (a && a.slug && A && A.html) {
      try {
        return '<span class="ag-ava is-face' + sm + '" aria-hidden="true">' +
          A.html({ slug: a.slug, avatar: a.avatar || undefined }, size, "idle") + '</span>';
      } catch (e) { /* the icon below */ }
    }
    var n = a && a.bot_icon;
    return '<span class="ag-ava' + sm + '" aria-hidden="true">' +
      D.ic(n && (!window.Icons || !window.Icons.has || window.Icons.has(n)) ? n : "sparkles") + '</span>';
  }
  function st(id) { return S[id] || (S[id] = { id: id, loaded: false, loading: false, messages: [], busy: false, typed: "", edits: {}, sending: "", atts: [], later: [] }); }
  function el() { return D && D.host ? D.host() : null; }
  function pane(id) { var h = el(); return h ? h.querySelector('.ag-pane[data-conv="' + id + '"]') : null; }

  // ---------------------------------------------------------------- drawing
  function mount(box, c, deps) {
    D = deps;
    var s = st(c.id);
    box.setAttribute("data-conv", String(c.id));
    box.innerHTML =
      '<div class="ag-head"></div>' +
      // The partner picker (2026-12-04) sits OUTSIDE the head: the head is redrawn by the chat's 5-second refresh, and
      // a search the owner is typing in must not be wiped by it.
      '<div class="ag-pick" hidden></div>' +
      '<div class="ag-msgs" aria-live="polite"></div>' +
      '<div class="ag-chips" role="group" aria-label="' + D.esc(t("ib.ag_quick")) + '">' + QUICK.map(function (q, i) {
        return '<button type="button" class="ag-qc" data-q="' + i + '">' + D.esc(t(q[0])) + '</button>';
      }).join("") + '</div>' +
      '<div class="ag-compose"><div class="ib-cbox"><div class="ib-files ag-files" hidden></div><div class="ib-cin">' +
        '<textarea rows="1" placeholder="' + D.esc(t("ib.ag_ph")) + '" aria-label="' + D.esc(t("ib.ag_ph")) + '"></textarea>' +
        '<button type="button" class="s-btn-ghost ib-mic ag-mic" title="' + D.esc(t("ib.mic")) + '" aria-label="' + D.esc(t("ib.mic")) + '">' + D.ic("mic") + '</button>' +
        // + as in the customer reply box: left of the box on a computer, left of the second row on a phone (CSS order).
        '<button type="button" class="s-btn-ghost ib-plus ag-plus" title="' + D.esc(t("ht.file_add")) + '" aria-label="' + D.esc(t("ht.file_add")) + '">' + D.ic("plus") + '</button>' +
        // In the page, not created on the fly: iOS drops a detached picker while it prepares several photos.
        '<input type="file" class="ag-plus-in" hidden multiple>' +
        '<button type="button" class="s-btn ht-send ib-icon-btn ag-send"></button>' +
      '</div></div>' +
      // Model and effort of THIS discussion (2026-12-06, as the main chat's chips): the popovers are the main chat's
      // (.mb-pop list from JavisModelList, .eff-pop slider from JavisEffortSlider), opened above the row.
      '<div class="ag-modes" hidden>' +
        '<button type="button" class="ag-mode ag-mmodel" aria-haspopup="listbox" aria-expanded="false"></button>' +
        '<button type="button" class="ag-mode ag-meff" aria-haspopup="dialog" aria-expanded="false"></button>' +
        '<div class="mb-pop ag-mpop" role="listbox" aria-label="' + D.esc(t("ib.ag_mode_model")) + '" hidden></div>' +
        '<div class="eff-pop ag-epop" role="dialog" aria-label="' + D.esc(t("ib.ag_mode_eff")) + '" hidden></div>' +
      '</div></div>' +
      '<div class="ag-foot">' + D.ic("lock") + '<span>' + D.esc(t("ib.ag_foot")) + '</span></div>';
    paintHead(c);
    paintMsgs(c.id);
    paintAtts(c.id);
    paintModes(c.id);
    wire(box, c);
    // Read again on every opening, not once per visit: the agent's name and face follow a change made on the Partners
    // page meanwhile. What was drawn stays on screen until the answer comes.
    if (!s.loading) load(c);
  }

  function paintHead(c) {
    var p = pane(c.id);
    if (!p) return;
    var s = st(c.id), a = s.agent, h = p.querySelector(".ag-head");
    var n = Math.min(Number(c.message_count) || 0, 30);     // the turn carries the last 30 messages (CONTEXT_MESSAGES)
    var J = window.JavisInfo;
    var html =
      agentFace(c.id, 38) +
      '<span class="ag-tt"><b>' + D.esc(a ? a.name : (s.loaded ? t("ib.ag_tab") : t("common.loading"))) + '</b>' +
        (a ? '<small' + (a.picked ? ' class="ag-sub-picked"' : "") + '>' +
          D.esc(a.picked ? t("ib.ag_sub_picked", { own: a.bot_partner_name || a.bot_partner || "" })
                                        : t("ib.ag_sub", { bot: a.bot_name || c.bot_name || "" })) + '</small>' : "") + '</span>' +
      (J ? J.btn(t("info.more")) : "") +
      // Change the partner caring for THIS chat (2026-12-04): the bot keeps its own partner for every other customer.
      (a ? '<button type="button" class="s-btn-ghost ag-swap" aria-expanded="' + (s.pickOpen ? "true" : "false") +
        '" aria-label="' + D.esc(t("ib.ag_swap_aria")) + '" title="' + D.esc(t("ib.ag_swap_aria")) + '">' +
        D.ic("arrow-right-left") + '<span>' + D.esc(t("ib.ag_swap")) + '</span></button>' : "") +
      (a && s.sid ? '<button type="button" class="s-btn-ghost ag-ws" title="' + D.esc(t("ib.ag_open_ws")) + '" aria-label="' + D.esc(t("ib.ag_open_ws")) + '">' +
        D.ic("external-link") + '</button>' : "") +
      (J ? J.body(D.esc(t("ib.ag_info"))) : "") +
      (a ? '<div class="ag-ctx">' + D.ic("circle-check") + '<span>' + D.esc(t("ib.ag_ctx", { n: n })) + '</span></div>' : "");
    // The chat's 5-second redraw calls this each time: an unchanged head stays as it is, so the agent's face keeps
    // its blink and an open (i) stays open.
    if (h._drawn !== html) { h._drawn = html; h.innerHTML = html; }
    var ws = h.querySelector(".ag-ws");
    if (ws) ws.onclick = function () { openPartners(a.slug, s.sid); };
    var sw = h.querySelector(".ag-swap");
    if (sw) sw.onclick = function () { if (s.pickOpen) closePick(c); else openPick(c); };
  }

  // ---------------------------------------------------------------- the partner caring for this chat (2026-12-04)
  // The search-and-tap list of the bot form's partner section (chatbots.js `drawAgResults`): face, name, role; nothing
  // is changed until a row is tapped. When the chat has its own partner, the first row hands it back to the bot's.
  function partnerItems(s) {
    return (s.partners || []).map(function (x) {
      return { value: x.slug, name: x.name || x.slug, desc: x.role || "", avatar: x.avatar };
    });
  }
  function faceOf(x, size) {
    var A = window.JavisAvatar;
    if (A && A.html) {
      try { return '<span class="ag-pick-face" aria-hidden="true">' + A.html({ slug: x.value, avatar: x.avatar || undefined }, size, "idle") + '</span>'; }
      catch (e) { /* the initial below */ }
    }
    return '<span class="cb-nl-av" aria-hidden="true">' + D.esc(String(x.name || "?").charAt(0).toUpperCase()) + '</span>';
  }
  function paintPick(c) {
    var p = pane(c.id);
    if (!p) return;
    var s = st(c.id), a = s.agent || {}, box = p.querySelector(".ag-pick");
    if (!box) return;
    if (!s.pickOpen) { box.hidden = true; box.innerHTML = ""; return; }
    box.hidden = false;
    if (!box.querySelector(".ag-pick-q")) {
      box.innerHTML =
        '<div class="cb-nl-find">' +
          '<div class="cb-nl-bar">' + D.ic("search") +
            '<input type="text" class="cb-nl-q ag-pick-q" autocomplete="off" placeholder="' + D.esc(t("cb2.ag_find_ph")) +
              '" aria-label="' + D.esc(t("cb2.ag_find_ph")) + '">' +
            '<button type="button" class="cb-nl-close ag-pick-x" aria-label="' + D.esc(t("common.close")) + '">' + D.ic("x") + '</button>' +
          '</div>' +
          '<div class="ag-pick-note">' + D.esc(t("ib.ag_pick_note", { own: a.bot_partner_name || a.bot_partner || "" })) + '</div>' +
          '<div class="cb-nl-res ag-pick-res" role="list"></div>' +
        '</div>';
      var q = box.querySelector(".ag-pick-q");
      q.value = s.pickQ || "";
      q.oninput = function () { s.pickQ = q.value; paintPickRows(c); };
      q.onkeydown = function (e) {
        if (e.key === "Escape") { e.preventDefault(); closePick(c); }
        else if (e.key === "Enter") {
          e.preventDefault();
          var first = box.querySelector(".ag-pick-hit");
          if (first) first.click();
        }
      };
      box.querySelector(".ag-pick-x").onclick = function () { closePick(c); };
      setTimeout(function () { try { q.focus(); } catch (e) { /* ignore */ } }, 0);
    }
    paintPickRows(c);
  }
  function paintPickRows(c) {
    var p = pane(c.id), s = st(c.id), a = s.agent || {};
    var res = p && p.querySelector(".ag-pick-res");
    if (!res) return;
    if (s.partnersErr) { res.innerHTML = '<div class="cb-nl-empty">' + D.esc(s.partnersErr) + '</div>'; return; }
    if (!s.partners) { res.innerHTML = '<div class="cb-nl-empty">' + D.esc(t("common.loading")) + '</div>'; return; }
    var AP = window.JavisAgentPicker, q = s.pickQ || "";
    var items = partnerItems(s).filter(function (x) { return x.value !== a.slug; });
    var found = AP && AP.filterItems ? AP.filterItems(items, q) : items;
    var rows = [];
    if (a.picked && a.bot_partner && !q.trim()) {
      rows.push('<div role="listitem"><button type="button" class="cb-nl-hit ag-pick-hit ag-pick-back" data-slug="">' +
        '<span class="cb-nl-plus" aria-hidden="true">' + D.ic("undo-2") + '</span>' +
        '<span class="cb-nl-who"><span class="cb-nl-name">' + D.esc(t("ib.ag_pick_back")) + '</span>' +
        '<small>' + D.esc(a.bot_partner_name || a.bot_partner) + '</small></span></button></div>');
      found = found.filter(function (x) { return x.value !== a.bot_partner; });
    }
    found.forEach(function (x) {
      rows.push('<div role="listitem"><button type="button" class="cb-nl-hit ag-pick-hit" data-slug="' + D.esc(x.value) + '">' +
        faceOf(x, 36) +
        '<span class="cb-nl-who"><span class="cb-nl-name">' + D.esc(x.name) + '</span>' +
        (x.desc ? '<small>' + D.esc(x.desc) + '</small>' : "") + '</span></button></div>');
    });
    if (!rows.length) {
      res.innerHTML = '<div class="cb-nl-empty">' + D.esc(q.trim() ? t("cb2.ag_none_q", { q: q.trim() }) : t("ib.ag_pick_none")) + '</div>';
      return;
    }
    res.innerHTML = rows.join("");
    res.querySelectorAll(".ag-pick-hit").forEach(function (b) {
      b.onclick = function () { pickPartner(c, b.getAttribute("data-slug") || ""); };
    });
  }
  async function openPick(c) {
    var s = st(c.id), a = s.agent;
    if (!a) return;
    s.pickOpen = true; s.pickQ = "";
    paintHead(c);
    paintPick(c);
    if (s.partners && s.partnersBrain === a.brain) return;
    s.partners = null; s.partnersErr = "";
    try {
      var d = await D.api("/agents?brain=" + encodeURIComponent(a.brain || "brain") + "&prompt=0");
      s.partners = d.agents || []; s.partnersBrain = a.brain;
    } catch (e) { s.partnersErr = e.message || String(e); }
    if (s.pickOpen) paintPickRows(c);
  }
  function closePick(c) {
    var s = st(c.id);
    s.pickOpen = false; s.pickQ = "";
    paintPick(c);
    paintHead(c);
  }
  async function pickPartner(c, slug) {
    var s = st(c.id);
    if (s.picking) return;
    if (s.busy) { D.toast(t("ib.ag_pick_busy")); return; }
    s.picking = true;
    var d;
    try {
      d = await D.api("/conversations/" + c.id + "/partner", { method: "POST", body: D.fd({ slug: slug }) });
    } catch (e) {
      s.picking = false;
      D.toast(t("ib.ag_pick_fail") + " " + (e.message || ""));
      return;
    }
    s.picking = false;
    // The answer is the panel as it is now: the new partner, and its own discussion about this customer.
    s.agent = d.agent || null;
    s.reason = d.agent ? "" : (d.reason || "no_agent");
    s.sid = d.session_id || "";
    s.messages = d.messages || [];
    closePick(c);
    paintMsgs(c.id);
    if (s.agent) D.toast(t(slug ? "ib.ag_pick_done" : "ib.ag_pick_back_done", { name: s.agent.name }));
  }

  function partHtml(part, i, mi, c) {
    if (part.type === "reply") {
      // The message for the customer (2026-11-30, second pass): edited right in the card and sent from it, no detour
      // through the reply box. Once sent the card stays, faded, with the words that went out and a "Sent" mark.
      var s0 = st(c.id), k = part.key || "", sent = part.state === "sent";
      // On a comment thread the Send answers publicly under the comment: the card says so (review, 2026-11-30).
      var pub = !!(D.isPublic && D.isPublic(c));
      var head = '<div class="ag-card-h">' + D.ic("reply") + '<span>' + D.esc(t("ib.ag_reply_h")) + '</span></div>';
      if (sent) {
        return '<div class="ag-card ag-reply sent" data-mi="' + mi + '" data-pi="' + i + '">' + head +
          '<p class="ag-q">' + D.esc(part.sent_text || part.text) + '</p>' +
          '<div class="ag-sent">' + D.ic("circle-check") + '<span>' + D.esc(t(pub ? "ib.ag_sent_pub" : "ib.ag_sent")) +
            (part.sent_at ? ' · ' + D.esc(D.time(part.sent_at)) : "") + '</span></div></div>';
      }
      var words = k && s0.edits && s0.edits[k] != null ? s0.edits[k] : part.text;
      var going = !!(k && s0.sending === k);
      return '<div class="ag-card ag-reply" data-mi="' + mi + '" data-pi="' + i + '">' + head +
        '<textarea class="ag-q ag-edit" rows="2" aria-label="' + D.esc(t("ib.ag_edit")) + '"' + (going ? " disabled" : "") + '>' +
          D.esc(words) + '</textarea>' +
        '<div class="ag-acts"><button type="button" class="s-btn ag-sendc"' + (going || !k ? " disabled" : "") + '>' +
          (going ? D.ic("loader", { cls: "ic-spin" }) : D.ic("send")) + '<span>' + D.esc(t(going ? "ib.ag_sending" : pub ? "ib.ag_send_pub" : "ib.ag_send")) + '</span></button>' +
        '<button type="button" class="s-btn-ghost ag-copy">' + D.ic("copy") + '<span>' + D.esc(t("ib.ag_copy")) + '</span></button></div></div>';
    }
    if (part.type === "rule") {
      var name = "ag-sc-" + c.id + "-" + mi + "-" + i;
      var body;
      if (part.state === "saved") {
        body = '<div class="ag-saved">' + D.ic("circle-check") + '<span>' + D.esc(part.where === "one" ? t("ib.ag_saved_one")
          : t("ib.ag_saved_all", { name: (st(c.id).agent || {}).name || "Agent" })) + '</span>' +
          '<button type="button" class="ag-link ag-undo">' + D.esc(t("ib.ag_undo")) + '</button></div>';
      } else if (part.state === "dropped") {
        body = '<div class="ag-saved off"><span>' + D.esc(t("ib.ag_dropped")) + '</span>' +
          '<button type="button" class="ag-link ag-undo">' + D.esc(t("ib.ag_undo")) + '</button></div>';
      } else {
        body = '<fieldset class="ag-scope"><legend>' + D.esc(t("ib.ag_scope")) + '</legend>' +
          '<label><input type="radio" name="' + name + '" value="all" checked><span><b>' + D.esc(t("ib.ag_all")) + '</b><small>' +
            D.esc(t("ib.ag_all_d")) + '</small></span></label>' +
          '<label><input type="radio" name="' + name + '" value="one"><span><b>' + D.esc(t("ib.ag_one")) + '</b><small>' +
            D.esc(t("ib.ag_one_d")) + '</small></span></label></fieldset>' +
          '<div class="ag-acts"><button type="button" class="s-btn ag-save">' + D.ic("check") + '<span>' + D.esc(t("ib.ag_save")) + '</span></button>' +
          '<button type="button" class="s-btn-ghost ag-drop"><span>' + D.esc(t("ib.ag_drop")) + '</span></button></div>';
      }
      return '<div class="ag-card ag-rule" data-mi="' + mi + '" data-pi="' + i + '">' +
        '<div class="ag-card-h">' + D.ic("lightbulb") + '<span>' + D.esc(t("ib.ag_rule_h")) + '</span></div>' +
        '<p class="ag-q">' + D.esc(part.text) + '</p>' + body + '</div>';
    }
    var html;
    try { html = window.mdToHtml ? window.mdToHtml(part.text || "", "") : D.esc(part.text || ""); } catch (e) { html = D.esc(part.text || ""); }
    return '<div class="ag-text">' + html + '</div>';
  }

  function msgHtml(m, mi, c) {
    if (m.role === "user") {
      var sn = m.steer && STEER_KEYS[m.steer.state];
      return '<div class="ag-m me' + (m.steer ? " is-steer" : "") + '">' + filesSentHtml(m.files) +
        (m.text ? '<div class="ag-bub">' + D.esc(m.text) + '</div>' : "") +
        (m.ts ? '<time>' + D.esc(D.time(m.ts)) + '</time>' : "") +
        (sn ? '<div class="ag-steer-note">' + D.esc(t(sn, { err: m.steer.err || "" })) + '</div>' : "") + '</div>';
    }
    var a = st(c.id).agent || {};
    var parts = m.parts && m.parts.length ? m.parts : [{ type: "text", text: m.text || "" }];
    return '<div class="ag-m ag">' +
      '<div class="ag-who">' + agentFace(c.id, 24) + '<b>' + D.esc(a.name || "Agent") + '</b>' +
        (m.ts ? '<time>' + D.esc(D.time(m.ts)) + '</time>' : "") + '</div>' +
      '<div class="ag-body">' + parts.map(function (p, i) { return partHtml(p, i, mi, c); }).join("") + '</div></div>';
  }

  // The files of a message the owner sent: pictures as thumbnails that open full size, other files as a named chip.
  function filesSentHtml(files) {
    if (!files || !files.length) return "";
    return '<div class="ag-mfiles">' + files.map(function (f) {
      var url = String(f.url || "");
      if (f.kind === "image" && url) {
        return '<a class="ag-mimg" href="' + D.esc(url) + '" target="_blank" rel="noopener" title="' + D.esc(f.name) + '">' +
          '<img src="' + D.esc(url) + '" alt="' + D.esc(f.name) + '" loading="lazy"></a>';
      }
      return '<span class="ag-mfile" title="' + D.esc(f.name) + '">' + D.ic("paperclip") + '<span>' + D.esc(f.name) + '</span></span>';
    }).join("") + '</div>';
  }

  function workStage(s) { return t(STAGES[s.stage] || "ib.aiw_read"); }
  function workSecs(s) { return t("ib.aiw_secs", { n: Math.max(0, Math.floor((Date.now() - (s.start || Date.now())) / 1000)) }); }
  function workHtml(s) {
    return '<div class="ag-m ag ag-work"><div class="ag-who">' + agentFace(s.id, 24) + '<b>' +
      D.esc((s.agent || {}).name || "Agent") + '</b></div><div class="ag-body ag-working"><span class="ag-dots"><i></i><i></i><i></i></span>' +
      '<span class="ag-stage">' + D.esc(workStage(s)) + '</span><small>' + D.esc(workSecs(s)) + '</small></div></div>';
  }

  function paintMsgs(id) {
    var p = pane(id);
    if (!p) return;
    var s = st(id), c = D.conv(id) || { id: id };
    var box = p.querySelector(".ag-msgs");
    var atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    var html;
    if (!s.loaded) html = '<div class="ag-empty">' + D.esc(t("common.loading")) + '</div>';
    else if (s.reason) html = '<div class="ag-empty">' + D.esc(t(s.reason === "no_bot" ? "ib.ag_no_bot" : "ib.ag_no_agent",
      { bot: c.bot_name || "" })) + '</div>';
    else if (!s.messages.length && !s.busy) html = '<div class="ag-empty">' + D.ic("messages-square") + '<span>' + D.esc(t("ib.ag_empty")) + '</span></div>';
    else html = s.messages.map(function (m, i) { return msgHtml(m, i, c); }).join("");
    if (s.busy) html += workHtml(s);
    if (s.stopped && !s.busy) html += '<div class="ag-stopped">' + D.ic("square") + '<span>' + D.esc(t("ib.ag_stopped")) + '</span></div>';
    if (s.err) html += '<div class="ag-err">' + D.ic("triangle-alert") + '<span>' + D.esc(t("ib.ag_err", { err: s.err })) + '</span></div>';
    // A card being edited keeps its caret when an answer arrives and the list is drawn again.
    var ed = document.activeElement && document.activeElement.classList && document.activeElement.classList.contains("ag-edit") &&
      box.contains(document.activeElement) ? document.activeElement : null;
    var edCard = ed && ed.closest(".ag-card"), edAt = ed ? [ed.selectionStart, ed.selectionEnd] : null;
    var edSel = edCard ? '.ag-card[data-mi="' + edCard.getAttribute("data-mi") + '"][data-pi="' + edCard.getAttribute("data-pi") + '"] .ag-edit' : "";
    box.innerHTML = html;
    box.querySelectorAll(".ag-edit").forEach(grow);
    var back = edSel && box.querySelector(edSel);
    if (back) { try { back.focus({ preventScroll: true }); back.setSelectionRange(edAt[0], edAt[1]); } catch (e) { /* ignore */ } }
    if (atEnd || s.busy) box.scrollTop = box.scrollHeight;
    var off = !!s.reason || !s.loaded;
    p.querySelectorAll(".ag-qc, .ag-mic, .ag-plus").forEach(function (b) { b.disabled = off || (s.busy && b.classList.contains("ag-qc")); });
    var ta = p.querySelector(".ib-cin textarea");
    if (ta) ta.disabled = off;
    paintSend(id);
  }

  // Send, or Stop while the agent answers (the main chat's red stop button): one place, so the two never show together.
  // While it answers, words or a file in the box turn Stop back into Send, which sends them to the work in progress;
  // emptying the box brings Stop back (the main chat's rule, app.js updateStopBtn).
  function hasDraft(id) {
    var p = pane(id), ta = p && p.querySelector(".ib-cin textarea"), s = st(id);
    return !!((ta && ta.value.trim()) || s.atts.some(function (a) { return a.path || a.busy; }));
  }
  function paintSend(id) {
    var p = pane(id), s = st(id);
    var b = p && p.querySelector(".ag-send");
    if (!b) return;
    var more = !!s.busy && !s.stopping && hasDraft(id);
    var stop = !!s.busy && !more, k = stop ? (s.stopping ? "ib.ag_stopping" : "ib.ag_stop") : more ? "ib.ag_steer_send" : "ht.gui";
    var sig = (stop ? "stop" : more ? "more" : "send") + (s.stopping ? "1" : "");
    if (b._sig !== sig) {
      b._sig = sig;
      b.innerHTML = stop ? D.ic("square") : D.ic("send");
      b.title = t(k);
      b.setAttribute("aria-label", t(k));
      b.classList.toggle("is-stop", stop);
    }
    b.disabled = !!s.reason || !s.loaded || !!s.stopping;
  }

  // ---------------------------------------------------------------- model and effort of this discussion
  // The two chips under the box (2026-12-06, owner: "chuyển các mode" as in the main chat). What they pick runs from the
  // discussion's next turn and only there: the agent's settings, its bot's answers to customers and the main chat stay
  // as they are (server: inbox_agent_chat.set_mode). `s.mode` = {provider, model, reasoning, own_model, own_effort}.
  var PROVS = null, PROVS_AT = 0, PROVS_WAIT = null;
  function providers() {
    if (PROVS && Date.now() - PROVS_AT < 60000) return Promise.resolve(PROVS);
    if (PROVS_WAIT) return PROVS_WAIT;
    PROVS_WAIT = D.api("/providers").then(function (d) {
      PROVS = (d && d.providers) || []; PROVS_AT = Date.now(); return PROVS;
    }).catch(function () { return PROVS || []; }).then(function (x) { PROVS_WAIT = null; return x; });
    return PROVS_WAIT;
  }
  function provLabel(pid) {
    var p = (PROVS || []).find(function (x) { return x.id === pid; });
    return String((p && p.label) || pid || "").replace(/\s*\(.*\)\s*$/, "");
  }
  function pretty(id) {
    var B = window.JavisModelBar;
    try { return B && B.prettyModel ? B.prettyModel(id) : String(id || ""); } catch (e) { return String(id || ""); }
  }
  var ES = function () { return window.JavisEffortSlider; };
  function levelKey(v) { var E = ES(); return (E && E.LABEL_KEY[v]) || "eff.high"; }
  // The level a turn really runs at: an Antigravity model carries it in its name, the slider is locked to it.
  function shownLevel(m) {
    var E = ES();
    if (E && E.isLocked(m.provider, m.model)) return E.lockedLevel(m.model) || m.reasoning || "high";
    return m.reasoning || "high";
  }
  function paintModes(id) {
    var p = pane(id), s = st(id);
    var row = p && p.querySelector(".ag-modes");
    if (!row) return;
    var m = s.mode;
    row.hidden = !m || !!s.reason || !m.provider;
    if (row.hidden) { if (modesOpen && modesOpen.id === id) closeModes(); return; }
    var mb = row.querySelector(".ag-mmodel"), eb = row.querySelector(".ag-meff");
    var name = m.model ? pretty(m.model) : provLabel(m.provider);
    mb.innerHTML = D.ic("cpu") + '<span class="ag-mode-t">' + D.esc(name) + '</span>' + D.ic("chevron-down", { cls: "ag-mode-c" });
    eb.innerHTML = D.ic("brain") + '<span class="ag-mode-t">' + D.esc(t(levelKey(shownLevel(m)))) + '</span>' + D.ic("chevron-down", { cls: "ag-mode-c" });
    mb.classList.toggle("is-own", !!m.own_model);
    eb.classList.toggle("is-own", !!m.own_effort);
    mb.title = t(m.own_model ? "ib.ag_mode_model_own" : "ib.ag_mode_model_agent", { name: provLabel(m.provider) + (m.model ? " · " + m.model : "") });
    eb.title = t(m.own_effort ? "ib.ag_mode_eff_own" : "ib.ag_mode_eff_agent");
    mb.setAttribute("aria-label", t("ib.ag_mode_model") + ": " + name);
    eb.setAttribute("aria-label", t("ib.ag_mode_eff") + ": " + t(levelKey(shownLevel(m))));
  }

  var modesOpen = null;      // {id, kind: "model" | "eff", slider?} of the popover open now
  function closeModes() {
    var o = modesOpen;
    if (!o) return;
    modesOpen = null;
    if (o.slider) { try { o.slider.destroy(); } catch (e) { /* ignore */ } }
    if (o.timer) { clearTimeout(o.timer); o.flush(); }
    var p = pane(o.id);
    if (!p) return;
    p.querySelectorAll(".ag-mpop, .ag-epop").forEach(function (x) { x.hidden = true; x.innerHTML = ""; });
    p.querySelectorAll(".ag-mode").forEach(function (b) { b.setAttribute("aria-expanded", "false"); });
  }
  // A tap outside, or Escape, closes the popover (one listener for every pane).
  document.addEventListener("pointerdown", function (e) {
    if (!modesOpen) return;
    var p = pane(modesOpen.id), row = p && p.querySelector(".ag-modes");
    if (!row || !row.contains(e.target)) closeModes();
  }, true);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && modesOpen) { var b = modesBtn(); closeModes(); if (b) b.focus(); }
  });
  function modesBtn() {
    var p = modesOpen && pane(modesOpen.id);
    return p ? p.querySelector(modesOpen.kind === "model" ? ".ag-mmodel" : ".ag-meff") : null;
  }

  function openModel(c) {
    var was = modesOpen && modesOpen.id === c.id && modesOpen.kind === "model";
    closeModes();
    if (was || !window.JavisModelList) return;
    var p = pane(c.id), pop = p && p.querySelector(".ag-mpop"), btn = p && p.querySelector(".ag-mmodel");
    if (!pop) return;
    var s = st(c.id), me = { id: c.id, kind: "model" }, look = { expanded: (s.mode || {}).provider || "", filter: "" };
    modesOpen = me;
    pop.hidden = false;
    btn.setAttribute("aria-expanded", "true");
    var searchId = "agMSearch" + c.id;
    var draw = async function () {
      var m = st(c.id).mode || {};
      var o = { providers: await providers(), connectedOnly: true, expanded: look.expanded, filter: look.filter, noWait: true,
                selected: { provider: m.provider, model: m.model },
                searchId: searchId, short: pretty };
      var html = await window.JavisModelList.render(o);
      if (modesOpen !== me) return;
      var typing = document.activeElement && document.activeElement.id === searchId;
      // First row: back to the agent's own model (shown only once this discussion picked one).
      pop.innerHTML = (m.own_model ? '<button type="button" class="mb-follow" data-follow="1">' + D.ic("rotate-cw") + " " +
        D.esc(t("ib.ag_mode_follow", { name: (s.agent && s.agent.name) || "Agent" })) + "</button>" : "") + html;
      var inp = pop.querySelector("#" + searchId);
      if (inp) {
        inp.oninput = function () { look.filter = inp.value; draw(); };
        if (typing) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
      }
      if (o.cho.length) Promise.all(o.cho).then(function () { if (modesOpen === me) draw(); });
    };
    pop.onclick = function (e) {
      if (e.target.closest("[data-goto]")) { closeModes(); goModels(); return; }
      if (e.target.closest("[data-follow]")) { closeModes(); setMode(c, { provider: "" }); return; }
      var it = e.target.closest(".mb-item[data-model]");
      if (it) { closeModes(); setMode(c, { provider: it.getAttribute("data-prov"), model: it.getAttribute("data-model") }); return; }
      var h = e.target.closest(".mb-prov[data-prov]");
      if (h && h.getAttribute("data-prov")) { var pid = h.getAttribute("data-prov"); look.expanded = look.expanded === pid ? "" : pid; draw(); }
    };
    draw();
  }

  function openEffort(c) {
    var was = modesOpen && modesOpen.id === c.id && modesOpen.kind === "eff";
    closeModes();
    var E = ES();
    if (was || !E || !E.mount) return;
    var p = pane(c.id), pop = p && p.querySelector(".ag-epop"), btn = p && p.querySelector(".ag-meff");
    var m = st(c.id).mode;
    if (!pop || !m) return;
    var locked = E.isLocked(m.provider, m.model);
    var me = { id: c.id, kind: "eff", want: "" };
    // The slider fires at every stop it passes while dragged: only the level it rests on is saved.
    me.flush = function () { me.timer = 0; if (me.want) { var v = me.want; me.want = ""; setMode(c, { reasoning: v }); } };
    modesOpen = me;
    pop.hidden = false;
    btn.setAttribute("aria-expanded", "true");
    var body = document.createElement("div");
    pop.innerHTML = "";
    pop.appendChild(body);
    me.slider = E.mount(body, {
      value: m.reasoning || "high", locked: locked, lockedValue: locked ? E.lockedLevel(m.model) : "",
      onChange: function (v) {
        var s = st(c.id);
        if (s.mode) { s.mode.reasoning = v; s.mode.own_effort = true; paintModes(c.id); }
        me.want = v;
        if (me.timer) clearTimeout(me.timer);
        me.timer = setTimeout(me.flush, 350);
      }
    });
    if (m.own_effort && !locked) {
      var back = document.createElement("button");
      back.type = "button";
      back.className = "mb-follow ag-eff-back";
      back.innerHTML = D.ic("rotate-cw") + " " + D.esc(t("ib.ag_mode_follow_eff"));
      back.onclick = function () { me.want = ""; closeModes(); setMode(c, { reasoning: "" }); };
      pop.appendChild(back);
    }
    if (me.slider && me.slider.focus) me.slider.focus();
  }

  // "Add a key on the Models page" in the list: the page where a card is connected.
  function goModels() {
    try {
      if (window.JavisNav && window.JavisNav.go) window.JavisNav.go("models");
      else if (window.Alpine) window.Alpine.store("nav").go("models");
    } catch (e) { /* stay */ }
  }

  async function setMode(c, change) {
    var s = st(c.id);
    // An empty pick goes back to the agent's settings for that part (`follow`).
    var body = {}, back = [];
    if (change.provider != null) { if (change.provider) { body.provider = change.provider; body.model = change.model || ""; } else back.push("model"); }
    if (change.reasoning != null) { if (change.reasoning) body.reasoning = change.reasoning; else back.push("effort"); }
    if (back.length) body.follow = back.join(",");
    if (s.mode && change.provider) { s.mode.provider = change.provider; s.mode.model = change.model || ""; s.mode.own_model = true; }
    paintModes(c.id);
    try {
      var d = await D.api("/conversations/" + c.id + "/agent-chat/mode", { method: "POST", body: D.fd(body) });
      if (d && d.mode) s.mode = d.mode;
    } catch (e) {
      D.toast(t("ib.ag_mode_failed", { err: e.message }));
      try { var g = await D.api("/conversations/" + c.id + "/agent-chat"); s.mode = g.mode || s.mode; } catch (x) { /* keep */ }
    }
    paintModes(c.id);
  }

  // ---------------------------------------------------------------- files waiting above the box
  function paintAtts(id) {
    var p = pane(id), s = st(id);
    var box = p && p.querySelector(".ag-files");
    if (!box) return;
    box.hidden = !s.atts.length;
    box.innerHTML = s.atts.map(function (a, i) {
      var img = a.kind === "image" && a.url;
      return '<span class="ib-file' + (a.err ? " is-err" : "") + '" title="' + D.esc(a.err ? a.name + ": " + a.err : a.name) + '">' +
        (img ? '<img src="' + D.esc(a.url) + '" alt="">' : '<span class="ib-file-ico">' + D.ic(a.err ? "triangle-alert" : "paperclip") +
          '</span><span class="ib-file-n">' + D.esc(a.name) + '</span>') +
        (a.busy ? '<span class="ag-file-busy">' + D.ic("loader", { cls: "ic-spin" }) + '</span>' : "") +
        '<button type="button" class="ib-file-x" data-i="' + i + '" aria-label="' + D.esc(t("ht.file_remove")) + '" title="' +
          D.esc(t("ht.file_remove")) + '">' + D.ic("x") + '</button></span>';
    }).join("");
    paintSend(id);
  }

  function addFiles(c, list) {
    var s = st(c.id), big = [], over = false;
    Array.prototype.forEach.call(list || [], function (f) {
      if (!f) return;
      if (s.atts.length >= MAX_FILES) { over = true; return; }
      if (f.size > MAX_FILE) { big.push(f.name); return; }
      var a = { name: f.name || "file", size: f.size, kind: /^image\//.test(f.type || "") ? "image" : "file", url: "", path: "",
        busy: true, err: "", file: f };
      if (a.kind === "image" && window.URL && URL.createObjectURL) { try { a.url = URL.createObjectURL(f); } catch (e) { a.url = ""; } }
      s.atts.push(a);
      upload(c, a);
    });
    if (big.length) D.toast(t("ht.file_big", { ten: big.join(", "), mb: MAX_FILE / 1048576 }));
    if (over) D.toast(t("ib.ag_att_max", { n: MAX_FILES }));
    paintAtts(c.id);
  }

  // One file to /upload, the staging folder every chat box uses. The chip spins until the server keeps it.
  async function upload(c, a) {
    var f = new FormData();
    f.append("file", a.file, a.name);
    try {
      var r = await fetch("/upload", { method: "POST", body: f, credentials: "same-origin" });
      var j = {};
      try { j = await r.json(); } catch (e) { j = {}; }
      if (!r.ok || !j.ok || !j.staged) throw new Error((j && (j.error || j.detail)) || t("cb.loi_ma", { ma: r.status }));
      a.path = j.staged; a.file = null;
      // The server's copy shows the picture after the message is sent, and after a reload.
      if (j.url) { if (a.url && window.URL && URL.revokeObjectURL) { try { URL.revokeObjectURL(a.url); } catch (e) { /* ignore */ } } a.url = a.kind === "image" ? j.url : ""; a.raw = j.url; }
    } catch (e) {
      a.err = e.message || String(e);
    }
    a.busy = false;
    paintAtts(c.id);
  }

  function dropAtt(c, i) {
    var s = st(c.id), a = s.atts.splice(i, 1)[0];
    if (a && a.url && /^blob:/.test(a.url) && window.URL && URL.revokeObjectURL) { try { URL.revokeObjectURL(a.url); } catch (e) { /* ignore */ } }
    paintAtts(c.id);
  }

  // Every second while a turn runs: only the stage and the seconds change, the face and the dots keep moving.
  function paintWork(id) {
    var p = pane(id), s = st(id);
    var w = p && p.querySelector(".ag-work");
    if (!w || !s.busy) return;
    var stage = w.querySelector(".ag-stage"), secs = w.querySelector(".ag-working small");
    if (!stage || !secs) { w.outerHTML = workHtml(s); return; }
    stage.textContent = workStage(s);
    secs.textContent = workSecs(s);
  }

  // ---------------------------------------------------------------- talking to the server
  async function load(c) {
    var s = st(c.id);
    s.loading = true;
    try {
      var d = await D.api("/conversations/" + c.id + "/agent-chat");
      s.agent = d.agent || null;
      s.reason = d.agent ? "" : (d.reason || "no_agent");
      s.sid = d.session_id || "";
      s.mode = d.mode || null;
      if (!s.busy) s.messages = d.messages || [];
      if (d.busy && !s.busy) { s.busy = true; s.stage = "think"; s.start = Date.now(); startTick(); pollWhileBusy(c); }
    } catch (e) {
      s.err = e.message;
    }
    s.loaded = true; s.loading = false;
    paintHead(c);
    paintMsgs(c.id);
    paintModes(c.id);
    // The provider names for the model chip (one request for every discussion, kept a minute).
    providers().then(function () { paintModes(c.id); });
  }

  // A turn started before this page loaded (or in another tab): read again until it is done.
  function pollWhileBusy(c) {
    setTimeout(async function () {
      var s = st(c.id);
      try {
        var d = await D.api("/conversations/" + c.id + "/agent-chat");
        if (!d.busy) {
          if (s.stopping) s.stopped = true;
          s.busy = false; s.stopping = false; s.messages = d.messages || s.messages; s.sid = d.session_id || s.sid; stopTick(); paintMsgs(c.id); return;
        }
      } catch (e) { /* try again */ }
      pollWhileBusy(c);
    }, 4000);
  }

  // `follow`: messages already on screen, sent while the previous answer ran and read by no turn (it had just ended):
  // they go as this message, without a new bubble.
  async function send(c, text, follow) {
    var s = st(c.id);
    var words = String(text || "").trim();
    if (s.reason) return;
    if (s.busy && !follow) { steer(c, text); return; }
    if (s.busy) return;
    var atts = [];
    if (!follow) {
      if (s.atts.some(function (a) { return a.busy; })) { D.toast(t("ib.ag_att_wait")); return; }
      // A file that failed to upload is never dropped silently: remove it first (the main chat's rule).
      if (s.atts.some(function (a) { return a.err; })) { D.toast(t("ib.ag_att_failed")); return; }
      atts = s.atts.filter(function (a) { return a.path; });
    }
    if (!words && !atts.length) return;
    s.err = ""; s.stopped = false; s.stopping = false;
    if (follow) follow.forEach(function (m) { m.steer.state = "turn"; });
    else {
      s.messages.push({ role: "user", text: words, ts: Date.now() / 1000,
        files: atts.map(function (a) { return { name: a.name, kind: a.kind, url: a.raw || "" }; }) });
      s.typed = ""; s.atts = [];
      var p = pane(c.id), ta = p && p.querySelector(".ib-cin textarea");
      if (ta) { ta.value = ""; growTyping(ta); }
    }
    s.busy = true; s.stage = "read"; s.start = Date.now();
    paintAtts(c.id);
    startTick();
    paintMsgs(c.id);
    var res = { status: 0, body: {} };
    try {
      var r = await fetch("/conversations/" + c.id + "/agent-chat", { method: "POST", body: D.fd({ text: words, stream: "1",
        files: atts.length ? JSON.stringify(atts.map(function (a) { return a.path; })) : null }) });
      res = await D.readStream(r, function (ev) {
        if (ev.type === "stage" && ev.stage) { s.stage = String(ev.stage); paintWork(c.id); return; }
        if (ev.type === "steer_read" || ev.type === "steer_turn") {
          steerState(s, ev.ids, ev.type === "steer_read" ? "read" : "turn");
          if (ev.type === "steer_turn") { s.stage = "read"; s.start = Date.now(); }
          paintMsgs(c.id);
          return;
        }
        // An answer before the last: the server goes on with what was sent meanwhile, the agent is still at work.
        if (ev.type === "answer" && ev.body && ev.body.message) { placeAnswer(s, ev.body.message); paintMsgs(c.id); }
      });
    } catch (e) { res = { status: 0, body: { error: e.message } }; }
    s.busy = false;
    stopTick();
    var b = res.body || {};
    steerState(s, b.dropped, "dropped");
    // What the last turn was running for: answered, stopped, or (an error, said below the list) nothing more to say.
    s.messages.forEach(function (m) {
      if (m.steer && m.steer.state === "turn") m.steer.state = b.ok ? "read" : b.code === "stopped" ? "dropped" : "";
    });
    if (res.status === 200 && b.ok && b.message) {
      placeAnswer(s, b.message);
      if (b.session_id && !s.sid) { s.sid = b.session_id; paintHead(c); }
    } else if (b.code === "stopped") {
      s.stopped = true;
      if (b.session_id && !s.sid) { s.sid = b.session_id; paintHead(c); }
    } else {
      s.err = b.error || t(res.lost ? "ib.aiw_lost" : "cb.loi_ma", { ma: res.status });
    }
    s.stopping = false;
    // What was sent in the moment the answer ended reached no turn: it goes now, unless the owner stopped.
    var later = s.later.splice(0);
    if (later.length && b.code === "stopped") later.forEach(function (m) { m.steer.state = "dropped"; });
    paintMsgs(c.id);
    if (later.length && b.code !== "stopped") {
      send(c, later.map(function (m) { return m.steer.body; }).join("\n\n"), later);
    }
  }

  // A message sent while the agent answers: shown at once with its status, then held for the running turn.
  async function steer(c, text) {
    var s = st(c.id);
    if (s.stopping) return;
    if (s.atts.some(function (a) { return a.busy; })) { D.toast(t("ib.ag_att_wait")); return; }
    if (s.atts.some(function (a) { return a.err; })) { D.toast(t("ib.ag_att_failed")); return; }
    var atts = s.atts.filter(function (a) { return a.path; });
    var words = String(text || "").trim();
    if (!words && !atts.length) return;
    // Files go along as their paths, the way the main chat sends more while it works.
    var body = words + (atts.length ? (words ? "\n\n" : "") + atts.map(function (a) { return "\uD83D\uDCCE " + a.path; }).join("\n") : "");
    var m = { role: "user", text: words, ts: Date.now() / 1000, steer: { state: "sent", body: body },
      files: atts.map(function (a) { return { name: a.name, kind: a.kind, url: a.raw || "" }; }) };
    s.messages.push(m);
    s.typed = ""; s.atts = [];
    var p = pane(c.id), ta = p && p.querySelector(".ib-cin textarea");
    if (ta) { ta.value = ""; growTyping(ta); }
    paintAtts(c.id);
    paintMsgs(c.id);
    var d = {}, status = 0;
    try {
      var r = await fetch("/conversations/" + c.id + "/agent-chat/steer", { method: "POST", body: D.fd({ text: body }) });
      status = r.status;
      try { d = await r.json(); } catch (e) { d = {}; }
    } catch (e) { d = { error: e.message }; }
    if (d.ok) {
      m.steer.id = d.id;
      if (m.steer.state === "sent") m.steer.state = d.mode === "live" ? "live" : "after";
    } else if (d.code === "idle" && s.busy) {
      // The answer was just ending: this goes as the next message once it is in.
      m.steer.state = "after";
      s.later.push(m);
    } else if (d.code === "idle") {
      m.steer.state = "turn";
      send(c, body, [m]);
      return;
    } else {
      m.steer.state = "failed";
      m.steer.err = d.error || t("cb.loi_ma", { ma: status });
    }
    paintMsgs(c.id);
  }

  function steerState(s, ids, state) {
    if (!ids || !ids.length) return;
    s.messages.forEach(function (m) {
      if (m.steer && m.steer.id != null && ids.indexOf(m.steer.id) >= 0) m.steer.state = state;
    });
  }

  // An answer goes after what its turn read, and before what the owner sent that it has not read yet (those wait for
  // the next turn), so the discussion reads in the order things happened, as a reload shows it.
  function placeAnswer(s, msg) {
    var at = s.messages.length;
    for (var i = s.messages.length - 1; i >= 0; i--) {
      var m = s.messages[i];
      if (!m.steer || ["sent", "live", "after"].indexOf(m.steer.state) < 0) break;
      at = i;
    }
    s.messages.splice(at, 0, msg);
  }

  // Stop: the server cancels the turn and kills its engine; the stream of send() then ends with "stopped". A turn
  // started in another tab (pollWhileBusy) stops the same way, its poll sees it end.
  async function stop(c) {
    var s = st(c.id);
    if (!s.busy || s.stopping) return;
    s.stopping = true;
    paintSend(c.id);
    var d = null;
    try {
      d = await D.api("/conversations/" + c.id + "/agent-chat/stop", { method: "POST" });
    } catch (e) {
      s.stopping = false;
      paintSend(c.id);
      D.toast(t("ib.ag_err", { err: e.message }));
      return;
    }
    // Nothing was running any more (the answer was arriving): the stream brings it, nothing to undo.
    if (d && !d.stopped) { s.stopping = false; paintSend(c.id); }
  }

  // A reply card's Send: the words in the card go to the customer through the inbox's own Send; every card of the same
  // proposal turns into its sent form. A refusal (already sent elsewhere) reloads the discussion to show the truth.
  async function sendCard(c, mi, pi, text) {
    var s = st(c.id), part = ((s.messages[mi] || {}).parts || [])[pi];
    var words = String(text || "").trim();
    if (!part || !part.key || !words || s.sending) return;
    s.sending = part.key;
    paintMsgs(c.id);
    var d;
    try {
      d = await D.api("/conversations/" + c.id + "/agent-chat/send", { method: "POST", body: D.fd({ text: words, key: part.key }) });
    } catch (e) {
      s.sending = "";
      paintMsgs(c.id);
      D.toast(t("ib.ag_err", { err: e.message }));
      load(c);
      return;
    }
    s.sending = "";
    s.messages.forEach(function (x) {
      (x.parts || []).forEach(function (q) {
        if (q.type === "reply" && q.key === d.key) { q.state = "sent"; q.sent_text = d.sent_text; q.sent_at = d.sent_at; }
      });
    });
    delete s.edits[d.key];
    paintMsgs(c.id);
    var pub = !!(D.isPublic && D.isPublic(D.conv(c.id) || c));
    D.toast(t(pub ? "ib.ag_sent_pub" : d.tiep_quan ? "ib.ag_sent_took" : "ib.ag_sent"));
    if (D.onSent) D.onSent(c);
  }

  async function ruleAct(c, mi, pi, action, where) {
    var s = st(c.id), m = s.messages[mi], part = m && m.parts && m.parts[pi];
    if (!part) return;
    var d;
    try {
      d = await D.api("/conversations/" + c.id + "/agent-chat/rule",
        { method: "POST", body: D.fd({ text: part.text, action: action, where: where || "all" }) });
    } catch (e) { D.toast(t("ib.ag_err", { err: e.message })); return; }
    // The same rule may stand in several answers: every card of it follows.
    s.messages.forEach(function (x) {
      (x.parts || []).forEach(function (q) { if (q.type === "rule" && q.key === d.key) { q.state = d.state; q.where = d.where; } });
    });
    paintMsgs(c.id);
    if (action === "save") D.toast(t(d.where === "one" ? "ib.ag_saved_one" : "ib.ag_saved_all", { name: (s.agent || {}).name || "Agent" }));
    if (where === "one" || action === "undo") D.onProfile(c);
  }

  function openPartners(slug, sid) {
    var go = function () {
      if (window.JavisWorkspace && window.JavisWorkspace.openCommand) { window.JavisWorkspace.openCommand("agent", slug, sid); return true; }
      return false;
    };
    if (go()) return;
    if (window.JavisNapCham) window.JavisNapCham.goi("congviec", go);
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); D.toast(t("ib.ag_copied")); } catch (e) {
      if (D.copyText && await D.copyText(text)) D.toast(t("ib.ag_copied"));
    }
  }

  // ---------------------------------------------------------------- the composer
  function grow(ta) { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 200) + "px"; }
  // The composer while typing (2026-12-06, typing lagged): where the browser can, the box grows in CSS (`field-sizing`,
  // inbox-v5.css) and nothing is measured per key. Elsewhere the height is read once per frame, and the box is only
  // collapsed to measure again when the text got shorter: that collapse made every keystroke lay the page out twice.
  var FIELD_SIZING = !!(window.CSS && CSS.supports && CSS.supports("field-sizing", "content"));
  function growTyping(ta) {
    if (FIELD_SIZING || ta._growing) return;
    ta._growing = (window.requestAnimationFrame || setTimeout)(function () {
      ta._growing = 0;
      var len = ta.value.length, shorter = len < (ta._grownLen || 0);
      ta._grownLen = len;
      if (shorter) { grow(ta); return; }
      if (ta.scrollHeight > ta.clientHeight && ta.clientHeight < 200) ta.style.height = Math.min(ta.scrollHeight, 200) + "px";
    });
  }

  function wire(box, c) {
    var s = st(c.id);
    var ta = box.querySelector(".ib-cin textarea");
    ta.value = s.typed || "";
    if (ta.value && !FIELD_SIZING) grow(ta);
    var A = window.JavisActs, composing = A ? A.trackComposition(ta) : function () { return false; };
    ta.onkeydown = function (e) {
      var go = A ? A.enterSends(e, composing()) : e.key === "Enter" && !e.shiftKey && !e.isComposing;
      if (go) { e.preventDefault(); send(c, ta.value); }
    };
    ta.oninput = function () { s.typed = ta.value; growTyping(ta); if (s.busy) paintSend(c.id); };
    // A picture pasted into the box joins the files, as in the main chat; pasted text stays plain text.
    ta.onpaste = function (e) {
      var items = (e.clipboardData && e.clipboardData.files) || [];
      if (!items.length) return;
      e.preventDefault();
      addFiles(c, items);
    };
    box.querySelector(".ag-send").onclick = function () {
      if (st(c.id).busy && !hasDraft(c.id)) stop(c); else send(c, ta.value);
    };
    var plus = box.querySelector(".ag-plus"), plusIn = box.querySelector(".ag-plus-in");
    plus.onclick = function () { plusIn.value = ""; plusIn.click(); };
    plusIn.onchange = function () { addFiles(c, Array.prototype.slice.call(plusIn.files || [])); plusIn.value = ""; };
    box.querySelector(".ag-files").onclick = function (e) {
      var x = e.target && e.target.closest && e.target.closest(".ib-file-x");
      if (x) dropAtt(c, Number(x.getAttribute("data-i")) || 0);
    };
    box.querySelector(".ag-mic").onclick = function () { mic(c, ta, box.querySelector(".ag-mic")); };
    box.querySelector(".ag-mmodel").onclick = function () { openModel(c); };
    box.querySelector(".ag-meff").onclick = function () { openEffort(c); };
    box.querySelectorAll(".ag-qc").forEach(function (b) {
      b.onclick = function () {
        var q = QUICK[Number(b.getAttribute("data-q")) || 0];
        if (q[2]) {
          ta.value = t(q[2]); s.typed = ta.value; growTyping(ta); ta.focus();
          try { ta.setSelectionRange(ta.value.length, ta.value.length); } catch (e) { /* ignore */ }
          return;
        }
        send(c, t(q[1]));
      };
    });
    var msgs = box.querySelector(".ag-msgs");
    // Issue 2049: once the phone keyboard is up, bring the edited draft's buttons into view (Send, Copy).
    msgs.addEventListener("focusin", function (e) {
      var ed = e.target;
      if (!ed || !ed.classList || !ed.classList.contains("ag-edit")) return;
      setTimeout(function () {
        var card = ed.closest && ed.closest(".ag-card");
        var acts = card && card.querySelector(".ag-sendc, .ag-copy");
        try { (acts || ed).scrollIntoView({ block: "nearest" }); } catch (err) { /* old browser */ }
      }, 350);
    });
    // What the owner types in a reply card is kept per card, so a redraw (a new answer, a reload) never loses it.
    msgs.oninput = function (e) {
      var ed = e.target;
      if (!ed || !ed.classList || !ed.classList.contains("ag-edit")) return;
      var card = ed.closest(".ag-card");
      var part = card && ((st(c.id).messages[Number(card.getAttribute("data-mi"))] || {}).parts || [])[Number(card.getAttribute("data-pi"))];
      if (part && part.key) st(c.id).edits[part.key] = ed.value;
      grow(ed);
    };
    msgs.onclick = function (e) {
      var b = e.target && e.target.closest && e.target.closest("button");
      var card = b && b.closest(".ag-card");
      if (!card) return;
      var mi = Number(card.getAttribute("data-mi")), pi = Number(card.getAttribute("data-pi"));
      var part = ((st(c.id).messages[mi] || {}).parts || [])[pi];
      if (!part) return;
      var ed = card.querySelector(".ag-edit");
      var words = ed ? ed.value : part.text;
      if (b.classList.contains("ag-sendc")) sendCard(c, mi, pi, words);
      else if (b.classList.contains("ag-copy")) copy(words);
      else if (b.classList.contains("ag-save")) {
        var pick = card.querySelector("input[type=radio]:checked");
        ruleAct(c, mi, pi, "save", pick ? pick.value : "all");
      } else if (b.classList.contains("ag-drop")) ruleAct(c, mi, pi, "drop");
      else if (b.classList.contains("ag-undo")) ruleAct(c, mi, pi, "undo");
    };
  }

  var dict = null;
  function mic(c, ta, btn) {
    var Dc = window.JavisDictate;
    if (!Dc) { D.toast(t("dict.unsupported")); return; }
    if (dict) { try { dict.stop(); } catch (e) { /* ignore */ } return; }
    var base = ta.value, heard = "";
    var live = !(Dc.isPhoneUA && Dc.isPhoneUA());
    var d = Dc.create({
      context: function () {
        var m = pane(c.id);
        return Dc.recentMessages && m ? Dc.recentMessages(m.querySelector(".ag-msgs"), ".ag-bub, .ag-text", 4) : [];
      },
      onText: function (text, final) {
        heard = String(text || "");
        if (live && !final) { ta.value = Dc.joinText(base, heard); growTyping(ta); }
      },
      onState: function (state) {
        btn.classList.toggle("is-rec", state !== "idle");
        btn.innerHTML = D.ic(state === "idle" ? "mic" : "square");
        if (state !== "idle") return;
        dict = null;
        if (heard) { ta.value = Dc.joinText(base, heard); st(c.id).typed = ta.value; growTyping(ta); }
        try { ta.focus(); } catch (e) { /* ignore */ }
      },
      onError: function (code) { D.toast(t(code === "denied" ? "dict.denied" : code === "unsupported" ? "dict.unsupported" : "dict.failed")); }
    });
    dict = d;
    d.start();
  }

  function startTick() {
    if (tick) return;
    tick = setInterval(function () {
      var busy = false;
      Object.keys(S).forEach(function (id) { if (S[id].busy) { busy = true; paintWork(id); } });
      if (!busy) stopTick();
    }, 1000);
  }
  function stopTick() {
    var any = Object.keys(S).some(function (id) { return S[id].busy; });
    if (!any && tick) { clearInterval(tick); tick = null; }
  }

  // The customer chat moved on (a new message): the count in the head follows, nothing else is redrawn.
  function refresh(c) {
    var p = pane(c.id);
    if (p && st(c.id).loaded) paintHead(c);
  }

  window.JavisInboxAgent = { mount: mount, refresh: refresh, has: function (id) { return !!pane(id); },
    // for tests
    _state: function (id) { return st(id); } };
})();
