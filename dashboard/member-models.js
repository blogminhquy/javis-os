/* member-models.js - the Models page of an account that is not the owner (2026-12-27, design approved on 21/12/2026,
   screens C, D, G and H).

   What it shows and saves is this person's own (server/member_models.py, GET and POST /me/models): the order their turns
   try the cards in, the model and effort of each card, the card and the account their background work runs on, and the
   order of the accounts inside a card. It looks like the owner's page (console-models.js) and shares its popup, rows and
   sheets (models-panel.js), without what belongs to the machine: versions and updates, Disconnect, API keys, the local
   models. A card whose model the owner keeps shows it with a lock.

   The page exists while a plugin runs AI accounts for staff (`on` in the answer). That plugin draws who shares what on
   the rows, the ⋯ of the person's own accounts and the form that adds one (ai-share-slot.js, `staff`).

   Lazy group "membermodels"; console.js MEMBER_VIEWS draws it for "models". The pure helpers are tested in node
   (tests/js/test_member_models.js). No em dash here. */
(function (root) {
  "use strict";

  const RING = { "anthropic-cli": "claude", "openai-oauth": "codex" };     // the plans that report a quota
  const PLAN = { "openai-oauth": "models.tag_chatgpt", "grok-cli": "models.tag_xai", "antigravity-cli": "models.tag_google",
                 "anthropic-cli": "models.tag_claude" };

  // What a card says about itself: {cls, key, vars}. `now` in seconds.
  function cardLine(c, now) {
    const rows = c.accounts || [], n = rows.length, ok = rows.filter((r) => r.state === "ready").length;
    if (c.until > now) return { cls: "rest", key: "models.cs_rest", at: c.until };
    if (!c.ready || (n && !ok)) return { cls: "off", key: "mmod.none_ready" };
    if (!n) return { cls: "on", key: "models.acct_ready" };
    if (ok < n) return { cls: "on", key: PLAN[c.id] ? "models.cs_part_acct" : "models.cs_part_key", vars: { ok: ok, n: n } };
    if (!PLAN[c.id]) return { cls: "on", key: "models.acct_ready", and: "mmod.key_shared" };
    return { cls: "on", key: "models.acct_ready", and: n === 1 ? "models.cs_acct1" : "models.cs_acct", vars: { n: n } };
  }
  // The state of one account row: {cls, key}. Someone else's account that does not run says no reason.
  function rowLine(r) {
    if (r.state === "ready") return { cls: "ready", key: "models.acct_ready" };
    if (r.state === "rest") return { cls: "rest", key: "models.acct_rest", at: r.until };
    return { cls: "off", key: { lock: "mmod.locked", out: r.token_until ? "models.cs_tok_out" : "models.pacct_out",
                                off: "models.acct_off" }[r.state] || "mmod.down" };
  }
  // Every account of the card is lent to this person.
  function allShared(c) { return (c.accounts || []).length > 0 && c.accounts.every((r) => !r.mine); }
  // The switch "use this card for background work": {on, lock, key}. It is what the person picked, also while that card
  // cannot run and another one does the work. Automatic, and already on this card: on, locked.
  function bgSwitch(bg, id) {
    if (bg.picked === id) return { on: true, lock: false, key: bg.card === id ? "mmod.bg_off" : "mmod.bg_away" };
    return !bg.picked && bg.card === id ? { on: true, lock: true, key: "mmod.bg_auto" } : { on: false, lock: false, key: "" };
  }

  const api = { cardLine, rowLine, allShared, bgSwitch };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  const K = root.JavisConsoleKit, MP = root.JavisModelsPanel, MO = root.JavisModelsOrder;
  const esc = K.esc;
  let page = null, view = null, staff = null, gen = 0;

  const getJson = (url) => fetch(url, { credentials: "same-origin" }).then((r) => r.json()).catch(() => null);
  const clock = (ts) => {
    const d = new Date(ts * 1000), o = { hour: "2-digit", minute: "2-digit" };
    return d.toDateString() === new Date().toDateString() ? d.toLocaleTimeString(K.LOC(), o)
      : d.toLocaleString(K.LOC(), Object.assign({ day: "2-digit", month: "2-digit" }, o));
  };
  const say = (l) => t(l.key, Object.assign({}, l.vars, l.at ? { gio: clock(l.at) } : null)) + (l.and ? " · " + t(l.and, l.vars) : "");
  // How long an own Claude sign-in lasts, with its first letter raised: it stands alone.
  const tokenLine = (r) => {
    const s = t("models.tok_until", { ngay: new Date(r.token_until * 1000).toLocaleDateString(K.LOC(), { dateStyle: "medium" }), n: Math.max(0, r.token_days || 0) });
    return s.charAt(0).toUpperCase() + s.slice(1);
  };
  const effName = (v) => t((root.JavisEffortSlider && root.JavisEffortSlider.LABEL_KEY[v]) || "eff.off");
  const defName = (c) => c.default ? t("models.mp_default_is", { m: c.default })
    : t(c.kind === "cli" ? "models.mp_default_cli" : "models.mp_default");
  const cardOf = (pid) => (view.cards || []).find((c) => c.id === pid) || { id: pid, label: pid, accounts: [] };
  const logo = (pid, cls, dot) => {
    const L = root.JavisProviderLogos, svg = L ? L.svg(pid) : "";
    return `<span class="prov-logo${cls}${svg ? "" : " ic-tile"}">${svg || ic("key-round")}${dot == null ? ""
      : `<span class="prov-dot${dot === "off" ? "" : " " + dot}"></span>`}</span>`;
  };
  // What the plugin says about the accounts of one card (an Admin also gets the ones they pick the users of).
  const held = (pid) => {
    const d = (staff && staff.data) || {};
    return (d.usable || []).concat(d.accounts || []).filter((x) => x.provider === pid);
  };
  const heldRow = (c, r) => held(c.id).find((x) => x.key === c.id + "|" + r.id) || {};
  // The name its holder gave an account comes from the plugin; the core sends the label of an own sign-in only.
  const nameOf = (c, r, i) => {
    const u = heldRow(c, r);
    return r.mine ? u.own_name || r.label || t("models.pacct_n", { n: i + 1 }) : u.name || t("mmod.shared_acct");
  };

  // ---- markup ----
  const movable = () => view.cards.filter((c) => c.move);
  function badges(c, i) {
    const bg = view.background;
    return `<div class="ord-badges-m">${i === 0 ? `<span class="prov-badge">${ic("star")}MAIN</span>`
      : `<span class="ord-pos">${esc(t("models.ord_backup", { n: i }))}</span>`}${i > 0 && view.chat === c.id
      ? `<span class="prov-badge ord-live">${ic("zap")}${esc(t("models.ord_live"))}</span>` : ""}${bg.may && bg.card === c.id
      ? `<span class="prov-badge ord-bgb">${ic("workflow")}${esc(t("models.badge_bg"))}</span>` : ""}${allShared(c)
      ? `<span class="prov-badge mmod-sh">${ic("users")}${esc(t("mmod.shared"))}</span>` : ""}</div>`;
  }
  function cardHtml(c, i) {
    const st = cardLine(c, Date.now() / 1000), m = movable(), at = m.indexOf(c);
    return `<div class="prov-card ord-card${i === 0 ? " main" : ""}${i > 0 && view.chat === c.id ? " ord-inuse" : ""}"${c.move ? ' data-dnd="prov"' : ""} data-p="${esc(c.id)}">
        <div class="ord-head">${logo(c.id, "", st.cls)}
          <div class="ord-tx"><button type="button" class="ord-open" aria-haspopup="dialog"><span>${esc(MP.cardName(c))}</span>${ic("chevron-right")}</button>
            <div class="ord-st ${st.cls}">${esc(say(st))}</div></div>
          ${c.move ? MP.arrows("prov", c.id, MP.cardName(c), at, m.length) : ""}</div>
        ${badges(c, i)}</div>`;
  }
  const sec = (id, title, html, info) => `<section class="ord-sec" data-sec="${id}">
      <div class="ord-sec-h"><h4>${esc(title)}</h4>${info ? K.infoBtn() : ""}</div>${info ? K.infoBody(info) : ""}${html}</section>`;
  const act = (attr, icon, text) => `<button type="button" class="ord-act" ${attr}>${ic(icon)}<span>${esc(text)}</span></button>`;
  function rowsHtml(c) {
    const rows = c.accounts;
    return rows.map((r, i) => {
      const l = rowLine(r), end = r.mine && r.state === "ready" && r.token_until && r.token_days <= 14
        ? " · " + t("models.cs_tok_left", { n: Math.max(0, r.token_days) }) : "";
      return MP.acctRow({ dnd: "pacct:" + c.id, id: r.id, name: nameOf(c, r, i), icon: PLAN[c.id] ? (r.mine ? "user" : "users") : "key-round",
        ring: r.mine && RING[c.id] ? c.id : "", cls: l.cls, st: say(l) + end, off: l.cls === "off", chat: r.chat, bg: r.bg,
        menu: r.mine || rows.length > 1 || heldRow(c, r).may_share ? 'data-acct-menu="1"' : "", i, n: rows.length });
    }).join("");
  }
  function modelHtml(c) {
    const lock = !c.granted;
    return `<div class="ord-chips" data-p="${esc(c.id)}">
        <button type="button" class="mb-chip ord-mchip" data-ordpop="model" aria-expanded="false"${lock ? " disabled" : ""}>${ic(lock ? "lock" : "cpu")}<span class="ord-mtxt">${esc(c.model || defName(c))}</span>${lock ? "" : ic("chevron-up", { cls: "ord-up" })}</button>
        ${c.id === "muse" ? "" : `<button type="button" class="cp-eff ord-echip" data-ordpop="eff" aria-expanded="false"${lock ? " disabled" : ""}><span class="ord-etxt">${esc(effName(c.reasoning))}</span>${lock ? "" : '<span class="mb-caret">▾</span>'}</button>`}
      </div>${lock ? `<p class="mmod-note">${esc(t("mmod.model_locked"))}</p>` : ""}`;
  }
  function panelHtml(c) {
    const st = cardLine(c, Date.now() / 1000), s = bgSwitch(view.background, c.id), kind = t(PLAN[c.id] || "models.tag_api");
    const bg = view.background.may ? sec("bg", t("models.sec_bg"), `<label class="ord-swrow"><span>${esc(t("models.bg_sw"))}${s.key
      ? `<small>${esc(t(s.key))}</small>` : ""}</span><span class="toggle"><input type="checkbox" role="switch" data-bgsw="${esc(c.id)}"${s.on
      ? " checked" : ""}${s.lock ? " disabled" : ""}><span></span></span></label>`) : "";
    const acc = c.accounts.length ? sec("acc", t(PLAN[c.id] ? "models.pacct_h" : "models.sec_keys"), `<ol class="ord-accts" data-p="${esc(c.id)}">${rowsHtml(c)}</ol>
        <div class="ord-alert" data-share-warn hidden></div>
        <div class="ord-acts">${c.signin ? act(`data-addacc="${esc(c.id)}" hidden`, "user-plus", t("models.pacct_add")) : ""}${act('data-check="1"', "refresh-cw", t("models.check_short"))}</div>
        <div data-share-form></div>`, esc(t(view.background.may ? "mmod.acc_note_bg" : "mmod.acc_note"))) : "";
    return `<div class="ord-panel" data-panel="${esc(c.id)}" hidden><div class="ord-panel-box" role="dialog" aria-modal="true" aria-label="${esc(MP.cardName(c))}" tabindex="-1">
        <div class="ord-ph">${logo(c.id, "", st.cls)}
          <div class="ord-ph-t"><b>${esc(MP.cardName(c))}</b><small>${esc(kind)} · <span>${esc(say({ key: st.key, vars: st.vars, at: st.at }))}</span></small></div>
          <button type="button" class="ord-sheet-x ord-panel-x" aria-label="${esc(t("common.close"))}">${K.X_ICON}</button></div>
        ${bg}${sec("model", t("models.sec_model"), modelHtml(c))}${acc}</div></div>`;
  }
  // "Connect another provider": the plans this person may sign in to and has no account on yet.
  function moreHtml(list, first) {
    if (!list.length) return "";
    const open = page._ordUi.set ? page._ordUi.showOff : first;
    return `<div class="cview-section"><button type="button" class="ord-more" id="mmodMore" aria-controls="mmodOff" aria-expanded="${open}">
        <span class="ord-stack">${list.slice(0, 3).map((p) => logo(p.id, " mini")).join("")}</span>
        <span class="ord-more-t"><b>${esc(t("models.connect_more"))}</b><span>${esc(list.map((p) => p.label).join(", "))}</span></span>
        ${ic("chevron-down", { cls: "ord-more-c" })}</button>
      <div class="prov-list ord-off" id="mmodOff"${open ? "" : " hidden"}>${list.map((p) => `<div class="prov-card mmod-add" data-staff-add="${esc(p.id)}">
        <div class="ord-ph-t"><b>${logo(p.id, " mini")}${esc(p.label)}</b></div>${act(`data-addacc="${esc(p.id)}"`, "user-plus", t("models.pacct_add"))}
        <div data-share-form></div></div>`).join("")}</div></div>`;
  }

  function draw() {
    if (!page || !page.isConnected || !view) return;
    page._ordUi = page._ordUi || {};
    if (!view.on) { page.innerHTML = `<div class="mmod-none"><p>${esc(t("mmod.off"))}</p></div>`; return; }
    const may = (staff && staff.may) || [], more = (view.more || []).filter((p) => may.indexOf(p.id) >= 0 || held(p.id).length), n = view.cards.length;
    MP.remember(page);
    page.innerHTML = `<div class="mtabs"><button type="button" class="mtab act">${ic("globe")} ${esc(t("models.tab_cloud"))}</button></div>
      <div class="ord-page">${n ? `<div class="cview-section">
        <h3>◆ ${esc(t("models.h_order"))} <span>${esc(t("models.h_order_sub"))}</span>${K.infoBtn()}</h3>${K.infoBody(esc(t("mmod.order_note")))}
        <div class="prov-list ord-list">${view.cards.map(cardHtml).join("")}</div></div>`
      : `<div class="mmod-none"><p>${esc(t(more.length ? "mmod.empty_add" : "mmod.empty"))}</p></div>`}
      ${moreHtml(more, !n)}</div>${view.cards.map(panelHtml).join("")}`;
    bindAll();
    if (staff) {
      // A plugin that throws on one card leaves the rest of the page, and the saves after it, working.
      const paint = (el, pid) => { try { staff.card(el, pid, load); } catch (e) { console.error("[models] plugin", pid, e); } };
      page.querySelectorAll(".ord-panel").forEach((p) => {
        const s = p.querySelector('[data-sec="acc"]');
        if (s) paint(s, p.dataset.panel);
      });
      page.querySelectorAll("[data-staff-add]").forEach((x) => paint(x, x.dataset.staffAdd));
    }
    MP.restore(page);
  }

  // ---- saving ----
  // One at a time, in the order they were made: each answer is the whole page after that save, and the last one is
  // drawn. A refusal is always said, whatever was saved after it. `body` may be a function: it is called when its turn
  // comes, on the page as the saves before it left it; null = nothing to send.
  let line = Promise.resolve(), saving = 0;
  function save(body) {
    saving++;
    gen++;                     // a read under way is older than this
    const el = page;
    return (line = line.then(async () => {
      let d = null, ask = null;
      try {
        ask = typeof body === "function" ? body() : body;
        const r = ask && await fetch("/me/models", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                                                     body: JSON.stringify(ask) });
        d = r ? await r.json() : null;
      } catch (e) {}
      saving--;
      const ok = !!(d && d.ok);
      if (ask && !ok) K.toast((d && d.error) || t("aislot.err"), true);
      if (ok && el === page) view = d;
      if (saving) return;
      gen++;                   // a read started while saving is older than this answer
      if (root.initModelBar) root.initModelBar();   // the chips of the chat box show what their chats run on
      if ((ok || !ask) && el === page) draw(); else await load();
    }).catch((e) => console.error("[models] save", e)));
  }

  // ---- behaviour ----
  function bindAll() {
    const S = MP.sheets(page);
    const ids = (key) => key === "prov" ? movable().map((c) => c.id) : ((cardOf(key.slice(6)) || {}).accounts || []).map((a) => a.id);
    // Rows are named by id, never by the place they had on the page: a save on its way may change that place first.
    const put = (key, order) => key === "prov" ? { order } : { accounts: { provider: key.slice(6), order } };
    const step = (key, id, d) => save(() => {
      const now = ids(key), i = now.indexOf(id);
      return i < 0 || i + d < 0 || i + d >= now.length ? null : put(key, MO.move(now, i, i + d));
    });
    const seen = {};
    ["prov"].concat(view.cards.map((c) => "pacct:" + c.id)).forEach((key) => { seen[key] = ids(key); });
    const drop = (key, from, to) => {
      const id = seen[key][from], after = MO.move(seen[key], from, to)[to - 1];
      return save(() => {
        const now = ids(key), rest = now.filter((x) => x !== id);
        if (rest.length === now.length) return null;
        rest.splice(rest.indexOf(after) + 1, 0, id);
        return put(key, rest);
      });
    };
    page.querySelectorAll("[data-mv]").forEach((b) => b.onclick = () => {
      const key = b.dataset.mv, d = Number(b.dataset.d), i = ids(key).indexOf(b.dataset.mvId);
      if (i < 0 || i + d < 0 || i + d >= ids(key).length) return;
      // Every arrow waits for the redraw: a second press would count from the old order.
      page.querySelectorAll("[data-mv]").forEach((x) => { x.disabled = true; });
      page._ordUi.refocus = `[data-mv="${key}"][data-mv-id="${b.dataset.mvId}"][data-d="${d}"]`;
      step(key, b.dataset.mvId, d);
    });
    MO.bindDrag(page, { onDrop: drop });
    page.querySelectorAll("[data-bgsw]").forEach((x) => x.onchange = () => save({ background: x.checked ? x.dataset.bgsw : "" }));
    page.querySelectorAll("[data-check]").forEach((b) => b.onclick = async () => {
      b.disabled = true;
      const pid = b.closest(".ord-panel").dataset.panel;
      await load();
      K.toast(MP.cardName(cardOf(pid)) + ": " + say(cardLine(cardOf(pid), Date.now() / 1000)));
    });
    const more = page.querySelector("#mmodMore"), off = page.querySelector("#mmodOff");
    if (more) more.onclick = () => {
      off.hidden = !off.hidden;
      Object.assign(page._ordUi, { showOff: !off.hidden, set: true });
      more.setAttribute("aria-expanded", String(!off.hidden));
      if (!off.hidden) more.scrollIntoView({ block: "start", behavior: "smooth" });
    };
    page.querySelectorAll(".ord-panel").forEach((p) => bindPanel(p, cardOf(p.dataset.panel), S, step));
  }
  function bindPanel(p, c, S, step) {
    p.querySelectorAll("li[data-id]").forEach((li, i) => {
      const r = c.accounts[i], b = li.querySelector("[data-acct-menu]"), n = c.accounts.length, ring = li.querySelector(".ord-ring");
      const name = nameOf(c, r, i);
      if (b) b.onclick = () => S.menuSheet(b, name, [[
        i > 0 && { ic: "arrow-up", label: t("models.move_up"), run: () => step("pacct:" + c.id, r.id, -1) },
        i < n - 1 && { ic: "arrow-down", label: t("models.move_down"), run: () => step("pacct:" + c.id, r.id, 1) }], li._shareMenu],
        r.token_until ? tokenLine(r) : MP.cardName(c));
      if (!ring) return;
      const m = r.meter && (r.meter.five_hour || r.meter.seven_day) ? r.meter : null;
      ring.innerHTML = MP.ringSvg(m);
      ring.title = m ? t("lim.used", { n: Math.round(m.max) }) : t("models.ring_none");
      ring.setAttribute("aria-label", t("models.ring_open", { ten: name }) + ", " + ring.title);
      ring.onclick = () => MP.openMeters(page, ring, MP.meterHtml(RING[c.id], m, view.nguong, c.model, name + (m && m.goi ? " · " + m.goi : "")),
                                         t("models.ring_open", { ten: name }));
    });
    p.querySelectorAll("[data-ordpop]").forEach((b) => b.onclick = () => b.dataset.ordpop === "eff" ? effort(b, c, S)
      : S.modelSheet(b, { title: c.label, now: c.follow ? "" : c.model, none: c.follow ? t("mmod.follow_is", { m: c.model || defName(c) }) : t("mmod.follow"),
        source: { peek: () => null, refresh: () => getJson("/me/models?provider=" + encodeURIComponent(c.id)).then((d) => (d && d.models) || []) },
        pick: (id) => save({ card: { provider: c.id, model: id } }) }));
  }
  function effort(b, c, S) {
    S.closePop();
    const E = root.JavisEffortSlider, sh = S.shell(null, "eff-pop", t("models.eff_title"), c.label), locked = E.isLocked(c.id, c.model);
    sh.pop.setAttribute("role", "dialog");
    sh.pop.setAttribute("aria-label", t("eff.head"));
    let picked = "";
    const slider = E.mount(sh.body, { value: c.reasoning, locked: locked, lockedValue: locked ? E.lockedLevel(c.model) : "",
      onChange: (v) => { picked = v; b.querySelector(".ord-etxt").textContent = effName(v); } });
    // Saved once, when the sheet closes: a redraw under a moving slider would take it away.
    S.opened(b, sh, slider, () => { if (picked && picked !== c.reasoning) save({ card: { provider: c.id, reasoning: picked } }); });
    if (slider.focus && !S.phone()) slider.focus();
  }

  async function load() {
    const mine = ++gen, el = page;
    const got = await Promise.all([getJson("/me/models"), root.JavisAiSlot ? root.JavisAiSlot.staff() : null]);
    if (mine !== gen || el !== page) return;
    staff = got[1];
    if (got[0] && got[0].ok) { view = got[0]; draw(); }
    else if (!view) page.innerHTML = `<div class="mmod-none"><p>${esc((got[0] && got[0].error) || t("aislot.err"))}</p></div>`;
  }

  api.render = (el) => {
    page = document.createElement("div");
    page.className = "mmod";
    page.innerHTML = `<div class="pg-loading">${esc(t("common.loading"))}</div>`;
    view = staff = null;
    el.innerHTML = "";
    el.appendChild(page);
    return load();
  };
  // The person picks the language on the rail: redrawn in place.
  root.addEventListener("javis:i18n", draw);
  root.JavisMemberModels = api;
})(typeof window !== "undefined" ? window : null);
