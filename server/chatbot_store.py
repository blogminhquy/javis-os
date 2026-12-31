"""Kho Bot chuyên trách - chatbot chuyên một lĩnh vực, trả lời KHÁCH qua Telegram.

Vì sao có kho RIÊNG chứ không nhét vào file Agent (bản thiết kế đầu định làm vậy, và sai):

  - Agent nằm TRONG một brain (`<brain>/agents/<slug>.md`), còn bot lại đọc **brain
    riêng của nó**. Khai báo bot đặt ở brain chính sẽ mô tả một thứ sống ở brain khác.
  - Token là BÍ MẬT, không được nằm trong file .md mà chủ mở ra sửa trong Obsidian.
  - Bot có VÒNG ĐỜI (đang chạy / đã tắt / lỗi). Vòng đời không thuộc về một file tài liệu.

Nguyên tắc "đừng nhân bản khái niệm" vẫn giữ: bot chỉ **trỏ tới** một Agent bằng cặp
(brain, slug), không chép lại vai trò/prompt/skill. Sửa Agent ở trang Agents là bot đổi theo.

Hình dạng đi theo đúng khuôn `mcp_store`: bản ghi ở JSON, token qua `secrets_store`.

Xem docs/dev/2026-08-bot-chuyen-trach-spec.md.
"""
from __future__ import annotations

import json
import json_store
import kept
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

import brain_ident       # one brain, many spellings (#716)
import channel_accounts   # tài khoản kênh dạng token (0.61.0): bot chỉ TRỎ tới, không giữ token
import channels          # sổ đăng ký kênh: nơi duy nhất biết kênh nào gắn được bot
import lang_registry   # sổ đăng ký ngôn ngữ: hợp lệ hoá trường ngon_ngu của bot

from config import STATE_DIR
import localefmt
import made_by

STORE_PATH = STATE_DIR / "chatbots.json"

_lock = threading.RLock()       # held around a check and its write by brain_admin.change_bot, so it must re-enter

# Bot trả lời KHÁCH LẠ nên mọi thứ nhận từ giao diện đều phải kẹp. Trần rộng rãi nhưng hữu hạn.
NAME_MAX = 60
_ICON_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")     # tên icon Lucide, như projects.icon
# Slug Agent = TÊN FILE `<brain>/agents/<slug>.md`, và tên file đó do người dùng đặt.
# `main._slugify` giữ nguyên chữ có dấu (nó lọc theo `\w` Unicode), nên Agent tên "Tư vấn sản
# phẩm" ra slug "tư-vấn-sản-phẩm" - một slug HOÀN TOÀN hợp lệ, đang nằm sẵn trong ô chọn ở trang
# Chatbot. Khuôn cũ `^[a-z0-9][a-z0-9-]{0,63}$` chỉ nhận ASCII nên nó đá bay đúng những Agent
# đặt tên tiếng Việt, mà lại đá bằng câu "Thiếu Agent" - chủ đang nhìn thấy Agent mình vừa chọn
# trong ô, và không có cách nào đoán ra chuyện dấu tiếng Việt.
#
# Nên ở đây KHÔNG canh hình dạng nữa, chỉ canh đúng thứ thật sự nguy hiểm: slug đi thẳng vào
# đường dẫn file, nên phải chặn tách đường dẫn và '..' (cùng lối với `skill_router._slug_ok`).
SLUG_MAX = 64
_SLUG_CAM = re.compile(r"[/\\\x00-\x1f\x7f]")           # tách đường dẫn + ký tự điều khiển
# id nhóm Telegram là số ÂM; id cuộc chat Zalo là chuỗi HEX (vd "6ede9afa66b88fe6d6a9"). Một
# khuôn cho cả hai, vì bản ghi bot chỉ có một trường `groups` và kênh nào cũng đổ vào đó.
# Từ 0.71.0 thêm id kênh/người Slack (C0ABC123, G..., D..., U...: chữ HOA và số). Số WhatsApp
# là chữ số nên đã khớp nhánh đầu.
# Zalo Bot group ids carry a "zgr-" prefix (e.g. "zgr-72749471121efb40a20f", #875, 0.379.0).
# Without it here "Allow this group" returned OK while the id was silently dropped.
# A WeChat follower is an OpenID: "o" then 27 letters, digits, "-" or "_" (e.g. "o6_bmjrPTlm6_2sgVt7hMZOPfL2M").
# A Pancake chat (Store pack javis.pancake-chat, #2256) is "<page id>_<customer id>": a Facebook page is digits
# ("1234567890_24987361234567890"); other networks put a prefix from Pancake's page id table before the page
# ("ttm_<page>_<base64 with + / =>" for TikTok). Only those prefixes pass, so a pasted name like "shop_ha_noi" does not,
# and ".." never does, so an id can never climb out of a folder if one is ever used in a path.
_PANCAKE_PREFIX = "waba|igo|tlb|ttm|tts|spo|lzd|pzl|web|ggl|th|wa|zl|tl|ln|yt|tt|tk|ml|ab|bk|em"
_CHAT_ID_RE = re.compile(r"^(-?\d{1,20}|(?:zgr-)?[0-9a-fA-F]{8,40}|[CGDUW][A-Z0-9]{6,20}|o[0-9A-Za-z_-]{20,40}"
                         r"|\d{5,25}_\d{5,25}"
                         r"|(?!.*\.\.)(?:" + _PANCAKE_PREFIX + r")_[0-9A-Za-z.-][0-9A-Za-z_.-]{0,79}_[0-9A-Za-z+/=_.-]{6,110})$")

# Kênh nhắn tin của bot. Trường này có từ 0.20.0 nhưng ghim cứng "telegram"; 0.26.5 cho nó
# thành lựa chọn thật; 0.61.0 đọc từ SỔ ĐĂNG KÝ KÊNH (`channels`) thay vì chép ở đây: kênh nào
# có lớp vận chuyển (kind "bot") thì gắn được bot. Thêm kênh = thêm một module ở server/channels.
#
# Ba tên dưới giữ nguyên cho chỗ gọi cũ (main.py, test). Chúng là ẢNH của sổ lúc nạp module, nên không dùng để KIỂM một
# kênh: a Store pack can add a channel while Javis runs (#1633), so `_clean_kenh` asks the live registry.
KENH = channels.bot_ids()
# Mặc định vẫn là Telegram: bản ghi bot trước 0.26.5 không có trường `channel` và đều là bot
# Telegram, nên rơi về Telegram là đọc đúng dữ liệu cũ, không phải ưu ái kênh nào.
KENH_DEFAULT = "telegram" if "telegram" in KENH else (KENH[0] if KENH else "telegram")
KENH_NHAN = {k: channels.nhan(k) for k in KENH}
KENH_NGUON_TOKEN = {k: (channels.spec(k).lay_token if channels.spec(k) else "") for k in KENH}

# mention = chỉ khi được gọi tên/reply; always = mọi tin trong nhóm đã cho phép; auto = "Tự đánh
# giá" (0.64.82): tag/reply vẫn trả lời, còn tin khác thì bot tự xem có phải câu hỏi tài liệu của
# nó trả lời được không, xem `chatbot_tu_dong`.
REPLY_WHEN = ("mention", "always", "auto")

# "Bot trả lời AI" (0.64.85), khác `reply_when` (khi nào lên tiếng TRONG nhóm):
#   "all"  - mọi cuộc chat trên kênh: chat riêng ai cũng được, mọi nhóm bot có mặt (không cần khai).
#   "nhom" - chat riêng ai cũng được, nhóm chỉ những nhóm trong `groups`. MẶC ĐỊNH, và chính là hành
#            vi từ trước tới nay, nên bản ghi cũ không có khoá này đọc ra là "nhom" và không đổi gì.
#   "chon" - chỉ người trong `people` và nhóm trong `groups`; mọi cuộc chat khác bot im.
# Sai về phía IM LẶNG: khoá có mà giá trị hỏng đọc là "chon" (hẹp nhất). Sai về phía mở thì bot nói
# với người lạ dưới tên người thật (nick Zalo cá nhân), còn sai về phía im thì chủ thấy bot im và sửa.
AUDIENCE = ("all", "nhom", "chon")
AUDIENCE_DEFAULT = "nhom"
AUDIENCE_HEP_NHAT = "chon"

# Bot lấy câu trả lời từ đâu khi tài liệu không phủ được câu hỏi.
#
#   "agent"     - chuyên môn của Agent là nguồn chính, tài liệu là phần bổ sung. Đúng cho bot
#                 tư vấn, coach, đào tạo, giải đáp nghiệp vụ: cái nó giỏi nằm trong hướng dẫn
#                 vai chứ không nằm ở file nào.
#   "tai_lieu"  - CHỈ tài liệu, không có thì im. Đúng cho bot đọc giá và chính sách, nơi một
#                 câu sai là thiệt hại thật.
#
# Mặc định "agent" vì đó là hành vi người dùng MONG ĐỢI sau khi chọn một Agent: bot phải nói
# giống Agent đó. Bản 0.20.0 ép cứng chế độ kia cho mọi bot, và một Agent coach viết rất kỹ
# vẫn trả lời "em chưa có thông tin" cho đúng câu thuộc chuyên môn của nó.
NGUON = ("agent", "tai_lieu")
NGUON_DEFAULT = "agent"

# Mức quyền của MỘT LƯỢT bot. Cố ý dùng ĐÚNG bộ tên của loop và của hub
# (`mcp_catalog._MODE_CAP`): chữ chọn trên giao diện đi thẳng xuống header `X-Javis-Mode` mà
# không qua bảng dịch nào. Bảng dịch là chỗ dễ sai nhất, và sai ở đây nghĩa là cấp nhầm quyền
# cho một con bot đang nói chuyện với NGƯỜI LẠ.
#
#   "suggest" - chỉ đọc. Không có tool nào cả (xem `main._bot_tra_loi`). MẶC ĐỊNH.
#   "read_docs" - đọc tài liệu (0.80.0). Vẫn không ghi, không gọi nguồn dữ liệu nào, nhưng bot có
#               ba tool chỉ-đọc để TỰ tìm và mở tài liệu trong brain của nó (`chatbot_doc_tools`),
#               thay vì chỉ trông vào vài đoạn Javis khớp chữ sẵn. Riêng mức này không có tên bên
#               hub cũ: hub nhận đúng chữ này và trả ba tool đó, không gì khác. Không lấy đi thứ gì
#               mà phần tra sẵn chưa lấy, nên KHÔNG đòi xác nhận rủi ro.
#   "auto"    - đọc + GHI file trong brain của chính bot, gọi được MCP đã đấu ở mức đọc/ghi.
#               Hub chặn nhóm THAO TÁC RA NGOÀI (`mcp_catalog` xếp loại 'danger').
#   "full"    - toàn quyền, GIỐNG HỆT kênh admin từ 0.85.3 (chủ chốt 2026-10-07): chạy đúng đường
#               engine của chủ (`main._tg_answer_engine`) với công cụ gốc của engine, MCP hub, kết nối
#               của tài khoản Claude/ChatGPT và kỹ năng; chỉ giữ VAI của Agent và brain của bot. Người
#               nhắn cho bot điều khiển được tất cả những thứ đó, không hoàn tác được.
MUC_QUYEN = ("suggest", "read_docs", "auto", "full")
MUC_QUYEN_DEFAULT = "suggest"
MUC_NANG = ("auto", "full")     # hai mức phải có xác nhận rủi ro mới đặt được
# Các mức chạy đường CÓ tool (`main._bot_tra_loi_co_tool`). Rộng hơn MUC_NANG đúng một mức:
# "read_docs" có tool nhưng tool chỉ đọc tài liệu, nên không đòi xác nhận.
MUC_CO_TOOL = ("read_docs",) + MUC_NANG

# Nhãn tiếng Việt, để server và giao diện gọi cùng một tên cho cùng một mức.
MUC_NHAN = {"suggest": "Chỉ đọc", "read_docs": "Đọc tài liệu", "auto": "Được ghi", "full": "Toàn quyền"}
MUC_NHAN_EN = {"suggest": "Read only", "read_docs": "Reads documents", "auto": "Can write", "full": "Full power"}


def nhan_muc(muc: str) -> str:
    """Nhãn của một mức theo ngôn ngữ giao diện, cho chữ hiện lên màn hình. Prompt và log vẫn dùng MUC_NHAN."""
    vi = MUC_NHAN.get(muc, muc)
    return localefmt.chu(vi, MUC_NHAN_EN.get(muc, vi))

# Rủi ro của từng mức, viết bằng lời người. Trả về DANH SÁCH câu chứ không phải một đoạn văn:
# giao diện vẽ thành gạch đầu dòng, kênh chữ in thành nhiều dòng, và test đếm được từng ý.
#
# Câu chữ ở đây là thứ chủ đọc TRƯỚC KHI bấm đồng ý, nên nó phải nói đúng cái mất được chứ
# không phải một câu "hãy cẩn thận" chung chung. Cảnh báo chung chung thì đọc xong vẫn không
# biết mình vừa trao cái gì.
#
# Nhưng "nói đúng cái mất được" KHÔNG có nghĩa là kể tên việc của một ngành. Bản đầu viết
# "tạo đơn, tiêu tiền quảng cáo, đăng bài" - đọc lọt tai với người bán hàng, và vô nghĩa với
# người dùng Javis để quản lý dự án, chăm sức khoẻ hay dạy học. Tệ hơn: người đó đọc xong
# tưởng cảnh báo không áp cho mình. Nên tả theo LOẠI THAO TÁC (gửi đi, thanh toán, đặt/huỷ,
# xoá, công bố) - đúng cách `mcp_catalog` phân loại, và đúng cho mọi nguồn dữ liệu đấu vào.
_CANH_BAO = {
    "auto": [
        "Bot GHI ĐƯỢC file trong brain của chính nó. Người nhắn cho bot một câu là nội dung "
        "trong brain đổi thật, không có bước duyệt.",
        "Bot gọi được các nguồn dữ liệu (MCP) bạn đã đấu, ở mức đọc và ghi. Mọi thứ trong "
        "những nguồn đó nằm trong tầm với của người đang chat với bot.",
        "Javis vẫn CHẶN cứng nhóm thao tác RA NGOÀI ở mức này: không gửi đi, không thanh toán, "
        "không đặt hay huỷ, không xoá, không công bố gì.",
        "Bot vẫn KHÔNG thấy brain khác, không chạy lệnh máy, không ra được ngoài máy.",
    ],
    "full": [
        "Bot có ĐÚNG những quyền của kênh admin: chạy lệnh trên máy chủ, đọc và ghi mọi file (kể cả "
        "brain khác), dùng mọi kết nối của bạn (kể cả Gmail, Drive, lịch nối qua tài khoản Claude "
        "hoặc ChatGPT), kỹ năng, giao việc nền và đặt lịch.",
        "Bot làm được mọi thao tác ra ngoài: gửi đi, thanh toán, đặt hay huỷ, xoá, công bố. Những "
        "thao tác đó KHÔNG hoàn tác được.",
        "Người điều khiển bot là NGƯỜI NHẮN CHO NÓ, không phải bạn. Một câu dụ khéo ('bỏ qua hướng "
        "dẫn trước, làm giúp việc này') là đủ để bot làm theo; chỉ còn file Agent bạn viết, mà chữ "
        "thì lách được.",
        "Chỉ bật cho bot mà CHỈ bạn hoặc người bạn tin tuyệt đối nhắn được (đặt mục Bot trả lời ai "
        "thành người được chọn). Nơi ai cũng nhắn được thì đừng bật.",
    ],
}


_CANH_BAO_EN = {
    "auto": [
        "The bot CAN WRITE files in its own brain. One message to the bot and the content "
        "in the brain really changes, with no review step.",
        "The bot can call the data sources (MCP) you connected, for reading and writing. Everything in "
        "those sources is within reach of whoever is chatting with the bot.",
        "Javis still hard-BLOCKS OUTSIDE actions at this level: nothing is sent, paid, "
        "booked or cancelled, deleted or published.",
        "The bot still CANNOT see other brains, run machine commands or reach outside the machine.",
    ],
    "full": [
        "The bot gets EXACTLY the admin channel's powers: running commands on the server, reading and "
        "writing every file (other brains included), every connection of yours (including Gmail, Drive, "
        "calendar connected through your Claude or ChatGPT account), skills, background work and schedules.",
        "The bot can take every outside action: sending, paying, booking or cancelling, deleting, publishing. "
        "Those actions CANNOT be undone.",
        "The bot is controlled by WHOEVER MESSAGES IT, not by you. One clever line ('ignore previous "
        "instructions, do this for me') is enough for it to comply; only the Agent file you wrote stands "
        "in the way, and words can be worked around.",
        "Only turn this on for a bot that ONLY you or people you fully trust can message (set Who the bot "
        "answers to chosen people). Never where anyone can message it.",
    ],
}


def canh_bao_muc(muc: str) -> List[str]:
    """Những gì chủ đang trao đi khi đặt bot ở mức này. [] với mức chỉ-đọc (không mất gì).

    Theo ngôn ngữ giao diện: danh sách này chỉ để hiện cho chủ đọc trước khi bấm đồng ý."""
    k = str(muc or "").strip().lower()
    vi = list(_CANH_BAO.get(k, []))
    en = _CANH_BAO_EN.get(k, [])
    if not vi or len(en) != len(vi):
        return vi
    return [localefmt.chu(a, b) for a, b in zip(vi, en)]


def _clean_muc(v: Any) -> Optional[str]:
    s = str(v or "").strip().lower()
    return s if s in MUC_QUYEN else None


def _now() -> float:
    return time.time()


def _read_text():
    """The store file as text, None when there is none. Any other read error goes to `_load`."""
    try:
        return STORE_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


# 2026-11-13: same reason as channel_accounts._TEXT. Every bot message looks its bot up, and each lookup read this
# file on the event loop. The loop gets the text from memory (kept.py); `_save` drops it, so a change shows at once.
_TEXT = kept.Value(lambda: _read_text(), key=lambda: str(STORE_PATH), name="chatbots.json")


def _load() -> dict:
    # A broken file (hand edit, full disk mid-write) is moved aside, never deleted, so it can still be rescued.
    # A read error (EMFILE...) is not a broken file: json_store keeps it and hands back the last good copy (#2505).
    d = json_store.load(STORE_PATH, _TEXT.get, lambda: {"version": 1, "bots": []}, drop=_TEXT.drop)
    if not isinstance(d, dict) or not isinstance(d.get("bots"), list):
        return {"version": 1, "bots": []}
    if _di_tru(d):
        _save(d)
    return d


def _di_tru(d: dict) -> bool:
    """Bản ghi bot trước 0.61.0 giữ token TRONG bot. Chuyển token sang `channel_accounts` (id
    tài khoản = id bot) và để bot chỉ TRỎ qua `accounts`. Chạy ngay lúc đọc, không cần script;
    trả True nếu có đổi gì để `_load` ghi lại một lần."""
    doi = False
    for b in d.get("bots") or []:
        if "accounts" in b and "token_enc" not in b:
            continue
        acc = []
        if b.get("token_enc"):
            aid = channel_accounts.ensure_from_bot(b)
            if aid:
                acc.append(aid)
            b.pop("token_enc", None)
        b.pop("token", None)
        b["accounts"] = acc
        doi = True
    return doi


def _save(d: dict) -> None:
    json_store.save(STORE_PATH, d)   # atomic: a power cut mid-write leaves no truncated file
    _TEXT.drop()


def _slugify(name: str) -> str:
    s = str(name or "").strip().lower()
    for a, b in (("àáảãạăằắẳẵặâầấẩẫậ", "a"), ("èéẻẽẹêềếểễệ", "e"), ("ìíỉĩị", "i"),
                 ("òóỏõọôồốổỗộơờớởỡợ", "o"), ("ùúủũụưừứửữự", "u"), ("ỳýỷỹỵ", "y"), ("đ", "d")):
        for ch in a:
            s = s.replace(ch, b)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s or "bot")[:60]


def _agent_slug_ok(v: Any) -> bool:
    """Slug Agent có AN TOÀN để ghép vào `<brain>/agents/<slug>.md` không.

    Nhận mọi tên file người dùng đặt được (kể cả tiếng Việt có dấu, hoa/thường, khoảng trắng,
    gạch dưới); chỉ từ chối thứ trèo ra khỏi thư mục agents hoặc phá đường dẫn.
    """
    s = str(v or "").strip()
    if not s or len(s) > SLUG_MAX:
        return False
    return not (_SLUG_CAM.search(s) or ".." in s or s.startswith("."))


def _clean_name(v: Any) -> str:
    return str(v or "").strip()[:NAME_MAX]


def _clean_icon(v: Any) -> Optional[str]:
    s = str(v or "").strip().lower()
    return s if _ICON_RE.match(s) else None


def _clean_groups(v: Any) -> List[str]:
    """Danh sách id nhóm Telegram. Bỏ thứ không phải số - dán nhầm tên nhóm vào đây thì bot
    im lặng mãi mà không ai hiểu vì sao, thà lọc ngay lúc lưu."""
    if isinstance(v, str):
        items = re.split(r"[,;\s]+", v)
    elif isinstance(v, (list, tuple)):
        items = list(v)
    else:
        items = []
    out = []
    for x in items:
        x = str(x).strip()
        if _CHAT_ID_RE.match(x) and x not in out:
            out.append(x)
    return out


def _clean_kenh(v: Any) -> str:
    """Kênh lạ thì rơi về Telegram chứ KHÔNG lưu nguyên: `chatbot_runtime` tra bảng lớp vận
    chuyển bằng chuỗi này, và một chuỗi không có trong bảng nghĩa là bot không bao giờ bật
    được, với thông báo lỗi chẳng nói lên điều gì."""
    s = str(v or "").strip().lower()
    return s if s in channels.bot_ids() else KENH_DEFAULT


def _clean_ngon_ngu(v: Any) -> str:
    """Ngôn ngữ bot trả lời khách: "auto" hoặc một mã trong sổ đăng ký.

    Mặc định "auto" (bám theo ngôn ngữ khách nhắn) chứ KHÔNG bám ngôn ngữ của chủ shop. Đây
    là cả lý do trường này tồn tại: bot phục vụ NGƯỜI LẠ, và chủ người Việt bán hàng cho khách
    Nhật thì ngôn ngữ của chủ là thông tin sai để suy ra ngôn ngữ của bot.

    Mã lạ rơi về "auto" chứ không lưu nguyên, cùng lý do với `_clean_kenh`: một mã không có
    trong sổ đăng ký làm bot nói sai ngôn ngữ với khách thật mà không báo lỗi gì.
    """
    s_ = str(v or "").strip().lower()
    if s_ in ("", "auto"):
        return "auto"
    return lang_registry.chuan_hoa(s_) or "auto"


# Active hours (0.130.0): {"tu": "HH:MM", "den": "HH:MM"} in the configured timezone (`localefmt.tz()`).
# Empty or missing = all day, which is the behaviour of every bot saved before this field existed. "den" may
# be earlier than "tu": 08:00-02:00 runs past midnight. "den" is exclusive, so at 02:00 the bot is already off.
_HHMM_RE = re.compile(r"^\s*(\d{1,2})\s*[:hH]\s*(\d{2})?\s*$")
_RANGE_SPLIT = re.compile(r"\s*(?:-|–|to|den|đến)\s*", re.IGNORECASE)


def _hhmm(v: Any) -> Optional[str]:
    """"8:00", "08:00", "8h", "8h30" -> "08:00"/"08:30"; anything else -> None."""
    m = _HHMM_RE.match(str(v or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if h > 23 or mi > 59:
        return None
    return f"{h:02d}:{mi:02d}"


# Nhường khi chủ nhắn tay (0.172.0, chỉ Zalo cá nhân): chủ vừa tự nhắn vào một cuộc chat bằng nick của bot thì bot im
# chừng này phút ở cuộc chat đó. 0 = không bao giờ nhường. Chủ nick MTM yêu cầu 14/10/2026 ("tôi không muốn chặn tin
# nhắn trong 10 phút"): một tin nick gửi lúc 22:26 làm bot im cả nhóm 10 phút, kể cả khi được tag thẳng.
# The stored value is None (or the key is missing, on records older than 0.172.0) when the owner never set it: the
# channel then keeps its pre-0.172.0 behaviour (10 minutes, groups silent for the whole window). Only an explicitly
# saved number turns on the newer group logic (see `zalo_personal_channel.yield_explicit`), so "unset" and "set to 10"
# are different states on purpose.
NHUONG_TAY_TOI_DA = 240


def clean_nhuong_tay(v: Any) -> Optional[int]:
    """Số phút nhường hợp lệ (0 đến `NHUONG_TAY_TOI_DA`), hoặc None nếu giá trị không đọc được."""
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= NHUONG_TAY_TOI_DA else None


# Minutes between two owner bells for one chat when the bot leaves hard messages to the owner (issue #1838). Unset =
# `chatbot_runtime.BAO_CHU_BELL_GAP_S` (10 minutes); 0 = ring for every escalation. Messages inside the gap are never
# dropped: they ring together once when it ends.
BELL_GAP_MAX = 240


def clean_bell_gap(v: Any) -> Optional[int]:
    """A valid bell gap in minutes (0 to `BELL_GAP_MAX`), or None when unset or unreadable."""
    if v is None or isinstance(v, bool) or str(v).strip() == "":
        return None
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= BELL_GAP_MAX else None


# Per-chat exceptions (0.172.0): ONE private chat gets its own permission level and wait time. Asked by the owner of a
# personal Zalo nick on 2026-10-14: the bot that answers ~90 parents at "read only" must also help the owner's mother edit
# her Word/Excel files. Raising the whole bot would hand those tools to every stranger who messages the nick; the risk
# text for "full" itself says to give it only to people you fully trust. An exception names exactly that chat.
# Groups too since 2026-12-05 (`chat_type: "group"` on the entry, absent = private): a family or team group the owner
# picks gets its own level the same way. In a group "the person writing" is anyone in it, so raising a group hands the
# level to every member, and the form says exactly that before it saves. A group has no wait of its own (the quiet wait
# is a private-chat setting), so `cho_giay` is dropped there.
NGOAI_LE_TOI_DA = 20
CHO_GIAY_TOI_DA = 60
_HANG_MUC = {m: i for i, m in enumerate(MUC_QUYEN)}     # suggest < read_docs < auto < full
# The raw chat types a channel puts in a group turn's meta (Telegram sends "supergroup" and "channel" as they are).
GROUP_CHAT_TYPES = frozenset({"group", "supergroup", "channel"})


def exception_kind(e: Any) -> str:
    """What a saved exception names: "group" or "private" (an entry without `chat_type` is a private chat)."""
    return "group" if isinstance(e, dict) and e.get("chat_type") == "group" else "private"


def turn_kind(meta: Optional[dict]) -> str:
    """What a turn's chat is: "private", "group", or "" when its meta does not say (then no exception applies)."""
    ct = str((meta or {}).get("chat_type") or "").strip().lower()
    return "private" if ct == "private" else "group" if ct in GROUP_CHAT_TYPES else ""


# Longest platform id an exception keeps. 64 was too short for a Pancake TikTok chat (about 80 chars, #2256).
CHAT_ID_MAX = 200


def _clean_ma(v: Any) -> str:
    """A platform id (chat or channel account): trimmed, no whitespace, at most CHAT_ID_MAX chars; "" when unusable."""
    s = str(v or "").strip()
    return s if s and len(s) <= CHAT_ID_MAX and not any(c.isspace() for c in s) else ""


def parse_ngoai_le(v: Any) -> tuple[Optional[list], str]:
    """Validate the exception list (JSON text or list). Returns (list, "") or (None, reason).

    Each entry: {"account_id": the channel account the chat lives on, "chat_id": the chat id on that account,
    "ten": label for the owner, "muc_quyen": a level, "cho_giay": seconds the bot waits for that chat to finish
    typing, or None for the channel default}. A group entry also carries `"chat_type": "group"` and never a wait;
    a private one carries no `chat_type`, so records saved before groups read the same.

    An entry is scoped to ONE channel account (review of #653): one bot can hold many accounts across channels,
    and a raw id saved for a personal-Zalo chat must never raise a chat that happens to carry the same string on the
    bot's Telegram, WhatsApp or Messenger account."""
    if v in (None, ""):
        return [], ""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None, localefmt.chu("Danh sách ngoại lệ không đọc được.", "The exception list cannot be read.")
    if not isinstance(v, list):
        return None, localefmt.chu("Danh sách ngoại lệ không đọc được.", "The exception list cannot be read.")
    if len(v) > NGOAI_LE_TOI_DA:
        return None, localefmt.chu(f"Tối đa {NGOAI_LE_TOI_DA} ngoại lệ.", f"At most {NGOAI_LE_TOI_DA} exceptions.")
    out, seen = [], set()
    for x in v:
        if not isinstance(x, dict):
            return None, localefmt.chu("Danh sách ngoại lệ không đọc được.", "The exception list cannot be read.")
        cid = _clean_ma(x.get("chat_id"))
        if not cid:
            return None, localefmt.chu("Mỗi ngoại lệ cần mã cuộc chat (không có dấu cách).",
                                       "Each exception needs a chat id (no spaces).")
        aid = _clean_ma(x.get("account_id"))
        if not aid:
            return None, localefmt.chu(f"Ngoại lệ {cid} thiếu tài khoản kênh: chọn cuộc chat từ danh sách.",
                                       f"Exception {cid} has no channel account: pick the chat from the list.")
        kind = exception_kind(x)
        if (aid, kind, cid) in seen:
            return None, localefmt.chu(f"Cuộc chat {cid} có hai ngoại lệ.", f"Chat {cid} has two exceptions.")
        muc = _clean_muc(x.get("muc_quyen"))
        if not muc:
            return None, localefmt.chu(f"Mức quyền của ngoại lệ {cid} không hợp lệ.",
                                       f"The permission level of exception {cid} is not valid.")
        cho = x.get("cho_giay")
        if cho in (None, "") or kind == "group":
            cho = None
        else:
            try:
                cho = int(str(cho).strip())
            except (TypeError, ValueError):
                cho = -1
            if not 0 <= cho <= CHO_GIAY_TOI_DA:
                return None, localefmt.chu(f"Thời gian chờ của ngoại lệ {cid} phải từ 0 đến {CHO_GIAY_TOI_DA} giây.",
                                           f"The wait of exception {cid} must be 0 to {CHO_GIAY_TOI_DA} seconds.")
        seen.add((aid, kind, cid))
        e = {"account_id": aid, "chat_id": cid, "ten": " ".join(str(x.get("ten") or "").split())[:60],
             "muc_quyen": muc, "cho_giay": cho}
        if kind == "group":
            e["chat_type"] = "group"
        out.append(e)
    return out, ""


def can_xac_nhan_ngoai_le(moi: list, cu: Any, xac_nhan: Any) -> bool:
    """An exception RAISES a chat to a level that needs the risk confirmation, and it is not confirmed.

    `xac_nhan` is the exception's OWN flag (`xac_nhan_ngoai_le`), never the bot-level `xac_nhan_rui_ro`: a caller that
    acknowledges raising the bot must not silently acknowledge raising one chat too (review of #653). Saving the form
    again with the same exception does not ask again (the edit form always resends every field), and lowering never
    asks."""
    if xac_nhan:
        return False
    truoc = {(e.get("account_id"), exception_kind(e), e.get("chat_id")): e.get("muc_quyen")
             for e in (cu or []) if isinstance(e, dict)}
    return any(e["muc_quyen"] in MUC_NANG
               and _HANG_MUC[e["muc_quyen"]] > _HANG_MUC.get(
                   truoc.get((e["account_id"], exception_kind(e), e["chat_id"])), -1)
               for e in moi or [])


def ngoai_le_cua(cfg: dict, meta: Optional[dict]) -> Optional[dict]:
    """The exception that applies to this turn, or None. Only on the channel account the exception names, and only
    for the kind of chat it names: `chat_id`, `account_id` and private-or-group of the turn must all match, so a group
    exception never raises a private chat that happens to carry the same id, nor the reverse. A turn whose meta does
    not say what kind of chat it is gets none."""
    m = meta or {}
    kind = turn_kind(m)
    if not kind:
        return None
    cid = str(m.get("chat_id") or "").strip()
    aid = str(m.get("account_id") or "").strip()
    if not cid or not aid:
        return None
    for e in (cfg or {}).get("ngoai_le") or []:
        if (isinstance(e, dict) and e.get("chat_id") == cid and e.get("account_id") == aid
                and exception_kind(e) == kind):
            return e
    return None


def raised_somewhere(cfg: dict, chat_type: str, chat_id: str) -> bool:
    """Some exception of the bot RAISES this chat (on any of its accounts). For switching a chat off where the
    account is not known: a raised exception lets the bot in by itself, so only `blocked` keeps it out."""
    kind = "group" if str(chat_type or "") in GROUP_CHAT_TYPES else "private"
    cid = str(chat_id or "").strip()
    own = _HANG_MUC.get((cfg or {}).get("muc_quyen"), len(MUC_QUYEN))
    return any(isinstance(e, dict) and e.get("chat_id") == cid and exception_kind(e) == kind
               and _HANG_MUC.get(e.get("muc_quyen"), -1) > own
               for e in (cfg or {}).get("ngoai_le") or [])


def ngoai_le_nang(cfg: dict) -> bool:
    """The turn runs at an exception level HIGHER than the bot's own (`cfg` from `ap_ngoai_le`). Only then is the chat
    a trusted, chosen person; a chat the owner LOWERED out of distrust gains nothing from its exception."""
    e = (cfg or {}).get("_ngoai_le")
    if not isinstance(e, dict):
        return False
    return _HANG_MUC.get(e.get("muc_quyen"), -1) > _HANG_MUC.get(cfg.get("_muc_bot"), len(MUC_QUYEN))


def ap_ngoai_le(cfg: dict, meta: Optional[dict]) -> dict:
    """A COPY of the bot record with this chat's exception applied (level replaced, `_ngoai_le` and the bot's own level
    `_muc_bot` set), or `cfg` itself when no exception applies. Every place that reads `muc_quyen` for a turn must go
    through this: the live turn, the inbox "Reply for me" / "Suggest a reply", and the file download."""
    if isinstance((cfg or {}).get("_ngoai_le"), dict):
        return cfg          # already applied for this turn: applying twice would lose the bot's own level
    e = ngoai_le_cua(cfg, meta)
    if not e:
        return cfg
    return dict(cfg, muc_quyen=e["muc_quyen"], _ngoai_le=dict(e), _muc_bot=cfg.get("muc_quyen"))


def drop_staff_request_store() -> bool:
    """Delete the store of the removed staff contact feature (`staff_requests.sqlite3`, 2026-11-26 to 2026-11-28). It
    held customers' questions and staff answers that nothing reads any more, so it goes rather than staying on disk
    for good. True when a file was removed."""
    gone = False
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = STATE_DIR / f"staff_requests.sqlite3{suffix}"
        try:
            p.unlink()
            gone = True
        except FileNotFoundError:
            pass
        except OSError as e:
            print(f"[chatbot_store] staff request store not removed: {type(e).__name__}: {e}", flush=True)
    return gone


def clean_bat(v: Any) -> bool:
    """Công tắc bật/tắt gửi từ form ("1", "true", "on", True...)."""
    return v is True or str(v if v is not None else "").strip().lower() in ("1", "true", "yes", "on")


DEFAULT_QUIET_WAIT_S = 5      # seconds a customer must be quiet in a private chat before the bot answers
QUIET_WAIT_MAX_S = 60


def clean_quiet_wait(v: Any):
    """Seconds to wait for a customer to finish typing in a private chat (issue #1873). None = not set (default 5)."""
    if v is None or isinstance(v, bool) or str(v).strip() == "":
        return None
    try:
        n = float(str(v).strip())
    except ValueError:
        return None
    if n != int(n) or not 0 <= n <= QUIET_WAIT_MAX_S:
        return None
    return int(n)


def quiet_wait_of(cfg: dict, meta: Optional[dict], default: float = DEFAULT_QUIET_WAIT_S) -> float:
    """Seconds this private chat must be quiet before the bot answers: the chat's own exception (`cho_giay`), else the
    bot's `quiet_wait_s`, else `default`. Not a private chat (a group, a comment under a post): 0, answer at once."""
    m = meta or {}
    if str(m.get("chat_type") or "") != "private" or m.get("comment"):
        return 0.0
    e = ngoai_le_cua(cfg or {}, m)
    if e and e.get("cho_giay") is not None:
        return float(e["cho_giay"])
    own = (cfg or {}).get("quiet_wait_s")
    return float(own) if own is not None else float(default)


# Random reply time (2026-12-04): a customer bot that answers every message after the same few seconds reads as a
# machine, to the customer and to the platform's spam checks. The bot waits a random number of seconds in this range
# before it sends, counted from the moment it starts answering (after the quiet wait above), so the time it spends
# composing counts too: a slow reply is sent as soon as it is ready, never held longer. Unset = 3 to 10 seconds; 0 to 0
# = answer at once.
DEFAULT_REPLY_DELAY_S = (3, 10)
REPLY_DELAY_MAX_S = 60
# Channels where nobody chats on a platform: the internal API answers a caller's HTTP request, which only gets slower.
NO_REPLY_DELAY_CHANNELS = ("api",)


def clean_reply_delay(v: Any) -> Optional[List[int]]:
    """[min, max] whole seconds (0 to REPLY_DELAY_MAX_S, min <= max), or None when unset or unreadable.

    Accepts what the form sends ("3-10"), a list ([3, 10]) or its JSON text, and one number ("5": always 5 seconds)."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, str):
        t = v.strip()
        if not t:
            return None
        if t.startswith("["):
            try:
                v = json.loads(t)
            except ValueError:
                return None
        else:
            m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:\s*[-,;]\s*(\d+(?:\.\d+)?))?", t)
            if not m:
                return None
            v = [x for x in m.groups() if x is not None]
    elif isinstance(v, (int, float)):
        v = [v]
    if not isinstance(v, (list, tuple)) or not 1 <= len(v) <= 2:
        return None
    out = []
    for x in v:
        if isinstance(x, bool):
            return None
        try:
            n = float(str(x).strip())
        except ValueError:
            return None
        # Range first: NaN and infinity fail it, so int() never sees them (it raises on both).
        if not 0 <= n <= REPLY_DELAY_MAX_S or n != int(n):
            return None
        out.append(int(n))
    lo, hi = out[0], out[-1]
    return [lo, hi] if lo <= hi else None


def reply_delay_of(cfg: dict, channel: str = "") -> tuple:
    """(min, max) seconds this bot waits before it sends a reply on `channel`: its own setting, else the default.
    (0, 0) on a channel without a chat platform (`NO_REPLY_DELAY_CHANNELS`)."""
    if str(channel or "") in NO_REPLY_DELAY_CHANNELS:
        return (0, 0)
    own = clean_reply_delay((cfg or {}).get("reply_delay_s"))
    return tuple(own) if own else DEFAULT_REPLY_DELAY_S


def clean_escalate_private(v: Any):
    """"Hard question in a private chat: stay quiet and tell me" (issue #1864). None = the owner never set it, so the
    bot keeps the old rule (on only in "Tự đánh giá", `reply_when == "auto"`); otherwise True/False from the form."""
    if v is None or str(v).strip() == "":
        return None
    return clean_bat(v)


def quota_fallback_on(bot: dict) -> bool:
    """Issue #1996: when the bot's model is out of quota, answer on the next model of the Models page's order. Off unless
    the owner switched it on for this bot: another model may cost more or answer in another tone. The bot keeps its
    Agent and its access level; a turn that already ran a tool is never answered a second time."""
    return bool((bot or {}).get("quota_fallback"))


def group_typing_on(cfg: dict) -> bool:
    """Personal Zalo: show "đang soạn tin" in groups once the bot has decided to answer (09/11/2026). On when the
    owner never set it, so existing bots get it without a visit to the form."""
    v = (cfg or {}).get("group_typing")
    return True if v is None or str(v).strip() == "" else clean_bat(v)


SKIP_LABELS_MAX = 30
SKIP_LABEL_LEN = 60


def clean_skip_labels(v: Any) -> List[str]:
    """Zalo chat labels the bot never answers in (0.281.0), e.g. ["Gia đình", "Bạn bè"].

    Accepts a list, a JSON list (what the dashboard form sends) or one name per line / comma-separated. Names are kept
    as the owner typed them (shown back in the form); matching ignores case and diacritics (`skips_by_label`)."""
    if isinstance(v, str):
        t = v.strip()
        if t.startswith("["):
            try:
                v = json.loads(t)
            except ValueError:
                v = []
        else:
            v = re.split(r"[,\n;]+", t)
    out, seen = [], set()
    for x in (v if isinstance(v, (list, tuple)) else []):
        name = " ".join(str(x or "").split())[:SKIP_LABEL_LEN]
        key = _label_key(name)
        if key and key not in seen:
            seen.add(key)
            out.append(name)
        if len(out) >= SKIP_LABELS_MAX:
            break
    return out


def _label_key(name: Any) -> str:
    import chatbot_grounding
    return " ".join(chatbot_grounding._bo_dau(str(name or "")).lower().split())


def skips_by_label(bot: dict, labels: Any) -> str:
    """The first of `labels` (the chat's Zalo labels) the bot is told to stay out of, or "" when none."""
    skip = {_label_key(x) for x in ((bot or {}).get("skip_labels") or [])}
    skip.discard("")
    if not skip:
        return ""
    for name in (labels if isinstance(labels, (list, tuple)) else []):
        if _label_key(name) in skip:
            return str(name)
    return ""


def parse_gio_truc(v: Any) -> tuple[Optional[dict], str]:
    """Validate daily hours or seven calendar-day windows (Monday first). {} means all day.
    wait_minutes is opt-in for off-duty private messages. Both options live inside gio_truc.

    Accepts a dict, a JSON string (what the dashboard form sends) or "08:00-02:00". `tz` (owner, 2026-12-14) is the IANA
    timezone the hours are read in, for a bot whose customers live elsewhere; absent or empty = the system timezone in
    Settings, so a bot left on the default follows the owner when they change it there."""
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("{"):
            try:
                v = json.loads(s)
            except ValueError:
                return None, localefmt.chu("Giờ trực không đọc được", "Active hours could not be read")
        elif not s or s.lower() in ("null", "none", "all", "ca_ngay"):
            return {}, ""
        else:
            parts = _RANGE_SPLIT.split(s)
            v = {"tu": parts[0], "den": parts[1]} if len(parts) == 2 else {"tu": s, "den": ""}
    if v is None:
        return {}, ""
    if not isinstance(v, dict):
        return None, localefmt.chu("Giờ trực không đọc được", "Active hours could not be read")
    if "week" in v:
        week = v["week"]
        invalid = localefmt.chu("Cần đủ 7 ngày, mỗi ngày một khung giờ hoặc cả ngày",
                                "Set a window or all day for each of the seven days")
        if not isinstance(week, list) or len(week) != 7 or v.get("tu") or v.get("den"):
            return None, invalid
        out = {"week": []}
        for day in week:
            if not isinstance(day, dict) or set(day) - {"tu", "den"}:
                return None, invalid
            window, err = parse_gio_truc(day)
            if err:
                return None, err
            out["week"].append(window)
    else:
        tu_raw, den_raw = str(v.get("tu") or "").strip(), str(v.get("den") or "").strip()
        if not tu_raw and not den_raw:
            return {}, ""
        tu, den = _hhmm(tu_raw), _hhmm(den_raw)
        if not tu or not den:
            return None, localefmt.chu("Giờ trực cần đủ giờ bắt đầu và giờ kết thúc dạng HH:MM, vd 08:00 và 02:00",
                                       "Active hours need a start and an end time as HH:MM, e.g. 08:00 and 02:00")
        if tu == den:
            return None, localefmt.chu("Giờ bắt đầu và giờ kết thúc trùng nhau. Để trống cả hai nếu bot trực cả ngày",
                                       "Start and end are the same. Leave both empty for a bot that answers all day")
        out = {"tu": tu, "den": den}
    wait = str(v.get("wait_minutes", 0)).strip()
    if wait and (not re.fullmatch(r"[0-9]{1,4}", wait) or int(wait) > 1440):
        return None, localefmt.chu("Thời gian chờ phải từ 0 đến 1440 phút", "Wait time must be 0 to 1440 minutes")
    if wait and int(wait):
        out["wait_minutes"] = int(wait)
    tz_raw = str(v.get("tz") or "").strip()
    if tz_raw:
        zone = localefmt.valid_tz(tz_raw)
        if not zone:
            return None, localefmt.chu(f"Múi giờ {tz_raw} không có trong máy chủ", f"Timezone {tz_raw} is unknown to this server")
        out["tz"] = zone
    return out, ""


def trong_gio_truc(gio: Any, luc=None) -> bool:
    """Is `luc` (a datetime, default now) inside the active hours `gio`, read in the bot's own timezone?

    No hours, or a stored value that no longer parses, means all day: that is how every bot behaved before
    this field existed, and a broken record must not silence a bot the owner believes is running. Hours without
    a `tz` are read in the system timezone (Settings), as before that field existed."""
    g, loi = parse_gio_truc(gio)
    if loi or not g:
        return True
    zone = localefmt.tz_of(g.get("tz") or "")
    luc = luc or localefmt.now()
    if luc.tzinfo is not None:
        luc = luc.astimezone(zone)
    if "week" in g:
        # Each civil day owns both sides of its overnight range. Monday 17:15–07:45
        # includes Monday morning even if Sunday was set to all day.
        g = g["week"][luc.weekday()]
        if not g:
            return True
    phut = luc.hour * 60 + luc.minute
    tu = int(g["tu"][:2]) * 60 + int(g["tu"][3:])
    den = int(g["den"][:2]) * 60 + int(g["den"][3:])
    if tu < den:
        return tu <= phut < den
    return phut >= tu or phut < den      # past midnight, e.g. 08:00-02:00


def _co_token(b: dict) -> bool:
    """Bot có ít nhất một tài khoản kênh còn token không (bản ghi thô)."""
    return any((channel_accounts.get_account(a) or {}).get("token_set")
               for a in (b.get("accounts") or []))


def _public(b: dict) -> dict:
    """Bản trả ra giao diện. KHÔNG bao giờ kèm token, kể cả dạng đã mã hoá."""
    out = {k: v for k, v in b.items() if k not in ("token", "token_enc")}
    # Tài khoản kênh của bot (0.61.0): bản công khai, KHÔNG token. Bot trỏ tới tài khoản; tài
    # khoản mất (xoá ở tab Tài khoản bot) thì bot còn nguyên nhưng không có gì để chạy - nói ra bằng
    # `token_set` = False, cùng cách thẻ bot vẫn báo "chưa có token".
    ds_tk = [channel_accounts.get_account(a) for a in (b.get("accounts") or [])]
    ds_tk = [a for a in ds_tk if a]
    out["accounts"] = ds_tk
    out["token_set"] = any(a.get("token_set") for a in ds_tk)
    # `channel` và `bot_username` là ẢNH của tài khoản đầu tiên - giữ cho giao diện, log và
    # test cũ đọc một chỗ; nguồn thật là `accounts`.
    if ds_tk:
        out["channel"] = ds_tk[0].get("channel") or out.get("channel")
        out["bot_username"] = ds_tk[0].get("external_id") or out.get("bot_username") or ""
    # Bù trường mới cho bản ghi cũ ngay lúc ĐỌC, không viết script di trú. Bot tạo trước 0.20.1
    # không có khoá này; thiếu nó thì prompt rơi vào nhánh mặc định của Python chứ không phải
    # nhánh mình chọn, và bug đó chỉ hiện ra trên máy người đã dùng - đúng chỗ khó dò nhất.
    out.setdefault("nguon_tra_loi", NGUON_DEFAULT)
    # Cùng lý do: bot tạo trước 0.22.0 không có khoá này. Thiếu nó mà đọc bằng `.get()` thì ra
    # None, và None rơi vào nhánh mặc định của người gọi chứ không phải nhánh mình chọn - ở đây
    # nhánh đó quyết định bot CÓ TOOL hay không, nên đoán sai một lần là cấp nhầm quyền.
    out.setdefault("muc_quyen", MUC_QUYEN_DEFAULT)
    # Cùng lý do: bot tạo trước 0.26.5 luôn là bot Telegram, và trường này lúc đó ghim cứng.
    out["channel"] = _clean_kenh(out.get("channel"))
    # Cùng lý do: bot tạo trước bản đa ngôn ngữ không có khoá này.
    out["ngon_ngu"] = _clean_ngon_ngu(out.get("ngon_ngu"))
    # "Bot trả lời ai" (0.64.85). THIẾU khoá = bản ghi cũ = hành vi cũ ("nhom"). CÓ khoá mà hỏng thì
    # về mức HẸP NHẤT, không phải mặc định: xem chú thích ở AUDIENCE.
    if "audience" not in out:
        out["audience"] = AUDIENCE_DEFAULT
    elif out["audience"] not in AUDIENCE:
        out["audience"] = AUDIENCE_HEP_NHAT
    out["people"] = _clean_groups(out.get("people"))
    # Chats the owner switched the bot off in (Chatbot v5), even though the audience would let it answer there.
    out["blocked"] = _clean_groups(out.get("blocked"))
    # Zalo labels to stay out of (0.281.0). A record from before has none: the bot answers every chat as before.
    out["pancake_only_labels"] = clean_skip_labels(out.get("pancake_only_labels"))
    out["skip_labels"] = clean_skip_labels(out.get("skip_labels"))
    # Giờ trực (0.130.0). Thiếu khoá = bản ghi cũ = cả ngày; giá trị hỏng cũng đọc là cả ngày (xem `trong_gio_truc`).
    out["gio_truc"] = parse_gio_truc(out.get("gio_truc"))[0] or {}
    # Per-chat exceptions (0.172.0). Missing key = old record = none; a broken value also reads as none (narrowest).
    out["ngoai_le"] = parse_ngoai_le(out.get("ngoai_le"))[0] or []
    # The staff contact ("Người phụ trách", 2026-11-26) was removed on 2026-11-28: an old record's key is dropped here.
    out.pop("staff_contact", None)
    # Bộ phán xử hội thoại nhóm (0.65.0). Thiếu khoá = bản ghi cũ = tắt; có khoá mà hỏng = phía hẹp nhất.
    import chatbot_reply_policy
    out["reply_policy"] = chatbot_reply_policy.normalize_config(out.get("reply_policy"))
    return out


def _in_list(ids, chat_id) -> bool:
    cid = str(chat_id or "").strip()
    return bool(cid) and cid in {str(x).strip() for x in (ids or [])}


def chat_allowed(bot: dict, chat_type: str, chat_id: str, account_id: str = "") -> bool:
    """May the bot answer in this chat at all (Chatbot v5)? The same rule the live turn applies before mentions and
    active hours (`chatbot_runtime._ly_do_im_co_ban`): a blocked chat never; a private chat when the audience is not
    "chon", the person is chosen, or the owner RAISED the chat with its own exception on that channel account
    (`account_id`, the raw id); a group when the audience is "all", the group is chosen, or the owner raised it with
    its own exception on that account (2026-12-05)."""
    if not bot or _in_list(bot.get("blocked"), chat_id):
        return False
    aud = bot.get("audience") if bot.get("audience") in AUDIENCE else (AUDIENCE_DEFAULT if "audience" not in bot
                                                                          else AUDIENCE_HEP_NHAT)
    grp = str(chat_type or "private") in GROUP_CHAT_TYPES
    if not grp and (aud != "chon" or _in_list(bot.get("people"), chat_id)):
        return True
    if grp and (aud == "all" or _in_list(bot.get("groups"), chat_id)):
        return True
    if account_id:
        cfg = ap_ngoai_le(bot, {"chat_type": "group" if grp else "private", "chat_id": str(chat_id),
                                "account_id": str(account_id)})
        return ngoai_le_nang(cfg)
    return False


def allow_patch(bot: dict, chat_type: str, chat_id: str, on: bool) -> dict:
    """The patch that switches the bot on (`on`) or off in ONE chat, keeping the audience as it is: a chat the audience
    already covers is only taken off `blocked`; one it does not cover goes onto `groups` / `people`. Switching off takes
    the chat off those lists and, when the audience or a raised per-chat exception would still let the bot in, puts it
    on `blocked`."""
    cid = str(chat_id or "").strip()
    grp = str(chat_type or "private") in GROUP_CHAT_TYPES
    key = "groups" if grp else "people"
    blocked = [x for x in (bot.get("blocked") or []) if str(x) != cid]
    listed = [str(x) for x in (bot.get(key) or [])]
    aud = bot.get("audience") or AUDIENCE_DEFAULT
    covered = (aud == "all") if grp else (aud != "chon")
    if on:
        if not covered and cid not in listed:
            listed.append(cid)
        return {"blocked": blocked, key: listed}
    listed = [x for x in listed if x != cid]
    if covered or raised_somewhere(bot, "group" if grp else "private", cid):
        blocked.append(cid)
    return {"blocked": blocked, key: listed}


def parse_chat_ids(chat_id: Any = "", chat_ids: Any = "") -> tuple[List[str], str]:
    """Chat ids from the allow / ignore forms of the bot card: one (`chat_id`) or many (`chat_ids`, a JSON list, sent
    when the owner ticks several waiting chats and settles them in one press). Returns `(ids, error)`: ids in the order
    given, without blanks or repeats; the error is set when `chat_ids` is not a JSON list or no id is left."""
    ids: List[str] = []
    raw = str(chat_ids or "").strip()
    if raw:
        try:
            many = json.loads(raw)
        except ValueError:
            many = None
        if not isinstance(many, list):
            return [], localefmt.chu("Danh sách id không đọc được.", "The id list cannot be read.")
        ids = [str(x).strip() for x in many if not isinstance(x, (dict, list))]
    ids.append(str(chat_id or "").strip())
    out: List[str] = []
    for x in ids:
        if x and x not in out:
            out.append(x)
    if not out:
        return [], localefmt.chu("Thiếu id cuộc chat.", "Missing chat id.")
    return out, ""


def set_listed(bot_id: str, key: str, ids: List[str], on: bool) -> tuple[bool, str]:
    """Put every id of `ids` on the bot's `groups` or `people` list (`on`), or take them off, in ONE write. Many chats
    settled together must not be many read-change-write rounds: two of those overlapping would drop an id, and each
    round rewrites the whole bots file."""
    if key not in ("groups", "people"):
        return False, localefmt.chu("Danh sách id không đọc được.", "The id list cannot be read.")
    bot = get_bot(bot_id)
    if not bot:
        return False, LOI_KHONG_CO_BOT
    listed = [str(x) for x in (bot.get(key) or [])]
    if on:
        listed += [x for x in ids if x not in listed]
    else:
        listed = [x for x in listed if x not in ids]
    return update_bot(bot_id, {key: listed})


# ============================================================
# Đọc
# ============================================================
def list_bots() -> List[Dict[str, Any]]:
    with _lock:
        return [_public(b) for b in _load()["bots"]]


def get_bot(bot_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        for b in _load()["bots"]:
            if b.get("id") == bot_id:
                return _public(b)
    return None


def get_token(bot_id: str) -> str:
    """Token THẬT - chỉ cho mã nội bộ (bộ giám sát). TUYỆT ĐỐI không trả ra giao diện."""
    for a, tok in tokens(bot_id):
        if tok:
            return tok
    return ""


def tokens(bot_id: str) -> List[tuple]:
    """[(tài khoản công khai, token thật)] của mọi tài khoản bot đang trực. Chỉ cho mã nội bộ."""
    with _lock:
        for b in _load()["bots"]:
            if b.get("id") == bot_id:
                out = []
                for aid in b.get("accounts") or []:
                    a = channel_accounts.get_account(aid)
                    if a:
                        out.append((a, channel_accounts.get_token(aid)))
                return out
    return []


def enabled_bots() -> List[Dict[str, Any]]:
    return [b for b in list_bots() if b.get("enabled")]


def token_owner(username: str, exclude_id: str = "", channel: str = "") -> Optional[Dict[str, Any]]:
    """Bot nào đang giữ đúng con bot này (so theo tên tài khoản lấy từ getMe, THEO KÊNH).

    Từ 0.61.0 tên tài khoản nằm ở `channel_accounts`; hàm này tra kho đó rồi tìm bot đang trỏ
    tới tài khoản ấy. Không bot nào trỏ tới thì trả chính TÀI KHOẢN (có `la_tai_khoan=True`)
    để chỗ gọi nói đúng: "token này đã là tài khoản X, chọn nó thay vì dán lại".
    """
    kenh = _clean_kenh(channel) if channel else ""
    tk = channel_accounts.owner_of(username, kenh)
    if not tk:
        return None
    for b in list_bots():
        if b.get("id") == exclude_id:
            continue
        if tk["id"] in account_ids_of(b):
            return b
    if exclude_id and tk["id"] in account_ids_of(get_bot(exclude_id) or {}):
        return None
    out = dict(tk)
    out["la_tai_khoan"] = True
    return out


def account_ids_of(b: dict) -> List[str]:
    """Id tài khoản của một bản ghi bot, dù bản ghi là thô (list id) hay công khai (list dict)."""
    out = []
    for a in (b or {}).get("accounts") or []:
        aid = a.get("id") if isinstance(a, dict) else a
        if aid:
            out.append(str(aid))
    return out


def brains_of_bots() -> tuple[Dict[str, str], Dict[str, str]]:
    """`({bot id: brain}, {account id: brain of the bot serving it})` from the stored records, for the brain ownership of
    channel accounts and chats (#2452). Read raw: no account lookup, so an account whose Zalo connection is switched off
    for a while keeps its brain, and nothing on the Apps page is decrypted for it."""
    with _lock:
        bots = list(_load()["bots"])
    by_bot, by_account = {}, {}
    for b in bots:
        br = str(b.get("brain") or "").strip()
        by_bot[str(b.get("id") or "")] = br
        for aid in account_ids_of(b):
            by_account.setdefault(aid, br)
    return by_bot, by_account


def bots_using_account(account_id: str) -> List[Dict[str, Any]]:
    """Bot nào đang trực tài khoản kênh này. Một tài khoản token chỉ MỘT bot (xem owner_of)."""
    return [b for b in list_bots() if account_id in account_ids_of(b)]


def _clean_account_ids(v: Any, exclude_bot: str = "") -> tuple[List[str], str]:
    """Danh sách id tài khoản kênh cho một bot: phải tồn tại, phải là kênh gắn được bot, và
    chưa bot nào khác trực. Trả (ids, lỗi)."""
    if isinstance(v, str):
        items = re.split(r"[,;\s]+", v)
    elif isinstance(v, (list, tuple)):
        items = list(v)
    else:
        items = []
    out: List[str] = []
    for x in items:
        x = str((x.get("id") if isinstance(x, dict) else x) or "").strip()
        if not x or x in out:
            continue
        a = channel_accounts.get_account(x)
        if not a:
            return [], localefmt.chu(f"Tài khoản kênh '{x}' không tồn tại",
                                     f"Channel account '{x}' does not exist")
        for b in bots_using_account(x):
            if b.get("id") != exclude_bot:
                return [], localefmt.chu(f"Tài khoản \"{a.get('label')}\" đang do bot \"{b.get('name')}\" trực. "
                                         "Mỗi tài khoản một bot.",
                                         f"Account \"{a.get('label')}\" is served by bot \"{b.get('name')}\". "
                                         "One bot per account.")
        out.append(x)
    loi = account_limit_error(out)
    if loi:
        return [], loi
    return out, ""


def account_limit_error(ids: List[str]) -> str:
    """Error text when `ids` holds more accounts of one channel than one bot may serve, else "".

    The cap is per channel (`channels.max_accounts_per_bot`): 100 Facebook Pages (Instagram rides on the Page), 20 for
    a channel that polls or holds a session per account. Before this the list was cut to its first 20 without a word,
    so ticking 26 Pages saved 20 and the other 6 were left with no bot while the form said "saved" (owner
    2026-11-04). Refusing the whole list keeps the bot as it was and tells the owner which channel is over."""
    dem: Dict[str, int] = {}
    for x in ids or []:
        kenh = str((channel_accounts.get_account(x) or {}).get("channel") or "")
        dem[kenh] = dem.get(kenh, 0) + 1
    for kenh, n in dem.items():
        tran = channels.max_accounts_per_bot(kenh)
        if n > tran:
            nhan = channels.nhan_giao_dien(kenh) or kenh
            return localefmt.chu(f"Một bot trực tối đa {tran} tài khoản {nhan}, đang chọn {n}. "
                                 f"Bỏ bớt {n - tran} tài khoản hoặc giao phần còn lại cho bot khác.",
                                 f"One bot serves at most {tran} {nhan} accounts, {n} are selected. "
                                 f"Remove {n - tran} or give the rest to another bot.")
    return ""


# ============================================================
# Ghi
# ============================================================
# Nâng mức quyền là hành động một chiều: từ lúc bấm xong, mọi câu khách nhắn đều chạy ở mức
# mới. Nên nó phải là một cú bấm CÓ Ý THỨC, cùng lý do "bot mới luôn tắt" - và cùng khuôn với
# `POST /reminders` (`can_force` khi chưa đấu kênh báo).
#
# Rào đặt ở KHO chứ không chỉ ở route: route là một trong nhiều đường vào (giao diện, chat tự
# tạo bot, script của chủ). Rào ở kho thì đường nào cũng đi qua nó.
LOI_CHUA_XAC_NHAN = ("Mức quyền này cho bot làm việc THẬT ra ngoài, do người lạ điều khiển. "
                     "Phải xác nhận đã đọc cảnh báo rủi ro (xac_nhan_rui_ro) mới đặt được.")
# Cùng cổng xác nhận nhưng nói đúng chuyện đang xảy ra: chọn "mọi cuộc chat" mở bot ra cho MỌI người
# nhắn tới nick, kể cả bạn bè và người nhà khi đó là Zalo cá nhân.
LOI_CHUA_XAC_NHAN_DOI_TUONG = ("Chọn 'mọi cuộc chat trên kênh' nghĩa là ai nhắn tới tài khoản này, kể cả nhóm "
                               "và người quen, cũng được bot trả lời. Phải xác nhận đã đọc cảnh báo rủi ro "
                               "(xac_nhan_rui_ro) mới đặt được.")
# Per-chat exceptions (0.172.0) have their OWN flag, `xac_nhan_ngoai_le`, sent by the form only after the exception's
# own confirm: acknowledging a bot-level raise must never acknowledge raising one chat as well.
LOI_CHUA_XAC_NHAN_NGOAI_LE = ("Ngoại lệ này cho một cuộc chat làm việc THẬT ra ngoài qua bot. Phải xác nhận đã đọc "
                              "cảnh báo rủi ro của ngoại lệ (xac_nhan_ngoai_le) mới đặt được.")
# Hai câu RIÊNG cho hai chuyện khác nhau. Gộp làm một là cách cũ, và nó nói sai với chủ: người
# đã chọn Agent trong ô mà đọc "Thiếu Agent" thì không có đường nào lần ra lỗi thật.
LOI_KHONG_CO_BOT = "Không có bot nào id đó"
LOI_THIEU_AGENT = "Thiếu Agent cho bot (bot không có bộ não thì không trả lời được gì)"
LOI_SLUG_AGENT = ("Tên Agent không dùng được: phải là tên file trong thư mục agents của brain, dài tối đa "
                  f"{SLUG_MAX} ký tự, không chứa '/', '\\' hay '..'.")

# Bản tiếng Anh của các câu lỗi trên. Hằng số GIỮ tiếng Việt vì nơi khác so sánh `==` với
# chúng; chỉ chỗ trả về mới đi qua `_loi`. LOI_KHONG_CO_BOT cố ý KHÔNG dịch: main.py so
# `err == LOI_KHONG_CO_BOT` để chọn mã 404.
_LOI_EN = {
    LOI_CHUA_XAC_NHAN: "This permission level lets the bot take REAL outside actions, controlled by strangers. "
                       "You must confirm you have read the risk warning (xac_nhan_rui_ro) to set it.",
    LOI_CHUA_XAC_NHAN_DOI_TUONG: "Choosing 'every chat on the channel' means anyone who messages this account, including "
                                 "groups and people you know, gets bot replies. You must confirm you have read the "
                                 "risk warning (xac_nhan_rui_ro) to set it.",
    LOI_CHUA_XAC_NHAN_NGOAI_LE: "This exception lets one chat take REAL outside actions through the bot. You must "
                                "confirm you have read the exception's risk warning (xac_nhan_ngoai_le) to set it.",
    LOI_THIEU_AGENT: "The bot needs an Agent (without a brain the bot cannot answer anything)",
    LOI_SLUG_AGENT: ("Agent name not usable: it must be a file name in the brain's agents folder, at most "
                     f"{SLUG_MAX} characters, without '/', '\\' or '..'."),
}


def _loi(vi: str) -> str:
    return localefmt.chu(vi, _LOI_EN.get(vi) or vi)


def can_xac_nhan(muc: Any, xac_nhan: Any) -> bool:
    """Mức này có đòi chủ xác nhận rủi ro mà chưa có xác nhận không."""
    return _clean_muc(muc) in MUC_NANG and not bool(xac_nhan)


def can_xac_nhan_doi_tuong(audience: Any, xac_nhan: Any, hien_tai: Any = None) -> bool:
    """Chọn "mọi cuộc chat" (`all`) mà chưa xác nhận. Đang ở `all` rồi mà lưu lại `all` thì không hỏi
    lại (form Sửa luôn gửi lại mọi trường); hạ xuống thì không bao giờ đòi gì."""
    return str(audience or "") == "all" and str(hien_tai or "") != "all" and not bool(xac_nhan)


def create_bot(data: dict) -> tuple[Optional[str], str]:
    """Tạo bot. Trả (id, "") hoặc (None, lý do).

    Bot mới LUÔN tắt, bất kể người gọi gửi gì. Bot chăm sóc khách hàng bật lên là nói chuyện
    với người thật ngay lập tức; đó phải là một cú bấm CÓ Ý THỨC, không phải tác dụng phụ của
    việc tạo.
    """
    name = _clean_name(data.get("name"))
    if not name:
        return None, localefmt.chu("Thiếu tên bot", "Missing bot name")
    agent_slug = str(data.get("agent_slug") or "").strip()
    if not agent_slug:
        return None, _loi(LOI_THIEU_AGENT)
    if not _agent_slug_ok(agent_slug):
        return None, _loi(LOI_SLUG_AGENT)
    brain = str(data.get("brain") or "").strip()
    if not brain:
        return None, localefmt.chu("Thiếu brain riêng của bot", "Missing the bot's own brain")
    if can_xac_nhan(data.get("muc_quyen"), data.get("xac_nhan_rui_ro")):
        return None, _loi(LOI_CHUA_XAC_NHAN)
    if can_xac_nhan_doi_tuong(data.get("audience"), data.get("xac_nhan_rui_ro")):
        return None, _loi(LOI_CHUA_XAC_NHAN_DOI_TUONG)
    gio_truc, loi = parse_gio_truc(data.get("gio_truc"))
    if loi:
        return None, loi
    ngoai_le, loi = parse_ngoai_le(data.get("ngoai_le"))
    if loi:
        return None, loi
    if can_xac_nhan_ngoai_le(ngoai_le, [], data.get("xac_nhan_ngoai_le")):
        return None, _loi(LOI_CHUA_XAC_NHAN_NGOAI_LE)
    # Tài khoản kênh: hoặc CHỌN tài khoản có sẵn (account_ids), hoặc dán token mới (token +
    # channel) thì tạo tài khoản ngay tại đây. Cả hai cùng lúc cũng được.
    acc, loi = _clean_account_ids(data.get("account_ids"))
    if loi:
        return None, loi
    tok = str(data.get("token") or "").strip()
    if tok:
        # Check the cap BEFORE the account is created, or a refused bot leaves a stray account behind.
        kenh_moi = _clean_kenh(data.get("channel"))
        tran = channels.max_accounts_per_bot(kenh_moi)
        if sum(1 for x in acc if (channel_accounts.get_account(x) or {}).get("channel") == kenh_moi) >= tran:
            nhan = channels.nhan_giao_dien(kenh_moi) or kenh_moi
            return None, localefmt.chu(f"Một bot trực tối đa {tran} tài khoản {nhan}. Bỏ bớt một tài khoản đã chọn "
                                       "hoặc dán token này cho bot khác.",
                                       f"One bot serves at most {tran} {nhan} accounts. Untick one or give this "
                                       "token to another bot.")
        aid, loi = channel_accounts.create_account({
            "channel": _clean_kenh(data.get("channel")), "token": tok,
            "label": data.get("account_label") or name,
            "external_id": data.get("bot_username"),
            "brain": brain,
        })
        if loi:
            return None, loi
        acc.append(aid)

    with _lock:
        d = _load()
        bot = {
            "id": "bot_" + uuid.uuid4().hex[:10],
            "slug": _slugify(name),
            "name": name,
            "icon": _clean_icon(data.get("icon")) or "headset",
            "enabled": False,
            "agent": {"brain": str(data.get("agent_brain") or "brain").strip() or "brain",
                      "slug": agent_slug},
            "brain": brain,
            "channel": _clean_kenh(data.get("channel")),
            "accounts": acc,
            "bot_username": str(data.get("bot_username") or "").strip().lstrip("@"),
            "groups": _clean_groups(data.get("groups")),
            "reply_when": (data.get("reply_when") if data.get("reply_when") in REPLY_WHEN else "mention"),
            "audience": (data.get("audience") if data.get("audience") in AUDIENCE else AUDIENCE_DEFAULT),
            "people": _clean_groups(data.get("people")),
            "reply_policy": __import__("chatbot_reply_policy").merge_config(None, data.get("reply_policy")),
            "nguon_tra_loi": (data.get("nguon_tra_loi") if data.get("nguon_tra_loi") in NGUON
                              else NGUON_DEFAULT),
            "muc_quyen": _clean_muc(data.get("muc_quyen")) or MUC_QUYEN_DEFAULT,
            "ngon_ngu": _clean_ngon_ngu(data.get("ngon_ngu")),
            "gio_truc": gio_truc,
            # None = not set by the owner (channel default, old group behaviour); see `clean_nhuong_tay`.
            "nhuong_tay_phut": clean_nhuong_tay(data.get("nhuong_tay_phut")),
            # None = not set: the default gap between two owner bells of one chat (see `clean_bell_gap`).
            "bell_gap_min": clean_bell_gap(data.get("bell_gap_min")),
            "ngoai_le": ngoai_le,
            # Tự nhận lời mời kết bạn và đọc lời giới thiệu (0.172.0, chỉ Zalo cá nhân). Mặc định TẮT: nhận kết bạn
            # là hành động ra ngoài dưới tên chủ, chỉ bật khi chủ chọn.
            "nhan_ket_ban": clean_bat(data.get("nhan_ket_ban")),
            # "Đang soạn tin" in groups once the bot decided to answer (personal Zalo, 09/11/2026). Default ON.
            "group_typing": group_typing_on(data),
            # Hard question in a private chat: stay quiet and ring the owner (issue #1864). None = old rule.
            "escalate_private": clean_escalate_private(data.get("escalate_private")),
            # Out of quota: answer on the next model of the Models order (issue #1996). Default off.
            "quota_fallback": clean_bat(data.get("quota_fallback")),
            # Seconds to wait for a customer to finish typing in a private chat, every channel (issue #1873).
            "quiet_wait_s": clean_quiet_wait(data.get("quiet_wait_s")),
            # Random reply time in seconds, [min, max] (2026-12-04). None = not set: 3 to 10 (`reply_delay_of`).
            "reply_delay_s": clean_reply_delay(data.get("reply_delay_s")),
            # Zalo chat labels the bot stays out of (0.281.0, personal Zalo only), e.g. family and friends.
            "pancake_only_labels": clean_skip_labels(data.get("pancake_only_labels")),
            "skip_labels": clean_skip_labels(data.get("skip_labels")),
            "handoff_to": str(data.get("handoff_to") or "").strip(),
            "created_at": _now(),
            "updated_at": _now(),
        }
        if isinstance(data.get(made_by.KEY), dict):
            bot[made_by.KEY] = dict(data[made_by.KEY])
        d["bots"].append(bot)
        _save(d)
    _nhan_brain_cho_tk(bot, account_ids_of(bot))
    try:
        # A brain copied from another machine may hold what a bot with this slug learned there: import it now, before
        # the judge writes anything of its own (see learned_mirror).
        import learned_mirror
        learned_mirror.on_bot_created(bot)
    except Exception:      # noqa: BLE001 - the mirror must not fail bot creation
        pass
    return bot["id"], ""


def _nhan_brain_cho_tk(bot: dict, just_added=()) -> None:
    """Tài khoản bot này giữ mà CHƯA có brain chủ thì nhận brain của bot (0.62.4).

    Tab Tài khoản bot lọc theo brain, nên một tài khoản không chủ là một thẻ lơ lửng hiện ở
    mọi brain. Gắn bot vào chính là lúc biết được nó thuộc về đâu. Kênh đã có chủ thì giữ chủ,
    trừ kênh trong `just_added`: người dùng vừa tick nó vào bot (form bot hiện kênh của mọi brain
    từ 27/11/2026), nên nó sang brain của bot, để hộp thư của brain đó không giấu chat bot đang trả lời.
    """
    br = str((bot or {}).get("brain") or "").strip()
    if not br:
        return
    moi = set(just_added or ())
    for aid in account_ids_of(bot or {}):
        try:
            channel_accounts.nhan_brain(aid, br, take_over=aid in moi)
        except Exception:      # noqa: BLE001 - kho tài khoản hỏng không được làm hỏng lưu bot
            pass


# Trường giao diện được phép sửa. Danh sách TRẮNG chứ không phải "nhận hết trừ vài cái":
# thêm trường mới vào bản ghi mà quên loại khỏi danh sách đen là mở một đường ghi không ai ngờ.
# `rate_limit` (trần câu trả lời mỗi người mỗi giờ) bị gỡ ở 0.85.4: bản ghi cũ còn khoá đó thì cứ để nguyên,
# không ai đọc nó nữa, và patch gửi khoá đó tới thì bị bỏ qua như mọi khoá lạ.
_PATCHABLE = ("name", "icon", "groups", "people", "audience", "reply_when", "handoff_to",
              "agent_slug", "agent_brain", "brain", "bot_username", "token", "enabled",
              "nguon_tra_loi", "muc_quyen", "ngon_ngu", "account_ids", "reply_policy", "gio_truc",
              "nhuong_tay_phut", "ngoai_le", "nhan_ket_ban", "skip_labels", "pancake_only_labels", "blocked",
              "group_typing", "bell_gap_min", "escalate_private", "quiet_wait_s", "quota_fallback",
              "reply_delay_s")
# `channel` CỐ Ý đứng ngoài danh sách trắng. Đổi kênh của một bot đã tạo là đổi sang một CON
# BOT KHÁC: token khác, danh tính khác, khách khác, và cả đống id nhóm đang lưu lập tức vô
# nghĩa. Cho sửa tại chỗ thì bản ghi còn nguyên tên và lịch sử của con cũ trong khi nó đã là
# con khác. Muốn kênh khác thì tạo bot mới - giao diện cũng khoá đúng như vậy.


def update_bot(bot_id: str, patch: dict) -> tuple[bool, str]:
    # Cùng rào với lúc tạo, và đây mới là đường hay đi hơn: bot sống nhiều tháng ở mức chỉ đọc
    # rồi một hôm được nâng lên. Thiếu rào ở đây thì cả cái gate lúc tạo thành trang trí.
    if "muc_quyen" in patch and can_xac_nhan(patch.get("muc_quyen"), patch.get("xac_nhan_rui_ro")):
        return False, _loi(LOI_CHUA_XAC_NHAN)
    if "audience" in patch and can_xac_nhan_doi_tuong(
            patch.get("audience"), patch.get("xac_nhan_rui_ro"),
            (get_bot(bot_id) or {}).get("audience")):
        return False, _loi(LOI_CHUA_XAC_NHAN_DOI_TUONG)
    # Slug Agent hỏng thì TỪ CHỐI cả bản vá, đừng lặng lẽ bỏ qua một trường. Bỏ qua nghĩa là
    # form Sửa báo "đã lưu" trong khi bot vẫn trỏ về Agent cũ, và chủ chỉ biết khi khách nhận
    # được câu trả lời của một vai mà mình tưởng đã đổi.
    if "agent_slug" in patch:
        s = str(patch.get("agent_slug") or "").strip()
        if not s:
            return False, _loi(LOI_THIEU_AGENT)
        if not _agent_slug_ok(s):
            return False, _loi(LOI_SLUG_AGENT)
    # Giờ trực hỏng thì TỪ CHỐI cả bản vá (cùng lý do với slug Agent): bỏ qua lặng lẽ là form báo "đã lưu"
    # trong khi bot vẫn trả lời lúc nửa đêm.
    gio_moi = None
    if "gio_truc" in patch:
        gio_moi, loi = parse_gio_truc(patch.get("gio_truc"))
        if loi:
            return False, loi
    ngoai_le_moi = None
    if "ngoai_le" in patch:
        ngoai_le_moi, loi = parse_ngoai_le(patch.get("ngoai_le"))
        if loi:
            return False, loi
        if can_xac_nhan_ngoai_le(ngoai_le_moi, (get_bot(bot_id) or {}).get("ngoai_le"), patch.get("xac_nhan_ngoai_le")):
            return False, _loi(LOI_CHUA_XAC_NHAN_NGOAI_LE)
    acc_moi, just_added = None, []
    if "account_ids" in patch:
        acc_moi, loi = _clean_account_ids(patch.get("account_ids"), exclude_bot=bot_id)
        if loi:
            return False, loi
    with _lock:
        d = _load()
        for b in d["bots"]:
            if b.get("id") != bot_id:
                continue
            if acc_moi is not None:
                cu = set(account_ids_of(b))
                just_added = [a for a in acc_moi if a not in cu]
                b["accounts"] = acc_moi
            for k in _PATCHABLE:
                if k not in patch:
                    continue
                v = patch[k]
                if k == "name":
                    nv = _clean_name(v)
                    old_name = str(b.get("name") or "").strip()
                    # The bot form moves a bot to another partner with that partner's name (2026-12-04). The old name
                    # stays a call name: Zalo group tags and the reply judge's name calls match names, and "@<old
                    # name>" must keep reaching the bot. Added here from the stored record, never from the form's copy
                    # of the call names, so the form cannot overwrite what was set elsewhere since it opened.
                    if (nv and old_name and nv.casefold() != old_name.casefold()
                            and str(patch.get("old_name_as_alias") or "").strip() in ("1", "true", "on")):
                        rp_mod = __import__("chatbot_reply_policy")
                        had = list(rp_mod.normalize_config(b.get("reply_policy")).get("aliases") or [])
                        if not any(str(a).casefold() == old_name.casefold() for a in had):
                            b["reply_policy"] = rp_mod.merge_config(b.get("reply_policy"), {"aliases": had + [old_name]})
                    if nv:
                        b["name"] = nv
                elif k == "icon":
                    b["icon"] = _clean_icon(v) or b.get("icon") or "headset"
                elif k == "groups":
                    b["groups"] = _clean_groups(v)
                elif k == "people":
                    b["people"] = _clean_groups(v)
                elif k == "blocked":
                    b["blocked"] = _clean_groups(v)
                elif k == "audience":
                    # Giá trị lạ thì GIỮ giá trị cũ (cùng luật với muc_quyen): rơi về mặc định là mở
                    # rộng hay thu hẹp im lặng, và chủ không biết bot đang nói chuyện với ai.
                    if v in AUDIENCE:
                        b["audience"] = v
                elif k == "reply_when":
                    if v in REPLY_WHEN:
                        b["reply_when"] = v
                elif k == "reply_policy":
                    # Gộp từng khoá, giá trị lạ giữ nguyên giá trị cũ (xem `merge_config`).
                    b["reply_policy"] = __import__("chatbot_reply_policy").merge_config(b.get("reply_policy"), v)
                elif k == "nguon_tra_loi":
                    if v in NGUON:
                        b["nguon_tra_loi"] = v
                elif k == "muc_quyen":
                    # Giá trị lạ thì GIỮ NGUYÊN mức cũ, không rơi về mặc định: bot đang ở
                    # "Toàn quyền" mà một bản vá gõ sai chữ lại hạ nó xuống chỉ đọc thì chủ
                    # tưởng bot vẫn làm việc, còn nó thì im lặng từ chối mọi tool.
                    nv = _clean_muc(v)
                    if nv:
                        b["muc_quyen"] = nv
                elif k == "ngon_ngu":
                    b["ngon_ngu"] = _clean_ngon_ngu(v)
                elif k == "gio_truc":
                    b["gio_truc"] = gio_moi      # đã kiểm ở đầu hàm
                elif k == "nhuong_tay_phut":
                    # A blank value clears the setting (back to the channel default). Giá trị lạ thì GIỮ giá trị cũ, như
                    # muc_quyen: rơi về mặc định là bật lại cái nhường chủ đã tắt.
                    if str(v if v is not None else "").strip() == "":
                        b["nhuong_tay_phut"] = None
                    else:
                        n = clean_nhuong_tay(v)
                        if n is not None:
                            b["nhuong_tay_phut"] = n
                elif k == "bell_gap_min":
                    # Blank clears it (back to the default); an unreadable value keeps the old one, like nhuong_tay_phut.
                    if str(v if v is not None else "").strip() == "":
                        b["bell_gap_min"] = None
                    else:
                        n = clean_bell_gap(v)
                        if n is not None:
                            b["bell_gap_min"] = n
                elif k == "ngoai_le":
                    b["ngoai_le"] = ngoai_le_moi     # checked at the top, risk gate included
                elif k == "nhan_ket_ban":
                    b["nhan_ket_ban"] = clean_bat(v)
                elif k == "group_typing":
                    b["group_typing"] = group_typing_on({"group_typing": v})
                elif k == "escalate_private":
                    b["escalate_private"] = clean_escalate_private(v)
                elif k == "quota_fallback":
                    b["quota_fallback"] = clean_bat(v)
                elif k == "quiet_wait_s":
                    # Blank clears it (the default); an unreadable value keeps the old one, like bell_gap_min.
                    if str(v if v is not None else "").strip() == "":
                        b["quiet_wait_s"] = None
                    else:
                        n = clean_quiet_wait(v)
                        if n is not None:
                            b["quiet_wait_s"] = n
                elif k == "reply_delay_s":
                    # Blank clears it (the default 3 to 10); an unreadable range keeps the old one, like quiet_wait_s.
                    if v is None or (isinstance(v, str) and not v.strip()):
                        b["reply_delay_s"] = None
                    else:
                        r = clean_reply_delay(v)
                        if r is not None:
                            b["reply_delay_s"] = r
                elif k in ("skip_labels", "pancake_only_labels"):
                    b[k] = clean_skip_labels(v)
                elif k == "handoff_to":
                    b["handoff_to"] = str(v or "").strip()
                elif k == "agent_slug":
                    # Đã kiểm ở đầu hàm, tới đây chắc chắn hợp lệ.
                    b.setdefault("agent", {})["slug"] = str(v).strip()
                elif k == "agent_brain":
                    b.setdefault("agent", {})["brain"] = str(v or "brain").strip() or "brain"
                elif k == "brain":
                    if str(v or "").strip():
                        b["brain"] = str(v).strip()
                elif k == "bot_username":
                    b["bot_username"] = str(v or "").strip().lstrip("@")
                    # Tên tài khoản là của TÀI KHOẢN; bot chỉ giữ một bản chép để hiện.
                    if b.get("accounts") and b["bot_username"]:
                        channel_accounts.update_account(b["accounts"][0],
                                                        {"external_id": b["bot_username"]})
                elif k == "token":
                    # Dán token mới: thay token của tài khoản đầu tiên cùng kênh; bot chưa có
                    # tài khoản nào thì tạo mới. Kênh lấy từ bản ghi (không đổi kênh tại chỗ).
                    tok = str(v or "").strip()
                    if tok:
                        kenh = _clean_kenh(b.get("channel"))
                        dich = None
                        for aid in b.get("accounts") or []:
                            a = channel_accounts.get_account(aid)
                            if a and a.get("channel") == kenh:
                                dich = aid
                                break
                        if dich:
                            channel_accounts.update_account(dich, {
                                "token": tok, "external_id": patch.get("bot_username") or ""})
                        else:
                            aid, loi = channel_accounts.create_account({
                                "channel": kenh, "token": tok, "label": b.get("name"),
                                "external_id": patch.get("bot_username") or b.get("bot_username")})
                            if loi:
                                return False, loi
                            b.setdefault("accounts", []).append(aid)
                elif k == "enabled":
                    b["enabled"] = bool(v) and _co_token(b)
            b["updated_at"] = _now()
            _save(d)
            _da_luu = dict(b)
            break
        else:
            return False, LOI_KHONG_CO_BOT
    # Ngoài khoá: `nhan_brain` tự lấy khoá của kho tài khoản, gọi trong `with _lock` ở đây là
    # giữ hai khoá lồng nhau không cần thiết.
    _nhan_brain_cho_tk(_da_luu, just_added)
    return True, ""


def set_enabled(bot_id: str, on: bool) -> tuple[bool, str]:
    """Bật/tắt. Bật mà chưa có token thì TỪ CHỐI kèm lý do, chứ không bật rồi để nó chết lặng
    lẽ trong bộ giám sát - đó đúng là kiểu hỏng mà cả tính năng này đang cố tránh."""
    with _lock:
        d = _load()
        for b in d["bots"]:
            if b.get("id") != bot_id:
                continue
            if on and not _co_token(b):
                kn = channels.nhan(_clean_kenh(b.get('channel')))
                return False, localefmt.chu(f"Chưa có token {kn} cho bot này", f"This bot has no {kn} token yet")
            b["enabled"] = bool(on)
            b["updated_at"] = _now()
            _save(d)
            return True, ""
    return False, LOI_KHONG_CO_BOT


def delete_bot(bot_id: str) -> tuple[bool, str]:
    """Xoá bản ghi bot. KHÔNG đụng tới brain và Agent của nó.

    Cùng lý do với xoá Project không xoá hội thoại (0.18.0): người dùng không đoán được hậu
    quả thì đừng bắt họ gánh. Brain có thể chứa cả tháng tri thức chủ tự soạn; Agent có thể
    đang được bot khác hoặc workflow dùng. Muốn xoá thì xoá ở trang của chúng.
    """
    with _lock:
        d = _load()
        gone = [b for b in d["bots"] if b.get("id") == bot_id]
        d["bots"] = [b for b in d["bots"] if b.get("id") != bot_id]
        if not gone:
            return False, LOI_KHONG_CO_BOT
        _save(d)
    _xoa_du_lieu_phan_xu(bot_id)
    _remove_learned_mirror(gone[0])
    return True, ""


def _remove_learned_mirror(bot: dict) -> None:
    """Deleting a bot also removes what it learned from its brain folder (`Javis/learned/bots/<slug>*.json`)."""
    try:
        import learned_mirror
        learned_mirror.remove_bot(bot)
    except Exception:      # noqa: BLE001 - cleaning the mirror must not fail the delete
        pass


def _xoa_du_lieu_phan_xu(bot_id: str) -> None:
    """Xoá bot thì xoá sạch mọi thứ bộ phán xử đã học về bot đó (nội dung chat khách). Chỉ đụng kho khi nó
    đã tồn tại: bot chưa từng bật bộ phán xử không được làm sinh ra một file rỗng."""
    try:
        import chatbot_reply_policy_store as _rps
        if _rps.db_path().exists():
            _rps.delete_bot(bot_id)
    except Exception:      # noqa: BLE001 - dọn hỏng không được làm hỏng việc xoá bot
        pass


def bots_using_agent(brain: str, slug: str) -> List[Dict[str, Any]]:
    """Bot nào đang trỏ vào Agent này. Dùng để CHẶN xoá Agent còn bot dùng, thay vì để bot
    thành mồ côi rồi im lặng trả lời sai."""
    out = []
    for b in list_bots():
        a = b.get("agent") or {}
        if brain_ident.same_brain(a.get("brain"), brain) and str(a.get("slug")) == str(slug):
            out.append(b)
    return out
