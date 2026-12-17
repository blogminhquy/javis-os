// Delegated events survive stream updates, opening history, and Team redraws.
// Model data never supplies a task id, brain, endpoint or executable expression.
(function () {
  "use strict";
  const cards = window.JavisCard;
  const all = (el, css) => Array.from(el.querySelectorAll(css));
  const tw = cards.tw;
  const states = new WeakMap();
  const versions = new Map();
  const rowsOf = card => all(card, ".vc-row");
  const pending = new Set();

  // A deterministic deduplication key, including on plain HTTP. It grants no access.
  function keyFor(parts) {
    const s = JSON.stringify(parts);
    return [17, 31, 131, 65599].map(seed => {
      let h = 0;
      for (let i = 0; i < s.length; i++) h = Math.imul(h, seed) + s.charCodeAt(i) | 0;
      return (h >>> 0).toString(16).padStart(8,"0");
    }).join("");
  }

  function meter(card) {
    const n = all(card, "input:checked").length;
    const progress = card.querySelector("progress");
    progress.value = n;
    card.querySelector("output").textContent = n + "/" + progress.max;
  }
  function message(card, code) {
    const status = card.querySelector(".vc-status");
    status.replaceChildren();
    if (code === "error") {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.textContent = tw("visual.error");
      retry.onclick = () => refresh(card.dataset.vcBrain);
      status.appendChild(retry);
    } else if (code) status.textContent = tw("visual.local");
  }
  function localTick(row) {
    const s = states.get(row);
    try { localStorage.setItem("javis.tick."+s.key, row.querySelector("input").checked ? "1" : "0"); }
    catch (e) { if (!s.id) message(s.card,"local"); }
  }
  function paint(row, task) {
    const s = states.get(row);
    const input = row.querySelector("input"), button = row.querySelector("button");
    s.id = task ? task.id : "";
    if (task) {
      input.checked = task.repeat ? !!(task.done_dates && task.done_dates[today()]) : task.status === "done";
      localTick(row);
    }
    input.disabled = false;
    button.hidden = false;
    button.disabled = false;
    button.title = task ? tw("visual.linked") + ". " + tw("visual.open") : tw("visual.add");
    button.setAttribute("aria-label", button.title+" · "+s.title);
    button.innerHTML = window.ic(task ? "external-link" : "plus");
    row.classList.toggle("vc-linked", !!task);
    meter(s.card);
  }
  function today() {
    const d = new Date();
    return new Date(d.getTime()-60000*d.getTimezoneOffset()).toISOString().slice(0,10);
  }
  function active(brain) {
    return all(document,".vc-checklist").filter(c=>c.dataset.vcBrain===brain && c.dataset.vcReady);
  }
  function sync(brain, tasks) {
    if (!Array.isArray(tasks) || !active(brain).length) return;
    versions.set(brain, (versions.get(brain)||0)+1);
    const byKey = new Map(tasks.filter(t=>t.chat_key).map(t=>[t.chat_key,t]));
    active(brain).forEach(card => {
      message(card);
      rowsOf(card).forEach(row=>{
        const s = states.get(row);
        if (s && !s.busy) paint(row, byKey.get(s.key));
      });
    });
  }
  async function request(path, data) {
    const res = await fetch("/my-tasks"+path, data ? {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)
    } : {cache:"no-store"});
    const json = await res.json();
    if (!res.ok || !json.ok) throw new Error("task");
    return json;
  }
  async function refresh(brain) {
    if (!active(brain).length) return;
    const version = (versions.get(brain)||0)+1;
    versions.set(brain, version);
    try {
      const response = await request("?brain="+encodeURIComponent(brain));
      if (version === versions.get(brain)) sync(brain, response.tasks);
    } catch (e) {
      if (version !== versions.get(brain)) return;
      active(brain).forEach(card=>{
        message(card,"error");
        rowsOf(card).forEach(row=>{
          const s = states.get(row);
          if (s && !s.id && !s.busy) row.querySelector("input").disabled = false;
        });
      });
    }
  }
  function schedule(brain) {
    if (pending.has(brain)) return;
    pending.add(brain);
    setTimeout(()=>{ pending.delete(brain); refresh(brain); }, 40);
  }
  function prepare(card) {
    if (card.dataset.vcReady) return;
    const msg = card.closest(".msg-javis, .tm-msg-agent:not(.tm-msg-person), .ht-msg");
    if (!msg || !msg.dataset.mid) return;
    const brain = (msg._jr && msg._jr.brain) || card.dataset.vcBrain || "brain";
    const scope = [brain, msg.dataset.sid || msg.classList[0], msg.dataset.mid,
      all(msg,".vc-checklist").indexOf(card)];
    card.dataset.vcBrain = brain;
    card.dataset.vcReady = "1";
    rowsOf(card).forEach((row,i)=>{
      const title = row.querySelector("b").textContent, input = row.querySelector("input");
      const key = keyFor([...scope,i,title]);
      states.set(row,{key, title, brain, card});
      try {
        const old = localStorage.getItem("javis.tick."+key);
        if (old !== null) input.checked = old==="1";
      } catch (e) {}
      input.disabled = true;
    });
    meter(card);
    schedule(brain);
  }
  // Basic checklists are also common from models that only know Markdown. Upgrade
  // plain, flat lists in saved answers only. Leave rich links, notes and nested lists intact.
  function upgrade(list) {
    const msg = list.closest(".msg-javis[data-mid], .tm-msg-agent[data-mid]:not(.tm-msg-person), .ht-msg.bot[data-mid]");
    if (!msg || list.closest("li, .ne-wys, .jv-dataview, .jv-card")) return;
    const rows = Array.from(list.children);
    if (!rows.length || rows.length > 24 || !rows.every(li=>li.matches("li.task-item") &&
        li.firstElementChild && li.firstElementChild.matches("input.md-cb") && li.childElementCount === 1 &&
        li.textContent.trim() && li.textContent.trim().length <= 160)) return;
    const items = rows.map(li=>({label:li.textContent.trim(),done:li.firstElementChild.checked}));
    const card = cards.parse(JSON.stringify({type:"checklist",items}));
    if (card) list.outerHTML = cards.html(card, {brain:msg._jr && msg._jr.brain || (window.currentBrainPath && window.currentBrainPath()) || "brain"});
  }
  function scan(node) {
    if (node.nodeType !== 1) return;
    if (!node.childElementCount) return;
    if (node.matches("ul")) upgrade(node);
    else node.querySelectorAll("ul > li.task-item:first-child").forEach(li=>upgrade(li.parentNode));
    if (node.matches(".vc-checklist")) prepare(node);
    else node.querySelectorAll(".vc-checklist").forEach(prepare);
  }
  new MutationObserver(records=>{
    for (const r of records) {
      if (r.type==="attributes") scan(r.target);
      else r.addedNodes.forEach(scan);
    }
  }).observe(document.body,{childList:true, subtree:true, attributeFilter:["data-mid","data-sid"]});
  scan(document.body);
  window.addEventListener("focus",()=>new Set(all(document,".vc-checklist").map(c=>c.dataset.vcBrain)).forEach(schedule));
  window.JavisChecklist = {sync};

  async function change(row, add) {
    const s = states.get(row);
    const input = row.querySelector("input");
    if (!s) { meter(row.closest(".vc-checklist")); return; }
    if (s.busy) return;
    if (add && s.id) {
      if (window.JavisOpenTask) window.JavisOpenTask("m:"+s.id);
      return;
    }
    if (!add && !s.id) { localTick(row); meter(s.card); return; }
    s.busy = true;
    input.disabled = row.querySelector("button").disabled = true;
    const detail = row.querySelector(".vc-detail");
    try {
      const response = add ?
        await request("",{brain:s.brain,title:s.title,notes:detail ? detail.textContent : "",chat_key:s.key,chat_done:input.checked}) :
        await request(input.checked?"/check":"/uncheck",{brain:s.brain,id:s.id,date:today()});
      if (!response.task || response.task.chat_key !== s.key) throw new Error("task");
      paint(row,response.task);
      message(s.card);
      schedule(s.brain);
      if (window.JavisTasks && window.JavisTasks.invalidateMine) window.JavisTasks.invalidateMine(s.brain);
    } catch (e) {
      if (!add) input.checked = !input.checked;
      input.disabled = row.querySelector("button").disabled = false;
      message(s.card,"error");
      meter(s.card);
    } finally { s.busy = false; }
  }

  function reply(card) {
    const lines = card.matches(".vc-choice") ?
      all(card,"input:checked").map(i=>i.closest("label").querySelector("b").textContent) :
      all(card,"input").filter(i=>i.value.trim()).map(i=>i.previousElementSibling.textContent+": "+i.value.trim());
    if (!lines.length) return "";
    const title = card.querySelector(".jv-card-title");
    return (title ? title.textContent+"\n" : "")+lines.join("\n");
  }
  function sender(button) {
    return cards.senderFor(button) || (button.closest(".msg-javis") && window.JavisSend);
  }
  document.addEventListener("input", e=>{
    const input = e.target;
    const card = input.closest && input.closest(".jv-card");
    if (!card) return;
    if (card.matches(".vc-calculator")) {
      const pair = input.closest(".vc-field").querySelector(input.type==="range" ? "input[type=number]" : "input[type=range]");
      if (pair) pair.value = input.value;
      const values = all(card,"input[type=number]").map(i=>i.validity.valid ? i.valueAsNumber : NaN);
      all(card,"output").forEach(o=>{ o.textContent = cards.format(cards.compute(o.dataset.formula,values)); });
    } else if (card.matches(".vc-choice,.vc-form")) {
      if (input.type==="radio") all(card,"input").forEach(x=>{ x.checked=x===input; });
      const button = card.querySelector(".vc-send");
      button.disabled = !reply(card) || !sender(button);
    } else if (input.matches(".vc-filter")) {
      all(card,"tbody tr").forEach(tr=>{ tr.hidden = !tr.textContent.toLocaleLowerCase().includes(input.value.toLocaleLowerCase()); });
    }
  });
  document.addEventListener("change",e=>{
    if (e.target.matches(".vc-checklist input")) change(e.target.closest(".vc-row"),false);
  });
  document.addEventListener("click",e=>{
    const button = e.target.closest(".jv-card button");
    if (!button) return;
    const card = button.closest(".jv-card");
    if (button.matches(".vc-add")) change(button.closest(".vc-row"),true);
    if (button.matches(".vc-send")) {
      const send = sender(button), text = reply(card);
      if (send && text) { button.disabled=true; send(text,button); }
    }
    if (button.matches("th button")) {
      const th = button.parentNode, col = th.cellIndex, body = card.querySelector("tbody");
      const desc = th.getAttribute("aria-sort")==="ascending";
      all(card,"th").forEach(h=>h.removeAttribute("aria-sort"));
      th.setAttribute("aria-sort", desc ? "descending":"ascending");
      const collator = new Intl.Collator(undefined,{numeric:true});
      const sorted = all(body,"tr").sort((a,b)=>{
        const x = a.cells[col].textContent, y = b.cells[col].textContent;
        const cmp = x && y && isFinite(x) && isFinite(y) ? Number(x)-Number(y) : collator.compare(x,y);
        return desc ? -cmp : cmp;
      });
      body.append(...sorted);
    }
  });
})();
