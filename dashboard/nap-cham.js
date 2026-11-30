/* nap-cham.js - nạp code của từng trang khi cần (0.417.0).

   Đo ngày 30/10/2026: lúc mở app, 72% code JS được tải và đọc nhưng không hề chạy, vì đó là code của các trang khác
   (Nhóm, Hội thoại, Chatbot, Store, Thống kê, Webhook...). Các file LỚN mà chỉ một trang dùng giờ không còn nằm trong
   index.html; danh sách của chúng nằm trong khối <script id="javis-lazy"> (máy chủ gắn khoá ?v= y như mọi file khác).

   CSS riêng của một trang (inbox-v5.css, inbox-compact.css của trang Hội thoại) đi cùng nhóm, đứng trước JS, và trang
   chỉ vẽ khi nó đã áp xong. Nạp sau style.css/console.css y như vị trí cũ cuối index.html, nên thứ tự ưu tiên không đổi.

   Hai đường nạp, để không có chỗ nào thấy "module chưa sẵn sàng":
   - TRANG: console.js renderPage chờ `JavisNapCham.cho(nhóm)` trước khi vẽ trang đó. Chỗ gọi chéo (thông báo mở một
     nhóm Teams, nút Store ở trang Cộng sự...) cũng chờ đúng nhóm nó cần.
   - NỀN: trang mở xong và rảnh thì nạp nốt mọi nhóm, lần lượt, đúng thứ tự cũ trong index.html. Nên hầu như lúc người
     dùng bấm sang trang khác thì code đã nằm sẵn, chỉ khác là nó không còn chặn lúc mở app.

   File trong một nhóm chạy ĐÚNG thứ tự khai (nhóm sau có thể dựa vào nhóm trước); hỏng một file thì nhóm vẫn báo xong để
   trang tự hiện câu "chưa sẵn sàng" như cũ, không treo. */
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
      s.onload = function () { xong(true); };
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
    dangNhom[ten] = p.then(function () { xongNhom[ten] = true; return true; });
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
  function napNen() {
    var ten = Object.keys(bang()).sort(function (a, b) {
      var ia = UU_TIEN.indexOf(a), ib = UU_TIEN.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    });
    ten.reduce(function (truoc, t) { return truoc.then(function () { return cho(t); }); }, Promise.resolve());
  }
  function henNen() {
    var chay = function () { setTimeout(function () { (window.requestIdleCallback || setTimeout)(napNen, { timeout: 4000 }); }, 600); };
    if (document.readyState === "complete") chay(); else window.addEventListener("load", chay);
  }

  window.JavisNapCham = { cho: cho, goi: goi, daXong: daXong, nhom: function () { return bang(); } };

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
