/* chat-check-card.js - the failed-check job card acts in the web chat (2026-12-15).

   Owner: the card with the points and the buttons lived only in an assistant's Jobs tab, while the chat got text and
   reply buttons that sent a message for the AI to act on (slow, a model turn, sometimes misread). Now the "kiem" card
   (chat-viec.js) reads the job's live state (GET /kanban/task/acceptance) and shows what the job did, the points with
   tick boxes and the two buttons, which call the same route as the Jobs tab. A pick made anywhere (here, the Jobs tab,
   the Tasks page) fires `javis:agent-jobs-changed`, and every such card on screen reads its job again, so they never
   disagree. Until the state arrives, or if it cannot be read, the stored text of the message stays as it was.

   Lazy group "checkcard" (nap-cham.js): fetched the first time such a card is drawn, not when the app opens, so the
   start-up bundle stays small. */
(function () {
  "use strict";

  function tw(key, vars) {
    if (typeof window !== "undefined" && window.t) return window.t(key, vars);
    try {
      var s = require("./i18n/vi.json")[key] || key;
      return String(s).replace(/\{(\w+)\}/g, function (m, name) {
        return (vars && vars[name] != null) ? String(vars[name]) : m;
      });
    } catch (e) { return key; }
  }

  function esc(t) {
    return String(t == null ? "" : t)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function icon(name) {
    return (typeof ic === "function") ? ic(name) : "";
  }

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

  var API = { html: checkHtml, note: checkNote, bind: bindCheck };
  if (typeof window !== "undefined") window.JavisCheckCard = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})();
