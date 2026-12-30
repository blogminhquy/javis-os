// ============================================================
// Javis - Sidebar "Lịch sử hội thoại" TRONG chat workspace (cột trái khi phóng to chat).
// chat-zoom.js tạo khung <aside id="chatSide"> và gọi window.JavisChatSide.mount/refresh;
// module này render nội dung: + Hội thoại mới, tìm kiếm, danh sách nhóm theo thời gian,
// đổi tên/xoá, highlight phiên đang mở. Mở phiên qua window.JavisSessions (app.js).
// (Thay panel trượt bên phải cũ - nút "Lịch sử" góc phải giờ mở thẳng workspace.)
//
// 2026-11-09 (owner, design approved as an HTML mock-up): the four icons on each row (pin, move to project, rename,
// delete) fold into one "..." menu, the same menu as the bot inbox rows (conversations.js, classes ht-rmenu/ht-rm-*):
// a dropdown on a wide screen, a bottom sheet on a phone; right click or a long press opens it too. It adds share,
// export as .md, mark as unread and ARCHIVE. Archived chats leave the list but keep every message; the "Archived"
// row pinned at the bottom of the column opens them. "Xem thêm" is gone: the list loads more by itself at its end.
// ============================================================
(function () {
  "use strict";

  // Locale để định dạng số/ngày. Lấy từ i18n chứ KHÔNG khoá "vi-VN": người dùng đổi
  // ngôn ngữ giao diện thì ngày giờ phải đổi theo, nếu không thì nửa màn hình tiếng Anh
  // mà ngày vẫn dd/mm/yyyy kiểu Việt.
  const LOC = () => (window.JavisI18n && JavisI18n.locale()) || "vi-VN";
  function el(html) { var d = document.createElement("div"); d.innerHTML = html.trim(); return d.firstChild; }
  function esc(s) { return (s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"); }
  function brain() { try { return (window.JavisSessions && window.JavisSessions.brain()) || "brain"; } catch (e) { return "brain"; } }
  function currentId() { try { return (window.JavisSessions && window.JavisSessions.current()) || null; } catch (e) { return null; } }
  // Member history (2026-12-17): a member's column uses /me/sessions and leaves out every owner-route part. Checks ask
  // window.JavisAccount in place, so a function lifted out alone (tests) still runs.
  function sessUrl(id) { return ((window.JavisAccount && window.JavisAccount.member()) ? "/me/sessions/" : "/sessions/") + encodeURIComponent(id); }

  // 0.491.0: unread chats. The server marks a chat unread when Javis answered after the owner last looked at it; the
  // chat open on a visible screen counts as read, so its row never shows the dot and the server is told.
  function chatOnScreen() {
    if (document.visibilityState && document.visibilityState !== "visible") return false;
    var area = document.getElementById("chatArea");
    return !!(area && area.getClientRects().length);
  }
  // 2026-11-20 (owner): "a chat still working, already read, keeps the folder dot on; it should show only once it has
  // finished and is unread". A running chat shows its spinner, not a dot, and the chat on screen is being read, so
  // both are left out of every unread count the server makes (the `skip` query of /projects and the rail).
  function isRunning(sid) { return !!(sid && window.JavisRunning && window.JavisRunning.has(sid)); }
  // 2026-11-20 (owner: "thêm nút đánh dấu chưa đọc thì sẽ hiện lại các phần chấm đỏ, dễ kiểm soát những việc chưa hoàn
  // thành hơn"): "Mark as unread" also works on the chat open on screen. That chat is kept unread while it stays open,
  // so its dot shows at once, and is read again only once the owner opens another chat and comes back, or a new turn
  // starts in it.
  var heldUnread = null;
  function isHeldUnread(sid) {
    if (!heldUnread) return false;
    if (heldUnread !== currentId() || isRunning(heldUnread)) { heldUnread = null; return false; }
    return sid === heldUnread;
  }
  function unreadSkipIds() {
    var ids = [];
    if (window.JavisRunning) window.JavisRunning.forEach(function (id) { if (id && ids.length < 50) ids.push(String(id)); });
    var cur = currentId();
    if (cur && chatOnScreen() && !isHeldUnread(cur) && ids.indexOf(cur) < 0) ids.push(cur);
    return ids;
  }
  function unreadSkipQuery() {
    var ids = unreadSkipIds();
    return ids.length ? "&skip=" + encodeURIComponent(ids.join(",")) : "";
  }
  // One timer per chat: a quick switch from chat A to chat B must still report A as read.
  var readTimers = {};
  function markRead(sid) {
    if (!sid || readTimers[sid] || (window.JavisAccount && window.JavisAccount.member())) return;
    // Several events fire for one turn; they collapse into one request.
    readTimers[sid] = setTimeout(function () {
      delete readTimers[sid];
      try { fetch("/sessions/" + encodeURIComponent(sid) + "/read", { method: "POST" }).catch(function () {}); } catch (e) {}
    }, 400);
  }
  function markCurrentRead() {
    var sid = currentId();
    if (sid && chatOnScreen() && !isHeldUnread(sid)) { markRead(sid); clearDot(sid); }
  }
  // Drop the dot of one chat from the rows on screen and from the cached list, without reloading.
  function clearDot(sid) {
    kept.forEach(function (c) { c.items.forEach(function (x) { if (x.id === sid) x.unread = false; }); });
    if (!listEl) return;
    var rows = listEl.querySelectorAll(".cside-item[data-sid]");
    for (var i = 0; i < rows.length; i++) {
      if (rows[i].getAttribute("data-sid") !== sid) continue;
      rows[i].classList.remove("has-unread");
      var dot = rows[i].querySelector(".ci-unread");
      if (dot && dot.parentNode) dot.parentNode.removeChild(dot);
    }
  }

  function fmtT(ts) {
    try {
      var d = new Date(ts * 1000), now = new Date();
      if (d.toDateString() === now.toDateString())
        return d.toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" });
      var dd = String(d.getDate()).padStart(2, "0") + "/" + String(d.getMonth() + 1).padStart(2, "0");
      return d.getFullYear() === now.getFullYear() ? dd : dd + "/" + String(d.getFullYear()).slice(2);
    } catch (e) { return ""; }
  }

  function groupOf(ts) {
    var d0 = new Date(); d0.setHours(0, 0, 0, 0);
    var start = d0.getTime() / 1000;
    // Khoá riêng của danh sách hội thoại: usage.ky.* là nhãn ô chọn kỳ bên trang Mức dùng,
    // mượn sang đây là một hôm sửa nhãn bên kia thì nhóm ngày bên này đổi theo mà không ai ngờ.
    if (ts >= start) return window.t("sess.grp_hom_nay");
    if (ts >= start - 86400) return window.t("sess.grp_hom_qua");
    if (ts >= start - 6 * 86400) return window.t("sess.grp_7days");
    return window.t("cs.cl_older");
  }

  var side = null, listEl = null, searchEl = null, searchTimer = null, refreshTimer = null;
  // CHẾ ĐỘ LỌC THEO KÊNH (trang Cộng sự, 0.59.4). Cột lịch sử ở đó phải là ĐÚNG cột này -
  // cùng ô tìm, cùng nhóm theo ngày, cùng ghim/đổi tên/xoá, cùng nút "Xem thêm" - chỉ khác
  // là nó chỉ thấy hội thoại của một trợ lý (kênh "agent:<slug>") hay một quy trình.
  // Dựng bản thứ hai cho cột đó là chép lại gần 200 dòng rồi để hai bản trôi lệch nhau.
  //
  // Module này giữ trạng thái ở mức file (side/listEl/...), tức MỘT chỗ gắn tại một thời
  // điểm. Không sao: trang Trò chuyện và trang Cộng sự không bao giờ hiện cùng lúc, và mỗi
  // trang đều gọi mount() lúc dựng, nên chỗ gắn luôn là trang đang xem.
  var kenhLoc = "";        // "" = cột lịch sử thường; "agent:x"/"workflow:y" = lọc đúng kênh
  var hamTaoMoi = null;    // nút "Hội thoại mới" ở chế độ lọc: trang Cộng sự tự lo (đúng kênh)
  // Hàm TRANG TRÍ một hàng hội thoại, do nơi gắn cột cấp (trang Cộng sự). Trả
  // {dau, meta}: `dau` là HTML đứng trước tiêu đề (trang Cộng sự bày avatar những trợ lý đã
  // phối hợp trong lần chạy đó), `meta` là một nhãn nhỏ trong hàng meta (xong / lỗi / chờ
  // duyệt). Cột này KHÔNG tự đi hỏi dữ liệu ấy: nó không biết gì về quy trình, và nhét một
  // request của trang khác vào đây là buộc hai thứ vào nhau mà chẳng bên nào cần.
  var hamTrangTri = null;
  // Cột trái có HAI tab: hội thoại và cây thư mục brain. Nhớ tab đã chọn qua localStorage -
  // ai dùng cây làm chính thì mỗi lần mở chat lại phải bấm sang là phiền vô ích.
  var TAB_KEY = "javis.chatside.tab";
  var tabHienTai = "chat", cayEl = null;

  function tabDaLuu() {
    try { return localStorage.getItem(TAB_KEY) === "files" ? "files" : "chat"; }
    catch (e) { return "chat"; }
  }

  // ===== Project (nhóm hội thoại) =====
  // Project đang mở là CHỖ ĐỨNG của người dùng trên MỘT máy, không phải dữ liệu chung, nên
  // nhớ ở localStorage theo brain chứ không lưu server. Ba giá trị: "" = tất cả,
  // "none" = các cuộc chưa xếp nhóm, còn lại là id project ("none" là chuỗi cố định, không
  // bao giờ đụng id thật vì id là uuid hex).
  var PROJ_KEY = "javis.chatside.project";
  var projects = [];      // [{id,name,icon,session_count}] của brain đang xem
  var projBar = null;
  var ungroupedUnread = 0; // unread chats in no project (/projects ungrouped_unread), the dot on "Chưa xếp nhóm"
  var autoProject = false; // issue #2045: chats go into the project they clearly belong to (/projects auto_project)
  var projectRefreshTimer = null, projectRequest = 0;
  var projectsChannel = "";   // the column whose counts `projects` holds (unread_count, session_count)

  // 2026-11-30 (owner: "đưa toàn bộ phần quản lý project ở bên khung trò chuyện vào khung lịch sử chat của 1 agent"):
  // each history column keeps its own pick. The Chat page's list and the history of each assistant (Partners page)
  // are different lists, so picking a project for one assistant must not filter Javis's own chats, nor another
  // assistant's. The Chat page keeps the key it always had.
  function projKeyFor(channel) { return PROJ_KEY + "." + brain() + (channel ? "|" + channel : ""); }
  function projKey() { return projKeyFor(kenhLoc); }
  function curProject() {
    try { return localStorage.getItem(projKey()) || ""; } catch (e) { return ""; }
  }
  // The Chat page's pick, whichever column is mounted. A chat whose id the dashboard mints itself is always one of
  // Javis's own chats (an assistant's chat is made by the server first), so claim() and the chip read this one.
  function mainProject() {
    try { return localStorage.getItem(projKeyFor("")) || ""; } catch (e) { return ""; }
  }
  // Which columns group their chats into projects: the Chat page, an assistant's history and the Coding page. A
  // workflow's history does not: a workflow run takes no project context on the server.
  function projectsOnFor(channel) { return !(window.JavisAccount && window.JavisAccount.member()) && (!channel || /^(agent|coding):/.test(String(channel))); }
  function projectsOn() { return projectsOnFor(kenhLoc); }
  // The project the list is filtered on ("" = all of them).
  function listProject() { return projectsOn() ? curProject() : ""; }
  // The channel part of the history's queries (/sessions, /sessions/search, /projects). An assistant's history also
  // holds the chats of the bots that use it (`bots=1`, see main.py _agent_history_channels).
  function chanQuery() {
    if (!kenhLoc) return "";
    return "&channel=" + encodeURIComponent(kenhLoc) + (kenhLoc.indexOf("agent:") === 0 ? "&bots=1" : "");
  }
  function setCurProject(id) {
    try {
      if (id) localStorage.setItem(projKey(), id);
      else localStorage.removeItem(projKey());
    } catch (e) {}
  }
  function projById(id) {
    for (var i = 0; i < projects.length; i++) if (projects[i].id === id) return projects[i];
    return null;
  }
  // The selected project's unread chats already have dots in the history. Only other projects need a folder alert.
  function projectNeedsAttention(p) {
    return p.id !== curProject() && Number(p.unread_count) > 0;
  }
  // 2026-11-20 (owner): chats in no project light "Chưa xếp nhóm" the same way, so they are easy to spot.
  function ungroupedNeedsAttention() {
    return curProject() !== "none" && ungroupedUnread > 0;
  }
  function anyNeedsAttention() {
    return ungroupedNeedsAttention() || projects.some(projectNeedsAttention);
  }
  function rowNeedsAttention(id) {
    if (id === "none") return ungroupedNeedsAttention();
    var p = projById(id);
    return !!(p && projectNeedsAttention(p));
  }
  function projectUnreadHtml(unread) {
    var label = esc(window.t("sess.proj_unread"));
    return '<span class="cs-proj-unread" role="img" title="' + label + '" aria-label="' + label + '"' +
      (unread ? '' : ' hidden') + '></span>';
  }
  function updateProjectUnread() {
    if (projBar) {
      var dot = projBar.querySelector(".cs-proj-unread");
      if (dot) dot.hidden = !anyNeedsAttention();
    }
    // Update an open picker in place so a reply or a read in another tab never closes it or steals focus.
    if (menuEl) menuEl.querySelectorAll("[data-unread-project]").forEach(function (row) {
      var dot = row.querySelector(".cs-proj-unread");
      if (dot) dot.hidden = !rowNeedsAttention(row.getAttribute("data-unread-project"));
    });
  }
  function refreshProjects() {
    if (!projBar) return;
    clearTimeout(projectRefreshTimer);
    projectRefreshTimer = setTimeout(function () { loadProjects(); }, 150);
  }
  // Nhãn project trả về HTML (icon là thẻ <svg>, không phải ký tự) nên phần CHỮ phải tự
  // escape ở đây - tên project do người dùng gõ.
  function projLabelHtml() {
    var cur = curProject();
    if (!cur) return ic("layers") + " " + window.t("sess.proj_all");
    if (cur === "none") return ic("circle") + " " + window.t("sess.proj_none");
    var p = projById(cur);
    if (!p) return ic("layers") + " " + window.t("sess.proj_all");
    return projIcon(p) + " " + esc(p.name);
  }

  // Icon của một project. Chưa đặt thì lấy icon thư mục làm mặc định - hàng nào cũng có icon
  // thì mắt quét theo cột icon được, và nhìn là biết chỗ này đổi icon được.
  function projIcon(p) { return iconHtml((p || {}).icon) || ic("folder"); }

  async function post(url, fields) {
    var fd = new FormData();
    Object.keys(fields || {}).forEach(function (k) { fd.append(k, fields[k]); });
    try { return await (await fetch(url, { method: "POST", body: fd })).json(); }
    catch (e) { return { error: String(e) }; }
  }

  async function loadProjects() {
    if ((window.JavisAccount && window.JavisAccount.member())) return;
    var requestedBrain = brain(), requestedChannel = kenhLoc, request = ++projectRequest;
    var previousLabel = projLabelHtml();
    try {
      // The counts belong to the column on screen: an assistant's history counts that assistant's chats.
      var d = await (await fetch("/projects?brain=" + encodeURIComponent(requestedBrain) + chanQuery() +
                                 unreadSkipQuery())).json();
      if (request !== projectRequest || requestedBrain !== brain() || requestedChannel !== kenhLoc) return;
      projects = d.projects || [];
      projectsChannel = requestedChannel;
      ungroupedUnread = Number(d.ungrouped_unread) || 0;
      autoProject = d.auto_project === true;
    } catch (e) { return; }
    // Project đang mở vừa bị xoá (ở tab khác, hoặc brain khác) → về "Tất cả". Không có nhát
    // này thì danh sách rỗng trơn mà người dùng không hiểu vì sao.
    var cur = curProject();
    if (cur && cur !== "none" && !projById(cur)) setCurProject("");
    // Most refreshes change only unread counts. Keep the selector node, its keyboard focus and the menu anchor.
    if (previousLabel !== projLabelHtml() || (projBar && !projBar.querySelector(".cs-proj-cur"))) renderProjBar();
    renderProjChip();
    fillProjTags();
    updateProjectUnread();
  }

  // 2026-11-09: each chat row carries a small folder tag with its project's name, so the owner sees which group a
  // chat belongs to without opening it. The row is drawn before /projects may have answered, so the tag is a
  // placeholder keyed by project id that this fills in (and refills after a rename, a new icon or a delete).
  function projTagHtml(pid) {
    var p = projById(pid);
    return p ? projIcon(p) + '<span class="ci-proj-name">' + esc(p.name || "") + '</span>' : "";
  }
  function fillProjTags() {
    if (!listEl) return;
    listEl.querySelectorAll(".ci-proj[data-pid]").forEach(function (tag) {
      var p = projById(tag.getAttribute("data-pid"));
      tag.innerHTML = projTagHtml(tag.getAttribute("data-pid"));
      tag.title = p ? window.t("sess.proj_tag_title", { ten: p.name || "" }) : "";
    });
  }

  function renderProjBar() {
    if (!projBar) return;
    var cur = curProject();
    projBar.innerHTML =
      '<button class="cs-proj-cur" type="button" title="' + esc(window.t("sess.proj_pick_title")) + '">' +
        '<span class="cs-proj-name">' + projLabelHtml() + '</span>' +
        projectUnreadHtml(anyNeedsAttention()) +
        '<span class="cs-proj-caret">' + ic("chevron-down") + '</span>' +
      '</button>' +
      (cur ? '<button class="cs-proj-x" type="button" title="' + esc(window.t("sess.proj_clear_title")) + '">' + ic("x") + '</button>' : '') +
      '<button class="cs-proj-add" type="button" title="' + esc(window.t("sess.proj_add_title")) + '">' + ic("folder-plus") + '</button>';
    projBar.querySelector(".cs-proj-cur").onclick = function (e) { openProjMenu(e.currentTarget); };
    projBar.querySelector(".cs-proj-add").onclick = function () { newProject(); };
    var x = projBar.querySelector(".cs-proj-x");
    if (x) x.onclick = function () { chonProject(""); };
  }

  function chonProject(id) {
    setCurProject(id);
    if (!kenhLoc) window.dispatchEvent(new Event("javis:project-picked"));
    shown = PAGE;
    cached = null;          // the list of the filter just left; the one kept for the new filter paints at once (loadList)
    renderProjBar();
    renderProjChip();
    loadList();
  }

  function openProjMenu(anchor) {
    var cur = curProject();
    var rows = [
      { label: window.t("sess.proj_all"), icon: "layers", on: !cur, run: function () { chonProject(""); } },
      // projectId "none" puts the unread dot on this row too; no real project id is ever "none" (ids are uuid hex).
      { label: window.t("sess.proj_none"), icon: "circle", on: cur === "none", projectId: "none",
        unread: ungroupedNeedsAttention(), run: function () { chonProject("none"); } },
    ];
    if (projects.length) rows.push({ sep: true });
    projects.forEach(function (p) {
      rows.push({
        label: p.name,
        icon: p.icon || "folder",
        right: p.session_count == null ? "" : String(p.session_count),   // null: this column's counts are on the way
        on: cur === p.id,
        projectId: p.id,
        unread: projectNeedsAttention(p),
        run: function () { chonProject(p.id); },
        pinIcon: p.pinned ? "pin" : "",
        // MỘT nút ba chấm thay cho bốn icon hiện-khi-rê-chuột (chủ repo yêu cầu 01/09). Ba
        // lý do, không chỉ chuyện gọn mắt:
        //   - Bốn icon ăn ~100px trong một popover rộng 280px, nên tên project dài bị cắt
        //     cụt đúng lúc người dùng cần đọc nó để chọn.
        //   - Hover KHÔNG tồn tại trên màn cảm ứng, nên trên máy tính bảng bốn nút đó là
        //     bốn chức năng không có đường nào bấm tới.
        //   - Icon trần bắt người dùng đoán nghĩa; hộp chức năng ghi bằng CHỮ thì không.
        acts: [{ icon: "ellipsis-vertical", title: window.t("sess.proj_acts"),
                 run: function () { openProjActs(anchor, p); } }],
      });
    });
    rows.push({ sep: true });
    rows.push({ label: window.t("sess.proj_new"), run: function () { newProject(); } });
    // Issue #2045: a chat in no project goes into the project it clearly belongs to (a line with Undo), or gets one
    // "may belong to" line. Off unless ticked here.
    if (projects.length) {
      rows.push({ label: window.t("sess.auto_project"), icon: autoProject ? "circle-check" : "circle", on: autoProject,
                  run: function () { toggleAutoProject(); } });
    }
    // 0.454.0: drag the projects into the owner's own order (reorder-dialog.js), like the brain picker.
    if (projects.length > 1 && window.JavisReorder) {
      rows.push({ label: window.t("reorder.menu_projects"), icon: "arrow-up-down", run: function () { reorderProjects(); } });
    }
    openMenu(anchor, rows);
  }

  function toggleAutoProject() {
    var want = !autoProject, fd = new FormData();
    fd.append("section", "chat");
    fd.append("data", JSON.stringify({ auto_project: want }));
    fetch("/settings", { method: "POST", body: fd, credentials: "same-origin" }).then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d || d.ok === false) throw new Error("save");
        autoProject = want;
        if (window.JavisToast) window.JavisToast(window.t(want ? "sess.auto_project_on" : "sess.auto_project_off"));
      }).catch(function () {
        if (window.JavisToast) window.JavisToast(window.t("sess.auto_project_fail"), true);
      });
  }

  function reorderProjects() {
    var R = window.JavisReorder, b = brain();
    R.open({ title: window.t("reorder.title_projects"),
      items: projects.map(function (p) { return { id: p.id, label: p.name, icon: p.icon || "folder" }; }),
      save: function (ids) {
        return R.post("/projects/order", { brain: b, order: JSON.stringify(ids) }).then(function (res) {
          if (!res.ok) return (res.d && res.d.error) || window.t("reorder.save_err");
          return Promise.resolve(loadProjects()).then(function () { return ""; });
        });
      } });
  }

  // 0.454.0: drag the pinned chats into the owner's own order. `pins` are the pinned rows shown in the list.
  function reorderPins(pins) {
    var R = window.JavisReorder;
    R.open({ title: window.t("reorder.title_pins"),
      items: pins.map(function (s) { return { id: s.id, label: s.title || s.preview || window.t("sess.untitled"), icon: "pin" }; }),
      save: function (ids) {
        return R.post("/sessions/pin-order", { order: JSON.stringify(ids) }).then(function (res) {
          if (!res.ok) return (res.d && res.d.error) || window.t("reorder.save_err");
          dropLists();
          return Promise.resolve(loadList()).then(function () { return ""; });
        });
      } });
  }

  /** Hộp chức năng của MỘT project. Đi sâu vào cùng một popover (có hàng quay lại) chứ không
   *  bung popover thứ hai: hai lớp nổi chồng nhau thì phải tự lo đóng đúng thứ tự, mà bấm ra
   *  ngoài lớp trong lại đóng nhầm cả hai. */
  function openProjActs(anchor, p) {
    openMenu(anchor, [
      // Hàng đầu là TÊN project, cho XUỐNG DÒNG chứ không cắt ba chấm: đây là chỗ người dùng
      // liếc để chắc mình đang thao tác lên đúng project, mà một cái tên cụt thì không chắc
      // được. Hàng này không có số đếm cũng không có nút nên xuống dòng không phá bố cục.
      { label: p.name, icon: p.icon || "folder", wrap: true,
        run: function () { chonProject(p.id); } },
      { sep: true },
      { label: p.pinned ? window.t("sess.proj_unpin") : window.t("sess.proj_pin"),
        icon: "pin", run: function () { ghimProject(p); } },
      { label: window.t("sess.proj_drawer"), icon: "sliders-horizontal",
        run: function () { openProjDrawer(p.id); } },
      { label: window.t("sess.proj_icon"), icon: "palette",
        run: function () {
          pickIcon(anchor, p.icon || "", function (v) {
            post("/projects/" + encodeURIComponent(p.id) + "/update", { icon: v }).then(loadProjects);
          });
        } },
      { label: window.t("proj.rename"), icon: "pencil", run: function () { renameProject(p); } },
      { sep: true },
      { label: window.t("sess.proj_delete"), icon: "trash-2", run: function () { delProject(p); } },
      { sep: true },
      { label: window.t("sess.proj_back"), icon: "chevron-left",
        run: function () { openProjMenu(anchor); } },
    ]);
  }

  async function ghimProject(p) {
    await post("/projects/" + encodeURIComponent(p.id) + "/pin",
               { pinned: p.pinned ? "0" : "1" });
    await loadProjects();
    // Neo cũ đã bị renderProjBar() thay bằng node mới, nên phải hỏi lại chứ không giữ tham
    // chiếu: neo đã rời khỏi DOM thì menu sẽ được đặt vào một toạ độ vô nghĩa.
    var neo = projBar && projBar.querySelector(".cs-proj-cur");
    // Về DANH SÁCH chứ không về hộp chức năng: ghim là thao tác về THỨ TỰ, nên thứ cần nhìn
    // ngay sau đó là danh sách đã xếp lại.
    if (neo) openProjMenu(neo);
  }

  async function newProject() {
    var name = prompt(window.t("sess.proj_new_q"), "");
    if (name == null || !name.trim()) return;
    var r = await post("/projects", { name: name.trim(), brain: brain() });
    await loadProjects();
    if (!r || !r.id) return;
    chonProject(r.id);
    // Mở sẵn một hội thoại trống: bộ lọc vừa trỏ vào project mới nên tin đầu tiên rơi đúng
    // vào đó (JavisProjects.claim). Rồi mở luôn khung project kèm banner chào - một project
    // rỗng thì chưa đổi được gì cho lượt chat nào, phải nói ra chỗ để đổ hướng dẫn vào.
    // An assistant's history opens a new chat with THAT assistant (its page makes the chat in the project, see
    // JavisProjects.forChannel), never a plain Javis chat.
    try {
      if (hamTaoMoi) hamTaoMoi();
      else if (window.JavisSessions) window.JavisSessions.new();
    } catch (e) {}
    quenPhienProj();
    pdOnboard = true;
    openProjDrawer(r.id);
  }

  async function renameProject(p) {
    var name = prompt(window.t("sess.proj_rename_q"), p.name || "");
    if (name == null || !name.trim()) return;
    await post("/projects/" + encodeURIComponent(p.id) + "/update", { name: name.trim() });
    await loadProjects();
    renderProjBar();
  }

  async function delProject(p) {
    // Nói THẲNG hội thoại không mất. Người dùng gom nhóm để đỡ rối, không ai muốn một cú bấm
    // nhầm cuốn theo cả tháng trò chuyện - và cũng không có đường hoàn tác nào.
    // Every chat of the project, on every page (Javis's own and each assistant's), archived ones too: deleting the
    // project unlinks all of them, while `session_count` counts only the column on screen.
    var n = p.total_count != null ? Number(p.total_count) || 0 : (p.session_count || 0);
    if (!confirm(window.t("sess.proj_del_q", { ten: p.name || "" }) + "\n\n" +
                 (n ? window.t("sess.proj_del_n", { count: n })
                    : window.t("sess.proj_del_empty")))) return;
    await post("/projects/" + encodeURIComponent(p.id) + "/delete", {});
    if (projChiTiet && projChiTiet.id === p.id) { projChiTiet = null; closeProjDrawer(); }
    quenPhienProj();
    if (curProject() === p.id) setCurProject("");
    await loadProjects();
    loadList();
  }

  // ============================================================
  // Khung project: hướng dẫn + tài liệu + link
  // ============================================================
  // Chip nằm ở thanh tiêu đề khung chat, bấm vào mở ngăn kéo này. Cả hai sống trong CÙNG
  // closure với danh sách project ở trên: một mảng `projects`, một chỗ biết brain nào đang
  // mở, nên không có bản thứ hai để trôi lệch.
  //
  // Chip nói về project CỦA LƯỢT CHAT, không phải bộ lọc cột trái. Hai thứ đó khác nhau và
  // server bơm hướng dẫn theo cái thứ nhất (`sessions.project_id`): mở lại một cuộc cũ thuộc
  // project A trong khi cột trái đang lọc project B thì Javis vẫn nhận hướng dẫn của A. Chip
  // mà đọc bộ lọc là nó nói dối đúng vào lúc người dùng cần tin nó nhất.

  var PROJ_INSTR_MAX = 4000;       // gương của PROJECT_INSTRUCTIONS_MAX (server/sessions.py)
  var projChiTiet = null;          // {id,name,icon,instructions,files,links} của project đang mở
  var projTab = "instr";
  var pdEl = null;                 // node ngăn kéo, dựng MỘT lần rồi gắn vào body
  var pdLuuTimer = null;
  var pdOnboard = false;           // banner chào chỉ hiện ngay sau khi tạo project
  // pdFileMode: "search" (a file of the brain), "upload" (from this device) or "link" (paste an address). Files, folders
  // and links share ONE list and ONE add form since 2026-11-13 (owner: gom File & Link vào 1 chỗ).
  var pdFormFile = false, pdFileMode = "search";
  // "project" = khung của project | "cuoc" = của cuộc trò chuyện | "agent" = của MỘT trợ lý
  var pdCheDo = "project";
  var phienProj = { sid: "", pid: "", title: "", archived: false };     // cache "phiên đang mở thuộc project nào"

  function pdT(k, bien) { return (window.t ? window.t(k, bien) : k); }

  /** Project ĐANG CÓ HIỆU LỰC cho lượt chat hiện tại. */
  async function duAnCuaLuot() {
    var sid = currentId();
    // An unsaved chat is one of Javis's own (an assistant's chat exists on the server before its first message), so
    // the Chat page's pick is the one its first message is claimed into. The exception is the Partners page between
    // "New conversation" and the server's answer: that chat will be born in the assistant column's pick.
    var loc = partnersPageOnScreen() ? curProject() : mainProject();
    var locThat = (loc && loc !== "none") ? loc : "";
    // Chưa có phiên = khung chat trống. Tin sau sẽ được JavisProjects.claim() gắn vào đúng
    // project đang lọc, nên chip báo trước điều đó là đúng chứ không phải đoán.
    if (!sid) return locThat;
    if (phienProj.sid === sid) return phienProj.pid;
    var pid = "", title = "", archived = false;
    try {
      var r = await fetch((window.JavisAccount && window.JavisAccount.member()) ? sessUrl(sid) + "?limit=1" : "/sessions/" + encodeURIComponent(sid) + "/meta");
      if (r.ok) {
        var d = await r.json();
        pid = (d && d.project_id) || "";
        title = (d && d.title) || "";
        archived = !!(d && d.archived);
      } else {
        // 404 = id đã mint ở client nhưng chưa gửi tin nào, hàng trong DB chưa tồn tại.
        pid = locThat;
      }
    } catch (e) { return locThat; }   // mạng hỏng: đừng ghi cache một câu trả lời sai
    phienProj = { sid: sid, pid: pid, title: title, archived: archived };
    return pid;
  }

  function quenPhienProj() { phienProj = { sid: "", pid: "", title: "", archived: false }; }
  // The Partners page is the page on screen and the column mounted is an assistant's (its chip host only lives there).
  function partnersPageOnScreen() {
    var h = document.querySelector(".proj-chip-host[data-proj-only]");
    return !!(kenhLoc && h && h.getClientRects().length);
  }

  // ── Conversation title (0.251.0) ─────────────────────────────────────────────
  // The open conversation's name, next to the collapse button on the Chat and Code pages. It
  // rides on the /meta fetch the chip already makes, so it costs no extra request. A saved
  // conversation renames on click; an unsaved one just says "New conversation".
  function renderTitle() {
    var hosts = document.querySelectorAll(".cp-conv-host");
    if (!hosts.length) return;
    var sid = currentId();
    var saved = !!(sid && phienProj.sid === sid && phienProj.title);
    var text = saved ? phienProj.title : pdT("top.new_chat");
    hosts.forEach(function (h) {
      var old = h.querySelector(".cp-conv");
      if (old && old.dataset.sid === (sid || "") && old.dataset.text === text) return;   // no flicker on a redraw
      var tip = saved ? pdT("cs.cp_title_rename", { ten: text }) : text;
      h.innerHTML = '<button class="cp-conv' + (saved ? "" : " is-new") + '" type="button" title="' + esc(tip) +
        '" aria-label="' + esc(tip) + '"><span class="cp-conv-t">' + esc(text) + "</span>" +
        (saved ? ic("pencil") : "") + "</button>";
      var b = h.querySelector(".cp-conv");
      b.dataset.sid = sid || "";
      b.dataset.text = text;
      if (saved) b.onclick = function () { renSession({ id: sid, title: text }); };
    });
  }

  // ── Chip ─────────────────────────────────────────────────────────────────────
  async function renderProjChip() {
    var hosts = document.querySelectorAll(".proj-chip-host");
    if (!hosts.length) return;
    var pid = await duAnCuaLuot();
    renderTitle();
    var p = pid ? projById(pid) : null;
    // Mở thẳng trang chat sau F5 thì `projects` có thể chưa nạp. Nạp rồi thôi, KHÔNG gọi
    // loadProjects() ở đây (nó gọi ngược lại hàm này - vòng lặp vô tận).
    if (pid && !p && !projects.length) {
      try {
        // Same counts as the mounted column's own load (chanQuery), so whichever answer lands last is right.
        var requestedChannel = kenhLoc;
        var d = await (await fetch("/projects?brain=" + encodeURIComponent(brain()) + chanQuery())).json();
        if (!projects.length && requestedChannel === kenhLoc) {
          projects = d.projects || [];
          projectsChannel = requestedChannel;
        }
        p = projById(pid);
      } catch (e) {}
    }
    // Nút xem file/link của CUỘC TRÒ CHUYỆN. Luôn có mặt khi cuộc đã được lưu, không phụ
    // thuộc project: chat dài đẻ ra tài liệu là chuyện xảy ra ở mọi cuộc, kể cả cuộc chưa
    // xếp vào nhóm nào.
    // Icon GHIM GIẤY, cùng icon với nút "File & link" của trang Cộng sự (workspace.js #wsFiles).
    // Ba màn (Đồ thị, Trò chuyện, Cộng sự) mở ra CÙNG MỘT ngăn kéo, nên mang ba icon khác nhau
    // thì người dùng phải học lại nút ấy ở mỗi trang (chủ dự án yêu cầu 16/09).
    // Nút CHIA SẺ HỘI THOẠI (0.171.0) đứng ngay cạnh: cùng điều kiện (cuộc đã được lưu), cùng cỡ.
    var html = currentId()
      ? '<button class="cts-btn" type="button" title="' + esc(pdT("cts.open")) + '">' +
          ic("paperclip") + "</button>" +
        '<button class="cts-btn cts-share" type="button" title="' + esc(pdT("cts.share")) + '"' +
          ' aria-label="' + esc(pdT("cts.share")) + '">' + ic("share-2") + "</button>"
      : "";
    // A member has no file drawer or sharing (owner routes): its title bar holds the chat's name only.
    if (window.JavisAccount && window.JavisAccount.member()) html = "";
    var chipHtml = "";
    if (p) {
      var meta = "";
      if (p.file_count) meta += '<span class="pc-n">' + ic("file-text") + (p.file_count) + '</span>';
      if (p.link_count) meta += '<span class="pc-n">' + ic("link") + (p.link_count) + '</span>';
      var coGi = !!(p.has_instructions || p.file_count || p.link_count);
      // CỘNG THÊM, không gán đè. Bản 0.54.0 viết `html =` ở đây nên hễ cuộc thuộc một project
      // là nút "file & link của cuộc" bị xoá sạch - mà đó lại là trường hợp thường gặp nhất,
      // nên nút coi như không tồn tại (chủ repo báo 01/09).
      chipHtml = '<button class="proj-chip' + (coGi ? " co-gi" : "") + '" type="button" title="' +
               esc(pdT("proj.chip_title")) + '">' +
               '<span class="pc-ico">' + projIcon(p) + '</span>' +
               '<span class="pc-name">' + esc(p.name) + '</span>' +
               (meta ? '<span class="pc-meta">' + meta + '</span>' : '') +
               '<span class="pc-dot"></span>' +
             '</button>';
      html += chipHtml;
    }
    // 2026-11-09: the chat on screen is archived. Say it in the title bar, with the way back to the list.
    var sidNay = currentId();
    if (sidNay && phienProj.sid === sidNay && phienProj.archived) {
      html = '<button class="cs-arch-chip" type="button" title="' + esc(pdT("sess.arch_back")) + '">' + ic("archive") +
        '<span>' + esc(pdT("sess.arch_chip")) + '</span><b>' + esc(pdT("sess.arch_back")) + '</b></button>' + html;
    }
    // 2026-11-30: the Partners page bar has its own paperclip (documents of the assistant or of this chat), so its
    // host (`data-proj-only`) takes the project chip alone: which project this chat with the assistant is in.
    hosts.forEach(function (h) {
      h.innerHTML = h.hasAttribute("data-proj-only") ? chipHtml : html;
      var ab = h.querySelector(".cs-arch-chip");
      if (ab) ab.onclick = function () { luuTru({ id: sidNay }, false); };
      var b = h.querySelector(".proj-chip");
      if (b) b.onclick = function () { openProjDrawer(pid); };
      var c = h.querySelector(".cts-btn:not(.cts-share)");
      if (c) c.onclick = function () { openCuocDrawer(); };
      var sh = h.querySelector(".cts-share");
      if (sh) sh.onclick = function () { moChiaSeHoiThoai(sh); };
    });
  }

  // ── Chia sẻ hội thoại (0.171.0) ──────────────────────────────────────────────
  // Bấm nút là TẠO link luôn (ý định đã rõ), rồi mở một khung nhỏ: chép, mở xem, cập nhật tới tin
  // mới nhất, thu hồi. Link là ảnh chụp tới lúc bấm (server: share_store), nên "Cập nhật" là cách
  // duy nhất để người cầm link thấy phần chat sau đó; token giữ nguyên, không phải gửi lại link.
  var _shPop = null;
  function dongChiaSe() {
    if (_shPop) { _shPop.remove(); _shPop = null; }
    document.removeEventListener("keydown", _shPhim, true);
  }
  function _shPhim(e) { if (e.key === "Escape") dongChiaSe(); }
  function chepChu(chu) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(chu);
    return new Promise(function (ok) {
      var o = document.createElement("textarea");
      o.value = chu; o.style.cssText = "position:fixed;opacity:0";
      document.body.appendChild(o); o.select();
      try { document.execCommand("copy"); } catch (e) {}
      o.remove(); ok();
    });
  }
  async function taoLinkHoiThoai(sid) {
    var r = await fetch("/share/chat", { method: "POST", headers: { "Content-Type": "application/json" },
                                         body: JSON.stringify({ session_id: sid }) });
    var d = {};
    try { d = await r.json(); } catch (e) {}
    if (!r.ok || !d.ok) throw new Error((d && d.error) || pdT("cts.share_fail"));
    return d;
  }
  async function moChiaSeHoiThoai(nut, sidMenu) {
    var sid = sidMenu || currentId();
    if (!sid) return;
    dongChiaSe();
    var pop = el('<div class="cts-share-pop" role="dialog" aria-label="' + esc(pdT("cts.share_head")) + '">' +
      '<div class="csp-head"><b>' + esc(pdT("cts.share_head")) + '</b>' +
      '<button class="csp-x" type="button" aria-label="' + esc(pdT("common.close")) + '">' + ic("x") + '</button></div>' +
      '<div class="csp-body">' + ic("loader", { cls: "ic-spin" }) + '</div></div>');
    document.body.appendChild(pop);
    _shPop = pop;
    // Đặt ngay dưới nút trên màn rộng; màn hẹp thì CSS biến nó thành tấm trượt từ đáy.
    try {
      var r = nut.getBoundingClientRect();
      pop.style.top = Math.round(r.bottom + 8) + "px";
      pop.style.left = Math.round(Math.max(12, Math.min(window.innerWidth - 372, r.right - 360))) + "px";
    } catch (e) {}
    pop.querySelector(".csp-x").onclick = dongChiaSe;
    document.addEventListener("keydown", _shPhim, true);
    var body = pop.querySelector(".csp-body");
    var d;
    try { d = await taoLinkHoiThoai(sid); }
    catch (e) { body.textContent = String(e.message || e); return; }
    if (_shPop !== pop) return;
    var url = location.origin + d.path;
    body.innerHTML =
      '<p class="csp-note">' + esc(pdT("cts.share_note")) + '</p>' +
      '<input class="csp-url" type="text" readonly value="' + esc(url) + '">' +
      '<div class="csp-acts">' +
        '<button class="gcard-btn" type="button" data-csp="copy">' + ic("copy") + " " + esc(pdT("cts.share_copy")) + '</button>' +
        '<a class="gcard-btn ghost" href="' + esc(url) + '" target="_blank" rel="noopener">' + ic("external-link") + " " + esc(pdT("cts.share_open")) + '</a>' +
      '</div>' +
      '<div class="csp-acts">' +
        '<button class="gcard-btn ghost" type="button" data-csp="update">' + ic("rotate-cw") + " " + esc(pdT("cts.share_update")) + '</button>' +
        '<button class="gcard-btn ghost csp-danger" type="button" data-csp="revoke">' + esc(pdT("cts.share_revoke")) + '</button>' +
      '</div>' +
      '<a class="csp-manage" href="#" data-csp="manage">' + esc(pdT("cts.share_manage")) + ' →</a>';
    var o = body.querySelector(".csp-url");
    o.onclick = function () { o.select(); };
    var nutChep = body.querySelector('[data-csp="copy"]');
    function chep() {
      chepChu(url).then(function () {
        nutChep.innerHTML = ic("check") + " " + esc(pdT("cts.share_copied"));
        setTimeout(function () { nutChep.innerHTML = ic("copy") + " " + esc(pdT("cts.share_copy")); }, 1400);
      }, function () {});
    }
    nutChep.onclick = chep;
    chep();                                    // vừa tạo xong là chép luôn: việc người ta cần làm tiếp
    var nutCN = body.querySelector('[data-csp="update"]');
    nutCN.onclick = async function () {
      nutCN.disabled = true;
      try { await taoLinkHoiThoai(sid); nutCN.innerHTML = ic("check") + " " + esc(pdT("cts.share_updated")); }
      catch (e) { nutCN.textContent = String(e.message || e); }
      setTimeout(function () { nutCN.disabled = false; nutCN.innerHTML = ic("rotate-cw") + " " + esc(pdT("cts.share_update")); }, 1600);
    };
    body.querySelector('[data-csp="revoke"]').onclick = async function () {
      try {
        await fetch("/share/revoke", { method: "POST", headers: { "Content-Type": "application/json" },
                                       body: JSON.stringify({ token: d.token }) });
      } catch (e) {}
      dongChiaSe();
    };
    body.querySelector('[data-csp="manage"]').onclick = function (e) {
      e.preventDefault();
      dongChiaSe();
      try { window.JavisNav.go("share"); } catch (err) {}
    };
  }

  // ── Ngăn kéo ─────────────────────────────────────────────────────────────────
  function pdDung() {
    if (pdEl) return pdEl;
    pdEl = el(
      '<div class="pd-wrap" id="projDrawer">' +
        '<div class="pd-scrim"></div>' +
        '<div class="pd-panel" role="dialog" aria-modal="true">' +
          '<div class="pd-grip"></div>' +
          '<div class="pd-head">' +
            '<span class="pd-ico"></span>' +
            '<span class="pd-name"></span>' +
            '<button class="pd-hbtn pd-pin" type="button"></button>' +
            '<button class="pd-hbtn pd-ren" type="button"></button>' +
            '<button class="pd-hbtn pd-x" type="button"></button>' +
          '</div>' +
          // 2026-11-16: the tabs sit ABOVE the scope switch. "Of the assistant / only this chat" is a choice inside the
          // Documents tab; the Learned tab belongs to the assistant alone and hides the switch.
          '<div class="pd-tabs"></div>' +
          '<div class="pd-scope" hidden></div>' +
          '<div class="pd-body"></div>' +
        '</div>' +
      '</div>');
    document.body.appendChild(pdEl);
    noiThaFile(pdEl.querySelector(".pd-panel"));
    pdEl.querySelector(".pd-scrim").onclick = closeProjDrawer;
    pdEl.querySelector(".pd-x").onclick = closeProjDrawer;
    pdEl.querySelector(".pd-x").innerHTML = ic("x");
    pdEl.querySelector(".pd-x").title = pdT("proj.close");
    pdEl.querySelector(".pd-ren").innerHTML = ic("pencil");
    pdEl.querySelector(".pd-ren").title = pdT("proj.rename");
    pdEl.querySelector(".pd-ren").onclick = function () {
      if (!projChiTiet) return;
      renameProject(projChiTiet).then(function () {
        var p = projById(projChiTiet.id);
        if (p) projChiTiet.name = p.name;
        veDrawer();
      });
    };
    return pdEl;
  }

  /** Cả tấm ngăn kéo là một vùng thả, không riêng cái ô gạch đứt.
   *
   *  Trước đây chỉ nút .pd-drop bắt sự kiện, mà thả xong nó KHÔNG chặn nổi bọt lên window -
   *  app.js có một tay bắt drop toàn cục đẩy mọi file vào khung chat. Kết quả: kéo file vào
   *  ô "kéo thả vào đây" thì file nhảy sang khung chat, đúng lỗi chủ repo báo 03/09. Nay
   *  panel mang cờ data-localdrop để app.js biết đây là vùng tự lo, và tự nó chặn bọt. */
  function noiThaFile(panel) {
    if (!panel) return;
    var coFile = function (e) {
      var t = e.dataTransfer && e.dataTransfer.types;
      return !!t && [].indexOf.call(t, "Files") >= 0;
    };
    panel.addEventListener("dragover", function (e) {
      if (!coFile(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
      panel.classList.add("tha-file");
    });
    panel.addEventListener("dragleave", function (e) {
      if (!panel.contains(e.relatedTarget)) panel.classList.remove("tha-file");
    });
    panel.addEventListener("drop", function (e) {
      panel.classList.remove("tha-file");
      if (!coFile(e)) return;
      e.preventDefault();
      e.stopPropagation();          // không để app.js đẩy tiếp vào khung chat
      var fs = e.dataTransfer.files;
      if (fs && fs.length) nhanThaFile(fs);
    });
  }

  /** Thả file xuống bất cứ đâu trên ngăn kéo = gắn tài liệu vào thứ đang mở (project HOẶC
   *  cuộc trò chuyện). Tự mở tab File ở chế độ tải lên rồi đẩy qua đúng đường tải sẵn có.
   *
   *  Trước 0.55 chế độ cuộc nhường file cho khung chat vì cuộc chưa có chỗ chứa tài liệu.
   *  Nay nó có, và ngăn kéo đang MỞ che gần hết màn hình - thả trúng nó mà file nhảy sang ô
   *  chat là đúng cái phản xạ bị phụ đã sửa cho project hôm 03/09. */
  async function nhanThaFile(files) {
    var p = pdDuLieu();
    if (!p || p.dangTai || p.loi) return;
    projTab = "files"; pdFormFile = true; pdFileMode = "upload";
    veDrawer();
    var pane = pdEl.querySelector('[data-pane="files"]');
    var drop = pane && pane.querySelector(".pd-drop");
    if (drop) await taiLenNhieu(files, drop);
  }

  // ── Chế độ CUỘC TRÒ CHUYỆN: file & link của cuộc đang mở ────────────────────
  // Dùng lại đúng vỏ ngăn kéo của project (đầu khung, tab, thân) chứ không dựng khung thứ
  // hai: hai danh sách này trông giống nhau, hành xử giống nhau, chỉ khác nguồn dữ liệu.
  //
  // Danh sách của cuộc trộn HAI nguồn: phần Javis tự dò ra từ tin nhắn (`manual: false`,
  // không gỡ/ghim được vì nó không phải một bản ghi) và phần người dùng TỰ GẮN (`manual:
  // true`, có id nên đủ nút như bên project). Server lo phần trộn; ở đây chỉ chia nhóm.
  var cuocTS = null;      // {files, links, dangTai, loi} của cuộc đang xem

  function pdLaCuoc() { return pdCheDo === "cuoc"; }
  function pdLaAgent() { return pdCheDo === "agent"; }
  /** 2026-11-15: a project and an assistant also list GitHub repos, which every chat of theirs gets on its own branch.
   *  A plain chat picks its repos in the composer (github-connect.js), so its drawer has no repo part. */
  function pdCoRepo() { return pdCheDo === "project" || pdCheDo === "agent"; }
  function pdDuLieu() { return pdLaCuoc() ? cuocTS : pdLaAgent() ? agentTS : projChiTiet; }

  /** Gốc URL của thứ đang mở. Ba chế độ có ba bộ route giống hệt nhau về hình dạng
   *  (.../files, .../files/<id>/pin, .../links...), nên mọi hàm thêm/gỡ/ghim bên dưới chỉ
   *  cần đổi đúng cái gốc này thay vì phải rẽ nhánh ở từng chỗ. */
  function pdApi() {
    if (pdLaAgent()) return "/agents/" + encodeURIComponent((agentTS || {}).slug || "") + "/assets";
    return pdLaCuoc()
      ? "/sessions/" + encodeURIComponent(currentId() || "") + "/assets"
      : "/projects/" + encodeURIComponent((projChiTiet || {}).id || "");
  }

  /** Trường ĐI KÈM mọi lời gọi ghi của chế độ đang mở.
   *
   *  Trợ lý là một FILE trong brain, nên server không tự tra ra nó thuộc brain nào như với
   *  project và hội thoại (hai thứ đó nằm trong DB). Thiếu `brain` là mọi thao tác rơi vào
   *  brain mặc định - im lặng và sai. */
  function pdKem() { return pdLaAgent() ? { brain: brain() } : {}; }

  function pdPost(duoi, fields) {
    var body = pdKem();
    Object.keys(fields || {}).forEach(function (k) { body[k] = fields[k]; });
    return post(pdApi() + duoi, body);
  }

  /** Khoá từ điển theo chế độ: ba chế độ dùng CHUNG một ngăn kéo nhưng nói về ba thứ khác
   *  nhau ("gỡ khỏi project" / "khỏi cuộc này" / "khỏi trợ lý"). Mọi khoá gọi qua đây phải
   *  có đủ ở cả ba tiền tố, không thì chữ trên màn hình là chính cái mã khoá. */
  function pdK(ten) { return (pdLaCuoc() ? "cts." : pdLaAgent() ? "ags." : "proj.") + ten; }

  async function napLaiChiTiet() {
    if (pdLaCuoc()) await napCuocTS();
    else if (pdLaAgent()) await napAgentTS((agentTS || {}).slug || "", (agentTS || {}).name || "");
    else await napProjChiTiet((projChiTiet || {}).id || "");
  }

  /** Số file/link của project hiện trên chip, nên chỉ project mới cần nạp lại danh sách. */
  function napLaiChip() { if (pdCheDo === "project") loadProjects(); }

  function tabsHienTai() {
    var p = pdDuLieu() || {};
    // Files, folders and links in ONE tab (owner 13/11/2026: "gom File & Link vào 1 chỗ để tiết kiệm diện tích"); each
    // row's icon tells them apart.
    var tabDocs = { k: "files", ico: "files", nhan: pdT("proj.tab_docs"),
                    n: (p.files || []).length + (p.links || []).length + (pdCoRepo() ? (p.repos || []).length : 0) };
    // Hướng dẫn chỉ có ở project. Trợ lý đã có system prompt riêng trong trình sửa của nó,
    // bày thêm một ô hướng dẫn ở đây là hai chỗ nói cùng một việc.
    // 2026-11-16 (owner): an assistant also has a Learned tab, what it learnt while working. Opened from the Cộng sự
    // page it stays there on both scopes: the lessons belong to the assistant, whichever documents scope is showing.
    if (laHocTroLy()) return [tabDocs, { k: "learned", ico: "brain", nhan: pdT("proj.tab_learned"), n: soBaiHoc() }];
    if (pdLaCuoc() || pdLaAgent()) return [tabDocs];
    // 2026-11-13: what Javis learnt about the project while working in it. Right after the instructions: both are
    // context that rides on every turn, one written by the owner and one mostly by Javis.
    var tabLearned = { k: "learned", ico: "brain", nhan: pdT("proj.tab_learned"), n: (p.notes || []).length };
    return [{ k: "instr", ico: "scroll-text", nhan: pdT("proj.tab_instr"), n: 0 }, tabLearned, tabDocs];
  }

  function veThanhTab() {
    var ds = tabsHienTai();
    if (ds.map(function (t) { return t.k; }).indexOf(projTab) < 0) projTab = ds[0].k;
    var host = pdEl.querySelector(".pd-tabs");
    // A chat and an assistant have only the documents tab: a bar with one tab is a row of space that says nothing.
    host.style.display = ds.length > 1 ? "" : "none";
    host.innerHTML = ds.map(function (t) {
      return '<button class="pd-tab' + (t.k === projTab ? " on" : "") + '" data-tab="' + t.k +
             '" type="button">' + ic(t.ico) + " " + esc(t.nhan) +
             (t.n ? ' <span class="pd-tab-n">' + t.n + "</span>" : "") + "</button>";
    }).join("");
    host.querySelectorAll(".pd-tab").forEach(function (b) {
      b.onclick = function () { showProjTab(b.dataset.tab); };
    });
  }

  async function openCuocDrawer(giuCongSu) {
    var sid = currentId();
    if (!sid) return;
    pdDung();
    if (!giuCongSu) pdCongSu = null;
    pdCheDo = "cuoc";
    resetListViews();       // a new drawer starts on page one, with no search left over
    pdOnboard = false;
    // Reset y như openProjDrawer: form tìm/tải còn mở từ lần trước là mở khung ra đã thấy
    // một ô nhập lạ, không rõ nó thuộc về cái gì.
    pdFormFile = false; pdFileMode = "search";
    pdEl.classList.add("on");
    document.body.classList.add("pd-open");
    cuocTS = { files: [], links: [], dangTai: true };
    veDrawer();
    await napCuocTS();
    veDrawer();
  }

  async function napCuocTS() {
    var sid = currentId();
    if (!sid) { cuocTS = { files: [], links: [], loi: true }; return; }
    try {
      var d = await (await fetch("/sessions/" + encodeURIComponent(sid) + "/assets?brain=" +
                                 encodeURIComponent(brain()))).json();
      cuocTS = (d && d.ok) ? { files: d.files || [], links: d.links || [] }
                           : { files: [], links: [], loi: true };
    } catch (e) { cuocTS = { files: [], links: [], loi: true }; }
  }

  function ghiChuCuoc() {
    return '<div class="pd-note">' + ic("info") + "<span>" + esc(pdT("cts.note")) + "</span></div>";
  }

  // ── Chế độ TRỢ LÝ: file & link gắn vào một cộng sự ──────────────────────────
  // Cùng vỏ ngăn kéo, cùng luật ghim, chỉ khác chỗ chứa: tài liệu của trợ lý nằm trong
  // frontmatter của chính file trợ lý (server/agent_assets.py), nên nó đi theo trợ lý khi
  // xuất ra hay copy brain. Phạm vi cũng khác project và cuộc: mọi lần trợ lý này làm việc
  // đều thấy, kể cả khi nó chạy như một bước quy trình.
  var agentTS = null;      // {slug, name, files, links, dangTai, loi} của trợ lý đang xem

  async function openAgentDrawer(slug, ten, giuCongSu) {
    if (!slug) return;
    pdDung();
    if (!giuCongSu) pdCongSu = null;
    pdCheDo = "agent";
    resetListViews();       // a new drawer starts on page one, with no search left over
    pdOnboard = false;
    pdFormFile = false; pdFileMode = "search";
    // Trợ lý không có tab Hướng dẫn, mà projTab có thể còn đứng ở "instr" từ lần mở project
    // trước. veThanhTab() tự nắn lại, nhưng nắn SAU khi veDrawer đã vẽ thân theo tab cũ.
    projTab = "files";
    pdEl.classList.add("on");
    document.body.classList.add("pd-open");
    agentTS = { slug: slug, name: ten || slug, files: [], links: [], dangTai: true };
    napHocVaVe(slug);
    veDrawer();
    await napAgentTS(slug, ten);
    veDrawer();
  }

  async function napAgentTS(slug, ten) {
    if (!slug) { agentTS = { slug: "", name: ten || "", files: [], links: [], loi: true }; return; }
    var co = { slug: slug, name: ten || (agentTS && agentTS.name) || slug };
    try {
      var d = await (await fetch("/agents/" + encodeURIComponent(slug) + "/assets?brain=" +
                                 encodeURIComponent(brain()))).json();
      agentTS = (d && d.ok)
        ? { slug: slug, name: d.name || co.name, files: d.files || [], links: d.links || [], repos: d.repos || [] }
        : { slug: slug, name: co.name, files: [], links: [], loi: true };
    } catch (e) { agentTS = { slug: slug, name: co.name, files: [], links: [], loi: true }; }
  }

  /** Câu cuối mỗi ngăn: nói rõ thứ đang xem thuộc về ĐÂU. Project không cần - tên project
   *  đã nằm ngay trên đầu khung - nhưng cuộc và trợ lý thì cần, vì cả hai trông giống hệt
   *  nhau và gắn nhầm chỗ là tài liệu biến mất khỏi nơi người dùng tưởng nó có. */
  function ghiChuCuoi() {
    // Mở từ trang Cộng sự thì công tắc phạm vi trên đầu đã nói rõ thuộc về đâu; nhắc lại ở
    // cuối là hai câu nói cùng một việc.
    if (pdCongSu) return "";
    return pdLaCuoc() ? ghiChuCuoc() : pdLaAgent() ? ghiChuAgent() : "";
  }

  function ghiChuAgent() {
    return '<div class="pd-note">' + ic("info") + "<span>" + esc(pdT("ags.note")) + "</span></div>";
  }

  // ── Trang Cộng sự: MỘT ngăn kéo tài liệu, công tắc phạm vi ở đầu ─────────────────
  // Trước 0.64.19 trang Cộng sự có HAI lối vào trông giống hệt nhau: nút "File & link" trên
  // thanh đầu (tài liệu của CUỘC đang mở) và nút "Tài liệu" trong Cài đặt (tài liệu của TRỢ
  // LÝ). Cùng một khung, cùng hai tab File/Link, chỉ khác một câu ghi chú nhỏ ở cuối - chủ
  // repo báo 23/09 là dùng nhầm lẫn, gắn một chỗ rồi đi tìm ở chỗ kia. Nay cả hai nút mở
  // cùng một ngăn, trên đầu là công tắc hai phạm vi kèm số lượng, bấm là chuyển.
  var pdCongSu = null;     // {slug, name} khi ngăn kéo mở từ trang Cộng sự; null = không bày công tắc
  var KHOA_PHAM_VI = "javis_pd_pham_vi";

  function phamViDaNho() {
    try { return localStorage.getItem(KHOA_PHAM_VI) === "cuoc" ? "cuoc" : "agent"; } catch (e) { return "agent"; }
  }

  /** Mở tài liệu cho một trợ lý ở trang Cộng sự. `phamVi`: "agent" | "cuoc" | bỏ trống =
   *  phạm vi lần trước người dùng chọn (mặc định: của trợ lý, vì đó là chỗ tài liệu SỐNG LÂU,
   *  còn tài liệu của một cuộc mất tăm khi mở cuộc mới). */
  async function openTaiLieuCongSu(slug, ten, phamVi) {
    if (!slug) return;
    pdCongSu = { slug: slug, name: ten || slug };
    projTab = "files";        // the button opens on the documents; a tab left over from a project must not win
    if (!agentHoc || agentHoc.slug !== slug) agentHoc = null;
    napHocVaVe(slug);
    var pv = phamVi || phamViDaNho();
    if (pv === "cuoc" && !currentId()) pv = "agent";   // chưa có cuộc thì chưa có chỗ gắn
    // Nạp phạm vi KIA song song để công tắc hiện đúng số ngay từ đầu.
    if (pv === "agent") {
      if (currentId()) napCuocTS().then(function () { if (pdCongSu) veThanhPhamVi(); });
      else cuocTS = null;
      await openAgentDrawer(slug, ten, true);
    } else {
      napAgentTS(slug, ten).then(function () { if (pdCongSu) veThanhPhamVi(); });
      await openCuocDrawer(true);
    }
  }

  function doiPhamVi(pv) {
    if (!pdCongSu || (pv === "cuoc" ? pdLaCuoc() : pdLaAgent())) return;
    if (pv === "cuoc" && !currentId()) return;
    try { localStorage.setItem(KHOA_PHAM_VI, pv); } catch (e) {}
    if (pv === "agent") openAgentDrawer(pdCongSu.slug, pdCongSu.name, true);
    else openCuocDrawer(true);
  }

  function soTaiLieu(d) { return d && !d.dangTai && !d.loi ? (d.files || []).length + (d.links || []).length : null; }

  function veThanhPhamVi() {
    if (!pdEl) return;
    var host = pdEl.querySelector(".pd-scope");
    if (!host) return;
    if (!pdCongSu || !(pdLaAgent() || pdLaCuoc()) || projTab === "learned") { host.hidden = true; host.innerHTML = ""; return; }
    host.hidden = false;
    var coCuoc = !!currentId();
    var nut = function (pv, ico, nhan, phu, n, tat) {
      var on = pv === "agent" ? pdLaAgent() : pdLaCuoc();
      return '<button type="button" class="pd-sc' + (on ? " on" : "") + '" data-pv="' + pv + '"' +
        (tat ? ' disabled title="' + esc(pdT("pds.chat_none")) + '"' : "") + ' aria-pressed="' + on + '">' +
        '<span class="pd-sc-ico">' + ic(ico) + "</span>" +
        '<span class="pd-sc-txt"><b>' + esc(nhan) + (n != null ? ' <span class="pd-sc-n">' + n + "</span>" : "") +
        "</b><small>" + esc(phu) + "</small></span></button>";
    };
    host.innerHTML =
      '<div class="pd-sc-row" role="group">' +
        nut("agent", "bot", pdT("pds.agent"), pdT("pds.agent_sub"), soTaiLieu(agentTS && agentTS.slug === pdCongSu.slug ? agentTS : null), false) +
        nut("cuoc", "message-circle", pdT("pds.chat"), coCuoc ? pdT("pds.chat_sub") : pdT("pds.chat_none_short"), coCuoc ? soTaiLieu(cuocTS) : null, !coCuoc) +
      "</div>" +
      '<div class="pd-sc-hint">' + esc(pdT(pdLaAgent() ? "pds.hint_agent" : "pds.hint_chat")) + "</div>";
    host.querySelectorAll(".pd-sc").forEach(function (b) {
      b.onclick = function () { doiPhamVi(b.dataset.pv); };
    });
  }

  async function openProjDrawer(pid) {
    var id = pid || (projChiTiet && projChiTiet.id) || "";
    if (!id) return;
    pdDung();
    pdCheDo = "project";
    pdCongSu = null;      // project không có công tắc phạm vi của trang Cộng sự
    resetListViews();       // a new drawer starts on page one, with no search left over
    pdFormFile = false; pdFileMode = "search";
    pdEl.classList.add("on");
    document.body.classList.add("pd-open");
    projChiTiet = { id: id, name: (projById(id) || {}).name || "", icon: (projById(id) || {}).icon || "", files: [], links: [], instructions: "", dangTai: true };
    veDrawer();
    await napProjChiTiet(id);
    veDrawer();
  }

  function closeProjDrawer() {
    // Lưu ngay cái đang gõ dở. Debounce 800ms nghĩa là đóng nhanh tay là mất chữ vừa gõ,
    // và người dùng không có cách nào biết đã mất.
    xaLuuHuongDan();
    if (pdEl) pdEl.classList.remove("on");
    document.body.classList.remove("pd-open");
    pdOnboard = false;
    pdCongSu = null;
  }

  async function napProjChiTiet(id) {
    try {
      var r = await fetch("/projects/" + encodeURIComponent(id));
      var d = await r.json();
      if (d && d.project) { projChiTiet = d.project; return; }
    } catch (e) {}
    projChiTiet = { id: id, name: (projById(id) || {}).name || "", loi: true, files: [], links: [] };
  }

  function showProjTab(tab) {
    xaLuuHuongDan();              // rời tab cũng là rời ô nhập
    // "links" was its own tab before 2026-11-13; it is the documents tab now.
    projTab = (tab === "files" || tab === "links") ? "files" : tab === "learned" ? "learned"
            : (pdCheDo === "cuoc" ? "files" : "instr");
    pdFormFile = false;
    veDrawer();
  }

  function veDrawer() {
    if (!pdEl) return;
    var laCuoc = pdLaCuoc();
    var p = pdDuLieu();
    if (!p) return;
    // Cả ba chế độ đều nhận file thả vào (cuộc trò chuyện và trợ lý giờ cũng có chỗ chứa tài
    // liệu), nên cờ này luôn bật để app.js biết đây là vùng tự lo, đừng đẩy file sang khung chat.
    pdEl.querySelector(".pd-panel").setAttribute("data-localdrop", "1");
    pdEl.querySelector(".pd-ico").innerHTML =
      laCuoc ? ic("files") : pdLaAgent() ? ic("bot") : projIcon(projById(p.id) || p);
    // Mở từ trang Cộng sự thì đầu khung luôn là TÊN TRỢ LÝ; còn "của trợ lý hay của cuộc này"
    // nói bằng công tắc ngay bên dưới, không bằng tiêu đề đổi qua đổi lại.
    if (pdCongSu) pdEl.querySelector(".pd-ico").innerHTML = ic("bot");
    pdEl.querySelector(".pd-name").textContent = pdCongSu ? pdCongSu.name
      : laCuoc ? pdT("cts.title") : (p.name || "");
    // Đổi tên chỉ có nghĩa với project. Cuộc trò chuyện đổi tên ở cột trái, trợ lý đổi tên
    // trong trình sửa của nó; bày lại ở đây là hai chỗ làm cùng một việc.
    pdEl.querySelector(".pd-ren").style.display = (laCuoc || pdLaAgent()) ? "none" : "";
    veThanhTab();
    veThanhPhamVi();          // after the tab bar: it settles projTab, and the Learned tab hides the switch
    veNutGhimPhien();
    var body = pdEl.querySelector(".pd-body");
    if (projTab === "learned" && laHocTroLy()) { body.innerHTML = paneHocTroLy(); wireHocTroLy(); return; }
    if (p.dangTai) { body.innerHTML = '<div class="pd-empty pg-loading">' + esc(pdT("proj.loading")) + "…</div>"; return; }
    if (p.loi) { body.innerHTML = '<div class="pd-empty">' + esc(pdT(pdK("err_load"))) + "</div>"; return; }
    body.innerHTML =
      (pdOnboard
        ? '<div class="pd-onboard">' + ic("sparkles") + "<span>" + esc(pdT("proj.onboard")) + "</span>" +
          '<button class="pd-ob-x" type="button">' + esc(pdT("proj.onboard_close")) + "</button></div>"
        : "") +
      (projTab === "learned" ? paneLearned(p) : projTab === "instr" ? paneHuongDan(p) : paneFile(p));
    var obx = body.querySelector(".pd-ob-x");
    if (obx) obx.onclick = function () { pdOnboard = false; veDrawer(); };
    if (projTab === "instr") noiHuongDan();
    else if (projTab === "learned") wireLearned();
    else noiFile();
  }

  // Nút ghim ở đầu ngăn kéo ghim HỘI THOẠI đang mở lên đầu danh sách - đó là chức năng ghim
  // toàn cục đã có, chỉ bày lại ở đây. Không có phiên đã lưu thì không có gì để ghim, nên ẩn
  // hẳn nút thay vì để nó bấm ra lỗi 404 im lặng.
  function veNutGhimPhien() {
    var b = pdEl.querySelector(".pd-pin");
    var sid = currentId();
    var s = null;
    // Chế độ trợ lý nói về một cộng sự, không về cuộc đang mở - ghim hội thoại ở đây là một
    // nút làm chuyện của màn hình khác.
    if (pdLaAgent()) { b.style.display = "none"; return; }
    if (sid && cached && cached.items) {
      for (var i = 0; i < cached.items.length; i++) if (cached.items[i].id === sid) s = cached.items[i];
    }
    if (!s) { b.style.display = "none"; return; }
    b.style.display = "";
    b.innerHTML = ic("pin");
    b.classList.toggle("on", !!s.pinned);
    b.title = pdT("proj.pin_session");
    b.onclick = function () { togglePin(s); b.classList.toggle("on"); };
  }

  // ── Tab Hướng dẫn ────────────────────────────────────────────────────────────
  function paneHuongDan(p) {
    var txt = p.instructions || "";
    return '<div class="pd-pane">' +
      '<textarea class="pd-instr" maxlength="' + PROJ_INSTR_MAX + '" placeholder="' +
        esc(pdT("proj.instr_ph")) + '">' + esc(txt) + "</textarea>" +
      '<div class="pd-instr-foot">' +
        '<span class="pd-hint">' + esc(pdT("proj.instr_hint")) + "</span>" +
        '<span class="pd-save"></span>' +
      "</div>" +
      '<div class="pd-count"></div>' +
      "</div>";
  }

  function noiHuongDan() {
    var ta = pdEl.querySelector(".pd-instr");
    if (!ta) return;
    demChu();
    ta.oninput = function () {
      demChu();
      datTrangThaiLuu("saving");
      clearTimeout(pdLuuTimer);
      pdLuuTimer = setTimeout(function () { luuHuongDan(ta.value); }, 800);
    };
    ta.onblur = function () { xaLuuHuongDan(); };
  }

  function demChu() {
    var ta = pdEl && pdEl.querySelector(".pd-instr");
    var box = pdEl && pdEl.querySelector(".pd-count");
    if (!ta || !box) return;
    var n = ta.value.length;
    var day = n >= PROJ_INSTR_MAX;
    box.className = "pd-count" + (day ? " day" : "");
    box.textContent = day ? pdT("proj.instr_full") : n + "/" + PROJ_INSTR_MAX;
  }

  /** Đẩy ngay cái đang chờ debounce. Gọi khi đóng ngăn kéo / rời tab / rời ô nhập. */
  function xaLuuHuongDan() {
    if (!pdLuuTimer) return;
    clearTimeout(pdLuuTimer); pdLuuTimer = null;
    var ta = pdEl && pdEl.querySelector(".pd-instr");
    if (ta) luuHuongDan(ta.value);
  }

  function datTrangThaiLuu(tt) {
    var s = pdEl && pdEl.querySelector(".pd-save");
    if (!s) return;
    s.className = "pd-save " + tt;
    s.textContent = tt === "saved" ? pdT("proj.instr_saved")
                  : tt === "err" ? pdT("proj.instr_err")
                  : pdT("proj.instr_saving") + "…";
  }

  async function luuHuongDan(v) {
    pdLuuTimer = null;
    if (!projChiTiet) return;
    var r = await post("/projects/" + encodeURIComponent(projChiTiet.id) + "/update",
                       { instructions: v });
    if (r && r.ok) {
      projChiTiet.instructions = v;
      datTrangThaiLuu("saved");
      // Chip đọc `has_instructions` từ danh sách, nên phải nạp lại thì chấm báo mới đúng.
      loadProjects();
    } else {
      datTrangThaiLuu("err");
    }
  }

  // ── Long lists in the drawer: search and pages (2026-11-19) ─────────────────
  // Owner, 19/11/2026: "thêm phân trang giúp anh ở tài liệu và đã học nếu mà nó quá nhiều, hiển thị đẹp hơn". A project
  // worked in for a while holds dozens of learned notes and documents, and the drawer became one long scroll. House rule
  // for a long list (docs/dev/design-style.md, section 5): 20 rows a page, with a search box. The box shows from
  // LIST_FIND_MIN rows up; the page buttons only when there is more than one page. Search ignores Vietnamese marks, so
  // "su that" finds "sự thật".
  var LIST_PAGE = 20;
  var LIST_FIND_MIN = 10;
  var listState = {};
  function listView(key) { return listState[key] || (listState[key] = { page: 0, q: "", kind: "" }); }
  function resetListViews() { listState = {}; }

  /** Which rows page `page` shows out of `total`, the page pulled back into range (a removal can empty the last one). */
  function pageSlice(total, page, size) {
    size = size || LIST_PAGE;
    var pages = Math.max(1, Math.ceil(total / size));
    var p = Math.min(Math.max(0, page || 0), pages - 1);
    return { page: p, pages: pages, from: p * size, to: Math.min(total, (p + 1) * size) };
  }
  function foldText(s) {
    var v = String(s == null ? "" : s).toLowerCase();
    try { v = v.normalize("NFD").replace(/[̀-ͯ]/g, ""); } catch (e) {}
    return v.replace(/\u0111/g, "d");
  }
  /** Every word of the query appears somewhere in the row's text. */
  function matchesQuery(q, parts) {
    var words = foldText(q).trim().split(/\s+/).filter(Boolean);
    if (!words.length) return true;
    var hay = foldText((parts || []).join(" "));
    return words.every(function (w) { return hay.indexOf(w) >= 0; });
  }

  function pagerHtml(sl) {
    if (sl.pages <= 1) return "";
    return '<div class="pd-pager">' +
      '<button class="pd-pg" type="button" data-step="-1" title="' + esc(pdT("proj.page_prev")) + '" aria-label="' +
        esc(pdT("proj.page_prev")) + '"' + (sl.page > 0 ? "" : " disabled") + ">" + ic("chevron-left") + "</button>" +
      '<span class="pd-pg-n">' + esc(pdT("proj.page_of", { page: sl.page + 1, pages: sl.pages })) + "</span>" +
      '<button class="pd-pg" type="button" data-step="1" title="' + esc(pdT("proj.page_next")) + '" aria-label="' +
        esc(pdT("proj.page_next")) + '"' + (sl.page < sl.pages - 1 ? "" : " disabled") + ">" + ic("chevron-right") + "</button>" +
      "</div>";
  }
  function findShown(key, total) { return total >= LIST_FIND_MIN || !!listView(key).q; }
  function findHtml(key, total, placeholder) {
    return '<label class="pd-find"' + (findShown(key, total) ? "" : " hidden") + ">" + ic("search") +
      '<input class="pd-find-in" type="search" enterkeyhint="search" value="' + esc(listView(key).q) + '" placeholder="' +
        esc(placeholder) + '" aria-label="' + esc(placeholder) + '"></label>';
  }
  /** The row above a list: the search box (when the list is long) and the add button. The add button sits up here,
   *  not under the list, so adding never means scrolling past twenty rows first. */
  function listToolsHtml(find, add) { return '<div class="pd-ltools">' + find + add + "</div>"; }
  /** Show or hide the search box after a redraw: an add or a removal can cross the LIST_FIND_MIN line. */
  function syncFind(pane, key, total) {
    var box = pane && pane.querySelector(".pd-find");
    if (box) box.hidden = !findShown(key, total);
  }
  function wireListTools(pane, key, redraw) {
    var inp = pane.querySelector(".pd-find-in");
    if (inp) inp.oninput = function () { var v = listView(key); v.q = inp.value; v.page = 0; redraw(); };
    pane.querySelectorAll(".pd-pg").forEach(function (b) {
      b.onclick = function () {
        listView(key).page += Number(b.dataset.step) || 0;
        redraw();
        var body = pdEl && pdEl.querySelector(".pd-body");
        if (body) body.scrollTop = 0;
      };
    });
  }
  function noMatchHtml() { return '<div class="pd-empty">' + esc(pdT("proj.find_none")) + "</div>"; }

  /** The one roomy box for writing or fixing a short text (text-edit-dialog.js). Falls back to prompt() only if the
   *  script did not load, so editing never disappears. */
  function editText(o) {
    var E = window.JavisTextEdit;
    if (E && E.open) return E.open(o);
    var text = prompt(o.title, o.value || "");
    if (text == null) return Promise.resolve(false);
    return Promise.resolve(o.save(text.trim(), o.kind || "")).then(function (err) {
      if (err) alert(err);
      return !err;
    });
  }
  function errText(prefix, r) { return pdT(prefix) + ((r && r.error) ? ": " + r.error : ""); }

  // ── Tab "Đã học" (2026-11-13) ────────────────────────────────────────────────
  // What Javis learnt about the project while working in it: short notes (a fact, a settled decision, a term).
  // Javis writes most of them itself (tool javis_project); here the owner reads, edits, removes and adds. A note the
  // owner writes or edits becomes theirs: listed first and never dropped to make room.
  // 2026-11-19: 20 notes a page with a search box and a filter by kind; the text shows up to four lines and a tap opens
  // it whole in the edit box; adding and editing use that same box instead of an inline form and prompt().
  var NOTE_KINDS = ["fact", "decision", "term"];
  // Whole dictionary keys, never a key built from a prefix: a key the source does not spell out cannot be checked
  // against vi.json and en.json.
  var NOTE_KIND_KEY = { fact: "proj.kind_fact", decision: "proj.kind_decision", term: "proj.kind_term" };
  var PROJ_NOTE_MAX = 300;
  var ASSET_DESC_MAX = 200;   // sessions.PROJECT_ASSET_NOTE_MAX and agent_assets.DESCRIPTION_MAX

  function noteKinds() {
    return NOTE_KINDS.map(function (k) { return { value: k, label: pdT(NOTE_KIND_KEY[k]) }; });
  }
  function noteKindOf(n) { return NOTE_KINDS.indexOf(n.kind) >= 0 ? n.kind : "fact"; }
  function sortedNotes(p) {
    return ((p || {}).notes || []).slice().sort(function (a, b) {
      if ((a.source === "owner") !== (b.source === "owner")) return a.source === "owner" ? -1 : 1;
      return (b.created_at || 0) - (a.created_at || 0);
    });
  }

  /** One learned row, shared by the project notes and the assistant lessons: the text (tap to open it whole in the
   *  edit box), a meta line, a pencil and an x. */
  function learnedRowHtml(id, textHtml, metaHtml, editTitle, removeTitle) {
    return '<div class="pd-nrow" data-id="' + esc(id) + '">' +
        '<span class="pd-nbody" title="' + esc(editTitle) + '">' +
          '<span class="pd-ntext">' + textHtml + "</span>" +
          '<span class="pd-nmeta">' + metaHtml + "</span>" +
        "</span>" +
        '<button class="pd-row-act pd-nedit" type="button" title="' + esc(editTitle) + '" aria-label="' + esc(editTitle) + '">' +
          ic("pencil") + "</button>" +
        '<button class="pd-row-act pd-go pd-ndel" type="button" title="' + esc(removeTitle) + '" aria-label="' +
          esc(removeTitle) + '">' + ic("x") + "</button>" +
      "</div>";
  }

  /** The kind chips above the notes: All, then each kind with its count. Only when the notes hold two kinds or more. */
  function noteChipsHtml(notes) {
    var v = listView("learned");
    var counts = {};
    notes.forEach(function (n) { var k = noteKindOf(n); counts[k] = (counts[k] || 0) + 1; });
    var used = NOTE_KINDS.filter(function (k) { return counts[k]; });
    if (used.length < 2 && !v.kind) return "";
    var chip = function (k, label, n) {
      var on = (v.kind || "") === k;
      return '<button class="pd-chip' + (on ? " on" : "") + (k ? " k-" + k : "") + '" type="button" data-kind="' + k +
        '" aria-pressed="' + on + '">' + esc(label) + ' <span class="pd-chip-n">' + n + "</span></button>";
    };
    return '<div class="pd-chips" role="group">' + chip("", pdT("proj.kind_all"), notes.length) +
      used.map(function (k) { return chip(k, pdT(NOTE_KIND_KEY[k]), counts[k]); }).join("") + "</div>";
  }

  function noteRowsHtml(p) {
    var notes = sortedNotes(p);
    if (!notes.length) return '<div class="pd-empty">' + esc(pdT("proj.learned_empty")) + "</div>";
    var v = listView("learned");
    if (v.kind && !notes.some(function (n) { return noteKindOf(n) === v.kind; })) v.kind = "";
    var shown = notes.filter(function (n) {
      return (!v.kind || noteKindOf(n) === v.kind) && matchesQuery(v.q, [n.text]);
    });
    var sl = pageSlice(shown.length, v.page);
    v.page = sl.page;
    return noteChipsHtml(notes) +
      (shown.length ? shown.slice(sl.from, sl.to).map(function (n) {
        var kind = noteKindOf(n);
        return learnedRowHtml(n.id, esc(n.text),
          '<span class="pd-ntag k-' + kind + '">' + esc(pdT(NOTE_KIND_KEY[kind])) + "</span>" +
          '<span class="pd-nsrc' + (n.source === "owner" ? " own" : "") + '">' +
            esc(pdT(n.source === "owner" ? "proj.src_owner" : "proj.src_javis")) + "</span>",
          pdT("proj.note_edit"), pdT("proj.note_remove"));
      }).join("") : noMatchHtml()) +
      pagerHtml(sl);
  }

  function paneLearned(p) {
    var info = window.JavisInfo;
    var explain = esc(pdT("proj.learned_info"));
    return '<div class="pd-pane" data-pane="learned">' +
      '<div class="pd-learn-head"><span class="pd-hint">' + esc(pdT("proj.learned_hint")) + "</span>" +
        (info ? info.btn(pdT("info.more")) : "") + "</div>" +
      (info ? info.body(explain) : '<div class="pd-note">' + ic("info") + "<span>" + explain + "</span></div>") +
      listToolsHtml(findHtml("learned", (p.notes || []).length, pdT("proj.find_notes")),
        '<button class="pd-add pd-nadd" type="button">' + ic("plus") + " " + esc(pdT("proj.note_add")) + "</button>") +
      '<div class="pd-list">' + noteRowsHtml(p) + "</div>" +
      '<div class="pd-fmsg pd-nmsg" role="status" hidden></div>' +
      "</div>";
  }

  function noteMsg(text) {
    var box = pdEl && pdEl.querySelector(".pd-nmsg");
    if (!box) return;
    box.hidden = !text;
    box.className = "pd-fmsg pd-nmsg" + (text ? " loi" : "");
    box.textContent = text || "";
  }

  /** Redraw only the list, its tools and the tab counts, from what is already loaded: the search box keeps its focus. */
  function redrawLearned() {
    var pane = pdEl && pdEl.querySelector('[data-pane="learned"]');
    var box = pane && pane.querySelector(".pd-list");
    if (!box) { veDrawer(); return; }
    if (laHocTroLy()) {
      var h = hocHienTai();
      if (!h || h.loi) { veDrawer(); return; }
      box.innerHTML = hocRowsHtml(h);
      syncFind(pane, "learned", h.lessons.length);
      wireHocRows(pane);
    } else {
      if (!projChiTiet) { veDrawer(); return; }
      box.innerHTML = noteRowsHtml(projChiTiet);
      syncFind(pane, "learned", (projChiTiet.notes || []).length);
      wireNoteRows(pane);
    }
    wireListTools(box, "learned", redrawLearned);
    veSoTab();
  }

  /** Reload the project, then redraw the list. */
  async function reloadNotes() {
    await napProjChiTiet((projChiTiet || {}).id || "");
    redrawLearned();
  }

  function wireNoteRows(pane) {
    var notes = (projChiTiet || {}).notes || [];
    pane.querySelectorAll(".pd-nrow").forEach(function (row) {
      var n = notes.filter(function (x) { return x.id === row.dataset.id; })[0];
      if (!n) return;
      row.querySelector(".pd-nbody").onclick = function () { editNote(n); };
      row.querySelector(".pd-nedit").onclick = function () { editNote(n); };
      row.querySelector(".pd-ndel").onclick = function () { removeNote(n); };
    });
    pane.querySelectorAll(".pd-chip").forEach(function (b) {
      b.onclick = function () { var v = listView("learned"); v.kind = b.dataset.kind || ""; v.page = 0; redrawLearned(); };
    });
  }

  function wireLearned() {
    var pane = pdEl.querySelector('[data-pane="learned"]');
    if (!pane) return;
    wireNoteRows(pane);
    wireListTools(pane, "learned", redrawLearned);
    pane.querySelector(".pd-nadd").onclick = function () { addNote(); };
  }

  function noteUrl(suffix) {
    return "/projects/" + encodeURIComponent((projChiTiet || {}).id || "") + "/notes" + (suffix || "");
  }

  async function addNote() {
    var v = listView("learned");
    var saved = await editText({
      title: pdT("proj.note_add"), value: "", max: PROJ_NOTE_MAX, placeholder: pdT("proj.note_ph"),
      kinds: noteKinds(), kind: v.kind || "fact", kindLabel: pdT("proj.note_kind"), saveLabel: pdT("proj.add"),
      save: async function (text, kind) {
        var r = await post(noteUrl(""), { text: text, kind: kind || "fact" });
        return r && r.ok ? "" : errText("proj.err_note", r);
      },
    });
    if (!saved) return;
    // The new note is the owner's, so it sits at the top of the list: show page one, with no search hiding it.
    v.page = 0; v.q = "";
    var inp = pdEl && pdEl.querySelector('[data-pane="learned"] .pd-find-in');
    if (inp) inp.value = "";
    noteMsg("");
    await reloadNotes();
  }

  async function editNote(n) {
    var saved = await editText({
      title: pdT("proj.note_edit"), value: n.text || "", max: PROJ_NOTE_MAX, placeholder: pdT("proj.note_ph"),
      kinds: noteKinds(), kind: noteKindOf(n), kindLabel: pdT("proj.note_kind"),
      save: async function (text, kind) {
        var fields = { text: text };
        if (kind && kind !== noteKindOf(n)) fields.kind = kind;
        var r = await post(noteUrl("/" + encodeURIComponent(n.id) + "/update"), fields);
        return r && r.ok ? "" : errText("proj.err_note", r);
      },
    });
    if (!saved) return;
    noteMsg("");
    await reloadNotes();
  }

  async function removeNote(n) {
    if (!confirm(pdT("proj.confirm_remove_note"))) return;
    await post(noteUrl("/" + encodeURIComponent(n.id) + "/delete"), {});
    await reloadNotes();
  }

  // ── Tab "Đã học" of an ASSISTANT (2026-11-16) ─────────────────────────────────
  // Owner, 16/11/2026: bring the project's self-learning into the Cộng sự page. An assistant already learns lessons on
  // its own (JAVIS_LESSON); this tab shows the ones it uses and lets the owner edit, remove and add, like the project
  // tab above. The server reads the same store the prompt reads (server/agent_learned.py), so the list is what the
  // assistant really uses. No scopes to pick and no promote button: that is what the owner removed in 0.190.0.
  // 2026-11-19: same pages, search and edit box as the project tab.
  var agentHoc = null;       // {slug, lessons, loi} of the assistant whose Learned tab is showing
  var hocDangNap = null;     // {slug, p}: one load per assistant at a time
  var AGENT_LESSON_MAX = 300;
  // "customers" (2026-11-30): taught from the inbox, used only when the assistant answers customers.
  var HOC_WHERE_KEY = { all: "ags.where_all", dm: "ags.where_dm", team: "ags.where_team", customers: "ags.where_customers" };
  var HOC_SRC_KEY = { owner: "ags.src_owner", learnt: "ags.src_learnt", legacy: "ags.src_legacy" };

  /** The drawer is about an assistant: its own drawer, or a chat of it opened from the Cộng sự page. */
  function laHocTroLy() { return pdLaAgent() || (pdLaCuoc() && !!pdCongSu); }
  function slugHoc() { return pdLaAgent() ? ((agentTS || {}).slug || "") : pdCongSu ? pdCongSu.slug : ""; }
  function hocHienTai() { return agentHoc && agentHoc.slug === slugHoc() ? agentHoc : null; }
  function soBaiHoc() { var h = hocHienTai(); return h && !h.loi ? h.lessons.length : 0; }

  function napHoc(slug) {
    if (hocDangNap && hocDangNap.slug === slug) return hocDangNap.p;
    var p = (async function () {
      var out;
      try {
        var d = await (await fetch("/agents/" + encodeURIComponent(slug) + "/learned?brain=" +
                                   encodeURIComponent(brain()))).json();
        out = (d && d.ok) ? { slug: slug, lessons: d.lessons || [], memory: d.memory || null }
                          : { slug: slug, lessons: [], loi: true };
      } catch (e) { out = { slug: slug, lessons: [], loi: true }; }
      agentHoc = out;
      if (hocDangNap && hocDangNap.p === p) hocDangNap = null;
    })();
    hocDangNap = { slug: slug, p: p };
    return p;
  }

  /** Load the lessons in the background; then the tab count, and the list when the tab is open, follow. */
  function napHocVaVe(slug) {
    if (!slug) return;
    napHoc(slug).then(function () {
      if (!pdEl || slugHoc() !== slug || !laHocTroLy()) return;
      if (projTab === "learned") veDrawer(); else veSoTab();
    });
  }

  function hocRowsHtml(h) {
    if (!h.lessons.length) return '<div class="pd-empty">' + esc(pdT("ags.learned_empty")) + "</div>";
    var v = listView("learned");
    var shown = h.lessons.filter(function (n) { return matchesQuery(v.q, [n.text]); });
    var sl = pageSlice(shown.length, v.page);
    v.page = sl.page;
    if (!shown.length) return noMatchHtml();
    return shown.slice(sl.from, sl.to).map(function (n) {
      var meta = '<span class="pd-nsrc' + (n.source === "owner" ? " own" : "") + '">' +
        esc(pdT(HOC_SRC_KEY[n.source] || "ags.src_learnt")) + "</span>" +
        (n.source === "legacy" ? "" : '<span class="pd-nsrc">' + esc(pdT(HOC_WHERE_KEY[n.where] || "ags.where_all")) + "</span>");
      return learnedRowHtml(n.id, esc(n.text), meta, pdT("ags.lesson_edit"), pdT("ags.lesson_remove"));
    }).join("") + pagerHtml(sl);
  }

  function paneHocTroLy() {
    var h = hocHienTai();
    if (!h) return '<div class="pd-empty pg-loading">' + esc(pdT("proj.loading")) + "…</div>";
    if (h.loi) return '<div class="pd-empty">' + esc(pdT("ags.err_learned")) + "</div>";
    var info = window.JavisInfo;
    var explain = esc(pdT("ags.learned_info"));
    return '<div class="pd-pane" data-pane="learned">' +
      '<div class="pd-learn-head"><span class="pd-hint">' + esc(pdT("ags.learned_hint")) + "</span>" +
        (info ? info.btn(pdT("info.more")) : "") + "</div>" +
      (info ? info.body(explain) : '<div class="pd-note">' + ic("info") + "<span>" + explain + "</span></div>") +
      (window.JavisMemStrip ? window.JavisMemStrip(h.memory) : "") +
      listToolsHtml(findHtml("learned", h.lessons.length, pdT("proj.find_notes")),
        '<button class="pd-add pd-nadd" type="button">' + ic("plus") + " " + esc(pdT("ags.lesson_add")) + "</button>") +
      '<div class="pd-list">' + hocRowsHtml(h) + "</div>" +
      '<div class="pd-fmsg pd-nmsg" role="status" hidden></div>' +
      "</div>";
  }

  function wireHocRows(pane) {
    var h = hocHienTai();
    if (!h) return;
    pane.querySelectorAll(".pd-nrow").forEach(function (row) {
      var n = h.lessons.filter(function (x) { return x.id === row.dataset.id; })[0];
      if (!n) return;
      row.querySelector(".pd-nbody").onclick = function () { suaBaiHoc(n); };
      row.querySelector(".pd-nedit").onclick = function () { suaBaiHoc(n); };
      row.querySelector(".pd-ndel").onclick = function () { xoaBaiHoc(n); };
    });
  }

  function wireHocTroLy() {
    var pane = pdEl.querySelector('[data-pane="learned"]');
    if (!pane) return;
    wireHocRows(pane);
    wireListTools(pane, "learned", redrawLearned);
    pane.querySelector(".pd-nadd").onclick = function () { themBaiHoc(); };
  }

  function hocUrl(suffix) { return "/agents/" + encodeURIComponent(slugHoc()) + "/learned" + (suffix || ""); }
  function hocLoi(r) { noteMsg(errText("ags.err_lesson", r)); }

  /** Reload, then redraw only the list and the tab count. */
  async function napLaiHoc() {
    await napHoc(slugHoc());
    redrawLearned();
  }

  async function themBaiHoc() {
    var saved = await editText({
      title: pdT("ags.lesson_add"), value: "", max: AGENT_LESSON_MAX, placeholder: pdT("ags.lesson_ph"),
      saveLabel: pdT("proj.add"),
      save: async function (text) {
        var r = await post(hocUrl(""), { text: text, brain: brain() });
        return r && r.ok ? "" : errText("ags.err_lesson", r);
      },
    });
    if (!saved) return;
    var v = listView("learned");
    v.page = 0; v.q = "";
    var inp = pdEl && pdEl.querySelector('[data-pane="learned"] .pd-find-in');
    if (inp) inp.value = "";
    noteMsg("");
    await napLaiHoc();
  }

  async function suaBaiHoc(n) {
    var saved = await editText({
      title: pdT("ags.lesson_edit"), value: n.text || "", max: AGENT_LESSON_MAX, placeholder: pdT("ags.lesson_ph"),
      save: async function (text) {
        var r = await post(hocUrl("/" + encodeURIComponent(n.id) + "/update"), { text: text, brain: brain() });
        return r && r.ok ? "" : errText("ags.err_lesson", r);
      },
    });
    if (!saved) return;
    noteMsg("");
    await napLaiHoc();
  }

  async function xoaBaiHoc(n) {
    if (!confirm(pdT("ags.confirm_remove_lesson"))) return;
    var r = await post(hocUrl("/" + encodeURIComponent(n.id) + "/delete"), { brain: brain() });
    if (!r || !r.ok) { hocLoi(r); return; }
    await napLaiHoc();
  }

  /** One line saying what an attached file or link holds. Javis writes it when it attaches or reads the document;
   *  the owner can write or fix it here, in the same edit box as a note. Empty removes it. A project and an assistant
   *  keep one; a plain chat does not. */
  async function editAssetDescription(m, isFile) {
    var saved = await editText({
      title: pdT("proj.desc_edit"), value: m.description || "", max: ASSET_DESC_MAX, placeholder: pdT("proj.desc_ph"),
      hint: m.label || m.name || m.url || m.path || "", allowEmpty: true,
      save: async function (text) {
        // pdApi() + "/describe": /projects/<id>/describe or /agents/<slug>/assets/describe (pdPost adds the brain).
        var r = await pdPost("/describe", { kind: isFile ? "file" : "link", ref: isFile ? m.path : m.url,
                                           description: text });
        return r && r.ok ? "" : errText("proj.err_desc", r);
      },
    });
    if (!saved) return;
    await napLaiChiTiet();
    veLaiDanhSach();
  }

  // ── Tab File ─────────────────────────────────────────────────────────────────
  // Trả về TÊN icon, không phải chuỗi <svg>: chỗ gọi lo dữ liệu, chỗ vẽ mới gọi ic().
  function icoFile(ten) {
    var e = (String(ten).split(".").pop() || "").toLowerCase();
    if (["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp"].indexOf(e) >= 0) return "image";
    if (["md", "txt", "csv", "json", "yaml", "yml", "log"].indexOf(e) >= 0) return "file-text";
    return "file";
  }

  // 2026-11-12 (owner: "chọn được cả thư mục"): a row whose stored path ends in "/" is a whole folder. The server
  // marks the rows of a chat with `dir`; project and agent rows come back as stored, so the slash is read here.
  function isFolderRow(f) { return !!(f && (f.dir || /\/$/.test(String(f.path || "")))); }
  function folderPath(p) { return String(p == null ? "" : p).replace(/\/+$/, "") + "/"; }

  /** Nút CHÉP ĐƯỜNG DẪN của một hàng. Có ở MỌI hàng, kể cả hàng tự dò và hàng file đã mất:
   *  chủ dự án hay cần đúng chuỗi đường dẫn để dán sang chỗ khác làm tiếp, và với file đã đổi
   *  chỗ thì đường dẫn CŨ chính là thứ cần chép đi tra. Đường dẫn nằm sẵn ở dòng mô tả nhưng
   *  dòng đó cắt đuôi bằng ba chấm, nên bôi đen bằng chuột là chép thiếu.
   *  `o.sao` là chuỗi sẽ chép (đường dẫn file, hoặc URL với hàng link). */
  function nutSao(o) {
    if (!o.sao) return "";
    var title = o.saoTitle || pdT("common.copy_path");
    return '<button class="pd-row-act pd-sao" type="button" data-sao="' + esc(o.sao) + '" title="' +
      esc(title + ": " + o.sao) + '">' + ic("copy") + "</button>";
  }

  function hangMuc(o) {
    // Hàng TỰ DÒ (chỉ có ở chế độ cuộc): Javis suy ra từ tin nhắn chứ không phải một bản ghi,
    // nên không có id để gỡ hay ghim. Vẫn mở ra đọc được - đó mới là việc chính của nó.
    if (o.tuDong) {
      return '<div class="pd-row' + (o.mat ? " mat" : "") + '" data-path="' + esc(o.duong || "") + '">' +
        '<span class="pd-row-ico">' + ic(o.icon) + "</span>" +
        (o.moDuoc
          ? '<button class="pd-row-body mo-duoc" type="button" title="' +
              esc(pdT("proj.open_file")) + '">'
          : '<span class="pd-row-body">') +
          '<span class="pd-row-name">' + (o.tenHtml || esc(o.ten)) + "</span>" +
          '<span class="pd-row-sub">' + (o.subHtml || esc(o.sub || "")) + "</span>" +
        (o.moDuoc ? "</button>" : "</span>") +
        nutSao(o) +
      "</div>";
    }
    return '<div class="pd-row' + (o.mat ? " mat" : "") + '" data-id="' + esc(o.id) + '" data-kind="' +
        (o.kind === "link" ? "link" : "file") + '">' +
        '<span class="pd-row-ico">' + ic(o.icon) + "</span>" +
        // File: cả khối tên+đường dẫn là NÚT mở. Bấm vào tên một tài liệu mà không mở được nó
        // ra đọc là phản xạ bị phụ - danh sách này chính là chỗ người ta đi tìm tài liệu.
        // Link thì phải là <span>: phần mô tả của nó đã là một thẻ <a>, mà <a> lồng trong
        // <button> là HTML sai và trình duyệt nuốt mất cú bấm vào link.
        (o.moDuoc
          ? '<button class="pd-row-body mo-duoc" type="button" title="' +
              esc(o.moTitle || pdT("proj.open_file")) + '">'
          : '<span class="pd-row-body">') +
          '<span class="pd-row-name">' + esc(o.ten) + "</span>" +
          '<span class="pd-row-sub">' + (o.subHtml || esc(o.sub || "")) + "</span>" +
          (o.desc ? '<span class="pd-row-desc">' + esc(o.desc) + "</span>" : "") +
        (o.moDuoc ? "</button>" : "</span>") +
        nutSao(o) +
        (o.descEditable
          ? '<button class="pd-row-act pd-desc' + (o.desc ? " on" : "") + '" type="button" title="' +
              esc(pdT("proj.desc_edit")) + '">' + ic("pencil") + "</button>"
          : "") +
        '<button class="pd-row-act pd-ghim' + (o.pinned ? " on" : "") + '" type="button" title="' +
          esc(o.pinned ? pdT("proj.pin_off") : o.ghimTitle) + '">' + ic("pin") + "</button>" +
        '<button class="pd-row-act pd-go" type="button" title="' + esc(pdT(pdK("remove"))) + '">' +
          ic("x") + "</button>" +
        // Xoá HẲN chỉ có ở file. Link thì gỡ khỏi project đã là xoá, không có bản thứ hai
        // nào ở đâu để mà xoá tiếp.
        (o.xoaDuoc
          ? '<button class="pd-row-act pd-xoa" type="button" title="' +
              esc(pdT("proj.delete_file")) + '">' + ic("trash-2") + "</button>"
          : "") +
      "</div>";
  }

  /** Mở một file của project ra đọc. Đường dẫn lưu theo TRẦN duyệt, đúng thứ JavisOpenNoteAt
   *  nhận, nên gọi thẳng chứ không ghép tiền tố lần nữa. Ba nấc y như chip "file đang mở"
   *  dưới khung chat (app.js reopenPinnedNote): trình sửa đính -> khung sửa bung giữa màn
   *  (điện thoại) -> trang Tệp tin. */
  function moFile(f) {
    if (isFolderRow(f)) { openFolderRow(f); return; }
    var ten = f.name || String(f.path || "").split("/").pop();
    closeProjDrawer();          // trình sửa hiện ra SAU ngăn kéo, không đóng thì che mất
    try {
      if (typeof window.JavisOpenNoteAt === "function" && window.JavisOpenNoteAt(f.path, ten)) return;
    } catch (e) {}
    if (typeof window.JavisEditFile === "function") { window.JavisEditFile(f.path); return; }
    if (typeof window.JavisOpenFiles === "function") window.JavisOpenFiles(f.path);
  }

  /** A folder row opens on the Files page. That page takes a path relative to the BRAIN root, while project and agent
   *  rows are stored relative to the browse ceiling, which may sit above the brain (localhost): the brain's own
   *  prefix (`home` of /files/list) is taken off first. Chat rows already carry `brain_path`. */
  async function openFolderRow(f) {
    var duong = String(f.brain_path || f.path || "");
    closeProjDrawer();
    if (!f.brain_path) {
      try {
        var d = await (await fetch("/files/list?brain=" + encodeURIComponent(brain()))).json();
        var home = d && d.home ? String(d.home).replace(/\/+$/, "") + "/" : "";
        if (home && duong.indexOf(home) === 0) duong = duong.slice(home.length);
      } catch (e) {}
    }
    if (typeof window.JavisOpenFiles === "function") window.JavisOpenFiles(folderPath(duong));
  }

  function linkAnchor(l) {
    return '<a href="' + esc(l.url) + '" target="_blank" rel="noopener noreferrer">' + esc(l.url) + "</a>";
  }

  /** Files, folders and links in ONE list (owner 13/11/2026: "gom File & Link vào 1 chỗ để tiết kiệm diện tích ... chỉ
   *  cần có biểu tượng riêng để phân biệt file, link, folder"). Pinned rows first, then the rest, files before links
   *  inside each group; in a chat, what Javis spotted in the messages comes last. */
  function dsFileHtml(p) {
    var fs = p.files || [], ls = p.links || [];
    var laCuoc = pdLaCuoc();
    // A one-line description (what the document holds) reaches the prompt of a project and of an assistant, so only
    // there can it be written. A plain chat keeps none.
    var descOk = pdCheDo === "project" || pdCheDo === "agent";
    // Chế độ cuộc: thứ người dùng GẮN TAY (có id) đứng trên, thứ Javis tự dò ra đứng dưới.
    var tay = function (x) { return !laCuoc || x.manual; };
    var veFile = function (f) {
      // Ở chế độ cuộc, file đã dời/đổi tên vẫn ở lại danh sách - chỉ mờ đi và nói rõ. Im lặng
      // bỏ đi thì người dùng tưởng thao tác gắn của mình bị nuốt.
      var con = !laCuoc || f.exists !== false;
      var dir = isFolderRow(f);
      return hangMuc({ id: f.id, kind: "file", ten: f.label || f.name || f.path,
                       sub: con ? (laCuoc ? (f.brain_path || f.path) : f.path) : pdT("cts.file_gone"),
                       // Chép đường dẫn TRONG BRAIN (brain_path), không phải đường dẫn tuyệt
                       // đối trên máy chủ: đó mới là chuỗi mọi nơi khác của Javis nhận vào.
                       sao: f.brain_path || f.path,
                       // A folder: its own icon, a pin that loads its file list, and NO "delete from the brain"
                       // button: one tap here must never remove a whole folder from disk.
                       icon: dir ? "folder" : f.image ? "image" : icoFile(f.name || f.path), pinned: !!f.pinned,
                       ghimTitle: pdT(dir ? "proj.pin_on_dir" : "proj.pin_on"),
                       moTitle: dir ? pdT("proj.open_dir") : "",
                       desc: f.description || "", descEditable: descOk,
                       moDuoc: con, xoaDuoc: con && !dir, mat: !con });
    };
    var veLink = function (l) {
      return hangMuc({ id: l.id, kind: "link", ten: l.label || l.url, icon: "link", pinned: !!l.pinned,
                       ghimTitle: pdT("proj.pin_link_on"), subHtml: linkAnchor(l),
                       desc: l.description || "", descEditable: descOk,
                       sao: l.url, saoTitle: pdT("common.copy_link") });
    };
    var veTuDongFile = function (f) {
      return hangMuc({ tuDong: true, duong: f.path, ten: f.label || f.name,
                       sub: f.exists ? f.brain_path : pdT("cts.file_gone"),
                       sao: f.brain_path || f.path,
                       icon: f.image ? "image" : icoFile(f.name),
                       moDuoc: !!f.exists, mat: !f.exists });
    };
    var veTuDongLink = function (l) {
      return hangMuc({ tuDong: true, icon: "link", tenHtml: linkAnchor(l),
                       sub: l.vai === "user" ? pdT("cts.from_you") : pdT("cts.from_javis"),
                       sao: l.url, saoTitle: pdT("common.copy_link") });
    };
    var v = listView("files");
    var repoHtml = dsRepoHtml(p);
    if (!fs.length && !ls.length) return repoHtml || '<div class="pd-empty">' + esc(pdT(pdK("files_empty"))) + "</div>";
    // Every row in display order, each with the group it sits in. The search and the page cut this ONE list, and a
    // group's title is drawn again at the top of a page that starts inside it, so page two still says what it shows.
    var fileWords = function (f) { return [f.label, f.name, f.path, f.brain_path, f.description]; };
    var linkWords = function (l) { return [l.label, l.url, l.description]; };
    var hang = fs.filter(tay).map(function (f) {
      return { id: f.id, pinned: !!f.pinned, words: fileWords(f), html: function () { return veFile(f); } };
    }).concat(ls.filter(tay).map(function (l) {
      return { id: l.id, pinned: !!l.pinned, words: linkWords(l), html: function () { return veLink(l); } };
    }));
    var ghim = hang.filter(function (h) { return h.pinned; });
    var thuong = hang.filter(function (h) { return !h.pinned; });
    var nhomThuong = ghim.length || laCuoc ? pdT(laCuoc ? "cts.added_group" : "proj.other_group") : "";
    var all = ghim.map(function (h) { h.group = pdT("proj.pinned_group"); return h; })
      .concat(thuong.map(function (h) { h.group = nhomThuong; return h; }))
      .concat(fs.filter(function (f) { return !tay(f); }).map(function (f) {
        return { group: pdT("cts.auto_group"), words: fileWords(f), html: function () { return veTuDongFile(f); } };
      }))
      .concat(ls.filter(function (l) { return !tay(l); }).map(function (l) {
        return { group: pdT("cts.auto_group"), words: linkWords(l), html: function () { return veTuDongLink(l); } };
      }));
    var shown = all.filter(function (h) { return matchesQuery(v.q, h.words); });
    fileOrder = shown.map(function (h) { return h.id || ""; });
    var sl = pageSlice(shown.length, v.page);
    v.page = sl.page;
    if (!shown.length) return repoHtml || noMatchHtml();
    var ds = "", nhom = null;
    shown.slice(sl.from, sl.to).forEach(function (h) {
      if (h.group !== nhom) { nhom = h.group; if (nhom) ds += nhomHtml(nhom); }
      ds += h.html();
    });
    return (sl.page === 0 ? repoHtml : "") + ds + pagerHtml(sl);
  }

  /** Ids of the document rows the search lets through, in display order: nhayHang turns to the page of a row. */
  var fileOrder = [];
  function fileCount(p) {
    p = p || {};
    return (p.files || []).length + (p.links || []).length;
  }

  function nhomHtml(nhan) { return '<div class="pd-group">' + esc(nhan) + "</div>"; }

  // ── GitHub repos of a project or an assistant (2026-11-15) ───────────────────
  // Owner: "ở chức năng project cũng có khả năng thêm repo để dễ dàng tạo các dự án code, hoặc cả trong tài liệu của
  // agent". The list sits on top of the documents; each chat of the project (or with the assistant) gets every repo
  // on its next turn, on the chat's own branch (server: github_repos.seed_session). The picker is the Team chat's one
  // (team-github.js), saving to `<pdApi()>/repos` instead of a chat.
  function repoLogo() {
    var G = window.JavisGithubRepos;
    return G && G.logo ? G.logo : ic("git-branch");
  }
  function repoNames(p) { return ((p || {}).repos || []).map(function (r) { return r.full_name; }).filter(Boolean); }

  function dsRepoHtml(p) {
    // The documents search also filters the repos, so a query never leaves an unrelated repo on top.
    var q = listView("files").q;
    var names = (pdCoRepo() ? repoNames(p) : []).filter(function (n) { return matchesQuery(q, [n]); });
    if (!names.length) return "";
    return nhomHtml(pdT("proj.repos_group")) + names.map(function (n) {
      var parts = String(n).split("/");
      return '<div class="pd-row pd-repo-row" data-kind="repo" data-repo="' + esc(n) + '">' +
        '<span class="pd-row-ico">' + repoLogo() + "</span>" +
        '<span class="pd-row-body"><span class="pd-row-name">' + esc(parts[1] || n) + "</span>" +
          '<span class="pd-row-sub">' + esc(parts[0]) + "</span></span>" +
        '<button class="pd-row-act pd-go pd-repo-x" type="button" title="' + esc(pdT(pdK("repo_remove"))) + '">' +
          ic("x") + "</button></div>";
    }).join("");
  }

  /** Save the repo list of the project or assistant on screen. Returns the server's answer. */
  async function luuRepos(names) {
    var r = await pdPost("/repos", { repos: (names || []).join(",") });
    // post() answers {error} on a network failure and a 404 has no `ok`: both are failures for the picker, which
    // only treats `ok === false` as one.
    if (!r || !r.ok) return { ok: false, error: (r && r.error) || "" };
    var p = pdDuLieu();
    if (p) p.repos = r.repos || [];
    return r;
  }

  function noiRepo(pane) {
    pane.querySelectorAll(".pd-repo-x").forEach(function (b) {
      b.onclick = async function () {
        var row = b.closest(".pd-repo-row"), n = row && row.dataset.repo;
        if (!n) return;
        b.disabled = true;
        var r = await luuRepos(repoNames(pdDuLieu()).filter(function (x) { return x !== n; }));
        if (!r || !r.ok) { b.disabled = false; alert(pdT("proj.err_repo") + ((r && r.error) ? ": " + r.error : "")); return; }
        // The picker, when open, keeps its own ticks: redraw it so the repo just removed is unticked there too.
        veDrawer();
      };
    });
  }

  async function moRepoPicker(pane) {
    var box = pane.querySelector(".pd-repo-box");
    if (!box) return;
    // team-github.js rides in the lazy "teams" group (nap-cham.js): the chat page may not have it yet.
    if (!window.JavisTeamGithub && window.JavisNapCham) {
      box.innerHTML = '<div class="pd-empty pg-loading">' + esc(pdT("proj.loading")) + "…</div>";
      try { await window.JavisNapCham.cho("teams"); } catch (e) {}
    }
    if (!box.isConnected) return;
    if (!window.JavisTeamGithub) { box.innerHTML = '<div class="pd-empty">' + esc(pdT("proj.err_repo")) + "</div>"; return; }
    window.JavisTeamGithub.panel(box, {
      brain: brain,
      current: function () { return repoNames(pdDuLieu()); },
      save: luuRepos,
      // Only the list above and the tab count: redrawing the whole drawer would rebuild the picker under the finger.
      changed: function () { veLaiDanhSach(); },
      close: function () { pdFormFile = false; veDrawer(); },
      connections: function () { try { window.Alpine.store("nav").go("mcp"); } catch (e) { location.hash = "#p=mcp"; } },
    });
  }

  /** Có hàng nào GHIM được không (tức là có nút ghim để mà giải thích)? Chế độ cuộc lúc chưa
   *  gắn gì thì chưa có, và bày sẵn chú thích ghim ở đó là hai đoạn chữ nhỏ chồng nhau ngay
   *  lần mở đầu tiên. Project thì luôn có, vì mọi file trong đó đều gắn tay. */
  function coGhimDuoc(p) {
    if (!pdLaCuoc()) return true;
    return ((p || {}).files || []).some(function (f) { return f.manual; });
  }

  function paneFile(p) {
    // Danh sách nằm trong hộp RIÊNG (.pd-list) để thêm xong chỉ vẽ lại nó. Vẽ lại cả khung là
    // form tìm kiếm dựng lại từ đầu: mất chữ đã gõ, mất kết quả, muốn thêm file thứ hai phải
    // gõ lại từ đầu - đúng lỗi chủ repo báo 01/09.
    return '<div class="pd-pane" data-pane="files">' +
      listToolsHtml(findHtml("files", fileCount(p), pdT("proj.find_docs")),
        '<button class="pd-add" type="button">' + ic("plus") + " " + esc(pdT("proj.add_doc")) + "</button>") +
      (pdFormFile ? formFile() : "") +
      '<div class="pd-list">' + dsFileHtml(p) + "</div>" +
      (coGhimDuoc(p)
        ? '<div class="pd-note">' + ic("info") + "<span>" + esc(pdT(pdK("pin_note"))) + "</span></div>"
        : "") +
      ghiChuCuoi() +
      "</div>";
  }

  /** Vẽ lại RIÊNG danh sách + số trên tab, giữ nguyên form tìm kiếm đang mở. */
  function veLaiDanhSach() {
    var p = pdDuLieu();
    if (!pdEl || !p) return;
    var pane = pdEl.querySelector('[data-pane="files"]');
    var box = pane && pane.querySelector(".pd-list");
    if (!box) { veDrawer(); return; }
    box.innerHTML = dsFileHtml(p);
    syncFind(pane, "files", fileCount(p));
    noiHang(pane);
    wireListTools(box, "files", veLaiDanhSach);
    veSoTab();
  }

  function veSoTab() {
    // The counts come from the tab list itself (tabsHienTai), so a new tab cannot shift them out of place.
    var dem = tabsHienTai().map(function (t) { return t.n || ""; });
    pdEl.querySelectorAll(".pd-tab").forEach(function (b, i) {
      var n = b.querySelector(".pd-tab-n");
      if (!dem[i]) { if (n) n.remove(); return; }
      if (n) { n.textContent = String(dem[i]); return; }
      b.insertAdjacentHTML("beforeend", ' <span class="pd-tab-n">' + dem[i] + "</span>");
    });
  }

  /** Gắn hành vi cho từng hàng trong danh sách. Dùng chung cho lần vẽ đầu và mọi lần vẽ lại. */
  function noiHang(pane) {
    var p = pdDuLieu() || {};
    noiRepo(pane);
    pane.querySelectorAll(".pd-row").forEach(function (row) {
      if (row.dataset.kind === "repo") return;       // wired by noiRepo
      var laFile = row.dataset.kind !== "link";
      // Nút chép nối TRƯỚC nhánh rẽ bên dưới: hàng tự dò cũng có nút này, mà nhánh đó thoát
      // sớm nên nối sau là hàng tự dò có nút bấm không ăn.
      var sao = row.querySelector(".pd-sao");
      if (sao) sao.onclick = function (ev) {
        ev.stopPropagation();
        if (window.JavisCopy) window.JavisCopy(sao.dataset.sao, sao);
      };
      // Hàng TỰ DÒ chỉ mang đường dẫn, không có bản ghi nào phía sau để gỡ hay ghim.
      if (!row.dataset.id) {
        var mo = row.querySelector(".pd-row-body.mo-duoc");
        if (mo) mo.onclick = function () { moFile({ path: row.dataset.path }); };
        return;
      }
      var ds = laFile ? (p.files || []) : (p.links || []);
      var m = ds.filter(function (x) { return x.id === row.dataset.id; })[0];
      if (!m) return;
      var moBtn = row.querySelector(".pd-row-body.mo-duoc");
      if (moBtn) moBtn.onclick = function () { moFile(m); };
      var descBtn = row.querySelector(".pd-desc");
      if (descBtn) descBtn.onclick = function () { editAssetDescription(m, laFile); };
      row.querySelector(".pd-ghim").onclick = function () { laFile ? ghimFile(m) : ghimLink(m); };
      row.querySelector(".pd-go").onclick = function () { laFile ? goFile(m) : goLink(m); };
      var xoa = row.querySelector(".pd-xoa");
      if (xoa) xoa.onclick = function () { xoaHanFile(m); };
    });
  }

  function formFile() {
    return '<div class="pd-form">' +
      '<div class="pd-modes' + (pdCoRepo() ? " four" : "") + '">' +
        '<button class="pd-mode' + (pdFileMode === "search" ? " on" : "") + '" data-mode="search" type="button">' +
          ic("search") + " " + esc(pdT("proj.mode_search")) + "</button>" +
        '<button class="pd-mode' + (pdFileMode === "upload" ? " on" : "") + '" data-mode="upload" type="button">' +
          ic("upload-cloud") + " " + esc(pdT("proj.mode_upload")) + "</button>" +
        '<button class="pd-mode' + (pdFileMode === "link" ? " on" : "") + '" data-mode="link" type="button">' +
          ic("link") + " " + esc(pdT("proj.mode_link")) + "</button>" +
        (pdCoRepo()
          ? '<button class="pd-mode' + (pdFileMode === "repo" ? " on" : "") + '" data-mode="repo" type="button">' +
              repoLogo() + " " + esc(pdT("proj.mode_repo")) + "</button>"
          : "") +
      "</div>" +
      (pdFileMode === "repo" && pdCoRepo()
        ? '<div class="pd-repo-box"></div>' +
          '<div class="pd-note pd-up-note">' + ic("info") + "<span>" + esc(pdT(pdK("repo_note"))) + "</span></div>"
        : pdFileMode === "search"
        ? '<input class="pd-in pd-fsearch" placeholder="' + esc(pdT("proj.search_ph")) + '">' +
          '<div class="pd-results"><div class="pd-empty">' + esc(pdT("proj.search_hint")) + "</div></div>"
        : pdFileMode === "link"
        ? '<input class="pd-in pd-lurl" placeholder="' + esc(pdT("proj.link_url_ph")) + '">' +
          '<input class="pd-in pd-llabel" placeholder="' + esc(pdT("proj.link_label_ph")) + '">' +
          '<div class="pd-fmsg" role="status" hidden></div>' +
          '<div class="pd-frow">' +
            '<button class="pd-ok" type="button">' + esc(pdT("proj.add")) + "</button>" +
            '<button class="pd-huy" type="button">' + esc(pdT("proj.cancel")) + "</button>" +
          "</div>" +
          '<div class="pd-note pd-up-note">' + ic("info") + "<span>" + esc(pdT("proj.link_note")) + "</span></div>"
        : '<input type="file" class="pd-file" multiple hidden>' +
          '<button class="pd-drop" type="button">' + ic("upload-cloud") + " " + esc(pdT("proj.dropzone")) + "</button>" +
          '<div class="pd-note pd-up-note">' + ic("info") + "<span>" + esc(pdT("proj.upload_dest")) + "</span></div>") +
      "</div>";
  }

  function noiFile() {
    var pane = pdEl.querySelector('[data-pane="files"]');
    if (!pane) return;
    pane.querySelector(".pd-add").onclick = function () { pdFormFile = !pdFormFile; veDrawer(); };
    noiHang(pane);
    wireListTools(pane, "files", veLaiDanhSach);
    pane.querySelectorAll(".pd-mode").forEach(function (b) {
      b.onclick = function () { pdFileMode = b.dataset.mode; veDrawer(); };
    });
    if (pdFormFile && pdFileMode === "repo" && pdCoRepo()) moRepoPicker(pane);
    noiFormLink(pane);
    var o = pane.querySelector(".pd-fsearch");
    if (o) {
      o.focus();
      var timer = null;
      o.oninput = function () {
        clearTimeout(timer);
        var q = o.value.trim();
        timer = setTimeout(function () { timFile(q, pane); }, 280);
      };
    }
    var drop = pane.querySelector(".pd-drop");
    var inp = pane.querySelector(".pd-file");
    if (drop && inp) {
      // Kéo-thả do CẢ tấm ngăn kéo lo (noiThaFile), nút này chỉ còn việc mở hộp chọn file.
      // Để hai chỗ cùng bắt drop là thả trúng nút thì tải lên hai lần.
      drop.onclick = function () { inp.click(); };
      inp.onchange = function () {
        if (inp.files && inp.files.length) taiLenNhieu(inp.files, drop);
        inp.value = "";           // chọn lại đúng file vừa chọn vẫn phải nổ onchange
      };
    }
  }

  async function timFile(q, pane) {
    var box = pane.querySelector(".pd-results");
    if (!box) return;
    if (!q) { box.innerHTML = '<div class="pd-empty">' + esc(pdT("proj.search_hint")) + "</div>"; return; }
    box.innerHTML = '<div class="pd-empty">' + esc(pdT("proj.searching")) + "…</div>";
    var items = [];
    try {
      // include_dirs (2026-11-12): folders whose name matches are offered too, so a whole folder can be added.
      var d = await (await fetch("/files/search?brain=" + encodeURIComponent(brain()) +
                                 "&mode=name&include_dirs=true&limit=20&q=" + encodeURIComponent(q))).json();
      items = d.items || [];
    } catch (e) {}
    if (!items.length) { box.innerHTML = '<div class="pd-empty">' + esc(pdT("proj.search_none")) + "</div>"; return; }
    box.innerHTML = items.map(function (it) {
      // A folder goes by its path with a trailing "/": the same spelling the server stores, so the Add / Remove
      // button below finds the row again.
      var dir = it.type === "dir", duong = dir ? folderPath(it.path) : it.path;
      return '<div class="pd-res" data-path="' + esc(duong) + '" data-name="' + esc(it.name) + '">' +
        '<span class="pd-res-ico">' + ic(dir ? "folder" : icoFile(it.name)) + "</span>" +
        '<span class="pd-res-n"><b>' + esc(it.name) + "</b><i>" + esc(duong) + "</i></span>" +
        '<button class="pd-res-add" type="button"></button></div>';
    }).join("");
    veNutKetQua();
  }

  /** Nút bên phải mỗi kết quả tìm kiếm: chưa có thì "Thêm", có rồi thì "Gỡ".
   *
   *  Trước đây file đã thêm hiện chữ "Đã thêm" và tắt nút, nên muốn bỏ một file vừa thêm
   *  nhầm là phải đóng form, tìm nó trong danh sách trên, rồi mới gỡ. Chủ repo báo 03/09:
   *  thêm và gỡ nên nằm ngay tại chỗ tìm. Trạng thái luôn ĐỌC LẠI từ dữ liệu đang mở nên gọi
   *  hàm này sau mỗi lần thêm/gỡ/tải lên là đủ, không cần tìm lại từ server. */
  function veNutKetQua() {
    var p = pdDuLieu();
    var box = pdEl && pdEl.querySelector(".pd-results");
    if (!box || !p) return;
    var theoDuong = {};
    // Chỉ file GẮN TAY mới đối chiếu được: file Javis tự dò ra không có id nên không gỡ được,
    // và người dùng vẫn có quyền gắn tay chính nó để ghim hoặc giữ lại.
    (p.files || []).forEach(function (f) { if (f.id) theoDuong[f.path] = f; });
    box.querySelectorAll(".pd-res").forEach(function (r) {
      var b = r.querySelector(".pd-res-add");
      if (!b) return;
      var f = theoDuong[r.dataset.path];
      b.disabled = false;
      b.classList.toggle("go", !!f);
      b.textContent = f ? pdT("proj.remove_short") : pdT("proj.add");
      b.title = f ? pdT("proj.remove") : "";
      b.onclick = f
        ? function () { goNhanhFile(f, b); }
        : function () { themFile(r.dataset.path, r.dataset.name, b); };
    });
  }

  async function themFile(duong, ten, nut) {
    if (nut) nut.disabled = true;
    var r = await pdPost("/files", { path: duong, name: ten || "" });
    if (!r || !r.ok) {
      alert(pdT("proj.err_add_file") + ": " + ((r && r.error) || ""));
      if (nut) nut.disabled = false;
      return;
    }
    await napLaiChiTiet();
    napLaiChip();
    veLaiDanhSach();          // KHÔNG veDrawer: form tìm kiếm phải sống để thêm file tiếp
    veNutKetQua();
  }

  /** Gỡ khỏi project ngay tại danh sách tìm kiếm: KHÔNG hỏi lại như nút gỡ ở danh sách
   *  trên, vì bấm nhầm thì cái nút vừa bấm đã quay về "Thêm" ngay dưới ngón tay. */
  async function goNhanhFile(f, nut) {
    if (nut) nut.disabled = true;
    await pdPost("/files/" + encodeURIComponent(f.id) + "/delete", {});
    await napLaiChiTiet();
    napLaiChip();
    veLaiDanhSach();
    veNutKetQua();
  }

  /** Tải file của project vào SOURCES, không phải attachments.
   *
   *  attachments/ là VÙNG CACHE: media_gc dọn nó theo tuổi (mặc định 30 ngày) và theo trần
   *  dung lượng. Tài liệu của một project thì ngược lại - nó là thứ người dùng gắn vào để
   *  dùng lâu dài, mất đi là project trỏ vào hư không. Chủ repo báo đúng chuyện này 02/09.
   *
   *  Tên thư mục do SERVER tìm (`folder: "sources"`), không đoán bằng chuỗi cứng: brain có
   *  thể đặt "01 - Sources", và trần duyệt có thể cao hơn gốc brain. Server trả về đúng
   *  đường dẫn đã dùng nên ở đây khỏi ghép lại. */
  async function taiLenNhieu(files, drop) {
    var ds = [].slice.call(files);
    if (!ds.length) return;
    var cu = drop.innerHTML;
    drop.disabled = true;
    var loi = [];
    for (var i = 0; i < ds.length; i++) {
      // Đếm n/tổng chứ không chỉ "Đang tải lên…": thả 10 file thì im lặng một phút là
      // người dùng tưởng treo.
      drop.innerHTML = ic("loader") + " " + esc(pdT("proj.uploading")) + "… " +
                       (i + 1) + "/" + ds.length;
      var e = await taiLenMot(ds[i]);
      if (e) loi.push(ds[i].name + ": " + e);
    }
    drop.disabled = false; drop.innerHTML = cu;
    // Một file hỏng không được làm hỏng cả mẻ: những file kia đã lên rồi, chỉ báo phần trượt.
    if (loi.length) alert(pdT("proj.err_upload") + ":\n" + loi.join("\n"));
  }

  /** Tải một file, trả về chuỗi lỗi ("" là xong). */
  async function taiLenMot(file) {
    var up = null;
    try {
      var fd = new FormData();
      fd.append("file", file); fd.append("brain", brain()); fd.append("folder", "sources");
      up = await (await fetch("/files/upload", { method: "POST", body: fd })).json();
    } catch (e) {}
    if (!up || !up.ok) return (up && up.error) || "?";
    await themFile(up.path, up.name, null);
    return "";
  }

  async function ghimFile(f) {
    await pdPost("/files/" + encodeURIComponent(f.id) + "/pin",
                 { pinned: f.pinned ? "0" : "1" });
    await napLaiChiTiet();
    veLaiDanhSach();
  }

  /** Xoá HẲN file khỏi brain, rồi gỡ luôn khỏi project.
   *
   *  Để lại hàng trong project sau khi file đã biến mất là để lại một dòng trỏ vào hư không:
   *  ghim nó thì prompt nạp rỗng, bấm mở thì báo không thấy file. Hai bước, một cú bấm.
   */
  async function xoaHanFile(f) {
    var ten = f.name || f.path;
    if (!confirm(pdT("proj.confirm_delete_file", { ten: ten }))) return;
    var r = await post("/files/delete", { brain: brain(), path: f.path });
    if (!r || !r.ok) { alert(pdT("proj.err_delete_file") + ": " + ((r && r.error) || "")); return; }
    await pdPost("/files/" + encodeURIComponent(f.id) + "/delete", {});
    await napLaiChiTiet();
    napLaiChip();
    veLaiDanhSach();
  }

  async function goFile(f) {
    if (!confirm(pdT(pdK("confirm_remove_file"), { ten: f.label || f.name || f.path }))) return;
    await pdPost("/files/" + encodeURIComponent(f.id) + "/delete", {});
    await napLaiChiTiet();
    napLaiChip();
    veLaiDanhSach();
  }

  // ── Link: one of the three ways into the documents list (2026-11-13) ─────────────
  function noiFormLink(pane) {
    var u = pane.querySelector(".pd-lurl");
    if (!u) return;
    u.focus();
    var lb = pane.querySelector(".pd-llabel");
    var them = function () { themLink(u.value, lb.value); };
    pane.querySelector(".pd-ok").onclick = them;
    pane.querySelector(".pd-huy").onclick = function () { pdFormFile = false; veDrawer(); };
    [u, lb].forEach(function (o) {
      o.onkeydown = function (e) { if (e.key === "Enter") { e.preventDefault(); them(); } };
      o.oninput = function () { baoFormLink(""); };
    });
  }

  /** Dòng báo ngay trong form link. Trước đây ba đường (ô trống, link đã có, server từ chối)
   *  đều không hiện gì hoặc chỉ một hộp alert: bấm "Thêm" thấy ô URL trống trơn, danh sách
   *  y nguyên, người dùng tưởng nút hỏng (chủ repo báo 25/10). */
  function baoFormLink(chu, loi) {
    var m = pdEl && pdEl.querySelector('[data-pane="files"] .pd-fmsg');
    if (!m) return;
    m.textContent = chu || "";
    m.hidden = !chu;
    m.classList.toggle("loi", !!loi);
  }

  /** Dán "docs.google.com/..." (thiếu https://) là thói quen thường gặp; server chỉ nhận
   *  http/https nên tự thêm thay vì bắt dán lại. Scheme khác (javascript:, file:) giữ nguyên
   *  để server từ chối như cũ. */
  function chuanHoaUrl(u) {
    if (/^[a-z][a-z0-9+.-]*:/i.test(u) && !/^[^\/:]+\.[^\/:]+:\d/.test(u)) return u;
    return /^[^\s\/]+\.[^\s\/]+/.test(u) ? "https://" + u.replace(/^\/+/, "") : u;
  }

  function nhayHang(id) {
    var row = pdEl && pdEl.querySelector('[data-pane="files"] .pd-row[data-id="' + id + '"]');
    if (!row && id) {
      // The row sits on another page, or the search hides it: clear the search, turn to its page, then light it up.
      var v = listView("files");
      if (fileOrder.indexOf(id) < 0 && v.q) {
        v.q = "";
        var inp = pdEl.querySelector('[data-pane="files"] .pd-find-in');
        if (inp) inp.value = "";
        veLaiDanhSach();
      }
      var at = fileOrder.indexOf(id);
      if (at < 0) return;
      v.page = Math.floor(at / LIST_PAGE);
      veLaiDanhSach();
      row = pdEl.querySelector('[data-pane="files"] .pd-row[data-id="' + id + '"]');
    }
    if (!row) return;
    row.classList.remove("nhay");
    void row.offsetWidth;          // khởi động lại animation khi bấm lần nữa
    row.classList.add("nhay");
    if (row.scrollIntoView) row.scrollIntoView({ block: "nearest" });
  }

  async function themLink(url, nhan) {
    var u = chuanHoaUrl((url || "").trim());
    var pane = pdEl && pdEl.querySelector('[data-pane="files"]');
    var o = pane && pane.querySelector(".pd-lurl");
    if (!u) { baoFormLink(pdT("proj.link_need_url"), true); if (o) o.focus(); return; }
    var co = ((pdDuLieu() || {}).links || []).filter(function (l) { return l.manual !== false && l.url === u; })[0];
    if (co) {
      baoFormLink(pdT("proj.link_dup", { ten: co.label || co.url }), false);
      nhayHang(co.id);
      return;
    }
    var r = await pdPost("/links", { url: u, label: (nhan || "").trim() });
    if (!r || !r.ok) { baoFormLink(pdT("proj.err_add_link") + ": " + ((r && r.error) || ""), true); return; }
    await napLaiChiTiet();
    napLaiChip();
    // Giữ form và dọn ô trống thay vì đóng lại: dán link thứ hai là chuyện thường, cùng lý do
    // với ô tìm file. Con trỏ về ô URL để dán tiếp là xong.
    veLaiDanhSach();
    var pane = pdEl.querySelector('[data-pane="files"]');
    var u = pane && pane.querySelector(".pd-lurl");
    var lb = pane && pane.querySelector(".pd-llabel");
    if (u) { u.value = ""; u.focus(); }
    if (lb) lb.value = "";
    baoFormLink(pdT("proj.link_added"), false);
    if (r.id) nhayHang(r.id);
  }

  async function ghimLink(l) {
    await pdPost("/links/" + encodeURIComponent(l.id) + "/pin",
                 { pinned: l.pinned ? "0" : "1" });
    await napLaiChiTiet();
    veLaiDanhSach();
  }

  async function goLink(l) {
    if (!confirm(pdT(pdK("confirm_remove_link"), { ten: l.label || l.url }))) return;
    await pdPost("/links/" + encodeURIComponent(l.id) + "/delete", {});
    await napLaiChiTiet();
    napLaiChip();
    veLaiDanhSach();
  }

  // ===== Popover dùng chung cho menu project và bộ chọn icon =====
  var menuEl = null;
  function closeMenu() {
    if (menuEl && menuEl.parentNode) menuEl.parentNode.removeChild(menuEl);
    menuEl = null;
  }
  function placeMenu(anchor) {
    document.body.appendChild(menuEl);
    var rc = anchor.getBoundingClientRect();
    var w = menuEl.offsetWidth, h = menuEl.offsetHeight;
    menuEl.style.left = Math.max(8, Math.min(rc.left, window.innerWidth - w - 8)) + "px";
    var top = rc.bottom + 4;
    if (top + h > window.innerHeight - 8) top = Math.max(8, rc.top - h - 4);
    menuEl.style.top = top + "px";
  }
  function openMenu(anchor, rows) {
    closeMenu();
    menuEl = document.createElement("div");
    menuEl.className = "cs-menu";
    rows.forEach(function (r) {
      if (r.sep) { menuEl.appendChild(el('<div class="cs-menu-sep"></div>')); return; }
      // r.icon là TÊN icon Lucide, đi qua iconHtml (thẻ <svg>); r.label là chữ nên phải escape.
      var iHtml = r.icon ? iconHtml(r.icon) : "";
      var row = el('<div class="cs-menu-row' + (r.on ? " on" : "") + '"' +
        (r.projectId ? ' data-unread-project="' + esc(r.projectId) + '"' : '') + '>' +
        '<button class="cs-menu-main" type="button">' +
        (iHtml ? '<span class="cs-menu-ico">' + iHtml + '</span>' : '') +
        '<span class="cs-menu-lbl' + (r.wrap ? " nhieu-dong" : "") + '">' + esc(r.label) + '</span>' +
        // Dấu ghim đứng ở phần luôn hiện, KHÔNG nằm trong hàng nút (hàng đó chỉ hiện khi rê
        // chuột). Ghim mà chỉ thấy được lúc rê chuột thì nhìn danh sách không biết vì sao
        // thứ tự lại như vậy.
        (r.pinIcon ? '<span class="cs-menu-pin">' + ic(r.pinIcon) + '</span>' : '') +
        (r.projectId ? projectUnreadHtml(r.unread) : '') +
        (r.right ? '<span class="cs-menu-right">' + esc(r.right) + '</span>' : '') + '</button>' +
        '<span class="cs-menu-acts"></span></div>');
      row.querySelector(".cs-menu-main").onclick = function () { closeMenu(); r.run(); };
      var acts = row.querySelector(".cs-menu-acts");
      (r.acts || []).forEach(function (a) {
        var b = el('<button class="cs-menu-act" type="button" title="' + esc(a.title) + '">' + ic(a.icon) + '</button>');
        b.onclick = function (ev) { ev.stopPropagation(); if (!a.giuMo) closeMenu(); a.run(); };
        acts.appendChild(b);
      });
      menuEl.appendChild(row);
    });
    placeMenu(anchor);
  }

  // Bộ chọn icon dùng CHÍNH bộ icon Lucide app đã vendor, không phải emoji. Vì sao:
  // icon Lucide vẽ bằng stroke="currentColor" nên tự đổi màu theo tông SÁNG/TỐI và theo màu
  // chữ chỗ nó đứng, lại giống hệt nhau trên mọi máy - hai thứ emoji không bao giờ làm được
  // (mỗi hệ điều hành vẽ một kiểu, và emoji màu cứng nên tông tối nhìn chói). Cả dashboard
  // đã bỏ emoji vì đúng lý do đó; để riêng chỗ này dùng emoji là lệch khỏi phần còn lại.
  // Giá trị lưu vào DB là TÊN icon (vd "star"), không phải ký tự.
  function tenIcon() {
    try { return (window.Icons && window.Icons.names && window.Icons.names()) || []; }
    catch (e) { return []; }
  }
  // Icon người dùng chọn -> HTML. Tên lạ (bộ icon đổi giữa hai phiên bản, hay ai đó sửa tay
  // DB) thì trả rỗng chứ không để ic() vẽ dấu hỏi kèm cảnh báo console mỗi lần render.
  function iconHtml(name) {
    var n = String(name || "").trim();
    if (!n) return "";
    try { if (!(window.Icons && window.Icons.has(n))) return ""; } catch (e) { return ""; }
    return ic(n, { title: n });
  }
  function pickIcon(anchor, cur, onPick) {
    closeMenu();
    menuEl = document.createElement("div");
    menuEl.className = "cs-menu cs-ico";
    var head = el('<div class="cs-ico-head">' +
      '<input class="cs-ico-in" placeholder="' + esc(window.t("sess.icon_ph")) + '">' +
      '<button class="cs-ico-clear" type="button">' + esc(window.t("sess.icon_clear")) + '</button></div>');
    var grid = el('<div class="cs-ico-grid"></div>');
    var tenAll = tenIcon();

    function ve(loc) {
      var q = String(loc || "").trim().toLowerCase();
      var ds = q ? tenAll.filter(function (n) { return n.indexOf(q) !== -1; }) : tenAll;
      grid.innerHTML = "";
      if (!ds.length) {
        grid.appendChild(el('<div class="cs-ico-empty">' + esc(window.t("sess.icon_none", { q: q })) + '</div>'));
        return;
      }
      ds.forEach(function (n) {
        var b = el('<button class="cs-ico-b' + (n === cur ? " on" : "") + '" type="button" title="' +
                   esc(n) + '">' + ic(n) + "</button>");
        b.onclick = function () { closeMenu(); onPick(n); };
        grid.appendChild(b);
      });
    }

    head.querySelector(".cs-ico-in").oninput = function (ev) { ve(ev.currentTarget.value); };
    head.querySelector(".cs-ico-clear").onclick = function () { closeMenu(); onPick(""); };
    menuEl.appendChild(head);
    menuEl.appendChild(grid);
    ve("");
    placeMenu(anchor);
    try { head.querySelector(".cs-ico-in").focus(); } catch (e) {}
  }

  // Bấm ra ngoài thì đóng. Dùng pha CAPTURE để chạy trước handler của chính hàng hội thoại
  // (nếu không, bấm ra ngoài vừa đóng menu vừa mở nhầm một hội thoại).
  document.addEventListener("mousedown", function (e) {
    if (menuEl && !menuEl.contains(e.target)) closeMenu();
  }, true);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeMenu(); });

  // Danh sách chỉ hiện PAGE mục đầu, bấm "Xem thêm" mở thêm PAGE nữa.
  // shown = số mục đang hiện; giữ nguyên qua các lần refresh, chỉ reset khi đổi brain.
  var PAGE = 20, shown = PAGE, lastBrain = null;
  // Kết quả /sessions gần nhất. Prefetch lúc app load để bấm Lịch sử là danh sách hiện
  // NGAY từ cache (fetch mới vẫn chạy nền đè lên sau) - trước đây mở panel mới bắt đầu
  // debounce 150ms + fetch nên user thấy "Đang tải…" delay rõ.
  var cached = null;   // {brain, project, kenh, arch, items, archCount}
  // 2026-12-14: one kept list per history (brain + channel + project + archived view), not only the last one. Going
  // back to an assistant opened a moment ago paints its chats at once instead of "Loading…"; the fresh answer still
  // replaces them. Any change to a chat (pin, move, rename, archive, delete) forgets them all (dropLists).
  var kept = new Map(), KEEP_MAX = 24;
  function listKey(b, kenh, p, arch) { return [b, kenh, p, arch ? 1 : 0].join("\u0001"); }
  function viewKey() { return listKey(brain(), kenhLoc, listProject(), archView); }
  function keptList() { return kept.get(viewKey()) || null; }
  var drawnKey = "";      // the history whose rows are in the list right now ("" = none, or search results)
  function keepList(c) {
    var k = listKey(c.brain, c.kenh, c.project, c.arch);
    kept.delete(k);          // newest last: the oldest history is the one dropped
    kept.set(k, c);
    while (kept.size > KEEP_MAX) kept.delete(kept.keys().next().value);
  }
  function dropLists() { cached = null; kept.clear(); }
  // The answer belongs to the history on screen. An answer that comes back after the owner moved to another assistant
  // (or project, or brain) must not be drawn into that one's column.
  function onScreen(c) {
    return !!c && c.brain === brain() && c.kenh === kenhLoc && c.project === listProject() && c.arch === archView;
  }
  // 2026-11-09: the column shows the archived chats instead of the list (the "Archived" row at its bottom), and how many
  // there are (every /sessions answer carries `archived_count`).
  var archView = false, archCount = 0;

  async function fetchList() {
    var b = brain(), p = listProject(), arch = archView, kenh = kenhLoc, data;
    if (window.JavisAccount && window.JavisAccount.member()) {
      // Pages of up to 100 along the server's cursor until the column has what it shows plus one.
      var got = [], next = null;
      do {
        var page = await (await fetch("/me/sessions?brain=" + encodeURIComponent(b) + "&limit=" + Math.min(shown + 1 - got.length, 100) +
          (next ? "&before_ts=" + encodeURIComponent(next.before_ts) + "&before_id=" + encodeURIComponent(next.before_id) : ""))).json();
        got = got.concat(page.sessions || []);
        next = page.has_more ? page.next : null;
      } while (next && got.length < shown + 1);
      data = { sessions: got, archived_count: 0 };
    } else {
      var r = await fetch("/sessions?brain=" + encodeURIComponent(b) + "&limit=" + (shown + 1) +
                          (p ? "&project=" + encodeURIComponent(p) : "") + chanQuery() +
                          (arch ? "&archived=1" : "") + "&unread_first=1");
      data = await r.json();
    }
    // `kenh` nằm trong khoá cache: thiếu nó thì lần mở trang Cộng sự kế tiếp vẽ tạm bằng danh
    // sách hội thoại thường của trang Trò chuyện, rồi mới thay - một nhịp nháy nội dung sai.
    var c = { brain: b, project: p, kenh: kenh, arch: arch, items: data.sessions || [],
              archCount: Number(data.archived_count) || 0 };
    keepList(c);
    if (onScreen(c)) { cached = c; archCount = c.archCount; }
    return c;
  }

  /** Gắn cột lịch sử vào một khung.
   *
   * `opts.kenh`      - chỉ hiện hội thoại của kênh này (trang Cộng sự: "agent:<slug>").
   * `opts.chiHoiThoai` - bỏ hàng tab Hội thoại|Thư mục. Cột phải trang Cộng sự đã có tab riêng
   *                    bao ngoài rồi, lồng thêm một tầng tab nữa là rối. The project bar stays
   *                    (2026-11-30): an assistant's chats group into the same projects, so one
   *                    assistant works on several of them (a workflow's history has none, see
   *                    projectsOnFor).
   * `opts.onNew`     - thay hành vi nút "Hội thoại mới" (kênh cộng sự phải mở đúng kênh).
   * `opts.trangTri`  - hàm (s) -> {dau, meta}: HTML chèn thêm vào một hàng (xem hamTrangTri).
   */
  function mount(container, opts) {
    if (!container) return;
    var o = opts || {};
    side = container;
    shown = PAGE;
    archView = false;
    drawnKey = "";
    lastBrain = brain();
    kenhLoc = o.kenh || "";
    hamTaoMoi = typeof o.onNew === "function" ? o.onNew : null;
    hamTrangTri = typeof o.trangTri === "function" ? o.trangTri : null;
    var gonNhe = !!o.chiHoiThoai || (window.JavisAccount && window.JavisAccount.member());
    // The counts in `projects` belong to the column that loaded them. Mounting another column (another assistant,
    // or back to the Chat page) must not show its red dots until /projects answers for this one.
    if (projectsChannel !== kenhLoc) {
      ungroupedUnread = 0;
      projects.forEach(function (p) { p.unread_count = 0; p.session_count = null; });
    }
    if (gonNhe) {
      side.classList.add("cside-gon");
      side.innerHTML =
        '<div class="cside-pane on" data-pane="chat">' +
          '<button class="cside-new" type="button" data-i18n="sess.new_chat">' + esc(window.t("sess.new_chat")) + '</button>' +
          // 2026-11-30 (owner): the project bar of the Chat page, in an assistant's history too, so one assistant
          // works on several projects. Same bar, same picker, same menus; only the list it filters differs.
          (projectsOn() ? '<div class="cside-proj"></div>' : '') +
          // Câu mời khác của trang Trò chuyện: ở đây ô tìm CHỈ soi hội thoại của cộng sự đang
          // mở, hứa "mọi hội thoại" là hứa sai.
          ((window.JavisAccount && window.JavisAccount.member()) ? '' : '<input class="cside-search"' + chatSearchAttrs() + ' data-i18n-ph="sess.search_ph_kenh" placeholder="' + esc(window.t("sess.search_ph_kenh")) + '">') +
          '<div class="cside-list"></div>' +
        '</div>';
      listEl = side.querySelector(".cside-list");
      ganTaiTruoc(listEl);
      ganChanLuuTru();
      searchEl = side.querySelector(".cside-search");
      projBar = side.querySelector(".cside-proj");
      cayEl = null;
      noiODoTimVaNutMoi();
      if (projBar) { renderProjBar(); loadProjects(); }
      loadList();
      return;
    }
    side.classList.remove("cside-gon");
    side.innerHTML =
      '<div class="cside-tabs">' +
        // Icon ở đầu mỗi tab: hai tab đứng cạnh nhau và chỉ khác nhau bằng chữ, nên liếc qua
        // phải đọc mới biết đang ở đâu. Dùng đúng icon rail đang dùng cho hai thứ đó
        // (message-circle cho Trò chuyện, folder-tree cho Tệp tin) để cả app nói cùng một
        // ngôn ngữ hình, chứ không đặt icon mới chỉ riêng chỗ này.
        '<button class="cside-tab" data-tab="chat" type="button">' + ic("message-circle") + ' <span data-i18n="sess.tab_chat">' + esc(window.t("sess.tab_chat")) + '</span></button>' +
        '<button class="cside-tab" data-tab="files" type="button">' + ic("folder-tree") + ' <span data-i18n="sess.tab_files">' + esc(window.t("sess.tab_files")) + '</span></button>' +
      '</div>' +
      '<div class="cside-pane" data-pane="chat">' +
        '<button class="cside-new" type="button" data-i18n="sess.new_chat">' + esc(window.t("sess.new_chat")) + '</button>' +
        (projectsOn() ? '<div class="cside-proj"></div>' : '') +
        '<input class="cside-search"' + chatSearchAttrs() + ' data-i18n-ph="sess.search_ph" placeholder="' + esc(window.t("sess.search_ph")) + '">' +
        '<div class="cside-list"></div>' +
      '</div>' +
      '<div class="cside-pane" data-pane="files"></div>';
    listEl = side.querySelector(".cside-list");
    ganTaiTruoc(listEl);
    ganChanLuuTru();
    searchEl = side.querySelector(".cside-search");
    projBar = side.querySelector(".cside-proj");
    cayEl = side.querySelector('[data-pane="files"]');
    noiODoTimVaNutMoi();
    side.querySelectorAll(".cside-tab").forEach(function (b) {
      b.onclick = function () { chonTab(b.dataset.tab); };
    });
    if (projBar) {
      renderProjBar();   // vẽ ngay từ localStorage, khỏi nháy thanh trống trong lúc chờ /projects
      loadProjects();
    }
    loadList();   // lần đầu mở panel: nạp THẲNG, không qua debounce 150ms của refresh()
    chonTab(tabDaLuu());
  }

  // 2026-11-30: ô tìm hội thoại không có type nên Chrome coi là ô tên đăng nhập và tự điền
  // (chủ máy từng lưu mật khẩu cho trang Javis). Lọc theo chữ tự điền làm danh sách hiện đoạn
  // trích thay cho tên hội thoại. autocomplete="off" một mình không đủ: trình quản lý mật khẩu
  // của Chrome bỏ qua nó, nên thêm type="search", tên riêng, cờ bỏ qua của các trình quản lý mật
  // khẩu phổ biến, và isAutofilled() làm lưới cuối.
  function chatSearchAttrs() {
    return ' type="search" name="javis-chat-q" autocomplete="off" spellcheck="false"' +
      ' data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other"';
  }

  function isAutofilled(el) {
    try { if (el.matches(":autofill")) return true; } catch (e) {}
    try { if (el.matches(":-webkit-autofill")) return true; } catch (e) {}
    return false;
  }

  // Hai dây nối giống nhau ở cả hai chế độ gắn, tách ra cho khỏi chép đôi.
  function noiODoTimVaNutMoi() {
    var nut = side.querySelector(".cside-new");
    if (nut) nut.onclick = function () {
      if (hamTaoMoi) { hamTaoMoi(); return; }
      if (window.JavisSessions) window.JavisSessions.new();
      closeDrawerIfNarrow();
    };
    if (!searchEl) return;
    searchEl.oninput = searchEl.onchange = function () {
      // Trình duyệt vẫn tự điền thì xoá ngay: chữ đó không phải người dùng gõ, để nguyên là
      // danh sách bị lọc theo tên đăng nhập và mỗi dòng hiện đoạn trích thay cho tên hội thoại.
      if (searchEl.value && isAutofilled(searchEl)) searchEl.value = "";
      clearTimeout(searchTimer);
      var q = searchEl.value.trim();
      searchTimer = setTimeout(function () { q ? doSearch(q) : loadList(); }, 280);
    };
  }

  /**
   * Đổi tab. Tab "Thư mục" MƯỢN chính panel Vault ở cột trái màn chính chứ không dựng cây
   * riêng - cùng một cây, chỉ đổi chỗ đứng. Nhờ vậy mọi thứ cây đó đã có (tìm theo tên và
   * theo nội dung, tạo file, tạo thư mục, làm mới, tô sáng file đang mở) đi theo luôn, và
   * không có bản thứ hai để trôi lệch.
   *
   * Trả về ngay khi bấm sang tab Hội thoại: node chỉ có một, để nó nằm trong pane đang ẩn thì
   * màn chính mất panel Vault.
   */
  function chonTab(tab) {
    if (!side || !side.querySelector(".cside-tab")) return;   // chế độ gọn: không có hàng tab
    tabHienTai = tab === "files" ? "files" : "chat";
    try { localStorage.setItem(TAB_KEY, tabHienTai); } catch (e) {}
    side.querySelectorAll(".cside-tab").forEach(function (b) {
      b.classList.toggle("active", b.dataset.tab === tabHienTai);
    });
    side.querySelectorAll(".cside-pane").forEach(function (p) {
      p.classList.toggle("on", p.dataset.pane === tabHienTai);
    });
    if (!window.JavisVaultPanel) return;
    if (tabHienTai === "files" && cayEl) window.JavisVaultPanel.borrow(cayEl);
    else window.JavisVaultPanel.giveBack();
  }

  function refresh() {
    if (!side) return;
    var b = brain();
    var changedBrain = b !== lastBrain;
    if (b !== lastBrain) {
      lastBrain = b; shown = PAGE; archView = false;
      // Project gắn theo brain, nên đổi brain là danh sách project đổi theo. Không nạp lại thì
      // thanh trên đầu còn treo tên project của brain cũ mà bộ lọc lại đang trỏ vào id lạ.
      if (projBar) { projects = []; renderProjBar(); loadProjects(); }
      // Cây Vault tự dựng lại khi đổi brain (console.js theo dõi #graphSource), nên ở đây
      // không phải làm gì thêm - đó chính là cái lợi của việc mượn node thay vì nuôi bản hai.
    }
    // debounce nhẹ: response + notifySessions có thể bắn sát nhau
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(function () {
      if (projBar && !changedBrain) loadProjects();
      var q = searchEl && searchEl.value.trim();
      q ? doSearch(q) : loadList();
    }, 150);
  }

  // Màn hẹp: cột lịch sử là drawer trượt đè lên khung chat, nên chọn xong phải tự đóng.
  // Mốc 860px khớp @media của trang Trò chuyện (console.js _injectChatCss); lớp nổi
  // .chat-stage cũ dùng mốc 900 đã bỏ cùng lớp đó.
  function closeDrawerIfNarrow() {
    if (window.innerWidth >= 860) return;
    var page = document.getElementById("chatPage");
    if (page) page.classList.remove("side-open");
  }

  // 2026-11-05: start fetching a chat the moment the pointer rests on it (or a finger touches it), so the click that
  // follows usually finds it ready (app.js prefetchSession keeps it). One listener on the list, not one per row:
  // the list is redrawn often.
  function ganTaiTruoc(el) {
    if (!el || el._taiTruoc) return;
    el._taiTruoc = true;
    var hen = null;
    var sidCua = function (e) {
      var it = e.target && e.target.closest ? e.target.closest("[data-sid]") : null;
      return it ? it.getAttribute("data-sid") : "";
    };
    var tai = function (sid) {
      try { if (sid && window.JavisSessions && window.JavisSessions.prefetch) window.JavisSessions.prefetch(sid); } catch (e) {}
    };
    el.addEventListener("pointerover", function (e) {
      var sid = sidCua(e);
      clearTimeout(hen);
      if (sid) hen = setTimeout(function () { tai(sid); }, 80);   // a pass over the list on the way elsewhere fetches nothing
    }, { passive: true });
    el.addEventListener("pointerdown", function (e) { clearTimeout(hen); tai(sidCua(e)); }, { passive: true });
  }

  // Light the row of the chat on screen without asking the server. False (the caller then reloads the list) when the
  // list is not up, is showing search results, belongs to another brain, or does not hold that chat yet.
  function chiToDongDangMo() {
    if (!side || !listEl || brain() !== lastBrain) return false;
    if (searchEl && searchEl.value.trim()) return false;
    var cur = currentId();
    if (!cur) return false;
    var rows = listEl.querySelectorAll(".cside-item[data-sid]"), found = false;
    for (var i = 0; i < rows.length; i++) { if (rows[i].getAttribute("data-sid") === cur) { found = true; break; } }
    if (!found) return false;
    for (var j = 0; j < rows.length; j++) rows[j].classList.toggle("active", rows[j].getAttribute("data-sid") === cur);
    return true;
  }

  function openSession(id) {
    if (window.JavisSessions) window.JavisSessions.open(id);
    closeDrawerIfNarrow();
  }

  var listRequest = 0;
  async function loadList() {
    if (!listEl) return;
    // Khung đang trống: vẽ ngay từ cache prefetch (nếu đúng brain) cho hết cảm giác delay;
    // không có cache mới hiện "Đang tải…". Các lần sau giữ danh sách cũ cho khỏi nháy.
    // 2026-12-14: the rows on screen may also be another history's (the project filter just changed): then the list
    // kept for THIS one paints right away too, instead of the old rows staying until the answer lands.
    var empty = !listEl.querySelector(".cside-item");
    var k = keptList();
    if (k && k.items.length && (empty || drawnKey !== viewKey())) {
      cached = k;
      archCount = k.archCount;
      renderList(k.items.slice(0, shown), k.items.length > shown);
      drawnKey = viewKey();
    } else if (empty) {
      listEl.innerHTML = '<div class="cside-empty pg-loading">' + esc(window.t("sess.loading")) + '</div>';
    }
    var request = ++listRequest;
    try {
      // Lấy dư 1 mục để biết còn hội thoại phía sau hay không.
      var c = await fetchList();
      // A later load is on its way, or the column now shows another history: this answer is not the one to draw.
      if (request !== listRequest || !onScreen(c)) return;
      renderList(c.items.slice(0, shown), c.items.length > shown);
      drawnKey = viewKey();
    } catch (e) {
      if (request !== listRequest) return;
      // Lỗi mạng thoáng qua: còn danh sách (từ cache) thì giữ nguyên, đừng đập đi
      if (!listEl.querySelector(".cside-item")) listEl.innerHTML = '<div class="cside-empty">' + esc(window.t("sess.load_err")) + '</div>';
    }
  }

  // 2026-11-09: the engine badge on each chat row names the brain the owner picked, not the internal id ("cli" read
  // as nothing to the owner; it is Claude Code). Brand names, so no i18n. An id not listed here (a provider added
  // later) still shows, cut to 10 characters as before.
  var ENGINE_BADGE = {
    "cli": "Claude", "claude-code": "Claude", "anthropic-api": "Anthropic",
    "codex": "Codex", "openai-oauth": "Codex", "openai": "OpenAI",
    "grok-cli": "Grok", "antigravity-cli": "Antigravity",
    "openrouter": "OpenRouter", "gemini": "Gemini", "groq": "Groq", "deepseek": "DeepSeek", "ollama": "Ollama",
  };
  function engineBadge(engine) {
    var id = String(engine || "").trim();
    return ENGINE_BADGE[id.toLowerCase()] || id.slice(0, 10);
  }

  function cloudBadge(chat) {
    if (!chat.on_cloud) return "";
    var label = esc(window.t("execution.onCloud"));
    return '<span class="ci-cloud" role="img" title="' + label + '" aria-label="' + label + '">' + ic("cloud") + '</span>';
  }

  function renderList(items, hasMore) {
    veChanLuuTru();
    if (!items.length) {
      listEl.innerHTML = archView
        ? '<div class="cside-empty">' + esc(window.t("sess.arch_empty")) + '</div>'
        : '<div class="cside-empty">' + esc(window.t("sess.empty1")) + '<br>' + esc(window.t("sess.empty2")) + '</div>';
      if (archView) listEl.insertBefore(dauLuuTru(), listEl.firstChild);
      return;
    }
    // Tải thêm khi cuộn tới cuối vẽ lại từ đầu → giữ chỗ cuộn để không bị nhảy lên trên.
    var keepScroll = listEl.scrollTop;
    listEl.innerHTML = "";
    if (archView) listEl.appendChild(dauLuuTru());
    var cur = currentId(), lastGroup = null;
    var pins = items.filter(function (s) { return s.pinned; });
    // 2026-11-19 (owner: "những tin chấm đỏ mà chưa đọc em sắp xếp kéo lên trên đầu"): unread chats form their own
    // group right under the pinned ones. The server already puts them on the first page (unread_first=1); this pass
    // only keeps the open chat, which counts as read, in its date group instead of under "Unread".
    function laChuaDoc(s) { return !!s.unread && !isRunning(s.id) && !(s.id === cur && chatOnScreen() && !isHeldUnread(s.id)); }
    items = pins.concat(items.filter(function (s) { return !s.pinned && laChuaDoc(s); }),
                        items.filter(function (s) { return !s.pinned && !laChuaDoc(s); }));
    items.forEach(function (s) {
      // Mục ghim gom thành MỘT nhóm trên đầu, không xếp theo thời gian nữa - ghim chính là để
      // thoát khỏi thứ tự thời gian. Server đã sắp pinned trước nên chỉ cần đổi nhãn nhóm.
      var g = s.pinned ? window.t("sess.grp_pinned")
        : laChuaDoc(s) ? window.t("sess.unread") : groupOf(s.updated_at || 0);
      if (g !== lastGroup) {
        var head = el('<div class="cside-group">' + g + '</div>');
        // 0.454.0: the pinned group gets a Reorder button (two or more pinned chats).
        if (s.pinned && pins.length > 1 && window.JavisReorder) {
          var rb = el('<button type="button" class="cside-reorder" title="' + esc(window.t("reorder.title_pins")) +
            '" aria-label="' + esc(window.t("reorder.title_pins")) + '">' + ic("arrow-up-down") + '</button>');
          rb.onclick = function (ev) { ev.stopPropagation(); reorderPins(pins); };
          head.appendChild(rb);
        }
        listEl.appendChild(head);
        lastGroup = g;
      }
      var eng = engineBadge(s.engine);
      // Kênh sinh ra hội thoại: web là mặc định nên khỏi ghi, Telegram thì gắn nhãn để
      // khỏi lẫn với cuộc tự mở trên dashboard.
      // Đang LỌC theo kênh thì nhãn kênh là thừa: mọi hàng đều cùng một kênh, in ra chỉ tổ
      // chiếm chỗ của giờ và số tin trong một cột hẹp ("agent:ng" trên từng dòng).
      // Lịch sử của một Agent gồm cả hội thoại của bot chuyên trách với khách (kênh `bot:<tên>`, 0.65.0):
      // ở đó nhãn kênh KHÔNG thừa, vì nó phân biệt cuộc khách nhắn với cuộc chủ tự chat với Agent.
      // 2026-11-08: the owner's admin-channel chats join the histories too (Javis Core's: `zalo`, `telegram`...; an
      // agent's: `zalo@<slug>`), labelled by the app they came from. The `@<slug>` part never shows.
      var rawCh = (s.channel || "").toString();
      var laBot = rawCh.indexOf("bot:") === 0;
      var ch = (kenhLoc && rawCh === kenhLoc) ? "" : rawCh.split("@")[0];
      var chLabel = (kenhLoc && laBot) ? window.t("sess.bot_badge")
        : (ch === "telegram" ? "TG" : (ch && ch !== "web" && ch.indexOf("member-agent:") ? ch.slice(0, 8) : ""));
      var isRun = !!(window.JavisRunning && window.JavisRunning.has(s.id));
      // KHÔNG có icon riêng cho từng hội thoại. Hàng nào cũng là một cuộc trò chuyện nên icon
      // ở đây không phân loại được gì, chỉ thêm một nút phải bấm và một hàng nút chật thêm.
      // Icon để PHÂN LOẠI thì nằm ở Project - xem openProjMenu.
      // Trang trí do nơi gắn cột cấp (trang Cộng sự: avatar các trợ lý + trạng thái lần chạy).
      // Bọc try: một hàm của bên ngoài ném lỗi thì chỉ mất phần trang trí, không được phép
      // làm cụt cả danh sách hội thoại.
      var tt = {};
      if (hamTrangTri) { try { tt = hamTrangTri(s) || {}; } catch (e) { tt = {}; } }
      // Lớp `ghim` cho hàng ĐÃ GHIM: nhóm "Đã ghim" trên đầu nói được thứ tự, nhưng cuộn
      // xuống giữa danh sách thì không còn thấy cái nhãn ấy nữa. Vạch màu bên trái và dấu ghim
      // luôn hiện đi theo từng hàng, đúng khuôn danh sách trợ lý / quy trình của trang Cộng sự
      // (chủ dự án chốt 16/09 sau khi dùng bản 0.59.20).
      // Red dot for a chat Javis answered after the owner last looked. The chat open on screen is being read right now.
      // Project tag: in every column that groups into projects (the Chat page, an assistant's history since
      // 2026-11-30), and only when the list is not already filtered to that very project, where every row would
      // repeat the same name.
      var pid = (projectsOn() && s.project_id && s.project_id !== curProject()) ? String(s.project_id) : "";
      var pTag = projById(pid);
      var chuaDoc = !!s.unread && !isRun;   // still working: the spinner says so, the dot waits for the end
      if (chuaDoc && s.id === cur && chatOnScreen() && !isHeldUnread(s.id)) { chuaDoc = false; s.unread = false; markRead(s.id); }
      // 2026-11-09: a pinned row shows a small pin before its title (no bar on the left any more); every other action
      // is in the row's "..." menu (moMenuDong).
      var item = el('<div class="cside-item' + (s.id === cur ? " active" : "") + (isRun ? " running" : "") + (s.pinned ? " ghim" : "") + (chuaDoc ? " has-unread" : "") + (s.archived ? " archived" : "") + '">' +
        '<div class="ci-title">' + (chuaDoc ? '<span class="ci-unread" role="img" title="' + esc(window.t("sess.unread")) + '" aria-label="' + esc(window.t("sess.unread")) + '"></span>' : '') +
        (isRun ? '<span class="ci-run" title="' + esc(window.t("sess.running")) + '">' + ic("loader", { cls: "ic-spin" }) + '</span> ' : '') +
        (s.pinned ? '<span class="ci-pin" title="' + esc(window.t("sess.grp_pinned")) + '">' + ic("pin") + '</span>' : '') +
        cloudBadge(s) + (tt.dau || "") +
        esc(s.title || s.preview || window.t("sess.untitled")) + '</div>' +
        '<div class="ci-meta"><span>' + fmtT(s.updated_at) + '</span>' +
        (pid ? '<span class="ci-proj" data-pid="' + esc(pid) + '"' +
          (pTag ? ' title="' + esc(window.t("sess.proj_tag_title", { ten: pTag.name || "" })) + '"' : '') + '>' +
          projTagHtml(pid) + '</span>' : '') +
        (tt.meta || "") +
        (chLabel ? '<span class="ci-badge">' + esc(chLabel) + '</span>' : '') +
        (eng ? '<span class="ci-badge">' + esc(eng) + '</span>' : '') +
        '<span>' + esc(window.t("sess.msgs", { count: s.msg_count || 0 })) + '</span>' +
        nutBaCham() +
        '</div></div>');
      // The "..." opens the row's menu; anywhere else on the row opens the chat. Matched by ANCESTOR: the button's
      // content is an <svg>, so a tap on the icon has the svg as e.target (the 0.12.3 bug, test_chat_side_actions.js).
      // A long press already opened the menu: the tap that ends it must not open the chat as well.
      item.onclick = function (e) {
        var hit = e.target && e.target.closest ? e.target.closest(".ci-more") : null;
        if (hit) { e.stopPropagation(); toggleMenuDong(item, s, false); return; }
        if (item._nhanGiu) { item._nhanGiu = false; return; }
        openSession(s.id);
      };
      ganMenuDong(item, s);
      item.setAttribute("data-sid", s.id);
      listEl.appendChild(item);
    });
    // GitHub status icon per conversation (0.365.0, github-connect.js). Only chats with GitHub work get one.
    try { if (!(window.JavisAccount && window.JavisAccount.member()) && window.JavisGithubRepos && window.JavisGithubRepos.decorate) window.JavisGithubRepos.decorate(listEl); } catch (e) {}
    // Endless list (2026-11-09, replaces "Xem thêm"): a loading line at the end; when it scrolls into view the next
    // PAGE loads by itself.
    if (hasMore) {
      var cuoi = el('<div class="cside-more pg-loading">' + esc(window.t("sess.loading_more")) + '</div>');
      listEl.appendChild(cuoi);
      theoDoiCuoiDanhSach(cuoi);
    }
    listEl.scrollTop = keepScroll;
    if (_sm && _sm.list) danhDauDongMo();
    // 2026-11-08: warm the first chats of the list once the page is idle (app.js prefetchMany), so the first tap on a
    // phone, which has no hover, finds them ready too.
    try {
      if (window.JavisSessions && window.JavisSessions.prefetchMany) {
        window.JavisSessions.prefetchMany(items.slice(0, 8).map(function (s) { return s.id; }));
      }
    } catch (e) {}
  }

  async function doSearch(q) {
    if (!listEl) return;
    drawnKey = "";
    listEl.innerHTML = '<div class="cside-empty">' + esc(window.t("sess.searching")) + '</div>';
    try {
      var r = await fetch("/sessions/search?q=" + encodeURIComponent(q) + "&brain=" + encodeURIComponent(brain()) +
                          chanQuery() + "&limit=40");
      var data = await r.json();
      var hits = data.results || [];
      if (!hits.length) { listEl.innerHTML = '<div class="cside-empty">' + esc(window.t("sess.no_result")) + '</div>'; return; }
      listEl.innerHTML = "";
      hits.forEach(function (h) {
        var snip = esc(h.snippet || "").replace(/&gt;&gt;&gt;/g, "<b>").replace(/&lt;&lt;&lt;/g, "</b>");
        // A hit carries what its "..." menu needs (2026-11-09): pinned, archived and project, like a list row.
        var s = { id: h.session_id, title: h.title, pinned: !!h.pinned, archived: !!h.archived,
                  project_id: h.project_id || "", channel: h.channel || "", unread: false, timKiem: q };
        var item = el('<div class="cside-item' + (h.pinned ? " ghim" : "") + (h.archived ? " archived" : "") + '">' +
          '<div class="ci-title">' + (h.pinned ? '<span class="ci-pin" title="' + esc(window.t("sess.grp_pinned")) + '">' + ic("pin") + '</span>' : '') +
            cloudBadge(h) + esc(h.title || window.t("sess.untitled")) + '</div>' +
          '<div class="ci-snip">' + snip + '</div>' +
          '<div class="ci-meta"><span>' + fmtT(h.ts) + '</span>' +
          (h.archived ? '<span class="ci-arch-tag">' + ic("archive") + esc(window.t("sess.arch_title")) + '</span>' : '') +
          nutBaCham() +
          '</div></div>');
        item.onclick = function (e) {
          var hit = e.target && e.target.closest ? e.target.closest(".ci-more") : null;
          if (hit) { e.stopPropagation(); toggleMenuDong(item, s, false); return; }
          if (item._nhanGiu) { item._nhanGiu = false; return; }
          // #2231: open the chat at the message that matched (chat-search-jump.js, loaded on demand).
          var N = window.JavisNapCham;
          if (!N || !h.ts) return openSession(s.id);
          N.goi("chatjump", function () { return window.JavisChatJump ? window.JavisChatJump.openAt(s.id, h, q) : openSession(s.id); });
          closeDrawerIfNarrow();
        };
        ganMenuDong(item, s);
        item.setAttribute("data-sid", h.session_id);
        listEl.appendChild(item);
      });
    } catch (e) { listEl.innerHTML = '<div class="cside-empty">' + esc(window.t("sess.search_err")) + '</div>'; }
  }

  // Delete for good (the menu asked first, in its own "delete" view: no confirm() any more).
  async function xoaHan(s) {
    var r = {};
    try { r = await (await fetch(sessUrl(s.id) + "/delete", { method: "POST" })).json(); }
    catch (e) { r = { error: String(e) }; }
    if (r && r.code === "running") return {error: window.t("execution.deleteBusy")};
    if (r && r.error) return r;
    if (s.id === currentId() && window.JavisSessions) window.JavisSessions.new();
    dropLists();
    taiLaiSau(s);
    return { ok: true };
  }

  async function renSession(s) {
    var t = prompt(window.t("sess.rename_q"), s.title || s.preview || "");
    if (t == null) return;
    try {
      var fd = new FormData(); fd.append("title", t);
      await fetch(sessUrl(s.id) + "/rename", { method: "POST", body: fd });
    } catch (e) {}
    quenPhienProj();      // the title in the chat header reads this cache
    renderProjChip();
    refresh();
  }

  // `q`: ghim từ kết quả tìm thì tìm lại đúng câu đó, để danh sách đang xem không bị thay bằng danh sách thường.
  async function togglePin(s, q) {
    await post("/sessions/" + encodeURIComponent(s.id) + "/pin", { pinned: s.pinned ? "0" : "1" });
    dropLists();   // thứ tự vừa đổi → cache cũ vẽ ra danh sách sai thứ tự
    if (q) doSearch(q); else loadList();
  }
  function taiLaiSau(s) {
    var q = (s && s.timKiem) || (searchEl && searchEl.value.trim());
    if (q) doSearch(q); else loadList();
  }

  // Archive (on=true) or bring back (on=false). The chat on screen stays open; its title bar says it is archived.
  async function luuTru(s, on) {
    var r = await post("/sessions/" + encodeURIComponent(s.id) + "/archive", { archived: on ? "1" : "0" });
    if (r && r.error) return r;
    dropLists();
    if (s.id === currentId()) { quenPhienProj(); renderProjChip(); }
    taiLaiSau(s);
    return { ok: true };
  }

  // ── The "..." menu of a history row (2026-11-09) ──────────────────────────────
  // Same look and behaviour as the bot inbox row menu (conversations.js): one element on <body> so the list's scrolling
  // never clips it; a bottom sheet on a phone; Escape, arrows, Home/End inside it. Views: "main", "proj" (move to a
  // project), "del" (delete for good, asked in place).
  var _sm = null;            // {s, view, err, kb, list}
  var SM_PHONE = "(max-width: 640px)";
  function smPhone() { try { return window.matchMedia(SM_PHONE).matches; } catch (e) { return false; } }
  function smEl() { return document.getElementById("csRowMenu"); }
  function nutBaCham() {
    return '<button class="ci-more" type="button" aria-haspopup="menu" aria-expanded="false" title="' +
      esc(window.t("sess.more_acts")) + '" aria-label="' + esc(window.t("sess.more_acts")) + '">' + ic("ellipsis") + '</button>';
  }
  function dongCuaMenu() {
    if (!_sm || !listEl) return null;
    var rows = listEl.querySelectorAll(".cside-item[data-sid]");
    for (var i = 0; i < rows.length; i++) if (rows[i].getAttribute("data-sid") === _sm.s.id) return rows[i];
    return null;
  }
  function danhDauDongMo() {
    if (!listEl) return;
    listEl.querySelectorAll(".cside-item").forEach(function (x) {
      var on = !!(_sm && x.getAttribute("data-sid") === _sm.s.id);
      x.classList.toggle("menu-on", on);
      var b = x.querySelector(".ci-more");
      if (b) b.setAttribute("aria-expanded", String(on));
    });
  }
  function toggleMenuDong(row, s, kb) {
    if (_sm && _sm.s.id === s.id) return dongMenuDong(true);
    moMenuDong(row, s, kb);
  }
  function moMenuDong(row, s, kb) {
    dongMenuDong(false);
    closeMenu();
    _sm = { s: s, view: "main", err: "", kb: !!kb, list: true };
    danhDauDongMo();
    veMenuDong(true);
    theoDoiNgoaiMenu();
  }
  function dongMenuDong(refocus) {
    var m = smEl(), bg = document.getElementById("csRowMenuBg");
    if (m) m.parentNode.removeChild(m);
    if (bg) bg.parentNode.removeChild(bg);
    if (!_sm) return;
    var row = refocus ? dongCuaMenu() : null;
    _sm = null;
    danhDauDongMo();
    var b = row && row.querySelector(".ci-more");
    if (b && b.focus) b.focus();
  }
  function ganMenuDong(item, s) {
    // Right click, and a long press where the phone reports it as a context menu (Android), open the same menu.
    item.oncontextmenu = function (e) { e.preventDefault(); moMenuDong(item, s, false); };
    // iPhone has no context menu for a long press: time it here (moving the finger cancels it, that is a scroll).
    var hen = null;
    item.addEventListener("touchstart", function () {
      clearTimeout(hen);
      // A new touch starts clean: a long press that no click followed (Android after its context menu) must not
      // leave the flag set and swallow this tap.
      item._nhanGiu = false;
      hen = setTimeout(function () { item._nhanGiu = true; moMenuDong(item, s, false); }, 550);
    }, { passive: true });
    ["touchmove", "touchend", "touchcancel"].forEach(function (ev) {
      item.addEventListener(ev, function () { clearTimeout(hen); }, { passive: true });
    });
    var b = item.querySelector(".ci-more");
    if (b) b.onkeydown = function (e) {
      if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown") { e.preventDefault(); e.stopPropagation(); toggleMenuDong(item, s, true); }
    };
  }
  function smItem(act, icon, key, o) {
    o = o || {};
    return '<button type="button" class="ht-rm-it' + (o.on ? " on" : "") + (o.danger ? " danger" : "") + '" role="menuitem" data-act="' + esc(act) + '"' +
      (o.more ? ' aria-haspopup="menu"' : "") + '>' +
      '<span class="ht-rm-ic">' + ic(icon) + '</span>' +
      '<span class="ht-rm-t"><span>' + esc(o.label || window.t(key)) + '</span></span>' +
      (o.more ? '<span class="ht-rm-end">' + ic("chevron-right") + '</span>' : o.on ? '<span class="ht-rm-end">' + ic("check") + '</span>' : "") +
      '</button>';
  }
  function smSep() { return '<div class="ht-rm-sep" role="separator"></div>'; }
  function noiDungMenu(s) {
    var v = _sm.view;
    if (v === "proj") {
      var h = smItem("back", "chevron-left", "sess.move_to");
      if (s.project_id) h += smItem("move:", "x", "sess.move_none");
      h += smSep();
      projects.forEach(function (p) {
        h += smItem("move:" + p.id, p.icon && window.Icons && window.Icons.has && window.Icons.has(p.icon) ? p.icon : "folder", "",
                    { label: p.name || "", on: s.project_id === p.id });
      });
      if (!projects.length) h += smItem("newproj", "plus", "sess.proj_new");
      return h;
    }
    if (v === "del") {
      return '<div class="cs-rm-del"><p>' + esc(window.t("sess.del_ask", { ten: s.title || s.preview || window.t("sess.untitled") })) + '</p>' +
        '<div class="cs-rm-btns">' +
        '<button type="button" class="ht-rm-it cs-rm-b" data-act="del_no">' + esc(window.t("common.cancel")) + '</button>' +
        (s.archived || (window.JavisAccount && window.JavisAccount.member()) ? "" : '<button type="button" class="ht-rm-it cs-rm-b" data-act="archive">' + esc(window.t("sess.archive")) + '</button>') +
        '<button type="button" class="ht-rm-it cs-rm-b cs-rm-red" data-act="del_yes">' + esc(window.t("sess.del_forever")) + '</button>' +
        '</div></div>';
    }
    if (s.archived) {
      return smItem("restore", "archive-restore", "sess.arch_back") +
        smItem("export", "download", "sess.export_md") + smSep() +
        smItem("delete", "trash-2", "sess.del_forever", { danger: true });
    }
    if ((window.JavisAccount && window.JavisAccount.member())) return smItem("rename", "pencil", "sess.rename") + smSep() + smItem("delete", "trash-2", "common.delete", { danger: true });
    var h2 = smItem("pin", s.pinned ? "pin-off" : "pin", s.pinned ? "proj.pin_off" : "sess.pin_top");
    if (projectsOn()) h2 += smItem("proj", "folder", "sess.move_to", { more: true });
    h2 += smItem("rename", "pencil", "sess.rename") + smSep() +
      smItem("share", "share-2", "sess.share_link") +
      smItem("export", "download", "sess.export_md");
    if (s.unread) h2 += smItem("read", "mail-open", "sess.mark_read");
    else if (!isRunning(s.id)) h2 += smItem("unread", "mail", "sess.mark_unread");
    h2 += smSep() + smItem("archive", "archive", "sess.archive") +
      smItem("delete", "trash-2", "common.delete", { danger: true });
    return h2;
  }
  function veMenuDong(focusFirst) {
    if (!_sm) return;
    var phone = smPhone(), m = smEl(), s = _sm.s;
    if (!m) {
      m = document.createElement("div");
      m.id = "csRowMenu";
      m.addEventListener("click", onMenuDongClick);
      m.addEventListener("keydown", onMenuDongKey);
      document.body.appendChild(m);
    }
    if (phone && !document.getElementById("csRowMenuBg")) {
      var bg = document.createElement("div");
      bg.id = "csRowMenuBg";
      bg.className = "ht-rsheet-bg";
      bg.onclick = function () { dongMenuDong(false); };
      document.body.insertBefore(bg, m);
    }
    var ten = s.title || s.preview || window.t("sess.untitled");
    m.className = "ht-rmenu cs-rmenu" + (phone ? " ht-rsheet" : "");
    m.setAttribute("role", "menu");
    m.setAttribute("aria-label", ten);
    m.innerHTML = (phone ? '<div class="ht-rsheet-h"><span class="ht-rsheet-grip" aria-hidden="true"></span><b>' + esc(ten) + '</b></div>' : "") +
      noiDungMenu(s) + (_sm.err ? '<div class="ht-rm-err" role="alert">' + ic("triangle-alert") + ' <span>' + esc(_sm.err) + '</span></div>' : "");
    datMenuDong();
    if (focusFirst) {
      var first = m.querySelector(".ht-rm-it");
      if (first && (_sm.kb || phone)) first.focus();
      else { m.tabIndex = -1; m.focus(); }
    }
  }
  // Desktop: under the row's "...", right edges aligned; above it when there is no room below; inside the window.
  function datMenuDong() {
    var m = smEl();
    if (!m || !_sm) return;
    if (m.classList.contains("ht-rsheet")) { m.style.left = m.style.top = ""; return; }
    var row = dongCuaMenu(), a = row ? (row.querySelector(".ci-more") || row) : null;
    if (!a) return;
    var r = a.getBoundingClientRect(), vw = window.innerWidth, vh = window.innerHeight;
    var w = m.offsetWidth, h = m.offsetHeight;
    var left = Math.max(8, Math.min(r.right - w, vw - w - 8));
    var top = r.bottom + 4;
    if (top + h > vh - 8 && r.top - h - 4 >= 8) top = r.top - h - 4;
    top = Math.max(8, Math.min(top, vh - h - 8));
    m.style.left = left + "px";
    m.style.top = top + "px";
  }
  var _smNgoai = false;
  function theoDoiNgoaiMenu() {
    if (_smNgoai) return;
    _smNgoai = true;
    document.addEventListener("mousedown", function (ev) {
      if (!_sm) return;
      var m = smEl();
      if (m && m.contains(ev.target)) return;
      var more = ev.target.closest && ev.target.closest(".ci-more");
      var row = more && more.closest(".cside-item");
      if (row && row.getAttribute("data-sid") === _sm.s.id) return;   // its own "..." closes it through the click
      if (ev.target.id === "csRowMenuBg") return;
      dongMenuDong(false);
    }, true);
    document.addEventListener("scroll", function () { if (_sm) datMenuDong(); }, true);
    window.addEventListener("resize", function () { if (_sm) veMenuDong(false); });
  }
  function onMenuDongKey(e) {
    var m = smEl();
    if (!m) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); return dongMenuDong(true); }
    if (e.key === "Tab") { dongMenuDong(false); return; }
    var its = [].slice.call(m.querySelectorAll(".ht-rm-it"));
    if (!its.length) return;
    var i = its.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); its[(i + 1) % its.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); its[(i - 1 + its.length) % its.length].focus(); }
    else if (e.key === "Home") { e.preventDefault(); its[0].focus(); }
    else if (e.key === "End") { e.preventDefault(); its[its.length - 1].focus(); }
    else if (e.key === "ArrowRight" && document.activeElement && document.activeElement.dataset.act === "proj") { e.preventDefault(); document.activeElement.click(); }
    else if (e.key === "ArrowLeft" && _sm && _sm.view !== "main") { e.preventDefault(); _sm.view = "main"; _sm.kb = true; veMenuDong(true); }
  }
  async function onMenuDongClick(e) {
    var b = e.target.closest && e.target.closest(".ht-rm-it");
    if (!b || !_sm) return;
    e.stopPropagation();
    var act = b.dataset.act, s = _sm.s, mine = _sm;
    _sm.err = "";
    var ketQua = function (r) {
      if (r && r.error) { if (_sm === mine) { _sm.err = window.t("sess.act_err", { err: r.error }); veMenuDong(false); } return; }
      if (_sm === mine) dongMenuDong(false);
    };
    if (act === "proj") { _sm.view = "proj"; _sm.kb = true; return veMenuDong(true); }
    if (act === "back" || act === "del_no") { _sm.view = "main"; _sm.kb = true; return veMenuDong(true); }
    if (act === "delete") { _sm.view = "del"; return veMenuDong(true); }
    if (act === "newproj") { dongMenuDong(false); return newProject(); }
    if (act.indexOf("move:") === 0) { dongMenuDong(false); return moveTo(s, act.slice(5)); }
    if (act === "rename") { dongMenuDong(false); return doiTenTaiDong(s); }
    if (act === "share") {
      var row = dongCuaMenu(), nut = row && row.querySelector(".ci-more");
      dongMenuDong(false);
      return moChiaSeHoiThoai(nut || document.body, s.id);
    }
    if (act === "export") {
      dongMenuDong(false);
      if (window.JavisLenh && window.JavisLenh.xuatHoiThoai) window.JavisLenh.xuatHoiThoai(s.id);
      return;
    }
    if (act === "pin") { dongMenuDong(false); return togglePin(s, s.timKiem); }
    if (act === "read") {
      dongMenuDong(false);
      if (heldUnread === s.id) heldUnread = null;
      markRead(s.id); clearDot(s.id); return;
    }
    if (act === "unread") {
      if (s.id === currentId()) heldUnread = s.id;
      // A read still waiting in its timer would undo this the moment it lands.
      if (readTimers[s.id]) { clearTimeout(readTimers[s.id]); delete readTimers[s.id]; }
      return ketQua(await post("/sessions/" + encodeURIComponent(s.id) + "/unread", {}).then(function (r) {
        dropLists(); taiLaiSau(s); refreshProjects();
        try { if (window.JavisRailUnread) window.JavisRailUnread.refresh(); } catch (e) {}
        return r;
      }));
    }
    if (act === "archive") return ketQua(await luuTru(s, true));
    if (act === "restore") return ketQua(await luuTru(s, false));
    if (act === "del_yes") return ketQua(await xoaHan(s));
  }

  // Rename right on the row (2026-11-09): the row turns into a box; Enter saves, Escape puts it back.
  function doiTenTaiDong(s) {
    var row = null;
    if (listEl) listEl.querySelectorAll(".cside-item[data-sid]").forEach(function (x) { if (x.getAttribute("data-sid") === s.id) row = x; });
    if (!row) return renSession(s);
    var cu = s.title || s.preview || "";
    row.classList.add("renaming");
    row.innerHTML = '<div class="ci-ren"><input class="ci-ren-in" maxlength="120" value="' + esc(cu) + '" aria-label="' + esc(window.t("sess.rename")) + '">' +
      '<button type="button" class="ci-ren-b" data-ren="x">' + esc(window.t("common.cancel")) + '</button>' +
      '<button type="button" class="ci-ren-b ci-ren-ok" data-ren="ok">' + esc(window.t("sess.save")) + '</button></div>';
    row.onclick = function (e) { e.stopPropagation(); };
    row.oncontextmenu = null;
    var o = row.querySelector(".ci-ren-in");
    var xong = false;
    var huy = function () { if (xong) return; xong = true; taiLaiSau(s); };
    var luu = async function () {
      if (xong) return;
      var t = o.value.trim();
      if (!t || t === cu) return huy();
      xong = true;
      try {
        var fd = new FormData(); fd.append("title", t);
        await fetch(sessUrl(s.id) + "/rename", { method: "POST", body: fd });
      } catch (e) {}
      quenPhienProj();      // the title in the chat header reads this cache
      renderProjChip();
      dropLists();
      taiLaiSau(s);
    };
    row.querySelector('[data-ren="ok"]').onclick = luu;
    row.querySelector('[data-ren="x"]').onclick = huy;
    o.onkeydown = function (e) {
      if (e.key === "Enter") { e.preventDefault(); luu(); }
      else if (e.key === "Escape") { e.preventDefault(); huy(); }
    };
    o.focus();
    o.select();
  }

  // ── Archived chats: the row at the bottom of the column, and the header of their view ──
  var chanEl = null;
  function ganChanLuuTru() {
    var pane = listEl && listEl.parentNode;
    if (!pane) return;
    chanEl = el('<button class="cside-arch" type="button" hidden>' + ic("archive") + '<span class="t">' +
      esc(window.t("sess.arch_title")) + '</span><span class="n"></span>' + ic("chevron-right") + '</button>');
    chanEl.onclick = function () { moLuuTru(true); };
    pane.insertBefore(chanEl, listEl.nextSibling);
  }
  function veChanLuuTru() {
    if (!chanEl) return;
    chanEl.hidden = archView || !archCount;
    chanEl.querySelector(".t").textContent = window.t("sess.arch_title");
    chanEl.querySelector(".n").textContent = archCount ? String(archCount) : "";
  }
  function dauLuuTru() {
    var h = el('<div class="cside-arch-top"><button class="cside-arch-back" type="button" title="' + esc(window.t("sess.arch_leave")) +
      '" aria-label="' + esc(window.t("sess.arch_leave")) + '">' + ic("chevron-left") + '</button><b>' +
      esc(window.t("sess.arch_title")) + '</b><span class="n">' + (archCount || "") + '</span></div>');
    h.querySelector(".cside-arch-back").onclick = function () { moLuuTru(false); };
    return h;
  }
  function moLuuTru(on) {
    archView = !!on;
    shown = PAGE;
    cached = null;
    if (searchEl && searchEl.value) searchEl.value = "";
    if (listEl) { listEl.innerHTML = ""; listEl.scrollTop = 0; }
    loadList();
  }

  // The loading line at the end of the list: when it scrolls into view, the next PAGE loads.
  var _cuoiObs = null, _dangTaiThem = false;
  function theoDoiCuoiDanhSach(node) {
    if (!("IntersectionObserver" in window)) {
      node.onclick = function () { shown += PAGE; loadList(); };
      return;
    }
    if (_cuoiObs && _cuoiObs.root !== listEl) { _cuoiObs.disconnect(); _cuoiObs = null; }   // the column was mounted again
    if (!_cuoiObs) {
      _cuoiObs = new IntersectionObserver(function (ents) {
        if (_dangTaiThem || !ents.some(function (x) { return x.isIntersecting; })) return;
        _dangTaiThem = true;
        shown += PAGE;
        Promise.resolve(loadList()).then(function () { _dangTaiThem = false; }, function () { _dangTaiThem = false; });
      }, { root: listEl, rootMargin: "120px" });
    }
    _cuoiObs.disconnect();
    _cuoiObs.observe(node);
  }

  function moveMenu(anchor, s) {
    var rows = [{
      label: window.t("sess.move_none"), on: !s.project_id,
      run: function () { moveTo(s, ""); },
    }];
    if (projects.length) rows.push({ sep: true });
    projects.forEach(function (p) {
      rows.push({
        label: p.name,
        icon: p.icon || "folder",
        on: s.project_id === p.id,
        run: function () { moveTo(s, p.id); },
      });
    });
    if (!projects.length) {
      rows.push({ sep: true });
      rows.push({ label: window.t("sess.proj_new"), run: function () { newProject(); } });
    }
    openMenu(anchor, rows);
  }

  async function moveTo(s, pid) {
    await post("/sessions/" + encodeURIComponent(s.id) + "/project",
               { project_id: pid, brain: brain() });
    await loadProjects();      // số hội thoại của project vừa đổi
    quenPhienProj();
    renderProjChip();
    dropLists();
    loadList();
  }

  window.JavisChatSide = { mount: mount, refresh: refresh, tab: chonTab, unreadSkipQuery: unreadSkipQuery,
                           chip: renderProjChip, moKhung: openProjDrawer,
                           moKhungCuoc: openCuocDrawer,
                           // Trang Cộng sự mở đúng ngăn kéo này cho MỘT trợ lý (nút "File &
                           // link" trong Cài đặt trợ lý).
                           moKhungAgent: openAgentDrawer,
                           // Trang Cộng sự (0.64.19): một ngăn kéo, công tắc "của trợ lý / chỉ
                           // cuộc này" ở đầu. Cả nút trên thanh đầu lẫn nút trong Cài đặt đi đây.
                           moTaiLieu: openTaiLieuCongSu,
                           // Bảng nổi (menu project) cho trang khác mượn - trang Cộng sự dùng
                           // đúng khuôn này cho bộ chọn nhóm, để hai chỗ nhìn và bấm y nhau.
                           menu: openMenu, dongMenu: closeMenu };
  // Cầu nối cho app.js: hội thoại VỪA được mint id trong lúc đang mở một project thì tự rơi
  // vào project đó. Phải gắn nhãn ngay tại lúc bấm gửi vì id sinh ở phía client, còn hàng
  // trong DB thì tới lượt server xử lý mới có - endpoint tự tạo hàng khi nhận kèm brain.
  window.JavisProjects = {
    current: curProject,
    // The project a new chat of `channel` is born in (2026-11-30): that history column's pick, "" for none. The
    // Partners page sends it with POST /sessions/new, because an assistant's chat is made on the server before its
    // first message, so claim() below never sees it.
    forChannel: function (channel) {
      if (!projectsOnFor(channel)) return "";
      var p = "";
      try { p = localStorage.getItem(projKeyFor(String(channel || ""))) || ""; } catch (e) {}
      return p === "none" ? "" : p;
    },
    // Returns the request (2026-11-15), so the first message of the chat waits for it: the server reads the chat's
    // project at the start of the turn to bring the project's GitHub repos in (main._seed_chat_repos).
    claim: function (sid) {
      var p = mainProject();
      if (!sid || !p || p === "none") return;
      return post("/sessions/" + encodeURIComponent(sid) + "/project",
                  { project_id: p, brain: brain() });
    },
  };

  // Cập nhật khi có lượt chat mới / đổi phiên / đổi brain
  window.addEventListener("javis:sessions-changed", function (e) {
    // 0.491.0: every change of chat, every finished turn and every background message that lands: the chat on
    // screen is read, so its red dot goes out here and on the server.
    markCurrentRead();
    // Performance (2026-11-05): a plain switch to a chat already in the list changes nothing in the list but which row
    // is lit. Re-fetching it (and its GitHub icons) on every click cost two round trips and redrew every row.
    if (e && e.detail && e.detail.reason === "open" && chiToDongDangMo()) return;
    refresh();
  });
  document.addEventListener("visibilitychange", markCurrentRead);
  // Read in this tab or another one: the dot goes away here too.
  window.addEventListener("javis:session-read", function (e) {
    var sid = e && e.detail && e.detail.session_id;
    if (sid) clearDot(sid);
    refreshProjects();
  });
  // Chip phải tự sống KHÔNG phụ thuộc cột trái: refresh() thoát sớm khi chưa mount sidebar,
  // mà chip còn đứng ở màn Javis nơi cột đó chưa bao giờ mount. Đổi phiên là đổi project có
  // hiệu lực, nên bỏ cache rồi vẽ lại.
  window.addEventListener("javis:sessions-changed", function () {
    quenPhienProj();
    renderProjChip();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && pdEl && pdEl.classList.contains("on")) closeProjDrawer();
  });
  // Đổi ngôn ngữ giao diện: phần khung dựng MỘT lần (nút đóng, nút đổi tên) không tự vẽ lại
  // như thân khung, nên bỏ hẳn node đi để lần mở sau dựng lại bằng từ điển mới.
  window.addEventListener("javis:i18n", function () {
    // Sidebar có thể đã dựng trước khi từ điển tải xong. Các nhãn cố định mang data-i18n
    // được applyDom cập nhật; project và danh sách là dữ liệu động nên vẽ lại tại đây.
    if (side) {
      renderProjBar();
      var q = searchEl && searchEl.value.trim();
      if (q) doSearch(q);
      else loadList();
    }
    var dangMo = !!(pdEl && pdEl.classList.contains("on"));
    var laCuoc = pdLaCuoc();
    var ag = pdLaAgent() ? { slug: (agentTS || {}).slug, name: (agentTS || {}).name } : null;
    var id = projChiTiet && projChiTiet.id;
    if (pdEl && pdEl.parentNode) pdEl.parentNode.removeChild(pdEl);
    pdEl = null;
    document.body.classList.remove("pd-open");
    // Mở lại ĐÚNG chế độ đang xem. Trước đây chỉ mở lại project, nên đổi ngôn ngữ trong lúc
    // đang xem file của cuộc là khung biến mất không lý do.
    if (dangMo && laCuoc) openCuocDrawer();
    else if (dangMo && ag && ag.slug) openAgentDrawer(ag.slug, ag.name);
    else if (dangMo && id) openProjDrawer(id);
    renderProjChip();
  });

  function bindGlobal() {
    var gs = document.getElementById("graphSource");
    if (gs) gs.addEventListener("change", refresh);
    // Nút "Lịch sử" ở thanh trên cùng đã bỏ (chủ repo, 06/11/2026: "bỏ nút lịch sử và nút reset hội thoại đi không
    // cần thiết"): danh sách hội thoại đã nằm ở trang Trò chuyện, mục đầu tiên của menu.
    // Prefetch danh sách sau khi cockpit đã yên: mở trang Trò chuyện lần đầu là có sẵn dữ liệu.
    // Kèm danh sách project vì chip ở thanh tiêu đề khung chat cần tên + số file/link ngay,
    // trong khi cột trái (nơi vẫn gọi loadProjects) chỉ mount khi mở trang Trò chuyện.
    setTimeout(function () {
      fetchList().catch(function () {});
      loadProjects();
    }, 1500);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bindGlobal);
  else bindGlobal();
})();
