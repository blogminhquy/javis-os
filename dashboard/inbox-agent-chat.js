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
    turn: "ib.ag_steer_turn", dropped: "ib.ag_steer_dropped", failed: "ib.ag_steer_failed", now: "ib.ag_steer_now_doing" };
  var MAX_FILES = 10;                   // inbox_agent_chat.MAX_FILES
  var MAX_FILE = 25 * 1024 * 1024;      // as the customer reply box
  var STAGES = { read: "ib.aiw_read", think: "ib.aiw_think", tool: "ib.aiw_tool", write: "ib.aiw_write" };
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
  function st(id) { return S[id] || (S[id] = { id: id, loaded: false, loading: false, messages: [], busy: false, typed: "", edits: {}, noLearn: {}, sending: "", atts: [], later: [], actWhen: {}, actLevel: {}, running: "" }); }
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
      // A call with the agent (2026-12-06): the main chat's call bar look, drawn here by paintCall.
      '<div class="call-bar ag-callbar" hidden></div><div class="ag-call-heard" hidden></div>' +
      '<div class="ag-compose"><div class="ib-cbox"><div class="ib-files ag-files" hidden></div><div class="ib-cin">' +
        '<textarea rows="1" placeholder="' + D.esc(t("ib.ag_ph")) + '" aria-label="' + D.esc(t("ib.ag_ph")) + '"></textarea>' +
        '<button type="button" class="s-btn-ghost ib-mic ag-mic" title="' + D.esc(t("dict.btn")) + '" aria-label="' + D.esc(t("dict.btn")) + '">' + D.ic("mic") + '</button>' +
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
        '<button type="button" class="ag-mode ag-call" title="' + D.esc(t("ib.ag_call_title")) + '">' + D.ic("phone") +
          '<span class="ag-mode-t">' + D.esc(t("ib.ag_call")) + '</span></button>' +
        '<div class="mb-pop ag-mpop" role="listbox" aria-label="' + D.esc(t("ib.ag_mode_model")) + '" hidden></div>' +
        '<div class="eff-pop ag-epop" role="dialog" aria-label="' + D.esc(t("ib.ag_mode_eff")) + '" hidden></div>' +
      '</div></div>' +
      '<div class="ag-foot">' + D.ic("lock") + '<span>' + D.esc(t("ib.ag_foot")) + '</span></div>';
    paintHead(c);
    paintMsgs(c.id);
    paintAtts(c.id);
    paintModes(c.id);
    paintCall();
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
      (c.bot_id && window.JavisReplyPolicy ? '<button type="button" class="s-btn-ghost ag-policy">' +
        D.ic("brain") + D.esc(t("rp.menu")) + '</button>' : "") +
      (J ? J.body(D.esc(t("ib.ag_info"))) : "") +
      (a ? '<div class="ag-ctx">' + D.ic("circle-check") + '<span>' + D.esc(t("ib.ag_ctx", { n: n })) + '</span></div>' : "");
    // The chat's 5-second redraw calls this each time: an unchanged head stays as it is, so the agent's face keeps
    // its blink and an open (i) stays open.
    if (h._drawn !== html) { h._drawn = html; h.innerHTML = html; }
    var policy = h.querySelector(".ag-policy");
    if (policy) policy.onclick = function () {
      window.JavisReplyPolicy.openPanel({ id: c.bot_id, name: c.bot_name || "" }, { convId: c.id });
    };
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
      // "Bot học câu này" (2026-12-13), as on the inbox's own draft: ticked by default, the sent reply joins the
      // Agent's documents. Unticking is kept per card, like the edited words.
      var learnOff = !!(k && s0.noLearn && s0.noLearn[k]);
      return '<div class="ag-card ag-reply" data-mi="' + mi + '" data-pi="' + i + '">' + head +
        '<textarea class="ag-q ag-edit" rows="2" aria-label="' + D.esc(t("ib.ag_edit")) + '"' + (going ? " disabled" : "") + '>' +
          D.esc(words) + '</textarea>' +
        '<label class="ag-learn" title="' + D.esc(t("ib.dr_learn_t")) + '"><input type="checkbox" class="ag-learn-c"' +
          (learnOff ? "" : " checked") + (going ? " disabled" : "") + '><span>' + D.esc(t("ib.dr_learn")) + '</span></label>' +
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
          '<label><input type="radio" name="' + name + '" value="all"><span><b>' + D.esc(t("ib.ag_all")) + '</b><small>' +
            D.esc(t("ib.ag_all_d")) + '</small></span></label>' +
          '<label><input type="radio" name="' + name + '" value="one" checked><span><b>' + D.esc(t("ib.ag_one")) + '</b><small>' +
            D.esc(t("ib.ag_one_d")) + '</small></span></label></fieldset>' +
          '<div class="ag-acts"><button type="button" class="s-btn ag-save">' + D.ic("check") + '<span>' + D.esc(t("ib.ag_save")) + '</span></button>' +
          '<button type="button" class="s-btn-ghost ag-drop"><span>' + D.esc(t("ib.ag_drop")) + '</span></button></div>';
      }
      return '<div class="ag-card ag-rule" data-mi="' + mi + '" data-pi="' + i + '">' +
        '<div class="ag-card-h">' + D.ic("lightbulb") + '<span>' + D.esc(t("ib.ag_rule_h")) + '</span></div>' +
        '<p class="ag-q">' + D.esc(part.text) + '</p>' + body + '</div>';
    }
    if (part.type === "action") return actionHtml(part, i, mi, c);
    var html;
    try { html = window.mdToHtml ? window.mdToHtml(part.text || "", "", { chat: true }) : D.esc(part.text || ""); } catch (e) { html = D.esc(part.text || ""); }
    return '<div class="ag-text">' + html + '</div>';
  }

  // ---------------------------------------------------------------- action cards (2026-12-13)
  // The panel only reads; what should be done comes as a card the owner reads, edits and runs: a job for the agent at
  // the level the owner picks, a reminder at a time, or a line in the customer profile. Nothing runs until the click.
  var ACT_ICON = { task: "list-todo", remind: "alarm-clock", note: "notebook" };
  var ACT_LEVELS = ["suggest", "auto", "full"];
  var ACT_HEAD = { task: "ib.ag_act_task_h", remind: "ib.ag_act_remind_h", note: "ib.ag_act_note_h" };
  var LV_NAME = { suggest: "ib.ag_lv_suggest", auto: "ib.ag_lv_auto", full: "ib.ag_lv_full" };
  var LV_DESC = { suggest: "ib.ag_lv_suggest_d", auto: "ib.ag_lv_auto_d", full: "ib.ag_lv_full_d" };
  function whenValue(w) {
    var m = /^(\d{4})-(\d{1,2})-(\d{1,2})[ T](\d{1,2})[:h](\d{2})$/i.exec(String(w || "").trim());
    if (!m) return "";
    var two = function (x) { return (x.length < 2 ? "0" : "") + x; };
    return m[1] + "-" + two(m[2]) + "-" + two(m[3]) + "T" + two(m[4]) + ":" + m[5];
  }
  function levelName(v) { return t(LV_NAME[v] || LV_NAME.suggest); }
  function actDoneText(kind, d) {
    d = d || {};
    if (kind === "note") return t("ib.ag_act_note_done");
    if (kind === "remind") return t("ib.ag_act_remind_done", { when: d.due_human || "" });
    if (d.due_human) return t("ib.ag_act_task_later", { when: d.due_human, level: levelName(d.level) });
    return t("ib.ag_act_task_done", { level: levelName(d.level) });
  }
  function actionHtml(part, i, mi, c) {
    var s0 = st(c.id), k = part.key || "", kind = part.kind;
    var head = '<div class="ag-card-h">' + D.ic(ACT_ICON[kind] || "list-todo") + '<span>' + D.esc(t(ACT_HEAD[kind] || ACT_HEAD.task)) + '</span></div>' +
      (part.title ? '<p class="ag-act-title">' + D.esc(part.title) + '</p>' : "");
    var open = '<div class="ag-card ag-act ag-act-' + D.esc(kind) + (part.state === "done" ? " done" : "") + '" data-mi="' + mi + '" data-pi="' + i + '">';
    if (part.state === "done") {
      var d = part.done || {};
      var queued = kind === "task" && !d.due_human && d.orchestration && d.orchestration !== "auto";
      return open + head + '<p class="ag-q">' + D.esc(d.text || part.do) + '</p>' +
        '<div class="ag-saved">' + D.ic("circle-check") + '<span>' + D.esc(actDoneText(kind, d)) + '</span></div>' +
        (queued ? '<div class="ag-err ag-act-warn">' + D.ic("triangle-alert") + '<span>' + D.esc(t("ib.ag_act_queued")) + '</span></div>' : "") +
        '</div>';
    }
    if (part.state === "dropped") {
      return open + head + '<p class="ag-q">' + D.esc(part.do) + '</p>' +
        '<div class="ag-saved off"><span>' + D.esc(t("ib.ag_act_dropped")) + '</span>' +
        '<button type="button" class="ag-link ag-aundo">' + D.esc(t("ib.ag_undo")) + '</button></div></div>';
    }
    var going = !!(k && s0.running === k);
    var dis = going ? " disabled" : "";
    var words = k && s0.edits && s0.edits[k] != null ? s0.edits[k] : part.do;
    var body = '<textarea class="ag-q ag-edit" rows="2" aria-label="' + D.esc(t("ib.ag_act_edit")) + '"' + dis + '>' + D.esc(words) + '</textarea>';
    if (kind !== "note") {
      var when = k && s0.actWhen[k] != null ? s0.actWhen[k] : whenValue(part.when);
      body += '<label class="ag-when"><span>' + D.esc(t("ib.ag_act_when")) + '</span>' +
        '<input type="datetime-local" class="ag-act-when" value="' + D.esc(when) + '"' + dis + '>' +
        (kind === "task" ? '<small>' + D.esc(t("ib.ag_act_when_now")) + '</small>' : "") + '</label>';
    }
    var label = kind === "note" ? "ib.ag_act_run_note" : kind === "remind" ? "ib.ag_act_run_remind" : "ib.ag_act_run_task";
    if (kind === "task") {
      // Full access is never the default: the agent's pick may come from the customer's words, so a proposed "full"
      // starts at the lightest level, with a note, until the owner picks it (review, 2026-12-13).
      var picked = k && s0.actLevel[k];
      var lv = picked || (part.level && part.level !== "full" ? part.level : "suggest");
      var name = "ag-lv-" + c.id + "-" + mi + "-" + i;
      body += '<fieldset class="ag-scope ag-level"><legend>' + D.esc(t("ib.ag_act_level")) + '</legend>' +
        ACT_LEVELS.map(function (v) {
          return '<label><input type="radio" class="ag-level-r" name="' + name + '" value="' + v + '"' + (v === lv ? " checked" : "") + dis + '>' +
            '<span><b>' + D.esc(levelName(v)) + '</b><small>' + D.esc(t(LV_DESC[v])) + '</small></span></label>';
        }).join("") + '</fieldset>' +
        (!picked && part.level === "full" ? '<p class="ag-act-hint">' + D.esc(t("ib.ag_act_full_hint")) + '</p>' : "");
    }
    return open + head + body +
      '<div class="ag-acts"><button type="button" class="s-btn ag-run"' + (going || !k ? " disabled" : "") + '>' +
        (going ? D.ic("loader", { cls: "ic-spin" }) : D.ic(ACT_ICON[kind] || "list-todo")) + '<span>' + D.esc(t(going ? "ib.ag_act_running" : label)) + '</span></button>' +
      '<button type="button" class="s-btn-ghost ag-adrop"' + dis + '><span>' + D.esc(t("ib.ag_act_drop")) + '</span></button></div></div>';
  }

  function msgHtml(m, mi, c) {
    if (m.role === "user") {
      var sn = m.steer && STEER_KEYS[m.steer.state];
      // Not read by any turn yet: send it now, or take it back (the main chat's two buttons, app.js armSteer).
      var held = m.steer && m.steer.id != null && ["live", "after"].indexOf(m.steer.state) >= 0 && st(c.id).busy && !st(c.id).stopping;
      var off = held && m.steer.busy ? " disabled" : "";
      return '<div class="ag-m me' + (m.steer ? " is-steer" : "") + '">' + filesSentHtml(m.files) +
        (m.text ? '<div class="ag-bub">' + D.esc(m.text) + '</div>' : "") +
        (m.ts ? '<time>' + D.esc(D.time(m.ts)) + '</time>' : "") +
        (sn ? '<div class="ag-steer-note">' + D.esc(t(sn, { err: m.steer.err || "" })) + '</div>' : "") +
        (held ? '<div class="steer-acts" data-steer="' + m.steer.id + '">' +
          '<button type="button" class="steer-btn steer-now" title="' + D.esc(t("app.steer_now_tip")) + '"' + off + '>' +
            D.ic("arrow-up") + '<span>' + D.esc(t("app.steer_now")) + '</span></button>' +
          '<button type="button" class="steer-btn steer-x" title="' + D.esc(t("app.steer_recall")) + '" aria-label="' +
            D.esc(t("app.steer_recall")) + '"' + off + '>' + D.ic("x") + '</button></div>' : "") + '</div>';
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
    p.querySelectorAll(".ag-mic, .ag-plus").forEach(function (b) { b.disabled = off; });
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
    var more = !!s.busy && !s.stopping && (hasDraft(id) || dictOn(id));   // while recording it is "stop and send"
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
    row.hidden = !s.loaded || !!s.reason;
    var mb = row.querySelector(".ag-mmodel"), eb = row.querySelector(".ag-meff");
    mb.hidden = eb.hidden = !m || !m.provider;
    if (row.hidden || mb.hidden) { if (modesOpen && modesOpen.id === id) closeModes(); return; }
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
    try {
      var small = await window.JavisUpload.shrink(a.file, a.name);
      a.name = small.name;
      var f = new FormData();
      f.append("file", small.file, a.name);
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
  // they go as this message, without a new bubble. `spoken`: words heard in a call, which leave what is typed in the
  // box and the files waiting above it where they are.
  async function send(c, text, follow, spoken) {
    var s = st(c.id);
    var words = String(text || "").trim();
    if (s.reason) return;
    if (s.busy && !follow) { steer(c, text, spoken); return; }
    if (s.busy) return;
    var atts = [];
    if (!follow && !spoken) {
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
      if (!spoken) {
        s.typed = ""; s.atts = [];
        var p = pane(c.id), ta = p && p.querySelector(".ib-cin textarea");
        if (ta) { ta.value = ""; growTyping(ta); }
      }
    }
    s.busy = true; s.stage = "read"; s.start = Date.now();
    paintCall();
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
      callAnswer(c.id, null, s.err);
    }
    s.stopping = false;
    paintCall();
    // What was sent in the moment the answer ended reached no turn: it goes now, unless the owner stopped.
    var later = s.later.splice(0);
    if (later.length && b.code === "stopped") later.forEach(function (m) { m.steer.state = "dropped"; });
    paintMsgs(c.id);
    if (later.length && b.code !== "stopped") {
      send(c, later.map(function (m) { return m.steer.body; }).join("\n\n"), later);
    }
  }

  // A message sent while the agent answers: shown at once with its status, then held for the running turn.
  async function steer(c, text, spoken) {
    var s = st(c.id);
    if (s.stopping) return;
    if (!spoken && s.atts.some(function (a) { return a.busy; })) { D.toast(t("ib.ag_att_wait")); return; }
    if (!spoken && s.atts.some(function (a) { return a.err; })) { D.toast(t("ib.ag_att_failed")); return; }
    var atts = spoken ? [] : s.atts.filter(function (a) { return a.path; });
    var words = String(text || "").trim();
    if (!words && !atts.length) return;
    // Files go along as their paths, the way the main chat sends more while it works.
    var body = words + (atts.length ? (words ? "\n\n" : "") + atts.map(function (a) { return "\uD83D\uDCCE " + a.path; }).join("\n") : "");
    var m = { role: "user", text: words, ts: Date.now() / 1000, steer: { state: "sent", body: body },
      files: atts.map(function (a) { return { name: a.name, kind: a.kind, url: a.raw || "" }; }) };
    s.messages.push(m);
    if (!spoken) {
      s.typed = ""; s.atts = [];
      var p = pane(c.id), ta = p && p.querySelector(".ib-cin textarea");
      if (ta) { ta.value = ""; growTyping(ta); }
      paintAtts(c.id);
    }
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

  // The two buttons of a message no turn has read yet. `op`: "recall" takes it off the discussion, "now" cuts the answer
  // in progress short so the next turn starts with it (its stream then says steer_turn). "late": it was just read.
  async function steerAct(c, id, op) {
    var s = st(c.id), m = s.messages.filter(function (x) { return x.steer && x.steer.id === id; })[0];
    if (!m || m.steer.busy) return;
    m.steer.busy = true;
    paintMsgs(c.id);
    var d = null;
    try { d = await (await fetch("/conversations/" + c.id + "/agent-chat/steer/" + id + "/" + op, { method: "POST" })).json(); }
    catch (e) { d = null; }
    m.steer.busy = false;
    var waits = ["live", "after"].indexOf(m.steer.state) >= 0;
    if (d && d.ok) {
      if (op === "recall") { var at = s.messages.indexOf(m); if (at >= 0) s.messages.splice(at, 1); }
      else if (waits) m.steer.state = "now";
    } else if (d && d.code === "late") {
      if (waits) m.steer.state = "read";
      D.toast(t(op === "recall" ? "ib.ag_steer_late" : "ib.ag_steer_now_late"));
    } else D.toast(t("app.steer_act_err"));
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
    callAnswer(s.id, msg);
    var at = s.messages.length;
    for (var i = s.messages.length - 1; i >= 0; i--) {
      var m = s.messages[i];
      if (!m.steer || ["sent", "live", "after", "now"].indexOf(m.steer.state) < 0) break;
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
  async function sendCard(c, mi, pi, text, learn) {
    var s = st(c.id), part = ((s.messages[mi] || {}).parts || [])[pi];
    var words = String(text || "").trim();
    if (!part || !part.key || !words || s.sending) return;
    s.sending = part.key;
    paintMsgs(c.id);
    var d;
    try {
      d = await D.api("/conversations/" + c.id + "/agent-chat/send",
        { method: "POST", body: D.fd({ text: words, key: part.key, learn: learn ? "1" : "" }) });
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
    delete s.noLearn[d.key];
    paintMsgs(c.id);
    var pub = !!(D.isPublic && D.isPublic(D.conv(c.id) || c));
    var said = t(pub ? "ib.ag_sent_pub" : d.tiep_quan ? "ib.ag_sent_took" : "ib.ag_sent");
    if (learn) said += " " + t(d.learned ? "ib.ag_learned" : "ib.ag_not_learned");
    D.toast(said);
    if (D.onSent) D.onSent(c);
  }

  async function ruleAct(c, mi, pi, action, where) {
    if (action === "save" && where === "all" && !window.confirm(t("ib.ag_confirm_all"))) return;
    var s = st(c.id), m = s.messages[mi], part = m && m.parts && m.parts[pi];
    if (!part) return;
    var d;
    try {
      d = await D.api("/conversations/" + c.id + "/agent-chat/rule",
        { method: "POST", body: D.fd({ text: part.text, action: action, where: where || "one" }) });
    } catch (e) { D.toast(t("ib.ag_err", { err: e.message })); return; }
    // The same rule may stand in several answers: every card of it follows.
    s.messages.forEach(function (x) {
      (x.parts || []).forEach(function (q) { if (q.type === "rule" && q.key === d.key) { q.state = d.state; q.where = d.where; } });
    });
    paintMsgs(c.id);
    if (action === "save") D.toast(t(d.where === "one" ? "ib.ag_saved_one" : "ib.ag_saved_all", { name: (s.agent || {}).name || "Agent" }));
    if (where === "one" || action === "undo") D.onProfile(c);
  }

  // An action card's button: what the owner left in the card (words, time, level) runs as the owner's own act. A refusal
  // (it already ran in another tab) reloads the discussion to show the truth.
  async function runAction(c, mi, pi, text, when, level) {
    var s = st(c.id), part = ((s.messages[mi] || {}).parts || [])[pi];
    var words = String(text || "").trim();
    if (!part || !part.key || !words || s.running) return;
    if (part.kind === "remind" && !when) { D.toast(t("ib.ag_act_need_when")); return; }
    s.running = part.key;
    paintMsgs(c.id);
    var d;
    try {
      d = await D.api("/conversations/" + c.id + "/agent-chat/action", { method: "POST", body: D.fd({
        key: part.key, action: "run", kind: part.kind, text: words, title: part.title || "",
        when: part.kind === "note" ? "" : (when || ""), level: part.kind === "task" ? (level || "suggest") : "" }) });
    } catch (e) {
      s.running = "";
      paintMsgs(c.id);
      D.toast(t("ib.ag_act_err", { err: e.message }));
      load(c);
      return;
    }
    s.running = "";
    s.messages.forEach(function (x) {
      (x.parts || []).forEach(function (q) { if (q.type === "action" && q.key === d.key) { q.state = "done"; q.done = d.done; } });
    });
    // A job running now reports back into this discussion: `refresh` reads it again for a while (no push reaches the panel).
    if (part.kind === "task" && d.done && !d.done.due_human && d.done.orchestration === "auto") s.jobWait = Date.now();
    delete s.edits[d.key];
    delete s.actWhen[d.key];
    delete s.actLevel[d.key];
    paintMsgs(c.id);
    D.toast(actDoneText(part.kind, d.done));
    if (part.kind === "note" && D.onProfile) D.onProfile(c);
  }

  async function dropAction(c, mi, pi, undo) {
    var s = st(c.id), part = ((s.messages[mi] || {}).parts || [])[pi];
    if (!part || !part.key) return;
    var d;
    try {
      d = await D.api("/conversations/" + c.id + "/agent-chat/action",
        { method: "POST", body: D.fd({ key: part.key, action: undo ? "undo" : "drop" }) });
    } catch (e) { D.toast(t("ib.ag_act_err", { err: e.message })); return; }
    s.messages.forEach(function (x) {
      (x.parts || []).forEach(function (q) { if (q.type === "action" && q.key === d.key && q.state !== "done") q.state = d.state; });
    });
    paintMsgs(c.id);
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
    // Typing on a phone (2026-12-10): with the keyboard up the panel keeps only the agent's name, the messages and this
    // box (inbox-v5.css `.is-typing`). The flag leaves a moment after the focus does, so the rows that come back never
    // move Send from under the finger that is tapping it.
    ta.addEventListener("focus", function () { clearTimeout(box._typingOff); box.classList.add("is-typing"); });
    ta.addEventListener("blur", function () {
      clearTimeout(box._typingOff);
      box._typingOff = setTimeout(function () { box.classList.remove("is-typing"); }, 300);
    });
    // A picture pasted into the box joins the files, as in the main chat; pasted text stays plain text.
    ta.onpaste = function (e) {
      var items = (e.clipboardData && e.clipboardData.files) || [];
      if (!items.length) return;
      e.preventDefault();
      addFiles(c, items);
    };
    box.querySelector(".ag-send").onclick = function () {
      if (dictOn(c.id)) dict.sendNow();
      else if (st(c.id).busy && !hasDraft(c.id)) stop(c); else send(c, ta.value);
    };
    var plus = box.querySelector(".ag-plus"), plusIn = box.querySelector(".ag-plus-in");
    plus.onclick = function () { plusIn.value = ""; plusIn.click(); };
    plusIn.onchange = function () { addFiles(c, Array.prototype.slice.call(plusIn.files || [])); plusIn.value = ""; };
    box.querySelector(".ag-files").onclick = function (e) {
      var x = e.target && e.target.closest && e.target.closest(".ib-file-x");
      if (x) dropAtt(c, Number(x.getAttribute("data-i")) || 0);
    };
    box.querySelector(".ag-mic").onclick = function () { mic(c); };
    box.querySelector(".ag-mmodel").onclick = function () { openModel(c); };
    box.querySelector(".ag-meff").onclick = function () { openEffort(c); };
    box.querySelector(".ag-call").onclick = function () { if (CALL && CALL.id === c.id) callEnd(); else callStart(c); };
    var msgs = box.querySelector(".ag-msgs");
    // The list follows the newest message when it gets shorter (2026-12-10): the keyboard coming up, the box growing a
    // line. Read at the end means stay at the end; a list scrolled up to read stays where it is, and so does a reply
    // card being edited (Issue 2049 below brings that card into view itself).
    msgs._atEnd = true;
    msgs.addEventListener("click", function (e) {
      var b = e.target && e.target.closest && e.target.closest(".steer-btn");
      if (b && !b.disabled) steerAct(c, Number(b.parentNode.getAttribute("data-steer")), b.classList.contains("steer-now") ? "now" : "recall");
    });
    msgs.addEventListener("scroll", function () {
      msgs._atEnd = msgs.scrollHeight - msgs.scrollTop - msgs.clientHeight < 80;
    }, { passive: true });
    if (window.ResizeObserver) {
      new ResizeObserver(function () {
        var a = document.activeElement;
        if (!msgs._atEnd || (a && a.classList && a.classList.contains("ag-edit") && msgs.contains(a))) return;
        msgs.scrollTop = msgs.scrollHeight;
      }).observe(msgs);
    }
    // Issue 2049: once the phone keyboard is up, bring the edited draft's buttons into view (Send, Copy).
    msgs.addEventListener("focusin", function (e) {
      var ed = e.target;
      if (!ed || !ed.classList || !ed.classList.contains("ag-edit")) return;
      setTimeout(function () {
        var card = ed.closest && ed.closest(".ag-card");
        var acts = card && card.querySelector(".ag-sendc, .ag-copy, .ag-run");
        try { (acts || ed).scrollIntoView({ block: "nearest" }); } catch (err) { /* old browser */ }
      }, 350);
    });
    // What the owner types in a reply card is kept per card, so a redraw (a new answer, a reload) never loses it.
    msgs.oninput = function (e) {
      var ed = e.target;
      if (ed && ed.classList && ed.classList.contains("ag-act-when")) { actField(ed, "actWhen", ed.value); return; }
      if (!ed || !ed.classList || !ed.classList.contains("ag-edit")) return;
      var card = ed.closest(".ag-card");
      var part = card && ((st(c.id).messages[Number(card.getAttribute("data-mi"))] || {}).parts || [])[Number(card.getAttribute("data-pi"))];
      if (part && part.key) st(c.id).edits[part.key] = ed.value;
      grow(ed);
    };
    // A reply card's "Bot học câu này": the choice is kept per card, so a redraw never ticks it again.
    // An action card's time and level are kept per card too.
    function actField(input, key, value) {
      var card = input.closest(".ag-card");
      var part = card && ((st(c.id).messages[Number(card.getAttribute("data-mi"))] || {}).parts || [])[Number(card.getAttribute("data-pi"))];
      if (part && part.key) st(c.id)[key][part.key] = value;
    }
    msgs.onchange = function (e) {
      var box = e.target;
      if (box && box.classList && box.classList.contains("ag-act-when")) { actField(box, "actWhen", box.value); return; }
      if (box && box.classList && box.classList.contains("ag-level-r")) { actField(box, "actLevel", box.value); return; }
      if (!box || !box.classList || !box.classList.contains("ag-learn-c")) return;
      var card = box.closest(".ag-card");
      var part = card && ((st(c.id).messages[Number(card.getAttribute("data-mi"))] || {}).parts || [])[Number(card.getAttribute("data-pi"))];
      if (!part || !part.key) return;
      if (box.checked) delete st(c.id).noLearn[part.key];
      else st(c.id).noLearn[part.key] = true;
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
      var lc = card.querySelector(".ag-learn-c");
      if (b.classList.contains("ag-sendc")) sendCard(c, mi, pi, words, !!(lc && lc.checked));
      else if (b.classList.contains("ag-copy")) copy(words);
      else if (b.classList.contains("ag-save")) {
        var pick = card.querySelector("input[type=radio]:checked");
        ruleAct(c, mi, pi, "save", pick ? pick.value : "one");
      } else if (b.classList.contains("ag-drop")) ruleAct(c, mi, pi, "drop");
      else if (b.classList.contains("ag-undo")) ruleAct(c, mi, pi, "undo");
      else if (b.classList.contains("ag-run")) {
        var wi = card.querySelector(".ag-act-when"), lr = card.querySelector(".ag-level-r:checked");
        runAction(c, mi, pi, words, wi ? wi.value : "", lr ? lr.value : "");
      } else if (b.classList.contains("ag-adrop")) dropAction(c, mi, pi, false);
      else if (b.classList.contains("ag-aundo")) dropAction(c, mi, pi, true);
    };
    if (dict) dict.redraw();     // opened again while its words are still being written
  }

  // ---------------------------------------------------------------- a call with the agent
  // Owner, 2026-12-06: "thiếu cả nút call để nói chuyện live". Hands-free, as the main chat's basic call: the panel
  // listens (voice.js, the owner's language, voice and ear from the main chat's settings), a finished sentence is sent
  // as a message, the answer is read aloud, then it listens again. While the agent works it keeps listening, and what
  // is said then reaches the work in progress (send more). One call at a time, and never beside the main chat's call:
  // starting one ends the other. Leaving the chat, or the panel, hangs up.
  var CALL = null;           // {id, v, state: "listening" | "thinking" | "speaking", muted, start, heard, timer}
  function callConv(id) { return (D && D.conv && D.conv(id)) || { id: id }; }
  // The main chat's call shows on its mic button (composer-dictate.js reads it the same way). app.js is left alone: it
  // loads when the app opens, and that code may only shrink (test_startup_bundle_single_page.js).
  function mainCallBtn() {
    var b = document.getElementById("voiceBtn");
    return b && (b.classList.contains("handsfree") || b.classList.contains("in-call")) ? b : null;
  }

  function callStart(c) {
    var s = st(c.id);
    if (s.reason) return;
    if (CALL) callEnd();
    closeModes();
    if (typeof window.JavisVoice !== "function" && typeof JavisVoice !== "function") { D.toast(t("ib.ag_call_unsupported")); return; }
    var Voice = window.JavisVoice || JavisVoice;
    // One mic at a time: a call in the main chat hangs up first, as a tap on its mic button does. This call hears and
    // speaks with the owner's own voice settings, read off the main chat's voice (app.js JavisVoiceMode.voice).
    var main = mainCallBtn(), set = {};
    if (main) { try { main.click(); } catch (e) { /* ignore */ } }
    try { set = (window.JavisVoiceMode && window.JavisVoiceMode.voice) || {}; } catch (e) { set = {}; }
    if (dict) dict.drop();
    var me = { id: c.id, state: "listening", muted: false, start: Date.now(), heard: "" };
    var v = new Voice({
      lang: set.lang || "vi-VN",
      onInterim: function (text) { if (CALL !== me) return; me.heard = String(text || ""); paintHeard(); },
      onTranscript: function (text) {
        if (CALL !== me) return;
        var words = String(text || "").trim();
        me.heard = ""; paintHeard();
        if (!words) return;
        if (!st(me.id).busy) me.state = "thinking";
        paintCall();
        send(callConv(me.id), words, null, true);
      },
      onEnd: function () { if (CALL === me) listenSoon(me); },
      onError: function (err) {
        if (CALL !== me) return;
        if (v.micHong && v.micHong()) { D.toast(t("ib.ag_call_mic")); callEnd(); return; }
        listenSoon(me, 600);
      },
      onSpeakStart: function () { if (CALL === me) { me.state = "speaking"; paintCall(); } },
      onSpeakEnd: function () {
        if (CALL !== me) return;
        me.state = st(me.id).busy ? "thinking" : "listening";
        paintCall();
        listenSoon(me, 250);
      }
    });
    if (!v.isSupported() || !v.recognition) { D.toast(t("ib.ag_call_unsupported")); return; }
    try {
      if (set.ttsVoice) v.setVoice(set.ttsVoice);
      if (set.ttsRate) v.setRate(set.ttsRate);
      v.setRecognitionLang(set.langAuto ? "auto" : (set.lang || "vi-VN"));
      // The ear of the agent's own model hears, as a call in that partner's chat does (voice.js sttSession).
      v.sttUpload = !!set.sttUpload;
      v.sttSession = function () { return st(me.id).sid || ""; };
    } catch (e) { /* the defaults */ }
    v.ttsEnabled = true;
    me.v = v;
    CALL = me;
    // Keep the screen awake: a phone that locks cuts the mic (the main chat's call does the same).
    try { if (window.JavisScreenAwake) window.JavisScreenAwake.hold(); } catch (e) { /* ignore */ }
    me.timer = setInterval(function () {
      if (CALL !== me) return;
      // The panel or the chat was left (two ticks in a row, so a redraw of the panel never hangs up).
      me.gone = pane(me.id) ? 0 : (me.gone || 0) + 1;
      if (me.gone >= 2) { callEnd(); return; }
      paintClock();
    }, 1000);
    paintCall();
    v.startListening(false);        // inside the tap: an iPhone lets the mic and the speaker start only here
  }

  // Listen again unless something else holds the turn: the agent speaking, the mic muted, a run still open.
  function listenSoon(me, ms) {
    setTimeout(function () {
      if (CALL !== me || me.muted || me.state === "speaking") return;
      var v = me.v;
      if (v.isSpeaking && v.isSpeaking()) return;
      if (!v.isListening) v.startListening(true, true);
    }, ms || 300);
  }

  function callEnd() {
    var me = CALL;
    if (!me) return;
    CALL = null;
    clearInterval(me.timer);
    try { me.v.handsFree = false; me.v.cancelListening(); me.v.stopSpeaking(); } catch (e) { /* ignore */ }
    try { if (window.JavisScreenAwake) window.JavisScreenAwake.release(); } catch (e) { /* ignore */ }
    paintCall(me.id);
  }

  // "Interrupt": the agent stops reading and the panel listens at once.
  function callCut() {
    var me = CALL;
    if (!me) return;
    try { me.v.stopSpeaking(); } catch (e) { /* ignore */ }
    me.state = st(me.id).busy ? "thinking" : "listening";
    paintCall();
    listenSoon(me, 50);
  }

  function callMute(want) {
    var me = CALL;
    if (!me) return;
    me.muted = !!want;
    me.v.muted = me.muted;
    if (me.muted) { try { me.v.cancelListening(); } catch (e) { /* ignore */ } me.heard = ""; }
    else listenSoon(me, 50);
    paintCall();
  }

  // What the agent answered, read aloud while a call is on: its words, then each message it proposes for the customer
  // and each rule, said as such. `err`: the turn failed, which is said too, so the owner is not left waiting.
  function callAnswer(id, msg, err) {
    var me = CALL;
    if (!me || me.id !== id) return;
    var say = err ? t("ib.ag_call_err", { err: err }) : spokenOf(msg);
    if (!say) { me.state = st(id).busy ? "thinking" : "listening"; paintCall(); return; }
    try { me.v.cancelListening(); } catch (e) { /* ignore */ }
    me.heard = "";
    me.state = "speaking";
    paintCall();
    me.v.enqueueSpeak(say, { force: true });
  }
  function spokenOf(msg) {
    if (!msg) return "";
    var parts = msg.parts && msg.parts.length ? msg.parts : [{ type: "text", text: msg.text }];
    return parts.map(function (p) {
      if (p.type === "action") return p.state === "new" ? t("ib.ag_call_action") + " " + String(p.title || p.do || "").trim() : "";
      var words = String(p.text || "").trim();
      if (!words) return "";
      if (p.type === "reply") return t("ib.ag_call_reply") + " " + words;
      if (p.type === "rule") return t("ib.ag_call_rule") + " " + words;
      return words;
    }).filter(Boolean).join("\n\n");
  }

  function callClock(me) {
    var sec = Math.max(0, Math.floor((Date.now() - me.start) / 1000)), m = Math.floor(sec / 60), x = sec % 60;
    return (m < 10 ? "0" : "") + m + ":" + (x < 10 ? "0" : "") + x;
  }
  function paintClock() {
    var me = CALL, p = me && pane(me.id), el = p && p.querySelector(".ag-callbar .call-clock");
    if (el) el.textContent = callClock(me);
  }
  function paintHeard() {
    var me = CALL, p = me && pane(me.id), el = p && p.querySelector(".ag-call-heard");
    if (!el) return;
    el.hidden = !me.heard;
    el.textContent = me.heard;
  }
  // The call bar of the pane in front (`id`: a pane whose call just ended, to clear it).
  function paintCall(id) {
    var me = CALL, h = el();
    if (!h) return;
    h.querySelectorAll(".ag-pane").forEach(function (p) {
      var on = !!me && String(me.id) === p.getAttribute("data-conv");
      var bar = p.querySelector(".ag-callbar"), btn = p.querySelector(".ag-call"), heard = p.querySelector(".ag-call-heard");
      // During the call its bar above the box carries Hang up; the chip steps aside rather than repeat it.
      if (btn) btn.hidden = on;
      if (heard && !on) { heard.hidden = true; heard.textContent = ""; }
      if (!bar) return;
      bar.hidden = !on;
      if (!on) { bar.innerHTML = ""; return; }
      var busy = st(me.id).busy;
      var shown = me.muted ? "muted" : me.state === "speaking" ? "speaking" : busy || me.state === "thinking" ? "working" : "listening";
      var words = shown === "muted" ? t("call.muted") : shown === "speaking" ? t("ib.ag_call_speaking")
        : shown === "working" ? t("ib.ag_call_thinking") : t("call.listening");
      bar.dataset.state = shown;
      bar.setAttribute("role", "status");
      bar.innerHTML = '<span class="call-dot"></span><span class="call-state">' + D.esc(words) + '</span>' +
        '<span class="call-clock">' + callClock(me) + '</span>' +
        (shown === "speaking" ? '<button type="button" class="call-btn call-cut">' + D.esc(t("ib.ag_call_cut")) + '</button>' : "") +
        '<button type="button" class="call-btn call-mute" aria-pressed="' + (me.muted ? "true" : "false") + '">' +
          D.esc(t(me.muted ? "call.unmute" : "call.mute")) + '</button>' +
        '<button type="button" class="call-btn call-hangup">' + D.esc(t("call.hangup")) + '</button>';
      var cut = bar.querySelector(".call-cut");
      if (cut) cut.onclick = function () { callCut(); };
      bar.querySelector(".call-mute").onclick = function () { callMute(!me.muted); };
      bar.querySelector(".call-hangup").onclick = function () { callEnd(); };
    });
    if (me) paintHeard();
  }
  // The main chat starts its own call with a tap on its mic button (or a click from code, as the incoming call card
  // does): this one ends first, in the capture phase, so its mic is closed before that call opens one.
  document.addEventListener("click", function (e) {
    if (CALL && e.target && e.target.closest && e.target.closest("#voiceBtn")) callEnd();
  }, true);

  // The mic: the same bar as the main chat (composer-dictate.js). The words belong to the discussion they were said in
  // (`key` is its chat's id): with its panel closed or another chat open they wait in that discussion's draft.
  var dict = null, dictFor = 0;
  function dictOn(id) { return !!(dict && dict.on(id)); }
  function mic(c) {
    var C = window.JavisComposerDictate;
    if (!C) { D.toast(t("dict.unsupported")); return; }
    var row = function (id) { var p = pane(id); return p && p.querySelector(".ib-cin"); };
    var box = function (id) { var r = row(id); return r && r.querySelector("textarea"); };
    dict = dict || C.attach({
      key: function () { return dictFor; },
      host: row, input: box,
      sendBtn: ".ag-send", mic: ".ag-mic",
      send: function (id) { var cv = D.conv(id), b = box(id); if (!cv || !b) return false; send(cv, b.value); },
      note: function (key) { D.toast(t(key)); },
      busy: function () { return CALL ? "ib.ag_call_busy_mic" : ""; },
      // The vendor this discussion runs on now (its own pick, else its agent's) hears and rewrites, as in the main chat.
      session: function () {
        var m = st(dictFor).mode;
        return m && m.provider ? "on:" + m.provider : "";
      },
      context: function () {
        var W = window.JavisDictate, p = pane(dictFor), m = p && p.querySelector(".ag-msgs");
        return W && W.recentMessages && m ? W.recentMessages(m, ".ag-bub, .ag-text", 4) : [];
      },
      keep: function (text, id) { st(id).typed = text; },
      changed: function (id) { paintSend(id); }
    });
    if (!dict.on()) dictFor = c.id;
    dict.toggle();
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
    var p = pane(c.id), s = st(c.id);
    if (p && s.loaded) paintHead(c);
    // A job handed over from a card answers into this discussion, and no push reaches the panel: while one may still be
    // running (30 minutes) the discussion is read again every 20 seconds or so, never while the agent answers, a card
    // runs or the owner is editing a card.
    if (!p || !s.jobWait || Date.now() - s.jobWait > 1800000 || Date.now() - (s.jobPoll || 0) < 20000) return;
    if (s.busy || s.sending || s.loading || s.running) return;
    var a = document.activeElement;
    if (a && p.contains(a) && a.closest && a.closest(".ag-card")) return;
    s.jobPoll = Date.now();
    load(c);
  }

  window.JavisInboxAgent = { mount: mount, refresh: refresh, has: function (id) { return !!pane(id); },
    // for tests
    _state: function (id) { return st(id); }, _call: function () { return CALL; }, _spokenOf: spokenOf };
})();
