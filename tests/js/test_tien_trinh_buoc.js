/* Khối tiến trình từng bước trong khung chat (JavisSteps).
 *
 *     node tests/js/test_tien_trinh_buoc.js
 *
 * Vì sao có file này: chủ dự án báo (2026-09-22, kèm ảnh chụp Claude Code) rằng lượt chat lâu
 * thì không biết Javis đang làm gì. Dashboard vốn CÓ nhận sự kiện tool_call, nhưng
 * showActivity() chỉ có một dòng duy nhất: bước mới ghi đè bước cũ, hết lượt thì xoá sạch.
 *
 * Hai thứ đáng khoá bằng test, vì đó đúng là hai chỗ đã hỏng:
 *   1. ĐẾM và GIỮ đủ bước (kể cả khi lượt gọi hàng chục công cụ) chứ không phải chỉ bước cuối.
 *   2. Lượt không gọi công cụ nào thì KHÔNG mọc khối rỗng "Đã chạy 0 bước" giữa khung chat.
 *
 * Không có jsdom trong repo nên DOM giả dưới đây chỉ ghi nhớ chuỗi gán vào innerHTML và trả
 * thẻ stub cho mỗi bộ chọn - đủ để kiểm phần đáng kiểm: vẽ ra bao nhiêu dòng, có escape
 * không, lúc nào thì gấp lại. Cùng kiểu với test_hop_chon_thu_muc.js. */

// ---- DOM giả ----------------------------------------------------------------------------
function theMoi(ten) {
  const el = {
    tagName: ten, className: "", textContent: "", _html: "", _sel: {}, con: [],
    parentNode: null,
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
    appendChild(c) { this.con.push(c); c.parentNode = this; return c; },
    querySelector(sel) { return (this._sel[sel] = this._sel[sel] || theMoi("div")); },
    addEventListener(loai, fn) { this["on" + loai] = fn; },
    setAttribute(k, v) { this["attr_" + k] = v; },
    classList: {
      _t: new Set(),
      add(c) { this._t.add(c); }, remove(c) { this._t.delete(c); },
      toggle(c, tren) { if (tren === undefined) { if (this._t.has(c)) this._t.delete(c); else this._t.add(c); } else if (tren) this._t.add(c); else this._t.delete(c); },
      contains(c) { return this._t.has(c); },
    },
  };
  return el;
}
global.document = { createElement: (t) => theMoi(t) };

const S = require("../../dashboard/chat-steps.js");

let fails = [];
function check(name, cond, them) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && them ? "  [" + them + "]" : ""));
  if (!cond) fails.push(name);
}

const goi = (ten, noiDung) => ({ type: "tool_call", tool: ten, content: noiDung });

// Public Cloud commentary stays readable when the tool list is folded, including after restore.
const update = content => ({ type: "thinking", cloud_run: "run", content });
let progress = S.nhan(null, update("Reviewing <img src=x>"));
const first = S.ve(null, progress, true);
check("cloud: no duplicate paragraph in the activity chip", S.nhanDong(update("Reviewing")) === "Đang suy nghĩ");
check("cloud: a paragraph alone needs no empty tool summary",
  S.tomTat(progress).hien && first.querySelector(".steps-sum").hidden);
for (let i = 0; i < 55; i++) progress = S.nhan(progress, goi("Read", "read"));
progress = S.nhan(progress, update("Tests passed."));
S.ve(first, progress, false);
const html = first.querySelector(".cloud-progress").innerHTML;
check("cloud: the folded block shows both updates in order and escapes markup",
  html === "<p>Reviewing &lt;img src=x&gt;</p><p>Tests passed.</p>" && first.classList.contains("steps-fold"));
check("cloud: only the commands count as steps", progress.so === 55 && !first.querySelector(".steps-sum").hidden);
check("cloud: history can draw the paragraphs without a live turn",
  S.ve(null, {progress: progress.progress}, false).querySelector(".cloud-progress").innerHTML === html);

// ---- 1. Một sự kiện tool_call thành một bước --------------------------------------------
let st = S.nhan(null, goi("pos_order", "⚙ Đang gọi: pos_order"));
check("một tool_call: sinh đúng 1 bước", st.ds.length === 1);
check("một tool_call: giữ tên công cụ", st.ds[0].tool === "pos_order");
check("một tool_call: đếm tổng = 1", st.so === 1);
check("nhãn: bỏ ký tự ⚙ dẫn đầu", st.ds[0].label === "Đang gọi: pos_order",
  JSON.stringify(st.ds[0].label));

// ---- 2. Nhiều bước: giữ đủ và ĐÚNG THỨ TỰ (lỗi gốc: chỉ còn bước cuối) -------------------
st = S.nhan(st, goi("zalo_send_message", "⚙ Đang gọi: zalo_send_message"));
st = S.nhan(st, goi("javis_task", "⚙ Đang gọi: javis_task"));
check("ba bước: giữ đủ cả ba", st.ds.length === 3);
check("ba bước: thứ tự trước sau đúng",
  st.ds[0].tool === "pos_order" && st.ds[2].tool === "javis_task");
check("gọi lại cùng một công cụ vẫn là bước riêng",
  S.nhan(S.nhan(null, goi("a")), goi("a")).ds.length === 2);

// ---- 3. Nhãn thiếu / hỏng: không được lòi "undefined" ra màn hình ------------------------
check("thiếu content: nhãn rơi về tên công cụ",
  S.nhan(null, goi("pos_shop")).ds[0].label.indexOf("pos_shop") !== -1);
const trong = S.nhan(null, { type: "tool_call" }).ds[0].label;
check("thiếu cả tên lẫn content: nhãn vẫn có chữ", !!trong.trim());
check("thiếu cả tên lẫn content: không lòi undefined", trong.indexOf("undefined") === -1, trong);

// ---- 4. Sự kiện KHÔNG phải tool_call thì không sinh bước ---------------------------------
check("status không sinh bước",
  S.nhan(null, { type: "status", content: "Javis đang suy nghĩ..." }).ds.length === 0);
check("stream không sinh bước",
  S.nhan(null, { type: "stream", content: "Doanh thu" }).ds.length === 0);

// ---- 5. tool_result đánh dấu bước cuối đã xong -------------------------------------------
let xong = S.nhan(S.nhan(null, goi("pos_order")), { type: "tool_result", content: "ok" });
check("tool_result: đánh dấu bước cuối xong", xong.ds[0].xong === true);
check("tool_result: không sinh thêm bước", xong.ds.length === 1);
check("tool_result lạc lõng (chưa có bước nào): không nổ",
  S.nhan(null, { type: "tool_result" }).ds.length === 0);

// ---- 6. Đầu vào rác: không nổ ------------------------------------------------------------
check("state null + sự kiện null: không nổ", S.nhan(null, null).ds.length === 0);
check("state hỏng: dựng lại được", S.nhan({ ds: "hỏng", so: "x" }, goi("a")).ds.length === 1);

// ---- 7. tomTat: lượt KHÔNG gọi công cụ nào thì ẩn hẳn ------------------------------------
check("chưa có bước nào: khối ẩn", S.tomTat(S.nhan(null, null)).hien === false);
check("state null: khối ẩn", S.tomTat(null).hien === false);
let sau = S.tomTat(st);
check("có 3 bước: khối hiện", sau.hien === true);
check("nhãn tóm tắt có số bước", sau.nhan.indexOf("3") !== -1, sau.nhan);

// ---- 8. Trần: lượt gọi 60 công cụ thì vẫn đếm đủ 60, chỉ CẮT phần hiện -------------------
let dai = null;
for (let i = 1; i <= 60; i++) dai = S.nhan(dai, goi("cong_cu_" + i));
check("60 bước: danh sách hiện bị cắt theo trần", dai.ds.length <= S.TRAN, "" + dai.ds.length);
check("60 bước: tổng vẫn đếm đủ 60", dai.so === 60, "" + dai.so);
check("60 bước: giữ các bước MỚI NHẤT", dai.ds[dai.ds.length - 1].tool === "cong_cu_60");
check("60 bước: nhãn tóm tắt nói 60 chứ không nói 50",
  S.tomTat(dai).nhan.indexOf("60") !== -1, S.tomTat(dai).nhan);

// ---- 9. Vẽ: MẶC ĐỊNH GẤP cả lúc đang chạy (chủ repo đổi 2026-09-24) ----------------------
// Trước 0.64.44 khối bung sẵn lúc chạy: hai chục dòng "Đang gọi: Bash" đầy kín khung chat.
// Nay gấp, dòng tóm tắt đủ nói đang chạy, bao nhiêu bước, bước mới nhất là gì.
let el = S.ve(null, st, true);
check("đang chạy: khối GẤP sẵn", el.classList.contains("steps-fold") === true);
check("đang chạy: tóm tắt nói số bước",
  String(el.querySelector(".steps-sum-text").textContent).indexOf("3") !== -1,
  el.querySelector(".steps-sum-text").textContent);
check("đang chạy: tóm tắt hiện bước MỚI NHẤT",
  el.querySelector(".steps-sum-now").textContent === st.ds[2].label,
  el.querySelector(".steps-sum-now").textContent);
S.ve(el, st, false);
check("xong lượt: bỏ dòng bước mới nhất", el.querySelector(".steps-sum-now").textContent === "");
check("xong lượt: khối tự gấp lại", el.classList.contains("steps-fold") === true);
check("xong lượt: dòng tóm tắt hiện số bước",
  String(el.querySelector(".steps-sum-text").textContent).indexOf("3") !== -1);

// ---- 10. Vẽ: đủ số dòng, đúng nội dung ---------------------------------------------------
const danhSach = el.querySelector(".steps-list").innerHTML;
check("vẽ đủ 3 dòng bước", (danhSach.match(/class="step[ "]/g) || []).length === 3,
  danhSach.slice(0, 200));
check("vẽ đúng nhãn bước đầu", danhSach.indexOf("pos_order") !== -1);

// ---- 11. Escape: tên công cụ do server gửi, không được chèn thẳng vào HTML ---------------
const doc = S.ve(null, S.nhan(null, goi("<script>alert(1)</script>")), false);
const rac = doc.querySelector(".steps-list").innerHTML;
check("escape: không lọt thẻ <script> nguyên vẹn", rac.indexOf("<script>") === -1, rac.slice(0, 160));
check("escape: vẫn hiện chữ đã escape", rac.indexOf("&lt;script&gt;") !== -1);

// ---- 12. Bấm dòng tóm tắt thì lật gấp / bung ---------------------------------------------
let el2 = S.ve(null, st, false);
check("trước khi bấm: đang gấp", el2.classList.contains("steps-fold") === true);
const nut = el2.querySelector(".steps-sum");
check("dòng tóm tắt có bắt sự kiện bấm", typeof nut.onclick === "function");
if (typeof nut.onclick === "function") {
  nut.onclick();
  check("bấm lần 1: bung ra", el2.classList.contains("steps-fold") === false);
  nut.onclick();
  check("bấm lần 2: gấp lại", el2.classList.contains("steps-fold") === true);
}

// ---- 13. Người dùng đã bấm bung thì bước mới KHÔNG được gấp ngược lại ---------------------
let el3 = S.ve(null, st, true);
el3.querySelector(".steps-sum").onclick();
check("bấm bung lúc đang chạy: bung", el3.classList.contains("steps-fold") === false);
S.ve(el3, S.nhan(st, goi("x")), true);
check("bước mới tới: vẫn giữ bung theo ý người dùng", el3.classList.contains("steps-fold") === false);

// ---- 14. Nhãn RÕ VIỆC khi server gửi kèm `detail` ----------------------------------------
const goiCt = (ten, ct) => ({ type: "tool_call", tool: ten, detail: ct, content: "⚙ Đang gọi: " + ten });
const nh = (ev) => S.nhan(null, ev).ds[0].label;
check("Bash + detail -> 'Chạy lệnh: <lệnh>'", nh(goiCt("Bash", "git status")) === "Chạy lệnh: git status", nh(goiCt("Bash", "git status")));
check("Read + detail -> 'Đọc file: <đường>'", nh(goiCt("Read", "wiki/a.md")) === "Đọc file: wiki/a.md");
check("Codex command_execution cũng là chạy lệnh", nh(goiCt("command_execution", "ls")) === "Chạy lệnh: ls");
check("WebFetch -> mở trang web", nh(goiCt("WebFetch", "https://x.vn")).indexOf("Mở trang web: ") === 0);
check("công cụ MCP: bỏ tiền tố mcp__<máy chủ>__",
  nh(goiCt("mcp__zalo__zalo_send_message", "Chị Lan")) === "zalo_send_message: Chị Lan",
  nh(goiCt("mcp__zalo__zalo_send_message", "Chị Lan")));
check("công cụ lạ + detail: giữ tên công cụ", nh(goiCt("pos_order", "đơn 12")) === "pos_order: đơn 12");
check("Bash KHÔNG có detail: vẫn ra động từ, không còn 'Đang gọi: Bash'", nh(goi("Bash", "⚙ Đang gọi: Bash")) === "Chạy lệnh");
check("detail nhiều dòng gộp thành một dòng", nh(goiCt("Bash", "a\n  b")) === "Chạy lệnh: a b");
check("chip hoạt động dùng chung nhãn (nhanDong)", S.nhanDong(goiCt("Read", "a.md")) === "Đọc file: a.md");
const doc2 = S.ve(null, S.nhan(null, goiCt("Bash", "echo \"<b>\"")), false).querySelector(".steps-list").innerHTML;
check("detail cũng được escape", doc2.indexOf("<b>") === -1 && doc2.indexOf("&lt;b&gt;") !== -1, doc2);

// ---- 15. The turn's plan (owner, 08/11/2026: Claude shows a Plan checklist, Javis showed nothing) ----------------
const todo = (items) => ({ type: "tool_call", tool: "TodoWrite", content: "x",
  plan: { op: "set", items: items } });
let ps = S.nhan(null, todo([{ text: "Read the code", status: "completed" },
  { text: "Write the fix", status: "active" }, { text: "Run the tests", status: "pending" }]));
check("plan: TodoWrite keeps the list", ps.plan && ps.plan.length === 3, JSON.stringify(ps.plan));
check("plan: TodoWrite is still a step", ps.ds.length === 1);
check("plan: summary counts done and names the running item",
  JSON.stringify(S.planSummary(ps.plan)) === JSON.stringify({ n: 3, done: 1, now: "Write the fix" }),
  JSON.stringify(S.planSummary(ps.plan)));
ps = S.nhan(ps, goi("Bash", "x"));
check("plan: an ordinary step keeps the plan", ps.plan && ps.plan.length === 3);
ps = S.nhan(ps, { type: "tool_result", content: "ok" });
check("plan: a tool result keeps the plan", ps.plan && ps.plan.length === 3);
ps = S.nhan(ps, todo([{ text: "Read the code", status: "done" }, { text: "Write the fix", status: "done" },
  { text: "Run the tests", status: "active" }]));
check("plan: a new set replaces the list", S.planSummary(ps.plan).done === 2 && S.planSummary(ps.plan).now === "Run the tests");
check("plan: chip line says where the turn is", S.planLine(ps) === "Kế hoạch 2/3: Run the tests", S.planLine(ps));
check("plan: no plan, no chip line", S.planLine(S.nhan(null, goi("Bash", "x"))) === "");
check("plan: a turn with no plan has no plan field", !("plan" in S.nhan(null, goi("Bash", "x"))));

// Claude Code TaskCreate / TaskUpdate: the id comes in the tool result.
let tk = S.nhan(null, { type: "tool_call", tool: "TaskCreate", plan: { op: "add", text: "Fix the bug" } });
tk = S.nhan(tk, { type: "tool_call", tool: "TaskCreate", plan: { op: "add", text: "Add a test" } });
tk = S.nhan(tk, { type: "tool_result", content: "Task #4 created successfully: Fix the bug" });
tk = S.nhan(tk, { type: "tool_result", content: "Task #5 created successfully: Add a test" });
check("plan: TaskCreate ids come from the results, in order",
  tk.plan[0].id === "4" && tk.plan[1].id === "5" && !tk.plan[0].waiting, JSON.stringify(tk.plan));
tk = S.nhan(tk, { type: "tool_call", tool: "TaskUpdate", plan: { op: "update", id: "4", status: "done" } });
check("plan: TaskUpdate marks the item", tk.plan[0].st === "done");
tk = S.nhan(tk, { type: "tool_call", tool: "TaskUpdate", plan: { op: "update", id: "9", status: "done" } });
check("plan: an unknown id changes nothing", tk.plan.length === 2 && tk.plan[1].st === "pending");
tk = S.nhan(tk, { type: "tool_call", tool: "TaskUpdate", plan: { op: "update", id: "5", status: "deleted" } });
check("plan: deleted removes the item", tk.plan.length === 1);
check("plan: a bad status falls back to the old one",
  S.applyPlan([{ id: "1", text: "a", st: "active" }], { op: "update", id: "1", status: "weird" })[0].st === "active");
check("plan: a long list is capped", S.applyPlan(null, { op: "set",
  items: Array.from({ length: 50 }, (_, i) => ({ text: "t" + i, status: "pending" })) }).length === 30);

// Drawing: the card shows even while the step list is folded, escapes text, strikes done items.
const pel = S.ve(null, S.nhan(null, todo([{ text: "<b>x</b>", status: "completed" }, { text: "y", status: "active" }])), true);
const pbox = pel.querySelector(".steps-plan");
check("plan card: shown", pbox.hidden === false);
check("plan card: escapes text", pbox.innerHTML.indexOf("<b>") === -1 && pbox.innerHTML.indexOf("&lt;b&gt;") !== -1);
check("plan card: done and active classes", pbox.innerHTML.indexOf("plan-done") !== -1 && pbox.innerHTML.indexOf("plan-active plan-live") !== -1);
check("plan card: header counts", pbox.innerHTML.indexOf("Kế hoạch 1/2") !== -1, pbox.innerHTML.slice(0, 200));
S.ve(pel, S.nhan(null, todo([{ text: "y", status: "active" }])), false);
check("plan card: no pulse once the turn ended", pbox.innerHTML.indexOf("plan-live") === -1);
const nop = S.ve(null, S.nhan(null, goi("Bash", "x")), false).querySelector(".steps-plan");
check("plan card: hidden without a plan", nop.hidden === true);

// ---- Antigravity tool names (agy 1.5.15 init.tools, 2026-11-24) --------------------------
const agyStep = (name, detail) => S.nhan(null, { type: "tool_call", tool: name, detail: detail }).ds[0].label;
const editLabel = agyStep("Edit", "a.md").split(":")[0];
check("agy replace_file_content reads as an edit", agyStep("replace_file_content", "a.md").split(":")[0] === editLabel,
  agyStep("replace_file_content", "a.md"));
check("agy multi_replace_file_content reads as an edit",
  agyStep("multi_replace_file_content", "a.md").split(":")[0] === editLabel);
check("agy sed_file reads as an edit", agyStep("sed_file", "a.md").split(":")[0] === editLabel);
const agentLabel = agyStep("Task", "x").split(":")[0];
check("agy invoke_subagent reads as an agent", agyStep("invoke_subagent", "x").split(":")[0] === agentLabel);
const runLabel = agyStep("Bash", "ls").split(":")[0];
check("agy run_command with its command line", agyStep("run_command", "git status") === runLabel + ": git status",
  agyStep("run_command", "git status"));

// ---- The model's thinking (Antigravity over agy acp, server/agy_acp.py, 2026-11-24) ----------
// agy sends a summary of its thinking every few seconds before the first word of the answer. Each one is a step
// read in full when the block is opened; it is not a tool call, so it never counts in "Ran N steps".
const THOUGHT = "**Weighing weekly tracking**\n\nWeekly revenue tracking gives a small shop a faster signal than a " +
  "monthly review. It lets the owner react within days instead of weeks, which matters with thin cash reserves.";
const nghi1 = S.nhan(null, { type: "thinking", content: THOUGHT });
check("thinking: one step", nghi1.ds.length === 1 && nghi1.ds[0].thought === true);
check("thinking: not counted as a tool step", nghi1.so === 0);
check("thinking: done at once (a tool result never marks it)", nghi1.ds[0].xong === true);
check("thinking: whole text on one line, no markdown stars",
  nghi1.ds[0].label.indexOf("\n") === -1 && nghi1.ds[0].label.indexOf("**") === -1 &&
  nghi1.ds[0].label.indexOf("thin cash reserves.") !== -1, nghi1.ds[0].label);
check("thinking: empty summary adds nothing", S.nhan(nghi1, { type: "thinking", content: "  \n " }).ds.length === 1);
check("thinking: the block shows for a thinking-only turn", S.tomTat(nghi1).hien === true);
check("thinking: a thinking-only turn reads as thought, not as zero steps",
  S.tomTat(nghi1).nhan === "Đã suy nghĩ", S.tomTat(nghi1).nhan);
const chip = S.nhanDong({ type: "thinking", content: THOUGHT });
check("thinking: a bold title is the chip's line", chip === "Suy nghĩ: Weighing weekly tracking", chip);
const prose = S.nhanDong({ type: "thinking", content: "Weekly revenue tracking gives a faster signal. It also helps." });
check("thinking: else the first sentence", prose === "Suy nghĩ: Weekly revenue tracking gives a faster signal.", prose);
const long = S.nhanDong({ type: "thinking", content: "word ".repeat(80) });
check("thinking: the chip stays short", long.length <= "Suy nghĩ: ".length + 120 && /…$/.test(long), long.length);
// Thinking, then a tool, then its result: the result marks the tool, never the thought.
let mix = S.nhan(nghi1, goi("run_command", "git status"));
mix = S.nhan(mix, { type: "tool_result", content: "ok" });
check("thinking + tool: one tool step counted", mix.so === 1 && mix.ds.length === 2);
check("thinking + tool: the result marks the tool", mix.ds[1].xong === true && mix.ds[0].thought === true);
check("thinking + tool: summary counts tools only", S.tomTat(mix).nhan === "Đã chạy 1 bước", S.tomTat(mix).nhan);
// Drawing: running with only thinking says so; the thought wraps in the opened list.
const nel = S.ve(null, nghi1, true);
check("thinking: running line says thinking", nel.querySelector(".steps-sum-text").textContent === "Đang suy nghĩ",
  nel.querySelector(".steps-sum-text").textContent);
const nowTxt = nel.querySelector(".steps-sum-now").textContent;
check("thinking: folded line shows the gist without the prefix", nowTxt === "Weighing weekly tracking", nowTxt);
check("thinking: step drawn with its own class", nel.querySelector(".steps-list").innerHTML.indexOf("step-think") !== -1);
const mel = S.ve(null, S.nhan(mix, { type: "thinking", content: "Now reading the file." }), true);
check("thinking after a tool: line counts the tool and names the thought",
  mel.querySelector(".steps-sum-text").textContent.indexOf("1") !== -1 &&
  mel.querySelector(".steps-sum-now").textContent === "Suy nghĩ: Now reading the file.",
  mel.querySelector(".steps-sum-now").textContent);
check("thinking: escaped in the list", S.ve(null, S.nhan(null, { type: "thinking", content: "<img src=x>" }), false)
  .querySelector(".steps-list").innerHTML.indexOf("<img") === -1);

console.log(fails.length ? "\n" + fails.length + " FAIL" : "\nTất cả xanh");
process.exit(fails.length ? 1 : 0);
