// 2026-12-09: the Needs you card of an assistant's Jobs tab leads with the decision and resolves it on the card.
// The first line names what to do and how long it has waited, the body says who says what, "Done so far" shows the
// work, the buttons call the Tasks page's own routes (answer, fix with a note, keep, approve, ask for changes, allow,
// retry). Open and Cancel sit in a quiet footer, Cancel last.
//
//     python tests/run.py --js agent_jobs_ask -v
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + String(extra).slice(0, 700)));
  if (!cond) fails++;
}
function T(k, v) {
  let s = vi[k] || k;
  if (v) s = s.replace(/\{(\w+)\}/g, (m, n) => (n in v ? String(v[n]) : m));
  return s;
}

const winL = {};
global.window = {
  addEventListener(t, f) { (winL[t] = winL[t] || []).push(f); },
  removeEventListener(t, f) { winL[t] = (winL[t] || []).filter((x) => x !== f); },
  dispatchEvent(e) { (winL[e.type] || []).slice().forEach((f) => f(e)); return true; },
};
global.document = { activeElement: null, hidden: false };
let confirmAnswer = true, confirmAsked = [];
global.confirm = (m) => { confirmAsked.push(m); return confirmAnswer; };
global.setTimeout = () => ({});
global.clearTimeout = () => {};
global.setInterval = () => ({ unref() {} });
global.clearInterval = () => {};
const flush = () => new Promise((r) => setImmediate(r));

let calls = [];
let respond = () => ({ ok: true });
global.fetch = function (url, o) {
  o = o || {};
  const form = {};
  if (o.body && typeof o.body.forEach === "function") o.body.forEach((v, k) => { form[k] = v; });
  calls.push({ url, o, form });
  const j = respond(url, o, form);
  return Promise.resolve({ ok: j.ok !== false, status: j.ok === false ? 400 : 200, json: () => Promise.resolve(j) });
};

const AJ = require(path.join(ROOT, "dashboard", "agent-jobs.js"));
AJ.setStrings(vi);

const now = 2_000_000_000;
const base = (o) => Object.assign({ id: "kanban:k1", source: "chat", title: "Miêu Miêu review lệnh #T11 SHORT ENA",
  bucket: "needs_you", roles: ["worker"], open: { kind: "chat", session_id: "s1" }, cancel: { kind: "kanban", task_id: "k1" },
  updated_at: now - 10 * 3600, next: { code: "needs_you", reason: "x" }, reason: "x" }, o);
const UI = { now, name: "Miêu Miêu" };

// ───────────── question ─────────────
let h = AJ.jobHtml(base({ ask: { kind: "question", via: "answer", task_id: "k1",
  text: "Mục #T11 trong trading/nhat-ky-giao-dich.md: lệnh giấy chạm stop trước hay chạm TP trước?", did: "Đã chấm 10 lệnh <b>" } }), UI);
check("câu hỏi: dòng đầu nói việc cần làm, kèm đã chờ bao lâu", h.includes(T("ajobs.ask.k.question")) && h.includes(T("ajobs.ask.waited", { when: T("ajobs.dur.hour", { n: 10 }) })), h);
check("câu hỏi: ai hỏi, câu hỏi đầy đủ, đường dẫn thành tên file", h.includes(T("ajobs.ask.asks", { name: "Miêu Miêu" }))
  && h.includes("Mục #T11 trong nhat-ky-giao-dich.md:") && !h.includes("trading/"), h);
check("câu hỏi: ô trả lời ngay trên thẻ, nút Gửi trả lời là nút chính", /<textarea id="ajAsk-kanban_k1" class="aj-ask-ta" data-aj-ask-ta="kanban:k1"/.test(h)
  && /class="ws-btn primary aj-ask-send" data-aj-ask-send="kanban:k1"/.test(h) && h.includes(T("ajobs.ask.send_answer")), h);
check("câu hỏi: phần đã làm hiện ra, đã escape", h.includes(T("ajobs.ask.did")) && h.includes("Đã chấm 10 lệnh &lt;b&gt;"), h);
check("không còn nhãn Cần bạn lặp lại, không còn 'Chờ bạn:', không chip Thực hiện", !h.includes("aj-state-needs_you")
  && !h.includes("Chờ bạn:") && !h.includes(">" + T("ajobs.role.worker") + "<"), h);
check("tiêu đề bỏ tên trợ lý của chính tab, giữ bản đủ trong title", h.includes('title="Miêu Miêu review lệnh #T11 SHORT ENA">Review lệnh #T11 SHORT ENA<'), h);
const foot = h.slice(h.indexOf("aj-ask-foot"));
check("Mở và Huỷ việc nằm ở chân thẻ, Huỷ đứng cuối", foot.indexOf("data-aj-open") > 0 && foot.indexOf("data-aj-cancel") > foot.indexOf("data-aj-open")
  && h.indexOf("data-aj-cancel") > h.indexOf("data-aj-ask-send"), foot);

// ───────────── failed check ─────────────
const chk = base({ ask: { kind: "check", task_id: "k1", points: ["Đoán thứ tự chạm stop", "Thiếu nguồn số liệu"], retried: true,
  did: "Bảng chấm lệnh" } });
h = AJ.jobHtml(chk, UI);
check("kiểm chưa qua: liệt kê chỗ chưa đạt, gợi ý sau một lần tự sửa", h.includes(T("ajobs.ask.check_head")) && /<ul class="aj-ask-pts"><li>Đoán thứ tự chạm stop<\/li><li>Thiếu nguồn số liệu<\/li><\/ul>/.test(h)
  && h.includes(T("ajobs.ask.check_retried")), h);
check("kiểm chưa qua: Sửa lại là nút chính, Nhận như vậy bên cạnh, chưa mở ô", /class="ws-btn primary aj-ask-fix" data-aj-ask-box="kanban:k1"/.test(h)
  && /data-aj-ask-accept="kanban:k1"/.test(h) && !h.includes("aj-ask-ta"), h);
h = AJ.jobHtml(chk, Object.assign({ askBox: { "kanban:k1": "fix" }, askDraft: { "kanban:k1": "Ghi <rõ>" } }, UI));
check("Sửa lại mở ô ghi chú (không bắt buộc), giữ chữ đang gõ, có Gửi đi sửa và Đóng", h.includes(T("ajobs.ask.fix_ph")) && h.includes("Ghi &lt;rõ&gt;")
  && h.includes(T("ajobs.ask.fix_send")) && /data-aj-ask-close="kanban:k1"/.test(h) && !/data-aj-ask-box=/.test(h), h);
h = AJ.jobHtml(base({ ask: { kind: "check", task_id: "k1", points: [] } }), UI);
check("kiểm chưa qua mà không rõ chỗ nào: nói thẳng, chỉ cách xem", h.includes(T("ajobs.ask.check_none")), h);

// ───────────── review, permission, stuck ─────────────
h = AJ.jobHtml(base({ ask: { kind: "review", task_id: "k1", did: "Bài viết xong" } }), UI);
check("chờ duyệt: Duyệt là nút chính, Yêu cầu sửa bên cạnh, thấy kết quả", h.includes(T("ajobs.ask.k.review")) && /class="ws-btn primary aj-ask-approve"/.test(h)
  && /data-aj-ask-box="kanban:k1"/.test(h) && h.includes(T("ajobs.ask.change")) && h.includes("Bài viết xong"), h);
h = AJ.jobHtml(base({ ask: { kind: "review", task_id: "k1" } }), Object.assign({ askBox: { "kanban:k1": "change" } }, UI));
check("Yêu cầu sửa mở ô, không còn hai nút quyết định", h.includes(T("ajobs.ask.change_ph")) && h.includes(T("ajobs.ask.change_send")) && !h.includes("aj-ask-approve"), h);
h = AJ.jobHtml(base({ ask: { kind: "permission", task_id: "k1" } }), UI);
check("xin quyền: nói rõ sẽ làm thật ra ngoài, nút Cho phép", h.includes(T("ajobs.ask.permission_body")) && /class="ws-btn primary aj-ask-grant"/.test(h), h);
h = AJ.jobHtml(base({ ask: { kind: "stuck", task_id: "k1", text: "" } }), UI);
check("trục trặc kỹ thuật: câu bình tĩnh, nút Thử lại, không lộ lỗi thô", h.includes(T("ajobs.ask.stuck_body")) && /aj-ask-retry/.test(h) && !h.includes(">x<"), h);
h = AJ.jobHtml(base({ ask: { kind: "stuck", task_id: "k1", text: "Gói Claude hết lượt, chạy lại lúc 15:00" } }), UI);
check("hết lượt gói: hiện câu đã viết sẵn cho người đọc", h.includes("Gói Claude hết lượt, chạy lại lúc 15:00"), h);

// ───────────── jobs from other sources keep their buttons ─────────────
h = AJ.jobHtml(base({ id: "goal:g7", source: "auto", ask: undefined, reason: "engine_blocked", next: { code: "engine" }, fix: "models",
  resume: { goal_id: "g7", revision: 2, label: "retry" }, cancel: { kind: "goal", goal_id: "g7", revision: 2 } }), UI);
check("kẹt bộ não việc nền: nhãn Đổi bộ não, nút Đổi bộ não là nút chính rồi Thử lại", h.includes(T("ajobs.ask.k.engine"))
  && /class="ws-btn primary aj-fix"/.test(h) && /data-aj-resume="goal:g7"/.test(h) && h.includes(T("ajobs.next.engine")), h);
h = AJ.jobHtml(base({ id: "team:t1", source: "team", source_label: "Ra mắt", roles: ["helper"], ask: undefined, reason: "Thiếu ảnh",
  next: { code: "needs_you", reason: "Thiếu ảnh" }, cancel: null }), UI);
check("việc nhóm không có nút riêng: lý do là thân thẻ, Mở là nút ở hàng hành động, vai nhóm vẫn hiện",
  h.includes(">Thiếu ảnh<") && /<div class="aj-acts aj-ask-acts"><button type="button" class="ws-btn aj-open"/.test(h)
  && h.includes(T("ajobs.role.helper")), h);
h = AJ.jobHtml(base({ id: "team:t2", source: "team", source_label: "Ra mắt", ask: undefined, reason: "Thiếu ảnh",
  next: { code: "needs_you", reason: "Thiếu ảnh" }, cancel: null,
  priority: { kind: "team", team_id: "tm1", task_id: "t2", on: false, version: 1 } }), UI);
check("việc nhóm kẹt có nút Ưu tiên: Mở vẫn đứng đầu hàng, Ưu tiên không thành nút chính",
  /<div class="aj-acts aj-ask-acts"><button type="button" class="ws-btn aj-open"/.test(h) && /data-aj-prio="team:t2"/.test(h)
  && !/ws-btn primary[^"]*" data-aj-prio/.test(h), h);
h = AJ.jobHtml(base({ id: "wfrun:r1", source: "workflow", ask: undefined, next: { code: "wf_review" },
  result: "Bản nháp email khuyến mãi tháng 12" }), UI);
check("workflow chờ duyệt: vẫn thấy kết quả bước cuối để duyệt", h.includes(T("ajobs.ask.did")) && h.includes("Bản nháp email khuyến mãi tháng 12"), h);
h = AJ.jobHtml(base({ updated_at: now - 20, ask: { kind: "permission", task_id: "k1" } }), UI);
check("mới chờ chưa tới một phút: không ghi 'chờ vừa xong'", !h.includes("aj-ask-wait"), h);

// ───────────── the Waiting card ─────────────
const wait = (o) => base(Object.assign({ id: "kanban:w1", title: "Ghi nhật ký lệnh mới", bucket: "waiting", next: { code: "queued" },
  reason: "", ask: undefined, cancel: { kind: "kanban", task_id: "w1" }, updated_at: now - 300 }, o));
h = AJ.jobHtml(wait({}), UI);
check("việc chờ: không nhãn vàng lặp tiêu đề khu, không chip Thực hiện, câu chờ không in đậm",
  !h.includes("aj-state") && !h.includes(">" + T("ajobs.role.worker") + "<") && h.includes('class="aj-wait-why"')
  && h.includes(T("ajobs.wait.queued")) && !h.includes("aj-next"), h);
check("việc chờ: chân thẻ có vào hàng bao lâu, Mở rồi Huỷ việc; không hàng nút to", h.includes(T("ajobs.wait.since", { when: T("noti.ago_min", { count: 5 }) }))
  && /aj-ask-more"><button type="button" class="ws-btn aj-open"[^]*data-aj-cancel="kanban:w1"/.test(h) && !h.includes("aj-ask-acts")
  && !h.includes("aj-wait-stuck"), h);
h = AJ.jobHtml(wait({ next: { code: "agent_busy", title: "Tổng hợp <lệnh> tuần" } }), UI);
check("chờ việc khác của cộng sự: gọi tên việc đang chặn (escape)", h.includes(T("ajobs.wait.after", { title: "Tổng hợp &lt;lệnh&gt; tuần" }).replace(/"/g, "&quot;")), h);
h = AJ.jobHtml(wait({ next: { code: "board_off" }, board_off: true, start: { task_id: "w1" } }), UI);
check("AI tự vận hành tắt: thẻ chuyển vàng, nói việc không tự chạy, nút Bật là nút chính và nút Chạy riêng việc này",
  h.includes("aj-wait-stuck") && h.includes(T("ajobs.board_off")) && /class="ws-btn primary aj-orch-on" data-aj-orch-on="kanban:w1"/.test(h)
  && /data-aj-start="kanban:w1"/.test(h) && !h.includes(T("ajobs.wait.queued")), h);
h = AJ.jobHtml(wait({ id: "goal:g1", source: "auto", next: null, resume: { goal_id: "g1", revision: 3 },
  cancel: { kind: "goal", goal_id: "g1", revision: 3 } }), UI);
check("mục tiêu Auto đang dừng: giữ nút Tiếp tục làm nút chính, nói cập nhật lúc nào (không phải vào hàng)",
  /class="ws-btn primary aj-resume" data-aj-resume="goal:g1"/.test(h) && h.includes(T("ajobs.updated", { when: T("noti.ago_min", { count: 5 }) })), h);
h = AJ.jobHtml(wait({ id: "team:t3", source: "team", source_label: "Ra mắt", roles: ["helper"], next: { code: "queue", n: 2, team: "Ra mắt" },
  priority: { kind: "team", team_id: "tm1", task_id: "t3", on: false, version: 1 } }), UI);
check("hàng của team: đứng thứ mấy, nút Ưu tiên, vai nhóm vẫn hiện", h.includes(T("ajobs.next.queue", { n: 2, team: "Ra mắt" }))
  && /data-aj-prio="team:t3"/.test(h) && h.includes(T("ajobs.role.helper")), h);
h = AJ.jobHtml(wait({ source: "schedule", id: "sched:r1", next: { code: "sched_next", at: now + 3600, now } }), UI);
check("nhắc hẹn và vòng lặp giữ thẻ riêng của chúng", !/aj-wait[" -]/.test(h) && h.includes("aj-state-waiting"), h);

// ───────────── helpers ─────────────
check("cleanTitle: bỏ tên ở đầu và đuôi ' · tên', viết hoa chữ đầu", AJ.cleanTitle("Miêu Miêu review lệnh", "Miêu Miêu") === "Review lệnh"
  && AJ.cleanTitle("Viết bài · Miêu Miêu", "Miêu Miêu") === "Viết bài" && AJ.cleanTitle("Miêu Miêu", "Miêu Miêu") === "Miêu Miêu"
  && AJ.cleanTitle("Viết bài", "") === "Viết bài");
check("shortPaths: đường dẫn thành tên file, link giữ nguyên", AJ.shortPaths("xem `a/b/c.md`, rồi d/e.txt.") === "xem `c.md`, rồi e.txt."
  && AJ.shortPaths("https://x.com/a/b.html") === "https://x.com/a/b.html" && AJ.shortPaths("1/2 và 3/4") === "1/2 và 3/4");

// ───────────── i18n ─────────────
const keys = Object.keys(vi).filter((k) => /^ajobs\.(ask|dur)\./.test(k));
check("khoá mới có đủ hai thứ tiếng, không gạch ngang dài", keys.length > 30 && keys.every((k) => en[k])
  && !keys.some((k) => /[–—]/.test(vi[k] + en[k])), keys.filter((k) => !en[k]).join(","));
const src = fs.readFileSync(path.join(ROOT, "dashboard", "agent-jobs.js"), "utf8");
const used = Array.from(new Set((src.match(/"ajobs\.(?:ask|dur)\.[a-z_.]+"/g) || []).map((x) => x.slice(1, -1))));
check("mọi khoá ajobs.ask.* dùng trong mã đều có trong vi.json", used.every((k) => vi[k]), used.filter((k) => !vi[k]).join(","));

// ───────────── CSS ─────────────
const css = fs.readFileSync(path.join(ROOT, "dashboard", "console.css"), "utf8");
check("điện thoại: chữ đọc và ô nhập 16px, nút chính rộng hết thẻ và cao 44px",
  /\.aj-ask \.aj-title, \.aj-ask-q, \.aj-ask-pts, \.aj-ask-ta \{ font-size: 16px; \}/.test(css)
  && /\.aj \.aj-ask \.aj-acts \.ws-btn \{ flex: 1 1 0; justify-content: center; min-height: 44px;/.test(css));
check("nút chính nền đặc, chữ theo token tương phản; Huỷ màu đỏ", /\.aj \.aj-ask \.ws-btn\.primary \{ background: var\(--accent-solid\);[^}]*color: var\(--on-accent\)/.test(css)
  && /\.aj \.aj-ask-more \.aj-cancel \{[^}]*color: var\(--danger-ink\)/.test(css));

// ───────────── on the page: each button calls the real route ─────────────
function fakeHost() {
  const L = {};
  return { innerHTML: "", isConnected: true, L,
    addEventListener(t, f) { (L[t] = L[t] || []).push(f); },
    querySelector() { return null; }, contains() { return true; },
    fire(t, target, extra) { (L[t] || []).forEach((f) => f(Object.assign({ type: t, target, preventDefault() {} }, extra || {}))); } };
}
function btn(dataset) { const b = { dataset, classList: { contains: () => false } }; b.closest = () => b; return b; }
function ta(id, value) { return { dataset: { ajAskTa: id }, value, classList: { contains: (c) => c === "aj-ask-ta" } }; }

(async function () {
  const jobs = [
    base({ id: "kanban:q", ask: { kind: "question", via: "answer", task_id: "q", text: "Chọn mẫu nào?" } }),
    base({ id: "kanban:f", ask: { kind: "question", via: "followup", task_id: "f", text: "Gửi cho ai?" } }),
    base({ id: "kanban:c", ask: { kind: "check", task_id: "c", points: ["Thiếu nguồn"] } }),
    base({ id: "kanban:r", ask: { kind: "review", task_id: "r" } }),
    base({ id: "kanban:p", ask: { kind: "permission", task_id: "p" } }),
    base({ id: "kanban:s", ask: { kind: "stuck", task_id: "s", text: "" } }),
  ];
  let orchestration = "auto";
  respond = (url, o) => {
    if (o.method === "POST") return { ok: true, status: "ready", orchestration };
    return { ok: true, jobs, counts: { needs_you: jobs.length }, source_counts: { chat: jobs.length }, next: null };
  };
  const host = fakeHost();
  const m = AJ.mount(host, { slug: "meo", name: "Miêu Miêu", brain: () => "brain-2" });
  await flush(); await flush();
  const posts = () => calls.filter((c) => c.o.method === "POST");

  calls = [];
  host.fire("click", btn({ ajAskSend: "kanban:q" }));
  await flush();
  check("gửi trả lời trống: không gọi server, báo gõ vài chữ", posts().length === 0 && m.state().ui.askErr["kanban:q"] === T("ajobs.ask.need_text"));
  host.fire("input", ta("kanban:q", "Mẫu 2"));
  host.fire("click", btn({ ajAskSend: "kanban:q" }));
  await flush(); await flush();
  let p = posts()[0] || {};
  check("trả lời câu hỏi đang chờ: POST /kanban/task/answer với mã việc, câu trả lời và brain",
    p.url === "/kanban/task/answer" && p.form.id === "q" && p.form.answer === "Mẫu 2" && p.form.brain === "brain-2", JSON.stringify(p.form));
  check("gửi xong: báo đã gửi, xoá chữ nháp, tải lại", m.state().ui.note === T("ajobs.ask.ok.answer", { title: "Review lệnh #T11 SHORT ENA" })
    && !m.state().ui.askDraft["kanban:q"] && calls.some((c) => !c.o.method), m.state().ui.note);

  calls = [];
  host.fire("input", ta("kanban:f", "Gửi chị Lan"));
  host.fire("keydown", ta("kanban:f", "Gửi chị Lan"), { key: "Enter", ctrlKey: true });
  await flush(); await flush();
  p = posts()[0] || {};
  check("Ctrl+Enter gửi; việc cũ kết thúc bằng câu hỏi đi đường nhắn thêm", p.url === "/kanban/task/followup" && p.form.id === "f" && p.form.text === "Gửi chị Lan", JSON.stringify(p));

  calls = [];
  host.fire("click", btn({ ajAskBox: "kanban:c" }));
  check("Sửa lại mở ô ghi chú, chưa gọi server", m.state().ui.askBox["kanban:c"] === "fix" && posts().length === 0);
  host.fire("keydown", ta("kanban:c", ""), { key: "Escape" });
  check("Esc đóng ô ghi chú", !m.state().ui.askBox["kanban:c"]);
  host.fire("click", btn({ ajAskBox: "kanban:c" }));
  host.fire("input", ta("kanban:c", "Thêm nguồn"));
  host.fire("click", btn({ ajAskSend: "kanban:c" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Gửi đi sửa: acceptance decision=fix kèm ghi chú", p.url === "/kanban/task/acceptance" && p.form.decision === "fix" && p.form.note === "Thêm nguồn" && p.form.id === "c", JSON.stringify(p.form));
  calls = [];
  host.fire("click", btn({ ajAskBox: "kanban:c" }));
  host.fire("click", btn({ ajAskSend: "kanban:c" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Gửi đi sửa không ghi chú vẫn được (ghi chú không bắt buộc)", p.url === "/kanban/task/acceptance" && p.form.decision === "fix" && p.form.note === "", JSON.stringify(p.form));

  calls = [];
  host.fire("click", btn({ ajAskAccept: "kanban:c" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Nhận như vậy: acceptance decision=accept", p.url === "/kanban/task/acceptance" && p.form.decision === "accept", JSON.stringify(p.form));

  calls = [];
  host.fire("click", btn({ ajAskApprove: "kanban:r" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Duyệt: chuyển việc sang done", p.url === "/kanban/task/move" && p.form.status === "done" && p.form.id === "r", JSON.stringify(p.form));
  calls = [];
  host.fire("click", btn({ ajAskBox: "kanban:r" }));
  check("Yêu cầu sửa mở ô", m.state().ui.askBox["kanban:r"] === "change");
  host.fire("click", btn({ ajAskSend: "kanban:r" }));
  await flush();
  check("Yêu cầu sửa trống: không gửi", posts().length === 0 && m.state().ui.askErr["kanban:r"]);
  host.fire("input", ta("kanban:r", "Ngắn hơn"));
  host.fire("click", btn({ ajAskSend: "kanban:r" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Yêu cầu sửa: nhắn thêm vào việc", p.url === "/kanban/task/followup" && p.form.text === "Ngắn hơn" && p.form.id === "r", JSON.stringify(p.form));

  calls = []; confirmAsked = []; confirmAnswer = false;
  host.fire("click", btn({ ajAskGrant: "kanban:p" }));
  await flush();
  check("Cho phép: hỏi lại trước (thao tác thật không hoàn tác), bấm huỷ thì không gửi", confirmAsked.length === 1 && posts().length === 0);
  confirmAnswer = true;
  host.fire("click", btn({ ajAskGrant: "kanban:p" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Cho phép: POST /kanban/task/grant", p.url === "/kanban/task/grant" && p.form.id === "p", JSON.stringify(p));

  calls = []; orchestration = "off";
  host.fire("click", btn({ ajAskRetry: "kanban:s" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Thử lại: POST /kanban/task/retry", p.url === "/kanban/task/retry" && p.form.id === "s", JSON.stringify(p));
  check("AI tự vận hành tắt: báo việc chỉ nằm chờ trong hàng, không nói là đang chạy", m.state().ui.note.includes(T("ajobs.ask.ok_board_off")), m.state().ui.note);

  // The Waiting card with AI self-running off: turn it on for the brain, or run this one job.
  jobs.push(base({ id: "kanban:w", bucket: "waiting", ask: undefined, board_off: true, next: { code: "board_off" }, start: { task_id: "w" } }));
  calls = [];
  host.fire("click", btn({ ajOrchOn: "kanban:w" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Bật AI tự vận hành: đúng công tắc của trang Nhiệm vụ cho brain này", p.url === "/kanban/orchestration" && p.form.mode === "auto"
    && p.form.brain === "brain-2" && m.state().ui.note === T("ajobs.wait.ok_on"), JSON.stringify(p.form));
  calls = [];
  host.fire("click", btn({ ajStart: "kanban:w" }));
  await flush(); await flush();
  p = posts()[0] || {};
  check("Chạy riêng việc này: POST /kanban/run với mã việc", p.url === "/kanban/run" && p.form.id === "w", JSON.stringify(p.form));

  respond = (url, o) => (o.method === "POST" ? { ok: false, error: "Việc này không còn chờ câu trả lời" }
    : { ok: true, jobs, counts: {}, source_counts: {}, next: null });
  calls = [];
  host.fire("input", ta("kanban:q", "Mẫu 3"));
  host.fire("click", btn({ ajAskSend: "kanban:q" }));
  await flush(); await flush();
  check("server từ chối: lỗi hiện ngay trên thẻ, giữ chữ đang gõ", m.state().ui.askErr["kanban:q"] === T("ajobs.action_err", { e: "Việc này không còn chờ câu trả lời" })
    && m.state().ui.askDraft["kanban:q"] === "Mẫu 3" && !m.state().ui.busy["kanban:q"]);
  m.destroy();

  console.log(fails ? `\nĐỎ ${fails} mục` : "\nXANH");
  process.exit(fails ? 1 : 0);
})();
