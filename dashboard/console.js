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
    resources: "gauge",
    channels: "send",
    // 2026-12-14 (owner): the page is named Apps, so it wears the app grid, not the plug.
    mcp: "layout-grid",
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
  };
  // Cỡ icon rail do CSS lo (.rail-ico svg { width: 19px }), độ ưu tiên chọn tử
  // cao hơn .ic nên không cần truyền cỡ ở đây.
  const ICON = Object.fromEntries(
    Object.entries(VIEW_ICON).map(([id, name]) => [id, ic(name)])
  );

  // Icon cho TẦNG 1 (nhãn nhóm) - chỉ dùng ở header nhóm rail. Khoá theo `id` nhóm trong
  // RAIL_GROUPS, không theo tên nhóm: tên là chữ hiện ra, đã nằm ở từ điển (nav.group.*).
  const GICON_NAME = {
    bo_nao: "brain",
    nang_luc: "lightbulb",
    viec: "clipboard-check",
    ket_noi: "link",
    he_thong: "sliders-horizontal",
  };
  const GICON = Object.fromEntries(Object.entries(GICON_NAME).map(([id, name]) => [id, ic(name)]));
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
    "terminal", "coding", "browser", "tasks", "webhooks", "learn", "models", "resources", "channels", "mcp", "plugins",
    "packs", "logs", "account", "usage", "logins", "pet", "share",
  ].map(id => ({ id, icon: ICON[id], get label() { return t(`page.${id}.label`); } }));

  // ---- Gom rail thành nhóm theo chức năng (dễ tìm hơn danh sách phẳng 18 mục) ----
  // Nhóm cuối (foot:true) được ghim xuống ĐÁY rail; các nhóm còn lại cuộn ở giữa.
  // Thứ tự & thành viên đổi ở đây; RAIL_ITEMS vẫn là nguồn icon/label + tra cứu cho go().
  const RAIL_GROUPS = [
    // Voice commands use stable group ids. Keep Work first and System pinned at the bottom.
    { id: "viec", get label() { return t("nav.group.viec"); },        icon: GICON.viec,        ids: ["tasks", "workspace", "teams", "conversations"] },
    { id: "bo_nao", get label() { return t("nav.group.bo_nao"); },      icon: GICON.bo_nao,      ids: ["home", "files", "learn", "share"] },
    // 0.347.0: the "Code" group is gone (owner, 27/10/2026): every chat now works in a folder and
    // can code, so a separate Coding area is redundant. Terminal lives here; Coding stays a real
    // page (old links, voice commands) but is hidden from the rail, see RAIL_AN.
    { id: "nang_luc", get label() { return t("nav.group.nang_luc"); },    icon: GICON.nang_luc,    ids: ["skills", "plugins", "terminal", "browser"] },
    { id: "ket_noi", get label() { return t("nav.group.ket_noi"); },     icon: GICON.ket_noi,     ids: ["mcp", "packs", "channels", "logins", "webhooks"] },
    { id: "he_thong", get label() { return t("nav.group.he_thong"); },    icon: GICON.he_thong,    ids: ["models", "resources", "settings", "account"], foot: true },
  ];
  // 2026-12-14 (owner): one group open at a time. Opening a group folds the others, so the menu never grows longer than
  // the window. The saved value is the id of the open group ("" when the owner folded them all); the key is new because
  // the value of the day before (one true/false per group) means something else.
  const RAIL_OPEN_KEY = "javis_rail_open_one";
  const RAIL_OPEN_DEFAULT = "viec";
  function railOpenSaved() {
    try {
      const v = localStorage.getItem(RAIL_OPEN_KEY);
      if (v === null) return RAIL_OPEN_DEFAULT;
      return RAIL_GROUPS.some(g => g.id === v) ? v : "";
    } catch (e) { return RAIL_OPEN_DEFAULT; }
  }
  const railGroupByLabel = (label) => RAIL_GROUPS.find(g => g.label === label);
  const RAIL_BY_ID = Object.fromEntries(RAIL_ITEMS.map(i => [i.id, i]));
  // 2026-12-20: own profile picture as the Account icon.
  Object.defineProperty(RAIL_BY_ID.account, "icon", { get() {
    const u = typeof window !== "undefined" && window.JavisAccount ? window.JavisAccount.avatar() : "";
    return u ? '<img class="rail-av" src="' + esc(u) + '" alt="">' : ICON.account;
  } });
  // Rows that stand ALONE at the very top of the rail, outside every group: no header, never folded, always on screen.
  // 2026-11-05 (owner): "phần trò chuyện tách luôn ra làm mục đầu tiên". Not a group, so voice commands that open a
  // group (ui_targets.GROUPS) never see it; opening the page itself works as before.
  const RAIL_TOP = ["chat"];

  // Hidden pages keep their ids, icons and labels for voice commands, old links and settings tabs.
  const RAIL_AN = new Set(["chatbots", "usage", "pet", "logs", "coding"]);
  // E2 (2026-12-17): the plugins' items (one per plugin, in one of the five groups), from GET /ui/plugin-menu through
  // rail-layout.js. Each opens the plugin's own page inside the Javis frame (renderPluginPage). None: the menu is as
  // it always was.
  let _railPlugins = [];
  const _pluginRailItems = {};
  function railItem(id) {
    if (RAIL_BY_ID[id]) return RAIL_BY_ID[id];
    const p = _railPlugins.find(x => x.id === id);
    if (!p) return null;
    if (!_pluginRailItems[id] || _pluginRailItems[id].src !== p) {
      _pluginRailItems[id] = {
        id, src: p, plugin: true, path: p.path, icon: ic(p.icon),
        get label() {
          const k = this.src.labelKey;
          const s = k ? t(k) : "";
          return s && s !== k ? s : this.src.label;
        },
      };
    }
    return _pluginRailItems[id];
  }
  // D7 (2026-12-17): an account that is not the owner keeps its own order inside each group (GET /me/prefs,
  // `menu_order`). The owner keeps the app's order: null here.
  let _menuOrder = null;
  // Member dashboard (2026-12-17): an account that is not the owner sees and opens only the pages it can use
  // (rail-layout.js MEMBER_PAGES, plugin items). Known at once from the page (account-mode.js), so the owner's menu is
  // never drawn first for them. The owner: every page, exactly as before.
  const isMember = () => !!(typeof window !== "undefined" && window.JavisAccount && window.JavisAccount.member());
  function pageOpen(id) {
    if (!isMember()) return true;
    const L = window.JavisRailLayout;
    return L ? L.memberPage(id) : id === "chat" || id === "account";
  }
  function railGroupIds(useOrder = true) {
    const L = typeof window !== "undefined" ? window.JavisRailLayout : null;
    if (!L) return RAIL_GROUPS.map(g => ({ id: g.id, ids: (g.ids || []).filter(pageOpen) }));
    const base = L.groupIds(RAIL_GROUPS, _railPlugins);
    const out = useOrder && _menuOrder ? L.applyOrder(base, _menuOrder) : base;
    return isMember() ? L.memberGroups(out) : out;
  }
  function _railTick() { try { const s = Alpine.store("nav"); s.i18nTick++; } catch (e) {} }
  async function loadMenuOrder() {
    const who = window.JavisAccount ? await window.JavisAccount.ready : null;
    if (!who || !who.member) return;
    let me = null;
    try {
      const r = await fetch("/me/prefs", { credentials: "same-origin" });
      me = r.ok ? await r.json() : null;
      const order = ((me || {}).prefs || {}).menu_order;
      _menuOrder = Array.isArray(order) && order.length ? order : null;
    } catch (e) { return; }
    _railTick();
    memberLang(me);
  }
  // A member's language (2026-12-17): its account's `ui_lang`, saved there by the rail box. I.init, not setLang, which
  // writes the browser's shared key (the owner's on a shared device).
  function memberLang(me) {
    const I = window.JavisI18n, langs = (me && me.ui_langs) || [];
    const mine = String(((me || {}).prefs || {}).ui_lang || (me || {}).default_language || "");
    if (I && mine && langs.some(l => l.ma === mine) && mine !== I.lang()) I.init(mine);
    const wrap = document.getElementById("railLangWrap"), sel = document.getElementById("railLang");
    if (!wrap || !sel || langs.length < 2) return;
    const cur = mine || (I && I.lang()) || "vi";
    sel.innerHTML = langs.map(l => `<option value="${esc(l.ma)}"${l.ma === cur ? " selected" : ""}>${esc(l.ten)}</option>`).join("");
    sel.onchange = async () => {
      const pick = sel.value;
      try { if (I) await I.init(pick); } catch (e) { /* noop */ }
      // As picked: /me/prefs checks the same list, only the dashboard reads it (no uiLangForServer).
      fetch("/me/prefs", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ui_lang: pick }) }).catch(() => {});
    };
    wrap.hidden = false;
  }
  // The box that orders the menu (reorder-dialog.js with groups), opened from the account's Account page. Rows move
  // inside their group, Chat stays first, the groups keep their order; "Back to the default order" and Save.
  function openMenuOrder() {
    const R = window.JavisReorder, L = window.JavisRailLayout;
    if (!R || !L) return;
    const toBox = (gs) => gs.map(g => {
      const def = RAIL_GROUPS.find(x => x.id === g.id) || {};
      const items = g.ids.filter(id => !RAIL_AN.has(id)).map(railItem).filter(Boolean)
        .map(it => ({ id: it.id, label: it.label, icon: it.plugin ? it.src.icon : (VIEW_ICON[it.id] || "") }));
      return { id: g.id, label: def.label || g.id, icon: GICON_NAME[g.id] || "", items };
    }).filter(g => g.items.length);
    const info = "<ul><li>" + esc(t("menu_order.tip_1")) + "</li><li>" + esc(t("menu_order.tip_2")) + "</li><li>" +
      esc(t("menu_order.tip_3")) + "</li></ul>";
    R.open({
      title: t("menu_order.title"), info,
      groups: toBox(railGroupIds()), defaults: toBox(railGroupIds(false)),
      fixed: RAIL_TOP.map(id => ({ label: t(`page.${id}.label`), icon: VIEW_ICON[id] || "" })),
      fixedLabel: t("menu_order.always_first"),
      save: async (ids, groups) => {
        const mine = groups.map(g => ({ id: g.id, ids: g.items.map(x => x.id) }));
        // Both sides without hidden pages, so the default order still saves as null.
        const shown = railGroupIds(false).map(g => ({ id: g.id, ids: g.ids.filter(id => !RAIL_AN.has(id)) }));
        const order = L.orderToSave(mine, shown);
        try {
          const r = await fetch("/me/prefs", { method: "POST", credentials: "same-origin",
            headers: { "Content-Type": "application/json" }, body: JSON.stringify({ menu_order: order.length ? order : null }) });
          const d = await r.json().catch(() => ({}));
          if (!r.ok || !d.ok) return d.error || t("reorder.save_err");
        } catch (e) { return t("reorder.save_err"); }
        _menuOrder = order.length ? order : null;
        _railTick();
        toast(t("menu_order.saved"));
        return "";
      },
    });
  }
  // C6 (2026-12-20): a member that holds the customer inbox of at least one channel account gets the Chatbot page
  // (member-inbox.js). One small read at start; nothing changes for an account without one, nor for the owner.
  async function loadMemberInbox() {
    const who = window.JavisAccount ? await window.JavisAccount.ready : null;
    const L = window.JavisRailLayout;
    if (!who || !who.member || !L || !L.setMemberExtra) return;
    let d = null;
    try {
      const r = await fetch("/me/customer-inbox?limit=1", { credentials: "same-origin" });
      d = r.ok ? await r.json() : null;
    } catch (e) { return; }
    L.setMemberExtra(L.memberInboxPages(d));
    _railTick();
  }
  async function loadPluginMenu() {
    const L = window.JavisRailLayout;
    if (!L) return;
    let raw = [];
    try {
      const r = await fetch("/ui/plugin-menu", { credentials: "same-origin" });
      raw = r.ok ? ((await r.json()) || {}).items : [];
    } catch (e) { return; }
    _railPlugins = L.pluginItems(raw);
    _railPlugins.forEach(p => { try { if (window.JavisI18n && JavisI18n.addStrings) JavisI18n.addStrings(p.strings); } catch (e) {} });
    try { const s = Alpine.store("nav"); s.i18nTick++; } catch (e) {}
  }
  // Trả về [{label, foot, items:[...]}], bỏ id không tồn tại. Mục nào chưa xếp nhóm → dồn vào "Khác".
  function railGroups() {
    const seen = new Set(RAIL_TOP);
    const top = RAIL_TOP.filter(pageOpen).map(id => RAIL_BY_ID[id]).filter(Boolean);
    const idsOf = Object.fromEntries(railGroupIds().map(g => [g.id, g.ids]));
    const groups = RAIL_GROUPS.map(g => {
      const items = (idsOf[g.id] || g.ids || [])
        .map(id => { seen.add(id); return RAIL_AN.has(id) ? null : railItem(id); })
        .filter(Boolean);
      return { label: g.label, icon: g.icon || "", foot: !!g.foot, items };
    }).filter(g => g.items.length);
    // Mục chưa xếp nhóm cũng phải đi qua RAIL_AN. Thiếu chỗ này là một lỗi thật, sống từ
    // 0.61.0 tới 0.62.4: `chatbots` nằm trong RAIL_AN nhưng KHÔNG nằm trong `ids` của nhóm
    // nào, nên `seen` không bao giờ chứa nó, nên nó rơi vào nhánh "dồn vào nhóm cuối" và
    // hiện ra ở cuối nhóm Hệ thống - đúng chỗ chẳng ai ngờ (chủ repo thấy 21/09). Chú thích
    // của RAIL_AN thì vẫn khẳng định nó đã bị ẩn.
    const rest = RAIL_ITEMS.filter(i => !seen.has(i.id) && !RAIL_AN.has(i.id)).filter(i => pageOpen(i.id));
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
    const p = _railPlugins.find(x => x.id === id);
    const g = RAIL_GROUPS.find(gr => (p ? gr.id === p.group : (gr.ids || []).includes(id)));
    return g ? g.label : (RAIL_GROUPS.find(gr => gr.id === "bo_nao") || RAIL_GROUPS[0] || {}).label || "";
  }

  // icon lấy từ VIEW_ICON ở đầu file - đừng khai icon riêng ở đây, hai bảng
  // lệch nhau là lỗi đã xảy ra một lần rồi.
  // Tiêu đề + phụ đề của mỗi trang, lấy từ TỪ ĐIỂN. Dùng getter chứ không đọc `t()` một lần
  // lúc nạp: từ điển về bất đồng bộ, và đọc sớm thì mọi nhãn đóng băng ở giá trị lúc chưa có.
  //
  // `page.<id>.title` cho phép tiêu đề trang KHÁC nhãn trên rail khi cần (rail chật nên
  // "Việc", trang rộng nên "Việc (Kanban)"); thiếu key đó thì tự rơi về `page.<id>.label`.
  const VIEW_META = Object.fromEntries(["home", "chat", "settings", "workspace", "teams", "skills", "files", "terminal", "coding", "browser", "tasks", "webhooks", "chatbots", "conversations", "learn", "models", "resources", "channels", "mcp", "plugins", "packs", "logs", "account", "usage", "pet", "share", "logins"].map(id => [id, {
    icon: VIEW_ICON[id],
    get label() {
      const rieng = t(`page.${id}.title`);
      return rieng === `page.${id}.title` ? t(`page.${id}.label`) : rieng;
    },
  }]));

  // E2 (2026-12-17): a plugin's page, opened from its menu item, inside the Javis frame (top bar, bell and menu stay).
  // The page is the plugin's own, same origin, so it reads the dashboard's theme and font itself (javis.gate 2.2.2
  // shows how); a theme change here is passed on to it at once. The page draws no title: the menu item is lit.
  function renderPluginPage(el, id) {
    const item = railItem(id);
    el.classList.add("cview-flush");
    _pageLeave = () => { el.classList.remove("cview-flush"); };
    if (!item) {
      el.innerHTML = '<div class="plugin-gone">' + esc(window.t("rail.plugin_gone")) + "</div>";
      return;
    }
    el.innerHTML = '<iframe class="plugin-frame" src="' + esc(item.path) + '" title="' + esc(item.label) + '"></iframe>';
    const frame = el.querySelector("iframe");
    const passTheme = () => {
      try {
        const doc = frame.contentDocument;
        if (doc && doc.documentElement) {
          doc.documentElement.setAttribute("data-theme",
            document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark");
        }
      } catch (e) {}
    };
    // A page that forbids being framed (X-Frame-Options: DENY, like the Javis Gate sign-in pages) loads as an error
    // the dashboard cannot read: say so and offer the page in a tab of its own, never a blank area.
    frame.addEventListener("load", () => {
      let own = false;
      try { own = !!(frame.contentDocument && frame.contentDocument.location.pathname.indexOf("/ext/") === 0); } catch (e) {}
      if (own || el.querySelector(".plugin-gone")) return;
      el.insertAdjacentHTML("afterbegin", '<div class="plugin-gone">' + esc(window.t("rail.plugin_no_frame")) +
        ' <a href="' + esc(item.path) + '" target="_blank" rel="noopener">' + esc(window.t("rail.plugin_open_tab")) + "</a></div>");
    });
    window.addEventListener("javis-theme-change", passTheme);
    _pageLeave = () => { window.removeEventListener("javis-theme-change", passTheme); el.classList.remove("cview-flush"); };
  }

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
    // A member cannot open that page (it shows the "only the owner" line), or opens its own inbox (C6), which has no
    // deep link: no wait for a module that never loads.
    if (!pageOpen("conversations") || isMember()) return false;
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
    if (!pageOpen("tasks")) return false;   // a member: the "only the owner" line, no wait and no "link missing" toast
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
  // The pseudo page a member lands on for a page only the owner can use (navigateTo, renderPage).
  const OWNER_ONLY_PAGE = "owner-only";
  function renderOwnerOnly(el) {
    // data-i18n: on a cold load this can draw before the dictionary is in; applyDom fills the words in then.
    el.innerHTML = '<div class="owner-only"><p data-i18n="rail.owner_only">' + esc(window.t("rail.owner_only")) + '</p>' +
      '<button type="button" class="owner-only-back">' + ic("message-circle") + ' <span data-i18n="rail.back_to_chat">' +
      esc(window.t("rail.back_to_chat")) + "</span></button></div>";
    const b = el.querySelector(".owner-only-back");
    if (b) b.onclick = () => Alpine.store("nav").go("chat");
  }
  function khoiPhucTrang() {
    let id = isMember() ? "chat" : "home";
    try {
      const saved = localStorage.getItem(TRANG_CUOI_KEY);
      const resolved = TRANG_GOP[saved] || saved;
      // A member's saved page that it cannot open (an owner's "workspace" on a shared browser) lands on Chat.
      if ((resolved === "chat" || resolved === "workspace") && pageOpen(resolved)) id = resolved;
    } catch (e) {}
    const store = Alpine.store("nav");
    // The menu shows where the owner lands. Chat stands alone, so it keeps the group that was open last.
    const landGroup = groupLabelOf(id); if (landGroup) store.openGroup = landGroup;
    navigateTo(id);
  }
  // Local diagnostic ring: time to the first frame after a page renderer returns.
  // This is not INP. Async panels may still update. Never store URLs, account or brain names.
  const navigationSamples = [];
  window.JavisPagePerformance = { samples: () => navigationSamples.map(x => ({ ...x })) };
  // Reuse the viewport together with the fetch cache, without retaining handlers or forms.
  const viewports = new Map();
  function saveViewport(id, view) {
    if (!view || !["mcp", "share", "learn", "models", "plugins", "skills"].includes(id)) return;
    viewports.delete(id);
    if (view.scrollTop > 0) viewports.set(id, view.scrollTop);
    if (viewports.size > 4) viewports.delete(viewports.keys().next().value);
  }
  function restoreViewport(id, view) {
    if (view && viewports.has(id) && !view.scrollTop) view.scrollTop = viewports.get(id);
  }
  function trackNavigation(id, start, rendered) {
    if (!Object.prototype.hasOwnProperty.call(RAIL_BY_ID, id) || document.hidden) return;
    const gen = _renderGen;
    Promise.resolve(rendered).then(() => requestAnimationFrame(() => {
      if (gen !== _renderGen || document.hidden || Alpine.store("nav").active !== id) return;
      if (!_pageTouched) restoreViewport(id, body());
      navigationSamples.push({ page: id, ms: Math.round(performance.now() - start) });
      if (navigationSamples.length > 80) navigationSamples.shift();
    })).catch(() => {});
  }
  function navigateTo(id) {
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
    // A page a member cannot use (a link, a voice command, an old bookmark): the "only the owner" line in its place.
    if (!pageOpen(id)) { id = OWNER_ONLY_PAGE; tab = null; }
    if (store.active === id && (!tab || store.settingsTab === tab)) return;
    // A page holding unsaved edits (the mascot menu card) asks first: OK drops them, Cancel stays on the page.
    if (window.JavisLeaveGuard && !window.JavisLeaveGuard.ok()) return;
    const start = window.performance?.now();
    const swap = () => {
      const leave = _pageLeave; _pageLeave = null;
      if (start != null) saveViewport(store.active, body());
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
      if (id !== "home") {
        const rendered = renderPage(id);
        if (start != null) trackNavigation(id, start, rendered);
      }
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
      toast(window.t("cs.note_mobile_off"));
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
    workspace: ["congviec"], teams: ["congviec", "teams"], packs: ["packs"], plugins: ["packs"], mcp: ["packs", "apps"],
    conversations: ["hoithoai"], chatbots: ["hoithoai"], usage: ["usage", "settings"], webhooks: ["webhooks"],
    tasks: ["nhiemvu"],
    // 2026-11-23: studio.js and workspace.js load with "congviec", so every page in STUDIO_PAGES waits for it too.
    skills: ["congviec"],
    browser: ["browser"],
    // 2026-12-13: three more files that only their own page draws left the start-up code: login-vault.js (Cookies),
    // code-term.js (Terminal) and backup-link.js (the sync box of the Self-learning page). mcp-form-parse.js joined
    // "packs", which the Apps page already waits for.
    logins: ["logins"], terminal: ["terminal"], learn: ["learn"],
    // 2026-12-13: the Settings page, the Mascot page and the Usage and Updates pages are drawn by console-settings.js.
    settings: ["settings"], pet: ["settings"], logs: ["settings"],
    // 2026-12-14: the Models page is drawn by console-models.js, which joined the group its two helper files (the
    // provider presets and the CLI updates) were already in; the Apps page (mcp, above) by console-apps.js.
    models: ["models"],
    resources: ["resources"],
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
  const REDRAW_PAGES = new Set(["learn", "skills", "plugins", "mcp", "packs", "channels", "logins", "models", "resources", "settings",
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
    // A direct Files redraw skips navigateTo. Return the borrowed editor before detaching its host.
    if (id === "files") {
      if (document.getElementById("fmEdit")) _fmRoiTrang();
    }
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
    // C6: a member's Chatbot page is its customer inbox, a small module of its own (not the owner's page code).
    const nhomCan = id === "conversations" && isMember() ? ["memberinbox"] : NHOM_TRANG[id];
    if (nhomCan && window.JavisNapCham) {
      const gen = _renderGen;
      // 2026-11-09: the page's code is still on its way: the shared "Loading..." look, not the placeholder that read
      // "<page> - in development".
      el.innerHTML = `<div class="pg-loading pg-page">${esc(window.t("common.loading"))}</div>`;
      if (window.JavisNapCham.remember && !isMember()) window.JavisNapCham.remember(nhomCan);
      await window.JavisNapCham.cho(nhomCan);
      if (gen !== _renderGen) return;
      el.innerHTML = "";
      if (id === "conversations" && _tabHoiThoaiCho) {
        try { if (window.JavisConversations && window.JavisConversations.chonTab) window.JavisConversations.chonTab(_tabHoiThoaiCho, true); } catch (e) {}
      }
      _tabHoiThoaiCho = "";
    }
    if (id === OWNER_ONLY_PAGE || !pageOpen(id)) return renderOwnerOnly(el);
    if (id === "conversations" && isMember()) return renderMemberInbox(el);
    if (id === "chat")     return renderChat(el);
    if (String(id).indexOf("ext:") === 0) return renderPluginPage(el, id);
    if (id === "resources") {
      if (!window.JavisResources) {
        el.innerHTML = placeholder(id, window.t("res.error"));
        return;
      }
      _pageLeave = window.JavisResources.mount(el);
      return;
    }
    if (id === "workspace") return renderWorkspace(el);
    if (STUDIO_PAGES.includes(id)) return renderStudioPage(el, id);
    // 2026-12-13: these four pages are drawn by console-settings.js (lazy group "settings", awaited above).
    const CS = window.JavisConsoleSettings;
    if (id === "settings" || id === "pet" || id === "logs" || id === "usage") {
      if (!CS) { el.innerHTML = placeholder(id, window.t("cs.mod_not_ready", { ten: "console-settings.js" })); return; }
      if (id === "settings") return CS.renderSettingsPage(el);
      if (id === "pet") return CS.renderPetPage(el);
      if (id === "logs") return CS.renderLogs(el);
      return CS.renderUsage(el);
    }
    if (id === "share") return renderSharePage(el);
    // 2026-12-14: the Models page is drawn by console-models.js and the Apps page by console-apps.js (lazy groups
    // "models" and "apps", awaited above).
    if (id === "models" || id === "mcp") {
      const P = id === "models" ? window.JavisConsoleModels : window.JavisConsoleApps;
      if (!P) { el.innerHTML = placeholder(id, window.t("cs.mod_not_ready", { ten: id === "models" ? "console-models.js" : "console-apps.js" })); return; }
      return id === "models" ? P.renderModels(el) : P.renderConnect(el);
    }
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
    // Trang Ứng dụng gán lại `onclick` cho MỌI `.cat-chip` trong trang để lọc danh mục dịch vụ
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
  function renderMemberInbox(el) {
    const M = window.JavisMemberInbox;
    if (M && M.render) { try { M.render(el); } catch (e) { el.innerHTML = placeholder("conversations", window.t("cs.err_load") + e.message); } }
    else el.innerHTML = placeholder("conversations", window.t("cs.mod_not_ready", { ten: "member-inbox.js" }));
  }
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

  // The Usage and Updates pages live in console-settings.js (lazy group "settings", 2026-12-13).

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
  // Download a WHOLE folder as a .zip. The measuring first (/files/zip?probe=1), the note while the server zips and the
  // wait for the download to start live in folder-download.js (lazy group "folderdl", 2026-12-14).
  const _dlFolder = (rel, name) => _goiNhom("folderdl", () => window.JavisFolderDownload.start({ url: _dlZipUrl(rel), name, go: _dlGo }));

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
    .fm-uplabel{cursor:pointer}
    .fm-list{display:flex;flex-direction:column;border:1px solid var(--hairline);border-radius:10px;overflow:hidden}
    .fm-row{display:flex;align-items:center;gap:10px;padding:9px 12px;border-bottom:1px solid var(--surface-2);cursor:default}
    .fm-row:last-child{border-bottom:none} .fm-row:hover{background:rgba(120,180,255,.06)}
    .fm-ico{flex:none} .fm-name{flex:1;color:var(--text);font-size:15px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .fm-row.is-dir .fm-ico,.fm-row.is-dir .fm-name{cursor:pointer}
    .fm-row.fm-target{box-shadow:inset 3px 0 0 var(--link-ink);background:rgba(120,180,255,.10);animation:fmFlash 1.7s ease}
    @keyframes fmFlash{0%,45%{background:rgba(120,180,255,.42)}100%{background:rgba(120,180,255,.10)}}
    .fm-size{color:var(--text3);font-size:13px;min-width:60px;text-align:right}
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
  let disposeFileList = null;
  function _fmRoiTrang() {
    if (disposeFileList) disposeFileList();
    disposeFileList = null;
    _neHideLocationSide();
    document.body.classList.remove("on-files");
    _fmSauKhiDong = null;
    _returnNoteEditor();
  }

  // Large folders share the page scrollbar. Fixed row slots retain the scroll range even
  // when the visible nodes change. Keep overlapping rows (and their buttons) in place.
  function folderWindow(view, list, items, build) {
    const top = document.createElement("div"), bottom = document.createElement("div");
    const rows = new Map();
    let frame = 0, first = -1, last = -1, height = 0, target = -1;
    list.classList.add("fm-window");
    list.replaceChildren(top, bottom);
    function draw(at) {
      frame = 0;
      if (!list.isConnected || !view.clientHeight) return;
      const size = parseFloat(getComputedStyle(list).getPropertyValue("--fm-slot")) || 52;
      const offset = view.getBoundingClientRect().top - list.getBoundingClientRect().top;
      const start = Math.floor(offset / size);
      const visible = Math.ceil(view.clientHeight / size) + 1;
      const anchor = at == null ? start : at - Math.floor(visible / 2);
      const lo = Math.max(0, Math.min(items.length - visible, anchor) - 8);
      const hi = Math.min(items.length, Math.max(0, anchor) + visible + 8);
      if (lo === first && hi === last && height === size) return;
      first = lo; last = hi; height = size;
      top.style.height = lo * size + "px";
      bottom.style.height = (items.length - hi) * size + "px";
      rows.forEach((node, i) => {
        if (i < lo || i >= hi) { node.remove(); rows.delete(i); }
      });
      let next = bottom;
      for (let i = hi - 1; i >= lo; i--) {
        if (!rows.has(i)) {
          const node = build(items[i]);
          if (i === target) node.classList.add("fm-target");
          list.insertBefore(node, next);
          rows.set(i, node);
        }
        next = rows.get(i);
      }
    }
    function schedule() { if (!frame) frame = requestAnimationFrame(() => draw()); }
    view.addEventListener("scroll", schedule, { passive: true });
    const resize = window.ResizeObserver && new ResizeObserver(schedule);
    if (resize) resize.observe(view);
    draw();
    return {
      reveal(name) {
        target = items.findIndex(item => item.name === name);
        if (target >= 0) draw(target);
      },
      stop() {
        if (frame) cancelAnimationFrame(frame);
        if (resize) resize.disconnect();
        view.removeEventListener("scroll", schedule);
        list.classList.remove("fm-window");
      }
    };
  }

  async function renderFiles(el) {
    _injectExtraCss();
    let cur = "";
    document.body.classList.add("on-files");
    let folder = null;
    function stopFolder() {
      if (folder) folder.stop();
      folder = null;
    }
    let searchMode = "name", searchTimer = null, searchSeq = 0;
    disposeFileList = () => { stopFolder(); clearTimeout(searchTimer); searchSeq++; };
    _pageLeave = _fmRoiTrang;
    const more = `<button class="s-btn-ghost fm-more" aria-label="${window.t("cs.vt_more")}">⋯</button>`;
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
          <span class="fm-grp">
          <button class="s-btn-ghost" id="fmNewDir">+ ${window.t("cs.fm_new_dir")}</button>
          <button class="s-btn-ghost" id="fmNewFile">+ File</button>
          <label class="s-btn-ghost fm-uplabel">⤒ ${window.t("cs.fm_upload")}<input type="file" id="fmUpload" hidden multiple></label>
          </span><button class="s-btn-ghost fm-more" aria-label="${window.t("ws.new_item")}">+</button>
          <span class="fm-grp">
          <button class="s-btn-ghost" id="fmHome" title="${window.t("cs.fm_home_title")}">${ic("house")} Brain</button>
          <button class="s-btn-ghost" id="fmZipCur" title="${window.t("cs.fm_zip_title")}">⤓ ${window.t("cs.fm_zip_btn")}</button>
          <button class="s-btn-ghost" id="fmRefresh">↻<i> ${window.t("store.refresh")}</i></button>
          </span>${more}
        </div>
      </div>
      <div id="fmFix"></div>
      <div id="fmMiss"></div>
      <div id="fmList" class="fm-list"><div class="pg-loading">${esc(window.t("common.loading"))}</div></div>
      </div>
      <div class="fm-edit" id="fmEdit"></div>
    </div>`;
    const listEl = el.querySelector("#fmList"), crumbEl = el.querySelector("#fmCrumb");
    // 2026-12-14, phone: a row's buttons, and each toolbar group, are hidden (console.css) and open as one menu from
    // the "more" button right after them, so a file's name has the row and the toolbar is one line.
    const FM_ICON = { fmNewDir: "folder-plus", fmNewFile: "file-text", fmHome: "house", fmZipCur: "download", fmRefresh: "refresh-cw",
      edit: "square-pen", view: "eye", open: "external-link", ren: "pencil", dl: "download", zip: "download", del: "trash-2", loc: "folder-open" };
    el.firstChild.onclick = (e) => {
      const b = e.target.closest(".fm-more");
      if (b) _vtMenu(b, [...b.previousElementSibling.querySelectorAll("button,label")].map(x => ({
        icon: FM_ICON[x.id || x.dataset.act] || "file-up", label: x.textContent.replace(/^[^\p{L}]+/u, "").trim(),
        danger: x.classList.contains("danger"), run: () => x.click() })));
    };
    const searchInput = el.querySelector("#fmSearch"), searchClear = el.querySelector("#fmSearchClear");
    const searchMeta = el.querySelector("#fmSearchMeta"), missEl = el.querySelector("#fmMiss");
    const fixEl = el.querySelector("#fmFix");
    const TEXT_EDIT_EXTS = VT_TEXT_EXTS;   // một danh sách duy nhất với trình sửa - hai bản sao là hai luật lệch nhau
    const IMG_EXTS = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico"];   // .svg = sửa text
    // URL tĩnh phục vụ file inline (ảnh hiện, pdf mở tab). dl=1 → ép tải về.
    const rawUrl = (rel, dl) => `/files/raw?brain=${encodeURIComponent(fbrain())}&path=${encodeURIComponent(rel)}${dl ? "&dl=1" : ""}`;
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
      const seq = searchSeq;
      stopFolder();
      missEl.innerHTML = "";
      listEl.innerHTML = `<div class="pg-loading">${esc(window.t("common.loading"))}</div>`;
      const qp = (path === undefined || path === null) ? "" : `&path=${encodeURIComponent(path)}`;
      let resp, d;
      try { resp = await fetch(`/files/list?brain=${encodeURIComponent(fbrain())}${qp}`); d = await resp.json().catch(() => ({})); }
      catch (e) {
        if (seq !== searchSeq || !el.isConnected) return null;
        listEl.innerHTML = `<div class="empty" style="padding:20px;color:var(--red)">${window.t("cs.fm_conn_err")} ${esc(e.message)}</div>`;
        return null;
      }
      if (seq !== searchSeq || !el.isConnected) return null;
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
      else if (items.length > 120) folder = folderWindow(el, listEl, items, row);
      else listEl.replaceChildren(...items.map(row));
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
      crumbEl.scrollLeft = 9e9;   // phone: one line, the folder you are in stays in view
      crumbEl.classList.toggle("cut", crumbEl.scrollLeft > 0);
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
      stopFolder();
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
      const viewable = IMG_EXTS.includes(target.ext) || target.ext === ".pdf" || VT_DOC_EXTS.includes(target.ext);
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
        <span class="fm-row-act"><button data-act="open">${window.t("cs.fm_open")}</button><button data-act="dl" title="${window.t("cs.fm_dl_title")}">⤓ ${window.t("cs.fm_dl")}</button><button data-act="loc">${window.t("cs.fm_loc")}</button></span>${more}`;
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
      const viewable = it.type === "file" && (IMG_EXTS.includes(it.ext) || it.ext === ".pdf" || VT_DOC_EXTS.includes(it.ext));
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
        <span class="fm-row-act">${acts}</span>${more}`;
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
    el.querySelector("#fmZipCur").onclick = () => _dlFolder(cur, cur.split("/").pop() || "brain");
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
      if (folder) folder.reveal(name);
      let hit = null;
      listEl.querySelectorAll(".fm-row").forEach(r => {
        r.classList.remove("fm-target");
        const nm = r.querySelector(".fm-name");
        if (nm && nm.textContent === name) hit = r;
      });
      if (!hit) return;
      hit.classList.add("fm-target");
      try { hit.scrollIntoView({ block: "center", behavior: folder ? "instant" : "smooth" }); } catch (e) {}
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
  // The left-column choice survives leaving the page and coming back. The Apps page sets it to "machine" when it
  // sends someone here because Playwright has no browser (warnMissingTool in console-apps.js).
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
        // Text files over the per-file cap (issue #2513) are named: a dump left in a brain is usually a mistake.
        const tm = r.text_skipped_sample || [];
        const tq = r.text_skipped
          ? `<div style="color:var(--text3);font-size:12.5px;margin-top:3px">${esc(window.t("cs.bk_text_skipped", { so: r.text_skipped, mb: r.text_max_mb || 50 }))}${tm.length ? ": " + esc(tm.slice(0, 3).join(", ")) + (r.text_skipped > 3 ? "..." : "") : ""}</div>` : "";
        const uw = (r.oversized_dropped || []).length
          ? `<div style="color:var(--text3);font-size:12.5px;margin-top:3px">${esc(window.t("cs.bk_unwedged", { so: r.oversized_dropped.length }))}</div>` : "";
        el.querySelector("#bkStatus").innerHTML = `<span style="color:var(--green)">${CHECK_ICON} ${esc(window.t("cs.bk_sync_done"))}${bits.length ? " - " + esc(bits.join(", ")) : " - " + esc(window.t("cs.bk_synced_same"))}.</span>${cf}${mq}${tq}${uw}`;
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
      // Dropped = restarting. C2: packs_conflict, the owner decides.
      const post = (b) => fetch("/update", { method: "POST", body: b && JSON.stringify(b) })
        .then((r) => r.json()).catch(() => ({ ok: true, _dropped: true }));
      let resp = await post();
      if (resp && resp.packs_conflict && confirm(resp.error + "\n\n" + window.t("cs.upd_packs_anyway"))) resp = await post({ accept_packs: true });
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

  // 2026-12-14: the Models page and the Apps page left this file for console-models.js and console-apps.js (lazy groups
  // "models" and "apps"), so opening the app no longer reads their code. What stays here is what other pages use too:
  // the permission labels and the connector icon that connect-accounts.js draws its rows with, postJson, and the shared
  // connection dialog, which backup-link.js, github-connect.js, messenger-connect.js and oauth-paste.js open from their
  // own pages.
  const PERM_META = {
    readonly: { key: "cs.cn_perm_readonly", color: "var(--link-ink)" },
    safe: { key: "cs.cn_perm_safe", color: "var(--warn-ink)" },
    full: { key: "cs.cn_perm_full", color: "var(--red)" },
  };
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
      // min() with 94vw: a plain inline max-width replaced the stylesheet's 94vw, so on a phone the box grew past the screen.
      + (pkm ? '"' : '" style="max-width:min(' + (maxw || 520) + 'px, 94vw)"') + '>'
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
  // Shared from the start, not only once the Apps page has been opened: the brain backup box on the
  // Self-learning page (backup-link.js) opens the GitHub sign-in and its repo picker in this same dialog.
  window.JavisConnModal = { open: connModal, head: mHead, close: closeConnModal };

  // ---- Trang Kênh Admin (0.85.0): mỗi kênh một tab ----
  // Admin channels: the OWNER talks to Javis from a chat app, with dashboard rights. Bots answering CUSTOMERS live on
  // the Chatbot page (the two were confused once). Every tab, one shape, fixing what tripped people before:
  //   - an On/Off SWITCH at the top acting at once (the old tick needed Save, next to a "Save & enable" button);
  //   - the status (coloured label + the next thing to do) right under the channel name;
  //   - two numbered steps, 1. Connect, 2. Who may use it; Save at the END, saying what it does.
  // One column, buttons last: a settings page must read on a phone.
  const ADMIN_CH = [
    { key: "telegram", set: "telegram", api: "/telegram", title: "Telegram",
      fields: [["token", true, "123456:ABC..."]], allowKey: "chat_id", queue: true },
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
      // An empty list admits nobody on every owner channel, Telegram too since 2026-12-15.
      const who = n ? tr("cs.ch_n_ids", { count: n }) : tr("cs.ch_zl_st_noallow");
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
    let cur = "";
    try { cur = localStorage.getItem(ACH_TAB_KEY) || ""; } catch (e) {}
    const state = {}, reads = {};
    const settings = freshSettings();
    for (const def of ADMIN_CH) {
      reads[def.key] = achFetch(def).then(data => {
        const status = state[def.key] = achState(def, data);
        const dot = el.querySelector(`#ach-tab-${def.key} .ach-dot`);
        if (dot) dot.className = "ach-dot st-" + status.state;
      });
    }
    const saved = ADMIN_CH.some(c => c.key === cur);
    const [s] = await Promise.all([settings, saved ? reads[cur] : Promise.all(Object.values(reads))]);
    if (!el.isConnected) return;
    if (!saved) {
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
            ${Icons.kenh(c.key, { size: "18px" })}<span>${esc(c.tab || c.title)}</span><i class="ach-dot st-${state[c.key]?.state || "pending"}" aria-hidden="true"></i></button>`).join("")}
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
      const draw = () => achPanel(panel, ADMIN_CH.find(c => c.key === key), s, state, el);
      if (state[key]) draw();
      else {
        panel.textContent = t("common.loading");
        reads[key].then(() => { if (cur === key && el.isConnected) draw(); });
      }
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
    el.innerHTML = `<div class="pg-loading pg-page">${esc(t("common.loading"))}</div>`;
    // D6 (2026-12-17): an account that is not the owner gets its own page (member-account.js, lazy group "account"):
    // its name, its linked Telegram and Zalo chats. The owner's page below is about the install.
    const who = window.JavisAccount ? await window.JavisAccount.ready : null;
    if (who && who.member) {
      const gen = _renderGen;
      if (window.JavisNapCham) await window.JavisNapCham.cho("account");
      if (gen !== _renderGen) return;
      if (window.JavisMemberAccount) {
        // D7: the row that opens the menu order.
        window.JavisMemberAccount.addRow({
          id: "menu-order", onClick: openMenuOrder,
          html: () => '<span class="ma-ico">' + ic("menu") + '</span><span class="ma-t">' + esc(t("menu_order.title")) +
            '</span><span class="ma-chev">' + ic("chevron-right") + "</span>",
        });
        return window.JavisMemberAccount.render(el);
      }
      el.innerHTML = placeholder("account", window.t("cs.mod_not_ready", { ten: "member-account.js" }));
      return;
    }
    const s = await freshSettings();
    const auth = s.auth || {};
    // 2026-11-09 (owner): Security has its own tab: account state, 2FA, devices signed in, sign-in history.
    let acTab = "account";
    try { if (localStorage.getItem(AC_TAB_KEY) === "security") acTab = "security"; } catch (e) {}
    el.innerHTML = `
      <div class="ach ac-page">
      <div class="ach-tabs tabs-top" role="tablist" aria-label="${esc(t("page.account.label"))}">
        <button type="button" role="tab" data-ac-tab="account" aria-controls="acPanelAccount" aria-selected="${acTab === "account"}" tabindex="${acTab === "account" ? 0 : -1}">${ic("user")}<span>${esc(t("sec.tab_account"))}</span></button>
        <button type="button" role="tab" data-ac-tab="security" aria-controls="acPanelSecurity" aria-selected="${acTab === "security"}" tabindex="${acTab === "security" ? 0 : -1}">${ic("shield")}<span>${esc(t("sec.tab_security"))}</span><i class="ach-dot" id="secTabDot" aria-hidden="true"></i></button>
      </div>
      <div id="acPanelAccount" role="tabpanel" ${acTab === "account" ? "" : "hidden"}>
      <div class="cview-section"><div class="ac-pp" id="acProfile"></div></div>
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
        if (key === "security") renderSecurity();
      };
    });
    renderSecurity();
    renderForgot(document.getElementById("acForgot"));
    // 2026-12-20: the owner's own profile picture.
    if (window.JavisNapCham) window.JavisNapCham.goi("account", () => window.JavisProfilePicture.render(
      document.getElementById("acProfile"), { name: auth.username || s.workspace_name || "", role: t("pp.role_owner"), fresh: true })).catch(() => {});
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
  // 2026-11-09 (owner): moved from the Account page to the Webhook & API page, tab Token API. A token is a door for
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
    const n = document.createElement("div"), words = String(text || "");
    n.id = "csToast";
    n.className = "mp-toast" + (isError ? " is-error" : "");
    n.setAttribute("role", isError ? "alert" : "status");
    if (isError) {
      // 2026-12-14 (owner: the solid red block was hard on the eye): an error is the same dark notice with a warning
      // mark, the sentence read from the left, and a button to close it.
      const part = (tag, cls, html) => { const e = document.createElement(tag); e.className = cls; if (html) e.innerHTML = html; return n.appendChild(e); };
      part("span", "mp-toast-ico", WARN_ICON);
      part("span", "mp-toast-text").textContent = words;
      const x = part("button", "mp-toast-x", X_ICON);
      x.type = "button";
      x.setAttribute("aria-label", window.t("common.close"));
      x.onclick = () => n.remove();
    } else n.textContent = words;
    // Just above the chat box, and centred on it, while it sits at the foot of the screen: the notice never covers what
    // is being typed.
    const box = document.getElementById("hudVoice"), r = box && box.getClientRects().length ? box.getBoundingClientRect() : null;
    if (r && r.top > window.innerHeight / 2 && r.bottom > window.innerHeight - 160) {
      n.style.bottom = Math.round(window.innerHeight - r.top + 10) + "px";
      n.style.left = Math.round(r.left + r.width / 2) + "px";
    }
    document.body.appendChild(n);
    // A plain notice that wraps is made as wide as its longest line: a wrapped box otherwise keeps its full width and
    // the centred words float in a bar far wider than they are.
    if (!isError && document.createRange) {
      const range = document.createRange();
      range.selectNodeContents(n);
      const lines = Array.from(range.getClientRects());
      if (lines.length > 1) n.style.width = Math.ceil(Math.max.apply(null, lines.map(q => q.width))) + 36 + "px";
    }
    // A sentence stays long enough to be read: 60 ms a character, 9 s at most.
    _toastTimer = setTimeout(() => n.remove(), Math.min(9000, Math.max(isError ? 5000 : 2500, words.length * 60)));
  }
  // 2026-12-14: files outside this one (sessions-ui.js, file-editor.js) called window.JavisToast, which nothing had ever
  // set, so their notices never showed. It is this toast.
  window.JavisToast = toast;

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

  // The Settings page (its cards and tabs) lives in console-settings.js (lazy group "settings", 2026-12-13).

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

  // The Mascot page and the Settings page itself live in console-settings.js (lazy group "settings", 2026-12-13).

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
        return _goiNhom("models", () => window.JavisConsoleModels.startOauthLogin(panel, complete));
      }
      message.id = "cliTokMsg";
      return _goiNhom("models", () => window.JavisConsoleModels.startClaudeToken(panel, panel, "signin", "", complete));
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
      opened: railOpenSaved(),   // id of the one open group, "" when every group is folded
      // "openGroup = label" (a page opened) reveals its group, which folds the others like a tap on its header does.
      get openGroup() { return ""; },
      set openGroup(label) { const g = railGroupByLabel(label); if (g && this.opened !== g.id) this.setOpen(g.id); },
      collapsed: (() => { try { return localStorage.getItem("javis_rail_collapsed") === "1"; } catch (e) { return false; } })(),
      collapseIcon: COLLAPSE_ICON,
      // Alpine không biết từ điển i18n đổi (nó là object thuần), nên phải có một biến
      // ĐẾM phản ứng để đá vào getter. Thiếu nó thì đổi ngôn ngữ xong rail vẫn chữ cũ
      // cho tới khi F5 - một kiểu hỏng nhìn như "lưu không ăn".
      i18nTick: 0,
      // Owner, 19/11/2026: a red dot on Chat, Partners and Team when something there is unread (rail-unread.js), in
      // place of a bell notification for every answer. 2026-12-14 (owner): the dot is the only mark on the rail. The
      // number that sat next to Tasks for one day is gone, and Tasks carries no mark at all.
      unread: {},
      groupUnread(g) { return !!(g && g.items && g.items.some(it => this.unread[it.id])); },
      get groups() { void this.i18nTick; return railGroups(); },
      get meta() { void this.i18nTick; return VIEW_META[this.active] || VIEW_META.home; },
      isOpen(label) {
        const g = railGroupByLabel(label);
        return !!g && this.opened === g.id;
      },
      toggleGroup(label, force) {
        const g = railGroupByLabel(label);
        if (!g) return;
        const open = force === undefined ? !this.isOpen(label) : !!force;
        if (open) { if (this.opened !== g.id) this.setOpen(g.id); }
        else if (this.opened === g.id) this.setOpen("");
      },
      setOpen(id) {
        this.opened = id;
        try { localStorage.setItem(RAIL_OPEN_KEY, id); } catch (e) {}
      },
      toggleCollapsed() {   // thu/mở sidebar: thu → chỉ còn icon; mở → đầy chữ. Nhớ lựa chọn qua localStorage.
        this.collapsed = !this.collapsed;
        try { localStorage.setItem("javis_rail_collapsed", this.collapsed ? "1" : "0"); } catch (e) {}
      },
      go(id) {
        const item = railItem(id);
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
  // 2026-12-14: viewed inside Javis (doc-view.js), no longer a download card.
  const VT_DOC_EXTS = [".xlsx", ".xlsm", ".docx"];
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
    if (renameError) { toast(renameError, true); return; }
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
    // 2026-12-14 (owner): Excel, Word and PDF are drawn by doc-view.js (lazy group "docview"): a grid, a reading page,
    // and for a PDF the browser's own viewer in its scrolling box (0.332.0) or, where a browser has none, its text.
    if (VT_DOC_EXTS.includes(ext) || VT_FRAME_EXTS.includes(ext)) {
      const draw = (mode) => {
        actions.innerHTML = ""; body.className = "ne-body";
        body.innerHTML = `<div class="dv"><div class="vt-info" style="padding:16px">${esc(window.t("cs.ne_opening"))}</div></div>`;
        const host = body.firstChild;
        _neCommonBtns(actions, rel, it); _vtMarkActive(null);
        _goiNhom("docview", () => host.isConnected && window.JavisDocView.open({ host, body, actions, mode, draw, rel, ext,
          brain: fbrain(), name: it.name || rel, icon: _fileIcon(ext), rawUrl: _vtRaw(rel), dlUrl: _vtRaw(rel, 1),
          close: closeNote, closeIcon: X_ICON, missing: () => _neRenderMissing(body, actions, rel, it) }))
          .catch(() => { if (host.isConnected) { actions.innerHTML = ""; _neRenderDownload(body, actions, rel, it); } });
      };
      draw(""); return;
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
    // /connect/health is the owner's (member dashboard, 2026-12-17).
    if (!b || (window.JavisAccount && window.JavisAccount.member())) return;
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
    loadPluginMenu();   // E2: the plugins' menu items (none: nothing changes)
    loadMenuOrder();    // D7: an account's own menu order (the owner keeps the app's)
    loadMemberInbox();  // C6: a member's customer inbox, when the owner gave it one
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
    // A member's page asks no owner route (member dashboard, 2026-12-17): no engine banner, no version, no settings
    // read, no vault tree. The owner's start-up is unchanged.
    const member = isMember();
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
      if (!member) fetch("/version").then(r => r.json()).then(d => { if (d && d.current) ver.textContent = "v" + d.current; }).catch(() => {});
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
      viewports.clear();
      if (window.JavisFetchGop && window.JavisFetchGop.forget) window.JavisFetchGop.forget();
      const active = Alpine.store("nav").active;
      if (active !== "home") renderPage(active);
      if (isMember()) return;
      // Cây vault ở cột trái sống ngoài hệ cview → tự làm mới theo brain mới
      _vtCache.clear(); _vtIndex = null; _vtActivePath = null; renderVaultTree();
      // Ghim của brain cũ trỏ ra ngoài brain mới → bỏ, kẻo Javis sửa nhầm file brain khác.
      try { if (window.JavisPin) window.JavisPin.clear(); } catch (e) {}
      // Vệt đường đi cũng thuộc brain cũ: mọi bước trong đó trỏ vào file của brain kia.
      _neLichSu = []; _neViTri = -1; _neVeNutLui();
    });

    // Cột trái = Vault explorer (luôn có trong DOM ở màn home) → nạp cây ngay khi khởi động
    if (!member) renderVaultTree();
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

    if (member) {
      // A saved or default group the member's menu does not have opens the first one it has, so Account is in sight.
      try {
        const nav = Alpine.store("nav"), mine = railGroupIds().filter(g => g.ids.length).map(g => g.id);
        if (nav.opened && mine.indexOf(nav.opened) < 0) nav.opened = mine[0] || "";
      } catch (e) {}
      graphEnabled = false;
      recomputeGraph();
      runDeepLink();
      return;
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
      graphEnabled = !(s.dashboard && s.dashboard.graph_enabled === false);
      recomputeGraph();
      // Deep link the tab was opened with (#open=, #cs=, #p=): see runDeepLink above.
      runDeepLink();
    });
  }

  // 2026-12-13: what the page files split out of this one (console-settings.js, and since 2026-12-14 console-models.js
  // and console-apps.js) share with it. Names are passed as they are; the values that change over time are read and
  // written through functions or through the accessors at the end, so a page file never holds a stale copy.
  window.JavisConsoleKit = {
    esc, infoBtn, infoBody, WARN_ICON, OK_ICON, SAVE_ICON, UPD_WAIT_MS, UPD_LONG_MS, AC_TAB_KEY,
    toast, saveSetting, navigateTo, freshSettings, parkQuickSet, recomputeGraph, renderPage, fbrain,
    uiLangChoices, uiLangForServer, _taiLaiKhiSan, _updCause, _goiNhom, _injectExtraCss,
    // 2026-12-14: what connect-accounts.js (the account rows of the Apps page) borrows.
    X_ICON, PERM_META, iconInner, safeHref, connModal, mHead, closeConnModal, postJson,
    renderGen: () => _renderGen,
    setSettings: (v) => { _settings = v; },
    setGraphEnabled: (v) => { graphEnabled = v; },
    // 2026-12-14: what console-models.js and console-apps.js take on top of the names above.
    CHECK_ICON, LOC, SECRET_ATTRS, VIEW_META, _shield, hangTabKho, placeholder, forgetModelLists,
    // The Apps page hands its waiting QR sign-in to the dialog (closing the dialog stops it), and sends the owner to
    // one view of the Tools page.
    get connPoll() { return _connPoll; }, set connPoll(v) { _connPoll = v; },
    get qrCancel() { return _qrCancel; }, set qrCancel(v) { _qrCancel = v; },
    set plView(v) { _plView = v; },
  };

  if (window.Alpine && Alpine.version) boot();           // Alpine đã sẵn (hiếm)
  else document.addEventListener("alpine:initialized", boot);
})();
