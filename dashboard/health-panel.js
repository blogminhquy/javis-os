/* System health (Settings > Updates): the read-only health scan and the interface errors browsers sent back.
 *
 * Health scan (server/sentinel.py): failures of the last 24 hours from every store, grouped by cause and sorted by
 * count. Interface errors (loi-may-khach.js, server/loi_may_khach.py): JavaScript errors that happened in the browser
 * of anyone using this Javis, grouped by message, file and line. Nothing here starts or changes a job.
 *
 * 2026-12-13: this was the Health section of the old Work page (0.199.0). The Tasks page that replaced it lists the
 * open incidents itself, so the incident list left this file, and for a while nothing mounted the rest. It now loads
 * with the lazy group "health", when the owner opens it from the Updates tab.
 *
 * Render helpers are pure (tested under node); `mount` wires the API calls.
 */
(function () {
  "use strict";

  function tw(key, vars) {
    var s = (typeof window !== "undefined" && window.t) ? window.t(key, vars) : key;
    if (vars) {
      s = String(s).replace(/\{(\w+)\}/g, function (m, name) {
        return Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : m;
      });
    }
    return s;
  }
  function esc(t) {
    return String(t == null ? "" : t).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  var ic = function (n) { return (typeof window !== "undefined" && window.ic) ? window.ic(n) : ""; };
  // (i) button from info-tip.js; without it (node tests) the explanation is drawn inline.
  function infoBtn() { var J = typeof window !== "undefined" && window.JavisInfo; return J ? J.btn(tw("info.more")) : ""; }
  function infoBody(html) {
    var J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.body(html) : '<div class="info-body">' + html + "</div>";
  }

  var SOURCE_KEY = { kanban: "hp.src_kanban", loop: "hp.src_loop", reminder: "hp.src_reminder", webhook: "hp.src_webhook",
    workflow: "hp.src_workflow" };

  function fmtTime(ts) {
    if (!ts) return "";
    var d = new Date(ts * 1000);
    var p = function (n) { return String(n).padStart(2, "0"); };
    return p(d.getHours()) + ":" + p(d.getMinutes()) + " " + p(d.getDate()) + "/" + p(d.getMonth() + 1);
  }

  function issueHtml(g) {
    var ex = (g.examples || []).map(function (e) {
      return esc(tw(SOURCE_KEY[e.source] || "hp.src_kanban")) + ": " + esc(e.title || e.ref);
    }).join(" · ");
    return '<div class="le"><b>' + esc(tw("hp.times", { n: g.count })) + "</b> " + esc(g.error)
      + (ex ? '<div class="dim" style="font-size:12px;color:var(--text3)">' + ex + "</div>" : "") + "</div>";
  }

  // Lỗi giao diện gửi về từ trình duyệt (loi-may-khach.js, 0.416.0): mỗi nhóm một dòng, cùng thông điệp, file, dòng.
  function clientErrorHtml(g) {
    var where = (g.src ? g.src.replace(/^\/static\//, "") : "") + (g.dong ? ":" + g.dong : "");
    var meta = [tw("hp.times", { n: g.count || 1 }), fmtTime(g.last_at), g.version ? "v" + g.version : "", g.trang || "",
      shortUa(g.ua)].filter(Boolean).join(" · ");
    return '<div class="le"><b>' + esc(String(g.msg || "").slice(0, 300)) + "</b>"
      + (where ? ' <code style="font-size:12px">' + esc(where) + "</code>" : "")
      + '<div class="dim" style="font-size:12px;color:var(--text3)">' + esc(meta) + "</div></div>";
  }
  // "iPhone · Safari" thay cho cả chuỗi User-Agent dài.
  function shortUa(ua) {
    ua = String(ua || "");
    if (!ua) return "";
    var may = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? "Android"
      : /Mac OS X/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows" : /Linux/.test(ua) ? "Linux" : "";
    var tdd = /Edg\//.test(ua) ? "Edge" : /CriOS|Chrome\//.test(ua) ? "Chrome" : /FxiOS|Firefox\//.test(ua) ? "Firefox"
      : /Safari\//.test(ua) ? "Safari" : "";
    return [may, tdd].filter(Boolean).join(" ");
  }

  async function getJson(url, body) {
    try {
      var r = await fetch(url, body === undefined ? undefined : {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      return await r.json();
    } catch (e) { return {}; }
  }

  function mount(box) {
    if (!box) return;
    box.innerHTML = '<div class="lp-group"><div style="display:flex;align-items:center;gap:8px;margin:22px 0 8px;font-size:15px;color:var(--text);font-weight:600;border-bottom:1px solid var(--hairline);padding-bottom:6px">'
      + "<span>" + ic("shield") + " " + esc(tw("hp.head")) + infoBtn() + "</span>"
      + '<button class="s-btn-ghost" id="hpScan" style="margin-left:auto;font-size:13px">' + esc(tw("hp.scan")) + "</button></div>"
      + infoBody(esc(tw("hp.intro")))
      + '<div id="hpIssues" class="si-log"></div>'
      + '<div style="display:flex;align-items:center;gap:8px;margin:18px 0 6px"><h3 style="font-size:14px;color:var(--text);margin:0">'
      + esc(tw("hp.cerr_head")) + "</h3>" + infoBtn()
      + '<button class="s-btn-ghost" id="hpCerrClear" style="margin-left:auto;font-size:13px" hidden>' + esc(tw("hp.cerr_clear")) + "</button></div>"
      + infoBody(esc(tw("hp.cerr_intro")))
      + '<div id="hpCerr" class="si-log"></div></div>';
    var q = function (s) { return box.querySelector(s); };

    async function scan() {
      var host = q("#hpIssues");
      if (!host) return;
      host.innerHTML = '<div class="dim pg-loading">' + esc(tw("common.loading")) + "</div>";
      var d = await getJson("/sentinel/scan");
      var issues = d.issues || [];
      host.innerHTML = '<h3 style="font-size:14px;color:var(--text)">' + esc(tw("hp.issues_head", { h: d.window_h || 24 })) + "</h3>"
        + (issues.length ? issues.map(issueHtml).join("") : '<div class="dim" style="color:var(--text3)">' + esc(tw("hp.no_issues")) + "</div>");
    }
    async function loadClientErrors() {
      var host = q("#hpCerr"), clr = q("#hpCerrClear");
      if (!host) return;
      var d = await getJson("/client-errors");
      var list = d.errors || [];
      host.innerHTML = list.length ? list.map(clientErrorHtml).join("")
        : '<div class="dim" style="color:var(--text3)">' + esc(tw("hp.cerr_none")) + "</div>";
      if (clr) clr.hidden = !list.length;
    }
    q("#hpScan").onclick = scan;
    var clr = q("#hpCerrClear");
    if (clr) clr.onclick = async function () { await getJson("/client-errors/clear", {}); loadClientErrors(); };
    scan();
    loadClientErrors();
  }

  var api_ = { mount: mount, issueHtml: issueHtml, clientErrorHtml: clientErrorHtml, shortUa: shortUa };
  if (typeof window !== "undefined") window.JavisHealthPanel = api_;
  if (typeof module !== "undefined" && module.exports) module.exports = api_;
})();
