/* First-run dashboard. Only an unfinished setup can resume after the account is created.

   Order since 2026-12-14: 1 profile (language, timezone, names), 2 account, 3 AI, 4 finish. The language comes first so
   the account step and the help for the activation code read in it. Before the account exists nothing can be saved on a
   public server, so step 1 stays in the page and goes with the account form (profile()); after that it saves itself. */
(() => {
  "use strict";
  const root = document.getElementById("setupWizard");
  const el = id => document.getElementById("wz" + id);
  const pages = [...root.querySelectorAll("section")];
  const choices = [...root.querySelectorAll(".pick")];
  const dialog = root.querySelector("dialog");
  const t = key => window.t(`setup.${key}`);
  const background = [];
  const ACCOUNT = 2;
  let step, provider, configured, status, saving = false, profileSkipped = false;
  // The account exists (signed in, or the wizard resumed after it): its step is behind and cannot be opened again.
  const accountMade = () => !!status && !status.needs_setup;

  function renderGreeting() {
    const [first, second, last] = t("hello" + step).split("|");
    const line = document.createElement("span");
    const accent = document.createElement("em");
    accent.textContent = last || "";
    line.append(second || "", accent);
    el("Greeting").replaceChildren(first, line);
  }

  function show(next) {
    step = next;
    renderGreeting();
    pages.forEach((page, i) => { page.hidden = i + 1 !== next; });
    root.querySelectorAll(".steps li").forEach((item, i) => {
      const button = item.querySelector("button");
      item.className = i + 1 < step ? "past" : i + 1 === step ? "now" : "";
      button.disabled = i + 1 >= step || (i + 1 === ACCOUNT && accountMade());
      if (i + 1 === step) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
      button.querySelector("b").innerHTML = i + 1 < step ? ic("check", { size: "15px" }) : String(i + 1);
    });
    if (step === 4) {
      el("Who").textContent = status.username;
      el("Name").textContent = el("Assistant").value.trim() || "Javis";
      const zone = el("Tz").selectedOptions[0];
      el("Prefs").textContent = [el("Nick").value.trim(), el("Lang").selectedOptions[0].textContent,
        zone && zone.textContent].filter(Boolean).join(" · ");
      const choice = choices.find(c => c.dataset.provider === configured);
      el("AIStatus").textContent = configured === "openrouter" ? "OpenRouter · " + t("key_saved")
        : choice ? choice.querySelector("strong").textContent : t("no_ai");
      el("Protection").textContent = t(status.totp_enabled ? "protected" : "recommend");
      el("Security").hidden = status.totp_enabled;
    }
    root.scrollTop = 0;
    if (!saving) pages[next - 1].querySelector("h1").focus({ preventScroll: true });
  }

  async function open(info) {
    if (root.classList.contains("open")) return;
    status = info;
    root.querySelector(".scene").src = root.querySelector(".scene").dataset.src;
    el("TokenWrap").hidden = el("Remote").hidden = !info.activation_required;
    el("Token").required = !!info.activation_required;
    el("Local").hidden = !info.this_device;
    // A new owner starts in English even on a Vietnamese browser. Resume an explicit choice.
    if (info.needs_setup && !info.setup_done && !window.JavisI18n.daChon()) {
      await window.JavisI18n.init("en");
    }
    el("Lang").value = window.JavisI18n.lang();
    // A wizard left on the profile step by a page from before 2026-12-14 (then step 2) resumes on it, now step 1.
    const resume = info.setup_step === ACCOUNT ? 1 : info.setup_step;
    // Keep keyboard navigation inside the active wizard, including while the dashboard starts.
    for (const sibling of root.parentElement.children) {
      if (sibling === root || sibling.inert || !sibling.matches("div,main,aside,section,nav,header,footer")) continue;
      sibling.inert = true;
      background.push(sibling);
    }
    root.classList.add("open");
    show(info.needs_setup ? 1 : resume);
    if (info.needs_setup) return;
    await run(async () => {
      await loadSavedPreferences(resume > ACCOUNT);
      show(resume);
    });
  }

  async function run(fn) {
    if (saving) return;
    saving = true;
    const error = dialog.open ? el("DialogError") : el("Error");
    error.textContent = "";
    root.querySelector(".content").inert = true;
    try { await fn(); }
    catch (e) { error.textContent = e.message || window.t("app.err_net"); }
    finally {
      saving = false;
      root.querySelector(".content").inert = false;
      if (root.classList.contains("open") && !dialog.open) {
        pages[step - 1].querySelector("h1").focus({ preventScroll: true });
      }
    }
  }

  async function save(section, data) {
    const body = new FormData();
    body.set("section", section);
    body.set("data", JSON.stringify(data));
    const reply = await (await fetch("/settings", { method: "POST", body })).json();
    if (!reply.ok) throw new Error(reply.error || window.t("app.err_net"));
  }

  function help(codeOnly) {
    el("Instructions").hidden = false;
    el("Tip").hidden = codeOnly === true;
    el("DialogTitle").textContent = t(codeOnly === true ? "code_title" : "help");
    dialog.showModal();
  }
  el("Help").onclick = help;
  el("GetCode").onclick = () => help(true);
  // Copy buttons of the commands in the help. JavisActs.copy also works on plain http (a VPS opened by its IP).
  root.querySelectorAll(".cmd .copy").forEach(button => {
    button.onclick = async () => {
      const text = button.parentElement.querySelector("code").textContent;
      const done = window.JavisActs ? await window.JavisActs.copy(text) : false;
      button.classList.toggle("done", !!done);
      if (done) setTimeout(() => button.classList.remove("done"), 1600);
    };
  });
  el("Close").onclick = () => dialog.close();
  dialog.onclose = () => {
    el("Flow").replaceChildren();
    el("DialogError").textContent = "";
  };
  el("Pass").oninput = () => {
    el("Repeat").hidden = !el("Pass").value && !el("Pass2").value;
    el("Hint").textContent = t("hint");
  };
  el("Suggest").onclick = () => {
    const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@$%*+-";
    const bytes = crypto.getRandomValues(new Uint8Array(20));
    el("Pass").value = el("Pass2").value = Array.from(bytes, n => chars[n % chars.length]).join("");
    el("Repeat").hidden = false;
    el("Hint").textContent = t("generated");
    el("Err").textContent = "";
    if (el("Pass").type === "password") root.querySelector(".wz-pw-eye").click();
    el("Pass").select();
  };

  root.querySelectorAll("[data-step]").forEach(button => {
    button.onclick = () => {
      const next = Number(button.dataset.step);
      if (next < step && !(next === ACCOUNT && accountMade())) show(next);
    };
  });
  // The page turns to the language picked at once, so the rest of the wizard reads in it. Only this browser until the
  // account exists; the server gets it with the account form, or from saveSetupLocale once signed in.
  el("Lang").onchange = () => {
    el("Lang").dataset.picked = "1";
    window.JavisI18n.setLang(el("Lang").value).catch(() => {});
  };
  const names = () => ({ user: el("Nick").value.trim(), assistant: el("Assistant").value.trim() });
  el("Profile").onclick = () => run(async () => {
    profileSkipped = false;
    if (!accountMade()) {
      await window.JavisI18n.setLang(el("Lang").value);
      show(ACCOUNT);
      return;
    }
    await saveSetupLocale(el("Lang").value);
    await save("general", { setup_step: 3, setup_names: names() });
    show(3);
  });
  el("SkipProfile").onclick = () => run(async () => {
    profileSkipped = true;
    if (!accountMade()) { show(ACCOUNT); return; }
    await save("general", { setup_step: 3 });
    await loadSavedPreferences();
    show(3);
  });
  // Step 1 as the account form sends it (app.js, /auth/setup). Language and timezone always go: the boxes start on
  // this browser's own, which beats the server's guess. Names only when the step was not skipped.
  function profile() {
    const data = { ui_lang: el("Lang").value, tz: el("Tz").value };
    if (!profileSkipped) data.names = names();
    return data;
  }

  async function loadSavedPreferences(restoreLocale = true) {
    const response = await fetch("/settings");
    if (!response.ok) throw new Error(window.t("app.err_net"));
    const data = await response.json();
    configured = data.setup_provider;
    el("Nick").value = data.setup_names?.user || "";
    el("Assistant").value = data.setup_names?.assistant ?? "Javis";
    if (!restoreLocale) return;
    el("Lang").value = data.locale?.ui_lang || window.JavisI18n.lang();
    if (data.locale?.tz) el("Tz").value = data.locale.tz;
    el("Tz").dispatchEvent(new Event("change"));
  }

  choices.forEach(choice => {
    choice.onclick = () => {
      provider = choice.dataset.provider;
      choices.forEach(item => item.setAttribute("aria-pressed", String(item === choice)));
      el("Connect").disabled = false;
    };
  });
  function renderProviderIcons() {
    choices.filter(c => c.dataset.provider !== "openrouter").forEach(c => {
      const id = c.dataset.provider === "anthropic-cli" ? "anthropic-api" : c.dataset.provider;
      c.insertAdjacentHTML("afterbegin", window.JavisProviderLogos.svg(id));
    });
  }
  if (window.JavisProviderLogos) renderProviderIcons();
  else window.addEventListener("load", renderProviderIcons, { once: true });

  function useProvider(panel, model, fields = {}) {
    if (!panel.isConnected) return;
    const selected = provider;
    return run(async () => {
      await save("model", { main: { provider: selected, model }, ...fields });
      await save("general", { setup_step: 4, setup_provider: selected });
      configured = selected;
      dialog.close();
      show(4);
    });
  }
  async function listOllamaModels(panel) {
    panel.textContent = window.t("models.initing");
    const data = await (await fetch("/provider/models?provider=ollama-local&refresh=1")).json();
    if (!data.live || !data.models?.length) {
      panel.textContent = data.error || t("no_models");
      return;
    }
    panel.innerHTML = '<label for="wzModel"></label><select id="wzModel"></select><button class="primary full"></button>';
    panel.querySelector("label").textContent = t("model");
    const select = panel.querySelector("select");
    data.models.forEach(model => select.add(new Option(model, model)));
    const button = panel.querySelector("button");
    button.textContent = t("save");
    button.onclick = () => useProvider(panel, select.value);
  }

  async function connectOllama(panel) {
    panel.textContent = window.t("models.initing");
    const info = await (await fetch("/ollama-local/status")).json();
    if (!panel.isConnected) return;
    if (info.reachable) return listOllamaModels(panel);
    // Keep an existing endpoint and its credentials intact if the service is temporarily down.
    if (info.endpoint) {
      panel.textContent = (info.error || window.t("ol.err_connect")) + " " + t("edit_address");
      return;
    }
    panel.innerHTML = '<label for="wzEndpoint"></label><input id="wzEndpoint" type="url" autocomplete="off">'
      + '<button class="primary full"></button><p role="alert" class="error"></p>';
    panel.querySelector("label").textContent = t("address");
    const input = panel.querySelector("input");
    input.value = info.goi_y_endpoint || "";
    const error = panel.querySelector("p");
    const button = panel.querySelector("button");
    button.textContent = t("connect");
    button.onclick = async () => {
      const endpoint = input.value.trim();
      if (!endpoint) { input.focus(); return; }
      button.disabled = true;
      error.textContent = "";
      try {
        const body = new FormData();
        body.set("endpoint", endpoint);
        body.set("key", "");
        const result = await (await fetch("/ollama-local/endpoint", { method: "POST", body })).json();
        if (!panel.isConnected) return;
        if (!result.reachable) { error.textContent = result.error || window.t("ol.err_connect"); return; }
        if (result.canh_bao_cong_khai) alert(window.t("ol.canh_bao_cong_khai"));
        await listOllamaModels(panel);
      } catch (e) {
        if (error.isConnected) error.textContent = window.t("app.err_net");
        else panel.textContent = window.t("app.err_net");
      } finally { button.disabled = false; }
    };
  }

  el("Connect").onclick = () => {
    el("Instructions").hidden = true;
    const panel = document.createElement("div");
    el("Flow").replaceChildren(panel);
    el("DialogTitle").textContent = choices.find(c => c.dataset.provider === provider).querySelector("strong").textContent;
    dialog.showModal();
    if (provider === "openrouter") {
      panel.innerHTML = '<label for="wzOrKeyInput"></label>'
        + '<input id="wzOrKeyInput" type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false">'
        + '<button class="primary full"></button>';
      panel.querySelector("label").textContent = t("openrouter_key");
      const button = panel.querySelector("button");
      button.textContent = t("save");
      button.onclick = () => {
        const key = el("OrKeyInput").value.trim();
        if (key) useProvider(panel, "openai/gpt-4o-mini", { openrouter_key: key });
        else el("OrKeyInput").focus();
      };
      el("OrKeyInput").focus();
    } else if (provider === "ollama-local") {
      connectOllama(panel).catch(() => { panel.textContent = window.t("app.err_net"); });
    } else {
      window.JavisSetupConnect(provider, panel, () => useProvider(panel, provider === "openai-oauth" ? "gpt-5.5" : "sonnet"));
    }
  };
  el("SkipAI").onclick = () => run(async () => {
    await save("general", { setup_step: 4 });
    show(4);
  });
  function finish(security) {
    return run(async () => {
      await save("general", { setup_done: true });
      if (!security) { location.reload(); return; }
      try { localStorage.setItem("javis.account.tab", "security"); } catch (e) {}
      close();
      window.JavisNav.go("account");
    });
  }
  el("Start").onclick = () => finish(false);
  el("Security").onclick = () => finish(true);
  function close() {
    dialog.close();
    root.classList.remove("open");
    background.splice(0).forEach(node => { node.inert = false; });
  }
  window.addEventListener("javis:i18n", () => {
    if (step === 4) show(4);
    else if (step) renderGreeting();
    if (step === 1 && !el("Lang").dataset.picked) el("Lang").value = window.JavisI18n.lang();
  });
  window.JavisSetup = { open, close, profile };
})();
