/* member-brain.js - the Settings page of an account that runs a brain (2026-12-30).

   The owner's own pages (Chatbot, Channels, Apps, Settings) stay the owner's: they read and change the whole install.
   This page holds what belongs to ONE brain the account runs, on routes of its own (server/routes/brain_admin.py):
   - "Chatbot": the bots of the brain, made, changed, tried, switched and deleted here. One the owner raised to a level
     that acts, or put on an account of its own, is shown with a lock and cannot be opened.
   - "Kênh": the bot accounts of the brain. A token is pasted once and never shown again.
   - "Ứng dụng": the connections made for this brain only; the shared ones are the owner's and are not listed.
   - "Bộ não": the brain's name, and whether Javis keeps new memories in it.

   Several brains: one picker at the top. The menu shows the page only while GET /me/brain/managed names a brain
   (console.js loadMemberPages); every route asks the server again, so a right taken back only leaves a page that says so.
   Lazy group "memberbrain". The pure helpers are tested in node (tests/js/test_member_brain.js). No em dash here. */
(function (root) {
  "use strict";

  var TABS = [["bots", "headset"], ["channels", "send"], ["apps", "layout-grid"], ["brain", "brain"]];

  // Pure helpers --------------------------------------------------------------------------------------------------

  // The brain to show: the one asked for while the account still runs it, else its first.
  function pickBrain(brains, want) {
    var list = brains || [];
    return list.filter(function (b) { return b.path === want; })[0] || list[0] || null;
  }
  // The state of a bot row: [word, look].
  function stateOf(bot) {
    var s = (bot && bot.state) || "off";
    if (s === "error" || (bot && bot.failed)) return ["error", "bad"];
    if (s === "asleep") return ["asleep", ""];
    if (!bot || !bot.enabled) return ["off", ""];
    if (bot.last_failed) return ["failed", "bad"];
    return s === "running" ? ["on", "ok"] : ["starting", ""];
  }
  // The bot accounts a form offers: free ones and this bot's own; one another bot serves is shown but closed.
  function accountChoices(accounts, bot) {
    var mine = ((bot && bot.accounts) || []).map(function (a) { return a.id; });
    return (accounts || []).map(function (a) {
      var on = mine.indexOf(a.id) >= 0;
      return { id: a.id, name: a.label || a.external_id || a.id, channel: a.channel_label || a.channel, on: on,
        off: !on && !!a.taken };
    });
  }
  // The daily hours as the form holds them. A bot on a different window per day keeps it: the form does not touch it.
  function hoursOf(bot) {
    var h = (bot && bot.gio_truc) || {};
    return { from: h.tu || "", to: h.den || "", weekly: !!h.week };
  }
  // What a save sends: every field of the form, the hours only when they were changed. `f` is the form's state.
  function botBody(f, bot) {
    var body = { name: String(f.name || "").trim(), agent_slug: f.agent_slug || "", muc_quyen: f.level || "suggest",
      account_ids: f.account_ids || [], audience: f.audience || "nhom", reply_when: f.reply_when || "mention",
      groups: f.groups || [], people: f.people || [] };
    if (body.audience === "all") body.confirm_all = !!f.confirm_all;
    var was = hoursOf(bot);
    if (!was.weekly && (was.from !== (f.from || "") || was.to !== (f.to || ""))) {
      var h = {}, old = (bot && bot.gio_truc) || {};
      for (var k in old) if (k !== "tu" && k !== "den") h[k] = old[k];
      if (f.from || f.to) { h.tu = f.from || ""; h.den = f.to || ""; }
      body.gio_truc = h;
    }
    return body;
  }
  // What is missing before a bot can be saved: the key of the sentence, "" when nothing is.
  function botMissing(f, bot) {
    if (!String(f.name || "").trim()) return "mbr.need_name";
    if (!f.agent_slug) return "mbr.need_partner";
    if (f.audience === "all" && !f.confirm_all && !(bot && bot.audience === "all")) return "mbr.need_all";
    if (!!f.from !== !!f.to) return "cb.gio_thieu";
    return "";
  }

  var api = { TABS: TABS, pickBrain: pickBrain, stateOf: stateOf, accountChoices: accountChoices, hoursOf: hoursOf,
    botBody: botBody, botMissing: botMissing };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  // Page ----------------------------------------------------------------------------------------------------------

  function t(k, o) { return root.t ? root.t(k, o) : k; }
  // A word whose key ends in an id: the tab, the state, the level.
  function word(prefix, id) { return t(prefix + id); }
  function ic(name) { try { return root.ic ? root.ic(name) : ""; } catch (e) { return ""; } }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function toast(msg, bad) { try { if (root.JavisToast) root.JavisToast(msg, bad); } catch (e) {} }
  function infoBtn() { var J = root.JavisInfo; return J && J.btn ? J.btn(t("info.more")) : ""; }
  function infoBody(text) { var J = root.JavisInfo; return J && J.body ? J.body(esc(text)) : ""; }
  async function call(url, body) {
    try {
      var r = await fetch(url, body ? { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { credentials: "same-origin" });
      var d = await r.json().catch(function () { return {}; });
      return { ok: r.ok && !!d && d.ok !== false, status: r.status, data: d || {} };
    } catch (e) { return { ok: false, status: 0, data: {} }; }
  }
  function when(ts) {
    try { return new Date(Number(ts) * 1000).toLocaleString([], { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }); }
    catch (e) { return ""; }
  }

  // The page on screen: the brains, the open brain and tab, what each tab read, the open box ({kind, ...}) over a list.
  var P = null, _tab = "bots", _brain = "";

  function alive(p) { return P === p && p.host && document.body.contains(p.host); }
  function q(url) { return url + (url.indexOf("?") < 0 ? "?" : "&") + "brain=" + encodeURIComponent(P.brain.path); }

  async function render(host) {
    var p = P = { host: host, brains: null, brain: null, data: {}, box: null, busy: "", err: "" };
    host.innerHTML = '<div class="ma-page mbr"><p class="ma-muted">' + esc(t("common.loading")) + "</p></div>";
    var r = await call("/me/brain/managed");
    if (!alive(p)) return;
    p.brains = r.ok ? r.data.brains || [] : [];
    p.brain = pickBrain(p.brains, _brain);
    p.err = r.ok ? "" : r.data.error || t("mbr.err");
    draw();
    if (p.brain) load();
  }

  var READ = { bots: "/me/brain/bots", channels: "/me/brain/channels", apps: "/me/brain/connections", brain: "/me/brain/settings" };
  async function load(tab) {
    var p = P, want = tab || _tab, brain = p.brain.path;
    var r = await call(q(READ[want]));
    if (!alive(p) || p.brain.path !== brain) return;
    p.data[want] = r.ok ? r.data : { error: r.data.error || t("mbr.err") };
    // A form keeps what is typed while the list under it is read again.
    if (want === _tab && !p.box) draw();
  }

  function field(id, label, input, info) {
    return '<div class="mbr-f"><div class="mbr-lb"><label for="' + id + '">' + esc(label) + "</label>" +
      (info ? infoBtn() : "") + "</div>" + (info ? infoBody(info) : "") + input + "</div>";
  }
  function text(id, value, attrs) {
    return '<input class="mbr-in" id="' + id + '" value="' + esc(value) + '" ' + (attrs || "") + ">";
  }
  // One of a few choices, each a full-width row: [[value, title, line], ...].
  function radios(name, value, list) {
    return '<div class="mbr-rs">' + list.map(function (x) {
      return '<label class="mbr-r"><input type="radio" name="' + name + '" value="' + esc(x[0]) + '"' +
        (x[0] === value ? " checked" : "") + "><span><b>" + esc(x[1]) + "</b>" +
        (x[2] ? "<small>" + esc(x[2]) + "</small>" : "") + "</span></label>";
    }).join("") + "</div>";
  }
  function select(id, value, list) {
    return '<select class="mbr-in" id="' + id + '">' + list.map(function (x) {
      return '<option value="' + esc(x[0]) + '"' + (x[0] === value ? " selected" : "") + ">" + esc(x[1]) + "</option>";
    }).join("") + "</select>";
  }
  function btn(act, icon, key, look, more) {
    return '<button type="button" class="ma-btn ' + (look || "ghost") + '" data-act="' + act + '"' + (more || "") +
      (P.busy ? " disabled" : "") + ">" + ic(icon) + "<span>" + esc(t(key)) + "</span></button>";
  }
  function head(icon, title, back) {
    return '<div class="ma-card-h">' + (back ? '<button type="button" class="mb-x mbr-back" data-act="close" aria-label="' +
      esc(t("mbr.back")) + '">' + ic("arrow-left") + "</button>" : ic(icon)) + '<div class="ma-nm">' + esc(title) + "</div></div>";
  }
  function sw(act, id, on, label) {
    return '<button type="button" class="mb-sw" role="switch" aria-checked="' + !!on + '" aria-label="' + esc(label) +
      '" data-act="' + act + '" data-id="' + esc(id) + '"' + (P.busy ? " disabled" : "") + "><span></span></button>";
  }
  function chip(word, look) { return '<span class="mbr-chip ' + (look || "") + '">' + esc(word) + "</span>"; }
  // Deleting asks once, in place.
  function ask(id, key) {
    var on = P.box && P.box.ask;
    return on ? '<div class="ma-pair mbr-ask">' + btn("noask", "x", "mbr.keep") + btn("delete", "trash-2", key, "dan", ' data-id="' + esc(id) + '"') + "</div>"
      : btn("ask", "trash-2", key, "dan");
  }

  function draw() {
    var p = P;
    if (!p || !p.host) return;
    if (!p.brain) {
      p.host.innerHTML = '<div class="ma-page mbr"><section class="ma-card"><p class="ma-muted">' + esc(p.err || t("mbr.none")) +
        "</p></section></div>";
      return;
    }
    var many = p.brains.length > 1;
    p.host.innerHTML = '<div class="ma-page mbr">' +
      '<div class="mbr-top">' + ic("brain") + (many
        ? '<select class="mbr-in" data-brain="1" aria-label="' + esc(t("mbr.pick")) + '">' + p.brains.map(function (b) {
          return '<option value="' + esc(b.path) + '"' + (b === p.brain ? " selected" : "") + ">" + esc(b.name) + "</option>";
        }).join("") + "</select>" : "<b>" + esc(p.brain.name) + "</b>") + "</div>" +
      '<div class="mbr-tabs" role="tablist">' + TABS.map(function (x) {
        return '<button type="button" role="tab" aria-selected="' + (x[0] === _tab) + '" class="mbr-tab" data-act="tab" data-id="' +
          x[0] + '">' + ic(x[1]) + "<span>" + esc(word("mbr.tab_", x[0])) + "</span></button>";
      }).join("") + "</div>" + body() + "</div>";
  }
  function body() {
    var d = P.data[_tab];
    if (!d) return '<section class="ma-card"><p class="ma-muted">' + esc(t("common.loading")) + "</p></section>";
    if (d.error) return '<section class="ma-card"><p class="ma-muted">' + esc(d.error) + "</p></section>";
    if (P.box) return BOXES[P.box.kind](P.box, d);
    return { bots: botsTab, channels: channelsTab, apps: appsTab, brain: brainTab }[_tab](d);
  }
  function list(icon, key, rows, empty, add) {
    return '<section class="ma-card mb-card mbr-card">' + head(icon, t(key)) + (rows.length
      ? '<div class="ma-rows">' + rows.join("") + "</div>" : '<p class="ma-muted mb-empty">' + esc(t(empty)) + "</p>") + add + "</section>";
  }

  // ---- chatbots ----
  function botsTab(d) {
    return list("headset", "mbr.bots", d.bots.map(function (b) {
      var st = stateOf(b);
      var tx = '<div class="ma-tx"><b>' + esc(b.name) + "</b><small>" + esc(b.agent_missing ? t("mbr.partner_gone") : b.agent_name || "") + "</small>" +
        (b.kept ? '<small class="mbr-lock">' + ic("lock") + " " + esc(t("mbr.kept")) + "</small>" : chip(word("mbr.st_", st[0]), st[1]) +
          (b.waiting && b.waiting.length ? chip(t("mbr.waiting", { n: b.waiting.length }), "warn") : "")) + "</div>";
      if (b.kept) return '<div class="ma-row mb-row"><span class="mb-ic">' + ic("headset") + "</span>" + tx + "</div>";
      return '<div class="ma-row mb-row"><button type="button" class="mbr-open" data-act="bot" data-id="' + esc(b.id) + '"><span class="mb-ic">' +
        ic("headset") + "</span>" + tx + ic("chevron-right") + "</button>" + sw("switch", b.id, b.enabled, t(b.enabled ? "mag.bot_off" : "mag.bot_on")) + "</div>";
    }), "mbr.no_bots", d.partners.length ? btn("bot", "plus", "mbr.add_bot", "pri")
      : '<p class="ma-why">' + ic("bot") + " " + esc(t("mbr.no_partners")) + "</p>");
  }
  function startBot(bot) {
    var h = hoursOf(bot), b = bot || {};
    return { name: b.name || "", agent_slug: b.agent_slug || "", level: b.muc_quyen || "suggest",
      account_ids: (b.accounts || []).map(function (a) { return a.id; }), audience: b.audience || "nhom",
      reply_when: b.reply_when || "mention", groups: (b.groups || []).slice(), people: (b.people || []).slice(),
      confirm_all: b.audience === "all", from: h.from, to: h.to };
  }
  function readBot() {
    var h = P.host, f = P.box.form;
    function val(id) { var e = h.querySelector("#" + id); return e ? e.value : ""; }
    function pick(n, was) { var e = h.querySelector('input[name="' + n + '"]:checked'); return e ? e.value : was; }
    function ticked(n) { return Array.prototype.map.call(h.querySelectorAll('input[name="' + n + '"]:checked'), function (e) { return e.value; }); }
    if (!h.querySelector("#mbrName")) return f;
    f.name = val("mbrName"); f.agent_slug = val("mbrPartner"); f.level = pick("mbrLevel", f.level);
    f.audience = pick("mbrWho", f.audience); f.reply_when = val("mbrWhen") || f.reply_when;
    f.account_ids = ticked("mbrAcc");
    var all = h.querySelector("#mbrAll");
    if (all) f.confirm_all = all.checked;
    if (h.querySelector("#mbrFrom")) { f.from = val("mbrFrom"); f.to = val("mbrTo"); }
    // A chat that is not on the list drawn (an old one) keeps its tick.
    ["groups", "people"].forEach(function (k) {
      var shown = Array.prototype.map.call(h.querySelectorAll('input[name="mbr_' + k + '"]'), function (e) { return e.value; });
      if (shown.length) f[k] = f[k].filter(function (x) { return shown.indexOf(x) < 0; }).concat(ticked("mbr_" + k));
    });
    return f;
  }
  function chatsBox(kind, box, f) {
    var chosen = f[kind], group = kind === "groups", rows = (box.chats || []).filter(function (c) { return c.group === group; });
    chosen.forEach(function (id) {
      if (!rows.some(function (c) { return c.id === id; })) rows.push({ id: id, name: (box.names || {})[id] || id });
    });
    var inside = !box.bot ? t("mbr.chats_later") : !box.chats ? t("common.loading") : rows.length ? "" : t("mbr.chats_none");
    return '<div class="mbr-f"><div class="mbr-lb">' + esc(t(group ? "cb2.pk_nhom" : "cb2.pk_nguoi")) + "</div>" + (inside
      ? '<p class="ma-muted">' + esc(inside) + "</p>" : '<div class="mbr-rs">' + rows.map(function (c) {
        return '<label class="mbr-r"><input type="checkbox" name="mbr_' + kind + '" value="' + esc(c.id) + '"' +
          (chosen.indexOf(c.id) >= 0 ? " checked" : "") + "><span><b>" + esc(c.name || c.id) + "</b>" +
          (c.waiting ? "<small>" + esc(t("cb2.pk_cho")) + "</small>" : "") + "</span></label>";
      }).join("") + "</div>") + "</div>";
  }
  function botBox(box, d) {
    var b = box.bot, f = box.form, acc = accountChoices(d.accounts, b);
    var partners = d.partners.map(function (a) { return [a.slug, a.name]; });
    if (f.agent_slug && !partners.some(function (x) { return x[0] === f.agent_slug; })) partners.unshift([f.agent_slug, (b && b.agent_name) || f.agent_slug]);
    if (!f.agent_slug) partners.unshift(["", t("mbr.choose")]);
    return '<section class="ma-card mbr-card">' + head("headset", b ? b.name : t("mbr.add_bot"), true) +
      (b ? '<div class="ma-pair mbr-acts">' + btn("try", "play", "mbr.try") + btn("log", "history", "mbr.log") + "</div>" : "") +
      field("mbrName", t("mbr.name"), text("mbrName", f.name, 'maxlength="60" autocomplete="off"')) +
      field("mbrPartner", t("cb2.s_ai"), select("mbrPartner", f.agent_slug, partners), t("mbr.partner_info")) +
      '<div class="mbr-f"><div class="mbr-lb">' + esc(t("mbr.accounts")) + "</div>" + (acc.length ? '<div class="mbr-rs">' + acc.map(function (a) {
        return '<label class="mbr-r' + (a.off ? " off" : "") + '"><input type="checkbox" name="mbrAcc" value="' + esc(a.id) + '"' +
          (f.account_ids.indexOf(a.id) >= 0 ? " checked" : "") + (a.off ? " disabled" : "") + "><span><b>" + esc(a.name) + "</b><small>" +
          esc(a.off ? t("mbr.acc_taken") : a.channel) + "</small></span></label>";
      }).join("") + "</div>" : '<p class="ma-muted">' + esc(t("mbr.no_accounts")) + "</p>") + "</div>" +
      '<div class="mbr-f"><div class="mbr-lb">' + esc(t("cb2.s_quyen")) + "</div>" + radios("mbrLevel", f.level, d.levels.map(function (x) {
        return [x.id, x.label, word("mbr.level_", x.id)];
      })) + "</div>" +
      '<div class="mbr-f"><div class="mbr-lb">' + esc(t("cb2.s_doituong")) + "</div>" + radios("mbrWho", f.audience, [
        ["nhom", t("cb2.aud_nhom_t")], ["chon", t("cb2.aud_chon_t")], ["all", t("cb2.aud_all_t")]]) + "</div>" +
      (f.audience === "all" ? '<label class="mbr-r"><input type="checkbox" id="mbrAll"' + (f.confirm_all ? " checked" : "") + "><span>" +
        esc(t("mbr.all_ack")) + "</span></label>" : chatsBox("groups", box, f) + (f.audience === "chon" ? chatsBox("people", box, f) : "")) +
      field("mbrWhen", t("cb2.rw_lb"), select("mbrWhen", f.reply_when, [["mention", t("cb2.rw_mention")], ["auto", t("cb2.rw_auto")],
        ["always", t("cb2.rw_always")]])) +
      (hoursOf(b).weekly ? '<p class="ma-muted">' + esc(t("mbr.hours_week")) + "</p>"
        : '<div class="mbr-f"><div class="mbr-lb">' + esc(t("cb.s_gio_truc")) + infoBtn() + "</div>" + infoBody(t("mbr.hours_info")) +
          '<div class="mbr-hours">' + '<input class="mbr-in" type="time" id="mbrFrom" aria-label="' + esc(t("cb.gio_tu")) + '" value="' + esc(f.from) + '">' +
          "<span>" + esc(t("cb.gio_den").toLowerCase()) + '</span><input class="mbr-in" type="time" id="mbrTo" aria-label="' + esc(t("cb.gio_den")) +
          '" value="' + esc(f.to) + '"></div></div>') +
      '<p class="mi-err mbr-err" role="alert"' + (box.err ? "" : " hidden") + ">" + esc(box.err || "") + "</p>" +
      btn("save", "check", "mbr.save", "pri") + (b ? ask(b.id, "mbr.del_bot") : "") + "</section>";
  }
  async function readChats() {
    var p = P, box = p.box;
    var r = await call("/me/brain/bots/" + encodeURIComponent(box.bot.id) + "/chats");
    if (!alive(p) || p.box !== box) return;
    readBot();
    box.chats = r.ok ? r.data.chats || [] : []; box.names = r.data.names || {};
    draw();
  }
  function tryBox(box) {
    var r = box.result;
    return '<section class="ma-card mbr-card">' + head("play", t("mbr.try"), true) +
      '<p class="ma-muted">' + esc(t("mbr.try_note")) + "</p>" +
      field("mbrText", t("mbr.try_text"), '<textarea class="mbr-in" id="mbrText" rows="3" maxlength="2000">' + esc(box.text || "") + "</textarea>") +
      '<label class="mbr-r"><input type="checkbox" id="mbrGroup"' + (box.group ? " checked" : "") + "><span>" + esc(t("mbr.try_group")) + "</span></label>" +
      btn("dotry", "play", P.busy ? "mbr.trying" : "mbr.try", "pri") +
      (r ? '<div class="mbr-ans' + (r.bad ? " bad" : "") + '" role="status">' + esc(r.text) + "</div>" : "") + "</section>";
  }
  function logBox(box) {
    var d = box.log;
    return '<section class="ma-card mbr-card">' + head("history", t("mbr.log"), true) + (!d
      ? '<p class="ma-muted">' + esc(t("common.loading")) + "</p>" : d.error ? '<p class="ma-muted">' + esc(d.error) + "</p>"
        : (d.gaps.length ? '<div class="mbr-lb">' + ic("lightbulb") + " " + esc(t("mbr.gaps")) + "</div><div class=\"ma-rows\">" + d.gaps.slice(0, 10).map(function (g) {
          return '<div class="ma-row"><div class="ma-tx"><b>' + esc(g.q) + "</b></div>" + chip(t("mbr.times", { n: g.times })) + "</div>";
        }).join("") + "</div>" : "") +
        (d.turns.length ? '<div class="mbr-lb">' + ic("messages-square") + " " + esc(t("mbr.turns")) + "</div>" + d.turns.map(function (r) {
          return '<div class="mbr-turn"><small>' + esc(r.user_name || "") + " · " + esc(when(r.ts)) + "</small><b>" + esc(r.hoi || "") + "</b><p>" +
            esc(r.failed ? t("mbr.turn_failed") : r.dap || t("mbr.turn_quiet")) + "</p></div>";
        }).join("") : '<p class="ma-muted">' + esc(t("mbr.no_turns")) + "</p>")) + "</section>";
  }

  // ---- bot accounts ----
  function channelsTab(d) {
    return list("send", "mbr.accounts", d.accounts.map(function (a) {
      return '<div class="ma-row mb-row"><button type="button" class="mbr-open" data-act="account" data-id="' + esc(a.id) + '"><span class="mb-ic">' +
        ic("send") + '</span><div class="ma-tx"><b>' + esc(a.label || a.external_id) + "</b><small>" + esc(a.channel_label) +
        (a.bot_name ? " · " + esc(a.bot_name) : "") + "</small>" + (a.asleep ? chip(t("mbr.st_asleep"), "") : "") + "</div>" + ic("chevron-right") + "</button></div>";
    }), "mbr.no_accounts_yet", btn("account", "plus", "mbr.add_account", "pri"));
  }
  function accountBox(box, d) {
    var a = box.account, ch = a ? a.channel : box.channel || (d.channels[0] || {}).id;
    var how = (d.channels.filter(function (c) { return c.id === ch; })[0] || {}).how || "";
    return '<section class="ma-card mbr-card">' + head("send", a ? a.label || a.external_id : t("mbr.add_account"), true) +
      (a ? '<p class="ma-muted">' + esc(a.channel_label) + (a.external_id ? " · " + esc(a.external_id) : "") + "</p>"
        : '<div class="mbr-f"><div class="mbr-lb">' + esc(t("mbr.channel")) + "</div>" + radios("mbrCh", ch, d.channels.map(function (c) { return [c.id, c.label]; })) + "</div>") +
      field("mbrLabel", t("mbr.name"), text("mbrLabel", box.label != null ? box.label : (a && a.label) || "", 'maxlength="60" autocomplete="off"')) +
      (!a || a.editable ? field("mbrToken", t(a ? "mbr.token_new" : "mbr.token"), text("mbrToken", box.token || "", 'type="text" data-secret autocomplete="off" spellcheck="false" placeholder="' +
        esc(a ? t("mbr.key_keep") : "") + '"'), how) : '<p class="ma-why">' + ic("lock") + " " + esc(t("mbr.acc_owner")) + "</p>") +
      '<p class="mi-err mbr-err" role="alert"' + (box.err ? "" : " hidden") + ">" + esc(box.err || "") + "</p>" +
      btn("save", "check", P.busy ? "mbr.checking" : "mbr.save", "pri") + (a && a.editable ? ask(a.id, "mbr.del_account") : "") + "</section>";
  }

  // ---- connections ----
  function appsTab(d) {
    return list("layout-grid", "mbr.apps", d.connections.map(function (c) {
      var st = !c.enabled ? [c.asleep ? "asleep" : "off", ""] : c.ok === false ? ["error", "bad"] : ["on", "ok"];
      return '<div class="ma-row mb-row"><button type="button" class="mbr-open" data-act="app" data-id="' + esc(c.id) + '"><span class="mb-ic">' +
        ic("plug") + '</span><div class="ma-tx"><b>' + esc(c.label) + "</b><small>" + esc(c.connector) + "</small>" + chip(word("mbr.st_", st[0]), st[1]) +
        "</div>" + ic("chevron-right") + "</button>" + sw("appswitch", c.id, c.enabled, c.label) + "</div>";
    }), "mbr.no_apps", '<p class="ma-why">' + ic("shield") + " " + esc(t("mbr.apps_note")) + "</p>" + (d.catalog.length ? btn("addapp", "plus", "mbr.add_app", "pri") : ""));
  }
  function catalogBox(box, d) {
    return '<section class="ma-card mbr-card">' + head("layout-grid", t("mbr.add_app"), true) + '<div class="ma-rows">' + d.catalog.map(function (c) {
      return '<div class="ma-row mb-row"><button type="button" class="mbr-open" data-act="service" data-id="' + esc(c.id) + '"><span class="mb-ic">' +
        ic("plug") + '</span><div class="ma-tx"><b>' + esc(c.name) + "</b><small>" + esc(c.description || "") + "</small></div>" + ic("chevron-right") + "</button></div>";
    }).join("") + "</div></section>";
  }
  function appBox(box, d) {
    var c = box.conn, card = box.card || d.catalog.filter(function (x) { return c && x.id === c.connector_id; })[0];
    var typed = box.typed || {};
    return '<section class="ma-card mbr-card">' + head("plug", c ? c.label : card.name, true) +
      field("mbrLabel", t("mbr.name"), text("mbrLabel", box.label != null ? box.label : (c && c.label) || "", 'maxlength="60" autocomplete="off" placeholder="' + esc(card ? card.name : "") + '"')) +
      '<div class="mbr-f"><div class="mbr-lb">' + esc(t("mbr.perm")) + "</div>" + radios("mbrPerm", box.perm || (c && c.perm) || (card && card.default_perm) || "readonly", [
        ["readonly", t("mbr.perm_readonly")], ["safe", t("mbr.perm_safe")], ["full", t("mbr.perm_full")]]) + "</div>" +
      (card ? (card.guide ? '<details class="mbr-how"><summary>' + esc(t("mbr.how")) + "</summary><p>" + esc(card.guide) + "</p></details>" : "") +
        (card.fields || []).map(function (f, i) {
          return field("mbrK" + i, f.label || f.key, text("mbrK" + i, typed[f.key] || "", 'type="text" data-secret data-key="' + esc(f.key) +
            '" autocomplete="off" spellcheck="false" placeholder="' + esc(c && c.saved.indexOf(f.key) >= 0 ? t("mbr.key_keep") : f.placeholder || "") + '"'));
        }).join("") : '<p class="ma-why">' + ic("lock") + " " + esc(t("mbr.acc_owner")) + "</p>") +
      '<p class="mi-err mbr-err" role="alert"' + (box.err ? "" : " hidden") + ">" + esc(box.err || "") + "</p>" +
      btn("save", "check", P.busy ? "mbr.checking" : "mbr.save", "pri") + (c ? btn("test", "refresh-cw", "mbr.test") + ask(c.id, "mbr.del_app") : "") + "</section>";
  }

  // ---- the brain ----
  function brainTab(d) {
    return '<section class="ma-card mb-card mbr-card">' + head("brain", t("mbr.brain")) +
      field("mbrBrain", t("mbr.name"), text("mbrBrain", d.name, 'maxlength="60" autocomplete="off"')) + btn("rename", "check", "mbr.save", "pri") +
      '<div class="ma-rows"><div class="ma-row mb-row"><span class="mb-ic">' + ic("sparkles") + '</span><div class="ma-tx"><b>' + esc(t("mbr.memories")) +
      "</b><small>" + esc(t("mbr.memories_n", { n: d.memories })) + "</small></div>" + sw("memories", "", d.keeps_memories, t("mbr.memories")) + "</div></div></section>";
  }

  var BOXES = { bot: botBox, "try": tryBox, log: logBox, account: accountBox, addapp: catalogBox, app: appBox };

  // ---- acts ----
  function val(id) { var e = P.host.querySelector("#" + id); return e ? e.value : ""; }
  // What is typed in the open box is kept through a redraw.
  function keep() {
    var b = P.box;
    if (!b) return;
    if (b.kind === "bot") readBot();
    if (b.kind === "try") { b.text = val("mbrText"); b.group = !!(P.host.querySelector("#mbrGroup") || {}).checked; }
    if (b.kind === "account" || b.kind === "app") b.label = val("mbrLabel");
    if (b.kind === "account") { b.token = val("mbrToken"); b.channel = (P.host.querySelector('input[name="mbrCh"]:checked') || {}).value || b.channel; }
    if (b.kind === "app") {
      b.perm = (P.host.querySelector('input[name="mbrPerm"]:checked') || {}).value || b.perm;
      b.typed = {};
      P.host.querySelectorAll("input[data-key]").forEach(function (e) { if (e.value.trim()) b.typed[e.dataset.key] = e.value.trim(); });
    }
  }
  function open(box) { P.box = box; draw(); try { P.host.scrollIntoView({ block: "start" }); } catch (e) {} }
  // One request at a time; `done` runs when it worked, else its words show in the box or as a toast.
  async function send(url, data, done) {
    var p = P;
    if (p.busy) return;
    keep();
    if (p.box) { p.box.err = ""; }
    p.busy = "1"; draw();
    var r = await call(url, data || {});
    if (!alive(p)) return;
    p.busy = "";
    if (r.ok) return done(r.data);
    var why = r.data.error || t("mbr.err");
    if (p.box) { p.box.err = why; p.box.ask = false; draw(); } else { toast(why, true); load(); }
  }
  function closeAnd(word) { return function () { P.box = null; draw(); if (word) toast(t(word)); load(); }; }
  function save() {
    var b = P.box, where = P.brain.path;
    keep();
    if (b.kind === "bot") {
      var need = botMissing(b.form, b.bot);
      if (need) { b.err = t(need); draw(); return; }
      var data = botBody(b.form, b.bot);
      if (!b.bot) data.brain = where;
      return send("/me/brain/bots/" + (b.bot ? encodeURIComponent(b.bot.id) + "/update" : "new"), data, closeAnd("mag.saved"));
    }
    if (b.kind === "account") {
      if (!b.account && !b.token.trim()) { b.err = t("mbr.need_token"); draw(); return; }
      return send("/me/brain/channels/" + (b.account ? encodeURIComponent(b.account.id) + "/update" : "new"),
        b.account ? Object.assign({ label: b.label }, b.token.trim() ? { token: b.token.trim() } : {})
          : { brain: where, channel: b.channel, token: b.token.trim(), label: b.label }, closeAnd("mag.saved"));
    }
    if (b.kind === "app") {
      var body = { label: b.label, perm: b.perm };
      if (Object.keys(b.typed).length) body.fields = b.typed;
      if (!b.conn) Object.assign(body, { brain: where, connector_id: b.card.id, fields: b.typed });
      return send("/me/brain/connections/" + (b.conn ? encodeURIComponent(b.conn.id) + "/update" : "new"), body, function (d) {
        if (d.test && !d.test.ok) { b.err = d.test.error || t("mbr.test_bad"); draw(); return load(); }
        closeAnd("mag.saved")();
      });
    }
  }
  var DELETE = { bot: "bots", account: "channels", app: "connections" };
  var ACTS = {
    tab: function (id) { _tab = id; P.box = null; draw(); load(); },
    close: function () { P.box = P.box && P.box.from ? P.box.from : null; draw(); load(); },
    bot: function (id) {
      var bot = id ? P.data.bots.bots.filter(function (b) { return b.id === id; })[0] : null;
      open({ kind: "bot", bot: bot, form: startBot(bot) });
      if (bot) readChats();
    },
    "try": function () { keep(); open({ kind: "try", bot: P.box.bot, from: P.box }); },
    log: async function () {
      keep();
      var p = P, box = { kind: "log", bot: P.box.bot, from: P.box };
      open(box);
      var r = await call("/me/brain/bots/" + encodeURIComponent(box.bot.id) + "/log?limit=50");
      if (!alive(p) || p.box !== box) return;
      box.log = r.ok ? r.data : { error: r.data.error || t("mbr.err") };
      draw();
    },
    dotry: async function () {
      var p = P, box = P.box;
      keep();
      if (!box.text.trim() || p.busy) return;
      box.result = null; p.busy = "1"; draw();
      var r = await call("/me/brain/bots/" + encodeURIComponent(box.bot.id) + "/try", { text: box.text, group: box.group, mentioned: true });
      p.busy = "";
      if (!alive(p) || p.box !== box) return;
      box.result = r.ok ? { text: r.data.would_reply ? r.data.text : t("mbr.try_quiet") + (r.data.reason ? " " + r.data.reason : "") }
        : { bad: true, text: r.data.error || t("mbr.err") };
      draw();
    },
    account: function (id) {
      open({ kind: "account", account: id ? P.data.channels.accounts.filter(function (a) { return a.id === id; })[0] : null, token: "" });
    },
    addapp: function () { open({ kind: "addapp" }); },
    service: function (id) { open({ kind: "app", card: P.data.apps.catalog.filter(function (c) { return c.id === id; })[0], from: { kind: "addapp" } }); },
    app: function (id) { open({ kind: "app", conn: P.data.apps.connections.filter(function (c) { return c.id === id; })[0] }); },
    save: save,
    ask: function () { keep(); P.box.ask = true; draw(); },
    noask: function () { keep(); P.box.ask = false; draw(); },
    "delete": function (id) { send("/me/brain/" + DELETE[P.box.kind] + "/" + encodeURIComponent(id) + "/delete", {}, closeAnd("mbr.deleted")); },
    test: function () {
      var b = P.box;
      send("/me/brain/connections/" + encodeURIComponent(b.conn.id) + "/test", {}, function () { toast(t("mbr.test_ok")); draw(); load(); });
    },
    "switch": function (id) {
      var b = P.data.bots.bots.filter(function (x) { return x.id === id; })[0];
      send("/me/brain/bots/" + encodeURIComponent(id) + "/enable", { on: !b.enabled }, closeAnd(""));
    },
    appswitch: function (id) {
      var c = P.data.apps.connections.filter(function (x) { return x.id === id; })[0];
      send("/me/brain/connections/" + encodeURIComponent(id) + "/update", { enabled: !c.enabled }, closeAnd(""));
    },
    rename: function () {
      var name = P.data.brain.name = val("mbrBrain");
      send("/me/brain/settings", { brain: P.brain.path, name: name }, function (d) { P.brain.name = d.name; P.data.brain = d; draw(); toast(t("mag.saved")); });
    },
    memories: function () {
      send("/me/brain/settings", { brain: P.brain.path, keeps_memories: !P.data.brain.keeps_memories }, function (d) { P.data.brain = d; draw(); });
    },
  };
  function onClick(e) {
    var b = e.target.closest("button[data-act]");
    if (!b || !P || !P.host || !P.host.contains(b) || b.disabled) return;
    var act = ACTS[b.dataset.act];
    if (act) act(b.dataset.id || "");
  }
  function onChange(e) {
    var el = e.target;
    if (!P || !P.host || !P.host.contains(el)) return;
    if (el.dataset && el.dataset.brain) {
      _brain = el.value; P.brain = pickBrain(P.brains, _brain); P.data = {}; P.box = null; draw(); load();
    } else if (el.name === "mbrWho" || el.name === "mbrCh") { keep(); draw(); }
  }
  // The page's host is a new node on every visit, so one pair of listeners on the document serves them all.
  document.addEventListener("click", onClick);
  document.addEventListener("change", onChange);
  if (root.addEventListener) root.addEventListener("javis:i18n", function () { if (P && alive(P)) { keep(); draw(); } });

  root.JavisMemberBrain = { render: render };
})(typeof window !== "undefined" ? window : null);
