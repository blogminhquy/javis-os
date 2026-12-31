/* workspace-member.js - the Partners page (workspace.js) of an account that is not the owner (2026-12-31).

   The page is ONE file for the owner and for every account: workspace.js asks `M()` where the two differ and takes the
   answer from here. This file holds only that difference: the account's own routes (server/routes/member_agents.py),
   the card of a partner it may use but not edit, the card of a workflow, and the partners of its other brains. What only
   the owner has (Auto, jobs, mute, editing tags, import, Store, documents, running a workflow) has no route here; the
   page does not draw it (console.css `.is-member`). Every right is checked again by the server on each call.

   `rows`, `elsewhere`, `cardHtml`, `workflowHtml` are pure and tested in node (tests/js/test_workspace_member.js).
   No em dash here. */
(function (root) {
  "use strict";
  function t(k, v) { return root && root.t ? root.t(k, v) : k; }
  function ic(n, o) { return root && root.ic ? root.ic(n, o) : ""; }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]; }); }
  function avatar(a, size) { return root && root.JavisAvatar ? root.JavisAvatar.html(a, size) : ic("bot"); }

  async function read(url, fresh) { return (await fetch(url, fresh ? { cache: "no-store" } : undefined)).json(); }
  async function post(url, body) {
    try {
      var r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      var d = await r.json();
      return d && typeof d === "object" ? d : {};
    } catch (e) { return {}; }
  }

  // GET /me/agents of one brain as the page keeps it. A brain this account may not open holds nothing for it.
  function rows(d, brain) {
    if (d && d.ok === false) return { brain: "", can: {}, agents: [], workflows: [], un: {}, jc: {} };
    if (!d || !Array.isArray(d.agents) || !Array.isArray(d.workflows)) throw new Error((d && d.error) || "list");
    var un = {}, jc = {};
    d.agents.forEach(function (a) {
      if (a.unread) un[a.slug] = { n: a.unread, last_at: a.last_chat_at };
      if (a.running) jc[a.slug] = { chatting: true };
    });
    return { brain: d.brain_path || brain, can: d.can || {}, agents: d.agents, un: un, jc: jc,
             workflows: d.workflows.filter(function (w) { return w.status === "active" || w.mine; }) };
  }
  // The partners of the OTHER brains (GET /me/agents?brain=*). One a Sub Brain reads from its main brain is the same
  // partner in both (`home` is the brain its file is in), so it is not named twice.
  function elsewhere(d, brain, here) {
    var own = {};
    (here || []).forEach(function (a) { own[a.home + "|" + a.slug] = true; });
    return ((d && d.agents) || []).filter(function (x) {
      return x.brain_ui && x.brain_path !== brain && !own[x.home + "|" + x.slug];
    });
  }

  function chips(list) {
    return '<div class="wm-chips">' + list.map(function (x) { return "<span>" + esc(x) + "</span>"; }).join("") + "</div>";
  }
  // A partner of the owner's: what it is and what it can do, not what it was told.
  function cardHtml(a) {
    var skills = a.skill_names || [], tags = a.tags || [];
    return '<div class="wm-card">' + avatar(a, 72) + "<h3>" + esc(a.name) + "</h3>" +
      (a.role ? "<p>" + esc(a.role) + "</p>" : "") + "</div>" +
      (tags.length ? '<div class="ws-rtitle">' + esc(t("ws.tags_aria")) + "</div>" + chips(tags) : "") +
      (skills.length ? '<div class="ws-rtitle">' + esc(t("ws.member_skills")) + "</div>" + chips(skills) : "") +
      '<p class="wm-note">' + ic("lock") + " " + esc(t("ws.member_view_only")) + "</p>";
  }
  // A workflow: its steps and who does each. `agentOf(slug)` gives a partner of the list.
  function workflowHtml(w, agentOf) {
    var steps = w.steps || [];
    return '<div class="wm-wf"><div class="wm-card">' + ic("workflow", { size: "34px" }) + "<h3>" + esc(w.name) + "</h3>" +
      (w.role ? "<p>" + esc(w.role) + "</p>" : "") + "</div>" +
      '<p class="wm-note">' + ic(w.pending ? "clock" : "lock") + " " + esc(t(w.pending ? "ws.member_wf_pending" : "ws.member_wf_owner")) + "</p>" +
      '<div class="ws-steps">' + steps.map(function (s, i) {
        var a = s.agent ? agentOf(s.agent) : null;
        return '<div class="ws-step"><span class="ws-num">' + (i + 1) + "</span><strong>" +
          esc(s.name || t("ws.step_n", { n: i + 1 })) + "</strong>" +
          (a ? '<div class="ws-who">' + avatar(a, 26) + " " + esc(a.name || s.agent) + "</div>" : "") + "</div>";
      }).join("") + "</div></div>";
  }

  var api = { rows: rows, elsewhere: elsewhere, cardHtml: cardHtml, workflowHtml: workflowHtml,
    load: async function (brain, skip, fresh) { return rows(await read("/me/agents?brain=" + encodeURIComponent(brain) + (skip || ""), fresh), brain); },
    loadElsewhere: async function (brain, here) { return elsewhere(await read("/me/agents?brain=*"), brain, here); },
    detail: function (brain, slug) { return read("/me/agents/get?brain=" + encodeURIComponent(brain) + "&slug=" + encodeURIComponent(slug || "")); },
    save: function (brain, form) { return post("/me/agents/save", Object.assign({ brain: brain }, form)); },
    pin: function (brain, what, slug, on) { return post("/me/agents/pin", { brain: brain, what: what, slug: slug, on: on }); },
    remove: function (brain, what, slug) { return post("/me/agents/delete", { brain: brain, what: what, slug: slug }); },
    newChat: function (brain, slug) { return post("/me/sessions/new", { brain: brain, agent: slug }); },
    newest: function (brain, channel) {
      return read("/me/sessions?brain=" + encodeURIComponent(brain) + "&channel=" + encodeURIComponent(channel) + "&limit=1");
    } };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.JavisWorkspaceMember = api;
})(typeof window !== "undefined" ? window : null);
