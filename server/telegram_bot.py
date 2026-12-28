"""
Telegram bot cho Javis - long-polling getUpdates, whitelist theo chat_id (MỘT hoặc NHIỀU ID).
- Trả lời chạy ở BACKGROUND task → vẫn nhận /stop giữa chừng.
- Lệnh /...: command_fn(cmd, arg, chat, meta) -> {"reply": str} | {"ask": str} | None
  (chat = chat_id người gõ → /reset //stop /retry chỉ tác động PHIÊN của họ).
- answer_fn(text, meta) nhận thêm META KÊNH (chat/user/loại chat) để engine biết
  mình đang trả lời qua đâu (port ý tưởng gateway hermes-agent), và có thể trả
  dict {"text":..., "files":[...]} để bot gửi file đính kèm sau câu trả lời.
- Gửi tin: thử MarkdownV2 (đậm/nghiêng/code hiện đẹp) → hỏng thì gửi lại plain
  (mirror vòng (True, False) trong telegram adapter của hermes).
- Nhận file/ảnh từ user: tự tải về download_dir rồi đưa đường dẫn vào tin nhắn.
- Nhận TIN THOẠI: stt_fn(bytes, tên) -> dict (xem server/stt.py, Whisper qua Groq) → nghe
  thành chữ rồi chạy như câu user gõ tay. Không có stt_fn / chưa đấu key Groq thì trả lời là
  cần dán API key Groq ở trang Models mới ra lệnh bằng ghi âm được.
- precheck_fn(text, meta) -> None|{"reply":...}: chặn một tin TRƯỚC khi tốn lượt (bot chuyên
  trách dùng để không mở miệng trong nhóm chưa được cho phép).
- event_fn(loai, thong_tin): tin DỊCH VỤ của nhóm (bot vào nhóm / bị đá / nhóm nâng cấp lên
  siêu nhóm và đổi id). Telegram gửi mấy tin này bất kể chế độ riêng tư.
Decoupled: main.py cấp answer_fn (1 lượt chat) + command_fn (xử lý lệnh).

Audit of 2026-11-20 (parity with Slack, WhatsApp and Messenger):
  - Forum topics: an answer goes back into the TOPIC it was asked in (`message_thread_id`), carried by the turn's
    own meta so a message in another topic meanwhile cannot redirect it. Before, every answer landed in General.
  - In a group the answer quotes the message it answers (`reply_parameters`), so a busy group can tell which
    question it belongs to. Private chats are unchanged.
  - An album (several photos sent at once) is ONE turn: its parts are gathered for `ALBUM_WAIT` seconds. Before,
    the first photo started a turn alone and the rest were answered in a second one.
  - Location, venue, shared contact, sticker and poll reach the bot as text instead of being dropped.
  - A customer's VIDEO (up to the 20MB the Bot API lets a bot download) is saved in the bot's brain and watched
    through `meta["video_path"]` (frames, plus speech with a key), like Zalo and Messenger videos.
  - HTTP 429 waits the `retry_after` Telegram asks for and sends again; long answers split at paragraph breaks;
    an .mp4 goes out as a playable video.
  - A Javis voice note (attachments/voice/*.mp3) goes out as a real voice message: re-encoded to Ogg Opus
    and sent with sendVoice, so Telegram draws the waveform and the speed button (2026-12-08).
"""
import asyncio
import re
import sys
import time
from pathlib import Path

import httpx

import bot_delivery
import bot_split
import stt
import localefmt
import voice_note
from bot_gateway import HangLuot, dong_vet, ten_tool, trace_wanted


def parse_chat_ids(raw):
    """Chuẩn hoá whitelist chat_id: nhận chuỗi 'id1, id2 id3' (phẩy/chấm phẩy/khoảng trắng)
    hoặc list → trả list str đã strip, bỏ trùng, giữ thứ tự. ID nhóm Telegram là số ÂM nên
    không ép kiểu/không lọc dấu '-'.

    What an EMPTY list means is up to the bot, not this parser: a bot built with
    `listed_only=True` (the owner's bot, 2026-12-15) admits nobody, a customer bot admits
    everyone (see `TelegramBot.__init__`)."""
    if raw is None:
        return []
    items = raw if isinstance(raw, (list, tuple)) else re.split(r"[,;\s]+", str(raw))
    out = []
    for x in items:
        x = str(x).strip()
        if x and x not in out:
            out.append(x)
    return out


TG_API = "https://api.telegram.org/bot{token}/{method}"
TG_TEXT_MAX = 4096   # Telegram's limit for one message text

# Lệnh hiện trong menu Telegram (gõ "/" hoặc nút Menu). Tên chỉ a-z0-9_ (skill có dấu "-" gõ tay).
BOT_COMMANDS = [
    {"command": "help", "description": "Trợ giúp"},
    {"command": "status", "description": "Engine, model, vault, trạng thái"},
    {"command": "skills", "description": "Liệt kê skill có sẵn"},
    {"command": "notes", "description": "Lưu tin nhắn (kèm ảnh) vào Sources của brain"},
    {"command": "agents", "description": "Liệt kê agent + việc đang chạy"},
    # Pick the agent (partner) that answers this chat; `@<agent name> ...` does it for one message.
    {"command": "agent", "description": "Chọn cộng sự trả lời chat này (/agent off: về Javis)"},
    {"command": "workflows", "description": "Liệt kê workflow"},
    {"command": "model", "description": "Xem hoặc đổi model"},
    {"command": "brain", "description": "Xem hoặc đổi brain (vault) của phiên này"},
    {"command": "retry", "description": "Gửi lại câu hỏi gần nhất"},
    {"command": "usage", "description": "Token và chi phí đã dùng"},
    {"command": "tasks", "description": "Việc nền đang chạy hoặc xếp hàng"},
    {"command": "memory", "description": "Mục lục bộ nhớ dài hạn của brain"},
    {"command": "plan", "description": "Chỉ lập kế hoạch, chưa làm gì ra ngoài"},
    {"command": "stop", "description": "Dừng câu đang trả lời"},
    {"command": "reset", "description": "Bắt đầu hội thoại mới"},
    {"command": "cli", "description": "Engine Claude Code (MCP Javis + lệnh máy)"},
    {"command": "or", "description": "Engine OpenRouter (MCP Javis, không lệnh máy)"},
]

IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
# 0.202.0: audio goes as sendAudio so Telegram shows a player instead of a file. Javis's own voice notes go as
# voice messages first (sendVoice, see TelegramBot._send_voice) and fall back to sendAudio.
AUDIO_EXTS = {".mp3", ".m4a"}
MAX_DOC_MB = 50     # trần sendDocument của bot API
MAX_PHOTO_MB = 10   # trần sendPhoto
MAX_DOWNLOAD_MB = 20  # bot API chỉ cho TẢI VỀ file ≤ 20MB
VIDEO_EXTS = {".mp4", ".mov", ".m4v"}
MAX_VIDEO_MB = 50     # sendVideo
MAX_CHUNK = bot_split.CHANNELS["telegram"].max_len   # chars per message (4096 minus room for MarkdownV2 escapes)
ALBUM_WAIT = 1.5      # seconds to gather the parts of an album before answering it once
RETRY_429 = 2
RETRY_MAX_WAIT = 30

# ---- Chế độ "nói như người thật" (giau_trang_thai=True) ----
# Chủ repo gửi ảnh chụp một nhóm Telegram (2026-08-07): bot chuyên trách đang nói chuyện như
# một người, rồi giữa cuộc nói chuyện hiện ra "⏳ Đang xử lý câu trước. Gửi /stop để dừng rồi
# hỏi lại." trước mặt cả nhóm. Một câu như vậy là khai ngay đây là máy, và còn dạy người lạ
# một lệnh quản trị. Yêu cầu: "các phần trạng thái của Javis anh không muốn để lộ ra như vậy,
# anh muốn ẩn đi để như cảm giác người thật nói chứ ko phải bot."
#
# Ở chế độ này, thứ THAY THẾ tin trạng thái là chấm "đang nhập…" của chính Telegram - đúng thứ
# một người thật để lại khi họ đang gõ. Và tin nhắn tới lúc bot đang bận thì XẾP HÀNG rồi trả
# lời một thể, chứ không bị chặn: im lặng mà đánh rơi câu hỏi của khách còn tệ hơn cả tin
# trạng thái.
TYPING_MOI_GIAY = 4.0   # Telegram tắt chấm "đang nhập" sau ~5 giây, phải nhắc lại trước đó
# Hàng đợi lượt, luật /stop, cổng precheck và dòng vết công cụ nằm ở `bot_gateway`: chúng là
# luật hành vi của Javis, không phải chi tiết của Telegram, nên kênh Zalo dùng chung y hệt.

# Câu xin lỗi CŨ khi một lượt gãy ở chế độ người thật. Từ 15/10/2026 không kênh nào gửi nó nữa:
# chủ repo chốt trục trặc kỹ thuật là việc của chủ, khách không nhận gì (xem
# chatbot_runtime.CAU_LUOT_HONG). Giữ tên để mã cũ import không gãy.
CAU_LOI_NGUOI_THAT = ("Dạ em xin lỗi, chỗ này em đang trục trặc nên chưa trả lời ngay được ạ. "
                      "Anh chị nhắn lại giúp em một chút nữa nhé.")


def _im_khi_hong() -> dict:
    """Kết quả 'im lặng' cho một lượt gãy ở chế độ người thật: kênh thấy im_lang thì không gửi gì."""
    return {"text": "", "files": [], "im_lang": True}



# Dòng mở đầu khối tin thoại đã nghe thành chữ. Nằm ở `stt` vì kênh nào cũng dùng, và
# `_caption_command_text` (Zalo mượn luôn hàm này) phải nhận ra khối của MỌI kênh.
MARK_THOAI = stt.MARK_THOAI


def _caption_command_text(ingested, caption):
    """Text cuối cho tin CHỈ có đính kèm (ảnh/file/thoại). Nếu caption là LỆNH ('/...', vd
    '/notes ...') thì đưa LỆNH lên ĐẦU + dòng marker '[... đã tải về: path]' để _dispatch nhận
    đúng lệnh mà skill vẫn thấy đường dẫn file; caption thường hoặc rỗng thì giữ NGUYÊN ingested
    (hành vi cũ). Cần vì gửi ảnh + caption '/notes' trước đây bị chôn lệnh giữa text ingest nên
    không route được như lệnh - đúng ca dùng chính của /notes (chộp ảnh lưu vào Sources).
    _ingest_attachment ghép caption vào CUỐI marker, nên ở nhánh lệnh ta lấy lại dòng marker
    (dòng đầu, marker luôn 1 dòng) rồi đặt SAU lệnh.

    NGOẠI LỆ tin thoại: khối của nó là NHIỀU dòng (dòng dặn + câu đã nghe, câu nói dài thì
    xuống dòng thoải mái). Cắt lấy dòng đầu như file đính kèm là vứt luôn câu người ta vừa
    nói - im lặng, không lỗi. Nên khối thoại đi nguyên vẹn xuống sau lệnh."""
    cap = (caption or "").strip()
    ing = ingested or ""
    if cap.startswith("/") and ing:
        if ing.startswith(MARK_THOAI):
            return cap + "\n" + ing
        return cap + "\n" + ing.split("\n", 1)[0]
    return ing


# ---- Markdown thường → Telegram MarkdownV2 (port rút gọn từ hermes-agent
#      plugins/platforms/telegram/adapter.py:format_message) ----
_MDV2_ESC_RE = re.compile(r"([_*\[\]()~`>#+\-=|{}.!\\])")


def _esc_mdv2(s: str) -> str:
    return _MDV2_ESC_RE.sub(r"\\\1", s)


_PLACEHOLDER_RE = re.compile("(\x00\\d+\x00)")


def md_to_mdv2(text: str) -> str:
    """Bảo toàn code/link bằng placeholder, dịch heading/**bold** → MDV2, escape phần còn lại."""
    ph = {}
    idx = [0]
    code = {}       # placeholder of a piece of inline code -> its words

    def _stash(v):
        k = "\x00%d\x00" % idx[0]
        idx[0] += 1
        ph[k] = v
        return k

    def _code(m):
        k = _stash("`" + m.group(1).replace("\\", "\\\\").replace("`", "\\`") + "`")
        code[k] = m.group(1)
        return k

    def _bold(s):
        # Telegram allows no code inside bold: the bold stops before the code and starts again after it.
        return _stash("".join(x if x in code else ("*" + _esc_mdv2(x) + "*" if x.strip() else x)
                              for x in _PLACEHOLDER_RE.split(s) if x) if any(k in s for k in code)
                      else "*" + _esc_mdv2(s) + "*")

    t = (text or "").replace("\x00", "")
    # 1) code block ```...``` (escape \ và ` trong thân theo spec MDV2)
    def _fence(m):
        head = m.group(1) or ""
        body = (m.group(2) or "").replace("\\", "\\\\").replace("`", "\\`")
        return _stash("```" + head + "\n" + body + "```")
    t = re.sub(r"```([^\n`]*)\n?([\s\S]*?)```", _fence, t)
    # 2) inline code
    t = re.sub(r"`([^`\n]+)`", _code, t)
    # 2b) #2470: a markdown table, a [[wikilink]] and a link to a file inside the brain have no MarkdownV2 form and
    #     used to arrive as literal pipes and brackets. A table row becomes a "label: value" line, the other two
    #     keep only their label.
    t = _tables_to_lines(t)
    t = re.sub(r"\[\[([^\[\]\n|]+)(?:\|([^\[\]\n]+))?\]\]",
               lambda m: (m.group(2) or m.group(1).split("#")[0].rsplit("/", 1)[-1] or m.group(1)).strip(), t)
    t = re.sub(r"!?\[([^\]\n]+)\]\((?!https?://)[^()\s]+\)", lambda m: m.group(1), t)
    # 3) link [text](url) - trong URL chỉ cần escape ')' và '\'; cho phép 1 tầng
    #    ngoặc lồng trong URL (kiểu wikipedia .../Python_(language)). Code in the label keeps its words only: Telegram
    #    allows no code inside a link either.
    def _words(s):
        return _PLACEHOLDER_RE.sub(lambda m: code.get(m.group(0), m.group(0)), s)
    t = re.sub(r"!?\[([^\]\n]+)\]\((https?://(?:[^()\s]|\([^()\s]*\))+)\)",
               lambda m: _stash("[" + _esc_mdv2(_words(m.group(1))) + "](" +
                                _words(m.group(2)).replace("\\", "\\\\").replace(")", "\\)") + ")"), t)
    # 4) heading → đậm
    t = re.sub(r"^#{1,6}\s+(.+?)\s*$",
               lambda m: _bold(m.group(1).replace("**", "")), t, flags=re.M)
    # 5) **đậm**
    t = re.sub(r"\*\*([^*\n]+)\*\*", lambda m: _bold(m.group(1)), t)
    # 6) escape toàn bộ phần còn lại rồi trả placeholder về chỗ cũ. Newest first: a bold part stored late holds the
    #    placeholder of the code or link stored before it, and the other way round that number stayed in the message
    #    instead of the words (issue #2849).
    t = _esc_mdv2(t)
    for k in reversed(ph):
        t = t.replace(k, ph[k])
    return t


_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def _table_cells(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _tables_to_lines(text: str) -> str:
    """A markdown table (header row, `|---|` row, body rows) as one line per body row: `- first: h2 v2; h3 v3`.
    Telegram draws no tables, and a phone screen cannot fit a wide one anyway."""
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        if ("|" in lines[i] and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1])
                and "|" in lines[i + 1]):
            head = _table_cells(lines[i])
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                cells = _table_cells(lines[i])
                first = cells[0] if cells else ""
                rest = [(head[k] if k < len(head) else "", v) for k, v in enumerate(cells) if k and v]
                if len(head) == 2 and len(rest) == 1:
                    out.append(f"- {first}: {rest[0][1]}")
                else:
                    tail = "; ".join(f"{h}: {v}" if h else v for h, v in rest)
                    out.append(f"- {first}: {tail}" if tail else f"- {first}")
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def _chunks(text: str, size: int = MAX_CHUNK) -> list:
    """Split at a paragraph, else a line, else a space, so a chunk never ends mid-word or mid-markup (a cut through
    `**bold**` made that chunk fail MarkdownV2 and go out as plain text)."""
    text = str(text or "")
    if len(text) <= size:
        return [text]
    out = []
    while len(text) > size:
        cut = text.rfind("\n\n", 0, size)
        if cut < size // 2:
            cut = text.rfind("\n", 0, size)
        if cut < size // 2:
            cut = text.rfind(" ", 0, size)
        if cut < size // 2:
            cut = size
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text.strip():
        out.append(text)
    return out


def _parse_failed(r, d: dict) -> bool:
    """Telegram refused the MarkdownV2 text itself (HTTP 400), so the same chunk may still go as plain text. Any other
    refusal (blocked bot, unknown chat, 429 after the waits) would fail the plain try the same way."""
    code = int(d.get("error_code") or getattr(r, "status_code", 0) or 0)
    return code == 400


async def send_chunks(post, chat, text, *, reply_markup=None, max_parts=0, more_note="") -> tuple:
    """Send `text` to one chat the way a chat reply goes (#2470): split into chunks that fit, each one MarkdownV2 first,
    the same chunk as plain text when Telegram cannot parse it, `reply_markup` on the last chunk only. Returns
    (ok, error); ok means every chunk arrived.

    `post(method, json=...)` is the caller's Bot API call (TelegramBot._post, or the token-only one in send_message).
    `max_parts` > 0 caps how many messages one report becomes; the last kept part then ends with `more_note`."""
    text = str(text or "").strip()
    if not text:
        return False, "empty message"
    chunks = _chunks(text)
    if max_parts and len(chunks) > max_parts:
        chunks = chunks[:max_parts]
        if more_note:
            chunks[-1] = chunks[-1].rstrip() + "\n\n" + more_note
    err = ""
    for idx, chunk in enumerate(chunks):
        base = {"chat_id": chat, "text": chunk}
        if reply_markup is not None and idx == len(chunks) - 1:
            base["reply_markup"] = reply_markup
        sent = False
        for use_md in (True, False):
            payload = dict(base)
            if use_md:
                payload["text"] = md_to_mdv2(chunk)
                payload["parse_mode"] = "MarkdownV2"
            try:
                r = await post("sendMessage", json=payload)
                d = r.json() if r.content else {}
            except Exception as e:
                return False, f"{type(e).__name__}: {e}"
            if d.get("ok"):
                sent = True
                break
            err = str(d.get("description") or f"HTTP {r.status_code}")[:200]
            if use_md and not _parse_failed(r, d):
                break
        if not sent:
            return False, err or "Telegram refused the message"
    return True, ""


async def send_message(token, chat, text, *, reply_markup=None, max_parts=0, more_note="") -> tuple:
    """`send_chunks` for a caller that holds only the bot token (owner reports, reminders, background results), not a
    running TelegramBot. Waits out HTTP 429 like TelegramBot._post."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        async def post(method, **kwargs):
            r = None
            for attempt in range(RETRY_429 + 1):
                r = await client.post(TG_API.format(token=token, method=method), **kwargs)
                if getattr(r, "status_code", 200) != 429 or attempt == RETRY_429:
                    return r
                try:
                    wait = int(((r.json() or {}).get("parameters") or {}).get("retry_after") or 1)
                except Exception:
                    wait = 1
                await asyncio.sleep(max(1, min(wait, RETRY_MAX_WAIT)))
            return r
        return await send_chunks(post, chat, text, reply_markup=reply_markup, max_parts=max_parts,
                                 more_note=more_note)


def other_text(msg: dict):
    """Messages with neither text nor a file (2026-11-20): before, they returned None and the turn was dropped in
    silence, so a customer sharing their delivery address or phone number got no answer at all."""
    loc = msg.get("location") or {}
    venue = msg.get("venue") or {}
    if venue:
        loc = venue.get("location") or loc
        place = " - ".join(x for x in (str(venue.get("title") or ""), str(venue.get("address") or "")) if x)
        return f"[location: {loc.get('latitude')}, {loc.get('longitude')} {place}]".replace(" ]", "]")
    if loc:
        return f"[location: {loc.get('latitude')}, {loc.get('longitude')}]"
    c = msg.get("contact") or {}
    if c:
        name = " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x)
        return localefmt.chu(f"[Người dùng gửi danh bạ: {name}: {c.get('phone_number') or ''}]",
                             f"[The user shared a contact: {name}: {c.get('phone_number') or ''}]")
    st = msg.get("sticker") or {}
    if st:
        return localefmt.chu(f"[Người dùng gửi một sticker {st.get('emoji') or ''}]".replace(" ]", "]"),
                             f"[The user sent a sticker {st.get('emoji') or ''}]".replace(" ]", "]"))
    poll = msg.get("poll") or {}
    if poll:
        opts = "; ".join(str(o.get("text") or "") for o in (poll.get("options") or []))
        return localefmt.chu(f"[Người dùng tạo bình chọn: {poll.get('question') or ''} ({opts})]",
                             f"[The user posted a poll: {poll.get('question') or ''} ({opts})]")
    return None


def _refusal(r) -> str:
    """What Telegram said when it refused a call, "HTTP 400" when it said nothing."""
    try:
        said = str((r.json() or {}).get("description") or "")
    except Exception:  # noqa: BLE001 - not JSON
        said = ""
    return said[:200] or f"HTTP {r.status_code}"


def _where(payload: dict, thread_id=None, reply_to=None) -> dict:
    """Add the forum topic and the quoted message to a send payload (both optional)."""
    if thread_id:
        payload["message_thread_id"] = thread_id
    if reply_to:
        payload["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
    return payload


class TelegramBot(HangLuot):
    REPORTS_DELIVERY = True         # `_send` and the file sends call `bot_delivery.note`

    def __init__(self, token, chat_id, answer_fn, command_fn=None, callback_fn=None,
                 download_dir=None, commands=None, precheck_fn=None, event_fn=None,
                 giau_trang_thai=False, stt_fn=None, listed_only=False, stranger_fn=None, member_fn=None):
        self.token = token
        # Who an EMPTY whitelist admits. False (customer bots, channels/telegram.py): everyone, since a shop bot
        # answers whoever writes. True (the owner's bot, 2026-12-15): nobody. The owner's bot runs OWNER turns with
        # full access, so before this an owner who left the box empty had handed shell, files and MCP to anyone who
        # found the bot's name.
        self.listed_only = bool(listed_only)
        # A chat that is not allowed: sync (meta) -> str, the reply it gets ("" = say nothing). The owner's bot
        # queues the chat for a pairing code here. None: the fixed refusal below.
        self.stranger_fn = stranger_fn
        # D6 (2026-12-16): sync (chat) -> bool, a chat not on the list that an account linked to itself. It passes,
        # text only: nothing it sends is downloaded (the download folder is the owner's brain), and the answer and
        # command functions see it is an account's chat and run it as that account.
        self.member_fn = member_fn
        # Giấu MỌI tin trạng thái/kỹ thuật của Javis, để cuộc trò chuyện đọc như người thật.
        # Bot của CHỦ để False (chủ cần thấy "đang gọi công cụ…", cần lệnh /stop); bot chuyên
        # trách nói với khách thì True. Xem khối chú thích ở đầu file.
        self.giau_trang_thai = bool(giau_trang_thai)
        # chat_id nhận chuỗi "id1,id2" hoặc list → whitelist NHIỀU người dùng chung 1 bot.
        self.chat_ids = parse_chat_ids(chat_id)
        # Menu lệnh đẩy lên Telegram. Mặc định là menu của CHỦ; bot chuyên trách truyền menu
        # riêng vào đây. Trước đây ghim cứng BOT_COMMANDS nên bot chăm sóc khách hiện cho
        # khách thấy "/brain - Xem hoặc đổi brain (vault) của phiên này" - khai ra cả một tập
        # lệnh quản trị mà chính nó từ chối chạy.
        self.commands = BOT_COMMANDS if commands is None else list(commands)
        self.answer_fn = answer_fn          # async (text, meta, progress) -> str | {"text":..., "files":[...]}; progress(txt) = báo trạng thái trung gian
        self.command_fn = command_fn        # async (cmd, arg, chat, meta) -> dict|None
        self.callback_fn = callback_fn      # async (data, chat) -> dict|None (bấm nút inline; chat = ai bấm)
        # Chốt chặn TRƯỚC khi tốn một lượt: sync (text, meta) -> None|dict. CHỈ `None` là chạy
        # tiếp; MỌI dict đều bỏ lượt, kể cả `{}` (chặn mà không nói gì). Đừng đổi thành kiểm
        # tra truthy: `{}` falsy nên lượt sẽ chạy tiếp, và đó đúng là con bọ đã sống ở đây.
        # `reply` trong dict (nếu có) được gửi thẳng như một câu nói thường.
        #
        # Vì sao chặn ở ĐÂY chứ không để answer_fn trả chuỗi rỗng: `_handle_turn` gửi tin
        # "🤔 đang xử lý…" NGAY trước khi gọi answer_fn, nên bot từ chối một tin trong nhóm lạ
        # vẫn kịp nhấp nháy một tin rồi xoá, và cuối cùng gửi "(không có nội dung)" vào mặt
        # người ngoài. Im lặng phải là im lặng thật, quyết ngay từ lúc chưa gửi gì.
        self.precheck_fn = precheck_fn
        # Tin DỊCH VỤ của nhóm: async (loai, thong_tin) -> None. Xem `_bao_su_kien`.
        self.event_fn = event_fn
        self.download_dir = download_dir    # str | callable(chat) -> str: nơi lưu file user gửi lên
        # Nghe tin thoại: async (bytes, tên file) -> dict như `stt.groq_nghe`. None = chưa đấu
        # (gửi tin thoại sẽ được trả lời là cần dán API key Groq ở trang Models). Nhận qua tham
        # số chứ không tự đọc settings: module này cố ý không biết gì về config của Javis.
        self.stt_fn = stt_fn
        self._task = None
        # ĐA PHIÊN: mỗi chat_id có lượt trả lời RIÊNG → các tài khoản chạy song song,
        # cùng 1 tài khoản vẫn tuần tự (1 lượt/lúc). Map chat_id(str) -> asyncio.Task.
        self._current = {}
        # Tin đến trong lúc chat đó đang bận, chờ trả lời xong lượt trước rồi gộp làm một lượt.
        # Human mode merges them here. Owner mode (0.213.0) hands them to the running turn first
        # (bot_gateway._steer); whatever that turn never read lands here too, for the next turn.
        # chat_id(str) -> {"texts": [str], "meta": dict}
        self._cho = {}
        self._stop = False
        self.offset = 0
        self.status = "off"      # off | starting | polling | conflict | error | stopped
        self.last_error = ""
        # Danh tính của CHÍNH con bot này, lấy bằng getMe lúc khởi động. Cần để biết một tin
        # trong nhóm có nhắc tên nó hay reply vào nó không - xem _build_meta.
        self.bot_id = 0
        self.bot_username = ""
        self.bot_name = ""        # the bot's shown name (getMe first_name), for an account's link screen (D6)
        # Chế độ riêng tư của Telegram, đọc từ getMe (`can_read_all_group_messages`). True =
        # ĐÃ TẮT riêng tư ở BotFather, bot nhận mọi tin trong nhóm. False = còn bật (mặc định),
        # trong nhóm bot chỉ nhận tin nhắc tên nó, tin trả lời vào nó, và lệnh.
        #
        # Cần phơi ra vì nó im lặng vô hiệu hoá một tuỳ chọn của Javis: đặt bot "trả lời mọi
        # tin trong nhóm" mà riêng tư còn bật thì Telegram chặn từ trước khi Javis nhìn thấy,
        # và trang Chatbot cứ hiện xanh trong khi bot điếc một nửa.
        self.doc_moi_tin_nhom = False
        # getMe hỏng thì bot KHÔNG biết @username của chính nó, và lúc đó `_co_nhac_ten` trả
        # False cho MỌI tin - bot điếc trong mọi nhóm trong khi tin nhắn riêng vẫn chạy ngon
        # lành. Bản trước nuốt lỗi này bằng một dòng stderr rồi đặt trạng thái "polling", nên
        # thẻ vẫn xanh và không có chỗ nào nói ra. Giữ riêng khỏi `last_error` vì vòng lặp xoá
        # `last_error` sau mỗi lượt poll thành công, còn lỗi này thì vẫn còn nguyên đó.
        self.loi_danh_tinh = ""
        self._lan_hoi_danh_tinh = 0.0
        # Menu lệnh "/" đẩy lên Telegram hỏng thì cũng phải có chỗ nói ra. Xem `_day_menu_lenh`.
        self.loi_menu_lenh = ""
        self._topic = {}      # chat -> forum topic of its latest message (default for sends outside a turn)
        self._albums = {}     # media_group_id -> {"msgs": [...], "task": Task}

    def _url(self, method):
        return TG_API.format(token=self.token, method=method)

    def _topic_of(self, chat):
        """Forum topic of the chat's latest message. `getattr`: some callers build the bot without `__init__`."""
        return (getattr(self, "_topic", None) or {}).get(str(chat))

    async def _post(self, client, method, **kwargs):
        """client.post to a Bot API method, waiting out HTTP 429 (`parameters.retry_after`) up to RETRY_429 times.
        Before, a 429 on the MarkdownV2 try fell through to the plain try, got the same 429, and the chunk was lost."""
        r = None
        for attempt in range(RETRY_429 + 1):
            r = await client.post(self._url(method), **kwargs)
            if r.status_code != 429 or attempt == RETRY_429:
                return r
            try:
                wait = int(((r.json() or {}).get("parameters") or {}).get("retry_after") or 1)
            except Exception:
                wait = 1
            await asyncio.sleep(max(1, min(wait, RETRY_MAX_WAIT)))
        return r

    async def _day_menu_lenh(self, client):
        """Đẩy menu lệnh `/` lên Telegram - có KIỂM kết quả và đặt cho TỪNG PHẠM VI.

        Hai chỗ hỏng âm thầm mà bản cũ (`client.post(...)` trần trong try/except) không thấy:

        1. **Không đọc `ok`.** Telegram từ chối là trả HTTP 200 kèm `{"ok": false, "description":
           ...}` chứ không ném lỗi mạng, nên `except` không bắt được gì và code đi tiếp như đã
           đặt xong. Bot vẫn chạy hoàn hảo, chỉ là gõ `/` không sổ ra gì - đúng triệu chứng
           người dùng báo, và không để lại một dòng log nào.

        2. **Chỉ đặt phạm vi MẶC ĐỊNH.** Telegram chọn menu theo phạm vi HẸP nhất đang có, nên
           một danh sách cũ từng đặt cho `all_private_chats` (BotFather, hay một app khác từng
           dùng chung token này) sẽ CHE danh sách mặc định vĩnh viễn. Ghi đè thẳng vào hai
           phạm vi hẹp là chạm đúng chỗ đang che.

        Hỏng thì giữ lý do trong `loi_menu_lenh` (không dùng `last_error` vì vòng poll xoá nó
        sau mỗi lượt thành công) để trang Chatbot / trạng thái Telegram nói ra được.
        """
        loi = []
        for scope in (None, {"type": "all_private_chats"}, {"type": "all_group_chats"}):
            payload = {"commands": self.commands}
            if scope:
                payload["scope"] = scope
            ten = scope["type"] if scope else "default"
            try:
                r = await client.post(self._url("setMyCommands"), json=payload)
                d = r.json() or {}
                if not d.get("ok"):
                    loi.append(f"{ten}: {d.get('description') or f'HTTP {r.status_code}'}")
            except Exception as e:
                loi.append(f"{ten}: {type(e).__name__}: {e}")
        if loi:
            self.loi_menu_lenh = localefmt.chu(
                "Không đặt được menu lệnh / trên Telegram (" + "; ".join(loi) + "). "
                "Bot vẫn hiểu lệnh khi gõ tay, chỉ là danh sách không tự sổ ra.",
                "Could not set the / command menu on Telegram (" + "; ".join(loi) + "). "
                "The bot still understands typed commands, the list just does not pop up.")
            print(f"[telegram setMyCommands] {'; '.join(loi)}", file=sys.stderr)
        else:
            self.loi_menu_lenh = ""

    async def _send(self, client, chat, text, reply_markup=None, thread_id=None, reply_to=None):
        # "(không có nội dung)" là một dòng gỡ lỗi. Ở chế độ người thật thì thà không nói gì
        # còn hơn nói ra một câu chỉ có nghĩa với người viết code.
        if not str(text or "").strip() and self.giau_trang_thai:
            return
        text = text or "(không có nội dung)"
        thread_id = thread_id or self._topic_of(chat)
        # A dedicated bot's answer the Agent split into short messages (issue #1833, bot_split): one Telegram message per
        # part, a short pause between parts. The owner's own bot never splits: its text is sent as written.
        sends = bot_split.outgoing(text, bot_split.splits("telegram")) if self.giau_trang_thai else [text]
        groups = [(_chunks(p) or [p]) for p in sends]
        chunks = [(gi, c) for gi, g in enumerate(groups) for c in g]
        for idx, (gi, chunk) in enumerate(chunks):
            if idx and gi != chunks[idx - 1][0]:
                await asyncio.sleep(bot_split.PART_PAUSE_S)
            # The quote goes on the first chunk only: the rest of a long answer follows it.
            base = _where({"chat_id": chat, "text": chunk}, thread_id, reply_to if idx == 0 else None)
            if reply_markup is not None and idx == len(chunks) - 1:
                base["reply_markup"] = reply_markup   # nút chỉ gắn vào tin cuối
            # MDV2 trước, hỏng escape (400 can't parse entities) → gửi lại plain
            for use_md in (True, False):
                payload = dict(base)
                if use_md:
                    payload["text"] = md_to_mdv2(chunk)
                    payload["parse_mode"] = "MarkdownV2"
                try:
                    r = await self._post(client, "sendMessage", json=payload)
                    try:
                        ok = bool(r.json().get("ok"))
                    except Exception:
                        ok = r.status_code == 200
                    if ok:
                        bot_delivery.note(True)
                        break
                    if not use_md:
                        # 403: this person blocked the bot, nothing the owner can fix.
                        bot_delivery.note(False, _refusal(r), unsure=r.status_code >= 500, quiet=r.status_code == 403)
                        print(f"[telegram send] plain vẫn lỗi: {r.text[:200]}", file=sys.stderr)
                except Exception as e:
                    bot_delivery.note(False, f"{type(e).__name__}: {e}")
                    print(f"[telegram send] {e}", file=sys.stderr)
                    break   # lỗi mạng: thử lại plain cũng sẽ lỗi

    async def send_text(self, chat, text):
        """Gửi MỘT tin chữ và NÓI KẾT QUẢ. Trả (ok, lỗi).

        `_send` ở trên nuốt lỗi (nó phục vụ vòng trả lời, nơi không có ai để báo). Hộp thư
        hội thoại thì cần biết tin có đi hay không, vì chủ đang nhìn vào ô soạn tin và một
        câu "đã gửi" sai còn tệ hơn một câu lỗi. Không cần poller đang chạy: mở client riêng.
        """
        text = str(text or "").strip()
        if not text:
            return False, "tin rỗng"
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
            return await send_chunks(lambda method, **kw: self._post(client, method, **kw), chat, text)

    async def send_file(self, path, caption="", chat=None, thread_id=None):
        """Send one file to the chat (default: the FIRST id of the whitelist, the bot's owner). Returns (ok, error).

        A small image goes with sendPhoto, a video with sendVideo, a Javis voice note as a voice message (sendVoice),
        other audio with sendAudio; anything else, or anything Telegram refused above, with sendDocument."""
        chat = chat or (self.chat_ids[0] if self.chat_ids else "")
        if not chat:
            return False, "Chưa cấu hình chat_id"
        try:
            p = Path(str(path))
            if not p.is_file():
                return False, f"File không tồn tại: {path}"
            size = p.stat().st_size
            if size == 0:
                return False, "File rỗng"
            if size > MAX_DOC_MB * 1024 * 1024:
                return False, f"File {size // (1024 * 1024)}MB vượt trần {MAX_DOC_MB}MB của Telegram bot"
            content = p.read_bytes()
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"
        caption = (caption or "")[:1000]
        data = {"chat_id": chat}
        thread_id = thread_id or self._topic_of(chat)
        if thread_id:
            data["message_thread_id"] = str(thread_id)
        if caption:
            data["caption"] = caption
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as client:
            try:
                if p.suffix.lower() in IMG_EXTS and size <= MAX_PHOTO_MB * 1024 * 1024:
                    r = await client.post(self._url("sendPhoto"), data=data,
                                          files={"photo": (p.name, content)})
                    try:
                        if r.json().get("ok"):
                            return True, ""
                    except Exception:
                        pass
                    # ảnh bị từ chối (kích thước/định dạng lạ) → rơi xuống gửi dạng document
                elif p.suffix.lower() in VIDEO_EXTS and size <= MAX_VIDEO_MB * 1024 * 1024:
                    # Plays in the chat instead of arriving as a file to download (2026-11-20).
                    r = await self._post(client, "sendVideo", data=data, files={"video": (p.name, content)})
                    try:
                        if r.json().get("ok"):
                            return True, ""
                    except Exception:
                        pass
                elif p.suffix.lower() in AUDIO_EXTS:
                    if voice_note.is_voice_note(p) and await self._send_voice(client, data, p):
                        return True, ""
                    r = await client.post(self._url("sendAudio"), data=data, files={"audio": (p.name, content)})
                    try:
                        if r.json().get("ok"):
                            return True, ""
                    except Exception:
                        pass
                r = await client.post(self._url("sendDocument"), data=data,
                                      files={"document": (p.name, content)})
                d = {}
                try:
                    d = r.json()
                except Exception:
                    pass
                if d.get("ok"):
                    return True, ""
                return False, str(d.get("description") or f"sendDocument HTTP {r.status_code}")
            except Exception as e:
                return False, f"{type(e).__name__}: {e}"

    async def _send_voice(self, client, data, path) -> bool:
        """Send a Javis voice note as a Telegram voice message. True when Telegram took it.

        Telegram draws the waveform and the playback speed button only for Ogg Opus sent through sendVoice; an mp3
        arrives as a music track. False (the caller then sends the mp3 with sendAudio, as before) when ffmpeg cannot
        make the Opus file, or Telegram refuses it, for example a Premium user who turned voice messages off."""
        try:
            opus = await voice_note.as_opus(path)
        except Exception as e:  # noqa: BLE001 - never lose the note over the Opus copy
            print(f"[telegram] voice message not made, sending the mp3: {type(e).__name__}: {e}", file=sys.stderr)
            return False
        if not opus:
            return False
        form = dict(data)
        seconds = voice_note.opus_seconds(opus)
        if seconds:
            form["duration"] = str(seconds)
        try:
            r = await self._post(client, "sendVoice", data=form,
                                 files={"voice": (Path(path).with_suffix(".ogg").name, opus, "audio/ogg")})
            if r.json().get("ok"):
                return True
            print(f"[telegram] voice message refused, sending the mp3: {r.json().get('description')}", file=sys.stderr)
        except Exception as e:  # noqa: BLE001 - the mp3 still goes out
            print(f"[telegram] voice message failed, sending the mp3: {type(e).__name__}: {e}", file=sys.stderr)
        return False

    async def _typing(self, client, chat, thread_id=None):
        try:
            await client.post(self._url("sendChatAction"),
                              json=_where({"chat_id": chat, "action": "typing"}, thread_id))
        except Exception:
            pass

    async def _giu_typing(self, client, chat, thread_id=None):
        """Giữ chấm "đang nhập…" sáng suốt cả lượt trả lời (chế độ người thật).

        Đây là thứ THAY THẾ tin "🤔 Javis đang xử lý…": người đang chờ vẫn thấy đầu kia có
        động tĩnh, nhưng thấy đúng cái một người thật để lại chứ không phải một tin nhắn máy.
        Telegram tự tắt chấm sau ~5 giây nên phải nhắc lại đều.
        """
        while True:
            await self._typing(client, chat, thread_id)
            await asyncio.sleep(TYPING_MOI_GIAY)

    # ---- Tin TRẠNG THÁI: gửi IM LẶNG → cập nhật theo tiến trình → ở lại làm dòng vết ----
    async def _send_status(self, client, chat, text, thread_id=None, reply_to=None):
        """Gửi 1 tin trạng thái (plain, không markdown) → trả message_id để sửa sau.

        `disable_notification` là phần quan trọng chứ không phải chi tiết làm đẹp. Trước đây
        mỗi lượt hỏi nổ HAI thông báo lên điện thoại: một cái "🤔 Javis đang xử lý…" hoàn toàn
        vô nghĩa, rồi mới tới câu trả lời. Tin này chỉ để NHÌN trong lúc chờ, không phải để
        gọi người ta ra xem, nên nó đi im. Sửa tin (`editMessageText`) vốn không nổ thông báo,
        nên cả lượt chỉ còn đúng một tiếng chuông: lúc câu trả lời thật được gửi.
        """
        try:
            r = await self._post(client, "sendMessage",
                                 json=_where({"chat_id": chat, "text": text, "disable_notification": True},
                                             thread_id, reply_to))
            d = r.json()
            if d.get("ok"):
                return d["result"]["message_id"]
        except Exception as e:
            print(f"[telegram status send] {e}", file=sys.stderr)
        return None

    async def _edit_status(self, client, chat, mid, text):
        if not mid:
            return
        try:
            await client.post(self._url("editMessageText"),
                              json={"chat_id": chat, "message_id": mid, "text": text})
        except Exception as e:
            print(f"[telegram status edit] {e}", file=sys.stderr)

    def _dong_vet(self, tools, giay):
        """Chữ CUỐI CÙNG của tin trạng thái. Luật nằm ở `bot_gateway.dong_vet` (dùng chung
        với kênh Zalo); giữ phương thức này làm cửa cho test và cho chỗ gọi đọc dễ."""
        return dong_vet(tools, giay)

    # ---- Meta kênh: engine cần biết tin đến từ đâu (DM/nhóm, ai gửi) ----
    def _build_meta(self, msg):
        chat_obj = msg.get("chat") or {}
        frm = msg.get("from") or {}
        name = " ".join(x for x in (frm.get("first_name", ""), frm.get("last_name", "")) if x).strip()
        return {
            "platform": "telegram",
            "chat_id": str(chat_obj.get("id", "")),
            "chat_type": chat_obj.get("type", ""),
            "chat_title": chat_obj.get("title", ""),
            "user_name": name,
            "username": frm.get("username", ""),
            # id NGƯỜI gửi (khác chat_id trong nhóm). Hộp thư hội thoại dùng nó làm khoá khách.
            "user_id": str(frm.get("id") or ""),
            "message_id": msg.get("message_id"),
            "bot_username": self.bot_username,
            "mentioned": self._co_nhac_ten(msg),
            "reply_to_bot": self._la_reply_bot(msg),
            # Forum topic of the message (2026-11-20): the answer goes back into it. Only for a real topic message:
            # a plain supergroup also puts `message_thread_id` on replies, and sending with it there fails.
            "thread_id": msg.get("message_thread_id") if msg.get("is_topic_message") else None,
            **({"video_path": msg["_video_path"]} if msg.get("_video_path") else {}),
        }

    def _co_nhac_ten(self, msg):
        """Tin này có nhắc tên CHÍNH con bot này không.

        Cần cho bot chuyên trách trong nhóm: mặc định nó chỉ mở miệng khi được gọi tên. Trước
        0.19.1 hai cờ này không ai gắn, nên luật "chỉ trả lời khi được gọi tên" đọc phải None
        và bot IM trong mọi nhóm - hỏng đúng kiểu im lặng, không log, không báo.

        Hai đường nhắc của Telegram, phải nhận cả hai:
          - `mention`: khách gõ "@ten_bot", entity chỉ cho offset/length nên phải cắt chuỗi ra so.
          - `text_mention`: khách bấm chọn từ danh sách thành viên, không có "@" trong chữ,
            danh tính nằm ở `entity.user.id`.
        """
        if not (self.bot_username or self.bot_id):
            return False
        u = "@" + str(self.bot_username or "").lower()
        for khoa_text, khoa_ent in (("text", "entities"), ("caption", "caption_entities")):
            s = msg.get(khoa_text) or ""
            for e in (msg.get(khoa_ent) or []):
                loai = e.get("type")
                if loai == "mention" and self.bot_username:
                    off, ln = e.get("offset") or 0, e.get("length") or 0
                    if s[off:off + ln].lower() == u:
                        return True
                elif loai == "text_mention" and self.bot_id:
                    if (e.get("user") or {}).get("id") == self.bot_id:
                        return True
        # Không có entity nào khớp: rơi xuống so chuỗi thô. Cần vì `entities` là thứ Telegram
        # gắn thêm chứ không phải một bảo đảm - tin chuyển tiếp, tin do bot khác dựng lại, và
        # vài client đã thấy về tới nơi mà không kèm entity nào. Bỏ nhánh này thì đúng cái ca
        # "gọi tên mà bot im" quay lại, và nó im lặng không log gì.
        #
        # Chặn hậu tố ở cuối: "@shopbot" và "@shopbotvn" là hai username hợp lệ khác nhau, và
        # so chuỗi trần trụi thì con thứ nhất nhận vơ mọi câu gọi con thứ hai.
        if self.bot_username:
            re_ten = re.compile(re.escape(u) + r"(?![A-Za-z0-9_])", re.I)
            for khoa_text in ("text", "caption"):
                if re_ten.search(str(msg.get(khoa_text) or "")):
                    return True
        return False

    def _anh_cua_tin_duoc_tra_loi(self, msg):
        """Tin này trả lời vào một ẢNH (ảnh thường, hoặc ảnh gửi dạng file) VÀ đang gọi bot: trả một tin giả chỉ mang ảnh đó
        để `_ingest_attachment` tải về. Không gọi bot (trong nhóm) thì None: không tải ảnh của người khác cho vui.

        Telegram gửi kèm nguyên tin được trả lời trong `reply_to_message`, kể cả khi tin gốc chưa từng tới bot (chế độ riêng
        tư đang bật), nên đây là cách chắc nhất để bot thấy một ảnh trong nhóm."""
        rep = msg.get("reply_to_message") or {}
        doc = rep.get("document") or {}
        la_anh_file = str(doc.get("mime_type") or "").startswith("image/")
        if not (rep.get("photo") or la_anh_file):
            return None
        rieng = str((msg.get("chat") or {}).get("type") or "") == "private"
        if not (rieng or self._co_nhac_ten(msg) or self._la_reply_bot(msg)):
            return None
        return {"photo": rep.get("photo") or [], "document": doc if la_anh_file else None,
                "chat": msg.get("chat") or {}, "message_id": rep.get("message_id")}

    def _la_reply_bot(self, msg):
        """Tin này có phải reply vào một tin của CHÍNH con bot này không.

        So theo id chứ không theo cờ `is_bot`: trong nhóm có thể có nhiều bot, reply vào bot
        khác mà tính là gọi mình thì bot chen ngang vào việc của người ta.
        """
        rep = msg.get("reply_to_message") or {}
        return bool(self.bot_id) and (rep.get("from") or {}).get("id") == self.bot_id

    async def _hoi_danh_tinh(self, client, lan=3):
        """getMe: bot phải biết @username và id của CHÍNH NÓ. Hỏng cái này là điếc trong nhóm.

        Vì sao đáng một hàm riêng có thử lại: getMe hỏng thì bot vẫn poll, vẫn trả lời tin
        nhắn riêng hoàn hảo, chỉ **im trong mọi nhóm** -
        vì `_co_nhac_ten` không có gì để so nên trả False cho mọi tin. Triệu chứng đó (riêng
        thì được, nhóm im re) trùng khít với chế độ riêng tư của Telegram, nên đứng ngoài nhìn
        không thể phân biệt được hai nguyên nhân, và cả hai đều không để lại dấu vết nào.

        Một cú mạng hỏng đúng giây khởi động là đủ. Nên: thử lại, và thất bại thì GIỮ LẠI lý do
        cho trang Chatbot nói ra, chứ không nuốt bằng một dòng stderr.
        """
        self._lan_hoi_danh_tinh = time.monotonic()
        loi = ""
        for i in range(max(1, lan)):
            try:
                r = await client.get(self._url("getMe"))
                d = r.json() or {}
                me = d.get("result") or {}
                if me.get("id"):
                    self.bot_id = me["id"]
                    self.bot_username = me.get("username") or ""
                    self.bot_name = me.get("first_name") or ""
                    self.doc_moi_tin_nhom = bool(me.get("can_read_all_group_messages"))
                    self.loi_danh_tinh = ""
                    return True
                loi = str(d.get("description") or f"getMe HTTP {r.status_code}")
            except Exception as e:
                loi = f"{type(e).__name__}: {e}"
            if i < lan - 1:
                await asyncio.sleep(2 ** i)
        self.loi_danh_tinh = localefmt.chu(
            f"Không hỏi được danh tính bot từ Telegram ({loi}). Bot vẫn trả lời tin nhắn RIÊNG, "
            "nhưng trong nhóm nó không nhận ra được ai đang gọi tên mình nên sẽ im. "
            "Tắt rồi bật lại bot để thử lại.",
            f"Could not get the bot's identity from Telegram ({loi}). The bot still answers PRIVATE "
            "messages, but in groups it cannot tell who is calling it, so it stays silent. "
            "Turn the bot off and on again to retry.")
        print(f"[telegram getMe] {loi}", file=sys.stderr)
        return False

    async def _bao_su_kien(self, msg):
        """Tin DỊCH VỤ của nhóm - thứ Javis nghe được BẤT KỂ chế độ riêng tư của Telegram.

        Ba loại đáng quan tâm, cả ba đều là lúc "im lặng" nghĩa là hỏng:

          - **vao_nhom**: có người vừa thả bot vào một nhóm. Đây là lúc DUY NHẤT biết được id
            nhóm mà không bắt chủ đi gõ /id rồi chép tay sang dashboard.
          - **roi_nhom**: bot bị đá ra. Không dọn thì trang Chatbot còn nhắc mãi một nhóm
            không còn nữa.
          - **nhom_nang_cap**: nhóm thường lên siêu nhóm thì Telegram ĐỔI id (thêm tiền tố
            -100). Danh sách nhóm chủ khai lúc trước lập tức trỏ vào một id không còn tồn tại,
            và bot im trong đúng cái nhóm nó vừa trả lời được hôm qua.
        """
        if not self.event_fn:
            return
        chat_obj = msg.get("chat") or {}
        loai = ""
        if self.bot_id and any((u or {}).get("id") == self.bot_id
                               for u in (msg.get("new_chat_members") or [])):
            loai = "vao_nhom"
        elif self.bot_id and (msg.get("left_chat_member") or {}).get("id") == self.bot_id:
            loai = "roi_nhom"
        elif msg.get("migrate_to_chat_id"):
            loai = "nhom_nang_cap"
        elif str(chat_obj.get("type") or "private") != "private":
            # Bất kỳ tin nào về từ một nhóm. Nghe cả loại này vì nó là đường DUY NHẤT còn chắc
            # chắn khi chế độ riêng tư của Telegram đang bật: lệnh `/...` luôn về tới nơi, còn
            # tin nhắc tên thì chưa chắc. Không nghe thì gõ /id trong nhóm xong quay lại
            # dashboard vẫn không thấy nhóm nào - đúng ngõ cụt cần tránh.
            loai = "thay_nhom"
        if not loai:
            return
        try:
            await self.event_fn(loai, {
                "chat_id": str(chat_obj.get("id", "")),
                "chat_title": chat_obj.get("title", ""),
                "chat_type": chat_obj.get("type", ""),
                "chat_id_moi": str(msg.get("migrate_to_chat_id") or ""),
            })
        except Exception as e:
            print(f"[telegram sự kiện nhóm] {type(e).__name__}: {e}", file=sys.stderr)

    # ---- Tải một file từ Telegram về BỘ NHỚ (không ghi đĩa) ----
    async def _tai_ve_ram(self, client, file_id):
        """Trả (bytes, loi). Dùng cho tin thoại: nghe xong là xong, không cần để lại file."""
        try:
            r = await client.get(self._url("getFile"), params={"file_id": file_id})
            fp = ((r.json() or {}).get("result") or {}).get("file_path")
            if not fp:
                return b"", "Telegram không trả đường dẫn file"
            rr = await client.get(f"https://api.telegram.org/file/bot{self.token}/{fp}",
                                  timeout=httpx.Timeout(180.0))
            rr.raise_for_status()
            return rr.content, ""
        except Exception as e:
            return b"", f"{type(e).__name__}: {e}"

    # ---- Tin THOẠI → chữ (Whisper qua Groq) → chạy như câu người dùng gõ tay ----
    async def _nghe_tin_thoai(self, client, media, caption):
        """Trả chuỗi đưa vào lượt chat. `stt_fn` do main.py cấp: async (bytes, tên) -> dict.

        Chưa cấu hình `stt_fn`, chưa đấu key, nghe hỏng: mọi ngả đều trả một dòng DẶN Javis
        nói gì, không phải câu nói sẵn - kênh nào cũng đi qua engine nên giọng còn hợp ngữ
        cảnh (chủ hay khách). Im lặng nuốt tin thoại là ngả duy nhất không được phép.
        """
        if not self.stt_fn:
            return stt.loi_thanh_dong("thieu_key")
        fsize = media.get("file_size") or 0
        if fsize and fsize > MAX_DOWNLOAD_MB * 1024 * 1024:
            return stt.loi_thanh_dong("qua_lon", f"({fsize // (1024 * 1024)}MB, "
                                                 f"trần tải về của Telegram bot là {MAX_DOWNLOAD_MB}MB)")
        ten = media.get("file_name") or f"voice_{int(time.time())}.ogg"
        data, loi = await self._tai_ve_ram(client, media.get("file_id"))
        if loi:
            return stt.loi_thanh_dong("loi", "không tải được tin thoại về (" + loi + ")")
        try:
            kq = await self.stt_fn(data, ten)
        except Exception as e:
            kq = {"ok": False, "noi_voi_javis": stt.loi_thanh_dong("loi", f"{type(e).__name__}: {e}")}
        if not (kq or {}).get("ok"):
            return (kq or {}).get("noi_voi_javis") or stt.loi_thanh_dong("loi")
        # Caption là LỆNH thì để `_caption_command_text` đưa nó lên đầu (khối này đi nguyên
        # vẹn xuống dưới); ghép ở đây nữa là lệnh xuất hiện hai lần trong cùng một lượt.
        khoi = stt.khoi_thoai(kq.get("text"), "Telegram")
        return khoi + ("\n" + caption if caption and not caption.startswith("/") else "")

    # ---- User gửi file/ảnh lên bot → tải về, trả dòng mô tả (đường dẫn) cho engine ----
    async def _ingest_attachment(self, client, msg):
        doc = msg.get("document")
        photos = msg.get("photo") or []
        thoai = msg.get("voice") or msg.get("audio")
        media_khac = msg.get("video") or msg.get("video_note")
        caption = (msg.get("caption") or "").strip()

        def _with_cap(s):
            return s + ("\n" + caption if caption else "")

        if thoai:
            # Tin thoại có đường đi RIÊNG: nghe thành chữ rồi chạy như một câu hỏi, chứ không
            # tải về đĩa rồi báo "đã tải về path" như file thường - người ta ghi âm để RA LỆNH,
            # không phải để gửi Javis một file .ogg.
            return await self._nghe_tin_thoai(client, thoai, caption)
        if doc:
            kind = "file"
            file_id = doc.get("file_id")
            name = doc.get("file_name") or f"file_{msg.get('message_id')}"
            fsize = doc.get("file_size") or 0
        elif photos:
            big = photos[-1]   # Telegram xếp size tăng dần → phần tử cuối nét nhất
            kind = "ảnh"
            file_id = big.get("file_id")
            name = f"photo_{msg.get('message_id')}.jpg"
            fsize = big.get("file_size") or 0
        elif media_khac:
            return await self._ingest_video(client, msg, media_khac, _with_cap)
        else:
            return other_text(msg)

        if fsize and fsize > MAX_DOWNLOAD_MB * 1024 * 1024:
            return _with_cap(f"[Người dùng gửi {kind} '{name}' ({fsize // (1024 * 1024)}MB) nhưng "
                             f"Telegram bot chỉ cho tải file dưới {MAX_DOWNLOAD_MB}MB - không tải về được. "
                             "Hãy báo user và gợi ý cách gửi khác.]")
        try:
            r = await client.get(self._url("getFile"), params={"file_id": file_id})
            fp = ((r.json() or {}).get("result") or {}).get("file_path")
            if not fp:
                return _with_cap(f"[Người dùng gửi {kind} '{name}' nhưng không lấy được từ Telegram.]")
            rr = await client.get(f"https://api.telegram.org/file/bot{self.token}/{fp}",
                                  timeout=httpx.Timeout(180.0))
            rr.raise_for_status()
            # download_dir nhận chat_id → file rơi vào inbox của ĐÚNG brain phiên người gửi
            chat = str((msg.get("chat") or {}).get("id", ""))
            ddir = self.download_dir(chat) if callable(self.download_dir) else self.download_dir
            d = Path(ddir) if ddir else Path("telegram-inbox")
            d.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip() or "file"
            dest = d / safe
            i = 1
            while dest.exists():
                dest = d / f"{Path(safe).stem}_{i}{Path(safe).suffix}"
                i += 1
            dest.write_bytes(rr.content)
            return _with_cap(f"[Người dùng gửi {kind} qua Telegram, gateway đã tải về: {dest}]")
        except Exception as e:
            return _with_cap(f"[Người dùng gửi {kind} qua Telegram nhưng tải về lỗi: "
                             f"{type(e).__name__}: {e}]")

    async def _ingest_video(self, client, msg, media, _with_cap):
        """A video or round video note (2026-11-20). Saved in the download folder and handed to the runtime as
        `msg["_video_path"]` (read by `_build_meta`), which watches it like a Zalo or Messenger video. The owner's
        chat keeps the usual download line; a customer bot gets no server path in its text."""
        fsize = media.get("file_size") or 0
        if fsize and fsize > MAX_DOWNLOAD_MB * 1024 * 1024:
            return _with_cap(f"[Người dùng gửi video ({fsize // (1024 * 1024)}MB) nhưng Telegram bot chỉ cho tải file "
                             f"dưới {MAX_DOWNLOAD_MB}MB, Javis không xem được. Hãy nhờ người dùng gửi đoạn ngắn hơn hoặc "
                             "tả lại bằng chữ.]")
        data, loi = await self._tai_ve_ram(client, media.get("file_id"))
        if loi:
            return _with_cap(f"[Người dùng gửi video qua Telegram nhưng tải về lỗi: {loi}]")
        chat = str((msg.get("chat") or {}).get("id", ""))
        ddir = self.download_dir(chat) if callable(self.download_dir) else self.download_dir
        d = Path(ddir) if ddir else Path("telegram-inbox")
        d.mkdir(parents=True, exist_ok=True)
        dest = d / f"video_{msg.get('message_id')}_{int(time.time())}.mp4"
        await asyncio.to_thread(dest.write_bytes, data)     # up to 20MB: off the event loop
        msg["_video_path"] = str(dest)
        if self.giau_trang_thai:
            return _with_cap("[Người dùng gửi một video qua Telegram]")
        return _with_cap(f"[Người dùng gửi video qua Telegram, gateway đã tải về: {dest}]")

    async def _handle_turn(self, client, chat, text, meta=None):
        thread = (meta or {}).get("thread_id")
        quote = (meta or {}).get("message_id") if str((meta or {}).get("chat_type") or "") in ("group", "supergroup") else None
        await self._typing(client, chat, thread)
        files = []
        # Chờ dài mà đầu kia im hẳn thì người ta tưởng hỏng. Hai cách nói điều đó:
        #   - bot của CHỦ: một tin trạng thái gửi IM LẶNG, cập nhật theo tiến trình (đang gọi
        #     công cụ / nhận data / soạn trả lời), xong thì Ở LẠI thành một dòng vết gọn;
        #   - chế độ NGƯỜI THẬT: không tin nào cả, chỉ giữ chấm "đang nhập…" của Telegram.
        #
        # Trước 0.26.4 tin trạng thái bị XOÁ rồi mới gửi câu trả lời. Hai chỗ sai: người dùng
        # thấy một tin nhấp nháy rồi biến mất (đọc như lỗi, và ai đang đọc dở thì mất chữ), và
        # mỗi lượt nổ hai thông báo mà cái đầu chỉ nói "đang xử lý". Nay không xoá gì nữa.
        # Telegram KHÔNG có bề mặt nào hiện chữ tuỳ ý ngoài tin nhắn (`sendChatAction` chỉ nhận
        # một bộ hành động cố định, không nhận chữ), nên "hiện trạng thái mà không gửi tin" là
        # bất khả; thứ sửa được là đừng để tin nào biến mất và đừng nổ thông báo thừa.
        status_mid = None
        giu = None
        # The owner turned the tool trail off (issue #1893): the status message would end as that trail, so it is not
        # sent at all; the "typing…" dots carry the wait, as in human mode.
        quiet_status = self.giau_trang_thai or not trace_wanted()
        if quiet_status:
            giu = asyncio.create_task(self._giu_typing(client, chat, thread))
        else:
            status_mid = await self._send_status(client, chat, "🤔 Javis đang xử lý…", thread, quote)
        _last = [0.0]
        t0 = time.monotonic()
        tools = []          # tên công cụ đã gọi trong lượt, giữ thứ tự, không trùng

        async def progress(txt):
            if quiet_status:
                return              # đã có chấm "đang nhập…" chạy đều, không cần tin nào
            # Gom tên công cụ TRƯỚC cửa throttle. Throttle sinh ra để đỡ spam Telegram, không
            # phải để quên bớt việc đã làm: gom sau cửa thì mấy tool chạy nhanh (2 tool trong
            # cùng một giây) rụng khỏi dòng vết, và dòng vết là thứ nằm lại vĩnh viễn.
            ten = ten_tool(txt)
            if ten and ten not in tools:
                tools.append(ten)
            now = time.monotonic()
            if now - _last[0] < 2.5:      # throttle ~2.5s → không spam / dính rate-limit Telegram
                return
            _last[0] = now
            await self._typing(client, chat, thread)
            # Chuỗi nói về công cụ thì hiện NHÃN đã rút gọn, không hiện nguyên chuỗi engine gửi
            # (Codex từng gửi cả câu lệnh shell dài vài dòng làm "tên").
            await self._edit_status(client, chat, status_mid,
                                    "⏳ " + (f"⚙ {ten}…" if ten else (txt or "Đang xử lý…")))

        try:
            try:
                reply = await self.answer_fn(text, meta, progress)
            except asyncio.CancelledError:
                # /stop: tin trạng thái ở lại nói rõ lượt này đã bị cắt, thay vì biến mất không
                # dấu vết rồi để người ta tự đoán câu hỏi của mình đã đi đâu.
                await self._edit_status(client, chat, status_mid, "⏹ Đã dừng.")
                return   # /stop sẽ tự báo, không gửi trùng
            except Exception as e:
                print(f"[telegram lượt hỏng] {type(e).__name__}: {e}", file=sys.stderr)
                # Chế độ người thật: trục trặc kỹ thuật không gửi gì cho khách (chủ repo 15/10/2026).
                # Lỗi đã vào stderr; chủ và người trực được báo ở tầng chatbot_runtime.
                reply = (_im_khi_hong() if self.giau_trang_thai
                         else f"⚠ Lỗi: {type(e).__name__}: {e}")
            im_lang = False
            keys = None
            if isinstance(reply, dict):
                files = reply.get("files") or []
                keys = reply.get("reply_markup")   # tap buttons of the answer (#2184), on its last message
                # Im lặng CÓ CHỦ Ý (bot không được phép mở miệng ở nhóm này) khác hẳn câu trả lời
                # rỗng vì hỏng. Không phân biệt thì cả hai cùng ra "(không có nội dung)" - vừa lộ
                # với người ngoài, vừa che mất lượt hỏng thật.
                im_lang = bool(reply.get("im_lang"))
                reply = reply.get("text") or ""
            # Chốt tin trạng thái thành dòng vết rồi ĐỂ NGUYÊN ĐÓ. Câu trả lời đi sau, là một
            # tin MỚI có chuông - nên thông báo trên điện thoại hiện đúng nội dung trả lời.
            await self._edit_status(client, chat, status_mid,
                                    self._dong_vet(tools, time.monotonic() - t0))
            if im_lang and not str(reply or "").strip() and not files:
                return
            # Nếu câu trả lời chỉ là ![](local-path) và file đã được tách để gửi riêng, không gửi
            # thêm tin "(không có nội dung)" trước ảnh.
            # Topic and quote go only when there is one: older callers and tests replace `_send` / `send_file`
            # with the signatures they had before 2026-11-20.
            where = {"thread_id": thread} if thread else {}
            ans_where = dict(where, **({"reply_to": quote} if quote and self.giau_trang_thai else {}),
                             **({"reply_markup": keys} if keys else {}))
            if str(reply or "").strip() or not files:
                # The owner's status message already quotes the question; the answer quotes it in human mode.
                await self._send(client, chat, reply, **ans_where)
            # Gửi file SAU câu trả lời để thứ tự đọc tự nhiên (text trước, đính kèm sau)
            for f in files:
                fpath, fcap = (f.get("path"), f.get("caption", "")) if isinstance(f, dict) else (f, "")
                ok, err = await self.send_file(fpath, fcap, chat=chat, **where)
                bot_delivery.note(ok, err)
                if not ok:
                    print(f"[telegram gửi file] {fpath}: {err}", file=sys.stderr)
                    if not self.giau_trang_thai:
                        await self._send(client, chat,
                                         f"⚠ Không gửi được file {Path(str(fpath)).name}: {err}", **where)
        finally:
            if giu:
                giu.cancel()

    async def _loop(self):
        async with httpx.AsyncClient(timeout=httpx.Timeout(40.0)) as client:
            try:
                r = await client.get(self._url("getUpdates"), params={"offset": -1, "timeout": 0})
                res = r.json().get("result", [])
                if res:
                    self.offset = res[-1]["update_id"] + 1
            except Exception:
                pass
            try:
                # Webhook bật thì getUpdates trả 409 → xoá webhook trước khi long-poll (no-op nếu không có).
                await client.post(self._url("deleteWebhook"))
            except Exception as e:
                print(f"[telegram deleteWebhook] {e}", file=sys.stderr)
            await self._hoi_danh_tinh(client)
            await self._day_menu_lenh(client)
            print(f"[telegram] bot started (chat_id={','.join(self.chat_ids) or ('chưa ai' if self.listed_only else 'mọi người')})", file=sys.stderr)
            self.status = "polling"
            while not self._stop:
                try:
                    r = await client.get(self._url("getUpdates"), params={"offset": self.offset, "timeout": 25})
                    data = r.json()
                    if not data.get("ok"):
                        if data.get("error_code") == 409:
                            self.status = "conflict"
                            self.last_error = data.get("description") or localefmt.chu(
                                "409 - token bị poll nơi khác hoặc còn webhook.",
                                "409 - the token is being polled elsewhere or a webhook is still set.")
                            print("[telegram] 409 CONFLICT - cùng token đang poll ở nơi khác. Chỉ chạy 1 nơi.", file=sys.stderr)
                            await asyncio.sleep(20)
                        else:
                            self.status = "error"
                            self.last_error = data.get("description") or localefmt.chu("getUpdates lỗi", "getUpdates failed")
                            print(f"[telegram] getUpdates lỗi: {data.get('description')}", file=sys.stderr)
                            await asyncio.sleep(10)
                        continue
                    self.status = "polling"; self.last_error = ""
                    # Danh tính hỏng lúc khởi động thì hỏi lại mỗi phút. Mạng rớt đúng giây
                    # khởi động là chuyện thường, và không có nhánh này thì bot điếc trong nhóm
                    # cho tới khi có người nghĩ ra việc tắt bật lại nó.
                    if not self.bot_id and time.monotonic() - self._lan_hoi_danh_tinh > 60:
                        await self._hoi_danh_tinh(client, lan=1)
                    for upd in data.get("result", []):
                        self.offset = upd["update_id"] + 1
                        cq = upd.get("callback_query")
                        if cq:
                            await self._handle_callback(client, cq)
                            continue
                        msg = upd.get("message") or upd.get("edited_message") or {}
                        chat = str((msg.get("chat") or {}).get("id", ""))
                        if not chat:
                            continue
                        if upd.get("edited_message") and msg.get("location"):
                            continue    # a live location moving: dozens of edits, none of them a new question
                        # Tin dịch vụ đi TRƯỚC whitelist: "bot vừa bị thả vào nhóm nào" là
                        # chuyện phải biết kể cả (nhất là) khi nhóm đó chưa được cho phép.
                        await self._bao_su_kien(msg)
                        member = not self.admits(chat) and self._is_member(chat)
                        if member:
                            text = (msg.get("text") or "").strip()
                            if not text:
                                await self._send(client, chat, localefmt.chu(
                                    "Ở chat của tài khoản thành viên, Javis chỉ nhận tin chữ.",
                                    "In an account's linked chat, Javis takes text messages only."))
                                continue
                            await self._dispatch(client, chat, text, self._build_meta(msg))
                            continue
                        if not self.admits(chat):
                            reply = "Bạn không có quyền dùng bot Javis này."
                            if self.stranger_fn:
                                try:
                                    reply = self.stranger_fn(self._stranger_meta(msg, chat))
                                except Exception as e:  # noqa: BLE001 - a stranger is refused either way
                                    print(f"[telegram stranger] {type(e).__name__}: {e}", file=sys.stderr)
                            if reply:
                                await self._send(client, chat, reply)
                            continue
                        if msg.get("is_topic_message") and msg.get("message_thread_id"):
                            self._topic[chat] = msg["message_thread_id"]
                        else:
                            self._topic.pop(chat, None)
                        text = (msg.get("text") or "").strip()
                        if not text and msg.get("media_group_id"):
                            self._album_add(client, chat, msg)
                            continue
                        if not text:
                            # tin không có chữ → ảnh/file đính kèm. Caption có thể là LỆNH
                            # (vd "/notes ..."): đưa lệnh lên đầu để _dispatch nhận đúng, kèm
                            # dòng "[đã tải về: path]" cho skill dùng file.
                            ingested = await self._ingest_attachment(client, msg) or ""
                            text = _caption_command_text(ingested, msg.get("caption"))
                        else:
                            # Trả lời vào một ẢNH rồi gọi bot ("@bot xem giúp ảnh này", 0.81.0): tải đúng ảnh được
                            # trả lời về, như thể ảnh nằm ngay trong tin này.
                            anh_rep = self._anh_cua_tin_duoc_tra_loi(msg)
                            if anh_rep:
                                phu = await self._ingest_attachment(client, anh_rep) or ""
                                if phu:
                                    text = text + "\n" + phu
                        if not text:
                            continue
                        await self._dispatch(client, chat, text, self._build_meta(msg))
                except Exception as e:
                    print(f"[telegram loop] {type(e).__name__}: {e}", file=sys.stderr)
                    await asyncio.sleep(5)
            print("[telegram] bot stopped", file=sys.stderr)

    # ---- Albums: several photos sent at once arrive as separate messages (2026-11-20) ----
    def _album_add(self, client, chat, msg):
        gid = str(msg.get("media_group_id"))
        entry = self._albums.setdefault(gid, {"msgs": [], "task": None})
        entry["msgs"].append(msg)
        if entry["task"] and not entry["task"].done():
            entry["task"].cancel()
        entry["task"] = asyncio.create_task(self._album_flush(client, chat, gid))

    async def _album_flush(self, client, chat, gid):
        """ALBUM_WAIT seconds after the last part arrived, every part becomes ONE turn: all the download lines, the
        caption once (Telegram puts it on one part), the meta of the part that carries it."""
        try:
            await asyncio.sleep(ALBUM_WAIT)
        except asyncio.CancelledError:
            return
        entry = self._albums.pop(gid, None) or {}
        msgs = entry.get("msgs") or []
        if not msgs or self._stop:
            return
        try:
            cap_msg = next((m for m in msgs if (m.get("caption") or "").strip()), msgs[0])
            cap = (cap_msg.get("caption") or "").strip()
            parts = []
            for m in msgs:
                t = await self._ingest_attachment(client, {k: v for k, v in m.items() if k != "caption"})
                if t:
                    parts.append(t)
                if m.get("_video_path") and not cap_msg.get("_video_path"):
                    cap_msg["_video_path"] = m["_video_path"]
            ingested = "\n".join(parts)
            if cap.startswith("/"):
                text = cap + ("\n" + ingested if ingested else "")
            else:
                text = (ingested + ("\n" + cap if cap else "")).strip()
            if text:
                await self._dispatch(client, chat, text, self._build_meta(cap_msg))
        except Exception as e:
            print(f"[telegram album] {type(e).__name__}: {e}", file=sys.stderr)

    def admits(self, chat) -> bool:
        """May this chat use the bot. An empty list admits everyone unless the bot is `listed_only`."""
        chat = str(chat or "")
        if chat in self.chat_ids:
            return True
        return not self.chat_ids and not self.listed_only

    def _is_member(self, chat) -> bool:
        if not self.member_fn:
            return False
        try:
            return bool(self.member_fn(str(chat or "")))
        except Exception as e:  # noqa: BLE001 - an unknown chat is a stranger
            print(f"[telegram member] {type(e).__name__}: {e}", file=sys.stderr)
            return False

    @staticmethod
    def _stranger_meta(msg, chat) -> dict:
        """What the owner sees about a chat waiting for approval: its id and a readable name. Its text and type too,
        for a linking code (D6: only a private chat can be linked)."""
        frm = msg.get("from") or {}
        c = msg.get("chat") or {}
        name = " ".join(x for x in (frm.get("first_name"), frm.get("last_name")) if x) or frm.get("username") or ""
        if c.get("title"):
            name = f"{c['title']} ({name})" if name else c["title"]
        return {"chat_id": chat, "user_name": str(name)[:80], "username": frm.get("username") or "",
                "chat_type": str(c.get("type") or ""), "text": str(msg.get("text") or "")[:40]}

    async def _handle_callback(self, client, cq):
        """Xử lý bấm nút inline: trả lời callback (tắt spinner) + sửa tin để hiện bước kế."""
        cq_id = cq.get("id")
        data = cq.get("data") or ""
        msg = cq.get("message") or {}
        chat = str((msg.get("chat") or {}).get("id", ""))
        mid = msg.get("message_id")
        if not self.admits(chat):
            try:
                await client.post(self._url("answerCallbackQuery"),
                                  json={"callback_query_id": cq_id, "text": "Không có quyền"})
            except Exception:
                pass
            return
        res = await self.callback_fn(data, chat) if self.callback_fn else None
        # luôn answer để Telegram tắt vòng xoay; alert hiện toast nếu có
        try:
            await client.post(self._url("answerCallbackQuery"),
                              json={"callback_query_id": cq_id, "text": (res or {}).get("alert", "")})
        except Exception as e:
            print(f"[telegram answerCallback] {e}", file=sys.stderr)
        if res and "chosen" in res:
            await self._close_reply_buttons(client, msg, res.get("chosen") or "")
            said = str(res.get("as_message") or "").strip()
            if said:
                # The tap is the person sending this reply here (#2184): the same path as a typed message.
                meta = self._build_meta(dict(msg, **{"from": cq.get("from") or {}}))
                meta["reply_to_bot"] = True
                await self._dispatch(client, chat, said, meta)
            return
        if not res or "text" not in res:
            return
        payload = {"chat_id": chat, "message_id": mid, "text": res["text"]}
        rm = res.get("reply_markup")
        if rm is not None:
            payload["reply_markup"] = rm   # bỏ trống → gỡ bàn phím nút (khi chọn xong/đóng)
        try:
            await client.post(self._url("editMessageText"), json=payload)
        except Exception as e:
            print(f"[telegram editMessage] {e}", file=sys.stderr)

    async def _close_reply_buttons(self, client, msg, chosen):
        """Take the keyboard off a message whose button was tapped, and add which one it was (#2184).

        The text is sent back with its own entities, so bold and links stay; the new line goes at the end, where it
        moves no entity offset. When that edit is refused (too long, a caption), the message only loses its keyboard."""
        chat, mid = (msg.get("chat") or {}).get("id"), msg.get("message_id")
        text = msg.get("text") or ""
        line = localefmt.chu("✓ Đã chọn: ", "✓ Chosen: ") + chosen if chosen else ""
        try:
            if line and text and len(text) + len(line) + 2 <= TG_TEXT_MAX:
                payload = {"chat_id": chat, "message_id": mid, "text": text + "\n\n" + line}
                if msg.get("entities"):
                    payload["entities"] = msg["entities"]
                r = await client.post(self._url("editMessageText"), json=payload)
                try:
                    if r.json().get("ok"):
                        return
                except Exception:
                    pass
            await client.post(self._url("editMessageReplyMarkup"),
                              json={"chat_id": chat, "message_id": mid, "reply_markup": {"inline_keyboard": []}})
        except Exception as e:
            print(f"[telegram reply buttons] {e}", file=sys.stderr)

    def start(self):
        self._stop = False
        self.status = "starting"
        if not self._task or self._task.done():
            self._task = asyncio.create_task(self._loop())

    def stop(self):
        self._stop = True
        self.status = "stopped"
        for t in list(self._current.values()):
            if t and not t.done():
                t.cancel()
        self._current.clear()
        self._cho.clear()
        if self._task:
            self._task.cancel()
            self._task = None
