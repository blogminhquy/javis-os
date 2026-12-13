/* Team member accounts (2026-11-30, server/team_members.py).
 *
 * Two screens and the rail:
 *   - renderOwnerPanel(host): the owner's "Members" tab on the Account page. Add a member (username, display name,
 *     temporary password, role), change a role, lock or unlock, set a new password, delete.
 *   - renderMemberAccount(el): what a member sees on the Account page: who they are, their role, a password change and
 *     sign out. Nothing of the owner's account.
 *
 * Loads with the Account page (lazy group "thanhvien"). The member rail lives in console.js (MEMBER_PAGES), since it
 * is needed before any page. window.JavisMember is set by the server in the page itself (main.root) for a member.
 */
(function () {
  "use strict";

  const tw = (k, p) => (window.t ? window.t(k, p) : k);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const ROLES = ["admin", "manager", "staff", "viewer"];
  // Pages the owner ticks per member (server/team_members.py PAGE_CHOICES).
  const PAGE_CHOICES = ["conversations", "tasks", "files", "skills", "chat",
    "workspace", "teams", "plugins", "webhooks", "mcp", "packs", "channels", "logins", "models", "settings", "share"];
  const ADMIN_ONLY_PAGES = ["models", "settings", "share"];
  // Pages that hand the member the owner's powers or secrets: a tick asks first.
  const RISKY_PAGES = ["chat", "workspace", "teams", "plugins", "webhooks", "mcp", "packs", "channels", "logins", "models", "settings", "share"];
  // Written out key by key, like roleLabel: tests/js/test_i18n.mjs finds every key a script asks for.
  function pageLabel(id) {
    return id === "conversations" ? tw("page.conversations.label") : id === "tasks" ? tw("page.tasks.label")
      : id === "files" ? tw("page.files.label") : id === "skills" ? tw("page.skills.label")
      : id === "workspace" ? tw("page.workspace.label") : id === "teams" ? tw("page.teams.label")
      : id === "plugins" ? tw("page.plugins.label") : id === "webhooks" ? tw("page.webhooks.label")
      : id === "mcp" ? tw("page.mcp.label") : id === "packs" ? tw("page.packs.label")
      : id === "channels" ? tw("page.channels.label") : id === "logins" ? tw("page.logins.label")
      : id === "models" ? tw("page.models.label") : id === "settings" ? tw("page.settings.label")
      : id === "share" ? tw("page.share.label") : tw("page.chat.label");
  }
  function pageBoxes(cur, role) {
    return PAGE_CHOICES.filter((id) => role === "admin" || !ADMIN_ONLY_PAGES.includes(id))
      .map((id) => `<label class="tmm-page"><input type="checkbox" value="${id}"${(cur || []).includes(id) ? " checked" : ""}> ${esc(pageLabel(id))}${RISKY_PAGES.includes(id) ? " " + ic("triangle-alert") : ""}</label>`).join(" ");
  }

  // Written out key by key: tests/js/test_i18n.mjs finds every key a script asks for, and a glued key hides from it.
  function roleLabel(r) {
    return r === "admin" ? tw("tm.role.admin") : r === "manager" ? tw("tm.role.manager") : r === "staff" ? tw("tm.role.staff") : tw("tm.role.viewer");
  }
  function roleDesc(r) {
    return r === "admin" ? tw("tm.role_desc.admin") : r === "manager" ? tw("tm.role_desc.manager") : r === "staff" ? tw("tm.role_desc.staff") : tw("tm.role_desc.viewer");
  }

  async function api(method, url, body) {
    const opt = { method, headers: {} };
    if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
    let r, d = {};
    try { r = await fetch(url, opt); d = await r.json(); } catch (e) { return { ok: false, error: tw("tm.err_network") }; }
    if (!r.ok && d.ok === undefined) d.ok = false;
    return d;
  }

  function when(ts) {
    if (!ts) return "-";
    try { return new Date(ts * 1000).toLocaleString(); } catch (e) { return "-"; }
  }

  // ---------------------------------------------------------------- owner: Members tab

  async function renderOwnerPanel(host) {
    if (!host) return;
    host.innerHTML = `<div class="cview-section"><div class="gcard-meta pg-loading">${esc(tw("common.loading"))}</div></div>`;
    const d = await api("GET", "/auth/members");
    if (!d || !Array.isArray(d.members)) {
      host.innerHTML = `<div class="cview-section"><div class="gcard-meta">${esc((d && d.error) || tw("tm.err_load"))}</div></div>`;
      return;
    }
    const roleOpts = (cur) => ROLES.map((r) => `<option value="${r}"${r === cur ? " selected" : ""}>${esc(roleLabel(r))}</option>`).join("");
    const rows = d.members.map((m) => `
      <div class="tm-row tmm-row" data-id="${esc(m.id)}">
        <div class="tm-who">
          <b>${esc(m.name || m.username)}</b>
          <span class="tm-user">@${esc(m.username)}</span>
          ${m.disabled ? `<span class="tm-badge tm-locked">${esc(tw("tm.locked"))}</span>` : ""}
          ${m.signed_in ? `<span class="tm-badge tm-on">${esc(tw("tm.signed_in"))}</span>` : ""}
          <div class="gcard-meta">${esc(tw("tm.last_login"))}: ${esc(when(m.last_login))}</div>
          <div class="tmm-pages" title="${esc(tw("tm.pages_hint"))}"><span class="gcard-meta">${esc(tw("tm.pages_label"))}:</span> ${pageBoxes(m.pages, m.role)}
            <button type="button" class="gcard-btn tmm-save" data-act="pages" disabled>${esc(tw("tm.pages_save"))}</button></div>
        </div>
        <div class="tm-acts">
          <select class="js-input tm-role" aria-label="${esc(tw("tm.role_label"))}">${roleOpts(m.role)}</select>
          <button type="button" class="gcard-btn ghost" data-act="lock">${esc(tw(m.disabled ? "tm.unlock" : "tm.lock"))}</button>
          <button type="button" class="gcard-btn ghost" data-act="pw">${esc(tw("tm.reset_pw"))}</button>
          <button type="button" class="gcard-btn ghost" data-act="del">${esc(tw("tm.delete"))}</button>
        </div>
      </div>`).join("");
    const info = window.JavisInfo ? window.JavisInfo.pair(esc(tw("tm.roles_info")), tw("tm.roles_head")) : "";
    host.innerHTML = `
      <div class="cview-section">
        <h3>${esc(tw("tm.add_head"))} ${info}</h3>
        ${d.enabled ? "" : `<div class="gcard-meta">${esc(tw("tm.need_owner_pw"))}</div>`}
        <div class="gcard" style="max-width:720px">
          <label class="js-lbl" for="tmUser">${esc(tw("tm.username"))}</label>
          <input class="js-input" id="tmUser" autocomplete="off" placeholder="${esc(tw("tm.username_ph"))}">
          <label class="js-lbl" for="tmName">${esc(tw("tm.name"))}</label>
          <input class="js-input" id="tmName" autocomplete="off" placeholder="${esc(tw("tm.name_ph"))}">
          <label class="js-lbl" for="tmPass">${esc(tw("tm.password"))}</label>
          <input class="js-input" id="tmPass" type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${esc(tw("tm.password_ph"))}">
          <label class="js-lbl" for="tmRole">${esc(tw("tm.role_label"))}</label>
          <select class="js-input" id="tmRole">${roleOpts("staff")}</select>
          <div class="js-actions"><button type="button" class="gcard-btn" id="tmAdd"${d.enabled ? "" : " disabled"}>${esc(tw("tm.add"))}</button></div>
          <div class="gcard-meta" id="tmStatus" role="status"></div>
        </div>
      </div>
      <div class="cview-section">
        <h3>${esc(tw("tm.list_head", { n: d.members.length }))}</h3>
        <div class="gcard tmm-list">
          ${rows || `<div class="gcard-meta">${esc(tw("tm.empty"))}</div>`}
        </div>
      </div>`;
    const status = host.querySelector("#tmStatus");
    const say = (r, okKey) => {
      if (status) status.textContent = r.ok ? tw(okKey) : (r.error || tw("tm.err_save"));
    };
    const add = host.querySelector("#tmAdd");
    if (add) add.onclick = async () => {
      add.disabled = true;
      const r = await api("POST", "/auth/members", {
        username: host.querySelector("#tmUser").value.trim(),
        name: host.querySelector("#tmName").value.trim(),
        password: host.querySelector("#tmPass").value,
        role: host.querySelector("#tmRole").value,
      });
      add.disabled = false;
      say(r, "tm.added");
      if (r.ok) renderOwnerPanel(host);
    };
    host.querySelectorAll(".tm-row").forEach((row) => {
      const id = row.dataset.id;
      const m = d.members.find((x) => x.id === id) || {};
      const sel = row.querySelector(".tm-role");
      // Ticks are only a draft until "Cập nhật quyền".
      const saveBtn = row.querySelector(".tmm-save");
      const picked = () => [...row.querySelectorAll(".tmm-pages input:checked")].map((x) => x.value);
      const dirty = () => picked().join(",") !== (m.pages || []).filter((p) => PAGE_CHOICES.includes(p)).join(",");
      row.querySelectorAll(".tmm-pages input").forEach((box) => {
        box.onchange = () => {
          if (box.checked && RISKY_PAGES.includes(box.value) && !confirm(tw(box.value === "chat" ? "tm.chat_warn" : "tm.owner_page_warn", { name: m.username, page: pageLabel(box.value) }))) { box.checked = false; }
          if (saveBtn) saveBtn.disabled = !dirty();
        };
      });
      if (saveBtn) saveBtn.onclick = async () => {
        saveBtn.disabled = true;
        const r = await api("POST", "/auth/members/" + encodeURIComponent(id), { pages: picked() });
        say(r, "tm.pages_saved");
        if (r.ok) renderOwnerPanel(host); else saveBtn.disabled = false;
      };
      sel.onchange = async () => {
        if (sel.value === "admin" && !confirm(tw("tm.admin_warn", { name: m.username }))) { sel.value = m.role; return; }
        const r = await api("POST", "/auth/members/" + encodeURIComponent(id), { role: sel.value });
        say(r, "tm.saved");
        if (!r.ok) sel.value = m.role; else renderOwnerPanel(host);
      };
      row.querySelectorAll("[data-act]").forEach((b) => {
        b.onclick = async () => {
          const act = b.dataset.act;
          let r;
          if (act === "lock") {
            r = await api("POST", "/auth/members/" + encodeURIComponent(id), { disabled: !m.disabled });
          } else if (act === "pw") {
            const pw = prompt(tw("tm.reset_pw_q", { name: m.username }));
            if (!pw) return;
            r = await api("POST", "/auth/members/" + encodeURIComponent(id), { password: pw });
          } else if (act === "del") {
            if (!confirm(tw("tm.delete_q", { name: m.username }))) return;
            r = await api("DELETE", "/auth/members/" + encodeURIComponent(id));
          }
          say(r || {}, "tm.saved");
          if (r && r.ok) renderOwnerPanel(host);
        };
      });
    });
  }

  // ---------------------------------------------------------------- member: own Account page

  function renderMemberAccount(el) {
    const me = window.JavisMember || {};
    el.innerHTML = `
      <div class="ac-page">
        <div class="cview-section">
          <div class="gcard" style="max-width:560px">
            <div><b>${esc(me.name || me.username)}</b> <span class="tm-user">@${esc(me.username)}</span></div>
            <div class="gcard-meta">${esc(tw("tm.your_role"))}: <b>${esc(roleLabel(me.role))}</b></div>
            <div class="gcard-meta">${esc(roleDesc(me.role))}</div>
          </div>
        </div>
        <div class="cview-section">
          <h3>${esc(tw("tm.change_pw_head"))}</h3>
          <div class="gcard" style="max-width:560px">
            <label class="js-lbl" for="tmCur">${esc(tw("tm.current_pw"))}</label>
            <input class="js-input" id="tmCur" type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false">
            <label class="js-lbl" for="tmNew">${esc(tw("tm.new_pw"))}</label>
            <input class="js-input" id="tmNew" type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${esc(tw("tm.password_ph"))}">
            <label class="js-lbl" for="tmNew2">${esc(tw("tm.new_pw2"))}</label>
            <input class="js-input" id="tmNew2" type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false">
            <div class="js-actions">
              <button type="button" class="gcard-btn" id="tmPwSave">${esc(tw("tm.change_pw"))}</button>
              <button type="button" class="gcard-btn ghost" id="tmLogout">${esc(tw("tm.logout"))}</button>
            </div>
            <div class="gcard-meta" id="tmPwStatus" role="status"></div>
          </div>
        </div>
      </div>`;
    const st = el.querySelector("#tmPwStatus");
    el.querySelector("#tmPwSave").onclick = async () => {
      const a = el.querySelector("#tmNew").value, b = el.querySelector("#tmNew2").value;
      if (a !== b) { st.textContent = tw("tm.pw_mismatch"); return; }
      const r = await api("POST", "/auth/me/password", { current: el.querySelector("#tmCur").value, new: a });
      st.textContent = r.ok ? tw("tm.pw_changed") : (r.error || tw("tm.err_save"));
      if (r.ok) el.querySelectorAll("input").forEach((i) => { i.value = ""; });
    };
    el.querySelector("#tmLogout").onclick = async () => {
      try { await fetch("/auth/logout", { method: "POST" }); } catch (e) {}
      location.reload();
    };
  }

  const api_ = { renderOwnerPanel, renderMemberAccount };
  if (typeof module !== "undefined" && module.exports) module.exports = api_;
  if (typeof window !== "undefined") window.JavisTeamMembers = api_;
})();
