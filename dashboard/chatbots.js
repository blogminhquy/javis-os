// ============================================================
// Javis - Trang Chatbot: quản lý các Bot chuyên trách (mỗi bot một Agent, một brain,
// một token Telegram riêng). console.js gọi window.JavisChatbots.render(el).
//
// UX dựng theo hướng NHIỀU BOT ngay từ đầu dù lần đầu chỉ chạy một con: lưới thẻ, ô tìm,
// thêm/sửa/xoá, bật/tắt tại chỗ. Thêm bot thứ hai không phải sửa lại giao diện.
//
// Xem docs/dev/2026-08-bot-chuyen-trach-spec.md
// ============================================================
(function () {
  "use strict";

  // Locale để định dạng số/ngày. Lấy từ i18n chứ KHÔNG khoá "vi-VN": người dùng đổi
  // ngôn ngữ giao diện thì ngày giờ phải đổi theo, nếu không thì nửa màn hình tiếng Anh
  // mà ngày vẫn dd/mm/yyyy kiểu Việt.
  const LOC = () => (window.JavisI18n && JavisI18n.locale()) || "vi-VN";
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  // (i) button (info-tip.js, 0.214.0): explanations sit behind it; without the helper (Node tests) they draw open.
  function infoBtn() { var J = typeof window !== "undefined" && window.JavisInfo; return J ? J.btn(window.t("info.more")) : ""; }
  function infoBody(html) {
    var J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.body(html) : '<div class="info-body">' + html + "</div>";
  }
  function el(html) { var d = document.createElement("div"); d.innerHTML = html.trim(); return d.firstChild; }
  function brain() { try { return (window.currentBrainPath && window.currentBrainPath()) || "brain"; } catch (e) { return "brain"; } }

  async function api(url, opts) {
    var r = await fetch(url, opts || {});
    var d = null;
    try { d = await r.json(); } catch (e) { d = {}; }
    if (!r.ok || d.ok === false) throw new Error((d && d.error) || window.t("cb.loi_ma", { ma: r.status }));
    return d;
  }
  function fd(obj) {
    var f = new FormData();
    Object.keys(obj || {}).forEach(function (k) { if (obj[k] != null) f.append(k, obj[k]); });
    return f;
  }

  // Bốn trạng thái THẬT, không phải hai. "Bot chết âm thầm" là thứ chủ chỉ phát hiện khi
  // có người phàn nàn, nên lỗi phải là một ô màu nhìn thấy được chứ không phải sự vắng mặt.
  var TRANG_THAI = {
    running:  { nhan: "cb.tt_dang_chay", mau: "ok" },
    starting: { nhan: "cb.tt_khoi_dong", mau: "wait" },
    error:    { nhan: "cb.tt_loi", mau: "err" },
    off:      { nhan: "cb.tt_tat", mau: "off" },
  };

  // Nhãn + cảnh báo của từng mức quyền do SERVER cấp (kèm trong GET /chatbots). Không chép
  // cứng ở đây: chép rồi thì một hôm server siết thêm rào mà ô cảnh báo vẫn hứa như cũ, và
  // chủ bấm đồng ý dựa trên một câu đã sai.
  var _bots = [], _q = "", _host = null, _mucDS = [], _timer = null, _dauVet = "";
  // Danh sách kênh do SERVER cấp (kèm chỗ lấy token và kênh đó KHÔNG làm được gì). Không chép
  // cứng ở đây: hôm nào Zalo mở API gửi tài liệu thì server đổi một chỗ, giao diện theo ngay.
  var _kenhDS = [], _kenhLoc = "";
  // Tài khoản kênh chưa bot nào trực (server cấp kèm GET /chatbots). Form tạo bot cho CHỌN
  // trong danh sách này thay vì bắt dán token; dán token mới cũng được, và token đó thành một
  // tài khoản ở tab Tài khoản bot.
  var _tkRanh = [];
  // Tài khoản kênh đang do MỘT bot trực (0.65.9): form Bot mới hiện chúng mờ kèm tên bot giữ, thay vì giấu đi.
  var _tkBan = [];
  // The system timezone (Settings, locale.tz) from GET /chatbots: what "Follow the system" means in the active-hours picker.
  var _systemTz = "";

  // Kênh KHÔNG đoán theo id: mọi thứ (nhãn, logo, năng lực) lấy từ danh sách server cấp. Kênh
  // lạ (server mới có kênh mà giao diện cũ) thì hiện tên trần, không vẽ nhầm logo kênh khác.
  function kenhCua(id) {
    for (var i = 0; i < _kenhDS.length; i++) if (_kenhDS[i].id === id) return _kenhDS[i];
    return { id: id || "", nhan: id || "", logo: "", lay_token: "", co_nhom: false, gui_tai_lieu: false,
             tien_to_ten: "", tom_tat: "", nang_luc: {} };
  }
  function logoKenh(id, size) {
    var k = kenhCua(id);
    return k.logo ? Icons.kenh(k.logo, { size: size || "13px" }) : "";
  }

  // Nhãn kênh: LOGO + tên. Đây là thứ phân biệt hai con bot trong cùng một lưới thẻ, nên nó
  // phải bắt mắt trước khi người ta kịp đọc chữ - xem khối chú thích ở Icons.kenh.
  function chipKenh(id, cls) {
    return '<span class="cb-kenh-chip ' + (cls || "") + '">' + logoKenh(id) +
           " " + esc(kenhCua(id).nhan) + "</span>";
  }
  // Chip MỘT tài khoản kênh trên thẻ bot: logo kênh + tên tài khoản phía nền tảng.
  // Tên hiện trên chip kênh. Kênh có tiền tố tên (Telegram "@") thì id CHÍNH là tên đọc được, giữ như cũ. Kênh khác
  // (Messenger, Zalo OA...) có id là một dãy số: chủ repo 19/11/2026 nhìn thẻ bot thấy toàn Page ID, không biết
  // Fanpage nào. Thứ tự: nhãn chủ tự đặt (tên viết tắt), tên thật kênh hỏi được (meta.bot_name), rồi mới tới id.
  // Nhãn tự sinh (trùng id, tên kênh, hay tên bot khi Trang được dán token từ form bot) không tính là tên chủ đặt.
  function tenTK(a, k, b) {
    var id = a.external_id || "";
    if (id && k.tien_to_ten) return k.tien_to_ten + id;
    var nhan = a.label || "";
    var tuSinh = !nhan || nhan === id || nhan === k.nhan || (b && nhan === b.name);
    return (!tuSinh && nhan) || (a.meta || {}).bot_name || (nhan !== id && nhan) || id || k.nhan;
  }
  function chipTK(a, b) {
    var k = kenhCua(a.channel);
    var hien = tenTK(a, k, b);
    var ten = logoKenh(a.channel) + " " + esc(hien);
    // Id vẫn tra được: rê chuột vào chip là thấy, khi chip đang hiện tên.
    var phuId = a.external_id && hien.indexOf(a.external_id) < 0 ? " (ID " + a.external_id + ")" : "";
    // Kênh kiểu "bot" (Telegram, Zalo Bot) sửa được ngay tại đây: bấm chip mở bảng sửa kênh (nhãn, token, brain, xoá). Kênh kiểu
    // "account" (Zalo cá nhân) là một kết nối ở trang Ứng dụng nên chip chỉ để đọc. Từ 0.65.9 không còn tab riêng cho kênh.
    if (k.kind === "bot") {
      return '<button type="button" class="cb-kenh-chip cb-kenh-sua" data-tk="' + esc(a.id) + '" title="' +
             esc(window.t("cb.sua_kenh_title", { kenh: k.nhan }) + phuId) + '">' + ten + "</button>";
    }
    // 0.174.0: kênh nhập được tin cũ (Zalo cá nhân) thì chip là nút nhập tin cũ. Kênh đã có bot không hiện thẻ riêng ở mục
    // "Kênh chưa có bot", nên đây là chỗ duy nhất chủ bấm được.
    if ((k.nang_luc || {}).nhap_lich_su) {
      return '<button type="button" class="cb-kenh-chip cb-kenh-nhap-cu" data-tk="' + esc(a.id) + '" title="' +
             esc(window.t("cb.nhap_cu_title", { kenh: k.nhan })) + '">' + ten + ' ' + ic("history") + "</button>";
    }
    return '<span class="cb-kenh-chip" title="' + esc(k.nhan) + '">' + ten + "</span>";
  }
  // Bot có tài khoản nào đứng được trong nhóm không (quyết định khối cấu hình nhóm).
  function coNhom(b) {
    return (b.accounts || []).some(function (a) { return kenhCua(a.channel).co_nhom; });
  }

  // Trạng thái bot là thứ ĐỔI MÀ KHÔNG AI BẤM: bấm Bật xong server trả về "đang khởi động"
  // (poller mới tạo, chưa kịp hỏi Telegram), rồi vài giây sau nó thành "đang chạy" - nhưng
  // trang chỉ nạp lại khi người dùng bấm cái gì đó, nên thẻ đứng nguyên ở "Đang khởi động" cho
  // tới lúc rời trang rồi quay lại. Chủ repo dính đúng ca này: bot chạy thật, trả lời thật, mà
  // thẻ vẫn báo đang khởi động. Poller cũng là chỗ duy nhất thấy được bot vừa CHẾT.
  var NHIP = 5000;

  function mucCua(id) {
    for (var i = 0; i < _mucDS.length; i++) if (_mucDS[i].id === id) return _mucDS[i];
    return { id: id || "suggest", nhan: window.t("cb.muc_chi_doc"), canh_bao: [], can_xac_nhan: false };
  }

  // Nhịp tự làm mới. Dừng khi node của trang đã bị tháo khỏi DOM (console.js thay hẳn
  // #cviewBody mỗi lần đổi trang) và khi tab bị ẩn - không thì mỗi trang từng mở để lại một
  // vòng lặp gọi mạng mãi mãi.
  function nhipTuLamMoi() {
    if (_timer) { clearInterval(_timer); _timer = null; }
    _timer = setInterval(function () {
      if (!_host || !document.body.contains(_host)) { clearInterval(_timer); _timer = null; return; }
      if (document.hidden) return;
      if (document.querySelector(".cb-modal")) return;   // đang mở form: đừng vẽ lại dưới chân
      tai(true);
    }, NHIP);
  }

  function render(host) {
    _host = host;
    host.innerHTML =
      '<div class="cview-section cb-wrap">' +
        '<div class="cb-bar">' +
          '<input class="cb-search" placeholder="' + esc(window.t("cb.tim_ph")) + '">' +
          '<button class="s-btn cb-new" type="button">' + ic("plus") + ' ' +
            esc(window.t("cb.bot_moi")) + '</button>' +
        '</div>' +
        '<div class="cb-loc"></div>' +
        // One short line stays on the page; the rest of the intro folds behind (i) (0.214.0).
        '<div class="cb-intro">' + esc(window.t("cb.intro_1")) + ' <b>' + esc(brain()) + '</b>' + infoBtn() + '</div>' +
        infoBody(esc(window.t("cb.intro_2").replace(/^[.\s]+/, "")) + ' <b>Agent</b> ' +
          esc(window.t("cb.intro_3")) + esc(window.t("cb.intro_4")) +
          ' <b>' + esc(window.t("cb.intro_chi_doc")) + '</b>' + esc(window.t("cb.intro_5")) +
          ' <b>' + esc(window.t("cb.intro_lam_that")) + '</b> ' + esc(window.t("cb.intro_6")) + '<br>' +
          esc(window.t("cb.intro_7")) + '<br>' + esc(window.t("cb.intro_8"))) +
        '<div class="cb-grid"></div>' +
      '</div>';
    host.querySelector(".cb-new").onclick = function () { moForm(null); };
    var s = host.querySelector(".cb-search");
    s.oninput = function () { _q = s.value.trim().toLowerCase(); ve(); };
    tai();
    nhipTuLamMoi();
  }

  // `im` = lần nạp của nhịp tự động: KHÔNG được xoá lưới đang hiện để thay bằng "Đang tải…",
  // và mạng hỏng một nhịp thì giữ nguyên màn hình cũ chứ đừng thay bằng câu báo lỗi. Nhấp nháy
  // mỗi năm giây còn khó chịu hơn con số cũ vài giây.
  async function tai(im) {
    var box = _host && _host.querySelector(".cb-grid");
    if (!box) return;
    if (!im) box.innerHTML = '<div class="cb-empty pg-loading">' + esc(window.t("common.loading")) + '</div>';
    try {
      // Lọc theo brain đang mở: trang này thuộc về một brain, y như trang Agents và Skills.
      // console.js tự gọi lại renderPage khi đổi brain nên không cần lắng nghe gì thêm.
      var d = await api("/chatbots?brain=" + encodeURIComponent(brain()));
      _bots = d.bots || [];
      _mucDS = d.muc_quyen || [];
      _kenhDS = d.kenh || [];
      if (window.Icons && Icons.learnChannels) Icons.learnChannels(_kenhDS);
      _tkRanh = d.tai_khoan || [];
      _tkBan = d.tai_khoan_ban || [];
      _systemTz = d.system_tz || _systemTz;
      var vet = JSON.stringify(_bots);
      // Nhịp ngầm mà không có gì đổi thì ĐỪNG dựng lại DOM. Không phải để tiết kiệm: dựng lại
      // mỗi 5 giây nghĩa là cứ 5 giây một lần có một khoảnh khắc nút vừa bị thay khỏi cây, và
      // cú bấm rơi đúng lúc đó thì mất.
      if (im && vet === _dauVet) return;
      _dauVet = vet;
    } catch (e) {
      if (!im) box.innerHTML = '<div class="cb-empty">' + esc(window.t("cb.loi_tai_ds")) + ' ' +
                               esc(e.message) + '</div>';
      return;
    }
    ve();
  }

  // Bộ lọc kênh chỉ hiện khi thật sự có từ HAI kênh trở lên. Người mới chỉ có bot Telegram mà
  // đã phải nhìn một hàng nút lọc thì đó là câu trả lời cho một câu hỏi họ chưa từng hỏi.
  function veLoc() {
    var hop = _host && _host.querySelector(".cb-loc");
    if (!hop) return;
    var dem = {};
    _bots.forEach(function (b) {
      var k = b.channel || "telegram";
      dem[k] = (dem[k] || 0) + 1;
    });
    var ks = Object.keys(dem);
    if (ks.length < 2) { hop.innerHTML = ""; _kenhLoc = ""; return; }
    hop.innerHTML =
      '<button class="cb-loc-o' + (_kenhLoc ? "" : " on") + '" data-k="" type="button">' +
        esc(window.t("studio.all")) + ' <span class="cb-loc-n">' + _bots.length + '</span></button>' +
      ks.map(function (k) {
        return '<button class="cb-loc-o' + (_kenhLoc === k ? " on" : "") + '" data-k="' + esc(k) +
          '" type="button">' + logoKenh(k, "14px") + " " + esc(kenhCua(k).nhan) +
          ' <span class="cb-loc-n">' + dem[k] + '</span></button>';
      }).join("");
    hop.querySelectorAll(".cb-loc-o").forEach(function (n) {
      n.onclick = function () { _kenhLoc = n.dataset.k || ""; ve(); };
    });
  }

  function ve() {
    var box = _host && _host.querySelector(".cb-grid");
    if (!box) return;
    veLoc();
    var ds = _bots.filter(function (b) {
      if (_kenhLoc && (b.channel || "telegram") !== _kenhLoc) return false;
      return !_q || String(b.name || "").toLowerCase().indexOf(_q) !== -1;
    });
    if (!_bots.length) {
      box.innerHTML =
        '<div class="cb-empty"><div class="cb-empty-ico">' + ic("headset", { cls: "ic-xl" }) + '</div>' +
        '<b>' + esc(window.t("cb.rong_tieu_de")) + infoBtn() + '</b>' +
        infoBody(esc(window.t("cb.rong_1")) + ' <b>' + esc(window.t("cb.rong_tat")) + '</b>' + esc(window.t("cb.rong_2"))) + '</div>';
      return;
    }
    if (!ds.length) { box.innerHTML = '<div class="cb-empty">' + esc(window.t("cb.khong_khop")) + '</div>'; return; }
    box.innerHTML = "";
    ds.forEach(function (b) { box.appendChild(the(b)); });
  }

  // What an account that runs a brain made (server/made_by.py): who, and why it sleeps. "" for the owner's own.
  function makerLine(rec) {
    var m = rec && rec.maker;
    if (!m) return "";
    return '<div class="mk-line">' + ic("user-round") + '<span>' + esc(window.t("mk.by", { ten: m.name })) + '</span></div>' +
      (m.asleep ? '<div class="mk-line mk-asleep">' + ic("moon") + '<span>' +
        esc(window.t(m.asleep === "gone" ? "mk.gone" : "mk.left", { ten: m.name }) + " " + window.t("mk.take")) + '</span></div>' : "");
  }

  function the(b) {
    var st = b.status || {};
    var tt = TRANG_THAI[st.state] || TRANG_THAI.off;
    var loi = st.last_error ? '<div class="cb-err">' + esc(String(st.last_error).slice(0, 2000)) + '</div>' : "";
    // Agent bị xoá hay đổi slug: bot vẫn chạy nhưng trả lời bằng vai trò rỗng. Phải báo,
    // không được để im - đó đúng kiểu hỏng mà cả tính năng này đang cố tránh.
    var mat = b.agent_missing
      ? '<div class="cb-err">' + ic("triangle-alert") + ' ' +
        esc(window.t("cb.agent_mat", {
          // Bot thiếu hẳn object agent (hoặc agent không có slug) thì chỗ điền nhận undefined,
          // mà t() chỉ thay khi giá trị khác null - để nguyên là người dùng đọc thấy "{slug}".
          slug: (b.agent || {}).slug || window.t("cb.agent_khong_ro"),
        })) + '</div>' : "";
    // Poller sống KHÔNG có nghĩa là bot trả lời được: model gọi hỏng thì chấm vẫn xanh trong
    // khi người hỏi nhận toàn câu xin lỗi. Lỗi lượt gần nhất phải nằm ngay trên thẻ, không bắt chủ
    // mở Nhật ký mới thấy - vì chủ chỉ mở Nhật ký khi đã NGỜ là có chuyện.
    var lluot = b.loi_luot
      ? '<div class="cb-err">' + ic("triangle-alert") + ' ' + esc(window.t("cb.luot_loi")) + ' ' +
        esc(String(b.loi_luot).slice(0, 2000)) + '</div>' : "";
    // Lượt CHẠY ĐƯỢC nhưng không đúng mức đã đặt (engine không gọi nổi công cụ, hoặc chưa đấu
    // nguồn nào). Màu vàng chứ không đỏ: bot vẫn trả lời tử tế, chỉ là chạy thiếu quyền. Để im
    // thì chủ tưởng bot đang làm việc thật - đúng kiểu hỏng lặng lẽ mà cả trang này chống.
    var cbao = b.canh_bao_luot
      ? '<div class="cb-quyen ghi">' + ic("triangle-alert") + '<span class="cb-quyen-t">' +
        esc(String(b.canh_bao_luot).slice(0, 2000)) + '</span></div>' : "";
    // Mức quyền phải nhìn thấy TỪ NGOÀI THẺ, không phải mở form Sửa mới biết. Một con bot toàn
    // quyền lẫn giữa mấy con chỉ đọc mà nhìn giống hệt nhau là đúng kiểu hỏng im lặng: chủ nhớ
    // nhầm con nào là con nào rồi thả nhầm vào chỗ ai cũng nhắn được.
    //
    // Hiện CẢ mức chỉ đọc, dù nó là mặc định và không có rủi ro gì để cảnh báo. Bản trước bỏ
    // trống ô này cho mức đó, và "không có nhãn" đọc ra được hai nghĩa trái ngược nhau: bot
    // đang chỉ đọc, hay trang này không nói cho biết? Chủ repo hỏi đúng câu ấy. Một nhãn xám
    // rẻ hơn nhiều so với một lần đoán sai theo hướng ngược lại.
    var mq = b.muc_quyen || "suggest";
    var mqLoi = {
      suggest: " - " + window.t("cb.mq_suggest"),
      read_docs: " - " + window.t("cb.mq_read_docs"),
      auto: " - " + window.t("cb.mq_auto"),
      full: " - " + window.t("cb.mq_full"),
    };
    var quyen =
      '<span class="cb-quyen ' + (mq === "full" ? "full" : mq === "auto" ? "ghi" : "doc") +
      '" title="' + esc(String(mqLoi[mq] || "").replace(/^ - /, "")) + '">' +
        // "shield-alert" không có trong bộ icon đã vendor nên bản trước vẽ ra một ô trống ở
        // đúng chỗ đáng chú ý nhất. Test icon không bắt được vì nó chỉ dò tên viết thẳng trong
        // lời gọi, không dò lời gọi có biểu thức ở trong.
        ic(mq === "full" ? "shield" : mq === "auto" ? "pencil" : mq === "read_docs" ? "book-open" : "eye") +
        ' <b>' + esc(mucCua(mq).nhan) + '</b>' +
      '</span>';
    // Nhóm có người gọi bot mà chủ chưa cho phép. Đây là chỗ sửa cho lỗi "thả bot vào nhóm,
    // tag tên nó, không thấy gì": hành vi từ chối vẫn đúng, nhưng nay nó nổi lên đây, thay vì
    // bắt chủ đoán rằng mình phải đi khai id nhóm ở đáy form Sửa.
    var cho = pendingRows(b.nhom_cho || []);
    // getMe hỏng: bot vẫn trả lời tin nhắn riêng hoàn hảo nhưng ĐIẾC trong mọi nhóm, vì không
    // biết @username của chính mình thì không nhận ra ai đang gọi tên. Chấm vẫn xanh, lượt vẫn
    // chạy, không có gì đỏ - nên nếu không có dòng này thì không ai đoán ra được.
    var loiTen = st.loi_danh_tinh
      ? '<div class="cb-err">' + ic("triangle-alert") + ' ' + esc(st.loi_danh_tinh) + '</div>' : "";
    // Cùng loại hỏng-âm-thầm: menu lệnh "/" đặt hụt thì khách gõ "/" không thấy gì để bấm,
    // trong khi thẻ vẫn xanh và bot vẫn trả lời bình thường.
    if (st.loi_menu_lenh)
      loiTen += '<div class="cb-err">' + ic("triangle-alert") + ' ' + esc(st.loi_menu_lenh) + '</div>';
    // Chế độ riêng tư của Telegram chặn Ở PHÍA TELEGRAM, trước khi Javis nhìn thấy tin nào.
    // Hiện cho MỌI bot có dùng nhóm, không riêng bot đặt "trả lời mọi tin": nó là nguyên nhân
    // số một của "nhắn riêng thì được, trong nhóm tag tên thì im re", và người dùng không có
    // cách nào đoán ra vì mọi dấu hiệu trên trang này đều xanh.
    var kenh = b.channel || "";
    var duNhom = (b.groups || []).length || (b.nhom_cho || []).length;
    // Cảnh báo chế độ riêng tư là chuyện RIÊNG của Telegram. Hiện nó trên một thẻ Zalo là dạy
    // người dùng đi mở @BotFather tìm một cài đặt không tồn tại cho con bot đó.
    var coTelegram = (b.accounts || []).some(function (a) { return a.channel === "telegram"; });
    var riengTu = (coTelegram && duNhom && st.da_hoi_telegram && !st.doc_moi_tin_nhom)
      ? '<div class="cb-quyen ghi">' + ic("triangle-alert") + '<span class="cb-quyen-t">' + esc(window.t("cb.rt_1")) +
        ' <b>' + esc(window.t("cb.rt_che_do")) + '</b> ' + esc(window.t("cb.rt_2")) +
        ' <b>' + esc(window.t("cb.rt_lenh")) + '</b> ' + esc(window.t("cb.rt_va")) +
        ' <b>' + esc(window.t("cb.rt_tra_thang")) + '</b>' +
        esc(b.reply_when === "always" || b.reply_when === "auto" ? window.t("cb.rt_always") : window.t("cb.rt_mention")) + '.' +
        // The problem stays visible; how to fix it opens from (i) (0.214.0).
        infoBtn() + '</span>' + infoBody(esc(window.t("cb.rt_fix_1")) + ' <b>@BotFather</b> ' + esc(window.t("cb.rt_go")) +
        ' <b>/setprivacy</b>' + esc(window.t("cb.rt_fix_2")) + ' <b>Disable</b>' +
        esc(window.t("cb.rt_fix_3")) + ' <b>' + esc(window.t("cb.rt_quan_tri")) + '</b>. ' +
        esc(window.t("cb.rt_fix_4"))) + '</div>' : "";
    var c = el(
      '<div class="cb-card">' +
        '<div class="cb-head">' +
          '<span class="cb-ico">' + ic(b.icon || "headset") +
            ((b.accounts || []).length === 1
              ? '<span class="cb-ico-kenh" title="' + esc(kenhCua(kenh).nhan) + '">' + logoKenh(kenh, "14px") + '</span>'
              : "") + '</span>' +
          '<span class="cb-name">' + esc(b.name) + '</span>' +
          '<span class="cb-dot ' + tt.mau + '" title="' + esc(st.last_error || window.t(tt.nhan)) + '"></span>' +
          '<span class="cb-state">' + esc(window.t(tt.nhan)) + '</span>' +
        '</div>' +
        makerLine(b) +
        // Không hiện brain trên thẻ nữa: mọi bot ở đây đều thuộc brain đang mở, nên nhắc lại
        // trên từng thẻ chỉ là nhiễu. Brain nói một lần ở đầu trang là đủ.
        // Tài khoản kênh bot đang trực (0.61.0: một bot trực được nhiều tài khoản). Chưa có
        // tài khoản nào thì nói thẳng, vì đó là lý do bot không bật được.
        '<div class="cb-meta">' +
          ((b.accounts || []).length
            ? (b.accounts || []).map(function (a) { return chipTK(a, b); }).join("")
            : '<span class="cb-warn">' + ic("triangle-alert") + ' ' + esc(window.t("cb.chua_token")) + '</span>') +
          // Thêm kênh ngay trên thẻ: mở form Sửa ở bước chọn kênh (kênh rảnh, kênh mới, hoặc sang trang Ứng dụng cho Zalo cá nhân).
          '<button type="button" class="cb-kenh-chip cb-kenh-them">' + ic("plus") + ' ' + esc(window.t("ht.them_tk")) + '</button>' +
          '<span>' + ic("user-round") + ' ' + esc(b.agent_name || (b.agent || {}).slug || "?") + '</span>' +
          // Model bot chạy ra ngoài. Nó là model của trợ lý (0.62.3), nên phải hiện ở đây - nếu không
          // thì chọn model cho trợ lý xong vẫn không biết bot đã theo hay chưa.
          '<span title="' + esc(window.t("cb.model_title")) + '">' + ic("cpu") + ' ' +
            esc(b.agent_model || window.t("cb.model_chinh")) + '</span>' +
          quyen +
        '</div>' +
        // Một dòng "bot trả lời ai" thay cho ba dòng meta cũ: đọc là biết bot đang nói chuyện với ai.
        '<div class="cb-meta cb-tt">' +
          '<span class="cb-tt-t">' + ic("users") + ' <b>' + esc(window.t("cb2.tra_loi")) + '</b> ' +
            esc(tomTatDoiTuong(b)) +
            (window.JavisReplyPolicy && window.JavisReplyPolicy.summary(b) && !(b.audience === "all" && b.reply_when === "auto")
              ? ' · ' + esc(window.JavisReplyPolicy.summary(b)) : '') + '</span>' +
        '</div>' +
        '<div class="cb-meta">' +
          '<span>' + esc(b.nguon_tra_loi === "tai_lieu" ? window.t("cb.nguon_tl_ngan")
                                                        : window.t("cb.nguon_ag_ngan")) + '</span>' +
          '<span>' + esc(window.t("cb.n_luot_tra_loi", { count: st.answered || 0 })) + '</span>' +
        '</div>' +
        // Hộp thư hội thoại: số cuộc chat khách hôm nay và số chưa đọc, ngay trên thẻ. Bấm nút
        // Hội thoại ở dưới là sang trang Hội thoại đã lọc sẵn theo bot này.
        (b.hoi_thoai && (b.hoi_thoai.tong || 0) > 0
          ? '<div class="cb-meta"><span>' + ic("messages-square") + ' ' +
            esc(window.t("cb.hoi_thoai_tom", { hom_nay: b.hoi_thoai.hom_nay || 0,
                                               chua_doc: b.hoi_thoai.chua_doc || 0 })) + '</span></div>'
          : "") +
        statusRow({ err: [loiTen, mat, lluot, loi], warn: [riengTu, cbao], wait: [cho] }) +
        // Bật/tắt và Sửa nằm ngoài, ba việc phụ (nhật ký, hội thoại, xoá) vào menu "...": thẻ có
        // năm nút ngang hàng thì không nút nào nổi bật, và Xoá đứng cạnh Sửa là chỗ bấm nhầm.
        '<div class="cb-acts">' +
          '<button class="s-btn-ghost cb-toggle" type="button">' +
            (b.enabled ? ic("circle-stop") + " " + esc(window.t("cb.tat"))
                       : ic("play") + " " + esc(window.t("cb.bat"))) + '</button>' +
          '<button class="s-btn-ghost cb-edit" type="button">' + ic("pencil") + ' ' +
            esc(window.t("common.edit")) + '</button>' +
          '<button class="s-btn-ghost cb-try" type="button">' + ic("play") + ' ' +
            esc(window.t("try.btn")) + '</button>' +
          '<span class="cb-mn">' +
            '<button class="s-btn-ghost cb-mn-b" type="button" aria-label="' + esc(window.t("cb2.mn")) +
              '" title="' + esc(window.t("cb2.mn")) + '">&#8943;</button>' +
            '<div class="cb-mn-l" hidden>' +
              '<button class="cb-log" type="button">' + ic("history") + ' ' + esc(window.t("cb.nhat_ky")) + '</button>' +
              // 0.309.0 (owner, 25/10/2026: "không thấy nút nào để nhập"): the account chip doubles as the import button,
              // which nobody recognised; the menu now names the action. One item per account that can import.
              (b.accounts || []).filter(function (a) { return (kenhCua(a.channel).nang_luc || {}).nhap_lich_su; })
                .map(function (a, i, ds) {
                  return '<button class="cb-nhap-cu" type="button" data-tk="' + esc(a.id) + '">' + ic("download") + ' ' +
                    esc(window.t("ht.nhap_cu")) + (ds.length > 1 ? ' (' + esc(a.label || a.external_id || a.id) + ')' : '') +
                    '</button>';
                }).join("") +
              // Always listed (owner, 12/11/2026): it used to appear only in Auto-judge mode, so people kept asking where
              // it was. A bot in another mode opens the same panel with a line saying the judge is idle and how to turn it on.
              (window.JavisReplyPolicy
                ? '<button class="cb-rp" type="button">' + ic("brain") + ' ' + esc(window.t("rp.menu")) + '</button>' : '') +
              '<button class="cb-hoi-thoai" type="button">' + ic("messages-square") + ' ' +
                esc(window.t("cb.xem_hoi_thoai")) + '</button>' +
              '<button class="cb-del" type="button">' + ic("trash-2") + ' ' + esc(window.t("common.delete")) + '</button>' +
            '</div>' +
          '</span>' +
        '</div>' +
      '</div>');
    // Menu "...": mở/đóng bằng nút, tự đóng khi bấm ra ngoài hoặc chọn một việc.
    var mnB = c.querySelector(".cb-mn-b"), mnL = c.querySelector(".cb-mn-l");
    mnB.onclick = function (e) { e.stopPropagation(); mnL.hidden = !mnL.hidden; };
    mnL.onclick = function () { mnL.hidden = true; };
    document.addEventListener("click", function tat(e) {
      if (!document.body.contains(c)) { document.removeEventListener("click", tat); return; }
      if (!c.querySelector(".cb-mn").contains(e.target)) mnL.hidden = true;
    });
    c.querySelector(".cb-toggle").onclick = function () { bat(b, !b.enabled); };
    c.querySelector(".cb-log").onclick = function () { moNhatKy(b); };
    var nutRp = c.querySelector(".cb-rp");
    if (nutRp) nutRp.onclick = function () {
      window.JavisReplyPolicy.openPanel(b, { idle: b.reply_when !== "auto", onEdit: function () { moForm(b); } });
    };
    c.querySelector(".cb-hoi-thoai").onclick = function () {
      if (window.JavisConversations) window.JavisConversations.mo({ bot_id: b.id });
    };
    c.querySelector(".cb-edit").onclick = function () { moForm(b); };
    // Thử bot (0.78.0): chạy một tin giả, không gửi gì ra ngoài. Xem chatbots-try.js.
    c.querySelector(".cb-try").onclick = function () {
      // Bot chưa gắn kênh nào vẫn thử được "Trong nhóm": chỉnh bot cho ổn rồi mới gắn kênh.
      if (window.JavisTryBot) window.JavisTryBot.open(b, { groups: coNhom(b) || !(b.accounts || []).length });
    };
    c.querySelector(".cb-kenh-them").onclick = function () { moForm(b, { buoc: 1 }); };
    c.querySelectorAll(".cb-kenh-nhap-cu, .cb-nhap-cu").forEach(function (n) {
      n.onclick = function () {
        var fn = window.JavisConversations && window.JavisConversations.nhapTinCu;
        var a = (b.accounts || []).filter(function (x) { return x.id === n.dataset.tk; })[0];
        if (fn && a) fn(a, n);
      };
    });
    c.querySelectorAll(".cb-kenh-sua").forEach(function (n) {
      n.onclick = function () {
        var fn = window.JavisConversations && window.JavisConversations.suaKenh;
        if (fn) fn(n.dataset.tk);
      };
    });
    c.querySelector(".cb-del").onclick = function () { xoa(b); };
    var stBtn = c.querySelector(".cb-st");
    var stRest = loiTen + riengTu + mat + lluot + cbao + loi;
    if (stBtn) stBtn.onclick = function () { openStatus(b, cho, stRest); };
    return c;
  }

  // 0.309.0 (owner, 25/10/2026: long errors and the pending-group list overflowed the card): the card shows one
  // compact status row with counts and the most important line; the full text and the allow/ignore buttons open in
  // a popup.
  function statusRow(parts) {
    var n = function (list) { return list.filter(function (x) { return !!x; }).length; };
    var err = n(parts.err), warn = n(parts.warn);
    var wait = (parts.wait[0] || "").split('class="cb-nhomcho"').length - 1;
    if (!err && !warn && !wait) return "";
    var kind = err ? "err" : wait ? "wait" : "warn";
    var chips = (err ? '<span class="cb-st-chip err">' + ic("triangle-alert") + ' ' +
                   esc(window.t("cb.st_err", { count: err })) + '</span>' : "") +
                (wait ? '<span class="cb-st-chip wait">' + ic("users") + ' ' +
                   esc(window.t("cb.st_wait", { count: wait })) + '</span>' : "") +
                (warn ? '<span class="cb-st-chip warn">' + ic("triangle-alert") + ' ' +
                   esc(window.t("cb.st_warn", { count: warn })) + '</span>' : "");
    return '<button type="button" class="cb-st ' + kind + '" aria-haspopup="dialog">' +
      '<span class="cb-st-chips">' + chips + '</span>' +
      '<span class="cb-st-more">' + esc(window.t("cb.st_open")) + ' ' + ic("chevron-right") + '</span>' +
    '</button>';
  }

  // One row per chat waiting for the owner's decision (a group the bot sits in, or since 0.64.85 a person the bot was
  // not chosen for). Owner, 13/11/2026: a bot with nine waiting groups took nine rounds of "open the popup, press
  // Allow, the popup closes", so a row is now a tick box and the two buttons moved to ONE bar under the list
  // (`openStatus`). `class="cb-nhomcho"` stays spelled exactly like this: `statusRow` counts the rows by it.
  function pendingRows(list) {
    return list.map(function (g) {
      var person = g.loai === "private";
      var called = g.lan
        ? window.t(person ? "cb.pd_wrote" : "cb.pd_called", { count: g.lan })
        : (person ? window.t("cb.pd_new") : "");
      return '<label class="cb-nhomcho" data-cid="' + esc(g.chat_id) + '" data-loai="' + (person ? "private" : "group") + '">' +
        '<input type="checkbox" class="cb-pd-c">' +
        '<span class="cb-pd-m">' +
          '<span class="cb-nhomcho-t">' + ic(person ? "user" : "message-circle") + ' <b>' +
            esc(g.ten || ((person ? window.t("cb2.pk_nguoi") : window.t("cb.nhom")) + " " + g.chat_id)) + '</b></span>' +
          (called ? '<span class="cb-nhomcho-d">' + esc(called) + '</span>' : "") +
          '<span class="cb-nhomcho-id">' + esc(g.chat_id) + '</span>' +
        '</span></label>';
    }).join("");
  }

  // The status popup: the waiting list first (tick boxes, "select all", one Allow / Ignore bar that stays in view),
  // then the errors and warnings in full. Settling the ticked rows keeps the popup open with the rows that are left;
  // it closes by itself only when nothing at all is left to read.
  function openStatus(b, pending, rest) {
    var total = pending.split('class="cb-nhomcho"').length - 1;
    var box = el('<div class="cb-modal"><div class="cb-form cb-st-form" role="dialog" aria-modal="true">' +
      '<h3>' + esc(window.t("cb.st_title")) + ' - ' + esc(b.name) + '</h3>' +
      '<div class="cb-st-body">' +
        (total
          ? '<div class="cb-pd">' +
              '<div class="cb-pd-h"><b class="cb-pd-title"></b>' + infoBtn() + '</div>' +
              infoBody(esc(window.t("cb.pd_info"))) +
              '<div class="cb-pd-pick"><label class="cb-pd-all"><input type="checkbox"> ' +
                esc(window.t("cb.pd_all")) + '</label><span class="cb-pd-n"></span></div>' +
              '<div class="cb-pd-list">' + pending + '</div>' +
              '<div class="cb-pd-bar">' +
                '<button class="s-btn cb-pd-ok" type="button"></button>' +
                '<button class="s-btn-ghost cb-pd-skip" type="button"></button>' +
                '<span class="cb-pd-msg" role="status"></span>' +
              '</div>' +
            '</div>'
          : "") +
        rest +
      '</div>' +
      '<div class="cb-form-acts"><button class="s-btn-ghost" type="button" data-close>' +
        esc(window.t("common.close")) + '</button></div>' +
      '</div></div>');
    document.body.appendChild(box);
    var close = function () { if (box.parentNode) box.parentNode.removeChild(box); };
    box.onmousedown = function (e) { if (e.target === box) close(); };
    box.querySelector("[data-close]").onclick = close;
    var sec = box.querySelector(".cb-pd");
    if (!sec) return;

    var all = sec.querySelector(".cb-pd-all input"), ok = sec.querySelector(".cb-pd-ok"),
        skip = sec.querySelector(".cb-pd-skip"), msg = sec.querySelector(".cb-pd-msg"), busy = false;
    var rows = function () { return Array.prototype.slice.call(sec.querySelectorAll(".cb-nhomcho")); };
    var picked = function () { return rows().filter(function (r) { return r.querySelector(".cb-pd-c").checked; }); };
    function sync() {
      var rs = rows(), n = picked().length;
      rs.forEach(function (r) { r.classList.toggle("on", r.querySelector(".cb-pd-c").checked); });
      sec.querySelector(".cb-pd-title").textContent = window.t("cb.st_wait", { count: rs.length });
      // One row left: nothing to pick between, so no "select all" line.
      sec.querySelector(".cb-pd-pick").hidden = rs.length < 2;
      all.checked = n > 0 && n === rs.length;
      all.indeterminate = n > 0 && n < rs.length;
      sec.querySelector(".cb-pd-n").textContent = window.t("cb.pd_count", { n: n, total: rs.length });
      // The number on the button is the confirmation: it says how many chats one press opens the bot to.
      ok.innerHTML = ic("check") + " " + esc(window.t("cb.pd_allow")) + (n ? " (" + n + ")" : "");
      skip.textContent = window.t("cb.bo_qua") + (n ? " (" + n + ")" : "");
      ok.disabled = skip.disabled = busy || !n;
    }
    rows().forEach(function (r) { r.querySelector(".cb-pd-c").onchange = function () { msg.textContent = ""; sync(); }; });
    all.onchange = function () {
      rows().forEach(function (r) { r.querySelector(".cb-pd-c").checked = all.checked; });
      msg.textContent = "";
      sync();
    };
    // Nothing is ticked on opening: allowing lets the bot speak in that chat, on personal Zalo with a real person's
    // account, so it must be a choice. The one exception is a single waiting row, where the tick is the only choice.
    if (total === 1) rows()[0].querySelector(".cb-pd-c").checked = true;

    async function settle(on) {
      var chosen = picked();
      if (busy || !chosen.length) return;
      busy = true; msg.className = "cb-pd-msg"; msg.textContent = ""; sync();
      var done = 0, err = "";
      // Groups and people live on two lists, so at most two requests, one after the other.
      for (var kind of ["group", "private"]) {
        var part = chosen.filter(function (r) { return (r.dataset.loai === "private") === (kind === "private"); });
        if (!part.length) continue;
        try {
          await settlePending(b, kind, part.map(function (r) { return r.dataset.cid; }), on);
          part.forEach(function (r) { r.parentNode.removeChild(r); });
          done += part.length;
        } catch (e) { err = e.message; }
      }
      busy = false;
      tai(true);
      if (!rows().length) {
        sec.parentNode.removeChild(sec);
        if (!box.querySelector(".cb-st-body").children.length) { close(); return; }
      } else {
        sync();
      }
      if (!document.body.contains(msg)) return;
      msg.className = "cb-pd-msg" + (err ? " err" : "");
      msg.textContent = err ? window.t("cb.loi_cap_nhat_nhom") + " " + err
                            : window.t(on ? "cb.pd_done_allow" : "cb.pd_done_skip", { count: done });
    }
    ok.onclick = function () { settle(true); };
    skip.onclick = function () { settle(false); };
    sync();
  }

  // One request per kind for the whole batch, replacing: type /id in the group, copy the id, open Edit, scroll to the
  // bottom of the form, paste, Save. People (audience `chon`) go to /people, groups to /groups.
  function settlePending(b, kind, ids, on) {
    return api("/chatbots/" + encodeURIComponent(b.id) + (kind === "private" ? "/people" : "/groups"),
               { method: "POST", body: fd({ chat_ids: JSON.stringify(ids), on: on ? "1" : "0" }) });
  }

  // ---------------------------------------------------------------- nhật ký + lỗ hổng
  // Mở tab "Bot bí" TRƯỚC, không phải tab hội thoại. Hội thoại chỉ để soi lại khi nghi ngờ,
  // còn danh sách câu bot trả lời không nổi mới là thứ chủ cần LÀM GÌ ĐÓ với nó: mỗi dòng ở
  // đó là một chỗ tài liệu đang thiếu, viết bổ sung vào brain là lần sau bot trả lời được.
  async function moNhatKy(b) {
    var box = el('<div class="cb-modal"><div class="cb-form cb-log-form">' +
      '<h3>' + esc(window.t("cb.nhat_ky")) + ' - ' + esc(b.name) + '</h3>' +
      '<div class="cb-tabs">' +
        '<button class="cb-tab on" data-t="gaps" type="button">' + esc(window.t("cb.tab_bi")) + '</button>' +
        '<button class="cb-tab" data-t="turns" type="button">' + esc(window.t("cb.tab_hoi_thoai")) + '</button>' +
      '</div>' +
      '<div class="cb-log-body"><div class="pg-loading">' + esc(window.t("common.loading")) + '</div></div>' +
      '<div class="cb-form-acts"><button class="s-btn" id="cbLogClose" type="button">' +
        esc(window.t("common.close")) + '</button></div>' +
      '</div></div>');
    document.body.appendChild(box);
    var dong = function () { if (box.parentNode) box.parentNode.removeChild(box); };
    box.onmousedown = function (e) { if (e.target === box) dong(); };
    box.querySelector("#cbLogClose").onclick = dong;

    var than = box.querySelector(".cb-log-body"), d = null;
    try { d = await api("/chatbots/" + encodeURIComponent(b.id) + "/log?limit=60"); }
    catch (e) { than.textContent = window.t("cb.loi_tai_nhat_ky") + " " + e.message; return; }

    function ve(tab) {
      if (tab === "turns") { than.innerHTML = veLuot(d.turns || []); return; }
      than.innerHTML = veLoHong(d.gaps || [], d.tom_tat || {});
    }
    box.querySelectorAll(".cb-tab").forEach(function (t) {
      t.onclick = function () {
        box.querySelectorAll(".cb-tab").forEach(function (x) { x.classList.remove("on"); });
        t.classList.add("on");
        ve(t.dataset.t);
      };
    });
    ve("gaps");
  }

  function gio(ts) {
    if (!ts) return "";
    try { return new Date(ts * 1000).toLocaleString(LOC()); } catch (e) { return ""; }
  }

  function veLoHong(gaps, tt) {
    if (!gaps.length) {
      return '<div class="cb-empty">' + (tt.luot
        ? '<b>' + esc(window.t("cb.bi_rong")) + '</b><div>' +
          esc(window.t("cb.bi_rong_luot", { count: tt.luot })) + '</div>'
        : '<b>' + esc(window.t("cb.chua_luot")) + '</b><div>' +
          esc(window.t("cb.chua_luot_goi_y")) + '</div>') + '</div>';
    }
    return '<div class="cb-sum">' + esc(window.t("cb.tom_tat",
        { luot: tt.luot, bi: tt.bi, ty_le: tt.ty_le_bi })) + '</div>' +
      '<table class="cb-tbl"><thead><tr><th>' + esc(window.t("cb.th_hoi")) + '</th><th>' +
      esc(window.t("cb.th_so_lan")) + '</th><th>' + esc(window.t("cb.th_gan_nhat")) +
      '</th></tr></thead><tbody>' +
      gaps.map(function (g) {
        return '<tr><td>' + esc(g.hoi) + '</td><td class="cb-num">' + g.lan + '</td><td>' +
               esc(gio(g.lan_cuoi)) + '</td></tr>';
      }).join("") + '</tbody></table>';
  }

  function veLuot(turns) {
    if (!turns.length) return '<div class="cb-empty">' + esc(window.t("cb.chua_luot")) + '</div>';
    return turns.map(function (t) {
      // Nguồn hiện ra để chủ kiểm được bot lấy câu trả lời TỪ ĐÂU. Không có dòng này thì
      // "bot trả lời đúng chưa" là câu hỏi không kiểm chứng được, chỉ đoán.
      var ng = (t.nguon || []).length
        ? '<div class="cb-src">' + ic("file-text") + " " + esc(t.nguon.join(", ")) + '</div>'
        : '<div class="cb-src cb-warn">' + esc(window.t("cb.khong_tai_lieu")) + '</div>';
      // Lượt GÃY: người hỏi chỉ nhận một câu xin lỗi chung, nên đây là chỗ DUY NHẤT chủ đọc được
      // lý do thật. Thiếu nó thì "bot trả lời sai" và "bot đang hỏng" nhìn giống hệt nhau.
      if (t.loi) {
        return '<div class="cb-turn loi">' +
          '<div class="cb-turn-h">' + esc(t.user_name || t.chat_id) + ' · ' + esc(gio(t.ts)) + '</div>' +
          '<div class="cb-q">' + esc(t.hoi) + '</div>' +
          '<div class="cb-err">' + ic("triangle-alert") + ' ' + esc(window.t("cb.luot_nay_loi")) + ' ' +
          esc(t.loi) + '</div></div>';
      }
      return '<div class="cb-turn' + (t.bi ? " bi" : "") + '">' +
        '<div class="cb-turn-h">' + esc(t.user_name || t.chat_id) + ' · ' + esc(gio(t.ts)) +
        (t.chuyen_nguoi ? ' · <b>' + esc(window.t("cb.da_bao_nguoi_truc")) + '</b>' : "") + '</div>' +
        '<div class="cb-q">' + esc(t.hoi) + '</div>' +
        '<div class="cb-a">' + esc(t.dap) + '</div>' + ng + '</div>';
    }).join("");
  }

  async function bat(b, on) {
    // Bật là lúc bot bắt đầu nói chuyện với người thật. Với bot có quyền thao tác, nhắc lại
    // đúng ở đây - lúc tạo có thể là mấy hôm trước, và tay bấm Bật chưa chắc nhớ mình đã đặt
    // mức nào cho con này.
    var mq = b.muc_quyen || "suggest";
    if (on && mucCua(mq).can_xac_nhan &&
        !confirm(window.t("cb.xn_bat", { ten: b.name, muc: mucCua(mq).nhan }) + "\n\n" +
                 (mq === "full" ? window.t("cb.xn_bat_full") : window.t("cb.xn_bat_auto")))) return;
    try {
      await api("/chatbots/" + encodeURIComponent(b.id) + "/enable",
                { method: "POST", body: fd({ on: on ? "1" : "0" }) });
    } catch (e) {
      alert((on ? window.t("cb.loi_bat") : window.t("cb.loi_tat")) + " " + e.message);
    }
    tai();
  }

  async function xoa(b) {
    // Nói rõ cái gì MẤT và cái gì CÒN. Người dùng không đoán được hậu quả thì đừng bắt họ gánh.
    if (!confirm(window.t("cb.xn_xoa", { ten: b.name }) + "\n\n" +
                 window.t("cb.xn_xoa_giu"))) return;
    try { await api("/chatbots/" + encodeURIComponent(b.id) + "/delete", { method: "POST" }); }
    catch (e) { alert(window.t("cb.loi_xoa") + " " + e.message); }
    tai();
  }

  // ---------------------------------------------------------------- form tạo / sửa
  // Bot KHÔNG có brain riêng để chọn. Nó thuộc về brain đang mở, cùng chỗ với Agent nó dùng và
  // tài liệu nó đọc. Bản trước bắt chọn brain trong form, và chọn xong lại phải nhớ Agent nằm
  // ở brain nào - hai lớp phải khớp nhau mà không có gì bắt chúng khớp. Bỏ hẳn ô đó thì phạm
  // vi của trang chính là câu trả lời, và không còn gì để lệch.
  async function napAgent(br) {
    try {
      // Bản NHẸ: ô chọn chỉ hiện tên + vai trò, không đụng tới system prompt.
      var ad = await api("/agents?brain=" + encodeURIComponent(br || "brain") + "&prompt=0");
      return ad.agents || [];
    } catch (e) { return []; }
  }

  // ===== Thành phần dùng chung của form và thẻ (0.64.85) =====================================
  // Form đi theo bốn phần: Bot là ai, Bot trả lời ai, Bot dựa vào đâu để trả lời, Bot được làm gì.
  // Mỗi phần một tiêu đề có icon, mỗi lựa chọn ngắn là một nút bấm chọn một thay cho ô xổ xuống kèm
  // đoạn giải thích: chủ thấy mọi phương án cùng lúc thì so sánh được, và đoạn chữ dài thành một dòng.
  function secH(bieuTuong, key) {
    return '<div class="cb-sec-h">' + ic(bieuTuong) + ' <span>' + esc(window.t(key)) + '</span></div>';
  }
  // Adds HTML (the (i) button of the section's folded explanation) at the end of a secH() title row.
  // Options for the active-hours timezone: first "Follow the system (<zone>)" with value "" (the default), then every zone.
  function weekHtml(hours) {
    var labels = new Intl.DateTimeFormat(LOC(), { weekday: "short" });
    return Array.from({ length: 7 }, function (_, i) {
      var day = (hours.week || [])[i] || hours;
      return '<div class="cb-gio-truc cb-day"><b>' + esc(labels.format(new Date(2026, 0, 5 + i))) + '</b>' +
        '<label>' + esc(window.t("cb.gio_tu")) + ' <input type="time" value="' + esc(day.tu || "") + '"></label>' +
        '<label>' + esc(window.t("cb.gio_den")) + ' <input type="time" value="' + esc(day.den || "") + '"></label></div>';
    }).join("");
  }

  function dutyTzOptions(saved) {
    // Only the city, so the closed picker fits a phone: "Follow the system (Ho Chi Minh)". The full list shows the offsets.
    var sys = _systemTz ? " (" + _systemTz.split("/").pop().replace(/_/g, " ") + ")" : "";
    var first = '<option value=""' + (saved ? "" : " selected") + ">" + esc(window.t("cb.duty_tz_system") + sys) + "</option>";
    var rest = window.JavisTz ? JavisTz.options(saved) : (saved ? '<option value="' + esc(saved) + '" selected>' + esc(saved) + "</option>" : "");
    return first + rest;
  }
  function voiInfo(tieuDe, them) { return tieuDe.replace(/<\/div>$/, (them || infoBtn()) + "</div>"); }

  // Thẻ chọn (radio card) cho "bot trả lời ai": tiêu đề + một dòng mô tả. Ba phương án đứng cạnh
  // nhau vì quyết định này là thứ chủ cần NHÌN THẤY cùng lúc để so sánh.
  function htmlThe(val, cur, tKey, dKey) {
    return '<label class="cb-rc' + (val === cur ? " on" : "") + '" data-v="' + val + '">' +
      '<input type="radio" name="cbAud" value="' + val + '"' + (val === cur ? " checked" : "") + '>' +
      '<span class="cb-rc-dot"></span>' +
      '<span class="cb-rc-t"><b>' + esc(window.t(tKey)) + '</b><small>' + esc(window.t(dKey)) +
      '</small></span></label>';
  }

  // Nút bấm chọn một (segmented) cho 2-3 lựa chọn ngắn. `ds` = [{ v, t }].
  function htmlSeg(id, name, ds, cur) {
    return '<div class="cb-seg" id="' + id + '" role="radiogroup">' + ds.map(function (d) {
      return '<label class="cb-sg' + (d.v === cur ? " on" : "") + '"><input type="radio" name="' + name +
        '" value="' + esc(d.v) + '"' + (d.v === cur ? " checked" : "") + '><span>' + esc(d.t) +
        '</span></label>';
    }).join("") + '</div>';
  }

  // Các mức quyền dựng từ danh sách SERVER cấp (nhãn Chỉ đọc / Được ghi / Toàn quyền), không chép
  // cứng ở đây. Ba nút bấm thay cho ô xổ xuống: mức quyền là quyết định nặng nhất của form nên cả ba
  // phải nằm phơi ra, không giấu sau một cú bấm.
  function htmlMuc(dangChon) {
    var ds = _mucDS.length ? _mucDS : [{ id: "suggest", nhan: window.t("cb.muc_chi_doc") }];
    return htmlSeg("cbMuc", "cbMuc", ds.map(function (m) { return { v: m.id, t: m.nhan }; }), dangChon);
  }

  // Khối cảnh báo dựng từ danh sách câu SERVER trả về. Mức chỉ đọc không có câu nào, và đúng như vậy:
  // nó không lấy đi thứ gì để mà cảnh báo. Nới quyền thì hiện HAI câu đầu (mất gì, ai điều khiển) và
  // gấp phần còn lại sau "Xem đủ rủi ro": cảnh báo phải chặn mắt lại nhưng không được chiếm cả màn
  // hình, và ô đồng ý nằm ngay trong khối để tick không tách rời khỏi thứ được đồng ý.
  function veCanhBao(id) {
    var m = mucCua(id);
    if (!(m.canh_bao || []).length) {
      // What this level allows: the level name stays, the description opens from (i) (0.214.0).
      return '<div class="cb-hint">' + esc(m.nhan) + infoBtn() + '</div>' +
        infoBody(esc(window.t(id === "read_docs" ? "cb2.mq_read_docs" : "cb2.mq_doc")));
    }
    var HIEN = 2;
    return '<div class="cb-canhbao ' + (id === "full" ? "full" : "ghi") + '">' +
      '<div class="cb-canhbao-h">' + ic("triangle-alert") + ' ' + esc(window.t("cb.canhbao_h1")) +
      ' <b>' + esc(m.nhan) + '</b> ' + esc(window.t("cb.canhbao_h2")) + '</div><ul>' +
      m.canh_bao.map(function (s, i) {
        return '<li' + (i >= HIEN ? ' class="cb-more" hidden' : "") + '>' + esc(s) + '</li>';
      }).join("") + '</ul>' +
      (m.canh_bao.length > HIEN
        ? '<button type="button" class="cb-xem-du">' + esc(window.t("cb2.xem_du")) + '</button>' : "") +
      '<label class="cb-ack"><input type="checkbox" id="cbAck"> ' + esc(window.t("cb.ack")) + '</label></div>';
  }

  // Một dòng "bot trả lời ai" cho thẻ: đọc là biết ngay bot đang nói chuyện với ai, không phải mở form.
  function tomTatDoiTuong(b) {
    var s = tomTatAi(b), g = b.gio_truc || {}, nl = (b.ngoai_le || []).length;
    if (g.week) s += " · " + window.t("cb.by_day");
    if (g.tu && g.den) s += " · " + window.t("cb.tt_gio_truc", { tu: g.tu, den: g.den }) + (g.tz ? " (" + g.tz.replace(/_/g, " ") + ")" : "");
    // Per-chat exceptions (0.172.0) on the card: a chat running at another level must never be invisible.
    return nl ? s + " · " + window.t("cb.tt_ngoai_le", { n: nl }) : s;
  }

  function tomTatAi(b) {
    var aud = b.audience || "nhom";
    var nhom = (b.groups || []).length, nguoi = (b.people || []).length;
    var cn = coNhom(b);
    var s;
    if (aud === "all" && cn && b.reply_when === "auto") return window.t("cb2.tt_auto");
    if (aud === "all") s = window.t("cb2.tt_all");
    else if (aud === "chon") {
      s = cn ? window.t("cb2.tt_chon", { nguoi: nguoi, nhom: nhom })
             : window.t("cb2.tt_chon_ko_nhom", { nguoi: nguoi });
    } else {
      s = !cn ? window.t("cb2.tt_moi_nguoi")
              : (nhom ? window.t("cb2.tt_nhom", { nhom: nhom }) : window.t("cb2.tt_rieng"));
    }
    // Chế độ lên tiếng chỉ có nghĩa khi bot thật sự có nhóm để lên tiếng.
    if (cn && (aud === "all" || nhom)) {
      s += " · " + (b.reply_when === "always" ? window.t("cb.tl_moi_tin")
                    : b.reply_when === "auto" ? window.t("cb.tl_tu_danh_gia") : window.t("cb.tl_goi_ten"));
    }
    return s;
  }

  // "ID 5550001112223334441" as escaped HTML, with a no-break space so the label never sits alone on a line above
  // its number (2026-12-09).
  function idText(id) {
    return esc(window.t("cb.nl_id", { id: id })).replace(/ /g, "&nbsp;");
  }

  function gioNgan(ts) {
    if (!ts) return "";
    try {
      var d = new Date(ts * 1000), n = new Date();
      return d.toDateString() === n.toDateString()
        ? d.toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" })
        : d.toLocaleDateString(LOC(), { day: "2-digit", month: "2-digit" });
    } catch (e) { return ""; }
  }

  // Danh sách tài khoản kênh để TÍCH CHỌN: tài khoản bot này đang trực (khi sửa) + tài khoản
  // chưa bot nào trực. Tài khoản đang do bot khác trực không hiện: mỗi token một poller.
  // `chinhXac`: khi vẽ LẠI giữa chừng (vừa nối thêm một kênh), `chonSan` là toàn bộ sự thật về
  // những gì đang được tích. Không có cờ này thì `b.accounts` luôn được tích lại, nên một tài
  // khoản vừa bị bỏ tích sẽ lặng lẽ quay về.
  function veChonTK(b, chonSan, chinhXac) {
    var ds = [];
    var da = {};
    ((b && b.accounts) || []).forEach(function (a) { ds.push(a); da[a.id] = true; });
    _tkRanh.forEach(function (a) { if (!da[a.id]) ds.push(a); });
    // Kênh đang do bot KHÁC trực: hiện mờ, không tick được, ghi rõ bot nào (và brain nào nếu khác brain đang mở).
    var khoa = _tkBan.filter(function (a) { return !da[a.id]; }).map(function (a) {
      var k = kenhCua(a.channel);
      var tb = window.JavisConversations && window.JavisConversations.tenBrain;
      var khac = a.bot_brain && a.bot_brain !== brain();
      return '<div class="cb-tk cb-tk-khoa" aria-disabled="true">' +
        '<span class="cb-tk-logo">' + logoKenh(a.channel, "18px") + '</span>' +
        '<span class="cb-tk-text"><b>' + esc(a.label || k.nhan) + '</b><small>' + esc(k.nhan) +
        (a.external_id ? ' · ' + esc((k.tien_to_ten || "") + a.external_id) : "") + '</small>' +
        '<small class="cb-tk-luu-y">' + ic("lock") + ' ' + esc(window.t("cb.tk_khoa", { bot: a.bot_name || "?" })) +
        (khac ? ' ' + esc(window.t("cb.tk_khoa_brain", { brain: tb ? tb(a.bot_brain) : a.bot_brain })) : "") + '</small>' +
        '</span></div>';
    }).join("");
    var khoaBox = khoa ? '<div class="cb-tk-list cb-tk-list-khoa">' + khoa + '</div>' : "";
    if (!ds.length) return '<div class="cb-trong-tk">' + esc(window.t("cb.tk_chua_co")) + '</div>' + khoaBox;
    var chon = {};
    if (!chinhXac) ((b && b.accounts) || []).forEach(function (a) { chon[a.id] = true; });
    (chonSan || []).forEach(function (id) { chon[id] = true; });
    return '<div class="cb-tk-list">' + ds.map(function (a) {
      var k = kenhCua(a.channel);
      var ten = a.label || k.nhan;
      return '<label class="cb-tk"><input type="checkbox" class="cb-tk-o" value="' + esc(a.id) + '"' +
        (chon[a.id] ? " checked" : "") + ' data-k="' + esc(a.channel) + '" data-ten="' + esc(ten) + '">' +
        '<span class="cb-tk-logo">' + logoKenh(a.channel, "18px") + '</span>' +
        '<span class="cb-tk-text"><b>' + esc(ten) + '</b><small>' + esc(k.nhan) +
        (a.external_id ? ' · ' + esc((k.tien_to_ten || "") + a.external_id) : "") + '</small>' +
        // Kênh kiểu "account" (Zalo cá nhân) là nick của CHÍNH chủ: bot trả lời dưới tên chủ nên
        // nói thẳng ngay lúc chọn. Đọc theo `kind` do server khai, không đoán theo id kênh.
        (k.kind === "account" ? '<small class="cb-tk-luu-y">' + esc(window.t("cb.tk_ca_nhan_luu_y")) + '</small>' : "") +
        '</span></label>';
    }).join("") + '</div>' + khoaBox;
  }

  // Mở modal "Thêm tài khoản" của tab Tài khoản bot (chatbots.js KHÔNG tự dựng lại form dán token: xem
  // chú thích ở `moThemTK` trong conversations.js). Xong thì nạp lại danh sách tài khoản rảnh
  // và tích sẵn con vừa nối - đường đi tự nhiên là nối kênh xong dùng luôn, không phải tự tìm
  // lại nó trong danh sách.
  function noiKenhMoi(xong) {
    var fn = window.JavisConversations && window.JavisConversations.themTaiKhoan;
    if (!fn) return alert(window.t("cb.chua_mo_duoc_kenh"));
    fn({ onXong: async function (tk) {
      try {
        var d = await api("/chatbots?brain=" + encodeURIComponent(brain()));
        _kenhDS = d.kenh || _kenhDS;
        if (window.Icons && Icons.learnChannels) Icons.learnChannels(_kenhDS);
        _tkRanh = d.tai_khoan || [];
        _tkBan = d.tai_khoan_ban || _tkBan;
      } catch (e) {}
      // Ghép tay tài khoản vừa nối vào danh sách nếu lần nạp lại chưa thấy nó (mạng hỏng, hoặc
      // server trả về trước khi kho kịp thấy bản ghi mới). Không có bước này thì id vừa tích
      // rơi lặng lẽ: người dùng nối xong một kênh mà nó không hiện ra ở đâu cả.
      if (tk && tk.id && !_tkRanh.some(function (a) { return a.id === tk.id; })) _tkRanh.push(tk);
      xong(tk && tk.id ? tk.id : "");
    } });
  }

  // `truoc` (tuỳ chọn): { account_id } - tài khoản tích sẵn khi mở từ mục "Kênh chưa có bot" ("Tạo bot cho kênh này");
  // { buoc: 1 } - mở thẳng ở bước chọn kênh (chip "Thêm kênh" trên thẻ bot).
  //
  // Form tạo bot đi theo HAI BƯỚC, và đó là cả điểm của nó. Bước 1 hỏi đúng một câu - bot trả lời ở
  // đâu - bước 2 mới là cài đặt. Sửa bot thì vào thẳng bước 2: tài khoản đã chọn rồi.
  //
  // Bước 2 (0.64.85) là MỘT cuộn với bốn phần, mỗi phần một quyết định:
  //   1. Bot là ai            - tên và Agent.
  //   2. Bot trả lời ai       - phần quan trọng nhất: mọi cuộc chat / nhắn riêng thoải mái, nhóm thì
  //                             chọn / chỉ người và nhóm đã chọn, kèm ô chọn lấy từ Hộp thư.
  //   3. Bot dựa vào đâu      - Agent và tài liệu / chỉ tài liệu.
  //   4. Bot được làm gì      - ba mức quyền, cảnh báo chỉ hiện khi nâng.
  // Ngôn ngữ trả lời (hiếm khi đổi) gấp vào "Nâng cao". Trước đây nhóm nằm trong khối gấp dưới dạng ô
  // dán id, và không có cách chọn người: xem docs/superpowers/specs/2026-09-30-form-bot-va-doi-tuong-tra-loi-design.md.
  async function moForm(b, truoc) {
    var sua = !!b;
    var br = brain();                 // brain đang mở = brain của bot, không hỏi lại
    var agents = await napAgent(br);
    var chonSan = (truoc && truoc.account_id) ? [truoc.account_id] : [];
    var buoc = (truoc && truoc.buoc) || (sua ? 2 : 1);
    var aud0 = (b && b.audience) || "nhom";
    var muc0 = (b && b.muc_quyen) || "suggest";
    var rw0 = (b && (b.reply_when === "auto" || b.reply_when === "always")) ? b.reply_when : "mention";
    // "Tự động hóa tất cả" không phải một giá trị lưu riêng: nó là "mọi cuộc chat" cộng "tự đánh giá" gộp làm MỘT cú chọn
    // (lưu xuống vẫn là audience=all, reply_when=auto), nên bot đã cài như vậy từ trước tự hiện đúng thẻ này.
    var card0 = (aud0 === "all" && rw0 === "auto") ? "auto" : aud0;
    // "Hard question in a private chat: stay quiet and tell me" (issue #1864), a tick of its own on every bot. A bot never
    // saved with it shows what it does today: on in "Tự đánh giá", off otherwise.
    var esc0 = b ? (b.escalate_private != null ? !!b.escalate_private : b.reply_when === "auto") : false;
    var escTouched = false;
    var hours = (b && b.gio_truc) || {};
    var RP = window.JavisReplyPolicy;      // bộ phán xử hội thoại nhóm (0.65.0), file chatbots-reply-policy.js
    // Người/nhóm ĐANG được chọn (sự thật của form). Danh sách cuộc chat từ server chỉ là nguồn để
    // chọn; tick hay bỏ tick sửa ở đây, và lúc Lưu mới đổ ra hai danh sách groups/people.
    var chon = { group: {}, private: {} };
    ((b && b.groups) || []).forEach(function (x) { chon.group[x] = true; });
    ((b && b.people) || []).forEach(function (x) { chon.private[x] = true; });
    var pkTab = null, chats = [], pkQ = "", pkSeq = 0, pkHen = null;
    // Tên của mọi cuộc chat từng thấy trong lần mở form này (server trả `ten` cho các dòng đang tick). Dòng đang tick mà
    // danh sách hiện tại không có (ô tìm lọc mất, hoặc cũ hơn trang đầu) lấy tên ở đây, không hiện id trần (chủ, 18/11/2026).
    var tenBiet = {};

    var box = el(
      '<div class="cb-modal"><div class="cb-form cb-wizard">' +
        '<div class="cb-form-h">' +
          '<h3>' + esc(sua ? window.t("cb.sua_bot") : window.t("cb.bot_moi")) + '</h3>' +
          (sua ? "" : '<span class="cb-buoc" id="cbBuoc"></span>') +
        '</div>' +

        // ---------------------------------------------------------------- BƯỚC 1: trả lời ở đâu
        '<div class="cb-b" id="cbB1">' +
          // for= points at the account list (not a form control), so the (i) inside never becomes the label's control.
          '<label for="cbTkBox">' + esc(window.t("cb.lb_tai_khoan")) + infoBtn() + '</label>' +
          '<div id="cbTkBox">' + veChonTK(b, chonSan) + '</div>' +
          infoBody(esc(window.t("cb.hint_tai_khoan"))) +
          '<button class="s-btn-ghost cb-noi-kenh" type="button">' + ic("plus") + ' ' +
            esc(window.t("cb.noi_kenh_moi")) + '</button>' +
        '</div>' +

        // ---------------------------------------------------------------- BƯỚC 2: cài đặt bot
        '<div class="cb-b" id="cbB2">' +
          // Where the bot answers (step 1), with the way back to change it (`veTom`). Re-laid out 2026-12-04: a section
          // header with Change on the right and one tidy chip per account, instead of a grey line that wrapped anywhere.
          '<div class="cb-sec cb-sec0 cb-tom" id="cbTom"></div>' +

          // 1. Partner (2026-12-04, was "Bot là ai"): the partner IS the bot's identity, so there is no name to type any
          // more: the bot takes the partner's name. Nothing is picked in advance on a new bot (the 28/11 rule), and a bot
          // cannot be created until one is: "+ Choose a partner" opens a search over the brain's partners (`drawAgPick`).
          '<div class="cb-sec" id="cbAgSec">' + voiInfo(secH("user-round", "cb2.s_ai")) +
            infoBody(esc(window.t("cb2.s_ai_hint", { brain: br }))) +
            '<input type="hidden" id="cbAgent" value="' + esc((b && (b.agent || {}).slug) || "") + '">' +
            '<div id="cbAgPick"></div>' +
            '<div class="cb-ag-need" id="cbAgNeed" hidden>' + esc(window.t("cb2.ag_need")) + '</div>' +
          '</div>' +

          // 2. Bot trả lời ai
          '<div class="cb-sec">' + secH("users", "cb2.s_doituong") +
            // Why there are no group options (filled by apDoiTuong). Stays open: owners took a missing option for a bug (0.102.1).
            '<div class="cb-hint" id="cbKoNhom" hidden></div>' +
            '<div class="cb-rcs" id="cbRcs">' +
              htmlThe("auto", card0, "cb2.aud_auto_t", "cb2.aud_auto_d") +
              htmlThe("all", card0, "cb2.aud_all_t", "cb2.aud_all_d") +
              htmlThe("nhom", card0, "cb2.aud_nhom_t", "cb2.aud_nhom_d") +
              htmlThe("chon", card0, "cb2.aud_chon_t", "cb2.aud_chon_d") +
            '</div>' +
            '<label class="cb-ack cb-ack-aud" id="cbAckAudBox" style="display:none"><input type="checkbox" id="cbAckAud"> ' +
              '<span id="cbAckAudT">' + esc(window.t("cb2.aud_all_ack")) + '</span></label>' +
            '<div class="cb-pk" id="cbPk" style="display:none">' +
              '<div class="cb-pk-h">' +
                '<div class="cb-pk-tabs">' +
                  '<button type="button" class="cb-pk-tab" data-t="private"></button>' +
                  '<button type="button" class="cb-pk-tab" data-t="group"></button>' +
                '</div>' +
                '<input id="cbPkQ" class="cb-pk-q" placeholder="' + esc(window.t("cb2.pk_tim")) + '">' +
              '</div>' +
              '<div class="cb-pk-body" id="cbPkBody"></div>' +
              '<div class="cb-pk-add">' +
                '<input id="cbPkId" placeholder="' + esc(window.t("cb2.pk_them_id")) + '">' +
                '<button type="button" class="s-btn-ghost" id="cbPkAdd">' + esc(window.t("cb2.pk_them")) + '</button>' +
              '</div>' +
              '<div class="cb-hint cb-pk-hint" id="cbPkHint"></div>' +
            '</div>' +
            '<div id="cbRwBox" style="display:none">' +
              '<div id="cbRwSeg">' +
                '<div class="cb-sub">' + esc(window.t("cb2.rw_lb")) + infoBtn() + '</div>' +
                htmlSeg("cbRw", "cbRw", [
                  { v: "mention", t: window.t("cb2.rw_mention") },
                  { v: "auto", t: window.t("cb2.rw_auto") },
                  { v: "always", t: window.t("cb2.rw_always") }], rw0) +
                // What the picked mode does (filled by veRw), behind the (i) of the label above.
                '<div class="info-body" id="cbRwH" hidden></div>' +
              '</div>' +
              // A required fix (privacy off in BotFather), shown only when it applies: stays open (review 0.214.0).
              '<div class="cb-hint cb-chi-tg" id="cbRwTg">' + ic("triangle-alert") + ' <b>Telegram</b>: ' +
                esc(window.t("cb2.rw_tg")) + '</div>' +
              // Chỉ hiện khi chọn "Tự đánh giá": một dòng giải thích, không ô cài đặt nào (bộ phán xử tự vận hành).
              (RP ? RP.formHtml() : '') +
              // "Đang soạn tin..." in groups (personal Zalo, 09/11/2026): shown only once the bot decided to answer.
              // Unset = on, so only an explicit false leaves the box unticked.
              '<div id="cbGtBox" style="display:none">' +
                '<label class="cb-gio-truc" for="cbGroupTyping"><input type="checkbox" id="cbGroupTyping"' +
                  (!b || b.group_typing !== false ? " checked" : "") + '> ' + esc(window.t("cb.group_typing")) + infoBtn() + '</label>' +
                infoBody(esc(window.t("cb.hint_group_typing"))) +
              '</div>' +
            '</div>' +
          '</div>' +

          // 0.352.0 (owner): no "what does the bot answer from" choice any more. Every bot answers from its Agent
          // and the brain's documents; the old "documents only" mode is no longer offered.

          // 4. Bot được làm gì. Mức quyền KHÔNG bao giờ nằm trong khối gấp: đây là quyết định nặng
          // nhất trong cả form, phải đọc trước khi bấm tạo chứ không phải một ô phải bấm mới thấy.
          '<div class="cb-sec">' + secH("shield", "cb2.s_quyen") +
            htmlMuc(muc0) +
            '<div class="cb-muc-note">' + veCanhBao(muc0) + '</div>' +
          '</div>' +

          // 5. Active hours (0.130.0). Both empty = all day. Outside them the bot stays silent and the message
          // still lands in the inbox; an end earlier than the start runs past midnight (08:00 to 02:00).
          '<div class="cb-sec">' + voiInfo(secH("alarm-clock", "cb.s_gio_truc")) +
            '<div class="cb-gio-truc" id="cbDaily">' +
              '<label>' + esc(window.t("cb.gio_tu")) +
                ' <input type="time" id="cbGioTu" value="' + esc(((b && b.gio_truc) || {}).tu || "") + '"></label>' +
              '<label>' + esc(window.t("cb.gio_den")) +
                ' <input type="time" id="cbGioDen" value="' + esc(((b && b.gio_truc) || {}).den || "") + '"></label>' +
            '</div>' +
            // Timezone the hours are read in (owner, 2026-12-14). Empty = the system timezone in Settings, so a bot left on
            // the default follows the owner when they change it there; pick one only for customers who live elsewhere.
            '<div class="cb-gio-truc">' +
              '<label>' + esc(window.t("cb.duty_tz")) +
                ' <select id="cbGioTz">' + dutyTzOptions(((b && b.gio_truc) || {}).tz || "") + '</select></label>' +
            '</div>' +
            infoBody(esc(window.t("cb.hint_gio_truc"))) +
            '<details' + (hours.week || hours.wait_minutes ? " open" : "") + '><summary>' +
              esc(window.t("cb.hours_advanced")) + '</summary>' +
              '<label><input type="checkbox" id="cbByDay"' + (hours.week ? " checked" : "") + '> ' +
                esc(window.t("cb.by_day")) + infoBtn() + '</label>' +
              infoBody(esc(window.t("cb.week_hint"))) +
              '<div id="cbWeek">' +
                weekHtml(hours) + '</div>' +
              '<div class="cb-gio-truc"><label>' + esc(window.t("cb.wait_minutes")) + infoBtn() +
                ' <input type="number" id="cbWaitMinutes" min="0" max="1440" step="1" placeholder="0" value="' +
                esc(hours.wait_minutes || "") + '"></label></div>' +
              infoBody(esc(window.t("cb.wait_hint"))) + '</details>' +
            // Owner yield (0.172.0 personal Zalo; Zalo OA and Messenger since issue #1693): minutes the bot stays out of a
            // chat after the owner, or a staff member in the channel's own app, types into it by hand; 0 = never. Left blank = not set: the channel default (10 minutes, groups silent as before), shown
            // as a placeholder so saving the form does not turn an unset bot into an explicit 10.
            '<div class="cb-gio-truc">' +
              '<label for="cbNhuongTay">' + esc(window.t("cb.nhuong_tay")) + infoBtn() +
                ' <input type="number" id="cbNhuongTay" min="0" max="240" step="1" style="width:8em" placeholder="' + esc(window.t("cb.ph_nhuong_tay")) + '" value="' +
                esc(b && b.nhuong_tay_phut != null ? String(b.nhuong_tay_phut) : "") + '"></label>' +
            '</div>' +
            infoBody(esc(window.t("cb.hint_nhuong_tay"))) +
            // Issue #1873: seconds a customer must be quiet in a private chat before the bot answers, on every channel, so
            // three quick messages get one reply. Blank = not set (5 seconds), 0 = answer each message at once.
            '<div class="cb-gio-truc">' +
              '<label for="cbQuietWait">' + esc(window.t("cb.quiet_wait")) + infoBtn() +
                ' <input type="number" id="cbQuietWait" min="0" max="60" step="1" style="width:8em" placeholder="' + esc(window.t("cb.ph_quiet_wait")) + '" value="' +
                esc(b && b.quiet_wait_s != null ? String(b.quiet_wait_s) : "") + '"></label>' +
            '</div>' +
            infoBody(esc(window.t("cb.hint_quiet_wait"))) +
            // Random reply time (2026-12-04): the bot waits a random number of seconds in this range before it sends, so
            // replies read like a person and the platform sees no machine rhythm. Blank = 3 to 10, 0 and 0 = at once.
            '<div class="cb-gio-truc cb-delay-row">' +
              '<label for="cbDelayMin">' + esc(window.t("cb.reply_delay")) + infoBtn() + '</label>' +
              '<div class="cb-delay">' +
                '<input type="number" id="cbDelayMin" min="0" max="60" step="1" inputmode="numeric" placeholder="3" ' +
                  'aria-label="' + esc(window.t("cb.reply_delay_min")) + '" value="' +
                  esc(b && b.reply_delay_s ? String(b.reply_delay_s[0]) : "") + '">' +
                '<span>' + esc(window.t("cb.reply_delay_to")) + '</span>' +
                '<input type="number" id="cbDelayMax" min="0" max="60" step="1" inputmode="numeric" placeholder="10" ' +
                  'aria-label="' + esc(window.t("cb.reply_delay_max")) + '" value="' +
                  esc(b && b.reply_delay_s ? String(b.reply_delay_s[1]) : "") + '">' +
                '<span>' + esc(window.t("cb.reply_delay_unit")) + '</span>' +
              '</div>' +
            '</div>' +
            infoBody(esc(window.t("cb.hint_reply_delay"))) +
            // Issue #1864: every channel, Messenger and Zalo OA included, can leave a hard private question to the owner.
            '<label class="cb-gio-truc" for="cbEscPrivate"><input type="checkbox" id="cbEscPrivate"' +
              (esc0 ? " checked" : "") + '> ' + esc(window.t("cb.esc_private")) + infoBtn() + '</label>' +
            infoBody(esc(window.t("cb.hint_esc_private"))) +
            // Issue #1996: out of quota, answer on the next model of the Models order. Off unless ticked.
            '<label class="cb-gio-truc" for="cbQuotaFallback"><input type="checkbox" id="cbQuotaFallback"' +
              (b && b.quota_fallback ? " checked" : "") + '> ' + esc(window.t("cb.quota_fallback")) + infoBtn() + '</label>' +
            infoBody(esc(window.t("cb.hint_quota_fallback"))) +
            // Owner bell gap (issue #1838): minutes between two bells of one chat when the bot leaves hard messages to the
            // owner. Shown when the bot may escalate: "Tự đánh giá" in groups, or the private tick above (`veRw`).
            '<div class="cb-gio-truc" id="cbBellBox" style="display:none">' +
              '<label for="cbBellGap">' + esc(window.t("cb.bell_gap")) + infoBtn() +
                ' <input type="number" id="cbBellGap" min="0" max="240" step="1" style="width:8em" placeholder="' + esc(window.t("cb.ph_bell_gap")) + '" value="' +
                esc(b && b.bell_gap_min != null ? String(b.bell_gap_min) : "") + '"></label>' +
            '</div>' +
            infoBody(esc(window.t("cb.hint_bell_gap"))) +
            // Friend-request intake (0.172.0): accept requests and hand their introduction to the bot. Shown only
            // while a personal Zalo account is ticked (`apDoiTuong`): no other channel has friend requests.
            '<div id="cbKbBox" style="display:none">' +
              '<label class="cb-gio-truc" for="cbNhanKetBan"><input type="checkbox" id="cbNhanKetBan"' +
                (b && b.nhan_ket_ban ? " checked" : "") + '> ' + esc(window.t("cb.nhan_ket_ban")) + infoBtn() + '</label>' +
              infoBody(esc(window.t("cb.hint_nhan_ket_ban"))) +
            '</div>' +
            '<div id="cbPancakeTags" style="display:none">' +
              '<label for="cbPancakeOnly">' + esc(window.t("cb.pancake_only")) + infoBtn() + '</label>' +
              infoBody(esc(window.t("cb.hint_pancake_only"))) +
              '<input id="cbPancakeOnly" value="' + esc(((b && b.pancake_only_labels) || []).join(", ")) + '">' +
            '</div>' +
            // Never answer chats carrying these Zalo labels (0.281.0, personal Zalo only): the labels the owner set in the
            // Zalo app (Family, Friends...) are listed from the ticked accounts; one not listed can be typed below.
            '<div id="cbTagBox" style="display:none">' +
              '<label for="cbTagMore">' + esc(window.t("cb.skip_tags")) + infoBtn() + '</label>' +
              infoBody(esc(window.t("cb.hint_skip_tags"))) +
              '<div class="cb-tag-list" id="cbTagList"></div>' +
              '<input id="cbTagMore" placeholder="' + esc(window.t("cb.ph_skip_tags")) + '">' +
            '</div>' +
          '</div>' +

          // 6. Per-chat exceptions (0.172.0; rebuilt 2026-11-28). One private chat (e.g. a family member on a personal Zalo
          // nick) gets its own level and wait, without raising the bot that also answers strangers. Picked from the chats
          // the inbox knows on the ticked accounts, never typed: each exception carries the channel account it lives on.
          // Owner 28/11: nothing may be pre-picked. No dropdown any more: "Add a chat" opens a search with a result list,
          // one tap on a row adds it (the 21/11 anti-misclick pattern); a saved row does nothing on tap, only its X removes.
          // 2026-12-05: groups too. Two tabs on top of the search, Person and Group, pick which kind the list holds.
          '<div class="cb-sec">' + voiInfo(secH("user", "cb.s_ngoai_le")) +
            infoBody(esc(window.t("cb.hint_ngoai_le"))) +
            '<div class="cb-nl-list" id="cbNlList"></div>' +
            '<button type="button" class="s-btn-ghost cb-nl-open" id="cbNlOpen">' + ic("plus") + ' ' +
              esc(window.t("cb.nl_add")) + '</button>' +
            '<div class="cb-nl-find" id="cbNlFind" hidden>' +
              '<div class="cb-nl-tabs" id="cbNlTabs" role="tablist">' +
                '<button type="button" class="cb-nl-tab on" data-t="private" role="tab" aria-selected="true">' +
                  ic("user") + ' ' + esc(window.t("cb.nl_tab_person")) + '</button>' +
                '<button type="button" class="cb-nl-tab" data-t="group" role="tab" aria-selected="false">' +
                  ic("users") + ' ' + esc(window.t("cb.nl_tab_group")) + '</button>' +
              '</div>' +
              '<div class="cb-nl-bar">' + ic("search") +
                '<input type="text" id="cbNlQ" class="cb-nl-q" autocomplete="off" enterkeyhint="search" placeholder="' +
                  esc(window.t("cb.nl_find_ph")) + '" aria-label="' + esc(window.t("cb.nl_find_ph")) + '">' +
                '<button type="button" class="cb-nl-close" id="cbNlClose" title="' + esc(window.t("cb.nl_close")) +
                  '" aria-label="' + esc(window.t("cb.nl_close")) + '">' + ic("x") + '</button>' +
              '</div>' +
              '<div class="cb-nl-res" id="cbNlRes" role="list"></div>' +
            '</div>' +
          '</div>' +

          // No language picker since 2026-11-15 (owner): the bot answers each customer in the language they write.
          // That "Advanced" section held only this picker, so it went with it.
        '</div>' +

        '<div class="cb-form-acts">' +
          '<button class="s-btn-ghost" id="cbLui" type="button"></button>' +
          '<button class="s-btn" id="cbTien" type="button"></button>' +
        '</div>' +
        (sua ? "" : '<div class="cb-hint" id="cbTaoXong">' + esc(window.t("cb.tao_xong_1")) + ' <b>' +
                    esc(window.t("cb.tao_xong_tat")) + '</b>' +
                    esc(window.t("cb.tao_xong_2")) + '</div>') +
      '</div></div>');

    document.body.appendChild(box);
    var dong = function () { if (box.parentNode) box.parentNode.removeChild(box); };
    box.onmousedown = function (e) { if (e.target === box) dong(); };

    var byDay = box.querySelector("#cbByDay");
    function toggleWeek() {
      box.querySelector("#cbDaily").style.display = byDay.checked ? "none" : "";
      box.querySelector("#cbWeek").hidden = !byDay.checked;
    }
    byDay.onchange = toggleWeek;
    toggleWeek();

    // ---- Partner (2026-12-04). The hidden #cbAgent holds the chosen slug; everything else is drawn here from `agents`.
    // Nothing is chosen on a new bot. "+ Choose a partner" opens a search (name, role or slug, diacritics ignored, the
    // same matching as agent-picker.js) with one row per partner: face, name, role; one tap picks and closes. The
    // chosen partner is a card with Change, never a dropdown that looks already decided.
    var agOpen = false, agQuery = "";
    function agentOf(slug) { return agents.filter(function (a) { return a.slug === slug; })[0] || null; }
    function agFace(a, size) {
      var A = window.JavisAvatar;
      if (a && a.slug && A && A.html) {
        try { return A.html({ slug: a.slug, avatar: a.avatar || undefined }, size, "idle"); } catch (e) { /* letter */ }
      }
      return '<span class="cb-nl-av">' + esc((String((a && (a.name || a.slug)) || "?").trim()[0] || "?").toUpperCase()) +
        '</span>';
    }
    function agMatches(q) {
      var AP = window.JavisAgentPicker;
      if (!AP || !AP.filterItems) return agents.slice();
      var items = agents.map(function (a) { return { value: a.slug, name: a.name || a.slug, desc: a.role || "", a: a }; });
      return AP.filterItems(items, q).map(function (it) { return it.a; });
    }
    function drawAgResults() {
      var out = box.querySelector("#cbAgRes");
      if (!out) return;
      var cur = box.querySelector("#cbAgent").value;
      var ds = agMatches(agQuery).filter(function (a) { return a.slug !== cur; });
      var rows = ds.map(function (a) {
        return '<div role="listitem"><button type="button" class="cb-nl-hit cb-ag-hit" data-slug="' + esc(a.slug) +
          '" aria-label="' + esc(window.t("cb2.ag_pick_ten", { name: a.name || a.slug })) + '">' +
          '<span class="cb-ag-face">' + agFace(a, 36) + '</span>' +
          '<span class="cb-nl-who"><span class="cb-nl-name">' + esc(a.name || a.slug) + '</span>' +
            (a.role ? '<small>' + esc(a.role) + '</small>' : '') + '</span></button></div>';
      }).join("");
      var empty = !agents.length ? window.t("cb2.ag_none")
        : !ds.length ? (agQuery ? window.t("cb2.ag_none_q", { q: agQuery }) : window.t("cb2.ag_only_one")) : "";
      // Making a partner is always the last row: the Partners page, the form closes first (no two modals stacked).
      out.innerHTML = (empty ? '<div class="cb-nl-empty">' + esc(empty) + '</div>' : rows) +
        '<div role="listitem"><button type="button" class="cb-nl-hit cb-ag-new" id="cbNewAgent">' +
          '<span class="cb-nl-plus">' + ic("plus") + '</span>' +
          '<span class="cb-nl-who"><span class="cb-nl-name">' + esc(window.t("cb.tao_agent")) + '</span>' +
            '<small>' + esc(window.t("cb2.ag_new_sub")) + '</small></span></button></div>';
      out.querySelectorAll(".cb-ag-hit").forEach(function (h) {
        h.onclick = function () { pickAgent(h.dataset.slug); };
      });
      out.querySelector("#cbNewAgent").onclick = function () {
        dong();
        try { window.JavisNav.go("workspace"); } catch (e) {}
      };
    }
    function drawAgPick() {
      var host = box.querySelector("#cbAgPick");
      var slug = box.querySelector("#cbAgent").value;
      var a = agentOf(slug);
      var card = slug ? '<div class="cb-ag-card">' +
          '<span class="cb-ag-face">' + agFace(a || { slug: slug, name: slug }, 44) + '</span>' +
          '<span class="cb-nl-who"><span class="cb-nl-name">' + esc(a ? (a.name || slug) : slug) + '</span>' +
            '<small' + (a ? '' : ' class="cb-warn"') + '>' + esc(a ? (a.role || "") : window.t("cb2.ag_missing")) +
            '</small></span>' +
          (agOpen ? '' : '<button type="button" class="s-btn-ghost cb-ag-doi" id="cbAgDoi">' + esc(window.t("cb.doi")) +
            '</button>') +
        '</div>' : '';
      host.innerHTML = card + (agOpen
        ? '<div class="cb-nl-find cb-ag-find">' +
            '<div class="cb-nl-bar">' + ic("search") +
              '<input type="text" id="cbAgQ" class="cb-nl-q" autocomplete="off" enterkeyhint="search" placeholder="' +
                esc(window.t("cb2.ag_find_ph")) + '" aria-label="' + esc(window.t("cb2.ag_find_ph")) + '">' +
              '<button type="button" class="cb-nl-close" id="cbAgClose" title="' + esc(window.t("cb.nl_close")) +
                '" aria-label="' + esc(window.t("cb.nl_close")) + '">' + ic("x") + '</button>' +
            '</div>' +
            '<div class="cb-nl-res" id="cbAgRes" role="list"></div>' +
          '</div>'
        : (slug ? '' : '<button type="button" class="s-btn-ghost cb-nl-open" id="cbAgOpen">' + ic("plus") + ' ' +
            esc(window.t("cb2.ag_choose")) + '</button>'));
      var open = host.querySelector("#cbAgOpen") || host.querySelector("#cbAgDoi");
      if (open) open.onclick = function () { openAgSearch(); };
      var q = host.querySelector("#cbAgQ");
      if (q) {
        q.value = agQuery;
        q.oninput = function () { agQuery = this.value.trim(); drawAgResults(); };
        q.onkeydown = function (ev) {
          // Esc closes the search, not the whole form; Enter picks the first match and never submits.
          if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closeAgSearch(); }
          else if (ev.key === "Enter") {
            ev.preventDefault();
            var first = box.querySelector("#cbAgRes .cb-ag-hit");
            if (first) pickAgent(first.dataset.slug);
          }
        };
        host.querySelector("#cbAgClose").onclick = function () { closeAgSearch(); };
        drawAgResults();
      }
      syncCreateReady();
    }
    function openAgSearch() {
      agOpen = true;
      agQuery = "";
      drawAgPick();
      var q = box.querySelector("#cbAgQ");
      if (q) q.focus();
    }
    function closeAgSearch() {
      agOpen = false;
      drawAgPick();
      var back = box.querySelector("#cbAgOpen") || box.querySelector("#cbAgDoi");
      if (back) back.focus();
    }
    function pickAgent(slug) {
      box.querySelector("#cbAgent").value = slug || "";
      box.querySelector("#cbAgNeed").hidden = true;
      agOpen = false;
      drawAgPick();
    }
    // No partner yet: the Create button stays readable but dimmed, and pressing it says why (`luu`), never silent.
    function syncCreateReady() {
      var nextButton = box.querySelector("#cbTien");
      if (nextButton) nextButton.classList.toggle("is-wait", buoc === 2 && !box.querySelector("#cbAgent").value);
    }
    drawAgPick();

    function giaTri(ten) {
      var n = box.querySelector('input[name="' + ten + '"]:checked');
      return n ? n.value : "";
    }
    // Nút chọn một tô sáng theo lựa chọn hiện tại (không dùng :has để chạy được trên trình duyệt cũ).
    function dongBo(ten) {
      box.querySelectorAll('input[name="' + ten + '"]').forEach(function (i) {
        i.parentNode.classList.toggle("on", i.checked);
      });
    }

    // ---- Mức quyền: đổi mức là vẽ lại cảnh báo NGAY, và ô đồng ý luôn bắt đầu ở trạng thái chưa
    // tick. Giữ lại tick cũ khi đổi từ "Được ghi" sang "Toàn quyền" là để chủ đồng ý với một danh
    // sách rủi ro mà họ chưa đọc.
    var oNote = box.querySelector(".cb-muc-note");
    function noiCanhBao() {
      var nut = oNote.querySelector(".cb-xem-du");
      if (nut) nut.onclick = function () {
        oNote.querySelectorAll(".cb-more").forEach(function (li) { li.hidden = false; });
        nut.style.display = "none";
      };
    }
    box.querySelectorAll('input[name="cbMuc"]').forEach(function (i) {
      i.onchange = function () { dongBo("cbMuc"); oNote.innerHTML = veCanhBao(giaTri("cbMuc")); noiCanhBao(); };
    });
    noiCanhBao();

    // ---- Tài khoản đang tích
    function tkDangChon() {
      return Array.prototype.slice.call(box.querySelectorAll(".cb-tk-o:checked")).map(function (n) {
        return { id: n.value, channel: n.dataset.k, ten: n.dataset.ten || "" };
      });
    }
    // Khối nhóm chỉ hiện khi CÓ tài khoản đứng được trong nhóm. Hiện ra rồi để nó không có tác dụng là
    // hứa suông: người dùng ngồi chọn nhóm xong chờ mãi một con bot không bao giờ vào được nhóm nào.
    function coNhomForm() {
      return tkDangChon().some(function (a) { return kenhCua(a.channel).co_nhom; });
    }
    // Friend-request intake only exists on a personal Zalo account.
    function coZaloCaNhan() {
      return tkDangChon().some(function (a) { return a.channel === "zalo_personal"; });
    }

    // ---- Zalo labels the bot stays out of (0.281.0). `tagChon` is the truth of the form (name -> ticked); the list from
    // the server only offers names to tick, and a saved name the account no longer has stays shown so it can be unticked.
    var tagChon = {}, tagDs = [], tagCo = true, tagKhoa = "";
    ((b && b.skip_labels) || []).forEach(function (x) { tagChon[x] = true; });
    function veTag() {
      var el = box.querySelector("#cbTagList");
      var ten = tagDs.slice();
      Object.keys(tagChon).forEach(function (x) { if (ten.indexOf(x) < 0) ten.push(x); });
      if (!ten.length) {
        el.innerHTML = '<div class="cb-pk-rong">' + esc(window.t(tagCo ? "cb.skip_tags_none" : "cb.skip_tags_old")) + '</div>';
        return;
      }
      el.innerHTML = ten.map(function (x) {
        return '<label class="cb-pk-li"><input type="checkbox" data-tag="' + esc(x) + '"' + (tagChon[x] ? " checked" : "") +
          '><span class="cb-pk-n">' + esc(x) + '</span></label>';
      }).join("");
      el.querySelectorAll("input[type=checkbox]").forEach(function (i) {
        i.onchange = function () { tagChon[i.dataset.tag] = i.checked; };
      });
    }
    async function taiTag() {
      var ids = tkDangChon().map(function (a) { return a.id; }).join(",");
      if (ids === tagKhoa) return;      // same accounts: the list is already there
      tagKhoa = ids;
      try {
        var d = await api("/chatbots/zalo-labels?account_ids=" + encodeURIComponent(ids) +
          (sua ? "&bot_id=" + encodeURIComponent(b.id) : ""));
        if (ids !== tagKhoa) return;
        tagDs = d.labels || [];
        tagCo = d.supported !== false;
      } catch (e) { tagDs = []; tagCo = false; }
      veTag();
    }
    function tagLuu() {
      var ds = Object.keys(tagChon).filter(function (x) { return tagChon[x]; });
      ((box.querySelector("#cbTagMore") || {}).value || "").split(",").forEach(function (x) {
        x = x.trim();
        if (x && ds.indexOf(x) < 0) ds.push(x);
      });
      return JSON.stringify(ds);
    }

    // ---- Ô chọn người và nhóm (lấy từ Hộp thư)
    function demChonIds(loai) {
      return Object.keys(chon[loai]).filter(function (k) { return chon[loai][k]; });
    }
    function demChon(loai) {
      return Object.keys(chon[loai]).filter(function (k) { return chon[loai][k]; }).length;
    }
    function veTabPk() {
      box.querySelectorAll(".cb-pk-tab").forEach(function (t) {
        var loai = t.dataset.t;
        var count = demChon(loai);
        t.textContent = window.t(loai === "group" ? "cb2.pk_nhom" : "cb2.pk_nguoi") + (count ? " " + count : "");
        t.classList.toggle("on", loai === pkTab);
      });
    }
    function vePk() {
      var body = box.querySelector("#cbPkBody");
      var ds = chats.filter(function (c) { return c.loai === pkTab; });
      // Id vừa thêm bằng tay mà Hộp thư chưa biết vẫn phải hiện ra để bỏ tick được.
      Object.keys(chon[pkTab]).forEach(function (id) {
        if (chon[pkTab][id] && !ds.some(function (x) { return x.id === id; })) {
          ds.push({ id: id, ten: tenBiet[id] || id, loai: pkTab, luc: 0, cho: false });
        }
      });
      veTabPk();
      if (!ds.length) {
        body.innerHTML = '<div class="cb-pk-rong">' + esc(window.t("cb2.pk_rong")) + '</div>';
        return;
      }
      body.innerHTML = ds.map(function (c) {
        var name = c.ten || c.id;
        // The id under the name (2026-12-09), as in the exception search: same-name people stay apart, and the
        // search box finds a chat by its id.
        return '<label class="cb-pk-li"><input type="checkbox" data-id="' + esc(c.id) + '"' +
          (chon[pkTab][c.id] ? " checked" : "") + '><span class="cb-pk-who"><span class="cb-pk-n">' + esc(name) +
          '</span>' + (String(name) !== String(c.id)
            ? '<span class="cb-pk-id">' + idText(c.id) + '</span>' : '') + '</span>' +
          (c.cho ? '<span class="cb-bd">' + esc(window.t("cb2.pk_cho")) + '</span>'
                 : '<small>' + esc(gioNgan(c.luc)) + '</small>') + '</label>';
      }).join("");
      body.querySelectorAll("input[type=checkbox]").forEach(function (i) {
        i.onchange = function () { chon[pkTab][i.dataset.id] = i.checked; veTabPk(); };
      });
    }
    async function taiChats() {
      clearTimeout(pkHen);
      var lan = ++pkSeq;
      var ids = tkDangChon().map(function (a) { return a.id; }).join(",");
      chats = [];
      veTabPk();
      if (!ids) { vePk(); return; }
      box.querySelector("#cbPkBody").innerHTML = '<div class="cb-pk-rong">' + esc(window.t("cb2.pk_dang_tai")) + '</div>';
      var dangTick = demChonIds("group").concat(demChonIds("private")).slice(0, 300).join(",");
      try {
        var d = await api("/chatbots/chats?account_ids=" + encodeURIComponent(ids) +
          (sua ? "&bot_id=" + encodeURIComponent(b.id) : "") +
          "&chat_type=" + encodeURIComponent(pkTab) + "&q=" + encodeURIComponent(pkQ) + "&limit=1000" +
          (dangTick ? "&chon=" + encodeURIComponent(dangTick) : ""));
        if (lan !== pkSeq) return;       // có lần tải mới hơn rồi
        chats = d.chats || [];
        Object.keys(d.ten || {}).forEach(function (k) { if (d.ten[k]) tenBiet[k] = d.ten[k]; });
        chats.forEach(function (c) { if (c.ten && c.ten !== c.id) tenBiet[c.id] = c.ten; });
      } catch (e) { if (lan !== pkSeq) return; chats = []; }
      vePk();
    }
    box.querySelectorAll(".cb-pk-tab").forEach(function (t) {
      t.onclick = function () {
        if (pkTab === t.dataset.t) return;
        pkTab = t.dataset.t;
        apGoiY();
        taiChats();
      };
    });
    box.querySelector("#cbPkQ").oninput = function () {
      pkQ = this.value.trim();
      ++pkSeq;
      clearTimeout(pkHen);
      pkHen = setTimeout(taiChats, 250);
    };
    box.querySelector("#cbPkAdd").onclick = function () {
      var o = box.querySelector("#cbPkId");
      var id = o.value.trim();
      if (!id) return;
      chon[pkTab][id] = true;
      o.value = "";
      vePk();
    };

    // ---- Per-chat exceptions (0.172.0, rebuilt 2026-11-28): rows {account_id, chat_id, ten, muc_quyen, cho_giay}, plus
    // chat_type "group" on a group row (2026-12-05; a row without it is a private chat, as every row saved before).
    var excRows = ((b && b.ngoai_le) || []).map(function (e) { return Object.assign({}, e); });
    var excChats = [], excQuery = "", excSeq = 0, excTimer = null, excBusy = false, excFlash = "";
    var excTab = "private";     // which kind the search lists: "private" (Person) or "group" (Group)
    function excKind(e) { return e.chat_type === "group" ? "group" : "private"; }
    function excKey(e) { return e.account_id + "\n" + excKind(e) + "\n" + e.chat_id; }
    function accountName(aid) {
      var a = tkDangChon().filter(function (x) { return x.id === aid; })[0];
      return a ? (a.ten || a.id) : aid;
    }
    // 2026-12-09: the chat's id on its own line under the name. Two people can share a display name, the id never
    // repeats, and the exception matches by id; the search box finds a chat by its id too. Nothing when the name
    // already is the id.
    function excIdLine(name, id) {
      return id && String(id) !== String(name)
        ? '<small class="cb-nl-id">' + idText(id) + '</small>' : '';
    }
    // The same name as plain text for a button's label: an aria-label replaces what the button shows, so without the
    // id a screen reader would read two same-name rows alike. Escaped by the caller.
    function excLabelName(name, id) {
      return id && String(id) !== String(name) ? name + " (" + window.t("cb.nl_id", { id: id }) + ")" : name;
    }
    // The saved exceptions. The row itself does nothing: only its X removes, so a stray tap never drops one.
    function drawExceptions() {
      var list = box.querySelector("#cbNlList");
      var muc = _mucDS.length ? _mucDS : [{ id: "suggest", nhan: window.t("cb.muc_chi_doc") }];
      list.innerHTML = excRows.map(function (e, i) {
        var name = e.ten || e.chat_id;
        var grp = excKind(e) === "group";
        // A group row says so: raising it raises every member, so it must never pass for one person.
        var sub = [grp ? window.t("cb.nl_tab_group") : "", accountName(e.account_id)].filter(Boolean).join(" · ");
        return '<div class="cb-nl-row' + (grp ? " is-group" : "") + (excKey(e) === excFlash ? " is-new" : "") +
          '" data-i="' + i + '">' +
          '<div class="cb-nl-top"><span class="cb-nl-who"><span class="cb-nl-name">' + esc(name) + '</span>' +
            excIdLine(name, e.chat_id) + '<small>' + esc(sub) + '</small></span>' +
            '<button type="button" class="cb-nl-x" title="' +
              esc(window.t("cb.nl_bo_ten", { name: excLabelName(name, e.chat_id) })) + '" aria-label="' +
              esc(window.t("cb.nl_bo_ten", { name: excLabelName(name, e.chat_id) })) + '">' + ic("x") + '</button></div>' +
          '<div class="cb-nl-ctl">' +
            '<label class="cb-nl-f"><span>' + esc(window.t("cb.nl_muc")) + '</span><select class="cb-nl-muc">' +
              muc.map(function (m) {
                return '<option value="' + esc(m.id) + '"' + (m.id === e.muc_quyen ? " selected" : "") + '>' + esc(m.nhan) + '</option>';
              }).join("") + '</select></label>' +
            // The wait for someone to finish typing is a private-chat setting: a group row has none.
            (grp ? '' : '<label class="cb-nl-f cb-nl-f-cho"><span>' + esc(window.t("cb.ph_nl_cho")) + '</span>' +
              '<input class="cb-nl-cho" type="number" min="0" max="60" inputmode="numeric" placeholder="' +
              esc(window.t("cb.nl_cho_ph")) + '" value="' + (e.cho_giay == null ? "" : esc(String(e.cho_giay))) + '"></label>') +
          '</div></div>';
      }).join("");
      list.hidden = !excRows.length;
      list.querySelectorAll(".cb-nl-row").forEach(function (r) {
        var e = excRows[+r.dataset.i];
        r.querySelector(".cb-nl-muc").onchange = function () { e.muc_quyen = this.value; };
        var waitInput = r.querySelector(".cb-nl-cho");
        if (waitInput) waitInput.oninput = function () {
          var v = this.value.trim();
          e.cho_giay = v === "" ? null : +v;
        };
        r.querySelector(".cb-nl-x").onclick = function () {
          excRows.splice(+r.dataset.i, 1);
          excFlash = "";
          drawExceptions();
          drawExcResults();
        };
      });
    }
    // The search results: chats not added yet, each one tap to add (marked with a +).
    function drawExcResults() {
      var out = box.querySelector("#cbNlRes");
      var have = {};
      excRows.forEach(function (e) { have[excKey(e)] = true; });
      var ds = excChats.filter(function (c) { return !have[chatKey(c)]; });
      var manyAccounts = tkDangChon().length > 1;
      var grp = excTab === "group";
      var emptyText = !tkDangChon().length ? window.t("cb.nl_no_acc")
        : excBusy ? window.t("cb2.pk_dang_tai")
        // Chats found but every one is already an exception: say so, not "nobody" or "they must message first".
        : !ds.length && excChats.length ? window.t(excQuery ? (grp ? "cb.nl_already_group" : "cb.nl_already")
                                                             : (grp ? "cb.nl_all_added_group" : "cb.nl_all_added"))
        : !ds.length ? (excQuery ? window.t(grp ? "cb.nl_none_group_q" : "cb.nl_none_q", { q: excQuery })
                                 : window.t(grp ? "cb.nl_none_group" : "cb.nl_none")) : "";
      out.innerHTML = emptyText ? '<div class="cb-nl-empty">' + esc(emptyText) + '</div>' : ds.map(function (c) {
        var name = c.ten || c.id;
        var sub = [manyAccounts ? accountName(c.tk) : "", c.luc ? gioNgan(c.luc) : ""].filter(Boolean).join(" · ");
        return '<div role="listitem"><button type="button" class="cb-nl-hit" data-k="' + esc(chatKey(c)) +
          '" aria-label="' + esc(window.t("cb.nl_add_ten", { name: excLabelName(name, c.id) })) + '">' +
          // A group shows the group icon instead of an initial, so the two kinds never look alike.
          '<span class="cb-nl-av">' + (c.loai === "group" ? ic("users") : esc((name.trim()[0] || "?").toUpperCase())) +
          '</span>' +
          '<span class="cb-nl-who"><span class="cb-nl-name">' + esc(name) + '</span>' + excIdLine(name, c.id) +
            (sub ? '<small>' + esc(sub) + '</small>' : '') + '</span>' +
          '<span class="cb-nl-plus">' + ic("plus") + '</span></button></div>';
      }).join("");
      out.querySelectorAll(".cb-nl-hit").forEach(function (h) {
        h.onclick = function () { addException(h.dataset.k); };
      });
    }
    // The key of a listed chat, in the same shape as a saved row's (`excKey`).
    function chatKey(c) {
      return excKey({ account_id: c.tk, chat_id: c.id, chat_type: c.loai === "group" ? "group" : "" });
    }
    function addException(k) {
      var c = excChats.filter(function (x) { return chatKey(x) === k; })[0];
      if (!c || excRows.some(function (e) { return excKey(e) === k; })) return;
      // A new row starts at the bot's own level (what the form shows now): the owner raises or lowers it on purpose.
      var row = { account_id: c.tk, chat_id: c.id, ten: c.ten && c.ten !== c.id ? c.ten : "",
                  muc_quyen: giaTri("cbMuc") || (b && b.muc_quyen) || "suggest", cho_giay: null };
      if (c.loai === "group") row.chat_type = "group";
      excRows.push(row);
      excFlash = k;
      closeExcSearch();
      drawExceptions();
      var row = box.querySelector(".cb-nl-row.is-new");
      if (row && row.scrollIntoView) row.scrollIntoView({ block: "nearest" });
    }
    async function loadExcChats() {
      clearTimeout(excTimer);
      var ids = tkDangChon().map(function (a) { return a.id; }).join(",");
      var turn = ++excSeq;
      if (!ids) { excChats = []; excBusy = false; drawExcResults(); return; }
      if (box.querySelector("#cbNlFind").hidden) return;      // loaded when the search opens
      excBusy = !excChats.length;
      if (excBusy) drawExcResults();
      try {
        var d = await api("/chatbots/chats?account_ids=" + encodeURIComponent(ids) +
          "&chat_type=" + encodeURIComponent(excTab) + "&q=" + encodeURIComponent(excQuery) + "&limit=80");
        if (turn !== excSeq) return;
        // Only the kind of the open tab, and only rows the inbox ties to an account: an exception without one never
        // matches.
        excChats = (d.chats || []).filter(function (c) { return c.loai === excTab && c.tk; });
      } catch (e) { if (turn !== excSeq) return; excChats = []; }
      excBusy = false;
      drawExcResults();
    }
    // The Person / Group tabs: the tab picks which kind the list holds, and the search box says which it looks for.
    function drawExcTabs() {
      box.querySelectorAll(".cb-nl-tab").forEach(function (t) {
        var on = t.dataset.t === excTab;
        t.classList.toggle("on", on);
        t.setAttribute("aria-selected", on ? "true" : "false");
      });
      var ph = window.t(excTab === "group" ? "cb.nl_find_group_ph" : "cb.nl_find_ph");
      var q = box.querySelector("#cbNlQ");
      q.placeholder = ph;
      q.setAttribute("aria-label", ph);
    }
    function openExcSearch() {
      box.querySelector("#cbNlFind").hidden = false;
      box.querySelector("#cbNlOpen").hidden = true;
      var q = box.querySelector("#cbNlQ");
      q.value = excQuery = "";
      excChats = [];
      drawExcTabs();
      loadExcChats();
      q.focus();
    }
    box.querySelectorAll(".cb-nl-tab").forEach(function (t) {
      t.onclick = function () {
        if (excTab === t.dataset.t) return;
        excTab = t.dataset.t;
        excChats = [];
        drawExcTabs();
        loadExcChats();
        box.querySelector("#cbNlQ").focus();
      };
    });
    function closeExcSearch() {
      ++excSeq;
      clearTimeout(excTimer);
      box.querySelector("#cbNlFind").hidden = true;
      box.querySelector("#cbNlOpen").hidden = false;
    }
    box.querySelector("#cbNlOpen").onclick = openExcSearch;
    box.querySelector("#cbNlClose").onclick = function () { closeExcSearch(); box.querySelector("#cbNlOpen").focus(); };
    box.querySelector("#cbNlQ").oninput = function () {
      excQuery = this.value.trim();
      ++excSeq;
      clearTimeout(excTimer);
      excTimer = setTimeout(loadExcChats, 250);
    };
    box.querySelector("#cbNlQ").onkeydown = function (ev) {
      // Esc closes the search, not the whole form; Enter never submits the form from here.
      if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closeExcSearch(); box.querySelector("#cbNlOpen").focus(); }
      else if (ev.key === "Enter") ev.preventDefault();
    };
    drawExceptions();

    // ---- Chế độ lên tiếng trong nhóm
    var RW_H = { mention: "cb2.rw_mention_h", auto: "cb2.rw_auto_h", always: "cb2.rw_always_h" };
    function veRw() {
      var card = giaTri("cbAud") || card0;
      var tuDong = card === "auto";
      // Thẻ "mọi cuộc chat" chỉ còn Được gọi tên / Mọi tin: "Tự đánh giá" cho mọi cuộc chat CHÍNH là thẻ Tự động hóa tất cả.
      var nutAuto = box.querySelector('input[name="cbRw"][value="auto"]');
      if (nutAuto) nutAuto.parentNode.style.display = card === "all" ? "none" : "";
      if (card === "all" && giaTri("cbRw") === "auto") box.querySelector('input[name="cbRw"][value="mention"]').checked = true;
      dongBo("cbRw");
      // Thẻ Tự động hóa tất cả đã quyết chế độ lên tiếng: ẩn nút chọn, không để hai chỗ nói hai điều khác nhau.
      box.querySelector("#cbRwSeg").style.display = tuDong ? "none" : "";
      var v = tuDong ? "auto" : (giaTri("cbRw") || "mention");
      box.querySelector("#cbRwH").textContent = window.t(RW_H[v]);
      var coTg = tkDangChon().some(function (a) { return a.channel === "telegram"; });
      box.querySelector("#cbRwTg").style.display = coTg && v !== "mention" ? "" : "none";
      var rpBox = box.querySelector("#cbRpBox");
      if (rpBox) rpBox.style.display = v === "auto" ? "" : "none";
      // The bell gap only matters when the bot may leave a message to the owner, i.e. in "Tự đánh giá".
      var escBox = box.querySelector("#cbEscPrivate");
      // Picking "Tự động hóa tất cả" used to switch private escalation on by itself: keep that until the owner touches the tick.
      if (escBox && !escTouched && tuDong) escBox.checked = true;
      var bellBox = box.querySelector("#cbBellBox");
      if (bellBox) bellBox.style.display = (v === "auto" && coNhomForm()) || (escBox && escBox.checked) ? "" : "none";
    }
    box.querySelectorAll('input[name="cbRw"]').forEach(function (i) { i.onchange = veRw; });
    var escTick = box.querySelector("#cbEscPrivate");
    if (escTick) escTick.addEventListener("change", function () { escTouched = true; veRw(); });

    // ---- Bot trả lời ai: ba thẻ quyết định ô chọn nào hiện, và chữ của ô đó
    function apGoiY() {
      var aud = giaTri("cbAud") || card0;
      box.querySelector("#cbPkHint").textContent = window.t(
        aud === "nhom" ? "cb2.pk_goi_nhom" : (pkTab === "group" ? "cb2.pk_goi_nhom" : "cb2.pk_goi_nguoi"));
    }
    function chuThe(v, tKey, dKey) {
      var th = box.querySelector('.cb-rc[data-v="' + v + '"]');
      th.querySelector("b").textContent = window.t(tKey);
      th.querySelector("small").textContent = window.t(dKey);
    }
    function apDoiTuong() {
      var co = coNhomForm();
      var aud = giaTri("cbAud") || card0;
      // Kênh không có nhóm (Zalo Bot) thì "mọi cuộc chat" và "nhắn riêng thoải mái" là MỘT: chỉ giữ hai
      // thẻ, chữ đổi cho đúng chuyện chỉ có người nhắn riêng. Thẻ Tự động hóa tất cả (bộ phán xử trong nhóm)
      // cũng vô nghĩa khi không có nhóm nào.
      box.querySelector('.cb-rc[data-v="all"]').style.display = co ? "" : "none";
      box.querySelector('.cb-rc[data-v="auto"]').style.display = co ? "" : "none";
      if (!co && (aud === "all" || aud === "auto")) {
        box.querySelector('input[name="cbAud"][value="nhom"]').checked = true;
        aud = "nhom";
      }
      if (co) {
        chuThe("nhom", "cb2.aud_nhom_t", "cb2.aud_nhom_d");
        chuThe("chon", "cb2.aud_chon_t", "cb2.aud_chon_d");
      } else {
        chuThe("nhom", "cb2.aud_moi_t", "cb2.aud_moi_d");
        chuThe("chon", "cb2.aud_chon_ko_t", "cb2.aud_chon_ko_d");
      }
      dongBo("cbAud");
      // Chọn "mọi cuộc chat" mở bot ra cho MỌI người nhắn tới, kể cả bạn bè và người nhà khi đó là
      // Zalo cá nhân: phải tick xác nhận (server cũng tự chặn lần nữa, xem chatbot_store).
      box.querySelector("#cbAckAudBox").style.display =
        (aud === "all" || aud === "auto") && !(sua && b.audience === "all") ? "" : "none";
      box.querySelector("#cbAckAudT").textContent = window.t(aud === "auto" ? "cb2.aud_auto_ack" : "cb2.aud_all_ack");
      var tabs = aud === "nhom" ? (co ? ["group"] : []) : aud === "chon" ? (co ? ["private", "group"] : ["private"]) : [];
      if (tabs.length && tabs.indexOf(pkTab) < 0) pkTab = tabs[0];
      box.querySelector("#cbPk").style.display = tabs.length ? "" : "none";
      box.querySelectorAll(".cb-pk-tab").forEach(function (t) {
        t.style.display = tabs.indexOf(t.dataset.t) >= 0 ? "" : "none";
      });
      box.querySelector("#cbRwBox").style.display = co ? "" : "none";
      box.querySelector("#cbKbBox").style.display = coZaloCaNhan() ? "" : "none";
      box.querySelector("#cbGtBox").style.display = co && coZaloCaNhan() ? "" : "none";
      box.querySelector("#cbPancakeTags").style.display = tkDangChon().some(function (a) {
        return a.channel === "pancake";
      }) ? "" : "none";
      box.querySelector("#cbTagBox").style.display = coZaloCaNhan() ? "" : "none";
      if (coZaloCaNhan()) taiTag();
      // Không có nhóm thì nói vì sao, thay vì ẩn im lặng (0.102.1): chủ tưởng phải đưa bot vào nhóm mới hiện.
      var koNhom = box.querySelector("#cbKoNhom");
      var dsTk = tkDangChon();
      if (!co && dsTk.length) {
        var tenKenh = [];
        dsTk.forEach(function (a) {
          var n = kenhCua(a.channel).nhan;
          if (tenKenh.indexOf(n) < 0) tenKenh.push(n);
        });
        koNhom.textContent = window.t("cb2.ko_nhom", { kenh: tenKenh.join(", ") });
        koNhom.hidden = false;
      } else {
        koNhom.hidden = true;
      }
      apGoiY();
      veRw();
      if (tabs.length) taiChats();
      else {
        clearTimeout(pkHen);
        ++pkSeq;
      }
    }
    box.querySelectorAll('input[name="cbAud"]').forEach(function (i) {
      i.onchange = function () { pkTab = null; apDoiTuong(); };
    });

    // Dòng tóm tắt ở đầu bước 2: bot này sẽ trả lời ở đâu, và lối quay lại đổi. Không có nó thì sang
    // bước 2 là mất dấu lựa chọn vừa làm.
    function veTom() {
      var t = box.querySelector("#cbTom");
      if (!t) return;
      var ds = tkDangChon();
      // 2026-12-04: a section like the others (icon, title, count) with Change at the right of its header, then one
      // chip per account that wraps as a whole, never mid-chip. Before, a grey line ran label, accounts and Change
      // together and broke anywhere.
      t.innerHTML = voiInfo(secH("message-circle", "cb.tra_loi_o"),
          (ds.length > 1 ? '<span class="cb-tom-n">' + ds.length + '</span>' : '') +
          '<button type="button" class="s-btn-ghost cb-doi-tk">' + esc(window.t("cb.doi")) + '</button>') +
        '<div class="cb-tom-ds">' + (ds.length ? ds.map(function (a) {
          // Tên KÊNH đi kèm tên tài khoản (0.102.1): Zalo Bot và Zalo cá nhân dùng chung một logo, mà hai kênh
          // khác nhau đúng ở chỗ có nhóm hay không, nên chỉ nhìn logo thì không hiểu vì sao mục nhóm biến mất.
          return '<span class="cb-kenh-chip cb-tom-chip">' + logoKenh(a.channel) +
                 '<span class="cb-tom-ten">' + esc(a.ten) + '</span>' +
                 '<span class="cb-tom-kenh">' + esc(kenhCua(a.channel).nhan) + "</span></span>";
        }).join("") : '<span class="cb-warn">' + esc(window.t("cb.chua_chon_tk")) + '</span>') + '</div>';
      var nut = t.querySelector(".cb-doi-tk");
      if (nut) nut.onclick = function () { veBuoc(1); };
    }

    // Nối lại sự kiện cho danh sách tài khoản: nó được vẽ lại sau mỗi lần nối kênh mới.
    function noiTK() {
      box.querySelectorAll(".cb-tk-o").forEach(function (n) {
        n.onchange = function () { apDoiTuong(); veTom(); loadExcChats(); };
      });
      apDoiTuong();
      veTom();
      loadExcChats();
    }
    noiTK();

    box.querySelector(".cb-noi-kenh").onclick = function () {
      noiKenhMoi(function (aid) {
        var giu = tkDangChon().map(function (a) { return a.id; });
        if (aid) giu.push(aid);
        box.querySelector("#cbTkBox").innerHTML = veChonTK(b, giu, true);
        noiTK();
      });
    };

    // Hai nút ở chân form đổi vai theo bước. Một cặp nút cố định đọc dễ hơn hai hàng nút hiện ra rồi
    // biến đi, và trên điện thoại nó luôn nằm đúng một chỗ.
    function veBuoc(n) {
      buoc = n;
      box.querySelector("#cbB1").style.display = n === 1 ? "" : "none";
      box.querySelector("#cbB2").style.display = n === 2 ? "" : "none";
      var nhan = box.querySelector("#cbBuoc");
      if (nhan) nhan.textContent = window.t("cb.buoc_may", { n: n });
      // Form TẠO mở ở bước 1, form SỬA mở thẳng bước 2, nên nút trái đóng form ở bước khởi đầu và lùi
      // một bước ở bước kia. Không phân biệt thì ở form Sửa, bấm nút trái sau khi ghé bước 1 qua "Đổi"
      // là vứt hết những gì vừa sửa ở bước 2.
      var luiLaDong = sua ? n === 2 : n === 1;
      box.querySelector("#cbLui").textContent = luiLaDong ? window.t("common.cancel")
                                                          : window.t("cb.quay_lai");
      box.querySelector("#cbLui").onclick = luiLaDong ? dong : function () { veBuoc(sua ? 2 : 1); };
      box.querySelector("#cbTien").textContent = n === 1 ? window.t("cb.tiep_tuc")
                                                         : (sua ? window.t("common.save") : window.t("cb.tao_bot"));
      var xong = box.querySelector("#cbTaoXong");
      if (xong) xong.style.display = n === 2 ? "" : "none";
      if (n === 2) veTom();
      syncCreateReady();
      box.querySelector(".cb-form").scrollTop = 0;
    }
    box.querySelector("#cbTien").onclick = function () { if (buoc === 1) sangBuoc2(); else luu(); };
    veBuoc(buoc);

    // Không có tài khoản nào thì bước 2 vô nghĩa: bot tạo ra không có chỗ nào để trả lời.
    function sangBuoc2() {
      if (!tkDangChon().length) return alert(window.t("cb.chon_tai_khoan"));
      veBuoc(2);
    }

    async function luu() {
      var ag = box.querySelector("#cbAgent").value;
      var muc = giaTri("cbMuc") || "suggest";
      var ack = box.querySelector("#cbAck");
      var ids = tkDangChon().map(function (a) { return a.id; });
      if (!ids.length) { veBuoc(1); return alert(window.t("cb.chon_tai_khoan")); }
      if (!ag) {
        // No partner, no bot (2026-12-04): show why right at the partner section and open its search.
        box.querySelector("#cbAgNeed").hidden = false;
        var sec = box.querySelector("#cbAgSec");
        if (sec && sec.scrollIntoView) sec.scrollIntoView({ block: "center" });
        if (!agOpen) openAgSearch();
        return;
      }
      // The bot carries its partner's name (2026-12-04, no name box any more). A partner that vanished from the
      // brain keeps the name the bot already had. Editing a bot whose partner stays keeps its name: Zalo group tags
      // and name calls are matched against it (zalo_bot._ten_tag, the reply judge). A new partner brings its own
      // name, and the server keeps the old one as a call name (`old_name_as_alias`, chatbot_store.update_bot) so
      // those tags keep reaching the bot. The form never sends reply_policy itself (test_reply_policy_ui).
      var agMeta = agentOf(ag);
      var partnerName = (agMeta && (agMeta.name || agMeta.slug)) || (b && b.name) || ag;
      var keepName = !!(sua && b.name && (b.agent || {}).slug === ag);
      var ten = keepName ? b.name : partnerName;
      // Hai lớp, cố ý: ô tick ở đây để chủ ĐỌC, và server vẫn tự chặn lần nữa nên gỡ ô này bằng devtools
      // cũng không nâng được quyền hay mở bot ra cho mọi người.
      if (mucCua(muc).can_xac_nhan && !(ack && ack.checked)) {
        return alert(window.t("cb.can_ack", { muc: mucCua(muc).nhan }));
      }
      if (muc === "full" && !confirm(window.t("cb.xn_full", { ten: ten }))) return;
      var co = coNhomForm();
      var the = giaTri("cbAud") || "nhom";
      if (!co && (the === "all" || the === "auto")) the = "nhom";
      // Thẻ Tự động hóa tất cả lưu xuống thành audience=all + reply_when=auto, không thêm giá trị mới ở server.
      var aud = the === "auto" ? "all" : the;
      if (aud === "all" && !(sua && b.audience === "all") && !box.querySelector("#cbAckAud").checked) {
        return alert(window.t("cb2.can_ack_aud"));
      }
      function ds(loai) {
        return Object.keys(chon[loai]).filter(function (k) { return chon[loai][k]; });
      }
      var gioTu = ((box.querySelector("#cbGioTu") || {}).value || "").trim();
      var gioDen = ((box.querySelector("#cbGioDen") || {}).value || "").trim();
      if (!byDay.checked && !gioTu !== !gioDen) return alert(window.t("cb.gio_thieu"));
      var dutyTz = ((box.querySelector("#cbGioTz") || {}).value || "").trim();
      var duty = { tu: gioTu, den: gioDen, tz: dutyTz };
      if (byDay.checked) {
        duty = { week: Array.from(box.querySelectorAll("#cbWeek .cb-day"), function (row) {
          var inputs = row.querySelectorAll("input");
          return { tu: inputs[0].value, den: inputs[1].value };
        }), tz: dutyTz };
        if (duty.week.some(function (d) { return !d.tu !== !d.den; })) return alert(window.t("cb.gio_thieu"));
      }
      var wait = box.querySelector("#cbWaitMinutes");
      if (!wait.validity.valid) return alert(window.t("cb.wait_invalid"));
      if (+wait.value && !duty.tu && !(duty.week || []).some(function (d) { return d.tu; })) {
        return alert(window.t("cb.wait_needs_hours"));
      }
      if (+wait.value) duty.wait_minutes = +wait.value;
      var nhuong = ((box.querySelector("#cbNhuongTay") || {}).value || "").trim();
      if (nhuong !== "" && !(/^\d+$/.test(nhuong) && +nhuong <= 240)) return alert(window.t("cb.nhuong_tay_sai"));
      var quiet = ((box.querySelector("#cbQuietWait") || {}).value || "").trim();
      if (quiet !== "" && !(/^\d+$/.test(quiet) && +quiet <= 60)) return alert(window.t("cb.quiet_wait_sai"));
      // Both blank = the default (3 to 10); otherwise two whole numbers 0-60, the first not above the second.
      var dMin = ((box.querySelector("#cbDelayMin") || {}).value || "").trim();
      var dMax = ((box.querySelector("#cbDelayMax") || {}).value || "").trim();
      var isSeconds = function (v) { return /^\d+$/.test(v) && +v <= 60; };
      if ((dMin || dMax) && !(isSeconds(dMin) && isSeconds(dMax) && +dMin <= +dMax)) return alert(window.t("cb.reply_delay_sai"));
      var delay = dMin || dMax ? dMin + "-" + dMax : "";
      var bell = ((box.querySelector("#cbBellGap") || {}).value || "").trim();
      if (bell !== "" && !(/^\d+$/.test(bell) && +bell <= 240)) return alert(window.t("cb.bell_gap_sai"));
      if (excRows.some(function (e) { return e.cho_giay != null && !(e.cho_giay >= 0 && e.cho_giay <= 60 && e.cho_giay % 1 === 0); })) {
        return alert(window.t("cb.ngoai_le_sai"));
      }
      // Same rule as the server: an exception that RAISES a chat to Can write or Full power needs a conscious yes,
      // and only that yes sends the exception's own flag (`xac_nhan_ngoai_le`), separate from the bot-level one.
      var hang = { suggest: 0, read_docs: 1, auto: 2, full: 3 }, truoc = {};
      ((sua && b.ngoai_le) || []).forEach(function (e) { truoc[excKey(e)] = e.muc_quyen; });
      var nang = excRows.filter(function (e) {
        var k = excKey(e);
        return hang[e.muc_quyen] >= 2 && hang[e.muc_quyen] > (truoc[k] in hang ? hang[truoc[k]] : -1);
      });
      // People and groups are asked apart: raising a group hands the level to every member, a wider yes than one person.
      var listOf = function (kind) {
        return nang.filter(function (e) { return excKind(e) === kind; })
          .map(function (e) { return (e.ten || e.chat_id) + ": " + mucCua(e.muc_quyen).nhan; }).join(", ");
      };
      var raisedPeople = listOf("private"), raisedGroups = listOf("group");
      if (raisedPeople && !confirm(window.t("cb.xn_ngoai_le", { ds: raisedPeople }))) return;
      if (raisedGroups && !confirm(window.t("cb.xn_ngoai_le_group", { ds: raisedGroups }))) return;
      // Không tài khoản nào đứng được trong nhóm thì gửi danh sách nhóm rỗng: bản ghi mang một danh
      // sách nhóm không bao giờ dùng tới là một lời hứa suông nằm lại trong dữ liệu.
      var chung = { name: ten, agent_slug: ag, agent_brain: br, brain: br,
                    nguon_tra_loi: "agent", muc_quyen: muc, xac_nhan_rui_ro: "1",
                    audience: aud, people: ds("private").join("\n"),
                    groups: co ? ds("group").join("\n") : "",
                    reply_when: co ? (the === "auto" ? "auto" : (giaTri("cbRw") || "mention")) : "mention",
                    account_ids: ids.join(","),
                    gio_truc: duty.week || gioTu ? JSON.stringify(duty) : "",
                    nhuong_tay_phut: nhuong, bell_gap_min: bell, ngoai_le: JSON.stringify(excRows),
                    nhan_ket_ban: coZaloCaNhan() && (box.querySelector("#cbNhanKetBan") || {}).checked ? "1" : "0",
                    group_typing: (box.querySelector("#cbGroupTyping") || {}).checked === false ? "0" : "1",
                    escalate_private: (box.querySelector("#cbEscPrivate") || {}).checked ? "1" : "0",
                    quota_fallback: (box.querySelector("#cbQuotaFallback") || {}).checked ? "1" : "0",
                    quiet_wait_s: quiet,
                    reply_delay_s: delay,
                    pancake_only_labels: JSON.stringify(box.querySelector("#cbPancakeOnly").value.split(",")),
                    skip_labels: coZaloCaNhan() ? tagLuu() : "[]" };
      if (sua && !keepName) chung.old_name_as_alias = "1";
      if (nang.length) chung.xac_nhan_ngoai_le = "1";
      try {
        if (sua) {
          await api("/chatbots/" + encodeURIComponent(b.id) + "/update", { method: "POST", body: fd(chung) });
        } else {
          await api("/chatbots", { method: "POST", body: fd(chung) });
        }
      } catch (e) { return alert(window.t("cb.loi_luu") + " " + e.message); }
      dong();
      tai();
    }
  }

  // Tab Kênh bấm "Tạo bot trực" trên một tài khoản: mở form với tài khoản đó tích sẵn. Đợi
  // trang nạp xong danh sách kênh (tai) rồi mới mở, để ô chọn có đủ dữ liệu.
  document.addEventListener("javis:chatbot-new", function (e) {
    var aid = (e.detail || {}).account_id;
    doiNap(function () { moForm(null, { account_id: aid }); });
  });

  // Chatbot v5 (2026-10-28): "Open the settings of bot X" in a chat's Info panel. The bot of a chat may belong to another
  // brain than the one open (this page only loads the open brain's bots); then say so instead of opening nothing.
  document.addEventListener("javis:chatbot-open", function (e) {
    var id = (e.detail || {}).bot_id;
    if (!id) return;
    var lan = 0;
    (function thu() {
      var b = _bots.filter(function (x) { return x.id === id; })[0];
      if (b && _kenhDS.length) return moForm(b);
      if (lan++ > 20) return b ? moForm(b) : alert(window.t("ib.bot_other_brain"));
      setTimeout(thu, 150);
    })();
  });

  // (0.62.2 đã bỏ tay bắt "javis:chatbot-edit" ở đây. Tab Kênh từng bấm Xoá là nhảy sang đây
  // mở form Sửa của con bot đang giữ tài khoản, nhưng trang này chỉ nạp bot của BRAIN ĐANG MỞ
  // còn tài khoản kênh thì toàn cục - nên với con bot ở brain khác, đường đó luôn kết thúc
  // bằng câu "đổi brain rồi thử lại" mà không nói đổi sang brain nào. Nay tab Tài khoản bot tự gỡ tài
  // khoản khỏi bot rồi xoá trong một lần hỏi, không phải đi vòng qua trang này nữa.)

  // Đợi trang nạp xong (kênh + danh sách bot) rồi mới mở form, để ô chọn có đủ dữ liệu. Bỏ cuộc
  // sau 3 giây: mở một form thiếu dữ liệu vẫn hơn là không mở gì và không nói gì.
  function doiNap(xong) {
    var cho = 0;
    (function thu() {
      if ((_kenhDS.length && _bots) || cho++ > 20) return xong();
      setTimeout(thu, 150);
    })();
  }

  window.JavisChatbots = { render: render };
  window.JavisMakerLine = makerLine;      // the bot account cards of conversations.js draw the same lines
})();
