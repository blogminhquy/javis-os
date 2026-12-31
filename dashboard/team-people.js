/* team-people.js - the people of a team on the Team page (2026-12-31).

   The Team page (teams.js) is one page for everybody. This file draws what exists only once a team has more people than
   the owner: their messages, the answers AI coworkers gave them, the lines about who came and went, the files they sent,
   and in the panel the lists of people and coworkers, the switch for new messages and what somebody who is not the owner
   sees of the jobs. With no pack that adds people none of it is on screen.

   Pure: data in, HTML out, no request and no DOM. teams.js keeps the state, calls the server and handles the presses.
   What a person may do is decided by the server on every call (server/team_access.py); here a right only decides
   whether a button is drawn. Names and messages come from people, so everything goes through esc().

   make(kit): the helpers of teams.js it draws with (tw, esc, ic, personAva, agentAva, timeHtml, mdBody, marks, quoteHtml,
   splitQuote, clamp, fileUrl, sizeText). */
(function () {
  "use strict";

  var EVENT_ICON = { created: "users", renamed: "pencil", joined: "user-plus", left: "log-out", removed: "log-out",
    lead: "star", member: "user" };
  var SEARCH_FROM = 8;          // the "Add people" list gets a search box from this many names on

  function make(K) {
    var tw = K.tw, esc = K.esc, ic = K.ic;

    // ---- who is who ----

    // The people and coworkers of `team`: [{key, name, person, ...}]. `key` is what @ and the page use: "u:<account id>"
    // for a person, the agent's own key for a coworker.
    function people(team) { return (team && team.people_on && team.people) || []; }
    function others(team) { return people(team).filter(function (p) { return !p.you; }); }
    function nameOf(p) { return p.name || (p.role === "owner" ? tw("teams.people.owner") : p.user_id); }
    // Everybody a message can name with @: the coworkers as they are, the people after them.
    function pool(team) {
      return ((team && team.members) || []).concat(others(team).map(function (p) {
        return { agent_key: "u:" + p.user_id, name: nameOf(p), avatar_url: p.avatar, person: true, status: "active",
          title: p.role === "owner" ? tw("teams.people.owner") : p.role === "lead" ? tw("teams.people.lead") : "" };
      }));
    }
    function me(team) { return people(team).filter(function (p) { return p.you; })[0] || null; }

    function badge(cls, icon, key) {
      return '<span class="tm-role tm-tagged tm-tagged-' + cls + '">' + ic(icon) + "<span>" + esc(tw(key)) + "</span></span>";
    }
    function roleTag(role) {
      return role === "owner" ? badge("owner", "star", "teams.people.owner") : role === "lead" ? badge("lead", "star", "teams.people.lead") : "";
    }
    function aiTag() { return badge("ai", "bot", "teams.ai.tag"); }

    // "4 người · 2 cộng sự" under the team's name.
    function counts(nPeople, nAi) {
      return tw("teams.head_n_people", { n: nPeople }) + (nAi ? " · " + tw("teams.head_n_ai", { n: nAi }) : "");
    }

    // ---- lines in the middle of the chat ----

    function eventHtml(m, hit) {
      return '<div class="tm-sys tm-event' + (hit ? " tm-msg-hit" : "") + '" data-mid="' + esc(m.id) + '">' +
        ic(EVENT_ICON[m.event] || "users") + "<span>" + esc(m.content) + "</span></div>";
    }
    // A message that was taken down: nobody's words any more, only who took down whose.
    function goneText(m) {
      var g = m.gone || {}, who = m.author_name || tw("teams.person"), by = g.name || tw("teams.person");
      if (g.mine) return g.own ? tw("teams.gone.mine") : tw("teams.gone.mine_of", { who: who });
      if (g.own) return tw("teams.gone.own", { who: who });
      return m.mine ? tw("teams.gone.of_you", { by: by }) : tw("teams.gone.of", { by: by, who: who });
    }
    function goneHtml(m, hit) {
      return '<div class="tm-sys tm-event tm-gone' + (hit ? " tm-msg-hit" : "") + '" data-mid="' + esc(m.id) + '">' + ic("undo-2") +
        "<span>" + esc(goneText(m)) + "</span></div>";
    }

    // ---- files ----

    // A file somebody sent in the chat: a picture shows itself, anything else is a chip. One without an id (sent before
    // it could be opened by others, or taken away since) is a name only.
    function fileHtml(f, teamId) {
      var name = f.name || tw("teams.people.file");
      if (!f.id) return '<span class="tm-file is-plain">' + ic(f.image ? "image" : "file-text") + "<span>" + esc(name) + "</span></span>";
      var url = K.fileUrl(teamId, f.id);
      if (f.image) {
        return '<a class="tm-file is-img jv-img-link" href="' + esc(url) + '" data-img-ten="' + esc(name) + '" target="_blank" rel="noopener" title="' +
          esc(tw("chat.att_zoom")) + '"><img src="' + esc(url) + '" alt="' + esc(name) + '" loading="lazy" onerror="jvImgGone(this)"><span>' +
          esc(name) + "</span></a>";
      }
      return '<a class="tm-file" href="' + esc(url) + '&dl=1" target="_blank" rel="noopener" title="' + esc(name) + '">' + ic("file-text") +
        "<span>" + esc(name) + "</span></a>";
    }
    function filesHtml(files, teamId) {
      return (files || []).length ? '<div class="tm-files">' + files.map(function (f) { return fileHtml(f, teamId); }).join("") + "</div>" : "";
    }

    // ---- messages ----

    // Is `m` a person's message that names whoever reads this page?
    function namesMe(m, ctx) {
      var ids = (m.meta || {}).people;
      return !!((m.author_kind === "member" || m.author_kind === "owner") && !m.mine && !m.agent && ctx.me && Array.isArray(ids) && ids.indexOf(ctx.me) >= 0);
    }

    // `extra`: one more button the page adds (give this as a task).
    function acts(m, ctx, extra) {
      var id = esc(m.id);
      var one = function (attr, icon, key) {
        return '<button type="button" class="tm-hact" ' + attr + ' aria-label="' + esc(tw(key)) + '" title="' + esc(tw(key)) + '">' + ic(icon) + "</button>";
      };
      return '<div class="tm-hacts">' + K.timeHtml(m) + (ctx.readOnly ? "" : one('data-reply="' + id + '"', "quote", "teams.msg_reply")) +
        one('data-copy="' + id + '"', "copy", "teams.copy") + (ctx.readOnly ? "" : extra || "") + (m.down ? one('data-takedown="' + id + '"', "undo-2", "teams.takedown") : "") + "</div>";
    }

    // The words of a person: never markdown, so nothing typed can look like a card or a button. The quote on top, the @
    // names, "Show more" on a long one.
    function words(m, ctx, open) {
      var cut = K.splitQuote(m.content), text = String(cut.rest == null ? "" : cut.rest);
      var long = K.isLong(text), at = K.marks(esc(text).replace(/\n/g, "<br>"), ctx);
      return (cut.quote ? K.quoteHtml(cut.quote) : "") + (text ? '<div class="tm-text utext' + (long && !open ? " clamped" : "") + '">' + at.html +
        "</div>" + (long ? K.clamp(!!open) : "") : "");
    }

    // `ctx`: {members, people, me, readOnly, teamId, prev}.
    function messageHtml(m, ctx, hit, open, extra) {
      ctx = ctx || {};
      var ai = m.author_kind === "member" && m.agent ? m.agent : null, mine = !!m.mine && !ai;
      var who = ai ? (ai.name || tw("teams.ai.tag")) : (m.author_name || m.author_ref || tw("teams.person"));
      var asks = namesMe(m, ctx), head = "";
      if (!mine) {
        head = '<div class="tm-head"><span class="tm-who">' + esc(who) + "</span>" + (ai ? aiTag() : m.author_role === undefined
          // An older server says nothing about roles: the plain mark of a signed-in person, as before.
          ? '<span class="tm-role tm-person">' + ic("user") + esc(tw("teams.person")) + "</span>" : roleTag(m.author_role)) +
          (asks ? '<span class="tm-asks">' + ic("at-sign") + esc(tw("teams.people.names_you")) + "</span>" : "") + "</div>";
      }
      var body;
      if (ai) {
        var by = m.asked_by || {};
        body = (Number(m.reply_to) && Number(m.reply_to) !== Number(ctx.prev) ? K.replyRef(m, ctx) : "") + K.mdBody(m, ctx) +
          (m.failed ? '<div class="tm-late">' + ic("triangle-alert") + "<span>" + esc(m.failed) + "</span></div>" : "") +
          '<div class="tm-by">' + ic("shield") + "<span>" + esc(by.you ? tw("teams.ai.by_you") : tw("teams.ai.by", { name: by.name || tw("teams.person") })) +
          "</span></div>";
      } else body = words(m, ctx, open) + filesHtml((m.meta || {}).files, ctx.teamId);
      var pinned = (m.meta || {}).decision ? '<div class="tm-foot"><span class="tm-decision">' + ic("pin") + esc(tw("teams.decision_pinned")) + "</span></div>" : "";
      var face = mine ? "" : ai ? K.agentAva(Object.assign({}, ai, { name: who }), 28) : K.personAva(who, m.author_avatar);
      return '<div class="tm-msg ' + (mine ? "tm-msg-owner tm-msg-own" : "tm-msg-agent tm-msg-person") + (ai ? " tm-msg-ai" : "") +
        (asks ? " tm-msg-asks" : "") + (hit ? " tm-msg-hit" : "") + '" data-mid="' + esc(m.id) + '">' + face +
        '<div class="tm-col"><div class="tm-bubble">' + head + body + pinned + "</div>" + acts(m, ctx, extra) + "</div></div>";
    }

    // ---- the panel: who is in the team ----

    function section(icon, key, n) {
      return '<h3 class="tm-ph">' + ic(icon) + "<span>" + esc(tw(key)) + '</span><span class="tm-ph-n">' + n + "</span></h3>";
    }

    // The people. `ui`: {open: the row that is open, adding: the list of who may be added is open, add: [{user_id, name}]
    // or null while it is read, query, busy: the account id being changed}. `can`: {people, manage}.
    function peopleHtml(team, ui, can) {
      ui = ui || {}; can = can || {};
      var list = people(team), all = !!team.everywhere, still = team.status === "archived";
      var h = section("users", "teams.people.title", list.length) + '<div class="tm-plist">' + list.map(function (p) {
        var owner = p.role === "owner", lead = p.role === "lead";
        var promote = can.manage && !owner && !still, out = p.remove && !all && !still;
        var more = (promote || out) && !(p.you && !promote);
        var open = more && ui.open === p.user_id;
        var name = p.you ? tw("teams.people.you", { name: nameOf(p) }) : nameOf(p);
        var line = K.personAva(nameOf(p), p.avatar) + '<span class="tm-mtext"><span class="tm-mname">' + esc(name) + "</span></span>" +
          (owner || lead ? '<span class="tmp-badge">' + esc(tw(owner ? "teams.people.owner" : "teams.people.lead")) + "</span>" : "");
        return '<div class="tm-mrow">' + (more
          ? '<button type="button" class="tm-mhead" data-person="' + esc(p.user_id) + '" aria-expanded="' + (open ? "true" : "false") + '">' + line +
            '<span class="tm-chev" aria-hidden="true">' + ic("chevron-down") + "</span></button>"
          : '<div class="tm-mhead tm-mhead-static">' + line + "</div>") +
          (open ? '<div class="tm-pacts">' + (promote ? '<button type="button" class="ws-btn" data-person-role="' + (lead ? "member" : "lead") + '" data-uid="' +
            esc(p.user_id) + '"' + (ui.busy ? " disabled" : "") + ">" + ic("star") + "<span>" + esc(tw(lead ? "teams.people.unlead" : "teams.people.make_lead")) +
            "</span></button>" : "") + (out ? '<button type="button" class="ws-btn tm-danger" data-person-out="' + esc(p.user_id) + '"' + (ui.busy ? " disabled" : "") +
            ">" + ic("log-out") + "<span>" + esc(tw("teams.people.remove")) + "</span></button>" : "") + "</div>" : "") + "</div>";
      }).join("") + "</div>";
      if (all) return h + '<p class="tm-pnote">' + ic("info") + "<span>" + esc(tw("teams.people.everywhere")) + "</span></p>";
      if (!can.people || still) return h;
      return h + '<button type="button" class="ws-btn tm-wide" data-people-add="1" aria-expanded="' + (ui.adding ? "true" : "false") + '">' + ic("user-plus") +
        "<span>" + esc(tw("teams.people.add")) + "</span></button>" + (ui.adding ? addHtml(ui) : "");
    }

    function addHtml(ui) {
      if (!ui.add) return '<p class="tm-pnote pg-loading" role="status">' + esc(tw("common.loading")) + "</p>";
      if (!ui.add.length) return '<p class="tm-pnote">' + ic("info") + "<span>" + esc(tw("teams.people.add_none")) + "</span></p>";
      return '<div class="tm-addbox">' + (ui.add.length >= SEARCH_FROM ? '<label class="tm-jb-search">' + ic("search") + '<input type="search" class="tm-padd-q" value="' +
        esc(ui.query || "") + '" placeholder="' + esc(tw("teams.people.search")) + '" aria-label="' + esc(tw("teams.people.search")) + '"></label>' : "") +
        '<div class="tm-padd">' + addRows(ui) + "</div></div>";
    }
    function addRows(ui) {
      var want = K.fold(ui.query || "").trim();
      var rows = (ui.add || []).filter(function (p) { return !want || K.fold(p.name || p.user_id).indexOf(want) >= 0; });
      if (!rows.length) return '<p class="tm-pnote">' + esc(tw("teams.people.search_none")) + "</p>";
      return rows.map(function (p) {
        return '<button type="button" class="tm-mhead" data-person-add="' + esc(p.user_id) + '"' + (ui.busy ? " disabled" : "") + ">" +
          K.personAva(p.name || p.user_id, p.avatar || "") + '<span class="tm-mtext"><span class="tm-mname">' + esc(p.name || p.user_id) + "</span></span>" +
          '<span class="tm-padd-go">' + ic("plus") + "</span></button>";
      }).join("");
    }

    // The AI coworkers as somebody who is not the owner sees them. `can.agents`: they run the brain, so they may put
    // coworkers in, take them out and pick the deputy.
    function agentsHtml(team, ui, can) {
      ui = ui || {}; can = can || {};
      var list = (team.members || []).filter(function (m) { return !m.status || m.status === "active"; });
      if (!list.length && !can.agents) return "";
      return section("bot", "teams.ai.title", list.length) + '<div class="tm-plist">' + list.map(function (m) {
        var lead = m.agent_key === team.leader_key, open = can.agents && ui.open === "a:" + m.agent_key;
        var line = K.agentAva(m, 34) + '<span class="tm-mtext"><span class="tm-mname">' + esc(m.name || m.slug) + "</span></span>" +
          (lead ? '<span class="tmp-badge">' + esc(tw("teams.leader")) + "</span>" : "");
        return '<div class="tm-mrow">' + (can.agents
          ? '<button type="button" class="tm-mhead" data-person="a:' + esc(m.agent_key) + '" aria-expanded="' + (open ? "true" : "false") + '">' + line +
            '<span class="tm-chev" aria-hidden="true">' + ic("chevron-down") + "</span></button>"
          : '<div class="tm-mhead tm-mhead-static">' + line + "</div>") +
          (open ? '<div class="tm-pacts"><button type="button" class="ws-btn" data-leader="' + (lead ? "" : esc(m.agent_key)) + '">' + ic("star") + "<span>" +
            esc(tw(lead ? "teams.remove_leader" : "teams.make_leader")) + '</span></button><button type="button" class="ws-btn tm-danger" data-remove="' +
            esc(m.agent_key) + '">' + ic("log-out") + "<span>" + esc(tw("teams.remove")) + "</span></button></div>" : "") + "</div>";
      }).join("") + "</div>" + (can.agents ? addAgentHtml() : "");
    }
    function addAgentHtml() {
      return '<button type="button" class="ws-btn tm-wide tm-add-open">' + ic("plus") + "<span>" + esc(tw("teams.ai.add")) + "</span></button>";
    }

    // The place where an installed pack draws its part of a team's settings (page-slots.js, "team.settings").
    function slotHtml() { return '<div class="tm-packslot" data-page-slot="team.settings"></div>'; }

    function notifyHtml(team) {
      return '<label class="tm-onerow"><span>' + ic(team.muted ? "bell-off" : "bell") + esc(tw("teams.people.notify")) + '</span><input type="checkbox" role="switch" class="tm-switch" data-notify="1"' +
        (team.muted ? "" : " checked") + "></label>";
    }

    // The Team tab of somebody who is not the owner. Whoever runs the team sees the same order as the owner; for
    // everybody else what the team gives them comes first.
    function tabHtml(team, ui) {
      var may = team.may || {}, run = !!may.manage, still = team.status === "archived";
      var who = '<section class="tm-sec tm-ppl">' + peopleHtml(team, ui, may) + agentsHtml(team, ui, { agents: run && !still && !!(ui || {}).brainMine }) + "</section>";
      var own = (team.inside ? notifyHtml(team) : "");
      var form = !run ? "" : '<section class="tm-sec tm-ppl"><h3 class="tm-ph">' + ic("settings") + "<span>" + esc(tw("teams.people.settings")) + '</span></h3><form class="tm-form" onsubmit="return false">' +
        '<label class="tm-field"><span>' + esc(tw("teams.name")) + '</span><input name="tm-set-name" data-team-field="name" value="' + esc(team.name) + '"' + (still ? " disabled" : "") + "></label>" +
        '<label class="tm-field"><span>' + esc(tw("teams.description")) + '</span><textarea name="tm-set-desc" data-team-field="description" rows="2"' + (still ? " disabled" : "") + ">" +
        esc(team.description) + "</textarea></label></form></section>";
      var end = (team.leave && team.inside ? '<button type="button" class="ws-btn tm-wide" data-team-leave="1">' + ic("log-out") + "<span>" + esc(tw("teams.people.leave")) + "</span></button>" : "") +
        (run && !team.everywhere ? (still
          ? '<button type="button" class="ws-btn tm-wide" data-team-unarchive="1">' + ic("archive-restore") + "<span>" + esc(tw("teams.unarchive_team")) + "</span></button>"
          : '<button type="button" class="ws-btn tm-wide tm-danger" data-team-archive="1">' + ic("archive") + "<span>" + esc(tw("teams.archive_team")) + "</span></button>") +
          '<button type="button" class="ws-btn tm-wide tm-danger" data-delete-team="' + esc(team.team_id) + '">' + ic("trash-2") + "<span>" + esc(tw("teams.delete_team")) + "</span></button>" : "");
      return (run ? own + who + slotHtml() + form : slotHtml() + own + who) + (end ? '<div class="tm-ends">' + end + "</div>" : "");
    }

    // ---- the jobs, as somebody who is not the owner sees them: what, who and where it stands, nothing to press ----

    function jobRow(t, state, members) {
      var icon = { run: "loader", wait: "clock", hold: "pause", done: "circle-check", off: "circle-x" }[state];
      var who = (t.agents || []).map(function (s) {
        var m = (members || []).filter(function (x) { return x.slug === s; })[0];
        return m ? K.agentAva(m, 22) + "<span>" + esc(m.name || s) + "</span>" : "";
      }).join("");
      return '<li class="tm-sj"><span class="tm-sj-ic is-' + state + '">' + ic(icon) + '</span><span class="tm-sj-main"><span class="tm-sj-t">' + esc(t.title) + "</span>" +
        (who ? '<span class="tm-sj-who">' + who + "</span>" : "") + (state === "hold" ? '<span class="tm-sj-who">' + esc(tw("teams.people.job_hold")) + "</span>" : "") + "</span></li>";
    }
    function jobsHtml(queue, members) {
      var qq = queue || {}, h = "";
      [["running", "run", "teams.queue_running"], ["blocked", "hold", "teams.people.jobs_hold"], ["waiting", "wait", "teams.queue_waiting"]].forEach(function (g) {
        var list = qq[g[0]] || [];
        if (list.length) h += '<div class="tm-qhead tm-jb-h">' + esc(tw(g[2])) + ' <span class="tm-qn">' + list.length + '</span></div><ul class="tm-sjl">' +
          list.map(function (t) { return jobRow(t, g[1], members); }).join("") + "</ul>";
      });
      var done = qq.finished || [];
      if (done.length) h += '<div class="tm-qhead tm-jb-h">' + esc(tw("teams.queue_finished")) + ' <span class="tm-qn">' + done.length + '</span></div><ul class="tm-sjl">' +
        done.map(function (t) { return jobRow(t, t.cancelled ? "off" : "done", members); }).join("") + "</ul>";
      return h || '<div class="tm-empty">' + esc(tw("teams.queue_empty")) + "</div>";
    }
    // The pill above the message box while coworkers work, for somebody who is not the owner.
    function stripHtml(queue, members, open) {
      var runs = (queue || {}).running || [];
      if (!runs.length) return "";
      var head = tw("teams.strip.head_run", { n: runs.length });
      return '<button type="button" class="bg-pill" data-strip="1" aria-haspopup="dialog" aria-controls="tm-strip-pop" aria-expanded="' + (open ? "true" : "false") + '" title="' + esc(head) + '">' +
        '<span class="bg-dot" aria-hidden="true"></span><span class="bg-pill-txt">' + esc(runs[0].title) + "</span>" + (runs.length > 1 ? '<span class="bg-pill-more">+' + (runs.length - 1) + "</span>" : "") +
        '<span class="bg-caret" aria-hidden="true"></span></button><div class="bg-pop" id="tm-strip-pop" role="dialog" aria-label="' + esc(head) + '"' + (open ? "" : " hidden") +
        '><div class="bg-pop-head"><span class="bg-dot" aria-hidden="true"></span><span>' + esc(head) + '</span></div><ul class="tm-sjl">' +
        runs.slice(0, 3).map(function (t) { return jobRow(t, "run", members); }).join("") + '</ul><button type="button" class="bg-open" data-open-jobs="1">' + esc(tw("teams.strip.open")) + "</button></div>";
    }

    // ---- what was shared in the chat ----

    // Pictures, files and links of `got` ({files, links}); null while they are read. `mine`: drawn on the owner's Info
    // tab under their own documents, so only what people sent and only when there is some.
    function sharedHtml(got, teamId, mine) {
      if (!got) return mine ? "" : '<p class="tm-sub pg-loading">' + esc(tw("common.loading")) + "</p>";
      var imgs = (got.files || []).filter(function (f) { return f.image; }), docs = (got.files || []).filter(function (f) { return !f.image; });
      var links = got.links || [];
      var h = "";
      if (imgs.length) {
        h += '<section class="tm-info-sec"><h4>' + esc(tw(mine ? "teams.people.sent_images" : "teams.info_images", { n: imgs.length })) + '</h4><div class="tm-info-imgs">' + imgs.map(function (f) {
          var url = K.fileUrl(teamId, f.id);
          return '<a class="jv-img-link" href="' + esc(url) + '" data-img-ten="' + esc(f.name) + '" target="_blank" rel="noopener" title="' + esc(f.name + " · " + f.by) + '"><img src="' + esc(url) +
            '" alt="" loading="lazy" onerror="jvImgGone(this)"></a>';
        }).join("") + "</div></section>";
      }
      if (docs.length || !mine) {
        h += '<section class="tm-info-sec"><h4>' + esc(tw(mine ? "teams.people.sent_files" : "teams.info_files", { n: docs.length })) + "</h4>" + (docs.length ? '<ul class="tm-info-list tm-as-list">' +
          docs.map(function (f) {
            return '<li class="tm-as-row">' + K.fileTile(f.name) + '<span class="tm-as-main"><a class="tm-as-name" href="' + esc(K.fileUrl(teamId, f.id)) + '&dl=1" target="_blank" rel="noopener" title="' +
              esc(f.name) + '"><span>' + esc(f.name) + '</span></a><span class="tm-as-meta">' + esc([f.you ? tw("teams.you") : f.by, K.sizeText(f.size)].filter(Boolean).join(" · ")) + "</span></span></li>";
          }).join("") + "</ul>" : '<p class="tm-sub">' + esc(tw("teams.info_no_files")) + "</p>") + "</section>";
      }
      if (!mine) {
        h += '<section class="tm-info-sec"><h4>' + esc(tw("teams.info_links", { n: links.length })) + "</h4>" + (links.length ? '<ul class="tm-info-list tm-as-list">' +
          links.map(K.linkRow).join("") + "</ul>" : '<p class="tm-sub">' + esc(tw("teams.info_no_links")) + "</p>") + "</section>";
      }
      return h;
    }

    return { people: people, others: others, pool: pool, me: me, nameOf: nameOf, counts: counts, roleTag: roleTag, aiTag: aiTag, eventHtml: eventHtml, goneHtml: goneHtml, goneText: goneText,
      fileHtml: fileHtml, filesHtml: filesHtml, namesMe: namesMe, messageHtml: messageHtml, peopleHtml: peopleHtml, addRows: addRows, agentsHtml: agentsHtml, addAgentHtml: addAgentHtml,
      sectionHtml: section, slotHtml: slotHtml, tabHtml: tabHtml, jobsHtml: jobsHtml, stripHtml: stripHtml, sharedHtml: sharedHtml };
  }

  var api = { make: make, SEARCH_FROM: SEARCH_FROM };
  if (typeof window !== "undefined") window.JavisTeamPeople = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
