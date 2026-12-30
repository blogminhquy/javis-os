/* Trang Gói: xem gói đã cài, cài từ tệp .zip, bật tắt, gỡ.
 *
 * File riêng thay vì nhét vào console.js (đã ~7k dòng), theo đúng cách studio.js và
 * chatbots.js đang làm: console.js dựng khung rồi gọi window.JavisPacks.render(el).
 *
 * Nguyên tắc của màn hình xác nhận: nó VẼ TỪ /packs/inspect chứ không tự đoán. Danh sách "gói
 * này chứa gì" viết tay trong JS thì sau vài tháng nó lệch khỏi thứ server thật sự cài, mà
 * lệch theo hướng nguy hiểm - người dùng đọc thấy ít hơn thực tế. Server mở tệp ra, kiểm, rồi
 * trả về đúng cái sắp xảy ra.
 */
(function () {
  "use strict";

  // Icon dùng chung của dashboard. KHÔNG emoji: `tests/python/test_icons.py` canh chuyện đó,
  // và lý do là emoji vẽ khác nhau theo hệ điều hành lẫn theo phông, nên giao diện lệch hẳn
  // giữa các máy.
  function ic(ten, opt) { return (window.ic ? window.ic(ten, opt) : ""); }

  const esc = (s) => (s || "").toString()
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

  // Từ điển vi.json khi file này chạy DƯỚI NODE (test nạp nó bằng `new Function`). Trong thân
  // một `new Function` thì `require` KHÔNG tồn tại - nó là biến của module, không phải biến
  // toàn cục - nên mượn `process.mainModule.require`. Ba đường dò vì lối nạp đó không để lại
  // vị trí của chính file này. Trong trình duyệt không có `process`, cả khối rơi vào catch.
  let _tuVi = null;
  function tuDienVi() {
    if (_tuVi) return _tuVi;
    _tuVi = {};
    try {
      const req = process.mainModule.require;
      const p = req("path");
      const goc = p.dirname(process.mainModule.filename);
      [p.join(process.cwd(), "dashboard/i18n/vi.json"),
       p.join(goc, "../../dashboard/i18n/vi.json"),
       p.join(goc, "i18n/vi.json")].forEach((d) => {
        if (Object.keys(_tuVi).length) return;
        try { _tuVi = req(d) || {}; } catch (e) { /* thử đường kế tiếp */ }
      });
    } catch (e) { /* trình duyệt: không có process, và cũng không cần */ }
    return _tuVi;
  }

  // Chữ hiện ra lấy từ từ điển. Trong trình duyệt là window.t (i18n/index.js nạp trước file
  // này); dưới node là vi.json ở trên, để hàm trả về chữ THẬT chứ không phải mã khoá trần -
  // mấy test kho so đúng câu hiện ra trên thẻ.
  function tw(khoa, bien) {
    if (typeof window !== "undefined" && window.t) return window.t(khoa, bien);
    const s = tuDienVi()[khoa];
    if (s == null) return khoa;
    return String(s).replace(/\{(\w+)\}/g, (m, ten) =>
      (bien && bien[ten] != null) ? String(bien[ten]) : m);
  }
  // (i) button from info-tip.js; without it (node tests) the explanation is drawn inline.
  function infoBtn() { var J = typeof window !== "undefined" && window.JavisInfo; return J ? J.btn(tw("info.more")) : ""; }
  function infoBody(html) {
    var J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.body(html) : '<div class="info-body">' + html + "</div>";
  }
  // Tên nhóm của gói là tiếng Việt và là KHOÁ lọc (`data-kho-nhom`), nên chỉ dịch lúc vẽ; xem
  // `JavisI18n.catLabel`. Tên lạ do gói cộng đồng tự đặt thì giữ nguyên.
  function nhanNhom(ten, translations) {
    const i = (typeof window !== "undefined") && window.JavisI18n;
    const label = i && typeof i.catLabel === "function" ? i.catLabel(ten) : ten;
    return label && label !== ten ? label : nn(translations, ten);
  }

  // name/description là map đa ngôn ngữ. Lấy theo ngôn ngữ giao diện, rơi về en, rồi về giá
  // trị đầu tiên có được - thiếu bản dịch thì hiện tiếng khác, không bao giờ hiện trống.
  function nn(v, mac) {
    if (!v) return mac || "";
    if (typeof v === "string") return v;
    // Ngôn ngữ hiện tại lấy bằng một lời GỌI HÀM, phải có cặp ngoặc. Thiếu ngoặc thì `v[lang]`
    // tra bằng một object hàm, luôn trượt, và mọi tên gói rơi về tiếng Anh trong giao diện
    // tiếng Việt - hỏng lặng lẽ, vì vẫn có chữ để hiện nên trông như gói thiếu bản dịch chứ
    // không như một lỗi. Đã sống trong file này từ 0.55.22 tới 0.55.28.
    const lang = (window.JavisI18n && JavisI18n.lang()) || "vi";
    return v[lang] || v.en || Object.values(v)[0] || mac || "";
  }

  function co(b) {
    b = Number(b || 0);
    if (!b) return "";
    if (b < 1024) return b + " B";
    if (b < 1024 * 1024) return Math.round(b / 1024) + " KB";
    return (b / 1024 / 1024).toFixed(1) + " MB";
  }

  async function postJson(url, obj) {
    try {
      const r = await fetch(url, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(obj || {})
      });
      return await r.json();
    } catch (e) { return { ok: false, error: String(e) }; }
  }

  // Một cái khung cho MỌI hộp thoại của trang gói. `pkm=true` là biến thể dựng riêng cho luồng
  // cài: trên máy tính là thẻ giữa màn hình, trên điện thoại là tờ trượt từ đáy. CSS lo phần
  // hình, chỗ này chỉ gắn lớp.
  function modal(html, pkm) {
    let m = document.getElementById("packModal");
    if (!m) {
      m = document.createElement("div");
      m.id = "packModal";
      document.body.appendChild(m);
    }
    // Gán lại CẢ className chứ không add thêm: một hộp thoại mở tiếp sau hộp thoại khác phải
    // xoá sạch biến thể của lượt trước, nếu không hộp báo lỗi ngắn vẫn dính bố cục tờ trượt.
    m.className = "mp-overlay open" + (pkm ? " pkm-lop" : "");
    m.innerHTML = '<div class="mp-box' + (pkm ? " pkm" : "") + '">'
      + (pkm ? '<div class="pkm-nam"></div>' : "") + html + '</div>';
    m.querySelectorAll('[data-act="close"]').forEach(b => b.onclick = dong);
    // Bấm ra NGOÀI hộp là đóng - thói quen của mọi tờ trượt trên điện thoại. Đóng ở đây luôn
    // an toàn vì nó chỉ huỷ, không có nhánh nào "đóng tức là đồng ý".
    m.onclick = (e) => { if (e.target === m) dong(); };
    return m;
  }
  function dong() {
    const m = document.getElementById("packModal");
    if (m) { m.classList.remove("open"); m.onclick = null; }
  }

  // Đầu hộp thoại cài: ảnh đại diện, tên, dòng phụ, nút đóng. `ten` và `phu` là HTML đã escape
  // sẵn ở chỗ gọi - vài chỗ cần chèn <code> nên không escape lại ở đây.
  function pkmDau(g, ten, phu) {
    return '<div class="pkm-dau">' + (g ? veAvatar(g) : "")
      + '<div class="pkm-chu"><div class="pkm-ten">' + ten + '</div>'
      + (phu ? '<div class="pkm-phu">' + phu + '</div>' : "") + '</div>'
      + '<button class="mp-x" data-act="close" title="' + esc(tw("common.close")) + '">'
      + ic("x") + '</button></div>';
  }

  function dangCho(ten, dong2) {
    modal(pkmDau(null, esc(ten), "")
      + '<div class="pkm-danh"><div class="pkm-quay"></div><div>' + esc(dong2) + '</div></div>', true);
  }

  // Hỏng thì hiện đúng một khối đỏ nói ra chuyện gì, kèm bước dừng nếu server có trả. `lamLai`
  // là đường quay về chọn tệp khác - thiếu nó thì người dùng phải đóng hộp rồi mò lại từ đầu.
  function manHinhLoi(ten, loi, buoc, lamLai) {
    modal(pkmDau(null, esc(ten), "")
      + '<div class="pkm-than"><div class="pkm-canh do">'
      + '<div class="pkm-canh-tieu">' + ic("triangle-alert") + tw("store.err.title") + '</div>'
      + '<div>' + esc(loi) + '</div>'
      + (buoc ? '<div class="pkm-o-phu">' + tw("store.err.stage", { buoc: esc(buoc) })
          + '</div>' : "")
      + '</div></div>'
      + '<div class="pkm-chan">'
      + (lamLai ? '<button class="mp-btn" id="pkLai">' + tw("store.pick_other_file")
          + '</button>' : "")
      + '<button class="mp-btn primary" data-act="close">' + tw("common.close")
      + '</button></div>', true);
    const b = document.getElementById("pkLai");
    if (b) b.onclick = lamLai;
  }

  // Hộp hỏi lại dùng chung. Trả về Promise<bool>: gọi xong `await` là biết người dùng bấm gì.
  //
  // Vì sao không dùng `confirm()` của trình duyệt: nó không xuống dòng được, không in đậm được,
  // không liệt kê được cái gì sắp mất, và trên điện thoại nó là một hộp hệ thống bé xíu mà
  // người ta bấm OK theo phản xạ. Việc gỡ một dịch vụ đang có kết nối chạy thì đáng một câu
  // hỏi đọc được.
  function hoi(o) {
    return new Promise(resolve => {
      let xong = false;
      const tra = (v) => { if (!xong) { xong = true; resolve(v); } };
      const m = modal(pkmDau(o.icon ? { id: o.id || "", name: o.ten, icon: o.icon } : null,
          esc(o.tieu), o.phu ? esc(o.phu) : "")
        + '<div class="pkm-than">'
        + '<div class="pkm-canh ' + (o.mau || "vang") + '">'
        + '<div class="pkm-canh-tieu">' + ic(o.mau === "do" ? "triangle-alert" : "info")
        + esc(o.canhTieu || tw("store.confirm.title")) + '</div>'
        + '<div>' + (o.than || "") + '</div></div>'
        + (o.themHtml || "") + '</div>'
        + '<div class="pkm-chan">'
        + '<button class="mp-btn" id="pkHoiKhong">'
        + esc(o.khong || tw("common.cancel")) + '</button>'
        + '<button class="mp-btn ' + (o.mau === "do" ? "danger" : "primary") + '" id="pkHoiCo">'
        + esc(o.co || tw("store.confirm.yes")) + '</button></div>', true);
      // Nút HUỶ giữ tiêu điểm: gõ Enter theo quán tính không được phép là "đồng ý xoá".
      const k = document.getElementById("pkHoiKhong");
      k.focus();
      k.onclick = () => { dong(); tra(false); };
      document.getElementById("pkHoiCo").onclick = () => { dong(); tra(true); };
      m.querySelectorAll('[data-act="close"]').forEach(b => b.onclick = () => { dong(); tra(false); });
      m.onclick = (e) => { if (e.target === m) { dong(); tra(false); } };
    });
  }

  // Loại năng lực, thứ chia lưới kho thành các tab. Thứ tự ở đây LÀ thứ tự chip trên màn
  // hình, đi từ thứ người dùng hiểu nhanh nhất (trợ lý) tới thứ kỹ thuật nhất (kết nối).
  //
  // `bundle` (a pack made of several kinds, and where an unknown kind lands) gets its tab only while the list
  // holds such a pack: an always-on tab would mostly open an empty grid. Until 2026-11-11 it had no
  // tab at all, so `javis.crm`, the one bundle in the Store, could not be found or installed from this page.
  //
  // Icon lấy ĐÚNG icon trang tương ứng ở thanh bên (`console.js` VIEW_ICON), không chọn lại
  // cho đẹp: người dùng nhận ra "cái này là kỹ năng" bằng hình họ đã thấy hàng ngày.
  // `nhan` giữ KHOÁ từ điển chứ không giữ chữ: bảng này dựng lúc nạp file, sớm hơn lúc từ
  // điển về, nên chỗ VẼ mới tra bằng tw().
  const LOAI = {
    agent:     { nhan: "store.kind.agent",     icon: "bot",      trang: "workspace" },
    skill:     { nhan: "store.kind.skill",     icon: "puzzle",   trang: "skills" },
    workflow:  { nhan: "store.kind.workflow",  icon: "workflow", trang: "workspace" },
    tool:      { nhan: "store.kind.tool",      icon: "toolbox",  trang: "plugins" },
    connector: { nhan: "store.kind.connector", icon: "plug",     trang: "mcp" },
    bundle:    { nhan: "store.kind.bundle",    icon: "package",  trang: "" },
    // Recommended (0.370.0, "Recommended repos" until 0.376.0): not a kind but a tab of its own, listing every Store entry that follows
    // its author's GitHub repo (`upstream`), whatever its kind. It only shows when the Store has one.
    repo:      { nhan: "store.kind.repo",      icon: "git-branch", trang: "" },
    // All (owner, 2026-11-16: "the Store must have an All tab, to see every app, skill and workflow, easy to
    // search"): not a kind either. Always the first tab, it lists every pack, so its search box covers the whole
    // Store and nobody has to guess a pack's kind before looking for it.
    all:       { nhan: "store.kind.all",       icon: "package",    trang: "" },
  };
  const THU_TU_LOAI = ["agent", "skill", "workflow", "tool", "connector"];
  const theoGoc = g => !!(g && g.upstream && g.upstream.repo);
  const trongTab = (g, loai) => loai === "all" ? true
    : loai === "repo" ? theoGoc(g) : (g.kind || "bundle") === loai;
  // The tabs to draw for this catalog, in screen order: All always first, then Recommended, and Bundle last, those
  // two only when they have a pack.
  const tabKinds = ds => ["all"].concat(ds.some(theoGoc) ? ["repo"] : [], THU_TU_LOAI,
    ds.some(g => trongTab(g, "bundle")) ? ["bundle"] : []);

  // Trần dung lượng tệp .zip, do server nói (`/packs` trả `max_mb`). Giữ ở module để hộp thoại
  // chọn tệp nói đúng con số ngay cả khi nó mở lại sau một lần lỗi, lúc không còn `d` trong tay.
  let _maxMb = 25;
  // Folder the installs land in (`/packs` returns `dir`), told in the (i) of the .zip dialog.
  let _thuMuc = "";

  // Loại được chọn sẵn khi mở kho. `moKho()` đặt, `render()` lấy rồi XOÁ ngay - nó là ý định
  // của MỘT lần bấm tab, không phải trạng thái của trang.
  let _loaiCho = "";
  // Từ khoá điền sẵn vào ô tìm, cùng vòng đời với `_loaiCho`: đặt một lần rồi xoá ngay.
  let _timCho = "";
  // "Open on the has-an-update group", same life as `_loaiCho`. The bell's "Store has updates" notice sets "Có bản mới" so the
  // owner lands on just the packs to update (2026-11-23), not on the whole Store.
  let _openUpdatesNext = false;
  // Trang đã dẫn người dùng sang kho, để vẽ nút quay lại. `null` = vào thẳng từ thanh bên.
  //
  // HAI biến chứ không một, và đây là lý do: `_veTrang` là ý định của MỘT lần bấm tab, còn
  // `_veLuot` là đường về của LƯỢT đang mở - nó phải sống qua mọi lần vẽ lại, vì trang tự vẽ
  // lại sau mỗi lần cài, gỡ hay bật tắt.
  //
  // Gộp làm một thì hoặc nút biến mất ngay sau khi cài xong một món (đúng lúc cần nó nhất),
  // hoặc nó dính lại: bấm tab từ trang Kỹ năng, rời đi, rồi vào kho từ THANH BÊN - và thấy
  // một cái nút "Quay lại Kỹ năng" trỏ về nơi mình không hề đi ra. Ca thứ hai trước 0.55.37
  // không xảy ra được vì kho không có mặt trên thanh bên; giờ có rồi.
  let _veTrang = null;
  let _veLuot = null;


  function vaultTom(v) {
    // Tóm tắt "gói này thêm gì vào bộ não", dạng "2 trợ lý, 1 kỹ năng".
    const TEN = { agents: "store.vault.agents", workflows: "store.vault.workflows",
                  skills: "store.vault.skills" };
    return Object.keys(TEN)
      .filter(k => ((v || {})[k] || []).length)
      .map(k => tw(TEN[k], { count: v[k].length }));
  }

  // ---- Màn hình xác nhận trước khi cài, vẽ hoàn toàn từ kết quả /packs/inspect ----
  //
  // Trật tự đọc được đặt cứng, vì đây là màn hình duy nhất trong app nơi người dùng đồng ý cho
  // mã lạ chạy trong máy chủ của họ: đây là gói gì → nó đến từ tệp nào và vân tay ra sao → nó
  // chạm vào đâu trong máy → cảnh báo → rồi mới tới hai cái nút.
  //
  // `tuTep` là hàm quay về bước chọn tệp. Có khi cài từ kho thì không có nó, và chân hộp hiện
  // "Huỷ" thay cho "Chọn tệp khác".
  //
  // `tuy` (0.73.0) cho lối vào từ chỗ khác ngoài trang kho, như "vừa quét QR Zalo xong thì mời cài gói
  // Zalo": `sauKhiCai(r)` thay cho việc vẽ lại trang kho vào `el`.
  //
  // Installed means on (owner, 2026-12-20): this screen has no "turn on after install" switch any more and
  // the Install button always sends `enable: true`. The code warning above is the consent; a pack the owner
  // does not want running is uninstalled, not left installed and off.
  function manHinhDongY(d, el, tuTep, tuy) {
    tuy = tuy || {};
    const coMa = d.tier === "code";
    const py = (d.py_files || []);
    const kn = (d.connectors || []);
    // Inbox channels the pack adds: file stem only ("channels/zernio.py" -> "zernio").
    const packChannels = (d.channels || []).map(x => String(x).replace(/^.*\//, "").replace(/\.py$/, ""));
    const vt = vaultTom(d.vault);
    // Mỗi ô trong bảng là MỘT câu hỏi người cài thật sự hỏi, nên ô nào không có câu trả lời
    // thì biến mất chứ không hiện một dòng trống.
    const o = (nhan, gt, phu, rong) =>
      '<div class="pkm-o' + (rong ? " rong" : "") + '"><div class="pkm-o-nhan">' + nhan + '</div>'
      + gt + (phu ? '<div class="pkm-o-phu">' + phu + '</div>' : "") + '</div>';
    const bang = [
      o(tw("store.inspect.file"), '<div class="pkm-o-gt">'
        + esc(d.filename || tw("store.inspect.file_fallback"))
        + ' <span class="nhe">· ' + co(d.size) + '</span></div>'),
      o(tw("store.inspect.sha"),
        '<div class="pkm-o-ma">' + esc((d.sha256 || "").slice(0, 20)) + '…</div>',
        tw("store.inspect.sha_note")),
      kn.length ? o(tw("store.inspect.add_conn"),
        '<div class="pkm-o-gt">' + tw("store.inspect.conn_count", { count: kn.length }) + ' '
        + kn.map(x => '<code>' + esc(x) + '</code>').join(", ") + '</div>',
        tw("store.inspect.conn_note"), true) : "",
      // How name clashes and uninstall are handled: behind the (i) on the label.
      vt.length ? o(tw("store.inspect.add_vault") + infoBtn(),
        '<div class="pkm-o-gt">' + vt.join(", ") + '</div>'
        + infoBody(esc(tw("store.inspect.vault_note"))), "", true) : "",
    ].filter(Boolean).join("");

    modal(
      pkmDau(d, esc(nn(d.name, d.id))
          + (d.version ? '<span class="pkm-ver">v' + esc(d.version) + '</span>' : ""),
        '<code>' + esc(d.id) + '</code>'
          + (d.author && d.author.name
              ? ' · ' + tw("store.inspect.author", { ten: esc(d.author.name) }) : ""))
      + '<div class="pkm-than">'
      + (nn(d.description) ? '<p class="pkm-mota">' + esc(nn(d.description)) + '</p>' : "")
      + '<div class="pkm-bang">' + bang + '</div>'
      + (d.da_cai
          ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("info")
            + tw("store.inspect.already.title") + '</div><div>'
            + tw("store.inspect.already.body",
                 { ver: '<b>' + esc(d.da_cai.version || "?") + '</b>' })
            + '</div></div>' : "")
      // Vá bảo mật 2026-11-05: gói khai `replaces` sẽ gỡ gói cũ và nhận dữ liệu plugin của nó. Màn hình đồng ý
      // trước đây chỉ nói "đang chạy bản X", người cài không biết gói nào bị thay.
      + (Array.isArray(d.replaces) && d.replaces.length
          ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("info")
            + tw("store.inspect.replaces.title") + '</div><div>'
            + tw("store.inspect.replaces.body",
                 { ids: d.replaces.map(function (x) { return '<code>' + esc(x) + '</code>'; }).join(", ") })
            + '</div></div>' : "")
      + (d.warning
          ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("info")
            + tw("store.inspect.skipped.title") + '</div><div>' + esc(d.warning)
            + '</div></div>' : "")
      // Gói chưa qua review của người phát hành kho: nói dài hơn một dòng. Không chặn - ai tin
      // nguồn nào là lựa chọn của người cài - nhưng họ phải biết mình đang chọn gì.
      // E3a: Javis trusts a signing key and this pack carries no signature by it (a zip or a link the store does
      // not list). Allowed, but never silently.
      + ((d.signature && d.signature.state === "unverified")
          ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("info")
            + tw("store.inspect.unverified.title") + '</div><div>'
            + tw("store.inspect.unverified.body") + '</div></div>' : "")
      + ((d._tin && d._tin.verified === false)
          ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("info")
            + tw("store.inspect.community.title") + '</div><div>'
            + tw("store.inspect.community.body") + '</div></div>' : "")
      // A pack channel talks to customers under the shop's name: say what it may do before the code warning,
      // one plain line per power, so "runs code" is never the only thing the owner reads.
      + (packChannels.length
          ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("inbox")
            + tw("store.inspect.channel.title", { name: packChannels.map(x => '<code>' + esc(x) + '</code>').join(", ") })
            + '</div><ul class="pkm-ds">'
            + [tw("store.inspect.channel.inbox"), tw("store.inspect.channel.customers"),
               tw("store.inspect.channel.webhook"), tw("store.inspect.channel.code")]
                .map(x => '<li>' + x + '</li>').join("")
            + '</ul></div>' : "")
      // Khối cảnh báo cho gói có mã: KHÔNG gập được, không icon ổ khoá, không làm mềm chữ.
      // `permissions` trong manifest là lời khai của tác giả, không có tầng nào chặn, và
      // `min_mode` chỉ giới hạn cái MODEL được gọi chứ không giới hạn cái mã làm được.
      //
      // Từ 0.64.70 bỏ ô "gõ đúng mã gói": chủ app thấy nó chỉ thêm một bước gõ máy móc mỗi lần
      // cập nhật mà không làm ai đọc cảnh báo kỹ hơn. Cảnh báo vẫn hiện nguyên và nút Huỷ vẫn
      // nhận tiêu điểm mặc định.
      + (coMa
        ? '<div class="pkm-canh do"><div class="pkm-canh-tieu">' + ic("triangle-alert")
          + tw("store.inspect.code.title") + '</div>'
          + '<div>' + tw("store.inspect.code.body") + '</div>'
          + (py.length
              ? '<div class="pkm-o-phu">' + tw("store.inspect.code.files") + ' '
                + py.slice(0, 12).map(x => '<code>' + esc(x) + '</code>').join(", ")
                + (py.length > 12
                    ? " " + tw("store.inspect.code.more", { count: py.length - 12 }) : "")
                + '</div>' : "")
          + '</div>' : "")
      + '</div>'
      + '<div class="pkm-chan"><span class="mp-note" id="pkNote"></span>'
      + '<button class="mp-btn" ' + (tuTep ? 'id="pkKhac"' : 'data-act="close"') + '>'
      + (tuTep ? tw("store.pick_other_file") : tw("common.cancel")) + '</button>'
      + '<button class="mp-btn primary" id="pkCai">' + tw("store.inspect.install_btn")
      + '</button></div>', true);

    // Nút bên TRÁI (huỷ / chọn tệp khác) nhận tiêu điểm mặc định: Enter theo quán tính không
    // được phép là "đồng ý cài mã lạ".
    const trai = document.querySelector("#packModal .pkm-chan .mp-btn");
    if (trai) trai.focus();
    const khac = document.getElementById("pkKhac");
    if (khac) khac.onclick = tuTep;
    const note = document.getElementById("pkNote");
    document.getElementById("pkCai").onclick = async () => {
      note.textContent = tw("store.installing");
      const r = await postJson("/packs/install", {
        staging_id: d.staging_id, consent_sha256: d.sha256,
        enable: true,
        source: d.source || { kind: "zip" },
        // Brain ĐANG MỞ. `currentBrainPath` là hàm toàn cục mà app.js phơi ra và cả
        // console.js lẫn chat-render.js đều dùng - đi qua nó thay vì tự đoán chỗ khác.
        brain: (typeof currentBrainPath === "function" ? currentBrainPath() : "") || "brain",
      });
      if (!r || !r.ok) {
        note.textContent = (r && r.error) || tw("store.install_failed");
        return;
      }
      dong();
      if (typeof tuy.sauKhiCai === "function") tuy.sauKhiCai(r);
      else {
        // Updated from the update list: come back to it, for the packs still waiting.
        _openUpdatesNext = !!d._tin && coBanMoi(d._tin) && inUpdatesGroup();
        veLai(el);
      }
      baoDoiTen(d, r);
    };
  }

  // The brain already had an item with this name (the user renamed or edited the pack's copy, then
  // uninstalled and installed again). The pack's copy went in under a new name: say which, or the user
  // looks for the old name on the Partners page and thinks the install did nothing.
  function baoDoiTen(d, r) {
    const ds = ((r && r.vault) || {}).doi_ten || [];
    if (!ds.length) return;
    modal(pkmDau(d, esc(tw("store.installed_renamed.title")), esc(nn(d.name, d.id)))
      + '<div class="pkm-than"><p class="pkm-mota">' + esc(tw("store.installed_renamed.body")) + '</p><ul>'
      + ds.map(x => '<li>' + tw("store.installed_renamed.row",
          { goc: '<code>' + esc(x.goc || "") + '</code>', moi: '<code>' + esc(x.slug || "") + '</code>' }) + '</li>').join("")
      + '</ul></div><div class="pkm-chan"><button class="mp-btn primary" data-act="close">'
      + tw("common.close") + '</button></div>', true);
  }

  async function tuUrl(el, url, expect, tin, tuy) {
    // Tải từ kho hay từ link đều dừng ở bước SOI rồi mở đúng màn hình xác nhận như tệp tải
    // lên. Đường từ kho về máy không được phép ngắn hơn đường từ tệp: cùng một thứ để đọc,
    // cùng một chốt dấu vân tay.
    dangCho(tw("store.downloading.title"), tw("store.downloading.body"));
    const d = await postJson("/packs/install-url", { url: url, expect_sha256: expect || "" });
    if (d && !d.ok && d.license) return licenseError(tin, d);
    if (!d || !d.ok) {
      manHinhLoi(tw("store.install_from_store"),
        (d && d.error) || tw("store.download_failed"), d && d.stage);
      return;
    }
    d._tin = tin || null;
    manHinhDongY(d, el, null, tuy);
  }

  // Mở thẳng màn hình đồng ý cài của MỘT gói trong kho, theo id, từ bất kỳ trang nào (0.73.0).
  // Lối vào đầu tiên: quét QR Zalo xong thì mời cài `javis.zalo`, vì ba tool Zalo mở rộng đã rời
  // app sang kho. Đi qua ĐÚNG đường cài từ kho (`tuUrl`: tải, soi, hiện mã, chốt vân tay), không
  // có đường tắt nào cài mà người dùng chưa thấy màn hình này.
  //
  // Trả "da_cai" khi gói đã cài và đang bật (không mở gì), "da_tat" khi đã cài nhưng đang tắt
  // (thẻ của gói trên trang kho có nút Bật), "khong_co" khi kho không có gói đó, "mo" khi
  // đã mở màn hình đồng ý.
  async function caiGoiKho(id, tuy) {
    tuy = tuy || {};
    let ds;
    try { ds = await (await fetch("/packs/store" + brainQuery("?"))).json(); } catch (e) { ds = null; }
    if (ds && ds.need_password) return "need_password";   // no sign-in password yet: say so, not "not found"
    const g = ((ds && ds.packs) || []).find(x => x && x.id === id && x.nguon !== "app");
    if (!g || !g.download || !g.download.url) return "khong_co";
    if (g.installed) return g.enabled === false ? "da_tat" : "da_cai";
    const el = tuy.el || document.createElement("div");
    await tuUrl(el, g.download.url, g.download.sha256, g, tuy);
    return "mo";
  }

  // ---- Update every installed pack in one go (2026-12-14) ----
  //
  // The banner lists what can be updated; before this each pack had to be opened, read and confirmed on its own,
  // so five updates were five rounds of the same screen. "Update all" asks ONCE, on a list of every pack, then runs
  // the same two server steps as a single update for each pack, in order: `/packs/install-url` (download, inspect,
  // fingerprint checked against the catalog) and `/packs/install` (commit with that fingerprint as the consent). No
  // new server route and no shorter path.
  //
  // The one confirm covers what the list shows for each pack, taken from the catalog: old and new version, whether
  // it runs code, whether it adds an inbox channel, and which installed pack it replaces. `updateGuard` stops a
  // pack whose download goes beyond that (another id, another fingerprint, code where the catalog said data only, a
  // channel the catalog did not list, another pack replaced): that one is left alone and the owner updates it from
  // its own card, where the full screen shows what it runs.
  //
  // Two kinds of pack are never updated from here, and the list says so before the confirm: one with no
  // fingerprint in the catalog, and one whose assistants and skills live in another brain than the one open
  // (installing writes into the open brain, which the single screen spells out and a list of many cannot).
  //
  // On/off state: a pack keeps its own. A pack that REPLACES another one is sent with `enable: false`, so the
  // server's rule decides (`pack_install._bat_sau_cai`: the old pack's state carries over only for the official
  // store's own release); a store someone else configured cannot have its replacement switched on by this list.
  function updatePlan(packs) {
    return (packs || []).filter(coBanMoi).map(g => {
      const dl = g.download || {};
      return { id: String(g.id || ""), name: nn(g.name, g.id), from: String(g.installed_version || ""),
               to: String(g.version || ""), code: g.tier === "code", url: String(dl.url || ""),
               sha256: String(dl.sha256 || ""), enabled: g.enabled !== false,
               replaces: String(g.replaces_installed || ""),
               // null: a catalog entry cached before the server sent this field (see `freshForUpdateAll`).
               channels: Array.isArray((g.provides || {}).channels) ? g.provides.channels.map(String) : null,
               otherBrain: !!g.add_to_brain, brainName: String(g.items_brain || ""), pack: g };
    });
  }

  // "" when the pack may be updated from the list, otherwise why not (a short code). With no `d` it answers what
  // is known before any download; with the inspected download `d` it checks that `d` is the pack the list showed.
  function updateGuard(item, d) {
    if (!item.url || !item.sha256) return "no_fingerprint";
    if (item.otherBrain) return "other_brain";
    if (!d) return "";
    if (String(d.id || "") !== item.id) return "other_id";
    if (String(d.sha256 || "") !== item.sha256) return "other_file";
    if (d.tier === "code" && !item.code) return "runs_code";
    if ((d.replaces || []).some(x => x !== item.replaces)) return "replaces_other";
    const stem = x => String(x).replace(/^.*\//, "").replace(/\.py$/, "");
    const got = (d.channels || []).map(stem);
    // The catalog in hand does not say which channels the pack has, so the list could not show them.
    if (got.length && !item.channels) return "stale_catalog";
    if (got.some(x => !item.channels.includes(x))) return "adds_channel";
    return "";
  }

  // The words for a pack the list leaves alone.
  function updateSkipText(item, why) {
    if (why === "other_brain") return tw("store.update_all.other_brain", { brain: item.brainName || "?" });
    if (why === "stale_catalog") return tw("store.update_all.stale_catalog");
    return tw("store.update_all.needs_review");
  }

  // A catalog cached before the server listed each pack's inbox channels is fetched again before the list is
  // drawn: the list has to show the channels, and the guard checks the download against them.
  async function freshForUpdateAll(packs) {
    if ((packs || []).every(g => Array.isArray((g.provides || {}).channels))) return packs;
    try {
      const d = await (await fetch("/packs/store?refresh=1" + brainQuery("&"))).json();
      if (d && d.ok) { markPaid(d); _kho.dl = d; return (d.packs || []).filter(coBanMoi); }
    } catch (e) { /* no fresh catalog: the list is drawn from what is in hand, the guard stays strict */ }
    return packs;
  }

  // Runs the plan one pack at a time. `onStep(i, state, info)` with state "run" | "done" | "fail"; `post` is
  // `postJson` (a test passes its own). One failed pack does not stop the others. Returns one row per pack.
  async function runUpdateAll(plan, onStep, post, brain) {
    const send = post || postJson;
    const step = onStep || function () {};
    const out = [];
    for (let i = 0; i < plan.length; i++) {
      const it = plan[i];
      const fail = (error, review) => {
        const row = { id: it.id, ok: false, error: error, review: !!review };
        out.push(row); step(i, "fail", row);
      };
      const before = updateGuard(it, null);
      if (before) { fail(updateSkipText(it, before), true); continue; }
      step(i, "run", null);
      const d = await send("/packs/install-url", { url: it.url, expect_sha256: it.sha256 });
      if (!d || !d.ok) { fail((d && d.error) || tw("store.download_failed")); continue; }
      const why = updateGuard(it, d);
      if (why) { fail(updateSkipText(it, why), true); continue; }
      const r = await send("/packs/install", {
        staging_id: d.staging_id, consent_sha256: d.sha256,
        enable: it.replaces ? false : it.enabled,
        source: d.source || { kind: "zip" }, brain: brain || "brain",
      });
      if (!r || !r.ok) { fail((r && r.error) || tw("store.install_failed")); continue; }
      const row = { id: it.id, ok: true, renamed: ((r.vault || {}).doi_ten || []),
                    // It was on and the server left the new version off (a replacement from another store).
                    off: it.enabled && r.enabled === false, warning: String(d.warning || "") };
      out.push(row); step(i, "done", row);
    }
    return out;
  }

  // The mark at the end of a row. An icon alone says nothing to a screen reader, so each carries its words.
  const UPDATE_STATE_KEY = { run: "store.update_all.st.run", done: "store.update_all.st.done",
                             fail: "store.update_all.st.fail" };
  function updateRowState(state) {
    const mark = (cls, inner) => '<span class="' + cls + '" role="img" aria-label="'
      + esc(tw(UPDATE_STATE_KEY[state])) + '">' + inner + '</span>';
    if (state === "run") return mark("pkm-quay", "");
    if (state === "done") return mark("pkm-upd-ok", ic("check"));
    if (state === "fail") return mark("pkm-upd-bad", ic("triangle-alert"));
    return "";
  }

  function showUpdateAll(el, host, packs) {
    const plan = updatePlan(packs);
    if (!plan.length) return;
    const skip = plan.map(x => updateGuard(x, null));
    const nRun = skip.filter(x => !x).length;
    const nCode = plan.filter((x, i) => x.code && !skip[i]).length;
    const hasChannel = plan.some((x, i) => (x.channels || []).length && !skip[i]);
    let running = false, finished = false;
    const m = modal(pkmDau(null, esc(tw("store.update_all.btn")),
        esc(tw("store.updates_count", { count: plan.length }) + " " + tw("store.updates_tail")))
      + '<div class="pkm-than">'
      + '<ul class="pkm-upd-list">' + plan.map((x, i) =>
          '<li class="pkm-upd-row' + (skip[i] ? " skip" : "") + '" data-upd-row="' + i + '">' + veAvatar(x.pack)
          + '<div class="pkm-upd-chu"><div class="pkm-upd-ten">' + esc(x.name) + '</div>'
          // The marks sit on the version line: a long name then wraps without pushing them around.
          + '<div class="pkm-upd-ver">' + esc(x.from) + ' ' + ic("arrow-right") + ' <b>' + esc(x.to) + '</b>'
          + (x.code ? ' <span class="kho-chip-ma">' + tw("store.tier.code") + '</span>' : "")
          + ((x.channels || []).length ? ' <span class="kho-chip-ma">' + tw("store.update_all.channel") + '</span>' : "")
          + '</div>'
          // What else the confirm covers for this pack, said before the button: the pack it replaces, or why
          // this list leaves it alone.
          + (x.replaces && !skip[i]
              ? '<div class="pkm-upd-info">' + tw("store.update_all.replaces",
                  { id: '<code>' + esc(x.replaces) + '</code>' }) + '</div>' : "")
          + (skip[i] ? '<div class="pkm-upd-info">' + esc(updateSkipText(x, skip[i])) + '</div>' : "")
          + '<div class="pkm-upd-note" data-upd-note></div></div>'
          + '<div class="pkm-upd-st" data-upd-st></div></li>').join("") + '</ul>'
      + (nCode
          ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("triangle-alert")
            + esc(tw("store.update_all.code.title", { count: nCode })) + infoBtn() + '</div>'
            + infoBody(esc(tw("store.update_all.code.body"))
                + (hasChannel ? '<br><br>' + esc(tw("store.update_all.channel.body")) : "")) + '</div>'
          : "")
      + '<div class="pkm-upd-keep">' + esc(tw("store.update_all.keep_state")) + '</div>'
      + '</div>'
      + '<div class="pkm-chan"><span class="mp-note" id="pkUpdNote"></span>'
      + '<button class="mp-btn" id="pkUpdAllCancel">' + tw("common.cancel") + '</button>'
      + (nRun ? '<button class="mp-btn primary" id="pkUpdAllGo">'
          + esc(tw("store.update_all.go", { count: nRun })) + '</button>' : "")
      + '</div>', true);

    const note = document.getElementById("pkUpdNote");
    const go = document.getElementById("pkUpdAllGo");
    const cancel = document.getElementById("pkUpdAllCancel");
    // While packs are being installed the dialog cannot be closed: the run goes on either way, and a closed
    // dialog would hide which pack failed. After the run closing redraws the Store from fresh data.
    const close = () => {
      if (running) return;
      dong();
      if (finished) redrawGrid(el, host);
    };
    m.querySelectorAll('[data-act="close"]').forEach(b => b.onclick = close);
    m.onclick = (e) => { if (e.target === m) close(); };
    cancel.onclick = close;
    cancel.focus();     // Enter out of habit must not be "yes, install"
    if (!go) return;

    go.onclick = async () => {
      if (running || finished) return;
      running = true;
      go.disabled = true; cancel.disabled = true;
      m.querySelectorAll('[data-act="close"]').forEach(b => { b.disabled = true; });
      const row = i => m.querySelector('[data-upd-row="' + i + '"]');
      let nth = 0;
      const rows = await runUpdateAll(plan, (i, state, info) => {
        const li = row(i);
        if (!li) return;
        if (skip[i]) return;      // its row already says why it is left alone
        li.className = "pkm-upd-row " + state;
        li.querySelector("[data-upd-st]").innerHTML = updateRowState(state);
        const nt = li.querySelector("[data-upd-note]");
        if (state === "run") {
          nth += 1;
          note.textContent = tw("store.update_all.running", { i: nth, n: nRun });
          if (li.scrollIntoView) li.scrollIntoView({ block: "nearest" });
        } else if (state === "fail") nt.textContent = info.error;
        else if (state === "done") {
          const said = [];
          if (info.off) said.push(esc(tw("store.update_all.now_off")));
          if (info.warning) said.push(esc(info.warning));
          if (info.renamed.length) said.push(info.renamed.map(x => tw("store.installed_renamed.row",
            { goc: '<code>' + esc(x.goc || "") + '</code>', moi: '<code>' + esc(x.slug || "") + '</code>' })).join(", "));
          nt.innerHTML = said.join("<br>");
        }
      }, null, (typeof currentBrainPath === "function" ? currentBrainPath() : "") || "brain");
      running = false; finished = true;
      const ok = rows.filter(x => x.ok).length;
      note.textContent = ok === rows.length
        ? tw("store.update_all.result_ok", { count: ok })
        : tw("store.update_all.result_mixed", { ok: ok, total: rows.length });
      note.className = "mp-note pkm-upd-done" + (ok === rows.length ? "" : " mixed");
      m.querySelectorAll('[data-act="close"]').forEach(b => { b.disabled = false; });
      go.style.display = "none";
      cancel.disabled = false;
      cancel.textContent = tw("common.close");
      cancel.className = "mp-btn primary";
      cancel.focus();
    };
  }

  // ---- Gỡ một connector ĐI KÈM APP khỏi kho Kết nối ----
  //
  // Ba bước, và bước nào cũng cần thiết: hỏi server xem cái gì sắp dừng (`plan`), hỏi NGƯỜI
  // DÙNG một câu đọc được, rồi mới gỡ.
  //
  // Trước 0.55.36 đường này gỡ THẲNG khi connector chưa có kết nối nào - một cú bấm nhầm vào
  // dấu × bé ở góc thẻ là dịch vụ biến khỏi kho, không ai hỏi câu nào. Câu hỏi chỉ hiện đúng
  // trong ca đã có kết nối chạy, tức là ca hiếm hơn, còn ca thường thì im lặng.
  //
  // Dùng chung cho cả thẻ trong kho lẫn dấu × trên trang Ứng dụng - hai lối vào một hành động
  // thì phải hỏi y hệt nhau. Vì thế nó nằm ở `window.JavisPacks`.
  async function goApp(ten, id) {
    const p = await postJson("/connect/core-toggle", { id: id, off: true, plan: true });
    if (!p || !p.ok) {
      return { ok: false, error: (p && p.error) || tw("store.conn.read_failed") };
    }
    const kn = p.connections || [];
    const dongY = await hoi({
      tieu: tw("store.conn.remove_title", { ten: ten }),
      mau: "do", co: tw("proj.remove_short"), khong: tw("store.conn.keep"),
      canhTieu: kn.length
        ? tw("store.conn.will_stop", { count: kn.length })
        : tw("store.conn.sure"),
      than: (kn.length
        ? tw("store.conn.stop_body",
             { ten: "<b>" + kn.map(x => esc(x.label)).join(", ") + "</b>" })
        : tw("store.conn.gone_body")),
    });
    if (!dongY) return { ok: false, huy: true };
    const r = await postJson("/connect/core-toggle", { id: id, off: true, confirm: true });
    return { ok: !!(r && r.ok), error: (r && r.error) || tw("store.conn.remove_failed") };
  }

  // ---- Ảnh đại diện của một mục ----
  // Ưu tiên icon THẬT của mục (connector đi kèm app đều có logo). Không có thì icon của loại trên
  // ô màu riêng theo id: đó là chỗ dựa của lưới, mắt nhận ra hàng nào là hàng nào trước khi đọc chữ.
  const MAU_AVATAR = ["#2563eb", "#e8590c", "#0f766e", "#16a34a", "#7c3aed", "#0891b2",
                      "#ca8a04", "#dc2626", "#0d9488", "#db2777"];

  function mauTheoId(id) {
    let h = 0;
    for (let i = 0; i < String(id).length; i++) h = (h * 31 + String(id).charCodeAt(i)) >>> 0;
    return MAU_AVATAR[h % MAU_AVATAR.length];
  }

  function veAvatar(g) {
    // Thứ tự, đúng như `console.js iconInner` cho phần logo:
    //   đường dẫn/URL ảnh (logo hãng)  -> <img>
    //   tên icon Lucide                -> SVG trên ô màu nhạt
    //   trợ lý (agent)                 -> chân dung trợ lý y như trang Cộng sự (`JavisAvatar`)
    //   còn lại                        -> icon của LOẠI (skill = mảnh ghép, quy trình, công cụ...)
    //
    // `ic()` KHÔNG tự nhận đường dẫn (đó là việc của `iconInner`), nên bỏ nhánh <img> là mọi
    // logo hãng hiện thành dấu hỏi - đúng lỗi thấy trên màn hình bản dựng đầu.
    //
    // 0.376.0: ô chữ cái đậm màu ("Su", "LP") bị chủ repo chê là xấu và không nói lên gì. Giờ ô là
    // icon của đúng loại năng lực, màu riêng theo id nhưng nhạt nền, nên lưới đọc ra ngay đâu là
    // skill, đâu là trợ lý, mà các thẻ cạnh nhau vẫn khác màu.
    const src = String((g && g.icon) || "");
    if (/^(https?:|\/)/.test(src)) {
      return '<div class="kho-ava kho-ava-img"><img src="' + esc(src)
        + '" alt="" loading="lazy"></div>';
    }
    const kind = (g && g.kind) || "bundle";
    const A = typeof window !== "undefined" && window.JavisAvatar;
    if (kind === "agent" && A && A.html && window.JavisPet) {
      try { return '<div class="kho-ava kho-ava-agent">' + A.html({ slug: g.id || "" }, 40) + '</div>'; }
      catch (e) { /* the mascot library is not ready: fall back to the kind icon */ }
    }
    const coIcon = src && window.Icons && window.Icons.has && window.Icons.has(src);
    const ten = coIcon ? src : (LOAI[kind] || LOAI.bundle).icon;
    return '<div class="kho-ava kho-ava-ic" style="--kho-mau:' + mauTheoId(g.id) + '">' + ic(ten) + '</div>';
  }

  // ---- Nút trên thẻ ----
  // Bốn tình huống, và chúng KHÔNG cùng một hành động bên dưới. Mục tải từ kho thì cài là tải
  // về rồi qua màn hình xác nhận, gỡ là trình gỡ gói. Connector đi kèm app thì không tải gì cả,
  // "gỡ" chỉ là ghi vào sổ đã-gỡ (`core_off`) để nó biến khỏi kho Kết nối - tệp trong `system/`
  // không hề bị đụng, vì cây code là read-only trên Docker và bị `git pull` ghi đè trên bản
  // native. Trộn hai thứ này làm một là gỡ nhầm hoặc gỡ hụt.
  // Gói ĐÃ CÀI mà kho đang công bố số hiệu khác. Một hàm dùng chung cho cả nút, thẻ, bộ đếm
  // và bộ lọc: trước 0.55.42 phép so này chỉ nằm trong `nutThe`, nên cái nút "Có bản mới" là
  // thứ DUY NHẤT trong toàn giao diện biết chuyện đó - không đếm được, không lọc được, và
  // không thấy được từ tab khác.
  //
  // So bằng KHÁC chứ không phải LỚN HƠN, có chủ ý: kho là nguồn sự thật về bản đang phát
  // hành, nên một gói bị RÚT về bản cũ (bản mới hỏng) cũng phải kéo lại được. So kiểu lớn hơn
  // sẽ khoá người dùng ở đúng cái bản vừa bị rút.
  //
  // Connector đi kèm app không bao giờ tính: chúng không tải từ đâu cả (`download.url` rỗng).
  // The brain open now, as a query string for the Store routes (#1308): a pack's assistants and skills live in ONE
  // brain, and the server says so when that is not this one.
  function brainQuery(prefix) {
    const b = (typeof currentBrainPath === "function" ? currentBrainPath() : "") || "";
    return b ? prefix + "brain=" + encodeURIComponent(b) : "";
  }

  function coBanMoi(g) {
    return !!(g && g.nguon !== "app" && g.installed && g.installed_version && g.version
              && g.installed_version !== g.version);
  }

  function nutThe(g) {
    const moi = coBanMoi(g);
    if (g.nguon === "app") {
      return g.installed
        ? { nhan: tw("store.btn.remove_from_javis"), lop: "kho-btn kho-btn-go", act: "coreoff" }
        : { nhan: tw("store.btn.reinstall"), lop: "kho-btn kho-btn-chinh", act: "coreon" };
    }
    if (moi) {
      // `short`: the words on the button. The status line of the card and of the window already says both versions.
      return { nhan: tw("store.btn.update_to", { ver: esc(g.version) }), short: tw("store.btn.update"),
               lop: "kho-btn kho-btn-chinh", act: "cai" };
    }
    // Installed in another brain, nothing of it in this one (16/11/2026): install it here too.
    if (g.installed && g.add_to_brain) {
      return { nhan: tw("store.btn.add_to_brain"), lop: "kho-btn kho-btn-chinh", act: "addbrain", bat: true };
    }
    if (g.installed) {
      return { nhan: tw("store.btn.uninstall"), lop: "kho-btn kho-btn-go", act: "go", bat: true };
    }
    return { nhan: tw("store.btn.install"), lop: "kho-btn kho-btn-chinh", act: "cai" };
  }

  // Dòng trạng thái dưới mô tả. Nói ĐỦ HAI SỐ khi có bản mới, vì "đang chạy cái gì" và "kho
  // có cái gì" là hai câu hỏi khác nhau và người dùng cần cả hai để quyết định có bấm không.
  function dongDaCai(g) {
    // Owner report 2026-11-04: the user deleted the pack's agents in the app, so the server stopped
    // calling it installed. Say why the card offers Install again.
    if (!g.installed) {
      return g.removed_from_brain
        ? '<div class="kho-daicai">' + ic("info") + ' ' + tw("store.removed_from_brain") + '</div>' : "";
    }
    if (g.nguon === "app" || !g.installed_version) {
      return '<div class="kho-daicai">' + ic("check") + ' ' + tw("store.installed_here")
        + '</div>' + dongBrainKhac(g);
    }
    if (coBanMoi(g)) {
      return '<div class="kho-daicai moi">' + ic("arrow-up") + ' '
        + tw("store.running_store_has",
             { cai: esc(g.installed_version), kho: esc(g.version) }) + '</div>' + dongBrainKhac(g);
    }
    return '<div class="kho-daicai">' + ic("check") + ' '
      + tw("store.installed_latest", { ver: esc(g.installed_version) }) + '</div>' + dongBrainKhac(g);
  }

  // #1308: installed for the machine, but the pack's assistants and skills are only in another brain.
  function dongBrainKhac(g) {
    return g.items_brain
      ? '<div class="kho-daicai">' + ic("info") + ' '
        + tw("store.items_other_brain", { brain: esc(g.items_brain) }) + '</div>' : "";
  }

  // "Updated from the author" line: the author's GitHub repo as a link, and the day the Store last took a new
  // version from it. The repo is a plain owner/name (checked server-side in `packs_store._upstream`).
  function dongGoc(g) {
    if (!theoGoc(g)) return "";
    const u = g.upstream;
    return '<div class="prov-meta kho-goc">' + ic("git-branch") + ' ' + tw("store.upstream_follows")
      + ' <a href="https://github.com/' + esc(u.repo) + '" target="_blank" rel="noopener noreferrer">'
      + esc(u.repo) + '</a>'
      + (u.synced ? ' · ' + esc(tw("store.upstream_synced", { ngay: u.synced })) : "") + '</div>';
  }

  // `showKind`: the card says its kind. Only the All tab asks for it, the one place where the open tab does not.
  function theKho(g, showKind) {
    const lo = LOAI[g.kind] || LOAI.bundle;
    const paid = paidRows(g);
    // Số hiệu KHÔNG nằm ở đây khi gói đã cài. Dòng meta lấy `g.version` (số của KHO), nên thẻ
    // của một gói đã cài bản cũ hiện "v1.0.1" ngay trên dòng "Đã cài trên máy" - tức là nói
    // với người dùng rằng họ đang chạy 1.0.1, đúng lúc họ chạy 1.0.0. Gói đã cài thì để dòng
    // "Đã cài" kể chuyện phiên bản, một chỗ duy nhất và nói đủ cả hai số.
    const meta = [g.id, g.installed ? "" : (g.version ? "v" + g.version : ""),
                  (g.author && g.author.name) || ""].filter(Boolean).map(esc).join(" · ");
    // A description shows at most three lines and an ellipsis (`.kho-mo-ta`, 0.407.0); a long one
    // also gets the (i) on the name, which holds the full text.
    const moTa = nn(g.description);
    const dai = moTa.length > 90;
    return '<div class="cat-card kho-the" data-loai="' + esc(g.kind || "bundle") + '"'
      + ' data-nhom="' + esc(g.nhom || "") + '" data-ng="' + (g.verified ? "1" : "0") + '">'
      // Tags (0.390.0, owner): no kind tag (the open tab already says it) and no official/community
      // tag (community packs keep their own filter and their own warning on the confirm screen).
      // Of the tier only the exception shows: "Runs code", a small amber chip beside the group one.
      // "Data only" is most packs and the safe case, so a tag on every card would say nothing.
      // The title line keeps just the name and the (i).
      + '<div class="kho-dau">' + veAvatar(g)
      + '<span class="kho-chips">'
      + (g.tier === "code" ? '<span class="kho-chip-ma">' + tw("store.tier.code") + '</span>' : "")
      // A pack with no group already shows its kind in the group chip below: not twice.
      + (showKind === true && g.nhom ? '<span class="kho-nhom">' + esc(tw(lo.nhan)) + '</span>' : "")
      + '<span class="kho-nhom">' + esc(g.nhom ? nhanNhom(g.nhom, g.category_label) : tw(lo.nhan)) + '</span>'
      + '</span></div>'
      + '<div class="kho-ten">' + esc(nn(g.name, g.id))
      + (dai ? infoBtn() : "")
      + '</div>'
      + '<div class="cat-desc kho-mo-ta">' + esc(moTa) + '</div>'
      + (dai ? infoBody(esc(moTa)) : "")
      + '<div class="prov-meta">' + meta + '</div>'
      + dongGoc(g)
      + dongDaCai(g)
      + paid.link
      + '<div class="kho-nut">' + (paid.locked ? paid.main : mainButton(g))
      + '<button type="button" class="kho-btn kho-btn-phu" data-kho-act="details" data-kho-id="' + esc(g.id) + '">'
      + esc(tw("store.btn.details")) + '</button></div>'
      + '</div>';
  }

  // The one main button of a card (2026-12-28). Every card ends with the same row, this button and "See details", so a
  // pack with more to offer is as tall as the ones beside it; its code, its previous version and what it may do are in
  // the details window (openDetails).
  //
  // No on/off switch (owner, 2026-12-20): installed means on, and a pack nobody wants is uninstalled. Only a pack that
  // is off anyway (switched off before that change, an update that replaced a pack from another store, a Javis version
  // the pack does not support) gets Turn on, so it is never stuck off with no way back. There is no Turn off. While a
  // pack is off, Turn on is its main button and Uninstall waits in the details window.
  const isOff = (g, n) => !!(n.bat && g.enabled === false);
  function mainButton(g) {
    const n = nutThe(g);
    if (isOff(g, n)) return cardButton("kho-btn kho-btn-chinh", "bat", g, tw("cb.bat"));
    return cardButton(n.lop, n.act, g, n.short || n.nhan, n.short ? n.nhan : "");
  }
  function cardButton(cls, act, g, label, title) {
    return '<button class="' + cls + '" data-kho-act="' + act + '" data-kho-id="' + esc(g.id) + '"'
      + (title ? ' title="' + title + '"' : "") + '>' + label + '</button>';
  }

  // ---- The details window of a card (2026-12-28) ----
  //
  // Opens at once with what the catalog knows; for something on this machine the middle is read from
  // GET /packs/details. pack-details.js builds the body, this part owns the buttons: `wire` is the grid's own click
  // handler, so a button does here exactly what it does on the card.
  let _detailsTurn = 0;
  async function openDetails(g, wire, read) {
    const turn = ++_detailsTurn;
    const mine = () => turn === _detailsTurn && document.getElementById("pkDetails");
    const name = esc(nn(g.name, g.id));
    // An installed pack says its version in the status line right below.
    const ver = g.installed ? "" : g.version;
    const actions = detailsFoot(g);    // none for a paid pack with no shop link: its one button is in the body
    const m = modal(pkmDau(g, name + (ver ? '<span class="pkm-ver">v' + esc(ver) + '</span>' : ""),
        [(g.author && g.author.name) || "", g.nhom ? nhanNhom(g.nhom, g.category_label) : ""].filter(Boolean).map(esc).join(" · "))
      + '<div class="pkm-than pkd" id="pkDetails"></div>'
      + (actions ? '<div class="pkm-chan">' + actions + '</div>' : ""), true);
    const draw = (info) => {
      const box = mine();
      if (!box) return;
      box.innerHTML = detailsBody(g, info);
      wire(box);
      const again = box.querySelector("[data-details-retry]");
      if (again) again.onclick = load;
    };
    const load = async () => {
      draw(null);
      const r = await (read || getJson)("/packs/details?id=" + encodeURIComponent(g.replaces_installed || g.id)
        + (g.nguon === "app" ? "&app=1" : ""));
      // `installed: false` for a card that says installed: the server cannot see the pack either (packs switched off for
      // this server, a folder gone), so there is nothing to show but that.
      draw(r && r.ok && r.installed ? r : { failed: true });
    };
    const foot = m.querySelector(".pkm-chan");
    if (foot) wire(foot);
    // Not on this machine: only the catalog can speak, so there is nothing to wait for.
    if (g.installed || g.nguon === "app") await load();
    else draw(undefined);
  }

  function detailsBody(g, info) {
    const paid = paidRows(g);
    return window.JavisPackDetails.body(g, info, {
      esc: esc, tw: tw, ic: ic, nn: nn, infoBtn: infoBtn, infoBody: infoBody,
      status: dongDaCai(g), upstream: dongGoc(g), rollback: rollbackButton(g), license: paid.code, codeSaved: paid.saved,
    });
  }

  // The footer: the card's main button again, and Uninstall when that is not the main one. The main button comes last:
  // at the right edge on a computer, on top of the stack on a phone.
  function detailsFoot(g) {
    const n = nutThe(g);
    const paid = paidRows(g);
    const btn = (cls, act, label) => '<button type="button" class="mp-btn ' + cls + '" data-kho-act="' + act
      + '" data-kho-id="' + esc(g.id) + '">' + label + '</button>';
    const leave = n.act === "go" || n.act === "coreoff";
    const main = paid.locked ? paid.buy
      : isOff(g, n) ? btn("primary", "bat", tw("cb.bat"))
      : btn(leave ? "danger" : "primary", n.act, n.short || n.nhan);
    const other = g.nguon !== "app" && g.installed && (isOff(g, n) || !leave)
      ? btn("danger", "go", tw("store.btn.uninstall")) : "";
    // Off, and its assistants are in another brain: Turn on is the main button, this one stays in reach here.
    const here = isOff(g, n) && n.act === "addbrain" ? btn("", "addbrain", n.nhan) : "";
    return other + here + main;
  }

  // E3a: an update keeps the version it replaced. A rare action, so it sits in the details window, with the version it
  // goes back to.
  function rollbackButton(g) {
    if (!g || g.nguon === "app" || !g.installed || !g.previous_version) return "";
    return '<div class="kho-nut pkd-back">' + ic("history") + '<span><b>' + esc(tw("store.details.previous")) + '</b> v'
      + esc(g.previous_version) + '</span><button type="button" class="kho-btn kho-btn-phu kho-btn-lui" data-kho-act="lui"'
      + ' data-kho-id="' + esc(g.id) + '" aria-label="' + esc(tw("store.btn.rollback")) + '">' + ic("undo-2") + '<span>'
      + esc(tw("store.details.use_previous")) + '</span></button></div>';
  }

  // Asks once, then swaps the pack back (`POST /packs/rollback`). `post` and `ask` let a test stand in for the
  // server and the dialog. Returns the server answer, or {ok: false, huy: true} when the owner said no.
  async function rollbackPack(g, post, ask) {
    const name = nn(g.name, g.id);
    const yes = await (ask || hoi)({
      id: g.id, ten: name, icon: g.icon, phu: name,
      tieu: tw("store.rollback.title", { ver: g.previous_version || "?" }),
      canhTieu: tw("store.btn.rollback"),
      than: esc(tw("store.rollback.body", { cur: g.installed_version || "?" })),
      co: tw("store.rollback.yes"),
    });
    if (!yes) return { ok: false, huy: true };
    const r = await (post || postJson)("/packs/rollback", { id: g.replaces_installed || g.id });
    return r && r.ok ? r : { ok: false, error: (r && r.error) || tw("store.rollback_failed") };
  }

  // ---- Paid packs (2026-12-22) ----
  //
  // A pack the catalog marks `paid` (server: packs_store._paid) is sold by the Javis cloud. Until an activation code is
  // saved its card offers "Buy" (the shop, with this install's id and the way back here) and "Enter code" instead of
  // "Install". The code is saved once, as the Store token of api.javisos.com only (POST /packs/license-code); from then
  // "Install" and every update go the usual way and the server sends the code with each download. The page never gets
  // the code back: the catalog only says `license.code_saved`.
  const CODE_RE = /^JB-[A-Z0-9]{4}-[A-Z0-9]{4}$/;
  const RENEW_URL = "https://my.javisos.com/";
  const isPaid = g => !!(g && g.nguon !== "app" && g.paid && g.paid.product);

  // The code in its one written form (upper case, no spaces), or "" when it is not one.
  function licenseCode(raw) {
    const s = String(raw == null ? "" : raw).replace(/\s+/g, "").toUpperCase();
    return CODE_RE.test(s) ? s : "";
  }

  // A gift code (JAVIS-XXXX-XXXX-XXXX) in its one written form, however it was typed (case, spaces, dashes, without the
  // JAVIS part), or "". Same rule as the server (license_signin.normalize_gift).
  function giftCode(raw) {
    let s = String(raw == null ? "" : raw).toUpperCase().replace(/[\s\-_.]+/g, "");
    if (s.length === 17 && s.indexOf("JAVIS") === 0) s = s.slice(5);
    if (!/^[23456789ABCDEFGHJKMNPQRSTVWXYZ]{12}$/.test(s)) return "";
    return "JAVIS-" + s.slice(0, 4) + "-" + s.slice(4, 8) + "-" + s.slice(8);
  }

  // The code in a page address fragment: `#license-code=JB-...`, alone or after another part (`#p=packs#license-code=`).
  function licenseFromHash(hash) {
    const m = /(?:^#|[#&])license-code=([^&#]*)/.exec(String(hash == null ? "" : hash));
    if (!m) return "";
    let v = m[1];
    try { v = decodeURIComponent(v); } catch (e) { return ""; }
    return licenseCode(v);
  }

  // This Javis's Store page, where the shop's "back to Javis" button lands.
  function storeReturnUrl() {
    try { return location.origin + location.pathname + "#p=packs"; } catch (e) { return ""; }
  }

  // The Buy link: the catalog's shop address plus this install's id and the way back. "" when either is missing.
  // Parsed, not glued: any `install` or `return` the catalog link already carries is removed before ours are set, so a
  // link cannot point the shop at another install or send the code back to another page.
  function buyHref(buyUrl, installId, returnUrl) {
    if (!/^[0-9a-f]{32}$/.test(String(installId || ""))) return "";
    let url;
    try { url = new URL(String(buyUrl || "")); } catch (e) { return ""; }
    if (url.protocol !== "https:" || String(url.hostname).toLowerCase() !== "my.javisos.com" || url.username
        || url.password || (url.port && url.port !== "443") || url.hash) return "";
    url.searchParams.delete("install");
    url.searchParams.delete("return");
    url.searchParams.set("install", String(installId));
    if (returnUrl) url.searchParams.set("return", String(returnUrl));
    return url.toString();
  }

  // What a paid pack adds. On the card while no code is saved: `main` (Buy, in place of Install) and `link` ("I have
  // bought it", a line of text where other cards show their status). In the details window: `buy` (the footer's Buy) and
  // `code` (Change and Remove once a code is saved, with `saved` saying so; "I bought it or have a code" before). That
  // button opens the sign-in (signIn), whose one field takes the purchase email, a key or a gift code.
  function paidRows(g) {
    if (!isPaid(g)) return { locked: false, main: "", link: "", buy: "", code: "", saved: "" };
    const id = esc(g.id);
    const signin = (cls) => '<button class="' + cls + '" data-kho-act="signin" data-kho-id="' + id + '">'
      + ic("mail") + '<span>' + esc(tw("store.signin.have_bought")) + '</span></button>';
    if (g.code_saved) {
      return { locked: false, main: "", link: "", buy: "",
        saved: '<span class="kho-ma-dong">' + ic("check") + '<span>' + esc(tw("store.paid.saved")) + '</span></span>',
        code: '<div class="kho-nut"><button class="kho-btn kho-btn-phu kho-btn-ma" data-kho-act="doima" data-kho-id="' + id + '">'
          + ic("refresh-cw") + '<span>' + esc(tw("store.paid.change")) + '</span></button>'
          + '<button class="kho-btn kho-btn-phu kho-btn-ma kho-btn-ma-xoa" data-kho-act="xoama" data-kho-id="' + id + '">'
          + ic("trash-2") + '<span>' + esc(tw("store.paid.remove")) + '</span></button></div>' };
    }
    const code = '<div class="kho-nut">' + signin("kho-btn kho-btn-phu kho-btn-ma") + '</div>';
    if (g.installed) return { locked: false, main: "", link: "", buy: "", code: code, saved: "" };
    const href = buyHref(g.paid.buy_url, g.install_id, storeReturnUrl());
    if (!href) return { locked: true, main: signin("kho-btn kho-btn-chinh kho-btn-ma"), link: "", buy: "", code: code, saved: "" };
    const named = esc(tw("store.signin.buy_named", { name: nn(g.name, g.id) }));
    const buy = (cls, label) => '<a class="' + cls + '" data-kho-buy="' + id + '" href="' + esc(href)
      + '" target="_blank" rel="noopener noreferrer" aria-label="' + named + '">' + ic("external-link") + '<span>'
      + label + '</span></a>';
    return { locked: true, main: buy("kho-btn kho-btn-chinh kho-btn-ma", esc(tw("store.paid.buy"))),
      link: signin("kho-link"), buy: buy("mp-btn primary", named), code: code, saved: "" };
  }

  // Save (or, with "", remove) the code. Checks the form first, so a mistyped code never leaves the page.
  async function saveLicenseCode(raw, post) {
    const s = String(raw == null ? "" : raw).trim();
    const code = licenseCode(s);
    if (s && !code) return { ok: false, error: tw("store.paid.format") };
    const r = await (post || postJson)("/packs/license-code", { code: code });
    return r && r.ok ? r : { ok: false, error: (r && r.error) || tw("store.paid.save_failed") };
  }

  // The Store grid on screen, so a code saved from a dialog or a link redraws the cards.
  let _storeView = null;
  function redrawStore() {
    if (_storeView && _storeView.host && _storeView.host.isConnected !== false) {
      redrawGrid(_storeView.el, _storeView.host);
    } else if (window.Alpine && Alpine.store("nav")) {
      Alpine.store("nav").go("packs");
    }
  }

  // The Enter code dialog: one field, the format checked as typed, what the code is for behind the (i).
  // Resolves true once a code is saved, false when closed.
  function codeForm(g, post) {
    return new Promise(resolve => {
      let done = false;
      const end = (v) => { if (!done) { done = true; resolve(v); } };
      const name = g ? nn(g.name, g.id) : "";
      const m = modal(pkmDau(g || null, esc(tw("store.paid.form_title")) + infoBtn(), name ? esc(name) : "")
        + infoBody(esc(tw("store.paid.form_info")))
        + '<div class="pkm-than kho-ma-form">'
        + '<label class="kho-ma-nhan" for="pkMa">' + esc(tw("store.paid.form_label")) + '</label>'
        + '<input class="js-input kho-ma-o" id="pkMa" placeholder="JB-XXXX-XXXX" autocomplete="off" autocapitalize="characters"'
        + ' spellcheck="false" maxlength="24" enterkeyhint="done">'
        + '<div class="kho-ma-loi" id="pkMaLoi" role="alert" hidden></div>'
        + '</div>'
        + '<div class="pkm-chan"><button class="mp-btn" id="pkMaHuy">' + esc(tw("common.cancel")) + '</button>'
        + '<button class="mp-btn primary" id="pkMaLuu">' + esc(tw("store.paid.save")) + '</button></div>', true);
      const inp = document.getElementById("pkMa");
      const err = document.getElementById("pkMaLoi");
      const save = document.getElementById("pkMaLuu");
      const close = () => { dong(); end(false); };
      document.getElementById("pkMaHuy").onclick = close;
      m.querySelectorAll('[data-act="close"]').forEach(b => b.onclick = close);
      m.onclick = (e) => { if (e.target === m) close(); };
      const go = async () => {
        if (save.disabled) return;    // a second Enter: its answer would close whatever the first one opened
        err.hidden = true;
        save.disabled = true;
        const r = await saveLicenseCode(inp.value, post);
        save.disabled = false;
        if (!r.ok) { err.textContent = r.error; err.hidden = false; inp.focus(); return; }
        dong();
        end(true);
      };
      save.onclick = go;
      inp.onkeydown = (e) => { if (e.key === "Enter") go(); };
      inp.oninput = () => { err.hidden = true; };
      try { inp.focus(); } catch (e) { /* no focus on some phones */ }
    });
  }

  // The cloud refused a paid pack: say why, and offer the one way forward (enter the code again, or renew).
  // One heading (the pack), the server's sentence in the red block, one button forward.
  // `typed` (the sign-in's deps): the owner has just typed this code, so a refused one offers "Change code" next to
  // the shop link.
  function licenseError(g, d, typed) {
    const kind = d.license;
    const refused = kind === "refused";
    modal(pkmDau(g || null, esc(g ? nn(g.name, g.id) : tw("store.install_from_store")), "")
      + '<div class="pkm-than"><div class="pkm-canh do kho-ma-canh"><div class="kho-ma-canh-chu">' + ic("triangle-alert")
      + '<span>' + esc(d.error || "") + '</span></div></div></div>'
      + '<div class="pkm-chan">' + (refused && typed
          ? '<button class="mp-btn" id="pkNhapLai">' + esc(tw("store.paid.change")) + '</button>'
          : '<button class="mp-btn" data-act="close">' + esc(tw("common.close")) + '</button>')
      + (refused
          ? '<a class="mp-btn primary" id="pkGiaHan" href="' + RENEW_URL + '" target="_blank" rel="noopener noreferrer">'
            + esc(tw("store.paid.open_shop")) + '</a>'
          : '<button class="mp-btn primary" id="pkNhapLai">' + esc(tw(kind === "missing" ? "store.paid.enter" : "store.paid.change"))
            + '</button>')
      + '</div>', true);
    const b = document.getElementById("pkNhapLai");
    if (b) b.onclick = () => enterCode(g, typed);
  }

  // A link opened with `#license-code=...` (the shop's way back; console.js routes it here, after taking it out of the
  // address bar itself). The fragment is cleared here too, for a call that did not come through console.js. This only
  // rewrites the current history entry: the browser's own list of visited addresses may still hold it. Then the owner
  // is asked once, and the code is saved. `ask` and `post` let a test stand in for the dialog and the server. Returns what happened.
  function dropLicenseFragment() {
    try {
      if (/(?:^#|[#&])license-(?:code|handoff)=/.test(location.hash || "")) {
        history.replaceState(null, "", location.pathname + location.search);
      }
    } catch (e) { /* no history API (tests): nothing to clear */ }
  }

  // Whether a code is saved now: from the catalog on screen, else asked once (the server answers from its cache).
  async function codeSavedNow() {
    if (_kho.dl && _kho.dl.license) return !!_kho.dl.license.code_saved;
    try {
      const d = await (await fetch("/packs/store" + brainQuery("?"))).json();
      return !!(d && d.license && d.license.code_saved);
    } catch (e) { return false; }
  }

  async function acceptLicenseLink(hash, deps) {
    deps = deps || {};
    dropLicenseFragment();
    const code = licenseFromHash(hash);
    if (!code) return "none";
    const saved = deps.saved !== undefined ? !!deps.saved : await codeSavedNow();
    const yes = await (deps.ask || hoi)({
      tieu: tw("store.paid.link_title"), canhTieu: tw("store.paid.link_q"),
      than: esc(tw("store.paid.link_body", { code: code.slice(0, 8) + "****" }))
        + (saved ? "<br>" + esc(tw("store.paid.link_replace")) : ""),
      co: tw("store.paid.save"),
    });
    if (!yes) return "declined";
    const r = await saveLicenseCode(code, deps.post);
    if (!r.ok) {
      if (!deps.post) manHinhLoi(tw("store.paid.form_title"), r.error);
      return "failed";
    }
    if (!deps.post) redrawStore();
    if (!deps.post || deps.get) installByKey(null, deps);
    return "saved";
  }

  // ---- Sign in with the purchase email, a key or a gift code (2026-12-22, one field since 2026-12-31) ----
  //
  // "I bought it or have a code" on a paid pack's card, or on the locked page of the feature the pack opens. One field
  // takes any of the three: the email they bought with (the Javis cloud mails a 6-digit code, the owner types it), a key
  // (JB-..., saved at once, see installByKey) or a gift code (JAVIS-..., then the email the plan is tied to and the same
  // 6-digit code; the cloud redeems it, so its holder never visits the shop). This Javis server makes those
  // calls (POST /packs/license-signin/start|verify|move|handoff, server/license_signin.py) and keeps the token it gets
  // back where a key goes; the page only ever sees a `kind` and, on success, the plan (product, seats, paid_until).
  // Then the pack is installed the usual way, with a short checklist: the catalog read again, download and inspect
  // (/packs/install-url, fingerprint from the catalog), the same consent screen as any Store install, /packs/install.
  // The shop's way back, `#license-handoff=<nonce>`, joins the same flow after one question.
  const SIGNIN = "/packs/license-signin/";
  // Each answer kind and its sentence (i18n store.signin.err.<kind>).
  const SIGNIN_ERR = {
    bad_email: "store.signin.err.bad_email", bad_code: "store.signin.err.bad_code", bad_token: "store.signin.err.bad_token",
    bad_request: "store.signin.err.bad_request", wrong_code: "store.signin.err.wrong_code",
    code_expired: "store.signin.err.code_expired", too_many_tries: "store.signin.err.too_many_tries",
    no_plan: "store.signin.err.no_plan", ended: "store.signin.err.ended", locked: "store.signin.err.locked",
    move_limit: "store.signin.err.move_limit", link_expired: "store.signin.err.link_expired",
    throttled: "store.signin.err.throttled", network: "store.signin.err.network", failed: "store.signin.err.failed",
    not_listed: "store.signin.err.not_listed",
    gift_wrong: "store.signin.err.gift_wrong", bad_gift: "store.signin.err.gift_wrong", gift_off: "store.signin.err.gift_off",
    gift_expired: "store.signin.err.gift_expired", gift_full: "store.signin.err.gift_full",
    gift_used: "store.signin.err.gift_used", gift_rate: "store.signin.err.gift_rate",
  };
  const SIGNIN_KINDS = Object.keys(SIGNIN_ERR);
  // Errors the owner fixes on the same screen: the code boxes stay, with the sentence under them.
  const CODE_KINDS = ["bad_code", "wrong_code", "code_expired", "too_many_tries", "throttled", "network"];
  const SHOP_KINDS = ["no_plan", "ended", "locked"];
  // What is wrong with the gift code itself: back to the first field, with the code still in it.
  const GIFT_KINDS = ["gift_wrong", "bad_gift", "gift_off", "gift_expired", "gift_full", "gift_used", "gift_rate"];
  const RESEND_WAIT = 60;
  const STEPS = ["account", "download", "open"];
  const STEP_WORDS = { account: "store.signin.step.account", download: "store.signin.step.download", open: "store.signin.step.open" };
  const EMAIL_RE = /^[A-Za-z0-9.!#$%&'*+\/=?^_`{|}~-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/;
  const NONCE_RE = /^[A-Za-z0-9_-]{16,128}$/;

  // The email in one form (trimmed, lower case), or "" when it does not look like one. Same rule as the server.
  function emailShape(raw) {
    const s = String(raw == null ? "" : raw).trim().toLowerCase();
    return s.length <= 254 && EMAIL_RE.test(s) ? s : "";
  }

  // The nonce in `#license-handoff=<nonce>`, alone or after another part, or "".
  function handoffFromHash(hash) {
    const m = /(?:^#|[#&])license-handoff=([^&#]*)/.exec(String(hash == null ? "" : hash));
    return m && NONCE_RE.test(m[1]) ? m[1] : "";
  }

  function uiLang() {
    try { return (window.JavisI18n && JavisI18n.lang()) || "vi"; } catch (e) { return "vi"; }
  }
  function fmtDate(ts, withTime) {
    const n = Number(ts || 0);
    if (!n) return "";
    const o = { day: "2-digit", month: "2-digit", year: "numeric" };
    if (withTime) { o.hour = "2-digit"; o.minute = "2-digit"; }
    try { return new Date(n * 1000).toLocaleString(uiLang() === "vi" ? "vi-VN" : "en-GB", o); } catch (e) { return ""; }
  }

  // One plain sentence for an answer that is not a success.
  function signinError(r) {
    r = r || {};
    if (SIGNIN_KINDS.indexOf(r.kind) < 0) {
      // No `kind`: the session check of the route (its own words), or no answer at all.
      return r.need_password !== undefined && r.error ? String(r.error) : tw("store.signin.err.network");
    }
    if (r.kind === "move_limit") {
      const date = fmtDate(r.next_move_at);
      return date ? tw("store.signin.err.move_limit", { date: date }) : tw("store.signin.err.move_limit_nodate");
    }
    return tw(SIGNIN_ERR[r.kind]);
  }

  async function getJson(url) {
    try { return await (await fetch(url, { credentials: "same-origin" })).json(); } catch (e) { return null; }
  }

  // The one sign-in on screen. `deps` lets a test stand in for the server, the clock and the consent screen.
  let S = null;
  function newSignin(g, deps) {
    if (S) stopResendTimer(S);
    deps = deps || {};
    S = { g: g || null, typed: "", email: "", gift: "", sentAt: 0, timer: null, closed: false, busy: false, plan: null, slot: "", menuId: "",
          deps: { post: deps.post || postJson, get: deps.get || getJson, now: deps.now || (() => Date.now()),
                  consent: deps.consent || manHinhDongY, wait: deps.wait || (ms => new Promise(r => setTimeout(r, ms))),
                  tries: deps.tries === undefined ? 20 : deps.tries } };
    return S;
  }
  const byId = (id) => document.getElementById(id);
  const gone = (s) => s !== S || s.closed;
  function focusEl(el) { try { if (el && el.focus) el.focus(); } catch (e) { /* phones without focus */ } }
  function stopResendTimer(s) { if (s && s.timer) { clearInterval(s.timer); s.timer = null; } }
  function signinName() { return S && S.g ? nn(S.g.name, S.g.id) : "Javis Business"; }
  function signinClose() {
    if (S) { S.closed = true; stopResendTimer(S); }
    dong();
  }
  const sgnBtn = (id, label, primary) => '<button type="button" class="mp-btn sgn-btn' + (primary ? " primary" : "") + '" id="' + id + '">'
    + esc(label) + '</button>';
  const sgnErrBox = (err) => '<div class="sgn-error" id="sgnError" role="alert"' + (err ? "" : " hidden") + '>' + esc(err || "") + '</div>';

  // The frame every step draws in: the pack, a title (with an (i) when there is more to say: `infoHtml`, the block made
  // by infoBody), one column, the buttons.
  function sgnFrame(title, body, foot, infoHtml) {
    const m = modal(pkmDau(S.g, esc(title) + (infoHtml ? infoBtn() : ""), "")
      + (infoHtml || "")
      + '<div class="pkm-than sgn">' + body + '</div>'
      + (foot ? '<div class="pkm-chan sgn-foot">' + foot + '</div>' : ""), true);
    if (m) {
      if (m.querySelectorAll) m.querySelectorAll('[data-act="close"]').forEach(b => b.onclick = signinClose);
      m.onclick = (e) => { if (e.target === m) signinClose(); };
    }
  }
  function sgnShowErr(text) {
    const e = byId("sgnError");
    if (e) { e.textContent = text; e.hidden = false; }
  }
  function sgnHideErr() { const e = byId("sgnError"); if (e) e.hidden = true; }

  // Step 1: one field for the purchase email, a key or a gift code. What was typed says which way it goes.
  function sgnEmail(err) {
    stopResendTimer(S);
    S.step = "email";
    S.gift = "";
    sgnFrame(tw("store.signin.title", { name: signinName() }),
      '<label class="sgn-label" for="sgnEmail">' + esc(tw("store.signin.any_label")) + '</label>'
      + '<input class="js-input sgn-input" id="sgnEmail" type="text" inputmode="email" autocomplete="email" autocapitalize="off"'
      + ' spellcheck="false" maxlength="254" enterkeyhint="next" placeholder="' + esc(tw("store.signin.any_ph"))
      + '" value="' + esc(S.typed) + '">'
      + sgnErrBox(err),
      sgnBtn("sgnCancel", tw("common.cancel")) + sgnBtn("sgnSend", tw("store.signin.next"), true),
      infoBody(esc(tw("store.signin.any_info"))));
    const mine = S;
    const inp = byId("sgnEmail");
    const send = byId("sgnSend");
    byId("sgnCancel").onclick = signinClose;
    const go = async () => {
      if (mine.busy) return;
      mine.typed = String(inp.value || "").trim();
      const gift = giftCode(mine.typed);
      if (gift) { mine.typed = mine.gift = gift; sgnGift(); return; }
      const key = licenseCode(mine.typed);
      const email = key ? "" : emailShape(mine.typed);
      if (!key && !email) { sgnShowErr(tw("store.signin.err.bad_any")); focusEl(inp); return; }
      mine.busy = true;
      send.disabled = true;
      if (key) {
        const saved = await saveLicenseCode(key, mine.deps.post);
        mine.busy = false;
        if (gone(mine)) return;
        send.disabled = false;
        if (!saved.ok) { sgnShowErr(saved.error); return; }
        await installByKey(mine.g, mine.deps);
        return;
      }
      await sgnStart(email, send);
    };
    send.onclick = go;
    inp.onkeydown = (e) => { if (e.key === "Enter") return go(); };
    inp.oninput = sgnHideErr;
    focusEl(inp);
    return mine;
  }

  // Step 1b, a gift code only: the email the plan is tied to.
  function sgnGift(err) {
    stopResendTimer(S);
    S.step = "gift";
    sgnFrame(tw("store.signin.gift_title"),
      '<div class="sgn-sent"><span>' + esc(S.gift) + '</span></div>'
      + '<label class="sgn-label" for="sgnGiftEmail">' + esc(tw("store.signin.gift_label")) + '</label>'
      + '<input class="js-input sgn-input" id="sgnGiftEmail" type="email" inputmode="email" autocomplete="email" autocapitalize="off"'
      + ' spellcheck="false" maxlength="254" enterkeyhint="send" placeholder="' + esc(tw("store.signin.email_ph"))
      + '" value="' + esc(S.email) + '">'
      + '<p class="sgn-text sgn-muted">' + esc(tw("store.signin.gift_note")) + '</p>'
      + sgnErrBox(err)
      + '<button type="button" class="sgn-link" id="sgnChangeGift">' + ic("refresh-cw") + '<span>' + esc(tw("store.signin.change_gift"))
      + '</span></button>',
      sgnBtn("sgnCancel", tw("common.cancel")) + sgnBtn("sgnSend", tw("store.signin.send"), true));
    const mine = S;
    const inp = byId("sgnGiftEmail");
    const send = byId("sgnSend");
    byId("sgnCancel").onclick = signinClose;
    byId("sgnChangeGift").onclick = () => { if (!mine.busy) sgnEmail(); };
    const go = async () => {
      if (mine.busy) return;
      const email = emailShape(inp.value);
      if (!email) { sgnShowErr(tw("store.signin.err.bad_email")); focusEl(inp); return; }
      mine.busy = true;
      send.disabled = true;
      await sgnStart(email, send);
    };
    send.onclick = go;
    inp.onkeydown = (e) => { if (e.key === "Enter") return go(); };
    inp.oninput = sgnHideErr;
    focusEl(inp);
    return mine;
  }

  // The fields of start and verify: the gift code goes along with both when there is one.
  const withGift = (mine, body) => (mine.gift ? Object.assign(body, { gift: mine.gift }) : body);

  // Ask for the 6-digit code, then draw its boxes. `mine.busy` is set by the caller, `send` is the button it pressed.
  async function sgnStart(email, send) {
    const mine = S;
    const r = await mine.deps.post(SIGNIN + "start", withGift(mine, { email: email }));
    mine.busy = false;
    if (gone(mine)) return;
    send.disabled = false;
    if (!r || !r.ok) {
      if (r && GIFT_KINDS.indexOf(r.kind) >= 0) { mine.email = email; sgnEmail(signinError(r)); return; }
      sgnShowErr(signinError(r));
      return;
    }
    mine.email = email;
    mine.sentAt = mine.deps.now();
    sgnCode();
  }

  // Step 2: six boxes. Typing, pasting or the phone's one-time-code fill all land here; six digits send by themselves.
  function sgnCode(err) {
    S.step = "code";
    const mine = S;
    let boxes = "";
    for (let i = 0; i < 6; i++) {
      boxes += '<input class="sgn-digit" id="sgnC' + i + '" type="text" inputmode="numeric" pattern="[0-9]*" maxlength="6"'
        + ' autocomplete="' + (i ? "off" : "one-time-code") + '" aria-label="' + esc(tw("store.signin.digit", { n: i + 1 })) + '">';
    }
    sgnFrame(tw("store.signin.code_title"),
      '<div class="sgn-sent"><span>' + esc(tw("store.signin.sent_to", { email: mine.email })) + '</span></div>'
      + '<div class="sgn-boxes">' + boxes + '</div>'
      + sgnErrBox(err)
      + '<button type="button" class="sgn-link" id="sgnChangeEmail">' + ic("mail") + '<span>' + esc(tw("store.signin.change_email"))
      + '</span></button>',
      sgnBtn("sgnCancel", tw("common.cancel")) + sgnBtn("sgnRetry", tw("store.signin.resend")));
    byId("sgnCancel").onclick = signinClose;
    byId("sgnChangeEmail").onclick = () => {
      if (mine.busy) return;
      if (mine.gift) sgnGift(); else sgnEmail();
    };
    const box = (i) => byId("sgnC" + i);
    const read = () => { let s = ""; for (let i = 0; i < 6; i++) s += String(box(i).value || ""); return s; };
    const put = (from, digits) => {
      for (let k = 0; k < digits.length && from + k < 6; k++) box(from + k).value = digits[k];
      focusEl(box(Math.min(5, from + digits.length)));
    };
    const submit = async () => {
      const code = read();
      if (mine.busy || !/^[0-9]{6}$/.test(code)) return;
      mine.busy = true;
      for (let i = 0; i < 6; i++) box(i).disabled = true;
      const r = await mine.deps.post(SIGNIN + "verify", withGift(mine, { email: mine.email, code: code }));
      mine.busy = false;
      if (gone(mine)) return;
      if (r && !r.ok && CODE_KINDS.indexOf(r.kind) >= 0) { sgnCode(signinError(r)); return; }
      await sgnResult(r);
    };
    for (let i = 0; i < 6; i++) {
      const b = box(i);
      b.oninput = () => {
        const digits = String(b.value || "").replace(/[^0-9]/g, "");
        sgnHideErr();
        if (digits.length > 1) { b.value = ""; put(i, digits.slice(0, 6 - i)); }
        else { b.value = digits; if (digits && i < 5) focusEl(box(i + 1)); }
        submit();
      };
      b.onpaste = (e) => {
        const text = e && e.clipboardData ? e.clipboardData.getData("text") : "";
        const digits = String(text || "").replace(/[^0-9]/g, "").slice(0, 6 - i);
        if (!digits) return;
        if (e.preventDefault) e.preventDefault();
        put(i, digits);
        submit();
      };
      b.onkeydown = (e) => {
        if (e.key === "Backspace" && !b.value && i > 0) { box(i - 1).value = ""; focusEl(box(i - 1)); }
      };
    }
    const again = byId("sgnRetry");
    const tick = () => {
      const left = Math.ceil((mine.sentAt + RESEND_WAIT * 1000 - mine.deps.now()) / 1000);
      again.disabled = left > 0;
      again.textContent = left > 0 ? tw("store.signin.resend_in", { s: left }) : tw("store.signin.resend");
      if (left <= 0) stopResendTimer(mine);
    };
    mine.tick = tick;
    again.onclick = async () => {
      if (again.disabled || mine.busy) return;
      mine.busy = true;
      again.disabled = true;
      const r = await mine.deps.post(SIGNIN + "start", withGift(mine, { email: mine.email }));
      mine.busy = false;
      if (gone(mine)) return;
      if (!r || !r.ok) { again.disabled = false; sgnShowErr(signinError(r)); return; }
      mine.sentAt = mine.deps.now();
      sgnCode();
    };
    stopResendTimer(mine);
    tick();
    if (again.disabled && typeof setInterval === "function") mine.timer = setInterval(tick, 1000);
    focusEl(box(0));
    return mine;
  }

  // Where an answer of verify, move or handoff leads.
  async function sgnResult(r) {
    if (r && r.ok) {
      S.plan = { product: String(r.product || ""), seats: Number(r.seats) || 0, paid_until: Number(r.paid_until) || 0,
                 gift: String(r.gift || "") };
      return sgnInstall();
    }
    if (r && r.kind === "other_machine") return sgnMove(r);
    if (r && GIFT_KINDS.indexOf(r.kind) >= 0) return sgnEmail(signinError(r));
    return sgnFail(r);
  }

  // The plan runs on another install: move it here, or leave it.
  function sgnMove(r, err) {
    stopResendTimer(S);
    S.step = "move";
    const mine = S;
    const when = fmtDate(r.last_seen, true);
    sgnFrame(tw("store.signin.move_title"),
      '<p class="sgn-text">' + esc(when ? tw("store.signin.move_body", { when: when }) : tw("store.signin.move_body_nodate")) + '</p>'
      + '<p class="sgn-text sgn-muted">' + esc(tw("store.signin.moves_left", { n: Number(r.moves_left) || 0 })) + '</p>'
      + sgnErrBox(err),
      sgnBtn("sgnCancel", tw("common.cancel")) + sgnBtn("sgnMoveYes", tw("store.signin.move_yes"), true));
    byId("sgnCancel").onclick = signinClose;
    const yes = byId("sgnMoveYes");
    yes.onclick = async () => {
      if (mine.busy) return;
      mine.busy = true;
      yes.disabled = true;
      const a = await mine.deps.post(SIGNIN + "move", { move_token: String(r.move_token || "") });
      mine.busy = false;
      if (gone(mine)) return;
      if (a && !a.ok && (a.kind === "network" || a.kind === "throttled")) { sgnMove(r, signinError(a)); return; }
      await sgnResult(a && a.kind === "other_machine" ? { ok: false, kind: "failed" } : a);
    };
    return mine;
  }

  // A dead end: one sentence, and the one way on (the shop for a plan matter, try again for the rest).
  function sgnFail(r) {
    stopResendTimer(S);
    S.step = "fail";
    const kind = (r && r.kind) || "";
    const shop = SHOP_KINDS.indexOf(kind) >= 0;
    const again = !shop && kind !== "move_limit";
    sgnFrame(tw("store.signin.title", { name: signinName() }),
      '<div class="pkm-canh do sgn-ask"><div class="sgn-ask-text">' + ic("triangle-alert") + '<span>' + esc(signinError(r))
      + '</span></div></div>',
      sgnBtn("sgnCloseBtn", tw("common.close"))
      + (shop ? '<a class="mp-btn sgn-btn primary" id="sgnShop" href="' + RENEW_URL + '" target="_blank" rel="noopener noreferrer">'
          + esc(tw("store.paid.open_shop")) + '</a>' : "")
      + (again ? sgnBtn("sgnStartOver", tw("store.signin.start_over"), true) : ""));
    byId("sgnCloseBtn").onclick = signinClose;
    const b = byId("sgnStartOver");
    if (b) b.onclick = () => sgnEmail();
    return S;
  }

  // The checklist. `st` maps each step to done, doing, todo or fail; `err` is the sentence of a failed step.
  function sgnSteps(st, err) {
    S.step = "steps";
    const mark = { done: ic("circle-check"), doing: '<span class="pkm-quay"></span>', todo: ic("circle"), fail: ic("triangle-alert") };
    const rows = STEPS.map(k => {
      const s = st[k] || "todo";
      return '<li class="sgn-row ' + s + '" data-sgn-step="' + k + '" data-sgn-state="' + s + '"><span class="sgn-mark">' + mark[s]
        + '</span><span>' + esc(tw(k === "account" && S.byKey ? "store.paid.saved" : STEP_WORDS[k], { name: signinName() })) + '</span></li>';
    }).join("");
    sgnFrame(tw("store.signin.title", { name: signinName() }),
      '<ul class="sgn-list">' + rows + '</ul>'
      + (err ? '<div class="pkm-canh do sgn-ask"><div class="sgn-ask-text">' + ic("triangle-alert") + '<span>' + esc(err)
          + '</span></div></div>' : ""),
      err ? sgnBtn("sgnCloseBtn", tw("common.close"), true) : "");
    const b = byId("sgnCloseBtn");
    if (b) b.onclick = signinClose;
  }

  // The Store grid under the dialog learns that a code is saved now (only when it is on screen).
  function refreshCards() {
    if (_storeView && _storeView.host && _storeView.host.isConnected === true) {
      redrawGrid(_storeView.el, _storeView.host);
    }
  }

  // The locked feature this pack opens (server/locked_slots.py), read before it is installed.
  async function lockedSlotOf(packId) {
    const d = await S.deps.get("/ui/plugin-menu");
    const hit = ((d && d.locked) || []).find(x => x && x.pack === packId);
    return hit ? String(hit.slot || "") : "";
  }

  // The key form, then the same checklist as the email sign-in. Saving alone left the owner on an unchanged page (the
  // locked Staff page above all), which read as "the code was not saved".
  async function enterCode(g, deps) {
    if (!await codeForm(g, deps && deps.post)) return null;
    return installByKey(g, deps);
  }
  // A code was just saved: ask the cloud with it, and install the pack when it is not installed yet.
  function installByKey(g, deps) {
    const mine = newSignin(g, deps);
    mine.byKey = true;    // no account was checked on this path: the first row says the code is in
    mine.plan = { product: (isPaid(g) && String(g.paid.product)) || "", seats: 0, paid_until: 0 };
    return sgnInstall();
  }

  // Signed in: the token is saved. Install the pack the usual way, then wait for its page.
  async function sgnInstall() {
    const mine = S;
    sgnSteps({ account: "done", download: "doing", open: "todo" });
    refreshCards();
    const cat = await mine.deps.get("/packs/store?refresh=1" + brainQuery("&"));
    if (gone(mine)) return mine;
    if (!cat) {    // no answer at all: the pack may well be listed, so do not say it is not
      sgnSteps({ account: "done", download: "fail", open: "todo" }, tw("store.signin.err.network"));
      return mine;
    }
    markPaid(cat);
    const packs = cat.packs || [];
    const g = packs.find(x => isPaid(x) && x.paid.product === mine.plan.product)
      || (mine.g ? packs.find(x => isPaid(x) && x.id === mine.g.id) : mine.plan.product ? null : packs.find(isPaid));
    if (!g || !g.download || !g.download.url) {
      sgnSteps({ account: "done", download: "fail", open: "todo" }, tw("store.signin.err.not_listed"));
      return mine;
    }
    mine.g = g;
    mine.slot = await lockedSlotOf(g.id);
    if (gone(mine)) return mine;
    if (g.installed && !mine.byKey) return sgnOpen(mine);
    const d = await mine.deps.post("/packs/install-url", { url: g.download.url, expect_sha256: g.download.sha256 || "" });
    if (gone(mine)) return mine;
    if (mine.byKey && d && !d.ok && d.license) {    // the cloud refused the typed code: say so, with the way to change it
      signinClose();
      licenseError(g, d, mine.deps);
      return mine;
    }
    if (g.installed && d && d.ok) {    // a key for a pack already here: nothing to install, the code is what the owner came to save
      signinClose();
      refreshCards();
      try { if (window.JavisToast) window.JavisToast(tw("store.paid.saved")); } catch (e) { /* the card says it too */ }
      return mine;
    }
    if (!d || !d.ok) {
      sgnSteps({ account: "done", download: "fail", open: "todo" }, (d && d.error) || tw("store.download_failed"));
      return mine;
    }
    d._tin = g;
    // The same consent screen as every Store install; the checklist comes back once the owner presses Install.
    mine.step = "consent";
    mine.deps.consent(d, document.createElement("div"), null, { sauKhiCai: () => sgnOpen(mine) });
    return mine;
  }

  // Installed: wait (up to ~20 s) until the menu has the page the pack opens, then say it is open.
  async function sgnOpen(mine) {
    if (gone(mine)) return mine;
    sgnSteps({ account: "done", download: "done", open: "doing" });
    if (mine.slot) {
      for (let i = 0; i < mine.deps.tries; i++) {
        const d = await mine.deps.get("/ui/plugin-menu");
        if (gone(mine)) return mine;
        const hit = ((d && d.items) || []).find(x => x && x.unlocks === mine.slot);
        if (hit) { mine.menuId = String(hit.id || ""); break; }
        await mine.deps.wait(1000);
      }
    }
    try { if (window.JavisReloadPluginMenu) window.JavisReloadPluginMenu(); } catch (e) { /* the menu catches up on reload */ }
    refreshCards();
    if (gone(mine)) return mine;
    return sgnDone(mine);
  }

  function sgnDone(mine) {
    mine.step = "done";
    const p = mine.plan || {};
    const date = fmtDate(p.paid_until);
    const line = p.seats && date ? tw("store.signin.plan", { seats: p.seats, date: date })
      : (date ? tw("store.signin.plan_until", { date: date }) : "");
    const page = mine.slot ? tw(`lock.${mine.slot}.label`) : "";
    sgnFrame(tw("store.signin.done_title", { name: signinName() }),
      '<div class="sgn-done-line">' + ic("circle-check") + '<span>' + esc(line || tw("store.signin.done_body")) + '</span></div>'
      + (p.gift === "kept" ? '<p class="sgn-text sgn-muted">' + esc(tw("store.signin.gift_kept")) + '</p>' : ""),
      page ? sgnBtn("sgnOpenPage", tw("store.signin.open_page", { page: page }), true) : sgnBtn("sgnCloseBtn", tw("common.close"), true));
    const go = byId("sgnOpenPage");
    if (go) {
      go.onclick = () => {
        const target = mine.menuId || ("lock:" + mine.slot);
        signinClose();
        try { if (window.JavisNav) window.JavisNav.go(target); else Alpine.store("nav").go(target); } catch (e) { /* stays here */ }
      };
    }
    const c = byId("sgnCloseBtn");
    if (c) c.onclick = signinClose;
    return mine;
  }

  // "I have bought it". `g` is the pack's card entry (null: the first paid pack the catalog lists, read here).
  function signIn(g, deps) {
    newSignin(g, deps);
    return sgnEmail();
  }

  // From the locked page of a feature: the pack's entry read from the catalog first.
  async function signInPack(packId, deps) {
    const d = await ((deps && deps.get) || getJson)("/packs/store" + brainQuery("?"));
    if (d) markPaid(d);
    const g = ((d && d.packs) || []).find(x => isPaid(x) && x.id === packId) || null;
    return signIn(g, deps);
  }

  // The shop's way back: `#license-handoff=<nonce>` (console.js routes it here after clearing the address bar; cleared
  // here too for any other caller). The owner is asked once; on yes the nonce goes to the server, which trades it for
  // the token, and the checklist follows. Returns what happened.
  async function acceptHandoffLink(hash, deps) {
    deps = deps || {};
    dropLicenseFragment();
    const nonce = handoffFromHash(hash);
    if (!nonce) return "none";
    const cat = await (deps.get || getJson)("/packs/store" + brainQuery("?"));
    if (cat) markPaid(cat);
    const g = ((cat && cat.packs) || []).find(isPaid) || null;
    const name = g ? nn(g.name, g.id) : "Javis Business";
    const yes = await (deps.ask || hoi)({
      tieu: tw("store.signin.title", { name: name }), canhTieu: tw("store.signin.handoff_q", { name: name }),
      // A key saved now is replaced by the account behind this link, so say so (as the #license-code= link does).
      than: esc(tw("store.signin.handoff_body"))
        + (cat && cat.license && cat.license.code_saved ? "<br>" + esc(tw("store.signin.handoff_replace")) : ""),
      co: tw("store.signin.handoff_yes"),
    });
    if (!yes) return "declined";
    const mine = newSignin(g, deps);
    sgnSteps({ account: "doing", download: "todo", open: "todo" });
    const r = await mine.deps.post(SIGNIN + "handoff", { nonce: nonce });
    if (gone(mine)) return "closed";
    await sgnResult(r && !r.ok && r.kind === "failed" ? { ok: false, kind: "link_expired" } : r);
    return r && r.ok ? "signed_in" : String((r && r.kind) || "failed");
  }

  // Trạng thái lưới kho. Để ở module vì mọi lần bấm tab, bấm nhóm hay đổi trang đều chỉ VẼ LẠI
  // từ dữ liệu đã tải, không gọi lại mạng.
  // Opens on All (owner, 2026-11-16) unless the caller asks for a kind (`moKho`).
  let _kho = { dl: null, loai: "all", nhom: "Tất cả", trang: 1, tim: "", sap: "" };
  // Sort box (owner, 0.407.0). Only orders that need no server: install counts and stars wait for
  // a central server (owner, 2026-10-29: later, with the business edition). The choice is a
  // per-device convenience, so it lives in localStorage and the page works without it.
  const SAP = { "de-xuat": "store.sort.recommended", "moi": "store.sort.recent", "ten": "store.sort.name" };
  function docSap() {
    try { const v = localStorage.getItem("javis.kho.sap"); return SAP[v] ? v : "de-xuat"; }
    catch (e) { return "de-xuat"; }
  }
  // Stable: ties keep the catalog's own order, which is how the Store owner lays it out.
  // Recommended = packs that follow their author's repo first, then catalog order.
  function sapXep(ds, kieu) {
    const co = ds.map((g, i) => [g, i]);
    const theoThu = (a, b) => a[1] - b[1];
    if (kieu === "moi") {
      co.sort((a, b) => String(b[0].updated || "").localeCompare(String(a[0].updated || "")) || theoThu(a, b));
    } else if (kieu === "ten") {
      co.sort((a, b) => nn(a[0].name, a[0].id).localeCompare(nn(b[0].name, b[0].id), "vi") || theoThu(a, b));
    } else {
      co.sort((a, b) => (theoGoc(b[0]) ? 1 : 0) - (theoGoc(a[0]) ? 1 : 0) || theoThu(a, b));
    }
    return co.map(x => x[0]);
  }
  // 18, not 20 (owner, 2026-10-28): it splits evenly into the 3 and 2 column grids, so the last
  // row of a full page is never left half empty.
  const MOI_TRANG = 18;
  // Danh mục cũ hơn ngần này (giây) thì trang Kho tự lấy lại một lần ở nền. Xem `veKho`.
  const CU_QUA = 30 * 60;

  // Each paid pack of a catalog answer learns whether a code is saved and this install's id (for its Buy link).
  function markPaid(d) {
    const saved = !!(d && d.license && d.license.code_saved);
    ((d && d.packs) || []).forEach(g => { if (isPaid(g)) { g.code_saved = saved; g.install_id = String(d.install_id || ""); } });
    return d;
  }

  // The group that lists the packs to update. Its key is stored in `_kho.nhom` like every other group.
  const inUpdatesGroup = () => _kho.nhom === "Có bản mới";

  // Draw the grid again where the user is standing: same kind, and the update list stays the update list (whole, see
  // `veKho`). Updating one pack out of five, or pressing Refresh to look for new versions, must not throw the user back
  // to the whole Store.
  const redrawGrid = (el, host, refresh) => veKho(el, host, !!refresh, _kho.loai, "", inUpdatesGroup());

  async function veKho(el, host, lamMoi, loaiDau, timDau, onlyUpdates) {
    host.innerHTML = '<div class="mp-empty">' + tw("store.catalog_loading") + '</div>';
    let d;
    try { d = await (await fetch("/packs/store" + (lamMoi ? "?refresh=1" + brainQuery("&") : brainQuery("?")))).json(); }
    catch (e) { d = { ok: false, error: String(e) }; }
    if (d && d.need_password) {
      host.innerHTML = '<div class="mp-empty">' + esc(d.error || "") + '</div>';
      showNeedPassword(host);
      return;
    }
    if (!d || !d.ok) {
      // Kho không tới được thì KHÔNG phải là hỏng cả trang: cài từ tệp vẫn chạy như thường.
      host.innerHTML = '<div class="mp-empty">'
        + tw("store.catalog_failed", { loi: esc((d && d.error) || tw("store.catalog_failed_reason")) })
        + '<br>' + tw("store.catalog_failed_hint") + '</div>';
      return;
    }
    markPaid(d);
    _kho.dl = d;
    _storeView = { el: el, host: host };
    _kho.trang = 1;
    _kho.tim = timDau || "";
    if (loaiDau && LOAI[loaiDau]) _kho.loai = loaiDau;
    // The update list opens whole: after the last update of one kind, the packs of the other kinds are what is left.
    if (onlyUpdates) _kho.loai = "all";
    _kho.nhom = onlyUpdates ? "Có bản mới" : "Tất cả";
    veLuoi(el, host);

    // Danh mục cache 6 giờ ở phía server (`packs_store.TTL`). Với việc TÌM một gói mới thì 6
    // giờ là hợp lý. Với việc BIẾT gói mình đã cài có bản mới chưa thì nó sai một cách im
    // lặng: mở trang ra vẫn là danh mục của sáng nay, không dấu hiệu gì, và người dùng kết
    // luận là Javis không có tính năng cập nhật.
    //
    // Nên khi bản đang cầm đã quá cũ, lấy lại MỘT lần ở nền rồi vẽ lại. Không đụng TTL của
    // server (các nơi khác vẫn hưởng cache), chỉ trang Kho mới trả cái giá một request nhỏ.
    // Chốt `_kho.dl === d` để nếu người dùng đã bấm Làm mới hay đổi trang trong lúc chờ thì
    // bản về sau không đè lên thứ mới hơn.
    const tuoi = d.fetched_at ? (Date.now() / 1000 - Number(d.fetched_at)) : 0;
    if (!lamMoi && tuoi > CU_QUA) {
      fetch("/packs/store?refresh=1" + brainQuery("&"))
        .then(r => r.json())
        .then(d2 => {
          if (d2 && d2.ok && _kho.dl === d) { markPaid(d2); _kho.dl = d2; veLuoi(el, host); }
        })
        .catch(() => {});
    }
  }

  // Vẽ lại lưới kho = thay sạch `host.innerHTML`, nên Ô TÌM cũng bị vứt đi và dựng lại. Gõ một
  // chữ là ô đang gõ rời khỏi trang, con trỏ rơi về `body`, phải bấm chuột vào ô mới gõ được
  // chữ thứ hai - đúng lỗi chủ repo báo (2026-09-07): "tìm kiếm chỉ viết được 1 chữ cái 1 lần".
  // Gọi `focus()` trên ô CŨ không cứu được gì vì nó không còn nằm trong trang nữa; phải trả con
  // trỏ cho ô MỚI. Tách thành cặp ghi/trả để bọc quanh đúng một lần thay `innerHTML`.
  function ghiConTro(host) {
    const cu = host.querySelector ? host.querySelector("#pkQ") : null;
    if (!cu || document.activeElement !== cu) return null;
    return { cu: cu, dau: cu.selectionStart, cuoi: cu.selectionEnd };
  }

  function traConTro(host, nho) {
    if (!nho) return;
    const moi = host.querySelector ? host.querySelector("#pkQ") : null;
    if (!moi || moi === nho.cu) return;
    try { moi.focus(); } catch (e) {}
    // Gõ chèn vào GIỮA chuỗi thì con trỏ phải ở lại giữa. Ô mới dựng từ `value=` nên mặc định
    // con trỏ nhảy xuống cuối, làm mấy chữ gõ tiếp bị lộn chỗ.
    try {
      if (nho.dau !== null && nho.dau !== undefined) moi.setSelectionRange(nho.dau, nho.cuoi);
    } catch (e) {}
  }

  // A new page starts at its first card. The pager sits under the last row, so without this the
  // next page opens at its bottom. Only scrolls UP, and stops below the pinned navbar.
  function lenDauLuoi(host) {
    try {
      const than = host.querySelector(".kho-than");
      const thanh = host.querySelector(".kho-thanh");
      let sc = than && than.parentElement;
      while (sc && sc !== document.body && !/(auto|scroll)/.test(getComputedStyle(sc).overflowY)) sc = sc.parentElement;
      if (!than || !sc) return;
      const lech = than.getBoundingClientRect().top - sc.getBoundingClientRect().top
        - (thanh ? thanh.offsetHeight : 0) - 8;
      if (lech < 0) sc.scrollTop += lech;
    } catch (e) { /* no layout (node tests): nothing to scroll */ }
  }

  function veLuoi(el, host) {
    const d = _kho.dl || { packs: [] };
    const ds = d.packs || [];
    const dsLoai = tabKinds(ds);
    if (!dsLoai.includes(_kho.loai)) _kho.loai = "skill";
    const cungLoai = ds.filter(g => trongTab(g, _kho.loai));
    const daCai = cungLoai.filter(g => g.installed);
    // Đếm bản mới trên MỌI loại, không chỉ tab đang mở. Đây là chỗ sửa cái lỗi nặng nhất của
    // tầng này: lưới lọc theo `_kho.loai` và tab mặc định là "Kết nối", nên một gói Kỹ năng có
    // bản mới thì không có gì trong giao diện nói ra - phải tình cờ bấm đúng tab mới thấy.
    const capNhat = ds.filter(coBanMoi);

    // Nhóm chỉ liệt kê nhóm THẬT SỰ có hàng trong loại đang xem. Một hàng bấm vào ra lưới rỗng
    // làm người ta tưởng kho hỏng, trong khi sự thật chỉ là loại đó chưa có mục nào thuộc nhóm.
    const dem = {};
    const labels = new Map();
    cungLoai.forEach(g => {
      const k = g.nhom || "Khác";
      dem[k] = (dem[k] || 0) + 1;
      if (!labels.has(k) || labels.get(k) === k) labels.set(k, nhanNhom(k, g.category_label));
    });
    const tenNhom = Object.keys(dem).sort((a, b) => labels.get(a).localeCompare(labels.get(b)));

    // Gói do người ngoài gửi vào kho. Chủ kho đọc mã trước khi trộn nên chúng KHÔNG phải hàng
    // lạ, nhưng người cài vẫn có quyền muốn xem riêng - và khi kho lớn dần thì đây là bộ lọc
    // họ tìm đầu tiên. Chỉ hiện hàng này khi thật sự có hàng cộng đồng.
    const congDong = cungLoai.filter(g => !g.verified);
    const laDaCai = _kho.nhom === "Đã cài";
    const laCongDong = _kho.nhom === "Cộng đồng";
    const showingUpdates = inUpdatesGroup();
    const q = _kho.tim.trim().toLowerCase();
    if (!SAP[_kho.sap]) _kho.sap = docSap();
    const matches = g => !q || (nn(g.name, g.id) + " " + nn(g.description) + " " + g.id).toLowerCase().includes(q);
    const hop = sapXep(cungLoai, _kho.sap).filter(g =>
      (_kho.nhom === "Tất cả"
        || (laDaCai ? g.installed
            : showingUpdates ? coBanMoi(g)
            : laCongDong ? !g.verified
            : (g.nhom || "Khác") === _kho.nhom))
      && matches(g));
    // Typed words that find nothing here but would on the All tab: the empty grid offers that search, with the
    // count, instead of leaving the user to think the Store does not have it.
    const elsewhere = (q && !hop.length && _kho.loai !== "all") ? ds.filter(matches).length : 0;

    let gioLay = "";
    try {
      if (d.fetched_at) {
        gioLay = new Date(d.fetched_at * 1000)
          .toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
      }
    } catch (e) { gioLay = ""; }

    const soTrang = Math.max(1, Math.ceil(hop.length / MOI_TRANG));
    const trang = Math.min(Math.max(1, _kho.trang), soTrang);
    _kho.trang = trang;
    const hienThi = hop.slice((trang - 1) * MOI_TRANG, trang * MOI_TRANG);

    // The same kinds as a <select> for phones (owner, 2026-10-28: a dropdown fits a phone better
    // than six squeezed buttons). Each option keeps its count and its "N new" badge as text.
    const chonLoai = dsLoai.map(k => {
      const trong = ds.filter(g => trongTab(g, k));
      const nMoi = trong.filter(coBanMoi).length;
      // On a phone this select sits beside the group select, whose first option is also "All": two boxes reading
      // the same word. So here the All tab is spelled out as "All kinds".
      return '<option value="' + k + '"' + (k === _kho.loai ? " selected" : "") + '>'
        + esc(tw(k === "all" ? "store.kind.all_kinds" : LOAI[k].nhan)) + ' (' + trong.length + ')'
        + (nMoi ? ' · ' + esc(tw("store.tab_new_count", { count: nMoi })) : "") + '</option>';
    }).join("");
    const tabLoai = dsLoai.map(k => {
      const on = k === _kho.loai;
      const trong = ds.filter(g => trongTab(g, k));
      const nMoi = trong.filter(coBanMoi).length;
      return '<button class="kho-tab' + (on ? " on" : "") + '" data-kho-loai="' + k + '">'
        + esc(tw(LOAI[k].nhan))
        + ' <span class="kho-dem">' + trong.length + '</span>'
        // Huy hiệu ngay trên TAB, không chỉ trong lưới: mục đích là thấy được bản mới nằm ở
        // tab nào mà không phải bấm thử từng tab một.
        + (nMoi ? ' <span class="kho-dem moi">' + tw("store.tab_new_count", { count: nMoi })
                  + '</span>' : "")
        + '</button>';
    }).join("");

    // `badge`: the count drawn as the accent pill the tabs use for new versions, so work waiting stands out.
    const hangNhom = (ten, so, on, ngan, nhan, badge) =>
      '<button class="kho-nav' + (on ? " on" : "") + (ngan ? " ngan" : "") + '" data-kho-nhom="'
      + esc(ten) + '"><span>' + esc(nhan || ten) + '</span><span class="'
      + (badge ? "kho-dem moi" : "kho-navdem") + '">' + so + '</span></button>';

    // Băng báo bản mới, đặt TRÊN tabs vì nó nói chuyện của cả kho chứ không riêng tab nào.
    // Mỗi chip nhảy thẳng sang đúng tab và lọc sẵn, nên từ lúc thấy tới lúc bấm Cập nhật là
    // một cú bấm.
    const bangMoi = capNhat.length
      ? '<div class="kho-bao-moi">' + ic("arrow-up")
        + '<span><b>' + tw("store.updates_count", { count: capNhat.length }) + '</b> '
        + tw("store.updates_tail") + '</span>'
        + dsLoai.filter(k => k !== "repo" && capNhat.some(g => (g.kind || "bundle") === k))
            .map(k => '<button class="kho-chip" data-kho-moi="' + k + '">'
              + esc(tw(LOAI[k].nhan)) + ' ('
              + capNhat.filter(g => (g.kind || "bundle") === k).length + ')</button>').join("")
        // 2026-12-14: one button for every pack in the banner. From two packs up; a single one has its own
        // button on its card, with the full confirm screen.
        + (capNhat.length > 1
            ? '<button class="kho-btn kho-btn-chinh kho-update-all" data-kho-update-all>'
              + ic("download") + esc(tw("store.update_all.btn")) + '</button>'
            : "")
        + '</div>'
      : "";

    // Group filter as a native <select> in the pinned bar, shown on phones in place of the column:
    // a wrapped row of ten pills pushed the cards a full screen down, and a sideways strip hides
    // the groups at its end. The select shows every group and costs one row.
    // One list feeds both: [filter key, count, label, starts the field groups, count drawn as a badge].
    // The update row (owner, 2026-12-28) is always there and counts every kind, whatever tab is open: it used to
    // show only when the open tab had an update, so there was no fixed place to look. Pressing it lists what it counts.
    // Only a chip of the banner narrows the list to one kind; the row then counts that kind, like the cards beside it.
    const dueCount = showingUpdates ? cungLoai.filter(coBanMoi).length : capNhat.length;
    const dsNhom = [["Tất cả", cungLoai.length, tw("studio.all")], ["Đã cài", daCai.length, tw("ol.installed")],
        ["Có bản mới", dueCount, tw("store.updates_group"), false, dueCount > 0]]
      .concat(congDong.length ? [["Cộng đồng", congDong.length, tw("store.community")]] : [])
      .concat(tenNhom.map((t, i) => [t, dem[t], labels.get(t), i === 0]));
    const chonNhom = dsNhom.map(([ten, so, nhan]) => '<option value="' + esc(ten) + '"'
      + (_kho.nhom === ten ? " selected" : "") + '>' + esc(nhan) + ' (' + so + ')</option>').join("");

    // Refresh and Install from .zip, drawn twice: in the navbar (computer) and beside the search
    // box (phone), CSS shows one. Hence data attributes rather than ids. The catalog time rides on
    // the Refresh tooltip: without it "why don't I see the new version" has no answer, but as
    // text in the navbar it pushed Refresh past the edge (0.390.0).
    const nutHd = '<button class="mp-btn kho-hd-btn" data-kho-lammoi="1"'
      + (gioLay ? ' title="' + esc(tw("store.catalog_at", { luc: gioLay })) + '"' : "")
      + ' aria-label="' + esc(tw("store.refresh")) + '">'
      + ic("rotate-cw") + '<span>' + tw("store.refresh") + '</span></button>'
      + '<button class="mp-btn kho-hd-btn" data-kho-zip="1" aria-label="' + esc(tw("store.from_zip")) + '">'
      + ic("upload-cloud") + '<span>' + tw("store.from_zip") + '</span></button>';

    const nhoConTro = ghiConTro(host);
    host.innerHTML =
      (d.stale ? '<div class="conn-guide" style="border-left:3px solid var(--warn,#e0a33e);padding-left:10px;margin-bottom:12px">' + tw("store.stale") + '</div>' : "")
      + bangMoi
      // The Store's own navbar: kind tabs on the left, Refresh and Install from .zip on the right,
      // one row that stays pinned while the cards scroll (owner, 2026-10-28). On phones the six
      // tabs need the whole row, so the two buttons move next to the search box as icons.
      + '<div class="kho-thanh">'
      + '<div class="kho-tabs">' + tabLoai + '</div>'
      + '<select class="js-input kho-chon-loai" id="pkLoai" aria-label="' + esc(tw("store.kind_label")) + '">'
      + chonLoai + '</select>'
      + '<select class="js-input kho-chon-nhom" id="pkNhom" aria-label="' + esc(tw("studio.groups")) + '">'
      + chonNhom + '</select>'
      + '<div class="kho-hd">'
      + nutHd
      + '</div></div>'
      + '<div class="kho-than">'
      + '<div class="kho-chinh">'
      + '<div class="cat-tools kho-loc">'
      // Width comes from CSS, not written here: on a phone this box takes the whole row, and an
      // inline style cannot be overridden by a media query without !important.
      + '<input class="js-input kho-tim" id="pkQ" placeholder="'
      + esc(tw("store.search_ph", { loai: tw(LOAI[_kho.loai].nhan) }))
      + '" value="' + esc(_kho.tim) + '">'
      + '<span class="kho-hd kho-hd-dt">' + nutHd + '</span>'
      + '<label class="kho-sap"><span>' + tw("store.sort_label") + '</span>'
      + '<select class="js-input" id="pkSap">'
      + Object.keys(SAP).map(k => '<option value="' + k + '"' + (k === _kho.sap ? " selected" : "") + '>'
          + esc(tw(SAP[k])) + '</option>').join("")
      + '</select></label>'
      + '<span class="prov-meta kho-so-muc">'
      + (laDaCai ? tw("store.count_installed", { count: hop.length })
         : showingUpdates ? tw("store.count_updates", { count: hop.length })
         : laCongDong ? tw("store.count_community", { count: hop.length })
         : tw("store.count_items", { count: hop.length })) + '</span>'
      + '</div>'
      + '<div class="cat-grid" id="pkGrid">' + hienThi.map(g => theKho(g, _kho.loai === "all")).join("") + '</div>'
      + (hienThi.length ? "" : '<div class="mp-empty">'
          + (laDaCai ? tw("store.empty_installed", { loai: esc(tw(LOAI[_kho.loai].nhan)) })
             // Typed words that match none of the updates do not mean everything is up to date.
             : (showingUpdates && !q)
                 ? (_kho.loai === "all" ? tw("store.empty_updates_all")
                                        : tw("store.empty_updates", { loai: esc(tw(LOAI[_kho.loai].nhan)) }))
             : tw("store.empty_filter"))
          + (elsewhere
              ? '<div class="kho-search-all"><button class="kho-btn kho-btn-phu" data-kho-search-all="1">'
                + esc(tw("store.search_all", { count: elsewhere })) + '</button></div>'
              : "")
          + '</div>')
      + (soTrang > 1
          ? '<div class="kho-trang"><span class="prov-meta">'
            + tw("store.paging", { tu: ((trang - 1) * MOI_TRANG + 1),
                                   den: Math.min(trang * MOI_TRANG, hop.length),
                                   tong: hop.length })
            + '</span><span class="kho-trang-so">'
            + '<button class="kho-so" data-kho-trang="' + (trang - 1) + '"' + (trang === 1 ? " disabled" : "")
            + ' aria-label="' + esc(tw("store.page_prev")) + '">' + ic("chevron-left") + '</button>'
            + Array.from({ length: soTrang }, (_, i) =>
                '<button class="kho-so' + (i + 1 === trang ? " on" : "") + '" data-kho-trang="'
                + (i + 1) + '">' + (i + 1) + '</button>').join("")
            + '<button class="kho-so" data-kho-trang="' + (trang + 1) + '"' + (trang === soTrang ? " disabled" : "")
            + ' aria-label="' + esc(tw("store.page_next")) + '">' + ic("chevron-right") + '</button>'
            + '</span></div>'
          : "")
      + '</div>'
      // Group column on the RIGHT (owner, 2026-10-28): the app sidebar is already on the left,
      // and two menus side by side read as one long menu.
      + '<div class="kho-cot">'
      + '<div class="kho-cot-tieu">' + tw("studio.groups") + '</div>'
      + dsNhom.map(([ten, so, nhan, ngan, badge]) => hangNhom(ten, so, _kho.nhom === ten, !!ngan, nhan, badge)).join("")
      + '</div>'
      + '</div>';

    traConTro(host, nhoConTro);

    const lai = () => veLuoi(el, host);
    const doiLoai = (k, keepSearch) => {
      _kho.loai = k; _kho.nhom = "Tất cả"; _kho.trang = 1;
      if (keepSearch !== true) _kho.tim = "";
      lai();
    };
    host.querySelectorAll("[data-kho-loai]").forEach(b => b.onclick = () => doiLoai(b.dataset.khoLoai));
    const sl = host.querySelector ? host.querySelector("#pkLoai") : null;
    // The update group spans every kind, so choosing it moves to the All tab and drops the typed words: the grid
    // then holds exactly the packs its number counts.
    const chooseGroup = (group) => {
      _kho.nhom = group; _kho.trang = 1;
      if (inUpdatesGroup()) { _kho.loai = "all"; _kho.tim = ""; }
      lai();
    };
    host.querySelectorAll("[data-kho-nhom]").forEach(b => b.onclick = () => chooseGroup(b.dataset.khoNhom));
    // Phone: the group box already reads "Updates" when a banner chip narrowed the list to one kind, and picking the same
    // option again fires nothing. So "All kinds" in the box beside it widens the update list instead of leaving it.
    if (sl) sl.onchange = () => (sl.value === "all" && inUpdatesGroup() ? chooseGroup(_kho.nhom) : doiLoai(sl.value));
    // Chip trên băng báo: nhảy sang tab đó VÀ lọc sẵn còn mỗi gói có bản mới.
    host.querySelectorAll("[data-kho-moi]").forEach(b => b.onclick = () => {
      _kho.loai = b.dataset.khoMoi; _kho.nhom = "Có bản mới";
      _kho.trang = 1; _kho.tim = ""; lai();
    });
    host.querySelectorAll("[data-kho-update-all]").forEach(b => b.onclick = () => {
      if (b.disabled) return;
      b.disabled = true;
      freshForUpdateAll(capNhat).then(list => {
        b.disabled = false;
        if (host.isConnected === false) return;   // the Store was left while the catalog was fetched
        if (list !== capNhat) lai();              // a fresh catalog: the banner and the cards follow it
        showUpdateAll(el, host, list);
      });
    });
    // Same typed words, on the All tab.
    host.querySelectorAll("[data-kho-search-all]").forEach(b => b.onclick = () => doiLoai("all", true));
    host.querySelectorAll("[data-kho-trang]").forEach(b => b.onclick = () => {
      _kho.trang = Number(b.dataset.khoTrang); lai(); lenDauLuoi(host);
    });
    const ss = host.querySelector ? host.querySelector("#pkSap") : null;
    if (ss) ss.onchange = () => {
      _kho.sap = SAP[ss.value] ? ss.value : "de-xuat"; _kho.trang = 1;
      try { localStorage.setItem("javis.kho.sap", _kho.sap); } catch (e) {}
      lai();
    };
    const sn = host.querySelector ? host.querySelector("#pkNhom") : null;
    if (sn) sn.onchange = () => chooseGroup(sn.value);
    const o = document.getElementById("pkQ");
    if (o) {
      const loc = () => { _kho.tim = o.value; _kho.trang = 1; lai(); };
      // Bộ gõ tiếng Việt (Gboard telex, bộ gõ sẵn của macOS/iOS) dựng một chữ qua nhiều nhịp
      // composition. Vẽ lại giữa chừng là ô đang dựng chữ bị vứt đi và dấu thanh mất theo, nên
      // đợi bộ gõ chốt chữ xong (`compositionend`) rồi mới lọc.
      o.oninput = (ev) => { if (!(ev && ev.isComposing)) loc(); };
      o.oncompositionend = loc;
    }
    host.querySelectorAll("[data-kho-lammoi]").forEach(b => b.onclick = () => redrawGrid(el, host, true));
    host.querySelectorAll("[data-kho-zip]").forEach(b => b.onclick = () => manHinhChon(el, _maxMb));
    // The active tab in view: on a narrow phone the tab strip can scroll sideways.
    // Sets scrollLeft by hand: scrollIntoView would also move the page vertically.
    // One frame later: the page is drawn off screen first and has no width yet.
    const tabOn = host.querySelector ? host.querySelector(".kho-tab.on") : null;
    const dai = tabOn && tabOn.parentElement;
    if (dai && typeof requestAnimationFrame === "function") requestAnimationFrame(() => {
      if (dai.scrollWidth <= dai.clientWidth) return;
      const t = tabOn.offsetLeft, w = tabOn.offsetWidth;
      if (t < dai.scrollLeft) dai.scrollLeft = t;
      else if (t + w > dai.scrollLeft + dai.clientWidth) dai.scrollLeft = t + w - dai.clientWidth;
    });

    const theo = {};
    ds.forEach(g => { theo[g.id] = g; });
    // The same buttons work on a card and in its details window (openDetails), which closes before the action starts.
    const wire = (root) => root.querySelectorAll("[data-kho-act]").forEach(b => b.onclick = () => {
      const g = theo[b.dataset.khoId];
      if (!g) return;
      const act = b.dataset.khoAct;
      if (act === "details") return openDetails(g, wire);
      if (root !== host) dong();
      if (act === "nhapma" || act === "doima") return enterCode(g);
      if (act === "signin") return signIn(g);
      if (act === "xoama") {
        return hoi({ id: g.id, ten: nn(g.name, g.id), icon: g.icon, tieu: tw("store.paid.remove_title"),
                     canhTieu: tw("store.paid.remove"), than: esc(tw("store.paid.remove_body")), mau: "do",
                     co: tw("store.paid.remove") }).then(yes => {
          if (!yes) return;
          return saveLicenseCode("").then(r => {
            if (r.ok) redrawGrid(el, host);
            else alert(r.error);
          });
        });
      }
      if (act === "cai") return tuUrl(el, g.download.url, g.download.sha256, g);
      if (act === "go") return hopGo(el, g.replaces_installed || g.id);
      if (act === "lui") {
        return rollbackPack(g).then(r => {
          if (r.ok) redrawGrid(el, host);
          else if (!r.huy) alert(r.error);
        });
      }
      if (act === "addbrain") {
        b.disabled = true;
        return postJson("/packs/add-to-brain", {
          id: g.replaces_installed || g.id,
          brain: (typeof currentBrainPath === "function" ? currentBrainPath() : "") || "brain",
        }).then(r => {
          if (r && r.ok) redrawGrid(el, host);
          else { b.disabled = false; alert((r && r.error) || tw("store.add_to_brain_failed")); }
        });
      }
      if (act === "bat") {
        return postJson("/packs/toggle", { id: g.id, enabled: true }).then(r => {
          if (r && r.ok) redrawGrid(el, host);
          else alert((r && r.error) || tw("store.toggle_failed"));
        });
      }
      // Connector của app: `core_off` ghi vào sổ, tệp trong system/ không bị đụng.
      if (act === "coreoff") {
        return goApp(nn(g.name, g.id), g.id).then(r => {
          if (r.ok) redrawGrid(el, host);
          else if (!r.huy) alert(r.error);
        });
      }
      postJson("/connect/core-toggle", { id: g.id, off: false, confirm: true }).then(r => {
        if (r && r.ok) redrawGrid(el, host);
        else alert((r && r.error) || tw("store.toggle_failed"));
      });
    });
    wire(host);
  }


  // ---- Bước 1 của luồng "cài từ tệp": chọn tệp ----
  //
  // Trước 0.55.36 bước này không tồn tại - nút "Cài từ tệp .zip" bấm thẳng vào một <input>
  // ẩn, nên KHÔNG kéo thả được, mà kéo tệp vừa tải về vào cửa sổ lại đúng là thao tác quen tay
  // nhất. Tệ hơn: thả trượt ra ngoài thì trình duyệt MỞ tệp zip đó thay cho trang, mất sạch
  // trạng thái. Giờ có một vùng thả thật, và cả lớp phủ chặn thả trượt.
  // `tuy` (Plugins page, 2026-10-25): the same drop zone with other words and another handler, so a
  // plugin zip is picked exactly like a pack zip. {tieu, phu, tinHtml (an infoBody block),
  // gioiHan(mb), khiChon(file)}.
  function manHinhChon(el, maxMb, tuy) {
    tuy = tuy || {};
    const m = modal(
      pkmDau(null, (tuy.tieu || tw("store.from_zip")) + infoBtn(), tuy.phu || tw("store.pick.body"))
      // Trust note and what the next step shows: behind the (i) on the title; the next screen shows the real warning.
      + (tuy.tinHtml || infoBody(esc(tw("store.pick.trust"))
          + (_thuMuc ? "<br><br>" + tw("store.dir_note", { duong: "<code>" + esc(_thuMuc) + "</code>" }) : "")))
      + '<div class="pkm-than">'
      + '<label class="pkm-tha" id="pkTha">'
      + '<input type="file" accept=".zip" id="pkTepHop" style="display:none">'
      + '<span class="pkm-tha-ico">' + ic("upload-cloud") + '</span>'
      + '<span class="pkm-tha-t">' + tw("store.pick.drop") + '</span>'
      + '<span class="pkm-tha-s">' + tw("store.pick.or") + ' <u>' + tw("store.pick.browse")
      + '</u></span>'
      + '<span class="pkm-tha-n">' + (tuy.gioiHan ? tuy.gioiHan(maxMb || 25)
          : tw("store.pick.limit", { mb: (maxMb || 25) })) + '</span>'
      + '</label>'
      + '</div>'
      + '<div class="pkm-chan"><button class="mp-btn" data-act="close">'
      + tw("common.cancel") + '</button></div>', true);

    const tha = document.getElementById("pkTha");
    const inp = document.getElementById("pkTepHop");
    const chon = tuy.khiChon || ((f) => chonTep(el, f));
    inp.onchange = () => { if (inp.files && inp.files[0]) chon(inp.files[0]); };
    // Thả TRƯỢT ra ngoài vùng nhận cũng phải bị nuốt: mặc định của trình duyệt là điều hướng
    // sang chính tệp vừa thả, tức là mất trang và mất luôn việc đang làm.
    ["dragenter", "dragover", "drop"].forEach(ev =>
      m.addEventListener(ev, e => e.preventDefault()));
    ["dragenter", "dragover"].forEach(ev =>
      tha.addEventListener(ev, () => tha.classList.add("dang-keo")));
    ["dragleave", "drop"].forEach(ev =>
      tha.addEventListener(ev, () => tha.classList.remove("dang-keo")));
    tha.addEventListener("drop", e => {
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) chon(f);
    });
  }

  async function chonTep(el, file) {
    const lai = () => manHinhChon(el, _maxMb);
    // Chặn ngay ở trình duyệt thay vì tải hết vài chục MB lên rồi mới nghe server từ chối.
    if (!/\.zip$/i.test(file.name || "")) {
      manHinhLoi(tw("store.from_zip"), tw("store.not_zip", { ten: (file.name || "?") }), "", lai);
      return;
    }
    dangCho(tw("store.reading.title"), tw("store.reading.body"));
    const fd = new FormData();
    fd.append("file", file);
    let d;
    try { d = await (await fetch("/packs/inspect", { method: "POST", body: fd })).json(); }
    catch (e) { d = { ok: false, error: String(e) }; }
    if (!d || !d.ok) {
      manHinhLoi(tw("store.from_zip"), (d && d.error) || tw("store.bad_zip"), d && d.stage, lai);
      return;
    }
    manHinhDongY(d, el, lai);
  }

  // ---- Plugins page: install ONE plugin from a .zip (owner request 2026-10-25) ----
  //
  // Same machinery as a pack zip: the drop zone above, `/plugins/inspect` (which runs the pack
  // zip rules on the server), a confirmation drawn ONLY from that result, then `/plugins/install`
  // with the inspected sha256. A full store pack zip dropped here gets the PACK confirmation and
  // `/packs/install`, not a second copy of it.
  const MM_KEY = { readonly: "cs.pl_mm_readonly", safe: "cs.pl_mm_safe", full: "cs.pl_mm_full" };
  const PL_FILES_SHOWN = 12;

  // Pure: what the confirmation shows, from the inspect result alone. Exposed for the node test.
  function pluginZipView(d) {
    d = d || {};
    const files = d.files || [];
    const notes = ["off"];
    if (d.existing) notes.push("exists");
    if (d.vault_shadow) notes.push("vault");
    if (d.user_gate === false) notes.push("gate");
    return {
      tools: (d.tools || []).map(x => ({ name: String((x && x.name) || ""),
                                         mm: MM_KEY[x && x.min_mode] ? x.min_mode : "readonly" })),
      hooks: (d.hooks || []).map(String),
      files: files.slice(0, PL_FILES_SHOWN).map(f => String(f.path || "")),
      moreFiles: Math.max(0, (d.file_count || files.length) - PL_FILES_SHOWN),
      needsReplace: !!d.existing,
      zipAskedOn: !!d.enabled_in_zip,
      notes: notes,
    };
  }

  // o = {brain, maxMb, xong(result)}: `xong` redraws the Plugins page after an install.
  function caiPluginZip(o) {
    o = o || {};
    const lai = () => manHinhChon(null, o.maxMb || _maxMb, {
      tieu: tw("plzip.pick_title"), phu: tw("plzip.pick_body"),
      tinHtml: infoBody(esc(tw("plzip.pick_trust"))),
      gioiHan: (mb) => tw("plzip.pick_limit", { mb: mb }),
      khiChon: (f) => chonTepPlugin(f, o, lai),
    });
    lai();
  }

  async function chonTepPlugin(file, o, lai) {
    const tieu = tw("plzip.pick_title");
    if (!/\.zip$/i.test(file.name || "")) {
      manHinhLoi(tieu, tw("store.not_zip", { ten: (file.name || "?") }), "", lai);
      return;
    }
    dangCho(tieu, tw("plzip.reading"));
    const fd = new FormData();
    fd.append("file", file);
    fd.append("brain", o.brain || "brain");
    let d;
    try { d = await (await fetch("/plugins/inspect", { method: "POST", body: fd })).json(); }
    catch (e) { d = { ok: false, error: String(e) }; }
    if (!d || !d.ok) {
      manHinhLoi(tieu, (d && d.error) || tw("store.bad_zip"), d && d.stage, lai);
      return;
    }
    if (d.kind === "pack") {
      manHinhDongY(d, document.createElement("div"), lai, {
        sauKhiCai: (r) => { if (typeof o.xong === "function") o.xong({ kind: "pack", ok: !!(r && r.ok), id: r && r.id }); },
      });
      return;
    }
    manHinhPlugin(d, o, lai);
  }

  function manHinhPlugin(d, o, lai) {
    const v = pluginZipView(d);
    const oBang = (nhan, gt, phu, rong) =>
      '<div class="pkm-o' + (rong ? " rong" : "") + '"><div class="pkm-o-nhan">' + nhan + '</div>'
      + gt + (phu ? '<div class="pkm-o-phu">' + phu + '</div>' : "") + '</div>';
    const canh = (mau, icon, tieu, than) => '<div class="pkm-canh ' + mau + '"><div class="pkm-canh-tieu">'
      + ic(icon) + tieu + '</div><div>' + than + '</div></div>';
    const bang = [
      oBang(tw("store.inspect.file"), '<div class="pkm-o-gt">'
        + esc(d.filename || tw("store.inspect.file_fallback"))
        + ' <span class="nhe">· ' + co(d.size) + '</span></div>'),
      oBang(tw("store.inspect.sha"),
        '<div class="pkm-o-ma">' + esc((d.sha256 || "").slice(0, 20)) + '…</div>',
        tw("store.inspect.sha_note")),
      oBang(tw("plzip.tools"), '<div class="pkm-o-gt">'
        + (v.tools.length
          ? v.tools.map(x => '<div><code>' + esc(x.name) + '</code> <span class="pkm-nhe">· '
              + esc(tw("cs.pl_minmode", { muc: tw(MM_KEY[x.mm]) })) + '</span></div>').join("")
          : esc(tw("plzip.no_tools")))
        + '</div>', v.tools.length ? tw("plzip.tools_note") : "", true),
      v.hooks.length ? oBang(tw("plzip.hooks"), '<div class="pkm-o-gt">'
        + v.hooks.map(h => '<code>' + esc(h) + '</code>').join(", ") + '</div>', "", true) : "",
      oBang(tw("plzip.files"), '<div class="pkm-o-gt">'
        + esc(tw("plzip.files_sum", { count: d.file_count || v.files.length, size: co(d.unpacked) || "0 B" }))
        + '</div>', v.files.map(f => '<code>' + esc(f) + '</code>').join(", ")
        + (v.moreFiles ? " " + esc(tw("plzip.files_more", { count: v.moreFiles })) : ""), true),
      oBang(tw("plzip.target"), '<div class="pkm-o-ma">' + esc(d.target || "") + '</div>',
        tw("plzip.target_note"), true),
    ].filter(Boolean).join("");

    const ghiChu = v.notes.map(k => {
      if (k === "off") return canh("tin", "info", esc(tw("plzip.off_title")),
        esc(tw("plzip.off_body")) + (v.zipAskedOn ? " " + esc(tw("plzip.off_zip")) : ""));
      if (k === "vault") return canh("vang", "info", esc(tw("plzip.vault_title")), esc(tw("plzip.vault_body")));
      if (k === "gate") return canh("vang", "triangle-alert", esc(tw("plzip.gate_title")),
        tw("plzip.gate_body", { bien: "<code>JAVIS_ENABLE_USER_PLUGINS=false</code>" }));
      return "";
    }).join("");

    // The replace question sits right under the description: it is what keeps Install disabled,
    // so it must be seen without scrolling.
    const thayHtml = v.needsReplace
      ? canh("vang", "info", esc(tw("plzip.exists_title")),
          esc(tw("plzip.exists_body", { ver: (d.existing && d.existing.version) || "?" })))
        + '<button class="pkm-gat" id="pzThay" type="button" aria-pressed="false">'
        + '<span><span class="pkm-gat-t">' + esc(tw("plzip.replace")) + '</span>'
        + '<span class="pkm-gat-s">' + esc(tw("plzip.replace_note")) + '</span></span>'
        + '<span class="pkm-cong"><span></span></span></button>'
      : "";

    modal(
      pkmDau({ id: d.slug || "", name: d.name || d.slug || "", icon: "puzzle" }, esc(d.name || d.slug)
          + (d.version ? '<span class="pkm-ver">v' + esc(d.version) + '</span>' : ""),
        '<code>' + esc(d.slug) + '</code>'
          + (d.author ? ' · ' + tw("store.inspect.author", { ten: esc(d.author) }) : ""))
      + '<div class="pkm-than">'
      + (d.description ? '<p class="pkm-mota">' + esc(d.description) + '</p>' : "")
      + thayHtml
      + '<div class="pkm-bang">' + bang + '</div>'
      // Not foldable, not softened: this is the screen where foreign code is let in.
      + canh("do", "triangle-alert", esc(tw("plzip.code_title")), esc(tw("plzip.code_body")))
      + ghiChu
      + '</div>'
      + '<div class="pkm-chan"><span class="mp-note" id="pzNote"></span>'
      + '<button class="mp-btn" id="pzKhac">' + tw("store.pick_other_file") + '</button>'
      + '<button class="mp-btn primary" id="pzCai"' + (v.needsReplace ? " disabled" : "") + '>'
      + esc(tw(v.needsReplace ? "plzip.install_replace" : "plzip.install")) + '</button></div>', true);

    // Focus on the LEFT button: an Enter out of habit must not mean "install foreign code".
    const khac = document.getElementById("pzKhac");
    if (khac) { khac.focus(); khac.onclick = lai; }
    const nut = document.getElementById("pzCai");
    const thay = document.getElementById("pzThay");
    if (thay) thay.onclick = () => {
      const on = thay.getAttribute("aria-pressed") !== "true";
      thay.setAttribute("aria-pressed", on ? "true" : "false");
      nut.disabled = !on;
    };
    const note = document.getElementById("pzNote");
    nut.onclick = async () => {
      const replace = !!(thay && thay.getAttribute("aria-pressed") === "true");
      if (v.needsReplace && !replace) return;
      nut.disabled = true;
      note.textContent = tw("store.installing");
      const r = await postJson("/plugins/install", {
        staging_id: d.staging_id, consent_sha256: d.sha256, replace: replace,
        brain: o.brain || "brain",
      });
      if (!r || !r.ok) {
        note.textContent = (r && r.error) || tw("store.install_failed");
        nut.disabled = false;
        return;
      }
      dong();
      if (typeof o.xong === "function") o.xong(Object.assign({ kind: "plugin" }, r));
    };
  }

  async function hopGo(el, pid) {
    dangCho(tw("store.rm.title"), tw("store.rm.checking"));
    let d;
    try {
      d = await (await fetch("/packs/uninstall-plan?id=" + encodeURIComponent(pid) + brainQuery("&"))).json();
    } catch (e) { d = { ok: false, error: String(e) }; }
    if (!d || !d.ok) {
      manHinhLoi(tw("store.rm.title"), (d && d.error) || tw("store.rm.read_failed"), d && d.stage);
      return;
    }
    const kn = d.connections || [];
    const xoa = (d.vault || {}).xoa || [];
    const vaultBrain = String((d.vault || {}).brain_name || "");
    const giu = (d.vault || {}).giu || [];
    modal(pkmDau(d, tw("store.rm.heading", { ten: esc(nn(d.name, d.id)) }),
                 '<code>' + esc(d.id) + '</code>')
      + '<div class="pkm-than">'
      + '<div class="pkm-canh do"><div class="pkm-canh-tieu">' + ic("triangle-alert")
      + tw("store.rm.lose") + '</div>'
      + '<ul class="pkm-mat">'
      + '<li>' + tw("store.rm.files") + ' <span style="opacity:.65">(' + co(d.bytes) + ')</span></li>'
      + ((d.connectors || []).length
          ? '<li>' + tw("store.rm.services", { count: d.connectors.length }) + '</li>' : "")
      // Kết nối theo gói bị xoá THEO, và nói thẳng ra chứ không giấu trong một ô tick: để lại
      // một hàng kết nối chết vẫn là để lại credential của nó trên đĩa.
      + (kn.length
          ? '<li><b>' + tw("store.rm.conns", { count: kn.length }) + '</b>: '
            + kn.map(x => esc(x.label)).join(", ")
            + '<div class="pkm-o-phu">' + tw("store.rm.conns_note") + '</div>'
            + '</li>' : "")
      + (xoa.length
          ? '<li>' + (vaultBrain ? tw("store.rm.vault_in", { count: xoa.length, brain: esc(vaultBrain) })
                                 : tw("store.rm.vault", { count: xoa.length }))
            + ' <span style="opacity:.65">('
            + xoa.map(x => esc(x.slug)).join(", ") + ')</span>'
            // Another brain than the one open: the items go from a place the user is not looking at. Say it.
            + ((d.vault || {}).other_brain
                ? '<div class="pkm-o-phu"><b>' + tw("store.rm.vault_other") + '</b></div>' : "")
            + '</li>' : "")
      + '</ul></div>'
      // Thứ người dùng đã sửa thì KHÔNG bị xoá, và phải nói ra - nếu không họ sẽ tưởng mất.
      + (giu.length
          ? '<div class="pkm-canh tin"><div class="pkm-canh-tieu">' + ic("check")
            + tw("store.rm.kept") + '</div><div>' + giu.map(x => esc(x.slug)).join(", ")
            + '</div></div>' : "")
      + ((d.plugin_data || []).length
          ? '<button class="pkm-gat" id="pkData" type="button" aria-pressed="false">'
            + '<span><span class="pkm-gat-t">' + tw("store.rm.purge") + '</span>'
            + '<span class="pkm-gat-s">' + tw("store.rm.purge_note") + '</span></span>'
            + '<span class="pkm-cong"><span></span></span></button>' : "")
      + '</div>'
      + '<div class="pkm-chan"><span class="mp-note" id="pkNote2"></span>'
      + '<button class="mp-btn" data-act="close">' + tw("common.cancel") + '</button>'
      + '<button class="mp-btn danger" id="pkGoOk">' + tw("proj.remove_short")
      + '</button></div>', true);
    const huy = document.querySelector("#packModal .pkm-chan .mp-btn");
    if (huy) huy.focus();
    const dl = document.getElementById("pkData");
    if (dl) dl.onclick = () => dl.setAttribute("aria-pressed",
      dl.getAttribute("aria-pressed") === "true" ? "false" : "true");
    const note = document.getElementById("pkNote2");
    document.getElementById("pkGoOk").onclick = async () => {
      note.textContent = tw("store.rm.working");
      const r = await postJson("/packs/uninstall", {
        id: pid, purge_data: !!(dl && dl.getAttribute("aria-pressed") === "true"),
      });
      if (!r || !r.ok) { note.textContent = (r && r.error) || tw("store.rm.failed"); return; }
      dong();
      veLai(el);
    };
  }

  // A local install with no password: every other page is open, but the Store needs a real session and
  // none can exist until a password is set (owner report 2026-11-17). The server says so with
  // `need_password`; this adds the one button that fixes it, straight to the Account page.
  function showNeedPassword(box) {
    const btn = document.createElement("button");
    btn.className = "mp-btn primary";
    btn.type = "button";
    btn.id = "pkSetPassword";
    btn.style.marginTop = "12px";
    btn.textContent = tw("store.set_password");
    btn.onclick = () => {
      const s = window.Alpine && Alpine.store("nav");
      if (s && s.go) s.go("account");
    };
    const msg = box.firstElementChild || box;
    msg.appendChild(document.createElement("br"));
    msg.appendChild(btn);
  }

  // console.js gọi hàm này MỖI LẦN điều hướng vào trang kho, và chỉ lúc đó. Nên đây là chỗ
  // đúng để chốt đường về của lượt mới: lấy thứ `moKho` vừa đặt (nếu vào bằng tab), hoặc
  // không có gì (nếu vào từ thanh bên).
  async function render(el) {
    _veLuot = _veTrang;
    _veTrang = null;
    return veLai(el);
  }

  async function veLai(el) {
    el.innerHTML = '<div class="pg-loading pg-page">' + esc(tw("sess.loading")) + '</div>';
    let d;
    try { d = await (await fetch("/packs")).json(); }
    catch (e) {
      _openUpdatesNext = false;     // or a later visit from the sidebar would open on the update list
      el.innerHTML = '<div class="cview-placeholder">' + tw("cs.cn_load_err") + '</div>';
      return;
    }
    if (d && d.error) {
      _openUpdatesNext = false;
      el.innerHTML = '<div class="cview-placeholder">' + esc(d.error) + '</div>';
      if (d.need_password) showNeedPassword(el);
      return;
    }
    // Bộ lọc loại thì lấy rồi XOÁ NGAY: nó là ý định của MỘT lần bấm tab. Giữ lại thì lần sau
    // vào kho vẫn thấy lưới bị cắt còn một loại mà không có gì giải thích.
    //
    // Nút quay lại thì đọc `_veLuot` - đã chốt ở `render()` cho cả lượt - nên nó sống qua mọi
    // lần vẽ lại mà không dính sang lượt sau.
    const loaiDau = _loaiCho;
    const timDau = _timCho;
    const onlyUpdates = _openUpdatesNext;
    const veTrang = _veLuot;
    _loaiCho = "";
    _timCho = "";
    _openUpdatesNext = false;

    el.innerHTML =
      // Nút quay lại: chỉ hiện khi VÀO TỪ một trang năng lực. Vào thẳng từ thanh bên thì không
      // có chỗ nào để quay về, và một cái nút dẫn đi đâu đó ngẫu nhiên còn tệ hơn không có.
      (veTrang
        ? '<button class="kho-quaylai" id="pkQuayLai">← '
          + tw("store.back_to", { trang: esc(veTrang.nhan) }) + '</button>'
        : "")
      // No heading and no intro here (owner, 2026-10-28): the page header right above already says
      // "Javis Store" and what it holds, and the cards explain themselves. Where installs land on
      // disk moved into the (i) of the Install from .zip dialog, the one place it matters.
      + '<div class="kho-khoi">'
      + (d.disabled
        ? '<div class="conn-guide" style="border-left:3px solid var(--warn,#e0a33e);padding-left:10px;margin-bottom:12px">'
          + tw("store.disabled_env", { bien: '<code>JAVIS_DISABLE_PACKS</code>' }) + '</div>'
        : "")
      + '<div id="pkKho"></div>'
      + '</div>';

    _maxMb = d.max_mb || 25;
    _thuMuc = d.dir || "";
    const nutVe = document.getElementById("pkQuayLai");
    if (nutVe) nutVe.onclick = () => {
      const s = window.Alpine && Alpine.store("nav");
      if (s && s.go) s.go(veTrang.id);
    };
    const hostKho = document.getElementById("pkKho");
    if (hostKho) veKho(el, hostKho, false, loaiDau, timDau, onlyUpdates);
  }

  // Mở kho với một loại đã lọc sẵn. Tab "Kho cài đặt" trên trang Trợ lý / Kỹ năng / Quy
  // trình / Plugin gọi hàm này, nên bốn trang KHÔNG ai nhúng một bản sao của lưới kho: chỉ có
  // một kho, một chỗ sửa, và người dùng học một lần là xong.
  //
  // `tim` là từ khoá điền sẵn vào ô tìm. Dùng cho đường "kết nối này đang dừng vì dịch vụ của
  // nó đã ra kho" trên trang Ứng dụng: bấm một nút là tới thẳng đúng gói cần cài, thay vì thả
  // người dùng vào một kho vài chục mục rồi bảo họ tự tìm cái vừa biến mất.
  // `onlyUpdates` opens on the "Có bản mới" group: only the installed packs with a newer version.
  function moKho(loai, tuTrang, nhanTrang, tim, onlyUpdates) {
    _loaiCho = LOAI[loai] ? loai : "";
    _veTrang = tuTrang ? { id: tuTrang, nhan: nhanTrang || tuTrang } : null;
    _timCho = tim || "";
    _openUpdatesNext = !!onlyUpdates;
    if (window.Alpine && Alpine.store("nav")) Alpine.store("nav").go("packs");
  }

  // `coBanMoi` và `nutThe` phơi ra để test GỌI THẬT chứ không quét chuỗi: phép so phiên bản là
  // thứ quyết định người dùng có thấy nút cập nhật hay không, và một canary đọc chữ thì vẫn
  // xanh y nguyên khi phép so bị đảo ngược. `veKho` phơi ra cùng lý do: ô tìm trong kho
  // chỉ gõ được đúng một chữ rồi văng con trỏ, và chỉ có gõ THẬT qua đường vẽ lại mới bắt
  // được lỗi đó.
  window.JavisPacks = { render: render, moKho: moKho, LOAI: LOAI, goApp: goApp, hoi: hoi,
                        coBanMoi: coBanMoi, nutThe: nutThe, theKho: theKho, rollbackPack: rollbackPack,
                        ghiConTro: ghiConTro, traConTro: traConTro, veKho: veKho,
                        caiGoiKho: caiGoiKho, caiPluginZip: caiPluginZip,
                        showNeedPassword: showNeedPassword,
                        pluginZipView: pluginZipView,
                        updatePlan: updatePlan, updateGuard: updateGuard, runUpdateAll: runUpdateAll,
                        showUpdateAll: showUpdateAll, freshForUpdateAll: freshForUpdateAll,
                        licenseCode: licenseCode, licenseFromHash: licenseFromHash, buyHref: buyHref,
                        openDetails: openDetails, detailsBody: detailsBody, detailsFoot: detailsFoot,
                        paidRows: paidRows, markPaid: markPaid, saveLicenseCode: saveLicenseCode,
                        acceptLicenseLink: acceptLicenseLink, codeForm: codeForm, licenseError: licenseError,
                        emailShape: emailShape, giftCode: giftCode, handoffFromHash: handoffFromHash, signinError: signinError,
                        signIn: signIn, signInPack: signInPack, acceptHandoffLink: acceptHandoffLink,
                        signinState: () => S };
})();
