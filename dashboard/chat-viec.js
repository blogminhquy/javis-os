/* chat-viec.js - the cards of background work inside the chat (0.64.48).

   The server puts one hidden block at the start of a stored message, so the card survives a reload:
       <!-- JAVIS_VIEC: {"kind":"task","status":"done","title":"...","id":"..."} -->
   `tach` takes it out (pure, tested under node) and `ve` draws it: a RESULT gets a head line (icon, kind, name, a button
   to its page) over the ordinary markdown; work just HANDED OVER ("giao") is one line under the spoken confirmation.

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

  // A failed-check card acts in the chat (2026-12-15): chat-check-card.js, lazy group "checkcard".
  function checkCard(msgEl, viec) {
    if (typeof window === "undefined") return;
    if (window.JavisCheckCard) { window.JavisCheckCard.bind(msgEl, viec); return; }
    if (window.JavisNapCham) {
      window.JavisNapCham.goi("checkcard", function () { if (window.JavisCheckCard) window.JavisCheckCard.bind(msgEl, viec); });
    }
  }

  // #2784: the error output of a failed script folds behind its label; the reason above it stays in sight.
  function foldDetails(bubble) {
    var code = bubble && bubble.querySelector(".code-wrap"), label = code && code.previousElementSibling;
    if (!label || !/:\s*$/.test(label.textContent)) return;
    var box = document.createElement("details"), head = document.createElement("summary");
    box.className = "viec-details";
    head.textContent = label.textContent.replace(/:\s*$/, "");
    label.replaceWith(box);
    box.append(head, code);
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
    if (viec.status === "kiem" && viec.id) checkCard(msgEl, viec);
    if (viec.status === "failed" && viec.kind === "reminder") foldDetails(bubble);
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
    folds: folds, runTime: runTime };
  if (typeof window !== "undefined") window.JavisViec = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})();
