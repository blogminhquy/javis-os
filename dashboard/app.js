// Lấy host động → mở từ máy khác / đổi cổng vẫn chạy (không hardcode localhost)
const WS_ORIGIN = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}`;
// On the page of a view (account_view.py) the socket names it, as every request of that page does (account-mode.js).
const _wsView = typeof window !== "undefined" && window.JavisAccount && window.JavisAccount.view ? window.JavisAccount.view() : null;
const WS_URL = `${WS_ORIGIN}/ws${_wsView ? `?view=${encodeURIComponent(_wsView.id)}` : ""}`;
let ws = null;
let isProcessing = false;      // = phiên ĐANG XEM có lượt chạy không (dẫn xuất từ turns[savedSessionId])
let cancelledTurn = false;     // (giữ để tương thích - không còn dùng)
// ĐA HỘI THOẠI SONG SONG: mỗi phiên giữ trạng thái stream RIÊNG, định tuyến theo session_id. Mở
// "hội thoại mới" KHÔNG giết phiên đang chạy - nó chạy nền + tự lưu, vào Lịch sử bấm lại xem tiếp.
const turns = {};              // sid -> { text, bubble, spoke, running }
if (!window.JavisRunning) window.JavisRunning = new Set();   // sid đang generate → sidebar hiện icon đang chạy
function newSid() { try { return crypto.randomUUID().replace(/-/g, ""); } catch (e) { return Date.now().toString(36) + Math.random().toString(36).slice(2, 10); } }
function setSessionRunning(sid, on) {
  if (!sid) return;
  if (on) window.JavisRunning.add(sid); else window.JavisRunning.delete(sid);
  try { if (window.JavisChatSide && window.JavisChatSide.refresh) window.JavisChatSide.refresh(); } catch (e) {}
  emitTurnProgress(sid);
}
// A chat turn started, made a step, or ended. The Jobs tab of the Partners page (agent-jobs.js) listens to show the
// assistant's running chat turn with its plan: a chat turn is not a queued job, so the tab looked empty while the
// assistant was clearly working (owner, 08/11/2026).
function emitTurnProgress(sid) {
  try { window.dispatchEvent(new CustomEvent("javis:chat-turn", { detail: { sid: sid } })); } catch (e) {}
}
// { sid, running, steps, buoc } of a chat's turn (the open chat when `sid` is empty), or null when none ran here.
window.JavisChatLive = {
  turn: function (sid) {
    const id = sid || savedSessionId;
    const t = id ? turns[id] : null;
    if (!t) return null;
    return { sid: id, running: !!t.running, steps: (t.buoc && t.buoc.so) || 0, buoc: t.buoc || null };
  },
};

// Lưu & khôi phục phiên gần nhất (hội thoại + số liệu + session Claude)
const SESSION_KEY = "javis.session.v1";
let convo = [];            // [{role:"user"|"javis", text, atts}]
let savedSessionId = null; // session_id của Claude để resume sau khi F5
// Typed messages the server has not confirmed yet (chat_ack), kept in localStorage so a page the phone killed in the
// background still sends them after it reloads. See _trackUnacked.
const UNACKED_KEY = "javis.unacked.v1";
let _unacked = [];
// A copy kept in this browser belongs to the account that made it (chat-cache.js, "Whose copies"): no other account's
// page draws it or sends it. _copyOwner() is stored with each copy as `who`.
function _copyOwner() {
  return (typeof window !== "undefined" && window.JavisChatCache?.who?.()) || "";
}
function _ownCopy(rec) {
  return typeof window !== "undefined" && !!window.JavisChatCache?.mine?.(rec);
}
try { const a = JSON.parse(localStorage.getItem(UNACKED_KEY) || "[]"); if (Array.isArray(a)) _unacked = a.filter(_ownCopy); } catch (e) {}
const stopBtn = document.getElementById("stopBtn");
let stopTag = null;        // tag phiên chat server phát qua message hello → Stop chỉ ngắt phiên MÌNH

function updateStopBtn() {
  const active = isProcessing || voice.isSpeaking();
  // 0.206.0: while Javis works, typed text can still go out (as an add-on to the running turn).
  // 2026-11-19 (owner: "khi gõ trong lúc 1 lệnh đang chạy thì anh muốn nút ngắt lệnh chuyển thành nút gửi thêm việc
  // đang làm để không tốn thêm diện tích"): Stop and the add-on send share ONE spot. Text or an attachment in the box
  // turns Stop into send; emptying the box brings Stop back.
  const boSung = coTheGuiBoSung();
  stopBtn.style.display = active && !boSung && !window.JavisExecution?.unstoppable() ? "flex" : "none";
  // With Stop gone, the send in its spot must be pressable: text that arrives without a keystroke (dictation, an
  // attachment) only reaches this function, not syncActiveUI, so the lock is refreshed here too.
  if (isProcessing) sendBtn.disabled = !boSung || (sendBtn.dataset || {}).wsLock === "1";
  // 0.231.0: two buttons (owner 2026-10-19). An empty box shows the voice chat button; text or an attachment turns
  // it into send. In a call the button stays the red hang-up and the dictate mic steps aside.
  const goi = handsFreeActive();
  const coNoiDung = coNoiDungGui();
  sendBtn.style.display = (active ? boSung : coNoiDung) ? "flex" : "none";
  sendBtn.title = boSung ? window.t("app.steer_send") : window.t("bar.send");
  voiceBtn.style.display = goi || (!active && !coNoiDung) ? "" : "none";
  const dictBtn = document.getElementById("dictBtn");
  if (dictBtn) dictBtn.style.display = goi ? "none" : "";
}
function coNoiDungGui() {
  try { return !!(chatInput.value.trim() || pendingAttachments.some(a => a.path)); }
  catch (e) { return false; }
}
function coTheGuiBoSung() {
  try { return isProcessing && !handsFreeActive() && !!(chatInput.value.trim() || pendingAttachments.some(a => a.path)); }
  catch (e) { return false; }
}

// Đồng bộ nút gửi/dừng + cờ isProcessing theo lượt của phiên ĐANG XEM (savedSessionId).
function syncActiveUI() {
  const t = savedSessionId ? turns[savedSessionId] : null;
  isProcessing = !!(t && t.running);
  // Workspace may lock send while its session is not ready (dataset.wsLock); both reasons count.
  sendBtn.disabled = (isProcessing && !coTheGuiBoSung()) || sendBtn.dataset.wsLock === "1";
  // Đang trả lời thì khoá nút gửi lại của mọi tin (CSS .transcript.busy) cho khỏi chồng lượt.
  try { chatArea.classList.toggle("busy", isProcessing); } catch (e) {}
  updateStopBtn();
}

function stopCurrent() {
  if (window.JavisExecution?.unstoppable()) return;
  try { ketThucTheoLoi(false); } catch (e) {}
  voice.stopSpeaking();
  const sid = savedSessionId;
  try { if (window.JavisLenh) window.JavisLenh.tamDungVi(sid); } catch (e) {}   // Dừng cũng tạm dừng /goal (0.290.0: không xoá)
  if (sid && adaptiveCurrent.has(sid)) adaptiveCancelled.add(adaptiveCurrent.get(sid));
  if (sid && turns[sid] && turns[sid].cancelPending) turns[sid].cancelPending();
  // Dừng ĐÚNG phiên đang xem (phiên nền khác vẫn chạy). Server huỷ lượt + gửi turn_done về.
  if (sid && ws && ws.readyState === WebSocket.OPEN) {
    try { ws.send(JSON.stringify({ action: "stop", session_id: sid })); } catch (e) {}
  }
  // Stopped: a message of this chat still waiting for its ack must not be sent again on the next socket.
  if (sid && _unacked.some(u => u.sid === sid)) { _unacked = _unacked.filter(u => u.sid !== sid); _saveUnacked(); }
  if (sid) {
    // Luôn gửi thêm qua HTTP: socket có thể OPEN trên giấy mà đã chết (máy ngủ, đổi Wi-Fi), lệnh
    // Dừng gửi vào đó là rơi mất. Dừng hai lần vô hại, server huỷ theo phiên. Job không phụ thuộc
    // connection nên HTTP luôn tới được đúng lượt.
    fetch("/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sid }),
    }).catch(() => {});
  }
  window.JavisExecution?.stopped();
  hideActivity();
  // Nhớ lượt vừa dừng: turn_done của nó có thể về SAU khi lượt mới đã chạy (xem _luotDaDung).
  if (sid && turns[sid] && turns[sid].running && turns[sid].id) _luotDaDung[sid] = turns[sid].id;
  if (sid && turns[sid]) turns[sid].running = false;
  setSessionRunning(sid, false);
  try { runActions(turn.turnDone()); } catch (e) {}   // bấm Dừng: hết lượt, orb theo đạo diễn
  syncActiveUI();
}
function handsFreeActive() { return typeof handsFree !== "undefined" && handsFree; }
// 0.188.0 (Javis Core spec 9): one line in the chat saying the open chat belongs to another brain, with a button to
// switch the dashboard to it. Javis already answers on that chat's brain (server side); this makes it visible.
function veNhanBrain(ten, uiVal) {
  try {
    const area = document.getElementById("chatArea");
    if (!area || !ten) return;
    const cu = area.querySelector(".jv-brain-note");
    if (cu) cu.remove();
    const d = document.createElement("div");
    d.className = "jv-brain-note";
    d.setAttribute("role", "status");
    const sp = document.createElement("span");
    sp.textContent = window.t("app.brain_of_chat", { name: ten });
    d.appendChild(sp);
    const gs = document.getElementById("graphSource");
    if (gs && uiVal && [...gs.options].some(o => o.value === uiVal)) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "jv-brain-note-btn";
      b.textContent = window.t("app.brain_switch_to", { name: ten });
      b.onclick = () => { gs.value = uiVal; gs.dispatchEvent(new Event("change")); d.remove(); };
      d.appendChild(b);
    }
    area.insertBefore(d, area.firstChild);
  } catch (e) {}
}
function currentBrainPath() {
  const v = document.getElementById("graphSource").value;
  return v.startsWith("path:") ? v.slice(5) : "brain";
}

// Elements
const chatArea = document.getElementById("chatArea");
const chatInput = document.getElementById("chatInput");
const sendBtn = document.getElementById("sendBtn");
const voiceBtn = document.getElementById("voiceBtn");
const voiceInterim = document.getElementById("voiceInterim");

// ---- Voice V3: chữ đang nghe hiện NGAY TRONG KHUNG CHAT (chủ dự án 2026-09-14) ----
// Trước đây chữ tạm đè lên khối não (#voiceInterim), xa cột hội thoại. Nay nó là một bong bóng
// NHÁP ở cuối cột chat, cùng vị trí tin thật sẽ xuất hiện khi gửi, như ChatGPT Voice. Rỗng thì
// gỡ bong bóng. Bong bóng nháp không vào convo, không lưu; khi gửi thì appendUserMessage thay nó.
let _nhapGiongEl = null;
function nhapGiong(text) {
  text = String(text || "").trim();
  if (voiceInterim) voiceInterim.textContent = "";
  if (!text) {
    if (_nhapGiongEl) { try { _nhapGiongEl.remove(); } catch (e) {} _nhapGiongEl = null; }
    return;
  }
  if (!_nhapGiongEl || !_nhapGiongEl.isConnected) {
    const div = document.createElement("div");
    div.className = "msg msg-user msg-nhap-giong";
    div.innerHTML = '<div class="bubble"><div class="utext"></div></div>';
    chatAppend(div);
    _nhapGiongEl = div;
  }
  _nhapGiongEl.querySelector(".utext").textContent = text;
  scrollBottom();
}
const orbState = document.getElementById("orbState");

// Thanh trạng thái đã bỏ tên workspace + ngày tháng (0.9.195) - element có thể không còn,
// nên mọi truy cập phải guard để trang không chết trắng nếu thiếu.
fetch("/config").then(r => r.json()).then(cfg => {
  const wn = document.getElementById("workspaceName");
  if (wn) wn.textContent = cfg.workspace_name || "Javis OS";
}).catch(() => {});

// ============================================
// Orb state
// ============================================
function setOrbState(state, label, petState) {
  orbState.className = "orb-state " + state;
  orbState.textContent = label;
  const thinking = state === "thinking";
  _thinkingActive = thinking;
  if (javisGraph) javisGraph.setThinking(thinking);
  // Linh vật ở mép màn hình diễn theo ĐÚNG trạng thái này, không có nguồn riêng: nếu chữ
  // trên orb nói "đang nghĩ" mà pet vẫn ngồi chớp mắt thì một trong hai đang nói dối.
  // Lớp rỗng "" của orb là trạng thái nghỉ.
  // `petState` chỉ khác `state` ở chỗ orb không vẽ riêng: "hearing" (mic đã bắt được giọng,
  // orb vẫn hiện lớp listening như lúc chờ nghe).
  try { if (window.JavisPet) window.JavisPet.setState(petState || state || "idle"); } catch (e) {}
  try { if (window.JavisWorkspace) window.JavisWorkspace.onChatState(state || "idle"); } catch (e) {}
}

// ============================================
// Voice
// ============================================
const attention = new window.JavisVoiceAttention.Attention();
const voice = new JavisVoice({
  lang: "vi-VN",
  // KHÔNG bật preserveTranscript (0.64.73). 0.64.32 bật nó: chữ Groq Whisper chỉ còn là "gợi
  // ý", tin gửi đi luôn là chữ Chrome, nên người đã CHỌN Groq cũng chỉ nhận được bản Chrome
  // tiếng Việt chép tiếng Anh thành "clash", "cloud Play". Chủ dự án 27/09: "lần trước có bản
  // nhận đúng Việt Anh, tuyệt vời lắm, giờ không tái hiện được" - chính là bản trước 0.64.32.
  // Chữ Chrome vẫn hiện TẠM lúc đang nói; câu chốt gửi đi là chữ Groq (Groq lỗi thì chữ Chrome).
  onPlaybackError: () => ghiChuThoang(window.t("app.voice_playback_failed")),
  acceptTranscript: (text) => !handsFree || attention.accept(text),
  // Câu bị rào chú ý chặn nhưng mở đầu gần giống tên gọi ("David ơi"): cho tai nghe lại rồi
  // xét lại trên chữ của tai (0.65.15, voice.js onTranscript).
  wakeCandidate: (text) => handsFree && attention.wakeCandidate(text),
  onStart: () => {
    voiceBtn.classList.add("recording");
    if (!adaptive.running()) nhapGiong("");
    adaptive.start();
    runActions(turn.micOn());
  },
  onInterim: (text) => {
    if (handsFree && !attention.preview(text)) { nhapGiong(""); return; }
    if (adaptive.input(text)) return;
    nhapGiong(text);
    if (text) petReact("nghe");   // mỗi lần bắt thêm chữ, linh vật gật nhẹ một cái
    // Đang tạm dừng vì nghi chen ngang mà có chữ -> chen ngang THẬT: đạo diễn trả stop_tts.
    // Đọc phần Javis đã đọc ra tiếng TRƯỚC khi dừng, để tin kế tiếp mang ngắt_lời=.
    if (turn.interrupted && text) turn.setInterruptedAt(voice.lastSpokenPrefix());
    runActions(turn.interim(text));
  },
  onTranscript: (text) => {
    voiceBtn.classList.remove("recording");
    if (adaptive.manual(text)) return;
    nhapGiong("");
    text = veTinTuGiong(text);   // luật CHỜ / DỪNG của đạo diễn: trả "" khi không gửi
    if (text) sendMessage(text);
  },
  onEnd: () => {
    voiceBtn.classList.remove("recording");
    // Hands-free: giữ trạng thái chờ nghe lại, đừng reset về SẴN SÀNG cho đỡ nháy.
    // Phiên nghe kết thúc mà không có chữ (tiếng ồn rồi im) thì vẫn phải hạ cờ "đang nói":
    // endpoint("") không gửi gì, chỉ trả đạo diễn về listening để tin nền được đọc tiếp.
    if (adaptive.holding() || adaptive.blocked()) return;
    if (!handsFree) runActions(turn.micOff());
    else runActions(turn.endpoint(""));
  },
  onTranscribing: () => capNhatOrb(),
  onError: (err) => {
    adaptive.save("capture_error");
    voiceBtn.classList.remove("recording");
    // Mic hỏng hẳn thì TẮT chế độ rảnh tay. Không tắt thì vòng giữ mic 500ms bên dưới cứ mở
    // lại mãi, mỗi lần một hộp thoại chặn - người dùng bấm OK xong nửa giây sau nó nổ tiếp,
    // không còn đường nào bấm vào trang nữa. Đúng cảnh người dùng báo 04/09.
    if (voice.micHong && voice.micHong()) { tatRanhTay(); runActions(turn.errorMic(err)); }
    else runActions(turn.micOff());
    alertMic(err);
  },
  // ---- Voice V1: móc nối đạo diễn (voice-turn.js) ----
  endpointDelay: (text) => turn.delayFor(text),
  onBargeStart: () => runActions(turn.bargeStart()),
  // Nhá tiếng xong, chắc là người thật: dừng hẳn và mở tai ngay, không qua cửa sổ chờ chữ.
  onBargeConfirm: () => runActions(turn.bargeConfirmed(voice.lastSpokenPrefix())),
  onSpeakStart: () => runActions(turn.ttsStart()),
  onSpeakEnd: () => { runActions(turn.ttsEnd()); setTimeout(guiCauChoLuot, 0); },   // 0.65.28: loa im thì gửi câu đang chờ
  onSlow: (cham) => runActions(turn.setSlow(cham)),
});

// ============================================
// Voice V1 - đạo diễn hội thoại (docs/dev/2026-10-voice-call-spec.md phụ lục A1)
// ============================================
// voice-turn.js giữ toàn bộ luật (chờ bao lâu rồi gửi, "khoan" nghĩa là gì, chen ngang thật
// hay giả); app.js chỉ THỰC HIỆN mảng hành động nó trả về và vẽ orb theo trạng thái thật.
const turn = new window.JavisVoiceTurn.VoiceTurn({
  minDelay: parseInt(localStorage.getItem("javis.endpoint") || "1200", 10) || 1200,
});
let adaptiveCapable = false;
const adaptiveOutbox = new Map(), adaptiveCurrent = new Map(), adaptiveCancelled = new Set();
let adaptiveContinuation = '';
const adaptive = window.JavisAdaptiveUI({
  browserMode:()=>voiceMode!=="live", capable:()=>adaptiveCapable,
  handsFree:()=>handsFree, connected:()=>!!ws&&ws.readyState===WebSocket.OPEN,
  speaking:()=>voice.isSpeaking(), managed:on=>{voice.managedEndpoint=on && !attention.waiting() && !adaptive.blocked();},
  cancelCapture:()=>voice.cancelListening(), draft:nhapGiong,
  preserve:text=>{chatInput.value=[chatInput.value,text].filter(Boolean).join("\n");},
  accept:text=>!handsFree||attention.accept(text),
  state:holding=>{turn.userSpeaking=holding;turn.waiting=holding;runActions(turn._recompute());},
  expireAttention:()=>{attention.until=0;attention.candidateUntil=0;},
  keepAttention:()=>attention.keepActive(), openAttention:()=>attention.start(),
  listen:()=>voice.startListening(true),
  stop:()=>stopCurrent(),
  interrupt:()=>{
    if((isProcessing || voice._awaitingFirstAudio) && savedSessionId) {
      adaptiveContinuation=adaptiveCurrent.get(savedSessionId)||'';
      if(adaptiveContinuation) adaptiveCancelled.add(adaptiveContinuation);
      stopCurrent(); cum.reset();
    }
  },
  send:text=>{_tuGiong=true;sendMessage(text,{adaptive:{utterance_id:newSid(),response_policy:'ack_only',continuation_of:adaptiveContinuation}});adaptiveContinuation='';},
  // Chế độ tự nhiên chốt câu: tách bản ghi cho tai nghe lại trước khi huỷ phiên nhận dạng, rồi
  // mới gửi (0.65.15). Không có tai thì commitWithEar trả ngay chữ nháp.
  commit(text){const d=this;voice.commitWithEar(text).then(t=>d.send(t||text));}
});
function renderVoiceReceipt(el, data) {
    if(el) {
      const b=document.createElement('button'); b.type='button';b.className='js-btn';
      b.textContent=window.t('app.adaptive_answer');
      b.onclick=()=>{
        if(!ws||ws.readyState!==WebSocket.OPEN||isProcessing)return;
        adaptiveCancelled.delete(data.utterance_id);
        adaptiveCurrent.set(data.session_id,data.utterance_id);
        turns[data.session_id]={text:'',bubble:null,spoke:false,running:true};
        ws.send(JSON.stringify({action:'voice_answer',session_id:data.session_id,message_id:data.message_id,brain:currentBrainPath()}));
        b.disabled=true;syncActiveUI();runActions(turn.turnStart());
      };
      const label=document.createElement('span'); label.textContent=window.t('app.adaptive_ack')+' ';el.append(label,b);
    }
}
function adaptiveReceipt(data) {
  const pending=adaptiveOutbox.get(data.utterance_id);
  if(pending) { adaptiveOutbox.delete(data.utterance_id); if(pending.retryButton) pending.retryButton.remove(); }
  if(data.session_id!==savedSessionId) return;
  if(adaptiveCancelled.has(data.utterance_id) || (adaptiveCurrent.has(data.session_id) && adaptiveCurrent.get(data.session_id)!==data.utterance_id)) return;
  if(data.type==='voice_commit_error') {appendJavisError(data.content);runActions(turn.turnDone());return;}
  if(data.response_policy==='ack_only' && !data.answer_requested) {
    const el=pending&&pending.element;
    renderVoiceReceipt(el,data);
    delete turns[data.session_id];setSessionRunning(data.session_id,false);hideActivity();syncActiveUI();runActions(turn.turnDone());
  } else if(data.created===false && !data.answer_requested && !data.running) {
    // A retry only retrieves a receipt; never regenerate a possibly executed action.
    delete turns[data.session_id];setSessionRunning(data.session_id,false);hideActivity();syncActiveUI();runActions(turn.turnDone());
    ghiChuThoang(window.t('app.adaptive_received'));
  }
}
let _bargeTimer = null;   // 2 giây sau khi tạm dừng mà không có chữ -> chen ngang giả
let _waitTimer = null;    // "khoan" rồi im lâu -> thôi chờ
let _ngatLoiTai = "";     // câu Javis bị ngắt lúc đọc, đi vào tin kế tiếp rồi xoá

// ---- Voice V3: cắt cụm cho loa + câu tiến độ (docs/dev/2026-10-voice-call-spec.md phụ lục A2) ----
// Chữ stream của MỌI làn đi qua voice-chunker.js rồi mới ra loa: đọc theo cụm tự nhiên (hết
// câu, hoặc phẩy/liên từ khi cụm đầu, hoặc im lâu mà loa đang im) thay vì đọc từng mẩu vài từ.
const cum = new window.JavisVoiceChunker.Chunker();
let _cumTimer = null;
function docCum(chunks, t) {
  if (t && t.imLoa) return;   // 0.65.28: người dùng đã cắt lời lượt này, chữ còn lại chỉ hiện, không đọc
  (chunks || []).forEach((c) => {
    if (!c || !c.trim()) return;
    voice.enqueueSpeak(c);
    if (t) t.spoke = true;
    turn.noteSpoke();
  });
}
// Đồng hồ 150 ms chạy suốt lượt: đẩy cụm dở khi im lâu mà loa im, và nói câu tiến độ khi xử lý
// quá lâu chưa có chữ nào (chỉ trong phiên nói chuyện bằng giọng, tức đang rảnh tay).
function batDongHoCum() {
  if (_cumTimer) return;
  _cumTimer = setInterval(() => {
    const t = savedSessionId ? turns[savedSessionId] : null;
    if (!t || !t.running) { clearInterval(_cumTimer); _cumTimer = null; return; }
    if (!voice.ttsEnabled || adaptive.holding()) return;
    docCum(cum.tick(Date.now(), !voice.isSpeaking()), t);
    if (handsFree) runActions(turn.fillerCheck(Date.now()));
  }, 150);
}
function noiTienDo() {
  const opts = String(window.t("app.voice_filler") || "").split("|").map(s => s.trim()).filter(Boolean);
  // uncounted: câu tiến độ không thuộc câu trả lời, không tính vào số từ đã đọc (chữ theo lời).
  if (opts.length) voice.enqueueSpeak(opts[Math.floor(Math.random() * opts.length)], { uncounted: true });
}

// ---- Voice V3: chữ hiện THEO LỜI ĐỌC (karaoke), như ChatGPT Voice ----
// Đang nói chuyện bằng giọng thì hiện trọn cụm đang đọc để chữ không chạy sau loa
// (voice.visibleWords); ở Live thì theo tỉ lệ ms đã phát trên ms
// đã xếp lịch (JavisVoiceLive.progress). Bị ngắt lời thì bong bóng dừng đúng chỗ đã nói kèm "…".
// Đọc xong hết mới vẽ markdown đầy đủ (ảnh, link, bảng, chip hỏi lại). Chữ đã về từ model mà
// chưa tới lượt phát thì chưa hiện.
let _theoLoi = null;   // { el, text, ask, live, shown, chuaXong }
function dangTheoLoi() { return handsFree && voice.ttsEnabled; }
function batTheoLoi(el, text, ask, live) {
  if (!el) return;
  if (_theoLoi && _theoLoi.el !== el) ketThucTheoLoi(false);
  const cu = (_theoLoi && _theoLoi.el === el) ? _theoLoi : null;
  _theoLoi = { el, text: String(text || ""), ask: ask || (cu && cu.ask) || null, live: !!live,
               shown: cu ? cu.shown : -1, chuaXong: cu ? cu.chuaXong : true };
  veTheoLoi();
}
function _chuTheoLoi(s) { return s.live ? s.text : voice._cleanForTTS(s.text); }
function veTheoLoi() {
  const s = _theoLoi; if (!s) return;
  const C = window.JavisVoiceChunker;
  const full = _chuTheoLoi(s), tong = C.countWords(full);
  let n;
  if (s.live) {
    const p = window.JavisVoiceLive ? window.JavisVoiceLive.progress() : null;
    n = (p && p.total > 0) ? Math.round(tong * Math.min(1, p.played / p.total)) : Math.max(0, s.shown);
  } else n = voice.visibleWords();
  n = Math.max(s.shown, Math.min(n, tong));
  if (n === s.shown) return;
  s.shown = n;
  s.el.querySelector(".bubble").innerHTML = n > 0 ? escapeHtml(C.takeWords(full, n)) : '<span class="theo-loi-cho">…</span>';
  scrollBottom();
}
// Kết thúc: vẽ đầy đủ (đọc xong hoặc chuyển lượt) hoặc đóng băng ở chỗ đã nói (bị ngắt lời).
function ketThucTheoLoi(biNgat) {
  const s = _theoLoi; if (!s) return;
  _theoLoi = null;
  const host = s.el.querySelector(".bubble");
  const full = _chuTheoLoi(s), tong = window.JavisVoiceChunker.countWords(full);
  if (biNgat && s.shown > 0 && s.shown < tong) {
    host.innerHTML = escapeHtml(window.JavisVoiceChunker.takeWords(full, s.shown)) + " …";
  } else {
    host.innerHTML = markdownToHtml(s.text, undefined, s.el.dataset.anhV);
  }
  if (s.ask) window.JavisAsk.render(s.el, s.ask, true);
  if (s.live && window.JavisVoiceLive) window.JavisVoiceLive.resetProgress();
}
// Gọi ~20 lần/giây từ vòng vẽ orb: cập nhật chữ, và khi lượt xong + loa im thì vẽ đầy đủ.
function nhipTheoLoi() {
  const s = _theoLoi; if (!s) return;
  veTheoLoi();
  let dangChay, loaIm;
  if (s.live) {
    dangChay = s.chuaXong;
    loaIm = !(window.JavisVoiceLive && window.JavisVoiceLive.isSpeaking());
  } else {
    const t = savedSessionId ? turns[savedSessionId] : null;
    dangChay = !!(t && t.running);
    loaIm = !voice.isSpeaking() && !voice.isPaused() && !(voice.speechQueue && voice.speechQueue.length);
  }
  if (!dangChay && loaIm) ketThucTheoLoi(false);
}

const ORB_LABEL = {
  idle: ["", "orb.ready"],
  listening: ["listening", null],
  user_speaking: ["listening", null],
  waiting_for_user: ["waiting", "app.orb_waiting"],
  processing: ["thinking", "app.orb_thinking"],
  speaking: ["speaking", "app.orb_speaking"],
  interrupted: ["paused", "app.orb_paused"],
  reconnecting: ["reconnecting", "app.orb_reconnecting"],
  error: ["error", "app.orb_mic_error"],
};
function capNhatOrb() {
  let [cls, key] = ORB_LABEL[turn.state] || ORB_LABEL.idle;
  let label;
  if (handsFree && attention.waiting()) {
    cls = "waiting"; label = window.t("app.voice_focus_waiting");
  } else if (voice.isTranscribing && !voice.isListening && !voice.isSpeaking()) {
    cls = "thinking"; label = window.t("app.orb_transcribing");
  } else if (turn.state === "listening" || turn.state === "user_speaking") {
    label = handsFree ? window.t("app.orb_listening_always") : window.t("app.orb_listening");
  } else if (turn.state === "processing" && turn.tool) {
    label = window.t("app.orb_tool", { tool: compactToolLabel(turn.tool).label });
  } else {
    label = window.t(key);
  }
  if (turn.slow) label += " · " + window.t("app.orb_slow");
  if (turn.background > 0 && (turn.state === "idle" || turn.state === "listening")) {
    label += " · " + window.t("app.orb_background", { n: turn.background });
  }
  // Linh vật tách "đang chờ nghe" với "ĐÃ BẮT ĐƯỢC giọng" (user_speaking): orb dùng chung một
  // lớp cho cả hai, nên trước 0.64.39 nói xong một câu mà pet không tỏ ra là đã nghe thấy gì.
  setOrbState(cls, label, cls === "listening" && turn.state === "user_speaking" ? "hearing" : cls);
  if (typeof capNhatThanhGoi === "function") capNhatThanhGoi();
}
// Báo linh vật những việc không phải trạng thái orb (xem JavisPet.react trong pet.js).
function petReact(ten) { try { if (window.JavisPet && window.JavisPet.react) window.JavisPet.react(ten); } catch (e) {} }

function runActions(acts) {
  (acts || []).forEach((a) => {
    switch (a.type) {
      case "state": capNhatOrb(); break;
      case "arm_endpoint": break;                    // voice.js tự đặt đồng hồ qua endpointDelay()
      case "commit": _ngatLoiTai = a.interruptedAt || _ngatLoiTai; break;   // sendMessage đọc rồi xoá
      case "hold":
        clearTimeout(_waitTimer);
        _waitTimer = setTimeout(() => runActions(turn.waitTimeout()), turn.opts.waitTimeoutMs);
        break;
      case "stop_tts": {
        if (a.interrupted) { clearTimeout(_bargeTimer); _bargeTimer = null; ketThucTheoLoi(true); }   // V3: đóng băng chỗ đã nói
        voice.stopSpeaking();
        // 0.65.28: lượt vẫn chạy tiếp tới hết (không dừng), nhưng phần còn lại không đọc nữa, chỉ
        // hiện chữ. Không thì Javis nói đè lên câu người dùng vừa chen vào.
        const _tLuot = savedSessionId ? turns[savedSessionId] : null;
        if (_tLuot && _tLuot.running) { _tLuot.imLoa = true; cum.reset(); }
        break;
      }
      case "pause_tts":
        voice.pauseSpeaking();
        clearTimeout(_bargeTimer);
        _bargeTimer = setTimeout(() => { _bargeTimer = null; runActions(turn.bargeTimeout()); }, turn.opts.falseInterruptMs);
        break;
      case "resume_tts": voice.resumeSpeaking(); break;
      case "listen": voice.startListening(true, true); break;       // giữ tiếng đang tạm dừng
      case "abort_listen": voice._muteRecognition(); break;         // đóng recognition, mic mở lại sau khi đọc xong
      case "stop_turn": stopCurrent(); break;
      case "flush_deferred": (a.texts || []).forEach(t => { if (voice.ttsEnabled) voice.enqueueSpeak(t, { uncounted: true }); }); break;
      case "speak_filler": noiTienDo(); break;                    // V3: "để mình xem nhé" khi việc lâu
      default: break;
    }
  });
}

// Chữ nghe xong -> đạo diễn quyết: gửi (trả lại chữ), chờ, hay dừng (trả "").
function veTinTuGiong(text) {
  const acts = turn.endpoint(text || "");
  runActions(acts);
  const c = acts.find(a => a.type === "commit");
  if (c) _tuGiong = true;   // sendMessage kế tiếp là tin từ mic
  return c ? c.text : "";
}
let _tuGiong = false;

// ============================================
// Voice V2 - cài đặt giọng nói (chế độ, nghe bằng Groq) và bậc Live
// ============================================
let voiceMode = "standard";   // standard | fast | live (đọc từ /voice/call, xem napCaiDatGiong)
// Rào im lâu chỉ bật ở đường Live (0.65.22, bỏ công tắc Tập trung): im 30 giây thì ngắt nhà cung cấp
// cho đỡ tốn hạn mức, câu nói thật đầu tiên là nối lại. Đường Cơ bản không có gì để ngắt nên nghe
// suốt cuộc gọi. Mọi chỗ đổi voiceMode đi qua hàm này để hai thứ không lệch nhau.
attention.enabled = false;
function datCheDoGiong(mode) {
  voiceMode = mode;
  attention.enabled = mode === "live";
}

// ============================================
// Gọi điện (0.65.18, docs/dev/2026-10-voice-call-spec.md mục 4): bấm mic là GỌI Javis. Thanh gọi
// (call-bar.js) trên khung chat cho biết cuộc gọi đang ở đâu, có nút tắt mic và cúp máy. Trạng
// thái lấy từ đúng nguồn thật của orb (đạo diễn lượt nói, rào chú ý, phiên Live).
// ============================================
// `var`, không `let/const`: capNhatOrb có thể chạy trước dòng này (vùng chết tạm thời ném lỗi).
var _callInfo = { engine: "basic", voice_mode: "standard", basic_mode: "standard", live_provider: "" };
// While ChatGPT Live rests (detail "quota" / "refused"), a page that stays open asks again until the server takes it
// back, so the mic opens Live without a reload. Never during a call or a dictation.
var CALL_RECHECK_MS = 5 * 60 * 1000, _callRecheckTimer = null;
function askCallPathLater() {
  clearTimeout(_callRecheckTimer); _callRecheckTimer = setTimeout(recheckCallPath, CALL_RECHECK_MS);
}
function rememberCallPath(call) {
  _callInfo = call;
  if ((call.detail === "quota" || call.detail === "refused") && call.reason !== "chosen") askCallPathLater();
  else clearTimeout(_callRecheckTimer);
}
async function recheckCallPath() {
  const busy = () => handsFree || voice.isListening || voice.isTranscribing;
  let call = null;
  if (!busy()) try { call = await fetch("/voice/call", { cache: "no-store" }).then(r => r.json()); } catch (e) {}
  if (!call || !call.voice_mode || busy()) return askCallPathLater();
  rememberCallPath(call);
  datCheDoGiong(call.voice_mode);
}
var _callMuted = false;
// 0.347.0: the conversation a call belongs to. Opening another conversation (Partners page, history, the bell) no
// longer hangs up (owner, 27/10/2026: the mascot already has a hang-up button), so a ChatGPT Live call stays with
// the conversation it started in: reconnects reuse it, and its bubbles are drawn only while that one is on screen
// (the server stores every turn in it either way). Cleared on hang-up.
var _callSid = null;
function cuocGoiTrenManHinh() { return !_callSid || _callSid === savedSessionId; }
// Leaving a conversation during a call: drop what was still heading to it (half-heard words, a queued barge-in, a
// reconnect resend) without ending the call. The same lines tatRanhTay runs before it hangs up.
function boViecPhienCu() {
  _sendEpoch++;
  clearTimeout(_tinChoTimer); _tinChoTimer = null; _tinChoLuot = null;
  _cauChoLuot = []; _cauChoOpts = null;
  clearTimeout(_tinDutMangTimer); _tinDutMangTimer = null; _tinDutMang = [];
  if (voiceMode !== "live") voice.cancelListening();   // the hands-free loop opens the mic again
}
var callBar = window.JavisCallBar ? window.JavisCallBar.create({
  el: document.getElementById("callBar"),
  t: (k, p) => window.t(k, p),
  onMute: (want) => datTatMic(want),
  onHangup: () => cupMay(),
}) : null;
const _TEN_LIVE_API = { gemini: "Gemini", openai: "OpenAI", "gpt-live": "GPT-Live" };
function tenDuongGoi() {
  if (voiceMode !== "live") return window.t("call.engine_basic");
  if (_callInfo.engine === "chatgpt") return "ChatGPT Live";
  return window.t("call.engine_api", { provider: _TEN_LIVE_API[_callInfo.live_provider] || "API" });
}
function capNhatThanhGoi() {
  if (!callBar || !handsFree) return;
  const live = window.JavisVoiceLive;
  let st = "listening", info = "";
  if (_liveSom) st = "reconnecting";   // đang nghe nốt câu đánh thức, đường gọi đang nối sẵn (0.65.24)
  else if (_liveWaitingWake || attention.waiting()) st = "waiting_wake";
  else if (turn.state === "reconnecting") st = "reconnecting";
  else if (voiceMode === "live" && !(live && live.isOn())) st = "connecting";
  else if (turn.state === "speaking" || (voiceMode === "live" && live && live.isSpeaking())) st = "speaking";
  else if (turn.state === "processing" || _liveToolCount > 0) {
    st = "working";
    // ask_javis là "giao bộ não chính", không phải tên công cụ người dùng hiểu: để "Đang làm việc".
    if (turn.tool && turn.tool !== "ask_javis") info = compactToolLabel(turn.tool).label;
  }
  callBar.setState(st, info);
}
// Tắt mic giữa cuộc gọi: Javis vẫn nói được, chỉ không nghe. Live tắt track; đường Cơ bản dừng
// nghe và vòng giữ mic (bên dưới) không mở lại cho tới khi bật lại.
function datTatMic(muted) {
  _callMuted = !!muted;
  // Cờ nằm trên voice (voice.muted): startListening tự từ chối, nên vòng giữ mic không cần biết.
  voice.muted = _callMuted && voiceMode !== "live";
  if (voiceMode === "live") { try { window.JavisVoiceLive.setMuted(_callMuted); } catch (e) {} }
  else if (_callMuted) voice.cancelListening();
  if (callBar) callBar.setMuted(_callMuted);
}
function cupMay() {
  tatRanhTay();
  try { if (window.JavisTts) window.JavisTts.set(false); } catch (e) {}
}
// Live (ChatGPT Live hay Live API) mở không được trước khi sẵn sàng: cuộc gọi chuyển sang đường
// Cơ bản thay vì cúp, báo một dòng (spec mục 4). Lần gọi sau vẫn thử đường chính trước.
function chuyenSangCoBan(cauDangNoi = "", ghiChu = "call.fallback") {
  if (!voice.isSupported()) { tatRanhTay(); return false; }
  datCheDoGiong(_callInfo.basic_mode || "standard");
  ghiChuThoang(window.t(ghiChu));
  if (callBar) callBar.setEngine(window.t("call.engine_basic"));
  voice.handsFree = true;
  adaptive.start();
  // The sentence that was heading to Live is not lost: it goes to the main model as a normal turn.
  if (cauDangNoi) sendMessage(cauDangNoi);
  else voice.startListening();
  return true;
}
// ChatGPT Live hết lượt giữa chừng (chủ báo 06/11/2026): máy chủ đã cho tài khoản đó nghỉ tới giờ mở lại, nên hỏi
// lại đường gọi và mở NGAY đường kế tiếp: tài khoản ChatGPT thứ hai, Live qua API key, hay đường Cơ bản (trả lời bằng
// model chính). Trước đây cuộc gọi cứ nối lại đúng ChatGPT Live đã cạn và báo lỗi mãi. Giới hạn số lần đổi trong một
// cuộc gọi để hai đường cùng hỏng không đẩy qua đẩy lại vô tận.
const DOI_DUONG_MAX = 3;
let _lanDoiDuong = 0;
async function doiDuongGoi(cauDangNoi) {
  if (!handsFree) return false;
  _lanDoiDuong++;
  let call = null;
  try { call = await fetch("/voice/call", { cache: "no-store" }).then(r => r.json()); } catch (e) { call = null; }
  if (!handsFree) return false;
  if (call && call.voice_mode) rememberCallPath(call);
  if (_lanDoiDuong <= DOI_DUONG_MAX && call && call.voice_mode === "live") {
    _liveWaitingWake = false;
    if (callBar) callBar.setEngine(tenDuongGoi());
    return batLive(cauDangNoi || "");
  }
  tatLive();
  return chuyenSangCoBan(cauDangNoi || "", call && call.detail === "quota" ? "call.quota_basic" : "call.fallback");
}
async function napCaiDatGiong() {
  try {
    // Tai nghe lại (0.65.15): máy chủ chọn tai (voice_ear.select_ear) từ cài đặt, key và bộ
    // não chính, nên trình duyệt không tự đoán từ stt_provider nữa. /voice/ear lỗi thì coi
    // như không có tai: câu gửi đi là chữ của trình duyệt như trước.
    // Đường gọi (0.65.18): máy chủ chọn ChatGPT Live / Live API / Cơ bản (voice_call.py), nên
    // chế độ của nút mic không còn đọc thẳng từ voice.mode nữa. /voice/call lỗi thì giữ khoá cũ.
    const [s, ear, call] = await Promise.all([
      fetch("/settings").then(r => r.json()),
      fetch("/voice/ear").then(r => r.json()).catch(() => ({})),
      fetch("/voice/call").then(r => r.json()).catch(() => null),
    ]);
    const v = (s && s.voice) || {};
    // 0.298.0: the Edge voice saved on the server wins over the one this browser remembered. It used to live
    // only in localStorage, so a voice picked on the laptop never reached the phone, which kept speaking with
    // its old voice however many times the owner saved (report 23/10/2026).
    const vs = document.getElementById("voiceSel");
    if (vs && v.edge_voice && v.edge_voice !== vs.value
        && Array.from(vs.options).some(o => o.value === v.edge_voice)) {
      vs.value = v.edge_voice;
      vs.dispatchEvent(new Event("change"));
    }
    const upload = !!(ear && ear.kind === "upload");
    if (call && call.voice_mode) rememberCallPath(call);
    const mode = (call && call.voice_mode) || v.mode || "standard";
    if (voiceMode !== mode || voice.sttUpload !== upload) tatRanhTay();
    datCheDoGiong(mode);
    voice.sttUpload = upload;
  } catch (e) {}
}
// 2026-11-08: a call or dictation in a partner's chat is heard by the ear of that partner's own model.
voice.sttSession = () => savedSessionId || "";
napCaiDatGiong();
window.JavisVoiceMode = { refresh: napCaiDatGiong, get: () => voiceMode, voice };

// Bậc Live: mic bấm là mở phiên nghe nói thẳng thay cho Web Speech. Bản ghi chữ hai chiều
// vào khung chat như tin thường; orb theo cùng đạo diễn (nói / nghe / gọi tool).
let _liveUserBubble = null, _liveJavisText = "", _liveJavisBubble = null, _liveCtxTimer = null;
let _liveStartSeq = 0;
let _liveWaitingWake = false, _liveBusyUntil = 0;
// Nối lại NHANH (0.65.24, chủ dự án duyệt 02/10). Đo trên server thử: từ lúc người dùng ngừng nói tới
// lúc nghe Javis mất ~5 giây, trong đó ~2,6 giây là mở mic, nối máy chủ, OpenAI dựng phiên và nối
// đường âm thanh. Nên nghe được mấy chữ đầu là bắt tay NGAY (noiSom), song song với lúc người dùng
// còn đang nói; câu chốt xong chỉ còn gắn mic và gửi câu (noiTiepPhienSom). Bắt tay lúc đó CHƯA giữ
// mic (deferMic) vì bộ nghe của trình duyệt còn đang nghe nốt câu và điện thoại chỉ cho một bên giữ mic.
let _liveSom = null;
const NOI_SOM_HUY_MS = 12000;   // nối sớm mà mãi không có câu chốt (tiếng động) thì đóng, đỡ tốn hạn mức
// Cuộc gọi này đã nối Live ít nhất một lần (0.65.25). Từ đó trở đi, nối lại hỏng KHÔNG chuyển sang đường
// Cơ bản: chủ dự án muốn ChatGPT Live lo trọn cuộc gọi, còn đường Cơ bản đọc bằng giọng Edge khác hẳn
// nên nghe như Javis "tự đổi giọng nữ sang giọng nam" giữa chừng (chủ báo 02/10).
let _cuocGoiDaNoi = false;
let _liveToolCount = 0;
// Only one capture is alive: Live is closed before this free browser listener starts.
// Lúc Live đã ngắt vì im lâu, CÂU NÓI THẬT đầu tiên là nối lại (0.65.22, attention.wakes): không
// bắt buộc gọi "Javis" nữa, vì trình duyệt hay chép tên thành "David" và cuộc gọi không nối lại được.
// Câu đó đi làm lời đầu của phiên mới (batLive) nên không mất chữ.
const liveWake = new JavisVoice({
  lang: "vi-VN",
  inputOnly: true,
  endpointDelay: text => doTreChotCauCho(text),
  onInterim: text => {
    if (!_liveWaitingWake || !handsFree) return;
    nhapGiong(text);
    if (voiceMode === "live" && attention.wakes(text)) noiSom();
  },
  onTranscript: text => {
    const ok = _liveWaitingWake && handsFree && voiceMode === "live" && attention.wakes(text);
    try { console.debug("[javis] heard while waiting:", JSON.stringify(text), ok ? "-> resume" : "-> ignore"); } catch (e) {}
    nhapGiong("");
    if (ok) resumeVoiceFocus(text);
    else huyNoiSom();
  },
  onError: () => updateVoiceFocus(),
});

// Lúc chờ, câu trọn ý chốt sau 0,7 giây im thay vì 1,2 giây (0.65.24): đường gọi đã nối sẵn nên phần
// nói thêm sau đó vẫn tới model qua mic. Câu dở dang (kết bằng "và", dấu phẩy...) giữ độ chờ dài của
// đạo diễn, không cắt ngang người đang nói.
const CHOT_CAU_CHO_MS = 700;
function doTreChotCauCho(text) {
  const d = turn.delayFor(text);
  return d > turn.opts.minDelay ? d : Math.min(d, CHOT_CAU_CHO_MS);
}
// Nối lại hỏng GIỮA cuộc gọi: thử lại một lần với đúng câu vừa nói (câu không mất); vẫn hỏng thì báo
// một dòng và quay về chờ, nói lại là thử tiếp. Lý do hỏng đã hiện ở dòng lỗi của onError.
const NOI_LAI_THU_LAI_MS = 800;
function noiLaiHong(text, lanThu) {
  if (!handsFree) return false;
  if (lanThu < 1) {
    setTimeout(() => {
      if (handsFree && voiceMode === "live" && !_liveWaitingWake && !_liveSom) batLive(text, { lanThu: lanThu + 1 });
    }, NOI_LAI_THU_LAI_MS);
    return false;
  }
  ghiChuThoang(window.t("call.reconnect_failed"));
  _liveWaitingWake = true;   // bộ nghe chờ câu sau (tickVoiceFocus mở lại nó)
  capNhatThanhGoi();
  return false;
}
function noiSom() {
  if (_liveSom || !_liveWaitingWake || !handsFree || voiceMode !== "live" || !window.JavisVoiceLive) return;
  batLive("", { som: true });
}
function huyNoiSom() {
  const phien = _liveSom;
  if (!phien) return;
  _liveSom = null;
  clearTimeout(phien.henHuy);
  if (_liveWaitingWake) tatLive();   // vẫn đang chờ: đóng đường nối sớm, bộ nghe chờ câu sau
  capNhatThanhGoi();
}
// Câu đánh thức chốt xong mà đường gọi đã nối sớm: nhả mic của bộ nghe, gắn mic vào phiên, gửi câu.
async function noiTiepPhienSom(phien, wakeText) {
  _liveSom = null;
  clearTimeout(phien.henHuy);
  const released = await liveWake.waitForCaptureEnd();
  if (phien.ticket !== _liveStartSeq || !handsFree) return false;
  if (!released) { tatRanhTay(); appendJavisError(window.t("app.voice_focus_mic_busy")); return false; }
  phien.pendingWake = wakeText;
  const ok = await phien.promise;   // bắt tay còn dở thì chờ nốt
  if (phien.ticket !== _liveStartSeq) return false;
  if (!ok) {
    if (handsFree) return _cuocGoiDaNoi ? noiLaiHong(wakeText, 0) : chuyenSangCoBan();
    return false;
  }
  if (!(await window.JavisVoiceLive.attachMic())) return false;   // lỗi mic: attachMic tự báo và đóng
  phien.guiCauDanhThuc();
  return true;
}

// Dự phòng khi máy không có bộ nhận giọng của trình duyệt (hay nó bị chặn): đo âm lượng mic, có
// người nói là nối lại. Câu đầu mất chữ (không có gì chép lại), nhưng cuộc gọi không kẹt ở "Đang chờ".
let _levelWake = null, _levelWakeLoi = false;
async function batNgheAmLuong() {
  if (_levelWake || _levelWakeLoi) return;
  let dung = false;
  _levelWake = { stop: () => { dung = true; } };   // giữ chỗ: vòng 500 ms không mở lần hai
  try {
    const micOptions = { echoCancellation: true, noiseSuppression: true };   // the mic picked in Settings > Voice
    const stream = await (window.JavisAudioDevices ? window.JavisAudioDevices.getMic(micOptions)
      : navigator.mediaDevices.getUserMedia({ audio: micOptions }));
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const an = ctx.createAnalyser();
    an.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(an);
    const buf = new Float32Array(an.fftSize), det = new window.JavisVoiceAttention.SpeechLevel();
    const thoiNghe = () => { clearInterval(timer); stream.getTracks().forEach(t => t.stop()); try { ctx.close(); } catch (e) {} };
    const timer = setInterval(() => {
      an.getFloatTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      if (det.feed(Math.sqrt(sum / buf.length))) {
        try { console.debug("[javis] heard while waiting: speech detected (volume meter) -> resume"); } catch (e) {}
        tatNgheAmLuong();
        resumeVoiceFocus("");
      }
    }, 100);
    if (dung) { thoiNghe(); return; }
    _levelWake = { stop: thoiNghe };
  } catch (e) {
    _levelWake = null; _levelWakeLoi = true;   // không mở được mic: còn nút "Bấm để tiếp tục"
    updateVoiceFocus();
  }
}
function tatNgheAmLuong() {
  const w = _levelWake;
  _levelWake = null; _levelWakeLoi = false;
  if (w) { try { w.stop(); } catch (e) {} }
}

function updateVoiceFocus() {
  const button = document.getElementById("voiceFocusResume");
  if (!button) return;
  button.hidden = !handsFree || !attention.waiting();
  const wakeAvailable = voiceMode !== "live" || (liveWake.isSupported() && !liveWake.micHong()) || !_levelWakeLoi;
  button.textContent = window.t(wakeAvailable ? "app.voice_focus_waiting" : "app.voice_focus_click");
  voiceBtn.classList.toggle("focus-waiting", !button.hidden);
}

function resumeVoiceFocus(text = "") {
  if (!handsFree) return;
  // A click must not commit the ambient utterance already buffered while waiting.
  if (adaptive.blocked()) { adaptive.resume(); return; }
  if (voiceMode !== "live") voice.cancelListening();
  attention.start();
  if (_liveWaitingWake) {
    _liveWaitingWake = false;
    tatNgheAmLuong();
    liveWake.cancelListening();
    batLive(text);
  } else if (voiceMode !== "live") {
    voice.startListening();
  }
  updateVoiceFocus(); capNhatOrb();
}

function tickVoiceFocus() {
  if (!handsFree) return;
  // Only foreground replies prolong an already-open conversation. A background notification
  // cannot reopen it; stale processing is bounded for Live providers without turn_done.
  const busy = voiceMode === "live"
    ? !_liveWaitingWake && (Date.now() < _liveBusyUntil || _liveToolCount > 0 || (window.JavisVoiceLive && window.JavisVoiceLive.isSpeaking()))
    : isProcessing || voice.isSpeaking() || voice.isTranscribing;
  if (busy) attention.keepActive();
  if (attention.waiting() && voiceMode === "live" && !_liveWaitingWake) {
    _liveWaitingWake = true;
    tatLive(); // close the provider BEFORE listening for a wake word
    liveWake.setRecognitionLang(voice.lang);
  }
  if (_liveWaitingWake) {
    const nghe = liveWake.isSupported() && !liveWake.micHong();
    if (nghe && !liveWake.isListening && !liveWake.isTranscribing) liveWake.startListening(true);
    else if (!nghe) batNgheAmLuong();
  }
  updateVoiceFocus(); capNhatOrb();
}
// Ngữ cảnh giao diện vào phiên Live (GPT-Live gọi là "share UI context"): cùng khối V1 gửi cho
// bộ não chính, đẩy khi ĐỔI (sendContext tự lọc trùng), dò 1,5 s một lần trong lúc mic mở.
function guiNguCanhLive() {
  try {
    if (!window.JavisVoiceLive || !window.JavisVoiceLive.isOn()) return;
    const ctx = window.JavisUiContext ? window.JavisUiContext.build({ page: nguCanhTrang(), selection: nguCanhChon() }) : "";
    window.JavisVoiceLive.sendContext(ctx);
  } catch (e) {}
}
async function batLive(wakeText = "", { som = false, lanThu = 0 } = {}) {
  if (!window.JavisVoiceLive) { alert(window.t("app.live_missing")); return false; }
  if (!som && _liveSom) return noiTiepPhienSom(_liveSom, wakeText);
  const ticket = ++_liveStartSeq;
  // Web Speech abort is asynchronous. On phones, wait until it actually releases capture.
  // Nối sớm thì KHÔNG chờ: bộ nghe còn đang nghe nốt câu, phiên chưa giữ mic (deferMic).
  if (!som) {
    const released = await liveWake.waitForCaptureEnd();
    if (ticket !== _liveStartSeq || !handsFree) return false;
    if (!released) { tatRanhTay(); appendJavisError(window.t("app.voice_focus_mic_busy")); return false; }
  }
  const phien = { ticket, pendingWake: wakeText, readySeen: false, promise: null, henHuy: 0, doiDuong: false };
  let readySeen = false;
  // Câu đánh thức đi làm lời đầu, chỉ khi phiên đã sẵn sàng; nối sớm thì câu tới sau ready.
  phien.guiCauDanhThuc = () => {
    if (!phien.pendingWake || !phien.readySeen || ticket !== _liveStartSeq) return;
    const text = phien.pendingWake; phien.pendingWake = ""; // some providers emit ready twice
    window.JavisVoiceLive.sendText(text);
    if (cuocGoiTrenManHinh()) { appendUserMessage(text, []); recordTurn("user", text, []); }
    _liveBusyUntil = Date.now() + 120000;
  };
  if (som) {
    _liveSom = phien;
    phien.henHuy = setTimeout(() => { if (_liveSom === phien) huyNoiSom(); }, NOI_SOM_HUY_MS);
    capNhatThanhGoi();
  }
  _liveToolCount = 0;
  _liveBusyUntil = Date.now() + 120000; // bounded setup, cleared by the first ready
  _liveJavisText = ""; _liveJavisBubble = null;
  const startP = window.JavisVoiceLive.start({
    deferMic: som,
    sessionId: () => _callSid || savedSessionId,
    brain: () => currentBrainPath(),
    language: () => voice.langAuto ? "auto" : voice.lang,
    onStarted: () => {
      voiceBtn.classList.add("recording"); runActions(turn.micOn());
      clearInterval(_liveCtxTimer); _liveCtxTimer = setInterval(guiNguCanhLive, 1500); guiNguCanhLive();
    },
    onStopped: () => {
      clearInterval(_liveCtxTimer); _liveCtxTimer = null; nhapGiong("");
      if (_liveJavisText.trim() && cuocGoiTrenManHinh()) recordTurn("javis", _liveJavisText.trim(), null, null);
      if (_theoLoi && _theoLoi.live) ketThucTheoLoi(true);
      _liveJavisText = ""; _liveJavisBubble = null;
      voiceBtn.classList.remove("recording"); runActions(turn.micOff());
    },
    onReady: (d) => {
      if (ticket !== _liveStartSeq || !handsFree) return;
      if (!readySeen) { readySeen = phien.readySeen = true; _cuocGoiDaNoi = true; _lanDoiDuong = 0; _liveBusyUntil = 0; attention.keepActive(); }
      if (d && d.session_id && !savedSessionId) { savedSessionId = d.session_id; persistSession(); }
      if (d && d.session_id && !_callSid) _callSid = d.session_id;
      // Nối sớm: mic chưa gắn thì câu đánh thức chờ noiTiepPhienSom gửi sau khi gắn mic.
      if (_liveSom !== phien) phien.guiCauDanhThuc();
    },
    onSpeakStart: () => runActions(turn.ttsStart()),
    onSpeakEnd: () => { _liveBusyUntil = 0; attention.keepActive(); runActions(turn.ttsEnd()); },
    onInterrupted: () => { ketThucTheoLoi(true); attention.keepActive(); _liveBusyUntil = Date.now() + 120000; _liveJavisText = ""; _liveJavisBubble = null; },
    // Kết quả ĐẦY ĐỦ của bộ não chính (bảng, link, file) thành bong bóng riêng: model nói chuyện
    // chỉ đọc phần tóm tắt, không có bong bóng này thì số liệu chi tiết mất hút (0.65.17).
    onToolResult: (name, text) => {
      if (!String(text || "").trim() || !cuocGoiTrenManHinh()) return;
      appendJavisMessage(text, Date.now(), currentBrainPath());
      recordTurn("javis", text, null, null);
    },
    onTool: (name, status) => {
      // A running tool is real work, not idle: only done/connection close/user stop may
      // release it. An arbitrary idle timeout must not cancel a legitimate long task.
      if (status === "running") _liveToolCount++;
      else { _liveToolCount = Math.max(0, _liveToolCount - 1); attention.keepActive(); }
      if (status === "running") runActions(turn.toolCall(name)); else runActions(turn.turnDone());
    },
    onTranscript: (role, text, final) => {
      const trenManHinh = cuocGoiTrenManHinh();
      if (role === "user") {
        if (text.trim()) { attention.keepActive(); _liveBusyUntil = Date.now() + 120000; }
        if (!trenManHinh) return;
        if (final && text.trim()) { nhapGiong(""); appendUserMessage(text.trim(), []); recordTurn("user", text.trim(), []); }
        else nhapGiong(text);
        return;
      }
      _liveJavisText += text;
      if (!trenManHinh) return;
      if (!_liveJavisBubble) _liveJavisBubble = createStreamingBubble();
      _liveJavisBubble.dataset.md = _liveJavisText;   // copy ra markdown gốc, kể cả hội thoại bằng giọng
      if (dangTheoLoi()) batTheoLoi(_liveJavisBubble, _liveJavisText, null, true);   // V3: chữ theo tiếng
      else { _liveJavisBubble.querySelector(".bubble").innerHTML = markdownToHtml(_liveJavisText, undefined, _liveJavisBubble.dataset.anhV); scrollBottom(); }
    },
    onTurnDone: () => {
      _liveBusyUntil = 0; attention.keepActive();
      if (_liveJavisText.trim() && cuocGoiTrenManHinh()) recordTurn("javis", _liveJavisText.trim(), null, null);
      if (_theoLoi && _theoLoi.live && _theoLoi.el === _liveJavisBubble) _theoLoi.chuaXong = false;   // vẽ đủ khi loa im
      _liveJavisText = ""; _liveJavisBubble = null;
      runActions(turn.turnDone());
    },
    onError: (msg, code) => {
      _liveBusyUntil = 0;
      if (code === "quota" || code === "use_basic" || code === "refused") {
        // Not a fault to retry: the path is out (plan out of quota, or OpenAI refused the call). One quiet line, then
        // the next path.
        phien.doiDuong = true;
        if (_liveSom !== phien) ghiChuThoang(String(msg || ""));
        runActions(turn.turnDone());
        // Mid-call (the line was up): the provider may keep the dead session open, so close it and move on now.
        // Before the line is up, the failed handshake below takes the same turn.
        if (readySeen && ticket === _liveStartSeq && handsFree) { tatLive(); doiDuongGoi(""); }
        return;
      }
      if (_liveSom === phien) return;   // nối sớm hỏng: im lặng, câu chốt sẽ mở lại từ đầu
      appendJavisError(String(msg || "").startsWith("mic:") ? window.t("app.mic_denied") : (window.t("app.live_error") + " " + msg));
      runActions(turn.turnDone());
    },
    // Đóng TRƯỚC khi sẵn sàng là mở không được: để nhánh dưới chuyển sang đường Cơ bản.
    onClosed: () => {
      if (_liveSom === phien) { _liveSom = null; clearTimeout(phien.henHuy); capNhatThanhGoi(); return; }
      if (!readySeen || ticket !== _liveStartSeq) return;
      if (phien.doiDuong && handsFree) { doiDuongGoi(""); return; }   // ran out mid-call: next path at once
      // 0.347.0: a Live connection that drops in the middle of a call (network, the provider, the browser) used to
      // hang the whole call up. Now the call waits, like after a silence: speaking reopens Live. Only the Hang up
      // button, the mascot or Esc end the call (owner, 27/10/2026).
      if (!handsFree) return;
      ghiChuThoang(window.t("call.dropped"));
      _liveWaitingWake = true;   // tickVoiceFocus opens the wake listener
      capNhatThanhGoi(); updateVoiceFocus();
    },
  });
  phien.promise = startP;
  const ok = await startP;
  if (ticket !== _liveStartSeq) return false;
  if (som) {
    // Nối sớm hỏng thì bỏ, vẫn chờ: câu chốt sẽ mở phiên mới (batLive thường).
    if (!ok && _liveSom === phien) { _liveSom = null; clearTimeout(phien.henHuy); capNhatThanhGoi(); }
    return ok;
  }
  if (!ok && phien.doiDuong && handsFree) return doiDuongGoi(phien.pendingWake || wakeText);
  if (!ok) {
    // Mở không được TRƯỚC khi sẵn sàng. Đầu cuộc gọi: chuyển đường Cơ bản như cũ. Giữa cuộc gọi: giữ
    // ChatGPT Live, thử lại rồi chờ (noiLaiHong), không đổi giọng.
    if (handsFree && !readySeen) return _cuocGoiDaNoi ? noiLaiHong(wakeText, lanThu) : chuyenSangCoBan();
    tatRanhTay();
  }
  return ok;
}
function tatLive() { _liveStartSeq++; try { if (window.JavisVoiceLive) window.JavisVoiceLive.stop(); } catch (e) {} }

// Dải việc nền (background-strip.js) báo số việc đang chạy để orb ghi hậu tố thật.
window.JavisOrb = {
  setBackground: (n) => runActions(turn.setBackground(n)),
  setVoiceJobs: (n) => datSoViecGiong(n),
};

// ---- Voice V3: Javis TỰ HỎI THĂM khi việc nền chạy lâu ----
// Chủ dự án 15/09: giao việc xong thì im lặng hàng phút, "anh không rõ nó có chạy nền thật hay
// không"; anh ấy muốn nó nói kiểu "để em xem nhé", "chờ em tý", "em vẫn chưa xong". Người thật
// nhận việc lâu thì thỉnh thoảng ngẩng lên nói một câu, chứ không ngồi câm.
//
// Ba luật giữ cho nó không thành phiền:
//   - THƯA DẦN: 25 giây, rồi 60, rồi 120, rồi mỗi 180 giây. Nhắc dày là tra tấn.
//   - Chỉ nói khi RẢNH THẬT (đạo diễn cho phép: không ai đang nói, loa đang im). Chen một câu
//     hỏi thăm vào giữa lời người dùng là đúng cái tội mà ngắt lời sinh ra để chữa.
//   - Chỉ khi đang rảnh tay và loa đang bật. Gõ chữ thì màn hình đã có dải việc nền rồi.
// Số việc đến từ /background (sổ thật của server), không phải đếm mò ở trình duyệt.
let _soViecGiong = 0, _mocViecGiong = 0, _lanHoiTham = 0, _hoiThamTimer = null;
const NHIP_HOI_THAM = [25000, 60000, 120000];   // sau đó lặp lại 180 giây một lần
function datSoViecGiong(n) {
  const so = Math.max(0, parseInt(n, 10) || 0);
  if (so === _soViecGiong) return;
  const truoc = _soViecGiong;
  _soViecGiong = so;
  if (so > 0 && truoc === 0) { _mocViecGiong = Date.now(); _lanHoiTham = 0; }
  if (so === 0) { _mocViecGiong = 0; _lanHoiTham = 0; }
}
function nhipHoiTham() {
  return _lanHoiTham < NHIP_HOI_THAM.length ? NHIP_HOI_THAM[_lanHoiTham] : 180000;
}
function hoiThamViecNen() {
  if (!_soViecGiong || !_mocViecGiong) return;
  if (!handsFree || !voice.ttsEnabled) return;
  if (!turn.canSpeakNow()) return;              // đang nghe người dùng nói, hay loa đang bận
  if (Date.now() - _mocViecGiong < nhipHoiTham()) return;
  // Quá hai phút thì đổi giọng điệu: thừa nhận là lâu, đừng "sắp xong rồi" mãi.
  const key = (Date.now() - _mocViecGiong) > 120000 ? "app.voice_cho_viec_lau" : "app.voice_cho_viec";
  const opts = String(window.t(key) || "").split("|").map(s => s.trim()).filter(Boolean);
  if (!opts.length) return;
  _lanHoiTham++;
  _mocViecGiong = Date.now();
  // uncounted: câu hỏi thăm không thuộc câu trả lời nào, không tính vào chữ hiện theo lời đọc.
  voice.enqueueSpeak(opts[Math.floor(Math.random() * opts.length)], { uncounted: true });
}
_hoiThamTimer = setInterval(hoiThamViecNen, 2000);

// ============================================
// WebSocket
// ============================================
window.addEventListener("javis:i18n", () => {
  // A socket opened before the language change still has the previous cookie.
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ action: "ping", ui_lang: window.JavisI18n.lang() }));
  }
});

function connect() {
  // Chống nối trùng: connect() giờ được gọi từ HAI đường (chuỗi retry 3s của onclose, và
  // bộ hồi sức sau khi app màn hình chính bị iOS đóng băng nền). Hai đường cùng chạy mà
  // không có chốt này là hai socket song song, mọi tin nhắn về gấp đôi.
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  ws = new WebSocket(WS_URL);
  _wsLastFrameAt = Date.now(); _wsPingAt = 0;
  // 0.194.0: a handshake that hangs (server busy, a proxy holding the request) used to leave the page "reconnecting"
  // for minutes, since nothing retried a socket stuck in CONNECTING. Give it WS_MO_MS, then close it: onclose retries.
  const dangMo = ws;
  setTimeout(() => {
    if (dangMo === ws && dangMo.readyState === WebSocket.CONNECTING) { _ghiDut("connect_timeout", false, 0); try { dangMo.close(); } catch (e) {} }
  }, WS_MO_MS);
  ws.onopen = () => { _wsMoLuc = Date.now(); };
  // Mất socket là trạng thái THẬT người dùng cần thấy ("ĐANG KẾT NỐI LẠI"), không phải đoán.
  ws.onclose = (e) => {
    _ghiDut(e && e.code, !!(e && e.wasClean), _wsMoLuc);
    if (!_wsMoLuc) _checkLoginAfterRefusal();
    _wsMoLuc = 0;
    try { runActions(turn.wsDown()); } catch (e2) {}
    baoDutMang(true);
    setTimeout(connect, 3000);
  };
  ws.onmessage = (e) => {
    _wsLastFrameAt = Date.now(); _wsPingAt = 0;
    const data = JSON.parse(e.data);
    if (data.type !== "pong") handleMessage(data);
  };
}

// ---- Socket chết mà không đóng (0.85.11) ----
// Máy ngủ, đổi Wi-Fi, router rớt kết nối: trình duyệt vẫn giữ socket ở trạng thái OPEN và không
// bao giờ gọi onclose. Lượt chat vẫn chạy xong trên server, nhưng câu trả lời không tới được, nên
// chữ "Javis đang suy nghĩ..." đếm mãi, người dùng phải gửi lại câu lệnh (khách báo 08/10).
// Im quá WS_IM_MS thì hỏi server một tiếng; không ai đáp trong WS_PONG_MS là socket chết thật:
// bỏ nó, nối socket mới. Lời chào "hello" của socket mới đồng bộ lại lượt đang chạy và câu trả lời
// đã xong trong lúc đứt.
// 0.194.0: pong wait 10s -> 20s. A server busy for a few seconds answers late, and dropping a live socket then only
// adds a reconnect on top of the wait.
const WS_IM_MS = 30000, WS_PONG_MS = 20000, WS_MO_MS = 10000;
let _wsLastFrameAt = 0, _wsPingAt = 0;

// ---- Dấu vết đứt kết nối (0.197.1) ----
// Khách báo 17/10: Safari mất kết nối tới 10 phút trong khi Chrome mở cùng lúc vẫn chạy. Không có số liệu thì mỗi lần
// chỉ đoán được. Mỗi lần đứt ghi mã đóng (1006 = đứt không lời chào, "ping" = socket im không đáp, "connect_timeout"
// = bắt tay treo), socket đã sống bao lâu, mốc bắt đầu đứt; nối lại được thì gửi một lần về máy chủ (POST
// /diag/ws-drops, xem ở /health/loop). Chỉ giữ 10 lần gần nhất, gửi hỏng thì bỏ.
let _wsMoLuc = 0, _wsDut = [], _wsDutTu = 0;
function _ghiDut(code, clean, moLuc) {
  const now = Date.now();
  if (!_wsDutTu) _wsDutTu = now;
  _wsDut.push({ code: String(code == null ? "" : code), clean: !!clean, open_s: moLuc ? (now - moLuc) / 1000 : 0,
    at: now / 1000 });
  if (_wsDut.length > 10) _wsDut.shift();
}
// ---- A socket refused at the handshake: maybe the login, not the network (users, 07/11/2026) ----
// The server refuses /ws when the session cookie is no longer valid (it expired after 30 days, a password change or a
// reset signed every browser out). The browser only sees a socket that never opened, so the page said "Mất kết nối
// tới máy chủ" and retried every 3 seconds forever, every list read 0, and restarting the server changed nothing.
// Ask /auth/status (public, cheap) at most every 15 s; signed out means the sign-in screen, not "reconnecting".
let _loginCheckAt = 0;
// True once this page has seen a valid session. A browser that was never signed in (first visit, someone else's device)
// also gets its socket refused, and must see a plain sign-in screen, not "your sign-in has expired" (2026-11-14).
let _authedThisPage = false;
async function _checkLoginAfterRefusal() {
  if (Date.now() - _loginCheckAt < 15000) return;
  _loginCheckAt = Date.now();
  const s = await _fetchAuthStatus(1, 0);
  if (s && s.authed && window.JavisAccount?.check) window.JavisAccount.check(s);
  if (!(s && s.auth_required && !s.authed)) return;
  baoDutMang(false);
  await initAuthGate();
  const err = document.getElementById("authErr");
  if (_authedThisPage && err && authOverlay && authOverlay.classList.contains("open")) err.textContent = window.t("app.ws_login_lost");
}
// The same check when an HTTP call gets 401 while the socket is still open (fetch-gop.js raises the event): the
// session expired mid-use, so chat still answered but images and lists failed silently (2026-11-10).
window.addEventListener("javis:unauthorized", () => { _checkLoginAfterRefusal(); });
function _baoDutVeMayChu() {
  if (!_wsDut.length) return;
  const body = { ua: navigator.userAgent, down_s: _wsDutTu ? (Date.now() - _wsDutTu) / 1000 : 0, drops: _wsDut };
  _wsDut = []; _wsDutTu = 0;
  try {
    fetch("/diag/ws-drops", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .catch(() => {});
  } catch (e) {}
}
function _dropDeadSocket(why) {
  _ghiDut(why || "ping", false, _wsMoLuc);
  _wsMoLuc = 0;
  const cu = ws;
  ws = null;
  if (cu) {
    cu.onclose = null; cu.onmessage = null;
    try { cu.close(); } catch (e) {}
  }
  try { runActions(turn.wsDown()); } catch (e) {}
  baoDutMang(true);
  connect();
}
function _checkSocket() {
  if (!ws || ws.readyState !== WebSocket.OPEN || document.hidden) return;
  const now = Date.now();
  if (_wsPingAt) {
    if (now - _wsPingAt > WS_PONG_MS) _dropDeadSocket();
    return;
  }
  if (now - _wsLastFrameAt < WS_IM_MS) return;
  _pingNow();
}
// Ask the server "still there?" now; _checkSocket drops the socket when no pong comes within WS_PONG_MS.
function _pingNow() {
  if (!ws || ws.readyState !== WebSocket.OPEN || _wsPingAt) return;
  _wsPingAt = Date.now();
  try { ws.send(JSON.stringify({ action: "ping" })); } catch (e) { _dropDeadSocket(); }
}
setInterval(_checkSocket, 5000);

// ---- Hồi sức sau giấc ngủ nền (app "Thêm vào màn hình chính" trên iPhone) ----
// iOS đóng băng toàn bộ JS khi app xuống nền: socket chết, tin nhắn đến trong lúc ngủ
// không bao giờ tới luồng live. Tab Safari thường thì user vuốt F5 là xong; app standalone
// KHÔNG có nút reload nào cả - nên phải tự hồi sức: nối lại socket ngay (không đợi chuỗi
// retry 3s bắt kịp) và kéo lại hội thoại đang xem từ server để bù tin đã lỡ.
let _hiddenAt = 0;
let _daChao = false;   // đã nhận "hello" lần nào chưa: lần sau là socket nối lại
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { _hiddenAt = Date.now(); adaptive.save("hidden"); return; }
  _resumeSauNgu(false);
});
// bfcache trả trang về từ bộ nhớ (persisted): trạng thái là ảnh chụp cũ, luôn hồi sức.
window.addEventListener("pageshow", (e) => { if (e.persisted) _resumeSauNgu(true); });
function _resumeSauNgu(force) {
  // A message sent before the app went to the background is still unconfirmed: the socket died under it. Reconnect
  // now whatever the sleep length, `hello` sends it again.
  if (ws && ws.readyState === WebSocket.OPEN && _unackedOverdue()) { _hiddenAt = 0; _dropDeadSocket(); return; }
  // Ngủ dưới 20 giây (chuyển app qua lại) thì socket thường còn sống, đừng kéo lại hội
  // thoại một cách ồn ào - trừ khi bfcache (force) vì khi đó không biết đã ngủ bao lâu.
  if (!force && (!_hiddenAt || Date.now() - _hiddenAt < 20000)) return;
  _hiddenAt = 0;
  const socketConSong = !!(ws && ws.readyState === WebSocket.OPEN);
  try { connect(); } catch (e) {}   // đã có chốt chống trùng, gọi thừa vô hại
  // Socket còn sống thì tin đã đến khung hiện tại: giữ nguyên DOM, vị trí đọc và ô đang gõ.
  // Chỉ đồng bộ từ server khi socket đứt hoặc trang trở về từ bfcache.
  if (savedSessionId && (force || !socketConSong)) {
    try { openStoredSession(savedSessionId); } catch (e) {}
  } else if (savedSessionId && turns[savedSessionId] && turns[savedSessionId].running) {
    // Customer report, 17/11/2026: asked on the phone, locked the screen, came back and the answer never showed, with
    // no reload button in the home-screen app. This page still believed the turn was running, so the last-message
    // check below stood aside, and a frozen socket only got dropped after the pong wait (up to 20 s more). The turn
    // may well have ended while the phone slept and its `turn_done` was lost with the socket: reconnect now, and
    // `hello` brings the turns really running plus the answers finished meanwhile.
    _dropDeadSocket("resume");
  } else if (savedSessionId) {
    // Socket "còn sống" trên giấy: iOS hay trả về một socket readyState OPEN mà thực ra đã
    // chết trong lúc app ngủ, tin tới lúc đó rơi mất. Chủ repo báo 27/09: hỏi lúc 14:53 mà
    // khung chat không có câu trả lời nào, phải hỏi lại. Hỏi server tin CUỐI một cái (rẻ),
    // lệch với khung đang hiện thì mới tải lại, không thì để yên.
    _dongBoNeuLech();
    // 0.388.0: such a socket was only noticed after WS_IM_MS of silence plus the pong wait, up to 50 s of a chat
    // that looked stopped while its turn ran on the server. Ask the server right away instead.
    _pingNow();
  }
}

// So tin cuối trên server với tin cuối đang hiện; lệch thì tải lại hội thoại từ server.
// Bỏ khối ẩn <!-- ... --> và khoảng trắng trước khi so, vì bản live và bản lưu có thể khác ở
// đúng mấy chỗ đó.
function _chuanTinSo(s) {
  return String(s || "").replace(/<!--[\s\S]*?-->/g, "").replace(/\s+/g, " ").trim().slice(0, 80);
}
async function _dongBoNeuLech(isRetry) {
  const sid = savedSessionId;
  if (!sid || (turns[sid] && turns[sid].running)) return;
  // A chat being opened meanwhile (the Partners page reopening its chat after a reload) wins: never redraw over it.
  const seq = sessionOpenSeq;
  try {
    const s = await (await fetch(`${(typeof window !== "undefined" && window.JavisAccount && window.JavisAccount.member() ? "/me" : "")}/sessions/${encodeURIComponent(sid)}?limit=1`)).json();
    if (sid === savedSessionId && seq === sessionOpenSeq && s && s.code === "other_account") { _leaveOthersChat(sid, s.account); return; }
    if (sid !== savedSessionId || seq !== sessionOpenSeq || !s || s.error || (turns[sid] && turns[sid].running)) return;
    const m = (s.messages || []).slice(-1)[0];
    if (!m) return;
    const c = convo.length ? convo[convo.length - 1] : null;
    const cungVai = !!c && ((m.role === "assistant") === (c.role === "javis"));
    const chuSv = m.role === "user" ? chuNguoiGo(m.content || "") : (m.content || "");
    if (!cungVai || _chuanTinSo(chuSv) !== _chuanTinSo(c.text)) openStoredSession(sid);
    else _hideOpenNotice();   // what is on screen is current after all
  } catch (e) {
    // A phone just back from sleep often has no network for a second or two: ask once more instead of giving up.
    if (!isRetry) setTimeout(() => _dongBoNeuLech(true), 2000);
    // Customer report, 2026-11-20: giving up used to be silent, so the copy this browser kept looked current.
    else if (sid === savedSessionId && seq === sessionOpenSeq && convo.length) _showOpenNotice(sid, "stale");
  }
}

function handleMessage(data) {
  if (data.key_box) window.JavisNapCham.goi("keybox", () => window.JavisKeyBox?.sync(data));
  // Server chào khi kết nối: đồng bộ các job vẫn đang chạy. Job thuộc server,
  // không thuộc WebSocket nên đóng/F5 tab rồi mở lại vẫn xem và Stop được.
  if (data.type === "hello") {
    if (window.JavisChatCache?.strange?.(data.account)) return;   // signed in over by somebody else: this page reloads
    // Socket NỐI LẠI (không phải lần chào đầu): tin tới trong lúc đứt có thể đã rơi mất, ví dụ
    // câu trả lời của một lượt chạy xong khi điện thoại đang tắt màn hình. Đồng bộ nhẹ.
    // Customer report, 17/11/2026: the FIRST hello checks too. A home-screen app that iOS closed in the background starts
    // again from this browser's own copy of the chat (restoreSession), so an answer finished while it was closed never
    // showed: only a reconnect used to ask the server. One cheap read of the last message, a reload only when it differs.
    setTimeout(_dongBoNeuLech, 300);
    if (_daChao) window.JavisExecution?.reconnect();
    _baoDutVeMayChu();
    // Nhóm chat (0.142.0): gói team_message/team_replies lỡ trong lúc mất kết nối không được gửi lại, nên trang Nhóm
    // tự tải lại tin và kết cục lượt trả lời của nhóm đang mở khi socket nối lại.
    if (_daChao) { try { window.dispatchEvent(new CustomEvent("javis:team-event", { detail: { type: "team_resync" } })); } catch (e) {} }
    // T2: gói chat_reaction (trạng thái host đổi) lỡ trong lúc mất kết nối: hỏi lại reaction của phiên đang mở.
    if (_daChao) { try { if (window.JavisChatReactions && savedSessionId) window.JavisChatReactions.refresh(savedSessionId); } catch (e) {} }
    // Live inbox: a customer chat that changed while the socket was down sent its event to nobody. The open inbox reloads.
    if (_daChao) { try { window.dispatchEvent(new CustomEvent("javis:conversations-changed", { detail: { ids: [], all: true } })); } catch (e) {} }
    _daChao = true;
    adaptiveCapable = (data.capabilities || []).includes("adaptive_voice_v1");
    stopTag = data.stop_tag || null;
    if (window.JavisRunning) window.JavisRunning.clear();
    Object.keys(turns).forEach(sid => {
      if (turns[sid] && !turns[sid].cancelPending) turns[sid].running = false;
    });
    _luotDaDung = {};   // socket mới: turn_done của lượt đã dừng trên socket cũ không còn tới

    (data.running || []).forEach(job => {
      const sid = job.session_id;
      if (!sid) return;
      const old = turns[sid] || {};
      turns[sid] = {
        text: (job.text || old.text || ""),
        bubble: old.bubble || null,
        spoke: !!old.spoke,
        running: true,
      };
      // A Cloud turn runs for a long time without this page: keep its steps and its clock (cloud-execution.js adds the
      // steps that were missed).
      if (job.cloud) Object.assign(turns[sid], { buoc: old.buoc, buocEl: old.buocEl, cloudStep: old.cloudStep, since: Date.now() - (job.elapsed || 0) * 1000 });
      setSessionRunning(sid, true);
    });
    // Typed messages the old socket may have swallowed go out again now (the server drops a copy it already has).
    _resendUnacked();
    // Lượt của phiên đang xem đã xong trong lúc đứt (lỗi hoặc không có chữ thì không có gì để tải
    // lại): bỏ chip "đang suy nghĩ" còn sót, không thì nó đếm mãi trong khi nút Gửi đã mở lại.
    if (savedSessionId && !(turns[savedSessionId] && turns[savedSessionId].running)) hideActivity();
    syncActiveUI();
    notifySessions();
    // Lượt đang chờ gói thuê bao mở lại hạn mức: dựng lại thẻ "tự chạy lại" cho phiên đang xem.
    try { if (window.JavisResume) window.JavisResume.fromHello(data.resumes || [], savedSessionId); } catch (e) {}
    runActions(turn.wsUp());   // socket đã nối: orb thôi "ĐANG KẾT NỐI LẠI"
    baoDutMang(false);
    redrawRunningTurn();       // after baoDutMang: it removes the shared chip, the running turn's included
    steerActs("redraw", savedSessionId);
    const early = cloudStepsEarly;
    cloudStepsEarly = {};
    Object.keys(early).forEach(id => { if (turns[id]) drawMissedSteps(id, early[id]); });
    if(adaptiveCapable) adaptiveOutbox.forEach(p=>ws.send(JSON.stringify(p.payload)));
    guiTinDutMang();           // và những câu nói lúc mất mạng được gửi đi, không bốc hơi
    return;
  }
  if (["voice_receipt","voice_commit_error"].includes(data.type)) { adaptiveReceipt(data); return; }
  if (data.type==='voice_busy' && data.utterance_id) {
    const pending=adaptiveOutbox.get(data.utterance_id);
    if(pending) {
      // Never retry an obsolete utterance into a new session or over a newer request.
      const retry=()=>{if(adaptiveOutbox.get(data.utterance_id)===pending && !adaptiveCancelled.has(data.utterance_id) && ws && ws.readyState===WebSocket.OPEN) ws.send(JSON.stringify(pending.payload));};
      if(performance.now()-pending.since<30000) setTimeout(retry,1000);
      else if(!pending.retryButton && pending.element) {
        const b=document.createElement('button');b.className='js-btn';b.type='button';b.textContent=window.t('app.adaptive_retry');b.onclick=()=>{pending.since=performance.now();retry();};pending.element.appendChild(b);pending.retryButton=b;
        if(data.session_id===savedSessionId) {delete turns[data.session_id];hideActivity();syncActiveUI();runActions(turn.turnDone());ghiChuThoang(window.t('app.adaptive_not_sent'));}
      }
    }
    return;
  }
  if (["voice_busy","voice_answer_unavailable"].includes(data.type)) { if(data.session_id===savedSessionId){ghiChuThoang(window.t('app.adaptive_received'));delete turns[data.session_id];syncActiveUI();runActions(turn.turnDone());} return; }
  if (data.utterance_id && (adaptiveCancelled.has(data.utterance_id) || (adaptiveCurrent.has(data.session_id) && adaptiveCurrent.get(data.session_id)!==data.utterance_id))) {
    if(data.type==='turn_done' && data.session_id===savedSessionId && _tinChoLuot) guiTinCho();
    return;
  }
  if (data.type === "execution") { window.JavisExecution?.event(data); return; }
  if (data.type === "chat_ack") { _onChatAck(data); return; }
  if (data.cloud_seq && !newCloudStep(turns[data.session_id], data)) return;
  if (data.type === "ui_action") {
    // Tool javis_ui (server) bảo dashboard mở trang / file / việc. ui-actions.js kiểm rồi làm
    // và tự trả ui_result về server để tool trả lời model ngay trong lượt.
    try { if (window.JavisUiActions) window.JavisUiActions.handle(data); } catch (e) {}
    return;
  }

  // Định tuyến theo session_id: sự kiện của phiên ĐANG XEM thì render trực tiếp; phiên nền thì
  // chỉ tích luỹ vào buffer + đánh dấu "đang chạy" ở Lịch sử (server đã tự lưu vào DB).
  const sid = data.session_id || null;
  const isActive = !!sid && sid === savedSessionId;
  // CHỈ khung của một LƯỢT mới được dựng bộ đệm và đánh dấu phiên "đang chạy". Khung NGOÀI
  // lượt (push của việc nền, inbox...) tuyệt đối không được: `turn_done` đã xoá turns[sid] khi
  // lượt kết thúc, nên dựng lại ở đây là HỒI SINH một lượt đã chết với cờ running=true mà
  // không còn turn_done nào tới để hạ nó xuống. Hậu quả dây chuyền: syncActiveUI khoá nút gửi,
  // sendMessage nuốt lặng mọi tin sau đó, và vòng giữ mic không mở lại vì tưởng đang xử lý -
  // khung chat chết cứng ở "đang suy nghĩ" ngay sau khi một việc nền báo xong. Chủ dự án gặp
  // 15/09: "sau khi có đoạn chạy nền thì không nói nữa luôn, không nhắn tiếp vào khung chat".
  const KHUNG_LUOT = ["status", "tool_call", "tool_result", "stream", "response", "error", "turn_done"];
  const t = !sid ? null
    : (turns[sid] || (KHUNG_LUOT.includes(data.type)
        ? (turns[sid] = { text: "", bubble: null, spoke: false, running: true })
        : null));
  // Khung của lượt MỚI đã về: server chỉ nhận tin mới khi job cũ đã dứt, và turn_done của job
  // cũ đi trước trên cùng socket, nên nó không thể còn tới nữa - thôi chờ (xem _luotDaDung).
  if (sid && _luotDaDung[sid] != null && data.type !== "turn_done" && KHUNG_LUOT.includes(data.type)
      && t && t.id && t.id !== _luotDaDung[sid]) delete _luotDaDung[sid];

  if (data.type === "turn_saved" || data.type === "chat_unread") {
    // 19/11/2026: an answer was saved somewhere: the red dots on the rail (rail-unread.js) read their counts again.
    try { window.dispatchEvent(new CustomEvent("javis:chat-activity", { detail: data })); } catch (e) {}
    if (data.type === "chat_unread") return;
  }
  if (data.type === "chat_agent_reaction") {
    // 2026-11-30: the chat's assistant put an emoji on the owner's message: chips under that bubble, kept in convo for F5.
    try {
      if (window.JavisChatReactions && window.JavisChatReactions.onAgentFrame) {
        window.JavisChatReactions.onAgentFrame(data, { isOpen: isActive, entryFor: isActive ? userEntryFor : null });
      }
      // A chat kept in the cache but not on screen: read it again, so going back draws the chip.
      if (sid && sid !== savedSessionId && _phienCache.has(sid)) _taiPhien(sid, true).catch(() => {});
    } catch (e) {}
    return;
  }
  if (data.type === "turn_saved" || data.type === "chat_reaction") {
    // T2 (0.154.0): turn_saved mang mã tin của câu trả lời vừa lưu (bong bóng vừa chốt nhận data-mid, hiện nút thả cảm xúc);
    // chat_reaction vẽ lại reaction của tin đó ở mọi bong bóng đang mở, kể cả khi đổi ở tab khác. Không đụng lượt đang chạy
    // (cả hai gói nằm ngoài KHUNG_LUOT nên không dựng lại turns[sid]).
    try { if (window.JavisChatReactions) window.JavisChatReactions.onFrame(data, { bubble: t && t.bubble }); } catch (e) {}
    // 2026-11-08: a chat answered while another one is on screen (the owner switched away mid-turn): refresh its kept
    // copy now, so going back draws the answer at once.
    try {
      if (data.type === "turn_saved" && sid && sid !== savedSessionId && _phienCache.has(sid)) _taiPhien(sid, true).catch(() => {});
    } catch (e) {}
    return;
  }
  if (data.type === "route") {
    // Owner, 05/11/2026: each turn says which model really answers. The model chip follows it (amber dot on a fallback
    // card) and the chat gets one quiet line when the turn moves to a fallback card or back. Outside KHUNG_LUOT: it
    // comes before "status" and must not start a turn of its own.
    let _dong = "";
    try { if (window.JavisModelBar && window.JavisModelBar.noteRoute) _dong = window.JavisModelBar.noteRoute(sid, data); } catch (e) {}
    if (isActive && _dong) ghiDoiDuong(_dong);
    return;
  }
  if (data.type === "external_message") {
    // 0.440.0: an outside AI posted into this chat through Javis Gate (server/chat_bridge.py). The server stored the
    // message already; the tab looking at the chat draws the bubble now, then the answer streams in like any turn.
    if (isActive) {
      appendUserMessage(data.content || "", [], Date.now());
      recordTurn("user", chuNguoiGo(data.content || ""), null, null);
      scrollBottom(true);
    }
    notifySessions();
    return;
  }
  if (data.type === "push") {
    // Tin do việc chạy NỀN đẩy vào (việc Kanban / loop / nhắc hẹn xong), không thuộc lượt
    // hỏi-đáp nào. KHÔNG đụng turns[sid]: lượt đang chạy (nếu có) vẫn stream bình thường,
    // tin này chỉ chèn thêm một bong bóng. Server đã lưu vào kho phiên nên F5 vẫn còn.
    // 0.204.0: a "call me" reminder rings whichever chat is open. Its message usually lands in the brain's Javis Core
    // chat (a reminder made without a chat id), so ringing only when that chat was the open one meant no call at all.
    const daGoi = goiDenTheoLich(data.content || "");
    if (isActive) {
      const el = appendJavisMessage(data.content || "");
      recordTurn("javis", data.content || "", null, null);
      // 0.203.0: a reminder made with "call me" rings as an incoming call; otherwise (0.202.1) a reminder that reads
      // aloud plays its voice note at once.
      if (!daGoi) ringReminder(el, data.content || "");
      // The memory receipt line is not a message: no reactions, never read aloud (0.190.0).
      if (el && el.classList.contains("msg-nho")) { scrollBottom(); notifySessions(); return; }
      // Tin đẩy về có mã tin (0.168.0): gắn hàng sáu cảm xúc ngay, kể cả tin báo goal (không còn hàng A3 riêng).
      if (el && data.message_id != null && window.JavisChatReactions && window.JavisChatReactions.attach) {
        window.JavisChatReactions.attach(el, { sid: data.session_id, mid: data.message_id, sha: data.content_sha || "",
          reaction: null, entry: null });
      }
      scrollBottom();
      // Đọc tin nền chỉ khi người dùng KHÔNG đang nói hay đang nghe Javis nói dở (Voice V1):
      // chen một bản tin vào giữa câu người dùng là cắt ngang họ. Hoãn tới lúc rảnh.
      // Khối thẻ mục tiêu (Resonance M4, chat-resonance.js) đã vẽ ở bong bóng trên: bóc khỏi bản dùng để ĐỌC.
      if (window.JavisResonance) data.content = window.JavisResonance.tach(data.content || "").clean;
      if (voice.ttsEnabled) {
        // Đọc phần chữ, không đọc khối ẩn JAVIS_VIEC.
        const _doc = window.JavisViec ? window.JavisViec.tach(data.content || "").clean : (data.content || "");
        if (turn.canSpeakNow()) voice.enqueueSpeak(_doc, { uncounted: true });
        else turn.defer(_doc);
      }
      try { if (el) el.scrollIntoView({ block: "nearest" }); } catch (e) {}
    }
    // 2026-12-28: another chat's job never writes a line into the open one; the bell and that chat's unread dot report it.
    // Đang xem phiên KHÁC thì tin vẫn nằm trong kho phiên (server ghi trước khi bắn), chỉ là
    // không hiện ở khung đang mở. Làm tươi Lịch sử để phiên đó nổi lên - không thì kết quả
    // nằm im trong DB và người dùng không có cách nào biết là đã có.
    notifySessions();
    // Một việc nền vừa báo xong = hàng đợi vừa đổi. Hỏi lại ngay thay vì đợi hết nhịp 6 giây,
    // để dải trạng thái không còn khoe một việc vừa kết thúc.
    try { if (window.JavisBackground) window.JavisBackground.refresh(); } catch (e) {}
    return;
  }
  if (data.type === "steer_ack" || data.type === "steer_read" || data.type === "steer_turn" || data.type === "steer_dropped" ||
      data.type === "steer_recalled" || data.type === "steer_sent") {
    // 0.206.0: a message sent while Javis works was received, read by the running turn, or is now its own turn.
    // steer_dropped: Stop ended the turn it waited for, so it will not run by itself (server _start_steer_turn).
    try { trangThaiBoSung(data); } catch (e) {}
    // 0.455.0: the running turn took the message in, so its answer now covers it: move that answer below it.
    if (data.type === "steer_read" && isActive && t) { try { moveTurnBelow(t); } catch (e) {} }
    return;
  }
  if (data.type === "session_read") {
    // 0.491.0: a chat was read (this tab or another): its red unread dot goes away in every history list.
    try { window.dispatchEvent(new CustomEvent("javis:session-read", { detail: data })); } catch (e) {}
    return;
  }
  if (data.type === "agent_read") {
    // 0.205.0: a partner chat was read or muted (this tab or another): the Partners list reads its counts again.
    try { window.dispatchEvent(new CustomEvent("javis:agent-read", { detail: data })); } catch (e) {}
    return;
  }
  if (data.type === "conversations_changed") {
    // Live inbox (server/inbox_live.py): these customer chats changed. The Conversations page reloads its list and the
    // open chat on this instead of every 5 seconds; other pages ignore it.
    try { window.dispatchEvent(new CustomEvent("javis:conversations-changed", { detail: data })); } catch (e) {}
    return;
  }
  if (data.type === "team_message" || data.type === "team_state" || data.type === "team_replies" || data.type === "team_typing" ||
      data.type === "team_read") {
    // Nhóm chat team (T1): tin mới của thành viên, hàng đợi đổi. Trang Nhóm (teams.js) nghe sự kiện này để vẽ lại;
    // trang khác bỏ qua. Không đụng khung chat chính.
    try { window.dispatchEvent(new CustomEvent("javis:team-event", { detail: data })); } catch (e) {}
    return;
  }
  if (data.type === "team_task") {   // a person's task given in a team chat changed (task-cards.js)
    try { window.dispatchEvent(new CustomEvent("javis:team-task", { detail: data })); } catch (e) {}
    return;
  }
  if (data.type === "resonance_agents") {
    // T0 nhóm chat team: trợ lý vừa được bật, tắt Cộng hưởng (tab này hay tab khác). Trang Cộng sự, bảng bên phải và trang Cài đặt tự tải lại trạng thái thật.
    try { window.dispatchEvent(new CustomEvent("javis:resonance-agents-changed")); } catch (e) {}
    return;
  }
  if (data.type === "brain_follow") {
    // 0.188.0: the turn ran on the brain this chat belongs to, not the one picked on screen. Say so in the chat.
    if (isActive) veNhanBrain(data.brain_name || "", data.brain_ui || "");
    return;
  }
  if (data.type === "inbox") {
    // A new notice: the bell shows it now, whichever chat is open (this tab may be hidden or on another page).
    try { if (window.JavisInbox) window.JavisInbox.refresh(); } catch (e) {}
    // `cleared`: a notice turned read (approval answered), not new work.
    if (!data.cleared) { try { if (window.JavisStar) window.JavisStar.moment("work"); } catch (e) {} }
    return;
  }
  if (data.type === "inbox_in_chat") {
    // The text of notice `id` was just drawn in its chat (the "push" frame above): read where the owner is looking at it.
    try { if (isActive && window.JavisPush.reading(sid)) window.JavisInbox.seen(data.id); } catch (e) {}
    return;
  }
  if (data.type === "status") {
    if (t) t.running = true;
    setSessionRunning(sid, true);
    if (isActive) { runActions(turn.turnStart()); showActivity(escapeHtml(data.content || "")); syncActiveUI(); }
  } else if (data.type === "tool_call") {
    if (t && window.JavisSteps) t.buoc = window.JavisSteps.nhan(t.buoc, data);
    emitTurnProgress(sid);
    if (isActive) {
      runActions(turn.toolCall(data.tool || ""));
      veKhoiBuoc(t, true);
      // chip = dong dang chay + dong ho, luon nam duoi khoi. Ghi cung nhan RO VIEC nhu khoi
      // ("Chay lenh: git status") thay cho "Dang goi: Bash" (0.64.44).
      const _nhan = window.JavisSteps ? window.JavisSteps.nhanDong(data) : (data.content || "");
      // The engine just updated its plan: the chip says where it is in it ("Plan 2/5: Write the tests").
      const _plan = (data.plan && window.JavisSteps && window.JavisSteps.planLine) ? window.JavisSteps.planLine(t && t.buoc) : "";
      showActivity(escapeHtml(_plan || _nhan));
    }
  } else if (data.type === "thinking") {
    // A summary of the model's thinking (Antigravity over agy acp, server/agy_acp.py): one more step of the block, and
    // the chip says what the model is weighing until the answer starts streaming.
    if (t && window.JavisSteps) t.buoc = window.JavisSteps.nhan(t.buoc, data);
    emitTurnProgress(sid);
    if (isActive) {
      veKhoiBuoc(t, true);
      if (t && !t.bubble && window.JavisSteps) showActivity(Icons.msg("brain", window.JavisSteps.nhanDong(data)));
    }
  } else if (data.type === "tool_result") {
    if (t && window.JavisSteps) t.buoc = window.JavisSteps.nhan(t.buoc, data);
    emitTurnProgress(sid);
    if (isActive) { veKhoiBuoc(t, true); showActivity(Icons.msg("check", window.t("app.act_analyzing"), { cls: "ic-ok" })); }
  } else if (data.type === "stream") {
    if (!t) return;
    t.text += (data.content || "");
    if (isActive) {
      petReact("viet");   // chữ trả lời đang chảy về: linh vật chuyển từ nghĩ sang cắm cúi viết
      if (!t.bubble) { t.bubble = createStreamingBubble(); showActivity(Icons.msg("pen-line", window.t("app.act_writing"))); }
      t.bubble.dataset.md = t.text;   // copy giữa chừng vẫn ra markdown gốc, kể cả khi đang đọc theo giọng
      // V3: đang nói chuyện bằng giọng thì chữ hiện THEO LỜI ĐỌC, không hiện trước loa.
      if (dangTheoLoi() && data.tts !== false && !t.imLoa) batTheoLoi(t.bubble, t.text, null, false);
      else henVeStream(t);   // 0.444.1: gom mẩu, không dựng lại cả bài mỗi vài ký tự
      // Đọc NGAY đoạn trung gian (chỉ đọc phiên đang xem). OpenRouter gửi tts:false → đọc 1 lần ở cuối.
      // Voice V3: gom chữ stream thành CỤM đọc được (voice-chunker.js) thay vì đọc từng mẩu.
      // Trước đây mỗi khung stream của bộ não chính (vài từ) là một yêu cầu TTS riêng nên nghe
      // cà nhắc; làn nhanh gửi nguyên câu thì qua đây vẫn phát ngay. OpenRouter gửi tts:false
      // -> đọc 1 lần ở cuối.
      if (voice.ttsEnabled && data.tts !== false) {
        docCum(cum.push(data.content || "", Date.now()), t);
        batDongHoCum();
      }
    }
  } else if (data.type === "response") {
    // Lượt vấp hạn mức gói thuê bao: câu báo đã hiện ở bong bóng lỗi (kèm thẻ tự chạy lại) và
    // server không có câu trả lời nào, nên không vẽ thêm bong bóng "(không có nội dung)".
    // Cùng luật cho MỌI lỗi engine (sai key, model 404, CLI thoát 1): bong bóng đỏ đã nói rõ,
    // vẽ thêm một bong bóng xám "(không có nội dung)" ngay dưới chỉ làm người dùng tưởng lỗi kép.
    if (t && (t.limit || (t.errored && !(t.text || "").trim())) && !(data.content || "").trim()) {
      if (isActive) { hideActivity(); veKhoiBuoc(t, false); runActions(turn.turnDone()); }
      refreshUsage();
      return;
    }
    // /goal: dòng ẩn JAVIS_GOAL bóc ra TRƯỚC khối hỏi ngược, và đọc cả trong chữ đã stream khi khung
    // response không mang lại nội dung. Chỉ ghi nhận ở đây; việc QUYẾT ĐỊNH chạy tiếp để turn_done làm.
    const _gl = window.JavisLenh ? window.JavisLenh.tachMucTieu(data.content || "") : { clean: data.content || "", goal: null };
    const { clean: askClean, ask } = window.JavisAsk.extract(_gl.clean);
    try {
      if (window.JavisLenh) {
        const _mk = _gl.goal || window.JavisLenh.tachMucTieu((t && t.text) || "").goal;
        window.JavisLenh.ghiNhan(sid, _mk, !!ask);
      }
    } catch (e) {}
    huyVeStream(t);   // lượt chốt vẽ bản cuối ngay dưới, nhịp vẽ đang hẹn không được đè lên nó
    // 2026-11-30: `replace` = the server's corrected answer of this turn (an assistant's marker lines stripped). Empty
    // means nothing is left to show (an emoji with no words): the bubble and its kept copy go, never the raw text.
    if (data.replace && t && !(data.content || "").trim()) {
      if (t.rec) { const _i = convo.indexOf(t.rec); if (_i >= 0) { convo.splice(_i, 1); persistSession(); } t.rec = null; }
      t.text = "";
      if (isActive) {
        hideActivity(); veKhoiBuoc(t, false);
        if (t.bubble && t.bubble.parentNode) t.bubble.parentNode.removeChild(t.bubble);
      }
      t.bubble = null;
      refreshUsage();
      return;
    }
    const finalText = askClean || (t && t.text) || "";
    const shownText = finalText || window.t("app.no_content");
    if (t) t.text = shownText;
    if (isActive) {
      hideActivity();
      veKhoiBuoc(t, false);   // het luot: khoi tien trinh gap thanh mot dong "Da chay N buoc"
      let msgEl = t && t.bubble;
      if (!msgEl) msgEl = appendJavisMessage(shownText);
      if (t && t.bubble) msgEl.dataset.md = shownText;   // copy ra markdown gốc dù đọc theo giọng hay không
      if (dangTheoLoi() && t && finalText && !t.imLoa) {
        batTheoLoi(msgEl, shownText, ask, false);        // V3: chữ theo lời tới khi đọc xong, rồi vẽ đủ + chip
      } else {
        if (t && t.bubble) msgEl.querySelector(".bubble").innerHTML = markdownToHtml(shownText, undefined, msgEl.dataset.anhV);
        if (ask) window.JavisAsk.render(msgEl, ask, true);   // chip chỉ mọc khi lượt xong
      }
      _renderCtxLine(msgEl, data);   // lượt này đi đường nào, tốn bao nhiêu
      // V3: bộ não giọng vừa giao một việc chạy NỀN (tách nói khỏi làm). Ghi rõ dưới câu xác
      // nhận để người dùng biết việc đã nhận; kết quả về sau bằng khung push (tự đọc khi loa rảnh).
      // 0.64.48: vẽ bằng chat-viec.js (dòng gọn có icon) và GHI kèm khối JAVIS_VIEC vào bản lưu
      // cục bộ, để F5 vẫn còn dòng này. Server cũng lưu khối đó trong kho phiên.
      let _ghi = finalText;
      if (data.background) {
        const _v = { kind: "voice", status: "giao", title: String(data.background).slice(0, 160) };
        if (window.JavisViec) window.JavisViec.ve(msgEl, _v);
        _ghi = finalText + "\n\n<!-- JAVIS_VIEC: " + JSON.stringify(_v) + " -->";
      }
      if (finalText.trim()) {
        // The corrected answer (`replace`) updates this turn's kept copy instead of keeping the answer twice.
        if (t && t.rec && data.replace) { t.rec.text = _ghi; t.rec.ask = ask || null; persistSession(); }
        else { recordTurn("javis", _ghi, null, ask, t && t.buoc); if (t) t.rec = convo[convo.length - 1]; }
      }
      // T2: bong bóng vừa chốt chờ gói turn_saved mang mã tin; có mã mới hiện nút thả cảm xúc.
      try {
        if (window.JavisChatReactions) window.JavisChatReactions.expect(sid, msgEl, finalText.trim() ? ((t && t.rec) || convo[convo.length - 1]) : null);
      } catch (e) {}
      // Có câu trả lời thật thì linh vật vui một nhịp. Đang đọc thành tiếng thì nó tự đợi đọc
      // xong mới nhảy (pet.js giữ cờ choXong), nên gọi ngay ở đây là đủ.
      if (finalText.trim()) petReact("xong");
      // Javis vừa làm một việc nhiều bước cho người dùng: một khoảnh khắc vui để mời tặng sao GitHub
      // (star-nudge.js tự đợi người dùng rảnh tay, server quyết định có mời không).
      try { if (finalText.trim() && t && ((t.buoc && t.buoc.so) || 0) >= 3 && window.JavisStar) window.JavisStar.moment("work"); } catch (e) {}
      // Mỗi lượt xong, Claude Code / Codex vừa báo hạn mức gói mới: vòng tròn cạnh chip Effort đọc lại (plan-limit.js).
      try { if (window.JavisPlanLimit) window.JavisPlanLimit.refresh(); } catch (e) {}
      // data.tts === false: khung "response" này KHÔNG được đọc (vd bản sửa lại sau khi bóc
      // JAVIS_LESSON của phiên trợ lý) - giống hệt cách nhánh "stream" đã tôn trọng data.tts.
      if (voice.ttsEnabled && t && data.tts !== false) {
        docCum(cum.flush(), t);                              // đẩy nốt phần đuôi chưa khép câu
        // Đánh dấu ĐÃ ĐỌC ngay sau khi gọi, không chỉ đọc điều kiện: thiếu dòng này thì một
        // khung "response" thứ hai của CÙNG lượt (vd bản sửa lại) sẽ gọi speak() lần nữa,
        // cắt ngang rồi phát lại từ đầu.
        if (!t.spoke && finalText) { voice.speak(finalText); t.spoke = true; }   // engine gửi tts:false: đọc 1 lần ở cuối
      } else cum.reset();
      maybeAutoLearn();
    }
    refreshUsage();     // cập nhật panel Mức dùng sau mỗi lượt
  } else if (data.type === "error") {
    if (t && data.limit) t.limit = data.limit;
    if (t) t.errored = true;   // khung response rỗng theo sau không vẽ thêm "(không có nội dung)"
    try { if (window.JavisLenh) window.JavisLenh.baoLoi(sid); } catch (e) {}   // /goal không chạy tiếp qua một vòng lỗi
    if (isActive) {
      hideActivity();
      veKhoiBuoc(t, false);
      const errEl = appendJavisError(data.content);
      runActions(turn.turnDone());   // lỗi cũng là hết lượt; turn_done theo sau chỉ lặp lại
      if (data.limit) {
        // Hết lượt gói thuê bao: câu báo là tin cuối của lượt (server không trả gì thêm), ghi
        // vào convo để F5 còn thấy, rồi gắn thẻ "tự chạy lại" dưới nó (limit-resume.js).
        recordTurn("javis", data.content || "", null, null);
        try { if (window.JavisResume) window.JavisResume.attach(errEl, sid, data.limit); } catch (e) {}
      }
    }
  } else if (data.type === "resume") {
    // Trạng thái lịch tự chạy lại (hẹn / tắt / đang chạy / huỷ) - thẻ tự vẽ lại.
    // 0.354.0: "partial" = hết lượt giữa câu trả lời; thẻ "Chạy lại ngay" gắn dưới chính câu trả lời dở đó.
    try {
      if (window.JavisResume && data.reason === "partial" && isActive) {
        const _dos = chatArea.querySelectorAll(".msg-javis");
        const _cuoi = (t && t.bubble) || _dos[_dos.length - 1];
        if (_cuoi) window.JavisResume.attach(_cuoi, sid, { engine: data.engine || "" });
      }
    } catch (e) {}
    try { if (window.JavisResume) window.JavisResume.onFrame(data); } catch (e) {}
  } else if (data.type === "reroute") {
    // 0.354.0: đường đang chạy hết lượt TRƯỚC khi viết chữ hay gọi công cụ nào, server chạy lại đúng lượt
    // này bằng đường kế tiếp. Bỏ những gì lần chạy đầu đã vẽ (câu "hết lượt" lỡ stream ra), để lại một dòng
    // nói vì sao đổi đường, rồi chờ câu trả lời của đường mới như một lượt thường.
    if (t) { t.text = ""; t.limit = null; t.errored = false; t.spoke = false; }
    if (isActive) {
      huyVeStream(t);
      if (t && t.bubble) { try { t.bubble.remove(); } catch (e) {} t.bubble = null; }
      cum.reset();
      ghiDoiDuong(data.content || "");
      showActivity(escapeHtml(data.content || ""));
    }
  } else if (data.type === "wf_event") {
    // Tiến độ từng bước của một lần chạy quy trình (trang Cộng sự vẽ ở cột phải). Khung chat
    // không vẽ gì: chip trạng thái đã đi bằng khung status riêng.
    try { if (window.JavisWorkspace) window.JavisWorkspace.onWfEvent(data); } catch (e) {}
  } else if (data.type === "user_text") {
    if (data.voice_turn_id && (!t || String(t.id) !== String(data.voice_turn_id))) return;
    // Lượt nói: server đã DIỄN GIẢI câu máy nghe (lớp sửa theo ngữ cảnh, hoặc bộ não giọng
    // viết lại dòng JAVIS_NGHE). Bong bóng người dùng đang hiện chữ thô của máy nghe, nên thay
    // bằng câu đã diễn giải và ghi chữ thô nhỏ bên dưới để đối chiếu. Chủ dự án 16/09: nói
    // "Javis" mà bong bóng vẫn "David" thì không biết Javis đã hiểu đúng chưa.
    // CỬA TẠP ÂM: bộ não giọng xét ra cả lượt chỉ là tiếng TV hay người khác trong phòng,
    // không có câu nào nói với Javis. Gỡ HẲN bong bóng (chủ dự án chốt 17/09: ẩn luôn để mắt
    // chỉ còn nội dung đang bàn), server đã xoá tin khỏi kho phiên nên F5 cũng không thấy lại.
    // Chỉ để lại một dòng ghi chú tự tắt: im hoàn toàn thì lúc cửa xét NHẦM, người dùng nói mà
    // không có gì xảy ra, trông y hệt mic hỏng và không có đầu mối nào để đi tắt bớt lọc.
    if (data.bo_qua) {
      if (isActive && goTinNguoiDungCuoi(data.raw || "")) ghiChuThoang(window.t("app.tap_am_bo_qua"));
    } else if (isActive) capNhatTinNguoiDung(data.text || "", data.raw || "");
  } else if (data.type === "system") {
    if (isActive) appendJavisMessage(data.content);
  } else if (data.type === "turn_done") {
    window.JavisExecution?.done(data.session_id);
    // Lượt của phiên này kết thúc (xong / lỗi / bị dừng): bỏ cờ chạy, dọn buffer, refresh Lịch sử.
    // turn_done của lượt ĐÃ DỪNG mà về sau khi lượt mới đã gửi (câu nói chen ngang, lưới thời
    // gian nổ trước) thì chỉ là tiếng vọng: bỏ qua, không xoá trạng thái lượt mới đang chạy.
    const _idDung = _luotDaDung[sid];
    if (_idDung != null) {
      delete _luotDaDung[sid];
      if (t && t.id && t.id !== _idDung) return;
    }
    try { if (window.JavisResume) window.JavisResume.turnDone(sid); } catch (e) {}
    // Trang Cộng sự phải biết lượt đã đóng: tiến độ quy trình còn kẹt ở "đang chạy" thì icon
    // quay mãi ở cột trái, kể cả khi lượt chết theo đường không kịp phát sự kiện nào.
    try { if (window.JavisWorkspace) window.JavisWorkspace.onTurnDone(sid); } catch (e) {}
    if (t) t.running = false;
    steerActs("disarmGoal", sid);
    setSessionRunning(sid, false);
    // Chip "Đang soạn câu trả lời..." phải TẮT ở đây chứ không chỉ ở nhánh `response`: lượt
    // của phiên quy trình (trang Cộng sự) kết thúc bằng `stream` + `turn_done`, không có
    // `response` nào, nên trước đây chip đứng lại đếm giờ mãi dù kết quả đã in xong. Gọi thêm
    // một lần ở đây vô hại với lượt thường - hideActivity() là thao tác không cộng dồn.
    if (isActive) { hideActivity(); veKhoiBuoc(t, false); syncActiveUI(); runActions(turn.turnDone()); cum.reset(); }
    // T2: bong bóng hay mã tin còn chờ ghép của lượt này chỉ sống thêm một quãng ngắn (xem chat-reactions.js).
    try { if (window.JavisChatReactions) window.JavisChatReactions.turnDone(sid); } catch (e) {}
    // Lượt vừa xong có thể đã tạo hay cài skill, agent, workflow: menu "/" lần tới nạp lại, không dùng bản cũ.
    try { if (window.JavisSlash && window.JavisSlash.boCache) window.JavisSlash.boCache(); } catch (e) {}
    if (sid) delete turns[sid];
    if (isActive && _tinChoLuot) guiTinCho();   // câu người dùng chen ngang: lượt cũ dừng hẳn rồi thì gửi
    if (isActive) guiCauChoLuot();               // câu nói lúc đang trả lời (cuộc gọi): gửi nếu loa đã im
    // 2026-11-08: a finished turn may have changed what the console pages show (a skill, a connection, a setting):
    // forget the copies they would otherwise draw first (fetch-gop.js).
    try { if (window.JavisFetchGop && window.JavisFetchGop.forget) window.JavisFetchGop.forget(); } catch (e) {}
    notifySessions();
    // Lượt vừa xong có thể đã giao việc nền. Đây là ĐÚNG khoảnh khắc người dùng đọc câu trả
    // lời "em đã giao 3 việc" và tự hỏi nó có chạy thật không - dải phải trả lời được ngay.
    try { if (window.JavisBackground) window.JavisBackground.refresh(); } catch (e) {}
    // /goal: lượt vừa đóng, đây là lúc duy nhất quyết định có tự gửi vòng tiếp không. Gọi cho cả chat
    // chạy nền (0.290.0): mục tiêu của chat đó ghi nhận vòng đã xong, mở lại chat là nó đi tiếp.
    try { if (window.JavisLenh) window.JavisLenh.hetLuot(sid); } catch (e) {}
    // The likely next message in the empty box (chat-suggest.js). Not during a voice call: nobody types there.
    try {
      if (isActive && chatSuggest && !handsFreeActive() && convo.length && convo[convo.length - 1].role === "javis") {
        const _want = sid;
        chatSuggest.request(convo.slice(-6).map(m => ({ role: m.role === "user" ? "user" : "assistant", text: m.text })))
          .then(() => { if (savedSessionId !== _want) dropSuggest(); });
      }
    } catch (e) {}
  }
}

// ============================================
// Messages
// ============================================
// Lượt Enter đang ĐỢI file tải lên xong. Chỉ giữ một lượt: bấm Enter hai lần trong lúc chờ
// không được thành hai tin.
let _choTaiLen = null;
// A working-folder pin held on the empty chat: the first turn is sent once its /pin request settles.
let _pinWait = null;
let _sendEpoch = 0;   // callbacks queued in an old voice/chat context may not send in a new one

// ---- Tin đang đợi lượt cũ dừng HẲN rồi mới gửi ----
// Server từ chối tin mới khi phiên còn job đang chạy ("Phiên này đang trả lời - đợi lượt hiện
// tại xong đã"), mà lệnh Dừng chỉ HUỶ job chứ không kết thúc nó tức thì: engine CLI có thể mất
// cả giây mới thật sự dừng. Gửi ngay sau stopCurrent() là rơi đúng vào lời từ chối đó, và câu
// người dùng vừa nói biến mất không dấu vết. Nên đợi `turn_done` rồi gửi, kèm lưới thời gian
// phòng khi lượt cũ chết mà không kịp báo.
//
// Lưới ấy từng là 1,5 giây (0.57.17) và đó là một trong hai "trục trặc nhỏ lúc chèn câu" chủ
// dự án báo 15/09: engine CLI bị giết có khi mất hơn thế mới thật sự dừng, lưới nổ trước
// `turn_done` là tin gửi đi đúng lúc server còn job và bị trả về lời từ chối; hoặc gửi được
// rồi `turn_done` của lượt CŨ mới về và xoá sạch trạng thái lượt MỚI (chữ stream không hiện,
// loa câm). Nay lưới rộng 5 giây, `turn_done` vẫn là tín hiệu chính, và lượt cũ được đánh dấu
// (xem _luotDaDung) để turn_done muộn của nó không đụng vào lượt mới.
let _tinChoLuot = null, _tinChoTimer = null;
let _tinChoOpts = null;
function datTinCho(text, opts) {
  _tinChoOpts=opts;
  _tinChoLuot = String(text || "");
  clearTimeout(_tinChoTimer);
  _tinChoTimer = setTimeout(guiTinCho, 5000);
  // Trong lúc chờ, câu vừa nói vẫn phải Ở LẠI trên màn hình (bong bóng nháp), không thì
  // người dùng thấy chữ biến mất vài giây rồi mới hiện lại và tưởng đã mất.
  try { nhapGiong(_tinChoLuot); } catch (e) {}
}
function guiTinCho() {
  clearTimeout(_tinChoTimer); _tinChoTimer = null;
  const t = _tinChoLuot; _tinChoLuot = null;
  // Lưới nổ mà turn_done chưa về: coi như lượt cũ không còn báo gì nữa, thôi chờ nó.
  try { if (savedSessionId) delete _luotDaDung[savedSessionId]; } catch (e) {}
  const opts=_tinChoOpts; _tinChoOpts=null;
  if (t) sendMessage(t,opts);       // stopCurrent() đã hạ cờ running nên lần này không quay lại đây
}
// ---- Câu nói lúc Javis đang trả lời, trong cuộc gọi (0.65.28) ----
// Không dừng lượt đang chạy: câu xếp hàng (nói nhiều câu thì ghép lại), hiện thành bong bóng nháp,
// và chỉ gửi khi lượt cũ đã xong VÀ loa đã đọc xong, vì hàm gửi tin cắt tiếng đang đọc.
// Gọi từ turn_done và từ lúc loa đọc xong; điều kiện nào chưa đủ thì lần gọi sau gửi.
let _cauChoLuot = [], _cauChoOpts = null;
function xepCauChoLuot(text, opts) {
  const t = String(text || "").trim();
  if (t) _cauChoLuot.push(t);
  if (opts) _cauChoOpts = opts;
  try { nhapGiong(_cauChoLuot.join(" ")); } catch (e) {}
}
function guiCauChoLuot() {
  if (!_cauChoLuot.length || !handsFree) return;
  const sid = savedSessionId;
  if (sid && turns[sid] && turns[sid].running) return;
  if (voice.isSpeaking() || voice.isPaused() || (voice.speechQueue && voice.speechQueue.length)) return;
  const t = _cauChoLuot.join(" "), opts = _cauChoOpts;
  _cauChoLuot = []; _cauChoOpts = null;
  sendMessage(t, opts || undefined);
}
// Lượt bị bấm Dừng (hay bị câu nói chen ngang dừng) mà chưa nhận turn_done: sid -> id lượt.
// turn_done về sau khi lượt MỚI đã chạy thì thuộc về lượt cũ, không được xoá trạng thái lượt mới.
let _luotDaDung = {}, _luotSeq = 0;

// Báo mất mạng NGAY TRONG KHUNG CHAT. Orb đã có chữ "ĐANG KẾT NỐI LẠI", nhưng orb nằm
// trong .hud-body và khối đó bị ẩn hẳn khi đang ở trang Trò chuyện, nên ở đúng chỗ người
// dùng đang gõ thì không có dấu hiệu nào. Khung chat thì trang nào cũng thấy.
//
// Chờ 2,5 giây mới báo: iOS đóng socket mỗi lần trang bị ẩn rồi nối lại sau một nhịp, báo
// ngay là nhấp nháy suốt ngày vì một chuyện tự khỏi.
let _dutMangTimer = null, _dangBaoDutMang = false;
function baoDutMang(dut) {
  if (dut) {
    if (_dutMangTimer || _dangBaoDutMang) return;
    _dutMangTimer = setTimeout(() => {
      _dutMangTimer = null;
      if (!ws || ws.readyState !== WebSocket.OPEN) { _dangBaoDutMang = true; showActivity(Icons.warn(window.t("app.ws_mat_ket_noi")), true); }
    }, 2500);
    return;
  }
  clearTimeout(_dutMangTimer); _dutMangTimer = null;
  // Chỉ dọn dòng CỦA MÌNH: lượt đang chạy cũng dùng activity, xoá bừa là mất dấu "đang nghĩ".
  if (_dangBaoDutMang) { _dangBaoDutMang = false; hideActivity(); }
}

// ---- Tin gửi lúc WebSocket đang đứt ----
// Chỗ này TRƯỚC ĐÂY là một `return` trần, và đó là một lỗi mất chữ im lặng: đứt socket thì
// câu vừa nói biến mất không dấu vết. Trên iPhone nó xảy ra thường xuyên, vì Safari đóng
// WebSocket mỗi lần trang bị ẩn hay bị đóng băng nền (xem chú thích ở connect()), và người
// dùng chỉ đổi khung chat là dính. Tệ hơn nữa: trạng thái "ĐANG KẾT NỐI LẠI" nằm trên orb,
// mà orb bị ẩn hẳn khi đang ở trang Trò chuyện (body.on-chat .hud-body{visibility:hidden}) -
// nên không có một dấu hiệu nào cho biết vì sao câu nói bốc hơi. Đúng lỗi chủ repo báo 15/09.
//
// Nay: giữ câu lại, báo NGAY trong khung chat (chỗ này thì trang nào cũng thấy), gửi khi nối
// lại được. Quá lâu thì TRẢ CHỮ VỀ ô nhập - thà bắt người dùng bấm gửi lại còn hơn để họ
// tưởng đã gửi rồi ngồi đợi một câu trả lời không bao giờ tới.
const CHO_NOI_LAI_MS = 25000;
let _tinDutMang = [], _tinDutMangTimer = null;
function giuTinKhiDutMang(msg) {
  const t = String(msg || "").trim();
  if (!t) return;
  if (_tinDutMang.length >= 5) _tinDutMang.shift();   // trần: đứt mạng lâu thì giữ 5 câu gần nhất
  _tinDutMang.push(t);
  chatInput.value = ""; chatInput.style.height = "auto";
  clearTimeout(_dutMangTimer); _dutMangTimer = null;
  _dangBaoDutMang = true;
  showActivity(Icons.warn(window.t("app.ws_giu_tin")), true);
  clearTimeout(_tinDutMangTimer);
  _tinDutMangTimer = setTimeout(traTinDutMang, CHO_NOI_LAI_MS);
}
// Nối lại được: gửi lần lượt. Gọi từ nhánh `hello` chứ không từ onopen - hello mới là lúc
// server đã dựng xong phiên và sẵn sàng nhận tin.
function guiTinDutMang() {
  clearTimeout(_tinDutMangTimer); _tinDutMangTimer = null;
  const ds = _tinDutMang; _tinDutMang = [];
  if (!ds.length) return;
  hideActivity();
  const epoch = _sendEpoch;
  ds.forEach((t, i) => setTimeout(() => { if (epoch === _sendEpoch) sendMessage(t); }, i * 150));
}
// Chờ mãi không nối lại: trả chữ về ô nhập, nói thẳng là chưa gửi được.
function traTinDutMang() {
  clearTimeout(_tinDutMangTimer); _tinDutMangTimer = null;
  const ds = _tinDutMang; _tinDutMang = [];
  if (!ds.length) return;
  const con = chatInput.value.trim();
  chatInput.value = ds.concat(con ? [con] : []).join("\n");
  chatInput.style.height = "auto";
  chatInput.style.height = Math.min(chatInput.scrollHeight, 200) + "px";
  showActivity(Icons.warn(window.t("app.ws_tra_tin")), true);
}

// ---- Messages sent but not yet confirmed by the server (owner, 06/11/2026) ----
// "On the phone I type, press Enter, it spins, I swipe to another app and when I come back the whole exchange is
// gone, not even in History. Sometimes, not always." A phone often lets the socket die in the background while the
// page still sees it as OPEN, so ws.send() threw nothing and the message went nowhere. The spinner was local, the
// server never got the message, and the resync on return redrew the chat from the server without it.
// Now every typed message carries `client_msg_id` and stays here until the server answers `chat_ack`. No ack within
// ACK_WAIT_MS means the socket is dead: drop it, and the next `hello` sends what is left again. The server stores
// the id with the message, so a resend of a message it did get is answered with an ack and never runs twice.
const ACK_WAIT_MS = 15000, UNACKED_TTL_MS = 30 * 60 * 1000;
// Sockets a message may go out on without an ack before it goes back to the input box. Without a cap, a message the
// server fails on every time (a bug, a broken disk) was resent on every reconnect, forever (users, 07/11/2026).
const MAX_RESENDS = 3;
function _saveUnacked() {
  try {
    if (typeof window !== "undefined" && window.JavisChatCache && window.JavisChatCache.left()) return;   // signed out since this page loaded: keep nothing
    const persist = _unacked.filter(u => u.payload?.execution?.effective_target !== "cloud");
    if (persist.length) localStorage.setItem(UNACKED_KEY, JSON.stringify(persist.slice(-10)));
    else localStorage.removeItem(UNACKED_KEY);
  } catch (e) {}
}
function _trackUnacked(sid, msg, atts, payload) {
  _unacked.push({ id: payload.client_msg_id, sid, msg, atts, payload, at: Date.now(), sentAt: 0, who: _copyOwner() });
  if (_unacked.length > 10) _unacked.shift();
  _saveUnacked();
}
function _dropUnacked(id) {
  const n = _unacked.length;
  _unacked = _unacked.filter(u => u.id !== id);
  if (_unacked.length !== n) _saveUnacked();
}
function _sendUnacked(u) {
  u.sentAt = Date.now();
  u.tries = (u.tries || 0) + 1;
  _saveUnacked();
  const sock = ws;
  try { sock.send(JSON.stringify(u.payload)); } catch (e) {}
  setTimeout(() => {
    if (!_unacked.some(x => x.id === u.id)) return;
    // Hidden page: timers are throttled and the phone may be asleep, _resumeSauNgu checks again on return.
    if (sock === ws && ws.readyState === WebSocket.OPEN && !document.hidden) _dropDeadSocket();
  }, ACK_WAIT_MS);
}
// A message waiting longer than ACK_WAIT_MS on the open socket: that socket is dead whatever readyState says.
function _unackedOverdue() {
  const now = Date.now();
  return _unacked.some(u => u.sentAt && now - u.sentAt > ACK_WAIT_MS);
}
// From `hello`: the new socket sends again whatever the old one may have lost. Too old (the owner may have moved on)
// goes back to the input box instead of running on its own.
function _resendUnacked() {
  if (!_unacked.length || !(ws && ws.readyState === WebSocket.OPEN)) return;   // held: the next hello sends them
  const now = Date.now();
  const stale = _unacked.filter(u => now - u.at > UNACKED_TTL_MS);
  if (stale.length) {
    _unacked = _unacked.filter(u => now - u.at <= UNACKED_TTL_MS);
    _saveUnacked();
    const mine = stale.filter(u => u.sid === savedSessionId).map(u => u.msg);
    if (mine.length && !chatInput.value.trim()) {
      chatInput.value = mine.join("\n");
      ghiChuThoang(window.t("app.ws_tra_tin"));
    }
  }
  const failed = _unacked.filter(u => u.tries >= MAX_RESENDS);
  if (failed.length) {
    _unacked = _unacked.filter(u => !(u.tries >= MAX_RESENDS));
    _saveUnacked();
    const mine = failed.filter(u => u.sid === savedSessionId).map(u => u.msg);
    if (mine.length && !chatInput.value.trim()) chatInput.value = mine.join("\n");
    if (mine.length) ghiChuThoang(window.t("app.ws_tin_loi"));
  }
  _unacked.forEach(u => {
    if (!(turns[u.sid] && turns[u.sid].running)) {
      turns[u.sid] = { text: "", bubble: null, spoke: false, running: true,
                       id: Number(u.payload.voice_turn_id) || ++_luotSeq };
    }
    setSessionRunning(u.sid, true);
    _sendUnacked(u);
  });
}
function _onChatAck(d) {
  const waiting = _unacked.find(u => u.id === d.client_msg_id);
  if (waiting && (waiting.payload?.execution || d.execution_error)) {
    window.JavisExecution?.release(d.session_id, d.execution_error);
    // Show the new cloud chat in history while its first turn is still running.
    const pick = waiting.payload?.execution;
    if (!d.rejected && pick?.effective_target === "cloud" && !pick.locked_at) window.JavisChatSide?.refresh?.();
    if (d.rejected) {
      const rejected = turns[d.session_id];
      if (rejected?.restoreExecution) { rejected.executionRejected = true; rejected.restoreExecution(); }
      else keepUnsentDraft(d.session_id, waiting.payload.brain, waiting.msg, waiting.atts, false);
    } else if (turns[d.session_id]) delete turns[d.session_id].restoreExecution;
  }
  _dropUnacked(d.client_msg_id);
  if (d.rejected && d.code === "other_account") {
    // Typed into another account's chat (a tab from before 2026-12-31): the words and files go back to the input box,
    // in front of anything typed since. When another chat is on screen by now, a line says why they are here.
    if (d.session_id === savedSessionId) { _leaveOthersChat(d.session_id, d.account); runActions(turn.turnDone()); }
    else ghiChuThoang(_othersChatText(d.account));
    if (waiting && !turns[d.session_id]?.executionRejected) {   // else restoreExecution has put them back already
      chatInput.value = [waiting.msg, chatInput.value.trim()].filter(Boolean).join("\n");
      pendingAttachments = (waiting.atts || []).concat(pendingAttachments);
      renderChips();
    }
    return;
  }
  if (!d.dup || d.running) return;
  // The server already had this message and its turn ended while the socket was down: close the turn here and load
  // the stored answer.
  const sid = d.session_id;
  if (!sid || !(turns[sid] && turns[sid].running)) return;
  handleMessage({ type: "turn_done", session_id: sid });
  if (sid === savedSessionId) openStoredSession(sid);
}
// Messages still waiting for this chat, drawn under what the server returned, so a resync while one is in flight
// does not wipe it off the screen. `ds`: the stored messages just drawn.
function _drawUnacked(id, ds) {
  const recent = (ds || []).slice(-6).filter(m => m.role === "user").map(m => _chuanTinSo(chuNguoiGo(m.content || "")));
  _unacked.forEach(u => {
    if (u.sid !== id || recent.includes(_chuanTinSo(u.msg))) return;
    appendUserMessage(u.msg, u.atts || [], u.at);
    convo.push({ role: "user", text: u.msg, atts: u.atts || [], ts: u.at });
  });
}

// Phiên cộng sự (agent:/workflow:) -> phiên Trò chuyện đã GỌI nó bằng lệnh "/". Sống trong
// bộ nhớ trang: tải lại trang là quên, và như vậy là đúng - lúc đó người dùng không còn đang
// theo dõi cuộc gọi ấy nữa.
const _gocCongSu = {};
// Đang nạp lại danh sách lệnh "/" trước khi gửi một tin (xem sendMessage).
let _choNapLenh = null;
// The partners page's code (workspace.js, a lazy file) is on its way for a "/agent" or "/workflow" command.
let _partnerCodeLoad = null;

// A failed initial save may leave no server row to reopen from History.
// Offer recovery in this tab without putting a private draft into a different chat.
function keepUnsentDraft(sid, brain, msg, atts, firstMessage) {
  const notice = document.createElement("div");
  notice.className = "msg msg-ghichu msg-open-notice";
  notice.setAttribute("role", "status");
  notice.textContent = window.t("mpick.unsent");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "older-btn";
  button.textContent = window.t("mpick.restore");
  notice.appendChild(button);
  const show = () => {
    if (currentBrainPath() === brain && !notice.isConnected) { chatAppend(notice); scrollBottom(); }
  };
  button.onclick = async () => {
    if (currentBrainPath() !== brain) return;
    if (chatInput.value || pendingAttachments.length) {
      ghiChuThoang(window.t("mpick.clear_first"));
      return;
    }
    if (savedSessionId !== sid) await openStoredSession(sid, null, {empty: firstMessage});
    if (savedSessionId !== sid || currentBrainPath() !== brain || chatInput.value || pendingAttachments.length) return;
    window.removeEventListener("javis:sessions-changed", show);
    notice.remove();
    chatInput.value = msg;
    pendingAttachments = atts;
    renderChips();
    chatInput.focus();
  };
  window.addEventListener("javis:sessions-changed", show);
  show();
}

// `opts.wfRun`: tin này đến từ nút CHẠY của trang Cộng sự. Server dùng cờ đó để không
// đoán lại ý người dùng (xem workflow_chat.quyet_dinh_luot): bấm đúng nút Chạy thì chạy,
// dù câu trong ô nhập có nghe như đang nói về chính quy trình.
function sendMessage(text, opts) {
  if (window.JavisWorkspace && !window.JavisWorkspace.canSend()) return;
  try { dropSuggest(); } catch (e) {}   // a suggestion belongs to the reply it followed
  let msg = (text || chatInput.value).trim();
  // Lệnh / : session-command chạy tại chỗ; skill-command bung thành lời gọi skill.
  // `opts.prefix` = tin do lệnh /plan, /goal (hoặc vòng tự động của /goal) gửi: khối chỉ dẫn đã
  // dựng sẵn, và nội dung `msg` là câu người dùng nên KHÔNG được route lại (câu có thể tình cờ
  // bắt đầu bằng "/").
  const _slash = (opts && opts.prefix) ? { type: "prefix", prefix: opts.prefix, message: msg }
    : (window.JavisSlash && msg) ? window.JavisSlash.route(msg) : { type: "passthrough" };
  // Tin có "/ten" giữa câu mà danh sách skill/agent/workflow trang đang nhớ chưa có (vừa cài giữa cuộc trò
  // chuyện): nạp lại danh sách MỘT lần rồi định tuyến lại, thay vì lặng lẽ gửi như chat thường. Chủ repo báo
  // 19/11/2026: cài giữa chừng thì không gọi được, chỉ gõ ở đầu tin mới ăn.
  if (_slash.type === "passthrough" && !(opts && (opts.prefix || opts._lenhMoi)) && window.JavisSlash
      && window.JavisSlash.lamMoi && window.JavisSlash.coLenhLa(msg)) {
    if (_choNapLenh) return;   // Enter lần nữa trong lúc đang nạp: tin đầu sẽ đi, không gửi đôi
    const o = Object.assign({}, opts || {}, { _lenhMoi: true });
    const tiep = () => { _choNapLenh = null; sendMessage(msg, o); };
    _choNapLenh = Promise.resolve(window.JavisSlash.lamMoi()).then(tiep, tiep);
    return;
  }
  if (_slash.type === "system") {
    // Lệnh hệ thống (chat-lenh.js): tự xử lý tại chỗ, không gửi gì cho model. /plan và /goal thì
    // tự gọi lại sendMessage với `opts.prefix` sau khi xin khối chỉ dẫn từ máy chủ.
    chatInput.value = ""; chatInput.style.height = "auto";
    if (window.JavisLenh) window.JavisLenh.chay(_slash.cmd, _slash.arg);
    return;
  }
  if (_slash.type === "agent" || _slash.type === "workflow") {
    // 2026-11-23: workspace.js is a lazy file. Not there yet: load its group first, then open the partner below.
    // A second Enter while it loads opens nothing twice.
    if (!window.JavisWorkspace && (!window.JavisNapCham || _partnerCodeLoad)) return;
    // Khung chat NGƯỜI DÙNG đang đứng lúc gõ lệnh. Gõ "/quy-trinh" là trang nhảy hẳn sang
    // Cộng sự, việc chạy ở đó, và khung Trò chuyện vừa rời đi không bao giờ biết kết quả ra
    // sao - đúng chỗ chủ dự án thấy vô lý. Nhớ lại nguồn rồi gửi kèm mỗi tin, để server đẩy
    // kết quả NGƯỢC về đây kèm link mở lại cuộc hội thoại đã làm việc đó.
    const goc = savedSessionId;
    const openPartner = () => (window.JavisWorkspace ? window.JavisWorkspace.openCommand(_slash.type, _slash.slug) : false);
    const loaded = () => { _partnerCodeLoad = null; return openPartner(); };
    const opening = window.JavisWorkspace ? openPartner()
      : (_partnerCodeLoad = window.JavisNapCham.cho("congviec").then(loaded, loaded));
    Promise.resolve(opening).then(function (opened) {
      if (!opened) return;
      if (goc && savedSessionId && savedSessionId !== goc) _gocCongSu[savedSessionId] = goc;
      chatInput.value = _slash.message || "";
      if (_slash.message) sendMessage(_slash.message);
      else chatInput.focus();
    });
    return;
  }
  if (_slash.type === "session") {
    chatInput.value = ""; chatInput.style.height = "auto";
    if (_slash.cmd === "stop") { try { stopCurrent(); } catch (e) {} }
    else { try { newChat(); } catch (e) {} }   // new | reset -> hội thoại mới trên web
    return;
  }
  if (!ws || ws.readyState !== WebSocket.OPEN) { if(opts && opts.adaptive){chatInput.value=msg;ghiChuThoang(window.t("app.ws_mat_ket_noi"));return;} giuTinKhiDutMang(msg); return; }
  // File còn ĐANG TẢI LÊN thì đợi nó xong rồi gửi, KHÔNG gửi thiếu. Trước đây dòng lọc
  // `a.path` bên dưới lặng lẽ bỏ file chưa tải xong: dán ảnh hay một đoạn văn dài rồi gõ câu
  // hỏi và Enter ngay là tin bay đi tay không, bong bóng không có ảnh, Javis cũng không nhận
  // được file - đúng lỗi chủ repo báo 2026-09-10. Chip trên thanh đính kèm vẫn hiện "đang
  // tải..." nên người dùng thấy vì sao tin chưa đi.
  const dangTai = pendingAttachments.filter(a => a.uploading);
  if (dangTai.length) {
    if (!_choTaiLen) {
      showActivity(escapeHtml(window.t("app.att_wait_send")));
      const epoch = _sendEpoch;
      _choTaiLen = Promise.all(dangTai.map(a => a.xong || Promise.resolve())).then(() => {
        if (epoch !== _sendEpoch) return;
        _choTaiLen = null;
        const _t = savedSessionId && turns[savedSessionId];
        if (!(_t && _t.running)) hideActivity();
        sendMessage(text, opts);
      });
    }
    return;
  }
  // File tải lên HỎNG cũng không được lặng lẽ bỏ qua: chip đã ghi lý do, thêm một dòng nói
  // thẳng để người dùng gỡ file lỗi hoặc thử lại, rồi mới gửi.
  if (pendingAttachments.some(a => !a.uploading && !a.path)) {
    attachNote = window.t("app.att_failed_send");
    renderChips();
    return;
  }
  const atts = pendingAttachments.filter(a => a.path);
  if (!msg && atts.length === 0) return;
  // A follow-up cannot steer a turn the server hasn't received.
  if (!_tuGiong && !handsFree && savedSessionId && turns[savedSessionId]?.cancelPending) {
    ghiChuThoang(window.t("mpick.saving"));
    return;
  }
  // Trích dẫn (0.171.0): đoạn trích đứng ở đầu tin dạng "> ...", là một phần chữ của tin. Chỉ gắn vào
  // tin thường, không gắn vào lệnh "/" và lượt tự động, rồi xoá chip để tin sau không mang theo nữa.
  if (_quote && window.JavisQuote && _slash.type === "passthrough" && !(opts && opts.adaptive)) {
    msg = window.JavisQuote.ghep(_quote.text, msg);
    _quote = null;
    renderChips();
  }
  // Only uploads staged by this composer can go to the Cloud. voiceMode is the saved call engine, not a call.
  const cloudRefusal = atts.some(a => !a.name || !a.url?.startsWith("/upload/raw?name=")) ? "context" : _tuGiong || handsFree ? "voice"
    : _slash.type !== "passthrough" ? "command" : "";
  const toCloud = window.JavisExecution?.more(cloudRefusal, msg, turns[savedSessionId]);
  if (toCloud) guiBoSung(msg, atts, false, toCloud);
  if (toCloud || toCloud === false) return;
  const skippedRepo = window.JavisExecution?.skipped();
  const execution = window.JavisExecution?.beforeSend(cloudRefusal,
    savedSessionId && turns[savedSessionId]?.running, msg);
  if (execution === false) return;
  const firstMessage = !savedSessionId;
  let modelSaved = true, modelClaim;
  if (!savedSessionId) {
    savedSessionId = newSid();                           // hội thoại mới → mint id để định tuyến
    // Claim the project before sending so its instructions and repositories apply to turn one.
    let _projClaim = null;
    try { if (window.JavisProjects) _projClaim = window.JavisProjects.claim(savedSessionId) || null; } catch (e) {}
    try { if (window.JavisModelBar) modelClaim = window.JavisModelBar.claimPending(savedSessionId); } catch (e) { modelSaved = false; }
    try { if (window.JavisPinnedFolder) _pinWait = window.JavisPinnedFolder.claimPending(savedSessionId); } catch (e) {}
    // Claim repositories after the folder pin. Both rewrite the folder list.
    try {
      if (!execution && window.JavisGithubRepos) {
        const _sidNew = savedSessionId;
        _pinWait = (_pinWait || Promise.resolve()).then(() => window.JavisGithubRepos.claimPending(_sidNew), () => window.JavisGithubRepos.claimPending(_sidNew));
      }
    } catch (e) {}
    if (_projClaim && _projClaim.then) {
      const _before = _pinWait || Promise.resolve();
      _pinWait = Promise.all([_before.catch(() => {}), _projClaim.catch(() => {})]);
    }
  } else if (window.JavisModelBar && window.JavisModelBar.pendingSave) {
    modelClaim = window.JavisModelBar.pendingSave(savedSessionId);
  }
  const sid = savedSessionId;
  // Phiên đang trả lời thì không gửi chồng lượt. NHƯNG tin từ MIC (hay gõ trong lúc rảnh tay)
  // là người dùng CHEN NGANG: họ vừa cắt lời Javis rồi nói câu mới, nên câu mới phải thắng -
  // dừng lượt cũ rồi gửi. Nuốt lặng như trước là kẹt cứng: đạo diễn đã bật `processing` trong
  // endpoint() TRƯỚC khi gọi vào đây, mà lượt bị nuốt thì không bao giờ có turn_done để hạ nó,
  // nên orb đứng mãi ở "đang suy nghĩ" và người dùng không thấy tin mình vừa nói ở đâu cả.
  if ((turns[sid] && turns[sid].running) || (opts && opts.adaptive && _luotDaDung[sid]!=null)) {
    // 0.206.0 (owner, 17/10/2026: "like Claude Code, type and send more while it works"): typed text goes to the
    // running turn. It reads it at its next step, or it runs right after the turn (server steer_inbox.py).
    // 2026-11-16 (owner): a /goal round is no longer stopped either. The message is a goal steer: the round reads it
    // at its next step, and the goal keeps it for every later round (chat-lenh.js gopBoSung), so the goal goes on and
    // adjusts to it instead of pausing.
    if (!(_tuGiong || handsFree)) {
      const _goal = !!(window.JavisLenh && window.JavisLenh.dangCoMucTieu());
      if (guiBoSung(msg, atts, _goal) && _goal) { try { window.JavisLenh.gopBoSung(sid, msg); } catch (e) {} }
      return;
    }
    // Đang gọi (0.65.28): KHÔNG dừng lượt đang chạy. Câu mới xếp hàng, gửi khi lượt cũ xong và
    // loa đọc xong. Chủ dự án báo 02/10: nói chen một câu là "Đã dừng lượt này", mô hình bị
    // cắt liên tục nên không liền mạch; cuộc gọi chỉ được dừng khi bấm lại nút mic.
    if (handsFree) { xepCauChoLuot(msg, opts); return; }
    stopCurrent();
    datTinCho(msg, opts);   // gửi khi lượt cũ dừng HẲN, không gửi ngay (xem chú thích ở datTinCho)
    return;
  }
  // Đang BUNG NÃO toàn màn (mobile) mà gửi tin thì thu lại: ở trạng thái đó khung chat bị
  // ẩn hẳn, không thu thì người dùng gõ xong không thấy câu trả lời hiện ở đâu cả. Bấm hộ
  // đúng cái nút để đi chung một đường (đổi aria + canh lại khung đồ thị).
  if (document.body.classList.contains("brain-max")) {
    try { document.getElementById("brainMaxBtn").click(); } catch (e) {}
  }
  voice.stopSpeaking();
  cum.reset();
  ketThucTheoLoi(false);       // bong bóng trước vẽ đủ
  voice.resetSpokenWords();    // lượt mới đếm từ đã đọc lại từ 0
  nhapGiong("");               // bong bóng nháp (chữ đang nghe) nhường chỗ cho tin thật
  // Voice V3: đang ở phiên Live mà GÕ chữ thì đẩy thẳng vào phiên Live (cùng một cuộc nói
  // chuyện, Javis đáp bằng giọng), không mở lượt chat riêng. Có file đính kèm thì đi đường thường.
  if (voiceMode === "live" && !atts.length && window.JavisVoiceLive && window.JavisVoiceLive.isOn()) {
    chatInput.value = ""; chatInput.style.height = "auto";
    appendUserMessage(msg, []);
    recordTurn("user", msg, []);
    window.JavisVoiceLive.sendText(msg);
    return;
  }
  // 0.236.0: có file thì cũng KHÔNG mở lượt chat thường. Trước đây lượt chat đọc ảnh và đọc ra
  // loa bằng giọng Edge, trong khi model Live nghe "xem ảnh này" lại giao chính ảnh đó cho
  // ask_javis: hai lượt bộ não, hai giọng chồng nhau. Nay gửi khung "ask" để server chạy MỘT lượt
  // và model Live đọc kết quả; socket chưa mở thì mới rơi về đường thường.
  if (voiceMode === "live" && atts.length && _slash.type === "passthrough"
      && window.JavisVoiceLive && window.JavisVoiceLive.isOn() && window.JavisVoiceLive.ask) {
    const liveMsg = boiNguCanh(tinDocFile(atts, msg), true);
    if (window.JavisVoiceLive.ask(liveMsg, msg, atts.map(a => a.name))) {
      chatInput.value = ""; chatInput.style.height = "auto";
      appendUserMessage(msg, atts);
      recordTurn("user", msg, atts.map(a => ({ name: a.name, kind: a.kind, url: a.url || "" })));
      clearAttachments();
      return;
    }
  }
  window.JavisAsk.freezeAll();   // trả lời rồi thì chip của lượt trước hết bấm được
  // 0.173.1: an automatic /goal round (block carries JAVIS_GOAL_ROUND) is drawn as the collapsible round line.
  const _goalRound = (_slash.type === "prefix" && window.JavisLenh && window.JavisLenh.docVong)
    ? window.JavisLenh.docVong(_slash.prefix) : null;
  const userElement = _goalRound ? appendGoalRound(_goalRound, true) : appendUserMessage(msg, atts);
  // /goal đang chạy: tin do vòng tự động gửi thì gắn nó vào phiên này; tin người dùng tự gõ thì gộp vào
  // mục tiêu (2026-11-16: không tạm dừng nữa), vòng sau đi ngay sau lượt của tin này.
  try {
    if (window.JavisLenh) {
      if (_slash.type === "prefix") window.JavisLenh.daGui(sid, opts);
      else window.JavisLenh.chenNgang(sid, msg);
    }
  } catch (e) {}
  // Keep upload URLs for previews after reload.
  const draftTurn = recordTurn("user", msg, atts.map(a => ({ name: a.name, kind: a.kind, url: a.url || "" })));
  if (_pinWait || modelClaim || execution) {
    draftTurn.unsent = atts.map(({name, kind, path, url, size, sources, attachments}) =>
      ({name, kind, path, url, size, sources, attachments}));
    persistSession();
  }
  if (_goalRound) { convo[convo.length - 1].goalRound = _goalRound; persistSession(); }

  // Soạn message gửi Javis (kèm đường dẫn file trong Sources)
  const _isSkill = _slash.type === "skill";
  // Keep /plan and /goal instructions ahead of all other context.
  const _isPrefix = _slash.type === "prefix";
  const _than = _isPrefix ? _slash.prefix + _slash.message : msg;
  let outMsg = _isSkill ? _slash.message : _than;
  if (execution?.effective_target === "cloud" && atts.length) {
    outMsg = msg || window.t("execution.readUploads");
  } else if (atts.length) {
    const lines = atts.map(a => `- ${a.path}`).join("\n");
    const src = (atts.find(a => a.sources) || {}).sources || "", attDir = (atts.find(a => a.attachments) || {}).attachments || "";
    if (_isSkill) {
      // Với lệnh skill (vd /notes): đưa path như dữ liệu, để chính skill quyết định lưu.
      outMsg = `[File đính kèm (đường dẫn), Sources="${src}", Attachments="${attDir}":\n${lines}]\n\n${_slash.message}`;
    } else {
      outMsg = tinDocFile(atts, _than);
    }
  }
  // Attach pinned files and UI context every turn. Voice context also applies to hands-free typing.
  if (execution?.effective_target !== "cloud") outMsg = boiNguCanh(outMsg, _tuGiong || handsFree);

  chatInput.value = ""; chatInput.style.height = "auto";
  clearAttachments();
  turns[sid] = { text: "", bubble: null, spoke: false, running: true, id: ++_luotSeq };
  setSessionRunning(sid, true);
  runActions(turn.turnStart());
  showActivity(window.t("app.act_thinking"));   // hiện NGAY trong khung chat, không đợi server báo
  syncActiveUI();
  try { if (window.JavisModelBar) window.JavisModelBar.noteStamped(sid); } catch (e) {}
  // Both microphone and hands-free typed input use voice routing. Only the first partner turn carries origin_chat.
  // A cloud thread has no access to the local chat that opened this assistant.
  const _goc = execution?.effective_target === "cloud" ? "" : _gocCongSu[sid] || "";
  delete _gocCongSu[sid];
  const adaptiveMeta = adaptiveCapable && opts && opts.adaptive;
  const payload = { message: outMsg, voice_text: adaptiveMeta ? msg : undefined, brain: currentBrainPath(), session_id: sid,
                          voice: _tuGiong || handsFree, origin_chat: _goc,
                          voice_input: _tuGiong, voice_turn_id: String(turns[sid].id),
                          wf_run: !!(opts && opts.wfRun), ...(adaptiveMeta || {}) };
  if (skippedRepo) payload.execution_skip = skippedRepo;
  const sendingTurn = turns[sid];
  let cancelled = false;
  if (modelClaim) {
    _pinWait = Promise.all([Promise.resolve(_pinWait).catch(() => {}),
      modelClaim.then(ok => { modelSaved = ok; }, () => { modelSaved = false; })]);
  }
  if (execution) {
    _pinWait = Promise.resolve(_pinWait).then(async () => {
      if (cancelled || !modelSaved || sid !== savedSessionId) { modelSaved = false; return; }
      const uploads = execution.effective_target !== "cloud" ? [] : execution.provider === "anthropic-cli"
        ? await window.JavisUpload.fit(atts, payload.brain) : atts.map(a => a.name);
      payload.execution = await window.JavisExecution.claim(sid, execution);
      if (execution.effective_target === "cloud") {
        payload.execution_text = outMsg;
        if (uploads.length) payload.execution_uploads = uploads;
      }
    }).catch(e => {
      modelSaved = false; sendingTurn.executionRejected = true;
      window.JavisExecution.release(sid, e.message);
    });
  }
  if (execution || firstMessage) {
    sendingTurn.restoreExecution = () => {
      if (restoreDraft()) {
        chatInput.value = chatInput.value ? msg + "\n" + chatInput.value : msg;
        runActions(turn.turnDone()); syncActiveUI();
      }
    };
  }
  const restoreDraft = () => {
    if (execution && !sendingTurn.executionRejected) window.JavisExecution.release(sid);
    if (cancelled || turns[sid] !== sendingTurn) return false;
    delete sendingTurn.cancelPending;
    sendingTurn.running = false;
    setSessionRunning(sid, false);
    if (savedSessionId !== sid) {
      keepUnsentDraft(sid, payload.brain, msg, atts, firstMessage);
      return false;
    }
    hideActivity();
    // The optimistic bubble has no server copy. Restore it only as a draft.
    if (userElement) userElement.remove();
    const index = convo.indexOf(draftTurn);
    if (index !== -1) { convo.splice(index, 1); persistSession(); }
    pendingAttachments = atts.concat(pendingAttachments); renderChips();
    if (!modelSaved) notifySessions();
    return true;
  };
  if (_pinWait) sendingTurn.cancelPending = () => {
    if (restoreDraft()) chatInput.value = chatInput.value ? msg + "\n" + chatInput.value : msg;
    cancelled = true;
    delete sendingTurn.cancelPending;
  };
  const _send = () => {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      if (!restoreDraft()) return;
      if (chatInput.value) chatInput.value = msg + "\n" + chatInput.value;
      else chatInput.value = msg;
      runActions(turn.turnDone()); syncActiveUI();
      ghiChuThoang(window.t("app.ws_mat_ket_noi"));
      return;
    }
    delete sendingTurn.cancelPending;
    if (cancelled || turns[sid] !== sendingTurn) return;
    if (!modelSaved) {
      if (!restoreDraft()) return;
      chatInput.value = chatInput.value ? msg + "\n" + chatInput.value : msg;
      runActions(turn.turnDone()); syncActiveUI();
      ghiChuThoang(window.t("mpick.save_failed"));
      return;
    }
    if (draftTurn.unsent) {
      delete draftTurn.unsent;
      if (savedSessionId === sid) persistSession();
    }
    // Only queue for reconnect once the model is saved. A socket opening
    // during the POST must not start this turn with the default model.
    if (!adaptiveMeta) {
      payload.client_msg_id = newSid();
      // With its path: a refused message hands its files back to the input box, and a file without one cannot be sent.
      _trackUnacked(sid, msg, atts.map(({ name, kind, path, url, size, sources, attachments }) =>
        ({ name, kind, path, url: url || "", size, sources, attachments })), payload);
      _sendUnacked(_unacked[_unacked.length - 1]);
      return;
    }
    if(adaptiveMeta) { adaptiveCurrent.set(sid,adaptiveMeta.utterance_id);adaptiveOutbox.set(adaptiveMeta.utterance_id,{payload,element:userElement,since:performance.now()}); }
    try { ws.send(JSON.stringify(payload)); } catch (e) {}
  };
  const _w = _pinWait; _pinWait = null;
  if (_w) _w.then(_send, _send); else _send();
  _tuGiong = false;
}
// Khối "[File đính kèm để ĐỌC ...]" đứng trước câu người dùng gõ. Dùng chung cho lượt chat thường
// và tin có file gửi lúc đang gọi Live (0.236.0), để F5 dựng lại bong bóng ảnh y như nhau.
function tinDocFile(atts, than) {
  const lines = atts.map(a => `- ${a.path}`).join("\n");
  const src = (atts.find(a => a.sources) || {}).sources || "", attDir = (atts.find(a => a.attachments) || {}).attachments || "";
  const ctx =
    `[File đính kèm để ĐỌC (đường dẫn):\n${lines}\n` +
    `Mặc định: chỉ đọc file rồi trả lời, KHÔNG tự lưu đi đâu.\n` +
    `CHỈ khi user yêu cầu rõ (vd "lưu vào source", "ingest", "ghi vào second brain") thì mới: ` +
    `chuyển thành .md (ảnh thì đọc hiểu + mô tả) lưu vào Sources="${src}" (ảnh gốc chuyển vào Attachments="${attDir}"), kèm frontmatter source.]`;
  return than
    ? `${ctx}\n\n${than}`
    : `${ctx}\n\nHãy đọc (các) file trên và phản hồi / tóm tắt nội dung chính.`;
}
// Ngữ cảnh giao diện (trang, đoạn bôi đen, câu bị ngắt lời) rồi file đang ghim, bọc NGOÀI tin.
// Thứ tự này chuNguoiGo gỡ ngược lại được, nên bong bóng vẫn chỉ hiện đúng câu người dùng gõ.
function boiNguCanh(outMsg, voice) {
  try {
    const ctxUi = window.JavisUiContext ? window.JavisUiContext.build({
      page: nguCanhTrang(), selection: nguCanhChon(), interruptedAt: _ngatLoiTai, voice: voice,
    }) : "";
    if (ctxUi) outMsg = `${ctxUi}\n\n${outMsg}`;
  } catch (e) {}
  _ngatLoiTai = "";
  if (pinnedNote) {
    outMsg = `[FILE ĐANG MỞ trong trình sửa của Javis: ${pinnedNote.abs}\n`
      + `Đây là file người dùng ĐANG LÀM VIỆC TRÊN ĐÓ - coi như đầu vào của cuộc trò chuyện này. `
      + `Đọc nó trước khi trả lời. Khi được yêu cầu sửa/viết thêm/dọn lại mà không nói rõ file nào `
      + `thì ghi thẳng vào chính file này.]\n\n${outMsg}`;
  }
  return outMsg;
}
// Trang đang mở và đoạn đang bôi đen, cho khối NGỮ CẢNH GIAO DIỆN. Chọn trong ô nhập chat thì
// không tính (đó là câu đang gõ, không phải thứ đang nhìn).
function nguCanhTrang() {
  try { return (window.Alpine && Alpine.store("nav") && Alpine.store("nav").active) || ""; } catch (e) { return ""; }
}
function nguCanhChon() {
  try {
    const sel = window.getSelection ? window.getSelection() : null;
    if (!sel || sel.isCollapsed) return "";
    const node = sel.anchorNode && (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement);
    if (node && node.closest && node.closest("#chatInput, .chat-input, .msg-user")) return "";
    return String(sel.toString() || "").trim();
  } catch (e) { return ""; }
}
// Chip lựa chọn (chat-ask.js) gửi đáp án qua đây: bấm chip = y như người dùng gõ tay nhãn đó.
window.JavisSend = sendMessage;
// Cầu nối cho chat-lenh.js (lệnh "/" hệ thống). Chỉ lộ đúng những gì lệnh cần, không lộ trạng
// thái nội bộ: ghi chú lên khung chat, đọc phiên/brain đang mở, gửi một tin, đọc câu người dùng
// gõ gần nhất, và làm sạch khối ngữ cảnh khỏi tin người dùng khi xuất hội thoại.
window.JavisChatApi = {
  note: appendLenhReply,
  sid: () => savedSessionId,
  brain: () => currentBrainPath(),
  send: sendMessage,
  lastUserText: lastUserText,
  dangChay: (sid) => !!(sid && turns[sid] && turns[sid].running),
  sach: chuNguoiGo,
};
// Is the socket up? Pages that wait for pushed events (the inbox) poll when it is not. JavisWsSend: true = sent.
window.JavisWsOpen = function () { return !!ws && ws.readyState === WebSocket.OPEN; };
window.JavisWsSend = function (obj) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return false;
  try { ws.send(JSON.stringify(obj)); return true; } catch (e) { return false; }
};

// ============================================
// Lưu / khôi phục phiên
// ============================================
function persistSession() {
  try {
    // This browser signed out after the page loaded (chat-cache.js, "Leaving"): a message that still arrives here,
    // in this tab before it reloads or in another tab, must not put the chat back.
    if (typeof window !== "undefined" && window.JavisChatCache && window.JavisChatCache.left()) return;
    localStorage.setItem(SESSION_KEY, JSON.stringify({
      convo: convo.slice(-200),
      sessionId: savedSessionId,
      // Brain của phiên đang mở. Ảnh trong tin nhắn là đường dẫn TƯƠNG ĐỐI nên phải biết
      // gốc là brain nào; thiếu nó thì F5 xong đổi brain là ảnh cũ tro sai chỗ rồi 404.
      brain: (typeof currentBrainPath === "function" ? currentBrainPath() : ""),
      // Con trỏ tin cũ, để F5 xong vẫn cuộn lên đọc tiếp được. CHỈ lưu khi convo chưa bị
      // slice(-200) ở trên cắt bớt: bị cắt thì con trỏ trỏ vào tin đã rụng khỏi khung, lượt
      // tải sau sẽ chừa ra một lỗ hổng giữa cuộc mà không ai thấy.
      tinCu: (_tinCu && convo.length <= 200) ? _tinCu : null,
      savedAt: Date.now(),
      who: _copyOwner(),
    }));
  } catch (e) {}
}
// Thay chữ của tin NGƯỜI DÙNG cuối cùng bằng câu đã diễn giải (sự kiện user_text), cả trên
// bong bóng lẫn trong convo để F5 còn đúng. `raw` là chữ thô của máy nghe: CHỈ dùng để nhận
// đúng bong bóng, KHÔNG hiện ra. Chủ dự án 27/09: dòng "Máy nghe: ..." nhỏ bên dưới không
// cần, bong bóng chỉ hiện câu đã nhận diện (bản 0.59.25 tới 0.64.67 có hiện).
function capNhatTinNguoiDung(text, raw) {
  if (!text || !text.trim()) return;
  const lastUser = [...convo].reverse().find(m => m.role === "user");
  if (raw && (!lastUser || lastUser.text.trim() !== raw.trim())) return;
  const nodes = chatArea.querySelectorAll(".msg-user:not(.msg-nhap-giong)");
  const div = nodes[nodes.length - 1];
  if (div) {
    div.dataset.text = text;
    const u = div.querySelector(".utext");
    if (u) u.textContent = text;
  }
  for (let i = convo.length - 1; i >= 0; i--) {
    if (convo[i].role === "user") { convo[i].text = text; break; }
  }
  persistSession();
}
// Gỡ bong bóng NGƯỜI DÙNG cuối cùng khỏi khung chat và khỏi convo (cửa tạp âm). Server đã xoá
// tin khỏi kho phiên, đây là bản sao phía trình duyệt: không gỡ thì phải F5 mới sạch, còn màn
// hình đang mở vẫn trơ đoạn tạp âm ra đó.
function goTinNguoiDungCuoi(raw) {
  const lastUser = [...convo].reverse().find(m => m.role === "user");
  if (raw && (!lastUser || lastUser.text.trim() !== raw.trim())) return false;
  const nodes = chatArea.querySelectorAll(".msg-user:not(.msg-nhap-giong)");
  const div = nodes[nodes.length - 1];
  if (div && div.parentNode) div.parentNode.removeChild(div);
  for (let i = convo.length - 1; i >= 0; i--) {
    if (convo[i].role === "user") { convo.splice(i, 1); break; }
  }
  persistSession();
  return true;
}
// Dòng ghi chú THOÁNG QUA giữa khung chat: hiện rồi tự tắt, không vào convo, không lưu
// localStorage, không đọc ra loa, không đi vào ngữ cảnh lượt sau. Dùng cho chuyện Javis vừa
// quyết mà không đáng để lại một lượt trong hội thoại.
const GHI_CHU_MS = 6000;
function ghiChuThoang(text) {
  if (!text) return;
  const el = document.createElement("div");
  el.className = "msg msg-ghichu";
  el.textContent = text;
  chatAppend(el);
  scrollBottom();
  setTimeout(() => { if (el.parentNode) el.parentNode.removeChild(el); }, GHI_CHU_MS);
}
// 0.354.0: one quiet line where a turn moved to the next route ("Đang dùng ChatGPT vì Claude hết lượt").
// Unlike ghiChuThoang it stays, so the owner can see later which route answered and why.
function ghiDoiDuong(text) {
  if (!text) return;
  const el = document.createElement("div");
  el.className = "msg msg-ghichu msg-doiduong";
  el.textContent = text;
  chatAppend(el);
  scrollBottom();
}
// The kept copy of the owner's message an assistant reacted to (2026-11-30): by its id, else the owner message right
// before the answer `answerId`, else (an emoji with no answer) the owner message that ends the chat.
function userEntryFor(mid, answerId) {
  for (let i = convo.length - 1; i >= 0; i--) if (convo[i].role === "user" && String(convo[i].mid) === String(mid)) return convo[i];
  let from = -1;
  if (answerId) {
    for (let i = convo.length - 1; i >= 0; i--) if (convo[i].role !== "user" && String(convo[i].mid) === String(answerId)) { from = i; break; }
    if (from < 0) return null;
  } else from = convo.length;
  for (let i = from - 1; i >= 0; i--) {
    if (convo[i].role === "user") return convo[i].mid == null ? convo[i] : null;
    if (answerId) return null;
  }
  return null;
}
function recordTurn(role, text, atts, ask, buoc) {
  convo.push({ role, text: text || "", atts: atts || [], ask: ask || null, ts: Date.now(),
               // Mach buoc chi ghi khi luot that su co goi cong cu - luot tra loi thang
               // khong co truong nay, nen tin cu luu truoc ban nay cung khong sao.
               buoc: (buoc && window.JavisSteps && window.JavisSteps.tomTat(buoc).hien)
                 ? buoc : undefined });
  if (convo.length > 200) convo = convo.slice(-200);
  persistSession();
  return convo[convo.length - 1];
}
function restoreSession() {
  let s = null;
  try { s = JSON.parse(localStorage.getItem(SESSION_KEY) || "null"); } catch (e) {}
  // Another account's last chat, or a page nobody is signed in to: this page starts on a new chat (2026-12-31).
  if (!s || !_ownCopy(s)) return;
  convo = Array.isArray(s.convo) ? s.convo : [];
  savedSessionId = s.sessionId || null;
  // Reload during a model save: offer the unsent message for editing, never replay it.
  const draft = convo.find(t => t && t.role === "user" && Array.isArray(t.unsent));
  if (draft) {
    convo.splice(convo.indexOf(draft), 1);
    chatInput.value = draft.text || "";
    pendingAttachments = draft.unsent;
    renderChips();
    ghiChuThoang(window.t("mpick.save_failed"));
  }
  // brains-ui nạp các brain từ server SAU bước khôi phục này. Nếu option brain của cuộc
  // đang xem chưa có trong dropdown, graphSource tạm là "brain"; sự kiện change khi option
  // về là hoàn tất khởi động, không phải người dùng đổi brain. Nhớ brain thật của cuộc đã
  // khôi phục để handler không xoá trắng khung chat và ghi đè localStorage bằng phiên rỗng.
  if (savedSessionId && s.brain) _lastBrain = s.brain;
  // Dựng lại bong bóng hội thoại
  const _traLoi = [];   // T2: các câu trả lời vừa dựng lại, để refresh() sửa reaction và gắn mã còn thiếu
  _dangDungLoat = true;   // one scroll at the end, not one per bubble (see chatScroll)
  // 2026-11-20: each kept message on its own (_safeDraw), so one that fails no longer ends the restore there.
  try { convo.forEach((t, i) => _safeDraw(() => {
    // t.ts vắng mặt ở tin lưu từ trước bản này -> truyền 0 để ẩn giờ thay vì hiện giờ F5.
    if (t.role === "user") {
      if (t.goalRound && window.JavisLenh && window.JavisLenh.vongHtml) { appendGoalRound(t.goalRound, false); return; }
      const _uel = appendUserMessage(t.text, t.atts || [], t.ts || 0);
      if (t.agentReactions && t.agentReactions.length && window.JavisChatReactions && window.JavisChatReactions.markUser) {
        window.JavisChatReactions.markUser(_uel, { sid: savedSessionId, mid: t.mid, list: t.agentReactions });
      }
      return;
    }
    // t.brain vắng ở tin lưu từ trước bản này -> rơi về brain của cả phiên, rồi mới tới
    // brain đang chọn. Không có thì hành vi y như cũ, không hỏng thêm gì.
    if (t.buoc && window.JavisSteps && window.JavisSteps.tomTat(t.buoc).hien)
      chatAppend(window.JavisSteps.ve(null, t.buoc, false));
    const el = appendJavisMessage(t.visual || t.text, t.ts || 0, t.brain || s.brain);
    _traLoi.push({ el, entry: t });
    // T2: tin đã có mã (lịch sử hay gói turn_saved) mang lại hàng reaction; tin lưu trước bản này không có mã thì không có nút.
    try {
      if (t.mid != null && window.JavisChatReactions && !el.classList.contains("msg-nho")) window.JavisChatReactions.attach(el, { sid: savedSessionId, mid: t.mid,
        sha: t.sha || "", brain: t.brain || s.brain, reaction: t.reaction || null, entry: t });
    } catch (e) {}
    if (t.pinned && t.mid != null) datGhim(el, true);
    // Chip chỉ sống lại ở tin CUỐI: có tin sau nó nghĩa là câu hỏi đã được trả lời rồi.
    if (t.ask) window.JavisAsk.render(el, t.ask, i === convo.length - 1);
  }, { role: t.role === "user" ? "user" : "assistant", content: t.text, ts: (t.ts || 0) / 1000, id: t.mid,
       content_sha: t.sha }, t.brain || s.brain)); } finally { _dangDungLoat = false; }
  // Bản lưu cục bộ có thể giữ reaction cũ (đổi ở máy khác) hay thiếu mã tin: hỏi lại đủ số tin vừa dựng (tối đa 200).
  try { if (window.JavisChatReactions && savedSessionId) window.JavisChatReactions.refresh(savedSessionId, _traLoi); } catch (e) {}
  if (convo.length) { scrollBottom(true); ghimDay(sessionOpenSeq); }
  // Con trỏ tin cũ sống sót qua F5 → vẫn cuộn lên đọc tiếp được, không phải bấm lại vào
  // hội thoại trong danh sách mới có.
  _tinCu = (s.tinCu && savedSessionId) ? { ...s.tinCu, sid: savedSessionId, dangTai: false } : null;
  datMoiTinCu();
  // hello thường tới SAU bước này; nếu tới trước (kết nối nhanh) thì thẻ "tự chạy lại" gắn ở đây.
  try { if (window.JavisResume && savedSessionId) window.JavisResume.renderFor(savedSessionId); } catch (e) {}
  notifySessions();   // panel Lịch sử tô đúng phiên đang xem thay vì không tô cái nào
  syncActiveUI();
}

// ---- Tải dần tin cũ ----------------------------------------------------------------
// Hội thoại vài trăm lượt mà dựng hết bong bóng một lượt thì mở cuộc nào cũng khựng vài
// giây, và màn hay đứng lưng chừng thay vì rơi xuống câu trả lời gần nhất (ảnh tải xong mới
// đẩy chiều cao ra). Nên mở cuộc chỉ kéo TIN_MOI_LUOT tin cuối; cuộn lên chạm mồi thì kéo
// tiếp khúc cũ hơn.
const TIN_MOI_LUOT = 30;
// {sid, brain, ts, id, con, dangTai} - ts/id là con trỏ tới tin GIÀ NHẤT đang hiện.
let _tinCu = null;
let _moiTinCu = null, _quanSatMoi = null;

// ---- One bad message must not cut a chat short (customer report, 2026-11-20) ----------------------------------
// A customer saw an old last message on the computer for a week while the phone showed the new ones, and one chat of
// 193 messages would not open at all. Drawing a chat ran every message inside one try/catch that swallowed errors: a
// message the renderer choked on stopped the drawing there, so the screen ended on an older message, and nothing was
// logged. Now each message is drawn on its own; one that fails is shown as plain text and reported to the Health page.
function _reportCaught(where, err) {
  try { if (window.JavisLoiMayKhach && window.JavisLoiMayKhach.report) window.JavisLoiMayKhach.report(where, err); } catch (e) {}
  try { console.error("[javis] " + where, err); } catch (e) {}
}
// A stored message as plain text: no markdown, no cards, hidden blocks removed. Returns its entry for convo.
function _drawPlainMessage(m, brain) {
  if (!m || (m.role !== "user" && m.role !== "assistant")) return null;
  const ts = m.ts ? Math.round(m.ts * 1000) : 0;
  const raw = String(m.content || "");
  let text = raw;
  try { text = (m.role === "user" ? chuNguoiGo(raw) : raw).replace(/<!--[\s\S]*?-->/g, "").trim(); } catch (e) {}
  const div = document.createElement("div");
  div.className = "msg " + (m.role === "user" ? "msg-user" : "msg-javis") + " msg-plain";
  if (m.role === "user") div.dataset.text = text;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  div.appendChild(bubble);
  chatAppend(div);
  return m.role === "user"
    ? { role: "user", text, atts: [], ts }
    : { role: "javis", text, atts: [], ts, brain, mid: m.id, sha: m.content_sha || "" };
}
// Draws one stored message through `draw`; if it throws, reports it and falls back to plain text (unless the bubble
// already made it on screen and only an extra after it failed).
function _safeDraw(draw, m, brain) {
  const before = chatArea.querySelectorAll(".msg").length;
  try { return draw(); } catch (e) {
    _reportCaught("chat.message", e);
    if (chatArea.querySelectorAll(".msg").length > before) return null;
    try { return _drawPlainMessage(m, brain); } catch (e2) { return null; }
  }
}

// Draws ONE stored message, returns its convo entry (null when skipped). Shared by opening a chat and loading older
// pages. convo is saved for the next F5, so it gets the CLEAN text, never the one with hidden blocks.
function veTinDaLuu(m, brainCua, sidCua) {
  const ts = m.ts ? Math.round(m.ts * 1000) : 0;   // the server stores epoch seconds (sessions.py)
  if (m.role === "user") {
    // Attachments are read back from the stored text's context block (the server keeps no separate list).
    const _sach = chuNguoiGo(m.content || "");
    const _vongCu = window.JavisLenh && window.JavisLenh.docVong ? window.JavisLenh.docVong(m.content || "") : null;
    if (_vongCu) { appendGoalRound(_vongCu, false); return { role: "user", text: _sach, atts: [], ts, goalRound: _vongCu }; }
    const _atts = docDinhKem(m.content || "");
    // 0.440.0: the Javis Gate sender ("from ChatGPT") is read from the stored text, which still has its block.
    const el = appendUserMessage(_sach, _atts, ts, nguonGate(m.content || ""));
    stampTs(el, m);
    if(m.voice_metadata && m.voice_metadata.response_policy==='ack_only' && !m.voice_metadata.answer_requested) renderVoiceReceipt(el,{...m.voice_metadata,session_id:savedSessionId});
    // 2026-11-30: the emoji the chat's assistant put on this message (read-only chips under the bubble).
    const _ar = (m.agent_reactions || []).length ? m.agent_reactions : null;
    try {
      if (_ar && window.JavisChatReactions && window.JavisChatReactions.markUser) {
        window.JavisChatReactions.markUser(el, { sid: sidCua, mid: m.id, list: _ar });
      }
    } catch (e) {}
    return { role: "user", text: _sach, atts: _atts, ts, voice_metadata:m.voice_metadata, mid: m.id,
             agentReactions: _ar || undefined };
  }
  // brainCua: the chat's own brain, so pictures in a chat of another brain still resolve; kept in convo too.
  if (m.role === "assistant") {
    const el = appendJavisMessage(m.visual_content || m.content || "", ts, brainCua);
    stampTs(el, m);
    // T2 (0.154.0): mã tin, content_sha và reaction đi theo bong bóng lẫn convo, để thả cảm xúc được và F5 vẫn còn.
    const entry = { role: "javis", text: m.content || "", visual: m.visual_content, atts: [], ts, brain: brainCua,
                    mid: m.id, sha: m.content_sha || "", reaction: m.reaction || null };
    entry.pinned = !!m.pinned;   // 0.374.0: pinned into the chat's contents (marks rail)
    try {
      if (window.JavisChatReactions && !el.classList.contains("msg-nho")) window.JavisChatReactions.attach(el, { sid: sidCua, mid: m.id, sha: m.content_sha || "",
        brain: brainCua, reaction: m.reaction || null, entry });
    } catch (e) {}
    if (m.pinned) datGhim(el, true);
    return entry;
  }
  return null;
}

// The stored time (epoch seconds) on a drawn message: a history search hit opens the chat at it (chat-search-jump.js).
function stampTs(el, m) { if (el && m.ts) el.dataset.ts = String(m.ts); }

// Pins the view to the BOTTOM for a moment after a chat opens: the list keeps growing for a few frames (the marks rail,
// old pictures loading), and one scrollTop left a 120-message chat 174px short of its last answer. Lets go the moment
// the owner scrolls, or when a search hit took this open to its message (_pinStop).
let _pinStop = -1;
function ghimDay(ticket, ms) {
  const het = Date.now() + (ms || 700);
  let thoi = false;
  const nhaTay = () => { thoi = true; };
  chatArea.addEventListener("wheel", nhaTay, { passive: true });
  chatArea.addEventListener("touchmove", nhaTay, { passive: true });
  const go = () => {
    chatArea.removeEventListener("wheel", nhaTay);
    chatArea.removeEventListener("touchmove", nhaTay);
  };
  const nhip = () => {
    if (ticket === _pinStop) { go(); return; }
    if (thoi || ticket !== sessionOpenSeq) { go(); return; }
    scrollBottom(true);
    if (Date.now() < het) requestAnimationFrame(nhip); else go();
  };
  requestAnimationFrame(nhip);
}

// Bong bóng ĐẦU TIÊN trong khung. Chèn ngược phải neo vào nó chứ không vào firstChild: đầu
// khung còn có đồ nội thất dán sẵn (#chatMarks) tính là mình vẫn đứng đầu, chen lên trước là
// đẩy nó ra khỏi chỗ. Chưa có tin nào thì trả null, chatAppend rơi về chèn trước #newMsgBtn.
function dauKhungChat() {
  return chatArea.querySelector(".msg");
}

function goMoiTinCu() {
  if (_quanSatMoi) { try { _quanSatMoi.disconnect(); } catch (e) {} _quanSatMoi = null; }
  if (_moiTinCu && _moiTinCu.parentNode) _moiTinCu.parentNode.removeChild(_moiTinCu);
  _moiTinCu = null;
}

// Mồi đặt ở ĐẦU khung: vừa là điểm quan sát để tự tải, vừa là nút bấm tay. Chỉ chèn khi
// CHẮC CHẮN còn tin cũ - `.transcript:empty::after` là câu mời "Nói hoặc gõ để bắt đầu", một
// node con thường trực là câu đó biến mất im lặng (cùng cái bẫy đã ghi cho #newMsgBtn).
function datMoiTinCu() {
  goMoiTinCu();
  if (!_tinCu || !_tinCu.con) return;
  const d = document.createElement("div");
  d.className = "older-seed";
  d.innerHTML = `<button type="button" class="older-btn">${escapeHtml(window.t("app.older_load"))}</button>`;
  d.querySelector(".older-btn").onclick = () => taiTinCu();
  chatArea.insertBefore(d, dauKhungChat());
  _moiTinCu = d;
  if (typeof IntersectionObserver !== "function") return;   // không có thì còn nút bấm tay
  _quanSatMoi = new IntersectionObserver((mucs) => {
    if (mucs.some(m => m.isIntersecting)) taiTinCu();
  }, { root: chatArea, rootMargin: "240px 0px 0px 0px" });
  _quanSatMoi.observe(d);
}

async function taiTinCu() {
  const st = _tinCu;
  if (!st || !st.con || st.dangTai) return;
  st.dangTai = true;
  const nut = _moiTinCu && _moiTinCu.querySelector(".older-btn");
  if (nut) { nut.disabled = true; nut.textContent = window.t("app.older_loading"); }
  try {
    const u = `${(typeof window !== "undefined" && window.JavisAccount && window.JavisAccount.member() ? "/me" : "")}/sessions/${encodeURIComponent(st.sid)}/messages?limit=${TIN_MOI_LUOT}&tools=0` +
      `&before_ts=${encodeURIComponent(st.ts)}&before_id=${encodeURIComponent(st.id)}`;
    const d = await (await fetch(u)).json();
    // Đổi phiên giữa chừng thì khúc vừa về là của cuộc khác - vứt đi, đừng chèn nhầm.
    if (!_tinCu || _tinCu !== st || st.sid !== savedSessionId || !d || d.error) return;
    const ds = d.messages || [];
    if (!ds.length) { st.con = false; goMoiTinCu(); return; }
    // Giữ chỗ cuộn: đo khoảng cách từ ĐÁY khung trước khi chèn rồi đặt lại sau, vì phần chèn
    // nằm phía trên nên scrollHeight tăng đúng bằng phần đó. Đo theo scrollTop thì sai.
    const cachDay = chatArea.scrollHeight - chatArea.scrollTop;
    _dangChenCu = true;
    _neoChenCu = _moiTinCu ? _moiTinCu.nextSibling : dauKhungChat();
    const them = [];
    ngoaiAlpine(() => ds.forEach(m => { const t = _safeDraw(() => veTinDaLuu(m, st.brain, st.sid), m, st.brain); if (t) them.push(t); }));
    _neoChenCu = null; _dangChenCu = false;
    convo = them.concat(convo);
    st.ts = ds[0].ts; st.id = ds[0].id; st.con = !!d.has_more;
    // Dựng LẠI cái mồi (hoặc gỡ hẳn khi hết tin) TRƯỚC khi đặt lại chỗ cuộn, để chiều cao
    // chốt xong rồi mới đo - gỡ mồi sau là màn nhích lên đúng bằng chiều cao cái mồi.
    // Dựng lại chứ không dùng tiếp cái cũ: IntersectionObserver KHÔNG bắn lần nữa khi node
    // vẫn nằm trong tầm nhìn liên tục, nên khúc vừa chèn mà ngắn hơn khung chat là kẹt luôn,
    // cuộn thêm cũng không tải tiếp. observe() mới thì luôn có một nhịp đầu.
    datMoiTinCu();
    chatArea.scrollTop = chatArea.scrollHeight - cachDay;
    persistSession();
  } catch (e) {
    if (nut) { nut.disabled = false; nut.textContent = window.t("app.older_load"); }
  } finally { st.dangTai = false; _dangChenCu = false; _neoChenCu = null; }
}

// ============================================
// Phiên hội thoại lưu DB (panel Lịch sử - sessions-ui.js gọi qua window.JavisSessions)
// ============================================
let sessionOpenSeq = 0;

// ---- Bộ nhớ đệm phiên đã mở (2026-11-05) ----------------------------------------------------
// Đổi qua lại giữa các cuộc chat trước đây luôn chờ một chuyến mạng (qua Cloudflare 150-400ms, lúc máy chủ bận
// tới 1-2 giây) rồi mới vẽ. Giờ khúc tin cuối của vài cuộc gần nhất được giữ trong bộ nhớ: mở lại là vẽ NGAY từ đó,
// đồng thời hỏi máy chủ bản mới; bản mới khác thì vẽ lại, giống thì thôi (không nháy). Rê chuột hay chạm vào một
// mục trong danh sách cũng hỏi trước (prefetchSession), nên lần mở ĐẦU cũng thường đã có sẵn.
// 2026-11-08 (owner: "chuyển từ hội thoại này sang hội thoại khác bị delay mấy giây"): 50 chats instead of 16, kept
// in this browser across reloads (chat-cache.js), and no 5-minute limit. The copy is only ever a first paint: the
// server is asked every time and the chat redrawn when its answer differs, so an old copy cannot stay on screen.
const _PHIEN_CACHE_MAX = 50;
const _PHIEN_CACHE_TTL = 7 * 24 * 3600 * 1000;
const _PREFETCH_TUOI = 15 * 1000;            // bản tải trước còn mới trong khoảng này thì khỏi hỏi lại
const _WARM_MAX = 8;                      // chats the history list warms by itself once the page is idle
const _WARM_FRESH_MS = 10 * 60 * 1000;        // ...unless a copy this fresh is already kept
const _phienCache = new Map();               // id -> { sess, at }
const _phienDangTai = new Map();             // id -> Promise<sess> (gộp các lượt hỏi trùng)
let _phienMoLuc = null;                      // { id, len } - độ dài convo lúc mở, để biết cuộc đã đổi khi rời đi
const _OPEN_SLOW_MS = 8000;                  // a chat's answer slower than this gets a line saying so
let _openNoticeEl = null;                    // that line, while it is on screen (_showOpenNotice)
// The copies kept by earlier visits, read once at start (oldest first, so the newest stay last in the LRU order).
// openStoredSession waits for this read only while it races the server's answer.
let _keptChatsLoading = null;
try {
  if (window.JavisChatCache) _keptChatsLoading = window.JavisChatCache.all().then((ds) => {
    for (let i = Math.min(ds.length, _PHIEN_CACHE_MAX) - 1; i >= 0; i--) {
      if (!_phienCache.has(ds[i].id)) _phienCache.set(ds[i].id, { sess: ds[i].sess, at: ds[i].at });
    }
  }).catch(() => {}).finally(() => { _keptChatsLoading = null; });
} catch (e) {}

// tools=0: the chat view never shows stored tool calls, and they can be most of the payload (see sessions_get).
// A member reads its chats through /me/sessions (2026-12-17); asked in place for tests that lift this out.
function _urlPhien(id) {
  const me = (typeof window !== "undefined" && window.JavisAccount && window.JavisAccount.member() ? "/me" : "");
  return `${me}/sessions/${encodeURIComponent(id)}?limit=${TIN_MOI_LUOT}&tools=0`;
}
function _ghiCachePhien(id, sess) {
  if (!id || !sess || sess.error) return;
  const at = Date.now();
  _phienCache.delete(id);
  _phienCache.set(id, { sess, at });
  while (_phienCache.size > _PHIEN_CACHE_MAX) _phienCache.delete(_phienCache.keys().next().value);
  try { if (window.JavisChatCache) window.JavisChatCache.put(id, sess, at); } catch (e) {}
}
function _docCachePhien(id) {
  const e = _phienCache.get(id);
  if (!e) return null;
  if (Date.now() - e.at > _PHIEN_CACHE_TTL) { _phienCache.delete(id); return null; }
  return e;
}
// Vân tay của một khúc tin: giống nhau thì bản mới không đổi gì trên màn, khỏi vẽ lại.
function _vanTayPhien(sess) {
  const ds = (sess && sess.messages) || [];
  return [sess && sess.brain, sess && sess.has_more ? 1 : 0, ds.length].concat(ds.map(m =>
    `${m.id}:${m.content_sha || (m.content || "").length}:${m.reaction ? JSON.stringify(m.reaction) : ""}:${m.pinned ? 1 : 0}` +
    `:${m.agent_reactions ? JSON.stringify(m.agent_reactions) : ""}`)).join("|");
}
// `ahead`: nobody waits for this chat (warmed, or refreshed off screen): kept out of the next switch's batch (aside).
function _taiPhien(id, ahead) {
  // #1213: a load still in flight after STALE_MS is not handed out again. Retry on the Partners page used to join the
  // very read that was hanging, so it hung too; now it asks the server afresh (the old read, if it ever answers, still
  // fills the cache).
  const STALE_MS = 10 * 1000;
  const cur = _phienDangTai.get(id);
  if (cur && Date.now() - (cur.at || 0) < STALE_MS) return cur;
  const ask = () => fetch(_urlPhien(id));
  const batcher = ahead && typeof window !== "undefined" ? window.JavisFetchGop : null;
  const p = (batcher && batcher.aside ? batcher.aside(ask) : ask()).then(r => r.json()).then(sess => {
    if (sess && !sess.error) _ghiCachePhien(id, sess);
    return sess;
  }).finally(() => { if (_phienDangTai.get(id) === p) _phienDangTai.delete(id); });
  p.at = Date.now();
  _phienDangTai.set(id, p);
  return p;
}
// Hỏi trước một cuộc (rê chuột/chạm vào mục trong danh sách). Không vẽ gì, chỉ làm nóng bộ nhớ đệm.
function prefetchSession(id) {
  if (!id || id === savedSessionId) return;
  const e = _phienCache.get(id);
  if (e && Date.now() - e.at < _PREFETCH_TUOI) return;
  _taiPhien(id, true).catch(() => {});
}
// Phones have no hover: once the history list is drawn and the page idle, warm its first chats one at a time
// (2026-11-08). Skipped on a data-saving connection; a chat with a fresh enough copy is not asked again.
let _warming = false;
function prefetchMany(ids) {
  if (_warming || !Array.isArray(ids)) return;
  try { if (navigator.connection && navigator.connection.saveData) return; } catch (e) {}
  const now = Date.now();
  const todo = ids.filter((id) => {
    const e = id && _phienCache.get(id);
    return id && id !== savedSessionId && !_phienDangTai.has(id) && !(e && now - e.at < _WARM_FRESH_MS);
  }).slice(0, _WARM_MAX);
  if (!todo.length) return;
  _warming = true;
  const whenIdle = (fn) => (typeof requestIdleCallback === "function" ? requestIdleCallback(fn, { timeout: 2000 }) : setTimeout(fn, 400));
  const next = () => {
    const id = todo.shift();
    if (!id) { _warming = false; return; }
    whenIdle(() => { _taiPhien(id, true).catch(() => {}).finally(next); });
  };
  next();
}
// Rời một cuộc mà nó đã có thêm tin (mình gửi, Javis trả lời): bản trong bộ nhớ đã cũ.
// 2026-11-08: ask for the new copy right away instead of dropping the old one. Dropping it is why going back to the
// chat being taught always waited for the server; now the copy is usually fresh again before the owner returns.
function _quenPhienNeuDoi() {
  if (_phienMoLuc && _phienMoLuc.id === savedSessionId && convo.length !== _phienMoLuc.len) {
    _taiPhien(_phienMoLuc.id, true).catch(() => {});
  }
}

async function openStoredSession(id, stillCurrent, opts) {
  // 0.347.0: switching conversation keeps a call (see _callSid). Only the Hang up button, the mascot, Esc or a
  // brain switch end it. Outside a call this still cancels capture, as before.
  if (handsFree) boViecPhienCu(); else tatRanhTay();
  const ticket = ++sessionOpenSeq;
  _hideOpenNotice();
  _quenPhienNeuDoi();
  const conHieuLuc = () => ticket === sessionOpenSeq && (!stillCurrent || stillCurrent());
  // Performance (2026-11-05): a chat the caller has JUST created (Partners page, New conversation) has no messages,
  // so asking the server for them was a second round trip in a row for nothing. Draw it empty right away.
  if (opts && opts.empty) {
    const rong = { messages: [], has_more: false, brain: currentBrainPath() };
    _ghiCachePhien(id, rong);
    _veLaiPhien(id, rong, ticket, false);
    return;
  }
  // Stage 2 (2026-11-08): the reads a chat switch makes (messages, model bar, jobs strip, coding and GitHub chips)
  // leave together in one batch from the second switch on (fetch-gop.js visit).
  try { if (window.JavisFetchGop && window.JavisFetchGop.visit) window.JavisFetchGop.visit("chat", { sid: id }); } catch (e) {}
  // Có bản trong bộ nhớ: vẽ ngay, rồi so với bản mới.
  let daCo = _docCachePhien(id);
  const fresh = _taiPhien(id);   // the server is asked at once, whatever is kept
  if (!daCo && _keptChatsLoading) {
    // Just after a reload the kept copies may still be on their way from IndexedDB: take whichever comes first.
    await Promise.race([_keptChatsLoading, fresh.catch(() => {})]);
    if (!conHieuLuc()) return;
    daCo = _docCachePhien(id);
  }
  let veRoi = "";
  if (daCo) {
    _veLaiPhien(id, daCo.sess, ticket, false);
    veRoi = _vanTayPhien(daCo.sess);
  }
  // Customer report, 2026-11-20: the server's answer could take forever (or fail) and nothing said so. The kept copy
  // stayed on screen as if current, and a chat with no copy just did not open. Now a slow or failed answer shows one
  // line under the chat, with a Retry button. A late answer still lands and removes the line.
  const slow = setTimeout(() => { if (conHieuLuc()) _showOpenNotice(id, daCo ? "stale" : "slow"); }, _OPEN_SLOW_MS);
  try {
    const sess = await fresh;
    if (!conHieuLuc()) return;
    if (!sess || sess.error) {
      if (sess && sess.code === "other_account") { _leaveOthersChat(id, sess.account); return; }
      if (sess && sess.error === "not found") {
        _phienCache.delete(id);
        try { if (window.JavisChatCache) window.JavisChatCache.del(id); } catch (e) {}
      }
      _showOpenNotice(id, daCo ? "stale" : "failed");
      return;
    }
    _hideOpenNotice();
    // Bản mới y hệt bản đã vẽ: giữ nguyên màn (không nháy, không mất chỗ cuộn).
    if (veRoi && veRoi === _vanTayPhien(sess)) return;
    // Người dùng đã gửi tin trong lúc chờ (convo dài thêm): đừng xoá trắng lượt họ đang thấy.
    if (veRoi && _phienMoLuc && _phienMoLuc.id === id && convo.length !== _phienMoLuc.len) return;
    _veLaiPhien(id, sess, ticket, !!veRoi);
  } catch (e) {
    // Network gone after fetch-gop.js's retries, or an HTML error page instead of JSON.
    if (conHieuLuc()) _showOpenNotice(id, daCo ? "stale" : "failed");
  } finally { clearTimeout(slow); }
}

// The line that says a chat could not be brought up to date (see openStoredSession). `kind`:
//   "slow"   nothing drawn yet for the chat just picked, the server is taking long;
//   "stale"  a copy kept in this browser is on screen, the newest messages are not loaded;
//   "failed" the chat could not be loaded at all.
function _hideOpenNotice() {
  if (_openNoticeEl && _openNoticeEl.parentNode) _openNoticeEl.parentNode.removeChild(_openNoticeEl);
  _openNoticeEl = null;
}
function _showOpenNotice(id, kind) {
  _hideOpenNotice();
  const el = document.createElement("div");
  el.className = "msg msg-ghichu msg-open-notice";
  el.setAttribute("role", "status");
  const text = document.createElement("span");
  const keys = { slow: "app.open_slow", stale: "app.open_stale", failed: "app.open_failed" };
  text.textContent = window.t(keys[kind] || keys.failed);
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "older-btn";
  btn.textContent = window.t("app.open_retry");
  btn.onclick = () => {
    _hideOpenNotice();
    _phienDangTai.delete(id);   // the read that hung is not joined again: ask the server afresh
    openStoredSession(id);
  };
  el.appendChild(text);
  el.appendChild(btn);
  chatAppend(el);
  scrollBottom();
  _openNoticeEl = el;
}

function _othersChatText(account) {
  const who = account || {};
  return who.id ? window.t("app.open_others", { name: who.name || who.id }) : window.t("app.open_others_gone");
}
// The server says this chat is another account's (server/chat_owner.py, 2026-12-31): it is no longer in the owner's
// history, but this tab or its kept copy still pointed at it. Empty the view, forget the copy, and say whose chat it is
// with the way to the read-only viewer. `account.id` is empty for a removed account.
function _leaveOthersChat(id, account) {
  _phienCache.delete(id);
  try { if (window.JavisChatCache) window.JavisChatCache.del(id); } catch (e) {}
  sessionOpenSeq++;
  resetChatView();
  const el = document.createElement("div");
  el.className = "msg msg-ghichu msg-open-notice";
  el.setAttribute("role", "status");
  const text = document.createElement("span");
  text.textContent = _othersChatText(account);
  el.appendChild(text);
  if (account && account.id) {
    const link = document.createElement("a");
    link.className = "older-btn";
    link.href = "/view-as?id=" + encodeURIComponent(account.id);
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = window.t("app.open_viewer");
    el.appendChild(link);
  }
  chatAppend(el);
}

// `capNhat`: lượt vẽ LẠI cùng một cuộc vì bản mới khác bản trong bộ nhớ. Các phần ăn theo việc ĐỔI cuộc (báo danh
// sách, dọn dải việc nền) đã chạy ở lượt vẽ đầu, khỏi chạy lần hai.
function _veLaiPhien(id, sess, ticket, capNhat) {
  try {
    try { if (!capNhat) dropSuggest(); } catch (e) {}   // tests lift this function out alone
    convo = [];
    hideActivity();
    goMoiTinCu();
    chatArea.innerHTML = "";
    const ds = sess.messages || [];
    _dangDungLoat = true;
    try { ngoaiAlpine(() => ds.forEach(m => { const t = _safeDraw(() => veTinDaLuu(m, sess.brain, id), m, sess.brain); if (t) convo.push(t); })); }
    finally { _dangDungLoat = false; }
    _drawUnacked(id, ds);
    _tinCu = ds.length
      ? { sid: id, brain: sess.brain, ts: ds[0].ts, id: ds[0].id, con: !!sess.has_more, dangTai: false }
      : null;
    datMoiTinCu();
    // 0.188.0: a chat of another brain (opened from the bell, history, a link) says whose it is.
    if (sess.brain_ui && sess.brain_ui !== graphSource.value) veNhanBrain(sess.brain_name || "", sess.brain_ui);
    savedSessionId = id;          // lượt gửi tiếp theo → server resume đúng phiên này
    try { if (window.JavisInbox) window.JavisInbox.docPhien(id); } catch (e) {}
    // Phiên này đang generate NỀN → gắn bong bóng SỐNG (kèm phần đã stream) để xem tiếp trực tiếp.
    const t = turns[id];
    if (t && t.running) {
      // Owner, 05/11/2026: back on a chat whose turn has not written a word yet (thinking, running tools), an empty
      // answer bubble used to sit above the activity chip. Draw the steps so far, a bubble only when there is text
      // (the "stream" frame makes one as the first words arrive), then the chip. Same rule as redrawRunningTurn.
      if (t.buocEl) chatAppend(t.buocEl);
      t.bubble = null;
      if (t.text) {
        t.bubble = createStreamingBubble();
        t.bubble.dataset.md = t.text;
        t.bubble.querySelector(".bubble").innerHTML = markdownToHtml(t.text, undefined, t.bubble.dataset.anhV);
      }
      showActivity(t.text ? Icons.msg("pen-line", window.t("app.act_writing")) : window.t("app.act_thinking"));
      runActions(turn.turnStart());
    } else {
      runActions(turn.turnDone());   // đổi sang phiên không chạy gì: đừng kẹt ở "ĐANG SUY NGHĨ"
    }
    // Phiên này đang chờ gói thuê bao mở lại hạn mức → gắn thẻ "tự chạy lại" dưới tin cuối.
    try { if (window.JavisResume) window.JavisResume.renderFor(id); } catch (e) {}
    steerActs("redraw", id);
    persistSession();
    _phienMoLuc = { id, len: convo.length };
    scrollBottom(true);
    ghimDay(ticket);
    syncActiveUI();
    if (capNhat) return;
    notifySessions("open");
    // Dải việc nền đánh dấu "việc CỦA hội thoại này" theo chat_id, nên đổi phiên là nó sai
    // ngay. Xoá rồi hỏi lại thay vì để chip của phiên trước nằm lại vài giây.
    try { if (window.JavisBackground) window.JavisBackground.reset(); } catch (e) {}
  } catch (e) {
    // Still swallowed (one broken extra must not take the chat page down), but no longer silent.
    try { _reportCaught("chat.open", e); } catch (e2) {}
  }
}
// Xoá trắng khung chat về trạng thái "hội thoại mới" - dùng chung cho nút + Hội thoại mới
// và lúc ĐỔI BRAIN (không focus input để đổi brain không bật bàn phím trên mobile).
function resetChatView() {
  // 0.347.0: an empty chat view keeps a call too (it stays in its own conversation, see _callSid): leaving the
  // Partners page opens one, and that used to hang the call up. A brain switch still ends it, at its own call site.
  if (handsFree) boViecPhienCu(); else tatRanhTay();
  _quenPhienNeuDoi();
  try { dropSuggest(); } catch (e) {}   // tests lift this function out alone
  convo = [];
  hideActivity();          // dọn chip + timer trước khi xoá trắng khung
  _tinCu = null; goMoiTinCu();
  chatArea.innerHTML = "";
  savedSessionId = null;
  persistSession();
  notifySessions("new");
  syncActiveUI();
  try { if (window.JavisBackground) window.JavisBackground.reset(); } catch (e) {}
}
// Performance (2026-11-05): clear the chat view the instant New conversation is clicked on the Partners page, while
// the server makes the chat. Before, the old chat stayed on screen until the new one came back, which read as lag.
// Quiet on purpose: nothing is persisted and no one is told, the open that follows does both.
function blankChat() {
  sessionOpenSeq++;
  if (handsFree) boViecPhienCu(); else tatRanhTay();
  _quenPhienNeuDoi();
  try { dropSuggest(); } catch (e) {}   // tests lift this function out alone
  convo = [];
  hideActivity();
  _tinCu = null; goMoiTinCu();
  chatArea.innerHTML = "";
  savedSessionId = null;
  syncActiveUI();
}
function newChat() {
  sessionOpenSeq++;
  // KHÔNG reset server, KHÔNG đụng lượt đang chạy của phiên khác - chúng chạy nền + tự lưu; vào
  // Lịch sử bấm lại để xem tiếp. Ở đây chỉ mở một khung trống cho hội thoại mới (mint id khi gửi).
  resetChatView();
  try { chatInput.focus(); } catch (e) {}
}
// older, hold: for chat-search-jump.js. hold() stops the open's pin to the bottom and the follow of the end.
window.JavisSessions = { open: openStoredSession, new: newChat, blank: blankChat, brain: () => currentBrainPath(),
                         current: () => savedSessionId, prefetch: prefetchSession, prefetchMany: prefetchMany,
                         older: loadOlderPage, hold: () => { _pinStop = sessionOpenSeq; chatScroll.setStuck(false); } };
// Báo các UI khác (sidebar Lịch sử trong chat workspace) biết phiên/danh sách vừa đổi
// Performance (2026-11-05): `reason` "open" = only WHICH chat is on screen changed (a switch), no message was added.
// Listeners that count or list messages (history list, unread and job counts) skip their network round on it.
function notifySessions(reason) {
  try {
    const ev = typeof CustomEvent === "function"
      ? new CustomEvent("javis:sessions-changed", { detail: { reason: reason || "" } })
      : new Event("javis:sessions-changed");
    window.dispatchEvent(ev);
  } catch (e) {}
}

// Hàng nút dưới bong bóng (giờ + tua lại / trích dẫn / copy). Tách sang chat-acts.js để
// test được bằng node; ở đây chỉ là lối thoát khi file đó chưa kịp nạp.
function actsHtml(role, ts, canResend) {
  return window.JavisActs ? window.JavisActs.actsHtml(role, ts, canResend) : "";
}
// Tin chỉ có ảnh (không kèm lời nhắn) thì chẳng có chữ nào để gửi lại. Ở tin của Javis
// thì cái quyết định là CÂU HỎI ngay trên nó, nên soi tin người dùng cuối cùng đã nằm
// trong khung (chatAppend chèn theo đúng thứ tự nên lúc này nó đã có mặt).
function lastUserText() {
  const els = chatArea.querySelectorAll(".msg-user");
  const el = els.length ? els[els.length - 1] : null;
  return el ? (el.dataset.text || "") : "";
}
// ts === undefined nghĩa là tin VỪA xảy ra; còn khôi phục tin cũ thì truyền ts thật
// (hoặc 0 nếu tin lưu từ trước bản này chưa có mốc giờ, khi đó phần giờ được ẩn).
// Khối ngữ cảnh do CHÍNH dashboard chèn vào ĐẦU tin trước khi gửi: file đang ghim trong trình
// sửa, đường dẫn file đính kèm. Chúng là chỉ dẫn cho model, không phải câu người dùng gõ.
// "[SKILL: " là khối do chat-slash.js dựng khi người dùng gõ lệnh "/". Gỡ nó ra thì bong bóng
// hiện ĐÚNG câu họ đã gõ, thay vì câu máy dựng quanh câu đó - khách báo đúng chuyện này 16/09.
// Giữ MỘT DÒNG: test_dinh_kem_khong_roi.js bóc đúng dòng này ra để chạy docDinhKem bằng node.
// "[CUSTOMER CHAT:" (2026-11-30): the customer chat a "Talk to the agent" turn from the inbox carries (inbox_agent_chat.py).
// The Javis Gate block stays LAST: _KHOI_GATE below reads it from the end of the list.
const _KHOI_NGU_CANH = ["[FILE ĐANG MỞ trong trình sửa của Javis:", "[File đính kèm", "[NGỮ CẢNH GIAO DIỆN:", "[SKILL: ", "[CHẾ ĐỘ KẾ HOẠCH:", "[MỤC TIÊU:", "[CUSTOMER CHAT:", "[GỬI QUA JAVIS GATE:"];
// 0.440.0: a message an outside AI (ChatGPT, Claude...) posted through Javis Gate starts with
// "[GỬI QUA JAVIS GATE: <name>. ...]" (server/chat_bridge.py). The block is stripped like the others;
// this reads the name back so the bubble can say who sent it.
const _KHOI_GATE = _KHOI_NGU_CANH[_KHOI_NGU_CANH.length - 1];   // the Javis Gate block, last in the list
function nguonGate(text) {
  const t = String(text == null ? "" : text).replace(/^\s+/, "");
  if (!t.startsWith(_KHOI_GATE + " ")) return "";
  const m = /^([^.\]\n]{1,40})/.exec(t.slice(_KHOI_GATE.length + 1));
  return m ? m[1].trim() : "";
}

// Gỡ mấy khối đó ra để lấy lại ĐÚNG câu người dùng đã gõ.
//
// Vì sao cần: lúc gõ, `appendUserMessage` nhận chữ sạch nên bong bóng đúng. Nhưng mở lại hội
// thoại cũ (F5, bấm vào một cuộc trong danh sách) thì `loadSession` dựng bong bóng từ chữ
// SERVER LƯU - tức là bản đã kèm khối. Và khối "file đang ghim" được gửi lại MỖI LƯỢT, nên
// hội thoại càng dài thì càng nhiều bong bóng chỉ toàn chữ máy, còn thanh mốc hội thoại thành
// một dãy dòng giống hệt nhau "[FILE ĐANG MỞ trong trình sửa..." - không nhìn ra câu nào với
// câu nào. Đó đúng là cảnh chủ repo chụp lại (2026-08-12).
//
// Cắt ở ĐÂY chứ không ở từng nơi gọi: hàm này là cửa duy nhất dựng bong bóng người dùng, nên
// mọi đường (gõ mới, F5, mở hội thoại cũ) đi qua cùng một chỗ. Và vì `dataset.text` cũng sạch
// theo, ba thứ đọc ké nó được sửa luôn: thanh mốc hội thoại, nút gửi lại, nút sửa câu hỏi -
// trước đây "gửi lại" một câu cũ là gửi kèm nguyên khối rồi bị chèn thêm khối mới lần nữa.
function chuNguoiGo(text) {
  let s = String(text == null ? "" : text);
  for (let vong = 0; vong < 4; vong++) {   // ghim + đính kèm có thể lồng nhau
    const t = s.replace(/^\s+/, "");
    if (!_KHOI_NGU_CANH.some(k => t.startsWith(k))) break;
    const i = t.indexOf("]\n\n");
    if (i < 0) break;   // không thấy chỗ kết thúc → thà giữ nguyên còn hơn cắt mất câu hỏi
    s = t.slice(i + 3);
  }
  return s;
}
// Chiều ngược của chuNguoiGo: đọc lại DANH SÁCH FILE ĐÍNH KÈM từ khối "[File đính kèm ...]"
// mà sendMessage đã chèn vào đầu tin. Server chỉ lưu chữ đã gửi, không lưu riêng đính kèm,
// nên đây là nguồn duy nhất để mở lại hội thoại mà bong bóng vẫn còn ảnh và thẻ file.
//
// Mỗi dòng "- <đường dẫn stage>" là một file. Tên file = đoạn cuối đường dẫn (nhận cả "/" lẫn
// "\" vì máy chủ có thể là Windows). Ảnh trỏ về /upload/raw?name=<tên> - đúng URL mà /upload
// đã trả lúc tải lên, nên xem lại được y như tin vừa gửi; stage bị dọn thì rơi vào khung
// "không còn xem lại được" như mọi ảnh cũ khác.
const _ANH_EXT = /\.(png|jpe?g|gif|webp|bmp)$/i;
function docDinhKem(text) {
  const out = [];
  let s = String(text == null ? "" : text);
  for (let vong = 0; vong < 4; vong++) {
    const t = s.replace(/^\s+/, "");
    if (!_KHOI_NGU_CANH.some(k => t.startsWith(k))) break;
    const i = t.indexOf("]\n\n");
    if (i < 0) break;
    const khoi = t.slice(0, i);
    if (khoi.startsWith("[File đính kèm")) {
      khoi.split("\n").forEach(dong => {
        const m = /^- (.+)$/.exec(dong.trim());
        if (!m) return;
        const ten = m[1].trim().split(/[\\/]/).pop();
        if (!ten) return;
        out.push({ name: ten, kind: _ANH_EXT.test(ten) ? "image" : "file",
                   url: "/upload/raw?name=" + encodeURIComponent(ten) });
      });
    }
    s = t.slice(i + 3);
  }
  return out;
}
window.JavisChuNguoiGo = chuNguoiGo;   // console.js dùng lại khi dựng bản xem trước hội thoại

// Ảnh/file đính kèm hiện NGAY TRONG bong bóng tin của người dùng.
//
// Trước đây ô này trỏ vào `URL.createObjectURL(file)` - một URL chỉ sống trong tab đang mở,
// và `clearAttachments()` thu hồi nó ngay sau khi gửi. Nên ảnh vừa gửi đã hỏng, F5 một cái
// là mất hẳn (lịch sử chỉ lưu tên + loại), và cũng không bấm phóng to được. Nay ảnh trỏ vào
// `/upload/raw` - chính file trong thư mục stage tạm trên máy chủ - nên xem lại được sau khi
// tải lại trang, và bọc trong `a.jv-img-link` để dùng chung lightbox với mọi ảnh khác.
//
// Staging là chỗ trung chuyển, bị dọn sau vài ngày. Ảnh 404 KHÔNG được để trơ thành ô vỡ:
// `vaAnhHong` đổi nó thành một khung nói thẳng là không xem lại được nữa.
function attachHtml(attachments) {
  if (!attachments || !attachments.length) return "";
  return `<div class="msg-attach">` + attachments.map(a => {
    const url = a.url || a.preview || "";
    if (a.kind === "image" && url) {
      const _u = escapeHtml(url), _t = escapeHtml(a.name || "");
      return `<a class="jv-img-link att-img" href="${_u}" data-img-ten="${_t}"`
        + ` target="_blank" rel="noopener" data-i18n-title="chat.att_zoom"`
        + ` title="${escapeHtml(t("chat.att_zoom"))}">`
        + `<img src="${_u}" alt="${_t}" loading="lazy"></a>`;
    }
    // Ảnh KHÔNG còn URL nào (tin cũ lưu từ bản trước, chỉ có tên + loại): nói thẳng là hết
    // xem lại được, chứ đừng giả vờ nó là một file đính kèm bình thường.
    if (a.kind === "image") return anhHetHan(a.name);
    if (/^\/upload\/raw\?name=[^&#]+$/.test(url) && /\.(?:xls[xm]?|xlxs|csv)$/i.test(a.name || "")) {
      const name = new URLSearchParams(url.split("?")[1]).get("name");
      const href = "/upload/raw?name=" + encodeURIComponent(name) + "&amp;dl=1";
      const label = escapeHtml(a.name);
      const member = typeof window !== "undefined" && window.JavisAccount?.member();
      const open = member ? label : `<button class="file-tag" type="button" data-sheet-upload="${escapeHtml(name)}">${ic("file-text")} ${label}</button>`;
      return open + `<a class="file-tag" href="${href}" download="${label}">${escapeHtml(t("common.download"))}</a>`;
    }
    return `<span class="file-tag">${ic("file-text")} ${escapeHtml(a.name || "")}</span>`;
  }).join("") + `</div>`;
}
document.addEventListener("click", (event) => {
  const button = event.target.closest?.(".msg-attach button[data-sheet-upload]");
  if (!button) return;
  window.JavisNapCham.goi("editor", () => window.JavisFileEditor.openUpload(button.dataset.sheetUpload))
    .catch(() => window.JavisToast?.(t("dv.err_network")));
});
// `data-i18n*` đi KÈM chữ đã dịch sẵn, không thay nó: từ điển nạp bằng fetch nên tin dựng lại
// lúc F5 có thể vẽ TRƯỚC khi từ điển về, và khi đó `t()` trả về chính cái khoá. Có thuộc tính
// này thì lượt quét `applyDom()` lúc từ điển về sẽ chữa lại - đúng lưới đã dựng ở 0.52.2.
function anhHetHan(ten) {
  return `<span class="att-mat" data-i18n-title="chat.att_gone_hint"`
    + ` title="${escapeHtml(t("chat.att_gone_hint"))}">`
    + `${ic("image")}<span class="att-mat-ten">${escapeHtml(ten || "")}</span>`
    + `<span class="att-mat-note" data-i18n="chat.att_gone">`
    + `${escapeHtml(t("chat.att_gone"))}</span></span>`;
}
// File tạm đã bị dọn -> ảnh 404. Thay thẻ <img> bằng khung "không còn xem lại được" thay vì
// để trình duyệt vẽ ô ảnh vỡ (người dùng đọc ô vỡ thành "app hỏng", không thành "hết hạn").
function vaAnhHong(root) {
  if (!root) return;
  root.querySelectorAll(".msg-attach img").forEach(img => {
    img.addEventListener("error", () => {
      const link = img.closest("a.att-img") || img;
      const ten = img.getAttribute("alt") || "";
      const tam = document.createElement("span");
      tam.innerHTML = anhHetHan(ten);
      if (link.parentNode) link.replaceWith(tam.firstElementChild || tam);
    }, { once: true });
  });
}

function appendUserMessage(text, attachments, ts, via) {
  const nguon = via || nguonGate(text);
  text = chuNguoiGo(text);
  const div = document.createElement("div");
  div.className = "msg msg-user";
  div.dataset.text = text || "";   // giữ nguyên văn để tua lại đúng chữ gốc
  const attHtml = attachHtml(attachments);
  // Tin dài (>10 dòng hoặc >900 ký tự) thu gọn lại, bấm "Xem thêm" để mở (chat-acts.js, dùng chung với trang Nhóm)
  const isLong = window.JavisActs.isLongText(text);
  const textHtml = text
    ? `<div class="utext${isLong ? " clamped" : ""}">${window.JavisQuote ? window.JavisQuote.utextHtml(text, escapeHtml) : escapeHtml(text)}</div>` +
      (isLong ? window.JavisActs.clampButtonHtml(false) : "")
    : "";
  const nhanNguon = nguon ? `<div class="msg-via">${escapeHtml(window.t("chat.via_gate", { src: nguon }))}</div>` : "";
  div.innerHTML = `${nhanNguon}<div class="bubble">${textHtml}${attHtml}</div>` +
    actsHtml("user", ts === undefined ? Date.now() : ts, !!(text || "").trim());
  if (nguon) div.classList.add("msg-gate");
  vaAnhHong(div);
  chatAppend(div); scrollBottom(true);
  return div;   // 2026-11-30: callers draw on it (the assistant's emoji chips, the voice receipt)
}
// 0.206.0: send more while Javis is working. The message is stored and shown at once; its small status line follows
// what the server reports: read by the running turn, or waiting to run right after it.
let _boSungSeq = 0;
const _boSungEl = {};   // client_id or "s<steer_id>" -> the status line of that message
const _steerSent = {};  // by client_id, until steer_ack
// `goal`: a /goal runs in this chat, so the message joins the goal (server never runs it as its own turn).
// `toCloud`: sends it to a Cloud turn (cloud-execution.js more).
function guiBoSung(msg, atts, goal, toCloud) {
  const sid = savedSessionId, brain = currentBrainPath();
  const tep = (atts || []).filter(a => a.path);
  let chu = String(msg || "");
  if (toCloud) chu = chu || window.t("execution.readUploads");
  else if (tep.length) chu += (chu ? "\n\n" : "") + tep.map(a => "\uD83D\uDCCE " + a.path).join("\n");
  if (!chu.trim() || !sid || !toCloud && (!ws || ws.readyState !== WebSocket.OPEN)) return false;
  const cid = "bs" + (++_boSungSeq) + "-" + Date.now().toString(36);
  chatInput.value = ""; chatInput.style.height = "auto";
  if (tep.length) clearAttachments();
  appendUserMessage(msg, tep);
  const _ds = chatArea.querySelectorAll(".msg-user"), div = _ds[_ds.length - 1];
  const entry = recordTurn("user", toCloud ? msg : chu, tep);
  if (div) {
    div.classList.add("msg-steer");
    const note = document.createElement("div");
    note.className = "steer-note";
    note.textContent = window.t("app.steer_sent");
    div.appendChild(note);
    _boSungEl[cid] = note;
    _steerSent[cid] = { div, note, entry, sid, text: chu, goal: !!goal };
  }
  if (toCloud) {
    toCloud(chu, atts, cid).then(d => trangThaiBoSung({ ...d, type: "steer_ack", client_id: cid }), e => {
      if (savedSessionId !== sid) return keepUnsentDraft(sid, brain, msg, atts, false);
      if (div) div.remove();
      convo = convo.filter(m => m !== entry); persistSession();
      chatInput.value = msg + (chatInput.value ? "\n" + chatInput.value : "");
      pendingAttachments = atts.concat(pendingAttachments); renderChips();
      syncActiveUI();
      window.JavisExecution.release(sid, e.message);
    });
  } else ws.send(JSON.stringify({ action: "steer", session_id: sid, message: chu, client_id: cid, goal: !!goal }));
  syncActiveUI();
  return true;
}
function trangThaiBoSung(data) {
  const ghi = (el, key) => { if (el) el.textContent = window.t(key); };
  if (data.type === "steer_ack") {
    const el = _boSungEl[data.client_id], sent = _steerSent[data.client_id];
    if (sent && sent.over) return;   // its turn was faster than this answer
    if (el && data.steer_id) _boSungEl["s" + data.steer_id] = el;
    if (data.steer_id) steerActs("arm", data.steer_id, sent, data.can_now);
    // Without an id a Cloud session is getting it; should that fail, a second ack has one.
    if (data.steer_id || data.mode !== "live") delete _steerSent[data.client_id];
    ghi(el, data.mode === "live" ? "app.steer_live" : data.mode === "goal" ? "app.steer_goal" :
      data.mode === "now" ? "app.steer_turn" : "app.steer_after");
  } else if (data.type === "steer_recalled") {
    steerActs("gone", data.ids);
  } else {
    steerActs("disarm", data.ids);
    // The running /goal round read the owner's message: its verdict now covers it (chat-lenh.js boSungDaDoc).
    if (data.type === "steer_read") { try { if (window.JavisLenh) window.JavisLenh.boSungDaDoc(data.session_id); } catch (e) {} }
    const key = data.type === "steer_read" ? "app.steer_read" : data.type === "steer_sent" ? "app.steer_live" :
      data.type === "steer_dropped" ? (data.failed ? "app.steer_failed" : "app.steer_dropped") : "app.steer_turn";
    (data.ids || []).forEach(id => ghi(_boSungEl["s" + id], key));
    // A message that waited without a steer id (too many queued) is named by the client_id it was sent with.
    (data.client_ids || []).forEach(c => { ghi(_boSungEl[c], key); if (_steerSent[c]) _steerSent[c].over = true; });
  }
  if (data.type === "steer_turn" || data.mode === "now") window.JavisExecution?.below(data, _boSungEl, chatAppend, convo, persistSession);
}
// Buttons of a message not read yet (steer-acts.js, fetched with the first one). Calls keep their order.
let _steerActs = null;
function steerActs(op, ...args) {
  if (!_steerActs) {
    if (op !== "arm" && !(op === "redraw" && turns[args[0]]?.running)) return;
    _steerActs = window.JavisNapCham.cho("steeracts").then(() => window.JavisSteerActs({
      chatArea, notes: _boSungEl, notice: ghiChuThoang, sameText: _chuanTinSo, sid: () => savedSessionId,
      convo: () => convo, changed: (sid) => { persistSession(); _phienCache.delete(sid); notifySessions(); },
    }));
    _steerActs.catch(() => { _steerActs = null; });
  }
  _steerActs.then(a => a[op](...args)).catch(() => {});
}
// 0.455.0: a message sent while Javis works was read by the running turn (steer_read). The step block and answer
// bubble of that turn were drawn before the message, so the answer to it showed ABOVE it and the owner thought it had
// not been done (04/11/2026). The server stores that answer after the message, so move both below it, the same order
// a reload shows. The activity chip stays last. chatAppend on a node already in the chat moves it, nothing is redrawn.
function moveTurnBelow(t) {
  [t.buocEl, t.bubble].forEach((el) => { if (el && el.isConnected) chatAppend(el); });
  if (activityEl && activityEl.isConnected) chatAppend(activityEl);
  scrollBottom();
}
// 0.173.1: one automatic /goal round as a collapsible line with a Stop goal button (chat-lenh.js draws the
// HTML). `live`: drawn while the goal runs, so the button works; restored rounds show it disabled.
function appendGoalRound(round, live) {
  const div = document.createElement("div");
  div.className = "msg msg-goal-round";
  const active = !!(live && window.JavisLenh && window.JavisLenh.dangCoMucTieu());
  div.innerHTML = window.JavisLenh.vongHtml(round, active);
  const btn = div.querySelector(".goal-round-stop");
  if (btn) btn.addEventListener("click", () => { if (window.JavisLenh) window.JavisLenh.dungMucTieu(); });
  chatAppend(div); scrollBottom(true);
  return div;
}
// brain (tuỳ chọn): brain của HỘI THOẠI chứa tin này. Bỏ trống = brain đang chọn (tin mới).
// Truyền vào khi dựng lại tin CŨ, để ảnh trong tin phân giải theo đúng brain của nó thay vì
// brain đang chọn - nếu không thì mở hội thoại cũ ở brain khác là ảnh 404 rồi biến thành ô xám.
// 0.202.1: plays the voice note of a reminder pushed into the open chat. A browser that blocks autoplay
// leaves the player in place to press.
function ringReminder(el, raw) {
  if (!el || !/JAVIS_VIEC:[^>]*"kind":\s*"reminder"/.test(raw)) return;
  const a = el.querySelector("audio.jv-audio");
  if (!a) return;
  try { const p = a.play(); if (p && p.catch) p.catch(function () {}); } catch (e) { /* autoplay blocked */ }
}
// 0.203.0 (incoming-call.js): "Javis calls you at a set time". Answer = press the mic, and the call's first line asks
// Javis to read the reminder aloud. Already in a call: nothing rings, the message is in the chat.
let _goiDenMoDau = "";
function layMoDauGoiDen() { const s = _goiDenMoDau; _goiDenMoDau = ""; return s; }
function goiDenTheoLich(raw) {
  const IC = window.JavisIncomingCall;
  const c = IC ? IC.parse(raw) : null;
  if (!c || handsFree) return false;
  IC.show({ title: c.title, t: window.t, onAnswer: () => {
    if (handsFree) return;
    const moDau = IC.script(c, window.t);
    if (voiceMode === "live") { _goiDenMoDau = moDau; voiceBtn.click(); }
    else { voiceBtn.click(); if (handsFree) sendMessage(moDau); }
  } });
  return true;
}
function appendJavisMessage(text, ts, brain) {
  // Tin do việc nền đẩy về mang khối ẩn JAVIS_VIEC (chat-viec.js): bóc ra để vẽ thành THẺ việc
  // (icon trạng thái, tên việc, nút mở trang Việc) thay cho bong bóng chữ trơn (0.64.48).
  const tv = window.JavisViec ? window.JavisViec.tach(text) : { clean: text, viec: null };
  // Thẻ mục tiêu (Resonance M4, chat-resonance.js): bóc khối JAVIS_RESONANCE rồi vẽ thẻ sống dưới bong bóng.
  const tr = window.JavisResonance ? window.JavisResonance.tach(tv.clean) : { clean: tv.clean, cards: [] };
  tv.clean = tr.clean;
  // 0.190.0: the "Đã nhớ · Hoàn tác" line (chat-nho.js): a pushed message with a JAVIS_NHO block is drawn as that line.
  const tn = window.JavisNho ? window.JavisNho.tach(tv.clean) : { clean: tv.clean, nho: null };
  tv.clean = tn.clean;
  // 0.200.0: the "Đã tạo · Hoàn tác" line for schedules, loops, partners, workflows and skills (chat-doi.js).
  const td = window.JavisDoi ? window.JavisDoi.tach(tv.clean) : { clean: tv.clean, doi: null };
  tv.clean = td.clean;
  const div = document.createElement("div");
  div.className = "msg msg-javis";
  // Phiên bản ẢNH của tin này (0.65.33, xem markdownToHtml): tin cũ dựng lại dùng đúng mốc giờ của
  // nó nên tải lại trang vẫn trúng cache; tin mới mang mốc giờ mới nên ảnh vừa sửa luôn tải lại.
  div.dataset.anhV = String(ts === undefined ? Date.now() : (ts || ""));
  div.innerHTML = `<div class="bubble">${markdownToHtml(tv.clean, brain, div.dataset.anhV)}</div>` +
    actsHtml("javis", ts === undefined ? Date.now() : ts, !!lastUserText().trim());
  if (tv.viec) window.JavisViec.ve(div, tv.viec);
  for (const c of tr.cards) window.JavisResonance.ve(div, c);
  if (tn.nho) window.JavisNho.ve(div, tn.nho);
  if (td.doi) window.JavisDoi.ve(div, td.doi);
  div.dataset.md = tv.clean || "";   // copy nội dung markdown, không chép marker việc nền
  chatAppend(div); scrollBottom();
  return div;
}
// Bong bóng LỖI. KHÔNG nhét icon vào appendJavisMessage: hàm đó chạy nội dung qua
// markdownToHtml, mà bộ render escape HTML - thẻ <svg> sẽ hiện thành chữ, và chữ nào
// escape sẵn trước khi truyền vào thì bị escape lần hai (user đọc ra "&quot;" giữa
// câu log). Nên phần chữ đi đúng đường markdown như mọi tin khác, icon gắn riêng vào
// bong bóng bằng HTML thật.
function appendJavisError(text) {
  const div = appendJavisMessage(text);
  const bubble = div.querySelector(".bubble");
  if (bubble) bubble.insertAdjacentHTML("afterbegin", ic("triangle-alert", { cls: "ic-warn" }) + " ");
  return div;
}
// Bong bóng trả lời của lệnh "/" hệ thống (chat-lenh.js). CỤC BỘ: không gửi cho model, không lưu
// vào hội thoại - đóng tab là hết, như dòng kết quả của một lệnh trong terminal. Không có hàng
// nút dưới bong bóng (gửi lại / sửa / copy) vì đó không phải một lượt trò chuyện.
function appendLenhReply(md) {
  const div = document.createElement("div");
  div.className = "msg msg-javis msg-lenh";
  div.innerHTML = `<div class="bubble">${markdownToHtml(String(md || ""))}</div>`;
  div.dataset.md = String(md || "");
  chatAppend(div); scrollBottom(true);
  return div;
}
function createStreamingBubble() {
  const div = document.createElement("div");
  div.className = "msg msg-javis";
  div.dataset.anhV = String(Date.now());   // giữ nguyên suốt lượt stream: ảnh không nạp lại mỗi khung
  div.innerHTML = `<div class="bubble"></div>` +
    actsHtml("javis", Date.now(), !!lastUserText().trim());
  chatAppend(div); scrollBottom();
  return div;
}
// anhV (0.65.33): "phiên bản" ảnh của bong bóng, gắn vào đường /files/raw của ảnh. Chủ dự án báo
// 02/10: AI sửa ảnh rồi GHI ĐÈ đúng đường dẫn cũ thì khung chat vẫn hiện ảnh cũ tới khi tải lại
// trang, vì cùng một URL thì trình duyệt dùng lại ảnh đã nạp. Mỗi bong bóng một phiên bản là đủ:
// tin mới luôn tải ảnh mới, còn tin cũ giữ URL cũ nên không tải lại vô cớ.
function markdownToHtml(text, brain, anhV) {
  // Render đầy đủ (markdown + tô màu code + artifact) nằm ở chat-render.js.
  if (typeof window.mdToHtml === "function") return window.mdToHtml(text, brain, { chat: true, anhV: anhV ? String(anhV) : "" });
  // Fallback nếu chat-render.js chưa nạp: bộ render gọn cũ (không có artifact).
  const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const safeHref = (x) => /^(https?:\/\/|mailto:|\/)/i.test((x || "").trim()) ? x : "";
  // 1) Tách & giữ code block ```...``` ra placeholder để không bị xử lý nhầm
  const blocks = [];
  text = text.replace(/```(?:\w+)?\n?([\s\S]*?)```/g, (_, code) => {
    blocks.push(`<div class="code-wrap"><button class="code-copy" type="button">⧉ Copy</button><pre class="code-block">${esc(code.replace(/\n$/, ""))}</pre></div>`);
    return ` B${blocks.length - 1} `;
  });

  // 2) Bảng markdown |a|b| với dòng phân cách |---|
  text = text.replace(
    /(^\|.+\|[ \t]*\n\|[ \t:|-]+\|[ \t]*\n(?:\|.*\|[ \t]*\n?)*)/gm,
    (tbl) => {
      const rows = tbl.trim().split("\n").filter(r => r.trim());
      const cells = r => r.replace(/^\||\|$/g, "").split("|").map(c => c.trim());
      const head = cells(rows[0]);
      const body = rows.slice(2).map(cells);
      const th = head.map(c => `<th>${esc(c)}</th>`).join("");
      const trs = body.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join("")}</tr>`).join("");
      return ` T${blocks.push(`<table class="md-table"><thead><tr>${th}</tr></thead><tbody>${trs}</tbody></table>`) - 1} `;
    }
  );

  // 2b) Ảnh + link: giữ qua placeholder (NUL) để URL không bị escape. Đường dẫn vault -> /files/raw.
  const _fileUrl = (p) => `/files/raw?brain=${encodeURIComponent(brain || currentBrainPath())}&path=${encodeURIComponent((p || "").replace(/^\.?\//, ""))}`;
  const _resolveSrc = (s) => { s = (s || "").trim(); return /^(https?:|data:|blob:|\/)/i.test(s) ? s : _fileUrl(s); };
  const _imgHtml = (u, alt) => { const _h = safeHref(u); const _img = `<img class="chat-img" style="max-width:min(100%,440px);border-radius:8px;display:block;margin:6px 0;cursor:zoom-in" src="${esc(u)}" alt="${esc(alt || "")}" loading="lazy">`; return _h ? `<a href="${esc(_h)}" target="_blank" rel="noopener">${_img}</a>` : _img; };
  text = text.replace(/!\[\[([^\]|]+?)(?:\|[^\]]*)?\]\]/g, (_m, name) => ` B${blocks.push(_imgHtml(_resolveSrc(name.trim()), name.trim())) - 1} `);
  text = text.replace(/!\[([^\]]*)\]\(([^)\s]+)[^)]*\)/g, (_m, alt, src) => ` B${blocks.push(_imgHtml(_resolveSrc(src), alt)) - 1} `);
  text = text.replace(/\[([^\]]+)\]\(([^)\s]+)[^)]*\)/g, (_m, t, href) => { href = href.trim(); const u = /^(https?:|mailto:)/i.test(href) ? href : _resolveSrc(href); return ` B${blocks.push(`<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>`) - 1} `; });

  // 3) Phần còn lại: escape rồi áp inline + list + heading
  let html = esc(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`(.+?)`/g, "<code>$1</code>")
    .replace(/^#{2,6} (.+)$/gm, "<h3>$1</h3>")
    .replace(/^\s*[-*] (.+)$/gm, "<li>$1</li>")
    .replace(/^\s*\d+[.)] (.+)$/gm, "<li>$1</li>")
    .replace(/(<li>[\s\S]*?<\/li>\n?)+/g, m => `<ul>${m}</ul>`)
    .replace(/\n{2,}/g, "<br><br>")
    .replace(/\n/g, "<br>");

  // 4) Trả lại các block/table đã giữ
  html = html.replace(/ [BT](\d+) (?:<br>)?/g, (_, i) => blocks[+i]);
  return html;
}
function escapeHtml(t) { return t.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;"); }
// ---- Chip hoạt động trong transcript (thay #toolBar cũ nằm ngoài #chatArea nên
//      biến mất khi phóng to chat). Chip là 1 "bong bóng" 3 chấm nhún + dòng trạng thái
//      + đồng hồ đếm giây, luôn nằm CUỐI khung chat, đi theo cả chế độ zoom. ----
let activityEl = null, activityT0 = 0, activityTimer = null;
// Thời lượng đọc được cho task dài: "45s" → "1m 56s" → "1h 30m 40s". Chủ repo báo (2026-08-24)
// việc nền chạy hàng chục phút mà đồng hồ đếm "1856s" thì không ai nhẩm ra là bao lâu.
function fmtElapsed(s) {
  if (s < 60) return s + "s";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), giay = s % 60;
  return (h ? h + "h " + m + "m " : m + "m ") + giay + "s";
}
// Chip hoạt động cuối khung chat. THAM SỐ LÀ HTML, không phải chữ thuần: nhiều chỗ
// gọi kèm icon (Icons.msg) nên textContent sẽ in nguyên thẻ <svg ...> ra màn hình.
// Chữ từ server BẮT BUỘC đi qua escapeHtml trước khi truyền vào đây.
// One line of a fixed size (.act-bubble). `wrap`: a notice to be read whole.
function showActivity(html, wrap) {
  if (!activityEl) {
    activityEl = document.createElement("div");
    activityEl.className = "msg msg-activity";
    activityEl.innerHTML =
      '<div class="act-bubble"><span class="act-dots"><i></i><i></i><i></i></span>' +
      '<span class="act-text"></span><span class="act-time"></span></div>';
    activityT0 = turns[savedSessionId]?.since || Date.now();   // a Cloud turn may be older than this page
    activityTimer = setInterval(() => {
      if (!activityEl) return;
      const s = Math.floor((Date.now() - activityT0) / 1000);
      // 3s đầu khỏi hiện số cho đỡ rối; câu chậm (CLI/MCP) thì thấy rõ đã đợi bao lâu
      activityEl.querySelector(".act-time").textContent = s >= 3 ? fmtElapsed(s) : "";
    }, 1000);
  }
  activityEl.classList.toggle("act-wrap", !!wrap);
  activityEl.querySelector(".act-text").innerHTML = html || window.t("app.act_processing");
  // Always last. Moved only when needed: putting it in again restarts its animation (a flicker).
  if (!activityEl.isConnected || newMsgBtn.previousSibling !== activityEl) chatAppend(activityEl);
  scrollBottom();
}
// Drawn before the dictionary came: put the words in.
window.addEventListener("javis:i18n", () => {
  const el = activityEl?.querySelector(".act-text");
  if (el) el.innerHTML = el.innerHTML.replace(/app\.act_\w+/, (k) => window.t(k));
});
// Khoi tien trinh cua MOT luot: danh sach cong cu da goi, nam ngay tren bong bong tra loi.
// Khac chip o tren: chip chi co mot dong (buoc moi ghi de buoc cu, het luot la xoa), con khoi
// nay GIU lai du buoc va song qua F5. Luot khong goi cong cu nao thi khong dung khoi nao.
function veKhoiBuoc(t, dangChay) {
  if (!t || !window.JavisSteps || !window.JavisSteps.tomTat(t.buoc).hien) return null;
  const moi = !t.buocEl?.isConnected;
  t.buocEl = window.JavisSteps.ve(t.buocEl, t.buoc, dangChay);
  if (moi) { chatAppend(t.buocEl); scrollBottom(); }
  return t.buocEl;
}
function hideActivity() {
  if (activityTimer) { clearInterval(activityTimer); activityTimer = null; }
  if (activityEl && activityEl.parentNode) activityEl.parentNode.removeChild(activityEl);
  activityEl = null;
}
// 0.388.0: the socket came back (the phone had switched apps) and the open chat's turn is still running on the server.
// The "connection lost" note had taken the activity chip and went away with it, and frames sent meanwhile never
// arrived, so the chat showed no sign of life until the answer landed and looked stopped. Draw the turn again: its
// chip, and the text the server has so far (from `hello`) in its bubble.
function redrawRunningTurn() {
  const sid = savedSessionId, t = sid ? turns[sid] : null;
  if (!t || !t.running) return;
  if (t.text) {
    if (!(t.bubble && t.bubble.isConnected)) t.bubble = createStreamingBubble();
    t.bubble.dataset.md = t.text;
    if (!dangTheoLoi()) t.bubble.querySelector(".bubble").innerHTML = markdownToHtml(t.text, undefined, t.bubble.dataset.anhV);
  }
  if (!activityEl) showActivity(t.text ? Icons.msg("pen-line", window.t("app.act_writing")) : window.t("app.act_thinking"));
  else chatAppend(activityEl);   // keep the chip under the bubble
  scrollBottom();
}
// A step of a Cloud turn can come twice: live, and from the stored events after the page was away. Draw it once.
function newCloudStep(t, ev) {
  if (!t || !ev.cloud_seq) return true;
  if (!t.cloudStep || t.cloudStep.run !== ev.cloud_run) t.cloudStep = { run: ev.cloud_run, drawn: new Set() };
  if (t.cloudStep.drawn.has(ev.cloud_seq)) return false;
  t.cloudStep.drawn.add(ev.cloud_seq);
  return true;
}
let cloudStepsEarly = {};   // steps read before `hello` said that the turn is running
// The steps of a running Cloud turn that this page did not see, from the stored events (cloud-execution.js).
function drawMissedSteps(sid, events) {
  const t = turns[sid];
  if (!_daChao) { cloudStepsEarly[sid] = (cloudStepsEarly[sid] || []).concat(events); return; }
  if (!t || !t.running || !window.JavisSteps) return;
  let now = "";
  events.forEach(ev => {
    if (!newCloudStep(t, ev)) return;
    const step = ev.type === "progress" ? { ...ev, type: "thinking" } : ev;
    if (!["thinking", "tool_call", "tool_result"].includes(step.type)) return;
    t.buoc = window.JavisSteps.nhan(t.buoc, step);
    if (step.type !== "tool_result") now = window.JavisSteps.nhanDong(step);
  });
  if (!now || sid !== savedSessionId) return;
  veKhoiBuoc(t, true);
  showActivity(escapeHtml(now));
}
window.JavisCloudSteps = drawMissedSteps;
function setProcessing(s) { isProcessing = s; sendBtn.disabled = s || sendBtn.dataset.wsLock === "1"; }
// workspace.js calls this after changing its lock, so send ends up disabled for the right reason.
window.JavisSyncActiveUI = syncActiveUI;
// composer-dictate.js reports a mic problem with the same passing note (0.230.0).
window.JavisNoteFlash = ghiChuThoang;
// 0.231.0: the box is emptied or filled from many places (send, restore after a dropped connection, slash menu,
// "ask again"...). Watching the value itself keeps the voice chat / send button right without touching each one.
(function () {
  if (typeof HTMLTextAreaElement === "undefined" || !(chatInput instanceof HTMLTextAreaElement)) return;
  const d = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value");
  if (!d || !d.get || !d.set) return;
  Object.defineProperty(chatInput, "value", {
    configurable: true,
    get() { return d.get.call(this); },
    set(v) { d.set.call(this, v); try { updateStopBtn(); } catch (e) {} },
  });
})();
try { updateStopBtn(); } catch (e) {}   // first paint: an empty box shows voice chat, not send

// ============================================
// Cuộn thông minh: chỉ tự cuộn khi user đang ở đáy; đang đọc lại phía trên thì
// KHÔNG giật xuống - hiện nút "↓ Tin mới" (sticky trong khung chat) để nhảy xuống.
// Nút được chèn lazy khi có tin đầu tiên → .transcript:empty::after vẫn hoạt động.
// The logic (follow only at the end, the jump button and its "New messages" look, holding the follow while the mouse
// is on a message) lives in chat-scroll.js, shared with the Team chat.
// ============================================
const newMsgBtn = document.createElement("button");
newMsgBtn.id = "newMsgBtn"; newMsgBtn.type = "button";

// _neoChenCu: lúc CHÈN NGƯỢC tin cũ (cuộn lên tải tiếp), mọi bong bóng dựng ra phải nằm
// TRƯỚC tin cũ nhất đang hiện chứ không phải cuối khung. Đặt cái neo ở đây thay vì thêm
// tham số cho appendUserMessage/appendJavisMessage: hai hàm đó được gọi từ cả chục chỗ, thêm
// tham số là mười chỗ phải nhớ truyền đúng.
let _neoChenCu = null, _dangChenCu = false, _dangDungLoat = false;
function chatAppend(el) {
  // Performance (2026-11-05): a bubble put in while a whole chat is built (opening it from History, F5) or while older
  // messages load above does not play the fade-in. 30-60 bubbles animating at once each became their own compositor
  // layer: traced at ~660 ms of layer work per chat switch on a 4x slowed CPU, more than layout and paint together.
  // A message that arrives live still fades in.
  if ((_dangDungLoat || _dangChenCu) && el && el.classList) el.classList.add("msg-tinh");
  if (newMsgBtn.parentNode !== chatArea) chatArea.appendChild(newMsgBtn);
  chatArea.insertBefore(el, _neoChenCu || newMsgBtn);
}
// Ngưỡng 90px: coi như "đang ở đáy" nên vẫn tự cuộn theo tin mới, và không hiện nút. Đang chèn ngược tin cũ
// (_dangChenCu): appendUserMessage/appendJavisMessage vẫn gọi scrollBottom theo thói quen, mà cuộn xuống đáy lúc này
// là quăng người đọc khỏi chỗ họ đang đứng, nên chat-scroll.js không cuộn khi suspended() đúng.
// _dangDungLoat (2026-11-05): a whole chat is being built at once (opening it, F5). Each bubble used to scroll to the
// bottom as it went in, and each of those scrolls made the browser lay out the whole chat again: 30 messages, 30
// layouts. Profiled on a 30-message chat that was 90% of the time to open it. The builder scrolls once at the end.
// Performance (2026-11-05): Alpine watches the whole page and walks every node added anywhere, looking for x- directives.
// Chat bubbles never carry one (they are built by hand here), yet opening a 30-message chat paid ~80 ms of that walk on a
// 4x slowed CPU. Alpine skips mutations whose target carries this flag (its own documented escape hatch), so bubbles
// going in or out of the chat area are no longer walked.
chatArea._x_ignoreMutationObserver = true;
// The flag above covers bubbles added to the chat area itself; what is written INTO a bubble after it went in is still
// walked. Building a whole chat (or a page of older messages) runs inside Alpine.mutateDom, which pauses the watcher for
// that synchronous call. No x- directive is ever built here, so nothing is missed.
function ngoaiAlpine(fn) {
  const A = window.Alpine;
  return A && typeof A.mutateDom === "function" ? A.mutateDom(fn) : fn();
}
const chatScroll = window.JavisChatScroll.attach(chatArea, {
  button: newMsgBtn, msg: ".msg", hold: ".msg-acts:hover, .jr-chat:hover", near: 90,
  suspended: () => _dangChenCu || _dangDungLoat,
});
function scrollBottom(force) { chatScroll.toBottom(force); }

// 0.444.1: chữ stream về từng mẩu vài ký tự (Claude Code từ 0.438.4, bộ não API 0.438.5, Grok/agy 0.438.6). Trước đây
// MỖI mẩu dựng lại markdown của CẢ câu trả lời, thay innerHTML rồi cuộn: bài 8.000 ký tự là khoảng 2.700 lần, đo riêng
// phần dựng chuỗi đã 1,6 giây CPU, cộng trình duyệt vẽ lại thì máy yếu đứng hình (khách báo 03/11/2026 "đơ cả máy").
// Giờ vẽ ngay mẩu đầu, sau đó gom: tối đa một lần mỗi 60-300 ms tuỳ độ dài bài. Chữ vẫn chảy đều, máy nhẹ hơn hàng trăm lần.
const _VE_STREAM_MS = (n) => (n < 2000 ? 60 : n < 8000 ? 150 : 300);
// 2026-11-10: and only the part still being written. Blocks that are finished (JavisStreamCut in chat-render.js) are
// rendered ONCE and stay in the bubble; each flush replaces just the nodes after a marker comment. Before, every flush
// parsed the whole answer and rebuilt the whole bubble, so the browser laid out 20,000 characters again each time
// (throttled phone: 43 long tasks for one long answer, none with this). The final `response` render still replaces
// the bubble with one full render, so what stays on screen is exactly what it was before.
function _streamFragment(html) {
  const r = document.createRange();
  r.selectNodeContents(document.body);
  return r.createContextualFragment(html);
}
function _veStreamNgay(t) {
  t._veLuc = Date.now();
  if (!t.bubble) return;
  const b = t.bubble.querySelector(".bubble");
  if (!b) return;
  const text = t.text || "", anhV = t.bubble.dataset.anhV;
  const cutOf = typeof window !== "undefined" ? window.JavisStreamCut : null;
  if (typeof cutOf !== "function") {     // chat-render.js not loaded: the old whole-bubble render
    b.innerHTML = markdownToHtml(text, undefined, anhV);
    if (t.bubble.isConnected) scrollBottom();
    return;
  }
  let st = b._jvStream;
  // Start over when the bubble was redrawn by someone else (the marker is gone) or the text is not the settled text
  // plus more (a new turn reusing the bubble, a rewrite).
  if (!st || st.mark.parentNode !== b || text.length < st.len || text.slice(0, st.len) !== st.src) {
    b.textContent = "";
    st = b._jvStream = { len: 0, src: "", mark: document.createComment("jv-stream-tail") };
    b.appendChild(st.mark);
  }
  const cut = cutOf(text, st.len);
  if (cut > st.len) {
    b.insertBefore(_streamFragment(markdownToHtml(text.slice(st.len, cut), undefined, anhV)), st.mark);
    st.len = cut;
    st.src = text.slice(0, cut);
  }
  while (st.mark.nextSibling) b.removeChild(st.mark.nextSibling);
  const tail = text.slice(st.len);
  if (tail.trim()) b.appendChild(_streamFragment(markdownToHtml(tail, undefined, anhV)));
  if (t.bubble.isConnected) scrollBottom();
}
function henVeStream(t) {
  if (!t || t._veHen) return;
  const cho = _VE_STREAM_MS((t.text || "").length) - (Date.now() - (t._veLuc || 0));
  if (cho <= 0) { _veStreamNgay(t); return; }
  t._veHen = setTimeout(() => { t._veHen = 0; _veStreamNgay(t); }, cho);
}
function huyVeStream(t) { if (t && t._veHen) { clearTimeout(t._veHen); t._veHen = 0; } }

// ============================================
// Copy code block / copy tin nhắn / xem thêm tin dài - event delegation
// (bubble re-render liên tục khi stream nên KHÔNG gắn handler từng nút)
// ============================================
// Shared with the Team chat and the code block Copy button (chat-acts.js): clipboard API, textarea fallback on plain HTTP.
function copyText(s) { return window.JavisActs.copy(s); }
function flashCopied(btn, label) {
  const old = btn.textContent;
  btn.innerHTML = ic("check", { cls: "ic-ok" }) + " " + window.t("app.copied");
  setTimeout(() => { btn.textContent = label || old; }, 1200);
}
// Bấm một nút trong hàng .msg-acts. Tua lại lấy chữ GỐC của tin người dùng (dataset.text)
// chứ không đọc lại DOM, vì tin dài đang thu gọn và tin Javis đã thành HTML.
function runMsgAct(btn) {
  const msgEl = btn.closest(".msg");
  if (!msgEl) return;
  const act = btn.dataset.act;
  if (act === "quote") {
    // Bôi đen một đoạn TRONG tin này thì trích đúng đoạn đó; không thì trích cả tin. Tin Javis lấy
    // markdown gốc (dataset.md), không lấy chữ đã vẽ, để đoạn trích còn nguyên đậm, danh sách, link.
    const chon = window.JavisActs.selectedIn(msgEl);
    const b = msgEl.querySelector(".bubble");
    const ca = msgEl.classList.contains("msg-javis")
      ? window.JavisVisibleMarkdown(msgEl.dataset.md || (b ? b.innerText : ""))
      : (window.JavisQuote ? window.JavisQuote.tach(msgEl.dataset.text || (b ? b.innerText : "")).rest
                           : (msgEl.dataset.text || ""));
    const text = (chon || ca || "").trim();
    if (!text) return;
    _quote = { text };
    renderChips();
    try { chatInput.focus(); } catch (e) {}
    return;
  }
  if (act === "copy") {
    const b = msgEl.querySelector(".bubble");
    // Tin Javis giữ markdown gốc trong dataset.md: copy bản đó để bài viết dán sang
    // CMS/website còn nguyên heading, đậm, link, bảng. Metadata ẩn chỉ có ở tin Javis;
    // chữ người dùng phải giữ nguyên, kể cả khi họ thật sự gõ cú pháp HTML comment.
    if (b) {
      const value = msgEl.classList.contains("msg-javis")
        ? window.JavisVisibleMarkdown(msgEl.dataset.md || b.innerText)
        : (msgEl.dataset.text || b.innerText);
      copyText(value).then(() => flashCopied(btn, "⧉"));
    }
    return;
  }
  if (act === "pin") { doiGhim(msgEl, btn); return; }
  if (act === "speak") { docThanhTieng(msgEl, btn); return; }
  // Chi tin NGUOI DUNG mang nut tua lai, nen chu goc luon nam ngay tren chinh no.
  // Truoc day con mot nhanh nguoc len tim tin nguoi dung gan nhat - do la duong cua nut "tra
  // loi lai cau hoi phia tren" o tin Javis, da bo o 0.52.13.
  const text = msgEl.dataset.text || "";
  if (!text) return;
  if (act === "rewind") tuaLai(msgEl, text);
}
// 0.374.0: pin an answer into the chat's table of contents (the marks rail lists pinned answers among the questions).
// The bubble carries data-pinned="1"; the convo entry keeps `pinned` so a reload from local storage still shows it.
// A pin changes an attribute, not the chat's children, so the rail is told with a "jv-pins" event on #chatArea.
function datGhim(msgEl, on) {
  if (!msgEl) return;
  if (on) msgEl.dataset.pinned = "1"; else delete msgEl.dataset.pinned;
  const b = msgEl.querySelector('.msg-act[data-act="pin"]');
  if (b) {
    b.classList.toggle("on", !!on);
    b.title = window.t(on ? "cact.unpin" : "cact.pin");
  }
  try { chatArea.dispatchEvent(new CustomEvent("jv-pins")); } catch (e) {}
}
async function doiGhim(msgEl, btn) {
  const mid = msgEl.dataset.mid, sid = msgEl.dataset.sid || savedSessionId;
  if (!mid || !sid || btn.disabled) return;
  const on = msgEl.dataset.pinned !== "1";
  datGhim(msgEl, on);   // show it at once; put it back if the server says no
  btn.disabled = true;
  let ok = false, loi = "";
  try {
    const r = await fetch(`/sessions/${encodeURIComponent(sid)}/messages/${encodeURIComponent(mid)}/pin`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pinned: on }) });
    const d = await r.json().catch(() => ({}));
    ok = r.ok && d.ok; loi = d.error || "";
  } catch (e) { loi = String(e); }
  btn.disabled = false;
  if (!ok) { datGhim(msgEl, !on); alert(loi || window.t("cact.pin_failed")); return; }
  const entry = (msgEl._jr && msgEl._jr.entry) || convo.find(x => x && x.role === "javis" && String(x.mid) === String(mid));
  if (entry) { entry.pinned = on; persistSession(); }
  // 2026-11-24: the pin bar above the chat (chat-pins.js) reads the list again once the server has it.
  try { chatArea.dispatchEvent(new CustomEvent("jv-pins-saved")); } catch (e) {}
}
// 2026-11-24 (owner, Zalo screenshots, "cả cộng sự cả hội thoại"): what the pin bar above the chat (chat-pins.js) needs from here:
// the open chat, its older messages (a tap on a pin not loaded yet pages back to it) and the pin mark on a bubble when
// the bar unpins or moves a pin.
window.JavisChatPinHost = {
  sid: () => savedSessionId,
  hasOlder: () => !!(_tinCu && _tinCu.con && _tinCu.sid === savedSessionId),
  busy: () => !!(_tinCu && _tinCu.dangTai),
  loadOlder: () => taiTinCu(),
  mark(mid, on) {
    const el = [...chatArea.querySelectorAll(".msg-javis[data-mid]")].find(x => String(x.dataset.mid) === String(mid));
    if (el) datGhim(el, on);
    const entry = (el && el._jr && el._jr.entry) || convo.find(x => x && x.role === "javis" && String(x.mid) === String(mid));
    if (entry) { entry.pinned = on; persistSession(); }
  },
};
// 0.374.0: read one answer aloud, whatever the "read answers aloud" setting says (force). Pressing again while it is
// still reading stops it. The button shows a stop square while that answer is being read.
let _docTin = null;
function docThanhTieng(msgEl, btn) {
  // Same answer pressed again = stop, even before the first audio has arrived (isSpeaking() is still false then).
  const dangDocTinNay = !!(_docTin && _docTin.el === msgEl);
  voice.stopSpeaking();
  if (_docTin) { clearInterval(_docTin.hen); veNutDoc(_docTin.btn, false); _docTin = null; }
  if (dangDocTinNay) return;
  const b = msgEl.querySelector(".bubble");
  const text = window.JavisVisibleMarkdown(msgEl.dataset.md || (b ? b.innerText : "")).trim();
  if (!text) return;
  voice.speak(text, { force: true });
  veNutDoc(btn, true);
  const cua = { el: msgEl, btn };
  // Watch for the end: the voice queue has no per-request callback, so poll it. A grace period covers the moment
  // before the first audio starts, when isSpeaking() is still false.
  const batDau = Date.now();
  cua.hen = setInterval(() => {
    if (Date.now() - batDau < 4000 || voice.isSpeaking()) return;
    clearInterval(cua.hen); veNutDoc(btn, false);
    if (_docTin === cua) _docTin = null;
  }, 500);
  _docTin = cua;
}
function veNutDoc(btn, on) {
  if (!btn) return;
  btn.classList.toggle("on", !!on);
  btn.title = window.t(on ? "cact.stop_speak" : "cact.speak");
  btn.innerHTML = ic(on ? "square" : "volume-2");
}
// Put a question back in the composer, NOT sent, so it can be edited first.
function datVaoONhap(text) {
  chatInput.value = text;
  chatInput.style.height = "auto";
  chatInput.style.height = Math.min(chatInput.scrollHeight, 200) + "px";
  try { chatInput.focus(); chatInput.setSelectionRange(text.length, text.length); } catch (e) {}
}
// 0.349.0: Rewind (owner, 27/10/2026). Delete this question and everything after it on the server (the engines'
// threads too), redraw the chat from what is left, and put the question back in the composer: the conversation goes
// on from there. It replaces "Send again" and "Edit": sending the restored question unchanged is the old resend.
// Deleting cannot be undone, so it asks first, and it waits while Javis is answering (Stop first).
async function tuaLai(msgEl, text) {
  if (isProcessing) { alert(window.t("cact.rewind_busy")); return; }
  const sid = savedSessionId;
  if (!sid) { datVaoONhap(text); return; }
  if (!confirm(window.t("cact.rewind_confirm"))) return;
  // The bubble knows only the text, so the server finds the question by it, counted from the end: nth = how many
  // later questions carry the same text.
  const sau = [...chatArea.querySelectorAll(".msg-user")];
  const nth = sau.slice(sau.indexOf(msgEl) + 1).filter(el => (el.dataset.text || "") === text).length;
  const fd = new FormData();
  fd.append("text", text);
  fd.append("nth", String(nth));
  let d = null;
  try {
    const r = await fetch(`/sessions/${encodeURIComponent(sid)}/rewind`, { method: "POST", body: fd });
    d = await r.json();
  } catch (e) { d = { error: String(e && e.message || e) }; }
  if (!d || !d.ok) {
    alert(d && d.ly_do === "dang_chay" ? window.t("cact.rewind_busy") : window.t("cact.rewind_fail") + ((d && d.error) || ""));
    return;
  }
  if (savedSessionId === sid) await openStoredSession(sid);
  datVaoONhap(text);
}
chatArea.addEventListener("click", (e) => {
  const t = e.target;
  const actBtn = t.closest && t.closest(".msg-act");
  if (actBtn) { runMsgAct(actBtn); return; }
  const quoted = t.closest && t.closest(".msg-user .uquote");
  if (quoted) { jumpToQuoted(quoted); return; }
  // The code block Copy button (chat-render.js) and "Show more" on a long message (chat-acts.js) are handled on the
  // document, so they work in every chat container.
});
// Owner, 2026-11-14: a tap on the quote at the top of a sent message scrolls back to the exact words it quotes in the
// answer above and marks them for a moment (quote-jump.js). Not on screen any more: older pages load until it is.
function jumpToQuoted(qEl) {
  const J = window.JavisQuoteJump;
  const msgEl = qEl.closest(".msg");
  if (!J || !msgEl || J.selecting(qEl)) return;
  const quote = window.JavisQuote ? window.JavisQuote.tach(msgEl.dataset.text || "").quote : "";
  J.go({
    quote: quote || qEl.textContent,
    candidates: () => J.before(chatArea.querySelectorAll(".msg"), msgEl),
    skip: ".uquote",
    scroller: chatArea,
    beforeScroll: () => chatScroll.setStuck(false),
    loadOlder: loadOlderPage,
    flashClass: "quote-flash",
  });
}
// One more page of older messages: true when some were added. A page already on its way (the list reached the top by
// itself): give it a moment, then look again.
async function loadOlderPage() {
  const st = _tinCu;
  if (!st || !st.con || st.sid !== savedSessionId) return false;
  if (st.dangTai) { await new Promise(r => setTimeout(r, 500)); return true; }
  const n = chatArea.querySelectorAll(".msg").length;
  await taiTinCu();
  return chatArea.querySelectorAll(".msg").length > n;
}
// The quote is a span with role="button": Enter and Space work on it like on a real button.
chatArea.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" && e.key !== " ") return;
  const quoted = e.target.closest && e.target.closest(".msg-user .uquote");
  if (!quoted) return;
  e.preventDefault();
  jumpToQuoted(quoted);
});
// Điện thoại không có hover: chạm vào tin để bật/tắt hàng nút của đúng tin đó.
chatArea.addEventListener("click", (e) => {
  try { if (!window.matchMedia("(hover: none)").matches) return; } catch (err) { return; }
  if (!e.target.closest) return;
  if (e.target.closest(".msg-acts")) return;   // bấm chính nút thì đừng đóng hàng nút
  if (e.target.closest(".uquote")) return;     // a tap on the quote scrolls back to its source, it is not this toggle
  if (e.target.closest(".jr-chat")) return;    // hàng reaction (T2) tự lo nút của nó
  const msgEl = e.target.closest(".msg");
  chatArea.querySelectorAll(".msg.acts-on").forEach(m => { if (m !== msgEl) m.classList.remove("acts-on"); });
  if (msgEl) msgEl.classList.toggle("acts-on");
});
// Sáu reaction trên câu trả lời (T2 0.154.0, chat-reactions.js): bấm, đổi, bỏ, nhấn giữ trên điện thoại. Đổi reaction thì
// lưu lại convo để F5 còn đúng.
try {
  if (window.JavisChatReactions) window.JavisChatReactions.init({ root: chatArea, brain: currentBrainPath, onChange: persistSession });
} catch (e) {}
function compactToolLabel(toolName) {
  const raw = String(toolName || "").trim();
  let label = raw || "Tool", cat = "Tool";
  // CLI đôi khi gửi NGUYÊN câu lệnh đang chạy thay vì tên tool. Không đưa command/path dài
  // lên status bar: vừa rối, vừa làm min-content nới cả layout.
  if (/^(?:\/(?:usr\/)?bin\/)?(?:ba|z|k)?sh(?:\s|$)/i.test(raw)
      || /^(?:powershell|pwsh|cmd(?:\.exe)?)(?:\s|$)/i.test(raw)
      || /(?:^|__)(?:shell|exec)_command$/i.test(raw)) {
    return { label: "Terminal", cat: "Local" };
  }
  if (raw.includes("pos_")) { cat = "POS"; label = "Pancake POS"; }
  else if (/facebook|fb_/i.test(raw)) { cat = "Ads"; label = "Facebook"; }
  else if (/instagram|ig_/i.test(raw)) { cat = "Social"; label = "Instagram"; }
  else if (/youtube|yt_/i.test(raw)) { cat = "Social"; label = "YouTube"; }
  else if (/ga4|analytics/i.test(raw)) { cat = "Web"; label = "Analytics"; }
  else if (/Read|Grep|Glob|vault/i.test(raw)) { cat = "Local"; label = "Files/Vault"; }
  else if (raw.startsWith("mcp__")) {
    const p = raw.split("__");
    if (p.length >= 3) label = p[2].replace(/_/g, " ");
    cat = "MCP";
  }
  if (label.length > 48) label = label.slice(0, 47) + "…";
  return { label, cat };
}

// ============================================
// Knowledge graph (2D canvas)
// ============================================
const graphStats = document.getElementById("graphStats");
// Node / Link counts, shown in the graph's top-left corner (moved out of the top bar 2026-11-09). The last numbers
// are kept so the text can be redrawn when the i18n dictionary arrives: on a freshly updated machine the graph often
// loads BEFORE the dictionary, t() then returns the bare key (`app.graph_stats`) and it would stay stuck there.
// An error (models.err) is an already joined string, so it is not kept.
let _graphStatsCuoi = null;
// Notes and links the brain holds that the picture does not draw (2026-12-22): above the server's draw limit the
// picture is the best-connected notes only, and the line then says the brain's real numbers plus how many are drawn.
// `more`: the server's scan stopped at its guard, so the brain holds at least this many notes.
let _graphRest = { n: 0, l: 0, more: false };
function graphStatsText(v) {
  return window.t(v.drawn ? "app.graph_stats_part" : "app.graph_stats", { n: v.n + (v.more ? "+" : ""), l: v.l, drawn: v.drawn });
}
function veGraphStats(n, l) {
  _graphStatsCuoi = { n: n + _graphRest.n, l: l + _graphRest.l, drawn: _graphRest.n ? n : 0, more: _graphRest.more };
  graphStats.textContent = graphStatsText(_graphStatsCuoi);
}
window.addEventListener("javis:i18n", () => {
  if (_graphStatsCuoi) graphStats.textContent = graphStatsText(_graphStatsCuoi);
});
const graphSource = document.getElementById("graphSource");
let javisGraph = null;

let _lib2dPromise = null;
function _ensure2DLib() {               // force-graph + d3-force, self-hosted và không dùng WebGL
  if (window.ForceGraph) return Promise.resolve();
  if (_lib2dPromise) return _lib2dPromise;
  _lib2dPromise = new Promise((resolve) => {
    const s = document.createElement("script");
    // self-host: unpkg đo được ~0.7s trên đường boot. `?v=` (2026-11-10): the release is in the file name, so the
    // browser may keep it for good; without the key every start asked the server again before drawing the graph.
    s.src = "/static/vendor/force-graph-1.51.4.min.js?v=1.51.4";
    s.onload = resolve; s.onerror = resolve;
    document.head.appendChild(s);
  });
  return _lib2dPromise;
}

async function initGraph() {
  const c2d = document.getElementById("graph2d");
  if (c2d) c2d.style.display = "block";   // "" sẽ rơi về CSS #graph2d{display:none} → bị ẩn
  await _ensure2DLib();
  if (!window.ForceGraph) { graphStats.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " " + window.t("app.graph_lib_err"); return; }
  javisGraph = new JavisGraph(c2d);   // resize() gọi bên trong load()
  await reloadGraph();
  // 0.415.0: mở app thẳng vào một trang quản lý (trang nhớ từ lần trước) thì console.js đã hỏi "có nên chạy đồ thị không"
  // TRƯỚC khi đồ thị kịp dựng, nên đồ thị cứ vẽ 60 khung/giây sau lưng trang đó. Hỏi lại khi nó đã có.
  try { if (window.JavisRecomputeGraph) window.JavisRecomputeGraph(); } catch (e) {}
}

// The brain graph is built when the home screen is FIRST IN VIEW, not at every start (2026-11-12). Opening the app on
// Chat or Partners (the page remembered from the last visit) used to download the whole graph, load the graph library
// and run its warm-up physics on the main thread for a screen nobody was looking at. Measured with 2,600 notes: a
// 770 KB answer and one 255 ms block on a desktop, about a second on a phone, on every start. console.js tells which
// page the app opened on (JavisCockpit.firstPage) and calls veManChinh() on every later visit to the home screen.
let _graphBuilding = null;
function ensureGraph() {
  if (!_graphBuilding) _graphBuilding = initGraph().then(connectGraphWatch).catch(connectGraphWatch);
  return _graphBuilding;
}
// Safety net: console.js never reported the first page (a script error there) and the home screen is in view.
function ensureGraphIfHome() { if (!_graphBuilding && _oManChinh()) ensureGraph(); }

// Click node trong graph → Javis mở & thao tác note đó trong vault
window.onGraphNodeClick = (node) => {
  if (!node || !node.path) return;
  const brainRel = (node.path || "").split("/").slice(1).join("/") || node.path;   // bỏ đoạn gốc → path tương đối brain
  if (typeof window.JavisOpenNote === "function") window.JavisOpenNote(brainRel);   // mở editor cây (WYSIWYG + công cụ)
  else openNodePopup(node);   // dự phòng nếu editor cây chưa sẵn
};

// ============================================
// Popup đọc / sửa 1 node của graph. Node.path = "<tên thư mục gốc>/<đường dẫn>"; bỏ đoạn gốc
// để hợp path tương đối của /files. Đọc qua /files/read, lưu qua /files/write (như trang Tệp tin).
// ============================================
let _nodeModal = null;
function _ensureNodeModal() {
  if (_nodeModal) return _nodeModal;
  const css = `
    .node-modal{position:fixed;inset:0;z-index:600;display:none;align-items:center;justify-content:center;background:var(--scrim);backdrop-filter:blur(3px);padding:24px}
    .node-modal.open{display:flex}
    .node-card{width:min(820px,94vw);max-height:88vh;display:flex;flex-direction:column;background:var(--panel-solid);border:1px solid var(--border);border-radius:14px;box-shadow:0 24px 70px rgba(0,0,0,.6);overflow:hidden}
    .node-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border)}
    .node-title{font-family:var(--font);font-weight:700;font-size:16px;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .node-actions{display:flex;align-items:center;gap:6px;flex:none}
    .nm-btn{background:var(--surface-2);border:1px solid var(--border);color:var(--text2);border-radius:8px;padding:5px 11px;cursor:pointer;font-size:13px;text-decoration:none;display:inline-block;white-space:nowrap}
    .nm-btn:hover{color:var(--accent);border-color:var(--accent)}
    .node-path{padding:6px 14px;font-size:12px;color:var(--text3);border-bottom:1px solid var(--border);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .node-body{flex:1 1 auto;min-height:0;display:flex}
    .node-body textarea{width:100%;min-height:56vh;flex:1;background:var(--field-bg);color:var(--text);border:none;outline:none;padding:14px;font:14px/1.6 ui-monospace,Consolas,monospace;resize:none}
    .node-msg{padding:22px;color:var(--text2);font-size:15px;line-height:1.6}`;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
  const m = document.createElement("div");
  m.className = "node-modal"; m.id = "nodeModal";
  m.innerHTML =
    '<div class="node-card">' +
      '<div class="node-head">' +
        '<span class="node-title" id="nodeTitle"></span>' +
        '<span class="node-actions">' +
          '<a class="nm-btn" id="nodeOpenTab" target="_blank" rel="noopener">↗ ' + window.t("app.new_tab") + '</a>' +
          '<button class="nm-btn" id="nodeSave" type="button">' + ic("save") + ' ' + window.t("common.save") + '</button>' +
          '<button class="nm-btn" id="nodeCloseBtn" type="button">' + ic("x") + '</button>' +
        '</span>' +
      '</div>' +
      '<div class="node-path" id="nodePath"></div>' +
      '<div class="node-body" id="nodeBody"></div>' +
    '</div>';
  document.body.appendChild(m);
  m.addEventListener("click", (e) => { if (e.target === m) closeNodePopup(); });
  m.querySelector("#nodeCloseBtn").addEventListener("click", closeNodePopup);
  _nodeModal = m;
  return m;
}
function closeNodePopup() { if (_nodeModal) _nodeModal.classList.remove("open"); }
async function openNodePopup(node) {
  const m = _ensureNodeModal();
  const brain = currentBrainPath();
  const rel = (node.path || "").split("/").slice(1).join("/") || (node.path || "");
  m.querySelector("#nodeTitle").textContent = node.label || rel || "Note";
  m.querySelector("#nodePath").textContent = rel;
  const rawUrl = `/files/raw?brain=${encodeURIComponent(brain)}&path=${encodeURIComponent(rel)}`;
  m.querySelector("#nodeOpenTab").href = rawUrl;
  const body = m.querySelector("#nodeBody");
  const saveBtn = m.querySelector("#nodeSave");
  saveBtn.style.display = "none";
  body.innerHTML = `<div class="node-msg">${window.t("models.opening")}</div>`;
  m.classList.add("open");
  let d = {};
  try { d = await (await fetch(`/files/read?brain=${encodeURIComponent(brain)}&path=${encodeURIComponent(rel)}`)).json(); }
  catch (e) { body.innerHTML = `<div class="node-msg">${window.t("app.file_open_err")} ${escapeHtml(String((e && e.message) || e))}</div>`; return; }
  if (!d || d.error || d.editable === false) {
    body.innerHTML = `<div class="node-msg">${escapeHtml((d && d.error) || window.t("app.file_not_editable"))} · <a href="${rawUrl}" target="_blank" style="color:var(--accent)">${window.t("app.open_in_new_tab")}</a></div>`;
    return;
  }
  body.innerHTML = '<textarea id="nodeText" spellcheck="false"></textarea>';
  body.querySelector("#nodeText").value = d.content || "";
  saveBtn.style.display = "";
  saveBtn.innerHTML = ic("save") + " " + window.t("common.save");
  saveBtn.onclick = async () => {
    saveBtn.textContent = window.t("settings.saving");
    const fd = new FormData();
    fd.append("brain", brain); fd.append("path", rel);
    fd.append("content", body.querySelector("#nodeText").value);
    let r = {};
    try { r = await (await fetch("/files/write", { method: "POST", body: fd })).json(); } catch (e) { r = { error: (e && e.message) || window.t("app.err_low") }; }
    saveBtn.innerHTML = (r && r.ok) ? ic("check", { cls: "ic-ok" }) + " " + window.t("proj.instr_saved") : ic("triangle-alert", { cls: "ic-warn" }) + " " + window.t("app.err_cap");
    setTimeout(() => { saveBtn.innerHTML = ic("save") + " " + window.t("common.save"); }, 1600);
  };
  setTimeout(() => { try { body.querySelector("#nodeText").focus(); } catch (e) {} }, 30);
}
async function reloadGraph() {
  if (!javisGraph) return;
  graphStats.textContent = window.t("common.loading");
  const val = graphSource.value;
  const query = val.startsWith("path:")
    ? `path=${encodeURIComponent(val.slice(5))}`
    : `source=${val}`;
  try {
    const data = await javisGraph.load(query);
    const stats = data.stats || {};
    _graphRest = { n: Math.max(0, stats.trimmed || 0), l: Math.max(0, (stats.all_links || 0) - (stats.total_links || 0)),
                   more: !!stats.scan_capped };
    veGraphStats(stats.total_notes, stats.total_links);
    renderConceptLabels(data.categories || [], stats.total_notes || 0);
  } catch (e) { _graphStatsCuoi = null; graphStats.textContent = window.t("models.err") + " " + e.message; }
}
// ---- Việc CHỈ THẤY ĐƯỢC ở màn chính: hoãn khi đang đứng ở trang quản lý ----
// Đổi brain là đổi cả cockpit: đồ thị, số ký ức, số cộng sự, cờ cấu trúc vault. Nhưng bốn thứ
// đó chỉ NHÌN THẤY ĐƯỢC ở màn chính. Chạy chúng trong lúc người dùng đang ở trang Cộng sự là
// thiệt đôi đường: một lượt /graph nặng cộng /agents /skills /workflows lặp lại tranh chỗ với
// chính trang đang mở (trình duyệt chỉ mở được 6 kết nối một lúc), rồi thư viện đồ thị quay
// warmupTicks ĐỒNG BỘ trên toàn bộ node - màn hình đứng hình vài giây, trắng trơn. Chủ dự án
// báo 22/09: đổi bộ não ở trang Cộng sự thì "bị đen màn hình luôn, nó bị trắng tinh".
// Hoãn lại; quay về màn chính mới chạy, và chỉ chạy một lần cho lần đổi gần nhất.
let _cockpitCho = false;
function _oManChinh() {
  // Không biết đang ở trang nào (console.js chưa dựng xong) thì cứ chạy như cũ: thà làm thừa
  // một lượt còn hơn treo vĩnh viễn số liệu của màn chính.
  try { return !(window.JavisNav && window.JavisNav.active) || window.JavisNav.active() === "home"; }
  catch (e) { return true; }
}
function capNhatManChinh() {
  if (!_oManChinh()) {
    _cockpitCho = true;
    // The counter now sits inside the graph, hidden on this page, but the old brain's numbers must never show for
    // the new one when the user comes back: reset to a dash until the real count arrives.
    graphStats.textContent = "-";
    return;
  }
  _cockpitCho = false;
  reloadGraph();
  connectGraphWatch();   // theo dõi realtime trên nguồn mới
  loadMemStats();   // bộ nhớ theo vault → đổi vault thì đổi số ký ức
  loadBrainStats(); // agent/skill/workflow theo vault
  checkVault();     // kiểm tra cấu trúc vault mới chọn
}
// console.js gọi mỗi lần đổi trang: về tới màn chính thì trả nợ lần đổi brain đang hoãn.
window.JavisCockpit = { veManChinh() { ensureGraph(); if (_cockpitCho) capNhatManChinh(); },
                        dangCho: () => _cockpitCho,
                        // The page the app opened on (console.js boot). Only the home screen shows the graph.
                        firstPage(id) { if (id === "home") ensureGraph(); } };

// Trang đang mở có MƯỢN khung chat và tự mở phiên của nó không (Cộng sự: phiên agent:<slug>
// hay workflow:<slug>; Coding: phiên của repo). Phiên đó KHÔNG phải cuộc chính của brain.
function _trangGiuKhungChat() {
  try { return !!(window.JavisNav && window.JavisNav.giuKhungChat && window.JavisNav.giuKhungChat()); }
  catch (e) { return false; }
}
// Đổi brain → khung chat phải đổi theo brain (vụ Mac 0.9.230: transcript giữ nguyên phiên
// brain cũ, tưởng mất hội thoại, phải reload mới thấy). Nhớ phiên đang xem của TỪNG brain
// TRONG TRANG (cố ý không persist - giữ luật boot "mỗi lần tải trang là hội thoại mới"):
// sang brain lạ thì khung trắng, quay lại brain cũ thì mở lại đúng phiên đang xem từ server.
let _lastBrain = currentBrainPath();
const _viewByBrain = {};   // brain -> session id đang xem gần nhất trong phiên trang này
graphSource.addEventListener("change", () => {
  localStorage.setItem("javis.graphSource", graphSource.value);
  const nb = currentBrainPath();
  if (nb !== _lastBrain) {
    // Trang Cộng sự (và Coding) tự dựng lại theo brain mới rồi tự mở phiên của nó. Nhớ phiên
    // của nó vào _viewByBrain là lần sau quay lại brain này, trang Trò chuyện mở thẳng vào
    // hội thoại của một trợ lý; còn khôi phục cuộc chính vào đây là ĐÈ lên đúng phiên trang
    // kia vừa mở - chủ dự án 22/09: "màn ở giữa khung chat hiển thị dữ liệu của hội thoại cũ".
    // Ở đó chỉ xoá trắng, phần mở phiên để trang kia lo.
    const muon = _trangGiuKhungChat();
    if (savedSessionId && !muon) _viewByBrain[_lastBrain] = savedSessionId;
    _lastBrain = nb;
    tatRanhTay();                                          // a call belongs to the old brain: end it
    resetChatView();                                       // xoá ngay khung của brain cũ
    if (!muon && _viewByBrain[nb]) openStoredSession(_viewByBrain[nb]);   // brain quen → mở lại phiên đang dở
  }
  capNhatManChinh();
});

// ============================================
// Realtime graph watch - node mọc lên khi brain sinh note mới
// ============================================
let graphWs = null;
let graphWatchReconnect = null;
function connectGraphWatch() {
  if (graphWs) { try { graphWs.onclose = null; graphWs.close(); } catch (e) {} graphWs = null; }
  clearTimeout(graphWatchReconnect);
  const val = graphSource.value;
  const q = val.startsWith("path:")
    ? `path=${encodeURIComponent(val.slice(5))}`
    : `source=${encodeURIComponent(val)}`;
  graphWs = new WebSocket(`${WS_ORIGIN}/ws/graph?${q}`);
  graphWs.onmessage = (e) => {
    let m; try { m = JSON.parse(e.data); } catch (_) { return; }
    if (m.type !== "graph_add" || !javisGraph) return;
    const r = javisGraph.addOrUpdate(m.node, m.linkTargets, m.isNew);
    if (r && r.created) {
      const s = javisGraph.nodeStats();
      veGraphStats(s.nodes, s.links);
      // Nháy nhẹ nhãn để báo có note mới sinh ra
      graphStats.classList.add("pulse");
      setTimeout(() => graphStats.classList.remove("pulse"), 700);
    }
  };
  graphWs.onclose = () => {
    graphWatchReconnect = setTimeout(connectGraphWatch, 3000);
  };
  graphWs.onerror = () => { try { graphWs.close(); } catch (e) {} };
}

// ============================================
// Kiểm tra cấu trúc vault (Phase 1)
// ============================================
const vaultBanner = document.getElementById("vaultBanner");
const vbText = document.getElementById("vbText");
const vbInit = document.getElementById("vbInit");

async function checkVault() {
  try {
    const d = await (await fetch(`/vault/check?brain=${encodeURIComponent(currentBrainPath())}`)).json();
    if (d.ok && d.missing === 0) {
      vaultBanner.classList.remove("show");
    } else {
      const miss = d.items.filter(i => !i.present).map(i => i.label).join(", ");
      vbText.textContent = d.ok
        ? window.t("app.vault_ok_missing", { miss: miss })
        : window.t("app.vault_bad", { miss: miss });
      vaultBanner.classList.add("show");
    }
  } catch (e) {}
}

vbInit.addEventListener("click", async () => {
  vbInit.disabled = true;
  const old = vbInit.textContent;
  vbInit.textContent = window.t("app.creating");
  try {
    const fd = new FormData();
    fd.append("brain", currentBrainPath());
    const d = await (await fetch("/vault/init", { method: "POST", body: fd })).json();
    if (d.ok) {
      vbText.innerHTML = `${ic("check", { cls: "ic-ok" })} ${window.t("app.created")} ${escapeHtml((d.created || []).join(", ") || window.t("app.already_full"))}`;
      vbInit.style.display = "none";
      setTimeout(() => { vaultBanner.classList.remove("show"); vbInit.style.display = ""; checkVault(); }, 2500);
    }
  } catch (e) {}
  vbInit.textContent = old;
  vbInit.disabled = false;
});

document.getElementById("vbClose").addEventListener("click", () => vaultBanner.classList.remove("show"));

// Đổi tông: bảng màu danh mục đổi theo, mà chữ "% Vault" đã gắn màu inline lúc dựng
// nên phải tô lại, không thì nhãn giữ màu rực của tông tối và nhợt hẳn trên giấy.
// graph.js bắn "javis-catcolors-change" SAU khi đã hoán bảng.
window.addEventListener("javis-catcolors-change", function repaintConceptLabels() {
  const map = window.__javisCatMap || {};
  document.querySelectorAll("#conceptLabels .concept-label").forEach(div => {
    const fire = div.querySelector(".cl-fire");
    const col = map[div.dataset.cat || ""];
    if (fire && col) fire.style.color = col;
  });
});

// Nhãn concept (HUD brain-region) quanh orb - số liệu THẬT
//
// Nhớ lại danh mục lần vẽ gần nhất để xoay ngang/dọc điện thoại còn rải lại được: số nhãn và
// bán kính phụ thuộc BỀ NGANG khoang não, mà hàm này vốn chỉ chạy lúc nạp đồ thị.
let _catsCache = null;

function renderConceptLabels(categories, total) {
  const container = document.getElementById("conceptLabels");
  container.innerHTML = "";
  if (categories) _catsCache = { categories: categories, total: total };
  if (!categories || !categories.length) return;
  const denom = total || categories.reduce((s, c) => s + c.count, 0);

  // Khoang não hẹp (điện thoại) chỉ cao khoảng 228px và rộng 390px. Rải đủ 8 nhãn cỡ desktop
  // vào đó thì nhãn phủ kín khung, tên dài ("BRAIN DEFAULT") tràn hẳn ra ngoài mép phải, và
  // đồ thị - thứ duy nhất đáng nhìn ở đây - bị dồn vào một cục giữa màn. Chủ repo chụp lại
  // đúng cảnh đó. Hẹp thì rải 4 nhãn ở bốn góc và kéo bán kính vào trong mép.
  const host = container.parentElement;
  const pw = (host && host.clientWidth) || window.innerWidth || 900;
  const ph = (host && host.clientHeight) || 600;
  const hep = pw < 620 || ph < 320;
  const n = Math.min(categories.length, hep ? 4 : 8);
  const rx = hep ? 33 : 40;
  const ry = hep ? 34 : 32;
  const cy = hep ? 44 : 45;
  // Rải nhãn theo cung HỞ ĐÁY: chừa khe dưới-giữa cho "SẴN SÀNG" + dải số liệu
  // → không bao giờ có nhãn nằm chính giữa-đáy đè lên chữ trạng thái.
  const gap = ((hep ? 104 : 76) * Math.PI) / 180;   // khe trống ở đáy (hẹp thì chừa rộng hơn)
  const sweep = Math.PI * 2 - gap;           // cung còn lại để rải nhãn
  const start = Math.PI / 2 + gap / 2;       // bắt đầu ở đáy-trái, đi qua đỉnh tới đáy-phải
  for (let i = 0; i < n; i++) {
    const c = categories[i];
    const frac = n === 1 ? 0.5 : i / (n - 1);
    const angle = start + frac * sweep;
    const x = 50 + Math.cos(angle) * rx;
    const y = cy + Math.sin(angle) * ry;
    const share = denom ? Math.round((c.count / denom) * 100) : 0;
    const div = document.createElement("div");
    div.className = "concept-label";
    div.style.left = x + "%";
    div.style.top = y + "%";
    // Tô chữ "% Vault" đúng màu node của thư mục đó (lấy từ bảng màu danh mục của đồ thị) → dễ nhận màu nào của folder nào.
    // Nhớ luôn catKey trên node để đổi tông còn tô lại được (xem repaintConceptLabels).
    const catKey = c.name.replace(/^\d+\s*[-_.]\s*/, "").trim().toLowerCase();
    const catCol = (window.__javisCatMap || {})[catKey];
    div.dataset.cat = catKey;
    div.innerHTML = `<div class="cl-name">${escapeHtml(c.name.toUpperCase())}</div>` +
      `<div class="cl-meta">${c.count} note · <span class="cl-fire"${catCol ? ` style="color:${catCol}"` : ""}>${share}% Vault</span></div>`;
    // Bấm nhãn danh mục → rọi sáng đúng cụm đó trong đồ thị.
    div.style.cursor = "pointer";
    div.title = window.t("app.spotlight_cluster", { ten: c.name });
    div.onclick = () => {
      const g = window.__javisGraph;
      if (!g || typeof g.spotlightCategory !== "function") return;
      const key = c.name.replace(/^\d+\s*[-_.]\s*/, "").trim().toLowerCase();
      const on = g._catFilter === key;
      g.spotlightCategory(on ? null : c.name);
      container.querySelectorAll(".concept-label").forEach(d => d.classList.remove("cl-active"));
      if (!on) div.classList.add("cl-active");
    };
    container.appendChild(div);
    setTimeout(() => div.classList.add("show"), 120 + i * 110);
  }
}

// Xoay ngang/dọc điện thoại, hoặc bung/thu khoang não: số nhãn và bán kính đổi theo bề ngang
// nên phải rải lại. Chống dội bằng debounce - resize bắn hàng chục lần mỗi giây.
let _catsT = null;
window.addEventListener("resize", () => {
  if (_catsT) clearTimeout(_catsT);
  _catsT = setTimeout(() => {
    if (_catsCache) renderConceptLabels(_catsCache.categories, _catsCache.total);
  }, 220);
});

// Brain folder tùy chọn - lưu localStorage, hiện trong dropdown.
//
// Thẻ <option> chỉ nhận CHỮ, không nhận SVG, nên đây là chỗ duy nhất trong
// dashboard không dùng được icon. Phân biệt "thư mục ngoài" với brain thật bằng
// <optgroup> - cách gốc của HTML, hiển thị đúng trên mọi máy và vẫn giữ trọn
// thông tin mà trước đây icon thư mục đang mang.
function loadCustomBrains() {
  // The owner's own folders, picked in this browser: another account's page never lists them (2026-12-31).
  const own = !window.JavisAccount?.member?.() && !window.JavisChatCache?.held?.();
  const brains = own ? JSON.parse(localStorage.getItem("javis.brains") || "[]") : [];
  // Xóa nhóm + option cũ
  const oldGrp = graphSource.querySelector('optgroup[data-custom-group]');
  if (oldGrp) oldGrp.remove();
  [...graphSource.querySelectorAll("option[data-custom]")].forEach(o => o.remove());
  if (!brains.length) return;
  const grp = document.createElement("optgroup");
  grp.label = window.t("app.external_folder");
  grp.dataset.customGroup = "1";
  brains.forEach(b => {
    const opt = document.createElement("option");
    opt.value = "path:" + b.path;
    opt.textContent = b.name;
    opt.dataset.custom = "1";
    grp.appendChild(opt);
  });
  graphSource.appendChild(grp);
}
function addCustomBrain(path) {
  const brains = JSON.parse(localStorage.getItem("javis.brains") || "[]");
  if (brains.some(b => b.path === path)) return;
  const name = path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;
  brains.push({ name, path });
  localStorage.setItem("javis.brains", JSON.stringify(brains));
  loadCustomBrains();
}
loadCustomBrains();
// Khôi phục folder đã chọn lần trước (mặc định: brain)
(function restoreGraphSource() {
  const saved = localStorage.getItem("javis.graphSource");
  if (saved && [...graphSource.options].some(o => o.value === saved)) {
    graphSource.value = saved;
  } else if (saved && saved.startsWith("path:") && saved.length > 5) {
    // A brain inside BRAINS_DIR: its option only arrives with GET /brains (brains-ui.js), after every page has already
    // started. Falling back to Brain Default here sent the first requests of the open page to the wrong brain, and when
    // /brains failed (the page opened while the server restarted after an update) the whole visit stayed there: the
    // Teams page listed the other brain's teams and created new ones in it (user report, 08/11/2026). Select the saved
    // brain under a provisional option instead; brains-ui.js swaps it for the real one, or falls back to Brain Default
    // out loud when the brain no longer exists.
    const dir = saved.slice(5);
    const name = dir.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || dir;
    const opt = document.createElement("option");
    opt.value = saved;
    opt.textContent = name;
    opt.dataset.brain = "1";
    opt.dataset.pending = "1";
    opt.dataset.brainName = name;
    opt.dataset.brainLabel = name;
    const grp = graphSource.querySelector("optgroup");
    if (grp) graphSource.insertBefore(opt, grp);
    else graphSource.appendChild(opt);
    graphSource.value = saved;
  } else {
    graphSource.value = "brain";
  }
  // The chat compares every later `change` with this: it must start from the brain really in use, not from the
  // select's value before this restore (a later switch to Brain Default would otherwise keep the old brain's chat).
  _lastBrain = currentBrainPath();
})();

// ============================================
// Folder picker modal
// ============================================
const folderModal = document.getElementById("folderModal");
const fmList = document.getElementById("fmList");
const fmPath = document.getElementById("fmPath");
const fmHint = document.getElementById("fmHint");
let fmCurrent = "";

async function fmBrowse(path) {
  fmHint.textContent = window.t("common.loading");
  try {
    const res = await fetch(`/browse?path=${encodeURIComponent(path || "")}`);
    const data = await res.json();
    fmCurrent = data.path || "";
    fmPath.textContent = fmCurrent || window.t("app.drives");
    fmList.innerHTML = "";
    if (data.parent !== null && data.parent !== undefined) {
      const up = document.createElement("div");
      up.className = "fm-row up";
      up.innerHTML = `<span class="fm-name">${ic("arrow-up")} ${window.t("app.up_one_level")}</span>`;
      up.onclick = () => fmBrowse(data.parent);
      fmList.appendChild(up);
    }
    (data.dirs || []).forEach(d => {
      const row = document.createElement("div");
      row.className = "fm-row";
      const mdBadge = d.md ? `<span class="fm-md">${d.md} .md</span>` : "";
      row.innerHTML = `<span class="fm-name">${ic("folder")} ${escapeHtml(d.name)}</span>${mdBadge}`;
      row.onclick = () => fmBrowse(d.path);
      fmList.appendChild(row);
    });
    fmHint.textContent = data.here_md ? window.t("app.md_here", { count: Number(data.here_md) }) : (data.error || window.t("app.pick_notes_folder"));
  } catch (e) {
    fmHint.textContent = window.t("models.err") + " " + e.message;
  }
}

document.getElementById("pickFolderBtn").addEventListener("click", () => {
  folderModal.classList.add("open");
  fmBrowse("");
});
document.getElementById("fmClose").addEventListener("click", () => folderModal.classList.remove("open"));
folderModal.addEventListener("click", (e) => { if (e.target === folderModal) folderModal.classList.remove("open"); });
document.getElementById("fmUse").addEventListener("click", () => {
  if (!fmCurrent) return;
  addCustomBrain(fmCurrent);
  graphSource.value = "path:" + fmCurrent;
  localStorage.setItem("javis.graphSource", graphSource.value);
  folderModal.classList.remove("open");
  // BÁO ĐỔI BRAIN như mọi đường khác, thay vì chỉ vẽ lại đồ thị. Gán thẳng `.value` không sinh
  // sự kiện `change`, nên bản cũ đổi não mà khung chat vẫn giữ hội thoại của não trước, trang
  // Cộng sự vẫn liệt kê trợ lý của não trước và cây thư mục vẫn là cây cũ - mọi thứ ăn theo
  // brain đều nghe ô này.
  graphSource.dispatchEvent(new Event("change"));
});
window.addEventListener("resize", () => { if (javisGraph) javisGraph.resize(); });

let _stopBtnTick = 0;
// How often the pump runs while nothing moves (2026-11-12). It used to ask for a frame on every frame, for good: 60
// callbacks a second with nothing to do, and each of those frames also made the browser tick every CSS animation on
// the page. With silence on both sides and no caption following a voice, six runs a second do the same job (the
// stop button below was already updated six times a second); a level or a caption brings the per-frame rhythm back.
const PUMP_IDLE_MS = 160;
function pumpAudioLevel() {
  let live = false;
  // Only while there is a level to show or the last one is still fading out: with silence on both sides the graph
  // has nothing to redraw.
  const _lvl = voice.getLevel();
  if (_lvl > 0) live = true;
  if (javisGraph && (_lvl > 0 || (javisGraph.level || 0) > 0.001)) { javisGraph.setLevel(_lvl); live = true; }
  if (_theoLoi) live = true;
  if (_theoLoi && (_stopBtnTick % 3) === 0) nhipTheoLoi();   // V3: chữ theo lời ~20 lần/giây
  // Cập nhật hiển thị nút stop ~6 lần/giây (theo dõi cả lúc Javis đang đọc)
  if (!live || (_stopBtnTick % 10) === 0) {
    updateStopBtn();
    // (Voice V1) orb do đạo diễn vẽ từ sự kiện thật: voice.js báo onSpeakEnd khi hết hàng đợi.
    // Chốt an toàn: nếu giọng đã im mà đạo diễn còn tưởng đang nói (vd trình duyệt nuốt sự
    // kiện ended), ép về đúng sự thật.
    if (turn.speaking && !voice.isSpeaking() && !voice.isPaused()) runActions(turn.ttsEnd());
    if (_cauChoLuot.length) guiCauChoLuot();   // 0.65.28: lưới cho câu chờ lượt khi sự kiện loa bị nuốt
  }
  _stopBtnTick++;
  if (live) requestAnimationFrame(pumpAudioLevel);
  else setTimeout(pumpAudioLevel, PUMP_IDLE_MS);
}
stopBtn.addEventListener("click", stopCurrent);

// ============================================
// Starfield nebula - nền vũ trụ, sáng theo nhịp giọng nói
// ============================================
let _thinkingActive = false;

// Hai bảng màu nền não. Tông TỐI là vũ trụ: sao trắng cộng sáng trên nền đen.
// Tông SÁNG là giấy: cùng bố cục (quầng giữa, lưới sàn, hạt rải) nhưng vẽ bằng
// MỰC SẪM chồng thường lên giấy ngà. Không đảo màu được - "lighter" trên nền
// trắng cho ra trắng bệt, còn sao trắng thì biến mất hẳn.
const SKY_DARK = {
  stars: ["#ffffff", "#c9b3ff", "#b8a3ff", "#d6c9ff"],
  starOp: "lighter",          // cộng sáng: sao chồng nhau càng rực
  starMax: 0.85,
  haloIn: [140, 90, 230],     // quầng giữa - thở theo giọng nói
  haloMid: [90, 60, 170],
  haloOut: "rgba(8,6,20,0)",
  haloBase: 0.10, haloGain: 0.12,
  grid: [165, 115, 230], gridBase: 0.13, gridGain: 0.10,
  ring: [70, 200, 255], ringGain: 1,
};
const SKY_LIGHT = {
  // Hạt bụi giấy: xám tím và xám nâu, đủ sẫm để thấy mà không thành vết bẩn.
  stars: ["#8e86a6", "#a79ab8", "#b9a99a", "#7e7694"],
  starOp: "source-over",      // trên giấy phải chồng thường, không cộng sáng
  starMax: 0.42,
  haloIn: [124, 58, 237],
  haloMid: [232, 93, 31],     // vành đào ấm ôm ngoài quầng lavender
  haloOut: "rgba(255,255,255,0)",
  haloBase: 0.05, haloGain: 0.07,
  grid: [96, 74, 150], gridBase: 0.13, gridGain: 0.08,
  ring: [20, 110, 160], ringGain: 1.5,
};

function initStarfield() {
  const cv = document.getElementById("starfield");
  if (!cv) return;
  const ctx = cv.getContext("2d");
  let stars = [];
  let sky = SKY_DARK;
  let cssW = 0, cssH = 0, dpr = 1, lastDraw = 0;
  const STAR_IDLE_MS = 250;
  const STAR_PARKED_MS = 400;   // look-again rhythm while parked, only where nothing can wake the loop (see wake)
  let watchingSize = false;  // a ResizeObserver tells us when the panel changes size
  let sizeDirty = true;      // the panel's size may have changed: measure once at the next draw
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

  function paintStars() {
    // Giữ nguyên vị trí/nhịp nháy, chỉ thay màu → đổi tông không làm nền "nhảy".
    stars.forEach(s => { s.c = sky.stars[s.ci % sky.stars.length]; });
  }

  function resize() {
    const rect = cv.parentElement.getBoundingClientRect();
    cssW = Math.round(rect.width);
    cssH = Math.round(rect.height);
    // Canvas cỡ CSS bị trình duyệt kéo giãn trên màn HiDPI → lưới, sao và quầng đều mờ.
    // Giới hạn 1.5 để lấy lại độ nét mà không nhân 4-9 lần chi phí vẽ như DPR 2-3 nguyên bản.
    dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    cv.width = Math.max(1, Math.round(cssW * dpr));
    cv.height = Math.max(1, Math.round(cssH * dpr));
    cv.style.width = cssW + "px";
    cv.style.height = cssH + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    // Ít sao + rải đều, mờ - không tạo cụm lạc
    const count = Math.max(40, Math.floor((cssW * cssH) / 16000));
    stars = Array.from({ length: count }, () => ({
      x: Math.random() * cssW,
      y: Math.random() * cssH,
      r: Math.random() * 1.0 + 0.2,
      tw: Math.random() * Math.PI * 2,
      sp: Math.random() * 0.04 + 0.006,
      ci: Math.floor(Math.random() * 4),
      c: "#ffffff",
    }));
    paintStars();
  }
  resize();
  window.addEventListener("resize", resize);
  if (typeof ResizeObserver === "function") {
    try { new ResizeObserver(() => { sizeDirty = true; }).observe(cv.parentElement); watchingSize = true; } catch (e) { /* measured each draw */ }
  }
  // Nghe thẳng sự kiện thay vì javisTheme.on(): hàm này có thể chạy trước khi theme.js
  // kịp dựng window.javisTheme, khi đó đăng ký sẽ hụt im lặng và nền kẹt ở bảng tối.
  function syncSky(light) { sky = light ? SKY_LIGHT : SKY_DARK; paintStars(); }
  window.addEventListener("javis-theme-change", e => syncSky(!!(e && e.detail && e.detail.light)));
  syncSky(document.documentElement.getAttribute("data-theme") === "light");

  // Nobody can see the canvas: a hidden tab, or a management page in front of the home screen.
  const isParked = () => document.hidden || document.body.classList.contains("in-console");
  // While parked nothing is scheduled at all (2026-12-13). The loop used to look again every STAR_PARKED_MS for as long
  // as a management page stayed in front: a timer every 400 ms, for hours, to find the same answer. The only two things
  // that can bring the canvas back into view now wake it: the tab becoming visible, and `in-console` leaving <body>.
  // Without a MutationObserver the old look-again timer stays, so the canvas can never stay frozen.
  let parkedAsleep = false, watchingPark = false;
  const unpark = () => { if (parkedAsleep && !isParked()) { parkedAsleep = false; requestAnimationFrame(draw); } };
  document.addEventListener("visibilitychange", unpark);
  if (typeof MutationObserver === "function") {
    try {
      new MutationObserver(unpark).observe(document.body, { attributes: true, attributeFilter: ["class"] });
      watchingPark = true;
    } catch (e) { /* look again on a timer */ }
  }
  const wake = () => {
    if (!isParked()) { requestAnimationFrame(draw); return; }
    if (watchingPark) parkedAsleep = true;
    else setTimeout(wake, STAR_PARKED_MS);
  };
  function draw(now) {
    // 0.415.0: một trang quản lý (Cộng sự, Cài đặt...) đang che màn chính thì nền sao không ai nhìn thấy; vẽ tiếp chỉ đốt
    // CPU, và đo kích thước ở dưới còn ép trình duyệt tính lại bố cục mỗi lần. Khung cuối vẫn nằm trên canvas khi quay về.
    const parked = isParked();
    // Nền 2D từng tự dựng gradient + grid ở 60 FPS dù não đứng yên. 15 FPS lúc nghỉ vẫn
    // đủ cho sao nhấp nháy chậm; khi có giọng/đang nghĩ nâng lên 30 FPS.
    const lvl = parked ? 0 : voice.getLevel();
    const active = !parked && (lvl > 0.01 || _thinkingActive);
    // 2026-11-10: at rest the only thing that moves is the twinkle, and one twinkle takes 9 to 69 seconds. Drawing it 15
    // times a second cost about half of the home screen's idle main-thread time on a throttled phone (measured: 228 ms
    // busy per second, 77 with this canvas off). Four frames a second look the same; the twinkle below advances by
    // elapsed time, so its tempo does not change with the frame rate. Voice or thinking still gets 30 frames.
    const interval = active ? 33 : STAR_IDLE_MS;
    const wait = now ? interval - (now - lastDraw) : 0;
    // 2026-11-12: the next wake-up is a timer unless a voice or thinking needs every frame. This loop used to ask for
    // a frame on every frame only to return at once (hidden tab, a management page in front, a draw not due yet): 60
    // callbacks a second for at most four draws, and every one of those frames made the browser tick all the CSS
    // animations on the page too. A timer may fire a little late; the twinkle advances by elapsed time, so it shows no
    // difference. Coming back to the home screen draws on the next frame; the last frame stays on the canvas.
    if (active) requestAnimationFrame(draw);
    else if (parked) wake();
    else setTimeout(wake, Math.max(16, wait > 0 ? wait : interval));
    if (parked || wait > 0) return;
    const dt = (now && lastDraw) ? Math.min(now - lastDraw, 1000) : (active ? 33 : 66);
    lastDraw = now || 0;
    // Tự đo lại kích thước (sửa lỗi nền dồn 1 góc khi layout chưa xong lúc boot). The size comes from a
    // ResizeObserver where there is one; measuring here forced a layout on every draw.
    if (sizeDirty) {
      sizeDirty = !watchingSize;
      const rect = cv.parentElement.getBoundingClientRect();
      const pw = Math.round(rect.width), ph = Math.round(rect.height);
      if (pw > 0 && (cssW !== pw || cssH !== ph)) resize();
    }
    if (!cssW) return;
    // The twinkle used to advance one step per draw: one step per 66 ms at rest, per 33 ms with voice or thinking.
    const twStep = dt / (active ? 33 : 66);
    ctx.clearRect(0, 0, cssW, cssH);

    // Quầng ở TRUNG TÂM - phồng nhẹ theo giọng
    const cx = cssW / 2, cy = cssH / 2;
    const rr = Math.min(cssW, cssH) * (0.6 + lvl * 0.15);
    const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, rr);
    const a = sky.haloBase + lvl * sky.haloGain;
    g.addColorStop(0, rgba(sky.haloIn, a));
    g.addColorStop(0.5, rgba(sky.haloMid, a * 0.4));
    g.addColorStop(1, sky.haloOut);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, cssW, cssH);

    // Grid floor phối cảnh (HUD command center) - đáy màn hình.
    // Khoang não thấp (điện thoại: ~228px) thì 28% cuối là 64px sàn lưới đè lên đúng chỗ đồ
    // thị cần. Panel càng thấp thì đẩy chân trời càng xuống - vẫn còn cảm giác chiều sâu,
    // nhưng không cướp chỗ của thứ người dùng thật sự muốn nhìn.
    const horizonY = cssH * (cssH < 320 ? 0.86 : 0.72);
    const vpX = cssW / 2;
    ctx.strokeStyle = rgba(sky.grid, sky.gridBase + lvl * sky.gridGain);
    ctx.lineWidth = 1;
    const cols = 18;
    for (let i = 0; i <= cols; i++) {
      const fx = (i / cols) * cssW;
      ctx.beginPath(); ctx.moveTo(fx, cssH); ctx.lineTo(vpX, horizonY); ctx.stroke();
    }
    const rows = 9;
    for (let j = 1; j <= rows; j++) {
      const t = j / rows;
      const y = horizonY + (cssH - horizonY) * (t * t);
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(cssW, y); ctx.stroke();
    }

    // Sóng nơron khi đang suy nghĩ - vòng lan toả CHẬM, dịu (bỏ tia nhấp nháy cho đỡ rối)
    if (_thinkingActive) {
      const now = Date.now();
      const ringCount = 2;
      for (let i = 0; i < ringCount; i++) {
        const phase = ((now / 1700) + i / ringCount) % 1;
        const r = phase * Math.min(cssW, cssH) * 0.5;
        const alpha = (1 - phase) * 0.15 * sky.ringGain;
        ctx.strokeStyle = rgba(sky.ring, alpha);
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // Sao mờ rải đều (tông sáng: hạt bụi giấy)
    ctx.globalCompositeOperation = sky.starOp;
    stars.forEach(s => {
      s.tw += s.sp * twStep;
      const tw = (Math.sin(s.tw) * 0.35 + 0.45) * (1 + lvl * 0.6);
      ctx.globalAlpha = Math.min(sky.starMax, tw);
      ctx.fillStyle = s.c;
      ctx.beginPath();
      ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  }
  draw();
}

// ============================================
// Bộ nhớ dài hạn / Tự học
// ============================================
const learnBtn = document.getElementById("learnBtn");
const memResult = document.getElementById("memResult");
const memCount = document.getElementById("memCount");
const autoLearnToggle = document.getElementById("autoLearnToggle");

let reflecting = false;
let turnsSinceReflect = 0;
const AUTO_LEARN_EVERY = 6;   // tự học sau mỗi 6 lượt hội thoại

// Khôi phục cài đặt tự học
let autoLearn = localStorage.getItem("javis.autoLearn") !== "off";
if (autoLearnToggle) {
  autoLearnToggle.checked = autoLearn;
  autoLearnToggle.addEventListener("change", () => {
    autoLearn = autoLearnToggle.checked;
    localStorage.setItem("javis.autoLearn", autoLearn ? "on" : "off");
  });
}

async function loadMemStats() {
  if (!memCount) return;   // panel học cũ đã gỡ khỏi index.html (thay bằng trang Tự học)
  try {
    const d = await (await fetch(`/memory/stats?brain=${encodeURIComponent(currentBrainPath())}`)).json();
    memCount.textContent = d.facts ?? 0;
  } catch (e) {}
}

// ============================================
// Lớp Agentic - số agent / skill / workflow ở đáy graph
// ============================================
function _setStat(id, n) {
  const el = document.getElementById(id);
  if (!el) return;
  const prev = parseInt(el.textContent, 10);
  el.textContent = n;
  if (!isNaN(prev) && n > prev) {   // có cái mới → nảy số
    el.classList.remove("bump"); void el.offsetWidth; el.classList.add("bump");
  }
}
async function loadBrainStats() {
  const b = encodeURIComponent(currentBrainPath());
  try {
    const [a, s, w] = await Promise.all([
      // prompt=0: only the length is used here, and the full list carries every assistant's system prompt (measured
      // 2026-11-23: 75 KB gzipped against 4 KB). Same address as the "/" menu and the + menu, so fetch-gop.js can share it.
      fetch(`/agents?prompt=0&brain=${b}`).then(r => r.json()).catch(() => ({})),
      fetch(`/skills?brain=${b}`).then(r => r.json()).catch(() => ({})),
      fetch(`/workflows?brain=${b}`).then(r => r.json()).catch(() => ({})),
    ]);
    _setStat("statAgents", (a.agents || []).length);
    _setStat("statSkills", (s.skills || []).length);
    _setStat("statWorkflows", (w.workflows || []).length);
  } catch (e) {}
}
window.loadBrainStats = loadBrainStats;   // Studio gọi lại sau khi tạo/xoá

// window.openStudio = go to a page that Studio used to hold. Here since 2026-11-23, when studio.js became a lazy
// file: the Studio button in the header and the count strip below must work from the first second. The pages
// "agents" and "workflows" are gone, both merged into the partners page, and old buttons still pass the old names.
const STUDIO_OLD_PAGES = { agents: "workspace", workflows: "workspace" };
window.openStudio = (tab) => {
  const id = STUDIO_OLD_PAGES[tab] || tab || "workspace";
  if (window.JavisNav && window.JavisNav.go) window.JavisNav.go(id);
  else if (window.Alpine) Alpine.store("nav").go(id);
};
const _studioOpenBtn = document.getElementById("studioOpenBtn");
if (_studioOpenBtn) _studioOpenBtn.addEventListener("click", () => window.openStudio("workspace"));
document.querySelectorAll(".bstat").forEach(btn =>
  btn.addEventListener("click", () => {
    if (window.openStudio) window.openStudio(btn.dataset.tab);
  }));

async function doReflect(auto) {
  if (reflecting) return;
  reflecting = true;
  turnsSinceReflect = 0;
  if (!auto && learnBtn) { learnBtn.disabled = true; learnBtn.innerHTML = ic("brain") + " " + window.t("app.learning"); }
  if (memResult) memResult.innerHTML = auto ? ic("brain") + " " + window.t("app.learning_bg") : window.t("app.learning_msg");
  try {
    const fd = new FormData();
    fd.append("brain", currentBrainPath());
    const d = await (await fetch("/reflect", { method: "POST", body: fd })).json();
    if (d.ok) {
      if (memResult) memResult.innerHTML = (auto ? ic("brain") + " " + window.t("app.selflearn_prefix") + " " : "") + escapeHtml(d.summary || window.t("app.learned_done"));
      if (d.facts != null && memCount) memCount.textContent = d.facts;
    } else {
      if (memResult) memResult.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(d.error || window.t("app.learn_failed"));
    }
  } catch (e) {
    if (memResult) memResult.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " " + window.t("app.err_net");
  } finally {
    reflecting = false;
    if (!auto && learnBtn) { learnBtn.innerHTML = ic("brain") + " " + window.t("app.learn_from_convo"); learnBtn.disabled = false; }
  }
}

// Panel học cũ đã gỡ khỏi index.html → learnBtn có thể null (trang Tự học + engine learn.py thay thế)
if (learnBtn) learnBtn.addEventListener("click", () => doReflect(false));

// Tự học định kỳ trong phiên dài - gọi sau mỗi N lượt.
// Chỉ chạy khi panel cũ còn tồn tại; không có panel = đã chuyển sang engine tự học
// server-side (learn.py enqueue theo lượt) → không spawn /reflect ngầm nữa.
function maybeAutoLearn() {
  if (!learnBtn) return;
  turnsSinceReflect++;
  if (autoLearn && !reflecting && turnsSinceReflect >= AUTO_LEARN_EVERY) {
    doReflect(true);
  }
}

// ============================================
// File đính kèm → lưu vào Sources
// ============================================
let pendingAttachments = [];
// Đoạn đang trích dẫn (0.171.0, chat-quote.js): {text}. Gửi tin kế tiếp thì nó đi kèm ở đầu tin rồi tự xoá.
let _quote = null;
const attachBar = document.getElementById("attachBar");
const fileInput = document.getElementById("fileInput");
const dropOverlay = document.getElementById("dropOverlay");

// ---- File đang mở trong trình sửa, GHIM vào khung chat ----
// Khác đính kèm ở hai điểm: (1) không mất sau khi gửi - nó là "file đầu vào" của cả cuộc
// trò chuyện, mở file nào thì làm việc trên file đó; (2) không upload gì cả, chỉ trỏ tới
// file có sẵn trong brain. Mở file khác thì thay chỗ, bấm nút đóng trên chip thì bỏ ghim.
let pinnedNote = null;      // {name, rel, abs, brain}
const PIN_KEY = "javis.pinnedNote";

function _pinSave() {
  try {
    if (pinnedNote) localStorage.setItem(PIN_KEY, JSON.stringify({ ...pinnedNote, who: _copyOwner() }));
    else localStorage.removeItem(PIN_KEY);
  } catch (e) {}
}
function _pinRestore() {
  try {
    const raw = localStorage.getItem(PIN_KEY);
    const p = raw ? JSON.parse(raw) : null;
    // Ghim của brain khác là ghim lạc - file không nằm trong brain đang mở nữa.
    if (p && p.abs && p.brain === currentBrainPath() && _ownCopy(p)) pinnedNote = p;
  } catch (e) {}
}

// Dòng nhắc ngay dưới các chip (vd "có file chưa tải lên được"). Tự xoá ở lần gỡ file hay
// tải file mới kế tiếp.
let attachNote = "";
function renderChips() {
  try { updateStopBtn(); } catch (e) {}   // 0.231.0: an attachment turns voice chat into send
  attachBar.classList.toggle("has-items", pendingAttachments.length > 0 || !!pinnedNote || !!attachNote || !!_quote);
  attachBar.innerHTML = "";
  if (_quote && window.JavisQuote) {
    const chip = document.createElement("div");
    chip.className = "attach-chip quote-chip";
    chip.title = _quote.text.slice(0, 600);
    chip.innerHTML = `<div class="chip-ico">${ic("quote")}</div>`
      + `<div class="chip-info"><span class="chip-name">${escapeHtml(window.JavisQuote.xemTruoc(_quote.text))}</span>`
      + `<span class="chip-meta">${escapeHtml(window.t("app.quote_meta"))}</span></div>`
      + `<button class="chip-x" data-unquote="1" title="${escapeHtml(window.t("app.quote_remove"))}"`
      + ` aria-label="${escapeHtml(window.t("app.quote_remove"))}">${ic("x")}</button>`;
    attachBar.appendChild(chip);
  }
  if (pinnedNote) {
    const chip = document.createElement("div");
    chip.className = "attach-chip pinned";
    chip.setAttribute("role", "button");
    chip.tabIndex = 0;
    chip.title = `${pinnedNote.abs}\n${window.t("app.pin_title")}`;
    chip.innerHTML = `<div class="chip-ico">${ic("file-text")}</div>`
      + `<div class="chip-info"><span class="chip-name">${escapeHtml(pinnedNote.name)}</span>`
      + `<span class="chip-meta">${window.t("app.pin_meta")}</span></div>`
      + `<span class="chip-edit" aria-hidden="true">${ic("pen-line")}</span>`
      + `<button class="chip-x" data-unpin="1" title="${window.t("app.unpin_file")}">${ic("x")}</button>`;
    // Bấm vào chip = quay lại đúng chỗ đang sửa. Nút X nằm trong chip nên phải loại nó ra,
    // không thì bỏ ghim xong lại mở file vừa bỏ ra.
    chip.addEventListener("click", (e) => {
      if (e.target.closest && e.target.closest(".chip-x")) return;
      reopenPinnedNote();
    });
    chip.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      e.preventDefault();
      reopenPinnedNote();
    });
    attachBar.appendChild(chip);
  }
  pendingAttachments.forEach((a, i) => {
    const chip = document.createElement("div");
    chip.className = "attach-chip" + (a.uploading ? " uploading" : "") + (a.loi ? " loi" : "");
    // Ảnh vừa dán/chọn cũng phải BẤM PHÓNG TO được ngay ở thanh đính kèm - trước đây ô này
    // là ảnh chết, muốn xem cho rõ phải gửi đi rồi mở lại. Ưu tiên URL trên máy chủ (tải xong),
    // lúc còn đang tải thì tạm dùng blob để không phải chờ mới thấy hình.
    const _tUrl = a.kind === "image" ? (a.url || a.preview || "") : "";
    const thumb = _tUrl
      ? `<a class="jv-img-link chip-thumb" href="${escapeHtml(_tUrl)}"`
        + ` data-img-ten="${escapeHtml(a.name || "")}" target="_blank"`
        + ` rel="noopener" data-i18n-title="chat.att_zoom"`
        + ` title="${escapeHtml(t("chat.att_zoom"))}">`
        + `<img src="${escapeHtml(_tUrl)}" alt=""></a>`
      : `<div class="chip-ico">${a.uploading ? ic("loader", { cls: "ic-spin" }) : ic("file-text")}</div>`;
    const meta = a.uploading
      ? (a.statusText || window.t("app.att_processing"))
      : (a.statusText ? a.statusText : (fmtSize(a.size) + (a.folder ? ` → ${escapeHtml(a.folder)}` : "")));
    const _nutTaiLai = (a.loi && a.file && !a.uploading)
      ? `<button class="chip-retry" data-i="${i}" title="${escapeHtml(window.t("app.att_retry"))}" aria-label="${escapeHtml(window.t("app.att_retry"))}">${ic("rotate-cw")}</button>`
      : "";
    chip.innerHTML = `${thumb}<div class="chip-info"><span class="chip-name">${escapeHtml(a.name)}</span><span class="chip-meta">${meta}</span></div>${_nutTaiLai}<button class="chip-x" data-i="${i}">${ic("x")}</button>`;
    attachBar.appendChild(chip);
  });
  if (attachNote) {
    const note = document.createElement("div");
    note.className = "attach-note";
    note.textContent = attachNote;
    attachBar.appendChild(note);
  }
  attachBar.querySelectorAll(".chip-retry").forEach(b =>
    b.addEventListener("click", () => taiLaiDinhKem(+b.dataset.i)));
  attachBar.querySelectorAll(".chip-x").forEach(b =>
    b.addEventListener("click", () => {
      if (b.dataset.unquote) { _quote = null; renderChips(); }
      else if (b.dataset.unpin) JavisPin.clear();
      else removeAttachment(+b.dataset.i);
    }));
}

// Bấm chip ghim = quay lại chỉnh sửa chính file đó. Ba đường, thử theo thứ tự:
//   1. Trình sửa ĐÍNH của console.js (JavisOpenNoteAt) - cùng cái mở ra lúc đầu, có cây vault
//      bên cạnh; nó tự biết file đang mở sẵn thì chỉ đưa mắt về chứ không nạp lại (giữ chữ
//      đang gõ dở). Trả false khi màn hẹp hoặc chưa nạp xong console.js.
//   2. Khung sửa bung giữa màn (file-editor.js) - đường lui cho điện thoại.
//   3. Trang Tệp tin - cùng đường mà link file trong chat vẫn đi.
// pinnedNote.rel là path theo TRẦN DUYỆT (openNote ghim lại đúng cái nó nhận); cả (2) và (3)
// đều nhận path trần lẫn path gốc brain nên không phải gọt gì thêm.
function reopenPinnedNote() {
  if (!pinnedNote || !pinnedNote.rel) return;
  const rel = pinnedNote.rel;
  try {
    if (typeof window.JavisOpenNoteAt === "function" && window.JavisOpenNoteAt(rel, pinnedNote.name)) return;
  } catch (e) {}
  if (typeof window.JavisEditFile === "function") { window.JavisEditFile(rel); return; }
  if (typeof window.JavisOpenFiles === "function") window.JavisOpenFiles(rel);
}

// API cho console.js (trình sửa note) gọi khi mở/đóng file.
const JavisPin = {
  get() { return pinnedNote; },
  set(note) {
    if (!note || !note.abs) return;
    pinnedNote = { name: note.name || note.rel || "", rel: note.rel || "",
                   abs: note.abs, brain: currentBrainPath() };
    _pinSave(); renderChips();
  },
  clear() { pinnedNote = null; _pinSave(); renderChips(); },
};
window.JavisPin = JavisPin;
function fmtSize(b) {
  if (b < 1024) return b + " B";
  if (b < 1048576) return (b / 1024).toFixed(0) + " KB";
  return (b / 1048576).toFixed(1) + " MB";
}
function removeAttachment(i) {
  const a = pendingAttachments[i];
  if (a && a.preview) URL.revokeObjectURL(a.preview);
  pendingAttachments.splice(i, 1);
  attachNote = "";
  renderChips();
}
function clearAttachments() {
  pendingAttachments.forEach(a => { if (a.preview) URL.revokeObjectURL(a.preview); });
  pendingAttachments = [];
  attachNote = "";
  renderChips();
}

// Tải file lên khung chat. Chủ repo báo 2026-09-24: "thi thoảng gửi ảnh hoặc file lên nó cứ
// bị quay mãi", không biết do máy chủ hay do mạng nhà mình. Bản cũ dùng một `fetch` trơn: chip
// chỉ ghi "đang tải..." không có số nào, kết nối chết giữa đường (Wi-Fi chuyển sóng, proxy giữ
// kết nối cũ đã đứt) thì cứ quay đủ 3 phút mới chịu báo lỗi, và báo xong thì phải gỡ ra đính lại.
// Nay:
//   1. Chip hiện PHẦN TRĂM đã gửi, và tách hẳn hai khúc: "đang gửi 45%" (việc của mạng) với
//      "máy chủ đang lưu" (việc của máy chủ). Nhìn là biết kẹt ở đâu.
//   2. Canh KẸT thay cho trần cứng 3 phút: file to trên mạng chậm vẫn đi hết miễn còn nhích;
//      còn đứng im JavisUpload.STALL_MS không nhích byte nào thì cắt và TỰ THỬ LẠI (tối đa TAI_THU_LAI lần).
//   3. Hỏng hẳn thì chip có nút tải lại, bấm là gửi lại đúng file đó, không phải chọn lại.
// The XHR with progress and the stall watch live in chat-upload.js (JavisUpload.send, shared with the Team chat); errors
// carry `kind`: "stall" (network stopped mid way), "server" (sent but no answer), "net" (dropped), "client" (browser).
const TAI_THU_LAI = window.JavisUpload.RETRIES;   // automatic retries after a stall or a dropped connection
function guiUpload(fd, onTien, opt) { return window.JavisUpload.send(fd, onTien, opt); }

async function uploadFile(file, att) {
  const isImg = file.type.startsWith("image/");
  let _xong = null;
  const moi = !att;
  if (moi) {
    att = {
      name: file.name || "paste.png",
      kind: isImg ? "image" : "file",
      preview: isImg ? URL.createObjectURL(file) : null,
      path: null, size: file.size, sources: null, attachments: null,
    };
  }
  // Giữ lại chính File để nút "tải lại" trên chip gửi lại được mà không phải chọn lại.
  att.file = file;
  // File rỗng (0 byte): tải lên chỉ ra một lỗi khó hiểu ở máy chủ. Báo ngay trên chip, nói cách
  // khác để đưa ảnh vào (0.65.30, ảnh kéo thả trên iPhone có lúc tới tay trình duyệt là rỗng).
  if (!file.size) {
    att.uploading = false; att.loi = true; att.statusText = window.t("app.att_empty");
    att.xong = Promise.resolve();
    if (moi) pendingAttachments.push(att);
    renderChips();
    return;
  }
  att.uploading = true; att.loi = false; att.statusText = window.t("app.att_uploading");
  // Lời hứa "tải xong" (thành hay hỏng đều xong) để sendMessage đợi được thay vì gửi thiếu.
  att.xong = new Promise(r => { _xong = r; });
  if (moi) pendingAttachments.push(att);
  attachNote = "";
  renderChips();
  try {
    await _taiLen(file, att);
  } finally {
    att.uploading = false;
    renderChips();
    if (_xong) _xong();
  }
}
function _mb(b) { return (b / 1048576).toFixed(1).replace(/\.0$/, ""); }
async function _taiLen(file, att) {
  // Chỉ STAGE để Javis đọc - KHÔNG tự convert/lưu. Lưu Sources chỉ khi user yêu cầu.
  ({ file, name: att.name } = await window.JavisUpload.shrink(file, att.name));
  let ve = 0;
  const onTien = (daGui, tong) => {
    if (daGui < 0) att.statusText = window.t("app.att_saving");
    else {
      const pct = tong ? Math.min(99, Math.floor(daGui * 100 / tong)) : 0;
      att.statusText = tong >= 1048576
        ? window.t("app.att_progress_mb", { pct, done: _mb(daGui), total: _mb(tong) })
        : window.t("app.att_progress", { pct });
    }
    // progress nổ dày đặc; vẽ lại chip tối đa 4 lần/giây là đủ mắt thấy nhích.
    const bay = Date.now();
    if (daGui < 0 || bay - ve > 250) { ve = bay; renderChips(); }
  };
  for (let lan = 0; ; lan++) {
    const fd = new FormData();
    fd.append("file", file, att.name);
    fd.append("brain", currentBrainPath());
    let resp;
    try {
      resp = await guiUpload(fd, onTien);
    } catch (e) {
      const kind = (e && e.kind) || (e && e.name === "TypeError" ? "client" : "net");
      if (kind === "client") {
        try { console.error("[upload] browser-side error:", e); } catch (_e) {}
        att.loi = true;
        att.statusText = window.t("app.att_client_err", { msg: String((e && (e.detail || e.message)) || e).slice(0, 80) });
        return;
      }
      // Mạng đứng/đứt thì tự thử lại (máy chủ có lưu dở cũng vô hại: mỗi lần là một tên
      // file tạm riêng). Máy chủ im sau khi đã nhận đủ thì KHÔNG thử lại vòng vòng.
      if (kind !== "server" && lan < TAI_THU_LAI) {
        att.statusText = window.t("app.att_retrying", { n: lan + 2 });
        renderChips();
        await new Promise(r => setTimeout(r, 1500 * (lan + 1)));
        continue;
      }
      att.loi = true;
      att.statusText = kind === "server" ? window.t("app.att_server_slow")
        : kind === "stall" ? window.t("app.att_stalled") : window.t("app.err_net_low");
      return;
    }
    if (resp.status < 200 || resp.status >= 300) {
      att.loi = true;
      att.statusText = window.t("app.att_server_err", { code: resp.status });
      return;
    }
    let up = null;
    try { up = JSON.parse(resp.text); } catch (e) {}
    if (!up || !up.ok) {
      att.loi = true;
      att.statusText = up && up.error ? (window.t("app.err_low") + ": " + up.error) : window.t("app.att_upload_err");
      return;
    }
    att.path = up.staged; att.name = up.name; att.size = up.size; att.kind = up.kind;
    att.url = up.url || "";   // đường xem lại trên máy chủ (bong bóng chat dùng, không phải blob)
    att.sources = up.sources; att.attachments = up.attachments;
    att.statusText = "";
    return;
  }
}
function taiLaiDinhKem(i) {
  const a = pendingAttachments[i];
  if (!a || a.uploading || !a.file) return;
  uploadFile(a.file, a);
}

const attachBtn = document.getElementById("attachBtn");
if (attachBtn) attachBtn.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  [...fileInput.files].forEach(f => uploadFile(f));
  fileInput.value = "";
});

// The composer "+" menu (composer-plus.js, 0.153.0) shares the upload path and the attachment list.
window.JavisAttach = {
  pick: () => fileInput.click(),
  upload: (f) => uploadFile(f),
  addBrainFile: (it) => {
    if (!it || !it.path || pendingAttachments.some(a => a.path === it.path)) return;
    pendingAttachments.push({ name: it.name, kind: it.kind || "file", preview: null, url: it.url || null, path: it.path,
      size: it.size || 0, sources: null, attachments: null, uploading: false, loi: false, xong: Promise.resolve() });
    renderChips();
  },
  note: (s) => { attachNote = String(s || ""); renderChips(); },
};

// A pasted picture becomes an attachment. Words paste as usual; past 12,000 characters or 150 lines chat-paste.js
// asks: paste, attach as .txt, or cancel (0.430.1).
function pasteAsTxt(text) {
  uploadFile(window.JavisPaste.textFile(text));
}
// #2158: files go to the main chat only while it shows (Javis screen, or a page with body.on-chat).
function mainChatOnScreen() {
  const page = nguCanhTrang();
  return !page || page === "home" || document.body.classList.contains("on-chat");
}
document.addEventListener("paste", (e) => {
  if (e.defaultPrevented || !mainChatOnScreen()) return;
  const items = e.clipboardData?.items;
  if (!items) return;
  for (const it of items) {
    if (it.kind === "file") {
      const f = it.getAsFile();
      if (f) { chupFile(f).then(uploadFile); e.preventDefault(); }   // 0.65.30: chép ngay, như lúc thả
    }
  }
  // Chỉ ô chat. Các ô khác (form Kết nối, đặt tên brain...) giữ Ctrl+V bình thường.
  if (e.defaultPrevented || e.target !== chatInput) return;
  const paste = window.JavisPaste;
  const txt = e.clipboardData.getData("text/plain") || "";
  if (!paste || !paste.isLong(txt)) return;   // chữ vừa phải: để trình duyệt tự dán, Ctrl+Z vẫn chạy
  e.preventDefault();
  const range = { start: chatInput.selectionStart, end: chatInput.selectionEnd };
  paste.offer(txt, (value) => paste.insertAt(chatInput, range, value), pasteAsTxt);
});

// Drag and drop. A box with its own drop zone (project drawer, Teams, a customer reply) is marked [data-localdrop]:
// its file stays there.
const inLocalDrop = (e) => !!(e.target && e.target.closest && e.target.closest("[data-localdrop]"));
let dragDepth = 0;
window.addEventListener("dragenter", (e) => {
  if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) {
    dragDepth++; if (!inLocalDrop(e) && mainChatOnScreen()) dropOverlay.classList.add("show");
  }
});
// dragover fires all the time, so it toggles the overlay.
window.addEventListener("dragover", (e) => {
  e.preventDefault();
  if (inLocalDrop(e) || !mainChatOnScreen()) dropOverlay.classList.remove("show");
  else if (dragDepth > 0) dropOverlay.classList.add("show");
});
window.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; dropOverlay.classList.remove("show"); } });
// Capture: a drop a local zone stops never bubbles here, and the overlay would stick.
window.addEventListener("drop", () => { dragDepth = 0; dropOverlay.classList.remove("show"); }, true);
window.addEventListener("drop", (e) => {
  if (inLocalDrop(e)) return;   // that zone took it
  e.preventDefault();           // or the browser opens the file in place of Javis
  if (!mainChatOnScreen()) return;
  // chupFile runs inside the event, before any await (see the function).
  if (e.dataTransfer?.files) [...e.dataTransfer.files].map(chupFile).forEach(p => p.then(f => uploadFile(f)));
});
// Chép dữ liệu file NGAY lúc thả hay dán (0.65.30). iPhone chỉ cho đọc file kéo thả (ảnh vừa chụp
// kéo từ góc màn hình) trong lúc sự kiện đang chạy; tải lên thì đọc SAU đó, lúc quyền đã hết, nên
// chủ dự án thấy ảnh hiện trên chip mà gửi thì hỏng. Lệnh đọc phải BẮT ĐẦU đồng bộ trong sự kiện;
// đọc được thì gói lại thành File mới mang bản sao, không đọc được thì trả file gốc như cũ.
function chupFile(f) {
  let doc;
  try { doc = f.arrayBuffer(); } catch (err) { return Promise.resolve(f); }
  return Promise.resolve(doc).then((buf) => (buf && buf.byteLength
    ? new File([buf], f.name || "anh-keo-tha.png", { type: f.type || "application/octet-stream", lastModified: f.lastModified || Date.now() })
    : f)).catch(() => f);
}

// ============================================
// Events
// ============================================
// How tall the chat box may grow, measured when asked so a resized window still gets the right limit.
function chatInputCap() {
  return document.body.classList.contains("on-chat") ? Math.round(window.innerHeight * 0.4) : 200;
}
chatInput.addEventListener("input", () => {
  // 0.206.0: the send button shows up next to Stop once there is text; 0.231.0: and in place of voice chat.
  if (isProcessing) syncActiveUI(); else updateStopBtn();
  chatInput.style.height = "auto";
  // Ô nhập NỞ THEO CHỮ như claude.ai (chủ yêu cầu 27/08): xuống dòng là thấy toàn bộ văn
  // bản, không phải cuộn trong một ô 3 dòng. Trần ở trang Trò chuyện là 40% màn hình
  // (đo lúc gõ nên đổi cỡ cửa sổ vẫn đúng); màn chính ô nhập nằm trong cột phải hẹp hơn
  // nên trần 200px, quá nữa mới cuộn trong ô. CSS chỉ giữ lưới đỡ 45vh, không chặn nữa.
  chatInput.style.height = Math.min(chatInput.scrollHeight, chatInputCap()) + "px";
  sendTypingHint();
  try { if (chatSuggest) chatSuggest.onInput(); } catch (e) {}
});
// 0.382.0: tell the server the owner started typing, at most once every 20 s per conversation, so it can reopen this
// conversation's engine process before the message lands (warm_pool.prewarm). Nothing is sent while a turn runs.
let _typingHintAt = 0, _typingHintSid = "";
function sendTypingHint() {
  // A hint, not a message: with no open socket there is simply nothing to warm.
  const sid = savedSessionId, now = Date.now();
  const open = !!ws && ws.readyState === WebSocket.OPEN;
  const due = sid !== _typingHintSid || now - _typingHintAt >= 20000;
  if (sid && open && due && !isProcessing && chatInput.value.trim()) {
    _typingHintAt = now; _typingHintSid = sid;
    try { ws.send(JSON.stringify({ action: "typing", session_id: sid })); } catch (e) {}
  }
}
// Enter sends on a computer; an IME composition and a touch screen (Enter = new line) never send. The rules live in
// chat-acts.js (JavisActs.enterSends) so the Team chat follows the same ones.
const chatInputComposing = window.JavisActs.trackComposition(chatInput);
// 2026-11-07: the likely next message shows grey in the empty box once Javis answers; Tab (or the ">" after it)
// fills it in. 2026-11-13: it stays while the owner types along it, Right Arrow takes one word, and a draft
// that goes another way is finished after a short pause. Shared with the Team chat (chat-suggest.js).
const chatSuggest = window.JavisSuggest ? window.JavisSuggest.attach({
  input: () => chatInput,
  composing: () => chatInputComposing(),
  maxHeight: () => chatInputCap(),
  // Dictation and a voice call write into the box themselves: no guessing over them.
  quiet: () => handsFreeActive() || !!document.querySelector("#hudVoice.dictating"),
}) : null;
function dropSuggest() { try { if (chatSuggest) chatSuggest.clear(); } catch (e) {} }
chatInput.addEventListener("keydown", (e) => {
  if (chatSuggest && chatSuggest.onKeydown(e)) return;
  if (window.JavisActs.enterSends(e, chatInputComposing())) { e.preventDefault(); sendMessage(); }
});
sendBtn.addEventListener("click", () => sendMessage());

// Chế độ luôn nghe (hands-free): bấm 1 lần → nghe liên tục đến khi bấm lại
let handsFree = false;

// Tắt rảnh tay từ chỗ KHÔNG phải cú bấm của người dùng (mic hỏng). Gom về một hàm vì trạng
// thái này nằm ở ba nơi - biến, lớp CSS của nút, và công tắc loa - và bỏ sót một nơi thì giao
// diện nói dối: nút vẫn sáng "đang nghe" trong khi không có gì đang nghe cả.
function tatRanhTay() {
  adaptive.cancel(); adaptiveContinuation="";
  adaptiveOutbox.clear();
  attention.stop(); _liveWaitingWake = false; _liveBusyUntil = 0;
  _liveToolCount = 0;
  liveWake.cancelListening();
  _sendEpoch++;
  clearTimeout(_tinChoTimer); _tinChoTimer = null; _tinChoLuot = null;
  _cauChoLuot = []; _cauChoOpts = null;   // 0.65.28: cúp máy thì bỏ câu đang chờ lượt
  clearTimeout(_tinDutMangTimer); _tinDutMangTimer = null; _tinDutMang = [];
  _choTaiLen = null; _tuGiong = false;
  handsFree = false;
  voice.handsFree = false;        // thôi rình ngắt lời ngay, đừng đợi vòng 500 ms
  voiceBtn.classList.remove("handsfree");
  // Gọi điện (0.65.18): cúp máy thì ẩn thanh gọi, nút mic về lại "gọi", và lần gọi sau thử lại
  // đường chính (chuyenSangCoBan chỉ đổi chế độ cho MỘT cuộc gọi).
  // Bọc try: vài test bóc riêng hàm này ra chạy, ở đó không có thanh gọi.
  try {
    _callMuted = false; voice.muted = false;
    _callSid = null;
    if (callBar) callBar.hide();
    voiceBtn.classList.remove("in-call");
    voiceBtn.title = window.t("bar.mic");
    voiceBtn.setAttribute("aria-label", window.t("bar.mic"));
    if (_callInfo && _callInfo.voice_mode) datCheDoGiong(_callInfo.voice_mode);
    // Cúp máy (0.65.22): thôi đo âm lượng lúc chờ và trả màn hình về tự tắt như thường.
    tatNgheAmLuong();
    if (window.JavisScreenAwake) window.JavisScreenAwake.release();
    if (_liveSom) { clearTimeout(_liveSom.henHuy); _liveSom = null; }   // 0.65.24: phiên nối sớm (tatLive đóng nó)
    _cuocGoiDaNoi = false;   // 0.65.25: cuộc gọi sau lại được chuyển đường Cơ bản nếu Live không mở
  } catch (e) {}
  voice.cancelListening();
  voice.stopSpeaking();
  tatLive();
  // Hang-up (0.339.0): tatLive only suspends the Live audio so the call can reopen after the wait; let it go now.
  try { if (window.JavisVoiceLive && window.JavisVoiceLive.release) window.JavisVoiceLive.release(); } catch (e) {}
  runActions(turn.micOff());
  updateVoiceFocus();
  try { if (window.JavisTts) window.JavisTts.set(false); } catch (e) {}
  try { updateStopBtn(); } catch (e) {}   // tests lift this function out alone
}

// Câu báo lỗi mic. Nói ĐÚNG nguyên nhân, vì ba nguyên nhân cần ba hành động khác hẳn nhau và
// câu chung "hãy cấp quyền" là lời khuyên KHÔNG LÀM ĐƯỢC với hai trong ba trường hợp.
function alertMic(err) {
  if (err === "not-allowed") {
    // Trang không chạy ở ngữ cảnh bảo mật thì trình duyệt chặn thẳng, và KHÔNG hề hỏi quyền.
    // Bảo họ "cấp quyền" lúc này là chỉ họ đi tìm một cái nút không tồn tại. Hay gặp khi mở
    // Javis qua địa chỉ LAN hoặc tên miền chưa có HTTPS.
    if (!window.isSecureContext) {
      alert(window.t("app.mic_insecure") + "\n" + "\n"
        + window.t("app.mic_insecure_fix"));
    } else {
      alert(window.t("app.mic_denied") + "\n" + "\n"
        + window.t("app.mic_denied_fix"));
    }
  } else if (err === "audio-capture") {
    // Trước đây lỗi này im lặng hoàn toàn: mic không bao giờ chạy mà không ai nói vì sao.
    alert(window.t("app.mic_none") + "\n" + "\n"
      + window.t("app.mic_none_fix"));
  } else if (err === "service-not-allowed") {
    alert(window.t("app.mic_service_blocked") + "\n" + "\n"
      + window.t("app.mic_service_blocked_fix"));
  } else if (err === "not-supported") {
    alert(window.t("app.mic_unsupported"));
  }
  // Lỗi khác (mạng, start-failed…) KHÔNG hiện hộp thoại: chúng thoáng qua và tự thử lại được,
  // còn hộp thoại thì chặn cứng cả trang.
}
voiceBtn.addEventListener("click", () => {
  if (voiceMode !== "live" && !voice.isSupported()) { alert(window.t("app.voice_unsupported")); return; }
  handsFree = !handsFree;
  if (handsFree) attention.start();
  voiceBtn.classList.toggle("handsfree", handsFree);
  updateStopBtn();
  if (handsFree) {
    // Bấm mic là GỌI: hiện thanh gọi, nút mic thành Cúp máy (0.65.18).
    _callMuted = false;
    _callSid = savedSessionId || null;
    voiceBtn.classList.add("in-call");
    voiceBtn.title = window.t("call.hangup");
    voiceBtn.setAttribute("aria-label", window.t("call.hangup"));
    if (callBar) { callBar.show(tenDuongGoi()); capNhatThanhGoi(); }
    // Giữ màn hình sáng suốt cuộc gọi (0.65.22): điện thoại khoá màn hình là trình duyệt cắt mic.
    try { if (window.JavisScreenAwake) window.JavisScreenAwake.hold(); } catch (e) {}
  }
  voice.handsFree = handsFree && voiceMode !== "live";   // bật ngay, không đợi vòng 500 ms
  // Loa đi theo mic (chủ repo yêu cầu 02/09): bật nghe là muốn NÓI CHUYỆN bằng giọng, nên
  // Javis phải đáp bằng giọng; tắt nghe là quay về gõ chữ, Javis im. Điện thoại từng không
  // có chỗ nào bật loa cả, nên gộp vào mic là một nút lo cả hai chiều.
  try { if (window.JavisTts) window.JavisTts.set(handsFree); } catch (e) {}
  // Voice V2 bậc Live: nút mic mở phiên nghe nói thẳng thay cho Web Speech + TTS.
  if (voiceMode === "live") {
    // 0.339.0: unlock the call's audio inside this press, so a session reopened later without one (after the wait)
    // still hears and sounds on an iPhone (voice-live.js unlock).
    if (handsFree) { try { if (window.JavisVoiceLive && window.JavisVoiceLive.unlock) window.JavisVoiceLive.unlock(); } catch (e) {} }
    // 0.203.0: a call answered from the incoming-call card opens with its reminder line (goiDenTheoLich).
    if (handsFree) batLive(layMoDauGoiDen());
    else tatRanhTay();
    return;
  }
  if (handsFree) {
    adaptive.start();
    voice.startListening();
  } else {
    tatRanhTay();
  }
});

// ---- Micro: máy tự lo, không còn ô cài đặt (0.65.19, docs/dev/2026-10-voice-call-spec.md mục 5) ----
// Im lặng bao lâu thì gửi: mặc định 1,2 giây; máy nào đã chọn mức khác ở bản cũ thì giữ mức đó
// (giá trị cũ vẫn dùng tiếp). Ngắt lời Javis bằng giọng: LUÔN bật, vì gọi điện mà không chen
// ngang được là cuộc gọi một chiều; khoá cũ javis.bargeIn = "0" không còn ô nào để bật lại nên
// không đọc nữa.
(function () {
  const ep = parseInt(localStorage.getItem("javis.endpoint") || "1200", 10);
  turn.opts.minDelay = [500, 800, 1200].includes(ep) ? ep : 1200;
  voice.bargeEnabled = true;
})();

// Tự nghe lại khi rảnh (không đang xử lý, không đang nói) - giữ mic sống ở hands-free
setInterval(() => {
  // Cờ rảnh tay cho voice.js: NGẮT LỜI chỉ được rình khi người dùng đang thật sự nói chuyện
  // bằng giọng. Đồng bộ ở đây chứ không rải theo từng chỗ bật/tắt rảnh tay (nút mic, Esc,
  // mic hỏng, phiên Live đóng - năm nơi), vì sót một nơi là ngắt lời hoặc chết câm hoặc rình
  // cả lúc người ta đã quay về gõ chữ. Vòng này chạy hai lần mỗi giây nên lệch không đáng kể.
  tickVoiceFocus();
  voice.handsFree = handsFree && voiceMode !== "live" && !attention.waiting();
  // `micHong()` là chốt thứ hai (chốt thứ nhất là tatRanhTay() trong onError). Giữ cả hai vì
  // vòng này chạy hai lần mỗi giây: sót một nhịp là một hộp thoại nữa đập vào mặt người dùng.
  //
  // KHÔNG còn đòi `!isProcessing`: trong lúc Javis đang nghĩ, người ta vẫn phải nói chen vào
  // hay nói thêm ngữ cảnh được, y như nói chuyện với người thật. Chốt cũ đóng mic suốt thời
  // gian xử lý (có khi vài chục giây) nên nói vào chỗ trống, không ai nghe (chủ dự án báo
  // 15/09). Tin nói lúc ấy đi qua sendMessage: nó dừng lượt cũ rồi gửi lại câu mới, và tin
  // đầu đã nằm trong kho phiên nên model vẫn thấy đủ ngữ cảnh.
  if (handsFree && voiceMode !== "live" && !voice.isListening && (!voice.isSpeaking() || voice._awaitingFirstAudio)
      && !voice.isTranscribing && adaptive.canListen()
      && !(voice.micHong && voice.micHong())) {
    voice.startListening(true, !!voice._awaitingFirstAudio);   // giữ audio đang tải cho tới khi có chữ mới
  }
}, 500);

document.getElementById("voiceFocusResume").addEventListener("click", () => {
  // A press: unlock the Live audio again before the session reopens (0.339.0, voice-live.js unlock).
  try { if (voiceMode === "live" && window.JavisVoiceLive && window.JavisVoiceLive.unlock) window.JavisVoiceLive.unlock(); } catch (e) {}
  resumeVoiceFocus();
});

// Phím Space KHÔNG còn mở mic (0.65.18, chủ dự án chốt 01/10): bấm mic là gọi, Esc là cúp. Bỏ để
// không ai lỡ chạm Space mà mở mic, và không còn kiểu bộ đàm song song với kiểu gọi điện.
document.addEventListener("keydown", (e) => {
  if (e.code === "Escape") {
    // Esc chỉ thoát chế độ rảnh tay + tắt mic + đóng popup node nếu đang mở. KHÔNG còn dừng câu
    // trả lời hay ngắt Javis đang nói (đã bỏ theo yêu cầu - đã có nút bật/tắt tiếng và nút Dừng).
    tatRanhTay();
    try { if (window.JavisTts) window.JavisTts.set(false); } catch (e2) {}   // Esc = thoát nói chuyện bằng giọng
    if (typeof closeNodePopup === "function") closeNodePopup();
  }
});

// Reset
document.getElementById("resetBtn").addEventListener("click", () => {
  tatRanhTay();
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ action: "reset" }));
  chatArea.innerHTML = "";
  convo = []; savedSessionId = null;   // xoá phiên đã lưu (số liệu giữ nguyên)
  persistSession();
});

// ---- Chọn giọng / tốc độ / ngôn ngữ nghe ----
// 0.58.8: bảy thẻ radio giọng + thanh trượt tốc độ + hai thẻ ngôn ngữ nghe đổi hết thành ô
// chọn, và popover nổi (di sản từ hồi bộ chọn nằm trên thanh tiêu đề) đã gỡ - mọi thứ nay
// nằm thẳng trong trang Cài đặt. KHOÁ localStorage giữ nguyên nên không ai bị reset.
const voiceSel = document.getElementById("voiceSel");
const rateSel = document.getElementById("rateSel");
const savedVoice = localStorage.getItem("javis.voice") || "en-US-EmmaMultilingualNeural";
const savedRate = parseFloat(localStorage.getItem("javis.rate") || "1.10");
// Ngôn ngữ NGHE theo ngôn ngữ giao diện (0.65.19, bỏ ô "Ngôn ngữ nghe"): en thì en-US, còn lại
// vi-VN. Câu Việt xen tiếng Anh đã có tai nghe lại (voice_ear) lo, không cần chọn tay nữa.
function recLangTheoGiaoDien() {
  try { return (window.JavisI18n && window.JavisI18n.lang() === "en") ? "en-US" : "vi-VN"; } catch (e) { return "vi-VN"; }
}
function rateToPct(r) { const p = ((r - 1) * 100).toFixed(0); return (p >= 0 ? "+" : "") + p + "%"; }
// Gán value cho <select> mà giá trị đó không có trong danh sách thì select về RỖNG (ô trắng,
// không lỗi, không ai biết). Nên mọi chỗ gán đều phải có đường lùi.
function _chonHoacDau(sel, val) {
  if (!sel) return val;
  sel.value = val;
  if (!sel.value) sel.selectedIndex = 0;
  return sel.value;
}
const voiceNow = _chonHoacDau(voiceSel, savedVoice);
const recNow = recLangTheoGiaoDien();
// Tốc độ: thanh trượt cũ đẻ ra giá trị bất kỳ (1,37×) còn ô chọn chỉ có 5 mức, nên phải NÉO
// về mức gần nhất thay vì bỏ trống ô.
let rateNow = savedRate;
if (rateSel) {
  let gan = null;
  Array.from(rateSel.options).forEach(o => {
    const x = parseFloat(o.value);
    if (gan === null || Math.abs(x - savedRate) < Math.abs(gan - savedRate)) gan = x;
  });
  if (gan !== null) { rateNow = gan; rateSel.value = gan.toFixed(2); }
}
voice.setVoice(voiceNow); voice.setRate(rateToPct(rateNow)); voice.setRecognitionLang(recNow);
if (voiceSel) voiceSel.addEventListener("change", () => {
  voice.setVoice(voiceSel.value); localStorage.setItem("javis.voice", voiceSel.value);
});
if (rateSel) rateSel.addEventListener("change", () => {
  const r = parseFloat(rateSel.value);
  voice.setRate(rateToPct(r)); localStorage.setItem("javis.rate", r.toString());
});
window.addEventListener("javis:i18n", () => {
  const lang = recLangTheoGiaoDien();
  if (lang === voice.lang && !voice.langAuto) return;
  tatRanhTay();
  voice.setRecognitionLang(lang);
});
// Nút "Nghe thử" của thẻ Giọng nói (console.js renderVoiceCard) khi đường gọi là Cơ bản: đọc một
// câu bằng giọng đang chọn. force: nghe thử là hành động chủ động, phải kêu kể cả khi loa đang tắt.
window.JavisVoiceSample = () => voice.speak(window.t("app.voice_sample"), { force: true });
// Loa đi theo cuộc gọi: bấm mic là gọi (bật loa), cúp máy là tắt (quick-settings.js giữ trạng thái).
// Công tắc "Đọc trả lời bằng giọng" ở Cài đặt đã bỏ từ 0.65.19 vì trùng với nút mic.

// Resume AudioContext khi user tương tác lần đầu (để analyser pulse hoạt động)
function resumeAudio() {
  try { voice._ensureCtx(); } catch (e) {}
}
document.addEventListener("click", resumeAudio, { once: true });
document.addEventListener("keydown", resumeAudio, { once: true });


// Nhãn hiển thị cho TỪNG provider. Trước đây chỉ có hai nhánh openrouter-hoặc-CLI, nên chọn
// Groq/Gemini/OpenAI đều bị dán nhãn "CLI" - vừa sai, vừa phạm đúng luật trong CLAUDE.md là
// phải trả lời ĐÚNG engine đang chạy.
const ENGINE_LABEL = {
  "anthropic-cli": "Claude Code", "openai-oauth": "ChatGPT", "openrouter": "OpenRouter",
  "openai": "OpenAI", "anthropic-api": "Anthropic", "gemini": "Gemini", "groq": "Groq",
  "deepseek": "DeepSeek", "ollama": "Ollama",
  // Hai engine CLI gói thuê bao. Nhãn phải TÁCH khỏi nhà cung cấp API cùng tên: khác đường
  // và khác hoá đơn (gói đã trả, so với API key trả theo lượt gọi).
  "grok-cli": "Grok Build", "antigravity-cli": "Antigravity",
  // A gateway the owner points Javis at: the label says which wire format, not who serves it.
  "openai-compat": "OpenAI Compatible", "anthropic-compat": "Anthropic Compatible",
};
// Một dòng nhỏ dưới câu trả lời: lượt này chạy BẰNG GÌ, ở chế độ nào, và tốn bao nhiêu
// token vào. Trước đây chuyện này hoàn toàn vô hình - chỉ lộ ra khi nhà cung cấp báo vượt hạn
// mức, tức là đã muộn. Thấy được thì người dùng tự biết mức vừa bật có ăn thật hay không.
// Tên NÓI ĐÚNG NÓ LÀM GÌ, không phải nó cũ hay mới. "Đường cũ" là góc nhìn của người viết
// code; với người dùng đó là chế độ gửi đủ mọi thứ, an toàn nhất, và đúng là thứ họ chọn khi
// bấm "Tắt" - gọi nó là "cũ" vừa nghe như đang xin lỗi, vừa làm người ta tưởng máy đang hỏng.
// Tên ở đây khớp tên nút bên trang Mức dùng để nhìn một dòng là biết mình đang ở đâu.
//
// Engine+model đứng ĐẦU dòng này từ 0.52.13. Trước đó nó là một badge riêng ở đầu khung hội
// thoại, và badge ấy có hai vấn đề: nó chiếm chỗ để lặp lại thứ thanh model ngay dưới ô chat
// đã nói, và nó chỉ nói về LƯỢT CUỐI - cuộn ngược lên một hội thoại từng đổi model, hay từng
// bị đẩy sang model dự phòng lúc model chính quá tải, thì badge nói sai về mọi tin phía trên.
// Gắn vào TỪNG TIN thì mỗi tin tự khai đúng bộ não đã sinh ra nó, và đầu khung được trả lại.
const CTX_PATH_LABEL = {
  legacy: "app.ctx_legacy", sources: "app.ctx_sources", fast: "app.ctx_fast",
  readonly: "app.ctx_readonly", orchestrator: "app.ctx_orchestrator", write: "app.ctx_write",
  workflow: "app.ctx_workflow",
  // Bot chuyên trách vốn nhẹ hơn cả mức Siêu tiết kiệm (không CLAUDE.md, không MEMORY.md,
  // không đặc tả tool) nên nó có tên riêng - gộp vào "Đầy đủ" là nói ngược hẳn sự thật.
  bot: "app.ctx_bot",
};
function _renderCtxLine(msgEl, data) {
  // Có engine mà chưa có ctx_path thì VẪN vẽ: hai thứ đến từ hai chỗ khác nhau trong payload,
  // và bỏ cả dòng chỉ vì thiếu một nửa là mất luôn nửa đang có.
  if (!msgEl || !data || !(data.ctx_path || data.engine)) return;
  const cu = data.ctx_path === "legacy";
  const old = msgEl.querySelector(".msg-ctx");
  if (old) old.remove();
  const el = document.createElement("div");
  // Lớp "saved" (tô khác) chỉ có nghĩa khi BIẾT lượt này đi đường tiết kiệm. Không có ctx_path
  // thì đừng đoán - gắn bừa là nói dối bằng màu sắc.
  el.className = "msg-ctx" + (data.ctx_path && !cu ? " saved" : "");
  // Bấm vào là sang trang Mức dùng, nơi có khối chọn mức ngay đầu trang - thấy chế độ đang
  // chạy mà không biết chỉnh ở đâu thì thông tin đó cũng chỉ để bực mình.
  el.dataset.usageGoto = "usage";
  const phan = [];
  if (data.engine) {
    // Tên model cắt ngắn cho vừa dòng; tên đầy đủ nằm ở tooltip bên dưới.
    phan.push((ENGINE_LABEL[data.engine] || data.engine)
              + (data.model ? " · " + _shortModel(data.model) : ""));
  }
  if (data.ctx_path) phan.push(CTX_PATH_LABEL[data.ctx_path] ? window.t(CTX_PATH_LABEL[data.ctx_path]) : data.ctx_path);
  // 0.374.0: no token count on the line any more (owner 28/10/2026); the Usage page has the numbers.
  el.textContent = phan.join(" · ");
  const chuThich = [];
  if (data.engine) {
    chuThich.push(window.t("app.ctx_engine", { model: data.model ? ": " + data.model : "" }));
  }
  if (data.ctx_path) {
    chuThich.push(cu ? window.t("app.ctx_hint_full")
                     : window.t("app.ctx_hint_saving"));
  }
  el.title = chuThich.join("\n");
  msgEl.appendChild(el);
}

async function refreshTgStatus() {
  const el = document.getElementById("setTgStatus");
  if (!el) return;
  try {
    const s = await (await fetch("/telegram/status")).json();
    if (!s.enabled) el.innerHTML = ic("circle", { cls: "ic-fill ic-dim" }) + " " + window.t("settings.tag_off");
    else if (!s.token_set) el.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " " + window.t("app.tg_no_token");
    else el.innerHTML = s.running ? ic("circle", { cls: "ic-fill ic-ok" }) + " " + window.t("kanban.st_running") + (s.chat_id ? " " + window.t("app.tg_only_chat") + " " + s.chat_id : " " + window.t("app.tg_everyone")) : ic("loader") + " " + window.t("app.tg_not_running");
    // Menu lệnh "/" đặt hụt: bot vẫn chạy nên mọi thứ ở trên vẫn xanh, chỉ là gõ "/" trong
    // Telegram không sổ ra danh sách lệnh. Không nói ra thì không ai đoán được vì sao.
    if (s.loi_menu_lenh) el.innerHTML += '<div class="set-note">' + ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(s.loi_menu_lenh) + "</div>";
  } catch (e) { el.textContent = ""; }
}


// ============================================
// Mức dùng (token Javis tự đo, đa nhà cung cấp) - panel sidebar
// ============================================
const _PROV_LABEL = { cli: "Claude Code", codex: "ChatGPT", openrouter: "OpenRouter", openai: "OpenAI", "anthropic-api": "Anthropic", gemini: "Gemini", groq: "Groq", deepseek: "DeepSeek" };
function _fmtTok(n) {
  n = +n || 0;
  if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + "k";
  return "" + n;
}
function _shortModel(m) { return (m || "").split("/").pop().replace(/^(claude-|gpt-)/, "").slice(0, 22); }
async function refreshUsage() {
  const el = document.getElementById("usagePanel"); if (!el) return;
  let d; try { d = await (await fetch("/usage")).json(); } catch (e) { return; }
  // Hôm nay chưa có lượt nào → hiện TỔNG tích luỹ để không trống trơn.
  let src = d.today, scope = window.t("app.usage_today");
  if ((!src || !(src.items || []).length) && d.all_time && (d.all_time.items || []).length) { src = d.all_time; scope = window.t("app.usage_alltime"); }
  const items = (src && src.items) || [];
  const tot = (src && src.total) || { in: 0, out: 0, cost: 0 };
  const row = (nameHtml, tok, extra) => `<div style="display:flex;justify-content:space-between;gap:6px;font-size:11px;padding:1px 0;${extra || ""}"><span style="color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${nameHtml}</span><span style="color:#7aa2ff;white-space:nowrap;font-variant-numeric:tabular-nums">${tok}</span></div>`;
  let html;
  if (!items.length) {
    html = `<div class="mcp-item dim">${window.t("app.usage_none_today")}</div>`;
  } else {
    html = items.map(i => {
      const lbl = _PROV_LABEL[i.provider] || escapeHtml(i.provider);
      const cost = i.cost > 0 ? ` · $${i.cost.toFixed(i.cost < 0.01 ? 4 : 2)}` : "";
      const nm = `${escapeHtml(lbl)} <span class="dim">${escapeHtml(_shortModel(i.model))}</span>`;
      return row(nm, `${_fmtTok(i.in)}↑ ${_fmtTok(i.out)}↓${cost}`);
    }).join("");
    html += row(`<b>${window.t("app.usage_total")} ${scope}</b>`, `<b>${_fmtTok(tot.in)}↑ ${_fmtTok(tot.out)}↓${tot.cost > 0 ? " · $" + tot.cost.toFixed(2) : ""}</b>`, "border-top:1px solid var(--hairline);margin-top:2px;padding-top:3px");
  }
  html += await _usageSavingRow();
  if (d.openrouter && d.openrouter.remaining != null) {
    html += row(window.t("app.or_remaining"), `$${(+d.openrouter.remaining).toFixed(2)}`, "margin-top:4px;color:var(--green)");
  }
  el.innerHTML = html;
}

// Một dòng "đang tiết kiệm bao nhiêu" ngay dưới bảng Mức dùng.
//
// Vì sao đặt ở đây: panel này trả lời "tiêu bao nhiêu", nhưng con số đó vô nghĩa nếu không
// biết mình đang ở mức nào. Người dùng nhìn thấy 40k token mà không biết đáng lẽ là 400k, hay
// đáng lẽ chỉ 4k. Ghép hai thứ lại thì một liếc mắt là đủ hiểu.
//
// Cache 60 giây: refreshUsage chạy sau MỖI lượt chat, mà /runtime/muc phải dựng lại prompt
// thật để ước lượng - gọi mỗi lượt là tự bắt mình trả giá cho cái panel đo giá.
let _savingCache = { at: 0, html: "" };
async function _usageSavingRow() {
  const now = Date.now();
  if (now - _savingCache.at < 60000) return _savingCache.html;
  let d;
  try { d = await (await fetch("/runtime/muc")).json(); }
  catch (e) { return _savingCache.html; }
  const ten = ((d.danh_sach || []).find(p => p.id === d.muc) || {}).nhan
    || (d.muc === "custom" ? window.t("app.saving_custom") : "?");
  const dod = d.do_duoc || {};
  const uoc = ((d.uoc_tinh || {}).muc || {})[d.muc] || {};
  // Ưu tiên số ĐO ĐƯỢC; chưa đủ dữ liệu thì mới dùng ước lượng, và nói rõ là ước lượng.
  let phu;
  if (dod.du_du_lieu) phu = window.t("app.saving_measured", { p: dod.phan_tram });
  else if (d.muc === "off") phu = window.t("app.saving_off");
  else if (uoc.phan_tram) phu = window.t("app.saving_est", { p: uoc.phan_tram });
  else phu = window.t("app.saving_unknown");
  const html = `<div style="display:flex;justify-content:space-between;gap:6px;font-size:11px;padding:3px 0 0;margin-top:3px;border-top:1px solid var(--hairline);cursor:pointer" data-usage-goto="usage" title="${window.t("app.open_usage_page")}">`
    + `<span style="color:var(--text2)">${window.t("app.saving_label")} <b>${escapeHtml(ten)}</b></span>`
    + `<span style="color:#7aa2ff;white-space:nowrap">${escapeHtml(phu)}</span></div>`;
  _savingCache = { at: now, html };
  return html;
}

// Bấm vào dòng đó thì sang thẳng trang Mức dùng - đỡ phải đi tìm trong rail.
document.addEventListener("click", (e) => {
  const hit = e.target && e.target.closest && e.target.closest("[data-usage-goto]");
  if (!hit) return;
  try { window.Alpine.store("nav").go(hit.dataset.usageGoto); } catch (err) {}
});

// Nút thu nhỏ / mở to hộp MỨC DÙNG (nhớ trạng thái qua localStorage).
(function initUsageToggle() {
  const box = document.getElementById("usageFloat"), btn = document.getElementById("usageToggle");
  if (!box || !btn) return;
  const apply = (col) => { box.classList.toggle("collapsed", col); btn.textContent = col ? "▸" : "▾"; };
  apply(localStorage.getItem("javis.usageCollapsed") === "1");
  btn.onclick = () => {
    const col = !box.classList.contains("collapsed");
    apply(col);
    try { localStorage.setItem("javis.usageCollapsed", col ? "1" : "0"); } catch (e) {}
  };
})();

// ============================================
// Auth (đăng nhập) + Settings
// ============================================
const authOverlay = document.getElementById("authOverlay");
const settingsOverlay = document.getElementById("settingsOverlay");
let _settingsCache = null;

async function initAuth() {
  try {
    const s = await (await fetch("/auth/status")).json();
    if (s.auth_required && !s.authed) {
      authOverlay.classList.add("open");   // chặn cho tới khi đăng nhập
    }
  } catch (e) {}
}

// Gọi /auth/status với vài lần thử lại - app "Thêm vào màn hình chính" trên iPhone khởi
// động NGUỘI mỗi lần mở lại (tiến trình mạng mới tinh, không như tab Safari giữ ấm), nên
// lần gọi đầu hay timeout/lỗi trong lúc mạng chưa kịp lên. Trả về null (KHÔNG PHẢI {})
// khi hỏi mãi vẫn không được, để bên gọi phân biệt "chưa rõ" với "chắc chắn chưa đăng nhập".
async function _fetchAuthStatus(retries = 3, delayMs = 500) {
  for (let i = 0; i < retries; i++) {
    try {
      const r = await fetch("/auth/status");
      if (r.ok) return await r.json();
    } catch (e) {}
    if (i < retries - 1) await new Promise((res) => setTimeout(res, delayMs));
  }
  return null;
}

async function openSetup(status) {
  await window.JavisNapCham.cho("setup");
  if (window.JavisSetup) return window.JavisSetup.open(status);
  authOverlay.classList.add("open");
  document.getElementById("authErr").textContent = window.t("app.err_net");
}

async function initAuthGate() {
  const s = await _fetchAuthStatus();
  // null = hỏi server thất bại hẳn (mất mạng thật) - ĐỪNG ép màn đăng nhập lên trong lúc
  // cookie phiên rất có thể vẫn còn hợp lệ, chỉ là chưa hỏi được. Cứ để nguyên UI, mọi lệnh
  // gọi API thật sự (chat, file...) tự lộ ra nếu phiên đã hết hạn thật.
  if (!s) return;
  if (s.authed) { _authedThisPage = true;
    window.JavisChatCache?.signedIn?.(s.account);   // served to nobody, signed in since: it keeps chats from now on
    if (s.setup_step || (s.needs_setup && !s.setup_done)) await openSetup(s);
    return;
  }
  if (s.needs_setup && s.setup_locked) {
    // The owner's password went missing (owner incident 2026-11-22): the server refuses a new account from here, so
    // show the sign-in page with the way back instead of a form anyone could have filled in. One short line stays out;
    // the steps to get back in fold into the (i) button (docs/quy-uoc-dev.md, "Chữ giải thích gập vào nút (i)").
    authOverlay.classList.add("open");
    const err = document.getElementById("authErr");
    if (err) {
      const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
      err.innerHTML = esc(window.t("app.setup_locked")) + (window.JavisInfo
        ? " " + window.JavisInfo.pair(esc(window.t("app.setup_locked_how")), window.t("info.more")) : "");
    }
    return;
  }
  if (s.needs_setup) {
    await openSetup(s);
  } else {
    window.JavisSetup?.close();
    authOverlay.classList.add("open");
  }
}
document.getElementById("authSubmit").addEventListener("click", async () => {
  const codeWrap = document.getElementById("authCodeWrap");
  const codeInp = document.getElementById("authCode");
  const fd = new FormData();
  fd.append("username", document.getElementById("authUser").value.trim());
  fd.append("password", document.getElementById("authPass").value);
  if (codeInp && codeInp.value.trim()) fd.append("code", codeInp.value.trim());
  const keep = document.getElementById("authRemember");
  fd.append("remember", keep && !keep.checked ? "0" : "1");
  const err = document.getElementById("authErr"); err.textContent = "";
  try {
    const r = await fetch("/auth/login", { method: "POST", body: fd });
    const d = await r.json();
    if (d.ok) await window.JavisChatCache?.enter?.(d.account);   // another account than before: its open tabs let go now
    if (d.ok && d.must_change_password) {
      // Temporary password (2026-12-20): the "setpw" screen, given the one just typed.
      if (!(await window.JavisNapCham.cho("setpw"))) { location.reload(); return; }
      authOverlay.classList.remove("open");
      window.JavisSetPassword.showFirst(fd.get("password"));
      return;
    }
    if (d.ok) {
      // The server accepted the password. If the browser did not keep the session cookie, a
      // reload shows this same empty form again with no error, which reads as "the right
      // password does not work" (customer report 2026-10-11). Check before reloading.
      const s = await _fetchAuthStatus(2, 300);
      if (s && s.authed === false) { err.textContent = window.t("app.login_cookie_lost"); return; }
      location.reload(); return;
    }
    // needs_2fa = mật khẩu ĐÚNG rồi, chỉ còn thiếu mã. Hiện ô mã và đưa con trỏ vào đó luôn,
    // đừng bắt người ta tự nhận ra là có thêm một ô mới xuất hiện bên dưới.
    if (d.needs_2fa && codeWrap) {
      codeWrap.style.display = "";
      if (codeInp) { codeInp.value = ""; codeInp.focus(); }
    }
    err.textContent = d.error || window.t("app.login_failed");
  } catch (e) { err.textContent = window.t("app.err_net"); }
});
// "Keep me signed in" box: this device remembers the last choice, so a borrowed device someone unticked once stays
// unticked next time. Only the tick is stored, never a name or password.
(() => {
  const box = document.getElementById("authRemember");
  if (!box) return;
  try { if (localStorage.getItem("javis.rememberLogin") === "0") box.checked = false; } catch (e) {}
  box.addEventListener("change", () => {
    try { localStorage.setItem("javis.rememberLogin", box.checked ? "1" : "0"); } catch (e) {}
  });
})();
// Eye button: lets the user check what they typed (a Hostinger customer could not tell a typo
// from a wrong env password, 2026-10-05). Focus stays in the field so Enter still signs in.
(() => {
  const eye = document.getElementById("authPassEye"), inp = document.getElementById("authPass");
  if (!eye || !inp) return;
  eye.addEventListener("mousedown", (e) => e.preventDefault());
  eye.addEventListener("click", () => {
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    eye.setAttribute("aria-pressed", show ? "true" : "false");
  });
})();
// Welcome wizard: one eye state for the two password boxes, so both can be read side by side to compare.
(() => {
  const boxes = ["wzPass", "wzPass2"].map((id) => document.getElementById(id)).filter(Boolean);
  const eyes = Array.from(document.querySelectorAll("#setupWizard .wz-pw-eye"));
  if (!boxes.length || !eyes.length) return;
  eyes.forEach((eye) => {
    eye.addEventListener("mousedown", (e) => e.preventDefault());
    eye.addEventListener("click", () => {
      const show = boxes[0].type === "password";
      boxes.forEach((b) => { b.type = show ? "text" : "password"; });
      eyes.forEach((b) => b.setAttribute("aria-pressed", show ? "true" : "false"));
    });
  });
  // Typing again clears the "do not match" line, so it never sits there after the fix.
  boxes.forEach((b) => b.addEventListener("input", () => {
    const err = document.getElementById("wzErr");
    if (err && err.textContent === window.t("app.pw_mismatch")) err.textContent = "";
  }));
})();
["authPass", "authCode"].forEach((id) => {
  const el = document.getElementById(id);
  if (el) el.addEventListener("keydown", (e) => { if (e.key === "Enter") document.getElementById("authSubmit").click(); });
});

// ---- Settings ----
// Ô "Model Claude (khi dùng CLI)" nạp danh sách từ server thay vì ba lựa chọn ghi cứng trong
// index.html. Ghi cứng là một cái bẫy im lặng: dòng model mới (Fable) không có trong ô, mà
// gán `select.value` một giá trị không có option thì trình duyệt lặng lẽ nhả về "" - tức mở
// Cài đặt rồi bấm Lưu là model đang chạy bị đổi về Mặc định mà không ai nói gì.
async function loadClaudeModels(cur) {
  const sel = document.getElementById("setClaudeModel");
  if (!sel) return;
  let ids = [];
  try {
    const d = await (await fetch("/provider/models?provider=anthropic-cli")).json();
    ids = d.models || [];
  } catch (e) {}
  if (cur && ids.indexOf(cur) < 0) ids.unshift(cur);   // model đang chạy luôn phải có mặt
  const nhan = (id) => id.charAt(0).toUpperCase() + id.slice(1);
  sel.innerHTML = '<option value="">' + window.t("common.default") + '</option>'
    + ids.map((id) => `<option value="${id}">${nhan(id)}</option>`).join("");
  sel.value = cur || "";
}

async function openSettings() {
  settingsOverlay.classList.add("open");
  try {
    const s = await (await fetch("/settings")).json();
    _settingsCache = s;
    document.getElementById("setWsName").value = s.workspace_name || "";
    document.getElementById("setEngine").value = (s.model && s.model.engine) || "cli";
    await loadClaudeModels((s.model && s.model.claude_model) || "");
    loadOrModels((s.model && s.model.openrouter_model) || "");
    document.getElementById("setKeyHint").textContent = (s.model && s.model.openrouter_key_set) ? window.t("app.saved_paren", { v: s.model.openrouter_key }) : window.t("app.none_paren");
    document.getElementById("setTgEnabled").checked = !!(s.telegram && s.telegram.enabled);
    document.getElementById("setTgChat").value = (s.telegram && s.telegram.chat_id) || "";
    document.getElementById("setTgHint").textContent = (s.telegram && s.telegram.token_set) ? window.t("app.saved_paren", { v: s.telegram.token }) : window.t("app.none_paren");
    refreshTgStatus();
    await refreshAuthRow();
  } catch (e) {}
}
// Đổ trạng thái tài khoản vào khối #quickSet. Đọc /auth/status chứ không dựa vào _settingsCache:
// khối này còn được NHÚNG sang trang Cài đặt của console (console.js renderSettings) mà đường đó
// KHÔNG đi qua openSettings(), nên cache rỗng - và cache rỗng thì nút Lưu tưởng là "chưa có tài
// khoản" rồi đi nhầm sang /auth/setup, nhận 400 "Đã có tài khoản". Đó đúng là lỗi bấm-Lưu-không-ăn.
async function refreshAuthRow() {
  const st = document.getElementById("setAuthState");
  if (!st) return false;
  let a = {};
  try { a = await (await fetch("/auth/status")).json(); } catch (e) { return false; }
  const co = !a.needs_setup;
  st.innerHTML = co
    ? ic("check", { cls: "ic-ok" }) + " " + window.t("app.pw_set")
    : ic("triangle-alert", { cls: "ic-warn" }) + " " + window.t("app.pw_unset");
  const u = document.getElementById("setAuthUser");
  if (u && a.username) u.value = a.username;
  const cur = document.getElementById("setAuthCur");
  const curLbl = document.getElementById("setAuthCurLbl");
  if (cur) { cur.hidden = !co; if (!co) cur.value = ""; }
  if (curLbl) curLbl.hidden = !co;
  const p = document.getElementById("setAuthPass");
  if (p) p.placeholder = co ? window.t("app.pw_ph_change") : window.t("app.pw_ph_set");
  // The server refuses to turn off login on a public server (0.224.0), so do not offer it there.
  const off = document.getElementById("disableAuthBtn");
  if (off) off.hidden = !co || !!a.require_login;
  return co;
}
window.__javisRefreshAuthRow = refreshAuthRow;

// Turn off login (0.224.0, security report C2): the server wants the current password and, with
// 2FA on, a code. Shared by both account surfaces (this settings block and console.js renderAccount).
// Returns {ok, error}; ok=false with no error means the user cancelled.
async function disableLogin(password) {
  if (!password) return { ok: false, error: window.t("app.pw_need_cur") };
  if (!confirm(window.t("app.disable_auth_confirm"))) return { ok: false };
  const send = async (code) => {
    const fd = new FormData();
    fd.append("password", password);
    if (code) fd.append("code", code);
    return (await fetch("/auth/disable", { method: "POST", body: fd })).json();
  };
  try {
    let r = await send("");
    if (!r.ok && r.needs_2fa) {
      const code = (prompt(window.t("app.disable_auth_code")) || "").trim();
      if (!code) return { ok: false };
      r = await send(code);
    }
    return r.ok ? { ok: true } : { ok: false, error: r.error || window.t("app.err_low") };
  } catch (e) { return { ok: false, error: window.t("app.err_net_low") }; }
}
window.__javisDisableLogin = disableLogin;
function _saveSetting(section, dataObj, btn) {
  const fd = new FormData();
  fd.append("section", section);
  fd.append("data", JSON.stringify(dataObj));
  const old = btn.textContent; btn.disabled = true; btn.textContent = window.t("settings.saving");
  return fetch("/settings", { method: "POST", body: fd }).then(r => r.json()).then(d => {
    btn.innerHTML = d.ok ? ic("check", { cls: "ic-ok" }) + " " + window.t("proj.instr_saved") : (ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(d.error || window.t("app.err_low")));
    setTimeout(() => { btn.textContent = old; btn.disabled = false; }, 1500);
    return d;
  }).catch(() => { btn.textContent = old; btn.disabled = false; });
}
if (document.getElementById("settingsBtn")) {
  document.getElementById("settingsBtn").addEventListener("click", openSettings);
  document.getElementById("settingsClose").addEventListener("click", () => settingsOverlay.classList.remove("open"));
  settingsOverlay.addEventListener("click", (e) => { if (e.target === settingsOverlay) settingsOverlay.classList.remove("open"); });

  document.getElementById("saveGeneral").addEventListener("click", (e) => {
    _saveSetting("general", { workspace_name: document.getElementById("setWsName").value.trim() }, e.target)
      .then(() => { const wn = document.getElementById("workspaceName"); if (wn) wn.textContent = document.getElementById("setWsName").value.trim() || "Javis OS"; });
  });
  document.getElementById("saveModel").addEventListener("click", (e) => {
    const sel = document.getElementById("setOrModelSel");
    const orModel = (sel.value === "__custom__") ? document.getElementById("setOrModel").value.trim() : sel.value;
    const d = { engine: document.getElementById("setEngine").value, claude_model: document.getElementById("setClaudeModel").value, openrouter_model: orModel };
    const k = document.getElementById("setOrKey").value.trim(); if (k) d.openrouter_key = k;
    _saveSetting("model", d, e.target).then(() => { document.getElementById("setOrKey").value = ""; openSettings(); });
  });
  // Dropdown model OpenRouter: chọn custom → hiện ô nhập tay
  document.getElementById("setOrModelSel").addEventListener("change", (e) => {
    document.getElementById("setOrModel").style.display = (e.target.value === "__custom__") ? "block" : "none";
  });
  document.getElementById("loadModelsBtn").addEventListener("click", (e) => {
    e.preventDefault();
    const cur = document.getElementById("setOrModelSel").value;
    loadOrModels(cur === "__custom__" ? document.getElementById("setOrModel").value.trim() : cur, true);
  });
  document.getElementById("saveTelegram").addEventListener("click", (e) => {
    document.getElementById("setTgEnabled").checked = true;   // "Lưu & bật" = luôn bật
    const d = { enabled: true, chat_id: document.getElementById("setTgChat").value.trim() };
    const t = document.getElementById("setTgToken").value.trim(); if (t) d.token = t;
    _saveSetting("telegram", d, e.target).then(() => { document.getElementById("setTgToken").value = ""; setTimeout(() => { openSettings(); refreshTgStatus(); }, 600); });
  });
  // Toggle bật/tắt tức thì (off → dừng bot, on → chạy lại)
  document.getElementById("setTgEnabled").addEventListener("change", async (ev) => {
    const fd = new FormData(); fd.append("section", "telegram"); fd.append("data", JSON.stringify({ enabled: ev.target.checked }));
    try { await fetch("/settings", { method: "POST", body: fd }); } catch (e) {}
    setTimeout(refreshTgStatus, 600);
  });
  document.getElementById("testTelegram").addEventListener("click", async (e) => {
    const btn = e.target; btn.disabled = true; const old = btn.textContent; btn.textContent = window.t("app.sending");
    try {
      const r = await (await fetch("/telegram/test", { method: "POST" })).json();
      btn.innerHTML = r.ok
        ? (r.total > 1 ? `${ic("check", { cls: "ic-ok" })} ${window.t("app.tg_sent_n", { sent: Number(r.sent) || 0, total: Number(r.total) || 0 })}` + (r.error ? " " + window.t("app.tg_has_err") : "") : ic("check", { cls: "ic-ok" }) + " " + window.t("app.tg_sent"))
        : (ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(r.error || window.t("app.err_low")));
    } catch (e) { btn.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " " + window.t("app.err_net_low"); }
    setTimeout(() => { btn.textContent = old; btn.disabled = false; }, 2500);
  });
  document.getElementById("savePassword").addEventListener("click", async (e) => {
    const user = document.getElementById("setAuthUser").value.trim();
    const pass = document.getElementById("setAuthPass").value;
    // Owner 2026-11-09: the new password is typed twice, so one typo cannot lock the owner out.
    const pass2El = document.getElementById("setAuthPass2");
    const pass2 = pass2El ? pass2El.value : pass;
    const curEl = document.getElementById("setAuthCur");
    const btn = e.target; const old = btn.textContent;
    const bao = (ok, msg) => {
      btn.innerHTML = (ok ? ic("check", { cls: "ic-ok" }) : ic("triangle-alert", { cls: "ic-warn" })) + " " + escapeHtml(msg);
      btn.disabled = false;
      setTimeout(() => { btn.textContent = old; }, 3000);
    };
    // Hỏi trạng thái TƯƠI ngay lúc bấm. Trang Cài đặt của console nhúng khối này mà không gọi
    // openSettings(), nên tin vào _settingsCache là đi nhầm nhánh và bấm Lưu không ăn.
    let hasPw = false;
    try { hasPw = !(await (await fetch("/auth/status")).json()).needs_setup; }
    catch (err) { bao(false, window.t("app.auth_status_err")); return; }
    btn.disabled = true; btn.textContent = window.t("settings.saving");
    if (!hasPw) {
      // Lần đầu đặt mật khẩu → /auth/setup (cấp cookie luôn)
      if (!pass || pass.length < 8) { bao(false, window.t("app.pw_min8")); return; }
      if (pass !== pass2) { bao(false, window.t("app.pw_mismatch")); return; }
      const fd = new FormData(); fd.append("username", user || "admin"); fd.append("password", pass);
      try {
        const d = await (await fetch("/auth/setup", { method: "POST", body: fd })).json();
        bao(!!d.ok, d.ok ? window.t("app.pw_set_ok") : (d.error || window.t("app.err_low")));
        if (d.ok) { document.getElementById("setAuthPass").value = ""; if (pass2El) pass2El.value = ""; openSettings(); }
      } catch (err) { bao(false, window.t("app.err_net_low")); }
      return;
    }
    // Đã có tài khoản → ĐỔI qua /auth/password (đòi mật khẩu hiện tại). /auth/setup là đường
    // lần-đầu, gọi nó ở đây chỉ nhận về "Đã có tài khoản - hãy đăng nhập".
    const cur = curEl ? curEl.value : "";
    if (!cur) { bao(false, window.t("app.pw_need_cur")); return; }
    if (pass && pass.length < 8) { bao(false, window.t("app.pw_new_min8")); return; }
    if (pass !== pass2) { bao(false, window.t("app.pw_mismatch")); return; }
    if (!pass && !user) { bao(false, window.t("app.nothing_changed")); return; }
    const fd = new FormData();
    fd.append("current_password", cur); fd.append("username", user);
    if (pass) fd.append("password", pass);
    try {
      const d = await (await fetch("/auth/password", { method: "POST", body: fd })).json();
      bao(!!d.ok, d.ok ? (pass ? window.t("app.pw_changed") : window.t("app.user_changed")) : (d.error || window.t("app.err_low")));
      if (d.ok) {
        document.getElementById("setAuthPass").value = "";
        if (pass2El) pass2El.value = "";
        if (curEl) curEl.value = "";
        refreshAuthRow();
      }
    } catch (err) { bao(false, window.t("app.err_net_low")); }
  });
  document.getElementById("logoutBtn").addEventListener("click", async () => {
    await fetch("/auth/logout", { method: "POST" });
    // Every chat copy kept in this browser leaves with the session, in every open tab (chat-cache.js, "Leaving").
    try { if (window.JavisChatCache) await window.JavisChatCache.leave(); } catch (e) {}
    location.reload();
  });
  document.getElementById("disableAuthBtn").addEventListener("click", async (e) => {
    const curEl = document.getElementById("setAuthCur");
    const btn = e.target; const old = btn.textContent;
    const r = await disableLogin(curEl ? curEl.value : "");
    if (r.ok) { location.reload(); return; }
    if (!r.error) return;
    btn.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(r.error);
    setTimeout(() => { btn.textContent = old; }, 4000);
  });
}
// Lối thoát khi quên mật khẩu (trên màn đăng nhập)
if (document.getElementById("authForgot")) {
  document.getElementById("authForgot").addEventListener("click", () => {
    const r = document.getElementById("authResetInfo");
    r.style.display = r.style.display === "none" ? "block" : "none";
  });
}

// ---- OpenRouter: tải danh sách model động ----
let _orModelsLoaded = false;
async function loadOrModels(saved, force) {
  const sel = document.getElementById("setOrModelSel");
  const input = document.getElementById("setOrModel");
  if (!sel) return;
  if (!_orModelsLoaded || force) {
    sel.innerHTML = `<option value="__custom__">${window.t("app.or_custom_model")}</option><option disabled>${window.t("models.mp_loading_tag")}</option>`;
    try {
      const d = await (await fetch("/openrouter/models")).json();
      sel.innerHTML = `<option value="__custom__">${window.t("app.or_custom_model")}</option>`;
      (d.models || []).forEach(m => {
        const o = document.createElement("option");
        o.value = m.id; o.textContent = m.id;
        sel.appendChild(o);
      });
      _orModelsLoaded = (d.models || []).length > 0;
    } catch (e) {
      sel.innerHTML = `<option value="__custom__">${window.t("app.or_custom_model")}</option>`;
    }
  }
  // Chọn model đã lưu nếu có trong list, ngược lại dùng custom
  if (saved && [...sel.options].some(o => o.value === saved)) {
    sel.value = saved; input.style.display = "none";
  } else if (saved) {
    sel.value = "__custom__"; input.value = saved; input.style.display = "block";
  } else {
    sel.value = "__custom__"; input.style.display = "block";
  }
}

// ---- Bộ cài đặt lần đầu ----
function _fd(obj) { const f = new FormData(); Object.entries(obj).forEach(([k, v]) => f.append(k, v)); return f; }
async function saveSetupLocale(lang) {
  const tz = document.getElementById("wzTz").value;
  const data = JSON.stringify({ tz, ui_lang: lang });
  const reply = await (await fetch("/settings", { method: "POST", body: _fd({ section: "locale", data }) })).json();
  if (!reply.ok) throw new Error(reply.error || window.t("app.err_net"));
  await window.JavisI18n.setLang(lang);
}

if (document.getElementById("wzFinish")) {
  const pass2 = document.getElementById("wzPass2");
  if (pass2) pass2.required = true;
  document.getElementById("wzFinish").addEventListener("click", async () => {
    const btn = document.getElementById("wzFinish");
    const err = document.getElementById("wzErr");
    const password = document.getElementById("wzPass");
    const pass = password.value;
    const user = document.getElementById("wzUser").value.trim() || "admin";
    const token = document.getElementById("wzToken");
    const code = token.value.replace(/\s/g, "");
    err.textContent = "";
    const _soiOTrong = (input, message) => {
      err.textContent = message;
      input.focus();
    };
    if (token.required && !/^\d{9}$/.test(code)) return _soiOTrong(token, window.t("setup.bad_code"));
    if (Array.from(pass.trim()).length < 8) return _soiOTrong(password, window.t("setup.hint"));
    const pass2El = document.getElementById("wzPass2");
    document.getElementById("wzRepeat").hidden = false;
    if (pass2El && pass !== pass2El.value) {
      return _soiOTrong(pass ? pass2El : document.getElementById("wzPass"), window.t("app.pw_mismatch"));
    }
    btn.disabled = true;
    try {
      // Step 1 of the wizard (language, timezone, names) is stored with the account (setup.js profile()).
      const profile = window.JavisSetup && window.JavisSetup.profile ? JSON.stringify(window.JavisSetup.profile()) : "";
      const body = _fd({ username: user, password: pass, setup_token: code, onboarding: "1", profile });
      const d = await (await fetch("/auth/setup", { method: "POST", body })).json();
      if (!d.ok) return _soiOTrong(d.activation_required ? token : password, d.error || window.t("app.wz_pw_err"));
      password.value = pass2El.value = token.value = "";
      // Start the dashboard with its new cookie, including the socket and all authenticated stores.
      location.reload();
    } catch (e) { err.textContent = window.t("app.err_net"); }
    finally { btn.disabled = false; }
  });
}

// Wizard - timezone (0.443.0). Starts on the browser's own timezone, which is right for almost everyone installing on
// their own computer; on a VPS the server clock is usually UTC, which is exactly why this asks the browser and not the server.
(function () {
  const sel = document.getElementById("wzTz");
  if (!sel || !window.JavisTz) return;
  const now = document.getElementById("wzTzNow");
  function showNow() {
    if (now) now.textContent = sel.value ? window.t("tz.now_there").replace("{time}", JavisTz.nowIn(sel.value)) : "";
  }
  function fill() {
    const keep = sel.value || JavisTz.detect() || "Asia/Ho_Chi_Minh";
    sel.innerHTML = JavisTz.options(keep);
    sel.value = keep;
    showNow();
  }
  sel.addEventListener("change", showNow);
  // 2026-11-12: the list is built when the wizard opens, not on every start of the app. Building it asks the browser
  // for the clock of some 420 timezones (measured: about 100 ms on a desktop, several times that on a phone), and it
  // ran at each start and again when the dictionary arrived, for a wizard an installed Javis never shows again.
  const wz = document.getElementById("setupWizard");
  const shown = () => !!(wz && wz.classList.contains("open"));
  let filled = false;
  function fillIfShown() { if (shown()) { filled = true; fill(); } }
  fillIfShown();
  if (wz && typeof MutationObserver === "function") {
    new MutationObserver(() => { if (!filled) fillIfShown(); }).observe(wz, { attributes: true, attributeFilter: ["class"] });
  }
  window.addEventListener("javis:i18n", () => { if (filled) fill(); });
})();

// ============================================
// Boot
// ============================================
initAuthGate();
refreshUsage();
connect();
initStarfield();
setTimeout(ensureGraphIfHome, 4000);   // the graph itself starts from JavisCockpit.firstPage / veManChinh
pumpAudioLevel();
loadMemStats();
loadBrainStats();
checkVault();
// Mặc định: tải lại trang (hoặc mở thêm tab) thì VÀO LẠI ĐÚNG HỘI THOẠI ĐANG DỞ.
// 0.9.88 từng đổi thành luôn mở khung trống; dùng thật thì mỗi lần F5 lại mất mạch chuyện
// đang nói, phải vào Lịch sử bấm lại. Muốn khung trống thì bấm nút + (hội thoại mới).
// Khôi phục lấy từ localStorage nên hiện tức thì, giữ nguyên cả ảnh đính kèm lẫn chip chọn
// đáp án - thứ mà tải lại từ server (/sessions) không có. savedSessionId sống lại theo, nên
// lượt đang chạy nền của phiên này vẫn stream tiếp vào đúng khung sau khi tải lại.
restoreSession();
// File ghim sống qua F5 luôn - tải lại trang mà mất file đang làm việc thì đúng cái phiền
// mà khôi phục hội thoại ở trên sinh ra để tránh.
_pinRestore();
renderChips();

// ============================================
// "Mở như app" (cài PWA) - desktop lẫn Android, không chỉ mobile.
// Chrome/Edge bắn beforeinstallprompt khi manifest đủ điều kiện cài (icon PNG vuông có
// sizes - xem manifest.json). Giữ event lại rồi hiện nút trên thanh trạng thái; bấm nút
// mới bung hộp cài của trình duyệt. Safari/Firefox không có event → nút không hiện,
// iOS vẫn đi đường Share → Thêm vào màn hình chính như cũ.
// ============================================
(() => {
  const btn = document.getElementById("installAppBtn");
  if (!btn) return;
  let deferredPrompt = null;
  const daLaApp = () => {
    try {
      return window.matchMedia("(display-mode: standalone)").matches
        || window.navigator.standalone === true;   // iOS standalone cũ
    } catch (e) { return false; }
  };
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();   // chặn mini-infobar tự bung trên Android, để nút của mình chủ động
    deferredPrompt = e;
    if (!daLaApp()) btn.hidden = false;
  });
  btn.addEventListener("click", async () => {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    try { await deferredPrompt.userChoice; } catch (e) {}
    deferredPrompt = null;
    btn.hidden = true;   // từ chối thì trình duyệt sẽ bắn lại event ở phiên sau, nút tự hiện lại
  });
  window.addEventListener("appinstalled", () => { deferredPrompt = null; btn.hidden = true; });
  // Mở cho install-nudge.js dùng chung ĐÚNG một event beforeinstallprompt này. Trình duyệt
  // chỉ bắn nó MỘT lần mỗi phiên và chỉ dùng lại được một lần, nên hai nơi cùng bắt là một
  // nơi mất - phải đi qua cùng một chỗ giữ.
  window.JavisInstall = {
    daLaApp: daLaApp,
    coHopCai: () => !!deferredPrompt,
    moHopCai: async () => {
      if (!deferredPrompt) return false;
      deferredPrompt.prompt();
      let ket = null;
      try { ket = await deferredPrompt.userChoice; } catch (e) {}
      deferredPrompt = null;
      btn.hidden = true;
      return !!(ket && ket.outcome === "accepted");
    },
  };
})();
