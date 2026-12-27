/* models-panel.js - the popup of a Models page card and the quota ring of an account row (2026-12-27; lazy group
 * "models", loaded before console-models.js, which draws the markup).
 *
 * A card in the usage order is two short lines; everything it can do sits in its popup, one `.ord-panel` per card, kept
 * hidden inside the tab beside the list. They stay in the page (not in a layer on the body) so the sign-in, check and
 * update code of console-models.js and cli-updates.js finds its boxes with `el.querySelector` as before. The CSS lifts
 * the page above the top bar and the menu while one is open (`.cview:has(.ord-panel.on)`).
 *
 *   open(el, pid, part)   shows one popup, scrolled to `part` ("login") when given
 *   close(el)             hides it, focus back on its card
 *   restore(el)           after a redraw: the same popup again, same scroll, no animation
 *   ring(w, name) / meters(...)   the ring button and the panel that opens under the row
 *
 * What is open is kept on `el._ordUi`, so a save that draws the tab again does not throw the owner out of the popup.
 * On a phone the system Back closes the popup instead of leaving the page. */
(function (root) {
  "use strict";

  /** The ring of one account. `w`: {max, muc} from /plan-limits/accounts, or null while the plan reported nothing yet
   *  (a dashed ring, never another account's number). */
  function ringSvg(w) {
    var r = 13, c = 2 * Math.PI * r, v = w ? Math.max(0, Math.min(100, Number(w.max) || 0)) : 0;
    return '<svg viewBox="0 0 34 34" width="34" height="34" aria-hidden="true">'
      + '<circle class="ord-ring-bg' + (w ? "" : " none") + '" cx="17" cy="17" r="' + r + '"/>'
      + (v ? '<circle class="ord-ring-v ' + (/^(ok|warn|bad)$/.test(w.muc) ? w.muc : "ok") + '" cx="17" cy="17" r="' + r
        + '" stroke-dasharray="' + (c * v / 100).toFixed(1) + " " + c.toFixed(1) + '" transform="rotate(-90 17 17)"/>' : "")
      + "</svg>";
  }

  var api = { ringSvg: ringSvg };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  var cur = null;          // the tab whose popup is open
  var step = false;        // our history entry is in place (phone)
  var skip = 0;            // popstate events our own history.back() is about to cause
  var bound = false;

  function phone() { try { return root.matchMedia("(max-width: 700px)").matches; } catch (e) { return false; } }
  function ui(el) { return el._ordUi || (el._ordUi = { showOff: false, set: false }); }
  function find(el, pid) { return pid ? el.querySelector('.ord-panel[data-panel="' + pid + '"]') : null; }
  function box(panel) { return panel.querySelector(".ord-panel-box"); }
  function opener(el, pid) { return el.querySelector('.ord-card[data-p="' + pid + '"] .ord-open'); }

  function pushStep() {
    if (step || !phone()) return;
    try { root.history.pushState({ jvmp: 1 }, ""); step = true; } catch (e) { /* no history: Back leaves as before */ }
  }
  function dropStep() {
    if (!step) return;
    step = false;
    skip++;
    try { root.history.back(); } catch (e) { skip--; }
  }

  function show(el, panel, still) {
    panel.classList.toggle("still", !!still);
    panel.hidden = false;
    panel.classList.add("on");
    var page = el.querySelector(".ord-page");
    if (page) page.inert = true;
    cur = el;
    pushStep();
  }
  function hide(el) {
    el.querySelectorAll(".ord-panel.on").forEach(function (p) { p.classList.remove("on"); p.hidden = true; });
    var page = el.querySelector(".ord-page");
    if (page) page.inert = false;
    closeMeters(el);
  }

  function open(el, pid, part) {
    var panel = find(el, pid);
    if (!panel) return;
    hide(el);
    ui(el).open = pid;
    show(el, panel, false);
    var b = box(panel), at = part && panel.querySelector('[data-sec="' + part + '"]');
    b.scrollTop = 0;
    b.focus({ preventScroll: true });
    if (at) at.scrollIntoView({ block: "start" });
  }
  function close(el, byBack) {
    var pid = ui(el).open;
    ui(el).open = "";
    hide(el);
    if (cur === el) cur = null;
    if (!byBack) dropStep(); else step = false;
    var o = pid && opener(el, pid);
    if (o) o.focus({ preventScroll: true });
  }
  /** Kept before a redraw, given back after it. */
  function remember(el) {
    var u = ui(el), p = find(el, u.open);
    u.scroll = p ? box(p).scrollTop : 0;
    u.upd = p ? !!p.querySelector(".ord-upd[open]") : false;
  }
  function restore(el) {
    var u = ui(el);
    if (u.open) {
      var p = find(el, u.open);
      if (!p) { close(el); return; }            // the card left the order (disconnected)
      if (u.upd && p.querySelector(".ord-upd")) p.querySelector(".ord-upd").open = true;
      show(el, p, true);
      box(p).scrollTop = u.scroll || 0;
      // Not from under a sheet someone is typing in.
      if (!document.querySelector(".ord-pop, .jb-layer")) box(p).focus({ preventScroll: true });
    }
    // An arrow pressed from the keyboard keeps the focus on the thing it moved; at the end of the list, on its other arrow.
    if (u.refocus) {
      var b = el.querySelector(u.refocus);
      if (b && b.disabled) b = b.parentElement.querySelector("button:not(:disabled)");
      if (b) b.focus({ preventScroll: true });
      u.refocus = "";
    }
  }

  // ---- the quota panel under a row: full width of the row, with its own close button ----
  function closeMeters(el) {
    var was = el.querySelector(".ord-lp");
    if (!was) return false;
    var li = was.closest(".ord-acct"), b = li && li.querySelector(".ord-ring");
    was.remove();
    if (b) b.setAttribute("aria-expanded", "false");
    return true;
  }
  function openMeters(el, btn, html, label) {
    var same = btn.getAttribute("aria-expanded") === "true";
    closeMeters(el);
    if (same) return;
    var li = btn.closest(".ord-acct"), d = document.createElement("div");
    d.className = "ord-lp";
    d.setAttribute("role", "dialog");
    d.setAttribute("aria-label", label);
    d.innerHTML = html;
    li.appendChild(d);
    btn.setAttribute("aria-expanded", "true");
    d.querySelector(".ord-lp-x").onclick = function () { closeMeters(el); btn.focus({ preventScroll: true }); };
    d.scrollIntoView({ block: "nearest" });
  }

  /** Once per draw of the tab. `sheet.close()` closes a pull-up sheet above the popup and says whether one was open. */
  function bind(el, sheet) {
    el._ordSheet = sheet;
    el.querySelectorAll(".ord-card[data-p]").forEach(function (card) {
      card.addEventListener("click", function (ev) {
        var b = ev.target.closest("button, a, input, label");
        if (b && !b.classList.contains("ord-open")) return;
        open(el, card.dataset.p);
      });
    });
    el.querySelectorAll("[data-panel-open]").forEach(function (b) {
      b.onclick = function () { open(el, b.dataset.panelOpen, b.dataset.part || ""); };
    });
    el.querySelectorAll(".ord-panel").forEach(function (p) {
      p.addEventListener("click", function (ev) {
        if (ev.target === p || ev.target.closest(".ord-panel-x")) { close(el); return; }
        if (!ev.target.closest(".ord-lp, .ord-ring")) closeMeters(el);
      });
      // Tab stays inside the popup; a sheet above it is on the body and has its own controls.
      p.addEventListener("keydown", function (ev) {
        if (ev.key !== "Tab") return;
        var all = Array.prototype.filter.call(p.querySelectorAll("button, a[href], input, textarea, select, summary"),
          function (x) { return !x.disabled && x.offsetParent !== null; });
        if (!all.length) return;
        var a = document.activeElement, first = all[0], last = all[all.length - 1];
        if (ev.shiftKey && (a === first || a === box(p))) { ev.preventDefault(); last.focus(); }
        else if (!ev.shiftKey && a === last) { ev.preventDefault(); first.focus(); }
      });
    });
    if (bound) return;
    bound = true;
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape" || ev.defaultPrevented || !cur || !cur.isConnected || !ui(cur).open) return;
      // The topmost layer goes first: an (i) popup or a plugin's own dialog, a sheet, the quota panel, then the popup.
      if (document.querySelector(".info-pop, .jb-layer")) return;
      if (cur._ordSheet && cur._ordSheet.close()) return;
      if (closeMeters(cur)) return;
      close(cur);
    });
    root.addEventListener("popstate", function (ev) {
      if (skip) { skip--; return; }
      if (!step || (ev.state && ev.state.jvmp)) return;      // a layer above ours went back to our entry
      step = false;
      if (!cur || !cur.isConnected || !ui(cur).open) { try { root.history.back(); } catch (e) { /* nothing below */ } return; }
      var dlg = document.querySelector(".jb-layer [data-jb='close']");      // a plugin's own dialog closes first
      if (dlg) { dlg.click(); pushStep(); return; }
      if ((cur._ordSheet && cur._ordSheet.close()) || closeMeters(cur)) { pushStep(); return; }
      close(cur, true);
    });
  }

  api.open = open;
  api.close = close;
  api.remember = remember;
  api.restore = restore;
  api.bind = bind;
  api.openMeters = openMeters;
  api.closeMeters = closeMeters;
  root.JavisModelsPanel = api;
})(typeof window !== "undefined" ? window : globalThis);
