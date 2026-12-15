/* Facebook Messenger card on the Apps page (0.311.0).
 *
 * The Messenger channel already answered a Page inbox; what owners got stuck on was the setup on Meta's side (user token
 * instead of Page token, short-lived token, webhook without the `messages` field, missing permissions). This card takes the
 * four things an owner can copy from developers.facebook.com and lets the server (server/messenger_setup.py) do the rest:
 * Page token, app webhook, Page subscription. It then shows a checklist, and each saved Page has Check and Repair buttons.
 *
 * 0.332.0 (owner, 2026-10-26: "lạc quẻ"): Messenger used to be its own section under the connected list, with the form
 * opening inside the page. It now follows the page's own frame like every other service: a card in the "Available" grid
 * (`catCard`), the form in the shared connection dialog (`window.JavisConnModal`, from console.js), and the connected
 * Pages as one card in the "Connected" list (`mount`), drawn only once a Page is connected.
 *
 * 0.434.0: Log in with Facebook. The form now asks for the App ID and App secret only; the button opens Facebook's login in
 * a new tab, the card polls /messenger/oauth/result until the Pages arrive, the owner ticks Pages and picks how comments
 * are handled, and /messenger/oauth/finish connects them (server/messenger_oauth.py). Facebook's COOP header cuts the
 * opener link, so the card polls instead of waiting for a postMessage. Pasting a token is still there, folded away.
 * Each connected Page has a comment mode: off, inbox (the owner answers) or reply (the bot answers publicly).
 *
 * The server never sends a token back; the form fields are cleared after a submit. Render helpers are pure (tested with node). */
(function () {
  "use strict";
  // Key boxes: masked text, not type=password (style.css [data-secret]).
  var SECRET = 'type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false"';

  function tw(key, vars) {
    var s = (typeof window !== "undefined" && window.t) ? window.t(key, vars) : key;
    if (vars) {
      s = String(s).replace(/\{(\w+)\}/g, function (m, name) {
        return Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : m;
      });
    }
    return s;
  }
  // The "Connected" heading counts MCP accounts (data-n, drawn by console.js) plus what the built-in cards add,
  // each under its own data-* key (github-connect.js: data-gh, messenger-connect.js: data-fb), so neither card
  // overwrites the other's share. Returns the new total.
  function addToConnCount(key, n) {
    var cnt = document.getElementById("connCount");
    if (!cnt) return 0;
    cnt.setAttribute("data-" + key, String(n));
    var total = 0;
    for (var i = 0; i < cnt.attributes.length; i++) {
      if (cnt.attributes[i].name.indexOf("data-") === 0) total += parseInt(cnt.attributes[i].value, 10) || 0;
    }
    cnt.textContent = tw("cs.cn_account_n", { so: total });
    return total;
  }
  function esc(t) {
    return String(t == null ? "" : t).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  var ic = function (n) { return (typeof window !== "undefined" && window.ic) ? window.ic(n) : ""; };
  function infoBtn() { var J = typeof window !== "undefined" && window.JavisInfo; return J ? J.btn(tw("info.more")) : ""; }
  function infoBody(html) {
    var J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.body(html) : '<div class="info-body">' + html + "</div>";
  }
  function icon(name) {
    return typeof window !== "undefined" && typeof window.ic === "function" ? window.ic(name) : "";
  }
  // Guides on GitHub (0.436.1): the Vietnamese interface opens docs/, every other language docs/en/.
  var GUIDE = { full: ["31-messenger.md", "31-messenger.md"], steps: ["31-messenger-tung-buoc.md", "31-messenger-step-by-step.md"] };
  function guideUrl(which) {
    var vi = typeof window !== "undefined" && window.JavisI18n && window.JavisI18n.lang() === "vi";
    var g = GUIDE[which];
    return "https://git.javisos.com/javis-os/blob/docs/" + (vi ? g[0] : "en/" + g[1]);
  }
  function guideLink(which, key) {
    return '<a class="msc-guide" href="' + esc(guideUrl(which)) + '" target="_blank" rel="noopener">' + esc(tw(key)) + " ↗</a>";
  }
  function brain() {
    try { return (window.currentBrainPath && window.currentBrainPath()) || ""; } catch (e) { return ""; }
  }

  // One checklist row: ok true = green, false = red, null = warning that does not stop the bot.
  function checklistHtml(chk) {
    var items = (chk && chk.items) || [];
    if (!items.length) return "";
    return '<div class="msc-checks">' + items.map(function (i) {
      var cls = i.ok === true ? "ok" : (i.ok === false ? "bad" : "warn");
      var mark = icon(i.ok === true ? "check" : (i.ok === false ? "x" : "triangle-alert"));
      return '<div class="msc-row ' + cls + '"><span class="msc-mark">' + mark + "</span>"
        + '<div class="msc-row-main"><div class="msc-row-label">' + esc(i.label)
        + (i.detail ? ' <span class="msc-row-detail">' + esc(i.detail) + "</span>" : "") + "</div>"
        + (i.ok !== true && i.fix ? '<div class="msc-row-fix">' + esc(i.fix) + "</div>" : "")
        + "</div></div>";
    }).join("") + "</div>";
  }

  function summaryHtml(chk) {
    if (!chk || !chk.items) return "";
    var bad = chk.items.filter(function (i) { return i.ok === false; }).length;
    return '<div class="msc-sum ' + (bad ? "bad" : "ok") + '">'
      + esc(bad ? tw("msc.sum_bad", { n: bad }) : tw("msc.sum_ok")) + "</div>";
  }

  // The apps one Meta connection covers (0.446.0, owner 03/11/2026: the card is "Meta", not just Messenger, with the
  // apps beside it). WhatsApp is not one of them (owner, same day): it has its own number, token and webhook, so it
  // stays its own channel. Facebook, Messenger and Instagram (0.447.0, through the Page) work; Threads is drawn faded
  // with a "coming" tooltip.
  var META_APPS = [["facebook", true], ["messenger", true], ["instagram", true], ["threads", true]];
  function appsHtml(size) {
    var I = typeof window !== "undefined" && window.Icons;
    if (!I || !I.kenh) return "";
    return '<span class="msc-apps">' + META_APPS.map(function (x) {
      var name = I.kenhNhan ? I.kenhNhan(x[0]) : x[0];
      return '<span class="msc-app' + (x[1] ? "" : " soon") + '" title="' + esc(x[1] ? name : tw("msc.app_soon", { app: name })) + '">'
        + I.kenh(x[0], { size: size || "18px" }) + "</span>";
    }).join("") + "</span>";
  }

  function igLogo(size) {
    var I = typeof window !== "undefined" && window.Icons;
    return I && I.kenh ? I.kenh("instagram", { size: size }) : "";
  }
  function pageLogo(size) {
    var I = typeof window !== "undefined" && window.Icons;
    return I && I.kenh ? I.kenh("facebook", { size: size }) : ic("message-circle");
  }

  // `pick`: draw the tick box of the bulk disconnect (only in the Pages dialog, when there are two or more).
  function accountHtml(a, pick) {
    var bots = (a.bots || []);
    var botTxt = bots.length
      ? bots.map(function (b) { return esc(b.name) + (b.enabled ? "" : " (" + esc(tw("msc.bot_off")) + ")"); }).join(", ")
      : esc(tw("msc.no_bot"));
    var name = a.page_name || a.label || a.page_id;
    return '<div class="lv-card msc-acc" data-id="' + esc(a.id) + '">'
      + '<div class="lv-top"><div class="lv-name">' + (pick ? pickBoxHtml(name) : "") + '<span class="lv-ic">' + pageLogo("20px")
      + "</span><b>" + esc(name) + "</b></div></div>"
      + '<div class="lv-meta">Page ID ' + esc(a.page_id) + (a.app_id ? " · App ID " + esc(a.app_id) : "")
      + " · " + esc(tw("msc.bots")) + ": " + botTxt + "</div>"
      + '<div class="si-field msc-field msc-cmt-row"><label>' + esc(tw("msc.cmt_label")) + infoBtn() + "</label>"
      + infoBody(esc(tw("msc.cmt_how")))
      + commentSelect(a.comments || "inbox", "data-act-mode") + "</div>"
      + privateReplyHtml(a)
      + igRowHtml(a.instagram || {}, true)
      + '<div class="lv-actions msc-acts">' + actBtn("check", "msc.check", "circle-check") + actBtn("repair", "msc.repair", "wrench")
      + actBtn("renew", "msc.renew", "key-round") + actBtn("remove", "msc.remove", "unplug", "msc-del") + "</div>"
      + '<div class="msc-slot"></div></div>';
  }

  // Bulk disconnect (2026-12-15): a shop moving dozens of Pages to another Meta app, or starting over, had to press the
  // red button and confirm once per Page. Each card gets a tick box; the bar above the list ticks every card the search
  // shows and disconnects the ticked ones through the same per-account delete as the red button, one after another.
  function pickBoxHtml(name) {
    return '<label class="msc-tick"><input type="checkbox" data-pick aria-label="' + esc(tw("msc.bulk_pick", { page: name }))
      + '"></label>';
  }
  function bulkBarHtml() {
    return '<div class="msc-bulk"><label class="msc-bulk-all"><input type="checkbox" data-bulk-all> '
      + esc(tw("msc.bulk_all")) + "</label>"
      + '<button type="button" class="s-btn-ghost msc-bulk-rm" data-bulk-remove disabled>' + icon("unplug")
      + ' <span class="msc-bulk-n">' + esc(tw("msc.bulk_remove", { n: 0 })) + "</span></button></div>";
  }

  // One card action as an icon button (owner, 2026-12-14: four worded buttons wrapped onto two rows on a phone and
  // looked heavy). The name stays in title (hover) and aria-label (screen readers); what it did shows in the slot below.
  function actBtn(act, key, iconName, cls) {
    var label = esc(tw(key));
    return '<button class="s-btn-ghost msc-ib' + (cls ? " " + cls : "") + '" type="button" data-act="' + act + '" title="'
      + label + '" aria-label="' + label + '">' + icon(iconName) + "</button>";
  }

  // Whether the Page's bot may send a commenter one private message (2026-11-30, bot_private_reply on the server).
  // Shown only while the bot answers comments: in the other modes there is no bot turn to send it.
  function privateReplyHtml(a) {
    if ((a.comments || "inbox") !== "reply") return "";
    var on = !!a.private_reply;
    return '<div class="si-field msc-field msc-pr-row"><label>' + esc(tw("msc.pr_label")) + infoBtn() + "</label>"
      + infoBody(esc(tw("msc.pr_how")))
      + '<select class="js-input msc-pr" data-act-pr="1">'
      + '<option value="1"' + (on ? " selected" : "") + ">" + esc(tw("msc.pr_on")) + "</option>"
      + '<option value="0"' + (on ? "" : " selected") + ">" + esc(tw("msc.pr_off")) + "</option></select></div>";
  }

  // The Page's Instagram (0.447.0): on / off when one is connected, else how to connect it.
  // `canConnect`: a Page card, where "not linked" gets a button that opens the login with Instagram already highlighted.
  function igRowHtml(ig, canConnect) {
    var I = typeof window !== "undefined" && window.Icons;
    var logoIg = I && I.kenh ? I.kenh("instagram", { size: "18px" }) : "";
    if (!ig.id) {
      return '<div class="lv-meta msc-ig-none">' + logoIg + " " + esc(tw("msc.ig_none")) + infoBtn()
        + (canConnect ? ' <button class="s-btn-ghost msc-ig-add" type="button" data-act="ig_connect">'
          + esc(tw("msc.ig_connect")) + "</button>" : "") + "</div>"
        + infoBody(esc(tw("msc.ig_none_how")));
    }
    return '<div class="si-field msc-field msc-ig-row"><label>' + logoIg + " Instagram "
      + (ig.username ? "@" + esc(ig.username) : esc(ig.id)) + "</label>"
      + '<select class="js-input msc-ig" data-act-ig="1">'
      + '<option value="1"' + (ig.on ? " selected" : "") + ">" + esc(tw("msc.ig_on")) + "</option>"
      + '<option value="0"' + (ig.on ? "" : " selected") + ">" + esc(tw("msc.ig_off")) + "</option></select></div>";
  }

  // Literal keys so the i18n test can see every one of them.
  var FIELD_TEXT = {
    page_id: ["msc.f_page_id", "msc.f_page_id_how"],
    app_id: ["msc.f_app_id", "msc.f_app_id_how"],
    app_secret: ["msc.f_app_secret", "msc.f_app_secret_how"],
    token: ["msc.f_token", "msc.f_token_how"],
  };
  function field(key, type, ph) {
    var txt = FIELD_TEXT[key];
    return '<div class="si-field msc-field"><label>' + esc(tw(txt[0])) + infoBtn() + "</label>"
      + infoBody(esc(tw(txt[1])))
      + '<input class="js-input" data-f="' + key + '" ' + (type === "password" ? SECRET : 'type="' + type + '" autocomplete="off" spellcheck="false"')
      + (ph ? ' placeholder="' + esc(ph) + '"' : "") + "></div>";
  }

  // How the Page's comments are handled. Literal keys so the i18n test can see every one of them.
  var CMT_TEXT = { off: "msc.cmt_off", inbox: "msc.cmt_inbox", reply: "msc.cmt_reply" };
  function commentSelect(value, attr) {
    return '<select class="js-input msc-cmt" ' + attr + '="1">' + ["inbox", "reply", "off"].map(function (k) {
      return '<option value="' + k + '"' + (k === value ? " selected" : "") + ">" + esc(tw(CMT_TEXT[k])) + "</option>";
    }).join("") + "</select>";
  }

  // An address the owner pastes into the Meta app, with a Copy button.
  function copyRow(labelKey, howKey, value) {
    return '<div class="si-field msc-field msc-copy"><label>' + esc(tw(labelKey)) + infoBtn() + "</label>"
      + infoBody(esc(tw(howKey)))
      + '<div class="msc-copy-row"><input class="js-input" type="text" readonly value="' + esc(value || "") + '">'
      + '<button class="s-btn-ghost" type="button" data-copy="' + esc(value || "") + '">' + esc(tw("msc.copy")) + "</button></div></div>";
  }

  // Apps a connected Page already uses, whose App secret the server kept (27/11/2026, owner: "tái sử dụng ... app ID
  // của kết nối hiện tại ... để chọn thêm các fanpage khác"). One chip per app fills the App ID; the secret stays on the
  // server, so adding a Page is just signing in again.
  function savedAppsHtml(apps) {
    if (!apps || !apps.length) return "";
    return '<div class="msc-saved"><div class="lv-meta">' + esc(tw("msc.saved_apps")) + infoBtn() + "</div>"
      + infoBody(esc(tw("msc.saved_apps_how")))
      + '<div class="conn-accounts">' + apps.map(function (a) {
        var pages = (a.pages || []).filter(Boolean).join(", ");
        return '<button class="conn-chip" type="button" data-f-app="' + esc(a.app_id) + '" title="' + esc(pages) + '">'
          + "App " + esc(a.app_id) + (pages ? " · " + esc(pages) : "") + "</button>";
      }).join("") + "</div></div>";
  }
  function savedApp(apps, appId) {
    return !!appId && (apps || []).some(function (a) { return a.app_id === appId; });
  }

  // One choice card of "what to connect": a radio with a logo, a name and one short line.
  function modeHtml(value, on, logoHtml, titleKey, descKey) {
    return '<label class="msc-mode"><input type="radio" name="msc-mode" value="' + value + '"' + (on ? " checked" : "") + ">"
      + '<span class="msc-mode-ic">' + logoHtml + '</span><span class="msc-mode-t"><b>' + esc(tw(titleKey)) + "</b>"
      + "<small>" + esc(tw(descKey)) + "</small></span></label>";
  }

  function formHtml(setup, preset) {
    var https = setup && setup.https;
    var ig = !!(preset && preset.ig);
    return '<div class="msc-form">'
      + '<div class="msc-form-head"><b>' + esc(tw("msc.form_head")) + "</b>" + infoBtn() + guideLink("full", "msc.guide") + "</div>"
      + infoBody(esc(tw("msc.form_how_login")))
      + (https ? "" : '<div class="msc-warn">' + esc(tw("msc.need_https")) + infoBtn() + "</div>"
        + infoBody(esc(tw("msc.need_https_how"))))
      + copyRow("msc.redirect", "msc.redirect_how", setup && setup.oauth_redirect)
      + copyRow("msc.privacy", "msc.privacy_how", setup && setup.privacy_url)
      // 0.436.2: the same webhook address and verify token the Chatbot form shows. Connect registers the webhook by
      // itself; these are for setting it by hand in the Meta app when that fails, without leaving this card.
      + copyRow("msc.webhook", "msc.webhook_how", setup && setup.webhook_url)
      + copyRow("msc.verify", "msc.verify_how", setup && setup.verify_token)
      + savedAppsHtml(setup && setup.apps)
      + '<div class="msc-grid">'
      + field("app_id", "text", "987654321098765")
      + field("app_secret", "password", "")
      + "</div>"
      + '<div class="si-field msc-field"><label>' + esc(tw("msc.cmt_label")) + infoBtn() + "</label>"
      + infoBody(esc(tw("msc.cmt_how")) + " " + esc(tw("msc.cmt_new_only")))
      + commentSelect("inbox", "data-f-cmt") + "</div>"
      // What to connect, then ONE login button (2026-12-15, replacing the 29/11 "Instagram on every login"): a new Meta
      // app has no Instagram permission yet, and asking for it made Facebook refuse the very first login with "Invalid
      // Scopes" in its own tab. Two choice cards, Messenger (what every app has) picked by default; `preset.ig` (the
      // "Connect Instagram" button on a Page card) picks the second. No Cancel button: the dialog has its X.
      + '<div class="si-field msc-field"><label>' + esc(tw("msc.mode_label")) + infoBtn() + "</label>"
      + infoBody(esc(tw("msc.scopes_how")))
      + '<div class="msc-modes" role="radiogroup">'
      + modeHtml("m", !ig, pageLogo("22px"), "msc.mode_m", "msc.mode_m_d")
      + modeHtml("ig", ig, igLogo("22px"), "msc.mode_ig", "msc.mode_ig_d") + "</div></div>"
      + '<button class="s-btn msc-login" type="button" data-f="login"' + (https ? "" : " disabled") + ">"
      + esc(tw("msc.login")) + "</button>"
      + '<div class="lv-msg msc-login-msg" role="status" data-f="login-msg"></div>'
      + '<div class="msc-pick"></div>'
      // The 0.311.0 paste flow, kept for anyone who already has a token. Folded so the login is the obvious path.
      + '<button class="msc-link msc-manual-toggle" type="button" data-f="manual">' + esc(tw("msc.manual")) + "</button>"
      + '<div class="msc-manual" hidden>'
      + '<div class="msc-form-head"><b>' + esc(tw("msc.manual_head")) + "</b>" + infoBtn() + guideLink("steps", "msc.guide_steps") + "</div>"
      + infoBody(esc(tw("msc.form_how")))
      + '<div class="msc-grid">'
      + field("page_id", "text", "123456789012345")
      + field("token", "password", "EAA...")
      + "</div>"
      + '<div class="si-field msc-field"><label>' + esc(tw("msc.f_label")) + "</label>"
      + '<input class="js-input" data-f="label" type="text" autocomplete="off" value="' + esc(preset && preset.label || "") + '"></div>'
      + '<div class="lv-form-act"><button class="s-btn" type="button" data-f="go"' + (https ? "" : " disabled") + ">"
      + esc(tw("msc.connect")) + "</button>"
      + '<span class="lv-msg" role="status" data-f="go-msg"></span></div></div>'
      + '<div class="msc-slot"></div></div>';
  }

  // The Pages Facebook returned, to tick. Every Page starts ticked: most owners connect all of them.
  // `focus`: the Page id a card's "Connect Instagram" came from. It is already connected, so without this it would come
  // back unticked and the login would connect nothing (or another Page); it is ticked and the "pick more" note dropped.
  function pickHtml(pages, focus) {
    if (!pages || !pages.length) return "";
    focus = focus ? String(focus) : "";
    var hasFocus = focus && pages.some(function (pg) { return String(pg.id) === focus; });
    return '<div class="msc-pick-list"><div class="msc-form-head"><b>' + esc(tw("msc.pick_head", { n: pages.length })) + "</b></div>"
      // A Page this Javis already has comes back unticked and tagged, so signing in again to add one Page does not
      // redo the others; ticking it anyway refreshes its token. When every Page is already connected, Facebook
      // reused the earlier choice: say how to pick more.
      + (!hasFocus && pages.every(function (pg) { return pg.connected; }) ? '<div class="lv-note">' + esc(tw("msc.pick_all_old")) + "</div>" : "")
      + pages.map(function (pg) {
        return '<label class="msc-pick-row"><input type="checkbox" data-page="' + esc(pg.id) + '"' + (!pg.connected || (hasFocus && String(pg.id) === focus) ? " checked" : "") + ">"
          + (pg.picture ? '<img class="msc-pick-pic" alt="" src="' + esc(pg.picture) + '">' : '<span class="msc-pick-pic">' + logo("20px") + "</span>")
          + '<span class="msc-pick-name"><b>' + esc(pg.name || pg.id) + "</b>"
          + (pg.connected ? ' <span class="cb-st-chip">' + esc(tw("msc.pick_connected")) + "</span>" : "")
          + '<span class="lv-meta">Page ID ' + esc(pg.id)
          + (pg.ig_username ? " · Instagram @" + esc(pg.ig_username) : "") + "</span></span></label>";
      }).join("")
      + '<div class="lv-form-act"><button class="s-btn" type="button" data-f="finish">' + esc(tw("msc.finish")) + "</button>"
      + '<span class="lv-msg" role="status" data-f="finish-msg"></span></div></div>';
  }

  // One block per Page after finish: its checklist, or why it failed.
  function resultsHtml(results) {
    return (results || []).map(function (r) {
      return '<div class="msc-result"><div class="msc-form-head"><b>' + esc(r.page_name || r.page_id) + "</b></div>"
        + (r.ok ? summaryHtml(r.check) + checklistHtml(r.check)
          + (r.repair_errors && r.repair_errors.length ? '<div class="lv-note">' + r.repair_errors.map(esc).join("<br>") + "</div>" : "")
          : '<div class="lv-note">' + esc(r.error || tw("msc.err_net")) + "</div>") + "</div>";
    }).join("");
  }

  async function api(url, body) {
    try {
      var r = await fetch(url, body === undefined ? undefined : {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      return await r.json();
    } catch (e) { return { ok: false, error: tw("msc.err_net") }; }
  }

  function logo(size) {
    var I = typeof window !== "undefined" && window.Icons;
    // The Meta mark, not the Messenger bubble (owner, 2026-11-01): this card covers messages, comments and posting.
    return I && I.kenh ? I.kenh("meta", { size: size }) : ic("message-circle");
  }

  // The card in the "Available" grid, same frame as the catalog cards. `category` is the catalog's own key for
  // messaging services (console.js passes the one Zalo carries), so the category filter keeps working.
  function catCard(category) {
    return '<div class="cat-card msc-cat" data-cat="' + esc(category || "") + '">'
      + '<div class="cat-ico">' + logo("28px") + "</div>"
      + '<div class="cat-name">' + esc(tw("msc.head")) + ' <span class="prov-kind">' + esc(tw("msc.badge")) + "</span>"
      + infoBtn() + "</div>"
      + appsHtml("18px")
      + '<div class="cat-desc j-clamp2">' + esc(tw("msc.card_desc")) + "</div>"
      + infoBody(esc(tw("msc.intro")))
      + '<div class="msc-cat-act"><button class="gcard-btn" type="button" data-msc-open="1">' + esc(tw("msc.add")) + "</button>"
      + '<button class="gcard-btn ghost" type="button" data-th-open="1">' + esc(tw("th.add")) + "</button></div></div>";
  }

  // ---- Threads (0.448.0): its own login on threads.net, its own app id and secret, replies by webhook ----
  var TH_COPY = [["th.redirect", "th.redirect_how", "redirect_url"], ["th.uninstall", "th.uninstall_how", "uninstall_url"],
                 ["th.delete", "th.delete_how", "delete_url"], ["th.webhook", "th.webhook_how", "webhook_url"],
                 ["th.verify", "th.verify_how", "verify_token"]];

  function thFormHtml(ts) {
    var https = ts && ts.https;
    return '<div class="msc-form th-form">'
      + '<div class="msc-form-head"><b>' + esc(tw("th.form_head")) + "</b>" + infoBtn() + "</div>"
      + infoBody(esc(tw("th.form_how")))
      + (https ? "" : '<div class="msc-warn">' + esc(tw("msc.need_https")) + "</div>")
      + TH_COPY.map(function (x) { return copyRow(x[0], x[1], ts && ts[x[2]]); }).join("")
      + '<div class="msc-grid">'
      + '<div class="si-field msc-field"><label>' + esc(tw("th.f_app_id")) + infoBtn() + "</label>" + infoBody(esc(tw("th.f_app_id_how")))
      + '<input class="js-input" data-th="app_id" type="text" autocomplete="off" spellcheck="false"></div>'
      + '<div class="si-field msc-field"><label>' + esc(tw("th.f_app_secret")) + "</label>"
      + '<input class="js-input" data-th="app_secret" type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false"></div>'
      + "</div>"
      + '<div class="si-field msc-field"><label>' + esc(tw("th.cmt_label")) + infoBtn() + "</label>" + infoBody(esc(tw("th.cmt_how")))
      + commentSelect("inbox", "data-th-cmt") + "</div>"
      + '<div class="lv-form-act"><button class="s-btn" type="button" data-th="login"' + (https ? "" : " disabled") + ">"
      + esc(tw("th.login")) + "</button>"
      + '<span class="lv-msg" role="status" data-th="msg"></span></div>'
      + '<div class="msc-slot"></div></div>';
  }

  function thAccHtml(a, pick) {
    var bots = (a.bots || []);
    var botTxt = bots.length
      ? bots.map(function (b) { return esc(b.name) + (b.enabled ? "" : " (" + esc(tw("msc.bot_off")) + ")"); }).join(", ")
      : esc(tw("msc.no_bot"));
    var I = typeof window !== "undefined" && window.Icons;
    var name = a.username ? "@" + a.username : (a.label || a.user_id);
    return '<div class="lv-card msc-acc th-acc" data-id="' + esc(a.id) + '">'
      + '<div class="lv-top"><div class="lv-name">' + (pick ? pickBoxHtml(name) : "") + '<span class="lv-ic">'
      + (I && I.kenh ? I.kenh("threads", { size: "20px" }) : "") + "</span><b>" + esc(name) + "</b></div></div>"
      + '<div class="lv-meta">Threads · ' + esc(tw("msc.bots")) + ": " + botTxt + "</div>"
      + '<div class="si-field msc-field"><label>' + esc(tw("th.cmt_label")) + "</label>"
      + commentSelect(a.comments || "inbox", "data-th-mode") + "</div>"
      + '<div class="lv-actions msc-acts">' + actBtn("th_check", "msc.check", "circle-check")
      + actBtn("th_renew", "th.relogin", "refresh-cw") + actBtn("remove", "msc.remove", "unplug", "msc-del") + "</div>"
      + '<div class="msc-slot"></div></div>';
  }

  async function openThreadsForm() {
    var M = typeof window !== "undefined" && window.JavisConnModal;
    if (!M) return;
    if (!thSetup) await load();
    var m = M.open(M.head(esc(tw("th.dialog_head"))) + '<div class="conn-form">' + thFormHtml(thSetup || {}) + "</div>", 640);
    var form = m.querySelector(".th-form");
    wireCopy(form);
    form.querySelector('[data-th="login"]').onclick = function () { thLogin(form); };
  }

  // Same tab trick as Log in with Facebook: open the tab inside the click, point it at threads.net once the server
  // accepted the app id and secret, then poll until the account is saved.
  async function thLogin(form) {
    var msg = form.querySelector('[data-th="msg"]');
    var btn = form.querySelector('[data-th="login"]');
    var appId = (form.querySelector('[data-th="app_id"]').value || "").trim();
    var secret = (form.querySelector('[data-th="app_secret"]').value || "").trim();
    if (!appId || !secret) { msg.textContent = tw("th.need_app"); return; }
    var win = null;
    try { win = window.open("about:blank", "_blank"); } catch (e) { win = null; }
    btn.disabled = true;
    msg.textContent = tw("msc.working");
    var r = await api("/threads/oauth/start", { app_id: appId, app_secret: secret, brain: brain(),
      comments: form.querySelector("[data-th-cmt]").value });
    if (!r.ok) {
      btn.disabled = false;
      msg.textContent = r.error || tw("msc.err_net");
      if (win) try { win.close(); } catch (e) {}
      return;
    }
    form.querySelector('[data-th="app_secret"]').value = "";
    if (win) { try { win.location.href = r.url; } catch (e) { win = null; } }
    msg.innerHTML = esc(tw("th.waiting")) + (win ? "" : ' <a href="' + esc(r.url) + '" target="_blank" rel="noopener">'
      + esc(tw("th.open")) + "</a>");
    var until = Date.now() + 15 * 60 * 1000;
    while (Date.now() < until && form.isConnected) {
      await sleep(2000);
      var st = await api("/threads/oauth/result?state=" + encodeURIComponent(r.state));
      if (!st || st.status === "pending" || st.status === "ready") continue;
      btn.disabled = false;
      if (st.status !== "saved") { msg.textContent = st.error || tw("msc.err_net"); return; }
      msg.textContent = tw("th.done", { user: (st.account && st.account.username) || "" });
      await load();
      return;
    }
    btn.disabled = false;
    if (form.isConnected) msg.textContent = tw("msc.expired");
  }

  // The connected Pages, as one card in the "Connected" list. Empty string when nothing is connected yet.
  function groupHtml(accounts, threads) {
    accounts = accounts || [];
    threads = threads || [];
    if (!accounts.length && !threads.length) return "";
    var chips = (accounts.length ? '<span class="cb-st-chip">' + esc(tw("msc.pages_n", { n: accounts.length })) + "</span>" : "")
      + (threads.length ? '<span class="cb-st-chip">' + esc(tw("th.n", { n: threads.length })) + "</span>" : "");
    return '<div class="prov-card conn-card msc-group">'
      + '<div class="prov-head"><span class="conn-ico">' + logo("24px") + "</span>"
      + '<div class="prov-info"><div class="prov-name">' + esc(tw("msc.head")) + infoBtn() + "</div>"
      + appsHtml("16px")
      + '<div class="prov-status j-clamp2">' + esc(tw("msc.card_desc")) + "</div>"
      + infoBody(esc(tw("msc.intro"))) + "</div></div>"
      // The Pages open in a popup (owner, 28/10/2026, same as the bot cards on the Chatbot page): a shop can connect many
      // Pages, and one full card each stretched the Apps page. The card keeps one compact row with the count.
      + '<button type="button" class="cb-st msc-more" data-msc-pages aria-haspopup="dialog"><span class="cb-st-chips">'
      + chips + "</span>"
      + '<span class="cb-st-more">' + esc(tw("msc.view")) + " " + icon("chevron-right") + "</span></button>"
      + '<div class="conn-accounts"><button class="conn-chip add" type="button" data-msc-open="1">＋ '
      + esc(tw("msc.add_more")) + "</button>"
      + '<button class="conn-chip add" type="button" data-th-open="1">＋ Threads</button></div></div>';
  }

  var setup = null, host = null, thSetup = null;

  async function load() {
    var b = brain(), q = b ? "?brain=" + encodeURIComponent(b) : "";
    var both = await Promise.all([api("/messenger/setup" + q), api("/threads/setup" + q)]);
    setup = both[0];
    thSetup = both[1] && both[1].ok ? both[1] : { accounts: [] };
    if (!host) return setup;
    if (!setup || !setup.ok) {
      host.innerHTML = '<div class="lv-note">' + esc((setup && setup.error) || tw("msc.err_net")) + "</div>";
      return setup;
    }
    var accounts = setup.accounts || [];
    var threads = thSetup.accounts || [];
    host.innerHTML = groupHtml(accounts, threads);
    // A Page counts as a connection: in the heading, and the "nothing connected yet" line must not sit on top of it.
    var total = addToConnCount("fb", accounts.length + threads.length);
    var empty = document.querySelector("#connList > .mp-empty");
    if (empty) empty.hidden = total > 0;
    host.querySelectorAll("[data-msc-open]").forEach(function (b) { b.onclick = function () { openForm(null); }; });
    host.querySelectorAll("[data-th-open]").forEach(function (b) { b.onclick = function () { openThreadsForm(); }; });
    var more = host.querySelector("[data-msc-pages]");
    if (more) more.onclick = function () { openPages(); };
    return setup;
  }

  // Every connected Page with its Check / Repair / Renew buttons, in the dialog this page opens for every service.
  function openPages() {
    var M = typeof window !== "undefined" && window.JavisConnModal;
    var accounts = (setup && setup.accounts) || [];
    var threads = (thSetup && thSetup.accounts) || [];
    if (!M || (!accounts.length && !threads.length)) return;
    var total = accounts.length + threads.length;
    var bulk = total > 1;
    // Search box (owner, 2026-12-14): a shop with dozens of Pages could only scroll. It sits between the title and the
    // list, outside the scrolling part, so it stays in view; a few Pages fit on screen and need none.
    var m = M.open(M.head(esc(tw("msc.pages_head", { n: total })))
      + (total > 4 ? '<input type="search" class="mp-filter msc-q" autocomplete="off" spellcheck="false" placeholder="'
        + esc(tw("msc.search_ph")) + '" aria-label="' + esc(tw("msc.search_ph")) + '">' : "")
      + (bulk ? bulkBarHtml() : "")
      + '<div class="conn-form msc-list">' + accounts.map(function (a) { return accountHtml(a, bulk); }).join("")
      + threads.map(function (a) { return thAccHtml(a, bulk); }).join("")
      + '<div class="lv-meta msc-none" hidden>' + esc(tw("msc.search_none")) + "</div></div>", 680);
    wireSearch(m, accounts.concat(threads));
    wireBulk(m);
    m.querySelectorAll(".msc-acc").forEach(function (card) {
      card.querySelectorAll("[data-act]").forEach(function (btn) {
        btn.onclick = function () { act(card, card.dataset.id, btn.dataset.act); };
      });
      var igSel = card.querySelector("[data-act-ig]");
      if (igSel) igSel.onchange = async function () {
        var slot = card.querySelector(".msc-slot");
        var r = await api("/messenger/instagram", { account_id: card.dataset.id, on: igSel.value === "1" });
        slot.innerHTML = '<div class="lv-meta">' + esc(r.ok ? tw("msc.ig_saved") : (r.error || tw("msc.err_net"))) + "</div>";
        if (r.ok) load();
      };
      var prSel = card.querySelector("[data-act-pr]");
      if (prSel) prSel.onchange = async function () {
        var slot = card.querySelector(".msc-slot");
        var r = await api("/messenger/private-reply", { account_id: card.dataset.id, on: prSel.value === "1" });
        slot.innerHTML = '<div class="lv-meta">' + esc(r.ok ? tw("msc.pr_saved") : (r.error || tw("msc.err_net"))) + "</div>";
        if (r.ok) load();
      };
      var thSel = card.querySelector("[data-th-mode]");
      if (thSel) thSel.onchange = async function () {
        var slot = card.querySelector(".msc-slot");
        var r = await api("/threads/comments", { account_id: card.dataset.id, mode: thSel.value });
        slot.innerHTML = '<div class="lv-meta">' + esc(r.ok ? tw("msc.cmt_saved") : (r.error || tw("msc.err_net"))) + "</div>";
        if (r.ok) load();
      };
      var sel = card.querySelector("[data-act-mode]");
      if (sel) sel.onchange = async function () {
        var slot = card.querySelector(".msc-slot");
        var r = await api("/messenger/comments", { account_id: card.dataset.id, mode: sel.value });
        slot.innerHTML = '<div class="lv-meta">' + esc(r.ok ? tw("msc.cmt_saved") : (r.error || tw("msc.err_net"))) + "</div>";
        if (r.ok) load();
      };
    });
  }

  // Lowercase without Vietnamese marks, so "do choi" finds "Đồ Chơi".
  function fold(v) {
    v = String(v == null ? "" : v);
    if (v.normalize) v = v.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    return v.replace(/[\u0110\u0111]/g, "d").toLowerCase();
  }

  // What a card is found by: its name, Page / app / Threads ids, Instagram username and the bots on it. Not the whole card
  // text, or every card would match words of the comment-mode picker like "Hộp thư".
  function searchText(a) {
    var ig = a.instagram || {};
    return fold([a.page_name, a.label, a.page_id, a.app_id, a.username, a.user_id, ig.username, ig.name,
      (a.bots || []).map(function (b) { return b.name; }).join(" ")].join(" "));
  }

  function wireSearch(m, list) {
    var q = m.querySelector(".msc-q");
    if (!q) return;
    var byId = {};
    list.forEach(function (a) { byId[a.id] = searchText(a); });
    var none = m.querySelector(".msc-none");
    q.oninput = function () {
      var words = fold(q.value).split(/\s+/).filter(Boolean), shown = 0;
      m.querySelectorAll(".msc-acc").forEach(function (card) {
        var text = byId[card.dataset.id] || "";
        var hit = words.every(function (w) { return text.indexOf(w) >= 0; });
        card.hidden = !hit;
        if (hit) shown++;
      });
      if (none) none.hidden = shown > 0;
      if (m._mscSync) m._mscSync();
    };
    // Typing straight away on a computer; a phone keyboard would cover half the list, so it waits for a tap there.
    if (typeof window !== "undefined" && window.matchMedia && window.matchMedia("(pointer: fine)").matches) q.focus();
  }

  function sleep(ms) { return new Promise(function (res) { setTimeout(res, ms); }); }

  function wireCopy(root) {
    root.querySelectorAll("[data-copy]").forEach(function (b) {
      b.onclick = function () {
        var v = b.getAttribute("data-copy") || "";
        try { navigator.clipboard.writeText(v); b.textContent = tw("msc.copied"); } catch (e) {}
        setTimeout(function () { b.textContent = tw("msc.copy"); }, 1500);
      };
    });
  }

  // Log in with Facebook: open the tab first (a tab opened after an await is blocked as a popup), then point it at
  // Facebook once the server has checked the app credentials, then poll until the Pages come back.
  // basic = "Connect Messenger": no Instagram, no insights, what every Meta app can grant. Not basic = "With Instagram".
  async function login(form, basic) {
    var gen = form._loginGen = (form._loginGen || 0) + 1;   // a newer login (Messenger only) retires this one's polling
    var msg = form.querySelector('[data-f="login-msg"]');
    var btn = form.querySelector('[data-f="login"]');
    var appId = (form.querySelector('[data-f="app_id"]').value || "").trim();
    // The box is emptied once a login starts; "Messenger only" right after reuses what was typed for that login.
    var secret = (form.querySelector('[data-f="app_secret"]').value || "").trim() || (basic && form._lastSecret) || "";
    if (!appId || (!secret && !savedApp(setup && setup.apps, appId))) { msg.textContent = tw("msc.need_app"); return; }
    var win = null;
    try { win = window.open("about:blank", "_blank"); } catch (e) { win = null; }
    btn.disabled = true;
    msg.textContent = tw("msc.working");
    var r = await api("/messenger/oauth/start", { app_id: appId, app_secret: secret, brain: brain(),
      instagram: !basic, insights: !basic });
    if (!r.ok) {
      btn.disabled = false;
      msg.textContent = r.error || tw("msc.err_net");
      if (win) try { win.close(); } catch (e) {}
      return;
    }
    form._lastSecret = secret;
    form.querySelector('[data-f="app_secret"]').value = "";
    if (win) {
      try { win.location.href = r.url; } catch (e) { win = null; }
    }
    // With Instagram, the permissions may be missing from the Meta app, and Facebook then shows "Invalid Scopes" in its
    // own tab, which never reaches us. Say what that means right here, with the one-click way back to Messenger only.
    msg.innerHTML = esc(tw("msc.waiting")) + (win ? "" : ' <a href="' + esc(r.url) + '" target="_blank" rel="noopener">'
      + esc(tw("msc.open_fb")) + "</a>") + (basic ? "" : "<br>" + esc(tw("msc.waiting_scopes"))
      + ' <button class="s-btn-ghost msc-basic" type="button" data-f="login-basic">' + esc(tw("msc.login_basic"))
      + "</button>");
    var basicBtn = msg.querySelector('[data-f="login-basic"]');
    if (basicBtn) basicBtn.onclick = function () { login(form, true); };
    var until = Date.now() + 15 * 60 * 1000;
    while (Date.now() < until && form.isConnected) {
      await sleep(2000);
      if (gen !== form._loginGen) return;
      var st = await api("/messenger/oauth/result?state=" + encodeURIComponent(r.state));
      if (gen !== form._loginGen) return;   // "Messenger only" was clicked while this poll was in flight
      if (!st || st.status === "pending") continue;
      form._lastSecret = "";   // the retry window is over: keep the App secret no longer than needed
      btn.disabled = false;
      if (st.status !== "ready") { msg.textContent = st.error || tw("msc.err_net"); return; }
      msg.textContent = tw("msc.signed_in");
      var pick = form.querySelector(".msc-pick");
      pick.innerHTML = pickHtml(st.pages, form._focusPage);
      var fin = pick.querySelector('[data-f="finish"]');
      if (fin) fin.onclick = function () { finish(form, r.state); };
      return;
    }
    form._lastSecret = "";
    btn.disabled = false;
    if (form.isConnected) msg.textContent = tw("msc.expired");
  }

  async function finish(form, state) {
    var pick = form.querySelector(".msc-pick");
    var fmsg = pick.querySelector('[data-f="finish-msg"]');
    var ids = [];
    pick.querySelectorAll("[data-page]").forEach(function (c) { if (c.checked) ids.push(c.getAttribute("data-page")); });
    if (!ids.length) { fmsg.textContent = tw("msc.pick_none"); return; }
    var fin = pick.querySelector('[data-f="finish"]');
    fin.disabled = true;
    fmsg.textContent = tw("msc.working");
    var r = await api("/messenger/oauth/finish", { state: state, page_ids: ids,
      comments: form.querySelector("[data-f-cmt]").value });
    fin.disabled = false;
    if (!r.results) { fmsg.textContent = r.error || tw("msc.err_net"); return; }
    var good = r.results.filter(function (x) { return x.ok; }).length;
    fmsg.textContent = tw("msc.finished", { n: good, total: r.results.length });
    form.querySelector(".msc-slot").innerHTML = resultsHtml(r.results);
    load();
  }

  // The form, in the same dialog every other service opens from this page.
  async function openForm(preset) {
    var M = typeof window !== "undefined" && window.JavisConnModal;
    if (!M) return;
    if (!setup) await load();
    var m = M.open(M.head(esc(tw("msc.dialog_head"))) + '<div class="conn-form">' + formHtml(setup || {}, preset) + "</div>", 640);
    var form = m.querySelector(".msc-form");
    form._focusPage = (preset && preset.focus_page) || "";
    wireCopy(form);
    if (preset && preset.page_id) form.querySelector('[data-f="page_id"]').value = preset.page_id;
    var apps = (setup && setup.apps) || [];
    var idBox = form.querySelector('[data-f="app_id"]');
    var secBox = form.querySelector('[data-f="app_secret"]');
    // An empty App secret means "the one already saved" when the App ID is a saved app; the placeholder says so.
    function syncSecret() {
      secBox.placeholder = savedApp(apps, (idBox.value || "").trim()) ? tw("msc.secret_saved") : "";
    }
    idBox.value = (preset && preset.app_id) || (apps[0] && apps[0].app_id) || "";
    idBox.oninput = syncSecret;
    form.querySelectorAll("[data-f-app]").forEach(function (b) {
      b.onclick = function () { idBox.value = b.getAttribute("data-f-app"); syncSecret(); };
    });
    syncSecret();
    form.querySelector('[data-f="login"]').onclick = function () {
      var pick = form.querySelector('input[name="msc-mode"]:checked');
      login(form, !pick || pick.value !== "ig");
    };
    form.querySelector('[data-f="manual"]').onclick = function () {
      var box = form.querySelector(".msc-manual");
      box.hidden = !box.hidden;
    };
    form.querySelector('[data-f="go"]').onclick = async function () {
      var v = {};
      ["page_id", "app_id", "app_secret", "token", "label"].forEach(function (k) {
        v[k] = (form.querySelector('[data-f="' + k + '"]').value || "").trim();
      });
      v.brain = brain();
      var msg = form.querySelector('[data-f="go-msg"]');
      var go = form.querySelector('[data-f="go"]');
      go.disabled = true;
      msg.textContent = tw("msc.working");
      var r = await api("/messenger/connect", v);
      go.disabled = false;
      if (!r.ok) { msg.textContent = r.error || tw("msc.err_net"); return; }
      // The secrets have done their job; do not leave them sitting in the page.
      form.querySelector('[data-f="app_secret"]').value = "";
      form.querySelector('[data-f="token"]').value = "";
      msg.textContent = tw(r.updated ? "msc.updated" : "msc.saved");
      form.querySelector(".msc-slot").innerHTML = summaryHtml(r.check) + checklistHtml(r.check)
        + (r.repair_errors && r.repair_errors.length ? '<div class="lv-note">' + r.repair_errors.map(esc).join("<br>") + "</div>" : "");
      load();
    };
    // From a Page's "Connect Instagram": the app is filled in already, so bring the highlighted button into view instead.
    setTimeout(function () {
      try {
        if (preset && preset.ig && idBox.value) form.querySelector(".msc-modes").scrollIntoView({ block: "center" });
        else idBox.focus();
      } catch (e) {}
    }, 30);
  }

  // Disconnect a Page (0.446.0): the shared channel-account delete takes it off any bot, tells Meta to stop sending
  // its events, and removes it. Past conversations stay in the inbox.
  function accountById(id) {
    var all = ((setup && setup.accounts) || []).concat((thSetup && thSetup.accounts) || []);
    return all.filter(function (x) { return x.id === id; })[0] || {};
  }
  function accountName(a) {
    return a.page_name || (a.username ? "@" + a.username : "") || a.label || a.page_id || a.user_id || "";
  }
  // The shared channel-account delete; `go_khoi_bot` takes the account off any bot first. Never throws.
  async function deleteAccount(id) {
    try {
      var f = new FormData();
      f.append("go_khoi_bot", "1");
      var res = await fetch("/channels/accounts/" + encodeURIComponent(id) + "/delete", { method: "POST", body: f });
      return await res.json();
    } catch (e) { return { ok: false, error: tw("msc.err_net") }; }
  }
  // After a removal: redraw the card, and keep the dialog open while anything is left in it.
  async function afterRemove() {
    await load();
    var M = typeof window !== "undefined" && window.JavisConnModal;
    if (M) M.close();
    if (((setup && setup.accounts) || []).length || ((thSetup && thSetup.accounts) || []).length) openPages();
  }

  async function removePage(card, id) {
    var a = accountById(id);
    var name = accountName(a);
    var bots = (a.bots || []).map(function (b) { return b.name; }).filter(Boolean);
    if (!window.confirm(tw(bots.length ? "msc.remove_q_bot" : "msc.remove_q", { page: name, bot: bots.join(", ") }))) return;
    var slot = card.querySelector(".msc-slot");
    slot.innerHTML = '<div class="lv-meta">' + esc(tw("msc.working")) + "</div>";
    var r = await deleteAccount(id);
    if (!r || !r.ok) { slot.innerHTML = '<div class="lv-note">' + esc((r && r.error) || tw("msc.err_net")) + "</div>"; return; }
    if (r.bot_tat) window.alert(tw("msc.removed_bot_off", { bot: r.bot_tat }));
    await afterRemove();
  }

  // What one bulk run did, as the lines of the closing message. Pure, tested with node.
  function bulkSummary(n, failed, botsOff) {
    var lines = [tw("msc.bulk_done", { ok: n - failed.length, n: n })];
    if (botsOff.length) lines.push(tw("msc.bulk_bots_off", { bots: botsOff.join(", ") }));
    if (failed.length) lines.push(tw("msc.bulk_fail") + "\n" + failed.join("\n"));
    return lines.join("\n\n");
  }

  // One at a time, not in parallel: each delete also tells Meta to stop sending the Page's events and restarts its bots.
  async function removeMany(m, ids) {
    if (!ids.length || !window.confirm(tw("msc.bulk_q", { n: ids.length }))) return;
    m.querySelectorAll(".msc-bulk input, .msc-bulk button, [data-pick]").forEach(function (c) { c.disabled = true; });
    var label = m.querySelector(".msc-bulk-n");
    var failed = [], botsOff = [];
    for (var i = 0; i < ids.length; i++) {
      if (label) label.textContent = tw("msc.bulk_working", { i: i + 1, n: ids.length });
      var name = accountName(accountById(ids[i])) || ids[i];
      var r = await deleteAccount(ids[i]);
      if (!r || !r.ok) failed.push(name + ": " + ((r && r.error) || tw("msc.err_net")));
      else if (r.bot_tat && botsOff.indexOf(r.bot_tat) < 0) botsOff.push(r.bot_tat);
    }
    window.alert(bulkSummary(ids.length, failed, botsOff));
    await afterRemove();
  }

  function wireBulk(m) {
    var bar = m.querySelector(".msc-bulk");
    if (!bar) return;
    var allBox = bar.querySelector("[data-bulk-all]"), btn = bar.querySelector("[data-bulk-remove]");
    var label = bar.querySelector(".msc-bulk-n");
    function boxes() { return Array.prototype.slice.call(m.querySelectorAll("[data-pick]")); }
    function shown(b) { var c = b.closest(".msc-acc"); return !!c && !c.hidden; }
    // Only what the search shows counts: a tick on a card the search has hidden is never removed unseen.
    function picked() { return boxes().filter(function (b) { return b.checked && shown(b); }); }
    function sync() {
      var n = picked().length;
      var vis = boxes().filter(shown);
      allBox.checked = vis.length > 0 && vis.every(function (b) { return b.checked; });
      allBox.indeterminate = !allBox.checked && vis.some(function (b) { return b.checked; });
      btn.disabled = !n;
      label.textContent = tw("msc.bulk_remove", { n: n });
    }
    // "Select all" covers what the search shows, so "search an app ID, select all" picks just that app's Pages.
    allBox.onchange = function () {
      var on = allBox.checked;
      boxes().filter(shown).forEach(function (b) { b.checked = on; });
      sync();
    };
    boxes().forEach(function (b) { b.onchange = sync; });
    btn.onclick = function () {
      removeMany(m, picked().map(function (b) { return b.closest(".msc-acc").dataset.id; }));
    };
    m._mscSync = sync;
    sync();
  }

  async function act(card, id, what) {
    if (what === "remove") { removePage(card, id); return; }
    if (what === "th_renew") { openThreadsForm(); return; }
    if (what === "th_check") {
      var sl = card.querySelector(".msc-slot");
      sl.innerHTML = '<div class="lv-meta">' + esc(tw("msc.working")) + "</div>";
      var rc = await api("/threads/check", { account_id: id });
      sl.innerHTML = rc.ok ? summaryHtml(rc.check) + checklistHtml(rc.check) : '<div class="lv-note">' + esc(rc.error || tw("msc.err_net")) + "</div>";
      return;
    }
    if (what === "ig_connect") {
      var ai = accountById(id);
      openForm({ app_id: ai.app_id, ig: true, focus_page: ai.page_id });
      return;
    }
    if (what === "renew") {
      var a = ((setup && setup.accounts) || []).filter(function (x) { return x.id === id; })[0] || {};
      openForm(a);
      return;
    }
    var slot = card.querySelector(".msc-slot");
    slot.innerHTML = '<div class="lv-meta">' + esc(tw("msc.working")) + "</div>";
    var r = await api("/messenger/check", { account_id: id, repair: what === "repair" });
    if (!r.ok) { slot.innerHTML = '<div class="lv-note">' + esc(r.error || tw("msc.err_net")) + "</div>"; return; }
    slot.innerHTML = summaryHtml(r.check) + checklistHtml(r.check)
      + (r.repair_errors && r.repair_errors.length ? '<div class="lv-note">' + r.repair_errors.map(esc).join("<br>") + "</div>" : "");
  }

  // `el` is the slot under the connected list. Draws the connected Pages there (nothing when there are none).
  function mount(el) {
    host = el || null;
    if (host) load();
  }

  var api_ = { mount: mount, openForm: openForm, catCard: catCard, groupHtml: groupHtml, checklistHtml: checklistHtml,
    summaryHtml: summaryHtml, accountHtml: accountHtml, formHtml: formHtml, addToConnCount: addToConnCount,
    openPages: openPages, pickHtml: pickHtml, appsHtml: appsHtml, thFormHtml: thFormHtml, thAccHtml: thAccHtml, openThreadsForm: openThreadsForm, resultsHtml: resultsHtml, commentSelect: commentSelect, guideUrl: guideUrl, igRowHtml: igRowHtml,
    fold: fold, searchText: searchText, wireSearch: wireSearch, wireBulk: wireBulk, bulkBarHtml: bulkBarHtml, bulkSummary: bulkSummary };
  if (typeof window !== "undefined") window.JavisMessenger = api_;
  if (typeof module !== "undefined" && module.exports) module.exports = api_;
})();
