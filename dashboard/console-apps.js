// ============================================
// JAVIS OS - Apps page of the console (lazy group "apps")
// The Apps page: the connector catalogue, connecting a service (API key, QR, OAuth and its setup wizard), several
// accounts of one service, permissions, removing a connection, and the form for an MCP server added by hand.
// This code lived in console.js until 2026-12-14. It moved here so that opening the app no longer reads it: nap-cham.js
// loads this file when the Apps page is opened, or in the background once the app has started.
// What it shares with console.js comes through window.JavisConsoleKit, set at the end of console.js. The connection
// dialog itself (connModal, mHead, closeConnModal) stays in console.js because other pages open it too; the two values
// it watches are written through the kit (K.connPoll, K.qrCancel). The account rows of this page are drawn by
// connect-accounts.js (lazy group "packs").
// ============================================
(function () {
  "use strict";
  const K = window.JavisConsoleKit;
  const {
    esc, infoBtn, infoBody, WARN_ICON, CHECK_ICON, X_ICON, SECRET_ATTRS, VIEW_META, PERM_META, iconInner,
    freshSettings, safeHref, _shield, hangTabKho, placeholder, postJson, connModal, mHead, closeConnModal,
  } = K;

  // The answer of a sign-in start, refused when its address is not a plain web one. The address comes from the service
  // being connected, and anything else (`javascript:` above all) would run in this page as the owner. The server refuses
  // it first (oauth_mcp.usable_endpoint).
  function webSignIn(r) {
    return r && r.url && !/^https?:\/\//i.test(String(r.url)) ? { ok: false, error: window.t("cs.cn_error_low") } : r;
  }

  // ---- Trang MCP - quản lý server công cụ ngoài cho engine Claude Code ----
  // ==== Trang Ứng dụng: kho connector + đa tài khoản (qua MCP hub) ====
  // Nhãn cách đăng nhập bằng tiếng người - dân thường không cần biết OAuth là gì
  // "none" = connector KHÔNG cần thông tin đăng nhập nào (vd Shopify: endpoint công khai,
  // chỉ cần biết địa chỉ cửa hàng). Nhãn phải nói đúng chuyện đó, đừng để user đi tìm key.
  const AUTH_BADGE = { apikey: "cs.cn_auth_apikey", qr: "cs.cn_auth_qr", oauth: "cs.cn_auth_oauth", none: "cs.cn_auth_none" };

  // #2289: the provider returns to http://127.0.0.1 only (`r.paste`); the box for that page's address loads on demand.
  function openOauthPaste(el, r) {
    if (!r || !r.paste) return false;
    window.JavisNapCham.goi("oauthpaste", () => window.JavisOauthPaste.open(() => { if (el) renderConnect(el); }));
    return true;
  }
  function permChip(p) {
    const m = PERM_META[p] || PERM_META.full;
    return '<span class="perm-chip" style="color:' + m.color + ';border-color:' + m.color + '55">' + esc(window.t(m.key)) + '</span>';
  }
  // The view state of the account rows of the Apps page (connect-accounts.js draws them). It lives here
  // because the list is redrawn after each health check, each search keystroke and each tick.
  const _accView = { open: {}, picked: {}, health: {}, loaded: false, q: "" };

  // ── Connection health: /connect/health feeds the account rows (dots, Reconnect). ──
  let _healthTimer = null;
  // Fetches /connect/health into the row view, then lets the page redraw its account rows: dots, the accounts to fix
  // (sorted first, with Reconnect on the row) and each card's count line all come from the state reading in connect-accounts.js.
  async function refreshConnHealth(el, redraw) {
    if (!document.body.contains(el)) { clearInterval(_healthTimer); _healthTimer = null; return; }
    let h = {};
    try { h = (await (await fetch("/connect/health")).json()).health || {}; } catch (e) { return; }
    _accView.health = h;
    _accView.loaded = true;
    if (redraw) redraw();
  }

  // Sign in on a link connection the owner added (card button): browser sign-in when the server offers MCP OAuth, its
  // edit form (where an API key goes) when it does not. The tab opens inside the click, before any await.
  async function signInOwn(el, c) {
    const w = window.open("", "_blank");
    let r = null;
    try {
      if (c.auth !== "oauth") {
        const u = await postJson("/mcp/update", { id: c.id, auth: "oauth" });
        if (!u || u.ok === false) throw new Error((u && u.error) || window.t("cs.cn_error_low"));
      }
      r = await postJson("/connect/oauth/start", { id: c.id, enable: true }).then(webSignIn);
    } catch (e) { r = null; }
    if (r && r.ok && r.url) {
      if (w) w.location = r.url; else window.open(r.url, "_blank");
      if (!openOauthPaste(el, r)) window.addEventListener("focus", () => renderConnect(el), { once: true });
      return;
    }
    if (w) w.close();
    openMcpForm(el, Object.assign({}, c, { auth: (r && r.auth) || "header" }));
  }

  // Kết nối lại GIỮ NGUYÊN connection (id, label, quyền, deny) - không xoá tạo lại.
  // `ctx` comes only from the account menu ("sign in again / change key"): there an OAuth account whose form takes a
  // client ID and secret (every Google OAuth service) opens a form to change or borrow the key first. The red
  // "Reconnect" chip passes no ctx and keeps its one-tap sign-in.
  function reconnectAccount(el, c, con, ctx) {
    // Kết nối TỰ THÊM không có ô key khai trong catalog để "thay key", nên kết nối lại chính là
    // mở lại form của nó ở chế độ Sửa (đổi URL, header, lệnh, env).
    if ((c.connector_id || "custom") === "custom" && c.auth !== "oauth") { closeConnModal(); return openMcpForm(el, c); }
    // QR sign-in (Zalo, a Store pack): no key to change; a new scan renews this connection in place (zalo_login, qr_login).
    if (con && con.auth_type === "qr") { closeConnModal(); return openQrFlow(el, con, false, c); }
    if (ctx && con && con.auth_type === "oauth" && hasClientFields(con)) return openOauthReKey(el, c, con, ctx);
    if ((c.auth || "") === "oauth" || (con && con.auth_type === "oauth")) {
      postJson("/connect/oauth/start", { id: c.id }).then(webSignIn).then(r => {
        if (!r || r.ok === false) { alert(window.t("cs.cn_signin_fail") + " " + ((r && r.error) || window.t("cs.cn_error_low"))); return; }
        window.open(r.url, "_blank");
        if (openOauthPaste(el, r)) return;
        // Đăng nhập xong quay lại tab này: vẽ lại để đèn và nút "Kết nối lại" cập nhật ngay.
        window.addEventListener("focus", () => renderConnect(el), { once: true });
      });
      return;
    }
    openReKey(el, c, con, ctx);
  }
  // Donors for a form that changes THIS account's key: every other account of the family.
  function otherAccounts(ctx, c) {
    return ctx ? { conns: (ctx.conns || []).filter(x => x.id !== c.id), byId: ctx.byId } : null;
  }
  function openReKey(el, c, con, ctx) {
    const flds = (con && con.fields) || [];
    const rows = flds.map(f =>
      '<label class="mcp-lb">' + esc(f.label || f.key)
      + '<input class="js-input" data-rk="' + esc(f.key) + '" placeholder="' + esc(window.t("cs.cn_keep_old_ph")) + '"'
      + ((/secret|password|token|key/i.test(f.key)) ? " " + SECRET_ATTRS : "") + '></label>').join("");
    const m = connModal(mHead(esc(window.t("cs.cn_rekey_head")) + " " + esc(c.label || ""))
      + '<div class="conn-form">' + (con ? reuseHtml(reuseDonors(con, otherAccounts(ctx, c)), con) : "")
      + '<div class="mp-note">' + esc(window.t("cs.cn_rekey_note")) + '</div>'
      + (rows || '<div class="mp-note">' + esc(window.t("cs.cn_rekey_nofield")) + '</div>')
      + '<div class="mp-note" id="rkErr" style="color:var(--red)"></div></div>'
      + '<div class="mp-foot"><button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button>'
      + (rows ? '<button class="mp-btn primary" id="rkGo">' + esc(window.t("cs.cn_save_check")) + '</button>' : "") + '</div>');
    wireReuse(m, con, otherAccounts(ctx, c));
    const go = m.querySelector("#rkGo");
    if (go) go.onclick = async () => {
      const fields = {};
      m.querySelectorAll("[data-rk]").forEach(i => { if (i.value.trim()) fields[i.dataset.rk] = i.value.trim(); });
      if (!Object.keys(fields).length && !m._reuseFrom) { m.querySelector("#rkErr").textContent = window.t("cs.cn_no_new_value"); return; }
      go.disabled = true; go.textContent = window.t("settings.checking");
      await postJson("/connect/update", { id: c.id, fields: fields, reuse_from: m._reuseFrom || "" });
      const r = await postJson("/connect/health/check", { id: c.id });
      if (r && r.ok) { closeConnModal(); renderConnect(el); return; }
      go.disabled = false; go.textContent = window.t("cs.cn_save_check");
      m.querySelector("#rkErr").innerHTML = Icons.warn((r && r.message) || window.t("cs.cn_still_fail"));
    };
  }
  // Change the key of a Google OAuth account (Gmail, Calendar, Analytics, Ads, Tag Manager...), or borrow one saved
  // for another Google service, then sign in again. Before this the menu could only sign in again with the key it had,
  // so a client whose secret was replaced in Google Cloud could only be fixed by deleting the account.
  function openOauthReKey(el, c, con, ctx) {
    const flds = (con.fields || []).filter(f => f.key === "client_id" || f.key === "client_secret");
    const rows = flds.map(f =>
      '<label class="mcp-lb">' + esc(f.label || f.key)
      + '<input class="js-input" data-f="' + esc(f.key) + '" placeholder="' + esc(window.t("cs.cn_keep_old_ph")) + '"'
      + (f.key === "client_secret" ? " " + SECRET_ATTRS : "") + '></label>').join("");
    const m = connModal(mHead(esc(window.t("cs.cn_rekey_head")) + " " + esc(c.label || ""))
      + '<div class="conn-form">' + reuseHtml(reuseDonors(con, otherAccounts(ctx, c)), con)
      + '<div class="mp-note">' + esc(window.t("cs.cn_rekey_note")) + '</div>'
      + jsonDropHtml(con) + rows
      + '<button class="mp-btn primary" id="orkGo">' + esc(window.t("cs.cn_oauth_save_open")) + '</button></div>'
      + '<div class="mp-foot"><span class="mp-note" id="orkErr"></span><button class="mp-btn" data-act="close">'
      + esc(window.t("common.close")) + '</button></div>');
    wireWizCommon(m); wireJsonDrop(m); wireReuse(m, con, otherAccounts(ctx, c));
    m.querySelector("#orkGo").onclick = async () => {
      const err = m.querySelector("#orkErr"), go = m.querySelector("#orkGo");
      const fields = {};
      m.querySelectorAll("[data-f]").forEach(i => { if (i.value.trim()) fields[i.dataset.f] = i.value.trim(); });
      go.disabled = true; err.textContent = "";
      const r = await postJson("/connect/oauth/start", { id: c.id, connector_id: c.connector_id, fields: fields,
        reuse_from: m._reuseFrom || "" }).then(webSignIn);
      go.disabled = false;
      if (!r || r.ok === false) { err.textContent = (r && r.error) || window.t("app.err_cap"); return; }
      window.open(r.url, "_blank");
      if (openOauthPaste(el, r)) return;
      err.textContent = window.t("cs.cn_oauth_after");
      window.addEventListener("focus", () => renderConnect(el), { once: true });
    };
  }
  // Tên danh mục trong catalog là tiếng Việt và là KHOÁ lọc (`data-cat`), nên chỉ dịch lúc vẽ
  // chip/nhãn; xem `JavisI18n.catLabel`. Không có bộ dịch (test chạy tách file) thì giữ nguyên.
  function categoryLabel(x) {
    const i = window.JavisI18n;
    return i && typeof i.catLabel === "function" ? i.catLabel(x) : (x || "");
  }

  // ── Nhóm connector (khối B): một card mở bảng chọn dịch vụ. Google không còn gom ở đây (chủ, 27/11/2026): một
  //    thẻ Google Workspace chính chủ bấm là nối, các dịch vụ Google khác đứng riêng như mọi thẻ khác. ──
  const GROUP_META = {
    // Built in since 2026-11-05 (owner: a default connection next to GitHub): two ways in, token or web sign-in.
    // No category here: the card takes its members' category from the catalog, so the filter chip matches it.
    // `primary` (2026-12-14): the group is ONE service with a main way in. Its popup is one block with one main
    // button; every other member is a short secondary line under it. Two equal rows read as two services.
    cloudflare: { name: "Cloudflare", icon: iconInner({ icon: "/static/logos/cloudflare.jpg" }), desc_key: "cs.cn_g_cloudflare",
                  primary: "cloudflare-oauth" },
  };
  // The main way in of a group, when it has one and that member is on this machine's catalog.
  function groupPrimary(g, items) {
    const id = (GROUP_META[g] || {}).primary;
    return id ? (items.find(c => c.id === id) || null) : null;
  }
  // Button text of one way in: "Sign in with X" for a web sign-in, else the way itself (paste a key, scan a QR).
  function wayLabel(c, name) {
    return c.auth_type === "oauth" ? window.t("cs.cn_signin_with", { ten: name })
      : window.t(c.auth_type === "qr" ? "cs.cn_auth_qr" : "cs.cn_auth_apikey");
  }
  function linkedBadge(n) {
    return n ? ' <span class="prov-kind" style="color:var(--green)">' + esc(window.t("cs.cn_linked_n", { so: n })) + '</span>' : "";
  }
  function catSolo(cat) { return cat.filter(c => !c.group); }
  function groupCards(cat, conns) {
    const byGroup = {};
    cat.forEach(c => { if (c.group) (byGroup[c.group] = byGroup[c.group] || []).push(c); });
    return Object.keys(byGroup).map(g => {
      const meta = Object.assign({ name: g, icon: ic("plug"), category: byGroup[g][0].category || "Khác", desc: "" },
                                 GROUP_META[g] || {});
      const ids = byGroup[g].map(c => c.id);
      const nConn = (conns || []).filter(x => ids.includes(x.connector_id)).length;
      const gDesc = meta.desc_key ? window.t(meta.desc_key) : (meta.desc || "");
      const dai = gDesc.length > 100;
      const one = !!groupPrimary(g, byGroup[g]);
      return '<div class="cat-card" data-cat="' + esc(meta.category) + '">'
        + '<div class="cat-ico">' + meta.icon + '</div>'
        // One service with a main way in: no "2 services" count, and the button says Connect like any other card.
        + '<div class="cat-name">' + esc(meta.name)
        + (one ? "" : ' <span class="prov-kind">' + esc(window.t("cs.cn_services", { so: byGroup[g].length })) + '</span>')
        + linkedBadge(nConn) + (dai ? infoBtn() : "") + '</div>'
        + '<div class="cat-desc j-clamp2">' + esc(gDesc) + '</div>'
        + (dai ? infoBody(esc(gDesc)) : "")
        + '<button class="gcard-btn" data-groupopen="' + esc(g) + '">' + esc(window.t(one ? "models.connect" : "cs.cn_pick_service")) + '</button>'
        + '</div>';
    }).join("");
  }
  function openGroupPicker(el, g, items, ctx, isFirst) {
    const meta = GROUP_META[g] || { name: g };
    const linked = c => (ctx.conns || []).filter(x => x.connector_id === c.id).length;
    const beta = c => c.status === "beta" ? ' <span class="prov-kind" style="color:var(--warn-ink)">beta</span>' : "";
    const main = groupPrimary(g, items);
    let m;
    if (main) {
      // One block: the main way in on top with the one main button, the other ways as short lines below it.
      const alts = items.filter(c => c !== main).map(c =>
        '<div class="gp-alt"><span class="gp-alt-line">' + esc(c.group_line || c.description || "") + linkedBadge(linked(c)) + '</span>'
        + '<button class="mp-btn" data-gp="' + esc(c.id) + '">' + esc(wayLabel(c, meta.name)) + '</button></div>').join("");
      m = connModal(mHead(esc(window.t("cs.cn_connect_head")) + " " + esc(meta.name.toUpperCase()))
        + '<div class="gp-one">'
        + '<div class="gp-one-head"><span class="gp-ico">' + iconInner(main) + '</span>'
        + '<span class="gp-name">' + esc(meta.name) + beta(main) + linkedBadge(linked(main)) + '</span></div>'
        + '<div class="gp-one-line">' + esc(main.group_line || main.description || "") + '</div>'
        + '<button class="mp-btn primary gp-one-go" data-gp="' + esc(main.id) + '">' + esc(wayLabel(main, meta.name)) + '</button>'
        + alts + '</div>'
        + '<div class="mp-foot"><button class="mp-btn" data-act="close">' + esc(window.t("common.close")) + '</button></div>', 520);
    } else {
      const rows = items.map(c => {
        const short = (c.name || c.id).replace(/^Google\s+/, "");
        return '<button class="conn-menu-btn gp-row" data-gp="' + esc(c.id) + '">'
          + '<span class="gp-ico">' + iconInner(c) + '</span>'
          + '<span class="gp-main"><span class="gp-name">' + esc(short) + beta(c) + linkedBadge(linked(c))
          + '</span><span class="mp-note">' + esc(c.group_line || c.description || "") + '</span></span>'
          + '<span class="prov-kind">' + esc(wayLabel(c, meta.name)) + '</span></button>';
      }).join("");
      m = connModal(mHead(esc(meta.name.toUpperCase()) + " - " + esc(window.t("cs.cn_pick_service_head")))
        + '<div class="conn-menu">' + rows + '</div>'
        + '<div class="mp-foot"><span class="mp-note">' + esc(window.t("cs.cn_reuse_note")) + '</span>'
        + '<button class="mp-btn" data-act="close">' + esc(window.t("common.close")) + '</button></div>', 560);
    }
    m.querySelectorAll("[data-gp]").forEach(b => b.onclick = () => {
      const con = items.find(x => x.id === b.dataset.gp);
      closeConnModal();
      openAddFlow(el, con, isFirst, ctx);
    });
  }

  function catalogCard(con) {
    const soon = con.status === "soon";
    const dai = (con.description || "").length > 100;   // long: clamp + full text in (i)
    const badge = '<span class="prov-kind">' + esc(AUTH_BADGE[con.auth_type] ? window.t(AUTH_BADGE[con.auth_type]) : (con.auth_type || "")) + '</span>'
      + (con.status === "beta" ? ' <span class="prov-kind" style="color:var(--warn-ink)">beta</span>' : "")
      + (soon ? ' <span class="prov-kind">' + esc(window.t("cs.cn_soon_badge")) + '</span>' : "");
    // Nút gỡ: dọn kho cho gọn. KHÔNG xoá file trong system/ (cây code read-only trên Docker,
    // và git pull sẽ mọc lại) - chỉ ghi vào STATE_DIR/core-off.json, nên cài lại được.
    // Thẻ "Tự thêm (nâng cao)" không có nút này: nó là lối vào, không phải một dịch vụ.
    const removeBtnHtml = con.id === "custom" ? ""
      : '<button class="cat-x" data-coreoff="' + esc(con.id) + '" title="' + esc(window.t("cs.cn_core_off_title")) + '">'
        + ic("x") + '</button>';
    return '<div class="cat-card' + (soon ? " soon" : "") + '" data-cat="' + esc(con.category || "Khác") + '">'
      + removeBtnHtml
      + '<div class="cat-ico">' + iconInner(con) + '</div>'
      + '<div class="cat-name">' + esc(con.name) + ' ' + badge + (dai ? infoBtn() : "") + '</div>'
      + '<div class="cat-desc j-clamp2">' + esc(con.description || "") + '</div>'
      + (dai ? infoBody(esc(con.description)) : "")
      + (soon
        ? '<button class="gcard-btn" disabled style="opacity:.5">' + esc(window.t("cs.cn_soon_btn")) + '</button>'
          + (con.guide_url ? ' <a class="cat-doc" href="' + esc(safeHref(con.guide_url)) + '" target="_blank" rel="noopener">docs ↗</a>' : "")
        : '<button class="gcard-btn" data-connect="' + esc(con.id) + '">' + esc(window.t("models.connect")) + '</button>'
          + (con.guide_url ? ' <a class="cat-doc" href="' + esc(safeHref(con.guide_url))
              + '" target="_blank" rel="noopener">' + esc(window.t("cs.cn_guide")) + ' ↗</a>' : ""))
      + '</div>';
  }

  // Connector này cần một công cụ tuỳ chọn mà máy chưa có? Nói ngay trong form đấu nối.
  // Nhận biết theo LỆNH chứ không theo id, để connector đến từ gói hay tự thêm tay đều được
  // nhắc như nhau (đúng cách mcp_store nhận biết ở phía server).
  async function warnMissingTool(m, con) {
    const o = m && m.querySelector("#ctNhac");
    if (!o) return;
    const cmdText = ((con.command || "") + " " + (con.args || []).join(" ")).toLowerCase();
    if (cmdText.indexOf("playwright") < 0) return;
    let d = null;
    try { d = await (await fetch("/tools/optional")).json(); } catch (e) { return; }
    const ct = ((d && d.tools) || []).find(x => x.id === "browser");
    if (!ct || ct.trang_thai === "san_sang") return;
    o.innerHTML = '<div class="conn-risk">' + WARN_ICON + ' ' + esc(window.t("cs.ct_nhac_browser"))
      + ' <a href="#" id="ctDiToi">' + esc(window.t("cs.ct_toi_trang")) + ' ↗</a></div>';
    const a = o.querySelector("#ctDiToi");
    if (a) a.onclick = (e) => {
      e.preventDefault();
      try { m.remove(); } catch (err) {}
      K.plView = "machine";   // land on "Software on this machine", where the browser is installed
      try { Alpine.store("nav").go("plugins"); } catch (err) {}
    };
  }

  function openAddFlow(el, con, isFirst, ctx) {
    if (!con) return;
    if (con.id === "custom") return openMcpForm(el);
    if (con.auth_type === "qr") return openQrFlow(el, con, isFirst);
    if (con.auth_type === "oauth") return openOauthFlow(el, con, ctx);
    openApikeyFlow(el, con, isFirst, ctx);
  }

  // Ô đăng nhập của connector. `default` điền SẴN vào ô: có connector đòi một giá trị kỹ
  // thuật mà người thường không thể tự biết (vd URL hồ sơ agent UCP của Shopify) - để trống
  // thì họ đứng hình, mà ghi cứng trong code thì hết đổi được. Điền sẵn + cho sửa là vừa.
  function fieldsHtml(con, rows) {
    return (con.fields || []).map(f =>
      '<label class="mcp-lb">' + esc(f.label || f.key)
      + (f.multiline
        ? '<textarea class="js-input" data-f="' + esc(f.key) + '" rows="' + rows + '" placeholder="' + esc(f.placeholder || "") + '">' + esc(f.default || "") + '</textarea>'
        : '<input class="js-input" data-f="' + esc(f.key) + '" placeholder="' + esc(f.placeholder || "") + '" value="' + esc(f.default || "") + '">')
      + '</label>').join("");
  }

  function openApikeyFlow(el, con, isFirst, ctx) {
    const hasSteps = con.steps && con.steps.length;
    const fields = fieldsHtml(con, 5);
    const m = connModal(mHead(esc(window.t("cs.cn_connect_head")) + " " + esc((con.name || "").toUpperCase()))
      + '<div class="conn-form">'
      // Cảnh báo rủi ro phải hiện NGAY LÚC QUYẾT ĐỊNH, không đợi tới hộp thoại đổi quyền.
      + (con.risk ? '<div class="conn-risk">' + WARN_ICON + ' ' + esc(con.risk) + '</div>' : "")
      // Chỗ NHẮC công cụ tuỳ chọn còn thiếu. Đặt ngay đây vì lúc người ta đấu Playwright mới
      // là lúc phát hiện ra máy chưa có trình duyệt - bắt họ tự mò sang trang khác thì kết
      // nối đấu xong vẫn không chạy và không ai hiểu vì sao.
      + '<div id="ctNhac"></div>'
      // A key saved for another Google service comes FIRST: with it, most of the setup steps below are already done.
      + reuseHtml(reuseDonors(con, ctx), con)
      // Có steps thì wizard từng bước THAY guide tường chữ (guide giữ làm fallback catalog cũ)
      + (hasSteps ? stepsHtml(con)
        : (con.guide ? '<div class="conn-guide">' + esc(con.guide) + (con.guide_url ? ' <a href="' + esc(safeHref(con.guide_url)) + '" target="_blank" rel="noopener">' + esc(window.t("cs.cn_guide")) + ' ↗</a>' : "") + '</div>' : ""))
      + oauthWizard(con)   // nút mở trang ngoài (vd "Tạo App Password") khi catalog khai auth.setup.links
      + jsonDropHtml(con)
      + fields
      + '<label class="mcp-lb">' + esc(window.t("cs.cn_label_long")) + '<input class="js-input" id="cLabel"></label>'
      + '</div>'
      + '<div class="mp-foot"><span class="mp-note" id="cErr"></span><div><button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button><button class="mp-btn primary" id="cGo">' + esc(window.t("models.connect")) + '</button></div></div>');
    wireWizCommon(m); wireJsonDrop(m); wireReuse(m, con, ctx);
    warnMissingTool(m, con);
    m.querySelector("#cGo").onclick = async () => {
      const fieldsVal = {};
      m.querySelectorAll("[data-f]").forEach(inp => { fieldsVal[inp.dataset.f] = inp.value.trim(); });
      const missing = missingField(m, con);
      const err = m.querySelector("#cErr"), go = m.querySelector("#cGo");
      if (missing) { err.textContent = window.t("cs.cn_missing") + " " + missing; return; }
      go.disabled = true; go.textContent = window.t("cs.cn_checking_key"); err.textContent = "";
      const r = await postJson("/connect/add", { connector_id: con.id, fields: fieldsVal,
        label: m.querySelector("#cLabel").value.trim(), reuse_from: m._reuseFrom || "",
        force: !!m._forceAdd });
      if (!r.ok) {
        err.textContent = r.error || window.t("app.err_cap");
        // can_force = server chặn có lý do (vd connector cần trình duyệt trên máy chạy Javis
        // mà đang mở qua domain public - issue #112). Bấm lần nữa là xác nhận vẫn muốn đấu.
        if (r.can_force) { m._forceAdd = true; go.textContent = window.t("cs.cn_force_add"); }
        else { go.textContent = window.t("models.connect"); }
        go.disabled = false; return;
      }
      m.querySelector(".conn-form").innerHTML = '<div class="conn-ok">' + CHECK_ICON + ' ' + esc(window.t("cs.cn_added")) + ' <b>' + esc(r.label || con.name) + '</b> (' + esc(window.t("cs.cn_tools_n", { so: r.tools || 0 })) + ')'
        + (isFirst ? '<div class="conn-hint">' + esc(window.t("cs.cn_hint_pos")) + '</div>' : "") + '</div>';
      go.style.display = "none";
      setTimeout(() => { closeConnModal(); renderConnect(el); }, 1600);
    };
  }

  // Open the consent screen of a connector's companion store pack. Returns what `caiGoiKho` returned,
  // or "" when there is nothing to offer. Never installs anything by itself.
  async function offerCompanionPack(el, pack) {
    if (pack && !window.JavisPacks && window.JavisNapCham) await window.JavisNapCham.cho("packs");   // nạp chậm, 0.417.0
    if (!pack || !window.JavisPacks || typeof window.JavisPacks.caiGoiKho !== "function") return "";
    return window.JavisPacks.caiGoiKho(pack, { sauKhiCai: () => renderConnect(el) });
  }

  // QR sign-in. Zalo keeps its own endpoints. A connector that declares its own sign-in command (`qr_login`, 0.680.0,
  // e.g. the WhatsApp Store pack) goes through /connect/qr/*: its `warnings` sit behind (i) next to the short risk
  // line, and the QR button stays off until the owner ticks that they read them.
  // `again`: a saved connection whose session the scan renews (Reconnect).
  function openQrFlow(el, con, isFirst, again) {
    const generic = !!con.qr_login;
    const base = generic ? "/connect/qr" : "/connect/zalo";
    const warns = generic && Array.isArray(con.warnings) ? con.warnings.filter(Boolean) : [];
    const warnList = warns.length ? '<ol class="conn-warn-list">' + warns.map(w => "<li>" + esc(w) + "</li>").join("") + "</ol>" : "";
    const warnInfo = warnList && window.JavisInfo ? window.JavisInfo.pair(warnList, window.t("cs.cn_qr_warnings")) : warnList;
    const risk = (con.risk || warnInfo)
      ? '<div class="conn-risk">' + WARN_ICON + " " + esc(con.risk || "") + (warnInfo ? " " + warnInfo : "") + "</div>" : "";
    const guide = con.guide
      ? '<div class="conn-guide">' + esc(con.guide)
        + (con.guide_url ? ' <a href="' + esc(safeHref(con.guide_url))
          + '" target="_blank" rel="noopener">' + esc(window.t("cs.cn_guide_full")) + ' ↗</a>' : "")
        + '</div>'
      : "";
    const ack = warns.length
      ? '<label class="conn-ack"><input type="checkbox" id="qAck"> ' + esc(window.t("cs.cn_qr_ack")) + "</label>" : "";
    const m = connModal(mHead(again ? esc(window.t("cs.cn_qr_relogin_head")) + " " + esc(again.label || con.name || "")
        : esc(window.t("cs.cn_connect_head")) + " " + esc((con.name || "").toUpperCase()))
      + '<div class="conn-form">' + risk + guide
      + (again ? '<div class="mp-note">' + esc(window.t("cs.cn_qr_relogin_note")) + '</div>'
        : '<label class="mcp-lb">' + esc(window.t("cs.cn_label_short")) + '<input class="js-input" id="qLabel"></label>')
      + ack
      + '<button class="mp-btn primary" id="qGo"' + (warns.length ? " disabled" : "") + '>' + esc(window.t(con.risk ? "cs.cn_qr_risk" : "cs.cn_qr_show")) + '</button>'
      + '<div id="qrZone"></div></div>'
      + '<div class="mp-foot"><span class="mp-note" id="qErr"></span><button class="mp-btn" data-act="close">' + esc(window.t("common.close")) + '</button></div>');
    const ackBox = m.querySelector("#qAck");
    if (ackBox) ackBox.onchange = () => { m.querySelector("#qGo").disabled = !ackBox.checked; };
    m.querySelector("#qGo").onclick = async () => {
      const err = m.querySelector("#qErr");
      err.textContent = "";
      const label = again ? "" : m.querySelector("#qLabel").value.trim();
      const r = await postJson(base + "/start", Object.assign(generic ? { connector_id: con.id } : {},
        again ? { conn_id: again.id } : { label }));
      if (!r.ok) { err.textContent = r.error || window.t("app.err_cap"); return; }
      K.qrCancel = () => postJson(base + "/cancel", { sid: r.sid });
      m.querySelector("#qGo").style.display = "none";
      const zone = m.querySelector("#qrZone");
      zone.innerHTML = '<div class="mp-note" style="margin-top:8px">' + esc(window.t("cs.cn_qr_booting")) + '</div>';
      K.connPoll = setInterval(async () => {
        let st;
        try { st = await (await fetch(base + "/status?sid=" + encodeURIComponent(r.sid))).json(); } catch (e) { return; }
        if (st.state === "qr" && st.qr) {
          zone.innerHTML = '<img class="qr-img" src="' + esc(st.qr) + '"><div class="mp-note">'
            + esc(window.t(generic ? "cs.cn_qr_howto_app" : "cs.cn_qr_howto")) + '</div>';
        } else if (st.state === "scanned") {
          zone.innerHTML = '<div class="mp-note" style="margin-top:8px">' + esc(window.t("cs.cn_qr_scanned")) + '</div>';
        } else if (st.state === "done") {
          clearInterval(K.connPoll); K.connPoll = null; K.qrCancel = null;
          zone.innerHTML = '<div class="conn-ok">' + CHECK_ICON + ' ' + esc(window.t(st.renewed ? "cs.cn_renewed" : "cs.cn_signed_in")) + ' <b>' + esc(st.label || con.name || "") + '</b>'
            + (isFirst && !st.renewed ? '<div class="conn-hint">' + esc(generic ? window.t("cs.cn_hint_qr", { name: con.name || "" }) : window.t("cs.cn_hint_zalo")) + '</div>' : "") + '</div>';
          // The old "signed out" state is gone with the old session: check the renewed connection now, not in 10 minutes.
          if (st.renewed) postJson("/connect/health/check", { id: st.conn_id }).catch(() => {});
          setTimeout(() => {
            closeConnModal(); renderConnect(el);
            // 0.73.0: the extra tools of this service (Zalo: send images, tag people, read group images)
            // live in a store pack. Offer it right away, through the pack's own consent screen, with
            // "run now" pre-set: the user just connected this very service on purpose.
            if (!st.renewed) offerCompanionPack(el, con.companion_pack);
          }, 1800);
        } else if (st.state === "error") {
          clearInterval(K.connPoll); K.connPoll = null; K.qrCancel = null;
          zone.innerHTML = "";
          err.textContent = st.error || window.t("cs.cn_signin_err");
          m.querySelector("#qGo").style.display = "";
        }
      }, 1500);
    };
  }

  // Wizard cài đặt cho connector tự-tạo-app (Facebook/Meta): nút mở thẳng trang Developer
  // + ô Redirect URI kèm nút sao chép. Chỉ hiện khi connector khai auth.setup trong catalog.
  function oauthWizard(con) {
    // Có steps (wizard từng bước) thì steps thay hẳn khối setup links cũ
    if (con.steps && con.steps.length) return "";
    const s = con.setup || {};
    const hasLinks = Array.isArray(s.links) && s.links.length;
    if (!hasLinks && !s.redirect) return "";
    let h = '<div class="conn-wizard">';
    if (hasLinks) {
      h += '<div class="wiz-links">' + s.links.map(l =>
        '<button type="button" class="mp-btn wiz-open" data-url="' + esc(l.url) + '">' + esc(l.label) + ' ↗</button>'
      ).join("") + '</div>';
    }
    if (s.redirect) {
      h += '<label class="mcp-lb">' + esc(window.t("cs.cn_redirect_lbl")) + '<div class="wiz-copy"><input class="js-input" id="wizRedirect" readonly value="' + esc(_redirectUri()) + '">'
        + '<button type="button" class="mp-btn wiz-copy-btn" id="wizCopy">' + esc(window.t("cs.cn_copy")) + '</button></div></label>';
    }
    return h + '</div>';
  }

  // ── Khối B: wizard từng bước + kéo thả JSON + dùng lại key (nhóm Google) ──
  function _redirectUri() {
    // Theo ĐÚNG địa chỉ đang mở: VPS có tên miền thì ra https://<tên-miền>/... (trước đây
    // ghi cứng localhost nên người chạy Hostinger dán vào là hỏng). Riêng 127.0.0.1 ép về
    // localhost vì Meta chỉ miễn HTTP cho host 'localhost'.
    return location.origin.replace("://127.0.0.1", "://localhost") + "/connect/oauth/callback";
  }
  function redirectCopyBox() {
    const uri = _redirectUri();
    return '<div class="wiz-copy"><input class="js-input" readonly value="' + esc(uri) + '">'
      + '<button type="button" class="mp-btn wiz-copy-btn">' + esc(window.t("cs.cn_copy")) + '</button></div>';
  }
  // Ô sao chép TÊN MIỀN trần (không https, không /) - cho ô "Miền ứng dụng"
  // (App Domains) của Facebook. Cũng động theo địa chỉ đang mở như redirect.
  function domainCopyBox() {
    const host = location.hostname === "127.0.0.1" ? "localhost" : location.hostname;
    return '<div class="wiz-copy"><input class="js-input" readonly value="' + esc(host) + '">'
      + '<button type="button" class="mp-btn wiz-copy-btn">' + esc(window.t("cs.cn_copy")) + '</button></div>';
  }
  function stepsHtml(con) {
    const st = con.steps || [];
    if (!st.length) return "";
    return '<ol class="conn-steps">' + st.map(s =>
      '<li>' + esc(s.text)
      + (s.link ? ' <button type="button" class="mp-btn wiz-open step-link" data-url="' + esc(s.link) + '">' + esc(s.link_label || window.t("cs.cn_open_page")) + ' ↗</button>' : "")
      + (s.copy === "redirect" ? redirectCopyBox() : s.copy === "domain" ? domainCopyBox() : "")
      + '</li>').join("") + '</ol>';
  }
  function wireWizCommon(m) {
    m.querySelectorAll(".wiz-open").forEach(b => { b.onclick = () => window.open(b.dataset.url, "_blank", "noopener"); });
    m.querySelectorAll(".wiz-copy-btn").forEach(btn => btn.onclick = async () => {
      const inp = btn.parentElement.querySelector("input");
      if (!inp) return;
      try { await navigator.clipboard.writeText(inp.value); }
      catch (e) { inp.select(); try { document.execCommand("copy"); } catch (_) {} }
      btn.innerHTML = esc(window.t("cs.ac_copied")) + " " + CHECK_ICON;
      setTimeout(() => { btn.textContent = window.t("cs.cn_copy"); }, 1400);
    });
  }
  function hasClientFields(con) {
    const ks = (con.fields || []).map(f => f.key);
    return ks.includes("client_id") && ks.includes("client_secret");
  }
  function jsonDropHtml(con) {
    // CHỈ nhóm Google: Facebook/Meta cũng đặt tên field client_id/client_secret (nhãn App ID)
    // nhưng không hề có file JSON để tải - từng mọc nhầm ô "tải từ Google" sang form Facebook.
    // The Google key family, not the display group: Ads, Analytics and Tag Manager download the same JSON.
    if (!hasClientFields(con) || con.key_family !== "google") return "";
    return '<div class="json-drop" id="jsonDrop"><span id="jdMsg">' + ic("file-code") + ' ' + esc(window.t("cs.cn_jsondrop")) + '</span>'
      + '<input type="file" accept=".json,application/json" style="display:none"></div>';
  }
  function wireJsonDrop(m) {
    const z = m.querySelector("#jsonDrop");
    if (!z) return;
    const file = z.querySelector('input[type="file"]');
    const msg = z.querySelector("#jdMsg");
    const fill = (txt) => {
      let c = null;
      try { const d = JSON.parse(txt); c = d.web || d.installed || d; } catch (e) {}
      if (!c || !c.client_id) {
        z.classList.remove("ok"); z.classList.add("bad");
        msg.innerHTML = WARN_ICON + " " + esc(window.t("cs.cn_json_bad"));
        return;
      }
      const idI = m.querySelector('[data-f="client_id"]'), scI = m.querySelector('[data-f="client_secret"]');
      if (idI) idI.value = c.client_id || "";
      if (scI) scI.value = c.client_secret || "";
      z.classList.remove("bad"); z.classList.add("ok");
      msg.innerHTML = CHECK_ICON + " " + esc(window.t("cs.cn_json_ok")) + " (" + esc((c.client_id || "").slice(0, 28)) + "…)"
        + (c.client_secret ? "" : " " + esc(window.t("cs.cn_json_nosecret")));
    };
    z.onclick = () => file.click();
    file.onchange = () => { if (file.files[0]) file.files[0].text().then(fill); };
    z.ondragover = (e) => { e.preventDefault(); z.classList.add("over"); };
    z.ondragleave = () => z.classList.remove("over");
    z.ondrop = (e) => {
      e.preventDefault(); z.classList.remove("over");
      const f = e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) f.text().then(fill);
    };
  }
  // Sign-in keys one service of a key family can lend another, each lent as a whole set. Same list as
  // REUSABLE_KEY_SETS in server/mcp_store.py, which does the copying: the browser never sees a key.
  const REUSE_SETS = [["client_id", "client_secret"], ["service_account"]];
  function reuseSets(con) {
    const ks = ((con && con.fields) || []).map(f => f.key);
    return REUSE_SETS.filter(s => s.every(k => ks.includes(k)));
  }
  // The keys both forms carry, so the right inputs grey out and count as given.
  function sharedReuseKeys(con, donorCon) {
    const theirs = reuseSets(donorCon).map(s => s.join(","));
    return reuseSets(con).filter(s => theirs.includes(s.join(","))).reduce((a, s) => a.concat(s), []);
  }
  // Donors: accounts of any service of the same key family (key_family, from the server) that hold a key this form
  // takes. Google Ads, Analytics and Search Console sit outside the Google card yet share its keys, so the display
  // group is not enough. Google shows a client secret only once; a key kept here is the only copy many owners have.
  function reuseDonors(con, ctx) {
    if (!ctx || !con.key_family || !reuseSets(con).length) return [];
    return (ctx.conns || []).filter(x => {
      const cc = (ctx.byId || {})[x.connector_id] || {};
      return cc.key_family === con.key_family && sharedReuseKeys(con, cc).length > 0;
    });
  }
  // What to check when a borrowed key fails, by how this form signs in. Behind (i): it is only needed when it fails.
  function reuseInfoKey(con) {
    if (!hasClientFields(con)) return "cs.cn_reuse_info_sa";
    return con.auth_type === "oauth" ? "cs.cn_reuse_info_oauth" : "cs.cn_reuse_info_local";
  }
  function reuseHtml(donors, con) {
    if (!donors.length) return "";
    return '<div class="reuse-row"><span class="mp-note">' + esc(window.t("cs.cn_reuse_row")) + infoBtn() + '</span>'
      + infoBody(esc(window.t(reuseInfoKey(con || {}))))
      + '<select class="js-input" id="reuseSel">' + donors.map(d =>
        '<option value="' + esc(d.id) + '">' + esc(d.label || d.id) + '</option>').join("") + '</select>'
      + '<button type="button" class="mp-btn" id="reuseBtn">' + esc(window.t("cs.cn_reuse_btn")) + '</button></div>';
  }
  function wireReuse(m, con, ctx) {
    const btn = m.querySelector("#reuseBtn");
    if (!btn) return;
    btn.onclick = () => {
      m._reuseFrom = m.querySelector("#reuseSel").value;
      const donor = ((ctx && ctx.conns) || []).find(x => x.id === m._reuseFrom) || {};
      m._reuseKeys = sharedReuseKeys(con || {}, ((ctx && ctx.byId) || {})[donor.connector_id] || {});
      m._reuseKeys.forEach(k => {
        m.querySelectorAll('[data-f="' + k + '"], [data-rk="' + k + '"]').forEach(i => {
          i.value = ""; i.placeholder = window.t("cs.cn_reuse_ph"); i.disabled = true;
        });
      });
      btn.innerHTML = CHECK_ICON + " " + esc(window.t("cs.cn_reuse_ok")); btn.disabled = true;
    };
  }
  // Field client_id/secret coi như ĐÃ CÓ khi user chọn dùng lại key
  function missingField(m, con) {
    let missing = "";
    m.querySelectorAll("[data-f]").forEach(inp => {
      const k = inp.dataset.f, v = inp.value.trim();
      const fd = (con.fields || []).find(x => x.key === k) || {};
      const reused = m._reuseFrom && (m._reuseKeys || []).includes(k);
      if (!v && !fd.optional && !reused) missing = fd.label || k;
    });
    return missing;
  }

  function openOauthFlow(el, con, ctx) {
    // Provider không tự đăng ký client (vd Google) khai sẵn fields client_id/secret user tự tạo.
    // Có ô multiline (vd google-ads cho dán sẵn file ADC làm đường lui) nên render y như luồng
    // apikey, đừng ép hết thành input 1 dòng.
    const hasSteps = con.steps && con.steps.length;
    const fields = fieldsHtml(con, 4);
    const m = connModal(mHead(esc(window.t("cs.cn_connect_head")) + " " + esc((con.name || "").toUpperCase()))
      + '<div class="conn-form">'
      // Cảnh báo rủi ro phải hiện NGAY LÚC QUYẾT ĐỊNH, không đợi tới hộp thoại đổi quyền.
      + (con.risk ? '<div class="conn-risk">' + WARN_ICON + ' ' + esc(con.risk) + '</div>' : "")
      // A key saved for another Google service comes FIRST: with it, most of the setup steps below are already done.
      + reuseHtml(reuseDonors(con, ctx), con)
      + (hasSteps ? stepsHtml(con)
        : '<div class="conn-guide">' + esc(con.guide || window.t("cs.cn_oauth_guide"))
          + (con.guide_url ? ' <a href="' + esc(safeHref(con.guide_url)) + '" target="_blank" rel="noopener">' + esc(window.t("cs.cn_guide")) + ' ↗</a>' : "") + '</div>')
      + oauthWizard(con)
      + jsonDropHtml(con)
      + fields
      + '<button class="mp-btn primary" id="oGo">' + esc(window.t(fields ? "cs.cn_oauth_save_open" : "cs.cn_oauth_open")) + '</button></div>'
      + '<div class="mp-foot"><span class="mp-note" id="oErr"></span><button class="mp-btn" data-act="close">' + esc(window.t("common.close")) + '</button></div>');
    wireWizCommon(m); wireJsonDrop(m); wireReuse(m, con, ctx);
    m.querySelector("#oGo").onclick = async () => {
      const err = m.querySelector("#oErr"), go = m.querySelector("#oGo");
      const fieldsVal = {};
      m.querySelectorAll("[data-f]").forEach(inp => { fieldsVal[inp.dataset.f] = inp.value.trim(); });
      const missing = missingField(m, con);
      if (missing) { err.textContent = window.t("cs.cn_missing") + " " + missing; return; }
      go.disabled = true; err.textContent = "";
      const r = await postJson("/connect/oauth/start", { connector_id: con.id, fields: fieldsVal,
        reuse_from: m._reuseFrom || "" }).then(webSignIn);
      go.disabled = false;
      if (!r.ok) { err.textContent = r.error || window.t("app.err_cap"); return; }
      window.open(r.url, "_blank");
      if (openOauthPaste(el, r)) return;
      err.textContent = window.t("cs.cn_oauth_after");
    };
  }

  // `c` is one account, or the list ticked on a card (the bulk bar): the same box, each account saved in turn.
  function openPermPicker(el, c, con) {
    const list = Array.isArray(c) ? c : [c];
    const who = list.length > 1 ? window.t("cs.cn_account_n", { so: list.length }) : (list[0].label || "");
    const DESC = { readonly: "cs.cn_pd_readonly", safe: "cs.cn_pd_safe", full: "cs.cn_pd_full" };
    const opts = ["readonly", "safe", "full"].map(p =>
      '<button class="conn-menu-btn" data-p="' + p + '">' + permChip(p) + ' <span class="mp-note">' + esc(window.t(DESC[p])) + '</span></button>').join("");
    const m = connModal(mHead(esc(window.t("cs.cn_perm_head")) + " " + esc(who)) + '<div class="conn-menu">' + opts + '</div>'
      + '<div class="mp-foot"><button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button></div>');
    m.querySelectorAll("[data-p]").forEach(b => b.onclick = async () => {
      const p = b.dataset.p;
      if (p === "full") return openFullAck(el, list, con);
      for (const x of list) await postJson("/connect/update", { id: x.id, perm: p });
      if (Array.isArray(c)) list.forEach(x => delete _accView.picked[x.id]);   // came from the bulk bar
      closeConnModal(); renderConnect(el);
    });
  }
  function openFullAck(el, c, con) {
    const list = Array.isArray(c) ? c : [c];
    const text = (con && con.risk) ? con.risk : window.t("cs.cn_full_risk");
    const m = connModal(mHead(WARN_ICON + " " + esc(window.t("cs.cn_full_head")))
      + '<div class="conn-form"><div class="conn-risk">' + esc(text) + '</div>'
      + '<label style="display:flex;gap:8px;align-items:center;cursor:pointer;font-size:14px"><input type="checkbox" id="ackChk"> ' + esc(window.t("cs.cn_full_ack")) + '</label></div>'
      + '<div class="mp-foot"><button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button><button class="mp-btn primary" id="ackGo" disabled>' + esc(window.t("cs.cn_full_btn")) + '</button></div>');
    m.querySelector("#ackChk").onchange = (e) => { m.querySelector("#ackGo").disabled = !e.target.checked; };
    m.querySelector("#ackGo").onclick = async () => {
      for (const x of list) await postJson("/connect/update", { id: x.id, perm: "full" });
      if (Array.isArray(c)) list.forEach(x => delete _accView.picked[x.id]);   // came from the bulk bar
      closeConnModal(); renderConnect(el);
    };
  }
  function openAccountMenu(el, c, con, ctx) {
    // A custom API connection (catalog `internal` http_api) shows its API map first: api-map-menu.js, loaded with
    // this page's lazy group "packs".
    const apiMap = window.JavisApiMap ? window.JavisApiMap.html(con) : "";
    // The row's status sentence (what the health check said, and when). A phone has no tooltip to read it from.
    const status = window.JavisConnAccounts.title(c, _accView.health[c.id], _accView.loaded);
    const m = connModal(mHead(esc(c.label || window.t("cs.cn_account_fallback")))
      + '<div class="conn-menu">' + (status ? '<div class="mp-note acc-menu-st">' + esc(status) + '</div>' : "") + apiMap
      + ((c.connector_id || "custom") === "custom"
          ? '<button class="conn-menu-btn" data-m="edit">' + ic("settings") + ' ' + esc(window.t("cs.mf_menu_edit")) + '</button>' : "")
      + '<button class="conn-menu-btn" data-m="test">' + ic("rotate-cw") + ' ' + esc(window.t("cs.cn_menu_test")) + '</button>'
      + '<button class="conn-menu-btn" data-m="rekey">' + ic("repeat") + ' ' + esc(window.t("cs.cn_menu_rekey")) + '</button>'
      + '<button class="conn-menu-btn" data-m="default"' + (c.is_default || c.brains ? " disabled" : "") + '>' + ic("star") + ' ' + esc(window.t("cs.cn_menu_default")) + '</button>'
      + '<button class="conn-menu-btn" data-m="rename">' + ic("pencil") + ' ' + esc(window.t("cs.fm_rename")) + '</button>'
      + '<button class="conn-menu-btn" data-m="perm">' + ic("shield") + ' ' + esc(window.t("cs.cn_menu_perm")) + ' (' + esc(PERM_META[c.perm] ? window.t(PERM_META[c.perm].key) : c.perm) + ')</button>'
      + '<button class="conn-menu-btn" data-m="deny">' + ic("ban") + ' ' + esc(window.t("cs.cn_menu_deny")) + ((c.deny_tools || []).length ? " (" + c.deny_tools.length + ")" : "") + '</button>'
      + (con && con.cred_dir ? '<button class="conn-menu-btn" data-m="relogin">' + ic("key")
          + ' ' + esc(window.t("cs.cn_menu_relogin")) + '</button>' : "")
      + '<button class="conn-menu-btn" data-m="audit">' + ic("scroll") + ' ' + esc(window.t("cs.cn_menu_audit")) + '</button>'
      + '<button class="conn-menu-btn" data-m="toggle">' + esc(c.enabled ? "○ " + window.t("cs.cn_menu_pause") : "● " + window.t("cs.cn_menu_resume")) + '</button>'
      + '<button class="conn-menu-btn danger" data-m="del">' + ic("trash-2") + ' ' + esc(window.t("cs.cn_menu_del")) + '</button>'
      + '</div><div class="mp-foot"><span class="mp-note" id="cmNote"></span><button class="mp-btn" data-act="close">' + esc(window.t("common.close")) + '</button></div>');
    const note = m.querySelector("#cmNote");
    m.querySelectorAll("[data-m]").forEach(b => b.onclick = async () => {
      const act = b.dataset.m;
      if (act === "test") {
        note.textContent = window.t("cs.cn_testing");
        const r = await postJson("/connect/test", { id: c.id });
        note.innerHTML = r.ok ? CHECK_ICON + " OK - " + esc(window.t("cs.cn_tools_n", { so: r.tools || 0 })) + (r.label ? " (" + esc(r.label) + ")" : "") : WARN_ICON + " " + esc(r.error || window.t("cs.cn_error_low"));
      } else if (act === "edit") {
        closeConnModal(); openMcpForm(el, c);
      } else if (act === "rekey") {
        closeConnModal(); reconnectAccount(el, c, con, ctx);
      } else if (act === "default") {
        await postJson("/connect/default", { id: c.id }); closeConnModal(); renderConnect(el);
      } else if (act === "rename") {
        const v = prompt(window.t("cs.fm_new_name"), c.label || ""); if (v === null) return;
        await postJson("/connect/update", { id: c.id, label: v.trim() }); closeConnModal(); renderConnect(el);
      } else if (act === "perm") {
        openPermPicker(el, c, con);
      } else if (act === "deny") {
        const v = prompt(window.t("cs.cn_deny_prompt"), (c.deny_tools || []).join(", "));
        if (v === null) return;
        await postJson("/connect/update", { id: c.id, deny_tools: v.split(",").map(x => x.trim()).filter(Boolean) });
        closeConnModal(); renderConnect(el);
      } else if (act === "relogin") {
        // Nguồn tự giữ token ngoài Javis (workspace-mcp): nút Kết nối lại chỉ lưu key chứ không
        // đụng được token, nên token cấp thiếu quyền là thiếu mãi. Đây là đường duy nhất bắt nó
        // hỏi lại quyền.
        if (!confirm(window.t("cs.cn_relogin_confirm", { ten: c.label || "" }))) return;
        note.textContent = window.t("cs.cn_deleting");
        const r = await postJson("/connect/relogin", { id: c.id });
        note.innerHTML = (r && r.ok ? CHECK_ICON : WARN_ICON) + " " + esc((r && (r.message || r.error)) || window.t("app.err_cap"));
      } else if (act === "audit") {
        openAuditModal(c);
      } else if (act === "toggle") {
        await postJson("/connect/toggle", { id: c.id }); closeConnModal(); renderConnect(el);
      } else if (act === "del") {
        closeConnModal(); openPurgeModal(el, c, con);
      }
    });
    // After the loop above, so the refresh button gets its own handler instead of the generic one.
    if (apiMap) window.JavisApiMap.wire(m, c, { postJson, esc, ic, WARN_ICON });
  }

  function _dungLuong(b) {
    b = Number(b || 0);
    if (!b) return "";
    if (b < 1024) return b + " B";
    if (b < 1024 * 1024) return Math.round(b / 1024) + " KB";
    return (b / 1024 / 1024).toFixed(1) + " MB";
  }

  // Đầu hộp thoại kiểu pkm: icon của dịch vụ, tiêu đề, dòng phụ, nút đóng. Cùng khuôn với
  // hộp gỡ gói ở trang Kho (packs.js pkmDau) - hai màn hình "sắp xoá một thứ" nên trông như
  // một, không phải hai thiết kế rời nhau.
  function pgHead(tieuDe, phu, con) {
    return '<div class="pkm-dau">'
      + '<span class="pkm-ico">' + iconInner(con || { icon: "plug" }) + '</span>'
      + '<div class="pkm-chu"><div class="pkm-ten">' + tieuDe + '</div>'
      + (phu ? '<div class="pkm-phu">' + phu + '</div>' : "") + '</div>'
      + '<button class="mp-x" data-act="close" title="' + esc(window.t("common.close")) + '">'
      + X_ICON + '</button></div>';
  }

  /** Chân hộp thoại pkm: gắn THẲNG vào .mp-box chứ không nằm trong thân.
   *  Nằm trong thân thì nó cuộn đi mất cùng nội dung, và với một hộp thoại xoá thì cái nút
   *  phải luôn ở đáy, luôn nhìn thấy. Gọi lại nhiều lần cũng chỉ còn một chân. */
  function pgChan(hop, html) {
    if (!hop) return null;
    const cu = hop.querySelector(".pkm-chan");
    if (cu) cu.remove();
    const el = document.createElement("div");
    el.className = "pkm-chan";
    el.innerHTML = html;
    hop.appendChild(el);
    el.querySelectorAll('[data-act="close"]').forEach(b => b.onclick = closeConnModal);
    return el;
  }

  function pgPhu(ten, dichVu) {
    return esc(ten || "")
      + (dichVu ? ' <span class="pkm-nhe">· ' + esc(dichVu) + '</span>' : "");
  }

  async function openPurgeModal(el, c, con) {
    // Hộp này VẼ TỪ /connect/purge-plan chứ không tự liệt kê. Lý do: danh sách "sẽ mất những
    // gì" viết tay trong JS thì sau vài tháng nó lệch khỏi việc server thật sự làm, mà lệch
    // theo hướng nguy hiểm - người dùng đọc thấy ít hơn thực tế. Server đi một vòng quét thật
    // rồi trả về đúng cái nó sắp xoá.
    //
    // Vỏ hộp là .pkm (console.css) chứ KHÔNG phải .mp-body. `.mp-body` là lưới HAI CỘT dựng
    // cho bộ chọn model, nên màn hình đọc-từ-trên-xuống này bị nó bẻ làm đôi: danh sách "sẽ
    // mất" dạt sang cột phải, ô tích rơi ra khỏi mạch đọc, và mọi khoảng cách là của một bố
    // cục khác. Đúng lỗi chủ repo báo 21/09 - bản .pkm đã được thiết kế sẵn từ trang Kho mà
    // màn này chưa hề dùng tới.
    let d;
    connModal(pgHead(esc(window.t("cs.cn_pg_head")), pgPhu(c.label, con && con.name), con)
      + '<div class="pkm-than" id="pgBody"><div class="pkm-danh"><div class="pkm-quay"></div>'
      + '<div>' + esc(window.t("cs.cn_pg_checking")) + '</div></div></div>', 0, true);
    try { d = await (await fetch("/connect/purge-plan?id=" + encodeURIComponent(c.id))).json(); }
    catch (e) { d = { ok: false, error: String(e) }; }
    const body = document.getElementById("pgBody");
    if (!body) return;
    const hop = body.parentNode;

    // Hai lối cụt (đọc hỏng, kết nối đang bận): vẫn phải có nút đóng, không thì người dùng
    // mắc lại trong một hộp chỉ có mỗi dòng chữ.
    function cut(mau, chu) {
      body.innerHTML = '<div class="pkm-canh ' + mau + '">'
        + '<div class="pkm-canh-tieu">' + ic("triangle-alert")
        + esc(window.t("cs.cn_pg_head")) + '</div><div>' + esc(chu) + '</div></div>';
      pgChan(hop, '<button class="mp-btn" data-act="close">'
                  + esc(window.t("common.close")) + '</button>');
    }
    if (!d || !d.ok) { cut("do", (d && d.error) || window.t("cs.cn_pg_read_err")); return; }
    if (d.busy) { cut("vang", window.t("cs.cn_pg_busy")); return; }

    const itemRows = (d.items || []).map(function (i) {
      const co = _dungLuong(i.bytes);
      return '<li>' + esc(i.label) + (i.n > 1 ? ' <b>&times;' + i.n + '</b>' : "")
        + (co ? ' <span class="pkm-nhe">(' + co + ')</span>' : "")
        + (i.note ? '<div class="pkm-o-phu">' + esc(i.note) + '</div>' : "")
        + '</li>';
    }).join("");

    // Cảnh báo lấy từ CATALOG (trường purge_warning), không viết cứng ở đây: mất phiên quét QR
    // là tính chất của connector, nên nó phải đi cùng connector chứ không nằm trong giao diện.
    const isHeavy = !!d.warning;
    body.innerHTML =
      (isHeavy ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("triangle-alert")
                + esc(window.t("cs.cn_pg_warn_head")) + '</div><div>' + esc(d.warning)
                + '</div></div>' : "")
      + '<div class="pkm-canh do"><div class="pkm-canh-tieu">' + ic("trash-2")
      + esc(window.t("cs.cn_pg_lost")) + '</div><ul class="pkm-mat">' + itemRows + '</ul></div>'
      // Hàng gạt thay cho ô tích 13px: bấm được cả dải, và câu phụ nói thẳng mặc định là GIỮ
      // nhật ký. Một ô tích trần thì người ta phải đoán bật hay tắt mới là an toàn.
      + '<button class="pkm-gat" id="pgAudit" type="button" aria-pressed="false">'
      + '<span><span class="pkm-gat-t">' + esc(window.t("cs.cn_pg_audit")) + '</span>'
      + '<span class="pkm-gat-s">' + esc(window.t("cs.cn_pg_audit_note")) + '</span></span>'
      + '<span class="pkm-cong"><span></span></span></button>'
      + (isHeavy ? '<div class="pkm-canh do"><div class="pkm-canh-tieu">' + ic("pen-line")
                + esc(window.t("cs.cn_pg_type_a")) + ' ' + esc(d.label) + ' '
                + esc(window.t("cs.cn_pg_type_b")) + '</div>'
                + '<input class="mp-input" id="pgName" placeholder="'
                + esc(window.t("cs.cn_pg_type_ph")) + '"></div>' : "");

    pgChan(hop, '<span class="mp-note" id="pgNote"></span>'
      + '<button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button>'
      + '<button class="mp-btn danger" id="pgTrash">'
      + esc(window.t(isHeavy ? "cs.cn_pg_trash" : "cs.cn_menu_del")) + '</button>'
      + (isHeavy ? '<button class="mp-btn danger" id="pgHard">'
                + esc(window.t("cs.cn_pg_hard")) + '</button>' : ""));

    const gat = document.getElementById("pgAudit");
    if (gat) gat.onclick = () => gat.setAttribute("aria-pressed",
      gat.getAttribute("aria-pressed") === "true" ? "false" : "true");

    const note = document.getElementById("pgNote");
    async function runPurge(hard) {
      note.textContent = window.t("cs.cn_deleting");
      const r = await postJson("/connect/delete", {
        id: c.id, hard: !!hard,
        purge_audit: !!(gat && gat.getAttribute("aria-pressed") === "true")
      });
      if (!r || !r.ok) {
        note.innerHTML = WARN_ICON + " " + esc((r && r.error) || window.t("app.err_cap"));
        return;
      }
      closeConnModal();
      renderConnect(el);
    }
    const trashBtn = document.getElementById("pgTrash");
    if (trashBtn) trashBtn.onclick = () => runPurge(false);
    const hardBtn = document.getElementById("pgHard");
    if (hardBtn) hardBtn.onclick = () => {
      const v = (document.getElementById("pgName") || {}).value || "";
      if (v.trim() !== (d.label || "").trim()) {
        note.innerHTML = WARN_ICON + " " + esc(window.t("cs.cn_pg_name_mismatch"));
        return;
      }
      runPurge(true);
    };
  }

  async function openAuditModal(c) {
    const m = connModal(mHead(esc(window.t("cs.cn_audit_head")) + " " + esc(c.label || "")) + '<div class="conn-audit" id="audBody">' + esc(window.t("common.loading")) + '</div>'
      + '<div class="mp-foot"><button class="mp-btn" data-act="close">' + esc(window.t("common.close")) + '</button></div>', 640);
    let d;
    try { d = await (await fetch("/connect/audit?limit=80&id=" + encodeURIComponent(c.id))).json(); } catch (e) { d = { entries: [] }; }
    const rows = (d.entries || []).map(e =>
      '<div class="aud-row' + (e.ok ? "" : " bad") + '"><span class="aud-ts">' + esc((e.ts || "").replace("T", " ")) + '</span> '
      + esc(e.tool || "") + ' <span class="mp-note">' + esc(e.mode || "") + "/" + esc(e.cls || "") + " · " + (e.ms || 0) + "ms</span>"
      + (e.ok ? "" : '<div class="aud-err">' + esc(e.err || "") + '</div>') + '</div>').join("");
    m.querySelector("#audBody").innerHTML = rows || '<div class="mp-note">' + esc(window.t("cs.cn_audit_empty")) + '</div>';
  }
  // Built-in MCP of a CLI (Claude Code / Codex), display only. "claude.ai Supabase" and
  // "plugin:engineering:slack" read as "Supabase" and "slack"; the raw name stays in the tooltip.
  function ambientName(name) {
    const n = String(name || "");
    if (/^claude\.ai /i.test(n)) return n.slice(10);
    if (n.startsWith("plugin:")) return n.split(":").pop() || n;
    return n;
  }
  function ambientHost(s) {
    const u = s.url || "";
    // A local server (stdio, often from a Claude Code plugin) shows its command; a long one is cut to fit a phone.
    if (!u) { const c = String(s.command || ""); return c.length > 40 ? c.slice(0, 39) + "\u2026" : c; }
    try { return new URL(u).host; } catch (e) { return u; }
  }
  function ambientCard(s, kind) {
    const ok = s.connected;
    const host = ambientHost(s);
    return '<div class="prov-card amb-card' + (ok ? "" : " amb-off") + '" title="' + esc(s.name) + '">'
      + '<div class="prov-head"><span class="prov-shield ' + (ok ? "on" : "") + '">' + _shield(ok) + '</span>'
      + '<div class="prov-info"><div class="prov-name">' + esc(ambientName(s.name))
      + ' <span class="prov-kind">' + esc(kind || "claude code") + '</span></div>'
      + '<div class="prov-status ' + (ok ? "on" : "") + '">'
      + (ok ? ic("circle", { cls: "ic-fill ic-ok" }) + " " + esc(window.t("cs.cn_amb_ok"))
            : WARN_ICON + " " + esc(s.status))
      + (host ? ' <span class="amb-host">· ' + esc(host) + '</span>' : "")
      + '</div></div></div></div>';
  }
  // Only the working ones: a source still waiting for its sign-in does nothing for the brain,
  // so the list stays short (owner, 2026-10-25). The rest sit behind one "Show" line.
  function ambientList(list, kind, emptyKey) {
    if (!list.length) return '<div class="mp-empty">' + esc(window.t(emptyKey)) + '</div>';
    const on = list.filter(s => s.connected);
    const off = list.filter(s => !s.connected);
    return on.map(s => ambientCard(s, kind)).join("")
      + (on.length ? "" : '<div class="mp-empty">' + esc(window.t("cs.cn_amb_none_ok")) + '</div>')
      + (off.length
          ? '<div class="amb-hidden"><span>' + esc(window.t("cs.cn_amb_off_n", { count: off.length })) + '</span>'
            + '<button class="mp-btn" type="button" data-amb-show>' + esc(window.t("cs.cn_amb_show")) + '</button></div>'
            + '<div class="amb-off-list" hidden>' + off.map(s => ambientCard(s, kind)).join("") + '</div>'
          : "");
  }
  // Tab đang mở của trang Ứng dụng. Để NGOÀI renderConnect vì trang tự vẽ lại sau mỗi lần
  // đấu, ngắt hay gỡ dịch vụ - giữ trong hàm thì mỗi thao tác lại quăng người dùng về tab đầu.
  let _mcpTab = "danoi";

  async function renderConnect(el) {
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    // 2026-12-14: the account rows are drawn by connect-accounts.js (lazy group "packs"). The page has waited for
    // that group before it is drawn; a redraw from elsewhere (the window gets focus after a sign-in) waits here.
    if (!window.JavisConnAccounts && window.JavisNapCham) await window.JavisNapCham.cho("packs");
    const A = window.JavisConnAccounts;
    // A missing file can be retried on the next visit.
    if (!A) { el.innerHTML = placeholder("mcp", window.t("cs.mod_not_ready", { ten: "connect-accounts.js" })); return; }
    let d, st;
    try {
      [d, st] = await Promise.all([fetch("/connect/catalog").then(r => r.json()), freshSettings()]);
    } catch (e) {
      el.innerHTML = placeholder("mcp", window.t("cs.cn_load_err"));
      return;
    }
    const conns = d.connections || [];
    const byId = {};
    (d.catalog || []).forEach(c => byId[c.id] = c);
    // A card another card replaces is offered only to someone who already has a connection of it (2026-11-27: the
    // community Google Workspace card and the single Gmail / Calendar cards gave way to Google's official one).
    // `byId` keeps every card, so existing connections still render with their own name and settings.
    const cat = (d.catalog || []).filter(c => !c.replaced_by || conns.some(x => x.connector_id === c.id));
    byId.custom = { id: "custom", name: window.t("cs.cn_custom_name"), icon: "star", category: "Khác",
                    description: window.t("cs.cn_custom_desc"), auth_type: "apikey" };
    if (!el.isConnected) return;
    const main = (st.model && st.model.main) || {};
    const provs = (st.model && st.model.providers) || [];
    // MỌI provider Javis hỗ trợ đều gọi được kho Kết nối: hai CLI (Claude Code, Codex) đi
    // native, bốn provider API đi qua vòng gọi tool + hub trong _api_stream_mcp. Gemini từng
    // thiếu trong danh sách này nên khách chạy Gemini bị banner vàng "chưa hỗ trợ gọi công cụ"
    // dù bên dưới đã chạy MCP ngon - nhánh vàng giờ chỉ còn để chặn provider lạ.
    const MCP_PROVIDERS = ["anthropic-cli", "openrouter", "openai", "anthropic-api", "gemini", "groq", "deepseek", "ollama", "ollama-local", "openai-compat", "anthropic-compat", "muse"];
    const mainLabel = (provs.find(p => p.id === main.provider) || {}).label || main.provider || "-";
    let warn = "";
    // Only a problem is worth a banner here. The green "your engine uses the Connections store"
    // notes were noise on every visit (owner, 2026-10-25).
    if (main.provider !== "openai-oauth" && !MCP_PROVIDERS.includes(main.provider)) {
      warn = `<div class="gcard" style="border:1px solid var(--warn-ink);background:rgba(185,130,31,.10);max-width:740px;margin-bottom:14px"><div class="gcard-meta" style="opacity:1">${WARN_ICON} ${esc(window.t("cs.cn_w_notool_a"))} <b>${esc(mainLabel)}</b> ${esc(window.t("cs.cn_w_notool_b"))} <b>Models</b>.</div></div>`;
    }
    const groups = {};
    conns.forEach(c => { const k = c.connector_id || "custom"; (groups[k] = groups[k] || []).push(c); });
    // Ticks of accounts that no longer exist go; the query starts empty with the search box.
    const view = _accView;
    Object.keys(view.picked).forEach(id => { if (!conns.some(c => c.id === id)) delete view.picked[id]; });
    view.q = "";
    const conOf = (cid) => byId[cid] || { id: cid, name: cid, icon: "plug" };
    const connectedHtml = A.cards(groups, conOf, view);
    const cats = Array.from(new Set(cat.map(c => c.category || "Khác")));
    const removed = d.removed || [];
    const orphans = d.orphans || [];
    // Kết nối mất khuôn thì `mcp_store.resolved` từ chối dựng dial spec, tức nó IM. Phải nói ra
    // thay vì để người dùng ngồi đoán vì sao một nguồn đang có mà Javis bảo không có.
    //
    // Hai nguyên nhân, hai lối thoát khác hẳn nhau - trộn làm một là đẩy người dùng đi sai
    // đường ở đúng lúc họ đang hoảng:
    //   `co_trong_kho`  người dùng vừa tự gỡ dịch vụ đó → cài lại ở khu "Đã gỡ" ngay dưới.
    //   không có        dịch vụ đã DỌN RA Javis Store (0.55.36 dọn 16 cái) → cài lại từ kho.
    //
    // Câu cũ ở nhánh thứ hai xui người dùng nâng cấp app hoặc bỏ kết nối đi. Từ 0.55.36 nó
    // vừa sai vừa nguy hiểm: nâng cấp không mọc lại dịch vụ nữa, còn bỏ kết nối là vứt luôn
    // credential họ đã đấu - trong khi thứ họ cần chỉ là bấm cài một gói.
    const moCoiKho = orphans.filter(o => !o.co_trong_kho);
    const banMoCoi = orphans.length
      ? '<div class="conn-guide" style="border-left:3px solid var(--warn,#e0a33e);padding-left:10px;margin-bottom:12px">'
        + WARN_ICON + ' <b>' + esc(window.t("cs.cn_orphan_head", { count: orphans.length })) + '</b> '
        + orphans.map(o => esc(o.label)).join(", ") + '. '
        + (orphans.some(o => o.co_trong_kho)
            ? esc(window.t("cs.cn_orphan_local")) + ' ' : "")
        + (moCoiKho.length
            // Why and what reinstalling does: in (i); the reinstall buttons stay visible.
            ? infoBtn() + infoBody(esc(window.t("cs.cn_orphan_store")))
              // Nút xếp NGANG và chỉ rộng bằng chữ. `.gcard-btn` mặc định chiếm trọn hàng, nên
              // để trần thì hai ba nút thành hai ba dải to đùng chồng lên nhau, trông như lỗi.
              + '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px">'
              + Array.from(new Set(moCoiKho.map(o => o.connector_id))).map(cid =>
                  '<button class="gcard-btn" style="width:auto;flex:none" data-mocoi="' + esc(cid)
                  + '">' + esc(window.t("cs.cn_orphan_btn", { ten: cid })) + '</button>').join("")
              + '</div>'
            : "")
        + '</div>'
      : "";
    // A connected service whose extra tools moved to a store pack the machine does not have yet
    // (0.73.0: Zalo -> javis.zalo). Javis never installs a pack silently, so it has to be said here.
    const banDiKem = (d.companions || []).filter(c => c.state !== "installed").map(c =>
      '<div class="conn-guide" style="border-left:3px solid var(--warn,#e0a33e);padding-left:10px;margin-bottom:12px">'
      + WARN_ICON + ' ' + esc(window.t(c.state === "disabled" ? "cs.cn_companion_disabled" : "cs.cn_companion_missing",
                                    { ten: c.name, goi: c.pack }))
      + '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;align-items:center">'
      + '<button class="gcard-btn" style="width:auto;flex:none" data-dikem="' + esc(c.pack) + '" data-dikem-tt="' + esc(c.state) + '">'
      + esc(window.t(c.state === "disabled" ? "cs.cn_companion_enable" : "cs.cn_companion_install")) + '</button>'
      + '<span class="mp-note" data-dikem-note="' + esc(c.pack) + '"></span></div></div>').join("");
    const khuDaGo = removed.length
      ? '<details class="cview-section"><summary><h3 style="display:inline">◆ ' + esc(window.t("cs.cn_removed_head")) + ' '
        + '<span style="opacity:.5">' + esc(window.t("cs.cn_removed_n", { count: removed.length })) + '</span></h3></summary>'
        + '<div class="gcard-meta" style="max-width:740px;margin-top:10px">' + esc(window.t("cs.cn_removed_desc")) + '</div>'
        + '<div class="prov-list" style="margin-top:12px">'
        + removed.map(r => '<div class="prov-row"><div class="prov-ico">' + iconInner(r) + '</div>'
            + '<div class="prov-main"><div class="prov-name">' + esc(r.name) + '</div>'
            + '<div class="prov-meta">' + esc(categoryLabel(r.category)) + '</div></div>'
            + '<button class="gcard-btn" data-coreon="' + esc(r.id) + '">' + esc(window.t("store.reinstall")) + '</button></div>').join("")
        + '</div></details>'
      : "";
    el.innerHTML = warn + banMoCoi + banDiKem
      + '<div id="mcpTabDaNoi"' + (_mcpTab === "danoi" ? "" : " hidden") + '>'
      + '<div class="cview-section"><h3>◆ ' + esc(window.t("cs.cn_connected_head")) + ' <span style="opacity:.5" id="connCount" data-n="' + conns.length + '">' + esc(window.t("cs.cn_account_n", { so: conns.length })) + '</span>' + infoBtn() + '</h3>'
      + infoBody(esc(window.t("cs.cn_intro")))
      + (conns.length > 3 ? '<input class="js-input conn-search" id="connQ" type="search" placeholder="' + esc(window.t("cs.cn_conn_search_ph")) + '">' : "")
      + '<div class="gcard-meta" style="max-width:740px">'
      + '<label style="cursor:pointer"><input type="checkbox" id="mcpStrict" ' + (d.strict ? "checked" : "") + '> ' + esc(window.t("cs.cn_strict")) + '</label></div>'
      // GitHub is built into Javis (0.362.0, github-connect.js): its card is always first, connected or not.
      + '<div class="prov-list" id="mcpGithub" style="margin-top:12px"></div>'
      + '<div class="prov-list" id="connList" style="margin-top:12px">' + (connectedHtml || '<div class="mp-empty">' + esc(window.t("cs.cn_empty_a")) + ' <b>' + esc(window.t("cs.cn_tab_sanco")) + '</b> ' + esc(window.t("cs.cn_empty_b")) + '</div>') + '</div>'
      // Connected Facebook Pages (messenger-connect.js), one card in this same list, drawn only once a Page is
      // connected. 0.332.0: it used to be a section of its own further down, with the form open in the page.
      + '<div class="prov-list" id="mcpMessenger"></div>'
      // The Javis Gate card (gate-brain.js, #1726): the brain the Gate uses when ChatGPT or Claude names none. Drawn
      // only while the Javis Gate package is installed.
      + '<div class="prov-list" id="mcpGate"></div>'
      // Private keys for coding and for services connected by hand (key-box.js, 2026-12-28).
      + '<div class="prov-list" id="mcpKeys"></div>'
      + '<div class="mp-empty" id="connNone" hidden>' + esc(window.t("cs.cn_conn_search_none")) + '</div></div>'
      // Lối đi tiếp, đặt ngay dưới danh sách. Không có nó thì tab này là ngõ cụt với
      // người chưa đấu gì: họ nhìn một ô trống mà không biết bước kế tiếp ở đâu.
      + '<div class="conn-guide" style="border:1px dashed var(--border);border-radius:12px;'
      + 'padding:14px 16px;margin-top:14px;display:flex;flex-wrap:wrap;align-items:center;gap:12px">'
      + '<span style="flex:1;min-width:240px">' + esc(window.t("cs.cn_more_services")) + '</span>'
      + '<button class="mp-btn" id="mcpDiSanCo">' + esc(window.t("cs.cn_tab_sanco")) + '</button>'
      + '<button class="mp-btn primary" id="mcpDiKho">Javis Store</button></div>'
      + '<details class="cview-section amb-details" id="ambWrap"><summary><h3 style="display:inline">◆ ' + esc(window.t("cs.cn_amb_head")) + ' <span style="opacity:.5">' + esc(window.t("cs.cn_amb_hint")) + '</span></h3></summary>'
      + '<div class="gcard-meta" style="max-width:740px;margin-top:10px">' + esc(window.t("cs.cn_amb_desc_a")) + ' <code>codex mcp</code>' + esc(window.t("cs.cn_amb_desc_b")) + '</div>'
      + '<div class="prov-list" id="mcpAmbient" style="margin-top:12px"><div class="mp-empty">' + esc(window.t("cs.cn_amb_click")) + '</div></div>'
      + '<div class="prov-list" id="mcpAmbientCodex" style="margin-top:12px"></div></details>'
      + '</div>'
      + '<div id="mcpTabSanCo"' + (_mcpTab === "sanco" ? "" : " hidden") + '>'
      + '</div>';
    // Ba tab. Hai tab đầu chỉ đổi khối hiển thị trong trang; tab thứ ba ĐIỀU HƯỚNG sang kho
    // cài đặt - nơi có cả connector không nằm trong bản app.
    const doiTab = (v) => {
      if (v === "sanco") mountCatalog();
      _mcpTab = v;
      const a = document.getElementById("mcpTabDaNoi");
      const b = document.getElementById("mcpTabSanCo");
      if (a) a.hidden = v !== "danoi";
      if (b) b.hidden = v !== "sanco";
      el.querySelectorAll("[data-tab-cb]").forEach((x, i) =>
        x.classList.toggle("on", i === (v === "danoi" ? 0 : 1)));
      // Đổi tab xong mà vẫn đang ở giữa trang cũ thì người dùng tưởng không có gì xảy ra.
      try { el.scrollTop = 0; } catch (e) {}
    };
    const tabKho = hangTabKho("mcp", [
      { nhan: window.t("cs.cn_connected_head"), chon: _mcpTab === "danoi", bam: () => doiTab("danoi") },
      { nhan: window.t("cs.cn_tab_sanco"), chon: _mcpTab === "sanco", bam: () => doiTab("sanco") },
    ]);
    if (tabKho) el.insertBefore(tabKho, el.firstChild);
    // messenger-connect.js opens its form in this page's shared connection dialog.
    window.JavisConnModal = { open: connModal, head: mHead, close: closeConnModal };
    if (window.JavisMessenger) window.JavisMessenger.mount(document.getElementById("mcpMessenger"));
    if (window.JavisGithubRepos) window.JavisGithubRepos.mount(document.getElementById("mcpGithub"));
    if (window.JavisGateBrain) window.JavisGateBrain.mount(document.getElementById("mcpGate"));
    if (window.JavisNapCham) window.JavisNapCham.goi("keybox", () => window.JavisKeyBox && window.JavisKeyBox.mount(document.getElementById("mcpKeys")));
    const catalogBtn = document.getElementById("mcpDiSanCo");
    if (catalogBtn) catalogBtn.onclick = () => doiTab("sanco");
    // Từ banner mồ côi sang thẳng gói cần cài, ô tìm điền sẵn id connector. Thả người dùng vào
    // một kho ba chục mục rồi bảo tự tìm cái vừa biến mất là bắt họ làm việc của mình.
    el.querySelectorAll("[data-dikem]").forEach(b => b.onclick = async () => {
      const pack = b.dataset.dikem;
      const note = el.querySelector('[data-dikem-note="' + pack + '"]');
      if (b.dataset.dikemTt === "disabled") {
        const r = await postJson("/packs/toggle", { id: pack, enabled: true });
        if (r && r.ok) renderConnect(el);
        else if (note) note.textContent = (r && r.error) || window.t("app.err_cap");
        return;
      }
      const kq = await offerCompanionPack(el, pack);
      if (kq === "khong_co" && note) note.textContent = window.t("cs.cn_companion_unavail", { goi: pack });
      else if (kq === "need_password" && note) note.textContent = window.t("cs.cn_companion_need_password");
      else if (kq === "da_cai" || kq === "da_tat") renderConnect(el);
    });
    el.querySelectorAll("[data-mocoi]").forEach(b => b.onclick = () => {
      if (window.JavisPacks && window.JavisPacks.moKho) {
        window.JavisPacks.moKho("connector", "mcp",
          VIEW_META.mcp ? VIEW_META.mcp.label : window.t("page.mcp.label"), b.dataset.mocoi);
      }
    });
    const storeBtn = document.getElementById("mcpDiKho");
    if (storeBtn) storeBtn.onclick = () => {
      if (window.JavisPacks && window.JavisPacks.moKho) {
        window.JavisPacks.moKho("connector", "mcp", VIEW_META.mcp ? VIEW_META.mcp.label : window.t("page.mcp.label"));
      }
    };
    document.getElementById("mcpStrict").onchange = (e) => postJson("/mcp/strict", { strict: e.target.checked });
    el.querySelectorAll("[data-coreon]").forEach(b => b.onclick = async () => {
      const r = await postJson("/connect/core-toggle", { id: b.dataset.coreon, off: false });
      if (r && r.ok) renderConnect(el);
      else alert((r && r.error) || window.t("cs.cn_reinstall_err"));
    });
    // Sức khoẻ kết nối: tô ngay khi mở trang + làm tươi mỗi 60s (tự dừng khi rời trang)
    const isFirst = conns.length === 0;
    const ctx = { conns: conns, byId: byId };   // cho flow biết tài khoản sẵn có (dùng lại key, đếm đã nối)
    // The account rows (connect-accounts.js) are wired once on the list; the page lends its own actions.
    const rows = A.wire(document.getElementById("connList"), {
      el: el, view: view, conns: conns, groups: groups, byId: byId, conOf: conOf, ctx: ctx,
      add: openAddFlow, menu: openAccountMenu, signIn: signInOwn, reconnect: reconnectAccount, perm: openPermPicker,
      reload: () => renderConnect(el),
    });
    const drawAccounts = rows.draw;
    // Health: painted when the page opens, refreshed every 60s (stops when the page is left).
    clearInterval(_healthTimer);
    refreshConnHealth(el, rows.onHealth);
    _healthTimer = setInterval(() => refreshConnHealth(el, rows.onHealth), 60000);
    // Construct and wire the catalog only on its first visit. Switching back preserves filters.
    function mountCatalog() {
      const panel = el.querySelector("#mcpTabSanCo");
      if (panel.firstChild) return;
      panel.innerHTML = '<div class="cview-section"><h3>◆ ' + esc(window.t("cs.cn_tab_sanco")) + '</h3>'
      + '<div class="cat-tools"><input class="js-input" id="catQ" placeholder="' + esc(window.t("cs.cn_search_ph")) + '" style="max-width:220px">'
      + '<span class="cat-filter"><button class="cat-chip on" data-catf="">' + esc(window.t("studio.all")) + '</button>' + cats.map(x => '<button class="cat-chip" data-catf="' + esc(x) + '">' + esc(categoryLabel(x)) + '</button>').join("") + '</span></div>'
      + '<div class="cat-grid" id="catGrid">' + catalogCard(byId.custom) + groupCards(cat, conns)
      // Facebook Messenger is set up by its own form (messenger-connect.js), but it sits in this grid like every
      // other service (0.332.0), filed under the same category as Zalo so the category chips find it.
      + (window.JavisMessenger && window.JavisMessenger.catCard
        ? window.JavisMessenger.catCard((cat.find(c => c.id === "zalo") || {}).category || "") : "")
      + catSolo(cat).map(catalogCard).join("") + '</div></div>';
      el.querySelectorAll("#catGrid [data-msc-open]").forEach(b => b.onclick = () => {
        if (window.JavisMessenger && window.JavisMessenger.openForm) window.JavisMessenger.openForm(null);
      });
      el.querySelectorAll("#catGrid [data-th-open]").forEach(b => b.onclick = () => {
        if (window.JavisMessenger && window.JavisMessenger.openThreadsForm) window.JavisMessenger.openThreadsForm();
      });
      // Gỡ một dịch vụ có sẵn. Luồng hỏi lại nằm trong `JavisPacks.goApp` chứ không viết lại ở
      // đây: dấu × trên thẻ và nút Gỡ trong kho là CÙNG một hành động, nên phải hỏi y hệt nhau -
      // hai bản sao thì sớm muộn cũng lệch, mà lệch ở đúng chỗ hỏi trước khi xoá.
      el.querySelectorAll("[data-coreoff]").forEach(b => b.onclick = async (ev) => {
        ev.stopPropagation();
        const con = byId[b.dataset.coreoff] || {};
        if (!window.JavisPacks && window.JavisNapCham) await window.JavisNapCham.cho("packs");   // nạp chậm, 0.417.0
        if (!window.JavisPacks || !window.JavisPacks.goApp) { alert(window.t("cs.cn_reload_retry")); return; }
        const r = await window.JavisPacks.goApp(con.name || b.dataset.coreoff, b.dataset.coreoff);
        if (r.ok) renderConnect(el);
        else if (!r.huy) alert(r.error);
      });
      el.querySelectorAll("[data-connect]").forEach(b => b.onclick = () => openAddFlow(el, byId[b.dataset.connect], isFirst, ctx));
      el.querySelectorAll("[data-groupopen]").forEach(b => b.onclick = () =>
        openGroupPicker(el, b.dataset.groupopen, cat.filter(c => c.group === b.dataset.groupopen), ctx, isFirst));
      const applyFilter = () => {
        const q = (document.getElementById("catQ").value || "").toLowerCase();
        const onChip = el.querySelector(".cat-chip.on");
        const cf = onChip ? (onChip.dataset.catf || "") : "";
        el.querySelectorAll("#catGrid .cat-card").forEach(card => {
          const okQ = !q || card.textContent.toLowerCase().includes(q);
          const okC = !cf || card.dataset.cat === cf;
          card.style.display = (okQ && okC) ? "" : "none";
        });
      };
      document.getElementById("catQ").oninput = applyFilter;
      el.querySelectorAll(".cat-chip").forEach(ch => ch.onclick = () => {
        el.querySelectorAll(".cat-chip").forEach(x => x.classList.remove("on"));
        ch.classList.add("on");
        applyFilter();
      });
    }
    if (_mcpTab === "sanco") mountCatalog();
    // Search on the Connected tab: service name, account labels and the built-in sources that
    // are loaded. Typing opens the built-in section so a match there is not hidden in a fold.
    // The service cards (#connList .conn-card) are redrawn for the query: a service that matches stays whole, any
    // other shows only its matching accounts, with or without accents. Ticks do not outlive the query they were
    // made under, and a ticked row is always drawn (accPlan), so a bulk action never reaches a row that is not
    // on screen.
    function filterConnected() {
      const qEl = document.getElementById("connQ");
      const q = qEl ? qEl.value.trim().toLowerCase() : "";
      if (A.fold(q) !== A.fold(view.q)) view.picked = {};
      view.q = q;
      let hits = drawAccounts();
      el.querySelectorAll("#ambWrap .amb-card").forEach(card => {
        const okQ = !q || (card.textContent + " " + (card.title || "")).toLowerCase().includes(q);
        card.style.display = okQ ? "" : "none";
        if (okQ && q && !card.classList.contains("amb-off")) hits++;
      });
      // The Messenger card and the "more services" strip stay out of the way while searching,
      // unless the Messenger card itself matches.
      const msg = document.getElementById("mcpMessenger");
      if (msg) {
        const okM = !q || msg.textContent.toLowerCase().includes(q);
        msg.style.display = okM ? "" : "none";
        if (okM && q && msg.textContent.trim()) hits++;
      }
      // The Javis Gate card follows the same rule, and so do the private keys.
      const gate = document.getElementById("mcpGate");
      if (gate) {
        const okG = !q || gate.textContent.toLowerCase().includes(q);
        gate.style.display = okG ? "" : "none";
        if (okG && q && gate.textContent.trim()) hits++;
      }
      const keys = document.getElementById("mcpKeys");
      if (keys) {
        const found = keys.textContent.toLowerCase().includes(q);
        keys.style.display = found ? "" : "none";
        if (found && q && keys.textContent.trim()) hits++;
      }
      const tab = document.getElementById("mcpTabDaNoi");
      if (tab) tab.classList.toggle("searching", !!q);
      const none = document.getElementById("connNone");
      if (none) none.hidden = !q || hits > 0;
    }
    const connQ = document.getElementById("connQ");
    if (connQ) connQ.oninput = () => {
      const w = document.getElementById("ambWrap");
      if (connQ.value.trim() && w && !w.open) w.open = true;
      filterConnected();
    };
    // Lazy: chỉ tải danh sách ambient khi người dùng mở khu gập (lần đầu)
    const ambWrap = document.getElementById("ambWrap");
    if (ambWrap) ambWrap.addEventListener("toggle", () => {
      if (!ambWrap.open || ambWrap._loaded) return;
      ambWrap._loaded = true;
      const box = document.getElementById("mcpAmbient");
      if (box) box.innerHTML = '<div class="mp-empty">' + esc(window.t("cs.cn_amb_loading")) + '</div>';
      fetch("/mcp/ambient").then(r => r.json()).then(a => {
        if (box) {
          const list = a.servers || [];
          box.innerHTML = ambientList(list, "claude code", "cs.cn_amb_none_claude");
        }
        const cbox = document.getElementById("mcpAmbientCodex");
        if (cbox) {
          const clist = a.codex_servers || [];
          cbox.innerHTML = ambientList(clist, "codex", "cs.cn_amb_none_codex");
        }
        ambWrap.querySelectorAll("[data-amb-show]").forEach(btn => btn.onclick = () => {
          const rest = btn.parentNode.nextElementSibling;
          if (rest) rest.hidden = !rest.hidden;
          btn.textContent = window.t(rest && !rest.hidden ? "cs.cn_amb_hide" : "cs.cn_amb_show");
        });
        filterConnected();
      }).catch(() => {
        ambWrap._loaded = false;   // mở lại sẽ thử tải lại
        ["mcpAmbient", "mcpAmbientCodex"].forEach(id => { const b = document.getElementById(id); if (b) b.innerHTML = '<div class="mp-empty">' + esc(window.t("cs.cn_load_err")) + '</div>'; });
      });
    });
  }
  // ---- Form "Tự thêm MCP" (thêm mới + SỬA) ----
  // Làm lại 0.64.31 sau khi chủ repo báo: "thêm MCP hơi khó, ví dụ Composio thì thêm API key
  // như nào, và thêm xong không có chỗ sửa lại". Ba lỗ của bản cũ:
  //   1. Key phải gõ thành dòng "Tên-header: giá-trị" trong một ô văn bản thô, không ai nói cho
  //      người dùng biết tên header là gì. Composio đưa `x-consumer-api-key`, người ta dán mỗi
  //      cái key vào là hỏng mà không có lỗi gì.
  //   2. Chế độ Sửa có sẵn trong hàm này nhưng KHÔNG nút nào gọi tới: menu "Kết nối lại" của
  //      kết nối tự thêm rơi vào hộp "không có trường key để thay".
  //   3. Lưu xong là đóng, không thử kết nối, nên sai URL/key chỉ lộ ra lúc đang chat.
  // Giờ: dán nguyên cấu hình của nhà cung cấp (URL, JSON mcpServers, lệnh `claude mcp add`,
  // `npx ...`) là tự điền; key nhập theo từng dòng tên + giá trị; lưu xong kiểm tra luôn.
  // Phần đọc cấu hình nằm ở mcp-form-parse.js (thuần, có test node).
  function openMcpForm(el, server) {
    // mcp-form-parse.js loads with the lazy group "packs" (2026-12-13). The Apps page has waited for it before
    // any button here exists; this is the net for a call that comes another way.
    if (!window.JavisMcpParse && window.JavisNapCham && !window.JavisNapCham.daXong("packs")) {
      window.JavisNapCham.cho("packs").then(() => { if (window.JavisMcpParse) openMcpForm(el, server); });
      return;
    }
    const P = window.JavisMcpParse;
    let editId = server ? server.id : "";
    let savedEndpointUrl = server ? (server.url || "") : "";
    // Kết nối đã chuyển sang OAuth thì Lưu phải GIỮ chế độ đó: gửi auth=header là token thôi
    // được gắn, máy chủ trả 401 và người dùng bị đẩy đi đăng nhập lại vô cớ.
    let oauthMode = !!(server && server.auth === "oauth");
    let do_ = null;   // add mode: what /mcp/probe said about the pasted link
    const eyeBtn = '<button type="button" class="mcpf-eye" data-eye title="' + esc(window.t("cs.mf_show")) + '">' + ic("eye") + '</button>';
    const keyRow = (ten, daLuu) => {
      const phV = daLuu ? window.t("cs.mf_saved_ph") : window.t("cs.mf_key_val_ph");
      return '<div class="mcpf-dong">'
      + '<input class="js-input mcpf-k" list="mcpfGoiY" autocomplete="off" spellcheck="false" value="' + esc(ten || "") + '" placeholder="' + esc(window.t("cs.mf_key_name_ph")) + '">'
      + '<span class="mcpf-gt"><input class="js-input mcpf-v" ' + SECRET_ATTRS + ' data-daluu="' + (daLuu ? "1" : "") + '" placeholder="' + esc(phV) + '">' + eyeBtn + '</span>'
      + '<button type="button" class="mcpf-xoa" data-xoa title="' + esc(window.t("cs.mf_remove_row")) + '">' + ic("x") + '</button>'
      + '<div class="mcpf-nhac" hidden></div></div>';
    };
    // Add mode (plan 03/12/2026): one paste box, a Connect button, the rest folded under one "Advanced". Javis probes
    // the URL first (/mcp/probe, the same probe javis_add_mcp uses) and asks only for what that server needs: nothing,
    // a browser sign-in, or one API key. Edit mode keeps every field open, the owner came to change one of them.
    const proto = '<label class="mcpf-nhan" for="mfGiao">' + esc(window.t("cs.mf_proto")) + '</label>'
      + '<select class="js-input" id="mfGiao"><option value="http">' + esc(window.t("cs.mf_proto_http")) + '</option><option value="sse">SSE</option></select>';
    const m = connModal(pgHead(esc(window.t(server ? "cs.mf_edit_head" : "cs.mf_add_head")),
        server ? pgPhu(server.label || server.name, "") : esc(window.t("cs.mf_sub")), { icon: "plug" })
      + '<div class="pkm-than mcpf">'
      + (server ? "" :
        '<div class="mcpf-dan"><label class="mcpf-nhan" for="mfDan">' + ic("clipboard-paste") + esc(window.t("cs.mf_paste_lbl")) + '</label>'
        + '<textarea class="js-input" id="mfDan" rows="3" spellcheck="false" placeholder="' + esc(window.t("cs.mf_paste_ph")) + '"></textarea>'
        + '<div class="mcpf-dan-kq" id="mfDanKq">' + esc(window.t("cs.mf_paste_hint")) + '</div></div>'
        + '<div id="mfKeyKhoi" hidden><label class="mcpf-nhan" for="mfApiKey">' + esc(window.t("cs.mf_api_key")) + '</label>'
        + '<span class="mcpf-gt"><input class="js-input mcpf-v" id="mfApiKey" ' + SECRET_ATTRS + ' placeholder="' + esc(window.t("cs.mf_key_val_ph")) + '">' + eyeBtn + '</span></div>')
      + '<label class="mcpf-nhan" for="mfTen">' + esc(window.t("cs.mf_name")) + '</label>'
      + '<input class="js-input" id="mfTen" placeholder="' + esc(window.t("cs.mf_name_ph")) + '">'
      + (server ? "" : '<details class="mcpf-nc mcpf-nc-all" id="mfNangCao"><summary>' + esc(window.t("cs.mf_adv")) + '</summary>')
      + '<div class="mcpf-nhan">' + esc(window.t("cs.mf_kind")) + '</div>'
      + '<div class="mcpf-kieu" role="tablist">'
      + '<button type="button" data-kieu="url">' + ic("link") + '<span><b>' + esc(window.t("cs.mf_kind_url")) + '</b><small>' + esc(window.t("cs.mf_kind_url_d")) + '</small></span></button>'
      + '<button type="button" data-kieu="stdio">' + ic("terminal") + '<span><b>' + esc(window.t("cs.mf_kind_cmd")) + '</b><small>' + esc(window.t("cs.mf_kind_cmd_d")) + '</small></span></button></div>'
      + '<div id="mfUrlKhoi"><label class="mcpf-nhan" for="mfUrl">' + esc(window.t("cs.mf_url")) + '</label>'
      + '<input class="js-input" id="mfUrl" inputmode="url" spellcheck="false" placeholder="' + esc(window.t("cs.mf_url_ph")) + '">'
      + (server ? '<details class="mcpf-nc"><summary>' + esc(window.t("cs.mf_adv")) + '</summary>' + proto + '</details>' : proto) + '</div>'
      + '<div id="mfCmdKhoi" hidden><label class="mcpf-nhan" for="mfCmd">' + esc(window.t("cs.mf_cmd")) + '</label>'
      + '<input class="js-input" id="mfCmd" spellcheck="false" placeholder="' + esc(window.t("cs.mf_cmd_ph")) + '"></div>'
      + '<div class="mcpf-nhan" id="mfKeyNhan"></div>'
      + '<div class="mcpf-goi-y" id="mfKeyGoiY"></div>'
      + '<div id="mfDongUrl" class="mcpf-ds"></div><div id="mfDongCmd" class="mcpf-ds" hidden></div>'
      + '<button type="button" class="mp-btn mcpf-them" id="mfThemDong">' + ic("plus") + esc(window.t("cs.mf_add_row")) + '</button>'
      + '<datalist id="mcpfGoiY">' + (P ? P.HEADER_GOI_Y : []).map(h => '<option value="' + esc(h) + '">').join("") + '</datalist>'
      + (server ? "" : '</details>')
      + '<div id="mfKq"></div>'
      + '</div>', 0, true);
    m.onclick = null;   // form có ô đang gõ key: bấm trượt ra nền KHÔNG được đóng mất chữ
    const hop = m.querySelector(".mp-box");
    const $ = (s) => m.querySelector(s);
    const chan = pgChan(hop, '<span class="mp-note" id="mfErr"></span>'
      + '<button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button>'
      + '<button class="mp-btn primary" id="mfLuu">' + esc(window.t(server ? "cs.mf_save_test" : "cs.mf_connect")) + '</button>');
    const saveLabelKey = server ? "cs.mf_save_test" : "cs.mf_connect";
    let kieu = "url";
    // Mỗi kiểu một khung dòng riêng, chỉ ẩn/hiện: đổi qua lại giữa URL và Lệnh không mất chữ đã gõ.
    const box = () => $(kieu === "url" ? "#mfDongUrl" : "#mfDongCmd");

    function wireRows(box) {
      box.querySelectorAll(".mcpf-dong").forEach(d => {
        d.querySelector("[data-xoa]").onclick = () => { d.remove(); updateHint(); };
        d.querySelector("[data-eye]").onclick = () => {
          const v = d.querySelector(".mcpf-v"); v.dataset.secret = v.dataset.secret === "shown" ? "" : "shown";
        };
        const k = d.querySelector(".mcpf-k"), v = d.querySelector(".mcpf-v"), n = d.querySelector(".mcpf-nhac");
        const soat = () => {
          const thieu = kieu === "url" && P && P.thieuBearer(k.value, v.value);
          n.hidden = !thieu;
          if (thieu) n.textContent = window.t("cs.mf_bearer_hint");
        };
        k.oninput = soat; v.oninput = soat;
      });
    }
    function drawRows(cap) {
      box().innerHTML = cap.map(x => keyRow(x[0], x[1])).join("");
      wireRows(box());
    }
    function readRows() {
      return Array.from(box().querySelectorAll(".mcpf-dong")).map(d => ({
        k: d.querySelector(".mcpf-k").value.trim(), v: d.querySelector(".mcpf-v").value.trim(),
        daLuu: !!d.querySelector(".mcpf-v").dataset.daluu,
      }));
    }
    function updateHint() {
      const ncc = kieu === "url" && P ? P.nhaCungCap($("#mfUrl").value.trim()) : null;
      // Khoá dịch viết tường minh cho từng nhà: ghép chuỗi động thì test i18n không soát được.
      const HINT_NCC = { composio: "cs.mf_hint_composio" };
      $("#mfKeyGoiY").textContent = ncc && HINT_NCC[ncc.ten] ? window.t(HINT_NCC[ncc.ten], { h: ncc.header })
        : window.t(kieu === "url" ? "cs.mf_hint_header" : "cs.mf_hint_env");
    }
    function datKieu(k) {
      kieu = k;
      m.querySelectorAll("[data-kieu]").forEach(b => b.setAttribute("aria-pressed", b.dataset.kieu === k ? "true" : "false"));
      $("#mfUrlKhoi").hidden = k !== "url";
      $("#mfCmdKhoi").hidden = k !== "stdio";
      $("#mfDongUrl").hidden = k !== "url";
      $("#mfDongCmd").hidden = k !== "stdio";
      if (!box().children.length) drawRows([["", false]]);
      $("#mfKeyNhan").textContent = window.t(k === "url" ? "cs.mf_keys_header" : "cs.mf_keys_env");
      updateHint();
    }
    m.querySelectorAll("[data-kieu]").forEach(b => b.onclick = () => datKieu(b.dataset.kieu));
    $("#mfThemDong").onclick = () => {
      box().insertAdjacentHTML("beforeend", keyRow("", false));
      wireRows(box());
      const ds = box().querySelectorAll(".mcpf-k"); ds[ds.length - 1].focus();
    };
    $("#mfUrl").oninput = () => {
      if (P) $("#mfGiao").value = P.doanTransport($("#mfUrl").value.trim());
      updateHint();
    };

    // Nạp một bản nháp (từ ô Dán hoặc từ kết nối đang sửa) vào form.
    function napNhap(d, daLuuKeys) {
      if (d.name && !$("#mfTen").value.trim()) $("#mfTen").value = d.name;
      const la = d.transport === "stdio" ? "stdio" : "url";
      datKieu(la);
      if (la === "url") { $("#mfUrl").value = d.url || ""; $("#mfGiao").value = d.transport === "sse" ? "sse" : "http"; }
      else $("#mfCmd").value = P ? P.ghepLenh(d.command, d.args) : [d.command].concat(d.args || []).join(" ");
      const bang = la === "url" ? (d.headers || {}) : (d.env || {});
      const cap = Object.keys(bang).map(k => [k, !!(daLuuKeys && daLuuKeys.includes(k))]);
      drawRows(cap.length ? cap : [["", false]]);
      // Giá trị có sẵn trong khối dán (vd key đã nằm trong JSON) thì điền luôn.
      box().querySelectorAll(".mcpf-dong").forEach(r => {
        const k = r.querySelector(".mcpf-k").value;
        if (bang[k]) r.querySelector(".mcpf-v").value = bang[k];
      });
      updateHint();
    }

    if (server) {
      const la = server.transport === "stdio" ? "stdio" : (server.transport || "http");
      napNhap({ name: server.label || server.name, transport: la, url: server.url || "",
        command: server.command || "", args: server.args || [],
        headers: Object.fromEntries((server.header_keys || []).map(k => [k, ""])),
        env: Object.fromEntries((server.env_keys || []).map(k => [k, ""])) },
        (server.header_keys || []).concat(server.env_keys || []));
    } else {
      datKieu("url");
      const dan = $("#mfDan"), kq = $("#mfDanKq");
      const thuDoc = () => {
        const txt = dan.value.trim();
        if (!txt) { kq.className = "mcpf-dan-kq"; kq.textContent = window.t("cs.mf_paste_hint"); return; }
        const d = P ? P.docCauHinh(txt) : null;
        if (!d) { kq.className = "mcpf-dan-kq loi"; kq.textContent = window.t("cs.mf_paste_bad"); return; }
        $("#mfTen").value = "";
        napNhap(d);
        const n = Object.keys(d.transport === "stdio" ? d.env : d.headers).length;
        do_ = null; $("#mfKeyKhoi").hidden = true;
        // A bare link with no key in it: ask the server what it needs instead of showing header rows.
        if (d.transport !== "stdio" && !n && d.url) { doThu(d.url); return; }
        kq.className = "mcpf-dan-kq ok";
        kq.textContent = window.t(d.transport === "stdio" ? "cs.mf_paste_ok_cmd" : "cs.mf_paste_ok_url", { so: n });
        // Còn ô key trống thì mở Nâng cao và đưa con trỏ tới đó: bước duy nhất người dùng còn phải làm.
        const emptyField = Array.from(box().querySelectorAll(".mcpf-v")).find(i => !i.value);
        if (emptyField) { $("#mfNangCao").open = true; emptyField.focus(); }
      };
      // Probe verdict of the pasted link: {kind: open|oauth|key|unknown, name, url}. A new paste drops the old one.
      const doThu = async (url) => {
        const probeTurn = (doThu.n = (doThu.n || 0) + 1);
        kq.className = "mcpf-dan-kq"; kq.textContent = window.t("cs.mf_probing");
        let r;
        try { r = await postJson("/mcp/probe", { url: url }); } catch (e) { r = null; }
        if (probeTurn !== doThu.n) return;
        do_ = Object.assign({ kind: "unknown", name: "" }, r || {}, { url: url });
        if (do_.name && !$("#mfTen").value.trim()) $("#mfTen").value = do_.name;
        const KQ = { open: "cs.mf_probe_open", oauth: "cs.mf_probe_oauth", key: "cs.mf_probe_key", unknown: "cs.mf_probe_unknown" };
        kq.className = "mcpf-dan-kq" + (do_.kind === "unknown" ? "" : " ok");
        kq.textContent = window.t(KQ[do_.kind] || KQ.unknown);
        $("#mfKeyKhoi").hidden = do_.kind !== "key";
        if (do_.kind === "key") $("#mfApiKey").focus();
      };
      m.querySelector("#mfKeyKhoi [data-eye]").onclick = () => {
        const v = $("#mfApiKey"); v.dataset.secret = v.dataset.secret === "shown" ? "" : "shown";
      };
      dan.oninput = () => { clearTimeout(dan._t); dan._t = setTimeout(thuDoc, 250); };
    }

    function showResult(mau, tieu, chu) {
      $("#mfKq").innerHTML = '<div class="pkm-canh ' + mau + '"><div class="pkm-canh-tieu">'
        + ic(mau === "tin" ? "circle-check" : "triangle-alert") + esc(tieu) + '</div>'
        + (chu ? '<div>' + esc(chu) + '</div>' : "") + '</div>';
      $("#mfKq").scrollIntoView({ block: "nearest", behavior: "smooth" });
    }

    // Browser sign-in (MCP OAuth) for the connection being saved; `w` is the tab opened inside the click, or null.
    async function startOAuthSignIn(w) {
      const syncAuth = async () => {
        try {
          const data = await (await fetch("/mcp/list")).json();
          const current = (data.servers || []).find(c => c.id === editId);
          if (current) oauthMode = current.auth === "oauth";
        } catch (e) { /* keep the last known state until the connection can be read */ }
      };
      try {
        const updated = await postJson("/mcp/update", { id: editId, auth: "oauth" });
        if (!updated || updated.ok === false) {
          throw new Error((updated && updated.error) || window.t("cs.cn_error_low"));
        }
        oauthMode = true;
        const r = await postJson("/connect/oauth/start", { id: editId }).then(webSignIn);
        if (!r || r.ok === false) {
          // A failed start may restore header auth, or retain OAuth when a token already
          // exists. Follow the server's resulting state before the user saves again.
          if (r && r.auth) oauthMode = r.auth === "oauth";
          else await syncAuth();
          if (w) w.close();
          showResult("do", window.t("cs.cn_signin_fail"), (r && r.error) || window.t("cs.cn_error_low"));
          return;
        }
        if (w) w.location = r.url; else window.open(r.url, "_blank");
        if (openOauthPaste(el, r)) return;
        showResult("tin", window.t("cs.cn_oauth_after"), "");
        // Quay lại tab này sau khi đăng nhập xong thì tự kiểm tra lại, khỏi bắt bấm Lưu lần nữa.
        window.addEventListener("focus", async () => {
          let t2;
          try { t2 = await postJson("/connect/test", { id: editId }); } catch (e) { t2 = null; }
          if (t2 && t2.ok) {
            showResult("tin", window.t("cs.mf_ok", { so: t2.tools || 0 }), "");
            chan.querySelector("#mfLuu").textContent = window.t("common.close");
            chan.querySelector("#mfLuu").onclick = () => { closeConnModal(); renderConnect(el); };
          }
        }, { once: true });
      } catch (e) {
        await syncAuth();
        if (w) w.close();
        showResult("do", window.t("cs.cn_signin_fail"), String(e));
      }
    }

    const saveBtn = $("#mfLuu"), err = $("#mfErr");
    // The probe verdict drives the Connect button only while the owner left Advanced alone and the link is unchanged.
    const followProbe = () => !server && do_ && !($("#mfNangCao") && $("#mfNangCao").open)
      && kieu === "url" && $("#mfUrl").value.trim() === do_.url;
    saveBtn.onclick = async () => {
      err.textContent = ""; $("#mfKq").innerHTML = "";
      if (!editId && !$("#mfTen").value.trim()) {
        let autoName = (do_ && do_.name) || "";
        if (!autoName && kieu === "url") {
          try { autoName = new URL($("#mfUrl").value.trim()).hostname.replace(/^(www|mcp|api)\./, ""); } catch (_) { /* typed link is checked below */ }
        }
        if (autoName) $("#mfTen").value = autoName;
      }
      const name = $("#mfTen").value.trim();
      if (!name) { err.textContent = window.t("cs.cn_mcp_need_name"); $("#mfTen").focus(); return; }
      if (oauthMode && kieu !== "url") {
        err.textContent = window.t("cs.mf_oauth_origin_locked"); return;
      }
      const body = { name: name, transport: kieu === "url" ? $("#mfGiao").value : "stdio" };
      const filledRows = readRows().filter(x => x.k);
      const bang = {};
      for (const x of filledRows) {
        if (!x.v && !x.daLuu) { err.textContent = window.t("cs.mf_need_val", { k: x.k }); return; }
        bang[x.k] = x.v;   // rỗng + đã lưu = giữ giá trị cũ (server bỏ qua giá trị rỗng)
      }
      if (followProbe() && do_.kind === "key") {
        const apiKey = $("#mfApiKey").value.trim().replace(/^bearer\s+/i, "");
        if (!apiKey) { err.textContent = window.t("cs.mf_need_key"); $("#mfApiKey").focus(); return; }
        bang.Authorization = "Bearer " + apiKey;
      }
      if (kieu === "url") {
        body.url = $("#mfUrl").value.trim();
        if (!/^https?:\/\//i.test(body.url)) { err.textContent = window.t("cs.mf_need_url"); $("#mfUrl").focus(); return; }
        // Existing OAuth credentials must stay on their original server origin.
        if (oauthMode) {
          let sameOrigin = false;
          try {
            const currentEndpoint = new URL(savedEndpointUrl);
            const updatedEndpoint = new URL(body.url);
            sameOrigin = currentEndpoint.origin === updatedEndpoint.origin
              && !updatedEndpoint.username && !updatedEndpoint.password;
          } catch (_) { /* Invalid endpoints are rejected before any update. */ }
          if (!sameOrigin) {
            err.textContent = window.t("cs.mf_oauth_origin_locked");
            $("#mfUrl").focus(); return;
          }
        }
        body.auth = oauthMode ? "oauth" : "header"; body.headers = bang;
        if (editId) body.env = {};
      } else {
        const tok = P ? P.tachLenh($("#mfCmd").value) : $("#mfCmd").value.trim().split(/\s+/).filter(Boolean);
        if (!tok.length) { err.textContent = window.t("cs.mf_need_cmd"); $("#mfCmd").focus(); return; }
        body.command = tok[0]; body.args = tok.slice(1); body.auth = "env"; body.env = bang;
        body.url = "";
        if (editId) body.headers = {};
      }
      // Sign-in server: open the tab NOW, still inside the click with no await before it (a tab opened after an
      // await is blocked as a popup). Every check above has passed, so the tab is never left blank by a typo.
      const signInTab = followProbe() && do_.kind === "oauth" ? (window.open("", "_blank") || "blocked") : null;
      saveBtn.disabled = true; saveBtn.textContent = window.t("settings.saving");
      let r;
      if (editId) { body.id = editId; body.prune = true; r = await postJson("/mcp/update", body); }
      else {
        r = await postJson("/mcp/add", body);
        // Lưu được thì từ đây form là form SỬA của kết nối vừa tạo: bấm Lưu lần nữa sau khi
        // chữa key không được đẻ ra một bản trùng.
        if (r && r.ok && r.id) {
          editId = r.id;
          box().querySelectorAll(".mcpf-v").forEach(i => { if (i.value) { i.dataset.daluu = "1"; } });
        }
      }
      if (!r || !r.ok) {
        if (signInTab && signInTab !== "blocked") signInTab.close();
        saveBtn.disabled = false; saveBtn.textContent = window.t(saveLabelKey);
        err.textContent = (r && r.error) || window.t("app.err_cap"); return;
      }
      savedEndpointUrl = body.url || "";
      if (signInTab) {
        // The probe already saw the 401 and the sign-in metadata: no test, no red "could not connect", straight in.
        saveBtn.disabled = false; saveBtn.textContent = window.t(saveLabelKey);
        await startOAuthSignIn(signInTab === "blocked" ? null : signInTab);
        return;
      }
      saveBtn.textContent = window.t("cs.cn_testing");
      let t;
      try { t = await postJson("/connect/test", { id: editId }); } catch (e) { t = { ok: false, error: String(e) }; }
      try { await postJson("/connect/health/check", { id: editId }); } catch (e) { /* chỉ để đèn đổi màu */ }
      saveBtn.disabled = false; saveBtn.textContent = window.t(saveLabelKey);
      if (t && t.ok) {
        showResult("tin", window.t("cs.mf_ok", { so: t.tools || 0 }), "");
        chan.querySelector("#mfLuu").textContent = window.t("common.close");
        chan.querySelector("#mfLuu").onclick = () => { closeConnModal(); renderConnect(el); };
        return;
      }
      // Server trả 401 = đòi đăng nhập OAuth (chuẩn MCP Authorization, như Claude/ChatGPT tự làm).
      // Form này mặc định auth=header nên trước đây không có đường nào mở trang đăng nhập.
      const canOauth = kieu === "url" && /\b401\b|unauthori[sz]ed/i.test((t && t.error) || "");
      showResult("do", window.t("cs.mf_fail_head"), ((t && t.error) || "") + " "
        + window.t(canOauth ? "cs.mf_oauth_hint" : "cs.mf_fail_tail"));
      if (canOauth) {
        const ob = document.createElement("button");
        ob.type = "button"; ob.className = "mp-btn primary"; ob.style.marginTop = "8px";
        ob.innerHTML = ic("external-link") + esc(window.t("cs.mf_oauth_btn"));
        ob.onclick = async () => {
          // Mở tab NGAY trong cú bấm: mở sau await là trình duyệt chặn popup.
          const w = window.open("", "_blank");
          ob.disabled = true;
          try { await startOAuthSignIn(w); } finally { ob.disabled = false; }
        };
        $("#mfKq .pkm-canh").appendChild(ob);
      }
      chan.querySelector('[data-act="close"]').textContent = window.t("common.close");
      chan.querySelector('[data-act="close"]').onclick = () => { closeConnModal(); renderConnect(el); };
    };
    setTimeout(() => { const f = $("#mfDan") || $("#mfTen"); if (f) f.focus(); }, 50);
  }

  window.JavisConsoleApps = { renderConnect };
})();
