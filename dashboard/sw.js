/* Service worker của Javis - CHỈ để nhận thông báo đẩy.

   Cố ý KHÔNG cache gì cả. Javis là app tự host, người dùng cập nhật bằng cách kéo bản mới
   rồi tải lại trang; một service worker có cache sẽ phục vụ bản cũ và biến mỗi lần nâng cấp
   thành một cuộc đi tìm "sao sửa rồi mà không thấy đổi". Đổi lại, file này chỉ làm đúng hai
   việc: hiện thông báo, và đưa người dùng về đúng chỗ khi họ bấm vào.

   Phục vụ từ GỐC site qua route /sw.js (xem main.service_worker) để phạm vi điều khiển là "/",
   không phải "/static/".

   0.418.0, MỘT NGOẠI LỆ HẸP: đường lùi khi KHÔNG với tới máy chủ. Khách báo 30/10/2026: bấm cập nhật, trang mở lại
   giữa lúc máy chủ (hay đường hầm Cloudflare trước nó) còn khởi động và vỡ hẳn. Mở trang "/" và tải từ điển chữ
   (/static/i18n/*.json) vẫn LUÔN hỏi máy chủ trước và dùng bản mới. Chỉ khi máy chủ không trả lời được (mất mạng, 502,
   503, 504, 520-530) mới đưa ra bản tốt gần nhất đã thấy, để người dùng thấy Javis kèm dải "Đang kết nối lại" thay cho
   trang lỗi. Bản đó có thể cũ hơn máy chủ: freshness.js hỏi phiên bản ngay khi máy chủ lên lại và tải lại trang khi
   lệch. Mọi yêu cầu khác service worker không đụng tới, nên lý do "không cache" ở trên vẫn nguyên. */
// v2 (2026-12-17): a store from before the member rule below may hold a member's page; activate drops it.
const KHO = "javis-khung-v2";
const tam = (s) => s === 502 || s === 503 || s === 504 || (s >= 520 && s <= 530);

function khoaKhung(req) {
  if (req.method !== "GET") return "";
  const u = new URL(req.url);
  if (u.origin !== self.location.origin) return "";
  if (req.mode === "navigate" && u.pathname === "/") return u.origin + "/";
  if (/^\/static\/i18n\/[a-z]{2,3}\.json$/.test(u.pathname)) return u.origin + u.pathname;
  return "";
}

// A page "/" served to a signed-in account that is not the owner (main.root sends X-Javis-Member: 1) is never kept:
// "/" differs per account since 2026-12-17 (javis-fresh `member`), and the copy is shared by everyone on this browser,
// so the owner could be handed a member's dashboard during a restart, or the reverse. Only the owner's page (or a
// signed-out one) is kept. account-mode.js reloads once if the page it got does not match who is signed in.
// The copy handed out says so on <html> (2026-12-31): the account written in it is the one it was kept from, so
// chat-cache.js draws the kept chats only when they are of that account, and removes nobody's.
function keepable(key, r) {
  if (!r.ok || r.redirected) return false;
  const member = key.slice(-1) === "/" && !!(r.headers && r.headers.get) && r.headers.get("X-Javis-Member") === "1";
  return !member;
}

self.addEventListener("install", (e) => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil((async () => {
  // Kho của phiên bản trước (đổi tên KHO) thì dọn.
  for (const k of await caches.keys()) if (k.indexOf("javis-khung-") === 0 && k !== KHO) await caches.delete(k);
  await self.clients.claim();
})()));

self.addEventListener("fetch", (event) => {
  const khoa = khoaKhung(event.request);
  if (!khoa) return;   // không gọi respondWith: trình duyệt tự đi như không có service worker
  event.respondWith((async () => {
    try {
      const r = await fetch(event.request);
      if (keepable(khoa, r)) {
        const kho = await caches.open(KHO);
        await kho.put(khoa, r.clone()).catch(() => {});
        return r;
      }
      if (r.ok) return r;
      if (tam(r.status)) { const cu = await handOut(khoa); if (cu) return cu; }
      return r;
    } catch (loi) {
      const cu = await handOut(khoa);
      if (cu) return cu;
      throw loi;
    }
  })());
});

async function handOut(khoa) {
  const cu = await caches.match(khoa);
  if (!cu || khoa.slice(-1) !== "/") return cu;
  const html = (await cu.text()).replace(/<html\b/i, '<html data-kept-page="1"');
  const headers = new Headers(cu.headers);
  headers.delete("Content-Encoding"); headers.delete("Content-Length");   // the text above is already unpacked
  return new Response(html, { status: 200, headers });
}

// Which chat a tab shows (push.js answers). null = no answer within 600 ms.
function askSession(client) {
  return new Promise((resolve) => {
    let done = false;
    const ch = new MessageChannel();
    const finish = (v) => { if (!done) { done = true; resolve(v); } };
    ch.port1.onmessage = (ev) => finish(String((ev.data && ev.data.session_id) || ""));
    setTimeout(() => finish(null), 600);
    try { client.postMessage({ type: "javis-which-session" }, [ch.port2]); } catch (e) { finish(null); }
  });
}

self.addEventListener("push", (event) => {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch (e) { d = { body: (event.data && event.data.text()) || "" }; }
  const title = d.title || "Javis";
  const opts = {
    body: d.body || "",
    icon: "/static/icon-192.png",
    badge: "/static/icon-192.png",
    // tag: thông báo cùng tag thì cái mới ĐÈ cái cũ thay vì xếp chồng. Server đặt tag theo
    // id mẩu thư nên mỗi kết quả đúng một dòng, gửi lại không nhân đôi.
    tag: d.tag || "javis",
    data: { url: d.url || "/", nid: d.nid || "" },
    renotify: true,
  };
  event.waitUntil((async () => {
    // quiet_if_visible: the server sends it for something the owner may be watching already (a long chat turn that
    // just ended). A device where Javis is open and in front of them needs no notification: the answer is on screen.
    if (d.quiet_if_visible) {
      const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const front = list.filter((c) => c.visibilityState === "visible" && c.focused);
      if (front.length) {
        // session_id (2026-11-17): only a tab showing THAT chat counts as watching; another chat open on screen still
        // gets the notice. A tab that does not answer (an older page) keeps the old rule: in front = watching.
        if (!d.session_id) return;
        const shown = await Promise.all(front.map(askSession));
        if (shown.some((sid) => sid === null || sid === d.session_id)) return;
      }
    }
    await self.registration.showNotification(title, opts);
  })());
});

// What the owner did with a push (owner, 2026-11-23): a tap or a swipe teaches Javis which kinds are worth a buzz
// (server/push_policy.py). Fire and forget: a lost report only means one data point less.
function engage(notification, ev) {
  const nid = notification && notification.data && notification.data.nid;
  if (!nid) return Promise.resolve();
  return fetch("/push/engage", { method: "POST", headers: { "Content-Type": "application/json" },
                                 body: JSON.stringify({ nid: nid, ev: ev }) }).catch(() => {});
}

self.addEventListener("notificationclose", (event) => {
  event.waitUntil(engage(event.notification, "close"));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil((async () => {
    await engage(event.notification, "open");
    const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    // Đã mở Javis ở đâu đó thì FOCUS đúng tab đó rồi nhắn cho nó mở mẩu thư, chứ đừng mở
    // thêm một tab thứ hai - người dùng sẽ có hai bản Javis chạy song song, mỗi bản một
    // hội thoại, và không hiểu vì sao.
    for (const c of list) {
      if (c.url && new URL(c.url).origin === self.location.origin) {
        try { c.postMessage({ type: "javis-open-inbox", url: url }); } catch (e) {}
        return c.focus();
      }
    }
    return self.clients.openWindow(url);
  })());
});
