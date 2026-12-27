"""Hộp thư hội thoại khách (Chatbot V2): đọc kho `conversations` cho trang Hội thoại.

Danh sách hội thoại, lịch sử tin, đánh dấu đã đọc, `mode` để người thật TIẾP QUẢN một cuộc
chat (bot im) và trả lại cho AI (phần chạy thật nằm ở `chatbot_runtime`, xem `che_do`), và từ
0.61.0 `reply`: chủ trả lời khách NGAY TỪ JAVIS qua năng lực gửi của kênh (sổ `channels`).

Kênh và tài khoản kênh có API riêng ở `routes/channels.py`; hai đường cũ
`/conversations/channels` và `/conversations/zalo/{id}/watch` giữ làm bí danh cho bookmark cũ.

Xác thực: như mọi route khác, đi qua `_auth_guard` của main.py (cookie phiên hoặc API token).
Không nhận `import main` - mọi thứ cần từ main đi qua `deps`.
"""
from __future__ import annotations

import asyncio
import json
import mimetypes
import time
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

import channel_accounts
import channels
import chatbot_store
import conversations
import inbox_state
import localefmt
import routes.channels as channels_routes

router = APIRouter()
# Streamed "A.I. reply" turns still running: kept here so a page that leaves does not let the task be collected.
_AI_REPLY_JOBS: set = set()


@dataclass
class ConversationsDeps:
    # Trạng thái sống của một bot (chatbot_runtime.status) - để mục Kênh nói bot đang chạy hay không.
    bot_status: Callable[[str], dict]
    # Chủ nhờ bot trả lời từ Hộp thư (0.65.5): `manual_answer(conv, msgs, draft)` chạy Agent, `manual_done(conv, msgs, text, meta)`
    # ghi và dạy sau khi đã gửi. Không import chatbot_runtime ở đây: route đi qua deps như mọi route khác.
    manual_answer: Callable = None
    manual_done: Callable = None
    # `brain_root(brain) -> str`: thư mục gốc của một brain. Cần cho `/conversations/{id}/media` (0.171.0), nơi phát ảnh và file khách
    # gửi mà kênh đã tải về brain của bot. Thiếu thì đường đó trả 404.
    brain_root: Callable = None
    # Chatbot v5: the bot's approval queue (`pending(bot_id) -> [{chat_id, ...}]`) and taking one chat off it
    # (`drop_pending(bot_id, chat_id)`), so the inbox can show and settle "someone called the A.I. here".
    pending: Callable = None
    drop_pending: Callable = None
    # `manual_meta(conv, last) -> meta`: the turn meta for a stored conversation, to record a sent draft as the bot's words.
    manual_meta: Callable = None
    # `learn_owner(conv, msgs, sent, instruction, draft) -> {"learned", "path", "reason"}` (2026-11-19): a draft the
    # owner ordered or rewrote, once sent, joins the Agent's knowledge (`chatbot_runtime.learn_from_owner`). Blocking.
    learn_owner: Callable = None


# Ảnh và file khách gửi chỉ được phát từ hai thư mục mà các kênh tự tải về: `inbox/` (Telegram, Zalo Bot, Slack, WhatsApp,
# Messenger, Discord, Lark ghi vào `inbox/khach`) và `attachments/` (ảnh Zalo cá nhân bot đã tải để xem). Không ghi chú nào khác của brain.
_THU_MUC_MEDIA = ("inbox", "attachments")
_DUOI_XEM_THANG = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".mp4", ".webm", ".mp3", ".ogg", ".m4a",
                   ".wav", ".opus", ".pdf")


_DEPS: "ConversationsDeps" = None   # type: ignore


# After the owner leaves a group, its platform posts "X left the group" there a moment later. That notice (and anything
# else of the same minutes) must not reopen the chat the leave just removed from Javis.
LEAVE_QUIET_S = 120


def _404(msg: str = ""):
    msg = msg or localefmt.chu("không có hội thoại nào id đó", "no conversation with that id")
    return JSONResponse({"ok": False, "error": msg}, status_code=404)


def _tk_goc(c: dict) -> str:
    key = str(c.get("channel_account_id") or "")
    return key.split(":", 1)[1] if ":" in key else key


# Images and files the owner sends from the inbox (+ button, 2026-11-24): kept here so the chat can show them, one
# folder per conversation, and served by /conversations/<id>/media like what customers send.
SENT_DIR_NAME = "inbox_sent"
MAX_SENT_FILE = 25 * 1024 * 1024      # Messenger's limit, the lowest of the channels that take files
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")


def _sent_dir(conv_id: int) -> Path:
    from config import STATE_DIR
    return Path(STATE_DIR) / SENT_DIR_NAME / str(int(conv_id))


def _store_sent_file(dest: Path, data: bytes) -> None:
    """Write a sent file into its conversation's folder. Disk work, so the route runs it in a thread."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def _safe_name(name: str) -> str:
    """A file name kept as the customer will see it, minus path parts and characters a file system refuses."""
    base = Path(str(name or "").replace("\\", "/")).name.strip()
    base = "".join(ch for ch in base if ch not in '<>:"|?*' and ord(ch) >= 32).strip(" .")
    return base[:120] or "file"


MAX_CAPTION = 1000      # the words that ride with a sent file


def is_image_name(name: str) -> bool:
    return Path(str(name or "")).suffix.lower() in _IMAGE_SUFFIXES


def file_refusal(c: dict, name: str) -> Optional[dict]:
    """Why conversation `c` cannot take the file `name`, asked before anything is stored or sent; None when it can.

    A Facebook comment takes an image only, an Instagram comment no file at all, and the channel must carry files
    (`channels.can_send_file`). Shared by the inbox route and the `inbox_reply` tool, which checks every file first."""
    channel, chat = str(c.get("channel") or ""), str(c.get("external_chat_id") or "")
    if chat.startswith("igc:") or (chat.startswith("cmt:") and not is_image_name(name)):
        return {"ok": False, "code": "comment_text_only", "error": localefmt.chu(
            "Bình luận Instagram chỉ nhận chữ, bình luận Facebook chỉ nhận ảnh",
            "An Instagram comment takes text only, a Facebook comment an image only")}
    if not channels.can_send_file(channel):
        label = channels.nhan_giao_dien(channel)
        return {"ok": False, "code": "unsupported", "error": localefmt.chu(
            f"{label} chưa gửi được ảnh hay file từ Javis", f"{label} cannot send images or files from Javis yet")}
    return None


# Conversation ids whose post card is being read, and when a read last came back empty (2026-11-24).
_POST_FILLING: set = set()
_POST_MISSED: dict = {}
POST_RETRY_S = 3600


def _post_card_due(c: dict, now: Optional[float] = None) -> bool:
    """A Facebook or Instagram comment thread whose card is missing or old enough for its image link to have expired,
    and that is not being read now nor came back empty within the last hour."""
    import messenger_bot
    chat = str(c.get("external_chat_id") or "")
    if c.get("channel") != "messenger" or not chat.startswith((messenger_bot.COMMENT_PREFIX, messenger_bot.IG_COMMENT_PREFIX)):
        return False
    cid = int(c.get("id") or 0)
    now = time.time() if now is None else now
    if not cid or cid in _POST_FILLING or now - _POST_MISSED.get(cid, 0) < POST_RETRY_S:
        return False
    card = (c.get("metadata") or {}).get("post")
    return not isinstance(card, dict) or now - float(card.get("at") or 0) >= messenger_bot.POST_CARD_TTL


def _ad_card_due(c: dict, now: Optional[float] = None) -> bool:
    """A Messenger chat opened from an ad (2026-11-29) whose card is old enough for its picture link to have expired,
    with a post to read it again from, and that is not being read now nor came back empty within the last hour."""
    import messenger_bot
    card = (c.get("metadata") or {}).get("ad")
    if c.get("channel") != "messenger" or not isinstance(card, dict) or not card.get("id"):
        return False
    cid = int(c.get("id") or 0)
    now = time.time() if now is None else now
    if not cid or cid in _POST_FILLING or now - _POST_MISSED.get(cid, 0) < POST_RETRY_S:
        return False
    return now - float(card.get("at") or 0) >= messenger_bot.POST_CARD_TTL


async def _fill_ad_card(c: dict) -> None:
    """Read the ad's post again and keep the fresh card. The open itself never waits for it."""
    cid = int(c.get("id") or 0)
    _POST_FILLING.add(cid)
    try:
        import messenger_bot
        bot = messenger_bot.MessengerBot(channel_accounts.get_token(_tk_goc(c)), "", None, giau_trang_thai=True)
        card = await bot.ad_card((c.get("metadata") or {}).get("ad") or {})
        if card:
            conversations.set_ad_card(cid, card)
            _POST_MISSED.pop(cid, None)
        else:
            _POST_MISSED[cid] = time.time()
    except Exception as e:      # noqa: BLE001 - a stale card never breaks the inbox
        _POST_MISSED[cid] = time.time()
        print(f"[inbox ad card] {type(e).__name__}: {e}", file=sys.stderr)
    finally:
        _POST_FILLING.discard(cid)


async def _fill_post_card(c: dict) -> None:
    """Read the post a comment thread sits under and keep it on the conversation. Threads recorded before cards existed
    get theirs the first time they are opened; the open itself never waits for it."""
    cid = int(c.get("id") or 0)
    _POST_FILLING.add(cid)
    try:
        import messenger_bot
        bot = messenger_bot.MessengerBot(channel_accounts.get_token(_tk_goc(c)), "", None, giau_trang_thai=True)
        old = (c.get("metadata") or {}).get("post")
        card = await bot.post_card(str(c.get("external_chat_id") or ""),
                                   str(old.get("id") or "") if isinstance(old, dict) else "")
        if card:
            conversations.set_post_card(cid, card)
            _POST_MISSED.pop(cid, None)
        else:
            _POST_MISSED[cid] = time.time()
    except Exception as e:      # noqa: BLE001 - a missing card never breaks the inbox
        _POST_MISSED[cid] = time.time()
        print(f"[inbox post card] {type(e).__name__}: {e}", file=sys.stderr)
    finally:
        _POST_FILLING.discard(cid)


async def _gui_tin(c: dict, txt: str, tieng_vong: bool = False, reply_to: Optional[dict] = None,
                   reply_comment: Optional[dict] = None):
    """Gửi một tin chữ vào cuộc chat qua năng lực `gui` của kênh. Trả (ok, lỗi). Dùng chung cho chủ gõ tay và cho lượt
    nhờ bot trả lời (0.65.5), để hai đường không lệch nhau ở cách dựng tài khoản gửi.

    `tieng_vong=True`: trên Zalo cá nhân phải nhớ câu vừa gửi TRƯỚC khi gửi, y như `Transport._gui`, không thì vòng đọc thấy nó
    quay về như tin của chính chủ (bot tưởng chủ vừa nhắn tay nên im cả quãng) hoặc như tin của một khách (bot tự trả lời chính
    mình trong nhóm). Câu CHỦ gõ ở Hộp thư cũng bật cờ này (0.108.0): Javis đã tự ghi câu đó, và từ javis-zalo 1.3.0 tin của
    chính tài khoản quay về vòng đọc kèm `isSelf`, nên không nhớ thì Hộp thư hiện câu chủ gõ HAI lần.

    `reply_to` (tin khách bot đang trả lời): trong nhóm Zalo cá nhân, câu của bot tag đúng người gửi tin đó, y như bot tự trả lời.

    `reply_comment` ({"id", "name"}, 2026-11-30): in a Facebook or Instagram comment thread, the owner pressed Reply on
    one comment, so the answer goes under that comment (Instagram: under the thread, naming the person)."""
    kenh = str(c.get("channel") or "")
    raw = _tk_goc(c)
    if tieng_vong and kenh == "zalo_personal":
        try:
            import zalo_personal_channel as zc
            zc.ghi_da_gui(raw, str(c.get("external_chat_id") or ""), txt)
        except Exception:      # noqa: BLE001 - không nhớ được tiếng vọng thì vẫn gửi, tệ nhất là một dòng trùng trong Hộp thư
            pass
    s = channels.spec(kenh)
    if not s:
        return False, localefmt.chu(f"kênh '{kenh}' không có trong sổ đăng ký",
                                    f"channel '{kenh}' is not in the registry")
    tk = _send_account(c)
    extra = {}
    if tieng_vong and kenh == "zalo_personal" and reply_to and str(c.get("chat_type") or "") == "group":
        extra["mention"] = {"uid": reply_to.get("sender_id"), "name": reply_to.get("sender_name")}
    chat = str(c.get("external_chat_id") or "")
    # A pack channel's comment thread (`COMMENT_CHAT_PREFIX`, 2026-12-15) takes the same Reply target. Only those
    # modules are given the argument: an older pack's `gui` does not take it.
    prefix = channels.comment_prefix(kenh)
    if (reply_comment and str(reply_comment.get("id") or "")
            and ((kenh == "messenger" and chat.startswith(("cmt:", "igc:"))) or (prefix and chat.startswith(prefix)))):
        extra["reply_comment"] = {"id": str(reply_comment.get("id")), "name": str(reply_comment.get("name") or "")}
    kq = await channels.gui(kenh, tk, str(c.get("external_chat_id") or ""), txt, str(c.get("chat_type") or "private"), **extra)
    if tieng_vong and kq and kq[0]:
        _mark_owner_answered(c)
    return kq


def _send_account(c: dict) -> dict:
    """The account a message into chat `c` goes out from, as a channel's `gui` and `send_file` take it: the raw id,
    plus the label, external id and token of a bot account."""
    channel, raw = str(c.get("channel") or ""), _tk_goc(c)
    account = {"id": raw, "channel": channel}
    s = channels.spec(channel)
    if s and s.kind == "bot":
        a = channel_accounts.get_account(raw) or {}
        account.update({k: a.get(k) for k in ("label", "external_id")})
        account["token"] = channel_accounts.get_token(raw)
    return account


def _mark_owner_answered(c: dict) -> None:
    """Personal Zalo: the inbox (or an engine through it) just answered chat `c`. The echo of that send is filtered in
    the read loop, so it does not count as the owner writing by hand; say it here, or 10 minutes later the bot answers
    a customer message someone already answered (0.136.0). Other channels hold no such wait."""
    if str(c.get("channel") or "") != "zalo_personal":
        return
    raw = _tk_goc(c)
    try:
        import zalo_personal_channel as zc
        zc.bo_cho_chu(raw, str(c.get("external_chat_id") or ""))
    except Exception:      # noqa: BLE001
        pass


async def owner_reply(conv_id: int, text: str, sender_name: str = "Bạn", via: str = "",
                      take_over: bool = True, reply_to: int = 0, by_user: str = "") -> dict:
    """Send on the conversation's channel. Direct inbox replies take over by default. The agent panel and
    inbox_reply pass their origin and leave the current mode alone. In a comment thread, reply_to identifies
    the comment to answer. `by_user` (C6, 2026-12-20): the account that is not the owner sending it, from its inbox
    page or its chat turn's `inbox_reply`; stored on the message (`metadata.by_user`) so the inbox shows who answered."""
    c = conversations.chi_tiet(int(conv_id or 0))
    if not c:
        return {"ok": False, "code": "not_found",
                "error": localefmt.chu("không có hội thoại nào id đó", "no conversation with that id")}
    txt = str(text or "").strip()
    if not txt:
        return {"ok": False, "code": "empty", "error": localefmt.chu("tin rỗng", "empty message")}
    if len(txt) > conversations.MAX_CHU:
        return {"ok": False, "code": "too_long",
                "error": localefmt.chu(f"tin dài quá {conversations.MAX_CHU} ký tự",
                                       f"message longer than {conversations.MAX_CHU} characters")}
    kenh = str(c.get("channel") or "")
    target = _comment_of(c, reply_to)
    if via == "agent_chat":
        import inbox_agent_chat
        agent = inbox_agent_chat.agent_of(c)
        sender_name = agent.get("name") or agent.get("bot_name") or "Bot"
    ok, loi = await _gui_tin(c, txt, tieng_vong=True, reply_comment=target)
    if not ok:
        return {"ok": False, "code": "send_failed", "error": loi or localefmt.chu("không gửi được", "could not send")}
    meta = {"tu_javis": True}
    if via:
        meta["via"] = via
    if by_user:
        meta["by_user"] = str(by_user)
    if target:
        meta.update(reply_to_comment=target["id"], reply_to_name=target["name"], reply_to_text=target["text"])
    r = conversations.ghi_su_kien({
        "channel": kenh, "account_id": _tk_goc(c), "account_name": c.get("account_name") or "",
        "bot_id": c.get("bot_id") or "",
        "external_chat_id": c.get("external_chat_id"), "chat_type": c.get("chat_type"),
        "chat_title": c.get("title") if c.get("chat_type") == "group" else "",
        "sender_type": "ai" if via == "agent_chat" else "human", "sender_name": sender_name,
        "message_type": "text", "text": txt,
        "metadata": meta,
    })
    tiep_quan = False
    if take_over and c.get("bot_id") and str(c.get("mode") or "ai") == "ai":
        conversations.dat_che_do(c["id"], "human")
        tiep_quan = True
    # The customer has an answer, so a pending draft is no longer needed.
    conversations.clear_draft(c["id"])
    return {"ok": True, "message_id": r.get("message_id"), "tiep_quan": tiep_quan,
            "conversation": conversations.chi_tiet(c["id"])}


def _comment_of(c: dict, message_id: int) -> Optional[dict]:
    """The customer's comment `message_id` of comment thread `c`, as {"id", "name", "text"} for a Reply under it, or
    None (not a comment thread, not one of its customer comments, or no id given)."""
    if not message_id or not conversations.is_comment_chat(c):
        return None
    try:
        rows = conversations.tin_nhan(int(c["id"]), limit=500)
    except Exception:      # noqa: BLE001 - no target: the reply still goes under the thread
        return None
    m = next((x for x in rows if int(x.get("id") or 0) == int(message_id)), None)
    if not m or m.get("sender_type") != "customer" or not str(m.get("external_message_id") or ""):
        return None
    return {"id": str(m["external_message_id"]), "name": str(m.get("sender_name") or ""),
            "text": " ".join(str(m.get("text") or "").split())[:160]}


async def rename_conversation(conv_id: int, name: str) -> dict:
    """Rename chat `conv_id` in Javis and, where its platform allows it, on the platform too (owner, 2026-11-27: a name
    changed in Javis goes back to Zalo, and the other way round).

    The platform first (`channels.rename`: a Zalo or Telegram group's name, a Zalo friend's alias). Whatever it answers,
    Javis keeps the new name: a chat the platform cannot rename (a Messenger customer, a Telegram user) or would not
    (not a Zalo friend, the bot not a group admin) is still renamed here, and `warning` says why the platform did not
    follow. `remote` is True when the platform took the name."""
    c = conversations.chi_tiet(int(conv_id or 0))
    if not c:
        return {"ok": False, "code": "not_found", "error": localefmt.chu("không có hội thoại nào id đó", "no conversation with that id")}
    new = " ".join(str(name or "").split())
    if not new:
        return {"ok": False, "code": "empty", "error": localefmt.chu("tên trống", "empty name")}
    if len(new) > conversations.MAX_TEN:
        return {"ok": False, "code": "too_long", "error": localefmt.chu(
            f"tên dài quá {conversations.MAX_TEN} ký tự", f"name longer than {conversations.MAX_TEN} characters")}
    channel, chat_type = str(c.get("channel") or ""), str(c.get("chat_type") or "private")
    kind = channels.rename_kind(channel, chat_type)
    if new == str(c.get("title") or ""):
        return {"ok": True, "remote": False, "kind": kind, "warning": "", "unchanged": True, "conversation": c}
    remote, warning = False, ""
    if kind:
        remote, err = await channels.rename(channel, _send_account(c), str(c.get("external_chat_id") or ""), new, chat_type)
        if not remote:
            warning = localefmt.chu(f"Đã đổi tên trong Javis, nhưng {channels.nhan_giao_dien(channel)} không nhận: {err}",
                                    f"Renamed in Javis, but {channels.nhan_giao_dien(channel)} refused: {err}")
    stored = conversations.rename_conversation(
        int(c["id"]), new, channel_title=new if remote and kind == "title" else None,
        alias=new if remote and kind == "alias" else None)
    if not stored:
        return {"ok": False, "code": "not_found", "error": localefmt.chu("không có hội thoại nào id đó", "no conversation with that id")}
    return {"ok": True, "remote": remote, "kind": kind, "warning": warning, "conversation": conversations.chi_tiet(int(c["id"]))}


async def owner_send_file(conv_id: int, name: str, data: bytes, caption: str = "", sender_name: str = "Bạn",
                          via: str = "", take_over: bool = True) -> dict:
    """Send one image or file (`data`, shown to the customer as `name`) into conversation `conv_id` as the owner, with
    an optional `caption`, on the conversation's own channel. The one send path behind the inbox + button (2026-11-24)
    and the `inbox_reply` tool's `files` (issue #1802).

    The file is kept under the state folder so the chat shows it like a customer's photo, sent through the channel's
    `send_file`, then recorded as the owner's image or file message (`metadata.sent_file`). The platform's own rules
    apply as for a text reply (Messenger's 24-hour window: Meta refuses and the error says so). A failed send records
    nothing and keeps no file. `via` and `take_over` as in `owner_reply`. Returns a dict with `ok`, else `code` and
    `error` (not_found, comment_text_only, unsupported, empty, too_big, send_failed)."""
    c = conversations.chi_tiet(int(conv_id or 0))
    if not c:
        return {"ok": False, "code": "not_found",
                "error": localefmt.chu("không có hội thoại nào id đó", "no conversation with that id")}
    channel, chat = str(c.get("channel") or ""), str(c.get("external_chat_id") or "")
    name = _safe_name(name)
    refused = file_refusal(c, name)
    if refused:
        return refused
    if not data:
        return {"ok": False, "code": "empty", "error": localefmt.chu("file rỗng", "empty file")}
    if len(data) > MAX_SENT_FILE:
        return {"ok": False, "code": "too_big", "error": localefmt.chu(
            f"file lớn quá {MAX_SENT_FILE // 1048576} MB", f"file larger than {MAX_SENT_FILE // 1048576} MB")}
    import uuid
    dest = _sent_dir(c["id"]) / f"{uuid.uuid4().hex[:8]}_{name}"
    await run_in_threadpool(_store_sent_file, dest, data)
    caption = str(caption or "").strip()[:MAX_CAPTION]
    ok, err = await channels.send_file(channel, _send_account(c), chat, str(dest), caption,
                                       str(c.get("chat_type") or "private"))
    if not ok:
        await run_in_threadpool(dest.unlink, True)
        return {"ok": False, "code": "send_failed", "error": err or localefmt.chu("không gửi được", "could not send")}
    return _record_sent_file(c, dest, name, len(data), caption, sender_name, via, take_over)


def _record_sent_file(c, dest, name, size, caption="", sender_name="Bạn", via="", take_over=True):
    channel, chat = c["channel"], c["external_chat_id"]
    _mark_owner_answered(c)
    meta = {"tu_javis": True, "sent_file": {"p": str(dest), "name": name, "size": size}}
    if via:
        meta["via"] = via
    r = conversations.ghi_su_kien({
        "channel": channel, "account_id": _tk_goc(c), "account_name": c.get("account_name") or "",
        "bot_id": c.get("bot_id") or "", "external_chat_id": chat, "chat_type": c.get("chat_type"),
        "chat_title": c.get("title") if c.get("chat_type") == "group" else "",
        "sender_type": "human", "sender_name": sender_name, "message_type": "image" if is_image_name(name) else "file",
        "text": caption or f"[{name}]", "metadata": meta,
    })
    took_over = False
    if take_over and c.get("bot_id") and str(c.get("mode") or "ai") == "ai":
        conversations.dat_che_do(c["id"], "human")
        took_over = True
    conversations.clear_draft(c["id"])
    return {"ok": True, "message_id": r.get("message_id"), "tiep_quan": took_over,
            "conversation": conversations.chi_tiet(c["id"])}


def register(app, deps: ConversationsDeps):
    global _DEPS
    _DEPS = deps

    def _hesitant() -> list:
        """Nhóm bot vừa cân nhắc nói rồi im trong 24 giờ qua (kho bộ phán xử). Kho hỏng hay chưa có thì rỗng: bộ lọc
        chỉ mất phần nhóm chứ không sập hòm thư."""
        try:
            import chatbot_reply_policy_store as rps
            return rps.hesitant_chats(time.time() - 86400)
        except Exception:      # noqa: BLE001
            return []

    def _bot_silence(conv: dict, msgs: list):
        """Vì sao bot im ở tin khách CUỐI của cuộc chat này, nếu bộ phán xử có ghi. Chỉ khi cuộc chat đang ở chế độ AI, tin
        cuối là của khách, và quyết định gần nhất là `silent` cho đúng tin đó (mốc giờ lệch không quá 60 giây, vì quyết định ghi
        theo giờ tin). Người thật đang tiếp quản thì bot im là hiển nhiên, không cần nói."""
        try:
            bot_id = str(conv.get("bot_id") or "")
            if not bot_id or str(conv.get("mode") or "ai") != "ai" or not msgs or msgs[-1].get("sender_type") != "customer":
                return None
            import chatbot_reply_policy_store as rps
            d = rps.last_decision(bot_id, str(conv.get("external_chat_id") or ""))
            if not d or d.get("verdict") != "silent":
                return None
            if float(d.get("ts") or 0) < float(msgs[-1].get("created_at") or 0) - 60:
                return None
            return {"decision_id": d.get("id"), "code": d.get("silence_code") or "", "reason": d.get("reason") or "",
                    "score": d.get("score"), "threshold": d.get("threshold")}
        except Exception:      # noqa: BLE001 - dòng phụ này hỏng không được làm hỏng việc đọc hội thoại
            return None

    def _ten_bot(bot_id: str) -> str:
        """Tên bot để hiện trên hàng hội thoại và ở dropdown lọc. Bot đã xoá thì báo thẳng, không lòi id thô."""
        if not bot_id:
            return ""
        b = chatbot_store.get_bot(bot_id)
        return str((b or {}).get("name") or "") or localefmt.chu("Bot đã xoá", "Deleted bot")

    # Chats logged before 0.380.0 by a channel that records without a bot (Zalo "record chats") get the bot on duty for
    # their nick once, at start (owner, 2026-10-28: "a chat in the inbox already has an A.I.").
    try:
        conversations.fill_missing_bots()
    except Exception as e:      # noqa: BLE001
        print(f"[conversations] fill_missing_bots: {e}", file=sys.stderr)

    class _StateCtx:
        """Per-request cache for the "who is handling it" state (Chatbot v5): bot records, running flags and approval
        queues are read once per bot, not once per row."""

        def __init__(self, hesitant):
            self.hesitant = hesitant
            self.bots, self.running, self.pending = {}, {}, {}
            self.no_bot = conversations.no_bot_accounts()

        def _load(self, bid: str) -> None:
            if not bid or bid in self.bots:
                return
            self.bots[bid] = chatbot_store.get_bot(bid)
            try:
                self.running[bid] = bool((_DEPS.bot_status(bid) or {}).get("running"))
            except Exception:      # noqa: BLE001
                self.running[bid] = False
            try:
                self.pending[bid] = {str(x.get("chat_id")): int(x.get("lan") or 0)
                                     for x in (_DEPS.pending(bid) if _DEPS.pending else []) if int(x.get("lan") or 0) > 0}
            except Exception:      # noqa: BLE001
                self.pending[bid] = {}

        def called_chats(self):
            """The chat ids someone called a bot in (any bot of the inbox), for `state_rows(maybe_you=...)`; None when
            there are too many to hand to one query, and the caller then reads every row."""
            ids = set()
            for bid in conversations.inbox_bot_ids():
                self._load(bid)
                ids.update(self.pending.get(bid) or {})
            return sorted(ids) if len(ids) <= conversations.MAX_CALLED_CHATS else None

        def of(self, row: dict) -> dict:
            bid = str(row.get("bot_id") or "")
            self._load(bid)
            bot = self.bots.get(bid) if bid else None
            return inbox_state.state(row, bot, self.running.get(bid, False), self.pending.get(bid, {}),
                                     conversations.khach_dang_cho(row, self.hesitant),
                                     no_bot_wanted=str(row.get("channel_account_id") or "") in self.no_bot)

    def _attach_state(items: list, ctx: "_StateCtx") -> None:
        for it in items:
            st = ctx.of(it)
            bot = ctx.bots.get(str(it.get("bot_id") or "")) or {}
            yield_min = bot.get("nhuong_tay_phut")
            # A group may carry its own "speak when" (2026-12-08): `reply_when` is what applies here, `reply_when_bot`
            # the bot's own, `reply_when_own` this group's pick ("" = follows the bot).
            own = ""
            if bot and it.get("chat_type") == "group":
                p = conversations.chat_reply_when(it)
                if p and str(p.get("bot_id") or "") == str(bot.get("id") or ""):
                    own = str(p.get("value") or "")
            bot_rw = str(bot.get("reply_when") or "")
            it.update(who=st["who"], who_code=st["who_code"], ai_allowed=st["ai_allowed"], ai_pending=st["pending"],
                      draft=st["draft"], reply_when=own or bot_rw, reply_when_bot=bot_rw, reply_when_own=own,
                      yield_min=yield_min if isinstance(yield_min, int) else None)

    def _day_range(date_from: str, date_to: str) -> tuple:
        """("YYYY-MM-DD", "YYYY-MM-DD"), both days included, in the server's time zone -> (since, until) timestamps.
        A missing or unreadable end stays open (0); the two ends swap when given backwards."""
        def midnight(v: str) -> float:
            try:
                return time.mktime(time.strptime(str(v or "").strip()[:10], "%Y-%m-%d"))
            except (ValueError, OverflowError):
                return 0.0
        a, b = midnight(date_from), midnight(date_to)
        if a and b and b < a:
            a, b = b, a
        return a, (midnight(time.strftime("%Y-%m-%d", time.localtime(b + 36 * 3600))) if b else 0.0)

    def _ids_param(raw: str) -> list:
        return [x.strip() for x in str(raw or "").split(",") if x.strip()]

    @router.get("/conversations")
    async def conversations_list(channel: str = "", bot_id: str = "", account_id: str = "",
                                 q: str = "", mode: str = "", limit: int = 50, offset: int = 0,
                                 status: str = "", chat_type: str = "", tag: int = 0, has_contact: int = 0,
                                 sort: str = "", account_ids: str = "", who: str = "", tags_any: str = "",
                                 tags_none: str = "", date_from: str = Query("", alias="from"),
                                 date_to: str = Query("", alias="to"), last_by: str = "", pinned: int = 0,
                                 brain: str = "", kind: str = "", has_phone: int = 0, network: str = "",
                                 channels: int = 1, brief: int = 0):
        """Danh sách hội thoại mới nhất trước, kèm vài con số đầu trang (cùng bộ lọc).

        0.65.3: thêm `status` (unread | need_reply | human) và `chat_type` (group | private); mỗi hàng có `bot_name`;
        `facets` là số hội thoại cho từng lựa chọn dropdown (toàn hòm thư, không theo bộ lọc) và `bots` là danh sách bot
        có hội thoại kèm tên, cho dropdown Bot.

        2026-10-25: `tag` (inbox tag id), `has_contact=1` (the customer left a phone number or email) and `sort=waiting`
        (unanswered customer message waiting longest first). Each row has `tags`; the first page also returns `tags`, the
        owner's tag list with counts, and `facets.has_contact`.

        Chatbot v5 (2026-10-28): `account_ids` (comma-separated account keys, the channel picker), `tags_any` /
        `tags_none` (comma-separated tag ids), and `who` (you | ai | owner | log, see `inbox_state`). Every row carries
        `who`, `who_code`, `ai_allowed`, `ai_pending` and `draft`; the first page also returns `who_counts` for the
        same filters without `who`, plus `you_by_account` ("Needs you" per account key) and `you_total`, both over the
        whole inbox whatever the filters.

        2026-10-25 (row menu): hidden conversations stay out of the list unless `status=hidden` asks for exactly them;
        a search (`q`) finds them too, so a customer the owner hid can always be looked up. `facets.status.hidden`
        counts them.

        #1243, #2452: `brain` keeps the conversations of that brain's channel accounts only, in the list, the counts and
        the facets, by the same rule as the Channels tab (`channel_accounts.keys_of_other_brains`): a personal Zalo
        belongs to the brain of its bot, and a chat nothing assigns belongs to the default brain. Without it, every
        brain's conversations come back, as before (internal callers and "all brains").

        The quick row (owner, 2026-11-24): `kind` (message | comment, see `conversations._comment_sql`) and
        `has_phone=1` (the customer left a phone number; `has_contact` still means phone or email). The first page also
        returns `quick_counts` {message, comment, phone}: how many rows each choice would show with every other filter,
        `who` included, so a number on the row is what tapping it lists.
        #1633: `network` keeps the chats of one social network (instagram, tiktok...), whatever channel brought them;
        `facets.networks` counts the chats of each network, for the Filter menu.
        `channels=0` leaves the channel list out of the first page: the inbox's 5-second tick already holds it.
        `brief=1` (owner, 2026-11-30: the Channels tab's "Groups and people" took long to load) returns only `items` and,
        on the first page, `total` counted in SQL: no state of every matching row, no whole-inbox counts, no facets,
        tags or channel list. Ignored together with `who`, whose filter needs the state of every row, and when `q` is a
        full phone number, which may ask Zalo."""
        # The store work runs in a worker thread (owner, 2026-11-07: the Chatbot page loaded slowly): this list is asked
        # every 5 seconds, and done on the event loop it held up every other request of the server while it counted.
        # It reads the bot list and the inbox's account rows, so it runs off the event loop as well.
        others = (await run_in_threadpool(channel_accounts.keys_of_other_brains, brain)) if str(brain or "").strip() else []
        # A full phone number in the search still takes the full path below: it asks Zalo who owns the number.
        if brief and who not in inbox_state.WHO and not conversations.chuan_hoa_sdt(q):
            return await run_in_threadpool(_brief_page, channel, bot_id, account_id, q, mode, limit, offset, status,
                                           chat_type, tag, has_contact, sort, account_ids, tags_any, tags_none,
                                           date_from, date_to, last_by, pinned, others, kind, has_phone, network)
        rows = await run_in_threadpool(_list_rows, channel, bot_id, account_id, q, mode, limit, offset, status, chat_type,
                                       tag, has_contact, sort, account_ids, who, tags_any, tags_none, date_from, date_to,
                                       last_by, pinned, others, kind, has_phone, network)
        items, who_counts, total, hesitant, extra, ctx, quick_counts = rows
        if offset > 0:
            return {"ok": True, "items": items}
        phone_lookup = None
        if q and conversations.chuan_hoa_sdt(q) and channel in ("", "zalo_personal") \
                and (not account_id or account_id.startswith("zalo_personal:")):
            items, phone_lookup = await _tim_sdt_tren_zalo(items, q, dict(
                channel=channel, bot_id=bot_id, account_id=account_id, q=q, mode=mode, limit=limit,
                status=status, chat_type=chat_type, hesitant=hesitant, **extra))
            await run_in_threadpool(_attach_state, items, ctx)
        head = await run_in_threadpool(_first_page_extras, items, hesitant, bot_id, channel, account_id, others)
        import zalo_personal_channel as zc
        await run_in_threadpool(zc.inbox_open)      # someone looks at the inbox: Zalo's labels are read more often
        if not channels:
            # The inbox's 5-second refresh already holds the channel list (it changes only when a pack is installed),
            # and with pack logos it is the heaviest part of the first page (#1999), so a tick asks without it.
            head.pop("channels", None)
        return {"ok": True, "items": items, "who_counts": who_counts, "quick_counts": quick_counts, "total": total, **head,
                "phone_lookup": phone_lookup}

    def _list_rows(channel, bot_id, account_id, q, mode, limit, offset, status, chat_type, tag, has_contact, sort,
                   account_ids, who, tags_any, tags_none, date_from, date_to, last_by, pinned, others=(), kind="",
                   has_phone=0, network="") -> tuple:
        """The blocking part of GET /conversations: `(items, who_counts, total, hesitant, extra, ctx, quick_counts)`.
        From the second page on the rows already carry `bot_name` and `need_reply`."""
        hesitant = _hesitant()
        hidden = "only" if status == "hidden" else ("" if q.strip() else "exclude")
        since, until = _day_range(date_from, date_to)
        kind = kind if kind in conversations.KINDS else ""
        extra = dict(tag=tag, has_contact=bool(has_contact), sort=sort, hidden=hidden,
                     account_ids=_ids_param(account_ids), tags_any=_ids_param(tags_any), tags_none=_ids_param(tags_none),
                     since=since, until=until, last_by=last_by, pinned=bool(pinned),
                     exclude_account_ids=list(others or []), kind=kind, has_phone=bool(has_phone), network=network)
        ctx = _StateCtx(hesitant)
        who = who if who in inbox_state.WHO else ""
        who_counts, total, quick_counts = None, None, None
        if who or offset == 0:
            # The state needs the bot record, so it is worked out here rather than in SQL: every matching row once,
            # then one page of the ids that kept the wanted `who`. The quick row's two filters are applied here, on the
            # same rows: its numbers need the rows of the other kind, so no second query is asked for them.
            base = dict(extra, kind="", has_phone=False)
            if account_id:
                base["account_ids"] = (base["account_ids"] or []) + [account_id]
            rows_all = conversations.state_rows(channel=channel, bot_id=bot_id, q=q, status=status, chat_type=chat_type,
                                                hesitant=hesitant, **base)
            pairs = [(r, ctx.of(r)["who"]) for r in rows_all]
            quick_counts = _quick_counts(pairs, who, kind, bool(has_phone))
            states = [(r["id"], w) for r, w in pairs if conversations.quick_match(r, kind, bool(has_phone))]
            who_counts = inbox_state.count({"who": w} for _, w in states)
            # Every row the filters match (the Channels tab pages through an account's chats with it).
            total = len(states)
            # "Needs you" per channel account (the channel picker's badges) and in all (the tab's badge) count the whole
            # inbox: ticking one Page or searching must not make the other Pages' numbers vanish.
            narrowed = bool(channel or bot_id or account_id or q or status or chat_type or tag or has_contact
                            or base["account_ids"] or base["tags_any"] or base["tags_none"] or since or until
                            or base["last_by"] or pinned or base["network"])
            # Only "you" is counted from this second read, so it asks for the rows that can be "you" (a few unread
            # chats) instead of every row of the inbox (performance, 2026-12-14: it was half of a filtered page).
            every = ([(r, ctx.of(r)["who"]) for r in conversations.state_rows(
                         hesitant=hesitant, hidden="exclude", exclude_account_ids=base["exclude_account_ids"],
                         maybe_you=ctx.called_chats())]
                     if narrowed else pairs)
            by_acc, you_total = {}, 0
            for r, w in every:
                if w == "you":
                    k = str(r.get("channel_account_id") or "")
                    by_acc[k] = by_acc.get(k, 0) + 1
                    you_total += 1
            who_counts["you_by_account"] = by_acc
            who_counts["you_total"] = you_total
        if who:
            keep = [i for i, w in states if w == who]
            page = keep[max(0, offset):max(0, offset) + max(1, min(int(limit or 50), conversations.MAX_DANH_SACH))]
            items = conversations.danh_sach(channel=channel, bot_id=bot_id, account_id=account_id, q=q, mode=mode,
                                            limit=len(page) or 1, offset=0, status=status, chat_type=chat_type,
                                            hesitant=hesitant, ids=page, **extra)
        elif offset == 0 and not mode and not kind and not (account_id and extra["account_ids"]):
            # The first page is the head of the rows just read for the state (same filters, same order), so it is
            # fetched by id instead of running the filter a second time: a search or "needs reply" reads the whole
            # inbox, and did it twice per page (performance, 2026-12-14). Not with `mode`, `kind` or an account given
            # both ways: the state read does not apply those exactly as the list does.
            page = [i for i, _ in states][:max(1, min(int(limit or 50), conversations.MAX_DANH_SACH))]
            items = conversations.danh_sach(channel=channel, bot_id=bot_id, account_id=account_id, q=q, limit=len(page) or 1,
                                            offset=0, status=status, chat_type=chat_type, hesitant=hesitant, ids=page,
                                            **extra)
        else:
            items = conversations.danh_sach(channel=channel, bot_id=bot_id, account_id=account_id,
                                            q=q, mode=mode, limit=limit, offset=offset,
                                            status=status, chat_type=chat_type, hesitant=hesitant, **extra)
        _attach_state(items, ctx)
        if offset > 0:
            # Trang thứ hai trở đi (0.65.11, cuộn xuống thì tải thêm) chỉ cần các dòng: số đếm, bộ lọc và danh sách bot đã có từ trang
            # đầu, tính lại cho mỗi trang là tốn công vô ích.
            for it in items:
                it["bot_name"] = _ten_bot(str(it.get("bot_id") or ""))
                it["need_reply"] = conversations.can_tra_loi(it, hesitant)
        return items, who_counts, total, hesitant, extra, ctx, quick_counts

    def _brief_page(channel, bot_id, account_id, q, mode, limit, offset, status, chat_type, tag, has_contact, sort,
                    account_ids, tags_any, tags_none, date_from, date_to, last_by, pinned, others, kind, has_phone,
                    network) -> dict:
        """GET /conversations?brief=1: one page of rows with their state, plus `total` on the first page. The full first
        page reads every matching row (and, once filtered, every row of the inbox) to count who handles each; a list
        that only pages through one account's chats needs none of that."""
        hesitant = _hesitant()
        since, until = _day_range(date_from, date_to)
        loc = dict(channel=channel, bot_id=bot_id, account_id=account_id, q=q, mode=mode, status=status,
                   chat_type=chat_type, hesitant=hesitant, tag=tag, has_contact=bool(has_contact),
                   hidden="only" if status == "hidden" else ("" if q.strip() else "exclude"),
                   account_ids=_ids_param(account_ids), tags_any=_ids_param(tags_any), tags_none=_ids_param(tags_none),
                   since=since, until=until, last_by=last_by, pinned=bool(pinned), exclude_account_ids=list(others or []),
                   kind=kind if kind in conversations.KINDS else "", has_phone=bool(has_phone), network=network)
        items = conversations.danh_sach(limit=limit, offset=offset, sort=sort, **loc)
        _attach_state(items, _StateCtx(hesitant))
        for it in items:
            it["bot_name"] = _ten_bot(str(it.get("bot_id") or ""))
            it["need_reply"] = conversations.can_tra_loi(it, hesitant)
        out = {"ok": True, "items": items}
        if offset <= 0:
            out["total"] = conversations.count_list(**loc)
        return out

    def _quick_counts(pairs: list, who: str, kind: str, has_phone: bool) -> dict:
        """The numbers on the quick row: `message` and `comment` under the phone choice, `phone` under the kind choice,
        all under `who`. `pairs`: (row, who) of the rows matching every other filter. Each number is what the list shows
        once that choice is tapped."""
        out = {"message": 0, "comment": 0, "phone": 0}
        for r, w in pairs:
            if who and w != who:
                continue
            comment = conversations.is_comment_chat(r)
            phone = conversations.is_phone_contact(r.get("contact"))
            if phone or not has_phone:
                out["comment" if comment else "message"] += 1
            if phone and (not kind or comment == (kind == "comment")):
                out["phone"] += 1
        return out

    def _first_page_extras(items: list, hesitant, bot_id: str, channel: str, account_id: str, others=()) -> dict:
        """What only the first page carries (counts, filter options, tags, channels); also names each row's bot."""
        facets = conversations.dem_bo_loc(hesitant, exclude_account_ids=list(others or []))
        ten = {bid: _ten_bot(bid) for bid in facets["bots"] if bid}
        for it in items:
            it["bot_name"] = ten.get(str(it.get("bot_id") or "")) or _ten_bot(str(it.get("bot_id") or ""))
            it["need_reply"] = conversations.can_tra_loi(it, hesitant)
        return {"stats": conversations.thong_ke(bot_id=bot_id, channel=channel, account_id=account_id,
                                                exclude_account_ids=list(others or [])),
                "facets": facets,
                "bots": [{"id": bid, "name": ten[bid], **facets["bots"][bid]} for bid in ten],
                "tags": conversations.list_tags(), "one_tag_accounts": conversations.one_tag_accounts(),
                "channels": channels.cho_giao_dien()}

    async def _tim_sdt_tren_zalo(items: list, q: str, loc: dict) -> tuple:
        """0.216.0: ô tìm kiếm là một số điện thoại đầy đủ mà chưa khách nào trong hòm thư mang số đó: hỏi Zalo của các
        tài khoản Zalo cá nhân số này là ai, gắn số vào khách đó rồi tìm lại. Trả `(items, phone_lookup)`; `phone_lookup`
        là None khi không cần hỏi (đã có khách mang số này) và cho giao diện biết người mang số chưa có cuộc chat nào."""
        import zalo_phone_lookup
        sdt = conversations.chuan_hoa_sdt(q)
        if any(it.get("customer_phone") == sdt for it in items):
            return items, None
        r = await zalo_phone_lookup.lookup(sdt, account_id=loc.get("account_id") or "")
        if not r["results"]:
            return items, None
        if any(x["uid"] for x in r["results"]):
            items = conversations.danh_sach(**loc)
        for x in r["results"]:
            kenh, _, tk = x["account_id"].partition(":")
            # `has_chat`: có cuộc chat riêng trong kho; `shown`: nó nằm trong danh sách đang hiện (bộ lọc có thể ẩn nó).
            x["has_chat"] = bool(x["uid"]) and conversations.co_tin(kenh, tk, x["uid"])
            x["shown"] = bool(x["uid"]) and any(
                it.get("channel_account_id") == x["account_id"]
                and x["uid"] in (it.get("customer_external_id"), it.get("external_chat_id")) for it in items)
        return items, r

    @router.get("/conversations/insights")
    async def conversations_insights(days: int = 7, date_from: str = Query("", alias="from"),
                                     date_to: str = Query("", alias="to"), account: str = "", brain: str = ""):
        """The Stats tab (Chatbot v5): this period against the one of the same length right before it, plus "needs you"
        right now and the bot names. The period is `from`..`to` (days included, the date range picker), or else the
        last `days` (1, 7 or 30) counted from midnight of the server's day. `account` (0.401.0): one inbox account only.
        `brain` (#2452): that brain's accounts only, in the numbers and the account picker, as the Conversations list."""
        now = time.time()
        since, until = _day_range(date_from, date_to)
        if since and until:
            n = max(1, round((until - since) / 86400))
            until = min(until, now)
        else:
            n = days if days in (1, 7, 30) else 7
            lt = time.localtime()
            midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
            since, until = midnight - (n - 1) * 86400, now
        # Counted in a worker thread: a month of a busy inbox takes a while, and the rest of the server must not wait on it.
        return await run_in_threadpool(_insights, since, until, n, account, brain)

    def _insights(since: float, until: float, n: int, account: str, brain: str = "") -> dict:
        others = channel_accounts.keys_of_other_brains(brain) if str(brain or "").strip() else []
        accounts = conversations.stats_accounts(exclude_account_ids=others)
        account = account if any(a["id"] == account for a in accounts) else ""
        cur = conversations.insights_cached(since, until, account, exclude_account_ids=others)
        prev = conversations.insights_cached(since - n * 86400, since, account, exclude_account_ids=others)
        ctx = _StateCtx(_hesitant())
        you = sum(1 for r in conversations.state_rows(hesitant=ctx.hesitant, hidden="exclude", exclude_account_ids=others,
                                                      account_ids=[account] if account else None)
                  if ctx.of(r)["who"] == "you")
        names = {bid: _ten_bot(bid) for bid in set(cur["by_bot"]) | set(prev["by_bot"])}
        return {"ok": True, "days": n, "since": since, "until": until, "now": cur, "before": prev, "needs_you": you, "bot_names": names,
                "channels": channels.cho_giao_dien(), "accounts": accounts, "account": account}

    @router.get("/conversations/stats")
    async def conversations_stats(bot_id: str = "", channel: str = "", account_id: str = ""):
        return {"ok": True, "stats": conversations.thong_ke(bot_id=bot_id, channel=channel,
                                                              account_id=account_id)}

    # ---- inbox tags (2026-10-25). Declared before /conversations/{conv_id}, which would otherwise catch "tags".
    _TAG_ERR = {
        "empty": (400, "Tên tag đang trống", "The tag name is empty"),
        "duplicate": (409, "Đã có tag tên này", "A tag with this name already exists"),
        "limit": (400, f"Tối đa {conversations.MAX_INBOX_TAGS} tag", f"At most {conversations.MAX_INBOX_TAGS} tags"),
        "missing": (404, "Không có tag này", "No such tag"),
    }

    def _tag_err(code: str):
        st, vi, en = _TAG_ERR.get(code, _TAG_ERR["missing"])
        return JSONResponse({"ok": False, "code": code, "error": localefmt.chu(vi, en)}, status_code=st)

    @router.get("/conversations/tags")
    async def conversations_tags():
        """The owner's inbox tags with how many conversations carry each, and the colour palette."""
        return {"ok": True, "tags": conversations.list_tags(), "colors": list(conversations.TAG_COLORS)}

    @router.post("/conversations/tags")
    async def conversations_tag_create(name: str = Form(...), color: str = Form("")):
        tag, err = conversations.create_tag(name, color)
        return {"ok": True, "tag": tag, "tags": conversations.list_tags()} if tag else _tag_err(err)

    @router.post("/conversations/tags/{tag_id}")
    async def conversations_tag_update(tag_id: int, name: Optional[str] = Form(None), color: Optional[str] = Form(None)):
        """Rename and/or recolour a tag (fields left out stay as they are)."""
        ok, err = conversations.update_tag(tag_id, name=name, color=color)
        return {"ok": True, "tags": conversations.list_tags()} if ok else _tag_err(err)

    @router.delete("/conversations/tags/{tag_id}")
    async def conversations_tag_delete(tag_id: int):
        """Delete a tag; it comes off every conversation."""
        return {"ok": True, "tags": conversations.list_tags()} if conversations.delete_tag(tag_id) else _tag_err("missing")

    @router.get("/conversations/channels")
    async def conversations_channels():
        """Bí danh của GET /channels/accounts (0.61.0): mọi tài khoản kênh, một khuôn."""
        return {"ok": True, "accounts": channels_routes._tai_khoan_thong_nhat(),
                "channels": channels.cho_giao_dien()}

    @router.post("/conversations/zalo/{conn_id}/watch")
    async def conversations_zalo_watch(conn_id: str, on: str = Form("1")):
        """Bí danh cũ của POST /channels/accounts/{id}/watch cho Zalo cá nhân."""
        m = channels.module("zalo_personal")
        if not m:
            return JSONResponse({"ok": False, "error": localefmt.chu("kênh Zalo cá nhân chưa có trong sổ",
                                                                      "the personal Zalo channel is not in the registry")}, status_code=400)
        r = m.bat(conn_id, str(on).strip().lower() in ("1", "true", "on", "yes"))
        return r if r.get("ok") else JSONResponse(r, status_code=400)

    @router.get("/conversations/{conv_id}")
    async def conversations_detail(conv_id: int):
        d = conversations.chi_tiet(conv_id)
        return {"ok": True, "conversation": d} if d else _404()

    @router.get("/conversations/{conv_id}/messages")
    async def conversations_messages(conv_id: int, limit: int = 100, before: int = 0, after: int = 0, read: int = 0):
        """Tin của một hội thoại, cũ trước mới sau.

        Mặc định lấy `limit` tin MỚI NHẤT; `before=<id>` lấy các tin cũ hơn id đó (kéo lên để xem thêm); `after=<id>` (0.65.11) chỉ lấy tin MỚI
        hơn id đó, dành cho nhịp làm mới 5 giây. `has_more` cho biết còn tin cũ hơn tin đầu của phần trả về hay không.

        `read=1`: mark the conversation read first, as POST /read does, so opening a chat is one round trip and the state
        returned (who handles it, unread count) already reflects the open."""
        if read and not conversations.danh_dau_da_doc(conv_id):
            return _404()
        d = conversations.chi_tiet(conv_id)
        if not d:
            return _404()
        _attach_state([d], _StateCtx(_hesitant()))
        moi = after > 0
        # Only when the chat is opened (the first page), never on the 5-second poll (`after`) or scrolling up (`before`).
        if not moi and not before and _post_card_due(d):
            asyncio.create_task(_fill_post_card(dict(d)))
        elif not moi and not before and _ad_card_due(d):
            asyncio.create_task(_fill_ad_card(dict(d)))
        msgs = [conversations.inbox_message(m) for m in
                conversations.tin_nhan(conv_id, limit=limit, before_id=before, after_id=after)]
        d["bot_name"] = _ten_bot(str(d.get("bot_id") or ""))
        bot_id = str(d.get("bot_id") or "")
        # The agent's own icon, so its messages carry it (owner, 2026-11-22). A message keeps the icon it was sent with
        # (`metadata.bot_icon`); this covers older messages written before that field existed.
        d["bot_icon"] = str((chatbot_store.get_bot(bot_id) or {}).get("icon") or "") if bot_id else ""
        # Lý do bot im gắn với tin khách CUỐI của cuộc chat, không phải cuối phần trả về: nhịp chỉ hỏi tin mới có thể trả rỗng, và
        # kéo lên xem tin cũ thì phần trả về không chứa tin cuối.
        cuoi = msgs if (not moi and not before) else conversations.tin_nhan(conv_id, limit=1)
        # `bot_running`: giao diện cần biết bot có đang chạy để bật hay nói lý do tắt nút "Trả lời giúp tin này".
        # Pinned messages ride along (2026-11-24) so a pin made in another tab shows on the next beat; a chat with none
        # costs nothing more.
        pins = conversations.pins_of(conv_id) if d.get("pin_ids") else []
        return {"ok": True, "conversation": d, "messages": msgs, "pins": pins,
                "recalled": conversations.recalled_ids(conv_id) if moi and d.get("channel") == "zalo_personal" else [],
                "bot_silence": _bot_silence(d, cuoi),
                "has_more": (False if moi else (bool(msgs) and conversations.co_tin_cu(conv_id, msgs[0]["id"]))),
                "bot_running": bool(bot_id and (_DEPS.bot_status(bot_id) or {}).get("running"))}

    @router.post("/conversations/{conv_id}/read")
    async def conversations_read(conv_id: int):
        return {"ok": True} if conversations.danh_dau_da_doc(conv_id) else _404()

    @router.post("/conversations/{conv_id}/unread")
    async def conversations_unread(conv_id: int):
        """Mark a conversation unread again (row menu). Opening it marks it read, as `/read` always did."""
        return {"ok": True, "conversation": conversations.chi_tiet(conv_id)} if conversations.mark_unread(conv_id) else _404()

    @router.post("/conversations/{conv_id}/hide")
    async def conversations_hide(conv_id: int, hidden: str = Form("1")):
        """Hide (hidden=1) a conversation from the inbox list or bring it back (hidden=0). A new customer message
        unhides it on its own."""
        ok = conversations.set_hidden(conv_id, str(hidden).strip().lower() not in ("0", "false", ""))
        return {"ok": True, "conversation": conversations.chi_tiet(conv_id)} if ok else _404()

    @router.post("/conversations/{conv_id}/pin")
    async def conversations_pin(conv_id: int, pinned: str = Form("1")):
        """Ghim (pinned=1) hoặc bỏ ghim (pinned=0) một cuộc chat lên đầu hòm thư."""
        ok = conversations.dat_ghim(conv_id, str(pinned).strip().lower() not in ("0", "false", ""))
        return {"ok": True, "conversation": conversations.chi_tiet(conv_id)} if ok else _404()

    @router.get("/conversations/{conv_id}/pins")
    async def conversations_pins(conv_id: int):
        """The messages pinned in this conversation, first = the one the bar above the messages shows."""
        if not conversations.chi_tiet(conv_id):
            return _404()
        return {"ok": True, "pins": conversations.pins_of(conv_id), "max": conversations.MAX_PINS}

    @router.post("/conversations/{conv_id}/pins")
    async def conversations_pin_message(conv_id: int, message_id: int = Form(...), action: str = Form("pin")):
        """Pin a message of this conversation (`action=pin`, it goes to the top), unpin it (`unpin`) or move it to the
        top (`top`). Javis only: nothing is pinned on the channel itself."""
        action = str(action or "").strip().lower()
        if action not in ("pin", "unpin", "top"):
            return JSONResponse({"ok": False, "error": "bad action"}, status_code=400)
        pins, err = conversations.set_message_pin(conv_id, message_id, action)
        if err == "too_many":
            return JSONResponse({"ok": False, "error": "too_many", "max": conversations.MAX_PINS}, status_code=409)
        if err:
            return _404()
        return {"ok": True, "pins": pins}

    @router.post("/conversations/{conv_id}/tags")
    async def conversations_set_tag(conv_id: int, tag_id: int = Form(...), on: str = Form("1")):
        """Put a tag on this conversation (on=1) or take it off (on=0). Returns the conversation's tags."""
        tags = conversations.set_conversation_tag(conv_id, tag_id, str(on).strip().lower() not in ("0", "false", ""))
        return {"ok": True, "tags": tags} if tags is not None else _404()

    @router.post("/conversations/{conv_id}/reply")
    async def conversations_reply(conv_id: int, text: str = Form(...), reply_to: int = Form(0)):
        """Chủ trả lời khách ngay từ Hộp thư (Chatbot V2 bản V1.2).

        Gửi qua năng lực `gui` của kênh trong sổ đăng ký: bot Telegram/Zalo gửi bằng token của
        tài khoản, Zalo cá nhân gửi bằng MCP dưới danh tính chủ. Gửi được thì ghi vào kho như
        tin `human`, và nếu cuộc này có bot đang trực ở chế độ AI thì TIẾP QUẢN luôn (chuyển
        `human`): người vừa nhắn tay mà bot chen vào câu sau là khách đọc hai giọng một lúc.
        Trả `tiep_quan: true` để giao diện nói ra điều đó.
        """
        r = await owner_reply(conv_id, text, reply_to=reply_to)
        if r.get("ok"):
            return r
        return JSONResponse(r, status_code=404 if r.get("code") == "not_found" else 400)

    def _private_target(msgs: list, wanted: str = "") -> tuple:
        """The comment a private message answers (0.446.0): `wanted` when it is one of the customer's comments in this
        thread, else the newest customer comment that has not had one yet. Returns (comment, all_used)."""
        used = {str((m.get("metadata") or {}).get("private_reply_to") or "") for m in msgs if m.get("sender_type") == "human"}
        # 2026-11-30: a private reply marks the comment itself (`private_sent`) instead of writing a bubble in the thread.
        used |= {str(m.get("external_message_id") or "") for m in msgs
                 if m.get("sender_type") == "customer" and (m.get("metadata") or {}).get("private_sent")}
        mine = [m for m in msgs if m.get("sender_type") == "customer" and str(m.get("external_message_id") or "")]
        if wanted:
            hit = [m for m in mine if str(m.get("external_message_id")) == wanted]
            return (hit[-1] if hit else None), False
        free = [m for m in mine if str(m.get("external_message_id")) not in used]
        return (free[-1] if free else None), bool(mine)

    @router.post("/conversations/{conv_id}/private-reply")
    async def conversations_private_reply(conv_id: int, text: str = Form(...), comment_id: str = Form("")):
        """Message a Facebook or Instagram commenter privately from their comment thread (0.446.0, Meta's Private
        Replies; Instagram from 0.447.0).

        The message lands in the person's Messenger (or Instagram) inbox from the Page. Meta allows ONE per comment, within 7 days of
        it; once the person answers, it is an ordinary Messenger chat with the Page. The message is recorded twice: in
        the comment thread (marked private, so the owner sees what was sent and which comment got it) and in the
        Messenger chat it opens, which the person's answer then joins. That chat is taken over like any chat the owner
        writes in by hand, so the bot does not cut in on the owner's own conversation."""
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        chat = str(c.get("external_chat_id") or "")
        if c.get("channel") != "messenger" or not chat.startswith(("cmt:", "igc:")):
            return JSONResponse({"ok": False, "code": "not_comment", "error": localefmt.chu(
                "Chỉ nhắn riêng được từ một hội thoại bình luận Facebook hoặc Instagram",
                "Only a Facebook or Instagram comment thread can send a private message")}, status_code=400)
        instagram = chat.startswith("igc:")
        txt = str(text or "").strip()
        if not txt:
            return JSONResponse({"ok": False, "error": localefmt.chu("tin rỗng", "empty message")}, status_code=400)
        msgs = conversations.tin_nhan(conv_id, limit=200)
        target, all_used = _private_target(msgs, str(comment_id or "").strip())
        if not target:
            return JSONResponse({"ok": False, "code": "already_sent" if all_used else "no_comment", "error": localefmt.chu(
                "Mọi bình luận trong hội thoại này đã được nhắn riêng. Messenger chỉ cho nhắn riêng một lần mỗi bình luận; "
                "khách trả lời là tiếp tục được trong hội thoại Messenger." if all_used else "Không tìm thấy bình luận nào của khách",
                "Every comment in this thread already got its private message. Messenger allows one per comment; once the "
                "person answers, carry on in the Messenger chat." if all_used else "No comment from the customer found")},
                status_code=409 if all_used else 400)
        raw = _tk_goc(c)
        import messenger_bot
        bot = messenger_bot.MessengerBot(channel_accounts.get_token(raw), "", None, giau_trang_thai=True)
        cid = str(target.get("external_message_id"))
        r = await bot.private_reply(cid, txt)
        if not r.get("ok"):
            return JSONResponse({"ok": False, "code": "send_failed", "error": r.get("error") or localefmt.chu(
                "không gửi được", "could not send")}, status_code=400)
        base = {"channel": "messenger", "account_id": raw, "account_name": c.get("account_name") or "",
                "bot_id": c.get("bot_id") or "", "sender_type": "human", "sender_name": "Bạn", "message_type": "text",
                "text": txt}
        # 2026-11-30 (owner: "nhắn tin riêng thì mở đoạn chat với khách đấy, chứ không phải nhắn chung vào hội thoại ở
        # bình luận"): the private message lives in the private chat only. The comment keeps a mark (`private_sent`,
        # and `private_dm` once that chat exists) so its "Message privately" button opens that chat from then on.
        dm_id = 0
        psid = r.get("recipient_id") or ""
        if psid and instagram:
            # The Instagram chat it opens carries the same `ig:` id the webhook gives the person's answer (0.447.0).
            psid = "ig:" + psid
        if psid:
            who = str(target.get("sender_name") or c.get("customer_name") or "")
            d = conversations.ghi_su_kien({**base, "external_chat_id": psid, "chat_type": "private", "chat_title": who,
                                           "external_message_id": r.get("message_id") or "",
                                           "metadata": {"tu_javis": True, "from_comment": cid,
                                                        "from_comment_text": str(target.get("text") or "")[:300],
                                                        "from_comment_chat": int(conv_id)}}, dem_chua_doc=False)
            dm_id = int(d.get("conversation_id") or 0)
            if dm_id and c.get("bot_id"):
                dm = conversations.chi_tiet(dm_id) or {}
                if str(dm.get("mode") or "ai") == "ai":
                    conversations.dat_che_do(dm_id, "human")
        if target.get("id"):
            conversations.set_message_meta(int(target["id"]), {"private_sent": True, "private_dm": dm_id or None})
        return {"ok": True, "comment_id": cid, "dm_conversation_id": dm_id,
                "conversation": conversations.chi_tiet(conv_id)}

    @router.get("/conversations/{conv_id}/private-chat")
    async def conversations_private_chat(conv_id: int, comment_id: str = ""):
        """The private chat a comment's "Message privately" button opens (2026-11-30): `dm_conversation_id` when the
        commenter already has one from a private reply to this comment, else 0 and `can_send` (one private message per
        comment, Meta's rule). Only Facebook and Instagram comment threads have one."""
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        chat = str(c.get("external_chat_id") or "")
        if c.get("channel") != "messenger" or not chat.startswith(("cmt:", "igc:")):
            return {"ok": True, "dm_conversation_id": 0, "can_send": False}
        msgs = conversations.tin_nhan(conv_id, limit=200)
        cid = str(comment_id or "").strip()
        target, _all_used = _private_target(msgs, cid)
        dm = conversations.private_chat_of_comment(str(c.get("channel_account_id") or ""), cid) if cid else 0
        sent = bool(dm) or any(str((m.get("metadata") or {}).get("private_reply_to") or "") == cid for m in msgs) or \
            bool(target and (target.get("metadata") or {}).get("private_sent"))
        return {"ok": True, "dm_conversation_id": dm, "can_send": bool(target) and not sent,
                "name": str((target or {}).get("sender_name") or c.get("customer_name") or "")}

    # ---- Profile, block, delete (0.447.0; what each platform allows is in `conversation_actions`) ----
    @router.get("/conversations/{conv_id}/profile")
    async def conversations_profile(conv_id: int):
        import conversation_actions as ca
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        r = await ca.profile(c)
        return r if r.get("ok") else JSONResponse(r, status_code=400)

    @router.post("/conversations/{conv_id}/send-images")
    async def conversations_send_images(conv_id: int, files: list[UploadFile] = File(...)):
        """Only Page DMs. A fallback tells the composer that no album reached the recipient."""
        import uuid
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        chat = str(c.get("external_chat_id") or "")
        names = [_safe_name(f.filename or "") for f in files]
        if (c.get("channel") != "messenger" or not chat or ":" in chat or c.get("chat_type") != "private"
                or not 2 <= len(files) <= 30 or any(not is_image_name(n) or file_refusal(c, n) for n in names)):
            return JSONResponse({"ok": False, "error": localefmt.chu(
                "Chọn từ 2 đến 30 ảnh cho tin riêng Messenger.", "Choose 2 to 30 photos for a Messenger DM.")}, status_code=400)
        staged = []
        sent = False
        try:
            for f, name in zip(files, names):
                data = await f.read(MAX_SENT_FILE + 1)
                if not data or len(data) > MAX_SENT_FILE:
                    return JSONResponse({"ok": False, "error": localefmt.chu(
                        "Ảnh rỗng hoặc lớn hơn 25 MB.", "Image is empty or larger than 25 MB.")}, status_code=400)
                dest = _sent_dir(conv_id) / f"{uuid.uuid4().hex}_{name}"
                staged.append((dest, name, len(data)))
                await run_in_threadpool(_store_sent_file, dest, data)
            result = await channels.module("messenger").send_images(_send_account(c), chat, [x[0] for x in staged])
            if result.get("fallback"):
                return {"fallback": True}
            if not result.get("ok"):
                return JSONResponse(result, status_code=400)
            sent = True
            for dest, name, size in staged:
                _record_sent_file(c, dest, name, size)
            return {"ok": True}
        finally:
            if not sent:
                for dest, _, _ in staged:
                    await run_in_threadpool(dest.unlink, True)

    @router.post("/conversations/{conv_id}/send-file")
    async def conversations_send_file(conv_id: int, file: UploadFile = File(...), text: str = Form("")):
        """The owner sends one image or file from the inbox (+ button, 2026-11-24), with an optional caption.
        See `owner_send_file`: the chat is taken over from its bot as when the owner types."""
        data = await file.read(MAX_SENT_FILE + 1)
        r = await owner_send_file(conv_id, file.filename or "", data, text)
        if r.get("ok"):
            return r
        code = r.get("code")
        return JSONResponse(r, status_code=404 if code == "not_found" else 413 if code == "too_big" else 400)

    @router.post("/conversations/{conv_id}/rename")
    async def conversations_rename(conv_id: int, name: str = Form(...)):
        """Rename a chat (owner, 2026-11-27). See `rename_conversation`."""
        r = await rename_conversation(conv_id, name)
        if r.get("ok"):
            return r
        return JSONResponse(r, status_code=404 if r.get("code") == "not_found" else 400)

    @router.post("/conversations/{conv_id}/block")
    async def conversations_block(conv_id: int):
        """Block on the platform where it allows it (Messenger, a Zalo personal chat), else in Javis only. Either way
        the bot stays quiet here, the chat leaves the inbox and new messages from it stay out of sight."""
        import conversation_actions as ca
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        r = await ca.block(c)
        if not r.get("ok"):
            return JSONResponse(r, status_code=400)
        # Remember who answered before, so Unblock gives the chat back as it was.
        conversations._set_meta_key(conv_id, "blocked_prev_mode", str(c.get("mode") or "ai"))
        conversations.dat_che_do(conv_id, "human")
        conversations._set_meta_key(conv_id, "blocked", True)
        conversations.set_hidden(conv_id, True)
        return {"ok": True, "remote": bool(r.get("remote")), "conversation": conversations.chi_tiet(conv_id)}

    @router.post("/conversations/{conv_id}/unblock")
    async def conversations_unblock(conv_id: int):
        import conversation_actions as ca
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        r = await ca.unblock(c)
        if not r.get("ok"):
            return JSONResponse(r, status_code=400)
        meta = c.get("metadata") or {}
        prev = str(meta.get("blocked_prev_mode") or "")
        if prev and prev != "human":
            conversations.dat_che_do(conv_id, prev)
        conversations._set_meta_key(conv_id, "blocked", None)
        conversations._set_meta_key(conv_id, "blocked_prev_mode", None)
        conversations.set_hidden(conv_id, False)
        return {"ok": True, "remote": bool(r.get("remote")), "conversation": conversations.chi_tiet(conv_id)}

    @router.post("/conversations/{conv_id}/leave")
    async def conversations_leave(conv_id: int):
        """Leave the group on its platform (a Zalo group), then remove the chat from Javis for good (owner, 2026-11-21:
        "rời khỏi một nhóm thì tự động xoá luôn đoạn chat đấy trên database của Javis"; before that it stayed, marked
        and hidden). When the platform refuses, nothing is deleted here either."""
        import conversation_actions as ca
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        r = await ca.leave(c)
        if not r.get("ok"):
            return JSONResponse(r, status_code=400)
        conversations.delete_conversation(conv_id, quiet_s=LEAVE_QUIET_S)
        return {"ok": True, "deleted": True}

    @router.post("/conversations/{conv_id}/delete")
    async def conversations_delete(conv_id: int):
        """Delete on the platform where it allows it (a comment, a Zalo conversation), then from the inbox. When the
        platform refuses, nothing is deleted here either."""
        import conversation_actions as ca
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        r = await ca.delete_remote(c)
        if not r.get("ok"):
            return JSONResponse(r, status_code=400)
        conversations.delete_conversation(conv_id)
        return {"ok": True, "remote": bool(r.get("remote"))}

    @router.post("/conversations/{conv_id}/ai-reply")
    async def conversations_ai_reply(conv_id: int, mode: str = Form("send"), instruction: str = Form(""),
                                     stream: str = Form(""), private_to: str = Form("")):
        """See `_ai_reply`. `stream=1` (the inbox, 2026-11-18): a `text/event-stream` of `{"type": "stage", "stage":
        code}` lines while the A.I. works, then one `{"type": "done", "status": <http status>, "body": <the JSON
        answer>}`. A draft takes many seconds; without the stages the owner stared at a still button and wondered
        whether it had broken. The work is never cancelled when the page leaves: the draft is still saved."""
        if str(stream).strip() not in ("1", "true"):
            status, body = await _ai_reply(conv_id, mode, instruction, None, private_to)
            return body if status == 200 else JSONResponse(body, status_code=status)
        queue: asyncio.Queue = asyncio.Queue()

        async def progress(code):
            await queue.put({"type": "stage", "stage": str(code or "")})

        async def run():
            try:
                status, body = await _ai_reply(conv_id, mode, instruction, progress, private_to)
            except Exception as e:      # noqa: BLE001 - the error must reach the page, not hang it
                status, body = 500, {"ok": False, "code": "engine", "error": f"{type(e).__name__}: {str(e)[:200]}"}
            await queue.put({"type": "done", "status": status, "body": body})
            await queue.put(None)

        job = asyncio.create_task(run())
        _AI_REPLY_JOBS.add(job)
        job.add_done_callback(_AI_REPLY_JOBS.discard)

        async def events():
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    async def _ai_reply(conv_id: int, mode: str, instruction: str, progress, private_to: str = "") -> tuple:
        """Chủ nhờ BOT trả lời ngay từ Hộp thư (0.65.5). `mode=send`: bot trả lời tin khách cuối và câu đó được gửi luôn; cuộc chat
        vẫn ở chế độ Tự động. `mode=draft`: bot chỉ soạn, trả chữ về để đổ vào ô nhập, không gửi và không để lại dấu vết.

        Chỉ đúng chế độ mới chạy, và trả `code` để giao diện nói được lý do: `human` (đang tiếp quản), `bot_off` (bot đang tắt),
        `no_bot`, `already_answered` (tin cuối không phải của khách), `busy`, `no_message`, `send_failed`, `engine`.

        `instruction` (Chatbot v5, "A.I. reply"): what the owner typed as an order for the reply. It always means a draft:
        the owner reviews the result before anything is sent.

        `private_to` (2026-11-30, owner: the "Message privately" composer of a comment thread had lost its A.I. button):
        the external id of the comment a private message answers. The A.I. writes that private message (to the
        commenter's Messenger or Instagram inbox, not a public answer under the comment) as a suggestion only: the text
        comes back for the composer and is NOT kept as the thread's draft, whose Send would post it publicly."""
        priv = str(private_to or "").strip()
        if str(instruction or "").strip() or priv:
            mode = "draft"
        if mode not in ("send", "draft"):
            return 400, {"ok": False, "code": "bad_mode", "error": localefmt.chu("mode phải là send hoặc draft",
                                                                                         "mode must be send or draft")}
        if _DEPS.manual_answer is None:
            return 503, {"ok": False, "code": "unavailable", "error": localefmt.chu("Chưa nối bot vào Hộp thư",
                                                                                            "Bots are not wired to the Inbox yet")}
        c = conversations.chi_tiet(conv_id)
        if not c:
            return 404, {"ok": False, "error": localefmt.chu("không có hội thoại nào id đó", "no conversation with that id")}
        bot_id = str(c.get("bot_id") or "")
        if not bot_id:
            return 400, {"ok": False, "code": "no_bot", "error": localefmt.chu("Cuộc chat này không có bot trực",
                                                                                           "No bot is on duty in this chat")}
        if priv:
            msgs = _private_draft_context(c, priv)
            if not msgs:
                return 400, {"ok": False, "code": "no_comment", "error": localefmt.chu(
                    "Không tìm thấy bình luận để nhắn riêng", "The comment to message privately was not found")}
        else:
            msgs = conversations.tin_nhan(conv_id, limit=30)
        send = mode == "send"
        if send:
            # Tin cuối phải là của khách: bot đã đáp (hay bạn đã đáp) rồi thì "trả lời giúp" là nói lần hai.
            if not msgs or msgs[-1].get("sender_type") != "customer":
                return 409, {"ok": False, "code": "already_answered", "error": localefmt.chu("Tin cuối không phải của khách",
                                                                                                         "The last message is not from the customer")}
            if str(c.get("mode") or "ai") != "ai":
                return 409, {"ok": False, "code": "human", "error": localefmt.chu("Bạn đang tiếp quản cuộc chat này",
                                                                                              "You have taken over this chat")}
            if not (_DEPS.bot_status(bot_id) or {}).get("running"):
                return 409, {"ok": False, "code": "bot_off", "error": localefmt.chu("Bot đang tắt", "The bot is off")}
        lenh = str(instruction or "").strip()
        # `progress` only when the page streams: a caller (or a stand-in) without it keeps the old call.
        kw = {"progress": progress} if progress else {}
        if priv:
            kw["private"] = True
        r = await (_DEPS.manual_answer(c, msgs, not send, lenh, **kw) if lenh else _DEPS.manual_answer(c, msgs, not send, **kw))
        if not r.get("ok"):
            status = 409 if r.get("code") == "busy" else 400 if r.get("code") in ("no_bot", "no_message") else 502
            return status, {"ok": False, "code": r.get("code") or "engine", "error": r.get("error") or localefmt.chu("Bot không soạn được", "The bot could not draft a reply")}
        if r.get("silent"):
            return 200, {"ok": True, "silent": True, "text": ""}
        if priv:
            return 200, {"ok": True, "silent": False, "text": r["text"], "private": True}
        if not send:
            # Kept as the chat's waiting draft (Chatbot v5), so it survives a reload and is sent or dropped through
            # /draft like a draft the bot wrote in "drafts" mode.
            conversations.save_draft(conv_id, r["text"], conversations.last_customer_message_id(conv_id), lenh)
            return 200, {"ok": True, "silent": False, "text": r["text"], "draft": True,
                    "conversation": _detail_with_state(conv_id)}
        if progress:
            await progress("send")
        ok, loi = await _gui_tin(c, r["text"], tieng_vong=True, reply_to=msgs[-1])
        if not ok:
            # Không gửi được thì trả chữ đã soạn để chủ dán vào ô nhập gửi tay, khỏi mất công soạn lại.
            return 400, {"ok": False, "code": "send_failed", "error": loi or localefmt.chu("không gửi được", "could not send"), "text": r["text"]}
        done = _DEPS.manual_done(c, msgs, r["text"], r["meta"]) if _DEPS.manual_done else {}
        return 200, {"ok": True, "silent": False, "text": r["text"], "taught": bool((done or {}).get("taught")),
                "conversation": conversations.chi_tiet(conv_id)}

    def _private_draft_context(c: dict, comment_id: str) -> list:
        """What the A.I. reads to suggest a private message for one comment: the thread up to that comment, so its
        words are the message being answered (`manual_answer(private=True)` says it is a private message). [] when
        the chat is not a Facebook or Instagram comment thread or the comment is not in it."""
        chat = str(c.get("external_chat_id") or "")
        if c.get("channel") != "messenger" or not chat.startswith(("cmt:", "igc:")):
            return []
        msgs = conversations.tin_nhan(int(c["id"]), limit=200)
        target, _all_used = _private_target(msgs, comment_id)
        if not target:
            return []
        return msgs[:msgs.index(target) + 1][-30:]

    def _detail_with_state(conv_id: int) -> Optional[dict]:
        """`chi_tiet` plus the "who is handling it" fields (Chatbot v5)."""
        d = conversations.chi_tiet(conv_id)
        if d:
            _attach_state([d], _StateCtx(_hesitant()))
        return d

    @router.post("/conversations/{conv_id}/mode")
    async def conversations_mode(conv_id: int, mode: str = Form(...)):
        """ai | human | waiting | closed | draft. `human` = người thật tiếp quản, bot im ở cuộc chat đó. `draft` (Chatbot v5)
        = the bot writes its reply and waits for the owner. A draft still waiting stays when the mode changes (the owner
        may still send it, and Undo puts the old mode back with its draft); /reply and /draft clear it."""
        ok, err = conversations.dat_che_do(conv_id, mode)
        if not ok:
            # Chế độ hợp lệ mà vẫn hỏng thì chỉ có thể là không có hội thoại đó. Không dò chữ
            # của câu lỗi: câu đó theo ngôn ngữ giao diện.
            hop_le = str(mode or "").strip().lower() in conversations.CHE_DO
            return JSONResponse({"ok": False, "error": err},
                                status_code=404 if hop_le else 400)
        return {"ok": True, "conversation": _detail_with_state(conv_id)}

    @router.post("/conversations/{conv_id}/ai")
    async def conversations_ai(conv_id: int, on: str = Form("1")):
        """Let the bot on duty answer in this chat (on=1) or switch it off here (on=0), Chatbot v5. The bot's audience
        stays as it is: see `chatbot_store.allow_patch`. Allowing also settles the approval queue entry."""
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        bot_id = str(c.get("bot_id") or "")
        bot = chatbot_store.get_bot(bot_id) if bot_id else None
        if not bot:
            return JSONResponse({"ok": False, "code": "no_bot", "error": localefmt.chu(
                "Cuộc chat này chưa có bot nào trực", "No bot is on duty in this chat")}, status_code=400)
        bat = str(on).strip().lower() not in ("0", "false", "")
        chat_id = str(c.get("external_chat_id") or "")
        ctype = str(c.get("chat_type") or "private")
        patch = chatbot_store.allow_patch(bot, ctype, chat_id, bat)
        ok, err = chatbot_store.update_bot(bot_id, patch)
        if not ok:
            return JSONResponse({"ok": False, "error": err}, status_code=400)
        # The bot's lists only keep ids that look like a real platform chat id; one they drop would leave the switch
        # where it was while the screen says "done". Say it instead.
        if chatbot_store.chat_allowed(chatbot_store.get_bot(bot_id), ctype, chat_id, inbox_state.raw_account(c)) != bat:
            return JSONResponse({"ok": False, "code": "chat_id", "error": localefmt.chu(
                "Không đổi được A.I. riêng cho cuộc chat này (mã cuộc chat không hợp lệ). Đổi ở cài đặt bot.",
                "Could not change the A.I. for this chat alone (its chat id is not valid). Change it in the bot settings.")},
                status_code=400)
        if _DEPS.drop_pending:
            try:
                _DEPS.drop_pending(bot_id, chat_id)
            except Exception:      # noqa: BLE001
                pass
        return {"ok": True, "conversation": _detail_with_state(conv_id)}

    @router.post("/conversations/{conv_id}/reply-when")
    async def conversations_reply_when(conv_id: int, value: str = Form("")):
        """When the A.I. speaks in THIS group (2026-12-08, inbox Info panel): `mention`, `auto` or `always` for this
        group alone; empty hands it back to the bot's own setting, which every other group keeps following. Only a
        group with a bot on duty."""
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        bot_id = str(c.get("bot_id") or "")
        if not bot_id or not chatbot_store.get_bot(bot_id):
            return JSONResponse({"ok": False, "code": "no_bot", "error": localefmt.chu(
                "Cuộc chat này chưa có bot nào trực", "No bot is on duty in this chat")}, status_code=400)
        if str(c.get("chat_type") or "") != "group":
            return JSONResponse({"ok": False, "code": "not_group", "error": localefmt.chu(
                "Chỉ nhóm mới có cài đặt này", "Only a group has this setting")}, status_code=400)
        v = str(value or "").strip().lower()
        if v and v not in conversations.CHAT_REPLY_WHEN_VALUES:
            return JSONResponse({"ok": False, "error": localefmt.chu(
                "Lựa chọn không hợp lệ", "Not a valid choice")}, status_code=400)
        conversations.set_chat_reply_when(conv_id, v, bot_id)
        return {"ok": True, "conversation": _detail_with_state(conv_id)}

    @router.post("/conversations/{conv_id}/note")
    async def conversations_note(conv_id: int, note: str = Form("")):
        """The owner's note about the customer of this chat (Chatbot v5 Info panel; only the owner sees it)."""
        if not conversations.set_note(conv_id, note):
            return _404()
        return {"ok": True, "conversation": _detail_with_state(conv_id)}

    @router.post("/conversations/{conv_id}/contact")
    async def conversations_contact(conv_id: int, field: str = Form(...), value: str = Form("")):
        """The owner edits the customer's phone (`field=phone`) or email (`field=email`) from the Info panel; an empty
        value clears it. A value that is not a phone or an email is refused (400) and nothing changes."""
        r = conversations.set_contact(conv_id, field, value)
        if not r.get("ok"):
            return _404() if r.get("code") == "not_found" else JSONResponse(r, status_code=400)
        return {"ok": True, "phone": r["phone"], "email": r["email"], "conversation": _detail_with_state(conv_id)}

    @router.post("/conversations/{conv_id}/draft")
    async def conversations_draft(conv_id: int, action: str = Form(...), text: str = Form(""), learn: str = Form("")):
        """The A.I.'s waiting draft (Chatbot v5): `action=send` sends `text` (the owner may have edited it) as the bot's
        reply and records it in the inbox as the bot's words; `action=discard` drops it. Both clear the stored draft.

        `learn=1` (the ticked "Bot học câu này", 2026-11-19): when the draft carried the owner's order or the owner
        rewrote it, the sent reply joins the Agent's knowledge; the answer says `learned`."""
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        if action == "discard":
            conversations.clear_draft(conv_id)
            return {"ok": True, "conversation": _detail_with_state(conv_id)}
        if action != "send":
            return JSONResponse({"ok": False, "error": localefmt.chu("action phải là send hoặc discard",
                                                                     "action must be send or discard")}, status_code=400)
        txt = str(text or "").strip()
        if not txt:
            return JSONResponse({"ok": False, "error": localefmt.chu("tin rỗng", "empty message")}, status_code=400)
        if len(txt) > conversations.MAX_CHU:
            return JSONResponse({"ok": False, "error": localefmt.chu(f"tin dài quá {conversations.MAX_CHU} ký tự",
                                                                   f"message longer than {conversations.MAX_CHU} characters")}, status_code=400)
        msgs = conversations.tin_nhan(conv_id, limit=30)
        last = next((m for m in reversed(msgs) if m.get("sender_type") == "customer"), None)
        ok, loi = await _gui_tin(c, txt, tieng_vong=True, reply_to=last)
        if not ok:
            return JSONResponse({"ok": False, "code": "send_failed", "error": loi or localefmt.chu("không gửi được", "could not send")},
                                status_code=400)
        recorded = False
        if c.get("bot_id") and _DEPS.manual_done and _DEPS.manual_meta:
            try:
                _DEPS.manual_done(c, msgs, txt, _DEPS.manual_meta(c, last or {}))
                recorded = True
            except Exception:      # noqa: BLE001 - the message went out; a failed record must not report a failed send
                recorded = False
        if not recorded:
            conversations.ghi_su_kien({
                "channel": str(c.get("channel") or ""), "account_id": _tk_goc(c), "account_name": c.get("account_name") or "",
                "bot_id": c.get("bot_id") or "", "external_chat_id": c.get("external_chat_id"), "chat_type": c.get("chat_type"),
                "chat_title": c.get("title") if c.get("chat_type") == "group" else "",
                "sender_type": "ai", "sender_name": "Bot", "message_type": "text", "text": txt,
                "metadata": {"tu_javis": True, "draft": True},
            })
        learned = False
        if str(learn).strip().lower() in ("1", "true", "on") and c.get("bot_id") and _DEPS.learn_owner:
            dr = conversations.draft_of(c) or {}
            try:
                res = await asyncio.to_thread(_DEPS.learn_owner, c, msgs, txt, str(dr.get("instruction") or ""),
                                              str(dr.get("text") or ""))
                learned = bool((res or {}).get("learned"))
            except Exception:      # noqa: BLE001 - the message went out; learning is extra
                learned = False
        conversations.clear_draft(conv_id)
        return {"ok": True, "learned": learned, "conversation": _detail_with_state(conv_id)}

    def _goc_media(c: dict) -> list:
        """Các thư mục được phép phát media của hội thoại này: inbox/ và attachments/ trong brain của bot trực nó, và
        brain gắn với tài khoản kênh."""
        if not _DEPS or not _DEPS.brain_root:
            return []
        brains = []
        bot = chatbot_store.get_bot(str(c.get("bot_id") or "")) if c.get("bot_id") else None
        if bot and bot.get("brain"):
            brains.append(str(bot["brain"]))
        for key in (str(c.get("channel_account_id") or ""), _tk_goc(c)):
            try:
                a = channel_accounts.get_account(key) if key else None
            except Exception:      # noqa: BLE001 - a broken account record must not break the inbox
                a = None
            if a and a.get("brain"):
                brains.append(str(a["brain"]))
        goc = []
        for b in dict.fromkeys(brains):
            try:
                root = Path(_DEPS.brain_root(b)).resolve()
            except Exception:      # noqa: BLE001
                continue
            goc += [root / d for d in _THU_MUC_MEDIA]
        try:
            goc.append(_sent_dir(int(c.get("id") or 0)).resolve())
        except Exception:      # noqa: BLE001
            pass
        return goc

    @router.get("/conversations/{conv_id}/media")
    async def conversations_media(conv_id: int, p: str = Query(...), dl: int = Query(0)):
        """Ảnh hay file KHÁCH gửi mà kênh đã tải về máy (0.171.0): Hộp thư hiện ảnh ngay trong cuộc chat, file thì tải về.

        Đường dẫn nằm sẵn trong tin ("[... đã tải về: <path>]"). Chỉ phát file nằm thật trong inbox/ hoặc attachments/ của brain
        của chính hội thoại này (resolve trước khi so, nên `..` hay symlink không leo ra được). Cần đăng nhập như mọi route khác."""
        c = conversations.chi_tiet(conv_id)
        if not c:
            return _404()
        try:
            f = Path(str(p or "")).expanduser().resolve()
        except (OSError, ValueError):
            return _404(localefmt.chu("không có file đó", "no such file"))
        if not f.is_file() or not any(g == f.parent or g in f.parents for g in _goc_media(c)):
            return _404(localefmt.chu("không có file đó", "no such file"))
        if dl or f.suffix.lower() not in _DUOI_XEM_THANG:
            return FileResponse(str(f), filename=f.name)
        resp = FileResponse(str(f), media_type=mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        resp.headers["Content-Disposition"] = "inline"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    app.include_router(router)
