// The chat picker pins this window without rewriting the global provider order.
// Until the first send there is no session id. A manual pick wins over the
// frequent-model suggestion and the route preview of the default card.
(function () {
  "use strict";

  // Thang độ sâu suy nghĩ - phải KHỚP engine.REASONING_LEVELS bên server, nếu không người dùng
  // chọn xong server lọc về "off" mà giao diện vẫn khoe đang bật.
  const EFFORT = [["off", "models.r_off"], ["low", "models.r_low"], ["medium", "models.r_med"],
                  ["high", "models.r_high"], ["xhigh", "models.r_xhigh"], ["ultra", "models.r_ultra"]];
  // Effort chip labels (0.153.0, English as the owner asked): full keys so the i18n test can read them.
  const EFF_KEY = { off: "eff.off", low: "eff.low", medium: "eff.medium", high: "eff.high", xhigh: "eff.xhigh", ultra: "eff.ultra" };
  // FAST_NOTE_BEGIN
  // Fast mode per brain (researched 2026-10-15, see docs/superpowers/specs/2026-10-15-composer-plus-fast-mode-design.md).
  // Claude only on Opus 5.5, Opus 5 and Opus 4.8; an empty model means Claude Code's default (Opus), so it counts.
  function fastNote(provider, model) {
    const m = String(model || "").toLowerCase();
    // The Claude Code alias "opus" points at Opus 5.5 (first in the catalog and the fallback default).
    // Same rule as server/fast_mode.py: the version ends the id or is followed by a date (-YYYYMMDD).
    const opusOk = !m || m === "opus" || /opus-(?:5-5|4-8|5)(?=$|-\d{8}(?!\d)|[^-\d.])/.test(m);
    if (provider === "anthropic-cli") return opusOk ? { supported: true, note: "fast.claude" } : { supported: false, note: "fast.model_none" };
    if (provider === "anthropic-api") return opusOk ? { supported: true, note: "fast.api" } : { supported: false, note: "fast.model_none" };
    if (provider === "openai-oauth") return { supported: true, note: "fast.codex" };
    if (provider === "openai" || provider === "openrouter" || provider === "gemini") return { supported: true, note: "fast.api" };
    return { supported: false, note: "fast.none" };
  }
  // FAST_NOTE_END
  let state = { providers: [], main: { provider: "", model: "" }, reasoning: "high", fast: false, defaults: {} };
  let agentEff = null;   // { slug, level } while the chat in front is an assistant's (0.193.0)
  let sessionPin = null;   // {provider, model} phiên đang mở đã ghim; null = theo mặc định chung
  let pinBroken = false;   // phiên có ghim nhưng ghim HỎNG (provider mất key) - server đang chạy mặc định chung
  let pinLimited = 0;      // 0.285.0: the pinned plan is out of quota until this epoch; the chat runs on the main model
  let pinSid = null;       // phiên mà sessionPin đang nói về (chống vẽ nhầm khi đổi phiên nhanh)
  // Pin sources in priority order: window, agent_chat, agent, main (empty). Background tasks use agent.
  let pinSource = "";
  let pinRevision = 0;    // ignore reads started before a pick or a chat switch
  const pinWrites = new Map();
  let routePreview = null;
  let pendingBrain = "";
  let pendingPin = null;   // model chọn khi CHƯA có phiên (chat trống) - áp ngay khi mint id
  // Null effort inherits the assistant or card setting.
  let sessionEff = null;
  let pendingEff = null;   // effort chosen before the chat has an id, applied when it gets one
  // The preview and subsequent route frames describe where the chat actually runs.
  let route = null;
  let routeTimer = null;  // reads the route again when the resting card's quota is due back
  const lastRoute = {};   // session id -> {provider, fallback} of the last turn seen, for the one-line notices
  let expanded = null;     // provider đang mở rộng trong popover; "" = đã thu hết (bấm lại tên nhà)
  let filter = "";

  const short = (m) => (m || "").split("/").pop().replace(/^(claude-|gpt-)/, "").slice(0, 26) || window.t("models.mp_default");
  const provShort = (lbl) => (lbl || "").split(" ")[0];
  // Chip text: the model name alone. No model set means the provider's own default, so the provider name stands in
  // ("Claude") rather than a bare "Default".
  // 0.355.0: when the server knows which model "default" stands for, the chip names it.
  const chipLabel = (eff, p) => (eff.model ? prettyModel(eff.model)
    : (state.defaults || {})[eff.provider] ? prettyModel(state.defaults[eff.provider]) : (p ? provShort(p.label) : "Model"));
  const defText = (pid) => (state.defaults || {})[pid] ? window.t("models.mp_default_is", { m: state.defaults[pid] })
    : ["anthropic-cli", "openai-oauth", "grok-cli", "antigravity-cli"].indexOf(pid) >= 0
      ? window.t("models.mp_default_cli") : window.t("models.mp_default");
  // "claude-opus-4-8-20260101" -> "Opus 4.8", "gpt-5.1-codex" -> "GPT-5.1 codex", "openai/gpt-4o" -> "GPT-4o",
  // "gemini-2.5-pro" -> "Gemini 2.5 pro". Pure, so the node test can run it.
  function prettyModel(id) {
    let n = String(id || "").split("/").pop().replace(/[-@]\d{8}$/, "").replace(/^claude-/, "");
    const fam = /^(opus|sonnet|haiku|fable)((?:-\d{1,2})*)(.*)$/i.exec(n);
    if (fam) {
      const ver = fam[2] ? " " + fam[2].slice(1).split("-").join(".") : "";
      return (fam[1][0].toUpperCase() + fam[1].slice(1).toLowerCase() + ver + fam[3].replace(/-/g, " ")).trim();
    }
    if (/^gpt-/i.test(n)) return ("GPT-" + n.slice(4)).replace(/-(?=[a-z])/g, " ").replace(/^GPT /, "GPT-");
    n = n.replace(/-/g, " ").replace(/:/g, " ");
    return n ? n[0].toUpperCase() + n.slice(1) : n;
  }
  const $ = (id) => document.getElementById(id);
  // An account that is not the owner picks through routes of its own (/me/..., the same shapes, 2026-12-31). Its
  // `providers` are the cards the owner granted, plus the card its chats run on with `configured` false when that one
  // is the owner's choice: shown, not to be changed.
  const member = () => !!(window.JavisAccount && window.JavisAccount.member());
  const me = () => (member() ? "/me" : "");
  const provOf = (id) => state.providers.find((x) => x.id === id);
  const canPick = (id) => !member() || !!(provOf(id) || {}).configured;
  // No card to pick on at all: both chips carry a lock and a tap says whose choice it is.
  const locked = () => member() && state.providers.length > 0 && !state.providers.some((x) => x.configured);
  const curSid = () => { try { return (window.JavisSessions && window.JavisSessions.current()) || null; } catch (e) { return null; } };
  const curBrain = () => { try { return (window.JavisSessions && window.JavisSessions.brain()) || ""; } catch (e) { return ""; } };
  // Model ĐANG HIỆU LỰC cho khung chat trước mặt: ghim của phiên thắng mặc định chung.
  const effective = () => sessionPin || pendingPin || state.main;
  // What the composer SHOWS (05/11/2026): the fallback card really answering, else the chosen model. Chip, picker tick,
  // effort lock, Fast bolt, plan ring and `/model` follow it. The choice itself (`effective`) is kept for its quota's return.
  const shown = () => (route && route.fallback ? { provider: route.provider, model: route.model || "" } : effective());
  // The Effort the chip shows and the slider sets: an assistant's own level in its chat, the fallback card's own level
  // while one answers, else the chosen card's.
  const onFallback = () => !!(route && route.fallback && route.reasoning);
  // 25/11/2026: a fallback card always shows its own setting; otherwise this window's effort, then its default.
  const shownEffort = () => (onFallback() ? route.reasoning : sessionEff || pendingEff
    || (agentEff ? agentEff.level : (provOf(effective().provider) || {}).reasoning || state.reasoning));

  async function saveModel(patch) {
    if (member()) {   // a person's side of it: what one card runs, on their own Models page
      const r = await fetch("/me/models", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ card: patch.profile }) }).catch(() => ({}));
      if (!r.ok) saveFailed();
      return;
    }
    const fd = new FormData();
    fd.append("section", "model");
    fd.append("data", JSON.stringify(patch));
    try { await fetch("/settings", { method: "POST", body: fd }); } catch (e) {}
  }

  function saveFailed() { if (window.JavisAttach) window.JavisAttach.note(window.t("mpick.save_failed")); }

  async function pinEffort(sid, level, brain) {
    const fd = new FormData();
    fd.append("level", level || "");
    fd.append("brain", brain || curBrain());
    try { return (await fetch(`${me()}/sessions/${encodeURIComponent(sid)}/reasoning`, { method: "POST", body: fd })).ok; }
    catch (e) { return false; }
  }

  function pinToSession(sid, prov, model, automatic, preview) {
    const fd = new FormData();
    fd.append("brain", curBrain());   // phiên chưa có hàng trong DB thì server tự tạo
    if (automatic) fd.append("automatic", "1");
    // Keep consecutive clicks in order. A sessions refresh must read after the write.
    const save = async () => {
      try {
        if (preview) {
          const suggestion = await preview;
          if (!suggestion || !suggestion.preferred) return true;
          prov = suggestion.provider;
          model = suggestion.model;
          if (curSid() === sid && pinWrites.get(sid) === write) {
            sessionPin = {provider: prov, model};
            pinSid = sid;
            setRoute(suggestion);
            renderBar();
          }
        }
        fd.append("provider", prov);
        fd.append("model", model || "");
        const r = await fetch(`${me()}/sessions/${encodeURIComponent(sid)}/model`, { method: "POST", body: fd });
        return r.ok;
      } catch (e) { return false; }
    };
    const previous = pinWrites.get(sid);
    const write = previous ? previous.then(save) : save();
    pinWrites.set(sid, write);
    write.then(() => { if (pinWrites.get(sid) === write) pinWrites.delete(sid); });
    return write;
  }

  // 0.461.0: a Javis Core chat's pin is Javis Core's pin, also shown and set as the Model of its card on the Partners
  // page (the agent editor). The chip tells the page through one event.
  const CORE_EVENT = "javis:core-model";
  function coreChanged() {
    if (!(agentEff && agentEff.slug === "javis-core")) return;
    try { window.dispatchEvent(new CustomEvent(CORE_EVENT, { detail: { from: "chat" } })); } catch (e) {}
  }

  async function loadState() {
    try {
      const s = await (await fetch(member() ? "/me/chat/models" : "/settings")).json();
      const m = s.model || {};
      state.providers = m.providers || [];
      state.main = m.main || { provider: "anthropic-cli", model: "" };
      state.reasoning = m.reasoning || "high";
      state.fast = m.fast === true;
      state.defaults = (m.routing || {}).defaults || {};
    } catch (e) {}
  }

  async function loadSessionPin() {
    const sid = curSid();
    const revision = ++pinRevision;
    pinSid = sid;
    if (!sid) {
      if (pendingBrain !== curBrain()) { pendingPin = null; pendingEff = null; }
      pendingBrain = curBrain();
      sessionPin = null; pinBroken = false; pinLimited = 0; agentEff = null; pinSource = ""; sessionEff = null;
      await refreshRoute();
      return;
    }
    pendingPin = null; pendingEff = null;
    try {
      if (pinWrites.has(sid)) await pinWrites.get(sid);
      if (revision !== pinRevision || sid !== curSid()) return;
      const r = await fetch(`${me()}/sessions/${encodeURIComponent(sid)}/meta`);
      const d = r.ok ? await r.json() : null;
      if (pinSid !== sid || revision !== pinRevision || curSid() !== sid) return;   // user đã nhảy sang phiên khác trong lúc chờ
      setRoute((d && d.route) || null);
      // pin_ok=false: ghim còn trong DB nhưng không chạy được (provider mất key) -
      // server đang rơi về mặc định chung, nên hiển thị cũng phải theo mặc định chung.
      pinBroken = !!(d && d.pin_ok === false);
      pinLimited = (d && d.pin_limited_until) || 0;
      // 0.193.0: in an assistant's chat the effort chip shows and sets that assistant's own level (default medium).
      // 27/11/2026: `pinned` = the level comes from the assistant's chat pin (the last level picked in a chat with it).
      agentEff = d && d.agent_slug ? { slug: d.agent_slug, level: d.agent_reasoning || "medium",
                                       pinned: !!d.agent_reasoning_pinned } : null;
      pinSource = (d && d.pin_source) || "";
      sessionEff = (d && d.pinned_reasoning) || null;
      sessionPin = (d && d.pinned_provider && !pinBroken)
        ? { provider: d.pinned_provider, model: d.pinned_model || "" } : null;
    } catch (e) { if (pinSid === sid && revision === pinRevision) { sessionPin = null; pinBroken = false; pinLimited = 0; agentEff = null; pinSource = ""; sessionEff = null; setRoute(null); } }
  }

  // FALLBACK_BEGIN
  // Keep the route and, while a card rests, read it again a few seconds after its quota is due back, so the chip turns
  // green by itself (the server goes back to the chosen model on its own; nothing saved ever changed).
  function setRoute(r) {
    route = r && r.provider ? r : null;
    if (routeTimer) { clearTimeout(routeTimer); routeTimer = null; }
    const until = route && route.fallback ? Number(route.until || 0) : 0;
    const wait = until ? until * 1000 - Date.now() + 5000 : 0;
    if (wait > 0 && wait < 6 * 3600 * 1000) {
      routeTimer = setTimeout(async () => { routeTimer = null; await refreshRoute(); renderBar(); }, wait);
    }
  }
  // Read the route only (the pin is left alone): the open chat's from its meta, an empty chat's from /chat/route
  // (where its first turn would run, the main card being perhaps out of quota).
  async function refreshRoute() {
    const sid = curSid(), brain = curBrain(), revision = pinRevision;
    if (sid && pinWrites.has(sid)) return;
    if (!sid && pendingPin && !pendingPin.automatic) return;
    try {
      const url = me() + (sid ? `/sessions/${encodeURIComponent(sid)}/meta` : "/chat/route") + (!sid && brain ? "?brain=" + encodeURIComponent(brain) : "");
      const read = fetch(url).then(r => r.ok ? r.json() : null).catch(() => null);
      if (!sid) routePreview = {brain, read};
      const d = await read;
      if (routePreview && routePreview.read === read) routePreview = null;
      if (curSid() !== sid || brain !== curBrain() || revision !== pinRevision) return;
      if (!sid) {
        pendingPin = d && d.preferred ? { provider: d.provider, model: d.model || "", automatic: true } : null;
        pendingBrain = brain;
      }
      setRoute(sid ? (d && d.route) : d);
    } catch (e) {}
  }
  // "14:30" for a reset today, "06/11 14:30" for a later day.
  function hhmm(epoch) {
    const d = new Date(Number(epoch) * 1000);
    if (isNaN(d.getTime())) return "";
    const p2 = (n) => String(n).padStart(2, "0");
    const t = p2(d.getHours()) + ":" + p2(d.getMinutes());
    return d.toDateString() === new Date().toDateString() ? t : p2(d.getDate()) + "/" + p2(d.getMonth() + 1) + " " + t;
  }
  // Tooltip of the chip while a fallback card answers: what was chosen and why it is not running, then what runs.
  function fallbackTitle(r, selP, runP) {
    const why = r.reason === "quota"
      ? (r.until ? window.t("mpick.route_quota_until", { time: hhmm(r.until) }) : window.t("mpick.route_quota"))
      : r.reason === "signin" ? window.t("mpick.route_signin") : window.t("mpick.route_unavailable");
    const sel = (selP ? selP.label : r.selected_name || r.selected_provider) + " · "
      + (r.selected_model || defText(r.selected_provider));
    const run = (runP ? runP.label : r.name || r.provider) + " · " + (r.model || defText(r.provider));
    return window.t("mpick.route_chosen", { model: sel, why: why }) + "\n" + window.t("mpick.route_running", { model: run });
  }
  // The line a turn's "route" frame adds to the chat, or "": the first turn on a fallback card says so, the first one
  // back on the chosen card says that too. Lines are not repeated turn after turn; a rerouted turn already has its line.
  function routeLine(sid, d) {
    const prev = lastRoute[sid];
    lastRoute[sid] = { provider: d.provider, fallback: !!d.fallback };
    if (d.rerouted) return "";
    if (d.fallback) return prev && prev.fallback && prev.provider === d.provider ? "" : (d.content || "");
    return prev && prev.fallback ? window.t("mpick.route_back", { nha: d.name || d.provider }) : "";
  }
  // Tags in the picker: a card resting out of quota, a card that lost its sign-in, and the card a fallback turn
  // really runs on.
  function routeTags(pid) {
    let h = "";
    if (route && route.limited && route.limited[pid]) {
      h += ' <span class="mb-tag is-limited" title="' + escAttr(route.limited[pid] ? window.t("mpick.route_quota_until",
        { time: hhmm(route.limited[pid]) }) : "") + '">' + escAttr(window.t("mpick.tag_limited")) + "</span>";
    }
    // A card that lost its sign-in needs the owner, not a wait: its own tag, never "out of quota until".
    if (route && Array.isArray(route.signed_out) && route.signed_out.indexOf(pid) >= 0) {
      h += ' <span class="mb-tag is-limited" title="' + escAttr(window.t("mpick.tag_signed_out_tip")) + '">'
        + escAttr(window.t("mpick.tag_signed_out")) + "</span>";
    }
    if (route && route.fallback && route.provider === pid) {
      h += ' <span class="mb-tag is-running">' + escAttr(window.t("mpick.tag_running")) + "</span>";
    }
    return h;
  }
  const escAttr = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  // FALLBACK_END

  function renderBar() {
    window.JavisExecution?.check();
    const eff = effective();
    const p = provOf(eff.provider);
    const mt = $("mbModelTxt");
    // A fallback card answering shows ITS model on the chip, with an amber dot; the tooltip keeps the chosen one and why
    // it is not running.
    const fb = route && route.fallback ? route : null;
    const runP = fb ? provOf(fb.provider) : null;
    if (mt) {
      // The chip shows the model name only. The provider is in the tooltip, the pin state is an icon (below).
      mt.textContent = fb ? chipLabel({ provider: fb.provider, model: fb.model }, runP) : chipLabel(eff, p);
      mt.title = fb ? fallbackTitle(fb, provOf(fb.selected_provider), runP)
        : (p ? p.label + " · " + (eff.model || defText(eff.provider)) + "\n" : "") + (sessionPin
        ? window.t(agentEff && agentEff.slug === "javis-core" ? "mpick.core_pin_title"
          : agentEff && pinSource === "agent_chat" ? "mpick.agent_chat_pin_title"
            : agentEff && pinSource === "agent" ? "mpick.agent_model_title" : "mpick.pin_title")
        : pendingPin ? window.t(pendingPin.automatic ? "mpick.frequent" : "mpick.pin_title")
        : pinBroken
          ? window.t(member() ? "mpick.pin_off_title" : pinLimited ? "mpick.pin_limited_title" : "mpick.pin_broken_title")
          : window.t(locked() ? "mpick.owner_picks" : "mpick.follow_default"));
      // The chat's own pin: a small icon on the chip, amber when the pin is broken. Screen readers get it in words.
      const chip = $("mbOpen");
      if (chip) {
        chip.classList.toggle("is-pinned", !!sessionPin);
        chip.classList.toggle("is-pin-broken", pinBroken && !fb);
        chip.classList.toggle("is-fallback", !!fb);
        let pin = chip.querySelector(".mb-pin");
        if (!pin) {
          pin = document.createElement("span");
          pin.className = "mb-pin";
          pin.setAttribute("aria-hidden", "true");
          pin.innerHTML = typeof ic === "function" ? ic("pin") : "";
          chip.insertBefore(pin, chip.querySelector(".mb-caret"));
        }
        pin.hidden = !(sessionPin || pinBroken);
        lockMark(chip, locked());
        chip.setAttribute("aria-label", mt.textContent
          + (fb ? ", " + window.t("mpick.fallback_aria", { nha: fb.selected_name || fb.selected_provider }) : "")
          + (locked() ? ", " + window.t("mpick.owner_picks") : "")
          + (sessionPin ? ", " + window.t("mpick.pin") : pinBroken ? ", " + window.t("mpick.pin_broken") : ""));
      }
    }
    const eb = $("effTxt");
    if (eb) {
      // A locked Antigravity model runs at the level in its name, so the chip shows that level.
      const effM = shown();
      const own = window.JavisEffortSlider && window.JavisEffortSlider.isLocked(effM.provider, effM.model)
        ? window.JavisEffortSlider.lockedLevel(effM.model) : "";
      const lvl = shownEffort();
      eb.textContent = window.t(EFF_KEY[own || (EFFORT.find((e) => e[0] === lvl) || EFFORT[0])[0]]);
      const effB = $("effBtn"), mine = canPick(effM.provider);
      if (effB) {
        effB.title = !mine ? window.t("mpick.owner_picks") : agentEff ? window.t("mpick.eff_agent")
          : onFallback() ? window.t("mpick.eff_fallback", { nha: route.name || route.provider }) : "";
        lockMark(effB, !mine);
      }
    }
    renderFast();
  }

  // A chip whose choice is the owner's carries a lock where its caret was.
  function lockMark(chip, on) {
    const c = chip.querySelector && chip.querySelector(".mb-caret");
    if (c) c.innerHTML = on ? ic("lock") : "▾";
  }

  // The Fast mode bolt sits in the Effort popover (effort-slider.js); the Effort chip carries a small one while it is on.
  function fastTitle(on) {
    const eff = shown();
    const n = fastNote(eff.provider, eff.model);
    // 0.164.0: the last real state this brain reported (cooldown, provider refusal) as an extra line.
    const st = fastStates[eff.provider];
    const key = n.supported && on ? fastStateKey(st) : "";
    return "Fast mode\n" + window.t(n.note) + (key ? "\n" + window.t(key, { reason: (st && st.reason) || "" }) : "");
  }
  function renderFast() {
    const eff = shown();
    const on = fastNote(eff.provider, eff.model).supported && state.fast;
    const fi = $("effFast");
    if (fi) fi.hidden = !on;
    if (effSlider && effSlider.refreshFast) effSlider.refreshFast();
    try { if (window.JavisPlanLimit) window.JavisPlanLimit.setProvider(eff.provider, eff.model); } catch (e) {}
  }
  // FAST_STATE_BEGIN
  // Tooltip line for the last Fast mode state a brain reported (server: fast_mode.states()).
  function fastStateKey(st) {
    const s = st && st.state;
    if (s === "cooldown") return "fast.state_cooldown";
    if (s === "fallback") return "fast.state_fallback";
    // Claude Code reports off with a reason (e.g. out_of_credits when usage credits are not enabled).
    if (s === "off" && st.reason) return st.reason === "out_of_credits" ? "fast.state_credits" : "fast.state_off";
    return "";
  }
  // FAST_STATE_END
  let fastStates = {};
  // Read on hover/focus: cheap, and always fresh after the last turn.
  async function refreshFastState() {
    try {
      const r = await fetch("/model/fast-state");
      const d = r.ok ? await r.json() : null;
      fastStates = (d && d.states) || {};
    } catch (e) {}
    renderFast();
  }

  // Màn cảm ứng (điện thoại, máy tính bảng): focus một ô nhập là bật bàn phím ảo.
  const camUng = () => { try { return window.matchMedia("(pointer: coarse)").matches; } catch (e) { return false; } };
  let luotVe = 0;   // chỉ lượt vẽ MỚI NHẤT được ghi vào popup (lượt chờ mạng về muộn thì bỏ)

  async function renderPop() {
    const pop = $("mbPop");
    if (!pop) return;
    if (locked()) {
      pop.innerHTML = '<p class="mb-note">' + ic("lock") + "<span>" + escAttr(window.t("mpick.owner_picks")) + "</span></p>";
      return;
    }
    if (expanded == null) expanded = shown().provider || state.main.provider || "anthropic-cli";
    const luot = ++luotVe;
    // Nhà nào chưa có danh sách thì vẽ khung + dòng "đang tải" NGAY, rồi vẽ lại khi mạng về
    // (o.cho). Trước đây popup mở ra trống trơn trong lúc chờ (Codex mất vài giây).
    const o = {
      // The body is model-list.js, shared with the assistant's model on the Studio side.
      providers: state.providers,
      expanded, filter,
      selected: shown(),   // the tick sits on the model really answering
      searchId: "mbSearch",
      short,
      mark: (p) => (p.is_main ? " " + ic("check", { cls: "ic-ok" }) : "") + routeTags(p.id),
      noWait: true,
      connectedOnly: true,   // 0.350.0: providers not connected are not listed in the chat picker
    };
    let html = await window.JavisModelList.render(o);
    if (luot !== luotVe || pop.hidden) return;
    // An assistant's chat with its own model: one row to go back to following the main chat's model (0.285.0).
    // 27/11/2026: in a partner's chat it also shows when only the thinking level is pinned, and it brings back both.
    if (agentEff && (pinBroken || (agentEff.slug === "javis-core" ? sessionPin
      : (sessionPin && (pinSource === "window" || pinSource === "agent_chat")) || sessionEff || agentEff.pinned))) {
      html = '<button type="button" class="mb-follow">' + (typeof ic === "function" ? ic("rotate-cw") : "") + " " +
        window.t(agentEff.slug === "javis-core" ? "mpick.follow_main" : "mpick.follow_agent") + "</button>" + html;
    }
    // The model a person's chats run on may be the owner's choice and not in their list: one row goes back to it.
    if (member() && !state.main.mine && (sessionPin || pendingPin || pinBroken)) {
      html = '<button type="button" class="mb-follow">' + ic("rotate-cw") + " " + window.t("mpick.follow_default") + "</button>" + html;
    }
    // Ô tìm đang được gõ thì giữ con trỏ ở đó sau khi vẽ lại. Mới MỞ bảng thì chỉ tự focus trên máy có bàn phím
    // thật: trên điện thoại focus là bật bàn phím ảo che nửa bảng.
    const dangGo = document.activeElement && document.activeElement.id === "mbSearch";
    pop.innerHTML = html;
    const se = $("mbSearch");
    if (se) {
      se.oninput = () => { filter = se.value; renderPop(); };
      if (dangGo || !camUng()) { se.focus(); se.selectionStart = se.selectionEnd = se.value.length; }
    }
    if (o.cho.length) {
      await Promise.all(o.cho);
      if (luot === luotVe && !pop.hidden) renderPop();
    }
  }

  // Đang gõ trong ô chat mà bấm chip model: hạ bàn phím xuống trước, kẻo bàn phím che bảng.
  function dropKeyboard() {
    if (!camUng()) return;
    const a = document.activeElement;
    if (a && a !== document.body && typeof a.blur === "function") a.blur();
  }
  function open() {
    const pop = $("mbPop");
    if (!pop) return;
    if (sheetMode()) { sheetOpen("model"); return; }
    effClose(); closePlus(); closeLimit();
    dropKeyboard();
    pop.hidden = false; renderPop();
    // The chip sits under the card on the right, so the list opens over it, kept inside the card.
    const btn = $("mbOpen"), card = pop.offsetParent;
    const maxLeft = card ? Math.max(8, card.clientWidth - pop.offsetWidth - 8) : 8;
    pop.style.left = (btn ? Math.min(btn.offsetLeft, maxLeft) : 8) + "px";
    freshGrants();
  }
  // The owner may give or take a card while this page is open: each panel opens on what it has and reads that again.
  async function freshGrants() {
    if (!member()) return;
    const pid = shown().provider, was = canPick(pid);
    await loadState(); renderBar();
    if (isOpen()) renderPop();
    if (was !== canPick(pid)) redrawEffort();
  }
  function redrawEffort() {
    if (sheetIsOpen() && sheetPart === "eff") effMount();
    else if (effIsOpen()) { effClose(); effOpen(); }
  }
  function close() {
    if (sheetIsOpen()) { sheetClose(); return; }
    const pop = $("mbPop"); if (pop) pop.hidden = true;
  }
  function isOpen() { const pop = $("mbPop"); return pop && !pop.hidden; }

  // Where the slider's level goes: the assistant's own level, the fallback card's own effort while one answers (its card
  // on the Models page; the chosen card's stays as it was), else the chosen card's.
  async function saveEffort(v) {
    if (onFallback()) {
      const pid = route.provider;
      route.reasoning = v; renderBar();
      await saveModel({ profile: { provider: pid, reasoning: v } });
      await loadState();   // that card may be MAIN, whose effort is the chat's main level
      if (member()) await refreshRoute();   // the level really kept, when the save was refused
      renderBar();
      return;
    }
    // 25/11/2026: this window only. The Models page, the assistant's file and every other chat stay as they are.
    const sid = curSid();
    if (sid) {
      sessionEff = v; pendingEff = null; renderBar();
      const ok = await pinEffort(sid, v);
      if (member() && (!ok || pinBroken) && sid === curSid()) { await loadSessionPin(); renderBar(); }
      if (member() && !ok) saveFailed();
    } else { pendingEff = v; renderBar(); }
  }

  // Effort chip (0.153.0): split from the model picker, opens a small popover with a slider.
  let effSlider = null;
  // Draws the slider into #effPop. Shared by the popover of a computer and the sheet of a phone.
  function effMount() {
    const pop = $("effPop"), btn = $("effBtn");
    if (!pop || !window.JavisEffortSlider) return false;
    if (effSlider) { effSlider.destroy(); effSlider = null; }
    const eff = shown();
    pop.hidden = false;
    pop.style.left = "";
    const mine = canPick(eff.provider), named = window.JavisEffortSlider.isLocked(eff.provider, eff.model);
    if (btn) btn.setAttribute("aria-expanded", "true");
    const fn = fastNote(eff.provider, eff.model);
    effSlider = window.JavisEffortSlider.mount(pop, {
      value: shownEffort(),
      fast: !member() && {
        supported: fn.supported, on: state.fast, title: fastTitle,
        onHover: () => { if (state.fast) refreshFastState(); },
        onToggle: async (on) => { state.fast = on; renderFast(); await saveModel({ fast: state.fast }); },
      },
      locked: named || !mine,
      lockedKey: mine ? "" : "mpick.owner_picks",
      lockedValue: named ? window.JavisEffortSlider.lockedLevel(eff.model) : "",
      onChange: saveEffort,
    });
    return true;
  }
  function effOpen() {
    const pop = $("effPop"), btn = $("effBtn");
    if (sheetMode()) { sheetOpen("eff"); return; }
    close(); closePlus(); closeLimit();
    if (!effMount()) return;
    // Keep the popover inside the card: on a narrow phone the chip sits far enough right that a
    // popover opened at its left edge would spill past the screen.
    const card = pop.offsetParent;
    const maxLeft = card ? Math.max(8, card.clientWidth - pop.offsetWidth - 8) : 8;
    pop.style.left = (btn ? Math.min(btn.offsetLeft, maxLeft) : 8) + "px";
    if (effSlider.focus) effSlider.focus();
    freshGrants();
  }
  function effUnmount() {
    const pop = $("effPop"), btn = $("effBtn");
    if (effSlider) { effSlider.destroy(); effSlider = null; }
    if (pop) pop.hidden = true;
    if (btn) btn.setAttribute("aria-expanded", "false");
  }
  function effClose() {
    if (sheetIsOpen()) { sheetClose(); return; }
    effUnmount();
  }
  function effIsOpen() { const pop = $("effPop"); return pop && !pop.hidden; }

  // SHEET_BEGIN
  // Phone sheet (11/11/2026): up to 860px a tap on the model chip, the Effort chip or the ring opens a sheet from the
  // bottom with that chip's panel ("model", "eff" or "limit"). The panels are the same elements a computer opens as
  // popovers (#mbPop, #effPop, #limitPop), so both widths share every rule.
  const sheetMq = (() => { try { return window.matchMedia("(max-width: 860px)"); } catch (e) { return null; } })();
  const sheetMode = () => !!(sheetMq && sheetMq.matches && $("cpSheet"));
  const sheetIsOpen = () => { const s = $("cpSheet"); return !!(s && s.classList.contains("is-open")); };
  const SHEET_CHIPS = ["mbOpen", "effBtn", "limitBtn"];
  let sheetHome = null;   // where #cpSheet lives in the card, to put it back on close
  const SHEET_TITLE = { model: "cps.model", eff: "eff.title", limit: "lim.title" };
  let sheetPart = "";
  function sheetOpen(part) {
    const s = $("cpSheet"), pop = $("mbPop"), card = $("cpSheetCard");
    if (!s || !pop || sheetIsOpen()) return;
    part = SHEET_TITLE[part] ? part : "model";
    closePlus();
    dropKeyboard();
    // The sheet leaves the card for <body> while open, so no ancestor that clips or transforms can cut it.
    sheetHome = { parent: s.parentNode, next: s.nextSibling };
    document.body.appendChild(s);
    s.classList.add("is-open");
    s.dataset.part = part;
    sheetPart = part;
    const ttl = $("cpSheetTitle");
    // 2026-12-18: on an API card the usage panel is about the key and its spending, so its title says so.
    let ttlKey = SHEET_TITLE[part];
    try { if (part === "limit" && window.JavisPlanLimit && window.JavisPlanLimit.titleKey) ttlKey = window.JavisPlanLimit.titleKey(); } catch (e) {}
    if (ttl) ttl.textContent = window.t(ttlKey);
    if (card) {
      card.setAttribute("role", "dialog");
      card.setAttribute("aria-modal", "true");
      card.setAttribute("aria-labelledby", "cpSheetTitle");
      card.style.transform = "";
    }
    if (part === "model") {
      pop.hidden = false;
      // The list scrolls inside its panel: bring the model in use into view, it is rarely among the first rows.
      renderPop().then(() => {
        const cur = sheetIsOpen() && pop.querySelector(".mb-item.cur");
        if (cur) pop.scrollTop = Math.max(0, cur.offsetTop - pop.offsetTop - (pop.clientHeight - cur.offsetHeight) / 2);
      }).catch(() => {});
    } else if (part === "eff") effMount();
    else { try { if (window.JavisPlanLimit && window.JavisPlanLimit.showInSheet) window.JavisPlanLimit.showInSheet(); } catch (e) {} }
    const chip = $(SHEET_CHIPS[["model", "eff", "limit"].indexOf(part)]);
    if (chip) chip.setAttribute("aria-expanded", "true");
    freshGrants();
    const x = $("cpSheetClose");
    if (x && !camUng()) { try { x.focus({ preventScroll: true }); } catch (e) {} }
  }
  function sheetClose() {
    const s = $("cpSheet"), pop = $("mbPop"), card = $("cpSheetCard");
    if (!s || !sheetIsOpen()) return;
    s.classList.remove("is-open");
    if (pop) pop.hidden = true;
    effUnmount();
    closeLimit();
    if (card) { ["role", "aria-modal", "aria-labelledby"].forEach((a) => card.removeAttribute(a)); card.style.transform = ""; }
    SHEET_CHIPS.forEach((id) => { const b = $(id); if (b) b.setAttribute("aria-expanded", "false"); });
    if (sheetHome && sheetHome.parent) {
      const next = sheetHome.next && sheetHome.next.parentNode === sheetHome.parent ? sheetHome.next : null;
      sheetHome.parent.insertBefore(s, next);
    }
    sheetHome = null;
    sheetPart = "";
    delete s.dataset.part;
    filter = "";
  }
  // A phone turned sideways past 860px, or a window dragged wider: the sheet goes away, the popovers take over.
  if (sheetMq) {
    const onMq = () => { if (sheetIsOpen() && !sheetMq.matches) sheetClose(); };
    if (sheetMq.addEventListener) sheetMq.addEventListener("change", onMq); else if (sheetMq.addListener) sheetMq.addListener(onMq);
  }
  // Pull the sheet down by its head to close it (the grabber says so). A short pull springs back.
  (function () {
    let y0 = null, dy = 0;
    const end = (shut) => {
      const card = $("cpSheetCard");
      y0 = null;
      if (card) { card.classList.remove("is-dragging"); card.style.transform = ""; }
      if (shut) sheetClose();
    };
    document.addEventListener("pointerdown", (e) => {
      if (!sheetIsOpen() || !e.target.closest || !e.target.closest("#cpSheetHead") || e.target.closest("#cpSheetClose")) return;
      y0 = e.clientY; dy = 0;
      const card = $("cpSheetCard"); if (card) card.classList.add("is-dragging");
    });
    document.addEventListener("pointermove", (e) => {
      if (y0 == null) return;
      dy = Math.max(0, e.clientY - y0);
      const card = $("cpSheetCard"); if (card) card.style.transform = "translateY(" + dy + "px)";
    });
    document.addEventListener("pointerup", () => { if (y0 != null) end(dy > 70); });
    document.addEventListener("pointercancel", () => { if (y0 != null) end(false); });
  })();
  // SHEET_END

  // POP_ANCHOR_BEGIN
  // The composer's popovers (model list, Effort, plan usage, the + menu) open just above the row of chips, however tall
  // the card is (a file attached, a few lines typed), and stop at the top of the part of the screen in view, so a long
  // list never loses its first rows (style.css reads the two values). A phone's sheet is not in the card.
  const ANCHORED_POPS = ["mbPop", "effPop", "limitPop", "plusMenu"];
  const POP_GAP = 6;     // between the popover and the row, as it was between the popover and the card
  const POP_MIN = 160;   // a few rows at least, even in a very short window
  // 21/11/2026: the card is one row and the chips sit under it. The row itself has no box (display: contents), so the
  // mic and send group (#cpRight) marks its top: the + menu still opens just above the card's last line. The model list,
  // Effort and plan usage open right above THEIR chips under the card, over the card itself.
  function placePops() {
    const card = $("hudVoice"), row = $("cpRight"), under = $("cpUnder");
    if (!card || !row || row.offsetParent !== card) return;
    card.style.setProperty("--cp-pop-bottom", Math.max(POP_GAP, card.clientHeight - row.offsetTop + POP_GAP) + "px");
    const chips = under && under.offsetParent === card ? under : row;
    // The highest point a popover may reach: under the global header, and inside every box that clips its overflow
    // (the console view, a page body), or its top rows are cut off.
    let top = 0;
    const head = document.querySelector(".hud-top");
    if (head) { const r = head.getBoundingClientRect(); if (r.height) top = r.bottom; }
    for (let el = card.parentElement; el && el !== document.body; el = el.parentElement) {
      const cs = getComputedStyle(el);
      if (cs.overflowX !== "visible" || cs.overflowY !== "visible") top = Math.max(top, el.getBoundingClientRect().top);
    }
    const room = Math.floor(row.getBoundingClientRect().top - POP_GAP - top - 8);
    card.style.setProperty("--cp-pop-room", Math.max(POP_MIN, room) + "px");
    card.style.setProperty("--cp-chip-pop-bottom", (card.clientHeight - chips.offsetTop + POP_GAP) + "px");
    const chipRoom = Math.floor(chips.getBoundingClientRect().top - POP_GAP - top - 8);
    card.style.setProperty("--cp-chip-pop-room", Math.max(POP_MIN, chipRoom) + "px");
  }
  const anyPopOpen = () => ANCHORED_POPS.some((id) => { const p = $(id); return !!(p && !p.hidden); });
  function watchPops() {
    const card = $("hudVoice");
    if (!card) return;
    // Placed the moment one opens, whoever opens it (this file, plan-limit.js, composer-plus.js), before it is painted.
    const mo = new MutationObserver(() => { if (anyPopOpen()) placePops(); });
    ANCHORED_POPS.forEach((id) => { const p = $(id); if (p) mo.observe(p, { attributes: true, attributeFilter: ["hidden"] }); });
    // And again when the card changes size while one is open (a file dropped in, the text wraps) or the window does.
    if (window.ResizeObserver) new ResizeObserver(() => { if (anyPopOpen()) placePops(); }).observe(card);
    window.addEventListener("resize", () => { if (anyPopOpen()) placePops(); });
  }
  if (document.readyState !== "loading") watchPops();
  else document.addEventListener("DOMContentLoaded", watchPops);
  // POP_ANCHOR_END

  function closeLimit() { try { if (window.JavisPlanLimit) window.JavisPlanLimit.close(); } catch (e) {} }
  function closePlus() { try { if (window.JavisComposerMenu) window.JavisComposerMenu.close(); } catch (e) {} }

  // Shared by a picker click and /model. Discard the previous route before drawing.
  async function chonModel(prov, model) {
    if (window.JavisExecution?.guard()) return;
    const sid = curSid();
    ++pinRevision;
    setRoute(null);
    if (sid) {
      sessionPin = { provider: prov, model: model };
      pinBroken = false;   // ghim mới đè ghim hỏng cũ
      pinSid = sid;
      // 26/11/2026: in an assistant's chat the server also keeps the pick as that assistant's chat pin.
      if (agentEff && agentEff.slug !== "javis-core") pinSource = "window";
      renderBar();
      const saved = await pinToSession(sid, prov, model);
      if (sid !== curSid()) return;
      if (!saved) {
        await loadSessionPin(); renderBar();
        saveFailed();
        return;
      }
      coreChanged();
    } else {
      // Chat trống chưa mint id: nhớ lựa chọn, app.js gọi claimPending(sid) lúc gửi
      // tin đầu để phiên mới sinh ra đã mang đúng ghim.
      pendingBrain = curBrain();
      pendingPin = { provider: prov, model: model };
      sessionPin = null;
      renderBar();
      return;
    }
    await loadState(); await refreshRoute(); renderBar();   // the route too: picking a card lifts its out-of-quota mark
    // ...and the usage ring's red mark with it (server: _clear_pin_limit), so the ring reads the meters again now.
    try { if (window.JavisPlanLimit) window.JavisPlanLimit.refresh(); } catch (e) {}
    redrawEffort();   // the new model may lock or unlock the slider
  }

  // `/model <tên>`: tìm trong model của các nhà ĐÃ KẾT NỐI. Khớp NGUYÊN id thì thắng ngay; nếu
  // không thì khớp một phần, và chỉ đổi khi ra ĐÚNG MỘT model - đoán bừa giữa hai nhà là đổi
  // nhầm bộ não. Trả {kind: "one"|"many"|"none", prov, model, ds}.
  async function timModel(query) {
    const q = String(query || "").trim().toLowerCase();
    if (!q) return { kind: "none" };
    const nhaOk = state.providers.filter((p) => p.configured);
    const dem = await Promise.all(nhaOk.map(async (p) => {
      let ids = [];
      try { ids = (window.JavisModelList ? await window.JavisModelList.models(p.id) : p.models) || []; }
      catch (e) { ids = p.models || []; }
      return { p, ids: ids.map((m) => (typeof m === "string" ? m : (m && (m.id || m.name)) || "")).filter(Boolean) };
    }));
    const dung = [], gan = [];
    dem.forEach(({ p, ids }) => ids.forEach((id) => {
      const k = id.toLowerCase();
      if (k === q) dung.push({ prov: p.id, model: id, label: p.label });
      else if (k.includes(q)) gan.push({ prov: p.id, model: id, label: p.label });
    }));
    const kq = dung.length ? dung : gan;
    if (kq.length === 1) return { kind: "one", prov: kq[0].prov, model: kq[0].model, label: kq[0].label };
    if (kq.length > 1) return { kind: "many", ds: kq.slice(0, 6).map((x) => (provShort(x.label) + " " + x.model)) };
    return { kind: "none" };
  }

  document.addEventListener("click", async (e) => {
    if (sheetMode() || sheetIsOpen()) {
      // Phone: each chip opens the sheet with its own panel. Only a tap on the dim part or on X closes it.
      const up = sheetIsOpen();
      const chip = e.target.closest("#mbOpen, #effBtn, #limitBtn");
      if (chip) { up ? sheetClose() : sheetOpen(chip.id === "effBtn" ? "eff" : chip.id === "limitBtn" ? "limit" : "model"); return; }
      if (!up) return;
      if (e.target.closest("#cpSheetClose") || !e.target.closest("#cpSheetCard")) { sheetClose(); return; }
      if (!e.target.closest("#mbPop")) return;
    } else {
      if (e.target.closest("#mbOpen")) { isOpen() ? close() : open(); return; }
      if (e.target.closest("#effBtn")) { effIsOpen() ? effClose() : effOpen(); return; }
      if (!e.target.closest("#effPop") && effIsOpen()) effClose();
      if (!e.target.closest("#mbPop") && !e.target.closest("#mbOpen")) { if (isOpen()) close(); return; }
    }

    const goto = e.target.closest("[data-goto]");
    if (goto) {
      close();
      try { if (window.Alpine) Alpine.store("nav").go(goto.dataset.goto); } catch (er) {}
      return;
    }
    if (e.target.closest(".mb-follow")) {
      const sid = curSid();
      if (sid) await pinToSession(sid, "", ""); else pendingEff = null;
      coreChanged();
      sessionPin = null; pinBroken = false; pinLimited = 0; pendingPin = null; pinSource = "";
      // An assistant's chat goes back to the model in its settings, which the chat's meta names (26/11/2026).
      await loadState(); await loadSessionPin(); renderBar(); close();
      return;
    }
    const item = e.target.closest(".mb-item");
    if (item) {
      await chonModel(item.dataset.prov, item.dataset.model);
      close();
      return;
    }
    const prov = e.target.closest(".mb-prov");
    // Bấm lại tên nhà đang mở là THU lại: OpenRouter hơn 300 model, không thu được thì phải cuộn hết.
    if (prov && prov.dataset.prov) {
      expanded = expanded === prov.dataset.prov ? "" : prov.dataset.prov;
      renderPop(); return;
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (sheetIsOpen()) {
      const m = $(SHEET_CHIPS[["model", "eff", "limit"].indexOf(sheetPart)] || "mbOpen");
      sheetClose(); if (m) m.focus(); return;
    }
    if (isOpen()) close();
    if (effIsOpen()) { effClose(); const b = $("effBtn"); if (b) b.focus(); }
  });

  window.initModelBar = async function () {
    await loadState(); await loadSessionPin(); renderBar();
    // Tải sẵn danh sách của nhà đang dùng lúc rảnh, để lần bấm chip đầu tiên mở ra có ngay.
    try { const pid = state.main.provider; if (pid && canPick(pid) && window.JavisModelList) window.JavisModelList.models(pid); } catch (e) {}
  };

  window.JavisModelBar = {
    selection: () => ({...effective()}),
    claimPending: function (sid) {
      const preview = routePreview && routePreview.brain === curBrain() && routePreview.read;
      if (!sid || pendingBrain !== curBrain() || !(pendingPin || pendingEff || preview)) return;
      routePreview = null;
      ++pinRevision;
      let saving = null;
      if (pendingPin) {
        sessionPin = pendingPin; pinSid = sid;
        saving = pinToSession(sid, pendingPin.provider, pendingPin.model, pendingPin.automatic);
        pendingPin = null;
      } else if (preview) {
        saving = pinToSession(sid, "", "", true, preview);
      }
      if (pendingEff) {
        // The first message waits for the effort too, saved after the model: it may only be theirs on that card.
        const level = sessionEff = pendingEff, brain = curBrain();   // the brain of this message, not one opened meanwhile
        pendingEff = null;
        saving = Promise.resolve(saving).then((ok) => ok !== false && pinEffort(sid, level, brain).then(() => true));
      }
      renderBar();
      return saving;
    },
    pendingSave: sid => pinWrites.get(sid),
    // Lệnh `/model` của khung chat (chat-lenh.js): mở bảng chọn, đổi theo tên, hoặc cho biết model hiện tại.
    // Trả true nếu bảng chọn có mặt để mở (thanh model ẩn thì false, chỗ gọi tự nói model hiện tại).
    open: function () { if (!$("mbPop")) return false; open(); return true; },
    chon: async function (query) {
      const r = await timModel(query);
      if (r.kind === "one") { await chonModel(r.prov, r.model); return { kind: "one", label: provShort(r.label), model: r.model }; }
      return r;
    },
    fastNote: fastNote,
    prettyModel: prettyModel,
    // app.js hands over each turn's "route" frame: the chip follows the model really answering,
    // with no reload and no engine restart. Returns the one line to add to the chat, or "".
    noteRoute: function (sid, d) {
      if (!sid || !d || !d.provider) return "";
      const line = routeLine(sid, d);
      if (sid === curSid()) {
        setRoute(d); renderBar(); if (isOpen()) renderPop();
        // The model picked here is not this person's any more: read the chat again, its chip follows.
        if (d.pin_ok === false && sessionPin) loadSessionPin().then(renderBar);
      }
      return line;
    },
    closeAll: function () { close(); effClose(); closePlus(); },
    // plan-limit.js asks: true while the three chips open the phone sheet, so the ring does not open its own popover.
    sheetOwns: function () { return sheetMode() || sheetIsOpen(); },
    hienTai: function () {
      const eff = shown();
      const p = provOf(eff.provider);
      return { label: p ? provShort(p.label) : eff.provider, model: eff.model || "" };
    },
    // Mirror the server stamp immediately.
    noteStamped: function (sid) {
      if (!sid || member() || (sessionPin && pinSid === sid)) return;   // the server stamps no account's chat
      // Core follows its own card without a per-chat stamp.
      if (agentEff && agentEff.slug === "javis-core" && pinSid === sid) return;
      if (pendingPin) return;   // claimPending pins the model picked before the first message
      sessionPin = { provider: state.main.provider, model: state.main.model };
      pinBroken = false; pinSid = sid;
      renderBar();
    },
  };

  // Đổi phiên (mở phiên cũ, chat mới, xoá phiên) → hỏi lại ghim của phiên rồi vẽ lại.
  window.addEventListener("javis:sessions-changed", async (e) => {
    if (e && e.detail && e.detail.reason === "new") { pendingPin = null; pendingEff = null; }
    await loadSessionPin(); renderBar();
  });
  // The Models page turned Fast mode on or off from a card's Effort sheet: the composer's bolt follows at once.
  window.addEventListener("javis:fast-changed", (e) => { state.fast = !!(e.detail && e.detail.on); renderFast(); });
  // The Core card pinned or unpinned Javis Core: an open Core chat redraws its chip.
  window.addEventListener(CORE_EVENT, async (e) => {
    if ((e.detail || {}).from === "chat" || !(agentEff && agentEff.slug === "javis-core")) return;
    await loadSessionPin(); renderBar();
  });

  // The dictionary may arrive after the first paint.
  window.addEventListener("javis:i18n", () => {
    renderBar();
    if (isOpen()) renderPop();
  });

  if (document.readyState !== "loading") window.initModelBar();
  else document.addEventListener("DOMContentLoaded", () => window.initModelBar());
})();
