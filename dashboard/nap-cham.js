/* nap-cham.js - nạp code của từng trang khi cần (0.417.0).

   Đo ngày 30/10/2026: lúc mở app, 72% code JS được tải và đọc nhưng không hề chạy, vì đó là code của các trang khác
   (Nhóm, Hội thoại, Chatbot, Store, Thống kê, Webhook...). Các file LỚN mà chỉ một trang dùng giờ không còn nằm trong
   index.html; danh sách của chúng nằm trong khối <script id="javis-lazy"> (máy chủ gắn khoá ?v= y như mọi file khác).

   CSS riêng của một trang (inbox-v5.css, inbox-compact.css của trang Hội thoại) đi cùng nhóm, đứng trước JS, và trang
   chỉ vẽ khi nó đã áp xong. Nạp sau style.css/console.css y như vị trí cũ cuối index.html, nên thứ tự ưu tiên không đổi.

   Hai đường nạp, để không có chỗ nào thấy "module chưa sẵn sàng":
   - TRANG: console.js renderPage chờ `JavisNapCham.cho(nhóm)` trước khi vẽ trang đó. Chỗ gọi chéo (thông báo mở một
     nhóm Teams, nút Store ở trang Cộng sự...) cũng chờ đúng nhóm nó cần.
   - Background loading is limited to recent and common groups. All other groups wait for demand.

   Files execute in declaration order. A failed download can be retried on the next visit. */
(function () {
  "use strict";

  var NHOM = null;           // tên nhóm -> [url]
  var daNap = {};            // url -> Promise
  var dangNhom = {};         // tên nhóm -> Promise
  var xongNhom = {};         // tên nhóm -> true khi mọi file đã chạy

  function bang() {
    if (NHOM) return NHOM;
    try { NHOM = JSON.parse(document.getElementById("javis-lazy").textContent || "{}"); } catch (e) { NHOM = {}; }
    return NHOM;
  }

  // .css thành <link> (chờ nó áp xong rồi mới báo xong, để trang không vẽ lúc chưa có kiểu), .js thành <script>.
  function napFile(url) {
    if (daNap[url]) return daNap[url];
    daNap[url] = new Promise(function (xong) {
      var laCss = /\.css(\?|$)/.test(url);
      var s = document.createElement(laCss ? "link" : "script");
      if (laCss) { s.rel = "stylesheet"; s.href = url; } else { s.src = url; s.async = false; }
      s.onload = function () {
        xong(true);
        if (window.JavisCheckLazyAsset) window.JavisCheckLazyAsset(url);
      };
      s.onerror = function () { delete daNap[url]; xong(false); };
      (laCss ? document.head : document.body).appendChild(s);
    });
    return daNap[url];
  }

  // Nạp một nhóm (hay một danh sách nhóm). Trả Promise xong khi mọi file đã chạy.
  // 2026-11-05: every file of the group is requested AT ONCE. Before, each waited for the one before it to finish, so a
  // page of five files paid five round trips in a row (through Cloudflare, easily a second). Order is still kept:
  // scripts are inserted in the declared order with async=false, and browsers run such scripts in insertion order
  // while downloading them in parallel. CSS goes in first, as before.
  function cho(ten) {
    if (Array.isArray(ten)) return Promise.all(ten.map(cho));
    var ds = bang()[ten];
    if (!ds) return Promise.resolve(false);
    if (dangNhom[ten]) return dangNhom[ten];
    var p = Promise.all(ds.map(napFile));
    dangNhom[ten] = p.then(function (results) {
      if (results.includes(false)) { delete dangNhom[ten]; return false; }
      xongNhom[ten] = true;
      return true;
    });
    return dangNhom[ten];
  }

  function daXong(ten) {
    return Array.isArray(ten) ? ten.every(daXong) : !!xongNhom[ten] || !bang()[ten];
  }

  // Nạp nhóm rồi gọi fn: dùng cho chỗ gọi chéo sang module của trang khác (bấm thông báo, nút Store...). Nhóm đã nạp thì
  // gọi NGAY, cùng nhịp với cú bấm, để những việc trình duyệt chỉ cho làm trong cú bấm (mở cửa sổ, chọn file) vẫn chạy.
  function goi(ten, fn) {
    if (daXong(ten)) { try { return Promise.resolve(fn()); } catch (e) { return Promise.reject(e); } }
    return cho(ten).then(function () { return fn(); });
  }

  // The pages people open most go first in the background load (2026-11-05): the Tasks page used to be the last group.
  // editor (2026-11-30): the file editors (toolbar and the editor opened from chat), needed the moment a file opens.
  var UU_TIEN = ["congviec", "teams", "nhiemvu", "editor", "hoithoai"];
  var historyKey = "javis.recentModules";
  function recent() {
    try {
      return JSON.parse(localStorage.getItem(historyKey) || "[]")
        .filter(function (k) { return typeof k === "string" && Array.isArray(bang()[k]); }).slice(0, 4);
    } catch (e) { return []; }
  }
  function remember(groups) {
    // Only module names, never an account, a chat or a URL.
    var list = Array.from(new Set(groups.concat(recent()))).slice(0, 4);
    try { localStorage.setItem(historyKey, JSON.stringify(list)); } catch (e) {}
  }
  function idle(fn) {
    if (window.requestIdleCallback) window.requestIdleCallback(fn, { timeout: 4000 });
    else setTimeout(fn, 50);
  }
  function napNen() {
    var nav = window.navigator || {}, link = nav.connection || {};
    var small = nav.deviceMemory && nav.deviceMemory <= 2 || link.effectiveType === "3g";
    var member = window.JavisAccount && window.JavisAccount.member();
    var plan = member ? ["teams", "editor"] : recent().concat(UU_TIEN, ["packs", "apps", "settings"]);
    var queue = Array.from(new Set(plan)).slice(0, small ? 2 : 8);
    function next() {
      if (document.hidden || link.saveData || /2g$/.test(link.effectiveType)) return;
      while (queue.length && daXong(queue[0])) queue.shift();
      if (queue.length) cho(queue.shift()).then(function () { if (queue.length) idle(next); });
    }
    next();
  }
  function henNen() {
    function start() { setTimeout(function () { idle(napNen); }, 600); }
    if (document.readyState === "complete") start(); else window.addEventListener("load", start);
  }

  window.JavisNapCham = { cho: cho, goi: goi, daXong: daXong, remember: remember, nhom: function () { return bang(); } };

  // file-editor.js is in the lazy group "editor" (2026-11-30). Until it runs, these stand in for what it puts on window,
  // so a file link or a PDF pressed before the background load still opens: the call waits for the group, then goes to
  // the real function. A group that failed to load leaves the stand-in in place, and the call then does nothing.
  if (typeof window.JavisEditFile !== "function") {
    var editFile = function (rel) { cho("editor").then(function () { if (window.JavisEditFile !== editFile) window.JavisEditFile(rel); }); };
    var fileEditor = {
      open: editFile,
      openPdf: function (url, name) {
        cho("editor").then(function () { if (window.JavisFileEditor !== fileEditor) window.JavisFileEditor.openPdf(url, name); });
      },
      close: function () {},
    };
    window.JavisEditFile = editFile;
    window.JavisFileEditor = fileEditor;
  }
  henNen();
})();
