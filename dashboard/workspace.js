/* workspace.js - trang Cộng sự: chat với từng trợ lý và từng quy trình trên cùng khung chat.

   Ba cột: trái = danh sách (Trợ lý | Quy trình), giữa = khung chat MƯỢN của app (console.js
   mượn/trả node, file này chỉ nhận slot), phải = cài đặt trợ lý hoặc tiến độ + lịch sử chạy.

   Mỗi cộng sự có phiên riêng trong kho phiên (kênh agent:<slug> / workflow:<slug>). Gửi tin
   vẫn đi đường WebSocket thường của app.js; server nhìn kênh của phiên mà rẽ nhánh. Khung
   wf_event (tiến độ từng bước) app.js chuyển vào onWfEvent() ở đây.

   Phần thuần (sapXep, loc, tienDoMoi, apDung, phanTram) phơi ra để test bằng node.
   Ghi chú: KHÔNG dùng ký tự em dash. Chữ hiện ra lấy từ từ điển window.t. */
(function () {
  "use strict";
  var t = function (k, v) { return (window.t ? window.t(k, v) : k); };
  // Gọi sang module nạp chậm (teams.js, packs.js: nap-cham.js, 0.417.0): nạp nhóm nếu chưa có rồi gọi.
  var nhom = function (ten, fn) { return window.JavisNapCham ? window.JavisNapCham.goi(ten, fn) : fn(); };
  // (i) button from info-tip.js; without it (node tests) the explanation is drawn inline.
  function infoBtn() { var J = typeof window !== "undefined" && window.JavisInfo; return J ? J.btn(t("info.more")) : ""; }
  function infoBody(html) {
    var J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.body(html) : '<div class="info-body">' + html + "</div>";
  }
  var ic = function (n, o) { return (window.ic ? window.ic(n, o) : ""); };
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]; }); }
  function khongDau(s) { return String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\u0111/g, "d").replace(/\u0110/g, "D").toLowerCase(); }
  function brain() { try { return window.JavisSessions ? window.JavisSessions.brain() : "brain"; } catch (e) { return "brain"; } }
  async function api(url, opt) { var r = await fetch(url, opt || (wantFresh ? { cache: "no-store" } : undefined)); return r.json(); }
  // 2026-11-28: the list load on Retry asks the server for a NEW copy. fetch-gop.js joins every read of one key to ONE
  // request, so a Retry without it waits behind the very read that hung. The flag is on only while taiDanhSach runs up
  // to its first await, which is when both its reads leave.
  var wantFresh = false;
  function loadListFresh() {
    wantFresh = true;
    try { return taiDanhSach(); } finally { wantFresh = false; }
  }
  function fd(o) { var f = new FormData(); Object.keys(o).forEach(function (k) { f.append(k, o[k]); }); return f; }

  // 2026-12-31: an account that is not the owner gets this very page. `M()` is workspace-member.js while such an account
  // is signed in, else null; each place the two differ asks it (what the account may do comes with its list, S.can).
  function M() { var A = window.JavisAccount; return A && A.member && A.member() ? window.JavisWorkspaceMember || null : null; }
  function avatar(a, size, state) { return window.JavisAvatar ? window.JavisAvatar.html(a, size, state) : ic("bot"); }
  function agentOf(slug) { return S.agents.find(function (a) { return a.slug === slug || a.name === slug; }) || {slug: slug || ""}; }
  // daTai = đã tải được danh sách ÍT NHẤT MỘT LẦN. Phân biệt "brain mới tinh, chưa có cộng sự
  // nào" với "gọi /agents hỏng nên không biết có gì": cả hai đều để lại mảng rỗng, nhưng cái
  // sau mà bày màn khởi đầu "Chưa có cộng sự nào" là nói dối người dùng về một lỗi mạng.
  var opening = 0, ready = false, active = false, pendingCommand = null, daTai = false;
  // Số lần DỰNG trang. Lượt tải danh sách nào bắt đầu ở lần dựng trước (hoặc với brain khác) thì kết
  // quả về muộn bị bỏ, xem taiDanhSach.
  var lanDung = 0;
  // Khung được dựng khi từ điển i18n CHƯA về: mọi t() trong khung khi đó trả về chính cái khoá
  // (`ws.tab_agent`...). Trang này không có data-i18n nên applyDom không cứu được, và nó cũng không
  // tự nghe "javis:i18n"; console.js hỏi cờ này rồi dựng lại trang đúng một lần khi từ điển về.
  var dungKhiChuaCoTuDien = false;
  // Phiên chat của BỘ NÃO CHÍNH đang mở trước khi vào trang này, để lúc rời trang trả khung
  // chat về đúng cuộc đang dở (xem traKhungChat).
  var _phienTruoc = null;
  function chatReady(value) {
    ready = value;
    var input = document.getElementById("chatInput");
    if (input) input.disabled = !value;
    ["plusBtn", "sendBtn"].forEach(function (id) {
      var b = document.getElementById(id);
      if (!b) return;
      if (id === "plusBtn") { b.disabled = !value; return; }
      // Send has two owners: this lock and a running turn in app.js. Set the lock and let app.js
      // decide, so leaving the page mid-turn does not re-enable send.
      b.dataset.wsLock = value ? "" : "1";
      if (window.JavisSyncActiveUI) window.JavisSyncActiveUI(); else b.disabled = !value;
    });
    var files = S.el && S.el.querySelector("#wsFiles"); if (files) files.disabled = !value;
    var run = S.el && S.el.querySelector("#wsRun");
    if (run) run.disabled = !value;
  }
  function onChatState(state) {
    if (!active || !S.el || S.loai !== "agent") return;
    S.el.querySelectorAll(".ws-id .agent-avatar, .aa-preview .agent-avatar, .ws-item.on .agent-avatar").forEach(function (el) { el.dataset.state = state || "idle"; });
  }
  // ---------- phần thuần ----------
  // Xếp theo MỐC GẦN NHẤT chứ không theo tên: cộng sự vừa dùng xong là cộng sự sắp dùng lại.
  // Mục chưa có mốc rơi xuống dưới và xếp theo tên cho ổn định (không nhảy lung tung mỗi lần vẽ).
  // Mục GHIM luôn đứng trước, trong nhóm ghim vẫn xếp theo mốc gần nhất như cũ. Ghim là lời
  // người dùng nói "cái này tôi dùng suốt", nên nó phải thắng mốc thời gian - không thì một
  // cộng sự ghim mà hai tuần không gọi sẽ tụt xuống cuối và cái ghim thành vô nghĩa.
  function sapXep(ds, khoa) {
    return ds.slice().sort(function (a, b) {
      // Javis Core (0.185.0, `system`) is always first, ahead of the pinned ones.
      var sa = a.system ? 1 : 0, sb = b.system ? 1 : 0;
      if (sa !== sb) return sb - sa;
      var ga = a.pinned ? 1 : 0, gb = b.pinned ? 1 : 0;
      if (ga !== gb) return gb - ga;
      var ma = Number(a[khoa] || 0), mb = Number(b[khoa] || 0);
      if (ma !== mb) return mb - ma;
      return String(a.name || "").localeCompare(String(b.name || ""), "vi");
    });
  }
  // ---------- NHÓM: gom cộng sự theo field `group`, giống thư mục dự án bên Trò chuyện ----------
  // Chủ repo 20/09: "làm thêm phần gom nhóm giống bên trò chuyện để có thể gom nhiều agent
  // thành nhóm khác nhau". Trước đó cột trái chỉ có Ô LỌC theo nhóm; chọn "Tất cả" thì
  // danh sách phẳng, hai chục cộng sự của năm nhóm trộn vào nhau. Nay ở chế độ "Tất cả"
  // danh sách chia thành từng nhóm có tiêu đề bấm thu gọn/mở, số người bên phải, và nút
  // "..." để đổi tên cả nhóm. Dữ liệu vẫn là field `group` sẵn có trong frontmatter, nên
  // Studio, ô lọc và menu "Chuyển sang nhóm" đều nhìn thấy cùng một thứ.
  var NHOM_MD = "Chung";
  var KHOA_THU = "javis_ws_thu";                 // localStorage: nhóm đang THU GỌN, theo loại
  function nhomCua(x) { return (String((x && x.group) || "").trim()) || NHOM_MD; }
  function docThu() {
    try { return JSON.parse(localStorage.getItem(KHOA_THU) || "{}") || {}; }
    catch (e) { return {}; }
  }
  function luuThu() { try { localStorage.setItem(KHOA_THU, JSON.stringify(S.thu)); } catch (e) {} }
  // Khoá theo BRAIN + loại (như sổ nhóm trống): hai brain có nhóm trùng tên mà dùng chung sổ thu
  // gọn thì thu ở brain này là bên kia cũng thu theo.
  function khoaThu() { return brain() + "|" + S.loai; }
  function daThu(g) { return (S.thu[khoaThu()] || []).indexOf(g) >= 0; }
  function latThu(g) {
    var ds = S.thu[khoaThu()] || (S.thu[khoaThu()] = []);
    var i = ds.indexOf(g); if (i >= 0) ds.splice(i, 1); else ds.push(g);
    luuThu();
  }
  // Chia danh sách (đã lọc, đã sắp) thành các KHỐI theo thứ tự vẽ. Hàm thuần, test được:
  //   - khối "Đã ghim" đứng đầu nếu có mục ghim;
  //   - đang lọc MỘT nhóm thì phần còn lại là một khối duy nhất (nhãn "Còn lại" chỉ khi
  //     có khối ghim phía trên, như trước);
  //   - "Tất cả" thì mỗi nhóm một khối, xếp theo tên (tiếng Việt), "Chung" xuống cuối vì
  //     đó là chỗ của người chưa được xếp vào đâu, giống "Không thuộc dự án" bên Trò chuyện.
  // `nhomTrong`: nhóm vừa tạo bằng "+ Nhóm mới" mà chưa có ai (xem docNhomTrong) - vẫn vẽ
  // tiêu đề với số 0 để người dùng thấy nhóm mình vừa lập rồi kéo cộng sự vào.
  // `can` (0.175.0, chỉ trợ lý): hàm báo mục nào đang CHỜ BẠN (có việc cần người duyệt hay trả lời). Những mục đó lên
  // một khối riêng đứng TRÊN CẢ khối ghim: chủ repo 16/10/2026 thấy thứ tự "không phù hợp chút nào", việc đang đợi mình
  // nằm lẫn giữa danh sách theo giờ chat. Mỗi mục vẫn chỉ hiện một lần.
  // `isRunning` (2026-12-02, assistants only): the ones with a chat turn being answered right now (blue ring; a
  // background job does not count, 2026-12-03) get a "Running" block right under Javis Core, above "needs you", so whoever is busy is never down the
  // list while the owner chats.
  function gomNhom(ds, nhomLoc, nhomTrong, can, isUnread, isRunning) {
    var ra = [];
    // Javis Core (0.185.0): its own first block, above "needs you" and the pinned ones, with no heading (the row
    // carries the System badge).
    var he = (ds || []).filter(function (x) { return x.system; });
    if (he.length) { ra.push({ he: true, nhom: "", items: he }); ds = (ds || []).filter(function (x) { return !x.system; }); }
    if (typeof isRunning === "function") {
      var busy = (ds || []).filter(function (x) { return isRunning(x); });
      if (busy.length) { ra.push({ running: true, nhom: "", items: busy }); ds = (ds || []).filter(function (x) { return !isRunning(x); }); }
    }
    if (typeof can === "function") {
      var cho = (ds || []).filter(function (x) { return can(x); });
      if (cho.length) { ra.push({ can: true, nhom: "", items: cho }); ds = (ds || []).filter(function (x) { return !can(x); }); }
    }
    var ghim = (ds || []).filter(function (x) { return x.pinned; });
    var thuong = (ds || []).filter(function (x) { return !x.pinned; });
    if (ghim.length) ra.push({ ghim: true, nhom: "", items: ghim });
    // Unread rows (2026-11-27): a block under the pinned ones, out of their group, so the dot is never folded away.
    if (typeof isUnread === "function") {
      var unreadRows = thuong.filter(function (x) { return isUnread(x); });
      if (unreadRows.length) {
        ra.push({ unread: true, nhom: "", items: unreadRows });
        thuong = thuong.filter(function (x) { return !isUnread(x); });
      }
    }
    if (nhomLoc) {
      if (thuong.length) ra.push({ ghim: false, nhom: nhomLoc, items: thuong, theoNhom: false, tieuDe: ra.length > 0 });
      return ra;
    }
    var theo = {};
    thuong.forEach(function (x) { var g = nhomCua(x); (theo[g] = theo[g] || []).push(x); });
    (nhomTrong || []).forEach(function (g) { g = String(g || "").trim(); if (g && g !== NHOM_MD && !theo[g]) theo[g] = []; });
    Object.keys(theo).sort(function (a, b) {
      if (a === NHOM_MD) return 1; if (b === NHOM_MD) return -1;
      return a.localeCompare(b, "vi");
    }).forEach(function (g) { ra.push({ ghim: false, nhom: g, items: theo[g], theoNhom: true, tieuDe: true }); });
    return ra;
  }

  // ---------- TAG của AGENT (0.100.0, docs/dev/agent-tags.md) ----------
  // Agent không còn "một nhóm" mà mang NHIỀU tag; quy trình vẫn dùng nhóm như trên. Vì thế mọi chỗ
  // phân loại ở trang này rẽ theo S.loai: agent đi đường tag, workflow giữ đường nhóm. Lọc theo tag
  // không gom tiêu đề: agent hai tag mà chia theo tag là hiện hai lần trong cùng danh sách.
  // Giá trị lọc "Chưa gắn tag": bắt đầu bằng dấu cách nên không bao giờ trùng tên tag thật (server cắt
  // khoảng trắng hai đầu tag).
  var TAG_NONE = " none";
  // 0.181.0 (owner: "lọc những agent nào đang mở Auto để lựa mà tắt"): one more value in the tag filter, the agents whose
  // Auto is on right now. Same leading-space trick as TAG_NONE, so it never clashes with a real tag.
  var TAG_AUTO = " auto";
  function autoBat(rs, slug) { var r = rs && rs[slug]; return !!(r && r.enabled && r.status === "active"); }
  // An assistant whose file went away (`missing`) or that was retired can never be "on", yet its Auto block is the only
  // place holding the two confirm buttons ("same assistant" / "new assistant") and its old goals. So it counts as shown.
  function autoBlocked(rs, slug) { var r = rs && rs[slug]; return !!(r && (r.status === "missing" || r.status === "retired")); }
  // Javis Core's Auto is always on (owner, 05/11/2026): its row shows the switch on even before the server's list is in.
  function coreAutoRow(x) {
    var r = S.rs[x.slug] || {};
    return { slug: x.slug, name: x.name, enabled: true, status: "active", goals_open: r.goals_open || 0 };
  }
  // A pseudo filter (not a real tag): "untagged" or "Auto on". Real tags go through the tag-key path.
  function laLocGia(v) { return v === TAG_NONE || v === TAG_AUTO; }
  function tagsCua(x) {
    if (x && Array.isArray(x.tags)) return x.tags.map(String);
    // Server cũ chưa trả `tags`: nhóm thật (khác nhãn mặc định) coi như một tag.
    var g = String((x && x.group) || "").trim();
    return g && g !== NHOM_MD ? [g] : [];
  }
  // ĐỊNH DANH tag do HOST cấp (review PR #617 vòng 1, R3): API trả `tag_keys` song song với `tags`, tính bằng
  // Unicode casefold ở server ("Straße" và "STRASSE" là một tag; "Viết" và "Viet" là hai). Trang chỉ so khoá
  // đó, không tự tính. `khoaTag` (NFC + toLowerCase) chỉ là đường lùi khi server cũ chưa trả `tag_keys`.
  function khoaTag(s) { var v = String(s == null ? "" : s); try { v = v.normalize("NFC"); } catch (e) {} return v.toLowerCase(); }
  function tagCap(x) {
    var tg = tagsCua(x);
    var ks = x && Array.isArray(x.tag_keys) && x.tag_keys.length === tg.length ? x.tag_keys.map(String) : null;
    return tg.map(function (g, i) { return { ten: g, key: ks ? ks[i] : khoaTag(g) }; });
  }
  function coTag(x, key) { return tagCap(x).some(function (p) { return p.key === key; }); }
  // Giá trị lọc có thể là KHOÁ (trang tự đặt) hay TÊN (gõ, dữ liệu cũ): đổi về khoá theo dữ liệu host đang có.
  function laKhoa(ds, v) {
    var ra = null;
    (ds || []).some(function (x) { return tagCap(x).some(function (p) { if (p.key === v) { ra = p.key; return true; } return false; }); });
    if (ra != null) return ra;
    (ds || []).some(function (x) { return tagCap(x).some(function (p) { if (p.ten === v) { ra = p.key; return true; } return false; }); });
    return ra != null ? ra : khoaTag(v);
  }
  // Mọi tag đang có trong danh sách: [{ten, key, n}] theo tên tiếng Việt, cộng số agent chưa gắn tag. Dùng Map
  // chứ không object `{}`: tên tag là chữ người dùng gõ, "__proto__" hay "constructor" là tag hợp lệ (R2).
  function demTag(ds) {
    var m = new Map(), khong = 0;
    (ds || []).forEach(function (x) {
      var cap = tagCap(x);
      if (!cap.length) khong++;
      cap.forEach(function (p) {
        if (!m.has(p.key)) m.set(p.key, { ten: p.ten, key: p.key, n: 0 });
        m.get(p.key).n++;
      });
    });
    var ra = thuTuTag(Array.from(m.values()));
    return { tags: ra, khong: khong };
  }
  // 0.454.0: the owner's own tag order (reorder-dialog.js, saved for this page), else by name.
  function thuTuTag(ds) {
    var R = typeof window !== "undefined" && window.JavisReorder;
    return R ? R.sortTags(ds, "tags_agents", function (g) { return g.key; }, function (g) { return g.ten; })
      : ds.sort(function (a, b) { return a.ten.localeCompare(b.ten, "vi"); });
  }

  // `laTag`: lọc theo TAG của agent (nhom = khoá hay tên tag, TAG_NONE = chưa gắn tag). Không truyền: lọc theo nhóm.
  // `rs`: the Auto state map (S.rs), needed only for the TAG_AUTO filter.
  function loc(ds, q, nhom, laTag, rs) {
    var nq = khongDau(q || "").trim();
    var khoa = laTag && nhom && !laLocGia(nhom) ? laKhoa(ds, nhom) : null;
    return ds.filter(function (x) {
      if (laTag) {
        if (nhom === TAG_NONE) { if (tagsCua(x).length) return false; }
        else if (nhom === TAG_AUTO) { if (!autoBat(rs, x.slug)) return false; }
        else if (khoa != null && !coTag(x, khoa)) return false;
      } else if (nhom && (x.group || "Chung") !== nhom) return false;
      if (!nq) return true;
      var text = khongDau([x.name, x.role, x.description, x.slug, laTag ? tagsCua(x).join(" ") : x.group].join(" "));
      return nq.split(/\s+/).every(function (word) { return text.indexOf(word) >= 0; });
    });
  }
  function bucMoi(i) { return { i: i, agent: "", trang_thai: "cho", loi: "" }; }
  function tienDoMoi(n) {
    var buoc = [];
    for (var i = 0; i < n; i++) buoc.push(bucMoi(i));
    return { buoc: buoc, hien_tai: -1, trang_thai: "cho", cho_duyet: null, run_id: "" };
  }
  // Máy trạng thái của MỘT lần chạy, ăn thẳng sự kiện của execute_workflow (server/workflow_chat.py).
  // Tách khỏi phần vẽ để test bằng node: đây là chỗ dễ sai nhất mà nhìn màn hình không ra.
  function apDung(st, ev) {
    var i = Number(ev.i);
    if (ev.type === "start") {
      st.run_id = ev.run_id || "";
      while (st.buoc.length < Number(ev.steps || 0)) st.buoc.push(bucMoi(st.buoc.length));
      st.trang_thai = "dang";
    } else if (ev.type === "step_start") {
      while (st.buoc.length <= i) st.buoc.push(bucMoi(st.buoc.length));
      st.buoc[i].agent = ev.agent || st.buoc[i].agent;
      st.buoc[i].trang_thai = "dang";
      st.hien_tai = i; st.trang_thai = "dang";
    } else if (ev.type === "step_done") {
      // Bước đã mang dấu HỎNG thì không có sự kiện nào sau đó xoá được dấu ấy. Server hiện
      // không còn gửi step_done sau step_error nữa, nhưng luật phải tự đứng được ở đây: máy
      // trạng thái này còn ăn lại sự kiện của phiên cũ, và một tích xanh sai còn tệ hơn
      // không có tích nào.
      if (st.buoc[i] && st.buoc[i].trang_thai !== "loi") st.buoc[i].trang_thai = "xong";
    } else if (ev.type === "step_error") {
      // Bước mà động cơ đã báo lỗi là bước HỎNG, không phải bước "đang làm dở". Trước 0.59.2
      // đây chỉ ghi câu lỗi vào .loi rồi để step_done đè trạng thái thành "xong", nên cột
      // phải hiện tích xanh cho đúng cái bước vừa chết.
      if (st.buoc[i]) { st.buoc[i].trang_thai = "loi"; st.buoc[i].loi = ev.content || st.buoc[i].loi; }
    } else if (ev.type === "wait_user") {
      st.trang_thai = "cho";
      st.cho_duyet = { node: ev.node || "", prompt: ev.prompt || "", task_id: ev.task_id || "", code: ev.code || "" };
    } else if (ev.type === "error") {
      st.trang_thai = "loi";
      // Lỗi của một BƯỚC mang sẵn số bước; lỗi chung (luồng đứt) thì không, lúc đó đánh dấu
      // bước đang chạy. Bước "cho" (chưa tới lượt) giữ nguyên - nó không hỏng, nó không chạy.
      var k = isFinite(i) ? i : st.hien_tai;
      if (k >= 0 && st.buoc[k] && st.buoc[k].trang_thai !== "xong") {
        st.buoc[k].trang_thai = "loi";
        st.buoc[k].loi = ev.content || st.buoc[k].loi;
      }
    } else if (ev.type === "stopped") {
      // Người dùng bấm Dừng giữa chừng. KHÔNG phải lỗi (không có gì hỏng) và cũng không phải
      // xong (chưa ra kết quả), nên nó là một trạng thái thứ ba. Thiếu nhánh này thì máy trạng
      // thái đứng mãi ở "dang": icon bên trái quay không ngừng và cột phải vẫn ghi "Đang chạy
      // Bước 1/3" cho một lần chạy đã chết từ lâu (chủ dự án báo 15/09).
      st.trang_thai = "dung"; st.cho_duyet = null;
      st.buoc.forEach(function (b) { if (b.trang_thai === "dang") b.trang_thai = "cho"; });
    } else if (ev.type === "done") {
      st.trang_thai = "xong"; st.cho_duyet = null;
      // Bước đã hỏng thì KHÔNG đổi thành xong. Server không còn gửi `done` sau một bước hỏng,
      // nhưng luật ở đây phải tự đứng được: máy trạng thái này còn ăn sự kiện của phiên cũ
      // mở lại, và một tích xanh sai còn tệ hơn không có tích nào.
      st.buoc.forEach(function (b) { if (b.trang_thai !== "loi") b.trang_thai = "xong"; });
    }
    return st;
  }
  function phanTram(st) {
    if (!st.buoc.length) return 0;
    if (st.trang_thai === "xong") return 100;
    return Math.round(st.buoc.filter(function (b) { return b.trang_thai === "xong"; }).length / st.buoc.length * 100);
  }

  // ---------- trạng thái trang ----------
  // tabPhai = tab đang mở ở cột phải: "lichsu" (lần chạy + hội thoại cũ của cộng sự này),
  // "files" (cây thư mục MƯỢN của màn chính) hay "cai" (cài đặt trợ lý / tiến độ quy trình).
  //
  // THỨ TỰ (chủ dự án chốt 16/09): Lịch sử trước, rồi Thư mục, Cài đặt sau cùng. Việc hằng
  // ngày là mở lại một hội thoại cũ và mở một file, còn cài đặt trợ lý thì sửa một lần rồi
  // thôi - để nó ở tab đầu là bắt người dùng bấm thêm một cú mỗi lần vào trang.
  // Thứ tự nút là chung, còn tab MỞ SẴN thì khác nhau theo loại: quy trình mở ở Cài đặt vì
  // nút Chạy quy trình nằm ở đó (chủ dự án chốt 17/09) - xem S.tabCua.
  // 0.142.0: tab Thư mục nhường chỗ cho Công việc ("viec", agent-jobs.js): việc của trợ lý từ nhóm, chat riêng và Auto.
  // Cây thư mục vẫn ở màn chính và trang Trò chuyện; tài liệu riêng của trợ lý vẫn mở bằng nút Tài liệu đầu khung chat.
  // Quy trình không có tab Công việc (nó không nhận việc theo agent_key), mở tab đó thì về Cài đặt.
  var TAB_PHAI = ["lichsu", "viec", "cai"];   // ba tab cột phải, thứ tự đúng như lúc vẽ
  // Danh sách trái chỉ vẽ TRANG mục đầu, bấm "Xem thêm" mở thêm TRANG nữa - đúng cỡ trang của
  // cột lịch sử (sessions-ui.js: PAGE = 20) để cả app cùng một nhịp. Brain của chủ dự án có
  // vài chục trợ lý, vẽ hết một lượt là một cột cuộn dài dằng dặc mà chín phần mười số hàng
  // chẳng ai nhìn tới.
  var TRANG = 20;
  // A confirm() answered faster than this was answered by the browser, not by a person (see doiAuto). Measured on
  // the clock that never steps back, so a time sync while the question is open does not read as "at once".
  var CONFIRM_SHOWN_MS = 100;
  function steadyNow() { var p = window.performance; return p && p.now ? p.now() : Date.now(); }
  var S = { loai: "agent", q: "", nhom: "", thu: docThu(), agents: [], workflows: [], chon: { agent: null, workflow: null },
            el: null, tienDo: {}, sessionCuaPhien: {}, tabPhai: "lichsu",
            // T0 nhóm chat team: trạng thái Cộng hưởng theo slug, và các dòng đang chờ server trả lời.
            rs: {}, rsSaving: {}, packSaving: {},
            // An account's page (workspace-member.js): the folder its routes take back, what it may make in this brain,
            // and the partners of its other brains.
            meBrain: "", can: {}, other: [],
            // 2026-12-22: reads of that state asked so far, the one on screen, and switches just saved (takeResonance).
            rsAsked: 0, rsShown: 0, rsKept: {},
            // Huy hiệu việc theo slug (Đang làm, Cần bạn), tách khỏi công tắc Auto: Auto tắt vẫn có thể có việc Đang làm.
            jc: {},
            // 0.205.0: unread count, newest message time and mute per partner (GET /agents/unread).
            // 2026-11-27: unWf, the same count per workflow (the `workflows` part of that answer).
            un: {}, unWf: {},
            // Tab cột phải NHỚ RIÊNG theo loại. Trợ lý mở ở Lịch sử (chốt 16/09, xem TAB_PHAI);
            // quy trình mở ở Cài đặt vì nút Chạy nằm ở đó (chủ dự án chốt 17/09). Dùng chung
            // một ô nhớ thì vừa xem xong hội thoại của một trợ lý, sang quy trình là Lịch sử
            // đè lên và nút Chạy biến mất.
            tabCua: { agent: "lichsu", workflow: "cai" },
            hien: TRANG, lanChay: {},
            menu: null };   // tienDo[session_id] = tiến độ lần chạy đang xem

  // 2026-11-05: the last chat each partner opened in, by brain and channel. It lives outside S (S is rebuilt on every
  // visit), so coming back to a partner opens its chat at once, from app.js's chat cache, while the server confirms
  // it is still the newest one. It is a hint only: the server's answer always wins.
  // 2026-12-21: also kept in this browser across reloads (LAST_CHAT_KEY). After a reload the first click on each
  // partner used to wait for two answers in a row (which chat is newest, then its messages) with nothing on screen,
  // and a server slow at that moment left the chat unopened; now it paints the kept copy of that chat at once.
  var LAST_CHAT_KEY = "javis_ws_last_chat", LAST_CHAT_MAX = 300;
  var _phienGanNhat = {};
  try {
    var keptLast = JSON.parse(localStorage.getItem(LAST_CHAT_KEY) || "{}");
    if (keptLast && typeof keptLast === "object" && !Array.isArray(keptLast)) _phienGanNhat = keptLast;
  } catch (e) {}
  // An account's entry carries whose it is: two accounts on one browser never open each other's remembered chat.
  function whose() { return M() ? "|" + (window.JavisAccount.user ? window.JavisAccount.user() : "") : ""; }
  function khoaGanNhat(item) { return brain() + "|" + kenh(item) + whose(); }

  function danhSach() { return S.loai === "agent" ? S.agents : S.workflows; }
  function kenh(item) { return (S.loai !== "agent" ? "workflow:" : M() ? "member-agent:" : "agent:") + item.slug; }
  function dangChon() { var slug = S.chon[S.loai]; return danhSach().find(function (x) { return x.slug === slug; }) || null; }
  var VI_TRI_KEY = "javis_workspace_view";
  function docViTri() {
    try {
      var v = JSON.parse(localStorage.getItem(VI_TRI_KEY) || "null");
      return v && v.brain === brain() && v.sessionId && (v.who || "") === whose() ? v : null;
    } catch (e) { return null; }
  }
  function luuViTri(id) {
    var item = dangChon();
    if (!id || !item) return;
    try {
      // Signed out since this page loaded (chat-cache.js, "Leaving"): no chat id is stored from then on.
      if (typeof window !== "undefined" && window.JavisChatCache && window.JavisChatCache.left && window.JavisChatCache.left()) return;
      localStorage.setItem(VI_TRI_KEY, JSON.stringify({
        brain: brain(), who: whose() || undefined, kind: S.loai, slug: item.slug, sessionId: id,
        mainSessionId: _phienTruoc,
      }));
    } catch (e) {}
  }
  function cacBuoc(item) { return (item && item.steps) || []; }
  // Khổ màn hình mà cột trái là NGĂN KÉO (xem khối .wspage trong console.css) - phải khớp số
  // 900px bên đó, lệch nhau là nút đóng/mở nói một đằng màn hình làm một nẻo.
  function heptLai() { try { return window.matchMedia("(max-width: 900px)").matches; } catch (e) { return false; } }
  // So theo SLUG chứ không so theo địa chỉ object: taiDanhSach() thay cả mảng bằng object mới
  // sau mỗi lần chạy xong, nên một lời gọi vẽ đang chờ mạng sẽ thấy "khác object" dù vẫn đúng
  // cộng sự đang mở, rồi âm thầm bỏ không vẽ.
  function conDangXem(item) { var x = dangChon(); return !!(item && x && x.slug === item.slug); }

  // Trả `false` khi kết quả đã CŨ (trang đã dựng lại hoặc đổi brain trong lúc chờ mạng): người gọi bỏ
  // qua, không vẽ gì. Ném lỗi khi server không trả danh sách thật, để trang báo lỗi kèm nút Thử lại.
  //
  // Vì sao phải có (chủ repo báo 09/10: "thi thoảng ở phần cộng sự ko thấy gì cả"). Mở app thẳng vào
  // trang Cộng sự: danh sách brain từ server chưa về nên ô chọn brain tạm là brain mặc định, trang tải
  // danh sách của brain đó (rỗng). Brain thật về thì trang dựng lại và tải đúng. Nhưng lượt tải cũ vẫn
  // đang bay, và nếu nó về SAU lượt mới thì nó đè danh sách đúng bằng danh sách rỗng: màn "Chưa có
  // cộng sự nào" dù brain có cả chục trợ lý. Trả lỗi kiểu {"error"} cũng từng bị coi là danh sách rỗng.
  // T0: GET /resonance/agents -> { slug: mục } để dòng trợ lý vẽ công tắc. Đọc hỏng (mạng, lỗi server) thì GIỮ bản
  // đồ cũ: xoá hết công tắc chỉ vì một lần đọc lại hỏng là giấu trạng thái người dùng vừa thấy (review cuối T0, Minor 2).
  function resonanceMap(j, previous) {
    if (!j || !Array.isArray(j.agents)) return previous || {};
    var m = {};
    j.agents.forEach(function (a) { if (a && a.slug) m[a.slug] = a; });
    return m;
  }
  // Đọc trạng thái Cộng hưởng RIÊNG, sau khi danh sách đã hiện: chậm hay lỗi không làm cột trái trống (review cuối T0,
  // Important 2). Bỏ kết quả của brain cũ hay của lần dựng trang cũ.
  async function loadResonance() {
    if (M()) return false;   // Auto is the owner's
    var round = lanDung, b0 = brain(), seq = ++S.rsAsked;
    var j = await api("/resonance/agents?brain=" + encodeURIComponent(b0)).catch(function () { return null; });
    if (round !== lanDung || b0 !== brain()) return false;
    return takeResonance(seq, j);
  }
  // 2026-12-22: several of these reads can be out at once (one per change, one per page build), and they do not
  // always come back in the order they left. Two rules keep an old answer from undoing what the page shows:
  // an answer older than the one on screen is dropped, and a switch the server has just confirmed (`S.rsKept`,
  // see afterToggle) is put back over any answer that was asked no later than that confirmation. The read that the
  // save itself starts counts as "no later": it can be answered from a copy taken before the save. The server raises
  // `config_version` on every change of an assistant, so a read holding a higher one than the save answered has seen
  // something newer than that save, and is believed.
  function readIsNewer(read, saved) {
    return !!saved.agent_key && read.agent_key === saved.agent_key && Number(read.config_version) > Number(saved.config_version);
  }
  function takeResonance(seq, j) {
    if (seq < S.rsShown) return false;
    var next = resonanceMap(j, S.rs);
    if (next === S.rs) return true;   // the read failed: the copy on screen stays
    Object.keys(S.rsKept).forEach(function (slug) {
      var kept = S.rsKept[slug];
      if (seq > kept.asked) delete S.rsKept[slug];
      else if (next[slug] && !readIsNewer(next[slug], kept.row)) next[slug] = Object.assign({}, next[slug], kept.row);
    });
    S.rsShown = seq; S.rs = next;
    return true;
  }
  // Huy hiệu việc trên thẻ trợ lý (0.142.0): GET /agents/jobs/counts, một request cho cả brain. Đọc hỏng thì giữ bản cũ;
  // bỏ kết quả của brain cũ hay của lần dựng trang cũ (cùng luật với loadResonance).
  // Một lượt đếm mỗi lúc (review trước phát hành 0.142.0): sự kiện nhóm dồn dập không được mở nhiều request chồng nhau
  // làm nghẽn luồng phụ của server. Có sự kiện trong lúc đang đếm thì đếm lại đúng một lần sau khi xong.
  var _demDang = false, _demLai = false;
  async function loadJobCounts() {
    var round = lanDung, b0 = brain(), AJ = window.JavisAgentJobs;
    if (!AJ || !AJ.loadCounts) return false;
    if (_demDang) { _demLai = true; return false; }
    _demDang = true;
    var c;
    try { c = await AJ.loadCounts(b0); } finally { _demDang = false; }
    if (_demLai) { _demLai = false; setTimeout(henDemViec, 0); }
    if (round !== lanDung || b0 !== brain() || !c) return false;
    S.jc = c;
    return true;
  }
  // Gộp nhịp: gói nhóm, mục tiêu đổi, việc nền báo về, việc vừa tạo hay huỷ ở tab Công việc đều đọc lại huy hiệu sau 800ms.
  var _henDem = null;

  // 0.205.0 (owner, 17/10/2026): a private partner chat behaves like a messenger thread. The list re-sorts by the newest
  // message (yours, the partner's, or a background result), each row shows its unread count, and notifications can be
  // muted per partner. One request for the whole brain; a burst of events reads it once (same rule as loadJobCounts).
  //
  // 2026-11-27 (owner: "lịch sử hội thoại của agent có dấu chấm đỏ, nhưng agent đấy lại không có ... người dùng sẽ không
  // biết là cái dấu đấy ẩn trong lịch sử hội thoại của agent nào"): the count is built by the server from the red dots
  // of the history rows themselves (each chat's own read mark), so a partner shows a count exactly while some chat of
  // its history shows a dot. Opening a partner no longer marks the partner read: opening a chat reads that chat
  // (sessions-ui.js), its dot goes, and the count follows. Workflows get the same count. The chats running or open on
  // screen are left out, as in the history column (unreadSkipQuery).
  var _unDang = false, _unLai = false, _henUn = null;
  function unreadSkip() {
    try { return (window.JavisChatSide && window.JavisChatSide.unreadSkipQuery && window.JavisChatSide.unreadSkipQuery()) || ""; }
    catch (e) { return ""; }
  }
  async function loadUnread() {
    var round = lanDung, b0 = brain();
    if (_unDang) { _unLai = true; return false; }
    _unDang = true;
    if (M()) {   // an account's unread counts, running turns and list are one answer
      var ok = false;
      try { ok = await taiDanhSach(); } catch (e) {} finally { _unDang = false; }
      if (_unLai) { _unLai = false; setTimeout(henUnread, 0); }
      return ok;
    }
    var d = null;
    try { d = await api("/agents/unread?brain=" + encodeURIComponent(b0) + unreadSkip()); } catch (e) { d = null; } finally { _unDang = false; }
    if (_unLai) { _unLai = false; setTimeout(henUnread, 0); }
    if (round !== lanDung || b0 !== brain() || !d || !d.ok) return false;
    S.un = d.agents || {};
    S.unWf = d.workflows || {};
    S.unBrain = b0;
    S.agents.forEach(function (a) {
      var u = S.un[a.slug];
      if (u && Number(u.last_at) > Number(a.last_chat_at || 0)) a.last_chat_at = Number(u.last_at);
    });
    S.agents = sapXep(S.agents, "last_chat_at");
    return true;
  }
  function henUnread() {
    if (!active) return;
    if (_henUn) clearTimeout(_henUn);
    _henUn = setTimeout(function () {
      _henUn = null;
      if (active) loadUnread().then(function (ok) { if (ok && active) { if (S.el) drawTabUnread(S.el); veDanhSach(); } });
    }, 800);
  }
  // A red dot on the tab (Partners / Workflows) that holds an unread chat, and on the filter button when the filter or
  // the search hides one: a dot anywhere on this page always leads to the row that has it (2026-11-27).
  function tabDotHtml() {
    var label = esc(t("sess.unread"));
    return '<span class="cs-proj-unread ws-tab-unread" role="img" title="' + label + '" aria-label="' + label + '" hidden></span>';
  }
  function drawTabUnread(el) {
    if (!el) return;
    el.querySelectorAll("[data-loai]").forEach(function (b) {
      var dot = b.querySelector(".ws-tab-unread");
      if (dot) dot.hidden = !hasUnread(b.dataset.loai);
    });
  }
  // 2026-11-28 (owner: "khung lịch sử hội thoại cũng hiện dấu chấm đỏ luôn, là lịch sử với công việc ấy"): the red dot of
  // the partner row also shows on the right column tabs. History: another chat of this partner has unread replies (the
  // chat on screen is left out by the server). Jobs: a job of this partner waits for you or failed ("need").
  function rtabDotHtml(tab) {
    var label = esc(t(tab === "viec" ? "ws.rtab_jobs_need" : "sess.unread"));
    return '<span class="cs-proj-unread ws-rtab-dot" data-rtab-dot="' + tab + '" role="img" title="' + label +
      '" aria-label="' + label + '" hidden></span>';
  }
  function rtabDots(x) {
    var laAgent = S.loai === "agent", AJ = typeof window !== "undefined" ? window.JavisAgentJobs : null;
    return {
      lichsu: !!x && chuaDoc(x.slug) > 0,
      viec: !!x && laAgent && !!(S.jc && AJ && AJ.statusOf) && AJ.statusOf(S.jc[x.slug]) === "need"
    };
  }
  function drawRtabDots(el) {
    if (!el) return;
    var on = rtabDots(dangChon());
    el.querySelectorAll("[data-rtab-dot]").forEach(function (d) { d.hidden = !on[d.getAttribute("data-rtab-dot")]; });
  }
  function unreadHidden() {
    if (!S.q && !S.nhom) return false;
    var hien = {};
    loc(danhSach(), S.q, S.nhom, S.loai === "agent", S.rs).forEach(function (x) { hien[x.slug] = 1; });
    return danhSach().some(function (x) { return !hien[x.slug] && chuaDoc(x.slug) > 0; });
  }
  function drawFilterUnread(el) {
    var cur = el && el.querySelector("#wsGroup .cs-proj-cur");
    if (!cur) return;
    var dot = cur.querySelector(".ws-filter-unread"), can = unreadHidden();
    if (can && !dot) {
      var label = esc(t("ws.unread_hidden"));
      cur.insertAdjacentHTML("beforeend", '<span class="cs-proj-unread ws-filter-unread" role="img" title="' + label +
        '" aria-label="' + label + '"></span>');
    } else if (!can && dot) dot.parentNode.removeChild(dot);
  }
  function tatDen(u) { var m = Number((u && u.muted_until) || 0); return m === -1 || m > Date.now() / 1000 ? m : 0; }
  // Unread replies of one row. The chat open on screen is already left out by the server (unreadSkip), so the partner
  // on screen still shows a count while ANOTHER chat of its history has a dot.
  function chuaDoc(slug, loai) {
    var u = ((loai || S.loai) === "workflow" ? S.unWf : S.un)[slug];
    return u ? Number(u.n) || 0 : 0;
  }
  // Is anything unread in the agent list (or the workflow list)? Lights the dot on its tab.
  function hasUnread(loai) {
    var m = loai === "workflow" ? S.unWf : S.un, ds = loai === "workflow" ? S.workflows : S.agents;
    return (ds || []).some(function (x) { var u = m && m[x.slug]; return !!(u && Number(u.n) > 0); });
  }
  // The bell-off mark of a muted partner, in the row's corner cluster next to the time.
  function tinHtml(x) {
    return tatDen(S.un[x.slug]) ? '<span class="tm-muted" title="' + esc(t("ws.muted")) + '" aria-label="' + esc(t("ws.muted")) +
      '">' + ic("bell-off") + "</span>" : "";
  }
  // 2026-11-18 (owner: "đặt số tin chưa đọc sang bên trái đè lên cạnh dưới trái của avatar để tiết kiệm không gian"): the
  // unread pill (grey while muted) sits on the avatar's bottom left corner, on phone and desktop alike. The time keeps the
  // corner cluster to itself, and the collapsed avatar strip (where the cluster hides) still shows who has new messages.
  function soTinHtml(x, loai) {
    var n = chuaDoc(x.slug, loai);
    var tat = (loai || S.loai) === "workflow" ? 0 : tatDen(S.un[x.slug]);
    return n ? '<span class="notification-badge tm-unread ws-av-unread' + (tat ? " is-muted" : "") + '" title="' +
      esc(t("ws.unread_n", { n: n })) + '">' + (n > 99 ? "99+" : String(n)) + "</span>" : "";
  }
  async function datTat(item, choice) {
    var r;
    try { r = await api("/agents/mute", { method: "POST", body: fd({ brain: brain(), slug: item.slug, choice: choice }) }); }
    catch (e) { r = null; }
    if (!r || !r.ok) { S.tagNote = { loi: true, msg: t("ws.mute_err") }; if (active) veTrai(); return; }
    S.tagNote = null;
    S.un[item.slug] = S.un[item.slug] || { n: 0, last_at: 0 };
    S.un[item.slug].muted_until = r.muted_until;
    if (active) veDanhSach();
  }
  function henDemViec() {
    if (M()) { henUnread(); return; }
    // Chỉ đọc khi danh sách trợ lý đang hiện và tab trình duyệt đang mở (review 0.142.0, #6): đếm việc tốn một lượt đọc
    // mỗi trợ lý, không cần chạy cho mọi gói nhóm khi đang xem Quy trình hay tab ẩn. Quay lại thì taiDanhSach đọc lại.
    if (!active || S.loai !== "agent" || (typeof document !== "undefined" && document.hidden)) return;
    if (_henDem) clearTimeout(_henDem);
    _henDem = setTimeout(function () {
      _henDem = null;
      if (active && S.loai === "agent") loadJobCounts().then(function (ok) { if (ok && active && S.loai === "agent") veDanhSach(); });
    }, 800);
  }
  // Bật, tắt Auto của MỘT trợ lý (0.142.0): một hàm cho công tắc trên thẻ và mục Auto trong menu ba chấm, nên hai chỗ
  // dùng chung trạng thái `S.rs`. Khoá trong lúc chờ server (bấm hai lần không gửi hai lệnh); chỉ server xác nhận mới
  // đổi; lỗi thì về đúng trạng thái thật và nói lý do (toggleAgent luôn phát sự kiện tải lại).
  function doiAuto(slug, wantOn) {
    var row = S.rs[slug], RA = window.JavisResonanceAgent;
    if (!RA || !row || S.rsSaving[slug]) return false;
    // Turning Auto on gives full access (2026-11-14), so it is confirmed like turning off with open goals.
    var question = wantOn ? (RA.onConfirmText ? RA.onConfirmText(row) : "") : RA.offConfirmText(row);
    var askedAt = steadyNow();
    if (question && !window.confirm(question)) {
      // 2026-12-22: a browser that no longer shows this page's dialogs answers "no" by itself, at once. Nobody
      // answers a question that fast, so this says why nothing changed. Before, the switch just stayed put.
      if (steadyNow() - askedAt < CONFIRM_SHOWN_MS) S.tagNote = { loi: true, msg: t("resonance.t0_confirm_blocked") };
      drawAutoState();
      return false;
    }
    S.rsSaving[slug] = true; veDanhSach();
    var round = lanDung, b0 = brain();
    RA.toggleAgent(slug, wantOn).then(function (result) {
      // The rows of another brain, or of a later build of this page, are not what this answer speaks of.
      afterToggle(slug, result, round === lanDung && b0 === brain());
      if (!active) return;
      veTrai();
      if (S.loai === "agent") veAuto(dangChon());
    });
    return true;
  }
  // Một lượt bật, tắt vừa có kết quả: gỡ cờ "đang lưu" của ĐÚNG trợ lý đó (lượt khác đang chờ vẫn khoá), kể cả khi
  // người dùng đã rời trang; lỗi thì giữ lý do dưới thanh lọc, thành công thì gỡ câu báo lỗi cũ (review cuối T0).
  // 2026-12-22: the save answers with the assistant as it now is, and the switch shows that at once. Before, the
  // card was redrawn from the copy read earlier and only changed when the whole list had been read again: late
  // on a slow server, and never when that read failed, although the save had gone through.
  function afterToggle(slug, result, sameList) {
    delete S.rsSaving[slug];
    var saved = sameList === false ? null : savedAutoState(result);
    if (saved && S.rs[slug]) {
      S.rs[slug] = Object.assign({}, S.rs[slug], saved);
      // Kept over older reads only when something was saved: a refusal changed nothing a read could have missed.
      if (result.ok) S.rsKept[slug] = { asked: S.rsAsked, row: saved };
    }
    S.tagNote = result && result.ok ? null
      : { loi: true, msg: t("resonance.t0_failed", { error: (result && result.error) || "" }) };
  }
  // What one save tells about the assistant, as fields of its `S.rs` row; null when it tells nothing (the request
  // never arrived). An accepted save that names no assistant is a turn-off of one that was never registered.
  function savedAutoState(result) {
    var a = result && result.agent;
    if (a) return { registered: true, agent_key: a.agent_key, enabled: !!a.enabled, status: a.status || "unregistered",
                    config_version: a.config_version };
    return result && result.ok ? { enabled: false } : null;
  }
  // The Auto state of the brain just arrived: the cards, and the line under the filter bar that asks about a whole
  // pack (it appears and goes with that state, so it is redrawn with the cards).
  function drawAutoState() {
    if (S.el) veThanhNhom(S.el);
    veDanhSach();
  }
  // One draw of the list for answers that arrive in the same turn.
  var listTimer = 0;
  function listSoon() {
    if (listTimer) return;
    listTimer = setTimeout(function () { listTimer = 0; if (active && S.el) veDanhSach(); }, 0);
  }
  var meAsked = 0, meShown = 0;      // an account's list: asked so far, and the newest one on screen
  async function taiDanhSach() {
    var lan = lanDung, b0 = brain();
    var b = encodeURIComponent(b0);
    if (M()) {
      var ask = ++meAsked, mine = await M().load(b0, unreadSkip(), wantFresh);
      if (lan !== lanDung || b0 !== brain()) return false;
      if (ask < meShown) return true;      // a list asked for later is on screen already
      meShown = ask;
      S.meBrain = mine.brain; S.can = mine.can; S.un = mine.un; S.jc = mine.jc;
      S.agents = sapXep(mine.agents, "last_chat_at"); S.workflows = sapXep(mine.workflows, "last_run_at");
      daTai = true;
      loadElsewhere(lan);
      return true;
    }
    // `prompt=0` = danh sách NHẸ. Đo trên brain 14 trợ lý: kèm system prompt là 366 KB, bỏ ra
    // còn 2.9 KB - 99% số byte là thứ cột trái không bao giờ hiện. Qua mạng nhà, 366 KB là cả
    // giây cột trái trống trơn mỗi lần mở trang (chủ dự án 22/09: mở trang Cộng sự từ linh vật
    // vẫn lag). Prompt của ĐÚNG trợ lý đang sửa do studio.js lấy riêng qua /agents/get.
    var r = await Promise.all([api("/agents?brain=" + b + "&prompt=0&system=1"), api("/workflows?brain=" + b)]);
    if (lan !== lanDung || b0 !== brain()) return false;
    if (!r[0] || !Array.isArray(r[0].agents) || !r[1] || !Array.isArray(r[1].workflows)) {
      throw new Error((r[0] && r[0].error) || (r[1] && r[1].error) || "list");
    }
    // T0 nhóm chat team: trạng thái Cộng hưởng của MỌI trợ lý trong một request riêng (không gọi theo từng dòng), đọc
    // SAU khi danh sách đã có: tới đâu vẽ lại tới đó. Chưa về hay lỗi thì dòng không có công tắc (không đoán).
    // 2026-11-13: the three answers usually land together (one batched request), so the list is drawn once for all of
    // them (listSoon), not once each.
    loadResonance().then(function (ok) { if (ok && active && S.loai === "agent") { if (S.el) veThanhNhom(S.el); listSoon(); veAuto(dangChon()); } });
    loadJobCounts().then(function (ok) { if (ok && active && S.loai === "agent") listSoon(); });
    loadUnread().then(function (ok) { if (ok && active) { if (S.el) drawTabUnread(S.el); listSoon(); } });
    loadAcc();
    S.agents = sapXep(r[0].agents, "last_chat_at");
    S.workflows = sapXep(r[1].workflows.filter(function (w) { return w.status === "active"; }), "last_run_at");
    daTai = true;
    return true;
  }

  // The partners of an account's other brains, once per drawing of the page and only when it has another brain: they
  // stand under the list and on the start screen, and a press goes to that brain and opens the partner there.
  var otherFor = 0;
  function loadElsewhere(lan) {
    var gs = document.getElementById("graphSource");
    if (otherFor === lan || !gs || Array.prototype.filter.call(gs.options || [], function (o) { return !o.disabled; }).length < 2) return;
    otherFor = lan;
    M().loadElsewhere(S.meBrain, S.agents).then(function (rows) {
      if (lan !== lanDung || !active || !rows.length) return;
      S.other = rows; veDanhSach();
      if (S.loai === "agent" && !S.agents.length) veKhoiDau(true);
    }).catch(function () {});
  }
  function elsewhereHtml() {
    var q = S.loai === "agent" && !S.nhom ? loc(S.other, S.q, "", true) : [];
    if (!q.length) return "";
    return '<div class="ws-glabel">' + esc(t("ws.elsewhere")) + "</div>" + q.map(function (x) {
      return '<button type="button" class="ws-item ws-item-else" data-else="' + S.other.indexOf(x) + '"><span class="ws-item-ic">' + avatar(x, 40) +
        '</span><span class="ws-item-text"><span class="ws-item-top"><strong>' + esc(x.name) + "</strong></span><small>" + esc(x.brain_name) + "</small></span></button>";
    }).join("");
  }
  function wireElsewhere(host) {
    host.querySelectorAll("[data-else]").forEach(function (b) {
      b.onclick = function () {
        var x = S.other[+b.dataset.else], gs = document.getElementById("graphSource");
        if (!x || !gs || !Array.prototype.some.call(gs.options, function (o) { return o.value === x.brain_ui && !o.disabled; })) return;
        pendingCommand = { kind: "agent", slug: x.slug, sid: "", resolve: function () {} };
        gs.value = x.brain_ui;
        try { localStorage.setItem("javis.graphSource", x.brain_ui); } catch (e) {}
        gs.dispatchEvent(new Event("change"));   // console.js draws this page again on the new brain
      };
    });
  }

  // ---------- what accounts made (server/account_agents.py, 2026-12-22) ----------
  // A partner or workflow an account writes is a draft outside the brain: nothing of the owner's runs it until the
  // owner reads it here and taps "Duyệt". What an account deletes waits here too, to be put back. Nothing: no section.
  var ACC = { pending: [], trash: [], busy: "", open: null, err: "" };
  async function loadAcc() {
    var b0 = brain(), r = null;
    try { r = await api("/account-items?brain=" + encodeURIComponent(b0)); } catch (e) { return; }
    if (b0 !== brain() || !r || r.ok === false) return;
    ACC.pending = r.pending || []; ACC.trash = r.trash || [];
    drawAcc();
  }
  function accRow(x, i, kind) {
    var sub = kind === "p"
      ? t(x.update ? "wsacc.sub_update" : "wsacc.sub_new", { ai: x.account || t("wsacc.someone") })
      : t("wsacc.sub_deleted", { ai: x.account || t("wsacc.someone") });
    return '<div class="ws-acc-row"><span class="ws-acc-ic">' + ic(x.what === "workflow" ? "workflow" : "bot") + '</span>' +
      '<div class="ws-acc-tx"><b>' + esc(x.name || x.slug) + '</b><small>' + esc(sub) + '</small></div>' +
      '<button type="button" class="ws-acc-btn' + (kind === "p" ? " pri" : "") + '" data-acc="' + kind + i + '"' +
      (ACC.busy ? " disabled" : "") + '>' + esc(t(kind === "p" ? "wsacc.approve" : "wsacc.restore")) + '</button></div>';
  }
  function drawAcc() {
    var host = S.el && S.el.querySelector("#wsAcc");
    if (!host) return;
    if (!ACC.pending.length && !ACC.trash.length) { host.hidden = true; host.innerHTML = ""; return; }
    host.hidden = false;
    host.innerHTML = '<div class="ws-acc-h"><span>' + esc(t("wsacc.title")) + '</span>' + infoBtn() + '</div>' +
      infoBody(esc(t("wsacc.info"))) +
      ACC.pending.map(function (x, i) { return accRow(x, i, "p"); }).join("") +
      ACC.trash.map(function (x, i) { return accRow(x, i, "t"); }).join("");
    host.onclick = onAccClick;
  }
  function onAccClick(e) {
    var b = e.target.closest("button[data-acc]");
    if (!b || b.disabled) return;
    var kind = b.dataset.acc.charAt(0), i = +b.dataset.acc.slice(1);
    if (kind === "p" && ACC.pending[i]) return openApprove(ACC.pending[i]);
    if (kind === "t" && ACC.trash[i]) return restoreAcc(ACC.trash[i]);
  }
  async function postAcc(url, body) {
    try {
      var r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      var d = await r.json().catch(function () { return {}; });
      return { ok: r.ok && d.ok !== false, error: d.error || "" };
    } catch (e) { return { ok: false, error: "" }; }
  }
  function toastAcc(msg, bad) { try { if (window.JavisToast) window.JavisToast(msg, bad); } catch (e) {} }
  async function restoreAcc(x) {
    ACC.busy = "t"; drawAcc();
    var r = await postAcc("/account-items/restore", { brain: brain(), id: x.id });
    ACC.busy = "";
    toastAcc(r.ok ? t("wsacc.restored") : (r.error || t("wsacc.err")), !r.ok);
    await loadAcc();
    if (r.ok) loadListFresh();
  }
  // The draft to read, in a popup: centered on a wide screen, a sheet from the bottom on a phone (.ws-acc-pop).
  function closeApprove() {
    var p = document.getElementById("wsAccPop");
    if (p) p.remove();
    ACC.open = null; ACC.err = "";
  }
  function openApprove(x) {
    closeApprove();
    ACC.open = x;
    var wrap = document.createElement("div");
    wrap.id = "wsAccPop";
    wrap.className = "ws-acc-bg";
    wrap.innerHTML = '<div class="ws-acc-pop" role="dialog" aria-modal="true" aria-labelledby="wsAccPopT">' +
      '<div class="ws-acc-pop-h"><b id="wsAccPopT">' + esc(x.name || x.slug) + '</b>' +
      '<button type="button" class="ws-acc-x" data-accx="1" aria-label="' + esc(t("wsacc.close")) + '">' + ic("x") + '</button></div>' +
      '<small class="ws-acc-who">' + esc(t(x.update ? "wsacc.sub_update" : "wsacc.sub_new", { ai: x.account || t("wsacc.someone") })) + '</small>' +
      '<pre class="ws-acc-text">' + esc(x.text || "") + '</pre>' +
      '<div class="ws-acc-err" role="alert"></div>' +
      '<div class="ws-acc-pair"><button type="button" class="ws-acc-btn" data-accx="1">' + esc(t("wsacc.later")) + '</button>' +
      '<button type="button" class="ws-acc-btn pri" data-accok="1">' + esc(t("wsacc.approve")) + '</button></div></div>';
    document.body.appendChild(wrap);
    wrap.addEventListener("click", function (e) {
      if (e.target === wrap || e.target.closest("[data-accx]")) return closeApprove();
      if (e.target.closest("[data-accok]")) approveAcc(wrap);
    });
    wrap.addEventListener("keydown", function (e) { if (e.key === "Escape") closeApprove(); });
    var ok = wrap.querySelector("[data-accok]");
    if (ok) ok.focus();
  }
  async function approveAcc(wrap) {
    var x = ACC.open;
    if (!x || ACC.busy) return;
    ACC.busy = "p";
    var btn = wrap.querySelector("[data-accok]");
    if (btn) btn.disabled = true;
    var r = await postAcc("/account-items/approve", { brain: brain(), what: x.what, slug: x.slug, hash: x.hash });
    ACC.busy = "";
    if (!r.ok) {
      var box = wrap.querySelector(".ws-acc-err");
      if (box) box.textContent = r.error || t("wsacc.err");
      if (btn) btn.disabled = false;
      loadAcc();
      return;
    }
    closeApprove();
    toastAcc(t("wsacc.approved"));
    await loadAcc();
    loadListFresh();
  }

  // A small "Loading..." line with a spinner (.pg-loading in console.css), shared look with the Teams page.
  function dangTaiHtml(key) {
    return '<div class="pg-loading" role="status" aria-live="polite">' + esc(t(key)) + '</div>';
  }

  // ---------- dựng khung ----------
  function render(el, opts) {
    // Đọc TRƯỚC khi vẽ gì: khung bên dưới dùng t() ngay lúc dựng. Thiếu JavisI18n thì không bao giờ
    // có sự kiện để dựng lại, nên coi như đã xong thay vì đòi một lần dựng lại không ai gọi.
    dungKhiChuaCoTuDien = !!(window.JavisI18n && window.JavisI18n.ready && !window.JavisI18n.ready());
    S.el = el; active = true; ready = false;
    // DỰNG LẠI TỪ ĐẦU, không nối tiếp lần trước. Trang này còn được dựng lại NGAY TẠI CHỖ khi
    // người dùng đổi bộ não (console.js gọi thẳng renderPage, không đi qua navigateTo nên roi()
    // KHÔNG chạy), và lúc đó mọi thứ còn sót lại đều là của brain cũ:
    //   - một moPhien đang chờ mạng sẽ mở phiên của brain cũ vào khung chat vừa dựng
    //     (chủ dự án 22/09: "khung chat hiển thị dữ liệu của hội thoại cũ") -> opening++ cắt nó;
    //   - _phienTruoc trỏ vào cuộc chính của brain cũ, rời trang là mở nhầm nó ra;
    //   - danh sách cũ mà `daTai` vẫn true thì brain mới chưa tải xong đã bày nhầm màn khởi đầu.
    opening++; lanDung++;
    dongMenu();            // menu nổi của lần dựng trước neo vào <body>, không chết theo DOM cũ
    _phienTruoc = null;
    S.sessionCuaPhien = {}; S.tienDo = {}; S.lanChay = {};
    S.agents = []; S.workflows = []; S.other = []; daTai = false;
    S.meBrain = ""; S.can = {};      // of the brain before: nothing is made or saved until this brain's list is here
    el.innerHTML =
      '<div class="wspage" id="wsPage">' +
        '<aside class="ws-left" id="wsLeft">' +
          '<div class="ws-seg"><button type="button" data-loai="agent">' + ic("bot") + ' ' + esc(t("ws.tab_agent")) + tabDotHtml() + '</button>' +
          '<button type="button" data-loai="workflow">' + ic("workflow") + ' ' + esc(t("ws.tab_workflow")) + tabDotHtml() + '</button></div>' +
          // Ô tìm KHÔNG mở sẵn (chủ repo yêu cầu): cột trái chỉ rộng 210-260px, một ô nhập
          // nằm đó suốt ngày ăn mất một dòng mà chín trên mười lần người dùng không gõ gì.
          // Bấm nút kính lúp mới bung ra, gõ xong xoá hết rồi rời đi là nó tự thu lại.
          '<div class="ws-filters" id="wsFilters">' +
            // Thanh chọn nhóm: ĐÚNG khuôn thanh project của cột trái trang Trò chuyện (nút mở
            // bảng nổi + nút tạo nhóm), thay cho ô <select> cũ. Chủ repo 20/09: "xem phần
            // project trong trò chuyện thì agent làm tương tự".
            '<div class="cside-proj ws-nhom-bar" id="wsGroup"></div>' +
            // Ô nhập được GIEO LẠI từ S.q, và nút mang aria-controls trỏ vào nó: câu đang lọc
            // phải luôn NHÌN THẤY ĐƯỢC. Dựng khung với ô rỗng trong khi S.q còn chữ là danh
            // sách thiếu người mà không có gì trên màn hình giải thích vì sao.
            '<button type="button" class="ws-ico ws-search-btn" id="wsSearchBtn" aria-controls="wsSearch" ' +
            'aria-expanded="' + (S.q ? "true" : "false") + '" ' +
            'title="' + esc(t("ws.search_ph")) + '" aria-label="' + esc(t("ws.search_ph")) + '">' + ic("search") + '</button>' +
            // data-esc: khai với trình sửa note (console.js _neOTextNgoai) rằng ô này TỰ xử
            // Esc. Bộ bắt phím của trình sửa gắn ở mức document + capture nên nếu không khai
            // thì Esc ở đây đóng mất file đang mở thay vì xoá chữ đang gõ.
            '<input class="ws-search" id="wsSearch" data-esc' + (S.q ? "" : " hidden") + ' value="' + esc(S.q) + '" placeholder="' + esc(t("ws.search_ph")) + '">' +
          '</div>' +
          // 2026-11-09 (owner): "Đang tải" while the list is on its way, instead of an empty column people took for
          // a frozen page. veDanhSach replaces it with the list (or the empty-state text once loaded).
          // 2026-12-22: partners and workflows that accounts wrote (drafts to approve) or deleted (to restore).
          '<div class="ws-acc" id="wsAcc" hidden></div>' +
          '<div class="ws-list" id="wsList">' + dangTaiHtml("ws.loading_list") + '</div>' +
          '<div class="ws-resize ws-resize-left" data-resize="left" role="separator" aria-orientation="vertical" tabindex="0" ' +
            'aria-label="' + esc(t("ws.resize_list")) + '" title="' + esc(t("ws.resize_hint")) + '"></div>' +
          '<div class="ws-left-foot"><button type="button" class="ws-btn" id="wsNew"' + (M() ? " hidden" : "") + '>' + ic("plus") + ' ' + esc(t("ws.new_item")) + '</button>' +
          '<button type="button" class="ws-btn" id="wsImport">' + ic("upload-cloud") + ' ' + esc(t("ws.upload_agent")) + '</button>' +
          '<button type="button" class="ws-btn" id="wsStore">' + ic("package") + ' Javis Store</button></div>' +
        '</aside>' +
        '<div class="ws-main">' +
          '<div class="ws-bar">' +
            '<button type="button" class="ws-ico" id="wsLeftBtn" title="' + esc(t("ws.toggle_list")) + '">' + ic("panel-left") + '</button>' +
            // 2026-11-26 (owner): on a phone the button is the paperclip alone, so the label also lives in title/aria-label.
            '<button type="button" class="ws-btn" id="wsFiles" title="' + esc(nhanNutTaiLieu()) + '" aria-label="' + esc(nhanNutTaiLieu()) + '">' +
              ic("paperclip") + ' <span class="ws-files-lbl">' + esc(nhanNutTaiLieu()) + '</span></button>' +
            '<button type="button" class="ws-btn" id="wsNewChat">' + esc(t("sess.new_chat")) + '</button>' +
            // 2026-11-30: the project this chat with the assistant is in (sessions-ui.js renderProjChip draws it, the
            // chip alone since the paperclip is already here). Empty, and hidden, for a chat in no project.
            '<span class="proj-chip-host ws-proj-host" data-proj-only></span>' +
            // Bộ icon chưa đóng gói "panel-right" (xem icons.manifest.json) và thêm icon mới
            // phải chạy gen_icons tải mạng - lật gương panel-left bằng CSS rẻ hơn mà cùng nghĩa.
            '<button type="button" class="ws-ico lat" id="wsRightBtn" title="' + esc(t("ws.toggle_panel")) + '">' + ic("panel-left") + '</button>' +
          '</div>' +
          // 2026-11-30 (owner: "cái mục lục để cao lên trùng dòng với tên của agent"): the name row also holds a slot
          // that this file never rewrites, where chat-marks.js puts its "≡ n/m" outline button on a phone, instead of
          // leaving it over the first message. #wsIdentity is redrawn whole on every open, so the slot sits beside it.
          '<div class="ws-idrow">' +
            '<div class="ws-id" id="wsIdentity">' + dangTaiHtml("ws.loading_chat") + '</div>' +
            '<span class="ws-marks-host"></span>' +
          '</div>' +
          // Màn khởi đầu: danh sách rỗng thì không có phiên nào để mở, ô nhập bị khoá, nên
          // chỗ khung chat là hai nút tạo. Nằm TRƯỚC #wsSlot trong DOM cho thuận mắt, còn
          // khung chat thì ẩn đi bằng lớp .onboard-on (xem console.css).
          '<div class="ws-onboard" id="wsOnboard" hidden></div>' +
          '<div class="ws-slot" id="wsSlot"></div>' +
          // Chỗ đứng cho TRÌNH SỬA khi mở một file .md từ chat hay từ cây thư mục, y như
          // #chatPageEdit của trang Trò chuyện. Thiếu nó thì _borrowNoteEditor() không tìm
          // được khung nào để mượn và cú bấm vào link file lặng lẽ không làm gì cả.
          '<div class="ws-edit" id="wsEdit" data-ne-host></div>' +
        '</div>' +
        '<aside class="ws-right" id="wsRight">' +
          '<button type="button" class="ws-ico ws-panel-close" aria-label="' + esc(t("common.close")) + '">' + ic("x") + '</button>' +
          '<div class="ws-resize ws-resize-right" data-resize="right" role="separator" aria-orientation="vertical" tabindex="0" ' +
            'aria-label="' + esc(t("ws.resize_panel")) + '" title="' + esc(t("ws.resize_hint")) + '"></div>' +
          // Hai tab của cột phải: Cài đặt | Thư mục. Dùng lại đúng lớp .cside-tabs/.cside-pane
          // của cột trái trang Trò chuyện - cùng một kiểu tab, không đẻ bộ lớp thứ hai.
          // 2026-11-28 (owner): on a narrow screen a tab that is not chosen shows only its icon (console.css), so the
          // label sits in a span that CSS can hide, and the name stays in aria-label and title.
          '<div class="cside-tabs ws-rtabs">' +
            '<button type="button" class="cside-tab" data-rtab="lichsu" title="' + esc(t("ws.tab_history")) + '" aria-label="' + esc(t("ws.tab_history")) + '">' +
              ic("history") + ' <span class="ws-rtab-lbl">' + esc(t("ws.tab_history")) + '</span>' + rtabDotHtml("lichsu") + '</button>' +
            '<button type="button" class="cside-tab" data-rtab="viec" title="' + esc(t("ws.tab_jobs")) + '" aria-label="' + esc(t("ws.tab_jobs")) + '">' +
              ic("list-todo") + ' <span class="ws-rtab-lbl">' + esc(t("ws.tab_jobs")) + '</span>' + rtabDotHtml("viec") + '</button>' +
            '<button type="button" class="cside-tab" data-rtab="cai" title="' + esc(t("ws.tab_settings")) + '" aria-label="' + esc(t("ws.tab_settings")) + '">' +
              ic("settings") + ' <span class="ws-rtab-lbl">' + esc(t("ws.tab_settings")) + '</span></button>' +
          '</div>' +
          '<div class="cside-pane ws-rpane" data-rpane="cai" id="wsRightSet"></div>' +
          '<div class="cside-pane ws-rpane" data-rpane="lichsu" id="wsRightHistory"></div>' +
          '<div class="cside-pane ws-rpane" data-rpane="viec" id="wsRightJobs"></div>' +
        '</aside>' +
      '</div>';
    if (opts && opts.borrow) opts.borrow(el.querySelector("#wsSlot"));
    el.querySelectorAll("[data-loai]").forEach(function (b) { b.onclick = function () { S.loai = b.dataset.loai; S.nhom = ""; S.hien = TRANG; luuChon(); chonSan(); veTrai(); chonMacDinh(); }; });
    noiODoTim(el);
    el.querySelectorAll("[data-rtab]").forEach(function (b) { b.onclick = function () { chonTabPhai(b.dataset.rtab); }; });
    el.querySelector(".ws-panel-close").onclick = function () { datPhai(false); };
    el.querySelector("#wsNew").onclick = function () { taoMoi(S.loai); };
    el.querySelector("#wsImport").onclick = function () {
      if (window.JavisStudio) window.JavisStudio.importItems(async function () {
        if (!active) return;
        await taiDanhSach(); chonSan(); veTrai(); chonMacDinh();
      });
    };
    // Một ngăn kéo cho cả hai phạm vi (của trợ lý / chỉ cuộc này), công tắc nằm ở đầu ngăn.
    // Quy trình không có tài liệu riêng, nên ở tab Quy trình nút này vẫn mở tài liệu của cuộc.
    el.querySelector("#wsFiles").onclick = function () {
      if (!ready || !window.JavisChatSide) return;
      var x = dangChon();
      if (S.loai === "agent" && x && window.JavisChatSide.moTaiLieu) window.JavisChatSide.moTaiLieu(x.slug, x.name);
      else window.JavisChatSide.moKhungCuoc();
    };
    el.querySelector("#wsStore").onclick = function () { nhom("packs", function () { if (window.JavisPacks && window.JavisPacks.moKho) window.JavisPacks.moKho(S.loai, "workspace", t("page.workspace.label")); }); };
    el.querySelector("#wsNewChat").onclick = function () { var x = dangChon(); if (x) moPhien(x, true); };
    var page = el.querySelector("#wsPage");
    el.querySelector("#wsLeftBtn").onclick = function () { page.classList.toggle("left-open"); };
    el.querySelector("#wsRightBtn").onclick = function () { datPhai(!phaiDangHien()); };
    // 0.243.0: on a phone or a narrow window the right column is a drawer over the chat, so
    // picking a conversation in its History tab closes it and the chat shows straight away,
    // as the left list already does. A wide screen keeps the column open: there is room.
    el.querySelector("#wsRightHistory").addEventListener("click", function (e) {
      if (!manRong() && e.target.closest && e.target.closest(".cside-item")) datPhai(false);
    });
    // Cột phải (Lịch sử, Công việc, Cài đặt) MẶC ĐỊNH ẨN ở màn rộng (0.142.0, chủ repo chốt 14/10/2026): khung chat rộng
    // ra, bấm nút ở góc phải là hiện; lựa chọn được nhớ. Màn hẹp thì cột phải vốn là ngăn kéo đóng sẵn, không đổi.
    if (manRong() && !nhoPhaiHien()) page.classList.add("right-open");
    theoKhoMan();
    // Bề rộng hai cột kéo được ở đường biên (0.142.0), nhớ qua localStorage.
    apBeRong(page);
    noiKeoBien(page);
    // Chạm NỀN MỜ (pseudo-element của chính .wspage nên cú chạm rơi vào page) = đóng ngăn kéo.
    // Màn hẹp: ngăn kéo che gần hết bề ngang nên nếu không có đường này thì mở ra là kẹt.
    page.addEventListener("click", function (e) {
      if (e.target !== page) return;
      page.classList.remove("left-open"); page.classList.remove("right-open");
    });
    // Nhớ chỗ đang đứng: mở lại trang mà rơi về mục đầu danh sách thì mỗi lần ghé qua trang
    // khác rồi quay lại là mất chỗ, trong khi cộng sự đang dùng thường chỉ là một hai mục.
    try { var l = localStorage.getItem("javis_ws_loai"); if (l === "agent" || l === "workflow") S.loai = l; S.chon.agent = localStorage.getItem("javis_ws_agent"); S.chon.workflow = localStorage.getItem("javis_ws_workflow"); } catch (e) {}
    try { var r = localStorage.getItem("javis_ws_rtab"); S.tabPhai = TAB_PHAI.indexOf(r) >= 0 ? r : "lichsu"; } catch (e) { S.tabPhai = "lichsu"; }
    // Chỉ tab của TRỢ LÝ được nhớ qua localStorage. Quy trình mở trang là về Cài đặt: "khởi
    // đầu vào luôn cài đặt" là điều chủ dự án muốn, nhớ tab cũ qua F5 là làm ngược lại.
    S.tabCua = { agent: S.tabPhai, workflow: "cai" };
    S.tabPhai = S.tabCua[S.loai] || S.tabPhai;
    chonTabPhai(S.tabPhai);
    nhoPhienTruoc();
    loadFirstList(lanDung);
  }
  // 2026-11-28 (owner, screenshot: back on this page after the Teams page, stuck on "Loading the conversation…" and
  // the send button did nothing): send opens only once the list is in AND a chat is open (ready). The list load of a
  // drawing had no time limit and a stale answer (the brain changed mid-load) was dropped without a word, so a read
  // that never came back left the page locked for good while app.js skipped every send (canSend() false).
  // Now: past LIST_WAIT_MS the error and its Retry show (Retry asks for a FRESH copy, see lamLai); a stale answer on
  // a drawing that still owns the page loads again; a load that lands after a Retry already drew stays out.
  var LIST_WAIT_MS = 16000;
  var drawnFor = 0;   // the drawing (lanDung) whose list has been drawn and its chat opened
  function loadFirstList(lanNay, attempt, fresh) {
    attempt = attempt || 0;
    var isCurrent = function () { return active && lanNay === lanDung && drawnFor !== lanNay; };
    var slow;
    var slowCheck = function () {
      if (!isCurrent()) return;
      if (reconnecting()) { slow = setTimeout(slowCheck, OPEN_RECHECK_MS); return; }
      showListError(t("ws.err_list_slow"));
    };
    slow = setTimeout(slowCheck, LIST_WAIT_MS);
    return (fresh ? loadListFresh() : taiDanhSach()).then(function (moi) {
      clearTimeout(slow);
      if (!isCurrent()) return;
      if (moi === false) {
        if (attempt < 2) return loadFirstList(lanNay, attempt + 1, true);
        throw new Error("list");
      }
      drawnFor = lanNay;
      clearOpenError();
      if (pendingCommand) { var cmd = pendingCommand; pendingCommand = null; selectCommand(cmd); }
      else { chonSan(); veTrai(); chonMacDinh(); }
    }).catch(function () {
      clearTimeout(slow);
      if (!isCurrent()) return;
      if (pendingCommand) { pendingCommand.resolve(false); pendingCommand = null; }
      showListError(t("ws.err_list"));
    });
  }
  // The list error replaces the "Loading…" line (a spinner beside an error reads as "still trying").
  function showListError(msg) {
    var el = S.el && S.el.querySelector("#wsIdentity");
    if (el) el.innerHTML = "";
    veLoi(msg);
  }
  async function selectCommand(cmd) {
    S.loai = cmd.kind; S.chon[cmd.kind] = cmd.slug; S.q = ""; S.nhom = "";
    luuChon(); veTrai();
    var item = dangChon();
    if (!item) { cmd.resolve(false); return; }
    cmd.resolve(await moPhien(item, false, cmd.sid));
  }
  // `sid` (tuỳ chọn): mở ĐÚNG hội thoại đó thay vì cuộc gần nhất của cộng sự này. Hòm thư
  // truyền vào, vì mẩu thư trỏ tới một hội thoại CỤ THỂ - kết quả việc nền của tuần trước
  // không nằm ở cuộc mới nhất.
  function openCommand(kind, slug, sid) {
    return new Promise(function (resolve) {
      var cmd = {kind: kind, slug: slug, sid: sid || "", resolve: resolve};
      if (active) { selectCommand(cmd); return; }
      if (!window.JavisNav) { resolve(false); return; }
      if (pendingCommand) pendingCommand.resolve(false);
      pendingCommand = cmd;
      window.JavisNav.go("workspace");
    });
  }
  // Mở trang Cộng sự ở ĐÚNG tab (menu nhanh của linh vật: "Trợ lý" / "Quy trình"). Khác
  // openCommand ở chỗ không nhắm tới một cộng sự cụ thể: chỉ chuyển tab rồi để chonMacDinh()
  // chọn mục gần nhất. Ghi localStorage TRƯỚC khi đổi trang, vì render() dựng lại S.loai từ
  // đó - đặt S.loai xong mới điều hướng thì render() lấy giá trị cũ ghi đè lên ngay.
  function openTab(kind) {
    var loai = kind === "workflow" ? "workflow" : "agent";
    // KHÔNG đụng vào S.q: ô tìm là một node DOM đang hiện chữ, xoá trạng thái mà không xoá ô
    // là danh sách đầy đủ nằm dưới một câu lọc vẫn nhìn thấy được. Nhóm thì khác - veTrai()
    // vẽ lại ô chọn theo S.nhom nên hai bên vẫn khớp.
    S.loai = loai; S.nhom = "";
    luuChon();
    if (active) { chonSan(); veTrai(); chonMacDinh(); return true; }
    if (!window.JavisNav) return false;
    window.JavisNav.go("workspace");
    return true;
  }
  function luuChon() { try { localStorage.setItem("javis_ws_loai", S.loai); if (S.chon.agent) localStorage.setItem("javis_ws_agent", S.chon.agent); if (S.chon.workflow) localStorage.setItem("javis_ws_workflow", S.chon.workflow); } catch (e) {} }

  // ---------- ô tìm thu gọn ----------
  // Nút kính lúp bung ô nhập ra; ô nhập RỖNG mà mất tiêu điểm thì tự thu lại. Esc xoá chữ,
  // vẽ lại danh sách đầy đủ rồi thu - nếu chỉ thu mà không xoá thì danh sách vẫn đang lọc
  // theo một câu không còn nhìn thấy ở đâu, và người dùng tưởng cộng sự của mình biến mất.
  function moODoTim(el, mo) {
    var o = el.querySelector("#wsSearch"), nut = el.querySelector("#wsSearchBtn");
    if (!o || !nut) return;
    o.hidden = !mo;
    nut.setAttribute("aria-expanded", mo ? "true" : "false");
    if (mo) o.focus(); else nut.focus();
  }
  function noiODoTim(el) {
    var o = el.querySelector("#wsSearch"), nut = el.querySelector("#wsSearchBtn");
    if (!o || !nut) return;
    nut.onclick = function () { if (o.hidden) moODoTim(el, true); else if (!o.value.trim()) moODoTim(el, false); else o.focus(); };
    o.oninput = function (e) { S.q = e.target.value; S.hien = TRANG; veDanhSach(); };
    o.onblur = function () { if (!o.value.trim()) { o.hidden = true; nut.setAttribute("aria-expanded", "false"); } };
    o.onkeydown = function (e) {
      if (e.key !== "Escape" && e.key !== "Esc") return;
      e.preventDefault(); e.stopPropagation();
      o.value = ""; S.q = ""; S.hien = TRANG; veDanhSach(); moODoTim(el, false);
    };
  }

  // ---------- tab cột phải ----------
  // Cây thư mục là node MƯỢN của màn chính, chỉ có MỘT bản. Rời tab (hay rời trang) mà không
  // trả thì màn chính và trang Trò chuyện mất hẳn panel Vault - cùng bài học với tab Thư mục
  // của trang Trò chuyện (xem sessions-ui.js chonTab).
  function traCayThuMuc() { try { if (window.JavisVaultPanel) window.JavisVaultPanel.giveBack(); } catch (e) {} }
  function chonTabPhai(tab) {
    var el = S.el; if (!el) return;
    S.tabPhai = TAB_PHAI.indexOf(tab) >= 0 ? tab : "cai";
    if (S.tabPhai === "viec" && (S.loai !== "agent" || M())) S.tabPhai = M() ? "lichsu" : "cai";   // jobs are the owner's
    if (S.tabCua) S.tabCua[S.loai] = S.tabPhai;
    // Tab của quy trình chỉ sống trong lần mở trang này (xem S.tabCua), không ghi xuống.
    if (S.loai !== "workflow") { try { localStorage.setItem("javis_ws_rtab", S.tabPhai); } catch (e) {} }
    el.querySelectorAll("[data-rtab]").forEach(function (b) { b.classList.toggle("active", b.dataset.rtab === S.tabPhai); });
    el.querySelectorAll("[data-rpane]").forEach(function (p) { p.classList.toggle("on", p.dataset.rpane === S.tabPhai); });
    var jb = el.querySelector('[data-rtab="viec"]');
    if (jb) jb.hidden = S.loai !== "agent" || !!M();
    drawRtabDots(el);
    // Bản cũ mượn cây thư mục ở đây; trả lại phòng khi một phiên trước còn giữ nó.
    traCayThuMuc();
    if (S.tabPhai === "viec") ganCongViec(dangChon());
    // Rời tab Công việc (sang Lịch sử, Cài đặt hay Quy trình): gỡ tab đó, kẻo nó vẫn hỏi server mỗi 20 giây và tải lại theo
    // mọi sự kiện nhóm cho tới khi rời trang (review 0.142.0).
    else if (_congViec) { _congViec.destroy(); _congViec = null; }
  }

  // Tab Công việc (agent-jobs.js): gắn lại mỗi khi đổi trợ lý hay mở tab, tải tươi từ server.
  var _congViec = null;
  function ganCongViec(item) {
    var host = S.el && S.el.querySelector("#wsRightJobs");
    if (_congViec) { _congViec.destroy(); _congViec = null; }
    if (!host) return;
    if (!item || S.loai !== "agent" || !window.JavisAgentJobs) { host.innerHTML = ""; return; }
    _congViec = window.JavisAgentJobs.mount(host, { slug: item.slug, name: item.name || item.slug, brain: brain,
      noAssign: !!item.system,
      // Trợ lý KHÁC trong brain: người nhận việc kiểm chứng khi bấm "Giao kiểm chứng" trên một thẻ.
      agents: function () {
        return S.agents.filter(function (a) { return a.slug !== item.slug; })
          .map(function (a) { return { slug: a.slug, name: a.name || a.slug }; });
      },
      openChat: function (sid) { var x = dangChon(); if (x) moPhien(x, false, sid); },
      // The chat beside the tab is this assistant's: its running turn shows at the top of the tab.
      liveTurn: function () { return window.JavisChatLive ? window.JavisChatLive.turn() : null; },
      openTeam: function (teamId, taskId) {
        // teams.js nạp chậm (nap-cham.js, 0.417.0): chờ nó rồi mở.
        nhom(["congviec", "teams"], function () {
          if (window.JavisTeams && window.JavisTeams.open) window.JavisTeams.open(teamId, taskId);
        });
      },
      openWork: function () { if (window.JavisNav && window.JavisNav.go) window.JavisNav.go("kanban"); },
      // A workflow run the assistant took part in: open that workflow on this page, on the run's chat when it has one.
      openWorkflow: function (wfSlug, sid) { if (wfSlug) openCommand("workflow", wfSlug, sid || ""); } });
  }

  // (0.62.0 đã bỏ hàm dongBoNhomForm ở đây. Nó tồn tại chỉ để vá một xung đột tự gây ra:
  // form "Cài đặt trợ lý" từng có ô nhóm RIÊNG, nên chuyển nhóm ở cột trái xong bấm Lưu là
  // ô cũ ghi đè ngược. Nay form không còn ô nhóm và server giữ nguyên nhóm khi form không
  // gửi `group`, nên không còn gì để đồng bộ.)
  // ---------- bộ chọn NHÓM: thanh + bảng nổi, cùng khuôn với project bên Trò chuyện ----------
  // Nhóm TRỐNG (tạo bằng "+ Nhóm mới" mà chưa kéo ai vào) không tồn tại ở đâu trên đĩa - nhóm
  // là tập hợp cộng sự có cùng `group` - nên nhớ tạm trong localStorage theo brain và loại; hễ
  // có cộng sự mang tên nhóm đó là xoá khỏi sổ vì nhóm đã "thật".
  var KHOA_NHOM_TRONG = "javis_ws_nhom_trong";
  function khoaTrong() { return brain() + "|" + S.loai; }
  function docNhomTrong() {
    if (M()) return [];      // the owner's empty groups of this browser; an account has no groups to make
    try { var o = JSON.parse(localStorage.getItem(KHOA_NHOM_TRONG) || "{}") || {}; return (o[khoaTrong()] || []).slice(); }
    catch (e) { return []; }
  }
  function luuNhomTrong(ds) {
    try {
      var o = JSON.parse(localStorage.getItem(KHOA_NHOM_TRONG) || "{}") || {};
      o[khoaTrong()] = ds; localStorage.setItem(KHOA_NHOM_TRONG, JSON.stringify(o));
    } catch (e) {}
  }
  function demNhom() { var m = {}; danhSach().forEach(function (x) { var g = nhomCua(x); m[g] = (m[g] || 0) + 1; }); return m; }
  // Mọi nhóm đang có (trừ "Chung"), nhóm thật lẫn nhóm trống, xếp theo tên tiếng Việt.
  function tenCacNhom() {
    var dem = demNhom(), ds = Object.keys(dem).filter(function (g) { return g !== NHOM_MD; });
    docNhomTrong().forEach(function (g) { if (g && g !== NHOM_MD && ds.indexOf(g) < 0) ds.push(g); });
    return ds.sort(function (a, b) { return a.localeCompare(b, "vi"); });
  }
  function nhanNhom(g) { return !g ? t("ws.all_groups") : g === NHOM_MD ? t("ws.group_none") : g; }
  // Ở tab trợ lý `S.nhom` giữ KHOÁ tag (không phải tên): truyền tên vào cũng được, đổi về khoá ngay ở đây.
  function chonNhom(g) {
    S.nhom = g || "";
    if (S.loai === "agent" && S.nhom && !laLocGia(S.nhom)) S.nhom = laKhoa(danhSach(), S.nhom);
    S.hien = TRANG; S.tagNote = null; veTrai();
  }
  function taoNhomMoi() {
    var ten = window.prompt(t("ws.group_ask"), "");
    if (ten == null) return;
    ten = String(ten).trim();
    if (!ten) return;
    if (ten !== NHOM_MD && !demNhom()[ten]) {
      var ds = docNhomTrong(); if (ds.indexOf(ten) < 0) { ds.push(ten); luuNhomTrong(ds); }
    }
    chonNhom(ten);
  }
  // Xoá nhóm = đưa mọi cộng sự trong nhóm về "Chưa xếp nhóm" (group mặc định) và bỏ khỏi sổ
  // nhóm trống. Không xoá cộng sự nào.
  async function xoaNhom(g) {
    var ds = danhSach().filter(function (x) { return nhomCua(x) === g; });
    if (ds.length && !window.confirm(t("ws.group_delete_ask", { ten: g, n: ds.length }))) return;
    for (var i = 0; i < ds.length; i++) {
      var r = await api("/capability/meta", { method: "POST", body: fd({ kind: S.loai, slug: ds[i].slug, brain: brain(), group: "" }) });
      if (!r || !r.ok) { veLoi((r && r.error) || t("ws.err_meta")); break; }
    }
    luuNhomTrong(docNhomTrong().filter(function (x) { return x !== g; }));
    var th = S.thu[khoaThu()] || []; var j = th.indexOf(g); if (j >= 0) { th.splice(j, 1); luuThu(); }
    if (S.nhom === g) S.nhom = "";
    await taiDanhSach();
    if (!active) return;
    veTrai(); veGiua(dangChon());
  }
  function moBangNhom(neo) {
    var cs = window.JavisChatSide; if (!cs || !cs.menu) return;
    var dem = demNhom();
    var rows = [
      { label: t("ws.all_groups"), icon: "layers", on: !S.nhom, run: function () { chonNhom(""); } },
      { label: t("ws.group_none"), icon: "circle", right: String(dem[NHOM_MD] || 0), on: S.nhom === NHOM_MD,
        run: function () { chonNhom(NHOM_MD); } },
    ];
    var ds = tenCacNhom();
    if (ds.length) rows.push({ sep: true });
    ds.forEach(function (g) {
      rows.push({ label: g, icon: "folder", right: String(dem[g] || 0), on: S.nhom === g,
                  run: function () { chonNhom(g); },
                  acts: M() ? null : [{ icon: "ellipsis-vertical", title: t("ws.group_acts"),
                           run: function () { moChucNangNhom(neo, g); } }] });
    });
    if (!M()) {
      rows.push({ sep: true });
      rows.push({ label: t("ws.group_new_row"), run: function () { taoNhomMoi(); } });
    }
    cs.menu(neo, rows);
  }
  // Hộp chức năng của MỘT nhóm, đi sâu trong cùng bảng nổi (như project bên Trò chuyện).
  function moChucNangNhom(neo, g) {
    var cs = window.JavisChatSide; if (!cs || !cs.menu) return;
    cs.menu(neo, [
      { label: g, icon: "folder", wrap: true, run: function () { chonNhom(g); } },
      { sep: true },
      { label: t("ws.group_only"), icon: "folder-open", run: function () { chonNhom(g); } },
      { label: t("ws.group_rename"), icon: "pencil", run: function () { doiTenNhom(g); } },
      { label: t("ws.group_delete"), icon: "trash-2", run: function () { xoaNhom(g); } },
    ]);
  }
  function veThanhNhom(el) {
    var bar = el.querySelector("#wsGroup"); if (!bar) return;
    if (S.loai === "agent") { veThanhTag(bar); return; }
    var icNhom = !S.nhom ? "layers" : S.nhom === NHOM_MD ? "circle" : "folder";
    bar.innerHTML =
      '<button type="button" class="cs-proj-cur" title="' + esc(t("ws.group_pick_title")) + '">' +
        '<span class="cs-proj-name">' + ic(icNhom) + ' ' + esc(nhanNhom(S.nhom)) + '</span>' +
        '<span class="cs-proj-caret">' + ic("chevron-down") + '</span></button>' +
      (S.nhom ? '<button type="button" class="cs-proj-x" title="' + esc(t("ws.group_clear_title")) + '">' + ic("x") + '</button>' : '') +
      (M() ? "" : '<button type="button" class="cs-proj-add" title="' + esc(t("ws.group_add_title")) + '">' + ic("folder-plus") + '</button>');
    var cur = bar.querySelector(".cs-proj-cur"); if (cur) cur.onclick = function (e) { moBangNhom(e.currentTarget); };
    var x = bar.querySelector(".cs-proj-x"); if (x) x.onclick = function () { chonNhom(""); };
    var add = bar.querySelector(".cs-proj-add"); if (add) add.onclick = function () { taoNhomMoi(); };
  }

  // ---------- thanh lọc TAG của agent (cùng khuôn thanh nhóm, khác dữ liệu) ----------
  // Không có nút "tạo tag" ở đây: một tag chỉ có nghĩa khi gắn lên agent, nên tạo tag nằm trong bộ
  // chọn "Gắn tag" của từng agent (veMenuTag). Đổi tên và xoá tag đi đường server một lần cho cả brain.
  // Nhãn của giá trị lọc: `S.nhom` là KHOÁ; tên hiển thị lấy từ dữ liệu host (cách viết gặp trước).
  function nhanTag(k) {
    if (!k) return t("ws.tag_all");
    if (k === TAG_NONE) return t("ws.tag_none");
    if (k === TAG_AUTO) return t("ws.tag_auto");
    var g = demTag(danhSach()).tags.find(function (x) { return x.key === k; });
    return g ? g.ten : k;
  }
  function veThanhTag(bar) {
    var ic0 = !S.nhom ? "layers" : S.nhom === TAG_NONE ? "circle" : S.nhom === TAG_AUTO ? "zap" : "tag";
    // 0.195.0: the bar markup is shared with the Teams page (tag-picker.js), so both look and behave the same.
    bar.innerHTML =
      window.JavisTagPicker.barHtml({ label: nhanTag(S.nhom), icon: ic0, canClear: !!S.nhom,
                                      pickTitle: t("ws.tag_pick_title"), clearTitle: t("ws.tag_clear_title") }) +
      // Kết quả thao tác tag (gộp tag, lỗi một phần) nằm ngay dưới thanh, sống tới lần thao tác kế.
      (S.tagNote ? '<div class="ws-tag-note' + (S.tagNote.loi ? " loi" : "") + '" role="status">' +
        esc(S.tagNote.msg) + '<button type="button" class="ws-tag-note-x" title="' + esc(t("common.close")) + '">' +
        ic("x") + '</button></div>' : '') +
      // 2026-11-11: assistants of one Store pack that wait for "same assistant?" are answered with one button here,
      // not card by card (resonance-agent.js draws the line; nothing waits, nothing is drawn).
      packConfirmHtml();
    var cur = bar.querySelector(".cs-proj-cur"); if (cur) cur.onclick = function (e) { moBangTag(e.currentTarget); };
    var x = bar.querySelector(".cs-proj-x"); if (x) x.onclick = function () { chonNhom(""); };
    var nx = bar.querySelector(".ws-tag-note-x"); if (nx) nx.onclick = function () { S.tagNote = null; veThanhTag(bar); };
    bar.querySelectorAll("[data-pack-confirm]").forEach(function (b) {
      b.onclick = function () { confirmPackAuto(b.getAttribute("data-pack-confirm"), bar); };
    });
  }
  function packConfirmHtml() {
    var RA = window.JavisResonanceAgent;
    if (!RA || !RA.packConfirmHtml) return "";
    var rows = Object.keys(S.rs || {}).map(function (k) { return S.rs[k]; });
    return RA.packConfirmHtml(RA.missingByPack(rows), S.packSaving);
  }
  // One click answers "same assistant" for the whole pack. Locked while the request is out; a failure says why under
  // the bar. The reload of the real state comes from the event confirmPack always fires.
  function confirmPackAuto(packId, bar) {
    var RA = window.JavisResonanceAgent;
    if (!RA || !RA.confirmPack || !packId || S.packSaving[packId]) return false;
    S.packSaving[packId] = true; veThanhTag(bar);
    RA.confirmPack(packId).then(function (result) {
      delete S.packSaving[packId];
      S.tagNote = result && result.ok ? null
        : { loi: true, msg: t("resonance.pack_confirm_failed", { error: (result && result.error) || "" }) };
      if (active && S.el) veThanhNhom(S.el);
    });
    return true;
  }
  function moBangTag(neo) {
    var cs = window.JavisChatSide; if (!cs || !cs.menu) return;
    var dem = demTag(danhSach());
    var rows = [
      { label: t("ws.tag_all"), icon: "layers", right: String(danhSach().length), on: !S.nhom, run: function () { chonNhom(""); } },
      { label: t("ws.tag_none"), icon: "circle", right: String(dem.khong), on: S.nhom === TAG_NONE,
        run: function () { chonNhom(TAG_NONE); } },
    ];
    if (window.JavisResonanceAgent && !M()) {
      var soAuto = danhSach().filter(function (x) { return autoBat(S.rs, x.slug); }).length;
      rows.push({ label: t("ws.tag_auto"), icon: "zap", right: String(soAuto), on: S.nhom === TAG_AUTO,
        run: function () { chonNhom(TAG_AUTO); } });
    }
    if (dem.tags.length) rows.push({ sep: true });
    dem.tags.forEach(function (g) {
      rows.push({ label: g.ten, icon: "tag", right: String(g.n), on: S.nhom === g.key,
                  run: function () { chonNhom(g.key); },
                  acts: M() ? null : [{ icon: "ellipsis-vertical", title: t("ws.tag_acts"), run: function () { moChucNangTag(neo, g); } }] });
    });
    // 0.454.0: drag the tags into the owner's own order.
    if (dem.tags.length > 1 && window.JavisReorder && !M()) {
      rows.push({ sep: true });
      rows.push({ label: t("reorder.menu_tags"), icon: "arrow-up-down", run: function () {
        var R = window.JavisReorder;
        R.open({ title: t("reorder.title_tags"), items: dem.tags.map(function (g) { return { id: g.key, label: g.ten, icon: "tag" }; }),
          save: function (keys) { return R.saveTags("tags_agents", keys); } });
      } });
    }
    cs.menu(neo, rows);
  }
  // `g` = {ten, key}: gửi server TÊN (server tự so theo khoá), giữ trạng thái trang theo KHOÁ.
  function moChucNangTag(neo, g) {
    var cs = window.JavisChatSide; if (!cs || !cs.menu) return;
    cs.menu(neo, [
      { label: g.ten, icon: "tag", wrap: true, run: function () { chonNhom(g.key); } },
      { sep: true },
      { label: t("ws.tag_only"), icon: "filter", run: function () { chonNhom(g.key); } },
      { label: t("ws.tag_rename"), icon: "pencil", run: function () { doiTenTag(g); } },
      { label: t("ws.tag_delete"), icon: "trash-2", run: function () { xoaTag(g); } },
    ]);
  }
  // Kết quả thao tác hàng loạt của server: chỉ báo xong khi KHÔNG agent nào lỗi; có lỗi thì nói rõ
  // bao nhiêu agent chưa đổi, các agent khác đã đổi (server đã ghi từng file).
  function baoKetQuaTag(r, ten) {
    if (r && r.ok) { S.tagNote = r.merged ? { msg: t("ws.tag_merged", { ten: ten }), loi: false } : null; return; }
    var hong = (r && r.failed) || [];
    S.tagNote = { loi: true, msg: hong.length
      ? t("ws.tag_partial", { n: hong.length, ds: hong.map(function (f) { return f.slug; }).join(", ") })
      : ((r && r.error) || t("ws.err_meta")) };
  }
  async function doiTenTag(g) {
    var moi = window.prompt(t("ws.tag_rename_ask", { ten: g.ten }), g.ten);
    if (moi == null) return;
    moi = String(moi).trim();
    if (!moi || moi === g.ten) return;
    var r;
    try { r = await api("/agents/tags/rename", { method: "POST", body: fd({ brain: brain(), from_tag: g.ten, to_tag: moi }) }); }
    catch (e) { r = { ok: false, error: String((e && e.message) || e) }; }
    if (S.nhom === g.key && r && r.ok) S.nhom = r.tag_key || khoaTag(r.tag || moi);
    await taiDanhSach();
    if (!active) return;
    baoKetQuaTag(r, (r && r.tag) || moi);
    veTrai(); veGiua(dangChon());
  }
  async function xoaTag(g) {
    var n = danhSach().filter(function (x) { return coTag(x, g.key); }).length;
    if (n && !window.confirm(t("ws.tag_delete_ask", { ten: g.ten, n: n }))) return;
    var r;
    try { r = await api("/agents/tags/delete", { method: "POST", body: fd({ brain: brain(), tag: g.ten }) }); }
    catch (e) { r = { ok: false, error: String((e && e.message) || e) }; }
    if (S.nhom === g.key && r && r.ok) S.nhom = "";
    await taiDanhSach();
    if (!active) return;
    baoKetQuaTag(r, g.ten);
    veTrai(); veGiua(dangChon());
  }

  // 2026-11-16 (owner): an assistant's drawer has a Learned tab next to its documents, so the button says both. A
  // workflow has no documents or lessons of its own (the button opens the chat's documents), so it keeps "Documents".
  function nhanNutTaiLieu() { return t(S.loai === "agent" ? "ws.docs_learned" : "ws.files_links"); }

  function veTrai() {
    var el = S.el; if (!el) return;
    if (M()) {
      if (S.loai === "workflow" && daTai && !S.workflows.length) S.loai = "agent";
      el.querySelector(".ws-seg").hidden = !S.workflows.length;
      el.querySelector("#wsNew").hidden = S.loai !== "agent" || !S.can.agent;
      el.querySelector("#wsPage").classList.toggle("ws-readonly", S.loai === "workflow");
    }
    el.querySelectorAll("[data-loai]").forEach(function (b) { b.classList.toggle("on", b.dataset.loai === S.loai); });
    drawTabUnread(el);
    var lbl = el.querySelector(".ws-files-lbl"); if (lbl) lbl.textContent = nhanNutTaiLieu();
    var filesBtn = el.querySelector("#wsFiles");
    if (filesBtn) { filesBtn.title = nhanNutTaiLieu(); filesBtn.setAttribute("aria-label", nhanNutTaiLieu()); }
    if (S.loai === "agent") {
      // Tag không có "tag trống": tag tồn tại khi có agent mang nó. Tag đang lọc vừa bị đổi tên hay
      // xoá (ở tab khác, sau F5) thì về "Tất cả agent".
      if (S.nhom && !laLocGia(S.nhom)) {
        var kLoc = laKhoa(danhSach(), S.nhom);
        S.nhom = danhSach().some(function (x) { return coTag(x, kLoc); }) ? kLoc : "";
      }
    } else {
      var nhoms = demNhom();
      // Nhóm trống đã có người thì thành nhóm thật, bỏ khỏi sổ.
      var trong = docNhomTrong(), conTrong = trong.filter(function (g) { return !nhoms[g]; });
      if (conTrong.length !== trong.length) luuNhomTrong(conTrong);
      if (S.nhom && !nhoms[S.nhom] && conTrong.indexOf(S.nhom) < 0) S.nhom = "";
    }
    veThanhNhom(el);
    el.querySelector("#wsNew").innerHTML = ic("plus") + " " + esc(S.loai === "agent" ? t("ws.new_agent") : t("ws.new_workflow"));
    el.querySelector("#wsImport").innerHTML = ic("upload-cloud") + ' ' + esc(t(S.loai === "agent" ? "ws.upload_agent" : "ws.upload_workflow"));
    veDanhSach();
  }
  // Quy trình này có lần chạy nào ĐANG chạy không? Đọc thẳng từ S.tienDo (máy trạng thái ăn
  // wf_event) chứ không nuôi một cờ riêng: cờ riêng thì lúc chạy xong, lỗi, hay dừng chờ duyệt
  // phải nhớ tắt ở cả ba chỗ, quên một chỗ là icon quay mãi không dừng. apDung() đã đặt
  // trang_thai về "xong"/"loi"/"cho" ở cả ba đường đó, nên chỉ cần so đúng một giá trị.
  function dangChay(slug) {
    return Object.keys(S.tienDo).some(function (sid) {
      return S.sessionCuaPhien[sid] === slug && S.tienDo[sid] && S.tienDo[sid].trang_thai === "dang";
    });
  }
  // Danh sách trái. Ba việc dễ sai gộp ở đây, nên nói rõ từng cái:
  //
  // 1. MỤC ĐÃ GHIM phải NHÌN RA ĐƯỢC. Bản 0.59.14 có ghim (sapXep đưa lên đầu) nhưng dấu ghim
  //    lại nằm BÊN TRONG thẻ <strong> của cái tên, mà thẻ đó cắt chữ bằng ellipsis - tên dài
  //    một chút là dấu ghim bị cắt mất, danh sách trông y như chưa ghim gì (chủ dự án báo
  //    16/09 kèm ảnh). Nay dấu ghim là một ô RIÊNG, không nằm trong phần bị cắt, và phía trên
  //    khối ghim có một dòng nhãn "Đã ghim" như cột lịch sử vẫn làm - liếc một cái là biết
  //    đâu là mục mình kéo lên, đâu là phần xếp theo thời gian.
  // 2. Chỉ vẽ TRANG đầu, còn lại nằm sau nút "Xem thêm".
  // 3. Nhãn nhóm chỉ hiện khi CÓ mục ghim: danh sách không ghim gì mà vẫn đội hai dòng nhãn
  //    thì chỉ tổ chật cột.
  function veDanhSach() {
    var el = S.el; if (!el) return;
    var laTag = S.loai === "agent";
    var ds = loc(danhSach(), S.q, S.nhom, laTag, S.rs), chon = S.chon[S.loai];
    var host = el.querySelector("#wsList");
    drawFilterUnread(el);
    drawRtabDots(el);
    var trong = (S.q || S.nhom || laTag) ? [] : docNhomTrong();
    // Not loaded yet (a tab switch or a toggle before the first list arrived): still loading, not "nothing here".
    if (!daTai && !ds.length) { anTheMini(); host.__wsHtml = null; host.innerHTML = dangTaiHtml("ws.loading_list"); return; }
    if (!ds.length && !trong.length) {
      var nhomTrong = !laTag && !!(S.nhom && !S.q && docNhomTrong().indexOf(S.nhom) >= 0);
      anTheMini(); host.__wsHtml = null;
      host.innerHTML = '<div class="ws-empty">' + esc(t(nhomTrong ? "ws.group_empty_hint" : M() ? "ws.member_empty" : "ws.empty")) + '</div>' + elsewhereHtml();
      wireElsewhere(host);
      return;
    }
    if (S.hien < TRANG) S.hien = TRANG;
    // Vẽ theo KHỐI (xem gomNhom). Nhóm đang thu gọn chỉ còn hàng tiêu đề, không tính vào
    // trang; phân trang đếm MỤC đã vẽ chứ không đếm tiêu đề. Agent (tag) không chia khối theo tag:
    // một khối ghim và một khối còn lại, mỗi agent đúng một lần dù mang bao nhiêu tag.
    var html = "", daVe = 0, tong = 0;
    var can = laTag && S.jc ? function (x) { var c = S.jc[x.slug]; return !!(c && c.needs_you); } : null;
    // 2026-11-27: unread rows form their own block right under the pinned ones, as in the history column ("Chưa đọc"),
    // so a row with a dot is never on a later page or inside a folded group.
    var isUnread = function (x) { return chuaDoc(x.slug) > 0; };
    var AJ = typeof window !== "undefined" ? window.JavisAgentJobs : null;
    var isRunning = laTag && S.jc && AJ && AJ.statusOf
      ? function (x) { return AJ.statusOf(S.jc[x.slug]) === "run"; } : null;
    gomNhom(ds, laTag ? (S.nhom || "*") : S.nhom, trong, can, isUnread, isRunning).forEach(function (n) {
      var thu = n.theoNhom && daThu(n.nhom);
      if (n.he) { /* no heading: the System badge on the row says it */ }
      else if (n.running) html += '<div class="ws-glabel ws-glabel-run">' + esc(t("ws.grp_running")) + '</div>';
      else if (n.can) html += '<div class="ws-glabel ws-glabel-need">' + esc(t("ws.grp_needs")) + '</div>';
      else if (n.ghim) html += '<div class="ws-glabel">' + esc(t("ws.grp_pinned")) + '</div>';
      else if (n.unread) html += '<div class="ws-glabel">' + esc(t("sess.unread")) + '</div>';
      else if (n.theoNhom) html += nhomHtml(n.nhom, n.items.length, thu);
      else if (n.tieuDe) html += '<div class="ws-glabel">' + esc(t("ws.grp_rest")) + '</div>';
      if (thu) return;
      tong += n.items.length;
      n.items.forEach(function (x) { if (daVe < S.hien) { html += mucHtml(x, chon); daVe++; } });
    });
    html += tong > S.hien
      ? '<button type="button" class="ws-more" id="wsMore">' +
          esc(t("sess.more", { so: Math.min(TRANG, tong - S.hien) })) + '</button>'
      : elsewhereHtml();
    // 2026-11-13: the same list again is not drawn again. Opening the page asked for this list five times in a row
    // (the list, the default choice, then the Auto state, the job counts and the unread marks as each arrived), and
    // every one replaced all the rows, bound every row's handlers again and measured every card's tags, with a forced
    // layout per card: 272 layouts for one opening on a brain of 28 assistants. The rows on screen are exactly what
    // this HTML would produce (the only thing that edits them afterwards is the tag fitting below, which depends on
    // the HTML and the column width alone), so keeping them also keeps the scroll position, the hover and the focus.
    if (host.__wsHtml === html) return;
    anTheMini();   // the rows are about to be replaced: a card left on a gone row would never get its mouseleave
    host.innerHTML = html;
    host.__wsHtml = html;
    var nutThem = host.querySelector("#wsMore");
    if (nutThem) nutThem.onclick = function () {
      // Giữ chỗ cuộn: vẽ lại cả danh sách mà để nó nhảy về đầu thì bấm "Xem thêm" xong lại
      // phải cuộn tay xuống đúng chỗ vừa đứng.
      var cuon = host.scrollTop;
      S.hien += TRANG; veDanhSach();
      var lai = S.el && S.el.querySelector("#wsList"); if (lai) lai.scrollTop = cuon;
    };
    noiDanhSach(host);
    if (laTag) watchCardSub(host);
  }
  // Hàng tiêu đề của MỘT nhóm: nút thu gọn/mở (tên + số người) và nút "..." quản lý.
  // Hai nút ngang hàng trong một khối, không lồng nhau (button trong button là HTML sai).
  function nhomHtml(g, n, thu) {
    // An account's list: groups fold, renaming one is the owner's.
    return '<div class="ws-glabel ws-grp' + (thu ? " thu" : "") + '" data-nhom="' + esc(g) + '">' +
      '<button type="button" class="ws-grp-tog" aria-expanded="' + (thu ? "false" : "true") +
        '" title="' + esc(t("ws.group_toggle")) + '">' + ic("chevron-down") +
        '<span class="ws-grp-name">' + esc(g) + '</span><span class="ws-grp-n">' + n + '</span></button>' +
      (M() ? "" : '<button type="button" class="ws-grp-more" data-gmore="' + esc(g) + '" title="' + esc(t("ws.group_manage")) +
        '" aria-label="' + esc(t("ws.group_manage")) + '">' + ic("ellipsis-vertical") + '</button>') +
      '</div>';
  }
  // 2026-11-08: an assistant card's second line, under the name and right beside the avatar, carries the System badge
  // (Javis Core), on the same row as the time and Auto switch in the right corner.
  // 2026-12-21: the card no longer draws tag chips. They repeated what the card already shows, so tags now live only in
  // the "Tất cả cộng sự" filter (one row per tag), the card's tooltip and its (i) panel.
  var CORE_BADGE_MIN = 44;   // px: the System badge cut to its first letters (CSS min-width 2.6em plus its padding)
  // What an account made and the owner has not approved yet says so in the same place.
  function cardSubHtml(x, he) {
    var word = he ? "ws.system_badge" : x.pending ? "mag.pending" : "";
    return word ? '<span class="ws-item-sub"><span class="ws-sys">' + esc(t(word)) + '</span></span>' : "";
  }
  // The room on that line ends where the time / Auto corner starts, and the corner's width moves with the time, the
  // unread pill and the column width. So after each draw, and when the column is resized, the badge line is capped at
  // that room: a narrow column cuts the badge (CSS ellipsis) instead of the badge running under the time (2026-11-30).
  // With no layout (a hidden page, tests) the CSS fallback keeps 104px clear instead.
  function fitCardSub(host) {
    if (!host || !host.querySelectorAll) return;
    S.subFitW = host.clientWidth;   // the column width this fitting was done for (see watchCardSub)
    host.querySelectorAll(".ws-item-sub").forEach(function (sub) {
      var wrap = sub.closest ? sub.closest(".ws-item-wrap") : null;
      var end = wrap && wrap.querySelector(".ws-item-end");
      if (!end || !sub.getBoundingClientRect) return;
      var room = Math.floor(end.getBoundingClientRect().left - sub.getBoundingClientRect().left - 8);
      if (!(room > 0) || !sub.clientWidth) return;
      sub.style.paddingRight = "0"; sub.style.maxWidth = room + "px";
      // Too little room even for the cut badge ("S..."): the time wins, the badge steps aside. The card's accent edge
      // still marks Javis Core.
      sub.style.visibility = room < CORE_BADGE_MIN ? "hidden" : "";
    });
  }
  function watchCardSub(host) {
    fitCardSub(host);
    if (typeof ResizeObserver === "undefined" || S.subRoHost === host) return;
    if (S.subRo) S.subRo.disconnect();
    S.subRoHost = host;
    // A ResizeObserver reports once right after observe(), with the size the fitting above was just done for: fit
    // again only when the column really has another width (it measured every card a second time on each draw).
    S.subRo = new ResizeObserver(function () {
      var w = host.clientWidth;
      if (typeof w === "number" && w > 0 && w === S.subFitW) return;
      fitCardSub(host);
    });
    S.subRo.observe(host);
  }
  // HTML của MỘT hàng. Tách khỏi veDanhSach để chỗ kia chỉ còn lo nhóm - phân trang, và để
  // test dựng được một hàng mà không cần cả trang.
  // Giờ nhắn gần nhất trên thẻ trợ lý (0.142.0, như danh sách chat): hôm nay ghi giờ:phút, hôm qua ghi "Hôm qua",
  // xa hơn ghi ngày/tháng. Chưa nhắn bao giờ thì không ghi gì. `last_chat_at` do /agents trả (giây).
  function gioNgan(ts, now) {
    ts = Number(ts) || 0;
    if (!ts) return "";
    var d = new Date(ts * 1000), n = now ? new Date(now) : new Date();
    var p2 = function (v) { return (v < 10 ? "0" : "") + v; };
    var cungNgay = function (a, b) { return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate(); };
    if (cungNgay(d, n)) return p2(d.getHours()) + ":" + p2(d.getMinutes());
    var hqua = new Date(n.getFullYear(), n.getMonth(), n.getDate() - 1);
    if (cungNgay(d, hqua)) return t("ws.yesterday");
    return p2(d.getDate()) + "/" + p2(d.getMonth() + 1) + (d.getFullYear() !== n.getFullYear() ? "/" + d.getFullYear() : "");
  }
  function gioNhanHtml(ts) {
    var g = gioNgan(ts);
    if (!g) return "";
    var full = "";
    try { full = new Date(Number(ts) * 1000).toLocaleString(); } catch (e) {}
    return '<span class="ws-item-time" title="' + esc(t("ws.last_chat", { when: full })) + '">' + esc(g) + '</span>';
  }
  function mucHtml(x, chon) {
    // "Đang chạy" phải đọc được BẰNG CHỮ, không chỉ bằng icon quay: người tắt hiệu ứng
    // (prefers-reduced-motion, xem style.css) và trình đọc màn hình không thấy vòng quay
    // nào cả, nên thêm một chữ vào dòng phụ và một <title> vào icon.
    var chay = S.loai === "workflow" && dangChay(x.slug);
    // 2026-11-07 (owner: "phần mô tả này nên gom vào 1 nút (i)... vừa xấu vừa không đọc được thông tin gì cả"): an
    // assistant's role is no longer a cut-off grey line under the name. It opens whole in the (i) next to the name.
    var phu = S.loai === "agent" ? "" : (x.group || "Chung") + " · " + cacBuoc(x).length + " " + t("studio.steps");
    if (chay) phu += " · " + t("ws.running");
    if (phu && x.pending) phu += " · " + t("mag.pending");
    // Nút "..." KHÔNG được lồng trong nút chọn mục: button trong button là HTML sai và
    // trình duyệt tự tách thẻ ra, làm cú bấm rơi vào chỗ không ai ngờ. Nên bọc cả hai trong
    // một khối và để chúng là hai nút ngang hàng.
    // 0.175.0 (chủ repo 16/10/2026: "nhiều thông tin, ghim bàn tay, nút Auto quá to che hết"): mỗi thẻ còn HAI dòng chữ
    // (tên + giờ, vai trò) và một dòng trạng thái CHỈ khi có chuyện: "Cần bạn n", "Đang làm n" bằng chữ (thay biểu tượng bàn
    // tay dễ nhầm với dấu ghim) và nhãn Auto nhỏ khi Auto đang bật. Dấu ghim không vẽ: thẻ ghim đã nằm dưới tiêu đề "Đã ghim".
    // 2026-12-21: tags are off the card again (see cardSubHtml); the tooltip and the (i) panel still list them.
    // 2026-12-03: the status line keeps only "Cần bạn n"; a running job shows as the blue ring, not as words.
    var laAgent = S.loai === "agent";
    var he = laAgent && !!x.system;   // Javis Core: no Auto switch, no "..." menu (the server refuses those anyway)
    var tg = laAgent ? tagsCua(x) : [];
    var bd = laAgent && S.jc && window.JavisAgentJobs && window.JavisAgentJobs.badgeHtml
      ? window.JavisAgentJobs.badgeHtml(S.jc[x.slug]) : "";
    // 0.190.0: the Auto switch and the time sit in the corner cluster (.ws-item-end), so only a badge needs a third line.
    var coTt = !!bd;
    // 0.191.1: the job state as one dot on the avatar of the avatar strip (data-st, colours in console.css).
    var nTin = chuaDoc(x.slug, laAgent ? "agent" : "workflow");
    var jst = laAgent && S.jc && window.JavisAgentJobs && window.JavisAgentJobs.statusOf
      ? window.JavisAgentJobs.statusOf(S.jc[x.slug], nTin) : "";
    var title = laAgent ? [x.name, x.role || ""].concat(tg.length ? [t("ws.tags_aria") + ": " + tg.join(", ")] : [])
      .filter(Boolean).join("\n") : "";
    var info = laAgent ? agentInfoHtml(x, tg) : "";
    return '<div class="ws-item-wrap' + (x.pinned ? " ghim" : "") + (he ? " he" : "") + (coTt ? " co-tt" : "") + (nTin ? " has-unread" : "") +
      (laAgent ? " has-end" : "") + (info ? " has-info" : "") + '"' + (jst ? ' data-st="' + jst + '"' : "") + '>' +
      '<button type="button" class="ws-item' + (x.slug === chon ? " on" : "") + '" aria-pressed="' + (x.slug === chon) + '" data-slug="' + esc(x.slug) + '"' +
        (title ? ' title="' + esc(title) + '"' : "") + '>' +
      '<span class="ws-item-ic">' + (laAgent ? avatar(x, 40) + soTinHtml(x, "agent")
        : (chay ? ic("loader", { cls: "ic-spin", title: t("ws.running") }) : ic("workflow")) + soTinHtml(x, "workflow")) + '</span>' +
      '<span class="ws-item-text"><span class="ws-item-top"><strong>' + esc(x.name) + '</strong></span>' +
      (laAgent ? cardSubHtml(x, he) : "") +
      (phu ? '<small>' + esc(phu) + '</small>' : "") +
      (coTt ? '<span class="ws-item-tt">' + bd + '</span>' : "") + '</span>' +
      '</button>' +
      // 0.190.0 (owner, 16/10/2026: "thời gian phải cùng hàng với nút bật tắt auto và nhỏ thôi"): giờ chat gần nhất và
      // công tắc Auto đứng chung một cụm nhỏ ở góc dưới phải của thẻ. Công tắc có trên MỌI trợ lý, tắt thì màu xám.
      // Cụm nằm ngoài nút chọn mục (không lồng nút trong nút); CSS đặt nó BÊN TRONG thẻ.
      (laAgent ? '<div class="ws-item-end">' + gioNhanHtml(x.last_chat_at) + tinHtml(x) +
        // 2026-11-05 (owner): Javis Core shows the same switch, always on and locked.
        (window.JavisResonanceAgent
          ? window.JavisResonanceAgent.rowToggleHtml(he ? coreAutoRow(x) : S.rs[x.slug],
              { saving: !he && !!S.rsSaving[x.slug], locked: he }) : "") + '</div>' : "") +
      (he ? "" : '<button type="button" class="ws-item-more" data-more="' + esc(x.slug) + '" title="' +
        esc(t("ws.manage")) + '" aria-label="' + esc(t("ws.manage")) + '">' + ic("ellipsis-vertical") + '</button>') +
      info + '</div>';
  }
  // The (i) on an assistant card: top right, on the name's row, above the Auto switch. Outside the select button (no
  // button inside a button); info-tip.js opens the hidden block in a popup. No role and no tags means no button.
  function agentInfoHtml(x, tg) {
    var J = typeof window !== "undefined" && window.JavisInfo;
    var role = String(x.role || "").trim();
    if (!J || (!role && !tg.length)) return "";
    return '<span class="ws-item-info">' + J.btn(t("ws.about_agent", { ten: x.name || x.slug })) +
      J.body('<p class="ws-info-name"><strong>' + esc(x.name || x.slug) + '</strong></p>' +
        (role ? '<p class="ws-info-role">' + esc(role) + '</p>' : "") +
        (tg.length ? '<p class="ws-info-tags">' + esc(t("ws.tags_aria")) + ": " + esc(tg.join(", ")) + '</p>' : "")) +
      '</span>';
  }
  // Nối dây cho các nút vừa vẽ. Gọi lại sau MỖI lần vẽ: innerHTML mới là node mới, handler cũ
  // chết theo node cũ.
  function noiDanhSach(host) {
    host.querySelectorAll("[data-slug]").forEach(function (b) {
      b.addEventListener("mouseenter", function () {
        hienTheMini(b);
        // 2026-11-05: warm the chat this partner last opened in, so the click finds it ready.
        var x = danhSach().find(function (m) { return m.slug === b.dataset.slug; });
        var sid = x && _phienGanNhat[khoaGanNhat(x)];
        try { if (sid && window.JavisSessions && window.JavisSessions.prefetch) window.JavisSessions.prefetch(sid); } catch (e) {}
      });
      b.addEventListener("mouseleave", anTheMini);
      b.addEventListener("focus", function () { hienTheMini(b); });
      b.addEventListener("blur", anTheMini);
      b.onclick = function () {
        S.chon[S.loai] = b.dataset.slug; luuChon(); veDanhSach(); moPhien(dangChon(), false);
        // Chọn xong thì đóng ngăn kéo - nhưng CHỈ ở khổ màn hình có ngăn kéo. Màn rộng lớp này
        // mang nghĩa ngược (đang ẩn cột), gỡ nó là bày lại cột người dùng vừa cố ý ẩn đi.
        if (heptLai()) S.el.querySelector("#wsPage").classList.remove("left-open");
      };
    });
    host.querySelectorAll("[data-more]").forEach(function (b) {
      b.onclick = function (e) {
        e.stopPropagation();          // đừng để cú bấm chạy tiếp thành "chọn mục"
        var x = danhSach().find(function (m) { return m.slug === b.dataset.more; });
        if (x) moMenuMuc(x, b);
      };
    });
    host.querySelectorAll(".ws-grp-tog").forEach(function (b) {
      b.onclick = function () {
        var cuon = host.scrollTop;    // giữ chỗ cuộn như nút "Xem thêm"
        latThu(b.parentNode.dataset.nhom); veDanhSach();
        var lai = S.el && S.el.querySelector("#wsList"); if (lai) lai.scrollTop = cuon;
      };
    });
    host.querySelectorAll("[data-gmore]").forEach(function (b) {
      b.onclick = function (e) { e.stopPropagation(); moMenuCuaNhom(b.dataset.gmore, b); };
    });
    wireElsewhere(host);
    // T0 nhóm chat team: công tắc Cộng hưởng trên dòng. Khoá trong lúc chờ server (bấm hai lần không gửi hai lệnh);
    // chỉ server xác nhận mới đổi; lỗi thì nói lý do và vẽ lại theo trạng thái thật (toggleAgent luôn phát sự kiện).
    host.querySelectorAll(".ws-rs-toggle").forEach(function (box) {
      box.onclick = function (e) { e.stopPropagation(); };
      box.onchange = function () {
        var wantOn = box.checked;
        box.checked = !wantOn;   // chỉ server xác nhận mới đổi; vẽ lại theo trạng thái thật
        doiAuto(box.dataset.rs, wantOn);
      };
    });
    // Trợ lý `missing` hay `retired`: mở bảng bên phải của trợ lý đó, nơi có hai nút xác nhận của A1.
    host.querySelectorAll(".ws-rs-confirm").forEach(function (b) {
      b.onclick = function (e) {
        e.stopPropagation();
        S.chon[S.loai] = b.dataset.rsOpen; luuChon(); veDanhSach(); moPhien(dangChon(), false);
        chonTabPhai("cai");
        datPhai(true, true);
      };
    });
  }

  // ---------- mở FILE trong khung chat cộng sự: TẮT HẲN khung chat ----------
  // Chủ dự án chốt 16/09: "khi mở file trong hội thoại của agent vẫn hiện khung chat, đáng
  // nhẽ nó phải tắt hết khung chat đấy đi". Trước đó bản 0.59.14 cố giữ cả hai bên cạnh nhau
  // và tự canh: đo khoang giữa, thu cột phải, hết chỗ thì xếp dọc. Cách đó sai từ gốc - cột
  // giữa trang Cộng sự đã bị cột danh sách và cột phải ăn mất ~570px, nên chia đôi chỗ còn
  // lại thì trình sửa hẹp mà hội thoại cũng hẹp, canh kiểu gì cũng chỉ là chọn xem bên nào
  // khổ hơn. Nay mở file là trình sửa chiếm TRỌN khoang giữa ở MỌI khổ màn (console.css:
  // `.ws-main.edit-on > .ws-slot { display: none }`), đóng file ra là khung chat về đủ -
  // ẩn bằng display:none nên đoạn chat đang dở còn nguyên, không mất chữ đang gõ.
  //
  // Vì thế ở đây KHÔNG còn hàm canh khung nào: CSS lo hết, không đo, không MutationObserver,
  // không listener resize. Đúng khuôn màn hẹp vẫn chạy từ đầu.

  // ---------- menu quản lý của một mục (ghim / chuyển nhóm / sửa / xoá) ----------
  // Dùng CHUNG cho trợ lý và quy trình: hai loại cùng một bộ động tác, viết hai bản là hai
  // bản trôi lệch nhau ngay lần thêm động tác thứ năm.
  //
  // Vị trí FIXED chứ không absolute trong cột trái: cột đó có `overflow` riêng để cuộn danh
  // sách, nên một menu absolute nằm trong đó bị cắt mất ngay ở mục gần đáy.
  function dongMenu() {
    if (!S.menu) return;
    try { S.menu.remove(); } catch (e) {}
    S.menu = null;
    document.removeEventListener("click", dongMenuNgoai, true);
    document.removeEventListener("keydown", dongMenuEsc, true);
    window.removeEventListener("resize", dongMenu);
    window.removeEventListener("scroll", dongMenu, true);
  }
  function dongMenuNgoai(e) { if (S.menu && !S.menu.contains(e.target)) dongMenu(); }
  function dongMenuEsc(e) { if (e.key === "Escape") { e.stopPropagation(); dongMenu(); } }

  function moMenuMuc(item, neo) { moMenuKhung(neo, function (m) { veMenuGoc(item, m); }); }
  // Menu của MỘT nhóm (nút "..." trên hàng tiêu đề): chỉ xem nhóm này, đổi tên cả
  // nhóm. Tạo nhóm mới vẫn đi qua menu của một cộng sự ("Nhóm mới…"): nhóm
  // là tập hợp cộng sự có cùng `group`, không có nhóm rỗng để mà tạo trước.
  function moMenuCuaNhom(g, neo) {
    moMenuKhung(neo, function (m) {
      var so = danhSach().filter(function (x) { return nhomCua(x) === g; }).length;
      m.innerHTML = '<div class="ws-menu-head">' + esc(g) + ' · ' + so + '</div>' +
        nutMenu("folder-open", t("ws.group_only"), "chi") +
        nutMenu("pencil", t("ws.group_rename"), "ten") +
        nutMenu("trash-2", t("ws.group_delete"), "xoa");
      m.querySelector('[data-act="chi"]').onclick = function () { dongMenu(); chonNhom(g); };
      m.querySelector('[data-act="ten"]').onclick = function () { dongMenu(); doiTenNhom(g); };
      m.querySelector('[data-act="xoa"]').onclick = function () { dongMenu(); xoaNhom(g); };
    });
  }
  // Đổi tên nhóm = đổi `group` của TỪNG cộng sự trong đó qua /capability/meta (cùng đường
  // với "Chuyển sang nhóm"), rồi tải lại một lần. Trạng thái thu gọn và ô lọc đi theo tên mới.
  async function doiTenNhom(g) {
    var moi = window.prompt(t("ws.group_rename_ask", { ten: g }), g);
    if (moi == null) return;
    moi = String(moi).trim();
    if (!moi || moi === g) return;
    var ds = danhSach().filter(function (x) { return nhomCua(x) === g; });
    for (var i = 0; i < ds.length; i++) {
      var r = await api("/capability/meta", { method: "POST", body: fd({ kind: S.loai, slug: ds[i].slug, brain: brain(), group: moi }) });
      if (!r || !r.ok) { veLoi((r && r.error) || t("ws.err_meta")); break; }
    }
    var th = S.thu[khoaThu()] || []; var j = th.indexOf(g); if (j >= 0) { th[j] = moi; luuThu(); }
    var tr = docNhomTrong(); var k = tr.indexOf(g); if (k >= 0) { tr[k] = moi; luuNhomTrong(tr); }
    if (S.nhom === g) S.nhom = moi;
    await taiDanhSach();
    if (!active) return;
    veTrai(); veGiua(dangChon());
  }
  function moMenuKhung(neo, ve) {
    dongMenu();
    var m = document.createElement("div");
    m.className = "ws-menu";
    m.setAttribute("role", "menu");
    S.menu = m;
    document.body.appendChild(m);
    ve(m);
    datChoMenu(m, neo);
    // Gắn listener SAU một nhịp: cú bấm mở menu vẫn đang nổi bọt lên document, gắn ngay là
    // menu tự đóng đúng lúc vừa mở.
    setTimeout(function () {
      if (!S.menu) return;
      document.addEventListener("click", dongMenuNgoai, true);
      document.addEventListener("keydown", dongMenuEsc, true);
      window.addEventListener("resize", dongMenu);
      window.addEventListener("scroll", dongMenu, true);
    }, 0);
  }
  function datChoMenu(m, neo) {
    var r = neo.getBoundingClientRect();
    var w = m.offsetWidth || 220, h = m.offsetHeight || 180;
    var x = Math.min(r.right - w, window.innerWidth - w - 8);
    var y = r.bottom + 4;
    if (y + h > window.innerHeight - 8) y = Math.max(8, r.top - h - 4);   // hết chỗ dưới thì mở lên
    m.style.left = Math.max(8, x) + "px";
    m.style.top = y + "px";
  }
  function nutMenu(icon, chu, cls) {
    return '<button type="button" role="menuitem" class="ws-menu-it' + (cls ? " " + cls : "") +
      '" data-act="' + cls + '">' + ic(icon) + '<span>' + esc(chu) + '</span></button>';
  }
  function veMenuGoc(item, m) {
    var ghim = !!item.pinned, laTag = S.loai === "agent";
    if (M()) {   // an account pins for itself, and edits or deletes what it made while it may
      m.innerHTML = '<div class="ws-menu-head">' + esc(item.name) + '</div>' +
        nutMenu("pin", ghim ? t("ws.unpin") : t("ws.pin"), "ghim") +
        (laTag && item.edit ? nutMenu("pencil", t("ws.edit"), "sua") : "") +
        (item["delete"] ? nutMenu("trash-2", t("common.delete"), "xoa") : "");
      var on = function (act, fn) { var b = m.querySelector('[data-act="' + act + '"]'); if (b) b.onclick = function () { dongMenu(); fn(); }; };
      on("ghim", function () { pinMine(item, !ghim); });
      on("sua", function () { suaMuc(item); });
      on("xoa", function () { xoaMuc(item); });
      return;
    }
    // Mục Auto (0.142.0): cùng trạng thái với công tắc trên thẻ. Chỉ trợ lý đang hoạt động mới bật, tắt được ở đây.
    var rsRow = laTag ? S.rs[item.slug] : null;
    var coAuto = !!(rsRow && rsRow.status !== "missing" && rsRow.status !== "retired");
    var autoOn = !!(rsRow && rsRow.enabled && rsRow.status === "active");
    m.innerHTML =
      '<div class="ws-menu-head">' + esc(item.name) + '</div>' +
      (coAuto ? nutMenu("zap", t(autoOn ? "resonance.auto_menu_on" : "resonance.auto_menu_off") +
        (S.rsSaving[item.slug] ? " · " + t("resonance.t0_saving") : ""), "auto") : "") +
      nutMenu("pin", ghim ? t("ws.unpin") : t("ws.pin"), "ghim") +
      // 0.205.0: mute this partner's notifications (1h, 4h, until 8:00, until turned back on), or turn them back on.
      (laTag ? (tatDen(S.un[item.slug])
        ? nutMenu("bell", t("ws.unmute") + (tatDen(S.un[item.slug]) > 0 ? " · " + t("ws.muted_until", { luc: gioTat(tatDen(S.un[item.slug])) }) : ""), "tb")
        : nutMenu("bell-off", t("ws.mute"), "tb")) : "") +
      (laTag ? nutMenu("tag", t("ws.tag_menu"), "nhom") : nutMenu("folder", t("ws.move_group"), "nhom")) +
      nutMenu("pencil", t("ws.edit"), "sua") +
      nutMenu("trash-2", t("common.delete"), "xoa");
    m.querySelector('[data-act="ghim"]').onclick = function () {
      dongMenu(); datMeta(item, { pinned: ghim ? "0" : "1" });
    };
    var ma = m.querySelector('[data-act="auto"]');
    if (ma) {
      ma.setAttribute("role", "menuitemcheckbox");
      ma.setAttribute("aria-checked", autoOn ? "true" : "false");
      ma.title = t("resonance.auto_desc");
      ma.onclick = function () { dongMenu(); doiAuto(item.slug, !autoOn); };
    }
    var mt = m.querySelector('[data-act="tb"]');
    if (mt) mt.onclick = function () {
      if (tatDen(S.un[item.slug])) { dongMenu(); datTat(item, "off"); } else veMenuTat(item, m);
    };
    m.querySelector('[data-act="nhom"]').onclick = function () { if (laTag) veMenuTag(item, m); else veMenuNhom(item, m); };
    m.querySelector('[data-act="sua"]').onclick = function () { dongMenu(); suaMuc(item); };
    m.querySelector('[data-act="xoa"]').onclick = function () { dongMenu(); xoaMuc(item); };
  }
  function gioTat(ts) {
    try { return new Date(Number(ts) * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); } catch (e) { return ""; }
  }
  // 0.205.0: the four mute lengths, drawn in place like the group picker (Zalo's "Tắt thông báo" sub-menu).
  function veMenuTat(item, m) {
    var CHON = [["1h", "ws.mute_1h"], ["4h", "ws.mute_4h"], ["8am", "ws.mute_8am"], ["forever", "ws.mute_forever"]];
    m.innerHTML =
      '<button type="button" class="ws-menu-it quay" data-act="quay">' + ic("chevron-left") +
        '<span>' + esc(t("ws.mute")) + '</span></button>' +
      CHON.map(function (c) {
        return '<button type="button" role="menuitem" class="ws-menu-it" data-tat="' + c[0] + '"><span>' + esc(t(c[1])) + '</span></button>';
      }).join("");
    m.querySelector('[data-act="quay"]').onclick = function () { veMenuGoc(item, m); };
    m.querySelectorAll("[data-tat]").forEach(function (b) {
      b.onclick = function () { dongMenu(); datTat(item, b.dataset.tat); };
    });
  }
  // Chọn nhóm NGAY TRONG menu (hai tầng tại chỗ) thay vì menu con nổi ra cạnh: menu con phải
  // tự tính chỗ lần nữa và rất dễ tràn khỏi màn hình hẹp.
  function veMenuNhom(item, m) {
    var nhom = [];
    danhSach().forEach(function (x) {
      var g = (x.group || "Chung").trim();
      if (g && nhom.indexOf(g) < 0) nhom.push(g);
    });
    // Nhóm vừa lập bằng "+ Nhóm mới" (chưa có ai) cũng phải chọn được, không thì không có
    // cách nào đưa cộng sự đầu tiên vào đó.
    docNhomTrong().forEach(function (g) { if (g && nhom.indexOf(g) < 0) nhom.push(g); });
    nhom.sort(function (a, b) { return a.localeCompare(b, "vi"); });
    var hien = (item.group || "Chung").trim();
    m.innerHTML =
      '<button type="button" class="ws-menu-it quay" data-act="quay">' + ic("chevron-left") +
        '<span>' + esc(t("ws.move_group")) + '</span></button>' +
      nhom.map(function (g) {
        return '<button type="button" role="menuitem" class="ws-menu-it' + (g === hien ? " on" : "") +
          '" data-nhom="' + esc(g) + '">' + ic(g === hien ? "folder-open" : "folder") +
          '<span>' + esc(g) + '</span></button>';
      }).join("") +
      '<button type="button" role="menuitem" class="ws-menu-it" data-act="moi">' + ic("folder-plus") +
        '<span>' + esc(t("ws.group_new")) + '</span></button>';
    m.querySelector('[data-act="quay"]').onclick = function () { veMenuGoc(item, m); };
    m.querySelector('[data-act="moi"]').onclick = function () {
      var ten = window.prompt(t("ws.group_ask"), hien);
      dongMenu();
      if (ten && ten.trim() && ten.trim() !== hien) datMeta(item, { group: ten.trim() });
    };
    m.querySelectorAll("[data-nhom]").forEach(function (b) {
      b.onclick = function () {
        dongMenu();
        if (b.dataset.nhom !== hien) datMeta(item, { group: b.dataset.nhom });
      };
    });
  }

  // Bộ chọn TAG của một agent, ngay trong menu (như chọn nhóm). Bấm một tag là GẮN hoặc BỎ đúng tag đó
  // (add_tags/remove_tags: server đọc tập hiện có rồi sửa, nên tab khác vừa thêm tag cũng không mất);
  // ô "Tag mới" gắn thêm một tag. Menu mở tiếp để gắn nhiều tag một lượt.
  // Các dòng của bộ chọn: mọi tag trong danh sách cộng tag riêng của agent, mỗi dòng {ten, key, on}. Dấu tick so
  // theo KHOÁ host cấp, tập khoá là Set (tên "__proto__" hay "constructor" không đụng prototype; R2, R3).
  function dongChonTag(item, ds) {
    var cua = tagCap(item), coKhoa = new Set(cua.map(function (p) { return p.key; }));
    var tatCa = demTag(ds).tags.map(function (g) { return { ten: g.ten, key: g.key }; });
    var daCo = new Set(tatCa.map(function (g) { return g.key; }));
    cua.forEach(function (p) { if (!daCo.has(p.key)) { daCo.add(p.key); tatCa.push({ ten: p.ten, key: p.key }); } });
    tatCa = thuTuTag(tatCa);
    return tatCa.map(function (g) { return { ten: g.ten, key: g.key, on: coKhoa.has(g.key) }; });
  }
  function veMenuTag(item, m, focusKhoa) {
    var TP = window.JavisTagPicker;   // 0.195.0: shared with the Teams page row menu
    m.innerHTML = TP.pickerHtml(dongChonTag(item, danhSach()));
    var dang = false;
    async function doi(fields, giuKhoa) {
      if (dang) return; dang = true;
      var body = { kind: "agent", slug: item.slug, brain: brain() };
      Object.keys(fields).forEach(function (k) { body[k] = fields[k]; });
      var r;
      try { r = await api("/capability/meta", { method: "POST", body: fd(body) }); }
      catch (e) { r = { ok: false, error: String((e && e.message) || e) }; }
      dang = false;
      if (!r || !r.ok) { S.tagNote = { loi: true, msg: (r && r.error) || t("ws.err_meta") }; }
      else { S.tagNote = null; item.tags = r.tags || []; item.tag_keys = r.tag_keys; }
      await taiDanhSach();
      if (!active) return;
      veTrai(); veGiua(dangChon());
      var moi = danhSach().find(function (x) { return x.slug === item.slug; }) || item;
      if (S.menu === m) veMenuTag(moi, m, giuKhoa);
    }
    // Giữ chỗ bàn phím sau khi vẽ lại: ô nhập nếu vừa gắn tag mới, nút tag vừa bấm nếu vừa bật/tắt (TP.bind).
    TP.bind(m, {
      back: function () { veMenuGoc(item, m); },
      add: function (ten) { doi({ add_tags: JSON.stringify([ten]) }, TP.FOCUS_INPUT); },
      toggle: function (g, on, key) { doi(on ? { remove_tags: JSON.stringify([g]) } : { add_tags: JSON.stringify([g]) }, key); },
    }, focusKhoa);
  }

  // Sửa MỘT PHẦN frontmatter (ghim / nhóm) rồi tải lại danh sách. Đi đường /capability/meta
  // chứ không POST /agents: endpoint đó nhận cả prompt/steps, gửi thiếu một field là ghi lại
  // file thiếu nội dung.
  async function pinMine(item, on) {
    var r = await M().pin(S.meBrain, S.loai, item.slug, on);
    if (!r.ok) { veLoi(r.error || t("ws.err_meta")); return; }
    await taiDanhSach();
    if (active) veTrai();
  }
  async function datMeta(item, fields) {
    var body = { kind: S.loai, slug: item.slug, brain: brain() };
    Object.keys(fields).forEach(function (k) { body[k] = fields[k]; });
    var r = await api("/capability/meta", { method: "POST", body: fd(body) });
    if (!r || !r.ok) { veLoi((r && r.error) || t("ws.err_meta")); return; }
    await taiDanhSach();
    if (!active) return;
    // Vẽ lại DANH SÁCH và thanh tiêu đề, KHÔNG vẽ lại cột phải - cùng lối với sauLuu(). Cột
    // phải đang là trình sửa agent: dựng lại nó là xoá luôn những gì người dùng vừa gõ mà
    // chưa bấm Lưu, chỉ để cập nhật một ô chọn nhóm.
    veTrai(); veGiua(dangChon());
  }
  // Sửa = mở TRÌNH SỬA CỦA STUDIO dạng hộp thoại. Gọi không truyền `host` nên studio.js tự
  // bung modal của nó (xem editAgent: chỉ khi CÓ host nó mới vẽ tại chỗ) - đúng thứ một động
  // tác "Sửa" cần, và cùng đường với nút Sửa quy trình ở cột phải.
  function suaMuc(item) {
    if (!window.JavisStudio) return;
    var xong = { onSaved: async function () { await sauLuu(item, S.loai); }, member: memberForm() };
    if (S.loai === "agent") window.JavisStudio.editAgent(item, xong);
    else window.JavisStudio.editWorkflow(item, xong);
  }
  async function xoaMuc(item) {
    var hoi = S.loai === "agent" ? t("studio.del_ag", { ten: item.name })
                                 : t("studio.del_wf", { ten: item.name });
    if (!confirm(hoi)) return;
    if (M()) {
      var r = await M().remove(S.meBrain, S.loai, item.slug);
      if (!r.ok) { veLoi(r.error || t("mag.err")); return; }
    } else await api(S.loai === "agent" ? "/agents/delete" : "/workflows/delete",
              { method: "POST", body: fd({ slug: item.slug, brain: brain() }) });
    if (S.chon[S.loai] === item.slug) S.chon[S.loai] = null;
    await taiDanhSach();
    if (!active) return;
    chonSan(); veTrai(); chonMacDinh();
  }
  // The settings form of an account (studio.js `opts.member`): its own routes in the brain on screen; undefined for the owner.
  function memberForm() {
    var mem = M(), b = S.meBrain;
    return mem ? { load: function (slug) { return mem.detail(b, slug); }, save: function (form) { return mem.save(b, form); } } : undefined;
  }
  // The default choice, settled BEFORE the list is drawn (2026-11-13). veTrai() used to draw the list with nothing
  // chosen and chonMacDinh() drew it again a moment later with the first row lit: two full draws for one opening.
  function chonSan() {
    var ds = danhSach();
    if (ds.length && !ds.some(function (x) { return x.slug === S.chon[S.loai]; })) S.chon[S.loai] = ds[0].slug;
  }
  function chonMacDinh() {
    var ds = danhSach();
    // Danh sách RỖNG (brain mới tinh, hay tab Quy trình khi chưa có quy trình nào): không có
    // phiên nào để mở nên phải KHOÁ ô nhập lại. Bỏ quên chốt này thì ô nhập vẫn sáng trong khi
    // `ready` còn false từ render(), người dùng gõ xong bấm gửi và KHÔNG CÓ GÌ xảy ra: canSend()
    // trả false, app.js lặng lẽ quay ra, màn hình không nói một lời nào.
    if (!ds.length) { chatReady(false); veGiua(null, t("ws.none_yet")); vePhai(null); return; }
    if (!ds.some(function (x) { return x.slug === S.chon[S.loai]; })) S.chon[S.loai] = ds[0].slug;
    var v = docViTri();
    var id = v && v.kind === S.loai && v.slug === S.chon[S.loai] ? v.sessionId : null;
    veDanhSach(); return moPhien(dangChon(), false, id);
  }

  // ---------- trả khung chat về bộ não chính khi rời trang ----------
  // Khung chat là node MƯỢN của app: trang Cộng sự, trang Trò chuyện và màn Javis dùng CHUNG
  // một khung. Rời trang mà không làm gì thì đoạn chat với trợ lý còn nằm nguyên ở hai chỗ kia
  // - và tệ hơn hiển thị: `savedSessionId` vẫn là phiên agent:<slug>, nên tin gõ tiếp ở trang
  // Trò chuyện BAY VÀO ĐÚNG PHIÊN CỦA TRỢ LÝ. Đó là hai chức năng chat khác nhau, chủ dự án
  // báo 16/09 là người dùng không hiểu được chuyện gì đang xảy ra.
  //
  // Thứ tự cố ý: XOÁ TRẮNG trước, mở lại cuộc cũ sau. openStoredSession chỉ dọn khung SAU KHI
  // gọi mạng xong, nên nếu phiên cũ đã bị xoá thì nó lặng lẽ không làm gì và đoạn chat trợ lý
  // sẽ còn nằm lại - xoá trắng trước thì trường hợp xấu nhất cũng chỉ là một khung trống.
  function laPhienCongSu(id) { return !!(id && S.sessionCuaPhien[id]); }
  function traKhungChat() {
    if (!window.JavisSessions) return;
    var cur = window.JavisSessions.current();
    // Phiên mở từ tab Lịch sử (sessions-ui gọi thẳng JavisSessions.open) không đi qua moPhien
    // nên không có trong S.sessionCuaPhien, mà nó VẪN là phiên cộng sự: rời trang mà không trả
    // khung chat là tin kế tiếp ở trang Trò chuyện rơi vào phiên trợ lý. Chỉ đúng một trường
    // hợp không đụng: khung chat vẫn đang ở đúng cuộc của bộ não chính lúc vào trang.
    if (!cur || (!laPhienCongSu(cur) && cur === _phienTruoc)) return;
    window.JavisSessions.new();
    if (_phienTruoc && _phienTruoc !== cur && !laPhienCongSu(_phienTruoc)) {
      try { window.JavisSessions.open(_phienTruoc); } catch (e) {}
    }
  }
  // Nhớ cuộc đang dở của bộ não chính NGAY LÚC DỰNG TRANG: lúc này khung chat còn là của
  // trang trước, chưa bị moPhien() đổi sang phiên trợ lý.
  function nhoPhienTruoc() {
    try {
      var cur = window.JavisSessions && window.JavisSessions.current();
      var v = docViTri();
      if (v && cur === v.sessionId) { _phienTruoc = v.mainSessionId || null; return; }
      if (cur && !laPhienCongSu(cur)) _phienTruoc = cur;
    } catch (e) {}
  }

  // ---------- phiên ----------
  // Mở phiên của cộng sự đang chọn: có phiên cũ thì mở tiếp (F5 hay quay lại vẫn còn hội
  // thoại), chưa có thì xin server một phiên TRỐNG đúng kênh. Phải xin trước tin đầu tiên,
  // vì kho phiên phải biết kênh thì lượt đầu mới đi đúng đường (server/main.py: /sessions/new).
  // `sidChiDinh`: mở đúng hội thoại này (đường từ hòm thư). Bỏ trống thì giữ lối cũ - cuộc
  // gần nhất của cộng sự, hoặc mở cuộc mới khi `moiHan`.
  async function moPhien(item, moiHan, sidChiDinh) {
    var ticket = ++opening;
    chatReady(false); veGiua(item);
    // The reads below belong to this open, not to the chat that is leaving the screen (fetch-gop.js endMoment).
    try { if (window.JavisFetchGop && window.JavisFetchGop.endMoment) window.JavisFetchGop.endMoment("chat"); } catch (e) {}
    if (!item) return false;
    if (M() && S.loai === "workflow") return true;   // read here (veGiua), run by the owner: no chat to open
    var still = function () { return active && ticket === opening && conDangXem(item); };
    // 2026-11-08 (customer report: "chỉ bấm vào chat là không được"): the chat box stays locked until this open ends,
    // so an open that hangs (a read that never answers) left a locked box with no word on screen. Past OPEN_WAIT_MS the
    // error and its Retry show; the box still unlocks by itself if the open finishes after all.
    // #1213: while fetch-gop.js is trying reads again its reconnect band is on screen, so the error waits for the
    // retries to end instead of firing in the middle of them (they alone can take about 10 s).
    var slow;
    var slowCheck = function () {
      if (!still() || ready) return;
      if (reconnecting()) { slow = setTimeout(slowCheck, OPEN_RECHECK_MS); return; }
      veLoi(t("ws.err_session_slow"));
    };
    slow = setTimeout(slowCheck, OPEN_WAIT_MS);
    try {
      // Performance (2026-11-05): the right column (settings form, Auto block, history list) belongs to the PARTNER, not
      // to one chat. New conversation and a history click keep the same partner, so it is not rebuilt: rebuilding it
      // fetched the agent, the history list and its GitHub icons again and redrew the whole form on every click.
      if (!phaiDaVeCho(item)) vePhai(item);
      // New conversation: the old chat leaves the screen at once instead of after the server answers.
      if (moiHan && window.JavisSessions && window.JavisSessions.blank) window.JavisSessions.blank();
      var b = encodeURIComponent(brain()), ch = kenh(item), id = sidChiDinh || null;
      // 2026-11-05: open the remembered chat right away, in parallel with asking which chat it should be. Before, the
      // chat waited for that answer and then for its own messages: two round trips in a row on every click.
      // 2026-12-21: with the remembered chat already on its way to the screen, a failed answer keeps that chat instead
      // of ending the open. Before, one failed read here wiped the chat just drawn and showed the error, although the
      // chat itself was readable. Javis Core takes the same path now (its remembered chat is its default one).
      var moSom = null, nho = null;
      var openEarly = function () {
        if (moSom) return;
        nho = _phienGanNhat[khoaGanNhat(item)] || null;
        if (!nho || !window.JavisSessions) { nho = null; return; }
        S.sessionCuaPhien[nho] = item.slug;
        moSom = window.JavisSessions.open(nho, still);
      };
      var coreDefault = false;
      if (!id && !moiHan && item.system) {
        // Javis Core: open the brain's default chat, the one reports land in (the server makes it when missing).
        // The request leaves before the early open: it is a write, and a write drops the batched answers on their way.
        var asked = api("/javis-core/session", { method: "POST", body: fd({ brain: brain() }),
                                                 signal: abortAfter(CORE_SESSION_WAIT_MS) });
        openEarly();
        var c = null;
        try { c = await asked; } catch (e) { if (!moSom) throw e; }
        if (!still()) return false;
        id = (c && c.id) || (moSom && !c ? nho : null);
        coreDefault = !!(c && c.id);
      }
      if (!id && !moiHan) {
        // Sent before the early open, like the Core request above: sent after it, this read joined the chat's recorded
        // reads under THIS partner's channel, and quick clicks left one such read per partner in the next batch.
        var newest = M() ? M().newest(S.meBrain, ch) : api("/sessions?brain=" + b + "&channel=" + encodeURIComponent(ch) + "&limit=1");
        openEarly();
        var r = null;
        try { r = await newest; }
        catch (e) { if (!moSom) throw e; }
        if (!still()) return false;
        if (r && r.sessions && r.sessions[0]) id = r.sessions[0].id;
        else if (moSom && !(r && Array.isArray(r.sessions))) id = nho;
      }
      var phienMoiTao = !id;
      if (!id) {
        // 2026-11-30 (owner: one assistant working on several projects): the project picked in this assistant's
        // history column. The chat is born in it, so its first turn already has the project's instructions, documents
        // and GitHub repos. The server ignores a project that is gone.
        var pid = (window.JavisProjects && window.JavisProjects.forChannel) ? window.JavisProjects.forChannel(ch) : "";
        var n = M() ? await M().newChat(S.meBrain, item.slug)
          : await api("/sessions/new", { method: "POST", body: fd({ brain: brain(), channel: ch, project_id: pid || "" }) });
        if (!still()) return false;
        // Câu lỗi của server (vd "channel phải là agent:<slug>...") là chữ cho NHẬT KÝ, không
        // phải chữ cho màn hình: nó nói về khuôn dữ liệu bên trong, không nói người dùng phải
        // làm gì, và không đi qua từ điển nên bản tiếng Anh vẫn ra tiếng Việt. Ghi ra console
        // cho người sửa lỗi, còn màn hình dùng câu của mình.
        if (!n.id) { try { console.warn("POST /sessions/new:", n.error); } catch (e2) {} throw new Error(t("ws.err_session")); }
        id = n.id;
      }
      S.sessionCuaPhien[id] = item.slug;
      if (moSom && id === nho) await moSom;   // the remembered chat is still the newest: it is already open
      // A chat made just now is empty: open it without asking the server for its (zero) messages.
      else if (window.JavisSessions) await window.JavisSessions.open(id, still, phienMoiTao ? { empty: true } : undefined);
      if (!still()) return false;
      if (!window.JavisSessions || window.JavisSessions.current() !== id) throw new Error(t("ws.err_session"));
      // Javis Core remembers its default chat only, never one picked from its history or opened from the inbox.
      if (!item.system || coreDefault) rememberChat(khoaGanNhat(item), id);
      chatReady(true);
      clearOpenError();
      luuViTri(id);
      // 2026-11-27: opening the chat reads THAT chat only (sessions-ui.js marks it; the `session_read` that comes back
      // recounts). The whole partner is no longer marked read here, which left dots on its other chats unexplained.
      if (S.loai === "workflow") veBuoc(item, tienDoHienTai(item));
      else ganCongHuong(item, id);
      return true;
    } catch (e) {
      if (still()) { clearOpenError(); veLoi(t("ws.err_session")); if (window.JavisSessions) window.JavisSessions.new(); }
      return false;
    } finally {
      clearTimeout(slow);
    }
  }
  // The chat a partner opened in, newest last, so the oldest fall out first once there are more than LAST_CHAT_MAX.
  function rememberChat(key, id) {
    delete _phienGanNhat[key];
    _phienGanNhat[key] = id;
    try {
      var keys = Object.keys(_phienGanNhat);
      keys.slice(0, Math.max(0, keys.length - LAST_CHAT_MAX)).forEach(function (k) { delete _phienGanNhat[k]; });
      if (typeof window !== "undefined" && window.JavisChatCache && window.JavisChatCache.left && window.JavisChatCache.left()) return;   // signed out: see luuViTri
      localStorage.setItem(LAST_CHAT_KEY, JSON.stringify(_phienGanNhat));
    } catch (e) {}
  }
  // 16 s: a batched read may wait ANSWER_WAIT_MS (4 s) before going to the server on its own, and the open makes a few
  // reads in a row. 12 s showed the error on opens that were only slow, never stuck (#1213).
  var OPEN_WAIT_MS = 16000;
  var OPEN_RECHECK_MS = 2000;
  // The Javis Core POST is never retried by fetch-gop.js and had no limit: a connection that hung kept the open waiting
  // for good (#1213). Past this it is cut and the error with its Retry shows.
  var CORE_SESSION_WAIT_MS = 15000;
  function reconnecting() {
    try { return !!(window.JavisFetchGop && window.JavisFetchGop.retrying && window.JavisFetchGop.retrying()); }
    catch (e) { return false; }
  }
  function abortAfter(ms) {
    if (typeof AbortController !== "function") return undefined;
    var c = new AbortController();
    setTimeout(function () { try { c.abort(); } catch (e) {} }, ms);
    return c.signal;
  }
  function clearOpenError() {
    var el = S.el && S.el.querySelector("#wsIdentity"); if (!el) return;
    el.querySelectorAll(".ws-err, #wsRetry").forEach(function (n) { n.remove(); });
  }
  async function chayQuyTrinh() {
    var item = dangChon();
    if (!ready || S.loai !== "workflow" || !item || !window.JavisSend) return;
    var td = tienDoHienTai(item);
    if (td.trang_thai === "dang" || td.cho_duyet) return;
    var input = document.getElementById("chatInput");
    // Cờ wfRun: bấm nút Chạy là ý định chạy đã nói rõ bằng một cú bấm, nên server
    // không xét lại xem câu trong ô nhập có phải đang nói về chính quy trình không.
    window.JavisSend((input && input.value.trim()) || t("ws.run_default"), { wfRun: true });
  }
  function veLoi(msg) { var el = S.el && S.el.querySelector("#wsIdentity"); if (el) {
    el.innerHTML += '<small class="ws-err">' + esc(msg) + '</small><button type="button" class="ws-btn" id="wsRetry">' + esc(t("ws.retry_session")) + '</button>';
    el.querySelector("#wsRetry").onclick = lamLai;
  } }
  // Thử lại = tải lại DANH SÁCH rồi mới mở phiên, không phải chỉ mở lại phiên. Hỏng ở bước tải
  // danh sách (gọi /agents trượt) thì cột trái trống trơn và dangChon() trả null, nên cái nút
  // cũ chỉ gọi moPhien(null): nó xoá câu lỗi, thay bằng lời mời chọn một cộng sự ở một cột
  // trái không có gì, và không tải lại thứ vừa hỏng. Chủ dự án gặp đúng màn này (15/09).
  async function lamLai() {
    var lanNay = lanDung, moi;
    try { moi = await loadListFresh(); } catch (e) { moi = null; }
    if (!active || lanNay !== lanDung) return;
    if (!moi) { veGiua(dangChon()); veLoi(t("ws.err_list")); return; }
    drawnFor = lanNay;
    clearOpenError();
    // A partner asked for from a link (openCommand) while the list hung still opens, not the default one.
    if (pendingCommand) { var cmd = pendingCommand; pendingCommand = null; selectCommand(cmd); return; }
    chonSan(); veTrai(); chonMacDinh();
  }
  // `nhac` = câu thay cho lời mời chọn mục, dùng khi danh sách rỗng (chưa có gì để chọn cả).
  function veGiua(item, nhac) {
    var el = S.el && S.el.querySelector("#wsIdentity"); if (!el) return;
    // Không có mục nào để mở VÀ danh sách thật sự rỗng (đã tải xong) = màn khởi đầu.
    veKhoiDau(!item && daTai && !danhSach().length);
    if (!item) {
      el.innerHTML = '<strong>' + esc(nhac || t("ws.pick_one")) + '</strong>';
      if (nhac) { var o = document.getElementById("chatInput"); if (o) o.placeholder = nhac; }
      return;
    }
    if (M() && S.loai === "workflow") drawMemberWorkflow(item);
    el.innerHTML = (S.loai === "agent" ? avatar(item, 24) : ic("workflow")) + '<div><strong>' + esc(item.name) + '</strong></div>';
    var inp = document.getElementById("chatInput");
    if (inp) inp.placeholder = S.loai === "agent" ? t("ws.ph_agent", { ten: item.name }) : t("ws.ph_workflow");
  }

  // A workflow on an account's page: its steps in the place of the chat, which stays hidden (`onboard-on`).
  function drawMemberWorkflow(item) {
    var host = S.el.querySelector("#wsOnboard");
    S.el.querySelector(".ws-main").classList.add("onboard-on");
    host.hidden = false;
    host.innerHTML = M().workflowHtml(item, agentOf);
  }
  // ---------- màn khởi đầu ----------
  // Brain mới tinh (hay tab Quy trình khi chưa có quy trình nào): cột giữa không có gì để trò
  // chuyện, ô nhập đã khoá từ chonMacDinh, mà màn hình chỉ nói một câu "chưa có cộng sự nào"
  // rồi để người dùng tự mò sang cột trái. Chủ dự án bấm vào giữa màn hình, không ra gì cả
  // (15/09). Nay chỗ khung chat là chính hai nút TẠO TRỢ LÝ và TẠO QUY TRÌNH, bấm là mở thẳng
  // trình tạo của Studio - kể cả nút của loại KHÁC tab đang đứng.
  function veKhoiDau(hien) {
    var el = S.el; if (!el) return;
    var main = el.querySelector(".ws-main"), host = el.querySelector("#wsOnboard");
    if (main && main.classList) main.classList.toggle("onboard-on", !!hien);
    if (!host) return;
    host.hidden = !hien;
    if (!hien) { host.innerHTML = ""; return; }
    if (M()) {
      host.innerHTML = ic("bot", { cls: "ws-ob-ic", size: "34px" }) +
        '<h3>' + esc(t(S.can.agent ? "ws.start_title" : "ws.start_no_agent")) + (S.can.agent ? infoBtn() : "") + '</h3>' +
        (S.can.agent ? infoBody(esc(t("ws.member_start_desc"))) +
          '<div class="ws-ob-acts"><button type="button" class="ws-btn primary" id="wsObAgent">' + ic("plus") + ' ' + esc(t("ws.new_agent")) + '</button></div>'
          : S.other.length ? "" : '<p>' + esc(t("mag.none")) + '</p>') +
        (S.other.length ? '<div class="wm-else">' + elsewhereHtml() + '</div>' : "");
      var nm = host.querySelector("#wsObAgent"); if (nm) nm.onclick = function () { taoMoi("agent"); };
      wireElsewhere(host);
      return;
    }
    var trong = !S.agents.length && !S.workflows.length;
    var tieu = trong ? t("ws.start_title") : t(S.loai === "agent" ? "ws.start_no_agent" : "ws.start_no_workflow");
    host.innerHTML = ic("bot", { cls: "ws-ob-ic", size: "34px" }) +
      '<h3>' + esc(tieu) + infoBtn() + '</h3>' + infoBody(esc(t("ws.start_desc"))) +
      '<div class="ws-ob-acts">' +
        '<button type="button" class="ws-btn primary" id="wsObAgent">' + ic("plus") + ' ' + esc(t("ws.new_agent")) + '</button>' +
        '<button type="button" class="ws-btn primary" id="wsObWf">' + ic("plus") + ' ' + esc(t("ws.new_workflow")) + '</button>' +
        '<button type="button" class="ws-btn" id="wsObStore">' + ic("package") + ' Javis Store</button>' +
      '</div>';
    var nut = function (id, fn) { var b = host.querySelector(id); if (b) b.onclick = fn; };
    nut("#wsObAgent", function () { taoMoi("agent"); });
    nut("#wsObWf", function () { taoMoi("workflow"); });
    nut("#wsObStore", function () { nhom("packs", function () { if (window.JavisPacks && window.JavisPacks.moKho) window.JavisPacks.moKho(S.loai, "workspace", t("page.workspace.label")); }); });
  }

  // ---------- ẩn/hiện cột bên phải, nhớ lựa chọn (0.142.0) ----------
  // Lớp `right-open` nghĩa là "ngược với mặc định CSS của khổ màn" (xem console.css): màn rộng là ĐANG ẨN, màn hẹp là
  // ngăn kéo ĐANG MỞ. Hai hàm dưới đây nói bằng nghĩa "hiện/ẩn" để chỗ gọi khỏi phải nhớ chuyện đảo đó.
  function manRong() { return !window.matchMedia("(max-width: 1060px)").matches; }
  // Đổi khổ màn (thu cửa sổ còn nửa màn hình, xoay máy tính bảng): lớp `right-open` đổi nghĩa theo khổ, nên phải đặt lại
  // cho đúng nghĩa mới (review 0.142.0). Màn hẹp: ngăn kéo đóng. Màn rộng: theo lựa chọn đã nhớ. Gắn một lần cho cả trang.
  var _khoManGan = false;
  function theoKhoMan() {
    if (_khoManGan || !window.matchMedia) return;
    var mq = window.matchMedia("(max-width: 1060px)");
    var doi = function () {
      var page = active && S.el && S.el.querySelector("#wsPage");
      if (!page) return;
      page.classList.toggle("right-open", manRong() ? !nhoPhaiHien() : false);
    };
    if (mq.addEventListener) mq.addEventListener("change", doi); else if (mq.addListener) mq.addListener(doi);
    _khoManGan = true;
  }
  function nhoPhaiHien() { try { return localStorage.getItem("javis_ws_right") === "1"; } catch (e) { return false; } }
  function phaiDangHien() {
    var page = S.el && S.el.querySelector("#wsPage");
    if (!page) return false;
    return manRong() ? !page.classList.contains("right-open") : page.classList.contains("right-open");
  }
  // `tamThoi`: hiện cột vì một thao tác cần nó (vd. mở Cài đặt để xác nhận trợ lý), không ghi đè lựa chọn đã nhớ.
  function datPhai(hien, tamThoi) {
    var page = S.el && S.el.querySelector("#wsPage");
    if (!page) return;
    page.classList.toggle("right-open", manRong() ? !hien : !!hien);
    if (manRong() && !tamThoi) { try { localStorage.setItem("javis_ws_right", hien ? "1" : "0"); } catch (e) {} }
  }

  // ---------- kéo đường biên để đổi bề rộng cột ----------
  var BE_RONG = { left: { bien: "--ws-left-w", khoa: "javis_ws_left_w", min: 220, max: 560 },
    right: { bien: "--ws-right-w", khoa: "javis_ws_right_w", min: 280, max: 640 } };
  var CHAT_TOI_THIEU = 360;   // khung chat giữa không bao giờ hẹp hơn mức này vì kéo hai cột bên
  // 0.191.0 (owner, 16/10/2026: "khi co nhỏ vào đến 1 cỡ thì nó chỉ còn các hình avatar thôi"): dragging the list edge
  // past NGUONG_MINI snaps the column to MINI_W, a strip of avatars only (class ws-mini on the page; hover shows the
  // name card). Dragging back out past the threshold gives the normal list again.
  var MINI_W = 72, NGUONG_MINI = 160;
  // 0.196.0: the right panel (History, Jobs, Settings) folds away when let go narrower than this (its min 280 less 60,
  // the same gap as the list's snap; col-resize.js FOLD_AT).
  var NGUONG_AN_PHAI = 220;
  function chanBeRong(ben, w, page) {
    if (ben === "left" && w < NGUONG_MINI) return MINI_W;
    var c = BE_RONG[ben], tran = c.max;
    var tong = page && page.clientWidth;
    if (tong) {
      tran = Math.min(tran, Math.round(tong * (ben === "left" ? 0.45 : 0.5)));
      // Trừ cả bề rộng cột bên kia đang hiện (review 0.142.0): kéo cả hai cột tới trần thì khung chat còn chừng 100px.
      var khac = page.querySelector && page.querySelector(ben === "left" ? "#wsRight" : "#wsLeft");
      var wk = 0;
      try { wk = khac && getComputedStyle(khac).display !== "none" && getComputedStyle(khac).position !== "absolute" ? khac.getBoundingClientRect().width : 0; } catch (e) { wk = 0; }
      tran = Math.min(tran, tong - wk - CHAT_TOI_THIEU);
    }
    return Math.max(c.min, Math.min(tran, Math.round(w)));
  }
  function apBeRong(page) {
    Object.keys(BE_RONG).forEach(function (ben) {
      var v = 0;
      try { v = parseInt(localStorage.getItem(BE_RONG[ben].khoa) || "0", 10) || 0; } catch (e) {}
      if (v) datBeRong(page, ben, chanBeRong(ben, v, page));
    });
  }
  function datBeRong(page, ben, w) {
    if (w) page.style.setProperty(BE_RONG[ben].bien, w + "px");
    else page.style.removeProperty(BE_RONG[ben].bien);
    if (ben === "left") {
      page.classList.toggle("ws-mini", w === MINI_W);
      if (w !== MINI_W) anTheMini();
    }
  }
  function luuBeRong(ben, w, page) {
    datBeRong(page, ben, w);
    try { localStorage.setItem(BE_RONG[ben].khoa, String(w)); } catch (e) {}
  }
  // The name card of the avatar strip: the row's name, role or step count, and time, next to the avatar under the
  // pointer. The card itself is shared with the Teams page (0.196.0: JavisColResize.miniTip in col-resize.js).
  function anTheMini() {
    var CR = typeof window !== "undefined" ? window.JavisColResize : null;
    if (CR && CR.miniTip) CR.miniTip.hide();
  }
  function hienTheMini(b) {
    var page = S.el && S.el.querySelector("#wsPage");
    if (!page || !page.classList.contains("ws-mini") || heptLai()) return;
    anTheMini();
    var ten = b.querySelector(".ws-item-top > strong"), phu = b.querySelector(".ws-item-text > small");
    var wrap = b.closest(".ws-item-wrap"), gio = wrap && wrap.querySelector(".ws-item-time");
    var anh = b.querySelector(".ws-item-ic");
    var x = (S.agents || []).filter(function (a) { return a.slug === b.dataset.slug; })[0];
    var tt = S.loai === "agent" && x && S.jc && window.JavisAgentJobs && window.JavisAgentJobs.statusText
      ? window.JavisAgentJobs.statusText(S.jc[x.slug], chuaDoc(x.slug)) : "";
    var st = tt ? window.JavisAgentJobs.statusOf(S.jc[x.slug], chuaDoc(x.slug)) : "";
    window.JavisColResize.miniTip.show(b, { ava: anh ? anh.innerHTML : "", name: ten ? ten.textContent : "",
      time: gio ? gio.textContent : "", sub: phu ? phu.textContent : (x && x.role) || "", stText: tt, st: st });
  }
  function noiKeoBien(page) {
    page.querySelectorAll("[data-resize]").forEach(function (h) {
      var ben = h.dataset.resize;
      var cot = page.querySelector(ben === "left" ? "#wsLeft" : "#wsRight");
      var batDau = null, tho = 0;
      h.addEventListener("pointerdown", function (e) {
        if (e.button !== 0 || !cot) return;
        e.preventDefault();
        batDau = { x: e.clientX, w: cot.getBoundingClientRect().width };
        try { h.setPointerCapture(e.pointerId); } catch (e2) {}
        page.classList.add("ws-resizing");
      });
      h.addEventListener("pointermove", function (e) {
        if (!batDau) return;
        var dx = e.clientX - batDau.x;
        tho = batDau.w + (ben === "left" ? dx : -dx);
        datBeRong(page, ben, chanBeRong(ben, tho, page));
        // 0.196.0: the right panel shows it will fold away while dragged past the fold point.
        if (ben === "right" && cot.classList) cot.classList.toggle("col-resize-folding", tho < NGUONG_AN_PHAI);
      });
      var xong = function () {
        if (!batDau) return;
        var w0 = batDau.w;
        batDau = null;
        page.classList.remove("ws-resizing");
        if (cot.classList) cot.classList.remove("col-resize-folding");
        if (ben === "right" && tho && tho < NGUONG_AN_PHAI) {
          // 0.196.0 (owner, 17/10/2026: "kéo đến 1 cỡ nhất định thì nó ẩn vào thụt luôn vào trong"): let go that narrow and
          // the panel folds away like its X button; its width before the drag is kept for when it opens again.
          luuBeRong(ben, chanBeRong(ben, w0, page), page);
          tho = 0;
          datPhai(false);
          return;
        }
        tho = 0;
        luuBeRong(ben, chanBeRong(ben, cot.getBoundingClientRect().width, page), page);
      };
      h.addEventListener("pointerup", xong);
      h.addEventListener("pointercancel", xong);
      // Bàn phím: mũi tên trái/phải đổi 16px; nhấp đúp trả về bề rộng mặc định.
      h.addEventListener("keydown", function (e) {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        var buoc = (e.key === "ArrowRight" ? 16 : -16) * (ben === "left" ? 1 : -1);
        luuBeRong(ben, chanBeRong(ben, cot.getBoundingClientRect().width + buoc, page), page);
      });
      h.addEventListener("dblclick", function () {
        datBeRong(page, ben, 0);
        try { localStorage.removeItem(BE_RONG[ben].khoa); } catch (e) {}
      });
    });
  }

  function thuGonCaiDat() {
    // Chủ đã chọn hiện cột phải ở màn rộng (0.142.0): lưu xong không tự thu cột về, giữ đúng lựa chọn đã nhớ.
    if (manRong() && nhoPhaiHien()) return;
    var page = S.el && S.el.querySelector("#wsPage");
    if (page) page.classList.toggle("right-open", !window.matchMedia("(max-width: 1060px)").matches);
  }
  async function sauLuu(item, loai) {
    await taiDanhSach();
    if (!active || S.loai !== loai || S.chon[loai] !== item.slug) return;
    veTrai(); veGiua(dangChon());
    // Retry session setup after saving; never unlock a chat bound to the wrong agent.
    if (!ready && !await moPhien(dangChon(), false)) return;
    thuGonCaiDat();
    var input = document.getElementById("chatInput");
    if (input) input.focus();
  }

  // Javis Core may have saved a new name in the turn that just ended (`javis_core_name`): read it back so the list,
  // the chat header and the card show it without a reload (owner, 04/11/2026).
  async function docLaiTenCore(ag) {
    var d = null;
    try { d = await api("/agents?brain=" + encodeURIComponent(brain()) + "&prompt=0&system=1"); } catch (e) { return; }
    var moi = d && Array.isArray(d.agents) && d.agents.filter(function (a) { return a.slug === ag.slug; })[0];
    if (!moi || (moi.name === ag.name && (moi.style || "") === (ag.style || ""))) return;
    ag.name = moi.name; ag.custom_name = moi.custom_name; ag.style = moi.style;
    if (!active || S.loai !== "agent") return;
    veDanhSach();
    if (dangChon() === ag) { veGiua(ag); vePhai(ag); }
  }

  // ---------- cột phải ----------
  /** Tab cột phải cho LOẠI đang xem: trợ lý và quy trình nhớ riêng (xem S.tabCua). */
  function tabTheoLoai() { return (S.tabCua && S.tabCua[S.loai]) || S.tabPhai; }
  // Which partner the right column was last drawn for ("agent:slug" / "workflow:slug"), on which page mount.
  function khoaPhai(item) { return item ? S.loai + ":" + item.slug + "|" + brain() : ""; }
  function phaiDaVeCho(item) {
    var host = S.el && S.el.querySelector("#wsRightSet");
    return !!(item && host && host.firstChild && S.phaiCua === khoaPhai(item) && S.phaiEl === S.el);
  }
  function vePhai(item) {
    var host = S.el && S.el.querySelector("#wsRightSet"); if (!host) return;
    S.phaiCua = khoaPhai(item); S.phaiEl = S.el;
    // TRẢ cây thư mục về trước khi vẽ lại cột phải. Vẽ lại chỉ ghi vào khung Cài đặt, nhưng
    // cây là node mượn và chỉ có một bản: trả rồi mượn lại theo tab đang mở là luật gọn nhất,
    // khỏi phải nhớ chỗ nào được phép ghi đè chỗ nào không.
    traCayThuMuc();
    if (!item) { host.innerHTML = ""; veLichSu(null); chonTabPhai(tabTheoLoai()); return; }
    if (M()) {
      if (S.loai === "agent") { drawMemberSettings(host, item); veLichSu(item); chonTabPhai(tabTheoLoai()); }
      return;
    }
    if (S.loai === "agent") {
      // 0.190.0 (owner, 16/10/2026: "tối giản nhất, người ta không cần hiểu gì về cài đặt cũng dùng được"): the column
      // opens on what every assistant app has (picture, name, role, instructions, documents, skills, model). The Auto
      // block sits below and shows only while Auto is on (veAuto); lessons are handled in chat (javis_memory).
      // 2026-11-05 (owner): Javis Core opens this same form, picture, name, role, instructions, documents, skills,
      // model. Being the system assistant only drops Export and Delete; its Auto stays on (veAuto).
      host.innerHTML = '<div class="ws-form" id="wsAgentForm"></div><div class="ws-auto-block" id="wsAuto"></div>' +
        (item.system ? "" : '<div class="ws-acts"><button type="button" class="ws-btn" id="wsExport">' + esc(t("studio.export")) + '</button>' +
        '<button type="button" class="ws-btn" id="wsDup">' + esc(t("ws.duplicate")) + '</button>' +
        '<button type="button" class="ws-btn danger" id="wsDel">' + esc(t("common.delete")) + '</button></div>');
      // MƯỢN chính trình sửa agent của Studio (studio.js), không dựng bản thứ hai: chọn model,
      // chọn skill, nhóm... đã nằm ở đó, chép lại là hai bản trôi lệch nhau ngay lần sửa đầu.
      if (window.JavisStudio && window.JavisStudio.editAgent) {
        window.JavisStudio.editAgent(item, { host: host.querySelector("#wsAgentForm"),
          onSaved: async function () { await sauLuu(item, "agent"); } });
      }
      veAuto(item);
      if (!item.system) {
        host.querySelector("#wsExport").onclick = function () { window.JavisStudio && window.JavisStudio.exportItem("agent", item.slug); };
        // 2026-12-21: one press makes a copy (same role, skills, documents, model, settings; no chats) and opens it.
        host.querySelector("#wsDup").onclick = async function () {
          var nut = this; nut.disabled = true;
          try {
            var r = await api("/agents/duplicate", { method: "POST", body: fd({ slug: item.slug, brain: brain() }) });
            if (r && r.ok && r.slug) { S.chon.agent = r.slug; await taiDanhSach(); chonSan(); veTrai(); chonMacDinh(); }
            else alert((r && r.error) || t("ws.duplicate_fail"));
          } catch (e) { alert(t("ws.duplicate_fail")); }
          finally { nut.disabled = false; }
        };
        host.querySelector("#wsDel").onclick = async function () {
          if (!confirm(t("studio.del_ag", { ten: item.name }))) return;
          await api("/agents/delete", { method: "POST", body: fd({ slug: item.slug, brain: brain() }) });
          S.chon.agent = null; await taiDanhSach(); chonSan(); veTrai(); chonMacDinh();
        };
      }
    } else {
      var td = tienDoHienTai(item);
      // A long description shows two lines; the full text sits behind the (i) on the title.
      var moTa = item.description || t("ws.wf_sub", {n:cacBuoc(item).length}), dai = moTa.length > 100;
      host.innerHTML = '<div class="ws-workflow-head">'+ic("workflow")+'<h3>'+esc(item.name)+(dai ? infoBtn() : "")+'</h3>'+
        '<p'+(dai ? ' class="j-clamp2"' : '')+'>'+esc(moTa)+'</p>'+(dai ? infoBody(esc(moTa)) : "")+
        '<button type="button" class="ws-btn primary ws-run-button" id="wsRun">'+ic("play")+' '+esc(t("ws.run"))+'</button></div>'+ '<div class="ws-rtitle">' + esc(t("ws.wf_progress")) + '</div>' +
        '<div class="ws-prog"><div style="width:' + phanTram(td) + '%"></div></div>' +
        '<div class="ws-status" id="wsWfStatus">' + esc(nhanTienDo(td)) + '</div>' +
        '<div class="ws-steps" id="wsSteps"></div>' +
        '<div class="ws-acts"><button type="button" class="ws-btn" id="wsEditWf">' + esc(t("ws.edit_steps")) + '</button>' +
        '<button type="button" class="ws-btn" id="wsExport">' + esc(t("studio.export")) + '</button>' +
        '<button type="button" class="ws-btn danger" id="wsDel">' + esc(t("common.delete")) + '</button></div>';
      host.querySelector("#wsRun").onclick = chayQuyTrinh;
      veBuoc(item, td);
      host.querySelector("#wsEditWf").onclick = function () { var moi = dangChon() || item; window.JavisStudio && window.JavisStudio.editWorkflow(moi, { onSaved: async function () { await sauLuu(moi, "workflow"); } }); };
      host.querySelector("#wsExport").onclick = function () { window.JavisStudio && window.JavisStudio.exportItem("workflow", item.slug); };
      host.querySelector("#wsDel").onclick = async function () {
        if (!confirm(t("studio.del_wf", { ten: item.name }))) return;
        await api("/workflows/delete", { method: "POST", body: fd({ slug: item.slug, brain: brain() }) });
        S.chon.workflow = null; await taiDanhSach(); chonSan(); veTrai(); chonMacDinh();
      };
    }
    veLichSu(item);
    chonTabPhai(tabTheoLoai());
  }
  // The settings column of an account: the owner's own form for a partner it made and may edit (studio.js), else a card
  // that says what the partner is. Its instructions are not in the answer for the card (member_agents.detail).
  async function drawMemberSettings(host, item) {
    if (item.edit && window.JavisStudio && window.JavisStudio.editAgent) {
      host.innerHTML = '<div class="ws-form" id="wsAgentForm"></div>' + (item["delete"] ? '<div class="ws-acts">' +
        '<button type="button" class="ws-btn danger" id="wsDel">' + esc(t("common.delete")) + '</button></div>' : "");
      window.JavisStudio.editAgent(item, { host: host.querySelector("#wsAgentForm"), member: memberForm(),
        onSaved: async function () { await sauLuu(item, "agent"); } });
      var del = host.querySelector("#wsDel"); if (del) del.onclick = function () { xoaMuc(item); };
      return;
    }
    host.innerHTML = dangTaiHtml("common.loading");
    var key = S.phaiCua, d = null;
    try { d = await M().detail(S.meBrain, item.slug); } catch (e) {}
    if (S.phaiCua !== key || !host.isConnected) return;
    host.innerHTML = d && d.agent ? M().cardHtml(d.agent) : '<div class="ws-empty">' + esc((d && d.error) || t("mag.err")) + '</div>';
  }
  // Khối Cộng hưởng của trợ lý (resonance-agent.js). Biết phiên đang mở để server nói được phiên này dùng được mã
  // hiện tại không; "Mở cuộc trò chuyện mới" đi đúng đường mở phiên của trang (moPhien), không tự chuyển phiên cũ.
  // The Auto block of one assistant: goals and pulse, while its Auto switch (left row) is on. Off means nothing to
  // show, so the column stays the plain settings form. A `missing` or `retired` assistant shows it too: the row's
  // "Auto: needs confirming" button opens this column, and the confirm buttons live in this block (0.521.0 hid them).
  function veAuto(item) {
    var box = S.el && S.el.querySelector("#wsAuto");
    if (!box || !item) return;
    var show = item.system || autoBat(S.rs, item.slug) || autoBlocked(S.rs, item.slug);
    if (!window.JavisResonanceAgent || !show) { box.innerHTML = ""; return; }
    if (box.querySelector("#wsResonance")) return;
    box.innerHTML = '<div class="rsa-panel" id="wsResonance"></div><div class="rsa-panel pulse-panel" id="wsPulse"></div>';
    ganCongHuong(item);
  }
  function ganCongHuong(item, sid) {
    var host = S.el && S.el.querySelector("#wsResonance");
    if (!host || !window.JavisResonanceAgent || !item) return;
    window.JavisResonanceAgent.mount(host, { slug: item.slug,
      sessionId: sid || (window.JavisSessions && window.JavisSessions.current && window.JavisSessions.current()) || "",
      onNewSession: function () { var x = dangChon(); return x ? moPhien(x, true) : false; } });
    // T3: bảng Nhịp chủ động (agent-pulse.js) ngay dưới Cộng hưởng: mọi ngữ cảnh của trợ lý, nút chỉ báo xong sau 200.
    var ph = S.el && S.el.querySelector("#wsPulse");
    // 0.190.0: the compact view: one plain line for the daily limit and pending proposals only (no pace, no thresholds).
    if (ph && window.JavisPulse) window.JavisPulse.mount(ph, { slug: item.slug, brain: brain(), compact: true });
  }
  function tenAgent(slug) { var a = S.agents.find(function (x) { return x.slug === slug; }); return a ? a.name : (slug || ""); }
  // Tiến độ ĐANG XEM: lần chạy sống của phiên đang mở nếu có, không thì khung rỗng dựng từ
  // các bước khai trong file quy trình (để cột phải vẫn nói được quy trình này làm những gì).
  function tienDoHienTai(item) {
    var sid = window.JavisSessions ? window.JavisSessions.current() : null;
    if (sid && S.tienDo[sid]) return S.tienDo[sid];
    var buocs = cacBuoc(item);
    var td = tienDoMoi(buocs.length);
    td.buoc.forEach(function (b, i) { b.agent = tenAgent((buocs[i] || {}).agent); });
    return td;
  }
  function nhanTienDo(td) {
    if (td.trang_thai === "dang") return t("ws.running_step", { a: td.hien_tai + 1, b: td.buoc.length });
    if (td.trang_thai === "xong") return t("ws.done");
    if (td.trang_thai === "loi") return t("ws.failed");
    if (td.trang_thai === "dung") return t("ws.stopped");
    if (td.cho_duyet) return t("ws.waiting");
    return t("ws.ready");
  }
  function veBuoc(item, td) {
    var host = S.el && S.el.querySelector("#wsSteps"); if (!host) return;
    var buocs = cacBuoc(item);
    host.innerHTML = td.buoc.map(function (b, i) {
      var step = buocs[i] || {};
      var task = (step.name || step.title || step.task || "").replace(/\{\{input\}\}/g, t("ws.input_label")).replace(/\{\{prev\}\}/g, t("ws.previous_result"));
      var agent = agentOf(step.agent || b.agent);
      var nhan = { cho: t("ws.step_wait"), dang: t("ws.step_doing"), xong: t("ws.step_done"), loi: t("ws.step_err") }[b.trang_thai];
      return '<div class="ws-step ' + b.trang_thai + '"><span class="ws-num">' + (b.trang_thai === "xong" ? ic("check") : (i + 1)) + '</span>' +
        '<strong>' + esc(task.slice(0, 80) || t("ws.step_n", { n: i + 1 })) + '</strong><small>' + esc(nhan) + (b.loi ? ": " + esc(b.loi) : "") + '</small>' +
        '<div class="ws-who">' + avatar(agent, 26, b.trang_thai === "dang" ? "thinking" : "idle") + ' ' + esc(agent.name || b.agent || step.agent) + '</div></div>';
    }).join("") + (td.cho_duyet ? '<div class="ws-wait">' + esc(t("studio.wait1")) + ' "' + esc(td.cho_duyet.node) + '"' + (td.cho_duyet.prompt ? ": " + esc(td.cho_duyet.prompt) : "") +
      '<div><button type="button" class="ws-btn primary" id="wsApprove">' + esc(t("studio.approve")) + ' ' + esc(td.cho_duyet.code) + '</button><small>' + esc(t("studio.wait_warn")) + '</small></div></div>' : "");
    var ap = host.querySelector("#wsApprove");
    if (ap) ap.onclick = function () {
      ap.disabled = true;
      var sid = window.JavisSessions ? window.JavisSessions.current() : null;
      if (!sid || !window.JavisWsSend) return;
      window.JavisWsSend({ action: "wf_resume", session_id: sid, task_id: td.cho_duyet.task_id, node: td.cho_duyet.node, code: td.cho_duyet.code, brain: brain() });
      td.cho_duyet = null; td.trang_thai = "dang"; veBuoc(item, td);
    };
    var run = S.el.querySelector("#wsRun");
    if (run) { run.disabled = !ready || td.trang_thai === "dang" || !!td.cho_duyet; run.textContent = t(td.trang_thai === "dang" ? "ws.running" : "ws.run"); }
    var stt = S.el.querySelector("#wsWfStatus"); if (stt) stt.textContent = nhanTienDo(td);
    var pg = S.el.querySelector(".ws-prog > div"); if (pg) pg.style.width = phanTram(td) + "%";
  }
  // ---------- tab LỊCH SỬ (cột phải) ----------
  // Trước 0.59.3 lịch sử nằm DƯỚI ĐÁY khung Cài đặt: muốn xem lần chạy hôm qua thì phải cuộn
  // qua hết form sửa trợ lý, qua ba nút Xuất/Xoá, qua danh sách bước. Chủ dự án nói thẳng là
  // không tiện. Nay nó là một TAB riêng, ngang hàng với Cài đặt và Thư mục, đúng kiểu cột lịch
  // sử của trang Trò chuyện: bấm một cái là ra, không phải cuộn tìm.
  //
  // MỘT danh sách, không phải hai (chủ dự án chốt 16/09). Trước đây tab này xếp chồng "LẦN
  // CHẠY" lên trên "HỘI THOẠI", mà mỗi lần chạy quy trình ĐẺ RA đúng một hội thoại: cùng một
  // việc hiện hai lần, hai mốc giờ, hai chỗ để bấm, và bấm vào đâu cũng mở đúng một phiên.
  // Nay chỉ còn danh sách hội thoại - bản mượn của trang Trò chuyện, sẵn ô tìm, ghim, đổi
  // tên, xoá và nút "Xem thêm" - còn thứ RIÊNG của lần chạy thì gắn thẳng vào hàng hội thoại
  // của nó qua hàm trang trí: avatar những trợ lý đã phối hợp, và trạng thái (xong/lỗi/chờ).
  // Nút "Hội thoại mới" cùng ô tìm nhờ vậy đứng ngay đầu tab, không bị một danh sách khác đẩy
  // xuống giữa cột.
  function veLichSu(item) {
    var host = S.el && S.el.querySelector("#wsRightHistory"); if (!host) return;
    S.lanChay = {};
    if (!item) { host.innerHTML = '<div class="ws-empty">' + esc(t("ws.pick_one")) + '</div>'; return; }
    host.innerHTML = '<div class="ws-chatside" id="wsSess"></div>';
    // Danh sách hội thoại là CHÍNH cột lịch sử của trang Trò chuyện (sessions-ui.js), gắn vào
    // đây ở chế độ lọc theo kênh: cùng ô tìm, cùng nhóm theo ngày, cùng ghim / đổi tên / xoá,
    // cùng nút "Xem thêm". Chủ dự án yêu cầu đúng trải nghiệm ấy chứ không phải một danh sách
    // rút gọn khác; và một bản thứ hai thì lệch dần khỏi bản gốc ngay từ lần sửa đầu tiên.
    if (window.JavisChatSide && window.JavisChatSide.mount) {
      window.JavisChatSide.mount(host.querySelector("#wsSess"), {
        kenh: kenh(item), chiHoiThoai: true,
        onNew: function () { var x = dangChon(); if (x) moPhien(x, true); },
        trangTri: S.loai === "workflow" ? trangTriHang : null,
      });
    }
    if (S.loai === "workflow") taiLichSu(item);
  }
  // Trang trí một hàng hội thoại bằng dữ liệu LẦN CHẠY của đúng phiên đó. Tra sổ S.lanChay
  // (taiLichSu nạp) chứ không đi hỏi mạng ở đây: hàm này chạy một lần cho MỖI hàng, mỗi lần
  // danh sách vẽ lại.
  function trangTriHang(s) {
    var r = S.lanChay && S.lanChay[s && s.id]; if (!r) return null;
    var slugs = Array.from(new Set((r.steps || []).map(function (b) { return b.agent; }).filter(Boolean))).slice(0, 3);
    var nhan = r.nhan || r.status || "";
    return {
      dau: slugs.length ? '<span class="ws-run-avatars">' + slugs.map(function (sl) { return avatar(agentOf(sl), 18); }).join("") + '</span>' : "",
      meta: nhan ? '<span class="ci-badge ws-run-badge ' + esc(r.status || "") + '">' + esc(nhan) + '</span>' : "",
    };
  }
  // Hàng của phiên ĐANG MỞ do chính cột lịch sử tự tô (lớp .active, mỗi lần
  // JavisChatSide.refresh chạy) - từ 0.59.20 tab này không còn danh sách nào của riêng nó nữa
  // nên ở đây không phải tô gì cả.
  // Nạp SỔ lần chạy: session_id -> lần chạy. Không vẽ danh sách nào cả - dữ liệu này chỉ để
  // trang trí hàng hội thoại tương ứng (xem trangTriHang), nên nạp xong thì bảo cột lịch sử
  // vẽ lại là đủ. Lấy 40 cho khớp hai trang "Xem thêm" của cột đó (mỗi trang 20).
  async function taiLichSu(item) {
    var r = await api("/workflows/runs?brain=" + encodeURIComponent(brain()) + "&slug=" + encodeURIComponent(item.slug) + "&limit=40");
    // Về trễ: người dùng có thể đã đổi sang mục khác trong lúc chờ mạng. Ghi vào sổ lúc này là
    // dán nhãn lần chạy của quy trình A lên hội thoại của quy trình B.
    if (!conDangXem(item)) return;
    var so = {};
    (r.runs || []).forEach(function (x) { if (x.session_id) so[x.session_id] = x; });
    S.lanChay = so;
    if (window.JavisChatSide && window.JavisChatSide.refresh) window.JavisChatSide.refresh();
  }
  // ---------- sự kiện quy trình từ WebSocket ----------
  // app.js chuyển MỌI khung wf_event vào đây, kể cả của phiên đang không mở: ghi theo
  // session_id để mở lại phiên đó là thấy ngay tiến độ, không phải chạy lại từ đầu.
  function onWfEvent(frame) {
    var sid = frame.session_id, ev = frame.event || {}; if (!sid) return;
    var item = dangChon();
    // Phiên mở từ cột LỊCH SỬ đi thẳng qua JavisSessions.open (module lịch sử lo), không qua
    // moPhien nên chưa có tên trong sổ "phiên nào của cộng sự nào". Lần chạy đầu tiên ở đó mà
    // thiếu dòng này thì icon quay ở cột trái không bao giờ bật: dangChay() tra sổ không thấy.
    if (item && !S.sessionCuaPhien[sid] &&
        window.JavisSessions && window.JavisSessions.current() === sid) {
      S.sessionCuaPhien[sid] = item.slug;
    }
    if (!S.tienDo[sid]) {
      var n = (item && S.loai === "workflow" && S.sessionCuaPhien[sid] === item.slug) ? cacBuoc(item).length : Number(ev.steps || 0);
      S.tienDo[sid] = tienDoMoi(n);
    }
    apDung(S.tienDo[sid], ev);
    // Vẽ lại danh sách trái ở MỌI sự kiện, kể cả của phiên đang không mở: icon quay ở hàng
    // quy trình đọc từ S.tienDo, nên không vẽ lại thì bắt đầu chạy mà hàng vẫn đứng im, và
    // chạy xong rồi mà vẫn quay.
    if (S.loai === "workflow") veDanhSach();
    var cur = window.JavisSessions ? window.JavisSessions.current() : null;
    if (item && S.loai === "workflow" && cur === sid) {
      veBuoc(item, S.tienDo[sid]);
      // Xong / lỗi / chờ duyệt = lịch sử chạy vừa có dòng mới và mốc "chạy gần nhất" vừa đổi,
      // nên danh sách bên trái phải xếp lại. Không làm thì quy trình vừa chạy vẫn nằm cuối.
      if (ev.type === "done" || ev.type === "error" || ev.type === "wait_user") { taiLichSu(item); taiDanhSach().then(veTrai); }
    }
  }

  // Lượt của một phiên vừa KẾT THÚC (app.js gọi ở khung turn_done). Đây là lưới an toàn cuối
  // cùng cho tiến độ: server bắn `stopped` khi người dùng bấm Dừng, nhưng lượt còn có thể chết
  // theo những đường không kịp phát sự kiện nào (engine bị giết, WebSocket rớt giữa chừng, tiến
  // trình máy chủ khởi động lại). Lượt xong rồi mà tiến độ vẫn "dang" thì chắc chắn nó sẽ không
  // bao giờ nhúc nhích nữa - đóng nó lại ở đây, đừng để icon quay vĩnh viễn.
  function onTurnDone(sid) {
    // Vừa xong một lượt chat với trợ lý: giờ nhắn gần nhất trên thẻ của trợ lý đó đổi ngay, không chờ tải lại danh sách.
    if (sid && S.loai === "agent" && S.sessionCuaPhien[sid]) {
      var ag = S.agents.filter(function (a) { return a.slug === S.sessionCuaPhien[sid]; })[0];
      if (ag) {
        ag.last_chat_at = Date.now() / 1000;
        // 0.205.0: the partner just written to moves to the top.
        S.agents = sapXep(S.agents, "last_chat_at");
        if (active) veDanhSach();
        if (ag.system) docLaiTenCore(ag);   // a new name saved in chat shows at once
      }
    }
    // A finished turn can leave a dot on a chat that is not on screen (2026-11-27: on any partner or workflow).
    if (sid) henUnread();
    if (!sid || !S.tienDo[sid] || S.tienDo[sid].trang_thai !== "dang") return;
    apDung(S.tienDo[sid], { type: "stopped" });
    if (S.loai === "workflow") veDanhSach();
    var item = dangChon();
    var cur = window.JavisSessions ? window.JavisSessions.current() : null;
    if (item && S.loai === "workflow" && cur === sid) veBuoc(item, S.tienDo[sid]);
  }

  // ---------- tạo mới ----------
  // `loai` chỉ rõ tạo TRỢ LÝ hay QUY TRÌNH: màn khởi đầu bày cả hai nút nên nút được bấm mới
  // là thứ quyết định, không phải tab đang đứng. Bỏ trống thì theo tab (nút Tạo mới cột trái).
  function taoMoi(loai) {
    if (!window.JavisStudio) return;
    loai = loai === "agent" || loai === "workflow" ? loai : S.loai;
    var sau = async function (saved) {
      await taiDanhSach(); if (!active) return;
      // Tạo XONG thì chuyển hẳn sang tab của thứ vừa tạo. Bấm "Tạo quy trình" từ màn khởi đầu
      // trong khi tab đang là Trợ lý mà không chuyển thì lưu xong lại nhìn vào một danh sách
      // rỗng khác, tưởng quy trình vừa tạo bốc hơi.
      if (saved && saved.slug) { S.loai = loai; S.nhom = ""; S.chon[loai] = saved.slug; }
      if (S.loai !== loai) return;
      luuChon(); veTrai();
      if (await chonMacDinh()) { thuGonCaiDat(); var o = document.getElementById("chatInput"); if (o) o.focus(); }
    };
    // Không truyền `host`: tạo mới vẫn mở modal của Studio (cột phải đang là form của mục
    // đang chọn, vẽ đè lên đó thì người dùng tưởng mình đang sửa mục cũ).
    if (loai === "agent") window.JavisStudio.editAgent(null, { onSaved: sau, member: memberForm() });
    else window.JavisStudio.editWorkflow(null, { onSaved: sau });
  }

  // Rời trang: trả ô nhập về lời mời chung. veGiua() đổi placeholder thành "Nhắn cho <trợ lý>",
  // mà ô nhập là node MƯỢN của app - không trả lại thì sang trang Trò chuyện nó vẫn mời người
  // dùng nhắn cho một cộng sự không còn ở đâu trên màn hình. console.js gọi hàm này trong
  // _pageLeave, ngay trước khi trả node chat về HUD.
  // console.js cũng trả cây trong _returnChatNodes, nhưng trả ở đây nữa là đúng chỗ: tab Thư
  // mục là của trang NÀY mượn, nên trang này tự dọn lấy chứ không phó thác cho người gọi.
  // Hàm trả kiểm _vaultSlot trước nên gọi hai lần vẫn vô hại.
  function roi() {
    active = false; opening++; chatReady(true); anTheMini();
    dongMenu(); traCayThuMuc(); traKhungChat();
    // Tab Công việc: gỡ trình nghe sự kiện, nhịp hỏi và hẹn tải lại của lần gắn đang sống.
    if (_congViec) { _congViec.destroy(); _congViec = null; }
    // XOÁ câu đang tìm. S.q sống ở mức module còn ô nhập chết theo DOM của trang, nên giữ lại
    // là lần sau quay vào danh sách đã bị lọc mà ô tìm thì rỗng và đang thu: người dùng thấy
    // cộng sự của mình biến mất, không có gì trên màn hình nói vì sao.
    S.q = "";
    var inp = document.getElementById("chatInput");
    if (inp) inp.placeholder = t("bar.input_ph");
  }

  // 2026-11-27: how an assistant's memory reaches its prompt (server/agent_recall.py), drawn in its Learned tab
  // (sessions-ui.js). Here, in the lazy partners group, to keep the start-up code small. Nothing for a small memory,
  // one line when it is searched as needed, a warning line when the always-loaded rules no longer fit.
  window.JavisMemStrip = function (m) {
    if (!m || (m.mode !== "recall" && m.mode !== "docs")) return "";
    var JI = window.JavisInfo;
    var nf = function (x) { return Number(x || 0).toLocaleString(); };
    var line = m.mode === "recall"
      ? t("ags.mem_recall", { kb: nf(Math.round((m.chars || 0) / 102.4) / 10), n: nf(m.passages) })
      : t("ags.mem_docs", { n: nf(m.passages) });
    return '<div class="pd-mem">' +
      '<div class="pd-mem-row">' + ic("search") + '<span class="pd-mem-txt">' + esc(line) + "</span>" +
        (JI ? JI.btn(t("info.more")) : "") + "</div>" +
      (JI ? JI.body(esc(t("ags.mem_info", { core: nf(m.core_max), e: nf(m.enriched), n: nf(m.passages),
                                           u: nf(m.used) }))) : "") +
      (m.overflow > 0 ? '<div class="pd-mem-row pd-mem-warn">' + ic("triangle-alert") + "<span>" +
        esc(t("ags.mem_overflow", { x: nf(m.overflow) })) + "</span></div>" : "") +
      "</div>";
  };

  window.JavisWorkspace = { gioNgan: gioNgan,
    // The partner whose chat is open here (2026-11-24): the pin bar above the chat names its answers after it.
    currentName: function () { var x = active ? dangChon() : null; return x ? String(x.name || x.slug || "") : ""; },
    render: render, roi: roi, openCommand: openCommand, openTab: openTab, onTurnDone: onTurnDone, canSend: function () { return !active || ready; }, dungKhiChuaCoTuDien: function () { return dungKhiChuaCoTuDien; }, onChatState: onChatState, chayQuyTrinh: chayQuyTrinh, onWfEvent: onWfEvent, sapXep: sapXep, loc: loc, tienDoMoi: tienDoMoi, apDung: apDung, phanTram: phanTram,
    dangChay: dangChay, tabPhai: chonTabPhai, gomNhom: gomNhom, nhomHtml: nhomHtml, chonNhom: chonNhom, state: function () { return S; },
    tagsCua: tagsCua, tagCap: tagCap, laKhoa: laKhoa, demTag: demTag, coTag: coTag, khoaTag: khoaTag,
    dongChonTag: dongChonTag, TAG_NONE: TAG_NONE, TAG_AUTO: TAG_AUTO, laLocGia: laLocGia, autoBat: autoBat, autoBlocked: autoBlocked,
    resonanceMap: resonanceMap, afterToggle: afterToggle, takeResonance: takeResonance, loadResonance: loadResonance, setAuto: doiAuto, tinHtml: tinHtml, soTinHtml: soTinHtml, tatDen: tatDen };
  // Sidebar lịch sử mở phiên trực tiếp qua JavisSessions.open, ngoài đường moPhien ở trên.
  // Ghi lại sau khi nó mở xong để lần dựng trang sau vẫn ở đúng cuộc đã chọn.
  window.addEventListener("javis:sessions-changed", function () {
    if (active && ready && window.JavisSessions) luuViTri(window.JavisSessions.current());
  });
  // T0 nhóm chat team: trạng thái Cộng hưởng vừa đổi (tab này, tab khác qua gói WS resonance_agents, hay trang Cài
  // đặt): đọc lại trạng thái THẬT của host rồi vẽ lại danh sách. Không giữ trạng thái người dùng vừa bấm.
  // 0.454.0: the tag order changed: the list and its tag bar follow.
  window.addEventListener("javis:order-changed", function () { if (active && ready) veDanhSach(); });
  window.addEventListener("javis:resonance-agents-changed", function () {
    if (!active) return;
    loadResonance().then(function (ok) { if (ok && active && S.loai === "agent") { drawAutoState(); veAuto(dangChon()); } });
    henDemViec();
  });
  // Huy hiệu việc trên thẻ trợ lý theo cùng các sự kiện với tab Công việc (gộp nhịp 800ms).
  // Performance (2026-11-05): a plain chat switch (reason "open") adds no message and no job, so it does not recount.
  function laDoiPhien(e) { return !!(e && e.detail && e.detail.reason === "open"); }
  ["javis:team-event", "javis:sessions-changed", "javis:agent-jobs-changed"].forEach(function (ev) {
    window.addEventListener(ev, function (e) { if (!laDoiPhien(e)) henDemViec(); });
  });
  // 2026-12-02: a chat turn starting or ending changes who wears the blue ring and sits in the "Running" block (the
  // server counts live chat turns as `chatting`). The event also fires on every step of a turn, so only a change in the
  // set of running chats recounts. When one ends, a second read a little later catches a turn the server was still
  // closing at the first one.
  var _runningKey = "";
  window.addEventListener("javis:chat-turn", function () {
    var R = window.JavisRunning, k = R ? Array.from(R).sort().join(",") : "";
    if (k === _runningKey) return;
    var ended = k.split(",").filter(Boolean).length < _runningKey.split(",").filter(Boolean).length;
    _runningKey = k;
    henDemViec();
    if (ended) setTimeout(henDemViec, 3000);
  });
  // 0.205.0: a message landed somewhere, or another tab read or muted a partner: read the unread counts again.
  // 2026-11-27: a chat read (here or in another tab), marked unread, or an answer saved anywhere moves them too. A plain
  // chat switch still does not: the chat it opens, if unread, is marked read and its `session_read` recounts.
  ["javis:sessions-changed", "javis:agent-read", "javis:session-read", "javis:chat-activity"].forEach(function (ev) {
    window.addEventListener(ev, function (e) { if (!laDoiPhien(e)) henUnread(); });
  });
  if (typeof document !== "undefined" && document.addEventListener) document.addEventListener("visibilitychange", function () {
    if (!document.hidden && active) henUnread();
  });
})();
