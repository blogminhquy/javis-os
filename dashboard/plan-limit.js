/* plan-limit.js - the composer's plan usage ring (0.329.0), the owner's only.
 * It shows for brains that run on a plan the user already pays for: Claude Code on its signed-in session, ChatGPT
 * through Codex. The ring fills with the larger of the two meters (5-hour session, weekly) and turns amber, then
 * red. Clicking it opens the two meters with their reset times. Numbers: GET /plan-limits (server/plan_limits.py).
 * The Models page draws the same meters on each plan card from api.load/data/resetText (console-models.js, 2026-12-14).
 * 2026-12-18: the panel names the account in use, with a drop-down to switch, and API cards get a key panel; both
 * are drawn by plan-account.js (lazy). Data: GET /plan-limits/account (server/account_panel.py).
 * Pure parts (which brain, level, reset text, account rows) are tested with node.
 */
(function () {
  "use strict";
  // Provider id on the model picker -> the brain key in /plan-limits.
  // Grok Build and Antigravity report no meter: their ring stays grey and only turns red once the CLI
  // refused a turn for plan quota (server: plan_limits.ghi_het).
  var BRAIN = { "anthropic-cli": "claude", "openai-oauth": "codex", "grok-cli": "grok", "antigravity-cli": "agy" };
  var BRAND = { claude: "Claude", codex: "ChatGPT", grok: "Grok", agy: "Antigravity" };
  // Full dictionary keys per brain (the i18n test scans literal keys, so no concatenation).
  var NONE_KEY = { claude: "lim.none_claude", codex: "lim.none_codex", grok: "lim.none_grok", agy: "lim.none_agy" };
  // API cards (2026-12-18): no plan meter; the panel shows the key and its money. Name = whose billing page it links.
  var API = { "openrouter": "OpenRouter", "anthropic-api": "Anthropic", "openai": "OpenAI", "gemini": "Google",
    "groq": "Groq", "deepseek": "DeepSeek", "ollama": "Ollama" };
  var WARN = 50, BAD = 80;   // same thresholds as plan_limits.CANH_BAO / SAT (the server sends its own too)

  function brainOf(provider, plan) {
    var b = BRAIN[provider];
    if (!b) return "";
    return plan && plan[provider] === false ? "" : b;
  }
  function level(pct, warn, bad) {
    var p = Number(pct) || 0;
    return p >= (bad || BAD) ? "bad" : p >= (warn || WARN) ? "warn" : "ok";
  }
  // Seconds until reset -> { key, vars } for the "resets in ..." line. Past a day, the weekday and time instead.
  function resetParts(resetsAt, now) {
    var s = Math.max(0, Math.round(Number(resetsAt) - now));
    if (!resetsAt || !s) return null;
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    if (h >= 24) return { key: "lim.reset_at", when: resetsAt };
    if (h >= 1) return { key: "lim.reset_hm", vars: { h: h, m: m } };
    return { key: "lim.reset_m", vars: { m: Math.max(1, m) } };
  }

  // 20/11/2026 (owner's report: red at 66% and 58% after a refusal on one model, still red after switching). A model id
  // reduced to what tells two picks apart, and whether two may be the same model; same rule as plan_limits.same_model.
  function modelKey(m) {
    var k = String(m || "").trim().toLowerCase().split("/").pop().replace(/\[[^\]]*\]$/, "").replace(/[-@]\d{8}$/, "");
    return k.indexOf("claude-") === 0 ? k.slice(7) : k;
  }
  function sameModel(a, b) {
    var ka = modelKey(a), kb = modelKey(b);
    if (!ka || !kb || ka === kb) return true;
    var s = ka.length < kb.length ? ka : kb, l = s === ka ? kb : ka;
    return s.indexOf("-") < 0 && l.indexOf(s + "-") === 0;
  }
  // Does a refusal paint THIS model red? Not when it was another model's refusal: that model hit a limit of its own
  // (Opus, Fable credits...), and the plan's own meters decide. A refusal proven to be one model's (`scoped`) needs a
  // known current model to match.
  function hetApplies(het, model) {
    if (!het) return false;
    if (het.scoped) return !!(het.model && model && sameModel(het.model, model));
    return sameModel(het.model || "", model || "");
  }

  // Header next to "Plan usage limits": the brand, then the plan when the server could name it ("Claude · Max").
  function whoText(brain, plan) {
    var b = BRAND[brain] || "";
    return plan ? b + " · " + plan : b;
  }

  function isApi(p) { return Object.prototype.hasOwnProperty.call(API, p || ""); }
  // OpenRouter's own spending limit on a key, as a meter {pct, used, limit}; null when the key has none.
  function keyMeter(b) {
    if (!b || !b.limit || b.limit_used == null) return null;
    return { pct: Math.max(0, Math.min(100, Math.round(b.limit_used / b.limit * 100))), used: b.limit_used, limit: b.limit };
  }

  var api = { brainOf: brainOf, isApi: isApi, keyMeter: keyMeter, API: API, level: level, resetParts: resetParts, whoText: whoText, NONE_KEY: NONE_KEY,
    sameModel: sameModel, hetApplies: hetApplies };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  var $ = function (id) { return document.getElementById(id); };
  var tw = function (k, v) { return window.t ? window.t(k, v) : k; };
  var LOC = function () { return (window.JavisI18n && window.JavisI18n.locale()) || "vi-VN"; };
  var data = null, provider = "", model = "", busy = null, lastFetch = 0, names = {};
  // The account part (2026-12-18): GET /plan-limits/account for the card in use.
  var acct = null, acctAt = 0, acctBusy = null;

  function cur() {
    var b = brainOf(provider, data && data.plan);
    var d = b && data ? data[b] : null;
    return { brain: b, d: d, het: !!(d && hetApplies(d.het, model)) };
  }
  function resetText(w) {
    var r = resetParts(w && w.resets_at, Date.now() / 1000);
    if (!r) return w && w.moi ? tw("lim.fresh") : "";
    if (r.key === "lim.reset_at") {
      var d = new Date(r.when * 1000);
      return tw("lim.reset_at", { when: d.toLocaleDateString(LOC(), { weekday: "short" }) + " " +
        d.toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" }) });
    }
    return tw(r.key, r.vars);
  }

  function acctNow() { return acct && acct.provider === provider ? acct : null; }
  // An API card with a key: the ring shows and opens the key panel.
  function apiOn() {
    var a = acctNow();
    return !brainOf(provider, data && data.plan) && isApi(provider) && !!(a && a.kind === "api" && a.accounts && a.accounts.length);
  }
  function paintApiRing(btn) {
    var b = (acctNow() || {}).balance || {}, km = keyMeter(b), n = data && data.nguong;
    var lv = b.empty || (b.remaining != null && b.remaining <= 0 && !b.free_tier) ? "bad"
      : km ? level(km.pct, n && n.canh_bao, n && n.sat) : "none";
    btn.dataset.muc = lv;
    var fg = btn.querySelector(".lim-fg");
    if (fg) fg.setAttribute("stroke-dasharray", (km ? Math.max(3, km.pct) : lv === "bad" ? 100 : 0) + " 100");
    btn.title = tw("lim.title_api");
    btn.setAttribute("aria-label", btn.title);
  }

  function paintRing() {
    var btn = $("limitBtn");
    if (!btn) return;
    var c = cur(), on = !!c.brain || apiOn();
    btn.hidden = !on;
    // Phone (2026-11-11): the ring is the left end of the one pill it forms with the model and Effort chips; the row
    // needs to know whether it is there to round the right corners.
    if (btn.parentElement) btn.parentElement.classList.toggle("has-ring", on);
    if (!on) { closePop(); return; }
    if (!c.brain) { paintApiRing(btn); if (popOpen()) paintPop(); return; }
    var n = data && data.nguong, d = c.d;
    // Another model's refusal: the ring shows the meters alone (older servers send no meter_* and keep their own).
    var own = d && d.het && !c.het && d.meter_muc;
    var pct = d ? (own ? d.meter_max : d.max) : 0;
    var lv = d ? ((own ? d.meter_muc : d.muc) || level(pct, n && n.canh_bao, n && n.sat)) : "none";
    btn.dataset.muc = lv;
    var fg = btn.querySelector(".lim-fg");
    if (fg) fg.setAttribute("stroke-dasharray", Math.max(d ? 3 : 0, Math.min(100, pct)) + " 100");
    var lines = [tw("lim.title")];
    if (c.het) lines.push(tw("lim.het_short"));
    if (d && d.five_hour) lines.push(tw("lim.session") + ": " + d.five_hour.pct + "%");
    if (d && d.seven_day) lines.push(tw("lim.week") + ": " + d.seven_day.pct + "%");
    if (!d) lines.push(tw(c.brain === "grok" || c.brain === "agy" ? "lim.no_meter" : "lim.none_short"));
    btn.title = lines.join("\n");
    btn.setAttribute("aria-label", lines.join(", "));
    if (popOpen()) paintPop();
  }

  function row(w, n) {
    if (!w) return "";
    var lv = level(w.pct, n && n.canh_bao, n && n.sat);
    var rs = resetText(w);
    return '<div class="lim-row"><div class="lim-row-h"><span class="lim-name"></span>' +
      '<span class="lim-pct lim-' + lv + '"></span></div>' +
      '<div class="lim-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + w.pct + '">' +
      '<i class="lim-' + lv + '" style="width:' + Math.min(100, w.pct) + '%"></i></div>' +
      (rs ? '<div class="lim-reset"></div>' : "") + "</div>";
  }
  // plan-account.js (lazy group "planacct") draws the pill and the API panel; until it loads the meters draw alone.
  function ctx() {
    return { provider: provider, acct: acctNow(), nguong: data && data.nguong, API: API, tw: tw,
      level: level, keyMeter: keyMeter, popOpen: popOpen, repaint: paintPop, close: closePop,
      // After a switch: the account list again, and a plan card's meters and plan name for the new account.
      reload: function () { return fetchAcct(true).then(function () { return BRAIN[provider] ? refresh(true, true) : null; }); } };
  }
  function loadAccountPart() {
    if (!window.JavisNapCham) return;
    window.JavisNapCham.cho("planacct").then(function () { if (window.JavisPlanAccount && popOpen()) paintPop(); });
  }
  function paintPop() {
    var pop = $("limitPop");
    if (!pop) return;
    var PA = window.JavisPlanAccount;
    if (!PA) loadAccountPart();
    if (cur().brain) paintPlan(pop);
    else if (PA) PA.paintApi(pop, ctx());
    else pop.innerHTML = "";
    if (PA) PA.mount(pop, ctx());
  }
  function paintPlan(pop) {
    var c = cur(), d = c.d, n = data && data.nguong;
    var meter = d && (d.five_hour || d.seven_day);
    pop.innerHTML = '<div class="lim-head"><span class="lim-h"></span><span class="lim-who"></span></div>' +
      (c.het ? '<div class="lim-het"><p class="lim-het-h"></p><p class="lim-het-r"></p></div>' : "") +
      (d && d.het && !c.het ? '<p class="lim-het-o"></p>' : "") +
      (meter ? row(d.five_hour, n) + row(d.seven_day, n) + '<p class="lim-at"></p>' : "") +
      (!meter ? '<p class="lim-none"></p>' : "");
    pop.querySelector(".lim-h").textContent = tw("lim.title");
    pop.querySelector(".lim-who").textContent = whoText(c.brain, names[c.brain] || "");
    if (d && d.het) {
      var hAt = new Date(d.het.at * 1000).toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" });
      if (c.het) {
        pop.querySelector(".lim-het-h").textContent = tw("lim.het", { time: hAt });
        pop.querySelector(".lim-het-r").textContent = d.het.reset ? resetText({ resets_at: d.het.reset })
          : tw("lim.het_no_reset", { brand: BRAND[c.brain] });
      } else {
        pop.querySelector(".lim-het-o").textContent = tw("lim.het_other", { model: d.het.model, time: hAt });
      }
    }
    if (!meter) {
      // Claude or ChatGPT before the first turn, or Grok and Antigravity, which never send a meter.
      pop.querySelector(".lim-none").textContent = tw(NONE_KEY[c.brain]);
      return;
    }
    var rows = pop.querySelectorAll(".lim-row"), ws = [], labels = [];
    if (d.five_hour) { ws.push(d.five_hour); labels.push(tw("lim.session")); }
    if (d.seven_day) { ws.push(d.seven_day); labels.push(tw("lim.week")); }
    // In the phone sheet a meter is one line (name, reset time, percent), so the percent stands alone there; the
    // full "used" wording stays as its tooltip and for screen readers.
    var inSheet = !!(pop.closest && pop.closest(".cp-sheet.is-open"));
    rows.forEach(function (r, i) {
      r.querySelector(".lim-name").textContent = labels[i];
      var pctEl = r.querySelector(".lim-pct"), used = tw("lim.used", { n: ws[i].pct });
      pctEl.textContent = inSheet ? ws[i].pct + "%" : used;
      if (inSheet) { pctEl.title = used; pctEl.setAttribute("aria-label", used); }
      var rs = r.querySelector(".lim-reset");
      if (rs) rs.textContent = resetText(ws[i]);
    });
    var at = new Date((d.at || 0) * 1000);
    pop.querySelector(".lim-at").textContent = tw("lim.at", { time: at.toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" }) +
      (Date.now() - at.getTime() > 86400000 ? " " + at.toLocaleDateString(LOC()) : "") });
  }

  function fetchAcct(force) {
    var p = provider;
    if (!p || !(BRAIN[p] || isApi(p))) return Promise.resolve(null);
    // Forced (after a switch): never reuse an older read in flight.
    if (acctBusy) return force ? acctBusy.then(function () { return fetchAcct(true); }) : acctBusy;
    if (!force && acct && acct.provider === p && Date.now() - acctAt < 15000) return Promise.resolve(acct);
    acctBusy = fetch("/plan-limits/account?provider=" + encodeURIComponent(p)).then(function (r) {
      return r.ok ? r.json() : null;
    }).then(function (d) {
      if (d && d.ok) { acct = d; acctAt = Date.now(); }
      return acct;
    }).catch(function () { return acct; }).then(function (d) {
      acctBusy = null;
      if (provider !== p) return fetchAcct(true);   // the composer moved on while this one ran
      paintRing();
      return d;
    });
    return acctBusy;
  }
  // A tap inside the open panel (the account drop-down): plan-account.js handles it when it has drawn the pill.
  function onAcctClick(e) { var PA = window.JavisPlanAccount; return !!(PA && PA.click(e, ctx())); }
  function resetAcct() { var PA = window.JavisPlanAccount; if (PA) PA.reset(); }

  function popOpen() { var p = $("limitPop"); return !!(p && !p.hidden); }
  function closePop() {
    var p = $("limitPop"), b = $("limitBtn");
    resetAcct();
    if (p) p.hidden = true;
    if (b) b.setAttribute("aria-expanded", "false");
  }
  function openPop() {
    var p = $("limitPop"), b = $("limitBtn");
    if (!p || !b) return;
    try { if (window.JavisModelBar && window.JavisModelBar.closeAll) window.JavisModelBar.closeAll(); } catch (e) {}
    p.hidden = false;
    b.setAttribute("aria-expanded", "true");
    paintPop();
    fetchAcct(true);
    var card = p.offsetParent;
    var maxLeft = card ? Math.max(8, card.clientWidth - p.offsetWidth - 8) : 8;
    p.style.left = Math.min(b.offsetLeft, maxLeft) + "px";
    refresh(true, true);
  }

  // Phone sheet (model-picker.js): the two meters as one panel of the sheet. No placing, and nothing else is closed.
  function showInSheet() {
    var p = $("limitPop"), b = $("limitBtn");
    if (!p || !(cur().brain || apiOn())) return false;
    p.hidden = false;
    p.style.left = "";
    if (b) b.setAttribute("aria-expanded", "true");
    paintPop();
    refresh(true, true);
    fetchAcct(true);
    return true;
  }
  // True while model-picker.js owns the three chips (a phone, or its sheet still open): it opens and closes this panel.
  function sheetOwns() {
    try { return !!(window.JavisModelBar && window.JavisModelBar.sheetOwns && window.JavisModelBar.sheetOwns()); } catch (e) { return false; }
  }

  // withNames: the popover opening also asks the server to name each plan (it may run `claude auth status`).
  // No ring and no read for an account that is not the owner.
  function member() { return !!(window.JavisAccount && window.JavisAccount.member()); }
  function refresh(force, withNames) {
    if (busy || member()) return busy || Promise.resolve(null);
    if (!force && Date.now() - lastFetch < 15000) return Promise.resolve(data);
    busy = fetch("/plan-limits" + (withNames ? "?goi=1" : "")).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (d) data = d;
      if (d && d.ten_goi) Object.keys(d.ten_goi).forEach(function (k) { if (d.ten_goi[k]) names[k] = d.ten_goi[k]; });
      lastFetch = Date.now();
      paintRing();
      return data;
    }).catch(function () { return data; }).then(function (d) { busy = null; return d; });
    return busy;
  }
  // model-picker.js calls this whenever the composer repaints, with the model it shows. A new provider or model reads
  // the meters again: picking a model lifts the old refusal on the server, and the ring must not keep the old red.
  function setProvider(p, m) {
    if (member()) return;
    var changed = (p || "") !== provider || (m || "") !== model;
    provider = p || "";
    model = m || "";
    if (changed) resetAcct();
    paintRing();
    if (BRAIN[provider] && (!data || changed)) refresh(true);
    if (BRAIN[provider] || isApi(provider)) fetchAcct(changed);
  }

  document.addEventListener("click", function (e) {
    if (popOpen() && onAcctClick(e)) return;
    if (sheetOwns()) return;
    if (e.target.closest && e.target.closest("#limitBtn")) { popOpen() ? closePop() : openPop(); return; }
    if (popOpen() && !(e.target.closest && e.target.closest("#limitPop"))) closePop();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && popOpen() && !sheetOwns()) { closePop(); var b = $("limitBtn"); if (b) b.focus(); }
  });

  window.addEventListener("javis:i18n", paintRing);

  api.setProvider = setProvider;
  api.refresh = function () { return refresh(true); };
  api.close = closePop;
  api.showInSheet = showInSheet;
  // The sheet's title (model-picker.js): plan usage for a plan brain, the key and its spending for an API card.
  api.titleKey = function () { return cur().brain ? "lim.title" : "lim.title_api"; };
  // Models page (2026-12-14, console-models.js draws the plan cards' meters): the same numbers and reset wording.
  api.load = function () { return refresh(false); };
  api.data = function () { return data; };
  api.resetText = resetText;
  api.BRAND = BRAND;
  window.JavisPlanLimit = api;
})();
