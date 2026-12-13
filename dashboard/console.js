// ============================================
// JAVIS OS - Console layer (sidebar + router)
// Bọc ngoài cockpit: rail điều hướng + trang quản lý. KHÔNG sửa app.js.
// Đồ thị tự pause khi rời cockpit (qua window.__javisGraph). Alpine cho UI.
// Thêm trang mới = thêm 1 mục vào RAIL_ITEMS + 1 case trong renderPage().
// ============================================
(function () {
  "use strict";

  // Locale để định dạng số/ngày. Lấy từ i18n chứ KHÔNG khoá "vi-VN": người dùng đổi
  // ngôn ngữ giao diện thì ngày giờ phải đổi theo, nếu không thì nửa màn hình tiếng Anh
  // mà ngày vẫn dd/mm/yyyy kiểu Việt.
  const LOC = () => (window.JavisI18n && JavisI18n.locale()) || "vi-VN";
  // Cập nhật xong: tải lại khi máy chủ đã lên hẳn (freshness.js, 0.415.0), không thì trang mới mở ra giữa lúc nó còn
  // khởi động và kẹt với chữ mã khoá.
  const _taiLaiKhiSan = () => (window.JavisReloadWhenReady ? window.JavisReloadWhenReady() : location.reload());
  // ---- Khai báo các mục trên rail (mở rộng = thêm dòng ở đây) ----
  // type 'view' = render trong cview ; có launch() = nút mở overlay/modal sẵn có.
  const APP_VERSION = "0.4.3";   // fallback hiển thị tức thời; nguồn thật là /version (file VERSION)

  // Icon của TỪNG TRANG, khai MỘT LẦN ở đây. Cả thanh rail (ICON) lẫn tiêu đề
  // trang (VIEW_META) đều lấy từ bảng này, nên hai chỗ không bao giờ lệch nhau -
  // trước đây mỗi trang khai icon hai lần và đã lệch thật (Kanban trùng icon
  // với Tệp tin, Tài khoản trùng với Cài đặt).
  //
  // Giá trị là TÊN icon Lucide. Tra tên tại https://lucide.dev/icons/, thêm vào
  // dashboard/icons.manifest.json rồi chạy python tools/gen_icons.py.
  const VIEW_ICON = {
    // 2026-11-05 (owner): the graph page is named "Neural network" (Mạng nơ-ron), with Javis's own 2-3-2 network icon
    // (RIENG in icons.js, the owner picked it over Lucide's brain-circuit and network).
    home: "neural-net",
    chat: "message-circle",
    settings: "settings",
    workspace: "bot",
    // Nhóm chat team (0.140.0): nhiều trợ lý cùng một khung chat, cạnh trang Cộng sự.
    teams: "users",
    chatbots: "headset",
    conversations: "messages-square",
    skills: "puzzle",
    files: "folder-tree",
    selfimprove: "repeat",
    // 0.204.0: webhooks are their own page under Work (they were a section of the scheduled-jobs page).
    webhooks: "webhook",
    // 2026-11-05 (owner): no longer the same brain as the Brain group header; a brain with a cog = learning by itself.
    learn: "brain-cog",
    kanban: "square-kanban",
    // 0.422.0: the Tasks page (tasks.js) replaces Kanban and Scheduled under Work.
    tasks: "list-checks",
    terminal: "terminal",
    // The Browser page (browser-panel.js): a real Chromium on the Javis machine, shown here.
    browser: "globe",
    // </> chứ không phải "một file mã": trang này là chỗ SAI VIỆC cho engine trên một thư
    // mục, không phải chỗ mở một file. Ký hiệu </> ai nhìn cũng hiểu ngay là lập trình.
    coding: "code-xml",
    models: "cpu",
    channels: "send",
    mcp: "plug",
    plugins: "toolbox",
    packs: "package",
    logs: "scroll-text",
    account: "circle-user",
    usage: "chart-column",
    // Không phải "smile" của Lucide: trang Linh vật mang chính khuôn mặt linh vật (vành cam,
    // mắt liếc), xem RIENG trong dashboard/icons.js. Cái tab dẫn tới con pet mà không giống
    // con pet thì nó là tab duy nhất trong app nói sai về nơi nó dẫn tới.
    pet: "javis-pet",
    // "share-2" chu khong phai "link": nhan nhom "Ket noi" ngay trong cung mot rail da dung
    // ic("link"), nen de "link" o day la hai muc canh nhau deo y het nhau.
    share: "share-2",
    // 0.251.0: login vault, the owner's stored sign-ins (login-vault.js). 0.261.0: renamed Cookies, cookie icon.
    logins: "cookie",
    // The quick note box (quick-note.js), a launcher in Connections.
    quick_note: "square-pen",
  };
  // Cỡ icon rail do CSS lo (.rail-ico svg { width: 19px }), độ ưu tiên chọn tử
  // cao hơn .ic nên không cần truyền cỡ ở đây.
  const ICON = Object.fromEntries(
    Object.entries(VIEW_ICON).map(([id, name]) => [id, ic(name)])
  );

  // Icon cho TẦNG 1 (nhãn nhóm) - chỉ dùng ở header nhóm rail. Khoá theo `id` nhóm trong
  // RAIL_GROUPS, không theo tên nhóm: tên là chữ hiện ra, đã nằm ở từ điển (nav.group.*).
  const GICON = {
    bo_nao: ic("brain"),
    nang_luc: ic("lightbulb"),
    viec: ic("clipboard-check"),
    ket_noi: ic("link"),
    he_thong: ic("sliders-horizontal"),
  };
  // Icon nút thu/mở sidebar: kiểu "panel sidebar". Tĩnh, không xoay.
  const COLLAPSE_ICON = ic("panel-left");

  // Ba icon trạng thái dùng dày đặc trong file này (~80 chỗ). Khai sẵn thành
  // hằng cho câu ngắn và khỏi lặp lời gọi dài. ic() trả về chuỗi nên đây chỉ là
  // chuỗi hằng, ghép thoải mái.
  //
  // Khi chữ đi kèm là chuỗi TỪ SERVER thì đừng ghép tay: dùng Icons.warn(text)
  // hoặc Icons.ok(text) để chữ được escape. Ghép tay chỉ dành cho chữ tĩnh
  // hoặc chữ đã qua esc() rồi.
  const WARN_ICON = ic("triangle-alert", { cls: "ic-warn" });
  // Nút Cập nhật ngay CHỜ đến khi bản mới lên rồi tự tải lại. Docker qua Watchtower phải kéo cả
  // image mới, máy yếu hay mạng chậm mất vài phút; trước 0.85.9 trang bỏ cuộc sau 36 giây và báo
  // "có thể lỗi" dù việc cập nhật vẫn đang chạy, rồi tự tải lại lên bản mới ngay sau đó. Lỗi THẬT
  // thì server tự ghi vào /update/status (Watchtower báo lỗi, không có image mới, rollback) và
  // trang dừng ngay theo đó, nên chỉ hết 10 phút mà vẫn im mới coi là kẹt.
  const UPD_WAIT_MS = 10 * 60 * 1000;
  const UPD_LONG_MS = 45 * 1000;   // quá mốc này thì nói rõ là vẫn đang kéo, chưa phải lỗi
  const OK_ICON = ic("circle-check", { cls: "ic-ok" });
  const CHECK_ICON = ic("check", { cls: "ic-ok" });
  const SAVE_ICON = ic("save");
  const X_ICON = ic("x");

  // Nhãn rail lấy từ TỪ ĐIỂN (thư mục dashboard/i18n) chứ không viết cứng. `t()` suy biến về
  // tiếng Việt khi thiếu key, nên một bản dịch làm dở không bao giờ để lại key trần trên rail.
  const RAIL_ITEMS = [
    "home", "chat", "settings", "workspace", "teams", "skills", "chatbots", "conversations", "files",
    "terminal", "coding", "browser", "tasks", "webhooks", "learn", "models", "channels", "mcp", "plugins",
    "packs", "logs", "account", "usage", "logins", "pet", "share",
  ].map(id => ({ id, icon: ICON[id], get label() { return t(`page.${id}.label`); } }));
  // "Notes" in the Connections group is not a page: a click opens the quick note box of quick-note.js (a launcher;
  // go() sees `launch` and keeps the current view). The box is the lazy group "quicknote": the first click loads it.
  RAIL_ITEMS.push({ id: "quick_note", icon: ICON.quick_note, get label() { return t("qnote.rail"); },
    launch() {
      if (window.JavisQuickNote) window.JavisQuickNote.toggle();
      else if (window.JavisNapCham) window.JavisNapCham.goi("quicknote", () => window.JavisQuickNote && window.JavisQuickNote.toggle());
    } });

  // ---- Gom rail thành nhóm theo chức năng (dễ tìm hơn danh sách phẳng 18 mục) ----
  // Nhóm cuối (foot:true) được ghim xuống ĐÁY rail; các nhóm còn lại cuộn ở giữa.
  // Thứ tự & thành viên đổi ở đây; RAIL_ITEMS vẫn là nguồn icon/label + tra cứu cho go().
  const RAIL_GROUPS = [
    // `id` là tên máy đọc của nhóm, dùng cho lệnh bằng lời (`javis_ui` action open_group).
    // Nhãn đổi theo ngôn ngữ nên KHÔNG dùng nhãn làm khoá tra cứu được.
    // Nhóm "Trợ lý" đã BỎ ở 0.58.0: nó chỉ chứa Đồ thị + Trò chuyện, mà cả hai đều là cách
    // NHÌN vào chính bộ não (đồ thị là khoang não, trò chuyện là nói với bộ não đó), nên
    // đứng thành một tầng riêng ngang hàng với Bộ não là thừa một bậc. Hai mục dồn xuống
    // "Bộ não" và đứng đầu nhóm, vì đó là hai trang được mở nhiều nhất.
    // 2026-12-13 (owner): Work (the daily pages) first, share under Brain, Webhooks under Connections, System at the foot.
    // 0.61.0: Chatbot gộp vào trang Hội thoại (tab thứ ba); id "chatbots" giữ làm bí danh
    // (lệnh nói "mở chatbot", bookmark cũ) và được navigateTo đổi hướng sang tab đó.
    { id: "viec", get label() { return t("nav.group.viec"); },        icon: GICON.viec,        ids: ["tasks", "workspace", "teams", "conversations"] },
    { id: "bo_nao", get label() { return t("nav.group.bo_nao"); },      icon: GICON.bo_nao,      ids: ["home", "files", "learn", "share"] },
    // 0.347.0: the "Code" group is gone (owner, 27/10/2026): every chat now works in a folder and
    // can code, so a separate Coding area is redundant. Terminal lives here; Coding stays a real
    // page (old links, voice commands) but is hidden from the rail, see RAIL_AN.
    { id: "nang_luc", get label() { return t("nav.group.nang_luc"); },    icon: GICON.nang_luc,    ids: ["skills", "plugins", "terminal", "browser"] },
    { id: "ket_noi", get label() { return t("nav.group.ket_noi"); },     icon: GICON.ket_noi,     ids: ["mcp", "packs", "channels", "logins", "webhooks"] },
    { id: "he_thong", get label() { return t("nav.group.he_thong"); },    icon: GICON.he_thong,    ids: ["models", "settings", "account"], foot: true },
  ];
  // Quick note joins Connections from its own line, so a release that reorders the groups above never meets a
  // local edit of their lines (each such edit stopped the Update button with a merge conflict).
  (RAIL_GROUPS.find(g => g.id === "ket_noi") || RAIL_GROUPS[RAIL_GROUPS.length - 1]).ids.push("quick_note");
  // Each group folds on its own (2026-12-13; before, one at a time). A fold by hand is saved by group id.
  const RAIL_OPEN_KEY = "javis_rail_open";
  const RAIL_OPEN_DEFAULT = ["viec", "bo_nao"];
  function railOpenSaved() {
    try { return JSON.parse(localStorage.getItem(RAIL_OPEN_KEY)) || {}; } catch (e) { return {}; }
  }
  const railGroupByLabel = (label) => RAIL_GROUPS.find(g => g.label === label);
  const RAIL_BY_ID = Object.fromEntries(RAIL_ITEMS.map(i => [i.id, i]));
  // Rows that stand ALONE at the very top of the rail, outside every group: no header, never folded, always on screen.
  // 2026-11-05 (owner): "phần trò chuyện tách luôn ra làm mục đầu tiên". Not a group, so voice commands that open a
  // group (ui_targets.GROUPS) never see it; opening the page itself works as before.
  const RAIL_TOP = ["chat"];

  // Trang CÓ THẬT nhưng KHÔNG hiện trên thanh bên. Bỏ hẳn khỏi `RAIL_ITEMS` thì không dùng
  // được, vì đó mới là nguồn icon và nhãn; nên chỗ ẩn nằm ở đây.
  //
  // Rỗng từ 0.55.37. Trước đó Javis Store bị ẩn với lý do "nó không phải một chức năng ngang
  // hàng với Trợ lý hay Kỹ năng, đường vào đúng là cái tab trên chính trang bạn đang đứng".
  // Lập luận đó đúng khi kho chỉ có vài gói và ai cũng tới nó từ một trang năng lực. Nó sai
  // ngay khi kho thành chỗ chứa PHẦN LỚN kết nối của Javis (0.55.36 dọn 16 khuôn ra kho):
  // một người mới cài, chưa đấu gì, không có trang nào để mà bấm tab - họ cần thấy lối vào
  // ngay trên thanh bên. Chủ dự án yêu cầu đưa ra, và đặt cạnh Kết nối.
  //
  // "chatbots" (0.61.0): trang Chatbot gộp vào trang Hội thoại làm tab thứ ba. Id còn đó để
  // lệnh nói / bookmark cũ đi tới đúng tab, nhưng không còn là một mục trên thanh bên.
  // Các id cũ vẫn dùng được qua lệnh UI và lối tắt, nhưng mở tab trong Cài đặt.
  // "coding" (0.347.0): coding happens in any chat with a folder attached, so the Coding page left
  // the rail with the Code group; its id still opens it.
  const RAIL_AN = new Set(["chatbots", "usage", "pet", "logs", "coding"]);
  // Trả về [{label, foot, items:[...]}], bỏ id không tồn tại. Mục nào chưa xếp nhóm → dồn vào "Khác".
  // Team members (2026-11-30, server/team_members.py): the pages each role opens, kept in step with PAGES there. The
  // server sets window.JavisMember in the page itself for a member session; the owner never has it. The server refuses
  // everything else anyway; this only keeps the screen from offering doors that answer 403.
  const MEMBER_PAGES = {
    admin: ["conversations", "tasks", "files", "skills", "chat", "workspace", "teams", "plugins", "webhooks", "mcp", "packs", "channels", "logins", "models", "settings", "share", "account"],
    manager: ["conversations", "tasks", "files", "skills", "account"],
    staff: ["conversations", "tasks", "files", "account"],
    viewer: ["conversations", "tasks", "files", "account"],
  };
  // The owner ticks the pages of each member (Account > Members); the server sends them in
  // window.JavisMember.pages. Without a list the role's defaults apply.
  function memberPages() {
    const me = window.JavisMember || {};
    if (Array.isArray(me.pages)) return me.pages.concat(["account"]);
    return MEMBER_PAGES[me.role] || ["account"];
  }
  // The page a member lands on when `id` is asked for: `id` when their role opens it, else their first page.
  function memberPageFor(id) { const list = memberPages(); return list.includes(id) ? id : list[0]; }
  function railGroups() {
    if (typeof window !== "undefined" && window.JavisMember) {
      return [{ label: "solo:member", icon: "", foot: false, solo: true,
        items: memberPages().map(id => RAIL_BY_ID[id]).filter(Boolean) }];
    }
    const seen = new Set(RAIL_TOP);
    const top = RAIL_TOP.map(id => RAIL_BY_ID[id]).filter(Boolean);
    const groups = RAIL_GROUPS.map(g => {
      const items = (g.ids || [])
        .map(id => { seen.add(id); return RAIL_AN.has(id) ? null : RAIL_BY_ID[id]; })
        .filter(Boolean);
      return { label: g.label, icon: g.icon || "", foot: !!g.foot, items };
    }).filter(g => g.items.length);
    // Mục chưa xếp nhóm cũng phải đi qua RAIL_AN. Thiếu chỗ này là một lỗi thật, sống từ
    // 0.61.0 tới 0.62.4: `chatbots` nằm trong RAIL_AN nhưng KHÔNG nằm trong `ids` của nhóm
    // nào, nên `seen` không bao giờ chứa nó, nên nó rơi vào nhánh "dồn vào nhóm cuối" và
    // hiện ra ở cuối nhóm Hệ thống - đúng chỗ chẳng ai ngờ (chủ repo thấy 21/09). Chú thích
    // của RAIL_AN thì vẫn khẳng định nó đã bị ẩn.
    const rest = RAIL_ITEMS.filter(i => !seen.has(i.id) && !RAIL_AN.has(i.id));
    if (rest.length) {
      const foot = groups.find(g => g.foot);
      if (foot) foot.items.push(...rest); else groups.push({ label: t("nav.group.khac"), foot: false, items: rest });
    }
    // The top rows ride along as one headerless "solo" block, first in the list (index.html hides its header).
    if (top.length) groups.unshift({ label: "solo:" + RAIL_TOP.join(","), icon: "", foot: false, solo: true, items: top });
    return groups;
  }
  // Nhãn nhóm chứa một mục id (cho accordion: mở đúng nhóm của trang đang xem).
  function groupLabelOf(id) {
    if (RAIL_TOP.includes(id)) return "";   // a top row belongs to no group: leave the open group as it is
    if (["pet", "usage", "logs", "runtime"].includes(id)) id = "settings";
    const g = RAIL_GROUPS.find(gr => (gr.ids || []).includes(id));
    return g ? g.label : (RAIL_GROUPS.find(gr => gr.id === "bo_nao") || RAIL_GROUPS[0] || {}).label || "";
  }

  // icon lấy từ VIEW_ICON ở đầu file - đừng khai icon riêng ở đây, hai bảng
  // lệch nhau là lỗi đã xảy ra một lần rồi.
  // Tiêu đề + phụ đề của mỗi trang, lấy từ TỪ ĐIỂN. Dùng getter chứ không đọc `t()` một lần
  // lúc nạp: từ điển về bất đồng bộ, và đọc sớm thì mọi nhãn đóng băng ở giá trị lúc chưa có.
  //
  // `page.<id>.title` cho phép tiêu đề trang KHÁC nhãn trên rail khi cần (rail chật nên
  // "Việc", trang rộng nên "Việc (Kanban)"); thiếu key đó thì tự rơi về `page.<id>.label`.
  const VIEW_META = Object.fromEntries(["home", "chat", "settings", "workspace", "teams", "skills", "files", "terminal", "coding", "browser", "tasks", "webhooks", "chatbots", "conversations", "learn", "models", "channels", "mcp", "plugins", "packs", "logs", "account", "usage", "pet", "share", "logins"].map(id => [id, {
    icon: VIEW_ICON[id],
    get label() {
      const rieng = t(`page.${id}.title`);
      return rieng === `page.${id}.title` ? t(`page.${id}.label`) : rieng;
    },
    get sub() {
      const v = t(`page.${id}.sub`);
      return v === `page.${id}.sub` ? "" : v;
    },
  }]));

  // Trang tách từ Studio cũ - render container rồi gọi loader trong studio.js (window.JavisStudio).
  const STUDIO_PAGES = ["skills"];

  let _settings = null;
  let _renderGen = 0;         // token chống race: mỗi lần đổi trang tăng 1; render async cũ tự bỏ
  let _fmPending = null;       // { dir, file } - vị trí mở sẵn cho trang Tệp tin (khi bấm link file/thư mục trong chat)
  let _fmSauKhiDong = null;    // việc trang Tệp tin cần làm khi đóng trình sửa (nạp lại danh sách)
  let graphEnabled = true;
  const isNarrow = () => window.matchMedia("(max-width: 860px)").matches;
  // Màn hẹp KHÔNG còn tự tắt đồ thị (0.422.0). Lệnh tắt đó có từ trước khi đồ thị biết tự thôi vẽ lúc đứng yên
  // (autoPauseRedraw, 0.63.7). Từ 0.415.0 nó còn chạy ngay sau khi đồ thị dựng xong, tức là dừng TRƯỚC khung vẽ đầu
  // tiên, nên trên điện thoại khoang não trống trơn, chỉ còn tên các cụm (chủ repo báo 30/10/2026). Giờ đồ thị đứng
  // yên thì cũng không tốn gì, nên điện thoại chạy như máy tính; chỉ công tắc Đồ thị trong Cài đặt tắt được nó.
  const liteMode = () => !graphEnabled;

  const SECRET_ATTRS = 'type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false"';
  const esc = (s) => (s || "").toString().replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  // After an automatic rollback the updater keeps the failed start's error line (updater.record_startup_failure), so the
  // screen says why instead of only "the new version failed" (Python 3.15, 27/11/2026).
  const _updCause = (st) => (st && st.cause ? " " + esc(window.t("cs.upd_rb_cause")) + " <code>" + esc(st.cause) + "</code>." : "");
  // (i) button (info-tip.js, 0.214.0): long explanations hide behind it. Without info-tip.js
  // (Node tests) the text is drawn open so nothing is lost.
  const _infoLabel = () => (typeof window.t === "function" ? window.t("info.more") : "i");
  function infoBtn() { const J = typeof window !== "undefined" && window.JavisInfo; return J ? J.btn(_infoLabel()) : ""; }
  function infoBody(html) {
    const J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.body(html) : '<div class="info-body">' + html + "</div>";
  }
  function infoPair(html) {
    const J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.pair(html, _infoLabel()) : '<div class="info-body">' + html + "</div>";
  }
  // Chỉ cho link http(s) HOẶC đường dẫn cùng origin (chặn javascript:/data: XSS); dùng kèm
  // esc() khi nhúng vào href.
  //
  // Vì sao phải nhận cả đường dẫn tương đối: catalog có connector trỏ guide_url vào trang tự
  // host, ví dụ "/static/docs/substack.html". Luật cũ chỉ nhận ^https?:// nên nó biến thành
  // "#" - link Hướng dẫn của Substack đã chết âm thầm. Và khi gói của người khác cấp được
  // guide_url thì chỗ này thành cửa XSS, nên phải siết cùng lúc với việc nới.
  //
  // "//evil.com" bị CHẶN có chủ ý: trình duyệt hiểu nó là protocol-relative, tức link ra
  // ngoài, chứ không phải đường dẫn nội bộ. Chỉ nhận đúng MỘT dấu gạch mở đầu.
  const safeHref = (u) => {
    const s = (u || "").toString().trim();
    if (/^https?:\/\//i.test(s)) return s;
    if (/^\/(?!\/)/.test(s)) return s;
    return "#";
  };
  const _shield = (on) => on
    ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V5l8-3z"/><path d="M9 12l2 2 4-4"/></svg>'
    : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V5l8-3z"/></svg>';
  const body = () => document.getElementById("cviewBody");

  /** Phân trang phía client cho các khung nhật ký: tải một lần rồi lật trang tại chỗ.
   *
   * Dùng chung cho nhật ký loop (trang Việc định kỳ), nhật ký học + commit học (trang Tự học)
   * và bảng "Lượt gần nhất" (trang Tiết kiệm). Trước đây chỉ trang Việc định kỳ có, viết
   * thẳng trong hàm render của nó; hai trang kia thì cắt cứng ở 10 và 12 mục. Chép khối đó
   * ra thành bản thứ hai và thứ ba là ba bản trôi lệch nhau ngay lần sửa đầu tiên.
   *
   * KHÔNG dùng cuộn vô hạn: mấy khung này nằm GIỮA trang còn nội dung phía dưới, cuộn vô hạn
   * sẽ nuốt luôn đường xuống phần đó.
   *
   * @param box       node chứa (bị ghi đè innerHTML)
   * @param items     mảng đã sắp sẵn, mới nhất trước
   * @param perPage   số mục mỗi trang
   * @param renderPage  (mảng con) -> chuỗi HTML, HOẶC một Node/DocumentFragment. Khung nhật
   *   ký dựng bằng chuỗi; danh sách có nút bấm (trang Kỹ năng) phải dựng bằng node, vì gắn
   *   handler qua chuỗi HTML thì mỗi lần lật trang lại phải đi dò lại từng nút mà nối.
   * @param emptyHtml HTML hiện khi không có mục nào
   * @param opts      tuỳ chọn: { page, onPage }. `page` = trang mở ra (đếm từ 0), `onPage(p)`
   *   báo lại mỗi lần lật để nơi gọi nhớ trang. Trang Kỹ năng cần cái này: vẽ lại danh sách
   *   sau khi bật/tắt một skill mà quay về trang 1 thì người đang ở trang 3 phải lật lại từ đầu.
   */
  function pager(box, items, perPage, renderPage, emptyHtml, opts) {
    if (!box) return;
    const all = items || [];
    if (!all.length) { box.innerHTML = emptyHtml || `<div class="dim" style="color:var(--text3)">${window.t("common.none")}</div>`; return; }
    const pages = Math.max(1, Math.ceil(all.length / perPage));
    let page = (opts && opts.page) || 0;
    const draw = () => {
      page = Math.min(Math.max(0, page), pages - 1);
      if (opts && typeof opts.onPage === "function") opts.onPage(page);
      const nav = pages > 1 ? `<div class="jv-pager">
          <button class="s-btn-ghost" data-pg="prev"${page === 0 ? " disabled" : ""}>← ${window.t("cs.pager_prev")}</button>
          <span class="jv-pager-n">${window.t("cs.pager_info", { trang: page + 1, tong: pages, so: all.length })}</span>
          <button class="s-btn-ghost" data-pg="next"${page >= pages - 1 ? " disabled" : ""}>${window.t("cs.pager_next")} →</button>
        </div>` : "";
      const ruot = renderPage(all.slice(page * perPage, page * perPage + perPage));
      if (ruot && ruot.nodeType) {
        box.innerHTML = "";
        box.appendChild(ruot);
        if (nav) box.insertAdjacentHTML("beforeend", nav);
      } else {
        box.innerHTML = (ruot || "") + nav;
      }
      const p = box.querySelector('[data-pg="prev"]'), n = box.querySelector('[data-pg="next"]');
      if (p) p.onclick = () => { page--; draw(); };
      if (n) n.onclick = () => { page++; draw(); };
    };
    draw();
  }
  // Cho các module khác (studio.js - trang Kỹ năng) dùng chung, thay vì đẻ bản phân trang
  // thứ hai rồi hai bản trôi lệch nhau ngay lần sửa đầu.
  window.JavisPager = pager;

  // ---- Điều khiển graph: chỉ chạy khi đang ở cockpit + không lite + không mở Studio ----
  function recomputeGraph() {
    // Về tới màn chính = lúc trả nợ những việc app.js đã HOÃN khi đổi brain (đồ thị, số ký ức,
    // số cộng sự, cờ vault). Gọi TRƯỚC khi hỏi `g` vì nợ vẫn phải trả kể cả khi không có đồ
    // thị nào để đánh thức (máy yếu / chế độ lite), và nó tự kiểm "đang ở màn chính chưa".
    const active = window.Alpine ? Alpine.store("nav").active : "home";
    if (active === "home") { try { if (window.JavisCockpit) window.JavisCockpit.veManChinh(); } catch (e) {} }
    const g = window.__javisGraph;
    if (!g) return;
    const studioOpen = !!document.getElementById("studio")?.classList.contains("open");
    const shouldRun = !liteMode() && active === "home" && !studioOpen;
    if (shouldRun) g.wake(); else g.pause();
  }
  window.JavisRecomputeGraph = recomputeGraph;

  // ---- Chuyển trang (có View Transition cho mượt) ----
  // Hook "rời trang": trang nào mượn DOM dùng chung (vd tab Trò chuyện mượn khung chat của
  // cockpit) đặt _pageLeave để TRẢ node về chỗ cũ TRƯỚC khi cviewBody bị ghi đè / cview bị ẩn.
  let _pageLeave = null;
  // Unsaved-changes guard (mascot menu, pet-menu.js): a function returning the question to ask, or "" when nothing
  // is pending. One at a time; the card that set it clears it. Checked on every page or settings tab change, and by
  // the browser before a reload or close.
  let _leaveGuard = null;
  function _leaveOk() {
    let msg = "";
    try { msg = _leaveGuard ? _leaveGuard() : ""; } catch (e) { msg = ""; }
    if (!msg) return true;
    if (!confirm(msg)) return false;
    _leaveGuard = null;
    return true;
  }
  if (typeof window !== "undefined") {
    window.JavisLeaveGuard = {
      set(fn) { _leaveGuard = typeof fn === "function" ? fn : null; },
      clear(fn) { if (!fn || _leaveGuard === fn) _leaveGuard = null; },
      ok: _leaveOk,
    };
    window.addEventListener("beforeunload", (e) => {
      let msg = "";
      try { msg = _leaveGuard ? _leaveGuard() : ""; } catch (er) { msg = ""; }
      if (msg) { e.preventDefault(); e.returnValue = msg; }
    });
  }
  // Trang cũ đã gộp đi đâu. Giữ bảng này thay vì xoá trắng: người dùng có bookmark, có nút
  // trong chat, và có thói quen. Bấm vào một id đã biến mất mà không có chỗ đáp là màn hình
  // trắng không giải thích gì.
  // Trang Trợ lý và Quy trình gộp thành Cộng sự ở 0.59.0; ai bấm nút cũ trong chat hay
  // bookmark vẫn tới nơi.
  // 0.422.0: Kanban and Scheduled became the Tasks page; the old Scheduled link opens its Recurring list.
  const TRANG_GOP = { runtime: "usage", agents: "workspace", workflows: "workspace", kanban: "tasks", selfimprove: "tasks" };
  // The page a `#p=<page id>` deep link opens (issue 1346), or "" when the hash is not one. Known ids are the rail's
  // (RAIL_ITEMS, hidden pages included) and the old ids above, which navigateTo sends on (kanban -> tasks). An
  // unknown id gives "" and the link is ignored quietly. Own keys only: "constructor" is not a page.
  function deepLinkPage(hash) {
    const m = /^#p=([A-Za-z0-9_-]+)$/.exec(String(hash == null ? "" : hash));
    if (!m) return "";
    const id = m[1].toLowerCase();
    const has = (o) => Object.prototype.hasOwnProperty.call(o, id);
    if (has(RAIL_BY_ID) && RAIL_BY_ID[id].launch) return "";   // a launcher (quick_note) is not a page
    return has(RAIL_BY_ID) || has(TRANG_GOP) ? id : "";
  }
  // `#task=<id>` names one item of the Tasks page: k:<Kanban job>, r:<reminder> or m:<one of the owner's own tasks>,
  // the same ids tasks.js gives its rows. Anything else is not a task link.
  function deepLinkTask(hash) {
    const m = /^#task=([kmr]:[\w.-]{1,80})$/.exec(String(hash == null ? "" : hash));
    return m ? m[1] : "";
  }
  // `#ht=<id>` names one conversation of the Inbox (Hộp thư), so a report about a customer can carry a button that opens
  // that chat. Only a plain positive number counts.
  function deepLinkConv(hash) {
    const m = /^#ht=([1-9][0-9]{0,11})$/.exec(String(hash == null ? "" : hash));
    return m ? parseInt(m[1], 10) : 0;
  }
  // conversations.js loads lazily: go to its page, wait (up to ~15 s) until it is there, then open the chat.
  async function openConvLink(id) {
    Alpine.store("nav").go("conversations");
    for (let i = 0; i < 150; i++) {
      const C = window.JavisConversations;
      if (C && typeof C.mo === "function") { C.mo({ tab: "inbox", conv: id }); return true; }
      await new Promise(r => setTimeout(r, 100));
    }
    return false;
  }
  // Open the Tasks page, then that item. tasks.js loads lazily, so wait (up to ~15 s: a slow VPS or a phone on a weak line) until it has its data. An id
  // this brain does not have leaves the reader on the Tasks page with a line saying so, never on a blank screen.
  async function openTaskLink(id) {
    Alpine.store("nav").go("tasks");
    for (let i = 0; i < 150; i++) {
      const nv = window.JavisTasks;
      if (nv && typeof nv.ready === "function" && nv.ready() && typeof nv.openItem === "function") {
        let shown = false;
        try { shown = await nv.openItem(id); } catch (e) {}
        if (!shown) toast(t("nv.link_missing"), true);
        return shown;
      }
      await new Promise(r => setTimeout(r, 100));
    }
    return false;
  }
  const TRANG_CUOI_KEY = "javis_last_page";
  function khoiPhucTrang() {
    let id = "home";
    try {
      const saved = localStorage.getItem(TRANG_CUOI_KEY);
      const resolved = TRANG_GOP[saved] || saved;
      if (resolved === "chat" || resolved === "workspace") id = resolved;
    } catch (e) {}
    const store = Alpine.store("nav");
    store.openGroup = groupLabelOf(id) || groupLabelOf("home");   // Chat stands alone: keep the Brain group open
    navigateTo(id);
  }
  function navigateTo(id) {
    // A team member never lands on a page their role cannot open (team-members.js).
    if (window.JavisMember) id = memberPageFor(id);
    // Trang Chatbot là TAB của trang Hội thoại từ 0.61.0: nhớ tab rồi đi tới trang đó.
    if (id === "chatbots") {
      if (window.JavisConversations && window.JavisConversations.chonTab) window.JavisConversations.chonTab("bot", true);
      else _tabHoiThoaiCho = "bot";
      id = "conversations";
    }
    if (id === "selfimprove") { try { localStorage.setItem("javis.nv.view", "rep"); } catch (e) {} }
    id = TRANG_GOP[id] || id;
    const store = Alpine.store("nav");
    const oldTab = { pet: "pet", usage: "usage", logs: "updates" }[id];
    let tab = oldTab || (id === "settings" ? arguments[2] || "general" : null);
    if (tab && !["general", "voice", "pet", "usage", "updates"].includes(tab)) tab = "general";
    if (oldTab) id = "settings";
    if (store.active === id && (!tab || store.settingsTab === tab)) return;
    // A page holding unsaved edits (the mascot menu card) asks first: OK drops them, Cancel stays on the page.
    if (window.JavisLeaveGuard && !window.JavisLeaveGuard.ok()) return;
    const swap = () => {
      const leave = _pageLeave; _pageLeave = null;
      if (leave) { try { leave(); } catch (e) {} }   // dọn trang cũ trước khi thay nội dung
      // (Trước 0.12.4 ở đây còn một nhát thu lớp chat phóng to. Lớp nổi đó đã bỏ - phóng to
      // giờ là chuyển hẳn sang trang Trò chuyện, và _pageLeave ở trên đã trả node về HUD.)
      store.active = id;
      if (tab) store.settingsTab = tab;
      // Chỉ nhớ hai khung hội thoại. Ghé Cài đặt, Cập nhật hay Đồ thị không làm mất
      // nơi đang nói chuyện; chưa từng mở hội thoại thì lần đầu vẫn vào Đồ thị.
      if (id === "chat" || id === "workspace") {
        try { localStorage.setItem(TRANG_CUOI_KEY, id); } catch (e) {}
      }
      // Về nơi có hiển thị model thì làm mới, phòng khi model bị đổi bằng đường khác
      // (trang Models, Cài đặt nhanh, hoặc chỉnh tay settings).
      if (id === "home" || id === "chat") refreshModelUi();
      // Nút điều khiển cockpit (cài đặt, giọng nói, làm mới) chỉ hiện ở trang Javis, không hiện navbar trang quản lý
      document.body.classList.toggle("in-console", id !== "home");
      // Rời trang Cài đặt → cất #quickSet về holder TRƯỚC khi cviewBody bị ghi đè (giữ node + handler).
      if (id !== "settings") parkQuickSet(true);
      if (id !== "home") renderPage(id);
      recomputeGraph();
    };
    // The page changes at once, with no cross-fade (2026-12-13). A View Transition on the document made the browser
    // restyle every element of the app twice and hold the new page back until its snapshots were taken. Measured on a
    // simulated phone (CPU slowed 4 times, 16 page changes): 490 ms until the new page was settled with the
    // transition, 76 ms without, and three times fewer long tasks. Making the fade shorter changed nothing (505 ms at
    // 0.1 s): the cost is the snapshot, not the fade. tests/js/test_page_switch_instant.js keeps it out.
    swap();
  }

  // `#L66`, `#L66-L75`, `#L66-75`, `#L66C3-L70C1` at the end of a file link (issue 1390). Not a heading anchor.
  const LINE_SUFFIX_RE = /#L\d+(?:C\d+)?(?:-L?\d+(?:C\d+)?)?$/i;

  // Mở trang Tệp tin ĐÚNG vị trí một file/thư mục (gọi từ link trong chat qua window.JavisOpenFiles,
  // hoặc từ deep-link #open=<đường-dẫn> khi mở ở tab trình duyệt mới). fullPath tương đối GỐC BRAIN
  // (đúng quy ước AI ghi trong chat); trang Tệp tin sẽ tự ghép tiền tố brain để ra path tương đối trần.
  function openFilesAt(fullPath) {
    const raw = String(fullPath == null ? "" : fullPath);
    const clean = raw.replace(/^\.?\//, "").replace(/\/+$/, "");
    const i = clean.lastIndexOf("/");
    const base = i >= 0 ? clean.slice(i + 1) : clean;
    const parent = i >= 0 ? clean.slice(0, i) : "";
    const isDir = /\/$/.test(raw) || (base !== "" && base.indexOf(".") < 0);   // gạch chéo cuối hoặc không có đuôi → thư mục
    _fmPending = isDir ? { dir: clean, file: "" } : { dir: parent, file: base };
    const active = window.Alpine ? Alpine.store("nav").active : "";
    if (active === "files") renderPage("files");   // đã ở trang Tệp tin → nạp lại để nhảy tới vị trí mới
    else navigateTo("files");
  }
  if (typeof window !== "undefined") window.JavisOpenFiles = openFilesAt;
  // Can the docked editor (#noteEditor) be seen from the page open now? It shows in its own place on the main screen, in
  // the file list of the Files page (#fmEdit), and in the [data-ne-host] frame of a page that hosts it (Chat, Partners,
  // Coding, Teams). Any other page covers the main screen, so opening the docked editor there happened out of sight:
  // a click on a file link in a team chat did nothing anyone could see (owner, 2026-11-15). Those pages get the popup
  // editor (file-editor.js) instead, so a page added later without a frame still opens the file.
  function _neCanDock() {
    let active = "home";
    try { active = (window.Alpine && Alpine.store("nav").active) || "home"; } catch (e) {}
    if (active === "home") return true;
    const cls = document.body.classList;
    if (cls.contains("on-files")) return !!document.getElementById("fmEdit");
    return (cls.contains("on-chat") || cls.contains("on-teams")) && !!document.querySelector("[data-ne-host]");
  }
  // Bấm một đường dẫn vault: file SỬA ĐƯỢC thì mở thẳng TRÌNH SỬA, còn lại mới về trang Tệp tin.
  //
  // Vì sao gom vào một hàm: cùng một link trong chat có HAI đường đi tới đây - cú bấm thường
  // (chat-render.js bắt được, gọi moFileVault) và deep-link `#open=` (Ctrl/chuột giữa mở tab
  // mới, hoặc tải lại trang khi hash còn đó). Trước bản này đường thứ hai đổ thẳng vào
  // openFilesAt, nên cùng một file .html lúc thì mở ra sửa được lúc thì quăng người dùng về
  // thư mục - đúng cái "thi thoảng nó vẫn bị gửi về folder" chủ repo báo (2026-08-13). Một
  // quyết định, mọi người gọi chung.
  function openVaultPath(fullPath) {
    fullPath = _goFileUri(fullPath);
    // `agents/x.md#L66-L75` (issue 1390): an IDE line suffix, same rule as chat-render.js splitLineSuffix. Kept on,
    // the extension read ".md#l66-l75" and the click fell through to the Files page looking for that literal name.
    if (fullPath != null) fullPath = String(fullPath).replace(LINE_SUFFIX_RE, "");
    const raw = String(fullPath == null ? "" : fullPath);
    const clean = raw.replace(/^\.?\//, "").replace(/\/+$/, "");
    const base = clean.split("/").pop();
    // Không có dấu chấm trong tên = thư mục, cùng luật với openFilesAt và chat-render.js.
    const laThuMuc = /\/$/.test(raw) || !base || base.indexOf(".") < 0;
    const duoi = base.indexOf(".") >= 0 ? "." + base.split(".").pop().toLowerCase() : "";
    if (!laThuMuc && VT_TEXT_EXTS.includes(duoi)) {
      // Màn rộng: trình sửa đính bên cây. Màn hẹp: modal của file-editor.js - ở đây người dùng
      // bấm ĐÚNG một file nên đừng chặn như nhánh node đồ thị.
      // A page with no place for the docked editor (see _neCanDock) also gets the popup.
      if (!isNarrow() && _neCanDock() && typeof window.JavisOpenNote === "function") {
        window.JavisOpenNote(clean); return;
      }
      if (typeof window.JavisEditFile === "function") { window.JavisEditFile(clean); return; }
    }
    // ẢNH: mở LIGHTBOX ngay tại chỗ. Trước 0.59.2 ảnh rơi xuống openFilesAt, tức là ĐỔI TRANG
    // sang Tệp tin - ở trang Cộng sự thì cú bấm đó ném người dùng ra khỏi cuộc trò chuyện đang
    // mở với trợ lý, chỉ để xem một tấm ảnh. Lightbox đã có sẵn nút Tải về và Mở tab mới nên
    // không mất đường nào cả. (Ảnh chèn thẳng trong chat đã đi lightbox từ trước, chat-render.js
    // bắt ở pha capture; nhánh này lo LINK trỏ tới ảnh và deep-link #open=.)
    if (!laThuMuc && VT_IMG_EXTS.includes(duoi) && window.JavisLightbox) {
      window.JavisLightbox.open(_vtRaw(clean), base); return;
    }
    openFilesAt(fullPath);
  }
  if (typeof window !== "undefined") window.JavisOpenVaultPath = openVaultPath;
  // Mở một CỘNG SỰ từ link trong chat: "agent|workflow:<slug>[:<mã phiên>]".
  // Có mã phiên thì mở đúng cuộc hội thoại đã chạy việc đó, không thì mở cuộc gần nhất.
  // Hai đường vào giống hệt link file: cú bấm thường (chat-render.js) và deep-link "#cs=".
  function moCongSu(spec) {
    const m = /^(agent|workflow):([^:]+)(?::(.+))?$/.exec(String(spec == null ? "" : spec).trim());
    // 2026-11-23: workspace.js is a lazy file, so "not loaded yet" is no longer "no such page": load, then open.
    if (!m || !(window.JavisWorkspace || window.JavisNapCham)) return false;
    _goiNhom("congviec", () => {
      if (!window.JavisWorkspace) return;
      window.JavisWorkspace.openCommand(m[1], m[2]).then((ok) => {
        if (ok && m[3] && window.JavisSessions) window.JavisSessions.open(m[3]);
      });
    });
    return true;
  }
  if (typeof window !== "undefined") window.JavisOpenCongSu = moCongSu;
  if (typeof window !== "undefined") window.JavisOpenConv = openConvLink;
  if (typeof window !== "undefined") window.JavisOpenTask = openTaskLink;
  // Mở note trong editor cây từ đường dẫn TƯƠNG ĐỐI GỐC BRAIN (như openNodePopup). Người gọi: click node
  // đồ thị (app.js onGraphNodeClick) VÀ wikilink [[..]] trong chat-render.js - đều truyền MỘT chuỗi path.
  // ĐỪNG gán đè hàm này bằng openNote thô: mất bước suy tên/đuôi file → note .md rơi nhánh "hãy tải về"
  // (đã dính ở 0.9.152).
  // Đường dẫn còn khoác giao thức file:// (link do Antigravity viết, 2026-09-09) thì gỡ về dạng
  // tương đối gốc brain trước, không thì tiền tố trần bị ghép thành "brains/x/file:///brains/x/..."
  // và server trả 404. Luật gỡ nằm ở chat-render.js (JavisFileRef); ở đây chỉ gọi lại.
  function _goFileUri(p) {
    const s = String(p == null ? "" : p);
    if (!/^file:/i.test(s)) return p;
    if (typeof window.JavisFileRef === "function") {
      const r = window.JavisFileRef(s);
      if (r && r.path) return r.path;
    }
    return s.replace(/^file:(?:\/\/[^/\\]*)?/i, "").replace(/^\/+/, "");
  }
  if (typeof window !== "undefined") window.JavisOpenNote = function (brainRel) {
    brainRel = _goFileUri(brainRel);
    if (!brainRel) return;
    // Trên điện thoại KHÔNG mở trình sửa: node trên đồ thị quá nhỏ nên chạm gần như luôn
    // trúng nhầm note, và trình sửa mở ra rồi thì thanh nút tràn khỏi màn hẹp nên khó thoát.
    // Mở nhầm một note rồi mắc kẹt trong đó tệ hơn hẳn là không mở.
    if (isNarrow()) {
      if (window.JavisToast) window.JavisToast(window.t("cs.note_mobile_off"));
      else alert(window.t("cs.note_mobile_off_alert"));
      return;
    }
    const ceilingRel = _vtHome ? _vtHome + "/" + brainRel : brainRel;   // ghép tiền tố trần như cây
    const name = brainRel.split("/").pop();
    const ext = name.includes(".") ? "." + name.split(".").pop().toLowerCase() : ".md";
    openNote(ceilingRel, { name: name, ext: ext, type: "file" });
    // Đi tới một file bằng LINK thì cây bên cạnh phải sổ tới đúng nhánh chứa nó. Không có
    // nhát này thì mở xong vẫn không biết file nằm đâu, lần sau lại phải đi tìm lại từ đầu.
    // Đặt ở wrapper chứ không trong openNote: openNote còn được chính cây gọi khi bấm node,
    // ở đó cây đã đúng chỗ rồi, dựng lại là thừa.
    try { _vtRevealInTree(ceilingRel); } catch (e) {}
  };
  // Mở lại một file bằng đường dẫn THEO TRẦN DUYỆT (đã có sẵn tiền tố nhà brain). Người gọi:
  // chip "file đang mở" dưới khung chat (app.js) - ghim giữ đúng dạng path mà openNote nhận,
  // nên gọi thẳng vào đây; đi vòng qua JavisOpenNote sẽ ghép tiền tố trần LẦN HAI và mở hụt.
  // Trả về true nếu đã mở được; false = người gọi tự lo đường lui (khung sửa bung giữa màn).
  if (typeof window !== "undefined") window.JavisOpenNoteAt = function (ceilRel, name) {
    if (!ceilRel) return false;
    // Màn hẹp không có chỗ cho trình sửa đính, nhưng ở đây người dùng bấm ĐÚNG một file đã biết
    // (khác click nhầm node đồ thị) nên đừng chặn - trả false để app.js rơi về JavisEditFile.
    if (isNarrow()) return false;
    const ed = document.getElementById("noteEditor");
    if (!ed) return false;
    // Đúng file này đang mở sẵn: chỉ đưa mắt về, TUYỆT ĐỐI không openNote lại - openNote đọc lại
    // file từ đĩa nên chữ đang gõ dở mà chưa lưu sẽ bay sạch.
    if (!ed.hidden && _neOpenRel && _neOpenRel === ceilRel) {
      if (document.body.classList.contains("on-chat")) _borrowNoteEditor();
      try { ed.scrollIntoView({ block: "nearest" }); } catch (e) {}
      try { (document.getElementById("neWys") || document.getElementById("neText")).focus(); } catch (e) {}
      return true;
    }
    // Đuôi file suy từ ĐƯỜNG DẪN chứ không từ `name`: tên hiển thị của ghim có lúc là cả
    // đường dẫn (lúc server không trả tên), mà thư mục cũng có thể chứa dấu chấm.
    const fileName = String(ceilRel).split("/").pop();
    const ext = fileName.includes(".") ? "." + fileName.split(".").pop().toLowerCase() : ".md";
    openNote(ceilRel, { name: name || fileName, ext: ext, type: "file" });
    try { _vtRevealInTree(ceilRel); } catch (e) {}
    return true;
  };
  // Xổ cây tới đúng nhánh chứa `path` (đường dẫn theo TRẦN DUYỆT). Phơi ra cho chỗ khác gọi
  // mà không phải chép lại cơ chế xổ cây thứ hai.
  if (typeof window !== "undefined") window.JavisRevealInTree = (path) => _vtRevealInTree(path);

  // ============================================
  // Render từng trang vào #cviewBody
  // ============================================
  // Trang nào cần nhóm code nạp chậm nào (nap-cham.js, khối javis-lazy trong index.html).
  const NHOM_TRANG = {
    workspace: ["congviec"], teams: ["congviec", "teams"], packs: ["packs"], plugins: ["packs"], mcp: ["packs"],
    conversations: ["hoithoai"], chatbots: ["hoithoai"], usage: ["usage"], webhooks: ["webhooks"],
    tasks: ["nhiemvu"],
    // 2026-11-30: the Members tab (owner) and a member's own Account page (team-members.js).
    account: ["thanhvien"],
    // 2026-11-23: studio.js and workspace.js load with "congviec", so every page in STUDIO_PAGES waits for it too.
    skills: ["congviec"],
    browser: ["browser"],
    // 2026-12-13: three more files that only their own page draws left the start-up code: login-vault.js (Cookies),
    // code-term.js (Terminal) and backup-link.js (the sync box of the Self-learning page). mcp-form-parse.js joined
    // "packs", which the Connections page already waits for.
    logins: ["logins"], terminal: ["terminal"], learn: ["learn"],
  };
  // Performance (2026-11-05): pointing at (or touching) a page in the side rail starts loading that page's code, so by the
  // time the click lands it is usually there. Costs nothing on a group that is already loaded.
  document.addEventListener("pointerover", (e) => {
    const b = e.target && e.target.closest ? e.target.closest(".rail-item[data-page]") : null;
    const nhom = b && NHOM_TRANG[b.dataset.page];
    if (nhom && window.JavisNapCham && !window.JavisNapCham.daXong(nhom)) window.JavisNapCham.cho(nhom);
  }, { passive: true });
  // Tab Hội thoại cần chọn khi conversations.js còn chưa nạp (navigateTo("chatbots") lúc đầu): renderPage chọn hộ sau khi nạp.
  let _tabHoiThoaiCho = "";
  // Gọi một hàm của module nạp chậm từ chỗ khác trang: chờ nhóm của nó rồi mới gọi.
  const _goiNhom = (nhom, fn) => (window.JavisNapCham ? window.JavisNapCham.goi(nhom, fn) : Promise.resolve(fn()));

  // 2026-11-08: pages drawn from the copy of the last visit (fetch-gop.js) are drawn again once the server's answer
  // differs, unless the owner has already clicked or typed on the page (a redraw would undo that). Only pages that are
  // plain lists and cards; chat pages, the file editor and the live Tasks board keep their own refresh.
  const REDRAW_PAGES = new Set(["learn", "skills", "plugins", "mcp", "packs", "channels", "logins", "models", "settings",
    "usage", "share", "account", "webhooks"]);
  let _pageTouched = false, _redrawTimer = 0;
  ["click", "keydown", "input", "change"].forEach((ev) => document.addEventListener(ev, (e) => {
    const cv = document.getElementById("cview");
    if (cv && e.target && cv.contains(e.target)) _pageTouched = true;
  }, true));
  window.addEventListener("javis:page-data", (e) => {
    const id = e && e.detail && e.detail.page;
    if (!id || !REDRAW_PAGES.has(id) || !window.Alpine || Alpine.store("nav").active !== id) return;
    clearTimeout(_redrawTimer);
    _redrawTimer = setTimeout(() => {
      const cv = document.getElementById("cview"), focused = document.activeElement;
      if (Alpine.store("nav").active !== id || _pageTouched) return;
      if (cv && focused && cv.contains(focused) && /^(INPUT|TEXTAREA|SELECT)$/.test(focused.tagName)) return;
      const top = body() ? body().scrollTop : 0;
      const leave = _pageLeave; _pageLeave = null;
      if (leave) { try { leave(); } catch (err) {} }
      Promise.resolve(renderPage(id)).then(() => { const b = body(); if (b && top) b.scrollTop = top; }).catch(() => {});
    }, 120);
  });

  // ---- Naming a new file or folder, renaming one (2026-12-13) ----
  // "New file" used to send an empty save: a name already taken lost its whole content. Creating now goes through
  // create=1, which the server refuses for a taken name, and the refusal shows under the box with the typed name kept.
  // POST one file operation: "" when the server did it, else the sentence to show.
  async function _fileOpError(url, fd) {
    try {
      const r = await fetch(url, { method: "POST", body: fd });
      const d = await r.json().catch(() => ({}));
      return (r.ok && !d.error) ? "" : (d.error || window.t("app.err_net"));
    } catch (e) { return window.t("app.err_net"); }
  }
  // One box for the name (text-edit-dialog.js). `send(name)` resolves to "" or to the error; resolves true once done.
  // Without that box (it failed to load) the browser prompt stands in, and an error is still said out loud.
  async function _askFileName(o, send) {
    const TE = window.JavisTextEdit;
    if (TE && TE.open) {
      return TE.open({ title: o.title, value: o.value || "", placeholder: o.placeholder || "", saveLabel: o.saveLabel,
                       singleLine: true, max: 200, save: (name) => send(name) });
    }
    const typed = (prompt(o.title, o.value || "") || "").trim();
    if (!typed || typed === (o.value || "")) return false;
    const error = await send(typed);
    if (error) { alert(error); return false; }
    return true;
  }
  function _newFileForm(path) {
    const fd = new FormData();
    fd.append("brain", fbrain()); fd.append("path", path); fd.append("content", ""); fd.append("create", "1");
    return fd;
  }

  async function renderPage(id) {
    let el = body();
    if (!el) return;
    // This visit's first read of each page key may come from the last visit's copy (fetch-gop.js, 2026-11-08).
    try { if (window.JavisFetchGop && window.JavisFetchGop.pageStart) window.JavisFetchGop.pageStart(id); } catch (e) {}
    _pageTouched = false;
    // Cả đổi TAB trong Cài đặt cũng thay cviewBody. Trả node tĩnh về trước khi tháo nó.
    parkQuickSet();
    // Thay #cviewBody bằng node MỚI mỗi lần đổi trang: renderer async của trang CŨ (đang await
    // fetch) nếu ghi trễ (el.innerHTML=...) sẽ ghi vào node cũ ĐÃ THÁO RỜI → vô hại, không phá
    // nội dung/nút của trang mới. Đặc biệt bảo vệ các node chat mà tab Trò chuyện mượn vào
    // cviewBody (trước đây bị 1 render async trễ xoá mất → chat vỡ). Cũng hết nháy nội dung cũ.
    const fresh = el.cloneNode(false); el.parentNode.replaceChild(fresh, el); el = fresh;
    // #936: the clone keeps every attribute. The Teams page marks this node data-localdrop (its own drop zone), so after a
    // visit there the Chat page, which borrows the chat into this same node, ignored every dropped file. A new page starts
    // without the mark; a page with its own drop zone sets it again while it renders.
    el.removeAttribute("data-localdrop");
    // Trang Chatbot (0.65.10) tự vẽ tiêu đề cùng hàng với tab và chiếm trọn khung, nên đầu trang chung phải ẩn. Lớp nằm trên
    // #cview (KHÔNG bị clone như cviewBody) nên phải bật/tắt ở MỌI lần đổi trang, không thì trang sau mất đầu trang.
    const cv = document.getElementById("cview");
    if (cv) cv.classList.toggle("cview-hoi-thoai", id === "conversations" || id === "chatbots");
    // 0.422.0: the Tasks page carries its own title at the top of its left column (owner's design), no page header.
    if (cv) cv.classList.toggle("cview-nv", id === "tasks");
    // 2026-11-20: the Plugins page took the Tasks page's shape, its own title at the top of its left column.
    if (cv) cv.classList.toggle("cview-pl", id === "plugins");
    // 2026-11-09 (owner): the Account page's own Account | Security tabs sit at the very top, no page header above them.
    // The Webhook page does the same with its Webhook | Token API tabs.
    if (cv) cv.classList.toggle("cview-tk", id === "account" || id === "webhooks");
    // 2026-12-05 (owner): the Browser page gives the page header's height to the web page; the rail already says
    // Trình duyệt, and a blank tab shows its own address box in the middle.
    if (cv) cv.classList.toggle("cview-brw", id === "browser");
    _renderGen++;   // đổi trang → vô hiệu mọi render async đang dở (guard bổ sung cho renderer đã có)
    // 0.417.0: code của trang này có thể chưa nạp (nap-cham.js). Chờ ĐỦ nhóm rồi mới vẽ; trong lúc chờ mà người dùng đã
    // sang trang khác thì dừng hẳn, đừng vẽ (renderWorkspace mượn khung chat: vẽ vào trang đã tháo là mất khung chat).
    const nhomCan = NHOM_TRANG[id];
    if (nhomCan && window.JavisNapCham) {
      const gen = _renderGen;
      // 2026-11-09: the page's code is still on its way: the shared "Loading..." look, not the placeholder that read
      // "<page> - in development".
      el.innerHTML = `<div class="pg-loading pg-page">${esc(window.t("common.loading"))}</div>`;
      await window.JavisNapCham.cho(nhomCan);
      if (gen !== _renderGen) return;
      el.innerHTML = "";
      if (id === "conversations" && _tabHoiThoaiCho) {
        try { if (window.JavisConversations && window.JavisConversations.chonTab) window.JavisConversations.chonTab(_tabHoiThoaiCho, true); } catch (e) {}
      }
      _tabHoiThoaiCho = "";
    }
    if (id === "chat")     return renderChat(el);
    if (id === "workspace") return renderWorkspace(el);
    if (STUDIO_PAGES.includes(id)) return renderStudioPage(el, id);
    if (id === "settings") return renderSettingsPage(el);
    if (id === "pet") return renderPetPage(el);
    if (id === "share") return renderSharePage(el);
    if (id === "models")   return renderModels(el);
    if (id === "mcp")      return renderConnect(el);
    if (id === "plugins")  return renderPlugins(el);
    // Trang Gói do packs.js dựng, uỷ quyền y như renderStudioPage uỷ cho studio.js. Để riêng
    // file vì console.js đã ~7k dòng.
    if (id === "packs") {
      if (window.JavisPacks) return window.JavisPacks.render(el);
      el.innerHTML = placeholder("packs", window.t("cs.mod_not_ready", { ten: "packs.js" }));
      return;
    }
    if (id === "channels") return renderChannels(el);
    if (id === "account")  return renderAccount(el);
    if (id === "files")    return renderFiles(el);
    if (id === "coding")   return renderCoding(el);
    if (CODE_PAGES.includes(id)) return renderCode(el, id);
    if (id === "tasks") {
      // 0.422.0: the Tasks page lives in tasks.js (lazy group "nhiemvu").
      if (!window.JavisTasks) {
        el.innerHTML = placeholder("tasks", window.t("cs.mod_not_ready", { ten: "tasks.js" }));
        return;
      }
      _pageLeave = () => { try { window.JavisTasks.unmount(); } catch (e) {} };
      return window.JavisTasks.mount(el);
    }
    if (id === "webhooks") return renderWebhooks(el);
    if (id === "logins") {
      // 0.251.0: the Login vault page lives in login-vault.js, delegated like the Packs page.
      if (window.JavisLoginVault) return window.JavisLoginVault.mount(el);
      el.innerHTML = placeholder("logins", window.t("cs.mod_not_ready", { ten: "login-vault.js" }));
      return;
    }
    if (id === "chatbots") return renderChatbots(el);
    if (id === "teams") {
      // Trang Nhóm do teams.js dựng, uỷ quyền như trang Gói. Trang chat chiếm trọn khung và tự cuộn bên trong (khung soạn
      // luôn ở đáy) nên dùng .cview-flush như trang Code; body.on-teams để CSS bỏ đầu trang và linh vật trên điện thoại.
      // _pageLeave gỡ cả hai (renderPage clone cviewBody GIỮ class) và báo teams.js dọn.
      if (!window.JavisTeams) {
        el.innerHTML = placeholder("teams", window.t("cs.mod_not_ready", { ten: "teams.js" }));
        return;
      }
      el.classList.add("cview-flush");
      document.body.classList.add("on-teams");
      // A file opened from the team chat sits in that chat's frame (.tm-edit, see openNote). Leaving the page, or drawing
      // it again (a brain switch calls renderPage straight), gives the editor back to the main screen first: the frame is
      // about to be thrown away, and the editor inside it would go with it.
      _returnNoteEditor();
      _pageLeave = () => {
        el.classList.remove("cview-flush");
        document.body.classList.remove("on-teams");
        _returnNoteEditor();
        try { if (window.JavisTeams.leave) window.JavisTeams.leave(); } catch (e) {}
      };
      return window.JavisTeams.render(el);
    }
    if (id === "conversations") return renderConversations(el);
    if (id === "browser") {
      // The Browser page (browser-panel.js, lazy group "browser") fills the frame like the Code page: the page picture
      // needs the real height, so .cview-flush; leaving closes its WebSocket and observers.
      if (!window.JavisBrowser) {
        el.innerHTML = placeholder("browser", window.t("cs.mod_not_ready", { ten: "browser-panel.js" }));
        return;
      }
      el.classList.add("cview-flush");
      _pageLeave = () => {
        el.classList.remove("cview-flush");
        try { window.JavisBrowser.leave(); } catch (e) {}
      };
      return window.JavisBrowser.render(el);
    }
    if (id === "learn")    return renderLearn(el);
    if (id === "logs")     return renderLogs(el);
    if (id === "usage")    return renderUsage(el);
    el.innerHTML = placeholder(id);
  }

  // Loại trong kho tương ứng với từng trang năng lực. Trang nào có mặt ở đây thì được một
  // hàng tab dẫn sang kho, đã lọc sẵn đúng loại của nó.
  const LOAI_KHO = { skills: "skill", plugins: "tool", mcp: "connector" };
  const TEN_CUA_BAN = { get skills() { return window.t("store.tab_skills"); },
                        get plugins() { return window.t("store.tab_plugins"); },
                        get mcp() { return window.t("store.tab_mcp"); } };

  // Hàng tab "của bạn | Kho cài đặt" đặt trên đầu bốn trang năng lực.
  //
  // Tab thứ hai ĐIỀU HƯỚNG sang trang kho chứ không vẽ một bản sao của lưới kho tại chỗ. Bốn
  // bản sao là bốn thứ sẽ lệch nhau sau vài tháng, và người dùng thì học hai lần cùng một
  // giao diện. Một kho, một chỗ sửa - vào từ đâu cũng tới đúng nơi đó, chỉ khác cái chip đã
  // bật sẵn.
  // `cucBo` = các tab đổi phần hiển thị NGAY TRONG trang, dạng [{nhan, chon, bam}]. Không
  // truyền thì hàng tab có đúng hai mục như bốn trang năng lực kia.
  function hangTabKho(id, cucBo) {
    const kind = LOAI_KHO[id];
    if (!kind) return null;
    const row = document.createElement("div");
    row.className = "cat-filter";
    row.style.margin = "0 0 14px";
    const ds = (cucBo && cucBo.length) ? cucBo
      : [{ nhan: TEN_CUA_BAN[id] || window.t("store.tab_mine"), chon: true }];
    // Lớp RIÊNG `tab-kho`, KHÔNG dùng lại `.cat-chip`.
    //
    // Trang Kết nối gán lại `onclick` cho MỌI `.cat-chip` trong trang để lọc danh mục dịch vụ
    // (`el.querySelectorAll(".cat-chip")`). Hàng tab này nằm cùng trong `el`, nên dùng chung
    // lớp là handler của tab bị đè mất sạch: bấm tab chỉ thấy viên thuốc sáng lên rồi lưới
    // danh mục lọc lại, còn khối hiển thị thì không đổi. Mất nửa tiếng mới lần ra, vì trông
    // hệt như "tab hỏng" chứ không giống "ai đó cướp handler".
    row.innerHTML = ds.map((x, i) =>
        `<button class="tab-kho${x.chon ? " on" : ""}" data-tab-cb="${i}">${esc(x.nhan)}</button>`).join("")
      + `<button class="tab-kho" data-mo-kho="${kind}">${ic("package")} Javis Store</button>`;
    row.querySelectorAll("[data-tab-cb]").forEach(b => b.onclick = () => {
      const f = ds[Number(b.dataset.tabCb)];
      if (f && f.bam) f.bam();
    });
    const nut = row.querySelector("[data-mo-kho]");
    // Truyền cả TRANG GỐC để kho vẽ được nút quay lại. Không truyền thì người dùng sang kho
    // rồi phải tự tìm đường về bằng thanh bên - mà kho không nằm trên thanh bên nữa, nên họ
    // dễ thấy mình bị lạc.
    nut.onclick = () => _goiNhom("packs", () => {
      if (window.JavisPacks && window.JavisPacks.moKho) {
        window.JavisPacks.moKho(kind, id, VIEW_META[id] ? VIEW_META[id].label : id);
      } else { const s = window.Alpine && Alpine.store("nav"); if (s && s.go) s.go("packs"); }
    });
    return row;
  }

  // Trang Studio: tạo panel-<id> trong cview rồi gọi loader cũ (studio.js fill vào đó).
  function renderStudioPage(el, id) {
    el.innerHTML = `<div class="stab-panel" id="panel-${id}"></div>`;
    const tab = hangTabKho(id);
    if (tab) el.insertBefore(tab, el.firstChild);
    const fn = window.JavisStudio && window.JavisStudio[id];
    if (fn) { try { fn(); } catch (e) { el.innerHTML = placeholder(id, window.t("cs.err_load") + e.message); } }
    else el.innerHTML = placeholder(id, window.t("cs.mod_not_ready", { ten: "studio.js" }));
  }

  // Các trang thuộc nhóm Code, đều do code-term.js dựng. Thêm chức năng Code mới thì thêm id
  // vào đây (và vào RAIL_ITEMS + RAIL_GROUPS + VIEW_META + CHUC_NANG bên code-term.js).
  const CODE_PAGES = ["terminal"];

  // Trang Code do code-term.js dựng (uỷ quyền như trang Chatbot). Trang này KHÁC mọi trang
  // khác ở hai chỗ, nên có thêm mấy dòng dưới đây:
  //   - nó chiếm trọn khung và tự cuộn bên trong (terminal cần chiều cao thật để tính số
  //     dòng), nên cviewBody phải bỏ padding + bỏ cuộn: lớp .cview-flush;
  //   - nó giữ một WebSocket + một ResizeObserver, phải dọn TRƯỚC khi cviewBody bị ghi đè,
  //     nếu không thì mỗi lần ghé qua lại bỏ lại một socket sống.
  // _pageLeave lo cả hai. (Lớp .cview-flush phải gỡ bằng tay: renderPage clone lại cviewBody
  // bằng cloneNode(false), mà clone đó GIỮ NGUYÊN class - để lại thì trang sau mất padding.)
  function renderCode(el, id) {
    const fn = window.JavisCode && window.JavisCode.render;
    if (!fn) { el.innerHTML = placeholder(id, window.t("cs.mod_not_ready", { ten: "code-term.js" })); return; }
    _pageLeave = () => {
      el.classList.remove("cview-flush");
      try { window.JavisCode.roi(); } catch (e) {}
    };
    try { fn(el, id); } catch (e) { el.innerHTML = placeholder(id, window.t("cs.err_load") + e.message); }
  }

  // Trang Chatbot do chatbots.js dựng - uỷ quyền y như renderStudioPage uỷ cho studio.js,
  // để console.js không phình thêm một màn hình nữa.
  function renderChatbots(el) {
    const fn = window.JavisChatbots && window.JavisChatbots.render;
    if (fn) { try { fn(el); } catch (e) { el.innerHTML = placeholder("chatbots", window.t("cs.err_load") + e.message); } }
    else el.innerHTML = placeholder("chatbots", window.t("cs.mod_not_ready", { ten: "chatbots.js" }));
  }

  // Trang Hội thoại (hộp thư khách của Chatbot V2) do conversations.js dựng - cùng kiểu uỷ quyền.
  function renderConversations(el) {
    const fn = window.JavisConversations && window.JavisConversations.render;
    if (fn) { try { fn(el); } catch (e) { el.innerHTML = placeholder("conversations", window.t("cs.err_load") + e.message); } }
    else el.innerHTML = placeholder("conversations", window.t("cs.mod_not_ready", { ten: "conversations.js" }));
  }

  // Trang Coding: nằm trong NHÓM Code trên rail, nhưng KHÔNG do code-term.js dựng.
  //
  // Nhóm trên rail là chuyện xếp chỗ; CODE_PAGES là "trang nào do code-term.js vẽ". Coding
  // cần MƯỢN khung chat (nguyên #chatArea/#modelBar/#hudVoice kèm WebSocket và streaming),
  // mà renderCode không truyền hàm mượn xuống - nên nó đi đúng lối của trang Cộng sự. Nhét nó
  // vào code-term.js chỉ để "cùng nhóm" là phải chép cơ chế mượn sang file thứ hai.
  function renderCoding(el) {
    if (!window.JavisCoding) { el.innerHTML = placeholder("coding", window.t("cs.mod_not_ready", { ten: "coding.js" })); return; }
    _injectChatCss();
    if (_chatSlots.length) _returnChatNodes();
    document.body.classList.add("on-chat");
    window.JavisCoding.render(el, { borrow: _borrowChatNodes });
    // Dải chip mà trang này nhét vào #modelBar phải được gỡ TRƯỚC khi node được trả về HUD,
    // không thì trang Trò chuyện mọc thêm một hàng nói về một repo không còn liên quan.
    _pageLeave = () => {
      try { if (window.JavisCoding.roi) window.JavisCoding.roi(); } catch (e) {}
      _returnChatNodes();
    };
  }

  // Trang Cộng sự: dựng bởi workspace.js, mượn khung chat như trang Trò chuyện.
  function renderWorkspace(el) {
    if (!window.JavisWorkspace) { el.innerHTML = placeholder("workspace", window.t("cs.mod_not_ready", { ten: "workspace.js" })); return; }
    _injectChatCss();
    if (_chatSlots.length) _returnChatNodes();
    document.body.classList.add("on-chat");
    window.JavisWorkspace.render(el, { borrow: _borrowChatNodes });
    // Trang này đổi placeholder của ô nhập (node MƯỢN của app) thành "Nhắn cho <trợ lý>", nên
    // rời trang phải cho nó dọn trước khi node được trả về HUD - không thì trang Trò chuyện
    // vẫn mời người dùng nhắn cho một cộng sự không còn hiện ở đâu cả.
    _pageLeave = () => {
      try { if (window.JavisWorkspace.roi) window.JavisWorkspace.roi(); } catch (e) {}
      _returnChatNodes();
    };
  }

  function placeholder(id, note) {
    const m = VIEW_META[id] || {};
    return `<div class="cview-placeholder">
      <div class="ph-ico">${ic(m.icon || "sparkles", { cls: "ic-xl" })}</div>
      <div><b>${esc(m.label || id)}</b> - ${window.t("cs.ph_dev")}</div>
      <div style="max-width:380px;font-size:14px;opacity:.7">${esc(note || window.t("cs.ph_note"))}</div>
    </div>`;
  }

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
    .upd-health{margin:0 0 24px}.upd-health .gcard-btn{width:auto;display:inline-flex;align-items:center;gap:6px}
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
    const myGen = _renderGen;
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
      <div class="upd-health" id="updHealth"><button type="button" class="gcard-btn ghost" id="updHealthOpen">${ic("shield")} ${esc(window.t("hp.open"))}</button></div>
      <div id="clTimeline"><div class="cl-note">${window.t("cs.cl_loading")}</div></div>
    </div>`;
    // Thẻ "Ủng hộ Javis" (star-nudge.js): ai muốn tặng sao lúc nào cũng tìm được ở đây.
    const _snGo = el.querySelector(".sn-ho .sn-go");
    if (_snGo) _snGo.onclick = () => window.JavisStar.open();
    // System health (2026-12-13): the health scan and the interface errors browsers sent back. health-panel.js loads
    // with the lazy group "health" and asks the server only once the owner opens it here.
    const _hpOpen = el.querySelector("#updHealthOpen");
    if (_hpOpen) _hpOpen.onclick = () => {
      _hpOpen.disabled = true;
      _goiNhom("health", () => {
        const host = el.querySelector("#updHealth");
        if (!host || !window.JavisHealthPanel) { _hpOpen.disabled = false; return; }
        _injectExtraCss();   // .si-log rows
        window.JavisHealthPanel.mount(host);
      });
    };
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
      if (myGen !== _renderGen) return;
      const timeline = el.querySelector("#clTimeline");
      if (timeline) timeline.innerHTML = `<div class="cl-empty">${window.t("cs.cl_load_err")}</div>`;
      return;
    }
    if (myGen !== _renderGen) return;   // đã đổi trang trong lúc chờ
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
  function _updVimSaoKhongCoNut(maLyDo) {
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
          meta.innerHTML = base + '<div class="upd-why">' + _updVimSaoKhongCoNut(j.self_update_off) + "</div>";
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
      // Dọn cache trang RỒI mới lấy lại trang 0 kèm refresh=1 (ép server bỏ cả bản GitHub nó
      // đang giữ 10 phút). Phải đi TRƯỚC loadVersion, không thì loadChanges kịp nạp lại bản cũ
      // vào cache và nút bấm bao nhiêu lần cũng ra y như cũ.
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
            status.innerHTML = WARN_ICON + " " + esc(state.state.error || window.t("cs.upd_err")) + " " + window.t("cs.upd_see") + " <code>update.log</code>."; update.disabled = false; return;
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

  const fbrain = () => (window.currentBrainPath ? currentBrainPath() : "brain");

  // ============================================
  // Tải về (dùng chung cho trang Tệp tin + cây file)
  // ============================================
  // Bấm tải bằng thẻ <a download> ẩn thay vì window.open: không dính chặn popup, không mở
  // tab trắng rồi tự đóng (trên điện thoại tab trắng đó hay làm mất luôn file).
  function _dlGo(url) {
    const a = document.createElement("a");
    a.href = url; a.rel = "noopener"; a.style.display = "none";
    document.body.appendChild(a); a.click();
    setTimeout(() => a.remove(), 0);
  }
  const _dlFileUrl = (rel) => `/files/raw?brain=${encodeURIComponent(fbrain())}&path=${encodeURIComponent(rel)}&dl=1`;
  const _dlZipUrl = (rel) => `/files/zip?brain=${encodeURIComponent(fbrain())}&path=${encodeURIComponent(rel)}`;
  const _dlFile = (rel) => _dlGo(_dlFileUrl(rel));
  // Tải CẢ thư mục: hỏi /files/zip?probe=1 để ĐO trước (số file + dung lượng) rồi mới nén.
  // Nhờ vậy thư mục quá lớn báo được bằng lời, và thư mục nặng thì xin xác nhận trước khi chờ.
  async function _dlFolder(rel, name) {
    let d = {};
    try {
      const r = await fetch(_dlZipUrl(rel) + "&probe=1");
      d = await r.json().catch(() => ({}));
    } catch (e) { alert(window.t("cs.dl_read_err") + e.message); return; }
    if (d.error) { alert(d.error); return; }
    if (!d.files) { alert(window.t("cs.dl_empty", { ten: name })); return; }
    const mb = (d.bytes || 0) / 1048576;
    if (mb > 200 && !confirm(window.t("cs.dl_confirm", { ten: name, so: d.files, mb: mb.toFixed(0) }))) return;
    _dlGo(_dlZipUrl(rel));
  }

  // ============================================
  // Trang Tệp tin (File Manager)
  // ============================================
  function _humanSize(n) { if (n < 1024) return n + " B"; if (n < 1048576) return (n / 1024).toFixed(1) + " KB"; return (n / 1048576).toFixed(1) + " MB"; }
  function _fileIcon(ext) {
    return ic(_fileIconName(ext));
  }
  function _fileIconName(ext) {
    if ([".md", ".txt"].includes(ext)) return "file-text";
    if ([".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"].includes(ext)) return "image";
    if ([".json", ".yaml", ".yml", ".toml", ".ini", ".env"].includes(ext)) return "settings";
    if ([".js", ".ts", ".py", ".sh", ".bat", ".css", ".html"].includes(ext)) return "file-code";
    if ([".mp3", ".wav", ".ogg"].includes(ext)) return "file-audio";
    if (ext === ".pdf") return "file-type";
    return "file";
  }
  let _fmCss = false;
  function _injectExtraCss() {
    if (_fmCss) return; _fmCss = true;
    const css = `
    .fm-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}
    .fm-crumb{flex:1;min-width:160px;font-size:15px;color:var(--text3)}
    .fm-crumb a{color:var(--link-ink);cursor:pointer;text-decoration:none} .fm-crumb a:hover{text-decoration:underline}
    .fm-actions{display:flex;gap:6px;flex-wrap:wrap}
    .fm-search-tools{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:14px}
    .fm-search{flex:1 1 360px;max-width:700px;margin:0;padding:8px 11px;border-radius:10px}
    .fm-search input{font-size:14px}
    .fm-search-modes{margin:0;flex:none}
    .fm-search-meta{min-width:130px;color:var(--text3);font-size:12px}
    .fm-search-row{cursor:pointer}
    .fm-search-main{flex:1;min-width:0}
    .fm-search-name{display:flex;align-items:center;gap:8px;color:var(--text);font-size:15px}
    .fm-search-path,.fm-search-snip{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .fm-search-path{margin-top:2px;color:var(--text3);font-size:12px}
    .fm-search-snip{margin-top:3px;color:var(--text3);font-size:12px}
    .fm-search-kind{flex:none;color:var(--text3);font-size:11px;border:1px solid var(--hairline);border-radius:99px;padding:2px 7px}
    .fm-search-row .fm-row-act{opacity:1}
    .fm-uplabel{cursor:pointer}
    .fm-list{display:flex;flex-direction:column;border:1px solid var(--hairline);border-radius:10px;overflow:hidden}
    .fm-row{display:flex;align-items:center;gap:10px;padding:9px 12px;border-bottom:1px solid var(--surface-2);cursor:default}
    .fm-row:last-child{border-bottom:none} .fm-row:hover{background:rgba(120,180,255,.06)}
    .fm-ico{flex:none} .fm-name{flex:1;color:var(--text);font-size:15px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .fm-row.is-dir .fm-ico,.fm-row.is-dir .fm-name{cursor:pointer}
    .fm-row.fm-target{box-shadow:inset 3px 0 0 var(--link-ink);background:rgba(120,180,255,.10);animation:fmFlash 1.7s ease}
    @keyframes fmFlash{0%,45%{background:rgba(120,180,255,.42)}100%{background:rgba(120,180,255,.10)}}
    .fm-size{color:var(--text3);font-size:13px;min-width:60px;text-align:right}
    .fm-row-act{display:flex;gap:5px;opacity:.6;transition:.15s} .fm-row:hover .fm-row-act,.fm-row:focus-within .fm-row-act{opacity:1}
    @media(hover:none){.fm-row-act{opacity:1}}
    .fm-row-act button{background:var(--surface-2);border:1px solid var(--hairline);color:var(--text3);cursor:pointer;font-size:13px;padding:3px 9px;border-radius:6px;white-space:nowrap} .fm-row-act button:hover{color:var(--text-hi);border-color:rgba(120,180,255,.5)}
    .fm-row-act button.danger:hover{color:var(--red);border-color:rgba(255,120,120,.5)}
    /* Mở file trong trang Tệp tin: trình sửa DÍNH vào đúng khung của trang, không popup nữa.
       Cùng một node #noteEditor mà trang Trò chuyện vẫn mượn - một trình sửa, một trải nghiệm. */
    .fm-edit{display:none;position:relative;min-height:0}
    .fm-page.edit-on{display:flex;flex-direction:column;height:100%}
    .fm-page.edit-on>.fm-browse{display:none}
    .fm-page.edit-on>.fm-edit{display:flex;flex:1 1 auto}
    .fm-edit>.note-editor:not(.ne-full){position:static;inset:auto;z-index:auto;flex:1 1 auto;min-height:0;border:1px solid var(--hairline);border-radius:12px;overflow:hidden}
    .fm-miss{margin-bottom:12px;padding:11px 13px;border:1px solid rgba(224,160,74,.45);border-radius:10px;background:rgba(224,160,74,.08);color:var(--warn-ink);font-size:13px;line-height:1.55}
    .fm-miss b{color:var(--text)}
    .fm-miss-hits{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
    .fm-miss-hits button{background:var(--surface-2);border:1px solid var(--hairline);color:var(--text2);cursor:pointer;font-size:12.5px;padding:4px 9px;border-radius:6px}
    .fm-miss-hits button:hover{color:var(--text-hi);border-color:var(--link-ink)}
    .fm-fix{margin-bottom:12px;padding:12px 14px;border:1px solid rgba(224,160,74,.45);border-radius:10px;background:rgba(224,160,74,.08);color:var(--text2);font-size:13px;line-height:1.6}
    .fm-fix.xong{border-color:rgba(63,220,134,.45);background:rgba(63,220,134,.08)}
    .fm-fix b{color:var(--text)}
    .fm-fix code{background:var(--surface-2);border-radius:4px;padding:1px 5px;font-size:12px}
    .fm-fix-list{margin:9px 0 2px;max-height:190px;overflow:auto;border:1px solid var(--hairline);border-radius:8px}
    .fm-fix-row{display:flex;align-items:center;gap:8px;padding:5px 10px;border-bottom:1px solid var(--surface-2);font-size:12.5px;color:var(--text3)}
    .fm-fix-row:last-child{border-bottom:none}
    .fm-fix-row span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text2)}
    .fm-fix-row em{flex:none;font-style:normal;font-size:11.5px;opacity:.8}
    .fm-fix-act{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
    @media(max-width:700px){.fm-fix-row em{display:none}}
    .si-grid{display:flex;flex-direction:column;gap:14px;max-width:640px}
    .si-field label{display:block;font-size:14px;color:var(--text3);margin-bottom:5px}
    .si-field select,.si-field input,.si-field textarea{width:100%;padding:8px 10px;border-radius:8px;border:1px solid var(--hairline);background:var(--field-bg);color:var(--text);font-size:15px;outline:none}
    .si-field textarea{min-height:80px;resize:vertical;font-family:inherit}
    .si-row{display:flex;gap:10px;flex-wrap:wrap}
    .si-chip{padding:7px 14px;border-radius:20px;border:1px solid var(--hairline);background:var(--surface-2);color:var(--text);cursor:pointer;font-size:14px}
    .si-chip.sel{border-color:var(--accent);background:rgba(255,138,60,.15);color:var(--accent-ink)}
    .si-level-note{flex-basis:100%;margin-top:6px;font-size:14px;line-height:1.45;color:var(--text2)}
    .si-level-note.is-full{color:var(--warn-ink, var(--text))}
    @media (pointer:coarse){.si-level-note{font-size:16px}}
    .si-actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:4px}
    .si-status{margin-top:16px;padding:12px 14px;border-radius:10px;background:var(--surface-1);border:1px solid rgba(255,255,255,.07);font-size:15px;color:var(--text)}
    .si-log{margin-top:16px} .si-log .le{padding:10px 12px;border-left:2px solid rgba(120,180,255,.4);background:rgba(255,255,255,.02);margin-bottom:8px;border-radius:0 8px 8px 0;font-size:14px;white-space:pre-wrap;color:var(--text2)}
    .kn-health{display:grid;grid-template-columns:repeat(4,minmax(130px,1fr));gap:10px;margin:16px 0}
    .kn-kpi{padding:13px 14px;border:1px solid var(--hairline);border-radius:11px;background:var(--surface-1)}
    .kn-kpi b{display:block;font-size:22px;color:var(--text);margin-top:4px}.kn-kpi span{font-size:12px;color:var(--text3)}
    /* MỘT cột. Trước đây là lưới 2 cột, và nó chống lại chính thứ nó bày ra: khu Cần bạn xử
       lý nằm cột phải bị bóp còn ~1/3 bề ngang, nên mỗi việc kẹt phải cuộn trong một ô hẹp để
       đọc hết lý do - trong khi hai khu bên trái thường trống trơn. Xếp dọc thì mọi khu đều
       được cả bề ngang, và thứ tự đọc đúng thứ tự cần làm. */
    .kn-layout{display:flex;flex-direction:column;gap:14px;align-items:stretch}
    .kn-panel{border:1px solid var(--hairline);border-radius:12px;background:rgba(255,255,255,.018);overflow:hidden}
    .kn-panel-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 14px;border-bottom:1px solid rgba(255,255,255,.07)}
    .kn-panel-head b{font-size:14px;color:var(--text)}.kn-panel-head span{font-size:12px;color:var(--text3)}
    .kn-panel-head .kn-head-right{display:flex;align-items:center;gap:10px}
    .kn-wipe{background:none;border:none;padding:2px 4px;font:inherit;font-size:12px;color:var(--text3);
      cursor:pointer;border-radius:6px;text-decoration:underline;text-underline-offset:2px}
    .kn-wipe:hover{color:var(--red)}.kn-wipe[disabled]{opacity:.45;cursor:default;text-decoration:none}
    .kn-list{max-height:440px;overflow:auto}.kn-empty{padding:22px;text-align:center;color:var(--text3);font-size:13px}
    .kn-task{padding:12px 14px;border-bottom:1px solid rgba(255,255,255,.055);cursor:pointer;transition:.15s}
    .kn-task:last-child{border-bottom:none}.kn-task:hover{background:rgba(127,176,255,.055)}
    .kn-task-top{display:flex;gap:9px;align-items:flex-start}.kn-task-title{flex:1;color:var(--text);font-size:14px;font-weight:600;line-height:1.35}
    .kn-pill{flex:none;border-radius:99px;padding:2px 7px;font-size:10px;border:1px solid var(--hairline);color:var(--text3)}
    .kn-task-meta{display:flex;gap:7px;flex-wrap:wrap;margin-top:5px;color:var(--text3);font-size:11px}
    .kn-ask{margin-top:8px;padding:9px 10px;border:1px solid rgba(127,176,255,.35);border-radius:10px;background:rgba(127,176,255,.06);cursor:default}
    .kn-ask-q{color:var(--text);font-size:14px;line-height:1.45;white-space:pre-wrap}
    .kn-ask-row{display:flex;gap:6px;align-items:flex-end;margin-top:8px}
    .kn-ask-input{flex:1;min-width:0;resize:vertical;min-height:40px;padding:8px 10px;border-radius:8px;border:1px solid var(--hairline);background:var(--surface-1);color:var(--text);font:inherit;font-size:16px;line-height:1.4}
    .kn-ask-send{flex:none;padding:9px 12px;border-radius:8px;border:1px solid var(--link-ink);background:rgba(127,176,255,.14);color:var(--text-hi);font-size:14px;cursor:pointer}
    .kn-ask-send[disabled]{opacity:.5;cursor:default}
    .kn-qa{padding:8px 0;border-bottom:1px solid var(--surface-2)}.kn-qa b{color:var(--text)}
    .kn-badge{border-radius:99px;padding:1px 7px;border:1px solid var(--hairline);color:var(--text2)}
    .kn-badge.ok{border-color:rgba(63,220,134,.45);color:var(--green)}.kn-badge.warn{border-color:rgba(224,160,74,.5);color:var(--warn-ink)}
    .kn-hint{margin:0 0 12px;padding:11px 13px;border:1px solid rgba(127,176,255,.35);border-radius:10px;background:rgba(127,176,255,.06);color:var(--text);font-size:14px;line-height:1.5}
    .kn-more{display:block;margin:6px auto 10px;background:none;border:none;padding:4px 8px;font:inherit;font-size:13px;color:var(--link-ink);cursor:pointer;text-decoration:underline;text-underline-offset:2px}.kn-more[hidden]{display:none}
    .kn-follow-note{margin-top:6px;font-size:13px}
    .kn-task-calm{color:var(--text2);font-size:13px}.kn-tech{margin-top:8px;font-size:12px}.kn-tech summary{cursor:pointer;color:var(--text3)}
    .kn-task-result{margin-top:6px;color:var(--text3);font-size:12px;line-height:1.4;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
    .kn-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}.kn-actions button{padding:3px 8px;border-radius:6px;border:1px solid var(--hairline);background:var(--surface-1);color:var(--text2);font-size:11px;cursor:pointer}.kn-actions button:hover{border-color:var(--link-ink);color:var(--text-hi)}.kn-actions button.danger{color:var(--red)}.kn-actions button.danger:hover{border-color:var(--red);color:var(--red)}
    .kn-dot{width:8px;height:8px;border-radius:50%;display:inline-block;margin-right:6px}.kn-dot.live{background:var(--green);box-shadow:0 0 0 4px rgba(63,220,134,.12)}.kn-dot.off{background:var(--text3)}
    .kn-drawer-backdrop{position:fixed;z-index:10000;inset:0;background:rgba(3,7,16,.58);backdrop-filter:blur(2px);opacity:0;pointer-events:none;transition:opacity .2s}.kn-drawer-backdrop.open{opacity:1;pointer-events:auto}
    .kn-drawer{position:fixed;z-index:10001;top:0;right:0;width:min(520px,94vw);height:100vh;height:100dvh;background:var(--bg2);border-left:1px solid rgba(127,176,255,.25);box-shadow:-20px 0 60px rgba(0,0,0,.45);transform:translateX(105%);transition:transform .2s;display:flex;flex-direction:column}
    .kn-drawer.open{transform:translateX(0)}.kn-drawer-head{position:sticky;top:0;z-index:2;padding:12px 12px 12px 17px;border-bottom:1px solid var(--hairline);background:var(--bg2);display:flex;align-items:center;gap:10px}.kn-drawer-head b{flex:1;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.kn-drawer-head button{width:36px;height:36px;display:grid;place-items:center;background:rgba(255,255,255,.035);border:1px solid var(--hairline);border-radius:8px;color:var(--text2);font-size:22px;line-height:1;cursor:pointer}.kn-drawer-head button:hover{border-color:var(--link-ink);color:var(--text-hi)}
    .kn-drawer-body{padding:16px 17px;overflow:auto;color:var(--text2);font-size:13px;line-height:1.5}.kn-detail-block{margin-top:16px}.kn-detail-block h4{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--text3);margin:0 0 7px}.kn-event{padding:8px 0;border-bottom:1px solid var(--surface-2)}
    @media(max-width:850px){.fm-search-tools{align-items:stretch}.fm-search{flex-basis:100%;max-width:none}.fm-search-meta{width:100%;min-width:0}.fm-search-kind{display:none}.kn-health{grid-template-columns:repeat(2,1fr)}.kn-list{max-height:none}}`;
    const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
  }

  // Rời trang Tệp tin: TRẢ trình sửa về khoang não trước khi #cviewBody bị ghi đè, y như trang
  // Trò chuyện vẫn làm. Không trả là mất luôn node #noteEditor, và lần sau mở file ra trắng trơn.
  function _fmRoiTrang() {
    _neHideLocationSide();
    document.body.classList.remove("on-files");
    _fmSauKhiDong = null;
    _returnNoteEditor();
  }

  async function renderFiles(el) {
    _injectExtraCss();
    let cur = "";
    // Vào LẠI trang này trong khi trình sửa đang mượn khung của bản render cũ (openFilesAt gọi
    // thẳng renderPage("files") nên _pageLeave không chạy) → trả node về trước, kẻo el.innerHTML
    // bên dưới xoá luôn cả trình sửa.
    if (document.getElementById("fmEdit")) _fmRoiTrang();
    document.body.classList.add("on-files");
    _pageLeave = _fmRoiTrang;
    el.innerHTML = `<div class="fm-page">
      <div class="cview-section fm-browse">
      <div class="fm-search-tools">
        <div class="vault-search fm-search">
          <span class="vs-ico">${ic("search")}</span>
          <input id="fmSearch" type="search" placeholder="${window.t("cs.fm_search_ph")}" spellcheck="false" autocomplete="off">
          <button class="vs-clear" id="fmSearchClear" title="${window.t("cs.fm_search_clear")}" hidden>${X_ICON}</button>
        </div>
        <div class="vault-modes fm-search-modes" aria-label="${window.t("cs.fm_search_scope")}">
          <button class="vs-chip active" id="fmSearchName" data-mode="name" title="${window.t("cs.fm_search_by_name")}">${window.t("vault.mode_name")}</button>
          <button class="vs-chip" id="fmSearchContent" data-mode="content" title="${window.t("cs.fm_search_in_content")}">${window.t("vault.mode_content")}</button>
        </div>
        <div class="fm-search-meta" id="fmSearchMeta">${window.t("cs.fm_meta_all")}</div>
      </div>
      <div class="fm-bar">
        <div class="fm-crumb" id="fmCrumb"></div>
        <div class="fm-actions">
          <button class="s-btn-ghost" id="fmUp">↑ ${window.t("cs.fm_up")}</button>
          <button class="s-btn-ghost" id="fmHome" title="${window.t("cs.fm_home_title")}">${ic("house")} Brain</button>
          <button class="s-btn-ghost" id="fmNewDir">+ ${window.t("cs.fm_new_dir")}</button>
          <button class="s-btn-ghost" id="fmNewFile">+ File</button>
          <label class="s-btn-ghost fm-uplabel">⤒ ${window.t("cs.fm_upload")}<input type="file" id="fmUpload" hidden multiple></label>
          <button class="s-btn-ghost" id="fmZipCur" title="${window.t("cs.fm_zip_title")}">⤓ ${window.t("cs.fm_zip_btn")}</button>
          <button class="s-btn-ghost" id="fmRefresh">↻</button>
        </div>
      </div>
      <div id="fmFix"></div>
      <div id="fmMiss"></div>
      <div id="fmList" class="fm-list"><div class="pg-loading">${esc(window.t("common.loading"))}</div></div>
      </div>
      <div class="fm-edit" id="fmEdit"></div>
    </div>`;
    const listEl = el.querySelector("#fmList"), crumbEl = el.querySelector("#fmCrumb");
    const searchInput = el.querySelector("#fmSearch"), searchClear = el.querySelector("#fmSearchClear");
    const searchMeta = el.querySelector("#fmSearchMeta"), missEl = el.querySelector("#fmMiss");
    const fixEl = el.querySelector("#fmFix");
    const TEXT_EDIT_EXTS = VT_TEXT_EXTS;   // một danh sách duy nhất với trình sửa - hai bản sao là hai luật lệch nhau
    const IMG_EXTS = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico"];   // .svg = sửa text
    // URL tĩnh phục vụ file inline (ảnh hiện, pdf mở tab). dl=1 → ép tải về.
    const rawUrl = (rel, dl) => `/files/raw?brain=${encodeURIComponent(fbrain())}&path=${encodeURIComponent(rel)}${dl ? "&dl=1" : ""}`;
    let searchMode = "name", searchTimer = null, searchSeq = 0;
    let homeRel = "";   // tiền tố nhà brain (server trả trong /files/list) - để cắt cho gọn khi hiện đường dẫn

    function resetSearchUi() {
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = null; searchSeq++;
      searchInput.value = "";
      searchClear.hidden = true;
      searchMeta.textContent = searchMode === "content" ? window.t("cs.fm_meta_scan") : window.t("cs.fm_meta_all");
    }

    // upTarget: đường dẫn nút "Lên" sẽ tới (null = đã ở trần → ẩn nút). Do server tính (parent).
    let upTarget = null;
    async function load(path) {
      // path === undefined → điểm vào mặc định (brain); "" = trần (ổ đĩa); chuỗi = tương đối trần
      resetSearchUi();
      missEl.innerHTML = "";
      listEl.innerHTML = `<div class="pg-loading">${esc(window.t("common.loading"))}</div>`;
      const qp = (path === undefined || path === null) ? "" : `&path=${encodeURIComponent(path)}`;
      let resp, d;
      try { resp = await fetch(`/files/list?brain=${encodeURIComponent(fbrain())}${qp}`); d = await resp.json().catch(() => ({})); }
      catch (e) { listEl.innerHTML = `<div class="empty" style="padding:20px;color:var(--red)">${window.t("cs.fm_conn_err")} ${esc(e.message)}</div>`; return null; }
      if (!resp.ok || d.error) {
        const msg = d.error || (resp.status === 404
          ? window.t("cs.fm_err_404")
          : resp.status === 401 ? window.t("cs.fm_err_401")
          : window.t("cs.fm_err_server", { ma: resp.status }));
        listEl.innerHTML = `<div class="empty" style="padding:20px;color:var(--red)">${WARN_ICON} ${esc(msg)}</div>`;
        // Server cũ trả 400 "Không phải thư mục" khi path trỏ vào FILE. Đừng để người dùng đứng
        // trước một trang trống: lùi về thư mục cha rồi soi sáng đúng file đó.
        const lui = String(path || "");
        if (resp.status === 400 && lui.includes("/")) {
          const ten = lui.split("/").pop();
          const d2 = await load(lui.slice(0, lui.lastIndexOf("/")));
          if (d2) revealFile(ten);
          return d2;
        }
        return null;
      }
      cur = d.path || ""; upTarget = d.parent; homeRel = d.home || homeRel;
      const upBtn = el.querySelector("#fmUp"); if (upBtn) upBtn.style.display = (upTarget === null || upTarget === undefined) ? "none" : "";
      crumb(d.root);
      const items = d.items || [];
      if (!items.length) listEl.innerHTML = `<div class="empty" style="padding:20px;text-align:center;color:var(--text3)">${window.t("cs.fm_empty_dir")}</div>`;
      else { listEl.innerHTML = ""; items.forEach(it => listEl.appendChild(row(it))); }
      // Link trỏ vào chỗ không có gì: nói rõ đã tìm cái gì, đang đứng ở đâu, rồi tự đi tìm theo
      // TÊN (server khớp cả khi lệch dấu tiếng Việt) - tên trong chat hay khác tên trên đĩa.
      if (d.missing) khongThayFile(d.missing, d.home);
      return d;
    }
    // Đi tìm file mà một đường dẫn hụt đang nhắm tới, rồi bày ra cho bấm một phát là mở.
    // Đường dẫn hiện cho người đọc luôn cắt tiền tố nhà brain: "06 - Sources/x.md" là thứ họ
    // thấy trong chat, còn "home/user/.../brains/Brain Default/06 - Sources/x.md" chỉ tổ rối mắt.
    const trongBrain = (p, home) => {
      const h = String(home || "").replace(/\/+$/, "");
      const s = String(p || "");
      return h && s.indexOf(h + "/") === 0 ? s.slice(h.length + 1) : s;
    };
    async function khongThayFile(missing, home) {
      const ten = String(missing).split("/").pop() || missing;
      missEl.innerHTML = `<div class="fm-miss">${WARN_ICON} ${window.t("cs.fm_miss_a")} <b>${esc(trongBrain(missing, home))}</b> ${window.t("cs.fm_miss_b")}
        <span id="fmMissWait">${window.t("cs.fm_miss_wait")}</span>
        <div class="fm-miss-hits" id="fmMissHits"></div></div>`;
      let items = [];
      try {
        const r = await fetch(`/files/search?brain=${encodeURIComponent(fbrain())}&q=${encodeURIComponent(ten)}&mode=name&limit=8`);
        items = ((await r.json()) || {}).items || [];
      } catch (e) {}
      const wait = missEl.querySelector("#fmMissWait"), hits = missEl.querySelector("#fmMissHits");
      if (!wait || !hits) return;
      if (!items.length) { wait.textContent = window.t("cs.fm_miss_none"); return; }
      wait.textContent = items.length === 1 ? window.t("cs.fm_miss_one") : window.t("cs.fm_miss_many");
      items.forEach(it => {
        const b = document.createElement("button");
        b.innerHTML = `${_fileIcon(it.ext || "")} ${esc(trongBrain(it.path, home) || it.name)}`;
        b.onclick = () => moTrongTrang(it.path, { name: it.name, ext: it.ext || "", type: "file" });
        hits.appendChild(b);
      });
    }
    // ---- Chữa file .md bị bản cũ (<= 0.33.3) làm hỏng ----------------------------------
    // Lưu note qua trình sửa trực quan hồi đó phá khối `---` đầu note và dồn dấu gạch chéo.
    // Người dùng KHÔNG có cách nào tự biết là file mình hỏng, và cũng không có lý do gì phải
    // đi tìm một nút "sửa" mà họ không biết là tồn tại. Nên: tự soi một lần khi vào trang, im
    // lặng nếu mọi thứ lành, và chỉ lên tiếng khi có thứ thật sự cần chữa.
    async function soiMdHong() {
      let items = [];
      try {
        const r = await fetch(`/files/md-hong?brain=${encodeURIComponent(fbrain())}`);
        if (!r.ok) return;                                  // server cũ chưa có -> im lặng
        items = ((await r.json()) || {}).items || [];
      } catch (e) { return; }
      if (!items.length || !fixEl.isConnected) return;
      veBangSua(items);
    }
    function veBangSua(items) {
      const n = items.length;
      fixEl.innerHTML = `<div class="fm-fix">${WARN_ICON}
        <b>${window.t("cs.fm_fix_head", { so: n })}</b>${infoBtn()}
        ${infoBody(`${window.t("cs.fm_fix_why_a")} <code>---</code> ${window.t("cs.fm_fix_why_b")}
        <code>* * *</code> ${window.t("cs.fm_fix_why_c")}`)}
        <div class="fm-fix-list" id="fmFixList"></div>
        <div class="fm-fix-act">
          <button class="s-btn" id="fmFixGo">${window.t("cs.fm_fix_go", { so: n })}</button>
          <button class="s-btn-ghost" id="fmFixNo">${window.t("cs.fm_fix_later")}</button>
        </div></div>`;
      const ds = fixEl.querySelector("#fmFixList");
      items.slice(0, 12).forEach(it => {
        const d = document.createElement("div");
        d.className = "fm-fix-row";
        d.innerHTML = `${_fileIcon(".md")} <span>${esc(trongBrain(it.path, homeRel))}</span><em>${esc(it.mo_ta || "")}</em>`;
        ds.appendChild(d);
      });
      if (n > 12) {
        const d = document.createElement("div");
        d.className = "fm-fix-row"; d.textContent = window.t("cs.fm_fix_more", { so: n - 12 });
        ds.appendChild(d);
      }
      fixEl.querySelector("#fmFixNo").onclick = () => { fixEl.innerHTML = ""; };
      fixEl.querySelector("#fmFixGo").onclick = async (ev) => {
        const b = ev.currentTarget; b.disabled = true; b.textContent = window.t("cs.fm_fixing");
        let d = {};
        try {
          const fd = new FormData();
          fd.append("brain", fbrain());
          fd.append("paths", JSON.stringify(items.map(x => x.path)));
          d = await (await fetch("/files/md-hong/sua", { method: "POST", body: fd })).json();
        } catch (e) { d = { error: e.message }; }
        const xong = (d.da_sua || []).length, hong = (d.loi || []).length;
        // Nói đúng số thật, kể cả khi có file chữa không xong - im lặng nuốt phần hỏng là
        // để người dùng tưởng đã sạch trong khi chưa.
        fixEl.innerHTML = `<div class="fm-fix${hong || d.error ? "" : " xong"}">${hong || d.error ? WARN_ICON : CHECK_ICON}
          ${d.error ? `${window.t("cs.fm_fix_err")} ${esc(d.error)}`
            : `${window.t("cs.fm_fix_done_a")} <b>${xong} file</b>.${hong ? ` ${window.t("cs.fm_fix_done_b")} <b>${hong} file</b> ${window.t("cs.fm_fix_done_c")}` : " " + window.t("cs.fm_fix_done_d")}`}
        </div>`;
        if (xong) load(cur);
      };
    }
    function crumb(rootName) {
      const parts = cur ? cur.split("/") : []; let acc = "";
      let html = `<a data-p="">${ic("house")} ${esc(rootName || "brain")}</a>`;
      parts.forEach(p => { acc = acc ? acc + "/" + p : p; html += ` / <a data-p="${esc(acc)}">${esc(p)}</a>`; });
      crumbEl.innerHTML = html;
      crumbEl.querySelectorAll("a").forEach(a => a.onclick = () => load(a.dataset.p));
    }
    function setSearchMode(mode) {
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = null;
      searchMode = mode === "content" ? "content" : "name";
      el.querySelector("#fmSearchName").classList.toggle("active", searchMode === "name");
      el.querySelector("#fmSearchContent").classList.toggle("active", searchMode === "content");
      searchInput.placeholder = searchMode === "content"
        ? window.t("cs.fm_ph_content")
        : window.t("cs.fm_ph_name");
      if (searchInput.value.trim()) runSearch();
      else searchMeta.textContent = searchMode === "content" ? window.t("cs.fm_meta_scan") : window.t("cs.fm_meta_all");
      searchInput.focus();
    }
    async function runSearch() {
      searchTimer = null;
      const q = searchInput.value.trim();
      searchClear.hidden = !q;
      if (!q) { await load(cur); return; }
      if (searchMode === "content" && q.length < 2) {
        searchSeq++;
        listEl.innerHTML = `<div class="empty" style="padding:20px;text-align:center;color:var(--text3)">${window.t("cs.fm_min2")}</div>`;
        searchMeta.textContent = window.t("cs.fm_min2_meta");
        return;
      }
      const seq = ++searchSeq;
      listEl.innerHTML = `<div class="empty" style="padding:20px;text-align:center;color:var(--text3)">${window.t("cs.fm_searching")}</div>`;
      searchMeta.textContent = searchMode === "content" ? window.t("cs.fm_scanning") : window.t("cs.fm_by_name");
      let resp, d;
      try {
        resp = await fetch(`/files/search?brain=${encodeURIComponent(fbrain())}&q=${encodeURIComponent(q)}&mode=${searchMode}&limit=100`);
        d = await resp.json().catch(() => ({}));
      } catch (e) {
        if (seq !== searchSeq) return;
        listEl.innerHTML = `<div class="empty" style="padding:20px;color:var(--red)">${window.t("cs.fm_search_err")} ${esc(e.message)}</div>`;
        searchMeta.textContent = window.t("cs.fm_search_failed");
        return;
      }
      if (seq !== searchSeq) return;
      if (!resp.ok || d.error) {
        listEl.innerHTML = `<div class="empty" style="padding:20px;color:var(--red)">${WARN_ICON} ${esc(d.error || window.t("cs.fm_search_cant"))}</div>`;
        searchMeta.textContent = window.t("cs.fm_search_failed");
        return;
      }
      const items = d.items || [];
      searchMeta.textContent = window.t("cs.fm_results", { so: items.length, kieu: searchMode === "content" ? window.t("cs.fm_kind_content") : window.t("cs.fm_kind_name") });
      if (!items.length) {
        listEl.innerHTML = `<div class="empty" style="padding:24px;text-align:center;color:var(--text3)">${window.t("cs.fm_no_match", { q: esc(q) })}</div>`;
        return;
      }
      listEl.innerHTML = "";
      items.forEach(it => listEl.appendChild(searchRow(it)));
    }
    function searchRow(it) {
      const div = document.createElement("div"); div.className = "fm-row fm-search-row";
      const target = { name: it.name, ext: it.ext || "", type: "file", size: 0 };
      const editable = TEXT_EDIT_EXTS.includes(target.ext);
      const viewable = IMG_EXTS.includes(target.ext) || target.ext === ".pdf";
      const match = it.match === "content"
        ? `${window.t("cs.fm_in_content")}${it.line ? " · " + window.t("cs.fm_line", { so: it.line }) : ""}`
        : window.t("cs.fm_match_name");
      div.innerHTML = `<span class="fm-ico">${_fileIcon(target.ext)}</span>
        <span class="fm-search-main">
          <span class="fm-search-name">${esc(it.name)}</span>
          <span class="fm-search-path">${esc(it.path || "")}</span>
          ${it.snippet ? `<span class="fm-search-snip">${esc(it.snippet)}</span>` : ""}
        </span>
        <span class="fm-search-kind">${esc(match)}</span>
        <span class="fm-row-act"><button data-act="open">${window.t("cs.fm_open")}</button><button data-act="dl" title="${window.t("cs.fm_dl_title")}">⤓ ${window.t("cs.fm_dl")}</button><button data-act="loc">${window.t("cs.fm_loc")}</button></span>`;
      const openHit = () => {
        if (editable || viewable) moTrongTrang(it.path, target);
        else window.open(rawUrl(it.path), "_blank");
      };
      div.querySelector(".fm-search-main").onclick = openHit;
      div.querySelector(".fm-ico").onclick = openHit;
      div.querySelector('[data-act="open"]').onclick = (e) => { e.stopPropagation(); openHit(); };
      div.querySelector('[data-act="dl"]').onclick = (e) => { e.stopPropagation(); _dlFile(it.path); };
      div.querySelector('[data-act="loc"]').onclick = async (e) => {
        e.stopPropagation();
        const parts = String(it.path || "").split("/");
        const name = parts.pop() || it.name;
        await load(parts.join("/"));
        revealFile(name);
      };
      return div;
    }
    function row(it) {
      const div = document.createElement("div"); div.className = "fm-row" + (it.type === "dir" ? " is-dir" : "");
      const rel = cur ? cur + "/" + it.name : it.name;
      const editable = it.type === "file" && TEXT_EDIT_EXTS.includes(it.ext);
      const viewable = it.type === "file" && (IMG_EXTS.includes(it.ext) || it.ext === ".pdf");
      let acts = "";
      if (editable) acts += `<button data-act="edit" title="${window.t("cs.fm_edit_title")}">${window.t("common.edit")}</button>`;
      else if (viewable) acts += `<button data-act="view" title="${window.t("cs.fm_view_title")}">${window.t("cs.fm_view")}</button>`;
      else if (it.type === "file") acts += `<button data-act="open" title="${window.t("cs.fm_open_tab_title")}">${window.t("cs.fm_open")}</button>`;
      acts += `<button data-act="ren" title="${window.t("cs.fm_rename_title")}">${window.t("cs.fm_rename")}</button>`;
      // Tải: MỌI loại file (không riêng .md); thư mục thì nén .zip rồi mới tải.
      acts += it.type === "dir"
        ? `<button data-act="zip" title="${window.t("cs.fm_zipfolder_title")}">⤓ Zip</button>`
        : `<button data-act="dl" title="${window.t("cs.fm_dl_title")}">⤓ ${window.t("cs.fm_dl")}</button>`;
      acts += `<button data-act="del" class="danger" title="${window.t("common.delete")}">${window.t("common.delete")}</button>`;
      div.innerHTML = `<span class="fm-ico">${it.type === "dir" ? ic("folder") : _fileIcon(it.ext)}</span>
        <span class="fm-name">${esc(it.name)}</span>
        <span class="fm-size">${it.type === "dir" ? "" : _humanSize(it.size)}</span>
        <span class="fm-row-act">${acts}</span>`;
      // Click TÊN: thư mục → mở vào; ảnh/pdf/text → xem trước; file khác → mở tab mới.
      const nameGo = it.type === "dir" ? () => load(rel)
        : (editable || viewable) ? () => moTrongTrang(rel, it)
        : () => window.open(rawUrl(rel), "_blank");
      div.querySelector(".fm-name").onclick = nameGo; div.querySelector(".fm-ico").onclick = nameGo;
      div.querySelectorAll("[data-act]").forEach(b => b.onclick = (e) => {
        e.stopPropagation(); const a = b.dataset.act;
        if (a === "edit" || a === "view") moTrongTrang(rel, it);
        else if (a === "open") window.open(rawUrl(rel), "_blank");
        else if (a === "dl") _dlFile(rel);
        else if (a === "zip") _dlFolder(rel, it.name);
        else if (a === "ren") doRename(rel, it.name);
        else if (a === "del") doDelete(rel, it.name);
      });
      return div;
    }
    // Mở file NGAY TRONG TRANG, bằng ĐÚNG trình sửa của khung chat (#noteEditor) - không popup nữa.
    //
    // Popup cũ (.fm-modal) là một trình sửa thứ hai, nghèo hơn hẳn: một ô textarea trần, không
    // WYSIWYG, không thanh định dạng, không Lùi/Tiến, không đổi tên/xoá, không phóng to. Mở cùng
    // MỘT file .md từ chat và từ trang Tệp tin lại ra hai trải nghiệm khác hẳn nhau (chủ repo báo
    // 2026-08-13). Nay mượn chính node trình sửa kia, y như cách trang Trò chuyện vẫn mượn.
    function moTrongTrang(rel, it) {
      const slot = el.querySelector("#fmEdit");
      if (!slot) { window.open(rawUrl(rel), "_blank"); return; }
      const ten = (it && it.name) || String(rel).split("/").pop();
      // Đuôi file suy từ TÊN khi người gọi không đưa: openNote chọn nhánh (soạn thảo / xem ảnh /
      // tải về) theo đuôi, thiếu đuôi là file .md cũng rơi vào cửa "hãy tải về".
      const duoi = (it && it.ext) || (ten.includes(".") ? "." + ten.split(".").pop().toLowerCase() : "");
      _fmSauKhiDong = () => { load(cur); };   // đóng trình sửa → danh sách khớp lại (file có thể vừa đổi tên/xoá)
      _borrowNoteEditor(slot);
      openNote(rel, { name: ten, ext: duoi, type: "file" });
    }
    async function doRename(rel, oldname) {
      const done = await _askFileName({ title: window.t("cs.fm_rename_title"), value: oldname, saveLabel: window.t("cs.fm_rename_do") }, (nn) => {
        const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", rel); fd.append("newname", nn);
        return _fileOpError("/files/rename", fd);
      });
      if (done) load(cur);
    }
    async function doDelete(rel, name) {
      if (!confirm(window.t("cs.fm_del_confirm", { ten: name }))) return;
      const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", rel);
      await fetch("/files/delete", { method: "POST", body: fd }); load(cur);
    }
    searchInput.oninput = () => {
      searchClear.hidden = !searchInput.value;
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = setTimeout(runSearch, 260);
    };
    searchInput.onkeydown = (e) => {
      if (e.key === "Enter") { e.preventDefault(); if (searchTimer) clearTimeout(searchTimer); runSearch(); }
      else if (e.key === "Escape" && searchInput.value) { e.stopPropagation(); load(cur); }
    };
    searchClear.onclick = () => load(cur);
    el.querySelector("#fmSearchName").onclick = () => setSearchMode("name");
    el.querySelector("#fmSearchContent").onclick = () => setSearchMode("content");
    el.querySelector("#fmUp").onclick = () => { if (upTarget !== null && upTarget !== undefined) load(upTarget); };
    el.querySelector("#fmHome").onclick = () => load(undefined);   // undefined = về brain (điểm vào mặc định)
    el.querySelector("#fmRefresh").onclick = () => load(cur);
    el.querySelector("#fmZipCur").onclick = async (e) => {
      const b = e.currentTarget, old = b.textContent;
      b.textContent = window.t("cs.fm_zipping"); b.disabled = true;
      try { await _dlFolder(cur, cur.split("/").pop() || "brain"); }
      finally { b.textContent = old; b.disabled = false; }
    };
    el.querySelector("#fmNewDir").onclick = async () => {
      const done = await _askFileName({ title: window.t("cs.fm_new_dir_title"), saveLabel: window.t("cs.fm_create_do") }, (n) => {
        const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", cur); fd.append("name", n);
        return _fileOpError("/files/mkdir", fd);
      });
      if (done) load(cur);
    };
    el.querySelector("#fmNewFile").onclick = async () => {
      const done = await _askFileName(
        { title: window.t("cs.fm_new_file_title"), placeholder: window.t("cs.fm_new_file_ph"), saveLabel: window.t("cs.fm_create_do") },
        (n) => _fileOpError("/files/write", _newFileForm((cur ? cur + "/" : "") + n)));
      if (done) load(cur);
    };
    el.querySelector("#fmUpload").onchange = async (e) => {
      for (const f of e.target.files) {
        const fd = new FormData(); fd.append("file", f); fd.append("brain", fbrain()); fd.append("path", cur);
        await fetch("/files/upload", { method: "POST", body: fd });
      }
      load(cur);
    };
    // Sau khi nạp thư mục: cuộn tới đúng file mục tiêu + tô sáng để "tìm thấy vị trí" ngay.
    function revealFile(name) {
      let hit = null;
      listEl.querySelectorAll(".fm-row").forEach(r => {
        r.classList.remove("fm-target");
        const nm = r.querySelector(".fm-name");
        if (nm && nm.textContent === name) hit = r;
      });
      if (!hit) return;
      hit.classList.add("fm-target");
      try { hit.scrollIntoView({ block: "center", behavior: "smooth" }); } catch (e) {}
    }
    // Mở đúng vị trí một mục tiêu từ chat: path trong chat tương đối GỐC BRAIN, còn load() tính theo
    // TRẦN duyệt → cần ghép tiền tố brain (home) mà /files/list trả về.
    async function openVaultTarget(brainRelDir, fileName) {
      let home = "";
      try { const d = await (await fetch(`/files/list?brain=${encodeURIComponent(fbrain())}`)).json(); home = d.home || ""; }
      catch (e) {}
      const full = brainRelDir ? (home ? home + "/" + brainRelDir : brainRelDir) : (home || undefined);
      const d = await load(full);
      // Đường dẫn hoá ra trỏ vào một FILE (server trả `focus` kèm thư mục cha): đó là thứ người
      // dùng nhắm tới, nên MỞ THẲNG ra sửa. Đây chính là cú bấm "tưởng là thư mục" - trước đây
      // nó rơi vào một trang trống ghi "Không phải thư mục".
      if (d && d.focus) { revealFile(d.focus); moTrongTrang(cur ? cur + "/" + d.focus : d.focus, { name: d.focus }); return; }
      if (!fileName) return;
      revealFile(fileName);
      // Có tên file mà thư mục này không chứa nó → cũng là một link trỏ hụt, đi tìm cho ra.
      if (!listEl.querySelector(".fm-row.fm-target")) khongThayFile(brainRelDir ? brainRelDir + "/" + fileName : fileName);
    }
    const pend = _fmPending; _fmPending = null;
    if (pend) openVaultTarget(pend.dir, pend.file);
    else load();   // undefined → điểm vào mặc định = brain (dù trần duyệt có thể là cả ổ đĩa)
    soiMdHong();   // chạy nền: im lặng nếu không có file nào hỏng
  }

  // ============================================
  // Trang Tự cải thiện (Nhiệm vụ tự động chạy nền)
  // ============================================
  // ============================================
  // Plugins page ("Công cụ"). Redesigned 2026-11-20 from an HTML mock-up the owner approved: "thiết kế lại trang plugin
  // cho nó tối giản, dễ hiểu hơn ... các nút trong cũng không được đẹp kiểu như trang nhiệm vụ". Same shape as the Tasks
  // page: a left column that filters (status, source, software on this machine), ONE flat list of rows sorted by name
  // (owner: "phần tất cả không cần chia ra thành 3 phần mà thêm tag vào"), and a drawer for everything else (commands,
  // slug, version, folder, remove). One "Add a tool" button gathers the three ways in (store, chat, .zip); the .zip
  // button also stays on its own beside it (owner: "bị thiếu nút cài file zip rồi"). Phone: the left column becomes a
  // row of chips, "+" floats in the corner and the drawer slides up from the bottom.
  // ============================================
  // The left-column choice survives leaving the page and coming back. The Connections page sets it to "machine" when it
  // sends someone here because Playwright has no browser (nhacCongCuThieu).
  let _plView = "all";
  // Polls /tools/optional only while a download runs, so the progress line moves.
  let _ctTimer = null;
  function _injectPluginCss() {
    if (document.getElementById("pl-css")) return;
    const css = `
    .pl-root{position:relative;font-size:16px}
    .pl-root .ic{width:18px;height:18px;flex:none}
    .pl-desk{display:grid;grid-template-columns:240px minmax(0,1fr);gap:24px;align-items:start}
    .pl-side{position:sticky;top:0;display:flex;flex-direction:column;gap:2px;padding-bottom:12px}
    .pl-title{font-size:22px;font-weight:700;margin:4px 10px 10px}
    .pl-li{display:flex;align-items:center;gap:10px;width:100%;min-height:40px;padding:0 10px;border:0;border-radius:10px;background:none;color:var(--text);font:inherit;font-size:16px;text-align:left;cursor:pointer}
    .pl-li:hover{background:var(--surface-2)}
    .pl-li[aria-current="true"]{background:var(--surface-3);font-weight:600}
    .pl-li .ic{color:var(--text3)}
    .pl-li[aria-current="true"] .ic{color:var(--accent)}
    .pl-li.err,.pl-li.err .ic{color:var(--red)}
    .pl-lbl{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .pl-n{color:var(--text3);font-size:14px;font-variant-numeric:tabular-nums}
    .pl-sec{margin:16px 10px 6px;font-size:13px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--text3)}
    .pl-sfoot{margin-top:14px;padding-top:12px;border-top:1px solid var(--hairline)}
    .pl-main{min-width:0;padding-bottom:calc(96px + env(safe-area-inset-bottom,0px))}
    .pl-top{position:sticky;top:-24px;z-index:3;margin-top:-24px;padding:24px 0 12px;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px)}
    .pl-head{display:flex;align-items:center;gap:10px;margin-bottom:12px}
    .pl-head h2{flex:1;min-width:0;margin:0;font-size:21px}
    .pl-head h2 small{margin-left:8px;color:var(--text3);font-weight:500;font-size:16px;font-variant-numeric:tabular-nums}
    .pl-search{display:flex;align-items:center;gap:10px;padding:0 8px 0 14px;border:1px solid var(--hairline);border-radius:12px;background:var(--surface-1);color:var(--text3)}
    .pl-search:focus-within{border-color:var(--accent-line)}
    .pl-search input{flex:1;min-width:0;min-height:44px;border:0;outline:0;background:none;color:var(--text);font:inherit;font-size:16px}
    .pl-search input::-webkit-search-cancel-button{display:none}
    .pl-clear{flex:none;width:32px;height:32px;border:0;border-radius:8px;background:none;color:var(--text3);cursor:pointer;display:grid;place-items:center}
    .pl-clear:hover{background:var(--surface-2)}
    .pl-clear[hidden],.pl-search[hidden]{display:none}
    .pl-chips{display:none}
    .pl-btn{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:40px;padding:0 14px;border-radius:10px;border:1px solid var(--hairline);background:var(--surface-2);color:var(--text);font:inherit;font-weight:600;cursor:pointer;white-space:nowrap;text-decoration:none}
    .pl-btn:hover{background:var(--surface-3)}
    .pl-btn.sm{min-height:34px;padding:0 12px;font-size:14.5px}
    .pl-btn.pri{background:var(--accent-solid);border-color:var(--accent-solid);color:var(--on-accent)}
    .pl-btn.ghost{background:none}
    .pl-btn.danger{color:var(--red)}
    .pl-btn:disabled{opacity:.5;cursor:default}
    .pl-btn .ic{width:17px;height:17px}
    .pl-gate{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 12px;padding:10px 12px;border:1px solid var(--warn-line);border-radius:12px;background:var(--warn-wash);color:var(--warn-ink);font-size:15px}
    .pl-list{background:var(--surface-1);border:1px solid var(--hairline);border-radius:16px;overflow:hidden}
    .pl-row{display:flex;align-items:center;gap:6px;padding-right:6px;border-bottom:1px solid var(--hairline)}
    .pl-row:last-child{border-bottom:0}
    .pl-row:hover{background:var(--surface-1)}
    .pl-rmain{flex:1;min-width:0;display:flex;flex-direction:column;gap:3px;padding:13px 6px 13px 16px;border:0;background:none;color:var(--text);font:inherit;text-align:left;cursor:pointer}
    .pl-nm{font-weight:600;font-size:16.5px;overflow-wrap:anywhere}
    .pl-row.off .pl-nm{color:var(--text3)}
    .pl-ds{color:var(--text2);font-size:14.5px;line-height:1.45;display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden}
    .pl-ds.two{-webkit-line-clamp:2}
    .pl-meta{display:flex;flex-wrap:wrap;align-items:center;gap:2px 12px;margin-top:1px;color:var(--text3);font-size:13.5px}
    .pl-meta > span{display:inline-flex;align-items:center;gap:6px}
    .pl-dot{width:8px;height:8px;border-radius:50%;display:inline-block;flex:none;background:currentColor}
    .p-readonly{color:var(--green)} .p-safe{color:var(--link-ink)} .p-full{color:var(--accent-ink)}
    .pl-tag{padding:1px 8px;border-radius:999px;font-weight:600;font-size:12.5px;background:var(--surface-2);color:var(--text2)}
    .pl-tag.mine{background:var(--accent-wash-2);color:var(--accent-ink)}
    .pl-tag.pack{background:var(--info-wash);color:var(--link-ink)}
    .pl-st{padding:1px 8px;border-radius:999px;font-weight:600;font-size:12.5px}
    .pl-st.warn{background:var(--warn-wash);color:var(--warn-ink)}
    .pl-st.bad{background:var(--danger-wash);color:var(--red)}
    .pl-sw{flex:none;display:flex;align-items:center;justify-content:center;width:56px;height:44px;padding:0;border:0;background:transparent;cursor:pointer}
    .pl-sw:focus-visible{outline:2px solid var(--accent-solid);outline-offset:2px;border-radius:8px}
    .pl-tr{position:relative;display:block;width:44px;height:26px;border-radius:999px;background:var(--surface-3);transition:background .15s}
    .pl-kn{position:absolute;top:3px;left:3px;width:20px;height:20px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(28,26,36,.3);transition:left .15s}
    .pl-sw[aria-checked="true"] .pl-tr{background:var(--accent-solid)}
    .pl-sw[aria-checked="true"] .pl-kn{left:21px}
    .pl-sw:disabled{opacity:.5;cursor:wait}
    .pl-bypack{flex:none;display:inline-flex;align-items:center;gap:2px;min-height:44px;padding:0 6px 0 10px;border:0;border-radius:10px;background:none;color:var(--text3);font:inherit;font-size:14px;cursor:pointer;white-space:nowrap}
    .pl-bypack:hover{background:var(--surface-2);color:var(--text)}
    .pl-bypack .ic{width:15px;height:15px}
    .pl-empty{padding:28px 16px;text-align:center;color:var(--text3)}
    .pl-empty .pl-btn{margin-top:10px}
    .pl-fold{display:flex;align-items:center;gap:8px;min-height:44px;margin:16px 4px 4px;border:0;background:none;color:var(--text3);font:inherit;font-size:15px;cursor:pointer}
    .pl-fold .ic{transition:transform .15s}
    .pl-fold[aria-expanded="true"] .ic{transform:rotate(90deg)}
    .pl-intro{margin:2px 4px 14px;max-width:640px;color:var(--text2);font-size:15px}
    .pl-mrow{display:flex;align-items:center;gap:14px;padding:14px 14px 14px 16px;border-bottom:1px solid var(--hairline)}
    .pl-mrow:last-child{border-bottom:0}
    .pl-mic{width:40px;height:40px;flex:none;border-radius:12px;background:var(--surface-2);color:var(--text2);display:grid;place-items:center}
    .pl-mic .ic{width:20px;height:20px}
    .pl-mbody{flex:1;min-width:0;display:flex;flex-direction:column;gap:3px}
    .pl-mbody .pl-nm{display:flex;align-items:center;gap:6px}
    .pl-mst{display:inline-flex;align-items:center;gap:6px;font-size:13.5px}
    .pl-mst.ok{color:var(--green)} .pl-mst.busy{color:var(--info-ink)} .pl-mst.none{color:var(--text3)}
    .pl-why{color:var(--text3);font-size:13.5px;overflow-wrap:anywhere}
    .pl-why.busy{color:var(--info-ink)} .pl-why.bad{color:var(--red)}
    .pl-fab{display:none}
    .pl-scrim{position:fixed;inset:0;z-index:60;background:var(--scrim)}
    .pl-drawer{position:fixed;top:0;right:0;bottom:0;z-index:61;width:min(440px,100vw);overflow-y:auto;background:var(--panel-solid);border-left:1px solid var(--hairline);box-shadow:var(--shadow-3);padding:16px 22px calc(28px + env(safe-area-inset-bottom,0px));display:flex;flex-direction:column;gap:16px;font-size:16px;color:var(--text)}
    .pl-dh{display:flex;align-items:center;justify-content:space-between;gap:10px;color:var(--text3);font-size:14px}
    .pl-dh > span{display:inline-flex;align-items:center;gap:8px}
    .pl-x{width:40px;height:40px;flex:none;border:0;border-radius:10px;background:none;color:var(--text2);cursor:pointer;display:grid;place-items:center}
    .pl-x:hover{background:var(--surface-2)}
    .pl-dtitle{display:flex;align-items:flex-start;gap:12px}
    .pl-dtitle h3{flex:1;min-width:0;margin:6px 0 0;font-size:21px;line-height:1.3;overflow-wrap:anywhere}
    .pl-ddesc{margin:0;color:var(--text2);line-height:1.55;overflow-wrap:anywhere}
    .pl-note{padding:10px 12px;border-radius:12px;background:var(--surface-2);color:var(--text2);font-size:15px}
    .pl-note.bad{background:var(--danger-wash);color:var(--red);overflow-wrap:anywhere}
    .pl-blk{display:flex;flex-direction:column;gap:8px;padding-top:14px;border-top:1px solid var(--hairline)}
    .pl-cap{font-size:13px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--text3)}
    .pl-permbox{display:flex;align-items:flex-start;gap:10px}
    .pl-permbox .ic{margin-top:3px}
    .pl-permbox b{display:block}
    .pl-permbox p{margin:2px 0 0;color:var(--text2);font-size:15px}
    .pl-cmds{display:flex;flex-wrap:wrap;gap:6px}
    .pl-cmd{display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:8px;background:var(--surface-2);color:var(--text2);font-family:var(--mono);font-size:13px;overflow-wrap:anywhere}
    .pl-cmd .ic{width:13px;height:13px}
    .pl-kv{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:32px;font-size:15px}
    .pl-kv > span:first-child{flex:none;color:var(--text3)}
    .pl-kv > span:last-child{min-width:0;text-align:right;overflow-wrap:anywhere}
    .pl-kv code{font-family:var(--mono);font-size:13px}
    .pl-acts{display:flex;flex-wrap:wrap;gap:8px}
    .pl-sheet{position:fixed;z-index:61;left:50%;top:50%;transform:translate(-50%,-50%);width:min(420px,calc(100vw - 32px));max-height:86vh;overflow-y:auto;background:var(--panel-solid);border:1px solid var(--hairline);border-radius:18px;box-shadow:var(--shadow-3);padding:14px;font-size:16px;color:var(--text)}
    .pl-sheet-h{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:0 2px 0 6px}
    .pl-sheet-h b{font-size:18px;overflow-wrap:anywhere}
    .pl-opt{display:flex;align-items:flex-start;gap:14px;width:100%;padding:12px;border:0;border-radius:12px;background:none;color:var(--text);font:inherit;text-align:left;cursor:pointer}
    .pl-opt:hover{background:var(--surface-2)}
    .pl-opt .pl-mic{width:42px;height:42px}
    .pl-opt.first .pl-mic{background:var(--accent-wash-2);color:var(--accent)}
    .pl-opt b{display:block;font-size:16px}
    .pl-opt span span{color:var(--text3);font-size:14.5px}
    .pl-sheet-foot{display:flex;padding:8px 12px 2px;color:var(--text3);font-size:14px}
    .pl-confirm p{margin:6px 6px 14px;color:var(--text2)}
    .pl-confirm .pl-acts{justify-content:flex-end}
    .pl-toast{position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom,0px));transform:translateX(-50%);z-index:80;max-width:calc(100vw - 32px);padding:12px 16px;border-radius:12px;background:var(--text);color:var(--bg);font-size:15px;box-shadow:var(--shadow-2);display:flex;align-items:center;gap:14px}
    .pl-toast[hidden]{display:none}
    .pl-toast button{border:0;background:none;color:var(--accent);font:inherit;font-weight:700;cursor:pointer;padding:4px}
    @media (max-width: 860px){
      .pl-desk{display:block}
      .pl-side{display:none}
      .pl-top{top:-16px;margin-top:-16px;padding-top:12px}
      .pl-head h2{font-size:22px}
      .pl-head .pl-addbtn{display:none}
      .pl-head .pl-btn{min-height:40px;padding:0 12px;font-size:15px}
      .pl-chips{display:flex;gap:8px;overflow-x:auto;margin:12px -14px 0;padding:0 14px 2px;scrollbar-width:none}
      .pl-chips::-webkit-scrollbar{display:none}
      .pl-chipf{flex:none;display:inline-flex;align-items:center;gap:6px;min-height:40px;padding:0 14px;border:1px solid var(--hairline);border-radius:999px;background:var(--surface-1);color:var(--text2);font:inherit;font-size:15px;font-weight:600;cursor:pointer}
      .pl-chipf[aria-pressed="true"]{background:var(--text);border-color:var(--text);color:var(--bg)}
      .pl-chipf[aria-pressed="true"] .pl-n{color:inherit;opacity:.7}
      .pl-nm{font-size:17px}
      .pl-ds{font-size:15px;-webkit-line-clamp:2}
      .pl-rmain{padding:14px 4px 14px 14px}
      .pl-mrow{flex-wrap:wrap}
      .pl-mrow > .pl-btn{margin-left:54px}
      .pl-fab{display:grid;place-items:center;position:fixed;right:max(18px,env(safe-area-inset-right,0px));bottom:calc(18px + env(safe-area-inset-bottom,0px));z-index:20;width:56px;height:56px;border-radius:50%;border:0;background:var(--accent-solid);color:var(--on-accent);cursor:pointer;box-shadow:var(--shadow-2)}
      .pl-fab .ic{width:26px;height:26px}
      .pl-drawer{top:auto;left:0;width:100vw;max-height:88vh;border-left:0;border-top:1px solid var(--hairline);border-radius:20px 20px 0 0;padding-top:10px}
      .pl-toast{bottom:calc(90px + env(safe-area-inset-bottom,0px))}
    }
    @media (prefers-reduced-motion: reduce){.pl-tr,.pl-kn,.pl-fold .ic{transition:none}}`;
    const st = document.createElement("style"); st.id = "pl-css"; st.textContent = css; document.head.appendChild(st);
  }

  async function renderPlugins(el) {
    _injectExtraCss();
    _injectPluginCss();
    const myGen = _renderGen;   // a page switch bumps _renderGen: a late load must not draw into the next page
    el.innerHTML = `<div class="empty pg-loading">${esc(t("common.loading"))}</div>`;
    const tt = (k, o) => window.t(k, o);

    const PERM = {
      readonly: { label: "cs.pl_perm_readonly", long: "cs.pl_perm_readonly_long", icon: "eye" },
      safe: { label: "cs.pl_perm_safe", long: "cs.pl_perm_safe_long", icon: "pencil" },
      full: { label: "cs.pl_perm_full", long: "cs.pl_perm_full_long", icon: "send" },
    };
    const permOf = (p) => (PERM[p.min_mode] ? p.min_mode : "readonly");
    // User and vault plugins are both "yours"; the vault ones also carry a "this brain" tag.
    const srcOf = (p) => p.source === "bundled" ? "bundled" : p.source === "pack" ? "pack" : "mine";
    const stateOf = (p) => p.error ? "err" : p.enabled ? "on" : "off";
    const VIEWS = [
      { k: "all", label: "cs.pl_f_all", icon: "layers" },
      { k: "on", label: "cs.pl_f_on", icon: "circle-check" },
      { k: "off", label: "cs.pl_f_off", icon: "circle" },
      { k: "err", label: "cs.pl_f_err", icon: "triangle-alert" },
      { k: "mine", label: "cs.pl_grp_mine", icon: "user", sec: "cs.pl_sec_source" },
      { k: "pack", label: "cs.pl_grp_pack", icon: "package" },
      { k: "bundled", label: "cs.pl_v_bundled", title: "cs.pl_grp_bundled", icon: "sparkle" },
      { k: "machine", label: "cs.pl_v_machine", chip: "cs.pl_v_machine_short", icon: "cpu", sec: "cs.pl_sec_machine" },
    ];
    const SRC_ICON = { mine: "user", pack: "package", bundled: "sparkle" };
    // Views that mix sources: there a row says where it comes from with a tag. Built-in is the default, so it gets none.
    const MIXED = new Set(["all", "on", "off", "err"]);
    const ui = { q: "", data: null, tools: [], refocus: "", rmOpen: false, openSlug: "" };

    // Accent-insensitive, every word must match somewhere: "lich dang" finds "Lịch đăng bài".
    const haystack = (p) => _vtNoAccent([p.name, p.slug, p.description, p.author,
      (p.tools || []).join(" "), (p.hooks || []).join(" ")].join(" "));
    const matches = (p, words) => { const h = haystack(p); return words.every(w => h.includes(w)); };
    const typed = () => _vtNoAccent(ui.q).split(/\s+/).filter(Boolean);
    const plugins = () => (ui.data && ui.data.plugins) || [];
    const findP = (slug) => plugins().find(p => p.slug === slug);
    const inView = (p, k) => (MIXED.has(k) ? (k === "all" || stateOf(p) === k) : srcOf(p) === k);
    const count = (k) => k === "machine" ? ui.tools.length : plugins().filter(p => !p.removed && inView(p, k)).length;

    // ---------- toast and layers (drawer, sheets) hang off <body>, so leaving the page removes them ----------
    let layer = null, lastFocus = null, toastEl = null, toastTimer = 0;
    function closeLayer(quiet) {
      if (!layer) return;
      layer.remove(); layer = null; ui.openSlug = "";
      if (!quiet && lastFocus && lastFocus.isConnected) { try { lastFocus.focus({ preventScroll: true }); } catch (e) {} }
    }
    function openLayer(html) {
      const keep = layer ? lastFocus : document.activeElement;
      closeLayer(true);
      lastFocus = keep;
      layer = document.createElement("div");
      layer.className = "pl-layer";
      layer.innerHTML = `<div class="pl-scrim" data-close></div>${html}`;
      layer.addEventListener("click", onClick);
      document.body.appendChild(layer);
      const f = layer.querySelector("[data-autofocus]") || layer.querySelector(".pl-x") || layer.querySelector("button");
      if (f) { try { f.focus({ preventScroll: true }); } catch (e) {} }
    }
    function toast(msg, undo) {
      if (!toastEl || !toastEl.isConnected) {
        toastEl = document.createElement("div");
        toastEl.className = "pl-toast"; toastEl.setAttribute("role", "status");
        document.body.appendChild(toastEl);
      }
      toastEl.innerHTML = `<span>${esc(msg)}</span>` + (undo ? `<button type="button">${esc(tt("cs.pl_undo"))}</button>` : "");
      toastEl.hidden = false;
      const b = toastEl.querySelector("button");
      if (b) b.onclick = () => { toastEl.hidden = true; undo(); };
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => { if (toastEl) toastEl.hidden = true; }, 5000);
    }
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      if (layer) { e.preventDefault(); closeLayer(); }
    };
    document.addEventListener("keydown", onKey);
    _pageLeave = () => {
      closeLayer(true);
      document.removeEventListener("keydown", onKey);
      clearTimeout(_ctTimer); _ctTimer = null;
      if (toastEl) toastEl.remove();
    };

    // ---------- rows ----------
    const swHtml = (p) => `<button type="button" class="pl-sw" role="switch" aria-checked="${p.enabled ? "true" : "false"}" data-sw="${esc(p.slug)}" title="${esc(tt(p.enabled ? "studio.tog_on" : "studio.tog_off"))}" aria-label="${esc(tt("cs.pl_sw_aria", { ten: p.name }))}"><span class="pl-tr"><span class="pl-kn"></span></span></button>`;
    function tagHtml(p) {
      if (p.source === "vault") return `<span class="pl-tag mine">${esc(tt("cs.pl_src_vault"))}</span>`;
      if (!MIXED.has(_plView)) return "";
      if (srcOf(p) === "mine") return `<span class="pl-tag mine">${esc(tt("cs.pl_tag_mine"))}</span>`;
      if (srcOf(p) === "pack") return `<span class="pl-tag pack">${esc(tt("cs.pl_tag_pack"))}</span>`;
      return "";
    }
    function rowHtml(p) {
      const pk = permOf(p);
      const state = stateOf(p);
      const st = p.error ? `<span class="pl-st bad">${esc(tt("cs.pl_st_err"))}</span>`
        : p.gated ? `<span class="pl-st warn">${esc(tt("cs.pl_st_gated"))}</span>`
        : (p.enabled && !p.loaded) ? `<span class="pl-st warn">${esc(tt("cs.pl_st_idle"))}</span>` : "";
      const n = (p.tools || []).length;
      // A store plugin follows its whole pack, so it is switched and removed in the store: no switch here, a small
      // "By pack >" that opens the drawer with the way there.
      const right = p.removed
        ? `<button type="button" class="pl-btn sm ghost" data-restore="${esc(p.slug)}">${ic("undo-2")}${esc(tt("store.reinstall"))}</button>`
        : p.source === "pack"
          ? `<button type="button" class="pl-bypack" data-open="${esc(p.slug)}">${esc(tt("cs.pl_by_pack"))}${ic("chevron-right")}</button>`
          : swHtml(p);
      return `<div class="pl-row${state === "off" ? " off" : ""}" data-slug="${esc(p.slug)}">`
        + `<button type="button" class="pl-rmain" data-open="${esc(p.slug)}">`
        + `<span class="pl-nm">${esc(p.name)}</span>`
        + (p.description ? `<span class="pl-ds">${esc(p.description)}</span>` : "")
        + `<span class="pl-meta"><span class="p-${pk}"><i class="pl-dot"></i>${esc(tt(PERM[pk].label))}</span>`
        + `<span>${esc(tt("cs.pl_n_cmds", { count: n }))}${(p.hooks || []).length ? " · " + esc(tt("cs.pl_has_hook")) : ""}</span>`
        + st + tagHtml(p) + `</span></button>${right}</div>`;
    }

    // ---------- left column (desktop) and chips (phone): the same list of views ----------
    function drawNav() {
      const side = el.querySelector("#plSide"), chips = el.querySelector("#plChips");
      if (!side || !chips) return;
      const views = VIEWS.filter(v => !((v.k === "err" || v.k === "machine") && !count(v.k)));
      if (!views.some(v => v.k === _plView)) _plView = "all";
      let h = `<div class="pl-title">${esc(tt("page.plugins.label"))}</div>`;
      views.forEach(v => {
        if (v.sec) h += `<div class="pl-sec">${esc(tt(v.sec))}</div>`;
        h += `<button type="button" class="pl-li${v.k === "err" ? " err" : ""}" data-view="${v.k}" aria-current="${_plView === v.k}">${ic(v.icon)}<span class="pl-lbl">${esc(tt(v.label))}</span><span class="pl-n">${count(v.k)}</span></button>`;
      });
      h += `<div class="pl-sfoot"><button type="button" class="pl-li" data-store>${ic("package")}<span class="pl-lbl">${esc(tt("cs.pl_open_store"))}</span>${ic("chevron-right")}</button></div>`;
      side.innerHTML = h;
      chips.innerHTML = views.map(v => `<button type="button" class="pl-chipf" data-view="${v.k}" aria-pressed="${_plView === v.k}">${esc(tt(v.chip || v.label))}<span class="pl-n">${count(v.k)}</span></button>`).join("");
    }

    // ---------- software on this machine ----------
    function drawMachine(host) {
      const ST = { san_sang: ["ok", "cs.ct_san_sang"], dang_cai: ["busy", "cs.ct_dang_cai"], chua_cai: ["none", "cs.ct_chua_cai"] };
      const ICON = { browser: "globe", local_ear: "mic" };
      host.innerHTML = `<p class="pl-intro">${esc(tt("cs.ct_intro"))}</p><div class="pl-list">` + ui.tools.map(ct => {
        const s = ST[ct.trang_thai] || ST.chua_cai;
        const size = ct.dung_luong || (ct.trang_thai === "chua_cai" ? ct.dung_luong_uoc : "") || "";
        // Server description: two clamped lines, the full text in (i) when it is long (0.214.0).
        const longD = (ct.mo_ta || "").length > 100;
        const btn = ct.trang_thai === "dang_cai"
          ? `<button type="button" class="pl-btn sm ghost" disabled>${esc(tt("cs.ct_dang_cai"))}</button>`
          : ct.go_duoc ? `<button type="button" class="pl-btn sm ghost" data-mrm="${esc(ct.id)}">${esc(tt("cs.ct_go"))}</button>`
          : ct.trang_thai === "chua_cai" ? `<button type="button" class="pl-btn sm pri" data-minst="${esc(ct.id)}">${esc(tt(ct.loi ? "cs.ct_cai_lai" : "cs.ct_cai"))}</button>` : "";
        return `<div class="pl-mrow"><span class="pl-mic">${ic(ICON[ct.id] || "cpu")}</span><div class="pl-mbody">`
          + `<span class="pl-nm">${esc(ct.ten)}${longD ? infoBtn() : ""}</span>${longD ? infoBody(esc(ct.mo_ta)) : ""}`
          + (ct.mo_ta ? `<span class="pl-ds two">${esc(ct.mo_ta)}</span>` : "")
          + `<span class="pl-mst ${s[0]}"><i class="pl-dot"></i>${esc(tt(s[1]))}${size ? " · " + esc(size) : ""}</span>`
          + (ct.ly_do ? `<span class="pl-why">${esc(ct.ly_do)}</span>` : "")
          + (ct.tien_do && ct.trang_thai === "dang_cai" ? `<span class="pl-why busy">${esc(ct.tien_do)}</span>` : "")
          + (ct.loi ? `<span class="pl-why bad">${esc(ct.loi)}</span>` : "")
          + `</div>${btn}</div>`;
      }).join("") + `</div>`;
    }

    // Redraws the list and the left column, never the search box: a toggle reloads the data, and rebuilding the box
    // would drop what the person typed and the keyboard focus with it.
    function drawList() {
      const host = el.querySelector("#plCards");
      if (!host || !ui.data) return;
      drawNav();
      const title = el.querySelector("#plTitle"), rm = el.querySelector("#plRemoved");
      const machine = _plView === "machine";
      el.querySelector("#plSearchBox").hidden = machine;
      if (machine) {
        title.textContent = tt("cs.pl_v_machine");
        rm.innerHTML = "";
        drawMachine(host);
        return;
      }
      const words = typed();
      const all = plugins().slice().sort((a, b) => (a.name || "").localeCompare(b.name || "", LOC()));
      const shown = all.filter(p => !p.removed && inView(p, _plView) && (!words.length || matches(p, words)));
      const v = VIEWS.find(x => x.k === _plView) || VIEWS[0];
      title.innerHTML = `${esc(tt(v.title || v.label))}<small>${shown.length}</small>`;
      if (!all.some(p => !p.removed)) {
        host.innerHTML = `<div class="pl-empty">${esc(tt("cs.pl_empty_a"))} ${esc(ui.data.global_dir || tt("cs.pl_dir_fallback"))} ${esc(tt("cs.pl_empty_b"))}</div>`;
      } else if (!shown.length) {
        host.innerHTML = words.length
          ? `<div class="pl-empty">${esc(tt("cs.pl_no_match", { q: ui.q.trim() }))}<br><button type="button" class="pl-btn sm" data-clear>${esc(tt("cs.pl_clear"))}</button></div>`
          : _plView === "mine"
            ? `<div class="pl-empty">${esc(tt("cs.pl_empty_mine"))}<br><button type="button" class="pl-btn sm" data-ask-chat>${ic("message-circle")}${esc(tt("cs.pl_empty_mine_btn"))}</button></div>`
            : _plView === "pack"
              ? `<div class="pl-empty">${esc(tt("cs.pl_no_match_f"))}<br><button type="button" class="pl-btn sm" data-store>${ic("package")}${esc(tt("cs.pl_open_store"))}</button></div>`
              : `<div class="pl-empty">${esc(tt("cs.pl_no_match_f"))}</div>`;
      } else {
        host.innerHTML = `<div class="pl-list">${shown.map(rowHtml).join("")}</div>`;
      }
      // "Remove" differs from "off" in intent, so a removed plugin leaves the list for a folded section at the bottom.
      const gone = all.filter(p => p.removed && (!words.length || matches(p, words)));
      rm.innerHTML = !gone.length ? ""
        : `<button type="button" class="pl-fold" data-fold aria-expanded="${ui.rmOpen}">${ic("chevron-right")}${esc(tt("cs.pl_removed_head"))} (${gone.length})</button>`
          + (ui.rmOpen ? `<div class="pl-list">${gone.map(rowHtml).join("")}</div>` : "");
      if (ui.refocus) {
        const sw = el.querySelector(`.pl-row[data-slug="${CSS.escape(ui.refocus)}"] .pl-sw`);
        ui.refocus = "";
        if (sw) sw.focus({ preventScroll: true });
      }
    }

    function setQuery(q) {
      ui.q = q;
      const inp = el.querySelector("#plSearch");
      if (inp && inp.value !== q) inp.value = q;
      const x = el.querySelector("#plClear");
      if (x) x.hidden = !q;
      drawList();
    }

    // ---------- drawer and sheets ----------
    function openDetail(p) {
      const pk = permOf(p), src = srcOf(p);
      const head = p.source === "vault" ? tt("cs.pl_src_vault") : tt(src === "mine" ? "cs.pl_grp_mine" : src === "pack" ? "cs.pl_grp_pack" : "cs.pl_grp_bundled");
      const cmds = (p.tools || []).map(x => `<span class="pl-cmd">${ic("wrench")}${esc(x)}</span>`).join("")
        + (p.hooks || []).map(x => `<span class="pl-cmd">${ic("webhook")}${esc(x)}</span>`).join("");
      const nCmds = (p.tools || []).length + (p.hooks || []).length;
      const notes = (p.source === "pack" ? `<div class="pl-note">${esc(tt("cs.pl_d_pack_note"))}</div>` : "")
        + (src === "mine" && !p.enabled && !p.removed ? `<div class="pl-note">${esc(tt("cs.pl_d_off_note"))}</div>` : "")
        + (p.gated ? `<div class="pl-note">${esc(tt("cs.pl_gate_head"))}</div>` : "")
        + (p.error ? `<div class="pl-note bad">${esc(p.error)}</div>` : "");
      const kv = (k, v) => `<div class="pl-kv"><span>${esc(tt(k))}</span><span>${v}</span></div>`;
      const facts = kv("cs.pl_d_slug", `<code>${esc(p.slug)}</code>`)
        + (p.version ? kv("cs.pl_d_version", esc(p.version)) : "")
        + (p.author ? kv("cs.pl_d_author", esc(p.author)) : "")
        + (src === "mine" && p.dir ? kv("cs.pl_d_dir", `<code>${esc(p.dir)}</code>`) : "");
      const acts = (p.page ? `<a class="pl-btn" href="${esc(safeHref(p.page))}" target="_blank" rel="noopener">${ic("external-link")}${esc(tt("cs.pl_open_page"))}</a>` : "")
        + (p.source === "pack" ? `<button type="button" class="pl-btn" data-store>${ic("package")}${esc(tt("cs.pl_manage_store"))}</button>` : "")
        + (p.removed ? `<button type="button" class="pl-btn" data-restore="${esc(p.slug)}">${ic("undo-2")}${esc(tt("store.reinstall"))}</button>` : "");
      // The dangerous action stands alone at the very end.
      const danger = p.source === "pack" || p.removed ? ""
        : `<div class="pl-blk"><div class="pl-acts"><button type="button" class="pl-btn ghost danger" data-rm="${esc(p.slug)}">${ic("trash-2")}${esc(tt("cs.pl_d_remove"))}</button></div></div>`;
      openLayer(`<aside class="pl-drawer" role="dialog" aria-modal="true" aria-label="${esc(p.name)}">`
        + `<div class="pl-dh"><span>${ic(SRC_ICON[src])}${esc(head)}</span><button type="button" class="pl-x" data-close aria-label="${esc(tt("common.close"))}">${ic("x")}</button></div>`
        + `<div class="pl-dtitle"><h3>${esc(p.name)}</h3>${p.source === "pack" || p.removed ? "" : swHtml(p)}</div>`
        + notes
        + (p.description ? `<p class="pl-ddesc">${esc(p.description)}</p>` : "")
        + `<div class="pl-blk"><span class="pl-cap">${esc(tt("cs.pl_d_perm"))}</span><div class="pl-permbox p-${pk}">${ic(PERM[pk].icon)}<div><b>${esc(tt(PERM[pk].label))}</b><p>${esc(tt(PERM[pk].long))}</p></div></div></div>`
        + (nCmds ? `<div class="pl-blk"><span class="pl-cap">${esc(tt("cs.pl_d_cmds", { count: nCmds }))}</span><div class="pl-cmds">${cmds}</div></div>` : "")
        + `<div class="pl-blk">${facts}</div>`
        + (acts ? `<div class="pl-acts">${acts}</div>` : "")
        + danger + `</aside>`);
      ui.openSlug = p.slug;
    }

    function openAdd() {
      const dir = esc((ui.data && ui.data.global_dir) || "");
      openLayer(`<div class="pl-sheet" role="dialog" aria-modal="true" aria-label="${esc(tt("cs.pl_add"))}">`
        + `<div class="pl-sheet-h"><b>${esc(tt("cs.pl_add"))}</b><button type="button" class="pl-x" data-close aria-label="${esc(tt("common.close"))}">${ic("x")}</button></div>`
        + `<button type="button" class="pl-opt first" data-store data-autofocus><span class="pl-mic">${ic("package")}</span><span><b>${esc(tt("cs.pl_add_store_t"))}</b><span>${esc(tt("cs.pl_add_store_d"))}</span></span></button>`
        + `<button type="button" class="pl-opt" data-ask-chat><span class="pl-mic">${ic("message-circle")}</span><span><b>${esc(tt("cs.pl_add_chat_t"))}</b><span>${esc(tt("cs.pl_add_chat_d"))}</span></span></button>`
        + `<button type="button" class="pl-opt" data-zip><span class="pl-mic">${ic("file-up")}</span><span><b>${esc(tt("plzip.btn"))}</b><span>${esc(tt("cs.pl_add_zip_d"))}</span></span></button>`
        + `<div class="pl-sheet-foot">${infoPair(`${esc(tt("cs.pl_dir_a"))} <code>${dir}</code> ${esc(tt("cs.pl_dir_b"))} <code>plugin.yaml</code> + <code>plugin.py</code>${esc(tt("cs.pl_dir_c"))}<br>${esc(tt("cs.pl_intro_a"))} <b>tool</b> ${esc(tt("cs.pl_intro_b"))} <b>hook</b> ${esc(tt("cs.pl_intro_c"))}<br><br>${esc(tt("plzip.btn_info"))}`)}</div></div>`);
    }

    function confirmSheet(title, body, yesAttr, yesLabel) {
      openLayer(`<div class="pl-sheet pl-confirm" role="alertdialog" aria-modal="true" aria-label="${esc(title)}">`
        + `<div class="pl-sheet-h"><b>${esc(title)}</b></div><p>${esc(body)}</p>`
        + `<div class="pl-acts"><button type="button" class="pl-btn ghost" data-close data-autofocus>${esc(tt("common.cancel"))}</button>`
        + `<button type="button" class="pl-btn danger" ${yesAttr}>${ic("trash-2")}${esc(yesLabel)}</button></div></div>`);
    }

    // ---------- actions ----------
    const post = async (url, fields) => {
      const fd = new FormData();
      Object.entries(fields).forEach(([k, v]) => fd.append(k, v));
      fd.append("brain", fbrain());
      try { return await (await fetch(url, { method: "POST", body: fd })).json(); } catch (e) { return { error: e.message }; }
    };
    async function toggle(p, btn) {
      if (btn) btn.disabled = true;
      ui.refocus = p.slug;   // the row is redrawn: hand the keyboard focus to its new switch
      const r = await post("/plugins/toggle", { slug: p.slug, enabled: p.enabled ? "0" : "1" });
      if (r && r.error) alert(r.error);
      else if (r && r.note) alert(r.note);
      else toast(tt(p.enabled ? "cs.pl_t_off" : "cs.pl_t_on", { ten: p.name }));
      await load();
    }
    // Remove does not delete the files of the install: the code tree is read-only on Docker, and a git pull would bring
    // them back. The plugin is marked removed and its tools leave every brain.
    async function setRemoved(p, removed) {
      const r = await post("/plugins/remove", { slug: p.slug, removed: removed ? "1" : "0" });
      if (r && r.error) { alert(r.error); return load(); }
      if (removed) toast(tt("cs.pl_t_removed", { ten: p.name }), () => setRemoved(p, false));
      else toast(tt("cs.pl_t_restored", { ten: p.name }));
      await load();
    }
    async function machineAction(id, what) {
      try {
        await fetch(`/tools/optional/${what}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id }) });
      } catch (e) {}
      await loadTools();
    }
    function pickZip() {
      // Called straight from the click: the browser opens a file picker only inside the user's gesture. packs.js is
      // already loaded when this page draws (NHOM_TRANG.plugins).
      if (!window.JavisPacks || !window.JavisPacks.caiPluginZip) return;
      window.JavisPacks.caiPluginZip({
        brain: fbrain(), maxMb: (ui.data && ui.data.zip_max_mb) || 25,
        // After an install: clear search and filter so the new (off) row shows, focus its switch.
        xong: (r) => {
          _plView = "all";
          setQuery("");
          if (r && r.kind === "plugin" && r.slug) ui.refocus = r.slug;
          load();
        },
      });
    }
    const goStore = () => _goiNhom("packs", () => {
      // Pass this page too, so the store draws a way back here.
      if (window.JavisPacks && window.JavisPacks.moKho) window.JavisPacks.moKho("tool", "plugins", VIEW_META.plugins ? VIEW_META.plugins.label : "plugins");
      else { const s = window.Alpine && Alpine.store("nav"); if (s && s.go) s.go("packs"); }
    });
    // "Ask Javis in chat": opens the chat with a started sentence, never sends it, and never overwrites a draft.
    function askInChat() {
      const s = window.Alpine && Alpine.store("nav");
      if (s && s.go) s.go("chat");
      setTimeout(() => {
        const inp = document.getElementById("chatInput");
        if (!inp) return;
        if (!inp.value.trim()) { inp.value = tt("cs.pl_chat_prompt"); inp.dispatchEvent(new Event("input", { bubbles: true })); }
        try { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); } catch (e) {}
      }, 150);
    }

    // One click handler for the page and for whatever layer is open.
    function onClick(e) {
      const b = e.target.closest("button, [data-close]");
      if (!b) return;
      const d = b.dataset;
      if (d.view) {
        _plView = d.view;
        setQuery("");
        el.scrollTop = 0;
        return;
      }
      if (d.sw) { const p = findP(d.sw); if (p) toggle(p, b); return; }
      if (d.open) { const p = findP(d.open); if (p) openDetail(p); return; }
      if (d.add !== undefined) { openAdd(); return; }
      if (d.close !== undefined) { closeLayer(); return; }
      if (d.zip !== undefined) { closeLayer(true); pickZip(); return; }
      if (d.store !== undefined) { closeLayer(true); goStore(); return; }
      if (d.askChat !== undefined) { closeLayer(true); askInChat(); return; }
      if (d.rm) {
        const p = findP(d.rm);
        if (p) confirmSheet(tt("cs.pl_rm_q", { ten: p.name }), tt("cs.pl_rm_body"), `data-rm-yes="${esc(p.slug)}"`, tt("cs.ct_go"));
        return;
      }
      if (d.rmYes) { const p = findP(d.rmYes); closeLayer(true); if (p) setRemoved(p, true); return; }
      if (d.restore) { const p = findP(d.restore); closeLayer(true); if (p) setRemoved(p, false); return; }
      if (d.fold !== undefined) { ui.rmOpen = !ui.rmOpen; drawList(); const f = el.querySelector("[data-fold]"); if (f) f.focus(); return; }
      if (d.clear !== undefined) { setQuery(""); return; }
      if (d.mrm) {
        const ct = ui.tools.find(x => x.id === d.mrm);
        if (ct) confirmSheet(tt("cs.ct_rm_q", { ten: ct.ten }), tt("cs.ct_rm_body"), `data-mrm-yes="${esc(ct.id)}"`, tt("cs.ct_go"));
        return;
      }
      if (d.mrmYes) { closeLayer(true); machineAction(d.mrmYes, "remove"); return; }
      if (d.minst) { b.disabled = true; b.textContent = tt("cs.ct_dang_cai"); machineAction(d.minst, "install"); return; }
    }

    // ---------- shell, built once per visit ----------
    function buildShell() {
      const ph = esc(tt("cs.pl_search_ph"));
      el.innerHTML = `<div class="pl-root"><div class="pl-desk">`
        + `<nav class="pl-side" id="plSide" aria-label="${esc(tt("cs.pl_filter_aria"))}"></nav>`
        + `<div class="pl-main"><div class="pl-top">`
        +   `<div class="pl-head"><h2 id="plTitle"></h2>`
        +     `<button type="button" class="pl-btn" data-zip>${ic("file-up")}<span>${esc(tt("plzip.btn"))}</span></button>`
        +     `<button type="button" class="pl-btn pri pl-addbtn" data-add>${ic("plus")}<span>${esc(tt("cs.pl_add"))}</span></button></div>`
        +   `<label class="pl-search" id="plSearchBox">${ic("search")}<input type="search" id="plSearch" autocomplete="off" spellcheck="false" placeholder="${ph}" aria-label="${ph}">`
        +     `<button type="button" class="pl-clear" id="plClear" aria-label="${esc(tt("cs.pl_clear"))}" title="${esc(tt("cs.pl_clear"))}" hidden>${ic("x")}</button></label>`
        +   `<div class="pl-chips" id="plChips" role="group" aria-label="${esc(tt("cs.pl_filter_aria"))}"></div>`
        + `</div><div id="plGate"></div><div id="plCards"></div><div id="plRemoved"></div></div></div>`
        + `<button type="button" class="pl-fab" data-add aria-label="${esc(tt("cs.pl_add"))}">${ic("plus")}</button></div>`;
      el.addEventListener("click", onClick);
      const inp = el.querySelector("#plSearch");
      inp.addEventListener("input", () => setQuery(inp.value));
      inp.addEventListener("keydown", (e) => { if (e.key === "Escape" && inp.value) { e.preventDefault(); e.stopPropagation(); setQuery(""); } });
      el.querySelector("#plClear").onclick = (e) => { e.stopPropagation(); setQuery(""); inp.focus(); };
    }

    async function loadTools() {
      clearTimeout(_ctTimer); _ctTimer = null;
      let d = null;
      try { d = await (await fetch("/tools/optional")).json(); } catch (e) {}
      if (myGen !== _renderGen) return;
      ui.tools = (d && d.ok && d.tools) || [];
      const installing = ui.tools.some(x => x.trang_thai === "dang_cai");
      // Ask again only while a download runs; a loop on a page nobody watches only costs battery.
      if (installing) _ctTimer = setTimeout(loadTools, 2000);
      drawList();
    }

    async function load() {
      if (myGen !== _renderGen) return;
      let d = { plugins: [] };
      try { d = await (await fetch(`/plugins?brain=${encodeURIComponent(fbrain())}`)).json(); } catch (e) {}
      if (myGen !== _renderGen) return;
      const first = !ui.data;
      ui.data = d;
      if (first || !document.getElementById("plCards")) buildShell();
      const gate = el.querySelector("#plGate");
      if (gate) gate.innerHTML = (!d.user_gate) ? `<div class="pl-gate">${WARN_ICON}<b>${esc(tt("cs.pl_gate_head"))}</b>${infoBtn()}${infoBody(`${esc(tt("cs.pl_gate_a"))} <code>JAVIS_ENABLE_USER_PLUGINS=false</code> ${esc(tt("cs.pl_gate_b"))}`)}</div>` : "";
      drawList();
      // The drawer shows what the server says now (a switch flipped inside it, an error that appeared).
      if (ui.openSlug && layer && layer.querySelector(".pl-drawer")) {
        const p = findP(ui.openSlug);
        if (p && !p.removed) {
          openDetail(p);
          const sw = layer && layer.querySelector(".pl-sw");
          if (sw) sw.focus({ preventScroll: true });
        } else closeLayer(true);
      }
    }
    load();
    loadTools();
  }

  // ============================================
  // Trang Webhook (0.204.0): tách khỏi trang Việc định kỳ. Webhook là cửa vào cho sự kiện từ bên ngoài
  // (form, thanh toán), không phải việc chạy theo giờ, nên đứng thành một mục riêng trong nhóm Kết nối.
  // Phần ruột vẫn là dashboard/webhooks.js (0.198.0).
  // ============================================
  const WH_TAB_KEY = "javis.webhooks.tab";
  async function renderWebhooks(el) {
    _injectExtraCss();
    const myGen = _renderGen;
    if (!window.JavisWebhooks) {
      el.innerHTML = placeholder("webhooks", window.t("cs.mod_not_ready", { ten: "webhooks.js" }));
      return;
    }
    // 2026-11-09 (owner): one page for every door another app uses to call Javis: Webhook | Token API.
    let whTab = "hooks";
    try { if (localStorage.getItem(WH_TAB_KEY) === "tokens") whTab = "tokens"; } catch (e) {}
    el.innerHTML = `
      <div class="wh-tabs-page">
        <div class="ach-tabs tabs-top" role="tablist" aria-label="${esc(t("page.webhooks.label"))}">
          <button type="button" role="tab" data-wh-tab="hooks" aria-controls="whPanelHooks" aria-selected="${whTab === "hooks"}" tabindex="${whTab === "hooks" ? 0 : -1}">${ic("webhook")}<span>Webhook</span></button>
          <button type="button" role="tab" data-wh-tab="tokens" aria-controls="whPanelTokens" aria-selected="${whTab === "tokens"}" tabindex="${whTab === "tokens" ? 0 : -1}">${ic("key-round")}<span>${esc(t("cs.ac_tk_head"))}</span></button>
        </div>
        <div id="whPanelHooks" role="tabpanel" ${whTab === "hooks" ? "" : "hidden"}><div class="cview-section"><div id="whSection"></div></div></div>
        <div id="whPanelTokens" role="tabpanel" ${whTab === "tokens" ? "" : "hidden"}></div>
      </div>`;
    let tokensDrawn = false;
    const showWhTab = (key) => {
      try { localStorage.setItem(WH_TAB_KEY, key); } catch (e) {}
      el.querySelectorAll("[data-wh-tab]").forEach(b => {
        const on = b.dataset.whTab === key;
        b.setAttribute("aria-selected", String(on));
        b.tabIndex = on ? 0 : -1;
      });
      el.querySelector("#whPanelHooks").hidden = key !== "hooks";
      el.querySelector("#whPanelTokens").hidden = key !== "tokens";
      if (key === "tokens" && !tokensDrawn) { tokensDrawn = true; renderTokenPanel(el.querySelector("#whPanelTokens")); }
    };
    el.querySelectorAll("[data-wh-tab]").forEach(b => { b.onclick = () => showWhTab(b.dataset.whTab); });
    showWhTab(whTab);
    let brains = [];
    try {
      const d = await (await fetch("/brains")).json();
      brains = (d.brains || []).map(b => ({ name: b.label || b.name, path: b.path, is_default: b.is_default }));
    } catch (e) {}
    if (myGen !== _renderGen) return;
    // 0.432.0: the hook popup hangs off <body>; leaving the page closes it.
    _pageLeave = () => { try { window.JavisWebhooks.unmount(); } catch (e) {} };
    window.JavisWebhooks.mount(el.querySelector("#whSection"), { brains: () => brains, current: () => fbrain() });
  }

  // ============================================
  // Trang Tự học (rewire Memory/Wiki/Skill - an toàn, undo được)
  // ============================================
  async function renderLearn(el) {
    _injectExtraCss();
    el.innerHTML = `<div class="cview-section"><div class="empty pg-loading">${esc(t("common.loading"))}</div></div>`;
    let cfg = {};
    try { cfg = await (await fetch("/learn/config")).json(); } catch (e) {}
    const caps = cfg.capabilities || {};
    const MODES = [
      ["dry-run", window.t("cs.ln_mode_dry"), window.t("cs.ln_mode_dry_desc")],
      ["suggest", window.t("cs.ln_mode_suggest"), window.t("cs.ln_mode_suggest_desc")],
      ["auto", window.t("cs.ln_mode_auto"), window.t("cs.ln_mode_auto_desc")],
    ];
    const modeChips = MODES.map(([v, l]) => `<button class="si-chip ${cfg.mode === v ? "sel" : ""}" data-mode="${v}">${l}</button>`).join("");
    const modeDesc = (MODES.find(m => m[0] === cfg.mode) || MODES[0])[2];
    const capRow = [["memory", window.t("cs.ln_cap_memory")], ["wiki", window.t("cs.ln_cap_wiki")], ["skill", window.t("cs.ln_cap_skill")],
                    ["agent", window.t("cs.ln_cap_agent")], ["workflow", window.t("cs.ln_cap_workflow")], ["task", window.t("cs.ln_cap_task")]]
      .map(([k, l]) => `<button class="si-chip ${caps[k] ? "sel" : ""}" data-cap="${k}">${caps[k] ? "● " : "○ "}${l}</button>`).join("");
    const gitWarn = cfg.git_available ? "" : `<div class="dim" style="color:var(--text3);font-size:13px;margin-top:6px">ℹ ${esc(window.t("cs.ln_gitwarn_a"))} <code>git</code>${infoBtn()}</div>${infoBody(esc(window.t("cs.ln_gitwarn_b")))}`;

    el.innerHTML = `<div class="cview-section">
      <div class="si-grid">
        <div class="si-field"><label for="lnEnableNote">${esc(window.t("cs.ln_enable_label"))}${infoBtn()}</label>${infoBody(`${esc(window.t("cs.ln_intro_a"))} <b>${esc(window.t("cs.ln_intro_b"))}</b>${esc(window.t("cs.ln_intro_c"))} <b>${esc(window.t("cs.ln_intro_d"))}</b>, <b>${esc(window.t("cs.ln_intro_f"))}</b>, <b>${esc(window.t("cs.ln_intro_g"))}</b>, <b>${esc(window.t("cs.ln_intro_h"))}</b> ${esc(window.t("cs.ln_intro_i"))} <b>${esc(window.t("cs.ln_intro_j"))}</b> ${esc(window.t("cs.ln_intro_k"))} <b>${esc(window.t("cs.ln_intro_l"))}</b> ${esc(window.t("cs.ln_intro_m"))} <b>${esc(window.t("cs.ln_intro_n"))}</b>${esc(window.t("cs.ln_intro_o"))} <b>${esc(window.t("cs.ln_intro_p"))}</b>.`)}
          <button class="si-chip ${cfg.enabled ? "sel" : ""}" id="lnEnabled">${cfg.enabled ? "● " + esc(window.t("cs.ln_on")) : "○ " + esc(window.t("cs.ln_off"))}</button>
          <div class="dim" id="lnEnableNote" style="font-size:13px;margin-top:6px;color:var(--text3)">${esc(window.t("cs.ln_enable_note"))}</div></div>
        <div class="si-field"><label>${esc(window.t("cs.ln_mode_label"))}</label><div class="si-row" id="lnModes">${modeChips}</div>
          <div class="dim" id="lnModeDesc" style="font-size:14px;margin-top:6px;color:var(--text3)">${esc(modeDesc)}</div>${gitWarn}</div>
        <div class="si-field"><label for="lnCaps">${esc(window.t("cs.ln_caps_label"))}${infoBtn()}</label><div class="si-row" id="lnCaps">${capRow}</div>
          ${infoBody(esc(window.t("cs.ln_caps_note")))}</div>
        <div class="si-field"><label>${esc(window.t("cs.ln_curator_label"))}</label>
          <button class="si-chip ${(cfg.curator||{}).enabled ? "sel" : ""}" id="lnCurator">${(cfg.curator||{}).enabled ? "● " + esc(window.t("settings.tag_on")) : "○ " + esc(window.t("settings.tag_off"))}</button>
          <div class="dim" style="font-size:13px;margin-top:6px;color:var(--text3)">${esc(window.t("cs.ln_curator_note"))}</div></div>
        <div class="si-actions">
          <button class="s-btn" id="lnSave">${SAVE_ICON} ${esc(window.t("cs.ln_save_cfg"))}</button>
          <button class="s-btn-ghost" id="lnRun">▶ ${esc(window.t("cs.ln_run_now"))}</button>
          <button class="s-btn-ghost" id="lnCuratorRun">${ic("brush-cleaning")} ${esc(window.t("cs.ln_curator_now"))}</button>
          <button class="s-btn-ghost" id="lnStop">■ ${esc(window.t("cs.ln_stop"))}</button>
          <button class="s-btn-ghost" id="lnUndo" style="color:var(--warn-ink)">↶ ${esc(window.t("cs.ln_undo"))}</button>
        </div>
      </div>
      <div class="si-status" id="lnMetrics"></div>

      <div class="si-log" id="lnBackupBox">
        <h3 style="font-size:15px;color:var(--text)">⇅ ${esc(window.t("cs.bk_head"))}${infoBtn()}</h3>
        ${infoBody(`<p style="margin:0 0 8px">${esc(window.t("bl.info_fast"))}</p><p style="margin:0 0 8px">${esc(window.t("cs.bk_p_a"))} <b>${esc(window.t("cs.bk_p_b"))}</b> ${esc(window.t("cs.bk_p_c"))} <b>${esc(window.t("cs.bk_p_d"))}</b>${esc(window.t("cs.bk_p_e"))} <code>.conflict-*</code> ${esc(window.t("cs.bk_p_f"))} <a href="https://git.javisos.com/javis-os/blob/docs/18-sao-luu-github.md" target="_blank" style="color:var(--link-ink)">docs/18-sao-luu-github.md</a>.</p>
        <ol style="line-height:1.7;margin:0;padding-left:20px">
          <li>${esc(window.t("cs.bk_li1_a"))} <b>Private</b> ${esc(window.t("cs.bk_li1_b"))} <code>javis-brain-backup</code>.</li>
          <li>${esc(window.t("cs.bk_li2_a"))} <b>Fine-grained tokens</b> ${esc(window.t("cs.bk_li2_b"))} <b>Contents: Read and write</b> ${esc(window.t("cs.bk_li2_c"))} <code>github_pat_...</code>).</li>
          <li>${esc(window.t("cs.bk_li3_a"))} <b>${esc(window.t("cs.bk_test_short"))}</b>${esc(window.t("cs.bk_li3_b"))} <b>${esc(window.t("cs.bk_sync_now"))}</b>${esc(window.t("cs.bk_li3_c"))}</li>
        </ol>`)}
        <div style="max-width:680px;margin:0 0 12px;color:var(--text3);font-size:13.5px;line-height:1.6">
          <b style="color:var(--text)">${esc(window.t("cs.bk_media_head"))}</b>${infoBtn()}</div>
        ${infoBody(`${esc(window.t("cs.bk_media_a"))} (<code>.md .txt .html .csv .json .canvas .py</code>…). <b>${esc(window.t("cs.bk_media_b"))}</b>; ${esc(window.t("cs.bk_media_c"))}<p>${esc(window.t("cs.bk_media_d"))} <b>${esc(window.t("cs.bk_media_e"))}</b>${esc(window.t("cs.bk_media_f"))}</p><p>${esc(window.t("cs.bk_media_g"))} <b>${esc(window.t("cs.bk_media_h"))}</b> ${esc(window.t("cs.bk_media_i"))}</p>`)}
        <div class="bl-host" id="bkLink"><div class="pg-loading">${esc(window.t("common.loading"))}</div></div>
        <div class="si-grid" id="bkManual" hidden>
          <div class="si-field"><label for="bkRepo">${esc(window.t("cs.bk_repo_label"))}</label><input id="bkRepo" placeholder="${esc(window.t("cs.bk_repo_ph"))}">
            <div class="dim" id="bkWarn" style="font-size:16px;margin-top:6px;color:var(--warn-ink)">${WARN_ICON} ${esc(window.t("cs.bk_warn"))}</div></div>
          <div class="si-field"><label>${esc(window.t("cs.bk_token_label"))}</label><input id="bkToken" ${SECRET_ATTRS} placeholder="${esc(window.t("cs.bk_token_ph"))}"></div>
          <div class="si-field"><label>${esc(window.t("cs.bk_branch"))}</label><input id="bkBranch" value="main" style="max-width:120px"></div>
          <div class="si-actions">
            <button class="s-btn" id="bkSave">${SAVE_ICON} ${esc(window.t("cs.ln_save_cfg"))}</button>
            <button class="s-btn-ghost" id="bkTest">${ic("plug")} ${esc(window.t("cs.bk_test_conn"))}</button>
            <button class="s-btn-ghost" id="bkManualClose">${esc(window.t("gh.cancel"))}</button>
          </div>
        </div>
        <div class="si-grid" id="bkCfg" hidden>
          <div class="si-row" style="gap:14px;flex-wrap:wrap">
            <div class="si-field"><label>${esc(window.t("cs.bk_auto"))}</label><button class="si-chip" id="bkAuto">○ ${esc(window.t("settings.tag_off"))}</button></div>
            <div class="si-field"><label>${esc(window.t("cs.bk_interval"))}</label><input type="number" id="bkInterval" min="1" value="6" style="max-width:120px"></div>
            <div class="si-field"><label for="bkAnhRow">${esc(window.t("cs.bk_images"))}${infoBtn()}</label><button class="si-chip" id="bkAnh">○ ${esc(window.t("settings.tag_off"))}</button></div>
          </div>
          ${infoBody(`${esc(window.t("cs.bk_img_a"))} <b>${esc(window.t("cs.bk_img_b"))}</b> ${esc(window.t("cs.bk_img_c"))} <b>${esc(window.t("cs.bk_img_d"))}</b>${esc(window.t("cs.bk_img_e"))} <b>${esc(window.t("cs.bk_img_f"))}</b> ${esc(window.t("cs.bk_img_g"))}`)}
          <div class="si-actions">
            <button class="s-btn" id="bkNow">⇅ ${esc(window.t("cs.bk_sync_now"))}</button>
          </div>
        </div>
        <div class="dim" id="bkStatus" style="font-size:14px;color:var(--text3);margin-top:8px"></div>
      </div>

      <div class="si-log"><h3 style="font-size:15px;color:var(--text)">${esc(window.t("improve.auto_title"))}${infoBtn()}</h3>${infoBody(esc(window.t("cs.ln_chat_note")))}<div id="lnChat"><div class="pg-loading">${esc(window.t("common.loading"))}</div></div></div>
      <div class="si-log"><h3 style="font-size:15px;color:var(--text)">${esc(window.t("cs.ln_review_head"))}</h3><div id="lnReview"><div class="pg-loading">${esc(window.t("common.loading"))}</div></div></div>
      <div class="si-log"><h3 style="font-size:15px;color:var(--text)">${esc(window.t("cs.ln_log_head"))}</h3><div id="lnLog"><div class="pg-loading">${esc(window.t("common.loading"))}</div></div></div>
    </div>`;

    let cur = { enabled: !!cfg.enabled, mode: cfg.mode || "dry-run",
                caps: { memory: !!caps.memory, wiki: !!caps.wiki, skill: !!caps.skill,
                        agent: !!caps.agent, workflow: !!caps.workflow, task: !!caps.task },
                curator: !!(cfg.curator || {}).enabled };
    const modeDescEl = el.querySelector("#lnModeDesc");
    el.querySelectorAll("#lnModes .si-chip").forEach(c => c.onclick = () => {
      cur.mode = c.dataset.mode;
      el.querySelectorAll("#lnModes .si-chip").forEach(x => x.classList.toggle("sel", x === c));
      modeDescEl.textContent = (MODES.find(m => m[0] === cur.mode) || MODES[0])[2];
    });
    el.querySelectorAll("#lnCaps .si-chip").forEach(c => c.onclick = () => {
      const k = c.dataset.cap; cur.caps[k] = !cur.caps[k];
      c.classList.toggle("sel", cur.caps[k]);
      c.textContent = (cur.caps[k] ? "● " : "○ ") + c.textContent.slice(2);
    });
    const curBtn = el.querySelector("#lnCurator");
    curBtn.onclick = () => { cur.curator = !cur.curator; curBtn.classList.toggle("sel", cur.curator); curBtn.textContent = cur.curator ? "● " + window.t("settings.tag_on") : "○ " + window.t("settings.tag_off"); };
    const enBtn = el.querySelector("#lnEnabled");
    enBtn.onclick = async () => {
      if (!cur.enabled) {
        enBtn.textContent = window.t("cs.ln_gitinit");
        let r = {}; try { r = await (await fetch("/learn/enable", { method: "POST", body: (()=>{const f=new FormData();f.append("brain",fbrain());return f;})() })).json(); } catch (e) {}
        cur.enabled = true; el.querySelector("#lnEnableNote").textContent = r.note || window.t("cs.ln_enabled_ok");
      } else {
        cur.enabled = false;
        const f = new FormData(); f.append("enabled", "0"); f.append("brain", fbrain());
        await fetch("/learn/config", { method: "POST", body: f });
      }
      enBtn.classList.toggle("sel", cur.enabled); enBtn.textContent = cur.enabled ? "● " + window.t("cs.ln_on") : "○ " + window.t("cs.ln_off");
    };

    async function save() {
      const f = new FormData();
      f.append("enabled", cur.enabled ? "1" : "0"); f.append("mode", cur.mode);
      f.append("cap_memory", cur.caps.memory ? "1" : "0");
      f.append("cap_wiki", cur.caps.wiki ? "1" : "0");
      f.append("cap_skill", cur.caps.skill ? "1" : "0");
      f.append("cap_agent", cur.caps.agent ? "1" : "0");
      f.append("cap_workflow", cur.caps.workflow ? "1" : "0");
      f.append("cap_task", cur.caps.task ? "1" : "0");
      f.append("curator_enabled", cur.curator ? "1" : "0");
      f.append("brain", fbrain());
      return (await fetch("/learn/config", { method: "POST", body: f })).json();
    }
    el.querySelector("#lnSave").onclick = async () => { const b = el.querySelector("#lnSave"); b.textContent = window.t("settings.saving"); await save(); b.innerHTML = CHECK_ICON + " " + window.t("proj.instr_saved"); setTimeout(() => b.innerHTML = SAVE_ICON + " " + window.t("cs.ln_save_cfg"), 1500); };
    const brainForm = () => { const f = new FormData(); f.append("brain", fbrain()); return f; };
    el.querySelector("#lnRun").onclick = async () => {
      const b = el.querySelector("#lnRun"); b.disabled = true; b.textContent = window.t("cs.ln_learning");
      await save(); await fetch("/learn/run-now", { method: "POST", body: brainForm() });
      setTimeout(() => { b.disabled = false; b.textContent = "▶ " + window.t("cs.ln_run_now"); loadAll(); }, 2500);
    };
    el.querySelector("#lnCuratorRun").onclick = async () => {
      const b = el.querySelector("#lnCuratorRun"); b.disabled = true; b.textContent = window.t("cs.ln_cleaning");
      await fetch("/learn/curator-now", { method: "POST", body: brainForm() });
      setTimeout(() => { b.disabled = false; b.innerHTML = ic("brush-cleaning") + " " + window.t("cs.ln_curator_now"); loadAll(); }, 2500);
    };
    el.querySelector("#lnStop").onclick = async () => { await fetch("/learn/stop", { method: "POST" }); };
    el.querySelector("#lnUndo").onclick = async () => {
      if (!confirm(window.t("cs.ln_undo_confirm"))) return;
      const b = el.querySelector("#lnUndo"); b.disabled = true; b.textContent = window.t("cs.ln_undoing");
      let r = {}; try { r = await (await fetch("/learn/undo", { method: "POST", body: brainForm() })).json(); } catch (e) { r = { error: e.message }; }
      b.disabled = false; b.textContent = "↶ " + window.t("cs.ln_undo");
      alert(r.ok ? (window.t("cs.ln_undo_ok") + (r.subject || r.reverted)) : (window.t("cs.ln_undo_err") + (r.error || "?")));
      loadAll();
    };

    // Learning from chat (0.341.0): what Javis changed on its own; undo, or apply in "Đề xuất" mode.
    async function loadChat() {
      const box = el.querySelector("#lnChat");
      let d = {}; try { d = await (await fetch(`/auto-learning?brain=${encodeURIComponent(fbrain())}`)).json(); } catch (e) { }
      if (!d.ok) { box.innerHTML = ""; return; }
      const st = d.stats || {}, open = Object.values(st.mistakes || {}).reduce((a, b) => a + b, 0);
      const head = `<div class="dim" style="color:var(--text3)">${esc(window.t("improve.auto_stats").replace("{p}", st.pending || 0).replace("{m}", open))}</div>`;
      const rows = (d.history || []).slice(0, 10);
      if (!rows.length) { box.innerHTML = head + `<div class="dim" style="color:var(--text3)">${esc(window.t("improve.auto_empty"))}</div>`; return; }
      const KIND = {skill: window.t("improve.auto_kind_skill"), agent: window.t("improve.auto_kind_agent"),
                    workflow: window.t("improve.auto_kind_workflow")};
      const STATE = {undone: window.t("improve.auto_undone"), applied: window.t("improve.auto_applied"),
                     proposed: window.t("improve.auto_proposed"), running: window.t("improve.auto_running"),
                     failed: window.t("improve.auto_failed"), skipped: window.t("improve.auto_skipped"),
                     kept: window.t("improve.auto_kept")};
      box.innerHTML = head + rows.map(r => {
        const what = (KIND[r.kind] || r.kind) + " " + r.slug + (r.kind === "workflow" ? " #" + (r.step + 1) : "");
        const state = r.undone_at ? "undone" : r.applied ? "applied" : r.proposed ? "proposed" : r.state === "running" ? "running"
          : r.state === "failed" ? "failed" : r.state === "skipped" ? "skipped" : "kept";
        const act = r.proposed ? `<button class="s-btn-ghost" data-al-apply="${esc(r.id)}">${esc(window.t("improve.auto_apply"))}</button>`
          : (r.applied && !r.undone_at) ? `<button class="s-btn-ghost" data-al-undo="${esc(r.id)}">${esc(window.t("improve.auto_undo"))}</button>` : "";
        return `<div class="le">${esc(new Date(r.started_at * 1000).toLocaleString())} · <b>${esc(what)}</b> · ${esc(STATE[state])} ${act}</div>`;
      }).join("");
      const post = async (id, verb) => {
        await fetch(`/auto-learning/${encodeURIComponent(id)}/${verb}?brain=${encodeURIComponent(fbrain())}`, {method: "POST",
          headers: {"Content-Type": "application/json"}, body: JSON.stringify({event_key: `ln-${verb}-${id}`})});
        loadChat();
      };
      box.querySelectorAll("[data-al-apply]").forEach(b => b.onclick = () => post(b.dataset.alApply, "apply"));
      box.querySelectorAll("[data-al-undo]").forEach(b => b.onclick = () => post(b.dataset.alUndo, "undo"));
    }
    async function loadMetrics() {
      let m = {}; try { m = await (await fetch(`/learn/metrics?brain=${encodeURIComponent(fbrain())}`)).json(); } catch (e) { }
      el.querySelector("#lnMetrics").innerHTML =
        `<b>${esc(window.t("cs.ln_m_head"))}</b> · ${esc(window.t("cs.ln_m_facts"))}: <b>${m.facts ?? "?"}</b> · Wiki: <b>${m.wiki ?? "?"}</b> · MEMORY.md: ${(m.memory_bytes||0)}B` +
        ` · ${esc(window.t("cs.ln_m_fork"))}: ${m.fork_today ?? 0} · ${esc(window.t("cs.ln_m_token"))}: ${m.token_today ?? 0} · ${esc(window.t("cs.ln_m_commit"))}: ${m.learn_commits ?? 0}`;
    }
    // Hai khung dưới đây trước chỉ hiện 10 dòng nhật ký và 12 commit rồi hết - muốn xem xa hơn
    // là không có đường nào. Nay tải sâu hơn hẳn rồi lật trang tại chỗ bằng pager() dùng chung.
    async function loadReview() {
      let d = { commits: [] }; try { d = await (await fetch(`/learn/review?brain=${encodeURIComponent(fbrain())}&limit=60`)).json(); } catch (e) { }
      const box = el.querySelector("#lnReview");
      if (!d.git_repo) { box.innerHTML = `<div class="dim" style="color:var(--warn-ink)">${esc(window.t("cs.ln_no_git"))}</div>`; return; }
      pager(box, d.commits || [], 6, (rows) => rows.map(c => {
        const when = c.ts ? new Date(c.ts * 1000).toLocaleString() : "";
        const files = (c.files || []).slice(0, 6).map(f => `<code style="font-size:11px">${esc(f)}</code>`).join(" ");
        return `<div class="le"><b>${esc(c.subject)}</b> <span class="dim" style="color:var(--text3)">${esc(c.hash)} · ${esc(when)}</span><br>${files}</div>`;
      }).join(""), `<div class="dim" style="color:var(--text3)">${esc(window.t("cs.ln_no_commit"))}</div>`);
    }
    async function loadLog() {
      let d = { entries: [] }; try { d = await (await fetch(`/learn/log?brain=${encodeURIComponent(fbrain())}&limit=200`)).json(); } catch (e) { }
      pager(el.querySelector("#lnLog"), d.entries || [], 10,
            (rows) => rows.map(e => `<div class="le">${esc(e)}</div>`).join(""),
            `<div class="dim" style="color:var(--text3)">${esc(window.t("cs.ln_no_learn_log"))}</div>`);
    }
    // ── Backup GitHub ──
    // The top of the box (connect, pick or create a repo, the linked repo) is backup-link.js; this part keeps the
    // pasted-token form (#bkManual), the settings of a linked backup (#bkCfg) and the sync itself.
    let bkAutoOn = false, bkAnhOn = false, bkManualOpen = false;
    const chipText = (on) => on ? "● " + window.t("settings.tag_on") : "○ " + window.t("settings.tag_off");
    const bkAutoBtn = el.querySelector("#bkAuto");
    const bkAnhBtn = el.querySelector("#bkAnh");
    // A switch takes effect at once (docs/dev/design-style.md, section 6): no separate Save for these.
    bkAutoBtn.onclick = async () => { bkAutoOn = !bkAutoOn; bkAutoBtn.classList.toggle("sel", bkAutoOn); bkAutoBtn.textContent = chipText(bkAutoOn); await bkSaveCfg(); };
    bkAnhBtn.onclick = async () => { bkAnhOn = !bkAnhOn; bkAnhBtn.classList.toggle("sel", bkAnhOn); bkAnhBtn.textContent = chipText(bkAnhOn); await bkSaveCfg(); };
    el.querySelector("#bkInterval").onchange = () => bkSaveCfg();
    function bkShowManual(on) {
      bkManualOpen = !!on;
      el.querySelector("#bkManual").hidden = !bkManualOpen;
      if (bkManualOpen) el.querySelector("#bkRepo").focus();
    }
    el.querySelector("#bkManualClose").onclick = () => bkShowManual(false);
    async function bkSaveCfg() {
      const f = new FormData();
      f.append("repo_url", el.querySelector("#bkRepo").value.trim());
      const tk = el.querySelector("#bkToken").value.trim();
      if (tk && !tk.startsWith("••••")) f.append("token", tk);   // chỉ gửi token mới, không gửi chuỗi che
      f.append("branch", el.querySelector("#bkBranch").value.trim() || "main");
      f.append("interval_hours", el.querySelector("#bkInterval").value || "6");
      f.append("enabled", bkAutoOn ? "1" : "0");
      f.append("sync_images", bkAnhOn ? "1" : "0");
      return (await fetch("/backup/config", { method: "POST", body: f })).json();
    }
    el.querySelector("#bkSave").onclick = async () => {
      const b = el.querySelector("#bkSave"); b.textContent = window.t("settings.saving");
      // Saving the form by hand is choosing to sync: switch automatic sync on with it, like a GitHub link does.
      if (el.querySelector("#bkRepo").value.trim()) bkAutoOn = true;
      await bkSaveCfg(); el.querySelector("#bkToken").value = "";
      b.innerHTML = SAVE_ICON + " " + window.t("cs.ln_save_cfg"); bkShowManual(false); loadBackup();
    };
    el.querySelector("#bkTest").onclick = async () => {
      const b = el.querySelector("#bkTest"); b.disabled = true; b.textContent = window.t("cs.bk_checking"); await bkSaveCfg();
      let r = {}; try { r = await (await fetch("/backup/test", { method: "POST" })).json(); } catch (e) { r = { error: e.message }; }
      b.disabled = false; b.innerHTML = ic("plug") + " " + window.t("cs.bk_test_conn");
      el.querySelector("#bkStatus").innerHTML = r.ok ? `<span style="color:var(--green)">${CHECK_ICON} ${esc(window.t("cs.bk_test_ok"))}</span>` : `<span style="color:var(--red)">${ic("circle-x")} ${esc(r.error || window.t("cs.bk_conn_err"))}</span>`;
    };
    async function bkSyncNow() {
      const b = el.querySelector("#bkNow"); b.disabled = true; b.textContent = window.t("cs.bk_syncing");
      el.querySelector("#bkStatus").textContent = window.t("cs.bk_syncing");
      let r = {}; try { r = await (await fetch("/backup/now", { method: "POST", body: brainForm() })).json(); } catch (e) { r = { error: e.message }; }
      b.disabled = false; b.textContent = "⇅ " + window.t("cs.bk_sync_now");
      if (r.ok) {
        const bits = [];
        if (r.applied) bits.push(window.t("cs.bk_applied", { so: r.applied }));
        if (r.deleted) bits.push(window.t("cs.bk_deleted", { so: r.deleted }));
        if (r.pushed) bits.push(window.t("cs.bk_pushed"));
        if (r.restored) bits.push(window.t("cs.bk_restored"));
        const cf = (r.conflicts || []).length
          ? ` · <span style="color:var(--warn-ink)">${WARN_ICON} ${esc(window.t("cs.bk_conflicts", { so: r.conflicts.length }))} (${esc(window.t("cs.bk_see"))} ${esc(r.conflicts.slice(0, 3).map(c => c.path).join(", "))}${r.conflicts.length > 3 ? "..." : ""})</span>` : "";
        // Media bị bỏ qua phải NÓI RA. Im lặng thì có ngày người dùng tưởng ảnh của mình
        // cũng đã được sao lưu, tới lúc mất máy mới biết là không.
        const mq = r.media_bo_qua
          ? `<div style="color:var(--text3);font-size:12.5px;margin-top:3px">${esc(window.t("cs.bk_skipped", { so: r.media_bo_qua }))}${r.media_bytes ? " (" + _humanSize(r.media_bytes) + ")" : ""} ${esc(bkAnhOn ? window.t("cs.bk_skip_why_img") : window.t("cs.bk_skip_why_txt"))}${esc(window.t("cs.bk_skip_tail"))}</div>` : "";
        el.querySelector("#bkStatus").innerHTML = `<span style="color:var(--green)">${CHECK_ICON} ${esc(window.t("cs.bk_sync_done"))}${bits.length ? " - " + esc(bits.join(", ")) : " - " + esc(window.t("cs.bk_synced_same"))}.</span>${cf}${mq}`;
      } else {
        el.querySelector("#bkStatus").innerHTML = `<span style="color:var(--red)">${ic("circle-x")} ${esc(r.error || window.t("app.err_low"))}</span>`;
      }
    }
    el.querySelector("#bkNow").onclick = async () => { await bkSaveCfg(); await bkSyncNow(); };
    async function loadBackup(then) {
      let s = {}, gh = {};
      try {
        [s, gh] = await Promise.all([
          fetch(`/backup/status?brain=${encodeURIComponent(fbrain())}`).then(r => r.json()),
          fetch("/github/status").then(r => r.json()).catch(() => ({})),
        ]);
      } catch (e) { return; }
      if (!el.isConnected) return;
      el.querySelector("#bkRepo").value = s.repo_url || "";
      el.querySelector("#bkBranch").value = s.branch || "main";
      el.querySelector("#bkInterval").value = s.interval_hours || 6;
      if (s.token_set && !el.querySelector("#bkToken").value) el.querySelector("#bkToken").placeholder = window.t("cs.bk_token_saved_ph");
      bkAutoOn = !!s.enabled; bkAutoBtn.classList.toggle("sel", bkAutoOn); bkAutoBtn.textContent = chipText(bkAutoOn);
      bkAnhOn = !!s.sync_images; bkAnhBtn.classList.toggle("sel", bkAnhOn); bkAnhBtn.textContent = chipText(bkAnhOn);
      el.querySelector("#bkCfg").hidden = !s.ready;
      // The pasted-token form stays open for whoever syncs with one, and opens on demand for the rest.
      if (s.repo_url && s.token_source === "token" && !gh.connected) bkManualOpen = true;
      el.querySelector("#bkManual").hidden = !bkManualOpen;
      if (window.JavisBackupLink) {
        window.JavisBackupLink.mount(el.querySelector("#bkLink"), s, gh, {
          showManual: bkShowManual,
          onChange: () => loadBackup(),
          // A repo just linked: sync right away, so one tap ends with the brain on GitHub (or pulled from it).
          onLinked: () => { bkShowManual(false); loadBackup(() => bkSyncNow()); },
        });
      }
      const when = s.last_backup ? new Date(s.last_backup * 1000).toLocaleString() : window.t("cs.bk_never");
      const gitNote = s.has_git ? "" : " · " + WARN_ICON + " " + window.t("cs.bk_no_git");
      const brainsNote = s.brains_count != null ? ` · ${window.t("cs.bk_brains_count", { so: s.brains_count })}` : "";
      el.querySelector("#bkStatus").innerHTML = s.repo_url || !s.has_git
        ? `${esc(window.t("cs.bk_last"))} ${esc(when)}${s.last_status ? " · " + esc(s.last_status) : ""}${brainsNote}${gitNote}` : "";
      if (typeof then === "function") then();
    }
    // Signed in from this box (or anywhere else): show the repo step without a page reload.
    const bkOnGh = () => { if (el.isConnected) loadBackup(); else window.removeEventListener("javis:github-connected", bkOnGh); };
    window.addEventListener("javis:github-connected", bkOnGh);

    function loadAll() { loadMetrics(); loadChat(); loadReview(); loadLog(); loadBackup(); }
    loadAll();
  }

  async function freshSettings() {
    // Timeout 6s: nếu /settings chậm/treo thì KHÔNG để panel kẹt "Đang tải..." mãi - dùng cache cũ
    // (hoặc {}) để vẫn hiện providers/cấu hình ngay, refresh lần sau.
    try {
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 6000);
      const r = await fetch("/settings", { signal: ctrl.signal });
      clearTimeout(t);
      _settings = await r.json();
    } catch (e) { /* giữ _settings cũ */ }
    return _settings || {};
  }

  // ---- Trang Tổng quan ----
  async function renderOverview(el) {
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    const s = await freshSettings();
    const m = s.model || {};
    // Đọc từ model.main + model.providers (nguồn thật của trang Models), KHÔNG từ m.engine -
    // trường cũ đó chỉ biết "cli" với "openrouter" nên máy đang chạy Gemini/OpenAI vẫn bị
    // ghi là "Claude CLI". Mọi provider đều có MCP Javis, khác nhau ở chỗ chạy được lệnh máy.
    const _mainP = (m.providers || []).find(p => p.id === (m.main || {}).provider) || {};
    const eng = (_mainP.label || (m.main || {}).provider || "-")
      + (_mainP.kind === "api" ? " " + window.t("cs.ov_eng_api") : _mainP.kind ? " " + window.t("cs.ov_eng_cli") : "");
    const curModel = (m.main || {}).model || window.t("cs.ov_model_default");
    const tg = s.telegram || {};
    const dash = s.dashboard || {};
    const gOn = dash.graph_enabled !== false;
    el.innerHTML = `
      <div class="cview-section">
        <h3>${esc(window.t("cs.ov_version"))}</h3>
        <div class="gcard" style="max-width:640px">
          <div class="gcard-top"><span class="gcard-name">Javis OS</span><span class="gcard-tag" id="ovVerTag">…</span></div>
          <div class="gcard-meta" id="ovVerMeta">${esc(window.t("cs.ov_checking"))}</div>
          <div id="ovVerChangelog" style="display:none;margin:8px 0;padding:8px 10px;border-left:3px solid var(--accent,var(--accent));background:rgba(120,140,160,.08);border-radius:6px;font-size:13px;line-height:1.6"></div>
          <div class="js-actions">
            <button class="gcard-btn ghost" id="ovVerCheck">${esc(window.t("cs.ov_recheck"))}</button>
            <button class="gcard-btn" id="ovVerUpdate" style="display:none">${ic("upload-cloud")} ${esc(window.t("cs.ov_update_now"))}</button>
          </div>
          <div id="ovVerProgress" style="display:none;margin-top:10px"></div>
          <div class="gcard-meta" id="ovVerStatus"></div>
          <div id="ovVerRollback" style="display:none;margin-top:10px;padding:10px;border:1px solid var(--red);border-radius:8px;background:rgba(200,80,80,.08);font-size:13px;line-height:1.6"></div>
        </div>
      </div>
      <div class="cview-section">
        <h3>${esc(window.t("nav.group.he_thong"))}</h3>
        <div class="cgrid">
          <div class="gcard"><div class="gcard-top"><span class="gcard-name">Engine</span></div><div class="gcard-meta">${esc(eng)}</div></div>
          <div class="gcard"><div class="gcard-top"><span class="gcard-name">Model</span></div><div class="gcard-meta">${esc(curModel)}</div></div>
          <div class="gcard"><div class="gcard-top"><span class="gcard-name">Workspace</span></div><div class="gcard-meta">${esc(s.workspace_name || "Javis OS")}</div></div>
          <div class="gcard"><div class="gcard-top"><span class="gcard-name">Telegram</span></div><div class="gcard-meta">${tg.enabled ? "● " + esc(window.t("settings.tag_on")) : "○ " + esc(window.t("settings.tag_off"))}${tg.chat_id ? " · " + esc(tg.chat_id) : ""}</div></div>
        </div>
      </div>
      <div class="cview-section">
        <h3>${esc(window.t("cs.ov_perf"))}</h3>
        <div class="cgrid">
          <div class="gcard">
            <div class="gcard-top"><span class="gcard-name">${esc(window.t("cs.ov_graph"))}</span><span class="gcard-tag">${gOn ? esc(window.t("cs.st_on_low")) : esc(window.t("cs.st_off_low"))}</span></div>
            <div class="gcard-meta">${esc(window.t("cs.ov_graph_desc"))}</div>
            <div class="js-actions">
              <button class="gcard-btn ${gOn ? "ghost" : ""}" id="ovGraphToggle">${gOn ? esc(window.t("cs.ov_graph_off")) : esc(window.t("cs.ov_graph_on"))}</button>
            </div>
          </div>
        </div>
      </div>
      <div class="cview-section" id="ovAutostartSec" style="display:none">
        <h3>${esc(window.t("cs.ov_autostart"))}</h3>
        <div class="cgrid">
          <div class="gcard">
            <div class="gcard-top"><span class="gcard-name">${esc(window.t("cs.ov_autostart_name"))}</span><span class="gcard-tag" id="ovAutoTag">…</span></div>
            <div class="gcard-meta" id="ovAutoMeta">${esc(window.t("cs.ov_checking2"))}</div>
            <button class="gcard-btn" id="ovAutoToggle" style="display:none"></button>
            <div class="gcard-meta" id="ovAutoStatus" style="margin-top:8px"></div>
          </div>
        </div>
      </div>
      <div class="cview-section">
        <h3>${esc(window.t("cs.ov_struct"))}</h3>
        <div class="cgrid">
          <div class="gcard">
            <div class="gcard-top"><span class="gcard-name">${esc(window.t("cs.ov_migrate_name"))}</span></div>
            <div class="gcard-meta">${esc(window.t("cs.ov_migrate_desc_a"))} <code>agents/ workflows/ memory/ skills/</code> ${esc(window.t("cs.ov_migrate_desc_b"))}</div>
            <button class="gcard-btn" id="ovMigrate">${esc(window.t("cs.ov_migrate_btn"))}</button>
            <div class="gcard-meta" id="ovMigrateResult" style="margin-top:8px"></div>
          </div>
        </div>
      </div>`;
    // ---- Phiên bản + cập nhật trong UI ----
    const modeLbl = (j) => j.mode === "docker" ? "Docker / VPS"
      : j.mode === "windows" ? "Windows"
      : (j.platform === "mac" ? "macOS" : "Linux");
    const UPD_STEPS = [
      { key: "preparing", label: window.t("cs.upd_step_prepare") },
      { key: "pulling", label: window.t("cs.upd_step_pull") },
      { key: "installing", label: window.t("cs.upd_step_install") },
      { key: "restarting", label: window.t("cs.upd_step_restart") },
      { key: "health_check", label: window.t("cs.upd_step_health") },
      { key: "done", label: window.t("cs.upd_step_done") },
    ];
    function updStepIndex(phase) {
      if (phase === "rolling_back") return 4;        // vẫn ở giai đoạn kiểm tra/khôi phục
      const i = UPD_STEPS.findIndex(s => s.key === phase);
      return i < 0 ? 0 : i;
    }
    function renderProgress(phase, extra) {
      const box = document.getElementById("ovVerProgress");
      if (!box) return;
      box.style.display = "";
      const at = updStepIndex(phase);
      const dots = UPD_STEPS.map((s, i) => {
        const mark = i < at ? OK_ICON : (i === at ? ic("loader", { cls: "ic-spin" }) : ic("circle", { cls: "ic-dim" }));
        const w = i === at ? "font-weight:600" : "opacity:.7";
        return `<span style="${w}">${mark} ${esc(s.label)}</span>`;
      }).join('<span style="opacity:.4"> → </span>');
      box.innerHTML = `<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px">${dots}</div>`
        + (phase === "rolling_back" ? `<div style="margin-top:6px;color:var(--red)">↩ ${esc(window.t("cs.upd_rolling"))}</div>` : "")
        + (extra ? `<div style="margin-top:6px;opacity:.85">${esc(extra)}</div>` : "");
    }
    async function ovLoadVersion() {
      const tag = document.getElementById("ovVerTag");
      const meta = document.getElementById("ovVerMeta");
      const upd = document.getElementById("ovVerUpdate");
      const cl = document.getElementById("ovVerChangelog");
      if (!tag) return;
      meta.textContent = window.t("cs.upd_checking");
      let j = {};
      try { j = await (await fetch("/version", { cache: "no-store" })).json(); }
      catch (e) { meta.innerHTML = WARN_ICON + " " + esc(window.t("cs.ov_check_net")); return; }
      tag.textContent = "v" + (j.current || "?");
      window._ovVerCur = j.current || "";
      window._ovVerPrev = j.previous_version || "";
      window._ovVerMode = j.mode || "";
      const ml = modeLbl(j) || j.mode || "";
      if (cl) { cl.style.display = "none"; cl.innerHTML = ""; }
      if (j.update_available) {
        const base = "🆕 " + esc(window.t("cs.upd_have_new")) + " <b>v" + esc(j.latest) + "</b> " + esc(window.t("cs.upd_running", { ver: j.current })) + " · " + esc(ml);
        if (j.can_self_update) {
          meta.innerHTML = base;
          upd.style.display = "";
          ovLoadChangelogSnippet(j.current);
        } else {
          meta.innerHTML = base + '<div style="margin-top:8px;line-height:1.55">↻ ' + esc(window.t("cs.ov_rd_a")) + ' <b>Redeploy</b>' + esc(window.t("cs.ov_rd_b")) + ' <b>Redeploy</b> ' + esc(window.t("cs.ov_rd_c")) + ' <code>docker compose up -d --pull always</code>. ' + esc(window.t("cs.ov_rd_d")) + ' <code>:' + esc(j.previous_version || window.t("cs.ov_rd_oldver")) + '</code> ' + esc(window.t("cs.ov_rd_e")) + '</div>';
          upd.style.display = "none";
          ovLoadChangelogSnippet(j.current);
        }
      } else if (j.latest) {
        meta.innerHTML = OK_ICON + " " + esc(window.t("cs.upd_latest", { ver: j.current })) + " · " + esc(ml);
        upd.style.display = "none";
      } else {
        meta.innerHTML = "v" + esc(j.current) + " · " + esc(ml) + (j.error ? " · " + esc(window.t("cs.upd_nocompare")) : "");
        upd.style.display = "none";
      }
      // 2026-12-02: still pulling the ghcr.io copy, which lives on GitHub: the one-time move to the official image.
      if (j.image_move && j.image_move.to) {
        const mv = j.image_move;
        meta.innerHTML += '<div class="ov-ghcr-move" style="margin-top:10px;line-height:1.55">' + WARN_ICON + " " +
          esc(window.t("cs.ov_ghcr_move", { to: mv.to })) +
          (window.JavisInfo ? window.JavisInfo.pair(esc(window.t("cs.ov_ghcr_move_info", { from: mv.from || "", to: mv.to })), window.t("info.more")) : "") +
          '<div style="margin-top:6px">' + esc(window.t("cs.ov_ghcr_move_vps")) + "</div>" +
          '<div style="margin-top:4px"><code>sed -i "s#' + esc(mv.from || "") + "#" + esc(mv.to) + '#" docker-compose.yml && docker compose up -d</code></div>' +
          '<div style="margin-top:6px">' + esc(window.t("cs.ov_ghcr_move_hpanel", { to: mv.to })) + "</div></div>";
      }
    }
    async function ovLoadChangelogSnippet(current) {
      const cl = document.getElementById("ovVerChangelog");
      if (!cl) return;
      let d = {};
      try { d = await (await fetch("/changelog", { cache: "no-store" })).json(); }
      catch (e) { return; }
      const fresh = (d.releases || []).filter(r => !r.installed).slice(0, 3);
      if (!fresh.length) return;
      cl.style.display = "";
      cl.innerHTML = "<b>" + esc(window.t("cs.upd_whatsnew")) + "</b><br>" + fresh.map(r => {
        const items = (r.sections || []).flatMap(s => s.items || []).slice(0, 4);
        return "<div style='margin-top:4px'>v" + esc(r.version) + (r.date ? " · " + esc(r.date) : "") + "</div>"
          + "<ul style='margin:2px 0 0 16px;padding:0'>" + items.map(it => "<li>" + esc(it) + "</li>").join("") + "</ul>";
      }).join("");
    }
    const verCheck = document.getElementById("ovVerCheck");
    if (verCheck) verCheck.onclick = ovLoadVersion;
    const verUpd = document.getElementById("ovVerUpdate");
    if (verUpd) verUpd.onclick = async () => {
      if (!confirm(window.t("cs.ov_upd_confirm"))) return;
      const st = document.getElementById("ovVerStatus");
      const rb = document.getElementById("ovVerRollback");
      const oldCur = window._ovVerCur || "";
      verUpd.disabled = true;
      if (rb) { rb.style.display = "none"; rb.innerHTML = ""; }
      renderProgress("preparing", window.t("cs.upd_preparing"));
      st.textContent = "";
      let resp;
      try { resp = await (await fetch("/update", { method: "POST" })).json(); }
      catch (e) { resp = { ok: true, _dropped: true }; }   // đứt kết nối = server đang restart
      if (resp && resp.ok === false) {
        verUpd.disabled = false;
        renderProgress("preparing", "");
        document.getElementById("ovVerProgress").style.display = "none";
        st.innerHTML = WARN_ICON + " " + esc(resp.error || window.t("cs.upd_failed")) + (resp.manual ? " " + esc(window.t("cs.upd_run")) + " <code>" + esc(resp.manual) + "</code>" : "");
        return;
      }
      st.innerHTML = ic("loader", { cls: "ic-spin" }) + " " + esc(window.t("cs.upd_running_now"));
      window.__javisUpdating = true;
      const t0 = Date.now();
      let longNote = false;
      const poll = setInterval(async () => {
        const waited = Date.now() - t0;
        if (waited >= UPD_LONG_MS && !longNote) {
          longNote = true;
          st.innerHTML = ic("loader", { cls: "ic-spin" }) + " " + esc(window.t("cs.upd_pulling_long"));
        }
        // 1) ưu tiên trạng thái chi tiết từ updater (bản git)
        let s = null;
        try { s = await (await fetch("/update/status", { cache: "no-store" })).json(); } catch (e) { s = null; }
        if (s && s.state && s.state.phase) {
          const ph = s.state.phase, res = s.state.result;
          const stashNote = s.state.stashed ? ic("package") + " " + window.t("cs.ov_stashed") : "";
          renderProgress(ph, stashNote);
          if (res === "success") { clearInterval(poll); st.innerHTML = OK_ICON + " " + esc(window.t("cs.upd_done_reload")); setTimeout(_taiLaiKhiSan, 1500); return; }
          if (res === "rolled_back") { clearInterval(poll); window.__javisUpdating = false; renderProgress("done", stashNote); st.innerHTML = "↩ " + esc(window.t("cs.upd_rb_a")) + " <b>" + esc(window.t("cs.upd_rb_b")) + "</b>." + _updCause(s.state) + " " + esc(window.t("cs.upd_see")) + " <code>update.log</code>."; verUpd.disabled = false; return; }
          if (res === "pull_failed" || res === "rollback_failed" || res === "error") {
            clearInterval(poll); window.__javisUpdating = false;
            const pb = document.getElementById("ovVerProgress"); if (pb) pb.style.display = "none";
            st.innerHTML = WARN_ICON + " " + esc(s.state.error || window.t("cs.upd_err")) + " " + esc(window.t("cs.upd_see")) + " <code>update.log</code>.";
            verUpd.disabled = false; return;
          }
        }
        // 2) fallback: dò /version (docker qua Watchtower - updater.py không chạy)
        try {
          const v = await (await fetch("/version", { cache: "no-store" })).json();
          const flipOk = (window._ovVerMode === "docker") || !(s && s.state && s.state.phase);
          if (flipOk && v && v.update_available === false && v.current && v.current !== oldCur) {
            clearInterval(poll); st.innerHTML = OK_ICON + " " + esc(window.t("cs.upd_done_reload")); setTimeout(_taiLaiKhiSan, 1500); return;
          }
        } catch (e) { /* server đang restart - chờ tiếp */ }
        if (waited >= UPD_WAIT_MS) {
          clearInterval(poll); window.__javisUpdating = false;
          st.innerHTML = WARN_ICON + " " + esc(window.t("cs.upd_timeout"));
          if (rb && window._ovVerMode === "docker") {
            const prev = window._ovVerPrev || "";
            rb.style.display = "";
            rb.innerHTML = "<b>" + esc(window.t("cs.ov_rb_head")) + "</b><br>" + esc(window.t("cs.ov_rb_pin"))
              + "<br><code>docker compose pull && docker compose up -d</code>"
              + (prev ? "<br>" + esc(window.t("cs.ov_rb_img")) + " <code>git.javisos.com/javis-os:" + esc(prev) + "</code> " + esc(window.t("cs.upd_pin_b")) : "");
          }
          verUpd.disabled = false;
        }
      }, 3000);
    };
    ovLoadVersion();

    // ---- Tự khởi động cùng máy (chỉ Windows) ----
    async function ovLoadAutostart() {
      const sec = document.getElementById("ovAutostartSec");
      if (!sec) return;
      let j = {};
      try { j = await (await fetch("/autostart", { cache: "no-store" })).json(); }
      catch (e) { sec.style.display = "none"; return; }
      if (!j.supported) { sec.style.display = "none"; return; }   // Docker/Linux: ẩn hẳn
      sec.style.display = "";
      const on = !!j.enabled;
      // Nhãn phải nói THẬT. "Bật" mà lúc mở máy không có gì chạy là kiểu hỏng đã đưa người
      // dùng tới màn hình ERR_CONNECTION_REFUSED mà không biết bắt đầu tìm từ đâu.
      document.getElementById("ovAutoTag").textContent =
        on ? (j.ly_do ? window.t("cs.ov_auto_broken") : window.t("cs.ov_auto_on")) : window.t("cs.ov_auto_off");
      const meta = document.getElementById("ovAutoMeta");
      meta.innerHTML = on
        ? esc(window.t("cs.ov_auto_meta_on_a")) + " <code>localhost:7777</code> " + esc(window.t("cs.ov_auto_meta_on_b"))
        : esc(window.t("cs.ov_auto_meta_off"));
      if (j.ly_do) meta.innerHTML += '<br><span class="dim">' + WARN_ICON + " " + esc(j.ly_do) + "</span>";
      const btn = document.getElementById("ovAutoToggle");
      btn.style.display = "";
      btn.disabled = false;
      // "Bật nhưng không chạy" (Windows chặn, đường dẫn cũ, thiếu file) thì nút phải là BẬT
      // LẠI, không phải Tắt: câu lý do bảo "bấm bật lại" mà nút duy nhất trên thẻ ghi "Tắt"
      // là người dùng phải tự đoán ra hai cú bấm Tắt rồi Bật. Máy chủ dự án đứng đúng cảnh
      // này gần hai tháng (17/09): Run key còn, cờ StartupApproved bị lật, không ai nhận ra.
      const hong = on && !!j.ly_do;
      btn.textContent = window.t(hong ? "cs.ov_auto_btn_fix" : on ? "cs.ov_auto_btn_off" : "cs.ov_auto_btn_on");
      btn.onclick = async () => {
        btn.disabled = true;
        const st = document.getElementById("ovAutoStatus");
        st.textContent = window.t("settings.saving");
        const fd = new FormData(); fd.append("enabled", (on && !hong) ? "0" : "1");
        let r = {};
        try { r = await (await fetch("/autostart", { method: "POST", body: fd })).json(); }
        catch (e) { r = { ok: false, error: e.message }; }
        if (r.ok) { st.textContent = ""; ovLoadAutostart(); }
        else { st.innerHTML = Icons.warn(r.error || window.t("app.err_cap")); btn.disabled = false; }
      };
    }
    ovLoadAutostart();

    const btn = document.getElementById("ovGraphToggle");
    if (btn) btn.onclick = async () => {
      btn.disabled = true;
      const next = !(s.dashboard && s.dashboard.graph_enabled !== false);
      await saveSetting("dashboard", { graph_enabled: next });
      graphEnabled = next;
      recomputeGraph();
      renderOverview(el);
    };
    const mig = document.getElementById("ovMigrate");
    if (mig) mig.onclick = async () => {
      const brain = (window.currentBrainPath ? currentBrainPath() : "brain");
      if (!confirm(window.t("cs.ov_mig_confirm"))) return;
      mig.disabled = true; mig.textContent = window.t("cs.ov_mig_running");
      const fd = new FormData(); fd.append("brain", brain);
      let r = {};
      try { r = await (await fetch("/brain/migrate", { method: "POST", body: fd })).json(); } catch (e) { r = { ok: false, error: e.message }; }
      const res = document.getElementById("ovMigrateResult");
      if (r.ok) res.innerHTML = `${OK_ICON} ${(r.moved || []).length ? esc(window.t("cs.ov_mig_moved")) + " " + esc(r.moved.join(", ")) : esc(window.t("cs.ov_mig_nothing"))}` + ((r.skipped || []).length ? `<br><span class="dim">${esc(window.t("cs.ov_mig_skipped"))} ${esc(r.skipped.join("; "))}</span>` : "");
      else res.innerHTML = WARN_ICON + " " + esc(window.t("app.err_cap")) + ": " + esc(r.error || window.t("cs.ov_unknown"));
      mig.disabled = false; mig.textContent = window.t("cs.ov_migrate_btn");
    };
  }

  // ---- Trang Models: (A) Main Model + (B) Providers ----
  // ===== Trang Models: hai tab =====
  // Cloud (nhà cung cấp gọi qua mạng) và Local (Ollama chạy trên máy). Tách vì hai bên trả
  // lời hai câu hỏi khác nhau - "dùng khoá của ai" với "máy nào chạy, model nào vừa sức" -
  // và nhồi chung một trang thì phần Local bị đẩy xuống dưới mười cái card không liên quan.
  // Tab đang chọn giữ trong biến module: nó là chỗ đứng trên MỘT máy, không phải cấu hình.
  let _modelTab = "cloud";

  async function renderModels(el) {
    const tab = (k, ico, nhan) =>
      `<button class="mtab${_modelTab === k ? " act" : ""}" data-mtab="${k}" type="button">` +
      ic(ico) + " " + esc(nhan) + "</button>";
    el.innerHTML =
      '<div class="mtabs">' +
        tab("cloud", "globe", t("models.tab_cloud")) +
        tab("local", "cpu", t("models.tab_local")) +
      '</div><div class="mtab-pane" id="mTabPane"></div>';
    el.querySelectorAll(".mtab").forEach((b) => {
      b.onclick = () => { _modelTab = b.dataset.mtab; renderModels(el); };
    });
    const pane = el.querySelector("#mTabPane");
    if (_modelTab === "local") await renderModelsLocalTab(pane);
    else await renderModelsCloudTab(pane);
  }

  // ===== Tab Local Model (Ollama chạy trên máy) =====
  // HAI trạng thái chứ không ba như bản demo. Demo có "đang cài Ollama" vì nó giả định Javis
  // tự chạy được lệnh cài trên máy người dùng - chỉ đúng khi Javis chạy native. Bản Docker/VPS
  // không có quyền, cũng không có đường, chạy lệnh trên máy vật lý của người ta. Nên ở đây
  // chỉ còn: CHƯA NỐI (hiện lệnh cài để người dùng tự chạy trong terminal máy thật) và ĐÃ NỐI.
  const OL_LENH = {
    linux: "curl -fsSL https://ollama.com/install.sh | sh",
    mac: "brew install ollama",
    windows: "winget install Ollama.Ollama",
  };
  // Lệnh cài theo máy. Mac có thêm lời nhắc cách hai (tải .dmg) ở đuôi, viết dạng chú thích
  // shell nên dán nguyên vào terminal vẫn chạy; câu nhắc đi theo ngôn ngữ giao diện.
  function olLenhCai(st) {
    const lenh = OL_LENH[st.host_platform] || OL_LENH.linux;
    return st.host_platform === "mac" ? lenh + "   # " + t("ol.mac_hint") : lenh;
  }
  // Bản Docker cần NHIỀU HƠN một lệnh cài. Bản 0.55.0 chỉ nói "cài trên máy thật rồi điền địa
  // chỉ", và chủ repo dán ngay lệnh đó vào terminal của Javis (02/09) - dễ hiểu, vì nút copy
  // nằm ngay cạnh mà app thì có sẵn một cái terminal. Nhưng kể cả cài đúng chỗ vẫn còn hai bức
  // tường nữa: Ollama mặc định chỉ nghe 127.0.0.1 nên container không với tới, và không ai
  // đoán được phải điền địa chỉ cầu nối Docker. Thiếu một trong hai là "không nối được" mà
  // không hiểu vì sao.
  // Gắn vào ĐÚNG địa chỉ cầu nối Docker chứ không phải 0.0.0.0: chỉ container trên máy này gọi
  // được, nên không cần bước tường lửa nào nữa. Vụ thật 02/09: Ollama trên VPS đã chạy sẵn,
  // thiếu đúng bước này; mà hướng dẫn cũ bảo mở 0.0.0.0 rồi bật ufw - VPS đó ufw đang tắt,
  // bật mù là có thể tự khoá luôn SSH. Dò không ra cổng thì mới rơi về 0.0.0.0, kèm cảnh báo.
  // Ghi bằng file override thay vì lệnh sửa unit của systemd (mở trình soạn thảo, không dán được).
  function olLenhNghe(st) {
    const host = (st && st.docker_gateway ? st.docker_gateway : "0.0.0.0") + ":11434";
    return "sudo mkdir -p /etc/systemd/system/ollama.service.d\n" +
      "printf '[Service]\\nEnvironment=\"OLLAMA_HOST=" + host + "\"\\n' | sudo tee /etc/systemd/system/ollama.service.d/override.conf\n" +
      "sudo systemctl daemon-reload && sudo systemctl restart ollama";
  }
  // (Hằng OL_DIA_CHI_DOCKER = "http://172.17.0.1:11434" ĐÃ BỎ.) 172.17.0.1 là cổng của mạng
  // bridge MẶC ĐỊNH, chỉ đúng với `docker run` trần. Javis cài bằng compose thì nằm trên mạng
  // riêng của project (172.18.x trở đi), nên con số đó SAI với gần như mọi bản cài - điền
  // đúng theo hướng dẫn vẫn không nối được. Nay server dò cổng thật và trả về `goi_y_endpoint`.

  const OL_LENH_TIM_CONG = "docker exec javis ip route | grep default";

  function olGb(n) { return (Math.round((n || 0) * 10) / 10) + " GB"; }

  async function renderModelsLocalTab(el) {
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    let st = {};
    try { st = await (await fetch("/ollama-local/status")).json(); } catch (e) { st = {}; }
    if (!st.reachable) return olVeChuaNoi(el, st);
    return olVeDaNoi(el, st);
  }

  function olVeChuaNoi(el, st) {
    const lenh = olLenhCai(st);
    // Docker/VPS: máy chạy Javis KHÔNG phải máy người dùng, nên câu hướng dẫn phải khác hẳn -
    // bảo họ chạy lệnh "trên máy này" là bảo họ cài Ollama vào trong container.
    const xa = st.deploy_mode === "docker";
    const lenhNghe = olLenhNghe(st);
    el.innerHTML =
      '<div class="gcard ol-empty">' +
        '<div class="ol-empty-ico">' + ic("cpu", { cls: "ic-xl" }) + "</div>" +
        // 0.214.0: what Ollama is, the Docker caveat and the VPS how-to fold into (i) blocks.
        '<div class="ol-empty-title">' + esc(t("ol.title")) + infoBtn() + "</div>" +
        infoBody('<div class="ol-empty-desc">' + esc(t("ol.desc")) + "</div>" +
          (xa ? '<div class="ol-note">' + ic("info") + "<span>" + esc(t("ol.note_docker")) + "</span></div>" +
                '<div class="ol-note ol-warn">' + ic("triangle-alert") + "<span>" + esc(t("ol.dk_cham")) + "</span></div>"
              : "")) +
        (xa ? "" : '<div class="ol-note">' + ic("info") + "<span>" + esc(t("ol.note_native")) + "</span></div>") +
        (xa
          // The steps are the action itself, so they stay open; only the firewall caveat folds (review 0.214.0).
          ? '<div class="ol-step">' + esc(t("ol.dk_title")) + "</div>" +
            '<div class="ol-buoc">1. ' + esc(t("ol.dk_b1")) + "</div>" +
            '<div class="ol-buoc">2. ' + esc(t("ol.dk_b2")) + "</div>" +
            '<div class="ol-cmd"><code>' + esc(lenh) + "</code>" +
              '<button class="gcard-btn ol-copy" type="button">' + ic("copy") + " " + esc(t("common.copy")) + "</button></div>" +
            '<div class="ol-buoc">3. ' + esc(t("ol.dk_b3")) + "</div>" +
            '<div class="ol-cmd"><code>' + esc(lenhNghe) + "</code>" +
              '<button class="gcard-btn ol-copy2" type="button">' + ic("copy") + " " + esc(t("common.copy")) + "</button>" + infoBtn() + "</div>" +
            // The firewall caveat opens from its own (i) next to the command it is about.
            infoBody('<div class="ol-note ol-warn">' + ic("shield") + "<span>" + esc(t("ol.dk_canh_bao")) + "</span></div>") +
            '<div class="ol-step">' + esc(t("ol.dk_b4")) + "</div>"
          : '<div class="ol-step">1. ' + esc(t("ol.step_install")) + "</div>" +
            '<div class="ol-cmd"><code>' + esc(lenh) + "</code>" +
              '<button class="gcard-btn ol-copy" type="button">' + ic("copy") + " " + esc(t("common.copy")) + "</button></div>" +
            '<div class="ol-step">2. ' + esc(t("ol.step_endpoint")) + "</div>") +
        // ĐIỀN SẴN chứ không để trong placeholder. Chủ repo báo 02/09: "ghi điền địa chỉ này
        // mà không biết là địa chỉ nào" - đúng, vì chữ xám trong ô nhập trông như gợi ý chứ
        // không như một giá trị, lại còn bị ô hẹp cắt cụt giữa chừng. Dò ra được thì điền
        // thẳng vào: người dùng chỉ việc bấm Kết nối.
        '<div class="ol-row">' +
          '<input class="ol-in ol-ep" placeholder="' + esc(window.t("cs.ol_ep_ph")) + '"' +
            (st.goi_y_endpoint ? ' value="' + esc(st.goi_y_endpoint) + '"' : "") + ">" +
          '<button class="gcard-btn primary ol-noi" type="button">' + esc(t("ol.connect")) + "</button>" +
        "</div>" +
        // Dò không ra cổng (mạng Docker lạ, hoặc chạy --network=host) thì nói thẳng là phải
        // tự tìm, kèm đúng một lệnh tìm. Im lặng để ô trống là đẩy người dùng vào ngõ cụt.
        // It is the only instruction for the empty box, so it stays open (review 0.214.0).
        (xa && !st.goi_y_endpoint
          ? '<div class="ol-note ol-warn">' + ic("triangle-alert") + "<span>" +
            esc(t("ol.dk_khong_do_duoc")) + "</span></div>" +
            '<div class="ol-cmd"><code>' + esc(OL_LENH_TIM_CONG) + "</code>" +
              '<button class="gcard-btn ol-copy3" type="button">' + ic("copy") + " " +
              esc(t("common.copy")) + "</button></div>"
          : "") +
        (st.error ? '<div class="ol-err">' + ic("triangle-alert") + "<span>" + esc(st.error) + "</span>" + (xa ? infoBtn() : "") + "</div>" : "") +
        // Đã lưu địa chỉ mà vẫn không nối được thì từ trong container Javis không phân biệt
        // nổi "chưa cài" với "đã chạy nhưng chỉ nghe 127.0.0.1". Máy chủ thì phân biệt được
        // bằng đúng một lệnh - đưa lệnh đó và cách đọc kết quả, thay vì để người dùng đoán.
        (st.error && xa ? infoBody('<div class="ol-note">' + ic("terminal") + "<span>" + esc(t("ol.dk_chan_doan")) + "</span></div>") : "") +
      "</div>";
    const cop3 = el.querySelector(".ol-copy3");
    if (cop3) cop3.onclick = () => {
      try { navigator.clipboard.writeText(OL_LENH_TIM_CONG); } catch (e) {}
    };
    const cop = el.querySelector(".ol-copy2");
    if (cop) cop.onclick = () => {
      try { navigator.clipboard.writeText(lenhNghe); } catch (e) {}
    };
    const inp = el.querySelector(".ol-ep");
    const noi = async () => {
      const v = (inp.value || inp.placeholder || "").trim();
      if (!v) return;
      const b = el.querySelector(".ol-noi");
      b.disabled = true; b.textContent = t("ol.connecting");
      const fd = new FormData(); fd.append("endpoint", v);
      let r = {};
      try { r = await (await fetch("/ollama-local/endpoint", { method: "POST", body: fd })).json(); }
      catch (e) { r = { error: String(e) }; }
      if (r.reachable) {
        // Nối được rồi mới cảnh báo: Ollama không có mật khẩu, nên một địa chỉ công khai
        // nghĩa là cả Internet gọi được model đó. Nói lúc này thì người dùng còn nhớ mình
        // vừa gõ gì; nói trong đoạn hướng dẫn phía trên thì ai cũng lướt qua.
        if (r.canh_bao_cong_khai) alert(t("ol.canh_bao_cong_khai"));
        return renderModelsLocalTab(el);
      }
      b.disabled = false; b.textContent = t("ol.connect");
      alert((r.error || t("ol.err_connect")));
      // Địa chỉ đã được lưu dù chưa nối được; vẽ lại để /status trả lỗi kèm dòng chẩn đoán.
      renderModelsLocalTab(el);
    };
    el.querySelector(".ol-noi").onclick = noi;
    inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); noi(); } };
    el.querySelector(".ol-copy").onclick = () => {
      try { navigator.clipboard.writeText(lenh); } catch (e) {}
    };
  }

  async function olVeDaNoi(el, st) {
    el.innerHTML =
      '<div class="gcard ol-conn">' +
        '<span class="ol-dot on"></span>' +
        '<div class="grow"><div class="ol-conn-name">' + esc(t("ol.connected")) + "</div>" +
          '<div class="ol-conn-ep">' + esc(st.endpoint) + "</div></div>" +
        '<button class="gcard-btn ol-doi" type="button">' + esc(t("ol.change_ep")) + "</button>" +
      "</div>" +
      '<div class="ol-sect" id="olSpecs"></div>' +
      '<div class="ol-sect" id="olRec"></div>' +
      '<div class="ol-sect" id="olInst"></div>' +
      '<div class="ol-sect" id="olSearch"></div>';
    el.querySelector(".ol-doi").onclick = async () => {
      if (!confirm(t("ol.confirm_change"))) return;
      const fd = new FormData(); fd.append("endpoint", "");
      try { await fetch("/ollama-local/endpoint", { method: "POST", body: fd }); } catch (e) {}
      renderModelsLocalTab(el);
    };
    await Promise.all([olVeSpecs(el), olVeGoiY(el), olVeDaCai(el)]);
    olVeTimKiem(el);
  }

  async function olVeSpecs(el) {
    const host = el.querySelector("#olSpecs");
    let d = {};
    try { d = await (await fetch("/ollama-local/specs")).json(); } catch (e) { return; }
    const sp = d.specs || {};
    const tu = sp.source === "auto";
    const chip = (ico, nhan) => '<span class="ol-chip">' + ic(ico) + esc(nhan) + "</span>";
    let than = "";
    if (sp.source === "unknown") {
      // Không đoán bừa: nói thẳng là chưa biết, và vì sao lại chưa biết được.
      // Folded into (i) next to the section title (0.214.0).
      than = infoBody('<div class="ol-note">' + ic("triangle-alert") + "<span>" + esc(t("ol.specs_unknown")) + "</span></div>");
    } else {
      than = '<div class="ol-chips">' +
        chip("cpu", t("ol.ram") + ": " + olGb(sp.ram_gb)) +
        (sp.has_gpu ? chip("zap", sp.vram_gb ? "GPU " + olGb(sp.vram_gb) : (sp.gpu_name || "GPU"))
                    : chip("circle", t("ol.no_gpu"))) +
        chip(tu ? "circle-check" : "pencil", tu ? t("ol.specs_auto") : t("ol.specs_manual")) +
        "</div>";
    }
    host.innerHTML = '<h3 class="ol-h">' + ic("cpu") + " " + esc(t("ol.specs_title")) + (sp.source === "unknown" ? infoBtn() : "") + "</h3>" + than +
      '<div class="ol-row ol-specs-form">' +
        '<input class="ol-in ol-ram" type="number" min="0" step="1" placeholder="' + esc(t("ol.ram_ph")) + '" value="' + (sp.ram_gb || "") + '">' +
        '<input class="ol-in ol-vram" type="number" min="0" step="1" placeholder="' + esc(t("ol.vram_ph")) + '" value="' + (sp.vram_gb || "") + '">' +
        '<button class="gcard-btn ol-luu-specs" type="button">' + esc(t("ol.save_specs")) + "</button>" +
      "</div>" +
      '<div class="ol-hint">' + esc(t("ol.specs_hint")) + "</div>";
    host.querySelector(".ol-luu-specs").onclick = async () => {
      const ram = parseFloat(host.querySelector(".ol-ram").value || "0");
      const vram = parseFloat(host.querySelector(".ol-vram").value || "0");
      const fd = new FormData();
      fd.append("ram_gb", ram); fd.append("vram_gb", vram);
      fd.append("has_gpu", vram > 0 ? "1" : "0");
      try { await fetch("/ollama-local/specs", { method: "POST", body: fd }); } catch (e) {}
      await olVeSpecs(el);
      await olVeGoiY(el);           // gợi ý ăn theo cấu hình, đổi specs mà không vẽ lại là nói dối
    };
  }

  function olTheModel(m, ctx) {
    const nut = m.installed
      ? '<span class="ol-done">' + ic("circle-check") + " " + esc(t("ol.installed")) + "</span>"
      : '<button class="gcard-btn primary ol-tai" type="button" data-model="' + esc(m.name) + '">' +
        ic("download") + " " + esc(t("ol.pull")) + "</button>";
    return '<div class="ol-card" data-model="' + esc(m.name) + '">' +
      '<div class="ol-card-top"><span class="ol-card-name">' + esc(m.name) + "</span>" +
        '<span class="ol-card-size">' + olGb(m.size_gb) + "</span></div>" +
      '<div class="ol-card-desc">' + esc(m.description || "") + "</div>" +
      (m.note ? '<div class="ol-card-note">' + esc(m.note) + "</div>" : "") +
      '<div class="ol-tags">' + (m.tags || []).map(x => '<span class="ol-tag">' + esc(x) + "</span>").join("") + "</div>" +
      '<div class="ol-card-act">' + nut + "</div>" +
      "</div>";
  }

  function olNoiNutTai(host, xong) {
    host.querySelectorAll(".ol-tai").forEach((b) => {
      b.onclick = () => olTai(b, xong);
    });
  }

  /** Tải một model, đổ tiến độ ngay trên thẻ đó. Huỷ = đóng luồng; Ollama tự tiếp tục từ chỗ
   *  dở ở lần tải sau nên không mất phần đã tải, và không có gì phải dọn. */
  function olTai(btn, xong) {
    const the = btn.closest(".ol-card") || btn.parentElement;
    const model = btn.dataset.model;
    const act = btn.parentElement;
    act.innerHTML =
      '<div class="ol-prog"><div class="ol-prog-track"><div class="ol-prog-fill"></div></div>' +
      '<div class="ol-prog-lbl"><span class="ol-prog-txt">' + esc(t("ol.pulling")) + "</span>" +
      '<button class="gcard-btn ol-huy" type="button">' + esc(t("ol.cancel")) + "</button></div></div>";
    const fill = act.querySelector(".ol-prog-fill");
    const txt = act.querySelector(".ol-prog-txt");
    const ctrl = new AbortController();
    act.querySelector(".ol-huy").onclick = () => { ctrl.abort(); };

    const fd = new FormData(); fd.append("model", model);
    fetch("/ollama-local/pull", { method: "POST", body: fd, signal: ctrl.signal })
      .then(async (r) => {
        const reader = r.body.getReader();
        const dec = new TextDecoder();
        let dem = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          dem += dec.decode(value, { stream: true });
          const dong = dem.split("\n");
          dem = dong.pop();
          for (const d of dong) {
            if (!d.startsWith("data: ")) continue;
            let mo = {};
            try { mo = JSON.parse(d.slice(6)); } catch (e) { continue; }
            if (mo.status === "__done__") continue;
            if (mo.status === "error") { txt.textContent = mo.error || t("ol.err_pull"); continue; }
            if (mo.total) {
              const pc = Math.round((mo.completed || 0) / mo.total * 100);
              fill.style.width = pc + "%";
              txt.textContent = t("ol.pulling") + " " + pc + "%";
            } else if (mo.status) {
              txt.textContent = mo.status;
            }
          }
        }
        if (typeof xong === "function") xong();
      })
      .catch(() => {
        // Huỷ tay cũng rơi vào đây. Trả thẻ về nút Tải: người dùng bấm lại là Ollama tiếp tục
        // từ chỗ dở, không tải lại từ đầu.
        act.innerHTML = '<button class="gcard-btn primary ol-tai" type="button" data-model="' +
          esc(model) + '">' + ic("download") + " " + esc(t("ol.pull")) + "</button>";
        olNoiNutTai(act, xong);
      });
  }

  async function olVeGoiY(el) {
    const host = el.querySelector("#olRec");
    if (!host) return;
    let d = {};
    try { d = await (await fetch("/ollama-local/recommended")).json(); } catch (e) { return; }
    const ds = d.models || [];
    host.innerHTML = '<h3 class="ol-h">' + ic("sparkles") + " " + esc(t("ol.rec_title")) +
      '<span class="ol-h-sub">' + esc(t("ol.rec_sub")) + "</span></h3>" +
      (ds.length ? '<div class="ol-grid">' + ds.map(m => olTheModel(m)).join("") + "</div>"
                 : '<div class="ol-empty-line">' + esc(t("ol.rec_none")) + "</div>") +
      (d.catalog_source === "builtin"
        ? '<div class="ol-hint">' + esc(t("ol.catalog_builtin")) + "</div>" : "");
    olNoiNutTai(host, () => { olVeGoiY(el); olVeDaCai(el); });
  }

  async function olVeDaCai(el, vuaDat) {
    const host = el.querySelector("#olInst");
    if (!host) return;
    let d = {};
    try { d = await (await fetch("/ollama-local/installed")).json(); } catch (e) { return; }
    const ds = d.models || [];
    // Tải model về xong mà vẫn phải mò sang tab Cloud, bấm Đặt Main Model, tìm nhà Ollama
    // trong danh sách dài mới chọn được nó - là tính năng nửa vời. Đặt ngay tại đây.
    let main = {};
    try { main = ((await freshSettings()).model || {}).main || {}; } catch (e) {}
    const laChinh = (ten) => main.provider === "ollama-local" && main.model === ten;
    // Model embedding sinh vector cho tìm kiếm, KHÔNG sinh được câu trả lời, nên không có nút
    // đặt làm model chính. Câu trả lời đến từ SERVER (nó hỏi thẳng Ollama qua /api/show);
    // phép thử theo tên dưới đây chỉ là lưới đỡ khi server cũ chưa trả trường đó, và nó sai
    // cả hai chiều - `all-minilm`, `bge-m3` là model embedding mà tên không có chữ "embed".
    const chatDuoc = (m) => (m && typeof m.chat_duoc === "boolean")
      ? m.chat_duoc : !/embed/i.test((m && m.name) || "");
    host.innerHTML = '<h3 class="ol-h">' + ic("database") + " " + esc(t("ol.inst_title")) +
      '<span class="ol-h-sub">' + ds.length + "</span></h3>" +
      (vuaDat ? '<div class="ol-hint ol-ok">' + esc(t("ol.set_main_ok", { ten: vuaDat })) + "</div>" : "") +
      (ds.length ? '<div class="ol-list">' + ds.map(m =>
          '<div class="ol-row-item">' +
            '<span class="ol-row-ico">' + ic("cpu") + "</span>" +
            '<span class="grow"><span class="ol-row-name">' + esc(m.name) +
              (laChinh(m.name) ? '<span class="ol-badge ol-badge-main">' + esc(t("ol.is_main")) + "</span>" : "") +
              (m.loaded ? '<span class="ol-badge">' + esc(t("ol.loaded")) + "</span>" : "") + "</span>" +
              '<span class="ol-row-meta">' + olGb(m.size_gb) + "</span></span>" +
            // 02/09: chủ repo hỏi "sao có 2 model mà chỉ 1 dùng được". Bản cũ chỉ LẶNG LẼ
            // bỏ nút đi, nên không có cách nào biết vì sao ngoài việc đi hỏi. Nói ra.
            (!chatDuoc(m)
              ? '<span class="ol-row-note">' + ic("info") + " " + esc(t("ol.embed_note")) + "</span>"
              : (laChinh(m.name) ? ""
                 : '<button class="gcard-btn primary ol-main" type="button" data-model="' + esc(m.name) + '">' +
                     ic("star") + " " + esc(t("ol.use_main")) + "</button>")) +
            '<button class="gcard-btn ol-go" type="button" data-model="' + esc(m.name) + '">' +
              ic("trash-2") + " " + esc(t("ol.remove")) + "</button>" +
          "</div>").join("") + "</div>"
        : '<div class="ol-empty-line">' + esc(t("ol.inst_none")) + "</div>");
    host.querySelectorAll(".ol-main").forEach((b) => {
      b.onclick = async () => {
        b.disabled = true;
        await saveSetting("model", { main: { provider: "ollama-local", model: b.dataset.model } });
        olVeDaCai(el, b.dataset.model);
      };
    });
    host.querySelectorAll(".ol-go").forEach((b) => {
      b.onclick = async () => {
        if (!confirm(t("ol.confirm_remove", { ten: b.dataset.model }))) return;
        const fd = new FormData(); fd.append("model", b.dataset.model);
        try { await fetch("/ollama-local/delete", { method: "POST", body: fd }); } catch (e) {}
        olVeDaCai(el); olVeGoiY(el);
      };
    });
  }

  function olVeTimKiem(el) {
    const host = el.querySelector("#olSearch");
    if (!host) return;
    const chip = (k, nhan) => '<button class="ol-fchip" data-cap="' + k + '" type="button">' + esc(nhan) + "</button>";
    host.innerHTML = '<h3 class="ol-h">' + ic("search") + " " + esc(t("ol.find_title")) + "</h3>" +
      '<div class="ol-row"><input class="ol-in ol-q" placeholder="' + esc(t("ol.find_ph")) + '"></div>' +
      '<div class="ol-chips ol-filters">' + chip("", t("ol.cap_all")) + chip("tools", "tools") +
        chip("thinking", "thinking") + chip("vision", "vision") + chip("embedding", "embedding") + "</div>" +
      '<div class="ol-grid ol-kq"></div>';
    const kq = host.querySelector(".ol-kq");
    const o = host.querySelector(".ol-q");
    let cap = "";
    let timer = null;
    const chay = async () => {
      const p = new URLSearchParams({ q: o.value.trim(), capability: cap });
      let d = {};
      try { d = await (await fetch("/ollama-local/search?" + p)).json(); } catch (e) { return; }
      const ds = d.models || [];
      kq.innerHTML = ds.length ? ds.map(m => olTheModel(m)).join("")
                               : '<div class="ol-empty-line">' + esc(t("ol.find_none")) + "</div>";
      olNoiNutTai(kq, () => { olVeDaCai(el); chay(); });
    };
    o.oninput = () => { clearTimeout(timer); timer = setTimeout(chay, 300); };
    host.querySelectorAll(".ol-fchip").forEach((b) => {
      b.onclick = () => {
        cap = b.dataset.cap;
        host.querySelectorAll(".ol-fchip").forEach(x => x.classList.toggle("on", x === b));
        chay();
      };
    });
    host.querySelector('.ol-fchip[data-cap=""]').classList.add("on");
    chay();
  }

  // Cards that hold a list of gateways (an address and a key each), used top to bottom. Owner 05/11/2026: "OpenAI
  // Compatible" carries the advanced API keys (the seller lists its models itself), "Claude Compatible" is the
  // Anthropic-compatible route. Two separate cards, two separate lists, several keys each.
  const GW_CARDS = ["openai-compat", "anthropic-compat"];
  const GW_TEXT = {
    "openai-compat": { add: "models.adv_add_note", base: "models.oc_base_ph", key: "models.oc_key_ph", needKey: false },
    "anthropic-compat": { add: "models.ac_add_note", base: "models.ac_base_ph", key: "models.ac_key_ph", needKey: true },
  };
  const isGw = (pid) => GW_CARDS.indexOf(pid) >= 0;

  async function renderModelsCloudTab(el) {
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    const s = await freshSettings();
    const m = s.model || {};
    const providers = m.providers || [];
    // Đã kết nối xếp LÊN ĐẦU, chưa kết nối dồn xuống dưới; trong mỗi nhóm giữ nguyên thứ tự
    // gốc của PROVIDER_DEFS (sort có tiebreak theo chỉ số nên ổn định, không phụ thuộc engine).
    // Phải hỏi /claude/status mới biết Claude Code có đăng nhập thật không: nó không có
    // key_field nên server luôn trả configured=true, tin theo đó là Claude chưa đăng nhập vẫn
    // nằm chễm chệ trên cùng.
    //
    // NHƯNG PHẢI CÓ TRẦN CHỜ (chủ repo báo 06/09: trang Models đứng ở "Đang tải..." rất lâu).
    // Lượt gọi này CHẶN nét vẽ đầu tiên, mà trước đây nó trần trụi không timeout - trong khi
    // `freshSettings()` ngay trên đã có AbortController 6 giây từ lâu, kèm đúng chú thích
    // "nếu /settings chậm/treo thì KHÔNG để panel kẹt Đang tải... mãi". Cùng một bài học,
    // chỗ này chưa học. Phía server `/claude/status` đẻ một tiến trình Node và bản nhớ của nó
    // nằm trong RAM nên NGUỘI SẠCH sau mỗi lần cập nhật, nên lần mở đầu tiên sau update chắc
    // chắn phải chờ tiến trình. Và `catch` không cứu được: fetch treo thì không hề reject.
    //
    // 2,5 giây: đường ấm khoảng 3ms, đường nguội khoảng 750ms, nên trần này không cắt vào ca
    // thật nào. Quá hạn thì coi như chưa đăng nhập và VẼ TIẾP - thẻ có thể xếp thấp hơn thực
    // tế trong chốc lát, còn hơn để cả trang trắng. `refreshClaudeCard` ngay dưới vẫn hỏi lại
    // bất đồng bộ và ghi đúng trạng thái lên thẻ.
    let claudeSt = null;
    try {
      const ac = new AbortController();
      const hen = setTimeout(() => ac.abort(), 2500);
      try { claudeSt = await (await fetch("/claude/status", { signal: ac.signal })).json(); }
      finally { clearTimeout(hen); }
    } catch (e) {}
    const claudeOn = !!(claudeSt && claudeSt.connected);
    // kind "cli" nay có ba bộ não (Claude Code, Grok Build, Antigravity). Chỉ Claude mới phải
    // hỏi /claude/status; hai cái kia đã có `configured` thật từ server (đọc file đăng nhập).
    const provOn = (p) => (p.id === "anthropic-cli" ? claudeOn : !!p.configured);
    const provList = providers.map((p, i) => ({ p, i }))
      .sort((a, b) => (provOn(b.p) - provOn(a.p)) || (a.i - b.i))
      .map(x => x.p);
    // 0.351.0 (docs/dev/2026-10-model-routing-spec.md 2.1-2.4): the page draws the usage order the server keeps.
    // Only signed-in cards stand in it; the others wait behind "Connect another provider". The server counts Claude
    // Code as signed in whenever the binary exists, so a definite "not signed in" from /claude/status moves it out
    // (a timeout or an unknown answer keeps it where the server put it).
    const R = m.routing || {};
    MODEL_DEFAULTS = R.defaults || {};
    const pById = (id) => providers.find(p => p.id === id);
    const claudeP = pById("anthropic-cli") || {};
    const claudeOut = !!(claudeSt && !claudeSt.connected && !claudeSt.unknown && !claudeSt.cli_missing
      && !(claudeP.auth_mode === "api_key" && claudeP.auth_api_key_set));
    const order = (R.order || []).filter(id => pById(id) && !(id === "anthropic-cli" && claudeOut));
    const connList = order.map(pById);
    const offList = provList.filter(p => order.indexOf(p.id) < 0);
    const prof = (id) => (R.profiles || {})[id] || { model: "", reasoning: "high" };
    const multiKey = R.multi_key || [];
    const accts = m.accounts || {};
    ACCT_NAMES = {};
    ACCT_ITEMS = {};
    ACCT_KEYED = { "anthropic-cli": claudeP.auth_mode === "api_key" };
    PLAN_CLI.forEach(pid => {
      const l = accts[pid] || [];
      ACCT_ITEMS[pid] = l;
      const a = l.find(x => x.main || x.id === "main");
      if (a && a.label) ACCT_NAMES[pid] = a.label;
    });
    const bgCfg = R.background || { provider: "anthropic-cli", model: "", reasoning: "high" };
    const bgP = pById(bgCfg.provider) || {};
    const bgUse = R.bg_in_use || null;
    const ui = el._ordUi || (el._ordUi = { showOff: false, set: false });
    // First visit with nothing signed in (owner, 2026-10-29): the connect list comes first and open. Once the owner
    // folds or opens it, that choice wins.
    const showOff = ui.set ? ui.showOff : !connList.length;

    const KEYFIELD = { "openrouter": "openrouter_key", "anthropic-api": "anthropic_api_key", "openai": "openai_api_key", "gemini": "gemini_api_key", "groq": "groq_api_key", "deepseek": "deepseek_api_key", "ollama": "ollama_key", "openai-compat": "openai_compat_key", "anthropic-compat": "anthropic_compat_key" };
    // ---- Usage order cards (0.351.0). `ord` = {idx} for a card in the order, null for a card still to connect. ----
    const effName = (v) => t((window.JavisEffortSlider && window.JavisEffortSlider.LABEL_KEY[v]) || "eff.off");
    const FAST_BOLT = '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M13 2 4 14h6l-1 8 9-12h-6l1-8z"/></svg>';
    const ORD_GRIP = '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true"><circle cx="9" cy="6" r="1.7"/><circle cx="15" cy="6" r="1.7"/><circle cx="9" cy="12" r="1.7"/><circle cx="15" cy="12" r="1.7"/><circle cx="9" cy="18" r="1.7"/><circle cx="15" cy="18" r="1.7"/></svg>';
    const ORD_SWAP = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 4v16M7 4L3.5 7.5M7 4l3.5 3.5M17 20V4M17 20l-3.5-3.5M17 20l3.5-3.5"/></svg>';
    const chatLive = (p, ord) => !!ord && ord.idx > 0 && R.chat_in_use === p.id;
    const ordGrip = (p, ord) => ord && connList.length > 1
      ? `<button type="button" class="ord-grip" aria-label="${esc(t("models.ord_drag", { ten: p.label }))}">${ORD_GRIP}</button>` : "";
    // Owner 05/11/2026 (approved design docs/design/models-page-redesign.html): the badges stand at the end of the
    // chip row on every screen, so the head keeps the name and status whole: MAIN or Fallback N, IN USE when chat
    // runs on a fallback right now, BACKGROUND on the card background work is set to.
    const isBg = (p) => bgCfg.provider === p.id;
    const ordBadges = (p, ord) => !ord ? "" : `<div class="ord-badges-m">${ord.idx === 0
      ? `<span class="prov-badge">${ic("star")}MAIN</span>`
      : `<span class="ord-pos">${esc(t("models.ord_backup", { n: ord.idx }))}</span>`}${chatLive(p, ord)
      ? `<span class="prov-badge ord-live">${ic("zap")}${esc(t("models.ord_live"))}</span>` : ""}${isBg(p)
      ? `<span class="prov-badge ord-bgb">${ic("workflow")}${esc(t("models.badge_bg"))}</span>` : ""}</div>`;
    // Fast mode is one setting for the whole app (the composer's bolt); a chip shows the bolt while it is on and the
    // card's model supports it, same rule as the composer (JavisModelBar.fastNote).
    const fastOk = (pid, model) => !!(window.JavisModelBar && window.JavisModelBar.fastNote
      && window.JavisModelBar.fastNote(pid, model).supported);
    const effChip = (pid, level) => {
      const model = pid === "__bg" ? bgCfg.model : prof(pid).model;
      const prov = pid === "__bg" ? bgCfg.provider : pid;
      return `<button type="button" class="cp-eff ord-echip" data-ordpop="eff" aria-expanded="false" title="${esc(t("eff.head"))}"><span class="ord-etxt">${esc(effName(level))}</span><span class="cp-eff-fast ord-fast" data-ok="${fastOk(prov, model) ? 1 : 0}"${m.fast === true && fastOk(prov, model) ? "" : " hidden"}>${FAST_BOLT}</span><span class="mb-caret">▾</span></button>`;
    };
    const ordChips = (p, ord) => {
      if (!ord) return "";
      const pr = prof(p.id);
      return `<div class="ord-chips" data-p="${esc(p.id)}">
          <button type="button" class="mb-chip ord-mchip" data-ordpop="model" aria-expanded="false" title="${esc(t("models.change_model"))}">${ic("cpu")}<span class="ord-mtxt">${esc(pr.model || defName(p.id))}</span>${ic("chevron-up", { cls: "ord-up" })}</button>
          ${p.id === "muse" ? "" : effChip(p.id, pr.reasoning)}
          ${ordBadges(p, ord)}
        </div>`;
    };
    // Owner 05/11/2026, "the Tasks page style, more buttons, pull-up sheets"): every card in the order has a
    // ⋯ button that opens one sheet with all it can do (model, effort, make MAIN, move, add, check, disconnect).
    const cardMenuBtn = (p, ord) => ord
      ? `<button type="button" class="ord-ib ord-cmenu" data-cmenu="${esc(p.id)}" aria-haspopup="dialog" aria-label="${esc(t("models.card_menu", { ten: p.label }))}">${ic("ellipsis")}</button>` : "";
    // A card the router skips because a quota refusal marked it: say so and until when, with "Use again now". Before,
    // the page only showed the next card as "in use" and the owner could not tell why MAIN was passed over.
    const limitedAt = R.limited || {};
    const limitLine = (p, ord) => {
      const u = ord && limitedAt[p.id];
      if (!u) return "";
      const gio = new Date(u * 1000).toLocaleString([], { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
      return `<div class="ord-limit">${WARN_ICON} <span>${esc(t("models.limited_until", { gio }))}</span>
          <button type="button" class="gcard-btn ghost" data-retry="${esc(p.id)}">${esc(t("models.retry_now"))}</button></div>`;
    };
    const cardOpen = (p, ord) => `<div class="prov-card${(ord ? ord.idx === 0 : p.is_main) ? " main" : ""}${ord ? " ord-card" : ""}${chatLive(p, ord) ? " ord-inuse" : ""}"${ord ? ` data-dnd="prov" data-p="${esc(p.id)}"` : ` data-offp="${esc(p.id)}"`}>`;
    // The account a provider runs on now: the first one switched on and not resting (model_routing.active_account).
    const nowS = Date.now() / 1000;
    const acctReady = (a) => a.enabled && !(a.resting_until > nowS);
    const ST_IC = { ready: "circle-check", rest: "clock", off: "pause" };
    const acctList = (p) => {
      const list = accts[p.id] || [];
      const n = list.length;
      const cur = list.find(acctReady);
      const useChat = R.chat_in_use === p.id, useBg = !!bgUse && bgUse.provider === p.id;
      const rows = list.map((a, i) => {
        const isCur = !!cur && cur.id === a.id;
        const st = !a.enabled ? t("models.acct_off") : a.resting_until > nowS
          ? t("models.acct_rest", { gio: new Date(a.resting_until * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) })
          : t("models.acct_ready");
        const cls = !a.enabled ? "off" : a.resting_until > nowS ? "rest" : "ready";
        const pills = (isCur && useChat ? `<span class="ord-pill chat">${esc(t("models.acct_chat"))}</span>` : "")
          + (isCur && useBg ? `<span class="ord-pill bg">${esc(t("models.acct_bg"))}</span>` : "");
        return `<li class="ord-acct${a.enabled ? "" : " off"}${isCur && useChat ? " inuse" : isCur && useBg ? " inuse-bg" : ""}" data-dnd="acct:${esc(p.id)}" data-id="${esc(a.id)}">
            <span class="ord-ai">${ic("key-round")}</span>
            <span class="ord-atxt"><span class="ord-aname">${esc(a.label)}</span>
              <span class="ord-ast ${cls}">${ic(ST_IC[cls])}${a.key ? esc(a.key) + " · " : ""}${esc(st)}</span>${pills}</span>
            <span class="ord-actl">
              <button type="button" class="ord-ib" data-acct-menu="1" aria-haspopup="dialog" aria-label="${esc(t("models.acct_menu", { ten: a.label }))}">${ic("ellipsis")}</button>
            </span>
          </li>`;
      }).join("");
      return `<ol class="ord-accts" data-p="${esc(p.id)}">${rows}</ol>`;
    };
    const multiPlan = R.multi_plan || [];
    const planReady = (a) => a.enabled && a.signed_in && !(a.resting_until > nowS);
    const ordStatus = (p) => {
      if (multiPlan.indexOf(p.id) >= 0) {
        const pl = accts[p.id] || [];
        return pl.length > 1 ? " · " + t("models.pacct_keys", { ok: pl.filter(planReady).length, n: pl.length }) : "";
      }
      if (multiKey.indexOf(p.id) < 0) return "";
      const list = accts[p.id] || [];
      return " · " + t("models.ord_keys", { ok: list.filter(acctReady).length, n: list.length });
    };

    // ---- Several accounts on a plan card (0.353.0). Account 1 is the login above. ----
    const planAccts = (p, ord) => {
      if (!ord || multiPlan.indexOf(p.id) < 0) return "";
      if (p.id === "anthropic-cli" && p.auth_mode === "api_key") return "";   // Claude on an API key: no plan accounts
      const list = accts[p.id] || [];
      const n = list.length;
      const cur = list.find(planReady);
      const useChat = R.chat_in_use === p.id, useBg = !!bgUse && bgUse.provider === p.id;
      const rows = n < 2 ? "" : list.map((a, i) => {
        const isCur = !!cur && cur.id === a.id;
        const name = a.label || (a.main ? t("models.pacct_main") : t("models.pacct_n", { n: i + 1 }));
        // A Claude account on a long-lived token (2026-11-22) also shows when the token ends (Anthropic gives a year).
        const tokEnd = a.signed_in && a.token_expires_at
          ? " · " + (a.token_expired ? t("models.tok_expired")
            : t("models.tok_until", { ngay: new Date(a.token_expires_at * 1000).toLocaleDateString(LOC(), { dateStyle: "medium" }),
                                      n: Math.max(0, a.token_days_left || 0) }))
          : "";
        const st = (!a.enabled ? t("models.acct_off") : a.locked ? t("models.pacct_lock") : !a.signed_in ? t("models.pacct_out") : a.resting_until > nowS
          ? t("models.acct_rest", { gio: new Date(a.resting_until * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) })
          : t("models.pacct_ok")) + tokEnd;
        const cls = !a.enabled || a.locked || !a.signed_in ? "off" : a.resting_until > nowS ? "rest" : "ready";
        const pills = (isCur && useChat ? `<span class="ord-pill chat">${esc(t("models.acct_chat"))}</span>` : "")
          + (isCur && useBg ? `<span class="ord-pill bg">${esc(t("models.acct_bg"))}</span>` : "");
        return `<li class="ord-acct${a.enabled ? "" : " off"}${isCur && useChat ? " inuse" : isCur && useBg ? " inuse-bg" : ""}" data-dnd="pacct:${esc(p.id)}" data-id="${esc(a.id)}">
            <span class="ord-ai">${ic("user")}</span>
            <span class="ord-atxt"><span class="ord-aname">${esc(name)}</span>
              <span class="ord-ast ${cls}">${ic(ST_IC[cls])}${esc(st)}</span>${pills}</span>
            <span class="ord-actl">
              <button type="button" class="ord-ib" data-acct-menu="1" aria-haspopup="dialog" aria-label="${esc(t("models.acct_menu", { ten: name }))}">${ic("ellipsis")}</button>
            </span>
          </li>`;
      }).join("");
      // Adding an account happens in a pull-up sheet (bindOrderCards); the card lists the accounts once there are two.
      return n > 1 ? `<div class="ord-pacct" data-p="${esc(p.id)}">
          <div class="prov-auth-title">${esc(t("models.pacct_h"))}${infoBtn()}</div>${infoBody(esc(t(p.id === "antigravity-cli" ? "models.agy_pacct_note" : "models.pacct_note")))}
          <ol class="ord-accts">${rows}</ol>
        </div>` : "";
    };

    // withInfo: an (i) after the name; the card puts infoBody(...) right after this head.
    // The provider's own logo in a tile, with a dot for its state: green signed in, amber resting, grey otherwise
    // (owner 05/11/2026: "the cards need the providers' real logos"). Advanced API key holds keys of many sellers,
    // so it shows a key.
    const logoTile = (p, on) => {
      const L = window.JavisProviderLogos, svg = L ? L.svg(p.id) : "";
      return `<span class="prov-logo${svg ? "" : " ic-tile"}">${svg || ic("key-round")}<span class="prov-dot${limitedAt[p.id] ? " rest" : on ? " on" : ""}"></span></span>`;
    };
    // The small tag after the name says what pays for the card: the plan, or an API key.
    const PLAN_TAG = { "openai-oauth": "models.tag_chatgpt", "grok-cli": "models.tag_xai", "antigravity-cli": "models.tag_google",
                       "anthropic-cli": "models.tag_claude" };
    const kindTag = (p) => {
      if (p.id === "muse") return t("models.tag_muse");
      if (p.id === "anthropic-cli" && p.auth_mode === "api_key") return t("models.tag_api");
      if (PLAN_TAG[p.id]) return p.plan ? t("models.tag_plan", { goi: p.plan }) : t(PLAN_TAG[p.id]);
      if (isGw(p.id)) return t("models.tag_keys", { n: (accts[p.id] || []).length || (p.configured ? 1 : 0) });
      return t(p.id === "ollama-local" ? "models.tag_addr" : "models.tag_api");
    };
    // The button row under a card in the order, in the Tasks page's style: what the owner does most, with an icon
    // each, Disconnect last and in red. `o.check` is the attribute of the card's own check handler, `o.add` "plan"
    // (sign in another account) or "key" (another API key).
    const ordActs = (p, ord, o) => {
      if (!ord) return "";
      o = o || {};
      const canDisc = !(p.id === "anthropic-cli" && p.auth_mode === "api_key");
      return `<div class="ord-acts">
          ${isBg(p) ? "" : `<button type="button" class="ord-act" data-setbg="${esc(p.id)}">${ic("workflow")}<span>${esc(t("models.use_bg"))}</span></button>`}
          ${o.check ? `<button type="button" class="ord-act" ${o.check}="1">${ic("refresh-cw")}<span>${esc(t("models.check_short"))}</span></button>` : ""}
          ${o.add === "plan" ? `<button type="button" class="ord-act" data-addacc="${esc(p.id)}">${ic("user-plus")}<span>${esc(t("models.pacct_add"))}</span></button>` : ""}
          ${o.add === "key" ? `<button type="button" class="ord-act" data-addkey="${esc(p.id)}">${ic("plus")}<span>${esc(t("models.acct_add"))}</span></button>` : ""}
          ${o.add === "muse" ? `<button type="button" class="ord-act" data-museadd="1">${ic("user-plus")}<span>${esc(t("models.pacct_add"))}</span></button>` : ""}
          ${canDisc ? `<button type="button" class="ord-act danger" data-disccard="${esc(p.id)}">${ic("log-out")}<span>${esc(t("models.disconnect"))}</span></button>` : ""}
        </div>`;
    };
    const statusIc = (p, on) => limitedAt[p.id] ? ic("clock") : on ? ic("circle-check") : "";
    const provHead = (p, on, kindLabel, statusText, withInfo, ord) => `
        <div class="prov-head${ord ? " ord-head" : ""}">
          ${ordGrip(p, ord)}
          ${logoTile(p, on)}
          <div class="prov-info">
            <div class="prov-name">${esc(p.label)} <span class="prov-kind">${esc(kindTag(p))}</span>${withInfo ? infoBtn() : ""}</div>
            <div class="prov-status ${limitedAt[p.id] && ord ? "rest" : on ? "on" : ""}">${statusIc(p, on)}<span>${statusIc(p, on) ? String(statusText).replace(/^●\s*/, "") : statusText}${ord ? esc(ordStatus(p)) : ""}</span></div>
          </div>
          ${cardMenuBtn(p, ord)}
        </div>${ordChips(p, ord)}${limitLine(p, ord)}`;
    // CLI chưa có trên máy (thẻ agy và grok). Bản Docker tự cài hai CLI này lúc khởi động (0.85.1),
    // nên trong lúc nó đang cài thì nói đúng như vậy, đừng đưa một dòng lệnh cho người cài qua
    // Hostinger không có chỗ nào để gõ. `tu_cai` rỗng = máy không tự cài (bản cài tay): giữ lệnh như cũ.
    const cliSetup = (p, ten) => {
      if (p.cli_found) return "";
      if (p.tu_cai === "installing") {
        return `<div class="prov-steps"><div>${ic("loader", { cls: "ic-spin" })} ${esc(t("models.cli_auto_installing", { ten }))}</div></div>`;
      }
      const head = p.tu_cai === "failed" ? t("models.cli_auto_failed", { ten }) : t("models.cli_install");
      return `<div class="prov-steps"><div>${esc(head)}<br><code>${esc(p.cai_lenh || "")}</code></div></div>`;
    };
    // Muse (owner 26/11/2026): accounts are pasted cookies kept by Muse Gateway (server/muse.py); no Effort. Extra
    // model names go in the gateway sheet. Not connected: name, cookie, Connect, help and gateway folded.
    const MUSE_IC = { ready: "circle-check", rest: "circle-alert", off: "pause" };
    // The Muse guide (docs/37-muse.md, issue #1960): both routes, where the gateway is looked for, a busy port 8080.
    // Vietnamese UI opens the Vietnamese page, every other language the English one.
    const museGuide = () => `<a class="prov-doc" href="https://git.javisos.com/javis-os/blob/docs/${
      (window.JavisI18n && window.JavisI18n.lang() === "vi") ? "" : "en/"}37-muse.md" target="_blank" rel="noopener">${
      ic("book-open")}${esc(t("models.muse_guide"))} ↗</a>`;
    const museRows = (list) => list.map(a => {
      const cls = !a.enabled ? "off" : (a.error && !a.online) ? "rest" : "ready";
      const st = cls === "off" ? t("models.acct_off") : cls === "rest" ? t("models.muse_acct_err") : t("models.acct_ready");
      const name = a.label || t("models.muse_acct_n");
      return `<li class="ord-acct${a.enabled ? "" : " off"}" data-muse-acct="${esc(a.id)}">
          <span class="ord-ai">${ic("user")}</span>
          <span class="ord-atxt"><span class="ord-aname">${esc(name)}</span>
            <span class="ord-ast ${cls}">${ic(MUSE_IC[cls])}${esc(st)}</span></span>
          <span class="ord-actl">
            <button type="button" class="ord-ib" data-muse-menu="${esc(a.id)}" aria-haspopup="dialog" aria-label="${esc(t("models.acct_menu", { ten: name }))}">${ic("ellipsis")}</button>
          </span>
        </li>`;
    }).join("");
    const museForm = (p, mu) => `<div class="prov-action muse-form" style="flex-wrap:wrap">
          <input class="js-input prov-acname" data-muse-f="label" maxlength="60" autocomplete="off" spellcheck="false" placeholder="${esc(t("models.acname_ph"))}">
          <textarea class="js-input muse-cookie" data-muse-f="cookie" rows="3" autocomplete="off" spellcheck="false" placeholder="${esc(t("models.muse_cookie_ph"))}"></textarea>
          <button class="gcard-btn" data-muse-connect="1">${esc(t("models.muse_connect"))}</button>
          <span id="museMsg" class="gcard-meta" style="flex:1;min-width:200px"></span>
        </div>
        <details class="prov-help"><summary>${esc(t("models.muse_cookie_q"))}</summary>
          <ol class="muse-steps"><li>${esc(t("models.muse_step1"))}</li><li>${esc(t("models.muse_step2"))}</li>
            <li>${esc(t("models.muse_step3"))}</li><li>${esc(t("models.muse_step4"))}</li></ol></details>
        <details class="prov-help"${mu.ok === false ? " open" : ""}><summary>${esc(t("models.muse_gw_q"))}</summary>
          <div class="muse-gw">
            <input class="js-input" data-muse-f="base" inputmode="url" autocomplete="off" spellcheck="false" placeholder="${esc(t("models.muse_base_ph"))}" value="${esc(p.muse_base || "")}">
            <input class="js-input" data-muse-f="key" ${SECRET_ATTRS} placeholder="${esc(t(mu.key_from === "page" ? "models.muse_key_keep" : "models.muse_key_ph"))}">
            <div class="gcard-meta">${esc(t("models.muse_gw_note"))}</div>
          </div></details>
        ${museGuide()}`;
    const museCard = (p, ord) => {
      const mu = p.muse || {};
      const on = !!p.configured;
      const list = mu.accounts || [];
      const ok = list.filter(a => a.enabled && !(a.error && !a.online)).length;
      const st = on ? t("models.st_connected") + (list.length ? " · " + t("models.pacct_keys", { ok, n: list.length }) : "")
        : t("models.st_not_connected");
      return `${cardOpen(p, ord)}
          ${provHead(p, on, "", st, true, ord)}
          ${infoBody(esc(t("models.muse_note")) + " " + museGuide())}
          ${mu.ok === false ? `<div class="prov-note warn"><div>${WARN_ICON} <b>${esc(t("models.muse_gw_down"))}</b></div><div>${esc(mu.error || "")}</div><div>${museGuide()}</div></div>` : ""}
          ${on && ord && list.length ? `<ol class="ord-accts" data-p="muse">${museRows(list)}</ol>` : ""}
          ${ordActs(p, ord, { add: on && ord ? "muse" : "" })}
          ${on && ord ? "" : museForm(p, mu)}
        </div>`;
    };
    const provCard = (p, ord) => {
      if (p.id === "muse") return museCard(p, ord);
      const on = p.configured;
      // Máy thiếu binary CLI thì nói TẠI ĐÂY, đừng để user đăng nhập xanh rồi vào chat mới
      // vỡ (báo cáo 16/08: người mới cài "kết nối được nhưng không sử dụng được").
      // cli_found === false mới cảnh báo - undefined nghĩa là thẻ không thuộc diện kiểm.
      // One install box, with only the path that fits this machine (Docker or manual). The old
      // single line listed both paths, and told a Claude Code card that "sign-in is done" while
      // it had never signed in: that card always reports configured, so `on` proves nothing there.
      const cliWarn = (ten) => {
        if (p.cli_found !== false) return "";
        const signedIn = on && p.kind === "oauth";
        // "Sign in" means nothing to a Claude card that runs on an API key.
        const firstKey = signedIn ? "models.cliw_on"
          : (p.auth_mode === "api_key" ? "models.cliw_off_key" : "models.cliw_off");
        const how = p.docker
          ? `<div>${esc(t("models.cliw_docker"))}</div>`
          : `<div>${esc(t("models.cliw_manual"))}</div>
             <div class="prov-cmd"><code>${esc(p.cai_lenh || "")}</code></div>
             <div>${esc(t(p.kind === "cli" ? "models.cliw_after" : "models.cliw_after_plain"))}</div>
             <details class="prov-help"><summary>${esc(t("models.cliw_help_q"))}</summary>
               <div>${esc(t("models.cliw_help", { env: p.cli_env || "" }))}</div></details>`;
        return `<div class="prov-note warn" id="cliWarn-${ten}">
            <div>${WARN_ICON} <b>${esc(t("models.cli_missing"))} <code>${ten}</code></b></div>
            <div>${esc(t(firstKey))}</div>
            ${how}
          </div>`;
      };
      if (p.kind === "oauth") {
        const st = on
          ? t("models.st_connected") + esc(acctLine(p.id, [p.plan])) + " · " + p.models.length + " model"
          : t("models.st_not_connected") + " · " + p.models.length + " model";
        return `${cardOpen(p, ord)}
          ${provHead(p, on, "Device code", st, false, ord)}
          ${cliWarn("codex")}
          ${p.cli_found === false ? "" : `<div class="prov-note" id="codexUpd" style="display:none"></div>`}
          ${on ? planAccts(p, ord) : ""}
          ${ordActs(p, ord, { add: on && ord && multiPlan.indexOf(p.id) >= 0 ? "plan" : "" })}
          <div class="prov-action" style="flex-wrap:wrap">
            ${on && ord ? "" : on
              ? `<button class="gcard-btn ghost" data-oauth-disc="1">${esc(t("models.disconnect"))}</button>`
              : `${acctNameField(p.id)}<button class="gcard-btn" data-oauth-login="1">${esc(t("models.login_gpt"))}</button>
                 <button class="gcard-btn ghost" data-oauth-browser="1">${esc(t("models.via_browser"))}</button>`}
            <span id="oauthMsg" class="gcard-meta" style="margin-left:10px;flex:1;min-width:220px"></span>
          </div>
        </div>`;
      }
      if (p.id === "grok-cli") {
        // Bộ não thứ 11. Đây là thẻ CLI DUY NHẤT có nút "Đăng nhập" thật sự bấm được trên VPS:
        // `grok login --device-auth` in ra một link và một mã rồi tự đứng hỏi máy chủ, nên
        // Javis chỉ cần bóc link + mã đưa lên đây, không phải giả lập terminal như bản `agy`
        // 0.30-0.32.1 từng thử (và tắc trên Windows vì không có pseudo-terminal).
        const dn = p.dang_nhap || {};
        const st = on
          ? t("models.st_logged_in") + esc(acctLine(p.id, [p.account, p.plan])) + " · " + p.models.length + " model"
          : (p.cli_found ? t("models.st_cli_no_login") : t("models.st_no_cli", { ten: "Grok Build CLI" }));
        return `${cardOpen(p, ord)}
          ${provHead(p, on, "MCP/skill", st, true, ord)}
          ${infoBody(esc(t("models.grok_note")))}
          ${cliSetup(p, "Grok Build")}
          <div id="grokBox" class="prov-steps" style="display:none"></div>
          ${on ? planAccts(p, ord) : ""}
          ${ordActs(p, ord, { check: "data-grokcheck", add: on && multiPlan.indexOf(p.id) >= 0 ? "plan" : "" })}
          <div class="prov-action" style="flex-wrap:wrap">
            ${on && ord ? "" : on
              ? `<button class="gcard-btn ghost" data-grokcheck="1">${esc(t("qs.recheck"))}</button>
                 <button class="gcard-btn ghost" data-grokdisc="1">${esc(t("models.disconnect"))}</button>`
              : `${acctNameField(p.id)}<button class="gcard-btn" data-groklogin="1">${esc(t("auth.submit"))}</button>
                 <button class="gcard-btn ghost" data-grokcheck="1">${esc(t("qs.recheck"))}</button>`}
            <span id="grokMsg" class="gcard-meta" style="margin-left:10px;flex:1;min-width:200px">${on ? "" : esc(p.auth_error || "")}</span>
          </div>
        </div>`;
      }
      if (p.id === "antigravity-cli") {
        // Bộ não thứ 10. Không có nút "Đăng nhập" ở đây và đó là quyết định có lý do: đăng nhập
        // của `agy` là một giao diện bàn phím trong terminal, token thì nằm trong keyring hệ
        // điều hành chứ không phải file. Bản 0.30-0.32.1 có thử lái luồng đó qua một terminal
        // giả - chạy được trên Linux nhưng trên trang hiện ra một ô terminal bấm không ăn, còn
        // Windows không có pseudo-terminal nên luôn tắc. Người dùng `agy` vốn là dân code, gõ
        // một lệnh nhanh hơn hẳn. Nên thẻ này chỉ đưa đúng lệnh cần gõ.
        // Owner 05/11/2026: the card has Disconnect too. The keyring stays out of reach, so the server runs the
        // CLI's own sign-out when it has one and otherwise switches the card off in Javis; "Connect again" undoes it.
        const dn = p.dang_nhap || {};
        const off = !!p.javis_off;
        const st = on
          ? t("models.st_logged_in") + esc(acctNameTag(p.id)) + (p.auth_method ? " · " + esc(p.auth_method) : "")
            + " · " + p.models.length + " model"
          : off ? t("models.agy_off")
          : (p.cli_found ? t("models.st_cli_no_login") : t("models.st_no_cli", { ten: "Antigravity CLI" }));
        return `${cardOpen(p, ord)}
          ${provHead(p, on, "MCP/skill", st, true, ord)}
          ${infoBody(esc(t("models.agy_note")))}
          ${cliSetup(p, "Antigravity CLI")}
          ${on || off ? "" : `<div class="prov-steps">
            <div><b>${esc(t("models.agy_login"))}</b> <code>${esc(dn.dang_nhap || "agy")}</code>${dn.ghi_chu || dn.cuu_ho ? infoBtn() : ""}</div>
            ${dn.ghi_chu || dn.cuu_ho ? infoBody(esc(dn.ghi_chu || "") + (dn.cuu_ho ? `<div>${esc(dn.cuu_ho)}</div>` : "")) : ""}
            <div>${esc(t("models.agy_done"))}</div>
          </div>`}
          ${off ? `<div class="ord-offnote">${ic("info")}<span>${esc(t("models.agy_off_note"))}</span></div>` : ""}
          ${on ? planAccts(p, ord) : ""}
          ${ordActs(p, ord, { check: "data-agycheck", add: on && multiPlan.indexOf(p.id) >= 0 ? "plan" : "" })}
          <div class="prov-action" style="flex-wrap:wrap">
            ${off
              ? `<button class="gcard-btn" data-agyon="1">${ic("plug-zap")} ${esc(t("models.reconnect"))}</button>`
              : on && ord ? "" : `${on ? "" : acctNameField(p.id)}<button class="gcard-btn ghost" data-agycheck="1">${esc(t("qs.recheck"))}</button>
                 ${on ? `<button class="gcard-btn ghost" data-agydisc="1">${esc(t("models.disconnect"))}</button>` : ""}`}
            <span id="agyMsg" class="gcard-meta" style="margin-left:10px;flex:1;min-width:200px">${on || off ? "" : esc(p.auth_error || "")}</span>
          </div>
        </div>`;
      }
      if (p.kind === "cli") {   // Claude Code - trạng thái + login/logout nạp động qua /claude/status
        // Ô chọn nguồn xác thực. Cả hai lựa chọn giữ NGUYÊN năng lực (Bash, WebFetch, MCP, nối
        // phiên cũ); khác nhau ở chỗ ai trả tiền và ai chịu rủi ro. Javis cố ý không tắt cứng
        // đường subscription - chủ máy tự cân, nhưng phải cân khi đã BIẾT, nên có cảnh báo.
        // Owner 22/11/2026: one way in. Connecting gets a long-lived (1-year) token with a link and a code, the same
        // steps the old sign-in took, and it is never signed out midway; an Anthropic API key has its own card
        // ("Anthropic (API)"). The buttons are drawn by refreshClaudeCard once /claude/status answers. A machine still
        // set to the API key here keeps that choice, checked, so it knows what runs and can move off it.
        const byKey = p.auth_mode === "api_key";
        return `${cardOpen(p, ord)}
          <div class="prov-head${ord ? " ord-head" : ""}">
            ${ordGrip(p, ord)}
            ${logoTile(p, p.cli_found !== false)}
            <div class="prov-info">
              <div class="prov-name">${esc(p.label)} <span class="prov-kind">${esc(kindTag(p))}</span></div>
              <div class="prov-status" id="cliStatus">${esc(p.cli_found === false
                ? t("models.st_no_cli", { ten: "Claude Code" }) : t("models.checking"))}</div>
            </div>
            ${cardMenuBtn(p, ord)}
          </div>${ordChips(p, ord)}${limitLine(p, ord)}
          ${cliWarn("claude")}
          <div id="cliAction"></div>
          <div class="prov-note" id="cliUpd"></div>
          ${byKey ? `<div class="prov-auth">
            <div class="prov-auth-title">${esc(t("models.auth_title"))}${infoBtn()}</div>
            ${infoBody(`<div class="prov-auth-note"><b>${esc(t("models.auth_key"))}</b> ${esc(t("models.auth_key_d"))}</div>
              <div class="prov-auth-note">${esc(t("models.auth_key_gone"))}</div>`)}
            <label class="prov-auth-opt"><input type="radio" name="claudeAuth" value="subscription">
              <span><b>${esc(t("models.auth_sub"))}</b> ${esc(t("models.auth_sub_d"))}</span></label>
            <label class="prov-auth-opt"><input type="radio" name="claudeAuth" value="api_key" checked>
              <span><b>${esc(t("models.auth_key"))}</b>
              ${p.auth_api_key_set ? "" : ` <i>${esc(t("models.auth_key_none"))}</i>`}</span></label>
          </div>` : p.auth_warning ? `<div class="prov-auth">
            <div class="prov-auth-warn">${WARN_ICON} ${esc(t("models.auth_warn_short"))}${infoBtn()}</div>
            ${infoBody(`<div class="prov-auth-warn">${WARN_ICON} ${esc(p.auth_warning)}</div>`)}
          </div>` : ""}
          ${planAccts(p, ord)}
          ${ordActs(p, ord, { check: "data-cccheck", add: ord && multiPlan.indexOf(p.id) >= 0 && !byKey ? "plan" : "" })}
        </div>`;
      }
      const masked = (m[KEYFIELD[p.id]] || "").slice(-4);
      // A gateway card in the order (owner 05/11/2026): its gateways as a list like the keys of an API card, each
      // with its own address; ⋯ edits one, "Add key" opens the form in a sheet.
      if (ord && isGw(p.id)) {
        const gws = accts[p.id] || [];
        const ready = gws.filter(g => g.enabled && !(g.resting_until > nowS));
        const rows = gws.map((g) => {
          const cls = !g.enabled ? "off" : g.resting_until > nowS ? "rest" : "ready";
          const st = cls === "off" ? t("models.acct_off") : cls === "rest"
            ? t("models.acct_rest", { gio: new Date(g.resting_until * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) })
            : t("models.acct_ready");
          const live = !!ready[0] && ready[0].id === g.id && R.chat_in_use === p.id;
          return `<li class="ord-acct${g.enabled ? "" : " off"}${live ? " inuse" : ""}" data-dnd="adv:${esc(p.id)}" data-id="${esc(g.id)}">
              <span class="ord-ai">${ic("key-round")}</span>
              <span class="ord-atxt"><span class="ord-aname">${esc(g.label)}</span>
                <span class="ord-ast ${cls}">${ic(ST_IC[cls])}${esc(g.host)}${g.key ? " · " + esc(g.key) : ""} · ${esc(st)}</span></span>
              <span class="ord-actl"><button type="button" class="ord-ib" data-adv-menu="1" aria-haspopup="dialog" aria-label="${esc(t("models.acct_menu", { ten: g.label }))}">${ic("ellipsis")}</button></span>
            </li>`;
        }).join("");
        return `${cardOpen(p, ord)}
          ${provHead(p, on, "", esc(t("models.adv_status", { ok: ready.length, n: gws.length })), true, ord)}
          ${infoBody(esc(t("models.adv_note")))}
          <ol class="ord-accts" data-p="${esc(p.id)}">${rows}</ol>
          ${ordActs(p, ord, { add: "key" })}
        </div>`;
      }
      if (p.id === "openai-compat") {
        // OpenAI Compatible, the advanced API keys (owner 05/11/2026): any seller speaking the OpenAI API (NVIDIA Build, Kimi, OpenRouter
        // clones, LiteLLM, vLLM...). The key may be blank for a server that needs none; the model list comes from the
        // seller, and the model box opens only for a seller that lists none.
        return `${cardOpen(p, ord)}
          ${provHead(p, on, "MCP Javis", (on ? t("models.st_connected") : t("models.st_not_connected")) + " · " + p.models.length + " model", true, ord)}
          ${infoBody(esc(t("models.oc_note")))}
          <div class="prov-action" style="flex-wrap:wrap">
            <input class="js-input" id="ocLabel" spellcheck="false" style="flex:1 1 100%" placeholder="${esc(t("models.adv_label_ph"))}">
            <input class="js-input" id="ocBase" inputmode="url" spellcheck="false" style="flex:1 1 100%" value="${esc(m.openai_compat_base || "")}" placeholder="${esc(t("models.oc_base_ph"))}">
            <input class="js-input" id="ocModels" spellcheck="false" autocomplete="off" style="flex:1 1 100%;display:none" placeholder="${esc(t("models.adv_models_ph"))}">
            <input class="js-input" id="ocKey" ${SECRET_ATTRS} style="flex:1" placeholder="${on && masked ? esc(t("models.key_change_ph", { duoi: masked })) : esc(t("models.oc_key_ph"))}">
            <button class="gcard-btn" id="ocSave">${on ? esc(t("common.save")) : esc(t("models.connect"))}</button>
            ${on ? `<button class="gcard-btn ghost" data-disc="${p.id}">${esc(t("models.disconnect"))}</button>` : ""}
            <span id="ocMsg" class="gcard-meta" style="flex:1 1 100%"></span>
          </div>
        </div>`;
      }
      if (p.id === "anthropic-compat") {
        // 0.254.0: a gateway speaking the Anthropic Messages API. Most of them list no models, so
        // the card also takes the model names the seller gave (comma separated).
        const typed = (m.anthropic_compat_models || []).join(", ");
        return `${cardOpen(p, ord)}
          ${provHead(p, on, "MCP Javis", (on ? t("models.st_connected") : t("models.st_not_connected")) + " · " + p.models.length + " model", true, ord)}
          ${infoBody(esc(t("models.ac_note")))}
          <div class="prov-action" style="flex-wrap:wrap">
            <input class="js-input" id="acLabel" spellcheck="false" style="flex:1 1 100%" placeholder="${esc(t("models.adv_label_ph"))}">
            <input class="js-input" id="acBase" inputmode="url" spellcheck="false" style="flex:1 1 100%" value="${esc(m.anthropic_compat_base || "")}" placeholder="${esc(t("models.ac_base_ph"))}">
            <input class="js-input" id="acModels" list="acModelSug" spellcheck="false" autocomplete="off" style="flex:1 1 100%${typed ? "" : ";display:none"}" value="${esc(typed)}" placeholder="${esc(t("models.ac_models_ph"))}">
            <datalist id="acModelSug"></datalist>
            <input class="js-input" id="acKey" ${SECRET_ATTRS} style="flex:1" placeholder="${on && masked ? esc(t("models.key_change_ph", { duoi: masked })) : esc(t("models.ac_key_ph"))}">
            <button class="gcard-btn" id="acSave">${on ? esc(t("common.save")) : esc(t("models.connect"))}</button>
            ${on ? `<button class="gcard-btn ghost" data-disc="${p.id}">${esc(t("models.disconnect"))}</button>` : ""}
            <span id="acMsg" class="gcard-meta" style="flex:1 1 100%"></span>
          </div>
        </div>`;
      }
      return `${cardOpen(p, ord)}
        ${provHead(p, on, p.kind === "cli" ? "MCP/skill" : "MCP Javis", (on ? t("models.st_connected") : t("models.st_not_connected")) + " · " + p.models.length + " model", false, ord)}
        ${ord && multiKey.indexOf(p.id) >= 0 ? acctList(p) : p.needs_key
          ? `<div class="prov-action">${!on && multiKey.indexOf(p.id) >= 0 ? acctNameField(p.id) : ""}<input class="js-input" id="pk-${p.id}" ${SECRET_ATTRS} placeholder="${on ? esc(t("models.key_change_ph", { duoi: masked })) : esc(t("models.key_ph"))}"><button class="gcard-btn" data-pk="${p.id}">${on ? esc(t("models.key_change")) : esc(t("models.connect"))}</button>${on && !ord ? `<button class="gcard-btn ghost" data-disc="${p.id}">${esc(t("models.disconnect"))}</button>` : ""}</div>`
          : `<div class="prov-note">${esc(t("models.no_key_note"))}</div>`}
        ${ordActs(p, ord, { add: ord && multiKey.indexOf(p.id) >= 0 ? "key" : "" })}
      </div>`;
    };

    const swapRow = (i) => `<div class="ord-swap-row"><button type="button" class="ord-swap" data-swap="${i}" aria-label="${esc(t("models.ord_swap_aria", { a: connList[i - 1].label, b: connList[i].label }))}">${ORD_SWAP} ${esc(t("models.ord_swap"))}</button></div>`;
    const bgName = bgCfg.model || defName(bgCfg.provider);
    // Automatic (10/11/2026): Javis picks two models of MAIN's provider, one for its own work, one for handed-over jobs.
    const bgAuto = !!bgCfg.auto;
    const bgAutoSub = bgAuto ? t("models.bg_auto_sub", { nha: bgP.label || bgCfg.provider,
      nhe: bgCfg.light || defName(bgCfg.provider), giua: bgName }) : "";
    const useP = bgUse ? (pById(bgUse.provider) || {}) : {};
    const bgLine = !bgUse ? `<div class="aux-note warn">${WARN_ICON} ${esc(t("models.bg_none"))}</div>`
      : bgUse.step !== "background" ? `<div class="aux-note">${esc(t("models.bg_using", { bg: bgName,
          dung: (useP.label || bgUse.provider) + " · " + (bgUse.model || defName(bgUse.provider)) }))}</div>` : "";
    const moreHtml = offList.length ? `<div class="cview-section${connList.length ? "" : " ord-first"}">
        ${connList.length ? "" : `<div class="prov-note warn">${WARN_ICON} ${esc(t("models.ord_empty"))}</div>`}
        <button type="button" class="ord-more" id="ordMore" aria-controls="ordOff" aria-expanded="${showOff ? "true" : "false"}">
          <span class="ord-stack">${offList.filter(p => window.JavisProviderLogos && window.JavisProviderLogos.has(p.id)).slice(0, 3)
            .map(p => `<span class="prov-logo mini">${window.JavisProviderLogos.svg(p.id)}</span>`).join("") || `<span class="prov-logo mini ic-tile">${ic("plug")}</span>`}</span>
          <span class="ord-more-t"><b>${esc(t("models.connect_more"))}</b><span>${esc(offList.slice(0, 4).map(p => p.label).join(", ")
            + (offList.length > 4 ? " " + t("models.connect_more_n", { n: offList.length - 4 }) : ""))}</span></span>
          ${ic("chevron-down", { cls: "ord-more-c" })}
        </button>
        <div class="prov-list ord-off" id="ordOff" ${showOff ? "" : "hidden"}>${offList.map(p => provCard(p, null)).join("")}</div>
      </div>` : "";
    el.innerHTML = `
      ${connList.length ? "" : moreHtml}
      ${connList.length ? `<div class="cview-section">
        <h3>◆ ${esc(t("models.h_order"))} <span style="opacity:.5">${esc(t("models.h_order_sub"))}</span>${infoBtn()}</h3>
        ${infoBody(esc(t("models.order_note")))}
        <div class="prov-list ord-list">${connList.map((p, i) => (i ? swapRow(i) : "") + provCard(p, { idx: i })).join("")}</div>
      </div>` : ""}
      <div class="cview-section">
        <h3>◆ ${esc(t("models.h_aux"))} <span style="opacity:.5">${esc(t("models.h_aux_sub"))}</span>${infoBtn()}</h3>
        ${infoBody(esc(t("models.bg_note")))}
        <div class="gcard aux-card">
          <div class="aux-now">
            <span class="prov-logo ic-tile aux-ic">${ic("cpu")}</span>
            <div class="aux-now-txt">
              <div class="aux-now-model">${esc(bgAuto ? t("models.bg_auto") : bgName)}</div>
              <div class="aux-now-prov">${esc(bgAuto ? bgAutoSub : (bgP.label || bgCfg.provider))}</div>
            </div>
            <div class="aux-now-act ord-chips" data-p="__bg">
              ${bgCfg.provider === "muse" ? "" : effChip("__bg", bgCfg.reasoning)}
              <button type="button" class="gcard-btn" id="auxChange" aria-expanded="false">${esc(t("models.change_model"))}</button>
            </div>
          </div>
          ${order.indexOf(bgCfg.provider) < 0 ? `<div class="aux-note warn">${WARN_ICON} ${esc(t("models.bg_not_conn"))}</div>` : ""}
          ${bgLine}
        </div>
      </div>
      ${connList.length ? moreHtml : ""}`;

    bindOrderCards(el, { order, connList, offList, prof, accts, bgCfg, effName, multiKey, multiPlan, limited: limitedAt,
                         fast: m.fast === true, kindTag,
                         again: () => renderModelsCloudTab(el) });
    // Nguồn xác thực của gói Claude Code. Vẽ lại cả trang sau khi lưu vì cảnh báo phụ thuộc
    // cả lựa chọn này LẪN model việc nền - chỉ server mới ghép được hai thứ đó.
    el.querySelectorAll('input[name="claudeAuth"]').forEach((r) => {
      r.onchange = async () => {
        if (!r.checked) return;
        await saveSetting("model", { claude_auth: r.value });
        renderModelsCloudTab(el);
      };
    });

    el.querySelectorAll(".gcard-btn[data-pk]").forEach(b => {
      b.onclick = async () => {
        const pid = b.dataset.pk;
        const inp = document.getElementById("pk-" + pid);
        const val = (inp && inp.value || "").trim();
        const name = takeAcctName(el, pid);
        if (name === null) return;
        if (!val) { if (inp) inp.focus(); return; }
        b.disabled = true; b.textContent = t("settings.saving");
        await saveSetting("model", name ? { [KEYFIELD[pid]]: val, key_label: name } : { [KEYFIELD[pid]]: val });
        renderModelsCloudTab(el);
      };
    });
    JavisNapCham.goi("models", () => JavisPresets.mount(el, providers));
    const ocSave = document.getElementById("ocSave");
    if (ocSave) ocSave.onclick = async () => {
      const base = (document.getElementById("ocBase").value || "").trim();
      const key = (document.getElementById("ocKey").value || "").trim();
      const msg = document.getElementById("ocMsg");
      if (!/^https?:\/\//i.test(base)) { msg.textContent = t("models.oc_need_base"); document.getElementById("ocBase").focus(); return; }
      ocSave.disabled = true; ocSave.textContent = t("settings.checking");
      // The server reads {base}/models with this key (the seller's own model list) and saves only on success. A seller
      // that lists none gets the model box opened, then one tiny chat call with the typed model.
      let r;
      const lab = ((document.getElementById("ocLabel") || {}).value || "").trim();
      const models = ((document.getElementById("ocModels") || {}).value || "").trim();
      try { r = await postJson("/provider/openai-compat/connect", { base: base, key: key, models: models, label: lab }, 60000); } catch (e) { r = { ok: false, error: String(e) }; }
      if (!r || !r.ok) {
        ocSave.disabled = false; ocSave.textContent = t("models.connect");
        msg.innerHTML = WARN_ICON + " " + esc((r && r.error) || t("app.err_cap"));
        if (r && r.need_models) {
          const box = document.getElementById("ocModels");
          if (box) { box.style.display = ""; box.focus(); }
        }
        return;
      }
      forgetModelLists();
      await freshSettings();
      renderModelsCloudTab(el);
    };
    const acSave = document.getElementById("acSave");
    if (acSave) acSave.onclick = async () => {
      const base = (document.getElementById("acBase").value || "").trim();
      const key = (document.getElementById("acKey").value || "").trim();
      const models = (document.getElementById("acModels").value || "").trim();
      const msg = document.getElementById("acMsg");
      if (!/^https?:\/\//i.test(base)) { msg.textContent = t("models.oc_need_base"); document.getElementById("acBase").focus(); return; }
      acSave.disabled = true; acSave.textContent = t("settings.checking");
      // The server tries {base}/v1/models, else one tiny /v1/messages call with the first model; saves only on success.
      let r;
      const lab = ((document.getElementById("acLabel") || {}).value || "").trim();
      try { r = await postJson("/provider/anthropic-compat/connect", { base: base, key: key, models: models, label: lab }, 60000); } catch (e) { r = { ok: false, error: String(e) }; }
      if (!r || !r.ok) {
        acSave.disabled = false; acSave.textContent = t("models.connect");
        msg.innerHTML = WARN_ICON + " " + esc((r && r.error) || t("app.err_cap"));
        // 0.308.0: the model box stays hidden (the list comes from the gateway, picked under Main model) until a
        // gateway turns out to list nothing. Then it opens with the usual names to pick from.
        if (r && r.need_models) {
          const box = document.getElementById("acModels"), dl = document.getElementById("acModelSug");
          if (dl) dl.innerHTML = (r.suggest || []).map(x => `<option value="${esc(x)}"></option>`).join("");
          if (box) { box.style.display = ""; box.focus(); }
        }
        return;
      }
      forgetModelLists();
      await freshSettings();
      renderModelsCloudTab(el);
    };
    el.querySelectorAll(".gcard-btn[data-disc]").forEach(b => {
      b.onclick = async () => {
        b.disabled = true; b.textContent = t("models.disconnecting");
        await saveSetting("model", { clear_key: b.dataset.disc });
        renderModelsCloudTab(el);
      };
    });
    const ol = el.querySelector("[data-oauth-login]");
    // The first sign-in waits for the account's name and saves it as account 1's label before the link opens.
    const named = (pid, go) => async () => {
      const name = takeAcctName(el, pid);
      if (name === null) return;
      try { await savePlanName(pid, name); } catch (e) {}
      go();
    };
    if (ol) ol.onclick = named("openai-oauth", () => startOauthLogin(el));
    const ob = el.querySelector("[data-oauth-browser]");
    if (ob) ob.onclick = named("openai-oauth", () => startOauthBrowser(el));
    const agk = el.querySelector("[data-agycheck]");
    if (agk) agk.onclick = async () => {
      const msg = el.querySelector("#agyMsg");
      // Antigravity signs in from a terminal, so its name is saved when the owner checks the card afterwards.
      const name = takeAcctName(el, "antigravity-cli");
      if (name === null) return;
      try { await savePlanName("antigravity-cli", name); } catch (e) {}
      agk.disabled = true; const cu2 = agk.textContent; agk.textContent = t("models.trying");
      if (msg) msg.textContent = t("models.testing");
      let r = null;
      // Gửi kèm brain đang mở: phần `mcp` của câu trả lời soi cấu hình theo ĐÚNG brain đó
      // (header X-Javis-Vault khoá tool file/lịch vào một brain), nên hỏi trống là soi nhầm.
      const _br = window.currentBrainPath ? currentBrainPath() : "brain";
      try { r = await (await fetch(`/antigravity/check?brain=${encodeURIComponent(_br)}`,
                                   { method: "POST" })).json(); }
      catch (e) { r = { ok: false, error: t("common.net_err") }; }
      agk.disabled = false; agk.textContent = cu2;
      // Nói RIÊNG chuyện tool của Javis. "Chat được" và "gọi được tool của Javis" là hai
      // chuyện khác nhau, và suốt các bản 0.30-0.42 cái thứ hai luôn hỏng trong khi cái thứ
      // nhất vẫn xanh - nên thẻ này chỉ báo "Dùng được" là báo thiếu đúng chỗ đau.
      const mcpTxt = (r && r.mcp)
        ? (r.mcp.ok ? " · " + esc(t("models.mcp_ok"))
           : (r.mcp.hub_bat === false ? " · " + esc(t("models.mcp_off"))
              : " · <b>" + esc(t("models.mcp_fail")) + "</b>"))
        : "";
      if (r && r.ok) {
        if (msg) msg.innerHTML = OK_ICON + " " + esc(t("models.works")) + mcpTxt;
        _daHoiModel.delete("antigravity-cli");
        setTimeout(() => renderModelsCloudTab(el), 700);
      } else if (msg) msg.innerHTML = Icons.warn((r && r.error) || t("models.not_works")) + mcpTxt;
    };
    const agd = el.querySelector("[data-agydisc]");
    if (agd) agd.onclick = () => disconnectCard(el, "antigravity-cli", agd);
    const agon = el.querySelector("[data-agyon]");
    if (agon) agon.onclick = async () => {
      const msg = el.querySelector("#agyMsg");
      agon.disabled = true; agon.textContent = t("models.trying");
      let r = null;
      try { r = await (await fetch("/antigravity/reconnect", { method: "POST" })).json(); }
      catch (e) { r = { ok: false, error: t("common.net_err") }; }
      _daHoiModel.delete("antigravity-cli");
      if (r && r.connected) { renderModelsCloudTab(el); return; }
      agon.disabled = false; agon.textContent = t("models.reconnect");
      if (msg) msg.innerHTML = Icons.warn((r && r.error) || t("models.not_works"));
      setTimeout(() => renderModelsCloudTab(el), 1500);
    };
    // ---- Muse: connect with one pasted cookie ----
    const mcn = el.querySelector("[data-muse-connect]");
    if (mcn) mcn.onclick = async () => {
      const box = (k) => el.querySelector(`[data-muse-f="${k}"]`);
      const val = (k) => ((box(k) || {}).value || "").trim();
      const msg = el.querySelector("#museMsg");
      const muP = providers.find(p => p.id === "muse") || {};
      if (!val("cookie") && !((muP.muse || {}).accounts || []).length) {
        if (box("cookie")) box("cookie").focus();
        if (msg) msg.innerHTML = Icons.warn(t("models.muse_need_cookie"));
        return;
      }
      mcn.disabled = true; const cu = mcn.textContent; mcn.textContent = t("models.trying");
      if (msg) msg.textContent = t("models.muse_testing");
      const r = await postJson("/provider/muse/connect", { label: val("label"), cookie: val("cookie"),
        base: val("base"), key: val("key") }, 180000);
      mcn.disabled = false; mcn.textContent = cu;
      if (!r || !r.ok) { if (msg) msg.innerHTML = Icons.warn((r && r.error) || t("app.err_cap")); return; }
      _daHoiModel.delete("muse");
      if (r.warn && window.JavisToast) window.JavisToast(r.warn);
      renderModelsCloudTab(el);
    };
    // No cached gateway view yet: ask once for a fresh one, then draw again.
    const museP = providers.find(p => p.id === "muse");
    if (museP && museP.muse && museP.muse.checking && !el._museAsked) {
      el._museAsked = true;
      fetch("/provider/muse/status").then(r => r.json()).then(() => { if (el.isConnected) renderModelsCloudTab(el); })
        .catch(() => {});
    } else if (museP && museP.muse && !museP.muse.checking) el._museAsked = false;
    // ---- Grok Build CLI: đăng nhập device code ngay trên trang ----
    const gkl = el.querySelector("[data-groklogin]");
    if (gkl) gkl.onclick = async () => {
      const msg = el.querySelector("#grokMsg"), box = el.querySelector("#grokBox");
      const name = takeAcctName(el, "grok-cli");
      if (name === null) return;
      try { await savePlanName("grok-cli", name); } catch (e) {}
      gkl.disabled = true; const cu = gkl.textContent; gkl.textContent = t("models.opening");
      if (msg) msg.textContent = t("models.grok_ask");
      let r = null;
      try { r = await (await fetch("/grok/login-start", { method: "POST" })).json(); }
      catch (e) { r = { ok: false, error: t("common.net_err") }; }
      gkl.disabled = false; gkl.textContent = cu;
      if (!r || !r.ok) { if (msg) msg.innerHTML = Icons.warn((r && r.error) || t("models.cant_open")); return; }
      if (r.xong) { renderModelsCloudTab(el); return; }
      // Link + mã hiện ra để người dùng mở trên MÁY CỦA HỌ - đây là cả lý do tồn tại của
      // đường device code: máy chạy Javis (VPS) không cần có trình duyệt.
      if (box) {
        box.style.display = "";
        box.innerHTML = `<div>${esc(t("models.grok_open"))}<br><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.url)}</a></div>`
          + (r.code ? `<div>${esc(t("models.grok_code"))} <code>${esc(r.code)}</code></div>` : "")
          + `<div>${esc(t("models.grok_back"))}</div>`;
      }
      if (msg) msg.textContent = t("models.wait_browser");
      // Vẽ lại phần "CLI đang nói gì" dưới link. Bản 0.50.0 chỉ có một dòng "đang chờ" quay
      // mãi, nên người dùng xác nhận xong trên accounts.x.ai mà thẻ vẫn im thì không ai biết
      // `grok login` đang kẹt ở đâu - đúng lỗi báo ngày 28/08/2026.
      const veLog = (d, xong) => {
        if (!box || !d || !d.nhat_ky || !d.nhat_ky.length) return;
        const dong = d.nhat_ky.filter(x => !/^\[/.test(x));
        const cuoi = dong.length ? dong[dong.length - 1] : "";
        let h = box.querySelector("#grokLog");
        if (!h) {
          h = document.createElement("div");
          h.id = "grokLog"; h.className = "gcard-meta"; h.style.marginTop = "6px";
          box.appendChild(h);
        }
        h.innerHTML = xong
          ? `${esc(t("models.grok_log"))}<br><code style="white-space:pre-wrap">${esc(d.nhat_ky.slice(-8).join("\n"))}</code>`
          : (cuoi ? `Grok CLI: <code>${esc(cuoi.slice(0, 160))}</code>` : "");
      };
      // Hỏi lại tới khi CLI báo xong. Trần 5 phút cho khớp vòng device code của xAI; hết giờ
      // thì nói thẳng là hết giờ chứ không quay mãi.
      const han = Date.now() + 300000;
      const quay = async () => {
        let d = null;
        try { d = await (await fetch("/grok/login-poll")).json(); } catch (e) {}
        if (d && d.connected) { _daHoiModel.delete("grok-cli"); renderModelsCloudTab(el); return; }
        if (Date.now() > han) {
          if (msg) msg.innerHTML = Icons.warn(t("models.timeout_login"));
          veLog(d, true);
          return;
        }
        if (d && !d.dang_cho) {
          if (msg) msg.innerHTML = Icons.warn(d.error || t("models.login_incomplete"));
          veLog(d, true);
          return;
        }
        veLog(d, false);
        setTimeout(quay, 2000);
      };
      setTimeout(quay, 2000);
    };
    const gkd = el.querySelector("[data-grokdisc]");
    if (gkd) gkd.onclick = async () => {
      gkd.disabled = true; gkd.textContent = t("models.disconnecting");
      try { await fetch("/grok/logout", { method: "POST" }); } catch (e) {}
      _daHoiModel.delete("grok-cli");
      renderModelsCloudTab(el);
    };
    const gkc = el.querySelector("[data-grokcheck]");
    if (gkc) gkc.onclick = async () => {
      const msg = el.querySelector("#grokMsg");
      gkc.disabled = true; const cu3 = gkc.textContent; gkc.textContent = t("models.trying");
      if (msg) msg.textContent = t("models.testing");
      let r = null;
      // Gửi kèm brain đang mở, cùng lý do với nút của `agy`: phần `mcp` soi cấu hình theo
      // ĐÚNG brain đó, hỏi trống là soi nhầm chỗ.
      const _br2 = window.currentBrainPath ? currentBrainPath() : "brain";
      try { r = await (await fetch(`/grok/check?brain=${encodeURIComponent(_br2)}`,
                                   { method: "POST" })).json(); }
      catch (e) { r = { ok: false, error: t("common.net_err") }; }
      gkc.disabled = false; gkc.textContent = cu3;
      // Nói RIÊNG chuyện tool của Javis: "chat được" và "gọi được tool của Javis" là hai
      // chuyện khác nhau, và cái thứ hai mới là chỗ đã ba lần hỏng câm với `agy`.
      const mcpTxt2 = (r && r.mcp)
        ? (r.mcp.co_javis ? " · " + esc(t("models.mcp_ok"))
           : (r.mcp.hub_bat === false ? " · " + esc(t("models.mcp_off"))
              : " · <b>" + esc(t("models.mcp_fail")) + "</b>"))
        : "";
      if (r && r.ok) {
        if (msg) msg.innerHTML = OK_ICON + " " + esc(t("models.works")) + mcpTxt2;
        _daHoiModel.delete("grok-cli");
        setTimeout(() => renderModelsCloudTab(el), 700);
      } else if (msg) {
        msg.innerHTML = Icons.warn((r && r.error) || t("models.not_works")) + mcpTxt2;
        // Chưa dùng được thì hiện luôn chỗ Javis đã nhìn: binary nào, thư mục nào, trong đó
        // có file gì. Chỉ TÊN file và TÊN khoá - giá trị trong auth.json là token thật.
        const cd = r && r.chan_doan, box2 = el.querySelector("#grokBox");
        if (cd && box2) {
          box2.style.display = "";
          const fs = (cd.files || []).map(x => x.ten).join(", ") || t("models.diag_empty");
          box2.innerHTML = `<div class="gcard-meta">${esc(t("models.diag_intro"))}<br>`
            + `binary <code>${esc(cd.cli_path || t("models.diag_missing"))}</code><br>`
            + `${esc(t("models.diag_dir"))} <code>${esc(cd.home || "")}</code> - ${esc(cd.home_ton_tai ? t("models.diag_yes") : t("models.diag_no_have"))}<br>`
            + `${esc(t("models.diag_files"))} <code>${esc(fs)}</code><br>`
            + `${esc(t("models.diag_token"))} <b>${esc(cd.co_token ? t("models.diag_yes") : t("models.diag_no"))}</b>`
            + (cd.khoa_cap_cao && cd.khoa_cap_cao.length
               ? `<br>${esc(t("models.diag_keys"))} <code>${esc(cd.khoa_cap_cao.slice(0, 20).join(", "))}</code>` : "")
            + (cd.nhat_ky && cd.nhat_ky.length
               ? `<br>${esc(t("models.diag_last"))}<br><code style="white-space:pre-wrap">${esc(cd.nhat_ky.slice(-8).join("\n"))}</code>` : "")
            + `</div>`;
        }
      }
    };
    const od = el.querySelector("[data-oauth-disc]");
    if (od) od.onclick = async () => {
      od.disabled = true; od.textContent = t("models.disconnecting");
      try { await fetch("/oauth/openai/disconnect", { method: "POST" }); } catch (e) {}
      _daHoiModel.delete("openai-oauth");
      renderModelsCloudTab(el);
    };
    refreshClaudeCard(el);   // nạp trạng thái đăng nhập Claude Code (bất đồng bộ)
    hoiModelConNo(el, provList);   // thẻ "0 model" của provider đã kết nối: hỏi danh sách thật
    JavisNapCham.goi("models", () => JavisCliUpdates.load(el, true, () => { _daHoiModel.delete("openai-oauth"); renderModelsCloudTab(el); }));
  }

  // Provider nào ĐÃ kết nối mà thẻ vẫn hiện "0 model" thì đi hỏi danh sách thật ngay tại đây.
  //
  // Vì sao cần: con số trên thẻ đọc từ `model.catalog` trong settings, mà catalog chỉ được ghi
  // SAU một lần lấy live thành công. ChatGPT không có catalog mặc định (danh sách model do
  // Codex quyết, Javis cố ý không ghim version), nên trên máy mới đăng nhập xong là thẻ hiện
  // "● Đã kết nối · 0 model" và nằm im như vậy cho tới khi ai đó mở hộp chọn model - trông y
  // hệt đăng nhập hỏng. Máy cũ không thấy lỗi này chỉ vì catalog đã có sẵn từ lần trước.
  const _daHoiModel = new Set();   // hỏi HỤT thì thôi, không quay vòng vô tận
  async function hoiModelConNo(el, provList) {
    const rong = (provList || []).filter(p => p.configured && !(p.models || []).length
                                              && !_daHoiModel.has(p.id));
    if (!rong.length) return;
    let coThem = false;
    for (const p of rong) {
      _daHoiModel.add(p.id);
      try {
        const r = await (await fetch("/provider/models?provider=" + encodeURIComponent(p.id) + "&refresh=1")).json();
        // `live` = vừa lấy được thật và server đã ghi vào catalog → vẽ lại là con số đúng.
        if (r && r.live && r.models && r.models.length) coThem = true;
        else if (r && r.error) {
          const box = el.querySelector("#oauthMsg");
          if (box && p.kind === "oauth" && !box.textContent.trim()) box.innerHTML = Icons.warn(r.error);
        }
      } catch (e) {}
    }
    if (coThem && el.isConnected) renderModelsCloudTab(el);
  }

  // ---- Card Claude Code: status + login/logout (giống OpenAI OAuth) ----
  // 0.351.0: what the Models page's usage order does (docs/dev/2026-10-model-routing-spec.md 2.1-2.4). Called after
  // every draw of the tab; each change saves at once and draws the tab again from the server's answer.
  // 0.355.0 (owner 27/10): "default" alone tells nothing, so it names the model it stands for when the server knows it.
  let MODEL_DEFAULTS = {};
  // Owner 07/11/2026: the first sign-in of a card asks for the account's name, so two accounts never read alike. A plan
  // card keeps it as account 1's label (plan_accounts), an API card as its first key's label. Filled on every draw.
  let ACCT_NAMES = {};      // plan card id -> account 1's label
  let ACCT_ITEMS = {};      // plan card id -> its account list, so saving a name keeps order and on/off
  let ACCT_KEYED = {};      // plan card id -> true while it runs on an API key (no plan account is in use)
  const acctNameField = (pid) => `<input class="js-input prov-acname" data-acname="${esc(pid)}" maxlength="60" autocomplete="off"
    spellcheck="false" placeholder="${esc(t("models.acname_ph"))}" value="${esc(ACCT_NAMES[pid] || "")}">`;
  // The typed name, "" when the card has no name box, or null after pointing at the empty box: the sign-in waits.
  function takeAcctName(el, pid) {
    const inp = el.querySelector(`[data-acname="${pid}"]`);
    if (!inp) return "";
    const v = inp.value.trim();
    if (!v) {
      inp.classList.add("need");
      inp.placeholder = t("models.acname_need");
      inp.focus();
      return null;
    }
    inp.classList.remove("need");
    return v;
  }
  async function savePlanName(pid, name) {
    if (!name || name === ACCT_NAMES[pid]) return;
    const items = (ACCT_ITEMS[pid] && ACCT_ITEMS[pid].length ? ACCT_ITEMS[pid] : [{ id: "main", label: "", enabled: true }])
      .map(a => ({ id: a.id, label: a.id === "main" ? name : (a.label || ""), enabled: a.enabled !== false }));
    ACCT_NAMES[pid] = name;
    await saveSetting("model", { accounts: { provider: pid, items: items } });
  }
  // " · name" for a plan card's status line, "" when account 1 has none yet.
  const acctNameTag = (pid) => ACCT_NAMES[pid] ? " · " + ACCT_NAMES[pid] : "";
  // The EXTRA account a plan card runs on now (the first one switched on, signed in and not resting), or null while
  // account 1 runs. The status line then names that account, its e-mail and its plan: it used to keep showing account
  // 1's, so a card running on a Max account still read "Pro" (owner's video, 10/11/2026).
  const acctInUse = (pid) => {
    const nowS = Date.now() / 1000;
    const l = ACCT_KEYED[pid] ? [] : (ACCT_ITEMS[pid] || []);
    const cur = l.length > 1 ? l.find(a => a.enabled && a.signed_in && !(a.resting_until > nowS)) : null;
    return cur && !(cur.main || cur.id === "main") ? cur : null;
  };
  // " · name · e-mail · plan" of the account in use. `own` is what the card's own login (account 1) reports.
  const acctLine = (pid, own) => {
    const cur = acctInUse(pid);
    if (!cur) return acctNameTag(pid) + (own || []).filter(Boolean).map(x => " · " + x).join("");
    const no = (ACCT_ITEMS[pid] || []).indexOf(cur) + 1;
    return [cur.label || t("models.pacct_n", { n: no }), cur.email, cur.plan].filter(Boolean).map(x => " · " + x).join("");
  };
  // A subscription CLI with nothing set picks its own model by plan, which Javis cannot read: say so instead of "default".
  const PLAN_CLI = ["anthropic-cli", "openai-oauth", "grok-cli", "antigravity-cli"];
  const defName = (pid) => MODEL_DEFAULTS[pid] ? t("models.mp_default_is", { m: MODEL_DEFAULTS[pid] })
    : PLAN_CLI.indexOf(pid) >= 0 ? t("models.mp_default_cli") : t("models.mp_default");

  function bindOrderCards(el, c) {
    const MO = window.JavisModelsOrder;
    const save = async (patch) => { await saveSetting("model", patch); c.again(); };
    const items = (pid) => (c.accts[pid] || []).map(a => ({ id: a.id, label: a.label, enabled: !!a.enabled }));
    // `removed` names the accounts to delete; one merely missing from `list` (a stale page) is kept by the server.
    const saveAcc = (pid, list, removed) => save({ accounts: { provider: pid, items: list, removed: removed || [] } });

    el.querySelectorAll(".ord-swap[data-swap]").forEach(b => b.onclick = () => {
      b.disabled = true;
      save({ order: MO.swapAt(c.order, Number(b.dataset.swap)) });
    });
    MO.bindDrag(el, { onDrop: (key, from, to) => {
      if (key === "prov") save({ order: MO.move(c.order, from, to) });
      else if (key.indexOf("acct:") === 0) saveAcc(key.slice(5), MO.move(items(key.slice(5)), from, to));
      else if (key.indexOf("pacct:") === 0) saveAcc(key.slice(6), MO.move(items(key.slice(6)), from, to));
      else if (key.indexOf("adv:") === 0) save({ adv_keys: { provider: key.slice(4), items: MO.move(items(key.slice(4)), from, to) } });
    } });

    // ---- pull-up sheets: every picker, menu, form and confirmation of this page ----
    // 0.352.0 gave a phone a bottom sheet and kept a popover under the chip on a computer. The owner asked on 05/11/2026
    // for the Tasks page style everywhere: "use pull up, not drop down" (approved design:
    // docs/design/models-page-redesign.html). The model list, the Effort slider, the background model, a card's ⋯, a
    // key's or an account's ⋯, the add forms and the Disconnect question all slide up from the bottom on every
    // screen, with a title and a close button; nothing unfolds inside a card any more.
    let openPop = null;
    const closePop = () => {
      if (!openPop) return;
      const o = openPop;
      openPop = null;
      if (o.slider) o.slider.destroy();
      if (o.onClose) o.onClose();
      o.el.remove();
      if (o.back) o.back.remove();
      if (o.btn) o.btn.setAttribute("aria-expanded", "false");
    };
    // A phone keeps its keyboard down until a box is tapped; a computer types at once.
    const phone = () => window.matchMedia("(max-width: 600px)").matches;
    const shell = (wrap, cls, title, sub, logo) => {
      const back = document.createElement("div");
      back.className = "ord-sheet-back";
      const pop = document.createElement("div");
      pop.className = "ord-pop ord-sheet " + cls;
      pop.setAttribute("aria-modal", "true");
      pop.innerHTML = `<div class="ord-sheet-grab" aria-hidden="true"></div>
        <div class="ord-sheet-head">${logo || ""}<b>${esc(title)}${sub ? `<small>${esc(sub)}</small>` : ""}</b>
          <button type="button" class="ord-sheet-x" aria-label="${esc(t("common.close"))}">${X_ICON}</button></div>
        <div class="ord-sheet-body"></div>`;
      document.body.appendChild(back);
      document.body.appendChild(pop);
      pop.querySelector(".ord-sheet-x").onclick = () => closePop();
      return { pop: pop, body: pop.querySelector(".ord-sheet-body"), sheet: true, back: back };
    };
    el._ordClose = closePop;
    // One pair of document listeners for every visit of the page (2026-11-10): `el` is a new element each time, and
    // a pair bound per element stayed on the document with its old page for good. They act on the page drawn last.
    MO._closeOwner = el;
    if (!MO._closeBound) {
      MO._closeBound = true;
      document.addEventListener("pointerdown", (e) => {
        const o = MO._closeOwner;
        if (o && o._ordClose && !(e.target.closest && e.target.closest(".ord-chips, .ord-pop"))) o._ordClose();
      }, true);
      document.addEventListener("keydown", (e) => { const o = MO._closeOwner; if (e.key === "Escape" && o && o._ordClose) o._ordClose(); });
    }
    const opened = (btn, sh, slider, onClose) => {
      openPop = { el: sh.pop, btn: btn || null, slider: slider || null, back: sh.back || null, onClose: onClose || null };
      if (btn) btn.setAttribute("aria-expanded", "true");
    };
    const cardOf = (pid) => c.connList.concat(c.offList || []).find(p => p.id === pid) || { id: pid, label: pid };
    const logoOf = (pid) => {
      const L = window.JavisProviderLogos, s = L ? L.svg(pid) : "";
      return `<span class="prov-logo sm${s ? "" : " ic-tile"}">${s || ic("key-round")}</span>`;
    };
    // A menu in the Tasks page's style: groups of finger-sized rows, an icon tile in front, a short line under the
    // label, the risky one in red at the end. Row: { ic, label, sub, tone, danger, sel, run }. A falsy row is skipped.
    const menuSheet = (btn, title, groups, sub, logo) => {
      closePop();
      const sh = shell(null, "ord-msheet", title, sub, logo);
      sh.pop.setAttribute("role", "dialog");
      sh.pop.setAttribute("aria-label", title);
      const flat = [];
      sh.body.innerHTML = groups.map(g => (g || []).filter(Boolean)).filter(g => g.length).map(g => `<div class="ord-mgrp">${g.map(m => {
        flat.push(m);
        return `<button type="button" class="ord-mi${m.danger ? " danger" : ""}${m.tone ? " " + m.tone : ""}" data-mi="${flat.length - 1}"${m.sel ? ' aria-current="true"' : ""}><span class="ord-mic">${ic(m.ic)}</span><span class="ord-mt">${esc(m.label)}${m.sub ? `<span class="ord-ms">${esc(m.sub)}</span>` : ""}</span></button>`;
      }).join("")}</div>`).join("");
      sh.body.onclick = (e) => {
        const b = e.target.closest(".ord-mi[data-mi]");
        if (!b) return;
        const m = flat[Number(b.dataset.mi)];
        if (m.sel) return;
        closePop();
        m.run();
      };
      opened(btn, sh);
      return sh;
    };
    // The browser's confirm box is replaced by a sheet: Keep, and the risky button in red.
    const confirmSheet = (btn, title, text, okLabel, okIcon, run) => {
      closePop();
      const sh = shell(null, "ord-msheet", title);
      sh.pop.setAttribute("role", "alertdialog");
      sh.pop.setAttribute("aria-label", title);
      sh.body.innerHTML = `<p class="ord-cq">${esc(text)}</p>
        <div class="ord-btns"><button type="button" class="ord-btn" data-cf="no">${esc(t("models.keep"))}</button>
          <button type="button" class="ord-btn red" data-cf="yes">${ic(okIcon)}${esc(okLabel)}</button></div>`;
      sh.body.onclick = (e) => {
        const b = e.target.closest("[data-cf]");
        if (!b) return;
        closePop();
        if (b.dataset.cf === "yes") run();
      };
      opened(btn, sh);
    };
    // A small form in a sheet. `fields`: [{ f, ph, secret, mode, value }]. `onSave(val)` returns nothing when done (the
    // sheet closes), an error text to show, or true to stay open quietly (it focused the box that needs filling).
    const formSheet = (btn, title, sub, fields, okLabel, onSave, note) => {
      closePop();
      const sh = shell(null, "ord-msheet", title, sub);
      sh.pop.setAttribute("role", "dialog");
      sh.pop.setAttribute("aria-label", title);
      sh.body.innerHTML = `<div class="ord-sform">${fields.map(x => `<input class="js-input" data-f="${x.f}"${x.secret ? " " + SECRET_ATTRS : ""}${x.mode ? ` inputmode="${x.mode}" spellcheck="false"` : ""} placeholder="${esc(x.ph)}" value="${esc(x.value || "")}">`).join("")}
        ${note ? `<div class="ord-offnote">${ic("info")}<span>${esc(note)}</span></div>` : ""}
        <div class="ord-sfmsg gcard-meta"></div>
        <div class="ord-btns"><button type="button" class="ord-btn" data-sf="cancel">${esc(t("common.cancel"))}</button>
          <button type="button" class="ord-btn pri" data-sf="save">${ic("check")}${esc(okLabel)}</button></div></div>`;
      const box = (f) => sh.body.querySelector(`[data-f="${f}"]`);
      const val = (f) => ((box(f) || {}).value || "").trim();
      sh.body.onclick = async (e) => {
        const b = e.target.closest("[data-sf]");
        if (!b) return;
        if (b.dataset.sf === "cancel") { closePop(); return; }
        b.disabled = true;
        const err = await onSave(val, box);
        if (err) {
          b.disabled = false;
          if (err !== true) sh.body.querySelector(".ord-sfmsg").innerHTML = WARN_ICON + " " + esc(err);
          return;
        }
        closePop();
      };
      opened(btn, sh);
      if (!phone()) { const f = sh.body.querySelector("input"); if (f) f.focus(); }
      return sh;
    };
    const need = (box, f) => { const x = box(f); if (x) x.focus(); return true; };

    // ---- the keys of an API card ----
    const addKeySheet = (btn, pid) => formSheet(btn, t("models.acct_add"), cardOf(pid).label, [
      { f: "label", ph: t("models.acct_label_ph") },
      { f: "key", ph: t("models.acct_key_ph"), secret: 1 },
    ], t("common.save"), (v, box) => {
      if (!v("key")) return need(box, "key");
      const l = items(pid);
      l.push({ label: v("label") || t("models.acct_n", { n: l.length + 1 }), enabled: true, key: v("key") });
      saveAcc(pid, l);
    }, t("models.acct_add_note"));
    el.querySelectorAll("[data-addkey]").forEach(b => b.onclick = () => (isGw(b.dataset.addkey)
      ? advSheet(b, null, b.dataset.addkey) : addKeySheet(b, b.dataset.addkey)));

    // ---- Muse: every change goes through /provider/muse/ ----
    const museInfo = () => cardOf("muse").muse || {};
    const musePost = (url, body) => postJson(url, body, 180000);
    const museAddSheet = (btn) => formSheet(btn, t("models.pacct_add"), "Muse", [
      { f: "label", ph: t("models.acname_ph") },
      { f: "cookie", ph: t("models.muse_cookie_ph"), secret: 1 },
    ], t("models.muse_connect_short"), async (v, box) => {
      if (!v("cookie")) return need(box, "cookie");
      const r = await musePost("/provider/muse/account", { op: "add", label: v("label"), cookie: v("cookie") });
      if (!r || !r.ok) return (r && r.error) || t("app.err_cap");
      setTimeout(c.again, 0);
      return r.warn || undefined;
    }, t("models.muse_add_note"));
    const museGwSheet = (btn) => formSheet(btn, t("models.muse_gw_t"), museInfo().base || "", [
      { f: "base", ph: t("models.muse_base_ph"), mode: "url", value: cardOf("muse").muse_base || "" },
      { f: "key", ph: t(museInfo().key_from === "page" ? "models.muse_key_keep" : "models.muse_key_ph"), secret: 1 },
      { f: "models", ph: t("models.muse_models_ph"), value: (cardOf("muse").muse_models || []).join(", ") },
    ], t("common.save"), async (v) => {
      const r = await musePost("/provider/muse/gateway", { base: v("base"), key: v("key"), models: v("models") });
      if (!r || !r.ok) return (r && r.error) || t("app.err_cap");
      forgetModelLists();
      try { await fetch("/provider/models?provider=muse&refresh=1"); } catch (e) {}
      setTimeout(c.again, 0);
    }, t("models.muse_gw_note"));
    const museCookieSheet = (btn, a) => formSheet(btn, t("models.muse_recookie"), a.label || "Muse", [
      { f: "cookie", ph: t("models.muse_cookie_ph"), secret: 1 },
    ], t("common.save"), async (v, box) => {
      if (!v("cookie")) return need(box, "cookie");
      const r = await musePost("/provider/muse/account", { op: "cookie", id: a.id, cookie: v("cookie") });
      if (!r || !r.ok) return (r && r.error) || t("app.err_cap");
      setTimeout(c.again, 0);
      return r.warn || undefined;
    });
    el.querySelectorAll("[data-museadd]").forEach(b => b.onclick = () => museAddSheet(b));
    el.querySelectorAll("[data-muse-menu]").forEach(b => b.onclick = () => {
      const list = museInfo().accounts || [];
      const a = list.find(x => x.id === b.dataset.museMenu) || { id: b.dataset.museMenu };
      const name = a.label || t("models.muse_acct_n");
      const act = async (body) => {
        const r = await musePost("/provider/muse/account", Object.assign({ id: a.id }, body));
        if ((!r || !r.ok) && window.JavisToast) window.JavisToast((r && r.error) || t("app.err_cap"));
        c.again();
      };
      menuSheet(b, name, [[
        { ic: a.enabled ? "pause" : "play", label: t(a.enabled ? "models.acct_disable" : "models.acct_enable"),
          sub: a.enabled ? t("models.muse_off_d") : "", run: () => act({ op: a.enabled ? "off" : "on" }) },
        { ic: "cookie", label: t("models.muse_recookie"), sub: a.error || t("models.muse_recookie_d"), run: () => museCookieSheet(b, a) },
      ], [
        { ic: "trash-2", label: t("models.acct_rm"), danger: true, run: () => confirmSheet(b, t("models.rm_t", { ten: name }),
          t(list.length > 1 ? "models.muse_rm_q" : "models.muse_rm_last_q", { ten: name }), t("models.acct_rm"), "trash-2",
          () => act({ op: "remove" })) },
      ]], a.error || "");
    });

    // ---- A gateway card (OpenAI Compatible or Claude Compatible): one gateway
    // = a name, an address, a key and (for a seller that lists none) model names. The server checks the address and
    // the key before it saves (/provider/<card>/connect). ----
    const advSheet = (btn, g, ADV) => formSheet(btn, t(g ? "models.adv_edit" : "models.acct_add"), g ? g.label : cardOf(ADV).label, [
      { f: "label", ph: t("models.adv_label_ph"), value: g ? g.label : "" },
      { f: "base", ph: t(GW_TEXT[ADV].base), mode: "url", value: g ? g.base : "" },
      { f: "key", ph: g && g.key ? t("models.key_change_ph", { duoi: g.key.slice(-4) }) : t(GW_TEXT[ADV].key), secret: 1 },
      { f: "models", ph: t("models.adv_models_ph"), value: g ? (g.models || []).join(", ") : "" },
    ], t(g ? "common.save" : "models.connect"), async (v, box) => {
      if (!/^https?:\/\//i.test(v("base"))) { box("base").focus(); return t("models.oc_need_base"); }
      if (!g && GW_TEXT[ADV].needKey && !v("key")) return need(box, "key");
      let r;
      try {
        r = await postJson("/provider/" + ADV + "/connect", { id: g ? g.id : "", add: !g, label: v("label"),
          base: v("base"), key: v("key"), models: v("models") }, 60000);
      } catch (e) { r = { ok: false, error: String(e) }; }
      if (!r || !r.ok) {
        if (r && r.need_models) box("models").focus();
        return (r && r.error) || t("app.err_cap");
      }
      forgetModelLists();
      setTimeout(c.again, 0);
    }, t(GW_TEXT[ADV].add));
    el.querySelectorAll('.ord-acct[data-dnd^="adv:"]').forEach(li => {
      const id = li.dataset.id, ADV = li.dataset.dnd.slice(4);
      const idx = () => items(ADV).findIndex(a => a.id === id);
      li.querySelector("[data-adv-menu]").onclick = (ev) => {
        const btn = ev.currentTarget, g = (c.accts[ADV] || []).find(x => x.id === id) || {};
        const i = idx(), n = items(ADV).length;
        const saveAdv = (list, removed) => save({ adv_keys: { provider: ADV, items: list, removed: removed || [] } });
        menuSheet(btn, g.label || id, [[
          { ic: g.enabled ? "pause" : "play", label: t(g.enabled ? "models.acct_disable" : "models.acct_enable"),
            sub: g.enabled ? t("models.acct_disable_d") : "", run: () => {
              const l = items(ADV);
              l[idx()].enabled = !l[idx()].enabled;
              saveAdv(l);
            } },
          { ic: "pencil", label: t("models.adv_edit"), sub: t("models.adv_edit_d"), run: () => advSheet(btn, g, ADV) },
          i > 0 && { ic: "arrow-up", label: t("models.move_up"), run: () => saveAdv(MO.move(items(ADV), idx(), idx() - 1)) },
          i < n - 1 && { ic: "arrow-down", label: t("models.move_down"), run: () => saveAdv(MO.move(items(ADV), idx(), idx() + 1)) },
        ], [
          { ic: "trash-2", label: t("models.acct_rm"), danger: true, run: () => confirmSheet(btn, t("models.rm_t", { ten: g.label }),
            t(n > 1 ? "models.acct_rm_q" : "models.acct_rm_last_q", { ten: g.label }), t("models.acct_rm"), "trash-2", () => {
              if (n > 1) { const l = items(ADV); l.splice(idx(), 1); saveAdv(l, [id]); }
              else disconnectCard(el, ADV, null, cardOf(ADV).label, true);
            }) },
        ]], g.host);
      };
    });
    el.querySelectorAll('.ord-acct[data-dnd^="acct:"]').forEach(li => {
      const pid = li.dataset.dnd.slice(5), id = li.dataset.id;
      const idx = () => items(pid).findIndex(a => a.id === id);
      li.querySelector("[data-acct-menu]").onclick = (ev) => {
        const btn = ev.currentTarget, a = items(pid)[idx()] || {}, i = idx(), n = items(pid).length;
        const name = a.label || t("models.acct_n", { n: i + 1 });
        menuSheet(btn, name, [[
          { ic: a.enabled ? "pause" : "play", label: t(a.enabled ? "models.acct_disable" : "models.acct_enable"),
            sub: a.enabled ? t("models.acct_disable_d") : "", run: () => {
              const l = items(pid);
              l[idx()].enabled = !l[idx()].enabled;
              saveAcc(pid, l);
            } },
          { ic: "pencil", label: t("models.acct_rename"), run: () => formSheet(btn, t("models.acct_rename"), name,
            [{ f: "label", ph: t("models.acct_label_ph"), value: a.label }], t("common.save"), (v, box) => {
              if (!v("label")) return need(box, "label");
              const l = items(pid);
              l[idx()].label = v("label");
              saveAcc(pid, l);
            }) },
          { ic: "key-round", label: t("models.acct_rekey"), sub: t("models.acct_rekey_d"), run: () => formSheet(btn,
            t("models.acct_rekey"), name, [{ f: "key", ph: t("models.acct_key_ph"), secret: 1 }], t("common.save"), (v, box) => {
              if (!v("key")) return need(box, "key");
              const l = items(pid);
              l[idx()].key = v("key");
              saveAcc(pid, l);
            }) },
          i > 0 && { ic: "arrow-up", label: t("models.move_up"), run: () => saveAcc(pid, MO.move(items(pid), idx(), idx() - 1)) },
          i < n - 1 && { ic: "arrow-down", label: t("models.move_down"), run: () => saveAcc(pid, MO.move(items(pid), idx(), idx() + 1)) },
        ], [
          { ic: "trash-2", label: t("models.acct_rm"), danger: true, run: () => confirmSheet(btn, t("models.rm_t", { ten: name }),
            t(n > 1 ? "models.acct_rm_q" : "models.acct_rm_last_q", { ten: name }), t("models.acct_rm"), "trash-2", () => {
              const l = items(pid);
              l.splice(idx(), 1);
              saveAcc(pid, l);
            }) },
        ]], cardOf(pid).label);
      };
    });

    // ---- the accounts of a plan card (0.353.0): order, on/off, sign in again, rename, remove, add ----
    // A new account needs its name before the sign-in starts (owner 07/11/2026: accounts must never read alike).
    const needLabel = (box) => {
      const inp = box.querySelector('[data-f="label"]');
      if (!inp || inp.value.trim()) return true;
      inp.classList.add("need");
      inp.placeholder = t("models.acname_need");
      inp.focus();
      return false;
    };
    // Rename one account of a plan card; account 1 too, which is the card's own sign-in.
    const renamePlan = (btn, pid, id, name, label) => formSheet(btn, t("models.acct_rename"), name,
      [{ f: "label", ph: t("models.pacct_label_ph"), value: label || "" }], t("common.save"), (v, box) => {
        if (!v("label")) return need(box, "label");
        const l = items(pid), x = l.find(a => a.id === id);
        if (x) x.label = v("label");
        saveAcc(pid, l);
      });
    async function planLogin(pid, box) {
      const msg = box.querySelector(".ord-addmsg"), step = box.querySelector(".ord-pstep");
      const go = box.querySelector("[data-pacct-go]");
      // Signed in: the sheet closes (without cancelling the finished sign-in) and the card draws the new account.
      const done = () => { delete box.dataset.acc; closePop(); c.again(); };
      if (!box.dataset.re && !needLabel(box)) return;
      go.disabled = true;
      msg.textContent = t("models.opening");
      let r;
      const tUpd = Date.now();
      for (;;) {
        try {
          r = await postJson("/plan-accounts/login-start", { provider: pid, account_id: box.dataset.re || "",
            label: box.querySelector('[data-f="label"]').value.trim() }, 60000);
        } catch (e) { r = { ok: false, error: String(e) }; }
        // 2026-11-30: an old Claude Code is updated in the background first; the sheet asks again every few seconds.
        if (!(r && r.updating) || !box.isConnected || Date.now() - tUpd > 8 * 60 * 1000) break;
        msg.textContent = r.error || t("models.opening");
        await new Promise((res) => setTimeout(res, 4000));
      }
      go.disabled = false;
      msg.textContent = "";
      if (!r || !r.ok) { msg.innerHTML = WARN_ICON + " " + esc((r && r.error) || t("app.err_cap")); return; }
      if (r.connected) { done(); return; }
      box.dataset.acc = r.account_id;
      go.hidden = true;
      step.innerHTML = `<div>${esc(t("models.pacct_open"))}</div>
        <div class="ord-plink"><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.url)}</a></div>`
        + (r.code ? `<div>${esc(t("models.pacct_code"))} <code class="ord-pcode">${esc(r.code)}</code></div>` : "")
        + (r.needs_code
          ? `<div class="prov-action" style="margin-top:0"><input class="js-input" data-f="code" autocomplete="off" placeholder="${esc(t("models.pacct_paste"))}">
              <button type="button" class="gcard-btn" data-pacct-code="1">${esc(t("models.pacct_confirm"))}</button></div>`
          : `<div class="gcard-meta">${ic("loader", { cls: "ic-spin" })} ${esc(t("models.pacct_wait"))}</div>`);
      if (r.needs_code) {
        const btn = step.querySelector("[data-pacct-code]");
        btn.onclick = async () => {
          const code = step.querySelector('[data-f="code"]').value.trim();
          if (!code) { step.querySelector('[data-f="code"]').focus(); return; }
          btn.disabled = true;
          let d;
          try { d = await postJson("/plan-accounts/login-code", { provider: pid, account_id: r.account_id, code: code }, 60000); }
          catch (e) { d = { ok: false, error: String(e) }; }
          btn.disabled = false;
          if (d && d.ok) { done(); return; }
          msg.innerHTML = WARN_ICON + " " + esc((d && d.error) || t("app.err_cap"));
        };
        // Claude (2026-11-22, `claude setup-token`): a browser on the machine running Javis finishes it without a
        // code, so the sheet also asks, like ChatGPT and Grok below.
        if (pid !== "anthropic-cli") return;
      }
      // ChatGPT and Grok finish on the web: ask every 3 seconds, for up to 15 minutes (the code's lifetime).
      const han = Date.now() + 15 * 60 * 1000;
      const tick = async () => {
        if (!box.isConnected || box.dataset.acc !== r.account_id) return;
        let d = null;
        try {
          d = await (await fetch("/plan-accounts/login-poll?provider=" + encodeURIComponent(pid)
            + "&account_id=" + encodeURIComponent(r.account_id))).json();
        } catch (e) {}
        if (d && d.connected) { done(); return; }
        if (d && d.ok === false && d.error) { msg.innerHTML = WARN_ICON + " " + esc(d.error); return; }
        if (Date.now() < han) setTimeout(tick, 3000);
        else msg.innerHTML = WARN_ICON + " " + esc(t("models.timeout_login"));
      };
      setTimeout(tick, 3000);
    }
    // Add (or sign in again) an account of a plan card, in a sheet. Closing it stops a sign-in that never finished.
    const planSheet = (btn, pid, reId, reLabel) => {
      if (pid === "antigravity-cli") return agySheet(btn, reId, reLabel);
      closePop();
      const sh = shell(null, "ord-msheet", t(reId ? "models.pacct_relogin" : "models.pacct_add"), cardOf(pid).label, logoOf(pid));
      sh.pop.setAttribute("role", "dialog");
      sh.body.innerHTML = `<div class="ord-addbox ord-sform" data-pacct-box="${esc(pid)}">
          <input class="js-input" data-f="label" placeholder="${esc(t("models.pacct_label_ph"))}" value="${esc(reLabel || "")}">
          <div class="ord-offnote">${ic("info")}<span>${esc(t("models.pacct_warn"))} ${esc(t("models.pacct_warn2"))}</span></div>
          <div class="ord-pstep"></div>
          <span class="gcard-meta ord-addmsg"></span>
          <div class="ord-btns"><button type="button" class="ord-btn" data-pacct-cancel="1">${esc(t("common.cancel"))}</button>
            <button type="button" class="ord-btn pri" data-pacct-go="${esc(pid)}">${ic("external-link")}${esc(t("models.pacct_get_link"))}</button></div>
        </div>`;
      const box = sh.body.querySelector(".ord-addbox");
      if (reId) box.dataset.re = reId;
      box.querySelector("[data-pacct-go]").onclick = () => planLogin(pid, box);
      box.querySelector("[data-pacct-cancel]").onclick = () => closePop();
      opened(btn, sh, null, () => {
        if (box.dataset.acc) postJson("/plan-accounts/login-cancel", { provider: pid, account_id: box.dataset.acc }).catch(() => {});
      });
      if (reId) planLogin(pid, box);
    };
    // An extra Google account for Antigravity (Linux only, plan_accounts). agy signs in on a keyboard screen, so the
    // sheet copies this account's sign-in command for Javis's Terminal page, then waits for its token file.
    const agySheet = (btn, reId, reLabel) => {
      const pid = "antigravity-cli";
      closePop();
      const sh = shell(null, "ord-msheet", t(reId ? "models.pacct_relogin" : "models.agy_acc_add"), cardOf(pid).label, logoOf(pid));
      sh.pop.setAttribute("role", "dialog");
      sh.body.innerHTML = `<div class="ord-addbox ord-sform" data-pacct-box="${pid}">
          <input class="js-input" data-f="label" placeholder="${esc(t("models.agy_acc_label_ph"))}" value="${esc(reLabel || "")}">
          <div class="ord-offnote">${ic("triangle-alert")}<span>${esc(t("models.agy_acc_warn"))}</span></div>
          <div class="ord-mgrp ord-steps">
            <div class="ord-mi"><span class="ord-mic">${ic("terminal")}</span><span class="ord-mt">${esc(t("models.agy_step1"))}<span class="ord-ms">${esc(t("models.agy_step1_d"))}</span></span></div>
            <div class="ord-mi"><span class="ord-mic">${ic("log-in")}</span><span class="ord-mt">${esc(t("models.agy_step2"))}<span class="ord-ms">${esc(t("models.agy_step2_d"))}</span></span></div>
            <div class="ord-mi"><span class="ord-mic">${ic("circle-check")}</span><span class="ord-mt">${esc(t("models.agy_step3"))}<span class="ord-ms">${esc(t("models.agy_step3_d"))}</span></span></div>
          </div>
          <div class="ord-pstep"></div>
          <div class="ord-offnote">${ic("info")}<span>${esc(t("models.agy_acc_note"))}</span></div>
          <span class="gcard-meta ord-addmsg"></span>
          <div class="ord-btns"><button type="button" class="ord-btn" data-pacct-cancel="1">${esc(t("common.cancel"))}</button>
            <button type="button" class="ord-btn pri" data-pacct-go="${pid}">${ic("terminal")}${esc(t("models.agy_open_term"))}</button></div>
        </div>`;
      const box = sh.body.querySelector(".ord-addbox");
      if (reId) box.dataset.re = reId;
      const msg = box.querySelector(".ord-addmsg"), step = box.querySelector(".ord-pstep");
      box.querySelector("[data-pacct-cancel]").onclick = () => closePop();
      box.querySelector("[data-pacct-go]").onclick = async (ev) => {
        const go = ev.currentTarget;
        if (!box.dataset.re && !needLabel(box)) return;
        go.disabled = true;
        let r;
        try {
          r = await postJson("/plan-accounts/login-start", { provider: pid, account_id: box.dataset.re || "",
            label: box.querySelector('[data-f="label"]').value.trim() }, 30000);
        } catch (e) { r = { ok: false, error: String(e) }; }
        go.disabled = false;
        if (!r || !r.ok || !r.terminal) { msg.innerHTML = WARN_ICON + " " + esc((r && r.error) || t("app.err_cap")); return; }
        box.dataset.acc = r.account_id;
        let copied = false;
        try { await navigator.clipboard.writeText(r.terminal); copied = true; } catch (e) {}
        step.innerHTML = `<div>${esc(t(copied ? "models.agy_copied" : "models.agy_copy_this"))}</div><code class="ord-cmd">${esc(r.terminal)}</code>`;
        go.hidden = true;
        // Wait for the account's token file for up to 15 minutes, also while the owner is on the Terminal page.
        const job = { live: true };
        const han = Date.now() + 15 * 60 * 1000;
        const tick = async () => {
          if (!job.live) return;
          let d = null;
          try {
            d = await (await fetch("/plan-accounts/login-poll?provider=" + pid + "&account_id=" + encodeURIComponent(r.account_id))).json();
          } catch (e) {}
          if (d && d.connected) {
            job.live = false;
            delete box.dataset.acc;
            if (box.isConnected) closePop();
            if (el.isConnected) c.again();
            return;
          }
          if (Date.now() < han) setTimeout(tick, 3000);
          else { job.live = false; if (box.isConnected) msg.innerHTML = WARN_ICON + " " + esc(t("models.timeout_login")); }
        };
        setTimeout(tick, 3000);
        box._job = job;
        // Going to the Terminal page closes the sheet but keeps the sign-in waiting; back on this page the new account
        // shows once agy has written its token.
        step.insertAdjacentHTML("beforeend", `<button type="button" class="ord-btn pri" data-open-term="1">${ic("terminal")}${esc(t("models.agy_open_term"))}</button>`);
        step.querySelector("[data-open-term]").onclick = () => {
          delete box.dataset.acc;   // closing must not cancel the sign-in now
          closePop();
          try { window.JavisNav.go("terminal"); } catch (e) {}
        };
      };
      opened(btn, sh, null, () => {
        if (!box.dataset.acc) return;
        if (box._job) box._job.live = false;
        postJson("/plan-accounts/login-cancel", { provider: pid, account_id: box.dataset.acc }).catch(() => {});
      });
    };
    el.querySelectorAll("[data-addacc]").forEach(b => b.onclick = () => planSheet(b, b.dataset.addacc));
    el.querySelectorAll('.ord-acct[data-dnd^="pacct:"]').forEach(li => {
      const pid = li.dataset.dnd.slice(6), id = li.dataset.id;
      const idx = () => items(pid).findIndex(a => a.id === id);
      li.querySelector("[data-acct-menu]").onclick = (ev) => {
        const btn = ev.currentTarget, a = (c.accts[pid] || []).find(x => x.id === id) || {};
        const i0 = idx(), n = items(pid).length;
        const name = a.label || (a.main ? t("models.pacct_main") : t("models.pacct_n", { n: i0 + 1 }));
        const rows = [{ ic: a.enabled ? "pause" : "play", label: t(a.enabled ? "models.acct_disable" : "models.acct_enable"),
          sub: a.enabled ? t("models.acct_disable_d") : "", run: () => {
            const l = items(pid);
            l[idx()].enabled = !l[idx()].enabled;
            saveAcc(pid, l);
          } }];
        // Account 1 is the machine's own sign-in: it can be turned off here, not removed or signed in again.
        rows.push({ ic: "pencil", label: t("models.acct_rename"), run: () => renamePlan(btn, pid, id, name, a.label) });
        if (!a.main) rows.push({ ic: "log-in", label: t("models.pacct_relogin"), run: () => planSheet(btn, pid, id, a.label || "") });
        if (i0 > 0) rows.push({ ic: "arrow-up", label: t("models.move_up"), run: () => saveAcc(pid, MO.move(items(pid), idx(), idx() - 1)) });
        if (i0 < n - 1) rows.push({ ic: "arrow-down", label: t("models.move_down"), run: () => saveAcc(pid, MO.move(items(pid), idx(), idx() + 1)) });
        menuSheet(btn, name, [rows, a.main ? [] : [{ ic: "trash-2", label: t("models.acct_rm"), danger: true, run: () =>
          confirmSheet(btn, t("models.rm_t", { ten: name }), t("models.pacct_rm_q", { ten: name }), t("models.acct_rm"), "trash-2", () => {
            const l = items(pid), i = idx();
            const gone = l.splice(i, 1)[0];
            saveAcc(pid, l, [gone.id]);
          }) }]], cardOf(pid).label);
      };
    });

    // ---- "Connect another provider": one tap unfolds every provider not signed in yet, right under the button, and
    // a second tap folds them (owner 07/11/2026: "no popup there, a click should just open all the connections"). ----
    const more = el.querySelector("#ordMore");
    const showOff = (open) => {
      const box = el.querySelector("#ordOff");
      if (!box) return null;
      box.hidden = !open;
      el._ordUi.showOff = open;
      el._ordUi.set = true;
      if (more) more.setAttribute("aria-expanded", String(open));
      return box;
    };
    if (more) more.onclick = () => {
      const box = showOff(el.querySelector("#ordOff").hidden);
      if (box && !box.hidden) more.scrollIntoView({ block: "start", behavior: "smooth" });
    };

    el.querySelectorAll("[data-ordpop]").forEach(btn => btn.onclick = () => {
      const was = !!openPop && openPop.btn === btn;
      closePop();
      if (was) return;
      const wrap = btn.closest(".ord-chips"), pid = wrap.dataset.p, isBg = pid === "__bg";
      const cur = isBg ? c.bgCfg : c.prof(pid);
      const curProv = isBg ? c.bgCfg.provider : pid;
      if (btn.dataset.ordpop === "eff") {
        const S = window.JavisEffortSlider;
        const label = isBg ? t("models.h_aux") : ((c.connList.find(p => p.id === pid) || {}).label || pid);
        const sh = shell(wrap, "eff-pop", t("models.eff_title"), label);
        sh.pop.setAttribute("role", "dialog");
        sh.pop.setAttribute("aria-label", t("eff.head"));
        const locked = S.isLocked(curProv, cur.model);
        let tm = 0;
        // Fast mode: the composer's bolt (owner 05/11/2026: "the bolt is missing"). One setting for the whole app; it
        // is greyed out on a model without Fast mode, same rule as the composer (JavisModelBar.fastNote).
        const fn = (window.JavisModelBar && window.JavisModelBar.fastNote) ? window.JavisModelBar.fastNote(curProv, cur.model)
          : { supported: false, note: "fast.none" };
        const slider = S.mount(sh.body, { value: cur.reasoning, locked: locked, lockedValue: locked ? S.lockedLevel(cur.model) : "",
          fast: { supported: fn.supported, on: c.fast, title: () => "Fast mode\n" + t(fn.note), onToggle: async (on) => {
            c.fast = on;
            el.querySelectorAll(".ord-echip .ord-fast").forEach(x => { x.hidden = !(on && x.dataset.ok === "1"); });
            await saveSetting("model", { fast: on });
            window.dispatchEvent(new CustomEvent("javis:fast-changed", { detail: { on: on } }));
          } },
          onChange: (v) => {
            cur.reasoning = v;
            btn.querySelector(".ord-etxt").textContent = c.effName(v);
            clearTimeout(tm);
            tm = setTimeout(() => saveSetting("model", isBg ? { auxiliary: { reasoning: v } }
              : { profile: { provider: pid, reasoning: v } }), 300);
          } });
        opened(btn, sh, slider);
        if (slider.focus && !phone()) slider.focus();
        return;
      }
      // One card's own models: "Default" (the provider picks) first, then the model in use, then the rest A-Z, so a
      // long catalog (Groq lists dozens of odd ids) never buries the one row people look for.
      const label = (c.connList.find(p => p.id === pid) || {}).label || pid;
      const sh = shell(wrap, "mb-pop", label);
      const pop = sh.pop;
      pop.setAttribute("role", "listbox");
      sh.body.innerHTML = `<input class="mb-search" type="search" enterkeyhint="search" placeholder="${esc(t("mpick.search_ph"))}">`
        + `<div class="ord-mlist"></div>`;
      const ML = window.JavisModelList;
      // Every open asks the server again (2026-11-23, owner's report "the Models page shows only 3 GPT models"). It
      // used to open on `peek` and ask only when nothing was in hand, so a list kept from earlier stayed for good: 3
      // models of a switched-off account while the account in use had 10. What is in hand is drawn at once, with a
      // "loading" line under it, and the fresh list replaces it when it comes.
      let ids = ML ? ML.peek(pid) : [], q = "", loading = !!ML;
      const row = (id) => {
        const on = id === (cur.model || "");
        return `<div class="mb-item${on ? " cur" : ""}" role="option" tabindex="0" aria-selected="${on}" data-m="${esc(id)}"><span class="tick">${on ? ic("check", { cls: "ic-ok" }) : ""}</span><span class="ord-mname">${esc(id || defName(pid))}</span></div>`;
      };
      const wait = `<div class="mb-empty pg-loading">${esc(t("mpick.loading"))}</div>`;
      const draw = () => {
        const box = sh.body.querySelector(".ord-mlist");
        if (ids == null) { box.innerHTML = wait; return; }
        const f = q.trim().toLowerCase();
        const hit = (id) => !f || (id || defName(pid)).toLowerCase().includes(f);
        const now = cur.model || "";
        const rest = ids.filter(id => id && id !== now).sort((a, b) => a.localeCompare(b));
        const top = [""].concat(now ? [now] : []).filter(hit);
        const all = rest.filter(hit);
        box.innerHTML = (!top.length && !all.length ? `<div class="mb-empty">${esc(t("mpick.no_match"))}</div>`
          : top.map(row).join("") + (all.length ? `<div class="mb-prov ord-msec"><span>${esc(t("models.sheet_all"))}</span></div>`
            + all.slice(0, 200).map(row).join("") : ""))
          + (loading ? wait : "");   // last, so the rows above never jump when the fresh list lands
      };
      draw();
      opened(btn, sh);
      if (ML) ML.refresh(pid).then(x => {
        loading = false;
        // An empty answer does not wipe a list already in hand (the server or the network failed this once).
        if ((x && x.length) || ids == null) ids = x || [];
        if (openPop && openPop.el === pop) draw();
      });
      const inp = sh.body.querySelector(".mb-search");
      inp.oninput = () => { q = inp.value; draw(); };
      sh.body.onclick = (e) => {
        const it = e.target.closest(".mb-item[data-m]");
        if (!it) return;
        const mid = it.dataset.m;
        closePop();
        btn.querySelector(".ord-mtxt").textContent = mid || defName(pid);
        save({ profile: { provider: pid, model: mid } });
      };
      sh.body.onkeydown = (e) => { if (e.key === "Enter" && e.target.classList.contains("mb-item")) e.target.click(); };
      // A computer types at once; a phone keeps the keyboard down until the search box is tapped.
      if (!phone()) inp.focus();
    });

    // Background model: the composer-style list in a pull-up sheet on every screen (05/11/2026; the two-column picker only
    // when that list did not load). Both list signed-in providers only (spec 2.4.4).
    const auxChg = el.querySelector("#auxChange");
    if (auxChg) auxChg.onclick = () => {
      if (!window.JavisModelList) {
        closePop();
        openModelPicker(c.connList, { provider: c.bgCfg.provider, model: c.bgCfg.model }, c.again, {
          title: t("models.aux_title"),
          note: t("models.aux_note2"),
          save: (prov, mod) => saveSetting("model", { auxiliary: { provider: prov, model: mod } }),
        });
        return;
      }
      const was = !!openPop && openPop.btn === auxChg;
      closePop();
      if (was) return;
      const sh = shell(auxChg.closest(".ord-chips"), "mb-pop ord-bgpop", t("models.h_aux"));
      const pop = sh.pop;
      pop.setAttribute("role", "listbox");
      pop.setAttribute("aria-label", t("models.h_aux"));
      opened(auxChg, sh);
      const st = { expanded: c.bgCfg.provider, filter: "" };
      const draw = async () => {
        const o = { providers: c.connList, connectedOnly: true, expanded: st.expanded, filter: st.filter, noWait: true,
                    selected: c.bgCfg.auto ? { provider: "", model: "" } : { provider: c.bgCfg.provider, model: c.bgCfg.model },
                    searchId: "ordBgSearch" };
        const html = await window.JavisModelList.render(o);
        if (!openPop || openPop.el !== pop) return;
        const typing = document.activeElement && document.activeElement.id === "ordBgSearch";
        // First row: back to Automatic. Picking any model below is a choice by hand, which Javis then never replaces.
        const autoRow = `<div class="mb-item ${c.bgCfg.auto ? "cur" : ""}" data-bgauto="1" role="option"><span class="tick">`
          + `${c.bgCfg.auto ? ic("check", { cls: "ic-ok" }) : ""}</span><span>${esc(t("models.bg_auto_pick"))}</span></div>`;
        sh.body.innerHTML = autoRow + html;
        const inp = sh.body.querySelector("#ordBgSearch");
        if (inp) {
          inp.oninput = () => { st.filter = inp.value; draw(); };
          if (typing) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
        }
        if (o.cho.length) Promise.all(o.cho).then(() => { if (openPop && openPop.el === pop) draw(); });
      };
      sh.body.onclick = (e) => {
        if (e.target.closest("[data-goto]")) { closePop(); return; }   // "fix it on the Models page": this IS that page
        if (e.target.closest("[data-bgauto]")) { closePop(); save({ auxiliary: { auto: true } }); return; }
        const it = e.target.closest(".mb-item[data-model]");
        if (it) { closePop(); save({ auxiliary: { provider: it.dataset.prov, model: it.dataset.model } }); return; }
        const h = e.target.closest(".mb-prov[data-prov]");
        if (h && h.dataset.prov) { st.expanded = st.expanded === h.dataset.prov ? "" : h.dataset.prov; draw(); }
      };
      draw();
    };

    // ---- "Use again now" on a card the router skips for a quota refusal ----
    const retry = async (pid) => {
      const fd = new FormData();
      fd.append("provider", pid);
      try { await fetch("/routing/retry", { method: "POST", body: fd }); } catch (e) {}
      c.again();
    };
    el.querySelectorAll("[data-retry]").forEach(b => b.onclick = () => { b.disabled = true; retry(b.dataset.retry); });

    // ---- background work runs on this card (owner 05/11/2026: "the card should say which one does background work") --
    const setBg = (pid) => save({ auxiliary: { provider: pid, model: c.prof(pid).model || "" } });
    el.querySelectorAll("[data-setbg]").forEach(b => b.onclick = () => { b.disabled = true; setBg(b.dataset.setbg); });
    el.querySelectorAll("[data-cccheck]").forEach(b => b.onclick = () => refreshClaudeCard(el, true));

    // ---- Disconnect asks in a sheet first; each provider then leaves its own way (disconnectCard) ----
    const discSheet = (btn, pid) => {
      const p = cardOf(pid);
      const q = pid === "anthropic-cli" ? t("models.cc_logout_confirm")
        : t(pid === "antigravity-cli" ? "models.agy_disc_q" : "models.disc_q", { ten: p.label });
      confirmSheet(btn, t("models.disc_t", { ten: p.label }), q, t("models.disconnect"), "log-out",
        () => disconnectCard(el, pid, btn, p.label, true));
    };
    el.querySelectorAll("[data-disccard]").forEach(b => b.onclick = () => discSheet(b, b.dataset.disccard));

    // ---- a card's ⋯: every action of the card in one pull-up sheet, grouped as in the approved design ----
    el.querySelectorAll("[data-cmenu]").forEach(b => b.onclick = () => {
      const pid = b.dataset.cmenu, p = cardOf(pid);
      const i = c.order.indexOf(pid), n = c.order.length;
      const card = b.closest(".prov-card");
      const q = (sel) => card && card.querySelector(sel);
      const chip = (k) => () => { const x = q(`.ord-chips[data-p="${pid}"] [data-ordpop="${k}"]`); if (x) x.click(); };
      const pr = c.prof(pid);
      const check = q("[data-agycheck], [data-grokcheck]");
      const until = c.limited[pid] ? new Date(c.limited[pid] * 1000).toLocaleString([], { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" }) : "";
      menuSheet(b, p.label, [
        [{ ic: "cpu", label: t("models.change_model").replace(/\s*▾$/, ""), sub: pr.model || defName(pid), run: chip("model") },
         { ic: "gauge", label: t("models.eff_title"), sub: c.effName(pr.reasoning), run: chip("eff") }],
        [c.limited[pid] && { ic: "rotate-cw", label: t("models.retry_now"), sub: t("models.retry_now_d", { gio: until }), tone: "warn", run: () => retry(pid) }],
        [c.bgCfg.provider === pid
          ? { ic: "workflow", label: t("models.bg_running"), sub: t("models.bg_d"), tone: "bgsel", sel: true }
          : { ic: "workflow", label: t("models.use_bg"), sub: t("models.bg_d"), run: () => setBg(pid) }],
        [i > 0 && { ic: "star", label: t("models.make_main"), sub: t("models.make_main_d"), tone: "acc", run: () => save({ order: MO.move(c.order, i, 0) }) },
         i > 1 && { ic: "arrow-up", label: t("models.move_up"), run: () => save({ order: MO.move(c.order, i, i - 1) }) },
         i >= 0 && i < n - 1 && { ic: "arrow-down", label: t("models.move_down"), run: () => save({ order: MO.move(c.order, i, i + 1) }) }],
        [q("[data-addkey]") && { ic: "key-round", label: t("models.acct_add"), sub: t("models.acct_add_d"), run: () => (isGw(pid) ? advSheet(b, null, pid) : addKeySheet(b, pid)) },
         q("[data-museadd]") && { ic: "user-plus", label: t("models.pacct_add"), sub: t("models.muse_add_note"), run: () => museAddSheet(b) },
         pid === "muse" && { ic: "plug-zap", label: t("models.muse_gw_t"), sub: museInfo().base || "", run: () => museGwSheet(b) },
         q("[data-addacc]") && { ic: "user-plus", label: t("models.pacct_add"), sub: t("models.pacct_add_d"), run: () => planSheet(b, pid) },
         // A plan card with one account has no list to rename it from: its name is edited here.
         PLAN_CLI.indexOf(pid) >= 0 && (c.accts[pid] || []).length < 2 && !(pid === "anthropic-cli" && p.auth_mode === "api_key")
           && { ic: "pencil", label: t("models.acname_edit"), sub: ACCT_NAMES[pid] || t("models.acname_none"),
                run: () => renamePlan(b, pid, "main", p.label, ACCT_NAMES[pid]) },
         pid === "anthropic-cli" ? { ic: "refresh-cw", label: t("qs.recheck"), sub: t("models.check_d"), run: () => refreshClaudeCard(el, true) }
           : check && { ic: "refresh-cw", label: t("qs.recheck"), sub: t("models.check_d"), run: () => check.click() }],
        // Claude Code on an API key: the key is chosen with the card's own switch, there is no plan login to drop.
        [!(pid === "anthropic-cli" && p.auth_mode === "api_key") && { ic: "log-out", label: t("models.disconnect_full"), sub: t("models.disc_d"),
          danger: true, run: () => discSheet(b, pid) }],
      ], i === 0 ? "MAIN · " + c.kindTag(p) : t("models.ord_backup", { n: i }) + " · " + c.kindTag(p), logoOf(pid));
    });
  }

  // One Disconnect for every card (owner 05/11/2026: "check that every model card can be disconnected"). Each
  // provider keeps its own way out: a plan logs out, an API card forgets its keys, a home Ollama forgets its address,
  // Antigravity runs its own sign-out when it has one and is switched off in Javis either way. The card then leaves
  // the usage order and the next card becomes MAIN.
  const DISC_URL = { "anthropic-cli": "/claude/logout", "openai-oauth": "/oauth/openai/disconnect",
                     "grok-cli": "/grok/logout", "antigravity-cli": "/antigravity/logout" };
  // `sure`: the Models page already asked in its own sheet.
  async function disconnectCard(el, pid, btn, label, sure) {
    const q = pid === "anthropic-cli" ? t("models.cc_logout_confirm")
      : t(pid === "antigravity-cli" ? "models.agy_disc_q" : "models.disc_q", { ten: label || pid });
    if (!sure && !window.confirm(q)) return;
    if (btn) { btn.disabled = true; btn.textContent = t("models.disconnecting"); }
    try {
      if (DISC_URL[pid]) await fetch(DISC_URL[pid], { method: "POST" });
      else if (pid === "ollama-local") {
        const fd = new FormData();
        fd.append("endpoint", "");
        await fetch("/ollama-local/endpoint", { method: "POST", body: fd });
      } else await saveSetting("model", { clear_key: pid });
    } catch (e) {}
    _daHoiModel.delete(pid);
    if (el.isConnected) renderModelsCloudTab(el);
  }

  async function refreshClaudeCard(el, ep) {
    const st = el.querySelector("#cliStatus"), act = el.querySelector("#cliAction");
    if (!st || !act) { el._cliRedrawn = false; return; }
    let d;
    try { d = await (await fetch("/claude/status" + (ep ? "?refresh=1" : ""))).json(); }
    catch (e) { el._cliRedrawn = false; st.textContent = t("models.cant_check"); return; }
    veCapNhatClaude(el, d);
    // The install box is drawn with the card from the provider list. A check made later can
    // disagree (installed or removed meanwhile), so redraw the tab once; the flag stops a loop
    // when the two sources keep disagreeing.
    const hasBox = !!el.querySelector("#cliWarn-claude");
    if (hasBox !== !!d.cli_missing && !el._cliRedrawn) {
      el._cliRedrawn = true;
      renderModelsCloudTab(el);
      return;
    }
    el._cliRedrawn = false;
    if (d.cli_missing) {
      // Nothing to sign in to yet: the box above says how to install, so the card offers only
      // Check again. A login button here could only fail with the same message again.
      st.className = "prov-status";
      st.textContent = t("models.st_no_cli", { ten: "Claude Code" });
      act.innerHTML = `<div class="prov-action">
          <button class="gcard-btn ghost" id="cliRecheck">${esc(t("models.recheck"))}</button></div>`;
      el.querySelector("#cliRecheck").onclick = () => refreshClaudeCard(el, true);
      return;
    }
    const inOrd = !!(act.closest && act.closest(".ord-card"));
    const box = (mode) => {
      act.innerHTML = `<div class="prov-tok" id="cliTok">${claudeTokenBox(d, mode, inOrd)}</div>`;
      bindClaudeToken(el, d, mode);
    };
    // A machine still on an Anthropic API key here (before 22/11/2026): its choice above says what runs.
    if (d.auth_mode === "api_key") {
      st.className = "prov-status" + (d.connected ? " on" : "");
      st.textContent = d.connected ? t("models.st_connected") + " · " + t("models.auth_key") : t("models.st_no_login");
      act.innerHTML = "";
      return;
    }
    if (d.auth_mode === "token" && d.auth_token && d.auth_token.set) {
      st.className = "prov-status" + (d.auth_token.expired ? "" : " on");
      // 2026-12-02 (customer report): while the claude.ai sign-in runs (token as backup) the line names its e-mail and
      // plan, as the plain sign-in does. It used to show nothing, so a sign-in on another account than the token's
      // went unseen.
      st.textContent = d.auth_token.expired ? t("models.tok_expired") : t("models.st_connected")
        + acctLine("anthropic-cli", d.auth_runs_on === "login" ? [d.email, d.plan] : []);
      box("saved");
      return;
    }
    // KHÔNG hỏi được KHÁC hẳn "chưa đăng nhập", và trước bản này hai thứ đó vẽ y như nhau: một
    // lần hết giờ (hay gặp lúc đổi Main Model, khi trang cùng lúc gọi mấy tiến trình con) là
    // thẻ bày ra nút Đăng nhập, người dùng tưởng mất tài khoản rồi đi nối lại - trong khi
    // chẳng có gì mất cả (chủ repo báo 2026-08-13). Chưa biết thì nói là chưa biết.
    if (!d.connected && d.unknown) {
      st.className = "prov-status";
      st.textContent = t("models.st_unknown");
      box("gate");
      act.insertAdjacentHTML("beforeend", `<div class="prov-steps">
          ${esc(t("models.cli_unk1"))} <b>${esc(t("models.cli_unk2"))}</b>
          ${esc(t("models.cli_unk3"))}
        </div>`);
      return;
    }
    if (d.connected) {
      // On the CLI's own sign-in with no token behind it: one button adds the token.
      st.className = "prov-status on";
      st.textContent = t("models.st_connected") + acctLine("anthropic-cli", [d.email, d.plan])
        + (d.stale ? " · " + t("models.st_stale") : "");
      box("switch");
      return;
    }
    // The status line stays short; a CLI error (it can run to several sentences) goes in the
    // message line under the buttons, where it has the full width of the card.
    st.className = "prov-status";
    st.textContent = t("models.st_no_login");
    box("gate");
  }

  // Version, daily-update switch, Update button: an old `claude` lists no new models (claude_update.py).
  function veCapNhatClaude(el, d) {
    const box = el.querySelector("#cliUpd");
    if (!box) return;
    el._ccDraw = () => veCapNhatClaude(el, d);
    // No CLI here: nothing to version or update (the last update's record outlives an uninstall).
    box.style.display = d.cli_missing ? "none" : "";
    if (d.cli_missing) { box.innerHTML = ""; return; }
    // Docker: the explanation folds into (i) next to the product name (0.214.0).
    if (d.cap_nhat_docker) { box.innerHTML = `<div>Claude Code${infoBtn()}</div>${infoBody(esc(t("models.cc_upd_docker")))}`; return; }
    const cn = d.cap_nhat || {};
    // JAVIS_CLAUDE_AUTO_UPDATE=0 on the server: the switch shows off and locked.
    const envOff = !!d.auto_update_env_off, autoOn = d.auto_update !== false && !envOff;
    const parts = [];
    const ver = ((el._cliUpd || {}).claude || {}).installed || cn.sau;
    if (ver) parts.push(t("models.cc_upd_ver", { v: ver }));
    if (cn.ts) parts.push(t("models.cc_upd_last", { luc: new Date(cn.ts * 1000).toLocaleString(LOC(), { dateStyle: "short", timeStyle: "short" }) }));
    // The Claude Agent SDK package follows the same switch (server/sdk_update.py). The running server keeps the
    // version it started with, so a newer one on disk is announced as waiting for a restart.
    const sdk = d.sdk || {};
    const sdkRun = sdk.loaded || sdk.installed;
    if (sdkRun) parts.push(t("models.cc_sdk_ver", { v: sdkRun }));
    const sdkWait = sdk.restart_needed && sdk.installed ? `<div>${esc(t("models.cc_sdk_restart", { v: sdk.installed }))}</div>` : "";
    box.innerHTML = `${parts.length ? `<div>${esc(parts.join(" · "))}</div>` : ""}${sdkWait}
      <div class="cc-auto-row" style="display:flex;align-items:center;gap:10px;margin-top:8px;font-size:16px">
        <label for="cliAutoUpd" style="flex:1;cursor:pointer">${esc(t("models.cc_auto_label"))}${infoBtn()}</label>
        <label class="toggle"><input type="checkbox" id="cliAutoUpd"${autoOn ? " checked" : ""}${envOff ? " disabled" : ""}><span></span></label>
      </div>
      ${infoBody(esc(t("models.cc_auto_info")))}
      ${envOff ? `<div>${esc(t("models.cc_auto_env_off"))}</div>` : ""}
      <div class="prov-action">
        <button class="gcard-btn ghost" id="cliUpdBtn">${esc(t("models.cc_upd_btn"))}</button>
      </div>
      <div id="cliUpdMsg" class="prov-msg"></div>`;
    if (globalThis.JavisCliUpdates) JavisCliUpdates.claude(el, box, cn);
    const btn = box.querySelector("#cliUpdBtn"), msg = box.querySelector("#cliUpdMsg");
    const sw = box.querySelector("#cliAutoUpd");
    if (sw) sw.onchange = async () => {
      const want = !!sw.checked;
      sw.disabled = true;
      const r = await saveSetting("model", { claude_auto_update: want });
      sw.disabled = false;
      if (!r || r.ok === false) {
        sw.checked = !want;   // not saved: put the switch back so it shows the real state
        msg.innerHTML = Icons.warn(t("models.cc_auto_save_fail"));
        return;
      }
      msg.textContent = t(want ? "models.cc_auto_on_done" : "models.cc_auto_off_done");
    };
    btn.onclick = async () => {
      btn.disabled = true;
      msg.textContent = t("models.cc_upd_running");
      let r;
      try { r = await (await fetch("/claude/update", { method: "POST" })).json(); }
      catch (e) { btn.disabled = false; msg.textContent = t("common.net_err"); return; }
      btn.disabled = false;
      // The same press also looked for a newer Agent SDK: say so after the Claude Code result, whatever that was.
      const sk = r.sdk || {};
      const sdkNote = sk.changed ? " " + t("models.cc_sdk_done", { truoc: sk.from || "?", sau: sk.to || "" })
        : (sk.ok === false && !sk.docker && sk.error ? " " + t("models.cc_sdk_fail") + " " + sk.error : "");
      if (!r.ok) { msg.innerHTML = Icons.warn(t("models.cc_upd_fail") + " " + (r.error || "") + sdkNote); return; }
      if (!r.doi) { msg.textContent = t("models.cc_upd_same", { v: r.sau || "" }) + sdkNote; return; }
      const moi = (r.model_moi || []).join(", ");
      msg.innerHTML = CHECK_ICON + " " + esc(t("models.cc_upd_done", { truoc: r.truoc || "?", sau: r.sau })
        + (moi ? " " + t("models.cc_upd_new", { ds: moi }) : "") + sdkNote);
    };
  }

  // ---- Long-lived Claude token (2026-11-22): `claude setup-token` run by Javis, or a token pasted ----
  // `mode`: "gate" (not connected), "saved" (a token saved), "switch" (signed in, no token). `d`: /claude/status.
  // `inOrd`: the card sits in the usage order, whose own row already has Disconnect.
  function claudeTokenBox(d, mode, inOrd) {
    const tk = d.auth_token || {};
    const auto = d.auth_token_auto !== false;
    // 2026-11-28: full sign-in first, the token as its backup (server: claude_auth.login_then_token)
    const first = d.auth_login_first === true;
    // 2026-11-30: where `setup-token` cannot run from here (Windows), Connect Claude is the full sign-in and the token
    // is made in a terminal on this machine, then pasted.
    const help = infoBody(`${esc(t(!auto ? (mode === "gate" ? "models.tok_info_manual" : "models.tok_info_manual_on")
      : mode === "switch" ? (first ? "models.tok_backup_info" : "models.tok_switch_info")
      : first && mode === "gate" ? "models.tok_first_info" : "models.tok_info"))}
      <div class="prov-cmd"><code>claude setup-token</code></div>
      <div>${esc(t("models.tok_info_plan"))}</div>`);
    const paste = `<div class="prov-action prov-code" id="cliTokPaste" hidden>
        <input class="js-input" id="cliTokIn" ${SECRET_ATTRS} placeholder="${esc(t("models.tok_ph"))}"
          autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="done">
        <button class="gcard-btn ghost" type="button" data-tok-save="1">${esc(t("models.tok_save"))}</button>
      </div>`;
    const disc = inOrd ? "" : `<button class="gcard-btn ghost danger" type="button" id="cliLogout">${esc(t("models.disconnect"))}</button>`;
    const pasteBtn = `<button class="gcard-btn ghost" type="button" data-tok-paste="1">${esc(t("models.tok_paste"))}</button>`;
    if (mode === "saved") {
      // Anthropic ends each token after a year and only a new sign-in makes another, so the card shows the date (owner
      // 22/11/2026: "since it is the rule, keep showing the date"), turns amber in the last two weeks, and the bell
      // reminds a week before.
      const day = tk.expires_at ? new Date(tk.expires_at * 1000).toLocaleDateString(LOC(), { dateStyle: "medium" }) : "";
      const warn = !!tk.expires_at && (tk.expired || (tk.days_left || 0) <= 14);
      const when = !tk.expires_at ? "" : tk.expired ? t("models.tok_expired")
        : t("models.tok_until", { ngay: day, n: Math.max(0, tk.days_left || 0) });
      // 2026-11-26: only the full sign-in carries claude.ai connectors; with one it runs, the token is its backup.
      const conn = d.auth_connectors === true;
      const connRow = d.auth_connectors === undefined ? "" : `<div class="prov-tok-row${conn ? "" : " warn"}">${ic(conn ? "plug" : "unplug")}
          <span>${esc(t(conn ? "models.conn_on" : "models.conn_off"))}</span></div>`;
      // Which claude.ai account the turns run on, and a way to change it: a new token only replaces the backup, the
      // sign-in keeps running (customer report 2026-12-02, Pro sign-in in front of a Max token).
      const who = conn ? [d.email, d.plan].filter(Boolean).join(" · ") : "";
      const whoRow = who ? `<div class="prov-tok-row">${ic("user")}<span>${esc(t("models.conn_who", { who }))}</span></div>` : "";
      return `<div class="prov-tok-row${warn ? " warn" : ""}">${ic(warn ? "triangle-alert" : "key-round")}
          <span>${esc(t("models.tok_saved", { tail: tk.tail || "" }))}${when ? " · " + esc(when) : ""}</span>${infoBtn()}</div>
        ${connRow}
        ${whoRow}
        ${help}
        <div class="prov-action">
          ${conn || d.auth_connectors === undefined ? "" : `<button class="gcard-btn" type="button" data-conn-login="1">${esc(t("models.conn_btn"))}</button>`}
          ${conn ? `<button class="gcard-btn ghost" type="button" data-conn-switch="1">${esc(t("models.conn_switch"))}</button>` : ""}
          ${auto ? `<button class="gcard-btn${warn ? "" : " ghost"}" type="button" data-tok-get="1">${esc(t("models.tok_new"))}</button>` : ""}
          ${pasteBtn}${disc}
        </div>
        ${paste}
        <div id="cliTokMsg" class="prov-msg"></div>`;
    }
    if (mode === "switch") {
      // first: signed in, no token behind it (Later on step 2): amber row, one button for the token
      return `${first ? `<div class="prov-tok-row warn">${ic("triangle-alert")}<span>${esc(t("models.tok_backup_off"))}</span>${infoBtn()}</div>` : ""}
        <div class="prov-action">
          ${auto ? `<button class="gcard-btn${first ? "" : " ghost"}" type="button" data-tok-get="1">${esc(t(first ? "models.tok_backup_btn" : "models.tok_switch"))}</button>` : pasteBtn}
          ${first ? pasteBtn : infoBtn()}${disc}
        </div>
        ${help}
        ${paste}
        <div id="cliTokMsg" class="prov-msg"></div>`;
    }
    // A Claude Code too old to sign in (claude_update.MIN_SIGNIN): Connect Claude updates it first, the row says so.
    const oldRow = d.cli_outdated ? `<div class="prov-tok-row warn">${ic("triangle-alert")}
        <span>${esc(t("models.cc_old", { v: d.cli_version || "?" }))}</span></div>` : "";
    return `${oldRow}<div class="prov-action">
        ${acctNameField("anthropic-cli")}<button class="gcard-btn" type="button" data-tok-get="1">${esc(t("models.tok_connect"))}</button>
        ${pasteBtn}
        <button class="gcard-btn ghost" type="button" id="cliRecheck">${esc(t("models.recheck"))}</button>${infoBtn()}
      </div>
      ${help}
      ${paste}
      <div id="cliTokMsg" class="prov-msg">${d.error ? Icons.warn(d.error) : ""}</div>`;
  }

  function bindClaudeToken(el, d, mode) {
    const box = el.querySelector("#cliTok");
    if (!box) return;
    const msg = () => box.querySelector("#cliTokMsg");
    const done = () => { renderModelsCloudTab(el); };
    const pasteBtn = box.querySelector("[data-tok-paste]");
    if (pasteBtn) pasteBtn.onclick = () => {
      const row = box.querySelector("#cliTokPaste");
      if (!row) return;
      row.hidden = false;
      const inp = row.querySelector("#cliTokIn");
      if (inp) inp.focus();
    };
    const inp = box.querySelector("#cliTokIn");
    const saveBtn = box.querySelector("[data-tok-save]");
    if (inp && saveBtn) inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); saveBtn.click(); } });
    if (saveBtn) saveBtn.onclick = async () => {
      const val = ((inp && inp.value) || "").replace(/\s+/g, "");
      if (!val) { if (inp) inp.focus(); return; }
      saveBtn.disabled = true;
      const fd = new FormData(); fd.append("token", val);
      let r;
      try { r = await (await fetch("/claude/token", { method: "POST", body: fd })).json(); }
      catch (e) { saveBtn.disabled = false; const m = msg(); if (m) m.textContent = t("common.net_err"); return; }
      saveBtn.disabled = false;
      if (r && r.ok) { done(); return; }
      const m = msg(); if (m) m.innerHTML = Icons.warn((r && r.error) || t("models.tok_bad"));
    };
    const discBtn = box.querySelector("#cliLogout");
    if (discBtn) discBtn.onclick = async () => {
      // Disconnecting drops the token (and the CLI's own sign-in); only connecting again brings it back.
      if (!confirm(t("models.cc_logout_confirm"))) return;
      discBtn.disabled = true; discBtn.textContent = t("models.disconnecting");
      try { await fetch("/claude/logout", { method: "POST" }); } catch (e) {}
      done();
    };
    const re = box.querySelector("#cliRecheck");
    if (re) re.onclick = () => refreshClaudeCard(el, true);
    const getBtn = box.querySelector("[data-tok-get]");
    if (getBtn) getBtn.onclick = async () => {
      const name = takeAcctName(el, "anthropic-cli");
      if (name === null) return;
      try { await savePlanName("anthropic-cli", name); } catch (e) {}
      // Linux: full sign-in, then the token. A Mac: the token. No pseudo-terminal (Windows): the full sign-in alone,
      // the one way in that runs there (`setup-token` needs a terminal; owner's report 2026-11-30).
      const auto = d.auth_token_auto !== false;
      const flow = mode === "gate" && d.auth_login_first === true ? "first" : auto ? "token" : "signin";
      startClaudeToken(el, box, flow, d.cli_outdated ? (d.cli_version || "?") : "");
    };
    const connBtn = box.querySelector("[data-conn-login]");
    if (connBtn) connBtn.onclick = () => startClaudeToken(el, box, "login");
    const swBtn = box.querySelector("[data-conn-switch]");
    if (swBtn) swBtn.onclick = () => startClaudeToken(el, box, "relogin");
  }

  // `flow`: "token" runs `claude setup-token` (one-year token); "login" `claude auth login` (claude.ai connectors).
  const CLAUDE_FLOWS = {
    token: { start: "/claude/token/start", poll: "/claude/token/poll", code: "/claude/token/code", s1: "models.tok_s1",
             done: (d) => !!(d && d.token) },
    login: { start: "/claude/login-start", poll: "/claude/login-poll", code: "/claude/login-code", s1: "models.conn_s1",
             done: (d) => !!(d && d.connected) },
  };
  // 2026-11-28 (owner): Connect Claude = full sign-in, then the token (claude.ai already signed in: one Authorize)
  CLAUDE_FLOWS.first = { ...CLAUDE_FLOWS.login, s1: "models.conn_s1_first", step: "models.tok_step1", next: "backup" };
  CLAUDE_FLOWS.backup = { ...CLAUDE_FLOWS.token, s1: "models.tok_s1_backup", step: "models.tok_step2", later: true };
  // 2026-11-30: no pseudo-terminal (Windows): Connect Claude is the full sign-in alone
  CLAUDE_FLOWS.signin = { ...CLAUDE_FLOWS.login, s1: "models.conn_s1_first" };
  // 2026-12-02: a new claude.ai sign-in on another account replaces the one the turns run on
  CLAUDE_FLOWS.relogin = { ...CLAUDE_FLOWS.login, s1: "models.conn_s1_switch" };

  // `oldVer`: the installed Claude Code is too old to sign in; the server updates it before the link (1-2 minutes).
  async function startClaudeToken(el, box, flow, oldVer, onConnected) {
    const F = CLAUDE_FLOWS[flow] || CLAUDE_FLOWS.token;
    const m0 = box.querySelector("#cliTokMsg") || box.querySelector("#cliTokMsg2");
    if (m0) m0.textContent = oldVer ? t("models.cc_upd_first", { v: oldVer }) : t("models.getting_link");
    // Step 1 of Connect Claude (the full sign-in) did not go through: the token alone still runs Claude Code, without
    // the claude.ai connectors, so it is one button away instead of a dead end (owner's report 2026-11-30).
    let halt = null;   // the running sign-in's poll, stopped when the owner moves to the token
    const skipTo = (m) => {
      if (!m || flow !== "first") return;
      m.insertAdjacentHTML("beforeend", `<div class="prov-action"><button class="gcard-btn ghost" type="button" data-tok-skip="1">${esc(t("models.tok_skip"))}</button></div>`);
      const b = m.querySelector("[data-tok-skip]");
      if (b) b.onclick = () => { if (halt) halt(); startClaudeToken(el, box, "token"); };
    };
    // An old Claude Code is updated in the background before the sign-in (`updating`): ask again every few seconds, so
    // no request waits minutes (a tunnel cuts it at about 100 s).
    let r;
    const tUpd = Date.now();
    for (;;) {
      try { r = await (await fetch(F.start, { method: "POST" })).json(); }
      catch (e) { if (m0) m0.textContent = t("common.net_err"); return; }
      if (!(r && r.updating) || !el.isConnected || Date.now() - tUpd > 8 * 60 * 1000) break;
      if (m0) m0.textContent = t("models.cc_upd_first", { v: r.version || oldVer || "?" });
      await new Promise((res) => setTimeout(res, 4000));
    }
    if (!r || !r.ok) {
      const err = (r && r.error) || t("models.cant_start");
      if (m0 && F.later) {
        // Step 2 (the backup token) after a full sign-in that DID go through: say step 1 is done, offer a retry and
        // Later, which draws the card connected. It used to show only the error under step 1's own form, with the card
        // still reading "Not signed in", and the owner took the whole sign-in for failed (customer report 2026-12-02).
        m0.innerHTML = Icons.warn(t("models.tok_backup_fail", { err }))
          + `<div class="prov-action"><button class="gcard-btn" type="button" data-tok-retry="1">${esc(t("models.tok_again"))}</button>`
          + `<button class="gcard-btn ghost" type="button" data-tok-done="1">${esc(t("models.tok_later"))}</button></div>`;
        const again = m0.querySelector("[data-tok-retry]"), done = m0.querySelector("[data-tok-done]");
        if (again) again.onclick = () => startClaudeToken(el, box, flow, "", onConnected);
        if (done) done.onclick = () => renderModelsCloudTab(el);
        return;
      }
      if (m0) { m0.innerHTML = Icons.warn(err); skipTo(m0); }
      return;
    }
    box.innerHTML = `
      <div class="prov-note" style="line-height:1.7">
        ${r.cli_updated ? `<div class="prov-tok-row">${ic("circle-check")}<span>${esc(t("models.cc_upd_signin", { truoc: r.cli_updated.from || "?", sau: r.cli_updated.to || "" }))}</span></div>` : ""}
        ${F.step ? `<b>${esc(t(F.step))}</b><br>` : ""}
        <b>1)</b> ${esc(t(F.s1))}<br>
        <a href="${esc(safeHref(r.url))}" target="_blank" rel="noopener" style="color:var(--link-ink);word-break:break-all">${esc(r.url || t("models.no_link"))}</a><br>
        <b>2)</b> ${esc(t("models.cli_s2"))}
        <div class="gcard-meta">${esc(t("models.cli_s2_nocode"))}</div>
        <div class="prov-action prov-code">
          <input class="js-input" id="cliTokCode" placeholder="${esc(t("models.code_ph"))}"
            autocomplete="one-time-code" autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="done">
          <button class="gcard-btn" type="button" id="cliTokCodeBtn">${esc(t("models.code_send"))}</button>
          ${F.later ? `<button class="gcard-btn ghost" type="button" id="cliTokLater">${esc(t("models.tok_later"))}</button>` : ""}
        </div>
        <span id="cliTokMsg2" class="gcard-meta"></span>
      </div>`;
    const m2 = box.querySelector("#cliTokMsg2");
    const ci = box.querySelector("#cliTokCode"), cb = box.querySelector("#cliTokCodeBtn");
    let stopped = false, busy = false, timer = 0;
    const t0 = Date.now();
    const finish = () => { if (F.next) startClaudeToken(el, box, F.next); else if (onConnected) onConnected(); else renderModelsCloudTab(el); };
    // On a machine with a browser the command finishes by itself after the sign-in (the page shows no code, owner
    // report 02/11/2026), so the card asks the command itself, and asks again the moment the owner comes back here.
    const stop = () => {
      stopped = true; clearTimeout(timer);
      window.removeEventListener("focus", now); document.removeEventListener("visibilitychange", now);
    };
    halt = stop;
    const poll = async () => {
      if (stopped || busy) return;
      clearTimeout(timer);
      if (!el.isConnected || Date.now() - t0 > 15 * 60 * 1000) { stop(); return; }
      busy = true;
      let d = null; try { d = await (await fetch(F.poll)).json(); } catch (e) {}
      busy = false;
      if (stopped) return;
      if (F.done(d)) { stop(); finish(); return; }
      if (d && d.ended) { stop(); if (m2) { m2.innerHTML = Icons.warn(d.error || t("models.login_incomplete")); skipTo(m2); } return; }
      timer = setTimeout(poll, 2500);
    };
    const now = () => { if (!document.hidden) poll(); };
    window.addEventListener("focus", now);
    document.addEventListener("visibilitychange", now);
    timer = setTimeout(poll, 2500);
    const link = box.querySelector("a[href]");
    if (link && ci) link.addEventListener("click", () => setTimeout(() => ci.focus(), 300));
    const later = box.querySelector("#cliTokLater");
    if (later) later.onclick = () => { stop(); renderModelsCloudTab(el); };
    if (ci && cb) ci.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); cb.click(); } });
    if (cb) cb.onclick = async () => {
      const code = ((ci && ci.value) || "").replace(/\s+/g, "");
      if (!code) { if (m2) m2.textContent = t("models.code_empty"); if (ci) ci.focus(); return; }
      if (ci) ci.value = code;
      if (m2) m2.textContent = t("models.confirming");
      cb.disabled = true;
      const fd = new FormData(); fd.append("code", code);
      let rr;
      try { rr = await (await fetch(F.code, { method: "POST", body: fd })).json(); }
      catch (e) { cb.disabled = false; if (m2) m2.textContent = t("common.net_err"); return; }
      cb.disabled = false;
      if (rr && rr.ok) { stop(); finish(); return; }
      // After a refused code Claude wants a fresh sign-in, so the way on is a new link, right under the reason.
      if (m2) {
        m2.innerHTML = Icons.warn((rr && rr.error) || t("models.code_wrong"))
          + `<div class="prov-action"><button class="gcard-btn ghost" type="button" data-tok-again="1">${esc(t("models.tok_again"))}</button></div>`;
        const again = m2.querySelector("[data-tok-again]");
        if (again) again.onclick = () => { stop(); startClaudeToken(el, box, flow, "", onConnected); };
        skipTo(m2);
      }
    };
  }

  // ---- ChatGPT OAuth device-code: lấy mã → mở link → poll tới khi kết nối ----
  async function startOauthLogin(el, onConnected) {
    const msg = el.querySelector("#oauthMsg");
    if (msg) msg.textContent = t("models.initing");
    let d;
    try { d = await (await fetch("/oauth/openai/start", { method: "POST" })).json(); }
    catch (e) { if (msg) msg.textContent = t("models.server_err"); return; }
    if (!el.isConnected) return;
    if (d.error) { if (msg) msg.textContent = t("models.err") + " " + d.error; return; }
    try { window.open(d.verification_uri, "_blank"); } catch (e) {}
    if (msg) msg.innerHTML = `${esc(t("models.oauth_open"))} <a href="${esc(safeHref(d.verification_uri))}" target="_blank">${esc(d.verification_uri)}</a> ${esc(t("models.oauth_enter"))} <b style="font-size:1.15em;letter-spacing:1px">${esc(d.user_code)}</b> <span style="opacity:.6">${esc(t("models.oauth_wait"))}</span>`;
    const iv = Math.max(2, (d.interval || 5)) * 1000;
    const t0 = Date.now();
    const poll = async () => {
      if (!el.isConnected) return;
      if (Date.now() - t0 > 16 * 60 * 1000) { if (msg) msg.textContent = t("models.expired"); return; }
      let p;
      try { p = await (await fetch("/oauth/openai/poll", { method: "POST" })).json(); }
      catch (e) { setTimeout(poll, iv); return; }
      if (p.status === "connected") {
        if (msg) msg.innerHTML = CHECK_ICON + " " + esc(t("models.oauth_done"));
        _daHoiModel.delete("openai-oauth");   // vừa đăng nhập xong: cho phép hỏi lại danh sách
        if (onConnected) onConnected(); else renderModelsCloudTab(el);
        return;
      }
      if (p.status === "error") { if (msg) msg.textContent = t("models.err") + " " + (p.error || ""); return; }
      setTimeout(poll, iv);
    };
    setTimeout(poll, iv);
  }

  // ---- ChatGPT OAuth qua trình duyệt: mở link → user dán lại URL callback → đổi token ----
  async function startOauthBrowser(el) {
    const msg = el.querySelector("#oauthMsg");
    if (msg) msg.textContent = t("models.initing");
    let d;
    try { d = await (await fetch("/oauth/openai/browser/start", { method: "POST" })).json(); }
    catch (e) { if (msg) msg.textContent = t("models.server_err"); return; }
    if (d.error) { if (msg) msg.textContent = t("models.err") + " " + d.error; return; }
    if (!d.authorize_url) { if (msg) msg.textContent = t("models.no_feature"); return; }
    try { window.open(d.authorize_url, "_blank"); } catch (e) {}
    if (msg) msg.innerHTML =
      `${esc(t("models.br_1"))} <a href="${esc(safeHref(d.authorize_url))}" target="_blank">${esc(t("models.br_link"))}</a>. `
      + `${esc(t("models.br_2"))}`
      + `<div style="display:flex;gap:6px;margin-top:6px">`
      + `<input id="oauthCb" class="js-input" placeholder="${esc(t("models.cb_ph"))}" style="flex:1;min-width:180px">`
      + `<button class="gcard-btn" id="oauthCbBtn">${esc(t("models.confirm"))}</button></div>`
      + `<div id="oauthCbMsg" class="gcard-meta" style="margin-top:4px;opacity:.75"></div>`;
    const btn = el.querySelector("#oauthCbBtn");
    if (btn) btn.onclick = async () => {
      const cb = (el.querySelector("#oauthCb").value || "").trim();
      const m2 = el.querySelector("#oauthCbMsg");
      if (!cb) { if (m2) m2.textContent = t("models.cb_first"); return; }
      btn.disabled = true; if (m2) m2.textContent = t("models.confirming");
      let p;
      try {
        p = await (await fetch("/oauth/openai/browser/finish", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ callback: cb }),
        })).json();
      } catch (e) { if (m2) m2.textContent = t("common.net_err"); btn.disabled = false; return; }
      if (p.status === "connected") {
        if (msg) msg.innerHTML = CHECK_ICON + " " + esc(t("models.oauth_done"));
        _daHoiModel.delete("openai-oauth");
        renderModelsCloudTab(el); return;
      }
      if (m2) m2.innerHTML = Icons.warn(p.error || t("models.not_yet"));
      btn.disabled = false;
    };
  }

  // ---- Picker model (kiểu Hermes SET MAIN MODEL) ----
  function openModelPicker(providers, main, onDone, opts) {
    // opts (tuỳ chọn) để dùng lại hộp này cho MODEL VIỆC NỀN, không chỉ model chính:
    //   {title, note, save(provider, model)}. Thiếu opts = hành vi cũ (đổi model chính).
    opts = opts || {};
    const SAVE = opts.save || ((prov, mod) => saveSetting("model", { main: { provider: prov, model: mod } }));
    let filterQ = "";   // giữ chữ đang lọc qua mỗi lần vẽ lại (bấm provider là draw() dựng lại DOM)
    let modal = document.getElementById("modelPicker");
    if (!modal) { modal = document.createElement("div"); modal.id = "modelPicker"; modal.className = "mp-overlay"; document.body.appendChild(modal); }
    let selProv = main.provider || (providers[0] && providers[0].id);
    // "đang chọn" phải so với main truyền vào, KHÔNG dùng p.is_main: is_main do server tính cho
    // MODEL CHÍNH, nên ở chế độ model việc nền nó sẽ đánh dấu nhầm nhà cung cấp của model chính.
    let selModel = (selProv === main.provider) ? (main.model || null) : null;
    const liveCache = {};      // pid -> {models:[], live:bool} - model load động từ API provider
    let loadingProv = null;

    const modelsFor = (pid) => (liveCache[pid] && liveCache[pid].models) || (providers.find(x => x.id === pid) || {}).models || [];
    const tagFor = (pid) => {
      if (loadingProv === pid && !liveCache[pid]) return " · " + t("models.mp_loading_tag");
      if (!liveCache[pid]) return "";
      return liveCache[pid].live ? " · live" : " · catalog";
    };

    async function ensureModels(pid) {
      if (liveCache[pid]) { draw(); return; }
      loadingProv = pid; draw();
      let res = null;
      try {
        const force = pid === "openai-oauth" ? "&refresh=1" : "";
        res = await (await fetch("/provider/models?provider=" + encodeURIComponent(pid) + force)).json();
      } catch (e) {}
      const stat = (providers.find(x => x.id === pid) || {}).models || [];
      liveCache[pid] = (res && res.models && res.models.length)
        ? { models: res.models, live: !!res.live }
        // Rỗng thì GIỮ LẠI lý do server nói. Trước đây nuốt mất nên hộp chọn chỉ còn một câu
        // chung chung "chưa kết nối hoặc không có model", đọc xong vẫn không biết phải làm gì.
        : { models: stat, live: false, error: (res && res.error) || "" };
      if (loadingProv === pid) loadingProv = null;
      if (pid === selProv) {   // model đang chọn không còn trong list mới → reset
        const ms = liveCache[pid].models;
        if (!selModel || ms.indexOf(selModel) < 0)
          selModel = (pid === main.provider && ms.indexOf(main.model) >= 0) ? main.model : (ms[0] || null);
      }
      draw();
    }

    const draw = () => {
      const models = modelsFor(selProv);
      modal.innerHTML = `
        <div class="mp-box">
          <div class="mp-head">
            <div><div class="mp-title">${esc(opts.title || "SET MAIN MODEL")}</div><div class="mp-sub">${esc(t("models.mp_current"))} ${esc(main.model || defName(main.provider))} · ${esc(main.provider || "")}</div></div>
            <button class="mp-x" data-act="close">${X_ICON}</button>
          </div>
          <input class="mp-filter" placeholder="${esc(t("models.mp_filter"))}" value="${esc(filterQ)}">
          <div class="mp-body">
            <div class="mp-provs">${providers.map(p => `
              <button class="mp-prov ${p.id === selProv ? "active" : ""}" data-prov="${p.id}">
                <div class="mp-prov-l">${esc(p.label)}</div>
                <div class="mp-prov-c">${esc(p.id)}${p.id === main.provider ? " · " + esc(t("models.mp_using")) : ""}${esc(tagFor(p.id))}${p.configured ? "" : " · " + WARN_ICON + " " + esc(t("models.mp_need_conn"))}</div>
              </button>`).join("")}</div>
            <div class="mp-models">${models.length ? models.map(mod => `
              <button class="mp-model ${mod === selModel ? "sel" : ""}" data-mod="${esc(mod)}">${esc(mod)}${(selProv === main.provider && mod === main.model) ? ` <span class="mp-cur">${esc(t("models.mp_using"))}</span>` : ""}</button>`).join("")
                : (loadingProv === selProv ? '<div class="mp-empty">' + esc(t("models.mp_loading")) + '</div>'
                    : '<div class="mp-empty">' + esc((liveCache[selProv] && liveCache[selProv].error)
                        || t("models.mp_empty")) + '</div>')}</div>
          </div>
          <div class="mp-foot">
            <span class="mp-note">${esc(opts.note || t("models.mp_note"))}</span>
            <div><button class="mp-btn" data-act="close">${esc(t("common.cancel"))}</button><button class="mp-btn primary" data-act="switch" ${selModel ? "" : "disabled"}>${esc(opts.title ? t("models.mp_pick") : "Switch")}</button></div>
          </div>
        </div>`;
      modal.querySelectorAll(".mp-prov").forEach(b => b.onclick = () => {
        selProv = b.dataset.prov;
        const ms = modelsFor(selProv);
        selModel = (selProv === main.provider && ms.indexOf(main.model) >= 0) ? main.model : (liveCache[selProv] ? (ms[0] || null) : null);
        ensureModels(selProv);
      });
      modal.querySelectorAll(".mp-model").forEach(b => b.onclick = () => { selModel = b.dataset.mod; draw(); });
      modal.querySelectorAll('[data-act="close"]').forEach(b => b.onclick = () => modal.classList.remove("open"));
      const applyFilter = () => {
        const q = filterQ.toLowerCase();
        modal.querySelectorAll(".mp-prov,.mp-model").forEach(x => { x.style.display = (!q || x.textContent.toLowerCase().includes(q)) ? "" : "none"; });
      };
      modal.querySelector(".mp-filter").oninput = (e) => { filterQ = e.target.value || ""; applyFilter(); };
      applyFilter();   // đổi provider xong vẫn giữ nguyên chữ đang lọc, khỏi gõ lại
      const sw = modal.querySelector('[data-act="switch"]');
      if (sw) sw.onclick = async () => {
        if (!selModel) return;
        sw.disabled = true; sw.textContent = t("settings.saving");
        await SAVE(selProv, selModel);
        modal.classList.remove("open");
        if (onDone) onDone();
      };
    };
    ensureModels(selProv);
    modal.classList.add("open");
  }

  // ---- Trang MCP - quản lý server công cụ ngoài cho engine Claude Code ----
  async function postJson(url, obj, timeoutMs) {
    // Hạn chờ: request treo (vd server bận vòng lặp sự kiện) phải nổi lên thành lỗi đọc
    // được, chứ không để nút bấm chìm mãi. 0 = không giới hạn (giữ hành vi cũ cho chỗ khác).
    const ctl = timeoutMs ? new AbortController() : null;
    const timer = ctl ? setTimeout(() => ctl.abort(), timeoutMs) : null;
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                                   body: JSON.stringify(obj || {}), signal: ctl ? ctl.signal : undefined });
      return await r.json();
    } catch (e) {
      return { ok: false, error: (ctl && e && e.name === "AbortError")
        ? t("common.timeout", { s: Math.round(timeoutMs / 1000) })
        : String(e) };
    } finally { if (timer) clearTimeout(timer); }
  }
  // ==== Trang Kết nối: kho connector + đa tài khoản (qua MCP hub) ====
  const PERM_META = {
    readonly: { key: "cs.cn_perm_readonly", color: "var(--link-ink)" },
    safe: { key: "cs.cn_perm_safe", color: "var(--warn-ink)" },
    full: { key: "cs.cn_perm_full", color: "var(--red)" },
  };
  // Nhãn cách đăng nhập bằng tiếng người - dân thường không cần biết OAuth là gì
  // "none" = connector KHÔNG cần thông tin đăng nhập nào (vd Shopify: endpoint công khai,
  // chỉ cần biết địa chỉ cửa hàng). Nhãn phải nói đúng chuyện đó, đừng để user đi tìm key.
  const AUTH_BADGE = { apikey: "cs.cn_auth_apikey", qr: "cs.cn_auth_qr", oauth: "cs.cn_auth_oauth", none: "cs.cn_auth_none" };
  let _connPoll = null;
  let _qrCancel = null;

  function closeConnModal() {
    const m = document.getElementById("connectModal");
    // Gỡ luôn tay bắt "bấm ra ngoài": node này dùng lại cho mọi hộp của trang, để sót handler
    // của lượt trước là hộp sau vừa mở đã tự đóng vì cú bấm còn đang nổi bọt lên.
    if (m) { m.classList.remove("open"); m.onclick = null; }
    if (_connPoll) { clearInterval(_connPoll); _connPoll = null; }
    // A QR sign-in still waiting when the box closes is stopped, so its helper process does not wait out the timeout.
    if (_qrCancel) { const stop = _qrCancel; _qrCancel = null; try { stop(); } catch (e) {} }
  }
  // `pkm=true`: dùng vỏ hộp thoại MỘT CỘT đã dựng sẵn cho trang Kho (xem khối .pkm trong
  // console.css). `.mp-box` mặc định là lưới hai cột của bộ chọn model; nhồi một màn hình đọc
  // từ trên xuống vào cái lưới ấy chính là thứ làm hộp "Xoá kết nối" trông vụn (chủ repo báo
  // 21/09: "margin padding không phù hợp, bản thiết kế trước không được áp dụng").
  function connModal(html, maxw, pkm) {
    let m = document.getElementById("connectModal");
    if (!m) { m = document.createElement("div"); m.id = "connectModal"; document.body.appendChild(m); }
    // Gán lại CẢ className: hộp thường mở sau một hộp pkm mà còn dính lớp cũ thì nó vẫn nằm
    // sát đáy màn hình theo kiểu tờ trượt.
    m.className = "mp-overlay open" + (pkm ? " pkm-lop" : "");
    // Hộp pkm tự khai bề ngang trong CSS (kèm biến thể tờ trượt trên điện thoại), nên KHÔNG
    // nhét max-width nội tuyến đè lên: style nội tuyến thắng cả media query, và hộp sẽ kẹt ở
    // bề ngang máy tính ngay trên màn hình điện thoại.
    m.innerHTML = '<div class="mp-box' + (pkm ? " pkm" : "")
      + (pkm ? '"' : '" style="max-width:' + (maxw || 520) + 'px"') + '>'
      + (pkm ? '<div class="pkm-nam"></div>' : "") + html + '</div>';
    m.querySelectorAll('[data-act="close"]').forEach(b => b.onclick = closeConnModal);
    // Bấm ra NGOÀI hộp là đóng - nhưng CHỈ ở biến thể pkm. Đóng luôn an toàn về mặt hậu quả
    // (không hộp nào ở đây coi "đóng" là đồng ý), cái mất là CHỮ ĐANG GÕ: mấy hộp thường của
    // khối này là nơi dán khoá API và token, gõ dở rồi bấm trượt ra nền mà mất sạch thì tệ
    // hơn hẳn việc phải với tay lên nút X. Hộp pkm không có ô nhập nào ngoài ô gõ lại tên để
    // xác nhận xoá, gõ lại mất hai giây.
    m.onclick = pkm ? (e) => { if (e.target === m) closeConnModal(); } : null;
    return m;
  }
  function mHead(title) {
    return '<div class="mp-head"><div class="mp-title">' + title + '</div><button class="mp-x" data-act="close">' + X_ICON + '</button></div>';
  }
  // #2289: the provider returns to http://127.0.0.1 only (`r.paste`); the box for that page's address loads on demand.
  function openOauthPaste(el, r) {
    if (!r || !r.paste) return false;
    window.JavisNapCham.goi("oauthpaste", () => window.JavisOauthPaste.open(() => { if (el) renderConnect(el); }));
    return true;
  }
  // Shared from the start, not only once the Connections page has been opened: the brain backup box on the
  // Self-learning page (backup-link.js) opens the GitHub sign-in and its repo picker in this same dialog.
  window.JavisConnModal = { open: connModal, head: mHead, close: closeConnModal };
  function permChip(p) {
    const m = PERM_META[p] || PERM_META.full;
    return '<span class="perm-chip" style="color:' + m.color + ';border-color:' + m.color + '55">' + esc(window.t(m.key)) + '</span>';
  }
  function iconInner(con) {
    // Trường icon của connector có 3 dạng, xử lý theo thứ tự:
    //   URL/đường dẫn ảnh (logo hãng) → <img>
    //   tên icon Lucide               → dựng SVG
    //   thứ khác                      → in thẳng
    // Nhánh cuối để giữ catalog TỰ THÊM của người dùng vẫn hiện được: nếu họ
    // để emoji thì cứ hiện emoji, đừng biến thành dấu hỏi.
    const src = (con && con.icon) || "plug";
    if (/^(https?:|\/)/.test(src)) {
      return '<img class="ico-img" src="' + esc(src) + '" alt="" loading="lazy">';
    }
    return Icons.has(src) ? ic(src) : esc(src);
  }
  function connChip(c) {
    return '<button class="conn-chip' + (c.enabled ? "" : " off") + '" data-conn="' + c.id + '">'
      + '<span class="cdot' + (c.enabled ? " on" : "") + '">●</span> ' + esc(c.label || c.name || "?")
      + (c.is_default ? ' <span class="cstar">' + ic("star", { cls: "ic-fill" }) + '</span>' : "") + " " + permChip(c.perm) + '</button>';
  }

  // ── Connection health: chip dots from /connect/health + Reconnect button. `checked_at` is Unix seconds. ──
  function _lucNao(ts) {
    const s = Math.max(0, Math.floor(Date.now() / 1000 - Number(ts || 0)));
    if (s < 60) return window.t("noti.ago_now");
    if (s < 3600) return window.t("noti.ago_min", { count: Math.floor(s / 60) });
    if (s < 86400) return window.t("noti.ago_hour", { count: Math.floor(s / 3600) });
    return window.t("noti.ago_day", { count: Math.floor(s / 86400) });
  }

  let _healthTimer = null;
  async function refreshConnHealth(el, conns, byId) {
    if (!document.body.contains(el)) { clearInterval(_healthTimer); _healthTimer = null; return; }
    let h = {};
    try { h = (await (await fetch("/connect/health")).json()).health || {}; } catch (e) { return; }
    el.querySelectorAll(".conn-chip[data-conn]").forEach(chip => {
      const dot = chip.querySelector(".cdot");
      if (!dot) return;
      if (chip.classList.contains("off")) { chip.title = window.t("cs.cn_h_off"); return; }
      const rec = h[chip.dataset.conn];
      dot.classList.remove("hok", "herr", "hunk");
      if (!rec) { dot.classList.add("hunk"); chip.title = window.t("cs.cn_h_unchecked"); return; }
      let when = rec.checked_at ? " · " + window.t("cs.cn_h_checked") + " " + _lucNao(rec.checked_at) : "";
      if (rec.expiry_note) when += " · " + rec.expiry_note;   // a sign-in Javis cannot renew (#1926, oauth_expiry.py)
      if (rec.ok) {
        dot.classList.add("hok");
        chip.title = window.t("cs.cn_h_ok", { so: rec.tools || 0 }) + when;
      } else if (rec.kind === "starting") {
        // Still in its first start (often an npx download): not an error yet, so amber, not red.
        dot.classList.add("hunk");
        chip.title = (rec.message || window.t("cs.cn_h_unchecked")) + when;
      } else {
        dot.classList.add("herr");
        chip.title = (rec.message || window.t("app.err_cap")) + when;
      }
    });
    // Connection chết vì HẾT PHIÊN ĐĂNG NHẬP → nút sửa ngay trên card, khỏi mò vào menu
    el.querySelectorAll(".conn-fix").forEach(b => b.remove());
    (conns || []).forEach(c => {
      const rec = h[c.id];
      // A link connection the owner added and that answers 401 gets Sign in, also while it is off: chat leaves it off
      // until the first sign-in (javis_add_mcp), and an expired chat link must not strand it there.
      const own = (c.connector_id || "custom") === "custom" && !!c.url && rec && !rec.ok && rec.kind === "auth";
      if (!rec || !(c.enabled || own) || !((!rec.ok && rec.kind === "auth") || rec.expires_soon)) return;
      const chip = el.querySelector('.conn-chip[data-conn="' + c.id + '"]');
      if (!chip) return;
      const fix = document.createElement("button");
      fix.className = "conn-chip conn-fix";
      fix.innerHTML = own ? ic("log-in") + " " + esc(window.t("cs.cn_sign_in")) + " " + esc(c.label || "")
        : ic("repeat") + " " + esc(window.t("cs.cn_reconnect")) + " " + esc(c.label || "");
      fix.onclick = () => own ? signInOwn(el, c) : reconnectAccount(el, c, byId[c.connector_id]);
      chip.after(fix);
    });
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
      r = await postJson("/connect/oauth/start", { id: c.id, enable: true });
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
    // Zalo: no key to change; a new QR scan renews this connection in place (zalo_login).
    if (con && con.auth_type === "qr" && !con.qr_login) { closeConnModal(); return openQrFlow(el, con, false, c); }
    if (ctx && con && con.auth_type === "oauth" && hasClientFields(con)) return openOauthReKey(el, c, con, ctx);
    if ((c.auth || "") === "oauth" || (con && con.auth_type === "oauth")) {
      postJson("/connect/oauth/start", { id: c.id }).then(r => {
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
        reuse_from: m._reuseFrom || "" });
      go.disabled = false;
      if (!r || r.ok === false) { err.textContent = (r && r.error) || window.t("app.err_cap"); return; }
      window.open(r.url, "_blank");
      if (openOauthPaste(el, r)) return;
      err.textContent = window.t("cs.cn_oauth_after");
      window.addEventListener("focus", () => renderConnect(el), { once: true });
    };
  }
  function connectorCard(con, conns) {
    const chips = conns.map(connChip).join("")
      + '<button class="conn-chip add" data-addacc="' + esc(con.id) + '">＋ ' + esc(window.t("cs.cn_add_account")) + '</button>';
    // Catalog descriptions run up to ~320 chars: two clamped lines, the full text in (i) (0.214.0).
    const dai = (con.description || "").length > 100;
    return '<div class="prov-card conn-card">'
      + '<div class="prov-head"><span class="conn-ico">' + iconInner(con) + '</span>'
      + '<div class="prov-info"><div class="prov-name">' + esc(con.name || con.id) + (dai ? infoBtn() : "") + '</div>'
      + '<div class="prov-status j-clamp2">' + esc(con.description || "") + '</div>'
      + (dai ? infoBody(esc(con.description)) : "")
      + (con.guide_url ? '<a class="cat-doc" href="' + esc(safeHref(con.guide_url))
          + '" target="_blank" rel="noopener">' + esc(window.t("cs.cn_guide_github")) + ' ↗</a>' : "")
      + '</div></div>'
      + '<div class="conn-accounts">' + chips + '</div>'
      + '</div>';
  }

  // Tên danh mục trong catalog là tiếng Việt và là KHOÁ lọc (`data-cat`), nên chỉ dịch lúc vẽ
  // chip/nhãn; xem `JavisI18n.catLabel`. Không có bộ dịch (test chạy tách file) thì giữ nguyên.
  function nhanDanhMuc(x) {
    const i = window.JavisI18n;
    return i && typeof i.catLabel === "function" ? i.catLabel(x) : (x || "");
  }

  // ── Nhóm connector (khối B): một card mở bảng chọn dịch vụ. Google không còn gom ở đây (chủ, 27/11/2026): một
  //    thẻ Google Workspace chính chủ bấm là nối, các dịch vụ Google khác đứng riêng như mọi thẻ khác. ──
  const GROUP_META = {
    // Built in since 2026-11-05 (owner: a default connection next to GitHub): two ways in, token or web sign-in.
    // No category here: the card takes its members' category from the catalog, so the filter chip matches it.
    cloudflare: { name: "Cloudflare", icon: iconInner({ icon: "/static/logos/cloudflare.jpg" }), desc_key: "cs.cn_g_cloudflare" },
  };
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
      return '<div class="cat-card" data-cat="' + esc(meta.category) + '">'
        + '<div class="cat-ico">' + meta.icon + '</div>'
        + '<div class="cat-name">' + esc(meta.name) + ' <span class="prov-kind">' + esc(window.t("cs.cn_services", { so: byGroup[g].length })) + '</span>'
        + (nConn ? ' <span class="prov-kind" style="color:var(--green)">' + esc(window.t("cs.cn_linked_n", { so: nConn })) + '</span>' : "") + (dai ? infoBtn() : "") + '</div>'
        + '<div class="cat-desc j-clamp2">' + esc(gDesc) + '</div>'
        + (dai ? infoBody(esc(gDesc)) : "")
        + '<button class="gcard-btn" data-groupopen="' + esc(g) + '">' + esc(window.t("cs.cn_pick_service")) + '</button>'
        + '</div>';
    }).join("");
  }
  function openGroupPicker(el, g, items, ctx, isFirst) {
    const meta = GROUP_META[g] || { name: g };
    const rows = items.map(c => {
      const acc = (ctx.conns || []).filter(x => x.connector_id === c.id);
      const badge = c.auth_type === "oauth" ? esc(window.t("cs.cn_signin_with", { ten: meta.name }))
        : esc(window.t(c.auth_type === "qr" ? "cs.cn_auth_qr" : "cs.cn_auth_apikey"));
      const short = (c.name || c.id).replace(/^Google\s+/, "");
      return '<button class="conn-menu-btn gp-row" data-gp="' + esc(c.id) + '">'
        + '<span class="gp-ico">' + iconInner(c) + '</span>'
        + '<span class="gp-main"><span class="gp-name">' + esc(short)
        + (c.status === "beta" ? ' <span class="prov-kind" style="color:var(--warn-ink)">beta</span>' : "")
        + (acc.length ? ' <span class="prov-kind" style="color:var(--green)">' + esc(window.t("cs.cn_linked_n", { so: acc.length })) + '</span>' : "")
        + '</span><span class="mp-note">' + esc(c.group_line || c.description || "") + '</span></span>'
        + '<span class="prov-kind">' + badge + '</span></button>';
    }).join("");
    const m = connModal(mHead(esc(meta.name.toUpperCase()) + " - " + esc(window.t("cs.cn_pick_service_head")))
      + '<div class="conn-menu">' + rows + '</div>'
      + '<div class="mp-foot"><span class="mp-note">' + esc(window.t("cs.cn_reuse_note")) + '</span>'
      + '<button class="mp-btn" data-act="close">' + esc(window.t("common.close")) + '</button></div>', 560);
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
    const nutGo = con.id === "custom" ? ""
      : '<button class="cat-x" data-coreoff="' + esc(con.id) + '" title="' + esc(window.t("cs.cn_core_off_title")) + '">'
        + ic("x") + '</button>';
    return '<div class="cat-card' + (soon ? " soon" : "") + '" data-cat="' + esc(con.category || "Khác") + '">'
      + nutGo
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
  async function nhacCongCuThieu(m, con) {
    const o = m && m.querySelector("#ctNhac");
    if (!o) return;
    const dau = ((con.command || "") + " " + (con.args || []).join(" ")).toLowerCase();
    if (dau.indexOf("playwright") < 0) return;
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
      _plView = "machine";   // land on "Software on this machine", where the browser is installed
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
    nhacCongCuThieu(m, con);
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
  async function moiGoiDiKem(el, pack) {
    if (pack && !window.JavisPacks && window.JavisNapCham) await window.JavisNapCham.cho("packs");   // nạp chậm, 0.417.0
    if (!pack || !window.JavisPacks || typeof window.JavisPacks.caiGoiKho !== "function") return "";
    return window.JavisPacks.caiGoiKho(pack, { batSan: true, sauKhiCai: () => renderConnect(el) });
  }

  // QR sign-in. Zalo keeps its own endpoints. A connector that declares its own sign-in command (`qr_login`, 0.680.0,
  // e.g. the WhatsApp Store pack) goes through /connect/qr/*: its `warnings` sit behind (i) next to the short risk
  // line, and the QR button stays off until the owner ticks that they read them.
  // `again`: a saved Zalo connection whose session the scan renews (Reconnect).
  function openQrFlow(el, con, isFirst, again) {
    const generic = !!con.qr_login;
    const base = generic ? "/connect/qr" : "/connect/zalo";
    if (generic) again = null;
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
      const r = await postJson(base + "/start", generic ? { connector_id: con.id, label }
        : (again ? { conn_id: again.id } : { label }));
      if (!r.ok) { err.textContent = r.error || window.t("app.err_cap"); return; }
      _qrCancel = () => postJson(base + "/cancel", { sid: r.sid });
      m.querySelector("#qGo").style.display = "none";
      const zone = m.querySelector("#qrZone");
      zone.innerHTML = '<div class="mp-note" style="margin-top:8px">' + esc(window.t("cs.cn_qr_booting")) + '</div>';
      _connPoll = setInterval(async () => {
        let st;
        try { st = await (await fetch(base + "/status?sid=" + encodeURIComponent(r.sid))).json(); } catch (e) { return; }
        if (st.state === "qr" && st.qr) {
          zone.innerHTML = '<img class="qr-img" src="' + esc(st.qr) + '"><div class="mp-note">'
            + esc(window.t(generic ? "cs.cn_qr_howto_app" : "cs.cn_qr_howto")) + '</div>';
        } else if (st.state === "scanned") {
          zone.innerHTML = '<div class="mp-note" style="margin-top:8px">' + esc(window.t("cs.cn_qr_scanned")) + '</div>';
        } else if (st.state === "done") {
          clearInterval(_connPoll); _connPoll = null; _qrCancel = null;
          zone.innerHTML = '<div class="conn-ok">' + CHECK_ICON + ' ' + esc(window.t(st.renewed ? "cs.cn_renewed" : "cs.cn_signed_in")) + ' <b>' + esc(st.label || con.name || "") + '</b>'
            + (isFirst && !st.renewed ? '<div class="conn-hint">' + esc(generic ? window.t("cs.cn_hint_qr", { name: con.name || "" }) : window.t("cs.cn_hint_zalo")) + '</div>' : "") + '</div>';
          setTimeout(() => {
            closeConnModal(); renderConnect(el);
            // 0.73.0: the extra tools of this service (Zalo: send images, tag people, read group images)
            // live in a store pack. Offer it right away, through the pack's own consent screen, with
            // "run now" pre-set: the user just connected this very service on purpose.
            if (!st.renewed) moiGoiDiKem(el, con.companion_pack);
          }, 1800);
        } else if (st.state === "error") {
          clearInterval(_connPoll); _connPoll = null; _qrCancel = null;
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
        reuse_from: m._reuseFrom || "" });
      go.disabled = false;
      if (!r.ok) { err.textContent = r.error || window.t("app.err_cap"); return; }
      window.open(r.url, "_blank");
      if (openOauthPaste(el, r)) return;
      err.textContent = window.t("cs.cn_oauth_after");
    };
  }

  function openPermPicker(el, c, con) {
    const DESC = { readonly: "cs.cn_pd_readonly", safe: "cs.cn_pd_safe", full: "cs.cn_pd_full" };
    const opts = ["readonly", "safe", "full"].map(p =>
      '<button class="conn-menu-btn" data-p="' + p + '">' + permChip(p) + ' <span class="mp-note">' + esc(window.t(DESC[p])) + '</span></button>').join("");
    const m = connModal(mHead(esc(window.t("cs.cn_perm_head")) + " " + esc(c.label || "")) + '<div class="conn-menu">' + opts + '</div>'
      + '<div class="mp-foot"><button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button></div>');
    m.querySelectorAll("[data-p]").forEach(b => b.onclick = async () => {
      const p = b.dataset.p;
      if (p === "full") return openFullAck(el, c, con);
      await postJson("/connect/update", { id: c.id, perm: p });
      closeConnModal(); renderConnect(el);
    });
  }
  function openFullAck(el, c, con) {
    const text = (con && con.risk) ? con.risk : window.t("cs.cn_full_risk");
    const m = connModal(mHead(WARN_ICON + " " + esc(window.t("cs.cn_full_head")))
      + '<div class="conn-form"><div class="conn-risk">' + esc(text) + '</div>'
      + '<label style="display:flex;gap:8px;align-items:center;cursor:pointer;font-size:14px"><input type="checkbox" id="ackChk"> ' + esc(window.t("cs.cn_full_ack")) + '</label></div>'
      + '<div class="mp-foot"><button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button><button class="mp-btn primary" id="ackGo" disabled>' + esc(window.t("cs.cn_full_btn")) + '</button></div>');
    m.querySelector("#ackChk").onchange = (e) => { m.querySelector("#ackGo").disabled = !e.target.checked; };
    m.querySelector("#ackGo").onclick = async () => {
      await postJson("/connect/update", { id: c.id, perm: "full" });
      closeConnModal(); renderConnect(el);
    };
  }

  function openAccountMenu(el, c, con, ctx) {
    // A custom API connection (catalog `internal` http_api) shows its API map first: api-map-menu.js, loaded with
    // this page's lazy group "packs".
    const apiMap = window.JavisApiMap ? window.JavisApiMap.html(con) : "";
    const m = connModal(mHead(esc(c.label || window.t("cs.cn_account_fallback")))
      + '<div class="conn-menu">' + apiMap
      + ((c.connector_id || "custom") === "custom"
          ? '<button class="conn-menu-btn" data-m="edit">' + ic("settings") + ' ' + esc(window.t("cs.mf_menu_edit")) + '</button>' : "")
      + '<button class="conn-menu-btn" data-m="test">' + ic("rotate-cw") + ' ' + esc(window.t("cs.cn_menu_test")) + '</button>'
      + '<button class="conn-menu-btn" data-m="rekey">' + ic("repeat") + ' ' + esc(window.t("cs.cn_menu_rekey")) + '</button>'
      + '<button class="conn-menu-btn" data-m="default"' + (c.is_default ? " disabled" : "") + '>' + ic("star") + ' ' + esc(window.t("cs.cn_menu_default")) + '</button>'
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
  function pgDau(tieuDe, phu, con) {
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
    connModal(pgDau(esc(window.t("cs.cn_pg_head")), pgPhu(c.label, con && con.name), con)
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

    const muc = (d.items || []).map(function (i) {
      const co = _dungLuong(i.bytes);
      return '<li>' + esc(i.label) + (i.n > 1 ? ' <b>&times;' + i.n + '</b>' : "")
        + (co ? ' <span class="pkm-nhe">(' + co + ')</span>' : "")
        + (i.note ? '<div class="pkm-o-phu">' + esc(i.note) + '</div>' : "")
        + '</li>';
    }).join("");

    // Cảnh báo lấy từ CATALOG (trường purge_warning), không viết cứng ở đây: mất phiên quét QR
    // là tính chất của connector, nên nó phải đi cùng connector chứ không nằm trong giao diện.
    const nang = !!d.warning;
    body.innerHTML =
      (nang ? '<div class="pkm-canh vang"><div class="pkm-canh-tieu">' + ic("triangle-alert")
                + esc(window.t("cs.cn_pg_warn_head")) + '</div><div>' + esc(d.warning)
                + '</div></div>' : "")
      + '<div class="pkm-canh do"><div class="pkm-canh-tieu">' + ic("trash-2")
      + esc(window.t("cs.cn_pg_lost")) + '</div><ul class="pkm-mat">' + muc + '</ul></div>'
      // Hàng gạt thay cho ô tích 13px: bấm được cả dải, và câu phụ nói thẳng mặc định là GIỮ
      // nhật ký. Một ô tích trần thì người ta phải đoán bật hay tắt mới là an toàn.
      + '<button class="pkm-gat" id="pgAudit" type="button" aria-pressed="false">'
      + '<span><span class="pkm-gat-t">' + esc(window.t("cs.cn_pg_audit")) + '</span>'
      + '<span class="pkm-gat-s">' + esc(window.t("cs.cn_pg_audit_note")) + '</span></span>'
      + '<span class="pkm-cong"><span></span></span></button>'
      + (nang ? '<div class="pkm-canh do"><div class="pkm-canh-tieu">' + ic("pen-line")
                + esc(window.t("cs.cn_pg_type_a")) + ' ' + esc(d.label) + ' '
                + esc(window.t("cs.cn_pg_type_b")) + '</div>'
                + '<input class="mp-input" id="pgName" placeholder="'
                + esc(window.t("cs.cn_pg_type_ph")) + '"></div>' : "");

    pgChan(hop, '<span class="mp-note" id="pgNote"></span>'
      + '<button class="mp-btn" data-act="close">' + esc(window.t("common.cancel")) + '</button>'
      + '<button class="mp-btn danger" id="pgTrash">'
      + esc(window.t(nang ? "cs.cn_pg_trash" : "cs.cn_menu_del")) + '</button>'
      + (nang ? '<button class="mp-btn danger" id="pgHard">'
                + esc(window.t("cs.cn_pg_hard")) + '</button>' : ""));

    const gat = document.getElementById("pgAudit");
    if (gat) gat.onclick = () => gat.setAttribute("aria-pressed",
      gat.getAttribute("aria-pressed") === "true" ? "false" : "true");

    const note = document.getElementById("pgNote");
    async function chay(hard) {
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
    const nutTrash = document.getElementById("pgTrash");
    if (nutTrash) nutTrash.onclick = () => chay(false);
    const nutHard = document.getElementById("pgHard");
    if (nutHard) nutHard.onclick = () => {
      const v = (document.getElementById("pgName") || {}).value || "";
      if (v.trim() !== (d.label || "").trim()) {
        note.innerHTML = WARN_ICON + " " + esc(window.t("cs.cn_pg_name_mismatch"));
        return;
      }
      chay(true);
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
    if (!u) return s.command || "";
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
  // Tab đang mở của trang Kết nối. Để NGOÀI renderConnect vì trang tự vẽ lại sau mỗi lần
  // đấu, ngắt hay gỡ dịch vụ - giữ trong hàm thì mỗi thao tác lại quăng người dùng về tab đầu.
  let _mcpTab = "danoi";

  async function renderConnect(el) {
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    let d;
    try { d = await (await fetch("/connect/catalog")).json(); } catch (e) { el.innerHTML = placeholder("mcp", window.t("cs.cn_load_err")); return; }
    const conns = d.connections || [];
    const byId = {};
    (d.catalog || []).forEach(c => byId[c.id] = c);
    // A card another card replaces is offered only to someone who already has a connection of it (2026-11-27: the
    // community Google Workspace card and the single Gmail / Calendar cards gave way to Google's official one).
    // `byId` keeps every card, so existing connections still render with their own name and settings.
    const cat = (d.catalog || []).filter(c => !c.replaced_by || conns.some(x => x.connector_id === c.id));
    byId.custom = { id: "custom", name: window.t("cs.cn_custom_name"), icon: "star", category: "Khác",
                    description: window.t("cs.cn_custom_desc"), auth_type: "apikey" };
    const st = await freshSettings();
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
    const connectedHtml = Object.keys(groups).map(cid =>
      connectorCard(byId[cid] || { id: cid, name: cid, icon: "plug" }, groups[cid])).join("");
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
            + '<div class="prov-meta">' + esc(nhanDanhMuc(r.category)) + '</div></div>'
            + '<button class="gcard-btn" data-coreon="' + esc(r.id) + '">' + esc(window.t("store.reinstall")) + '</button></div>').join("")
        + '</div></details>'
      : "";
    el.innerHTML = warn + banMoCoi + banDiKem
      // Hai TAB, không phải một mạch cuộn. Trang này gộp hai danh sách rất khác nhau:
      // thứ đang chạy, và thứ có thể đấu thêm. Gộp lại thì người đã đấu vài chục tài
      // khoản phải cuộn qua hết đống đó mới tới chỗ đấu cái mới.
      //
      // Cả hai khối đều NẰM TRONG DOM, chỉ ẩn đi - phần dây nối bên dưới tìm theo id và
      // chạy một lần cho cả hai, nên đổi tab không phải vẽ lại hay nối lại gì cả.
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
      + '<div class="cview-section"><h3>◆ ' + esc(window.t("cs.cn_tab_sanco")) + '</h3>'
      + '<div class="cat-tools"><input class="js-input" id="catQ" placeholder="' + esc(window.t("cs.cn_search_ph")) + '" style="max-width:220px">'
      + '<span class="cat-filter"><button class="cat-chip on" data-catf="">' + esc(window.t("studio.all")) + '</button>' + cats.map(x => '<button class="cat-chip" data-catf="' + esc(x) + '">' + esc(nhanDanhMuc(x)) + '</button>').join("") + '</span></div>'
      + '<div class="cat-grid" id="catGrid">' + catalogCard(byId.custom) + groupCards(cat, conns)
      // Facebook Messenger is set up by its own form (messenger-connect.js), but it sits in this grid like every
      // other service (0.332.0), filed under the same category as Zalo so the category chips find it.
      + (window.JavisMessenger && window.JavisMessenger.catCard
        ? window.JavisMessenger.catCard((cat.find(c => c.id === "zalo") || {}).category || "") : "")
      + catSolo(cat).map(catalogCard).join("") + '</div></div>'
      // Hai khu kết nối sẵn của CLI: GẬP mặc định (dân thường không cần thấy) + LAZY:
      // chỉ gọi /mcp/ambient (chậm - phải health check) khi người dùng thật sự mở ra.
      + '</div>';
    // Ba tab. Hai tab đầu chỉ đổi khối hiển thị trong trang; tab thứ ba ĐIỀU HƯỚNG sang kho
    // cài đặt - nơi có cả connector không nằm trong bản app.
    const doiTab = (v) => {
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
    el.querySelectorAll("#catGrid [data-msc-open]").forEach(b => b.onclick = () => {
      if (window.JavisMessenger && window.JavisMessenger.openForm) window.JavisMessenger.openForm(null);
    });
    el.querySelectorAll("#catGrid [data-th-open]").forEach(b => b.onclick = () => {
      if (window.JavisMessenger && window.JavisMessenger.openThreadsForm) window.JavisMessenger.openThreadsForm();
    });
    const nutSanCo = document.getElementById("mcpDiSanCo");
    if (nutSanCo) nutSanCo.onclick = () => doiTab("sanco");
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
      const kq = await moiGoiDiKem(el, pack);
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
    const nutKho = document.getElementById("mcpDiKho");
    if (nutKho) nutKho.onclick = () => {
      if (window.JavisPacks && window.JavisPacks.moKho) {
        window.JavisPacks.moKho("connector", "mcp", VIEW_META.mcp ? VIEW_META.mcp.label : window.t("page.mcp.label"));
      }
    };
    document.getElementById("mcpStrict").onchange = (e) => postJson("/mcp/strict", { strict: e.target.checked });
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
    el.querySelectorAll("[data-coreon]").forEach(b => b.onclick = async () => {
      const r = await postJson("/connect/core-toggle", { id: b.dataset.coreon, off: false });
      if (r && r.ok) renderConnect(el);
      else alert((r && r.error) || window.t("cs.cn_reinstall_err"));
    });
    // Sức khoẻ kết nối: tô ngay khi mở trang + làm tươi mỗi 60s (tự dừng khi rời trang)
    clearInterval(_healthTimer);
    refreshConnHealth(el, conns, byId);
    _healthTimer = setInterval(() => refreshConnHealth(el, conns, byId), 60000);
    const isFirst = conns.length === 0;
    const ctx = { conns: conns, byId: byId };   // cho flow biết tài khoản sẵn có (dùng lại key, đếm đã nối)
    el.querySelectorAll("[data-connect]").forEach(b => b.onclick = () => openAddFlow(el, byId[b.dataset.connect], isFirst, ctx));
    el.querySelectorAll("[data-addacc]").forEach(b => b.onclick = () => openAddFlow(el, byId[b.dataset.addacc], false, ctx));
    el.querySelectorAll("[data-groupopen]").forEach(b => b.onclick = () =>
      openGroupPicker(el, b.dataset.groupopen, cat.filter(c => c.group === b.dataset.groupopen), ctx, isFirst));
    el.querySelectorAll("[data-conn]").forEach(b => b.onclick = () => {
      const c = conns.find(x => x.id === b.dataset.conn);
      if (c) openAccountMenu(el, c, byId[c.connector_id], ctx);
    });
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
    // Search on the Connected tab: service name, account labels and the built-in sources that
    // are loaded. Typing opens the built-in section so a match there is not hidden in a fold.
    function filterConnected() {
      const qEl = document.getElementById("connQ");
      const q = qEl ? qEl.value.trim().toLowerCase() : "";
      let hits = 0;
      el.querySelectorAll("#connList .conn-card").forEach(card => {
        const okQ = !q || card.textContent.toLowerCase().includes(q);
        card.style.display = okQ ? "" : "none";
        if (okQ) hits++;
      });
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
      // The Javis Gate card follows the same rule.
      const gate = document.getElementById("mcpGate");
      if (gate) {
        const okG = !q || gate.textContent.toLowerCase().includes(q);
        gate.style.display = okG ? "" : "none";
        if (okG && q && gate.textContent.trim()) hits++;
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
    el.querySelectorAll(".cat-chip").forEach(ch => ch.onclick = () => {
      el.querySelectorAll(".cat-chip").forEach(x => x.classList.remove("on"));
      ch.classList.add("on");
      applyFilter();
    });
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
    // mcp-form-parse.js loads with the lazy group "packs" (2026-12-13). The Connections page has waited for it before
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
    let dangOauth = !!(server && server.auth === "oauth");
    let do_ = null;   // add mode: what /mcp/probe said about the pasted link
    const eyeBtn = '<button type="button" class="mcpf-eye" data-eye title="' + esc(window.t("cs.mf_show")) + '">' + ic("eye") + '</button>';
    const dongKey = (ten, daLuu) => {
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
    const m = connModal(pgDau(esc(window.t(server ? "cs.mf_edit_head" : "cs.mf_add_head")),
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

    function ganDong(box) {
      box.querySelectorAll(".mcpf-dong").forEach(d => {
        d.querySelector("[data-xoa]").onclick = () => { d.remove(); capNhatGoiY(); };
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
    function veDong(cap) {
      box().innerHTML = cap.map(x => dongKey(x[0], x[1])).join("");
      ganDong(box());
    }
    function docDong() {
      return Array.from(box().querySelectorAll(".mcpf-dong")).map(d => ({
        k: d.querySelector(".mcpf-k").value.trim(), v: d.querySelector(".mcpf-v").value.trim(),
        daLuu: !!d.querySelector(".mcpf-v").dataset.daluu,
      }));
    }
    function capNhatGoiY() {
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
      if (!box().children.length) veDong([["", false]]);
      $("#mfKeyNhan").textContent = window.t(k === "url" ? "cs.mf_keys_header" : "cs.mf_keys_env");
      capNhatGoiY();
    }
    m.querySelectorAll("[data-kieu]").forEach(b => b.onclick = () => datKieu(b.dataset.kieu));
    $("#mfThemDong").onclick = () => {
      box().insertAdjacentHTML("beforeend", dongKey("", false));
      ganDong(box());
      const ds = box().querySelectorAll(".mcpf-k"); ds[ds.length - 1].focus();
    };
    $("#mfUrl").oninput = () => {
      if (P) $("#mfGiao").value = P.doanTransport($("#mfUrl").value.trim());
      capNhatGoiY();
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
      veDong(cap.length ? cap : [["", false]]);
      // Giá trị có sẵn trong khối dán (vd key đã nằm trong JSON) thì điền luôn.
      box().querySelectorAll(".mcpf-dong").forEach(r => {
        const k = r.querySelector(".mcpf-k").value;
        if (bang[k]) r.querySelector(".mcpf-v").value = bang[k];
      });
      capNhatGoiY();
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
        const trong = Array.from(box().querySelectorAll(".mcpf-v")).find(i => !i.value);
        if (trong) { $("#mfNangCao").open = true; trong.focus(); }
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

    function baoKq(mau, tieu, chu) {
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
          if (current) dangOauth = current.auth === "oauth";
        } catch (e) { /* keep the last known state until the connection can be read */ }
      };
      try {
        const updated = await postJson("/mcp/update", { id: editId, auth: "oauth" });
        if (!updated || updated.ok === false) {
          throw new Error((updated && updated.error) || window.t("cs.cn_error_low"));
        }
        dangOauth = true;
        const r = await postJson("/connect/oauth/start", { id: editId });
        if (!r || r.ok === false) {
          // A failed start may restore header auth, or retain OAuth when a token already
          // exists. Follow the server's resulting state before the user saves again.
          if (r && r.auth) dangOauth = r.auth === "oauth";
          else await syncAuth();
          if (w) w.close();
          baoKq("do", window.t("cs.cn_signin_fail"), (r && r.error) || window.t("cs.cn_error_low"));
          return;
        }
        if (w) w.location = r.url; else window.open(r.url, "_blank");
        if (openOauthPaste(el, r)) return;
        baoKq("tin", window.t("cs.cn_oauth_after"), "");
        // Quay lại tab này sau khi đăng nhập xong thì tự kiểm tra lại, khỏi bắt bấm Lưu lần nữa.
        window.addEventListener("focus", async () => {
          let t2;
          try { t2 = await postJson("/connect/test", { id: editId }); } catch (e) { t2 = null; }
          if (t2 && t2.ok) {
            baoKq("tin", window.t("cs.mf_ok", { so: t2.tools || 0 }), "");
            chan.querySelector("#mfLuu").textContent = window.t("common.close");
            chan.querySelector("#mfLuu").onclick = () => { closeConnModal(); renderConnect(el); };
          }
        }, { once: true });
      } catch (e) {
        await syncAuth();
        if (w) w.close();
        baoKq("do", window.t("cs.cn_signin_fail"), String(e));
      }
    }

    const luu = $("#mfLuu"), err = $("#mfErr");
    // The probe verdict drives the Connect button only while the owner left Advanced alone and the link is unchanged.
    const followProbe = () => !server && do_ && !($("#mfNangCao") && $("#mfNangCao").open)
      && kieu === "url" && $("#mfUrl").value.trim() === do_.url;
    luu.onclick = async () => {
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
      if (dangOauth && kieu !== "url") {
        err.textContent = window.t("cs.mf_oauth_origin_locked"); return;
      }
      const body = { name: name, transport: kieu === "url" ? $("#mfGiao").value : "stdio" };
      const dong = docDong().filter(x => x.k);
      const bang = {};
      for (const x of dong) {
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
        if (dangOauth) {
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
        body.auth = dangOauth ? "oauth" : "header"; body.headers = bang;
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
      luu.disabled = true; luu.textContent = window.t("settings.saving");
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
        luu.disabled = false; luu.textContent = window.t(saveLabelKey);
        err.textContent = (r && r.error) || window.t("app.err_cap"); return;
      }
      savedEndpointUrl = body.url || "";
      if (signInTab) {
        // The probe already saw the 401 and the sign-in metadata: no test, no red "could not connect", straight in.
        luu.disabled = false; luu.textContent = window.t(saveLabelKey);
        await startOAuthSignIn(signInTab === "blocked" ? null : signInTab);
        return;
      }
      luu.textContent = window.t("cs.cn_testing");
      let t;
      try { t = await postJson("/connect/test", { id: editId }); } catch (e) { t = { ok: false, error: String(e) }; }
      try { await postJson("/connect/health/check", { id: editId }); } catch (e) { /* chỉ để đèn đổi màu */ }
      luu.disabled = false; luu.textContent = window.t(saveLabelKey);
      if (t && t.ok) {
        baoKq("tin", window.t("cs.mf_ok", { so: t.tools || 0 }), "");
        chan.querySelector("#mfLuu").textContent = window.t("common.close");
        chan.querySelector("#mfLuu").onclick = () => { closeConnModal(); renderConnect(el); };
        return;
      }
      // Server trả 401 = đòi đăng nhập OAuth (chuẩn MCP Authorization, như Claude/ChatGPT tự làm).
      // Form này mặc định auth=header nên trước đây không có đường nào mở trang đăng nhập.
      const canOauth = kieu === "url" && /\b401\b|unauthori[sz]ed/i.test((t && t.error) || "");
      baoKq("do", window.t("cs.mf_fail_head"), ((t && t.error) || "") + " "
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

  // ---- Trang Kênh Admin (0.85.0): mỗi kênh một tab ----
  // Admin channels: the OWNER talks to Javis from a chat app, with dashboard rights. Bots answering CUSTOMERS live on
  // the Chatbot page (the two were confused once). Every tab, one shape, fixing what tripped people before:
  //   - an On/Off SWITCH at the top acting at once (the old tick needed Save, next to a "Save & enable" button);
  //   - the status (coloured label + the next thing to do) right under the channel name;
  //   - two numbered steps, 1. Connect, 2. Who may use it; Save at the END, saying what it does.
  // One column, buttons last: a settings page must read on a phone.
  const ADMIN_CH = [
    { key: "telegram", set: "telegram", api: "/telegram", title: "Telegram",
      fields: [["token", true, "123456:ABC..."]], allowKey: "chat_id", openAllow: true },
    { key: "zalo", set: "zalo_bot", api: "/zalo-bot", title: "Zalo",
      fields: [["token", true, "123456789:abc-xyz"]], allowKey: "chat_id", queue: true },
    { key: "lark", set: "lark", api: "/lark", title: "Lark / Feishu", tab: "Lark", guide: "lark",
      fields: [["domain", "select", ["lark", "feishu"]], ["app_id", false, "cli_a1b2c3..."], ["app_secret", true, ""]],
      allowKey: "allow", queue: true },
    { key: "discord", set: "discord", api: "/discord", title: "Discord", guide: "discord",
      fields: [["bot_token", true, "MTIz..."]], allowKey: "allow", queue: true },
    { key: "slack", set: "slack", api: "/slack", title: "Slack", guide: "slack",
      fields: [["bot_token", true, "xoxb-..."], ["app_token", true, "xapp-..."]], allowKey: "allow", queue: true },
    { key: "whatsapp", set: "whatsapp", api: "/whatsapp", title: "WhatsApp", guide: "whatsapp",
      fields: [["phone_number_id", false, "123456789012345"], ["access_token", true, "EAA..."], ["app_secret", true, ""]],
      allowKey: "allow", queue: true, webhook: true },
  ];
  // Hướng dẫn mở đúng bản theo ngôn ngữ giao diện: tiếng Việt ở docs/, mọi thứ tiếng khác ở docs/en/.
  const DOC_GUIDE = { slack: "29-slack-whatsapp.md", whatsapp: "29-slack-whatsapp.md",
                      discord: "30-discord-lark.md", lark: "30-discord-lark.md" };
  const docGuideUrl = (k) => "https://git.javisos.com/javis-os/blob/docs/"
    + ((window.JavisI18n && window.JavisI18n.lang() === "vi") ? "" : "en/") + DOC_GUIDE[k];
  const ACH_TAB_KEY = "javis.adminChannelTab";
  // Khoá viết rõ từng cái (không ghép chuỗi) để bộ soát i18n thấy được khoá nào đang dùng.
  const ACH_PILL = { setup: "ach.pill_setup", off: "ach.pill_off", run: "ach.pill_run",
                     start: "ach.pill_start", err: "ach.pill_err", stop: "ach.pill_stop" };

  // Trạng thái chung từ bốn hình dạng endpoint khác nhau (Telegram, Zalo, kênh OwnerChannel).
  function achState(def, d) {
    d = d || {};
    const configured = (def.key === "telegram" || def.key === "zalo") ? !!d.token_set : !!d.configured;
    let state = "stop";
    if (!configured) state = "setup";
    else if (!d.enabled) state = "off";
    else if (d.status === "polling") state = "run";
    else if (d.status === "starting") state = "start";
    else if (d.status === "error" || d.status === "conflict") state = "err";
    return { state, configured, on: !!d.enabled, ids: d.chat_ids || d.allow_ids || [], d };
  }

  // Một câu nói việc cần làm tiếp, theo trạng thái. Trả HTML (có icon).
  function achLine(def, st) {
    const d = st.d;
    const tr = (k, p) => esc(window.t(k, p));
    let line;
    if (st.state === "setup") line = ic("circle", { cls: "ic-dim" }) + " " + tr("ach.st_setup_line");
    else if (st.state === "off") line = ic("circle", { cls: "ic-dim" }) + " " + tr("ach.st_off_line");
    else if (st.state === "start") line = ic("loader", { cls: "ic-spin" }) + " " + tr("cs.ch_st_starting");
    else if (st.state === "err") {
      line = WARN_ICON + " " + (d.status === "conflict"
        ? "409: " + esc(d.last_error || window.t("cs.ch_tg_st_conflict")) + " " + tr("cs.ch_tg_st_conflict2")
        : tr("cs.ch_st_boterr") + " " + esc(d.last_error || ""));
    } else if (st.state === "run") {
      const n = st.ids.length;
      const who = n ? tr("cs.ch_n_ids", { count: n })
        : (def.openAllow ? "<b>" + tr("cs.ch_st_everyone") + "</b>" : tr("cs.ch_zl_st_noallow"));
      line = ic("circle", { cls: "ic-fill ic-ok" }) + " " + tr("ach.st_run_line")
        + (d.bot_name ? " (" + esc(d.bot_name) + ")" : "") + " - " + who + ".";
    } else line = ic("circle", { cls: "ic-dim" }) + " " + tr("cs.ch_st_stopped");
    // Lỗi danh tính thường CHÍNH LÀ lỗi bot (token sai): chỉ thêm dòng khi nó nói điều khác.
    if (d.loi_danh_tinh && d.loi_danh_tinh !== d.last_error) line += "<br>" + WARN_ICON + " " + esc(d.loi_danh_tinh);
    else if (st.state !== "err" && d.last_error && st.on) line += "<br>" + WARN_ICON + " " + esc(d.last_error);
    return line;
  }

  async function achFetch(def) {
    try { return await (await fetch(def.api + "/status")).json(); } catch (e) { return null; }
  }

  async function renderChannels(el) {
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    const [s, ...stats] = await Promise.all([freshSettings(), ...ADMIN_CH.map(achFetch)]);
    const state = {};
    ADMIN_CH.forEach((def, i) => { state[def.key] = achState(def, stats[i]); });
    let cur = "";
    try { cur = localStorage.getItem(ACH_TAB_KEY) || ""; } catch (e) {}
    if (!ADMIN_CH.some(c => c.key === cur)) {
      // Lần đầu: mở kênh đang chạy (hoặc đang lỗi) đầu tiên, không thì Telegram.
      const live = ADMIN_CH.find(c => ["run", "err", "start"].includes(state[c.key].state));
      cur = live ? live.key : "telegram";
    }
    el.innerHTML = `
      <div class="ach">
        <div class="ach-intro">${infoPair(`${esc(window.t("ach.intro"))} <a href="#" data-ach-go="chatbots">${esc(window.t("ach.intro_link"))} →</a>`)}</div>
        <div class="ach-tabs" role="tablist" aria-label="${esc(t("page.channels.title"))}">
          ${ADMIN_CH.map(c => `<button type="button" role="tab" id="ach-tab-${c.key}" data-ach-tab="${c.key}"
            aria-controls="ach-panel" aria-selected="${c.key === cur}" tabindex="${c.key === cur ? 0 : -1}">
            ${Icons.kenh(c.key, { size: "18px" })}<span>${esc(c.tab || c.title)}</span><i class="ach-dot st-${state[c.key].state}" aria-hidden="true"></i></button>`).join("")}
        </div>
        <section id="ach-panel" class="ach-panel" role="tabpanel" tabindex="0"></section>
        <div class="ach-opt"><label for="achTrace"><input type="checkbox" id="achTrace"${(s.chat || {}).tool_trace === true ? " checked" : ""}> ${esc(t("ach.tool_trace"))}</label>${infoBtn()}</div>
        ${infoBody(esc(t("ach.tool_trace_h")))}
      </div>`;
    el.querySelector("#achTrace").onchange = async (e) => {   // #1893
      const c = e.target, ok = (await saveSetting("chat", { tool_trace: c.checked })).ok;
      if (!ok) c.checked = !c.checked;
      toast(t(ok ? "ach.tool_trace_saved" : "ach.tool_trace_fail"), !ok);
    };
    const go = el.querySelector("[data-ach-go]");
    if (go) go.onclick = (e) => { e.preventDefault(); navigateTo("chatbots"); };
    const keys = ADMIN_CH.map(c => c.key);
    const panel = el.querySelector("#ach-panel");
    const select = (key, focus) => {
      cur = key;
      try { localStorage.setItem(ACH_TAB_KEY, key); } catch (e) {}
      el.querySelectorAll("[data-ach-tab]").forEach(b => {
        const on = b.dataset.achTab === key;
        b.setAttribute("aria-selected", String(on));
        b.tabIndex = on ? 0 : -1;
        if (on && focus) { b.focus({ preventScroll: true }); b.scrollIntoView({ block: "nearest", inline: "nearest" }); }
        // Lần vẽ đầu trên điện thoại: tab đã nhớ có thể nằm khuất bên phải. Cuộn RIÊNG thanh tab,
        // không cuộn cả trang.
        // Lúc này trang còn nằm trong hiệu ứng chuyển trang, chưa hiện ra, nên thanh tab rộng 0 và
        // mọi phép đo đều bằng 0. Chờ đúng lúc nó có kích thước thật rồi mới cuộn, một lần.
        if (on && !focus) {
          const bar = b.parentElement;
          const reveal = () => {
            if (!bar.clientWidth) return false;
            const off = b.getBoundingClientRect().left - bar.getBoundingClientRect().left;
            if (off < 0 || off + b.offsetWidth > bar.clientWidth) bar.scrollLeft += off - 12;
            return true;
          };
          if (!reveal() && window.ResizeObserver) {
            const ro = new ResizeObserver(() => { if (reveal()) ro.disconnect(); });
            ro.observe(bar);
          }
        }
      });
      panel.setAttribute("aria-labelledby", "ach-tab-" + key);
      achPanel(panel, ADMIN_CH.find(c => c.key === key), s, state, el);
    };
    el.querySelectorAll("[data-ach-tab]").forEach(btn => {
      btn.onclick = () => select(btn.dataset.achTab, true);
      btn.onkeydown = e => {
        const i = keys.indexOf(btn.dataset.achTab);
        const next = e.key === "ArrowRight" ? (i + 1) % keys.length
          : e.key === "ArrowLeft" ? (i + keys.length - 1) % keys.length
          : e.key === "Home" ? 0 : e.key === "End" ? keys.length - 1 : -1;
        if (next >= 0) { e.preventDefault(); select(keys[next], true); }
      };
    });
    select(cur, false);
  }

  function achPanel(panel, def, s, stateMap, root) {
    const c = s[def.set] || {};
    const st = stateMap[def.key];
    const id = (f) => `ach_${def.key}_${f}`;
    const tr = (k, p) => esc(window.t(k, p));
    const lbl = (f) => window.t(`ach.${def.key}_${f}`);
    const fields = def.fields.map(([f, kind, ph]) => {
      if (kind === "select") {
        const v = c[f] || ph[0];
        return `<label class="js-lbl" for="${id(f)}">${esc(lbl(f))}</label>
          <select class="js-input" id="${id(f)}">${ph.map(o => `<option value="${o}" ${o === v ? "selected" : ""}>${esc(window.t(`ach.${def.key}_${f}_${o}`))}</option>`).join("")}</select>`;
      }
      const secret = kind === true;
      const isSet = secret && !!(c[f + "_set"] || (f === "token" && c.token_set));
      const val = secret ? "" : esc(c[f] || "");
      const pholder = esc(isSet ? window.t("ach.secret_keep") : ph);
      return `<label class="js-lbl" for="${id(f)}">${esc(lbl(f))}${isSet ? ' <span class="ach-saved">' + ic("check") + " " + tr("ach.saved_badge") + "</span>" : ""}</label>
        <input class="js-input" id="${id(f)}" ${secret ? SECRET_ATTRS : 'type="text" autocomplete="off" spellcheck="false"'} value="${val}" placeholder="${pholder}">`;
    }).join("");
    const guideLink = DOC_GUIDE[def.guide]
      ? ` <a href="${docGuideUrl(def.guide)}" target="_blank" rel="noopener">${tr("cs.oc_guide_link")} ↗</a>` : "";
    const allowVal = def.allowKey === "chat_id" ? (c.chat_id || "") : (c.allow || "");
    panel.innerHTML = `
      <div class="ach-card">
        <div class="ach-head">
          <div class="ach-name">${Icons.kenh(def.key, { size: "26px" })}<b>${esc(def.title)}</b>${infoBtn()}
            <span class="ach-pill st-${st.state}" id="${id("pill")}">${esc(window.t(ACH_PILL[st.state]))}</span></div>
          <label class="ach-switch" title="${tr("ach.switch_title")}">
            <input type="checkbox" role="switch" id="${id("on")}" ${st.on ? "checked" : ""}>
            <span class="ach-track" aria-hidden="true"></span>
            <span class="ach-sw-lbl">${tr("ach.switch_label")}</span>
          </label>
        </div>
        <div class="ach-status" id="${id("status")}" role="status">${achLine(def, st)}</div>
        ${infoBody(tr(`ach.${def.key}_intro`))}

        <div class="ach-step">
          <h4><span class="ach-num">1</span>${tr("ach.step_connect")}${infoBtn()}</h4>
          ${infoBody(tr(`ach.${def.key}_guide`) + guideLink)}
          ${fields}
          ${def.webhook ? `<div class="ach-hook" id="${id("hook")}"></div>` : ""}
        </div>

        <div class="ach-step">
          <h4><span class="ach-num">2</span>${tr("ach.step_who")}${infoBtn()}</h4>
          ${infoBody(tr(`ach.${def.key}_who`))}
          <label class="js-lbl" for="${id("allow")}">${esc(lbl("allow"))}</label>
          <input class="js-input" id="${id("allow")}" value="${esc(allowVal)}" placeholder="${esc(window.t(`ach.${def.key}_allow_ph`))}" autocomplete="off" spellcheck="false">
          ${def.key === "telegram" ? `<label class="js-lbl" for="${id("owner")}">${tr("ach.telegram_owner")}${infoBtn()}</label>
          <select class="js-input" id="${id("owner")}">${[""].concat(String(allowVal || "").split(/[\s,]+/).filter(Boolean)).map(v =>
            `<option value="${esc(v)}" ${v === (c.owner_chat_id || "") ? "selected" : ""}>${esc(v || window.t("ach.telegram_owner_auto"))}</option>`).join("")}</select>
          ${infoBody(tr("ach.telegram_owner_hint"))}` : ""}
          <div id="${id("cho")}"></div>
        </div>

        <div class="ach-actions">
          <button class="gcard-btn ghost" id="${id("test")}">${tr("cs.ch_send_test")}</button>
          <button class="gcard-btn ach-primary" id="${id("save")}">${tr(st.on ? "ach.save_on" : "ach.save_off")}</button>
        </div>
        <div class="ach-msg" id="${id("msg")}" role="status"></div>
      </div>`;

    const $id = (f) => document.getElementById(id(f));
    const msg = $id("msg");
    const sw = $id("on");

    function paint(stNew) {
      stateMap[def.key] = stNew;
      const pill = $id("pill");
      if (!pill) return;                       // đã sang tab khác
      pill.className = "ach-pill st-" + stNew.state;
      pill.textContent = window.t(ACH_PILL[stNew.state]);
      $id("status").innerHTML = achLine(def, stNew);
      sw.checked = stNew.on;
      $id("save").textContent = window.t(stNew.on ? "ach.save_on" : "ach.save_off");
      // Gửi tin thử chỉ có nghĩa khi kênh đang chạy: bấm lúc khác thì chỉ nhận về một câu lỗi.
      const test = $id("test");
      test.disabled = stNew.state !== "run";
      test.title = test.disabled ? window.t("ach.test_need_run") : "";
      const dot = root.querySelector(`#ach-tab-${def.key} .ach-dot`);
      if (dot) dot.className = "ach-dot st-" + stNew.state;
      // Hàng chờ ghép nối: người lạ nhắn cho bot thì hiện ở đây kèm TÊN và MÃ để chủ đối chiếu.
      const cho = $id("cho");
      const q = (def.queue && stNew.d.cho) || [];
      cho.innerHTML = q.length
        ? '<div class="ach-queue"><b>' + tr("cs.ch_zl_wait_head") + "</b>" +
          q.map(g => `<div class="zl-cho" data-cid="${esc(g.chat_id)}">
              <div><b>${esc(g.ten || g.chat_id)}</b> <span class="dim">${tr("cs.ch_zl_code")} ${esc(g.ma)}</span></div>
              <div class="dim">${tr("cs.ch_zl_sent_n", { count: Number(g.lan) || 1 })} ${tr("cs.ch_zl_verify")}</div>
              <div class="js-actions"><button class="gcard-btn zl-ok">${tr("cs.ch_zl_allow")}</button><button class="gcard-btn ghost zl-bo">${tr("cs.ch_zl_skip")}</button></div>
            </div>`).join("") + "</div>"
        : "";
      cho.querySelectorAll(".zl-cho").forEach(n => {
        const cid = n.dataset.cid;
        const send = async (on) => {
          const f = new FormData(); f.append("chat_id", cid); f.append("on", on ? "1" : "0");
          try { await fetch(def.api + "/allow", { method: "POST", body: f }); } catch (e) {}
          const inp = $id("allow");
          if (on && inp) inp.value = inp.value ? inp.value + ", " + cid : cid;
          refresh();
        };
        n.querySelector(".zl-ok").onclick = () => send(true);
        n.querySelector(".zl-bo").onclick = () => send(false);
      });
      const hook = $id("hook");
      const d = stNew.d;
      if (hook && d.webhook_url) {
        hook.innerHTML = `<b>${tr("cs.oc_wa_hook_url")}</b> <code>${esc(d.webhook_url)}</code><br>`
          + `<b>${tr("cs.oc_wa_hook_token")}</b> <code>${esc(d.verify_token || "")}</code><br>`
          + tr("cs.oc_wa_hook_field")
          + (d.https ? "" : "<br>" + WARN_ICON + " " + tr("cs.oc_wa_need_https"));
      }
    }

    async function refresh() {
      const d = await achFetch(def);
      if (!d) return;
      const stNew = achState(def, d);
      paint(stNew);
      // "Đã lưu, đang khởi động…" chỉ đúng trong lúc chờ. Kênh đã chạy hoặc đã lỗi thì dòng trạng
      // thái phía trên nói rồi, để câu cũ nằm lại là hai câu mâu thuẫn nhau.
      if (msg.dataset.cho === "1" && stNew.state !== "start") { msg.textContent = ""; msg.dataset.cho = ""; }
    }
    paint(st);

    // Gom dữ liệu form. Ô bí mật để trống = giữ cái đã lưu (server cũng hiểu như vậy).
    function collect() {
      const data = {};
      def.fields.forEach(([f, kind]) => {
        const v = $id(f).value.trim();
        if (v || kind !== true) data[f] = v;
      });
      data[def.allowKey] = $id("allow").value.trim();
      // 0.186.0: the owner's own Telegram chat, where reports without a chat of their own go.
      if (def.key === "telegram" && $id("owner")) data.owner_chat_id = $id("owner").value.trim();
      return data;
    }
    // Trường bắt buộc còn trống mà chưa từng lưu: nói tên trường thay vì để server báo chung chung.
    function missingField(data) {
      for (const [f, kind] of def.fields) {
        if (kind === "select") continue;
        const saved = kind === true && !!(c[f + "_set"] || (f === "token" && c.token_set));
        if (!data[f] && !saved && !(kind === false && c[f])) return f;
      }
      return "";
    }

    $id("save").onclick = async () => {
      const data = collect();
      const miss = missingField(data);
      if (miss) {
        msg.innerHTML = WARN_ICON + " " + tr("ach.need_field", { field: lbl(miss) });
        $id(miss).focus();
        return;
      }
      data.enabled = true;
      msg.textContent = window.t("settings.saving");
      const r = await saveSetting(def.set, data);
      if (!r.ok) { msg.innerHTML = WARN_ICON + " " + tr("cs.ch_save_err"); return; }
      // Bí mật vừa lưu: dọn ô nhập để giá trị không nằm lại trên màn hình, đánh dấu "đã lưu".
      def.fields.forEach(([f, kind]) => { if (kind === true && data[f]) { c[f + "_set"] = true; if (f === "token") c.token_set = true; $id(f).value = ""; $id(f).placeholder = window.t("ach.secret_keep"); } });
      msg.innerHTML = OK_ICON + " " + tr("cs.ch_saved_starting");
      msg.dataset.cho = "1";
      paint(achState(def, Object.assign({}, stateMap[def.key].d, { enabled: true, status: "starting",
        token_set: true, configured: true })));
      setTimeout(refresh, 1800);
      setTimeout(refresh, 5000);
    };

    sw.onchange = async () => {
      const want = sw.checked;
      if (want && !stateMap[def.key].configured) {
        sw.checked = false;
        msg.innerHTML = WARN_ICON + " " + tr("ach.need_connect_first");
        const first = def.fields.find(([, k]) => k !== "select");
        if (first) $id(first[0]).focus();
        return;
      }
      sw.disabled = true;
      msg.textContent = window.t("settings.saving");
      const r = await saveSetting(def.set, { enabled: want });
      sw.disabled = false;
      if (!r.ok) { sw.checked = !want; msg.innerHTML = WARN_ICON + " " + tr("cs.ch_save_err"); return; }
      msg.innerHTML = OK_ICON + " " + tr(want ? "ach.turned_on" : "ach.turned_off");
      msg.dataset.cho = want ? "1" : "";
      paint(achState(def, Object.assign({}, stateMap[def.key].d, { enabled: want, status: want ? "starting" : "stopped" })));
      setTimeout(refresh, 1800);
    };

    $id("test").onclick = async () => {
      msg.textContent = window.t("cs.ch_sending_test");
      try {
        const r = await (await fetch(def.api + "/test", { method: "POST" })).json();
        msg.innerHTML = r.ok
          ? (r.total > 1 ? `${OK_ICON} ${tr("cs.ch_test_sent_n", { sent: Number(r.sent) || 0, tong: Number(r.total) || 0 })}` + (r.error ? " " + tr("app.err_cap") + ": " + esc(r.error) : "") : OK_ICON + " " + tr("cs.ch_test_sent"))
          : Icons.warn(r.error || window.t("cs.ch_no_bot_cfg"));
      } catch (e) { msg.innerHTML = WARN_ICON + " " + tr("cs.ch_net_err"); }
    };
  }

  // "Forgot your current password?" under the change-password form (owner 2026-11-20). Changing a password needs the
  // current one, so the way back starts on the machine: on a Windows / Mac install seen from that same computer the
  // button reveals reset-auth.bat / reset-auth.command in Explorer / Finder (revealed, never run from here); anywhere
  // else (VPS, Docker, the desktop opened from a phone) the same label opens the steps in the (i) popup.
  async function renderForgot(box) {
    if (!box) return;
    let h = {};
    try { h = await (await fetch("/auth/reset-help")).json(); } catch (e) { h = {}; }
    if (!document.body.contains(box)) return;
    const label = t("cs.ac_forgot");
    const file = h.file || "";
    const J = window.JavisInfo || { pair: (html) => '<div class="info-body">' + html + "</div>" };
    const li = (k, p) => "<li>" + esc(t(k, p)) + "</li>";
    if (h.can_open) {
      box.innerHTML = `<div class="ac-forgot-row"><button type="button" class="ac-forgot-btn" id="acForgotOpen">${ic("folder-open")}<span>${esc(label)}</span></button>${infoBtn()}</div>`
        + infoBody("<ol class=\"ac-forgot-steps\">" + li("cs.ac_forgot_desk1", { file }) + li("cs.ac_forgot_desk2") + li("cs.ac_forgot_desk3") + "</ol>")
        + '<div class="gcard-meta" id="acForgotStatus" role="status"></div>';
      const st = document.getElementById("acForgotStatus");
      document.getElementById("acForgotOpen").onclick = async () => {
        st.textContent = t("common.loading");
        try {
          const r = await (await fetch("/auth/reset-help/open", { method: "POST" })).json();
          st.innerHTML = r.ok ? OK_ICON + " " + esc(t("cs.ac_forgot_opened", { file: r.file || file }))
            : Icons.warn(r.error || t("cs.ac_err_dot"));
        } catch (e) { st.innerHTML = WARN_ICON + " " + esc(t("cs.ch_net_err")); }
      };
      return;
    }
    const steps = h.kind === "docker"
      ? J.pair("<ol class=\"ac-forgot-steps\">" + li("cs.ac_forgot_docker1") + li("cs.ac_forgot_docker2") + li("cs.ac_forgot_docker3") + "</ol>", label)
      : h.kind === "linux"
        ? J.pair("<ol class=\"ac-forgot-steps\">" + li("cs.ac_forgot_linux1") + li("cs.ac_forgot_linux2") + li("cs.ac_forgot_linux3") + "</ol>", label)
        : J.pair("<ol class=\"ac-forgot-steps\">" + li("cs.ac_forgot_far1", { file }) + li("cs.ac_forgot_desk2") + li("cs.ac_forgot_desk3") + "</ol>", label);
    box.innerHTML = '<div class="ac-forgot-row">' + steps + "</div>";
  }

  // ---- Trang Tài khoản: workspace + đăng nhập ----
  async function renderAccount(el) {
    // Team members (2026-11-30): their own name, role, password and sign-out, nothing of the owner's account.
    if (window.JavisMember && window.JavisTeamMembers) return window.JavisTeamMembers.renderMemberAccount(el);
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    const s = await freshSettings();
    const auth = s.auth || {};
    // 2026-11-09 (owner): Security has its own tab: account state, 2FA, devices signed in, sign-in history.
    let acTab = "account";
    try { const k = localStorage.getItem(AC_TAB_KEY); if (k === "security" || k === "members") acTab = k; } catch (e) {}
    el.innerHTML = `
      <div class="ach ac-page">
      <div class="ach-tabs tabs-top" role="tablist" aria-label="${esc(t("page.account.label"))}">
        <button type="button" role="tab" data-ac-tab="account" aria-controls="acPanelAccount" aria-selected="${acTab === "account"}" tabindex="${acTab === "account" ? 0 : -1}">${ic("user")}<span>${esc(t("sec.tab_account"))}</span></button>
        <button type="button" role="tab" data-ac-tab="security" aria-controls="acPanelSecurity" aria-selected="${acTab === "security"}" tabindex="${acTab === "security" ? 0 : -1}">${ic("shield")}<span>${esc(t("sec.tab_security"))}</span><i class="ach-dot" id="secTabDot" aria-hidden="true"></i></button>
        <button type="button" role="tab" data-ac-tab="members" aria-controls="acPanelMembers" aria-selected="${acTab === "members"}" tabindex="${acTab === "members" ? 0 : -1}">${ic("users")}<span>${esc(t("tm.tab"))}</span></button>
      </div>
      <div id="acPanelMembers" role="tabpanel" ${acTab === "members" ? "" : "hidden"}></div>
      <div id="acPanelAccount" role="tabpanel" ${acTab === "account" ? "" : "hidden"}>
      <div class="cview-section">
        <h3>Workspace</h3>
        <div class="gcard" style="max-width:560px">
          <label class="js-lbl">${esc(window.t("cs.ac_ws_name"))}</label>
          <input class="js-input" id="acWs" value="${esc(s.workspace_name || "Javis OS")}">
          <button class="gcard-btn" id="acWsSave">${esc(window.t("common.save"))}</button>
          <div class="gcard-meta" id="acWsStatus"></div>
        </div>
      </div>
      <div class="cview-section">
        <h3>${esc(window.t("cs.ac_login_head"))}</h3>
        <div class="gcard" style="max-width:560px">
          <div class="gcard-meta" id="acAuthMeta">${auth.has_password ? ic("lock") + " " + esc(window.t("cs.ac_pw_set")) + " <b>" + esc(auth.username || "admin") + "</b>" : esc(window.t("cs.ac_pw_none"))}</div>
          <form class="cred-form" onsubmit="return false">
          <label class="js-lbl">${esc(window.t("common.account"))}</label><input class="js-input" id="acUser" value="${esc(auth.username || "")}" placeholder="${esc(window.t("cs.ac_user_ph"))}" autocomplete="username">
          ${auth.has_password ? '<label class="js-lbl">' + esc(window.t("cs.ac_cur_pw")) + '</label><input class="js-input" id="acCur" type="password" placeholder="' + esc(window.t("cs.ac_cur_pw_ph")) + '" autocomplete="current-password">' : ""}
          <label class="js-lbl">${esc(window.t(auth.has_password ? "cs.ac_new_pw" : "cs.ac_pw"))}</label><input class="js-input" id="acPass" type="password" autocomplete="new-password" placeholder="${esc(window.t(auth.has_password ? "cs.ac_new_pw_ph" : "cs.ac_pw_ph"))}">
          <label class="js-lbl">${esc(window.t(auth.has_password ? "cs.ac_new_pw2" : "cs.ac_pw2"))}</label><input class="js-input" id="acPass2" type="password" autocomplete="new-password" placeholder="${esc(window.t("cs.ac_pw2_ph"))}">
          </form>
          <div class="js-actions">
            <button class="gcard-btn" id="acSave">${esc(window.t(auth.has_password ? "cs.ac_change_pw" : "cs.ac_set_pw"))}</button>
            ${auth.has_password ? '<button class="gcard-btn ghost" id="acLogout">' + esc(window.t("cs.ac_logout")) + '</button><button class="gcard-btn ghost" id="acDisable">' + esc(window.t("cs.ac_disable")) + '</button>' : ""}
          </div>
          <div class="gcard-meta" id="acStatus"></div>
          ${auth.has_password ? '<div class="ac-forgot" id="acForgot"></div>' : ""}
        </div>
      </div>
      </div>
      <div id="acPanelSecurity" role="tabpanel" ${acTab === "security" ? "" : "hidden"}>
        <div class="cview-section">
          <div class="gcard sec-card" style="max-width:560px" id="secOverview"><div class="gcard-meta pg-loading">${esc(t("common.loading"))}</div></div>
        </div>
        ${auth.has_password ? `
        <div class="cview-section">
          <h3>${esc(window.t("cs.ac_2fa_head"))} <span style="opacity:.5">${esc(window.t("cs.ac_2fa_sub"))}</span></h3>
          <div class="gcard tfa-card" style="max-width:560px" id="tfaCard">
            <div class="gcard-meta" id="tfaHead">${esc(window.t("settings.checking"))}</div>
            <div id="tfaBody"></div>
            <div class="gcard-meta" id="tfaStatus"></div>
          </div>
        </div>` : ""}
        <div class="cview-section">
          <h3 id="secDevHead">${esc(t("sec.devices_head"))}${infoBtn()}</h3>
          ${infoBody(esc(t("sec.devices_info")))}
          <div class="gcard" style="max-width:560px">
            <div id="secSessions" class="sec-list"></div>
            <div class="js-actions"><button class="gcard-btn ghost" id="secRevokeOthers">${esc(t("sec.revoke_others"))}</button></div>
            <div class="gcard-meta" id="secSessStatus"></div>
          </div>
        </div>
        <div class="cview-section">
          <h3>${esc(t("sec.log_head"))}${infoBtn()}</h3>
          ${infoBody(esc(t("sec.log_info")))}
          <div class="gcard" style="max-width:560px">
            <div class="sec-filters" role="group" aria-label="${esc(t("sec.log_head"))}">
              ${[["all", t("sec.filter_all")], ["login", t("sec.filter_login")], ["change", t("sec.filter_change")], ["warn", t("sec.filter_warn")]].map(([f, label]) => `<button type="button" class="sec-chip" data-sec-filter="${f}" aria-pressed="${f === "all"}">${esc(label)}</button>`).join("")}
            </div>
            <div id="secLog" class="sec-list"></div>
          </div>
        </div>
      </div>
      </div>`;
    el.querySelectorAll("[data-ac-tab]").forEach(b => {
      b.onclick = () => {
        const key = b.dataset.acTab;
        try { localStorage.setItem(AC_TAB_KEY, key); } catch (e) {}
        el.querySelectorAll("[data-ac-tab]").forEach(x => {
          const on = x.dataset.acTab === key;
          x.setAttribute("aria-selected", String(on));
          x.tabIndex = on ? 0 : -1;
        });
        document.getElementById("acPanelAccount").hidden = key !== "account";
        document.getElementById("acPanelSecurity").hidden = key !== "security";
        document.getElementById("acPanelMembers").hidden = key !== "members";
        if (key === "security") renderSecurity();
        if (key === "members" && window.JavisTeamMembers) window.JavisTeamMembers.renderOwnerPanel(document.getElementById("acPanelMembers"));
      };
    });
    renderSecurity();
    if (acTab === "members" && window.JavisTeamMembers) window.JavisTeamMembers.renderOwnerPanel(document.getElementById("acPanelMembers"));
    renderForgot(document.getElementById("acForgot"));
    const wsStatus = document.getElementById("acWsStatus");
    document.getElementById("acWsSave").onclick = async () => {
      wsStatus.textContent = window.t("settings.saving");
      const r = await saveSetting("general", { workspace_name: document.getElementById("acWs").value.trim() });
      wsStatus.innerHTML = r.ok ? OK_ICON + " " + esc(window.t("cs.ac_saved")) : WARN_ICON + " " + esc(window.t("cs.ac_err_dot"));
      const wn = document.getElementById("workspaceName"); if (wn) wn.textContent = document.getElementById("acWs").value.trim() || "Javis OS";
    };
    const acStatus = document.getElementById("acStatus");
    // HAI đường, đừng gộp: /auth/setup là đường CÔNG KHAI cho lần đầu tạo admin và nó TỪ CHỐI
    // khi đã có tài khoản, nên gọi nó để đổi mật khẩu là bấm Lưu mà không có gì xảy ra (lỗi
    // 0.28.2 trở về trước). Đã có tài khoản thì đi /auth/password, kèm mật khẩu hiện tại.
    document.getElementById("acSave").onclick = async () => {
      const user = document.getElementById("acUser").value.trim() || "admin";
      const pass = document.getElementById("acPass").value;
      // Owner 2026-11-09: the new password is typed twice, so one typo cannot lock the owner out.
      const pass2 = document.getElementById("acPass2").value;
      const curEl = document.getElementById("acCur");
      if (auth.has_password) {
        const cur = curEl ? curEl.value : "";
        if (!cur) { acStatus.innerHTML = WARN_ICON + " " + esc(window.t("cs.ac_need_cur")); return; }
        if (pass && pass.length < 8) { acStatus.innerHTML = WARN_ICON + " " + esc(window.t("cs.ac_pw_min_new")); return; }
        if (pass !== pass2) { acStatus.innerHTML = WARN_ICON + " " + esc(window.t("cs.ac_pw_mismatch")); return; }
        if (!pass && user === (auth.username || "")) { acStatus.innerHTML = WARN_ICON + " " + esc(window.t("cs.ac_nochange")); return; }
        acStatus.textContent = window.t("settings.saving");
        const fd = new FormData();
        fd.append("current_password", cur); fd.append("username", user);
        if (pass) fd.append("password", pass);
        try {
          const r = await (await fetch("/auth/password", { method: "POST", body: fd })).json();
          if (!r.ok) { acStatus.innerHTML = Icons.warn(r.error || window.t("cs.ac_err_dot")); return; }
          // KHÔNG vẽ lại cả trang: vẽ lại là xoá mất câu báo vừa hiện, mà đây đúng là lúc người
          // ta cần đọc nó (các máy khác vừa bị đăng xuất).
          auth.username = r.username || user;
          if (curEl) curEl.value = "";
          document.getElementById("acPass").value = "";
          document.getElementById("acPass2").value = "";
          document.getElementById("acUser").value = auth.username;
          const meta = document.getElementById("acAuthMeta");
          if (meta) meta.innerHTML = ic("lock") + " " + esc(window.t("cs.ac_pw_set")) + " <b>" + esc(auth.username) + "</b>";
          acStatus.innerHTML = OK_ICON + " " + esc(window.t(pass ? "cs.ac_pw_changed" : "cs.ac_user_changed"));
        } catch (e) { acStatus.innerHTML = WARN_ICON + " " + esc(window.t("cs.ch_net_err")); }
        return;
      }
      if (!pass || pass.length < 8) { acStatus.innerHTML = WARN_ICON + " " + esc(window.t("cs.ac_pw_min")); return; }
      if (pass !== pass2) { acStatus.innerHTML = WARN_ICON + " " + esc(window.t("cs.ac_pw_mismatch")); return; }
      acStatus.textContent = window.t("settings.saving");
      // /auth/setup cấp cookie ngay → tránh tự khoá khi bật auth lần đầu
      const fd = new FormData(); fd.append("username", user); fd.append("password", pass);
      try { const r = await (await fetch("/auth/setup", { method: "POST", body: fd })).json(); acStatus.innerHTML = r.ok ? OK_ICON + " " + esc(window.t("cs.ac_saved_acc")) : Icons.warn(r.error || window.t("cs.ac_err_dot")); if (r.ok) renderAccount(el); }
      catch (e) { acStatus.innerHTML = WARN_ICON + " " + esc(window.t("cs.ch_net_err")); }
    };
    const lo = document.getElementById("acLogout");
    if (lo) lo.onclick = async () => {
      await fetch("/auth/logout", { method: "POST" });
      // 2026-11-08: chats kept in this browser for a quick first paint (chat-cache.js) leave with the session.
      try { if (window.JavisChatCache) await window.JavisChatCache.clear(); } catch (e) {}
      location.reload();
    };
    const dis = document.getElementById("acDisable");
    // 0.224.0: the server wants the current password (+ a 2FA code) and refuses on a public
    // server, so the button is hidden there. The flow lives in app.js, shared with the settings block.
    if (dis) {
      fetch("/auth/status").then(r => r.json()).then(a => { if (a.require_login) dis.hidden = true; }).catch(() => {});
      dis.onclick = async () => {
        const curEl = document.getElementById("acCur");
        if (!window.__javisDisableLogin) { acStatus.innerHTML = Icons.warn(window.t("cs.ac_err_dot")); return; }
        const r = await window.__javisDisableLogin(curEl ? curEl.value : "");
        if (r.ok) { renderAccount(el); return; }
        if (r.error) acStatus.innerHTML = Icons.warn(r.error);
      };
    }
    renderTfa(el);
  }

  // ---- Security tab (2026-11-09, owner incident) ----
  // Account state at a glance, the devices signed in (sign out one or all others) and the security log: every sign-in,
  // failed attempt and account change, with IP and device. Data: GET /auth/security (browser session only).
  const AC_TAB_KEY = "javis.account.tab";
  const SEC_EVENT_GROUP = {
    login_ok: "login", login_new_network: "login", login_fail: "login", login_2fa_fail: "login",
    login_recovery_code: "login", login_locked: "login", logout: "login", sessions_revoked: "login",
    setup: "change", username_changed: "change", password_changed: "change", "2fa_enabled": "change",
    "2fa_disabled": "change", "2fa_recovery_regenerated": "change", token_created: "change", token_revoked: "change",
    login_disabled: "change", env_account_created: "change", env_account_reset: "change", env_2fa_reset: "change",
    auth_changed_outside: "change", agent_secret_blocked: "change", setup_blocked: "change",
    account_clear_blocked: "change", github_connected: "change", github_changed: "change", github_disconnected: "change",
  };
  let _secFilter = "all";

  function secDevice(ua) {
    ua = String(ua || "");
    if (!ua) return t("sec.dev_unknown");
    const has = (k) => ua.toLowerCase().includes(k.toLowerCase());
    const br = [["Edg/", "Edge"], ["OPR/", "Opera"], ["Zalo", "Zalo"], ["Chrome/", "Chrome"], ["Firefox/", "Firefox"],
      ["Safari/", "Safari"], ["curl/", "curl"], ["python", "Python"]].find(([k]) => has(k));
    const os = [["iPhone", "iPhone"], ["iPad", "iPad"], ["Android", "Android"], ["Windows", "Windows"],
      ["Mac OS", "macOS"], ["Linux", "Linux"]].find(([k]) => ua.includes(k));
    return [br && br[1], os && os[1]].filter(Boolean).join(" · ") || ua.slice(0, 40);
  }
  const secWhen = (ts) => {
    if (!(Number(ts) > 0)) return "";
    const d = new Date(Number(ts) * 1000);
    const other = d.getFullYear() !== new Date().getFullYear();
    if (String(LOC()).startsWith("vi")) {
      const p2 = (n) => String(n).padStart(2, "0");
      return `${p2(d.getHours())}:${p2(d.getMinutes())} ${p2(d.getDate())}/${p2(d.getMonth() + 1)}${other ? "/" + d.getFullYear() : ""}`;
    }
    const o = { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" };
    if (other) o.year = "numeric";
    return d.toLocaleString(LOC(), o);
  };
  // Details the server writes as short English codes (security_log is read by people of any language).
  const SEC_DETAIL = {
    "unknown username": "sec.d_unknown_user", "wrong password": "sec.d_wrong_pw", "password": "sec.d_pw",
    "password+2fa": "sec.d_pw_2fa", "setup": "sec.d_setup",
  };
  const secDetail = (v) => (SEC_DETAIL[v] ? t(SEC_DETAIL[v]) : (v || ""));

  async function renderSecurity() {
    const box = document.getElementById("secOverview");
    if (!box) return;
    let d;
    try { d = await (await fetch("/auth/security")).json(); }
    catch (e) { box.innerHTML = `<div class="gcard-meta">${WARN_ICON} ${esc(t("cs.ch_net_err"))}</div>`; return; }
    if (!d || !d.ok) { box.innerHTML = `<div class="gcard-meta">${WARN_ICON} ${esc((d && d.error) || t("sec.read_err"))}</div>`; return; }
    const rows = [];
    const row = (ok, label, value) => rows.push(`<div class="sec-row ${ok === false ? "sec-bad" : ok === null ? "sec-warn" : ""}">
      <span class="sec-ico">${ok === false ? WARN_ICON : ok === null ? ic("triangle-alert") : OK_ICON}</span>
      <span class="sec-lbl">${esc(label)}</span><span class="sec-val">${value}</span></div>`);
    if (d.outside_change) row(false, t("sec.ov_outside"), esc(secWhen(d.outside_change.ts)));
    if (!d.has_password) row(false, t("sec.ov_password"), esc(t("sec.ov_password_none")));
    row(d.totp_broken ? false : d.totp_enabled ? true : (d.public ? false : null), t("sec.ov_2fa"),
      esc(t(d.totp_broken ? "sec.ov_2fa_broken" : d.totp_enabled ? "sec.ov_on" : "sec.ov_off")));
    const ss = d.sessions || [];
    row(true, t("sec.ov_devices"), `<b>${ss.length}</b>`);
    const last = d.last_login;
    row(true, t("sec.ov_last"), last ? esc([secWhen(last.ts), last.ip, secDevice(last.ua)].filter(Boolean).join(" · ")) : esc(t("sec.none")));
    row(d.fails_7d > 0 ? null : true, t("sec.ov_fails"), `<b>${Number(d.fails_7d || 0)}</b>`);
    row(true, t("sec.ov_tokens"), `<b>${Number(d.tokens || 0)}</b>`);
    if (d.env_password_set) row(null, t("sec.ov_env_pw"), esc(t("sec.ov_env_pw_v")));
    if (d.reset_2fa_env_set) row(null, t("sec.ov_env_reset"), esc(t("sec.ov_env_reset_v")));
    box.innerHTML = rows.join("") + `<div class="gcard-meta">${infoPair(esc(t("sec.ov_info")))}</div>`;
    const dot = document.getElementById("secTabDot");
    const bad = !!d.outside_change || d.totp_broken || (d.public && !d.totp_enabled);
    if (dot) dot.className = "ach-dot " + (bad ? "st-err" : d.totp_enabled ? "st-run" : "st-start");

    // Devices
    const sb = document.getElementById("secSessions");
    if (sb) {
      sb.innerHTML = ss.length ? ss.map(x => `<div class="sec-item">
          <div class="sec-item-main"><b>${esc(secDevice(x.ua))}</b>${x.current ? ` <span class="sec-tag">${esc(t("sec.this_device"))}</span>` : ""}${x.remember === false ? ` <span class="sec-tag">${esc(t("sec.not_remembered"))}</span>` : ""}
            <span class="sec-meta">${esc([x.last_ip || x.ip, t("sec.last_active") + " " + secWhen(x.last), t("sec.signed_in") + " " + secWhen(x.created)].filter(Boolean).join(" · "))}</span></div>
          ${x.current ? "" : `<button class="gcard-btn ghost sec-end" data-id="${esc(x.id)}">${esc(t("sec.end_one"))}</button>`}
        </div>`).join("") : `<div class="gcard-meta">${esc(t("sec.no_devices"))}</div>`;
      sb.querySelectorAll(".sec-end").forEach(b => {
        b.onclick = async () => {
          const fd = new FormData(); fd.append("id", b.dataset.id || "");
          try { await fetch("/auth/sessions/revoke", { method: "POST", body: fd }); } catch (e) {}
          renderSecurity();
        };
      });
    }
    const ro = document.getElementById("secRevokeOthers");
    if (ro) {
      ro.disabled = ss.filter(x => !x.current).length === 0;
      ro.onclick = async () => {
        if (!confirm(t("sec.revoke_others_confirm"))) return;
        const st = document.getElementById("secSessStatus");
        const fd = new FormData(); fd.append("others", "1");
        try {
          const r = await (await fetch("/auth/sessions/revoke", { method: "POST", body: fd })).json();
          if (st) st.innerHTML = r.ok ? OK_ICON + " " + esc(t("sec.revoked_n", { n: Number(r.ended || 0) })) : Icons.warn(r.error || t("cs.ac_err_dot"));
        } catch (e) { if (st) st.innerHTML = WARN_ICON + " " + esc(t("cs.ch_net_err")); }
        renderSecurity();
      };
    }

    // Log
    const paintLog = () => {
      const lb = document.getElementById("secLog");
      if (!lb) return;
      const evs = (d.events || []).filter(e => _secFilter === "all"
        || (_secFilter === "warn" ? e.level !== "info" : SEC_EVENT_GROUP[e.event] === _secFilter));
      lb.innerHTML = evs.length ? evs.slice(0, 100).map(e => {
        const key = "sec.ev." + e.event;
        const name = t(key) === key ? e.event : t(key);
        const meta = [secWhen(e.ts), e.ip, e.ua ? secDevice(e.ua) : "", e.user, secDetail(e.detail)].filter(Boolean).join(" · ");
        return `<div class="sec-item sec-lv-${esc(e.level || "info")}">
          <div class="sec-item-main"><b>${e.level === "info" ? "" : WARN_ICON + " "}${esc(name)}</b><span class="sec-meta">${esc(meta)}</span></div></div>`;
      }).join("") : `<div class="gcard-meta">${esc(t("sec.log_empty"))}</div>`;
    };
    document.querySelectorAll("[data-sec-filter]").forEach(b => {
      b.setAttribute("aria-pressed", String(b.dataset.secFilter === _secFilter));
      b.onclick = () => {
        _secFilter = b.dataset.secFilter;
        document.querySelectorAll("[data-sec-filter]").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
        paintLog();
      };
    });
    paintLog();
  }

  // ---- Xác thực 2 lớp (TOTP) ----
  // Ba trạng thái: TẮT (mời bật), ĐANG BẬT (quét QR + nhập mã xác nhận), ĐÃ BẬT (quản lý).
  // Vẽ lại cả thẻ theo trạng thái thay vì ẩn/hiện từng mảnh: luồng này người ta đi đúng một
  // lần rồi thôi, nên rõ ràng quan trọng hơn mượt.
  async function renderTfa(rootEl) {
    const head = document.getElementById("tfaHead");
    const body = document.getElementById("tfaBody");
    const st = document.getElementById("tfaStatus");
    if (!head || !body) return;
    let a = {};
    try { a = await (await fetch("/auth/status")).json(); } catch (e) {
      head.innerHTML = WARN_ICON + " " + esc(window.t("cs.tfa_read_err")); return;
    }
    const bao = (m, loi) => { if (st) st.innerHTML = (loi ? WARN_ICON : OK_ICON) + " " + esc(m); };

    // 2FA bật trong cấu hình nhưng máy chủ KHÔNG giải mã được khoá (mất/đổi file
    // .secret_key trong thư mục state - hay gặp khi đổi volume/chép state thiếu file ẩn).
    // Nói thẳng thay vì hiện "Chưa bật" như trước: chủ bật 2FA mà thấy "Chưa bật" là
    // tưởng cập nhật đè mất, còn thực tế cổng đăng nhập đang đòi mã khôi phục.
    if (a.totp_broken) {
      head.innerHTML = WARN_ICON + " <b>" + esc(window.t("cs.tfa_broken_a")) + "</b> " + esc(window.t("cs.tfa_broken_b"))
        + " <code>.secret_key</code> " + esc(window.t("cs.tfa_broken_c"))
        + " <b>" + esc(window.t("cs.tfa_broken_d")) + "</b>. "
        + esc(window.t("cs.tfa_broken_e"));
      body.innerHTML = `<div class="js-actions"><button class="gcard-btn" id="tfaOn">${esc(window.t("cs.tfa_reenable"))}</button></div>`;
      const nutBatLai = document.getElementById("tfaOn");
      if (nutBatLai) nutBatLai.onclick = async () => {
        const r = await (await fetch("/auth/2fa/start", { method: "POST" })).json();
        if (!r.ok) { bao(r.error || window.t("cs.tfa_start_err"), true); return; }
        batLuong2Fa(body, r, bao, rootEl);
      };
      return;
    }

    if (a.totp_enabled) {
      const con = Number(a.totp_recovery_left || 0);
      head.innerHTML = ic("shield") + " <b>" + esc(window.t("cs.tfa_on_a")) + "</b> " + esc(window.t("cs.tfa_on_b"))
        + ` ${esc(window.t("cs.tfa_rec_pre"))} <b>${con}</b> ${esc(window.t("cs.tfa_rec_left"))}`
        + (con <= 2 ? ' <span class="tfa-warn">' + esc(window.t("cs.tfa_rec_low")) + '</span>' : "");
      body.innerHTML = `
        <label class="js-lbl">${esc(window.t("cs.tfa_pw_lbl"))}</label>
        <form class="cred-form" onsubmit="return false">
        <input class="js-input" id="tfaPw" type="password" placeholder="${esc(window.t("cs.ac_cur_pw_ph"))}">
        <label class="js-lbl">${esc(window.t("cs.tfa_code_lbl"))}</label>
        <input class="js-input" id="tfaCode" inputmode="numeric" placeholder="${esc(window.t("cs.tfa_code_ph"))}">
        </form>
        <div class="js-actions">
          <button class="gcard-btn" id="tfaRegen">${esc(window.t("cs.tfa_regen"))}</button>
          <button class="gcard-btn ghost" id="tfaOff">${esc(window.t("cs.tfa_off"))}</button>
        </div>`;
      document.getElementById("tfaRegen").onclick = async () => {
        const pw = document.getElementById("tfaPw").value;
        if (!pw) { bao(window.t("cs.tfa_need_pw"), true); return; }
        const fd = new FormData(); fd.append("password", pw);
        const r = await (await fetch("/auth/2fa/recovery", { method: "POST", body: fd })).json();
        if (!r.ok) { bao(r.error || window.t("cs.ac_err_dot"), true); return; }
        hienMaKhoiPhuc(body, r.recovery, window.t("cs.tfa_regen_note"));
        bao(window.t("cs.tfa_regen_ok"));
      };
      document.getElementById("tfaOff").onclick = async () => {
        if (!confirm(window.t("cs.tfa_off_confirm"))) return;
        const fd = new FormData();
        fd.append("password", document.getElementById("tfaPw").value);
        fd.append("code", document.getElementById("tfaCode").value.trim());
        const r = await (await fetch("/auth/2fa/disable", { method: "POST", body: fd })).json();
        if (!r.ok) { bao(r.error || window.t("cs.ac_err_dot"), true); return; }
        renderTfa(rootEl);
      };
      return;
    }

    // Chưa bật. `totp_suggested` = lúc cài người dùng đã CHỌN bật 2FA (install.sh ghi cờ vào
    // .env), nên nói rõ ra thay vì để họ tự nhớ mình đã chọn gì mấy phút trước.
    head.innerHTML = a.totp_suggested
      ? ic("shield") + " <b>" + esc(window.t("cs.tfa_sug_a")) + "</b> " + esc(window.t("cs.tfa_sug_b"))
      : ic("shield") + " " + esc(window.t("cs.tfa_off_note"));
    body.innerHTML = `<div class="js-actions"><button class="gcard-btn" id="tfaOn">${esc(window.t("cs.tfa_on_btn"))}</button></div>`;
    document.getElementById("tfaOn").onclick = async () => {
      const r = await (await fetch("/auth/2fa/start", { method: "POST" })).json();
      if (!r.ok) { bao(r.error || window.t("cs.tfa_start_err"), true); return; }
      batLuong2Fa(body, r, bao, rootEl);
    };
  }

  // Luồng quét QR + xác nhận mã. Tách hàm vì có HAI cửa vào: bật lần đầu, và bật LẠI khi
  // khoá cũ hỏng (mất .secret_key) - hai cửa phải ra cùng một luồng, không chép đôi.
  function batLuong2Fa(body, r, bao, rootEl) {
    body.innerHTML = `
      <div class="tfa-steps">
        <div class="tfa-step"><b>1.</b> ${esc(window.t("cs.tfa_s1"))}</div>
        <div class="tfa-qr">${r.qr_svg || '<div class="gcard-meta">' + esc(window.t("cs.tfa_no_qr")) + '</div>'}</div>
        <div class="tfa-step"><b>2.</b> ${esc(window.t("cs.tfa_s2"))}
          <code class="tfa-secret">${esc(r.secret)}</code></div>
        <div class="tfa-step"><b>3.</b> ${esc(window.t("cs.tfa_s3"))}</div>
        <input class="js-input" id="tfaVerify" inputmode="numeric" placeholder="${esc(window.t("cs.tfa_code6_ph"))}">
        <div class="js-actions">
          <button class="gcard-btn" id="tfaConfirm">${esc(window.t("cs.tfa_confirm"))}</button>
          <button class="gcard-btn ghost" id="tfaCancel">${esc(window.t("common.cancel"))}</button>
        </div>
      </div>`;
    const inp = document.getElementById("tfaVerify");
    inp.focus();
    const xacNhan = async () => {
      const fd = new FormData(); fd.append("code", inp.value.trim());
      const d = await (await fetch("/auth/2fa/enable", { method: "POST", body: fd })).json();
      if (!d.ok) { bao(d.error || window.t("cs.tfa_bad_code"), true); inp.select(); return; }
      // Mã khôi phục chỉ hiện ĐÚNG LÚC NÀY. Server giữ bản băm nên không có đường nào xem lại.
      hienMaKhoiPhuc(body, d.recovery, window.t("cs.tfa_saved_note"));
      bao(window.t("cs.tfa_enabled_ok"));
    };
    document.getElementById("tfaConfirm").onclick = xacNhan;
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") xacNhan(); });
    document.getElementById("tfaCancel").onclick = () => renderTfa(rootEl);
  }

  function hienMaKhoiPhuc(body, ds, loiNhan) {
    body.innerHTML = `
      <div class="tfa-rec">
        <div class="tfa-rec-note">${esc(loiNhan)}</div>
        <div class="tfa-rec-grid">${(ds || []).map(m => `<code>${esc(m)}</code>`).join("")}</div>
        <div class="js-actions">
          <button class="gcard-btn" id="tfaCopy">${esc(window.t("cs.tfa_copy_all"))}</button>
          <button class="gcard-btn ghost" id="tfaDone">${esc(window.t("cs.tfa_done"))}</button>
        </div>
      </div>`;
    document.getElementById("tfaCopy").onclick = async () => {
      try { await navigator.clipboard.writeText((ds || []).join("\n")); } catch (e) {}
      document.getElementById("tfaCopy").textContent = window.t("cs.ac_copied");
    };
    document.getElementById("tfaDone").onclick = () => location.reload();
  }

  // ---- Token API (CLI, scripts) ----
  // 2026-11-09 (owner): moved from the Account page to the Integrations page ("Tích hợp"), tab Token API. A token is a door for
  // another program (the `javis` CLI, a script, cron) to call Javis, like a webhook, not part of the owner's own sign-in.
  function renderTokenPanel(box) {
    if (!box) return;
    box.innerHTML = `
      <div class="cview-section">
        <div class="gcard-meta tk-intro">${infoPair(`${esc(window.t("cs.ac_tk_intro_a"))} <b>Javis CLI</b> ${esc(window.t("cs.ac_tk_intro_b"))}`)}</div>
        <div class="gcard" style="max-width:560px">
          <label class="js-lbl">${esc(window.t("cs.ac_tk_name"))}</label>
          <input class="js-input" id="tkName" placeholder="${esc(window.t("cs.ac_tk_name_ph"))}">
          <label class="js-lbl">${esc(window.t("cs.ac_tk_scope"))}</label>
          <select class="js-input" id="tkScope">
            <option value="chat">${esc(window.t("cs.ac_tk_scope_chat"))}</option>
            <option value="full">${esc(window.t("cs.ac_tk_scope_full"))}</option>
          </select>
          <div class="js-actions"><button class="gcard-btn" id="tkCreate">${esc(window.t("cs.ac_tk_create"))}</button></div>
          <div class="gcard-meta" id="tkStatus"></div>
          <div id="tkNew"></div>
          <div id="tkList" class="tk-list"></div>
          <div class="tk-docs">
            <a href="https://git.javisos.com/javis-os/blob/docs/24-cli-terminal.md" target="_blank" rel="noopener">${esc(window.t("cs.ac_doc_cli"))} ↗</a>
            <a href="https://git.javisos.com/javis-os/blob/docs/14-bao-mat-tai-khoan.md" target="_blank" rel="noopener">${esc(window.t("cs.ac_doc_sec"))} ↗</a>
          </div>
        </div>
      </div>
`;
    renderTokens();
    document.getElementById("tkCreate").onclick = async () => {
      const st = document.getElementById("tkStatus");
      st.textContent = window.t("cs.ac_creating");
      const fd = new FormData();
      fd.append("name", document.getElementById("tkName").value.trim());
      fd.append("scope", document.getElementById("tkScope").value);
      let r;
      try { r = await (await fetch("/auth/tokens", { method: "POST", body: fd })).json(); }
      catch (e) { st.innerHTML = WARN_ICON + " " + esc(window.t("cs.ch_net_err")); return; }
      if (!r.ok) { st.innerHTML = Icons.warn(r.error || window.t("cs.ac_tk_fail")); return; }
      st.textContent = "";
      document.getElementById("tkName").value = "";
      // Bản thô hiện ĐÚNG một lần. Trên đĩa chỉ còn bản băm nên không có đường nào xem lại,
      // và nói thẳng điều đó ra ngay tại đây thay vì để người dùng phát hiện lúc F5.
      document.getElementById("tkNew").innerHTML = `
        <div class="tk-new">
          <div class="tk-new-hd">${OK_ICON} ${esc(window.t("cs.ac_tk_new_hd"))}</div>
          <code class="tk-code" id="tkRaw">${esc(r.token || "")}</code>
          <div class="js-actions">
            <button class="gcard-btn" id="tkCopy">Copy</button>
            <button class="gcard-btn ghost" id="tkHide">${esc(window.t("cs.ac_tk_hide"))}</button>
          </div>
          <div class="gcard-meta">${esc(window.t("cs.ac_tk_paste"))} <code>javis login ${esc(location.origin)} --token &lt;token&gt;</code></div>
          <div class="gcard-meta">${esc(window.t("cs.ac_tk_nocli"))} <code>pip install javis-cli</code> · <a class="tk-doclink" href="https://git.javisos.com/javis-os/blob/docs/24-cli-terminal.md" target="_blank" rel="noopener">${esc(window.t("cs.ac_tk_seedoc"))} ↗</a></div>
        </div>`;
      document.getElementById("tkCopy").onclick = () => {
        const c = document.getElementById("tkCopy");
        try { navigator.clipboard.writeText(r.token || ""); c.textContent = window.t("cs.ac_copied"); }
        catch (e) { c.textContent = window.t("cs.ac_copy_manual"); }
      };
      document.getElementById("tkHide").onclick = () => { document.getElementById("tkNew").innerHTML = ""; };
      renderTokens();
    };
  }

  // Danh sách token. Chỉ có tiền tố + tên: máy chủ không giữ bản thô nên UI cũng không có gì
  // để hiện lại, và đó là điểm mạnh chứ không phải thiếu sót.
  async function renderTokens() {
    const box = document.getElementById("tkList");
    if (!box) return;
    let d;
    try { d = await (await fetch("/auth/tokens")).json(); }
    catch (e) { box.innerHTML = `<div class="gcard-meta">${WARN_ICON} ${esc(window.t("cs.tk_read_err"))}</div>`; return; }
    const ds = d.tokens || [];
    if (!ds.length) { box.innerHTML = '<div class="gcard-meta">' + esc(window.t("cs.tk_empty")) + '</div>'; return; }
    box.innerHTML = ds.map(t => {
      const dung = Number(t.last_used_at) > 0
        ? window.t("cs.tk_last_used") + " " + new Date(Number(t.last_used_at) * 1000).toLocaleString(LOC())
        : window.t("cs.tk_never_used");
      const pv = window.t(t.scope === "chat" ? "cs.tk_scope_chat" : t.scope === "sync" ? "cs.tk_scope_sync" : "cs.tk_scope_full");
      return `<div class="tk-row">
        <div class="tk-info">
          <b>${esc(t.name || window.t("cs.tk_noname"))}</b>
          <span class="tk-meta"><code>${esc(t.prefix || "")}…</code> · ${esc(pv)} · ${esc(dung)}</span>
        </div>
        <button class="gcard-btn ghost tk-del" data-id="${esc(t.id || "")}">${esc(window.t("cs.tk_revoke"))}</button>
      </div>`;
    }).join("");
    box.querySelectorAll(".tk-del").forEach(b => {
      b.onclick = async () => {
        if (!confirm(window.t("cs.tk_revoke_confirm"))) return;
        const fd = new FormData(); fd.append("id", b.dataset.id || "");
        try { await fetch("/auth/tokens/revoke", { method: "POST", body: fd }); } catch (e) {}
        renderTokens();
      };
    });
  }

  // ---- Lưu 1 section settings ----
  // A short status line at the bottom of the screen (0.443.0). The Settings handlers called `toast(...)` but nothing in
  // this file defined it, so changing the reply language threw a ReferenceError and the "saved" note never showed.
  // Reuses the `.mp-toast` look from msg-press so every short notice in the app reads the same.
  let _toastTimer = 0;
  function toast(text, isError) {
    const old = document.getElementById("csToast");
    if (old) old.remove();
    clearTimeout(_toastTimer);
    const n = document.createElement("div");
    n.id = "csToast";
    n.className = "mp-toast";
    n.setAttribute("role", isError ? "alert" : "status");
    if (isError) n.style.background = "var(--danger, #b42318)";
    n.textContent = String(text || "");
    document.body.appendChild(n);
    _toastTimer = setTimeout(() => n.remove(), isError ? 5000 : 2500);
  }

  async function saveSetting(section, dataObj) {
    const fd = new FormData();
    fd.append("section", section);
    fd.append("data", JSON.stringify(dataObj));
    let res;
    try { res = await (await fetch("/settings", { method: "POST", body: fd })).json(); }
    catch (e) { res = { ok: false }; }
    // Đổi model ở trang Models mà thanh model trong chat không đổi theo: hai chỗ đó đọc
    // /settings ở hai thời điểm khác nhau và không ai báo cho ai. Làm mới ngay tại đây để
    // mọi đường đổi model đều đồng bộ, thay vì nhớ gọi ở từng nút.
    if (section === "model") { forgetModelLists(); refreshModelUi(); }
    return res;
  }

  // The model lists the pickers keep (model-list.js) belong to the keys and gateways as they WERE. After the Models
  // page changes one (a gateway connected, edited, switched off, removed) the next open of a picker must ask again,
  // or it shows the old list, or the old "no model list", for minutes after the fix (2026-11-13).
  function forgetModelLists() {
    try { if (window.JavisModelList) window.JavisModelList.clearCache(); } catch (e) {}
  }

  // Đồng bộ mọi chỗ hiển thị model: thanh chọn model dưới khung chat và badge engine trên
  // đầu hội thoại (badge trong trang chat soi gương từ badge HUD nên chỉ cần làm mới HUD).
  function refreshModelUi() {
    try { if (window.initModelBar) window.initModelBar(); } catch (e) {}
    // Ô chọn model trong form sửa trợ lý dựng từ /settings, mà form đó giữ bản /settings gần
    // nhất một lát cho đỡ nặng - vừa đổi model/cắm key xong thì bảo nó quên đi.
    try { if (window.JavisStudio && window.JavisStudio.quenForm) window.JavisStudio.quenForm(); } catch (e) {}
  }
  if (typeof window !== "undefined") window.JavisRefreshModelUi = refreshModelUi;

  // ---- Cất #quickSet (avatar/tên miền/giọng nói) về holder ẩn khi rời trang Cài đặt ----
  // Node giữ nguyên → mọi handler đã gắn ở app.js/branding.js/quick-settings.js vẫn sống.
  function parkQuickSet(resetDrafts = false) {
    const qs = document.getElementById("quickSet");
    const holder = document.getElementById("quickSetHolder");
    if (qs && resetDrafts) {
      delete qs.dataset.generalReady;
      qs.querySelectorAll("[data-settings-ready]").forEach(node => delete node.dataset.settingsReady);
    }
    if (qs && holder && qs.parentNode !== holder) holder.appendChild(qs);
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
    quota: "settings.vc_detail_quota", locked: "settings.vc_detail_locked",
  };

  async function renderVoiceCard() {
    const gen = _renderGen;
    const $ = (id) => document.getElementById(id);
    if (!$("voiceCard")) return;
    // Mic and speaker lists (audio-devices.js): names appear once the mic is allowed, so read them again here.
    try { if (window.JavisAudioDevices) window.JavisAudioDevices.refresh(); } catch (e) {}
    let o = null;
    try { o = await (await fetch("/voice/options?brains=0", { cache: "no-store" })).json(); } catch (e) { o = null; }
    if (gen !== _renderGen) return;
    if (!o || !o.ok) { $("vcNow").textContent = t("settings.v2_load_fail"); return; }
    const call = o.call || {}, tts = o.tts || {}, v = o.voice || {};
    const opt = (val, label, cur) => `<option value="${esc(val)}"${val === cur ? " selected" : ""}>${esc(label)}</option>`;

    // Dòng "Đang dùng": tên đường gọi, bộ não trả lời nhanh khi ở đường Cơ bản, và lý do khi
    // máy đang ở đường dự phòng (chưa nối ChatGPT, Codex cũ, thiếu key...).
    const engineName = call.engine === "chatgpt" ? "ChatGPT Live"
      : call.engine === "api" ? t("call.engine_api", { provider: LIVE_API_NAMES[call.live_provider] || "API" })
      : t("call.engine_basic");
    // 0.298.0: the engine line moved into "what you will hear" (capNhatNghe below); the why stays as a dim line.
    const parts = [];
    if (call.engine === "basic" && o.voice_brain && o.voice_brain.id) parts.push(t("settings.vc_now_brain", { brain: o.voice_brain.label }));
    if (CALL_REASON[call.reason]) parts.push(t(CALL_REASON[call.reason]));
    if (call.engine !== "chatgpt" && ["auto", "chatgpt"].includes(call.setting || "auto") && CHATGPT_DETAIL[call.detail]) parts.push(t(CHATGPT_DETAIL[call.detail]));
    const nowExtra = parts.join(" ");

    const luuGiong = async (data) => {
      const st = $("vcStatus");
      st.textContent = t("settings.saving");
      const r = await saveSetting("voice", data);
      st.textContent = r && r.ok ? t("settings.vc_saved") : t("settings.save_failed");
      _settings = null;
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
    const nhanGiong = (x) => VC.tenDep(x) + (tenGioi(VC.gioiCua(x)) ? " · " + tenGioi(VC.gioiCua(x)) : "");
    const theoGioi = (ds, cur, val = (x) => x) => {
      const g = VC.nhomTheoGioi(ds);
      const nhom = (k, label) => g[k].length
        ? `<optgroup label="${esc(label)}">${g[k].map(x => opt(val(x), nhanGiong(x), cur)).join("")}</optgroup>` : "";
      return nhom("f", t("settings.vc_grp_f")) + nhom("m", t("settings.vc_grp_m")) + nhom("n", t("settings.vc_grp_other"));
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
        + (oaOn ? `<optgroup label="OpenAI">${OPENAI_TTS_VOICES.map(x => opt("openai:" + x, nhanGiong(x), basicVoice)).join("")}</optgroup>` : "")
        + `<optgroup label="ElevenLabs">${opt("elevenlabs", t("settings.vc_eleven_opt"), basicVoice)}</optgroup>`;
    };
    let liveVoices = [];
    if (call.engine === "chatgpt") {
      const p = (o.live_providers || []).find(x => x.id === "chatgpt") || {};
      liveVoices = p.voices || [];
      sel.innerHTML = theoGioi(liveVoices, o.chatgpt_voice || p.default_voice);
    } else if (call.engine === "api") {
      const p = (o.live_providers || []).find(x => x.id === call.live_provider) || {};
      liveVoices = p.voices || [];
      const cur = liveVoices.includes(v.live_voice) ? v.live_voice : (p.default_voice || liveVoices[0] || "");
      sel.innerHTML = theoGioi(liveVoices, cur);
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
    const chuChon = (s) => { const o2 = Array.from(s.options || []).find(x => x.value === s.value); return o2 ? o2.textContent : ""; };
    const capNhatNghe = () => {
      const docLbl = chuChon(readSel);
      $("vcNow").innerHTML = (basic
        ? `<div>${esc(t("settings.vc_hear_basic", { voice: docLbl }))}</div>`
        : `<div>${esc(t("settings.vc_hear_call", { engine: engineName, voice: chuChon(sel) }))}</div>`
          + `<div>${esc(t("settings.vc_hear_read", { voice: docLbl }))}</div>`)
        + (nowExtra ? `<div class="vc-now-why">${esc(nowExtra)}</div>` : "");
      const lech = basic ? null : VC.lechGioi(sel.value, readSel.value.startsWith("edge:") ? readSel.value.slice(5) : readSel.value);
      const box = $("vcMismatch");
      const doiSang = lech ? VC.giongCungGioi(liveVoices, lech.doc) : "";
      box.hidden = !(lech && doiSang);
      if (lech && doiSang) {
        $("vcMismatchTxt").textContent = t("settings.vc_mismatch", { call: tenGioi(lech.goi).toLowerCase(), read: tenGioi(lech.doc).toLowerCase() });
        const fix = $("vcMismatchFix");
        fix.textContent = t("settings.vc_mismatch_fix", { voice: nhanGiong(doiSang) });
        fix.onclick = () => { sel.value = doiSang; sel.onchange(); };
      }
    };
    // "Saved" right beside the field that changed: the old status line sat at the bottom of the card, far
    // from where the owner was looking, so a save looked like nothing happened.
    const daLuu = (el, r) => {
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
        r = await luuGiong({ tts_provider: "edge", edge_voice: val.slice(5) });
        tts.provider = "edge"; tts.edge_voice = val.slice(5);
      } else if (val.startsWith("openai:")) {
        r = await luuGiong({ tts_provider: "openai", openai_tts_voice: val.slice(7) });
        tts.provider = "openai";
      } else {
        r = await luuGiong({ tts_provider: "elevenlabs" });
        tts.provider = "elevenlabs";
        if (!tts.elevenlabs_key_set) $("vcElKey").focus();
        else loadElevenVoices();
      }
      daLuu(savedEl(readSel), r);
      capNhatNghe();
    };
    sel.onchange = async () => {
      const val = sel.value;
      if (call.engine === "chatgpt" || call.engine === "api") {
        const r = await luuGiong(call.engine === "chatgpt" ? { chatgpt_voice: val } : { live_voice: val });
        daLuu(savedEl(sel), r);
        capNhatNghe();
        return;
      }
      await pickReading(val);
    };
    if (!basic) readSel.onchange = () => pickReading(readSel.value);
    capNhatNghe();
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
      $("vcLiveProactive").onchange = () => luuGiong({ live_proactive: $("vcLiveProactive").value === "on" });
      $("vcLiveTurn").onchange = () => luuGiong({ live_turn: $("vcLiveTurn").value });
    }

    $("vcEngine").value = call.setting || "auto";
    $("vcEngine").onchange = async () => {
      await luuGiong({ call_engine: $("vcEngine").value });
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
      if (val === "main") await luuGiong({ mode: "standard", brain_provider: "" });
      else await luuGiong({ mode: "fast", brain_provider: provider });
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
      modelSel.onchange = () => { curModel = modelSel.value; return luuGiong({ brain_model_for: modelFor, brain_model: curModel }); };
      // Không await: các ô bên dưới phải dùng được ngay trong lúc chờ danh sách.
      fetch("/voice/brain-models?provider=" + encodeURIComponent(modelFor), { cache: "no-store" })
        .then(r => r.json()).catch(() => null)
        .then(ml => { if (gen === _renderGen) fillModels((ml && ml.ok && ml.models) || [], false); });
    }

    // ElevenLabs: key chỉ gửi khi gõ key MỚI (ô để trống là giữ key cũ), Voice ID lưu khi rời ô.
    $("vcElKey").onchange = async () => {
      const key = $("vcElKey").value.trim();
      if (!key) return;
      const r = await luuGiong({ elevenlabs_key: key });
      if (r && r.ok) { $("vcElKey").value = ""; tts.elevenlabs_key_set = true; $("vcElKeySet").hidden = false; loadElevenVoices(); }
    };
    $("vcElVoice").onchange = () => luuGiong({ elevenlabs_voice: $("vcElVoice").value.trim() });
    // 0.255.0: the account's voices by name, the raw Voice ID box only when the list cannot load.
    const elSel = $("vcElVoiceSel"), elMsg = $("vcElVoiceMsg");
    function loadElevenVoices() {
      if (!tts.elevenlabs_key_set) return;
      elMsg.textContent = t("settings.vc_el_loading");
      fetch("/voice/elevenlabs/voices", { cache: "no-store" }).then(r => r.json()).catch(() => null).then(d => {
        if (gen !== _renderGen) return;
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
    elSel.onchange = () => { tts.elevenlabs_voice = elSel.value; $("vcElVoice").value = elSel.value; return luuGiong({ elevenlabs_voice: elSel.value }); };
    const EL_MODEL_LABEL = {
      eleven_flash_v2_5: "settings.vc_el_model_flash", eleven_v3: "settings.vc_el_model_v3",
      eleven_turbo_v2_5: "settings.vc_el_model_turbo", eleven_multilingual_v2: "settings.vc_el_model_v2",
    };
    const elModels = (tts.elevenlabs_models || []).filter(m => m.id);
    const elModelCur = tts.elevenlabs_model || "eleven_flash_v2_5";
    $("vcElModel").innerHTML = elModels.map(m => opt(m.id, EL_MODEL_LABEL[m.id] ? t(EL_MODEL_LABEL[m.id]) : m.id, elModelCur)).join("");
    $("vcElModel").onchange = () => luuGiong({ elevenlabs_model: $("vcElModel").value });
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
  // ---- Trang CHIA SẺ: mọi link công khai đang sống, và nút thu hồi từng cái ----
  // Vì sao trang này bắt buộc phải có: link chia sẻ không hết hạn và không mật khẩu, ai cầm
  // cũng xem được. Chỉ tạo được mà không có chỗ nhìn lại toàn bộ thì người dùng sẽ quên mình
  // đã mở những gì, và một link lỡ gửi nhầm sẽ sống mãi. Chủ dự án nói đúng chỗ đó ngày 18/09.
  // 2026-11-06 rebuild (owner: "đổi được đường dẫn", "bộ đếm thống kê view", "buton làm thành icon như phong cách trang
  // nhiệm vụ", "nhớ có cả phân trang", "tự phản biện và tạo lại 1 trang quản lý link hữu dụng hơn"). What the page is
  // for, in order: see which links are live and who reads them, find one fast, then copy, edit or kill it.
  // - One low summary row: links, total views, views in the last 7 days.
  // - Filter chips (all / files / conversations / never viewed) and a sort (newest, most viewed, recently viewed):
  //   "never viewed" plus "oldest" is how a forgotten link gets found and revoked.
  // - Row actions are icons like the Tasks page (open, copy, edit, revoke); revoke asks first, it cannot be undone.
  // - Edit is one dialog for the name AND the custom address (/s/<slug>); the random token keeps working.
  // Links per page, and the list size from which the search box shows.
  const SHARE_PER_PAGE = 20;
  // Ô tìm hiện từ link thứ HAI (chủ repo 20/09: "có thêm tìm kiếm và phân trang nữa nhé").
  const SHARE_SEARCH_MIN = 1;

  async function renderSharePage(el) {
    const gen = _renderGen;
    const state = { query: "", filter: "all", sort: "new", page: 0 };
    try {
      const saved = JSON.parse(localStorage.getItem("javis.share.view") || "{}");
      if (["all", "file", "chat", "unseen"].indexOf(saved.filter) >= 0) state.filter = saved.filter;
      if (["new", "views", "recent"].indexOf(saved.sort) >= 0) state.sort = saved.sort;
    } catch (e) {}
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    let links = [];
    try {
      const r = await fetch("/share/list");
      const d = await r.json();
      links = (d && d.items) || [];
    } catch (e) {
      el.innerHTML = `<div class="settings-page"><div class="settings-card compact"><p>${esc(t("app.err_net"))}</p></div></div>`;
      return;
    }
    if (gen !== _renderGen) return;
    const stats = (m) => m.stats || { views: 0, visitors: 0, last: 0, week: 0, days: [] };
    const num = (n) => Number(n || 0).toLocaleString();
    draw();

    function remember() {
      try { localStorage.setItem("javis.share.view", JSON.stringify({ filter: state.filter, sort: state.sort })); } catch (e) {}
    }
    // Strip marks so "ghi chu" finds "ghi-chú". Declared here, not borrowed: tests run this function on its own.
    function plain(x) {
      return String(x || "").normalize("NFD").replace(/[̀-ͯ]/g, "")
        .replace(/[đĐ]/g, "d").toLowerCase();
    }
    // Search by link name, path or custom address; several words must ALL match, to narrow down step by step.
    function visible() {
      const words = plain(state.query).trim().split(/\s+/).filter(Boolean);
      let out = links.filter((m) => {
        if (state.filter === "file" && m.loai === "hoi_thoai") return false;
        if (state.filter === "chat" && m.loai !== "hoi_thoai") return false;
        if (state.filter === "unseen" && stats(m).views > 0) return false;
        if (!words.length) return true;
        const hay = plain((m.ten || "") + " " + (m.path || "") + " " + (m.slug || ""));
        return words.every((w) => hay.indexOf(w) >= 0);
      });
      const by = {
        new: (a, b) => (b.tao_luc || 0) - (a.tao_luc || 0),
        views: (a, b) => stats(b).views - stats(a).views || (b.tao_luc || 0) - (a.tao_luc || 0),
        recent: (a, b) => (stats(b).last || 0) - (stats(a).last || 0) || (b.tao_luc || 0) - (a.tao_luc || 0),
      }[state.sort];
      return out.slice().sort(by);
    }

    function draw() {
      if (!links.length) {
        el.innerHTML = `<div class="settings-page"><div class="settings-card compact">
          <p>${esc(t("share.empty"))}</p></div></div>`;
        return;
      }
      const JI = window.JavisInfo;
      const infoBtn = () => (JI ? JI.btn(t("info.more")) : "");
      const infoBody = (h) => (JI ? JI.body(h) : '<div class="info-body">' + h + "</div>");
      const total = links.reduce((s, m) => s + stats(m).views, 0);
      const week = links.reduce((s, m) => s + stats(m).week, 0);
      const showSearch = links.length > SHARE_SEARCH_MIN;
      const chip = (v, key) => `<button type="button" class="share-chip${state.filter === v ? " on" : ""}" data-share-filter="${v}" aria-pressed="${state.filter === v}">${esc(t(key))}</button>`;
      const opt = (v, key) => `<option value="${v}"${state.sort === v ? " selected" : ""}>${esc(t(key))}</option>`;
      el.innerHTML = `<div class="settings-page"><div class="settings-card share-card">
        <div class="share-sum">
          <span class="share-stat"><b class="share-total">${links.length}</b> ${esc(t("share.live_links"))}</span>
          <span class="share-stat">${ic("eye")}<b>${num(total)}</b> ${esc(t("share.views"))}</span>
          <span class="share-stat">${ic("trending-up")}<b>${num(week)}</b> ${esc(t("share.in_7_days"))}</span>
          ${infoBtn()}
        </div>
        ${infoBody(esc(t("share.warn")) + "<br><br>" + esc(t("share.stats_info")))}
        ${showSearch ? `<input id="shareSearch" class="share-search" type="search" spellcheck="false"
          autocomplete="off" placeholder="${esc(t("share.search_ph"))}" value="${esc(state.query)}">` : ""}
        <div class="share-tools">
          <div class="share-chips" role="group">${chip("all", "share.f_all")}${chip("file", "share.f_file")}${chip("chat", "share.f_chat")}${chip("unseen", "share.f_unseen")}</div>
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
      const count = el.querySelector("#shareCount");
      if (count) count.textContent = (state.query.trim() || state.filter !== "all")
        ? t("share.count", { so: rows.length, tong: links.length }) : "";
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
          ? e.target.closest("[data-share-revoke],[data-share-copy],[data-share-qr],[data-share-edit]") : null;
        if (!b || b.disabled) return undefined;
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

    function row(m) {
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

  async function renderPetPage(el) {
    const gen = _renderGen;
    parkQuickSet();
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    const s = await freshSettings();
    if (gen !== _renderGen) return;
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
    const ve = () => {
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
        const nut = e.currentTarget;
        nut.disabled = true;
        stt.textContent = t("settings.pet_saving");
        const r = await P.luu();
        nut.disabled = false;
        if (r.ok) { stt.innerHTML = OK_ICON + " " + esc(t("settings.pet_saved")); return; }
        // Khoá nào không vào được thì gọi tên nó ra: "không lưu được" chung chung thì người
        // dùng không biết bỏ cái gì đi cho xong.
        stt.innerHTML = Icons.warn(t("settings.pet_save_fail") + (r.lech.length ? " (" + r.lech.join(", ") + ")" : ""));
      };
      host.querySelector("#setPetToggle").onclick = () => { P.setEnabled(!cur.enabled); ve(); };
      host.querySelector("#setPetReset").onclick = () => { P.setCfg({ shape: "star", palette: "cam", size: 72, side: "right", pos: 0.62, eye: "den", eyeSize: 1, enabled: true, image: "", favicon: true }); ve(); };
      P.editorBind(host.querySelector("[data-pet-editor]"), cur, (patch, tam) => P.setCfg(patch, tam), OPTS_ED);
    };
    ve();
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
  function uiLangChoices(s) {
    return (s && (s.ui_lang_list || s.lang_list)) || [];
  }

  // What the SERVER stores for an interface language. It only knows its own registry (vi, en), and an
  // unknown code there turns into Vietnamese. A dashboard-only dictionary is therefore stored as
  // English, the same fallback the dashboard uses for keys that dictionary does not translate yet.
  function uiLangForServer(ma, s) {
    const full = (s && s.lang_list) || [];
    if (full.some(l => l.ma === ma)) return ma;
    return full.some(l => l.ma === "en") ? "en" : ma;
  }

  async function renderSettings(el, tab = "general") {
    const gen = _renderGen;               // chốt token: nếu user đổi trang trong lúc await → bỏ render này
    parkQuickSet();                       // giữ #quickSet an toàn TRƯỚC khi ghi đè cviewBody
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    const s = await freshSettings();
    if (gen !== _renderGen) return;       // đã sang trang khác → KHÔNG ghi đè trang mới bằng nội dung cũ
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
    // Language here is the INTERFACE's only (owner, 2026-11-15): Javis replies in the language of whoever writes,
    // like Claude or ChatGPT, so the "Javis replies in" picker is gone. A fixed reply language is said in the chat or
    // written in the profile.
    const lc = s.locale || {};
    const uiLang = (window.JavisI18n && JavisI18n.lang()) || "vi";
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
        ${infoBody(`${esc(t("settings.ui_lang.hint"))}
          <b>${esc(t("settings.ui_lang.beta"))}</b>`)}
        <div class="qs-field">
          <label class="qs-lbl" for="vpTz">${esc(t("settings.tz.title"))}${infoBtn()}</label>
          <select class="js-input" id="vpTz">
            ${window.JavisTz ? JavisTz.options(tzName) : opt(tzName, tzName, tzName)}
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
    </div>`;
    // Text size box: drawn by text-size-box.js (lazy group "textsize"), so start-up does not carry it.
    if (window.JavisNapCham) window.JavisNapCham.goi("textsize", () => window.JavisTextSizeBox.render(el.querySelector("#vpTextSizeBox")));
    const host = el.querySelector(".cs-host");
    const qs = document.getElementById("quickSet");
    if (qs && host) host.appendChild(qs);         // nhúng bộ điều khiển cũ vào trang (giữ handler)
    // Phải chạy TRƯỚC vòng nối [data-settings-go] bên dưới: nút "Bật ngay" nằm trong khối vừa
    // nhúng, và nó dựa vào chính vòng đó để nối hành động chuyển trang.
    await renderTfaRow();
    if (gen !== _renderGen) return;
    // Khối tài khoản vừa nhúng do app.js nuôi, và đường vào trang này KHÔNG đi qua
    // openSettings() - không gọi cái này thì ô "Tài khoản" trống trơn, ô mật khẩu hiện tại
    // không hiện ra, và nút Lưu tưởng là chưa có tài khoản nên bấm không ăn.
    if (window.__javisRefreshAuthRow) { try { await window.__javisRefreshAuthRow(); } catch (e) {} }
    if (gen !== _renderGen) return;
    if (tab === "general" && qs && !qs.dataset.generalReady && window.__javisRefreshExtras) {
      try { window.__javisRefreshExtras(); qs.dataset.generalReady = "true"; } catch (e) {}
    }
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
      if (selTz) selTz.onchange = async () => {
        const r = await saveSetting("locale", { tz: selTz.value });
        if (r && r.ok) { showTzNow(); toast(t("settings.tz.saved")); }
        else { selTz.value = tzName; showTzNow(); toast((r && r.error) || t("settings.save_failed"), true); }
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
    const refreshSettings = () => { if (gen !== _renderGen) return; _settings = null; renderPage("settings"); };
    const graphToggle = document.getElementById("setGraphToggle");
    if (graphToggle) graphToggle.onclick = async () => {
      graphToggle.disabled = true;
      const next = !graphOn;
      await saveSetting("dashboard", { graph_enabled: next });
      graphEnabled = next; recomputeGraph(); refreshSettings();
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
      if (gen !== _renderGen || !j.supported) return;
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
        if (gen !== _renderGen) return;
        if (r.ok) { document.getElementById("setAutoStatus").textContent = ""; loadAutostart(); }
        else { document.getElementById("setAutoStatus").innerHTML = WARN_ICON + " " + esc(r.error || window.t("app.err_cap")); button.disabled = false; }
      };
    };
    if (tab === "general") loadAutostart();
  }

  // ============================================
  // Trang TRÒ CHUYỆN - khung chat toàn khung (mượn node chat của cockpit + sidebar lịch sử)
  // Không nhân đôi bộ máy chat: relocate chính #chatArea/#attachBar/#modelBar/#hudVoice
  // (giữ nguyên mọi handler + WebSocket + streaming đã gắn trong app.js) rồi TRẢ về HUD khi
  // rời trang. Cùng một cuộc trò chuyện hiển thị ở cả màn Javis lẫn tab này.
  // ============================================
  // attachBar lives INSIDE #hudVoice since 0.153.0, so it is no longer borrowed on its own.
  // bgStrip left this list on 2026-11-29: it lives in the header status line now, the same on every page.
  const CHAT_NODE_IDS = ["callBar", "chatArea", "goalBar", "modelBar", "hudVoice"];
  let _chatSlots = [];        // vị trí gốc từng node để trả về đúng chỗ trong HUD

  function _injectChatCss() {
    if (document.getElementById("cp-css")) return;
    const css = `
    body.on-chat .cview-head{ display:none; }
    body.on-chat .cview-body{ padding:0; overflow:hidden; }
    /* Ẩn hẳn THÂN HUD (metrics/graph/panels) khi ở tab chat. cview fade-in 200ms của Alpine
       + canvas WebGL bị đẩy lớp compositing có thể để lộ HUD phía sau (loé orb) lúc mở tab. Giữ
       .hud-top (thanh trên toàn cục) hiển thị. Rời tab (bỏ .on-chat) HUD tự hiện lại + graph thức. */
    body.on-chat .hud-body{ visibility:hidden; }
    .chatpage{ display:flex; height:100%; min-height:0; position:relative; }
    .chatpage-side{ width:var(--cp-side-w, 280px); flex:none; display:flex; flex-direction:column; gap:10px;
      min-height:0; padding:14px 12px; border-right:1px solid var(--glass-brd); background:var(--surface-1); }
    .chatpage-main{ flex:1 1 auto; min-width:0; display:flex; flex-direction:column; min-height:0; padding:14px 20px 8px; }
    .chatpage-bar{ display:flex; align-items:center; gap:10px; padding:0 4px 10px; flex:none; }
    /* Chip project lùi hẳn về mép phải, để chip dính ngay sau tên cuộc chat thì nó trông như
       một nút chứ không phải nhãn của cuộc chat. */
    .chatpage-bar .proj-chip-host{ margin-left:auto; }
    .cp-ico-btn{ background:none; border:1px solid var(--border); color:var(--text2); border-radius:8px;
      padding:4px 10px; cursor:pointer; font-size:14px; line-height:1; }
    .cp-ico-btn:hover{ color:var(--accent); border-color:var(--accent); }
    .cp-ico-btn .ic{ vertical-align:-2px; }
    /* Thu gọn cột Hội thoại/Thư mục như sidebar (chủ yêu cầu 27/08): desktop thu về dải
       hẹp chỉ còn nút mở lại (.side-thu, có nhớ), màn hẹp giữ drawer như cũ. Nút thu nằm
       ngay góc panel (cùng icon panel-left với nút thu rail).
       0.243.0: the clock button on the title bar duplicated that corner button, so on a
       computer it is gone; on a phone the title bar keeps a panel-left button that opens the
       drawer, and the same corner button closes it. */
    .cp-side-toggle{ display:none; }
    .cside-thu-btn, .cside-expand{ display:none; }
    .chatpage-side .cside-tabs{ padding-right:34px; }
    .cside-thu-btn{ display:flex; align-items:center; justify-content:center;
      position:absolute; top:16px; right:10px; width:27px; height:27px; border-radius:7px;
      border:1px solid var(--border); background:none; color:var(--text3); cursor:pointer; }
    .cside-thu-btn:hover{ color:var(--accent); border-color:var(--accent); }
    @media (min-width:861px){
      .chatpage-side{ position:relative; }
      .chatpage.side-thu .chatpage-side{ width:46px; padding:14px 8px; align-items:center; overflow:hidden; }
      .chatpage.side-thu .chatpage-side > :not(.cside-expand){ display:none; }
      .chatpage.side-thu .chatpage-side > .cside-expand{ display:flex; align-items:center;
        justify-content:center; width:30px; height:30px; flex:none; border-radius:8px;
        border:1px solid var(--border); background:none; color:var(--text2); cursor:pointer; }
      .chatpage.side-thu .chatpage-side > .cside-expand:hover{ color:var(--accent); border-color:var(--accent); }
    }
    /* 0.251.0: conversation name at the start of the bar (beside the drawer button on a phone). Quiet by default (no border, a hairline
       divider in front) so it reads as the page's heading rather than a third button. It shrinks
       before the chips on the right do. Hover shows a soft background and the pencil that says a
       click renames it. Long names end in an ellipsis. */
    .cp-conv-host{ flex:0 100 auto; min-width:0; display:flex; align-items:center; gap:8px; }
    .cp-conv-host:empty{ display:none; }
    .cp-conv-host::before{ content:""; flex:none; width:1px; height:18px; background:var(--border); }
    .cp-conv{ display:inline-flex; align-items:center; gap:6px; min-width:0; max-width:100%;
      background:none; border:0; border-radius:8px; padding:4px 8px; margin-left:-4px; cursor:pointer;
      color:var(--text); font:500 16px/1.3 var(--font); transition:background .15s ease;
      animation:cpConvIn .22s ease; }
    .cp-conv-t{ overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .cp-conv .ic{ flex:none; color:var(--text3); opacity:0; transition:opacity .15s ease; }
    .cp-conv:hover{ background:var(--surface-1); }
    .cp-conv:hover .ic, .cp-conv:focus-visible .ic{ opacity:1; }
    .cp-conv.is-new{ color:var(--text3); font-weight:400; cursor:default; }
    .cp-conv.is-new:hover{ background:none; }
    @keyframes cpConvIn{ from{ opacity:0; transform:translateY(2px); } to{ opacity:1; transform:none; } }
    @media (prefers-reduced-motion:reduce){ .cp-conv{ animation:none; } }
    .chatpage-slot{ flex:1 1 auto; min-height:0; display:flex; flex-direction:column; gap:10px; }
    /* Mở file từ tab Thư mục (desktop): trình sửa bên TRÁI, khung chat co thành CỘT PHẢI
       y như màn Javis - hội thoại ở trên, ô nhập dưới đáy cột (chủ chỉnh 27/08: bản xếp
       chồng dọc trước đó để chat nằm TRÊN trình sửa theo thứ tự DOM, nhìn ngược). Grid
       đặt chỗ theo ô nên thứ tự DOM không còn quyết định vị trí. Màn hẹp giữ lối cũ:
       trình sửa chiếm chỗ (luật display:none nằm trong khối @media 860px bên dưới),
       node chat còn nguyên nên đóng trình sửa là chat về đủ. */
    /* flex-direction COLUMN chứ không để mặc định row: trình sửa là MỘT khối xếp dọc trong
       khung này. Để row thì nó thành item của một hàng ngang, và item hàng ngang có
       min-width:auto = min-content -> nó TỪ CHỐI co lại, tràn sang phải đè lên cột hội thoại
       (lỗi chủ repo báo 27/08: chữ bên phải bị cắt mất mép trái). min-width:0 ở cả hai tầng
       là chốt thật của chuyện đó. */
    .chatpage-edit{ display:none; position:relative; flex:1 1 auto; min-height:0;
      flex-direction:column; min-width:0; }
    .chatpage-main.edit-on > .chatpage-edit{ display:flex; }
    .cedit-thu-btn, .cedit-expand{ display:none; }
    /* Icon panel-left lật gương = panel-right: bộ icon chưa đóng gói panel-right, và thêm
       icon mới cần chạy gen_icons (tải mạng) - lật CSS rẻ hơn mà cùng nghĩa. */
    .cedit-thu-btn svg, .cedit-expand svg{ transform:scaleX(-1); }
    @media (min-width:861px){
      /* Bản 0.47.5 nhét CẢ cụm nhập (file chip + thanh model + ô nhập) vào cột phải 340px
         nên chật cứng - chủ chỉnh lại: y như màn Javis, các thanh đó phải TRẢI DÀI TOÀN BỀ
         RỘNG dưới cùng (ở màn Javis chúng nằm NGOÀI .hud-body, vắt ngang đáy), chỉ có
         HỘI THOẠI đứng cột phải. Slot tan vào lưới bằng display:contents để từng con của
         nó tự nhận ô grid riêng. */
      .chatpage-main.edit-on{ display:grid; column-gap:14px;
        grid-template-columns:minmax(0,1fr) 340px;
        grid-template-rows:auto minmax(0,1fr) auto auto auto auto; }
      .chatpage-main.edit-on > .chatpage-bar{ grid-row:1; grid-column:1 / -1; }
      .chatpage-main.edit-on > .chatpage-edit{ grid-row:2; grid-column:1; min-width:0; }
      .chatpage-main.edit-on > .chatpage-slot{ display:contents; }
      .chatpage-main.edit-on > .chatpage-slot > *{ max-width:none; }
      .chatpage-main.edit-on > .chatpage-slot > .transcript{ grid-row:2; grid-column:2;
        min-height:0; overflow-y:auto; border-left:1px solid var(--border); padding-left:12px; }
      .chatpage-main.edit-on > .chatpage-slot > .attach-bar{ grid-row:4; grid-column:1 / -1; }
      .chatpage-main.edit-on > .chatpage-slot > .model-bar{ grid-row:5; grid-column:1 / -1; }
      .chatpage-main.edit-on > .chatpage-slot > .hud-voice{ grid-row:6; grid-column:1 / -1; }
      /* Nút thu khung hội thoại phải - đè lên góc trên-phải cột hội thoại (grid cho phép
         hai item cùng ô; slot display:contents nên không dùng position:absolute được). */
      /* z-index 6, above the chat outline strip (#chatMarks, z-index 4, chat-marks.js): that strip runs the full height of
         the right edge, so at 3 it covered this button, a hover opened the outline and a click never reached the button. */
      .chatpage-main.edit-on > .chatpage-slot > .cedit-thu-btn{ display:flex; grid-row:2;
        grid-column:2; justify-self:end; align-self:start; z-index:6; margin:2px 2px 0 0;
        align-items:center; justify-content:center; width:26px; height:26px; border-radius:7px;
        border:1px solid var(--border); background:var(--bg2); color:var(--text3); cursor:pointer; }
      .chatpage-main.edit-on > .chatpage-slot > .cedit-thu-btn:hover{ color:var(--accent); border-color:var(--accent); }
      /* Thu: chỉ CỘT HỘI THOẠI co vào phải - ô nhập vẫn trải dài dưới cùng. */
      .chatpage-main.edit-on.echat-thu{ grid-template-columns:minmax(0,1fr) 44px; }
      .chatpage-main.edit-on.echat-thu > .chatpage-slot > .transcript,
      .chatpage-main.edit-on.echat-thu > .chatpage-slot > .cedit-thu-btn{ display:none; }
      .chatpage-main.edit-on.echat-thu > .chatpage-slot > .cedit-expand{ display:flex; grid-row:2;
        grid-column:2; justify-self:center; align-self:start; align-items:center;
        justify-content:center; width:30px; height:30px; border-radius:8px;
        border:1px solid var(--border); background:none; color:var(--text2); cursor:pointer; }
      .chatpage-main.edit-on.echat-thu > .chatpage-slot > .cedit-expand:hover{ color:var(--accent); border-color:var(--accent); }
    }
    /* Trình sửa vốn là lớp nổi neo trong .hud-center; ở đây nó là một khối bình thường của
       cột chat, nên gỡ inset/z-index đi kẻo nó bung ra ngoài khung. TRỪ khi đang phóng to
       (.ne-full) - lúc đó nó cố ý phủ kín màn hình, và :not() giữ cho khối CSS này không
       vô hiệu hoá nút phóng to (hai selector cùng độ ưu tiên, khối này nạp sau nên thắng). */
    .chatpage-edit > .note-editor:not(.ne-full){ position:static; inset:auto; z-index:auto;
      flex:1 1 auto; min-height:0; min-width:0; border-radius:12px; }
    .chatpage-slot > *{ width:100%; max-width:900px; margin-left:auto; margin-right:auto; }
    .chatpage-slot .transcript{ flex:1 1 auto; min-height:0; max-height:none; background:transparent; }
    /* Khung nhập giữ NGUYÊN bộ mặt của thanh nhập ở màn Javis (--bg2 + bo 18px). Trước đây
       gõ cứng rgba(24,24,34,.6) nên tông sáng lòi ra một dải xám đen giữa nền giấy. */
    .chatpage-slot .hud-voice{ background:var(--bg2); border:1px solid var(--border); border-radius:24px; }
    .chatpage-slot .attach-bar{ flex:none; }
    /* Màn hẹp: cả hàng tiêu đề phải nằm gọn MỘT dòng. Trước đây tiêu đề "Trò chuyện với Javis"
       xuống bốn dòng và chữ "Thu nhỏ" xuống hai dòng, đẩy khung chat tụt hẳn xuống - chủ repo
       chụp lại đúng cảnh đó. Nay hàng này nhẹ hẳn: tiêu đề tĩnh, nhãn engine và nút "Thu nhỏ" về
       màn Javis đều đã bỏ (nút này bỏ 28/11/2026: bộ não không còn là trang chính, và nó chiếm chỗ
       khiến nút mục lục dính vào chip project), chỉ còn nút mở ngăn hội thoại, tên cuộc chat và
       chip project ở mép phải (tự cắt, xem style.css). */
    @media (max-width:860px){
      /* Màn hẹp không đủ chỗ xếp chồng trình sửa + chat → trình sửa chiếm chỗ như cũ. */
      .chatpage-main.edit-on > .chatpage-slot{ display:none; }
      .chatpage-bar{ gap:6px; min-width:0; }
      .cp-side-toggle{ display:inline-flex; align-items:center; padding:4px 8px; }
      .cside-thu-btn{ width:34px; height:34px; top:12px; }
      .chatpage-side .cside-tabs{ padding-right:42px; }
      .chatpage-side{ position:absolute; left:0; top:0; bottom:0; z-index:6; width:min(84vw,300px);
        transform:translateX(-105%); transition:transform .2s ease; box-shadow:10px 0 40px var(--shadow-veil); background:var(--bg); }
      .chatpage.side-open .chatpage-side{ transform:none; }
      /* NỀN MỜ. Ngăn kéo này trước đây mở ra mà không có nền, và đóng lại được đúng ba đường -
         cả ba đều TẮT khi mở một file để sửa: nút bật/tắt nằm trên thanh tiêu đề thì bị chính
         ngăn kéo (84vw) che, chạm vào khung chat thì khung chat đang bị ẩn nhường chỗ cho
         trình sửa, còn chạm một dòng hội thoại thì đang ở tab Thư mục làm gì có dòng nào.
         Kết quả: ngăn kéo dính cứng giữa màn hình, không cách nào đóng (chủ repo báo 01/09).
         Nền mờ vừa nói cho mắt biết "chạm ra ngoài là đóng", vừa là chỗ hứng cú chạm đó.
         z-index 5: trên nội dung, dưới chính ngăn kéo (6). */
      .chatpage.side-open::before{ content:""; position:absolute; inset:0; z-index:5;
        background:var(--scrim); }
      .chatpage-main{ padding:10px 12px 12px; }
    }`;
    const st = document.createElement("style"); st.id = "cp-css"; st.textContent = css; document.head.appendChild(st);
  }

  // DỜI một node đang cuộn thì trình duyệt ĐẶT LẠI scrollTop về 0. Đây là lý do chủ repo báo
  // (2026-08-12) "mở hội thoại cũ thì luôn bắt đầu từ câu hỏi đầu tiên": bấm một phiên ở cột
  // Lịch sử → app.js nạp tin rồi cuộn xuống đáy → NGAY SAU ĐÓ trang Trò chuyện mượn #chatArea,
  // và cú dời node xoá sạch vị trí vừa đặt. Không lỗi nào hiện ra, chỉ là mỗi lần mở đều rơi
  // về đầu một hội thoại có khi dài hàng trăm tin.
  //
  // Nhớ theo PIXEL là sai: cột chat ở màn chính hẹp hơn khung ở trang Trò chuyện, nên cùng nội
  // dung mà xuống dòng khác đi và scrollHeight đổi hẳn. Phải neo vào MỘT TIN NHẮN cụ thể rồi
  // đặt lại đúng tin đó về đúng chỗ cũ trên màn hình.
  function _neoCuon() {
    const ca = document.getElementById("chatArea");
    if (!ca) return null;
    // Đang ở đáy thì neo là "đáy" chứ không phải một tin cụ thể: có tin mới tới trong lúc
    // chuyển trang thì vẫn phải nằm ở đáy, đó mới là chỗ người dùng muốn về.
    if (ca.scrollHeight - ca.scrollTop - ca.clientHeight < 90) return { day: true };
    const tren = ca.getBoundingClientRect().top;
    for (let i = 0; i < ca.children.length; i++) {
      const n = ca.children[i], r = n.getBoundingClientRect();
      if (r.bottom > tren) return { day: false, node: n, lech: r.top - tren };
    }
    return { day: true };
  }
  function _thaCuon(neo) {
    if (!neo) return;
    const dat = () => {
      const ca = document.getElementById("chatArea");
      if (!ca) return;
      if (neo.day || !neo.node || !neo.node.isConnected) { ca.scrollTop = ca.scrollHeight; return; }
      ca.scrollTop += neo.node.getBoundingClientRect().top - ca.getBoundingClientRect().top - neo.lech;
    };
    dat();
    // Lần hai ở khung hình sau: lúc gọi dat() lần đầu, trang mới vừa dựng xong DOM nhưng bề
    // rộng cuối cùng chưa chốt, nên đo được một con số rồi nó lệch đi ngay sau đó.
    try { requestAnimationFrame(dat); } catch (e) {}
  }

  function _borrowChatNodes(into) {
    const neo = _neoCuon();
    _chatSlots = [];
    CHAT_NODE_IDS.forEach(id => {
      const n = document.getElementById(id);
      if (!n) return;
      _chatSlots.push({ node: n, parent: n.parentNode, next: n.nextSibling });
      into.appendChild(n);
    });
    _thaCuon(neo);
  }
  // ===== Cho tab "Thư mục" của khung chat MƯỢN chính panel Vault =====
  // Không dựng lại cây thứ hai. Bản đầu của tính năng này viết hẳn một module cây riêng, và
  // chủ repo chỉ ra ngay: "sao không bê nguyên cái cây y hệt bên Javis sang mà phải dựng lại".
  // Đúng - cây Vault đã có sẵn tìm theo tên/nội dung, tạo file, tạo thư mục, làm mới, tô sáng
  // file đang mở. Dựng bản thứ hai là chép lại từng đó thứ rồi để hai bản trôi lệch nhau.
  // Mượn node y như cách trang này vẫn mượn #chatArea: cùng một cây, chỉ đổi chỗ đứng.
  // ===== Trình sửa file đứng TRÊN khung chat khi mở file từ tab Thư mục =====
  // Ở màn chính, trình sửa là lớp nổi đè lên visual não - chỗ đó rỗng nên đè là hợp lý. Ở
  // trang Trò chuyện, desktop XẾP CHỒNG: trình sửa trên, khung chat rút gọn ở dưới - chủ
  // repo đổi ý 27/08 (trước đó muốn ẩn hẳn): vừa sửa file vừa nhắn Javis về file đó.
  // Màn hẹp vẫn ẩn hẳn khung chat vì không đủ chỗ. Xem khối CSS .chatpage-main.edit-on.
  // Vẫn MƯỢN chính #noteEditor chứ không dựng trình sửa thứ hai - cùng lý do với cây Vault.
  // `into` = khung sẽ mượn trình sửa. Bỏ trống = khung của trang Trò chuyện (#chatPageEdit).
  // Từ 0.33.4 trang Tệp tin cũng mượn chính node này (#fmEdit) thay vì bật popup riêng - một
  // trình sửa duy nhất cho cả app, không có bản nghèo hơn ở góc nào nữa.
  let _neSlot = null;
  // ============================================================
  // Cột trái của .chatpage: MỘT bản luật cho mọi trang dùng khung này
  // ============================================================
  //
  // Trang Trò chuyện và trang Code dùng CHUNG bộ lớp `.chatpage*`, nhưng trước 0.64.13 mỗi
  // trang tự viết phần bật/tắt cột trái, và trang Code viết sai: nó `toggle("side-thu")` -
  // lớp THU GỌN của máy tính - trong khi màn hẹp chỉ hiểu lớp `side-open`. Kết quả trên điện
  // thoại là bấm nút lịch sử mà không có gì xảy ra (chủ repo báo 23/09, dựng lại được ở 390px:
  // sau cú bấm, cột trái vẫn nằm ở x = -315).
  //
  // Nên phần này thành MỘT hàm dùng chung. Trang nào cũng gọi nó thì không còn chỗ để hai bản
  // trôi lệch nhau - đúng lý lẽ mà chính coding.js đã viết khi nó quyết định mượn bộ lớp
  // `.chatpage*` thay vì chép ra bộ thứ hai.
  //
  //   page: node `.chatpage`    sideEl: node cột trái    slot: khung nội dung (có thể null)
  //
  // Trả về hàm `bat()` để nút bật/tắt của trang gọi: màn hẹp thì mở/đóng ngăn kéo, máy tính
  // thì thu/mở cột và nhớ lựa chọn.
  // Xoay ngang / đổi cỡ cửa sổ: ngăn kéo đang mở mà nhảy sang bố cục máy tính thì lớp
  // `side-open` treo lại vô nghĩa. Dọn luôn cho sạch.
  //
  // ONE listener for every page built on `.chatpage` (2026-11-12), looking the open drawers up when the width changes.
  // It used to be added on every render, and the browser keeps a MediaQueryList that has a listener for as long as the
  // document lives, so each closure held that render's whole page: every visit to Chat leaked its DOM (measured after a
  // forced garbage collection: 1,461 nodes and 167 listeners per visit, 336 nodes per visit to Coding).
  let _narrowWatchOn = false;
  function _watchNarrowOnce() {
    if (_narrowWatchOn) return;
    _narrowWatchOn = true;
    try {
      window.matchMedia("(max-width: 860px)").addEventListener("change", (e) => {
        if (e.matches) return;
        document.querySelectorAll('[data-cot-trai-da-neo="1"].side-open').forEach((p) => p.classList.remove("side-open"));
      });
    } catch (e) {}
  }
  function _neoCotTrai(page, sideEl, slot) {
    if (!page || page.dataset.cotTraiDaNeo === "1") return function () {};
    page.dataset.cotTraiDaNeo = "1";
    const hep = () => window.matchMedia("(max-width: 860px)").matches;
    const dong = () => { if (hep()) page.classList.remove("side-open"); };
    // BA đường đóng, và cả ba đều cần: chạm nội dung, chạm nền mờ, chạm một mục trong danh
    // sách. Thiếu đường nền mờ thì lúc trình sửa chiếm chỗ khung chat, ngăn kéo dính cứng
    // giữa màn hình không cách nào đóng (lỗi thật 01/09).
    if (slot) slot.addEventListener("click", dong);
    page.addEventListener("click", (e) => { if (e.target === page) dong(); });
    if (sideEl) sideEl.addEventListener("click", (e) => { if (e.target.closest(".cside-item")) dong(); });
    _watchNarrowOnce();
    return function bat() {
      if (hep()) { page.classList.toggle("side-open"); return; }
      const thu = !page.classList.contains("side-thu");
      page.classList.toggle("side-thu", thu);
      try { localStorage.setItem("javis_chatside_thu", thu ? "1" : "0"); } catch (e) {}
    };
  }
  if (typeof window !== "undefined") window.JavisNeoCotTrai = _neoCotTrai;

  // 0.243.0 (owner, 20/10/2026): the clock button on the title bar did exactly what the
  // panel-left button in the column corner does, so the column now has ONE pair of buttons:
  // collapse in its corner, expand on the narrow strip left behind. On a phone the column is
  // a drawer, so the same corner button closes the drawer and the title bar keeps only a
  // panel-left button to open it (CSS hides that one on a computer).
  // Call AFTER JavisChatSide.mount: mount rewrites the column's innerHTML and would drop them.
  function _setSideFolded(page, folded) {
    page.classList.toggle("side-thu", folded);
    try { localStorage.setItem("javis_chatside_thu", folded ? "1" : "0"); } catch (e) {}
  }
  function _addSideFoldButtons(page, sideEl) {
    if (!page || !sideEl) return;
    sideEl.querySelectorAll(":scope > .cside-thu-btn, :scope > .cside-expand").forEach((n) => n.remove());
    const narrow = () => window.matchMedia("(max-width: 860px)").matches;
    const foldBtn = document.createElement("button");
    foldBtn.className = "cside-thu-btn"; foldBtn.type = "button";
    foldBtn.title = window.t("cs.cp_side_collapse"); foldBtn.dataset.i18nTitle = "cs.cp_side_collapse";
    foldBtn.setAttribute("aria-label", foldBtn.title); foldBtn.dataset.i18nAria = "cs.cp_side_collapse";
    foldBtn.innerHTML = ic("panel-left");
    foldBtn.onclick = () => {
      if (narrow()) page.classList.remove("side-open");
      else _setSideFolded(page, true);
    };
    const openBtn = document.createElement("button");
    openBtn.className = "cside-expand"; openBtn.type = "button";
    openBtn.title = window.t("cs.cp_side_expand"); openBtn.dataset.i18nTitle = "cs.cp_side_expand";
    openBtn.setAttribute("aria-label", openBtn.title); openBtn.dataset.i18nAria = "cs.cp_side_expand";
    openBtn.innerHTML = ic("panel-left");
    openBtn.onclick = () => _setSideFolded(page, false);
    sideEl.appendChild(foldBtn); sideEl.appendChild(openBtn);
  }
  if (typeof window !== "undefined") window.JavisSideFoldButtons = _addSideFoldButtons;

  function _borrowNoteEditor(into) {
    const ed = document.getElementById("noteEditor");
    // Bỏ trống `into` = tự tìm khung của trang ĐANG mở. Có HAI trang mượn khung chat và cùng
    // mang lớp body.on-chat: Trò chuyện (#chatPageEdit) và Cộng sự (#wsEdit). Trước 0.59.2 chỗ
    // này tra cứng #chatPageEdit, nên ở trang Cộng sự `into` là null và cú bấm vào một file .md
    // trong chat LẶNG LẼ không làm gì - không lỗi, không toast, chỉ là không có gì mở ra.
    // Khung nào nhận trình sửa thì TỰ KHAI bằng `data-ne-host`, thay cho danh sách id viết
    // cứng ở đây. Danh sách cứng đã cắn hai lần đúng một kiểu: trang Cộng sự (0.59.2) rồi
    // trang Coding (0.63.4) mở file ra LẶNG LẼ không có gì xảy ra, vì tên khung của trang mới
    // không có trong danh sách. Không lỗi, không toast, nên rất khó đoán ra.
    // The Teams page (2026-11-15) bit a third time the same way: no frame at all, so the editor opened behind the page.
    // It now has its own frame, and openVaultPath sends any page without one to the popup editor (_neCanDock).
    // Mỗi lúc chỉ một trang dựng trong cviewBody nên chỉ có tối đa một khung mang dấu này.
    into = into || document.querySelector("[data-ne-host]");
    if (!ed || !into) return false;
    if (!_neSlot) _neSlot = { node: ed, parent: ed.parentNode, next: ed.nextSibling };
    into.appendChild(ed);
    const main = into.parentNode;
    if (main && main.classList) main.classList.add("edit-on");
    // Màn hẹp: trình sửa vừa chiếm chỗ khung chat, mà ngăn kéo Hội thoại/Thư mục thì vẫn đang
    // mở đè lên nó. Đóng ngay tại ĐÂY vì đây là chỗ MỌI đường mở file đi qua (bấm file trong
    // cây, bấm [[wikilink]], bấm chip file đang ghim) - gắn ở từng handler là sót đường.
    try {
      const _cp = document.getElementById("chatPage");
      if (_cp && window.matchMedia("(max-width: 860px)").matches) _cp.classList.remove("side-open");
    } catch (e) {}
    return true;
  }
  function _returnNoteEditor() {
    const s = _neSlot; if (!s || !s.parent) return;
    // Khung đang mượn = CHA hiện tại của node, không tra cứng #chatPageEdit: giờ có hai trang
    // cùng mượn được, tra cứng một cái là trang kia không bao giờ bỏ được lớp .edit-on.
    const into = s.node.parentNode;
    const main = into && into.parentNode;
    if (main && main.classList) main.classList.remove("edit-on");
    if (s.next && s.next.parentNode === s.parent) s.parent.insertBefore(s.node, s.next);
    else s.parent.appendChild(s.node);
    _neSlot = null;
    // Rời trang trong khi đang phóng to: trình sửa về lại khung cũ nên lớp ne-full-on phải
    // tắt theo, không thì .cview còn đứng trên rail dù chẳng còn gì phóng to.
    _neSyncFull();
  }

  let _vaultSlot = null;
  function _borrowVaultPanel(into) {
    const n = document.querySelector(".hud-left");
    if (!n || !into) return false;
    if (_vaultSlot && _vaultSlot.node === n) { into.appendChild(n); return true; }
    _vaultSlot = { node: n, parent: n.parentNode, next: n.nextSibling };
    into.appendChild(n);
    try { renderVaultTree(); } catch (e) {}
    return true;
  }
  function _returnVaultPanel() {
    const s = _vaultSlot; if (!s || !s.parent) return;
    if (s.next && s.next.parentNode === s.parent) s.parent.insertBefore(s.node, s.next);
    else s.parent.appendChild(s.node);
    _vaultSlot = null;
  }
  if (typeof window !== "undefined") {
    window.JavisSetupConnect = (provider, panel, done) => {
      const complete = () => { if (panel.isConnected) done(); };
      const message = panel.appendChild(document.createElement("div"));
      if (provider === "openai-oauth") {
        message.id = "oauthMsg";
        return startOauthLogin(panel, complete);
      }
      message.id = "cliTokMsg";
      return startClaudeToken(panel, panel, "signin", "", complete);
    };
    window.JavisVaultPanel = { borrow: _borrowVaultPanel, giveBack: _returnVaultPanel };
    // Cửa chuyển trang cho module ngoài (vd nút "Tạo Agent" ở trang Chatbot). Phơi navigateTo
    // chứ không để module tự đặt store.active: navigateTo còn dọn trang cũ, cất #quickSet và
    // vẽ lại đồ thị - bỏ qua mấy bước đó là để lại rác của trang trước trên trang sau.
    // `go` đi qua store Alpine chứ không gọi thẳng `navigateTo`: store còn BUNG NHÓM chứa trang
    // vừa mở. Gọi thẳng thì mở trang bằng lời xong thanh bên vẫn gập, người dùng tưởng Javis
    // không hiểu "mở dropdown". Không có store (trang chưa dựng xong) thì lui về navigateTo.
    function _navStore() {
      try { return window.Alpine && window.Alpine.store("nav"); } catch (e) { return null; }
    }
    window.JavisNav = {
      // For the mascot menu (pet-menu.js): the rail icon of a page, and whether this Javis has that page at all.
      iconName(id) { return VIEW_ICON[id] || ""; },
      has(id) { return Object.prototype.hasOwnProperty.call(VIEW_META, id); },
      go(id) { const s = _navStore(); if (s && typeof s.go === "function") s.go(id); else navigateTo(id); },
      // Bung một NHÓM trên thanh bên mà KHÔNG đổi trang. Trả false nếu không có nhóm đó.
      openGroup(groupId) {
        const g = RAIL_GROUPS.find(gr => gr.id === groupId);
        const s = _navStore();
        if (!g || !s) return false;
        s.toggleGroup(g.label, true);
        if (s.collapsed) s.toggleCollapsed();   // đang thu gọn thì bung ra, không thì mở nhóm cũng vô hình
        return true;
      },
      setCollapsed(thu) {
        const s = _navStore();
        if (!s) return false;
        if (!!s.collapsed !== !!thu) s.toggleCollapsed();
        return true;
      },
      groupIds() { return RAIL_GROUPS.map(g => g.id).filter(Boolean); },
      // Trang đang mở. app.js hỏi để biết có nên nạp lại cockpit ngay hay hoãn tới lúc về
      // màn chính (xem capNhatManChinh bên app.js).
      active() { const s = _navStore(); return (s && s.active) || "home"; },
      // Trang đang mở có đang GIỮ khung chat và tự mở phiên của nó không. Cộng sự mở phiên
      // agent:<slug>/workflow:<slug>, Coding mở phiên của repo - cả hai đều KHÔNG phải cuộc
      // chính của brain, nên lúc đổi brain app.js không được nhớ hay khôi phục phiên vào đây.
      giuKhungChat() { return _chatSlots.length > 0 && TRANG_GIU_CHAT.includes(this.active()); },
    };
  }

  // Trang MƯỢN khung chat và tự mở phiên riêng của nó (không phải cuộc chính của brain).
  // Trang "chat" cố ý KHÔNG nằm đây: nó chính là cuộc chính.
  const TRANG_GIU_CHAT = ["workspace", "coding"];

  function _returnChatNodes() {
    // Rời trang Trò chuyện thì trả cây Vault về cột trái màn chính, nếu không màn chính mất
    // hẳn panel Vault và người dùng tưởng app hỏng. Trình sửa cũng vậy - nó đang nằm trong
    // khung sắp bị xoá, không trả về là mất luôn node và mở file ở màn chính sẽ trắng trơn.
    _returnNoteEditor();
    _returnVaultPanel();
    const neo = _neoCuon();   // đường VỀ cũng dời node, cũng mất chỗ đọc - xem _neoCuon
    for (let i = _chatSlots.length - 1; i >= 0; i--) {
      const s = _chatSlots[i];
      if (!s.parent) continue;
      if (s.next && s.next.parentNode === s.parent) s.parent.insertBefore(s.node, s.next);
      else s.parent.appendChild(s.node);
    }
    _chatSlots = [];
    document.body.classList.remove("on-chat");
    _thaCuon(neo);
  }

  function renderChat(el) {
    _injectChatCss();
    // Vào lại trang này (vd đổi brain gọi thẳng renderPage) trong khi node đang mượn ở cviewBody
    // cũ → TRẢ về HUD trước, nếu không el.innerHTML bên dưới sẽ xoá luôn #chatArea đang nằm trong đó.
    if (_chatSlots.length) _returnChatNodes();
    document.body.classList.add("on-chat");
    el.innerHTML =
      '<div class="chatpage" id="chatPage">' +
        '<aside class="chatpage-side" id="chatPageSide"></aside>' +
        '<div class="chatpage-main">' +
          '<div class="chatpage-bar">' +
            // Phone only (CSS hides it on a computer): opens the Conversations/Files drawer.
            '<button class="cp-ico-btn cp-side-toggle" type="button" data-i18n-title="cs.cp_side_open" data-i18n-aria="cs.cp_side_open" ' +
              'title="' + esc(window.t("cs.cp_side_open")) + '" aria-label="' + esc(window.t("cs.cp_side_open")) + '">' + ic("panel-left") + '</button>' +
            // The "Thu nhỏ" button back to the Javis screen is gone (owner 2026-11-28): the rail and the
            // phone menu already reach every page, and its room lets the TOC button breathe.
            // 0.251.0: the open conversation's name (sessions-ui.js renderTitle draws it).
            '<span class="cp-conv-host"></span>' +
            // Tiêu đề tĩnh "Trò chuyện với Javis" ĐÃ BỎ (chủ repo yêu cầu 01/09). Nó nói
            // đúng một điều mà rail đang tô sáng và khung trống đã ghi bằng chữ in nghiêng
            // ngay bên dưới, nên nó chỉ ăn chỗ. Chip project lùi về mép phải, chiếm chỗ đó.
            '<span class="proj-chip-host"></span>' +
          '</div>' +
          // Greeting of an empty chat: console.css "Empty chat greeting".
          '<div class="chatpage-slot" id="chatPageSlot"><div class="chat-hello" id="chatHello"><img src="/static/logo.svg" alt="">' +
            '<b data-i18n="chat.hello_title">' + esc(window.t("chat.hello_title")) + '</b>' +
            '<span data-i18n="chat.hello_sub">' + esc(window.t("chat.hello_sub")) + '</span></div></div>' +
          // Chỗ đứng cho TRÌNH SỬA khi mở file từ tab Thư mục. Rỗng và ẩn cho tới lúc đó.
          '<div class="chatpage-edit" id="chatPageEdit" data-ne-host></div>' +
        '</div>' +
      '</div>';
    const page = el.querySelector("#chatPage");
    const slot = el.querySelector("#chatPageSlot");
    _borrowChatNodes(slot);

    // Sidebar lịch sử hội thoại (dùng lại module chung của chat workspace)
    try { if (window.JavisChatSide) window.JavisChatSide.mount(el.querySelector("#chatPageSide")); } catch (e) {}
    // Thanh tiêu đề vừa dựng lại từ đầu nên chip project trong đó đang trống.
    try { if (window.JavisChatSide) window.JavisChatSide.chip(); } catch (e) {}

    // Thu gọn cột Hội thoại/Thư mục: màn hẹp giữ drawer như cũ; desktop thu về dải hẹp
    // và nhớ lựa chọn. Nút thu/mở gắn SAU khi JavisChatSide.mount vì mount ghi đè innerHTML
    // của panel - gắn trước là nút biến mất.
    const sideEl = el.querySelector("#chatPageSide");
    const datSideThu = (thu) => _setSideFolded(page, thu);
    try { if (localStorage.getItem("javis_chatside_thu") === "1") page.classList.add("side-thu"); } catch (e) {}
    _addSideFoldButtons(page, sideEl);
    // Cột Hội thoại/Thư mục kéo được ở đường biên phải (0.148.0, col-resize.js); màn hẹp là ngăn kéo, CSS ẩn tay kéo.
    if (sideEl && window.JavisColResize) {
      // 0.196.0: let go narrower than the fold point and the column folds away, as its collapse button does.
      const oSide = { host: page, varName: "--cp-side-w", key: "javis_cp_side_w", min: 220, max: 560, edge: "right",
        label: "common.resize_chatside", keep: 420, total: () => page.clientWidth,
        collapse: { below: window.JavisColResize.FOLD_AT(220), run: () => datSideThu(true) } };
      window.JavisColResize.apply(oSide);
      window.JavisColResize.attach(sideEl, oSide);
    }
    el.querySelector(".cp-side-toggle").onclick = _neoCotTrai(page, sideEl, slot);
    // Khung chat PHẢI khi đang sửa file (.edit-on): nút thu co vào bên phải + nhớ trạng
    // thái. Nút gắn vào slot SAU khi mượn node chat nên không bị _borrowChatNodes chen chỗ.
    const mainEl = el.querySelector(".chatpage-main");
    if (mainEl && slot) {
      const datEditThu = (thu) => {
        mainEl.classList.toggle("echat-thu", thu);
        try { localStorage.setItem("javis_editchat_thu", thu ? "1" : "0"); } catch (e) {}
      };
      try { if (localStorage.getItem("javis_editchat_thu") === "1") mainEl.classList.add("echat-thu"); } catch (e) {}
      const et = document.createElement("button");
      et.className = "cedit-thu-btn"; et.type = "button";
      et.title = window.t("cs.cp_chat_collapse"); et.dataset.i18nTitle = "cs.cp_chat_collapse"; et.innerHTML = ic("panel-left");
      et.onclick = () => datEditThu(true);
      const em = document.createElement("button");
      em.className = "cedit-expand"; em.type = "button";
      em.title = window.t("cs.cp_chat_expand"); em.dataset.i18nTitle = "cs.cp_chat_expand"; em.innerHTML = ic("panel-left");
      em.onclick = () => datEditThu(false);
      slot.appendChild(et); slot.appendChild(em);
    }
    // Cuộn xuống đáy + focus ô nhập cho tiện gõ ngay
    const ca = document.getElementById("chatArea"); if (ca) ca.scrollTop = ca.scrollHeight;
    const ci = document.getElementById("chatInput"); if (ci) { try { ci.focus(); } catch (e) {} }

    _pageLeave = _returnChatNodes;   // rời tab → trả node về HUD trước khi cviewBody bị ghi đè
  }

  // ============================================
  // Alpine store + boot
  // ============================================
  document.addEventListener("alpine:init", () => {
    Alpine.store("nav", {
      active: "home",
      items: RAIL_ITEMS,
      opened: railOpenSaved(),   // { group id: true|false }
      // "openGroup = label" (a page opened) reveals its group for this visit, never against a fold made by hand.
      get openGroup() { return ""; },
      set openGroup(label) { const g = railGroupByLabel(label); if (g && !(g.id in this.opened)) this.opened[g.id] = true; },
      collapsed: (() => { try { return localStorage.getItem("javis_rail_collapsed") === "1"; } catch (e) { return false; } })(),
      collapseIcon: COLLAPSE_ICON,
      // Alpine không biết từ điển i18n đổi (nó là object thuần), nên phải có một biến
      // ĐẾM phản ứng để đá vào getter. Thiếu nó thì đổi ngôn ngữ xong rail vẫn chữ cũ
      // cho tới khi F5 - một kiểu hỏng nhìn như "lưu không ăn".
      i18nTick: 0,
      // Owner, 19/11/2026: a red dot on Chat, Partners and Team when something there is unread (rail-unread.js), in
      // place of a bell notification for every answer.
      unread: {},
      counts: {},   // { page id: number } shown next to the entry (rail-unread.js); only Tasks has one
      countText(id) { const n = this.counts[id] || 0; return n > 99 ? "99+" : n ? String(n) : ""; },
      countLabel(id) { void this.i18nTick; const n = this.counts[id]; return n && id === "tasks" ? t("nav.count.tasks", { n }) : ""; },
      groupUnread(g) { return !!(g && g.items && g.items.some(it => this.unread[it.id] || this.counts[it.id])); },
      get groups() { void this.i18nTick; return railGroups(); },
      get meta() { void this.i18nTick; return VIEW_META[this.active] || VIEW_META.home; },
      isOpen(label) {
        const g = railGroupByLabel(label);
        return !!g && (g.id in this.opened ? !!this.opened[g.id] : RAIL_OPEN_DEFAULT.includes(g.id));
      },
      toggleGroup(label, force) {
        const g = railGroupByLabel(label);
        if (!g) return;
        this.opened[g.id] = force === undefined ? !this.isOpen(label) : !!force;
        const o = railOpenSaved(); o[g.id] = this.opened[g.id];
        try { localStorage.setItem(RAIL_OPEN_KEY, JSON.stringify(o)); } catch (e) {}
      },
      toggleCollapsed() {   // thu/mở sidebar: thu → chỉ còn icon; mở → đầy chữ. Nhớ lựa chọn qua localStorage.
        this.collapsed = !this.collapsed;
        try { localStorage.setItem("javis_rail_collapsed", this.collapsed ? "1" : "0"); } catch (e) {}
      },
      go(id) {
        const item = RAIL_ITEMS.find(i => i.id === id);
        if (item && item.launch) { item.launch(); recomputeGraph(); return; }  // launcher: không đổi view
        const gl = groupLabelOf(id); if (gl) this.openGroup = gl;   // giữ nhóm chứa mục vừa mở luôn bung ra
        navigateTo(id);
      },
    });
  });

  // ============================================================
  // VAULT EXPLORER (cột trái) - cây lazy + tìm note + editor overlay đè lên não
  // Tái dùng thẳng esc / _fileIcon / fbrain / recomputeGraph (đều trong IIFE này).
  // KHÔNG đụng renderFiles/openVaultTarget (deep-link chat) - openNote là luồng riêng, additive.
  // ============================================================
  const VT_IMG_EXTS = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico"];
  const VT_FRAME_EXTS = [".pdf"];   // trình duyệt tự hiện được -> xem tại chỗ, không mời tải về
  const VT_TEXT_EXTS = [".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".js", ".ts", ".py",
    ".html", ".css", ".toml", ".ini", ".log", ".sh", ".bat", ".xml", ".svg", ".env"];
  let _vtHome = "";            // đường dẫn (theo trần duyệt) của gốc brain
  let _vtCache = new Map();    // key -> items[] (cache con thư mục đã nạp)
  let _vtActivePath = null;    // file .md đang mở (để tô sáng trong cây)
  let _vtWired = false;        // đã gắn handler search/toolbar chưa
  let _vtIndex = null;         // chỉ mục file toàn vault (crawl client) - cho tìm theo Tên không cần server restart
  let _neSaveFn = null;        // hàm lưu của editor đang mở (cho Ctrl+S), trả true nếu lưu được
  let _nePz = null;            // zoom and pan of a picture open in the editor (pan-zoom.js), dropped on the next open
  function _neDropPz() { if (_nePz) { try { _nePz.destroy(); } catch (e) {} _nePz = null; } }
  let _neOpenRel = "";         // file đang mở trong trình sửa (đường dẫn theo TRẦN DUYỆT)
  let _neLayNoiDung = null;    // () -> nội dung ĐANG soạn (markdown nếu là .md ở chế độ Sửa)
  let _neGocText = null;       // nội dung lúc VỪA MỞ, để biết có sửa gì chưa (xem _neCoSuaChua)
  // Autosave and the dictation mic of the open text file (editor-autosave.js, editor-dictate.js, 2026-11-09).
  let _neAuto = null;
  let _neMic = null;
  // The open file's title control (file name + save/word-count line) and its phone "typing" watcher (editor-bar.js).
  let _neTitleCtl = null;
  let _neTyping = null;
  // Detach both from the file being left. The mic first, so words still being heard land in the text that close()
  // writes. `discard` (the file was deleted) writes nothing.
  function _neDropAssist(discard) {
    const auto = _neAuto, mic = _neMic, typing = _neTyping;
    _neAuto = null; _neMic = null; _neTyping = null;
    if (typing) { try { typing.destroy(); } catch (e) {} }
    try { if (window.JavisEditorBar) { window.JavisEditorBar.closeMenu(); window.JavisEditorBar.hideSelectionBar(); } } catch (e) {}
    if (mic) { try { mic.destroy(); } catch (e) {} }
    return auto ? auto.close(discard) : Promise.resolve(true);
  }
  // Vệt đường đi giữa các note, y hệt lịch sử trình duyệt: bấm [[wikilink]] là đi tới, Lùi là
  // quay lại chỗ vừa đọc. Một mảng + một con trỏ, không phải hai ngăn xếp - dễ đọc hơn và
  // đúng ngữ nghĩa "đi tới giữa chừng thì cắt nhánh tiến".
  let _neLichSu = [];          // [{rel, name, ext}] theo thứ tự đi
  let _neViTri = -1;           // vị trí đang đứng trong _neLichSu
  let _neDangDiLichSu = false; // cờ: lần openNote này là do bấm Lùi/Tiến, đừng ghi thêm vệt
  const NE_LICH_SU_MAX = 50;   // vệt là để quay lại chỗ vừa đọc, không phải nhật ký cả phiên
  const _vtRaw = (rel, dl) => `/files/raw?brain=${encodeURIComponent(fbrain())}&path=${encodeURIComponent(rel)}${dl ? "&dl=1" : ""}`;
  const _vtNoAccent = (s) => (s || "").toString().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[đĐ]/g, "d").toLowerCase();

  async function _vtList(path) {
    const key = (path == null) ? "\0home" : path;
    if (_vtCache.has(key)) return _vtCache.get(key);
    const qp = (path == null) ? "" : `&path=${encodeURIComponent(path)}`;
    let items = [];
    try {
      const d = await (await fetch(`/files/list?brain=${encodeURIComponent(fbrain())}${qp}`)).json();
      if (d && !d.error) { items = d.items || []; if (path == null && d.home != null) _vtHome = d.home; }
    } catch (e) {}
    _vtCache.set(key, items);
    return items;
  }

  // Dựng lại cây nhưng GIỮ NGUYÊN các thư mục đang mở (thêm/sửa/xoá không làm sập cây).
  // revealDir (tuỳ chọn) = thư mục cần mở thêm để thấy file vừa tạo.
  // keepCache (2026-11-11): redraw from the listings already loaded. Pinning a folder moves rows around but changes
  // nothing on disk, so it must not cost one /files/list per open folder on a VPS.
  async function _vtRebuildReExpand(revealDir, keepCache) {
    const tree = document.getElementById("vaultTree"); if (!tree) return;
    // 1. Ghi lại các thư mục đang mở (childBox không ẩn). A pinned folder can show twice (its row at the top and
    // its usual place), so each one is remembered with the zone it was open in.
    const wanted = new Map();
    const want = (rel, pin) => { const key = (pin == null ? "" : pin ? "p:" : "t:") + rel; if (!wanted.has(key)) wanted.set(key, { rel, pin }); };
    tree.querySelectorAll(".vt-branch > .vt-children:not(.vt-hidden)").forEach(box => {
      const node = box.previousElementSibling;
      if (node && node.dataset && node.dataset.rel) want(node.dataset.rel, !!node.closest(".vt-pins"));
    });
    const fresh = !tree.querySelector(".vt-node");   // never drawn yet: the folders open by default still apply
    // 2. Thêm chuỗi thư mục cha của revealDir (để thấy file mới dù thư mục đó đang đóng).
    if (revealDir != null && revealDir !== "") {
      let inner;
      if (_vtHome && revealDir.indexOf(_vtHome + "/") === 0) inner = revealDir.slice(_vtHome.length + 1);
      else if (!_vtHome) inner = revealDir;
      else inner = (revealDir === _vtHome ? "" : revealDir);
      // The chain starts at the nearest pinned folder on the way (its row at the top), else at the brain root.
      const pins = window.JavisVaultPins;
      pins.chain(inner, pins.current(fbrain()), _vtHome || "").forEach(rel => want(rel, null));
    }
    // 3. Dựng lại (tươi) rồi mở lại từ NÔNG tới SÂU (cha trước con).
    if (!keepCache) { _vtCache.clear(); _vtIndex = null; }
    await renderVaultTree({ keepState: !fresh });
    await _vtOpenPaths([...wanted.values()].sort((a, b) => a.rel.split("/").length - b.rel.split("/").length));
  }

  // Unfold these folders, in the order given (parents first). An entry is a tree path, or { rel, pin } to ask for
  // the copy in the pinned zone (pin true) or in the tree below it (false); the other copy is the fallback, so a
  // folder that was just pinned or unpinned stays open.
  async function _vtOpenPaths(list) {
    const tree = document.getElementById("vaultTree"); if (!tree) return;
    const escSel = (s) => (window.CSS && CSS.escape) ? CSS.escape(s) : s.replace(/"/g, '\\"');
    for (const entry of list) {
      const rel = typeof entry === "string" ? entry : entry.rel;
      const pin = typeof entry === "string" ? null : entry.pin;
      const nodes = [...tree.querySelectorAll(`.vt-node[data-rel="${escSel(rel)}"]`)];
      const node = (pin == null ? null : nodes.find(n => !!n.closest(".vt-pins") === pin)) || nodes[0];
      if (!node) continue;
      const box = node.parentElement && node.parentElement.querySelector(":scope > .vt-children");
      if (box && box.classList.contains("vt-hidden")) {
        node.click();
        for (let i = 0; i < 25 && (box.classList.contains("vt-hidden") || !box.children.length); i++) await new Promise(r => setTimeout(r, 30));
      }
    }
  }

  function _vtCreateMenu(button, rel, isDir) {
    _vtMenu(button, [
      { icon: "file-text", label: window.t("cs.vt_create_file"), run: () => _vtAddFile(rel, isDir) },
      { icon: "folder", label: window.t("cs.vt_create_dir"), run: () => _vtAddFolder(rel, isDir) },
    ]);
  }

  // Everything one row can do, in ONE menu behind its "..." button (owner, 2026-11-11: "there are getting to be many
  // functions and the row is hard to read; gather them into a three-dot button that opens a pop-up"). Five buttons
  // per row left the name half its width on a phone; now a row is its name and one button, and a new action is one
  // more line here, not one more icon on every row.
  function _vtRowMenu(button, rel, it, isDir) {
    _vtMenu(button, [
      { icon: "file-text", label: window.t(isDir ? "cs.vt_create_file" : "cs.vt_create_file_here"), run: () => _vtAddFile(rel, isDir) },
      { icon: "folder-plus", label: window.t(isDir ? "cs.vt_create_dir" : "cs.vt_create_dir_here"), run: () => _vtAddFolder(rel, isDir) },
      ..._vtPinItems(rel, isDir),
      { sep: true },
      { icon: "download", label: window.t(isDir ? "cs.fm_zip_btn" : "common.download"), run: () => { if (isDir) _dlFolder(rel, it.name); else _dlFile(rel); } },
      { icon: "pencil", label: window.t("cs.fm_rename"), run: () => _vtRename(rel, it.name) },
      { icon: "trash-2", label: window.t("common.delete"), danger: true, run: () => _vtDelete(rel, it.name, isDir) },
    ]);
  }

  // Pin a folder to the top of the tree, or have it open when the tree loads (2026-11-11). Both are saved per brain
  // on the server (vault-pins.js), so every device shows the same tree. Only a folder of the brain gets them.
  function _vtPinItems(rel, isDir) {
    const pins = window.JavisVaultPins;
    const path = isDir ? pins.toBrain(rel, _vtHome || "") : null; if (!path) return [];
    const prefs = pins.current(fbrain());
    const pinned = pins.has(prefs.pinned, path), keptOpen = pins.has(prefs.open, path);
    return [
      { sep: true },
      { icon: pinned ? "pin-off" : "pin", label: window.t(pinned ? "cs.vt_unpin" : "cs.vt_pin"), run: () => _vtTogglePref(rel, path, "pinned") },
      { icon: keptOpen ? "folder" : "folder-open", label: window.t(keptOpen ? "cs.vt_open_off" : "cs.vt_open_on"), run: () => _vtTogglePref(rel, path, "open") },
    ];
  }

  async function _vtTogglePref(rel, path, field) {
    const pins = window.JavisVaultPins, brain = fbrain();
    const next = pins.toggled(pins.current(brain), field, path);
    const turnedOn = pins.has(next[field], path);
    const saving = pins.save(brain, next);   // the tree redraws from the new lists right away, the request follows
    await _vtRebuildReExpand(field === "open" && turnedOn ? rel : null, true);
    const tree = document.getElementById("vaultTree");
    if (tree && field === "pinned" && turnedOn) tree.scrollTop = 0;   // show where the folder went
    if (!(await saving)) {
      alert(window.t("app.err_net"));
      await _vtRebuildReExpand(null, true);   // the lists went back to what the server has
    }
  }

  // The small pop-up of the Vault tree. An item is { icon, label, run, danger } or { sep: true } (a thin line between
  // groups). It opens under the button, or above it when there is no room below, and never leaves the screen.
  function _vtMenu(button, items) {
    document.getElementById("vtCreateMenu")?.remove();
    const menu = document.createElement("div");
    menu.id = "vtCreateMenu"; menu.className = "vt-create-menu";
    menu.setAttribute("popover", "auto");
    menu.setAttribute("role", "menu");
    menu.innerHTML = items.map((item, index) => item.sep ? '<hr>'
      : `<button type="button" role="menuitem" data-i="${index}"${item.danger ? ' class="danger"' : ""}>${ic(item.icon)} ${esc(item.label)}</button>`).join("");
    menu.querySelectorAll("button").forEach(item => {
      item.onclick = () => { menu.remove(); items[Number(item.dataset.i)].run(); };
    });
    document.body.appendChild(menu);
    menu.showPopover();
    const rect = button.getBoundingClientRect(), w = menu.offsetWidth, h = menu.offsetHeight;
    const below = rect.bottom + 4;
    const top = below + h <= window.innerHeight - 8 ? below : rect.top - h - 4;
    menu.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - w - 8)) + "px";
    menu.style.top = Math.max(8, Math.min(top, window.innerHeight - h - 8)) + "px";
    menu.querySelector("button").focus();
    menu.addEventListener("toggle", () => { if (!menu.matches(":popover-open")) menu.remove(); });
  }

  async function _vtAddFolder(rel, isDir) {
    const dir = isDir ? rel : (rel.includes("/") ? rel.slice(0, rel.lastIndexOf("/")) : "");
    let name = "";
    const done = await _askFileName({ title: window.t("cs.fm_new_dir_title"), saveLabel: window.t("cs.fm_create_do") }, (typed) => {
      name = typed;
      const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", dir); fd.append("name", name);
      return _fileOpError("/files/mkdir", fd);
    });
    if (done) await _vtRevealInTree(dir ? dir + "/" + name : name, true);
  }

  async function _vtAddFile(rel, isDir) {
    // Bấm ở thư mục → tạo file BÊN TRONG; bấm ở file → tạo CÙNG thư mục (thư mục cha của file).
    const dir = isDir ? rel : (rel.includes("/") ? rel.slice(0, rel.lastIndexOf("/")) : "");
    let n = "", path = "";
    const done = await _askFileName(
      { title: window.t("cs.fm_new_file_title"), placeholder: window.t("cs.vt_new_file_ph"), saveLabel: window.t("cs.fm_create_do") },
      (typed) => {
        n = /\.[a-z0-9]+$/i.test(typed) ? typed : typed + ".md";   // mặc định file markdown
        path = dir ? dir + "/" + n : n;
        return _fileOpError("/files/write", _newFileForm(path));
      });
    if (!done) return;   // closed, or the name is taken: nothing was written and no other file is opened
    await _vtRebuildReExpand(dir);               // giữ thư mục đang mở + bung tới thư mục vừa tạo
    const ext = "." + n.split(".").pop().toLowerCase();
    openNote(path, { name: n, ext: ext, type: "file" });
  }

  async function _vtRename(rel, oldname) {
    const done = await _askFileName({ title: window.t("cs.fm_rename_title"), value: oldname, saveLabel: window.t("cs.fm_rename_do") }, (nn) => {
      const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", rel); fd.append("newname", nn);
      return _fileOpError("/files/rename", fd);
    });
    if (!done) return;
    await _vtReloadPins();
    await _vtRebuildReExpand(null);   // giữ nguyên các thư mục đang mở
  }
  async function _vtDelete(rel, name, isDir) {
    if (!confirm(window.t(isDir ? "cs.vt_del_dir" : "cs.vt_del_file", { ten: name }))) return;
    if (_vtActivePath === rel || (_neOpenRel && (_neOpenRel === rel || _neOpenRel.startsWith(rel + "/")))) await _neDropAssist(true);
    const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", rel);
    try { await fetch("/files/delete", { method: "POST", body: fd }); } catch (e) {}
    if (_vtActivePath === rel) closeNote();
    await _vtReloadPins();
    await _vtRebuildReExpand(null);   // giữ nguyên các thư mục đang mở
  }
  // A rename or a delete moves or drops the pinned / open-by-default entries on the server (vault_tree_prefs.moved):
  // read them again, but only when this brain has any.
  async function _vtReloadPins() {
    const pins = window.JavisVaultPins, prefs = pins.current(fbrain());
    if (prefs.pinned.length || prefs.open.length) await pins.load(fbrain(), true);
  }

  // `pinnedFrom` (2026-11-11): this row is a pinned folder drawn at the top of the tree; the value is the brain path
  // of the folder holding it ("" at the brain root), shown dimmed so two pinned folders of the same name tell apart.
  function _vtRowEl(it, parentPath, depth, pinnedFrom) {
    const rel = parentPath ? parentPath + "/" + it.name : it.name;
    const isDir = it.type === "dir";
    const pins = window.JavisVaultPins;
    const brainPath = isDir ? pins.toBrain(rel, _vtHome || "") : null;   // null: not a folder of this brain
    const pinned = !!brainPath && pins.has(pins.current(fbrain()).pinned, brainPath);
    const wrap = document.createElement("div"); wrap.className = "vt-branch";
    const node = document.createElement("div");
    node.className = "vt-node"; node.dataset.rel = rel; node.dataset.name = it.name;
    node.style.paddingLeft = (6 + depth * 13) + "px";
    node.innerHTML = `<span class="vt-chev ${isDir ? "" : "leaf"}">▸</span>`
      + `<span class="vt-ico">${isDir ? ic("folder") : _fileIcon(it.ext)}</span>`
      + `<span class="vt-name">${esc(it.name)}${pinnedFrom ? ` <span class="vt-from">${esc(pinnedFrom)}</span>` : ""}</span>`
      + (pinned ? `<span class="vt-pinmark" title="${esc(window.t("cs.vt_pinned"))}">${ic("pin")}</span>` : "")
      + `<span class="vt-act"><button type="button" data-a="more" aria-haspopup="menu" title="${esc(window.t("cs.vt_more"))}" aria-label="${esc(window.t("cs.vt_more"))}">${ic("ellipsis")}</button></span>`;
    if (!isDir && rel === _vtActivePath) node.classList.add("active");
    const more = node.querySelector('.vt-act button[data-a="more"]');
    more.onclick = (e) => { e.stopPropagation(); _vtRowMenu(more, rel, it, isDir); };
    wrap.appendChild(node);
    if (isDir) {
      const childBox = document.createElement("div"); childBox.className = "vt-children vt-hidden";
      wrap.appendChild(childBox);
      let loaded = false;
      node.onclick = async () => {
        const chev = node.querySelector(".vt-chev");
        const willOpen = childBox.classList.contains("vt-hidden");
        childBox.classList.toggle("vt-hidden", !willOpen);
        chev.classList.toggle("open", willOpen);
        if (willOpen && !loaded) {
          loaded = true;
          const kids = await _vtList(rel);
          if (!kids.length) childBox.innerHTML = `<div class="vt-info" style="padding-left:${18 + depth * 13}px">${esc(window.t("cs.vt_empty_dir"))}</div>`;
          else kids.forEach(k => childBox.appendChild(_vtRowEl(k, rel, depth + 1)));
        }
      };
    } else {
      node.onclick = () => openNote(rel, it);
    }
    return wrap;
  }

  // Crawl toàn vault qua /files/list (đã sống) → chỉ mục file để tìm theo TÊN không cần server restart.
  // Bám trong gốc brain (bắt đầu từ home), có trần chống treo trên vault lớn. Cache lại sau lần đầu.
  async function _vtBuildIndex() {
    if (_vtIndex) return _vtIndex;
    const SKIP = new Set([".git", "node_modules", "__pycache__", ".obsidian", ".trash", ".venv"]);
    if (!_vtHome && !_vtCache.has(" home")) await _vtList(null);
    const out = []; const queue = [_vtHome || ""]; let guard = 0;
    while (queue.length && out.length < 3000 && guard < 600) {
      guard++;
      const dir = queue.shift();
      const items = await _vtList(dir);
      for (const it of items) {
        const rel = dir ? dir + "/" + it.name : it.name;
        if (it.type === "dir") {
          if (!it.name.startsWith(".") && !SKIP.has(it.name)) {
            out.push({ name: it.name, type: "dir", ext: "", path: rel, dir: dir });
            queue.push(rel);
          }
        }
        else out.push({ name: it.name, ext: it.ext, path: rel, dir: dir });
      }
    }
    _vtIndex = out;
    return out;
  }

  function _vtRelHome(dir) {
    if (!dir) return "";
    if (_vtHome && dir === _vtHome) return "";
    if (_vtHome && dir.indexOf(_vtHome + "/") === 0) return dir.slice(_vtHome.length + 1);
    return dir;
  }

  /** Xổ cây tới đúng chỗ `path` đang nằm rồi tô sáng nó, và tắt khung kết quả tìm kiếm.
   *
   * Tìm ra file mà không biết nó nằm thư mục nào thì lần sau vẫn phải đi tìm lại - đó là chỗ
   * hụt của khung tìm kiếm cũ: bấm kết quả là mở note luôn, cây phía sau không hề nhúc nhích.
   * Dùng lại `_vtRebuildReExpand` (vốn viết cho việc tạo file mới) nên không đẻ thêm cơ chế
   * xổ cây thứ hai.
   */
  async function _vtRevealInTree(path, isDir = false) {
    const p = String(path || "");
    const dir = isDir ? p : (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : (_vtHome || ""));
    const input = document.getElementById("vaultSearch");
    if (input) input.value = "";
    const results = document.getElementById("vaultResults"); if (results) results.hidden = true;
    const clearBtn = document.getElementById("vaultSearchClear"); if (clearBtn) clearBtn.hidden = true;
    const tree = document.getElementById("vaultTree"); if (tree) tree.hidden = false;
    await _vtRebuildReExpand(dir);
    _vtMarkActive(p);
    const sel = (window.CSS && CSS.escape) ? CSS.escape(p) : p.replace(/"/g, '\\"');
    const node = tree && tree.querySelector(`.vt-node[data-rel="${sel}"]`);
    if (node && node.scrollIntoView) node.scrollIntoView({ block: "center" });
  }

  function _vtRenderResults(box, list, withSnippet) {
    box.innerHTML = "";
    list.forEach(it => {
      const el = document.createElement("div"); el.className = "vr-item";
      const isDir = it.type === "dir";
      const sub = withSnippet ? (it.snippet || "") : _vtRelHome(it.dir);
      el.innerHTML = `<div class="vr-name"><span class="vt-ico">${isDir ? ic("folder") : _fileIcon(it.ext)}</span><span class="vr-label" title="${esc(it.name)}">${esc(it.name)}</span>`
        + `<button class="vr-loc" type="button" title="${esc(window.t("cs.vt_loc_title"))}">${esc(window.t("cs.fm_loc"))}</button></div>`
        + (sub ? `<div class="vr-snip">${esc(sub)}</div>` : "");
      el.onclick = () => isDir ? _vtRevealInTree(it.path, true) : openNote(it.path, { name: it.name, ext: it.ext, type: "file" });
      el.querySelector(".vr-loc").onclick = (e) => { e.stopPropagation(); _vtRevealInTree(it.path, isDir); };
      box.appendChild(el);
    });
  }

  // Tìm theo TÊN: hỏi server MỘT phát (`/files/search?mode=name`), y như trang Tệp tin vẫn làm.
  //
  // Trước 0.52.9 chỗ này gọi `_vtBuildIndex`, tức là BÒ CẢ VAULT TỪ TRÌNH DUYỆT: mỗi thư mục
  // một request `/files/list`, và bò TUẦN TỰ. Trên máy mình thì không thấy gì vì round-trip
  // gần bằng 0; trên VPS mỗi request mất cả trăm mili giây, vault trăm thư mục là hàng chục
  // giây trắng màn hình. Đúng chỗ chủ repo báo 01/09/2026: "tìm ở panel này rất chậm, trong
  // khi tìm trong Tệp tin thì file ra cực nhanh" - trang Tệp tin vốn đã hỏi server một phát.
  //
  // Đường bò cũ vẫn giữ làm DỰ PHÒNG, đúng lý do nó sinh ra: server cũ chưa có endpoint này
  // (404) thì panel vẫn phải tìm được, không bắt người dùng khởi động lại mới dùng được.
  async function _vtNameSearch(q) {
    const box = document.getElementById("vaultResults"); if (!box) return;
    box.innerHTML = `<div class="vr-empty">${esc(window.t("cs.vt_searching"))}</div>`;
    let hits = null;
    try {
      const r = await fetch(`/files/search?brain=${encodeURIComponent(fbrain())}`
        + `&q=${encodeURIComponent(q)}&mode=name&include_dirs=true&limit=120`);
      if (r.ok) {
        const d = await r.json().catch(() => ({}));
        // `path` của /files/search tính theo TRẦN DUYỆT - đúng quy ước openNote/_vtRevealInTree
        // đang dùng, nên không phải đổi gì ở hai chỗ đó.
        if (d && !d.error) hits = (d.items || []).map(it => ({
          name: it.name, ext: it.ext, path: it.path, type: it.type || "file",
          dir: String(it.path || "").includes("/")
            ? it.path.slice(0, it.path.lastIndexOf("/")) : "",
        }));
      }
    } catch (e) { /* mất mạng chốc lát → thử đường bò bên dưới */ }
    if (hits === null) {
      const idx = await _vtBuildIndex();
      const nq = _vtNoAccent(q);
      hits = idx.filter(f => _vtNoAccent(f.name).includes(nq)).slice(0, 120);
    }
    if (!hits.length) { box.innerHTML = `<div class="vr-empty">${esc(window.t("cs.vt_no_name", { q: q }))}</div>`; return; }
    _vtRenderResults(box, hits, false);
  }

  async function _vtSearchContent(q) {
    const box = document.getElementById("vaultResults"); if (!box) return;
    box.innerHTML = `<div class="vr-empty">${esc(window.t("cs.vt_searching"))}</div>`;
    let resp, d = {};
    try { resp = await fetch(`/files/search?brain=${encodeURIComponent(fbrain())}&q=${encodeURIComponent(q)}&limit=60`); d = await resp.json().catch(() => ({})); }
    catch (e) { resp = null; }
    if (!resp || resp.status === 404) {
      box.innerHTML = `<div class="vr-empty">${esc(window.t("cs.vt_need_restart_a"))} <b>${esc(window.t("cs.vt_need_restart_b"))}</b> ${esc(window.t("cs.vt_need_restart_c"))} <b>${esc(window.t("cs.vt_need_restart_d"))}</b>.</div>`;
      return;
    }
    if (!resp.ok) { box.innerHTML = `<div class="vr-empty">${esc(window.t("cs.vt_search_err", { ma: resp.status }))}</div>`; return; }
    const items = (d && d.items) || [];
    if (!items.length) { box.innerHTML = `<div class="vr-empty">${esc(window.t("cs.vt_no_content", { q: q }))}</div>`; return; }
    _vtRenderResults(box, items, true);
  }

  // ===== Today's daily note (calendar button on the Vault bar + Ctrl/Cmd+D) =====
  // The Daily Log folder goes by several names in practice ("01 - Daily Log", "Daily Log",
  // "Daily"), detected exactly like STANDARD_STRUCTURE on the server. Hard-coding one name would
  // create a second folder next to the one in use.
  const _VT_DAILY_RE = /^(\d+\s*[-_.]\s*)?daily(\s*log)?$/i;
  // The date in LOCAL time. toISOString() is UTC: in UTC+7 it is off by a day before 7am.
  function _vtTodayDate(d) {
    d = d || new Date();
    const p = (n) => String(n).padStart(2, "0");
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate());
  }
  function _vtDailyFolder(items) {
    const found = (items || []).find(it => it && it.type === "dir" && _VT_DAILY_RE.test(String(it.name || "").trim()));
    return found ? found.name : "01 - Daily Log";
  }
  function _vtDailyTemplate(date) {
    const [y, m, d] = date.split("-").map(Number);
    let weekday = "";
    try { weekday = new Date(y, m - 1, d).toLocaleDateString(LOC(), { weekday: "long" }); } catch (e) {}
    weekday = weekday ? weekday.charAt(0).toUpperCase() + weekday.slice(1) : "";
    return "---\ntype: daily\ndate: " + date + "\ntags: [daily]\n---\n\n"
      + "# " + date + (weekday ? " - " + weekday : "") + "\n\n"
      + "## " + window.t("cs.vt_daily_tasks") + "\n\n- [ ] \n\n"
      + "## " + window.t("cs.vt_daily_notes") + "\n\n";
  }
  // Open TODAY's note: if it exists just open it, otherwise create it from the template and open it.
  // Checked with /files/read FIRST: writing the template again on a second click that day would
  // wipe everything written since morning.
  let _vtDailyOpening = false;
  async function _vtOpenTodayNote() {
    if (_vtDailyOpening) return;          // a held key or a double click does not create twice
    _vtDailyOpening = true;
    try {
      const rootItems = await _vtList(null);
      const folder = _vtDailyFolder(rootItems);
      const date = _vtTodayDate();
      const rel = (_vtHome ? _vtHome + "/" : "") + folder + "/" + date + ".md";
      // ONLY a 404 means missing. Any other error (500, file too large) is a file that DOES exist;
      // treating it as missing would write the template over the note. Offline: stop, do not guess.
      let exists;
      try {
        const r = await fetch(`/files/read?brain=${encodeURIComponent(fbrain())}&path=${encodeURIComponent(rel)}`);
        exists = r.status !== 404;
      } catch (e) { alert(window.t("cs.vt_daily_fail")); return; }
      if (!exists) {
        const fd = new FormData();
        fd.append("brain", fbrain()); fd.append("path", rel); fd.append("content", _vtDailyTemplate(date));
        fd.append("create", "1");   // another tab made the note meanwhile: the server keeps it (409) and it opens below
        let ok = false;
        try { const w = await fetch("/files/write", { method: "POST", body: fd }); ok = w.ok || w.status === 409; } catch (e) {}
        if (!ok) { alert(window.t("cs.vt_daily_fail")); return; }
        _vtCache.clear(); _vtIndex = null;
        try { await _vtRebuildReExpand((_vtHome ? _vtHome + "/" : "") + folder); } catch (e) {}
      }
      openNote(rel, { name: date + ".md", ext: ".md", type: "file" }, { inPlace: true });
      try { _vtRevealInTree(rel); } catch (e) {}
    } finally { _vtDailyOpening = false; }
  }
  // Cmd+D on Mac, Ctrl+D elsewhere, and only inside the note editor or the Vault panel: the
  // browser's bookmark shortcut keeps working everywhere else (chat box, other pages).
  function _vtDailyKey(e) {
    const mac = /Mac|iPhone|iPad/.test(navigator.platform || "");
    if (!(mac ? e.metaKey : e.ctrlKey) || e.shiftKey || e.altKey || e.code !== "KeyD") return;
    if (!(e.target && e.target.closest && e.target.closest("#noteEditor, .hud-left"))) return;
    e.preventDefault();
    if (e.repeat) return;
    _vtOpenTodayNote();
  }
  document.addEventListener("keydown", _vtDailyKey);

  function _vtWire() {
    if (_vtWired) return; _vtWired = true;
    const input = document.getElementById("vaultSearch");
    const clearBtn = document.getElementById("vaultSearchClear");
    const chipName = document.getElementById("vsModeName");
    const chipContent = document.getElementById("vsModeContent");
    const tree = document.getElementById("vaultTree");
    const results = document.getElementById("vaultResults");
    if (!input || !tree) return;
    let mode = "name", t = null;
    const apply = () => {
      const q = input.value.trim();
      if (clearBtn) clearBtn.hidden = !q;
      if (!q) { results.hidden = true; tree.hidden = false; return; }   // rỗng → về cây
      tree.hidden = true; results.hidden = false;
      if (mode === "name") _vtNameSearch(q); else _vtSearchContent(q);
    };
    const deb = () => { clearTimeout(t); t = setTimeout(apply, mode === "name" ? 150 : 280); };
    input.addEventListener("input", deb);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { clearTimeout(t); apply(); }
      else if (e.key === "Escape") { input.value = ""; apply(); }
    });
    if (clearBtn) clearBtn.onclick = () => { input.value = ""; apply(); input.focus(); };
    const setMode = (m) => { mode = m; chipName.classList.toggle("active", m === "name"); chipContent.classList.toggle("active", m === "content"); apply(); };
    chipName.onclick = () => setMode("name");
    chipContent.onclick = () => setMode("content");
    const nf = document.getElementById("vtNewFile"), nd = document.getElementById("vtNewDir"), rf = document.getElementById("vtRefresh");
    const dn = document.getElementById("vtDaily");
    if (dn) dn.onclick = () => _vtOpenTodayNote();
    if (rf) rf.onclick = () => { _vtCache.clear(); _vtIndex = null; renderVaultTree(); };
    if (nf) nf.onclick = () => _vtCreateMenu(nf, _vtHome || "", true);
    if (nd) nd.onclick = async () => {
      const done = await _askFileName({ title: window.t("cs.fm_new_dir_title"), saveLabel: window.t("cs.fm_create_do") }, (n) => {
        const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", _vtHome || ""); fd.append("name", n);
        return _fileOpError("/files/mkdir", fd);
      });
      if (done) { _vtCache.clear(); renderVaultTree(); }
    };
    // Thu gọn panel Vault như sidebar (yêu cầu chủ 27/08): thu → cột trái chỉ còn một nút
    // mở lại; nhớ lựa chọn qua localStorage (boot() áp lại lúc tải trang). Trạng thái chỉ
    // có nghĩa ở màn chính - CSS đã tự vô hiệu khi node bị mượn sang tab Thư mục.
    const vc = document.getElementById("vtCollapse"), ve = document.getElementById("vtExpand");
    const datVaultThu = (thu) => {
      document.body.classList.toggle("vault-thu", thu);
      try { localStorage.setItem("javis_vault_thu", thu ? "1" : "0"); } catch (e) {}
    };
    if (vc) vc.onclick = () => datVaultThu(true);
    if (ve) ve.onclick = () => datVaultThu(false);
  }

  // Pinned folders come first, in a zone of their own (.vt-pins), then the brain root as it is on disk. The folders
  // marked "open by default" unfold on a fresh draw; `keepState` (a redraw after an edit) leaves that to the caller,
  // which reopens exactly what was open, so a folder the user just closed does not spring back.
  // A fresh draw (page load, Refresh, another brain, a change made on the Files page) also asks the server for the
  // two lists again, so a pin made on another device or a folder renamed elsewhere shows without reloading the page.
  async function renderVaultTree(opts) {
    const tree = document.getElementById("vaultTree"); if (!tree) return;
    _vtWire();
    tree.hidden = false;
    const results = document.getElementById("vaultResults"); if (results) results.hidden = true;
    tree.innerHTML = `<div class="vt-info pg-loading">${esc(window.t("common.loading"))}</div>`;
    const pins = window.JavisVaultPins, fresh = !(opts && opts.keepState);
    const [items, prefs] = await Promise.all([_vtList(null), pins.load(fbrain(), fresh)]);
    tree.innerHTML = "";
    if (!items.length) { tree.innerHTML = `<div class="vt-info">${esc(window.t("cs.vt_vault_empty"))}</div>`; return; }
    const home = _vtHome || "";
    const parts = pins.splitRoot(items, prefs, home);
    if (parts.pinned.length) {
      const zone = document.createElement("div"); zone.className = "vt-pins";
      parts.pinned.forEach(p => zone.appendChild(_vtRowEl(p.item, p.parent, 0, pins.toBrain(p.parent, home) || "")));
      tree.appendChild(zone);
    }
    parts.rest.forEach(it => tree.appendChild(_vtRowEl(it, home, 0)));
    if (fresh) await _vtOpenPaths(pins.openPlan(prefs, home));
  }

  function _vtMarkActive(rel) {
    _vtActivePath = rel;
    const tree = document.getElementById("vaultTree"); if (!tree) return;
    tree.querySelectorAll(".vt-node.active").forEach(n => n.classList.remove("active"));
    if (rel) {
      const sel = (window.CSS && CSS.escape) ? CSS.escape(rel) : rel.replace(/"/g, '\\"');
      tree.querySelectorAll(`.vt-node[data-rel="${sel}"]`).forEach(n => n.classList.add("active"));
    }
  }

  function _neKeyHandler(e) {
    const ed = document.getElementById("noteEditor"); if (!ed || ed.hidden) return;
    if ((e.ctrlKey || e.metaKey) && (e.key === "s" || e.key === "S")) { e.preventDefault(); if (_neSaveFn) _neSaveFn(); }
    // Alt+mũi tên: đúng phím trình duyệt nào cũng dùng cho Lùi/Tiến. Chiếm phím này lúc trình
    // sửa đang mở là đúng - lùi trong note mới là thứ người ta đang nghĩ tới, không phải lùi
    // cả trang dashboard (mà lùi cả trang thì mất luôn hội thoại đang mở).
    else if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); _neDiLichSu(-1); }
    else if (e.altKey && e.key === "ArrowRight") { e.preventDefault(); _neDiLichSu(1); }
    // Esc khi con trỏ đang ở MỘT Ô NHẬP NGOÀI trình sửa là phím của ô đó (xoá chữ đang gõ,
    // thu ô tìm lại) - nhường cho nó. Bộ bắt phím này gắn ở mức document + capture nên không
    // nhường thì ô tìm cột trái trang Cộng sự và ô lọc cây Vault không bao giờ nhận được Esc,
    // và người dùng bấm Esc để xoá chữ lại bị đóng mất file đang mở.
    else if (e.key === "Escape") {
      if (_neBarKeepsEsc(e.target)) return;
      if (_neOTextNgoai(e.target)) return;
      e.preventDefault(); e.stopPropagation(); closeNote();
    }
  }
  // Ô nhập này có TỰ XỬ Esc không? Nhường theo dấu `data-esc` do chính ô đó khai, chứ KHÔNG
  // nhường cho mọi ô nhập: ô chat (#chatInput) là một <textarea> được trang Trò chuyện tự đưa
  // con trỏ vào và nó KHÔNG có bộ xử Esc nào, nên nhường đại là Esc thành phím chết ở đúng ô
  // người dùng đang đứng nhiều nhất.
  // Ô bên TRONG trình sửa không tính: gõ nội dung file rồi bấm Esc thì vẫn phải đóng trình sửa
  // như trước, đó là đường thoát quen tay.
  function _neOTextNgoai(el) {
    if (!el || _neTrongEditor(el)) return false;
    return !!(el.hasAttribute && el.hasAttribute("data-esc"));
  }
  // An open menu of the bar or the rename box on the title takes Esc for itself (editor-bar.js, 2026-11-30): Esc there
  // closes the menu or cancels the new name, not the file.
  function _neBarKeepsEsc(el) {
    if (window.JavisEditorBar && window.JavisEditorBar.isMenuOpen()) return true;
    return !!(el && el.classList && el.classList.contains("eb-rename"));
  }
  // Chuột có nút lùi/tiến bên hông (button 3/4): dùng được luôn, không phải học gì thêm.
  // Chặn ở `mousedown` mới cắt được hành vi lùi TRANG của trình duyệt (chặn ở mouseup là
  // muộn, trang đã đi rồi - mà lùi cả trang dashboard thì mất luôn hội thoại đang mở).
  function _neTrongEditor(target) {
    const ed = document.getElementById("noteEditor");
    return !!(ed && !ed.hidden && ed.contains(target));
  }
  document.addEventListener("mousedown", (e) => {
    if ((e.button === 3 || e.button === 4) && _neTrongEditor(e.target)) e.preventDefault();
  });
  document.addEventListener("auxclick", (e) => {
    if (!_neTrongEditor(e.target)) return;
    if (e.button === 3) { e.preventDefault(); _neDiLichSu(-1); }
    else if (e.button === 4) { e.preventDefault(); _neDiLichSu(1); }
  });
  // Body có lớp `ne-full-on` khi trình sửa đang phóng to. style.css dựa vào đó để nâng
  // stacking context .cview lên trên rail - không có nó thì phóng to xong rail vẫn phủ
  // lên mép trái bài viết (chữ bị lẹm). SUY RA từ DOM thật chứ không bật/tắt theo từng
  // đường: quên một nhánh là lớp treo lại, mà lúc đó .cview đứng trên rail vĩnh viễn.
  function _neSyncFull() {
    const ed = document.getElementById("noteEditor");
    document.body.classList.toggle("ne-full-on",
      !!(ed && !ed.hidden && ed.classList.contains("ne-full")));
  }

  function closeNote() {
    _neHideLocationSide();
    const ed = document.getElementById("noteEditor"); if (!ed) return;
    _neDropPz();
    ed.hidden = true; ed.classList.remove("ne-full"); _neSyncFull();
    // Đóng trình sửa ở trang Trò chuyện = trả chỗ lại cho khung chat. Không trả thì khung chat
    // vẫn bị ẩn và người dùng nhìn vào một trang trống, tưởng chat hỏng.
    _returnNoteEditor();
    _neDropAssist();   // closing writes what is still unsaved (2026-11-09), read before the editor is emptied
    document.getElementById("neBody").innerHTML = ""; document.getElementById("neActions").innerHTML = "";
    // Thanh link chia se cua file VUA DONG khong duoc dinh sang file mo ke tiep.
    const _neSh = document.getElementById("neShare");
    if (_neSh) { _neSh.innerHTML = ""; _neSh.hidden = true; }
    _neSaveFn = null;
    _neOpenRel = "";
    _neLayNoiDung = null; _neGocText = null;
    // Vệt đường đi SỐNG QUA lần đóng: đóng trình sửa để quay sang chat về chính note đó rồi mở
    // lại là luồng thường gặp nhất, xoá vệt ở đây là bắt người ta đi lại từ đầu.
    document.removeEventListener("keydown", _neKeyHandler, true);
    _vtMarkActive(null);
    // Trang Tệp tin vừa mượn trình sửa: đóng ra thì danh sách file phải khớp lại - ngay trong
    // trình sửa có nút đổi tên và xoá, quay về mà vẫn thấy tên cũ là nhìn vào một danh sách sai.
    if (typeof _fmSauKhiDong === "function") { const f = _fmSauKhiDong; _fmSauKhiDong = null; try { f(); } catch (e) {} }
    try { recomputeGraph(); } catch (e) {}   // chạy lại não (đã gate active===home + không lite + studio đóng)
  }
  // For a page that hosts the editor and must close it itself: the Teams page closes a file when the owner opens another
  // team, so the team just picked shows instead of the file of the last one.
  if (typeof window !== "undefined") window.JavisCloseNote = closeNote;
  // Đổi tên file đang mở: lưu nội dung hiện tại trước (giữ chữ đã gõ), đổi tên, rồi mở lại ở tên mới.
  async function _neRenameCur(rel, it, newName) {
    const oldname = (it && it.name) || rel.split("/").pop();
    // The name turns into a box right on the title bar (2026-11-30, editor-bar.js); prompt() only without that bar.
    const EB = window.JavisEditorBar;
    if (newName === undefined && EB && _neTitleCtl && EB.renameInline(_neTitleCtl, oldname, (v) => _neRenameCur(rel, it, v))) return;
    const nn = newName === undefined ? prompt(window.t("cs.fm_new_name"), oldname) : newName;
    if (!nn || nn === oldname) return;
    if (_neSaveFn) { try { await _neSaveFn(); } catch (e) {} }
    const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", rel); fd.append("newname", nn);
    // A refused rename (the name belongs to another file) stops here: going on would open that other file as if it
    // were this one. The old name is still on the title bar, and the reason is said.
    const renameError = await _fileOpError("/files/rename", fd);
    if (renameError) { if (window.JavisToast) window.JavisToast(renameError); else alert(renameError); return; }
    await _vtRebuildReExpand(null);
    const dir = rel.includes("/") ? rel.slice(0, rel.lastIndexOf("/")) : "";
    const newRel = dir ? dir + "/" + nn : nn;
    const ext = nn.includes(".") ? "." + nn.split(".").pop().toLowerCase() : ".md";
    // Vệt đường đi đang trỏ vào TÊN CŨ ở mọi bước từng ghé file này. Không sửa lại thì bấm Lùi
    // sẽ đi mở một đường dẫn không còn tồn tại.
    _neLichSu.forEach(n => { if (n.rel === rel) { n.rel = newRel; n.name = nn; n.ext = ext; } });
    openNote(newRel, { name: nn, ext: ext, type: "file" });
  }
  async function _neDeleteCur(rel, it, confirmed) {
    const name = (it && it.name) || rel.split("/").pop();
    // `confirmed`: the More menu already asked, inside the menu (editor-bar.js).
    if (!confirmed && !confirm(window.t("cs.vt_del_file", { ten: name }))) return;
    await _neDropAssist(true);   // a pending autosave must not recreate the file after it is deleted
    const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", rel);
    try { await fetch("/files/delete", { method: "POST", body: fd }); } catch (e) {}
    // Ghim trỏ tới file vừa xoá thì bỏ, đừng để Javis đi mở một đường dẫn không còn tồn tại.
    try {
      const p = window.JavisPin && window.JavisPin.get();
      if (p && p.rel === rel) window.JavisPin.clear();
    } catch (e) {}
    // Cùng lý do: rút file đã xoá khỏi vệt đường đi, kẻo bấm Lùi lại rơi vào nó.
    const truoc = _neLichSu.slice(0, _neViTri + 1).filter(n => n.rel !== rel).length;
    _neLichSu = _neLichSu.filter(n => n.rel !== rel);
    _neViTri = Math.min(truoc - 1, _neLichSu.length - 1);
    closeNote();
    await _vtRebuildReExpand(null);
  }
  function _neHideLocationSide() {
    const side = document.getElementById("neLocationSide");
    if (side) { _returnVaultPanel(); side.remove(); }
  }

  async function _neShowLocation(rel) {
    const editor = document.getElementById("noteEditor");
    if (editor) { editor.classList.remove("ne-full"); _neSyncFull(); }
    const workspace = document.getElementById("wsPage");
    const chat = document.getElementById("chatPage");
    const files = document.getElementById("fmEdit");
    if (workspace) {
      // Từ 0.142.0 trang Cộng sự không còn tab Thư mục (thay bằng Công việc): "Vị trí file" mở trang Tệp tin, nơi có
      // cây thư mục thật, rồi soi file trong cây đó.
      if (window.JavisNav && window.JavisNav.go) {
        window.JavisNav.go("files");
        await new Promise((r) => setTimeout(r, 350));
      }
      document.body.classList.remove("vault-thu");
    } else if (chat) {
      window.JavisChatSide?.tab("files");
      chat.classList.remove("side-thu");
      chat.classList.add("side-open");
    } else if (files) {
      let side = document.getElementById("neLocationSide");
      if (!side) {
        side = document.createElement("aside"); side.id = "neLocationSide";
        side.className = "ne-location-side cside-pane";
        const close = document.createElement("button"); close.type = "button";
        close.className = "ws-ico"; close.innerHTML = X_ICON;
        close.setAttribute("aria-label", window.t("common.close"));
        close.onclick = _neHideLocationSide;
        side.appendChild(close); files.prepend(side);
        _borrowVaultPanel(side);
      }
    } else {
      document.body.classList.remove("vault-thu");
    }
    await _vtRevealInTree(rel);
  }

  // The path as people think of it ("05 - Projects/x.md"), the brain's own folder taken off the front. For display only:
  // what is copied, pinned or opened stays `rel`.
  function _neShownPath(rel) {
    const home = typeof _vtHome === "string" ? _vtHome : "";
    return home && String(rel).indexOf(home + "/") === 0 ? String(rel).slice(home.length + 1) : rel;
  }
  function _neCommonBtns(actions, rel, it) {
    // One row for every file type (owner 30/11/2026, editor-bar.js): Share stays on the row on a computer; the file
    // actions used a few times a week (copy path, file location, open in a tab, download, rename, delete) live in the
    // More button, a popup on a computer and a sheet from the bottom on a phone, Delete last, in red, asking again
    // inside the menu. Maximize is for a computer: a phone already shows the editor full screen.
    // label là HTML (icon SVG), không phải chữ trơ - dùng innerHTML kẻo in ra mã.
    const mk = (label, title, fn, cls) => {
      const b = document.createElement("button"); b.type = "button"; b.innerHTML = label;
      if (title) { b.title = title; b.setAttribute("aria-label", title); }
      if (cls) b.className = cls;
      b.onclick = fn; return b;
    };
    const ed = document.getElementById("noteEditor");
    const EB = window.JavisEditorBar;
    // CHIA SE: cung cai nut cua trinh sua modal (window.JavisShareBtn), chi khac cho ve thanh
    // link ra la #neShare cua khung nay. Truoc ban 0.59.40 nut chi co o modal, nen nguoi dung
    // mo file tu cay vault - duong pho bien nhat - khong thay nut dau ca.
    // eb-wide: a narrow bar (a chat column) moves it into the More menu, which then clicks this same button.
    let share = null;
    if (window.JavisShareBtn) {
      const hop = document.getElementById("neShare");
      if (hop) { hop.innerHTML = ""; hop.hidden = true; }
      share = window.JavisShareBtn(fbrain(), rel, hop, "eb-ib eb-wide");
      actions.appendChild(share);
    }
    if (EB) {
      const name = (it && it.name) || rel.split("/").pop();
      const shown = (el) => !!(el && el.getClientRects && el.getClientRects().length);
      // Built at press time: the word count, the mode switch and the hidden header buttons are read as they are now.
      // Copy path copies `rel`, the path inside the brain that JavisOpenNoteAt, wikilinks and Javis's file tools take.
      const items = () => {
        const count = _neTitleCtl && _neTitleCtl.countEl;
        const fwd = document.querySelector("#neNav button:last-child");
        return [
          { header: { icon: _fileIcon(it && it.ext), title: name, sub: _neShownPath(rel), meta: (count && count.dataset.full) || "" } },
          actions.querySelector(".ne-seg") ? { modes: actions.querySelector(".ne-seg") } : null,
          share && !shown(share) ? { icon: "share-2", label: window.t("fedit.share_title"), short: window.t("ebar.share"), tile: true, run: () => share.click() } : null,
          { icon: "copy", label: window.t("common.copy_path"), tile: true, run: () => { if (window.JavisCopy) window.JavisCopy(rel, more); } },
          { icon: "folder", label: window.t("cs.ne_file_location"), run: () => _neShowLocation(rel) },
          { icon: "external-link", label: window.t("cs.ne_open_tab"), tile: true, run: () => window.open(_vtRaw(rel), "_blank") },
          { icon: "download", label: window.t("cs.ne_dl_link"), tile: true, run: () => _dlFile(rel) },
          fwd && !shown(fwd) ? { icon: "chevron-right", label: window.t("cs.ne_fwd"), disabled: fwd.disabled, run: () => fwd.click() } : null,
          { sep: true },
          { icon: "pencil", label: window.t("cs.ne_rename_file"), run: () => _neRenameCur(rel, it) },
          { sep: true },
          { icon: "trash-2", label: window.t("cs.ne_del_file"), danger: true, confirm: window.t("cs.vt_del_file", { ten: name }),
            run: () => _neDeleteCur(rel, it, true) },
        ];
      };
      const more = EB.menuButton("ellipsis", window.t("ebar.more"), items);
      actions.appendChild(more);
    } else {
      // editor-bar.js did not load: the same file actions as plain buttons, so none of them goes missing.
      const name = (it && it.name) || rel.split("/").pop();
      [["copy", window.t("common.copy_path"), (b) => { if (window.JavisCopy) window.JavisCopy(rel, b); }],
       ["folder", window.t("cs.ne_file_location"), () => _neShowLocation(rel)],
       ["pencil", window.t("cs.ne_rename_file"), () => _neRenameCur(rel, it)],
       ["trash-2", window.t("cs.ne_del_file") + ": " + name, () => _neDeleteCur(rel, it)],
       ["external-link", window.t("cs.ne_open_tab"), () => window.open(_vtRaw(rel), "_blank")],
       ["download", window.t("cs.fm_dl_title"), () => _dlFile(rel)]].forEach(([icon, label, run]) => {
        const b = mk(ic(icon), label, () => run(b));
        actions.appendChild(b);
      });
    }
    actions.appendChild(mk(ic("maximize"), window.t("cs.ne_zoom"), () => { ed.classList.toggle("ne-full"); _neSyncFull(); }, "eb-desk"));
    actions.appendChild(mk(X_ICON, window.t("cs.ne_close"), closeNote));
  }
  function _neRenderDownload(body, actions, rel, it) {
    body.className = "ne-body";
    body.innerHTML = `<div class="ne-dl"><div class="ne-dl-ico">${_fileIcon(it.ext)}</div>`
      + `<div>${esc(window.t("cs.ne_dl_note"))}<br><b>${esc(it.name)}</b></div>`
      + `<div><a href="${_vtRaw(rel, 1)}">⤓ ${esc(window.t("cs.ne_dl_link"))}</a> &nbsp;·&nbsp; <a href="${_vtRaw(rel)}" target="_blank">↗ ${esc(window.t("cs.ne_open_tab"))}</a></div></div>`;
    _neCommonBtns(actions, rel, it);
  }
  // File KHÔNG TỒN TẠI là chuyện khác hẳn file không xem trực tiếp được, nhưng trước bản này cả
  // hai rơi chung một cửa và người dùng nhận đúng một câu: "loại file này không xem trực tiếp -
  // hãy tải về". Câu đó sai sự thật khi link trỏ trượt, lại còn mời tải một thứ không có, nên
  // người dùng đi nghi ngờ loại file thay vì nghi ngờ cái link. Nói thẳng đường dẫn đã thử là
  // biến một cú bấm chết thành một báo lỗi sửa được.
  function _neRenderMissing(body, actions, rel, it, loi) {
    body.className = "ne-body";
    body.innerHTML = `<div class="ne-dl"><div class="ne-dl-ico">${_fileIcon(it.ext)}</div>`
      + `<div><b>${esc(loi || window.t("cs.ne_notfound"))}</b><br>`
      + `${esc(window.t("cs.ne_miss_a"))} <code>${esc(rel)}</code> ${esc(window.t("cs.ne_miss_b"))}<br>`
      + `${esc(window.t("cs.ne_miss_c"))}</div>`
      + `<div class="ne-hits" id="neMissHits"><span class="dim">${esc(window.t("cs.ne_miss_wait"))}</span></div></div>`;
    const ed = document.getElementById("noteEditor");
    actions.innerHTML = "";
    const b = document.createElement("button");
    b.innerHTML = X_ICON; b.title = window.t("cs.ne_close"); b.onclick = closeNote;
    actions.appendChild(b);
    if (ed) ed.classList.remove("ne-full");
    _neSyncFull();
    _neTimFileGan(String(rel).split("/").pop(), body.querySelector("#neMissHits"));
  }
  // Link hụt thường KHÔNG phải file đã mất - chỉ là tên trong chat lệch tên trên đĩa (hay gặp
  // nhất: chat ghi có dấu tiếng Việt còn file lưu không dấu). /files/search?mode=name khớp cả hai
  // chiều dấu, nên đi tìm hộ rồi bày ra cho bấm một phát là mở, thay vì bỏ người dùng ở ngõ cụt.
  async function _neTimFileGan(ten, host) {
    if (!host || !ten) return;
    let items = [];
    try {
      const r = await fetch(`/files/search?brain=${encodeURIComponent(fbrain())}&q=${encodeURIComponent(ten)}&mode=name&limit=8`);
      items = ((await r.json()) || {}).items || [];
    } catch (e) {}
    if (!host.isConnected) return;
    if (!items.length) { host.innerHTML = `<span class="dim">${esc(window.t("cs.ne_miss_none"))}</span>`; return; }
    host.innerHTML = `<span class="dim">${esc(window.t(items.length === 1 ? "cs.fm_miss_one" : "cs.fm_miss_many"))}</span>`;
    items.forEach(hit => {
      const b = document.createElement("button");
      b.type = "button";
      // Cắt tiền tố nhà brain cho dễ đọc: người dùng nghĩ theo "06 - Sources/x.md", không phải
      // theo đường dẫn đầy đủ trên đĩa.
      const nhan = (_vtHome && String(hit.path || "").indexOf(_vtHome + "/") === 0)
        ? hit.path.slice(_vtHome.length + 1) : (hit.path || hit.name);
      b.innerHTML = `${_fileIcon(hit.ext || "")} ${esc(nhan)}`;
      b.onclick = () => {
        openNote(hit.path, { name: hit.name, ext: hit.ext || "", type: "file" });
        try { _vtRevealInTree(hit.path); } catch (e) {}
      };
      host.appendChild(b);
    });
  }

  // Nạp turndown (HTML→markdown) LAZY, chỉ khi cần lưu bản WYSIWYG. + plugin GFM (bảng).
  let _tdPromise = null, _td = null;
  function _ensureTurndown() {
    if (window.TurndownService) return Promise.resolve();
    if (_tdPromise) return _tdPromise;
    const load = (src) => new Promise((res) => { const s = document.createElement("script"); s.src = src; s.onload = res; s.onerror = res; document.head.appendChild(s); });
    _tdPromise = load("https://unpkg.com/turndown@7.2.0/dist/turndown.js")
      .then(() => load("https://unpkg.com/turndown-plugin-gfm@1.0.2/dist/turndown-plugin-gfm.js"));
    return _tdPromise;
  }
  // HTML (bản render đang sửa) → markdown. GIỮ [[wikilink]] và ![[ảnh]] qua luật riêng theo data-vault-path.
  function _mdFromHtml(html) {
    if (!window.TurndownService) return null;
    if (!_td) {
      _td = new window.TurndownService({ headingStyle: "atx", bulletListMarker: "-", codeBlockStyle: "fenced", emDelimiter: "*" });
      try { if (window.turndownPluginGfm) _td.use(window.turndownPluginGfm.gfm); } catch (e) {}
      _td.addRule("wikilink", { filter: (n) => n.nodeName === "A" && n.getAttribute("data-vault-path") != null,
        replacement: (c, n) => {
          const p = n.getAttribute("data-vault-path");
          const cls = n.getAttribute("class") || "";
          if (n.querySelector && n.querySelector("img")) return c;   // ảnh vault bọc link: giữ ![[..]] từ luật ảnh
          if (cls.indexOf("jv-fcode") >= 0) return c;                // đường dẫn trong inline code: giữ nguyên `..`
          if (cls.indexOf("jv-wikilink") >= 0) {                     // wikilink thật: giữ [[path]] / [[path|alias]]
            const alias = n.getAttribute("data-wiki-alias");
            return "[[" + p + (alias ? "|" + alias : "") + "]]";
          }
          // Vault markdown link: keep [text](path), with the line suffix chat-render.js split off (#L66-L75) put back.
          return "[" + (c || p) + "](" + p + (n.getAttribute("data-vault-line") || "") + ")";
        } });
      // Vault image: keep the ORIGINAL syntax. ![[a|300]] (dragged size or alt text after |) saves
      // back as-is; ![text](a) stays ![text](a). Only a ![](..) image that was resized switches to
      // ![[..|size]], since ![](..) has nowhere to store a size - keeping it would drop the resize.
      _td.addRule("wikiimg", { filter: (n) => n.nodeName === "IMG" && n.getAttribute("data-vault-path") != null,
        replacement: (c, n) => {
          const p = n.getAttribute("data-vault-path");
          const size = n.getAttribute("data-img-size");
          const alias = n.getAttribute("data-img-alias");
          if (size) return "![[" + p + "|" + size + "]]";
          if (n.getAttribute("data-img-wiki") === "1") return "![[" + p + (alias ? "|" + alias : "") + "]]";
          // A space ends the link target in markdown: "![a](my pic.webp)" is not an image elsewhere.
          return "![" + (n.getAttribute("alt") || "") + "](" + p.replace(/ /g, "%20") + ")";
        } });
      // Các khối render đặc biệt của mdToHtml phải TRẢ VỀ đúng fence gốc khi lưu bản WYSIWYG,
      // nếu không nội dung note bị phá (mất truy vấn dataview, mất code). Round-trip:
      // Frontmatter: trả lại NGUYÊN VĂN khối `---...---`. Thiếu luật này thì mỗi lần lưu một
      // note có frontmatter là hỏng metadata (`---` thành `* * *`) - lỗi mất dữ liệu thật.
      _td.addRule("jvfrontmatter", { filter: (n) => n.nodeName === "DIV" && n.classList.contains("jv-fm"),
        replacement: (c, n) => {
          let t = n.getAttribute("data-fm") || "";
          try { t = decodeURIComponent(t); } catch (e) {}
          return t.replace(/\s+$/, "");   // turndown tự chèn dòng trống ngăn cách khối
        } });
      _td.addRule("jvdataview", { filter: (n) => n.nodeName === "DIV" && n.classList.contains("jv-dataview"),
        replacement: (c, n) => {
          let q = n.getAttribute("data-dv-q") || "";
          try { q = decodeURIComponent(q); } catch (e) {}
          return "\n\n```" + (n.getAttribute("data-dv-lang") || "dataview") + "\n" + q + "\n```\n\n";
        } });
      _td.addRule("jvcodewrap", { filter: (n) => n.nodeName === "DIV" && n.classList.contains("code-wrap"),
        replacement: (c, n) => {
          const pre = n.querySelector("pre.code-block");
          let lang = (n.querySelector(".code-lang") || { textContent: "" }).textContent.trim();
          if (lang === "text") lang = "";
          return "\n\n```" + lang + "\n" + (pre ? pre.textContent : "") + "\n```\n\n";
        } });
      _td.addRule("jvartifact", { filter: (n) => n.nodeName === "DIV" && n.classList.contains("jv-art"),
        replacement: (c, n) => {
          const art = window.JavisArtifacts && window.JavisArtifacts.get && window.JavisArtifacts.get(n.getAttribute("data-art"));
          if (!art) return c;   // registry mất (hiếm): giữ chữ, còn hơn mất trắng
          return "\n\n```" + (art.lang || (art.type === "code" ? "" : art.type)) + "\n" + art.code + "\n```\n\n";
        } });
    }
    try { return _td.turndown(html); } catch (e) { return null; }
  }

  // Thanh công cụ markdown - hoạt động CẢ trên bản render (WYSIWYG, execCommand) LẪN nguồn thô (chèn cú pháp).
  // Bảng lệnh nay ở editor-cmds.js (window.JavisEditorCmds), KHÔNG còn nằm trong hàm này:
  // cùng một bảng đó nuôi luôn phím tắt và menu gõ "/". Để mỗi nơi giữ bảng riêng là ba chỗ
  // trôi khỏi nhau ngay lần thêm lệnh đầu tiên. Hàm này giờ chỉ còn việc vẽ nút.
  // 2026-11-30: the bar is drawn by editor-bar.js (dropdowns for paragraph style, lists and inserts; Bold, Italic and
  // Link as buttons; on a phone it only shows while typing, on the keyboard, with OK). Returns its {micSlot}. The loop
  // below, one button per command, stays only for a page without editor-bar.js.
  function _neBuildToolbar(host, ctx, opts) {
    if (!host) return null;
    const EC = window.JavisEditorCmds;
    if (!EC) { host.innerHTML = ""; return null; }   // index.html nạp editor-cmds.js TRƯỚC console.js
    if (window.JavisEditorBar) {
      const bar = window.JavisEditorBar.formatBar(host, ctx, opts);
      if (ctx.wys) window.JavisEditorBar.selectionBar(ctx.wys, ctx);
      return bar;
    }
    host.innerHTML = "";
    EC.CMDS.forEach((c) => {
      const b = document.createElement("button"); b.type = "button";
      b.title = EC.btnTitle(c);                  // nhãn kèm phím tắt, vd "Checkbox (Ctrl+Shift+9)"
      // Nhãn nút có hai loại: chuỗi SVG do ic() sinh ra, và chữ thuần ("B", "</>", "―").
      // Cả hai đều đi bằng innerHTML - textContent sẽ in nguyên thẻ <svg ...> ra màn hình.
      // Chữ thuần bắt buộc escape, nếu không nút "</>" bị trình duyệt nuốt mất.
      b.innerHTML = EC.btnHtml(c);
      if (c.btn.style) b.style.cssText += c.btn.style;
      b.onmousedown = (e) => e.preventDefault();
      // Lệnh định dạng chèn chữ thẳng vào ô soạn mà không bắn sự kiện input, nên báo bộ đếm từ.
      b.onclick = () => { EC.run(c.id, ctx); if (ctx.onChange) ctx.onChange(); };
      host.appendChild(b);
    });
  }

  // Bộ đếm "N từ · M ký tự" trên thanh công cụ của trình sửa (0.65.32, chủ dự án xin 02/10).
  // `doc()` trả {text, md}: md=true thì bỏ cú pháp markdown trước khi đếm (word-count.js).
  // Đếm lại sau mỗi lần gõ, gom 250 ms để file dài không giật. Trả hàm "đếm lại" cho chỗ gọi.
  // 2026-11-30: `host` can be the .ne-count span of the status line under the file name (editor-bar.js title()). There
  // the line shows the words only ("6.313 từ"); the full "words · characters" goes in its tooltip and in the More
  // menu's header (dataset.full).
  function _neGanDemTu(host, doc, nguon) {
    if (!host || !window.JavisWordCount) return () => {};
    const inLine = !!(host.classList && host.classList.contains("ne-count"));
    const el = inLine ? host : document.createElement("span");
    el.className = "ne-count";
    let lg = "vi";
    try { lg = window.JavisI18n.lang(); } catch (e) {}
    const loc = lg === "en" ? "en-US" : "vi-VN";
    const so = (n) => Number(n || 0).toLocaleString(loc);
    const ve = () => {
      let r;
      try { const d = doc(); r = window.JavisWordCount.dem(d.text, { md: d.md }); } catch (e) { return; }
      const full = window.t("cs.ne_count", { words: so(r.words), chars: so(r.chars) });
      const noSpace = window.t("cs.ne_count_title", { nospace: so(r.charsNoSpace) });
      el.textContent = inLine ? window.t("cs.ne_count_words", { words: so(r.words) }) : full;
      el.title = inLine ? full + ". " + noSpace : noSpace;
      if (el.dataset) el.dataset.full = full;
    };
    let timer = null;
    const hen = () => { clearTimeout(timer); timer = setTimeout(ve, 250); };
    (nguon || []).forEach((n) => { if (n) n.addEventListener("input", hen); });
    if (!inLine) host.appendChild(el);
    ve();
    return hen;
  }

  // Cho khung sua file trong chat (file-editor.js) dung LAI dung bo may WYSIWYG cua editor cay:
  // nap Turndown, doi HTML<->markdown (giu [[wikilink]]/![[anh]]), va thanh cong cu markdown.
  if (typeof window !== "undefined") {
    window.JavisNoteEditor = {
      ensureTurndown: _ensureTurndown,
      mdFromHtml: _mdFromHtml,
      buildToolbar: _neBuildToolbar,
      ganDemTu: _neGanDemTu,   // bộ đếm từ + ký tự (0.65.32), khung sửa trong chat dùng chung
    };
  }

  // ============================================================
  // LÙI / TIẾN giữa các note - vệt đường đi kiểu trình duyệt
  //
  // Vì sao cần: bấm một [[wikilink]] là rời khỏi note đang đọc, và trước bản này KHÔNG có
  // đường về - phải đi tìm lại file cũ trong cây. Đọc wiki là đi theo chuỗi liên kết, nên
  // thiếu nút Lùi thì mỗi cú bấm link là một quyết định một chiều.
  //
  // Ba lựa chọn thiết kế, cả ba đều theo hướng "quen tay hơn là thông minh":
  //   1. Nút nằm BÊN TRÁI tên file, hình mũi tên ‹ › - đúng chỗ mọi trình duyệt đặt nó.
  //   2. Hết chỗ để đi thì nút MỜ ĐI chứ không biến mất. Nút ẩn hiện làm thanh tiêu đề nhảy
  //      và người dùng không bao giờ học được là có nút đó.
  //   3. Tooltip GỌI TÊN file sẽ tới ("Lùi về: Bát Giác Offer.md"), không phải chữ "Lùi" trơn.
  //      Đi sâu bốn năm tầng link thì nhớ được mình từ đâu tới là chuyện không dễ.
  // ============================================================
  // Luật đi vệt, tách riêng và THUẦN (không đụng DOM, không đụng biến ngoài) để test chạy
  // được thẳng vào nó. Ba luật, và luật thứ hai là thứ dễ bị sửa hỏng nhất về sau.
  function _neVetMoi(lichSu, viTri, nut, max) {
    if (!nut || !nut.rel) return { lichSu, viTri };
    // 1. Mở lại đúng file đang đứng (bấm lại chính nó trong cây) thì không đẻ thêm một bước.
    if (viTri >= 0 && lichSu[viTri] && lichSu[viTri].rel === nut.rel) {
      const ra = lichSu.slice(); ra[viTri] = nut;
      return { lichSu: ra, viTri };
    }
    // 2. Đang đứng GIỮA vệt mà đi chỗ mới thì nhánh TIẾN bị cắt - y như trình duyệt. Không cắt
    //    thì bấm Tiến sẽ nhảy sang một nhánh người ta đã bỏ, và không cách nào đoán ra vì sao.
    const ra = lichSu.slice(0, viTri + 1);
    ra.push(nut);
    // 3. Vệt là để quay lại chỗ vừa đọc, không phải nhật ký cả phiên: quá trần thì rụng đầu.
    while (ra.length > max) ra.shift();
    return { lichSu: ra, viTri: ra.length - 1 };
  }

  function _neDayLichSu(rel, it) {
    const nut = { rel: rel || "", name: (it && it.name) || String(rel || "").split("/").pop(),
                  ext: (it && it.ext) || "" };
    const kq = _neVetMoi(_neLichSu, _neViTri, nut, NE_LICH_SU_MAX);
    _neLichSu = kq.lichSu; _neViTri = kq.viTri;
  }

  // Nội dung có khác lúc vừa mở không. So với BẢN ĐÃ VÒNG QUA markdown lúc mở, không phải
  // chữ thô đọc từ đĩa: bản render WYSIWYG đổi lại thành markdown luôn lệch đôi chỗ so với
  // file gốc (turndown chuẩn hoá dấu, xuống dòng). So với file gốc thì mỗi lần chỉ ĐỌC rồi
  // rời đi cũng bị tính là có sửa, và Javis sẽ âm thầm ghi đè định dạng của file đó.
  function _neCoSuaChua() {
    if (!_neSaveFn || !_neLayNoiDung || _neGocText == null) return false;
    try { return _neLayNoiDung() !== _neGocText; } catch (e) { return false; }
  }

  function _neVeNutLui() {
    const host = document.getElementById("neNav");
    if (!host) return;
    const truoc = _neViTri > 0 ? _neLichSu[_neViTri - 1] : null;
    const sau = _neViTri >= 0 && _neViTri < _neLichSu.length - 1 ? _neLichSu[_neViTri + 1] : null;
    host.innerHTML = "";
    [[truoc, -1, "chevron-left", window.t("cs.ne_back"), window.t("cs.ne_back_none"), "Alt+←"],
     [sau, 1, "chevron-right", window.t("cs.ne_fwd"), window.t("cs.ne_fwd_none"), "Alt+→"]]
      .forEach(([dich, buoc, icon, nhan, khiTrong, phim]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.innerHTML = ic(icon);
        b.disabled = !dich;
        b.title = dich ? `${nhan}: ${dich.name} (${phim})` : `${khiTrong} (${phim})`;
        b.setAttribute("aria-label", b.title);
        b.onclick = () => _neDiLichSu(buoc);
        // Forward leaves the row on a phone and in a narrow bar (2026-11-30); the More menu lists it there.
        if (buoc > 0) b.className = "eb-wide eb-desk";
        host.appendChild(b);
      });
  }

  async function _neDiLichSu(buoc) {
    const dich = _neLichSu[_neViTri + buoc];
    if (!dich) return;
    // Giữ chữ đang gõ dở: lưu TRƯỚC khi rời đi, và lưu hỏng thì KHÔNG đi. Đi tiếp lúc đó là
    // vứt bài người ta vừa viết mà không nói một câu nào.
    if (_neCoSuaChua() && (await _neSaveFn()) === false) return;
    _neViTri += buoc;
    _neDangDiLichSu = true;
    openNote(dich.rel, { name: dich.name, ext: dich.ext, type: "file" });
    try { _vtRevealInTree(dich.rel); } catch (e) {}
  }

  async function openNote(rel, it, opts) {
    const ed = document.getElementById("noteEditor"); if (!ed) return;
    // The toolbar (editor-bar.js) and the Share button (file-editor.js) are the lazy group "editor", so the app opens
    // lighter; the background load has it ready almost always, and a file opened before that waits for it here.
    if (!window.JavisEditorBar && window.JavisNapCham) { try { await window.JavisNapCham.cho("editor"); } catch (e) {} }
    it = it || {}; const ext = (it.ext || "").toLowerCase();
    // Rời một file đang sửa dở (bấm [[wikilink]], bấm file khác trong cây) thì lưu lại trước.
    // Trước bản này chữ vừa gõ bay sạch, im lặng - và nút Lùi/Tiến làm chuyện rời file xảy ra
    // thường xuyên hơn hẳn nên không vá thì đây thành cái bẫy.
    if (_neOpenRel && _neOpenRel !== (rel || "") && _neCoSuaChua()) {
      if ((await _neSaveFn()) === false) return;   // lưu hỏng thì ở lại, lỗi hiện trên nút Lưu
    }
    // Write what the old file still has pending (also when this same file is opened again, before it is read back).
    await _neDropAssist();
    const laLichSu = _neDangDiLichSu;
    _neDangDiLichSu = false;
    if (!laLichSu) _neDayLichSu(rel, it);
    _neVeNutLui();
    // 0.432.1: a file opens RIGHT IN the current frame (the middle column of the main screen, the
    // chat's place on the Chat page, the file list on the Files page), never full screen by itself.
    // Owner, 01/11/2026: "html hoặc .md khi mở mặc định nó zoom to hết cỡ, anh cần nó zoom trong
    // khung, ấn mở zoom ra thì mới ra toàn màn hình". The toolbar's maximize button goes full screen,
    // and moving to another file (a [[wikilink]], Back/Forward) keeps whatever size the owner chose.
    // `inPlace` still forces the frame (Ctrl+D daily note); `full` forces full screen.
    const daMo = !ed.hidden;
    ed.hidden = false;
    if (opts && opts.full) ed.classList.add("ne-full");
    else if (!daMo || (opts && opts.inPlace)) ed.classList.remove("ne-full");
    _neSyncFull();
    _neOpenRel = rel || "";     // để chip "file đang mở" biết có cần nạp lại hay chỉ cần đưa mắt về
    _neLayNoiDung = null; _neGocText = null;   // file mới: mốc so sánh dựng lại ở dưới
    // Đang ở trang Trò chuyện thì trình sửa chiếm chỗ khung chat thay vì đè lên visual não
    // (thứ không hề hiện ở trang này). Trang Tệp tin cũng vậy: chiếm chỗ danh sách file.
    // The Teams page (2026-11-15) hosts it in place of the team chat, the way the Partners page does.
    if (document.body.classList.contains("on-chat") || document.body.classList.contains("on-teams")) _borrowNoteEditor();
    else if (document.body.classList.contains("on-files")) _borrowNoteEditor(document.getElementById("fmEdit"));
    document.removeEventListener("keydown", _neKeyHandler, true);
    document.addEventListener("keydown", _neKeyHandler, true);
    try { if (window.__javisGraph && window.__javisGraph.pause) window.__javisGraph.pause(); } catch (e) {}
    // File name with a small line under it for the save state and the word count (editor-bar.js, 2026-11-30).
    const titleEl = document.getElementById("neTitle");
    _neTitleCtl = window.JavisEditorBar
      ? window.JavisEditorBar.title(titleEl, { icon: _fileIcon(ext), name: it.name || rel,
          path: _neShownPath(rel) })
      : null;
    if (!_neTitleCtl) titleEl.innerHTML = `<span class="vt-ico">${_fileIcon(ext)}</span>${esc(it.name || rel)}`;
    const actions = document.getElementById("neActions"); const body = document.getElementById("neBody");
    _neDropPz();
    actions.innerHTML = ""; body.innerHTML = ""; body.className = "ne-body"; _neSaveFn = null;

    if (VT_IMG_EXTS.includes(ext)) {
      body.innerHTML = `<div class="ne-img"><img src="${_vtRaw(rel)}" alt="${esc(it.name || "")}" draggable="false"></div>`;
      // 0.405.0: zoom and pan (pan-zoom.js) once the picture knows its size; the page itself cannot pinch-zoom.
      const pic = body.querySelector(".ne-img img");
      pic.onload = () => {
        if (!window.JavisPanZoom || !pic.isConnected || !pic.naturalWidth) return;
        _nePz = window.JavisPanZoom.attach(pic.parentNode, pic, { w: pic.naturalWidth, h: pic.naturalHeight });
      };
      _neCommonBtns(actions, rel, it); _vtMarkActive(null); return;
    }
    // .pdf: trình duyệt tự đọc được, nên xem NGAY tại chỗ thay vì mời tải về. Popup cũ của trang
    // Tệp tin có sẵn khung xem này; bỏ popup mà không mang theo là mất một thứ đang chạy tốt.
    // 0.332.0 (owner, phone): Safari on an iPhone grows a PDF iframe to the whole document, so scrolling
    // through it carried the toolbar (and its close button) off the top with no way back. The PDF now
    // scrolls inside its own box, and on a phone a round close button floats over it (.pdf-float-close).
    if (VT_FRAME_EXTS.includes(ext)) {
      body.innerHTML = `<div class="ne-pdf"><iframe class="ne-frame" src="${_vtRaw(rel)}"></iframe></div>` +
        `<button type="button" class="pdf-float-close" title="${esc(window.t("cs.ne_close"))}" aria-label="${esc(window.t("cs.ne_close"))}">${X_ICON}</button>`;
      body.querySelector(".pdf-float-close").onclick = closeNote;
      _neCommonBtns(actions, rel, it); _vtMarkActive(null); return;
    }
    if (VT_TEXT_EXTS.includes(ext)) {
      body.innerHTML = `<div class="vt-info" style="padding:16px">${esc(window.t("cs.ne_opening"))}</div>`;
      let resp, d = {};
      try { resp = await fetch(`/files/read?brain=${encodeURIComponent(fbrain())}&path=${encodeURIComponent(rel)}`); d = await resp.json().catch(() => ({})); }
      catch (e) { _neRenderDownload(body, actions, rel, it); return; }
      // 404 = không có file ở đường dẫn đó (server trả rõ như vậy). Mọi lỗi còn lại - nhị phân,
      // quá to - vẫn là file CÓ THẬT nên đường tải về mới có nghĩa.
      if (resp.status === 404) { _neRenderMissing(body, actions, rel, it, d.error); return; }
      if (!resp.ok || d.error || d.content == null) { _neRenderDownload(body, actions, rel, it); return; }
      // Mở file để sửa = GHIM nó vào khung chat làm file đầu vào. Mở file khác thì thay chỗ,
      // nên chỉ cần gọi set() ở đây, không phải dọn ghim cũ. Đóng trình sửa KHÔNG bỏ ghim:
      // đóng ra để quay sang chat về chính file đó là luồng thường gặp nhất.
      try { if (window.JavisPin && d.abs) window.JavisPin.set({ name: d.name || it.name || rel, rel, abs: d.abs }); } catch (e) {}
      const isMd = ext === ".md";
      if (isMd) { try { await _ensureTurndown(); } catch (e) {} }   // để lưu bản render (WYSIWYG) → markdown
      const wysOk = isMd && !!window.TurndownService;
      body.className = "ne-body" + (isMd ? (wysOk ? " ne-md mode-wys" : " ne-md mode-source") : " mode-source");
      body.innerHTML = isMd
        ? `<div class="ne-fmt"></div><div class="ne-panes"><div class="ne-prev ne-wys" id="neWys" contenteditable="true" spellcheck="false"></div><div class="ne-src"><textarea id="neText" spellcheck="false"></textarea></div></div>`
        : `<div class="ne-src"><textarea id="neText" spellcheck="false"></textarea></div>`;
      const ta = document.getElementById("neText"); ta.value = d.content || "";
      let mdGetter = null;
      let auto = null;                                 // this file's autosave, created below
      const pokeAuto = () => { if (auto) auto.poke(); };
      let applyText = (txt) => { ta.value = txt; };    // puts a restored draft into the editor
      let micTarget = () => ({ kind: "ta", el: ta });
      let fmtBar = null;                               // the .md format bar (editor-bar.js), its mic slot
      let typingAreas = [ta];                          // where the caret means "typing" (phone keyboard bar)
      if (isMd) {
        const wys = document.getElementById("neWys");
        // Thu muc chua CHINH file nay: de ![](anh.jpg) trong note nam o thu muc con tim anh
        // canh no, dung nhu Obsidian, chu khong di tim <goc brain>/anh.jpg roi hien o xam.
        const neThuMuc = rel.includes("/") ? rel.slice(0, rel.lastIndexOf("/")) : "";
        // {trinhSua:true}: khối code dài giữ nguyên hình khối code thay vì thu thành thẻ
        // artifact - trong trình sửa, nội dung phải nhìn thấy và sửa được tại chỗ.
        wys.innerHTML = window.mdToHtml ? window.mdToHtml(ta.value, null, { trinhSua: true, thuMuc: neThuMuc }) : esc(ta.value);
        let curMode = wysOk ? "wys" : "source";
        // Tick checkbox task trong bản render -> tự lưu ngay (như Obsidian), khỏi bấm nút Lưu
        wys.addEventListener("jv-task-toggle", () => { if (_neSaveFn) _neSaveFn(); });
        const wysToSrc = () => { const md = _mdFromHtml(wys.innerHTML); if (md != null) ta.value = md; };
        const srcToWys = () => { wys.innerHTML = window.mdToHtml ? window.mdToHtml(ta.value, null, { trinhSua: true, thuMuc: neThuMuc }) : esc(ta.value); };
        applyText = (txt) => { ta.value = txt; srcToWys(); if (demLai) demLai(); };
        micTarget = () => (curMode === "wys" ? { kind: "wys", el: wys } : { kind: "ta", el: ta });
        let demLai = null;
        // OK (phone keyboard bar) saves now; the bar itself lets the keyboard go down.
        fmtBar = _neBuildToolbar(body.querySelector(".ne-fmt"), { mode: () => curMode, ta, wys,
          onChange: () => { if (demLai) demLai(); pokeAuto(); } },   // thanh công cụ chạy cả 2 chế độ
          { onDone: () => { if (_neSaveFn) _neSaveFn(); } });
        typingAreas = [wys, ta];
        // Đếm chữ HIỆN RA: chế độ Sửa lấy chữ của bản render, chế độ Mã nguồn bỏ cú pháp markdown.
        // 2026-11-30: the count sits in the line under the file name; the format bar only without editor-bar.js.
        demLai = _neGanDemTu(_neTitleCtl ? _neTitleCtl.countEl : body.querySelector(".ne-fmt"),
          () => (curMode === "wys" ? { text: wys.innerText, md: false } : { text: ta.value, md: true }), [ta, wys]);
        mdGetter = () => (curMode === "wys" ? (_mdFromHtml(wys.innerHTML) != null ? _mdFromHtml(wys.innerHTML) : ta.value) : ta.value);
        // eb-desk: on a phone the switch moves into the More sheet (editor-bar.js draws it from this one).
        const seg = document.createElement("span"); seg.className = "ne-seg eb-desk";
        [[window.t("common.edit"), "mode-wys"], [window.t("cs.ne_source"), "mode-source"]].forEach(([lbl, cls]) => {
          const b = document.createElement("button"); b.type = "button"; b.textContent = lbl; b.classList.toggle("active", cls === (curMode === "wys" ? "mode-wys" : "mode-source"));
          b.onclick = () => {
            const toSrc = cls === "mode-source";
            if (toSrc && curMode === "wys") wysToSrc();
            else if (!toSrc && curMode === "source") srcToWys();
            curMode = toSrc ? "source" : "wys";
            body.className = "ne-body ne-md " + cls;
            if (demLai) demLai();
            if (fmtBar && fmtBar.refresh) fmtBar.refresh();
            try { if (window.JavisEditorBar) window.JavisEditorBar.hideSelectionBar(); } catch (e) {}
            seg.querySelectorAll("button").forEach(x => x.classList.remove("active")); b.classList.add("active");
          };
          seg.appendChild(b);
        });
        actions.appendChild(seg);
      } else {
        // File nguồn (.html, .css, .js, .json, .py...): tô màu cú pháp cho dễ đọc. .md không
        // đi nhánh này vì thanh công cụ soạn thảo tự chèn chữ vào textarea mà không bắn sự
        // kiện input, lớp màu sẽ lệch khỏi nội dung thật.
        try {
          const hlLang = window.JavisCodeHL ? window.JavisCodeHL.langFromPath(rel) : "";
          if (hlLang) window.JavisCodeHL.attach(ta, hlLang);
        } catch (e) {}
        // File chữ khác không có thanh định dạng: bộ đếm đếm nguyên văn, nằm ở dòng dưới tên file (2026-11-30);
        // không có editor-bar.js thì đứng đầu thanh nút phía trên như trước.
        _neGanDemTu(_neTitleCtl ? _neTitleCtl.countEl : actions, () => ({ text: ta.value, md: false }), [ta]);
        // .html (0.430.2): opens on the PREVIEW, like an artifact, with a Code tab (html-preview.js).
        if (window.JavisHtmlPreview && window.JavisHtmlPreview.isHtmlPath(rel)) _neHtmlTabs(body, actions, ta, rel);
      }
      // Mốc so sánh "đã sửa gì chưa": lấy SAU khi dựng xong khung soạn, tức là bản đã vòng
      // qua markdown một lượt - xem chú thích ở `_neCoSuaChua`.
      const getter = () => (mdGetter ? mdGetter() : ta.value);
      _neLayNoiDung = getter;
      try { _neGocText = _neLayNoiDung(); } catch (e) { _neGocText = null; }
      // One write of the file. Autosave, Save, Ctrl+S and every "save before leaving" path go through it. Returns
      // true/false: the automatic callers (leaving the file, Back) decide from it whether to go on or stay.
      const write = async (content, o) => {
        const fd = new FormData(); fd.append("brain", fbrain()); fd.append("path", rel); fd.append("content", content);
        try {
          const r = await (await fetch("/files/write", { method: "POST", body: fd, keepalive: !!(o && o.keepalive) })).json();
          if (r.ok) {
            if (_neLayNoiDung === getter) _neGocText = content;   // vừa lưu = mốc mới, không thì rời file lại lưu lần nữa
            return true;
          }
        } catch (e) { /* the autosave keeps the words and tries again */ }
        return false;
      };
      // No Save button since 2026-11-30 (owner: autosave on a pause, OK, X, leaving the screen and Ctrl+S is enough).
      // The line under the file name shows the autosave state like Google Docs: Saved, Saving..., or a red "not saved,
      // tap to retry". Without editor-bar.js a plain Save button stands in.
      const titleCtl = _neTitleCtl;
      let saveBtn = null;
      if (!titleCtl) {
        saveBtn = document.createElement("button"); saveBtn.type = "button";
        saveBtn.innerHTML = SAVE_ICON + " " + esc(window.t("common.save")); saveBtn.title = window.t("cs.ne_save_title");
      }
      const paintSave = (st) => {
        if (titleCtl) { titleCtl.save(st); return; }
        saveBtn.innerHTML = st === "saved" ? CHECK_ICON + " " + esc(window.t("cs.ne_saved"))
          : st === "saving" ? SAVE_ICON + " " + esc(window.t("cs.ne_saving"))
          : st === "error" ? WARN_ICON + " " + esc(window.t("cs.ne_save_err"))
          : SAVE_ICON + " " + esc(window.t("common.save"));
        saveBtn.title = window.t(st === "error" ? "cs.ne_save_err_title" : "cs.ne_save_title");
      };
      if (window.JavisAutosave) {
        auto = window.JavisAutosave.attach({
          key: fbrain() + "::" + rel,
          original: d.content || "",
          get: getter,
          baseline: _neGocText,
          save: write,
          sources: [ta, document.getElementById("neWys")],
          apply: applyText,
          onStatus: paintSave,
          onRestored: () => { try { toast(window.t("cs.ne_draft_restored")); } catch (e) {} },
        });
        _neAuto = auto;
        _neSaveFn = () => auto.flush();
      } else {
        _neSaveFn = async () => { const ok = await write(getter()); paintSave(ok ? "saved" : "error"); return ok; };
      }
      if (titleCtl) { titleCtl.save("idle"); titleCtl.onRetry(() => _neSaveFn && _neSaveFn()); }
      else { saveBtn.onclick = () => _neSaveFn(); actions.appendChild(saveBtn); }
      // Mic: speak and the words land at the cursor (editor-dictate.js), same recorder as the chat box. Prose files
      // only (.md, .txt): dictating into JSON or code is not something anyone asked for. A .md file has it in the
      // format bar (on a phone, the keyboard bar); a .txt file on the title row.
      if (window.JavisEditorDictate && (isMd || ext === ".txt")) {
        _neMic = window.JavisEditorDictate.attach({
          host: (fmtBar && fmtBar.micSlot) || body.querySelector(".ne-fmt") || actions,
          target: micTarget,
          onChange: pokeAuto,
        });
        if (fmtBar) _neMic.button.classList.add("eb-ib");
        else if (saveBtn && !body.querySelector(".ne-fmt")) actions.insertBefore(_neMic.button, saveBtn);
      }
      _neCommonBtns(actions, rel, it);
      // Phone: the format bar (or, for other text files, a bar with only OK) shows while the caret is in the text.
      if (window.JavisEditorBar) {
        _neTyping = window.JavisEditorBar.typing(document.getElementById("noteEditor"), typingAreas,
          { onDone: () => { if (_neSaveFn) _neSaveFn(); }, dockHost: isMd ? null : document.getElementById("noteEditor") });
      }
      _vtMarkActive(isMd ? rel : null);
      // A preview needs no keyboard, and on a phone a file opens for reading: the keyboard comes when the text is tapped.
      const phone = !!(window.JavisEditorBar && window.JavisEditorBar.isPhone());
      if (!body.classList.contains("mode-preview") && !phone) ta.focus();
      return;
    }
    _neRenderDownload(body, actions, rel, it); _vtMarkActive(null);
  }

  // Preview / Code tabs for an .html file in the editor. The preview draws the code in the editor
  // right now, so an edit shows on the next switch back without saving first.
  function _neHtmlTabs(body, actions, ta, rel) {
    const HP = window.JavisHtmlPreview;
    const prev = document.createElement("div");
    prev.className = "ne-prev ne-html-prev";
    body.appendChild(prev);
    body.className = "ne-body mode-preview";
    let shown = null;
    const draw = () => {
      if (shown === ta.value) return;
      shown = ta.value;
      HP.render(prev, ta.value, rel, (p) => _vtRaw(p));
    };
    // eb-desk: on a phone the switch moves into the More sheet (editor-bar.js draws it from this one).
    const seg = document.createElement("span"); seg.className = "ne-seg eb-desk";
    [["preview", window.t("crender.ap_preview")], ["source", window.t("crender.ap_source")]].forEach(([mode, lbl]) => {
      const b = document.createElement("button"); b.type = "button"; b.textContent = lbl;
      b.classList.toggle("active", mode === "preview");
      b.onclick = () => {
        body.className = "ne-body mode-" + mode;
        seg.querySelectorAll("button").forEach(x => x.classList.toggle("active", x === b));
        if (mode === "preview") draw(); else ta.focus();
      };
      seg.appendChild(b);
    });
    actions.insertBefore(seg, actions.firstChild);
    draw();
  }

  // Tooltip NHANH cho rail khi thu gọn (native title trễ ~500ms). 1 node body-level, thoát mọi overflow clip.
  // Từ điển i18n về (hoặc user đổi ngôn ngữ giao diện): đá biến đếm cho Alpine vẽ lại rail
  // và tiêu đề trang, rồi quét lại các nhãn tĩnh trong index.html.
  window.addEventListener("javis:i18n", () => {
    try {
      const st = window.Alpine && Alpine.store("nav");
      if (st) st.i18nTick++;
    } catch (e) { /* Alpine chưa dựng xong - lát nữa nó đọc từ điển đã đầy rồi */ }
    // Trang Cộng sự dựng khung bằng t() và không tự nghe sự kiện này. Trang cuối được khôi phục
    // NGAY lúc khởi động, nên từ điển về chậm một nhịp là khung kẹt ở mã khoá (`ws.tab_agent`,
    // `sess.new_chat`...) tới khi người dùng đổi trang. Dựng lại tại chỗ một lần: đường này đã có
    // sẵn (đổi brain cũng gọi thẳng renderPage). Cờ tự hạ sau lần dựng, nên không lặp.
    try {
      const st = window.Alpine && Alpine.store("nav");
      if (st && st.active === "workspace" && window.JavisWorkspace
          && window.JavisWorkspace.dungKhiChuaCoTuDien && window.JavisWorkspace.dungKhiChuaCoTuDien()) {
        renderPage("workspace");
      }
    } catch (e) { /* dựng lại hỏng thì giữ khung cũ, phần quét nhãn tĩnh bên dưới vẫn phải chạy */ }
    try { window.JavisI18n && JavisI18n.applyDom(); } catch (e) { /* noop */ }
    // Hai ô chọn ngôn ngữ (đáy rail + trang Cài đặt) phải chỉ cùng một giá trị: đổi ở đâu
    // thì ô kia tự nhảy theo, không cần F5.
    try {
      for (const id of ["railLang", "vpUiLang"]) {
        const sel = document.getElementById(id);
        if (sel && window.JavisI18n && sel.value !== JavisI18n.lang()) sel.value = JavisI18n.lang();
      }
    } catch (e) { /* noop */ }
  });

  function initRailTooltip() {
    const nav = document.querySelector(".rail-nav"); if (!nav) return;
    let tip = document.getElementById("railTip");
    if (!tip) { tip = document.createElement("div"); tip.id = "railTip"; tip.className = "rail-tip"; document.body.appendChild(tip); }
    let timer = null, cur = null;
    const collapsed = () => document.body.classList.contains("rail-collapsed");
    nav.addEventListener("mouseover", (e) => {
      const btn = e.target.closest(".rail-item"); if (!btn || !collapsed() || btn === cur) return;
      cur = btn;
      if (btn.hasAttribute("title")) { btn.dataset.tip = btn.getAttribute("title"); btn.removeAttribute("title"); }  // chặn tooltip native chậm
      clearTimeout(timer);
      timer = setTimeout(() => {
        const label = btn.dataset.tip || ""; if (!label) return;
        const r = btn.getBoundingClientRect();
        tip.textContent = label;
        tip.style.top = (r.top + r.height / 2) + "px";
        tip.style.left = (r.right + 8) + "px";
        tip.classList.add("show");
      }, 90);
    });
    nav.addEventListener("mouseout", (e) => {
      const btn = e.target.closest(".rail-item"); if (!btn) return;
      if (e.relatedTarget && btn.contains(e.relatedTarget)) return;
      clearTimeout(timer); tip.classList.remove("show");
      if (btn.dataset.tip && !btn.hasAttribute("title")) btn.setAttribute("title", btn.dataset.tip);   // trả title cho accessibility
      if (btn === cur) cur = null;
    });
  }

  // ── Đèn báo não: bộ não (Claude/Codex) mất đăng nhập thì thắp dải đỏ trên thanh trạng thái.
  // Não chết thì chính não không tự báo được, nên server probe + cắm cờ, UI chỉ việc hỏi.
  // Thông báo phải NGẮN và nói được VIỆC CẦN LÀM. Bản cũ ghép tên engine với câu báo lỗi
  // của server rồi nối thêm hướng dẫn, ra một chuỗi dài hơn cả thanh trạng thái nên bị cắt
  // cụt, và nó còn chỉ sai chỗ ("mở terminal gõ /login") vì giờ kết nối ở trang Models.
  // Người dùng cũng không cần biết "bộ não claude" là gì: với họ chỉ có một sự thật là chưa
  // dùng được Javis, và một việc phải làm là vào Models.
  // The dead engines of the last health answer, kept so the banner can be redrawn without asking the server again.
  let _engineDead = [];
  // `shared` (2026-12-13) is the read at start-up only: the composer's + menu asks /connect/health at the same moment,
  // and the two then share one request (fetch-gop.js). Every later poll asks for the newest answer on its own.
  async function refreshEngineBanner(shared) {
    const b = document.getElementById("engineBanner");
    if (!b) return;
    let d;
    try {
      const r = await fetch("/connect/health", shared === true ? undefined : { cache: "no-store" });
      if (!r.ok) return;   // chưa đăng nhập dashboard thì thôi, đừng nháy lỗi
      d = await r.json();
    } catch (e) { return; }
    _engineDead = Object.entries(d.engines || {}).filter(([, rec]) => rec && rec.ok === false);
    drawEngineBanner();
  }

  // Drawing is separate from fetching: the health answer often lands BEFORE the dictionary on a cold load, and the
  // banner then showed the raw key `cs.eng_nomodel` until the next 90 second poll. The dictionary event (first load
  // and every language change) redraws it from the kept answer.
  function drawEngineBanner() {
    const b = document.getElementById("engineBanner");
    if (!b) return;
    const dead = _engineDead;
    if (!dead.length) { b.hidden = true; return; }
    b.innerHTML = WARN_ICON + " " + esc(window.t("cs.eng_nomodel"));
    // Chi tiết kỹ thuật (engine nào, lỗi gì) chuyển vào tooltip: cần khi đi hỏi, nhưng
    // không đáng chiếm chỗ trên thanh trạng thái.
    const [name, rec] = dead[0];
    b.title = window.t("cs.eng_dead", { ten: name, loi: rec.message || window.t("cs.eng_noresp") })
      + " " + window.t("cs.eng_gotomodels");
    b.hidden = false;
  }
  window.addEventListener("javis:i18n", drawEngineBanner);

  function boot() {
    document.body.classList.add("has-rail");
    // Áp lại trạng thái thu gọn panel Vault ĐÃ LƯU ngay lúc tải trang (nút bấm gắn trong
    // _vtWire, nhưng chờ tới đó mới áp thì panel nháy to rồi mới thu).
    try { if (localStorage.getItem("javis_vault_thu") === "1") document.body.classList.add("vault-thu"); } catch (e) {}
    // Thu khung HỘI THOẠI (cột phải màn chính) - co vào bên phải, có nhớ. CSS đã tự vô
    // hiệu ở màn hẹp (cột đó chính là khung chat mobile) nên chỉ cần gắn handler + áp lại.
    const cct = document.getElementById("chatColThu"), ccm = document.getElementById("chatColMo");
    const datChatColThu = (thu) => {
      document.body.classList.toggle("chatcol-thu", thu);
      try { localStorage.setItem("javis_chatcol_thu", thu ? "1" : "0"); } catch (e) {}
    };
    if (cct) cct.onclick = () => datChatColThu(true);
    if (ccm) ccm.onclick = () => datChatColThu(false);
    try { if (localStorage.getItem("javis_chatcol_thu") === "1") document.body.classList.add("chatcol-thu"); } catch (e) {}
    refreshEngineBanner(true);
    setInterval(refreshEngineBanner, 90000);
    // Báo "chưa kết nối" mà không đưa được người ta tới chỗ kết nối thì chỉ là than phiền.
    const _eb = document.getElementById("engineBanner");
    if (_eb) _eb.addEventListener("click", () => navigateTo("models"));
    const ver = document.getElementById("railVersion");
    if (ver) {
      // Hiện tạm, thay ngay bằng phiên bản thật từ server. Số tạm lấy từ khối javis-fresh mà index.html (luôn mới) mang
      // theo: /version mà trượt (máy chủ đang khởi động) thì vẫn đúng số, không phải con số dự phòng cũ v0.4.3 như ảnh khách.
      let verTam = APP_VERSION;
      try { verTam = JSON.parse(document.getElementById("javis-fresh").textContent).version || APP_VERSION; } catch (e) {}
      ver.textContent = "v" + verTam;
      fetch("/version").then(r => r.json()).then(d => { if (d && d.current) ver.textContent = "v" + d.current; }).catch(() => {});
    }
    // Theo dõi Studio mở/đóng → bật/tắt graph theo
    const st = document.getElementById("studio");
    if (st) new MutationObserver(recomputeGraph).observe(st, { attributes: true, attributeFilter: ["class"] });
    // Màn hình co/giãn qua ngưỡng mobile → tính lại (chỉ tắt/bật graph, KHÔNG tự nhảy trang:
    // đang đứng ở màn Javis mà tự bị đẩy sang Trò chuyện là mất chỗ đang xem)
    window.matchMedia("(max-width: 860px)").addEventListener("change", recomputeGraph);
    // Đổi brain (Select Brain) → nạp lại trang quản lý đang xem theo brain mới (không cần F5)
    const gs = document.getElementById("graphSource");
    if (gs) gs.addEventListener("change", () => {
      const active = Alpine.store("nav").active;
      if (active !== "home") renderPage(active);
      // Cây vault ở cột trái sống ngoài hệ cview → tự làm mới theo brain mới
      _vtCache.clear(); _vtIndex = null; _vtActivePath = null; renderVaultTree();
      // Ghim của brain cũ trỏ ra ngoài brain mới → bỏ, kẻo Javis sửa nhầm file brain khác.
      try { if (window.JavisPin) window.JavisPin.clear(); } catch (e) {}
      // Vệt đường đi cũng thuộc brain cũ: mọi bước trong đó trỏ vào file của brain kia.
      _neLichSu = []; _neViTri = -1; _neVeNutLui();
    });

    // Cột trái = Vault explorer (luôn có trong DOM ở màn home) → nạp cây ngay khi khởi động
    renderVaultTree();
    initRailTooltip();   // tooltip nhanh cho rail thu gọn
    // Trang đầu của thiết bị là Trò chuyện; các lần sau quay lại đúng khung đang dùng.
    // Khôi phục ngay, trước các lời gọi mạng ở freshSettings, để tránh nháy màn Javis.
    khoiPhucTrang();
    // 2026-11-09: the start-up screen waits from here for the first page's own "Loading..." lines to go (boot-splash.js).
    try { if (window.JavisBoot) window.JavisBoot.pageStarted(); } catch (e) {}
    // 2026-11-12: the brain graph is built only once the home screen is in view (app.js ensureGraph). Opening on Chat
    // or Partners no longer downloads the graph and runs its physics behind that page.
    try { if (window.JavisCockpit && window.JavisCockpit.firstPage) window.JavisCockpit.firstPage(Alpine.store("nav").active); } catch (e) {}

    // Deep links in the URL hash: #open=<vault path> (file links in chat), #cs=<agent|workflow:slug[:session]> (a
    // partner's chat), #p=<page id> (a dashboard page, issue 1346) and #task=<id> (one item of the Tasks page). Read once on load, after settings (below), and
    // again each time the hash changes in an open tab, so a link followed there works too. A hash is handled once, so
    // the load read and a hashchange racing it never open the same thing twice. Nothing here writes the hash, so a
    // hash the app sets itself (the #p= fallbacks of other modules) cannot loop back into this.
    let deepHashDone = null;
    const runDeepLink = () => {
      const h = location.hash || "";
      if (h === deepHashDone) return;
      deepHashDone = h;
      // #open= goes through openVaultPath, NOT openFilesAt: an editable file opens straight in the editor, exactly like
      // a plain click on the link (before 0.30.2 the two paths gave two different results).
      try {
        const m = /^#open=(.+)$/.exec(h);
        if (m) openVaultPath(decodeURIComponent(m[1]));
        const c = /^#cs=(.+)$/.exec(h);
        if (c) moCongSu(decodeURIComponent(c[1]));
        const p = deepLinkPage(h);
        if (p) Alpine.store("nav").go(p);
        const tk = deepLinkTask(h);
        if (tk) openTaskLink(tk);
        const cv = deepLinkConv(h);
        if (cv) openConvLink(cv);
      } catch (e) {}
    };
    window.addEventListener("hashchange", runDeepLink);
    // A team member opens on the first page their role has: the brain graph (home) needs a socket they cannot open.
    if (window.JavisMember) {
      graphEnabled = false;
      try { Alpine.store("nav").go(memberPageFor("home")); } catch (e) {}
      // When the owner changes this member's role or pages, reload so the rail follows.
      const _sig = (x) => (x.role || "") + "|" + (Array.isArray(x.pages) ? x.pages.join(",") : "");
      const _mine = _sig(window.JavisMember);
      setInterval(async () => {
        if (document.hidden) return;
        try {
          const r = await fetch("/auth/status", { cache: "no-store" });
          if (!r.ok) return;
          const s = await r.json();
          if (s.member_id && _sig(s) !== _mine) location.reload();
          else if (!s.authed) location.reload();
        } catch (e) {}
      }, 20000);
    }

    freshSettings().then(async s => {
      // Máy này CHƯA chọn ngôn ngữ (i18n đang đoán theo trình duyệt): ngôn ngữ đã lưu trên
      // server thắng phần đoán. Không có bước này thì người dùng Việt cũ có trình duyệt để
      // tiếng Anh sẽ bị đổi sang tiếng Anh trong im lặng khi lên 0.66.0. Server chưa lưu gì
      // (bản cài mới, `ui_lang` rỗng) thì ngược lại: ghi ngôn ngữ vừa đoán lên, để Telegram
      // và việc nền cũng biết chủ máy đọc tiếng gì.
      try {
        const I = window.JavisI18n;
        const langs0 = s.lang_list || [];
        const srv = String((s.locale && s.locale.ui_lang) || "");
        // Giá trị do dashboard TỰ GHI theo trình duyệt (ui_lang_nguon = "tu_dong") không được áp
        // lên thiết bị khác: nó chỉ nói thiết bị ghé đầu tiên đọc tiếng gì, không phải chủ máy
        // đã chọn. Giá trị không có nguồn là của bản cài cũ, coi như đã chọn.
        const srvChon = srv && (s.locale && s.locale.ui_lang_nguon) !== "tu_dong";
        if (I && !I.daChon()) {
          if (srvChon && langs0.some(l => l.ma === srv)) {
            if (srv !== I.lang()) await I.setLang(srv);
          } else if (!srv && uiLangChoices(s).some(l => l.ma === I.lang())) {
            // A dashboard-only language (German since 0.99.0) is stored on the server as English,
            // see uiLangForServer. Saving nothing there left `ui_lang` empty, so Telegram, background
            // work, the voice and the default brain fell back to Vietnamese for a German reader.
            saveSetting("locale", { ui_lang: uiLangForServer(I.lang(), s), tu_dong: true });
          }
        }
      } catch (e) { /* lỗi thì giữ ngôn ngữ đang hiện, không chặn phần còn lại */ }
      // Ô đổi ngôn ngữ giao diện dưới đáy rail. Danh sách từ sổ đăng ký phía server
      // (s.lang_list) - cùng nguồn với trang Cài đặt, không khai lại ở client. Chỉ hiện khi
      // có từ 2 ngôn ngữ: một ngôn ngữ thì ô chọn là đồ trang trí.
      try {
        const wrap = document.getElementById("railLangWrap");
        const sel = document.getElementById("railLang");
        const langs = uiLangChoices(s);
        if (wrap && sel && langs.length > 1) {
          const cur = (window.JavisI18n && JavisI18n.lang()) || "vi";
          sel.innerHTML = langs.map(l =>
            `<option value="${esc(l.ma)}"${l.ma === cur ? " selected" : ""}>${esc(l.ten)}</option>`).join("");
          sel.onchange = async () => {
            // Đổi NGAY trên máy này trước rồi mới lưu lên server - ngôn ngữ giao diện là lựa
            // chọn theo thiết bị, trải nghiệm không được chờ mạng (giống ô ở trang Cài đặt).
            try { await JavisI18n.setLang(sel.value); } catch (e) { /* noop */ }
            saveSetting("locale", { ui_lang: uiLangForServer(sel.value, s) });
          };
          wrap.hidden = false;
        }
      } catch (e) { /* thiếu ô thì rail vẫn sống */ }
      graphEnabled = !window.JavisMember && !(s.dashboard && s.dashboard.graph_enabled === false);
      recomputeGraph();
      // Deep link the tab was opened with (#open=, #cs=, #p=): see runDeepLink above.
      runDeepLink();
    });
  }

  if (window.Alpine && Alpine.version) boot();           // Alpine đã sẵn (hiếm)
  else document.addEventListener("alpine:initialized", boot);
})();
