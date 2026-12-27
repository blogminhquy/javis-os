/* Chuông thông báo: đọc rồi thì ẩn, Đọc tất cả là trống, mỗi tin có nút ... (0.408.0; một danh sách có nút lọc từ 2026-11-29).

       node tests/js/test_chuong_an_da_doc.js

   Chủ repo (2026-10-29): "khi anh đã đọc rồi nó phải ẩn các thông báo đi, ấn đọc tất cả phải xoá
   hết các thông báo đi và có nút x để xoá thông báo đó khỏi hàng đợi", và "anh đã ấn Không cần
   báo rồi nhưng nó vẫn hiện ra".

   Chạy THẬT notifications.js trên một trang giả tối thiểu (không jsdom): server giả trả hòm thư và
   tin tức, rồi soi HTML danh sách mà file vẽ ra. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const JS = fs.readFileSync(path.join(ROOT, "dashboard", "notifications.js"), "utf8");
const PANEL = fs.readFileSync(path.join(ROOT, "dashboard", "bell-panel.js"), "utf8");
const VI = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const EN = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));

const fails = [];
const check = (name, cond, extra) => {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
};

// ---- fake page ----
const els = {};
function el(id) {
  if (!els[id]) {
    els[id] = {
      id, hidden: false, innerHTML: "", textContent: "", disabled: false, dataset: {}, className: "",
      _h: {}, classList: { toggle() {}, add() {}, remove() {} },
      addEventListener(ev, fn) { (this._h[ev] = this._h[ev] || []).push(fn); },
      setAttribute() {}, querySelector: () => null, querySelectorAll: () => [],
    };
  }
  return els[id];
}
const store = {};
global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
global.document = { readyState: "complete", hidden: false, getElementById: el, addEventListener() {} };
global.location = { search: "", pathname: "/", origin: "http://x" };
global.history = { replaceState() {} };
global.window = global;
window.t = (k, p) => {
  let s = VI[k] || k;
  if (p) Object.keys(p).forEach((n) => { s = s.replace("{" + n + "}", p[n]); });
  return s;
};
window.addEventListener = () => {};
window.ic = (n) => '<svg data-ic="' + n + '"></svg>';

let thu = [
  { id: "a1", kind: "report", title: "Chưa đọc 1", body: "x", ts: 1, read: false },
  { id: "a2", kind: "report", title: "Đã đọc 1", body: "x", ts: 1, read: true },
  { id: "a3", kind: "report", title: "Đã đọc 2", body: "x", ts: 1, read: true },
  { id: "q1", kind: "report", group: "question", title: "Cần bạn 1", body: "x", ts: 2, read: false, session_id: "s1" },
];
const goi = [];
global.fetch = (url, opt) => {
  goi.push([url, opt && opt.body]);
  let d = {};
  if (url.startsWith("/inbox?")) d = { items: thu, unread: thu.filter((x) => !x.read).length };
  else if (url === "/notifications") d = { items: [{ id: "n1", kind: "community", title: "Tin 1" }, { id: "n2", kind: "community", title: "Tin 2" }] };
  else if (url === "/notifications/read") d = { read: [] };
  else if (url === "/inbox/read") {
    const b = JSON.parse((opt && opt.body) || "{}");
    thu.forEach((x) => { if (b.all || (b.ids || []).includes(x.id) || b.id === x.id) x.read = true; });
    d = { ok: true, unread: thu.filter((x) => !x.read).length };
  }
  return Promise.resolve({ ok: true, json: () => Promise.resolve(d) });
};
const cho = () => new Promise((r) => setTimeout(r, 20));

new Function(PANEL)();   // bell-panel.js loads lazily in the app; here it is simply there first
new Function(JS)();
const list = el("notificationList");

(async () => {
  await cho();
  let h = list.innerHTML;
  check("một danh sách: chỉ hiện thông báo chưa đọc", h.includes("Chưa đọc 1") && h.includes("Cần bạn 1") && !h.includes("Đã đọc 1"), h.slice(0, 200));
  // Two read inbox notices, plus the two news items a first opening marks read (only important news starts unread).
  check("cuối danh sách có dòng xem lại thông báo đã đọc (đếm đúng 4: 2 thư, 2 tin chung)",
    h.includes("data-noti-xemdadoc") && h.includes(VI["noti.show_read"].replace("{count}", "4")), h.slice(-200));
  check("mỗi tin có nút ... (thay cho nút X trên thẻ)", (h.match(/data-noti-more/g) || []).length >= 2);
  check("tin cần bạn có màu riêng và nút chính ngay trên thẻ", /class="noti-row c-need unread/.test(h) && h.includes("data-noti-go"));
  check("tin kết quả việc là màu xanh lá", /class="noti-row c-done unread/.test(h));
  check("tin chia theo ngày", h.includes('class="noti-day"'));

  // The filter menu, through the panel's own click handler: pick "Needs you", then "Mark these read".
  const pick = (f) => el("notificationPanel")._h.click.forEach((fn) =>
    fn({ target: { closest: (sel) => (sel === "[data-f]" ? { dataset: { f } } : null) } }));
  pick("need");
  await cho();
  h = list.innerHTML;
  check("lọc Cần bạn: chỉ còn tin cần bạn", h.includes("Cần bạn 1") && !h.includes("Chưa đọc 1"), h.slice(0, 200));
  check("nút đọc hết đổi tên theo loại đang xem", el("notificationReadAll").textContent === VI["noti.read_all_cat"]);
  el("notificationReadAll")._h.click.forEach((f) => f());
  await cho();
  check("Đọc hết mục này chỉ gửi id của loại đó", goi.some(([u, b]) => u === "/inbox/read" && String(b) === '{"ids":["q1"]}'),
    JSON.stringify(goi.filter(([u]) => u === "/inbox/read")));
  pick("all");
  await cho();
  h = list.innerHTML;
  check("về Tất cả: tin loại khác vẫn chưa đọc", h.includes("Chưa đọc 1") && !h.includes("Cần bạn 1"), h.slice(0, 200));

  // "Đọc hết" with the filter on All (the real button handler)
  el("notificationReadAll")._h.click.forEach((f) => f());
  await cho();
  h = list.innerHTML;
  check("bấm Đọc hết: danh sách trống, nói rõ không còn gì mới",
    !h.includes("Chưa đọc 1") && !h.includes("Cần bạn 1") && h.includes(VI["noti.empty_title"]), h.slice(0, 300));
  check("Đọc hết đi qua server", goi.some(([u, b]) => u === "/inbox/read" && String(b).includes('"all":true')));
  check("bấm xong có một dòng nói đã đọc bao nhiêu", h.includes('class="noti-flash"') && h.includes(VI["noti.read_done"].replace("{count}", "1")), h.slice(0, 200));
  check("vẫn còn đường xem lại các thông báo đã đọc", h.includes("data-noti-xemdadoc"));
  check("tin chung cũng đã đọc, không còn hiện", !h.includes("Tin 1"), h.slice(0, 200));

  // ---- source contract for the click paths a fake page cannot click ----
  check("Xoá trong menu ... gọi /inbox/delete", /fetch\("\/inbox\/delete"/.test(JS) && /else if \(act === "delete"\) A\.xoaThu\(x\.it\);/.test(PANEL));
  check("Ẩn tin tức trong menu ... ẩn hẳn tin đó trên máy này", /function anTin\(id\)/.test(JS) && /S\.an\.has\(String\(x\.id\)\)/.test(PANEL)
    && /else if \(act === "hide"\) A\.anTin\(x\.it\.id\);/.test(PANEL));
  check("Enter chỉ mở tin khi chính dòng tin được chọn (không phải nút ... bên trong)", /e\.target !== row/.test(PANEL));
  check("Có ích / Không cần báo vẫn gửi cho Javis Core qua /inbox/react", /A\.guiPhanHoi\(x\.it, act\)/.test(PANEL) && /"\/inbox\/react"/.test(JS)
    && /data-pa="' \+ act/.test(PANEL) && /b\("needed", "bell"/.test(PANEL) && /b\("not_needed", "bell-off"/.test(PANEL));
  check("Không cần báo cũng đánh dấu đã đọc, nên thẻ rời danh sách",
    /if \(body\.axis === "not_needed"\) \{[\s\S]{0,200}readItems\(\[item\]\);/.test(JS));

  for (const k of ["noti.dismiss", "noti.show_read", "noti.hide_read", "noti.empty_title", "noti.mk_useful", "noti.mk_mute"]) {
    check("có chữ " + k + " cả tiếng Việt lẫn tiếng Anh", !!VI[k] && !!EN[k]);
  }

  console.log("");
  if (fails.length) { console.log("FAIL - test_chuong_an_da_doc: " + fails.length); process.exit(1); }
  console.log("OK - test_chuong_an_da_doc: all pass");
})();
