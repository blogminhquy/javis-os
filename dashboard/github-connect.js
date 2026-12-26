/* github-connect.js - GitHub inside chat, phase G1 (0.362.0, docs/dev/2026-10-github-trong-chat-spec.md).
 *
 * Three pieces, one module:
 *   1. The GitHub card on the Apps page. It is built into Javis (owner, 2026-10-27): always shown, connected
 *      or not, no Store pack. Connect with a token, or reuse the brain-backup token after the server checks it.
 *      The card also lists the repos cloned in this brain, each with "Remove from brain" (the clone only; GitHub
 *      is never touched, and the server refuses while work would be lost).
 *   2. "GitHub repo" in the composer's + menu: pick one or more repos for the open conversation. On an empty chat the
 *      choice is held until the first message mints the session id (app.js calls claimPending), like a pinned folder.
 *   3. A chip next to the pinned-folder chip naming the attached repos; it opens the same panel.
 * The server never sends a token back. Pure helpers are exported for node tests. Never use the em dash here.
 */
(function () {
  "use strict";

  // ---- pure helpers ----
  function chipText(names, max) {
    var list = (names || []).filter(Boolean);
    if (!list.length) return "";
    var first = String(list[0]).split("/").pop();
    if (first.length > max) first = first.slice(0, max - 1) + "…";
    return first + (list.length > 1 ? " +" + (list.length - 1) : "");
  }
  // The picker as drawn: chosen repos first ("Selected"), then the rest. A chosen repo the list lacks stays listed
  // while the search box is empty, so it can always be removed.
  function splitRows(items, chosen, query) {
    var list = (items || []).slice();
    if (!String(query || "").trim()) {
      (chosen || []).forEach(function (n) {
        if (!list.some(function (x) { return x.full_name === n; })) list.unshift({ full_name: n, cloned: true });
      });
    }
    var sel = [], rest = [];
    list.forEach(function (r) { ((chosen || []).indexOf(r.full_name) >= 0 ? sel : rest).push(r); });
    return { selected: sel, rest: rest, all: sel.concat(rest) };
  }
  // A removal the server refused because work would be lost: the question asked on that row, and the word on its
  // "remove anyway" button. Uncommitted edits are deleted for good; unpushed commits stay on the chat's local branch.
  function askSpec(q) {
    var unpushed = !!q && q.risk === "unpushed";
    return { text: unpushed ? "gh.ask_unpushed" : "gh.ask_dirty", go: unpushed ? "gh.ask_go" : "gh.ask_drop", n: (q && q.count) || 0 };
  }
  // The X of the chip removes what the chip names: one repo by name, several by count.
  function removeLabel(names) {
    var list = (names || []).filter(Boolean);
    return list.length > 1 ? { key: "gh.remove_all", vars: { n: list.length } } : { key: "gh.remove_chat", vars: { name: list[0] || "" } };
  }

  // Icon of a conversation (spec 12.1): server state -> what to draw. Pure so node tests can check every state.
  function iconSpec(ic) {
    if (!ic || !ic.state) return null;
    // Older servers also report an idle open PR as working with zero active jobs.
    var state = ic.state === "working" && ic.running === 0 ? "open" : ic.state;
    var key = { working: "gh.st_working", open: "gh.in_pr_open", ready: "gh.st_ready", merged: "gh.st_merged", broken: "gh.st_broken" }[state];
    if (!key) return null;
    return { cls: "gh-st gh-" + state + (ic.merged_warning ? " gh-warn" : "") + (ic.sub ? " gh-sub-" + ic.sub : ""),
      key: key, count: state === "working" && ic.running > 1 ? ic.running : 0,
      subKey: ic.merged_warning ? "gh.st_post_red" : (ic.sub ? "gh.sub_" + ic.sub : "") };
  }

  // The git step before connecting (owner, 09/11/2026): one answer of /github/git -> what the dialog shows.
  //   ready      git is here, go on to the sign-in form
  //   installing / wait_user (macOS: Apple's dialog waits for a press on Install)
  //   failed     Javis tried and could not; manual  Javis cannot install here (Linux without root or sudo)
  function gitPhase(g) {
    if (!g || g.ok === false) return "error";
    if (g.has_git) return "ready";
    if (g.install === "installing") return g.wait_user ? "wait_user" : "installing";
    if (!g.can_install) return "manual";
    return "failed";
  }

  // What one answer of GET /github/status says (owner, 22/11/2026). Only a real answer of the server ({ok: true,
  // connected: true|false}) may say "not connected". A network error, an expired Javis session (401), a page that is
  // not JSON or no answer at all says nothing about GitHub: the screens show "Could not check" and a retry. Before,
  // they drew all of those as "Not connected", and after the account takeover the owner could not tell which it was.
  //   on / off / unknown
  function statusState(st) {
    if (!st || st.ok === false || st.auth_required || typeof st.connected !== "boolean") return "unknown";
    return st.connected ? "on" : "off";
  }
  // The line under "Could not check": {key} of a text, or {text} the server sent.
  function unknownWhy(st) {
    if (st && st.auth_required) return { key: "gh.unknown_signed_out" };
    var e = st && typeof st.error === "string" && st.error !== "unauthorized" ? st.error : "";
    return e ? { text: e } : { key: "gh.err_net" };
  }

  var pure = { chipText: chipText, splitRows: splitRows, askSpec: askSpec, removeLabel: removeLabel, iconSpec: iconSpec,
    addToConnCount: addToConnCount, gitPhase: gitPhase, statusState: statusState, unknownWhy: unknownWhy };
  if (typeof module !== "undefined" && module.exports) module.exports = pure;
  if (typeof document === "undefined") return;

  function tw(k, v) { return window.t ? window.t(k, v) : k; }
  function whyText(st) { var w = unknownWhy(st); return w.text || tw(w.key); }
  // The "Connected" heading counts MCP accounts (data-n, drawn by console.js) plus what the built-in cards add,
  // each under its own data-* key (github-connect.js: data-gh, messenger-connect.js: data-fb), so neither card
  // overwrites the other's share. Returns the new total.
  function addToConnCount(key, n) {
    var cnt = document.getElementById("connCount");
    if (!cnt) return 0;
    cnt.setAttribute("data-" + key, String(n));
    var total = 0;
    for (var i = 0; i < cnt.attributes.length; i++) {
      if (cnt.attributes[i].name.indexOf("data-") === 0) total += parseInt(cnt.attributes[i].value, 10) || 0;
    }
    cnt.textContent = tw("cs.cn_account_n", { so: total });
    return total;
  }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function ic(n) { return typeof window.ic === "function" ? window.ic(n) : ""; }
  function infoBtn() { return window.JavisInfo ? window.JavisInfo.btn(tw("info.more")) : ""; }
  function infoBody(html) { return window.JavisInfo ? window.JavisInfo.body(html) : '<div class="info-body">' + html + "</div>"; }
  function chatBrain() { try { return (window.JavisSessions && window.JavisSessions.brain()) || "brain"; } catch (e) { return "brain"; } }
  function pageBrain() { try { return (window.currentBrainPath && window.currentBrainPath()) || chatBrain(); } catch (e) { return chatBrain(); } }
  function sid() { try { return (window.JavisSessions && window.JavisSessions.current()) || ""; } catch (e) { return ""; } }
  function narrow() { return !!(window.matchMedia && window.matchMedia("(max-width: 860px)").matches); }
  function api(url, body) {
    var opt = { credentials: "same-origin" };
    if (body) {
      var fd = new FormData();
      Object.keys(body).forEach(function (k) { fd.append(k, body[k] == null ? "" : body[k]); });
      opt.method = "POST"; opt.body = fd;
    }
    return fetch(url, opt).then(function (r) { return r.json().catch(function () { return { ok: false }; }); })
      .catch(function () { return { ok: false, error: tw("gh.err_net") }; });
  }
  var LOGO = '<svg class="cp-ic" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 .5a11.5 11.5 0 0 0-3.64 22.41c.58.1.79-.25.79-.56v-2c-3.2.7-3.88-1.37-3.88-1.37-.52-1.33-1.28-1.69-1.28-1.69-1.05-.71.08-.7.08-.7 1.16.08 1.77 1.2 1.77 1.2 1.03 1.77 2.7 1.26 3.36.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.29 1.19-3.1-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.17 1.18a11 11 0 0 1 5.78 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.11 3.05.74.81 1.19 1.84 1.19 3.1 0 4.42-2.69 5.39-5.26 5.68.41.36.78 1.06.78 2.14v3.17c0 .31.21.67.8.56A11.5 11.5 0 0 0 12 .5z"/></svg>';
  var CHECK = '<svg class="cp-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true"><path d="M5 12l5 5 9-10"/></svg>';
  function strokeIcon(shape, cls) {
    return '<svg' + (cls ? ' class="' + cls + '"' : "") +
      ' viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">' + shape + '</svg>';
  }
  var BRANCH = strokeIcon('<circle cx="6" cy="5" r="2.2"/><circle cx="6" cy="19" r="2.2"/><circle cx="18" cy="7" r="2.2"/><path d="M6 7.2v9.6M18 9.2c0 5-6 4-11 7.6"/>', "cp-ic");
  var CHEV = strokeIcon('<path d="M9 6l6 6-6 6"/>', "cp-chev");
  var BACK = strokeIcon('<path d="M15 6l-6 6 6 6"/>', "cp-ic");
  var PLUS = strokeIcon('<path d="M12 5v14M5 12h14"/>', "cp-ic");
  var XIC = '<svg class="cp-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';

  // ============================================================
  // 1. Apps page card
  // ============================================================
  var cardHost = null;
  function cardHtml(st, local) {
    var head = '<div class="prov-head"><span class="conn-ico gh-logo">' + LOGO + '</span><div class="prov-info"><div class="prov-name">GitHub' +
      infoBtn() + '</div><div class="prov-status j-clamp2">' + esc(st.connected ? tw("gh.card_desc") : tw("gh.not_connected")) +
      (st.connected && st.source === "backup" ? " · " + esc(tw("gh.uses_backup")) : "") +
      (st.connected && st.source === "app" ? " · " + esc(tw("gh.uses_app")) : "") + "</div>" + infoBody(esc(tw("gh.intro"))) + "</div></div>";
    var warn = st.connected && st.missing && st.missing.length
      ? '<div class="lv-note">' + esc(tw("gh.missing_scopes", { scopes: st.missing.join(", ") })) + "</div>" : "";
    if (st.connected && st.source === "app" && st.installs === 0) warn += '<div class="lv-note">' + esc(tw("gh.no_install")) + "</div>";
    // No git: Connect installs it first (setupGit), so the note only says so; a card already connected gets a button.
    var noGit = st.has_git === false ? '<div class="lv-note">' + esc(tw(st.connected ? "gh.no_git" : "gh.no_git_auto")) + "</div>" : "";
    // The repo list opens in a popup (owner, 28/10/2026, same as the bot cards on the Chatbot page): a brain can hold many
    // repos, and listing them inline stretched the Apps page. The card keeps one compact row with the counts.
    var repos = "";
    if (st.connected) {
      var chats = local.reduce(function (n, r) { return n + (r.chats || 0); }, 0);
      repos = local.length
        ? '<button type="button" class="cb-st gh-more" data-gh-repos aria-haspopup="dialog"><span class="cb-st-chips">' +
          '<span class="cb-st-chip">' + esc(tw("gh.repos_n", { n: local.length })) + "</span>" +
          (chats ? '<span class="cb-st-chip">' + esc(tw("gh.local_chats", { n: chats })) + "</span>" : "") + "</span>" +
          '<span class="cb-st-more">' + esc(tw("gh.view")) + " " + ic("chevron-right") + "</span></button>"
        : "";
    }
    // Like every other connection card: the account as a chip with a green dot (owner, 01/11/2026). Repos are picked
    // in the chat box, so "Pick repos for Javis" only shows while the app is on no account at all, when the chat list
    // would be empty.
    var acts = '<div class="conn-accounts">' + (st.connected
      ? '<span class="conn-chip gh-acc"><span class="cdot hok">●</span> ' + esc(st.login ? "@" + st.login : "GitHub") + "</span>" +
        (st.source === "app" && st.install_url && st.installs === 0 ? '<a class="conn-chip add" target="_blank" rel="noopener" href="' +
          esc(st.install_url) + '">' + esc(tw("gh.pick_repos")) + "</a>" : "") +
        (st.has_git === false ? '<button class="conn-chip add" type="button" data-gh-git>' + esc(tw("gh.git_install")) + "</button>" : "") +
        '<button class="conn-chip" type="button" data-gh-open>' + esc(tw(st.source === "app" ? "gh.change_account" : "gh.change_token")) + "</button>" +
        '<button class="conn-chip" type="button" data-gh-off>' + esc(tw("gh.disconnect")) + "</button>"
      : '<button class="conn-chip add" type="button" data-gh-open>＋ ' + esc(tw("gh.connect")) + "</button>") + "</div>";
    return '<div class="prov-card conn-card gh-card">' + head + warn + noGit + repos + acts + "</div>";
  }
  // The card when the check failed: "Could not check", the reason, and a retry. The connection count is left alone,
  // since nobody knows whether GitHub counts.
  function unknownCardHtml(st) {
    return '<div class="prov-card conn-card gh-card gh-unknown"><div class="prov-head"><span class="conn-ico gh-logo">' + LOGO +
      '</span><div class="prov-info"><div class="prov-name">GitHub</div><div class="prov-status j-clamp2">' + esc(tw("gh.status_unknown")) +
      "</div></div></div>" + '<div class="lv-note">' + esc(whyText(st)) + "</div>" +
      '<div class="conn-accounts"><button class="conn-chip" type="button" data-gh-retry>' + esc(tw("common.retry")) + "</button></div></div>";
  }
  async function loadCard(fresh) {
    if (!cardHost) return;
    var st = await api(fresh === true ? "/github/status?refresh=1" : "/github/status");
    if (!cardHost) return;
    if (statusState(st) === "unknown") {
      cardHost.innerHTML = unknownCardHtml(st);
      var again = cardHost.querySelector("[data-gh-retry]");
      if (again) again.onclick = function () { again.disabled = true; loadCard(true); };
      return;
    }
    var local = [];
    if (st.connected) {
      var l = await api("/github/local?brain=" + encodeURIComponent(pageBrain()));
      local = (l && l.items) || [];
    }
    cardHost.innerHTML = cardHtml(st, local);
    // A connected GitHub counts as a connection: in the heading, and the "nothing connected yet" line must not sit
    // under it.
    var total = addToConnCount("gh", st.connected ? 1 : 0);
    var empty = document.querySelector("#connList > .mp-empty");
    if (empty) empty.hidden = total > 0;
    var open = cardHost.querySelector("[data-gh-open]");
    if (open) open.onclick = function () { openForm(st); };
    var off = cardHost.querySelector("[data-gh-off]");
    if (off) off.onclick = async function () {
      if (!window.confirm(tw("gh.disconnect_q"))) return;
      await api("/github/disconnect", {});
      loadCard();
    };
    var more = cardHost.querySelector("[data-gh-repos]");
    if (more) more.onclick = function () { openRepos(local); };
    var gitBtn = cardHost.querySelector("[data-gh-git]");
    if (gitBtn) gitBtn.onclick = function () { setupGit(function () { window.JavisConnModal && window.JavisConnModal.close(); }); };
  }
  // One row per repo in the look of the Tasks page (owner, 06/11/2026): a card row with the repo, a meta line, the
  // auto-merge switch and a "..." menu for Checks, Numbers and Remove (the same sheet the Tasks page opens).
  function localRow(r) {
    var on = r.auto_merge !== false, parts = String(r.full_name).split("/"), repo = parts.pop(), owner = parts.join("/");
    return '<div class="gh-rrow' + (on ? "" : " off") + '"><span class="gh-rav">' + LOGO + "</span>" +
      '<div class="gh-rbody"><span class="gh-rti" title="' + esc(r.full_name) + '">' + (owner ? '<span class="gh-rown">' + esc(owner) + "/</span>" : "") +
      esc(repo) + "</span>" + '<span class="gh-rmeta"><span>' + ic("message-circle") + esc(tw("gh.local_chats", { n: r.chats || 0 })) + "</span>" +
      '<span data-gh-am class="' + (on ? "gh-on" : "") + '">' + BRANCH + esc(tw(on ? "gh.auto_merge" : "gh.auto_merge_off")) + "</span>" +
      (r.review && r.review.on ? '<span class="gh-on">' + ic("eye") + esc(tw("gh.review_on_meta")) + "</span>" : "") + "</span></div>" +
      '<button type="button" class="gh-sw" role="switch" aria-checked="' + on + '" aria-label="' + esc(tw("gh.auto_merge")) + '" title="' +
      esc(tw("gh.auto_merge")) + '" data-gh-auto="' + esc(r.full_name) + '"><span></span></button>' +
      '<button type="button" class="gh-dots" aria-label="' + esc(tw("gh.more")) + '" aria-haspopup="dialog" data-gh-menu="' + esc(r.full_name) + '">' +
      ic("ellipsis") + "</button></div>";
  }
  function reposHtml(local) {
    return '<div class="gh-rlist">' + local.map(localRow).join("") + "</div>";
  }
  // The "..." sheet of one repo, drawn over the dialog like the action sheet of the Tasks page.
  function repoSheet(name) {
    var host = document.createElement("div");
    host.className = "gh-sheet-host";
    host.innerHTML = '<div class="gh-sheet-scrim" data-gh-close></div><div class="gh-sheet" role="dialog" aria-modal="true" aria-label="' + esc(name) + '">' +
      '<div class="gh-sheet-h"><b>' + esc(name) + '</b><button type="button" class="gh-x" data-gh-close aria-label="' + esc(tw("gh.close")) + '">' + ic("x") + "</button></div>" +
      '<div class="gh-sheet-b"><button type="button" class="gh-mi" data-gh-checks="' + esc(name) + '">' + ic("terminal") + esc(tw("gh.checks")) + "</button>" +
      '<button type="button" class="gh-mi" data-gh-review="' + esc(name) + '">' + ic("eye") + esc(tw("gh.review")) + "</button>" +
      '<button type="button" class="gh-mi" data-gh-metrics="' + esc(name) + '">' + ic("chart-column") + esc(tw("gh.metrics")) + "</button>" +
      '<button type="button" class="gh-mi danger" data-gh-remove="' + esc(name) + '">' + ic("trash-2") + esc(tw("gh.remove_brain")) + "</button></div></div>";
    document.body.appendChild(host);
    function close() { host.remove(); document.removeEventListener("keydown", onKey, true); }
    function onKey(e) { if (e.key === "Escape") { e.stopPropagation(); close(); } }
    document.addEventListener("keydown", onKey, true);
    host.querySelectorAll("[data-gh-close]").forEach(function (b) { b.onclick = close; });
    var first = host.querySelector(".gh-mi");
    if (first) first.focus();
    return { el: host, close: close };
  }
  // The repos of this brain, one row each with its switches. Checks and Numbers open in the same dialog and come back here.
  function openRepos(local) {
    var M = window.JavisConnModal;
    if (!M) return;
    var back = function () { openRepos(local); };
    var m = M.open(M.head(esc(tw("gh.local_head", { n: local.length })) + infoBtn()) + '<div class="conn-form gh-local">' +
      infoBody(esc(tw("gh.local_how"))) + reposHtml(local) +
      '<div class="lv-msg" role="status" data-gh-msg></div></div>', 720);
    m.querySelectorAll("[data-gh-auto]").forEach(function (b) {
      b.onclick = function () {
        var name = b.getAttribute("data-gh-auto"), on = b.getAttribute("aria-checked") !== "true";
        local.forEach(function (r) { if (r.full_name === name) r.auto_merge = on; });
        b.setAttribute("aria-checked", String(on));
        var row = b.closest(".gh-rrow"), st = row && row.querySelector("[data-gh-am]");
        if (row) row.classList.toggle("off", !on);
        if (st) { st.className = on ? "gh-on" : ""; st.innerHTML = BRANCH + esc(tw(on ? "gh.auto_merge" : "gh.auto_merge_off")); }
        api("/github/local/automerge", { brain: pageBrain(), full_name: name, on: on ? "1" : "0" });
      };
    });
    m.querySelectorAll("[data-gh-menu]").forEach(function (d) {
      d.onclick = function () {
        var sh = repoSheet(d.getAttribute("data-gh-menu"));
        sh.el.querySelectorAll("[data-gh-metrics]").forEach(function (b) {
          b.onclick = function () { sh.close(); openMetrics(b.getAttribute("data-gh-metrics"), back); };
        });
        sh.el.querySelectorAll("[data-gh-checks]").forEach(function (b) {
          b.onclick = function () { sh.close(); openChecks(b.getAttribute("data-gh-checks"), back); };
        });
        sh.el.querySelectorAll("[data-gh-review]").forEach(function (b) {
          b.onclick = function () {
            var name = b.getAttribute("data-gh-review"), rec = local.filter(function (x) { return x.full_name === name; })[0] || {};
            sh.close();
            openReview(name, rec, function (rv) { rec.review = rv; openRepos(local); });
          };
        });
        sh.el.querySelectorAll("[data-gh-remove]").forEach(function (b) {
          b.onclick = async function () {
            var name = b.getAttribute("data-gh-remove");
            sh.close();
            if (!window.confirm(tw("gh.remove_q", { name: name }))) return;
            var msg = m.querySelector("[data-gh-msg]");
            if (msg) msg.textContent = "";
            d.disabled = true;
            var r = await api("/github/local/remove", { brain: pageBrain(), full_name: name });
            d.disabled = false;
            if (!r || r.ok === false) { if (msg) msg.textContent = (r && r.error) || tw("gh.err_net"); return; }
            local = local.filter(function (x) { return x.full_name !== name; });
            loadCard();
            if (local.length) openRepos(local); else M.close();
          };
        });
      };
    });
  }
  // Engines that can review now, for the reviewer pickers. "" = the chat's own engine and model (the default).
  function reviewerOptions(selected) {
    return api("/github/reviewers").then(function (d) {
      var items = (d && d.items) || [];
      if (selected && !items.some(function (x) { return x.provider === selected; })) items.push({ provider: selected, label: selected });
      return '<option value="">' + esc(tw("gh.review_default")) + "</option>" + items.map(function (x) {
        return '<option value="' + esc(x.provider) + '"' + (x.provider === selected ? " selected" : "") + ">" + esc(x.label) + "</option>";
      }).join("");
    });
  }
  // Cross review of one repo (owner, 08/11/2026): off by default; on = Javis reviews each green commit before merging.
  async function openReview(name, rec, back) {
    var M = window.JavisConnModal;
    if (!M) return;
    var cur = rec.review || { on: false, provider: "" };
    var html = M.head(esc(tw("gh.review_head", { name: name }))) + '<div class="conn-form gh-form">' +
      '<div class="gh-rv-line"><span>' + esc(tw("gh.review_switch")) + "</span>" + infoBtn() +
      '<button type="button" class="gh-sw" role="switch" aria-checked="' + !!cur.on + '" aria-label="' + esc(tw("gh.review_switch")) + '" data-f="on"><span></span></button></div>' +
      infoBody(esc(tw("gh.review_how"))) +
      '<div class="si-field"><label>' + esc(tw("gh.review_by")) + '</label><select class="js-input" data-f="prov"><option value="">' + esc(tw("gh.loading")) + "</option></select></div>" +
      '<div class="lv-form-act"><button class="s-btn" type="button" data-f="save">' + esc(tw("gh.save")) + "</button>" +
      '<button class="s-btn-ghost" type="button" data-f="cancel">' + esc(tw("gh.cancel")) + "</button>" +
      '<span class="lv-msg" role="status"></span></div></div>';
    var m = M.open(html, 560);
    var form = m.querySelector(".gh-form"), sw = form.querySelector('[data-f="on"]'), sel = form.querySelector('[data-f="prov"]'), msg = form.querySelector(".lv-msg");
    sw.onclick = function () { sw.setAttribute("aria-checked", String(sw.getAttribute("aria-checked") !== "true")); };
    reviewerOptions(cur.provider || "").then(function (h) { sel.innerHTML = h; });
    form.querySelector('[data-f="cancel"]').onclick = function () { if (back) back(cur); else M.close(); };
    form.querySelector('[data-f="save"]').onclick = async function () {
      msg.textContent = "";
      var on = sw.getAttribute("aria-checked") === "true";
      var r = await api("/github/local/review", { brain: pageBrain(), full_name: name, on: on ? "1" : "0", provider: sel.value });
      if (!r || r.ok === false) { msg.textContent = (r && r.error) || tw("gh.err_net"); return; }
      if (back) back(r.review || { on: on, provider: sel.value }); else M.close();
    };
  }
  // Local check commands of one repo (spec 7.2): suggested from its CI, editable, one command per line.
  async function openChecks(name, back) {
    var M = window.JavisConnModal;
    if (!M) return;
    var d = await api("/github/local/checks?brain=" + encodeURIComponent(pageBrain()) + "&full_name=" + encodeURIComponent(name));
    if (!d || d.ok === false) { window.alert((d && d.error) || tw("gh.err_net")); return; }
    var text = (d.checks || []).map(function (c) { return String(c.run).split("\n").join(" \\\n"); }).join("\n");
    var html = M.head(esc(tw("gh.checks_head", { name: name }))) + '<div class="conn-form gh-form">' +
      '<div class="si-field"><label>' + esc(tw("gh.checks_label")) + infoBtn() + "</label>" + infoBody(esc(tw("gh.checks_how"))) +
      '<textarea class="js-input gh-checks-box" data-f="cmds" rows="8" spellcheck="false"></textarea></div>' +
      '<div class="lv-meta">' + esc(d.custom ? tw("gh.checks_custom") : tw("gh.checks_suggested")) + "</div>" +
      '<div class="lv-form-act"><button class="s-btn" type="button" data-f="save">' + esc(tw("gh.save")) + "</button>" +
      '<button class="s-btn-ghost" type="button" data-f="reset">' + esc(tw("gh.checks_reset")) + "</button>" +
      '<button class="s-btn-ghost" type="button" data-f="cancel">' + esc(tw("gh.cancel")) + "</button>" +
      '<span class="lv-msg" role="status"></span></div></div>';
    var m = M.open(html, 640);
    var form = m.querySelector(".gh-form"), box = form.querySelector('[data-f="cmds"]'), msg = form.querySelector(".lv-msg");
    box.value = text;
    async function send(body) {
      msg.textContent = "";
      var r = await api("/github/local/checks", Object.assign({ brain: pageBrain(), full_name: name }, body));
      if (!r || r.ok === false) { msg.textContent = (r && r.error) || tw("gh.err_net"); return; }
      if (back) back(); else M.close();
    }
    form.querySelector('[data-f="save"]').onclick = function () { send({ commands: box.value }); };
    form.querySelector('[data-f="reset"]').onclick = function () { send({ reset: "1" }); };
    form.querySelector('[data-f="cancel"]').onclick = function () { if (back) back(); else M.close(); };
  }
  // Numbers per engine and model for one repo (spec 13.2): pick a model with data, not with a hunch.
  async function openMetrics(name, back) {
    var M = window.JavisConnModal;
    if (!M) return;
    var d = await api("/github/local/metrics?full_name=" + encodeURIComponent(name));
    var rows = (d && d.rows) || [];
    var body = rows.length ? '<div class="gh-table-wrap"><table class="gh-table"><thead><tr><th>' + esc(tw("gh.m_model")) + "</th><th>" +
      esc(tw("gh.m_jobs")) + "</th><th>" + esc(tw("gh.m_first")) + "</th><th>" + esc(tw("gh.m_rounds")) + "</th><th>" + esc(tw("gh.m_findings")) +
      "</th><th>" + esc(tw("gh.m_minutes")) + "</th></tr></thead><tbody>" + rows.map(function (r) {
        return "<tr><td>" + esc(r.engine + (r.model ? " · " + r.model : "")) + "</td><td>" + r.jobs + "</td><td>" + r.first_push_green_pct +
          "%</td><td>" + r.avg_fix_rounds + "</td><td>" + r.review_findings + "</td><td>" + r.avg_minutes + "</td></tr>";
      }).join("") + "</tbody></table></div>" : '<div class="mp-empty">' + esc(tw("gh.m_none")) + "</div>";
    var m = M.open(M.head(esc(tw("gh.metrics_head", { name: name }))) + '<div class="conn-form">' + infoBody(esc(tw("gh.metrics_how"))) + body +
      (back ? '<div class="lv-form-act"><button class="s-btn-ghost" type="button" data-f="back">' + esc(tw("gh.back")) + "</button></div>" : "") +
      "</div>", 680);
    var bk = m.querySelector('[data-f="back"]');
    if (bk) bk.onclick = back;
  }
  // Connect checks git first (owner, 09/11/2026): repos are cloned with git, so a machine without it gets git installed
  // before the sign-in form opens, instead of a card that connects and then cannot download a single repo.
  function openForm(st) {
    if (st && st.has_git === false) { setupGit(function (g) { connectForm(st, g); }); return; }
    connectForm(st);
  }

  // The git step. Asks the server to install git when it is missing (it answers at once when git is already there),
  // polls while the install runs, then calls `then(answer)`. Closing the dialog does not stop the install: pressing
  // Connect again picks up the same install. A failure shows the command to run by hand, Try again, and a way on.
  async function setupGit(then) {
    var M = window.JavisConnModal;
    if (!M) return;
    var m = M.open(M.head(esc(tw("gh.git_head"))) + '<div class="conn-form gh-form gh-git"><div class="pg-loading" role="status">' +
      esc(tw("gh.git_checking")) + "</div></div>", 560);
    var form = m.querySelector(".gh-git");
    function open() { return form.isConnected && m.classList.contains("open"); }
    var g = await api("/github/git/install", {}), phase = gitPhase(g);
    while (phase === "installing" || phase === "wait_user") {
      if (!open()) return;
      form.innerHTML = '<div class="pg-loading" role="status" aria-live="polite">' +
        esc(tw(phase === "wait_user" ? "gh.git_wait_apple" : "gh.git_installing")) + "</div>" +
        '<div class="lv-meta">' + esc(tw("gh.git_bg")) + "</div>";
      await new Promise(function (res) { setTimeout(res, 2500); });
      if (!open()) return;
      g = await api("/github/git");
      phase = gitPhase(g);
    }
    if (!open()) return;
    if (phase === "ready") { loadCard(); then(g); return; }
    var why = phase === "manual" ? tw("gh.git_manual") : ((g && g.error) || tw(phase === "error" ? "gh.err_net" : "gh.git_failed"));
    // One button for both: the server checks for git before installing, so after a manual install it just finds it.
    var again = tw(phase === "manual" ? "gh.git_recheck" : "gh.git_retry");
    form.innerHTML = '<div class="lv-note">' + esc(why) + "</div>" +
      (g && g.manual ? '<div class="lv-meta">' + esc(tw("gh.git_cmd", { btn: again })) + '</div><pre class="gh-git-cmd">' + esc(g.manual) + "</pre>" : "") +
      '<div class="lv-form-act"><button class="s-btn" type="button" data-f="retry">' + esc(again) + "</button>" +
      (g && g.manual_url ? '<a class="s-btn-ghost" target="_blank" rel="noopener" href="' + esc(g.manual_url) + '">' + esc(tw("gh.git_page")) + "</a>" : "") +
      '<button class="s-btn-ghost" type="button" data-f="skip">' + esc(tw("gh.git_skip")) + "</button></div>";
    form.querySelector('[data-f="retry"]').onclick = function () { setupGit(then); };
    form.querySelector('[data-f="skip"]').onclick = function () { then(null); };
  }

  // The connect dialog (0.430.0): "Sign in with GitHub" first (the device flow of the Javis OS GitHub App, no token to
  // make or copy), a pasted token below it for whoever prefers that, and the brain-backup token when there is one.
  // `git`: the answer of the git step when it ran; "git x.y is installed" heads the form when this visit installed it.
  function connectForm(st, git) {
    var M = window.JavisConnModal;
    if (!M) return;
    var gitOk = git && git.install === "ok" && git.has_git
      ? '<div class="lv-meta gh-git-ok">' + CHECK + "<span>" + esc(tw("gh.git_ok", { v: git.version ? " " + git.version : "" })) + "</span></div>" : "";
    var html = M.head(esc(tw("gh.dialog_head"))) + '<div class="conn-form gh-form">' + gitOk +
      '<div class="gh-signin"><button class="s-btn gh-signin-btn" type="button" data-f="signin">' + LOGO + "<span>" +
      esc(tw("gh.signin")) + "</span></button>" + infoBtn() + "</div>" + infoBody(esc(tw("gh.signin_how"))) +
      '<div class="lv-meta">' + esc(tw("gh.signin_sub")) + "</div>" +
      '<div class="gh-or"><span>' + esc(tw("gh.or_token")) + "</span></div>" +
      '<div class="si-field"><label>' + esc(tw("gh.token")) + infoBtn() + "</label>" + infoBody(esc(tw("gh.token_how"))) +
      '<input class="js-input" data-f="token" type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="' + esc(tw("gh.token_ph")) + '"></div>' +
      '<div class="lv-form-act"><button class="s-btn-ghost" type="button" data-f="go">' + esc(tw("gh.connect")) + "</button>" +
      (st && st.backup_token ? '<button class="s-btn-ghost" type="button" data-f="backup">' + esc(tw("gh.use_backup")) + "</button>" : "") +
      '<button class="s-btn-ghost" type="button" data-f="cancel">' + esc(tw("gh.cancel")) + "</button>" +
      '<span class="lv-msg" role="status"></span></div></div>';
    var m = M.open(html, 560);
    var form = m.querySelector(".gh-form"), msg = form.querySelector(".lv-msg");
    async function go(body) {
      msg.textContent = tw("gh.checking");
      form.querySelectorAll("button").forEach(function (b) { b.disabled = true; });
      var r = await api("/github/connect", body);
      form.querySelectorAll("button").forEach(function (b) { b.disabled = false; });
      form.querySelector('[data-f="token"]').value = "";   // the token has done its job; never keep it in the page
      if (!r || r.ok === false) { msg.textContent = (r && r.error) || tw("gh.err_net"); return; }
      M.close();
      loadCard();
      announceConnected();
    }
    form.querySelector('[data-f="signin"]').onclick = function () { signIn(); };
    form.querySelector('[data-f="go"]').onclick = function () { go({ token: form.querySelector('[data-f="token"]').value.trim() }); };
    var bk = form.querySelector('[data-f="backup"]');
    if (bk) bk.onclick = function () { go({ use_backup: "1" }); };
    form.querySelector('[data-f="cancel"]').onclick = function () { M.close(); };
  }

  // Device flow, step by step in the same dialog: get a code, show it with "Open GitHub" and "Copy", poll until the
  // person presses Authorize, then offer "Pick repos for Javis" when the app is not installed anywhere yet.
  async function signIn() {
    var M = window.JavisConnModal;
    if (!M) return;
    var m = M.open(M.head(esc(tw("gh.dialog_head"))) + '<div class="conn-form gh-form"><div class="lv-meta">' +
      esc(tw("gh.loading")) + "</div></div>", 560);
    var d = await api("/github/oauth/start", {});
    if (!d || d.ok === false) {
      m.querySelector(".gh-form").innerHTML = '<div class="lv-note">' + esc((d && d.error) || tw("gh.err_net")) + "</div>" +
        '<div class="lv-form-act"><button class="s-btn" type="button" data-f="retry">' + esc(tw("gh.signin")) + "</button></div>";
      m.querySelector('[data-f="retry"]').onclick = function () { signIn(); };
      return;
    }
    var url = d.verification_uri || "https://github.com/login/device";
    m = M.open(M.head(esc(tw("gh.dialog_head"))) + '<div class="conn-form gh-form gh-device">' +
      '<div class="lv-meta">' + esc(tw("gh.code_how")) + "</div>" +
      '<div class="gh-code" data-f="code" aria-label="' + esc(tw("gh.code_label")) + '">' + esc(d.user_code) + "</div>" +
      '<div class="lv-form-act"><a class="s-btn" data-f="open" target="_blank" rel="noopener" href="' + esc(url) + '">' + esc(tw("gh.open_github")) + "</a>" +
      '<button class="s-btn-ghost" type="button" data-f="copy">' + esc(tw("gh.copy")) + "</button>" +
      '<button class="s-btn-ghost" type="button" data-f="cancel">' + esc(tw("gh.cancel")) + "</button></div>" +
      '<div class="lv-msg" role="status" data-f="msg">' + esc(tw("gh.waiting")) + "</div></div>", 560);
    var form = m.querySelector(".gh-form"), msg = form.querySelector('[data-f="msg"]');
    function copy() {
      try {
        navigator.clipboard.writeText(d.user_code).then(function () { msg.textContent = tw("gh.copied"); }, function () {});
      } catch (e) {}
    }
    copy();
    // The code shows first and the link is a real tap, so no popup blocker gets in the way, and the tap copies the
    // code again (the first copy can fail when the page had no focus).
    form.querySelector('[data-f="open"]').addEventListener("click", copy);
    form.querySelector('[data-f="copy"]').onclick = copy;
    var alive = true;
    function open() { return alive && form.isConnected && m.closest(".mp-overlay.open"); }
    form.querySelector('[data-f="cancel"]').onclick = function () { alive = false; api("/github/oauth/cancel", {}); M.close(); };
    var wait = Math.max(1, d.interval || 5) * 1000;
    while (true) {
      await new Promise(function (res) { setTimeout(res, wait); });
      if (!open()) { if (alive) api("/github/oauth/cancel", {}); return; }
      var r = await api("/github/oauth/poll", {});
      if (!open()) return;
      if (r && r.status === "pending") continue;
      if (!r || r.ok === false || r.status === "error") {
        msg.textContent = (r && r.error) || tw("gh.err_net");
        form.querySelector('[data-f="open"]').remove();
        form.querySelector('[data-f="copy"]').textContent = tw("gh.signin");
        form.querySelector('[data-f="copy"]').onclick = function () { signIn(); };
        return;
      }
      loadCard();
      announceConnected();
      if (r.installs === 0) { pickRepos(r); return; }
      M.close();
      return;
    }
  }
  // Signed in but the app is on no account yet: the last step, picking repos on GitHub.
  function pickRepos(st) {
    var M = window.JavisConnModal;
    if (!M) return;
    var m = M.open(M.head(esc(tw("gh.signed_in", { login: st.login || "?" }))) + '<div class="conn-form gh-form">' +
      '<div class="lv-meta">' + esc(tw("gh.pick_repos_how")) + "</div>" +
      '<div class="lv-form-act"><a class="s-btn" target="_blank" rel="noopener" href="' + esc(st.install_url || "") + '">' + esc(tw("gh.pick_repos")) + "</a>" +
      '<button class="s-btn-ghost" type="button" data-f="done">' + esc(tw("gh.done")) + "</button></div></div>", 560);
    m.querySelector('[data-f="done"]').onclick = function () { M.close(); loadCard(); announceConnected(); };
  }
  function mount(el) { cardHost = el || null; if (cardHost) loadCard(); }
  // Other screens that ride on the connection (the brain backup box, backup-link.js) hear about a new sign-in.
  function announceConnected() {
    try { window.dispatchEvent(new CustomEvent("javis:github-connected")); } catch (e) {}
  }
  // The same Connect dialog as the Apps page card, opened from elsewhere (backup-link.js).
  async function connect() {
    var st = await api("/github/status");
    openForm(st && st.ok !== false ? st : {});
  }

  // ============================================================
  // 2 and 3. Repos of the open conversation: + menu panel and chip
  // ============================================================
  var attached = [], held = null, heldBrain = "", heldBase = {}, seq = 0;
  function execution() { return window.JavisExecution; }
  function names() {
    if (execution()?.active()) return [execution().pick().full_name];
    return attached.map(function (r) { return r.full_name; }); }
  function announce() {
    try { window.dispatchEvent(new CustomEvent("javis:github-repos-changed", { detail: { sid: sid(), repos: attached } })); } catch (e) {}
  }
  // The chip lives in the tray on top of the composer card (#cpCtx, 22/11/2026), after the pinned folder. On 21/11/2026
  // it went under the card (owner: "sắp xếp
  // lại khung giống của Claude"); it used to squeeze the model and Effort chips in the card's button row.
  // Owner, 21/11/2026: "cho anh nút x rõ ràng khi ghim ở khung chat". The chip is a group now: the name opens the
  // panel, the status icon opens the detail, and an X at its far end takes the repos off the chat.
  function renderChip() {
    if (execution()) queueMicrotask(execution().render);
    var host = document.getElementById("cpCtx");
    if (!host) return;
    var chip = document.getElementById("ghChip");
    var list = held ? held : names();
    if (!list.length) { if (chip) chip.remove(); syncCtx(host); return; }
    if (!chip) {
      chip = document.createElement("span");
      chip.id = "ghChip"; chip.className = "cp-pin gh-chip";
      chip.addEventListener("click", chipClick);
      chip.addEventListener("keydown", function (e) {
        if ((e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest(".gh-st")) { e.preventDefault(); chipClick(e); }
      });
    }
    if (chip.parentElement !== host || chip.nextElementSibling) host.appendChild(chip);
    syncCtx(host);
    var base = chipBase(), rm = removeLabel(list), rmText = tw(rm.key, rm.vars);
    chip.title = list.join("\n") + (base ? "\n" + tw("gh.chip_branch", { branch: base }) : "");
    chip.innerHTML = '<button type="button" class="cp-pin-open" aria-label="' +
      esc(tw("gh.chip_label", { names: list.join(", ") }) + (base ? ", " + tw("gh.chip_branch", { branch: base }) : "")) + '">' +
      LOGO + "<span>" + esc(chipText(list, narrow() ? 28 : 44)) + "</span>" +
      (base ? '<span class="gh-chip-br">' + BRANCH + esc(base) + "</span>" : "") + "</button>" +
      (chipIcon ? iconHtml(chipIcon) : "") +
      '<button type="button" class="cp-pin-x" title="' + esc(rmText) + '" aria-label="' + esc(rmText) + '">' + XIC + "</button>";
  }
  function chipClick(e) {
    e.stopPropagation();
    var t = e.target && e.target.closest ? e.target : null;
    if (execution()?.guard()) return;
    if (t && t.closest(".cp-pin-x")) { chipRemove(); return; }
    if (t && t.closest(".gh-st")) { openDetail(sid()); return; }
    if (window.JavisComposerMenu) window.JavisComposerMenu.openItem("github");
  }
  // The chip's X: every repo it names leaves the chat, one request each. A repo that holds unsaved work stays, and
  // the picker opens on it with the question "keep it, or remove it anyway" (askOnOpen).
  var askOnOpen = null;
  function chipRemove() {
    var chip = document.getElementById("ghChip");
    if (chip && chip.classList.contains("is-busy")) return;
    if (chip) chip.classList.add("is-busy");
    var list = held ? held.slice() : names();
    list.reduce(function (p, name) {
      return p.then(function (stop) {
        if (stop) return stop;
        return removeRepo(name, false).then(function (d) { return d && d.ok !== false ? null : { name: name, d: d || {} }; });
      });
    }, Promise.resolve(null)).then(function (stop) {
      var c = document.getElementById("ghChip");
      if (c) c.classList.remove("is-busy");
      if (!stop) return;
      if (stop.d.code === "work_at_risk") {
        askOnOpen = { name: stop.name, risk: stop.d.risk, count: stop.d.count };
        if (window.JavisComposerMenu) window.JavisComposerMenu.openItem("github");
      } else if (window.JavisAttach) window.JavisAttach.note(stop.d.error || tw("gh.err_net"));
    });
  }
  // Same rule in composer-folder.js: the tray hides while empty, and .is-two marks folder AND repos. Since 22/11/2026
  // the tray has a row of its own, so a phone keeps both names (they shrink with "…" instead of going icons only).
  function syncCtx(host) {
    host.hidden = !host.children.length;
    host.classList.toggle("is-two", host.children.length > 1);
  }
  var chipIcon = null;
  // A base branch other than the default rides on the chip, so the chat shows where its work will land.
  function chipBase() {
    var r = chatRepos();
    if (r.length !== 1) return "";
    if (held || execution()?.active()) return r[0].base_branch;
    var a = attached[0] || {};
    return a.base_branch && a.base_branch !== a.default_branch ? a.base_branch : "";
  }
  function apply(d) {
    attached = (d && d.repos) || [];
    chipIcon = (d && d.icon && d.icon.state) ? d.icon : null;
    renderChip();
    announce();
  }
  function refresh() {
    var id = sid(), n = ++seq;
    if (!id) { if (held && heldBrain !== chatBrain()) { held = null; } attached = []; renderChip(); return Promise.resolve(); }
    held = null;
    return api("/github/session/" + encodeURIComponent(id) + "?brain=" + encodeURIComponent(chatBrain())).then(function (d) {
      if (n === seq && id === sid() && d && d.ok !== false) apply(d);
    });
  }
  // One repo joins the chat. An empty chat holds it until the first message mints the session id.
  function addRepo(name, row) {
    if (execution()?.enabled() && !attached.length && !held && !window.JavisPinnedFolder?.current()) {
      return execution().choose(name, row?.default_branch || "");
    }
    var id = sid();
    if (!id) {
      var list = held ? held.slice() : [];
      if (list.indexOf(name) < 0) list.push(name);
      held = list; heldBrain = chatBrain();
      renderChip();
      return Promise.resolve({ ok: true });
    }
    var n = ++seq;
    return api("/github/session/" + encodeURIComponent(id) + "/repos", { brain: chatBrain(), add: name }).then(function (d) {
      if (!d || d.ok === false) return d || { ok: false };
      if (n === seq && id === sid()) apply(Object.assign({ icon: chipIcon }, d));
      return { ok: true };
    });
  }
  // One repo leaves the chat. The server refuses while its worktree holds unsaved work (code "work_at_risk", with
  // risk and count); `force` is the person's "remove anyway" to that refusal.
  function removeRepo(name, force) {
    if (execution()?.active()) return execution().choose("");
    var id = sid();
    if (!id) {
      var list = (held || []).filter(function (x) { return x !== name; });
      held = list.length ? list : null;
      delete heldBase[name];
      renderChip();
      return Promise.resolve({ ok: true });
    }
    return api("/github/session/" + encodeURIComponent(id) + "/detach", { brain: chatBrain(), full_name: name, force: force ? "1" : "" }).then(function (d) {
      if (!d || d.ok === false) return d || { ok: false };
      return refresh().then(function () { return { ok: true }; });
    });
  }
  // app.js: the first message just minted a session id. Attach the repos held on the empty chat before the turn runs.
  function claimPending(newSid) {
    if (!newSid || !held) return null;
    var list = held, bases = heldBase, sameBrain = heldBrain === chatBrain();
    held = null; heldBrain = ""; heldBase = {};
    if (!sameBrain) { renderChip(); return null; }
    return api("/github/session/" + encodeURIComponent(newSid) + "/repos", { brain: chatBrain(), repos: list.join(",") }).then(function (d) {
      if (d && d.ok !== false) {
        // The branch picked on the empty chat applies before the first turn runs.
        var picks = Object.keys(bases).filter(function (fn) { return list.indexOf(fn) >= 0; });
        return picks.reduce(function (p, fn) {
          return p.then(function (last) {
            return api("/github/session/" + encodeURIComponent(newSid) + "/base", { brain: chatBrain(), full_name: fn, branch: bases[fn] })
              .then(function (r) { return r && r.ok !== false ? r : last; });
          });
        }, Promise.resolve(d)).then(apply);
      }
      apply(null);
      if (window.JavisAttach) window.JavisAttach.note((d && d.error) || tw("gh.err_net"));
    });
  }

  // The GitHub panel of the + menu, and of the repo chip (owner, 28/10/2026, after Claude Code's own picker): a short
  // menu "Change repo / Change branch" once repos are attached, a repo list split into "Selected" and "Repos", and a
  // branch list per repo. Three views in the same box; each one has a back row to the menu.
  function panel(box, menuApi) {
    if (execution()?.guard()) { menuApi.close(); return; }
    const original = [sid(), chatBrain()];
    const valid = () => original[0] === sid() && original[1] === chatBrain();
    box.innerHTML = '<div class="cp-empty pg-loading">' + esc(tw("gh.loading")) + "</div>";
    // The + menu stops clicks from bubbling to the page, so the shared (i) handler of info-tip.js never sees them.
    box.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest("button.info-i") : null;
      var k = b && b.parentElement && b.parentElement.nextElementSibling;
      if (!k || !k.classList.contains("info-body")) return;
      k.hidden = !k.hidden;
      b.setAttribute("aria-expanded", k.hidden ? "false" : "true");
      b.classList.toggle("on", !k.hidden);
    });
    // A retry reads the status again inside the same box; the click handler above stays the only one.
    function load(fresh) {
      if (fresh) box.innerHTML = '<div class="cp-empty pg-loading">' + esc(tw("gh.loading")) + "</div>";
      api(fresh ? "/github/status?refresh=1" : "/github/status").then(function (st) {
        if (!valid()) return;
        var state = statusState(st);
        ghStatus = state === "unknown" ? null : st;
        if (state === "unknown") {
          box.innerHTML = '<div class="cp-empty">' + esc(tw("gh.panel_unknown")) + "<br>" + esc(whyText(st)) + "</div>" +
            '<button type="button" class="cp-mi" data-gh-retry="1">' + ic("refresh-cw") + '<span class="cp-mi-lbl">' + esc(tw("common.retry")) + "</span></button>";
          box.querySelector("[data-gh-retry]").onclick = function () { load(true); };
          return;
        }
        if (state === "off") {
          box.innerHTML = '<div class="cp-empty">' + esc(tw("gh.panel_not_connected")) + "</div>" +
            '<button type="button" class="cp-mi" data-go-connect="1">' + LOGO + '<span class="cp-mi-lbl">' + esc(tw("gh.open_connections")) + "</span></button>";
          box.querySelector("[data-go-connect]").onclick = function () { menuApi.close(); execution()?.enabled() ? execution().connect() : goConnections(); };
          return;
        }
        // The chip's X on a repo with unsaved work lands straight on the list, where that row asks what to do.
        if (!(held || names().length)) reposView(box, menuApi, false);
        else if (askOnOpen) reposView(box, menuApi, true);
        else homeView(box, menuApi);
      });
    }
    load(false);
  }
  // Status read when the panel opened: tells the repo list whether "add repos on GitHub" applies.
  var ghStatus = null;
  // Signed in with the Javis OS app, a repo shows in the chat list only once the app may see it. The shortcut opens the
  // app's page on GitHub to tick more repos (owner, 01/11/2026); a pasted token already sees every repo, so it does not
  // get one.
  function addReposUrl() {
    return ghStatus && ghStatus.source === "app" && ghStatus.install_url ? String(ghStatus.install_url) : "";
  }
  function goConnections() { try { window.Alpine.store("nav").go("mcp"); } catch (e) { location.hash = "#p=mcp"; } }
  // Inside a sub view our own back row leads back to the GitHub menu; the + menu's back row above it would only
  // repeat "Repo GitHub", so it hides there and comes back on the menu view.
  function outerBack(box, show) {
    var host = box.parentElement;
    if (!host) return;
    var b = host.querySelector(":scope > [data-back]"), sep = b && b.nextElementSibling;
    if (b) b.hidden = !show;
    if (sep && sep.classList.contains("cp-sep")) sep.hidden = !show;
  }
  function backRow(label) {
    return '<button type="button" class="cp-mi cp-back gh-back" data-gh-back="1">' + BACK + "<span>" + esc(label) + "</span></button>";
  }
  // Repos of the chat with their base branch: attached ones from the server, or the ones held on an empty chat.
  function chatRepos() {
    if (execution()?.active()) {
      const b = execution().pick();
      return [{full_name: b.full_name, base_branch: b.base_ref}];
    }
    if (held) return held.map(function (n) { return { full_name: n, base_branch: heldBase[n] || "" }; });
    return attached.map(function (r) { return { full_name: r.full_name, base_branch: r.base_branch || r.default_branch || "" }; });
  }
  function homeView(box, menuApi) {
    outerBack(box, true);
    var repos = chatRepos();
    var bases = repos.map(function (r) { return r.base_branch; }).filter(Boolean);
    var branchHint = repos.length === 1 ? (bases[0] || tw("gh.branch_default")) : tw("gh.repos_n", { n: repos.length });
    box.innerHTML =
      '<button type="button" class="cp-mi" data-gh-go="repos">' + LOGO + '<span class="cp-mi-lbl">' + esc(tw("gh.change_repo")) + "</span>" +
        '<span class="cp-mi-hint">' + esc(chipText(repos.map(function (r) { return r.full_name; }), 18)) + "</span>" + CHEV + "</button>" +
      '<button type="button" class="cp-mi" data-gh-go="branch">' + BRANCH + '<span class="cp-mi-lbl">' + esc(tw("gh.change_branch")) + "</span>" +
        '<span class="cp-mi-hint">' + esc(branchHint) + "</span>" + CHEV + "</button>" +
      (chipIcon && sid() ? '<button type="button" class="cp-mi" data-gh-go="status">' + iconHtml(chipIcon) +
        '<span class="cp-mi-lbl">' + esc(tw("gh.view_status")) + "</span>" + CHEV + "</button>" : "");
    box.querySelector('[data-gh-go="repos"]').onclick = function () { reposView(box, menuApi, true); };
    box.querySelector('[data-gh-go="branch"]').onclick = function () {
      var list = chatRepos();
      list.length === 1 ? branchView(box, menuApi, list[0]) : branchReposView(box, menuApi);
    };
    var stb = box.querySelector('[data-gh-go="status"]');
    if (stb) stb.onclick = function () { menuApi.close(); openDetail(sid()); };
    var first = box.querySelector(".cp-mi"); if (first) first.focus();
  }
  // The "+" row at the foot of the list: add repos on GitHub (app sign-in), or connect more (pasted token).
  function footRow(addUrl) {
    return addUrl
      ? '<a class="cp-mi gh-more-conn" data-gh-add="1" target="_blank" rel="noopener" href="' + esc(addUrl) + '">' + PLUS +
        '<span class="cp-mi-lbl">' + esc(tw("gh.add_on_github")) + "</span></a>"
      : '<button type="button" class="cp-mi gh-more-conn" data-gh-conn="1">' + PLUS + '<span class="cp-mi-lbl">' + esc(tw("gh.connect_more")) + "</span></button>";
  }
  // ONE repo list for every picker: the main chat (reposView below), a team chat, a project and an assistant
  // (team-github.js). Owner, 21/11/2026: "cho anh nút x rõ ràng ... tìm xem khi thao tác có dễ bị chọn nhầm không".
  //   - A chosen repo is a row with an X. The row itself does nothing, so a stray tap can no longer drop a repo.
  //   - Any other repo is one tap to add, marked with a +.
  //   - Adding and removing are separate requests, one at a time. Before, each tick sent the whole list: one repo
  //     the server would not take off (unsaved work) refused it all, the repo just ticked was dropped with it, and
  //     the chat "jumped back" to the old repo.
  //   - A repo holding unsaved work asks on its own row: keep it, or remove it anyway. No dead end.
  // o: { brain(), current() -> [full names], add(name) -> Promise<{ok, error}>,
  //      remove(name, force) -> Promise<{ok, error, code, risk, count}>,
  //      head: html above the search box, addUrl, connections(), ask: {name, risk, count} to open on a question }
  function repoList(box, o) {
    var items = [], shown = [], pending = {}, ask = o.ask || null, timer = 0, n = 0, chain = Promise.resolve();
    var addUrl = o.addUrl || "";
    box.innerHTML = (o.head || "") +
      '<input type="search" class="cp-search" placeholder="' + esc(tw("gh.search_ph")) + '" aria-label="' + esc(tw("gh.search_ph")) + '">' +
      '<div class="cp-results gh-results"></div>' +
      '<div class="gh-foot"><div class="cp-pin-err" role="status"></div>' + footRow(addUrl) + "</div>";
    var input = box.querySelector(".cp-search"), out = box.querySelector(".cp-results"), err = box.querySelector(".cp-pin-err");
    var conn = box.querySelector("[data-gh-conn]");
    if (conn) conn.onclick = function () { if (o.connections) o.connections(); };
    // Back from GitHub with more repos ticked: list them again without a reload, once per return to the tab.
    var away = false;
    function onBack() {
      if (!box.isConnected) { document.removeEventListener("visibilitychange", onBack); window.removeEventListener("focus", onBack); return; }
      if (document.visibilityState === "hidden") { away = true; return; }
      if (away) { away = false; load(); }
    }
    if (addUrl) {
      box.addEventListener("click", function (e) { if (e.target.closest && e.target.closest("[data-gh-add]")) away = true; });
      document.addEventListener("visibilitychange", onBack);
      window.addEventListener("focus", onBack);
    }
    // What the list shows as chosen: what the chat has, plus a repo still on its way in.
    function chosenNow() {
      var list = (o.current() || []).slice();
      Object.keys(pending).forEach(function (k) { if (pending[k] === "add" && list.indexOf(k) < 0) list.push(k); });
      return list;
    }
    // Two lines: the owner small above (with "downloaded" or "private"), the name large.
    function twoLine(r) {
      var parts = String(r.full_name).split("/");
      var tag = r.cloned ? tw("gh.cloned") : (r.private ? tw("gh.private") : "");
      return '<span class="gh-two"><span class="gh-owner">' + esc(parts[0]) + (tag ? " · " + esc(tag) : "") + "</span>" +
        '<span class="gh-name">' + esc(parts[1] || r.full_name) + "</span></span>";
    }
    function askHtml(q, i) {
      var a = askSpec(q);
      return '<div class="gh-ask" role="group"><div class="gh-ask-t">' + esc(tw(a.text, { n: a.n })) + "</div>" +
        '<div class="gh-ask-act"><button type="button" class="gh-ask-keep" data-gh-keep="1">' + esc(tw("gh.ask_keep")) + "</button>" +
        '<button type="button" class="gh-ask-go" data-gh-force="' + i + '">' + esc(tw(a.go)) + "</button></div></div>";
    }
    function selRow(r, i) {
      var st = pending[r.full_name], label = tw("gh.remove_one", { name: r.full_name });
      var asking = !st && ask && ask.name === r.full_name;
      return '<div class="gh-sel' + (st ? " is-busy" : "") + (asking ? " is-asking" : "") + '"><div class="cp-mi gh-repo gh-on">' + twoLine(r) +
        (st ? '<span class="gh-busy">' + esc(tw(st === "add" ? "gh.adding" : "gh.removing")) + "</span>"
          : '<button type="button" class="gh-row-x" data-gh-x="' + i + '" title="' + esc(label) + '" aria-label="' + esc(label) + '">' + XIC + "</button>") +
        "</div>" + (asking ? askHtml(ask, i) : "") + "</div>";
    }
    function addRow(r, i) {
      return '<button type="button" class="cp-mi gh-repo" data-gh-i="' + i + '" aria-label="' + esc(tw("gh.add_one", { name: r.full_name })) + '">' +
        twoLine(r) + '<span class="gh-add">' + PLUS + "</span></button>";
    }
    function draw() {
      var v = splitRows(items, chosenNow(), input.value), i = 0;
      shown = v.all;
      var sel = v.selected.map(function (r) { return selRow(r, i++); }).join("");
      var rest = v.rest.map(function (r) { return addRow(r, i++); }).join("");
      out.innerHTML = (sel ? '<div class="gh-sec">' + esc(tw("gh.sec_selected")) + '</div><div class="gh-group">' + sel + "</div>" : "") +
        (rest ? '<div class="gh-sec">' + esc(tw("gh.sec_repos")) + '</div><div class="gh-group">' + rest + "</div>" : "") +
        (!shown.length ? '<div class="cp-empty">' + esc(tw("gh.none_found")) +
          (addUrl ? ' <a data-gh-add="1" target="_blank" rel="noopener" href="' + esc(addUrl) + '">' + esc(tw("gh.add_on_github")) + "</a>" : "") +
          "</div>" : "");
    }
    // One change at a time, in the order asked: the server binds a repo by rewriting the chat's whole folder list.
    function run(r, kind, force) {
      var name = r.full_name;
      if (pending[name]) return;
      pending[name] = kind;
      if (ask && ask.name === name) ask = null;
      err.textContent = kind === "add" && !r.cloned && !o.metadataOnly ? tw("gh.cloning") : "";
      draw();
      chain = chain.then(function () {
        return kind === "add" ? o.add(name, r) : o.remove(name, !!force);
      }).then(null, function () { return { ok: false }; }).then(function (d) {   // a thrown call must not leave the row busy for good
        delete pending[name];
        if (!box.isConnected) return;
        err.textContent = "";
        if (!d || d.ok === false) {
          if (kind === "remove" && d && d.code === "work_at_risk") ask = { name: name, risk: d.risk, count: d.count };
          else err.textContent = (d && d.error) || tw("gh.err_net");
        } else if (kind === "add" && !o.metadataOnly) {
          r.cloned = true;
        }
        draw();
      });
    }
    function load() {
      var q = input.value.trim(), k = ++n;
      api("/github/repos?brain=" + encodeURIComponent(o.brain()) + "&q=" + encodeURIComponent(q)).then(function (d) {
        if (k !== n || !box.isConnected) return;
        if (!d || d.ok === false) { err.textContent = (d && d.error) || tw("gh.err_net"); items = []; draw(); return; }
        items = d.items || [];
        draw();
      });
    }
    out.addEventListener("click", function (e) {
      var t = e.target.closest ? e.target : null;
      if (!t) return;
      if (t.closest("[data-gh-keep]")) { ask = null; draw(); return; }
      var b = t.closest("[data-gh-force]");
      if (b) { if (shown[+b.getAttribute("data-gh-force")]) run(shown[+b.getAttribute("data-gh-force")], "remove", true); return; }
      b = t.closest("[data-gh-x]");
      if (b) { if (shown[+b.getAttribute("data-gh-x")]) run(shown[+b.getAttribute("data-gh-x")], "remove", false); return; }
      b = t.closest("[data-gh-i]");
      if (b && shown[+b.getAttribute("data-gh-i")]) run(shown[+b.getAttribute("data-gh-i")], "add", false);
    });
    input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(load, 200); });
    // Opened on a question: the eye belongs on that row, and a phone must not raise its keyboard over it.
    if (!ask && !narrow()) input.focus();
    draw();
    load();
  }
  // The repo list of the main chat. Its back row leads to the short menu, or out of the panel once no repo is left.
  function reposView(box, menuApi, canBack) {
    outerBack(box, !canBack);
    const original = [sid(), chatBrain()];
    var ask = askOnOpen;
    askOnOpen = null;
    repoList(box, {
      head: canBack ? backRow(tw("gh.menu")) + '<div class="cp-sep"></div>' : "",
      addUrl: addReposUrl(), brain: chatBrain, ask: ask,
      current: function () { return held ? held.slice() : names(); },
      metadataOnly: execution()?.enabled() && !attached.length,
      add: function (name, row) {
        if (original[0] !== sid() || original[1] !== chatBrain()) return {ok: false};
        return addRepo(name, row).then(function (result) {
          if (result.ok && execution()?.active()) menuApi.close();
          return result;
        });
      },
      remove: function (name, force) {
        return original[0] === sid() && original[1] === chatBrain() ? removeRepo(name, force) : {ok: false};
      },
      connections: function () { menuApi.close(); goConnections(); }
    });
    var back = box.querySelector("[data-gh-back]");
    if (back) back.onclick = function () {
      if (held || names().length) { homeView(box, menuApi); return; }
      outerBack(box, true);
      menuApi.back();
    };
  }
  // Several repos: pick the repo first, then its branch.
  function branchReposView(box, menuApi) {
    outerBack(box, false);
    var repos = chatRepos();
    box.innerHTML = backRow(tw("gh.menu")) + '<div class="cp-sep"></div><div class="gh-sec">' + esc(tw("gh.branch_which")) + '</div><div class="gh-group">' +
      repos.map(function (r, i) {
        var parts = String(r.full_name).split("/");
        return '<button type="button" class="cp-mi gh-repo" data-gh-r="' + i + '"><span class="gh-two"><span class="gh-owner">' + esc(parts[0]) + "</span>" +
          '<span class="gh-name">' + esc(parts[1] || r.full_name) + "</span></span>" +
          '<span class="cp-mi-hint">' + BRANCH + " " + esc(r.base_branch || tw("gh.branch_default")) + "</span>" + CHEV + "</button>";
      }).join("") + "</div>";
    box.querySelector("[data-gh-back]").onclick = function () { homeView(box, menuApi); };
    box.querySelectorAll("[data-gh-r]").forEach(function (b) {
      b.onclick = function () { branchView(box, menuApi, repos[+b.getAttribute("data-gh-r")], true); };
    });
  }
  function branchView(box, menuApi, repo, fromRepos) {
    const original = [sid(), chatBrain()];
    const current = () => original[0] === sid() && original[1] === chatBrain() && names().concat(held || []).includes(repo.full_name);
    outerBack(box, false);
    var all = [], def = "", cur = repo.base_branch || "";
    box.innerHTML = backRow(fromRepos ? tw("gh.change_branch") : tw("gh.menu")) + '<div class="cp-sep"></div>' +
      '<div class="gh-sec">' + esc(tw("gh.branch_of", { name: repo.full_name })) + infoBtn() + "</div>" + infoBody(esc(tw("gh.branch_how"))) +
      '<input type="search" class="cp-search" placeholder="' + esc(tw("gh.branch_search_ph")) + '" aria-label="' + esc(tw("gh.branch_search_ph")) + '">' +
      '<div class="cp-results gh-results"><div class="cp-empty">' + esc(tw("gh.loading")) + "</div></div>" +
      '<div class="cp-pin-err" role="status"></div>';
    var input = box.querySelector(".cp-search"), out = box.querySelector(".cp-results"), err = box.querySelector(".cp-pin-err");
    box.querySelector("[data-gh-back]").onclick = function () { fromRepos ? branchReposView(box, menuApi) : homeView(box, menuApi); };
    function draw() {
      var q = input.value.trim().toLowerCase();
      var list = all.filter(function (b) { return !q || b.toLowerCase().indexOf(q) >= 0; });
      out.innerHTML = list.length ? '<div class="gh-group">' + list.map(function (b) {
        var on = b === (cur || def);
        return '<button type="button" class="cp-mi gh-branch" role="option" aria-selected="' + on + '" data-gh-b="' + esc(b) + '">' + BRANCH +
          '<span class="cp-mi-lbl">' + esc(b) + "</span>" + (b === def ? '<span class="cp-mi-hint">' + esc(tw("gh.branch_default")) + "</span>" : "") +
          (on ? '<span class="gh-tick">' + CHECK + "</span>" : "") + "</button>";
      }).join("") + "</div>" : '<div class="cp-empty">' + esc(tw("gh.branch_none")) + "</div>";
    }
    out.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest("[data-gh-b]") : null;
      if (!b) return;
      var name = b.getAttribute("data-gh-b");
      if (!current() || name === (cur || def)) return;
      err.textContent = tw("gh.branch_switching");
      setBase(repo.full_name, name === def ? "" : name, name).then(function (msg) {
        if (msg) { err.textContent = msg; return; }
        err.textContent = "";
        homeView(box, menuApi);
      });
    });
    input.addEventListener("input", draw);
    api("/github/branches?full_name=" + encodeURIComponent(repo.full_name)).then(function (d) {
      if (!d || d.ok === false) { out.innerHTML = ""; err.textContent = (d && d.error) || tw("gh.err_net"); return; }
      all = d.items || []; def = d.default || "";
      draw();
      if (!narrow()) input.focus();
    });
  }
  // Save the chat's base branch for one repo. An empty chat keeps it with the held repos until the first message.
  function setBase(fullName, heldValue, branch) {
    if (execution()?.active()) return execution().branch(branch).then(r => r.ok ? "" : r.error);
    var id = sid();
    if (!id) {
      if (heldValue) heldBase[fullName] = heldValue; else delete heldBase[fullName];
      renderChip();
      return Promise.resolve("");
    }
    var n = ++seq;
    return api("/github/session/" + encodeURIComponent(id) + "/base", { brain: chatBrain(), full_name: fullName, branch: branch }).then(function (d) {
      if (!d || d.ok === false) return (d && d.error) || tw("gh.err_net");
      if (n === seq && id === sid()) apply(Object.assign({ icon: chipIcon }, d));
      return "";
    });
  }
  // ============================================================
  // 4. Status icons in the chat list, and the detail panel (spec 12)
  // ============================================================
  var branchNodes = '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/>';
  var SVG = {
    working: strokeIcon(branchNodes + '<circle cx="18" cy="8" r="2.5"/><path d="M6 8.5v7M18 10.5c0 4-6 3.5-10 6"/>'),
    ready: strokeIcon(branchNodes + '<path d="M6 8.5v7"/><path d="M13 13l3 3 6-6"/>'),
    merged: strokeIcon(branchNodes + '<circle cx="18" cy="14" r="2.5"/><path d="M6 8.5v7M6 8.5c0 4 5 5.5 9.5 5.5"/>'),
    broken: strokeIcon('<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>')
  };
  function iconHtml(ic) {
    var s = iconSpec(ic);
    if (!s) return "";
    var title = tw(s.key) + (s.subKey ? " · " + tw(s.subKey) : "");
    return '<span class="' + s.cls + '" role="button" tabindex="0" title="' + esc(title) + '" aria-label="' + esc(title) + '">' +
      SVG[ic.state === "open" ? "working" : ic.state] + (s.count ? "<b>" + s.count + "</b>" : "") + "</span>";
  }
  var decoSeq = 0, lastList = null;
  function decorate(listEl) {
    lastList = listEl || lastList;
    if (!lastList) return;
    var rows = Array.prototype.slice.call(lastList.querySelectorAll(".cside-item[data-sid]"));
    if (!rows.length) return;
    var n = ++decoSeq, sids = rows.map(function (r) { return r.getAttribute("data-sid"); });
    api("/github/icons?sids=" + encodeURIComponent(sids.join(","))).then(function (d) {
      if (n !== decoSeq || !d || d.ok === false) return;
      var icons = d.icons || {};
      rows.forEach(function (row) {
        var old = row.querySelector(".gh-st");
        if (old) old.remove();
        var html = iconHtml(icons[row.getAttribute("data-sid")]);
        row.classList.toggle("has-gh", !!html);
        if (!html) return;
        var tmp = document.createElement("div");
        tmp.innerHTML = html;
        var el = tmp.firstChild;
        el.addEventListener("click", function (e) { e.stopPropagation(); openDetail(row.getAttribute("data-sid")); });
        el.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); openDetail(row.getAttribute("data-sid")); } });
        row.appendChild(el);
      });
    });
  }
  var CI_KEY = { none: "gh.ci_none", pending: "gh.ci_pending", running: "gh.ci_running", green: "gh.ci_green", red: "gh.ci_red",
    no_ci: "gh.ci_no_ci", cancelled: "gh.ci_cancelled" };
  var INTEG_KEY = { no_pr: "gh.in_no_pr", pr_open: "gh.in_pr_open", ready: "gh.in_ready", merged: "gh.in_merged",
    conflict: "gh.in_conflict", merge_failed: "gh.in_merge_failed" };
  function closeDetail() { var m = document.getElementById("ghDetail"); if (m) m.remove(); }
  function detailHtml(d) {
    var work = d.work || [];
    var rows = work.length ? work.map(function (r) {
      var checks = (r.checks_summary || []).map(function (c) {
        return '<li class="gh-chk gh-chk-' + esc(c.conclusion || "") + '">' + (c.url ? '<a href="' + esc(c.url) + '" target="_blank" rel="noopener">' + esc(c.name) + "</a>" : esc(c.name)) +
          " · " + esc(c.conclusion || "") + "</li>";
      }).join("");
      var canMerge = !r.merging && (r.integ === "ready" || r.integ === "merge_failed") && (r.ci === "green" || r.ci === "no_ci");
      // Push or PR failed after green local checks: Javis retries itself; this is the shortcut.
      var canPush = !!(r.gate && r.gate.ship_failed);
      // Cross review is the person's call (owner, 08/11/2026): Review now on an open PR, and Fix / Skip on its findings.
      var found = r.review_open || [];
      var canReview = !!r.pr_number && r.integ !== "merged" && !r.reviewing && !r.merging;
      var review = r.reviewing ? '<div class="lv-meta">' + esc(tw("gh.reviewing")) + "</div>" :
        found.length ? '<div class="gh-findings"><div class="gh-local-head">' + esc(tw("gh.review_found", { n: found.length })) + "</div><ul>" +
          found.map(function (f) { return "<li><code>" + esc(f.file + ":" + f.line) + "</code> " + esc(f.problem) + (f.scenario ? " (" + esc(f.scenario) + ")" : "") + "</li>"; }).join("") +
          "</ul></div>" : "";
      return '<div class="gh-row" data-repo="' + esc(r.full_name) + '"><div class="gh-row-head"><b>' + esc(r.full_name) + "</b>" +
        (r.branch ? ' <code>' + esc(r.branch) + "</code>" : "") + "</div>" +
        '<div class="gh-row-state">' + esc(tw(CI_KEY[r.ci] || "gh.ci_none")) + " · " + esc(tw(INTEG_KEY[r.integ] || "gh.in_no_pr")) +
        (r.post_merge === "red" ? " · " + esc(tw("gh.st_post_red")) : "") + (r.fix_rounds ? " · " + esc(tw("gh.rounds", { n: r.fix_rounds })) : "") + "</div>" +
        (r.stuck_reason ? '<div class="lv-note">' + esc(r.stuck_reason) + "</div>" : "") +
        ((r.merge_block || []).length ? '<div class="lv-note">' + esc(tw("gh.needs_person")) + " " + r.merge_block.map(function (x) { return esc(x.path + " (" + x.kind + ")"); }).join(", ") + "</div>" : "") +
        (checks ? '<ul class="gh-checks">' + checks + "</ul>" : "") + review +
        '<div class="lv-form-act">' + (r.pr_url ? '<a class="s-btn-ghost" href="' + esc(r.pr_url) + '" target="_blank" rel="noopener">' + esc(tw("gh.open_pr", { n: r.pr_number })) + "</a>" : "") +
        (found.length && !r.reviewing ? '<button class="s-btn" type="button" data-rv-fix="' + esc(r.full_name) + '">' + esc(tw("gh.review_fix")) + "</button>" +
          '<button class="s-btn-ghost" type="button" data-rv-skip="' + esc(r.full_name) + '">' + esc(tw("gh.review_skip")) + "</button>" : "") +
        (canMerge && !found.length ? '<button class="s-btn" type="button" data-merge="' + esc(r.full_name) + '">' + esc(tw("gh.merge")) + "</button>" : "") +
        (canReview ? '<span class="gh-rv-now"><select class="js-input" data-rv-prov aria-label="' + esc(tw("gh.review_by")) + '"></select>' +
          '<button class="s-btn-ghost" type="button" data-rv-now="' + esc(r.full_name) + '">' + esc(tw("gh.review_now")) + "</button></span>" : "") +
        (canPush ? '<button class="s-btn" type="button" data-push="' + esc(r.full_name) + '">' + esc(tw("gh.push_again")) + "</button>" : "") +
        '<span class="lv-msg" role="status">' + (r.merging ? esc(tw("gh.merging")) : "") + "</span></div></div>";
    }).join("") : '<div class="mp-empty">' + esc(tw("gh.no_work")) + "</div>";
    var queue = (d.queue || []).length ? '<div class="gh-queue"><div class="gh-local-head">' + esc(tw("gh.queue_head")) + "</div>" +
      d.queue.map(function (q) { return '<div class="gh-local-row"><span class="gh-local-meta">' + esc(q.text) + '</span><button class="s-btn-ghost" type="button" data-unqueue="' + q.id + '">' + esc(tw("gh.queue_cancel")) + "</button></div>"; }).join("") + "</div>" : "";
    return rows + queue;
  }
  function openDetail(id) {
    if (!id) return;
    closeDetail();
    var m = document.createElement("div");
    m.id = "ghDetail"; m.className = "mp-overlay open";
    m.innerHTML = '<div class="mp-box gh-detail" style="max-width:640px" role="dialog" aria-modal="true"><div class="mp-head"><div class="mp-title">' +
      esc(tw("gh.detail_head")) + '</div><button class="mp-x" type="button" data-x="1" aria-label="' + esc(tw("gh.cancel")) + '">×</button></div>' +
      '<div class="gh-detail-body"><div class="mp-empty">' + esc(tw("gh.loading")) + "</div></div></div>";
    document.body.appendChild(m);
    m.addEventListener("click", function (e) { if (e.target === m || (e.target.closest && e.target.closest("[data-x]"))) closeDetail(); });
    var body = m.querySelector(".gh-detail-body");
    var open = function () { return document.getElementById("ghDetail") === m; };
    function load() {
      api("/github/session/" + encodeURIComponent(id) + "?brain=" + encodeURIComponent(chatBrain())).then(function (d) {
        if (!open()) return;
        if (!d || d.ok === false) { body.innerHTML = '<div class="lv-note">' + esc((d && d.error) || tw("gh.err_net")) + "</div>"; return; }
        body.innerHTML = detailHtml(d);
        // A merge started earlier (maybe before this panel was closed) is still running on the server: follow it.
        if ((d.work || []).some(function (r) { return r.merging || r.reviewing; })) setTimeout(function () { if (open()) load(); }, 3000);
        var provSel = body.querySelectorAll("[data-rv-prov]");
        if (provSel.length) reviewerOptions("").then(function (h) { provSel.forEach(function (s) { s.innerHTML = h; }); });
        function act(b, path, name, extra, busyKey) {
          var msg = b.closest(".lv-form-act").querySelector(".lv-msg");
          b.disabled = true; msg.textContent = tw(busyKey);
          api("/github/session/" + encodeURIComponent(id) + path, Object.assign({ full_name: name }, extra || {})).then(function (r) {
            decorate();
            if (!open()) return;
            if (!r || r.ok === false) { b.disabled = false; msg.textContent = (r && r.error) || tw("gh.err_net"); return; }
            if (r.reviewer) msg.textContent = tw("gh.review_started", { who: r.reviewer });
            load();
          });
        }
        body.querySelectorAll("[data-rv-now]").forEach(function (b) {
          b.onclick = function () {
            var s = b.parentElement.querySelector("[data-rv-prov]");
            act(b, "/review", b.getAttribute("data-rv-now"), { provider: s ? s.value : "" }, "gh.reviewing");
          };
        });
        body.querySelectorAll("[data-rv-fix]").forEach(function (b) {
          b.onclick = function () { act(b, "/review/fix", b.getAttribute("data-rv-fix"), null, "gh.review_fixing"); };
        });
        body.querySelectorAll("[data-rv-skip]").forEach(function (b) {
          b.onclick = function () { act(b, "/review/skip", b.getAttribute("data-rv-skip"), null, "gh.merging"); };
        });
        body.querySelectorAll("[data-merge]").forEach(function (b) {
          b.onclick = function () {
            var msg = b.parentElement.querySelector(".lv-msg");
            b.disabled = true; msg.textContent = tw("gh.merging");
            // The server merges in the background: closing this panel or the tab no longer stops it.
            api("/github/session/" + encodeURIComponent(id) + "/merge", { full_name: b.getAttribute("data-merge") }).then(function (r) {
              decorate();
              if (!open()) return;
              if (!r || r.ok === false) { b.disabled = false; msg.textContent = (r && r.error) || tw("gh.err_net"); return; }
              load();
            });
          };
        });
        body.querySelectorAll("[data-push]").forEach(function (b) {
          b.onclick = function () {
            var msg = b.parentElement.querySelector(".lv-msg");
            b.disabled = true; msg.textContent = tw("gh.pushing");
            api("/github/session/" + encodeURIComponent(id) + "/push", { full_name: b.getAttribute("data-push") }).then(function (r) {
              decorate();
              if (!open()) return;
              if (!r || r.ok === false) { b.disabled = false; msg.textContent = (r && r.error) || tw("gh.err_net"); return; }
              load();
            });
          };
        });
        body.querySelectorAll("[data-unqueue]").forEach(function (b) {
          b.onclick = function () { api("/github/session/" + encodeURIComponent(id) + "/next", { cancel: b.getAttribute("data-unqueue") }).then(load); };
        });
      });
    }
    load();
  }

  function init() {
    if (document.getElementById("cpUnder")) {
      api("/github/execution").then(function (info) {
        if (info.picker || info.history) {
          window.JavisExecutionInfo = info;
          return import("/static/cloud-execution.js?v=13");
        }
      }).catch(function () { /* Older servers keep the original GitHub menu. */ });
    }
    if (window.JavisComposerMenu) {
      window.JavisComposerMenu.register({ id: "github", order: 25, icon: LOGO, label: "execution.project",
        hint: function () { return chipText(held || names(), 18); }, panel: panel });
    }
    window.addEventListener("javis:sessions-changed", refresh);
    window.addEventListener("resize", renderChip);
    window.addEventListener("javis:i18n", renderChip);
    window.addEventListener("javis:pinned-folder-changed", renderChip);
    refresh();
    // CI and merges move on their own: refresh the icons and the chip every 30 seconds while the page is visible.
    setInterval(function () {
      if (document.hidden) return;
      decorate();
      if (sid()) refresh();
    }, 30000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();

  // `logo`: the GitHub mark, so other chat screens (Teams) show the same logo as the main chat (2026-11-06).
  // `list`: the one repo list, for the pickers of team-github.js (team chat, project, assistant).
  // `statusState` / `whyText`: the one rule for reading GET /github/status, so a failed check reads "Could not check"
  // on every screen.
  window.JavisGithubRepos = { holdLocal: function (pick) {
    if (sid() || held || attached.length) return;
    held = [pick.full_name]; heldBrain = chatBrain();
    heldBase = { [pick.full_name]: pick.base_ref };
    renderChip();
  }, renderExecution: renderChip, mount: mount, connect: connect, claimPending: claimPending, refresh: refresh, decorate: decorate, openDetail: openDetail,
    current: function () { return attached.slice(); }, logo: LOGO, list: repoList };
  Object.assign(window.JavisGithubRepos, { statusState: statusState, whyText: whyText });
})();
