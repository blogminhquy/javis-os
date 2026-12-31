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
  // Codex exec returns a thread UUID. It is not a web task ID. Use the same link as Codex CLI's /app.
  const threadId = () => !claude() && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(run.remote_id)
    ? run.remote_id : "";
  function sessionLink() {
    if (claude()) return run.url || "";
    if (run.url?.startsWith(CODEX + "/") && run.url.length > CODEX.length + 1) return run.url;
    const id = threadId();
    return id ? "codex://threads/" + id : "";
  }
  // States and problems whose text names the provider. Codex has the plain key.
  const CLAUDE = ["stopUnsure", "needs_input", "login", "cli", "notStarted", "unconfirmed", "noBranch"];
  const claude = () => (binding.locked_at ? binding.provider : model().provider) === "anthropic-cli";
  // Codes that mean nothing to the owner, and the text that fits them.
  const PLAIN = {fields: "failed", preference: "stale", request: "failed", sessionUsed: "unverified",
    preparing: "running", submitted: "running"};
  function say(code) {
    const key = claude() && CLAUDE.includes(code) ? "claude_" + code : code;
    return t(PLAIN[key] || key);
  }
  const CLAUDE_CODE = "https://claude.ai/code";
  // Where a project is opened to Claude, when Claude did not name a page for the project itself.
  const CLAUDE_GITHUB = "https://claude.ai/customize/connectors";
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
  let failure = null, failedModel = "", canStop = false, oldCodex = false, retry = 0;
  let partner = false, gate = false, enabled = false, providers = [], binding = {}, cap = {}, run = {}, context = "", epoch = 0;
  let defaults = [];
  let editing = false, pending = false, loading = false, status = "", saving = Promise.resolve(), returning = "";
  const active = () => context === key() && !!binding.full_name;
  const locked = () => active() && !!(binding.locked_at || pending);
  const cloud = () => providers.includes(model().provider);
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
  async function json(url, data, method = "PUT", signal) {
    let response, body;
    try {
      const sent = data && JSON.stringify(data);  // A small one gets there also when the page is closed right away.
      response = await fetch(url, data ? {method, headers: {"Content-Type": "application/json"}, body: sent, signal,
        keepalive: sent.length < 20000} : {});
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
      cap = info; providers = info.providers; defaults = info.cloud_defaults || []; enabled = info.picker;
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
    // The next turn goes on in the same session, as cloud_store.accept has it.
    const {url, remote_id, branch, head_sha, pr, ci} = run;
    run = {run_id: id, url, remote_id, branch, head_sha, pr, ci};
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
      const {status, error = "", detail = "", stopping = false, recovering = false, queued = false} = e.payload;
      Object.assign(run, {status, error, detail, stopping, recovering, queued});
    }
    if (e.type === "thread" && e.payload.remote_id) run.remote_id = e.payload.remote_id;
    if (e.payload.url) run.url = e.payload.url;  // The session has just been opened.
    if (e.type === "github") Object.assign(run, e.payload);
  }
  async function refresh(force) {
    const k = key();
    if (k === context && (!force || pending)) return;
    if (k !== context) {
      previousRuns.clear();
      cursor = ""; last = 0;
      context = k; ++epoch; partner = false; binding = {}; cap = {}; run = {}; status = ""; pending = false; retry = 0;
      editing = false; failure = null; canStop = false;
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
        binding = rejectedDraft()?.request || state.binding; gate = !!state.gate; partner = !!state.partner;
        oldCodex = state.effort === false;
        if (canStop !== !!state.stop) { canStop = !!state.stop; window.JavisSyncActiveUI?.(); }
        // A project group offers its repository before anything is saved: apply the last choice there too.
        if (binding.full_name && !binding.revision && !rejectedDraft()) binding.target_preference = preference();
        if (status === "checking") status = "";
        if ((state.run.run_id || "") !== cursor) switchRun(state.run.run_id || "");
        if (last <= (state.run.last_seq || 0)) {
          // The reason text and these states arrive with events only, so keep them when the same turn is read again.
          const {detail = "", recovering, queued} = run.run_id === state.run.run_id ? run : {};
          // Whether it is stopping is asked from the server: a Stop pressed on a dead connection never got there.
          run = {...state.run, detail, stopping: !!state.stopping, recovering, queued};
          const missed = (state.events || []).filter(e => e.seq > last);
          missed.forEach(consume);
          if (missed.some(e => e.type === "github")) window.JavisGithubRepos?.decorate?.();
          Object.assign(run, {status: state.run.status, error: state.run.error || ""});
          // The steps this page did not see: it was closed, or the phone had switched apps.
          if (inFlight() && !run.stopping) window.JavisCloudSteps?.(sid(), missed.map(e =>
            ({...e.payload, type: e.type, cloud_run: e.run_id, cloud_seq: e.seq})));
          // The first Cloud turn never started, so the chat is free again. Keep saying why until the next choice.
          failure = !binding.locked_at && where() === "cloud" && run.status === "failed" ? run : null;
          failedModel = modelKey();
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
        if (binding.locked_at && where() === "cloud") resend();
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
      if (key() !== k || next !== binding) return false;
      await check();
      if (key() !== k || next !== binding) return false;
      if (id) {
        const result = await save(id, snapshot());
        if (k !== key()) return false;
        keepRejected(null);
        if (next !== binding) {
          // A second tap during the PUT must save the newer choice against the returned revision.
          binding.revision = result.revision;
          return false;
        }
        binding = result;
      }
      render(); repaint(); return true;
    }).catch(async e => { refused = e.message; if (k === key()) { await refresh(true); show(e.message); } return false; })
      .finally(() => { if (k === key() && saving === operation) { editing = false; render(); } });
    const operation = saving;
    return saving.then(ok => ({ok, error: ok ? "" : refused ? say(refused) : t("stale")}));
  }
  function choose(name, ref) {
    const next = select(binding, name, ref, preference());
    if (!name && project()) next.skipped = binding.inherited || binding.full_name;
    if (name && binding.inherited) next.inherited = binding.inherited;
    return change(next);
  }
  // The line under the composer speaks only when something is wrong or the owner has to do something. That a turn runs
  // is on the screen already, and where the chat runs is on the button beside the project name.
  function reason() {
    if (status) return status;
    if (!enabled && !binding.locked_at) return "disabled";
    if (binding.locked_at) {
      if (where() !== "cloud") return "";
      if (binding.provider === "anthropic-cli" && run.status === "unknown" && !run.error) return "look";
      if (run.error && ["failed", "unknown"].includes(run.status)) return run.error;
      if (run.status === "queued") return "ack";
      if (inFlight()) return !run.stopping && ["recovering", "queued"].find(k => run[k]) || "";
      return ["completed", "canceled"].includes(run.status) ? "" : run.status || "";
    }
    if (failure) return failure.error || "failed";
    if (!cap.account_ref) return "checking";
    if (where() === "cloud") return cap.reason || "";
    return cap.local ? "" : "unavailable";
  }
  function noteButton(note, key, fn) {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = t(key); b.onclick = () => fn();
    note.append(" ", b); note.hidden = false;
  }
  function render() {
    const note = $("executionNote");
    if (!note) return;
    const chip = $("ghChip");
    $("executionPlace")?.remove();
    let page = "";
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
      page = binding.locked_at && where() === "cloud" && sessionLink();
    }
    // Every step of a turn comes by here, so the link stays as it is, and with it the focus of a keyboard.
    let a = $("executionOpen");
    if (!page || a && a.parentNode !== chip) { a?.remove(); a = null; }
    if (page) {
      if (!a) {
        a = document.createElement("a");
        a.id = "executionOpen"; a.rel = "noopener noreferrer";
        a.innerHTML = window.ic?.("external-link") || "";
        a.onclick = e => e.stopPropagation();  // The tray opens the dialog.
        chip.append(a);
      }
      const desktop = page.startsWith("codex://");
      a.target = desktop ? "_self" : "_blank";
      a.href = page;
      a.title = t(claude() ? "openClaude" : desktop ? "openCodexApp" : "openChatgpt");
      a.setAttribute("aria-label", a.title);
    }
    const code = active() ? reason() : "", why = failure || run;
    note.textContent = code ? say(code) : "";
    note.hidden = !code;
    note.classList?.toggle("is-warn", !!code && (code === cap.reason || !!failure || code === run.error));
    if (active() && why.detail && (code === "failed" || ["quota", "hookBlocked"].includes(code) && code === why.error)) note.append(" " + (code === "hookBlocked" ? "“" + why.detail + "”" : why.detail));
    const known = active() && !editing && (failure ? failure.error : where() === "cloud" && (binding.locked_at ? ["failed", "needs_input"].includes(code) || code === run.error ? code : "" : cap.reason));
    const [, name, fn] = known && fix(known, why.detail) || [];
    if (fn && name !== "retry") noteButton(note, name, fn);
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
      const act = (name, label, what) => row(d, name, t(label), async () => {
        if (key() !== k || rid !== run.run_id) return;
        status = "";
        try {
          const resp = await fetch(endpoint(id) + "/result", {method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({brain: brain(), run_id: rid, branch: run.branch, sha: run.head_sha, [what]: true})});
          const result = await resp.json();
          if (k !== key() || rid !== run.run_id) return;
          if (!result.ok) { show(result.code || "repo"); return; }
          Object.assign(run, result); window.JavisGithubRepos?.decorate?.(); render(); dialog();
        } catch (_) { if (k === key()) show("network"); }
      });
      if (!run.pr && enabled) act("git-branch", "draftPR", "create");
      if (run.pr && enabled && ["green", "no_ci", "none"].includes(run.ci || "none")) act("git-merge", "mergePR", "merge");
    }
    const thread = threadId();
    if (thread && sessionLink().startsWith("codex://")) {
      d.append(node("p", t("codexAppHint")));
      const copy = node("button", "", "ex-row");
      copy.type = "button";
      copy.innerHTML = icon("copy");
      const label = node("span", t("copyThread"));
      copy.append(label);
      copy.onclick = async () => {
        label.textContent = await window.JavisActs?.copy(thread) ? window.t("common.copied") : thread;
      };
      d.append(copy);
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
  function fix(code, detail) {
    if (["login", "account", "unavailable", "cli", "claudeTool"].includes(code)) return ["log-in", "openModels", openModels];
    if (binding.locked_at && ["model", "chooseModel", "cloudModel"].includes(code)) return ["plus", "another", fork];
    if (["model", "chooseModel", "cloudModel"].includes(code)) return ["sparkles", "models", () => $("mbOpen").click()];
    if (code === "repo") return ["git-branch", "githubAccess", () => window.JavisExecution.connect()];
    if (code === "claudeRepo") return ["git-branch", "claudeRepoOpen",
      () => openTab(String(detail || "").startsWith("https://claude.ai/") ? detail : CLAUDE_GITHUB)];
    if (code === "claudeSetup") return ["external-link", "claudeSetupOpen", () => openTab(CLAUDE_CODE)];
    if (code === "needs_input") {
      const link = sessionLink();
      return claude() || !link ? null : ["external-link", "openCodex", () => openTab(link)];
    }
    if (code === "noProject") return ["external-link", "openCodex", () => openTab(CODEX)];
    if (code === "noBranch") return ["git-branch", "branch", () => setTimeout(menu, 0)];
    if (["quota", "hookBlocked"].includes(code) && binding.locked_at) return ["plus", "another", fork];
    if (["managed", "quota", "claudeUnsure", "claudeLimit", "silent", "stopUnsure"].includes(code)) return null;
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
    failure = null; cap = {};
    const done = change({...binding, target_preference: value}), open = () => $("executionDialog")?.open;
    if (value === "local") { $("executionDialog")?.close(); return; }
    dialog();  // Show the tick at once. The check below takes a second or two.
    done.then(({ok}) => {
      if (!ok || where() !== value) return;
      if (!open() || !active() || locked()) return;
      if (blocked()) dialog();
      else $("executionDialog").close();
    });
  }
  const blocked = () => where() === "cloud" ? cap.reason || "" : "";
  function dialog() {
    if (!active() || pending) return;
    const d = shell(locked() ? t(where() === "cloud" ? "onCloud" : "onLocal") : t("where"));
    d.append(node("p", binding.full_name + (binding.base_ref ? " · " + binding.base_ref : ""), "ex-repo"));
    if (oldCodex && !claude() && where() === "cloud") d.append(node("p", t("noEffort"), "ex-why"));
    if (locked()) {
      if (where() === "cloud") resultPanel(d);
      d.append(node("p", t("explain")));
      if (enabled && where() === "cloud") row(d, "monitor", t("newLocal"), () => fork(true), "ex-main");
      if (enabled) row(d, "plus", t("another"), fork, where() === "cloud" ? "ex-row" : "ex-main");
    } else {
      const group = node("div", "", "ex-group");
      group.setAttribute("role", "radiogroup"); group.setAttribute("aria-labelledby", "executionTitle");
      place(group, "local", t("localLabel"), t("localHint"), () => choosePlace("local"));
      const hint = !cloud() ? "cloudNeedsModel" : claude() ? "claudeHint" : "codexHint";
      place(group, "cloud", t("cloudLabel"), t(hint),
        () => cloud() ? choosePlace("cloud") : (d.close(), $("mbOpen").click()));
      d.append(group);
      if (partner && cloud()) d.append(node("p", t("partnerSharing")));
      const code = blocked();
      if (where() === "cloud" && !cap.account_ref) d.append(node("p", t("checking"), "ex-why"));
      if (code) {
        d.append(node("p", say(code), "ex-why"));
        const [name, label, fn] = fix(code) || [];
        if (fn) row(d, name, t(label), fn, "ex-main");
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
  async function fork(local = false) {
    const k = key(), id = window.newSid();
    try {
      await save(id, {brain: brain(), revision: 0, fork_from: sid(), ...(local ? {target_preference: "local"} : {}),
        full_name: binding.full_name, base_ref: binding.base_ref});
      if (k !== key()) return;
      await sessions().open(id, null, {empty: true});
      await refresh(true);
    } catch (e) { if (k === key()) show(e.message); }
  }
  function openTab(url) {
    const a = node("a");
    a.href = url; a.target = url.startsWith("codex://") ? "_self" : "_blank"; a.rel = "noopener noreferrer";
    document.body.append(a); a.click(); a.remove();
  }
  const inFlight = () => run.run_id && ["preparing", "submitted", "running"].includes(run.status);
  // What is on its way to the server, also over a reload: a phone may close the page while the network is slow.
  const OUTBOX = "javis.execution.outbox.", posted = new Set(), lines = new Map();
  function outbox(id, change) {
    try {
      const list = JSON.parse(sessionStorage.getItem(OUTBOX + id) || "[]");
      if (!change) return list;
      const next = change(list);
      if (next.length) sessionStorage.setItem(OUTBOX + id, JSON.stringify(next));
      else sessionStorage.removeItem(OUTBOX + id);
    } catch (_) {}
    return [];
  }
  const forget = (id, gone) => outbox(id, list => list.filter(e => !gone.includes(e.client_id)));
  /** One after the other in each chat, also when the images of the first are still being made smaller (`shrink`). The
   * server knows a message by its ID, so asking again is safe, and nobody can tell whether the last try got there. So
   * this goes on until there is a reply. */
  function post(id, {files, code, ...entry}, shrink) {
    posted.add(entry.client_id);
    const line = (lines.get(id) || Promise.resolve()).catch(() => {}).then(async () => {
      let uploads = shrink ? null : files.map(f => f.name);
      for (let wait = 1500, n = 1; ; wait = Math.min(wait * 2, 60000), n++) {
        try {
          uploads ||= await shrink();
          const reply = await json(endpoint(id) + "/more", {...entry, uploads}, "POST", AbortSignal.timeout?.(30000));
          forget(id, [entry.client_id]);
          return reply;
        } catch (e) { if (e.message !== "network") throw e; }
        if (n === 3 && id === sid()) show("offline");
        await new Promise(resolve => { setTimeout(resolve, wait); window.addEventListener("online", resolve, {once: true}); });
      }
    }).finally(() => { if (status === "offline") { status = ""; render(); } });
    lines.set(id, line);
    return line;
  }
  /** What was refused goes back into the box, when its chat is open. */
  function handBack(id) {
    const list = outbox(id).filter(e => e.code), input = $("chatInput");
    if (id !== sid() || !input) return;
    try {  // Kept by the version before 2026-12-28, which sent it only after the turn.
      const old = "javis.execution.waiting." + id, message = sessionStorage.getItem(old);
      sessionStorage.removeItem(old);
      if (message) list.push({message, files: []});
    } catch (_) {}
    if (!list.length) return;
    forget(id, list.map(e => e.client_id));
    input.value = [...list.map(e => e.message), input.value].filter(Boolean).join("\n");
    list.forEach(e => e.files.forEach(f => window.JavisAttach?.addBrainFile(f)));
    input.dispatchEvent(new Event("input", {bubbles: true}));
    const {code} = list.at(-1);
    if (code) show(code);
  }
  /** After a reload: what had not arrived goes out again. */
  function resend() {
    const id = sid(), jobs = outbox(id).filter(e => !e.code && !posted.has(e.client_id)).map(entry => post(id, entry).catch(
      error => outbox(id, list => list.map(e => e.client_id === entry.client_id ? {...e, code: error.message} : e))));
    handBack(id);
    if (jobs.length) Promise.all(jobs).then(() => {
      handBack(id);
      if (id === sid()) window.JavisSessions?.open(id);  // Drawn from the server: what arrived, and what did not.
    });
  }
  /** A message for the turn that runs (app.js guiBoSung): the server hands it to Claude, or runs it right after
   * (cloud_extras.py). Returns what sends it, false when it cannot go (the line says why), null when no Cloud turn is meant. */
  function more(refusal, text, turn) {
    // Opened a moment ago: where it runs is not here yet, only that a Cloud turn does (app.js, `hello`).
    if (loading && !binding.revision && turn?.running && "cloudStep" in turn) { show("checking"); return false; }
    if (!active() || !(turn?.running || stopping()) || !binding.locked_at || where() !== "cloud" || pending) return null;
    status = "";
    if (carriesSecret(text)) refusal = "sensitive";  // While the text is still in the box.
    if (refusal) { show(refusal); return false; }
    render();
    const id = sid(), to = brain(), images = binding.provider === "anthropic-cli";
    return (message, atts, client_id) => {
      const entry = {brain: to, message, client_id, files: atts.map(({name, kind, url, path}) => ({name, kind, url, path}))};
      outbox(id, list => [...list, entry]);
      return post(id, entry, atts.length && images && (() => window.JavisUpload.fit(atts, to)))
        .then(reply => ({...reply, session_id: id, client_ids: [client_id]}), error => { forget(id, [client_id]); throw error; });
    };
  }
  /** These messages get a turn of their own, so they go below the answer they waited behind, as after a reload. */
  function below({session_id, ids = [], client_ids = []}, notes, add, convo, save) {
    if (session_id !== sid() || !client_ids.length) return;
    const plain = text => String(text || "").replace(/\s+/g, " ").trim();
    client_ids.forEach((client, n) => {
      const note = [ids.length === client_ids.length && notes["s" + ids[n]], notes[client]].find(el => el?.isConnected);
      if (!note) return;
      add(note.parentNode);
      let at = convo.length;
      while (--at >= 0 && !(convo[at].role === "user" && plain(convo[at].text) === plain(note.parentNode.dataset.text)));
      if (at >= 0) convo.push(convo.splice(at, 1)[0]);
    });
    const busy = document.querySelector("#chatArea .msg-activity");
    if (busy) add(busy);
    save();
  }
  async function done(id) {
    if (id !== sid()) return;
    status = "";  // Whatever it said belonged to the turn that is over.
    await release(id, "");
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
  function release(id, code) {
    if (id !== sid()) return;
    pending = false;
    if (status === "sending") status = "";
    return refresh(true).then(() => { if (code && id === sid()) show(code); });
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
  window.JavisExecution = { stopping, stopped, skipped: () => context === key() && binding.skipped, reconnect: () => refresh(true), active, more, below, done, remote: () => active() && where() === "cloud",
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
        if (frame.event?.type === "github") window.JavisGithubRepos?.decorate?.();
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
    // The project and the model are fixed after the first message. In Cloud the effort is not.
    const fixed = "#mbOpen,#mbPop .mb-item" + (active() && where() === "cloud" ? "" : ",#effBtn");
    if (e.target.closest(fixed) && guard()) {
      e.preventDefault(); e.stopImmediatePropagation();
    }
  }, true);
  async function init() {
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
