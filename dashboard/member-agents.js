/* member-agents.js - the card "Kênh bạn phụ trách" on the Account page of an account that is not the owner (2026-12-22):
   the bots of the channel accounts handed to it (channel_holder.py). Each row: the bot's name, its nicks or Pages, a
   switch (the bot answers or not), and which partner answers. Nothing handed: the card is not drawn. Its partners are on
   the Partners page, the owner's own page since 2026-12-31 (workspace.js, workspace-member.js).

   Routes: GET /me/channel-bots, POST /me/channel-bots/{bot_id}. member-account.js mounts the card and keeps its host
   across its redraws. The pure helpers are tested in node (tests/js/test_member_agents.js). No em dash here. */
(function (root) {
  "use strict";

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

  var api = { accountsLine: accountsLine, agentChoices: agentChoices };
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

  // A language switch redraws the card from what it holds (member-account.js redraws the page around it).
  if (root.addEventListener) root.addEventListener("javis:i18n", drawBots);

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
