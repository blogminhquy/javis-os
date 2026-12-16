/* Mic không được TỰ chép tiếng động trong phòng thành tin nhắn của người dùng.

       node tests/js/test_mic_khong_tu_gui.js

   Chủ repo báo 01/09/2026: trong khung chat hiện ra một câu anh KHÔNG hề gõ, nội dung như
   lời bài hát nghe nhầm, nằm ở bong bóng bên phải (tức là tin của NGƯỜI DÙNG). Câu hỏi đi
   kèm: "Javis có tự nhập liệu vào chat được không?".

   Câu trả lời của code: server KHÔNG bao giờ ghi được tin vai "user" - mọi kết quả việc nền
   đẩy về đều là "assistant". Chỗ duy nhất sinh ra tin của người dùng là dashboard, và ngoài
   ba đường bấm tay (Enter, nút gửi, nút thử lại) còn MỘT đường tự động: lớp giọng nói nghe
   xong là gọi thẳng sendMessage(), không hỏi lại. Nên mic mở ngoài ý muốn = tin nhắn ma.

   Hai đường mở mic ngoài ý muốn đã bịt, test này giữ cho chúng không mở lại:
     1. Đua trạng thái ở stopListening: bấm rồi thả Space thật nhanh thì onstart chưa chạy,
        isListening còn false, lệnh dừng rơi vào hư không -> mic kẹt mở, onend còn tự khởi
        động lại, và 1.5 giây im lặng sau khi nghe được gì đó là tự gửi.
     2. Barge-in rình suốt đời trang: micStream không bao giờ được đóng, nên mỗi lần Javis đọc
        thành tiếng là bộ rình ngắt lời chạy, và một tiếng động đủ to sẽ TỰ mở mic. */
const fs = require("fs");
const path = require("path");

const root = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const voice = read("dashboard/voice.js");
const app = read("dashboard/app.js");
const html = read("dashboard/index.html");
const server = read("server/main.py");

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// ---- 1. Đua trạng thái: lệnh dừng tới trước khi phiên kịp mở ----
check("startListening đánh dấu _starting trước khi gọi recognition.start()",
  /this\._starting = true;\s*\n\s*this\.recognition\.start\(\);/.test(voice));
// Opening-state and deferred-stop behavior execute in test_voice_capture_lifecycle.js.
check("stopListening ghi nợ khi phiên đang mở dở",
  /else if \(this\._starting\) \{[\s\S]{0,400}this\._stopPending = true;/.test(voice));
check("onstart trả nợ: abort ngay, không báo onStart",
  /if \(this\._stopPending\) \{[\s\S]{0,400}this\.userStopped = true;[\s\S]{0,200}abort\(\)[\s\S]{0,60}return;/.test(voice));
check("start() ném InvalidStateError thì GIỮ cờ _starting (phiên cũ vẫn sắp mở)",
  /if \(!e \|\| e\.name !== "InvalidStateError"\) this\._starting = false;/.test(voice));
check("onstart hạ cờ _starting", /onstart = \(\) => \{\s*\n\s*this\._starting = false;/.test(voice));
check("onend hạ cờ _starting", /onend = \(\) => \{\s*\n\s*this\._starting = false;/.test(voice));
check("onerror hạ cờ _starting", /onerror = \(event\) => \{\s*\n\s*this\._starting = false;/.test(voice));

// ---- 2. Barge-in chỉ rình khi người dùng ĐANG nói chuyện bằng giọng ----
// Bản cũ suy: "_resumeAfterTTS chỉ bật trong _muteRecognition, mà chỗ đó đòi isListening ===
// true, vậy cờ ấy đúng bằng đang-nói-chuyện-bằng-giọng". SUY SAI, và nó khoá luôn cái sai vào
// test: trong hội thoại rảnh tay, nói xong là đồng hồ im lặng ĐÓNG mic trước khi câu trả lời
// kịp đọc, nên tới lượt đọc thì isListening đã false, _muteRecognition thoát ngay và cờ không
// bao giờ bật. Ngắt lời vì thế chưa từng chạy một lần nào (chủ dự án thử thật 15/09).
// Chốt đúng là cờ `handsFree` do app.js đồng bộ. Ý ĐỊNH của mục này giữ nguyên: rảnh tay tắt
// thì Javis đọc trong im lặng, không được tự nghe rồi biến tiếng TV thành tin nhắn.
check("_startBargeMonitor thoát sớm khi KHÔNG trong cuộc nói chuyện bằng giọng",
  /_startBargeMonitor\(\) \{[\s\S]{0,1800}if \(!this\._resumeAfterTTS && !this\.handsFree\) return;/.test(voice));
check("app.js đồng bộ handsFree sang voice.js (và tắt ngay khi mic hỏng)",
  /voice\.handsFree = handsFree && voiceMode !== "live";/.test(app)
  && /function tatRanhTay\(\) \{[\s\S]{0,700}voice\.handsFree = false;/.test(app));
// TTS abort during opening/listening is covered by test_voice_capture_lifecycle.js.

// ---- 3. CANARY: mic vẫn là đường TỰ GỬI, nên hai chốt trên phải còn ----
// Không đổi hành vi này (rảnh tay và bấm-giữ-Space đều cần gửi ngay), chỉ ghi lại cho rõ:
// hễ ai bỏ chốt ở mục 1-2 thì tin nhắn ma quay lại ngay.
check("onTranscript vẫn gửi thẳng, không qua bước xác nhận",
  /onTranscript: \(text\) => \{[\s\S]{0,200}if \(text\) sendMessage\(text\);/.test(app));
// Chỗ thứ 5 (0.55.63) là sendMessage TỰ GỌI LẠI CHÍNH NÓ sau khi file đính kèm tải lên
// xong - cùng một lượt Enter của người dùng bị hoãn, không phải một đường gửi mới.
// Chỗ thứ 6 (0.57.17) cùng kiểu HOÃN chứ không phải đường mới: người dùng nói chen ngang lúc
// Javis đang trả lời thì phải dừng lượt cũ trước, mà server chỉ nhận tin mới khi job cũ đã
// dừng hẳn, nên câu ấy được gửi lại khi `turn_done` về (guiTinCho).
// Chỗ thứ 7 (0.58.2) VẪN là hoãn: mất WebSocket thì câu được giữ lại rồi gửi khi nối lại
// (guiTinDutMang). Trước đó chỗ này vứt tin lặng lẽ - trên iPhone là câu nói bốc hơi.
// Chỗ thứ 10 (0.65.28) VẪN là hoãn: trong cuộc gọi, câu nói lúc Javis đang trả lời không dừng
// lượt cũ nữa mà xếp hàng, gửi khi lượt xong và loa đọc xong (guiCauChoLuot).
const goiGui = (app.match(/(?<!function )\bsendMessage\(/g) || []).length;
// 0.349.0: nút "Gửi lại câu này" nhường chỗ cho nút Tua lại, vốn chỉ đưa câu hỏi về ô nhập, không tự gửi: bớt một chỗ.
// 06/11/2026: thêm một chỗ HOÃN, không phải đường mới: câu người dùng vừa nói cho ChatGPT Live lúc nó hết lượt
// được gửi qua đường Cơ bản (chuyenSangCoBan), thay vì mất. Chỉ chạy khi máy chủ báo hết lượt (code quota/use_basic).
// 19/11/2026: thêm một chỗ HOÃN nữa, không phải đường mới: tin có "/ten" giữa câu mà trang chưa biết (skill, agent,
// workflow vừa cài) thì nạp lại danh sách một lần rồi mới gửi chính tin đó.
check("có 12 chỗ gọi sendMessage (giọng nói, Enter, nút gửi, sau khi tải file xong, sau khi dừng lượt cũ, sau khi nối lại mạng, sau khi mở agent/workflow, adaptive commit, câu chờ lượt trong cuộc gọi, bấm Nghe cuộc gọi hẹn giờ, câu dở khi Live hết lượt, sau khi nạp lại danh sách lệnh /)",
  goiGui === 12, goiGui);
check("chỗ thứ 12 nằm TRONG sendMessage, chỉ chạy sau khi nạp lại danh sách lệnh, và chỉ một lần",
  /window\.JavisSlash\.coLenhLa\(msg\)[\s\S]{0,250}_lenhMoi: true[\s\S]{0,100}sendMessage\(msg, o\);/.test(app));
check("chỗ thứ 11 chỉ gửi câu đã nói dở, khi chuyển đường Cơ bản",
  /function chuyenSangCoBan\(cauDangNoi = ""[\s\S]{0,500}if \(cauDangNoi\) sendMessage\(cauDangNoi\);/.test(app));
// Chỗ thứ 11 (0.203.0) KHÔNG phải mic tự gửi: người dùng bấm Nghe trên thẻ cuộc gọi hẹn giờ, đường giọng cơ bản
// gửi câu mở đầu nhờ Javis đọc nhắc hẹn (goiDenTheoLich, test_incoming_call_0203.js).
// Reconnect sends and cancellation across chats execute in test_voice_app_session.js.
check("chỗ thứ 5 nằm TRONG sendMessage và chỉ chạy sau Promise.all của file đang tải",
  /Promise\.all\(dangTai\.map\(a => a\.xong[\s\S]{0,300}sendMessage\(text, opts\);/.test(app));
check("chỗ thứ 6 là tin hoãn, chỉ gửi sau khi lượt cũ đã dừng",
  /function guiTinCho\(\) \{[\s\S]{0,550}if \(t\) sendMessage\(t,opts\);/.test(app)
  && /if \(isActive && _tinChoLuot\) guiTinCho\(\);/.test(app));

// ---- 4. Server không tự nhập liệu: việc nền luôn là tin của Javis ----
check("push_to_chat ghi vai assistant, không bao giờ là user",
  /def push_to_chat[\s\S]{0,1900}append_message\(sid, "assistant", clean\)/.test(server));
// Năm chỗ ghi vai "user": bốn đường nhập liệu và một thao tác duyệt quy trình.
// Bốn đường nhập liệu là: WebSocket của dashboard,
// tin nhắn đến từ Telegram/Zalo (phiên riêng theo chat_id), và HAI chỗ trong phiên nghe nói
// thẳng `/ws/voice-live` (Voice V2, 0.57.0): chữ người dùng gõ vào phiên Live, và bản ghi CUỐI
// của câu họ vừa NÓI do nhà cung cấp trả về - đó là giọng thật của họ, không phải máy tự nhập.
// Con số này nhích lên là có đường mới đẻ ra tin của người dùng - phải đọc lại xem nó đến từ
// đâu trước khi sửa test.
// 2026-11-08 (performance stage 3): a write may run in a worker thread, `asyncio.to_thread(store.append_message, sid,
// "user", ...)`: the same write, so both spellings count.
const GHI_USER = /append_message(?:\(|, )[^)]*"user"/g;
const ghiUser = (server.match(GHI_USER) || []).length;
// 0.64.66 thêm chỗ thứ sáu: lượt nối tiếp sau khi việc chạy nền xong (_start_followup_turn)
// ghi tin mở lượt, có đánh dấu "[Việc chạy nền đã xong]", để mở lại hội thoại vẫn hiểu vì sao
// Javis tự nói tiếp. Không phải chữ của mic nên không đụng luật "mic không tự gửi".
// 0.206.0 thêm chỗ thứ bảy: tin GÕ thêm trong lúc lượt đang chạy (action "steer", steer_inbox.py), ghi ngay khi tới để
// lịch sử đúng thứ tự. Người dùng tự gõ và bấm gửi, không phải mic tự gửi.
// 0.213.0 adds the eighth: a message typed on a chat channel (Telegram, Zalo...) while a turn runs is written to the
// session when that turn reads it (steer_inbox sink in _tg_answer). Typed and sent by the owner, never the mic.
// 0.236.0 adds the ninth, inside voice_live_ws: a message with files TYPED in the chat during a Live call (the "ask"
// frame) is stored there instead of by an ordinary chat turn. Typed and sent by the owner, never the mic.
// 0.441.0 adds the tenth, main._gate_luu_luot: a Javis Gate note (chat_bridge.ghi_chep) in which ChatGPT or Claude
// records what the OWNER said in that outside chat. It carries the Gate block naming its source, and no engine runs on
// it. Written by an outside AI the owner connected and allowed (Draft or Full level), never the mic.
// 2026-12-15 adds the eleventh, main._member_message: a message an account other than the owner TYPED and sent in its
// own confined chat (member_chat.py). Typed by that person, never the mic.
// 2026-12-16 adds the twelfth, main._member_channel_answer (D6): a message that account TYPED in its own chat with the
// owner's Telegram or Zalo bot, linked to it with a code. Text only, never the mic.
check("chỉ 12 chỗ ghi vai user (web + bot + 3 Live + duyệt quy trình + nối tiếp việc nền + gửi thêm lúc đang chạy, web và kênh + ghi chép Javis Gate + chat tài khoản trên web và trên kênh)", ghiUser === 12, ghiUser);
check("the eleventh write sits INSIDE _member_message",
  /async def _member_message[\s\S]{0,6000}append_message, conv_sid, "user", text, client_msg_id=cmid or None\)/.test(server));
check("the twelfth write sits INSIDE _member_channel_answer",
  /async def _member_channel_answer[\s\S]{0,4000}append_message, conv_sid, "user", text\)/.test(server));
check("chỗ thứ sáu nằm TRONG _start_followup_turn",
  /async def _start_followup_turn[\s\S]{0,1600}store\.append_message\(conv_sid, "user", text\)/.test(server));
const approvalBody = server.slice(server.indexOf('if action == "wf_resume":'), server.indexOf('if action == "resume_now":'));
check("đường ghi thứ năm chỉ thuộc thao tác duyệt quy trình",
  (approvalBody.match(GHI_USER) || []).length === 1
  && approvalBody.includes('store.append_message(_sid, "user", _msg)'));
const liveBody = (server.match(/async def voice_live_ws\([\s\S]*?\n@app\./) || [""])[0];
check("ba chỗ nằm TRONG voice_live_ws (gõ chữ, câu đã nói, tin có file)", (liveBody.match(GHI_USER) || []).length === 3);

// ---- 5. cache-bust ----
const v = (f) => Number((html.match(new RegExp(f.replace(/\./g, "\\.") + "\\?v=(\\d+)")) || [])[1] || 0);
check("voice.js đã bump ?v= (>= 16)", v("voice.js") >= 16, v("voice.js"));

console.log();
check("slash only sends after opening the selected session", /if \(\!opened\) return;[\s\S]{0,150}if \(_slash.message\) sendMessage\(_slash.message\)/.test(app));
if (fails.length) {
  console.log("THAT BAI " + fails.length + ": " + fails.join(", "));
  process.exit(1);
}
console.log("OK - test_mic_khong_tu_gui: tat ca pass");
