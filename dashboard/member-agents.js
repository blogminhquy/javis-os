/* member-agents.js - the Partners page and the Account page's channel card of an account that is not the owner
   (2026-12-22; the partners moved from a card on the Account page to a page of their own on 2026-12-24).

   - "Cộng sự" (JavisMemberAgents): the partners and workflows of every brain it may open that its permission provider
     lets it use (the agent question "use", server/account_agents.py). A partner row has "Trò chuyện", which opens a new chat
     with that partner (POST /me/sessions/new {agent}) on the chat page; a row it made and may delete has an X that
     asks once, in place (the owner can restore it). What it wrote and the owner has not approved yet says so. The
     menu shows the page only while there is an item (console.js loadMemberPages); with none left the page says so.
   - "Kênh bạn phụ trách" (JavisMemberBots): the bots of the channel accounts handed to it (channel_holder.py). Each
     row: the bot's name, its nicks or Pages, a switch (the bot answers or not), and which partner answers. Nothing
     handed: the card is not drawn.

   Routes: GET /me/agents, POST /me/agents/delete, POST /me/sessions/new, GET /me/channel-bots,
   POST /me/channel-bots/{bot_id}. console.js draws the page (render), member-account.js mounts the card and keeps its
   host across its redraws. The pure
   helpers are tested in node (tests/js/test_member_agents.js), and so is the card drawn with the vi dictionary. Both
   cards redraw on "javis:i18n". No em dash here. */
(function (root) {
  "use strict";

  // The rows of the partners card: partners first, then workflows. Each {what, slug, name, role, del, pending, brain,
  // where}: the brain to send back, and its name when the rows come from more than one brain
  // ("pending": what it wrote waits for the owner; it already works in its own chats).
  function rowsOf(data) {
    data = data || {};
    var out = [];
    function add(what) {
      return function (x) {
        out.push({ what: what, slug: x.slug, name: x.name || x.slug, role: x.role || "", del: !!x["delete"],
          pending: !!x.pending, brain: brainOf(x.brain_ui), where: x.brain_name || "" });
      };
    }
    (data.agents || []).forEach(add("agent"));
    (data.workflows || []).forEach(add("workflow"));
    var many = out.some(function (r) { return r.brain !== out[0].brain; });
    if (!many) out.forEach(function (r) { r.where = ""; });
    return out;
  }
  // The nicks and Pages of a bot, as one line.
  function accountsLine(bot) {
    return ((bot && bot.accounts) || []).map(function (a) { return a.label || a.id; }).filter(Boolean).join(", ");
  }
  // The partner choices of a bot: its current one first even when the account may not use it (kept, never offered).
  function agentChoices(bot) {
    var list = ((bot && bot.agents) || []).map(function (a) { return { slug: a.slug, name: a.name || a.slug }; });
    var cur = String((bot && bot.agent_slug) || "");
    if (cur && !list.some(function (a) { return a.slug === cur; })) list.unshift({ slug: cur, name: cur, locked: true });
    return list;
  }

  // The brain to send back: the server names it as the picker does ("path:<dir>"), its routes take the folder itself.
  function brainOf(ui) {
    var v = String(ui || "");
    return v.indexOf("path:") === 0 ? v.slice(5) : v;
  }

  var api = { rowsOf: rowsOf, accountsLine: accountsLine, agentChoices: agentChoices, brainOf: brainOf };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  function t(key, vars) { return root.t ? root.t(key, vars) : key; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function ic(name) { try { return root.ic ? root.ic(name) : ""; } catch (e) { return ""; } }
  function toast(msg, bad) { try { if (root.JavisToast) root.JavisToast(msg, bad); } catch (e) {} }
  async function call(url, body) {
    try {
      var r = await fetch(url, body ? { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { credentials: "same-origin" });
      var d = await r.json().catch(function () { return {}; });
      return { ok: r.ok && d && d.ok !== false, status: r.status, data: d || {} };
    } catch (e) { return { ok: false, data: {} }; }
  }
  // The explanation behind the closed (i): callers pass infoBody(t(key)) so the (i) rule test sees it wrapped.
  function infoBody(text) {
    var I = root.JavisInfo;
    return I ? I.body(esc(text)) : "";
  }

  function cardHead(icon, title, body) {
    var I = root.JavisInfo;
    return '<div class="ma-card-h">' + ic(icon) + '<div class="ma-nm">' + esc(title) + "</div>" +
      (I ? I.btn(t("info.more")) : "") + "</div>" + body;
  }

  // ---- partners ----
  var A = { host: null, rows: [], asking: "", busy: "", got: false, failed: false };

  function agentRow(r, i) {
    var k = String(i), off = A.busy ? " disabled" : "";
    var ask = A.asking === k
      ? '<div class="ma-pair mb-ask"><button type="button" class="ma-btn ghost" data-ano="1">' + esc(t("macc.cancel")) +
        '</button><button type="button" class="ma-btn dan" data-ago="' + esc(k) + '"' + off + ">" +
        esc(t(r.what === "agent" ? "mag.del_agent" : "mag.del_workflow")) + "</button></div>" : "";
    var chat = r.what === "agent" && A.asking !== k
      ? '<button type="button" class="ma-btn ghost sm" data-achat="' + k + '" aria-label="' + esc(t("mag.chat")) +
        '"' + off + ">" + ic("message-circle") +
        "<span>" + esc(t("mag.chat")) + "</span></button>" : "";
    var x = r.del && A.asking !== k
      ? '<button type="button" class="mb-x" aria-label="' + esc(t(r.what === "agent" ? "mag.del_agent" : "mag.del_workflow")) +
        '" data-ax="' + esc(k) + '"' + off + ">" + ic("x") + "</button>" : "";
    return '<div class="ma-row mb-row"><span class="mb-ic">' + ic(r.what === "agent" ? "bot" : "workflow") +
      '</span><div class="ma-tx"><b>' + esc(r.name) + "</b>" + (r.role ? "<small>" + esc(r.role) + "</small>" : "") +
      (r.where ? "<small>Brain " + esc(r.where) + "</small>" : "") + (r.pending ? '<small class="mg-wait">' + esc(t("mag.pending")) + "</small>" : "") +
      "</div>" + chat + x + "</div>" + ask;
  }
  function drawAgents() {
    if (!A.host) return;
    if (!A.rows.length) {
      A.host.innerHTML = '<section class="ma-card mg-card"><p class="ma-muted">' +
        esc(t(A.got ? "mag.none" : A.failed ? "mag.err" : "common.loading")) + "</p></section>";
      return;
    }
    A.host.innerHTML = '<section class="ma-card mb-card mg-card">' + cardHead("users", t("mag.title"), infoBody(t("mag.info"))) +
      '<div class="ma-rows">' + A.rows.map(agentRow).join("") + "</div></section>";
  }
  async function loadAgents() {
    var r = await call("/me/agents?brain=*");
    if (r.ok || r.status === 403) { A.rows = r.ok ? rowsOf(r.data) : []; A.asking = ""; A.got = true; }
    A.failed = !A.got;
    drawAgents();
  }
  async function openChat(row) {
    A.busy = "1"; drawAgents();
    var r = await call("/me/sessions/new", { brain: row.brain, agent: row.slug });
    A.busy = ""; drawAgents();
    if (!r.ok || !r.data.id) { toast(r.data.error || t("mag.err"), true); return loadAgents(); }
    try { if (root.JavisNav) root.JavisNav.go("chat"); } catch (e) {}
    try { if (root.JavisSessions) await root.JavisSessions.open(r.data.id); } catch (e) {}
  }
  function onAgentClick(e) {
    var b = e.target.closest("button[data-achat], button[data-ax], button[data-ago], button[data-ano]");
    if (!b || !A.host.contains(b) || b.disabled) return;
    if (b.dataset.ano) { A.asking = ""; return drawAgents(); }
    if (b.dataset.ax) { A.asking = b.dataset.ax; return drawAgents(); }
    if (b.dataset.achat) return openChat(A.rows[+b.dataset.achat]);
    if (b.dataset.ago) {
      var row = A.rows[+b.dataset.ago];
      A.busy = "1"; drawAgents();
      call("/me/agents/delete", { brain: row.brain, what: row.what, slug: row.slug }).then(function (r) {
        A.busy = ""; A.asking = "";
        if (!r.ok) toast(r.data.error || t("mag.err"), true);
        return loadAgents();
      });
    }
  }

  // ---- handed channels ----
  var B = { host: null, bots: [], busy: "" };

  function botRow(bot) {
    var off = B.busy === bot.id ? " disabled" : "";
    var choices = agentChoices(bot);
    var pick = choices.length
      ? '<label class="mg-pick"><span>' + esc(t("mag.answers")) + '</span><select data-bagent="' + esc(bot.id) + '"' + off + ">" +
        choices.map(function (a) {
          return '<option value="' + esc(a.slug) + '"' + (a.slug === bot.agent_slug ? " selected" : "") +
            (a.locked ? " disabled" : "") + ">" + esc(a.name) + "</option>";
        }).join("") + "</select></label>" : "";
    return '<div class="mg-bot"><div class="ma-row mb-row"><span class="mb-ic">' + ic("bot") + '</span><div class="ma-tx"><b>' +
      esc(bot.name || bot.id) + "</b><small>" + esc(accountsLine(bot)) + "</small></div>" +
      '<button type="button" class="mb-sw" role="switch" aria-checked="' + !!bot.enabled + '" aria-label="' +
      esc(bot.enabled ? t("mag.bot_off") : t("mag.bot_on")) + '" data-bsw="' + esc(bot.id) + '"' + off + "><span></span></button>" +
      "</div>" + pick + "</div>";
  }
  function drawBots() {
    if (!B.host) return;
    if (!B.bots.length) { B.host.innerHTML = ""; return; }
    B.host.innerHTML = '<section class="ma-card mb-card mg-card">' + cardHead("messages-square", t("mag.bots_title"), infoBody(t("mag.bots_info"))) +
      '<div class="ma-rows">' + B.bots.map(botRow).join("") + "</div></section>";
  }
  async function loadBots() {
    var r = await call("/me/channel-bots");
    if (r.ok) B.bots = r.data.bots || [];
    drawBots();
  }
  async function saveBot(id, patch) {
    B.busy = id; drawBots();
    var r = await call("/me/channel-bots/" + encodeURIComponent(id), patch);
    B.busy = "";
    if (!r.ok) toast(r.data.error || t("mag.err"), true); else toast(t("mag.saved"));
    await loadBots();
  }
  function onBotClick(e) {
    var b = e.target.closest("button[data-bsw]");
    if (!b || !B.host.contains(b) || b.disabled) return;
    var bot = B.bots.filter(function (x) { return x.id === b.dataset.bsw; })[0];
    if (bot) saveBot(bot.id, { enabled: !bot.enabled });
  }
  function onBotChange(e) {
    var s = e.target.closest("select[data-bagent]");
    if (s && B.host.contains(s)) saveBot(s.dataset.bagent, { agent_slug: s.value });
  }

  // A language switch redraws both cards from what they hold (member-account.js redraws the page around them).
  if (root.addEventListener) root.addEventListener("javis:i18n", function () { drawAgents(); drawBots(); });

  function mountAgents(el) {
    A.host = el;
    A.asking = "";
    el.addEventListener("click", onAgentClick);
    drawAgents();
    return loadAgents();
  }
  root.JavisMemberAgents = {
    mount: mountAgents,
    render: function (el) {    // the Partners page
      el.innerHTML = '<div class="ma-page"><div></div></div>';
      mountAgents(el.querySelector(".ma-page > div"));
    },
    refresh: loadAgents,
  };
  root.JavisMemberBots = {
    mount: function (el) {
      if (B.host === el) return;
      B.host = el;
      el.addEventListener("click", onBotClick);
      el.addEventListener("change", onBotChange);
      drawBots();
      loadBots();
    },
    refresh: loadBots,
  };
})(typeof window !== "undefined" ? window : null);
