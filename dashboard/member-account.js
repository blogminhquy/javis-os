/* member-account.js - the Account page of an account that is not the owner (D6, 2026-12-17).

   The owner's Account page is about the install (password, 2FA, devices, tokens). Another account has none of that to
   manage; its page holds what is its own:
   - its name and its own profile picture (profile-picture.js, 2026-12-20);
   - its linked Telegram and Zalo chats (server/channel_links.py): per channel one card with one big button "Get a link
     code". The code shows large with a ten-minute countdown, a copy button and three numbered steps; for Telegram an
     "Open Telegram" button opens the owner's bot (t.me/<username>, the server gives the name with the code). A linked
     chat is a row with its own Unlink (at once, no question: a new code links it again); "Unlink every chat" sits at
     the end and asks once, in place. A channel the owner has not switched on for this account is a grey card with the
     button off and "Ask the owner to turn this channel on". Every explanation sits behind a closed (i).
   - "Sign out" right under it (2026-12-24): ends the session on this device;
   - rows other features add (JavisMemberAccount.addRow, used by the menu order of D7);
   - "My background work" (member-background.js, C7 2026-12-20): its own reminders, loops and jobs, each with a switch
     and a cancel, drawn only when its provider grants background work;
   - a collapsed Security section before the danger zone (2026-12-20): "Change password", the shared form of
     set-password.js (mode "change": current password, the new one twice), a toast when done and no reload; the (i)
     says other devices are signed out (POST /me/password ends every other session of the account).

   Loaded with the lazy group "account"; console.js renderAccount hands a member's page here. The pure helpers are
   tested in node (tests/js/test_member_account.js). No em dash here. */
(function (root) {
  "use strict";

  var CHANNELS = ["telegram", "zalo"];

  // "482913" -> "482 913"
  function spaced(code) {
    var c = String(code || "");
    return c.length === 6 ? c.slice(0, 3) + " " + c.slice(3) : c;
  }
  // seconds -> "9:05"
  function clock(sec) {
    sec = Math.max(0, Math.floor(sec || 0));
    var m = Math.floor(sec / 60), s = sec % 60;
    return m + ":" + (s < 10 ? "0" : "") + s;
  }
  // What one channel's card shows: "off" (not switched on for this account), "down" (the owner's bot is not running),
  // "code" (a code is live), "dead" (the code ran out), "links" (chats are linked), "start" (nothing yet).
  function cardState(info, links, code, now) {
    info = info || {};
    if (!info.allowed) return "off";
    if (code && code.expires > now) return "code";
    if (code) return "dead";
    if (!info.bot_on) return "down";
    return links && links.length ? "links" : "start";
  }
  // t.me link of the owner's Telegram bot, "" when its username is unknown or not a Telegram username.
  function botLink(channel, bot) {
    var u = String((bot && bot.username) || "").replace(/^@/, "");
    return channel === "telegram" && /^[A-Za-z][A-Za-z0-9_]{3,31}$/.test(u) ? "https://t.me/" + u : "";
  }

  var api = { spaced: spaced, clock: clock, cardState: cardState, botLink: botLink };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  function t(key, vars) { return root.t ? root.t(key, vars) : key; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function ic(name) { try { return root.ic ? root.ic(name) : ""; } catch (e) { return ""; } }
  function chName(ch) { return (root.Icons && root.Icons.kenhNhan(ch)) || ch; }
  function logo(ch, size) { return root.Icons ? root.Icons.kenh(ch, { size: size || "28px", cls: "ma-logo" }) : ""; }
  function loc() { try { return root.JavisI18n.locale(); } catch (e) { return undefined; } }
  function toast(msg, bad) { try { if (root.JavisToast) root.JavisToast(msg, bad); } catch (e) {} }

  var rows = [];              // [{id, html(), onClick(el)}] from other features (D7)
  var page = null, data = { links: [], channels: {} }, name = "", codes = {}, busy = {}, errs = {}, askAll = false;
  var ticker = 0, poller = 0, ppFresh = true;
  var secOpen = false, pwHost = null;   // the Security section, and the form kept across redraws
  var bgHost = null;                     // "My background work" (member-background.js, C7), kept across redraws
  var aiHost = null;                     // AI accounts for staff (ai-share-slot.js), kept across redraws
  var agHost = null, botHost = null;     // partners and handed channels (member-agents.js, 2026-12-22), the same way

  async function getJson(url, opts) {
    try {
      var r = await fetch(url, Object.assign({ credentials: "same-origin" }, opts || {}));
      var d = await r.json().catch(function () { return {}; });
      return { ok: r.ok && d && d.ok !== false, data: d || {} };
    } catch (e) { return { ok: false, data: { error: t("macc.net_err") } }; }
  }
  function post(url, body) {
    return getJson(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  }
  async function loadLinks() {
    var r = await getJson("/me/channel-links");
    if (r.ok) data = { links: r.data.links || [], channels: r.data.channels || {} };
    return r.ok;
  }
  function linksOf(ch) { return data.links.filter(function (x) { return x.channel === ch; }); }

  function chip(ch) {
    var st = cardState(data.channels[ch], linksOf(ch), null, 0);
    var cls = st === "off" ? "off" : linksOf(ch).length ? "ok" : "";
    var word = st === "off" ? t("macc.off") : linksOf(ch).length ? t("macc.linked") : t("macc.not_linked");
    return '<span class="ma-chip ' + cls + '">' + logo(ch, "24px") + '<span class="ma-dot"></span>' + esc(word) + "</span>";
  }
  function tipsHtml() {
    return "<ul>" + [t("macc.tip_1"), t("macc.tip_2"), t("macc.tip_3"), t("macc.tip_4"), t("macc.tip_5")]
      .map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ul>";
  }
  function rowHtml(ch, x) {
    var when = x.linked_at ? new Date(x.linked_at * 1000).toLocaleDateString(loc(), { day: "numeric", month: "numeric" }) : "";
    var label = String(x.name || "").trim() || String(x.chat_id);
    return '<div class="ma-row"><span class="ma-av sm">' + esc(label.charAt(0).toUpperCase()) + '</span>' +
      '<div class="ma-tx"><b>' + esc(label) + '</b><small class="ma-id">' + esc(t("macc.chat_id", { id: x.chat_id })) + "</small>" +
      (when ? "<small>" + esc(t("macc.linked_on", { d: when })) + "</small>" : "") + "</div>" +
      '<button type="button" class="ma-btn ghost sm" data-unlink="' + esc(ch) + '" data-chat="' + esc(x.chat_id) + '">' +
      esc(t("macc.unlink")) + "</button></div>";
  }
  function codeHtml(ch, code, now) {
    var name = chName(ch), bot = code.bot || {}, href = botLink(ch, bot);
    var who = bot.username ? "@" + bot.username : bot.name || "";
    return '<div class="ma-code"><div class="ma-code-lb">' + esc(t("macc.code_label", { ch: name })) + "</div>" +
      '<div class="ma-code-num">' + esc(spaced(code.code)) + "</div>" +
      '<div class="ma-code-cd">' + ic("clock") + "<span>" + esc(t("macc.left", { t: "\u0001" })).replace("\u0001",
        '<b data-left="' + esc(ch) + '">' + clock((code.expires - now) / 1000) + "</b>") + "</span></div>" +
      '<button type="button" class="ma-btn ghost" data-copy="' + esc(ch) + '">' + ic("copy") + "<span>" + esc(t("macc.copy")) +
      "</span></button></div>" +
      '<ol class="ma-steps"><li><span>' + esc(who ? t("macc.step1_bot", { bot: who }) : t("macc.step1_any", { ch: name })) + "</span>" +
      (href ? '<a class="ma-btn pri" href="' + esc(href) + '" target="_blank" rel="noopener">' + ic("external-link") +
        "<span>" + esc(t("macc.open", { ch: name })) + "</span></a>" : "") + "</li>" +
      "<li><span>" + esc(t("macc.step2")) + "</span></li><li><span>" + esc(t("macc.step3")) + "</span></li></ol>" +
      '<button type="button" class="ma-lnk" data-cancel="' + esc(ch) + '">' + esc(t("macc.cancel_code")) + "</button>";
  }
  function cardHtml(ch, now) {
    var info = data.channels[ch] || {}, links = linksOf(ch), code = codes[ch];
    var st = cardState(info, links, code, now), name = chName(ch), body = "";
    if (st === "code") body = codeHtml(ch, code, now);
    else if (st === "dead") {
      body = '<div class="ma-code dead"><div class="ma-code-lb">' + esc(t("macc.expired")) + '</div><div class="ma-code-num">' +
        esc(spaced(code.code)) + "</div></div>" +
        '<button type="button" class="ma-btn pri" data-get="' + esc(ch) + '"' + (busy[ch] ? " disabled" : "") + ">" +
        esc(t("macc.new_code")) + "</button>";
    } else {
      if (links.length) body += '<div class="ma-rows">' + links.map(function (x) { return rowHtml(ch, x); }).join("") + "</div>";
      var off = st === "off" || st === "down";
      body += '<button type="button" class="ma-btn ' + (links.length ? "ghost" : "pri") + '" data-get="' + esc(ch) + '"' +
        (off || busy[ch] ? " disabled" : "") + ">" +
        esc(links.length ? t("macc.link_more", { ch: name }) : t("macc.get_code", { ch: name })) + "</button>";
      if (st === "off") body += '<div class="ma-why">' + ic("lock") + "<span>" + esc(t("macc.ask_owner")) + "</span></div>";
      if (st === "down") body += '<div class="ma-why warn">' + ic("triangle-alert") + "<span>" + esc(t("macc.bot_off", { ch: name })) + "</span></div>";
    }
    if (errs[ch]) body += '<div class="ma-why warn" role="alert">' + ic("triangle-alert") + "<span>" + esc(errs[ch]) + "</span></div>";
    var info_ = root.JavisInfo;
    return '<section class="ma-card' + (st === "off" ? " off" : "") + '" data-ch="' + esc(ch) + '">' +
      '<div class="ma-card-h">' + logo(ch) + '<div class="ma-nm">' + esc(name) + "</div>" +
      (info_ ? info_.btn(t("info.more")) : "") + "</div>" + (info_ ? info_.body(tipsHtml()) : "") + body + "</section>";
  }
  // Sign out, the same steps as the owner's button (console.js acLogout): the session first, then every chat copy kept
  // in this browser, then the sign-in screen. A failed call keeps the page and says so: the session is still open.
  async function signOut(b) {
    b.disabled = true;
    var r = await getJson("/auth/logout", { method: "POST" });
    if (!r.ok) { b.disabled = false; toast(r.data.error || t("macc.err"), true); return; }
    try { var kept = root.JavisChatCache; if (kept) await (kept.leave ? kept.leave() : kept.clear()); } catch (e) {}
    root.location.reload();
  }
  function dangerHtml() {
    var n = data.links.length;
    if (!n) return "";
    if (askAll) {
      return '<section class="ma-danger"><p>' + esc(t("macc.unlink_all_ask", { n: n })) + '</p><div class="ma-pair">' +
        '<button type="button" class="ma-btn ghost" data-all="no">' + esc(t("macc.cancel")) + "</button>" +
        '<button type="button" class="ma-btn dan" data-all="go">' + esc(t("macc.unlink")) + "</button></div></section>";
    }
    return '<section class="ma-danger"><button type="button" class="ma-btn dan" data-all="ask">' + esc(t("macc.unlink_all")) +
      "</button></section>";
  }
  function securityHtml() {
    if (!root.JavisSetPassword) return "";
    var info_ = root.JavisInfo;
    return '<section class="ma-card ma-sec"><button type="button" class="ma-sec-h" data-sec="1" aria-expanded="' +
      (secOpen ? "true" : "false") + '">' + ic("shield") + '<span class="ma-nm">' + esc(t("macc.security")) + "</span>" +
      ic(secOpen ? "chevron-up" : "chevron-down") + "</button>" +
      (secOpen ? '<div class="ma-sec-b"><div class="ma-card-h"><div class="ma-nm">' + esc(t("macc.pw_title")) + "</div>" +
        (info_ ? info_.btn(t("info.more")) : "") + "</div>" + (info_ ? info_.body(esc(t("macc.pw_info"))) : "") +
        '<div class="ma-pw"></div></div>' : "") + "</section>";
  }
  function placeBackground() {
    var slot = page.querySelector(".ma-bg");
    if (!slot) return;
    if (!bgHost) {
      bgHost = document.createElement("div");
      root.JavisMemberBackground.mount(bgHost);
    }
    slot.appendChild(bgHost);
  }
  // AI accounts for staff (2026-12-22, ai-share-slot.js): the accounts this member uses or may add, drawn by the
  // plugin that runs it; empty without one. Kept across redraws like the form below.
  function placeAi() {
    var slot = page.querySelector(".ma-ai");
    if (!slot) return;
    if (!aiHost) {
      aiHost = document.createElement("div");
      root.JavisAiSlot.mountMember(aiHost);
    }
    slot.appendChild(aiHost);
  }
  function placeAgents() {
    var a = page.querySelector(".ma-ag"), b = page.querySelector(".ma-bots");
    if (a && root.JavisMemberAgents) {
      if (!agHost) { agHost = document.createElement("div"); root.JavisMemberAgents.mount(agHost); }
      a.appendChild(agHost);
    }
    if (b && root.JavisMemberBots) {
      if (!botHost) { botHost = document.createElement("div"); root.JavisMemberBots.mount(botHost); }
      b.appendChild(botHost);
    }
  }
  function placeForm() {
    var slot = page.querySelector(".ma-pw");
    if (!slot) return;
    if (!pwHost) {
      pwHost = document.createElement("div");
      root.JavisSetPassword.mount(pwHost, { mode: "change", onDone: function () { toast(t("macc.pw_done")); } });
    }
    slot.appendChild(pwHost);
  }
  function draw() {
    if (!page || !page.isConnected) return stop();
    var now = Date.now();
    var keep = document.activeElement && page.contains(document.activeElement) ? document.activeElement : null;
    var inForm = keep && pwHost && pwHost.contains(keep) ? keep : null;
    var spot = keep ? ["data-get", "data-copy", "data-cancel", "data-unlink", "data-all", "data-sec", "data-out", "data-row", "data-pp"].map(function (a) {
      return keep.hasAttribute(a) ? "[" + a + '="' + keep.getAttribute(a) + '"]' : "";
    }).filter(Boolean)[0] : "";
    page.innerHTML =
      // The profile picture card (profile-picture.js, 2026-12-20); the plain initial is the fallback when it is missing.
      (root.JavisProfilePicture ? '<div class="ma-pp"></div>'
        : '<section class="ma-card ma-prof"><span class="ma-av">' + esc((name || "?").charAt(0).toUpperCase()) + "</span>" +
          "<div><b>" + esc(name) + '</b><span class="ma-muted">' + esc(t("macc.role")) + "</span></div></section>") +
      '<button type="button" class="ma-btn ghost ma-out" data-out="1">' + ic("log-out") + "<span>" + esc(t("cs.ac_logout")) + "</span></button>" +
      (rows.length ? '<section class="ma-card ma-lines">' + rows.map(function (r) {
        return '<button type="button" class="ma-line" data-row="' + esc(r.id) + '">' + r.html() + "</button>";
      }).join("") + "</section>" : "") +
      '<div class="ma-st" role="group" aria-label="' + esc(t("macc.status")) + '">' + CHANNELS.map(chip).join("") + "</div>" +
      CHANNELS.map(function (ch) { return cardHtml(ch, now); }).join("") +
      (root.JavisAiSlot ? '<div class="ma-ai"></div>' : "") +
      (root.JavisMemberAgents ? '<div class="ma-ag"></div><div class="ma-bots"></div>' : "") +
      (root.JavisMemberBackground ? '<div class="ma-bg"></div>' : "") + securityHtml() + dangerHtml();
    placeForm();
    placeAgents();
    placeBackground();
    placeAi();
    if (inForm) try { inForm.focus(); } catch (e) {}
    var pp = page.querySelector(".ma-pp");
    if (pp) root.JavisProfilePicture.render(pp, { name: name, role: t("macc.role"), fresh: ppFresh });
    ppFresh = false;
    if (spot) { var el = page.querySelector(spot); if (el) try { el.focus(); } catch (e) {} }
    var live = CHANNELS.some(function (ch) { return codes[ch] && codes[ch].expires > now; });
    if (live && !ticker) ticker = setInterval(tick, 1000);
    if (live && !poller) poller = setInterval(poll, 4000);
    if (!live) stop();
  }
  function stop() {
    if (ticker) { clearInterval(ticker); ticker = 0; }
    if (poller) { clearInterval(poller); poller = 0; }
  }
  function tick() {
    if (!page || !page.isConnected) return stop();
    var now = Date.now(), ended = false;
    CHANNELS.forEach(function (ch) {
      var c = codes[ch];
      if (!c) return;
      var el = page.querySelector('[data-left="' + ch + '"]');
      if (c.expires <= now) ended = ended || !!el;
      else if (el) el.textContent = clock((c.expires - now) / 1000);
    });
    if (ended) draw();
  }
  async function poll() {
    var before = data.links.length;
    if (!(await loadLinks())) return;
    var got = false;
    CHANNELS.forEach(function (ch) {
      var c = codes[ch];
      if (c && linksOf(ch).length > c.had) { delete codes[ch]; got = true; toast(t("macc.just_linked", { ch: chName(ch) })); }
    });
    if (got || data.links.length !== before) draw();
  }

  async function getCode(ch) {
    busy[ch] = true; errs[ch] = ""; draw();
    var r = await post("/me/channel-link", { channel: ch });
    busy[ch] = false;
    if (r.ok && r.data.code) {
      codes[ch] = { code: r.data.code, expires: Date.now() + (r.data.expires_in || 600) * 1000, bot: r.data.bot || {},
                    had: linksOf(ch).length };
    } else {
      errs[ch] = r.data.error || t("macc.err");
      await loadLinks();
    }
    draw();
  }
  async function unlink(ch, chat) {
    var r = await post("/me/channel-links/remove", { channel: ch, chat_id: chat });
    if (!r.ok) toast(r.data.error || t("macc.err"), true);
    await loadLinks();
    draw();
  }
  async function unlinkAll() {
    var all = data.links.slice();
    askAll = false;
    var failed = 0;
    for (var i = 0; i < all.length; i++) {
      var r = await post("/me/channel-links/remove", { channel: all[i].channel, chat_id: all[i].chat_id });
      if (!r.ok) failed++;
    }
    if (failed) toast(t("macc.err"), true);
    await loadLinks();
    draw();
  }

  function onClick(e) {
    var b = e.target.closest("button[data-get], button[data-copy], button[data-cancel], button[data-unlink], button[data-all], button[data-row], button[data-sec], button[data-out]");
    if (!b || !page.contains(b) || b.disabled) return;
    if (b.dataset.out) return signOut(b);
    if (b.dataset.sec) { secOpen = !secOpen; return draw(); }
    if (b.dataset.get) return getCode(b.dataset.get);
    if (b.dataset.cancel) { delete codes[b.dataset.cancel]; return draw(); }
    if (b.dataset.unlink) return unlink(b.dataset.unlink, b.dataset.chat);
    if (b.dataset.all === "ask") { askAll = true; return draw(); }
    if (b.dataset.all === "no") { askAll = false; return draw(); }
    if (b.dataset.all === "go") return unlinkAll();
    if (b.dataset.row) {
      var r = rows.filter(function (x) { return x.id === b.dataset.row; })[0];
      if (r) r.onClick(b);
      return;
    }
    if (b.dataset.copy) {
      var c = codes[b.dataset.copy];
      if (!c) return;
      try { navigator.clipboard.writeText(c.code); } catch (er) {}
      var sp = b.querySelector("span");
      if (sp) { sp.textContent = t("macc.copied"); setTimeout(function () { if (sp.isConnected) sp.textContent = t("macc.copy"); }, 1500); }
    }
  }

  async function render(el) {
    stop();
    ppFresh = true;
    bgHost = null;      // a new page loads the account's background work afresh
    aiHost = null;      // and its AI accounts
    agHost = botHost = null;
    page = document.createElement("div");
    page.className = "ma-page";
    el.innerHTML = "";
    el.appendChild(page);
    page.addEventListener("click", onClick);
    var me = await getJson("/me/prefs");
    name = (me.data && me.data.name) || (root.JavisAccount && root.JavisAccount.user()) || "";
    await loadLinks();
    draw();
  }

  // The account picks its language on the rail (console.js memberLang): redraw in place, so the page does not keep the
  // words of the language it was drawn in until the next visit.
  if (root.addEventListener) root.addEventListener("javis:i18n", function () { if (page && page.isConnected) draw(); });

  root.JavisMemberAccount = {
    render: render,
    // Another feature's row on this page (D7's "Arrange menu"): {id, html: () => inner HTML, onClick: (button) => {}}.
    addRow: function (row) {
      if (!row || !row.id || rows.some(function (r) { return r.id === row.id; })) return;
      rows.push(row);
      if (page && page.isConnected) draw();
    },
  };
})(typeof window !== "undefined" ? window : null);
