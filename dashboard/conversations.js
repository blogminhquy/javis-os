/* Trang Hội thoại - MỘT trang cho hộp thư khách, kênh và nhân viên AI (Chatbot V2, 0.61.0).
 *
 * Hai tab, cùng một chỗ trên thanh bên (từ 0.65.9; trước đó là ba tab Hộp thư | Kênh | Chatbot, và người dùng phải nhảy qua lại
 * giữa "thêm kênh" và "tạo bot"):
 *   - Hộp thư:  mọi tin khách từ mọi kênh (`/conversations`), đọc lại, tiếp quản, và từ 0.61.0
 *               TRẢ LỜI KHÁCH NGAY TỪ ĐÂY khi kênh có năng lực đó (`/conversations/{id}/reply`).
 *   - Bot:      nhân viên AI (chatbots.js dựng vào ô phía trên) và, ngay dưới, mục "Kênh chưa có bot": mọi tài khoản kênh chưa
 *               bot nào trực, MỘT khuôn thẻ bất kể kênh (`/channels/accounts`): bot Telegram, bot Zalo, Zalo cá nhân, và kênh
 *               thêm sau này. Kênh ĐÃ có bot hiện thành chip trên thẻ bot (bấm chip để sửa/xoá kênh đó).
 *               Từ 0.62.4 mục này LỌC THEO BRAIN đang mở: tài khoản bot thuộc về một brain, nên đứng ở brain nào chỉ thấy tài
 *               khoản của brain đó (cộng tài khoản chưa gán chủ, cộng Zalo cá nhân vì nó là kết nối toàn cục). Công tắc "mọi
 *               brain" để tìm lại một tài khoản đã gán nhầm chỗ, kể cả tài khoản đang do bot của brain khác trực.
 *
 * Luật sống còn của file này: KHÔNG đoán gì theo id kênh. Logo, nhãn, năng lực đều do server
 * trả trong danh sách kênh (`channels`); thêm kênh ở server là trang này vẽ được ngay.
 *
 * Trang này KHÔNG phải cái chuông (notifications.js / JavisInbox): chuông là hòm thư của CHỦ
 * (kết quả việc nền), còn đây là hội thoại giữa KHÁCH và cửa hàng. Tiền tố riêng: .ht-*, ht.*,
 * window.JavisConversations. Ghi chú: KHÔNG dùng ký tự em dash. */
(function () {
  "use strict";
  // Key boxes: masked text, not type=password (style.css [data-secret]).
  var SECRET = 'type="text" data-secret autocomplete="off" autocapitalize="off" spellcheck="false"';

  // Brain đang mở. Cùng cách chatbots.js lấy, để hai tab của cùng một trang không lệch nhau.
  function brain() { try { return (window.currentBrainPath && window.currentBrainPath()) || "brain"; } catch (e) { return "brain"; } }

  // Danh sách brain, đọc từ CHÍNH ô chọn brain của app (#graphSource). Không gọi /brains
  // riêng: `currentBrainPath()` sinh khoá từ ô đó, nên lấy chỗ khác là hai không gian khoá
  // khác nhau và tài khoản rơi vào một brain không ai mở được.
  function dsBrain() {
    var src = document.getElementById("graphSource");
    var ds = [];
    if (!src) return ds;
    [].forEach.call(src.options, function (o) {
      var v = o.value.indexOf("path:") === 0 ? o.value.slice(5) : "brain";
      // `data-brain-name` là TÊN THƯ MỤC sạch (brains-ui.js gắn). Nhãn hiển thị của ô chọn có
      // đuôi đếm note (" · 19"), lấy nguyên là ra "brain Shop Giay · 19" trên thẻ tài khoản.
      var ten = (o.dataset && (o.dataset.brainLabel || o.dataset.brainName)) || (o.textContent || "").trim().replace(/\s*·\s*\d+\+?$/, "");
      if (!ds.some(function (x) { return x.v === v; })) ds.push({ v: v, ten: ten || v });
    });
    return ds;
  }

  // Khoá brain -> TÊN đọc được. Khoá thật là "brain" (brain mặc định cũ) hoặc một đường dẫn
  // tuyệt đối; dán nguyên nó lên thẻ thì ra "brain brain" hoặc một dòng path dài ngoẵng.
  // Không tra được tên (brain đã xoá) thì lấy đoạn cuối đường dẫn, cùng lắm là khoá thô.
  function tenBrain(v) {
    if (!v) return "";
    var hit = dsBrain().filter(function (x) { return x.v === v; })[0];
    if (hit) return hit.ten;
    var m = String(v).replace(/[\\/]+$/, "").split(/[\\/]/);
    return m[m.length - 1] || String(v);
  }

  var NHIP = 5000;          // local beat: reloads only when an event is waiting, or as the safety refresh below
  // Live inbox (owner, 2026-11-30: "only load when something happens"): the list and the open chat reload when the server
  // says a chat changed (`conversations_changed`, server/inbox_live.py). The beat keeps a slow safety refresh for what
  // changes with time alone (a hand-over that runs out), and polls as before while the socket is down.
  var SAFETY_MS = 60000;    // safety refresh while the socket is up
  var EVENT_GAP_MS = 1500;  // events closer than this are merged into one reload
  var STUCK_MS = 30000;     // a reload still running after this no longer holds the next one back
  var TRANG = 40;           // số hội thoại một trang (0.65.11: cuộn xuống cuối thì tải trang kế, trước đó cố định 60 và không tải thêm được)
  var MAX_DONG_NHIP = 200;  // nhịp 5 giây làm mới tối đa chừng này dòng đầu; phần đã tải sâu hơn giữ nguyên
  var TIN_TRANG = 40;       // số tin một lần tải (mở hội thoại lấy 40 tin MỚI NHẤT, kéo lên thì lấy thêm 40 tin cũ hơn)
  // Chatbot v5 (2026-10-28): Hội thoại · Bot · Kênh · Thống kê. "kenh" is a tab again (the nicks and Pages, their bot,
  // A.I. per chat); the old id "chatbot" still leads to the Bot tab (console.js, notices and old bookmarks use it).
  var TABS = ["inbox", "bot", "kenh", "thongke"];
  var TAB_CU = { chatbot: "bot" };
  function chuanTab(id) { return TAB_CU[id] || id; }
  var _host = null, _timer = null, _tab = "inbox";
  // ---- phone Back (issue 2445) BEGIN
  // On a one-column screen an open chat (and the Channels tab's right side) replaces the list. With no history entry
  // behind it, the system Back gesture left the whole app instead of going back to the list. Each such layer pushes one
  // entry while it opens on a phone; Back (popstate) closes the layers whose entry went; closing on screen (the arrow,
  // a delete) takes its entry back, so no dead step is left. Same idea as the picture viewer (chat-render.js) and the
  // file editor (file-editor.js), whose entries always sit on top of these.
  // `{jvi: n}` numbers our entries from the bottom, so a popstate tells how many of our layers are still below the
  // current entry. A state with no `jvi` (the picture viewer's, the editor's) means a full-screen layer above ours went
  // back to its own entry and ours is untouched. A layer that can no longer close anything visible (its page or tab
  // was left) passes the Back on, so the press behaves as if that entry had never been there.
  function backSteps(win) {
    var lop = [];       // our entries, bottom first: {id, i, dong}; `dong()` closes the layer, true if it closed something
    var skipPops = 0;      // popstate events our own history.go() is about to cause
    var hist = function () { return win && win.history; };
    function so(s) { return (s && s.jvi) || 0; }
    function oneColumn() { try { return win.matchMedia("(max-width: 900px)").matches; } catch (e) { return false; } }
    function co(id) { return lop.some(function (l) { return l.id === id; }); }
    function mo(id, dong) {
      if (co(id) || !oneColumn()) return false;
      var i;
      try {
        i = Math.max(so(hist().state), lop.length ? lop[lop.length - 1].i : 0) + 1;
        hist().pushState({ jvi: i }, "");
      } catch (e) { return false; }
      lop.push({ id: id, i: i, dong: dong });
      return true;
    }
    // Closed on screen: take back this layer's entry and every entry of ours above it.
    function dong(id) {
      var k = 0;
      while (k < lop.length && lop[k].id !== id) k++;
      if (k >= lop.length) return;
      var n = lop.length - k;
      lop.length = k;
      skipPops++;
      try { hist().go(-n); } catch (e) { skipPops--; }
    }
    if (win && win.addEventListener) win.addEventListener("popstate", function (e) {
      if (skipPops) { skipPops--; return; }
      var s = e.state;
      if (s && typeof s === "object" && !s.jvi) return;
      var cur = so(s), bo = 0, hien = false;
      while (lop.length && lop[lop.length - 1].i > cur) {
        var l = lop.pop();
        bo++;
        try { if (l.dong()) hien = true; } catch (x) { /* one layer failing must not keep the rest open */ }
      }
      if (bo && !hien) { try { hist().back(); } catch (x) { /* nothing below */ } }
    });
    return { mo: mo, dong: dong, co: co, oneColumn: oneColumn };
  }
  // ---- phone Back (issue 2445) END
  var _back = backSteps(window);
  // The open chat is on screen: this page is showing, on the Conversations tab, with a chat open.
  function threadShown() { return !!(_host && document.body.contains(_host) && _host.querySelector(".ht-wrap.thread-on")); }
  function pushThreadStep() {
    _back.mo("thread", function () { if (!threadShown() || !_chon) return false; dongThread(); return true; });
  }
  var _items = [], _stats = {}, _dauVet = "";
  var _kenhLoc = "", _botLoc = "", _q = "";
  var _files = {};                      // conversation id -> images or files picked with + and not sent yet (2026-11-24)
  var MAX_FILE = 25 * 1024 * 1024;      // the server's limit (routes/conversations.py MAX_SENT_FILE)
  // Comment threads (2026-11-30, owner: one thread per top-level comment, a Reply on each comment, and "Message
  // privately" opening the private chat with that person). `_privFor`: the comment whose private first message is being
  // typed ({conv, mid, cid, name, text}); `_cmtReply`: the comment a public answer goes under (same shape). One at a time.
  var _privFor = null;
  var _cmtReply = null;
  // The words typed in a box that is not showing, by box ("<chat id>:pub", "<chat id>:priv:<comment id>"), for the visit.
  var _boxText = {};
  function boxKeyOf(c) { var p = privOn(c); return (c && c.id) + (p ? ":priv:" + p.cid : ":pub"); }
  // Words that went out leave their box wherever it is now: kept aside (the owner left while it was sending) or showing
  // again. Only when the box still holds exactly what was sent: words the owner added meanwhile stay.
  function clearSent(key, sent) {
    var w = String(sent || "").trim();
    if (!key || !w) return;
    if (String(_boxText[key] || "").trim() === w) delete _boxText[key];
    var cur = _host && _host.querySelector(".ht-thread .ib-cin textarea");
    if (cur && cur.getAttribute("data-box") === key && cur.value.trim() === w) cur.value = "";
  }
  // The box about to be replaced by a loading line (another chat, back to the list) keeps its words for its return.
  function stashBox() {
    var ta = _host && _host.querySelector(".ht-thread .ib-cin textarea");
    var k = ta && ta.getAttribute("data-box");
    if (k && ta.value) _boxText[k] = ta.value;
  }
  // The mic of the reply box (owner, 2026-11-05: "thêm nút chép lời để nói bằng giọng nói rồi chép lại, khỏi phải gõ").
  // dictate.js does the listening; the state lives here because the 5-second redraw rebuilds the box.
  var _dict = null, _dictState = "idle", _dictBase = "", _dictHeard = "", _dictConv = 0, _dictSend = false;
  var _statusLoc = "", _typeLoc = "";   // bộ lọc (0.65.3), lưu ở trình duyệt qua JavisConvFilters
  // The quick row (owner, 2026-11-24): messages or comment threads ("" = both), chats with a phone number only, and the
  // server's numbers for them (quick_counts), null before the first answer.
  var _kind = "", _phone = "", _quick = null;
  // Chatbot v5 (2026-10-28, docs/dev/2026-10-chatbot-v5-spec.md): who is handling the chat (the quick filters), the ticked
  // channel accounts (the channel picker) and tags any/none (the Filter menu). Saved with the rest by JavisConvFilters.
  var _who = "you", _accs = [], _tagsAny = [], _tagsNone = [], _whoCounts = null;
  var _when = null, _lastBy = "", _pinned = "";   // when the last message came, who wrote it, pinned only (Filter menu)
  var _network = "";                              // one social network (#1633, Filter menu)
  var _pick = false, _pickQ = "", _fm = false, _fmCat = "time";   // channel picker / Filter menu open, picker search, menu category
  var _wm = false;          // the "who" dropdown of the list is open
  // Info panel: closed until the owner opens it (owner, 2026-10-29: the chat gets the room), and remembered in this browser.
  var INFO_KEY = "javis_ib_info";
  var _info = (function () { try { return localStorage.getItem(INFO_KEY) === "1"; } catch (e) { return false; } })();
  // The right panel's tab (owner, 2026-11-30): "info" (the customer and the A.I. settings) or "agent" ("Bàn với Agent":
  // talk to the agent behind the chat's bot about this customer, inbox-agent-chat.js). Kept for the visit only.
  var _infoTab = "info";
  var _msheet = false;      // the phone's "who replies" sheet is open
  var _aiBusy = "";         // "ask" | "redo" | "send" | "now" while the A.I. writes or a draft goes out
  // While the A.I. writes ("ask" / "redo"): the stage the server last reported, when it started, the order it got, and
  // the one-second ticker that keeps the seconds and the stage line moving without redrawing the thread.
  var _aiWork = null;       // {stage, start, order, conv}
  var _aiTick = null;
  var _draftEdit = null;    // {ts, text}: the owner's edits to the waiting draft, kept across the 5-second redraws
  var _draftLearn = null;   // {ts, on}: the owner's "Bot học câu này" tick on the waiting draft, kept the same way
  var _noteEdit = null;     // {id, text}: the note being typed in the Info panel, same reason
  var _ctEdit = null;       // {id, f: "phone" | "email", text, busy}: the phone or email being edited in the Info panel
  var _toastT = null;
  var _tags = [];           // the owner's inbox tags [{id, name, color, count}], from the list endpoint
  var _oneTag = [];         // channel accounts whose chats carry one tag: Zalo accounts whose labels follow the tags
  function oneTagNote(c) { return c && _oneTag.indexOf(c.channel_account_id) >= 0 ? window.t("ht.tag_one_zalo") : ""; }
  var _tagPop = false, _tagEdit = 0, _tagNewColor = "green", _tagErr = "";   // thread tag picker: open, tag being edited, new tag colour, last error
  var _facets = null, _botList = [];    // số đếm cho dropdown và các bot có hội thoại (server cấp, toàn hòm thư)
  var _chon = null;         // id hội thoại đang mở
  var _msgs = [], _conv = null, _dauVetTin = "", _silence = null;   // _silence: vì sao bot im ở tin khách cuối
  var _running = false;     // bot của cuộc chat đang mở có đang chạy không (server cấp)
  // Pinned messages of the open chat (2026-11-24, pin-bar.js): the list from the server (first = the bar's), whether
  // the whole list is open, whose "..." menu is open, and the fingerprint of what the bar last drew.
  var _pins = [], _pinsOpen = false, _pinMenu = "", _pinSig = null;
  var _soTrang = 1, _conDS = false, _dangTaiDS = false;   // phân trang danh sách: số trang đã tải, còn trang sau không
  var _conCu = false, _dangTaiCu = false, _vetMeta = "";   // khung tin: còn tin cũ không, đang tải tin cũ, chữ ký phần đầu khung
  var _actNote = null;      // {text, err}: dòng nói kết quả của lần bấm gần nhất, sống qua các lần vẽ lại khung
  // Chats opened before, so going back to one shows it at once and only asks for what came after (owner, 2026-11-04:
  // "ấn sang nó không phản hồi ngay"). id -> {conv, msgs, conCu, silence, running}, newest last in _cacheThu.
  var _cacheTin = {}, _cacheThu = [];
  var _rowIds = null, _rowHtml = [], _rowFoot = "";   // the list as last drawn: row ids, each row's HTML, the footer
  var CACHE_CHAT = 30, CACHE_TIN = 60;
  var _kenhDS = [];         // các LOẠI kênh (server: id, nhan, logo, kind, nang_luc...)
  var _tk = [];             // mọi tài khoản kênh, một khuôn
  var _dauVetTK = "";
  var _tkMoiBrain = false;  // mục Kênh chưa có bot: đang xem của MỌI brain thay vì brain đang mở
  var _cho = null;          // bộ lọc / tab chờ áp khi trang mở từ nơi khác (nút trên thẻ bot)
  var _dangGui = false;

  // Options pass through ({cls: "ic-spin"}): before 2026-11-18 they were dropped, so every "loader" here stood still.
  var ic = function (n, o) { return window.ic ? window.ic(n, o) : ""; };
  var spin = function () { return ic("loader", { cls: "ic-spin" }); };
  var LOC = function () { return (window.JavisI18n && JavisI18n.locale()) || "vi-VN"; };

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function el(html) { var d = document.createElement("div"); d.innerHTML = html.trim(); return d.firstChild; }
  // (i) button (info-tip.js, 0.214.0): explanations sit behind it; without the helper (Node tests) they draw open.
  function infoBtn() { var J = typeof window !== "undefined" && window.JavisInfo; return J ? J.btn(window.t("info.more")) : ""; }
  function infoBody(html) {
    var J = typeof window !== "undefined" && window.JavisInfo;
    return J ? J.body(html) : '<div class="info-body">' + html + "</div>";
  }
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
  // One Intl formatter per locale and shape, made once: toLocaleString(loc, opts) builds a new one on every call, and the
  // list plus the open chat call this a hundred times per redraw (the top cost when switching chats, 2026-11-04).
  var _fmtGio = {};
  function fmtGio(cungNgay) {
    var k = LOC() + (cungNgay ? "|t" : "|d");
    return _fmtGio[k] || (_fmtGio[k] = new Intl.DateTimeFormat(LOC(), cungNgay ? { hour: "2-digit", minute: "2-digit" }
      : { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }));
  }
  function gio(ts) {
    if (!ts) return "";
    try {
      var d = new Date(ts * 1000), nay = new Date();
      var cungNgay = d.getDate() === nay.getDate() && d.getMonth() === nay.getMonth() && d.getFullYear() === nay.getFullYear();
      return fmtGio(cungNgay).format(d);
    } catch (e) { return ""; }
  }

  // ---------------------------------------------------------------- kênh: chỉ đọc từ server
  function kenhCua(id) {
    for (var i = 0; i < _kenhDS.length; i++) if (_kenhDS[i].id === id) return _kenhDS[i];
    return { id: id || "", nhan: id || "", logo: "", kind: "", nang_luc: {} };
  }
  function nhanKenh(id) { return kenhCua(id).nhan || id || ""; }
  function logoKenh(id, size) {
    var k = kenhCua(id);
    return (window.Icons && Icons.kenh && k.logo) ? Icons.kenh(k.logo, { size: size || "13px" }) : "";
  }
  function chipKenh(id) {
    return '<span class="ht-chip">' + logoKenh(id) + " " + esc(nhanKenh(id)) + "</span>";
  }
  // A Facebook Page comment thread (0.446.0): conversation id "cmt:<comment id>" on the Messenger channel. It gets its
  // own badge (a square comment box, not the round Messenger bubble) so a public comment never reads as a private chat.
  // Instagram through the same Page (0.447.0): "ig:<user>" is a direct message, "igc:<comment id>" a comment thread.
  // Threads (0.448.0): every Threads chat is a public reply thread ("thc"); it has no private messages.
  // A Store pack channel's comment thread (2026-12-15, Pancake): the server marks it `is_comment` ("pkc"), since only
  // the pack knows its chat ids. It is drawn with the generic comment box and named after the network it came from.
  function chatKind(c) {
    if (c && c.channel === "threads") return "thc";
    if (!c || c.channel !== "messenger") return c && c.is_comment ? "pkc" : "";
    var x = String(c.external_chat_id || "");
    return x.indexOf("cmt:") === 0 ? "fbc" : x.indexOf("igc:") === 0 ? "igc" : x.indexOf("ig:") === 0 ? "ig" : "";
  }
  function isComment(c) { var k = chatKind(c); return k === "fbc" || k === "igc" || k === "thc" || k === "pkc"; }
  // The post a comment thread sits under (2026-11-24, as Pancake shows it): a card under the head with the post's
  // picture and first words, opening the post on Facebook or Instagram. The server keeps it in `metadata.post`.
  function postCardHtml(c) {
    var p = isComment(c) && c.metadata && c.metadata.post;
    if (!p) return adCardHtml(c);
    if (!(p.url || p.text || p.image)) return "";
    var url = /^https:\/\//.test(String(p.url || "")) ? String(p.url) : "";
    var img = /^https:\/\//.test(String(p.image || "")) ? String(p.image) : "";
    var inner =
      '<span class="ib-post-img">' + ic("file-text") + (img ? '<img src="' + esc(img) + '" alt="" loading="lazy" referrerpolicy="no-referrer">' : "") + '</span>' +
      '<span class="ib-post-t"><small>' + esc(window.t("ht.post_under")) + '</small>' +
        '<span class="ib-post-x">' + esc(p.text || window.t("ht.post_open")) + '</span></span>' +
      (url ? '<span class="ib-post-go">' + ic("external-link") + '</span>' : "");
    return url
      ? '<a class="ib-post" href="' + esc(url) + '" target="_blank" rel="noopener noreferrer" title="' + esc(window.t("ht.post_open")) + '">' + inner + '</a>'
      : '<div class="ib-post">' + inner + '</div>';
  }
  // The ad a customer tapped to open a Messenger chat (2026-11-29, as Pancake shows it): the ad's picture and the words
  // of its post, so the owner sees what they are asking about. The card opens the post on Facebook; the comment button
  // lists the comment threads under that same post here in the inbox. The server keeps it in `metadata.ad`.
  function adCardHtml(c) {
    var a = !isComment(c) && c.metadata && c.metadata.ad;
    if (!a || !(a.url || a.text || a.image || a.title)) return "";
    var url = /^https:\/\//.test(String(a.url || "")) ? String(a.url) : "";
    var img = /^https:\/\//.test(String(a.image || "")) ? String(a.image) : "";
    var postId = /^\d+_\d+$/.test(String(a.id || "")) ? String(a.id) : "";
    var label = window.t("ht.ad_from") + (a.title ? " · " + a.title : "");
    var main =
      '<span class="ib-post-img">' + ic("image") + (img ? '<img src="' + esc(img) + '" alt="" loading="lazy" referrerpolicy="no-referrer">' : "") + '</span>' +
      '<span class="ib-post-t"><small>' + esc(label) + '</small>' +
        '<span class="ib-post-x">' + esc(a.text || a.title || window.t("ht.ad_open")) + '</span></span>';
    return '<div class="ib-post ib-ad">' +
      (url ? '<a class="ib-post-a" href="' + esc(url) + '" target="_blank" rel="noopener noreferrer" title="' + esc(window.t("ht.ad_open")) + '">' + main + '</a>'
           : '<span class="ib-post-a">' + main + '</span>') +
      (postId ? '<button type="button" class="ib-post-go ib-ad-cmt" data-post="' + esc(postId) + '" aria-label="' + esc(window.t("ht.ad_comments")) +
        '" title="' + esc(window.t("ht.ad_comments")) + '">' + ic("message-circle") + '</button>' : "") +
      (url ? '<a class="ib-post-go" href="' + esc(url) + '" target="_blank" rel="noopener noreferrer" aria-label="' + esc(window.t("ht.ad_open")) +
        '" title="' + esc(window.t("ht.ad_open")) + '">' + ic("external-link") + '</a>' : "") +
    '</div>';
  }
  // The ad card's comment button: the inbox lists the comment threads (and the other chats opened from that ad) under the
  // post, by its id in the search box, which the owner clears to go back.
  function showAdComments(postId) {
    _q = postId; _kind = "comment";
    var s = _host && _host.querySelector(".ht-search");
    if (s) s.value = _q;
    if (_back.oneColumn()) dongThread();     // one column (900px, the CSS breakpoint): the list must show
    onFilterChange();
  }
  // Only a private direct-message chat has one customer, so only it has a customer profile. The server says which
  // (`profile_chat`, see conversations.is_profile_chat): a group and a comment thread do not.
  function hasProfile(c) { return !!(c && c.profile_chat); }
  // Only Facebook and Instagram comments can be answered privately (Meta's Private Replies); Threads cannot.
  function canPrivate(c) { var k = chatKind(c); return k === "fbc" || k === "igc"; }
  // #1633: the social network a chat came from (server `conversations.chat_network`), so a channel reaching several
  // (Messenger: Facebook and Instagram; a Store pack bridging TikTok, LinkedIn...) shows the right logo per chat. A row
  // without one (an older server, a stand-in object) falls back to Messenger's "ig:" / "igc:" chat ids.
  var HOME_NETWORK = { messenger: "facebook" };   // a channel's own network: its chats keep the channel's logo
  function networkOf(c) {
    var n = String((c && c.network) || "").toLowerCase();
    if (/^[a-z][a-z0-9_]{0,29}$/.test(n)) return n;
    var k = chatKind(c);
    return k === "ig" || k === "igc" ? "instagram" : "";
  }
  function homeNetwork(ch) { return HOME_NETWORK[ch] || kenhCua(ch).logo || ch || ""; }
  // The network to show instead of the channel: set, not the channel's own, and one with a logo.
  function shownNetwork(c) {
    var n = networkOf(c);
    return n && n !== homeNetwork(c && c.channel) && window.Icons && Icons.kenh && Icons.kenh(n) ? n : "";
  }
  function networkName(n) {
    return (window.Icons && Icons.kenhNhan && Icons.kenhNhan(n)) || (n ? n.charAt(0).toUpperCase() + n.slice(1) : "");
  }
  function isInstagram(c) { return networkOf(c) === "instagram"; }
  function commentLogo(size, c) {
    var k = chatKind(c);
    return (window.Icons && Icons.kenh) ? Icons.kenh(k === "igc" ? "igcomment" : k === "thc" ? "thcomment" : "fbcomment",
      { size: size || "13px" }) : "";
  }
  // The badge on the avatar: a comment box for a comment thread, the Instagram mark for an Instagram message.
  function badgeOf(c, size) {
    if (isComment(c)) return commentLogo(size, c);
    var n = shownNetwork(c);
    return n ? Icons.kenh(n, { size: size }) : logoKenh(c.channel, size);
  }
  function chipOf(c) {
    var k = chatKind(c);
    if (k === "fbc" || k === "igc" || k === "thc") return '<span class="ht-chip">' + commentLogo("13px", c) + " " +
      esc(window.t(k === "igc" ? "ht.ig_comment" : k === "thc" ? "ht.th_comment" : "ht.fb_comment")) + "</span>";
    if (k === "pkc") {
      var pn = networkOf(c);
      return '<span class="ht-chip">' + commentLogo("13px", c) + " " +
        esc(pn ? window.t("ht.net_comment", { network: networkName(pn) }) : window.t("ht.comment")) + "</span>";
    }
    var n = shownNetwork(c);
    if (n) return '<span class="ht-chip">' + badgeOf(c, "13px") + " " + esc(networkName(n)) + "</span>";
    return chipKenh(c.channel);
  }
  function nangLuc(id, khoa) { return !!((kenhCua(id).nang_luc || {})[khoa]); }

  // ---------------------------------------------------------------- khung trang + tab
  function render(host) {
    _host = host;
    if (_cho && _cho.tab && TABS.indexOf(chuanTab(_cho.tab)) >= 0) _tab = chuanTab(_cho.tab);
    host.innerHTML =
      '<div class="cview-section ht-page">' +
        // Từ 0.65.10 đầu trang chung (tiêu đề + dòng phụ đề, cao khoảng 90px) bị ẩn cho trang này: tiêu đề nằm cùng hàng với hai tab.
        '<div class="ht-top">' +
          '<div class="ht-title">' + ic("messages-square") + ' <span>' + esc(window.t("page.conversations.label")) + '</span></div>' +
          '<div class="ht-tabs"></div>' +
        '</div>' +
        '<div class="ht-tab-body"></div>' +
      '</div>';
    veTabs();
    veTab();
    nhip();
    watchTagOutside();
  }

  function veTabs() {
    var b = _host && _host.querySelector(".ht-tabs");
    if (!b) return;
    var NHAN = { inbox: ["ib.tab_inbox", "messages-square"], bot: ["ht.tab_bot", "headset"], kenh: ["ib.tab_kenh", "plug"],
                 thongke: ["ib.tab_stats", "chart-column"] };
    b.innerHTML = TABS.map(function (t) {
      // The Conversations tab counts the chats that need you (Chatbot v5), not unread ones: unread is what the A.I. already handles.
      var canBan = t === "inbox" && _whoCounts ? (_whoCounts.you_total != null ? _whoCounts.you_total : _whoCounts.you) : 0;
      // The Channels tab counts the nicks and Pages that need something (an error, or no bot and none was declined).
      if (t === "kenh" && window.JavisInboxChannels) canBan = window.JavisInboxChannels.jobs(_tk);
      var chuaDoc = canBan ? '<span class="ht-badge" title="' + esc(window.t(t === "kenh" ? "ib.kn_jobs" : "ib.who_you")) + '">' + canBan + '</span>' : "";
      // Phones show the icon only (0.397.0), so the name is also the button's tooltip and its spoken label.
      var ten = window.t(NHAN[t][0]);
      return '<button type="button" class="ht-tab' + (t === _tab ? " on" : "") + '" data-t="' + t + '"' + (t === _tab ? ' aria-current="page"' : "") +
        ' title="' + esc(ten) + '">' + ic(NHAN[t][1]) + ' <span class="ht-tab-t">' + esc(ten) + '</span>' + chuaDoc + '</button>';
    }).join("");
    b.querySelectorAll(".ht-tab").forEach(function (n) {
      n.onclick = function () { chonTab(n.dataset.t); };
    });
  }

  // `chiDatTruoc`: chỉ ghi nhớ tab để lần render tới mở đúng (console.js gọi lúc chuyển từ id
  // trang cũ "chatbots" sang trang này, trước khi trang được dựng).
  function chonTab(id, chiDatTruoc) {
    id = chuanTab(id);
    if (TABS.indexOf(id) < 0) return;
    _tab = id;
    if (chiDatTruoc && !(_host && document.body.contains(_host))) return;
    if (!_host) return;
    veTabs();
    veTab();
  }

  function veTab() {
    var body = _host && _host.querySelector(".ht-tab-body");
    if (!body) return;
    closeRowMenu(false);
    body.innerHTML = "";
    if (_tab === "bot") return renderBot(body);
    if (_tab === "kenh") return renderSub(body, window.JavisInboxChannels, "inbox-channels.js");
    if (_tab === "thongke") return renderSub(body, window.JavisInboxStats, "inbox-stats.js");
    return renderInbox(body);
  }

  function nhip() {
    if (_timer) clearInterval(_timer);
    _lastSafety = Date.now();
    _timer = setInterval(function () {
      if (!_host || !document.body.contains(_host)) { clearInterval(_timer); _timer = null; closeRowMenu(false); dropMic(); return; }
      if (document.hidden || document.querySelector(".ht-modal")) return;
      if (_tab === "inbox") {
        // Socket down: no event can come, so every beat reloads as before. Up: only the slow safety refresh.
        if (Date.now() - _lastSafety >= (socketUp() ? SAFETY_MS : NHIP)) {
          _lastSafety = Date.now();
          _owed.list = true;
          if (_chon) _owed.thread = true;
        }
        runReloads();
      } else if (_tab === "kenh") {
        taiTK(true);
      }
    }, NHIP);
  }

  // ---------------------------------------------------------------- live inbox (events from the server)
  var _owed = { list: false, thread: false };   // a reload is owed: the list, the open chat
  var _reloadTimer = null, _reloading = 0, _lastReload = 0, _lastSafety = 0;   // _reloading: when the running one began
  function socketUp() { return !!(window.JavisWsOpen && window.JavisWsOpen()); }

  function onConversationsChanged(ev) {
    if (!_host || !document.body.contains(_host)) return;
    var d = (ev && ev.detail) || {};
    var ids = (d.ids || []).map(String);
    _owed.list = true;
    if (_chon && (d.all || ids.indexOf(String(_chon)) >= 0)) _owed.thread = true;
    scheduleReload();
  }

  // One reload for a burst of events: at most one every EVENT_GAP_MS.
  function scheduleReload() {
    if (_reloadTimer) return;
    _reloadTimer = setTimeout(function () { _reloadTimer = null; runReloads(); }, Math.max(0, _lastReload + EVENT_GAP_MS - Date.now()));
  }

  // Runs the reloads that are owed. A hidden tab, an open dialog or another tab of the page keeps them owed: the beat or
  // the tab coming back runs them later. One at a time; what is owed meanwhile runs right after.
  function runReloads() {
    if ((_reloading && Date.now() - _reloading < STUCK_MS) || !_host || !document.body.contains(_host)) return;
    if (document.hidden || document.querySelector(".ht-modal") || _tab !== "inbox") return;
    var list = _owed.list, thread = _owed.thread && !!_chon;
    _owed.list = false; _owed.thread = false;
    if (!list && !thread) return;
    _reloading = _lastReload = Date.now();
    var jobs = [];
    if (list) jobs.push(tai(true));
    if (thread) jobs.push(taiTin(true));
    var mine = _reloading;
    Promise.all(jobs).catch(function () {}).then(function () {
      if (_reloading === mine) _reloading = 0;
      if (_owed.list || _owed.thread) scheduleReload();
    });
  }

  // Wired at load time, so a host without event targets (a test sandbox) must still load the module.
  if (window.addEventListener) window.addEventListener("javis:conversations-changed", onConversationsChanged);
  if (document.addEventListener) document.addEventListener("visibilitychange", function () { if (!document.hidden) runReloads(); });

  // Tab Bot: chatbots.js dựng danh sách bot (nó tự có nhịp riêng, tự dừng khi ô bị tháo). The nicks and Pages without a
  // bot, which used to sit under it, live on the Channels tab since Chatbot v5.
  function renderBot(body) {
    body.innerHTML = '<div class="ht-tab-bot"><div class="ht-bot-ds"></div></div>';
    var ds = body.querySelector(".ht-bot-ds");
    var fn = window.JavisChatbots && window.JavisChatbots.render;
    if (fn) { try { fn(ds); } catch (e) { ds.innerHTML = '<div class="ht-empty">' + esc(e.message) + '</div>'; } }
    else ds.innerHTML = '<div class="ht-empty">' + esc(window.t("cs.mod_not_ready", { ten: "chatbots.js" })) + '</div>';
  }

  // Channels and Stats tabs (inbox-channels.js, inbox-stats.js) draw themselves from this context: the helpers and
  // actions of this file, so a channel account is listed, edited or deleted one way only.
  function renderSub(body, mod, file) {
    if (!mod) { body.innerHTML = '<div class="ht-empty">' + esc(window.t("cs.mod_not_ready", { ten: file })) + '</div>'; return; }
    try { mod.render(body, subCtx()); } catch (e) { body.innerHTML = '<div class="ht-empty">' + esc(e.message) + '</div>'; }
  }

  function subCtx() {
    return {
      api: api, fd: fd, esc: esc, ic: ic, brain: brain, toast: toast, brainName: function () { return tenBrain(brain()); },
      logo: logoKenh, channel: kenhCua, channelName: nhanKenh, avatar: avatarHtml,
      accounts: function () { return _tk; },
      youByAcc: youByAcc,
      allBrains: function () { return _tkMoiBrain; },
      brainParam: brainParam,
      setAllBrains: function (on) { _tkMoiBrain = !!on; _dauVetTK = ""; return taiTK(false); },
      reloadAccounts: function () { _dauVetTK = ""; return Promise.all([taiTK(false), whoCounts()]).then(function () { veTabs(); }); },
      accountCard: function (a) { return theTK(a); },
      addAccount: function () { moThemTK(); },
      openBot: function (id) {
        chonTab("bot");
        try { document.dispatchEvent(new CustomEvent("javis:chatbot-open", { detail: { bot_id: id } })); } catch (e) { /* old browser */ }
      },
      // Open one chat on the Conversations tab, every filter put aside so it is surely in the list.
      openChat: function (id) { _cho = {}; _chon = id; _msgs = []; _conv = null; _dauVetTin = ""; _vetMeta = ""; chonTab("inbox"); },
      goWho: function (w) { _who = w || ""; saveFilters(); chonTab("inbox"); },
      backStep: _back,       // the phone Back entries (issue 2445), for the right side of the Channels tab
    };
  }

  // The "needs you" counts without drawing the list (Channels tab badges, after a change there).
  async function whoCounts() {
    try {
      var d = await api("/conversations?limit=1" + brainParam());
      if (d.who_counts) _whoCounts = d.who_counts;
    } catch (e) { /* keep the last counts */ }
  }

  // ---------------------------------------------------------------- tài khoản kênh (dùng chung)
  async function taiTK(im) {
    try {
      var d = await api("/channels/accounts?brain=" + encodeURIComponent(brain()) +
                        (_tkMoiBrain ? "&tat_ca=1" : ""));
      _tk = d.accounts || [];
      if (d.channels) _kenhDS = d.channels;
      if (window.Icons && Icons.learnChannels) Icons.learnChannels(_kenhDS);
      var vet = JSON.stringify(_tk);
      if (im && vet === _dauVetTK) return false;
      _dauVetTK = vet;
    } catch (e) {
      if (!im) throw e;
      return false;
    }
    if (_tab === "kenh" && window.JavisInboxChannels) window.JavisInboxChannels.paint();
    veTabs();
    return true;
  }

  // ---------------------------------------------------------------- HỘP THƯ (Chatbot v5 layout, 2026-10-28)
  // Wide screens: customers | chat | Info. The list head holds the channel picker (tick several nicks and Pages), the
  // search box with the two-level Filter menu, the quick "who is handling it" filters and the active filters as chips.
  // The pure HTML builders live in inbox-v5.js; the drawing and the events are here.
  function renderInbox(body) {
    var F = window.JavisConvFilters;
    if (_cho) {
      // Opened from elsewhere (a bot card, an account card): show exactly what was pointed at, whoever handles it. The
      // saved filters are put aside so they cannot hide the chat the owner wants to see.
      _botLoc = _cho.bot_id || ""; _kenhLoc = _cho.channel || "";
      _accs = _cho.account_key ? [_cho.account_key] : [];
      _who = ""; _statusLoc = ""; _typeLoc = ""; _tagsAny = []; _tagsNone = []; _q = "";
      _when = null; _lastBy = ""; _pinned = ""; _kind = ""; _phone = ""; _network = "";
      _cho = null;
      saveFilters();
    } else if (F) {
      var saved = F.load();
      _botLoc = saved.bot; _statusLoc = saved.status; _typeLoc = saved.type; _kenhLoc = saved.channel;
      _who = saved.who; _accs = saved.accs; _tagsAny = saved.tagsAny; _tagsNone = saved.tagsNone;
      _when = saved.when; _lastBy = saved.lastBy; _pinned = saved.pinned; _kind = saved.kind; _phone = saved.phone;
      _network = saved.network;
    }
    _pick = false; _fm = false; _wm = false;
    body.innerHTML =
      '<div class="ht-wrap ib-v5">' +
        '<div class="ht-body">' +
          '<div class="ht-listcol">' +
            // 0.397.0 (owner, 2026-10-29): the search with Filter inside it, then one row with two dropdowns, "who" on
            // the left and the channel picker on the right. Nothing wraps onto a second line in the narrow column.
            '<div class="ib-lhead">' +
              '<div class="ib-srow"><span class="ib-swrap">' + ic("search") +
                '<input class="ht-search" type="search" placeholder="' + esc(window.t("ib.search_ph")) + '" aria-label="' +
                esc(window.t("ib.search_ph")) + '">' +
                '<button type="button" class="ib-fbtn" aria-haspopup="dialog" aria-expanded="false" aria-label="' + esc(window.t("ib.f_aria")) +
                  '" title="' + esc(window.t("ib.f_aria")) + '">' + ic("sliders-horizontal") + '<span class="ib-fbtn-n" hidden></span></button></span></div>' +
              '<div class="ib-lrow">' +
                '<button type="button" class="ib-whobtn" aria-haspopup="menu" aria-expanded="false" aria-label="' +
                  esc(window.t("ib.quick_aria")) + '"></button>' +
                '<button type="button" class="ib-picker" aria-haspopup="dialog" aria-expanded="false"></button>' +
              '</div>' +
              // The quick row (owner, 2026-11-24): All / Messages / Comments, and Has phone.
              '<div class="ib-krow"></div>' +
              '<div class="ib-activef"></div>' +
              '<div class="ib-pop ib-wm" role="menu" aria-label="' + esc(window.t("ib.quick_aria")) + '" hidden></div>' +
              '<div class="ib-pop ib-pk" role="dialog" aria-label="' + esc(window.t("ib.pk_aria")) + '" hidden></div>' +
              '<div class="ib-pop ib-fm" role="dialog" aria-label="' + esc(window.t("ib.f_title")) + '" hidden></div>' +
            '</div>' +
            '<div class="ht-sdt" role="status" hidden></div>' +
            '<div class="ht-list"><div class="ht-empty">' + esc(window.t("common.loading")) + '</div></div>' +
          '</div>' +
          '<div class="ht-thread"><div class="ht-empty ht-thread-empty">' + ic("messages-square") +
            '<div>' + esc(window.t("ht.chon_mot")) + '</div></div></div>' +
          '<div class="ht-info" hidden></div>' +
        '</div>' +
      '</div>';
    if (_chon) body.querySelector(".ht-wrap").classList.add("thread-on");     // a chat opened from another tab
    if (_chon) pushThreadStep();
    var s = body.querySelector(".ht-search");
    // The query lives in `_q`, which outlives this box: the inbox is rebuilt on every tab or page switch. Put it back in
    // the new box, or the list stays filtered by a search nobody can see and "clearing" the empty box does nothing
    // (owner, 2026-10-25: "1 hội thoại" stuck after searching).
    s.value = _q;
    s.oninput = function () { _q = s.value.trim(); tai(); };
    body.querySelector(".ib-picker").onclick = function () { setPop(_pick ? "" : "pick"); };
    body.querySelector(".ib-fbtn").onclick = function () { setPop(_fm ? "" : "fm"); };
    body.querySelector(".ib-whobtn").onclick = function () { setPop(_wm ? "" : "who"); };
    body.querySelector(".ib-wm").onclick = function (e) {
      var b = e.target.closest && e.target.closest(".ib-wm-o");
      if (!b) return;
      _who = b.dataset.who || "";
      setPop("");
      onFilterChange();
      focusOpener(".ib-whobtn");
    };
    body.querySelector(".ib-krow").onclick = function (e) {
      var b = e.target.closest && e.target.closest("button");
      if (!b) return;
      if (b.classList.contains("ib-kphone")) _phone = _phone ? "" : "1";
      else if (b.dataset.kind != null) _kind = b.dataset.kind;
      else return;
      onFilterChange();     // paintHead redraws the row and gives the focus back to the button pressed
    };
    body.querySelector(".ib-activef").onclick = function (e) {
      var b = e.target.closest && e.target.closest("button[data-k]");
      if (!b) return;
      dropFilter(b.dataset.k, b.dataset.v);
      onFilterChange();
    };
    var pk = body.querySelector(".ib-pk"), fm = body.querySelector(".ib-fm");
    pk.addEventListener("input", onPickInput);
    pk.addEventListener("change", onPickChange);
    pk.addEventListener("click", onPickClick);
    fm.addEventListener("change", onFmChange);
    fm.addEventListener("click", onFmClick);
    attachListResize(body);
    watchPopOutside();
    paintHead();
    // The accounts and the list are asked at the same time (owner, 2026-11-07: the page loaded slowly). The list waits
    // for the accounts only before it is drawn, since its rows and head name the accounts.
    var tk = taiTK(false).catch(function () {}).then(function () { paintHead(); });
    tai(false, tk);
    if (_chon) taiTin(false, false, tk);
  }

  function filterState() {
    return { bot: _botLoc, status: _statusLoc, type: _typeLoc, channel: _kenhLoc,
             who: _who, accs: _accs, tagsAny: _tagsAny, tagsNone: _tagsNone, when: _when, lastBy: _lastBy, pinned: _pinned,
             kind: _kind, phone: _phone, network: _network };
  }
  function saveFilters() { if (window.JavisConvFilters) window.JavisConvFilters.save(filterState()); }
  function onFilterChange() { saveFilters(); paintHead(); tai(); }

  // #1243: the list is the open brain's, like the Channels tab: chats of a Page moved to another brain leave it. The
  // Channels tab's "every brain" switch shows them all again.
  function brainParam() { return _tkMoiBrain ? "" : "&brain=" + encodeURIComponent(brain()); }
  function urlDanhSach(limit, offset) {
    return "/conversations?limit=" + limit + (offset ? "&offset=" + offset : "") +
      "&q=" + encodeURIComponent(_q) + brainParam() +
      (window.JavisConvFilters ? window.JavisConvFilters.query(filterState()) : "");
  }

  // The channel accounts the picker offers: the ones of the open brain (`/channels/accounts`), each with its key.
  function accList() { return _tk.filter(function (a) { return a && a.account_key; }); }
  function youByAcc() { return (_whoCounts && _whoCounts.you_by_account) || {}; }
  function logoPick(ch) { return logoKenh(ch, "20px"); }

  // The head of the list: picker summary, quick filters with counts, the quick row, chips for the active filters, the
  // Filter count.
  function paintHead() {
    var V = window.JavisInboxV5, F = window.JavisConvFilters;
    if (!_host || !V) return;
    var accs = accList();
    var sum = V.pickerSummary(accs, _accs);
    var pb = _host.querySelector(".ib-picker");
    if (pb) {
      var chans = sum.channels.length ? sum.channels : [];
      if (!chans.length) accs.forEach(function (a) { if (chans.indexOf(a.channel) < 0) chans.push(a.channel); });
      var sub = sum.one ? nhanKenh(sum.one.channel) : sum.sub;
      // One line since 0.397.0: the names behind "3 places picked" (or "every nick and Page together") are the tooltip.
      var ph = '<span class="ib-stack">' + chans.slice(0, 3).map(function (ch) { return logoKenh(ch, "18px"); }).join("") + '</span>' +
        '<span class="ib-pk-tt"><b>' + esc(sum.title) + '</b></span>' + ic("chevron-down");
      if (pb.dataset.sig !== ph) { pb.innerHTML = ph; pb.dataset.sig = ph; }
      pb.title = sub ? sum.title + ": " + sub : sum.title;
    }
    var wb = _host.querySelector(".ib-whobtn");
    if (wb) {
      var wh = V.whoButtonHtml(_who, _whoCounts, ic);
      if (wb.dataset.sig !== wh) { wb.innerHTML = wh; wb.dataset.sig = wh; }
      wb.classList.toggle("w-you", _who === "you");
    }
    var kr = _host.querySelector(".ib-krow");
    if (kr) {
      // Redrawn only when it changed (the 5-second refresh brings new numbers); a button that had the focus keeps it.
      var kh = V.quickRowHtml(filterState(), _quick, ic);
      if (kr.dataset.sig !== kh) {
        var ae = document.activeElement, back = ae && kr.contains(ae) ? (ae.classList.contains("ib-kphone") ? ".ib-kphone" :
          '.ib-kopt[data-kind="' + (ae.dataset.kind || "") + '"]') : "";
        kr.innerHTML = kh; kr.dataset.sig = kh;
        if (back) focusOpener(back);
      }
    }
    var st = filterState();
    var chips = V.activeChips(st, _tags, _botList);
    if (_kenhLoc) chips.unshift({ k: "channel", v: "", text: nhanKenh(_kenhLoc) });
    var af = _host.querySelector(".ib-activef");
    if (af) af.innerHTML = chips.map(function (c) {
      return '<span class="ib-fchip"><span>' + esc(c.text) + '</span><button type="button" data-k="' + esc(c.k) + '" data-v="' + esc(c.v) +
        '" aria-label="' + esc(window.t("ib.fc_remove", { f: c.text })) + '">' + ic("x") + '</button></span>';
    }).join("");
    var n = F ? F.activeCount(st) : 0;
    var fb = _host.querySelector(".ib-fbtn");
    if (fb) {
      fb.classList.toggle("on", n > 0);
      var nn = fb.querySelector(".ib-fbtn-n");
      if (nn) { nn.textContent = String(n); nn.hidden = !n; }
    }
  }

  function dropFilter(k, v) {
    if (k === "tagsAny") _tagsAny = _tagsAny.filter(function (x) { return x !== v; });
    else if (k === "tagsNone") _tagsNone = _tagsNone.filter(function (x) { return x !== v; });
    else if (k === "type") _typeLoc = "";
    else if (k === "bot") _botLoc = "";
    else if (k === "status") _statusLoc = "";
    else if (k === "channel") _kenhLoc = "";
    else if (k === "when") _when = null;
    else if (k === "lastBy") _lastBy = "";
    else if (k === "pinned") _pinned = "";
    else if (k === "network") _network = "";
  }

  // ---- the two popovers: channel picker and Filter menu. One open at a time; they redraw only on the owner's own
  // actions, never on the 5-second refresh, so a tick or a typed search is never lost under the cursor.
  function setPop(which) {
    if (!_host) return;
    _pick = which === "pick"; _fm = which === "fm"; _wm = which === "who";
    if (_pick) _pickQ = "";
    paintPops();
    var f = _pick ? _host.querySelector(".ib-pk .ib-pk-q") : _fm ? _host.querySelector(".ib-fm .ib-fm-cat.on") :
      _wm ? _host.querySelector(".ib-wm .ib-wm-o.on") : null;
    if (f) f.focus();
  }

  function paintPops() {
    var V = window.JavisInboxV5, F = window.JavisConvFilters;
    if (!_host || !V) return;
    var pk = _host.querySelector(".ib-pk"), fm = _host.querySelector(".ib-fm"), wm = _host.querySelector(".ib-wm");
    var pb = _host.querySelector(".ib-picker"), fb = _host.querySelector(".ib-fbtn"), wb = _host.querySelector(".ib-whobtn");
    if (pb) pb.setAttribute("aria-expanded", String(_pick));
    if (fb) fb.setAttribute("aria-expanded", String(_fm));
    if (wb) wb.setAttribute("aria-expanded", String(_wm));
    if (wm) {
      wm.hidden = !_wm;
      wm.innerHTML = _wm ? V.whoMenuHtml(_who, _whoCounts, ic) : "";
    }
    if (pk) {
      pk.hidden = !_pick;
      pk.innerHTML = _pick ? V.pickerHtml(accList(), _accs, youByAcc(), _pickQ, logoPick, nhanKenh, ic) : "";
      pk.querySelectorAll("input[data-half]").forEach(function (x) { x.indeterminate = true; });
    }
    if (fm) {
      fm.hidden = !_fm;
      fm.innerHTML = _fm ? V.filterMenuHtml(filterState(), _fmCat, _tags, _facets, _botList, ic, F ? F.tagChip : null) : "";
    }
  }

  function onPickInput(e) {
    if (!e.target.classList.contains("ib-pk-q")) return;
    _pickQ = e.target.value;
    var pos = e.target.selectionStart;
    paintPops();
    var q = _host && _host.querySelector(".ib-pk .ib-pk-q");
    if (q) { q.focus(); try { q.setSelectionRange(pos, pos); } catch (err) { /* type=search may refuse */ } }
  }

  function onPickChange(e) {
    var t = e.target;
    if (t.classList.contains("ib-pk-all")) _accs = [];
    else if (t.classList.contains("ib-pk-ch")) {
      // Ticking a channel ticks every nick or Page of it (not only the ones the search shows).
      var keys = accList().filter(function (a) { return a.channel === t.dataset.ch; }).map(function (a) { return a.account_key; });
      _accs = _accs.filter(function (k) { return keys.indexOf(k) < 0; });
      if (t.checked) _accs = _accs.concat(keys);
    } else if (t.classList.contains("ib-pk-acc")) {
      var k = t.dataset.k;
      _accs = _accs.filter(function (x) { return x !== k; });
      if (t.checked) _accs.push(k);
    } else return;
    onFilterChange();
    paintPops();
    var again = _host && _host.querySelector(t.classList.contains("ib-pk-acc") ? '.ib-pk-acc[data-k="' + t.dataset.k + '"]'
      : t.classList.contains("ib-pk-ch") ? '.ib-pk-ch[data-ch="' + t.dataset.ch + '"]' : ".ib-pk-all");
    if (again) again.focus();
  }

  function onPickClick(e) {
    var b = e.target.closest && e.target.closest("button");
    if (!b) return;
    if (b.classList.contains("ib-pk-clear")) { _accs = []; onFilterChange(); paintPops(); }
    else if (b.classList.contains("ib-pk-done")) { setPop(""); focusOpener(".ib-picker"); }
    else if (b.classList.contains("ib-pk-manage")) { setPop(""); chonTab("bot"); }
  }

  function onFmChange(e) {
    var t = e.target;
    if (t.dataset.tag != null) {
      var none = _fmCat === "tagsNone";
      var arr = (none ? _tagsNone : _tagsAny).filter(function (x) { return x !== t.dataset.tag; });
      if (t.checked) arr.push(t.dataset.tag);
      if (none) _tagsNone = arr; else _tagsAny = arr;
    } else if (t.name === "ib-type") _typeLoc = t.dataset.v;
    else if (t.name === "ib-bot") _botLoc = t.dataset.v;
    else if (t.name === "ib-st") _statusLoc = t.dataset.v;
    else if (t.classList.contains("ib-fm-pinned")) _pinned = t.checked ? "1" : "";
    else if (t.name === "ib-time") _when = t.dataset.v ? { preset: t.dataset.v } : null;
    else if (t.name === "ib-last") _lastBy = t.dataset.v;
    else if (t.name === "ib-net") _network = t.dataset.v;
    else return;
    onFilterChange();
    var sel = t.dataset.tag != null ? 'input[data-tag="' + t.dataset.tag + '"]' : t.name ? 'input[name="' + t.name + '"][data-v="' + t.dataset.v + '"]'
      : ".ib-fm-pinned";
    paintPops();
    var again = _host && _host.querySelector(".ib-fm " + sel);
    if (again) again.focus();
  }

  function onFmClick(e) {
    var b = e.target.closest && e.target.closest("button");
    if (!b) return;
    if (b.classList.contains("ib-fm-cat")) {
      _fmCat = b.dataset.cat;
      paintPops();
      var on = _host.querySelector('.ib-fm-cat[data-cat="' + _fmCat + '"]');
      if (on) on.focus();
    } else if (b.classList.contains("ib-fm-cal")) {
      // Any days on the calendar (date-range.js); the Filter menu stays open under it.
      if (window.JavisDateRange) window.JavisDateRange.open(b, _when, function (r) { _when = r; onFilterChange(); paintPops(); }, { all: true });
    } else if (b.classList.contains("ib-fm-clear")) {
      clearMenuFilters();
      paintPops();
    } else if (b.classList.contains("ib-fm-done")) { setPop(""); focusOpener(".ib-fbtn"); }
  }

  // "Clear" in the Filter menu, and the same button on an empty list the filters emptied (`quick`: that one also resets
  // the quick row, which can empty the list as well).
  function clearMenuFilters(quick) {
    _tagsAny = []; _tagsNone = []; _typeLoc = _botLoc = _statusLoc = _lastBy = _pinned = _network = ""; _when = null;
    if (quick === true) { _kind = ""; _phone = ""; }
    onFilterChange();
  }

  function focusOpener(sel) { var b = _host && _host.querySelector(sel); if (b) b.focus(); }

  var _popOutside = false;
  function watchPopOutside() {
    if (_popOutside) return;
    _popOutside = true;
    // Crossing 1200px (a window resized, a phone turned): the Info panel follows the state kept for that width.
    try {
      var mq = window.matchMedia("(max-width: 1200px)");
      var follow = function () { if (_host && document.body.contains(_host)) paintInfo(); };
      if (mq.addEventListener) mq.addEventListener("change", follow); else if (mq.addListener) mq.addListener(follow);
    } catch (e) { /* old browser: the panel keeps its state */ }
    document.addEventListener("mousedown", function (ev) {
      if ((!_pick && !_fm && !_wm) || !_host || !document.body.contains(_host)) return;
      var t = ev.target;
      if (t.closest && (t.closest(".ib-pop") || t.closest(".ib-picker") || t.closest(".ib-fbtn") || t.closest(".ib-whobtn") ||
                        t.closest(".dr-pop"))) return;
      setPop("");
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape" || !_host || document.querySelector(".dr-pop")) return;
      if (_msheet) { setSheet(false); return; }
      if (!_pick && !_fm && !_wm) return;
      var from = _pick ? ".ib-picker" : _wm ? ".ib-whobtn" : ".ib-fbtn";
      setPop("");
      focusOpener(from);
    });
  }

  // Số di động Việt Nam đầy đủ (0912345678, 84912345678, +84 912 345 678), cùng luật với `conversations.chuan_hoa_sdt`: chỉ khi đó
  // server mới hỏi Zalo, nên chỉ khi đó mới hiện "Đang hỏi Zalo" (0.216.0).
  function laSdt(q) {
    var t = String(q || "").replace(/[\s.\-()]/g, "");
    return /^\+?(84[35789]\d{8}|0[35789]\d{8})$/.test(t);
  }

  // Dòng báo dưới ô tìm khi ô là một số điện thoại: số đó là Zalo của ai, chưa có cuộc chat, hay Zalo chưa trả lời được.
  // Tìm thấy và cuộc chat đang hiện trong danh sách thì không cần báo gì.
  function veSdt(pl, dangTim) {
    var el = _host && _host.querySelector(".ht-sdt");
    if (!el) return;
    var dong = [];
    if (dangTim) {
      dong.push(window.t("ht.sdt_dang_tim", { so: _q }));
    } else if (pl && pl.results && pl.results.length) {
      var co = pl.results.filter(function (x) { return x.uid; });
      co.forEach(function (x) {
        if (x.shown) return;
        dong.push(window.t(x.has_chat ? "ht.sdt_bi_loc" : "ht.sdt_chua_chat",
          { so: pl.phone, ten: x.name || window.t("ht.sdt_nguoi"), tk: x.account_label }));
      });
      pl.results.forEach(function (x) {
        if (x.error) dong.push(window.t("ht.sdt_loi", { tk: x.account_label, loi: x.error }));
      });
      if (!co.length && !pl.results.some(function (x) { return x.error; })) {
        dong.push(window.t("ht.sdt_khong_co", { so: pl.phone }));
      }
    }
    el.hidden = !dong.length;
    el.innerHTML = dong.map(function (d) { return '<div>' + ic("search") + ' ' + esc(d) + '</div>'; }).join("");
  }

  // `im` = nhịp tự động: không xoá danh sách đang hiện, mạng hỏng một nhịp thì giữ màn hình cũ.
  // Không phải nhịp (mở trang, đổi bộ lọc, gõ tìm) thì về trang đầu; nhịp thì hỏi lại đúng số dòng người dùng đã tải (tối đa MAX_DONG_NHIP).
  // `cho` (optional): a promise to wait for after the answer and before drawing, so the list can be asked in parallel.
  async function tai(im, cho) {
    var box = _host && _host.querySelector(".ht-list");
    if (!box) return;
    if (!im) { _soTrang = 1; box.scrollTop = 0; }
    var soDong = im ? Math.min(MAX_DONG_NHIP, TRANG * _soTrang) : TRANG;
    // A tick does not ask for the channel list again: it only changes when a pack is installed, and with the networks'
    // logos it is the heaviest part of the answer (#1999). Opening the page or changing a filter still fetches it.
    var url = urlDanhSach(soDong, 0) + (im && _kenhDS.length ? "&channels=0" : "");
    var hoi = _q;
    if (!im) veSdt(null, laSdt(hoi));
    try {
      var d = await api(url);
      if (cho) await cho;
      // Hỏi Zalo một số có thể mất vài giây: người dùng đã gõ tiếp thì kết quả này cũ, không được đè lên kết quả mới hơn.
      if (hoi !== _q) return;
      if (!im || d.phone_lookup) veSdt(d.phone_lookup, false);
      var dau = (d.items || []).filter(function (it) { return !_gone[it.id]; });
      var duoi = im ? _items.slice(soDong) : [];       // phần đã tải sâu hơn nhịp hỏi: giữ nguyên
      _items = dau.concat(duoi);
      if (!duoi.length) _conDS = dau.length >= soDong;
      _stats = d.stats || {};
      _facets = d.facets || null;
      _botList = d.bots || [];
      if (d.who_counts) _whoCounts = d.who_counts;
      if (d.quick_counts) _quick = d.quick_counts;
      if (d.tags) _tags = d.tags;
      if (d.one_tag_accounts) _oneTag = d.one_tag_accounts;
      if (d.channels) _kenhDS = d.channels;
      if (window.Icons && Icons.learnChannels) Icons.learnChannels(_kenhDS);
      var vet = JSON.stringify([_items, _stats, _facets, _botList, _conDS, _tags, _whoCounts, _quick]);
      if (im && vet === _dauVet) return;
      _dauVet = vet;
    } catch (e) {
      if (hoi !== _q) return;
      if (!im) veSdt(null, false);
      if (!im) box.innerHTML = '<div class="ht-empty">' + esc(window.t("ht.loi_tai")) + ' ' + esc(e.message) + '</div>';
      return;
    }
    paintHead();
    veDanhSach();
    veTabs();
  }

  // Tải trang kế của danh sách (cuộn tới cuối hoặc bấm Xem thêm). Trang thứ hai trở đi server chỉ trả các dòng, không tính lại số đếm.
  async function taiThem() {
    if (_dangTaiDS || !_conDS || !_host) return;
    _dangTaiDS = true;
    var nut = _host.querySelector(".ht-more-b");
    if (nut) { nut.disabled = true; nut.textContent = window.t("common.loading"); }
    try {
      var d = await api(urlDanhSach(TRANG, _items.length));
      var them = d.items || [];
      var co = {};
      _items.forEach(function (c) { co[c.id] = true; });
      _items = _items.concat(them.filter(function (c) { return !co[c.id]; }));    // có hội thoại mới chen lên đầu thì dòng bị đẩy qua trang, đừng hiện hai lần
      _soTrang++;
      _conDS = them.length >= TRANG;
      _dauVet = "";
    } catch (e) {
      if (nut) { nut.disabled = false; nut.textContent = window.t("ht.xem_them"); }
      _dangTaiDS = false;
      return;
    }
    _dangTaiDS = false;
    veDanhSach();
  }

  // The nick or Page a chat came through: the account's own name, else the label it has on the Channels list.
  function accLabel(c) {
    if (c.account_name) return c.account_name;
    var a = _tk.filter(function (x) { return x.account_key === c.channel_account_id; })[0];
    return a ? a.label || "" : "";
  }

  var EMPTY_WHO = { you: "ib.empty_you", ai: "ib.empty_ai", owner: "ib.empty_owner" };   // the list is empty under one quick filter

  // Avatar: the first letter (a group gets the group icon), with the channel's real logo in the corner (owner, 2026-10-28:
  // "kênh nào thì lấy logo kênh đấy"). In the folded strip (.ht-mini) it is all that shows, with a dot for unread.
  function avatarHtml(c, ten) {
    var ch = String(ten || "?").trim().charAt(0).toUpperCase() || "?";
    var grp = c.chat_type === "group";
    return '<span class="ht-item-ava' + (grp ? " g" : "") + '" aria-hidden="true">' + (grp ? ic("users") : esc(ch)) +
      '<span class="ib-kl">' + badgeOf(c, "21px") + '</span>' +
      (c.unread_count ? '<span class="ht-item-ava-dot"></span>' : "") + '</span>';
  }

  function veDanhSach() {
    var box = _host.querySelector(".ht-list");
    if (!box) return;
    if (!_items.length) {
      _rowIds = null;
      closeRowMenu(false);
      var coNguon = _tk.some(function (a) { return a.ghi; });
      var loc = !!(_q || _kenhLoc || _botLoc || _accs.length || _statusLoc || _typeLoc || _tagsAny.length || _tagsNone.length ||
        _when || _lastBy || _pinned || _network || _kind || _phone);
      // Only the quick "who" filter hides everything (no chat needs you right now): say it kindly, one tap shows them all.
      if (_who && !loc && (_whoCounts ? ["you", "ai", "owner", "log"].some(function (w) { return _whoCounts[w]; }) : coNguon)) {
        box.innerHTML = '<div class="ht-empty">' + ic(_who === "you" ? "circle-check" : "messages-square") +
          '<b>' + esc(window.t(EMPTY_WHO[_who] || "ib.empty_you")) + '</b>' +
          '<button type="button" class="s-btn-ghost ib-see-all">' + esc(window.t("ib.see_all")) + '</button></div>';
        box.querySelector(".ib-see-all").onclick = function () { _who = ""; onFilterChange(); };
        return;
      }
      // The Filter menu or the quick row emptied the list: one tap clears them, rather than pointing at channels.
      var menuLoc = window.JavisConvFilters.activeCount(Object.assign(filterState(), { channel: "" })) > 0 || !!(_kind || _phone);
      box.innerHTML = '<div class="ht-empty">' + ic("messages-square") +
        '<b>' + esc(loc || _who ? window.t("ht.khong_khop") : window.t("ht.chua_co")) +
          (!coNguon && !menuLoc ? infoBtn() : "") + '</b>' +
        (menuLoc ? '<button type="button" class="s-btn-ghost ib-empty-clear">' + esc(window.t("ib.f_clear")) + '</button>' :
        // Where messages come from opens from (i); the button to add an account stays visible (0.214.0).
        !coNguon ? infoBody(esc(window.t("ht.chua_co_goi_y"))) +
          '<button class="s-btn ht-mo-kenh" type="button">' + ic("plug") + ' ' + esc(window.t("ht.them_tk")) + '</button>' : "") +
        '</div>';
      var nut = box.querySelector(".ht-mo-kenh");
      if (nut) nut.onclick = function () { chonTab("kenh"); };
      var bo = box.querySelector(".ib-empty-clear");
      if (bo) bo.onclick = function () { clearMenuFilters(true); };
      return;
    }
    var F = window.JavisConvFilters;
    // The redraw (5-second refresh, a menu action) must not drop the keyboard focus: note which row and which control
    // held it, put it back afterwards.
    var ae = document.activeElement, keep = null;
    if (ae && box.contains(ae) && ae.closest) {
      var fr = ae.closest(".ht-item");
      if (fr) keep = { id: fr.dataset.id, sel: ae.classList.contains("ht-rmore") ? ".ht-rmore" : ae.classList.contains("ht-pin") ? ".ht-pin" : "" };
    }
    var V = window.JavisInboxV5;
    var many = _accs.length !== 1;      // several nicks or Pages in view: each row names the one it came through
    var rows = _items.map(function (c) {
      var ten = c.title || c.customer_name || c.external_chat_id;
      var pre = c.last_sender_type === "ai" ? window.t("ib.pre_ai") : c.last_sender_type === "human" ? window.t("ib.pre_you") : "";
      var who = V && V.WHO.indexOf(c.who) >= 0 ? c.who : "log";
      // The row's coloured edge says who is handling it; the hover text says it in words (Chatbot v5).
      var say = V ? V.whoLabel(who) + ": " + V.whoSentence(c) : "";
      // Nút ghim (0.223.0) là <span role=button>: cả hàng đã là một <button>, nút lồng trong nút là HTML sai.
      // Since the row menu (2026-10-25) pinning lives in "...": only a PINNED row shows its pin (click it to unpin), so
      // unpinned rows stay clean like Zalo's. The "..." is a <span role=button> for the same reason as the pin.
      // The owner's tags: two chips then "+N" (Pancake's list row), on a third line only when the chat has tags. The nick or
      // Page a chat came through is in the row's tooltip since 0.397.0 (it was a line of its own on every row), its
      // channel is the logo on the avatar.
      var userTags = (F && c.tags && c.tags.length) ? F.tagChips(c.tags, 2) : "";
      var accName = many ? accLabel(c) : "";
      return '<button type="button" class="ht-item w-' + who + (c.id === _chon ? " on" : "") +
          (c.unread_count ? " unread" : "") + (c.pinned ? " ghim" : "") + (c.hidden ? " hid" : "") +
          (_rm && _rm.id === c.id ? " menu-on" : "") + '" data-id="' + c.id + '" title="' + esc(accName ? accName + " · " + say : say) + '">' +
        avatarHtml(c, ten) +
        '<span class="ht-item-text">' +
          '<span class="ht-item-top"><strong>' + esc(ten) + '</strong>' +
            (c.contact ? '<span class="ht-has-contact" title="' + esc(window.t("ht.contact_left", { v: c.contact })) + '">' +
              ic(c.contact.indexOf("@") > 0 ? "mail" : "phone") + '</span>' : "") +
            (c.hidden ? '<span class="ht-hid-mark" title="' + esc(window.t("ht.rm_hidden_mark")) + '">' + ic("eye-off") + '</span>' : "") +
            (c.pinned ? '<span class="ht-pin on" role="button" tabindex="0" title="' + esc(window.t("proj.pin_off")) + '" aria-label="' +
              esc(window.t("proj.pin_off")) + '">' + ic("pin") + '</span>' : "") +
            '<small class="ht-item-time">' + esc(gio(c.last_message_at)) + '</small>' +
            '<span class="ht-rmore" role="button" tabindex="0" aria-haspopup="menu" aria-expanded="' + !!(_rm && _rm.id === c.id) +
              '" aria-label="' + esc(window.t("ht.rm_more", { name: ten })) + '" title="' + esc(window.t("ht.rm_more_short")) + '">' +
              ic("ellipsis") + '</span></span>' +
          '<span class="ht-item-sub">' +
            '<small>' + (pre ? '<span class="ib-pre">' + esc(pre) + ' </span>' : "") +
              esc(window.JavisHtMedia ? window.JavisHtMedia.tomTat(lastWords(c), window.t) : lastWords(c)) + '</small>' +
            // Messages in the whole conversation (0.148.0), grey; the red number is only the UNREAD ones (owner, 2026-10-28:
            // v5 dropped it and he reads it to see how far a chat has gone).
            (c.message_count ? '<span class="ht-count" title="' + esc(window.t("ht.so_tin_title", { count: c.message_count })) + '">' +
              esc(window.t("sess.msgs", { count: c.message_count })) + '</span>' : "") +
            (c.unread_count ? '<span class="ht-badge" title="' + esc(window.t("ht.chua_doc_title", { count: c.unread_count })) + '">' +
              c.unread_count + '</span>' : "") +
          '</span>' +
          (userTags ? '<span class="ht-item-utags">' + userTags + '</span>' : "") +
        '</span></button>';
    });
    var foot = (_conDS ? '<div class="ht-more"><button type="button" class="s-btn-ghost ht-more-b">' +
                         esc(window.t("ht.xem_them")) + '</button></div>' : "");
    var ids = _items.map(function (c) { return String(c.id); });
    // Same rows in the same order (the 5-second refresh, the reload after opening a chat): swap only the rows whose HTML
    // changed, so one new message or one read chat does not rebuild forty rows (2026-11-04, a slow tap on a long inbox).
    var cur = box.children || [];
    var same = !!box.replaceChild && _rowIds && _rowFoot === foot && _rowIds.length === ids.length && cur.length === ids.length + (foot ? 1 : 0) &&
      ids.every(function (id, i) { return _rowIds[i] === id && cur[i].dataset && cur[i].dataset.id === id; });
    if (same) {
      for (var ri = 0; ri < rows.length; ri++) {
        if (rows[ri] === _rowHtml[ri]) continue;
        var tpl = document.createElement("template");
        tpl.innerHTML = rows[ri];
        var neu = tpl.content.firstElementChild;
        box.replaceChild(neu, cur[ri]);
        ganDong(neu);
      }
    } else {
      box.innerHTML = rows.join("") + foot;
      box.querySelectorAll(".ht-item").forEach(ganDong);
    }
    _rowIds = ids; _rowHtml = rows; _rowFoot = foot;
    // Còn trang sau: nút Xem thêm ở cuối, và tự tải khi cuộn gần tới đáy. Dùng sự kiện cuộn chứ không dùng IntersectionObserver: callback của
    // nó bị trình duyệt hoãn khi khung không được vẽ, còn sự kiện cuộn thì luôn tới (và kiểm thử được).
    var them = box.querySelector(".ht-more");
    if (them) them.querySelector(".ht-more-b").onclick = taiThem;
    box.onscroll = function () { if (_conDS && box.scrollHeight - box.scrollTop - box.clientHeight < 240) taiThem(); };
    if (_conDS && box.clientHeight > 0 && box.scrollHeight <= box.clientHeight + 40) taiThem();       // 40 dòng chưa đủ cao để cuộn (màn rất cao): tải tiếp; clientHeight 0 = đang ẩn, chưa đo được
    if (keep) {
      var kr = box.querySelector('.ht-item[data-id="' + keep.id + '"]');
      var kt = kr && (keep.sel ? kr.querySelector(keep.sel) : kr);
      if (kt) { try { kt.focus({ preventScroll: true }); } catch (e) { kt.focus(); } }
    }
    // An open row menu survives the redraw; its row may have left the list (hidden on another device): then it closes.
    if (_rm) { if (!rmAnchor()) closeRowMenu(false); else placeRowMenu(); }
  }

  // The handlers of one list row (bound again whenever the row is rebuilt).
  function ganDong(x) {
    x.onclick = function (e) {
      if (e.target && e.target.closest && e.target.closest(".ht-pin")) { e.stopPropagation(); ghim(x); return; }
      // The "..." opens the row menu and never the conversation.
      if (e.target && e.target.closest && e.target.closest(".ht-rmore")) { e.stopPropagation(); toggleRowMenu(x, false); return; }
      mo(parseInt(x.dataset.id, 10));
    };
    var p = x.querySelector(".ht-pin");
    if (p) p.onkeydown = function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); ghim(x); }
    };
    var more = x.querySelector(".ht-rmore");
    if (more) more.onkeydown = function (e) {
      if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown") { e.preventDefault(); e.stopPropagation(); toggleRowMenu(x, true); }
    };
    // Right click (and a long press, where the phone browser reports it as a context menu) opens the same menu.
    x.oncontextmenu = function (e) { e.preventDefault(); openRowMenu(x, false); };
    // Keyboard: the context-menu key or Shift+F10 on a focused row.
    x.onkeydown = function (e) {
      if (e.target === x && (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10"))) { e.preventDefault(); openRowMenu(x, true); }
    };
  }

  // Ghim một cuộc chat lên đầu hòm thư (0.223.0). Server xếp cuộc đã ghim trước, nên chỉ cần tải lại danh sách.
  async function ghim(x) {
    var id = parseInt(x.dataset.id, 10);
    var c = _items.filter(function (k) { return k.id === id; })[0];
    if (!c) return;
    try {
      await api("/conversations/" + id + "/pin", { method: "POST", body: fd({ pinned: c.pinned ? "0" : "1" }) });
    } catch (e) { return; }
    tai(true);
  }

  // ---------------------------------------------------------------- the "..." menu of a row (2026-10-25)
  // Owner, from Zalo's row menu: mark unread/read, pin/unpin, tags, who replies (bot or me), hide/unhide, and copy the
  // phone or email the customer left, all without opening the chat. Desktop: a small menu anchored under the row's
  // "..."; phones (<= 640px): a bottom sheet with large rows. One element on <body>, so the list's own scrolling does not
  // clip it and the 5-second refresh, which redraws the rows, never closes it (the row keeps .menu-on across redraws).
  // What the menu offers is pure data in conversations-filters.js (rowMenuItems / rowMenuHtml / tagMenuHtml).
  var _rm = null;           // open menu: {id, view: "main" | "tags" | "copy", done, err, kb}
  var PHONE_MQ = "(max-width: 640px)";
  function isPhone() { try { return window.matchMedia(PHONE_MQ).matches; } catch (e) { return false; } }
  function rmItem(id) { return _items.filter(function (k) { return k.id === id; })[0] || (_conv && _conv.id === id ? _conv : null); }
  function rmEl() { return document.getElementById("htRowMenu"); }
  function rmAnchor() {
    var row = _host && _rm && _host.querySelector('.ht-item[data-id="' + _rm.id + '"]');
    return row ? (row.querySelector(".ht-rmore") || row) : null;
  }

  function toggleRowMenu(row, kb) {
    var id = parseInt(row.dataset.id, 10);
    if (_rm && _rm.id === id) return closeRowMenu(true);
    openRowMenu(row, kb);
  }

  function openRowMenu(row, kb) {
    var id = parseInt(row.dataset.id, 10);
    if (!rmItem(id)) return;
    closeRowMenu(false);
    _rm = { id: id, view: "main", done: "", err: "", kb: !!kb };
    markRowMenu();
    paintRowMenu(true);
    watchRowMenuOutside();
  }

  // `refocus`: put the keyboard back on the row's "..." (Escape, or the "..." clicked again).
  function closeRowMenu(refocus) {
    var m = rmEl(), bg = document.getElementById("htRowMenuBg");
    if (m) m.parentNode.removeChild(m);
    if (bg) bg.parentNode.removeChild(bg);
    if (!_rm) return;
    var a = refocus ? rmAnchor() : null;
    _rm = null;
    markRowMenu();
    if (a && a.focus) a.focus();
  }

  // The open row keeps its "..." showing (and its time hidden) while the menu is open.
  function markRowMenu() {
    if (!_host) return;
    _host.querySelectorAll(".ht-item").forEach(function (x) {
      var on = !!(_rm && String(_rm.id) === x.dataset.id);
      x.classList.toggle("menu-on", on);
      var b = x.querySelector(".ht-rmore");
      if (b) b.setAttribute("aria-expanded", String(on));
    });
  }

  function paintRowMenu(focusFirst) {
    var F = window.JavisConvFilters, c = _rm && rmItem(_rm.id);
    if (!F || !c) return closeRowMenu(false);
    var phone = isPhone();
    var m = rmEl();
    if (!m) {
      m = document.createElement("div");
      m.id = "htRowMenu";
      m.addEventListener("click", onRowMenuClick);
      m.addEventListener("keydown", onRowMenuKey);
      document.body.appendChild(m);
    }
    if (phone && !document.getElementById("htRowMenuBg")) {
      var bg = document.createElement("div");
      bg.id = "htRowMenuBg";
      bg.className = "ht-rsheet-bg";
      bg.onclick = function () { closeRowMenu(false); };
      document.body.insertBefore(bg, m);
    }
    var ten = c.title || c.customer_name || c.external_chat_id || "";
    var body;
    if (_rm.view === "tags") body = F.tagMenuHtml(_tags, c.tags || [], ic, oneTagNote(c));
    else if (_rm.view === "copy") {
      // No clipboard access (plain http on a VPS address): show the value selected, ready to copy by hand.
      body = '<div class="ht-rm-copy"><div>' + esc(window.t("ht.rm_copy_manual")) + '</div>' +
        '<input class="ht-rm-copyval" readonly value="' + esc(c.contact || "") + '" aria-label="' + esc(window.t(String(c.contact || "").indexOf("@") > 0 ? "ht.rm_copy_email" : "ht.rm_copy_phone")) + '"></div>';
    } else body = F.rowMenuHtml(F.rowMenuItems(c), ic, _rm.done);
    m.className = "ht-rmenu" + (phone ? " ht-rsheet" : "");
    m.setAttribute("role", "menu");
    m.setAttribute("aria-label", window.t("ht.rm_menu", { name: ten }));
    m.innerHTML = (phone ? '<div class="ht-rsheet-h"><span class="ht-rsheet-grip" aria-hidden="true"></span><b>' + esc(ten) + '</b></div>' : "") +
      body + (_rm.err ? '<div class="ht-rm-err" role="alert">' + ic("triangle-alert") + ' <span>' + esc(_rm.err) + '</span></div>' : "");
    placeRowMenu();
    var cv = m.querySelector(".ht-rm-copyval");
    if (cv) { cv.focus(); cv.select(); return; }
    if (focusFirst) {
      var first = m.querySelector(".ht-rm-it");
      // A mouse click leaves the focus where it is (no ring on the first row); keyboard and phones move into the menu.
      if (first && (_rm.kb || phone)) first.focus();
      else if (m.focus) { m.tabIndex = -1; m.focus(); }
    }
  }

  // Desktop: under the "...", right edges aligned; flips above when there is no room below; always inside the window.
  function placeRowMenu() {
    var m = rmEl();
    if (!m || !_rm) return;
    if (m.classList.contains("ht-rsheet")) { m.style.left = m.style.top = ""; return; }
    var a = rmAnchor();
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

  var _rmOutside = false;
  function watchRowMenuOutside() {
    if (_rmOutside) return;
    _rmOutside = true;
    document.addEventListener("mousedown", function (ev) {
      if (!_rm) return;
      var m = rmEl();
      if (m && m.contains(ev.target)) return;
      // The same row's "..." toggles it shut through its own click.
      var more = ev.target.closest && ev.target.closest(".ht-rmore");
      if (more && more.closest(".ht-item") && more.closest(".ht-item").dataset.id === String(_rm.id)) return;
      if (ev.target.id === "htRowMenuBg") return;
      closeRowMenu(false);
    }, true);
    // The list scrolls under a desktop menu: keep it on its row. A resize may switch between menu and sheet.
    document.addEventListener("scroll", function () { if (_rm) placeRowMenu(); }, true);
    window.addEventListener("resize", function () { if (_rm) paintRowMenu(false); });
  }

  function onRowMenuKey(e) {
    var m = rmEl();
    if (!m) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); return closeRowMenu(true); }
    if (e.key === "Tab") { closeRowMenu(false); return; }
    var its = [].slice.call(m.querySelectorAll(".ht-rm-it"));
    if (!its.length) return;
    var i = its.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); its[(i + 1) % its.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); its[(i - 1 + its.length) % its.length].focus(); }
    else if (e.key === "Home") { e.preventDefault(); its[0].focus(); }
    else if (e.key === "End") { e.preventDefault(); its[its.length - 1].focus(); }
    else if (e.key === "ArrowRight" && document.activeElement && document.activeElement.dataset.act === "tags") { e.preventDefault(); document.activeElement.click(); }
    else if (e.key === "ArrowLeft" && _rm && _rm.view === "tags") { e.preventDefault(); _rm.view = "main"; _rm.kb = true; paintRowMenu(true); }
  }

  function onRowMenuClick(e) {
    var b = e.target.closest && e.target.closest(".ht-rm-it");
    if (!b || !_rm) return;
    e.stopPropagation();
    var act = b.dataset.act, id = _rm.id;
    _rm.err = "";
    if (act === "tags") { _rm.view = "tags"; _rm.kb = true; return paintRowMenu(true); }
    if (act === "back") { _rm.view = "main"; _rm.kb = true; return paintRowMenu(true); }
    if (act === "tag") return menuToggleTag(id, parseInt(b.dataset.tag, 10), b);
    if (act === "tag_new") return menuNewTag(id);
    if (act === "copy") return menuCopy(id);
    if (act === "profile") { closeRowMenu(false); return showProfile(id); }
    if (act === "block") return menuBlock(id);
    if (act === "unblock") return menuUnblock(id);
    if (act === "leave") return menuLeave(id);
    if (act === "delete") return menuDelete(id);
    if (act === "rename") { closeRowMenu(false); return renameConv(id); }
    runRowAction(id, act);
  }

  function menuFail(id, err) {
    if (!_rm || _rm.id !== id) return;
    _rm.err = window.t("ht.rm_err", { err: err });
    paintRowMenu(false);
  }

  // Every change updates the row in place first (no flicker), then the list reloads quietly for order and counts.
  async function runRowAction(id, act) {
    var c = rmItem(id);
    if (!c) return closeRowMenu(false);
    try {
      if (act === "read") {
        await api("/conversations/" + id + "/read", { method: "POST" });
        c.unread_count = 0;
      } else if (act === "unread") {
        await api("/conversations/" + id + "/unread", { method: "POST" });
        c.unread_count = Math.max(1, c.unread_count || 0);
      } else if (act === "pin" || act === "unpin") {
        await api("/conversations/" + id + "/pin", { method: "POST", body: fd({ pinned: act === "pin" ? "1" : "0" }) });
        c.pinned = act === "pin" ? 1 : 0;
      } else if (act === "hide" || act === "unhide") {
        await api("/conversations/" + id + "/hide", { method: "POST", body: fd({ hidden: act === "hide" ? "1" : "0" }) });
        c.hidden = act === "hide" ? 1 : 0;
        // Leaves the list it no longer belongs to: hidden out of the normal list, unhidden out of the "Hidden" filter.
        // A search shows both, so there the row stays and only its eye mark changes.
        if (!_q) _items = _items.filter(function (k) { return k.id !== id || (_statusLoc === "hidden") === !!k.hidden; });
      } else if (act === "mode_ai" || act === "mode_draft" || act === "mode_human") {
        var mode = act.slice(5);
        if (modeOf(c) === mode) return closeRowMenu(true);
        await api("/conversations/" + id + "/mode", { method: "POST", body: fd({ mode: mode }) });
        c.mode = mode;
        if (_conv && _conv.id === id) { _conv.mode = mode; _dauVetTin = ""; taiTin(false); }
      } else return;
    } catch (e) { return menuFail(id, e.message); }
    closeRowMenu(!!(_rm && _rm.kb));       // keyboard users land back on the row's "..."
    _dauVet = "";
    veDanhSach();
    tai(true);
  }

  // ---- View profile, Block, Delete (0.447.0) ----
  function convName(c) { return (c && (c.title || c.customer_name || c.external_chat_id)) || ""; }

  // The row in the list and the open chat are two objects: a Block, Unblock or Leave run from either place (the "..."
  // menu or Info) is copied onto the other, and the open chat redraws its header and Info at once.
  function syncOpen(id, c) {
    if (!_conv || _conv.id !== id) return;
    if (_conv !== c) { _conv.metadata = c.metadata; _conv.mode = c.mode; _conv.hidden = c.hidden; }
    boCache(id);
    _dauVetTin = "";
    veThread();
  }

  async function showProfile(id) {
    var c = rmItem(id) || (_conv && _conv.id === id ? _conv : null) || { id: id };
    var box = el('<div class="ht-modal"><div class="ht-form ht-prof" role="dialog" aria-label="' + esc(window.t("ht.rm_profile")) + '">' +
      '<div class="ht-prof-body">' + spin() + ' ' + esc(window.t("ht.prof_loading")) + '</div>' +
      '<div class="ht-form-acts"><button class="s-btn-ghost ht-close" type="button">' + esc(window.t("common.close")) + '</button></div>' +
      '</div></div>');
    document.body.appendChild(box);
    var dong = function () { if (box.parentNode) box.parentNode.removeChild(box); };
    box.onmousedown = function (e) { if (e.target === box) dong(); };
    box.querySelector(".ht-close").onclick = dong;
    var body = box.querySelector(".ht-prof-body");
    try {
      var p = await api("/conversations/" + id + "/profile");
      var name = p.name || convName(c);
      body.innerHTML =
        (p.picture ? '<img class="ht-prof-pic" alt="" src="' + esc(p.picture) + '">' :
          '<span class="ht-prof-pic ht-prof-none">' + esc(String(name || "?").charAt(0).toUpperCase()) + '</span>') +
        '<div class="ht-prof-name"><b>' + esc(name) + '</b>' + (p.username ? '<small>' + esc(p.username.charAt(0) === "@" ? p.username : "@" + p.username) + '</small>' : "") + '</div>' +
        (p.phone ? '<div class="ht-prof-row">' + ic("phone") + ' ' + esc(p.phone) + '</div>' : "") +
        (p.url ? '<a class="s-btn ht-prof-open" href="' + esc(p.url) + '" target="_blank" rel="noopener">' + ic("external-link") + ' ' +
          esc(window.t("ht.prof_open")) + '</a>' : "") +
        (p.note ? '<div class="ht-prof-note">' + esc(p.note) + '</div>' : "");
    } catch (e) {
      body.innerHTML = '<div class="ht-prof-note">' + ic("triangle-alert") + ' ' + esc(e.message) + '</div>';
    }
  }

  async function menuBlock(id) {
    var c = rmItem(id);
    if (!c) return closeRowMenu(false);
    closeRowMenu(false);
    var F = window.JavisConvFilters, k = F.chatKind(c), remote = F.platformActs(c).indexOf("block") >= 0;
    var q = !remote ? "ht.block_q_local" : k === "zalo_private" ? "ht.block_q_zalo" : "ht.block_q_fb";
    if (!confirm(window.t(q, { ten: convName(c) }))) return;
    try {
      await api("/conversations/" + id + "/block", { method: "POST" });
      c.metadata = Object.assign({}, c.metadata || {}, { blocked: true });
      c.mode = "human";
      c.hidden = 1;
      if (!_q) _items = _items.filter(function (it) { return it.id !== id || _statusLoc === "hidden"; });
      syncOpen(id, c);
      alert(window.t(remote ? "ht.blocked" : "ht.blocked_local", { ten: convName(c) }));
    } catch (e) { alert(window.t("ht.rm_err", { err: e.message })); }
    _dauVet = "";
    veDanhSach();
    tai(true);
  }

  async function menuUnblock(id) {
    var c = rmItem(id);
    if (!c) return closeRowMenu(false);
    closeRowMenu(false);
    if (!confirm(window.t("ht.unblock_q", { ten: convName(c) }))) return;
    try {
      var d = await api("/conversations/" + id + "/unblock", { method: "POST" });
      var md = Object.assign({}, c.metadata || {});
      delete md.blocked;
      c.metadata = md;
      c.hidden = 0;
      if (d && d.conversation) c.mode = d.conversation.mode;
      if (!_q && _statusLoc === "hidden") _items = _items.filter(function (it) { return it.id !== id; });
      syncOpen(id, c);
    } catch (e) { alert(window.t("ht.rm_err", { err: e.message })); }
    _dauVet = "";
    veDanhSach();
    tai(true);
  }

  // Rename (owner, 2026-11-27): the "..." menu and the pencil next to the name in Info. The server renames on the
  // platform where it can (Zalo, Telegram groups) and always in Javis; a platform refusal comes back as `warning`.
  async function renameConv(id) {
    var c = rmItem(id);
    if (!c) return;
    var F = window.JavisConvFilters, E = window.JavisTextEdit, ten = convName(c);
    if (!E || !E.open) return;
    var res = null;
    var saved = await E.open({
      title: window.t("ht.rename_t", { ten: ten }), value: c.title || ten, max: 120, placeholder: window.t("ht.rename_ph"),
      hint: F && F.renameHint ? F.renameHint(c) : "", saveLabel: window.t("ht.rename_save"), singleLine: true,
      save: async function (text) {
        try {
          res = await api("/conversations/" + id + "/rename", { method: "POST", body: fd({ name: text }) });
          return "";
        } catch (e) { return e.message || String(e); }
      }
    });
    if (!saved || !res) return;
    var nc = res.conversation || {};
    [c, _conv && _conv.id === id ? _conv : null].concat(_items.filter(function (it) { return it.id === id; })).forEach(function (o) {
      if (!o) return;
      o.title = nc.title || o.title;
      if (nc.customer_name != null) o.customer_name = nc.customer_name;
    });
    syncOpen(id, c);
    _vetMeta = "";
    _dauVet = "";
    veDanhSach();
    tai(true);
    var channelName = c.channel_label || c.channel || "";
    if (res.warning) alert(res.warning);
    else if (!res.unchanged) toast(window.t(res.remote ? "ht.renamed_remote" : "ht.renamed", { ten: nc.title || "", kenh: channelName }));
  }

  // A chat removed for good (Delete, or leaving its group): out of the list, the open chat and the quick-return cache.
  // `_gone` keeps it out of a list answer that was already on its way when the delete went through (the 5-second
  // refresh, or a request merged with one sent just before): without it the row came back until the next refresh.
  var _gone = {};
  function dropConv(id) {
    _gone[id] = true;
    _items = _items.filter(function (it) { return it.id !== id; });
    if (_chon === id) dongThread();
    boCache(id);
    if (_conv && _conv.id === id) _conv = null;      // never the fallback of a later menu action
    _dauVet = "";
    veDanhSach();
    tai(true);
  }

  // Leaving a group also removes its chat from Javis (owner, 2026-11-21); the question says so before it happens.
  async function menuLeave(id) {
    var c = rmItem(id);
    if (!c) return closeRowMenu(false);
    closeRowMenu(false);
    var ten = convName(c);
    if (!confirm(window.t("ht.leave_q", { ten: ten }))) return;
    try {
      await api("/conversations/" + id + "/leave", { method: "POST" });
    } catch (e) { return alert(window.t("ht.rm_err", { err: e.message })); }
    dropConv(id);
    toast(window.t("ht.left", { ten: ten }));
  }

  async function menuDelete(id) {
    var c = rmItem(id);
    if (!c) return closeRowMenu(false);
    closeRowMenu(false);
    var F = window.JavisConvFilters, k = F.chatKind(c), remote = F.platformActs(c).indexOf("delete_remote") >= 0;
    var q = k === "fb_comment" ? "ht.del_q_fbc" : k === "ig_comment" ? "ht.del_q_igc" : k === "threads_comment" ? "ht.del_q_thc" :
      remote ? "ht.del_q_zalo" :
      (k === "messenger_dm" || k === "ig_dm") ? "ht.del_q_meta" : "ht.del_q_local";
    var ten = convName(c);
    if (!confirm(window.t(q, { ten: ten }))) return;
    try {
      await api("/conversations/" + id + "/delete", { method: "POST" });
    } catch (e) { return alert(window.t("ht.rm_err", { err: e.message })); }
    dropConv(id);
    toast(window.t("ht.deleted", { ten: ten }));
  }

  async function menuToggleTag(convId, tagId, btn) {
    var c = rmItem(convId);
    if (!c || !tagId) return;
    var on = !(c.tags || []).some(function (g) { return g.id === tagId; });
    try {
      var d = await api("/conversations/" + convId + "/tags", { method: "POST", body: fd({ tag_id: tagId, on: on ? "1" : "0" }) });
      _items.forEach(function (it) { if (it.id === convId) it.tags = d.tags || []; });
      if (_conv && _conv.id === convId) { _conv.tags = d.tags || []; _vetMeta = metaSig(); veTagRow(); }
    } catch (e) { return menuFail(convId, e.message); }
    // Several tags in a row: the menu stays open on the same row, keyboard focus too.
    if (_rm && _rm.id === convId) {
      var tag = btn && btn.dataset.tag;
      paintRowMenu(false);
      var again = tag && rmEl() && rmEl().querySelector('.ht-rm-tag[data-tag="' + tag + '"]');
      if (again) again.focus();
    }
    _dauVet = "";
    veDanhSach();
    tai(true);
  }

  // New tags are made in the conversation's own Tag picker (name + colour): open the chat with the picker showing.
  async function menuNewTag(convId) {
    closeRowMenu(false);
    await mo(convId);
    _tagPop = true; _tagEdit = 0; _tagErr = "";
    if (!infoOpen() || _infoTab !== "info") { _infoTab = "info"; setInfo(true); }
    veTagRow();
    var n = _host && _host.querySelector(".ht-tagpop-nname");
    if (n) n.focus();
  }

  // Clipboard API first (needs https or localhost), then the old select + execCommand path, then the value shown
  // selected so it can be copied by hand.
  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
    } catch (e) { /* fall through */ }
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;font-size:16px;";
      document.body.appendChild(ta);
      ta.select();
      ta.setSelectionRange(0, text.length);
      var ok = !!(document.execCommand && document.execCommand("copy"));
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  async function menuCopy(id) {
    var c = rmItem(id);
    if (!c || !c.contact) return;
    var ok = await copyText(String(c.contact));
    if (!_rm || _rm.id !== id) return;
    if (!ok) { _rm.view = "copy"; return paintRowMenu(false); }
    _rm.done = "copy";
    paintRowMenu(false);
    var b = rmEl() && rmEl().querySelector('.ht-rm-it[data-act="copy"]');
    if (b) b.focus();
    setTimeout(function () { if (_rm && _rm.id === id && _rm.done === "copy") closeRowMenu(true); }, 1100);
  }

  // ---------------------------------------------------------------- một hội thoại
  async function mo(id) {
    closeRowMenu(false);
    if (id !== _chon) { _pinsOpen = false; _pinMenu = ""; _tagPop = false; _tagEdit = 0; _tagErr = ""; _draftEdit = null; _noteEdit = null; _ctEdit = null; _privFor = null; _cmtReply = null; _msheet = false; dropMic(); }
    if (id !== _chon) _back.dong("priv");      // the private chat view went with the chat it belonged to
    luuCache();
    _chon = id;
    _dauVetTin = "";
    _actNote = null;
    _msgs = []; _conCu = false; _dangTaiCu = false; _vetMeta = "";       // hội thoại khác: tải lại từ tin mới nhất
    _host.querySelector(".ht-wrap").classList.add("thread-on");
    pushThreadStep();
    // Answer the tap at once (2026-11-04): move the highlight instead of redrawing the whole list, and show the chat from
    // the last visit (or a loading line) before the network answers. Only what came since is fetched then.
    chonDong(id);
    var cu = _cacheTin[id];
    if (cu) {
      _conv = cu.conv; _msgs = cu.msgs.slice(); _conCu = cu.conCu; _silence = cu.silence; _running = cu.running;
      _pins = cu.pins || [];
      _vetMeta = metaSig(); _dauVetTin = "x";
      veThread();
    } else {
      _pins = [];
      stashBox();
      var th = _host.querySelector(".ht-thread");
      if (th) th.innerHTML = '<div class="ht-empty ht-thread-empty pg-loading">' + esc(window.t("common.loading")) + '</div>';
    }
    // `read=1`: the same request marks it read first, so an opened chat leaves "Needs you" (owner, 2026-10-28) and the bar
    // above it does not still say it, without a round trip of its own.
    await taiTin(false, true);
    tai(true);
  }

  // Move the "open" highlight to row `id` without redrawing the list (a full redraw was most of the cost of a tap).
  function chonDong(id) {
    var box = _host && _host.querySelector(".ht-list");
    if (!box) return;
    var cu = box.querySelector(".ht-item.on");
    if (cu) cu.classList.remove("on");
    var row = box.querySelector('.ht-item[data-id="' + id + '"]');
    if (row) row.classList.add("on");
  }

  // Keep the chat being left (its last CACHE_TIN messages) for a quick return. Older messages reload by scrolling up.
  function luuCache() {
    if (!_chon || !_msgs.length || !_conv || _conv.id !== _chon) return;
    var cat = _msgs.length > CACHE_TIN;
    _cacheTin[_chon] = { conv: _conv, msgs: cat ? _msgs.slice(-CACHE_TIN) : _msgs.slice(), conCu: _conCu || cat,
                         silence: _silence, running: _running, pins: _pins };
    _cacheThu = _cacheThu.filter(function (k) { return k !== _chon; }).concat([_chon]);
    while (_cacheThu.length > CACHE_CHAT) delete _cacheTin[_cacheThu.shift()];
  }
  function boCache(id) {
    delete _cacheTin[id];
    _cacheThu = _cacheThu.filter(function (k) { return k !== id; });
  }

  function dongThread() {
    dropMic();
    luuCache();
    _chon = null;
    _msgs = [];
    _infoN = false; _msheet = false; _privFor = null; _cmtReply = null;
    _back.dong("thread");      // closed on screen: take back its Back entry (a Back gesture already took it)
    var w = _host.querySelector(".ht-wrap");
    if (w) w.classList.remove("thread-on");
    stashBox();
    var th = _host.querySelector(".ht-thread");
    if (th) th.innerHTML = '<div class="ht-empty ht-thread-empty">' +
      ic("messages-square") + '<div>' + esc(window.t("ht.chon_mot")) + '</div></div>';
    paintInfo();
    veDanhSach();
  }

  // `cho` (optional): a promise to wait for before drawing, as in `tai`.
  async function taiTin(im, docLuon, cho) {
    if (!_chon) return;
    var id = _chon;
    var box = _host.querySelector(".ht-thread");
    if (!box) return;
    // Chưa có tin nào thì lấy 40 tin MỚI NHẤT; đã có thì chỉ hỏi các tin mới hơn tin cuối (nhịp 5 giây trước đây tải lại cả 200 tin rồi
    // vẽ lại toàn bộ khung, và kéo người đang đọc tin cũ về đầu mỗi khi có tin mới).
    var dau = !_msgs.length;
    var moi = [];
    try {
      var d = await api("/conversations/" + id + "/messages?" +
                        (dau ? "limit=" + TIN_TRANG : "after=" + _msgs[_msgs.length - 1].id + "&limit=200") + (docLuon ? "&read=1" : ""));
      if (cho) await cho;
      if (_chon !== id) return;
      _conv = d.conversation; _silence = d.bot_silence || null; _running = !!d.bot_running; _pins = d.pins || [];
      if (dau) { _msgs = d.messages || []; _conCu = !!d.has_more; }
      else {
        // Hai lượt hỏi chồng nhau (nhịp và một hành động) có thể cùng nhận một tin: chỉ nhận tin mới hơn tin cuối THẬT lúc này.
        var cuoi = _msgs.length ? _msgs[_msgs.length - 1].id : 0;
        moi = (d.messages || []).filter(function (m) { return m.id > cuoi; });
        _msgs = _msgs.concat(moi);
        // A message recalled on Zalo after it was drawn: an "after=id" poll brings no edits, so the answer names them.
        var gone = {}, taken = {};
        (d.recalled || []).forEach(function (r) { gone[r] = true; });
        _msgs = _msgs.map(function (m) {
          if (!gone[m.id] || (m.metadata && m.metadata.recalled)) return m;
          _dauVetTin = "";
          if (m.external_message_id) taken[m.external_message_id] = true;
          return Object.assign({}, m, { text: window.t("ht.zalo_recall"), message_type: "text", metadata: { recalled: true } });
        });
        if (Object.keys(taken).length) _msgs = _msgs.map(function (m) { return withoutQuote(m, taken); });
        // Metadata on an existing AI message changes after the Zalo send.
        // An "after=id" poll returns no such edits; refresh only while pending,
        // and repaint once the transport has reported an outcome. Only the last 30 are asked for, so an older one
        // must not keep this second request going on every beat.
        if (_msgs.slice(-30).some(function (m) {
          return m.metadata && m.metadata.zalo_delivery && m.metadata.zalo_delivery.state === "sending";
        })) {
          var receiptData = await api("/conversations/" + id + "/messages?limit=30");
          if (_chon !== id) return;
          var byId = {};
          (receiptData.messages || []).forEach(function (m) { byId[m.id] = m; });
          var updatedReceipt = false;
          _msgs = _msgs.map(function (m) {
            var fresh = byId[m.id];
            var oldState = m.metadata && m.metadata.zalo_delivery && m.metadata.zalo_delivery.state;
            var newState = fresh && fresh.metadata && fresh.metadata.zalo_delivery && fresh.metadata.zalo_delivery.state;
            if (oldState === "sending" && newState && newState !== oldState) {
              updatedReceipt = true;
              return fresh;
            }
            return m;
          });
          if (updatedReceipt) _dauVetTin = "";
        }
      }
    } catch (e) {
      // A chat shown from the cache that no longer answers (deleted elsewhere): forget it, so the next open asks afresh.
      if (docLuon) boCache(id);
      if (!im && dau) box.innerHTML = '<div class="ht-empty">' + esc(window.t("ht.loi_tai")) + ' ' + esc(e.message) + '</div>';
      return;
    }
    // Phần đầu khung (tên, công tắc, dòng trạng thái, nút hành động, lý do bot im) chỉ vẽ lại khi thứ nó phụ thuộc đổi, hoặc khi người gọi
    // đặt `_dauVetTin = ""` để ép vẽ lại. Còn lại chỉ chèn tin mới vào cuối.
    var sig = metaSig();
    if (dau || !_dauVetTin || sig !== _vetMeta || !box.querySelector(".ht-msgs")) {
      _vetMeta = sig; _dauVetTin = "x";
      veThread();
      return;
    }
    // The private chat view shows none of the thread's comments: new ones wait in `_msgs` and show on the way back.
    if (moi.length && !privOn(_conv)) chenTin(moi);
    if (pinSig() !== _pinSig) drawPins();
  }

  // Chữ ký của mọi thứ ngoài danh sách tin mà phần đầu khung dựa vào. Tin cuối do ai gửi cũng nằm đây vì nó bật/tắt nút "Trả lời giúp tin này".
  function metaSig() {
    var c = _conv || {}, u = _msgs[_msgs.length - 1] || {};
    return JSON.stringify([c.id, c.mode, c.bot_id, c.bot_name, c.title, c.customer_name, c.channel, c.chat_type, c.account_name,
      c.tags || [], c.contact || "", c.email || "", c.note || "", c.profile_at || 0, c.who, c.who_code, c.ai_allowed, c.ai_pending, c.draft || null, c.reply_when,
      c.reply_when_own || "", c.reply_when_bot || "", c.yield_min, !!(c.metadata && c.metadata.blocked), !!(c.metadata && c.metadata.left), _silence, _running, u.sender_type,
      (c.metadata && c.metadata.post) || null]);
  }

  // Use the same local calendar as gio(). Each top-level message, including reactions
  // and notices, has exactly one row. Only decorate the newly inserted page.
  function dayOfMessage(t) {
    if (!t || !t.created_at) return "";
    var d = new Date(t.created_at * 1000);
    if (isNaN(d.getTime())) return "";
    return String(d.getDate()).padStart(2, "0") + "/" + String(d.getMonth() + 1).padStart(2, "0") + "/" + d.getFullYear();
  }

  function markDays(m, start, count) {
    var rows = m.querySelectorAll(":scope > .ht-msg");
    var prev = dayOfMessage(_msgs[start - 1]);
    for (var i = start; i < start + count && i < rows.length; i++) {
      var day = dayOfMessage(_msgs[i]);
      rows[i].dataset.day = day;
      if (day && day !== prev) rows[i].insertAdjacentHTML("beforebegin", '<div class="ht-day">' + day + '</div>');
      prev = day;
    }
    // An older page may end on the same day as the first row we already had.
    var next = rows[start + count];
    if (next && prev && prev === next.dataset.day && next.previousElementSibling.classList.contains("ht-day")) {
      next.previousElementSibling.remove();
    }
    m._dayRows = rows;
  }

  function showVisibleDay(m) {
    var rows = m._dayRows, label = m.parentNode && m.parentNode.querySelector(".ht-visible-day");
    if (!rows || !rows.length || !label) return;
    var top = m.getBoundingClientRect().top, lo = 0, hi = rows.length - 1;
    while (lo < hi) {
      var mid = (lo + hi) >> 1;
      if (rows[mid].getBoundingClientRect().bottom <= top) lo = mid + 1;
      else hi = mid;
    }
    var day = rows[lo].dataset.day;
    if (label.textContent !== day) label.textContent = day;
  }

  // Chèn tin mới vào cuối khung, trước dòng "Bot im" nếu có. Đang ở đáy thì trượt theo tin mới; đang đọc tin cũ thì đứng yên.
  function chenTin(moi) {
    var m = _host && _host.querySelector(".ht-thread .ht-msgs");
    if (!m) return veThread();
    var oDay = m.scrollHeight - m.scrollTop - m.clientHeight < 80;
    var html = moi.map(renderMessage).join("");
    var sil = m.querySelector(".ht-silent");
    if (sil) sil.insertAdjacentHTML("beforebegin", html); else m.insertAdjacentHTML("beforeend", html);
    markDays(m, _msgs.length - moi.length, moi.length);
    if (oDay) m.scrollTop = m.scrollHeight;
    showVisibleDay(m);
  }

  function nutTinCu() {
    return _conCu ? '<button type="button" class="ht-older">' + esc(window.t("ht.tin_cu")) + '</button>' : "";
  }

  // Kéo lên gần đầu khung (hoặc bấm nút) thì tải 40 tin cũ hơn và chèn lên đầu. Giữ chỗ đang đọc bằng cách đo theo ĐÁY khung
  // (scrollHeight - scrollTop): phần chèn nằm phía trên nên scrollTop cũ trỏ vào một chỗ khác hẳn (cùng bẫy đã ghi ở khung chat chính).
  async function taiCu() {
    if (_dangTaiCu || !_conCu || !_chon || !_msgs.length || !_host) return;
    var id = _chon;
    var m = _host.querySelector(".ht-thread .ht-msgs");
    if (!m) return;
    _dangTaiCu = true;
    var nut = m.querySelector(".ht-older");
    if (nut) { nut.disabled = true; nut.classList.add("busy"); nut.textContent = window.t("common.loading"); }
    var tiep = false;
    try {
      var d = await api("/conversations/" + id + "/messages?before=" + _msgs[0].id + "&limit=" + TIN_TRANG);
      // Another chat, or the private chat view opened meanwhile: older comments never go into that view.
      if (_chon !== id || privOn(_conv)) { _dangTaiCu = false; return; }
      var cu = d.messages || [];
      _conCu = !!d.has_more && cu.length > 0;
      var m2 = _host.querySelector(".ht-thread .ht-msgs");
      if (cu.length && m2) {
        _msgs = cu.concat(_msgs);
        var tuDay = m2.scrollHeight - m2.scrollTop;
        var cuNut = m2.querySelector(".ht-older");
        if (cuNut) cuNut.parentNode.removeChild(cuNut);
        m2.insertAdjacentHTML("afterbegin", nutTinCu() + cu.map(renderMessage).join(""));
        markDays(m2, 0, cu.length);
        m2.scrollTop = m2.scrollHeight - tuDay;
        showVisibleDay(m2);
        noiTinCu(m2);
        tiep = _conCu && m2.clientHeight > 0 && m2.scrollHeight <= m2.clientHeight + 40;      // tin ngắn chưa đủ cao để cuộn: tải tiếp cho tới khi cuộn được
      } else if (nut) {
        nut.disabled = false; nut.classList.remove("busy"); nut.textContent = window.t("ht.tin_cu");
      }
    } catch (e) {
      if (nut) { nut.disabled = false; nut.classList.remove("busy"); nut.textContent = window.t("ht.tin_cu"); }
    }
    _dangTaiCu = false;
    if (tiep) taiCu();
  }

  function noiTinCu(m) {
    var nut = m.querySelector(".ht-older");
    if (nut) nut.onclick = taiCu;
  }

  function modeOf(c) { return c && c.mode === "human" ? "human" : c && c.mode === "draft" ? "draft" : "ai"; }

  // The chat column (Chatbot v5): head with the Info button, the "Who replies" bar in the colour of who is handling the
  // chat (three modes when the A.I. may answer here, "Let the A.I. answer here" when not, Allow / Dismiss when someone
  // called it in a chat not allowed yet) plus one sentence about what is going on, the messages, then the draft box
  // and the composer with "A.I. reply" next to Send.
  function veThread() {
    var box = _host.querySelector(".ht-thread");
    if (!box) return;
    var V = window.JavisInboxV5;
    var c = _conv || {};
    var ten = c.title || c.customer_name || c.external_chat_id;
    var guiDuoc = nangLuc(c.channel, "tra_loi_tu_javis");
    var cuon = box.querySelector(".ht-msgs");
    var oDay = !cuon || (cuon.scrollHeight - cuon.scrollTop - cuon.clientHeight < 80);
    var tuDay = cuon ? cuon.scrollHeight - cuon.scrollTop : 0;      // đang đọc giữa chừng thì vẽ lại xong phải đứng đúng chỗ cũ (đo theo đáy)
    // Giữ chữ đang gõ dở (và chỗ con trỏ) khi nhịp tự làm mới vẽ lại khung.
    var oCu = box.querySelector(".ib-cin textarea");
    var nhapDo = oCu ? oCu.value : "", goDo = !!(oCu && document.activeElement === oCu);
    // Another box (the comment's public answer box, a private message box, or another chat's box): the words typed stay
    // with the box they were typed in and the new box shows its own, so a private message never lands in a public reply
    // or in another customer's chat.
    var keyCu = oCu ? oCu.getAttribute("data-box") || "" : "", keyMoi = boxKeyOf(c);
    if (keyCu !== keyMoi) {
      // No box before (a loading line stood there): only this box's own words come back.
      if (keyCu) { if (nhapDo) _boxText[keyCu] = nhapDo; else delete _boxText[keyCu]; }
      nhapDo = _boxText[keyMoi] || "";
      delete _boxText[keyMoi];
    }
    var dCu = box.querySelector(".ib-draft-t"), suaDo = !!(dCu && document.activeElement === dCu);
    var who = V && V.WHO.indexOf(c.who) >= 0 ? c.who : "log";
    var bar = V ? V.modeBarHtml(c, ic) : "";
    var threeModes = !!(c.bot_id && c.ai_allowed);
    var say = V ? V.whoLabel(who) + ": " + V.whoSentence(c) : "";
    // 0.397.0 (owner, 2026-10-29): when the A.I. may answer here the three modes sit in the head (a chip opening a sheet
    // on a narrow column) and the coloured bar under it only shows when the chat needs the owner. Otherwise the bar
    // carries what can be done (Allow, Let the A.I. answer here, Create an A.I.) as before.
    var calm = threeModes && who !== "you";
    var F = window.JavisConvFilters;
    var tags = F && c.tags && c.tags.length ? F.tagChips(c.tags, 3) : "";
    var item = _items.filter(function (k) { return k.id === c.id; })[0] || {};
    var soTin = Number(c.message_count || item.message_count) || 0;
    var pv = privOn(c);
    box.innerHTML = pv ? privateViewHtml(c, pv) + veCompose(c) :
      '<div class="ht-head">' +
        '<button type="button" class="s-btn-ghost ht-back" aria-label="' + esc(window.t("ib.back")) + '">' + ic("arrow-left") + '</button>' +
        avatarHtml(c, ten) +
        '<div class="ht-head-text"><span class="ib-hname"><strong>' + esc(ten) + '</strong>' +
          '<span class="ib-htags">' + tags + '<button type="button" class="ib-htag-add" aria-label="' + esc(window.t("ht.tag_title")) + '">' +
            ic("plus") + '<span>' + esc(window.t("ht.tag_btn")) + '</span></button></span></span>' +
          '<small><span class="ht-visible-day"></span>' + chipOf(c) + (accLabel(c) ? ' · ' + esc(accLabel(c)) : "") +
          (c.chat_type === "group" ? ' · ' + esc(window.t("ht.nhom")) : "") +
          (soTin ? ' · ' + esc(window.t("sess.msgs", { count: soTin })) : "") + '</small></div>' +
        (threeModes ? '<span class="ib-hmode" title="' + esc(say) + '">' + bar + '</span>' + (V ? V.modeChipHtml(c, ic) : "") : "") +
        (c.bot_id ? '<button type="button" class="s-btn-ghost ib-agent-btn" aria-expanded="' + (infoOpen() && _infoTab === "agent") +
          '" aria-label="' + esc(window.t("ib.ag_open")) + '" title="' + esc(window.t("ib.ag_open")) + '">' + ic("messages-square") + '</button>' : "") +
        '<button type="button" class="s-btn-ghost ib-info-btn" aria-expanded="' + (infoOpen() && _infoTab !== "agent") + '" aria-label="' + esc(window.t("ib.info_t")) +
          '" title="' + esc(window.t("ib.info_t")) + '">' + ic("info") + '</button>' +
      '</div>' +
      postCardHtml(c) +
      '<div class="ib-aibar w-' + who + '"' + (calm ? " hidden" : "") + '>' +
        '<span class="ib-say"><span class="ib-dot w-' + who + '"></span><span><b>' + esc(V ? V.whoLabel(who) : "") + ':</b> ' +
          esc(V ? V.whoSentence(c) : "") + '</span></span>' +
        (threeModes ? (c.mode === "human" ? '<button type="button" class="ib-link ib-back-ai">' + esc(window.t("ib.back_ai")) + '</button>' : "") : bar) +
      '</div>' +
      pinBarSlot() +
      '<div class="ht-msgs">' + nutTinCu() + _msgs.map(renderMessage).join("") + renderSilenceLine(c) + '</div>' +
      (guiDuoc ? veCompose(c) : '<div class="ht-foot">' + esc(window.t("ht.kenh_khong_gui", { kenh: nhanKenh(c.channel) })) + '</div>') +
      '<div class="ib-msheet"' + (_msheet && threeModes ? "" : " hidden") + '>' + (_msheet && threeModes && V ? V.modeSheetHtml(c, ic) : "") + '</div>';
    var postImg = box.querySelector(".ib-post-img img");
    if (postImg) postImg.onerror = function () { postImg.remove(); };
    var adCmt = box.querySelector(".ib-ad-cmt");
    if (adCmt) adCmt.onclick = function () { showAdComments(adCmt.dataset.post); };
    // In the private chat view the back arrow leads to the comment thread, not out of the chat.
    box.querySelector(".ht-back").onclick = pv ? closePrivate : dongThread;
    var infoB = box.querySelector(".ib-info-btn");
    if (infoB) infoB.onclick = function () { openPanel("info"); };
    var agb = box.querySelector(".ib-agent-btn");
    if (agb) agb.onclick = function () { openPanel("agent"); };
    var tagAdd = box.querySelector(".ib-htag-add");
    if (tagAdd) tagAdd.onclick = function () { _tagPop = true; _tagEdit = 0; _tagErr = ""; _infoTab = "info"; setInfo(true); };
    var chip = box.querySelector(".ib-mchip");
    if (chip) chip.onclick = function () { setSheet(true); };
    var sheet = box.querySelector(".ib-msheet");
    if (sheet) sheet.onclick = function (e) {
      var b = e.target.closest && e.target.closest("[data-close], .ib-mso, .ib-mso-info");
      if (!b) return;
      setSheet(false);
      if (b.classList.contains("ib-mso")) setWho(c, b.dataset.m);
      else if (b.classList.contains("ib-mso-info")) { _infoTab = "info"; setInfo(true); }
    };
    box.querySelectorAll(".ib-m").forEach(function (b) {
      b.onclick = function () { setWho(c, b.dataset.m); };
    });
    box.querySelectorAll(".ib-allow").forEach(function (b) {
      b.onclick = function () { setWho(c, b.dataset.on === "1" ? modeOf(c) : "off", b.dataset.on !== "1" && !!c.ai_pending); };
    });
    var back = box.querySelector(".ib-back-ai");
    if (back) back.onclick = function () { setWho(c, "ai"); };
    var mk = box.querySelector(".ib-make-bot");
    if (mk) mk.onclick = function () { makeBot(c); };
    var why = box.querySelector(".ht-silent-why");
    if (why) why.onclick = function () {
      if (window.JavisReplyPolicy) window.JavisReplyPolicy.openPanel({ id: c.bot_id, name: c.bot_name || "" });
    };
    var now = box.querySelector(".ib-silent-ask");
    if (now) now.onclick = function () { askNow(c); };
    var m = box.querySelector(".ht-msgs");
    // Comment actions (2026-11-30), delegated so messages added by the 5-second poll answer too.
    m.onclick = function (e) {
      var b = e.target && e.target.closest && e.target.closest("[data-cmt-reply], [data-cmt-priv], [data-cmt-open]");
      if (!b) return;
      if (b.hasAttribute("data-cmt-reply")) cmtReply(c, b.getAttribute("data-cmt-reply"));
      else if (b.hasAttribute("data-cmt-priv")) cmtPrivate(c, b.getAttribute("data-cmt-priv"));
      else cmtOpenOld(c, b.getAttribute("data-cmt-open"));
    };
    if (pv) {
      // The private chat view shows no comment of the thread: nothing older to load while it is open.
      m.onscroll = null;
    } else {
      markDays(m, 0, _msgs.length);
      if (oDay) m.scrollTop = m.scrollHeight;
      else if (cuon) m.scrollTop = m.scrollHeight - tuDay;
      noiTinCu(m);
      showVisibleDay(m);
      m.addEventListener("scroll", function () { showVisibleDay(m); }, { passive: true });
      m.addEventListener("load", function () { showVisibleDay(m); }, true);
      m.onscroll = function () { if (_conCu && m.scrollTop < 120) taiCu(); };
      if (_conCu && m.clientHeight > 0 && m.scrollHeight <= m.clientHeight + 40) taiCu();      // 40 tin ngắn chưa đủ cao để cuộn thì kéo thêm tin cũ cho tới khi cuộn được
    }
    var dt = box.querySelector(".ib-draft-t");
    if (dt) {
      var dr = c.draft || {};
      if (_draftEdit && _draftEdit.ts === dr.ts) dt.value = _draftEdit.text;
      // "Bot học câu này": shown when the draft carries the owner's order or the owner rewrote it (a person decided).
      var lc = box.querySelector(".ib-dr-learn-c"), ll = box.querySelector(".ib-dr-learn");
      var showLearn = function () {
        if (ll) ll.hidden = !(String(dr.instruction || "").trim() || dt.value.trim() !== String(dr.text || "").trim());
      };
      if (lc) {
        if (_draftLearn && _draftLearn.ts === dr.ts) lc.checked = _draftLearn.on;
        lc.onchange = function () { _draftLearn = { ts: dr.ts, on: lc.checked }; };
      }
      showLearn();
      dt.oninput = function () { _draftEdit = { ts: dr.ts, text: dt.value }; showLearn(); };
      if (suaDo) dt.focus();
      box.querySelector(".ib-dr-drop").onclick = function () { dropDraft(c); };
      box.querySelector(".ib-dr-redo").onclick = function () { aiReply(c, dr.instruction || "", "redo"); };
      box.querySelector(".ib-dr-send").onclick = function () { sendDraft(c); };
    }
    var ta = box.querySelector(".ib-cin textarea");
    if (ta) {
      ta.value = nhapDo;
      if (goDo) { ta.focus(); try { ta.setSelectionRange(nhapDo.length, nhapDo.length); } catch (e) { /* ignore */ } }
      // Same Enter rule as the main chat (JavisActs.enterSends, owner 2026-10-29): on a phone Enter is a new line and the
      // Send button sends; on a computer Enter sends and Shift+Enter is a new line; an IME composition never sends.
      var A = window.JavisActs, soan = A ? A.trackComposition(ta) : function () { return false; };
      ta.onkeydown = function (e) {
        var send = A ? A.enterSends(e, soan()) : e.key === "Enter" && !e.shiftKey && !e.isComposing;
        if (send) { e.preventDefault(); gui(c); }
      };
      // The box is one line and grows with what is typed (up to the CSS max-height), instead of a resize handle.
      var grow = function () { ta.style.height = "auto"; ta.style.height = ta.scrollHeight + "px"; };
      ta.oninput = grow;
      if (nhapDo) grow();
      box.querySelector(".ht-send").onclick = function () { gui(c); };
      var plus = box.querySelector(".ib-plus"), plusIn = box.querySelector(".ib-plus-in");
      if (plus && plusIn) {
        plus.onclick = function () { plusIn.click(); };
        plusIn.onchange = function () { addFiles(c, plusIn.files); };
        // #2158: a pasted or dropped file joins the same list as the + button.
        wireFileDrop(c, box.querySelector(".ht-compose"));
      }
      box.querySelectorAll(".ib-file-x").forEach(function (b) {
        b.onclick = function () { dropFile(c, Number(b.getAttribute("data-i")) || 0); };
      });
      var cx = box.querySelector(".ht-cmt-x");
      if (cx) cx.onclick = function () { _privFor = null; _cmtReply = null; _back.dong("priv"); focusComposer(); };
      var ask = box.querySelector(".ib-ask");
      if (ask) ask.onclick = function () { aiReply(c, ta.value.trim(), "ask"); };
      var mic = box.querySelector(".ib-mic");
      if (mic) mic.onclick = function () { toggleMic(c); };
      // While the words arrive by themselves the box is read only: typing would be overwritten by the next result.
      ta.readOnly = dictOn(c);
    }
    bindPins(box);
    paintInfo();
  }

  // The phone's "who replies" sheet: drawn inside the chat column, so the 5-second redraw keeps it as it is.
  function setSheet(on) {
    _msheet = !!on;
    var V = window.JavisInboxV5, sh = _host && _host.querySelector(".ht-thread .ib-msheet");
    if (!sh || !V) return;
    sh.hidden = !_msheet;
    sh.innerHTML = _msheet ? V.modeSheetHtml(_conv || {}, ic) : "";
    var f = _msheet ? sh.querySelector(".ib-mso.on") : _host.querySelector(".ib-mchip");
    if (f) f.focus();
  }

  // ---------------------------------------------------------------- pinned messages (2026-11-24)
  // Owner, Zalo screenshots: pin messages of a chat to the top to find them again. pin-bar.js builds the bar; here the
  // list is kept, drawn, changed through POST /conversations/<id>/pins, and a tap goes to the message. A message is
  // pinned from the pin under its bubble (mouse) or by holding it (touch screen, msg-press.js).
  var PIN_MAX = 20;         // conversations.MAX_PINS
  function pinWho(p) {
    var n = senderName(p);
    if (!n && p.sender_type === "customer" && _conv && _conv.chat_type !== "group") n = _conv.customer_name || _conv.title || "";
    return n;
  }
  function pinSig() {
    var P = window.JavisPinBar;
    return (P ? P.sig(_pins) : "") + "|" + (_pinsOpen ? 1 : 0) + "|" + _pinMenu;
  }
  function pinBarHtml() {
    var P = window.JavisPinBar;
    return P ? P.barHtml(_pins, { open: _pinsOpen, menu: _pinMenu, ic: ic, who: pinWho }) : "";
  }
  // The bar's place in the thread, drawn with it so the messages are measured with the bar already there.
  function pinBarSlot() {
    var h = pinBarHtml();
    _pinSig = pinSig();
    return '<div class="ht-pinbar' + (_pinsOpen && _pins.length > 1 ? " open" : "") + '"' + (h ? "" : " hidden") + '>' + h + '</div>';
  }
  function pinnedIds() { var o = {}; _pins.forEach(function (p) { o[p.message_id] = true; }); return o; }
  function msgPinBtn(id, on) {
    var k = on ? "pin.unpin" : "pin.pin";
    return '<button type="button" class="ht-mpin" data-mpin="' + esc(id) + '" aria-pressed="' + (on ? "true" : "false") +
      '" aria-label="' + esc(window.t(k)) + '" title="' + esc(window.t(k)) + '">' + ic("pin") + '</button>';
  }
  // Redraw only the bar, and the pin mark of the messages whose state changed. A reader at the bottom stays there.
  function drawPins() {
    var bar = _host && _host.querySelector(".ht-thread .ht-pinbar");
    if (!bar) return;
    var m = _host.querySelector(".ht-thread .ht-msgs");
    var oDay = !!(m && m.scrollHeight - m.scrollTop - m.clientHeight < 80);
    var h = pinBarHtml();
    _pinSig = pinSig();
    bar.innerHTML = h;
    bar.hidden = !h;
    bar.classList.toggle("open", _pinsOpen && _pins.length > 1);
    if (!m) return;
    var on = pinnedIds();
    m.querySelectorAll(".ht-msg[data-mid]").forEach(function (x) {
      var now = !!on[x.dataset.mid];
      if (x.classList.contains("pinned") === now) return;
      x.classList.toggle("pinned", now);
      var b = x.querySelector(".ht-mpin");
      if (b) b.outerHTML = msgPinBtn(x.dataset.mid, now);
    });
    if (oDay) m.scrollTop = m.scrollHeight;
  }

  async function pinAct(mid, action, quiet) {
    var id = _chon;
    if (!id || !mid) return;
    _pinMenu = "";
    try {
      var d = await api("/conversations/" + id + "/pins", { method: "POST", body: fd({ message_id: mid, action: action }) });
      if (_chon !== id) return;
      _pins = d.pins || [];
      if (_pins.length < 2) _pinsOpen = false;
      drawPins();
      if (action === "unpin" && !quiet) toast(window.t("pin.unpinned"), function () { pinAct(mid, "pin", true); });
    } catch (e) {
      drawPins();
      toast(e.message === "too_many" ? window.t("pin.too_many", { n: PIN_MAX }) : window.t("pin.err", { err: e.message }));
    }
  }

  // Go to a pinned message: older pages load until it is in the thread, then it is centred and lit up for a moment.
  async function goToPin(mid) {
    var id = _chon;
    var p = _pins.filter(function (x) { return x.message_id === mid; })[0];
    if (p && p.gone) return toast(window.t("pin.gone"));
    var find = function () { return _host && _host.querySelector('.ht-thread .ht-msgs .ht-msg[data-mid="' + mid + '"]'); };
    var el = find();
    if (!el && _conCu) toast(window.t("pin.finding"));
    for (var i = 0; !el && _conCu && _chon === id && i < 60; i++) {
      if (_dangTaiCu) await new Promise(function (ok) { setTimeout(ok, 150); });
      else await taiCu();
      el = find();
    }
    if (_chon !== id) return;
    if (!el) return toast(window.t("pin.gone"));
    var old = document.getElementById("ibToast");
    if (old && i) old.parentNode.removeChild(old);
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.classList.remove("pin-flash");
    void el.offsetWidth;          // restart the animation when the same pin is tapped twice
    el.classList.add("pin-flash");
    setTimeout(function () { el.classList.remove("pin-flash"); }, 2000);
  }

  function closePinPops(refocus) {
    if (!_pinMenu && !_pinsOpen) return;
    var back = refocus && _pinMenu;
    _pinMenu = "";
    if (!back) _pinsOpen = false;
    drawPins();
    var f = back && _host && _host.querySelector('.ht-pinbar [data-pin-menu="' + back + '"]');
    if (f) f.focus();
  }

  // One listener per thread column: the column itself stays while its content is redrawn.
  var _pinOutside = false;
  function bindPins(box) {
    if (!box || box._pinsBound) return;
    box._pinsBound = true;
    box.addEventListener("click", function (e) {
      var t = e.target.closest && e.target.closest("[data-pin-go],.pb-more,.pb-less,[data-pin-menu],[data-pin-act],[data-mpin]");
      if (!t || !box.contains(t)) return;
      e.preventDefault();
      if (t.hasAttribute("data-pin-act")) return pinAct(Number(t.dataset.mid), t.dataset.pinAct);
      if (t.hasAttribute("data-mpin")) {
        var mid = Number(t.dataset.mpin);
        return pinAct(mid, pinnedIds()[mid] ? "unpin" : "pin");
      }
      if (t.hasAttribute("data-pin-menu")) {
        _pinMenu = _pinMenu === t.dataset.pinMenu ? "" : t.dataset.pinMenu;
        drawPins();
        var first = _pinMenu && box.querySelector(".pb-menu .pb-mi");
        if (first && e.detail === 0) first.focus();       // opened from the keyboard: into the menu
        return;
      }
      if (t.classList.contains("pb-more")) { _pinsOpen = !_pinsOpen; _pinMenu = ""; drawPins(); return; }
      if (t.classList.contains("pb-less")) {
        _pinsOpen = false; _pinMenu = ""; drawPins();
        var more = box.querySelector(".pb-more");
        if (more) more.focus();
        return;
      }
      var go = Number(t.dataset.pinGo);
      if (_pinsOpen || _pinMenu) { _pinsOpen = false; _pinMenu = ""; drawPins(); }
      goToPin(go);
    });
    box.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && (_pinMenu || _pinsOpen) && e.target.closest && e.target.closest(".ht-pinbar")) {
        e.preventDefault(); e.stopPropagation(); closePinPops(true);
      }
    });
    if (!_pinOutside) {
      _pinOutside = true;
      document.addEventListener("mousedown", function (ev) {
        if (!(_pinMenu || _pinsOpen) || !_host) return;
        var bar = _host.querySelector(".ht-thread .ht-pinbar");
        if (bar && bar.contains(ev.target)) {
          if (_pinMenu && !(ev.target.closest && ev.target.closest(".pb-menu, [data-pin-menu]"))) { _pinMenu = ""; drawPins(); }
          return;
        }
        closePinPops(false);
      }, true);
    }
    // Touch screens: hold a message for Pin / Unpin and Copy (msg-press.js), as on the Teams page.
    var MP = window.JavisMsgPress;
    if (MP) MP.bind(box, {
      selector: ".ht-msg[data-mid]",
      bubble: ".ht-bubble",
      accept: function (el) { return !el.classList.contains("ht-react") && !el.classList.contains("hethong"); },
      actions: function (el) {
        var mid = Number(el.dataset.mid);
        var t = _msgs.filter(function (x) { return x.id === mid; })[0];
        if (!t) return [];
        var on = !!pinnedIds()[mid];
        var out = [{ icon: on ? "pin-off" : "pin", label: window.t(on ? "pin.unpin" : "pin.pin"),
                     run: function () { pinAct(mid, on ? "unpin" : "pin"); } }];
        var words = (window.JavisHtMedia ? window.JavisHtMedia.chuThich(t.text || "") : t.text) || "";
        if (words) out.push({ icon: "copy", label: window.t("pin.copy"), run: function () { copyText(words); } });
        return out;
      }
    });
  }

  // ---------------------------------------------------------------- Info panel (Chatbot v5)
  // The customer (contact, tags, the owner's note), "A.I. in this chat" (who replies; in a group when the A.I. speaks up;
  // how long it waits after you type), and the channel. Every field is a dropdown; a change shows a toast with Undo.
  function narrow() { try { return window.matchMedia("(max-width: 1200px)").matches; } catch (e) { return false; } }
  // Wide screens keep the owner's choice in this browser; on a narrow one the panel covers the chat, so it opens only
  // when asked and closes when the chat does.
  var _infoN = false;
  function infoOpen() { return narrow() ? _infoN : _info; }
  function setInfo(on) {
    if (narrow()) _infoN = !!on;
    else {
      _info = !!on;
      try { localStorage.setItem(INFO_KEY, _info ? "1" : "0"); } catch (e) { /* private mode: this visit only */ }
    }
    var b = _host && _host.querySelector(".ib-info-btn");
    if (b) b.setAttribute("aria-expanded", String(infoOpen() && _infoTab !== "agent"));
    var ab = _host && _host.querySelector(".ib-agent-btn");
    if (ab) ab.setAttribute("aria-expanded", String(infoOpen() && _infoTab === "agent"));
    paintInfo();
    if (infoOpen()) { var x = _host && _host.querySelector(".ht-info .ib-x"); if (x && narrow()) x.focus(); }
    else if (narrow()) {
      // On a phone the Info button is hidden behind the mode chip: give the focus back to whichever shows.
      var back = b && b.offsetParent ? b : _host && _host.querySelector(".ib-mchip");
      if (back) back.focus();
    }
  }

  // The head's two buttons (2026-11-30): Info opens the panel on its Info tab, the agent button on "Bàn với Agent"; the
  // button of the tab already showing closes the panel.
  function openPanel(tab) {
    if (infoOpen() && _infoTab === tab) { setInfo(false); return; }
    _infoTab = tab;
    setInfo(true);
    if (tab === "agent") {
      var ta = _host && _host.querySelector(".ht-info .ag-pane .ib-cin textarea");
      if (ta && !narrow()) { try { ta.focus(); } catch (e) { /* ignore */ } }
    }
  }
  function agentTabOn(c) { return !!(c && c.bot_id && _infoTab === "agent" && window.JavisInboxAgent); }
  function panelTabsHtml(c, tab) {
    var t = window.t;
    var tabBtn = function (k, icon, label) {
      return '<button type="button" class="ib-ptab" role="tab" data-tab="' + k + '" aria-selected="' + (tab === k) + '">' +
        ic(icon) + '<span>' + esc(label) + '</span></button>';
    };
    return '<div class="ib-ih ib-ih-tabs">' +
      (c && c.bot_id ? '<div class="ib-ptabs" role="tablist" aria-label="' + esc(t("ib.info_t")) + '">' +
        tabBtn("info", "user-round", t("ib.info")) + tabBtn("agent", "messages-square", t("ib.ag_tab")) + '</div>'
        : ic("user-round") + ' <span>' + esc(t("ib.info")) + '</span>') +
      '<button type="button" class="s-btn-ghost ib-x" aria-label="' + esc(t("common.close")) + '">' + ic("x") + '</button></div>';
  }
  function wirePanelHead(p) {
    p.querySelector(".ib-x").onclick = function () { setInfo(false); };
    p.querySelectorAll(".ib-ptab").forEach(function (b) {
      b.onclick = function () {
        if (_infoTab === b.dataset.tab) return;
        _infoTab = b.dataset.tab;
        setInfo(true);
      };
    });
  }
  // The "Bàn với Agent" tab: drawn once per open chat and kept as it is across the chat's redraws (what is typed, the
  // scroll, a turn running), so only the agent module repaints it.
  function paintAgentTab(p, c) {
    var A = window.JavisInboxAgent;
    var kept = p.querySelector('.ag-pane[data-conv="' + c.id + '"]');
    if (kept) { A.refresh(c); return; }
    p.innerHTML = panelTabsHtml(c, "agent") + '<div class="ag-pane"></div>';
    wirePanelHead(p);
    A.mount(p.querySelector(".ag-pane"), c, {
      host: function () { return _host; }, esc: esc, ic: ic, api: api, fd: fd, readStream: readAiStream, toast: toast,
      time: function (ts) { return gio(ts); }, copyText: copyText,
      conv: function (id) { return _conv && _conv.id === Number(id) ? _conv : null; },
      onProfile: function () { refreshChat(); },
      // A reply card went to the customer from the panel: the chat shows the new message (and the bot paused).
      onSent: function () { refreshChat(); },
      // A comment thread: a reply card's Send posts a public answer under the comment, the card says so.
      isPublic: function (x) { return isComment(x); }
    });
  }

  var YIELD_MIN = [0, 5, 10, 30, 60];
  var WHEN = ["mention", "auto", "always"];
  function whenLabel(v) {
    return window.t(v === "auto" ? "ib.i_when_auto" : v === "always" ? "ib.i_when_always" : "ib.i_when_mention");
  }
  function paintInfo() {
    var p = _host && _host.querySelector(".ht-info");
    if (!p) return;
    var c = _conv;
    var open = !!(_chon && c && c.id === _chon && infoOpen());
    p.hidden = !open;
    p.classList.toggle("ag-on", open && agentTabOn(c));
    if (!open) { p.innerHTML = ""; return; }
    if (agentTabOn(c)) { paintAgentTab(p, c); return; }
    var t = window.t, k = kenhCua(c.channel);
    var ten = c.title || c.customer_name || c.external_chat_id;
    var nb = p.querySelector(".ib-notebox"), noteFocus = !!(nb && document.activeElement === nb);
    var ci = p.querySelector(".ib-ct-in"), ctFocus = ci && document.activeElement === ci ? [ci.selectionStart, ci.selectionEnd] : null;
    var sel = function (key, label, opts, cur, hint) {
      return '<div class="ib-fld"><label for="ibSet-' + key + '">' + esc(label) + '</label><select id="ibSet-' + key + '" data-set="' + key + '">' +
        opts.map(function (o) {
          return '<option value="' + esc(o[0]) + '"' + (String(o[0]) === String(cur) ? " selected" : "") + '>' + esc(o[1]) + '</option>';
        }).join("") + '</select>' + (hint ? '<p class="ib-hint">' + esc(hint) + '</p>' : "") + '</div>';
    };
    var ai;
    if (c.bot_id) {
      var bot = c.bot_name || t("ht.bot");
      var yOpts = [["", t("ib.i_yield_def")]].concat(YIELD_MIN.map(function (n) { return [String(n), n ? t("ib.i_yield_n", { n: n }) : t("ib.i_yield_0")]; }));
      if (c.yield_min != null && YIELD_MIN.indexOf(c.yield_min) < 0) yOpts.push([String(c.yield_min), t("ib.i_yield_n", { n: c.yield_min })]);
      ai = '<div class="ib-sec"><h4>' + ic("sparkles") + ' ' + esc(t("ib.i_ai")) + '</h4>' +
        sel("who", t("ib.i_who"), [["off", t("ib.i_off")], ["ai", t("ib.m_ai")], ["draft", t("ib.m_draft")], ["human", t("ib.m_human")]],
            c.ai_allowed ? modeOf(c) : "off") +
        // "Speak when" belongs to this group alone (2026-12-08): the first choice follows the bot, naming what it is.
        (c.chat_type === "group" && c.ai_allowed ? sel("when", t("ib.i_when"),
            [["", t("ib.i_when_bot", { mode: whenLabel(c.reply_when_bot || c.reply_when) })]].concat(WHEN.map(function (w) {
              return [w, whenLabel(w)];
            })), c.reply_when_own || "") : "") +
        (c.ai_allowed ? sel("yield", t("ib.i_yield"), yOpts, c.yield_min == null ? "" : String(c.yield_min)) +
          '<p class="ib-hint">' + esc(t("ib.i_botwide", { bot: bot })) + '</p>' : "") +
        '<button type="button" class="ib-link ib-open-bot">' + ic("settings") + ' ' + esc(t("ib.i_open_bot", { bot: bot })) + '</button></div>';
    } else {
      ai = '<div class="ib-sec"><h4>' + ic("sparkles") + ' ' + esc(t("ib.i_ai")) + '</h4><p class="ib-muted">' + esc(t("ib.i_nobot")) + '</p>' +
        '<button type="button" class="s-btn ib-make-bot">' + ic("plus") + ' ' + esc(t("ib.make_bot")) + '</button></div>';
    }
    // Phone and email on two lines (2026-11-30), each with its pencil: the server keeps the phone in `contact` (or the
    // email when there is no phone, for the list and the "has phone" filter) and the email in `email`.
    var ct = String(c.contact || ""), phone = ct && ct.indexOf("@") < 0 ? ct : "", email = String(c.email || "") || (ct.indexOf("@") > 0 ? ct : "");
    // A private chat: the note box IS the customer profile (owner, 2026-11-12: nobody types notes by hand). The background
    // model rewrites it after the chat goes quiet and the bot reads it on later turns; the owner can still fix or empty
    // it here. A group and a public comment thread have no one customer (the server decides, `profile_chat`): they keep
    // a plain note of their own, and never show the profile of whoever wrote first there (owner, 2026-11-13).
    var prof = hasProfile(c), JI = window.JavisInfo, grp = c.chat_type === "group";
    var noteBox = '<textarea class="ib-notebox"' + (prof ? ' data-profile="1" rows="8"' : ' rows="3"') + ' maxlength="4000" placeholder="' +
      esc(t(prof ? "ib.i_profile_ph" : grp ? "ib.i_note_group_ph" : "ib.i_note_ph")) + '" aria-label="' +
      esc(t(prof ? "ib.i_profile" : grp ? "ib.i_note_group" : "ib.i_note")) + '"></textarea>';
    var profSec = !prof ? "" : '<div class="ib-sec ib-prof"><h4>' + ic("brain") + ' <span>' + esc(t("ib.i_profile")) + '</span>' +
      (JI ? JI.btn(t("info.more")) : "") + '</h4>' + (JI ? JI.body(esc(t("ib.i_profile_info"))) : "") + noteBox +
      (c.profile_at ? '<p class="ib-hint ib-prof-at">' + esc(t("ib.i_profile_at", { time: gio(c.profile_at) })) + '</p>' : "") + '</div>';
    // The owner's rules for this chat only (2026-11-30, "Chỉ khách này" in Bàn với Agent): the bot reads them on every
    // turn of this chat; each one is removed here with its X.
    var rules = ((c.metadata || {}).taught_rules || []).filter(function (r) { return r && r.text; });
    var rulesSec = !rules.length ? "" : '<div class="ib-sec ib-rules"><h4>' + ic("lightbulb") + ' <span>' + esc(t("ib.i_rules")) + '</span></h4>' +
      '<ul class="ib-rule-list">' + rules.map(function (r, i) {
        return '<li><span>' + esc(r.text) + '</span><button type="button" class="s-btn-ghost ib-rule-x" data-i="' + i + '" title="' +
          esc(t("ib.i_rule_rm")) + '" aria-label="' + esc(t("ib.i_rule_rm")) + '">' + ic("x") + '</button></li>';
      }).join("") + '</ul></div>';
    p.innerHTML = panelTabsHtml(c, "info") +
      '<div class="ib-sec"><div class="ib-kh">' + avatarHtml(c, ten) + '<span><b>' + esc(ten) + '</b><small>' + logoKenh(c.channel) + ' ' +
          esc(accLabel(c) || k.nhan) + '</small></span>' +
          '<button type="button" class="s-btn-ghost ib-rename" title="' + esc(t("ht.rm_rename")) + '" aria-label="' + esc(t("ht.rm_rename")) + '">' +
          ic("pencil") + '</button></div>' +
        // A group has no one customer to call back: its lines show only what someone left there.
        (c.chat_type !== "group" || phone ? contactLine(c, "phone", phone) : "") +
        (c.chat_type !== "group" || email ? contactLine(c, "email", email) : "") +
        '<div class="ht-tagrow"></div>' + (prof ? "" : noteBox) + '</div>' +
      profSec + rulesSec + ai +
      '<div class="ib-sec"><h4>' + ic("plug") + ' ' + esc(t("ib.i_channel")) + '</h4><div class="ib-line">' + logoKenh(c.channel) + ' <span>' +
        esc(k.nhan) + (accLabel(c) ? ' · ' + esc(accLabel(c)) : "") + '</span></div></div>' + infoActsHtml(c);
    veTagRow();
    wireContact(p, c, ctFocus);
    var note = p.querySelector(".ib-notebox");
    note.value = _noteEdit && _noteEdit.id === c.id ? _noteEdit.text : (c.note || "");
    note.oninput = function () { _noteEdit = { id: c.id, text: note.value }; };
    note.onblur = function () { saveNote(c.id); };
    if (noteFocus) note.focus();
    wirePanelHead(p);
    p.querySelectorAll("select[data-set]").forEach(function (s) {
      s.onchange = function () { onInfoSet(c, s.dataset.set, s.value); };
    });
    var ob = p.querySelector(".ib-open-bot");
    if (ob) ob.onclick = function () {
      chonTab("bot");
      try { document.dispatchEvent(new CustomEvent("javis:chatbot-open", { detail: { bot_id: c.bot_id } })); } catch (e) { /* old browser */ }
    };
    var mk = p.querySelector(".ib-make-bot");
    if (mk) mk.onclick = function () { makeBot(c); };
    var rn = p.querySelector(".ib-rename");
    if (rn) rn.onclick = function () { renameConv(c.id); };
    p.querySelectorAll(".ib-rule-x").forEach(function (b) {
      b.onclick = async function () {
        var r = rules[Number(b.getAttribute("data-i")) || 0];
        if (!r) return;
        b.disabled = true;
        try {
          await api("/conversations/" + c.id + "/agent-chat/rule", { method: "POST", body: fd({ text: r.text, action: "undo" }) });
          toast(t("ib.t_rule_rm"));
        } catch (e) { toast(t("ht.act_fail", { err: e.message })); }
        refreshChat();
      };
    });
    p.querySelectorAll(".ib-acts .ht-rm-it").forEach(function (b) {
      b.onclick = function () {
        var act = b.dataset.act;
        if (act === "block") menuBlock(c.id);
        else if (act === "unblock") menuUnblock(c.id);
        else if (act === "leave") menuLeave(c.id);
        else if (act === "delete") menuDelete(c.id);
      };
    });
  }

  // Block / Unblock, Leave group, Delete at the foot of Info: the rows of the "..." menu (same labels, same second line
  // saying whether it also happens on Zalo or the Page), run by the same functions. Plain buttons here, not menu items.
  function infoActsHtml(c) {
    var F = window.JavisConvFilters;
    var items = F && F.infoActItems ? F.infoActItems(c) : [];
    if (!items.length) return "";
    return '<div class="ib-sec ib-acts">' + F.rowMenuHtml(items, ic).replace(/ role="menuitem[a-z]*"/g, "") + '</div>';
  }

  // One contact line of the Info panel: the phone (phone icon) or the email ("@"), the value or "none yet", and a pencil
  // that turns the value into a box right there. Enter or leaving the box saves, Escape puts it back.
  function contactLine(c, f, value) {
    var t = window.t, ed = _ctEdit && _ctEdit.id === c.id && _ctEdit.f === f ? _ctEdit : null;
    var mark = f === "phone" ? ic("phone") : '<span class="ib-at" aria-hidden="true">@</span>';
    var lbl = t(f === "phone" ? "ib.i_phone_edit" : "ib.i_email_edit");
    if (ed) {
      return '<div class="ib-line ib-ct is-edit" data-f="' + f + '">' + mark +
        '<input class="ib-ct-in" type="' + (f === "phone" ? "tel" : "email") + '" inputmode="' + (f === "phone" ? "tel" : "email") +
          '" autocomplete="off" maxlength="120" aria-label="' + esc(lbl) + '" placeholder="' + esc(t(f === "phone" ? "ib.i_phone_ph" : "ib.i_email_ph")) + '"' +
          (ed.busy ? " disabled" : "") + '>' +
        '<button type="button" class="s-btn-ghost ib-ct-ok" title="' + esc(t("common.save")) + '" aria-label="' + esc(t("common.save")) + '"' +
          (ed.busy ? " disabled" : "") + '>' + (ed.busy ? spin() : ic("check")) + '</button></div>';
    }
    return '<div class="ib-line ib-ct" data-f="' + f + '">' + mark +
      (value ? '<span class="ib-ct-v">' + esc(value) + '</span>'
        : '<span class="ib-muted">' + esc(t(f === "phone" ? "ib.i_no_phone" : "ib.i_no_email")) + '</span>') +
      '<button type="button" class="s-btn-ghost ib-ct-edit" title="' + esc(lbl) + '" aria-label="' + esc(lbl) + '">' + ic("pencil") + '</button></div>';
  }
  function wireContact(p, c, focusAt) {
    p.querySelectorAll(".ib-ct-edit").forEach(function (b) {
      b.onclick = function () {
        var f = b.closest(".ib-ct").getAttribute("data-f");
        var ct = String(c.contact || "");
        var cur = f === "phone" ? (ct.indexOf("@") < 0 ? ct : "") : (String(c.email || "") || (ct.indexOf("@") > 0 ? ct : ""));
        _ctEdit = { id: c.id, f: f, text: cur, was: cur };
        paintInfo();
        var i = _host && _host.querySelector(".ht-info .ib-ct-in");
        if (i) { i.focus(); try { i.setSelectionRange(i.value.length, i.value.length); } catch (e) { /* email box */ } }
      };
    });
    var inp = p.querySelector(".ib-ct-in");
    if (!inp || !_ctEdit) return;
    inp.value = _ctEdit.text;
    if (focusAt) { inp.focus(); try { inp.setSelectionRange(focusAt[0], focusAt[1]); } catch (e) { /* email box */ } }
    inp.oninput = function () { if (_ctEdit) _ctEdit.text = inp.value; };
    inp.onkeydown = function (e) {
      if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); saveContact(c.id); }
      else if (e.key === "Escape") { e.preventDefault(); _ctEdit = null; paintInfo(); }
    };
    // Leaving the box saves, unless it was for the check button (its click saves) or the box is being redrawn.
    inp.onblur = function (e) {
      if (e.relatedTarget && e.relatedTarget.classList && e.relatedTarget.classList.contains("ib-ct-ok")) return;
      setTimeout(function () { if (_ctEdit && !_ctEdit.busy && document.activeElement !== _host.querySelector(".ht-info .ib-ct-in")) saveContact(c.id); }, 0);
    };
    var ok = p.querySelector(".ib-ct-ok");
    if (ok) ok.onclick = function () { saveContact(c.id); };
  }
  async function saveContact(id) {
    var ed = _ctEdit;
    if (!ed || ed.id !== id || ed.busy) return;
    if (String(ed.text || "").trim() === String(ed.was || "").trim()) { _ctEdit = null; paintInfo(); return; }
    ed.busy = true;
    paintInfo();
    try {
      var d = await api("/conversations/" + id + "/contact", { method: "POST", body: fd({ field: ed.f, value: String(ed.text || "").trim() }) });
      if (_ctEdit === ed) _ctEdit = null;
      if (_conv && _conv.id === id && d.conversation) { _conv.contact = d.conversation.contact; _conv.email = d.conversation.email; }
      toast(window.t(ed.f === "phone" ? "ib.t_phone" : "ib.t_email"));
    } catch (e) {
      // Not a phone or an email: the box stays open with what was typed, so it can be fixed.
      ed.busy = false;
      toast(e.message);
    }
    paintInfo();
    var i = _ctEdit && _host && _host.querySelector(".ht-info .ib-ct-in");
    if (i) i.focus();
  }

  async function saveNote(id) {
    if (!_noteEdit || _noteEdit.id !== id) return;
    var text = _noteEdit.text;
    if (_conv && _conv.id === id && String(_conv.note || "") === text.trim()) { _noteEdit = null; return; }
    try {
      var d = await api("/conversations/" + id + "/note", { method: "POST", body: fd({ note: text }) });
      if (_noteEdit && _noteEdit.id === id && _noteEdit.text === text) _noteEdit = null;
      if (_conv && _conv.id === id && d.conversation) _conv.note = d.conversation.note;
      _vetMeta = metaSig();
      toast(window.t(_conv && _conv.id === id && hasProfile(_conv) ? "ib.t_profile" : "ib.t_note"));
    } catch (e) { toast(window.t("ht.act_fail", { err: e.message })); }
  }

  async function onInfoSet(c, key, v) {
    if (key === "who") return setWho(c, v);
    if (!c.bot_id) return;
    if (key === "when") return setGroupWhen(c.id, v, c.reply_when_own || "");
    if (key !== "yield") return;
    await setBot(c.bot_id, { nhuong_tay_phut: v }, { nhuong_tay_phut: c.yield_min == null ? "" : String(c.yield_min) }, "ib.t_yield");
  }

  // When the A.I. speaks in this one group (2026-12-08). "" = follow the bot's setting; other groups never change.
  async function setGroupWhen(convId, v, prev, noUndo) {
    try { await api("/conversations/" + convId + "/reply-when", { method: "POST", body: fd({ value: v }) }); }
    catch (e) { setNote(window.t("ht.act_fail", { err: e.message }), true); refreshChat(); return; }
    toast(window.t(v ? "ib.t_when_group" : "ib.t_when_follow"), noUndo ? null : function () { setGroupWhen(convId, prev, v, true); });
    refreshChat();
  }

  // Bot-wide settings changed from a chat (how long the A.I. waits after you type). Same route as the bot form.
  async function setBot(botId, patch, prev, key, noUndo) {
    try { await api("/chatbots/" + encodeURIComponent(botId) + "/update", { method: "POST", body: fd(patch) }); }
    catch (e) { setNote(window.t("ht.act_fail", { err: e.message }), true); return; }
    toast(window.t(key), noUndo ? null : function () { setBot(botId, prev, patch, key, true); });
    refreshChat();
  }

  // "Who replies": off (the A.I. may not answer here) | ai | draft | human. Switching the A.I. on first allows it in this
  // chat (POST /ai), then sets the mode. `dismiss`: the owner said "Dismiss" to someone calling the A.I. in a group.
  async function setWho(c, v, dismiss, noUndo) {
    var wasOn = !!c.ai_allowed, wasMode = modeOf(c);
    if ((v === "off" && !wasOn && !c.ai_pending) || (v !== "off" && wasOn && v === wasMode)) return;
    try {
      if (v === "off") await api("/conversations/" + c.id + "/ai", { method: "POST", body: fd({ on: "0" }) });
      else {
        if (!wasOn) await api("/conversations/" + c.id + "/ai", { method: "POST", body: fd({ on: "1" }) });
        if (v !== wasMode) await api("/conversations/" + c.id + "/mode", { method: "POST", body: fd({ mode: v }) });
      }
    } catch (e) { setNote(window.t("ht.act_fail", { err: e.message }), true); refreshChat(); return; }
    var msg = dismiss ? "ib.t_dismissed" : v === "off" ? "ib.t_ai_off" : !wasOn ? "ib.t_ai_on" : "ib.t_mode_" + v;
    toast(window.t(msg, { bot: c.bot_name || window.t("ht.bot") }), noUndo || dismiss ? null : function () {
      var now = { id: c.id, ai_allowed: v !== "off", mode: v === "off" ? wasMode : v, bot_name: c.bot_name };
      setWho(now, wasOn ? wasMode : "off", false, true);
    });
    refreshChat();
  }

  function refreshChat() {
    _dauVetTin = "";
    if (_chon) taiTin(false);
    tai(true);
  }

  // No bot answers this channel account yet: open the bot form with the account ticked (same path as the account card).
  function makeBot(c) {
    var a = _tk.filter(function (x) { return x.account_key === c.channel_account_id; })[0];
    chonTab("bot");
    try { document.dispatchEvent(new CustomEvent("javis:chatbot-new", { detail: { account_id: a ? a.id : "" } })); } catch (e) { /* old browser */ }
  }

  // A line under the composer about the last action (an error, "the A.I. chose to stay silent").
  function setNote(text, err) {
    _actNote = text ? { text: text, err: !!err } : null;
    var box = _host && _host.querySelector(".ht-thread .ht-compose");
    if (!box) return;
    var cu = box.querySelector(".ib-note");
    if (cu) cu.parentNode.removeChild(cu);
    if (_actNote) box.insertAdjacentHTML("afterbegin", noteHtml());
  }
  function noteHtml() {
    return _actNote ? '<div class="ib-note' + (_actNote.err ? " err" : "") + '" role="status">' + ic(_actNote.err ? "triangle-alert" : "info") +
      ' <span>' + esc(_actNote.text) + '</span></div>' : "";
  }

  // A short message at the bottom of the screen, with Undo when the change can be put back.
  function toast(text, undo) {
    var old = document.getElementById("ibToast");
    if (old) old.parentNode.removeChild(old);
    clearTimeout(_toastT);
    var t = document.createElement("div");
    t.id = "ibToast";
    t.className = "ib-toast";
    t.setAttribute("role", "status");
    t.innerHTML = '<span>' + esc(text) + '</span>' + (undo ? '<button type="button">' + esc(window.t("ib.undo")) + '</button>' : "");
    document.body.appendChild(t);
    if (undo) t.querySelector("button").onclick = function () { if (t.parentNode) t.parentNode.removeChild(t); undo(); };
    _toastT = setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 6000);
  }

  // ---------------------------------------------------------------- tags on a conversation (2026-10-25)
  // Owner: "thêm tag khách hàng", like Pancake's coloured chips. Under the thread header: the phone/email the customer
  // left (if any), this conversation's tags (x takes one off) and a "Tag" button opening the picker, where the owner puts
  // tags on or off, makes a new one (name + colour from the fixed palette) and renames, recolours or deletes one. The
  // row redraws on its own, so ticking several tags keeps the picker open.
  function palette(cur) {
    var F = window.JavisConvFilters;
    return '<span class="ht-sws" role="group" aria-label="' + esc(window.t("ht.tag_colors")) + '">' + (F ? F.TAG_COLORS : []).map(function (k, i) {
      return '<button type="button" class="ht-sw' + (k === cur ? " on" : "") + '" data-c="' + k + '" aria-pressed="' + (k === cur) +
        '" aria-label="' + esc(window.t("ht.tag_color", { n: i + 1 })) + '"></button>';
    }).join("") + '</span>';
  }

  function tagPopHtml(on) {
    var F = window.JavisConvFilters;
    var rows = _tags.map(function (g) {
      if (_tagEdit === g.id) {
        return '<div class="ht-tagpop-edit" data-id="' + g.id + '">' +
          '<input class="ht-tagpop-ename" maxlength="40" value="' + esc(g.name) + '" aria-label="' + esc(window.t("ht.tag_name")) + '">' +
          palette(_tagEditColor || g.color) +
          '<span class="ht-tagpop-eacts">' +
            '<button type="button" class="s-btn ht-tag-save">' + esc(window.t("common.save")) + '</button>' +
            '<button type="button" class="s-btn-ghost ht-tag-cancel">' + esc(window.t("common.cancel")) + '</button>' +
            '<button type="button" class="s-btn-ghost ht-tag-del">' + ic("trash-2") + ' ' + esc(window.t("common.delete")) + '</button>' +
          '</span></div>';
      }
      return '<div class="ht-tagpop-row">' +
        '<button type="button" class="ht-tag-pick' + (on[g.id] ? " on" : "") + '" data-id="' + g.id + '" aria-pressed="' + !!on[g.id] + '">' +
          '<span class="ht-tag-check">' + (on[g.id] ? ic("check") : "") + '</span>' + F.tagChip(g) + '</button>' +
        '<button type="button" class="ht-tag-edit" data-id="' + g.id + '" aria-label="' + esc(window.t("ht.tag_edit", { name: g.name })) +
          '" title="' + esc(window.t("ht.tag_edit", { name: g.name })) + '">' + ic("pencil") + '</button></div>';
    }).join("");
    return '<div class="ht-tagpop" role="dialog" aria-label="' + esc(window.t("ht.tag_title")) + '">' +
      '<div class="ht-tagpop-h"><b>' + esc(window.t("ht.tag_title")) + '</b>' + infoBtn() +
        '<button type="button" class="ht-tag-close" aria-label="' + esc(window.t("common.close")) + '">' + ic("x") + '</button></div>' +
      infoBody(esc(window.t("ht.tag_info"))) +
      (oneTagNote(_conv) ? '<div class="ht-tagpop-none">' + esc(oneTagNote(_conv)) + '</div>' : "") +
      (rows ? '<div class="ht-tagpop-list">' + rows + '</div>' : '<div class="ht-tagpop-none">' + esc(window.t("ht.tag_none")) + '</div>') +
      '<div class="ht-tagpop-new">' +
        '<input class="ht-tagpop-nname" maxlength="40" placeholder="' + esc(window.t("ht.tag_new_ph")) + '" aria-label="' + esc(window.t("ht.tag_new_ph")) + '">' +
        palette(_tagNewColor) +
        '<button type="button" class="s-btn ht-tag-create">' + ic("plus") + ' ' + esc(window.t("ht.tag_add")) + '</button>' +
      '</div>' +
      (_tagErr ? '<div class="ht-tagpop-err">' + ic("triangle-alert") + ' <span>' + esc(_tagErr) + '</span></div>' : "") +
    '</div>';
  }

  var _tagEditColor = "", _tagNewText = "", _tagEditText = null;   // picker colour being edited, and what is typed (kept across redraws)
  // The tag chips beside the name in the chat head follow every change made in the Info panel (no thread redraw).
  function paintHeadTags() {
    var h = _host && _host.querySelector(".ht-thread .ib-htags"), F = window.JavisConvFilters;
    if (!h || !_conv || !F) return;
    var add = h.querySelector(".ib-htag-add");
    h.querySelectorAll(".ht-tag, .ht-tag-more").forEach(function (x) { x.remove(); });
    if (add && _conv.tags && _conv.tags.length) add.insertAdjacentHTML("beforebegin", F.tagChips(_conv.tags, 3));
  }

  function veTagRow() {
    paintHeadTags();
    var row = _host && _host.querySelector(".ht-info .ht-tagrow");
    var F = window.JavisConvFilters;
    if (!row || !_conv || !F) return;
    var c = _conv, on = {};
    (c.tags || []).forEach(function (g) { on[g.id] = true; });
    var nOld = row.querySelector(".ht-tagpop-nname");
    var focusNew = !!(nOld && document.activeElement === nOld);
    row.innerHTML =
      (c.tags || []).map(function (g) {
        return '<span class="ht-tag ht-tag-on" data-c="' + F.tagColor(g.color) + '" title="' + esc(g.name) + '"><span class="ht-tag-name">' +
          esc(g.name) + '</span>' +
          '<button type="button" class="ht-tag-x" data-id="' + g.id + '" aria-label="' + esc(window.t("ht.tag_remove", { name: g.name })) +
          '" title="' + esc(window.t("ht.tag_remove", { name: g.name })) + '">' + ic("x") + '</button></span>';
      }).join("") +
      '<button type="button" class="ht-tag-add' + (_tagPop ? " on" : "") + '" aria-expanded="' + _tagPop + '">' + ic("tag") + ' <span>' +
        esc(window.t("ht.tag_btn")) + '</span></button>' +
      (_tagPop ? tagPopHtml(on) : "");
    // What is typed lives in _tagNewText / _tagEditText, so the 5-second refresh redrawing the thread does not wipe it.
    var n = row.querySelector(".ht-tagpop-nname");
    if (n) { n.value = _tagNewText; n.oninput = function () { _tagNewText = n.value; }; if (focusNew) n.focus(); }
    var e = row.querySelector(".ht-tagpop-ename");
    if (e) { if (_tagEditText != null) e.value = _tagEditText; e.oninput = function () { _tagEditText = e.value; }; }
    if (n) n.onkeydown = function (ev) {
      if (ev.key === "Enter" && !ev.isComposing) { ev.preventDefault(); createTag(c.id); }
    };
    if (e) e.onkeydown = function (ev) {
      if (ev.key === "Enter" && !ev.isComposing) { ev.preventDefault(); saveTag(_tagEdit); }
    };
    row.onkeydown = function (ev) { if (ev.key === "Escape" && _tagPop) { closeTagPop(); } };
    row.onclick = function (ev) {
      var b = ev.target.closest && ev.target.closest("button");
      if (!b || !row.contains(b)) return;
      var id = parseInt(b.dataset.id || "0", 10);
      if (b.classList.contains("ht-tag-add")) { _tagPop = !_tagPop; _tagEdit = 0; _tagErr = ""; veTagRow(); }
      else if (b.classList.contains("ht-tag-close")) closeTagPop();
      else if (b.classList.contains("ht-tag-x")) setTag(c.id, id, false);
      else if (b.classList.contains("ht-tag-pick")) setTag(c.id, id, !on[id]);
      else if (b.classList.contains("ht-tag-edit")) {
        var g = _tags.filter(function (x) { return x.id === id; })[0];
        _tagEdit = id; _tagEditColor = g ? g.color : ""; _tagEditText = null; _tagErr = ""; veTagRow();
        var en = row.querySelector(".ht-tagpop-ename"); if (en) en.focus();
      }
      else if (b.classList.contains("ht-tag-cancel")) { _tagEdit = 0; _tagErr = ""; veTagRow(); }
      else if (b.classList.contains("ht-tag-save")) saveTag(_tagEdit);
      else if (b.classList.contains("ht-tag-del")) deleteTag(_tagEdit);
      else if (b.classList.contains("ht-tag-create")) createTag(c.id);
      else if (b.classList.contains("ht-sw")) {
        if (b.closest(".ht-tagpop-edit")) _tagEditColor = b.dataset.c; else _tagNewColor = b.dataset.c;
        b.parentNode.querySelectorAll(".ht-sw").forEach(function (x) {
          x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b));
        });
      }
    };
  }

  function closeTagPop() {
    _tagPop = false; _tagEdit = 0; _tagErr = "";
    veTagRow();
    var b = _host && _host.querySelector(".ht-tag-add");
    if (b) b.focus();
  }

  // A click anywhere outside the tag row closes the picker (one listener for the page's life).
  var _tagOutside = false;
  function watchTagOutside() {
    if (_tagOutside) return;
    _tagOutside = true;
    document.addEventListener("mousedown", function (ev) {
      if (!_tagPop || !_host) return;
      var row = _host.querySelector(".ht-info .ht-tagrow");
      if (row && !row.contains(ev.target)) { _tagPop = false; _tagEdit = 0; _tagErr = ""; veTagRow(); }
    });
  }

  // After the tag list changed (made, renamed, recoloured, deleted): the open conversation's chips follow the new names
  // and colours, the list reloads for the row chips and counts.
  function tagsChanged(tags) {
    _tags = tags || _tags;
    var by = {};
    _tags.forEach(function (g) { by[g.id] = g; });
    if (_conv && _conv.tags) {
      _conv.tags = _conv.tags.filter(function (g) { return by[g.id]; }).map(function (g) {
        return { id: g.id, name: by[g.id].name, color: by[g.id].color };
      });
    }
    var keep = function (id) { return !!by[id]; };
    if (_tagsAny.some(function (id) { return !keep(id); }) || _tagsNone.some(function (id) { return !keep(id); })) {
      _tagsAny = _tagsAny.filter(keep); _tagsNone = _tagsNone.filter(keep);
      saveFilters();
      paintHead();
    }
    _vetMeta = metaSig();
    veTagRow();
    tai(true);
  }

  async function setTag(convId, tagId, on) {
    _tagErr = "";
    try {
      var d = await api("/conversations/" + convId + "/tags", { method: "POST", body: fd({ tag_id: tagId, on: on ? "1" : "0" }) });
      if (_conv && _conv.id === convId) { _conv.tags = d.tags || []; _vetMeta = metaSig(); }
      _items.forEach(function (it) { if (it.id === convId) it.tags = d.tags || []; });
    } catch (e) { _tagErr = e.message; }
    veTagRow();
    veDanhSach();
    tai(true);
  }

  async function createTag(convId) {
    var n = _host && _host.querySelector(".ht-tagpop-nname");
    var name = n ? n.value.trim() : "";
    if (!name) { _tagErr = window.t("ht.tag_need_name"); veTagRow(); return; }
    _tagErr = "";
    try {
      var d = await api("/conversations/tags", { method: "POST", body: fd({ name: name, color: _tagNewColor }) });
      _tagNewText = "";
      _tags = d.tags || _tags;
      await setTag(convId, d.tag.id, true);     // made from a conversation's picker: it goes on that conversation
      var n2 = _host && _host.querySelector(".ht-tagpop-nname");
      if (n2) n2.focus();
    } catch (e) { _tagErr = e.message; veTagRow(); }
  }

  async function saveTag(id) {
    var e = _host && _host.querySelector(".ht-tagpop-ename");
    if (!id || !e) return;
    _tagErr = "";
    try {
      var d = await api("/conversations/tags/" + id, { method: "POST", body: fd({ name: e.value.trim(), color: _tagEditColor }) });
      _tagEdit = 0;
      tagsChanged(d.tags);
    } catch (err) { _tagErr = err.message; veTagRow(); }
  }

  async function deleteTag(id) {
    var g = _tags.filter(function (x) { return x.id === id; })[0];
    if (!g || !confirm(window.t("ht.tag_del_confirm", { name: g.name, n: g.count }) + (g.zalo ? " " + window.t("ht.tag_del_zalo") : ""))) return;
    _tagErr = "";
    try {
      var d = await api("/conversations/tags/" + id, { method: "DELETE" });
      _tagEdit = 0;
      tagsChanged(d.tags);
    } catch (err) { _tagErr = err.message; veTagRow(); }
  }

  // ---------------------------------------------------------------- drag the list column (2026-10-25)
  // Owner: "ở màn chatbot cũng đang chưa kéo được navbar gọn vào theo kiểu kéo thả", like the Partners and Chat pages:
  // the shared col-resize.js handle on the list's right edge, width remembered, double-click resets; dragged past the
  // fold point it snaps into a strip of initials (.ht-mini) whose hover card names the conversation. Wide screens only
  // (console.css hides the handle and ignores the width below 901px).
  var LIST_MIN_W = 260, LIST_MINI_W = 72;
  function attachListResize(body) {
    var CR = window.JavisColResize, wrap = body.querySelector(".ht-wrap"), col = body.querySelector(".ht-listcol");
    if (!CR || !wrap || !col) return;
    var inner = wrap.querySelector(".ht-body");
    var o = { host: wrap, varName: "--ht-list-w", key: "javis_ht_list_w", min: LIST_MIN_W, max: 560, edge: "right",
      label: "ht.resize_list", keep: 420, total: function () { return inner ? inner.clientWidth : 0; },
      snap: { below: CR.FOLD_AT(LIST_MIN_W), to: LIST_MINI_W, onSnap: function (on) {
        wrap.classList.toggle("ht-mini", !!on);
        if (!on) CR.miniTip.hide();
      } } };
    CR.apply(o);
    CR.attach(col, o);
    var list = col.querySelector(".ht-list");
    var card = function (row) {
      if (!wrap.classList.contains("ht-mini")) return;
      var txt = function (sel) { var x = row.querySelector(sel); return x ? x.textContent.trim() : ""; };
      var badge = row.querySelector(".ht-item-sub .ht-badge");
      CR.miniTip.show(row, { ava: '<span class="ht-item-ava">' + esc(txt(".ht-item-ava").charAt(0)) + '</span>',
        name: txt(".ht-item-top strong"), time: txt(".ht-item-time"), sub: txt(".ht-item-sub small"),
        stText: badge ? badge.getAttribute("title") : "", st: badge ? "need" : "" });
    };
    var hide = function () { CR.miniTip.hide(); };
    list.addEventListener("mouseover", function (e) {
      var row = e.target.closest && e.target.closest(".ht-item");
      if (row && !row.contains(e.relatedTarget)) card(row);
    });
    list.addEventListener("mouseout", function (e) {
      var row = e.target.closest && e.target.closest(".ht-item");
      if (row && !row.contains(e.relatedTarget)) hide();
    });
    list.addEventListener("focusin", function (e) { if (e.target.classList && e.target.classList.contains("ht-item")) card(e.target); });
    list.addEventListener("focusout", hide);
    list.addEventListener("click", hide);
  }

  // "A.I. reply" (owner, 2026-10-28: "nhiều khi anh gõ kiểu ra lệnh để nó trả lời khách"): what is typed in the box is an
  // ORDER for the A.I. ("quote 20 cases wholesale, delivery Thursday"); an empty box lets it read the chat and write on its
  // own. The answer is always a draft in the dashed box (kept on the server), never sent by itself. "Rewrite" asks again
  // with the same order.
  // A draft takes many seconds (the bot's whole turn: documents, the photo, the model). Owner 2026-11-18: with only a
  // still button "khách hàng sốt ruột không biết có bị lỗi hay không". So the draft box becomes a live "A.I. is writing"
  // box: what it is doing now (streamed by the server), the seconds so far, moving lines, and a calm word when it runs long.
  async function aiReply(c, lenh, kind) {
    if (_aiBusy) return;
    // In the "Message privately" composer the A.I. writes that private message (server: `private_to`), and its text
    // fills the box instead of becoming the thread's draft, whose Send would answer publicly under the comment.
    var priv = kind === "ask" ? privOn(c) : null;
    var boxAt = boxKeyOf(c);      // the box this ask came from: its answer lands there, even if another box shows now
    _aiBusy = kind;
    _actNote = null;
    _aiWork = { stage: "", start: Date.now(), order: lenh || "", conv: c.id };
    startAiTick();
    veThread();
    var d = {}, loi = "";
    try {
      var body = { mode: "draft", instruction: lenh || "", stream: "1" };
      if (priv) body.private_to = priv.cid;
      var r = await fetch("/conversations/" + c.id + "/ai-reply", { method: "POST", body: fd(body) });
      var res = await readAiStream(r, function (ev) {
        if (ev.type === "stage" && _aiWork && ev.stage) { _aiWork.stage = String(ev.stage); paintAiWork(); }
      });
      d = res.body || {};
      if (res.status !== 200 || d.ok === false) loi = (d && d.error) || window.t(res.lost ? "ib.aiw_lost" : "cb.loi_ma", { ma: res.status });
    } catch (e) { loi = e.message; }
    stopAiTick();
    _aiBusy = "";
    if (!loi && !d.silent) {
      var ta = kind === "ask" && _host && _host.querySelector(".ht-thread .ib-cin textarea");
      var same = !!(ta && ta.getAttribute("data-box") === boxAt);
      if (d.private) {
        // Still the same private composer (the owner may have closed it or moved on meanwhile): the words go in the box;
        // otherwise they wait for that box and show when the owner opens it again.
        if (same && privOn(c) && _conv && _conv.id === c.id) { ta.value = String(d.text || ""); ta.focus(); }
        else if (kind === "ask") _boxText[boxAt] = String(d.text || "");
      } else {
        _draftEdit = null;
        // The order typed in the box was used: clear THAT box, never the one the owner switched to meanwhile.
        if (same) ta.value = "";
        else if (kind === "ask") delete _boxText[boxAt];
      }
    }
    _actNote = loi ? { text: window.t("ht.act_fail", { err: loi }), err: true } : d.silent ? { text: window.t("ib.ai_silent"), err: false } : null;
    refreshChat();
  }

  // The streamed answer of /ai-reply (stream=1): `data:` lines of {type: "stage"} while it works, then one {type: "done",
  // status, body}. Returns {status, body, lost}; `lost` = the stream ended without its answer (the connection dropped,
  // the draft may still land with the next refresh). A server without streaming answers plain JSON: read that as is.
  async function readAiStream(r, onEvent) {
    var ct = (r.headers && r.headers.get("content-type")) || "";
    if (ct.indexOf("text/event-stream") < 0 || !r.body || !r.body.getReader) {
      var d = {};
      try { d = await r.json(); } catch (e) { d = {}; }
      return { status: r.status, body: d, lost: false };
    }
    var rd = r.body.getReader(), dec = new TextDecoder(), buf = "", fin = null;
    var take = function (block) {
      if (block.indexOf("data: ") !== 0) return;
      var ev;
      try { ev = JSON.parse(block.slice(6)); } catch (e) { return; }
      if (ev && ev.type === "done") fin = ev;
      else if (ev) { try { onEvent(ev); } catch (e) { /* a paint error must not end the read */ } }
    };
    for (;;) {
      var x = await rd.read();
      if (x.done) break;
      buf += dec.decode(x.value, { stream: true });
      var i;
      while ((i = buf.indexOf("\n\n")) >= 0) { take(buf.slice(0, i)); buf = buf.slice(i + 2); }
    }
    if (buf.trim()) take(buf.trim());
    return fin ? { status: Number(fin.status) || 200, body: fin.body || {}, lost: false } : { status: 0, body: {}, lost: true };
  }

  // What the "A.I. is writing" box shows now. Before the server's first stage arrives it is "reading the chat".
  var AI_STAGES = { read: "ib.aiw_read", docs: "ib.aiw_docs", image: "ib.aiw_image", think: "ib.aiw_think",
    tool: "ib.aiw_tool", write: "ib.aiw_write", send: "ib.aiw_send" };
  var AI_SLOW_S = 25;     // past this the box adds a calm "taking a little longer, still writing"
  function aiWorkView() {
    var w = _aiWork || { stage: "", start: Date.now(), order: "" };
    var s = Math.max(0, Math.floor((Date.now() - w.start) / 1000));
    return { stage: window.t(AI_STAGES[w.stage || "read"] || "ib.aiw_think"), secs: window.t("ib.aiw_secs", { n: s }),
      slow: s >= AI_SLOW_S, order: w.order || "" };
  }
  // Repaint only the box's moving parts, never the thread: the owner may be typing in the reply box meanwhile.
  function paintAiWork() {
    var box = _host && _host.querySelector(".ht-thread .ib-aiw");
    if (!box) return;
    var v = aiWorkView();
    var st = box.querySelector(".ib-aiw-st"), sc = box.querySelector(".ib-aiw-s"), sl = box.querySelector(".ib-aiw-slow");
    if (st && st.textContent !== v.stage) st.textContent = v.stage;
    if (sc) sc.textContent = v.secs;
    if (sl) sl.hidden = !v.slow;
  }
  function startAiTick() { if (_aiTick) clearInterval(_aiTick); _aiTick = setInterval(paintAiWork, 1000); }
  function stopAiTick() { if (_aiTick) clearInterval(_aiTick); _aiTick = null; _aiWork = null; }

  async function sendDraft(c) {
    var t = _host && _host.querySelector(".ht-thread .ib-draft-t");
    var txt = t ? t.value.trim() : "";
    if (!txt || _aiBusy) return;
    var lc = _host.querySelector(".ht-thread .ib-dr-learn-c"), ll = _host.querySelector(".ht-thread .ib-dr-learn");
    var learn = lc && ll && !ll.hidden && lc.checked ? "1" : "0";
    _aiBusy = "send";
    veThread();
    try {
      var r = await api("/conversations/" + c.id + "/draft", { method: "POST", body: fd({ action: "send", text: txt, learn: learn }) });
      _draftEdit = null; _draftLearn = null; _actNote = null;
      if (r && r.learned) toast(window.t("ib.t_learned"));
    } catch (e) { _actNote = { text: window.t("ht.act_fail", { err: e.message }), err: true }; }
    _aiBusy = "";
    refreshChat();
  }

  // Dropping a draft keeps the order that made it: it goes back into an empty composer, so the owner can adjust it and
  // ask again instead of typing it all over (2026-12-01). Text already in the composer is never overwritten.
  async function dropDraft(c) {
    if (_aiBusy) return;
    var order = String(((c && c.draft) || {}).instruction || "").trim();
    try { await api("/conversations/" + c.id + "/draft", { method: "POST", body: fd({ action: "discard" }) }); }
    catch (e) { setNote(window.t("ht.act_fail", { err: e.message }), true); return; }
    _draftEdit = null;
    var ta = order && replyBox();
    if (ta && !ta.value.trim()) {
      ta.value = order;
      ta.dispatchEvent(new Event("input", { bubbles: true }));
      try { ta.focus(); ta.setSelectionRange(order.length, order.length); } catch (_) { /* focus is a courtesy */ }
    }
    toast(window.t("ib.t_dropped"));
    refreshChat();
  }

  // "Ask the A.I. to answer this message" under a message the bot stayed silent on: it answers and the reply is sent.
  async function askNow(c) {
    if (_aiBusy) return;
    var boxAt = boxKeyOf(c);      // the chat's public box: a failed send's words go back there, not to a box shown later
    _aiBusy = "now";
    veThread();
    var d = {}, loi = "";
    try {
      var r = await fetch("/conversations/" + c.id + "/ai-reply", { method: "POST", body: fd({ mode: "send" }) });
      try { d = await r.json(); } catch (e) { d = {}; }
      if (!r.ok || d.ok === false) loi = (d && d.error) || window.t("cb.loi_ma", { ma: r.status });
    } catch (e) { loi = e.message; }
    _aiBusy = "";
    _actNote = loi ? { text: window.t(d.text ? "ht.act_send_failed" : "ht.act_fail", { err: loi }), err: true }
      : d.silent ? { text: window.t("ib.ai_silent"), err: false } : null;
    if (loi && d.text) {
      var ta = _host && _host.querySelector(".ht-thread .ib-cin textarea");
      if (ta && ta.getAttribute("data-box") === boxAt) ta.value = d.text; else _boxText[boxAt] = String(d.text);
    }
    else if (!loi && !d.silent) toast(window.t(d.taught ? "ib.t_sent_taught" : "ib.t_sent"));
    refreshChat();
  }

  // "Bot im: lý do" ngay dưới tin khách cuối, lấy từ nhật ký bộ phán xử, khỏi phải mở menu Bộ phán xử để hỏi vì sao. When the
  // A.I. may answer here and the customer's message is still the last one, one tap asks it to answer that message now.
  function renderSilenceLine(c) {
    var s = _silence;
    if (!s || !c.bot_id) return "";
    var RP = window.JavisReplyPolicy;
    var lyDo = s.code ? (RP ? RP.codeLabel(s.code) : s.code) : (s.reason || "");
    if (!lyDo) return "";
    var diem = (s.score == null) ? "" : " (" + Number(s.score).toFixed(2) +
      (s.threshold != null ? " / " + Number(s.threshold).toFixed(2) : "") + ")";
    var last = _msgs[_msgs.length - 1];
    var canAsk = c.ai_allowed && modeOf(c) === "ai" && _running && last && last.sender_type === "customer";
    return '<div class="ht-silent">' + ic("info") + ' <span>' + esc(window.t("ht.silent", { why: lyDo + diem })) + '</span>' +
      (RP ? ' <button type="button" class="ht-silent-why">' + esc(window.t("ht.silent_why")) + '</button>' : "") +
      (canAsk ? ' <button type="button" class="ib-silent-ask"' + (_aiBusy ? " disabled" : "") + '>' + (_aiBusy === "now" ? spin() + " " : "") +
        esc(window.t(_aiBusy === "now" ? "ib.ai_busy" : "ib.ask_ai_now")) + '</button>' : "") + '</div>';
  }

  // ---------------------------------------------------------------- Mic: speak, the words land in the reply box
  // Same engine as the team chat (dictate.js): live text while speaking, nothing is sent by itself. The owner reads
  // the words, fixes them, then presses Send (or A.I. draft, where the words are the instruction).
  function dictOn(c) { return !!(_dict && _dictState !== "idle" && c && c.id === _dictConv); }

  // Enter while recording stops and sends in one press, like the main chat (owner 2026-11-05). Pressing the mic redraws
  // it, so the focus falls back to the page and the reply box's own Enter never runs: listen on the document instead.
  var _dictKeys = false;
  function watchDictEnter() {
    if (_dictKeys) return;
    _dictKeys = true;
    document.addEventListener("keydown", function (e) {
      if (!_conv || !dictOn(_conv) || _chon !== _dictConv) return;
      var A = window.JavisActs;
      var send = A ? A.enterSends(e, false) : e.key === "Enter" && !e.shiftKey && !e.isComposing;
      if (!send) return;
      var tg = e.target, tag = String((tg && tg.tagName) || "").toUpperCase();
      var ok = !tg || tag === "BODY" || tag === "HTML" || tg === replyBox()
        || !!(tg.classList && tg.classList.contains("ib-mic"));
      if (!ok) return;
      e.preventDefault(); e.stopPropagation();
      gui(_conv);
    }, true);
  }

  function micHtml(c) {
    var st = dictOn(c) ? _dictState : "idle";
    var lab = window.t(st === "idle" ? "ib.mic" : st === "transcribing" ? "ib.mic_busy" : "ib.mic_stop");
    return '<button type="button" class="s-btn-ghost ib-mic' + (st !== "idle" ? " is-rec" : "") + '" aria-pressed="' +
      (st === "listening" ? "true" : "false") + '" title="' + esc(lab) + '" aria-label="' + esc(lab) + '"' +
      (st === "transcribing" ? " disabled" : "") + '>' +
      (st === "idle" ? ic("mic") : st === "transcribing" ? spin() : ic("square")) + '</button>';
  }

  function replyBox() { return _host && _host.querySelector(".ht-thread .ib-cin textarea"); }

  function paintMic() {
    var b = _host && _host.querySelector(".ht-thread .ib-mic");
    if (b && _conv) b.outerHTML = micHtml(_conv);
    var nb = _host && _host.querySelector(".ht-thread .ib-mic");
    if (nb && _conv) { var c = _conv; nb.onclick = function () { toggleMic(c); }; }
    var ta = replyBox();
    if (ta) ta.readOnly = dictOn(_conv);
  }

  function touchOnly() {
    try { return !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches); } catch (e) { return false; }
  }

  // The last messages of the open chat, for the rewrite at the end of a dictation (dictate.js polish).
  function dictContext() {
    var D = window.JavisDictate;
    var m = _host && _host.querySelector(".ht-thread .ht-msgs");
    return D && D.recentMessages ? D.recentMessages(m, ".ht-msg:not(.ht-react) .ht-bubble", 4) : [];
  }

  function toggleMic(c) {
    var D = window.JavisDictate;
    if (!D) { setNote(window.t("dict.unsupported"), true); return; }
    if (_dict && _dictState === "listening") { _dict.stop(); return; }
    if (_dict && _dictState !== "idle") return;
    var ta = replyBox();
    // A phone would keep the keyboard up over the words; put it away while listening (see composer-dictate.js, 0.409.0).
    if (ta && touchOnly() && document.activeElement === ta) { try { ta.blur(); } catch (e) { /* ignore */ } }
    _dictBase = ta ? ta.value : "";
    _dictHeard = "";
    _dictConv = c.id;
    _dictSend = false;
    if (_actNote) setNote("");
    // A computer shows the words in the box while speaking (owner, 2026-11-06: in the chat box, not a bubble above); a
    // phone keeps them for the end. When the recording ends the main brain rewrites the sentence in context and that is
    // what lands, or is sent (see composer-dictate.js).
    var forConv = c.id;
    var live = !(D.isPhoneUA && D.isPhoneUA());
    var dict = D.create({
      context: dictContext,
      onText: function (text, final) {
        if (_dict !== dict) return;
        _dictHeard = String(text || "");
        if (final || !live || _dictState !== "listening" || _chon !== forConv) return;
        var box = replyBox();
        if (box) {
          box.value = D.joinText(_dictBase, _dictHeard);
          box.style.height = "auto"; box.style.height = box.scrollHeight + "px";
          box.scrollTop = box.scrollHeight;
        }
      },
      onState: function (st) {
        if (_dict !== dict) return;
        var was = _dictState;
        _dictState = st;
        if (st === "idle") _dict = null;
        paintMic();
        if (st !== "idle" || was === "idle") return;
        var send = _dictSend, heard = _dictHeard;
        _dictSend = false; _dictHeard = "";
        if (_chon !== _dictConv || !_conv) return;
        var box = replyBox();
        if (box && heard) {
          box.value = D.joinText(_dictBase, heard);
          box.style.height = "auto"; box.style.height = box.scrollHeight + "px";
          box.scrollTop = box.scrollHeight;
        }
        if (send) { gui(_conv); return; }
        if (box && !touchOnly()) { try { box.focus(); box.setSelectionRange(box.value.length, box.value.length); } catch (e) { /* ignore */ } }
      },
      onError: function (code) {
        var ios = D.isIOS && D.isIOS();
        setNote(window.t(code === "denied" ? (ios ? "dict.denied_ios" : "dict.denied")
          : code === "service" ? (ios ? "dict.service_ios" : "dict.service") : code === "unsupported" ? "dict.unsupported"
          : code === "nothing" ? (D.nothingKey ? D.nothingKey() : "dict.nothing") : "dict.failed"), true);
      }
    });
    _dict = dict;
    _dictState = "listening";
    watchDictEnter();
    paintMic();
    dict.start();
  }

  // Another chat opened or the page closed: drop the recording, its words belong to the chat it started in.
  function dropMic() {
    if (!_dict) return;
    var d = _dict;
    _dict = null; _dictState = "idle"; _dictSend = false; _dictHeard = "";
    try { d.cancel(); } catch (e) { /* ignore */ }
  }

  // Ô trả lời khách: Gửi (gửi nguyên văn) và A.I. trả lời (chữ trong ô là lệnh cho A.I.). Nói rõ trước khi bấm gửi: gửi từ đây
  // là TIẾP QUẢN (bot đang trực sẽ im ở cuộc này), và với kênh tài khoản cá nhân thì tin đi dưới tên chính bạn.
  // The + button (2026-11-24): pick images or files, see them above the box, Send sends them with the typed words as
  // the caption of the first one. A Facebook comment takes an image, an Instagram comment and a private reply nothing.
  function fileMode(c, priv) {
    var k = chatKind(c);
    if (priv || k === "igc" || k === "thc" || !nangLuc(c.channel, "gui_file")) return "";
    return k === "fbc" ? "image" : "any";
  }
  function pendingFiles(c) { return (c && _files[c.id]) || []; }
  function filesHtml(c) {
    var ds = pendingFiles(c);
    if (!ds.length) return "";
    return '<div class="ib-files">' + ds.map(function (f, i) {
      var img = /^image\//.test(f.file.type || "") && f.url;
      return '<span class="ib-file" title="' + esc(f.file.name) + '">' +
        (img ? '<img src="' + esc(f.url) + '" alt="">' : '<span class="ib-file-ico">' + ic("paperclip") + '</span><span class="ib-file-n">' + esc(f.file.name) + '</span>') +
        '<button type="button" class="ib-file-x" data-i="' + i + '" aria-label="' + esc(window.t("ht.file_remove")) + '">' + ic("x") + '</button></span>';
    }).join("") + '</div>';
  }
  // ───── #2158: paste and drop into the reply box, as in the main chat and Teams ─────
  // The main chat listens for paste on the whole document and for drop on the whole window, so before this a picture
  // pasted or dropped here went into the hidden main chat. The box is marked data-localdrop and stops the event, and the
  // main chat now also ignores files while it is off screen (app.js mainChatOnScreen). Only where the + button is shown;
  // a Facebook comment thread keeps pictures only, like its + button.
  // Copy the bytes while the event runs: a phone only lets a page read a pasted or dropped file then (teams.js grabFile).
  function grabFile(f) {
    var read;
    try { read = f.arrayBuffer(); } catch (e) { return Promise.resolve(f); }
    return Promise.resolve(read).then(function (buf) {
      return buf && buf.byteLength
        ? new File([buf], f.name || "pasted.png", { type: f.type || "application/octet-stream", lastModified: f.lastModified || Date.now() })
        : f;
    }).catch(function () { return f; });
  }
  function takeFiles(c, list) {
    var fm = fileMode(c, privOn(c)), skipped = [];
    var files = Array.prototype.filter.call(list || [], function (f) {
      var ok = fm === "any" || (fm === "image" && /^image\//.test(f.type || ""));
      if (!ok && fm === "image") skipped.push(f.name || "file");
      return ok;
    });
    if (skipped.length) alert(window.t("ht.file_img_only", { ten: skipped.join(", ") }));
    if (files.length) Promise.all(files.map(grabFile)).then(function (got) { addFiles(c, got); });
  }
  function hasFiles(e) {
    return !!(e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], "Files") >= 0);
  }
  function wireFileDrop(c, compose) {
    if (!compose) return;
    compose.setAttribute("data-localdrop", "");
    compose.onpaste = function (e) {
      var cd = e.clipboardData, files = [];
      Array.prototype.forEach.call((cd && cd.items) || [], function (it) {
        if (it.kind === "file") { var f = it.getAsFile(); if (f) files.push(f); }
      });
      if (!files.length) return;          // text pastes as usual
      e.preventDefault(); e.stopPropagation();
      takeFiles(c, files);
    };
    var depth = 0;
    compose.ondragenter = function (e) { if (hasFiles(e)) { depth++; compose.classList.add("is-drop"); } };
    compose.ondragover = function (e) { if (hasFiles(e)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } };
    compose.ondragleave = function () { if (--depth <= 0) { depth = 0; compose.classList.remove("is-drop"); } };
    compose.ondrop = function (e) {
      depth = 0; compose.classList.remove("is-drop");
      if (!hasFiles(e)) return;
      e.preventDefault(); e.stopPropagation();
      takeFiles(c, e.dataTransfer.files);
    };
  }
  function addFiles(c, list) {
    var ds = _files[c.id] || (_files[c.id] = []);
    var big = [];
    Array.prototype.forEach.call(list || [], function (f) {
      if (f.size > MAX_FILE) { big.push(f.name); return; }
      ds.push({ file: f, url: /^image\//.test(f.type || "") && window.URL && URL.createObjectURL ? URL.createObjectURL(f) : "" });
    });
    if (big.length) alert(window.t("ht.file_big", { ten: big.join(", "), mb: MAX_FILE / 1048576 }));
    _dauVetTin = "";
    veThread();
  }
  function dropFile(c, i) {
    var ds = _files[c.id] || [];
    var f = ds.splice(i, 1)[0];
    if (f && f.url && window.URL && URL.revokeObjectURL) URL.revokeObjectURL(f.url);
    if (!ds.length) delete _files[c.id];
    veThread();
  }
  function veCompose(c) {
    var V = window.JavisInboxV5, k = kenhCua(c.channel), t = window.t;
    var laBot = !!c.bot_id;
    var draft = c.draft && String(c.draft.text || "").trim() ? c.draft : null;
    // On a personal account the message goes out under the owner's own name: the box says so in its placeholder
    // (0.397.0, the note line above the box took a row of the chat). The "sending takes over" and "example command"
    // notes went (owner, 2026-10-28: a good UI needs no notes).
    var ten = k.kind === "account" ? accLabel(c) || k.nhan : "";
    // "Enter to send" in the placeholder is a computer's hint only: a phone's Enter is a new line.
    var cham = !!(window.JavisActs && window.JavisActs.touchMain && window.JavisActs.touchMain());
    var ph = ten ? t(laBot ? "ib.cin_ph_as_ai" : "ib.cin_ph_as", { ten: ten }) :
      t(laBot ? "ib.cin_ph_ai" : cham ? "ib.cin_ph_touch" : "ht.gui_ph");
    var busy = _aiBusy === "redo" || _aiBusy === "send" ? _aiBusy : "";
    // While the A.I. writes for THIS chat, the live "A.I. is writing" box stands where the draft lands (a Rewrite
    // replaces the old draft with it: the new one takes its place anyway).
    var writing = (_aiBusy === "ask" || _aiBusy === "redo") && _aiWork && _aiWork.conv === c.id;
    var priv = privOn(c), rep = replyOn(c);
    // A private message being suggested lands in the box, not in the thread's draft: hide that draft meanwhile.
    if (priv) draft = null;
    if (priv) ph = t("ht.priv_ph");
    else if (rep) ph = t("ht.cmt_reply_ph", { name: rep.name || t("ht.cmt_someone") });
    var fm = fileMode(c, priv);
    return '<div class="ht-compose' + (draft || writing ? " has-draft" : "") + '">' + noteHtml() +
      (priv ? "" : cmtTargetHtml(c, rep)) +
      '<div class="ib-cbox">' +
      (writing && V ? V.workingHtml(aiWorkView(), ic) : draft && V ? V.draftHtml(draft, busy || (_aiBusy ? "x" : ""), ic) : "") +
      filesHtml(c) +
      '<div class="ib-cin">' +
        '<textarea rows="1" placeholder="' + esc(ph) + '" aria-label="' + esc(t("ib.cin_aria")) + '" data-box="' + esc(boxKeyOf(c)) + '"></textarea>' +
        micHtml(c) +
        (fm ? '<button type="button" class="s-btn-ghost ib-plus" title="' + esc(t(fm === "image" ? "ht.file_add_img" : "ht.file_add")) +
          '" aria-label="' + esc(t(fm === "image" ? "ht.file_add_img" : "ht.file_add")) + '">' + ic("plus") + '</button>' +
          '<input type="file" class="ib-plus-in" hidden multiple' + (fm === "image" ? ' accept="image/*"' : "") + '>' : "") +
        // Icons only, the name on hover (owner, 2026-11-27: "chỉ cần giữ icon thôi ... hover vào thì hiển thị"), like
        // the send button of the main chat and of Teams. The aria-label keeps the name for screen readers.
        // Also in the "Message privately" composer (owner 2026-11-30: the button had gone there): the A.I. writes the
        // private message and it lands in this box, sent through the private path like typed words.
        (laBot ? '<button type="button" class="s-btn-ghost ib-ask ib-icon-btn"' + (_aiBusy ? " disabled" : "") + ' title="' +
          esc(_aiBusy === "ask" ? t("ib.ai_busy") : t("ib.ai_reply") + ": " + t(priv ? "ht.priv_ai_t" : "ib.ai_reply_t")) + '" aria-label="' + esc(t(_aiBusy === "ask" ? "ib.ai_busy" : "ib.ai_reply")) + '">' +
          (_aiBusy === "ask" ? spin() : ic("sparkles")) + '</button>' : "") +
        '<button type="button" class="s-btn ht-send ib-icon-btn" title="' + esc(t("ht.gui")) + '" aria-label="' + esc(t("ht.gui")) + '">' + ic("send") + '</button>' +
      '</div></div>' +
    '</div>';
  }

  // What the composer of a comment thread is aimed at (2026-11-30): nothing (an answer under the thread), one comment
  // (Reply on that comment), or the private first message to one commenter ("Message privately" before any private
  // chat exists). Replaces the old Public / Private switch: a private message now lives in the private chat.
  function privOn(c) { return !!(c && _privFor && _privFor.conv === c.id && canPrivate(c)) ? _privFor : null; }
  function replyOn(c) { return !!(c && _cmtReply && _cmtReply.conv === c.id && isComment(c)) ? _cmtReply : null; }
  function dmLogo(c, size) {
    return isInstagram(c) ? ((window.Icons && Icons.kenh) ? Icons.kenh("instagram", { size: size }) : "") : logoKenh("messenger", size);
  }
  function cmtQuote(text) {
    var q = String(text || "").replace(/\s+/g, " ").trim();
    return q.length > 70 ? q.slice(0, 69) + "…" : q;
  }
  // The line over the box while a Reply is aimed at one comment.
  function cmtTargetHtml(c, rep) {
    var t = window.t;
    if (!rep) return "";
    var who = '<b>' + esc(rep.name || t("ht.cmt_someone")) + '</b>';
    var parts = esc(t("ht.cmt_reply_to", { name: "\u0001" })).split("\u0001");
    var q = cmtQuote(rep.text);
    return '<div class="ht-cmt-target">' + ic("reply") +
      '<span class="ht-cmt-tt">' + parts[0] + who + (parts[1] || "") + (q ? ' <i>“' + esc(q) + '”</i>' : "") + '</span>' +
      '<button type="button" class="s-btn-ghost ht-cmt-x" aria-label="' + esc(t("common.close")) + '" title="' + esc(t("common.close")) + '">' +
        ic("x") + '</button></div>';
  }

  // "Message privately" with no private chat yet (2026-11-30, second pass): the chat pane turns into the private chat
  // with that person instead of a line over the comment's reply box, so it reads apart from the public answers and
  // says plainly that nothing was sent privately yet (neither by the owner nor by the A.I.). The back arrow returns to
  // the comment thread; the first message goes out from this view's own box and the real chat it opens takes its place.
  function privateViewHtml(c, p) {
    var t = window.t, ig = isInstagram(c);
    var name = p.name || t("ht.cmt_someone");
    var dm = { channel: "messenger", external_chat_id: ig ? "ig:" : "", chat_type: "private" };
    var q = cmtQuote(p.text);
    return '<div class="ht-head ht-priv-head">' +
        '<button type="button" class="s-btn-ghost ht-back" aria-label="' + esc(t("ht.priv_back")) + '" title="' + esc(t("ht.priv_back")) + '">' +
          ic("arrow-left") + '</button>' +
        avatarHtml(dm, name) +
        '<div class="ht-head-text"><span class="ib-hname"><strong>' + esc(name) + '</strong></span>' +
          '<small>' + chipOf(dm) + (accLabel(c) ? ' · ' + esc(accLabel(c)) : "") + '</small></div>' +
        infoBtn() + infoBody(esc(t("ht.priv_how"))) +
      '</div>' +
      '<div class="ht-msgs ht-priv-msgs">' +
        '<div class="ht-priv-from">' + commentLogo("16px", c) +
          '<span>' + esc(t("ht.priv_from", { name: name })) + (q ? ' <i>“' + esc(q) + '”</i>' : "") + '</span></div>' +
        '<div class="ht-empty ht-priv-empty">' + dmLogo(c, "30px") +
          '<b>' + esc(t("ht.priv_none", { name: name })) + '</b>' +
          '<span>' + esc(t("ht.priv_none_d")) + '</span></div>' +
      '</div>';
  }
  function closePrivate() {
    dropMic();
    _privFor = null;
    _dauVetTin = "";
    veThread();
    _back.dong("priv");       // closed on screen: take back its Back entry
  }

  // The private chat a comment's "Message privately" opens: the existing one, else the private chat view (its first
  // message is written there).
  async function cmtPrivate(c, mid) {
    var m = _msgs.filter(function (x) { return String(x.id) === String(mid); })[0];
    if (!m || !c) return;
    var cid = String(m.external_message_id || "");
    var d;
    try { d = await api("/conversations/" + c.id + "/private-chat?comment_id=" + encodeURIComponent(cid)); }
    catch (e) { toast(window.t("ht.loi_gui") + " " + e.message); return; }
    if (!_conv || _conv.id !== c.id) return;
    if (d && d.dm_conversation_id) { await mo(d.dm_conversation_id); return; }
    if (!d || !d.can_send) { toast(window.t("ht.cmt_priv_used")); return; }
    // A recording still running belongs to the box being left: it stops, so its words never land in the other one.
    dropMic();
    _cmtReply = null;
    _privFor = { conv: c.id, mid: m.id, cid: cid, name: m.sender_name || d.name || "", text: m.text || "" };
    // On a phone the private chat view takes the pane: Back returns to the comment thread, like its arrow.
    _back.mo("priv", function () { if (!threadShown() || !privOn(_conv)) return false; closePrivate(); return true; });
    focusComposer();
  }
  function cmtReply(c, mid) {
    var m = _msgs.filter(function (x) { return String(x.id) === String(mid); })[0];
    if (!m || !c) return;
    _privFor = null;
    _back.dong("priv");
    _cmtReply = { conv: c.id, mid: m.id, cid: String(m.external_message_id || ""), name: m.sender_name || "", text: m.text || "" };
    focusComposer();
  }
  function focusComposer() {
    _dauVetTin = "";
    veThread();
    var t2 = _host && _host.querySelector(".ht-thread .ib-cin textarea");
    if (t2) t2.focus();
  }
  // An old private message written into the comment thread (before 2026-11-30): its line opens the private chat.
  async function cmtOpenOld(c, cid) {
    var d;
    try { d = await api("/conversations/" + c.id + "/private-chat?comment_id=" + encodeURIComponent(cid)); }
    catch (e) { return; }
    if (d && d.dm_conversation_id) await mo(d.dm_conversation_id);
    else toast(window.t("ht.cmt_priv_gone"));
  }

  async function gui(c) {
    if (dictOn(c)) { _dictSend = true; if (_dictState === "listening") _dict.stop(); return; }
    var box = _host.querySelector(".ht-thread");
    var ta = box && box.querySelector(".ib-cin textarea");
    var nut = box && box.querySelector(".ht-send");
    if (!ta || _dangGui) return;
    var txt = ta.value.trim();
    var boxKey = ta.getAttribute("data-box") || "";      // the box these words came from (review: kept aside if left)
    var priv = privOn(c), rep = replyOn(c);
    var ds = fileMode(c, !!priv) ? pendingFiles(c).slice() : [];
    if (!txt && !ds.length) return;
    _dangGui = true;
    ta.disabled = true; if (nut) nut.disabled = true;
    try {
      // Keep the caption pending until delivery, even if it fails after a successful album.
      var album = c.channel === "messenger" && !chatKind(c) && ds.length >= 2 && ds.length <= 30 &&
        ds.every(function (entry) { return /\.(png|jpe?g|gif|webp|bmp)$/i.test(entry.file.name); });
      if (album) {
        var batch = fd({});
        ds.forEach(function (entry) { batch.append("files", entry.file); });
        var delivery = await api("/conversations/" + c.id + "/send-images", { method: "POST", body: batch });
        album = delivery.ok === true;
        if (!album && !delivery.fallback) throw new Error(window.t("ht.loi_gui"));
      }
      while (ds.length) {
        var f = ds[0];
        if (!album) {
          await api("/conversations/" + c.id + "/send-file", { method: "POST", body: fd({ file: f.file, text: txt }) });
          clearSent(boxKey, txt);
          txt = ""; ta.value = "";
        }
        ds.shift();
        var left = _files[c.id] || [];
        if (left[0] === f) { left.shift(); if (f.url && window.URL && URL.revokeObjectURL) URL.revokeObjectURL(f.url); }
        if (!left.length) delete _files[c.id];
      }
      var openDm = 0;
      if (txt && priv) {
        var pr = await api("/conversations/" + c.id + "/private-reply", { method: "POST", body: fd({ text: txt, comment_id: priv.cid }) });
        // One private message per comment; the conversation continues in the private chat it opened.
        _privFor = null;
        openDm = (pr && pr.dm_conversation_id) || 0;
      } else if (txt) {
        await api("/conversations/" + c.id + "/reply", { method: "POST", body: fd(rep ? { text: txt, reply_to: rep.mid } : { text: txt }) });
        _cmtReply = null;
      }
      clearSent(boxKey, txt);
      ta.value = "";
      if (openDm) {
        _dangGui = false;
        ta.disabled = false; if (nut) nut.disabled = false;
        tai(true);
        await mo(openDm);
        return;
      }
    } catch (e) {
      alert(window.t("ht.loi_gui") + " " + e.message);
    }
    _dangGui = false;
    ta.disabled = false; if (nut) nut.disabled = false;
    _dauVetTin = "";
    await taiTin(false);
    tai(true);
    var ta2 = box && box.querySelector(".ib-cin textarea");
    if (ta2) ta2.focus();
  }

  // Zalo send receipt of a bot reply (`conversations.set_zalo_delivery`). "accepted" is absent on purpose: a sent
  // reply shows no line. The reasons are the codes of `conversations.ZALO_DELIVERY_REASONS`, plus "stale".
  var ZALO_RECEIPT = { sending: "ht.zalo_sending", failed: "ht.zalo_failed", unknown: "ht.zalo_unknown",
    cancelled: "ht.zalo_cancelled" };
  // What the bot passed on to another chat with a send tool, and how it went (issue #2164, `send_receipt.take`).
  var SEND_OUTCOME = { sent: "ht.send_sent", failed: "ht.send_failed", unknown: "ht.send_unknown" };
  var ZALO_WHY = { superseded: "ht.zalo_why.superseded", silent: "ht.zalo_why.silent",
    image_unconfirmed: "ht.zalo_why.image_unconfirmed", bot_stopped: "ht.zalo_why.bot_stopped",
    interrupted: "ht.zalo_why.interrupted", stale: "ht.zalo_why.stale" };

  // Names written by older code that say nothing about who it was: an AI reply stored as "Bot" (a draft the owner sent)
  // and a person stored as "Ban"/"You" (the server writes the Vietnamese word, matched here as data, never shown). They
  // fall back to the agent's real name and to "You" respectively.
  var GENERIC_NAMES = { "bot": 1, "b\u1ea1n": 1, "you": 1 };
  function isGenericName(s) { return !s || !!GENERIC_NAMES[String(s).trim().toLowerCase()]; }

  // Who wrote an outgoing message, readable by anyone looking back at the chat (owner, 2026-11-22: show the agent's name
  // on every message the agent wrote, with that agent's own icon). The agent gets its icon (the one the message was sent
  // with, else the chat's bot's, else the AI sparkles), its name and an "AI" tag; a person gets a person icon and their
  // name (the owner's Zalo name, "Staff", or "You").
  function senderName(t) {
    if (t.sender_type === "ai") {
      return !isGenericName(t.sender_name) ? String(t.sender_name)
        : (_conv && _conv.bot_name) || window.t("ht.bot");
    }
    // A reply a staff account sent (its inbox page or its chat's inbox_reply, C6): that person's name, never "You".
    var staff = t.metadata && t.metadata.by_user ? String(t.metadata.by_user) : "";
    if (t.sender_type === "human" && staff) return String(t.sender_name || "").trim() || staff;
    if (t.sender_type === "human") return !isGenericName(t.sender_name) ? String(t.sender_name) : window.t("ht.ban");
    return t.sender_type === "customer" ? (t.sender_name || "") : "";
  }
  function agentIcon(t) {
    var name = (t.metadata && t.metadata.bot_icon) || (_conv && _conv.bot_icon) || "";
    // An icon this dashboard does not ship would draw a "?": the AI sparkles say more.
    var known = name && (!window.Icons || !window.Icons.has || window.Icons.has(name));
    return ic(known ? name : "sparkles");
  }
  function senderHtml(t, side, name) {
    if (side === "bot") {
      return '<span class="ht-who ai" title="' + esc(window.t("ht.who_ai_tip")) + '">' + agentIcon(t) + '<b>' + esc(name) +
        '</b><span class="ht-who-tag">' + esc(window.t("ht.who_ai")) + '</span></span>';
    }
    if (side === "nguoi") {
      return '<span class="ht-who human" title="' + esc(window.t("ht.who_human_tip")) + '">' + ic("user-round") +
        '<b>' + esc(name) + '</b></span>';
    }
    return name ? esc(name) : "";
  }

  // The last message as the list shows it: a bot's Zalo colour marks are not words.
  function lastWords(c) {
    var s = c.last_message || "";
    return window.JavisZaloStyle ? window.JavisZaloStyle.plain(s) : s;
  }

  // One message of the open chat. `side` is the CSS class of the row (khach = customer, bot = AI agent, nguoi = a person
  // of the business, hethong = system); those class names are a CSS contract shared with every inbox stylesheet.
  function renderMessage(t) {
    var side = t.sender_type === "customer" ? "khach" : t.sender_type === "ai" ? "bot"
             : t.sender_type === "human" ? "nguoi" : "hethong";
    var event = side === "hethong" && t.metadata && t.metadata.zalo_event;
    if (event === "delete" || event === "delete_local" || event === "recall") {
      var notice = event === "recall" ? window.t("ht.zalo_recall")
        : event === "delete_local" ? window.t("ht.zalo_delete_local") : window.t("ht.zalo_delete");
      return '<div class="ht-msg hethong ht-zalo-notice"><span>' + esc(notice) +
        ' <span class="ht-notice-time">· ' + esc(gio(t.created_at)) + '</span></span></div>';
    }
    var who = senderName(t);
    var recalled = !!(t.metadata && t.metadata.recalled);
    if (t.message_type === "reaction") return renderReaction(t, side, who);
    var body;
    // Photos and files (0.171.0, ht-media.js): a photo shows inside the bubble, a file becomes a card to download. Only
    // the customer's real caption comes with it; the "downloaded to: <server path>" line and bare image links are hidden.
    // Owner, 2026-10-25: a photo the owner (or the bot) sends must show as a photo too, so they can check what went out;
    // it used to read "image https://...zdn.vn/....jpg". Any non-text message goes through the same parser.
    var wantMedia = t.sender_type === "customer" || (t.message_type && t.message_type !== "text");
    var media = (wantMedia && !recalled && window.JavisHtMedia) ? window.JavisHtMedia.phanTich(t, t.conversation_id) : null;
    var hasMedia = !!(media && (media.anh || media.file || media.label || media.items));
    if (recalled) {
      body = '<em class="ht-recalled">' + esc(window.t("ht.zalo_recall")) + "</em>";
    } else if (hasMedia) {
      body = window.JavisHtMedia.html(media, esc, ic, window.t) + (media.chu ? '<div class="ht-chu-thich">' + esc(media.chu) + '</div>' : "");
    } else if (t.sender_type === "ai" && window.mdToHtml) {
      try {
        body = window.mdToHtml(t.text || "", "", { chat: true });
        if (window.JavisZaloStyle) body = window.JavisZaloStyle.html(body);
      } catch (e) { body = esc(t.text || ""); }
    } else {
      body = esc(t.text || "");
    }
    var typeTag = (t.message_type && t.message_type !== "text" && !hasMedia)
      ? '<span class="ht-loai">' + ic(t.message_type === "image" ? "image" : t.message_type === "audio" ? "mic" : "paperclip") +
        ' ' + esc(t.message_type) + '</span>' : "";
    var errorHtml = t.metadata && t.metadata.loi
      ? '<div class="ht-msg-loi">' + ic("triangle-alert") + ' ' + esc(t.metadata.loi) + '</div>' : "";
    // A bot answer in the inbox is not proof of successful Zalo transmission: the receipt comes from the transport's
    // result, not the model output. A reply that went out shows nothing (the normal case needs no line); only one
    // still going out, not sent, or of unknown outcome says so, with the reason.
    var delivery = t.sender_type === "ai" && t.metadata && t.metadata.zalo_delivery;
    var deliveryHtml = "";
    if (delivery && ZALO_RECEIPT[delivery.state]) {
      var why = ZALO_WHY[delivery.reason] ? window.t(ZALO_WHY[delivery.reason]) : (delivery.error || "");
      var bad = delivery.state === "failed" || delivery.state === "unknown";
      deliveryHtml = '<div class="' + (bad ? "ht-msg-loi" : "ht-msg-h") + '">' + (bad ? ic("triangle-alert") + ' ' : '') +
        esc(window.t(ZALO_RECEIPT[delivery.state])) + (why ? ' · ' + esc(why) : '') + '</div>';
    }
    // On the bot's reply, or on the customer's message when the turn ended without one (a silent hand-off).
    var sends = t.metadata && t.metadata.sends;
    (Array.isArray(sends) ? sends : []).forEach(function (s) {
      if (!s || !SEND_OUTCOME[s.status]) return;
      var ok = s.status === "sent", note = ok ? s.message_id : s.reason;
      deliveryHtml += '<div class="' + (ok ? "ht-msg-h" : "ht-msg-loi") + '">' + ic(ok ? "send" : "triangle-alert") + ' ' +
        esc(window.t(SEND_OUTCOME[s.status], { to: s.to || s.tool || "?" })) + (note ? ' · ' + esc(note) : '') + '</div>';
    });
    if (t.metadata && t.metadata.private_reply_to) {
      // Before 2026-11-30 a private message was also written into the comment thread: now one line that opens the
      // private chat, where the message really lives.
      var ig = isInstagram(_conv);
      return '<div class="ht-msg hethong ht-priv-old"><button type="button" class="ht-priv-open" data-cmt-open="' + esc(t.metadata.private_reply_to) + '">' +
        (ig ? badgeOf({ channel: "messenger", external_chat_id: "ig:" }, "14px") : logoKenh("messenger", "14px")) +
        '<span>' + esc(window.t(ig ? "ht.priv_sent_ig" : "ht.priv_sent")) + ': “' + esc(cmtQuote(t.text)) + '”</span>' +
        '<b>' + esc(window.t("ht.cmt_priv_open")) + '</b></button></div>';
    }
    if (t.metadata && t.metadata.reply_to_comment) {
      typeTag = '<span class="ht-loai ht-reply-tag">' + ic("reply") + ' ' +
        esc(window.t("ht.cmt_replied_to", { name: t.metadata.reply_to_name || window.t("ht.cmt_someone") })) + '</span>' + typeTag;
    }
    // Who and when go under the bubble (0.397.0). A private chat's customer is named in the head already, so only a
    // group shows who wrote each message. A comment thread is many people (2026-11-30): each comment shows its writer.
    var cmtThread = !!(_conv && isComment(_conv));
    if (side === "khach" && _conv && _conv.chat_type !== "group" && !cmtThread) who = "";
    var whoHtml = senderHtml(t, side, who);
    // Pinned messages (2026-11-24): the pin sits after the time, always shown on a pinned message (a tap unpins it),
    // on hover or keyboard focus on the others.
    var pinnable = !!t.id && side !== "hethong";
    var pinned = pinnable && _pins.some(function (p) { return p.message_id === t.id; });
    return '<div class="ht-msg ' + side + (pinned ? " pinned" : "") + '"' + (pinnable ? ' data-mid="' + esc(t.id) + '"' : "") + '>' +
      '<div class="ht-bubble">' + typeTag + body + '</div>' + errorHtml + deliveryHtml +
      '<div class="ht-msg-h">' + whoHtml + (whoHtml ? ' · ' : '') + esc(gio(t.created_at)) + (pinnable ? msgPinBtn(t.id, pinned) : "") + '</div>' +
      (cmtThread && side === "khach" ? cmtActsHtml(t) : "") +
    '</div>';
  }

  // Under each customer comment of a comment thread (2026-11-30): Reply (the answer goes under that comment) and, on
  // Facebook and Instagram, Message privately (opens the private chat with that person, or starts it).
  function cmtActsHtml(t) {
    if (!t.id || !t.external_message_id) return "";
    var tr = window.t, md = t.metadata || {};
    var html = '<div class="ht-cmt-acts"><button type="button" class="ht-cmt-act" data-cmt-reply="' + esc(t.id) + '">' + ic("reply") +
      '<span>' + esc(tr("ht.cmt_reply")) + '</span></button>';
    if (canPrivate(_conv)) {
      var has = !!(md.private_dm || md.private_sent);
      html += '<button type="button" class="ht-cmt-act" data-cmt-priv="' + esc(t.id) + '">' + dmLogo(_conv, "15px") +
        '<span>' + esc(tr(has ? "ht.cmt_priv_open" : "ht.priv_private")) + '</span></button>';
    }
    return html + '</div>';
  }

  // A drawn reaction or reply without the words of a message that was recalled (`taken`: its channel ids).
  function withoutQuote(m, taken) {
    var md = m.metadata || {}, r = md.reaction, q = md.replyTo;
    if (r && taken[r.target_msg_id]) return Object.assign({}, m, { metadata: Object.assign({}, md, { reaction: Object.assign({}, r, { target_text: "" }) }) });
    if (q && taken[q.msgId]) return Object.assign({}, m, { metadata: Object.assign({}, md, { replyTo: Object.assign({}, q, { text: window.t("ht.zalo_recall") }) }) });
    return m;
  }

  // An emoji reaction (0.334.0): one small line beside the side that reacted, the emoji and what it was put on, instead
  // of a bubble that would read as something they wrote.
  function renderReaction(t, side, name) {
    var r = (t.metadata && t.metadata.reaction) || {};
    var emoji = r.emoji || r.code || "";
    var quote = String(r.target_text || "").replace(/\s+/g, " ").trim();
    if (quote.length > 80) quote = quote.slice(0, 79) + "…";
    // Who reacted follows the side it came from (owner, 2026-10-28: a customer's heart read as the bot's). A customer
    // reaction often has no sender name: a one-to-one chat is named after that customer; a group says "Customer".
    var c = _conv || {};
    var who = name || (side === "khach" ? (c.chat_type !== "group" && (c.customer_name || c.title)) || window.t("ht.react_cust")
                       : side === "nguoi" ? window.t("ht.ban") : window.t("ht.bot"));
    var line = r.removed ? window.t("ht.react_off", { who: who })
             : quote ? window.t("ht.react_on", { who: who, quote: "“" + quote + "”" })
             : window.t("ht.react_any", { who: who });
    return '<div class="ht-msg ht-react ' + side + (r.removed ? " off" : "") + '">' +
      '<div class="ht-react-row"><span class="ht-react-emoji">' + esc(emoji) + '</span>' +
      '<span class="ht-react-txt">' + esc(line) + ' · ' + esc(gio(t.created_at)) + '</span></div>' +
    '</div>';
  }

  // ---------------------------------------------------------------- the account card (Channels tab)
  var TT_TK = {
    running: ["ht.tk_dang_chay", "ok"], starting: ["ht.tk_khoi_dong", "wait"],
    error: ["ht.tk_loi", "err"], off: ["ht.tk_tat", "off"], chua_gan: ["ht.tk_chua_gan", "off"],
  };

  // Ô chọn brain cho tài khoản. Danh sách đổ từ CHÍNH ô chọn brain của app (#graphSource),
  // không gọi /brains riêng: `currentBrainPath()` sinh giá trị từ ô đó, nên lấy chỗ khác là
  // hai không gian khoá khác nhau và lưu xong tài khoản rơi vào một brain không ai mở được.
  function veChonBrain(sel, cur) {
    if (!sel) return;
    var ds = dsBrain();
    // Brain đang gán mà không còn trong danh sách (đã xoá, đã đổi tên): VẪN bày ra và chọn
    // sẵn, để bấm Lưu không âm thầm chuyển tài khoản sang brain khác.
    if (cur && !ds.some(function (x) { return x.v === cur; })) ds.push({ v: cur, ten: cur });
    sel.innerHTML = '<option value="">' + esc(window.t("ht.brain_chua_gan")) + '</option>' +
      ds.map(function (x) {
        return '<option value="' + esc(x.v) + '"' + (x.v === cur ? " selected" : "") + '>' + esc(x.ten) + '</option>';
      }).join("");
  }

  // MỘT khuôn thẻ cho mọi kênh. Khác nhau duy nhất theo LOẠI (kind), không theo tên kênh:
  // kind "bot" có bot trực và không có công tắc; kind "account" có công tắc ghi và không có bot.
  function theTK(a) {
    var k = kenhCua(a.channel);
    var tt = TT_TK[a.state] || TT_TK.off;
    var nl = a.nang_luc || {};
    var chips = [];
    if (nl.nhom) chips.push(ic("users") + " " + esc(window.t("ht.nl_nhom")));
    if (nl.gui_file) chips.push(ic("paperclip") + " " + esc(window.t("ht.nl_file")));
    if (nl.tra_loi_tu_javis) chips.push(ic("send") + " " + esc(window.t("ht.nl_tra_loi")));
    var ten = a.external_id ? (a.tien_to_ten || "") + a.external_id : "";
    // BRAIN hiện khi nó là thông tin MỚI, không phải lúc nào cũng hiện:
    //   - đang xem "mọi brain": mỗi thẻ phải tự nói nó thuộc về đâu;
    //   - tài khoản CHƯA gán chủ: nó hiện ở brain mặc định (#2452), và đó là thứ người dùng cần biết để gắn;
    //   - bot trực nằm ở brain KHÁC chủ tài khoản: dữ liệu cũ lệch nhau, nói ra để còn sửa.
    // Lọc theo brain rồi mà thẻ nào cũng dán tên brain đang mở thì chỉ là tiếng ồn.
    var brNay = brain();
    var brTK = a.brain || "";
    var botBr = a.bot_brain || "";
    var nhanBrain = "";
    if (a.kind === "bot") {
      if (!brTK) nhanBrain = window.t("ht.tk_chua_brain");
      else if (botBr && botBr !== brTK) nhanBrain = window.t("ht.tk_bot_brain_khac", { brain: tenBrain(botBr) });
      else if (_tkMoiBrain || brTK !== brNay) nhanBrain = window.t("ht.o_brain", { brain: tenBrain(brTK) });
    }
    // Có bot trực thì thẻ nói về bot dù kênh là kiểu "account" (Zalo cá nhân gắn được bot từ 0.64.80).
    var botDong = (a.kind === "bot" || a.bot_id)
      ? (a.bot_id
          ? '<span>' + ic(a.bot_icon || "headset") + ' ' + esc(window.t("ht.tk_bot_truc")) + ' <b>' + esc(a.bot_name) + '</b>' +
            (a.bot_enabled ? "" : ' <span class="ht-warn">(' + esc(window.t("ht.bot_tat")) + ')</span>') + '</span>'
          : '<span class="ht-warn">' + ic("triangle-alert") + ' ' + esc(window.t("ht.tk_chua_bot")) + '</span>')
      : '<span>' + ic("user-round") + ' ' + esc(window.t("ht.tk_cua_ban")) + '</span>';
    if (nhanBrain) botDong += '<span class="ht-nhe">' + ic("brain") + ' ' + esc(nhanBrain) + '</span>';
    var so = '<span>' + ic("messages-square") + ' ' + esc(window.t("ht.n_hoi_thoai", { count: a.so_hoi_thoai || 0 })) +
             (a.chua_doc ? ' · <b>' + esc(window.t("ht.n_chua_doc", { count: a.chua_doc })) + '</b>' : "") + '</span>';
    var lanCuoi = a.lan_cuoi ? '<span>' + esc(window.t("ht.doc_luc", { luc: gio(a.lan_cuoi) })) + '</span>' : "";
    // Bọc câu lỗi trong <span> chứ không để làm text trần: text trần thành một flex item vô
    // danh, CSS không với tới được để cho phép ngắt dòng. Chuỗi lỗi của MCP thường là một cục
    // JSON không có dấu cách nào, nên không bọc là nó tràn ra đè sang thẻ bên cạnh.
    // Giữ nguyên câu lỗi ĐẦY ĐỦ trong title: cắt còn 200 ký tự là vừa đủ để thấy có lỗi mà
    // không đủ để biết lỗi gì.
    var loi = a.loi ? '<div class="ht-acc-loi" title="' + esc(a.loi) + '">' + ic("triangle-alert") +
              '<span>' + esc(String(a.loi).slice(0, 200)) + '</span></div>' : "";
    var congTac = a.kind === "account"
      ? '<label class="ht-switch"><input type="checkbox" class="ht-watch"' + (a.watch ? " checked" : "") + '>' +
        '<span>' + esc(window.t("ht.ghi_hoi_thoai")) + '</span></label>'
      : "";
    var c = el(
      '<div class="ht-acc" data-id="' + esc(a.id) + '">' +
        '<div class="ht-acc-head">' +
          '<span class="ht-acc-logo" style="--kenh:' + esc(a.mau || "var(--accent)") + '">' + logoKenh(a.channel, "22px") + '</span>' +
          '<span class="ht-acc-title"><strong>' + esc(a.label) + '</strong>' +
            '<small>' + esc(k.nhan) + (ten ? ' · ' + esc(ten) : "") + '</small></span>' +
          '<span class="cb-dot ' + tt[1] + '" title="' + esc(a.loi || window.t(tt[0])) + '"></span>' +
          '<span class="cb-state">' + esc(window.t(tt[0])) + '</span>' +
        '</div>' +
        '<div class="ht-acc-meta">' + botDong + '</div>' +
        '<div class="ht-acc-meta">' + so + lanCuoi + '</div>' +
        (chips.length ? '<div class="ht-acc-nl">' + chips.map(function (x) { return '<span>' + x + '</span>'; }).join("") + '</div>' : "") +
        loi +
        '<div class="ht-acc-acts">' +
          congTac +
          // 0.174.0: nhập tin cũ (Zalo cá nhân giữ khoảng 2 tuần). Chủ bấm mới chạy; tin cũ không vào bot, không tính chưa đọc.
          (nl.nhap_lich_su && a.kind === "account"
            ? '<button type="button" class="s-btn-ghost ht-acc-nhap-cu">' + ic("history") + ' ' + esc(window.t("ht.nhap_cu")) + '</button>' : "") +
          '<button type="button" class="s-btn-ghost ht-acc-inbox">' + ic("messages-square") + ' ' + esc(window.t("ht.tab_inbox")) + '</button>' +
          (!a.bot_id
            ? '<button type="button" class="s-btn-ghost ht-acc-tao-bot">' + ic("headset") + ' ' + esc(window.t("ht.tk_tao_bot")) + '</button>' : "") +
          (a.sua_duoc ? '<button type="button" class="s-btn-ghost ht-acc-sua">' + esc(window.t("common.edit")) + '</button>' : "") +
          (a.kind === "bot"
            ? '<button type="button" class="s-btn-ghost ht-acc-xoa">' + esc(window.t("common.delete")) + '</button>'
            // Kênh kiểu "account" (Zalo cá nhân) không xoá ở đây được: nó là một kết nối bên
            // trang Ứng dụng. Chỉ đường sang đó, đừng để thẻ câm.
            : '<button type="button" class="s-btn-ghost ht-acc-ket-noi">' + ic("plug") + ' ' +
              esc(window.t("ht.mo_ket_noi")) + '</button>') +
        '</div>' +
      '</div>');
    c.querySelector(".ht-acc-inbox").onclick = function () { _cho = { account_key: a.account_key }; chonTab("inbox"); };
    var tb = c.querySelector(".ht-acc-tao-bot");
    if (tb) tb.onclick = function () {
      // Đã đứng ở tab Bot rồi: không dựng lại tab (mất nhịp), chỉ mở form với kênh này tích sẵn.
      if (_tab !== "bot") chonTab("bot");
      try { document.dispatchEvent(new CustomEvent("javis:chatbot-new", { detail: { account_id: a.id } })); } catch (e) {}
    };
    var cb = c.querySelector(".ht-watch");
    if (cb) cb.onchange = async function () {
      cb.disabled = true;
      try {
        await api("/channels/accounts/" + encodeURIComponent(a.id) + "/watch",
                  { method: "POST", body: fd({ on: cb.checked ? "1" : "0", channel: a.channel }) });
      } catch (e) { alert(window.t("ht.loi_doi") + " " + e.message); cb.checked = !cb.checked; }
      cb.disabled = false;
      _dauVetTK = "";
      taiTK(true);
    };
    var nhapCu = c.querySelector(".ht-acc-nhap-cu");
    if (nhapCu) nhapCu.onclick = function () { nhapTinCu(a, nhapCu); };
    var sua = c.querySelector(".ht-acc-sua");
    if (sua) sua.onclick = function () { moSuaTK(a); };
    var kn = c.querySelector(".ht-acc-ket-noi");
    if (kn) kn.onclick = function () { try { window.JavisNav.go("mcp"); } catch (e) {} };
    var xoa = c.querySelector(".ht-acc-xoa");
    if (xoa) xoa.onclick = function () { xoaTK(a); };
    return c;
  }

  // Xoá một tài khoản kênh. Dùng chung cho nút trên thẻ (kênh chưa có bot) và nút trong bảng sửa kênh (mở từ chip trên thẻ bot).
  async function xoaTK(a) {
    // Tài khoản đang có bot trực: GỠ KHỎI BOT RỒI XOÁ ngay tại đây, trong một lần hỏi.
    //
    // Bản cũ nhảy sang tab Chatbot mở form con bot ấy, và đó là ngõ cụt đúng trong trường
    // hợp hay gặp nhất: bot thuộc một brain, tài khoản kênh thì toàn cục, nên con bot đang
    // giữ tài khoản này thường nằm ở brain KHÁC brain đang mở. Tab Chatbot chỉ nạp bot của
    // brain đang mở nên không thấy nó, và người dùng nhận một câu bảo "đổi brain rồi thử
    // lại" mà không biết đổi sang brain nào (chủ repo báo 21/09).
    var hoi = a.bot_id
      ? window.t(a.bot_mot_tk ? "ht.xoa_go_bot_cuoi" : "ht.xoa_go_bot",
                 { ten: a.label, bot: a.bot_name, brain: a.bot_brain || "?" })
      : window.t("ht.xn_xoa_tk", { ten: a.label });
    if (!confirm(hoi)) return;
    try {
      var r = await api("/channels/accounts/" + encodeURIComponent(a.id) + "/delete",
                        { method: "POST", body: fd({ go_khoi_bot: a.bot_id ? "1" : "" }) });
      // Bot mất tài khoản cuối cùng thì server tắt nó đi. Nói ra, vì đó là hệ quả người
      // dùng không thấy trên màn hình này (con bot nằm ở trang khác, có khi ở brain khác).
      if (r && r.bot_tat) alert(window.t("ht.da_tat_bot", { bot: r.bot_tat }));
    } catch (e) { alert(window.t("ht.loi_doi") + " " + e.message); }
    _dauVetTK = "";
    taiTK(true);
    // Thẻ bot (chatbots.js) còn chip của kênh vừa xoá: nạp lại tab để chip biến mất.
    if (_tab === "bot" || _tab === "kenh") veTab();
  }

  // Thêm tài khoản: bước 1 chọn LOẠI kênh (mọi kênh trong sổ, kể cả kênh không nhận token,
  // để người dùng thấy đủ và biết kênh đó nối ở đâu), bước 2 dán token, kiểm, đặt tên.
  //
  // Hàm này là chỗ DUY NHẤT trong dashboard biết cách nối một tài khoản kênh. Form tạo bot
  // (chatbots.js) gọi lại chính nó qua `JavisConversations.themTaiKhoan` thay vì chép một bản
  // thứ hai: trước 0.61.1 có hai form dán token song song, nên hướng dẫn riêng của từng kênh
  // bị nhân đôi và thêm một kênh mới là phải sửa cả hai nơi.
  //
  // `opts.onXong(account)`: gọi khi tài khoản đã tạo xong, để nơi gọi tự làm tiếp (form bot
  // tích sẵn tài khoản vừa nối). Không truyền thì chỉ nạp lại tab Tài khoản bot như cũ.
  // Declared account form (`TOKEN_FORM` of a channel module, served as `k.token_form`): fields drawn from data, so a
  // channel with a structured credential (a connection to pick, an account picked from a list, a secret)
  // needs no code here. The sent fields are joined into ONE JSON object posted as the token. Option lists come only
  // from /ext/ routes (the server refuses any other URL); a select that depends on other fields POSTs them as a form
  // body, so a typed key never lands in a URL. `account` set = edit: an untouched form sends no token (no change).
  // `covered` ({network: channel label}): networks a core channel already answers. A select option on one of them
  // (`options.network`) is never picked by itself, and picking it shows a warning the owner must tick before saving.
  function drawTokenForm(host, form, account, onChange, covered) {
    var dirty = false, gen = {}, self = {};
    covered = covered || {};
    host._tokenForm = self;
    var md = (account && account.meta) || {};
    function initialOf(f) {
      if (!account || !f.initial) return "";
      if (f.initial === "external_id") return account.external_id || "";
      var v = md[f.initial.slice(5)];
      return v == null ? "" : String(v);
    }
    host.innerHTML = form.fields.map(function (f) {
      var id = "htF_" + f.key;
      var o = '<div class="ht-ftk" data-k="' + esc(f.key) + '"><label for="' + id + '">' + esc(f.label) +
        (f.hint ? ' ' + infoBtn() : "") + '</label>' + (f.hint ? infoBody(esc(f.hint)) : "");
      if (f.type === "select") {
        o += '<div class="cb-row"><select id="' + id + '"></select>' + (f.options.from.length
          ? '<button type="button" class="s-btn-ghost" data-load="' + esc(f.key) + '">' +
            esc(f.options.button || window.t("ht.form_load")) + '</button>' : "") +
          // A list of accounts connected on the Apps page (QR sign-in, saved API key): the way there, as on the
          // personal Zalo card, so a missing account is added once and reused instead of pasting its secret again.
          (f.options.open_connections
            ? '<button type="button" class="s-btn-ghost" data-conn="' + esc(f.key) + '">' + ic("plug") + ' ' +
              esc(window.t("ht.mo_ket_noi")) + '</button>' : "") + '</div>' +
          '<div class="cb-hint" data-st="' + esc(f.key) + '" role="status"></div>' +
          (f.options.network ? '<div class="ht-dup" data-dup="' + esc(f.key) + '" role="alert" hidden></div>' : "");
      } else {
        var input = '<input id="' + id + '" ' + (f.type === "password" ? SECRET : 'type="text" autocomplete="off"') +
          ' value="' + esc(initialOf(f)) + '">';
        // `generate`: the value is a secret WE make (e.g. a webhook secret pasted into the provider's settings).
        o += f.generate ? '<div class="cb-row">' + input +
          '<button type="button" class="s-btn-ghost" data-gen="' + esc(f.key) + '">' + esc(window.t("ht.form_generate")) + '</button>' +
          '<button type="button" class="s-btn-ghost" data-copy="' + esc(f.key) + '">' + esc(window.t("ht.form_copy")) + '</button>' +
          '</div><div class="cb-hint" data-st="' + esc(f.key) + '" role="status"></div>' : input;
      }
      return o + '</div>';
    }).join("");
    function node(k) { return host.querySelector("#htF_" + k); }
    function val(k) { var n = node(k); return n ? String(n.value || "").trim() : ""; }
    function fieldOf(k) { return form.fields.filter(function (f) { return f.key === k; })[0]; }
    function status(k, m) { var n = host.querySelector('[data-st="' + k + '"]'); if (n) n.textContent = m || ""; }
    function applyHidden() {
      form.fields.forEach(function (f) {
        if (!f.hidden_when) return;
        var w = host.querySelector('.ht-ftk[data-k="' + f.key + '"]');
        var hide = !!val(f.hidden_when);
        if (w) w.hidden = hide;
        if (hide && node(f.key)) node(f.key).value = "";
      });
    }
    function emptyOption(f) { return '<option value="">' + esc(f.options.empty || window.t("ht.form_choose")) + '</option>'; }
    function fillLabel(tpl, item) {
      return String(tpl).replace(/\{([a-z0-9_]+)\}/g, function (_, k) { return item[k] == null ? "" : String(item[k]); });
    }
    function itemOf(f) {
      var sel = node(f.key), opt = sel && sel.options[sel.selectedIndex];
      return opt && opt.dataset.i != null && sel._items ? sel._items[Number(opt.dataset.i)] : null;
    }
    function networkOf(f, item) {
      return f.options.network && item && item[f.options.network] != null ? String(item[f.options.network]).toLowerCase() : "";
    }
    // The duplicate warning under a select whose picked item is on a covered network. The saved pick of an edit is
    // not asked again (the server lets an unchanged network through).
    function showDuplicate(f) {
      var box = host.querySelector('[data-dup="' + f.key + '"]');
      if (!box) return;
      var net = networkOf(f, itemOf(f));
      var keep = account && node(f.key)._restored && val(f.key) === node(f.key)._restored;
      if (!net || !covered[net] || keep) { box.hidden = true; box.innerHTML = ""; box._net = ""; return; }
      if (box._net === net) return;
      box._net = net;
      var name = net.charAt(0).toUpperCase() + net.slice(1);
      box.innerHTML = '<div class="ht-dup-title">' + esc(window.t("ht.dup_title", { network: name, channel: covered[net] })) +
        '</div><div>' + esc(window.t("ht.dup_body")) + '</div>' +
        '<label class="ht-dup-ack"><input type="checkbox" data-ack="' + esc(f.key) + '"> ' +
        esc(window.t("ht.dup_ack", { network: name })) + '</label>';
      box.hidden = false;
    }
    async function loadOptions(f, automatic) {
      var my = gen[f.key] = (gen[f.key] || 0) + 1;
      var sel = node(f.key), op = f.options;
      var body = {}, any = false;
      op.from.forEach(function (k) { var v = val(k); if (v) { body[k] = v; any = true; } });
      if (op.from.length && !any) { sel.innerHTML = emptyOption(f); status(f.key, ""); return; }
      status(f.key, window.t("ht.form_loading"));
      try {
        var r = op.from.length ? await api(op.url, { method: "POST", body: fd(body) }) : await api(op.url);
        if (my !== gen[f.key] || host._tokenForm !== self) return;
        var list = Array.isArray(r[op.list]) ? r[op.list] : [];
        sel._items = list;
        sel.innerHTML = emptyOption(f) + list.map(function (it, i) {
          var net = networkOf(f, it);
          return '<option value="' + esc(it[op.value]) + '" data-i="' + i + '">' + esc(fillLabel(op.label, it)) +
            (net && covered[net] ? " · " + esc(window.t("ht.dup_option", { channel: covered[net] })) : "") + '</option>';
        }).join("");
        status(f.key, list.length ? "" : window.t("ht.form_empty"));
        // Edit form: the saved value (`initial`), once, if the list still has it.
        var saved = initialOf(f);
        if (saved && !sel._restored && list.some(function (it) { return String(it[op.value]) === saved; })) {
          sel._restored = saved;
          sel.value = saved;
          sel.selectedIndex = Array.prototype.map.call(sel.options, function (x) { return x.value; }).indexOf(saved);
          applyHidden();
          changed(f.key);
        // The only item of a freshly loaded list is picked on an Add form: by itself while the owner has not typed
        // anything, and always when the owner pressed the list's own button (Check page, Load accounts). Typing the
        // fields that list needs used to count as "touched" and skip the pick, so Check page found the page and the box
        // still read "Press Check page". A list that loads by itself still never picks once the owner typed: a key
        // pasted while the connection list was on its way would be hidden and wiped by `hidden_when`.
        } else if (op.auto_single && list.length === 1 && !account && (!automatic || !dirty) &&
                   !covered[networkOf(f, list[0])]) {
          sel.value = String(list[0][op.value]);
          pick(f);
        }
        showDuplicate(f);
      } catch (e) { if (my === gen[f.key] && host._tokenForm === self) status(f.key, e.message); }
      if (!automatic) dirty = true;
    }
    function pick(f) {
      var it = itemOf(f);
      if (it) Object.keys(f.options.fill).forEach(function (k) {
        var n = node(k); if (n && it[f.options.fill[k]] != null) n.value = String(it[f.options.fill[k]]);
      });
      showDuplicate(f);
      applyHidden();
      changed(f.key);
    }
    // A field changed: reload the selects that depend on a SELECT (typed fields reload with their button).
    function changed(k) {
      var f0 = fieldOf(k);
      form.fields.forEach(function (f) {
        if (f.type !== "select" || f.options.from.indexOf(k) < 0) return;
        if (f0 && f0.type === "select") loadOptions(f, true);
        else { gen[f.key] = (gen[f.key] || 0) + 1; node(f.key).innerHTML = emptyOption(f); showDuplicate(f); }
      });
      if (onChange) { try { onChange(k); } catch (e) {} }
    }
    form.fields.forEach(function (f) {
      var n = node(f.key);
      if (f.type === "select") {
        n.innerHTML = emptyOption(f);
        n.onchange = function () { dirty = true; pick(f); };
        var b = host.querySelector('[data-load="' + f.key + '"]');
        if (b) b.onclick = function () { loadOptions(f, false); };
        var bConn = host.querySelector('[data-conn="' + f.key + '"]');
        if (bConn) bConn.onclick = function () {
          var modal = host.closest(".ht-modal");
          if (modal && modal.parentNode) modal.parentNode.removeChild(modal);
          try { window.JavisNav.go("mcp"); } catch (e) {}
        };
        if (!f.options.from.length) loadOptions(f, true);
      } else {
        n.oninput = function () { dirty = true; applyHidden(); changed(f.key); };
        var bg = f.generate && host.querySelector('[data-gen="' + f.key + '"]');
        if (bg) bg.onclick = function () {
          var b = new Uint8Array(32);
          (window.crypto || globalThis.crypto).getRandomValues(b);
          n.value = Array.prototype.map.call(b, function (x) { return ("0" + x.toString(16)).slice(-2); }).join("");
          n.dataset.secret = "shown";   // shown, so the owner can copy it into the provider's settings
          status(f.key, window.t("ht.form_generated"));
          n.oninput();
        };
        var bc = f.generate && host.querySelector('[data-copy="' + f.key + '"]');
        if (bc) bc.onclick = async function () {
          if (!n.value) { status(f.key, window.t("ht.form_nothing_to_copy")); return; }
          try { await navigator.clipboard.writeText(n.value); status(f.key, window.t("ht.form_copied")); }
          catch (e) { n.dataset.secret = "shown"; if (n.select) n.select(); status(f.key, window.t("ht.form_copy_by_hand")); }
        };
      }
    });
    applyHidden();
    self.value = val;
    // The network the owner acknowledged on the duplicate warning ("" = none shown). Throws while it is unticked.
    self.ackedNetwork = function () {
      var out = "";
      form.fields.forEach(function (f) {
        var box = host.querySelector('[data-dup="' + f.key + '"]');
        if (!box || box.hidden || !box._net) return;
        var tick = box.querySelector('[data-ack="' + f.key + '"]');
        if (!tick || !tick.checked) throw new Error(window.t("ht.dup_need_ack"));
        out = box._net;
      });
      return out;
    };
    // The token to post: "" for an untouched edit, otherwise the JSON of the sent fields. Throws on a missing field.
    self.token = function () {
      if (account && !dirty) return "";
      var out = {}, missing = [];
      form.fields.forEach(function (f) {
        var v = val(f.key);
        var needed = f.required || (f.required_unless && !val(f.required_unless));
        var w = host.querySelector('.ht-ftk[data-k="' + f.key + '"]');
        if (needed && !v && !(w && w.hidden)) missing.push(f.label);
        if (f.send && v) out[f.key] = v;
      });
      if (missing.length) throw new Error(window.t("ht.form_missing", { fields: missing.join(", ") }));
      self.ackedNetwork();
      return JSON.stringify(out);
    };
    return self;
  }

  // {network: label of the core channel answering it}, for the duplicate warning of a declared form.
  function coveredNetworks() {
    var out = {};
    _kenhDS.forEach(function (k) {
      if (k.pack) return;
      (k.networks || []).forEach(function (n) { if (!out[n]) out[n] = k.nhan || k.id; });
    });
    return out;
  }

  // Query string of the webhook-info call for a declared form (`webhook_params`: query param -> field key).
  function webhookQuery(k, f) {
    var wp = (k.token_form && k.token_form.webhook_params) || {};
    return Object.keys(wp).map(function (q) {
      var v = f ? f.value(wp[q]) : "";
      return v ? "&" + encodeURIComponent(q) + "=" + encodeURIComponent(v) : "";
    }).join("");
  }

  async function moThemTK(opts) {
    opts = opts || {};
    // Gọi từ tab Chatbot thì sổ kênh có thể chưa nạp: không có nó thì modal hiện ra trống trơn.
    if (!_kenhDS.length) { try { await taiTK(); } catch (e) {} }
    var chon = "";
    var uname = "", meta = {}, tokenForm = null, noteInfo = null;
    // Two states (2026-12-27): the list of channels, then only the picked one with its form right under it. The form used
    // to sit below the whole list, so with a dozen channels a pick near the top changed nothing on screen. A channel
    // connected elsewhere (personal Zalo) is a card like the others; its way to the Apps page shows once picked.
    var box = el('<div class="ht-modal"><div class="ht-form">' +
      '<h3>' + esc(window.t("ht.them_tk")) + '</h3>' +
      '<div class="ht-pick-h"><label>' + esc(window.t("ht.lb_loai_kenh")) + '</label>' +
        '<button type="button" class="s-btn-ghost ht-pick-back" hidden>' + ic("arrow-left") + ' ' +
        esc(window.t("ht.chon_kenh_khac")) + '</button></div>' +
      '<div class="cb-kenh">' + _kenhDS.map(function (k) {
        var soon = k.kind !== "bot" && k.kind !== "account";
        return '<button class="cb-kenh-o" data-k="' + esc(k.id) + '" type="button"' + (soon ? " disabled" : "") + '>' +
          '<span class="cb-kenh-logo">' + (Icons.kenh ? Icons.kenh(k.logo, { size: "26px" }) : "") + '</span>' +
          '<b>' + esc(k.nhan) + '</b><small>' + esc(k.tom_tat || "") +
          (soon ? ' ' + esc(window.t("ht.kenh_sap_co")) : "") + '</small></button>';
      }).join("") + '</div>' +
      '<div class="cb-hint ht-card-hint" id="htCardHint" hidden></div>' +
      '<div id="htTokenPart">' +
      '<label id="htTokenLabel"></label>' +
      '<div id="htFormTK" hidden></div>' +
      '<div class="cb-row" id="htTokenRow"><input id="htToken" ' + SECRET + ' placeholder="' + esc(window.t("cb.ph_token")) + '">' +
        '<button class="s-btn-ghost" id="htCheck" type="button">' + esc(window.t("cb.kiem_tra")) + '</button></div>' +
      '<div class="cb-hint" id="htTokenNote"></div>' +
      '<div class="cb-hint ht-webhook" id="htWebhook" hidden></div>' +
      '<label>' + esc(window.t("ht.lb_nhan_tk")) + '</label>' +
      '<input id="htLabel" placeholder="' + esc(window.t("ht.ph_nhan_tk")) + '">' +
      '</div>' +
      '<div class="ht-form-acts">' +
        '<button class="s-btn-ghost ht-close" type="button">' + esc(window.t("common.cancel")) + '</button>' +
        '<button class="s-btn ht-save" type="button">' + esc(window.t("common.save")) + '</button>' +
      '</div></div></div>');
    document.body.appendChild(box);
    var dong = function () { if (box.parentNode) box.parentNode.removeChild(box); };
    box.onmousedown = function (e) { if (e.target === box) dong(); };
    box.querySelector(".ht-close").onclick = dong;
    // Back to the full list: nothing picked, so no form and no Save.
    function showList() {
      chon = "";
      box.querySelectorAll(".cb-kenh-o").forEach(function (n) { n.hidden = false; n.classList.remove("on"); });
      box.querySelector(".ht-pick-back").hidden = true;
      box.querySelector("#htCardHint").hidden = true;
      box.querySelector("#htTokenPart").hidden = true;
      box.querySelector(".ht-save").hidden = true;
      if (!_kenhDS.length) {
        box.querySelector("#htCardHint").textContent = window.t("ht.khong_kenh_token");
        box.querySelector("#htCardHint").hidden = false;
      }
    }
    // Only the picked card stays, and the form starts at the top.
    function showPicked(id) {
      box.querySelectorAll(".cb-kenh-o").forEach(function (n) {
        n.classList.toggle("on", n.dataset.k === id);
        n.hidden = n.dataset.k !== id;
      });
      box.querySelector(".ht-pick-back").hidden = false;
      box.querySelector(".ht-form").scrollTop = 0;
    }
    box.querySelector(".ht-pick-back").onclick = function () {
      var last = chon;
      showList();
      var card = box.querySelector('.cb-kenh-o[data-k="' + last + '"]');
      if (card) card.focus();
    };
    // Vietnamese interface opens docs/, every other language docs/en/ (same rule as the owner channel guides).
    function guideUrl(k) {
      var h = (k && k.huong_dan) || {};
      var vi = window.JavisI18n && window.JavisI18n.lang() === "vi";
      var f = vi ? (h.vi || h.en) : (h.en || h.vi);
      if (!f) return "";
      return "https://git.javisos.com/javis-os/blob/docs/" + (vi && h.vi ? "" : "en/") + f;
    }
    function apKenh(id) {
      chon = id; uname = ""; meta = {};
      var k = kenhCua(id);
      showPicked(id);
      if (k.kind === "account") {
        var way = box.querySelector("#htCardHint");
        way.innerHTML = esc(window.t("ht.kenh_noi_o_ket_noi")) +
          '<button type="button" class="s-btn ht-di-ket-noi">' + esc(window.t("ht.mo_ket_noi")) + '</button>';
        way.querySelector(".ht-di-ket-noi").onclick = function () { dong(); try { window.JavisNav.go("mcp"); } catch (e) {} };
        way.hidden = false;
        box.querySelector("#htTokenPart").hidden = true;
        box.querySelector(".ht-save").hidden = true;
        return;
      }
      var lab = box.querySelector("#htTokenLabel");
      lab.textContent = "Token " + k.nhan;
      // A step-by-step guide for channels whose setup takes many clicks (Messenger, 0.436.1). On the label, not in the
      // hint under the field, because the hint is replaced by the result of Check.
      var g = guideUrl(k);
      if (g) lab.insertAdjacentHTML("beforeend", ' · <a class="ht-guide" href="' + esc(g) + '" target="_blank" rel="noopener">'
        + esc(window.t("ht.huong_dan")) + " ↗</a>");
      // Internal API (0.459.0): Javis generates the key on Save, so there is no token to paste or check.
      box.querySelector("#htTokenRow").hidden = !!k.khoa_tu_sinh || !!(k.token_form && k.token_form.fields);
      // A declared form replaces the token box; the hint under it stays.
      var fhost = box.querySelector("#htFormTK");
      fhost.hidden = !(k.token_form && k.token_form.fields);
      tokenForm = fhost.hidden ? null : drawTokenForm(fhost, k.token_form, null, function (key) {
        var wp = k.token_form.webhook_params || {};
        if (Object.keys(wp).some(function (q) { return wp[q] === key; })) hienWebhook(k);
      }, coveredNetworks());
      if (!tokenForm) fhost.innerHTML = "";
      if (k.khoa_tu_sinh) lab.textContent = window.t("ht.khoa_lb");
      var howTo = (k.lay_token || "") + (k.khoa_tu_sinh ? "" : " " + window.t("cb.token_rieng"));
      // A declared form has no Check result to show under it, and its how-to ("paste into the fields below") read wrong
      // sitting UNDER the fields. It goes behind an (i) on the label, like each field's own hint.
      if (noteInfo && noteInfo.parentNode) noteInfo.parentNode.removeChild(noteInfo);
      noteInfo = null;
      if (tokenForm && howTo.trim()) {
        lab.insertAdjacentHTML("beforeend", " " + infoBtn());
        lab.insertAdjacentHTML("afterend", infoBody(esc(howTo.trim())));
        noteInfo = lab.nextElementSibling;
      }
      box.querySelector("#htTokenNote").textContent = tokenForm ? "" : howTo;
      // A channel with its own card on the Apps page (Messenger, 0.436.2): connecting there is quicker and a Page
      // connected there is already in the channel list, so nobody should connect the same Page twice.
      // 0.438.3 (owner, 01/11/2026): for such a channel the form stops here. No token field, webhook or Save, only the
      // way to its card, which also keeps the paste-a-token fallback.
      var hint = box.querySelector("#htCardHint");
      hint.hidden = !k.the_ket_noi;
      hint.innerHTML = k.the_ket_noi ? esc(window.t("ht.the_ket_noi", { kenh: k.nhan })) +
        '<button type="button" class="s-btn ht-mo-the">' + esc(window.t("ht.mo_the", { kenh: k.nhan })) + '</button>' : "";
      box.querySelector("#htTokenPart").hidden = !!k.the_ket_noi;
      box.querySelector(".ht-save").hidden = !!k.the_ket_noi;
      var mo = hint.querySelector(".ht-mo-the");
      if (mo) mo.onclick = function () {
        dong();
        try { window.JavisNav.go("mcp"); } catch (e) {}
        // 2026-11-23: messenger-connect.js loads with the lazy group "packs" (the Apps page waits for it too).
        setTimeout(function () {
          var openForm = function () { try { window.JavisMessenger && window.JavisMessenger.openForm(null); } catch (e) {} };
          try { if (window.JavisNapCham) window.JavisNapCham.goi("packs", openForm); else openForm(); } catch (e) {}
        }, 400);
      };
      hienWebhook(k);
    }
    // Kênh nhận tin qua webhook (Messenger, 0.134.0): hiện địa chỉ và mã xác minh để dán sang Meta.
    // Hỏi server chứ không tự ghép từ location: sau proxy, chỉ server biết địa chỉ ngoài thật.
    async function hienWebhook(k) {
      var o = box.querySelector("#htWebhook");
      if (!o) return;
      o.hidden = true;
      o.innerHTML = "";
      if (!k.webhook) return;
      try {
        var r = await api("/channels/webhook-info?channel=" + encodeURIComponent(k.id) + "&config_only=1" + webhookQuery(k, tokenForm));
        if (chon !== k.id) return;
        o.innerHTML = '<b>' + esc(window.t("ht.wh_url")) + '</b> <code>' + esc(r.webhook_url || "") + '</code>' +
          (r.verify_token ? '<br><b>' + esc(window.t("ht.wh_token")) + '</b> <code>' + esc(r.verify_token) + '</code>' : "") +
          // Extra lines a channel's webhook_info hook adds (signature header, events to subscribe...).
          (Array.isArray(r.extra) ? r.extra.map(function (x) {
            return '<br><b>' + esc(x && x.label) + '</b> <code>' + esc(x && x.value) + '</code>';
          }).join("") : "") +
          // `https_optional`: a channel that works without the webhook (it polls) says so in its own `warning`.
          (r.https || r.https_optional ? "" : '<br><span class="cb-warn">' + esc(window.t(r.site_verify ? "ht.zo_can_https" : "ht.wh_can_https")) + '</span>') +
          // A warning the server words itself, for a channel whose rule is not "HTTPS only" (WeChat: port 443 or 80).
          (r.warning ? '<br><span class="cb-warn">' + esc(r.warning) + '</span>' : "") +
          (r.site_verify ? veMaXacThuc(r.site_codes || []) : "") +
          (r.oauth_redirect ? veCapQuyen(r.oauth_redirect) : "");
        o.hidden = false;
        if (r.site_verify) noiMaXacThuc(o);
        if (r.oauth_redirect) noiCapQuyen(o);
      } catch (e) {
        o.innerHTML = '<span class="cb-warn">' + esc(e.message) + '</span>';
        o.hidden = false;
      }
    }
    // Zalo OA (0.412.0): Zalo verifies the webhook domain by fetching /zalo_verifier<code>.html before it
    // accepts the webhook, and that happens BEFORE the account exists, so the code is saved on its own here.
    function veMaXacThuc(codes) {
      return '<div class="ht-zo-site"><b>' + esc(window.t("ht.zo_site_lb")) + '</b>' +
        '<div class="cb-row"><input id="htZoSite" placeholder="' + esc(window.t("ht.zo_site_ph")) + '">' +
        '<button class="s-btn-ghost" id="htZoSiteLuu" type="button">' + esc(window.t("ht.zo_site_luu")) + '</button></div>' +
        '<div id="htZoSiteNote">' + (codes.length ? esc(window.t("ht.zo_site_da", { file: "/zalo_verifier" + codes[0] + ".html" })) : "") +
        '</div></div>';
    }
    function noiMaXacThuc(o) {
      var nut = o.querySelector("#htZoSiteLuu");
      if (!nut) return;
      nut.onclick = async function () {
        var note = o.querySelector("#htZoSiteNote");
        var v = o.querySelector("#htZoSite").value.trim();
        if (!v) return;
        try {
          var r = await api("/zalo-oa/site-verification", { method: "POST", headers: { "Content-Type": "application/json" },
                                                            body: JSON.stringify({ code: v }) });
          note.textContent = window.t("ht.zo_site_da", { file: r.file || "" });
        } catch (e) { note.innerHTML = '<span class="cb-warn">' + esc(e.message) + '</span>'; }
      };
    }
    // Zalo OA: Grant access with Zalo (OAuth v4 + PKCE) instead of pasting a refresh token from API Explorer. The
    // token field holds the three app keys; Zalo hands back the token pair and the account is saved on its own.
    function veCapQuyen(cb) {
      return '<div class="ht-zo-oauth"><b>' + esc(window.t("ht.zo_oauth_cb")) + '</b> <code>' + esc(cb) + '</code>' +
        '<div><button class="s-btn" id="htZoOauth" type="button">' + esc(window.t("ht.zo_oauth_nut")) + '</button> ' +
        infoBtn() + '</div>' + infoBody(esc(window.t("ht.zo_oauth_hd"))) +
        '<div id="htZoOauthNote"></div></div>';
    }
    function noiCapQuyen(o) {
      var nut = o.querySelector("#htZoOauth");
      if (!nut) return;
      nut.onclick = function () {
        var note = o.querySelector("#htZoOauthNote");
        var t = box.querySelector("#htToken").value.trim();
        if (!t) { note.textContent = window.t("ht.zo_oauth_can_khoa"); return; }
        capQuyenZalo({ credentials: t, brain: brain(), label: box.querySelector("#htLabel").value.trim(),
                       note: note, btn: nut, onDone: function (f) {
                         dong();
                         _dauVetTK = "";
                         taiTK(true);
                         if (opts.onXong) { try { opts.onXong(f.account || null); } catch (e) {} }
                       } });
      };
    }
    box.querySelectorAll(".cb-kenh-o").forEach(function (n) { n.onclick = function () { apKenh(n.dataset.k); }; });
    showList();
    box.querySelector("#htCheck").onclick = async function () {
      var t = box.querySelector("#htToken").value.trim();
      var note = box.querySelector("#htTokenNote");
      var k = kenhCua(chon);
      if (!t) { note.textContent = window.t("cb.dan_token"); return; }
      note.textContent = window.t("cb.dang_hoi", { kenh: k.nhan });
      try {
        var r = await api("/channels/verify-token", { method: "POST", body: fd({ channel: chon, token: t }) });
        uname = r.username || "";
        meta = { vao_duoc_nhom: r.vao_duoc_nhom, account_type: r.account_type || "" };
        note.innerHTML = ic("check", { cls: "ic-ok" }) + " " + esc(window.t("cb.dung_bot")) + " <b>" +
          esc((k.tien_to_ten || "") + uname) + "</b> (" + esc(r.bot_name || "") + ")" +
          // Only a Zalo Bot on a basic plan can be kept out of groups; Messenger, WhatsApp and Zalo OA have no groups at
          // all, so the Zalo sentence read as nonsense there (owner, 2026-11-01).
          (r.vao_duoc_nhom === false && chon === "zalo"
            ? '<br><span class="cb-warn">' + esc(window.t("cb.zalo_khong_nhom", { goi: r.account_type || window.t("cb.goi_co_ban") })) + '</span>'
            : "");
        var lb = box.querySelector("#htLabel");
        if (lb && !lb.value.trim()) lb.value = r.bot_name || uname;
      } catch (e) { note.innerHTML = '<span class="cb-warn">' + esc(e.message) + '</span>'; }
    };
    box.querySelector(".ht-save").onclick = async function () {
      var t, ack = "";
      try {
        t = tokenForm ? tokenForm.token() : box.querySelector("#htToken").value.trim();
        if (tokenForm) ack = tokenForm.ackedNetwork();
      } catch (e) { return alert(e.message); }
      var k = kenhCua(chon);
      if (!chon) return alert(window.t("ht.khong_kenh_token"));
      if (!t && !k.khoa_tu_sinh) return alert(window.t("cb.dan_token_kenh", { kenh: k.nhan }) + "\n\n" + (k.lay_token || ""));
      var moi = null, khoa = "";
      try {
        var r = await api("/channels/accounts", { method: "POST", body: fd({
          channel: chon, token: t, label: box.querySelector("#htLabel").value.trim(), bot_username: uname,
          // Thêm từ brain nào thì thuộc brain đó: tab này lọc theo brain, tài khoản vừa thêm
          // mà không gắn chủ thì nó lơ lửng ở mọi brain.
          brain: brain(), dup_ack: ack }) });
        moi = r.account || (r.id ? { id: r.id, channel: chon } : null);
        khoa = r.secret || "";
      } catch (e) { return alert(window.t("ht.loi_doi") + " " + e.message); }
      dong();
      _dauVetTK = "";
      taiTK(true);
      if (khoa) hienKhoa(khoa);
      if (opts.onXong) { try { opts.onXong(moi); } catch (e) {} }
    };
  }

  // Grant access with Zalo for a Zalo OA account (OAuth v4 + PKCE). Open the tab first (a tab opened after an await is
  // blocked as a popup), point it at Zalo once the server has the app keys, poll until Zalo sends the browser back,
  // then save the grant. `o`: credentials, accountId (reconnect), brain, label, note, btn, onDone(finish answer).
  async function capQuyenZalo(o) {
    var note = o.note, btn = o.btn;
    function warn(m) { note.innerHTML = '<span class="cb-warn">' + esc(m) + '</span>'; btn.disabled = false; }
    var win = null;
    try { win = window.open("about:blank", "_blank"); } catch (e) { win = null; }
    btn.disabled = true;
    note.textContent = window.t("ht.zo_oauth_dang");
    var json = { method: "POST", headers: { "Content-Type": "application/json" } };
    var r;
    try {
      r = await api("/zalo-oa/oauth/start", Object.assign({ body: JSON.stringify({ credentials: o.credentials || "",
        account_id: o.accountId || "", brain: o.brain || "", label: o.label || "" }) }, json));
    } catch (e) {
      if (win) { try { win.close(); } catch (e2) {} }
      return warn(e.message);
    }
    if (win) { try { win.location.href = r.url; } catch (e) { win = null; } }
    note.innerHTML = esc(window.t("ht.zo_oauth_cho")) + (win ? "" : ' <a href="' + esc(r.url) +
      '" target="_blank" rel="noopener">' + esc(window.t("ht.zo_oauth_mo")) + " ↗</a>");
    var until = Date.now() + 15 * 60 * 1000;
    while (Date.now() < until && note.isConnected) {
      await new Promise(function (ok) { setTimeout(ok, 2000); });
      var st;
      try { st = await api("/zalo-oa/oauth/result?state=" + encodeURIComponent(r.state)); }
      catch (e) { return warn(e.message); }
      if (st.status === "pending") continue;
      if (st.status !== "ready") return warn(st.error || window.t("ht.zo_oauth_het"));
      note.textContent = window.t("ht.zo_oauth_luu", { oa: st.oa_name || st.oa_id || "" });
      var f;
      try { f = await api("/zalo-oa/oauth/finish", Object.assign({ body: JSON.stringify({ state: r.state }) }, json)); }
      catch (e) { return warn(e.message); }
      btn.disabled = false;
      if (o.onDone) o.onDone(f);
      return;
    }
    btn.disabled = false;
    if (note.isConnected) note.textContent = window.t("ht.zo_oauth_het");
  }

  // The key of a generated-key channel (internal API, 0.459.0), shown ONCE: Javis keeps only its hash.
  function hienKhoa(khoa) {
    var box = el('<div class="ht-modal"><div class="ht-form">' +
      '<h3>' + esc(window.t("ht.khoa_moi")) + '</h3>' +
      '<div class="cb-row"><input id="htKhoa" readonly value="' + esc(khoa) + '">' +
        '<button class="s-btn-ghost" id="htKhoaCopy" type="button">' + esc(window.t("ht.khoa_chep")) + '</button></div>' +
      '<div class="cb-hint cb-warn">' + esc(window.t("ht.khoa_mot_lan")) + '</div>' +
      '<div class="ht-form-acts"><button class="s-btn ht-close" type="button">' + esc(window.t("ht.khoa_da_luu")) + '</button></div>' +
      '</div></div>');
    document.body.appendChild(box);
    box.querySelector(".ht-close").onclick = function () { if (box.parentNode) box.parentNode.removeChild(box); };
    box.querySelector("#htKhoaCopy").onclick = async function () {
      var ok = await copyText(khoa);
      this.textContent = window.t(ok ? "ht.khoa_da_chep" : "ht.khoa_chep_tay");
      if (!ok) box.querySelector("#htKhoa").select();
    };
  }

  // Account settings (`account_settings_spec`), shown on the edit form of any channel that declares them.
  // A setting with `options` ([{value, nhan}], 2026-12-15: Pancake's comment mode) is a choice, drawn as a select.
  function accountSettingsHtml(k, md) {
    return (k.cai_dat_tk || []).map(function (f) {
      var v = md[f.key] != null ? md[f.key] : f.default;
      if (Array.isArray(f.options) && f.options.length) {
        return '<label>' + esc(f.nhan) + '</label><select class="ht-cai-dat" data-k="' + esc(f.key) + '">' +
          f.options.map(function (o) {
            var ov = String((o && o.value) == null ? "" : o.value);
            return '<option value="' + esc(ov) + '"' + (ov === String(v) ? " selected" : "") + '>' +
              esc((o && o.nhan) || ov) + '</option>';
          }).join("") + '</select>';
      }
      if (f.type === "text") {
        return '<label>' + esc(f.nhan) + '</label><input class="ht-cai-dat" type="text" data-k="' +
          esc(f.key) + '" value="' + esc(v) + '">';
      }
      return '<label>' + esc(f.nhan) + '</label><input class="ht-cai-dat" type="number" inputmode="numeric" data-k="' +
        esc(f.key) + '" min="' + esc(f.min) + '" max="' + esc(f.max) + '" value="' + esc(v) + '">';
    }).join("");
  }

  function moSuaTK(a) {
    var k = kenhCua(a.channel);
    var uname = "";
    var tuSinh = !!k.khoa_tu_sinh;
    var md = a.meta || {};
    var hasForm = !!(k.token_form && k.token_form.fields);
    // Generated-key channel: no token field, the key's first characters, a Rotate button and the account's limits.
    // A channel with a declared form draws it here instead of the token box (filled from the saved account).
    var phanKhoa = hasForm ? '<div id="htFormTK"></div>' + accountSettingsHtml(k, md) : tuSinh
      ? '<label>' + esc(window.t("ht.khoa_lb")) + '</label>' +
        '<div class="cb-row"><code id="htKhoaDau">' + esc((md.key_prefix || "") + "…") + '</code>' +
          '<button class="s-btn-ghost" id="htXoayKhoa" type="button">' + esc(window.t("ht.khoa_xoay")) + '</button></div>' +
        '<div class="cb-hint">' + esc(window.t("ht.khoa_tran")) + '</div>' + accountSettingsHtml(k, md)
      : '<label>Token ' + esc(k.nhan) + ' ' + esc(window.t("cb.token_de_trong")) + '</label>' +
        '<div class="cb-row"><input id="htToken" ' + SECRET + ' placeholder="' + esc(window.t("cb.ph_token")) + '">' +
          '<button class="s-btn-ghost" id="htCheck" type="button">' + esc(window.t("cb.kiem_tra")) + '</button></div>' +
        '<div class="cb-hint" id="htTokenNote">' + (a.external_id ? esc(window.t("cb.dang_dung")) + " " + esc((a.tien_to_ten || "") + a.external_id) : "") + '</div>' +
        // Zalo OA: a dead refresh token is fixed by granting again, with the keys already saved on the account.
        (a.channel === "zalo_oa" ? '<div class="cb-hint ht-zo-oauth"><div>' +
          '<button class="s-btn-ghost" id="htZoOauth" type="button">' + esc(window.t("ht.zo_oauth_lai")) + '</button> ' +
          infoBtn() + '</div>' + infoBody(esc(window.t("ht.zo_oauth_lai_hd"))) +
          '<div id="htZoOauthNote"></div></div>' : "") + accountSettingsHtml(k, md);
    var box = el('<div class="ht-modal"><div class="ht-form">' +
      '<h3>' + esc(window.t("ht.sua_tk")) + ' - ' + esc(a.label) + '</h3>' +
      '<label>' + esc(window.t("ht.lb_nhan_tk")) + '</label>' +
      '<input id="htLabel" value="' + esc(a.label) + '">' +
      phanKhoa +
      (a.bot_id ? '<div class="cb-hint">' + esc(window.t("ht.tk_doi_token_bot", { bot: a.bot_name })) + '</div>' : "") +
      // Đổi brain chủ (0.62.4). Đây là lối thoát khi lỡ thêm tài khoản ở brain khác: không có
      // nó thì chỉ còn cách xoá rồi thêm lại, mà xoá là mất luôn lịch sử hội thoại của nó.
      (a.kind === "bot"
        ? '<label>' + esc(window.t("ht.lb_brain_tk")) + '</label>' +
          '<select id="htBrain"></select>' +
          '<div class="cb-hint">' + esc(window.t("ht.hint_brain_tk")) + '</div>'
        : "") +
      '<div class="ht-form-acts">' +
        // Kênh đã có bot không còn thẻ riêng để bấm Xoá (nó là chip trên thẻ bot), nên nút xoá nằm ở đây.
        (a.kind === "bot" ? '<button class="s-btn-ghost ht-xoa-tk" type="button">' + esc(window.t("ht.xoa_kenh")) + '</button>' : "") +
        '<button class="s-btn-ghost ht-close" type="button">' + esc(window.t("common.cancel")) + '</button>' +
        '<button class="s-btn ht-save" type="button">' + esc(window.t("common.save")) + '</button>' +
      '</div></div></div>');
    document.body.appendChild(box);
    var tokenForm = hasForm ? drawTokenForm(box.querySelector("#htFormTK"), k.token_form, a, null, coveredNetworks()) : null;
    var dong = function () { if (box.parentNode) box.parentNode.removeChild(box); };
    box.onmousedown = function (e) { if (e.target === box) dong(); };
    box.querySelector(".ht-close").onclick = dong;
    var nutXoa = box.querySelector(".ht-xoa-tk");
    if (nutXoa) nutXoa.onclick = function () { dong(); xoaTK(a); };
    veChonBrain(box.querySelector("#htBrain"), a.brain || "");
    var nutXoay = box.querySelector("#htXoayKhoa");
    if (nutXoay) nutXoay.onclick = async function () {
      if (!confirm(window.t("ht.khoa_xn_xoay"))) return;
      try {
        var r = await api("/channels/accounts/" + encodeURIComponent(a.id) + "/rotate-key", { method: "POST", body: fd({}) });
        var dau = box.querySelector("#htKhoaDau");
        if (dau && r.account && r.account.meta) dau.textContent = (r.account.meta.key_prefix || "") + "…";
        md = (r.account && r.account.meta) || md;
        if (r.secret) hienKhoa(r.secret);
      } catch (e) { alert(window.t("ht.loi_doi") + " " + e.message); }
    };
    var nutZo = box.querySelector("#htZoOauth");
    if (nutZo) nutZo.onclick = function () {
      capQuyenZalo({ credentials: box.querySelector("#htToken").value.trim(), accountId: a.id,
                     note: box.querySelector("#htZoOauthNote"), btn: nutZo, onDone: function () {
                       dong();
                       _dauVetTK = "";
                       taiTK(true);
                       if (_tab === "bot" || _tab === "kenh") veTab();
                     } });
    };
    if (box.querySelector("#htCheck")) box.querySelector("#htCheck").onclick = async function () {
      var t = box.querySelector("#htToken").value.trim();
      var note = box.querySelector("#htTokenNote");
      if (!t) { note.textContent = window.t("cb.dan_token"); return; }
      note.textContent = window.t("cb.dang_hoi", { kenh: k.nhan });
      try {
        var r = await api("/channels/verify-token", { method: "POST", body: fd({ channel: a.channel, token: t, account_id: a.id }) });
        uname = r.username || "";
        note.innerHTML = ic("check", { cls: "ic-ok" }) + " " + esc(window.t("cb.dung_bot")) + " <b>" +
          esc((k.tien_to_ten || "") + uname) + "</b> (" + esc(r.bot_name || "") + ")";
      } catch (e) { note.innerHTML = '<span class="cb-warn">' + esc(e.message) + '</span>'; }
    };
    box.querySelector(".ht-save").onclick = async function () {
      try {
        var oBr = box.querySelector("#htBrain");
        var oTok = box.querySelector("#htToken");
        var than = { label: box.querySelector("#htLabel").value.trim(),
                     token: tokenForm ? tokenForm.token() : (oTok ? oTok.value.trim() : ""), bot_username: uname };
        if (tokenForm && than.token) than.dup_ack = tokenForm.ackedNetwork();
        if (oBr) than.brain = oBr.value;   // không có ô (kind account) thì KHÔNG gửi = không đụng
        var oCd = box.querySelectorAll(".ht-cai-dat");
        if (oCd.length) {
          var cd = {};
          oCd.forEach(function (n) { cd[n.dataset.k] = n.value.trim(); });
          than.settings = JSON.stringify(cd);
        }
        await api("/channels/accounts/" + encodeURIComponent(a.id) + "/update", { method: "POST", body: fd(than) });
      } catch (e) { return alert(window.t("ht.loi_doi") + " " + e.message); }
      dong();
      _dauVetTK = "";
      taiTK(true);
      if (_tab === "bot" || _tab === "kenh") veTab();
    };
  }

  // Nhập tin cũ của một tài khoản (0.174.0). Dùng chung cho nút trên thẻ kênh và chip Zalo trên thẻ bot (chatbots.js): kênh đã có bot
  // không hiện thẻ ở mục "Kênh chưa có bot", nên chip là đường duy nhất tới nút này.
  async function nhapTinCu(a, nut) {
    if (!confirm(window.t("ht.xn_nhap_cu", { ten: a.label || a.external_id || a.id }))) return;
    var goc = nut ? nut.innerHTML : "";
    if (nut) { nut.disabled = true; nut.textContent = window.t("ht.dang_nhap_cu"); }
    try {
      var r = await api("/channels/accounts/" + encodeURIComponent(a.id) + "/import-history",
                        { method: "POST", body: fd({ channel: a.channel }) });
      var bao = r.so_tin
        ? window.t("ht.da_nhap_cu", { tin: r.so_tin, chat: r.so_cuoc_chat })
        : window.t("ht.khong_co_tin_cu");
      if (r.het_tran) bao += "\n" + window.t("ht.nhap_cu_het_tran");
      alert(bao);
    } catch (e) { alert(window.t("ht.loi_nhap_cu") + " " + e.message); }
    if (nut) { nut.disabled = false; nut.innerHTML = goc; }
    _dauVetTK = "";
    taiTK(true);
  }

  // Sửa một kênh theo id: chip kênh trên thẻ bot (chatbots.js) gọi vào đây. Chưa nạp danh sách kênh thì nạp rồi mới mở.
  async function suaKenh(id) {
    var tim = function () { return _tk.filter(function (x) { return x.id === id; })[0]; };
    var a = tim();
    if (!a) { try { await taiTK(); } catch (e) {} a = tim(); }
    if (a && a.sua_duoc) moSuaTK(a);
  }

  // Mở trang này từ nơi khác (thẻ bot ở tab Chatbot, console.js) với tab hoặc bộ lọc sẵn.
  // `opts.conv`: one conversation id (the `#ht=<id>` link of a report, console.js). Every filter is put aside, like openChat,
  // so the chat is surely in the list, and the thread opens as soon as the page draws.
  function moTu(opts) {
    _cho = opts || {};
    var convId = parseInt(_cho.conv, 10);
    if (convId > 0) {
      _cho = {}; _chon = convId; _msgs = []; _conv = null; _dauVetTin = ""; _vetMeta = "";
    }
    var tabMo = chuanTab(_cho.tab || "");
    _tab = TABS.indexOf(tabMo) >= 0 ? tabMo : "inbox";
    if (_host && document.body.contains(_host)) { veTabs(); veTab(); return; }
    try { var s = window.Alpine && Alpine.store("nav"); if (s && s.go) s.go("conversations"); } catch (e) {}
  }

  window.JavisConversations = { render: render, mo: moTu, chonTab: chonTab,
                               themTaiKhoan: moThemTK, suaKenh: suaKenh, tenBrain: tenBrain, nhapTinCu: nhapTinCu };
})();
