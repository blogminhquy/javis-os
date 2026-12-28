"""Cổng Zalo Bot - API CHÍNH THỨC của Zalo (bot.zaloplatforms.com).

Đây là kênh thứ tư của Javis, sau dashboard, Telegram và CLI. Nó KHÔNG thay
`javis-zalo` (xem docs/12-zalo.md): hai thứ khác bản chất và cùng tồn tại.

  - `javis-zalo` đăng nhập CHÍNH tài khoản Zalo của bạn qua API không chính thức. Đọc
    được hội thoại thật, nhắn cho bất kỳ ai, và tài khoản CÓ THỂ bị khoá.
  - Zalo Bot là một DANH TÍNH RIÊNG, chính thức, không bị khoá, nhưng chỉ thấy được thứ
    người ta nhắn thẳng cho nó.

Cái đầu để Javis thao tác thay bạn. Cái sau để người khác nói chuyện với Javis. Gộp hai cái
làm một là mất một nửa năng lực.

Về hình dạng, Zalo Bot API gần như một bản sao của Telegram Bot API (cùng vỏ
`{ok, result, description, error_code}`, cùng kiểu `bot<TOKEN>/method`, cùng cặp getUpdates
với webhook), nên lớp này giữ ĐÚNG khế ước của `TelegramBot` và dùng chung `bot_gateway`.

BỐN CHỖ KHÁC TELEGRAM, và cả bốn đều đổi hành vi chứ không chỉ đổi tên hàm:

  1. **Không sửa được tin, không xoá được tin.** Không có `editMessageText` lẫn
     `deleteMessage`. Nên KHÔNG có tin trạng thái nào cả: gửi ra là nằm đó vĩnh viễn.
     Thứ duy nhất báo "đang làm" là `sendChatAction typing`, và nó không mang được chữ.
     Dòng vết công cụ vì vậy đi KÈM câu trả lời (một tin), không phải một tin riêng.
  2. **Không có nút bấm inline, không có callback.** Nên không nhận `callback_fn`.
  3. **Trần 2000 ký tự** một tin, không phải 4096.
  4. **`getUpdates` không có `offset` cũng không có `update_id`** (tham số duy nhất là
     `timeout`). Không có cách xác nhận đã nhận, nên phải TỰ chống trùng theo `message_id`.
  5. **Không có `getFile`.** File người dùng gửi lên (ảnh, tin thoại) chỉ tới được qua một URL
     nằm sẵn trong payload, mà khuôn payload đó Zalo chưa công bố. Nên `_lay_url` thử một loạt
     tên trường, và khi trượt hết thì kêu ra stderr kèm mẫu chứ không im lặng bỏ file.
  6. **No file event.** Zalo documents text, image, sticker, voice and `message.unsupported.received`; a PDF, a
     spreadsheet or a video arrives as the last one, by Zalo's wording without its content. See `find_file`: a link
     is looked for on every event the gateway does not know, and a message without one is answered, never dropped.

Tin THOẠI nghe được như Telegram (Whisper qua Groq, xem `server/stt.py`): `stt_fn` do main.py
cấp, chưa đấu key thì trả lời là cần dán API key Groq ở trang Models.

Xem docs/dev/2026-08-zalo-bot-spec.md.
"""
from __future__ import annotations

import asyncio
import re
import sys
import time
from collections import deque
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

import stt
import localefmt
import bot_delivery
from bot_gateway import HangLuot, parse_chat_ids, ten_tool, with_trace

ZALO_API = "https://bot-api.zaloplatforms.com/bot{token}/{method}"

# Trần thật của `sendMessage` là 2000. Chừa lại một ít cho phần đuôi dòng vết và cho ký tự
# nhiều byte: cắt sát trần rồi bị từ chối cả tin thì người hỏi không nhận được gì.
MAX_TIN = 1900
TYPING_MOI_GIAY = 4.0     # chưa đo được Zalo tắt chấm sau bao lâu; lấy nhịp an toàn như Telegram
MAX_DEDUPE = 2000         # số message_id nhớ để chống trùng
MAX_TAI_MB = 20           # trần tải file người dùng gửi lên, tự đặt (Zalo chưa công bố)
_HET_TU = r"(?![A-Za-zÀ-ỹ0-9_])"   # a name ends where no letter or digit follows ("BotShopVN" does not call "BotShop")

# Sự kiện Zalo bắn ra. `unsupported` là loại Zalo cố ý không chuyển nội dung.
SK_TEXT = "message.text.received"
SK_ANH = "message.image.received"
SK_STICKER = "message.sticker.received"
SK_VOICE = "message.voice.received"
SK_UNSUPPORTED = "message.unsupported.received"
_KNOWN_EVENTS = (SK_TEXT, SK_ANH, SK_STICKER, SK_VOICE)

# ---- Files: anything that is not text, a photo, a sticker or a voice message ------------------------------------------
# Until 2026-11-12 such a message was dropped without a word: the owner sent a PDF to the bot and nothing came back. Zalo has
# no file event and does not publish what `message.unsupported.received` carries, so a link is looked for under every name
# a file could travel under, on ANY event outside the four above. When Zalo passes the file (under that event or a later
# `message.file.received`) it is downloaded and read like a file sent over personal Zalo; when it does not, the sender is
# told so. Fields are tried in this order; a value is a link, an object holding one, or a list of either. A bare `url` is
# left out on purpose: on an unknown message it is as likely a shared web link as a file.
_FILE_FIELDS = ("file_url", "document_url", "video_url", "attachment_url", "media_url", "download_url",
                "file", "document", "video", "attachment", "attachments", "media")
_LINK_KEYS = ("url", "file_url", "download_url", "href", "link")
_NAME_KEYS = ("file_name", "filename", "name", "title")
_SIZE_KEYS = ("file_size", "size")
_IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".gif")
_MAGIC = ((b"%PDF", ".pdf"), (b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF8", ".gif"))
_OFFICE_PARTS = (("word/", ".docx"), ("xl/", ".xlsx"), ("ppt/", ".pptx"))


# `getUpdates` của Zalo KHÔNG trả `ok: true` với danh sách rỗng như Telegram khi hết giờ chờ.
# Nó trả `ok: false` kèm `description: "Request timeout"`. Đó là nhịp bình thường của long-poll,
# không phải hỏng: 25 giây trôi qua mà không ai nhắn thì đúng là không có gì để trả về.
#
# Đọc nhầm nhịp đó thành lỗi gây ra hai chuyện, cái sau nặng hơn cái trước:
#   1. Thẻ bot ở trang Chatbot đỏ chấm "Lỗi" kèm dòng "Request timeout" suốt những lúc bot
#      rảnh, tức là gần như luôn luôn. Chủ repo chụp lại đúng cảnh đó.
#   2. Nhánh lỗi nghỉ 10 giây rồi mới poll lại, nên cứ mỗi vòng rảnh là bot ĐIẾC 10 giây.
#      Tin nhắn rơi vào khoảng đó không mất, nhưng phải chờ tới vòng sau mới được đọc.
_HET_GIO_CHO = ("request timeout", "timeout", "no update", "no new update", "empty")

# Mã lỗi mà CHỦ phải ra tay: token sai, bot bị xoá, gọi quá dày. Chỉ những mã này mới đáng
# đỏ thẻ ngay lập tức, vì chỉ chúng nói được cho chủ một việc cụ thể để làm.
_MA_CAN_NGUOI = {401, 403, 404, 429}
# Mã đi kèm một nhịp hết giờ chờ. Tài liệu Zalo không nói nó có gắn mã hay không, nên nhận
# cả hai khuôn: đoán chặt một khuôn rồi đoán sai thì bản vá này im lặng không chạy.
_MA_HET_GIO = {408, 504}
# Gãy vì lý do KHÔNG rõ thì phải lặp lại đủ nhiều mới đỏ thẻ. Một vòng gãy lẻ là chuyện của
# đường truyền, không phải chuyện của người chủ.
_NGUONG_DO_THE = 3


def _la_het_gio_cho(d: dict) -> bool:
    """Phản hồi `getUpdates` này là 'hết giờ chờ, không có tin' chứ không phải hỏng?

    Chỉ nhận khi CHÍNH máy chủ Zalo đáp (có body JSON). Dict sinh từ ngoại lệ mang `loi_mang`
    và bị loại thẳng: `ReadTimeout` là máy mình không nối ra được, trông giống mà khác hẳn.

    Mã lỗi: loại thẳng nhóm cần người can thiệp (401/403/404/429). Ngoài nhóm đó thì một mã
    đi kèm chữ "timeout" vẫn được coi là nhịp rảnh - bản trước loại MỌI phản hồi có mã, và đó
    là một phỏng đoán về khuôn phản hồi của Zalo chứ không phải điều đã kiểm chứng.
    """
    if not isinstance(d, dict) or d.get("loi_mang"):
        return False
    ma = d.get("error_code")
    if ma in _MA_CAN_NGUOI:
        return False
    if ma is not None and ma not in _MA_HET_GIO:
        return False
    mo_ta = str(d.get("description") or "").strip().casefold()
    return bool(mo_ta) and any(k in mo_ta for k in _HET_GIO_CHO)


def _lay_url(msg: dict, khoa_thu) -> str:
    """Moi đường dẫn file ra khỏi payload Zalo. Trả "" nếu không có.

    Tài liệu Zalo bỏ trống payload của `message.image.received` lẫn `message.voice.received`
    (xem docs/dev/2026-08-zalo-bot-spec.md), nên thử một loạt tên trường đã thấy thay vì cược
    vào một cái rồi im lặng bỏ hết file khi cược sai. Nhận cả chuỗi lẫn dict lồng `{"url": ...}`.
    """
    for khoa in khoa_thu:
        v = (msg or {}).get(khoa)
        if isinstance(v, str) and v.startswith("http"):
            return v
        if isinstance(v, dict):
            for trong in ("url", "download_url", "file_url", "link"):
                u = v.get(trong)
                if isinstance(u, str) and u.startswith("http"):
                    return u
    return ""


def find_file(msg) -> dict:
    """The file a Zalo Bot message carries, in the shape `zalo_attachments.fetch_file` takes: {url, name, size}.
    {} when the payload holds no link. The name falls back to the last part of the link, then to "file"."""
    msg = msg if isinstance(msg, dict) else {}

    def first(d, keys):
        return next((d[k] for k in keys if isinstance(d.get(k), (str, int, float)) and not isinstance(d[k], bool)
                     and d[k] != ""), None)

    for field in _FILE_FIELDS:
        v = msg.get(field)
        if isinstance(v, list):
            v = next((x for x in v if isinstance(x, (dict, str))), None)
        holder = v if isinstance(v, dict) else {}
        url = v if isinstance(v, str) else first(holder, _LINK_KEYS)
        if not (isinstance(url, str) and url.startswith("http")):
            continue
        name = first(holder, _NAME_KEYS) or first(msg, _NAME_KEYS) or Path(unquote(urlparse(url).path)).name or "file"
        try:
            size = max(0, int(first(holder, _SIZE_KEYS) or first(msg, _SIZE_KEYS)))
        except (TypeError, ValueError, OverflowError):
            size = None
        return {"url": url, "name": str(name), "size": size}
    return {}


def _with_suffix(path: Path) -> Path:
    """A file saved without an extension (a link often has no file name) gets one from its first bytes, so the document
    reader and the image path recognise it. Unknown content keeps its name."""
    if path.suffix:
        return path
    try:
        with path.open("rb") as f:
            head = f.read(16)
        suffix = next((suf for magic, suf in _MAGIC if head.startswith(magic)), "")
        if not suffix and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            suffix = ".webp"
        if not suffix and head[:4] == b"PK\x03\x04":
            import zipfile
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
            suffix = next((suf for part, suf in _OFFICE_PARTS if any(n.startswith(part) for n in names)), ".zip")
        if not suffix:
            return path
        return path.rename(path.with_name(path.name + suffix))
    except Exception:  # noqa: BLE001 - a file we cannot name better is still a file the turn can mention
        return path


# ---- Photos and voice messages ----------------------------------------------------------------------------------------
# Owner report 2026-11-20 (PR #1642): three photos in a row were saved as 0-byte .jpg files and announced to the model as
# downloaded. Zalo's file server answered HTTP 202, or 200 with an empty body, while the photo was not ready yet, and the
# bare `client.get` wrote whatever came back. Same fault and same cure as Zalo OA (#1733, `zalo_oa_bot.ZaloOABot._download`):
# ask plainly, then with the Zalo web app's headers; an empty or 202 answer means "not ready yet" and is asked again after
# each of these waits. Kept short: the poll loop waits for it.
#
# The request goes through the gateway's own client, which honours HTTPS_PROXY: a server that reaches the internet only
# through a proxy must keep its photos and voice messages. Never `zalo_attachments.fetch_file` (direct, pinned IP) here.
MEDIA_RETRY_WAITS = (1.0, 2.0)
MEDIA_BUDGET_SECONDS = 180.0      # the whole download, retries included: the per-request timeout photos always had
_sleep = asyncio.sleep            # tests swap this for a no-op so the waits cost nothing


async def _media_tries(client, url: str, seen: dict) -> tuple:
    """(bytes, "") of the first non-empty 2xx answer that is not a 202, else (None, reason). `seen` gets the last
    answer's status, content type and size, for the failure log."""
    import zalo_oa_bot
    why = ""
    for wait in (0.0, *MEDIA_RETRY_WAITS):
        if wait:
            await _sleep(wait)
        not_ready = False
        for headers in (None, zalo_oa_bot.BROWSER_HEADERS):
            try:
                r = await client.get(url, headers=headers, timeout=httpx.Timeout(MEDIA_BUDGET_SECONDS),
                                     follow_redirects=True)
            except Exception as e:  # noqa: BLE001 - try the next way; the reason never quotes the signed link
                why = f"network error ({type(e).__name__})"
                continue
            data = r.content or b""
            seen.update(status=r.status_code, bytes=len(data),
                        type=str(r.headers.get("content-type") or "").split(";")[0].strip().lower()[:80])
            if r.status_code == 202 or (200 <= r.status_code < 300 and not data):
                not_ready = True
                continue
            if not 200 <= r.status_code < 300:
                why = f"Zalo's file server answered HTTP {r.status_code}"
                continue
            return data, ""
        if not not_ready:
            return None, why or "no answer"
    return None, "Zalo's file server answered HTTP 202 or an empty file on every try (the file was not ready)"


async def fetch_media(client, url: str, kind: str) -> tuple:
    """(bytes, content type, "") of one photo or voice-message link, or (None, "", reason). Never an empty body.

    `client` is the gateway's (proxy-honouring) client. A failure is logged with host, HTTP status, content type and byte
    count only: the link is signed, so it is never logged nor put in the reason (an httpx error message quotes it)."""
    seen = {"status": None, "type": "", "bytes": 0}
    try:
        # wait_for, not asyncio.timeout: install.sh still accepts Python 3.10, which has no asyncio.timeout, and there
        # asyncio.TimeoutError is not the builtin TimeoutError.
        data, why = await asyncio.wait_for(_media_tries(client, url, seen), MEDIA_BUDGET_SECONDS)
    except (asyncio.TimeoutError, TimeoutError):
        data, why = None, f"no file within {MEDIA_BUDGET_SECONDS:g} seconds"
    if data is None:
        print(f"[zalo {kind}] download failed: {why} (host={urlparse(url).hostname or '?'}, status={seen['status']}, "
              f"type={seen['type'] or '?'}, bytes={seen['bytes']})", file=sys.stderr)
        return None, "", why
    return data, seen["type"], ""


def not_a_recording(data: bytes, content_type: str) -> bool:
    """True when a body that should be a voice recording is an error page or an API message (HTML, JSON, XML, plain
    text). A body `stt` recognises as audio never counts, whatever its label; an unknown binary body is left to
    speech-to-text, which knows more formats than the sniffer."""
    if stt._sniff_audio(data):
        return False
    ct = str(content_type or "").split(";")[0].strip().lower()
    return (data[:64].lstrip()[:1] in (b"<", b"{", b"[") or ct.startswith("text/")
            or ct in ("application/json", "application/xml", "application/problem+json"))


def _save_new(folder: Path, stem: str, ext: str, data: bytes) -> Path:
    """Write `data` as a new file `<stem><ext>` in `folder` (`_1`, `_2`... when the name is taken). Whole or not at all:
    the bytes go to a `.part` file renamed once complete. Never an empty file. Blocking: run it off the event loop."""
    if not data:
        raise ValueError("empty file")
    folder.mkdir(parents=True, exist_ok=True)
    dest, i = folder / f"{stem}{ext}", 1
    while dest.exists():
        dest = folder / f"{stem}_{i}{ext}"
        i += 1
    part = dest.with_name(dest.name + ".part")
    try:
        part.write_bytes(data)
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)
    return dest


def _chat_type(raw, chat_id: str = "", sender_id: str = "") -> str:
    """Zalo dùng PRIVATE/GROUP, Javis dùng private/group ở mọi nơi khác (xem
    `chatbot_runtime._ly_do_im`). Quy về MỘT bảng chữ ngay tại cửa vào, chứ đừng bắt mỗi
    chỗ đọc meta phải nhớ kênh nào viết hoa.

    A MISSING type is not taken as private on trust (review of #653): a private Zalo Bot chat carries the sender's own
    id as its chat id, so a chat whose id differs from the sender's is a group. Otherwise a group id entered as a
    per-chat exception could match a group message that arrived without its type."""
    s = str(raw or "").strip().lower()
    if s.startswith("group"):
        return "group"
    if s:
        return "private"
    if chat_id and sender_id and str(chat_id) != str(sender_id):
        return "group"
    return "private"


# The turn text of an attachment from a chat whose files are not fetched (a stranger waiting for approval, or an
# account's linked chat, D6). main.py matches it to answer an account's chat that only text is taken.
NOT_FETCHED = "[Người dùng gửi một tin đính kèm qua Zalo. Javis chưa tải về vì chat này chưa được cho phép.]"

class ZaloBot(HangLuot):
    """Giữ ĐÚNG khế ước của `TelegramBot` để `chatbot_runtime` không phải biết mình đang cầm
    kênh nào. Thiếu `callback_fn` vì Zalo không có nút bấm."""

    REPORTS_DELIVERY = True         # `_send` and the file sends call `bot_delivery.note`

    def __init__(self, token, chat_id, answer_fn, command_fn=None,
                 download_dir=None, commands=None, precheck_fn=None, event_fn=None,
                 giau_trang_thai=False, stt_fn=None, cfg_fn=None, download_ok_fn=None):
        self.token = token
        # chat id -> may this chat's photos, voice messages and files be downloaded? The owner's bot (main.py) passes its
        # allow-list, so a stranger waiting for approval cannot make the server fetch, transcribe or parse anything.
        # None (a customer bot: every sender is a customer) downloads for everyone.
        self.download_ok_fn = download_ok_fn
        # Live chatbot config (#885): the names the owner gave this bot in Javis, read on every message so a rename on
        # the Chatbot page applies at once. None for the owner's own bot (main.py), which only knows its handle.
        self.cfg_fn = cfg_fn
        self.giau_trang_thai = bool(giau_trang_thai)
        self.chat_ids = parse_chat_ids(chat_id)
        # Zalo không có `setMyCommands`. Nhận tham số để chỗ gọi dùng chung một khuôn, nhưng
        # nói rõ ở đây là nó KHÔNG đẩy được menu lên app - người dùng phải tự gõ lệnh.
        self.commands = list(commands or [])
        self.answer_fn = answer_fn
        self.command_fn = command_fn
        self.callback_fn = None       # Zalo không có nút bấm inline
        self.precheck_fn = precheck_fn
        self.event_fn = event_fn
        self.download_dir = download_dir
        # Nghe tin thoại: async (bytes, tên file) -> dict như `stt.groq_nghe`. None = chưa đấu
        # (gửi tin thoại sẽ được trả lời là cần dán API key Groq ở trang Models).
        self.stt_fn = stt_fn
        # Đã kêu một lần về payload thoại không có đường dẫn file chưa (xem `_nghe_tin_thoai`).
        self._da_bao_khuon_thoai = False
        self._warned_no_file_link = False     # same one-time warning for a non-text message without a link (`_ingest_file`)
        self._task = None
        self._current = {}
        self._cho = {}
        self._stop = False
        self.status = "off"           # off | starting | polling | error | stopped
        self.last_error = ""
        self._gay_lien_tiep = 0       # số vòng getUpdates gãy LIÊN TIẾP vì lý do không rõ
        # Danh tính của chính bot này (getMe).
        self.bot_id = ""
        self.bot_username = ""        # `account_name` của Zalo, giữ tên trường cho khớp Telegram
        self.account_type = ""
        # Gói BASIC không cho bot vào nhóm. Phải phơi ra: trang Chatbot có cả một khối cấu hình
        # nhóm, và bật nó cho một con bot không bao giờ vào được nhóm là hứa suông.
        self.vao_duoc_nhom = False
        self.doc_moi_tin_nhom = False     # Zalo không có khái niệm này; giữ để khớp khế ước
        self.loi_danh_tinh = ""
        self._lan_hoi_danh_tinh = 0.0
        # Chống trùng: `getUpdates` của Zalo không có offset lẫn update_id, nên không có cách
        # nào nói với máy chủ "tin này nhận rồi". Tự nhớ id đã xử lý.
        self._da_xu_ly = set()
        self._thu_tu = deque()
        self._da_bao_khuon_la = False

    # ---- HTTP -------------------------------------------------------------------------
    def _url(self, method):
        return ZALO_API.format(token=self.token, method=method)

    async def _api(self, client, method, **payload):
        """Gọi một method, luôn trả dict. Lỗi mạng cũng thành dict để chỗ gọi chỉ xử một kiểu.

        Dict sinh từ NGOẠI LỆ mang thêm `loi_mang: True`. Cần phân biệt vì `description` của
        hai loại trông giống nhau khi đọc bằng mắt, mà xử lý thì ngược nhau: máy chủ Zalo đáp
        "Request timeout" là chuyện thường của long-poll, còn máy mình không nối được ra
        Internet cũng ra một chuỗi có chữ timeout nhưng đó là hỏng thật.
        """
        try:
            r = await client.post(self._url(method), json=payload or {})
            try:
                return r.json() or {}
            except Exception:
                return {"ok": False, "description": f"HTTP {r.status_code}", "error_code": r.status_code}
        except Exception as e:
            return {"ok": False, "description": f"{type(e).__name__}: {e}", "loi_mang": True}

    async def _send(self, client, chat, text, reply_markup=None):
        """Gửi câu trả lời, chia nhỏ theo trần 2000 ký tự.

        `reply_markup` nhận vào rồi BỎ QUA: Zalo không có nút bấm. Giữ tham số để chỗ gọi
        dùng chung `bot_gateway._dispatch` với Telegram mà không phải rẽ nhánh theo kênh.
        """
        if not str(text or "").strip() and self.giau_trang_thai:
            return
        text = text or "(không có nội dung)"
        chunks = [text[i:i + MAX_TIN] for i in range(0, len(text), MAX_TIN)] or [text]
        for chunk in chunks:
            # Markdown trước, hỏng thì gửi lại chữ trơn. Cùng vòng hai bước với Telegram, và
            # cần thật: markdown của Zalo có thẻ màu dạng {red}...{/red}, nên một dấu ngoặc
            # nhọn lạc trong câu trả lời là đủ làm cả tin bị từ chối.
            for co_md in (True, False):
                payload = {"chat_id": chat, "text": chunk}
                if co_md:
                    payload["parse_mode"] = "markdown"
                d = await self._api(client, "sendMessage", **payload)
                if d.get("ok"):
                    bot_delivery.note(True)
                    break
                if not co_md:
                    bot_delivery.note(False, str(d.get("description") or ""), unsure=bool(d.get("loi_mang")))
                    print(f"[zalo send] chữ trơn vẫn lỗi: {str(d.get('description'))[:200]}",
                          file=sys.stderr)

    async def _typing(self, client, chat):
        await self._api(client, "sendChatAction", chat_id=chat, action="typing")

    async def _giu_typing(self, client, chat):
        """Giữ chấm "đang nhập" suốt lượt. Trên Zalo đây là THỨ DUY NHẤT báo được là Javis
        đang làm việc: không sửa được tin nên không có tin trạng thái nào để cập nhật."""
        while True:
            await self._typing(client, chat)
            await asyncio.sleep(TYPING_MOI_GIAY)

    # ---- Danh tính --------------------------------------------------------------------
    async def _hoi_danh_tinh(self, client, lan=3):
        self._lan_hoi_danh_tinh = time.monotonic()
        loi = ""
        for i in range(max(1, lan)):
            d = await self._api(client, "getMe")
            me = d.get("result") or {}
            if me.get("id"):
                self.bot_id = str(me.get("id") or "")
                self.bot_username = str(me.get("account_name") or "")
                self.account_type = str(me.get("account_type") or "")
                self.vao_duoc_nhom = bool(me.get("can_join_groups"))
                self.loi_danh_tinh = ""
                return True
            loi = str(d.get("description") or "getMe lỗi")
            if i < lan - 1:
                await asyncio.sleep(2 ** i)
        self.loi_danh_tinh = (
            localefmt.chu(
                f"Không hỏi được danh tính bot từ Zalo ({loi}). Bot vẫn trả lời tin nhắn RIÊNG, "
                "nhưng trong nhóm nó không nhận ra được ai đang gọi tên mình nên sẽ im. "
                "Tắt rồi bật lại bot để thử lại.",
                f"Could not get the bot's identity from Zalo ({loi}). The bot still answers PRIVATE "
                "messages, but in groups it cannot tell who is calling it, so it stays silent. "
                "Turn the bot off and on again to retry."))
        print(f"[zalo getMe] {loi}", file=sys.stderr)
        return False

    # ---- Bóc tin đến ------------------------------------------------------------------
    def _boc_su_kien(self, data):
        """Chuẩn hoá phản hồi `getUpdates` thành list [(event_name, message)].

        Tài liệu Zalo mới chỉ công bố khuôn của WEBHOOK (`result` là MỘT sự kiện), còn phần
        `getUpdates` thì bỏ trống phần phản hồi. Nên nhận cả ba khuôn có thể có thay vì đoán
        một cái rồi im lặng bỏ hết tin khi đoán sai - loại hỏng tệ nhất ở đây, vì bot vẫn
        xanh, vẫn poll, chỉ là không bao giờ trả lời ai.

        Khuôn lạ thì kêu MỘT lần ra stderr kèm mẫu, để lần chạy thật đầu tiên tự nói cho biết
        cần sửa gì.
        """
        res = data.get("result")
        tho = []
        if isinstance(res, dict):
            if res.get("message") or res.get("event_name"):
                tho = [res]
            else:
                for khoa in ("updates", "messages", "events", "data"):
                    if isinstance(res.get(khoa), list):
                        tho = res[khoa]
                        break
        elif isinstance(res, list):
            tho = res

        ra = []
        for item in tho:
            if not isinstance(item, dict):
                continue
            msg = item.get("message")
            if not isinstance(msg, dict):
                # Có thể chính item là message (khuôn phẳng).
                msg = item if item.get("message_id") else None
            if not msg:
                continue
            ra.append((str(item.get("event_name") or SK_TEXT), msg))
        if not ra and tho and not self._da_bao_khuon_la:
            self._da_bao_khuon_la = True
            print(f"[zalo getUpdates] khuôn phản hồi lạ, không bóc được tin nào: "
                  f"{str(data)[:400]}", file=sys.stderr)
        return ra

    def _da_thay(self, mid) -> bool:
        """True nếu message_id này đã xử lý rồi. Ghi nhớ luôn nếu chưa."""
        mid = str(mid or "")
        if not mid:
            return False        # không có id thì không chống trùng được, thà trả lời hai lần
        if mid in self._da_xu_ly:
            return True
        self._da_xu_ly.add(mid)
        self._thu_tu.append(mid)
        while len(self._thu_tu) > MAX_DEDUPE:
            self._da_xu_ly.discard(self._thu_tu.popleft())
        return False

    def _build_meta(self, msg):
        chat_obj = msg.get("chat") or {}
        frm = msg.get("from") or {}
        return {
            "platform": "zalo",
            "chat_id": str(chat_obj.get("id", "") or frm.get("id", "")),
            "chat_type": _chat_type(chat_obj.get("chat_type") or chat_obj.get("type"),
                                    str(chat_obj.get("id", "") or ""), str(frm.get("id") or "")),
            "chat_title": chat_obj.get("name") or chat_obj.get("title") or "",
            "user_name": frm.get("display_name") or "",
            "username": frm.get("display_name") or "",
            "user_id": str(frm.get("id") or ""),
            "message_id": msg.get("message_id"),
            "bot_username": self.bot_username,
            "mentioned": self._co_nhac_ten(msg),
            "reply_to_bot": False,   # Zalo không cho biết tin này trả lời vào tin nào
        }

    def _co_nhac_ten(self, msg):
        """Zalo KHÔNG gửi kèm `entities`, nên chỉ còn cách so chuỗi với tên bot.

        Telegram có "@username" - một từ, ranh giới rõ. Zalo chỉ có TÊN HIỂN THỊ, mà tên hiển
        thị có khoảng trắng, nên ranh giới thật sự không tồn tại: trong "Bot Shop VN cho hỏi",
        chuỗi "Bot Shop" vẫn nằm đó dù người ta đang gọi một con bot khác.

        Chọn hướng NHẬN HƠI RỘNG: chặn khi tên bị dính liền vào chữ khác ("BotShopVN" không
        gọi "BotShop"), còn tên nối bằng khoảng trắng thì vẫn tính là được gọi. Vì hai kiểu
        sai không ngang giá nhau - nhận nhầm thì bot trả lời một câu thừa và người ta bỏ qua,
        còn bỏ sót thì bot IM khi được gọi đúng tên, và đó là lỗi im lặng không ai dò ra được.

        Hạn chế đã biết: hai bot cùng tiền tố tên trong một nhóm sẽ cùng lên tiếng. Hiện chưa
        chạm tới ai vì gói bot cơ bản của Zalo không cho bot vào nhóm.

        #885: `getMe` only returns the handle (`account_name`, e.g. "bot.VDKyGxQvc"), while people tag the bot by its
        display name ("@Bot Nori VQT Piano"), which no Zalo API returns. So a tag also counts when "@" is followed by
        a name the owner gave this bot in Javis (`_ten_tag`). Those names need the "@": a bare "Nori" in a group is
        often a person, and the reply policy already handles bare names with its own rules.
        """
        s = " ".join(str(msg.get("text") or msg.get("caption") or "").split())
        ten = str(self.bot_username or "").strip()
        if ten and re.search(re.escape(ten) + _HET_TU, s, re.I):
            return True
        return any(re.search("@ ?" + re.escape(t) + _HET_TU, s, re.I) for t in self._ten_tag())

    def _ten_tag(self):
        """Names a group tag may carry for this bot: its Javis name, the same name with Zalo's mandatory "Bot "
        prefix (Zalo requires a bot name to start with "Bot"), and the owner's call names. Whitespace collapsed."""
        try:
            cfg = (self.cfg_fn() if self.cfg_fn else None) or {}
        except Exception:  # noqa: BLE001 - a config read error only drops the extra names
            cfg = {}
        rp = cfg.get("reply_policy") if isinstance(cfg.get("reply_policy"), dict) else {}
        out = []
        for n in [cfg.get("name")] + list(rp.get("aliases") or []):
            n = " ".join(str(n or "").split())
            if not n:
                continue
            out.append(n)
            if not n.lower().startswith("bot "):
                out.append("Bot " + n)
        return out

    # ---- File người dùng gửi lên ------------------------------------------------------
    async def _nghe_tin_thoai(self, client, msg, caption):
        """Tin thoại Zalo -> chữ -> chạy như câu user gõ tay. Trả chuỗi đưa vào lượt chat.

        Khác Telegram ở đúng khâu LẤY FILE: Zalo không có `getFile`, cả bộ method công bố
        cũng không có cái nào tải file, nên đường duy nhất là URL nằm sẵn trong payload. Mà
        payload thật của `message.voice.received` thì tài liệu Zalo bỏ trống (xem câu hỏi mở
        trong docs/dev/2026-08-zalo-bot-spec.md), nên thử một loạt tên trường như đã làm với
        ảnh, và khi trượt hết thì IN NGUYÊN payload ra stderr một lần - lần chạy thật đầu
        tiên tự nói cho biết trường tên gì, thay vì để lỗi này im lặng mãi.
        """
        if not self.stt_fn:
            return stt.loi_thanh_dong("thieu_key")
        url = _lay_url(msg, ("voice_url", "voice", "audio_url", "audio", "file_url", "url"))
        if not url:
            if not self._da_bao_khuon_thoai:
                self._da_bao_khuon_thoai = True
                print(f"[zalo voice] không tìm ra đường dẫn file thoại trong payload: "
                      f"{str(msg)[:400]}", file=sys.stderr)
            return stt.loi_thanh_dong("loi", "Zalo không kèm đường dẫn file ghi âm nên Javis "
                                             "không tải về nghe được")
        # Never hand speech-to-text an empty body or an error page: it would fail or "hear" nothing, and the note would
        # blame the listening step for a download that never brought the recording.
        data, ctype, why = await fetch_media(client, url, "voice")
        if data is None:
            return (f"[The user sent a voice message on Zalo, but Javis could NOT download the recording ({why}). Javis "
                    "has not heard it: do not guess what it says; ask them to send it again or type it.]")
        if not_a_recording(data, ctype):
            print(f"[zalo voice] downloaded body is not a recording (type={ctype or '?'}, {len(data)} bytes), dropped",
                  file=sys.stderr)
            return ("[The user sent a voice message on Zalo, but Zalo's file server returned an error page instead of the "
                    "recording. Javis has not heard it: do not guess what it says; ask them to send it again or type it.]")
        if len(data) > MAX_TAI_MB * 1024 * 1024:
            return stt.loi_thanh_dong("qua_lon", f"({len(data) // (1024 * 1024)}MB, "
                                                 f"trần tải về của Javis là {MAX_TAI_MB}MB)")
        ten = f"zalo_{msg.get('message_id') or int(time.time())}.ogg"
        try:
            kq = await self.stt_fn(data, ten)
        except Exception as e:
            kq = {"ok": False, "noi_voi_javis": stt.loi_thanh_dong("loi", f"{type(e).__name__}: {e}")}
        if not (kq or {}).get("ok"):
            return (kq or {}).get("noi_voi_javis") or stt.loi_thanh_dong("loi")
        # Caption là LỆNH thì để `_caption_command_text` đưa nó lên đầu; ghép ở đây nữa là
        # lệnh xuất hiện hai lần trong cùng một lượt.
        khoi = stt.khoi_thoai(kq.get("text"), "Zalo")
        return khoi + ("\n" + caption if caption and not caption.startswith("/") else "")

    def _inbox(self, msg) -> Path:
        """Where this chat's incoming files are saved: the inbox of the brain its session runs on."""
        chat = str((msg.get("chat") or {}).get("id", ""))
        ddir = self.download_dir(chat) if callable(self.download_dir) else self.download_dir
        return Path(ddir) if ddir else Path("zalo-inbox")

    async def _ingest_file(self, ev, msg, with_caption):
        """A message that is not text, a photo, a sticker or a voice message -> the line(s) for the engine.

        With a link in the payload the file is downloaded (public https only, size cap, see `zalo_attachments`) and a PDF,
        Word or Excel file is turned into text, so every brain reads it. Without one the turn still runs, on a note that
        says the content never reached the bot: the model then asks for a photo or typed text instead of the silence
        this branch used to be."""
        info = find_file(msg)
        if not info:
            if not self._warned_no_file_link:
                self._warned_no_file_link = True
                print(f"[zalo file] no file link in the payload of {ev}: {str(msg)[:400]}", file=sys.stderr)
            return with_caption(
                "[Người dùng vừa gửi qua Zalo một file hoặc một loại tin mà Zalo Bot KHÔNG chuyển nội dung cho bot. Javis "
                "không nhận được nó và không biết bên trong có gì. Hãy nói thật điều đó trong một câu ngắn, rồi nhờ họ dán "
                "nội dung thành chữ hoặc gửi ảnh chụp. Không đoán nội dung.]")
        import zalo_attachments
        saved, why = await zalo_attachments.fetch_file(info, self._inbox(msg))
        if not saved:
            return with_caption(f"[Người dùng gửi file '{info['name']}' qua Zalo nhưng Javis không tải về được: {why}. "
                                "Hãy nói thật điều đó, không đoán nội dung.]")
        saved = _with_suffix(saved)
        if saved.suffix.lower() in _IMAGE_SUFFIXES:
            return with_caption(f"[Người dùng gửi một ảnh qua Zalo, đã tải về: {saved}]")
        return with_caption(await asyncio.to_thread(zalo_attachments.turn_text, saved))

    async def _ingest_attachment(self, client, ev, msg):
        """Tải ảnh và file người dùng gửi về inbox của brain / nghe tin thoại, trả chuỗi cho engine."""
        caption = str(msg.get("caption") or (msg.get("text") if ev != SK_TEXT else "") or "").strip()

        def _with_cap(s):
            return s + ("\n" + caption if caption else "")

        if ev != SK_TEXT and self.download_ok_fn and not self.download_ok_fn(str((msg.get("chat") or {}).get("id", ""))):
            # Not allowed yet: nothing is fetched. The line only keeps the turn alive so the precheck answers this
            # person (the owner's bot replies with the pairing code).
            return _with_cap(NOT_FETCHED)
        if ev == SK_STICKER:
            return _with_cap("[Người dùng gửi một sticker Zalo. Không có nội dung chữ để đọc.]")
        if ev == SK_VOICE:
            # Tin thoại đi ĐƯỜNG RIÊNG: nghe thành chữ rồi chạy như một câu hỏi, không tải về
            # đĩa rồi báo "đã tải về path" - người ta ghi âm để RA LỆNH, không phải để gửi
            # Javis một file .ogg.
            return await self._nghe_tin_thoai(client, msg, caption)
        if ev == SK_TEXT:
            return None
        if ev != SK_ANH:
            return await self._ingest_file(ev, msg, _with_cap)

        url = _lay_url(msg, ("photo_url", "photo", "image_url", "url", "file_url"))
        if not url:
            return _with_cap("[Người dùng gửi một ảnh qua Zalo nhưng Javis không lấy được "
                             "đường dẫn ảnh.]")
        # Nothing is written or announced as downloaded unless it is a real image: an empty body, an error page or a
        # 202 "not ready" answer used to be saved as a 0-byte .jpg the model was told it could look at (2026-11-20).
        data, ctype, why = await fetch_media(client, url, "photo")
        if data is None:
            return _with_cap(f"[The user sent a photo on Zalo, but Javis could NOT download it ({why}). Javis has not seen "
                             "this photo: do not claim to have seen it; say the download failed and ask them to send it "
                             "again.]")
        if len(data) > MAX_TAI_MB * 1024 * 1024:
            return _with_cap(f"[Người dùng gửi một ảnh lớn hơn {MAX_TAI_MB}MB, Javis không "
                             "tải về.]")
        import image_vision
        if not image_vision.sniff_image_type(data[:16]):
            print(f"[zalo photo] downloaded body is not JPEG/PNG/GIF/WebP (type={ctype or '?'}, {len(data)} bytes), "
                  "dropped", file=sys.stderr)
            return _with_cap("[The user sent a photo on Zalo, but what Zalo's file server returned is NOT a readable "
                             "image (an error page or an unsupported format). Javis has not seen this photo: do not claim "
                             "to have seen it; ask them to send it again or send a screenshot.]")
        import zalo_oa_bot
        # Named by its first bytes (#1733): a PNG behind a ".jpg" link is saved as .png, so the vision path reads it right.
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", f"zalo_{msg.get('message_id') or int(time.time())}")
        try:
            dest = await asyncio.to_thread(_save_new, self._inbox(msg), stem,
                                           zalo_oa_bot.file_extension(data, ctype, url, image=True), data)
        except OSError as e:
            return _with_cap(f"[The user sent a photo on Zalo, but Javis could not save it ({type(e).__name__}). Javis has "
                             "not seen this photo: do not claim to have seen it.]")
        return _with_cap(f"[Người dùng gửi một ảnh qua Zalo, đã tải về: {dest}]")

    async def send_text(self, chat, text):
        """Gửi MỘT tin chữ và nói kết quả: (ok, lỗi). Cùng lý do với `TelegramBot.send_text`."""
        text = str(text or "").strip()
        if not text:
            return False, "tin rỗng"
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
            for chunk in [text[i:i + MAX_TIN] for i in range(0, len(text), MAX_TIN)]:
                loi = ""
                for co_md in (True, False):
                    payload = {"chat_id": chat, "text": chunk}
                    if co_md:
                        payload["parse_mode"] = "markdown"
                    d = await self._api(client, "sendMessage", **payload)
                    if d.get("ok"):
                        loi = ""
                        break
                    loi = str(d.get("description") or "Zalo từ chối")
                    if d.get("loi_mang"):
                        return False, loi
                if loi:
                    return False, loi
        return True, ""

    async def send_file(self, path, caption="", chat=None):
        """Gửi một file ra Zalo. Trả (ok, error).

        Zalo Bot chỉ có `sendPhoto`, và tài liệu ghi tham số `photo` là "đường dẫn hình ảnh"
        mà không nói rõ có nhận upload trực tiếp hay bắt buộc URL công khai. Nên: THỬ đẩy
        multipart, hỏng thì nói thật lý do. Không có `sendDocument` nào cả, nên PDF, bảng
        tính và tài liệu KHÔNG gửi ra được - phải nói thẳng chứ không im lặng nuốt file.
        """
        chat = chat or (self.chat_ids[0] if self.chat_ids else "")
        if not chat:
            return False, "Chưa cấu hình chat_id"
        p = Path(str(path))
        try:
            if not p.is_file():
                return False, f"File không tồn tại: {path}"
            noi_dung = p.read_bytes()
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"
        if p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            return False, ("Zalo Bot chưa có API gửi tài liệu (chỉ có sendPhoto), nên không gửi "
                           f"được {p.name} qua Zalo")
        data = {"chat_id": chat}
        if caption:
            data["caption"] = str(caption)[:2000]
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as c:
            try:
                r = await c.post(self._url("sendPhoto"), data=data,
                                 files={"photo": (p.name, noi_dung)})
                d = {}
                try:
                    d = r.json() or {}
                except Exception:
                    pass
                if d.get("ok"):
                    return True, ""
                return False, (str(d.get("description") or f"sendPhoto HTTP {r.status_code}") +
                               " (Zalo có thể chỉ nhận ảnh qua URL công khai)")
            except Exception as e:
                return False, f"{type(e).__name__}: {e}"

    # ---- Một lượt ---------------------------------------------------------------------
    async def _handle_turn(self, client, chat, text, meta=None):
        await self._typing(client, chat)
        files = []
        # Zalo không sửa và không xoá được tin, nên KHÔNG có tin trạng thái nào. Thứ duy nhất
        # nói được "đang làm" là chấm "đang nhập", và nó không mang được chữ. Dòng vết công cụ
        # vì vậy đi KÈM câu trả lời: một tin cho cả lượt, không có gì phải dọn.
        giu = asyncio.create_task(self._giu_typing(client, chat))
        t0 = time.monotonic()
        tools = []

        async def progress(txt):
            ten = ten_tool(txt)
            if ten and ten not in tools:
                tools.append(ten)

        try:
            try:
                reply = await self.answer_fn(text, meta, progress)
            except asyncio.CancelledError:
                return   # /stop tự báo, không gửi trùng
            except Exception as e:
                print(f"[zalo lượt hỏng] {type(e).__name__}: {e}", file=sys.stderr)
                # Chế độ người thật: trục trặc kỹ thuật không gửi gì cho khách (chủ repo 15/10/2026).
                from telegram_bot import _im_khi_hong
                reply = (_im_khi_hong() if self.giau_trang_thai
                         else f"⚠ Lỗi: {type(e).__name__}: {e}")
            im_lang = False
            if isinstance(reply, dict):
                files = reply.get("files") or []
                im_lang = bool(reply.get("im_lang"))
                reply = reply.get("text") or ""
            if im_lang and not str(reply or "").strip() and not files:
                return
            # Dòng vết chỉ dành cho bot của CHỦ. Bot chuyên trách nói với khách thì tuyệt đối
            # không lộ ra công cụ nào đã chạy.
            if not self.giau_trang_thai:
                reply = with_trace(reply, tools, time.monotonic() - t0)
            if str(reply or "").strip() or not files:
                await self._send(client, chat, reply)
            for f in files:
                fpath, fcap = (f.get("path"), f.get("caption", "")) if isinstance(f, dict) else (f, "")
                ok, err = await self.send_file(fpath, fcap, chat=chat)
                bot_delivery.note(ok, err)
                if not ok:
                    print(f"[zalo gửi file] {fpath}: {err}", file=sys.stderr)
                    if not self.giau_trang_thai:
                        await self._send(client, chat,
                                         f"⚠ Không gửi được file {Path(str(fpath)).name}: {err}")
        finally:
            giu.cancel()

    # ---- Vòng nhận tin ----------------------------------------------------------------
    async def _loop(self):
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
            # Webhook bật thì long-poll không nhận được gì. Xoá trước (no-op nếu chưa đặt).
            await self._api(client, "deleteWebhook")
            await self._hoi_danh_tinh(client)
            # Tin tồn trước lúc bật: nuốt một vòng rồi mới chạy thật, để bật bot lên không bị
            # dội lại mấy câu hỏi từ hôm trước như thể vừa mới hỏi.
            try:
                for _, msg in self._boc_su_kien(await self._api(client, "getUpdates", timeout=1)):
                    self._da_thay(msg.get("message_id"))
            except Exception:
                pass
            print(f"[zalo] bot started (chat_id={','.join(self.chat_ids) or 'mọi người'})",
                  file=sys.stderr)
            self.status = "polling"
            while not self._stop:
                try:
                    _t0 = time.monotonic()
                    d = await self._api(client, "getUpdates", timeout=25)
                    if not d.get("ok") and _la_het_gio_cho(d):
                        # Vòng rảnh: máy chủ sống, token còn tốt, chỉ là không ai nhắn. Thẻ bot
                        # phải SẠCH sau nhịp này - nó vừa là bằng chứng đường đi vẫn thông, nên
                        # nó cũng xoá luôn lỗi cũ nếu vòng trước có lỗi thật.
                        self.status = "polling"
                        self.last_error = ""
                        # Poll lại NGAY nếu Zalo vừa giữ đủ lâu (long-poll chạy đúng). Nếu nó
                        # đáp gần như tức thì (không tôn trọng `timeout`) thì phải tự ghìm lại,
                        # kẻo vòng lặp nện API vài lần mỗi giây rồi ăn 429 thật.
                        _lau = time.monotonic() - _t0
                        self._gay_lien_tiep = 0
                        if _lau < 5:
                            await asyncio.sleep(2)
                        continue
                    if not d.get("ok"):
                        ma = d.get("error_code")
                        mo_ta = str(d.get("description") or localefmt.chu("getUpdates lỗi", "getUpdates failed"))
                        if ma in _MA_CAN_NGUOI:
                            # Chủ phải ra tay: sai token, bot bị xoá, gọi quá dày. Đỏ thẻ NGAY,
                            # vì chỉ nhóm này mới nói được cho chủ một việc cụ thể để làm.
                            self._gay_lien_tiep = 0
                            self.status = "error"
                            self.last_error = mo_ta
                            # 429 là hạn mức, không phải hỏng: nghỉ dài hơn hẳn rồi thử lại. Zalo
                            # chưa công bố con số hạn mức nào nên đây là chỗ duy nhất biết được.
                            await asyncio.sleep(60 if ma == 429 else 10)
                            continue
                        # Không rõ là chuyện gì. Một vòng gãy lẻ là chuyện của đường truyền chứ
                        # không phải chuyện của người chủ, mà đỏ thẻ vì nó thì cái thẻ mất giá
                        # trị đúng như hồi nó đỏ vì mỗi vòng rảnh. Chỉ đỏ khi gãy LIÊN TIẾP.
                        self._gay_lien_tiep += 1
                        if self._gay_lien_tiep >= _NGUONG_DO_THE:
                            self.status = "error"
                            self.last_error = localefmt.chu(f"{mo_ta} (gãy {self._gay_lien_tiep} vòng liên tiếp)",
                                                            f"{mo_ta} (failed {self._gay_lien_tiep} rounds in a row)")
                        else:
                            print(f"[zalo] getUpdates gãy vòng {self._gay_lien_tiep}: {mo_ta[:160]}",
                                  file=sys.stderr)
                        await asyncio.sleep(min(10, 2 * self._gay_lien_tiep))
                        continue
                    self.status = "polling"
                    self.last_error = ""
                    self._gay_lien_tiep = 0
                    if not self.bot_id and time.monotonic() - self._lan_hoi_danh_tinh > 60:
                        await self._hoi_danh_tinh(client, lan=1)
                    for ev, msg in self._boc_su_kien(d):
                        if (msg.get("from") or {}).get("is_bot"):
                            continue      # tin của chính bot dội lại
                        if self._da_thay(msg.get("message_id")):
                            continue
                        meta = self._build_meta(msg)
                        chat = meta["chat_id"]
                        if not chat:
                            continue
                        if meta["chat_type"] != "private":
                            await self._bao_su_kien(meta)
                        if self.chat_ids and chat not in self.chat_ids:
                            await self._send(client, chat, "Bạn không có quyền dùng bot Javis này.")
                            continue
                        text = str(msg.get("text") or "").strip()
                        # A file event may carry its caption as `text`: the file must not be lost to it.
                        if not text or (ev not in _KNOWN_EVENTS and find_file(msg)):
                            from telegram_bot import _caption_command_text
                            ingested = await self._ingest_attachment(client, ev, msg) or ""
                            text = _caption_command_text(ingested, msg.get("caption") or text)
                        if not text:
                            continue
                        await self._dispatch(client, chat, text, meta)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"[zalo loop] {type(e).__name__}: {e}", file=sys.stderr)
                    await asyncio.sleep(5)
            print("[zalo] bot stopped", file=sys.stderr)

    async def _bao_su_kien(self, meta):
        """Nhóm: báo lên hàng chờ duyệt của trang Chatbot. Zalo không có tin dịch vụ kiểu
        "bot vừa được thêm vào nhóm", nên đường duy nhất biết một nhóm tồn tại là có tin từ
        đó về."""
        if not self.event_fn:
            return
        try:
            await self.event_fn("thay_nhom", {
                "chat_id": meta.get("chat_id", ""),
                "chat_title": meta.get("chat_title", ""),
                "chat_type": meta.get("chat_type", ""),
                "chat_id_moi": "",
            })
        except Exception as e:
            print(f"[zalo sự kiện nhóm] {type(e).__name__}: {e}", file=sys.stderr)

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
