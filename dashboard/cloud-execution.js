// One binding per owner web conversation. Keep the existing composer, model menu and transport.
(function () {
  "use strict";
  function target(pick, cloud) {
    if (!pick || !pick.full_name) return "";
    return cloud && pick.target_preference !== "local" ? "cloud" : "local";
  }
  function select(old, name, ref, preference = "auto") {
    if (old && old.full_name === name) return old;
    return { revision: old?.revision || 0, full_name: name, base_ref: ref || "", target_preference: preference };
  }
  if (typeof module !== "undefined" && module.exports) { module.exports = { target, select }; return; }

  const $ = id => document.getElementById(id);
  const t = key => window.t(`execution.${key}`);
  const sessions = () => window.JavisSessions;
  const sid = () => sessions()?.current() || "";
  const brain = () => sessions()?.brain() || "brain";
  const project = () => !sid() && window.JavisProjects?.forChannel("") || "";
  const key = () => JSON.stringify([brain(), sid(), project()]);
  const model = () => window.JavisModelBar?.selection() || {};
  const endpoint = id => "/github/session/" + encodeURIComponent(id) + "/execution";
  const params = values => "?" + new URLSearchParams(values);
  const repaint = () => window.JavisGithubRepos?.renderExecution();
  const menu = () => window.JavisComposerMenu?.openItem("github");
  let gate = false, enabled = false, providers = [], binding = {}, cap = {}, run = {}, context = "", epoch = 0;
  let defaults = [];
  let editing = false, pending = false, loading = false, status = "", saving = Promise.resolve(), returning = "";
  const active = () => context === key() && !!binding.full_name;
  const locked = () => active() && !!(binding.locked_at || pending);
  const cloud = () => providers.includes(model().provider);
  const preference = () => !defaults.length || (cloud() && !defaults.includes(model().provider)) ? "local" : "auto";
  const where = () => binding.locked_at ? binding.effective_target : target(binding, cloud());
  const label = v => t(v === "cloud" ? "cloudLabel" : "localLabel");
  const show = code => { status = code; render(); };
  const draftKey = () => "javis.execution.owner." + key();
  // The first PUT can fail after the shell has already allocated a chat ID.
  // Preserve the rejected draft across refreshes until a selection is explicitly saved.
  const rejected = new Map();
  function rejectedDraft() {
    try { return rejected.get(key()) || JSON.parse(sessionStorage.getItem(draftKey() + ".rejected")); }
    catch (_) { return rejected.get(key()); }
  }
  function keepRejected(value) {
    if (value) rejected.set(key(), value);
    else rejected.delete(key());
    try {
      if (value) sessionStorage.setItem(draftKey() + ".rejected", JSON.stringify(value));
      else sessionStorage.removeItem(draftKey() + ".rejected");
    } catch (_) {}
  }
  function remember() {
    if (sid()) return;
    try {
      if (binding.full_name || binding.skipped) sessionStorage.setItem(draftKey(), JSON.stringify(binding));
      else sessionStorage.removeItem(draftKey());
    } catch (_) {}
  }
  async function json(url, data) {
    const response = await fetch(url, data ? {method: "PUT", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(data)} : {});
    const body = await response.json();
    if (!response.ok || body.ok === false) throw Error(body.code || "network");
    return body;
  }
  function snapshot() {
    if (binding.locked_at) return {...binding};
    const m = model();
    return {...binding, provider: m.provider, model_id: m.model || "", effective_target: where(),
      account_ref: cap.account_ref, brain: brain()};
  }
  async function check() {
    if (!active() || pending || loading || binding.locked_at) return;
    const n = ++epoch, k = key(), m = model();
    cap = {}; status = ""; render();
    try {
      const info = await json("/github/execution" + params({provider: m.provider || "", model: m.model || "",
        repo: binding.full_name, branch: binding.base_ref || "", setup: binding.setup_id || ""}));
      if (n !== epoch || k !== key()) return;
      const failed = sid() && rejectedDraft();
      if (failed && binding.setup_id === failed.request.setup_id) info.reason ||= failed.code;
      cap = info; providers = info.providers; defaults = info.cloud_defaults || []; enabled = info.picker;
      render();
    } catch (_) { if (n === epoch) show("network"); }
  }
  // The normal chat resync owns final messages. Replay only the latest public activity here.
  let cursor = "", last = 0, activity = "";
  const previousRuns = new Set();
  function switchRun(id) {
    if (cursor) previousRuns.add(cursor);
    if (previousRuns.size > 16) previousRuns.delete(previousRuns.values().next().value);
    cursor = id; last = 0; activity = "";
    run = {run_id: id};
  }
  function consume(e) {
    if (!e || e.sid !== sid() || !active()) return;
    if (e.run_id !== cursor) {
      if (previousRuns.has(e.run_id) || (cursor && !["thread", "status"].includes(e.type))) return;
      switchRun(e.run_id);
    }
    if (e.seq <= last) return;
    last = e.seq;
    if (e.payload.status) { run.status = e.payload.status; activity = ""; }
    if (e.type === "progress") activity = (e.payload.content || "").slice(0, 160);
    if (e.type === "tool_call") activity = (e.payload.files || []).slice(0, 2).join(", ").slice(0, 120);
    if (e.type === "github") Object.assign(run, e.payload);
  }
  async function refresh(force, completedId) {
    const k = key();
    if (k === context && (!force || pending)) return;
    if (k !== context) {
      if (context) restoreWaiting();
      previousRuns.clear();
      cursor = ""; last = 0; activity = "";
      context = k; ++epoch; binding = {}; cap = {}; run = {}; status = ""; pending = false;
      editing = false;
      $("executionDialog")?.close();
      $("cloudSetup")?.close();
      $("executionNote")?.replaceChildren();
      window.JavisComposerMenu?.close();
      repaint();
    }
    const n = ++epoch;
    loading = true;
    try {
      if (sid()) {
        const observed = cursor;
        const state = await json(endpoint(sid()) + params({brain: brain(), cursor, after: last}));
        if (n !== epoch || k !== key()) return;
        if (cursor !== observed && state.run.run_id !== cursor) return;
        if (state.binding.full_name || state.binding.revision) keepRejected(null);
        binding = rejectedDraft()?.request || state.binding; gate = !!state.gate;
        if ((state.run.run_id || "") !== cursor) switchRun(state.run.run_id || "");
        if (last <= (state.run.last_seq || 0)) {
          run = {...state.run};
          (state.events || []).forEach(consume);
          run.status = state.run.status;
          const entry = waiting.get(sid());
          if (entry && (entry.runId !== run.run_id || (!inFlight() && completedId !== sid()))) {
            restoreWaiting();
          }
        }
      } else if (enabled) {
        const cached = JSON.parse(sessionStorage.getItem(draftKey()) || "null");
        binding = cached || {};
        if (!cached && project() && !window.JavisPinnedFolder?.current()) {
          const info = await json("/github/execution" + params({project: project(), brain: brain()}));
          if (n !== epoch || k !== key()) return;
          if (info.inherited) binding = {...select(null, info.inherited, info.base_ref, preference()), inherited: info.inherited};
        }
      }
    } catch (_) {
      if (k === key() && n === epoch && active()) status = "network";
    } finally {
      if (k === key() && n === epoch) {
        loading = false; repaint(); render();
        if (active() && !binding.locked_at) await check();
      }
    }
  }
  function save(id, data) {
    return json(endpoint(id), data).then(d => d.binding);
  }
  function change(next) {
    if (locked()) { dialog(); return Promise.resolve({ok: false}); }
    const k = key(), id = sid();
    editing = true; binding = next; remember(); repaint();
    saving = saving.then(async () => {
      if (key() !== k) return false;
      await check();
      if (key() !== k || next !== binding) return false;
      if (id) {
        const result = await save(id, snapshot());
        if (k !== key()) return false;
        keepRejected(null); binding = result;
      }
      render(); repaint(); return true;
    }).catch(async e => { if (k === key()) { await refresh(true); show(e.message); } return false; })
      .finally(() => { if (k === key()) { editing = false; render(); } });
    return saving.then(ok => ({ok, error: ok ? "" : t("stale")}));
  }
  function choose(name, ref) {
    const next = select(binding, name, ref, preference());
    if (!name && project()) next.skipped = binding.inherited || binding.full_name;
    if (name && binding.inherited) next.inherited = binding.inherited;
    return change(next);
  }
  function reason() {
    if (status) return status;
    if (waiting.has(sid())) return "waiting";
    if (!enabled && !binding.locked_at) return "disabled";
    if (binding.locked_at) return run.error || run.status || "";
    if (!cap.account_ref) return "checking";
    if (where() === "cloud") return cap.reason || (model().provider === "anthropic-cli" ? "ack" : binding.setup_id ? "connected" : "");
    return cap.local ? "local" : "unavailable";
  }
  function render() {
    const button = $("executionProject"), note = $("executionNote");
    if (!button) return;
    const chip = $("ghChip");
    button.hidden = !enabled || active() || !!chip;
    $("executionPlace")?.remove();
    if (active() && chip) {
      const b = document.createElement("button");
      b.type = "button"; b.id = "executionPlace"; b.setAttribute("aria-haspopup", "dialog");
      b.textContent = label(where());
      b.title = t(locked() ? "locked" : "settings");
      if (locked()) b.insertAdjacentHTML("beforeend", window.ic?.("lock") || "");
      else if (cloud()) b.insertAdjacentHTML("beforeend", window.ic?.("chevron-down") || "");
      b.onclick = e => { e.stopPropagation(); dialog(); };
      chip.querySelector(".cp-pin-x")?.before(b);
      if (chip.querySelector(".cp-pin-x")) chip.querySelector(".cp-pin-x").hidden = locked();
    }
    button.lastChild.textContent = t("project");
    const code = active() ? reason() : enabled && chip ? "legacy" : "";
    note.textContent = code ? t(code) : "";
    note.hidden = !code;
    if (active() && !locked() && cloud() && where() === "cloud" && cap.reason && !editing) {
      const setup = document.createElement("button");
      setup.type = "button"; setup.textContent = t("setup"); setup.onclick = openSetup;
      note.append(" ", setup); note.hidden = false;
    }
    if (active() && activity && run.status === "running") note.append(" ", activity);
    if (active() && run.url) {
      const a = document.createElement("a");
      a.href = run.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      a.textContent = t("open"); note.append(" ", a); note.hidden = false;
    }
    if (active() && run.ci) note.append(" · " + t("ci_" + run.ci));
  }
  function resultPanel(d, action, title, body) {
    const id = sid(), rid = run.run_id, k = key();
    const branch = document.createElement("input"), sha = document.createElement("input");
    const hint = document.createElement("p");
    for (const [input, name, value] of [[branch, "branchName", run.branch], [sha, "sha", run.head_sha]]) {
      input.placeholder = t(name); input.setAttribute("aria-label", t(name));
      input.value = value || ""; input.readOnly = !!value; d.append(input);
    }
    hint.textContent = run.head_sha ? t("ci_" + run.ci) : t("noRef"); d.append(hint);
    const submit = async create => {
      if (key() !== k || rid !== run.run_id) return;
      try {
        const resp = await fetch(endpoint(id) + "/result", {method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({brain: brain(), run_id: rid, branch: branch.value.trim(), sha: sha.value.trim(), create})});
        const result = await resp.json();
        if (k !== key() || rid !== run.run_id) return;
        if (!result.ok) { show(result.code || "repo"); return; }
        Object.assign(run, result); render(); dialog();
      } catch (_) { if (k === key()) show("network"); }
    };
    action(t("verify"), () => submit(false));
    if (gate) action(t("logs"), async () => {
      const post = async data => {
        const res = await fetch(endpoint(id) + "/gate", {method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({...data, brain: brain(), run_id: rid})});
        const reply = await res.json();
        if (!reply.ok || key() !== k || run.run_id !== rid) throw Error("scope");
        return reply;
      };
      try {
        const {nonce, service} = await post({});
        title.textContent = service;
        body.textContent = t("permission");
        d.replaceChildren(title, body);
        action(t("deny"), () => post({nonce, allow: false}).catch(() => {}));
        action(t("allow"), async () => {
          try {
            const {counts} = await post({nonce, allow: true});
            const input = $("chatInput");
            input.value += (input.value ? "\n" : "") + service + " · " + t("httpWindow") + " " + JSON.stringify(counts);
            input.dispatchEvent(new Event("input", {bubbles: true})); input.focus();
          } catch (_) { if (k === key()) show("scope"); }
        });
        d.showModal();
      } catch (_) { if (k === key()) show("disabled"); }
    });
    if (!run.head_sha) return;
    const a = document.createElement("a");
    a.href = "https://github.com/" + binding.full_name + (run.pr ? "/pull/" + run.pr + "/files" : "/commit/" + run.head_sha);
    a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = run.pr ? t("pullRequest") + run.pr : t("diff");
    d.append(a);
    if (!run.pr && enabled) action(t("draftPR"), () => submit(true));
  }
  async function openSetup() {
    if (!active() || locked() || !cloud()) return;
    const identity = () => JSON.stringify([key(), binding.full_name, binding.base_ref, model().provider,
      model().model, cap.account_ref]);
    const original = identity();
    const current = () => active() && !locked() && original === identity();
    try {
      await import("/static/cloud-setup.js?v=1");
      if (!current()) return;
      window.JavisCloudSetup.open({
        scope: {provider: model().provider, model: model().model || "", account: cap.account_ref || "",
          repo: binding.full_name, branch: binding.base_ref || ""},
        storageKey: draftKey() + ".setup", ticket: binding.setup_id, current,
        apply: async id => {
          if (!current()) return;
          const next = {...binding, target_preference: id ? "cloud" : "local"};
          if (id) next.setup_id = id;
          else delete next.setup_id;
          await change(next);
        }
      });
    } catch (_) { if (current()) show("network"); }
  }
  function dialog() {
    if (!active() || pending) return;
    let d = $("executionDialog");
    if (!d) {
      d = document.createElement("dialog"); d.id = "executionDialog"; document.body.append(d);
      d.setAttribute("aria-labelledby", "executionTitle");
    }
    const title = document.createElement("h2"), body = document.createElement("p");
    title.id = "executionTitle"; title.textContent = t(locked() ? "locked" : "settings");
    body.textContent = binding.full_name + " · " + binding.base_ref + " · " + label(where());
    d.replaceChildren(title, body);
    function action(text, fn) {
      const b = document.createElement("button"); b.type = "button"; b.textContent = text;
      b.onclick = () => { d.close(); fn(); }; d.append(b);
      return b;
    }
    if (locked()) {
      const hint = document.createElement("p"); hint.textContent = t("explain"); d.append(hint);
      if (where() === "cloud" && run.remote_id) resultPanel(d, action, title, body);
      action(t("stay"), () => {});
      if (enabled) action(t("another"), async () => {
        const k = key(), id = window.newSid();
        try {
          await save(id, {brain: brain(), revision: 0, fork_from: sid(),
            full_name: binding.full_name, base_ref: binding.base_ref});
          if (k !== key()) return;
          await sessions().open(id, null, {empty: true});
          await refresh(true);
          if (id === sid()) $("mbOpen").click();
        } catch (e) { if (k === key()) show(e.message); }
      });
    } else {
      if (cloud()) {
        for (const value of ["cloud", "local"]) {
          const choice = action(label(value), () => {
            if (value === "cloud" && cap.reason) return openSetup();
            return change({...binding, target_preference: value});
          });
          choice.setAttribute("aria-pressed", String(where() === value));
          if (where() === value) choice.insertAdjacentHTML("beforeend", window.ic?.("check") || "");
        }
        if (binding.setup_id || cap.reason) action(t(binding.setup_id ? "manage" : "setup"), openSetup);
      } else action(t("models"), () => $("mbOpen").click());
      action(t("branch"), () => setTimeout(menu, 0));
      if (!sid()) action(t("multi"), async () => {
        const old = binding, k = key();
        if ((await choose("")).ok && k === key()) {
          window.JavisGithubRepos.holdLocal(old);
          setTimeout(menu, 0);
        }
      });
      if (cloud() && where() === "cloud") {
        const link = document.createElement("a");
        link.href = model().provider === "anthropic-cli" ? "https://claude.ai/code" : "https://chatgpt.com/codex/cloud/settings/general";
        link.textContent = t("provider"); link.target = "_blank"; link.rel = "noopener noreferrer";
        d.append(link);
      }
      action(t("retry"), check);
      action(t("close"), () => {});
    }
    if (!d.open) d.showModal();
  }
  const waiting = new Map();
  const inFlight = () => run.run_id && ["preparing", "submitted", "running"].includes(run.status);
  function restoreWaiting() {
    for (const [id, entry] of waiting) {
      waiting.delete(id);
      entry.callback(entry.text, false);
    }
  }
  function enqueue(text, hasContext, callback) {
    if (!active() || !binding.locked_at || where() !== "cloud") return false;
    if (hasContext || waiting.has(sid())) { show(hasContext ? "context" : "waiting"); return true; }
    if (!inFlight()) { show("running"); return true; }
    waiting.set(sid(), {text, callback, revision: binding.revision, runId: run.run_id});
    $("chatInput").value = ""; $("chatInput").dispatchEvent(new Event("input", {bubbles:true}));
    render(); return true;
  }
  async function done(id) {
    if (id === sid()) await release(id, "", true);
    const entry = waiting.get(id);
    if (!entry) return;
    waiting.delete(id);
    const ok = id === sid() && entry.runId === run.run_id && binding.revision === entry.revision && binding.locked_at &&
      ["completed","queued"].includes(run.status);
    render();
    entry.callback(entry.text, ok);
  }
  function beforeSend(hasContext, running, text) {
    if (editing || (loading && enabled && (active() || project()))) return false;
    if (!active()) return null;
    if (!binding.locked_at && window.JavisPinnedFolder?.current()) { show("folder"); return false; }
    if (pending || running) { show("running"); return false; }
    if (where() === "cloud" && /(?:\b[A-Z0-9_]*(?:token|secret|password|api_key|cookie|authorization)\s*[:=]|\b(?:sk-|ghp_|gho_|github_pat_|xai-|gsk_)[a-z0-9_-]{10,})/i.test(text)) {
      show("sensitive"); return false;
    }
    if (where() === "cloud" && hasContext) { show("context"); return false; }
    if (!binding.locked_at && (!enabled || !cap.account_ref ||
        (where() === "cloud" ? cap.reason : !cap.local))) { render(); return false; }
    pending = true; render();
    return {...snapshot(), draftKey: draftKey()};
  }
  async function claim(id, data) {
    const k = key();
    if (sid() !== id) throw Error("stale");
    context = k; pending = true; ++epoch; loading = false;
    const {draftKey: oldKey, ...request} = data;
    let selected;
    try {
      selected = data.locked_at ? request : await save(id, request);
    } catch (e) {
      if (k === key() && !request.revision && request.setup_id && request.effective_target === "cloud") {
        keepRejected({request, code: e.message === "ref_changed" ? "stale" : "setupExpired"});
        binding = request;
        try { sessionStorage.removeItem(oldKey); } catch (_) {}
      }
      throw e;
    }
    if (k !== key()) throw Error("stale");
    keepRejected(null); binding = selected;
    try { sessionStorage.removeItem(oldKey); } catch (_) {}
    render(); repaint(); return selected;
  }
  function release(id, code, completed = false) {
    if (id !== sid()) return;
    pending = false;
    return refresh(true, completed ? id : "").then(() => { if (code && id === sid()) show(code); });
  }
  function guard() {
    if (!locked()) return false;
    dialog(); return true;
  }
  window.JavisExecution = { skipped: () => context === key() && binding.skipped, reconnect: () => refresh(true), active, enqueue, done, remote: () => active() && where() === "cloud", locked, guard, dialog, check, release, beforeSend, claim, render, choose,
    branch: ref => {
      const next = {...binding, base_ref: ref};
      if (ref !== binding.base_ref) delete next.setup_id;
      return change(next);
    }, pick: () => active() ? binding : null,
    enabled: () => enabled, provider: p => enabled && providers.includes(p),
    connect: () => { returning = key(); window.JavisGithubRepos.connect(); },
    event: frame => {
      if (frame.session_id === sid() && active()) {
        consume(frame.event);
        render();
      }
    }};
  window.addEventListener("javis:sessions-changed", () => refresh(false));
  window.addEventListener("javis:project-picked", () => refresh(false));
  window.addEventListener("online", () => refresh(true));
  window.addEventListener("javis:github-connected", () => {
    if (returning === key()) { returning = ""; menu(); }
  });
  window.addEventListener("javis:i18n", render);
  document.addEventListener("click", e => {
    if (e.target.closest("#mbOpen,#effBtn,#mbPop .mb-item") && guard()) {
      e.preventDefault(); e.stopImmediatePropagation();
    }
  }, true);
  async function init() {
    const project = document.createElement("button");
    project.type = "button"; project.id = "executionProject"; project.hidden = true;
    project.setAttribute("aria-haspopup", "menu"); project.onclick = e => { e.stopPropagation(); menu(); };
    project.innerHTML = (window.ic?.("folder") || "") + "<span></span>";
    project.lastChild.textContent = t("project");
    $("cpUnder").prepend(project);
    const note = document.createElement("div");
    note.id = "executionNote"; note.hidden = true; note.setAttribute("role", "status");
    $("hudVoice").prepend(note);
    try {
      const info = window.JavisExecutionInfo || await json("/github/execution");
      providers = info.providers || []; defaults = info.cloud_defaults || []; enabled = !!info.picker;
      await refresh(true);
    } catch (_) { render(); }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
