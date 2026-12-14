/* Newer Claude Code and Codex on the Models page (2026-12-08); Grok Build and Antigravity's update box (2026-12-14).

   The Models page asks GET /cli/updates each time it opens. With a CLI's switch on and a newer version on npm, the
   server starts the update itself and answers `running`; this file then asks again every few seconds and has the
   cloud tab drawn anew when it is done, so the new models show without a reload. With the switch off, the card says
   the version is out and its update button becomes the main one. The ChatGPT card's Codex box (version, switch,
   update button) is drawn here; the Claude Code card keeps its own box in console.js and hands it to `claude`.

   Why a separate file loaded later (nap-cham.js group "models"): the code loaded when the app opens may only shrink
   (tests/js/test_startup_bundle_single_page.js), and only the Models page uses this.

   The result of a check is kept on the tab element (`el._cliUpd`), where console.js reads it for the Claude card. */
(function () {
  "use strict";
  var NEWS_S = 10 * 60;   // an automatic update's result stays on the card this long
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
  var recent = function (ts) { return ts && Date.now() / 1000 - ts < NEWS_S; };

  // `redraw` draws the whole cloud tab again (console.js); the Claude card redraws through el._ccDraw.
  async function load(el, auto, redraw) {
    clearTimeout(el._cliUpdTimer);
    var r;
    try { r = await (await fetch("/cli/updates" + (auto ? "?auto=1" : ""))).json(); }
    catch (e) { return; }
    if (!r || typeof r !== "object" || !el.isConnected) return;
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

  // The line under a CLI's version: an update running by itself, a newer version out, or what the last automatic
  // update did (for a few minutes after it ran).
  function news(up, last) {
    if (up.running) return "<div>" + esc(t("models.cli_upd_auto_running", { v: up.latest || "" })) + "</div>";
    if (last && recent(last.ts) && last.changed)
      return "<div>" + check() + " " + esc(t("models.cli_upd_auto_done", { truoc: last.from || "?", sau: last.to || "" })) + "</div>";
    if (up.newer)
      return '<div class="cli-upd-new">' + ic("arrow-up") + " <b>" + esc(t("models.cli_upd_newer", { v: up.latest })) + "</b></div>";
    return "";
  }

  // The update button: the card's main button when a newer version is out, a quiet one otherwise.
  function button(id, up, labelKey) {
    var label = up.newer ? t("models.cli_upd_to", { v: up.latest }) : t(labelKey);
    return '<button class="gcard-btn' + (up.newer ? "" : " ghost") + '" id="' + id + '"' + (up.running ? " disabled" : "")
      + ">" + esc(label) + "</button>";
  }

  function manual(cmd) {
    return cmd ? "<div>" + esc(t("models.cx_upd_manual")) + '</div><div class="prov-cmd"><code>' + esc(cmd) + "</code></div>" : "";
  }

  async function saveSwitch(on, key) {
    var fd = new FormData(), patch = {};
    patch[key || "codex_auto_update"] = on;
    fd.append("section", "model");
    fd.append("data", JSON.stringify(patch));
    try { return await (await fetch("/settings", { method: "POST", body: fd })).json(); }
    catch (e) { return { ok: false }; }
  }

  function drawCodex(el, redraw) {
    var box = el.querySelector("#codexUpd");
    if (!box) return;
    var c = (el._cliUpd && el._cliUpd.codex) || {};
    if (!c.found) { box.style.display = "none"; box.innerHTML = ""; return; }
    box.style.display = "";
    var envOff = !!c.auto_env_off, autoOn = c.auto !== false && !envOff;
    var last = c.last || {};
    var auto = last.reason === "page_open" || last.reason === "auto";
    // An automatic try that failed: say so, with the one command to type, so the owner is not left waiting.
    var failed = recent(last.ts) && auto && last.ok === false && !c.running
      ? "<div>" + warn(t("models.cc_upd_fail") + " " + (last.error || "")) + "</div>" + manual(last.manual) : "";
    box.innerHTML = (c.installed ? "<div>" + esc(t("models.cx_upd_ver", { v: c.installed })) + "</div>" : "")
      + news(c, auto ? last : null) + failed
      + '<div class="cc-auto-row" style="display:flex;align-items:center;gap:10px;margin-top:8px;font-size:16px">'
      + '<label for="codexAutoUpd" style="flex:1;cursor:pointer">' + esc(t("models.cx_auto_label")) + infoBtn() + "</label>"
      + '<label class="toggle"><input type="checkbox" id="codexAutoUpd"' + (autoOn ? " checked" : "") + (envOff ? " disabled" : "")
      + "><span></span></label></div>"
      + infoBody(esc(t("models.cx_auto_info")))
      + (envOff ? "<div>" + esc(t("models.cx_auto_env_off")) + "</div>" : "")
      + '<div class="prov-action">' + button("codexUpdBtn", c, "models.cx_upd_btn") + "</div>"
      + '<div id="codexUpdMsg" class="prov-msg"></div>';
    var btn = box.querySelector("#codexUpdBtn"), msg = box.querySelector("#codexUpdMsg");
    var sw = box.querySelector("#codexAutoUpd");
    if (sw) sw.onchange = async function () {
      var want = !!sw.checked;
      sw.disabled = true;
      var r = await saveSwitch(want);
      sw.disabled = false;
      if (!r || r.ok === false) {
        sw.checked = !want;   // not saved: put the switch back so it shows the real state
        msg.innerHTML = warn(t("models.cc_auto_save_fail"));
        return;
      }
      c.auto = want;
      msg.textContent = t(want ? "models.cc_auto_on_done" : "models.cc_auto_off_done");
    };
    btn.onclick = async function () {
      btn.disabled = true;
      msg.textContent = t("models.cc_upd_running");
      var r;
      try { r = await (await fetch("/codex/update", { method: "POST" })).json(); }
      catch (e) { btn.disabled = false; msg.textContent = t("common.net_err"); return; }
      btn.disabled = false;
      if (!r.ok) { msg.innerHTML = warn(t("models.cc_upd_fail") + " " + (r.error || "")) + manual(r.manual); return; }
      if (!r.changed && !r.models) { msg.textContent = t("models.cc_upd_same", { v: r.to || "" }); return; }
      var newModels = (r.new_models || []).join(", ");
      msg.innerHTML = check() + " " + esc((r.changed ? t("models.cc_upd_done", { truoc: r.from || "?", sau: r.to })
        : t("models.cc_upd_same", { v: r.to || "" })) + (newModels ? " " + t("models.cc_upd_new", { ds: newModels }) : ""));
      c.installed = r.to; c.newer = false;
      // The model list was read again on the server: draw the tab anew so "0 model" becomes the real count.
      setTimeout(function () { if (el.isConnected) redraw(); }, 2500);
    };
  }

  // Grok Build and Antigravity (2026-12-14, server/cli_self_update.py). Both update themselves with `<cli> update` and
  // neither has a registry to compare with, so the box shows the version, the last try, the daily switch and a button
  // that runs the update now. Full dictionary keys per CLI (the i18n test scans literal keys).
  var SELF = {
    grok: { box: "#grokUpd", url: "/grok/update", setting: "grok_auto_update", ver: "models.gk_upd_ver",
            btn: "models.gk_upd_btn", label: "models.gk_auto_label", info: "models.gk_auto_info", envOff: "models.gk_auto_env_off" },
    agy: { box: "#agyUpd", url: "/antigravity/update", setting: "agy_auto_update", ver: "models.ag_upd_ver",
           btn: "models.ag_upd_btn", label: "models.ag_auto_label", info: "models.ag_auto_info", envOff: "models.ag_auto_env_off" }
  };
  // The last try in one line: when, and what it did.
  function lastLine(last) {
    if (!last || !last.ts) return "";
    var d = new Date(last.ts * 1000), loc = (window.JavisI18n && window.JavisI18n.locale()) || "vi-VN";
    var when = d.toLocaleString(loc, { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
    if (last.ok === false) return "<div>" + warn(t("models.su_last_fail", { luc: when, loi: last.error || "" })) + "</div>" + manual(last.manual);
    if (last.changed) return "<div>" + check() + " " + esc(t("models.su_last_changed", { luc: when, truoc: last.from || "?", sau: last.to || "" })) + "</div>";
    return '<div class="gcard-meta">' + esc(t("models.su_last_same", { luc: when })) + "</div>";
  }
  function drawSelf(el, name, redraw) {
    var k = SELF[name], box = el.querySelector(k.box);
    if (!box) return;
    var c = (el._cliUpd && el._cliUpd[name]) || {};
    if (!c.found) { box.style.display = "none"; box.innerHTML = ""; return; }
    box.style.display = "";
    var envOff = !!c.auto_env_off, autoOn = c.auto !== false && !envOff, swId = name + "AutoUpd";
    box.innerHTML = (c.installed ? "<div>" + esc(t(k.ver, { v: c.installed })) + "</div>" : "")
      + lastLine(c.last)
      + '<div class="cc-auto-row" style="display:flex;align-items:center;gap:10px;margin-top:8px;font-size:16px">'
      + '<label for="' + swId + '" style="flex:1;cursor:pointer">' + esc(t(k.label)) + infoBtn() + "</label>"
      + '<label class="toggle"><input type="checkbox" id="' + swId + '"' + (autoOn ? " checked" : "") + (envOff ? " disabled" : "")
      + "><span></span></label></div>"
      + infoBody(esc(t(k.info)))
      + (envOff ? "<div>" + esc(t(k.envOff)) + "</div>" : "")
      + '<div class="prov-action"><button class="gcard-btn ghost" data-self-upd="' + name + '">' + esc(t(k.btn)) + "</button></div>"
      + '<div class="prov-msg" data-self-msg="' + name + '"></div>';
    var btn = box.querySelector("[data-self-upd]"), msg = box.querySelector("[data-self-msg]"), sw = box.querySelector("#" + swId);
    if (sw) sw.onchange = async function () {
      var want = !!sw.checked;
      sw.disabled = true;
      var r = await saveSwitch(want, k.setting);
      sw.disabled = false;
      if (!r || r.ok === false) { sw.checked = !want; msg.innerHTML = warn(t("models.cc_auto_save_fail")); return; }
      c.auto = want;
      msg.textContent = t(want ? "models.cc_auto_on_done" : "models.cc_auto_off_done");
    };
    btn.onclick = async function () {
      btn.disabled = true;
      msg.textContent = t("models.cc_upd_running");
      var r;
      try { r = await (await fetch(k.url, { method: "POST" })).json(); }
      catch (e) { btn.disabled = false; msg.textContent = t("common.net_err"); return; }
      btn.disabled = false;
      if (r && r.running) { msg.textContent = r.error || ""; return; }   // the daily try or another click is on it
      if (!r || !r.ok) { msg.innerHTML = warn(t("models.cc_upd_fail") + " " + ((r && r.error) || "")) + manual(r && r.manual); return; }
      if (!r.changed) { msg.textContent = t("models.cc_upd_same", { v: r.to || "" }); return; }
      var newModels = (r.new_models || []).join(", ");
      msg.innerHTML = check() + " " + esc(t("models.cc_upd_done", { truoc: r.from || "?", sau: r.to })
        + (newModels ? " " + t("models.cc_upd_new", { ds: newModels }) : ""));
      c.installed = r.to;
      // The model list was read again on the server: draw the tab anew so the new models and count show.
      setTimeout(function () { if (el.isConnected) redraw(); }, 2500);
    };
  }

  // The Claude Code card (console-models.js, drawClaudeUpdate) draws its own box, then hands it here: the new-version line goes
  // above its switch and its update button becomes the main one, before console.js wires that button.
  function claude(el, box, cn) {
    var up = (el._cliUpd && el._cliUpd.claude) || {};
    var row = box.querySelector(".cc-auto-row"), b = box.querySelector("#cliUpdBtn");
    if (!up.found || !row || !b) return;
    var auto = cn.ly_do === "page_open" || cn.ly_do === "tu_dong";
    row.insertAdjacentHTML("beforebegin", news(up, auto ? { from: cn.truoc, to: cn.sau, changed: cn.doi, ts: cn.ts } : null));
    if (up.newer) { b.className = "gcard-btn"; b.textContent = t("models.cli_upd_to", { v: up.latest }); }
    b.disabled = !!up.running;
  }

  window.JavisCliUpdates = { load: load, news: news, button: button, drawCodex: drawCodex, drawSelf: drawSelf, claude: claude };
})();
