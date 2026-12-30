// ============================================
// JAVIS OS - Settings pages of the console (lazy group "settings")
// The Settings page (tabs General, Voice, Mascot, Usage, Updates), the Mascot page, and the Usage and Updates pages.
// This code lived in console.js until 2026-12-13. It moved here so that opening the app no longer parses it: nap-cham.js
// loads this file when one of these pages is opened, or in the background once the app has started.
// What it shares with console.js comes through window.JavisConsoleKit, set at the end of console.js. Shared state that
// changes (the page generation, the settings copy, the graph switch) is read and written through the kit's functions,
// never copied.
// ============================================
(function () {
  "use strict";
  const K = window.JavisConsoleKit;
  const {
    esc, infoBtn, infoBody, WARN_ICON, OK_ICON, SAVE_ICON, UPD_WAIT_MS, UPD_LONG_MS, AC_TAB_KEY,
    toast, saveSetting, navigateTo, freshSettings, parkQuickSet, recomputeGraph, renderPage, fbrain,
    uiLangChoices, uiLangForServer, _taiLaiKhiSan, _updCause,
  } = K;

  // ============================================
  // Trang Mức dùng (token & chi phí Javis tự đo, có đồ thị 14 ngày)
  // ============================================
  let _uzCss = false;
  function _injectUsageCss() {
    if (_uzCss) return; _uzCss = true;
    const css = `
    .uz-wrap{max-width:840px}
    .uz-cards{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:24px}
    .uz-card{flex:1 1 150px;background:var(--glass);border:1px solid var(--glass-brd);border-radius:12px;padding:14px 16px}
    .uz-card .uz-k{font-size:12px;color:var(--text3);letter-spacing:.3px}
    .uz-card .uz-v{font-size:23px;font-weight:700;color:var(--text);margin-top:4px;font-variant-numeric:tabular-nums}
    .uz-card .uz-sub{font-size:12px;color:var(--text2);margin-top:4px}
    .uz-card.accent .uz-v{color:var(--accent)}
    .uz-sec-h{font-size:12px;color:var(--text3);text-transform:uppercase;letter-spacing:1px;margin:0 0 12px;font-weight:600}
    .uz-chart{display:flex;align-items:flex-end;gap:5px;height:150px;padding:6px 2px 0}
    .uz-bar-col{flex:1 1 0;display:flex;align-items:flex-end;justify-content:center;height:100%;min-width:0;cursor:default}
    .uz-bar{width:64%;max-width:24px;background:linear-gradient(180deg,var(--accent),var(--accent-ink));border-radius:4px 4px 0 0;transition:opacity .15s;min-height:3px}
    .uz-bar.empty{background:rgba(255,255,255,.07)}
    .uz-bar-col:hover .uz-bar{opacity:.75}
    .uz-xlabels{display:flex;gap:5px;border-top:1px solid var(--glass-brd);padding-top:5px;margin-bottom:26px}
    .uz-xl{flex:1 1 0;text-align:center;font-size:9.5px;color:var(--text3);white-space:nowrap;overflow:hidden}
    .uz-tbl{width:100%;border-collapse:collapse;font-size:13.5px}
    .uz-tbl th{text-align:left;color:var(--text3);font-weight:600;font-size:12px;padding:6px 10px;border-bottom:1px solid var(--glass-brd)}
    .uz-tbl td{padding:8px 10px;border-bottom:1px solid var(--surface-2);font-variant-numeric:tabular-nums}
    .uz-tbl td.num{text-align:right;color:var(--link-ink)}
    .uz-tbl .uz-prov{color:var(--text)}
    .uz-tbl .uz-mdl{color:var(--text3);font-size:12px}
    .uz-note{margin-top:20px;font-size:12px;color:var(--text3);line-height:1.55;max-width:640px}`;
    const s = document.createElement("style"); s.textContent = css; document.head.appendChild(s);
  }
  const _uzTok = (n) => { n = +n || 0; if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M"; if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + "k"; return "" + n; };
  const _uzCost = (c) => (+c > 0 ? "$" + (+c).toFixed(+c < 0.01 ? 4 : 2) : "-");
  const _UZ_PROV = { cli: "Claude Code", codex: "ChatGPT", openrouter: "OpenRouter", openai: "OpenAI", "anthropic-api": "Anthropic" };
  const _uzModel = (m) => (m || "").split("/").pop().replace(/^(claude-|gpt-)/, "").slice(0, 26);

  async function renderUsage(el) {
    // Trang Token nâng cấp (usage.js): index log thô Claude+Codex + lọc kỳ/provider + insight.
    // Ủy quyền sang module mới nếu đã nạp; nếu chưa thì rơi về bảng cũ (usage_store 30 ngày).
    // Tab Thống kê trong Cài đặt cũng gọi hàm này mà không đi qua renderPage: tự chờ usage.js (0.417.0).
    if (!window.JavisUsage && window.JavisNapCham) await window.JavisNapCham.cho("usage");
    if (window.JavisUsage && window.JavisUsage.render) { try { return window.JavisUsage.render(el); } catch (e) {} }
    _injectUsageCss();
    el.innerHTML = `<div class="uz-wrap"><div class="cview-placeholder" style="min-height:200px"><div class="ph-ico">${ic("loader", { cls: "ic-xl ic-spin" })}</div><div class="dim">${window.t("cs.uz_loading")}</div></div></div>`;
    let d;
    try { d = await (await fetch("/usage")).json(); }
    catch (e) { el.innerHTML = `<div class="uz-wrap"><div class="cview-placeholder"><div class="ph-ico">${ic("chart-column", { cls: "ic-xl ic-dim" })}</div><div>${window.t("cs.uz_err")}</div></div></div>`; return; }
    const daily = d.daily || [];
    const today = d.today || { items: [], total: { in: 0, out: 0, cost: 0, turns: 0 } };
    const all = d.all_time || { items: [], total: { in: 0, out: 0, cost: 0, turns: 0 } };
    const tt = today.total, at = all.total;

    const orCard = (d.openrouter && d.openrouter.remaining != null)
      ? `<div class="uz-card"><div class="uz-k">${window.t("cs.uz_or_left")}</div><div class="uz-v" style="color:var(--green)">$${(+d.openrouter.remaining).toFixed(2)}</div><div class="uz-sub">${window.t("cs.uz_used")} $${(+(d.openrouter.used || 0)).toFixed(2)}</div></div>` : "";
    const cards = `<div class="uz-cards">
      <div class="uz-card accent"><div class="uz-k">${window.t("cs.uz_today")}</div><div class="uz-v">${_uzTok(tt.in + tt.out)}</div><div class="uz-sub">${_uzTok(tt.in)}↑ ${_uzTok(tt.out)}↓ · ${window.t("cs.uz_turns", { count: tt.turns || 0 })}${tt.cost > 0 ? " · $" + tt.cost.toFixed(2) : ""}</div></div>
      <div class="uz-card"><div class="uz-k">${window.t("cs.uz_total")}</div><div class="uz-v">${_uzTok(at.in + at.out)}</div><div class="uz-sub">${_uzTok(at.in)}↑ ${_uzTok(at.out)}↓${at.cost > 0 ? " · $" + at.cost.toFixed(2) : ""}</div></div>
      ${orCard}
    </div>`;

    const maxv = Math.max(1, ...daily.map(x => x.in + x.out));
    const bars = daily.map(x => {
      const v = x.in + x.out, h = v > 0 ? Math.max(3, Math.round(v / maxv * 100)) : 0;
      const tip = `${x.day}: ${_uzTok(v)} token${x.cost > 0 ? " · $" + x.cost.toFixed(2) : ""} · ${window.t("cs.uz_turns", { count: x.turns || 0 })}`;
      return `<div class="uz-bar-col" title="${esc(tip)}"><div class="uz-bar ${v > 0 ? "" : "empty"}" style="height:${h}%"></div></div>`;
    }).join("");
    const xlabels = daily.map(x => `<div class="uz-xl">${esc(x.day.slice(8))}</div>`).join("");
    const chart = daily.length ? `<div class="uz-sec-h">${window.t("cs.uz_chart_head", { so: daily.length })}</div>
      <div class="uz-chart">${bars}</div><div class="uz-xlabels">${xlabels}</div>` : "";

    const scope = today.items.length ? window.t("cs.uz_scope_today") : window.t("cs.uz_scope_all");
    const items = today.items.length ? today.items : all.items;
    const rows = items.length ? items.map(i => `<tr>
        <td><span class="uz-prov">${esc(_UZ_PROV[i.provider] || i.provider)}</span> <span class="uz-mdl">${esc(_uzModel(i.model))}</span></td>
        <td class="num">${_uzTok(i.in)}</td><td class="num">${_uzTok(i.out)}</td>
        <td class="num">${i.turns || 0}</td><td class="num">${_uzCost(i.cost)}</td></tr>`).join("")
      : `<tr><td colspan="5" style="padding:16px;color:var(--text3)">${window.t("cs.uz_no_turns")}</td></tr>`;
    const table = `<div class="uz-sec-h">${window.t("cs.uz_by_provider", { pv: scope })}${infoBtn()}</div>
      <table class="uz-tbl"><thead><tr><th>${window.t("cs.uz_th_provider")}</th><th style="text-align:right">${window.t("cs.uz_th_in")}</th><th style="text-align:right">${window.t("cs.uz_th_out")}</th><th style="text-align:right">${window.t("cs.uz_th_turns")}</th><th style="text-align:right">${window.t("cs.uz_th_cost")}</th></tr></thead><tbody>${rows}</tbody></table>`;

    el.innerHTML = `<div class="uz-wrap">${cards}${chart}${table}
      ${infoBody(esc(window.t("cs.uz_note")))}
    </div>`;
  }

  // ============================================
  // Trang Cập nhật (Nhật ký phiên bản / changelog)
  // ============================================
  let _clCss = false;
  function _injectChangelogCss() {
    if (_clCss) return; _clCss = true;
    const css = `
    .cl-wrap{max-width:820px;margin:0 auto}
    .upd-card{margin-bottom:24px;padding:18px;border:1px solid rgba(255,107,43,.28);border-radius:16px;background:linear-gradient(135deg,rgba(255,107,43,.08),rgba(124,58,237,.05))}
    .upd-card .gcard-btn{width:auto}
    .upd-title{display:flex;align-items:center;justify-content:space-between;gap:12px}
    .upd-name{font-family:var(--font);font-size:17px;font-weight:700;color:var(--text)}
    .upd-changes{display:none;margin:10px 0;padding:10px 12px;border-left:3px solid var(--accent);background:rgba(120,140,160,.08);border-radius:7px;font-size:13px;line-height:1.55}
    /* Lý do máy này không có nút cập nhật. Có lệnh để copy nên phải cho ngắt dòng và cho bôi
       đen cả cụm - dòng lệnh mà đứt mất một chữ là chạy ra lỗi khó hiểu hơn cả lúc chưa có. */
    .upd-why{margin-top:8px;line-height:1.6;font-size:13.5px}
    /* Cách gỡ khi lệnh trên báo lỗi: cần có mặt, nhưng phải nhạt hơn lệnh chính để mắt đi đúng
       thứ tự - làm trước, chỉ đọc phần này khi vấp. */
    .upd-why-sub{margin-top:8px;padding-top:8px;border-top:1px solid var(--surface-3);
      font-size:12.5px;color:var(--text2)}
    .upd-why code{display:inline-block;margin:3px 0;padding:2px 7px;border-radius:6px;
      background:var(--surface-2);border:1px solid var(--glass-brd);user-select:all;
      overflow-wrap:anywhere;word-break:break-word}
    .upd-progress{display:none;margin-top:10px}
    .upd-rollback{display:none;margin-top:10px;padding:10px;border:1px solid var(--red);border-radius:8px;background:rgba(200,80,80,.08);font-size:13px;line-height:1.6}
    .cl-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:6px}
    .cl-cur{font-size:15px;color:var(--text)}
    .cl-badge{padding:3px 11px;border-radius:20px;font-size:13px;font-weight:600;border:1px solid rgba(255,255,255,.14)}
    .cl-badge.up{background:rgba(120,180,255,.14);border-color:rgba(120,180,255,.5);color:var(--link-ink)}
    .cl-badge.ok{background:rgba(44,122,75,.15);border-color:var(--green);color:var(--green)}
    .cl-note{font-size:14px;color:var(--text3);margin:2px 0 18px}
    .cl-note code{background:var(--surface-2);padding:1px 6px;border-radius:5px}
    .cl-rel{position:relative;padding:0 0 6px 22px;border-left:2px solid rgba(120,180,255,.22);margin-left:6px}
    .cl-rel:last-child{border-left-color:transparent}
    .cl-rel:before{content:"";position:absolute;left:-8px;top:5px;width:12px;height:12px;border-radius:50%;background:var(--panel-solid);border:2px solid rgba(120,180,255,.5)}
    .cl-rel.cur:before{background:var(--green);border-color:var(--green);box-shadow:0 0 0 4px rgba(63,220,134,.14)}
    .cl-rel.new:before{background:var(--link-ink);border-color:var(--link-ink)}
    .cl-rtop{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px}
    .cl-ver{font-size:18px;font-weight:700;color:var(--text)}
    .cl-date{font-size:13px;color:var(--text3)}
    .cl-tag{font-size:12px;padding:2px 9px;border-radius:12px;font-weight:600}
    .cl-tag.cur{background:rgba(63,220,134,.16);color:var(--green)}
    .cl-tag.new{background:rgba(120,180,255,.16);color:var(--link-ink)}
    .cl-sec{margin:0 0 12px}
    .cl-sec h4{margin:8px 0 5px;font-size:14px;color:var(--text3);font-weight:600}
    .cl-sec ul{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:5px}
    .cl-sec li{font-size:14.5px;color:var(--text);line-height:1.5;padding-left:24px;position:relative}
    /* Đoạn mã trong dòng nhật ký thường là đường dẫn dài (07%20-%20Wiki/...). Không cho ngắt
       thì trên điện thoại nó đẩy ngang cả trang, mà trang đọc chữ thì tuyệt đối không được
       cuộn ngang. */
    .cl-sec li code,.upd-changes code{background:var(--surface-2);padding:1px 5px;border-radius:5px;
      font-size:.9em;overflow-wrap:anywhere;word-break:break-word}
    .cl-sec li strong{font-weight:650}
    .cl-sec li:before{position:absolute;left:0;top:0}
    .cl-sec li:before{content:"";display:inline-block;width:1em;height:1em;vertical-align:-.14em;background-color:currentColor;mask-position:center;mask-size:contain;mask-repeat:no-repeat;-webkit-mask-position:center;-webkit-mask-size:contain;-webkit-mask-repeat:no-repeat}
    .cl-sec.feat li:before{mask-image:var(--ic-sparkles);-webkit-mask-image:var(--ic-sparkles)}
    .cl-sec.fix li:before{mask-image:var(--ic-wrench);-webkit-mask-image:var(--ic-wrench)}
    .cl-sec.imp li:before{mask-image:var(--ic-zap);-webkit-mask-image:var(--ic-zap)}
    .cl-sec.sec li:before{mask-image:var(--ic-lock);-webkit-mask-image:var(--ic-lock)}
    .cl-sec.doc li:before{mask-image:var(--ic-book-open);-webkit-mask-image:var(--ic-book-open)}
    .cl-sec.other li:before{mask-image:none;content:"•";width:auto;height:auto;background:none}
    .cl-empty{color:var(--text3);font-size:15px}
    .cl-pager{display:flex;align-items:center;justify-content:center;gap:14px;margin:24px 0 6px;padding-top:16px;border-top:1px solid rgba(255,255,255,.07)}
    .cl-pg{background:var(--surface-2);border:1px solid var(--hairline);color:var(--text);font-size:13.5px;font-weight:600;padding:7px 15px;border-radius:9px;cursor:pointer;transition:background .15s,border-color .15s,color .15s}
    .cl-pg:hover:not(:disabled){background:rgba(120,180,255,.14);border-color:rgba(120,180,255,.45);color:var(--text)}
    .cl-pg:disabled{opacity:.32;cursor:default}
    .cl-pg-info{font-size:13px;color:var(--text3);min-width:130px;text-align:center}`;
    const s = document.createElement("style"); s.textContent = css; document.head.appendChild(s);
  }
  function _clSecClass(title) {
    const t = (title || "").toLowerCase();
    if (t.includes("thêm") || t.includes("mới")) return "feat";
    if (t.includes("sửa") || t.includes("lỗi") || t.includes("fix")) return "fix";
    if (t.includes("cải thiện") || t.includes("improve")) return "imp";
    if (t.includes("bảo mật") || t.includes("security")) return "sec";
    if (t.includes("tài liệu") || t.includes("doc")) return "doc";
    return "other";
  }
  // Phân trang nhật ký: server trả ĐÚNG một trang, trang đã xem thì giữ lại trong bộ nhớ.
  //
  // Vì sao không tải một lần cả danh sách như bản cũ (sửa 2026-09-21, chủ repo báo trang
  // "load khá chậm và có vẻ bị lỗi"): CHANGELOG.md đã lên 680 phiên bản, tức 923 KB JSON cho
  // một trang chỉ vẽ 20 dòng. Tệ hơn, trang gọi /changelog HAI lần nối đuôi - khung trên gọi
  // một lần để khoe "có gì mới", danh sách gọi một lần nữa - nên phải đợi 1,8 MB về mới thấy
  // gì, và trong lúc đó ô danh sách chỉ nằm im ở chữ "Đang tải nhật ký cập nhật...".
  let _clData = null;              // {current, latest, update_available, total}
  const _clPages = new Map();      // offset -> releases[] đã tải
  const _clInflight = new Map();   // offset -> Promise đang bay (gộp hai người gọi cùng lúc)
  const CL_PAGE_SIZE = 20;         // số phiên bản hiển thị mỗi trang

  function _clReset() {
    _clData = null; _clPages.clear(); _clInflight.clear();
  }

  // Một trang nhật ký. Hai chỗ cùng cần trang 0 (khung trên + danh sách) thì chia nhau ĐÚNG
  // một lời gọi mạng, nhờ sổ _clInflight.
  function _clFetchPage(offset, refresh) {
    if (!refresh && _clPages.has(offset)) return Promise.resolve(_clPages.get(offset));
    if (_clInflight.has(offset)) return _clInflight.get(offset);
    const p = (async () => {
      const q = `/changelog?offset=${offset}&limit=${CL_PAGE_SIZE}` + (refresh ? "&refresh=1" : "");
      const r = await fetch(q, { cache: "no-store" });
      const d = await r.json();
      _clData = {
        current: d.current, latest: d.latest, update_available: d.update_available,
        // Server cũ chưa có `total` thì rơi về số bản nó trả (trang này vẫn vẽ được).
        total: (d.total == null ? (d.releases || []).length : d.total),
      };
      const rels = d.releases || [];
      _clPages.set(offset, rels);
      return rels;
    })();
    _clInflight.set(offset, p);
    p.catch(() => {}).then(() => _clInflight.delete(offset));
    return p;
  }

  // CHANGELOG.md là markdown, nhưng trang này in bằng esc() nên người dùng đọc thấy nguyên
  // `**Bấm vào link...**` kèm dấu sao và dấu huyền quanh mỗi tên file. Trên điện thoại thì
  // nặng hẳn: dòng ngắn, dấu nhiều, mắt phải tự lọc (chủ repo báo 2026-08-12).
  //
  // KHÔNG dùng mdToHtml: hàm đó là bộ dựng khối, nó bọc <p>, và tệ hơn là biến mọi đường dẫn
  // trông giống file trong vault thành link bấm mở - ở đây `dashboard/console.js` chỉ là tên
  // file được nhắc tới, bấm vào chỉ tổ 404.
  //
  // esc() chạy TRƯỚC rồi mới dựng thẻ, nên dù CHANGELOG.md có chứa HTML cũng không có đường
  // nào chèn vào trang. Một lượt quét với hai luật thay vì hai lượt: dấu sao nằm TRONG một
  // đoạn mã bị nhánh code nuốt trước nên còn nguyên là dấu sao, khỏi cần chỗ giữ tạm.
  function _clInline(s) {
    return esc(String(s == null ? "" : s)).replace(
      /`([^`]+)`|\*\*([^*]+)\*\*/g,
      (_m, ma, dam) => ma != null ? "<code>" + ma + "</code>" : "<strong>" + dam + "</strong>");
  }
  function _clRelHtml(rel) {
    const cls = rel.is_current ? "cur" : (rel.installed ? "" : "new");
    const tag = rel.is_current ? `<span class="cl-tag cur">${window.t("cs.cl_current")}</span>`
      : (!rel.installed ? `<span class="cl-tag new">${window.t("cs.cl_new")}</span>` : "");
    const secs = (rel.sections || []).map(s => {
      const items = (s.items || []).map(it => `<li>${_clInline(it)}</li>`).join("");
      return `<div class="cl-sec ${_clSecClass(s.title)}"><h4>${esc(s.title)}</h4><ul>${items}</ul></div>`;
    }).join("");
    return `<div class="cl-rel ${cls}">
      <div class="cl-rtop"><span class="cl-ver">v${esc(rel.version)}</span>${rel.date ? `<span class="cl-date">${esc(rel.date)}</span>` : ""}${tag}</div>
      ${secs || `<div class="cl-empty">${window.t("cs.cl_no_detail")}</div>`}
    </div>`;
  }

  async function _clRenderPage(el, page) {
    const total0 = _clData ? _clData.total : 0;
    const pages0 = Math.max(1, Math.ceil((total0 || 1) / CL_PAGE_SIZE));
    const want = Math.min(Math.max(0, page | 0), pages0 - 1);
    const offset = want * CL_PAGE_SIZE;
    if (!_clPages.has(offset)) {
      // Trang chưa tải: hiện chữ chờ rồi mới đi lấy, đừng để ô trống không nói gì.
      el.innerHTML = `<div class="cl-note">${window.t("cs.cl_loading")}</div>`;
      try { await _clFetchPage(offset); }
      catch (e) { el.innerHTML = `<div class="cl-empty">${window.t("cs.cl_load_err")}</div>`; return; }
    }
    _clDrawPage(el, want);
  }

  function _clDrawPage(el, page) {
    const d = _clData; if (!d) return;
    const cur = d.current || "?";
    const upBadge = d.update_available
      ? `<span class="cl-badge up">${window.t("cs.cl_badge_new", { ver: esc(d.latest) })}</span>`
      : `<span class="cl-badge ok">${window.t("cs.cl_badge_ok")}</span>`;
    const upNote = d.update_available
      ? `<div class="cl-note">${window.t("cs.cl_upnote_a")} <b>Redeploy</b> ${window.t("cs.cl_upnote_b")} <code>docker compose up -d --pull always</code>.</div>`
      : "";
    const total = d.total || 0;
    const pages = Math.max(1, Math.ceil(total / CL_PAGE_SIZE));
    page = Math.min(Math.max(0, page | 0), pages - 1);
    const slice = _clPages.get(page * CL_PAGE_SIZE) || [];
    const timeline = slice.length
      ? slice.map(_clRelHtml).join("")
      : `<div class="cl-empty">${window.t("cs.cl_empty_a")} <code>CHANGELOG.md</code> ${window.t("cs.cl_empty_b")}</div>`;
    const pager = pages > 1 ? `<div class="cl-pager">
      <button class="cl-pg" data-clpage="${page - 1}"${page === 0 ? " disabled" : ""}>‹ ${window.t("cs.cl_newer")}</button>
      <span class="cl-pg-info">${window.t("cs.cl_pg_info", { trang: page + 1, tong: pages, so: total })}</span>
      <button class="cl-pg" data-clpage="${page + 1}"${page >= pages - 1 ? " disabled" : ""}>${window.t("cs.cl_older")} ›</button>
    </div>` : "";
    el.innerHTML = `<div class="cl-wrap">
      <div class="cl-head"><span class="cl-cur">${window.t("cs.cl_installed")} <b>v${esc(cur)}</b></span>${upBadge}</div>
      ${upNote}
      ${timeline}
      ${pager}
    </div>`;
    el.querySelectorAll(".cl-pg[data-clpage]").forEach(b => {
      if (b.disabled) return;
      b.onclick = async () => {
        await _clRenderPage(el, parseInt(b.dataset.clpage, 10) || 0);
        let n = el; while (n && n.scrollHeight <= n.clientHeight + 1) n = n.parentElement;
        if (n) n.scrollTop = 0;   // đổi trang → cuộn lên đầu cho dễ đọc
      };
    });
  }

  async function renderLogs(el) {
    _injectChangelogCss();
    // Mở lại trang là nạp lại: tab để mở qua đêm mà vẫn thấy danh sách của hôm qua thì vô
    // duyên. Rẻ, vì server đã cache sẵn và mỗi trang chỉ còn ~30 KB.
    _clReset();
    const myGen = K.renderGen();
    el.innerHTML = `<div class="cl-wrap">
      <section class="upd-card" aria-label="${window.t("cs.upd_aria")}">
        <div class="upd-title"><span class="upd-name">Javis OS</span><span class="gcard-tag" id="updVerTag">…</span></div>
        <div class="gcard-meta" id="updVerMeta">${window.t("cs.upd_checking")}</div>
        <div class="upd-changes" id="updVerChangelog"></div>
        <div class="js-actions">
          <button class="gcard-btn ghost" id="updVerCheck">${window.t("qs.recheck")}</button>
          <button class="gcard-btn" id="updVerUpdate" style="display:none">${ic("upload-cloud")} ${window.t("cs.upd_now")}</button>
        </div>
        <div class="upd-progress" id="updVerProgress"></div>
        <div class="gcard-meta" id="updVerStatus"></div>
        <div class="upd-rollback" id="updVerRollback"></div>
        ${window.JavisStar ? window.JavisStar.theUngHo() : ""}
      </section>
      <div id="clTimeline"><div class="cl-note">${window.t("cs.cl_loading")}</div></div>
    </div>`;
    // Thẻ "Ủng hộ Javis" (star-nudge.js): ai muốn tặng sao lúc nào cũng tìm được ở đây.
    const _snGo = el.querySelector(".sn-ho .sn-go");
    if (_snGo) _snGo.onclick = () => window.JavisStar.open();
    // Nút "Kiểm tra lại" PHẢI làm mới cả danh sách bên dưới, không chỉ khung trên.
    wireUpdateManager(el, napTimeline);
    await napTimeline();

    async function napTimeline() {
    try {
      // cache: "no-store" nằm trong _clFetchPage - KHÔNG phải đề phòng suông. Mọi lời gọi khác
      // ở trang này đều đã no-store; riêng dòng nạp danh sách phiên bản thì quên, nên nó là chỗ
      // duy nhất có thể ăn bản cũ trong bộ nhớ đệm trình duyệt. Triệu chứng đúng như chủ repo
      // báo (2026-08-12): khung trên báo có bản mới, mà danh sách bên dưới không thấy bản đó đâu.
      await _clFetchPage(0);
    } catch (e) {
      if (myGen !== K.renderGen()) return;
      const timeline = el.querySelector("#clTimeline");
      if (timeline) timeline.innerHTML = `<div class="cl-empty">${window.t("cs.cl_load_err")}</div>`;
      return;
    }
    if (myGen !== K.renderGen()) return;   // đã đổi trang trong lúc chờ
    const timeline = el.querySelector("#clTimeline");
    if (timeline) await _clRenderPage(timeline, 0);
    }
  }

  const UPDATE_STEPS = [
    ["preparing", "cs.upd_step_prepare"], ["pulling", "cs.upd_step_pull"], ["installing", "cs.upd_step_install"],
    ["restarting", "cs.upd_step_restart"], ["health_check", "cs.upd_step_health"], ["done", "cs.upd_step_done"],
  ];
  // mode "native" chạy trên cả Linux lẫn Mac - nhãn lấy theo platform server báo về
  const updateModeLabel = (j) => j.mode === "docker" ? "Docker / VPS"
    : j.mode === "windows" ? "Windows"
    : (j.platform === "mac" ? "macOS" : "Linux");

  // Vì sao máy này không có nút "Cập nhật ngay". Chủ repo báo (2026-08-12): "một số máy VPS
  // không có nút update, anh không hiểu vì sao", rồi báo lại (2026-09-08) với các bản cài
  // Hostinger mới. Lần sau là lần quyết định: từ 0.55.56 Watchtower ĐI KÈM SẴN trong compose,
  // nên máy nào rơi vào đây gần như chắc chắn đang chạy bằng một file compose CŨ.
  //
  // Vì vậy câu chữ dưới đây nói ra ĐÚNG MỘT việc cần làm - lấy compose mới rồi dựng lại - chứ
  // không còn dạy cách bật thêm một service. Lệnh bật riêng vẫn giữ, làm đường lui cho ai chưa
  // muốn đổi file, nhưng nó không còn là câu trả lời chính.
  function _updWhyNoButton(maLyDo) {
    if (maLyDo === "watchtower_off") {
      // Short reason stays visible; the how-to folds into the (i) block (0.214.0).
      return window.t("cs.upd_wt_a") + " <b>" + window.t("cs.upd_wt_b") + "</b>" + infoBtn() + infoBody(window.t("cs.upd_wt_c")
        + "<br><code>curl -fsSLO https://git.javisos.com/javis-os/raw/docker-compose.yml</code>"
        + "<br><code>docker compose up -d --pull always</code><br>"
        + window.t("cs.upd_wt_d")
        + "<br><code>docker compose --profile update up -d</code><br>"
        + window.t("cs.upd_wt_e")
        + " <code>docker compose up -d --pull always</code>."
        // Chủ repo gõ lệnh trên rồi lãnh "no configuration file provided: not found" - đứng sai
        // thư mục, vì tên thư mục tuỳ lúc clone (javis hay javis-os). Câu "ở thư mục chứa file
        // compose" đúng nhưng vô dụng khi người ta KHÔNG BIẾT nó nằm đâu. Docker biết, nên hỏi nó.
        + "<div class=\"upd-why-sub\">" + window.t("cs.upd_wt_f") + " <code>no configuration file provided: not found</code> "
        + window.t("cs.upd_wt_g") + "<br>"
        + "<code>docker ps --format '{{.Names}}\\t{{.Label \"com.docker.compose.project.working_dir\"}}'</code>"
        + "</div>");
    }
    if (maLyDo === "no_token") {
      return window.t("cs.upd_nt_a") + " <b>" + window.t("cs.upd_nt_b") + "</b>" + infoBtn()
        + infoBody(window.t("cs.upd_nt_c") + " <b>Redeploy</b> " + window.t("cs.upd_nt_d")
        + " <code>docker compose up -d --pull always</code>.");
    }
    // Rơi vào đây là mode lạ hoặc server cũ chưa trả mã lý do - giữ nguyên câu cũ, đừng đoán bừa.
    return "↻ " + window.t("cs.upd_fb_a") + " <b>Redeploy</b>" + window.t("cs.upd_fb_b")
      + " <code>docker compose up -d --pull always</code>.";
  }

  function wireUpdateManager(root, napLai) {
    const q = (id) => root.querySelector("#" + id);
    const progress = (phase, extra) => {
      const box = q("updVerProgress"); if (!box) return;
      box.style.display = "";
      const normalized = phase === "rolling_back" ? "health_check" : phase;
      let at = UPDATE_STEPS.findIndex(x => x[0] === normalized); if (at < 0) at = 0;
      box.innerHTML = `<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px">${
        UPDATE_STEPS.map((s, i) => `<span style="${i === at ? "font-weight:600" : "opacity:.7"}">${i < at ? OK_ICON : (i === at ? ic("loader", { cls: "ic-spin" }) : ic("circle", { cls: "ic-dim" }))} ${esc(window.t(s[1]))}</span>`).join('<span style="opacity:.4"> → </span>')
      }</div>${phase === "rolling_back" ? `<div style="margin-top:6px;color:var(--red)">↩ ${window.t("cs.upd_rolling")}</div>` : ""}${extra ? `<div style="margin-top:6px;opacity:.85">${esc(extra)}</div>` : ""}`;
    };
    const loadChanges = async () => {
      const box = q("updVerChangelog"); if (!box) return;
      // Dùng CHUNG trang 0 với danh sách bên dưới: hai chỗ cùng cần đúng những bản mới nhất,
      // nên gọi mạng hai lần là trả tiền hai lần cho một câu trả lời.
      let rels = []; try { rels = await _clFetchPage(0); } catch (e) { return; }
      const fresh = rels.filter(r => !r.installed).slice(0, 2);
      if (!fresh.length) { box.style.display = "none"; return; }
      box.style.display = "";
      box.innerHTML = "<b>" + window.t("cs.upd_whatsnew") + "</b>" + fresh.map(r => {
        const items = (r.sections || []).flatMap(s => s.items || []).slice(0, 3);
        return `<div style="margin-top:5px">v${esc(r.version)}${r.date ? " · " + esc(r.date) : ""}</div><ul style="margin:2px 0 0 16px;padding:0">${items.map(it => `<li>${_clInline(it)}</li>`).join("")}</ul>`;
      }).join("");
    };
    const loadVersion = async () => {
      const tag = q("updVerTag"), meta = q("updVerMeta"), update = q("updVerUpdate"), changes = q("updVerChangelog");
      if (!tag || !meta || !update) return;
      meta.textContent = window.t("cs.upd_checking");
      let j = {}; try { j = await (await fetch("/version", { cache: "no-store" })).json(); }
      catch (e) { meta.innerHTML = WARN_ICON + " " + window.t("cs.upd_check_err"); return; }
      tag.textContent = "v" + (j.current || "?");
      root.dataset.currentVersion = j.current || "";
      root.dataset.previousVersion = j.previous_version || "";
      root.dataset.updateMode = j.mode || "";
      if (changes) { changes.style.display = "none"; changes.innerHTML = ""; }
      const mode = updateModeLabel(j) || j.mode || "";
      if (j.update_available) {
        const base = `🆕 ${window.t("cs.upd_have_new")} <b>v${esc(j.latest)}</b> ${window.t("cs.upd_running", { ver: esc(j.current) })} · ${esc(mode)}`;
        if (j.can_self_update) { meta.innerHTML = base; update.style.display = ""; }
        else {
          meta.innerHTML = base + '<div class="upd-why">' + _updWhyNoButton(j.self_update_off) + "</div>";
          update.style.display = "none";
        }
        loadChanges();
      } else {
        meta.innerHTML = j.latest ? `${OK_ICON} ${window.t("cs.upd_latest", { ver: esc(j.current) })} · ${esc(mode)}` : `v${esc(j.current)} · ${esc(mode)}${j.error ? " · " + window.t("cs.upd_nocompare") : ""}`;
        update.style.display = "none";
      }
    };
    // Trước bản này nút chỉ gọi loadVersion, tức chỉ vẽ lại KHUNG TRÊN. Danh sách phiên bản
    // bên dưới chỉ được nạp ĐÚNG MỘT LẦN lúc mở trang, nên bấm "Kiểm tra lại" bao nhiêu lần
    // cũng không thấy bản mới hiện ra - phải rời trang rồi quay lại, hoặc F5. Chủ repo báo
    // đúng triệu chứng đó (2026-08-12): "trên bản update anh chưa thấy bản 28".
    const check = q("updVerCheck");
    if (check) check.onclick = async () => {
      // Empty the page cache, THEN fetch page 0 with refresh=1, which makes the server ask the release address now
      // (2026-12-22; before that a press within ten minutes of any earlier check asked nothing). This must come
      // BEFORE loadVersion, or loadChanges puts the old page back in the cache and the button shows the same again.
      _clReset();
      try { await _clFetchPage(0, true); } catch (e) {}
      await loadVersion();
      if (typeof napLai === "function") await napLai();
    };
    const update = q("updVerUpdate");
    if (update) update.onclick = async () => {
      if (!confirm(window.t("cs.upd_confirm"))) return;
      const status = q("updVerStatus"), rollback = q("updVerRollback");
      const oldCur = root.dataset.currentVersion || "";
      update.disabled = true; if (rollback) { rollback.style.display = "none"; rollback.innerHTML = ""; }
      progress("preparing", window.t("cs.upd_preparing")); status.textContent = "";
      let resp; try { resp = await (await fetch("/update", { method: "POST" })).json(); }
      catch (e) { resp = { ok: true }; }
      // C2: a pack or plugin the new version cannot run. The owner decides: update anyway, or wait.
      if (resp && resp.packs_conflict && confirm(resp.error + "\n\n" + window.t("cs.upd_packs_anyway"))) {
        try { resp = await (await fetch("/update", { method: "POST", headers: { "Content-Type": "application/json" },
                                                     body: JSON.stringify({ accept_packs: true }) })).json(); }
        catch (e) { resp = { ok: true }; }
      }
      if (resp && resp.ok === false) {
        update.disabled = false; q("updVerProgress").style.display = "none";
        status.innerHTML = WARN_ICON + " " + esc(resp.error || window.t("cs.upd_failed")) + (resp.manual ? " " + window.t("cs.upd_run") + " <code>" + esc(resp.manual) + "</code>" : "");
        return;
      }
      status.innerHTML = ic("loader", { cls: "ic-spin" }) + " " + window.t("cs.upd_running_now");
      window.__javisUpdating = true;
      const t0 = Date.now();
      let longNote = false;
      const poll = setInterval(async () => {
        const waited = Date.now() - t0;
        if (waited >= UPD_LONG_MS && !longNote) {
          longNote = true;
          status.innerHTML = ic("loader", { cls: "ic-spin" }) + " " + window.t("cs.upd_pulling_long");
        }
        let state = null; try { state = await (await fetch("/update/status", { cache: "no-store" })).json(); } catch (e) {}
        if (state && state.state && state.state.phase) {
          const phase = state.state.phase, result = state.state.result;
          const stash = state.state.stashed ? ic("package") + " " + window.t("cs.upd_stashed") : "";
          progress(phase, stash);
          if (result === "success") { clearInterval(poll); status.innerHTML = OK_ICON + " " + window.t("cs.upd_done_reload"); setTimeout(_taiLaiKhiSan, 1500); return; }
          if (result === "rolled_back") { clearInterval(poll); window.__javisUpdating = false; status.innerHTML = "↩ " + window.t("cs.upd_rb_a") + " <b>" + window.t("cs.upd_rb_b") + "</b>." + _updCause(state.state); update.disabled = false; return; }
          if (["pull_failed", "rollback_failed", "error"].includes(result)) {
            clearInterval(poll); window.__javisUpdating = false; q("updVerProgress").style.display = "none";
            // Docker writes no update.log: its error text names the logs to read instead.
            const seeLog = root.dataset.updateMode === "docker" ? "" : " " + window.t("cs.upd_see") + " <code>update.log</code>.";
            status.innerHTML = WARN_ICON + " " + esc(state.state.error || window.t("cs.upd_err")) + seeLog; update.disabled = false; return;
          }
        }
        try {
          const v = await (await fetch("/version", { cache: "no-store" })).json();
          const docker = root.dataset.updateMode === "docker";
          if ((docker || !(state && state.state && state.state.phase)) && v.update_available === false && v.current && v.current !== oldCur) {
            clearInterval(poll); status.innerHTML = OK_ICON + " " + window.t("cs.upd_done_reload"); setTimeout(_taiLaiKhiSan, 1500); return;
          }
        } catch (e) {}
        if (waited >= UPD_WAIT_MS) {
          clearInterval(poll); window.__javisUpdating = false;
          status.innerHTML = WARN_ICON + " " + window.t("cs.upd_timeout");
          if (rollback && root.dataset.updateMode === "docker") {
            const prev = root.dataset.previousVersion || "";
            rollback.style.display = "";
            rollback.innerHTML = "<b>" + window.t("cs.upd_rb_docker") + "</b><br><code>docker compose pull && docker compose up -d</code>" + (prev ? `<br>${window.t("cs.upd_pin_a")} <code>git.javisos.com/javis-os:${esc(prev)}</code> ${window.t("cs.upd_pin_b")}` : "");
          }
          update.disabled = false;
        }
      }, 3000);
    };
    loadVersion();
  }

  // ---- Trang Cài đặt: nhúng #quickSet + bộ chọn nhà cung cấp giọng đọc ----
  // Dòng trạng thái 2FA trong khối "Tài khoản đăng nhập" cũ (#quickSet, index.html).
  //
  // Vì sao cần: Javis có HAI bề mặt cài đặt tài khoản - trang Tài khoản (đủ thứ, gồm cả 2FA)
  // và khối cũ này nhúng trong trang Cài đặt (chỉ đổi mật khẩu). Ai mở Cài đặt trước sẽ thấy
  // một khối tài khoản không nhắc gì tới 2FA và kết luận Javis không có, rồi thôi.
  //
  // Đây CHỈ là trạng thái + lối đi. Nút bấm mang data-settings-go="account" nên nó dùng chung
  // đúng đường chuyển trang với mấy nút còn lại, không tự gọi navigateTo.
  async function renderTfaRow() {
    const row = document.getElementById("setTfaRow");
    if (!row) return;                     // index.html bản cũ (cache) → bỏ qua, không làm sập trang
    let a = {};
    try { a = await (await fetch("/auth/status")).json(); } catch (e) { row.hidden = true; return; }
    // Chưa đặt mật khẩu thì chưa có gì để chồng lớp thứ hai lên. Nói thẳng thứ tự phải làm,
    // thay vì hiện một nút bấm vào rồi mới biết là chưa tới lượt.
    if (a.needs_setup) {
      row.hidden = false;
      row.innerHTML = `${ic("shield")} ${esc(window.t("cs.ac_2fa_head"))}: <b>${esc(window.t("cs.tfa_row_needpw_a"))}</b> ${esc(window.t("cs.tfa_row_needpw_b"))}`;
      return;
    }
    const con = Number(a.totp_recovery_left || 0);
    row.hidden = false;
    // totp_broken đứng TRƯỚC: khoá hỏng mà hiện "chưa bật" là chủ tưởng cập nhật đè mất
    // 2FA, trong khi thật ra cổng đang đòi mã khôi phục (vụ 16/08).
    row.innerHTML = a.totp_broken
      ? `${ic("shield")} ${esc(window.t("cs.ac_2fa_head"))}: <b class="tfa-low">${esc(window.t("cs.tfa_row_broken"))}</b>`
        + ` ${esc(window.t("cs.tfa_row_broken_b"))}`
        + ` <button class="s-btn" data-settings-go="account" data-ac-open="security">${esc(window.t("cs.tfa_row_fix"))}</button>`
      : a.totp_enabled
      ? `${ic("shield")} ${esc(window.t("cs.ac_2fa_head"))}: <b class="tfa-on">${esc(window.t("cs.tfa_row_on"))}</b>`
        + ` · ${esc(window.t("cs.tfa_row_left", { so: con }))}`
        + (con <= 2 ? ` <b class="tfa-low">${esc(window.t("cs.tfa_row_low"))}</b>` : "")
        + ` <button class="s-btn-ghost" data-settings-go="account" data-ac-open="security">${esc(window.t("cs.tfa_row_manage"))}</button>`
      : `${ic("shield")} ${esc(window.t("cs.ac_2fa_head"))}: <b class="tfa-off">${esc(window.t("cs.tfa_row_off"))}</b>`
        + ` ${esc(window.t("cs.tfa_off_note2"))}`
        + ` <button class="s-btn" data-settings-go="account" data-ac-open="security">${esc(window.t("cs.tfa_row_enable"))}</button>`;
  }

  // ---- Thẻ GIỌNG NÓI (0.65.19, docs/dev/2026-10-voice-call-spec.md mục 5) ----
  // Ba ô: dòng "Đang dùng", Giọng Javis (danh sách đổi theo đường gọi), Tập trung. Nâng cao: Đường
  // gọi, Tốc độ đọc, ElevenLabs. MỌI Ô TỰ LƯU khi đổi, không còn nút Lưu. Khung là node tĩnh trong
  // index.html (#voiceCard); hàm này chỉ đổ lựa chọn và nối tay bắt, nên gọi lại bao nhiêu lần
  // cũng được (mỗi lần mở tab Giọng nói, mỗi lần đổi đường gọi).
  // Đọc /voice/options?brains=0: bỏ danh sách bộ não giọng (máy tự chọn) nên không phải chờ
  // `agy models`, có khi tới 30 giây.
  const OPENAI_TTS_VOICES = ["alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse"];
  const LIVE_API_NAMES = { gemini: "Gemini", openai: "OpenAI", "gpt-live": "GPT-Live" };
  // Mã lý do -> khoá i18n viết ĐỦ (test_i18n quét khoá tĩnh, không đọc được khoá ghép chuỗi).
  const CALL_REASON = {
    auto_api: "settings.vc_reason_auto_api", auto_basic: "settings.vc_reason_auto_basic",
    chosen_unavailable: "settings.vc_reason_chosen_unavailable",
  };
  const CHATGPT_DETAIL = {
    no_cli: "settings.vc_detail_no_cli", no_login: "settings.vc_detail_no_login", old_cli: "settings.vc_detail_old_cli",
    quota: "settings.vc_detail_quota", refused: "settings.vc_detail_refused", locked: "settings.vc_detail_locked",
  };

  async function renderVoiceCard() {
    const gen = K.renderGen();
    const $ = (id) => document.getElementById(id);
    if (!$("voiceCard")) return;
    // Mic and speaker lists (audio-devices.js): names appear once the mic is allowed, so read them again here.
    try { if (window.JavisAudioDevices) window.JavisAudioDevices.refresh(); } catch (e) {}
    let o = null;
    try { o = await (await fetch("/voice/options?brains=0", { cache: "no-store" })).json(); } catch (e) { o = null; }
    if (gen !== K.renderGen()) return;
    if (!o || !o.ok) { $("vcNow").textContent = t("settings.v2_load_fail"); return; }
    const call = o.call || {}, tts = o.tts || {}, v = o.voice || {};
    const opt = (val, label, cur) => `<option value="${esc(val)}"${val === cur ? " selected" : ""}>${esc(label)}</option>`;

    // Dòng "Đang dùng": tên đường gọi, bộ não trả lời nhanh khi ở đường Cơ bản, và lý do khi
    // máy đang ở đường dự phòng (chưa nối ChatGPT, Codex cũ, thiếu key...).
    const engineName = call.engine === "chatgpt" ? "ChatGPT Live"
      : call.engine === "api" ? t("call.engine_api", { provider: LIVE_API_NAMES[call.live_provider] || "API" })
      : t("call.engine_basic");
    // 0.298.0: the engine line moved into "what you will hear" (refreshHearing below); the why stays as a dim line.
    const parts = [];
    if (call.engine === "basic" && o.voice_brain && o.voice_brain.id) parts.push(t("settings.vc_now_brain", { brain: o.voice_brain.label }));
    if (CALL_REASON[call.reason]) parts.push(t(CALL_REASON[call.reason]));
    if (call.engine !== "chatgpt" && ["auto", "chatgpt"].includes(call.setting || "auto") && CHATGPT_DETAIL[call.detail]) parts.push(t(CHATGPT_DETAIL[call.detail]));
    const nowExtra = parts.join(" ");

    const saveVoice = async (data) => {
      const st = $("vcStatus");
      st.textContent = t("settings.saving");
      const r = await saveSetting("voice", data);
      st.textContent = r && r.ok ? t("settings.vc_saved") : t("settings.save_failed");
      K.setSettings(null);
      try { if (window.JavisVoiceMode) window.JavisVoiceMode.refresh(); } catch (e) {}
      return r;
    };

    // Giọng Javis: mỗi đường gọi một bộ giọng.
    const sel = $("vcVoice"), tryBtn = $("vcTry");
    const edgeSel = $("voiceSel");
    const basic = call.engine === "basic";
    const VC = window.JavisVoiceCatalog || { gioiCua: () => "n", tenDep: (x) => x, nhomTheoGioi: (d) => ({ f: [], m: [], n: d || [] }),
                                             lechGioi: () => null, giongCungGioi: () => "" };
    const tenGioi = (g) => g === "f" ? t("settings.vc_g_f") : g === "m" ? t("settings.vc_g_m") : "";
    // "Juniper · Nữ": the live voices are bare names, so the gender word is what tells them apart (0.298.0).
    const voiceLabel = (x) => VC.tenDep(x) + (tenGioi(VC.gioiCua(x)) ? " · " + tenGioi(VC.gioiCua(x)) : "");
    const byGender = (ds, cur, val = (x) => x) => {
      const g = VC.nhomTheoGioi(ds);
      const optGroup = (k, label) => g[k].length
        ? `<optgroup label="${esc(label)}">${g[k].map(x => opt(val(x), voiceLabel(x), cur)).join("")}</optgroup>` : "";
      return optGroup("f", t("settings.vc_grp_f")) + optGroup("m", t("settings.vc_grp_m")) + optGroup("n", t("settings.vc_grp_other"));
    };
    // Reading voice (Edge, OpenAI, ElevenLabs): reads chat answers and voice notes, and is the call
    // voice on the Basic path. 0.255.0: on ChatGPT Live / Live over an API the list above holds the
    // live voices, so the reading voice gets its own row (#vcReadVoice) instead of disappearing.
    const readSel = basic ? sel : $("vcReadVoice");
    // 0.298.0: the Edge voice saved on the server first; this browser's copy only when there is none.
    const edgeNow = tts.edge_voice || (edgeSel ? edgeSel.value : "");
    const basicVoice = tts.provider === "openai" ? "openai:" + (tts.openai_voice || "alloy")
      : tts.provider === "elevenlabs" ? "elevenlabs" : "edge:" + edgeNow;
    const basicList = () => {
      const edgeOpts = edgeSel ? Array.from(edgeSel.options).map(x => opt("edge:" + x.value, x.textContent, basicVoice)).join("") : "";
      const oaOn = tts.openai_key_set || tts.provider === "openai";
      return `<optgroup label="${esc(t("settings.vc_group_edge"))}">${edgeOpts}</optgroup>`
        + (oaOn ? `<optgroup label="OpenAI">${OPENAI_TTS_VOICES.map(x => opt("openai:" + x, voiceLabel(x), basicVoice)).join("")}</optgroup>` : "")
        + `<optgroup label="ElevenLabs">${opt("elevenlabs", t("settings.vc_eleven_opt"), basicVoice)}</optgroup>`;
    };
    let liveVoices = [];
    if (call.engine === "chatgpt") {
      const p = (o.live_providers || []).find(x => x.id === "chatgpt") || {};
      liveVoices = p.voices || [];
      sel.innerHTML = byGender(liveVoices, o.chatgpt_voice || p.default_voice);
    } else if (call.engine === "api") {
      const p = (o.live_providers || []).find(x => x.id === call.live_provider) || {};
      liveVoices = p.voices || [];
      const cur = liveVoices.includes(v.live_voice) ? v.live_voice : (p.default_voice || liveVoices[0] || "");
      sel.innerHTML = byGender(liveVoices, cur);
    }
    // Đường Cơ bản: giọng Edge (miễn phí), giọng OpenAI khi đã có key ở trang Models, và giọng
    // ElevenLabs riêng. Chọn giọng là chọn luôn nhà cung cấp.
    readSel.innerHTML = basicList();
    $("vcReadRow").hidden = basic;
    // The first row says what it is for: one voice for everything on Basic, the call's own voice otherwise.
    $("vcVoiceLbl").textContent = basic ? t("settings.vc_voice") : t("settings.vc_voice_call");
    $("vcVoiceSub").textContent = basic ? t("settings.vc_voice_sub_basic") : t("settings.vc_voice_sub_live", { engine: engineName });
    tryBtn.hidden = call.engine === "api";   // giọng của Live qua API không có mẫu thu sẵn
    $("vcVoiceNote").hidden = !(basic && readSel.value.startsWith("edge:"));
    $("vcRateRow").hidden = !basic;          // tốc độ đọc chỉ áp cho giọng đọc của đường Cơ bản
    $("vcOpenaiNote").hidden = !!tts.openai_key_set;
    $("vcEleven").hidden = readSel.value !== "elevenlabs";
    $("vcElKeySet").hidden = !tts.elevenlabs_key_set;
    $("vcElVoice").value = tts.elevenlabs_voice || "";

    // Lines that say what you will hear, and a warning when the call and the reading voice are not the same
    // gender, with a one-click fix that picks a call voice of the reading voice's gender.
    const pickedText = (s) => { const o2 = Array.from(s.options || []).find(x => x.value === s.value); return o2 ? o2.textContent : ""; };
    const refreshHearing = () => {
      const docLbl = pickedText(readSel);
      $("vcNow").innerHTML = (basic
        ? `<div>${esc(t("settings.vc_hear_basic", { voice: docLbl }))}</div>`
        : `<div>${esc(t("settings.vc_hear_call", { engine: engineName, voice: pickedText(sel) }))}</div>`
          + `<div>${esc(t("settings.vc_hear_read", { voice: docLbl }))}</div>`)
        + (nowExtra ? `<div class="vc-now-why">${esc(nowExtra)}</div>` : "");
      const lech = basic ? null : VC.lechGioi(sel.value, readSel.value.startsWith("edge:") ? readSel.value.slice(5) : readSel.value);
      const box = $("vcMismatch");
      const doiSang = lech ? VC.giongCungGioi(liveVoices, lech.doc) : "";
      box.hidden = !(lech && doiSang);
      if (lech && doiSang) {
        $("vcMismatchTxt").textContent = t("settings.vc_mismatch", { call: tenGioi(lech.goi).toLowerCase(), read: tenGioi(lech.doc).toLowerCase() });
        const fix = $("vcMismatchFix");
        fix.textContent = t("settings.vc_mismatch_fix", { voice: voiceLabel(doiSang) });
        fix.onclick = () => { sel.value = doiSang; sel.onchange(); };
      }
    };
    // "Saved" right beside the field that changed: the old status line sat at the bottom of the card, far
    // from where the owner was looking, so a save looked like nothing happened.
    const showSaved = (el, r) => {
      if (!el) return;
      el.textContent = r && r.ok === false ? t("settings.save_failed") : t("settings.vc_saved_short");
      el.classList.toggle("bad", !!(r && r.ok === false));
      el.classList.add("on");
      clearTimeout(el._tm);
      el._tm = setTimeout(() => el.classList.remove("on"), 2600);
    };
    const savedEl = (s) => s === sel ? $("vcVoiceSaved") : $("vcReadSaved");
    const pickReading = async (val) => {
      $("vcVoiceNote").hidden = !(basic && val.startsWith("edge:"));
      $("vcEleven").hidden = val !== "elevenlabs";
      let r = { ok: true };
      if (val.startsWith("edge:")) {
        // Giọng Edge sống ở máy này (localStorage, app.js nghe sự kiện change của #voiceSel), và từ 0.298.0
        // cả trên máy chủ để máy khác và ghi chú giọng nói dùng đúng giọng này.
        if (edgeSel) { edgeSel.value = val.slice(5); edgeSel.dispatchEvent(new Event("change")); }
        r = await saveVoice({ tts_provider: "edge", edge_voice: val.slice(5) });
        tts.provider = "edge"; tts.edge_voice = val.slice(5);
      } else if (val.startsWith("openai:")) {
        r = await saveVoice({ tts_provider: "openai", openai_tts_voice: val.slice(7) });
        tts.provider = "openai";
      } else {
        r = await saveVoice({ tts_provider: "elevenlabs" });
        tts.provider = "elevenlabs";
        if (!tts.elevenlabs_key_set) $("vcElKey").focus();
        else loadElevenVoices();
      }
      showSaved(savedEl(readSel), r);
      refreshHearing();
    };
    sel.onchange = async () => {
      const val = sel.value;
      if (call.engine === "chatgpt" || call.engine === "api") {
        const r = await saveVoice(call.engine === "chatgpt" ? { chatgpt_voice: val } : { live_voice: val });
        showSaved(savedEl(sel), r);
        refreshHearing();
        return;
      }
      await pickReading(val);
    };
    if (!basic) readSel.onchange = () => pickReading(readSel.value);
    refreshHearing();
    // Nghe thử: ChatGPT Live phát mẫu thu sẵn (dashboard/voices/<giọng>.mp3, không mở phiên
    // realtime nào); đường Cơ bản đọc một câu bằng giọng đang chọn (app.js JavisVoiceSample).
    tryBtn.onclick = () => {
      try {
        if (window._vcSample) window._vcSample.pause();
        if (call.engine === "chatgpt") {
          window._vcSample = new Audio("/static/voices/" + encodeURIComponent(sel.value) + ".mp3");
          window._vcSample.play().catch(() => {});
        } else if (window.JavisVoiceSample) window.JavisVoiceSample();
      } catch (e) {}
    };
    $("vcReadTry").onclick = () => { try { if (window.JavisVoiceSample) window.JavisVoiceSample(); } catch (e) {} };


    // Live over an API key: TV filter and reply pace (0.220.0). ChatGPT Live and the basic path
    // decide turn-taking themselves, so the box only shows when the call really runs on an API key.
    const liveBox = $("vcLiveBox");
    if (liveBox) {
      liveBox.hidden = call.engine !== "api";
      $("vcLiveProactive").value = v.live_proactive === false ? "off" : "on";
      $("vcLiveTurn").value = v.live_turn || "normal";
      $("vcLiveProactive").onchange = () => saveVoice({ live_proactive: $("vcLiveProactive").value === "on" });
      $("vcLiveTurn").onchange = () => saveVoice({ live_turn: $("vcLiveTurn").value });
    }

    $("vcEngine").value = call.setting || "auto";
    $("vcEngine").onchange = async () => {
      await saveVoice({ call_engine: $("vcEngine").value });
      renderVoiceCard();   // dòng "Đang dùng" và danh sách giọng đổi theo đường mới
    };

    // Bộ não trả lời nhanh của đường Cơ bản (0.65.25, chủ dự án xin trả lại để tự chỉnh). Tự động
    // là bộ não đầu tiên đang sẵn trên gói (voice_brain.auto_brain); Bộ não chính là tin từ mic đi
    // như gõ chữ (mode standard). ChatGPT Live không dùng ô này: ChatGPT tự nghe và tự trả lời.
    // 0.65.31: cả khối (bộ não + Model) CHỈ hiện khi đường đang dùng THẬT là Cơ bản, kể cả khi Tự
    // động rơi xuống Cơ bản. Chủ dự án góp ý 02/10: đường gọi ChatGPT Live mà ô dưới ghi Antigravity
    // thì đọc như Antigravity đang trả lời, trong khi câu trả lời vẫn là ChatGPT.
    const brainBox = $("vcBrainBox");
    if (brainBox) brainBox.hidden = !basic;
    const brainSel = $("vcBrain");
    const choices = o.brain_choices || [];
    const brainCur = v.mode === "standard" ? "main" : (v.brain_provider || "auto");
    const autoPick = choices.find(b => b.id === o.brain_auto);
    brainSel.innerHTML = opt("auto", autoPick ? t("settings.vc_brain_auto_pick", { brain: autoPick.label }) : t("settings.vc_brain_auto"), brainCur)
      + opt("main", t("settings.vc_brain_main"), brainCur)
      + choices.map(b => opt(b.id, b.available ? b.label : t("settings.vc_brain_unavailable", { brain: b.label }), brainCur)).join("");
    brainSel.onchange = async () => {
      const val = brainSel.value;
      const provider = val === "auto" || val === "main" ? "" : val;
      if (val === "main") await saveVoice({ mode: "standard", brain_provider: "" });
      else await saveVoice({ mode: "fast", brain_provider: provider });
      renderVoiceCard();   // dòng "Đang dùng" và ô Model đổi theo bộ não mới
    };

    // Model của bộ não đang dùng (0.65.26). Mỗi bộ não nhớ model riêng (brain_models), vì tên model
    // chỉ có nghĩa với đúng hãng của nó. Tự động thì chỉnh model của bộ não máy đang chọn. Danh
    // sách tải riêng cho đúng một bộ não (/voice/brain-models): `agy models` có khi tới 30 giây.
    const modelRow = $("vcBrainModelRow"), modelSel = $("vcBrainModel");
    const modelFor = brainCur === "main" ? "" : brainCur === "auto" ? (o.brain_auto || "") : brainCur;
    let curModel = ((v.brain_models || {})[modelFor]) || "";
    const fillModels = (list, loading) => {
      const pick = choices.find(b => b.id === modelFor) || {};
      const def = pick.default_model ? t("settings.vc_brain_model_default_named", { model: pick.default_model }) : t("settings.vc_brain_model_default");
      const ids = list.map(m => m.id);
      // Model đã lưu mà danh sách không còn (hãng đổi tên, gói bị bớt): vẫn hiện để người dùng thấy và đổi.
      const missing = curModel && !ids.includes(curModel)
        ? opt(curModel, loading ? curModel : t("settings.vc_brain_model_missing", { model: curModel }), curModel) : "";
      modelSel.innerHTML = opt("", def, curModel) + missing
        + list.map(m => opt(m.id, m.label || m.id, curModel)).join("")
        + (loading ? `<option value="" disabled>${esc(t("settings.vc_brain_model_loading"))}</option>` : "");
    };
    modelRow.hidden = !modelFor;
    if (modelFor && basic) {   // khối đang ẩn thì đừng chạy `agy models` (có khi 30 giây)
      fillModels([], true);
      modelSel.onchange = () => { curModel = modelSel.value; return saveVoice({ brain_model_for: modelFor, brain_model: curModel }); };
      // Không await: các ô bên dưới phải dùng được ngay trong lúc chờ danh sách.
      fetch("/voice/brain-models?provider=" + encodeURIComponent(modelFor), { cache: "no-store" })
        .then(r => r.json()).catch(() => null)
        .then(ml => { if (gen === K.renderGen()) fillModels((ml && ml.ok && ml.models) || [], false); });
    }

    // ElevenLabs: key chỉ gửi khi gõ key MỚI (ô để trống là giữ key cũ), Voice ID lưu khi rời ô.
    $("vcElKey").onchange = async () => {
      const key = $("vcElKey").value.trim();
      if (!key) return;
      const r = await saveVoice({ elevenlabs_key: key });
      if (r && r.ok) { $("vcElKey").value = ""; tts.elevenlabs_key_set = true; $("vcElKeySet").hidden = false; loadElevenVoices(); }
    };
    $("vcElVoice").onchange = () => saveVoice({ elevenlabs_voice: $("vcElVoice").value.trim() });
    // 0.255.0: the account's voices by name, the raw Voice ID box only when the list cannot load.
    const elSel = $("vcElVoiceSel"), elMsg = $("vcElVoiceMsg");
    function loadElevenVoices() {
      if (!tts.elevenlabs_key_set) return;
      elMsg.textContent = t("settings.vc_el_loading");
      fetch("/voice/elevenlabs/voices", { cache: "no-store" }).then(r => r.json()).catch(() => null).then(d => {
        if (gen !== K.renderGen()) return;
        if (!d || !d.ok || !(d.voices || []).length) {
          elSel.hidden = true; $("vcElVoice").hidden = false;
          elMsg.textContent = (d && d.error) || t("settings.vc_el_load_fail");
          return;
        }
        const cur = tts.elevenlabs_voice || "";
        const row = (x) => opt(x.id, [x.name, [x.gender, x.accent].filter(Boolean).join(", ")].filter(Boolean).join(" · "), cur);
        const mine = d.voices.filter(x => x.category !== "premade"), premade = d.voices.filter(x => x.category === "premade");
        const known = d.voices.some(x => x.id === cur);
        elSel.innerHTML = (cur && !known ? opt(cur, t("settings.vc_el_custom", { id: cur }), cur) : "")
          + (mine.length ? `<optgroup label="${esc(t("settings.vc_el_mine"))}">${mine.map(row).join("")}</optgroup>` : "")
          + (premade.length ? `<optgroup label="${esc(t("settings.vc_el_premade"))}">${premade.map(row).join("")}</optgroup>` : "");
        if (!cur) elSel.value = d.voices[0].id;
        elSel.hidden = false; $("vcElVoice").hidden = true; elMsg.textContent = "";
      });
    }
    elSel.onchange = () => { tts.elevenlabs_voice = elSel.value; $("vcElVoice").value = elSel.value; return saveVoice({ elevenlabs_voice: elSel.value }); };
    const EL_MODEL_LABEL = {
      eleven_flash_v2_5: "settings.vc_el_model_flash", eleven_v3: "settings.vc_el_model_v3",
      eleven_turbo_v2_5: "settings.vc_el_model_turbo", eleven_multilingual_v2: "settings.vc_el_model_v2",
    };
    const elModels = (tts.elevenlabs_models || []).filter(m => m.id);
    const elModelCur = tts.elevenlabs_model || "eleven_flash_v2_5";
    $("vcElModel").innerHTML = elModels.map(m => opt(m.id, EL_MODEL_LABEL[m.id] ? t(EL_MODEL_LABEL[m.id]) : m.id, elModelCur)).join("");
    $("vcElModel").onchange = () => saveVoice({ elevenlabs_model: $("vcElModel").value });
    if (!$("vcEleven").hidden) loadElevenVoices();

    // Lỗi gần nhất khiến câu nói rơi về bộ não chính (server nhớ tới khi một lượt chạy tốt).
    // Không có dòng này thì người dùng chỉ thấy mic "đi thẳng vào bộ não chính" mà không biết vì sao.
    const le = o.last_error || {}, elErr = $("v2LastErr");
    elErr.hidden = !le.error;
    if (le.error) {
      const phut = Math.max(0, Math.round((Date.now() / 1000 - Number(le.at || 0)) / 60));
      elErr.innerHTML = WARN_ICON + " " + esc(t("settings.v2_last_error",
        { brain: le.label || le.provider || "?", error: le.error, min: phut }));
    }
  }

  // ---- Thẻ LINH VẬT trên trang Cài đặt ----
  // Pet là một module độc lập (dashboard/pet.js) và nó GIỮ trạng thái thật; ở đây chỉ vẽ ô
  // chọn rồi gọi JavisPet.setCfg(). Không sao chép danh sách hình dáng hay bảng màu sang
  // đây: hai bản danh sách lệch nhau là kiểu lỗi đã xảy ra với bảng icon một lần rồi.
  // Trang LINH VẬT (nhóm Hệ thống). Tách khỏi trang Cài đặt vì nó không phải một công tắc
  // hệ thống: đây là chỗ người dùng ngồi chọn hình dáng và màu cho con pet của mình, và
  // nhét chung vào trang Cài đặt vốn đã dài thì không ai tìm ra.

  async function renderPetPage(el) {
    const gen = K.renderGen();
    parkQuickSet();
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    const s = await freshSettings();
    if (gen !== K.renderGen()) return;
    // MỘT CỘT, không phải lưới hai ô. Chủ dự án chốt 15/09: kiểu hai hàng hai ô trên điện
    // thoại rất khó xem, và trang này hay được mở trên điện thoại (chỉnh con pet đang nằm ở
    // mép màn hình đó). Một cột thì thứ tự đọc trên mọi khổ màn là như nhau.
    el.innerHTML = '<div class="settings-page"><div class="settings-group-body pet-page-body" id="petPageBody"></div>' +
      '<div class="settings-group-body pet-page-body" id="petMenuBody"></div></div>';
    renderPetCard(el.querySelector("#petPageBody"), (s.dashboard || {}).pet);
    // Mascot menu (pet-menu.js): add features and reorder them, last on the page. Its own host, so redrawing the
    // look editor above never throws away a menu draft.
    if (window.JavisPetMenu) window.JavisPetMenu.renderSettings(el.querySelector("#petMenuBody"));
  }

  function renderPetCard(host, tuMayChu) {
    if (!host) return;
    const P = window.JavisPet;
    if (!P) {                                   // pet.js chưa nạp (cache index.html cũ)
      host.innerHTML = `<div class="settings-card compact"><p>${esc(t("settings.pet_missing"))}</p></div>`;
      return;
    }
    if (tuMayChu) P.hydrate(tuMayChu);
    // Bộ chỉnh diện mạo (hình dáng, cỡ, màu thân, màu mắt, cỡ mắt) nằm ở pet.js, dùng CHUNG
    // với cài đặt avatar trợ lý (0.64.39): hai chỗ là một bộ, không lệch nhau được. Ở đây chỉ
    // còn khối nút Lưu / Tắt / Đặt lại.
    //
    // Kích cỡ và cỡ mắt là THANH TRƯỢT: lúc kéo (tam = true) con pet đổi ngay nhưng chưa ghi
    // máy chủ, thả tay mới ghi. Màu thân và màu mắt có thêm ô TỰ CHỌN kèm ô gõ mã màu.
    // image: the "Own picture" block (upload, back to the Javis face, use as tab icon) sits first on this page only.
    const OPTS_ED = { size: true, vanh: true, image: true };
    const draw = () => {
      const cur = P.get();
      // Thứ tự: HÌNH DÁNG trước (thứ người ta tới đây để đổi), rồi cỡ, màu, màu mắt, và CUỐI
      // CÙNG mới tới khối nút Lưu / Tắt / Đặt lại. Chủ dự án chốt 15/09.
      // What the pet does and how to handle it fold into (i) by the heading (0.214.0). Tests run
      // this body on its own, so the (i) helpers are local copies here.
      const JI = window.JavisInfo;
      const infoBtn = () => (JI ? JI.btn(t("info.more")) : "");
      const infoBody = (h) => (JI ? JI.body(h) : '<div class="info-body">' + h + "</div>");
      host.innerHTML = `<div class="settings-card"><div class="pet-editor" data-pet-editor>${P.editorHtml(cur, OPTS_ED)}</div></div>
      <div class="settings-card">
        <div class="settings-card-head"><b>${esc(t(cur.enabled ? "settings.pet_state_on" : "settings.pet_state_off"))}${infoBtn()}</b></div>
        ${infoBody(esc(t("settings.pet_desc")) + "<br>" + esc(t("settings.pet_hint")))}
        <div class="js-actions">
          <button class="gcard-btn" id="setPetSave">${SAVE_ICON} ${esc(t("settings.pet_save"))}</button>
          <button class="gcard-btn ${cur.enabled ? "ghost" : ""}" id="setPetToggle">${esc(cur.enabled ? t("settings.pet_off") : t("settings.pet_on"))}</button>
          <button class="gcard-btn ghost" id="setPetReset">${esc(t("settings.pet_reset"))}</button>
        </div>
        <div class="gcard-meta" id="setPetStatus"></div>
      </div>`;
      // Nút Lưu. Mỗi cú bấm chọn hình/cỡ/màu đã tự gửi lên máy chủ rồi, nên nút này KHÔNG
      // phải chỗ duy nhất để lưu - nó là chỗ NÓI RA kết quả: đã vào máy chủ thật hay chưa.
      // Trước đây không có gì trả lời câu đó, nên một khoá bị bộ lọc phía server bỏ qua thì
      // im lặng tuyệt đối cho tới lần tải lại trang sau.
      const stt = host.querySelector("#setPetStatus");
      host.querySelector("#setPetSave").onclick = async (e) => {
        const saveBtn = e.currentTarget;
        saveBtn.disabled = true;
        stt.textContent = t("settings.pet_saving");
        const r = await P.luu();
        saveBtn.disabled = false;
        if (r.ok) { stt.innerHTML = OK_ICON + " " + esc(t("settings.pet_saved")); return; }
        // Khoá nào không vào được thì gọi tên nó ra: "không lưu được" chung chung thì người
        // dùng không biết bỏ cái gì đi cho xong.
        stt.innerHTML = Icons.warn(t("settings.pet_save_fail") + (r.lech.length ? " (" + r.lech.join(", ") + ")" : ""));
      };
      host.querySelector("#setPetToggle").onclick = () => { P.setEnabled(!cur.enabled); draw(); };
      host.querySelector("#setPetReset").onclick = () => { P.setCfg({ shape: "star", palette: "cam", size: 72, side: "right", pos: 0.62, eye: "den", eyeSize: 1.5, enabled: true, image: "", favicon: true }); draw(); };
      P.editorBind(host.querySelector("[data-pet-editor]"), cur, (patch, tam) => P.setCfg(patch, tam), OPTS_ED);
    };
    draw();
  }

  // TÔNG MÀU (0.74.0): Tối / Sáng / Tự động theo giờ. Mọi thứ nằm ở theme.js và localStorage
  // của MÁY NÀY, không gọi server: điện thoại để tự động còn máy bàn ghim tối là hợp lệ. Thẻ tự
  // vẽ lại khi tông đổi từ chỗ khác (nút trên thanh trên cùng, đồng hồ tự động, tab khác), nên
  // dòng "bây giờ đang nền..." không bao giờ nói sai tông đang thấy.
  function themeNowText(T) {
    const at = T.nextChange();
    if (!at) return t("settings.theme.now_flat");
    const light = T.isLight();
    return t("settings.theme.now_auto", {
      cur: t(light ? "settings.theme.cur_light" : "settings.theme.cur_dark"),
      next: t(light ? "settings.theme.cur_dark" : "settings.theme.cur_light"),
      at,
    });
  }
  function renderThemeBox(box) {
    const T = window.javisTheme;
    if (!box || !T || !T.mode) return;
    const mode = T.mode();
    const sch = T.schedule();
    // Khoá viết rõ từng cái (không ghép chuỗi) để test_i18n soát được chúng có trong từ điển.
    const segBtn = (v, lb, d) => `<button type="button" class="seg-btn ${mode === v ? "sel" : ""}" data-theme-mode="${v}"
      aria-pressed="${mode === v}"><span class="seg-lb">${esc(lb)}</span>
      <span class="seg-d">${esc(d)}</span></button>`;
    const now = mode === "auto" ? themeNowText(T) : "";
    // (i) helpers as local copies: a test runs this body on its own (0.214.0).
    const JI = window.JavisInfo;
    const infoBtn = () => (JI ? JI.btn(t("info.more")) : "");
    const infoBody = (h) => (JI ? JI.body(h) : '<div class="info-body">' + h + "</div>");
    // Hai ô giờ chỉ VẼ khi đang tự động, không dùng thuộc tính hidden: .qs-field là flex và
    // display của nó đè hidden (đã cắn một lần ở thẻ giọng nói).
    box.innerHTML = `
      <div class="popover-label">${esc(t("settings.theme.title"))}${infoBtn()}</div>
      ${infoBody(esc(t("settings.theme.hint")))}
      <div class="seg" role="group" aria-label="${esc(t("settings.theme.title"))}">
        ${segBtn("dark", t("settings.theme.dark"), t("settings.theme.dark_d"))}
        ${segBtn("light", t("settings.theme.light"), t("settings.theme.light_d"))}
        ${segBtn("auto", t("settings.theme.auto"), t("settings.theme.auto_d"))}
      </div>
      ${mode === "auto" ? `
      <div class="qs-field">
        <label class="qs-lbl" for="vpThemeLight">${esc(t("settings.theme.light_from"))}</label>
        <input type="time" class="js-input" id="vpThemeLight" value="${esc(sch.light)}">
      </div>
      <div class="qs-field">
        <label class="qs-lbl" for="vpThemeDark">${esc(t("settings.theme.dark_from"))}</label>
        <input type="time" class="js-input" id="vpThemeDark" value="${esc(sch.dark)}">
      </div>
      <div class="qs-hint" role="status">${esc(now)}</div>` : ""}`;
    box.querySelectorAll("[data-theme-mode]").forEach(b => {
      b.onclick = () => T.setMode(b.dataset.themeMode);   // sự kiện javis-theme-change vẽ lại thẻ
    });
    const inL = box.querySelector("#vpThemeLight");
    const inD = box.querySelector("#vpThemeDark");
    const saveSch = () => {
      if (!T.setSchedule(inL.value, inD.value)) { toast(t("settings.theme.bad_time"), true); return; }
      // Ô giờ còn giữ con trỏ nên thẻ không vẽ lại (xem bộ nghe bên dưới): chỉ thay dòng trạng thái.
      const st = box.querySelector("[role=status]");
      if (st) st.textContent = themeNowText(T);
    };
    if (inL) inL.onchange = saveSch;
    if (inD) inD.onchange = saveSch;
  }
  // Đăng ký MỘT lần cho cả phiên; thẻ không có trên trang thì bỏ qua. Đang gõ dở ô giờ thì
  // không vẽ lại, kẻo đồng hồ tự động hay tab khác giật mất ô người dùng đang sửa.
  window.addEventListener("javis-theme-change", () => {
    const box = document.getElementById("vpThemeBox");
    if (!box || box.contains(document.activeElement) && document.activeElement.type === "time") return;
    renderThemeBox(box);
  });

  async function renderSettingsPage(el) {
    const tabs = ["general", "voice", "pet", "usage", "updates"];
    const tab = Alpine.store("nav").settingsTab || "general";
    el.innerHTML = `<div class="settings-tabs-page">
      <div class="settings-tabs" role="tablist" aria-label="${esc(t("page.settings.label"))}">
        ${tabs.map(id => `<button type="button" role="tab" id="settings-tab-${id}"
          data-settings-tab="${id}" aria-controls="settings-panel" aria-selected="${id === tab}"
          tabindex="${id === tab ? 0 : -1}">${esc(t(`settings.tab.${id}`))}</button>`).join("")}
      </div>
      <section id="settings-panel" class="settings-tab-content" role="tabpanel"
        aria-labelledby="settings-tab-${tab}" tabindex="0" data-settings-tab="${tab}"></section>
    </div>`;
    const select = (id) => {
      navigateTo("settings", true, id);
      const btn = document.getElementById("settings-tab-" + id);
      if (btn) { btn.focus({ preventScroll: true }); btn.scrollIntoView({ block: "nearest", inline: "nearest" }); }
    };
    el.querySelectorAll("[role=tab]").forEach(btn => {
      btn.onclick = () => select(btn.dataset.settingsTab);
      btn.onkeydown = e => {
        const i = tabs.indexOf(btn.dataset.settingsTab);
        const next = e.key === "ArrowRight" ? (i + 1) % tabs.length
          : e.key === "ArrowLeft" ? (i + tabs.length - 1) % tabs.length
          : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : -1;
        if (next >= 0) { e.preventDefault(); select(tabs[next]); }
      };
    });
    const panel = el.querySelector("#settings-panel");
    try {
      if (tab === "pet") await renderPetPage(panel);
      else if (tab === "usage") await renderUsage(panel);
      else if (tab === "updates") await renderLogs(panel);
      else await renderSettings(panel, tab);
    } catch (e) {
      if (panel.isConnected) panel.innerHTML = `<div class="cview-placeholder">${esc(t("app.err_net"))}</div>`;
    }
  }

  // Interface languages for the two pickers (Settings and the rail): the languages the server speaks
  // plus dashboard-only dictionaries, a community `dashboard/i18n/xx.json` (German since 0.99.0).

  // The daily install count (server/install_ping.py, decided 2026-12-14): a small switch at the very bottom of the
  // General tab, next to the version. On by default; off sends nothing at all. The explanation sits behind a closed (i).
  // Members never get here: their dashboard has no Settings page.
  function appVersion() {
    try { return JSON.parse(document.getElementById("javis-fresh").textContent).version || ""; } catch (e) { return ""; }
  }
  function installCountFoot(s) {
    const on = s.install_ping !== false;
    const ver = appVersion();
    return `<div class="settings-foot" data-settings-section="general">
      <div class="settings-foot-row">
        <span class="settings-foot-lbl" id="setInstallCountLbl">${esc(t("settings.install_count"))}${infoBtn()}</span>
        <button type="button" class="ic-sw" id="setInstallCount" role="switch" aria-checked="${on}"
          aria-labelledby="setInstallCountLbl"><span class="ic-tr"><span class="ic-kn"></span></span></button>
      </div>
      ${infoBody(esc(t("settings.install_count_info")))}
      ${ver ? `<div class="settings-foot-ver">Javis OS v${esc(ver)}</div>` : ""}
    </div>`;
  }
  function wireInstallCount(el) {
    const sw = el.querySelector("#setInstallCount");
    if (!sw) return;
    sw.onclick = async () => {
      const next = sw.getAttribute("aria-checked") !== "true";
      sw.disabled = true;
      sw.setAttribute("aria-checked", String(next));
      const r = await saveSetting("general", { install_ping: next });
      sw.disabled = false;
      if (r && r.ok) { K.setSettings(null); return; }
      sw.setAttribute("aria-checked", String(!next));
      toast((r && r.error) || t("settings.save_failed"), true);
    };
  }

  async function renderSettings(el, tab = "general") {
    const gen = K.renderGen();               // chốt token: nếu user đổi trang trong lúc await → bỏ render này
    parkQuickSet();                       // giữ #quickSet an toàn TRƯỚC khi ghi đè cviewBody
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    const s = await freshSettings();
    if (gen !== K.renderGen()) return;       // đã sang trang khác → KHÔNG ghi đè trang mới bằng nội dung cũ
    const model = s.model || {};
    const telegram = s.telegram || {};
    const dashboard = s.dashboard || {};
    const graphOn = dashboard.graph_enabled !== false;
    const stripC2pa = !!((s.image || {}).strip_c2pa);
    const mainProviderId = model.main?.provider || (model.engine === "openrouter" ? "openrouter" : "anthropic-cli");
    const mainProvider = (model.providers || []).find(p => p.id === mainProviderId);
    const engine = mainProvider?.label || ({ "openrouter": "OpenRouter", "openai": "OpenAI API", "openai-oauth": "ChatGPT OAuth", "anthropic-cli": "Claude CLI" }[mainProviderId] || mainProviderId);
    const currentModel = model.main?.model || (mainProviderId === "openrouter" ? model.openrouter_model : model.claude_model) || t("common.default");
    const opt = (val, label, cur) => `<option value="${esc(val)}"${val === cur ? " selected" : ""}>${esc(label)}</option>`;
    const lc = s.locale || {};
    const uiLang = (window.JavisI18n && JavisI18n.lang()) || "en";
    let outputLanguage = lc.output_language || "interface";
    // Timezone (0.443.0): what "today", "yesterday", reminders and report periods mean for Javis. Lives with the language
    // pickers because both are "where and how I live", but it is saved separately (locale.tz), never inferred from language.
    const tzName = lc.tz || (s.locale_fmt && s.locale_fmt.tz) || "Asia/Ho_Chi_Minh";
    // MỘT thẻ cho cả hai ô ngôn ngữ (0.58.8). Trước là hai thẻ riêng nằm cạnh nhau trong lưới,
    // mỗi thẻ đúng một ô chọn - hai cái khung cho hai dòng chữ.
    const langHtml = `
      <div class="qs-block">
        <div class="popover-label">${esc(t("settings.grp_lang"))}</div>
        <div class="qs-field">
          <label class="qs-lbl" for="vpUiLang">${esc(t("settings.ui_lang.title"))}${infoBtn()}</label>
          <select class="js-input" id="vpUiLang">
            ${uiLangChoices(s).map(l => opt(l.ma, l.ten, uiLang)).join("")}
          </select>
        </div>
        ${infoBody(esc(t("settings.ui_lang.hint")))}
        <div class="qs-field">
          <label class="qs-lbl" for="vpOutputLanguage">${esc(t("settings.output.title"))}${infoBtn()}</label>
          <select class="js-input" id="vpOutputLanguage">
            ${opt("interface", t("settings.output.interface"), outputLanguage)}
            ${opt("auto", t("settings.output.auto"), outputLanguage)}
            ${(s.lang_list || []).map(l => opt(l.ma, l.ten, outputLanguage)).join("")}
          </select>
        </div>
        ${infoBody(esc(t("settings.output.hint")))}
        <div class="qs-field">
          <label class="qs-lbl" for="vpTz">${esc(t("settings.tz.title"))}${infoBtn()}</label>
          <select class="js-input" id="vpTz">
            ${opt(tzName, tzName, tzName)}
          </select>
        </div>
        ${infoBody(esc(t("settings.tz.hint")))}
        <div class="gcard-meta" id="vpTzNow"></div>
      </div>`;

    el.innerHTML = `<div class="settings-page">
      <div class="settings-group ts-box" data-settings-section="general" id="vpTextSizeBox"></div>
      <details class="settings-group" data-settings-section="general" open>
        <summary><span><b>${esc(t("settings.grp_system"))}</b><small>${esc(t("settings.grp_system_sub"))}</small></span><span class="settings-caret">${ic("chevron-down")}</span></summary>
        <div class="settings-group-body">
          <div class="settings-status-grid">
            <div><span>Engine</span><b>${esc(engine)}</b></div>
            <div><span>Model</span><b>${esc(currentModel)}</b></div>
            <div><span>Workspace</span><b>${esc(s.workspace_name || "Javis OS")}</b></div>
            <div><span>Telegram</span><b>${esc(telegram.enabled ? t("settings.on") : t("settings.off"))}</b></div>
          </div>
          <div class="settings-links">
            <button data-settings-go="models"><span>◈</span><b>${esc(t("page.models.label"))}</b><small>${esc(t("settings.link_models_sub"))}</small></button>
            <button data-settings-go="channels"><span>${ic("send")}</span><b>${esc(t("page.channels.label"))}</b><small>${esc(t("settings.link_channels_sub"))}</small></button>
          </div>
        </div>
      </details>

      <details class="settings-group" data-settings-section="general" open>
        <summary><span><b>${esc(t("settings.grp_ui"))}</b><small>${esc(t("settings.grp_ui_sub"))}</small></span><span class="settings-caret">${ic("chevron-down")}</span></summary>
        <div class="settings-group-body settings-two-col">
          <div class="settings-card">
            <div class="settings-card-head"><b>${esc(t("settings.graph"))}</b><span class="gcard-tag">${esc(graphOn ? t("settings.tag_on") : t("settings.tag_off"))}</span></div>
            <p>${esc(t("settings.graph_desc"))}</p>
            <div class="js-actions">
              <button class="gcard-btn ${graphOn ? "ghost" : ""}" id="setGraphToggle">${esc(graphOn ? t("settings.graph_off") : t("settings.graph_on"))}</button>
            </div>
          </div>
          <div class="settings-card">
            <div class="settings-card-head"><b>${esc(t("settings.migrate"))}${infoBtn()}</b></div>
            ${infoBody(esc(t("settings.migrate_desc")))}
            <button class="gcard-btn ghost" id="setBrainMigrate">${esc(t("settings.migrate_btn"))}</button>
            <div class="gcard-meta" id="setBrainMigrateResult"></div>
          </div>
          <div class="settings-card">
            <div class="settings-card-head"><b>${esc(t("settings.c2pa"))}${infoBtn()}</b><span class="gcard-tag">${esc(stripC2pa ? t("settings.c2pa_stripping") : t("settings.c2pa_keeping"))}</span></div>
            ${infoBody(esc(t("settings.c2pa_desc")))}
            <div class="js-actions">
              <button class="gcard-btn ${stripC2pa ? "ghost" : ""}" id="setC2paKeep">${esc(t("settings.c2pa_keep"))}</button>
              <button class="gcard-btn ${stripC2pa ? "" : "ghost"}" id="setC2paStrip">${esc(t("settings.c2pa_strip"))}</button>
            </div>
            <div class="gcard-meta" id="setC2paMeta">${esc(stripC2pa
              ? t("settings.c2pa_meta_strip")
              : t("settings.c2pa_meta_keep"))}</div>
          </div>
        </div>
      </details>

      <div class="cs-host"></div>

      <details class="settings-group" data-settings-section="general" id="setAutostartSec" style="display:none">
        <summary><span><b>${esc(t("settings.grp_autostart"))}</b><small>${esc(t("settings.grp_autostart_sub"))}</small></span><span class="settings-caret">${ic("chevron-down")}</span></summary>
        <div class="settings-group-body">
          <div class="settings-card compact">
            <div class="settings-card-head"><b>${esc(t("settings.autostart"))}</b><span class="gcard-tag" id="setAutoTag">…</span></div>
            <p id="setAutoMeta">${esc(t("settings.checking"))}</p>
            <button class="gcard-btn ghost" id="setAutoToggle" style="display:none"></button>
            <div class="gcard-meta" id="setAutoStatus"></div>
          </div>
        </div>
      </details>

      ${installCountFoot(s)}
    </div>`;
    // Text size box: drawn by text-size-box.js (lazy group "textsize"), so start-up does not carry it.
    if (window.JavisNapCham) window.JavisNapCham.goi("textsize", () => window.JavisTextSizeBox.render(el.querySelector("#vpTextSizeBox")));
    const host = el.querySelector(".cs-host");
    const qs = document.getElementById("quickSet");
    if (qs && host) host.appendChild(qs);         // nhúng bộ điều khiển cũ vào trang (giữ handler)
    // Phải chạy TRƯỚC vòng nối [data-settings-go] bên dưới: nút "Bật ngay" nằm trong khối vừa
    // nhúng, và nó dựa vào chính vòng đó để nối hành động chuyển trang.
    await renderTfaRow();
    if (gen !== K.renderGen()) return;
    // Khối tài khoản vừa nhúng do app.js nuôi, và đường vào trang này KHÔNG đi qua
    // openSettings() - không gọi cái này thì ô "Tài khoản" trống trơn, ô mật khẩu hiện tại
    // không hiện ra, và nút Lưu tưởng là chưa có tài khoản nên bấm không ăn.
    if (window.__javisRefreshAuthRow) { try { await window.__javisRefreshAuthRow(); } catch (e) {} }
    if (gen !== K.renderGen()) return;
    if (tab === "general" && qs && !qs.dataset.generalReady && window.__javisRefreshExtras) {
      try { window.__javisRefreshExtras(); qs.dataset.generalReady = "true"; } catch (e) {}
    }
    if (tab === "general" && window.JavisNapCham) window.JavisNapCham.cho("remote");
    const langHost = document.getElementById("replyLangHost");
    if (langHost) {
      langHost.innerHTML = `<div class="qs-block" id="vpThemeBox"></div>` + langHtml;
      renderThemeBox(document.getElementById("vpThemeBox"));
      const selTz = document.getElementById("vpTz");
      const tzNow = document.getElementById("vpTzNow");
      const showTzNow = () => {
        if (tzNow && selTz && window.JavisTz) tzNow.textContent = t("tz.now_there").replace("{time}", JavisTz.nowIn(selTz.value));
      };
      showTzNow();
      if (selTz && window.JavisTz && tab === "general") {
        selTz.disabled = true;
        const ready = JavisTz.prepare ? JavisTz.prepare() : Promise.resolve();
        ready.then(() => {
          if (!selTz.isConnected || gen !== K.renderGen()) return;
          selTz.innerHTML = JavisTz.options(tzName);
          selTz.disabled = false;
        });
      }
      if (selTz) selTz.onchange = async () => {
        const r = await saveSetting("locale", { tz: selTz.value });
        if (r && r.ok) { showTzNow(); toast(t("settings.tz.saved")); }
        else { selTz.value = tzName; showTzNow(); toast((r && r.error) || t("settings.save_failed"), true); }
      };
      const output = document.getElementById("vpOutputLanguage");
      if (output) output.onchange = async () => {
        const value = output.value;
        output.disabled = true;
        try {
          const saved = await saveSetting("locale", { output_language: value });
          if (!saved || !saved.ok) throw new Error();
          outputLanguage = value;
        } catch {
          output.value = outputLanguage;
          toast(t("settings.save_failed"), true);
        } finally { output.disabled = false; }
      };
      const selUi = document.getElementById("vpUiLang");
      if (selUi) selUi.onchange = async () => {
        // Đổi NGAY trên máy này trước, rồi mới lưu lên server. Ngôn ngữ giao diện là lựa chọn
        // THEO THIẾT BỊ (người dùng mở Javis từ nhiều máy), nên trải nghiệm phải tức thì và
        // không được phụ thuộc vào việc gọi mạng có thành công hay không.
        try { await JavisI18n.setLang(selUi.value); } catch (e) { /* noop */ }
        await saveSetting("locale", { ui_lang: uiLangForServer(selUi.value, s) });
        // Vẽ lại trang Cài đặt bằng từ điển mới - không thì phần khung (tiêu đề nhóm, thẻ,
        // nút) vẫn tiếng cũ tới lần mở sau, nhìn như đổi ngôn ngữ "không ăn".
        refreshSettings();
      };
    }
    // Thẻ Giọng nói (0.65.19): khung tĩnh trong index.html, mọi ô tự lưu nên không có bản nháp
    // nào phải giữ khi chuyển tab; mỗi lần mở tab là đọc lại trạng thái thật từ máy chủ.
    if (tab === "voice") renderVoiceCard();

    el.querySelectorAll("[data-settings-go]").forEach(btn => {
      btn.onclick = () => {
        // 2FA now lives in Account > Security: open that tab, not the one visited last.
        if (btn.dataset.acOpen) { try { localStorage.setItem(AC_TAB_KEY, btn.dataset.acOpen); } catch (e) {} }
        navigateTo(btn.dataset.settingsGo);
      };
    });
    const refreshSettings = () => { if (gen !== K.renderGen()) return; K.setSettings(null); renderPage("settings"); };
    const graphToggle = document.getElementById("setGraphToggle");
    if (graphToggle) graphToggle.onclick = async () => {
      graphToggle.disabled = true;
      const next = !graphOn;
      await saveSetting("dashboard", { graph_enabled: next });
      K.setGraphEnabled(next); recomputeGraph(); refreshSettings();
    };
    // Gỡ dấu nguồn gốc AI: hỏi lại một lần khi BẬT (tắt thì cho về thẳng, vì về mặc định
    // an toàn thì không cần cản). Chỉ đổi ảnh tạo MỚI, ảnh cũ giữ nguyên.
    const setC2pa = async (strip) => {
      if (strip && !confirm(window.t("cs.c2pa_confirm"))) return;
      await saveSetting("image", { strip_c2pa: !!strip });
      refreshSettings();
    };
    const c2paKeep = document.getElementById("setC2paKeep");
    const c2paStrip = document.getElementById("setC2paStrip");
    if (c2paKeep) c2paKeep.onclick = () => setC2pa(false);
    if (c2paStrip) c2paStrip.onclick = () => setC2pa(true);

    const migrate = document.getElementById("setBrainMigrate");
    if (migrate) migrate.onclick = async () => {
      if (!confirm(window.t("cs.st_mig_confirm"))) return;
      migrate.disabled = true; migrate.textContent = window.t("cs.ov_mig_running");
      const fd = new FormData(); fd.append("brain", fbrain());
      let r = {}; try { r = await (await fetch("/brain/migrate", { method: "POST", body: fd })).json(); }
      catch (e) { r = { ok: false, error: e.message }; }
      const result = document.getElementById("setBrainMigrateResult");
      if (result) result.innerHTML = r.ok
        ? `${OK_ICON} ${(r.moved || []).length ? esc(window.t("cs.ov_mig_moved")) + " " + (r.moved || []).map(esc).join(", ") : esc(window.t("cs.st_mig_ok"))}${(r.skipped || []).length ? `<br><span class="dim">${esc(window.t("cs.ov_mig_skipped"))} ${(r.skipped || []).map(esc).join("; ")}</span>` : ""}`
        : WARN_ICON + " " + esc(r.error || window.t("cs.st_mig_err"));
      migrate.disabled = false; migrate.textContent = window.t("cs.ov_migrate_btn");
    };

    const loadAutostart = async () => {
      const section = document.getElementById("setAutostartSec"); if (!section) return;
      let j = {}; try { j = await (await fetch("/autostart", { cache: "no-store" })).json(); } catch (e) { return; }
      if (gen !== K.renderGen() || !j.supported) return;
      section.style.display = ""; section.open = true;
      const on = !!j.enabled;
      document.getElementById("setAutoTag").textContent =
        on ? (j.ly_do ? window.t("cs.st_auto_broken") : window.t("cs.st_auto_on")) : window.t("cs.st_auto_off");
      // Lý do do SERVER tính (`ly_do`), không dựng lại ở đây: cùng trạng thái này hiện ở cả
      // trang Tổng quan lẫn trang Cài đặt, viết hai bản thì sớm muộn hai bản nói khác nhau.
      // Bản trước trang này bỏ qua hẳn cờ `stale`, nên cùng một máy hỏng mà hai trang nói khác nhau.
      document.getElementById("setAutoMeta").innerHTML = (on
        ? esc(window.t("cs.st_auto_meta_on_a")) + " <code>localhost:7777</code> " + esc(window.t("cs.st_auto_meta_on_b"))
        : esc(window.t("cs.st_auto_meta_off")))
        + (j.ly_do ? '<br><span class="dim">' + WARN_ICON + " " + esc(j.ly_do) + "</span>" : "");
      const button = document.getElementById("setAutoToggle");
      // Cùng luật với thẻ ở trang Tổng quan (ovLoadAutostart): đang hỏng thì nút là Bật lại.
      const hong = on && !!j.ly_do;
      button.style.display = ""; button.disabled = false;
      button.textContent = window.t(hong ? "cs.ov_auto_btn_fix" : on ? "cs.ov_auto_btn_off" : "cs.ov_auto_btn_on");
      button.onclick = async () => {
        button.disabled = true; document.getElementById("setAutoStatus").textContent = window.t("settings.saving");
        const fd = new FormData(); fd.append("enabled", (on && !hong) ? "0" : "1");
        let r = {}; try { r = await (await fetch("/autostart", { method: "POST", body: fd })).json(); } catch (e) { r = { ok: false, error: e.message }; }
        if (gen !== K.renderGen()) return;
        if (r.ok) { document.getElementById("setAutoStatus").textContent = ""; loadAutostart(); }
        else { document.getElementById("setAutoStatus").innerHTML = WARN_ICON + " " + esc(r.error || window.t("app.err_cap")); button.disabled = false; }
      };
    };
    if (tab === "general") loadAutostart();
    wireInstallCount(el);
  }

  window.JavisConsoleSettings = { renderSettingsPage, renderPetPage, renderUsage, renderLogs };
})();
