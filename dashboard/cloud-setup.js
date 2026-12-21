// Dedicated Cloud connection check. Keep links and replies out of the chat and storage.
(function () {
  "use strict";
  const t = key => window.t(`execution.${key}`);
  const button = (text, fn, primary = false) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = text; b.onclick = fn;
    if (primary) b.className = "cloud-primary";
    return b;
  };
  const element = (tag, text) => {
    const node = document.createElement(tag); node.textContent = text; return node;
  };
  function open({scope, storageKey, ticket, current, apply}) {
    document.getElementById("cloudSetup")?.close();
    const claude = scope.provider === "anthropic-cli";
    const name = claude ? "Claude Code" : "Codex";
    const d = document.createElement("dialog");
    d.id = "cloudSetup"; d.setAttribute("aria-labelledby", "cloudSetupTitle");
    const title = element("h2", t("setup") + " · " + name);
    title.id = "cloudSetupTitle";
    const close = button(t("close"), () => d.close());
    const summary = element("p", [scope.repo, scope.branch, scope.model].filter(Boolean).join(" · "));
    const area = document.createElement("div");
    area.setAttribute("aria-live", "polite");
    d.append(title, summary, area, close);
    document.body.append(d);
    d.onclose = () => d.remove();
    d.showModal();
    const key = storageKey + JSON.stringify(scope);
    try { ticket = sessionStorage.getItem(key) || ticket; } catch (_) {}
    let revision = "", sessionLink = "", busy = false;
    function renew() {
      ticket = Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2,"0")).join("");
      try { sessionStorage.setItem(key, ticket); } catch (_) {}
    }
    if (!ticket) renew();
    function link(session = false) {
      const a = element("a", claude ? t("openClaude") : t("openCodex"));
      a.href = claude ? "https://claude.ai/code" : "https://chatgpt.com/codex/cloud/settings/general";
      if (session && sessionLink) { a.href = sessionLink; a.textContent = t("open"); }
      a.target = "_blank"; a.rel = "noopener noreferrer";
      return a;
    }
    function input(label) {
      const wrapper = element("label", t(label)), field = document.createElement("input");
      field.autocomplete = "off"; field.spellcheck = false; field.maxLength = 512;
      field.autocapitalize = "none"; wrapper.append(field); area.append(wrapper);
      return field;
    }
    function finish(id) {
      if (!current()) return d.close();
      d.close();
      try { sessionStorage.removeItem(key); } catch (_) {}
      apply(id);
    }
    function screen(state, error = "") {
      area.replaceChildren();
      if (error) area.append(element("p", t(error)));
      if (state === "available") {
        area.append(element("strong", t("accountsReady")));
        let field;
        if (claude) {
          area.append(element("p", t("newClaude")), link());
          field = input("pasteLink");
        }
        area.append(element("p", t(claude ? "testClaude" : "testCodex")));
        const start = button(t("connectCloud"), () => request("start", {allow:true, link:field?.value.trim() || ""}), true);
        if (field) {
          start.disabled = true;
          field.oninput = () => { start.disabled = !field.value.trim(); };
        }
        area.append(start);
      } else if (state === "waiting") {
        area.append(element("p", t("readReply")), link(true));
        const field = input("pasteReply");
        const confirm = button(t("confirmCloud"), () => request("confirm", {reply:field.value.trim()}), true);
        confirm.disabled = true;
        field.oninput = () => { confirm.disabled = !field.value.trim(); };
        area.append(confirm, button(t("discard"), () => request("forget")));
      } else if (state === "ready") {
        area.append(element("strong", t("connected")), button(t("useCloud"), () => finish(ticket), true),
          button(t("discard"), () => request("forget")));
      } else if (state === "running") {
        area.append(element("p", t("stillRunning")), button(t("retry"), () => request("check")));
      } else {
        if (["login","account","unavailable","cli","chooseModel","model"].includes(error)) {
          area.append(button(t("openModels"), () => {
            d.close();
            if (error === "chooseModel" || error === "model") setTimeout(() => window.JavisModelBar?.open(), 0);
            else if (window.JavisNav?.go) window.JavisNav.go("models");
            else window.Alpine?.store("nav").go("models");
          }, true));
        } else if (error === "repo") {
          area.append(button(t("githubAccess"), () => { d.close(); window.JavisExecution.connect(); }, true));
        } else if (error !== "managed") area.append(link());
        if (["locked","setupExpired","unknown","stale","providerCheck","wrongCheckout","sessionUsed"].includes(error)) {
          area.append(button(t("startOver"), () => { renew(); request("check"); }));
        } else area.append(button(t("retry"), () => request("check")));
      }
    }
    async function request(action, extra = {}) {
      if (busy || !current()) { if (!current()) d.close(); return; }
      busy = true;
      area.replaceChildren(element("p", t(action === "start" ? "testing" : "checking")));
      try {
        const response = await fetch("/github/execution/setup", {method:"POST",
          headers:{"Content-Type":"application/json"}, body:JSON.stringify({...scope, action, ticket, revision, ...extra})});
        const data = await response.json();
        if (!current() || !d.open) return d.close();
        if (!response.ok || !data.ok) throw Error(data.code || "network");
        if (data.state === "waiting" && /^https:\/\/claude\.ai\/code\/(?:session|cse)_[a-zA-Z0-9_-]+\/?$/.test(extra.link)) {
          sessionLink = extra.link;
        }
        if (data.revision) revision = data.revision;
        if (data.state === "off") return finish("");
        if (data.state === "ready" && action !== "check") return finish(ticket);
        if (data.state === "unknown") return screen("error", "unknown");
        screen(data.state);
      } catch (e) {
        if (!d.open || !current()) return d.close();
        const code = /^[a-zA-Z_]+$/.test(e.message) ? e.message : "network";
        screen(code === "wrongReply" ? "waiting" : code === "badLink" ? "available" : "error", code);
      } finally { busy = false; }
    }
    request("check");
  }
  window.JavisCloudSetup = {open};
})();
