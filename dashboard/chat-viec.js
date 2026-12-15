/* chat-viec.js - the viec nen (viec ngam) trong khung chat Javis (0.64.48).

   Van de (chu repo bao 2026-09-24: "man hinh hien thi cua tao viec ngam trong luc chat trong
   rat chan va tho ket"): ket qua viec nen quay ve khung chat chi la mot bong bong chu tron,
   dau dong la emoji server dan cung, cuoi dong la cau "Xem chi tiet o trang Viec." khong bam
   duoc. Luc giao viec bang giong thi chi co mot dong chu nghieng mo, F5 la mat.

   Server nay gan kem mot khoi an o dau noi dung:
       <!-- JAVIS_VIEC: {"kind":"task","status":"done","title":"...","id":"..."} -->
   (cung khuon voi JAVIS_ASK). File nay boc khoi do ra va ve:
     - the KET QUA: dong dau co icon trang thai, nhan ("Viec nen xong", "bi chan"...), ten viec
       va nut mo trang Viec; than la markdown nhu moi cau tra loi.
     - dong DA GIAO (status "giao"): mot dong gon duoi cau xac nhan cua giong noi.
   Khoi nam ngay trong noi dung da luu nen F5, mo lai hoi thoai, localStorage deu ve lai dung.

   Ham `tach` THUAN de test bang node. Ghi chu: KHONG dung ky tu em dash o bat ky dau.

   2026-12-02 (owner): with 3-4 schedules a day, each result card 5-10 lines long, the conversation kept growing.
   A reminder or loop that ran fine now folds to one line (icon, name, run time, Show button); Show opens the result.
   Failed, blocked, asking or unverified cards stay open: those are what the owner has to read. */
(function () {
  "use strict";

  var RE = /<!--\s*JAVIS_VIEC:\s*([\s\S]*?)\s*-->\s*/;

  function tw(khoa, bien) {
    if (typeof window !== "undefined" && window.t) return window.t(khoa, bien);
    try {
      var s = require("./i18n/vi.json")[khoa] || khoa;
      return String(s).replace(/\{(\w+)\}/g, function (m, ten) {
        return (bien && bien[ten] != null) ? String(bien[ten]) : m;
      });
    } catch (e) { return khoa; }
  }

  function esc(t) {
    return String(t == null ? "" : t)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  var TRANG_THAI = {
    done: { ic: "circle-check", nhan: "viec.st_done" },
    review: { ic: "clipboard-check", nhan: "viec.st_review" },
    // 0.411.0: an hourglass, not a warning sign: a paused job is Javis's to handle, not the owner's to fix.
    blocked: { ic: "hourglass", nhan: "viec.st_blocked" },
    hoi: { ic: "circle-help", nhan: "viec.st_hoi" },
    // 2026-11-08: the acceptance check failed a finished job; the owner picks a button on the Tasks page.
    kiem: { ic: "circle-alert", nhan: "viec.st_kiem" },
    failed: { ic: "circle-x", nhan: "viec.st_failed" },
    timeout: { ic: "hourglass", nhan: "viec.st_timeout" },
    cancelled: { ic: "circle-stop", nhan: "viec.st_cancelled" },
    giao: { ic: "loader", nhan: "viec.st_giao" }
  };

  /* Boc khoi JAVIS_VIEC. LUON tra `clean` da bo khoi, ke ca khi JSON hong: mot khoi hong
     khong duoc phep lot ra man hinh hay bi doc thanh tieng. */
  function tach(text) {
    var s = String(text == null ? "" : text);
    var m = s.match(RE);
    if (!m) return { clean: s, viec: null };
    var clean = (s.slice(0, m.index) + s.slice(m.index + m[0].length)).replace(/^\s+|\s+$/g, "");
    var v = null;
    try { v = JSON.parse(m[1]); } catch (e) { v = null; }
    if (!v || typeof v !== "object") return { clean: clean, viec: null };
    var st = String(v.status || "done");
    var acc = v && v.acceptance_check ? String(v.acceptance_check).slice(0, 40) : "";
    var card = {
      kind: String(v.kind || "task"),
      status: TRANG_THAI[st] ? st : "done",
      title: String(v.title || "").slice(0, 200),
      id: String(v.id || "")
    };
    if (acc) card.acceptance_check = acc;
    var at = Number(v.at);
    if (at > 0) card.at = at;
    return {
      clean: clean,
      viec: card
    };
  }

  function icon(ten, cls) {
    return (typeof ic === "function") ? ic(ten, cls ? { cls: cls } : undefined) : "";
  }

  // Loop va nhac hen song o trang Viec dinh ky, khong phai bang Kanban (0.64.49).
  // Việc chạy nền (0.64.66) không có trang nào liệt kê: thẻ không có nút mở trang.
  function trangCua(kind) {
    if (kind === "job") return "";
    // 0.199.0: webhooks and incidents live on the Recurring work page too (its Webhooks and Health sections).
    if (kind === "webhook") return "webhooks";   // 0.204.0: its own page
    if (kind === "watch") return "selfimprove";   // 0.239.0: tab Theo doi trang cua trang Viec dinh ky
    return (kind === "loop" || kind === "reminder" || kind === "incident") ? "selfimprove" : "kanban";
  }

  function moTrang(trang) {
    try { window.Alpine.store("nav").go(trang); } catch (err) { location.hash = "#p=" + trang; }
  }

  function isUnverified(card) {
    return !!(card && (card.status === "done" || card.status === "review") && card.acceptance_check === "unverified");
  }

  // Nhan theo LOAI truoc ("viec.loop_done": "Vong lap vua chay"), khong co thi nhan chung.
  function nhanCua(viec) {
    if (isUnverified(viec)) return tw("viec.st_unverified");
    var rieng = "viec." + viec.kind + "_" + viec.status;
    var chu = tw(rieng);
    if (chu && chu !== rieng) return chu;
    return tw((TRANG_THAI[viec.status] || TRANG_THAI.done).nhan);
  }

  function iconCua(viec) {
    if (isUnverified(viec)) return "triangle-alert";
    if (viec.kind === "reminder" && viec.status === "done") return "alarm-clock";
    return (TRANG_THAI[viec.status] || TRANG_THAI.done).ic;
  }

  // A reminder or loop that finished fine (not failed, not unverified) folds to its head line.
  function folds(viec) {
    return !!viec && (viec.kind === "reminder" || viec.kind === "loop") && viec.status === "done" && !isUnverified(viec);
  }

  // When the result came: "15:00" today, "15:00 01/12" on another day.
  function runTime(at, nowMs) {
    if (!at) return "";
    var d = new Date(Number(at) * 1000), now = new Date(nowMs != null ? nowMs : Date.now());
    if (isNaN(d.getTime())) return "";
    var two = function (n) { return (n < 10 ? "0" : "") + n; };
    var hm = two(d.getHours()) + ":" + two(d.getMinutes());
    var today = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
    return today ? hm : hm + " " + two(d.getDate()) + "/" + two(d.getMonth() + 1);
  }

  // The page a card leads to, as one icon button (owner, 2026-12-02: icons, less text); its name is the tooltip.
  function pageButton(trang) {
    if (!trang) return "";
    var name = tw(trang === "kanban" ? "viec.mo_trang" : "viec.mo_dinh_ky");
    return '<button type="button" class="viec-mo" data-trang="' + trang + '" title="' + esc(name) + '" aria-label="' +
      esc(name) + '">' + icon(trang === "kanban" ? "square-kanban" : "calendar") + "</button>";
  }

  /* The head of a folding card: a one-line strip like the background-job strip of the top bar (owner, 2026-12-02):
     a dot, the kind and the schedule's name, the run time, a caret. The strip is a button that opens and closes the
     result; the page link sits under it and shows only while the card is open. */
  function stripHead(viec, nowMs) {
    var when = runTime(viec.at, nowMs);
    var label = viec.kind === "loop" ? tw("viec.loop_short") : nhanCua(viec);
    var name = viec.title || label;
    return '<div class="viec-head viec-strip">' +
      '<button type="button" class="viec-pill" aria-expanded="false" title="' + esc(label + ": " + name) + '" aria-label="' +
      esc(label + ": " + name + (when ? ", " + when : "")) + '">' +
      '<span class="viec-kico" aria-hidden="true">' + icon(viec.kind === "loop" ? "repeat" : "alarm-clock") + "</span>" +
      '<span class="viec-pill-txt">' + esc(name) + "</span>" +
      (when ? '<span class="viec-pill-meta">' + esc(when) + "</span>" : "") +
      '<span class="viec-caret" aria-hidden="true"></span></button>' + pageButton(trangCua(viec.kind)) + "</div>";
  }

  /* Dong dau cua the ket qua. Tra chuoi HTML (da escape). */
  function dauThe(viec, nowMs) {
    if (folds(viec)) return stripHead(viec, nowMs);
    var trang = trangCua(viec.kind);
    return '<div class="viec-head">' +
      '<span class="viec-ico">' + icon(iconCua(viec)) + "</span>" +
      '<span class="viec-nhan">' + esc(nhanCua(viec)) + "</span>" +
      (viec.title ? '<span class="viec-ten" title="' + esc(viec.title) + '">' + esc(viec.title) + "</span>" : "") +
      pageButton(trang) + "</div>";
  }

  /* Dong "da giao lam nen" gon, nam duoi cau xac nhan cua giong noi. */
  function dongGiao(viec) {
    return '<div class="viec-giao">' + icon("list-todo") +
      "<span>" + esc(tw("viec.da_giao")) + "</span>" +
      (viec.title ? '<span class="viec-ten">' + esc(viec.title) + "</span>" : "") + "</div>";
  }

  /* O tra loi duoi the "viec nen hoi" (0.235.0): go cau tra loi la viec chay tiep, khoi roi khung chat. */
  function oTraLoi(viec) {
    return '<div class="viec-tl" data-id="' + esc(viec.id) + '">' +
      '<textarea class="viec-tl-o" rows="2" placeholder="' + esc(tw("viec.hoi_ph")) + '"></textarea>' +
      '<button type="button" class="viec-tl-gui">' + icon("send") + "<span>" + esc(tw("viec.hoi_gui")) + "</span></button>" +
      '<div class="viec-tl-bao" hidden></div></div>';
  }

  function ganTraLoi(msgEl) {
    var box = msgEl.querySelector && msgEl.querySelector(".viec-tl");
    if (!box || !box.addEventListener) return;
    var o = box.querySelector(".viec-tl-o"), nut = box.querySelector(".viec-tl-gui"),
      bao = box.querySelector(".viec-tl-bao");
    nut.addEventListener("click", function () {
      var chu = String(o.value || "").replace(/^\s+|\s+$/g, "");
      if (!chu) { o.focus(); return; }
      nut.disabled = true;
      var f = new FormData();
      f.append("id", box.getAttribute("data-id"));
      f.append("answer", chu);
      fetch("/kanban/task/answer", { method: "POST", body: f })
        .then(function (r) { return r.json(); })
        .then(function (r) {
          if (r && r.ok) {
            box.innerHTML = '<div class="viec-tl-xong">' + icon("circle-check") + "<span>" +
              esc(tw("viec.hoi_da_gui")) + "</span></div>";
            return;
          }
          nut.disabled = false;
          bao.hidden = false;
          bao.textContent = (r && r.error) || tw("viec.hoi_loi");
        })
        .catch(function () { nut.disabled = false; bao.hidden = false; bao.textContent = tw("viec.hoi_loi"); });
    });
  }

  /* ---- The failed-check card acts in the chat (2026-12-15) ----
     Owner: the card with the points and the buttons lived only in an assistant's Jobs tab, while the chat got text and
     reply buttons that sent a message for the AI to act on (slow, a model turn, sometimes misread). Now the "kiem" card
     reads the job's live state (GET /kanban/task/acceptance) and shows what the job did, the points with tick boxes and
     the two buttons, which call the same route as the Jobs tab. A pick made anywhere (here, the Jobs tab, the Tasks
     page) fires `javis:agent-jobs-changed`, and every such card on screen reads its job again, so they never disagree.
     Until the state arrives, or if it cannot be read, the stored text of the message stays as it was. */
  var CHECK_DID_FOLD = 160;
  var CHECK_STATE_KEYS = { accepted: "viec.kiem_s_accepted", redo: "viec.kiem_s_redo", done: "viec.kiem_s_done",
    other: "viec.kiem_s_other", closed: "viec.kiem_s_closed" };

  function checkPointsOf(view) {
    return ((view && view.points) || []).map(function (p) {
      return typeof p === "string" ? { text: p, detail: "", minor: false }
        : { text: String((p && p.text) || ""), detail: String((p && p.detail) || ""), minor: !!(p && p.minor) };
    }).filter(function (p) { return p.text; });
  }

  // The note sent with a redo: the ticked points when only some are ticked, then the owner's own words.
  function checkNote(points, picks, text) {
    var head = "", pick = (picks || []).filter(function (i) { return i >= 0 && i < points.length; });
    if (pick.length && pick.length < points.length) {
      head = tw("ajobs.ask.fix_only") + "\n" + pick.map(function (i) {
        var p = points[i];
        return "- " + p.text + (p.detail ? " (" + p.detail + ")" : "");
      }).join("\n");
    }
    return [head, String(text || "").replace(/^\s+|\s+$/g, "")].filter(Boolean).join("\n\n");
  }

  /* The card's body from the job's state and the card's own UI state. PURE, for the Node tests.
     ui: { pick: [indexes], more, detail, box, draft, busy, err, ok } */
  function checkHtml(view, ui) {
    ui = ui || {};
    if (!view || !view.state) return "";
    if (view.state !== "waiting") {
      var key = CHECK_STATE_KEYS[view.state] || CHECK_STATE_KEYS.closed;
      var good = view.state === "accepted" || view.state === "redo" || view.state === "done";
      return '<div class="viec-kiem-xong' + (good ? "" : " viec-kiem-khac") + '">' +
        icon(view.state === "redo" ? "rotate-cw" : good ? "circle-check" : "info") + "<span>" + esc(tw(key)) +
        (ui.ok ? " " + esc(ui.ok) : "") + "</span></div>";
    }
    var pts = checkPointsOf(view), pick = ui.pick || [], busy = !!ui.busy;
    var out = "";
    var did = String(view.did || "");
    if (did) {
      var long = did.length > CHECK_DID_FOLD;
      out += '<div class="viec-kiem-sec"><div class="viec-kiem-l">' + esc(tw("ajobs.ask.did_l")) + "</div>" +
        '<div class="viec-kiem-did' + (long && !ui.more ? " viec-kiem-clamp" : "") + '">' + esc(did) + "</div>" +
        (long ? '<button type="button" class="viec-kiem-link" data-k="more">' +
          esc(tw(ui.more ? "ajobs.ask.less" : "ajobs.ask.more")) + "</button>" : "") + "</div>";
    }
    if (pts.length) {
      var hasDetail = pts.some(function (p) { return p.detail; });
      out += '<div class="viec-kiem-sec"><div class="viec-kiem-l">' + esc(tw("ajobs.ask.check_head")) + "</div>" +
        '<ul class="viec-kiem-pts">' + pts.map(function (p, i) {
          var on = pick.indexOf(i) >= 0;
          return '<li><label class="viec-kiem-pt' + (on ? " on" : "") + '"><input type="checkbox" class="viec-kiem-ck" data-i="' +
            i + '"' + (on ? " checked" : "") + (busy ? " disabled" : "") + "><span>" + esc(p.text) +
            (p.minor ? ' <span class="viec-kiem-minor">' + esc(tw("ajobs.ask.minor")) + "</span>" : "") + "</span></label>" +
            (ui.detail && p.detail ? '<div class="viec-kiem-detail">' + esc(p.detail) + "</div>" : "") + "</li>";
        }).join("") + "</ul>" +
        (hasDetail ? '<button type="button" class="viec-kiem-link" data-k="detail">' +
          esc(tw(ui.detail ? "ajobs.ask.details_hide" : "ajobs.ask.details")) + "</button>" : "") + "</div>";
    } else {
      out += '<div class="viec-kiem-sec">' + esc(tw("ajobs.ask.check_none")) + "</div>";
    }
    if (ui.box) {
      out += '<textarea class="viec-kiem-o" rows="2" placeholder="' + esc(tw("viec.kiem_note_ph")) + '"' +
        (busy ? " disabled" : "") + ">" + esc(ui.draft || "") + "</textarea>";
    }
    var accept = '<button type="button" class="viec-kiem-btn' + (pick.length ? "" : " pri") + '" data-k="accept"' +
      (busy ? " disabled" : "") + ">" + icon("check") + "<span>" + esc(tw("ajobs.ask.accept")) + "</span></button>";
    var redoLabel = pick.length && pick.length < pts.length ? tw("ajobs.ask.fix_n", { n: pick.length })
      : ui.box && String(ui.draft || "").trim() ? tw("ajobs.ask.fix_send") : tw("ajobs.ask.fix");
    var redo = '<button type="button" class="viec-kiem-btn' + (pick.length ? " pri" : "") + '" data-k="fix"' +
      (busy ? " disabled" : "") + ">" + icon("rotate-cw") + "<span>" + esc(redoLabel) + "</span></button>";
    out += '<div class="viec-kiem-act">' + (pick.length ? redo + accept : accept + redo) + "</div>";
    out += '<div class="viec-kiem-sub">' + (ui.box ? "" : '<button type="button" class="viec-kiem-link" data-k="box">' +
      esc(tw("ajobs.ask.note")) + "</button>") +
      (view.retried ? '<span class="viec-kiem-chip">' + esc(tw("ajobs.ask.check_retried")) + "</span>" : "") + "</div>";
    if (ui.err) out += '<div class="viec-kiem-bao" role="alert">' + esc(ui.err) + "</div>";
    return out;
  }

  function checkDraw(box) {
    var k = box._check;
    if (!k || !k.view) return;
    box.innerHTML = checkHtml(k.view, k.ui);
    var msgEl = box._msgEl;
    // Once the live state is drawn, the stored text (points, how to answer, old reply buttons) is a second copy.
    if (msgEl && msgEl.classList) msgEl.classList.add("viec-kiem-live");
  }

  function checkLoad(box) {
    var id = box.getAttribute("data-id");
    if (!id || typeof fetch !== "function") return;
    fetch("/kanban/task/acceptance?id=" + encodeURIComponent(id))
      .then(function (r) { return r.json(); })
      .then(function (r) {
        if (!r || !r.ok) return;   // a job deleted since: the stored text stays
        var k = box._check;
        if (r.state !== "waiting") k.ui = { ok: k.ui.ok };
        k.view = r;
        checkDraw(box);
      })
      .catch(function () { /* offline: the stored text stays */ });
  }

  function checkPick(box, what) {
    var k = box._check, view = k && k.view;
    if (!view || view.state !== "waiting" || k.ui.busy) return;
    var f = new FormData();
    f.append("id", box.getAttribute("data-id"));
    f.append("decision", what);
    f.append("brain", "");   // the job id is enough; the chat does not know the job's brain
    if (what === "fix") f.append("note", checkNote(checkPointsOf(view), k.ui.pick, k.ui.box ? k.ui.draft : ""));
    k.ui.busy = true; delete k.ui.err; checkDraw(box);
    fetch("/kanban/task/acceptance", { method: "POST", body: f })
      .then(function (r) { return r.json(); })
      .then(function (r) {
        k.ui.busy = false;
        if (!r || !r.ok) { k.ui.err = (r && r.error) || tw("viec.hoi_loi"); checkDraw(box); return; }
        // Queued is not running: with AI self-running off the job only waits in the queue, so say so.
        k.ui = { ok: what === "fix" && r.orchestration === "off" ? tw("ajobs.ask.ok_board_off") : "" };
        try { window.dispatchEvent(new CustomEvent("javis:agent-jobs-changed")); } catch (e) { checkLoad(box); }
      })
      .catch(function () { k.ui.busy = false; k.ui.err = tw("viec.hoi_loi"); checkDraw(box); });
  }

  function bindCheck(msgEl, viec) {
    var bubble = msgEl.querySelector && msgEl.querySelector(".bubble");
    if (!bubble || !bubble.insertAdjacentHTML) return;
    bubble.insertAdjacentHTML("beforeend", '<div class="viec-kiem-box" data-id="' + esc(viec.id) + '"></div>');
    var box = bubble.querySelector(".viec-kiem-box");
    if (!box || !box.addEventListener) return;
    box._check = { view: null, ui: {} };
    box._msgEl = msgEl;
    box.addEventListener("click", function (e) {
      var b = e.target && e.target.closest ? e.target.closest("button[data-k]") : null;
      if (!b || b.disabled) return;
      var k = box._check, what = b.getAttribute("data-k");
      if (what === "more") k.ui.more = !k.ui.more;
      else if (what === "detail") k.ui.detail = !k.ui.detail;
      else if (what === "box") k.ui.box = true;
      else if (what === "accept" || what === "fix") { checkPick(box, what); return; }
      else return;
      checkDraw(box);
      if (what === "box") { var o = box.querySelector(".viec-kiem-o"); if (o && o.focus) o.focus(); }
    });
    box.addEventListener("change", function (e) {
      var t = e.target;
      if (!t || !t.classList || !t.classList.contains("viec-kiem-ck")) return;
      var i = Number(t.getAttribute("data-i")), pick = box._check.ui.pick || [];
      pick = pick.filter(function (x) { return x !== i; });
      if (t.checked) pick.push(i);
      box._check.ui.pick = pick.sort(function (a, b) { return a - b; });
      checkDraw(box);
    });
    box.addEventListener("input", function (e) {
      var t = e.target;
      if (!t || !t.classList || !t.classList.contains("viec-kiem-o")) return;
      var had = !!String(box._check.ui.draft || "").trim();
      box._check.ui.draft = t.value;
      // Only the redo button's words change ("Run it again" or "Send it back"): redraw just that, keep the caret.
      if (had !== !!String(t.value || "").trim() && !(box._check.ui.pick || []).length) {
        var span = box.querySelector('button[data-k="fix"] span');
        if (span) span.textContent = tw(String(t.value || "").trim() ? "ajobs.ask.fix_send" : "ajobs.ask.fix");
      }
    });
    checkLoad(box);
  }

  // A pick made anywhere: every failed-check card on screen reads its job again (one round, batched).
  var checkTimer = null;
  if (typeof window !== "undefined" && window.addEventListener && typeof document !== "undefined") {
    window.addEventListener("javis:agent-jobs-changed", function () {
      if (checkTimer) return;
      checkTimer = setTimeout(function () {
        checkTimer = null;
        var all = document.querySelectorAll ? document.querySelectorAll(".viec-kiem-box[data-id]") : [];
        for (var i = 0; i < all.length; i++) if (all[i]._check && !all[i]._check.ui.busy) checkLoad(all[i]);
      }, 300);
    });
  }

  /* Trang tri mot bong bong .msg-javis da ve xong theo khoi viec. */
  function ve(msgEl, viec) {
    if (!msgEl || !viec) return msgEl;
    if (viec.status === "giao") {
      var cu = msgEl.querySelector && msgEl.querySelector(".viec-giao");
      if (cu && cu.parentNode) cu.parentNode.removeChild(cu);
      var bubble0 = msgEl.querySelector(".bubble");
      if (bubble0 && bubble0.insertAdjacentHTML) bubble0.insertAdjacentHTML("afterend", dongGiao(viec));
      return msgEl;
    }
    msgEl.classList.add("msg-viec");
    msgEl.classList.add("viec-" + viec.status);
    msgEl.classList.add("viec-k-" + viec.kind);
    if (isUnverified(viec)) msgEl.classList.add("viec-unverified");
    var bubble = msgEl.querySelector(".bubble");
    if (bubble && bubble.insertAdjacentHTML) bubble.insertAdjacentHTML("afterbegin", dauThe(viec));
    if (viec.status === "hoi" && viec.id && bubble && bubble.insertAdjacentHTML) {
      bubble.insertAdjacentHTML("beforeend", oTraLoi(viec));
      ganTraLoi(msgEl);
    }
    if (viec.status === "kiem" && viec.id) bindCheck(msgEl, viec);
    var nut = msgEl.querySelector(".viec-mo");
    if (nut && nut.addEventListener) {
      var trang = trangCua(viec.kind);
      nut.addEventListener("click", function () { moTrang(trang); });
    }
    if (folds(viec)) {
      // Everything after the head goes into one .viec-than block, so bare text folds away too.
      try {
        var head = bubble && bubble.querySelector && bubble.querySelector(".viec-head");
        if (head && head.nextSibling && typeof document !== "undefined" && document.createElement) {
          var body = document.createElement("div");
          body.className = "viec-than";
          while (head.nextSibling) body.appendChild(head.nextSibling);
          bubble.appendChild(body);
        }
      } catch (e) { /* the stand-in DOM of the Node tests */ }
      msgEl.classList.add("viec-gon");
      var pill = msgEl.querySelector(".viec-pill");
      if (pill && pill.addEventListener) {
        pill.addEventListener("click", function () {
          var open = msgEl.classList.contains("viec-gon");   // folded now: this opens it
          if (open) msgEl.classList.remove("viec-gon"); else msgEl.classList.add("viec-gon");
          pill.setAttribute("aria-expanded", open ? "true" : "false");
        });
      }
    }
    return msgEl;
  }

  var API = { tach: tach, ve: ve, dauThe: dauThe, dongGiao: dongGiao, oTraLoi: oTraLoi, TRANG_THAI: TRANG_THAI,
    folds: folds, runTime: runTime, checkHtml: checkHtml, checkNote: checkNote };
  if (typeof window !== "undefined") window.JavisViec = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})();
