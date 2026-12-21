// ============================================================
// Javis - Bộ phán xử hội thoại nhóm: phần giao diện.
//
// Từ 0.65.1 KHÔNG còn ô cài đặt nào cho bộ phán xử. Chọn "Tự đánh giá" ở phần Bot trả lời ai là xong: máy tự
// chọn mức hăng hái, tự tra tài liệu hay dựa vào vai, tự học từ phản ứng trong nhóm. Chủ chỉ còn hai việc, đều
// làm ngay trên dữ liệu thật: bấm Đúng/Sai ở từng quyết định, và bấm "Đặt làm chủ bot" ở tin của mình để bot nghe lời dạy.
//
// Hai mảnh, cả hai do chatbots.js gọi:
//   - formHtml(): một dòng giải thích trong FORM bot, chỉ hiện khi chọn "Tự đánh giá".
//   - openPanel(bot): PANEL "Bộ phán xử" của một bot: mọi quyết định gần đây KỂ CẢ lúc bot im, nút Đúng/Sai để
//     dạy, ca đã học, bài học, nút Quên hết.
//     The bot card lists this panel for EVERY bot (12/11/2026). `openPanel(bot, { idle: true, onEdit })` adds a line
//     on top saying the judge is idle for this bot (it is not in Auto-judge mode) with a button that opens the bot form.
//
// Đặc tả: docs/superpowers/specs/2026-09-30-bo-phan-xu-nhom-design.md. Mọi chữ hiện ra lấy từ từ điển
// (khoá `rp.*`); mã im (`silence_code`) và nhãn là DỮ LIỆU trong bảng bên dưới, không ghép chuỗi khoá.
// ============================================================
(function () {
  "use strict";

  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function el(html) { var d = document.createElement("div"); d.innerHTML = html.trim(); return d.firstChild; }
  function tt(k, v) { return window.t(k, v); }
  // (i) button (info-tip.js, 0.214.0): explanations sit behind it; without the helper (Node tests) they draw open.
  function infoBtn() { var J = typeof window !== "undefined" && window.JavisInfo; return J ? J.btn(tt("info.more")) : ""; }
  function infoBody(html) {
    var J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.body(html) : '<div class="info-body">' + html + "</div>";
  }
  function loc() { return (window.JavisI18n && window.JavisI18n.locale()) || "vi-VN"; }
  function gio(ts) {
    if (!ts) return "";
    try { return new Date(ts * 1000).toLocaleString(loc()); } catch (e) { return ""; }
  }
  async function api(url, opts) {
    var r = await fetch(url, opts || {});
    var d = null;
    try { d = await r.json(); } catch (e) { d = {}; }
    if (!r.ok || d.ok === false) throw new Error((d && d.error) || tt("cb.loi_ma", { ma: r.status }));
    return d;
  }
  function fd(obj) {
    var f = new FormData();
    Object.keys(obj || {}).forEach(function (k) { if (obj[k] != null) f.append(k, obj[k]); });
    return f;
  }

  var CODE_LB = {
    no_signal: "rp.code_no_signal", junk: "rp.code_junk", addressed_other: "rp.code_addressed_other",
    no_grounding: "rp.code_no_grounding", rate_limited: "rp.code_rate_limited",
    rate_limited_user: "rp.code_rate_limited", just_spoke: "rp.code_just_spoke",
    policy_error: "rp.code_policy_error", owner_typing: "rp.code_owner_typing",
    judge_silent: "rp.code_judge_silent", below_threshold: "rp.code_below_threshold",
    agent_silent: "rp.code_agent_silent", taken_over: "rp.code_taken_over",
  };
  var LABEL_LB = { correct: "rp.label_correct", missed: "rp.label_missed", intruded: "rp.label_intruded",
                   taught: "rp.label_taught" };
  var SOURCE_LB = { auto: "rp.source_auto", owner: "rp.source_owner", bootstrap: "rp.source_bootstrap" };

  // Nhãn đọc được của một mã im (`silence_code`); mã lạ thì trả nguyên mã. Hòm thư dùng cho dòng "Bot im: ...".
  function codeLabel(code) { return CODE_LB[code] ? tt(CODE_LB[code]) : String(code || ""); }

  // ---------------------------------------------------------------- khối trong form
  // Chỉ một dòng giải thích. `#cbRpBox` giữ nguyên để chatbots.js bật/tắt theo lựa chọn "Tự đánh giá".
  // 0.214.0: only the name stays visible, the explanation opens from (i).
  function formHtml() {
    return '<div id="cbRpBox" class="cb-hint cb-rp-note" style="display:none">' + esc(tt("rp.menu")) + infoBtn() +
      infoBody(esc(tt("rp.auto_note"))) + '</div>';
  }

  // Một dòng tóm tắt cho thẻ bot; "" khi bot không ở chế độ Tự đánh giá (thẻ không cần nói gì).
  function summary(b) {
    return b && b.reply_when === "auto" ? tt("rp.tt_on") : "";
  }

  // ---------------------------------------------------------------- panel của một bot
  // `opts.idle`: the bot is not in Auto-judge mode, so the judge does not run for it. `opts.onEdit`: opens the bot form.
  async function openPanel(bot, opts) {
    opts = opts || {};
    var box = el('<div class="cb-modal"><div class="cb-form cb-rp-form">' +
      '<h3>' + esc(tt("rp.title", { name: bot.name })) + '</h3>' +
      '<div class="cb-rp-body"><div class="pg-loading">' + esc(tt("common.loading")) + '</div></div>' +
      '<div class="cb-form-acts">' +
        '<button class="s-btn-ghost" id="rpForget" type="button">' + esc(tt("rp.forget")) + '</button>' +
        '<button class="s-btn" id="rpClose" type="button">' + esc(tt("common.close")) + '</button>' +
      '</div></div></div>');
    document.body.appendChild(box);
    var dong = function () { if (box.parentNode) box.parentNode.removeChild(box); };
    box.onmousedown = function (e) { if (e.target === box) dong(); };
    box.querySelector("#rpClose").onclick = dong;
    var than = box.querySelector(".cb-rp-body");
    var base = "/chatbots/" + encodeURIComponent(bot.id) + "/reply-policy";
    var soloSilent = false, d = null;

    async function tai() {
      try { d = await api(base + "?limit=100" + (soloSilent ? "&only_silent=true" : "") +
        (opts.convId ? "&conv_id=" + encodeURIComponent(opts.convId) : "")); }
      catch (e) { than.textContent = tt("rp.load_err") + " " + e.message; return; }
      ve();
      return true;
    }

    // The judge only runs in groups for a bot in Auto-judge mode. Say so up front instead of an empty list nobody
    // can explain; how to turn it on opens from (i).
    function idleHtml() {
      if (!opts.idle) return "";
      return '<div class="cb-rp-idle"><span>' + esc(tt("rp.idle")) + infoBtn() + '</span>' +
        (opts.onEdit ? '<button type="button" class="s-btn-ghost rp-edit">' + esc(tt("common.edit")) + '</button>' : '') +
        '</div>' + infoBody(esc(tt("rp.idle_h")));
    }

    function chip(cls, text) { return '<span class="cb-rp-chip ' + cls + '">' + esc(text) + '</span>'; }

    function chuBot() { return (d.config && d.config.trainer_ids) || []; }
    function tenNguoi(sid) {
      var person = (d.people || {})[sid] || {};
      if (person.name && person.name !== sid) return person.name;
      var ds = d.decisions || [];
      for (var i = 0; i < ds.length; i++) {
        var name = String(ds[i].sender || "").trim();
        if (ds[i].sender_id === sid && name && name !== sid) return name;
      }
      return tt("rp.owner_unknown");
    }
    function identity(sid) {
      var p = (d.people || {})[sid] || {};
      return (/^https:\/\//.test(p.avatar) ? '<img width="24" height="24" alt="" referrerpolicy="no-referrer" src="' +
        esc(p.avatar) + '">' : "") + chip("", tenNguoi(sid)) + (p.account ? " · " + esc(p.account) : "") +
        (p.level ? chip("", p.level === "full" ? tt("rp.full_private") : tt("rp.other_private", { level: p.level_label || p.level })) : "");
    }
    async function luuChu(ids) {
      await api("/chatbots/" + encodeURIComponent(bot.id) + "/update",
                { method: "POST", body: fd({ reply_policy: JSON.stringify({ trainer_ids: ids }) }) });
      if (!await tai() || ids.length !== chuBot().length || ids.some(function (id) { return chuBot().indexOf(id) < 0; })) {
        throw new Error(tt("rp.owner_failed"));
      }
      window.alert(tt("rp.owner_changed"));
    }
    function khoiChu() {
      var ids = chuBot();
      var h = '<div class="cb-rp-owners"><div class="cb-sub">' + esc(tt("rp.owner_lb")) + (ids.length ? infoBtn() : "") + '</div>';
      h += '<div class="cb-hint">' + esc(tt("rp.role_hint")) + '</div>';
      if (d.person) {
        var sid = d.person;
        h += '<div class="cb-rp-ownlist">' + identity(sid) +
          (ids.indexOf(sid) >= 0 ? chip("ok", tt("rp.owner_badge")) :
            chip("off", tt("rp.not_owner")) + '<button type="button" class="cb-rp-lnk rp-owner" data-sid="' +
            esc(sid) + '">' + esc(tt("rp.is_owner")) + '</button>') + '</div>';
      }
      // Chưa có chủ: MỘT đoạn nói rõ hệ quả và cách đặt. Có chủ: danh sách kèm một dòng ngắn (điện thoại không nên nhồi chữ).
      // 0.214.0: with owners, the note opens from (i); with none, the state and what to press stay open.
      h += ids.length
        ? '<div class="cb-rp-ownlist">' + ids.map(function (sid) {
            return '<span class="cb-rp-own">' + identity(sid) +
              ' <button type="button" class="cb-rp-lnk rp-unowner" data-sid="' + esc(sid) + '" title="' + esc(tt("rp.owner_remove_tip")) + '">' +
              esc(tt("rp.owner_remove")) + '</button></span>';
          }).join("") + '</div>' + infoBody(esc(tt("rp.owner_h")))
        : '<div class="cb-hint">' + esc(tt("rp.owner_none")) + '</div>';
      return h + '</div>';
    }

    function dongQuyetDinh(x) {
      var noi = x.verdict === "reply";
      var diem = (x.score == null) ? "" : (Number(x.score).toFixed(2) + (x.threshold != null ? " / " + Number(x.threshold).toFixed(2) : ""));
      var ly = x.silence_code ? (CODE_LB[x.silence_code] ? tt(CODE_LB[x.silence_code]) : x.silence_code) : (x.reason || "");
      return '<div class="cb-rp-row" data-id="' + x.id + '">' +
        '<div class="cb-rp-h">' + chip(noi ? "ok" : "off", tt(noi ? "rp.verdict_reply" : "rp.verdict_silent")) +
          ' <b>' + esc(x.sender || "") + '</b>' +
          (x.sender_id && chuBot().indexOf(x.sender_id) >= 0 ? ' ' + chip("ok", tt("rp.owner_badge")) : '') +
          (x.sender_id && chuBot().indexOf(x.sender_id) < 0
            ? ' <button type="button" class="cb-rp-lnk rp-owner" data-sid="' + esc(x.sender_id) + '" title="' + esc(tt("rp.is_owner_tip")) + '">' +
              esc(tt("rp.is_owner")) + '</button>' : '') +
          ' <span class="cb-rp-ts">' + esc(gio(x.ts)) + '</span></div>' +
        '<div class="cb-rp-t">' + esc(x.text || "") + '</div>' +
        '<div class="cb-rp-m">' + esc(ly) + (diem ? ' · ' + esc(diem) : '') +
          (x.label ? ' ' + chip(x.label === "correct" ? "ok" : "warn", tt(LABEL_LB[x.label] || "rp.label_correct")) : '') +
          (x.candidate ? ' <button type="button" class="cb-rp-lnk rp-thumb" data-t="up" title="' +
              esc(tt(noi ? "rp.thumb_up_reply" : "rp.thumb_up_silent")) + '">' + esc(tt("rp.thumb_up")) + '</button>' +
            '<button type="button" class="cb-rp-lnk rp-thumb" data-t="down" title="' +
              esc(tt(noi ? "rp.thumb_down_reply" : "rp.thumb_down_silent")) + '">' + esc(tt("rp.thumb_down")) + '</button>' : '') +
        '</div></div>';
    }

    function ve() {
      var s = d.stats || {};
      var h = idleHtml() + '<div class="cb-sum">' + esc(tt("rp.stats", { decisions: s.decisions || 0, silent: s.silent || 0,
        labeled: s.labeled || 0, cases: s.cases || 0, lessons: s.lessons || 0 })) + '</div>';
      // What the Right/Wrong buttons mean opens from (i) after the panel hint (0.214.0).
      h += '<div class="cb-hint">' + esc(tt("rp.panel_h")) + infoBtn() + '</div>' + infoBody(esc(tt("rp.thumb_hint")));
      h += khoiChu();
      h += '<label class="cb-rp-learn"><input type="checkbox" id="rpSolo"' + (soloSilent ? " checked" : "") + '> ' +
        esc(tt("rp.only_silent")) + '</label>';
      h += '<div class="cb-rp-list">' + ((d.decisions || []).length
        ? d.decisions.map(dongQuyetDinh).join("")
        : '<div class="cb-empty">' + esc(opts.idle ? tt("rp.empty_idle") : tt("rp.empty")) + '</div>') + '</div>';
      h += '<div class="cb-sub">' + esc(tt("rp.lessons")) + '</div>' + ((d.lessons || []).length
        ? '<ul class="cb-rp-ul">' + d.lessons.map(function (x) { return '<li>' + esc(x.text) + '</li>'; }).join("") + '</ul>'
        : '<div class="cb-hint">' + esc(tt("rp.no_lessons")) + '</div>');
      h += '<div class="cb-sub">' + esc(tt("rp.cases")) + '</div>' + ((d.cases || []).length
        ? '<div class="cb-rp-list">' + d.cases.map(function (c) {
            return '<div class="cb-rp-row" data-case="' + c.id + '"><div class="cb-rp-h">' +
              chip(c.correct_verdict === "reply" ? "ok" : "off", tt(c.correct_verdict === "reply" ? "rp.verdict_reply" : "rp.verdict_silent")) +
              ' ' + chip("", tt(SOURCE_LB[c.source] || "rp.source_auto")) +
              ' <button type="button" class="cb-rp-lnk rp-case-del">' + esc(tt("rp.case_del")) + '</button></div>' +
              '<div class="cb-rp-t">' + esc(c.text || "") + '</div></div>';
          }).join("") + '</div>'
        : '<div class="cb-hint">' + esc(tt("rp.no_cases")) + '</div>');
      if (d.role_profile) h += '<div class="cb-sub">' + esc(tt("rp.role_lb")) + '</div><pre class="cb-rp-pre">' + esc(d.role_profile) + '</pre>';
      than.innerHTML = h;
      var edit = than.querySelector(".rp-edit");
      if (edit) edit.onclick = function () { dong(); opts.onEdit(); };
      var solo = than.querySelector("#rpSolo");
      if (solo) solo.onchange = function () { soloSilent = solo.checked; tai(); };
      than.querySelectorAll(".rp-thumb").forEach(function (b) {
        b.onclick = async function () {
          var id = b.closest(".cb-rp-row").dataset.id;
          try { await api(base + "/label", { method: "POST", body: fd({ decision_id: id, thumb: b.dataset.t }) }); await tai(); }
          catch (e) { window.alert(e.message); }
        };
      });
      than.querySelectorAll(".rp-owner").forEach(function (b) {
        b.onclick = async function () {
          var person = (d.people || {})[b.dataset.sid] || {};
          if (!window.confirm(tt("rp.owner_confirm", { name: tenNguoi(b.dataset.sid) +
              (person.account ? " · " + person.account : ""), id: b.dataset.sid, bot: bot.name }))) return;
          try { await luuChu(chuBot().concat([b.dataset.sid])); } catch (e) { window.alert(e.message); }
        };
      });
      than.querySelectorAll(".rp-unowner").forEach(function (b) {
        b.onclick = async function () {
          var sid = b.dataset.sid;
          try { await luuChu(chuBot().filter(function (x) { return x !== sid; })); } catch (e) { window.alert(e.message); }
        };
      });
      than.querySelectorAll(".rp-case-del").forEach(function (b) {
        b.onclick = async function () {
          var id = b.closest(".cb-rp-row").dataset["case"];
          try { await api(base + "/cases/" + encodeURIComponent(id) + "/delete", { method: "POST" }); await tai(); }
          catch (e) { window.alert(e.message); }
        };
      });
    }

    box.querySelector("#rpForget").onclick = async function () {
      if (!window.confirm(tt("rp.forget_confirm"))) return;
      try { await api(base + "/forget", { method: "POST", body: fd({}) }); await tai(); }
      catch (e) { window.alert(e.message); }
    };
    await tai();
  }

  window.JavisReplyPolicy = { formHtml: formHtml, summary: summary, openPanel: openPanel, codeLabel: codeLabel };
})();
