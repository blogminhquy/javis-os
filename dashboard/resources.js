// Lazy System page. Sampling and notification policy live on the Javis server.
(() => {
  "use strict";
  const tr = key => window.t(`res.${key}`);
  const esc = s => String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const fmt = (n, locale) => n.toLocaleString(locale || window.JavisI18n.locale(), {maximumFractionDigits: 1});
  function bytes(value, locale) {
    if (value == null) return tr("unavailable");
    const units = ["B", "KB", "MB", "GB", "TB", "PB"];
    let i = 0;
    while (value >= 1024 && i < units.length - 1) { value /= 1024; i++; }
    return fmt(value, locale) + " " + units[i];
  }

  const hint = key => window.JavisInfo ? window.JavisInfo.pair(esc(tr(key)), window.t("info.more")) : esc(tr(key));
  // 2026-12-15: "health" is the system health scan (health-panel.js, lazy group "health"), moved here from Settings >
  // Updates. It has its own requests and draws once; the 5-second sampling never redraws it.
  const tabs = ["overview", "performance", "processes", "disk", "alerts", "health"];
  const HEALTH = tabs.indexOf("health");
  const periods = [1, 24, 168, 720];
  const label = k => k === "cpu" || k === "ram" ? k.toUpperCase() : tr(k);
  const button = (action, title, icon = "") =>
    `<button type="button" data-do="${action}">${icon ? window.ic(icon) : ""}${title}</button>`;

  function plot(values, color, step = 1) {
    const span = Math.max(1, values.at(-1)[0] - values[0][0]);
    let last = -Infinity;
    const d = values.map(([time, value]) => {
      const move = time - last > step * 1.6;
      last = time;
      return (move ? "M" : "L") + ((time - values[0][0]) * 100 / span) + " " + (100 - value);
    }).join(" ");
    return `<path d="${d}" fill="none" vector-effect="non-scaling-stroke" stroke="var(--${color})" stroke-width="2"/>`;
  }

  // 2026-12-15: "Ask AI to clean up" opens the chat with this request already typed (never sent), so the main model
  // finds what fills the disk with its own shell. Prompts to the model are English, one version for every language;
  // the last line asks for the answer in the interface language because the model otherwise follows the English text.
  // 2026-12-15: with a measurement from the Storage tab (disk_usage.py), the request also lists what Javis measured.
  const GROUP_EN = {codex: "Codex", claude: "Claude Code", grok: "Grok Build", agy: "Antigravity CLI",
    docker: "Docker", backups: "Javis undo backups", trash: "Javis trash", cache: "Caches",
    logs: "Javis logs", brain: "Brains", javis: "Javis chats and data", system: "System and other"};
  function cleanupPrompt(x, usage) {
    const pct = Math.round(100 * x.used / x.disk);
    const lang = /^vi/i.test(window.JavisI18n.locale()) ? "Vietnamese" : "English";
    const size = n => bytes(n, "en");
    const measured = usage && usage.groups.length ? "Javis measured: " + usage.groups.map(g => GROUP_EN[g.id] + " "
      + size(g.size) + (g.reclaimable ? ` (${size(g.reclaimable)} unused)` : "") + (g.old ? ` (${size(g.old)} older than 14 days)` : "")).join(", ")
      + ".\n" : "";
    return `The disk of the machine running Javis is ${pct}% full: ${size(x.used)} used of ${size(x.disk)}, `
      + `${size(x.free)} free. Find what takes the space and free some up.\n` + measured
      + "1. List the largest folders and files with their sizes: Javis data and logs, package and build caches, "
      + "Docker images, system logs, temp files.\n"
      + "2. Delete caches, temp files and old logs that are safe to remove without asking.\n"
      + "3. Before deleting anything else (brain notes, chat history, logins, backups, user files, Docker volumes), "
      + "show me the list and wait for my answer.\n"
      + `4. At the end, tell me how much space was freed.\nReply in ${lang}.`;
  }
  function askInChat(text) {
    const nav = window.Alpine && window.Alpine.store("nav");
    if (nav && nav.go) nav.go("chat");
    let tries = 0;
    (function fill() {
      const input = document.getElementById("chatInput");
      if (!input || !input.offsetParent) { if (++tries < 20) setTimeout(fill, 100); return; }
      const draft = input.value.trim();
      input.value = draft ? draft + "\n\n" + text : text;
      input.dispatchEvent(new Event("input", {bubbles: true}));
      try { input.focus(); input.setSelectionRange(input.value.length, input.value.length); } catch (e) {}
    })();
  }

  function mount(el) {
    let tab = 0, hours = 1, sort = "cpu", limit = 30, live, hist, cache, timer, generation = 0;
    // What fills the disk (GET /resources/usage). Asked only when the Storage tab opens or the disk alert shows,
    // because measuring walks folders; the server keeps a measurement for a few minutes.
    let usage = null, usageState = "";
    const trail = [], controller = new AbortController();
    el.innerHTML = `<div class="settings-tabs-page mr-page">
      <div class="settings-tabs" role="tablist">${tabs.map((key,i) =>
        `<button role="tab" data-do="tab-${i}">${tr(key)}</button>`).join("")}</div>
      <div class="mr-note" role="status"></div><div class="mr-body" role="tabpanel"></div>
      <dialog></dialog></div>`;
    const root = el.firstElementChild, body = root.querySelector(".mr-body");
    const note = root.querySelector(".mr-note"), dialog = root.querySelector("dialog");
    const say = s => { note.textContent = s; };
    function open(title, content) {
      dialog.innerHTML = `<div class="mr-row"><h3>${title}</h3>${button("close",tr("close"))}</div>${content}`;
      if (!dialog.open) dialog.showModal();
    }
    async function request(path, data) {
      const options = {signal: controller.signal, cache: "no-store"};
      if (data) Object.assign(options, {method:"POST", headers:{"Content-Type":"application/json",
        "X-Javis-Resources":"1"}, body:JSON.stringify(data)});
      const r = await fetch("/resources/" + path, options);
      if (!r.ok) throw new Error([401,403].includes(r.status) ? "session" : r.status === 409 ? "changed" : "error");
      return r.json();
    }

    function cards() {
      const x = live;
      const items = [
        ["cpu", x.cpu, x.cores + " " + tr("cores"), "cpu", "accent"],
        ["ram", x.ram, bytes(x.memory-x.available)+" / "+bytes(x.memory), "monitor", "accent2"],
        ["disk", 100*x.used/x.disk, tr("free")+" "+bytes(x.free), "database", "mr-blue"],
        ["network", x.down, "↑ "+bytes(x.up)+"/s", "arrow-right-left", "green"]
      ];
      return '<div class="mr-cards">' + items.map(([k,v,sub,icon,color],i) => {
        const values = trail.map((a,j) => [j,[a.cpu,a.ram,100*a.used/a.disk,a.down || 0][i]]);
        const scale = i === 3 ? Math.max(1,...values.map(a=>a[1])) : 100;
        const warn = i === 2 && diskAlert() ? " mr-card-warn" : "";
        return `<button class="mr-card${warn}" data-do="tab-${[1,2,3,1][i]}" style="--mr-color:var(--${color})">
          <span>${window.ic(icon)} ${label(k)}</span><strong>${i===3 ? bytes(v) + "/s" : fmt(v)+"%"}</strong>
          <small>${sub}</small>${values.length>1 ? `<svg class="mr-spark" viewBox="0 0 100 100" preserveAspectRatio="none">${plot(values.map(([j,y])=>[j,y*100/scale]),color)}</svg>` : ""}</button>`;
      }).join("") + "</div>";
    }

    function chart() {
      const warming = hist.points.length < 2;
      const pts = warming ? trail.map(x => [x.minute,x.cpu,x.ram]) : hist.points;
      const step = warming ? 1/12 : hist.step;
      const date = m => new Date(m * 60000).toLocaleString(window.JavisI18n.locale(),
        {hour:"2-digit",minute:"2-digit",...(warming ? {second:"2-digit"} : {}),...(hours>1 ? {day:"numeric",month:"numeric"} : {})});
      return `<section><div class="mr-row"><h3>${tr("history")}</h3><div class="mr-period">
        ${periods.map(n=>`<button data-do="period-${n}" aria-pressed="${hours===n}">${n<48?n:n/24} ${tr(n<48?"hour":"day")}</button>`).join("")}</div></div>
        <p><i class="mr-dot"></i> CPU　<i class="mr-dot mr-purple"></i> RAM</p>
        ${pts.length<2 ? `<p>${tr("wait")}</p>` : `<div class="mr-plot">
          ${[0,25,50,75,100].map(n=>`<small style="bottom:${n}%">${n}%</small>`).join("")}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">${plot(pts.map(p=>[p[0],p[2]]),"accent2",step)}${plot(pts,"accent",step)}</svg></div>
          <div class="mr-row"><small>${date(pts[0][0])}</small><small>${date(pts.at(-1)[0])}</small></div>`}
        </section>`;
    }

    function disk() {
      const {disk,free,used} = live;
      const total = cache ? Object.values(cache.sizes).reduce((a,b)=>a+b,0) : 0;
      return `<section><div class="mr-row"><h3>${tr("disk")}</h3><small>${tr("volume")}</small></div>
        <div class="mr-usage"><div class="mr-ring${diskAlert() ? " mr-ring-warn" : ""}" style="--pct:${100*used/disk}%"><div><b>${bytes(used)}</b><small>/ ${bytes(disk)}</small></div></div>
        <div>${[["used",used],["reserved",Math.max(0,disk-free-used)],["free",free]].map(([k,v])=>
          `<div class="mr-row"><small>${tr(k)}</small>${bytes(v)}</div>`).join("")}</div></div>
        <div class="mr-actions">${button("cleanup",tr("cleanup")+(total?" · "+bytes(total):""),"trash-2")}
        ${button("askai",tr("ask_ai"),"sparkles")}</div></section>`;
    }

    async function loadUsage(fresh) {
      if (usageState === "busy") return;
      usageState = "busy";
      draw();
      try {
        usage = await request("usage" + (fresh ? "?fresh=1" : ""));
        usageState = "";
      } catch (e) {
        if (controller.signal.aborted) return;
        usageState = "error";
      }
      if (root.isConnected) draw();
    }
    const diskAlert = () => !!(hist && hist.alerts.includes("disk"));
    function wantUsage() { if (!usage && !usageState && (tab === 3 || diskAlert())) loadUsage(false); }

    // AI targets are expressed in decimal MB in the server configuration.
    function aiSize(n) {
      return n >= 1e9 ? fmt(n / 1e9) + " GB" : n >= 1e6 ? fmt(n / 1e6) + " MB" : bytes(n);
    }
    function usageNote(g) {
      if (g.parts) {
        return Object.entries(g.parts).map(([key, part]) => {
          const over = g.over.includes(key);
          const cap = aiSize(part.limit);
          const limit = !part.limit ? "" : part.accounts > 1 ? " · " + tr("ai_limit").replace("{n}", cap) : " / " + cap;
          const warning = over ? " · " + tr("ai_over") : "";
          return `<small class="mr-budget${over ? " mr-over" : ""}">${esc(tr("ai_" + key))} ${aiSize(part.size)}${esc(limit + warning)}</small>`;
        }).join("");
      }
      if (g.id === "docker") return g.reclaimable ? tr("n_docker_unused").replace("{n}", bytes(g.reclaimable)) : tr("n_docker");
      if (g.id === "logs") return g.old ? tr("n_logs_old").replace("{n}", bytes(g.old)) : tr("n_logs");
      return tr("n_" + g.id);
    }
    function usageCard() {
      const busy = usageState === "busy";
      const when = usage ? new Date(usage.measured_at * 1000).toLocaleTimeString(window.JavisI18n.locale(), {hour: "2-digit", minute: "2-digit"}) : "";
      const head = `<div class="mr-row"><h3>${tr("usage_head")}</h3><small class="mr-when">${usage ? tr("measured").replace("{t}", when) + " · " : ""}
        <button type="button" class="mr-link" data-do="remeasure" ${busy ? "disabled" : ""}>${window.ic("refresh-cw")}${tr(busy ? "measuring" : "remeasure")}</button></small></div>`;
      if (!usage) return `<section class="mr-usage-card">${head}<p>${tr(usageState === "error" ? "usage_error" : "measuring")}</p></section>`;
      const color = id => `var(--mr-g-${id})`;
      const bar = usage.groups.map(g => `<i style="width:${(100 * g.size / usage.disk).toFixed(2)}%;background:${color(g.id)}"
        title="${tr("g_" + g.id)} ${bytes(g.size)}"></i>`).join("");
      const tag = t => t ? `<span class="mr-tag mr-tag-${t}">${tr("tag_" + t)}</span>` : "";
      return `<section class="mr-usage-card">${head}
        <div class="mr-bar" role="img" aria-label="${tr("usage_head")}">${bar}</div>
        <div class="mr-legend"><i></i>${tr("free_of").replace("{n}", bytes(usage.free))}</div>
        ${usage.partial ? `<p>${tr("usage_partial")}</p>` : ""}
        <div class="mr-sum">${usage.safe ? `<span class="mr-tag mr-tag-ok">${window.ic("check")}${tr("sum_ok").replace("{n}", bytes(usage.safe))}</span>` : ""}
          ${usage.ask ? `<span class="mr-tag mr-tag-ask">${window.ic("circle-help")}${tr("sum_ask").replace("{n}", bytes(usage.ask))}</span>` : ""}</div>
        <ul class="mr-groups">${usage.groups.map(g => `<li><i style="background:${color(g.id)}"></i>
          <div><b>${tr("g_" + g.id)}</b>${g.parts ? usageNote(g) : `<small>${usageNote(g)}</small>`}</div>
          <div class="mr-size"><b>${g.parts ? aiSize(g.size) : bytes(g.size)}</b>${tag(g.tag)}</div></li>`).join("")}</ul></section>`;
    }
    // Hướng 4 (2026-12-15): when the disk is nearly full, the alert says how much is left and how much is safe to
    // clean, with the two ways out. Other alerts keep the one-line banner.
    function diskBanner() {
      const pct = Math.round(100 * live.free / live.disk);
      return `<div class="mr-alert"><div class="mr-alert-text">${window.ic("triangle-alert")}<div>
        <b>${tr("full_head").replace("{free}", bytes(live.free)).replace("{pct}", pct)}</b>
        ${usage && usage.safe ? `<span>${tr("full_safe").replace("{n}", bytes(usage.safe))}</span>` : ""}</div></div>
        <div class="mr-alert-actions">${button("askai", tr("ask_ai"), "sparkles").replace("<button", '<button class="mr-primary"')}
        ${button("tab-3", tr("detail"), "database")}</div></div>`;
    }

    function table(short) {
      const rows = [...live.processes].sort((a,b)=>b[short?"cpu":sort]-a[short?"cpu":sort]);
      return `<section><div class="mr-row"><h3>${tr(short?"top":"processes")}</h3>
        ${short?button("tab-2",tr("all"),"arrow-right"):`<label>${tr("sort")} <select>
        <option value="cpu">CPU</option><option value="ram" ${sort==="ram"?"selected":""}>RAM</option></select></label>`}</div>
        <table><thead><tr><th>${tr("proc")}</th><th>PID</th><th>CPU</th><th>RAM</th></tr></thead>
        <tbody>${rows.slice(0,short?4:limit).map(p=>`<tr><td>${esc(p.name)}</td><td>${p.pid}</td>
          <td>${fmt(p.cpu)}%</td><td>${bytes(p.ram)}</td></tr>`).join("")}</tbody></table>
        ${!short&&rows.length>limit?button("more",tr("more")):""}${hint("sample")}</section>`;
    }

    function notices() {
      if (!hist.limits) return "";
      return hist.alerts.length ? hist.alerts.map(k=>`<p class="mr-warning">${tr("alert_"+k)}</p>`).join("") : `<p>${tr("normal")}</p>`;
    }
    function settings() {
      const cfg = hist.limits;
      if (!cfg) return button("retry",tr("retry"));
      return `<section><div id="mr-alerts">${notices()}</div><h3>${tr("limits")}</h3>
        <p>${tr("rule")}</p><form>${["cpu","ram","disk"].map(k=>`<label class="mr-row">${label(k)} · ${tr(k==="disk"?"below":"above")}
          <input type="number" name="${k}" min="1" max="100" required value="${cfg[k]}"></label>`).join("")}
          <label><input name="notify" type="checkbox" ${cfg.notify?"checked":""}> ${tr("notify")}</label>
          <p><button type="submit">${tr("save")}</button></p></form></section>`;
    }

    function health() {
      if (body.querySelector(".hp-host")) return;
      body.innerHTML = '<div class="hp-host">' + window.t("common.loading") + "</div>";
      const host = body.firstElementChild;
      const show = () => {
        if (!host.isConnected) return;
        if (!window.JavisHealthPanel) { host.innerHTML = button("healthretry", tr("retry")); return; }
        window.JavisHealthPanel.mount(host);
      };
      if (window.JavisNapCham) window.JavisNapCham.goi("health", show).catch(show); else show();
    }

    function draw() {
      const alerts = hist ? hist.alerts.length : 0;
      root.querySelectorAll('[role="tab"]').forEach((b,i)=>{
        b.setAttribute("aria-selected", String(tab===i));
        b.textContent = tr(tabs[i]) + (i===4 && alerts ? " ("+alerts+")":"");
      });
      if (tab===HEALTH) return health();
      if (!live || !hist) return;
      const status = body.querySelector("#mr-alerts");
      if (tab===4 && status) { status.innerHTML=notices(); return; }
      const up = Math.floor(live.uptime/3600);
      const title = `<div class="mr-row"><div><b>${tr("server")} · ${esc(live.system)}</b>
        <small> · ${tr("uptime")} ${Math.floor(up/24)} ${tr("day")} ${up%24} ${tr("hour")}</small></div>
        ${button("analyze",tr("analyze"),"sparkles")}</div>${live.container?`<div>${tr("scope")} · ${hint("container")}</div>`:""}`;
      const other = hist.alerts.find(k => k !== "disk");
      const banner = (diskAlert() ? diskBanner() : "") + (other ? `<div class="mr-row mr-warning">${window.ic("triangle-alert")}
        <b>${tr("alert_"+other)}</b>${button("tab-4",tr("detail"))}</div>` : "");
      body.innerHTML = title + [
        ()=>banner+cards()+'<div class="mr-grid">'+chart()+disk()+'</div>'+table(true),
        ()=>cards()+chart(), ()=>table(false),
        ()=>(diskAlert() ? diskBanner() : "")+disk()+usageCard(),
        settings
      ][tab]();
      wantUsage();
    }

    function failure(e) {
      if (controller.signal.aborted) return;
      dialog.close();
      say(tr(["changed","session"].includes(e.message)?e.message:"error"));
      if (!live && tab!==HEALTH) body.innerHTML=button("retry",tr("retry"));
    }
    async function refresh() {
      clearTimeout(timer);
      const id = ++generation;
      try {
        const [sample,history] = await Promise.all([request("live"),request("history?hours="+hours)
          .catch(()=>null)]);
        if (id!==generation || !root.isConnected) return;
        live=sample;
        hist=history || {points:[],step:1,alerts:[]};
        sample.minute=Date.now()/60000;
        trail.push(sample);
        if (trail.length>32) trail.shift();
        if (note.dataset.stale) { say(""); delete note.dataset.stale; }
        if (!history) { say(tr("error")); note.dataset.stale="1"; }
        if (tab===2 && body.querySelector("select:focus")) {
          const temp=document.createElement("div");
          temp.innerHTML=table(false);
          body.querySelector("table").replaceWith(temp.querySelector("table"));
        } else draw();
      } catch(e) {
        if (id===generation) { failure(e); note.dataset.stale="1"; }
      } finally {
        if (id===generation && root.isConnected) timer=setTimeout(refresh,5000);
      }
    }

    async function scan() {
      cache=await request("cache");
      if (!root.isConnected) return;
      draw();
      const choices=Object.entries(cache.sizes).filter(([,n])=>n>0);
      open(tr("cleanup"),`<p>${tr("safe")}</p>`+(choices.length ? choices.map(([k,v])=>
        `<label class="mr-row"><span><input type="checkbox" value="${k}" checked> ${tr(k)}</span>${bytes(v)}</label>`).join("")
        +button("confirm",tr("confirm"),"trash-2") : `<p>${tr("empty")}</p>`)
        +`<p>${tr("ask_ai_hint")}</p>`+button("askai",tr("ask_ai"),"sparkles"));
    }
    root.onchange = e=>{
      if (e.target.tagName==="SELECT") { sort=e.target.value; draw(); }
      const confirm = dialog.querySelector('[data-do="confirm"]');
      if (confirm) confirm.disabled=!dialog.querySelector("input:checked");
    };
    root.onsubmit = async e=>{
      e.preventDefault();
      const f=e.target.elements;
      try {
        await request("limits",{cpu:+f.cpu.value,ram:+f.ram.value,disk:+f.disk.value,notify:f.notify.checked});
        say(tr("saved")); refresh();
      } catch(err) { failure(err); }
    };
    root.onclick = async e=>{
      const b=e.target.closest("[data-do]");
      if (!b) return;
      const [action,arg]=b.dataset.do.split("-");
      say("");
      try {
        if (action==="tab") {
          tab=+arg;
          draw();
          root.querySelector('[role="tab"][aria-selected="true"]')?.scrollIntoView({block:"nearest",inline:"nearest"});
          el.scrollTop=0;
        }
        if (action==="period") { hours=+arg; refresh(); }
        if (action==="more") { limit+=30; draw(); }
        if (action==="close") dialog.close();
        if (action==="askai" && live) { dialog.close(); askInChat(cleanupPrompt(live, usage)); }
        if (action==="remeasure") loadUsage(true);
        if (action==="retry") refresh();
        if (action==="healthretry") { body.innerHTML=""; health(); }
        if (action==="cleanup") { b.disabled=true; await scan(); }
        if (action==="confirm") {
          b.disabled=true;
          const groups=Array.from(dialog.querySelectorAll("input:checked"),i=>i.value);
          const result=await request("cleanup",{groups,revision:cache.revision});
          cache=null;
          dialog.close();
          say(tr("removed")+" "+bytes(result.removed)+" · "+tr("failed")+" "+result.failed);
          refresh();
        }
        if (action==="analyze") {
          const top=["cpu","ram"].map(k=>{
            const p=[...live.processes].sort((a,b)=>b[k]-a[k])[0];
            return p?`<p><b>${label(k)}</b> · ${esc(p.name)} · ${k==="cpu"?fmt(p.cpu)+"%":bytes(p.ram)}</p>`:"";
          }).join("");
          open(tr("analyze"),notices()+top+`<p>${tr("free")} · ${bytes(live.free)}</p><small>${tr("assessment")}</small>`);
        }
      } catch(err) { failure(err); }
      finally { b.disabled=false; }
    };
    body.textContent=window.t("common.loading");
    refresh();
    request("cache").then(c=>{ if (!cache) cache=c; }).catch(()=>{});
    return ()=>{ generation++; clearTimeout(timer); controller.abort(); dialog.close(); };
  }
  window.JavisResources={mount};
})();
