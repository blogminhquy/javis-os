"""Phần dùng chung của MỌI cổng bot nhắn tin (Telegram, Zalo, và kênh nào tới sau).

Vì sao có file này thay vì chép sang mỗi kênh một bản: hàng đợi lượt, luật `/stop`, cổng
precheck và dòng vết công cụ đều là **luật hành vi của Javis**, không phải chi tiết của một
nhà cung cấp. Chép sang bản thứ hai là bảo đảm hai bản trôi lệch, và chỗ lệch sẽ là chỗ ít
được nhìn nhất: bot chuyên trách nói chuyện với người lạ.

Ranh giới: file này KHÔNG biết gì về HTTP, endpoint hay khuôn JSON của bất kỳ nhà cung cấp
nào. Mỗi lớp kênh tự lo `_send`, `_handle_turn`, `_loop` và cách bóc tin đến; đổi lại nó
được dùng chung phần trên.
"""
from __future__ import annotations

import asyncio
import contextlib
import re
import sys
import time

import bot_delivery
import localefmt
import steer_inbox

# ---- Dòng vết công cụ ----------------------------------------------------------------
MAX_VET_TOOL = 6        # số tên công cụ hiện trên dòng vết, dư thì gộp thành "+n"
# Tên công cụ nằm trong các chuỗi tiến trình do main.py bắn ra: "⚙ Đang gọi: X",
# "⚙ Đang gọi công cụ: X", "⚙ Đang dùng công cụ: X". Bắt chung một khuôn để thêm engine mới
# không phải sửa ở đây.
RE_TEN_TOOL = re.compile(r"^⚙[^:]*:\s*(.+)$")


MAX_TEN_TOOL = 40       # một tên trên dòng vết; dài hơn là đã lọt thứ không phải tên

# Loại việc → nhãn người đọc được. Cùng họ tên với LOAI trong dashboard/chat-steps.js.
_NHAN_LOAI = (
    (re.compile(r"^(bash|shell|command_execution|local_shell_call|run_shell_command|"
                r"run_terminal_command|run_command|exec)$"), "Chạy lệnh"),
    (re.compile(r"^(websearch|web_search|web_search_call|google_search|search_web)$"),
     "Tìm trên web"),
    (re.compile(r"^(webfetch|web_fetch|read_url_content|fetch_url)$"), "Đọc web"),
)
# Thứ trông như CÂU LỆNH chứ không phải tên công cụ: có khoảng trắng, hoặc là đường dẫn.
_GIONG_LENH = re.compile(r"\s|^[/\\~.]")


def nhan_ngan(ten) -> str:
    """Tên công cụ → nhãn ngắn cho dòng trạng thái/dòng vết của bot.

    Bug 2026-09-28 (Telegram, engine Codex): dòng vết in nguyên
    `/bin/sh -lc "sed -n '1,260p' skills/..."` vì Codex lấy câu lệnh làm tên. Dòng vết nằm lại
    vĩnh viễn trong chat nên chỉ được chứa TÊN việc; lệnh cụ thể không phải việc của nó.
    Tên thường (pos_statistics, Read) giữ nguyên, tên MCP bỏ tiền tố máy chủ."""
    t = str(ten or "").strip().strip("`").strip()
    if not t:
        return ""
    m = re.match(r"^mcp__.+?__(.+)$", t)
    if m:
        t = m.group(1)
    for mau, nhan in _NHAN_LOAI:
        if mau.match(t.lower()):
            return nhan
    if _GIONG_LENH.search(t):
        return "Chạy lệnh"
    return t if len(t) <= MAX_TEN_TOOL else t[:MAX_TEN_TOOL - 1] + "…"


def ten_tool(txt) -> str:
    """Bóc tên công cụ từ một chuỗi tiến trình, đã rút thành nhãn ngắn (`nhan_ngan`).
    "" nếu chuỗi đó không nói về công cụ nào."""
    m = RE_TEN_TOOL.match(str(txt or "").strip())
    return nhan_ngan(m.group(1)) if m else ""


# Issue #1893 (2026-11-27): the tool trail under every answer clutters a phone chat for someone who only logs a meal.
# One switch for every owner chat channel (settings.chat.tool_trace), read through this hook, which main.py points at
# the settings. Customer-facing bots never show a trail, whatever the switch says.
# 2026-12-01: OFF unless the owner turns it on. Owners kept finding the line under every phone answer after the switch
# shipped default-on, and on Zalo the underscores in tool names turned into italics. The progress area of the web chat
# still shows every tool; the trail is an opt-in for owners who want that on their phone too.
def _trace_default() -> bool:
    return False


trace_on = _trace_default


def set_trace_source(fn) -> None:
    """Point `trace_on` at a callable returning whether owner channels show the tool trail."""
    global trace_on
    trace_on = fn if callable(fn) else _trace_default


def with_trace(reply, tools, giay) -> str:
    """The answer with the tool trail under it, or the answer alone when the owner turned the trail off."""
    text = str(reply or "")
    if not trace_wanted():
        return text
    return ((text.rstrip() + "\n\n") if text.strip() else "") + dong_vet(tools, giay)


def trace_wanted() -> bool:
    try:
        return bool(trace_on())
    except Exception:  # noqa: BLE001 - a broken settings read keeps the default (off)
        return False


def dong_vet(tools, giay) -> str:
    """Dòng tổng kết một lượt, thứ sẽ NẰM LẠI trong chat vĩnh viễn.

    Vì nó ở lại nên nó phải nói được một điều thật, chứ không phải một dòng rác. Lượt có gọi
    công cụ thì liệt kê tên: đó đúng là bằng chứng Javis chạm vào dữ liệu thật (POS, quảng
    cáo, file) chứ không trả lời chay. Lượt không gọi gì thì nói thẳng là trả lời trực tiếp -
    cũng là thông tin, và là thông tin người dùng cần để biết có nên tin con số vừa đọc không.
    """
    giay = max(0.0, float(giay))
    s = f"{giay:.0f}s" if giay < 60 else f"{int(giay // 60)}m{int(giay % 60):02d}s"
    if not tools:
        return f"✓ Trả lời trực tiếp · {s}"
    ten = list(tools)[:MAX_VET_TOOL]
    du = f" +{len(tools) - len(ten)}" if len(tools) > len(ten) else ""
    return "⚙ " + " · ".join(ten) + du + f" · {s}"


# ---- Whitelist -----------------------------------------------------------------------
def parse_chat_ids(raw):
    """"111, 222" hoặc [111, 222] -> ["111", "222"]. Rỗng = KHÔNG giới hạn ai."""
    if not raw:
        return []
    if isinstance(raw, (list, tuple, set)):
        items = raw
    else:
        items = str(raw).replace(";", ",").split(",")
    return [str(x).strip() for x in items if str(x).strip()]


# ---- Hàng đợi lượt trả lời -----------------------------------------------------------
MAX_CHO_TIN = 5         # trần số tin gom lại khi bot đang bận (chống spam làm phình bộ nhớ)
MAX_CHO_KY_TU = 4000


def noi_tin(texts):
    """Gộp nhiều tin của một người thành MỘT lượt, giữ thứ tự, nối bằng xuống dòng, trong trần
    MAX_CHO_KY_TU ký tự. Dùng cho kênh tự gom ngoài hàng đợi này (Zalo cá nhân chờ khách nhắn xong).

    Khác hàng đợi lúc bot bận (giữ MAX_CHO_TIN tin ĐẦU để chống spam làm phình bộ nhớ): ở đây khách
    hay mở bằng vài câu chào rồi mới hỏi, nên giữ các tin MỚI NHẤT vừa trần ký tự. Giữ tin đầu thì
    7 tin "Thầy ơi / cho em hỏi / ..." tới bot chỉ còn 5 câu chào, mất đúng câu hỏi."""
    giu, tong = [], 0
    for t in reversed([str(x or "") for x in (texts or [])]):
        if tong + len(t) > MAX_CHO_KY_TU:
            continue
        giu.append(t)
        tong += len(t)
    return "\n".join(reversed(giu))


# What one message's meta says about the WHOLE conversation (the ad a customer tapped, the post a comment sits under).
# Messages gathered into one turn keep only the last one's meta, so these are carried over from the earlier ones.
CONVERSATION_META_KEYS = ("ad", "conversation_metadata")
# A clip one message of the turn carries (Messenger `video_url`, Telegram `video_path`). Issue #2101: a video and then
# "what is wrong with it" in one gathered turn kept only the text's meta, so the bot never watched the clip. The newest
# clip wins, as in a personal Zalo merged turn (`zalo_personal_channel.gop_tin`).
TURN_MEDIA_KEYS = ("video_url", "video_path")


RECEIVED_TIMES_MAX = 40   # arrival times a merged turn keeps (gathered and queued messages together)


def received_times(meta) -> list:
    """When each message of one turn reached Javis: `received_times` of a merged turn, else its one `received_at`."""
    if not isinstance(meta, dict):
        return []
    raw = meta.get("received_times")
    if not isinstance(raw, list):
        raw = [meta.get("received_at")]
    out = []
    for t in raw:
        try:
            if t is not None and t != "":
                out.append(float(t))
        except (TypeError, ValueError):
            pass
    return out


def merge_meta(old, new):
    """`new` (the latest message's meta), plus the conversation-wide keys only an earlier gathered message carried.
    Review of 2026-11-29: a customer who tapped an ad and wrote again within the quiet wait lost the ad card.

    `received_times` keeps when EVERY merged message arrived (issue #2132 review): the channel's automatic reply answers
    the first message of a turn, so the staff step-aside test (`chatbot_runtime.staff_yielding`) must see that one too,
    not only the last message's `received_at`."""
    if not isinstance(old, dict) or not old:
        return new
    if not isinstance(new, dict) or not new:
        return old
    out = dict(new)
    if old.get("ad") and not out.get("ad"):
        out["ad"] = old["ad"]
    if old.get("recordings"):
        out["recordings"] = list(old["recordings"]) + list(new.get("recordings") or [])
    if not any(new.get(k) for k in TURN_MEDIA_KEYS):
        for k in TURN_MEDIA_KEYS:
            if old.get(k):
                out[k] = old[k]
    if isinstance(old.get("conversation_metadata"), dict) and old["conversation_metadata"]:
        out["conversation_metadata"] = {**old["conversation_metadata"], **(out.get("conversation_metadata") or {})}
    times = sorted(set(received_times(old) + received_times(new)))
    if times:
        # Over the cap, keep the first arrival (what an automatic reply answers) and the latest ones.
        out["received_times"] = times if len(times) <= RECEIVED_TIMES_MAX else times[:1] + times[-(RECEIVED_TIMES_MAX - 1):]
    return out


def queue_sender(meta) -> str:
    """The group member a queued message is from ("" in a private chat, or when the channel does not say). Issue #2372:
    messages queued while a group's turn runs are merged per member, never into another member's turn."""
    m = meta if isinstance(meta, dict) else {}
    if str(m.get("chat_type") or "private") == "private":
        return ""
    return str(m.get("user_id") or m.get("username") or "")


MAX_QUEUED_MEMBERS = 20   # group members with their own queued turn behind the first one (a stranger flood stays bounded)
GATHER_MAX_TEXTS = 20   # messages gathered while waiting for a customer to finish (noi_tin trims by characters)
GATHER_CAP_S = 60       # never wait longer than this in total, however often the customer keeps sending
ARRIVING_TICK_S = 0.25  # how often a due gathering looks again while a message of its chat is still arriving


def arrival_key(meta) -> float:
    """Sort key of one gathered message: when it reached Javis (`received_at`). A photo still downloading joins the turn
    after the words typed behind it, but is read before them, in the order the customer sent them. A channel that does
    not say when keeps the order of dispatch (equal keys, stable sort)."""
    try:
        return float((meta or {}).get("received_at"))
    except (TypeError, ValueError):
        return float("inf")


def sent_earlier(meta, than) -> bool:
    """`meta` is of a message that reached Javis before the one of `than` (both say when), though dispatched after it."""
    a, b = (meta or {}).get("received_at"), (than or {}).get("received_at")
    try:
        return a is not None and b is not None and float(a) < float(b)
    except (TypeError, ValueError):
        return False


class HangLuot:
    """Mixin: điều phối lượt trả lời theo từng chat.

    Lớp dùng nó phải có sẵn: `_send(client, chat, text)`, `_handle_turn(client, chat, text,
    meta)`, và các thuộc tính `command_fn`, `precheck_fn`, `giau_trang_thai`, `_current`,
    `_cho`, `_stop`.
    """

    # Who may use this bot at all: gate_fn(text, meta) -> None (allowed) or {"reply": ...} (refused, "" = stay quiet).
    # Set by `owner_channels` on the owner's channels. It runs before commands, /stop and attachments, where
    # `precheck_fn` runs after them (a customer bot answers /id to people it does not talk to yet).
    gate_fn = None

    # True on a class whose sends call `bot_delivery.note`: the inbox then shows whether an answer went out (issue
    # #2814). A class that does not report keeps its answers without a mark.
    REPORTS_DELIVERY = False

    async def _refused(self, client, chat, meta) -> bool:
        """True when `gate_fn` turns this sender away; its reply, if any, is sent here. Fails CLOSED: a gate that breaks
        lets nobody in. A channel calls it before it downloads or transcribes anything, `_dispatch` calls it again."""
        if self.gate_fn is None:
            return False
        try:
            refusal = self.gate_fn("", meta or {})
        except Exception as e:  # noqa: BLE001
            print(f"[bot gate] {type(e).__name__}: {e}", file=sys.stderr)
            return True
        if refusal is None:
            return False
        reply = str((refusal or {}).get("reply") or "")
        if reply:
            await self._send(client, chat, reply)
        return True

    async def send_files(self, files, chat, ready=None):
        """Send the files of one answer in order. An async generator of (files, ok, error), one item per message that
        carried files. `ready()` is asked right before each message; False ends the sending there. A channel that can
        carry several photos in one message overrides this."""
        import bot_images
        for f in files or []:
            if ready and not ready():
                return
            path, caption = bot_images.path_and_caption(f)
            ok, err = await self.send_file(path, caption, chat=chat)
            bot_delivery.note(ok, err)
            if not ok:
                print(f"[{type(self).__name__} send file] {err}", file=sys.stderr)
            yield [f], ok, err

    @property
    def _steer_meta(self):
        """chat -> meta of the latest message held for its running turn (created on first use: the channel classes
        build their own __init__)."""
        d = self.__dict__.get("_steer_meta_d")
        if d is None:
            d = self.__dict__["_steer_meta_d"] = {}
        return d

    @property
    def _gathering(self):
        """chat -> {texts: [(arrival_key, text)], meta, last, start} while a customer bot waits for that chat to go quiet
        (issue #1873)."""
        d = self.__dict__.get("_gathering_d")
        if d is None:
            d = self.__dict__["_gathering_d"] = {}
        return d

    @property
    def _queued_members(self):
        """chat -> [{texts, meta}] of other group members queued behind the turn in `_cho` (issue #2372), in order."""
        d = self.__dict__.get("_queued_members_d")
        if d is None:
            d = self.__dict__["_queued_members_d"] = {}
        return d

    @property
    def _arriving(self):
        """chat -> how many of its messages were accepted but not dispatched yet (see `arriving`)."""
        d = self.__dict__.get("_arriving_d")
        if d is None:
            d = self.__dict__["_arriving_d"] = {}
        return d

    @contextlib.contextmanager
    def arriving(self, chat):
        """Wrap one incoming message from the moment the channel accepts it until it is dispatched. Issue #2101: a photo
        still downloading, or a voice message being heard, took longer than the quiet wait, so the words typed right
        after it were answered alone and the photo got a second reply. A gathering turn of the same chat now waits for
        it (never past GATHER_CAP_S), as personal Zalo, which reads the whole burst before it answers."""
        d = self._arriving
        d[chat] = d.get(chat, 0) + 1
        try:
            yield
        finally:
            n = d.get(chat, 0) - 1
            if n > 0:
                d[chat] = n
            else:
                d.pop(chat, None)

    def _quiet_wait(self, chat, meta) -> float:
        """Seconds a customer bot waits for this chat to go quiet. `quiet_wait_fn` is set by chatbot_runtime on customer
        bots only; an owner bot, or a transport built without it (tests), answers at once as before."""
        fn = getattr(self, "quiet_wait_fn", None)
        if not (self.giau_trang_thai and callable(fn)):
            return 0.0
        try:
            return max(0.0, min(float(GATHER_CAP_S), float(fn(chat, meta or {}) or 0)))
        except Exception as e:  # noqa: BLE001 - a broken setting answers at once rather than never
            print(f"[bot quiet wait] {type(e).__name__}: {e}", file=sys.stderr)
            return 0.0

    def _busy(self, chat):
        t = self._current.get(chat)
        return bool(t and not t.done())

    async def _dispatch(self, client, chat, text, meta=None):
        if await self._refused(client, chat, meta):
            return
        # Lệnh bắt đầu bằng /
        if text.startswith("/"):
            head = text.split(maxsplit=1)
            cmd = head[0][1:].lower()
            arg = head[1].strip() if len(head) > 1 else ""
            # /stop xử lý NGAY - CHỈ dừng lượt của CHÍNH chat này (không đụng phiên người khác)
            if cmd == "stop":
                t = self._current.get(chat)
                if t and not t.done():
                    t.cancel()
                # Bảo dừng là dừng hẳn: bỏ luôn phần đang xếp hàng. Không xoá ở đây thì lượt
                # bị huỷ vẫn chạy tiếp mấy câu chờ - `_handle_turn` NUỐT CancelledError (nó
                # cần nuốt để khỏi gửi trùng câu báo dừng) nên task kết thúc "bình thường" và
                # `task.cancelled()` ở `_xong_luot` không bao giờ True.
                self._cho.pop(chat, None)
                self._queued_members.pop(chat, None)
                steer_inbox.INBOX.drop(self._steer_sid(chat))   # 0.213.0: and what was sent for the turn mid-way
                res = await self.command_fn("stop", "", chat, meta) if self.command_fn else None
                # Chế độ người thật không có câu mặc định: "⏹ Đã dừng." là tiếng của máy. Bot
                # chuyên trách vẫn nói được, nhưng bằng câu do command_fn của nó soạn.
                mac_dinh = "" if self.giau_trang_thai else "⏹ Đã dừng."
                await self._send(client, chat, (res or {}).get("reply", mac_dinh))
                return
            if self.command_fn:
                res = await self.command_fn(cmd, arg, chat, meta)
                if res and "reply" in res:
                    await self._send(client, chat, res["reply"], res.get("reply_markup"))
                    return
                if res and "ask" in res:
                    text = res["ask"]   # chuyển thành câu hỏi cho Javis
                # res None → coi như tin thường (gửi nguyên text)
        # Chốt chặn trước khi tốn một lượt. Đặt SAU khối lệnh có chủ ý: /id là đường chính
        # thức để lấy id nhóm, chặn nó thì chủ không còn cách nào khai nhóm cho bot.
        if self.precheck_fn and not text.startswith("/"):
            try:
                chan = self.precheck_fn(text, meta or {})
            except Exception as e:
                print(f"[bot precheck] {type(e).__name__}: {e}", file=sys.stderr)
                chan = None
            # `is not None` chứ KHÔNG phải `if chan:` - đây là lỗi đã sống lặng lẽ suốt từ khi
            # có precheck. Cách chặn IM LẶNG của bot chuyên trách là trả về `{}` (chặn, không
            # nói gì), mà dict rỗng thì falsy, nên nhánh này bỏ qua và lượt vẫn chạy tiếp. Hệ
            # quả thấy được: thả bot vào nhóm rồi hai người nói chuyện với nhau, tin nào bot
            # cũng hiện "đang nhập…" (chủ repo báo 2026-08-07 kèm ảnh). Hệ quả KHÔNG thấy
            # được, và đắt hơn nhiều: mỗi tin trong nhóm đều tốn một lượt engine thật, chỉ để
            # lớp thứ hai trong answer_fn trả về im_lang rồi vứt đi.
            if chan is not None:
                loi_nhan = str((chan or {}).get("reply") or "")
                if loi_nhan:
                    await self._send(client, chat, loi_nhan)
                return
        # Tin thường → chạy nền. Tuần tự THEO CHAT: chỉ chặn nếu chính chat này đang bận.
        if self._busy(chat):
            if self.giau_trang_thai:
                g = self._gathering.get(chat)
                if g is not None:
                    # Still waiting for this customer to finish (issue #1873): the message joins the same turn.
                    if len(g["texts"]) < GATHER_MAX_TEXTS:
                        g["texts"].append((arrival_key(meta), str(text or "")))
                    # The turn runs with the meta of the message sent LAST, even when a slow one is dispatched after it.
                    g["meta"] = merge_meta(meta, g["meta"]) if sent_earlier(meta, g["meta"]) else merge_meta(g["meta"], meta)
                    g["last"] = time.monotonic()
                    return
                # Người thật đang gõ dở mà nghe thêm một câu thì đọc nốt rồi trả lời một thể,
                # chứ không quay ra nói "đang xử lý câu trước". Gộp vào lượt kế tiếp.
                self._xep_hang(chat, text, meta)
            else:
                await self._steer(client, chat, text, meta)
            return
        wait = self._quiet_wait(chat, meta)
        if wait > 0:
            self._start_gathering(client, chat, text, meta, wait)
            return
        self._chay_luot(client, chat, text, meta)

    def _xep_hang(self, chat, text, meta=None):
        """Gom tin đến trong lúc bận, trả lời một thể khi lượt hiện tại xong.

        Có trần vì đây là hộp thư mở cho người lạ: ai đó dán 200 dòng lúc bot đang bận thì
        hàng chờ không được phình theo. Quá trần thì giữ mấy câu ĐẦU - câu hỏi thật gần như
        luôn nằm ở đó, phần đuôi thường là sốt ruột nhắn thêm.
        """
        who = queue_sender(meta)
        head = self._cho.get(chat)
        if head is not None and who and queue_sender(head.get("meta")) not in ("", who):
            # Issue #2372: in a group, another member's messages wait as their own turn, in the order they came; the
            # turn runs with the meta of the member it answers (name, tag, quote), never someone else's.
            more = self._queued_members.setdefault(chat, [])
            o = next((b for b in more if queue_sender(b.get("meta")) == who), None)
            if o is None:
                if len(more) >= MAX_QUEUED_MEMBERS:
                    return
                o = {"texts": [], "meta": meta}
                more.append(o)
        else:
            o = self._cho.setdefault(chat, {"texts": [], "meta": meta})
        o["meta"] = merge_meta(o.get("meta"), meta)
        if len(o["texts"]) >= MAX_CHO_TIN:
            return
        if sum(len(x) for x in o["texts"]) + len(text or "") > MAX_CHO_KY_TU:
            return
        o["texts"].append(str(text or ""))

    # ---- Send more while Javis is working (0.213.0, the chat-channel side of 0.206.0) ----
    def _steer_sid(self, chat):
        """The steer_inbox key of one chat on THIS bot: two bots (or two channels) can share a chat id."""
        return f"kenh:{id(self)}:{chat}"

    async def _steer(self, client, chat, text, meta=None):
        """The owner wrote again while their turn runs. Before 0.213.0 the bot answered "busy, send /stop" and the
        message was lost. Now the running turn reads it at its next step (Claude Code after a tool call, the API
        engines before the next model round); a one-shot engine, or a turn already writing its answer, leaves it for
        the turn that runs right after this one (`_turn` puts the unread rest back in the queue)."""
        sid = self._steer_sid(chat)
        if steer_inbox.INBOX.put(sid, text) is not None:
            self._steer_meta[chat] = merge_meta(self._steer_meta.get(chat), meta)
            live = steer_inbox.INBOX.live(sid)
        else:
            self._xep_hang(chat, text, meta)   # the turn has not opened its inbox yet, or too many are waiting
            live = False
        await self._send(client, chat, localefmt.chu(
            "↪ Đã nhận, Javis đọc tin này ngay ở bước kế tiếp của việc đang làm.",
            "↪ Got it, Javis reads this at the next step of the current work.") if live else localefmt.chu(
            "📥 Đã nhận, Javis làm tin này ngay sau câu đang trả lời.",
            "📥 Got it, Javis handles this right after the current answer."))

    def _carry_if_waiting(self, chat, meta, previous, text):
        """Defer a private reply only if the next turn can take all of its question.
        Keep previously filed words separate from new ones to avoid duplicate inbox rows."""
        waiting = self._cho.get(chat)
        if not waiting or self._stop or len(previous) >= 2:
            return False
        nxt = waiting.get("meta") or {}
        if (nxt.get("chat_type") != "private" or nxt.get("comment") or
                nxt.get("user_id") != meta.get("user_id") or nxt.get("chat_id") != meta.get("chat_id")):
            return False
        words = waiting.get("texts") or []
        if not any(words) or len("\n".join([*previous, text, *words])) > MAX_CHO_KY_TU:
            return False
        waiting["previous"] = [*previous, text]
        waiting["meta"] = merge_meta(meta, nxt)
        return True

    async def _turn(self, client, chat, text, meta=None):
        if self.giau_trang_thai:
            if (meta or {}).get("chat_type") == "private" and not meta.get("comment") and meta.get("user_id"):
                current = dict(meta)
                previous = current.pop("_queued_questions", [])
                meta = dict(current, _queued_questions=previous,
                            _defer_if_waiting=lambda: self._carry_if_waiting(chat, current, previous, text))
            if not self.REPORTS_DELIVERY:
                return await self._handle_turn(client, chat, text, meta)
            delivery, token = bot_delivery.begin()
            interrupted = True
            try:
                out = await self._handle_turn(client, chat, text, meta)
                interrupted = False
                return out
            finally:
                bot_delivery.end(token)
                delivery.settle(interrupted)
        sid = self._steer_sid(chat)
        token = steer_inbox.INBOX.open(sid)
        try:
            return await self._handle_turn(client, chat, text, meta)
        finally:
            left = steer_inbox.INBOX.close(sid, token=token)
            meta_moi = self._steer_meta.pop(chat, None)
            if left:
                o = self._cho.setdefault(chat, {"texts": [], "meta": meta_moi or meta})
                o["texts"][:0] = [i["text"] for i in left]

    def _chay_luot(self, client, chat, text, meta=None):
        task = asyncio.create_task(self._turn(client, chat, text, meta))
        self._current[chat] = task
        task.add_done_callback(lambda t, c=chat: self._xong_luot(client, c, t))

    def _start_gathering(self, client, chat, text, meta, wait):
        """Issue #1873: a customer often sends a thought as several messages (an ad's prefilled question, then two
        quick-reply taps 12 seconds later). Answering the first at once sent two separate replies. Wait until the chat
        has been quiet for `wait` seconds, then answer everything in ONE turn, as personal Zalo has done since 0.128.0."""
        # Publish the buffer before scheduling. Two lookups can finish in the same
        # event-loop tick, before the gathering task has run its first instruction.
        now = time.monotonic()
        g = {"texts": [(arrival_key(meta), str(text or ""))], "meta": meta, "last": now, "start": now}
        self._gathering[chat] = g
        task = asyncio.create_task(self._gather_then_answer(client, chat, g, wait))
        self._current[chat] = task
        task.add_done_callback(lambda t, c=chat: self._xong_luot(client, c, t))

    async def _gather_then_answer(self, client, chat, g, wait):
        try:
            while True:
                now = time.monotonic()
                cap = g["start"] + GATHER_CAP_S
                due = min(g["last"] + wait, cap)
                if due <= now < cap and self._arriving.get(chat):
                    due = min(now + ARRIVING_TICK_S, cap)     # a message of this chat is still arriving (issue #2101)
                left = due - now
                if left <= 0:
                    break
                await asyncio.sleep(left)
        finally:
            self._gathering.pop(chat, None)
        if self._stop:
            return None
        texts = [t for _, t in sorted(g["texts"], key=lambda x: x[0])]
        return await self._turn(client, chat, noi_tin(texts), g["meta"])

    def _xong_luot(self, client, chat, task):
        """Dọn task đã xong (tránh phình theo thời gian) rồi chạy nốt phần đang xếp hàng."""
        if self._current.get(chat) is task:
            self._current.pop(chat, None)
            self._gathering.pop(chat, None)  # also when cancelled before the coroutine started
        cho = self._cho.pop(chat, None)
        # Bị /stop cắt ngang thì bỏ luôn hàng chờ: người ta bảo dừng chứ không bảo trả lời tiếp.
        if task.cancelled() or self._stop:
            self._queued_members.pop(chat, None)
            return
        more = self._queued_members.get(chat)
        if more:
            # The next group member's queued turn (issue #2372) runs after this one, or now when this one is empty.
            nxt = more.pop(0)
            if not more:
                self._queued_members.pop(chat, None)
            if cho and cho.get("texts"):
                self._cho[chat] = nxt
            else:
                cho = nxt
        if not cho or not cho.get("texts"):
            return
        meta = cho.get("meta")
        if cho.get("previous"):
            meta = dict(meta, _queued_questions=cho["previous"])
        self._chay_luot(client, chat, "\n".join(cho["texts"]), meta)
