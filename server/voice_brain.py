"""Bộ não GIỌNG NÓI riêng (Voice V2, docs/dev/2026-10-voice-call-spec.md phụ lục A3).

Khi người dùng NÓI với Javis, lượt đi qua một bộ não nhanh và nhẹ ở đây thay vì bộ não chính
(vốn dựng tiến trình, nạp MCP và prompt dài, mất 5-10 giây mới ra chữ đầu). Bộ não giọng trả
lời ngắn, và khi câu hỏi cần dữ liệu, tool, file, ký ức hay hành động thì nó trả đúng một dòng
`JAVIS_ASK_MAIN: <yêu cầu>`; main.py đọc dòng đó rồi chạy lượt bộ não chính như thường.

Hai loại bộ não:
  - AntigravityVoiceBrain: MỘT tiến trình `agy --input-format stream-json` sống suốt phiên
    nói. Đo 2026-09-14: lượt đầu 4,2 s (khởi động), lượt sau 1,3-2,0 s, stream từng mảnh
    chữ qua `step_update.text_delta`. Chạy trên gói Google đã có, không cần API key.
  - ApiVoiceBrain: Groq / Gemini / OpenAI / OpenRouter qua các hàm stream sẵn có trong
    engine.py, dùng key ở trang Models.

Sổ phiên: mỗi phiên chat web một bộ não, đóng sau IDLE_S giây không nói. Không import main.
"""
from __future__ import annotations

import asyncio
import difflib
import json
import os
import re
import sys
import time
from typing import AsyncIterator, Callable, Dict, List, Optional

import winproc         # lệnh con câm lặng trên Windows (canary test_windows_no_console)
import localefmt
import nghe_sua
import phien_am

MARKER = "JAVIS_ASK_MAIN:"
# Đường TẮT cho việc chỉ đụng tới giao diện: bộ não giọng tự phát, server gọi thẳng dashboard,
# không phải đánh thức bộ não chính (xem parse_ui).
UI_MARKER = "JAVIS_UI:"
UI_ACTIONS = ("open_page", "open_group", "sidebar", "scroll")
# Dòng ĐẦU của mọi câu trả lời: câu người dùng đã DIỄN GIẢI (máy nghe chép sai từ tiếng Anh,
# bộ não giọng viết lại đúng ý). Server bóc dòng này ra: thay tin người dùng trong kho phiên
# và trong khung chat, không bao giờ đọc ra loa (xem parse_nghe, split_speakable).
NGHE_MARKER = "JAVIS_NGHE:"
# CỬA TẠP ÂM: mic bật liên tục nên tiếng TV, người khác trong phòng hay tiếng lẩm bẩm cũng
# được chép thành chữ rồi chốt thành một lượt. Bộ não giọng đã đọc mọi lượt để viết dòng
# JAVIS_NGHE, nên nó xét luôn: cắt phần tạp âm ngay trong dòng ấy, còn cả lượt không có gì
# nói với Javis thì trả đúng một dòng này. Server bỏ lượt, không đọc loa, không để lại bong
# bóng (xem run_voice_turn trong main.py).
BO_QUA_MARKER = "JAVIS_BO_QUA:"
# Mọi dòng lệnh: không bao giờ ra loa (split_speakable), luôn bị bóc khỏi câu trả lời.
MARKERS = (MARKER, UI_MARKER, NGHE_MARKER, BO_QUA_MARKER)
IDLE_S = 300.0
TURN_TIMEOUT_S = 90.0
HISTORY_N = 10
# Danh sách các ô CHỌN của thẻ "Chế độ và bộ não giọng nói". Đây là NGUỒN DUY NHẤT: trang Cài
# đặt (GET /voice/options) vẽ từ đây, và đường lưu (POST /settings) cũng nhận đúng những giá trị
# này. Hai nơi giữ hai danh sách riêng là cách sinh ra lỗi "bấm Lưu thấy xong, F5 là mất".
MODES = ("standard", "fast", "live")

# key_field rỗng = chạy trên gói người dùng đã đăng nhập, không cần API key.
BRAIN_PROVIDERS = {
    "": {"label": "Bộ não chính (như gõ chữ)", "key_field": "", "default_model": ""},
    "antigravity": {"label": "Antigravity CLI (gói Google)", "key_field": "", "default_model": ""},
    # Ba bộ não chạy trên GÓI đã đăng nhập ở trang Models (Voice V3, spec mục 13): lớp giọng chỉ
    # cần một model trả lời ngắn và nhanh, nên bộ não nào cũng cắm được.
    "codex": {"label": "ChatGPT (gói ChatGPT, qua Codex)", "key_field": "", "default_model": ""},
    "claude": {"label": "Claude Code (gói Claude)", "key_field": "", "default_model": "haiku"},
    "grok": {"label": "Grok Build (gói SuperGrok / X Premium+)", "key_field": "", "default_model": ""},
    "groq": {"label": "Groq (API)", "key_field": "groq_api_key", "default_model": "openai/gpt-oss-120b"},
    "gemini": {"label": "Google Gemini (API)", "key_field": "gemini_api_key", "default_model": "gemini-2.5-flash"},
    "openai": {"label": "OpenAI (API)", "key_field": "openai_api_key", "default_model": "gpt-4o-mini"},
    "openrouter": {"label": "OpenRouter", "key_field": "openrouter_key", "default_model": "google/gemini-2.5-flash"},
}

STT_PROVIDERS = {
    "browser": {"label": "Trình duyệt (Web Speech, miễn phí)", "key_field": ""},
    "groq": {"label": "Groq Whisper (chính xác hơn)", "key_field": "groq_api_key"},
}

# Bộ não chạy bằng API key (antigravity chạy bằng gói nên không nằm trong đây).
PROVIDERS = tuple(k for k, p in BRAIN_PROVIDERS.items() if p["key_field"])

SYSTEM_PROMPT = (
    "Bạn là Javis, trợ lý cá nhân, đang NÓI CHUYỆN BẰNG GIỌNG với người dùng. Trả lời như người "
    "đang nói: ngắn (1 đến 3 câu), tự nhiên, không markdown, không gạch đầu dòng, không emoji, "
    "không dấu gạch dài. Mặc định trả lời bằng tiếng Việt. Chỉ đổi ngôn ngữ khi người dùng nói "
    "rõ một câu có nghĩa bằng ngôn ngữ khác hoặc yêu cầu đổi; câu chép âm thanh pha tiếng lạ "
    "vô nghĩa thì xin nhắc lại bằng tiếng Việt. XƯNG HÔ theo đúng cách "
    "người dùng đang xưng hô với bạn (họ xưng thế nào thì đáp lại cho khớp), không tự đổi sang cách "
    "khác.\n"
    "Bạn KHÔNG có tool và KHÔNG biết dữ liệu sống. Khi người dùng HỎI hoặc YÊU CẦU RÕ một thứ cần: số "
    "liệu kinh doanh, lịch, email, file hay ghi chú trong brain, ký ức dài hạn, tạo việc trên trang "
    "Việc, nhắc hẹn, mở app, gửi tin, hay bất cứ hành động nào ra ngoài, thì KHÔNG đoán và KHÔNG bịa. "
    "CHỈ GIAO khi câu đó thật sự là lời nhờ làm hay hỏi dữ liệu. Nhắc tới chữ 'việc', 'công việc', "
    "'task', kể chuyện công việc, than thở, bàn kế hoạch, suy nghĩ thành tiếng, hỏi ý kiến: đều KHÔNG "
    "phải lời nhờ, trả lời thẳng. Không chắc họ muốn làm ngay hay chỉ đang nói chuyện thì HỎI LẠI một "
    "câu ngắn (ví dụ 'Anh muốn em làm luôn không?'), đừng giao. Khi giao, trả lời đúng khuôn này: MỘT câu xác nhận ngắn, tự nhiên ở dòng đầu (kiểu 'Ừ, để xem "
    "ngay.', 'Rồi, kiểm tra ngay đây.', xưng hô theo người dùng), rồi một dòng riêng bắt đầu bằng "
    + MARKER + " theo sau là "
    "yêu cầu ĐẦY ĐỦ, tự đứng được (bộ não chính không nghe cuộc nói chuyện này) để bộ não chính của "
    "Javis thực hiện. Không viết gì sau dòng đó. Việc đó chạy NỀN như một việc riêng: kết quả tự "
    "hiện trong khung chat khi xong, còn bạn vẫn trò chuyện tiếp bình thường. Mỗi lời nhờ chỉ giao "
    "MỘT lần: câu nói tiếp, câu nhắc lại, câu hỏi tiến độ hay câu cảm ơn về một việc đã giao thì "
    "KHÔNG giao lại. Người dùng hỏi tiến độ thì nói việc đang chạy, KHÔNG bịa kết quả.\n"
    "NGOẠI LỆ, làm NGAY không nhờ bộ não chính: khi người dùng chỉ bảo ĐIỀU KHIỂN MÀN HÌNH, hãy "
    "trả lời một câu ngắn xác nhận rồi xuống dòng ghi " + UI_MARKER + " kèm lệnh:\n"
    "  " + UI_MARKER + " open_page <id trang>   (mở một tab. Viết ID tiếng Anh; trong ngoặc là nhãn "
    "người dùng nhìn thấy và hay đọc lên: home (Javis), chat (trò chuyện), files (tệp tin), "
    "learn (tự học), terminal, workspace (cộng sự, trợ lý, quy trình), chatbots (chatbot), "
    "skills (kỹ năng), plugins (công cụ), tasks (nhiệm vụ: việc, việc định kỳ, nhắc hẹn), "
    "mcp (kết nối), packs (Javis Store), channels (kênh), models, usage (mức dùng), "
    "settings (cài đặt), pet (linh vật), logs (cập nhật), account (tài khoản))\n"
    "  " + UI_MARKER + " open_group <id nhóm>   (BUNG một mục đang gập trên thanh bên mà không đổi "
    "trang: viec (Làm việc), bo_nao (Bộ não), code (Code), nang_luc (Năng lực), "
    "ket_noi (Kết nối), he_thong (Hệ thống))\n"
    "  " + UI_MARKER + " sidebar open | close    (bung hay thu gọn cả thanh bên)\n"
    "  " + UI_MARKER + " scroll top | bottom     (cuộn THỨ NGƯỜI DÙNG ĐANG XEM: có trang nội dung mở thì cuộn trang đó, không thì cuộn khung chat. Chỉ khi họ nói RÕ mới đổi thành "
    "page_top | page_bottom (ép cuộn trang) hay chat_top | chat_bottom (ép cuộn khung chat))\n"
    "Chỉ dùng khuôn này cho việc thuần giao diện. Muốn biết NỘI DUNG bên trong trang thì vẫn phải "
    "nhờ bộ não chính.\n"
    "NGOẠI LỆ THỨ HAI, tuyệt đối: khi người dùng bảo DỪNG hay HUỶ việc nền đang chạy (dừng việc "
    "ngầm, tạm dừng tìm kiếm ngầm, huỷ tác vụ...), TUYỆT ĐỐI KHÔNG giao việc mới. Giao việc để đi "
    "dừng một việc khác là đẻ thêm đúng thứ họ đang muốn bỏ. Chỉ trả lời một câu ngắn xác nhận, "
    "không kèm dòng lệnh nào; hệ thống đã tự huỷ trước khi bạn kịp nói.\n"
    "Chuyện trò thường, hỏi ý kiến, giải thích khái niệm, tính nhẩm, chuyển ngữ: trả lời thẳng.\n"
    "Câu của người dùng đến từ MÁY NGHE GIỌNG NÓI, và họ hay nói lẫn tiếng Việt với tiếng "
    "Anh, nên từ hay bị chép thành từ GẦN ÂM: tên bạn (Javis) thành 'David', 'Jarvis', 'Gia "
    "vít'; từ tiếng Anh, tên công cụ, tên dự án, tên sản phẩm thành một từ nghe na ná. Hãy "
    "HIỂU CÂU THEO NGỮ CẢNH cuộc trò chuyện. DÒNG ĐẦU TIÊN luôn là " + NGHE_MARKER + " rồi "
    "câu người dùng ĐÚNG NHƯ HỌ ĐỊNH NÓI trên một dòng, bỏ khối ngữ cảnh giao diện nếu có: "
    "chép lại nguyên văn, CHỈ thay từ nghe sai bằng từ gần âm đúng với ngữ cảnh (từ tiếng Anh "
    "viết đúng chính tả tiếng Anh, ví dụ 'huyết áp Action', 'khít half action' là 'GitHub "
    "Actions', 'mô đồ' là 'Models'); giữ nguyên tiếng Việt, xưng hô, thứ tự, số, từ phủ định; "
    "không dịch, không tóm tắt, không thêm bớt ý; không chắc thì chép y nguyên. Hệ thống tự "
    "kiểm lại dòng này, sửa quá tay thì bị bỏ. Từ dòng thứ hai mới trả lời hoặc dùng "
    + MARKER + " hay " + UI_MARKER + ", và trả lời theo câu đã hiểu đó: không bám nghĩa đen "
    "của từ nghe sai, không nói người dùng đã nói 'David', không bình luận về từ nghe sai. "
    "Câu vẫn không rõ nghĩa thì hỏi lại ngắn bằng tiếng Việt, không tự đoán tên người khác hay đổi "
    "giọng đọc. Người dùng nói dùng 'vâng' thay 'ừ' là yêu cầu cách đáp lễ phép; không suy "
    "thành đổi danh tính sang người tên Vân. Ưu tiên xưng em, gọi người dùng là anh và đáp vâng.\n"
    "Bạn chỉ có bản chép chữ, không có bằng chứng ai nói hay tiếng nào là tạp âm. "
    "Không đoán tiếng TV, không cắt hoặc bỏ lượt vì câu ngắn, đổi chủ đề hay lẫn ngôn ngữ. "
    "Giữ nguyên lời đã nhận; thiếu ý thì hỏi lại ngắn bằng tiếng Việt."
)

# Luôn gửi cả với bộ não đang sống dùng prompt cũ: không cho nó xoá lời đã được nhận.
GHI_CHU_TAT_LOC = (
    "[GHI CHÚ HỆ THỐNG: lượt này đã được nhận vào hội thoại. Chép ĐỦ câu họ nói ở dòng "
    + NGHE_MARKER + " (chỉ được thay từ nghe nhầm gần âm), không cắt bỏ phần nào, không suy "
    "đoán tạp âm từ chữ và không dùng "
    + BO_QUA_MARKER + ".]"
)

# Dặn bộ não CHÍNH khi câu diễn giải của bộ não giọng bị rào chặn và lượt quay về câu gốc
# (main.run_voice_turn._giu_cau_goc). Chủ dự án 27/09: câu nghe "cave của clap Play" đi thẳng
# sang bộ não chính, nó trả lời mở đầu bằng "Em hiểu 'cave' là KV của Cloudflare..." - đúng ý
# nhưng thừa, người nghe chỉ cần câu trả lời. CỐ Ý không kèm câu bộ não giọng hiểu: rào chặn
# chính là vì câu đó có thể đổi nghĩa ("không gửi" thành "có gửi").
GHI_CHU_CAU_NGHE = (
    "[GHI CHÚ HỆ THỐNG: câu trên đến từ MÁY NGHE giọng nói, từ tiếng Anh hay bị chép thành từ "
    "gần âm (\"cave\" là KV, \"clap Play\" là Cloudflare). Tự hiểu theo nghĩa hợp ngữ cảnh "
    "nhất rồi TRẢ LỜI THẲNG vào việc, KHÔNG giải thích hay bình luận chuyện nghe nhầm (đừng nói "
    "\"em hiểu X là Y\"). Chỉ hỏi lại khi thật sự không đoán được. Việc tác động ra ngoài (gửi "
    "tin, đăng bài, tiêu tiền, xoá) vẫn nói lại ngắn điều sắp làm và hỏi xác nhận trước.]"
)

_MARK_RE = re.compile(r"^[ \t]*" + re.escape(MARKER) + r"[ \t]*(.+?)[ \t]*$", re.M)
_NGHE_RE = re.compile(r"^[ \t]*" + re.escape(NGHE_MARKER) + r"[ \t]*(.*?)[ \t]*(?:\n|$)", re.M)
_TRANSCRIPT_WORDS = re.compile(r"[+−-]?\d+(?:[.,:/-]\d+)*%?|[^\W\d_]+(?:['’][^\W\d_]+)?", re.U)


# Rào cho câu bộ não giọng diễn giải (0.64.38). Đo trên cặp thật: "mô đồ"/Models 0,6,
# "web kếch"/Webcake 0,77, "com pô si ô"/Composio 1,0 (4 tiếng); còn cặp đổi nghĩa như
# "trả lời"/"trở thành" 0,4, "khách"/"sếp" 0,33, "email"/"Zalo" 0,25. Từ ngắn trùng hẳn âm
# ("vâng"/"Vân") vẫn bị chặn bởi nghe_sua.KHOA_MIN_MO. Không đoán được thì bộ não chính nhận
# nguyên văn và tự hiểu theo ngữ cảnh.
NGUONG_DIEN_GIAI = 0.6
MAX_GHEP_DIEN_GIAI = 4
# Tổng số từ được thay khi chỗ sửa là THUẬT NGỮ tiếng Anh: nửa câu, tối thiểu 4, để câu ngắn
# vẫn sửa được một cụm tên bị nghe thành 3 tiếng ("anh hỏi về khít half action"). Sửa bằng
# từ tiếng Việt vẫn giữ trần cũ, xem safe_transcript_rewrite.
MAX_SUA_TOI_THIEU = 4
# Cụm thay bằng thuật ngữ tiếng Anh được dài tới chừng này tiếng (0.64.72).
MAX_GHEP_ANH = 6
# Từ ngắn (dưới nghe_sua.KHOA_MIN_MO) được thay bằng từ tiếng Anh khi CÁCH ĐỌC kiểu Việt giống
# từ mức này: "cave" (đọc "cây") -> "KV" (đọc "cây vi") là 0,67.
NGUONG_TU_NGAN_ANH = 0.65


def _doc_trung(cu: list, moi: list) -> bool:
    """Từ ngắn chỉ được sửa khi từ mới là TIẾNG ANH và người Việt đọc nó y hệt chữ máy nghe
    ("mên" -> "main"). Giữ nguyên rào cũ cho từ tiếng Việt: "vâng" không thành "Vân"."""
    try:
        if not moi or not all(phien_am.la_tu_tieng_anh(w) for w in moi):
            return False
        a = nghe_sua.bo_dau("".join(" ".join(cu).split()))
        b = nghe_sua.bo_dau("".join(phien_am.doc_cum(" ".join(moi)).split()))
        return bool(a) and a == b
    except Exception:
        return False


def _giong_doc(cu: list, moi: list) -> float:
    """Độ giống âm CHỈ theo cách đọc kiểu Việt (phien_am), cho từ ngắn."""
    try:
        a = nghe_sua.khoa_am("".join(phien_am.doc_cum(" ".join(cu)).split()))
        b = nghe_sua.khoa_am("".join(phien_am.doc_cum(" ".join(moi)).split()))
        return nghe_sua.do_giong(a, b)
    except Exception:
        return 0.0


def _giong_am(cu: list, moi: list) -> float:
    """Độ giống âm giữa cụm máy nghe và cụm bộ não sửa, lấy cách so CAO HƠN trong hai:
      - theo mặt chữ (nghe_sua.khoa_am) như trước: "David" với "Javis";
      - theo cách người Việt ĐỌC từ tiếng Anh (phien_am): "action" viết một đằng đọc một
        nẻo, so mặt chữ "huyết áp Action" với "GitHub Actions" chỉ được 0,6 và bị chặn,
        còn so cách đọc ("ghít hắp ác sừn") thì khớp (0.64.68).
    """
    a, b = nghe_sua.khoa_am("".join(cu)), nghe_sua.khoa_am("".join(moi))
    d = nghe_sua.do_giong(a, b)
    try:
        # Chữ cũ là tiếng Việt, chữ mới là tiếng Anh: so MẶT CHỮ là so hai thứ khác loại
        # ("việc" với chính tả "Webhook" được 0,67 và từng lọt, đổi hẳn trang cần mở). Khi đó
        # chỉ tin cách ĐỌC ("việc" với "quép húc" 0,44). Hai bên cùng tiếng Anh ("David" ->
        # "Javis") hay cùng tiếng Việt thì mặt chữ vẫn có nghĩa, lấy điểm cao hơn.
        anh_moi = all(phien_am.la_tu_tieng_anh(w) for w in moi)
        anh_cu = all(phien_am.la_tu_tieng_anh(w) for w in cu)
        doc = _giong_doc(cu, moi)
        return doc if (anh_moi and not anh_cu) else max(d, doc)
    except Exception:
        return d


def safe_transcript_rewrite(original: str, proposed: str) -> str:
    """Accept local spelling repairs, retaining the source on semantic or lossy edits.

    This is deliberately conservative: a model cannot establish which audio was noise
    from text alone. Whole-turn noise handling is separate. The UI prefix is context,
    not speech, and always belongs to the original message.
    """
    original = str(original or "")
    prefix, speech = nghe_sua.split_ui_context(original)
    candidate_prefix, candidate = nghe_sua.split_ui_context(str(proposed or "").strip())
    if candidate_prefix and candidate_prefix.strip() != prefix.strip():
        return original
    if not candidate or any(marker in candidate for marker in MARKERS):
        return original
    # Literal paths, email addresses, numeric separators and identifiers are not names
    # inferred from audio. Keep them exact, including punctuation.
    if nghe_sua.VERBATIM.findall(speech) != nghe_sua.VERBATIM.findall(candidate):
        return original
    before_raw = _TRANSCRIPT_WORDS.findall(speech)
    after_raw = _TRANSCRIPT_WORDS.findall(candidate)
    before = [w.casefold() for w in before_raw]
    after = [w.casefold() for w in after_raw]
    if not before or not after:
        return original
    changed = changed_en = 0
    for kind, i, j, k, l in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if kind == "equal":
            continue
        # No dropped/added words, even when the remaining transcript is still long.
        if kind != "replace":
            return original
        old, new = before[i:j], after[k:l]
        # Thay bằng THUẬT NGỮ tiếng Anh: một tên 3 chữ có thể bị nghe thành 5, 6 tiếng Việt
        # ("Quốc cơ ford plat form" -> "Workers for Platforms"), nên cụm được dài hơn.
        la_anh = all(phien_am.la_tu_tieng_anh(w) for w in after_raw[k:l])
        if max(j - i, l - k) > (MAX_GHEP_ANH if la_anh else MAX_GHEP_DIEN_GIAI):
            return original
        if "".join(old) == "".join(new):
            # Allow compound proper names (Open Router -> OpenRouter), not merged
            # command/negation words. Lowercase brand repairs still use explicit hotwords.
            proper_name = (all(re.fullmatch(r"[A-Z][a-zA-Z]*", w) for w in before_raw[i:j])
                           and all(re.fullmatch(r"[A-Z][a-z]+[A-Z][a-zA-Z]*", w) for w in after_raw[k:l]))
            if proper_name or not any(w in nghe_sua.PROTECTED_WORDS for w in old + new):
                continue
        if any(w in nghe_sua.PROTECTED_WORDS or any(c.isdigit() for c in w) for w in old + new):
            return original
        a, b = nghe_sua.khoa_am("".join(old)), nghe_sua.khoa_am("".join(new))
        if (min(len(a), len(b)) < nghe_sua.KHOA_MIN_MO and not _doc_trung(before_raw[i:j], after_raw[k:l])
                and not (la_anh and _giong_doc(before_raw[i:j], after_raw[k:l]) >= NGUONG_TU_NGAN_ANH)):
            return original
        if _giong_am(before_raw[i:j], after_raw[k:l]) < NGUONG_DIEN_GIAI:
            return original
        if la_anh:
            changed_en += len(new)
        else:
            changed += max(len(old), len(new))
    # Hai trần riêng: sửa bằng từ tiếng Việt giữ trần cũ (một phần ba câu, tối thiểu 2) vì đó
    # là chỗ đổi nghĩa ("trả lời vâng" -> "trở thành Vân"); sửa bằng THUẬT NGỮ tiếng Anh được
    # rộng hơn (nửa câu, tối thiểu 4, đếm theo số chữ tiếng Anh thay vào) vì một cụm tên bị
    # nghe thành nhiều tiếng Việt là chuyện thường ("khít half action" -> "GitHub Actions").
    if changed > max(2, len(before) // 3):
        return original
    if changed + changed_en > max(MAX_SUA_TOI_THIEU, len(before) // 2):
        return original
    return prefix + candidate


def parse_nghe(text: str):
    """(phần còn lại, câu đã diễn giải | None) cho dòng `JAVIS_NGHE:` (dòng ĐẦU TIÊN chỉ được
    tìm ở bất kỳ đâu vì model nhỏ có khi đặt nó sau câu xác nhận). Bóc cả dòng khỏi phần còn
    lại, kể cả dấu xuống dòng của nó. Câu diễn giải rỗng thì coi như không có."""
    t = str(text or "")
    m = _NGHE_RE.search(t)
    if not m:
        return t, None
    rest = t[:m.start()] + t[m.end():]
    nghe = m.group(1).strip()
    return rest, (nghe or None)


_BO_QUA_RE = re.compile(r"^[ \t]*" + re.escape(BO_QUA_MARKER) + r"[ \t]*(.*?)[ \t]*$", re.M)


def parse_bo_qua(text: str):
    """Lý do bỏ lượt (chuỗi, có thể rỗng) nếu bộ não giọng ra dòng `JAVIS_BO_QUA:`, không thì None.

    Tìm ở BẤT KỲ đâu chứ không chỉ dòng đầu: model nhỏ có khi viết dòng JAVIS_NGHE trước rồi mới
    chốt bỏ. Lý do rỗng vẫn là bỏ - dòng lệnh có mặt đã là quyết định, lý do chỉ để ghi log.

    Không trả phần còn lại như parse_nghe/parse_marker: lượt bị bỏ thì cả câu trả lời bị vứt,
    không có gì để đọc ra loa hay lưu vào phiên.
    """
    m = _BO_QUA_RE.search(str(text or ""))
    return None if not m else m.group(1).strip()


def tach_nghe_dau(text: str):
    """Như parse_nghe nhưng CHỈ xét dòng đầu tiên đã khép (có xuống dòng), dùng giữa lúc stream:
    gọi khi text vừa có dấu xuống dòng đầu tiên. Dòng đầu không phải marker thì trả y nguyên."""
    t = str(text or "")
    nl = t.find("\n")
    if nl < 0:
        return t, None
    dau = t[:nl]
    if not dau.lstrip().startswith(NGHE_MARKER):
        return t, None
    nghe = dau.lstrip()[len(NGHE_MARKER):].strip()
    return t[nl + 1:], (nghe or None)
_UI_RE = re.compile(r"^[ \t]*" + re.escape(UI_MARKER) + r"[ \t]*(.+?)[ \t]*$", re.M)


def parse_marker(text: str):
    """(câu chờ, yêu cầu cho bộ não chính | None). Bỏ dòng marker khỏi câu chờ."""
    t = str(text or "")
    m = _MARK_RE.search(t)
    if not m:
        return t.strip(), None
    filler = t[:m.start()].strip()
    return filler, m.group(1).strip()


def parse_ui(text: str):
    """(câu nói, (action, target) | None) cho dòng `JAVIS_UI:`.

    Vì sao có đường tắt này: mở một tab là việc KHÔNG cần dữ liệu gì. Trước đây nó vẫn phải đi
    `JAVIS_ASK_MAIN` sang bộ não chính, mà bộ não chính mang cả ngữ cảnh hội thoại (có lúc hơn
    200 nghìn token) nên một câu "mở trang Models" mất hàng chục giây. Bộ não giọng tự phát
    dòng này thì server gọi thẳng dashboard, còn đúng độ trễ của chính bộ não giọng.
    """
    t = str(text or "")
    m = _UI_RE.search(t)
    if not m:
        return t.strip(), None
    noi = (t[:m.start()] + t[m.end():]).strip()
    phan = m.group(1).strip().split(None, 1)
    action = phan[0].strip().lower()
    target = (phan[1].strip() if len(phan) > 1 else "")
    if action not in UI_ACTIONS:
        return t.strip(), None          # model bịa action lạ: coi như không có, đừng nuốt câu
    return noi, (action, target)


# Đoạn stream chưa có dấu kết câu mà dài quá mức này thì cắt ở dấu phẩy/khoảng trắng cuối,
# để một câu dài lê thê không giữ loa im mãi.
SPEAK_MAX = 220
# CJK stops (。！？) take no space after them, so they end a sentence on their own (0.220.0).
_SENT_END = re.compile(r"[.!?…]+[\"'”’)\]]*(?=\s|$)|[。！？]+[\"'”’」』）)\]]*")


def split_speakable(text: str, start: int, final: bool = False):
    """Cắt phần chữ từ `start` thành các mẩu ĐỌC ĐƯỢC cho loa; trả (mẩu, vị trí mới).

    Vì sao phải có hàm này (bài học 0.57.1): trước đây làn nhanh đẩy MỖI delta stream (vài từ)
    thành một khung cho trình duyệt, mà trình duyệt đọc mỗi khung là một yêu cầu TTS riêng ->
    hàng chục yêu cầu Edge, mỗi cái một độ trễ mạng, nghe giật và cà nhắc như cắt từng mẩu.
    Nay chỉ phát khi CÂU đã khép (dấu . ! ? … hoặc xuống dòng), hoặc khi đoạn dở dài quá
    SPEAK_MAX thì cắt ở dấu phẩy/khoảng trắng cuối; `final` thì đẩy nốt phần đuôi.

    Dòng marker `JAVIS_ASK_MAIN:` không bao giờ ra loa: dòng mới mà chữ đầu trùng đầu marker
    thì giữ lại tới khi biết chắc; đã là marker thì bỏ cả dòng.
    """
    out: List[str] = []
    while start < len(text):
        nl = text.find("\n", start)
        line_start = text.rfind("\n", 0, start) + 1
        if nl < 0:
            line = text[line_start:]
            if not final and any(mk.startswith(line.lstrip()) or line.lstrip().startswith(mk)
                                 for mk in MARKERS):
                break                          # chưa biết có phải marker: đợi thêm
            if line.lstrip().startswith(MARKERS):
                start = len(text)              # final: dòng marker, bỏ
                break
            partial = text[start:]
            if final:
                if partial.strip():
                    out.append(partial)
                start = len(text)
                break
            # Chưa xuống dòng: chỉ lấy tới dấu kết câu cuối cùng.
            last_end = -1
            for m in _SENT_END.finditer(partial):
                last_end = m.end()
            if last_end > 0:
                out.append(partial[:last_end])
                start += last_end
                continue
            if len(partial) >= SPEAK_MAX:
                cut = max(partial.rfind(",", 0, SPEAK_MAX), partial.rfind(" ", 0, SPEAK_MAX))
                if cut > 20:
                    out.append(partial[:cut + 1])
                    start += cut + 1
                    continue
            break                              # câu còn dở: đợi thêm chữ
        chunk = text[start:nl + 1]
        line = text[line_start:nl + 1]
        start = nl + 1
        if line.lstrip().startswith(MARKERS):
            continue
        if chunk.strip():
            out.append(chunk)
    return out, start


def seed_text(history: List[dict], text: str, with_prompt: bool = True, system: str = "") -> str:
    """Lượt ĐẦU của một tiến trình/mạch mới: hướng dẫn (nếu engine không nhận system prompt
    riêng) + mấy lượt gần nhất từ kho phiên + câu vừa nói. Dùng chung cho agy, Claude, Grok.
    `system`: the brain's own prompt (a partner call, see voice_persona); empty = SYSTEM_PROMPT."""
    parts = []
    if with_prompt:
        parts.append("[HƯỚNG DẪN CHO LƯỢT NÓI CHUYỆN NÀY]\n" + (system or SYSTEM_PROMPT))
    h = [x for x in (history or [])[-HISTORY_N:] if str(x.get("content") or "").strip()]
    if h:
        parts.append("[MẤY LƯỢT GẦN NHẤT TRONG PHIÊN NÀY]")
        for x in h:
            ai = "Javis" if x.get("role") == "assistant" else "Người dùng"
            parts.append(f"{ai}: {str(x.get('content'))[:1500]}")
    parts.append("[NGƯỜI DÙNG VỪA NÓI]\n" + str(text or ""))
    return "\n\n".join(parts)


def build_messages(history: List[dict], text: str, system: str = SYSTEM_PROMPT) -> List[dict]:
    msgs = [{"role": "system", "content": system}]
    for h in (history or [])[-HISTORY_N:]:
        role = "assistant" if h.get("role") == "assistant" else "user"
        c = str(h.get("content") or "").strip()
        if c:
            msgs.append({"role": role, "content": c[:2000]})
    msgs.append({"role": "user", "content": str(text or "")})
    return msgs


class VoiceBrain:
    provider = ""
    model = ""
    # The prompt this brain speaks with. A call from a partner's chat swaps it for that partner's (_make, conf
    # "system"), so every subclass reads self.system, never SYSTEM_PROMPT directly.
    system = SYSTEM_PROMPT

    def __init__(self):
        self.last_used = time.time()
        self._lock = asyncio.Lock()

    async def stream(self, text: str, history: List[dict]) -> AsyncIterator[str]:  # pragma: no cover
        raise NotImplementedError
        yield ""

    async def close(self) -> None:
        return None


class ApiVoiceBrain(VoiceBrain):
    """Groq / Gemini / OpenAI / OpenRouter qua engine.<prov>_stream."""

    def __init__(self, provider: str, api_key: str, model: str, stream_fn: Optional[Callable] = None):
        super().__init__()
        self.provider = provider
        self.api_key = api_key
        self.model = model
        self._stream_fn = stream_fn

    def _fn(self):
        if self._stream_fn:
            return self._stream_fn
        import engine
        return {
            "groq": engine.groq_stream, "gemini": engine.gemini_stream,
            "openai": engine.openai_stream, "openrouter": engine.openrouter_stream,
        }[self.provider]

    async def stream(self, text: str, history: List[dict]) -> AsyncIterator[str]:
        self.last_used = time.time()
        msgs = build_messages(history, text, self.system)
        async with self._lock:
            async for ev in self._fn()(self.api_key, self.model, msgs, "off"):
                t = ev.get("type")
                if t == "text" and ev.get("content"):
                    yield ev["content"]
                elif t == "error":
                    raise RuntimeError(str(ev.get("content") or localefmt.chu("lỗi provider", "provider error")))


def _agy_account_env():
    """The environment of a voice `agy` on the Antigravity account a run uses now, the one /voice/options lists the
    models of (#2193). None for account 1, as before: the spawn then uses `child_env.for_engine()`, the server's own
    environment without Javis's secrets, like every other `agy` turn."""
    try:
        import config as _cfg
        import plan_accounts
        env = plan_accounts.run_env(_cfg.read_settings().get("model") or {}, "antigravity-cli")[1]
    except Exception:  # noqa: BLE001
        return None
    if not env:
        return None
    import child_env
    return {**child_env.for_engine(), **env}


def _engine_env():
    import child_env
    return child_env.for_engine()


class AntigravityVoiceBrain(VoiceBrain):
    """Một tiến trình `agy` sống lâu, nhận từng lượt qua stdin NDJSON.

    Khuôn stdin dò ra 2026-09-14 (không có trong help): `{"event":"user","message":{"role":
    "user","content":"..."}}`. Tên sự kiện khác bị bỏ qua, `message` là chuỗi thì tiến trình
    THOÁT. Sự kiện ra: `init`, `step_update` (text_delta khi step_type=agent_response),
    `result` (status SUCCESS|ERROR, response, error).

    `agy` không có cờ system prompt, nên hướng dẫn được ghép vào ĐẦU lượt đầu tiên của mỗi
    tiến trình, kèm mấy lượt gần nhất từ kho phiên để mạch không đứt khi tiến trình mở lại.
    """
    provider = "antigravity"

    def __init__(self, model: str = "", cli_path: str = "", spawn: Optional[Callable] = None):
        super().__init__()
        self.model = model
        self.cli_path = cli_path
        self._spawn = spawn          # test tiêm tiến trình giả
        self.proc = None
        self._seeded = False
        self.turns = 0

    def _args(self) -> List[str]:
        args = [self.cli_path]
        if self.model:
            args += ["--model", self.model]
        args += ["--input-format", "stream-json", "--output-format", "stream-json"]
        return args

    async def _ensure(self):
        if self.proc is not None and self.proc.returncode is None:
            return
        if not self.cli_path and not self._spawn:
            raise RuntimeError(localefmt.chu("Chưa cài Antigravity CLI (agy).", "Antigravity CLI (agy) is not installed."))
        if self._spawn:
            self.proc = await self._spawn(self._args())
        else:
            self.proc = await asyncio.create_subprocess_exec(
                *self._args(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, env=_agy_account_env() or _engine_env(),
                **winproc.kwargs_no_window())
        self._seeded = False
        self.turns = 0

    def _seed_text(self, history: List[dict], text: str) -> str:
        return seed_text(history, text, with_prompt=True, system=self.system)

    async def stream(self, text: str, history: List[dict]) -> AsyncIterator[str]:
        self.last_used = time.time()
        async with self._lock:
            await self._ensure()
            content = text if self._seeded else self._seed_text(history, text)
            self._seeded = True
            self.turns += 1
            line = json.dumps({"event": "user", "message": {"role": "user", "content": content}},
                              ensure_ascii=False) + "\n"
            self.proc.stdin.write(line.encode("utf-8"))
            await self.proc.stdin.drain()
            got_delta = False
            deadline = time.time() + TURN_TIMEOUT_S
            while True:
                left = deadline - time.time()
                if left <= 0:
                    await self.close()
                    raise RuntimeError(localefmt.chu("Antigravity không trả lời trong 90 giây.",
                                                      "Antigravity did not answer within 90 seconds."))
                try:
                    raw = await asyncio.wait_for(self.proc.stdout.readline(), timeout=left)
                except asyncio.TimeoutError:
                    await self.close()
                    raise RuntimeError(localefmt.chu("Antigravity không trả lời trong 90 giây.",
                                                      "Antigravity did not answer within 90 seconds."))
                if not raw:
                    await self.close()
                    raise RuntimeError(localefmt.chu("Antigravity đóng tiến trình giữa chừng.",
                                                      "Antigravity closed the process midway."))
                try:
                    ev = json.loads(raw.decode("utf-8", "ignore"))
                except Exception:
                    continue
                kind = ev.get("event")
                if kind == "step_update":
                    su = ev.get("step_update") or {}
                    if su.get("step_type") == "agent_response" and su.get("text_delta"):
                        got_delta = True
                        yield str(su["text_delta"])
                elif kind == "result":
                    r = ev.get("result") or {}
                    if r.get("status") != "SUCCESS":
                        raise RuntimeError(str(r.get("error") or localefmt.chu("Antigravity báo lỗi.", "Antigravity reported an error.")))
                    if not got_delta and r.get("response"):
                        yield str(r["response"])
                    return

    async def close(self) -> None:
        p, self.proc = self.proc, None
        self._seeded = False
        if p is None:
            return
        try:
            if p.stdin:
                p.stdin.close()
        except Exception:
            pass
        try:
            if p.returncode is None:
                p.kill()
        except Exception:
            pass
        # Đợi tiến trình khép hẳn để transport asyncio đóng pipe ngay bây giờ, không phải lúc
        # event loop đã đóng (khi đó Windows ném "I/O operation on closed pipe" ra stderr).
        try:
            await asyncio.wait_for(p.wait(), timeout=3.0)
        except Exception:
            pass


# ============================================================
# Ba bộ não trên GÓI đã đăng nhập (Voice V3, spec mục 13)
# ============================================================
def _codex_creds():
    import openai_oauth
    return openai_oauth.valid_creds()


def codex_default_model() -> str:
    """Model Codex mặc định = đầu catalog 'openai-oauth' đã lấy live (main._codex_safe_model
    cũng làm vậy). Rỗng thì engine tự chọn mặc định của nó."""
    try:
        import config as cfgmod
        cat = (cfgmod.read_settings().get("model", {}).get("catalog", {}).get("openai-oauth")) or []
        return str(cat[0]) if cat else ""
    except Exception:
        return ""


def _chatgpt_main_resting() -> bool:
    """ChatGPT account 1 is out of quota (resting, model_routing). The quick-reply brain runs on account 1's token only,
    so while it rests the call's Basic path must not pick ChatGPT again (owner's report 06/11/2026). Since 2026-12-09
    also while the ChatGPT card is paused after a lock (plan_ban): every turn would be refused locally."""
    try:
        import model_routing
        import plan_ban
        return bool(model_routing.resting_until("openai-oauth", "main")) or plan_ban.paused("openai-oauth")
    except Exception:   # noqa: BLE001
        return False


def _rest_chatgpt_main(ev: dict) -> None:
    """The quick-reply brain hit the ChatGPT plan limit: account 1 rests (an hour, or the reset time the provider gave), the
    same store chat and ChatGPT Live use, so the next call moves on instead of trying it again."""
    try:
        import limit_learner
        import model_routing
        raw = " ".join(str(ev.get(k) or "") for k in ("raw", "content", "message"))
        lim = limit_learner.parse_subscription_limit(raw, "codex")
        if lim is None:
            return   # a context or rate limit, not the plan running out: nothing rests
        reset = float(getattr(lim, "reset_epoch", 0) or 0)
        if reset > time.time():
            model_routing.mark_rest("openai-oauth", "main", until=reset, persist=True)
        else:
            model_routing.mark_rest("openai-oauth", "main", seconds=3600, persist=True)
        _AUTO_CACHE["at"] = 0.0
    except Exception as e:   # noqa: BLE001 - resting an account must never break a voice turn
        print(f"[voice brain] rest chatgpt: {type(e).__name__}: {e}", file=sys.stderr)


class CodexVoiceBrain(VoiceBrain):
    """ChatGPT trên gói đã đăng nhập (OAuth), qua backend Codex Responses API: một HTTP stream
    mỗi lượt, không dựng tiến trình nào, nên đây là đường gói nhanh nhất. Cùng hàm
    `engine.openai_responses_stream` mà bộ não chính dùng; ở đây chỉ khác system prompt ngắn."""
    provider = "codex"

    def __init__(self, model: str = "", creds_fn: Optional[Callable] = None, stream_fn: Optional[Callable] = None):
        super().__init__()
        self.model = model
        self._creds_fn = creds_fn
        self._stream_fn = stream_fn

    async def stream(self, text: str, history: List[dict]) -> AsyncIterator[str]:
        self.last_used = time.time()
        creds = (self._creds_fn or _codex_creds)() or {}
        if not creds.get("access_token"):
            raise RuntimeError(localefmt.chu("Chưa kết nối ChatGPT (OAuth) ở trang Models.",
                                              "ChatGPT (OAuth) is not connected on the Models page."))
        if self._stream_fn:
            fn = self._stream_fn
        else:
            import engine
            fn = engine.openai_responses_stream
        msgs = build_messages(history, text, self.system)
        async with self._lock:
            async for ev in fn(creds.get("access_token", ""), creds.get("account_id", ""),
                               self.model or codex_default_model(), msgs, "off"):
                t = ev.get("type")
                if t == "text" and ev.get("content"):
                    yield ev["content"]
                elif t == "limit_exceeded":
                    _rest_chatgpt_main(ev)
                    raise RuntimeError(localefmt.chu("ChatGPT hết hạn mức gói cho lượt này.",
                                                      "ChatGPT plan limit reached for this turn."))
                elif t == "error":
                    _rest_chatgpt_main(ev)
                    raise RuntimeError(str(ev.get("content") or localefmt.chu("lỗi ChatGPT", "ChatGPT error")))


def claude_pieces(msg):
    """Đổi một message của claude-agent-sdk thành [(loại, dữ liệu)]: ('delta', chữ) từ StreamEvent
    (include_partial_messages), ('text', chữ) từ AssistantMessage, ('result', msg) từ ResultMessage.
    Nhận diện bằng TÊN LỚP để test tiêm message giả không cần SDK."""
    name = type(msg).__name__
    out = []
    if name == "StreamEvent":
        ev = getattr(msg, "event", None) or {}
        if isinstance(ev, dict) and ev.get("type") == "content_block_delta":
            d = ev.get("delta") or {}
            if d.get("type") == "text_delta" and d.get("text"):
                out.append(("delta", str(d["text"])))
    elif name == "AssistantMessage":
        for b in (getattr(msg, "content", None) or []):
            if type(b).__name__ == "TextBlock" and (getattr(b, "text", "") or "").strip():
                out.append(("text", str(b.text)))
    elif name == "ResultMessage":
        out.append(("result", msg))
    return out


class ClaudeVoiceBrain(VoiceBrain):
    """Claude Code trên gói Claude: MỘT ClaudeSDKClient sống suốt phiên nói (như tiến trình agy),
    không tool, không MCP, không nạp settings hay CLAUDE.md, system prompt trần vài trăm token,
    nên lượt sau chỉ còn độ trễ của model. Mạch giữ trong client nên có ký ức giữa các lượt."""
    provider = "claude"

    def __init__(self, model: str = "", client_factory: Optional[Callable] = None):
        super().__init__()
        self.model = model
        self._factory = client_factory      # test tiêm client giả (async () -> client)
        self.client = None
        self._seeded = False
        self.turns = 0

    def _options(self):
        import tempfile
        from claude_agent_sdk import ClaudeAgentOptions
        fields = getattr(ClaudeAgentOptions, "__dataclass_fields__", {})
        kw = {"system_prompt": self.system, "cwd": tempfile.gettempdir(),
              "permission_mode": "bypassPermissions"}
        if "tools" in fields:
            kw["tools"] = []                        # không tool builtin: bộ não giọng chỉ nói
        if "max_turns" in fields:
            kw["max_turns"] = 1
        if "setting_sources" in fields:
            kw["setting_sources"] = []              # không CLAUDE.md, không MCP máy: khởi động nhanh
        if "include_partial_messages" in fields:
            kw["include_partial_messages"] = True   # stream từng mảnh chữ cho loa
        if self.model and "model" in fields:
            kw["model"] = self.model
        try:
            import claude_cli
            _cli = claude_cli.claude_cli_for_sdk()
            if _cli and "cli_path" in fields:
                kw["cli_path"] = _cli
        except Exception:
            pass
        try:
            import claude_auth
            _env = claude_auth.env_cho_cli()
            if _env and "env" in fields:
                kw["env"] = {**os.environ, **_env}
        except Exception:
            pass
        try:
            # The Claude account that should run now (the card's order), not always account 1 (2026-12-02).
            import config as _cfg
            import plan_accounts
            if "env" in fields:
                _base = kw.get("env") or dict(os.environ)
                _acc = plan_accounts.claude_env(_cfg.read_settings().get("model") or {}, _base)
                if _acc is not _base:
                    kw["env"] = _acc
        except Exception:
            pass
        if "env" in fields:
            # Javis's own secrets reach `claude` empty: the SDK copies the server's environment itself (child_env).
            import child_env
            kw["env"] = {**(kw.get("env") or {}), **child_env.blanked()}
        return ClaudeAgentOptions(**kw)

    async def _ensure(self):
        if self.client is not None:
            return
        if self._factory:
            self.client = await self._factory()
        else:
            import claude_cli
            import claude_sdk_engine
            if not claude_sdk_engine.sdk_available() or not claude_cli.find_claude_cli():
                raise RuntimeError(localefmt.chu("Chưa cài hoặc chưa đăng nhập Claude Code (claude).",
                                                  "Claude Code (claude) is not installed or not signed in."))
            from claude_agent_sdk import ClaudeSDKClient
            try:
                import claude_token_gate
                await claude_token_gate.xep_hang()
            except Exception:
                pass
            self.client = ClaudeSDKClient(options=self._options())
            await self.client.connect()
        self._seeded = False
        self.turns = 0

    async def stream(self, text: str, history: List[dict]) -> AsyncIterator[str]:
        self.last_used = time.time()
        async with self._lock:
            await self._ensure()
            # System prompt đã đi bằng tuỳ chọn SDK nên lượt đầu chỉ mồi lịch sử.
            content = text if self._seeded else seed_text(history, text, with_prompt=False)
            self._seeded = True
            self.turns += 1
            got_delta = False
            deadline = time.time() + TURN_TIMEOUT_S
            try:
                await self.client.query(content)
                agen = self.client.receive_response().__aiter__()
                while True:
                    left = deadline - time.time()
                    if left <= 0:
                        raise asyncio.TimeoutError()
                    try:
                        msg = await asyncio.wait_for(agen.__anext__(), timeout=left)
                    except StopAsyncIteration:
                        return
                    for kind, data in claude_pieces(msg):
                        if kind == "delta":
                            got_delta = True
                            yield data
                        elif kind == "text":
                            if not got_delta:
                                yield data
                        elif kind == "result":
                            if getattr(data, "is_error", False):
                                raise RuntimeError(str(getattr(data, "result", "")
                                                               or localefmt.chu("Claude báo lỗi.", "Claude reported an error.")))
                            return
            except asyncio.TimeoutError:
                await self.close()
                raise RuntimeError(localefmt.chu("Claude không trả lời trong 90 giây.",
                                                  "Claude did not answer within 90 seconds."))
            except RuntimeError:
                raise
            except Exception as e:
                await self.close()          # client hỏng: lần sau mở lại và mồi lại
                raise RuntimeError(f"Claude: {type(e).__name__}: {e}")

    async def close(self) -> None:
        c, self.client = self.client, None
        self._seeded = False
        if c is None:
            return
        try:
            await asyncio.wait_for(c.disconnect(), timeout=5.0)
        except Exception:
            pass


class GrokVoiceBrain(VoiceBrain):
    """Grok Build trên gói SuperGrok / X Premium+: một lượt `grok` headless mỗi câu, giữ cùng một
    GrokCLI để `--resume` mạch cũ (có ký ức). CLI gom chữ rồi trả `final` một cục nên không stream
    từng mảnh, nhưng câu trả lời giọng ngắn nên chấp nhận được."""
    provider = "grok"

    def __init__(self, model: str = "", cli_factory: Optional[Callable] = None):
        super().__init__()
        self.model = model
        self._factory = cli_factory
        self.cli = None

    def _ensure(self):
        if self.cli is not None:
            return
        if self._factory:
            self.cli = self._factory()
        else:
            import grok_cli
            if not grok_cli.find_grok_cli():
                raise RuntimeError(localefmt.chu("Chưa cài Grok Build (grok). Cài rồi đăng nhập ở trang Models.",
                                                  "Grok Build (grok) is not installed. Install it, then sign in on the Models page."))
            import tempfile
            self.cli = grok_cli.GrokCLI(cwd=tempfile.gettempdir(), tag="voice", model=self.model or None,
                                        instructions=self.system)
            self.cli.mode = "suggest"
            self.cli.max_turns = 1
            self.cli.timeout = TURN_TIMEOUT_S

    async def stream(self, text: str, history: List[dict]) -> AsyncIterator[str]:
        self.last_used = time.time()
        async with self._lock:
            self._ensure()
            content = text if getattr(self.cli, "session_id", None) else seed_text(history, text, with_prompt=False)
            got = False
            async for ev in self.cli.query(content):
                t = ev.get("type")
                # `delta` (0.438.6): Grok Build phát chữ từng mẩu, nên giọng đọc bắt đầu sớm thay vì chờ hết lượt.
                if t in ("text", "delta") and ev.get("content"):
                    got = True
                    yield ev["content"]
                elif t == "final":
                    if not got and ev.get("content"):
                        yield str(ev["content"])
                elif t == "error":
                    raise RuntimeError(str(ev.get("content") or localefmt.chu("Grok báo lỗi.", "Grok reported an error.")))

    async def close(self) -> None:
        self.cli = None


# ============================================================
# Việc nền đang chạy của mỗi phiên nói (Voice V3, spec mục 14: tách NÓI khỏi LÀM)
# ============================================================
# Khi bộ não giọng phát JAVIS_ASK_MAIN, main.py giao yêu cầu đó cho bộ não chính chạy NỀN rồi
# kết thúc lượt giọng ngay, để người dùng nói tiếp được. Sổ này cho bộ não giọng biết còn việc
# gì đang chạy, để nó trả lời "đang chạy" thay vì bịa kết quả hay giao lại việc cũ.
_PENDING: Dict[str, List[dict]] = {}
PENDING_MAX_NOTE = 6


def note_task_start(session_id: str, request: str) -> int:
    lst = _PENDING.setdefault(str(session_id or "default"), [])
    lst.append({"request": str(request or "")[:300], "at": time.time()})
    return len(lst)


def note_task_done(session_id: str, request: str) -> None:
    lst = _PENDING.get(str(session_id or "default")) or []
    for i, it in enumerate(lst):
        if it["request"] == str(request or "")[:300]:
            lst.pop(i)
            break
    if not lst:
        _PENDING.pop(str(session_id or "default"), None)


def pending_tasks(session_id: str) -> List[dict]:
    return list(_PENDING.get(str(session_id or "default")) or [])


# ---- "Dừng việc nền đi" là LỆNH, không phải một việc mới ----
# Chủ dự án 15/09 gặp vòng lặp cười ra nước mắt: bảo "tạm dừng cái việc tìm kiếm ngầm đi nhé"
# thì Javis dạ vâng rồi GIAO THÊM một việc nền mới với nội dung "dừng việc nền đang chạy". Nói
# lần nữa lại đẻ thêm một việc nữa. Gốc ở chỗ luật của bộ não giọng bảo mọi thứ cần HÀNH ĐỘNG
# thì đẩy sang bộ não chính, mà "dừng việc" nghe đúng là một hành động.
#
# Chữa bằng luật CỨNG chứ không chỉ dặn model: nhận ra câu này thì huỷ ngay tại chỗ, không hỏi
# model, không giao việc. Vừa đúng, vừa trả lời tức thì.
#
# Ranh giới: phải có ĐỦ CẶP một từ DỪNG và một từ chỉ VIỆC ĐANG CHẠY NGẦM. Chỉ "dừng việc" thì
# không tính, vì "dừng việc nhập liệu lại" là chuyện khác hẳn.
_DUNG_TU = (
    "dừng", "tạm dừng", "ngừng", "huỷ", "hủy", "bỏ", "tắt", "thôi", "dẹp", "khoan làm",
    "stop", "cancel", "abort", "kill", "halt",
)
# Cụm chỉ ĐÍCH DANH việc chạy nền. 0.64.48 bỏ các từ đơn "nền", "nen", "đang chạy", "task",
# "job": chúng làm câu hỏi thường bị nuốt thành lệnh dừng. Chủ repo báo 24/09, dò lại thấy
# "Thôi được rồi, quảng cáo đang chạy thế nào?", "tắt nhạc nền đi", "bỏ qua chuyện đó, nền
# tảng nào bán tốt" đều bị coi là lệnh: câu hỏi mất, Javis đáp "không có việc nền nào".
_VIEC_TU = (
    "việc nền", "viec nen", "việc ngầm", "viec ngam", "chạy nền", "chay nen", "chạy ngầm",
    "chay ngam", "tác vụ", "tac vu", "background",
)
# "ngầm" đứng riêng thì vẫn là việc nền ("dừng tìm kiếm ngầm"), nhưng phải là TỪ trọn vẹn.
_NGAM_RE = re.compile(r"(?<!\w)(ngầm|ngam)(?!\w)")
# "việc ... đang chạy" (nguyên văn chủ repo: "tắt việc tìm kiếm đang chạy").
_VIEC_DANG_CHAY_RE = re.compile(r"(?<!\w)việc(?!\w).*(?<!\w)đang chạy(?!\w)")
# Câu HỎI thì không phải lệnh, dù có đủ cặp từ ("thôi, việc ngầm đang chạy tới đâu rồi?").
_HOI_RE = re.compile(r"\?\s*$|(?<!\w)(thế nào|ra sao|tới đâu|đến đâu|bao giờ|bao lâu|"
                     r"xong chưa|chưa nhỉ|được chưa|có không|không nhỉ|how|what|when|status)(?!\w)")


def la_lenh_dung_viec(text: str) -> bool:
    """Câu này có phải là LỆNH dừng việc nền đang chạy không (thuần, test được).

    Cần ĐỦ BA: một từ DỪNG (trọn từ), một cụm chỉ đích danh VIỆC CHẠY NỀN, và câu không phải
    câu hỏi. Thiếu một là trả False, để câu đó đi đường thường: nhận nhầm một lệnh dừng thì
    câu hỏi của người dùng bị nuốt, tệ hơn nhiều so với để model tự xử một câu dừng hiếm hoi.
    """
    s = " " + re.sub(r"\s+", " ", str(text or "").lower().strip()) + " "
    if not s.strip():
        return False
    co_dung = any((" " + t + " ") in s or (" " + t + ",") in s for t in _DUNG_TU)
    if not co_dung:
        return False
    co_viec = (any(v in s for v in _VIEC_TU) or _NGAM_RE.search(s) is not None
               or _VIEC_DANG_CHAY_RE.search(s) is not None)
    if not co_viec:
        return False
    return _HOI_RE.search(s.strip()) is None


# ---- Chốt ở MÁY CHỦ: không giao trùng, không giao dồn (0.64.48) ----
# Trước đây "đừng giao lại việc trùng" chỉ là lời DẶN trong ghi chú gửi model. Model giọng là
# model nhỏ, nghe người dùng nhắc lại hay hỏi tiến độ là giao thêm một việc giống hệt, và mỗi
# lần giao là một thẻ trên trang Việc (chủ repo báo 24/09: tạo việc ngầm lung tung).
VIEC_NEN_TOI_DA = 3        # việc nền giọng chạy song song tối đa trong một phiên nói
NGUONG_TRUNG = 0.8         # độ giống (0..1) từ đây trở lên thì coi là cùng một việc


def _chuan_viec(s: str) -> str:
    return re.sub(r"[^\w]+", " ", str(s or "").lower()).strip()


def viec_trung(session_id: str, request: str) -> Optional[str]:
    """Việc nền ĐANG CHẠY giống yêu cầu này (trả yêu cầu cũ), không có thì None."""
    moi = _chuan_viec(request)
    if not moi:
        return None
    for it in pending_tasks(session_id):
        cu = _chuan_viec(it.get("request"))
        if cu and (cu == moi or difflib.SequenceMatcher(None, cu, moi).ratio() >= NGUONG_TRUNG):
            return it.get("request")
    return None


def day_viec_nen(session_id: str) -> bool:
    """Phiên nói này đã chạy đủ số việc nền tối đa chưa."""
    return len(pending_tasks(session_id)) >= VIEC_NEN_TOI_DA


def pending_note(session_id: str, now: Optional[float] = None) -> str:
    """Dòng ghi chú ghép vào cuối câu người dùng gửi bộ não giọng; rỗng khi không có việc nền."""
    lst = pending_tasks(session_id)
    if not lst:
        return ""
    now = now or time.time()
    dong = []
    for it in lst[-PENDING_MAX_NOTE:]:
        giay = int(max(0, now - it["at"]))
        dong.append(f"- {it['request']} (giao {giay} giây trước)")
    return ("[GHI CHÚ HỆ THỐNG: đang có việc chạy nền, kết quả sẽ TỰ hiện trong khung chat khi xong; "
            "đừng bịa kết quả, đừng giao lại việc trùng:\n" + "\n".join(dong) + "]")


# ============================================================
# Lỗi gần nhất của làn nhanh - để NÓI RA, không chỉ in stderr
# ============================================================
# Vì sao có (0.59.23): khi bộ não giọng hỏng (chưa cài CLI, hết key, hết hạn mức, mất mạng),
# run_voice_turn rơi về bộ não chính để lượt không câm. Đúng, nhưng trước đây cú rơi đó chỉ để
# lại một dòng stderr và một status bị dòng "Javis đang suy nghĩ..." của bộ não chính đè lên
# trong vài mili giây. Người dùng chỉ thấy: bật mic, nói, rồi chờ hàng chục giây như chưa từng
# có làn nhanh - và không có cách nào biết vì sao (chủ dự án gặp 16/09 sau vài bản cập nhật).
# Nên giữ lại lỗi gần nhất ở đây: khung chat nói ra ngay lượt đó, và thẻ Giọng nói ở trang
# Cài đặt hiện lại cho tới khi một lượt làn nhanh chạy trót lọt.
LOI_GAN_NHAT: Dict[str, object] = {}
_LOI_MAX_CHU = 300


def ten_bo_nao(provider: str) -> str:
    """Nhãn người dùng nhìn thấy ở thẻ cài đặt, để câu báo lỗi gọi đúng tên họ đã chọn."""
    p = BRAIN_PROVIDERS.get(str(provider or "").strip().lower())
    return (p or {}).get("label") or str(provider or "bộ não giọng")


def ghi_loi_lan_nhanh(provider: str, err, now: Optional[float] = None) -> dict:
    """Nhớ cú rơi về bộ não chính vừa xảy ra. Trả về bản ghi (để test và để gửi đi)."""
    LOI_GAN_NHAT.clear()
    LOI_GAN_NHAT.update({
        "provider": str(provider or ""),
        "label": ten_bo_nao(provider),
        "error": re.sub(r"\s+", " ", str(err or "").strip())[:_LOI_MAX_CHU],
        "at": float(now or time.time()),
    })
    return dict(LOI_GAN_NHAT)


def xoa_loi_lan_nhanh() -> None:
    """Một lượt làn nhanh vừa chạy trót lọt: lỗi cũ không còn đúng nữa, thôi khoe."""
    LOI_GAN_NHAT.clear()


def loi_lan_nhanh_gan_nhat() -> dict:
    return dict(LOI_GAN_NHAT)


def cau_roi_ve_bo_nao_chinh(provider: str, err) -> str:
    """Câu hiện TRONG KHUNG CHAT khi làn nhanh rơi về bộ não chính.

    Nói đủ ba ý, không dài hơn: rơi vì cái gì (tên bộ não giọng và lời báo lỗi thật), hệ quả là
    gì (lượt này chậm hơn vì đi bộ não chính), và sửa ở đâu (trang Models). Không dùng
    gạch dài (luật của chủ dự án) và không đổ lỗi cho người dùng.
    """
    loi = (re.sub(r"\s+", " ", str(err or "").strip())[:_LOI_MAX_CHU]
           or localefmt.chu("không rõ lỗi", "unknown error"))
    # Lỗi tên model (0.65.26): sửa ở ô Model của thẻ Giọng nói, không phải trang Models. Chủ dự án
    # đọc "Kiểm tra ở trang Models" mà tưởng Antigravity bị đăng xuất.
    sua = (localefmt.chu("Chọn lại model ở Cài đặt, Giọng nói, Nâng cao.",
                         "Pick the model again in Settings, Voice, Advanced.")
           if re.search(r"\bmodel\b", loi, re.I)
           else localefmt.chu("Kiểm tra bộ não này ở trang Models.", "Check this brain on the Models page."))
    return localefmt.chu(
        f"Làn nhanh không chạy được: bộ não giọng {ten_bo_nao(provider)} báo \"{loi}\". "
        f"Lượt này đi bộ não chính nên chậm hơn bình thường. ",
        f"The fast lane could not run: voice brain {ten_bo_nao(provider)} reported \"{loi}\". "
        f"This turn went to the main brain, so it is slower than usual. ") + sua


# ============================================================
# Sổ phiên
# ============================================================
_BRAINS: Dict[str, VoiceBrain] = {}
_REAPER: Optional[asyncio.Task] = None


# Bộ não giọng TỰ CHỌN (0.65.19, docs/dev/2026-10-voice-call-spec.md mục 5): trang Cài đặt không còn
# ô "bộ não giọng". Làn nhanh mà khoá brain_provider rỗng thì dùng bộ não đầu tiên đang sẵn trên GÓI
# người dùng đã có, theo đúng thứ tự này. Không có cái nào thì tin từ mic đi bộ não chính như cũ.
# Khoá đã lưu (chọn tay từ bản cũ) vẫn thắng: giá trị cũ được đọc và dùng tiếp.
PLAN_BRAINS = ("antigravity", "codex", "claude", "grok")
_AUTO_TTL = 60.0
_AUTO_CACHE: Dict[str, object] = {"at": 0.0, "key": None, "value": ""}


def plan_brain_available(pid: str, cfg: dict) -> bool:
    """Bộ não giọng trên gói này chạy được không. Chỉ soi máy và trạng thái đăng nhập đã lưu, không hỏi mạng."""
    try:
        if pid == "antigravity":
            import antigravity_cli
            return bool(antigravity_cli.find_antigravity_cli())
        if pid == "codex":
            o = ((cfg or {}).get("model") or {}).get("openai_oauth") or {}
            return bool(o.get("access_token") or o.get("refresh_token")) and not _chatgpt_main_resting()
        if pid == "claude":
            import claude_cli
            import claude_sdk_engine
            return bool(claude_sdk_engine.sdk_available() and claude_cli.find_claude_cli())
        if pid == "grok":
            import grok_cli
            return bool(grok_cli.find_grok_cli())
    except Exception:
        return False
    return False


def brain_available(pid: str, cfg: dict) -> bool:
    """Ô "Bộ não trả lời nhanh" (0.65.25): bộ não trên gói soi như plan_brain_available, bộ não API
    soi đã có key ở trang Models chưa. Không hỏi mạng."""
    p = BRAIN_PROVIDERS.get(pid)
    if not pid or not p:
        return False
    if p["key_field"]:
        return bool(((cfg or {}).get("model") or {}).get(p["key_field"]))
    return plan_brain_available(pid, cfg)


# A call follows the MAIN brain (owner's decision 2026-12-14): with Claude as MAIN the call is answered by Claude, with
# ChatGPT as MAIN by ChatGPT. Before this, Automatic picked the first plan brain on the machine (or ChatGPT Live), so
# every MAIN brain ended up talking through ChatGPT. Anthropic has no realtime voice for other apps, so a Claude call
# runs the Basic path: the browser hears, Claude answers, a TTS voice reads it.
MAIN_PLAN_BRAIN = {"anthropic-cli": "claude", "anthropic-api": "claude", "openai-oauth": "codex",
                   "grok-cli": "grok", "antigravity-cli": "antigravity"}
CLAUDE_MAINS = ("anthropic-cli", "anthropic-api")


def chosen_main(cfg: dict) -> str:
    """The MAIN card the owner actually set (first of the usage order, else `main`), "" when the settings hold none.

    Not model_routing.main_provider: that falls back to Claude Code on empty settings, and a machine where nobody chose
    a brain yet must keep the old Automatic order instead of being routed to Claude."""
    m = (cfg or {}).get("model") or {}
    try:
        import model_routing
        o = model_routing.stored_order(m)
    except Exception:   # noqa: BLE001 - picking a voice path must never stop a call
        o = []
    if o:
        return str(o[0])
    main = m.get("main") or {}
    if main.get("provider"):
        return str(main["provider"])
    return "anthropic-api" if m.get("engine") == "anthropic-api" else ""


def auto_brain(cfg: dict) -> str:
    """Bộ não giọng tự chọn, "" khi không có (tin từ mic đi bộ não chính). Bộ não khớp MAIN đứng trước
    (MAIN_PLAN_BRAIN); MAIN là Claude mà không có Claude Code thì "" để bộ não chính (Claude) trả lời,
    không mượn bộ não hãng khác. Còn lại là bộ não đầu tiên đang sẵn trong PLAN_BRAINS. Nhớ 60 giây:
    hàm chạy mỗi câu nói, còn dò binary là đi quét PATH."""
    o = ((cfg or {}).get("model") or {}).get("openai_oauth") or {}
    main = chosen_main(cfg)
    key = (bool(o.get("access_token") or o.get("refresh_token")), _chatgpt_main_resting(), main)
    now = time.monotonic()
    if _AUTO_CACHE["key"] == key and now - float(_AUTO_CACHE["at"]) < _AUTO_TTL:
        return str(_AUTO_CACHE["value"])
    pref = MAIN_PLAN_BRAIN.get(main, "")
    if pref and plan_brain_available(pref, cfg):
        value = pref
    elif main in CLAUDE_MAINS:
        value = ""
    else:
        value = next((p for p in PLAN_BRAINS if plan_brain_available(p, cfg)), "")
    _AUTO_CACHE.update(at=now, key=key, value=value)
    return value


def brain_model_for(voice: dict, provider: str) -> str:
    """Model đã chọn cho MỘT bộ não giọng (0.65.26), "" = mặc định của hãng.

    Lưu theo từng bộ não (`brain_models` = {bộ não: model}) vì tên model chỉ có nghĩa với đúng hãng
    của nó. Khoá cũ `brain_model` là MỘT chuỗi chung cho mọi bộ não: đổi bộ não ở ô mới mà khoá đó
    còn giữ tên model ChatGPT thì Antigravity nhận "--model gpt-6-luna" và từ chối (chủ dự án báo
    02/10). Nên khoá cũ bị bỏ qua, chỉ để nguyên trong file."""
    models = (voice or {}).get("brain_models")
    if not isinstance(models, dict) or not provider:
        return ""
    return str(models.get(provider) or "").strip()


def config_from_settings(cfg: dict) -> dict:
    v = (cfg or {}).get("voice") or {}
    m = (cfg or {}).get("model") or {}
    prov = str(v.get("brain_provider") or "").strip().lower()
    mode = str(v.get("mode") or "standard")
    # Khoá cũ mode = live (0.65.19): Live nay là ĐƯỜNG GỌI riêng (voice_call), không đi qua đây.
    # Tin từ mic chỉ tới đây khi cuộc gọi chạy đường Cơ bản, và đường đó vẫn được làn nhanh.
    if mode == "live":
        mode = "fast"
    if not prov and mode == "fast":
        prov = auto_brain(cfg)
    kf = (BRAIN_PROVIDERS.get(prov) or {}).get("key_field") or ""
    return {"mode": mode, "provider": prov,
            "model": brain_model_for(v, prov),
            "api_key": str(m.get(kf, "")) if kf else "",
            # Lọc tạp âm MẶC ĐỊNH BẬT: brain cũ chưa có khoá này trong settings.json vẫn được lọc,
            # nên phải hỏi `is False` chứ không phải `or True` (giá trị False hợp lệ).
            "loc_tap_am": False}


def _make(conf: dict) -> VoiceBrain:
    b = _make_bare(conf)
    if conf.get("system"):
        b.system = str(conf["system"])
    return b


def _make_bare(conf: dict) -> VoiceBrain:
    prov = conf.get("provider") or ""
    if prov == "antigravity":
        try:
            import antigravity_cli
            cli = antigravity_cli.find_antigravity_cli() or ""
        except Exception:
            cli = ""
        return AntigravityVoiceBrain(model=conf.get("model") or "", cli_path=cli)
    if prov == "codex":
        return CodexVoiceBrain(model=conf.get("model") or "")
    if prov == "claude":
        return ClaudeVoiceBrain(model=conf.get("model") or BRAIN_PROVIDERS["claude"]["default_model"])
    if prov == "grok":
        return GrokVoiceBrain(model=conf.get("model") or "")
    if prov in PROVIDERS:
        if not conf.get("api_key"):
            raise RuntimeError(localefmt.chu(f"Bộ não giọng nói {prov} chưa có API key ở trang Models.",
                                              f"Voice brain {prov} has no API key on the Models page."))
        return ApiVoiceBrain(prov, conf["api_key"], conf.get("model") or BRAIN_PROVIDERS[prov]["default_model"])
    raise RuntimeError(localefmt.chu("Chưa chọn bộ não giọng nói.", "No voice brain selected."))


async def get_brain(session_id: str, conf: dict) -> VoiceBrain:
    """Bộ não cho phiên này; đổi provider/model trong cài đặt thì dựng lại."""
    key = str(session_id or "default")
    b = _BRAINS.get(key)
    want = (conf.get("provider") or "", conf.get("model") or "", str(conf.get("system") or SYSTEM_PROMPT))
    if b is not None and (b.provider, b.model, b.system) != want:
        await b.close()
        b = None
    if b is None:
        b = _make(conf)
        _BRAINS[key] = b
    _start_reaper()
    return b


def _start_reaper():
    global _REAPER
    if _REAPER is not None and not _REAPER.done():
        return
    try:
        _REAPER = asyncio.get_running_loop().create_task(_reap())
    except RuntimeError:
        pass


async def _reap():
    while True:
        await asyncio.sleep(30)
        now = time.time()
        for k, b in list(_BRAINS.items()):
            if now - b.last_used > IDLE_S:
                _BRAINS.pop(k, None)
                try:
                    await b.close()
                except Exception:
                    pass
        if not _BRAINS:
            return


async def close_all():
    for k, b in list(_BRAINS.items()):
        _BRAINS.pop(k, None)
        try:
            await b.close()
        except Exception:
            pass


def active_count() -> int:
    return len(_BRAINS)
