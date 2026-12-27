/* Newer Claude Code and Codex on the Models page (2026-12-08); Grok Build and Antigravity's update box (2026-12-14).

   The Models page asks GET /cli/updates each time it opens. With a CLI's switch on and a newer version on npm, the
   server starts the update itself and answers `running`; this file then asks again every few seconds and has the
   cloud tab drawn anew when it is done, so the new models show without a reload. With the switch off, the card says
   the version is out and its update button becomes the main one. The boxes of Codex, Grok Build and Antigravity are
   drawn here; the Claude Code card draws its own (console-models.js, drawClaudeUpdate) with this file's `frame`, so
   all four look the same.

   Why a separate file loaded later (nap-cham.js group "models"): the code loaded when the app opens may only shrink
   (tests/js/test_startup_bundle_single_page.js), and only the Models page uses this.

   The result of a check is kept on the tab element (`el._cliUpd`), where console.js reads it for the Claude card. */
(function () {
  "use strict";
  var esc = function (s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  };
  var t = function (k, v) { return window.t ? window.t(k, v) : k; };
  var ic = function (n, o) { return window.ic ? window.ic(n, o) : ""; };
  var warn = function (s) { return window.Icons ? window.Icons.warn(s) : esc(s); };
  var check = function () { return ic("check", { cls: "ic-ok" }); };
  var infoBtn = function () { return window.JavisInfo ? window.JavisInfo.btn(t("info.more")) : ""; };
  var infoBody = function (h) { return window.JavisInfo ? window.JavisInfo.body(h) : '<div class="info-body" hidden>' + h + "</div>"; };
  var busy = function (x) { return !!(x && x.running); };

  // `redraw` draws the whole cloud tab again (console.js); the Claude card redraws through el._ccDraw.
  async function load(el, auto, redraw) {
    clearTimeout(el._cliUpdTimer);
    var r;
    try { r = await (await fetch("/cli/updates" + (auto ? "?auto=1" : ""))).json(); }
    catch (e) { r = null; }
    if (!r || typeof r !== "object") {
      // No answer: still draw the Claude Code box (its status came from /claude/status), just without the npm news.
      if (el.isConnected && el._ccDraw) el._ccDraw();
      return;
    }
    if (!el.isConnected) return;
    var was = el._cliUpd || {};
    el._cliUpd = r;
    if ((busy(was.claude) && !busy(r.claude)) || (busy(was.codex) && !busy(r.codex))) {
      // Done: the model lists may have changed, so the whole tab is drawn again (counts, pickers, the result line).
      redraw();
      return;
    }
    drawCodex(el, redraw);
    drawSelf(el, "grok", redraw);
    drawSelf(el, "agy", redraw);
    if (el._ccDraw) el._ccDraw();
    if (busy(r.claude) || busy(r.codex)) el._cliUpdTimer = setTimeout(function () { load(el, false, redraw); }, 4000);
  }

  // The line under a CLI's version: an update running by itself, or a newer version out (Claude Code and Codex,
  // which have npm to compare with). What the last try did is the "last" line, the same on every card.
  function news(up) {
    if (up.running) return "<div>" + esc(t("models.cli_upd_auto_running", { v: up.latest || "" })) + "</div>";
    if (up.newer)
      return '<div class="cli-upd-new">' + ic("arrow-up") + " <b>" + esc(t("models.cli_upd_newer", { v: up.latest })) + "</b></div>";
    return "";
  }

  async function saveSwitch(on, key) {
    var fd = new FormData(), patch = {};
    patch[key] = on;
    fd.append("section", "model");
    fd.append("data", JSON.stringify(patch));
    try { return await (await fetch("/settings", { method: "POST", body: fd })).json(); }
    catch (e) { return { ok: false }; }
  }

  // The last try in one line: when, and what it did. `last` is {ok, from, to, changed, ts, checked_ts?}: Codex's daily
  // look that finds nothing newer only writes `checked_ts`, which is then the latest "already the newest" moment.
  function lastLine(last) {
    if (!last || !(last.ts || last.checked_ts)) return "";
    var quiet = last.ok !== false && !last.changed;
    var ts = quiet ? Math.max(last.ts || 0, last.checked_ts || 0) : last.ts;
    if (last.ok !== false && last.changed && (last.checked_ts || 0) > (last.ts || 0) + 60) {
      quiet = true; ts = last.checked_ts;   // a quiet daily look came after the update: that is the news now
    }
    var d = new Date((ts || last.checked_ts) * 1000), loc = (window.JavisI18n && window.JavisI18n.locale()) || "vi-VN";
    var when = d.toLocaleString(loc, { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
    if (last.ok === false) return "<div>" + warn(t("models.su_last_fail", { luc: when, loi: last.error || "" })) + "</div>";
    if (!quiet) return '<div class="gcard-meta">' + check() + " " + esc(t("models.su_last_changed", { luc: when, truoc: last.from || "?", sau: last.to || "" })) + "</div>";
    return '<div class="gcard-meta">' + esc(t("models.su_last_same", { luc: when })) + "</div>";
  }

  // ONE look for the update box of every plan CLI (Claude Code, Codex, Grok Build, Antigravity; the owner asked for
  // one design, 2026-12-14), top to bottom:
  //   the name and version in bold, the last try in grey, a newer version or a running update, extra lines,
  //   the daily switch with (i), the Update button (the main one when a newer version is out), the message line.
  // o: {k (dictionary keys ver/btn/label/info/envOff), ver, last, up, extra, swId, autoOn, envOff, btnId, msgId,
  //     docker (only the version and an (i): the Docker image brings the CLI)}.
  function frame(o) {
    var up = o.up || {};
    var head = '<div class="cli-upd-ver"><b>' + esc(t(o.k.ver, { v: o.ver || "" }).trim()) + "</b>"
      + (o.docker ? infoBtn() : "") + "</div>";
    if (o.docker) return head + infoBody(esc(t(o.docker)));
    var label = up.newer ? t("models.cli_upd_to", { v: up.latest }) : t(o.k.btn);
    return head + lastLine(o.last) + news(up) + (o.extra || "")
      + '<div class="cc-auto-row" style="display:flex;align-items:center;gap:10px;margin-top:8px;font-size:16px">'
      + '<label for="' + o.swId + '" style="flex:1;cursor:pointer">' + esc(t(o.k.label)) + infoBtn() + "</label>"
      + '<label class="toggle"><input type="checkbox" id="' + o.swId + '"' + (o.autoOn ? " checked" : "") + (o.envOff ? " disabled" : "")
      + "><span></span></label></div>"
      + infoBody(esc(t(o.k.info)))
      + (o.envOff ? "<div>" + esc(t(o.k.envOff)) + "</div>" : "")
      + '<div class="prov-action"><button class="gcard-btn' + (up.newer ? "" : " ghost") + '" id="' + o.btnId + '"'
      + (up.running ? " disabled" : "") + ">" + esc(label) + "</button></div>"
      + '<div id="' + o.msgId + '" class="prov-msg"></div>';
  }

  // In a card's popup (console-models.js) the box sits in a fold: its title line says the version, whether it updates by
  // itself, that the last update failed, or that a newer one is out. Closed until opened; hidden while there is nothing to say.
  function fold(box, ver, auto, up, last) {
    var d = box.closest && box.closest(".ord-upd");
    if (!d) return;
    d.hidden = !ver;
    d.querySelector(".ord-upd-s").textContent = last && last.ok === false ? t("models.cli_upd_failed")
      : up && up.newer ? t("models.cli_upd_newer", { v: up.latest })
      : (ver || "") + (auto ? " · " + t("models.upd_auto") : "");
  }

  // The switch: save it, put it back when the save failed, say what changed. `save(want)` resolves to the reply.
  function wireSwitch(sw, msg, save, done) {
    if (!sw) return;
    sw.onchange = async function () {
      var want = !!sw.checked;
      sw.disabled = true;
      var r = await save(want);
      sw.disabled = false;
      if (!r || r.ok === false) {
        sw.checked = !want;   // not saved: put the switch back so it shows the real state
        msg.innerHTML = warn(t("models.cc_auto_save_fail"));
        return;
      }
      if (done) done(want);
      msg.textContent = t(want ? "models.cc_auto_on_done" : "models.cc_auto_off_done");
    };
  }

  // The Update button of Codex, Grok Build and Antigravity: they answer in the same shape
  // {ok, from, to, changed, new_models, models, error, running}.
  function wireButton(btn, msg, url, c, el, redraw) {
    btn.onclick = async function () {
      btn.disabled = true;
      msg.textContent = t("models.cc_upd_running");
      var r;
      try { r = await (await fetch(url, { method: "POST" })).json(); }
      catch (e) { btn.disabled = false; msg.textContent = t("common.net_err"); return; }
      btn.disabled = false;
      if (r && r.running) { msg.textContent = r.error || ""; return; }   // the daily try or another click is on it
      if (!r || !r.ok) { msg.innerHTML = warn(t("models.cc_upd_fail") + " " + ((r && r.error) || "")); return; }
      if (!r.changed) { msg.textContent = t("models.cc_upd_same", { v: r.to || "" }); return; }
      var newModels = (r.new_models || []).join(", ");
      msg.innerHTML = check() + " " + esc(t("models.cc_upd_done", { truoc: r.from || "?", sau: r.to })
        + (newModels ? " " + t("models.cc_upd_new", { ds: newModels }) : ""));
      c.installed = r.to; c.newer = false;
      // The model list was read again on the server: draw the tab anew so the new models and count show.
      setTimeout(function () { if (el.isConnected) redraw(); }, 2500);
    };
  }

  // Codex, Grok Build and Antigravity: the box id, the update route, the saved switch and the dictionary keys.
  // Full keys per CLI (the i18n test scans literal keys).
  var CLIS = {
    codex: { box: "#codexUpd", url: "/codex/update", setting: "codex_auto_update", swId: "codexAutoUpd",
             btnId: "codexUpdBtn", msgId: "codexUpdMsg",
             k: { ver: "models.cx_upd_ver", btn: "models.cx_upd_btn", label: "models.cx_auto_label",
                  info: "models.cx_auto_info", envOff: "models.cx_auto_env_off" } },
    grok: { box: "#grokUpd", url: "/grok/update", setting: "grok_auto_update", swId: "grokAutoUpd",
            btnId: "grokUpdBtn", msgId: "grokUpdMsg",
            k: { ver: "models.gk_upd_ver", btn: "models.gk_upd_btn", label: "models.gk_auto_label",
                 info: "models.gk_auto_info", envOff: "models.gk_auto_env_off" } },
    agy: { box: "#agyUpd", url: "/antigravity/update", setting: "agy_auto_update", swId: "agyAutoUpd",
           btnId: "agyUpdBtn", msgId: "agyUpdMsg",
           k: { ver: "models.ag_upd_ver", btn: "models.ag_upd_btn", label: "models.ag_auto_label",
                info: "models.ag_auto_info", envOff: "models.ag_auto_env_off" } }
  };

  function drawCli(el, name, redraw) {
    var k = CLIS[name], box = el.querySelector(k.box);
    if (!box) return;
    var c = (el._cliUpd && el._cliUpd[name]) || {};
    if (!c.found) { box.style.display = "none"; box.innerHTML = ""; fold(box, ""); return; }
    box.style.display = "";
    var envOff = !!c.auto_env_off;
    fold(box, c.installed || "?", c.auto !== false && !envOff, c, c.last);
    box.innerHTML = frame({ k: k.k, ver: c.installed, last: c.last, up: c, swId: k.swId, autoOn: c.auto !== false && !envOff,
                            envOff: envOff, btnId: k.btnId, msgId: k.msgId });
    var msg = box.querySelector("#" + k.msgId);
    wireSwitch(box.querySelector("#" + k.swId), msg, function (want) { return saveSwitch(want, k.setting); },
               function (want) { c.auto = want; });
    wireButton(box.querySelector("#" + k.btnId), msg, k.url, c, el, redraw);
  }
  function drawCodex(el, redraw) { drawCli(el, "codex", redraw); }
  function drawSelf(el, name, redraw) { drawCli(el, name, redraw); }

  window.JavisCliUpdates = { load: load, news: news, frame: frame, fold: fold, wireSwitch: wireSwitch, drawCodex: drawCodex, drawSelf: drawSelf };
})();
