// ============================================
// JAVIS OS - Account rows of the Apps page (lazy group "packs")
// Each connected service is a card that lists its accounts as rows: status dot, name, permission, "..." menu, with a
// tick box from two accounts up and a bulk bar for the ticked ones. Only the Apps page draws this, so the file
// loads with that page (nap-cham.js), not when the app opens.
//
//   JavisConnAccounts.cards(groups, conOf, view) -> HTML of every card for the current query
//   JavisConnAccounts.wire(listEl, d)            -> wires the drawn list, returns { draw, onHealth }
//   JavisConnAccounts.title / state / fold       -> the status sentence, the health reading, accent folding
//
// What it borrows from console.js comes through window.JavisConsoleKit (esc, the (i) popup, the modal helpers); the
// page's own actions (add an account, the account menu, sign in, the permission box) are passed to wire() as `d`.
// ============================================
(function () {
  "use strict";
  const K = window.JavisConsoleKit || {};
  const { esc, infoBtn, infoBody, WARN_ICON, X_ICON, PERM_META, iconInner, safeHref, connModal, mHead, closeConnModal, postJson } = K;
  const ic = (name, opts) => window.ic(name, opts);

  // ── Connected accounts as rows (2026-12-14). One row template for every service and every count, so one account
  //    and forty read the same and the list is built once. Accounts that need a fix sort first and paused ones last;
  //    past ACC_LIMIT rows a card folds and opens in place. ──
  const ACC_LIMIT = 5;

  function accFold(s) {
    return String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[\u0110\u0111]/g, "d").toLowerCase();
  }
  // What /connect/health says about one account. `fix`: one tap repairs it (the sign-in expired, or is about to).
  // `bad`: counted as needing attention and sorted first. A first start (kind "starting", often an npx download) is
  // not an error yet: amber dot, never `bad`.
  function accState(c, rec, loaded) {
    // A link connection the owner added and that answers 401 gets Sign in, also while it is off: chat leaves it off
    // until the first sign-in (javis_add_mcp), and an expired chat link must not strand it there.
    const own = (c.connector_id || "custom") === "custom" && !!c.url && !!rec && !rec.ok && rec.kind === "auth";
    const fix = !!rec && (!!c.enabled || own) && ((!rec.ok && rec.kind === "auth") || !!rec.expires_soon);
    let dot = "herr";
    if (!c.enabled) dot = "off";
    else if (!loaded) dot = "on";
    else if (!rec) dot = "hunk";
    else if (rec.ok) dot = "hok";
    else if (rec.kind === "starting") dot = "hunk";
    return { dot: dot, fix: fix, own: own, soon: fix && !!rec.ok, bad: fix || dot === "herr" };
  }
  // The full status sentence: the row's tooltip, and the first line of the account menu (a phone has no tooltip).
  function accTitle(c, rec, loaded) {
    if (!c.enabled) return window.t("cs.cn_h_off");
    if (!loaded) return "";
    if (!rec) return window.t("cs.cn_h_unchecked");
    let when = rec.checked_at ? " · " + window.t("cs.cn_h_checked") + " " + accAgo(rec.checked_at) : "";
    if (rec.expiry_note) when += " · " + rec.expiry_note;   // a sign-in Javis cannot renew (#1926, oauth_expiry.py)
    if (rec.ok) return window.t("cs.cn_h_ok", { so: rec.tools || 0 }) + when;
    if (rec.kind === "starting") return (rec.message || window.t("cs.cn_h_unchecked")) + when;
    return (rec.message || window.t("app.err_cap")) + when;
  }
  function accSort(list, health, loaded) {
    const rank = (x) => x.st.bad ? 0 : !x.c.enabled ? 3 : x.c.is_default ? 1 : 2;
    const name = (x) => String(x.c.label || x.c.name || "");
    return list.map(c => ({ c: c, rec: health[c.id], st: accState(c, health[c.id], loaded) }))
      .sort((a, b) => (rank(a) - rank(b))
        || name(a).localeCompare(name(b), undefined, { numeric: true, sensitivity: "base" })
        || String(a.c.id).localeCompare(String(b.c.id)));
  }
  // Which accounts of one service to draw. A query that matches the service itself leaves the card as it is; any
  // other query lists every matching account and folds nothing. null: the card has nothing to show for this query.
  function accPlan(con, list, view) {
    const all = accSort(list, view.health || {}, !!view.loaded);
    const q = accFold(view.q).trim();
    let pool = all, find = false;
    if (q && !accFold((con.name || con.id) + " " + (con.description || "")).includes(q)) {
      pool = all.filter(x => accFold(x.c.label || x.c.name).includes(q));
      find = true;
      if (!pool.length) return null;
    }
    // Accounts that need a fix are never folded away, however many there are. Nor is a ticked one: the bulk bar
    // acts on every ticked account of the card, so each of them has to be on screen whatever folded the card since
    // (Show less, a redraw after another action, a health check that reorders the rows).
    const limit = Math.max(ACC_LIMIT, pool.filter(x => x.st.bad).length);
    const fold = !find && pool.length > limit;
    const open = fold && !!(view.open || {})[con.id];
    const picked = view.picked || {};
    const rows = fold && !open ? pool.filter((x, i) => i < limit || picked[x.c.id]) : pool;
    // When the ticks alone already put every row on screen there is nothing left to show or to fold: no toggle.
    const toggle = fold && (open || rows.length < pool.length);
    return { all: all, pool: pool, rows: rows, fold: toggle, open: toggle && open };
  }
  // Who made it and why it sleeps (server/made_by.py). The owner's own work leaves it alone until the button is pressed.
  function makerLine(c) {
    const m = c.maker;
    if (!m) return "";
    return '<span class="mk-line' + (m.asleep ? " mk-asleep" : "") + '">' + ic(m.asleep ? "moon" : "user-round") + '<span>'
      + esc(window.t(!m.asleep ? "mk.by" : m.asleep === "gone" ? "mk.gone" : "mk.left", { ten: m.name }))
      + '</span></span><button type="button" class="mp-btn mk-use" data-use="' + esc(c.id) + '">' + ic("check") + '<span>'
      + esc(window.t("mk.use")) + '</span></button>';
  }
  function accRow(x, solo, picked, loaded) {
    const c = x.c, st = x.st, name = c.label || c.name || "?";
    // The permission is written on every row in its warning colour, as text with a shield and no box. It is drawn
    // twice: the right-hand column on a wide screen, the line under the name on a phone (CSS shows one of them).
    const level = PERM_META[c.perm] ? c.perm : "full";
    const perm = '<span class="acc-perm ' + level + '">' + ic("shield") + esc(window.t(PERM_META[level].key)) + '</span>';
    let state = "";
    if (st.fix) {
      state = '<span class="acc-st err"><span class="acc-wide">' + esc(window.t(st.soon ? "cs.cn_st_expiring" : "cs.cn_st_expired"))
        + '<span class="acc-sep">·</span></span><button type="button" class="acc-fix" data-fix="' + esc(c.id) + '">'
        + esc(window.t(st.own ? "cs.cn_sign_in" : "cs.cn_reconnect")) + '</button></span>';
    } else if (st.dot === "herr") {
      state = '<span class="acc-st err">' + esc(window.t("cs.cn_st_failed")) + '</span>';
    } else if (!c.enabled) {
      state = '<span class="acc-st">' + esc(window.t("cs.cn_h_off")) + '</span>';
    }
    // The tick box is there as soon as a service has two accounts. With one account the cell stays empty, so every
    // row of the page keeps the same left edge.
    return '<div class="acc-row' + (c.enabled ? "" : " off") + (picked ? " sel" : "") + '" data-acc="' + esc(c.id)
      + '" title="' + esc(accTitle(c, x.rec, loaded)) + '">'
      + (solo ? '<span class="acc-ck"></span>'
        : '<label class="acc-ck"><input type="checkbox" data-ck="' + esc(c.id) + '"' + (picked ? " checked" : "")
          + ' aria-label="' + esc(window.t("cs.cn_pick", { ten: name })) + '"></label>')
      + '<span class="cdot acc-dot ' + st.dot + '"></span>'
      + '<div class="acc-main"><div class="acc-name"><span>' + esc(name) + '</span>'
      + (c.is_default && !solo ? '<span class="acc-star" title="' + esc(window.t("common.default")) + '">'
          + ic("star", { cls: "ic-fill" }) + '<span class="acc-wide">' + esc(window.t("common.default")) + '</span></span>' : "")
      // One an account made for the brain it runs (brain_admin.py): not there in the other brains.
      + (c.brains ? '<span class="acc-only">' + ic("brain") + esc(window.t("cs.cn_only_brain", { ten: c.brains.join(", ") })) + '</span>' : "")
      + makerLine(c)
      + '</div><div class="acc-sub' + (state ? "" : " lone") + '">' + perm + state + '</div></div>'
      + '<div class="acc-perm-col">' + perm + '</div>'
      + '<button type="button" class="acc-more" data-conn="' + esc(c.id) + '" aria-haspopup="dialog" aria-label="'
      + esc(window.t("cs.cn_acc_menu", { ten: name })) + '">' + ic("ellipsis") + '</button></div>';
  }
  function accSummary(all) {
    const bad = all.filter(x => x.st.bad).length;
    const off = all.filter(x => !x.c.enabled && !x.st.bad).length;
    return '<span>' + esc(window.t("cs.cn_acc_count", { count: all.length })) + '</span>'
      + (bad ? '<span class="acc-sum-i bad">' + esc(window.t("cs.cn_sum_fix", { so: bad })) + '</span>' : "")
      + (off ? '<span class="acc-sum-i">' + esc(window.t("cs.cn_sum_off", { so: off })) + '</span>' : "");
  }
  // The bar that appears once a row is ticked. Its three actions are the ones the account menu has, for many at once.
  function accBulkBar(plan, picked) {
    const mine = plan.all.filter(x => picked[x.c.id]);
    if (!mine.length) return "";
    const rest = plan.pool.some(x => !picked[x.c.id]);
    const anyOn = mine.some(x => x.c.enabled);
    return '<div class="acc-bulk"><button type="button" class="acc-more" data-bulk="clear" aria-label="'
      + esc(window.t("cs.cn_bulk_clear")) + '">' + X_ICON + '</button>'
      + '<span class="acc-bulk-n" role="status">' + esc(window.t("cs.cn_bulk_n", { so: mine.length })) + '</span>'
      + (rest ? '<button type="button" class="acc-bulk-all" data-bulk="all">'
          + esc(window.t("cs.cn_bulk_all", { so: plan.pool.length })) + '</button>' : "")
      + '<span class="acc-bulk-sp"></span>'
      + '<button type="button" class="mp-btn" data-bulk="perm">' + ic("shield") + '<span>' + esc(window.t("cs.cn_bulk_perm")) + '</span></button>'
      + '<button type="button" class="mp-btn" data-bulk="pause">' + ic(anyOn ? "pause" : "play") + '<span>'
      + esc(window.t(anyOn ? "cs.cn_menu_pause" : "cs.cn_menu_resume")) + '</span></button>'
      + '<button type="button" class="mp-btn danger" data-bulk="del">' + ic("trash-2") + '<span>' + esc(window.t("common.delete")) + '</span></button></div>';
  }

  // `checked_at` of a health record is Unix seconds.
  function accAgo(ts) {
    const s = Math.max(0, Math.floor(Date.now() / 1000 - Number(ts || 0)));
    if (s < 60) return window.t("noti.ago_now");
    if (s < 3600) return window.t("noti.ago_min", { count: Math.floor(s / 60) });
    if (s < 86400) return window.t("noti.ago_hour", { count: Math.floor(s / 3600) });
    return window.t("noti.ago_day", { count: Math.floor(s / 86400) });
  }

  // One connected service: head (logo, name, count line, Add account), its account rows, and a foot that holds the
  // bulk bar and the show-all toggle. "" when the search query matches neither the service nor any account.
  function connectorCard(con, conns, view) {
    view = view || {};
    const plan = accPlan(con, conns, view);
    if (!plan) return "";
    const picked = view.picked || {};
    const solo = plan.all.length < 2;
    // The description (up to ~320 chars) and the guide link sit behind (i): the head keeps what is looked at and tapped.
    const info = esc(con.description || "")
      + (con.guide_url ? '<div class="acc-guide"><a href="' + esc(safeHref(con.guide_url))
          + '" target="_blank" rel="noopener">' + esc(window.t("cs.cn_guide_github")) + ' ↗</a></div>' : "");
    const bulk = solo ? "" : accBulkBar(plan, picked);
    const more = plan.fold
      ? '<button type="button" class="acc-all" data-acc-toggle="1" aria-expanded="' + plan.open + '">'
        + (plan.open ? esc(window.t("app.show_less")) + ic("chevron-up")
          : esc(window.t("cs.cn_show_all", { so: plan.pool.length })) + ic("chevron-down")) + '</button>'
      : "";
    return '<div class="prov-card conn-card acc-card" data-con="' + esc(con.id) + '">'
      + '<div class="prov-head"><span class="conn-ico">' + iconInner(con) + '</span>'
      + '<div class="prov-info"><div class="prov-name">' + esc(con.name || con.id) + (info ? infoBtn() : "") + '</div>'
      + '<div class="acc-sum">' + accSummary(plan.all) + '</div>'
      + (info ? infoBody(info) : "") + '</div>'
      + '<button type="button" class="mp-btn acc-add" data-addacc="' + esc(con.id) + '" aria-label="'
      + esc(window.t("cs.cn_add_account")) + '">' + ic("plus") + '<span>' + esc(window.t("cs.cn_add_account")) + '</span></button></div>'
      + '<div class="acc-rows">' + plan.rows.map(x => accRow(x, solo, !solo && !!picked[x.c.id], !!view.loaded)).join("") + '</div>'
      // The foot sticks to the bottom of the screen only while it is needed: a long list is open, or rows are ticked.
      + (bulk || more ? '<div class="acc-foot' + (bulk || plan.open ? " stick" : "") + '">' + bulk + more + '</div>' : "")
      + '</div>';
  }
  function cards(groups, conOf, view) {
    return Object.keys(groups).map(cid => connectorCard(conOf(cid), groups[cid], view)).join("");
  }

  // Deleting the ticked accounts of a card (`reload` draws the page again). The box names them, then reads
  // /connect/purge-plan for each one, with the others as `together`, and says what the single-account box says: the
  // connector's own warning and the "last copy of this key" line. It promises nothing back: a deleted connection
  // loses its saved keys at once (the 30-day trash only holds a connection's own sign-in folders).
  async function openBulkDelete(list, view, reload) {
    const SHOWN = 8;
    const names = list.slice(0, SHOWN).map(c => '<li>' + esc(c.label || c.name || "?") + '</li>').join("")
      + (list.length > SHOWN ? '<li>' + esc(window.t("cs.cn_bulk_more", { so: list.length - SHOWN })) + '</li>' : "");
    const m = connModal(mHead(esc(window.t("cs.cn_bulk_del_head", { count: list.length })))
      + '<div class="conn-form"><ul class="acc-del-list">' + names + '</ul>'
      + '<div id="bdPlan" class="acc-del-plan"><div class="mp-note">' + esc(window.t("cs.cn_pg_checking")) + '</div></div></div>'
      + '<div class="mp-foot"><span class="mp-note" id="bdNote"></span>'
      + '<button class="mp-btn" data-act="close" id="bdKeep">' + esc(window.t("cs.cn_bulk_keep")) + '</button>'
      + '<button class="mp-btn danger" id="bdGo" disabled>' + esc(window.t("cs.cn_bulk_del_go")) + '</button></div>');
    const go = m.querySelector("#bdGo"), keep = m.querySelector("#bdKeep"), note = m.querySelector("#bdNote");
    const box = m.querySelector("#bdPlan");
    // Every box of the page shares one overlay node, which stays in the document: this box is still the one on
    // screen only while the overlay is open and still holds this box's own button.
    const shown = () => go.isConnected !== false && !(m.classList && !m.classList.contains("open"));
    const ids = list.map(c => c.id);
    const plans = [];
    for (const c of list) {   // one at a time: a plan walks the connection's folders and its log
      let p = null;
      try {
        p = await (await fetch("/connect/purge-plan?id=" + encodeURIComponent(c.id)
          + "&together=" + encodeURIComponent(ids.filter(x => x !== c.id).join(",")))).json();
      } catch (e) {}
      plans.push(p);
    }
    if (!shown()) return;   // closed, or replaced by another box, while reading
    const warn = (html) => '<div class="mp-note acc-del-warn">' + WARN_ICON + " " + html + '</div>';
    if (plans.some(p => !p || !p.ok)) {
      // What would be lost could not be read: no delete from a box that cannot say it.
      box.innerHTML = warn(esc(window.t("cs.cn_pg_read_err")));
      go.remove();
      keep.textContent = window.t("common.close");
      return;
    }
    const warns = [];
    plans.forEach(p => { if (p.warning && !warns.includes(p.warning)) warns.push(p.warning); });
    const last = plans.map(p => (p.items || []).find(i => i.kind === "last_key")).find(Boolean);
    box.innerHTML = warns.map(w => warn(esc(w))).join("")
      + (last ? warn('<b>' + esc(last.label) + '.</b> ' + esc(last.note || "")) : "")
      + '<div class="mp-note">' + esc(window.t("cs.cn_bulk_del_note")) + '</div>';
    go.disabled = false;
    go.onclick = async () => {
      go.disabled = keep.disabled = true;
      note.textContent = window.t("cs.cn_deleting");
      const failed = [];
      for (const c of list) {
        const r = await postJson("/connect/delete", { id: c.id, hard: false, purge_audit: false });
        if (r && r.ok) delete view.picked[c.id];
        else failed.push(c.label || c.name || c.id);
      }
      // The box may have been closed with its X meanwhile: then another dialog could be open, and is left alone.
      const here = shown();
      if (!failed.length || !here) { if (here) closeConnModal(); reload(); return; }
      // Some could not be deleted (in the middle of a job, most often): the box stays to name them, while the
      // page behind already shows the others gone.
      note.innerHTML = WARN_ICON + " " + esc(window.t("cs.cn_bulk_del_failed", { so: failed.length })) + " " + esc(failed.join(", "));
      go.remove();
      keep.disabled = false; keep.textContent = window.t("common.close");
      reload();
    };
  }

  // Wires one drawn list (#connList). The rows are redrawn from `view` (health, query, ticks, open cards), so their
  // buttons are wired once on the list, not on each node. `d` is what the page knows: el, view, conns, groups, byId,
  // conOf, ctx, and its own actions add, menu, signIn, reconnect, perm, reload. Returns draw() (how many cards are
  // left for the current query) and onHealth() for the health timer.
  function wireAccounts(connList, d) {
    const el = d.el, view = d.view, conns = d.conns, groups = d.groups, byId = d.byId;
    const healthKey = () => conns.map(c => {
      const st = accState(c, view.health[c.id], view.loaded);
      return c.id + ":" + st.dot + (st.fix ? "f" : "") + (st.soon ? "s" : "");
    }).join("|");
    let drawnKey = healthKey();
    let pausing = false;
    function drawAccounts() {
      if (!conns.length) return 0;   // the empty-state line stays
      // Keyboard focus survives the redraw: the same control is found again by its data attribute.
      const act = document.activeElement;
      let again = "";
      if (act && connList.contains(act) && act.dataset) {
        const card = act.closest("[data-con]");
        const scope = card ? '[data-con=' + JSON.stringify(card.dataset.con) + '] ' : "";
        const key = ["ck", "conn", "fix", "bulk", "accToggle", "addacc"].find(k => act.dataset[k] !== undefined);
        if (key) again = scope + "[data-" + key.replace(/[A-Z]/g, ch => "-" + ch.toLowerCase()) + "=" + JSON.stringify(act.dataset[key]) + "]";
      }
      connList.innerHTML = cards(groups, d.conOf, view);
      drawnKey = healthKey();
      const back = again ? connList.querySelector(again) : null;
      if (back) back.focus();
      return connList.querySelectorAll(".conn-card").length;
    }
    connList.onchange = (e) => {
      const ck = e.target.closest ? e.target.closest("input[data-ck]") : null;
      if (!ck) return;
      if (ck.checked) view.picked[ck.dataset.ck] = true; else delete view.picked[ck.dataset.ck];
      drawAccounts();
    };
    connList.onclick = async (e) => {
      const b = e.target.closest ? e.target.closest("[data-addacc],[data-conn],[data-fix],[data-use],[data-acc-toggle],[data-bulk]") : null;
      if (!b || !connList.contains(b)) return;
      const card = b.closest("[data-con]");
      const cid = card ? card.dataset.con : "";
      const acc = (id) => conns.find(x => x.id === id);
      if (b.dataset.addacc !== undefined) return d.add(el, byId[b.dataset.addacc], false, d.ctx);
      if (b.dataset.conn !== undefined) {
        const c = acc(b.dataset.conn);
        if (c) d.menu(el, c, byId[c.connector_id], d.ctx);
        return;
      }
      if (b.dataset.fix !== undefined) {
        const c = acc(b.dataset.fix);
        if (!c) return;
        return accState(c, view.health[c.id], view.loaded).own ? d.signIn(el, c) : d.reconnect(el, c, byId[c.connector_id]);
      }
      if (b.dataset.use !== undefined) {
        const c = acc(b.dataset.use);
        if (!c || !confirm(window.t("mk.use_ask", { ten: c.maker.name }))) return;
        await postJson("/connect/update", { id: c.id, take_over: true, enabled: true });
        return d.reload();
      }
      if (b.dataset.accToggle !== undefined) {
        view.open[cid] = !view.open[cid];
        drawAccounts();
        // Folding a long list back leaves the screen far below the card: bring the card back into view.
        const now = connList.querySelector('[data-con=' + JSON.stringify(cid) + ']');
        if (!view.open[cid] && now && now.scrollIntoView) now.scrollIntoView({ block: "nearest" });
        return;
      }
      const mine = (groups[cid] || []).filter(c => view.picked[c.id]);
      const kind = b.dataset.bulk;
      if (kind === "clear") {
        mine.forEach(c => delete view.picked[c.id]);
        drawAccounts();
        // The bar went with its X button: the keyboard goes back to the card's first tick box, not to the page top.
        const first = connList.querySelector('[data-con=' + JSON.stringify(cid) + '] input[data-ck]');
        if (first) first.focus();
      }
      else if (kind === "all") {
        const plan = accPlan(d.conOf(cid), groups[cid] || [], view);
        if (plan) plan.pool.forEach(x => { view.picked[x.c.id] = true; });
        drawAccounts();
      } else if (!mine.length) return;
      else if (kind === "perm") d.perm(el, mine, byId[cid]);
      else if (kind === "del") openBulkDelete(mine, view, d.reload);
      else if (kind === "pause") {
        // Pause the ones that are on; when every ticked account is already paused, the button resumes them.
        // /connect/toggle flips, so a second run while the first is still going would undo it: one at a time.
        if (pausing) return;
        pausing = true;
        const on = mine.filter(c => c.enabled);
        b.disabled = true;
        try {
          for (const c of (on.length ? on : mine)) await postJson("/connect/toggle", { id: c.id });
        } finally { pausing = false; }
        mine.forEach(c => delete view.picked[c.id]);
        d.reload();
      }
    };
    // After a health check. One that changes no dot and no fix only refreshes the tooltips, so the list does not
    // flicker every minute.
    const onHealth = () => {
      if (healthKey() !== drawnKey) { drawAccounts(); return; }
      connList.querySelectorAll(".acc-row[data-acc]").forEach(row => {
        const c = conns.find(x => x.id === row.dataset.acc);
        if (c) row.title = accTitle(c, view.health[c.id], view.loaded);
      });
    };
    return { draw: drawAccounts, onHealth: onHealth };
  }

  window.JavisConnAccounts = {
    LIMIT: ACC_LIMIT, fold: accFold, state: accState, title: accTitle, sort: accSort, plan: accPlan, row: accRow,
    summary: accSummary, bulkBar: accBulkBar, card: connectorCard, cards: cards, openBulkDelete: openBulkDelete,
    wire: wireAccounts,
  };
})();
