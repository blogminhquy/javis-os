/* First-run dashboard. Only an unfinished setup can resume after the account is created. */
(() => {
  "use strict";
  const root = document.getElementById("setupWizard");
  const el = id => document.getElementById("wz" + id);
  const pages = [...root.querySelectorAll("section")];
  const choices = [...root.querySelectorAll(".pick")];
  const dialog = root.querySelector("dialog");
  const t = key => window.t(`setup.${key}`);
  const background = [];
  let step, provider, configured, status, saving = false;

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
      button.disabled = i === 0 || i + 1 >= step;
      if (i + 1 === step) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
      button.querySelector("b").textContent = i + 1 < step ? "✓" : String(i + 1);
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
    el("Token").required = el("Local").hidden = !!info.activation_required;
    el("Lang").value = window.JavisI18n.lang();
    // Keep keyboard navigation inside the active wizard, including while the dashboard starts.
    for (const sibling of root.parentElement.children) {
      if (sibling === root || sibling.inert || !sibling.matches("div,main,aside,section,nav,header,footer")) continue;
      sibling.inert = true;
      background.push(sibling);
    }
    root.classList.add("open");
    show(info.needs_setup ? 1 : info.setup_step);
    if (info.needs_setup) return;
    await run(async () => {
      await loadSavedPreferences(info.setup_step > 2);
      show(info.setup_step);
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

  function help() {
    el("Instructions").hidden = false;
    el("DialogTitle").textContent = t("help");
    dialog.showModal();
  }
  el("Help").onclick = el("GetCode").onclick = help;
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
      if (next > 1 && next < step) show(next);
    };
  });
  el("Lang").onchange = () => { el("Lang").dataset.picked = "1"; };
  el("Profile").onclick = () => run(async () => {
    await saveSetupLocale(el("Lang").value);
    const names = { user: el("Nick").value.trim(), assistant: el("Assistant").value.trim() };
    await save("general", { setup_step: 3, setup_names: names });
    show(3);
  });
  el("SkipProfile").onclick = () => run(async () => {
    await save("general", { setup_step: 3 });
    await loadSavedPreferences();
    show(3);
  });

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
  window.addEventListener("load", () => {
    choices.filter(c => c.dataset.provider !== "openrouter").forEach(c => {
      const id = c.dataset.provider === "anthropic-cli" ? "anthropic-api" : c.dataset.provider;
      c.insertAdjacentHTML("afterbegin", window.JavisProviderLogos.svg(id));
    });
  });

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
  el("Connect").onclick = () => {
    el("Instructions").hidden = true;
    const panel = document.createElement("div");
    el("Flow").replaceChildren(panel);
    el("DialogTitle").textContent = choices.find(c => c.dataset.provider === provider).querySelector("strong").textContent;
    dialog.showModal();
    if (provider === "openrouter") {
      panel.innerHTML = '<label for="wzOrKeyInput">OpenRouter API key</label>'
        + '<input id="wzOrKeyInput" type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false">'
        + '<button class="primary full"></button>';
      const button = panel.querySelector("button");
      button.textContent = t("save");
      button.onclick = () => {
        const key = el("OrKeyInput").value.trim();
        if (key) useProvider(panel, "openai/gpt-4o-mini", { openrouter_key: key });
        else el("OrKeyInput").focus();
      };
      el("OrKeyInput").focus();
    } else if (provider === "ollama-local") {
      panel.textContent = window.t("models.initing");
      fetch("/provider/models?provider=ollama-local&refresh=1").then(r => r.json()).then(d => {
        if (!d.live || !d.models?.length) { panel.textContent = d.error || t("no_models"); return; }
        panel.innerHTML = '<label for="wzModel"></label><select id="wzModel"></select><button class="primary full"></button>';
        panel.querySelector("label").textContent = t("model");
        const select = panel.querySelector("select");
        d.models.forEach(model => select.add(new Option(model, model)));
        const button = panel.querySelector("button");
        button.textContent = t("save");
        button.onclick = () => useProvider(panel, select.value);
      }).catch(() => { panel.textContent = window.t("app.err_net"); });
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
    if (step === 2 && !el("Lang").dataset.picked) el("Lang").value = window.JavisI18n.lang();
  });
  window.JavisSetup = { open, close };
})();
