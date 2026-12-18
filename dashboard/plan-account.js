/* plan-account.js - the account part of the usage panel (2026-12-18), loaded on demand (lazy group "planacct").
 * plan-limit.js keeps what start-up needs (the ring, reading GET /plan-limits/account, the clicks); this file draws:
 *  - the account pill on top of the panel: full width, the provider's logo, the e-mail or key name, the plan or the
 *    key's last four characters. Picking a model already picked the card, so the card is not repeated. With several
 *    accounts on the card the pill opens a drop-down, and one tap switches (plan-limit.js useAcc).
 *  - an API card's panel: the balance where the provider gives one, the key's own spending limit (OpenRouter), what
 *    Javis measured spending, and the provider's billing page.
 * It also handles the taps in the panel (plan-limit.js passes them on): open the drop-down, switch, add an account.
 * `s` is the panel's state from plan-limit.js (ctx). Names, e-mails and labels always go in as text.
 * Pure parts (row names, row states, which rows can be picked) are tested with node.
 */
(function () {
  "use strict";
  // A row of the account drop-down: its name (e-mail, else the owner's name for it, else its number) and its second
  // line (plan or key tail). `i` counts from 0 in the card's order.
  function accName(a, i, kind) {
    var n = String((a && (kind === "api" ? a.label : (a.email || a.label))) || "").trim();
    if (n) return { text: n };
    return { key: kind === "api" ? "lim.key_n" : "lim.acc_n", vars: { n: i + 1 } };
  }
  function accTier(a, kind) { return String((a && (kind === "api" ? a.tail : a.plan)) || ""); }
  // Why a row cannot run now, as a dictionary key ("" when it can): signed out and locked rows cannot be picked.
  function accState(a, now) {
    if (!a) return "";
    if (a.locked) return "lim.acc_locked";
    if (a.signed_in === false) return "lim.acc_out";
    if (a.resting_until && a.resting_until > now) return "lim.acc_rest";
    if (a.enabled === false) return "lim.acc_off";
    return "";
  }
  function canPick(a) { return !!a && !a.current && !a.locked && a.signed_in !== false; }

  var api = { accName: accName, accTier: accTier, accState: accState, canPick: canPick };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  // An API card's panel (2026-12-18): the balance where the provider gives one, the key's own spending limit
  // (OpenRouter), what Javis measured spending, and a link to the provider's billing page.
  function paintApi(pop, s) {
    var a = s.acct || {}, b = a.balance || {}, km = s.keyMeter(b), sp = a.spend || {}, n = s.nguong;
    var lv = km ? s.level(km.pct, n && n.canh_bao, n && n.sat) : "ok";
    var hasBal = b.remaining != null;
    pop.innerHTML = '<div class="lim-head"><span class="lim-h"></span><span class="lim-who"></span></div>' +
      (hasBal ? '<div class="lim-money"><span class="lim-big"></span><span class="lim-of"></span></div>' : "") +
      (b.empty ? '<p class="lim-het-o lim-empty"></p>' : "") +
      (km ? '<div class="lim-row lim-key"><div class="lim-row-h"><span class="lim-name"></span>' +
        '<span class="lim-pct lim-' + lv + '"></span></div>' +
        '<div class="lim-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + km.pct + '">' +
        '<i class="lim-' + lv + '" style="width:' + km.pct + '%"></i></div><div class="lim-reset"></div></div>' : "") +
      '<div class="lim-kv"><span></span><b></b></div><div class="lim-kv"><span></span><b></b></div>' +
      '<p class="lim-note"></p>' + (hasBal && b.at ? '<p class="lim-at"></p>' : "");
    pop.querySelector(".lim-h").textContent = s.tw("lim.title_api");
    pop.querySelector(".lim-who").textContent = s.API[s.provider] || "";
    if (hasBal) {
      pop.querySelector(".lim-big").textContent = money(b.remaining, b.currency);
      pop.querySelector(".lim-of").textContent = b.total != null ? s.tw("lim.bal_of", { total: money(b.total, b.currency) })
        : b.free_tier ? s.tw("lim.bal_free") : s.tw("lim.bal_left");
    }
    if (b.empty) pop.querySelector(".lim-empty").textContent = s.tw("lim.bal_empty");
    if (km) {
      pop.querySelector(".lim-key .lim-name").textContent = s.tw("lim.key_limit");
      pop.querySelector(".lim-key .lim-pct").textContent = km.pct + "%";
      pop.querySelector(".lim-key .lim-reset").textContent = money(km.used, b.currency) + " / " + money(km.limit, b.currency);
    }
    var kv = pop.querySelectorAll(".lim-kv");
    kv[0].firstChild.textContent = s.tw("lim.spend_today");
    kv[0].lastChild.textContent = money(sp.today, "USD");
    kv[1].firstChild.textContent = s.tw("lim.spend_month");
    kv[1].lastChild.textContent = money(sp.month, "USD");
    var note = pop.querySelector(".lim-note");
    if (!hasBal) note.appendChild(document.createTextNode(s.tw("lim.spend_est") + " "));
    if (a.balance_url) {
      var l = document.createElement("a");
      l.className = "lim-lnk";
      l.href = a.balance_url;
      l.target = "_blank";
      l.rel = "noopener noreferrer";
      l.textContent = s.tw("lim.bal_link", { brand: s.API[s.provider] || "" });
      note.appendChild(l);
    }
    if (!note.childNodes.length) note.remove();
    var at = pop.querySelector(".lim-at");
    if (at) at.textContent = s.tw("lim.card_at", { time: hm(b.at) });
  }

  var LOC = function () { return (window.JavisI18n && window.JavisI18n.locale()) || "vi-VN"; };
  function money(v, cur) {
    try {
      return new Intl.NumberFormat(LOC(), { style: "currency", currency: cur || "USD", minimumFractionDigits: 2,
        maximumFractionDigits: 2 }).format(Number(v) || 0);
    } catch (e) { return "$" + (Number(v) || 0).toFixed(2); }
  }
  function hm(epoch) {
    return new Date(epoch * 1000).toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" });
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  var CARET = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
  var CHECK = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';
  var PLUS = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
    'stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';

  // The account pill on top of the panel: full width (an e-mail must not decide its size), the s.provider's logo, the
  // account and its plan or key tail. With several accounts it opens the drop-down below it.
  function mountAcct(pop, s) {
    var a = s.acct;
    if (!a || !a.accounts || !a.accounts.length) return;
    var rows = a.accounts, kind = a.kind;
    var cu = rows.filter(function (r) { return r.current; })[0] || rows[0];
    var nm = accName(cu, rows.indexOf(cu), kind), tier = accTier(cu, kind), multi = rows.length > 1;
    // One sign-in that names nothing (Antigravity keeps no e-mail): the header's brand already says it all.
    if (kind === "plan" && !multi && !nm.text && !tier) return;
    var box = el("div", "lim-acc");
    var btn = el(multi ? "button" : "div", "lim-acc-btn" + (multi ? "" : " plain"));
    if (multi) {
      btn.type = "button";
      btn.setAttribute("aria-haspopup", "listbox");
      btn.setAttribute("aria-expanded", menuOpen ? "true" : "false");
      btn.title = s.tw(kind === "api" ? "lim.key_switch" : "lim.acc_switch");
    }
    var logo = window.JavisProviderLogos ? window.JavisProviderLogos.svg(s.provider) : "";
    if (logo) { var lg = el("span", "lim-acc-lg"); lg.innerHTML = logo; btn.appendChild(lg); }
    btn.appendChild(el("span", "lim-acc-n", nm.text || s.tw(nm.key, nm.vars)));
    if (tier) btn.appendChild(el("span", "lim-acc-t", "· " + tier));
    if (multi) { var cv = el("span", "lim-acc-cv"); cv.innerHTML = CARET; btn.appendChild(cv); }
    box.appendChild(btn);
    if (multi && menuOpen) box.appendChild(acctMenu(rows, kind, s));
    var head = pop.querySelector(".lim-head");
    if (head) head.insertAdjacentElement("afterend", box);
    else pop.insertBefore(box, pop.firstChild);
    var who = pop.querySelector(".lim-who");
    if (who) who.hidden = true;
  }
  function acctMenu(rows, kind, s) {
    var m = el("div", "lim-acc-menu"), now = Date.now() / 1000;
    m.setAttribute("role", "listbox");
    rows.forEach(function (r, i) {
      var b = el("button", "lim-acc-row" + (r.current ? " on" : ""));
      b.type = "button";
      b.setAttribute("role", "option");
      b.setAttribute("aria-selected", r.current ? "true" : "false");
      b.dataset.acc = r.id;
      b.disabled = !r.current && !canPick(r);
      var ck = el("span", "lim-acc-ck");
      if (r.current) ck.innerHTML = CHECK;
      b.appendChild(ck);
      var t = el("span", "lim-acc-tx"), nm = accName(r, i, kind), st = accState(r, now);
      t.appendChild(el("span", "lim-acc-rn", nm.text || s.tw(nm.key, nm.vars)));
      var sub = [accTier(r, kind)];
      if (st) sub.push(st === "lim.acc_rest" ? s.tw(st, { time: hm(r.resting_until) }) : s.tw(st));
      else if (r.current) sub.push(s.tw("lim.acc_now"));
      var line = el("span", "lim-acc-rs" + (st ? " warn" : ""), sub.filter(Boolean).join(" · "));
      if (line.textContent) t.appendChild(line);
      b.appendChild(t);
      m.appendChild(b);
    });
    if (useErr) m.appendChild(el("p", "lim-acc-err", useErr));
    var add = el("button", "lim-acc-add");
    add.type = "button";
    add.innerHTML = PLUS;
    add.appendChild(el("span", "", s.tw(kind === "api" ? "lim.key_add" : "lim.acc_add")));
    m.appendChild(add);
    return m;
  }

  // The drop-down's open state and the error of the last switch (shown in the drop-down).
  var menuOpen = false, useErr = "";
  function reset() { menuOpen = false; useErr = ""; }

  // One tap in the drop-down: that account runs the next turn (POST /plan-limits/use), then the panel reads again.
  function useAcc(id, s) {
    var fd = new FormData();
    fd.append("provider", s.provider);
    fd.append("account", id);
    useErr = "";
    return fetch("/plan-limits/use", { method: "POST", body: fd }).then(function (r) {
      return r.ok ? r.json() : null;
    }).catch(function () { return null; }).then(function (d) {
      if (!d || !d.ok) { useErr = s.tw("lim.acc_fail"); if (s.popOpen()) s.repaint(); return; }
      menuOpen = false;
      return s.reload();
    });
  }
  // Redraw after this tap has reached every listener: model-picker.js closes the sheet on a tap whose target is no
  // longer inside it, and a redraw now would take the tapped node out of the page.
  function repaintSoon(s) { setTimeout(function () { if (s.popOpen()) s.repaint(); }, 0); }
  // Taps inside the panel: the pill opens or closes the drop-down, a row switches, the last row opens the Models page
  // where accounts and keys are added. Runs before the popover's own outside-click rule.
  function click(e, s) {
    var t = e.target;
    if (!t.closest || !t.closest("#limitPop")) return false;
    if (t.closest(".lim-acc-add")) {
      reset();
      try { if (window.JavisModelBar && window.JavisModelBar.closeAll) window.JavisModelBar.closeAll(); } catch (x) {}
      s.close();
      if (window.JavisNav && window.JavisNav.go) window.JavisNav.go("models");
      return true;
    }
    var row = t.closest(".lim-acc-row");
    if (row) {
      if (!row.disabled && !row.classList.contains("on")) useAcc(row.dataset.acc || "", s);
      else { menuOpen = false; repaintSoon(s); }
      return true;
    }
    if (t.closest("button.lim-acc-btn")) { menuOpen = !menuOpen; useErr = ""; repaintSoon(s); return true; }
    if (menuOpen && !t.closest(".lim-acc-menu")) { menuOpen = false; repaintSoon(s); }
    return true;
  }

  api.paintApi = paintApi;
  api.mount = mountAcct;
  api.click = click;
  api.reset = reset;
  window.JavisPlanAccount = api;
})();
