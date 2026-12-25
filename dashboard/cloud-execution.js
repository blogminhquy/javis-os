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
  const t = (key, vars) => window.t(`execution.${key}`, vars);
  const CODEX = "https://chatgpt.com/codex";
  const TASKS = "https://claude.ai/code/routines";
  // States and problems whose text names the provider. Codex has the plain key.
  const CLAUDE = ["submitted", "preparing", "running", "stopping", "stopUnsure", "needs_input", "login", "cli",
    "notStarted", "unconfirmed"];
  const claude = () => (binding.locked_at ? binding.provider : model().provider) === "anthropic-cli";
  // Codes that mean nothing to the owner, and the text that fits them.
  const PLAIN = {fields: "failed", preference: "stale", request: "failed", sessionUsed: "unverified"};
  function say(code) {
    const key = claude() && CLAUDE.includes(code) ? "claude_" + (code === "preparing" ? "submitted" : code) : code;
    return t(PLAIN[key] || key);
  }
  const LONG_LINK = 6000;  // Longer addresses are cut by some phones on the way to the Claude app.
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
  let failure = null, failedModel = "", opened = null, canStop = false, retry = 0;
  let gate = false, enabled = false, providers = [], binding = {}, cap = {}, run = {}, context = "", epoch = 0;
  let defaults = [];
  let editing = false, pending = false, loading = false, status = "", saving = Promise.resolve(), returning = "";
  const active = () => context === key() && !!binding.full_name;
  const locked = () => active() && !!(binding.locked_at || pending);
  const cloud = () => providers.includes(model().provider);
  let modes = {};
  // Claude Code answers here once the project is linked to a task on claude.ai (linkPanel).
  const handoff = () => (cap.mode || modes[model().provider]) === "handoff";
  // The last place the owner picked for this kind of model, so Cloud is one choice and not one per chat.
  const PLACES = "javis.execution.place";
  function lastPlace(provider, value) {
    try {
      const all = JSON.parse(localStorage.getItem(PLACES) || "{}");
      if (value) { all[provider] = value; localStorage.setItem(PLACES, JSON.stringify(all)); }
      return all[provider] || "";
    } catch (_) { return ""; }
  }
  const preference = () => cloud() && lastPlace(model().provider)
    || (cloud() && defaults.includes(model().provider) ? "auto" : "local");
  const where = () => binding.locked_at ? binding.effective_target : target(binding, cloud());
  const label = v => t(v === "cloud" ? "cloudLabel" : "localLabel");
  const show = code => { status = code; render(); };
  const modelKey = () => JSON.stringify([model().provider, model().model || ""]);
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
    let response, body;
    try {
      response = await fetch(url, data ? {method: "PUT", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(data)} : {});
      body = await response.json();
    } catch (_) { throw Error("network"); }  // The browser's own words are no code of ours.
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
        repo: binding.full_name, branch: binding.base_ref || ""}));
      if (n !== epoch || k !== key()) return;
      cap = info; providers = info.providers; modes = info.modes || {}; defaults = info.cloud_defaults || []; enabled = info.picker;
      retry = 0;
      render();
    } catch (_) {
      if (n !== epoch) return;
      show("network");
      setTimeout(() => { if (n === epoch && status === "network") check(); }, Math.min(5000 * 2 ** retry++, 60000));
    }
  }
  // The normal chat resync owns final messages. Replay only the latest public activity here.
  let cursor = "", last = 0;
  const previousRuns = new Set();
  function switchRun(id) {
    if (cursor) previousRuns.add(cursor);
    if (previousRuns.size > 16) previousRuns.delete(previousRuns.values().next().value);
    cursor = id; last = 0;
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
    if (e.payload.status) {
      const {status, error = "", detail = "", stopping = false, recovering = false, queued = false, asking = false} = e.payload;
      Object.assign(run, {status, error, detail, stopping, recovering, queued, asking});
    }
    if (e.type === "github") Object.assign(run, e.payload);
  }
  async function refresh(force, completedId) {
    const k = key();
    if (k === context && (!force || pending)) return;
    if (k !== context) {
      if (context) restoreWaiting();
      previousRuns.clear();
      cursor = ""; last = 0;
      context = k; ++epoch; binding = {}; cap = {}; run = {}; status = ""; pending = false; retry = 0;
      editing = false; failure = null; opened = null; canStop = false;
      $("executionDialog")?.close();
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
        if (status === "network") status = "";  // The server answers again.
        if (state.binding.revision > 0) keepRejected(null);
        binding = rejectedDraft()?.request || state.binding; gate = !!state.gate;
        if (canStop !== !!state.stop) { canStop = !!state.stop; window.JavisSyncActiveUI?.(); }
        // A project group offers its repository before anything is saved: apply the last choice there too.
        if (binding.full_name && !binding.revision && !rejectedDraft()) binding.target_preference = preference();
        if ((state.run.run_id || "") !== cursor) switchRun(state.run.run_id || "");
        if (last <= (state.run.last_seq || 0)) {
          // The reason text and these states arrive with events only, so keep them when the same turn is read again.
          const {detail = "", recovering, queued, asking} = run.run_id === state.run.run_id ? run : {};
          // Whether it is stopping is asked from the server: a Stop pressed on a dead connection never got there.
          run = {...state.run, detail, stopping: !!state.stopping, recovering, queued, asking};
          const missed = (state.events || []).filter(e => e.seq > last);
          missed.forEach(consume);
          Object.assign(run, {status: state.run.status, error: state.run.error || ""});
          // The steps this page did not see: it was closed, or the phone had switched apps.
          if (inFlight() && !run.stopping) window.JavisCloudSteps?.(sid(), missed.map(e =>
            ({...e.payload, type: e.type, cloud_run: e.run_id, cloud_seq: e.seq})));
          // The first Cloud turn never started, so the chat is free again. Keep saying why until the next choice.
          failure = !binding.locked_at && where() === "cloud" && run.status === "failed" ? run : null;
          failedModel = modelKey();
          const entry = waiting.get(sid());
          if (entry && (entry.runId !== run.run_id || (!inFlight() && completedId !== sid()))) {
            restoreWaiting();
          }
        }
        if (binding.full_name) bringBack();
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
    let refused = "";
    editing = true; binding = next; failure = null; remember(); repaint();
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
    }).catch(async e => { refused = e.message; if (k === key()) { await refresh(true); show(e.message); } return false; })
      .finally(() => { if (k === key()) { editing = false; render(); } });
    return saving.then(ok => ({ok, error: ok ? "" : refused ? say(refused) : t("stale")}));
  }
  function choose(name, ref) {
    const next = select(binding, name, ref, preference());
    if (!name && project()) next.skipped = binding.inherited || binding.full_name;
    if (name && binding.inherited) next.inherited = binding.inherited;
    return change(next);
  }
  // The line under the composer speaks only when there is something to do or to wait for. Where the chat runs is on
  // the button beside the project name.
  function reason() {
    if (status) return status;
    if (waiting.has(sid())) return "waiting";
    if (!enabled && !binding.locked_at) return "disabled";
    if (binding.locked_at) {
      if (where() !== "cloud") return "";
      if (binding.provider === "anthropic-cli" && run.status === "unknown" && !run.error) return "look";
      if (run.error && ["failed", "unknown"].includes(run.status)) return run.error;
      if (run.status === "queued") return "ack";
      if (inFlight()) return run.stopping ? "stopping" : run.asking ? "needs_input"
        : ["recovering", "queued"].find(k => run[k]) || run.status;
      return run.status === "completed" ? "" : run.status || "";
    }
    if (failure) return failure.error || "failed";
    if (!cap.account_ref) return "checking";
    if (where() === "cloud") return cap.reason || (handoff() ? opened?.key === key() ? opened.note : "handoff" : "");
    return cap.local ? "" : "unavailable";
  }
  function noteButton(note, key, fn) {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = t(key); b.onclick = fn;
    note.append(" ", b); note.hidden = false;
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
      b.innerHTML = window.ic?.(where() === "cloud" ? "cloud" : "monitor") || "";
      b.append(label(where()));
      b.title = t(locked() ? where() === "cloud" ? "onCloud" : "onLocal" : "where");
      b.insertAdjacentHTML("beforeend", window.ic?.(locked() ? "lock" : "chevron-down") || "");
      b.onclick = e => { e.stopPropagation(); dialog(); };
      chip.querySelector(".cp-pin-x")?.before(b);
      if (chip.querySelector(".cp-pin-x")) chip.querySelector(".cp-pin-x").hidden = locked();
    }
    button.lastChild.textContent = t("project");
    const code = active() ? reason() : "", why = failure || run;
    const kept = code === "waiting" && waiting.get(sid());
    note.textContent = kept ? say(code) + " “" + short(kept.text) + "”" : code ? say(code) : "";
    note.hidden = !code;
    note.classList?.toggle("is-warn", !!code && (code === cap.reason || !!failure || code === run.error));
    if (kept) noteButton(note, "waitingEdit", () => {
      if (waiting.get(sid()) !== kept) return;
      forgetWaiting(sid());
      const input = $("chatInput");
      input.value = kept.text + (input.value ? "\n" + input.value : "");
      input.dispatchEvent(new Event("input", {bubbles: true})); render();
    });
    if (active() && why.detail && (code === "failed" || code === "quota" && code === why.error)) note.append(" " + why.detail);
    const known = active() && !editing && (failure ? failure.error : where() === "cloud" && (binding.locked_at ? ["failed", "needs_input", "unlinked"].includes(code) || code === run.error ? code : "" : cap.reason));
    const [, name, fn] = known && fix(known) || code === "handoff" && fix("unlinked") || [];
    if (fn && name !== "retry") noteButton(note, name, fn);
    if (opened?.key === key() && code.startsWith("opened")) {
      noteButton(note, "openAgain", () => openTab(opened.url));
      noteButton(note, "clearDraft", () => {
        opened = null; $("chatInput").value = "";
        $("chatInput").dispatchEvent(new Event("input", {bubbles: true})); render();
      });
    }
    if (active() && run.url) link(note, claude() ? "openClaude" : "open", run.url);
    if (active() && where() === "cloud" && run.head_sha) {
      link(note, run.pr ? "pullRequest" : "diff", changesUrl(), run.pr || "");
      if (run.ci && run.ci !== "none") note.append(" · " + t("ci_" + run.ci));
    }
  }
  function link(note, key, href, suffix = "") {
    const a = document.createElement("a");
    a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer";
    a.textContent = t(key) + suffix; note.append(note.textContent ? " · " : "", a); note.hidden = false;
  }
  const changesUrl = () => "https://github.com/" + binding.full_name + (run.pr ? "/pull/" + run.pr
    : "/compare/" + encodeURIComponent(binding.base_ref) + "..." + encodeURIComponent(run.branch));
  function resultPanel(d) {
    const id = sid(), rid = run.run_id, k = key();
    if (!run.head_sha) {
      if (run.status === "completed") d.append(node("p", run.branch ? t("branchLater", {branch: run.branch}) : t("noRef")));
    } else {
      d.append(node("p", run.branch + " · " + t("ci_" + (run.ci || "none"))));
      rowLink(d, "file-code", run.pr ? t("pullRequest") + run.pr : t("diff"), changesUrl());
      if (!run.pr && enabled) row(d, "git-branch", t("draftPR"), async () => {
        if (key() !== k || rid !== run.run_id) return;
        try {
          const resp = await fetch(endpoint(id) + "/result", {method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({brain: brain(), run_id: rid, branch: run.branch, sha: run.head_sha, create: true})});
          const result = await resp.json();
          if (k !== key() || rid !== run.run_id) return;
          if (!result.ok) { show(result.code || "repo"); return; }
          Object.assign(run, result); render(); dialog();
        } catch (_) { if (k === key()) show("network"); }
      });
    }
    if (gate) row(d, "gauge", t("logs"), () => gatePanel(id, rid, k));
  }
  async function gatePanel(id, rid, k) {
    const post = async data => {
      const res = await fetch(endpoint(id) + "/gate", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...data, brain: brain(), run_id: rid})});
      const reply = await res.json();
      if (!reply.ok || key() !== k || run.run_id !== rid) throw Error("scope");
      return reply;
    };
    try {
      const {nonce, service} = await post({}), d = shell(service);
      d.append(node("p", t("permission")));
      row(d, "x", t("deny"), () => post({nonce, allow: false}).catch(() => {}));
      row(d, "check", t("allow"), async () => {
        try {
          const {counts} = await post({nonce, allow: true}), input = $("chatInput");
          input.value += (input.value ? "\n" : "") + service + " · " + t("httpWindow") + " " + JSON.stringify(counts);
          input.dispatchEvent(new Event("input", {bubbles: true})); input.focus();
        } catch (_) { if (k === key()) show("scope"); }
      });
      d.showModal();
    } catch (_) { if (k === key()) show("disabled"); }
  }
  // One question, one column: where does this chat run? A dialog on a computer, a sheet from below on a phone.
  function shell(titleText) {
    let d = $("executionDialog");
    if (!d) {
      d = document.createElement("dialog"); d.id = "executionDialog"; document.body.append(d);
      d.setAttribute("aria-labelledby", "executionTitle");
      d.addEventListener("click", e => { if (e.target === d) d.close(); });
    }
    const head = node("div", "", "ex-head"), title = node("h2", titleText), x = node("button", "", "ex-x");
    title.id = "executionTitle";
    x.type = "button"; x.setAttribute("aria-label", t("close")); x.title = t("close");
    x.innerHTML = icon("x"); x.onclick = () => d.close();
    head.append(title, x);
    d.replaceChildren(head);
    return d;
  }
  function node(tag, text = "", cls = "") {
    const n = document.createElement(tag);
    if (text) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  const icon = name => window.ic?.(name) || "";
  function row(d, name, text, fn, cls = "ex-row") {
    const b = node("button", "", cls);
    b.type = "button"; b.innerHTML = icon(name); b.append(node("span", text));
    b.onclick = () => { d.close(); fn(); };
    d.append(b);
    return b;
  }
  function rowLink(d, name, text, href) {
    const a = node("a", "", "ex-row");
    a.innerHTML = icon(name); a.append(node("span", text));
    a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer";
    d.append(a);
  }
  // A Cloud choice that cannot run yet: what is missing, and the one button that fixes it.
  function fix(code) {
    if (["login", "account", "unavailable", "cli"].includes(code)) return ["log-in", "openModels", openModels];
    if (binding.locked_at && ["model", "chooseModel", "cloudModel"].includes(code)) return ["plus", "another", fork];
    if (["model", "chooseModel", "cloudModel"].includes(code)) return ["sparkles", "models", () => $("mbOpen").click()];
    if (code === "repo") return ["git-branch", "githubAccess", () => window.JavisExecution.connect()];
    if (["unlinked", "linkToken", "linkGone", "noReport", "taskModel"].includes(code)) return ["plug", "linkStart", () => linkPanel()];
    if (code === "needs_input" && claude()) return null;
    if (["noProject", "needs_input"].includes(code)) return ["external-link", "openCodex", () => openTab(CODEX)];
    if (code === "noBranch") return ["git-branch", "branch", () => setTimeout(menu, 0)];
    if (code === "quota" && binding.locked_at) return ["plus", "another", fork];
    if (["managed", "quota", "claudeUnsure", "silent", "stopUnsure"].includes(code)) return null;
    return ["refresh-cw", "retry", check];
  }
  function openModels() {
    if (window.JavisNav?.go) window.JavisNav.go("models");
    else window.Alpine?.store("nav").go("models");
  }
  function place(group, value, name, hint, onPick) {
    const on = where() === value, b = node("button", "", "ex-place");
    b.type = "button"; b.setAttribute("role", "radio"); b.setAttribute("aria-checked", String(on));
    b.innerHTML = icon(value === "cloud" ? "cloud" : "monitor");
    const text = node("span", "", "ex-text");
    text.append(node("b", name), node("span", hint));
    b.append(text);
    b.insertAdjacentHTML("beforeend", on ? icon("check") : "<i></i>");
    b.onclick = onPick;
    group.append(b);
  }
  function choosePlace(value) {
    lastPlace(model().provider, value);
    failure = null; opened = null; cap = {};
    const done = change({...binding, target_preference: value}), open = () => $("executionDialog")?.open;
    if (value === "local") { $("executionDialog")?.close(); return; }
    dialog();  // Show the tick at once. The check below takes a second or two.
    done.then(() => {
      if (!open() || !active() || locked()) return;
      if (blocked() || handoff()) dialog();
      else $("executionDialog").close();
    });
  }
  const blocked = () => where() === "cloud" ? cap.reason || "" : "";
  function dialog() {
    if (!active() || pending) return;
    const d = shell(locked() ? t(where() === "cloud" ? "onCloud" : "onLocal") : t("where"));
    d.append(node("p", binding.full_name + (binding.base_ref ? " · " + binding.base_ref : ""), "ex-repo"));
    if (locked()) {
      if (where() === "cloud") resultPanel(d);
      d.append(node("p", t("explain")));
      if (enabled) row(d, "plus", t("another"), fork, "ex-main");
    } else {
      const group = node("div", "", "ex-group");
      group.setAttribute("role", "radiogroup"); group.setAttribute("aria-labelledby", "executionTitle");
      place(group, "local", t("localLabel"), t("localHint"), () => choosePlace("local"));
      const hint = !cloud() ? "cloudNeedsModel" : claude() ? "claudeHint" : "codexHint";
      place(group, "cloud", t("cloudLabel"), t(hint),
        () => cloud() ? choosePlace("cloud") : (d.close(), $("mbOpen").click()));
      d.append(group);
      const code = blocked();
      if (where() === "cloud" && !cap.account_ref) d.append(node("p", t("checking"), "ex-why"));
      if (code) {
        d.append(node("p", say(code), "ex-why"));
        const [name, label, fn] = fix(code) || [];
        if (fn) row(d, name, t(label), fn, "ex-main");
      } else if (where() === "cloud" && claude() && cap.account_ref) {
        if (handoff()) d.append(node("p", t("handoff"), "ex-why"));
        row(d, "plug", t(handoff() ? "linkStart" : "linkDone"), () => linkPanel(), handoff() ? "ex-main" : "ex-row");
      }
      row(d, "git-branch", t("branch"), () => setTimeout(menu, 0));
      if (!sid()) row(d, "plus", t("multi"), async () => {
        const old = binding, k = key();
        if ((await choose("")).ok && k === key()) {
          window.JavisGithubRepos.holdLocal(old);
          setTimeout(menu, 0);
        }
      });
    }
    if (!d.open) d.showModal();
  }
  async function fork() {
    const k = key(), id = window.newSid();
    try {
      await save(id, {brain: brain(), revision: 0, fork_from: sid(),
        full_name: binding.full_name, base_ref: binding.base_ref});
      if (k !== key()) return;
      await sessions().open(id, null, {empty: true});
      await refresh(true);
    } catch (e) { if (k === key()) show(e.message); }
  }
  // Linking a project: a file in the project that lets Claude report back, a task on claude.ai that Javis may start,
  // and an environment that may call Javis. Three of the steps happen on claude.ai, so each has its button to copy.
  async function linkPanel(text = "") {
    const k = key(), repo = binding.full_name, d = shell(t("linkTitle")), body = node("div", "", "ex-steps");
    d.append(node("p", repo, "ex-repo"), body);
    const api = "/github/claude-link", gone = () => body.isConnected === false || k !== key();
    const fail = (box, e) => box.replaceChildren(node("p", say(e.message)));
    // What Claude said about the link that is there now. It says "linked" as well, and a new one is what helps.
    const said = (failure || run).error, broken = ["linkToken", "linkGone", "noReport", "taskModel"].includes(said) ? said : "";
    async function act(box, url, data, method, then) {
      try {
        const response = await fetch(url, {method, headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)});
        const reply = await response.json();
        if (gone()) return;
        if (!response.ok || reply.ok === false) throw Error(reply.code || "network");
        await then(reply);
      } catch (e) { if (!gone()) fail(box, e.name === "Error" ? e : Error("network")); }
    }
    // `old`: the file is there but an earlier Javis made it, so the pull request brings it up to date.
    function fileButton(box, reply, again) {
      if (info.pull) { rowLink(box, "external-link", t("linkFilePull"), info.pull); return; }
      stepButton(box, "git-branch", info.old ? "linkFileUpdate" : "linkFileAdd", b => {
        b.disabled = true;
        return act(reply, api + "/file", {full_name: repo}, "POST", () => draw(again)).finally(() => { b.disabled = false; });
      });
    }
    let info = {};
    async function draw(again) {
      body.replaceChildren(node("p", t("checking")));
      const once = () => { if (text) stepButton(body, "external-link", "linkOnce", () => { d.close(); handOff(text); }); };
      try { info = await json(api + params({repo})); } catch (e) {
        if (gone()) return;
        fail(body, e);
        if (e.message === "network") stepButton(body, "refresh-cw", "retry", () => draw(again));
        once();
        return;
      }
      if (gone()) return;
      body.replaceChildren();
      if (broken) body.append(node("p", say(broken), "ex-why"));
      if (info.linked && info.file === "ready" && !again && !["linkToken", "linkGone"].includes(broken)) {
        const done = node("p", "", "ex-ok");
        done.innerHTML = icon("circle-check"); done.append(node("span", t("linkDone")));
        body.append(done);
        if (info.old) {
          const reply = node("div", "", "ex-why");
          fileButton(body, reply, again);
          body.append(reply);
        }
        stepButton(body, "list-checks", "linkTaskOpen", () => openTab(TASKS));
        stepButton(body, "refresh-cw", "linkAgain", () => draw(true));
        const why = node("div", "", "ex-why");
        let sure = false;
        stepButton(body, "unplug", "linkRemove", b => {
          if (!sure) {  // Chats that run there stop hearing from Claude, so one more tap.
            sure = true;
            b.innerHTML = icon("unplug"); b.append(node("span", t("linkRemoveSure")));
            return;
          }
          return act(why, api, {full_name: repo, remove: true}, "PUT", () => { d.close(); check(); });
        });
        body.append(why);
        return;
      }
      body.append(node("p", t("linkIntro")));
      const file = step("file-code", 1, "linkFileTitle", "linkFileText"), filed = node("div", "", "ex-why");
      if (info.file === "ready") {
        const ok = node("p", "", "ex-ok");
        ok.innerHTML = icon("circle-check"); ok.append(node("span", t("linkFileReady"))); file.append(ok);
        if (info.old) fileButton(file, filed, again);
      } else if (info.file === "pull") {
        rowLink(file, "external-link", t("linkFilePull"), info.pull);
        stepButton(file, "refresh-cw", "retry", () => draw(again));
      } else {
        fileButton(file, filed, again);
      }
      file.append(filed);
      const task = step("list-checks", 2, "linkTaskTitle", "linkTaskText");
      stepButton(task, "external-link", "linkTaskOpen", () => openTab(TASKS));
      copyButton(task, "linkCopyPrompt", info.prompt);
      const env = step("cloud", 3, "linkEnvTitle", "linkEnvText");
      copyButton(env, "linkCopyDomain", info.domain);
      copyButton(env, "linkCopyVars", info.variables);
      const last = step("key-round", 4, "linkKeyTitle", "linkKeyText"), reply = node("div", "", "ex-why");
      const address = field(last, "linkUrlLabel", "url"), token = field(last, "linkTokenLabel", "password");
      last.append(reply);
      stepButton(last, "plug", "linkSave", b => {
        b.disabled = true;
        return act(reply, api, {full_name: repo, address: address.value, token: token.value}, "PUT", async () => {
          token.value = "";
          d.close();
          failure = null; status = "";
          if (broken) Object.assign(run, {error: "", status: ""});
          render();
          await check();
        }).finally(() => { b.disabled = false; });
      }, "ex-main");
      once();
    }
    function step(name, number, title, hint) {
      const box = node("section", "", "ex-step"), head = node("h3");
      head.innerHTML = icon(name); head.append(node("span", number + ". " + t(title)));
      box.append(head, node("p", t(hint)));
      body.append(box);
      return box;
    }
    if (!d.open) d.showModal();
    await draw(false);
  }
  function stepButton(box, name, label, fn, cls = "ex-row") {
    const b = node("button", "", cls);
    b.type = "button"; b.innerHTML = icon(name); b.append(node("span", t(label)));
    b.onclick = () => fn(b);
    box.append(b);
    return b;
  }
  function copyButton(box, label, value) {
    const b = stepButton(box, "copy", label, async () => {
      const ok = await window.JavisActs.copy(value);
      b.innerHTML = icon(ok ? "check" : "x"); b.append(node("span", t(ok ? "copied" : "copyFailed")));
      setTimeout(() => { b.innerHTML = icon("copy"); b.append(node("span", t(label))); }, 2000);
    });
  }
  function field(box, label, type) {
    const wrap = node("label", "", "ex-field"), input = node("input");
    input.type = type; input.autocomplete = "off"; input.spellcheck = false;
    wrap.append(node("span", t(label)), input);
    box.append(wrap);
    return input;
  }
  // Without a link, a message can still go to claude.ai/code with the project and the text filled in (documented link: code.claude.com/docs/en/web-quickstart, "Pre-fill sessions"). The draft
  // stays here until the owner clears it, because this page cannot see whether it was sent there.
  function handoffUrl(text) {
    const other = binding.base_ref && cap.default_branch && binding.base_ref !== cap.default_branch;
    const prompt = other ? t("onBranch", {branch: binding.base_ref}) + "\n\n" + text : text;
    const address = values => "https://claude.ai/code" + params(values).replace(/\+/g, "%20");
    const url = address({repositories: binding.full_name, prompt});
    return url.length <= LONG_LINK ? {url} : {url: address({repositories: binding.full_name}), copy: prompt};
  }
  function openTab(url) {
    const a = node("a");
    a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
    document.body.append(a); a.click(); a.remove();
  }
  function handOff(text) {
    const {url, copy} = handoffUrl(text);
    const mine = opened = {key: key(), url, note: copy ? "opened_long" : "opened"};
    // Copy before the new tab takes the focus: a page without focus may not write to the clipboard.
    if (copy) navigator.clipboard?.writeText(copy).then(() => { mine.note = "opened_copied"; render(); }, () => {});
    openTab(url);
    status = ""; render();
  }
  // A message sent while a turn runs. It also stays in this tab's storage, because a phone may reload the page.
  const waiting = new Map(), WAITING = "javis.execution.waiting.";
  const short = text => text.replace(/\s+/g, " ").slice(0, 60) + (text.length > 60 ? "…" : "");
  function storeWaiting(id, text) {
    try {
      if (text) sessionStorage.setItem(WAITING + id, text);
      else sessionStorage.removeItem(WAITING + id);
    } catch (_) {}
  }
  function forgetWaiting(id) { waiting.delete(id); storeWaiting(id, ""); }
  /** After a reload nobody waits to send it any more, so it goes back into the box. */
  function bringBack() {
    if (waiting.has(sid())) return;
    let text = "";
    try { text = sessionStorage.getItem(WAITING + sid()) || ""; } catch (_) {}
    const input = $("chatInput");
    if (!text || !input) return;
    storeWaiting(sid(), "");
    input.value = text + (input.value ? "\n" + input.value : ""); input.dispatchEvent(new Event("input", {bubbles: true}));
  }
  const inFlight = () => run.run_id && ["preparing", "submitted", "running"].includes(run.status);
  function restoreWaiting() {
    for (const [id, entry] of waiting) {
      forgetWaiting(id);
      entry.callback(entry.text, false);
    }
  }
  function enqueue(text, refusal, callback) {
    if (!active() || !binding.locked_at || where() !== "cloud") return false;
    // Refused now, while the text is still in the box, and not when its turn comes.
    if (carriesSecret(text)) refusal = "sensitive";
    if (refusal || waiting.has(sid())) { show(refusal || "waiting"); return true; }
    if (!inFlight()) { show("running"); return true; }
    status = "";  // The refusal note belongs to the earlier message.
    waiting.set(sid(), {text, callback, revision: binding.revision, runId: run.run_id, stopping: run.stopping});
    storeWaiting(sid(), text);
    $("chatInput").value = ""; $("chatInput").dispatchEvent(new Event("input", {bubbles:true}));
    render(); return true;
  }
  async function done(id) {
    if (id === sid()) {
      status = "";  // Whatever it said belonged to the turn that is over.
      await release(id, "", true);
    }
    const entry = waiting.get(id);
    if (!entry) return;
    forgetWaiting(id);
    const ok = id === sid() && entry.runId === run.run_id && binding.revision === entry.revision && binding.locked_at &&
      (["completed","queued"].includes(run.status) || entry.stopping && run.status === "canceled");
    render();
    entry.callback(entry.text, ok);
  }
  // The plain cases of secret_redact.carries_secret on the server, which has the last word: a value next to a secret's
  // name, or a known key format. "token: how do I renew it" is only a sentence.
  function carriesSecret(text) {
    if (/\b(?:sk-|ghp_|gho_|github_pat_|glpat-|xai-|gsk_|[sr]k_(?:live|test)_)[a-z0-9_-]{10,}/i.test(text)) return true;
    const near = /(token|secret|password|passwd|api_?key|access_?key|private_?key|cookie|authorization)["']?(\s*[:=]\s*)(["'`]?)([^\s"'`=<>{}()[\];,][^\s"'`<>{}()[\];,]*)(?=(\{\w+\}|[([]?))/gi;
    for (const found of text.matchAll(near)) {
      const [, name, sign, quote, value, call] = found;
      const own = /\w*$/.exec(text.slice(Math.max(0, found.index - 60), found.index + name.length))[0];
      if (/^[([]/.test(call) || call && value === "$" || value === own || /^(?:\$\w+|\?|%s|:\w+|none|null|undefined|true|false|[a-z_$][\w$]*(?:\.[a-z_$][\w$]*)+)$/i.test(value) || /^\d+$/.test(value) && !/^(?:pass|secret)/i.test(name)) continue;
      if (sign === "=" || quote && sign.includes("=") || value.length > 5 && /\d|[!@#$%^&*?+~]\w/.test(value)) return true;
    }
    return false;
  }
  function beforeSend(refusal, running, text) {
    if (editing || (loading && enabled && (active() || project()))) return false;
    if (!active()) return null;
    if (!binding.locked_at && window.JavisPinnedFolder?.current()) { show("folder"); return false; }
    if (pending) { show("sending"); return false; }
    // A turn on this machine takes more text while it works (app.js guiBoSung), as in a chat without a project.
    if (running && binding.locked_at && where() === "local") { status = ""; render(); return null; }
    if (running) { show(binding.locked_at ? "running" : "sending"); return false; }
    failure = null; status = "";
    if (where() === "cloud" && carriesSecret(text)) { show("sensitive"); return false; }
    if (where() === "cloud" && refusal) { show(refusal); return false; }
    if (!binding.locked_at && (!enabled || !cap.account_ref ||
        (where() === "cloud" ? cap.reason : !cap.local))) {
      // A check that failed is made again, not only waited for.
      const lost = retry > 0, k = key();
      if (cap.account_ref) render();
      else check().then(() => {
        if (lost && k === key() && active() && cap.account_ref && !reason()) show("back");
      });
      if (blocked()) dialog();
      return false;
    }
    if (!binding.locked_at && where() === "cloud" && handoff()) { linkPanel(text); return false; }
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
      if (k === key() && !request.revision && request.effective_target === "cloud") {
        keepRejected({request});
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
    if (status === "sending") status = "";
    return refresh(true, completed ? id : "").then(() => { if (code && id === sid()) show(code); });
  }
  function guard() {
    if (!locked()) return false;
    dialog(); return true;
  }
  // Stop was pressed. The chat shows the turn as over at once; the Cloud needs a moment to end it.
  const stopping = () => active() && where() === "cloud" && inFlight() && !!run.stopping;
  function stopped() {
    // The message had not been confirmed yet, and app.js has just taken it out of its queue: no answer frees the chat.
    if (pending) release(sid(), "");
    if (!active() || where() !== "cloud" || !canStop || !inFlight()) return;
    run.stopping = true; render();
  }
  window.JavisExecution = { stopping, stopped, skipped: () => context === key() && binding.skipped, reconnect: () => refresh(true), active, enqueue, done, remote: () => active() && where() === "cloud",
    unstoppable: () => active() && where() === "cloud" && !canStop, locked, guard, dialog, release,
    check: () => {
      // The model bar calls this at every redraw. Only another model makes the last failure pointless.
      if (failure && failedModel !== modelKey()) failure = null;
      return check();
    },
    beforeSend, claim, render, choose,
    branch: ref => {
      return change({...binding, base_ref: ref});
    }, pick: () => active() ? binding : null,
    enabled: () => enabled, provider: p => enabled && providers.includes(p),
    connect: () => { returning = key(); window.JavisGithubRepos.connect(); },
    event: frame => {
      if (frame.session_id === sid() && active()) {
        consume(frame.event);
        if (status === "network") status = "";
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
      providers = info.providers || []; modes = info.modes || {}; defaults = info.cloud_defaults || []; enabled = !!info.picker;
      await refresh(true);
    } catch (_) { render(); }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
