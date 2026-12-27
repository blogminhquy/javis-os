/* models-panel.js - what the owner's Models page (console-models.js) and a person's own one (member-models.js) share
 * (2026-12-27; lazy groups "models" and "membermodels", loaded before either page): the popup of a card, the row and the
 * quota ring of an account, and the pull-up sheets.
 *
 * A card in the usage order is two short lines; everything it can do sits in its popup, one `.ord-panel` per card, kept
 * hidden inside the tab beside the list. They stay in the page (not in a layer on the body) so the sign-in, check and
 * update code of console-models.js and cli-updates.js finds its boxes with `el.querySelector` as before. The CSS lifts
 * the page above the top bar and the menu while one is open (`.cview:has(.ord-panel.on)`).
 *
 *   open(el, pid, part)   shows one popup, scrolled to `part` ("login") when given
 *   close(el)             hides it, focus back on its card
 *   restore(el)           after a redraw: the same popup again, same scroll, no animation
 *   ringSvg, meterHtml, openMeters   the ring button and the panel that opens under the row
 *   arrows, acctRow       the markup of a row
 *   sheets(el)            every picker, menu and confirmation of the page, as a pull-up sheet above the popup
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

  // The name on a card and its popup: short, so a phone shows it whole.
  const SHORT = { "openai-oauth": "ChatGPT", "grok-cli": "Grok Build", "antigravity-cli": "Antigravity" };
  api.cardName = (p) => SHORT[p.id] || p.label;

  // ---- the markup of a row ----
  var ST_IC = { ready: "circle-check", rest: "clock", off: "pause" };
  function esc(s) { return root.JavisConsoleKit.esc(s); }
  // The two small arrows of a card or an account row (owner 21/12/2026). `key` names what moves ("prov", or the
  // row's data-dnd), `id` which one, so the focus can follow it after the redraw.
  const arrows = (key, id, name, i, n) => n < 2 ? "" : `<span class="ord-ars">${[-1, 1].map((d) => {
    const off = d < 0 ? i === 0 : i === n - 1;
    return `<button type="button" class="ord-ar" data-mv="${esc(key)}" data-mv-id="${esc(id)}" data-d="${d}"${off ? " disabled" : ""} aria-label="${esc(t(d < 0 ? "models.mv_up" : "models.mv_down", { ten: name }))}">${ic(d < 0 ? "chevron-up" : "chevron-down")}</button>`;
  }).join("")}</span>`;
  // One row of the list in a card's popup: the quota ring (a plan that reports a meter) or an icon, the name, its
  // state, what it runs now, the ⋯ (`menu`: its attributes, "" for none) and the arrows. `data-share-*` are filled by a
  // plugin that shares accounts with staff (ai-share-slot.js).
  const acctRow = (o) => {
    const pills = (o.chat ? `<span class="ord-pill chat">${esc(t("models.acct_chat"))}</span>` : "")
      + (o.bg ? `<span class="ord-pill bg">${esc(t("models.acct_bg"))}</span>` : "");
    const lead = o.ring ? `<button type="button" class="ord-ring" data-ring="${esc(o.ring)}" data-ring-id="${esc(o.id)}" aria-expanded="false" aria-haspopup="dialog" aria-label="${esc(t("models.ring_open", { ten: o.name }))}">${ringSvg(null)}</button>`
      : `<span class="ord-ai">${ic(o.icon)}</span>`;
    return `<li class="ord-acct${o.off ? " off" : ""}${o.chat ? " inuse" : o.bg ? " inuse-bg" : ""}" ${o.dnd ? `data-dnd="${esc(o.dnd)}" data-id="${esc(o.id)}"` : `data-muse-acct="${esc(o.id)}"`}>
          ${lead}
          <span class="ord-atxt"><span class="ord-aname"><span data-share-name>${esc(o.name)}</span><span class="ord-tag" data-share-tag hidden></span></span>
            <span class="ord-ast ${o.cls}">${ic((o.ics || ST_IC)[o.cls])}<span>${esc(o.st)}<span data-share-sub></span></span></span>${pills}</span>
          ${o.menu ? `<button type="button" class="ord-ib" ${o.menu} aria-haspopup="dialog" aria-label="${esc(t("models.acct_menu", { ten: o.name }))}">${ic("ellipsis")}</button>` : ""}
          ${o.dnd ? arrows(o.dnd, o.id, o.name, o.i, o.n) : ""}
        </li>`;
  };

  // ---- the two meters under a row ----
  function meterRow(label, w, n) {
    const PL = root.JavisPlanLimit;
    const lv = PL.level(w.pct, n && n.canh_bao, n && n.sat), rs = PL.resetText(w), used = t("lim.used", { n: w.pct });
    return `<div class="lim-row"><div class="lim-row-h"><span class="lim-name">${esc(label)}${rs ? ` <small class="lim-reset">${esc(rs)}</small>` : ""}</span>`
      + `<span class="lim-pct lim-${lv}" title="${esc(used)}" aria-label="${esc(used)}">${w.pct}%</span></div>`
      + `<div class="lim-bar" role="progressbar" aria-label="${esc(label)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${w.pct}">`
      + `<i class="lim-${lv}" style="width:${Math.min(100, w.pct)}%"></i></div></div>`;
  }
  // `d`: the account's {five_hour, seven_day, at}, plus `het` (a refusal) on the one in use. `model`: the card's chosen
  // model ("" = the CLI's default). A refusal shows red by the composer ring's own rule (PL.hetApplies): one model's own
  // limit stays an amber note on a card set to another model.
  function meterHtml(brain, d, n, model, title) {
    const PL = root.JavisPlanLimit, K = root.JavisConsoleKit;
    const hm = (s) => new Date(s * 1000).toLocaleTimeString(K.LOC(), { hour: "2-digit", minute: "2-digit" });
    const meter = d && (d.five_hour || d.seven_day), h = d && d.het;
    const at = meter && d.at ? hm(d.at) + (Date.now() / 1000 - d.at > 86400 ? " " + new Date(d.at * 1000).toLocaleDateString(K.LOC()) : "") : "";
    let out = `<div class="ord-lp-h"><b>${esc(title)}${at ? `<small>${esc(t("lim.card_at", { time: at }))}</small>` : ""}</b>`
      + `<button type="button" class="ord-lp-x" aria-label="${esc(t("common.close"))}">${K.X_ICON}</button></div>`;
    if (h && PL.hetApplies(h, model)) {
      out += `<div class="lim-het"><p class="lim-het-h">${esc(t("lim.het", { time: hm(h.at) }))}</p><p class="lim-het-r">${esc(h.reset
        ? PL.resetText({ resets_at: h.reset }) : t("lim.het_no_reset", { brand: (PL.BRAND || {})[brain] || "" }))}</p></div>`;
    } else if (h) {
      out += `<p class="lim-het-o">${esc(t("lim.het_other", { model: h.model, time: hm(h.at) }))}</p>`;
    }
    if (!meter) return out + `<p class="lim-none">${esc(t("models.ring_none"))}</p>`;
    if (d.five_hour) out += meterRow(t("lim.session"), d.five_hour, n);
    if (d.seven_day) out += meterRow(t("lim.week"), d.seven_day, n);
    return out;
  }

  // ---- the pull-up sheets (05/11/2026): one open at a time, kept on the page `el` ----
  // The open sheet is kept on the tab, not in one draw: a redraw behind it must leave Escape and Back closing it first.
  let sheetOwner = null, sheetBound = false;
  function sheets(el) {
    const closePop = () => {
      if (!el._ordPop) return false;
      const o = el._ordPop;
      el._ordPop = null;
      if (o.slider) o.slider.destroy();
      if (o.onClose) o.onClose();
      o.el.remove();
      if (o.back) o.back.remove();
      if (o.btn) o.btn.setAttribute("aria-expanded", "false");
      return true;
    };
    // A phone keeps its keyboard down until a box is tapped; a computer types at once.
    const phone = () => window.matchMedia("(max-width: 600px)").matches;
    const shell = (wrap, cls, title, sub, logo) => {
      const back = document.createElement("div");
      back.className = "ord-sheet-back";
      back.onclick = () => closePop();      // on its own click: gone at the press, a finger's tap would land on what is under it
      const pop = document.createElement("div");
      pop.className = "ord-pop ord-sheet " + cls;
      pop.setAttribute("aria-modal", "true");
      pop.innerHTML = `<div class="ord-sheet-grab" aria-hidden="true"></div>
        <div class="ord-sheet-head">${logo || ""}<b>${esc(title)}${sub ? `<small>${esc(sub)}</small>` : ""}</b>
          <button type="button" class="ord-sheet-x" aria-label="${esc(t("common.close"))}">${root.JavisConsoleKit.X_ICON}</button></div>
        <div class="ord-sheet-body"></div>`;
      document.body.appendChild(back);
      document.body.appendChild(pop);
      pop.querySelector(".ord-sheet-x").onclick = () => closePop();
      return { pop: pop, body: pop.querySelector(".ord-sheet-body"), sheet: true, back: back };
    };
    el._ordClose = closePop;
    // One pair of document listeners for every visit of the page (2026-11-10): `el` is a new element each time, and
    // a pair bound per element stayed on the document with its old page for good. They act on the page drawn last.
    sheetOwner = el;
    if (!sheetBound) {
      sheetBound = true;
      document.addEventListener("pointerdown", (e) => {
        const o = sheetOwner;
        if (o && o._ordClose && !(e.target.closest && e.target.closest(".ord-chips, .ord-pop, .ord-sheet-back"))) o._ordClose();
      }, true);
      document.addEventListener("keydown", (e) => { const o = sheetOwner; if (e.key === "Escape" && o && o._ordClose && o._ordClose()) e.preventDefault(); });
    }
    // The popup of each card, after the listener above: Escape closes a sheet first, then the popup.
    bind(el, { close: closePop });
    const opened = (btn, sh, slider, onClose) => {
      el._ordPop = { el: sh.pop, btn: btn || null, slider: slider || null, back: sh.back || null, onClose: onClose || null };
      if (btn) btn.setAttribute("aria-expanded", "true");
    };
    // A menu in the Tasks page's style: groups of finger-sized rows, an icon tile in front, a short line under the
    // label, the risky one in red at the end. Row: { ic, label, sub, tone, danger, sel, run }. A falsy row is skipped.
    const menuSheet = (btn, title, groups, sub, logo) => {
      closePop();
      const sh = shell(null, "ord-msheet", title, sub, logo);
      sh.pop.setAttribute("role", "dialog");
      sh.pop.setAttribute("aria-label", title);
      const flat = [];
      sh.body.innerHTML = groups.map(g => (g || []).filter(Boolean)).filter(g => g.length).map(g => `<div class="ord-mgrp">${g.map(m => {
        flat.push(m);
        return `<button type="button" class="ord-mi${m.danger ? " danger" : ""}${m.tone ? " " + m.tone : ""}" data-mi="${flat.length - 1}"${m.sel ? ' aria-current="true"' : ""}><span class="ord-mic">${ic(m.ic)}</span><span class="ord-mt">${esc(m.label)}${m.sub ? `<span class="ord-ms">${esc(m.sub)}</span>` : ""}</span></button>`;
      }).join("")}</div>`).join("");
      sh.body.onclick = (e) => {
        const b = e.target.closest(".ord-mi[data-mi]");
        if (!b) return;
        const m = flat[Number(b.dataset.mi)];
        if (m.sel) return;
        closePop();
        m.run();
      };
      opened(btn, sh);
      return sh;
    };
    // The browser's confirm box is replaced by a sheet: Keep, and the risky button in red.
    const confirmSheet = (btn, title, text, okLabel, okIcon, run) => {
      closePop();
      const sh = shell(null, "ord-msheet", title);
      sh.pop.setAttribute("role", "alertdialog");
      sh.pop.setAttribute("aria-label", title);
      sh.body.innerHTML = `<p class="ord-cq">${esc(text)}</p>
        <div class="ord-btns"><button type="button" class="ord-btn" data-cf="no">${esc(t("models.keep"))}</button>
          <button type="button" class="ord-btn red" data-cf="yes">${ic(okIcon)}${esc(okLabel)}</button></div>`;
      sh.body.onclick = (e) => {
        const b = e.target.closest("[data-cf]");
        if (!b) return;
        closePop();
        if (b.dataset.cf === "yes") run();
      };
      opened(btn, sh);
    };
    // One card's own models: `none` ("" = nothing picked) first, then the model in use (`now`), then the rest A-Z, so a
    // long catalog (Groq lists dozens of odd ids) never buries the one row people look for. `source`: {peek, refresh}.
    // Every open asks the server again (2026-11-23). It used to open on `peek` and ask only when nothing was in hand,
    // so a list kept from earlier stayed for good: 3 models of a switched-off account while the account in use had 10.
    // What is in hand is drawn at once, with a "loading" line under it, and the fresh list replaces it when it comes.
    const modelSheet = (btn, o) => {
      closePop();
      const sh = shell(null, "mb-pop", o.title);
      const pop = sh.pop, now = o.now || "", src = o.source;
      pop.setAttribute("role", "listbox");
      sh.body.innerHTML = `<input class="mb-search" type="search" enterkeyhint="search" placeholder="${esc(t("mpick.search_ph"))}">`
        + `<div class="ord-mlist"></div>`;
      let ids = src ? src.peek() : [], q = "", loading = !!src;
      const row = (id) => {
        const on = id === now;
        return `<div class="mb-item${on ? " cur" : ""}" role="option" tabindex="0" aria-selected="${on}" data-m="${esc(id)}"><span class="tick">${on ? ic("check", { cls: "ic-ok" }) : ""}</span><span class="ord-mname">${esc(id || o.none)}</span></div>`;
      };
      const wait = `<div class="mb-empty pg-loading">${esc(t("mpick.loading"))}</div>`;
      const draw = () => {
        const box = sh.body.querySelector(".ord-mlist");
        if (ids == null) { box.innerHTML = wait; return; }
        const f = q.trim().toLowerCase();
        const hit = (id) => !f || (id || o.none).toLowerCase().includes(f);
        const rest = ids.filter(id => id && id !== now).sort((a, b) => a.localeCompare(b));
        const top = [""].concat(now ? [now] : []).filter(hit);
        const all = rest.filter(hit);
        box.innerHTML = (!top.length && !all.length ? `<div class="mb-empty">${esc(t("mpick.no_match"))}</div>`
          : top.map(row).join("") + (all.length ? `<div class="mb-prov ord-msec"><span>${esc(t("models.sheet_all"))}</span></div>`
            + all.slice(0, 200).map(row).join("") : ""))
          + (loading ? wait : "");   // last, so the rows above never jump when the fresh list lands
      };
      draw();
      opened(btn, sh);
      if (src) src.refresh().then(x => {
        loading = false;
        // An empty answer does not wipe a list already in hand (the server or the network failed this once).
        if ((x && x.length) || ids == null) ids = x || [];
        if (el._ordPop && el._ordPop.el === pop) draw();
      });
      const inp = sh.body.querySelector(".mb-search");
      inp.oninput = () => { q = inp.value; draw(); };
      sh.body.onclick = (e) => {
        const it = e.target.closest(".mb-item[data-m]");
        if (!it) return;
        closePop();
        o.pick(it.dataset.m);
      };
      sh.body.onkeydown = (e) => { if (e.key === "Enter" && e.target.classList.contains("mb-item")) e.target.click(); };
      // A computer types at once; a phone keeps the keyboard down until the search box is tapped.
      if (!phone()) inp.focus();
    };
    return { closePop, phone, shell, opened, menuSheet, confirmSheet, modelSheet };
  }

  api.arrows = arrows;
  api.acctRow = acctRow;
  api.meterHtml = meterHtml;
  api.sheets = sheets;
  api.open = open;
  api.close = close;
  api.remember = remember;
  api.restore = restore;
  api.bind = bind;
  api.openMeters = openMeters;
  api.closeMeters = closeMeters;
  root.JavisModelsPanel = api;
})(typeof window !== "undefined" ? window : globalThis);
