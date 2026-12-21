// ============================================
// JAVIS OS - the Sharing page (lazy group "share", 2026-12-21)
// Everything the owner handed to other people, in one list: the public links of files and conversations (anyone with
// the address can open them, no expiry, no password) and what a plugin shared with a team or one person
// (GET /share/others, server/share_sources.py). Each row says whom it is shared with and can be taken back.
// Why the page exists: a public link never expires, so without one place to see them all a link sent by mistake stays
// open for good. Order of use: see what is live and who reads it, find one fast, then copy, edit or take it back.
// - One low summary row: links, total views, views in the last 7 days, items shared with people.
// - Filter chips (all, files, conversations, one per plugin kind, never viewed) and a sort (newest, most viewed,
//   recently viewed): "never viewed" plus "oldest" is how a forgotten link gets found and revoked.
// - Row actions are icons like the Tasks page (open, copy, QR, edit, revoke); revoke asks first, it cannot be undone.
// - Edit is one dialog for the name AND the custom address (/s/<slug>); the random token keeps working.
// This code lived in console.js until 2026-12-21; it moved here so opening the app no longer parses it.
// ============================================
(function () {
  "use strict";
  const K = () => window.JavisConsoleKit || {};
  const esc = (s) => K().esc(s);
  const ic = (n, o) => (typeof window.ic === "function" ? window.ic(n, o) : "");
  const t = (k, p) => window.t(k, p);
  const renderGen = () => (K().renderGen ? K().renderGen() : 0);
  // Links per page, and the list size from which the search box shows (from the second link).
  const SHARE_PER_PAGE = 20;
  const SHARE_SEARCH_MIN = 1;

  async function renderSharePage(el) {
    const gen = renderGen();
    const state = { query: "", filter: "all", sort: "new", page: 0 };
    let savedFilter = "";
    try {
      const saved = JSON.parse(localStorage.getItem("javis.share.view") || "{}");
      savedFilter = String(saved.filter || "");
      if (["new", "views", "recent"].indexOf(saved.sort) >= 0) state.sort = saved.sort;
    } catch (e) {}
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    let links = [];
    // What plugins shared with a team or a person (GET /share/others, server/share_sources.py). Asked at the same
    // time but never awaited here: the public links are drawn first and the plugin items join the list when they come.
    // A slow, hung or failing plugin leaves the links on the page (review of 2026-12-21).
    let others = { sources: [], items: [], failed: [] };
    const othersP = fetchOthers();
    try {
      const r = await fetch("/share/list");
      const d = await r.json();
      links = (d && d.items) || [];
    } catch (e) {
      el.innerHTML = `<div class="settings-page"><div class="settings-card compact"><p>${esc(t("app.err_net"))}</p></div></div>`;
      return;
    }
    if (gen !== renderGen()) return;
    othersP.then((o) => {
      if (!o || gen !== renderGen()) return;
      try { if (o.strings && window.JavisI18n && window.JavisI18n.addStrings) window.JavisI18n.addStrings(o.strings); } catch (e) {}
      others = { sources: o.sources || [], items: Array.isArray(o.items) ? o.items : [], failed: o.failed || [] };
      if (state.filter === "all" && extKinds().indexOf(savedFilter) >= 0) state.filter = savedFilter;
      if (others.items.length || others.failed.length) draw();
    });
    // A plugin kind's filter is "ext:<plugin>:<kind>", offered only while that kind has items.
    const extKinds = () => {
      const seen = [];
      others.items.forEach((x) => { const k = "ext:" + x.source + ":" + x.kind; if (seen.indexOf(k) < 0) seen.push(k); });
      return seen;
    };
    if (["all", "file", "chat", "unseen"].indexOf(savedFilter) >= 0 || extKinds().indexOf(savedFilter) >= 0) state.filter = savedFilter;
    // The label of a plugin kind: the plugin's own word in the owner's language when it gave a key, else its text.
    function kindLabel(source, kind) {
      const src = (others.sources || []).find((x) => x.slug === source);
      const lab = src && src.kinds && src.kinds[kind];
      if (!lab) return kind;
      if (lab.key) { const v = t(lab.key); if (v && v !== lab.key) return v; }
      return lab.text || kind;
    }
    // Gives up after 15 s, so a hung plugin never keeps a browser connection open for good.
    function fetchOthers() {
      const ctl = typeof AbortController === "function" ? new AbortController() : null;
      const stop = ctl ? setTimeout(() => ctl.abort(), 15000) : 0;
      return fetch("/share/others", ctl ? { signal: ctl.signal } : undefined)
        .then((x) => (x.ok ? x.json() : null)).catch(() => null)
        .then((o) => { if (stop) clearTimeout(stop); return o; });
    }
    const stats = (m) => (m && m.stats) || { views: 0, visitors: 0, last: 0, week: 0, days: [] };
    const num = (n) => Number(n || 0).toLocaleString();
    draw();

    function remember() {
      try { localStorage.setItem("javis.share.view", JSON.stringify({ filter: state.filter, sort: state.sort })); } catch (e) {}
    }
    // Strip marks so "ghi chu" finds "ghi-chú". Declared here, not borrowed: tests run this function on its own.
    function plain(x) {
      return String(x || "").normalize("NFD").replace(/[̀-ͯ]/g, "")
        .replace(/[\u0111\u0110]/g, "d").toLowerCase();
    }
    // Search by link name, path or custom address; several words must ALL match, to narrow down step by step.
    // Public links and plugin items in one list. A plugin item has no views, so the view sorts put it after the links.
    function visible() {
      const words = plain(state.query).trim().split(/\s+/).filter(Boolean);
      const ext = state.filter.indexOf("ext:") === 0;
      const hit = (hay) => !words.length || words.every((w) => hay.indexOf(w) >= 0);
      let out = ext ? [] : links.filter((m) => {
        if (state.filter === "file" && m.loai === "hoi_thoai") return false;
        if (state.filter === "chat" && m.loai !== "hoi_thoai") return false;
        if (state.filter === "unseen" && stats(m).views > 0) return false;
        return hit(plain((m.ten || "") + " " + (m.path || "") + " " + (m.slug || "")));
      });
      if (state.filter === "all" || ext) {
        others.items.forEach((x) => {
          if (ext && state.filter !== "ext:" + x.source + ":" + x.kind) return;
          if (hit(plain(x.name + " " + x.to + " " + kindLabel(x.source, x.kind)))) out.push({ ext: x, tao_luc: x.created });
        });
      }
      const by = {
        new: (a, b) => (b.tao_luc || 0) - (a.tao_luc || 0),
        views: (a, b) => stats(b).views - stats(a).views || (b.tao_luc || 0) - (a.tao_luc || 0),
        recent: (a, b) => (stats(b).last || 0) - (stats(a).last || 0) || (b.tao_luc || 0) - (a.tao_luc || 0),
      }[state.sort];
      return out.slice().sort(by);
    }

    function draw() {
      if (!links.length && !others.items.length && !others.failed.length) {
        el.innerHTML = `<div class="settings-page"><div class="settings-card compact">
          <p>${esc(t("share.empty"))}</p></div></div>`;
        return;
      }
      const JI = window.JavisInfo;
      const infoBtn = () => (JI ? JI.btn(t("info.more")) : "");
      const infoBody = (h) => (JI ? JI.body(h) : '<div class="info-body">' + h + "</div>");
      const total = links.reduce((s, m) => s + stats(m).views, 0);
      const week = links.reduce((s, m) => s + stats(m).week, 0);
      const all = links.length + others.items.length;
      const showSearch = all > SHARE_SEARCH_MIN;
      const extChip = (v) => {
        const p = v.split(":");
        return `<button type="button" class="share-chip${state.filter === v ? " on" : ""}" data-share-filter="${esc(v)}" aria-pressed="${state.filter === v}">${esc(kindLabel(p[1], p.slice(2).join(":")))}</button>`;
      };
      const chip = (v, key) => `<button type="button" class="share-chip${state.filter === v ? " on" : ""}" data-share-filter="${v}" aria-pressed="${state.filter === v}">${esc(t(key))}</button>`;
      const opt = (v, key) => `<option value="${v}"${state.sort === v ? " selected" : ""}>${esc(t(key))}</option>`;
      el.innerHTML = `<div class="settings-page"><div class="settings-card share-card">
        <div class="share-sum">
          <span class="share-stat"><b class="share-total">${links.length}</b> ${esc(t("share.live_links"))}</span>
          ${others.items.length ? `<span class="share-stat">${ic("users")}<b>${others.items.length}</b> ${esc(t("share.to_people"))}</span>` : ""}
          <span class="share-stat">${ic("eye")}<b>${num(total)}</b> ${esc(t("share.views"))}</span>
          <span class="share-stat">${ic("trending-up")}<b>${num(week)}</b> ${esc(t("share.in_7_days"))}</span>
          ${infoBtn()}
        </div>
        ${infoBody(esc(t("share.warn")) + "<br><br>" + esc(t("share.stats_info")))}
        ${others.failed.length ? `<p class="share-warn" role="status">${ic("triangle-alert")}${esc(t("share.others_failed"))}</p>` : ""}
        ${showSearch ? `<input id="shareSearch" class="share-search" type="search" spellcheck="false"
          autocomplete="off" placeholder="${esc(t("share.search_ph"))}" value="${esc(state.query)}">` : ""}
        <div class="share-tools">
          <div class="share-chips" role="group">${chip("all", "share.f_all")}${chip("file", "share.f_file")}${chip("chat", "share.f_chat")}${extKinds().map(extChip).join("")}${chip("unseen", "share.f_unseen")}</div>
          <label class="share-sort">${ic("arrow-up-down")}<select id="shareSort" aria-label="${esc(t("share.sort"))}">${opt("new", "share.s_new")}${opt("views", "share.s_views")}${opt("recent", "share.s_recent")}</select></label>
        </div>
        <div class="share-count" id="shareCount"></div>
        <div class="share-list" id="shareList"></div>
      </div></div>`;
      drawList();
      const box = el.querySelector("#shareSearch");
      // Typing redraws ONLY the list, never this card, so the box keeps focus and the caret stays put.
      if (box) box.oninput = () => { state.query = box.value; state.page = 0; drawList(); };
      el.querySelectorAll("[data-share-filter]").forEach((b) => {
        b.onclick = () => { state.filter = b.dataset.shareFilter; state.page = 0; remember(); draw(); };
      });
      const sel = el.querySelector("#shareSort");
      if (sel) sel.onchange = () => { state.sort = sel.value; state.page = 0; remember(); drawList(); };
    }

    // Filter, sort, then page with the shared pager (window.JavisPager, same as Skills and the log panel).
    function drawList() {
      const box = el.querySelector("#shareList");
      if (!box) return;
      const rows = visible();
      const all = () => links.length + others.items.length;
      const count = el.querySelector("#shareCount");
      if (count) count.textContent = (state.query.trim() || state.filter !== "all")
        ? t("share.count", { so: rows.length, tong: all() }) : "";
      const empty = `<div class="share-empty">${esc(t("share.no_match"))}</div>`;
      const P = (typeof window !== "undefined" && window.JavisPager) || null;
      if (P) {
        P(box, rows, SHARE_PER_PAGE, (page) => page.map(row).join(""), empty,
          { page: state.page, onPage: (p) => { state.page = p; } });
      } else {
        box.innerHTML = rows.length ? rows.map(row).join("") : empty;
      }
      // ONE handler on the list box, not one per button: the pager redraws the rows when the page turns, and buttons
      // wired one by one were dead from page 2 on (bug until 2026-11-06).
      box.onclick = (e) => {
        const b = e && e.target && e.target.closest
          ? e.target.closest("[data-share-revoke],[data-share-copy],[data-share-qr],[data-share-edit],[data-share-unshare]") : null;
        if (!b || b.disabled) return undefined;
        if (b.dataset.shareUnshare) return unshare(b);
        if (b.dataset.shareRevoke) return revoke(b);
        if (b.dataset.shareCopy) return copy(b);
        if (b.dataset.shareQr) return qr(b.dataset.shareQr);
        return edit(b.dataset.shareEdit);
      };
    }

    function ago(sec) {
      const s = Math.max(0, Date.now() / 1000 - sec);
      if (s < 60) return t("share.ago_now");
      if (s < 3600) return t("share.ago_min", { n: Math.floor(s / 60) });
      if (s < 86400) return t("share.ago_hour", { n: Math.floor(s / 3600) });
      if (s < 30 * 86400) return t("share.ago_day", { n: Math.floor(s / 86400) });
      return when(sec);
    }
    function when(sec) {
      try { return new Date(sec * 1000).toLocaleDateString(); } catch (e) { return ""; }
    }
    // 14 bars, oldest first; a bar's height is its share of the busiest day. Only drawn once the link has views.
    function spark(days) {
      const top = Math.max.apply(null, (days || []).concat([0]));
      if (!top) return "";
      return `<span class="share-spark" title="${esc(t("share.chart"))}" aria-hidden="true">${days.map((n) =>
        `<i style="height:${n ? Math.max(12, Math.round((n / top) * 100)) : 4}%"${n ? "" : ' class="z"'}></i>`).join("")}</span>`;
    }

    // A plugin's item: what it is, whom it is shared with, and one button to take it back.
    function extRow(x) {
      const kind = kindLabel(x.source, x.kind);
      return `<div class="share-row share-ext">
        <div class="share-info">
          <div class="share-name">${esc(x.name)}</div>
          <div class="share-path">${esc(kind)}${x.created ? " · " + esc(when(x.created)) : ""}</div>
          <div class="share-to">${ic("users")}<span>${esc(t("share.to", { ai: x.to }))}</span></div>
        </div>
        <div class="share-acts">
          <button type="button" class="share-ib bad" data-share-unshare="${esc(encodeURIComponent(x.source) + "/" + encodeURIComponent(x.id))}" aria-label="${esc(t("share.a_unshare") + ": " + x.name)}" title="${esc(t("share.a_unshare"))}">${ic("trash-2")}</button>
        </div>
      </div>`;
    }

    function row(m) {
      if (m.ext) return extRow(m.ext);
      const url = location.origin + m.url;
      const name = m.ten || String(m.path || "").split("/").pop() || m.path;
      const st = stats(m);
      const chat = m.loai === "hoi_thoai";
      const where = chat ? ic("messages-square") + " " + esc(t("share.chat_label")) : esc(m.path || "");
      const seen = st.views
        ? `<span class="share-views">${ic("eye")}<b>${num(st.views)}</b></span>`
          + `<span>${esc(t("share.visitors", { n: num(st.visitors) }))}</span>`
          + `<span>${esc(t("share.week", { n: num(st.week) }))}</span>`
          + (st.last ? `<span>${esc(t("share.last_seen", { t: ago(st.last) }))}</span>` : "")
        : `<span class="share-views none">${ic("eye-off")}${esc(t("share.never"))}</span>`;
      const b = (attr, val, icon, key, cls) => `<button type="button" class="share-ib${cls ? " " + cls : ""}" ${attr}="${esc(val)}" aria-label="${esc(t(key) + ": " + name)}" title="${esc(t(key))}">${ic(icon)}</button>`;
      return `<div class="share-row" data-token="${esc(m.token)}">
        <div class="share-info">
          <div class="share-name">${esc(name)}</div>
          <div class="share-path">${where}${m.tao_luc ? " · " + esc(when(m.tao_luc)) : ""}</div>
          <div class="share-to">${ic("globe")}<span>${esc(t("share.to_anyone"))}</span></div>
          <a class="share-url" href="${esc(url)}" target="_blank" rel="noopener">${esc(url)}</a>
          <div class="share-meta">${seen}${spark(st.days)}</div>
        </div>
        <div class="share-acts">
          <a class="share-ib" href="${esc(url)}" target="_blank" rel="noopener" aria-label="${esc(t("share.a_open") + ": " + name)}" title="${esc(t("share.a_open"))}">${ic("external-link")}</a>
          ${b("data-share-copy", url, "copy", "share.a_copy")}
          ${b("data-share-qr", m.token, "qr-code", "share.a_qr")}
          ${b("data-share-edit", m.token, "pencil", "share.a_edit")}
          ${b("data-share-revoke", m.token, "trash-2", "share.a_revoke", "bad")}
        </div>
      </div>`;
    }

    function copy(b) {
      const url = b.dataset.shareCopy;
      const done = () => {
        b.innerHTML = ic("check");
        b.classList.add("ok");
        b.title = t("common.copied");
        setTimeout(() => { b.innerHTML = ic("copy"); b.classList.remove("ok"); b.title = t("share.a_copy"); }, 1400);
      };
      writeClipboard(url, done);
    }
    // The QR dialog's labelled Copy button: same clipboard path, its own "copied" feedback.
    function copyText(url, b) {
      writeClipboard(url, () => {
        const was = b.innerHTML;
        b.innerHTML = ic("check") + " " + esc(t("common.copied"));
        setTimeout(() => { b.innerHTML = was; }, 1400);
      });
    }
    function writeClipboard(url, done) {
      // execCommand fallback: navigator.clipboard does not exist over plain HTTP on a LAN.
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(url).then(done).catch(() => {});
      } else {
        const o = document.createElement("textarea");
        o.value = url; document.body.appendChild(o); o.select();
        try { document.execCommand("copy"); done(); } catch (e) {}
        o.remove();
      }
    }

    // QR of the link's current address (owner, 2026-11-06): drawn by the server (/share/qr, segno), shown big enough to
    // scan off a screen, with a PNG download for print. Same dialog shell as Edit.
    function qr(token) {
      const m = links.find((x) => x.token === token);
      if (!m) return;
      const url = location.origin + m.url;
      const src = (fmt, dl) => "/share/qr?token=" + encodeURIComponent(token) + "&origin=" + encodeURIComponent(location.origin)
        + "&fmt=" + fmt + (dl ? "&dl=1" : "");
      const dlg = document.createElement("div");
      dlg.className = "share-dlg-wrap";
      dlg.innerHTML = `<div class="share-dlg-scrim" data-dlg="close"></div>
        <div class="share-dlg share-qr-dlg" role="dialog" aria-modal="true" aria-label="${esc(t("share.qr_title"))}">
          <div class="share-dlg-h"><b>${esc(m.ten || t("share.qr_title"))}</b>
            <button type="button" class="share-ib" data-dlg="close" aria-label="${esc(t("common.cancel"))}">${ic("x")}</button></div>
          <img class="share-qr-img" src="${esc(src("svg"))}" alt="${esc(t("share.qr_title") + ": " + url)}" width="240" height="240">
          <div class="share-qr-url">${esc(url)}</div>
          <div class="share-dlg-acts">
            <button type="button" class="gcard-btn ghost" data-dlg="copy">${ic("copy")} ${esc(t("share.a_copy"))}</button>
            <a class="gcard-btn" data-dlg="png" href="${esc(src("png", true))}" download>${ic("download")} ${esc(t("share.qr_png"))}</a>
          </div>
        </div>`;
      document.body.appendChild(dlg);
      const close = () => { document.removeEventListener("keydown", onKey); dlg.remove(); };
      const onKey = (e) => { if (e.key === "Escape") close(); };
      document.addEventListener("keydown", onKey);
      dlg.querySelectorAll('[data-dlg="close"]').forEach((x) => { x.onclick = close; });
      const cp = dlg.querySelector('[data-dlg="copy"]');
      if (cp) cp.onclick = () => copyText(url, cp);
    }

    // One dialog for the name and the custom address. Phone: a sheet from the bottom (CSS), like the Tasks page.
    function edit(token) {
      const m = links.find((x) => x.token === token);
      if (!m) return;
      const dlg = document.createElement("div");
      dlg.className = "share-dlg-wrap";
      dlg.innerHTML = `<div class="share-dlg-scrim" data-dlg="close"></div>
        <div class="share-dlg" role="dialog" aria-modal="true" aria-label="${esc(t("share.edit_title"))}">
          <div class="share-dlg-h"><b>${esc(t("share.edit_title"))}</b>
            <button type="button" class="share-ib" data-dlg="close" aria-label="${esc(t("common.cancel"))}">${ic("x")}</button></div>
          <label class="share-fld"><span>${esc(t("share.f_name"))}</span>
            <input type="text" data-dlg-name="1" maxlength="120" value="${esc(m.ten || "")}" placeholder="${esc(t("share.f_name_ph"))}"></label>
          <label class="share-fld"><span>${esc(t("share.f_slug"))}</span>
            <span class="share-slug"><span class="share-slug-pre">/s/</span>
            <input type="text" data-dlg-slug="1" maxlength="64" spellcheck="false" autocapitalize="off" autocomplete="off" value="${esc(m.slug || "")}" placeholder="${esc(t("share.f_slug_ph"))}"></span></label>
          <div class="share-dlg-note">${esc(t("share.slug_note"))}</div>
          <div class="share-dlg-note">${esc(t("share.token_url"))}: <span class="share-tok">${esc(location.origin + (m.token_url || "/s/" + m.token))}</span></div>
          <div class="share-dlg-err" data-dlg-err="1" role="alert"></div>
          <div class="share-dlg-acts">
            <button type="button" class="gcard-btn ghost" data-dlg="close">${esc(t("common.cancel"))}</button>
            <button type="button" class="gcard-btn" data-dlg="save">${esc(t("common.save"))}</button>
          </div>
        </div>`;
      document.body.appendChild(dlg);
      const nameIn = dlg.querySelector("[data-dlg-name]");
      const slugIn = dlg.querySelector("[data-dlg-slug]");
      const err = dlg.querySelector("[data-dlg-err]");
      const close = () => { document.removeEventListener("keydown", onKey); dlg.remove(); };
      const onKey = (e) => {
        if (e.key === "Escape") close();
        else if (e.key === "Enter" && e.target && e.target.tagName === "INPUT") save();
      };
      document.addEventListener("keydown", onKey);
      dlg.querySelectorAll('[data-dlg="close"]').forEach((x) => { x.onclick = close; });
      const saveBtn = dlg.querySelector('[data-dlg="save"]');
      if (saveBtn) saveBtn.onclick = () => save();
      if (nameIn && nameIn.focus) nameIn.focus();
      async function save() {
        if (saveBtn) saveBtn.disabled = true;
        try {
          const r = await (await fetch("/share/rename", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ token, nhan: nameIn ? nameIn.value : m.ten, slug: slugIn ? slugIn.value : m.slug }),
          })).json();
          if (r && r.ok) {
            m.ten = r.ten; m.slug = r.slug || ""; if (r.url) m.url = r.url;
            close();
            drawList();
            return;
          }
          if (err) err.textContent = (r && r.error) || t("share.rename_fail");
        } catch (e) {
          if (err) err.textContent = t("share.rename_fail");
        }
        if (saveBtn) saveBtn.disabled = false;
      }
    }

    async function unshare(b) {
      // One attribute holds both halves, "<source>/<id>", each URI-encoded so a "/" inside an id cannot split it.
      const cut = String(b.dataset.shareUnshare || "").split("/");
      let source = "", id = "";
      try { source = decodeURIComponent(cut[0] || ""); id = decodeURIComponent(cut.slice(1).join("/")); } catch (e) { return; }
      const x = others.items.find((y) => y.source === source && y.id === id);
      if (!x || !window.confirm(t("share.unshare_ask", { ten: x.name, ai: x.to }))) return;
      b.disabled = true;
      try {
        const r = await fetch("/share/others/revoke", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ source, id }),
        });
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.ok) { b.disabled = false; window.alert((d && d.error) || t("share.unshare_fail")); return; }
        others.items = others.items.filter((y) => !(y.source === source && y.id === id));
        if (state.filter.indexOf("ext:") === 0 && extKinds().indexOf(state.filter) < 0) state.filter = "all";
        draw();
      } catch (e) { b.disabled = false; }
    }

    async function revoke(b) {
      const token = b.dataset.shareRevoke;
      const m = links.find((x) => x.token === token);
      if (!window.confirm(t("share.revoke_ask", { ten: (m && m.ten) || token }))) return;
      b.disabled = true;
      try {
        await fetch("/share/revoke", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token }),
        });
        links = links.filter((x) => x.token !== token);
        // Redraw the WHOLE card: the totals drop and the search box may fall under its threshold. The query lives in
        // `state`, so it survives, and so does the page number (the pager clamps it when the last page empties).
        draw();
      } catch (e) { b.disabled = false; }
    }
  }

  window.JavisSharePage = { render: renderSharePage };
})();
