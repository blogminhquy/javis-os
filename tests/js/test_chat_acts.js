/* Test hang nut duoi tin nhan (chat-acts.js). Chay tay / CI:
       node dashboard/test_chat_acts.js
   KHONG can trinh duyet: chi test ham thuan + mot vai node DOM gia.
   Ghi chu: KHONG dung ky tu em dash o bat ky dau. */
const A = require("../../dashboard/chat-acts.js");

let fails = [];
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails.push(name);
}
function has(h, s) { return h.indexOf(s) !== -1; }

// Mốc giờ dựng theo giờ máy để không lệ thuộc múi giờ chạy test.
const TS = new Date(2026, 6, 27, 6, 38, 0).getTime();   // 06:38 ngày 27/07/2026
const THU = ["Chủ nhật", "Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy"];

// ---- 1. Định dạng giờ ----
check("giờ: HH:mm có số 0 đứng đầu", A.fmtTime(TS) === "06:38");
check("giờ đầy đủ: có ngày tháng năm", has(A.fmtTimeFull(TS), "27/07/2026"));
check("giờ đầy đủ: có thứ đúng", has(A.fmtTimeFull(TS), THU[new Date(TS).getDay()]));
check("giờ đầy đủ: kèm cả giờ phút", has(A.fmtTimeFull(TS), "06:38"));

// ---- 2. Tin cũ chưa có mốc giờ thì ẨN, tuyệt đối không lấy giờ hiện tại ----
check("không có ts: giờ rỗng", A.fmtTime(0) === "" && A.fmtTime(null) === "" && A.fmtTime(undefined) === "");
check("không có ts: giờ đầy đủ rỗng", A.fmtTimeFull(0) === "");
check("ts hỏng: giờ rỗng", A.fmtTime("khong-phai-so") === "");
check("không có ts: hàng nút không có ô giờ", !has(A.actsHtml("user", 0), "msg-time"));
check("không có ts: vẫn còn các nút", has(A.actsHtml("user", 0), 'data-act="rewind"'));

// ---- 3. Tin của người dùng: giờ + tua lại + trích dẫn + copy ----
// 0.349.0: "Gửi lại" và "Sửa lại" gộp thành một nút Tua lại (chủ repo 27/10/2026).
let h = A.actsHtml("user", TS);
check("tin user: có ô giờ", has(h, '<span class="msg-time"') && has(h, ">06:38 · 27/07/2026</span>"));
check("tin user: giờ đầy đủ nằm ở title", has(h, "27/07/2026 06:38"));
check("tin user: có nút tua lại", has(h, 'data-act="rewind"'));
check("tin user: KHÔNG còn nút gửi lại riêng", !has(h, 'data-act="retry"'));
check("tin user: KHÔNG còn nút sửa lại riêng", !has(h, 'data-act="edit"'));
check("tin user: có nút copy", has(h, 'data-act="copy"'));
check("tin user: có nút trích dẫn", has(h, 'data-act="quote"'));
check("tin user: nút không submit form", (h.match(/type="button"/g) || []).length === 3);

// ---- 4. Tin Javis: CHỈ giờ + copy ----
// Nút "Trả lời lại câu hỏi phía trên" bỏ ở 0.52.13 (chủ repo yêu cầu): nó nằm ngay cạnh nút
// sao chép - thao tác hay dùng nhất dưới một câu trả lời - nên bấm trượt một ly là Javis chạy
// lại cả lượt, tốn tiền và mất câu trả lời đang đọc.
h = A.actsHtml("javis", TS);
check("tin javis: có giờ", has(h, "msg-time"));
check("tin javis: KHÔNG còn nút chạy lại", !has(h, 'data-act="retry"') && !has(h, 'data-act="rewind"'));
check("tin javis: KHÔNG có nút sửa", !has(h, 'data-act="edit"'));
check("tin javis: có copy", has(h, 'data-act="copy"'));
// 0.171.0: thêm nút Trích dẫn (chủ repo 15/10/2026: hỏi tiếp một câu trả lời cũ mà khỏi gõ lại). Bấm
// trượt vô hại: nó chỉ đặt đoạn trích lên ô nhập, không chạy gì, nên được đứng cạnh nút sao chép.
check("tin javis: có nút trích dẫn", has(h, 'data-act="quote"'));
// 0.374.0 (chủ repo 28/10/2026): thêm nút ghim vào mục lục và nút loa đọc thành tiếng. Cả hai bấm trượt vô hại
// (ghim bấm lại là bỏ, loa bấm lại là dừng), không chạy lại lượt nào.
check("tin javis: có nút ghim vào mục lục", has(h, 'data-act="pin"'));
check("tin javis: có nút đọc thành tiếng", has(h, 'data-act="speak"'));
check("tin javis: đúng 4 nút (trích dẫn, copy, ghim, loa)", (h.match(/class="msg-act"/g) || []).length === 4);
check("tin người dùng: không có ghim hay loa",
  !has(A.actsHtml("user", TS), 'data-act="pin"') && !has(A.actsHtml("user", TS), 'data-act="speak"'));
// Đường hỏi lại KHÔNG mất: nó nằm trên chính bong bóng câu hỏi của người dùng.
check("tua lại vẫn còn ở tin người dùng", has(A.actsHtml("user", TS), 'data-act="rewind"'));

// ---- 5. Chuỗi tiếng Việt hiển thị cho người dùng phải CÓ DẤU ----
h = A.actsHtml("user", TS);
check("nhãn có dấu: Tua lại", has(h, "Tua lại từ câu này"));
check("nhãn có dấu: Sao chép", has(h, "Sao chép nội dung"));

// ---- 6. Tìm ngược lên tin người dùng gần nhất (nút trả lời lại ở tin Javis) ----
function node(cls, text) {
  return {
    classList: { contains: function (c) { return cls.split(" ").indexOf(c) !== -1; } },
    dataset: { text: text },
    previousElementSibling: null,
  };
}
function chain(list) {
  for (let i = 1; i < list.length; i++) list[i].previousElementSibling = list[i - 1];
  return list;
}
const u1 = node("msg msg-user", "câu hỏi một");
const j1 = node("msg msg-javis", "");
const u2 = node("msg msg-user", "câu hỏi hai");
const j2 = node("msg msg-javis", "");
chain([u1, j1, u2, j2]);

// prevUserText đã BỎ cùng nút "trả lời lại": nó sinh ra chỉ để ngược lên tìm câu hỏi cho nút
// đó. Không còn nút thì không còn ai gọi, và giữ lại một hàm không ai gọi là để lại rác.
check("prevUserText đã gỡ khỏi API", A.prevUserText === undefined);
check("nhận diện tin user", A.isUserMsg(u1) === true && A.isUserMsg(j1) === false);
check("nhận diện: node rỗng không nổ", A.isUserMsg(null) === false);

// ---- 7. Tin chỉ có ảnh (không có chữ): bỏ hẳn nút gửi lại + sửa lại ----
h = A.actsHtml("user", TS, false);
check("chỉ có ảnh: bỏ nút tua lại", !has(h, 'data-act="rewind"'));
check("chỉ có ảnh: vẫn còn nút copy", has(h, 'data-act="copy"'));
check("chỉ có ảnh: vẫn còn giờ", has(h, "msg-time"));
check("chỉ có ảnh: KHÔNG có nút trích dẫn (không có chữ để trích)", !has(h, 'data-act="quote"'));
check("chỉ có ảnh: chỉ còn đúng 1 nút", (h.match(/class="msg-act"/g) || []).length === 1);

h = A.actsHtml("javis", TS, false);
check("javis không có câu hỏi chữ: bỏ nút tua lại", !has(h, 'data-act="rewind"'));
check("javis không có câu hỏi chữ: vẫn còn copy", has(h, 'data-act="copy"'));

// Bỏ trống tham số thì giữ nguyên hành vi cũ (các chỗ gọi cũ không đổi)
h = A.actsHtml("user", TS);
// 0.171.0: thêm nút Trích dẫn nên tin người dùng có chữ là 4 nút (gửi lại, sửa, trích dẫn, copy).
check("không truyền canResend: vẫn đủ 3 nút", (h.match(/class="msg-act"/g) || []).length === 3);
check("canResend=true: vẫn đủ 3 nút", (A.actsHtml("user", TS, true).match(/class="msg-act"/g) || []).length === 3);

// ---- 7b. The label carries the date unless the message is from today (2026-12-27) ----
// A phone has no hover, so a date only in `title` could not be read there.
const NOW = new Date(2026, 6, 27, 16, 33, 0).getTime();
check("today: the hour only, from the first minute of the day", A.fmtWhen(TS, NOW) === "06:38"
  && A.fmtWhen(new Date(2026, 6, 27, 0, 0, 0).getTime(), NOW) === "00:00");
check("yesterday, even a few hours ago: hour and full date",
  A.fmtWhen(new Date(2026, 6, 26, 23, 59, 59).getTime(), NOW) === "23:59 · 26/07/2026");
check("the same day and month of another year is not today", A.fmtWhen(new Date(2025, 6, 27, 6, 38, 0).getTime(), NOW) === "06:38 · 27/07/2025");
check("no time or a broken one: no label", A.fmtWhen(0, NOW) === "" && A.fmtWhen("x", NOW) === "" && A.timeHtml(0, "msg-time") === "");
check("a message sent just now shows no date", />\d\d:\d\d<\/span>/.test(A.actsHtml("user", Date.now())));
check("the label keeps its moment and the full time for a mouse", has(A.timeHtml(TS, "tm-time", NOW),
  '<span class="tm-time" data-when="' + TS + '" title="' + THU[new Date(TS).getDay()] + ', 27/07/2026 06:38">06:38</span>'));

// A page left open past midnight: yesterday's labels get their date, today's stay.
function label(ts, text) {
  return { textContent: text, getAttribute: function (k) { return k === "data-when" ? String(ts) : null; } };
}
const kept = [label(TS, "06:38"), label(NOW, "16:33")];
const page = { querySelectorAll: function (s) { return s === "[data-when]" ? kept : []; } };
A.refreshTimes(page, NOW);
check("same day: labels stay", kept[0].textContent === "06:38" && kept[1].textContent === "16:33");
A.refreshTimes(page, new Date(2026, 6, 28, 0, 0, 1).getTime());
check("next day: labels gain the date", kept[0].textContent === "06:38 · 27/07/2026" && kept[1].textContent === "16:33 · 27/07/2026");
// The real wiring, run in a small fake page whose clock the test moves.
(function () {
  const vm = require("vm"), fs = require("fs"), path = require("path");
  let clock = NOW;
  const timers = [], listeners = {};
  class FakeDate extends Date { constructor(...a) { if (a.length) super(...a); else super(clock); } }
  const lab = label(TS, "06:38");
  const doc = { hidden: false, addEventListener: (n, f) => (listeners[n] = listeners[n] || []).push(f),
    querySelectorAll: (s) => (s === "[data-when]" ? [lab] : []) };
  const win = { addEventListener() {}, t: (k) => k };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "chat-acts.js"), "utf8"),
    { window: win, document: doc, Date: FakeDate, setTimeout: (f, ms) => { timers.push({ f, ms }); return 1; } });
  const midnight = new Date(2026, 6, 28, 0, 0, 1).getTime();
  check("one timer waits for just after the next local midnight", timers.length === 1 && NOW + timers[0].ms === midnight);
  listeners.visibilitychange.forEach((f) => f());
  check("coming back on the same day changes nothing", lab.textContent === "06:38");
  clock = midnight;
  timers[0].f();
  check("at midnight the label gains its date and the next night is armed", lab.textContent === "06:38 · 27/07/2026"
    && timers.length === 2 && midnight + timers[1].ms === new Date(2026, 6, 29, 0, 0, 1).getTime());
  lab.textContent = "06:38";
  doc.hidden = true; listeners.visibilitychange.forEach((f) => f());
  const whileHidden = lab.textContent;
  doc.hidden = false; listeners.visibilitychange.forEach((f) => f());
  check("a phone that slept past midnight catches up when the page is shown again",
    whileHidden === "06:38" && lab.textContent === "06:38 · 27/07/2026");
})();
const chatCss = require("fs").readFileSync(require("path").join(__dirname, "..", "..", "dashboard", "style.css"), "utf8");
check("time and date never wrap onto two lines", /\.msg-time \{[^}]*white-space: nowrap;/.test(chatCss));

// ---- 8. Escape: nhãn/giờ nhét vào HTML không được mở thẻ ----
check("hàng nút không chứa thẻ lạ", !has(A.actsHtml("user", TS), "<script"));

console.log(fails.length ? "\n" + fails.length + " test HỎNG" : "\nTất cả test đều đạt");
process.exit(fails.length ? 1 : 0);
