/* push.js - đăng ký thông báo đẩy của trình duyệt (Web Push).

   Ba luật giữ cho phần này không thành phiền phức:

   1. KHÔNG bao giờ tự hỏi quyền lúc tải trang. Trình duyệt tính một lời xin quyền không do
      người dùng bấm là spam, và Chrome chặn vĩnh viễn miền đó sau vài lần bị từ chối - tức
      là hỏng luôn cả những lần sau khi người ta THẬT SỰ muốn bật. Chỉ hỏi khi bấm nút.
   2. Không có secure context thì ẩn hẳn nút, kèm lý do. Web Push đòi https (localhost được
      tính là an toàn); Javis chạy trần bằng IP LAN qua http là không có cách nào lách.
   3. Hụt push không bao giờ đồng nghĩa mất tin: nội dung nằm trong hòm thư ở server. Nút
      này chỉ bật/tắt cái chuông cửa.
*/
(function () {
  "use strict";
  var reg = null;

  function coHoTro() {
    return ("serviceWorker" in navigator) && ("PushManager" in window) && ("Notification" in window);
  }
  function antoan() { return window.isSecureContext === true; }

  // Người dùng bấm Tắt trên trình duyệt này (0.223.0). Tắt chỉ huỷ đăng ký, quyền thông báo của trình duyệt vẫn là
  // "granted" (trang web không tự thu lại quyền được), nên thiếu dấu này thì tuNoiLai thấy quyền còn và lặng lẽ bật lại ở
  // lần tải trang sau. Chủ dự án 19/10: "tắt thông báo đẩy ở máy tính xong nó tự bật lên".
  var KHOA_TAT = "javis.push.off";
  function daTat() { try { return localStorage.getItem(KHOA_TAT) === "1"; } catch (e) { return false; } }
  function nhoTat(tat) {
    try { if (tat) localStorage.setItem(KHOA_TAT, "1"); else localStorage.removeItem(KHOA_TAT); } catch (e) {}
  }

  function vichLyDo() {
    if (!antoan()) return window.t("push.err_khong_https");
    if (!coHoTro()) return window.t("push.err_khong_ho_tro");
    if (Notification.permission === "denied") return window.t("push.err_bi_chan");
    return "";
  }

  function b64ToU8(base64) {
    var pad = "=".repeat((4 - (base64.length % 4)) % 4);
    var raw = atob((base64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  async function dangKySW() {
    if (reg) return reg;
    if (!coHoTro() || !antoan()) return null;
    // scope "/" chạy được vì server trả /sw.js từ gốc site kèm Service-Worker-Allowed.
    reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    await navigator.serviceWorker.ready;
    return reg;
  }

  async function dangBat() {
    if (!coHoTro() || !antoan() || Notification.permission !== "granted") return false;
    try {
      var r = await dangKySW();
      if (!r) return false;
      return !!(await r.pushManager.getSubscription());
    } catch (e) { return false; }
  }

  async function bat() {
    var vi = vichLyDo();
    if (vi) return { ok: false, error: vi };
    try {
      var quyen = await Notification.requestPermission();
      if (quyen !== "granted") return { ok: false, error: window.t("push.err_chua_cho_phep") };
      var r = await dangKySW();
      if (!r) return { ok: false, error: window.t("push.err_service_worker") };
      var key = (await (await fetch("/push/key")).json()).key;
      if (!key) return { ok: false, error: window.t("push.err_thieu_vapid") };
      var sub = await r.pushManager.getSubscription();
      // Khoá server đổi (state bị xoá, dựng lại máy) thì đăng ký cũ vô dụng - huỷ rồi đăng
      // ký lại thay vì im lặng giữ một cái không bao giờ nhận được gì.
      if (sub) {
        var cu = sub.options && sub.options.applicationServerKey;
        var khop = cu && btoa(String.fromCharCode.apply(null, new Uint8Array(cu)))
          .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "") === key;
        if (!khop) { try { await sub.unsubscribe(); } catch (e) {} sub = null; }
      }
      if (!sub) {
        sub = await r.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToU8(key) });
      }
      var res = await fetch("/push/subscribe", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ subscription: sub.toJSON(), nhan: navigator.userAgent.slice(0, 110) }),
      });
      var d = await res.json();
      if (d.ok) nhoTat(false);
      return d.ok ? { ok: true } : { ok: false, error: d.error || window.t("push.err_may_chu_tu_choi") };
    } catch (e) {
      return { ok: false, error: (e && e.message) || String(e) };
    }
  }

  async function tat() {
    nhoTat(true);      // nhớ TRƯỚC khi huỷ: huỷ hỏng giữa chừng thì lần tải sau cũng không tự bật lại
    try {
      var r = await dangKySW();
      var sub = r && (await r.pushManager.getSubscription());
      if (sub) {
        await fetch("/push/unsubscribe", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ endpoint: sub.endpoint }),
        });
        await sub.unsubscribe();
      }
      return { ok: true };
    } catch (e) { return { ok: false, error: (e && e.message) || String(e) }; }
  }

  // Trả về kết quả theo TỪNG thiết bị. Bản đầu chỉ hỏi "có gửi được không" nên máy tính
  // nhận được là coi như xong, còn điện thoại hỏng thì im lặng - đúng lỗi chủ repo gặp.
  async function thu() {
    try {
      var d = await (await fetch("/push/test", { method: "POST" })).json();
      var tb = d.devices || [];
      if (!tb.length) return { ok: false, error: window.t("push.err_chua_co_thiet_bi") };
      var hong = tb.filter(function (x) { return !x.ok; });
      if (!hong.length) return { ok: true, so: tb.length };
      var mot = hong[0];
      return { ok: false, so: tb.length, soHong: hong.length,
               error: window.t("push.err_dv_khong_nhan", { dv: mot.dich_vu })
                 + (mot.ma ? " (HTTP " + mot.ma + ")" : "")
                 + (mot.loi ? ": " + String(mot.loi).slice(0, 90) : "") };
    } catch (e) { return { ok: false, error: (e && e.message) || String(e) }; }
  }

  // Danh sách thiết bị đang nhận (theo máy chủ), để màn hình nói được "2 thiết bị".
  async function thietBi() {
    try { return (await (await fetch("/push/key")).json()).devices || []; }
    catch (e) { return []; }
  }

  // Bấm vào thông báo khi Javis đang mở: service worker focus đúng tab này rồi nhắn sang.
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message", function (ev) {
      var d = ev.data || {};
      if (d.type === "javis-which-session") {
        // sw.js asks which chat this tab shows before a "Javis has answered" notice: same chat = no notice.
        var sid = "";
        try { sid = (window.JavisSessions && window.JavisSessions.current()) || ""; } catch (e) {}
        try { if (ev.ports && ev.ports[0]) ev.ports[0].postMessage({ session_id: sid }); } catch (e) {}
        return;
      }
      if (d.type !== "javis-open-inbox") return;
      try { if (window.JavisInbox) window.JavisInbox.moTu(d.url || ""); } catch (e) {}
    });
  }

  // Presence (owner, 2026-11-23: "I read the answer on the computer and the phone still buzzes"). sw.js only sees the
  // tabs of its own device, so every tab also tells the server which chat it shows and whether the owner is in front
  // of it: visible, and the window focused or touched in the last two minutes (talking to Javis while looking at
  // another window still counts). While a chat is read anywhere, an answer in it rings no device (push_presence.py).
  // Sent on every change, then every 30 s while active; "inactive" goes out the moment the tab is hidden.
  var TAB_ID = Math.random().toString(36).slice(2) + Date.now().toString(36);
  var lastInput = Date.now(), lastSent = 0, lastKey = "";
  function presenceState() {
    var sid = "";
    try { sid = (window.JavisSessions && window.JavisSessions.current()) || ""; } catch (e) {}
    var visible = document.visibilityState === "visible";
    var focused = false;
    try { focused = document.hasFocus(); } catch (e) {}
    return { session_id: String(sid), active: !!(sid && visible && (focused || Date.now() - lastInput < 120000)) };
  }
  // Is the owner reading this chat in this tab right now: in front of them (as above) and its messages on screen? On a
  // computer the Javis screen stays laid out under the other pages, so there the chat counts only inside the page itself
  // (#cview, where the Chat page takes it).
  function reading(sid) {
    var st = presenceState(), area = document.getElementById("chatArea");
    if (!sid || !st.active || st.session_id !== String(sid) || !area || !area.getClientRects().length) return false;
    return !document.body.classList.contains("in-console") || !!area.closest("#cview");
  }
  function sendPresence(force) {
    var st = presenceState(), key = st.session_id + "|" + st.active, now = Date.now();
    if (!force && key === lastKey && (!st.active || now - lastSent < 30000)) return;
    if (!lastKey && !st.active && !force) { lastKey = key; return; }   // nothing to retract on a tab never active
    lastKey = key; lastSent = now;
    var body = JSON.stringify({ tab: TAB_ID, session_id: st.session_id, active: st.active });
    try {
      if (!st.active && navigator.sendBeacon) {
        navigator.sendBeacon("/push/presence", new Blob([body], { type: "application/json" }));
        return;
      }
      fetch("/push/presence", { method: "POST", headers: { "Content-Type": "application/json" }, body: body,
                                keepalive: true }).catch(function () {});
    } catch (e) {}
  }
  function touched() { lastInput = Date.now(); sendPresence(false); }
  function startPresence() {
    // Not on a member's page (2026-12-17): /push/presence is an owner route, and sendBeacon passes the member fetch net.
    if (window.JavisAccount && window.JavisAccount.member()) return;
    ["pointerdown", "keydown", "wheel", "touchstart"].forEach(function (n) {
      window.addEventListener(n, touched, { passive: true, capture: true });
    });
    document.addEventListener("visibilitychange", function () { sendPresence(false); });
    window.addEventListener("focus", function () { sendPresence(false); });
    window.addEventListener("blur", function () { setTimeout(function () { sendPresence(false); }, 50); });
    window.addEventListener("pagehide", function () {
      lastKey = "x"; lastInput = 0;
      try {
        navigator.sendBeacon && navigator.sendBeacon("/push/presence", new Blob([JSON.stringify(
          { tab: TAB_ID, session_id: "", active: false })], { type: "application/json" }));
      } catch (e) {}
    });
    // A chat switch has no single event to hang on: a cheap local check every 5 s, a request only on change or heartbeat.
    setInterval(function () { sendPresence(false); }, 5000);
  }
  // A missing browser API (an old engine, a test harness) costs only the presence report, never the push switch.
  try { startPresence(); } catch (e) {}

  // Đã cấp quyền từ lần trước thì lặng lẽ đăng ký lại lúc tải trang. Không hỏi gì cả - việc
  // hỏi đã xong rồi; đây chỉ là dựng lại đăng ký sau khi xoá cache hoặc đổi khoá server.
  // Trừ khi người dùng đã bấm Tắt ở trình duyệt này: khi đó chỉ nút Bật mới bật lại.
  function tuNoiLai() {
    if (!coHoTro() || !antoan() || Notification.permission !== "granted" || daTat()) return;
    setTimeout(function () { bat(); }, 2500);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", tuNoiLai);
  else tuNoiLai();

  window.JavisPush = { batDuoc: function () { return coHoTro() && antoan(); },
                       lyDo: vichLyDo, dangBat: dangBat, bat: bat, tat: tat, thu: thu,
                       thietBi: thietBi, reading: reading };
})();
