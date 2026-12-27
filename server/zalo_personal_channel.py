"""Adapter kênh Zalo CÁ NHÂN cho Hộp thư hội thoại: đọc tin mới từ MCP `javis-zalo` rồi
đổ vào kho `conversations`.

Ở Việt Nam khách nhắn qua Zalo cá nhân nhiều hơn mọi kênh khác, và không phải ai bán hàng cũng
có Zalo OA. Nên tài khoản Zalo đã quét QR ở trang Ứng dụng phải là một KÊNH của Hộp thư, không
phải một tool mà chỉ khi chủ hỏi Javis mới đọc.

Cách làm: vòng lặp nền, mỗi `NHIP` giây gọi `zalo_get_messages` với cursor lần trước, chuẩn hoá
từng tin về sự kiện chung rồi `conversations.ghi_su_kien`. Cursor lưu ở `sync_state` của kho,
nên khởi động lại server không đọc trùng (và có trùng thì kho tự chặn theo id tin).

Ba quyết định đáng ghi lại:

  1. **Chỉ ghi khi chủ BẬT cho từng tài khoản** (trang Hộp thư, mục Kênh). Vòng lặp này giữ
     tiến trình MCP sống liên tục (mỗi lần gọi là một lần chạm phiên), tức tài khoản Zalo đăng
     nhập 24/7 qua API không chính thức. Đó là lựa chọn của chủ tài khoản, không phải của Javis.
  2. **Không gọi `zalo_mark_read`.** Cursor của kho là cursor của kho; bộ đệm của MCP để nguyên
     cho chủ hỏi Javis "có tin Zalo mới không" như trước. Tool này là tool ĐỌC, không đụng quyền.
  3. **Không đồng bộ lịch sử cũ.** Lần đầu bật chỉ lấy tin từ lúc bật trở đi (bộ đệm MCP vốn
     chỉ giữ tin từ khi tiến trình chạy), đúng luật của kho: lưu từ lúc kênh được nối.

Gọi MCP đi THẲNG qua `mcp_client.pool` (không qua hub `_guard`): hub bọc quyền và audit cho
model gọi; ở đây là vòng lặp hệ thống, tool đọc, và mỗi 20 giây một dòng audit chỉ là rác.

Bot tự trả lời (0.64.80): tài khoản này gắn được Bot chuyên trách như Telegram hay Zalo Bot.
Chủ quyết định 29/09/2026: bot TỰ TRẢ LỜI và TỰ QUYẾT có nên trả lời không, không cần công tắc
từng người, vì nick này chủ tự quản lý và đã có Hộp thư để giám sát. Đây là chỗ đảo lại quyết
định bỏ tự trả lời Zalo hồi 21/07 (bản khi đó dựa trên listener luật, nay là bot chuyên trách
có Agent, mức quyền, giới hạn tần suất và Hộp thư). Xem "Bot trả lời" ở cuối file: chỉ trả lời
tin dạng chữ, bỏ tin cũ, im khi chủ đang tự nhắn. Từ 0.64.82 bot còn trả lời trong nhóm đã cho
phép (tag/reply, hoặc chế độ Tự đánh giá), xem `channels.zalo_personal.Transport`.

Chờ khách nhắn xong (0.128.0): tin khách ở chat RIÊNG không giao ngay mà gom theo cuộc chat, đợi
khách im `CHO_KHACH_IM` giây rồi mới giao MỘT lượt gộp, xem "Chờ khách nhắn xong" ở cuối file.

Tin file giữ link tải trong `metadata.attachment`; bot chỉ tải về SAU các rào quyền, xem
`channels.zalo_personal.Transport.xu_ly`. Tiếng và sticker vẫn không tải.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional

import config as cfgmod
import localefmt
import conversations
import zalo_deletions
import zalo_e2ee
import zalo_push
import zalo_sent_ledger

CONNECTOR_ID = "zalo"
KENH = "zalo_personal"
NHIP = 20               # giây giữa hai lần đọc
NHIP_NHANH = 2          # giây giữa hai lần đọc khi tài khoản có chat riêng vừa có tin khách (xem `_nhip_cua`)
NONG_GIAY = 60          # tin khách chat riêng mới hơn chừng này giây thì tài khoản còn đọc theo NHIP_NHANH
NHIP_LOI = 90           # nghỉ dài hơn khi một tài khoản vừa lỗi (MCP chết, chưa đăng nhập)
LIMIT = 100             # tin mỗi lô đọc (MCP cho phép 1..100)
MAX_TRANG = 5           # số lô tối đa đọc liên tiếp trong MỘT lượt khi bộ đệm còn tin (hasMore)
TEN_TTL = 300           # giây giữ bảng tên thread (zalo_list_threads) trước khi hỏi lại
THU_LAI_TEN_GIAY = 15     # giây tối thiểu giữa hai lần làm mới CƯỠNG BỨC bảng (cuộc chat lạ), chống dồn dập
THU_TEN_LAI = 600       # giây nhớ "đã làm mới bảng vì cuộc chat này mà vẫn không thấy tên", khỏi hỏi lại mỗi nhịp
ALIAS_TTL = 900         # seconds between two reads of the account's friend aliases (a CLI run, see `_alias_turn`)
ALIAS_RETRY = 1800      # seconds before trying again after a failed read
ALIAS_FIRST = 60        # seconds after an account's first read before its first alias read (javis-zalo is starting)
MISSING_NAME_INTERVAL = 60
MISSING_NAME_RETRY = 900
MISSING_NAME_BATCH = 5
ALIAS_PAGE = 100        # aliases per page (`friend alias-list -c`)
ALIAS_MAX_PAGES = 20
MAX_TEN = 2000

_task: Optional[asyncio.Task] = None
_stop = False
# conn_id -> {"lan_cuoi": ts, "loi": str, "so_tin": int, "ten": {threadId: {...}}, "ten_ts": ts,
#             "nghi_toi": ts}
_TT: Dict[str, dict] = {}


# ============================================================
# Cấu hình: chủ bật/tắt cho TỪNG tài khoản
# ============================================================
def _cau_hinh() -> dict:
    cfg = cfgmod.read_settings()
    ht = cfg.get("conversations") or {}
    zp = ht.get("zalo_personal") or {}
    return zp if isinstance(zp, dict) else {}


def dang_bat(conn_id: str) -> bool:
    return bool(_cau_hinh().get(str(conn_id)))


def bat(conn_id: str, on: bool) -> dict:
    """Bật/tắt ghi hội thoại cho một tài khoản Zalo. Trả về trạng thái sau khi đổi."""
    cid = str(conn_id or "").strip()
    if not cid:
        return {"ok": False, "error": localefmt.chu("thiếu id kết nối", "missing connection id")}
    if not any(c["id"] == cid for c in _ket_noi()):
        return {"ok": False, "error": localefmt.chu("không có kết nối Zalo nào id đó (hoặc đang tắt ở trang Ứng dụng)",
                                                    "no Zalo connection has that id (or it is turned off on the Apps page)")}
    cfg = cfgmod.read_settings()
    ht = cfg.setdefault("conversations", {})
    if not isinstance(ht, dict):
        ht = cfg["conversations"] = {}
    zp = ht.setdefault("zalo_personal", {})
    if not isinstance(zp, dict):
        zp = ht["zalo_personal"] = {}
    zp[cid] = bool(on)
    cfgmod.write_settings(cfg)
    name_task = _TT.get(cid, {}).get("missing_name_task")
    if name_task is not None and not name_task.done():
        name_task.get_loop().call_soon_threadsafe(name_task.cancel)
    if on:
        # Bật là bắt đầu từ BÂY GIỜ: bỏ cursor cũ để không kéo lại bộ đệm cũ của một lần bật trước.
        # A label sync that is still running stays known: two at once would send the same edits twice.
        _TT[cid] = {k: v for k, v in _TT.get(cid, {}).items() if k == "label_task"}
        start()
    wake()
    return {"ok": True, "id": cid, "theo_doi": bool(on)}


# ============================================================
# Kết nối Zalo đang có
# ============================================================
def _ket_noi() -> List[dict]:
    """Kết nối Zalo đang BẬT ở trang Ứng dụng, bản đầy đủ (có env HOME) cho dial spec."""
    try:
        import mcp_store
        return [c for c in mcp_store.resolved(enabled_only=True)
                if c.get("connector_id") == CONNECTOR_ID]
    except Exception as e:
        print(f"[zalo-personal] đọc kết nối lỗi: {type(e).__name__}: {e}", file=sys.stderr)
        return []


def ket_noi_theo_id(conn_id: str) -> Optional[dict]:
    """Bản đầy đủ (có env) của một kết nối Zalo đang bật, để gọi MCP. None nếu không có."""
    for c in _ket_noi():
        if c.get("id") == str(conn_id or ""):
            return c
    return None


def tai_khoan() -> List[dict]:
    """Cho trang Hộp thư: mỗi tài khoản Zalo kèm cờ theo dõi và trạng thái vòng đọc."""
    cfg = _cau_hinh()
    out = []
    for c in _ket_noi():
        tt = _TT.get(c["id"]) or {}
        out.append({
            "id": c["id"], "label": c.get("label") or "Zalo", "channel": KENH,
            "theo_doi": bool(cfg.get(c["id"])),
            "lan_cuoi": tt.get("lan_cuoi") or 0, "loi": tt.get("loi") or "",
            "so_tin": int(tt.get("so_tin") or 0),
            # True: javis-zalo tells Javis when a message arrives, so "last read" is not a heartbeat any more.
            "push": push_active(c["id"]),
        })
    return out


# ============================================================
# Gọi MCP
# ============================================================
async def _goi(conn: dict, tool: str, args: dict) -> Any:
    import mcp_client
    spec = mcp_client._conn_spec(conn)
    raw = await mcp_client.pool.call_tool(spec, tool, args or {})
    if isinstance(raw, str) and raw.startswith("ERROR:"):
        # javis-zalo prints why it exited LAST, after a long "[mcp] Config loaded: {...}" line. Cutting the first
        # 300 characters kept the config line and threw the reason away, so the bot card read "...(non-fatal): No"
        # instead of "Not logged in" (2026-11-29). Drop the config line and keep the tail when it is long.
        msg = _DONG_CAU_HINH.sub("", raw[6:].strip()).strip()
        raise RuntimeError(msg if len(msg) <= 1200 else msg[:300] + " ... " + msg[-900:])
    return _json_cua(raw)


# ============================================================
# Chat labels (tags the owner set in the Zalo app), 0.281.0
# ============================================================
# Read with javis-zalo 1.6.0's `zalo_get_labels`. One call returns every label with its chats, so the whole map is
# kept per connection for `LABEL_TTL_S` and each incoming message only looks it up. A connection whose MCP has no such
# tool (older javis-zalo) or that fails is asked again only after `LABEL_RETRY_S`: a bot must never wait on Zalo for
# every message just to learn there are no labels.
LABEL_TTL_S = 60
LABEL_RETRY_S = 600
_LABELS: Dict[str, dict] = {}       # conn_id -> {"at", "names": [...], "by_thread": {thread_id: [names]}, "ok"}


def _label_map(data: Any) -> dict:
    """`zalo_get_labels` result -> {"names": [label names in the owner's order], "by_thread": {thread_id: [names]}}."""
    names, by_thread = [], {}
    labels = data.get("labels") if isinstance(data, dict) else None
    for lb in labels if isinstance(labels, list) else []:
        if not isinstance(lb, dict):
            continue
        name = " ".join(str(lb.get("name") or "").split())[:60]
        if not name:
            continue
        if name not in names:
            names.append(name)
        for t in lb.get("threads") or []:
            tid = str((t or {}).get("threadId") or "").strip() if isinstance(t, dict) else ""
            if tid:
                ds = by_thread.setdefault(tid, [])
                if name not in ds:
                    ds.append(name)
    return {"names": names, "by_thread": by_thread}


async def _labels_of_conn(conn_id: str) -> dict:
    """The cached label map of one connection; `{"names": [], "by_thread": {}}` when unknown. Never raises."""
    now = time.time()
    c = _LABELS.get(conn_id)
    if c and now - c["at"] < (LABEL_TTL_S if c.get("ok") else LABEL_RETRY_S):
        return c
    conn = ket_noi_theo_id(conn_id)
    if not conn:
        return {"names": [], "by_thread": {}}
    try:
        data = await asyncio.wait_for(_goi(conn, "zalo_get_labels", {}), timeout=8)
        m = _label_map(data)
        if not isinstance(data, dict) or "labels" not in data:
            raise RuntimeError("no labels in the reply")
        c = dict(m, at=now, ok=True)
    except Exception as e:      # noqa: BLE001 - labels are a hint for the bot; without them it runs as before
        print(f"[zalo-personal {conn_id}] đọc tag Zalo lỗi: {type(e).__name__}: {str(e)[:160]}", file=sys.stderr)
        c = dict(c or {"names": [], "by_thread": {}}, at=now, ok=False)
    _LABELS[conn_id] = c
    return c


async def labels_of_chat(conn_id: str, thread_id: str) -> List[str]:
    """Names of the Zalo labels on one chat of a connection (e.g. ["Gia đình"]); [] when none or unknown."""
    m = await _labels_of_conn(str(conn_id or ""))
    return list((m.get("by_thread") or {}).get(str(thread_id or ""), []))


async def label_names(conn_id: str) -> List[str]:
    """Every label name of a connection, for the bot form's picker; [] when unknown."""
    return list((await _labels_of_conn(str(conn_id or ""))).get("names") or [])


# ============================================================
# Labels <-> inbox tags, both ways (owner, 2026-12-27): the merge is in zalo_label_sync.py, this is when it runs
# ============================================================
LABEL_SYNC_FIRST = 20        # seconds after an account's first pass (javis-zalo is starting)
LABEL_SYNC_SOON = 1.5        # after a tag edit in Javis: a few edits in a row go to Zalo together
LABEL_SYNC_OPEN = 60         # while the inbox is open on some screen
LABEL_SYNC_QUIET = 300       # while nobody looks
LABEL_SYNC_RETRY_MAX = 900
LABEL_NOTICE_AFTER = 3       # failed syncs in a row before the owner hears of edits Zalo does not take
LABEL_NOTICE_GAP = 24 * 3600
_INBOX_OPEN_S = 90           # the open page reloads its list at least this often
_inbox_seen = 0.0


def _label_accounts() -> List[str]:
    """Accounts the read loop follows (inbox on, or a bot on duty)."""
    return list({k for k, v in _cau_hinh().items() if v} | set(_BOTS))


def sync_labels_soon(wait: float = LABEL_SYNC_SOON) -> None:
    """The owner edited a tag: sync every followed account in a moment. Safe from any thread."""
    due = time.time() + wait
    for cid in _label_accounts():
        tt = _TT.get(cid)
        if tt is not None and "labels_due" in tt:
            tt["labels_due"] = min(due, float(tt["labels_due"]))
            tt["labels_asked"] = True
    wake()


def inbox_open() -> None:
    """The inbox list was read by a page: labels changed on the phone should show soon, not in five minutes."""
    global _inbox_seen
    now = time.time()
    was_open, _inbox_seen = now - _inbox_seen < _INBOX_OPEN_S, now
    if not was_open:
        sync_labels_soon(0)


def _keep_skip_labels(conn_id: str, renamed: Dict[str, str]) -> None:
    """Labels got other names (`{old: new}`): the bots of this account told to stay out of chats with them must keep
    staying out. The old name stays in a bot's list too while another label it covers still has it."""
    import channel_accounts
    import chatbot_store
    import zalo_label_sync
    key = chatbot_store._label_key
    new_of = {key(old): new for old, new in renamed.items()}
    for b in chatbot_store.bots_using_account(conn_id):
        others = []                      # label names not renamed now; None = an account whose labels nobody knows
        for account in chatbot_store.account_ids_of(b):
            known = zalo_label_sync.known_labels(account)
            if known is None and (channel_accounts.get_account(account) or {}).get("channel", KENH) != KENH:
                continue                 # a Messenger page, a Telegram bot: no Zalo labels there
            others += [None] if known is None else [key(n) for n in known if account != conn_id or n not in renamed.values()]
        names, out = list(b.get("skip_labels") or []), []
        for n in names:
            if key(n) not in new_of or key(n) in others or None in others:
                out.append(n)
            if key(n) in new_of:
                out.append(new_of[key(n)])
        out = list({key(n): n for n in out}.values())
        if out != names:
            chatbot_store.update_bot(b["id"], {"skip_labels": out})


async def _label_turn(conn: dict, tt: dict) -> None:
    """One label sync of one account, and when the next one is due. Never raises."""
    import mcp_store
    import zalo_label_sync
    cid = str(conn.get("id") or "")
    tt["labels_asked"] = False

    def prepare() -> str:
        ids = [c["id"] for c in mcp_store.list_connections()]
        if cid in ids:
            zalo_label_sync.forget_accounts(ids)
        return _registry_self(cid)[0]

    def remember(now_have: list) -> None:
        _LABELS[cid] = dict(_label_map({"labels": now_have}), at=time.time(), ok=True)

    def on_rename(renamed: Dict[str, str], now_have: list) -> None:
        _keep_skip_labels(cid, renamed)
        remember(now_have)               # with the old names still cached, the bot would answer until they run out
    try:
        uid = await asyncio.to_thread(prepare)
        labels = await zalo_label_sync.sync(cid, lambda tool, args: _goi(conn, tool, args), uid=uid,
                                            on_rename=on_rename)
        if labels is not None:
            remember(labels)
        tt["labels_failed"] = 0
        wait = LABEL_SYNC_OPEN if time.time() - _inbox_seen < _INBOX_OPEN_S else LABEL_SYNC_QUIET
    except asyncio.CancelledError:
        raise
    except Exception as e:      # noqa: BLE001
        tt["labels_failed"] = n = int(tt.get("labels_failed") or 0) + 1
        print(f"[zalo-personal {conn.get('label')}] label sync: {type(e).__name__}: {str(e)[:400]}", file=sys.stderr)
        if n >= LABEL_NOTICE_AFTER and isinstance(e, zalo_label_sync.LabelSyncError):
            _notice_labels(conn)
        wait = min(LABEL_SYNC_RETRY_MAX, LABEL_SYNC_OPEN * 2 ** min(n - 1, 5))
    if not tt.get("labels_asked"):
        tt["labels_due"] = time.time() + wait


def _notice_labels(conn: dict) -> None:
    """Zalo keeps refusing tag edits made in Javis: say so on the bell, once a day at most."""
    key = f"zalo_label_bell:{conn.get('id')}"
    if NOTIFY_OWNER is None or time.time() - float(conversations.doc_trang_thai(key, "0") or 0) < LABEL_NOTICE_GAP:
        return
    conversations.ghi_trang_thai(key, str(time.time()))
    tk = conn.get("label") or "Zalo"
    t = asyncio.get_running_loop().create_task(NOTIFY_OWNER("", localefmt.chu(
        f"Zalo ({tk}) chưa nhận thay đổi nhãn làm trong Javis. Javis vẫn tự thử lại. Nếu mãi không được: thử đổi nhãn "
        "đó ngay trong app Zalo, hoặc bấm Kiểm tra ở trang Ứng dụng.",
        f"Zalo ({tk}) has not taken a label change made in Javis. Javis keeps trying. If it stays like this: change that "
        "label in the Zalo app, or click Check on the Apps page."), kind="system", label="Zalo", source="zalo"))
    _VIEC.add(t)
    t.add_done_callback(_VIEC.discard)


def _start_label_turn(conn: dict, tt: dict, now: float) -> None:
    """Run `_label_turn` beside the read loop when it is due. Only with full permission and with the label tools allowed:
    an account the owner set to read or draft only must not have its labels changed."""
    if str(conn.get("perm") or "full") != "full" or {"zalo_get_labels", "zalo_edit_labels"} & set(conn.get("deny_tools") or []):
        tt.pop("labels_due", None)
        return
    if "labels_due" not in tt:
        tt["labels_due"] = now + LABEL_SYNC_FIRST
        return
    task = tt.get("label_task")
    if (task is not None and not task.done()) or now < float(tt["labels_due"]):
        return
    task = tt["label_task"] = asyncio.create_task(_label_turn(conn, tt))
    task.add_done_callback(lambda _t: wake())


def _label_wait(tt: dict, now: float) -> List[float]:
    """Seconds until the account's next label sync, as a list of none or one. None while one runs: its end wakes the
    loop."""
    task = tt.get("label_task")
    if "labels_due" not in tt or (task is not None and not task.done()):
        return []
    return [max(0.05, float(tt["labels_due"]) - now)]


def _json_cua(raw: Any) -> Any:
    """Kết quả MCP về dạng chữ; bóc JSON nếu có, không thì trả nguyên."""
    if isinstance(raw, (dict, list)):
        return raw
    s = str(raw or "").strip()
    if not s:
        return {}
    try:
        return json.loads(s)
    except Exception:
        pass
    # Có server bọc JSON trong text kèm vài dòng chữ: lấy khối {...} hoặc [...] đầu tiên.
    for mo, dong in (("{", "}"), ("[", "]")):
        a, b = s.find(mo), s.rfind(dong)
        if 0 <= a < b:
            try:
                return json.loads(s[a:b + 1])
            except Exception:
                continue
    return {"text": s}


# ============================================================
# Chuẩn hoá một tin Zalo về sự kiện chung
# ============================================================
def _lay(d: dict, *khoa, mac_dinh=None):
    for k in khoa:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return mac_dinh


def _ts(v: Any) -> float:
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return time.time()
    if f <= 0:
        return time.time()
    return f / 1000.0 if f > 1e12 else f


def _la_nhom(msg: dict, ten: dict) -> bool:
    t = _lay(msg, "threadType", "thread_type", "type_thread", mac_dinh=None)
    if t is not None:
        s = str(t).strip().lower()
        if s in ("1", "group", "true"):
            return True
        if s in ("0", "dm", "user", "private", "false"):
            return False
    if isinstance(msg.get("isGroup"), bool):
        return msg["isGroup"]
    return str((ten or {}).get("type") or "").lower() == "group"


def _la_cua_minh(msg: dict) -> bool:
    for k in ("isSelf", "fromMe", "isOwn", "self", "is_self", "from_me"):
        v = msg.get(k)
        if isinstance(v, bool):
            return v
    return False


def _chua_ro_loai(msg: dict, ten: dict) -> bool:
    """Tin này không nói cuộc chat là nhóm hay chat riêng, và bảng cuộc chat cũng không biết.

    `zalo_get_messages` không có `threadType` (ví dụ của MCP chỉ có id, threadId, text, from, ts),
    nên loại cuộc chat chủ yếu đến từ bảng `zalo_list_threads`. Cuộc chat ngoài bảng mà cứ coi là
    chat riêng thì một nhóm mới sẽ bị bot trả lời từng tin như chat riêng.
    """
    if not isinstance(msg, dict):
        return False
    thread = str(_lay(msg, "threadId", "thread_id", "chatId", mac_dinh="") or "").strip()
    if not thread:
        return False
    if _lay(msg, "threadType", "thread_type", "type_thread", mac_dinh=None) is not None:
        return False
    if isinstance(msg.get("isGroup"), bool):
        return False
    return thread not in (ten or {})


def _loai_tin(msg: dict) -> str:
    event = zalo_deletions.kind(msg)
    if event:
        return event
    t = str(_lay(msg, "type", "msgType", "message_type", mac_dinh="text") or "text").lower()
    if t in conversations.LOAI_TIN:
        return t
    if "image" in t or "photo" in t or t == "chat.photo":
        return "image"
    if "voice" in t or "audio" in t:
        return "audio"
    if "video" in t:
        return "video"
    if "sticker" in t:
        return "sticker"
    if "file" in t or "doc" in t:
        return "file"
    if t in ("text", "chat", "webchat"):
        return "text"
    return "other"


# A link card (Zalo `chat.recommended`, what the Zalo app sends when someone types a link) is read as a text message:
# its title, the page's description and the link. Field report 20/11/2026: it was filed as "other", which the bot never
# answers, so a link posted in a group went unseen even when it tagged the bot, and the inbox kept only the page's
# description ("Try out Artifacts created by Claude users"), never the link itself.
#
# Where the parts are (javis-zalo `normalizeMessage`): `text` is the page's description (or the title, or the link,
# whichever comes first), `attachment.url` is the link and `attachment.description` is Zalo's `content.title`. An
# older MCP may hand over the raw `content` object instead, in `content` or in `text`. A card that carries no http(s)
# link (a shared contact uses the same message type) stays what it was.
LINK_CARD_TYPES = ("chat.recommended", "chat.link")
_HTTP_LINK = re.compile(r"https?://[^\s<>\"']+", re.I)


def _http_link(*values: Any) -> str:
    for v in values:
        m = _HTTP_LINK.search(str(v or ""))
        if m:
            return m.group(0).rstrip(".,;:!?)]}")
    return ""


def link_card(msg: dict) -> Optional[dict]:
    """`{"url", "title", "description"}` of a link card message, or None when `msg` is not one."""
    if not isinstance(msg, dict):
        return None
    att = msg.get("attachment") if isinstance(msg.get("attachment"), dict) else {}
    kind = str(_lay(msg, "type", "msgType", "message_type", mac_dinh="") or "").lower()
    if kind not in LINK_CARD_TYPES and str(att.get("type") or "").lower() not in LINK_CARD_TYPES:
        return None
    raw_text = msg.get("text")
    content = next((c for c in (msg.get("content"), raw_text) if isinstance(c, dict)), {})
    if "user" in str(content.get("action") or "").lower():
        return None         # a shared contact ("recommened.user"), not a page
    plain = raw_text if isinstance(raw_text, str) else ""
    url = _http_link(att.get("url"), content.get("href"), msg.get("url"), plain, content.get("title"))
    if not url:
        return None
    title = str(att.get("description") or content.get("title") or "").strip()
    description = str(content.get("description") or content.get("desc") or plain or "").strip()
    return {"url": url, "title": title, "description": description}


def link_card_text(card: dict) -> str:
    """The card as the text the inbox and the bot read: title, description, link, one per line, none repeated."""
    lines: List[str] = []
    for part in (card.get("title"), card.get("description"), card.get("url")):
        part = str(part or "").strip()
        if part and part.lower() not in "\n".join(lines).lower():
            lines.append(part)
    return "\n".join(lines)


# A shared location (Zalo `chat.location.new`) is read as a text message carrying its coordinates, the same line the
# Telegram, WhatsApp and Zalo OA channels write, plus `metadata.location`. Issue #2216: it was filed as "other", which
# the bot never answers, so a customer asked to pin their address got no reply. javis-zalo hands over only the text it
# flattened from Zalo's `content` (its title or description, else the short JSON) and `attachment` (href, title); an
# older MCP may pass the raw `content` with its `params` JSON. Coordinates are looked for in all of them.
# A number must end where the value ends ((?![\d.])): a scaled 10776900 is refused, not cut to 10. A bare pair needs
# 4+ decimals so a price in a place title ("Kho 12.500, 30.000d") is not read as coordinates; a map link may use fewer.
_LAT_KEY = re.compile(r'\blat(?:itude)?\\*"?\s*[:=]\s*\\*"?(-?\d{1,2}(?:\.\d+)?)(?![\d.])', re.I)
_LNG_KEY = re.compile(r'\b(?:lng|lon|long|longitude)\\*"?\s*[:=]\s*\\*"?(-?\d{1,3}(?:\.\d+)?)(?![\d.])', re.I)
_COORD_PAIR = re.compile(r"(?:(?:[?&](?:q|query|ll|daddr|center)=|@)(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)"
                         r"|(?:^|[\s(\[:])(-?\d{1,2}\.\d{4,})\s*,\s*(-?\d{1,3}\.\d{4,}))(?![\d.])")


def _coordinates(values: List[str]) -> Optional[tuple]:
    for v in values:
        lat, lng = _LAT_KEY.search(v), _LNG_KEY.search(v)
        pair = (lat.group(1), lng.group(1)) if lat and lng else None
        m = None if pair else _COORD_PAIR.search(v)
        pair = pair or ((m.group(1) or m.group(3), m.group(2) or m.group(4)) if m else None)
        if pair:
            la, ln = float(pair[0]), float(pair[1])
            if abs(la) <= 90 and abs(ln) <= 180 and (la, ln) != (0, 0):
                return la, ln
    return None


def location_of(msg: dict) -> Optional[dict]:
    """`{"lat", "lng", "address"}` of a shared-location message (lat/lng None when not found), else None."""
    if not isinstance(msg, dict):
        return None
    att = msg.get("attachment") if isinstance(msg.get("attachment"), dict) else {}
    kind = str(_lay(msg, "type", "msgType", "message_type", mac_dinh="") or "").lower()
    if "location" not in kind and "location" not in str(att.get("type") or "").lower():
        return None
    content = next((c for c in (msg.get("content"), msg.get("text")) if isinstance(c, dict)), {})
    params = content.get("params")
    plain = msg.get("text") if isinstance(msg.get("text"), str) else ""
    if not params:
        params = att.get("params")      # javis-zalo 1.17.0
    values = [json.dumps(params, ensure_ascii=False) if isinstance(params, dict) else str(params or ""),
              json.dumps({k: v for k, v in content.items() if k != "params"}, ensure_ascii=False),
              plain, str(att.get("url") or ""), str(att.get("description") or "")]
    coords = _coordinates([v for v in values if v])
    address = next((s for s in (str(x or "").strip() for x in (content.get("title"), content.get("description"),
                                                                 att.get("description"), plain))
                    if s and not s.startswith("[") and not _http_link(s) and not _coordinates([s])), "")
    return {"lat": coords[0] if coords else None, "lng": coords[1] if coords else None, "address": address}


def location_text(loc: dict) -> str:
    """The line the inbox and the bot read: `[location: <lat>, <lng> - <address>]`, whatever of it is known."""
    parts = [f"{loc['lat']}, {loc['lng']}" if loc.get("lat") is not None else "", str(loc.get("address") or "")]
    body = " - ".join(p for p in parts if p)
    return f"[location: {body}]" if body else "[location]"


def _link_anh(msg: dict) -> str:
    """Link of the photo in an image message (0.74.1), or "".

    The MCP normalizes a photo as `attachment: {type, url: content.href, description: content.title}` (javis-zalo,
    `normalizeMessage` in src/mcp/message-normalize.js; same shape as zalo-agent-cli 1.6.2). Before 0.74.1 this was dropped here, so the inbox and the customer bot only ever got
    the caption and the bot answered "I can only see the caption". A bare photo also carries the link as its `text`."""
    att = msg.get("attachment") if isinstance(msg.get("attachment"), dict) else {}
    for v in (att.get("url"), msg.get("mediaUrl"), msg.get("url"), msg.get("text")):
        v = str(v or "").strip()
        if v.startswith("https://"):
            return v
    return ""


def _su_kien_vao_nhom(msg: dict) -> Optional[dict]:
    """Someone joined the group (javis-zalo >= 1.1.0): `{time, added_by, added_by_me}` in seconds, else None.

    javis-zalo puts each join in the live feed as a message of type `group.join` sent BY the newcomer, with
    `event: {kind: "join", time (ms), addedBy, addedByMe}`. The type alone is enough; `event` adds detail."""
    ev = msg.get("event") if isinstance(msg.get("event"), dict) else {}
    if str(msg.get("type") or "").lower() != "group.join" and ev.get("kind") != "join":
        return None
    t = _ts(ev.get("time") or _lay(msg, "ts", "timestamp", "time", mac_dinh=0))
    return {"time": t, "added_by": str(ev.get("addedBy") or ""), "added_by_me": bool(ev.get("addedByMe"))}


def _su_kien_xin_vao(msg: dict) -> Optional[dict]:
    """Someone asked to join a group that requires approval (javis-zalo >= 1.2.0): `{time, total_pending}`, else None.

    javis-zalo puts each request in the live feed as a message of type `group.join_request` sent BY the applicant."""
    ev = msg.get("event") if isinstance(msg.get("event"), dict) else {}
    if str(msg.get("type") or "").lower() != "group.join_request" and ev.get("kind") != "join_request":
        return None
    return {"time": _ts(ev.get("time") or _lay(msg, "ts", "timestamp", "time", mac_dinh=0)),
            "total_pending": ev.get("totalPending")}


# Báo chủ khi có người xin vào nhóm (0.84.7). `main` gắn `_notify_owner` vào đây lúc khởi động: hòm thư (chuông) và
# Telegram của chủ. Để trống (test, chạy rời) thì không báo, sự kiện vẫn vào Hộp thư hội thoại như thường.
NOTIFY_OWNER = None
XIN_VAO_TOI_DA_TEN = 10


def cau_bao_xin_vao(conn: dict, chat_title: str, names: List[str]) -> str:
    """Câu báo chủ: ai đang xin vào nhóm nào, và cách xử lý. Một câu cho cả lô của một nhóm."""
    ds = [n for n in names if n][:XIN_VAO_TOI_DA_TEN]
    them = len([n for n in names if n]) - len(ds)
    ai = ", ".join(ds) + (localefmt.chu(f" và {them} người khác", f" and {them} more") if them > 0 else "")
    nhom = chat_title or localefmt.chu("một nhóm", "a group")
    tk = conn.get("label") or "Zalo"
    return localefmt.chu(
        f"Zalo ({tk}): {ai} đang xin vào nhóm \"{nhom}\". Nhắn Javis \"duyệt\" hoặc \"từ chối\" để xử lý "
        f"(tài khoản này phải là trưởng hoặc phó nhóm).",
        f"Zalo ({tk}): {ai} asked to join the group \"{nhom}\". Tell Javis \"approve\" or \"reject\" to handle it "
        f"(this account must be the group's owner or a deputy).")


def _bao_xin_vao(conn: dict, theo_nhom: Dict[str, dict]) -> None:
    """Một thông báo cho mỗi nhóm có người mới xin vào trong lô vừa đọc. Không có vòng lặp sự kiện thì thôi."""
    if not theo_nhom or NOTIFY_OWNER is None:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    for nhom in theo_nhom.values():
        cau = cau_bao_xin_vao(conn, nhom["ten"], nhom["nguoi"])
        t = loop.create_task(NOTIFY_OWNER("", cau, kind="system", label="Zalo", source="zalo-group"))
        _VIEC.add(t)
        t.add_done_callback(_VIEC.discard)


def _reaction_meta(conn: dict, msg: dict, thread: str, sender_id: str) -> dict:
    """A reaction entry of the feed (javis-zalo >= 1.7.0, `type: "reaction"`) -> `metadata.reaction` (0.334.0).

    Looks up the message it was put on in the inbox, so the line the judge and the Agent read says WHAT was reacted
    to and whose it was: `target_side` "ours" (this account: the bot or the owner), "self" (the reactor's own), or
    the member's name. A message the inbox never stored keeps an empty `target_text`."""
    import bot_reaction
    r = msg.get("reaction") if isinstance(msg.get("reaction"), dict) else {}
    name = str(r.get("name") or "").strip().lower()
    target_id = str(r.get("targetMsgId") or "").strip()
    target = conversations.tin_theo_id(KENH, conn["id"], thread, target_id) if target_id else {}
    kind = str(target.get("message_type") or "")
    text = str(target.get("text") or "")
    if kind == "image":
        text = conversations.chu_thich_anh(text) or localefmt.chu("(ảnh)", "(photo)")
    elif kind == "reaction":
        text = ""
    elif kind and kind != "text" and text.startswith("["):
        text = f"({kind})"
    author = str(target.get("sender_type") or "")
    if author in ("ai", "human"):
        side = "ours"
    elif author == "customer":
        side = ("self" if str(target.get("sender_id") or "") == str(sender_id or "")
                else (str(target.get("sender_name") or "").strip() or "self"))
    else:
        side = ""
    return {
        "name": name, "emoji": str(r.get("emoji") or "") or bot_reaction.emoji_of(name), "code": str(r.get("code") or ""),
        "removed": bool(r.get("removed")), "target_msg_id": target_id,
        "target_cli_msg_id": str(r.get("targetCliMsgId") or ""), "target_text": text, "target_side": side,
    }


def _reply_readable(reply):
    """A quoted message from an end-to-end encrypted chat carries the same ciphertext: show the sentence there too."""
    if isinstance(reply, dict) and zalo_e2ee.is_ciphertext(reply.get("text")):
        return dict(reply, text=zalo_e2ee.placeholder())
    return reply


def chuan_hoa_tin(conn: dict, msg: dict, ten: Dict[str, dict]) -> Optional[dict]:
    """Một tin của `zalo_get_messages` -> sự kiện chung của kho. None nếu không biết thread."""
    if not isinstance(msg, dict):
        return None
    thread = str(_lay(msg, "threadId", "thread_id", "chatId", mac_dinh="") or "").strip()
    if not thread:
        return None
    th = ten.get(thread) or {}
    nhom = _la_nhom(msg, th)
    loai = _loai_tin(msg)
    base = {
        "channel": KENH,
        "account_id": conn["id"],
        "account_name": conn.get("label") or "Zalo",
        "bot_id": "",
        "external_chat_id": thread,
        "chat_type": "group" if nhom else "private",
        "chat_title": str(th.get("name") or "") if nhom else "",
        "external_message_id": str(_lay(msg, "id", "msgId", "message_id", mac_dinh="") or ""),
        "created_at": _ts(_lay(msg, "ts", "timestamp", "time", mac_dinh=0)),
    }
    if loai in ("delete", "recall"):
        notice = zalo_deletions.notice(msg, loai, base["external_message_id"], base["created_at"])
        return {**base, **notice}
    sender_id = str(_lay(msg, "from", "senderId", "sender_id", "uidFrom", mac_dinh="") or "").strip()
    sender_name = str(_lay(msg, "senderName", "sender_name", "fromName", "dName", mac_dinh="") or "").strip()
    if not sender_name and not nhom:
        sender_name = str(th.get("name") or "")
    card = link_card(msg)
    location = None if card else location_of(msg)
    if card or location:
        loai = "text"
    from zalo_attachments import normalize as normalize_attachment
    text = _lay(msg, "text", "content", "msg", "message", mac_dinh="")
    if card:
        text = link_card_text(card)
    elif location:
        text = location_text(location)
    elif isinstance(text, dict):
        text = _lay(text, "text", "title", "description", "href", mac_dinh="")
    text = strip_mention_markup(str(text or ""))
    # A chat with Zalo's end-to-end encryption on reaches us as ciphertext only (`zalo_e2ee`): say so instead.
    e2ee = loai == "text" and zalo_e2ee.is_ciphertext(text)
    if e2ee:
        text = zalo_e2ee.placeholder()
    if loai != "text" and not text.strip():
        # The account's own photo (isSelf, from the owner's phone) is not "the customer sent".
        text = (f"[{conversations.KENH_NHAN[KENH]}: gửi {loai}]" if _la_cua_minh(msg)
                else f"[{conversations.KENH_NHAN[KENH]}: khách gửi {loai}]")
    vao_nhom = _su_kien_vao_nhom(msg) if nhom else None
    if vao_nhom is not None:
        ten_moi = sender_name or sender_id
        text = localefmt.chu(f"[{ten_moi} vừa vào nhóm]", f"[{ten_moi} joined the group]")
    xin_vao = _su_kien_xin_vao(msg) if nhom else None
    if xin_vao is not None:
        ten_moi = sender_name or sender_id
        text = localefmt.chu(f"[{ten_moi} xin vào nhóm]", f"[{ten_moi} asked to join the group]")
    cua_minh = _la_cua_minh(msg)
    reaction = _reaction_meta(conn, msg, thread, sender_id) if loai == "reaction" else None
    if reaction is not None:
        import bot_reaction
        text = bot_reaction.describe(localefmt.chu("Bên mình", "We") if cua_minh else (sender_name or sender_id),
                                     reaction)
    return {
        **base,
        # Tin do CHÍNH chủ gửi (từ điện thoại) là tin người thật, không phải tin khách.
        "sender_type": "human" if cua_minh else "customer",
        "sender_id": "" if cua_minh else (sender_id or ("" if nhom else thread)),
        "sender_name": sender_name,
        "message_type": loai,
        "text": text,
        "metadata": dict({k: (_reply_readable(msg.get(k)) if k == "replyTo" else msg.get(k))
                          for k in ("replyTo", "mentions", "mediaUrl", "url", "fileName", "cliMsgId")
                          if msg.get(k) not in (None, "")},
                         **({"reaction": reaction} if reaction is not None else {}),
                         **({"link_card": card} if card else {}),
                         **({"location": location} if location else {}),
                         **({"e2ee": True} if e2ee else {}),
                         **({"chua_ro_loai": True} if _chua_ro_loai(msg, ten) else {}),
                         **({"member_join": vao_nhom} if vao_nhom is not None else {}),
                         **({"join_request": xin_vao} if xin_vao is not None else {}),
                         **({"attachment": normalize_attachment(msg)} if loai == "file" else {}),
                         **({"sticker_url": _link_anh(msg)} if loai == "sticker" and _link_anh(msg) else {}),
                         **({"image_url": _link_anh(msg)} if loai == "image" and _link_anh(msg) else {}),
                         # 0.433.0: the clip's link (javis-zalo `attachment.url`), so the bot can look at its frames.
                         **({"video_url": _link_anh(msg)} if loai == "video" and _link_anh(msg) else {}),
                         # 0.435.0: a voice message's link, so the bot can hear it (`chatbot_runtime.nghe_cho_bot`).
                         **({"audio_url": _link_anh(msg)} if loai == "audio" and _link_anh(msg) else {})),
    }


# ============================================================
# Nhập tin cũ (0.174.0)
# ============================================================
# Chủ repo hỏi 16/10/2026: đăng nhập Zalo vào Javis lần đầu thì Hộp thư trống trơn, dù điện thoại có cả trăm cuộc chat. javis-zalo
# (từ 1.1.0) tự kéo tin cũ về mỗi lần kết nối, khoảng 2 tuần gần nhất theo cửa sổ phát lại của Zalo, rồi giữ trong kho lịch sử của
# nó (`zalo_search_history`). Vòng đọc ở dưới không dùng kho đó: nó chỉ đọc bộ đệm tin MỚI (`zalo_get_messages`), đúng như quyết
# định 3 ở đầu file. Nút "Nhập tin cũ" là lựa chọn riêng của chủ, không chạy tự động.
#
# Ba rào:
#   1. Cuộc chat đã có tin thì chỉ nhập các tin CŨ HƠN tin đầu tiên của nó, và đặt chúng lên trên bằng `seq` (conversations.ORDER_KEY):
#      id của chúng mới hơn nên xếp theo id thì chúng hiện dưới cùng. Tin nằm giữa các tin đã có là việc của phần bắt bù ở dưới.
#      Trước 08/11/2026 cuộc chat đã có tin bị bỏ qua hẳn. Chủ báo "nhập lịch sử mà vẫn không nhập được": tài khoản đã bật Ghi hội
#      thoại thì cuộc chat nào đang nói chuyện cũng đã có tin, nên lần nhập không thêm được gì.
#   2. Không giao cho bot, không cộng số chưa đọc, không đụng đồng hồ "chủ vừa nhắn tay": đây là tin đã qua, ghi để xem lại.
#   3. Có trần (`NHAP_TOI_DA` tin, `NHAP_NGAY` ngày) để một nick nhiều nhóm không làm kho phình. Nhóm vẫn chỉ giữ
#      `conversations.GIU_TIN_NHOM` tin gần nhất như mọi lúc.
NHAP_NGAY = 14
NHAP_TOI_DA = 5000
NHAP_TRANG = 200            # trần `limit` của zalo_search_history
_DANG_NHAP: set = set()     # conn_id đang nhập: bấm hai lần liền không chạy chồng


async def nhap_lich_su(conn_id: str, ngay: int = NHAP_NGAY) -> dict:
    """Nhập tin cũ javis-zalo đã giữ (tối đa `ngay` ngày, `NHAP_TOI_DA` tin) vào Hộp thư. Cuộc chat đã có tin chỉ nhận các tin cũ
    hơn tin đầu tiên của nó, xếp lên trên.

    Trả {"ok", "so_tin", "so_cuoc_chat", "het_tran"} hoặc {"ok": False, "loi"}."""
    cid = str(conn_id or "")
    conn = ket_noi_theo_id(cid)
    if not conn:
        return {"ok": False, "loi": localefmt.chu("Tài khoản Zalo này không còn ở trang Ứng dụng (hoặc đang tắt).",
                                                   "This Zalo account is no longer on the Apps page (or is off).")}
    if cid in _DANG_NHAP:
        return {"ok": False, "loi": localefmt.chu("Đang nhập tin cũ cho tài khoản này, chờ chút rồi xem lại Hộp thư.",
                                                   "Old messages are already being imported for this account.")}
    _DANG_NHAP.add(cid)
    try:
        ngay = max(1, min(int(ngay or NHAP_NGAY), 30))
        tu = int((time.time() - ngay * 86400) * 1000)
        tin: List[dict] = []
        truoc, het_tran = None, False
        while True:
            args: Dict[str, Any] = {"since": tu, "limit": NHAP_TRANG}
            if truoc:
                args["before"] = truoc
            try:
                d = await _goi(conn, "zalo_search_history", args)
            except Exception as e:
                if not tin:
                    return {"ok": False, "loi": localefmt.chu(
                        f"javis-zalo không trả được tin cũ: {str(e)[:200]}. Bản javis-zalo cần từ 1.1.0 trở lên.",
                        f"javis-zalo could not return old messages: {str(e)[:200]}. javis-zalo 1.1.0 or newer is needed.")}
                break
            trang = (d.get("messages") if isinstance(d, dict) else None) or []
            tin.extend(m for m in trang if isinstance(m, dict))
            if len(tin) >= NHAP_TOI_DA:
                het_tran = True
                break
            truoc = d.get("cursor") if isinstance(d, dict) else None
            if not (isinstance(d, dict) and d.get("hasMore") and truoc and trang):
                break
        if not tin:
            return {"ok": True, "so_tin": 0, "so_cuoc_chat": 0, "het_tran": False}
        ten = await _nap_ten(conn, {})
        theo_chat: Dict[str, List[dict]] = {}
        for m in tin:
            ev = chuan_hoa_tin(conn, m, ten)
            if ev and ev.get("external_message_id"):
                ev["metadata"] = dict(ev.get("metadata") or {}, lich_su=True)
                theo_chat.setdefault(ev["external_chat_id"], []).append(ev)
        so_tin = so_chat = 0
        for chat, evs in theo_chat.items():
            evs.sort(key=lambda e: float(e.get("created_at") or 0))
            dau = conversations.first_order(KENH, cid, chat)
            if dau is not None:
                # Only what is older than the chat's first message, placed above it in time order: the oldest gets the lowest seq.
                evs = [e for e in evs if float(e.get("created_at") or 0) < dau["at"]]
            ghi = 0
            for i, ev in enumerate(evs):
                if dau is None:
                    r = conversations.ghi_su_kien(ev, dem_chua_doc=False)
                else:
                    r = conversations.ghi_su_kien(ev, dem_chua_doc=False, late=True, seq=dau["key"] - (len(evs) - i))
                if r.get("ok") and not r.get("trung"):
                    ghi += 1
            if ghi:
                so_tin += ghi
                so_chat += 1
        return {"ok": True, "so_tin": so_tin, "so_cuoc_chat": so_chat, "het_tran": het_tran}
    finally:
        _DANG_NHAP.discard(cid)


# ============================================================
# Catching up from the history (private chats)
# ============================================================
# Field report 08/11/2026 (owner): a private chat stopped in the inbox at 09:28 while the phone went on until 09:53,
# messages both ways. `zalo_get_history` had every one of them, so they reached javis-zalo but never its live buffer
# (or never left it): the read loop above only sees that buffer. javis-zalo files each message in its history first,
# and also fills the history from Zalo's replay after each reconnect, while the live feed only gets the replayed
# messages of an outage it noticed.
#
# Driven by a signal, not a schedule (owner, 08/11/2026: "only work where there is a signal, never on dead chats").
# javis-zalo (>= 1.5.0) appends every message it files to `<HOME>/.zalo-agent-cli/history.jsonl`, one JSON line each,
# and nothing else touches that file. So after each read the loop only asks the OS for the file's size: unchanged (an
# idle day) costs one stat call and nothing more, no MCP call, no query. When it grew, the new lines are read and their
# private-chat messages wait in `history_pending`; once old enough, only their ids are looked up in the inbox and the
# missing ones written. A chat nobody writes in is never looked at.
#
# Rules:
#   1. Private chats only. Groups keep only `conversations.GIU_TIN_NHOM` messages, so a trimmed one would come back.
#   2. A new line waits RECONCILE_MIN_AGE seconds, and only a read that emptied the buffer releases it: a message still
#      on its way through the read loop must arrive there, since that is where the bot gets it.
#   3. A recovered message is never handed to the bot (it is late; the owner sees it unread in the inbox). The owner's
#      own recovered message still counts as typing by hand, so the bot keeps yielding in that chat.
#   4. The account's own message is skipped when the inbox already holds the same sentence from the bot or the owner
#      around that time (written before Zalo gave it an id); that row gets the id instead. A long answer leaves as
#      several messages but is ONE inbox row, which keeps the id of its first part, so a later part is also skipped
#      when it lies inside a stored message of the account (field report #1734). So is an echo the live feed already
#      recognised (`_echo_id_seen`) or one the bot just sent (`_own_echo`). Written as the owner's, such a part made
#      the bot step aside for `nhuong_tay_phut` after every long answer.
#   5. Stickers and short emoji stay out, as in the live feed (javis-zalo `ThreadFilter.shouldKeep`).
#   6. A message from before this server started reading the account is only written when the inbox already holds an
#      older message of that chat (a hole in a chat it follows), so turning an account on never pulls hours of old
#      chats in through this door ("Import old messages" does that). Nothing older than RECONCILE_WINDOW is written.
RECONCILE_WINDOW = 2 * 3600  # a filed message older than this is never written (an old replay, not a hole of now)
RECONCILE_MIN_AGE = 90       # seconds a new line waits so the live read gets its message first
RECONCILE_OWN_MATCH_S = 600  # rule 4 looks this far around the message's time
RECONCILE_PART_MIN = 8       # rule 4: characters a message needs to be matched as a part of a longer stored one
HISTORY_FILE = (".zalo-agent-cli", "history.jsonl")
HISTORY_READ_MAX = 4 * 1024 * 1024   # bytes read per turn at most (a big replay is read over several turns)
HISTORY_TAIL = 512 * 1024            # bytes looked at after a start or a rewrite of the file
HISTORY_PENDING_MAX = 5000
_EMOJI_ONLY = re.compile(r"^[\s\U0001F000-\U0001FAFF☀-➿️‍]*$")


def history_path(conn: dict) -> str:
    """javis-zalo's history file for this connection (its session HOME, else this user's home)."""
    import os
    home = str(((conn or {}).get("env") or {}).get("HOME") or "") or os.path.expanduser("~")
    return os.path.join(home, *HISTORY_FILE)


def _is_dm(msg: dict, names: dict) -> bool:
    kind = str(_lay(msg, "threadType", "thread_type", mac_dinh="") or "").strip().lower()
    if kind:
        return kind in ("dm", "0", "user", "private")
    return str(((names or {}).get(_thread_cua(msg)) or {}).get("type") or "").lower() == "dm"


def _live_feed_keeps(ev: dict) -> bool:
    """Rule 5: the same noise the live feed drops."""
    if ev.get("message_type") in ("sticker", "reaction"):
        return False
    text = str(ev.get("text") or "")
    return not (text and len(text) < 3 and _EMOJI_ONLY.match(text))


def _own_already_stored(conn_id: str, ev: dict) -> bool:
    """Rule 4. True when the inbox already holds this sentence of the account around the message's time, whole or
    as one part of a longer message."""
    echo = _chuan(ev.get("text"))
    if not echo:
        return False
    ts = float(ev.get("created_at") or time.time())
    rows = conversations.own_messages_between(KENH, conn_id, ev["external_chat_id"],
                                              ts - RECONCILE_OWN_MATCH_S, ts + RECONCILE_OWN_MATCH_S)
    for row in rows:
        if str(row.get("external_message_id") or ""):
            continue        # a message Zalo already named: another one, even with the same words ("ok" twice)
        sent = _chuan(row.get("text"))
        if sent and (echo == sent or sent.startswith(echo[:80]) or echo.startswith(sent[:80])):
            conversations.set_message_id(int(row["id"]), str(ev.get("external_message_id") or ""))
            return True
    if len(echo) < RECONCILE_PART_MIN:
        return False
    # A later part of an answer sent in several messages (`channels.zalo_personal.gui`): its row holds the whole answer
    # and usually has the first part's id already. Only a STRICT part counts, so the same words sent again stay a
    # message of their own. The first 80 characters are enough, as above: Zalo may change a long message's end.
    for row in rows:
        sent = _chuan(row.get("text"))
        if len(sent) > len(echo) and (echo in sent or echo[:80] in sent):
            return True
    return False


def _parse_lines(raw: bytes, names: dict, oldest_ms: int) -> List[dict]:
    """Private-chat messages of some history lines (complete lines only) not older than `oldest_ms`."""
    out = []
    for line in raw.split(b"\n"):
        if not line.strip():
            continue
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict) and m.get("msgId") not in (None, "") and _is_dm(m, names) \
                and float(m.get("timestamp") or 0) >= oldest_ms:
            out.append(m)
    return out


def watch_history(conn: dict, now: Optional[float] = None) -> int:
    """The signal: read what javis-zalo appended to its history file since the last look and queue its private-chat
    messages. Returns how many were queued. One stat call when nothing changed. Never raises."""
    import os
    now = time.time() if now is None else float(now)
    tt = _TT.setdefault(str(conn["id"]), {})
    path = history_path(conn)
    try:
        st = os.stat(path)
    except OSError:
        return 0        # no file yet (nothing filed, or javis-zalo older than 1.5.0)
    size, ident = st.st_size, (st.st_dev, st.st_ino)
    off = tt.get("history_off")
    if off is not None and ident == tt.get("history_id") and size == off:
        return 0        # the usual case: nothing new
    oldest_ms = int((now - RECONCILE_WINDOW) * 1000)
    try:
        with open(path, "rb") as f:
            if off is None or ident != tt.get("history_id") or size < off:
                # First look in this lifetime, or javis-zalo rewrote the file (compaction): only its tail matters, and
                # everything already in the inbox is filtered out later by id.
                start = max(0, size - HISTORY_TAIL)
                f.seek(start)
                raw = f.read(size - start)
                if start:
                    raw = raw.split(b"\n", 1)[1] if b"\n" in raw else b""
            else:
                f.seek(off)
                raw = f.read(min(size - off, HISTORY_READ_MAX))
                cut = raw.rfind(b"\n")
                raw = raw[:cut + 1] if cut >= 0 else b""     # a line still being written waits for the next look
                size = off + len(raw)
    except OSError as e:
        print(f"[zalo-personal {conn.get('label')}] history file: {e}", file=sys.stderr)
        return 0
    tt["history_off"], tt["history_id"] = size, ident
    found = _parse_lines(raw, tt.get("ten") or {}, oldest_ms)
    pending = tt.setdefault("history_pending", [])
    pending.extend((now, m) for m in found)
    if len(pending) > HISTORY_PENDING_MAX:
        del pending[:len(pending) - HISTORY_PENDING_MAX]
    return len(found)


def catch_up(conn: dict, messages: List[dict], now: Optional[float] = None) -> int:
    """Write the private-chat messages among `messages` (history shape) the inbox does not have. Returns how many."""
    now = time.time() if now is None else float(now)
    cid = str(conn["id"])
    tt = _TT.setdefault(cid, {})
    names = tt.get("ten") or {}
    oldest = now - RECONCILE_WINDOW
    by_chat: Dict[str, List[tuple]] = {}
    for m in messages:
        if not isinstance(m, dict) or not _is_dm(m, names):
            continue
        ev = chuan_hoa_tin(conn, m, names)
        if not ev or not ev.get("external_message_id") or ev["chat_type"] != "private":
            continue
        if float(ev.get("created_at") or 0) < oldest or not _live_feed_keeps(ev):
            continue
        by_chat.setdefault(ev["external_chat_id"], []).append((ev, m))
    written = 0
    first_read = float(tt.get("first_read") or now)
    for chat, pairs in by_chat.items():
        known = conversations.known_message_ids(KENH, cid, chat, [e["external_message_id"] for e, _m in pairs])
        pairs.sort(key=lambda p: float(p[0].get("created_at") or 0))
        first_stored = None
        for ev, m in pairs:
            if known is not None and ev["external_message_id"] in known:
                continue
            if _echo_id_seen(cid, chat, ev["external_message_id"]):
                continue        # rule 4: the live feed already took this message for an echo of the bot
            at = float(ev.get("created_at") or 0)
            if at < first_read:
                if first_stored is None:
                    first_stored = conversations.first_message_at(KENH, cid, chat) or float("inf")
                if at < first_stored:
                    continue        # rule 6
            if ev["sender_type"] == "human":
                # Rule 4. Both checks run: the first uses up what the bot remembered sending, the second gives the
                # stored row its id. Only a message that is neither is the owner typing by hand (rule 3).
                echo = _own_echo(cid, ev, m, blind=False)
                if _own_already_stored(cid, ev) or echo:
                    continue
            # Issue #1775: an own message Javis sent with a Zalo tool is its work, not the owner typing.
            sent_by_javis = ev["sender_type"] == "human" and zalo_sent_ledger.take(cid, ev)
            ev["metadata"] = dict(ev.get("metadata") or {}, recovered=True,
                                  **(zalo_sent_ledger.MARK if sent_by_javis else {}))
            r = conversations.ghi_su_kien(ev, late=True)
            if not (r.get("ok") and not r.get("trung")):
                continue
            written += 1
            if known is None:
                known = set()
            known.add(ev["external_message_id"])
            if ev["sender_type"] == "human" and not sent_by_javis:
                key = (cid, chat)
                _TAY[key] = max(float(_TAY.get(key) or 0), at)
    if written:
        print(f"[zalo-personal {conn.get('label')}] recovered {written} private message(s) from the history",
              file=sys.stderr)
    tt["recovered"] = int(tt.get("recovered") or 0) + written
    return written


def _history_turn(conn: dict, tt: dict, now: Optional[float] = None) -> None:
    """After each successful read: look at the history file (the signal), then release the queued messages that are
    old enough, but only when that read emptied the buffer (rule 2). Never raises: it must not cost the read loop."""
    now = time.time() if now is None else float(now)
    try:
        watch_history(conn, now)
        pending = tt.get("history_pending")
        if not pending or not tt.get("drained", True):
            return
        due = [m for seen, m in pending if now - seen >= RECONCILE_MIN_AGE]
        if not due:
            return
        tt["history_pending"] = [(seen, m) for seen, m in pending if now - seen < RECONCILE_MIN_AGE]
        catch_up(conn, due, now)
    except Exception as e:      # noqa: BLE001
        print(f"[zalo-personal {conn.get('label')}] history catch-up: {type(e).__name__}: {e}", file=sys.stderr)


# ============================================================
# Vòng đọc
# ============================================================
def _epoch(conn: dict) -> int:
    """Số hiệu PHIÊN MCP đang sống của kết nối này (0 = chưa có phiên). Xem `mcp_client.pool.epoch`."""
    try:
        import mcp_client
        return int(mcp_client.pool.epoch(mcp_client._conn_spec(conn)) or 0)
    except Exception:
        return 0


def _thread_cua(msg: Any) -> str:
    if not isinstance(msg, dict):
        return ""
    return str(_lay(msg, "threadId", "thread_id", "chatId", mac_dinh="") or "").strip()


async def _nap_ten(conn: dict, tt: dict, cuong_buc: bool = False) -> Dict[str, dict]:
    """Bảng threadId -> {name, type}. Hỏi lại sau TEN_TTL giây, hỏng thì giữ bảng cũ.

    `cuong_buc`: hỏi lại NGAY dù chưa hết hạn (nhưng không dồn quá một lần mỗi `THU_LAI_TEN_GIAY`),
    dùng khi có tin từ một cuộc chat chưa có trong bảng: nhóm nick vừa vào, khách mới nhắn.

    Loại cuộc chat đọc từ `threadType` ("group" | "dm" | "unknown", khoá THẬT của MCP 1.6.2), rơi
    về `type` (khuôn trong tài liệu mcp-guide).
    """
    if tt.get("ten") is not None:
        tuoi = time.time() - float(tt.get("ten_ts") or 0)
        if tuoi < TEN_TTL and not (cuong_buc and tuoi >= THU_LAI_TEN_GIAY):
            return tt["ten"]
    tt["ten_lan"] = int(tt.get("ten_lan") or 0) + 1     # số lần HỎI THẬT (đồng hồ Windows có bước ~15ms, không dùng mốc giờ để đếm)
    try:
        d = await _goi(conn, "zalo_list_threads", {"limit": 200})
        ds = d.get("threads") if isinstance(d, dict) else d
        bang: Dict[str, dict] = dict(tt.get("ten") or {})
        for t in (ds or []):
            if not isinstance(t, dict):
                continue
            tid = str(_lay(t, "threadId", "id", mac_dinh="") or "")
            if tid:
                bang[tid] = {"name": str(t.get("name") or "")[:120],
                             "type": str(t.get("threadType") or t.get("type") or "")}
        if len(bang) > MAX_TEN:
            bang = dict(list(bang.items())[-MAX_TEN:])
        tt["ten"], tt["ten_ts"] = bang, time.time()
        _sync_group_names(conn, bang)
    except Exception as e:
        tt["ten_ts"] = time.time()      # đừng hỏi dồn dập khi đang hỏng
        if tt.get("ten") is None:
            tt["ten"] = {}
        print(f"[zalo-personal {conn.get('label')}] list_threads: {e}", file=sys.stderr)
    return tt["ten"]


def _sync_group_names(conn: dict, table: Dict[str, dict]) -> None:
    """A group renamed on Zalo while nobody writes in it: the thread table already has the new name (javis-zalo keeps
    its cache fresh from Zalo's group events), so carry it to the inbox now instead of at the next message (owner,
    2026-11-27: a name changed on Zalo must come back to Javis). Never raises."""
    try:
        groups = {tid: str(v.get("name") or "") for tid, v in (table or {}).items()
                  if isinstance(v, dict) and str(v.get("type") or "").lower() == "group"}
        if groups:
            conversations.sync_group_titles(KENH, str(conn.get("id") or ""), groups)
    except Exception as e:      # noqa: BLE001
        print(f"[zalo-personal {conn.get('label')}] group names: {type(e).__name__}: {e}", file=sys.stderr)


def note_thread_name(conn_id: str, thread_id: str, name: str) -> None:
    """Javis just renamed group `thread_id` on Zalo: the thread table says so at once, so the next message there is not
    read as Zalo still calling it by the old name."""
    tt = _TT.get(str(conn_id))
    if not tt or not isinstance(tt.get("ten"), dict):
        return
    row = dict(tt["ten"].get(str(thread_id)) or {"type": "group"})
    row["name"] = str(name or "")[:120]
    tt["ten"][str(thread_id)] = row


def note_alias(conn_id: str, user_id: str, alias: str) -> None:
    """Javis just set a friend alias on Zalo: keep the last list read in step until the next read."""
    tt = _TT.get(str(conn_id))
    if tt and isinstance(tt.get("aliases"), dict):
        tt["aliases"][str(user_id)] = str(alias or "")


def parse_alias_page(data: Any) -> List[tuple]:
    """`[(user id, alias)]` out of one `friend alias-list --json` reply (zca-js `getAliasList`: `{items: [{userId,
    alias}]}`)."""
    items = (data or {}).get("items") if isinstance(data, dict) else data
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        uid = str(it.get("userId") or it.get("uid") or "").strip()
        alias = str(it.get("alias") or "").strip()
        if uid and alias:
            out.append((uid, alias))
    return out


async def read_aliases(conn: dict) -> Optional[Dict[str, str]]:
    """Every friend alias of the account, `{user id: alias}`, or None when Zalo could not be read (never a partial
    list: a missing alias means "removed" to `conversations.sync_aliases`)."""
    import zalo_cli
    home = zalo_cli.home_of(conn)
    if not home:
        return None
    out: Dict[str, str] = {}
    for page in range(1, ALIAS_MAX_PAGES + 1):
        ok, data, err = await zalo_cli.run_cli({"home": home}, ["friend", "alias-list"],
                                               options=["-c", str(ALIAS_PAGE), "-p", str(page)], timeout=60)
        if not ok:
            print(f"[zalo-personal {conn.get('label')}] alias-list: {err}", file=sys.stderr)
            return None
        rows = parse_alias_page(data)
        out.update(dict(rows))
        raw = (data or {}).get("items") if isinstance(data, dict) else data
        if len(raw or []) < ALIAS_PAGE:
            return out
    return out


async def _alias_turn(conn: dict, tt: dict, now: Optional[float] = None) -> None:
    """Every ALIAS_TTL seconds: read the account's friend aliases and rename the private chats whose alias changed on
    Zalo (owner, 2026-11-27). A person's messages carry their own display name, never the nickname the owner gave
    them, so this list is the only way an alias set in the Zalo app reaches Javis. Never raises."""
    now = time.time() if now is None else float(now)
    if now < float(tt.get("alias_due") or 0):
        return
    tt["alias_due"] = now + ALIAS_RETRY
    try:
        aliases = await read_aliases(conn)
        if aliases is None:
            return
        tt["aliases"] = aliases
        tt["alias_due"] = now + ALIAS_TTL
        await asyncio.to_thread(conversations.sync_aliases, KENH, str(conn.get("id") or ""), aliases)
    except asyncio.CancelledError:
        raise
    except Exception as e:      # noqa: BLE001
        print(f"[zalo-personal {conn.get('label')}] aliases: {type(e).__name__}: {e}", file=sys.stderr)


def _start_alias_turn(conn: dict, tt: dict, now: Optional[float] = None) -> None:
    """Run `_alias_turn` beside the read loop when it is due: a CLI run takes seconds (up to a minute on a slow
    machine), and the loop that reads every account's messages must not wait for it."""
    now = time.time() if now is None else float(now)
    if "alias_due" not in tt:
        tt["alias_due"] = now + ALIAS_FIRST
        return
    task = tt.get("alias_task")
    if (task is not None and not task.done()) or now < float(tt.get("alias_due") or 0):
        return
    tt["alias_task"] = asyncio.create_task(_alias_turn(conn, tt, now))


async def _sync_missing_names(conn: dict, state: dict, now: float) -> None:
    """Ask Zalo for private-chat names missing from the inbox, including chats opened by the owner."""
    import conversation_actions

    account_id = str(conn["id"])
    retries = {uid: until for uid, until in state.get("missing_name_retries", {}).items() if until > now}
    state["missing_name_retries"] = retries
    try:
        candidates = await asyncio.to_thread(conversations.nameless_customers, KENH, account_id,
                                              MISSING_NAME_BATCH, private_only=True, exclude=tuple(retries))
        for uid in candidates:
            retries[uid] = now + MISSING_NAME_RETRY
            try:
                result = await conversation_actions.profile({
                    "channel": KENH, "channel_account_id": f"{KENH}:{account_id}",
                    "external_chat_id": uid, "chat_type": "private",
                })
                name = str(result.get("name") or "").strip()
                if result.get("ok") and name and name not in (uid, "?"):
                    await asyncio.to_thread(conversations.set_customer_name, KENH, account_id, uid, name)
                    retries.pop(uid, None)
            except Exception as error:  # noqa: BLE001 - one unavailable profile must not block the other chats
                print(f"[zalo-personal {conn.get('label')}] profile: {type(error).__name__}", file=sys.stderr)
    except Exception as error:  # noqa: BLE001 - retry on the next pass
        print(f"[zalo-personal {conn.get('label')}] missing names: {type(error).__name__}", file=sys.stderr)


def _start_missing_name_turn(conn: dict, state: dict, now: float) -> None:
    if now < state.get("missing_name_due", 0):
        return
    state["missing_name_due"] = now + MISSING_NAME_INTERVAL
    task = state.get("missing_name_task")
    if task is None or task.done():
        state["missing_name_task"] = asyncio.create_task(_sync_missing_names(conn, state, now))


async def _lam_moi_ten_neu_thieu(conn: dict, tt: dict, tin: list, ten: dict) -> dict:
    """Có tin từ cuộc chat CHƯA CÓ trong bảng tên thì làm mới bảng ngay, dù tin đã có threadType.

    Nhóm nick vừa vào chưa có trong bảng (làm mới 5 phút một lần), nên cuộc chat không có tiêu đề
    và Hộp thư lấy tên NGƯỜI NHẮN ĐẦU TIÊN làm tên nhóm. Cuộc chat mà làm mới rồi vẫn không thấy
    thì nhớ `THU_TEN_LAI` giây, khỏi gọi lại `zalo_list_threads` mỗi nhịp 20 giây.
    """
    now = time.time()
    da_thu = tt.setdefault("da_thu_ten", {})
    thieu = [t for t in {_thread_cua(m) for m in tin} if t and t not in ten
             and now - float(da_thu.get(t, 0)) > THU_TEN_LAI]
    if not thieu:
        return ten
    truoc = tt.get("ten_lan")
    ten = await _nap_ten(conn, tt, cuong_buc=True)
    if tt.get("ten_lan") != truoc:      # thật sự đã hỏi (không bị chặn bởi nhịp chờ tối thiểu)
        for t in thieu:
            da_thu[t] = now
        if len(da_thu) > MAX_TEN:
            for k in list(da_thu)[:MAX_TEN // 2]:
                da_thu.pop(k, None)
    return ten


def _ghi_lo(conn: dict, tin: list, ten: dict) -> tuple:
    """Ghi một lô tin vào kho và giao tin khách mới cho bot. Trả (số tin mới, số tin trùng)."""
    moi = trung = 0
    xin_vao: Dict[str, dict] = {}
    for m in tin:
        ev = chuan_hoa_tin(conn, m, ten)
        if not ev:
            continue
        if ev["sender_type"] == "system":
            # Neither a customer turn nor a manual reply from the owner's phone.
            kq = conversations.ghi_su_kien(ev, dem_chua_doc=False)
            _drop_recalled(conn["id"], ev)
            if kq.get("ok"):
                if kq.get("trung"):
                    trung += 1
                else:
                    moi += 1
            continue
        if ev.get("message_type") == "reaction":
            # A reaction (0.334.0) is never the owner typing and never an echo of a sentence: it goes to the inbox as
            # it is. This account's own one is the bot's when the bot just put it (`remember_bot_reaction`), else the owner's.
            # A customer's goes to the bot like a message; whether it deserves anything is the judge's call (or the
            # Agent's), never decided here. Taking a reaction back is only recorded.
            if ev["sender_type"] == "human":
                bot = _bot_reaction_echo(conn["id"], ev["external_chat_id"], (ev.get("metadata") or {}).get("reaction"))
                if bot is not None:
                    ev = dict(ev, sender_type="ai", sender_name=bot)
            kq = conversations.ghi_su_kien(ev)
            if kq.get("ok"):
                if kq.get("trung"):
                    trung += 1
                else:
                    moi += 1
                    if ev["sender_type"] == "customer" and not ((ev.get("metadata") or {}).get("reaction") or {}).get("removed"):
                        _giao_cho_bot(conn, ev)
            continue
        if ev["sender_type"] == "human":
            _hoc_danh_tinh(conn["id"], m)
            # Tin chủ gửi đi. Tiếng vọng của câu BOT vừa gửi thì bỏ (bot đã tự ghi câu đó vào
            # Hộp thư, ghi thêm lần nữa là hiện hai lần, lần hai mang nhãn "người thật"). Còn
            # lại là chủ tự tay nhắn: nhớ giờ để bot nhường cuộc chat đó.
            if _own_echo(conn["id"], ev, m):
                trung += 1
                continue
            if zalo_sent_ledger.take(conn["id"], ev):
                # Issue #1775: Javis sent this one itself with a Zalo tool (a schedule, a report, an admin chat turn).
                # The inbox keeps it, marked as Javis's work (counted as A.I., not as a manual reply), and it is not
                # the owner stepping in: the bot on duty neither steps aside nor drops what it is waiting on.
                ev["metadata"] = dict(ev.get("metadata") or {}, **zalo_sent_ledger.MARK)
            else:
                key = (conn["id"], ev["external_chat_id"])
                _TAY[key] = max(_TAY.get(key, 0), float(ev.get("created_at") or time.time()))
                # Chủ đã vào cuộc: mấy tin khách đang gom chờ là việc của chủ, không phải của bot. This holds even when
                # the bot is set to yield 0 minutes: 0 means "do not go quiet", not "repeat what I just answered".
                _GOM.pop((conn["id"], ev["external_chat_id"]), None)
                bo_cho_chu(conn["id"], ev["external_chat_id"])
                _note_staff_question(conn["id"], ev)
        elif _la_tieng_vong(conn["id"], ev["external_chat_id"], ev["text"], TIENG_VONG_TOI_THIEU):
            # Ví dụ trong tài liệu của MCP không có cờ "tin của chính mình", nên câu bot vừa gửi
            # có thể quay về như tin của một KHÁCH. Để lọt thì trong nhóm bot sẽ tự trả lời chính
            # nó, và Hộp thư ghi câu bot nói thành tin khách. Chỉ áp cho tin đủ dài: "Dạ" hay "ok"
            # khách nói trùng câu bot vừa nói là chuyện thường, còn một đoạn dài y hệt thì là vọng.
            attach_echo_id(conn["id"], ev)
            trung += 1
            continue
        kq = conversations.ghi_su_kien(ev)
        if kq.get("ok"):
            if kq.get("trung"):
                trung += 1
            else:
                moi += 1
                if kq.get("recalled"):
                    continue        # taken back before it reached us: nothing to answer
                if (ev.get("metadata") or {}).get("join_request"):
                    # Xin vào nhóm là việc CHỦ quyết (0.84.7): báo chủ, không giao cho bot.
                    nhom = xin_vao.setdefault(ev["external_chat_id"], {"ten": ev.get("chat_title") or "", "nguoi": []})
                    nhom["nguoi"].append(ev.get("sender_name") or ev.get("sender_id") or "")
                    continue
                _deliver_or_queue(conn, ev)
    _bao_xin_vao(conn, xin_vao)
    return moi, trung


def _drop_recalled(conn_id: str, ev: dict) -> None:
    """A message recalled while it waits its turn (the customer is still typing, the owner is stepping in, a replay after
    a reconnect) is no longer a question: the bot must not answer it (#2686)."""
    ids = set((ev.get("metadata") or {}).get("recalled_ids") or [])
    if not ids:
        return
    chat = str(ev.get("external_chat_id") or "")

    def gone(e: dict) -> bool:
        cli = str((e.get("metadata") or {}).get("cliMsgId") or "")
        return str(e.get("external_chat_id") or "") == chat and bool(
            ids & {str(e.get("external_message_id") or ""), "cli:" + cli if cli else ""} - {""})

    key = (str(conn_id), chat)
    for held in (_GOM, _CHO_CHU):
        o = held.get(key)
        if o:
            o["evs"] = [e for e in o["evs"] if not gone(e)]
            if not o["evs"]:
                held.pop(key, None)
    tt = _TT.get(str(conn_id)) or {}
    if tt.get("replay"):
        tt["replay"] = [e for e in tt["replay"] if not gone(e)]


def _note_staff_question(conn_id: str, ev: dict) -> None:
    """The owner typed into a chat by hand: if it asks one person something, the bot on duty remembers that person's
    next message answers it (issue #1852, `chatbot_runtime.PolicyHooks.staff_wrote`)."""
    pol = getattr(_BOTS.get(str(conn_id)), "policy", None)
    if pol is None or not hasattr(pol, "staff_wrote"):
        return
    try:
        pol.staff_wrote(ev)
    except Exception as e:      # noqa: BLE001 - the inbox row is written; only the memory is lost
        print(f"[zalo-personal {conn_id}] open question not noted: {type(e).__name__}: {e}", file=sys.stderr)


def _so_nguyen(v: Any) -> Optional[int]:
    """Con trỏ đọc của MCP là số nguyên. Chuỗi không phải số (khuôn trong tài liệu ghi
    "cursor_abc") thì None: dùng bừa một con trỏ không hiểu còn tệ hơn đọc lại từ đầu."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)) and v >= 0:
        return int(v)
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


async def doc_mot_lan(conn: dict) -> dict:
    """Một lượt đọc cho một tài khoản. Trả {"moi": n, "trung": n} hoặc ném lỗi.

    `zalo_get_messages` của MCP nhận `since` (số nguyên, số thứ tự toàn cục của bộ đệm) và `limit`,
    trả tin CŨ NHẤT TRƯỚC kèm `cursor` (số) và `hasMore`. Không có khoá `cursor` ở phía nhận: bản
    trước truyền `cursor` (bị bỏ qua) nên mỗi lần đọc lại 100 tin cũ nhất, và khi bộ đệm dày hơn thế
    thì tin mới không bao giờ tới. Số thứ tự đếm lại từ 1 mỗi lần tiến trình MCP khởi động, nên
    `since` chỉ giữ trong RAM và chỉ dùng khi phiên MCP còn là phiên đã cấp nó (`_epoch`).
    """
    tt = _TT.setdefault(conn["id"], {})
    bat_dau = time.time()       # mọi tin tới trước mốc này đã nằm trong lượt đọc này
    moi = trung = 0
    since = 0
    drained = True      # False when the page cap stopped this round with messages still waiting in the buffer
    if tt.get("since") and tt.get("ep") and tt["ep"] == _epoch(conn):
        since = int(tt["since"])
    for _ in range(MAX_TRANG):
        ep_truoc = _epoch(conn)
        args: Dict[str, Any] = {"limit": LIMIT}
        if since:
            args["since"] = since
        d = await _goi(conn, "zalo_get_messages", args)
        if since and _epoch(conn) != ep_truoc:
            # Phiên MCP bị dựng lại NGAY trong lúc gọi: since cũ vô nghĩa với bộ đệm mới, đọc lại
            # từ đầu (tin trùng đã có kho chặn theo id).
            since = 0
            d = await _goi(conn, "zalo_get_messages", {"limit": LIMIT})
        if not isinstance(d, dict):
            d = {"messages": d if isinstance(d, list) else []}
        tin = d.get("messages") or []
        ten = await _nap_ten(conn, tt) if tin else (tt.get("ten") or {})
        if tin:
            ten = await _lam_moi_ten_neu_thieu(conn, tt, tin, ten)
        m1, t1 = _ghi_lo(conn, tin, ten)
        moi, trung = moi + m1, trung + t1
        nc = _so_nguyen(d.get("cursor"))
        if nc is None:
            nc = _so_nguyen(d.get("nextCursor"))
        if nc is None:
            tt["since"], tt["ep"] = 0, 0        # không hiểu con trỏ: lần sau đọc lại từ đầu
            break
        tt["since"], tt["ep"] = nc, _epoch(conn)
        if not (d.get("hasMore") and tin and nc > since):
            break
        since = nc
    else:
        drained = False
    tt["drained"] = drained
    tt.setdefault("first_read", bat_dau)
    if drained:
        _release_replay(conn, tt)
    tt["lan_cuoi"] = time.time()
    tt["loi"] = ""
    tt["so_tin"] = int(tt.get("so_tin") or 0) + moi
    # Chỉ xả sau một lượt đọc THÀNH CÔNG: lượt này vừa xác nhận khách không nhắn thêm gì tới `bat_dau`.
    xa_hang_cho(conn["id"], bat_dau)
    # Cũng vậy với tin chờ chủ trả lời: lượt đọc vừa xác nhận chủ chưa nhắn gì tới `bat_dau`.
    xa_cho_chu(conn["id"], bat_dau)
    return {"moi": moi, "trung": trung}


# Lỗi chết của tiến trình javis-zalo (src/commands/mcp.js) mà người dùng tự xử được, dịch ra lời thường.
_LOI_ZALO = (
    (re.compile(r"duplicate zalo web session", re.I),
     "Zalo đã ngắt phiên của Javis vì tài khoản này vừa được mở ở nơi khác: Zalo Web trên trình duyệt "
     "(chat.zalo.me) hoặc một máy Javis khác cũng đăng nhập tài khoản này. Mỗi tài khoản chỉ giữ được một "
     "phiên như vậy. Đóng nơi kia đi; Javis tự nối lại sau khoảng 2 phút.",
     "Zalo closed Javis's session because this account was just opened somewhere else: Zalo Web in a "
     "browser (chat.zalo.me) or another Javis machine signed in to the same account. An account keeps only "
     "one such session. Close the other one; Javis reconnects by itself in about 2 minutes."),
    (re.compile(r"auto-login failed|re-login retry failed|re-login failed|not logged in", re.I),
     "Phiên đăng nhập Zalo của tài khoản này đã hết hạn hoặc bị đăng xuất, cần đăng nhập lại. Vào trang Ứng dụng, "
     "bấm Kết nối lại trên thẻ Zalo này rồi quét mã QR bằng đúng nick đó: kết nối và bot được giữ nguyên.",
     "This account's Zalo sign-in has expired or was signed out, so it needs signing in again. On the Apps "
     "page, click Reconnect on this Zalo card and scan the QR code with the same account: the connection and its bot "
     "stay as they are."),
)
_DONG_CAU_HINH = re.compile(r"\[mcp\] Config loaded: \{.*?\}\s*(\|\s*)?")


def mo_ta_loi(raw: str, cap: int = 300) -> str:
    """Câu lỗi cho thẻ bot và trang Ứng dụng khi đọc tin Zalo hỏng.

    Trước 0.88.6 thẻ chỉ giữ 300 ký tự ĐẦU của lỗi thô, mà dòng "[mcp] Config loaded: {...}" in lúc khởi
    động đã chiếm gần hết chỗ, nên lý do thật nằm SAU nó (Zalo đá phiên, mất đăng nhập) bị cắt mất; chủ
    repo chỉ thấy một dòng cấu hình vô nghĩa (báo 10/10). Lỗi người dùng tự xử được thì nói bằng lời
    thường; còn lại bỏ dòng cấu hình và giữ phần ĐUÔI, nơi tiến trình in lý do nó thoát."""
    s = str(raw or "")
    for mau, vi, en in _LOI_ZALO:
        if mau.search(s):
            return localefmt.chu(vi, en)
    s = _DONG_CAU_HINH.sub("", s).strip()
    return s if len(s) <= cap else "..." + s[-(cap - 3):]


async def _vong() -> None:
    print("[zalo-personal] vòng đọc bắt đầu", file=sys.stderr)
    while not _stop:
        if _WAKE is not None:
            _WAKE.clear()       # before the pass: whatever calls wake() from here on is seen by the next sleep
        try:
            cfg = _cau_hinh()
            # Có bot trực thì đọc dù công tắc Ghi hội thoại tắt: bot không đọc thì không trả lời được.
            bat_ids = {k for k, v in cfg.items() if v} | set(_BOTS)
            conns = _ket_noi() if bat_ids else []
            wait = _loop_wait([], set())        # the answer if this pass dies half way: nothing to read, sleep till woken
            if bat_ids:
                for conn in conns:
                    if _stop or conn["id"] not in bat_ids:
                        continue
                    tt = _TT.setdefault(conn["id"], {})
                    luc = time.time()
                    if luc < float(tt.get("nghi_toi") or 0):
                        continue
                    _start_label_turn(conn, tt, luc)
                    # Vòng có thể thức dày hơn NHIP (một tài khoản khác đang nóng): tài khoản chưa tới
                    # hạn thì để yên, khỏi tăng số lần gọi MCP của mọi tài khoản theo một cuộc chat.
                    if luc < float(tt.get("doc_toi") or 0):
                        continue
                    # Live push (2026-11-10): an account whose javis-zalo pushes is read when a wake-up is waiting
                    # and NOT otherwise. `take` comes before the read, so a wake-up that lands while the read runs
                    # is still pending afterwards.
                    woken = zalo_push.take(conn["id"])
                    if not woken and push_active(conn["id"]):
                        await _idle_turn(conn, tt, luc)
                        tt["doc_toi"] = luc + min(NHIP, _nhip_cua(conn["id"])) * 0.9
                        continue
                    try:
                        await doc_mot_lan(conn)
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        tt["loi"] = mo_ta_loi(f"{type(e).__name__}: {e}")
                        tt["nghi_toi"] = time.time() + NHIP_LOI
                        print(f"[zalo-personal {conn.get('label')}] {tt['loi']}", file=sys.stderr)
                    else:
                        _nhan_loi_moi(conn)
                        # On a worker thread (2026-11-09): up to HISTORY_READ_MAX bytes of the history file read, every
                        # line JSON-parsed and missed messages written to SQLite. On the loop it froze every request
                        # for 1.19 s on the owner's VPS (/health/loop: _parse_lines < watch_history < _history_turn).
                        await asyncio.to_thread(_history_turn, conn, tt)
                        _start_alias_turn(conn, tt)
                        _start_missing_name_turn(conn, tt, time.time())
                    _soi_tranh_phien(conn)
                    # Hạn sớm hơn một nhịp chút ít: vòng ngủ đúng một nhịp thì lần thức sau chắc chắn đã tới hạn.
                    # A wake-up that arrived during this read: read again on the next pass, no wait. The interval
                    # never goes past NHIP, so an account that pushed and then lost its process is looked at again
                    # within one tick (`push_active` is false then, and the read restarts javis-zalo).
                    tt["doc_toi"] = 0 if zalo_push.pending(conn["id"]) else luc + min(NHIP, _nhip_cua(conn["id"])) * 0.9
            wait = _loop_wait(conns, bat_ids)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[zalo-personal vòng] {type(e).__name__}: {e}", file=sys.stderr)
            wait = NHIP         # a pass that broke is tried again on the old tick, never left asleep
        try:
            await _sleep_or_wake(wait)
        except asyncio.CancelledError:
            raise
    print("[zalo-personal] vòng đọc dừng", file=sys.stderr)


# ============================================================
# Live push: read when javis-zalo says a message arrived (2026-11-10, see zalo_push.py)
# ============================================================
_WAKE: Optional[asyncio.Event] = None       # set by a wake-up, waited on by the loop between two passes
_LOOP: Optional[asyncio.AbstractEventLoop] = None       # the event loop the read loop runs on (set in `start`)


def wake() -> None:
    """Make the read loop run a pass now. Safe from any thread and before the loop exists.

    With live push the loop does not tick while there is nothing to do, so everything that gives it something to do
    calls this: a wake-up from javis-zalo, a javis-zalo process that exited, a turn put on hold, a bot that took or
    left its post, an account switched on, a connection saved on the Apps page."""
    ev, loop = _WAKE, _LOOP
    if ev is None or loop is None:
        return
    try:
        if asyncio.get_running_loop() is loop:
            ev.set()
            return
    except RuntimeError:
        pass
    try:
        loop.call_soon_threadsafe(ev.set)
    except RuntimeError:        # that loop is closed: nothing is waiting
        pass


def _on_mcp_exit(key: Any) -> None:
    """A stdio MCP process ended (mcp_client.STDIO_EXIT_LISTENERS). When it is one of our accounts, read it now: the
    read starts javis-zalo again and picks up what Zalo replays, instead of waiting for anything."""
    cid = str(key or "")
    if cid and (cid in _TT or cid in _BOTS):
        _TT.setdefault(cid, {})["doc_toi"] = 0
        wake()


def _loop_wait(conns: List[dict], on_ids: set, now: Optional[float] = None) -> Optional[float]:
    """How long the loop may sleep after a pass; None = until `wake()`.

    An account whose javis-zalo pushes needs no tick at all: a message, a dead process and a config change each wake
    the loop. It gets a short tick only WHILE a turn of its own is on hold (released by time, not by an event) or a
    history check is queued. An account that does not push (older javis-zalo, process not started yet) keeps the
    timer it always had, and a failed account is retried when its rest ends."""
    now = time.time() if now is None else float(now)
    waits: List[float] = []
    for conn in conns:
        cid = conn["id"]
        if cid not in on_ids:
            continue
        tt = _TT.get(cid) or {}
        rest = float(tt.get("nghi_toi") or 0)
        if rest <= now:
            waits += _label_wait(tt, now)
        if rest > now:
            waits.append(rest - now)
        elif zalo_push.pending(cid):
            return 0.0
        elif not push_active(cid):
            waits.append(float(_nhip_cua(cid)))
        elif any(k[0] == cid for k in _GOM):
            waits.append(float(NHIP_NHANH))
        elif any(k[0] == cid for k in _CHO_CHU) or tt.get("history_pending"):
            waits.append(float(NHIP))
        else:
            # Names changed on Zalo (aliases, group names) come back even while nobody writes (2026-11-27).
            # Never before the account's own next turn (`doc_toi`): a due beat must not spin the loop until then.
            for key in ("alias_due", "missing_name_due"):
                if tt.get(key):
                    waits.append(max(1.0, max(float(tt[key]), float(tt.get("doc_toi") or 0)) - now))
    return min(waits) if waits else None


def push_active(conn_id: str) -> bool:
    """This account's javis-zalo pushes: a wake-up came from the MCP session that is alive right now. False for an
    older javis-zalo, a process that died (the next pass reads, which restarts it), or with live push switched off."""
    try:
        import mcp_client
        cid = str(conn_id or "")
        if not mcp_client.pool.session_pid(cid):
            return False
        return zalo_push.active(cid, int(mcp_client.pool.epoch({"key": cid}) or 0))
    except Exception:       # noqa: BLE001 - unsure means "read on the timer", the behavior before live push
        return False


def on_push(conn_id: str, body: dict) -> dict:
    """A wake-up from javis-zalo for one connection (POST /zalo/push, checked there). Marks the account as due and
    wakes the loop. Returns {"ok", "known"}; an unknown or disabled connection is answered ok so javis-zalo stops
    retrying, and nothing is recorded for it."""
    cid = str(conn_id or "").strip()
    conn = ket_noi_theo_id(cid) if cid else None
    if conn is None:
        return {"ok": True, "known": False}
    zalo_push.note(cid, body, _epoch(conn))
    _TT.setdefault(cid, {})["doc_toi"] = 0
    wake()
    return {"ok": True, "known": True}


async def _sleep_or_wake(seconds: Optional[float]) -> None:
    """Sleep `seconds`, or until `wake()`; None = until `wake()` only. The pass that just ended cleared the event at
    its START, so a `wake()` that came while it ran is still set here and the wait returns at once: nothing that
    happens during a pass is lost."""
    global _WAKE
    if _WAKE is None:
        _WAKE = asyncio.Event()
    if seconds is None:
        await _WAKE.wait()
        return
    try:
        await asyncio.wait_for(_WAKE.wait(), timeout=max(0.05, float(seconds)))
    except asyncio.TimeoutError:
        pass


async def _idle_turn(conn: dict, tt: dict, now: float) -> None:
    """One pass over a pushing account with no wake-up waiting: everything a read used to do on the side, without
    calling javis-zalo. No wake-up since the last read means no message since then, which is what releasing a held
    turn needs to know (a customer who stopped typing, an owner who did not answer by hand)."""
    cid = conn["id"]
    try:
        xa_hang_cho(cid, now)
        xa_cho_chu(cid, now)
        if tt.get("history_pending"):
            await asyncio.to_thread(_history_turn, conn, tt)
        _start_missing_name_turn(conn, tt, now)
        if now >= float(tt.get("alias_due") or 0) and tt.get("alias_due"):
            await _nap_ten(conn, tt)        # group names, on the same quiet beat (TEN_TTL keeps it to one call)
        _start_alias_turn(conn, tt, now)
        _soi_tranh_phien(conn)
    except asyncio.CancelledError:
        raise
    except Exception as e:      # noqa: BLE001
        print(f"[zalo-personal {conn.get('label')}] idle pass: {type(e).__name__}: {e}", file=sys.stderr)


# ============================================================
# Another session evicting ours (0.283.0)
# ============================================================
# Zalo keeps ONE live socket per account. When a second session of the same account is up (an `mcp start` an earlier
# server lifetime left behind, Zalo Web of this nick in a browser, another Javis or Claude client), ours is evicted
# right after every re-login and javis-zalo backs off up to five minutes. Reading still "works" (the buffer answers),
# so the bot card stayed green while the bot heard only the few seconds after each reconnect (field report
# 22/10/2026, Javis Vũ: three hours of tags in two groups unanswered). javis-zalo prints each close as
# "Connection closed (code: N). Re-login in Ss... (reconnect #R, rapid #K)"; K counts closes that came before the
# connection was stable, so K >= THRASH_RAPID means a rival.
THRASH_RAPID = 3
THRASH_SHOW_S = 900          # the bot card says "evicted" this long after the last rapid close
THRASH_BELL_GAP_S = 6 * 3600
_THRASH_RE = re.compile(r"reconnect #(\d+), rapid #(\d+)")
_THRASH_SEEN: Dict[str, tuple] = {}      # conn_id -> (session pid, last reconnect number handled)


def thrash_of(lines: List[str]) -> Optional[tuple]:
    """(reconnect number, rapid count) of the latest close line in a javis-zalo stderr tail, None when there is none."""
    for line in reversed(lines or []):
        m = _THRASH_RE.search(str(line))
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def _soi_tranh_phien(conn: dict) -> None:
    """After each read: a new rapid close in this connection's MCP log means another session holds the account. Kill
    any other `mcp start` on the same HOME (this machine), mark the bot card, ring the owner (once per 6 hours)."""
    try:
        import mcp_client
        import mcp_orphans
        cid = str(conn.get("id") or "")
        pid = mcp_client.pool.session_pid(cid)
        th = thrash_of(mcp_client.pool.stderr_lines(cid)) if pid else None
        if not th:
            return
        seen_pid, seen_n = _THRASH_SEEN.get(cid, (0, 0))
        if (pid, th[0]) == (seen_pid, seen_n) or (pid == seen_pid and th[0] < seen_n):
            return
        _THRASH_SEEN[cid] = (pid, th[0])
        if th[1] < THRASH_RAPID:
            return
        tt = _TT.setdefault(cid, {})
        tt["tranh_phien"] = time.time()
        home = str(((conn.get("env") or {}).get("HOME")) or "")
        killed = mcp_orphans.reap_same_home(home, keep_pgids=(pid,)) if home else []
        print(f"[zalo-personal {conn.get('label')}] another session keeps evicting this one "
              f"(reconnect #{th[0]}, rapid #{th[1]}); killed {len(killed)} local copy(ies)", file=sys.stderr)
        # 0.402.0: the last notice time is kept in the inbox store too, so a restart does not ring again at once.
        if not tt.get("tranh_phien_bao"):
            try:
                tt["tranh_phien_bao"] = float(conversations.doc_trang_thai(f"zalo_thrash_bell:{cid}", "0") or 0)
            except (TypeError, ValueError):
                tt["tranh_phien_bao"] = 0.0
        if NOTIFY_OWNER is None or time.time() - float(tt.get("tranh_phien_bao") or 0) < THRASH_BELL_GAP_S:
            return
        tt["tranh_phien_bao"] = time.time()
        conversations.ghi_trang_thai(f"zalo_thrash_bell:{cid}", str(tt["tranh_phien_bao"]))
        tk = conn.get("label") or "Zalo"
        don = (localefmt.chu(f" Javis đã tắt {len(killed)} bản Zalo cũ còn chạy trên máy này.",
                             f" Javis stopped {len(killed)} old Zalo copy(ies) still running on this machine.")
               if killed else "")
        cau = localefmt.chu(
            f"Zalo ({tk}) đang bị một phiên khác của cùng nick giành kết nối: bot chỉ nghe được tin vài giây sau mỗi lần "
            f"nối lại, tin tag và tin nhắn riêng ở giữa bị lỡ.{don} Nếu vẫn tiếp diễn: đóng Zalo Web (chat.zalo.me) của "
            "nick này trên mọi trình duyệt, tắt Javis hoặc Claude khác đang dùng cùng nick, rồi bấm Kiểm tra ở trang "
            "Ứng dụng.",
            f"Zalo ({tk}) is being evicted by another session of the same account: the bot only hears messages for a few "
            f"seconds after each reconnect, and tags and private messages in between are missed.{don} If it goes on: "
            "close Zalo Web (chat.zalo.me) for this account in every browser, stop any other Javis or Claude client "
            "using it, then click Check on the Apps page.")
        loop = asyncio.get_running_loop()
        t = loop.create_task(NOTIFY_OWNER("", cau, kind="system", label="Zalo", source="zalo"))
        _VIEC.add(t)
        t.add_done_callback(_VIEC.discard)
    except Exception as e:      # noqa: BLE001 - the watch must never cost a read
        print(f"[zalo-personal {conn.get('label')}] thrash watch: {type(e).__name__}: {e}", file=sys.stderr)


def evicted_recently(conn_id: str) -> bool:
    """Another session evicted this connection within `THRASH_SHOW_S` (see `_soi_tranh_phien`)."""
    return time.time() - float((_TT.get(str(conn_id or "")) or {}).get("tranh_phien") or 0) < THRASH_SHOW_S


def _nhan_loi_moi(conn: dict) -> None:
    """Friend-request intake (0.172.0, see `zalo_friend_intake`): start a round in its own task when one is due.
    Never awaited here: a slow Zalo must not pause reading, the customer-wait flush or the owner-silence flush."""
    try:
        import zalo_friend_intake as fi
        fi.start_round(conn)
    except Exception as e:      # noqa: BLE001
        print(f"[zalo-personal {conn.get('label')}] friend intake: {type(e).__name__}: {e}", file=sys.stderr)


def start() -> bool:
    """Bật vòng đọc nếu chưa chạy. Không có tài khoản nào được bật thì vòng vẫn chạy nhẹ (chỉ
    đọc cấu hình mỗi nhịp) để bật từ giao diện là có tác dụng ngay, không cần khởi động lại."""
    global _task, _stop
    if _task and not _task.done():
        return True
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return False
    _stop = False
    global _WAKE, _LOOP
    _WAKE = asyncio.Event()     # a fresh one per loop lifetime: an Event belongs to the event loop that first waits on it
    _LOOP = loop
    _listen_for_wake_sources()
    _task = loop.create_task(_vong())
    return True


def _listen_for_wake_sources() -> None:
    """Ask the two modules that change things behind the loop's back to call it: a stdio MCP process that ends, and a
    connection saved on the Apps page. Registered once; each is a plain list of callables there."""
    try:
        import mcp_client
        if _on_mcp_exit not in mcp_client.STDIO_EXIT_LISTENERS:
            mcp_client.STDIO_EXIT_LISTENERS.append(_on_mcp_exit)
    except Exception as e:      # noqa: BLE001
        print(f"[zalo-personal] exit listener not set: {type(e).__name__}: {e}", file=sys.stderr)
    if sync_labels_soon not in conversations.TAG_LISTENERS:
        conversations.TAG_LISTENERS.append(sync_labels_soon)
    try:
        import mcp_store
        if wake not in mcp_store.ON_SAVE:
            mcp_store.ON_SAVE.append(wake)
    except Exception as e:      # noqa: BLE001
        print(f"[zalo-personal] connection listener not set: {type(e).__name__}: {e}", file=sys.stderr)


def stop() -> None:
    global _task, _stop
    _stop = True
    if _task and not _task.done():
        _task.cancel()
    _task = None
    for state in _TT.values():
        for key in ("missing_name_task", "label_task"):
            task = state.pop(key, None)
            if task is not None:
                task.cancel()
    try:
        import zalo_friend_intake
        zalo_friend_intake.cancel_all()
    except Exception:       # noqa: BLE001
        pass


def trang_thai() -> dict:
    return {"dang_chay": bool(_task and not _task.done()), "nhip": NHIP, "nhip_nhanh": NHIP_NHANH,
            "cho_khach_im": CHO_KHACH_IM, "cho_chu_tra_loi": CHO_CHU_TRA_LOI, "tai_khoan": tai_khoan()}


# ============================================================
# Bot trả lời (0.64.80)
# ============================================================
# Vòng đọc ở trên là NGUỒN tin duy nhất của tài khoản này (một con trỏ cursor, không được có
# hai người đọc). Bot chuyên trách không tự đọc mà đăng ký ở đây; tin khách mới ghi xong thì
# được đưa cho nó. Các rào để bot không nhắn bậy dưới tên chủ nằm ở `channels.zalo_personal.
# Transport.xu_ly` và ở hằng số dưới.
TUOI_TOI_DA = 180       # only the initial buffer, events without a stable id, and non-message events
REPLAY_MAX_AGE = 3600   # reconnect while a bot is on duty, never answer yesterday's questions
REPLAY_MAX = 100        # newest delayed messages per account, across read pages
TAY_IM = 600            # giây bot im sau khi chủ TỰ TAY nhắn cuộc chat đó (chủ đang nói chuyện rồi)
ECHO_TTL = 900          # giây nhớ câu bot vừa gửi để nhận ra tiếng vọng của nó ở vòng đọc
TIENG_VONG_TOI_THIEU = 25   # tin của KHÁCH phải dài ít nhất chừng này chữ mới bị coi là tiếng vọng (xem doc_mot_lan)
NHUONG_GIAY = 20        # giây bot chờ trước khi tự trả lời tin nhóm không ai gọi tên (chế độ Tự
                        # đánh giá): nếu trong lúc đó có người nhắn tay bằng nick này thì nhường

_BOTS: Dict[str, Any] = {}          # conn_id -> Transport đang trực
_DA_GUI: Dict[tuple, list] = {}     # (conn_id, thread) -> [(ts, chữ đã chuẩn hoá)]
_DA_GUI_ANH: Dict[tuple, list] = {}  # (conn_id, thread) -> [ts mỗi ảnh bot vừa gửi] (xem ghi_da_gui_anh)
_LINK_ECHOES: Dict[tuple, list] = {}  # (conn_id, thread) -> [(ts, link)] cards the bot sent (remember_link_echo)
_TAY: Dict[tuple, float] = {}       # (conn_id, thread) -> giờ tin chủ tự nhắn gần nhất
# Ảnh khách gửi trong CHAT RIÊNG (nhớ cho các lượt chữ ngay sau, xem `Transport.xu_ly`). Ca thật 15/10/2026: giáo viên gửi
# ảnh bài làm rồi nhắn "check xem đúng chưa", bot hỏi danh tính; trả lời xong thì ảnh đã ở tin trước nên bot nói "chưa đọc
# được ảnh", và ảnh gửi lại KHÔNG kèm chữ thì bị bỏ hẳn. Nhóm có cơ chế riêng (`_nho_anh_tron`, bộ phán xử).
ANH_RIENG_GIAY = 600    # giây một ảnh chat riêng còn được kèm vào các lượt chữ sau
_ANH_RIENG: Dict[tuple, tuple] = {}  # (conn_id, thread) -> (giờ, link ảnh) ảnh gần nhất khách gửi


def nho_anh_rieng(conn_id: str, thread: str, url: str, now: Optional[float] = None) -> None:
    if url:
        _ANH_RIENG[(str(conn_id), str(thread))] = (time.time() if now is None else now, url)
        if len(_ANH_RIENG) > 500:
            for k in list(_ANH_RIENG)[:250]:
                _ANH_RIENG.pop(k, None)


_VIDEO_RIENG: Dict[tuple, tuple] = {}  # (conn_id, thread) -> (time, link, message id) of the customer's latest video


def remember_private_video(conn_id: str, thread: str, url: str, msg_id: str = "", now: Optional[float] = None) -> None:
    """A private chat's latest video (0.433.0), shown again with the customer's next messages for `ANH_RIENG_GIAY`,
    like a photo: "anh xem hỗ trợ em với" right after a video is about that video. Frames are cached per link, so
    this costs no second download."""
    if url:
        _VIDEO_RIENG[(str(conn_id), str(thread))] = (time.time() if now is None else now, url, str(msg_id or ""))
        if len(_VIDEO_RIENG) > 500:
            for k in list(_VIDEO_RIENG)[:250]:
                _VIDEO_RIENG.pop(k, None)


def recent_private_video(conn_id: str, thread: str, now: Optional[float] = None) -> tuple:
    """(time, link, message id) of the customer's latest video in this private chat within `ANH_RIENG_GIAY`, else ()."""
    v = _VIDEO_RIENG.get((str(conn_id), str(thread)))
    if not v:
        return ()
    if (time.time() if now is None else now) - v[0] > ANH_RIENG_GIAY:
        _VIDEO_RIENG.pop((str(conn_id), str(thread)), None)
        return ()
    return v


def anh_rieng_gan_day(conn_id: str, thread: str, now: Optional[float] = None) -> tuple:
    """(giờ, link) của ảnh khách gửi gần nhất trong chat riêng này nếu còn trong `ANH_RIENG_GIAY`, không thì ()."""
    v = _ANH_RIENG.get((str(conn_id), str(thread)))
    if not v:
        return ()
    if (time.time() if now is None else now) - v[0] > ANH_RIENG_GIAY:
        _ANH_RIENG.pop((str(conn_id), str(thread)), None)
        return ()
    return v
_VIEC: set = set()                  # giữ tham chiếu task đang chạy, kẻo bị thu gom giữa chừng
_GOM: Dict[tuple, dict] = {}        # (conn_id, thread) -> {"evs": [...], "cuoi": ts}: chat riêng đang chờ khách nhắn xong
_NONG: Dict[str, float] = {}        # conn_id -> giờ thấy tin khách chat riêng gần nhất (đọc dày, xem `_nhip_cua`)
_SEQ: Dict[tuple, int] = {}         # (conn_id, thread) -> số tin khách chat riêng CÓ CHỮ đã thấy (xem "Câu trả lời đã cũ");
                                    # (conn_id, group, sender) -> the same per group member (issue #2372)
_BO_DO: Dict[tuple, dict] = {}      # same keys -> {"texts": [...], "n": số lần bỏ, "luc": giờ}: tin khách của câu trả lời đã bỏ
_ID_MINH: Dict[str, dict] = {}      # conn_id -> {"uid", "ten"} của CHÍNH nick này, học từ tin của nó

# The Zalo connection can restart without replaying an own message. Retain only
# a previously verified self UID, not the bot name or any guessed mention target.
_SELF_ID_PATH = cfgmod.STATE_DIR / "zalo-personal-self-ids.json"
_SELF_ID_TTL = 30 * 86400


def _self_ids() -> dict:
    try:
        if _SELF_ID_PATH.stat().st_size > 65536:
            return {}
        data = json.loads(_SELF_ID_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _cached_self_uid(conn_id: str) -> str:
    entry = _self_ids().get(str(conn_id))
    if not isinstance(entry, dict):
        return ""
    uid = str(entry.get("uid") or "")
    stamp = entry.get("ts")
    if (not re.fullmatch(r"[0-9]{4,30}", uid) or not isinstance(stamp, (int, float))
            or not 0 <= time.time() - stamp <= _SELF_ID_TTL):
        return ""
    return uid


def _save_self_uid(conn_id: str, uid: str) -> None:
    """Persist a Zalo ID only after a real outgoing group echo confirms it."""
    if uid and not re.fullmatch(r"[0-9]{4,30}", uid):
        return
    data = _self_ids()
    if uid:
        old = data.get(str(conn_id))
        stamp = old.get("ts") if isinstance(old, dict) else None
        if (isinstance(stamp, (int, float)) and old.get("uid") == uid
                and 0 <= time.time() - stamp < 86400):
            return
        data[str(conn_id)] = {"uid": uid, "ts": time.time()}
    else:
        data.pop(str(conn_id), None)
    tmp = ""
    try:
        _SELF_ID_PATH.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".zalo-self-", dir=str(_SELF_ID_PATH.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out)
        os.replace(tmp, _SELF_ID_PATH)
    except OSError:
        pass  # A read-only state directory must not stop the Zalo message loop.
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            except OSError:
                pass


def _registry_self(conn_id: str) -> tuple:
    """(uid, display name) of the account this connection is signed in as, from the CLI's own `accounts.json` in the
    connection's session folder; ("", "") unless that folder holds exactly one account.

    Issue #2287: the identity learned from the account's own echoes is empty after a restart, and stays empty for a
    bot that has not yet spoken in a group, so a real tag of the bot read as a tag of someone else. The session
    folder records who signed in there, which is not a guess. A connection with no folder of its own (the user's
    home, possibly with several accounts) is not used."""
    try:
        import zalo_cli
        import zalo_login
        home = zalo_cli.home_of(ket_noi_theo_id(conn_id))
        reg = zalo_login._registry(home) if home else {}
    except Exception as e:  # noqa: BLE001 - an unreadable registry only means: unknown, as before
        print(f"[zalo-personal {conn_id}] own account registry: {type(e).__name__}: {e}", file=sys.stderr)
        return "", ""
    if len(reg) != 1:
        return "", ""
    uid, name = next(iter(reg.items()))
    return (uid, name) if re.fullmatch(r"[0-9]{4,30}", uid) else ("", "")


def _hoc_danh_tinh(conn_id: str, msg: dict) -> None:
    """Nhớ id + tên Zalo của CHÍNH nick này từ một tin nó gửi. Cần để biết một tin trong nhóm có
    tag mình không (`mentions` chỉ có id, tag trong chữ chỉ có tên hiển thị). Tài liệu của MCP
    không nói id của tài khoản đăng nhập nằm ở đâu, nên học từ tin đã có thay vì đoán.

    Id học sai còn tệ hơn không có id: `Transport.xu_ly` bỏ qua mọi tin mang id đó, nên nếu ở chat
    riêng `from` của tin mình gửi lại là id NGƯỜI KIA thì cả khách đó bị bỏ rơi. Hai lớp phòng:
    id trùng id cuộc chat thì không phải của mình, và chỉ tin id khi MỌI tin của nick đều cho
    đúng một giá trị (đổi qua đổi lại nghĩa là cờ "của mình" đang không đáng tin).
    """
    uid = str(_lay(msg, "from", "senderId", "sender_id", "uidFrom", mac_dinh="") or "").strip()
    thread = str(_lay(msg, "threadId", "thread_id", "chatId", mac_dinh="") or "").strip()
    ten = str(_lay(msg, "senderName", "sender_name", "fromName", "dName", mac_dinh="") or "").strip()
    cu = _ID_MINH.setdefault(str(conn_id), {})
    if uid and uid != thread:
        thay = cu.setdefault("_da_thay", set())
        thay.add(uid)
        cu["uid"] = uid if len(thay) == 1 else ""
        # Private-chat echoes can report the other person's ID as self. Cache
        # only a numeric self ID observed in a group, with Zalo's isSelf flag.
        if msg.get("isSelf") is True and str(msg.get("threadType") or "") in ("1", "group"):
            _save_self_uid(conn_id, cu["uid"])
    if ten:
        cu["ten"] = ten


def _chuan_ten(s: Any) -> str:
    import chatbot_grounding
    return " ".join(chatbot_grounding._bo_dau(str(s or "")).lower().split())


def _ds(v: Any) -> list:
    return list(v) if isinstance(v, (list, tuple)) else ([] if v in (None, "") else [v])


def nhan_dien_goi(conn_id: str, ev: dict, ten_khac=()) -> tuple:
    """(được tag, được reply) của một tin nhóm, theo nick `conn_id`.

    Ba đường, vì khuôn dữ liệu của `zalo_get_messages` chưa được kiểm trên nhóm thật và ví dụ của
    MCP chỉ có `mentions`/`replyTo` ở `zalo_get_history`:
      - "@Tên" trong chữ, với tên là nhãn kết nối và tên hiển thị học được của nick;
      - `mentions` chứa id của nick (chuỗi hoặc object có uid);
      - `replyTo` trỏ về tin của nick (theo id hoặc theo tên người gửi).
    KHÔNG dùng tên Agent/bot: "@Lan" trong nhóm thường là một thành viên tên Lan.
    Không nhận ra thì cùng lắm chế độ Tự đánh giá vẫn bắt được câu hỏi thuộc tài liệu.
    """
    minh = _ID_MINH.get(str(conn_id)) or {}
    # A restart clears _ID_MINH. Recover a recently verified self identity
    # without trusting arbitrary @Name text or treating other people's tags as ours.
    if not minh.get("uid") and not minh.get("_da_thay"):
        cached = _cached_self_uid(conn_id)
        if cached:
            minh = _ID_MINH.setdefault(str(conn_id), {})
            minh["uid"] = cached
            minh["_da_thay"] = {cached}
    if not minh.get("uid"):
        # Still unknown (no echo yet, cache expired) or the echoes disagree: the session folder's own record decides,
        # and in a disagreement only when it names one of the ids the echoes showed.
        r_uid, r_name = _registry_self(conn_id)
        seen = minh.get("_da_thay") or set()
        if r_uid and (not seen or r_uid in seen):
            minh = _ID_MINH.setdefault(str(conn_id), {})
            minh["uid"] = r_uid
            minh.setdefault("_da_thay", set()).add(r_uid)
            if r_name and not minh.get("ten"):
                minh["ten"] = r_name
    uid = str(minh.get("uid") or "").strip()
    ten = {_chuan_ten(x) for x in (list(ten_khac or ()) + [minh.get("ten")]) if x}
    ten.discard("")
    md = ev.get("metadata") or {}
    text_n = _chuan_ten(ev.get("text"))
    tag = any(re.search(r"@" + re.escape(t) + r"(?!\w)", text_n) for t in ten)
    if not tag and uid:
        for m in _ds(md.get("mentions")):
            x = (_lay(m, "uid", "id", "userId", mac_dinh="") if isinstance(m, dict) else m)
            if str(x).strip() == uid:
                tag = True
                break
    rep = False
    rt = md.get("replyTo")
    if isinstance(rt, dict):
        if uid and any(str(rt.get(k) or "").strip() == uid
                       for k in ("uid", "uidFrom", "senderId", "from", "idTo", "userId")):
            rep = True
        else:
            nguoi = _chuan_ten(_lay(rt, "senderName", "dName", "name", "fromName", mac_dinh=""))
            rep = bool(nguoi) and nguoi in ten
    return tag, rep


def _link_trong_quote(rt: dict) -> str:
    """A photo link the quote itself carries, or "". javis-zalo 1.4 gives `replyTo` only {senderId, senderName, text,
    msgId}; for a quoted photo Zalo may put the photo's serialized payload in `text` ({"href": ..., "thumb": ...}).
    Plain text is NOT read as a link: a quoted chat line that happens to hold a URL is not a photo."""
    for k in ("imageUrl", "image_url", "mediaUrl"):
        v = str(rt.get(k) or "").strip()
        if v.startswith("https://"):
            return v
    cands = [rt.get("attachment"), rt.get("attach"), rt.get("text")]
    for c in cands:
        if isinstance(c, str) and c.strip().startswith("{"):
            try:
                c = json.loads(c)
            except ValueError:
                continue
        if isinstance(c, dict):
            for k in ("url", "href", "hdUrl", "normalUrl", "thumb"):
                v = str(c.get(k) or "").strip()
                if v.startswith("https://"):
                    return v
    return ""


def anh_duoc_quote(conn_id: str, thread: str, md: dict) -> str:
    """Link of the photo a message QUOTES (replies to), or "" (0.141.0).

    Field report 2026-10-14: in a group someone quoted a product photo and tagged the bot to look at it; the bot only
    got the text and said it could not see the photo, so the owner's workaround was "send the photo, then tag the bot
    within 3 minutes". The quote carries the photo's message id (`replyTo.msgId`, Zalo's global id, the same id the
    photo was stored under when Javis read it), so the stored photo message gives the link. A link inside the quote
    payload is the fallback, for a photo sent before Javis started reading this account."""
    rt = (md or {}).get("replyTo")
    if not isinstance(rt, dict):
        return ""
    mid = str(_lay(rt, "msgId", "globalMsgId", "id", mac_dinh="") or "").strip()
    if mid:
        goc = conversations.tin_theo_id(KENH, str(conn_id), str(thread), mid)
        url = str((goc.get("metadata") or {}).get("image_url") or "").strip() if goc.get("message_type") == "image" else ""
        if url.startswith("https://"):
            return url
    return _link_trong_quote(rt)


# Files in a group (0.336.0). Owner report 2026-10-26: someone sent a PDF to a group, then tagged the bot to read it, and
# the bot answered it could not read PDFs: a file nobody addressed to the bot is never downloaded, so the tag that came
# next had no file. Same idea as bare photos (`_nho_anh_tron`): the file is remembered (only its Zalo link, nothing is
# downloaded) and handed to the sender's next message that calls the bot; a message that QUOTES a file gets that file.
BARE_FILE_TTL = 600         # seconds a bare group file waits for its sender to call the bot
BARE_FILE_MAX = 3           # files kept per sender (the newest)
_BARE_FILES: Dict[tuple, list] = {}     # (account, chat, sender) -> [(time, attachment)]


def remember_bare_file(conn_id: str, thread: str, sender: str, att, ts: Optional[float] = None) -> None:
    if not sender or not isinstance(att, dict) or not str(att.get("url") or "").startswith("https://"):
        return
    now = time.time()
    key = (str(conn_id), str(thread), str(sender))
    items = [x for x in _BARE_FILES.get(key, []) if now - x[0] < BARE_FILE_TTL]
    items.append((float(ts or now), dict(att)))
    _BARE_FILES[key] = items[-BARE_FILE_MAX:]
    if len(_BARE_FILES) > 500:
        for k in list(_BARE_FILES)[:250]:
            _BARE_FILES.pop(k, None)


def take_bare_files(conn_id: str, thread: str, sender: str, now: Optional[float] = None) -> list:
    """The sender's recent bare files in this group, oldest first, used up (a later call does not get them again)."""
    now = time.time() if now is None else now
    items = _BARE_FILES.pop((str(conn_id), str(thread), str(sender)), [])
    return [att for t, att in items if now - t < BARE_FILE_TTL]


# Issue #2094: a file sent to the group before the bot was called still reaches the call when it came from someone else,
# after BARE_FILE_TTL, or before a restart: the bot already sees its name in the group context, so the newest files of
# the group's stored messages (the same window as that context) are fetched. Each file is handed to the bot once.
HISTORY_FILE_MESSAGES = 30      # messages looked back through: the group context the bot is shown (`ngu_canh_nhom`)
HISTORY_FILE_TTL = 3600         # seconds; an older file is only read when a message quotes it
_FILES_GIVEN: Dict[tuple, list] = {}     # (account, chat) -> links of files already handed to the bot


def mark_files_given(conn_id: str, thread: str, files: list) -> None:
    key = (str(conn_id), str(thread))
    links = _FILES_GIVEN.get(key, []) + [str(a.get("url") or "") for a in files if isinstance(a, dict)]
    _FILES_GIVEN[key] = links[-100:]
    if len(_FILES_GIVEN) > 500:
        for k in list(_FILES_GIVEN)[:250]:
            _FILES_GIVEN.pop(k, None)


# A call reaches back into the group's history for files only when it talks about one: an unrelated "@bot what time do
# you open?" should not download other members' files into its turn (cost, a skewed answer, a planted file).
_ASKS_FILE = re.compile(r"(?<!\w)(file|tệp|tep|tài liệu|tai lieu|pdf|docx?|word|excel|xlsx?|csv|pptx?|slide|"
                        r"hợp đồng|hop dong|báo giá|bao gia|văn bản|van ban|đính kèm|dinh kem|attachment|document)(?!\w)",
                        re.I)


def asks_for_file(text: str) -> bool:
    """True when a call's words point at a file or document (see `_ASKS_FILE`)."""
    return bool(_ASKS_FILE.search(str(text or "")))


def recent_group_files(conn_id: str, thread: str, message_id: str = "", now: Optional[float] = None) -> list:
    """Files people sent to this group shortly before message `message_id`, oldest first, not handed to the bot yet."""
    now = time.time() if now is None else now
    given = set(_FILES_GIVEN.get((str(conn_id), str(thread)), []))
    out = []
    for r in conversations.tin_gan_day(KENH, str(conn_id), str(thread), HISTORY_FILE_MESSAGES + 1):
        if (r.get("message_type") != "file" or r.get("sender_type") not in ("customer", "human")
                or (message_id and str(r.get("external_message_id") or "") == str(message_id))
                or now - float(r.get("created_at") or 0) > HISTORY_FILE_TTL):
            continue
        att = conversations._loads(r.get("metadata_json"), {}).get("attachment")
        url = str((att or {}).get("url") or "") if isinstance(att, dict) else ""
        if url.startswith("https://") and url not in given:
            given.add(url)
            out.append(dict(att))
    return out[-BARE_FILE_MAX:]


def quoted_file(conn_id: str, thread: str, md: dict) -> list:
    """The file a message QUOTES (replies to), from the inbox row of that message: `[attachment]` or []."""
    rt = (md or {}).get("replyTo")
    if not isinstance(rt, dict):
        return []
    mid = str(_lay(rt, "msgId", "globalMsgId", "id", mac_dinh="") or "").strip()
    if not mid:
        return []
    goc = conversations.tin_theo_id(KENH, str(conn_id), str(thread), mid)
    att = (goc.get("metadata") or {}).get("attachment") if goc.get("message_type") == "file" else None
    return [dict(att)] if isinstance(att, dict) and str(att.get("url") or "").startswith("https://") else []


def dang_ky_bot(conn_id: str, tb: Any) -> None:
    _BOTS[str(conn_id)] = tb
    _TT.setdefault(str(conn_id), {})["bot_since"] = time.time()
    wake()
    start()


def huy_dang_ky_bot(conn_id: str, tb: Any = None) -> None:
    cid = str(conn_id)
    if tb is None or _BOTS.get(cid) is tb:
        _BOTS.pop(cid, None)
        _TT.get(cid, {}).pop("replay", None)
        _TT.get(cid, {}).pop("bot_since", None)
        # KHÔNG xoá tin đang gom ở đây: lưu cài đặt bot cũng đi qua đây (start_bot -> stop_bot rồi
        # đăng ký lại ngay), xoá là khách vừa nhắn trong mấy giây đó không được trả lời. Bot tắt hẳn
        # thì `xa_hang_cho` tự bỏ hàng chờ khi không còn bot trực, và tin quá `TUOI_TOI_DA` cũng bị
        # bỏ, nên bật lại sau đó không giao tin cũ.
        _NONG.pop(cid, None)
        wake()


def co_bot(conn_id: str) -> bool:
    return str(conn_id) in _BOTS


def _chuan(text: str) -> str:
    # Compared as Zalo shows it (0.413.0): a reply sent as "**85.000đ**" comes back as "85.000đ" with a bold style,
    # and must still be recognised as the bot's own echo, or the bot takes it for the owner and goes quiet.
    return " ".join(plain_text(str(text or "")).split())


# Zalo's own markup for a tag, e.g. `<a_mention href="zm://Profile/110413987_mention">@Minh</a_mention> Quý`.
# Field report 2026-10-19: a group reply reached Zalo with this markup as plain text, so the group saw code instead
# of a tag. The model copies it from messages that carry it, so it is stripped both ways: incoming (`chuan_hoa_tin`)
# and outgoing (`channels.zalo_personal.gui`), leaving "@Minh Quý" for the real tag (`--mention`) to find.
# Since 0.309.0 the stripping lives in `zalo_markup` (also used by the MCP pool for direct tool calls) and also
# removes broken fragments such as a leftover `href="zm://...">`.
from zalo_markup import plain_text, strip_mention_markup  # noqa: E402,F401


def ghi_da_gui(conn_id: str, thread: str, text: str) -> None:
    """Bot vừa gửi `text`: nhớ lại để vòng đọc nhận ra tiếng vọng của nó."""
    khoa = (str(conn_id), str(thread))
    now = time.time()
    ds = [x for x in _DA_GUI.get(khoa, []) if now - x[0] < ECHO_TTL]
    ds.append((now, _chuan(text)))
    _DA_GUI[khoa] = ds[-20:]
    if len(_DA_GUI) > 500:      # trần thô: thà quên một tiếng vọng còn hơn phình mãi
        for k in list(_DA_GUI)[:250]:
            _DA_GUI.pop(k, None)


def ghi_da_gui_anh(conn_id: str, thread: str, so: int = 1) -> None:
    """Bot is about to send `so` images: remember them so their echoes are not taken for the owner's hand.

    Since javis-zalo keeps the account's own messages in the live feed (flag `isSelf`), an image the bot sends comes
    back as an image "from the owner". It has no text to match, so without this the inbox shows it twice and the bot
    believes the owner just stepped in and goes quiet in that chat for TAY_IM seconds."""
    khoa = (str(conn_id), str(thread))
    now = time.time()
    ds = [x for x in _DA_GUI_ANH.get(khoa, []) if now - x < ECHO_TTL]
    ds.extend([now] * max(0, int(so or 0)))
    _DA_GUI_ANH[khoa] = ds[-20:]
    if len(_DA_GUI_ANH) > 500:
        for k in list(_DA_GUI_ANH)[:250]:
            _DA_GUI_ANH.pop(k, None)


_ECHO_IDS: Dict[tuple, float] = {}  # (account, chat, Zalo message id) -> when the live feed took it for an echo
ECHO_IDS_MAX = 5000


def _remember_echo_id(conn_id: str, thread: str, msg_id: str) -> None:
    """The live feed took this message for an echo of the bot. Remembered for the history catch-up, which sees the
    same message again ~90 s later: a long answer is one inbox row holding only its first part's id, so the id of a
    later part (or of an image the bot sent) is stored nowhere, and the catch-up wrote it as the owner typing by hand
    (field report #1734). Kept as long as the catch-up may still write a message (RECONCILE_WINDOW)."""
    if not msg_id:
        return
    now = time.time()
    _ECHO_IDS[(str(conn_id), str(thread), str(msg_id))] = now
    if len(_ECHO_IDS) > ECHO_IDS_MAX:
        for k in [k for k, at in _ECHO_IDS.items() if now - at >= RECONCILE_WINDOW]:
            _ECHO_IDS.pop(k, None)
        for k in list(_ECHO_IDS)[:max(0, len(_ECHO_IDS) - ECHO_IDS_MAX // 2)]:
            _ECHO_IDS.pop(k, None)      # still too many: the oldest go first (a dict keeps insertion order)


def _echo_id_seen(conn_id: str, thread: str, msg_id: str) -> bool:
    at = _ECHO_IDS.get((str(conn_id), str(thread), str(msg_id or "")))
    return at is not None and time.time() - at < RECONCILE_WINDOW


def attach_echo_id(conn_id: str, ev: dict) -> bool:
    """The echo of a message this account sent came back with Zalo's id: give the inbox row of that message the id
    (0.334.0, `conversations.own_messages_without_id`). A customer's reaction names the message by it. Matched like
    the echo itself (same text, or one starts with the other: a long answer goes out in parts). Every echo passes here,
    so its id is also remembered for the history catch-up (`_remember_echo_id`). Never raises."""
    msg_id = str((ev or {}).get("external_message_id") or "")
    if not msg_id:
        return False
    _remember_echo_id(conn_id, str(ev.get("external_chat_id") or ""), msg_id)
    echo = _chuan((ev or {}).get("text"))
    try:
        for row in conversations.own_messages_without_id(KENH, str(conn_id), str(ev.get("external_chat_id") or ""),
                                                         time.time() - ECHO_TTL):
            sent = _chuan(row.get("text"))
            if echo and sent and (echo == sent or sent.startswith(echo[:80]) or echo.startswith(sent[:80])):
                return conversations.set_message_id(int(row["id"]), msg_id)
    except Exception as e:      # noqa: BLE001 - worst case a reaction to this message reads "a message"
        print(f"[zalo-personal] attaching a message id failed: {type(e).__name__}", file=sys.stderr)
    return False


_BOT_REACTIONS: Dict[tuple, list] = {}     # (account, chat) -> [(time, target message id, reaction name, bot name)]


def remember_bot_reaction(conn_id: str, thread: str, target_msg_id: str, name: str, bot_name: str) -> None:
    """The bot is about to put a reaction: remember it, so its echo is filed as the bot's, not the owner's."""
    key = (str(conn_id), str(thread))
    now = time.time()
    items = [x for x in _BOT_REACTIONS.get(key, []) if now - x[0] < ECHO_TTL]
    items.append((now, str(target_msg_id), str(name or ""), str(bot_name or "")))
    _BOT_REACTIONS[key] = items[-20:]
    if len(_BOT_REACTIONS) > 500:
        for k in list(_BOT_REACTIONS)[:250]:
            _BOT_REACTIONS.pop(k, None)


def _bot_reaction_echo(conn_id: str, thread: str, reaction) -> Optional[str]:
    """The bot's name when this account's reaction is one the bot just put (used up), else None."""
    r = reaction if isinstance(reaction, dict) else {}
    key = (str(conn_id), str(thread))
    now = time.time()
    items = [x for x in _BOT_REACTIONS.get(key, []) if now - x[0] < ECHO_TTL]
    for i, (_, target, name, bot) in enumerate(items):
        if target == str(r.get("target_msg_id") or "") and name == str(r.get("name") or ""):
            del items[i]
            _BOT_REACTIONS[key] = items
            return bot or "Bot"
    _BOT_REACTIONS[key] = items
    return None


def forget_sent_images(conn_id: str, thread: str, count: int = 1) -> None:
    """The `count` images `ghi_da_gui_anh` just remembered did not go out: drop those records again.

    A record matches any image of this account in the chat (an image has no text to compare), so one left behind by a
    failed send took the next own image within ECHO_TTL for its echo, and that image never reached the inbox (field
    report 2026-12-02: a bill photo an agent sent with `zalo_send_image` was missing from the chat). Like
    `forget_link_echo`, called only when the send surely failed: a send that may have reached Zalo keeps its record."""
    khoa = (str(conn_id), str(thread))
    ds = list(_DA_GUI_ANH.get(khoa, []))
    if count > 0:
        del ds[-count:]
    if ds:
        _DA_GUI_ANH[khoa] = ds
    else:
        _DA_GUI_ANH.pop(khoa, None)


def _image_caption(ev: dict) -> str:
    """The words sent WITH this image, "" for a bare one. javis-zalo gives a bare photo its own link as text, and
    `chuan_hoa_tin` puts a bracketed placeholder where there is no text at all."""
    text = str((ev or {}).get("text") or "").strip()
    if not text or text == str(((ev or {}).get("metadata") or {}).get("image_url") or "").strip():
        return ""
    if re.fullmatch(r"https?://\S+", text) or (text.startswith("[") and text.endswith("]") and "\n" not in text):
        return ""
    return text


def _la_vong_anh(conn_id: str, thread: str, ev: Optional[dict] = None) -> bool:
    """One remembered image echo for this chat, used up. False when the bot sent none lately.

    Never for an image that carries a caption: what remembers an image here (the bot's own images, the inbox's
    `send_file`) sends it bare and its words as a separate message, so a captioned image of this account was sent by
    something else (a Zalo tool, the owner's phone). Swallowed as an echo, it vanished from the inbox, since no inbox
    row was ever written for it (field report 2026-12-02)."""
    if ev is not None and _image_caption(ev):
        return False
    khoa = (str(conn_id), str(thread))
    now = time.time()
    ds = [x for x in _DA_GUI_ANH.get(khoa, []) if now - x < ECHO_TTL]
    if not ds:
        _DA_GUI_ANH.pop(khoa, None)
        return False
    _DA_GUI_ANH[khoa] = ds[1:]
    return True


# A link card's echo is matched by its link, not by its text: Zalo fills a link message's text from the page's
# preview (title, description) as much as from what was typed, so the reply's own words may not come back. A
# non-text own message with no readable link counts as the card only shortly after it was sent (LINK_ECHO_BLIND).
LINK_ECHO_BLIND = 120


def _link_key(url: Any) -> str:
    return str(url or "").strip().rstrip("/").lower()


def remember_link_echo(conn_id: str, thread: str, url: str) -> None:
    """The bot is about to send a link card for `url` in this chat: remember it, so its echo is not taken for the
    owner typing by hand (the bot would go quiet in that chat, and the inbox would show the message twice)."""
    key = (str(conn_id), str(thread))
    now = time.time()
    ds = [x for x in _LINK_ECHOES.get(key, []) if now - x[0] < ECHO_TTL]
    ds.append((now, _link_key(url)))
    _LINK_ECHOES[key] = ds[-20:]
    if len(_LINK_ECHOES) > 500:
        for k in list(_LINK_ECHOES)[:250]:
            _LINK_ECHOES.pop(k, None)


def forget_link_echo(conn_id: str, thread: str, url: str) -> None:
    """No card went out after all (older MCP, refused, sent as plain text): drop the record `remember_link_echo` made."""
    key = (str(conn_id), str(thread))
    want = _link_key(url)
    ds = list(_LINK_ECHOES.get(key, []))
    for i in range(len(ds) - 1, -1, -1):
        if ds[i][1] == want:
            del ds[i]
            break
    if ds:
        _LINK_ECHOES[key] = ds
    else:
        _LINK_ECHOES.pop(key, None)


def _is_link_echo(conn_id: str, thread: str, ev: dict, msg: Any = None, blind: bool = True) -> bool:
    """True, and the record used up, when this own message is the echo of a link card the bot sent.

    Matched by the link appearing in the message's text or in its attachment link. With `blind`, a non-text message
    (or a link card, which is read as text) without a matching link also counts when a card went out in this chat
    within LINK_ECHO_BLIND seconds."""
    key = (str(conn_id), str(thread))
    now = time.time()
    ds = [x for x in _LINK_ECHOES.get(key, []) if now - x[0] < ECHO_TTL]
    if not ds:
        _LINK_ECHOES.pop(key, None)
        return False
    att = msg.get("attachment") if isinstance(msg, dict) and isinstance(msg.get("attachment"), dict) else {}
    seen = " ".join(str(v or "") for v in (ev.get("text"), att.get("url"),
                                            msg.get("url") if isinstance(msg, dict) else "")).lower()
    hit = next((i for i, (_ts, url) in enumerate(ds) if url and url in seen), None)
    if hit is None and blind and (str(ev.get("message_type") or "text") != "text"
                                  or (ev.get("metadata") or {}).get("link_card")):
        hit = next((i for i, (ts, _url) in enumerate(ds) if now - ts < LINK_ECHO_BLIND), None)
    if hit is None:
        _LINK_ECHOES[key] = ds
        return False
    del ds[hit]
    if ds:
        _LINK_ECHOES[key] = ds
    else:
        _LINK_ECHOES.pop(key, None)
    return True


def _la_tieng_vong(conn_id: str, thread: str, text: str, toi_thieu: int = 0) -> bool:
    if len(_chuan(text)) < toi_thieu:
        return False
    khoa = (str(conn_id), str(thread))
    now = time.time()
    ds = [x for x in _DA_GUI.get(khoa, []) if now - x[0] < ECHO_TTL]
    if not ds:
        _DA_GUI.pop(khoa, None)
        return False
    t = _chuan(text)
    for i, (_, gui) in enumerate(ds):
        # So bằng hoặc đầu-câu: Zalo có thể cắt/đổi chút ở đuôi tin dài.
        if t and gui and (t == gui or t.startswith(gui[:80]) or gui.startswith(t[:80])):
            del ds[i]
            _DA_GUI[khoa] = ds
            return True
    _DA_GUI[khoa] = ds
    return False


def _own_echo(conn_id: str, ev: dict, msg: Any = None, blind: bool = True) -> bool:
    """True when this message of the account is the echo of what the bot (or the inbox) just sent: a sentence or one
    part of a long answer (`ghi_da_gui`), an image (`ghi_da_gui_anh`) or a link card (`remember_link_echo`). The record
    is used up and the inbox row of that message gets Zalo's id (`attach_echo_id`). `blind`: see `_is_link_echo`
    (the history catch-up passes False: it runs long after the card went out)."""
    thread = ev["external_chat_id"]
    if _la_tieng_vong(conn_id, thread, ev["text"]):
        _is_link_echo(conn_id, thread, ev, msg, blind=False)    # its card record too
    elif not ((ev.get("message_type") == "image" and _la_vong_anh(conn_id, thread, ev))
              or _is_link_echo(conn_id, thread, ev, msg, blind=blind)):
        return False
    attach_echo_id(conn_id, ev)
    return True


def tay_im_cua(conn_id: str) -> int:
    """Số giây bot của tài khoản này nhường sau khi chủ nhắn tay: cài đặt "Nhường khi bạn nhắn tay" của bot đang trực
    (0.172.0, 0 = không nhường), không có bot hay bot không khai thì `TAY_IM`."""
    tb = _BOTS.get(str(conn_id))
    fn = getattr(tb, "tay_im", None)
    if callable(fn):
        try:
            return max(0, int(fn()))
        except Exception:      # noqa: BLE001 - cấu hình hỏng thì giữ mặc định an toàn, không làm sập vòng đọc
            pass
    return TAY_IM


def yield_explicit(conn_id: str) -> bool:
    """True when the bot on duty for this account has an explicitly saved `nhuong_tay_phut` (0.172.0).

    Only then do groups get the newer yield logic (a direct tag is answered at once, other messages are held and
    released per person when the window ends). A bot that never set it keeps the pre-0.172.0 group behaviour: silent
    for the whole window, nothing held."""
    fn = getattr(_BOTS.get(str(conn_id)), "yield_explicit", None)
    if callable(fn):
        try:
            return bool(fn())
        except Exception:      # noqa: BLE001 - a broken setting falls back to the old, quieter behaviour
            pass
    return False


def chu_vua_nhan_tay(conn_id: str, thread: str, now: Optional[float] = None) -> bool:
    """Chủ vừa tự tay nhắn cuộc chat này (trong `tay_im_cua` giây) - bot nhường. Bot đặt nhường 0 phút thì không bao giờ."""
    t = _TAY.get((str(conn_id), str(thread)))
    if not t:
        return False        # cheap path first: most chats never had a hand-typed message, skip reading the bot setting
    im = tay_im_cua(conn_id)
    return im > 0 and ((time.time() if now is None else now) - t) < im


def owner_typed_after(conn_id: str, thread: str, ts: float) -> bool:
    """True when the owner typed into this chat by hand after a customer message sent at `ts`. With a 0-minute yield
    the bot does not go quiet, but a customer message the owner already answered is still not answered again."""
    t = _TAY.get((str(conn_id), str(thread)))
    return bool(t) and float(t) > float(ts or 0)


def too_old(ev: dict, now: float, extra: float = 0) -> bool:
    """Only the live reader can admit an inbox-deduplicated turn to the longer window."""
    limit = REPLAY_MAX_AGE if ev.get("_live_turn") else TUOI_TOI_DA
    return now - float(ev.get("created_at") or 0) > limit + extra


def _deliver_or_queue(conn: dict, ev: dict) -> None:
    """Called only for newly inserted live rows. Historical imports never enter this queue (#2589)."""
    cid = conn["id"]
    if ev.get("sender_type") != "customer" or cid not in _BOTS:
        return
    now = time.time()
    if not ev.get("external_message_id") or (ev.get("metadata") or {}).get("member_join") is not None:
        if not too_old(ev, now):
            _giao_cho_bot(conn, ev)
        return
    if not too_old(ev, now):
        _giao_cho_bot(conn, dict(ev, _live_turn=True))
        return
    tt = _TT.get(cid, {})
    at = float(ev.get("created_at") or 0)
    if at < max(float(tt.get("bot_since") or now), now - REPLAY_MAX_AGE):
        return
    pending = tt.setdefault("replay", [])
    pending.append(dict(ev, _live_turn=True))
    if len(pending) > REPLAY_MAX:
        pending.sort(key=lambda e: e["created_at"])
        del pending[:-REPLAY_MAX]


def _release_replay(conn: dict, tt: dict) -> None:
    """Wait for all pages so a later staff reply or a more recent live turn takes precedence."""
    pending = tt.pop("replay", [])
    cid = conn["id"]
    if not pending or cid not in _BOTS:
        return
    now = time.time()
    by_chat = {}
    for ev in pending:
        if not too_old(ev, now):
            by_chat.setdefault(ev["external_chat_id"], []).append(ev)
    for chat, events in by_chat.items():
        # The inbox includes outgoing replies from other transports and turns already handled
        # before the MCP restarted. If we cannot see a queued id in this bounded window, skip it.
        rows = conversations.tin_gan_day(KENH, cid, chat, LIMIT * MAX_TRANG)
        ids = {e["external_message_id"] for e in events}
        seen = {r.get("external_message_id") for r in rows if r.get("sender_type") == "customer"}
        answered = max([_TAY.get((cid, chat), 0)] + [float(r.get("created_at") or 0) for r in rows
                       if r.get("sender_type") in ("human", "ai")])
        for ev in sorted(events, key=lambda e: e["created_at"]):
            if ev["external_message_id"] not in seen or ev["created_at"] <= answered:
                continue
            if any(r.get("sender_type") == "customer" and r.get("external_message_id") not in ids
                   and r.get("sender_id") == ev.get("sender_id")
                   and float(r.get("created_at") or 0) > ev["created_at"] for r in rows):
                continue
            _giao_cho_bot(conn, ev)


def _giao_cho_bot(conn: dict, ev: dict) -> None:
    cid = str(conn.get("id") or "")
    tb = _BOTS.get(cid)
    if not tb or ev.get("sender_type") != "customer":
        return
    if (ev.get("metadata") or {}).get("e2ee"):
        # Encrypted end to end (`zalo_e2ee`): nobody here can read it, so the bot has nothing to answer. The inbox row
        # shows the owner it arrived; the owner reads it in the Zalo app.
        return
    nhom = ev.get("chat_type") == "group"
    if (CHO_CHU_TRA_LOI > 0 and (not nhom or yield_explicit(cid))
            and chu_vua_nhan_tay(cid, str(ev.get("external_chat_id") or ""))):
        if nhom:
            # Nhóm (0.172.0, only when the bot's yield minutes were set explicitly): tin TAG thẳng nick hoặc trả lời
            # tin của nick thì trả lời ngay, không chờ chủ. A bot without the setting falls through to `_chay`, and
            # `Transport.xu_ly` stays silent for the whole window as before 0.172.0.
            tag, rep = nhan_dien_goi(cid, ev, ((ket_noi_theo_id(cid) or {}).get("label") or "",))
            if tag or rep:
                _chay(tb, ev)
                return
        _giu_cho_chu(cid, ev)       # chủ đang nói chuyện: chờ xem chủ có trả lời không (0.136.0)
        return
    if (cid, str(ev.get("external_chat_id") or "")) in _CHO_CHU:
        # Quãng nhường vừa hết mà cuộc chat còn tin đang giữ (chưa tới lượt xả): gộp tin mới vào đó để `xa_cho_chu`
        # trả lời MỘT lần cho tất cả, thay vì hai câu liền nhau (một cho tin cũ, một cho tin mới).
        _giu_cho_chu(cid, ev)
        return
    if ev.get("chat_type") == "private" and _cho_cua(tb, str(ev.get("external_chat_id") or "")) > 0:
        _xep_cho(cid, ev)
        return
    _chay(tb, ev)


def _cho_cua(tb: Any, thread: str) -> float:
    """Seconds this private chat must be quiet before the bot answers: the chat's own exception (0.172.0,
    `chatbot_store.ngoai_le_cua`) when it sets one, then the bot's own "wait for the customer" setting (issue #1873,
    the same one every other channel reads in `bot_gateway`), otherwise `CHO_KHACH_IM`. The exception must name this
    very account (`tb.account_id`, set by `chatbot_runtime.start_bot`)."""
    try:
        import chatbot_store
        cfg = (tb.cfg_fn() if getattr(tb, "cfg_fn", None) else None) or {}
        return chatbot_store.quiet_wait_of(cfg, {"chat_type": "private", "chat_id": thread,
                                                 "account_id": str(getattr(tb, "account_id", "") or "")},
                                           default=CHO_KHACH_IM)
    except Exception:       # noqa: BLE001 - a broken bot record must not stop the read loop
        return CHO_KHACH_IM


def _chay(tb: Any, ev: dict) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    t = loop.create_task(tb.xu_ly(ev))
    _VIEC.add(t)
    t.add_done_callback(_VIEC.discard)


# ============================================================
# Chờ khách nhắn xong (0.128.0)
# ============================================================
# Yêu cầu của chủ nick (14/10/2026): khách hay nhắn một ý thành ba bốn tin liền ("Thầy ơi" / "cho em
# hỏi" / "lớp 9 còn chỗ không ạ"). Giao từng tin ngay thì bot đáp câu chào trước khi câu hỏi tới,
# rồi đáp tiếp từng mẩu: lộ ngay là máy. Người thật đọc hết rồi mới trả lời một lần.
#
# Cách làm: tin khách ở chat RIÊNG vào `_GOM` theo (tài khoản, cuộc chat). Sau mỗi lượt đọc thành
# công, cuộc chat nào có tin khách cuối đã cũ hơn `CHO_KHACH_IM` giây thì được giao MỘT lượt gộp
# (`gop_tin`), nối đúng khuôn hàng đợi của `bot_gateway`. Xả SAU một lượt đọc chứ không hẹn giờ:
# chỉ lượt đọc mới xác nhận được là khách thật sự chưa nhắn thêm gì.
#
# Vòng đọc 20 giây thì khách nhắn cuối nhịp có thể phải chờ tới 30 giây, nên tài khoản có tin khách
# chat riêng trong `NONG_GIAY` giây qua được đọc mỗi `NHIP_NHANH` giây (`_nhip_cua`). `zalo_get_messages`
# đọc bộ đệm của tiến trình MCP trên máy, không hỏi máy chủ Zalo, và chỉ tài khoản đang nóng đọc dày.
#
# NHÓM không chờ trước: ở nhóm mỗi tin còn đi qua nhận diện tag và bộ phán xử (nhớ ngữ cảnh theo từng tin,
# đúng thứ tự giữa nhiều người), và tin gọi bot được trả lời ngay. Issue #2372: messages of ONE member that come
# close together still end in one answer, by the same idea as "Câu trả lời đã cũ" below, keyed by (group, sender):
# a member's message that will be answered makes that member's earlier answer still being written stale, and photos
# the member sends while their own call is being answered join it (`channels.zalo_personal.Transport.xu_ly`). Other
# members' messages are never merged into it. Chế độ Tự đánh giá vẫn chờ `NHUONG_GIAY` như cũ.
CHO_KHACH_IM = 5        # giây khách phải im ở chat riêng trước khi bot trả lời; 0 = giao từng tin ngay như trước 0.128.0
MAX_GOM_TIN = 50        # trần số tin giữ cho một cuộc chat đang gom (người lạ dán cả trăm dòng thì không phình theo)
MAX_FILE_GOP = 5        # trần số file một lượt gộp mang theo để tải (gửi cả chục file thì lấy mấy file cuối)


def _xep_cho(conn_id: str, ev: dict, now: Optional[float] = None) -> None:
    """Đưa một tin khách chat riêng vào hàng chờ của cuộc chat đó."""
    now = time.time() if now is None else now
    # Giờ tin theo Zalo, nhưng không cho vượt giờ máy: đồng hồ máy chậm hơn Zalo thì tin "từ tương
    # lai" sẽ giữ cuộc chat chờ mãi.
    ts = min(float(ev.get("created_at") or now), now)
    if too_old(ev, now):
        return      # tin cũ của bộ đệm: `xu_ly` cũng bỏ, đừng để nó giữ tài khoản ở nhịp đọc dày
    o = _GOM.setdefault((str(conn_id), str(ev.get("external_chat_id") or "")), {"evs": [], "cuoi": 0.0})
    wake()      # a turn is on hold from now: the loop ticks until it is released (see _loop_wait)
    if len(o["evs"]) >= MAX_GOM_TIN:
        o["evs"][-1] = ev       # giữ mấy tin đầu (câu hỏi thật) và tin CUỐI (mã tin, giờ tin của lượt)
    else:
        o["evs"].append(ev)
    o["cuoi"] = max(float(o["cuoi"]), ts)
    _NONG[str(conn_id)] = now
    if _co_chu(ev):
        khoa = (str(conn_id), str(ev.get("external_chat_id") or ""))
        _SEQ[khoa] = _SEQ.get(khoa, 0) + 1


def _co_chu(ev: dict) -> bool:
    """Tin này sẽ thành CHỮ trong lượt gộp (tin chữ, hay ảnh có chú thích). Sticker, tiếng, file không tính:
    lượt gộp của chúng có thể không có chữ nên không bao giờ có lượt trả lời nối tiếp."""
    loai = ev.get("message_type")
    if loai == "text":
        return bool(str(ev.get("text") or "").strip())
    if loai == "image":
        return bool(conversations.chu_thich_anh(ev.get("text")))
    return False


MAX_AUDIO_GOP = 3      # voice messages heard in one merged turn (newest kept): each one is a speech-to-text call


def gop_tin(evs: List[dict]) -> dict:
    """Nhiều tin khách liền nhau của MỘT cuộc chat riêng -> một sự kiện cho `Transport.xu_ly`.

    Khung là tin CUỐI (mã tin để Hộp thư nhận ra tin đã có, giờ tin cho rào `TUOI_TOI_DA`). Chữ là
    các tin chữ và chú thích ảnh theo đúng thứ tự, nối bằng `bot_gateway.noi_tin` (cùng trần, cùng
    cách nối với tin gom lúc bot bận). Có ảnh thì lượt là tin ảnh, mang link ảnh MỚI NHẤT, nên "gửi
    ảnh rồi nhắn 'xem giúp em'" tới bot thành một câu hỏi kèm ảnh. File đi theo lượt trong
    `metadata.attachments` (tối đa `MAX_FILE_GOP` file mới nhất), nên "gửi file rồi nhắn 'xem giúp
    em'" cũng thành một câu hỏi kèm file; lượt chỉ có file là tin file. Tiếng, sticker chỉ tính là
    khách còn đang nhắn, không góp chữ; lượt chỉ có sticker là tin `sticker`. Cảm xúc khách thả (0.334.0)
    góp dòng mô tả của nó; lượt chỉ có cảm xúc là tin `reaction`.
    `metadata.gop` = số tin đã gộp: `xu_ly` lấy chữ nguyên như đã gộp, không bóc chú thích lại.
    `metadata.react_to` = mã tin khách cuối có nội dung, tin bot được thả cảm xúc vào ("" khi lượt chỉ có cảm xúc)."""
    import bot_gateway
    cuoi = evs[-1]
    phan: List[str] = []
    co_anh, link = False, ""
    photos: List[dict] = []
    video, video_msg = "", ""
    audios: List[str] = []
    files: List[dict] = []
    react_to, react_to_cli = "", ""
    for e in evs:
        loai = e.get("message_type")
        if loai in ("text", "image", "file", "video", "audio") and e.get("external_message_id"):
            # The bot reacts to a message, never to a reaction.
            react_to = str(e["external_message_id"])
            react_to_cli = str((e.get("metadata") or {}).get("cliMsgId") or "")
        if loai == "file":
            att = (e.get("metadata") or {}).get("attachment")
            if isinstance(att, dict):
                files.append(att)
            continue
        if loai == "audio":
            # 0.435.0: voice messages ride along (newest `MAX_AUDIO_GOP`), heard right before the bot answers.
            a = str((e.get("metadata") or {}).get("audio_url") or "")
            if a:
                audios.append(a)
            continue
        if loai == "video":
            # 0.433.0: the latest clip rides along like a photo; its text is only the link, never the customer's words.
            v = str((e.get("metadata") or {}).get("video_url") or "")
            if v:
                video, video_msg = v, str(e.get("external_message_id") or "")
            continue
        if loai in ("text", "reaction"):
            # A reaction (0.334.0) reads as its describing line, in order with the messages around it.
            t = str(e.get("text") or "").strip()
        elif loai == "image":
            co_anh = True
            link = str((e.get("metadata") or {}).get("image_url") or "") or link
            if (e.get("metadata") or {}).get("image_url"):
                photos.append({"url": link, "msg": str(e.get("external_message_id") or "")})
            t = conversations.chu_thich_anh(e.get("text"))
        else:
            continue
        if t:
            phan.append(t)
    md = {k: v for k, v in (cuoi.get("metadata") or {}).items()
          if k not in ("image_url", "attachment", "video_url", "audio_url")}
    if link:
        md["image_url"] = link
        # Issue #2215: several photos in one merged turn (an album) are all shown, not only the last.
        md["more_images"] = photos[:-1]
    if video:
        md["video_url"], md["video_msg"] = video, video_msg
    if audios:
        md["audio_urls"] = audios[-MAX_AUDIO_GOP:]
    if files:
        md["attachments"] = files[-MAX_FILE_GOP:]
    md["gop"] = len(evs)
    md.pop("reaction", None)
    md["react_to"], md["react_to_cli"] = react_to, react_to_cli
    only_reactions = all(e.get("message_type") == "reaction" for e in evs)
    # Issue #2216: a turn of stickers only is a 'sticker' turn, which `xu_ly` answers in a private chat.
    only_stickers = all(e.get("message_type") == "sticker" for e in evs)
    kieu = ("image" if co_anh else "reaction" if only_reactions else "sticker" if only_stickers
            else "video" if video and not phan and not files
            else "audio" if audios and not phan and not files
            else "text" if phan or not files else "file")
    return dict(cuoi, message_type=kieu, text=bot_gateway.noi_tin(phan), metadata=md)


def xa_hang_cho(conn_id: str, luc: Optional[float] = None) -> int:
    """Giao cho bot những cuộc chat của tài khoản này mà khách đã im đủ `CHO_KHACH_IM` giây tính tới
    `luc` (mốc bắt đầu của lượt đọc vừa xong). Trả số lượt đã giao."""
    cid = str(conn_id)
    luc = time.time() if luc is None else luc
    tb = _BOTS.get(cid)
    n = 0
    for khoa in [k for k in _GOM if k[0] == cid]:
        o = _GOM.get(khoa) or {}
        if not tb:
            _GOM.pop(khoa, None)
            continue
        if luc - float(o.get("cuoi") or 0) < _cho_cua(tb, khoa[1]):
            continue
        _GOM.pop(khoa, None)
        evs = [e for e in o.get("evs") or []
               if not too_old(e, luc)]
        if evs:
            _chay(tb, _dong_dau_seq(gop_tin(evs), khoa))
            n += 1
    return n


# ============================================================
# Câu trả lời đã cũ (0.172.0)
# ============================================================
# Ca thật 15/10/2026: phụ huynh nhắn cách nhau 8 đến 15 giây, bot soạn mất 8 đến 18 giây. Bot đợi đủ
# `CHO_KHACH_IM` giây rồi bắt đầu soạn; tin tiếp theo của khách tới LÚC ĐANG SOẠN, nên câu gửi đi lỗi thời
# ("chị gửi thêm số điện thoại" trong khi số vừa nhắn xong), rồi tin sau lại bị đáp thêm một lượt riêng.
#
# Cách làm: mỗi tin khách có chữ ở chat riêng tăng `_SEQ`; lượt gộp mang `seq_cuoi` lúc nó được giao. Soạn
# xong mà `_SEQ` đã lớn hơn `seq_cuoi` thì câu trả lời là cũ: KHÔNG gửi, KHÔNG vào Hộp thư như lời bot nói,
# chữ của khách trong lượt đó được giữ lại (`bo_do_gui`) để lượt kế tiếp, vốn đang chờ khoá cuộc chat, đọc
# cùng tin mới và trả lời MỘT lần (`lay_bo_do`). Tối đa `MAX_BO_DO` lần liền, để khách nhắn mãi không bao giờ
# nhận được câu nào.
#
# Groups (issue #2372) use the same counters per member (`group_turn_seq`): there is no wait before a turn, so it only
# joins what one member sends while the bot is still answering that member.
MAX_BO_DO = 3           # số lần liền một cuộc chat được bỏ câu đã cũ; tới đó thì gửi dù khách còn nhắn thêm
BO_DO_TUOI = 300        # giây: chữ giữ lại quá cũ thì bỏ, không trộn vào một cuộc trò chuyện đã nguội


def _dong_dau_seq(ev: dict, khoa: tuple) -> dict:
    """Đóng dấu `seq_cuoi` (số tin khách có chữ đã thấy tới lúc giao lượt) vào lượt gộp chat riêng."""
    md = dict(ev.get("metadata") or {})
    md["seq_cuoi"] = _SEQ.get(khoa, 0)
    return dict(ev, metadata=md)


def _turn_key(conn_id: str, thread: str, sender: str = "") -> tuple:
    """Key of one person's turns: the chat in a private chat; the chat AND the sender in a group (issue #2372), so one
    member's messages never make another member's answer stale or ride along in it."""
    return (str(conn_id), str(thread), str(sender)) if sender else (str(conn_id), str(thread))


def co_tin_moi(conn_id: str, thread: str, seq_cuoi: int, sender: str = "") -> bool:
    """Từ lúc lượt có dấu `seq_cuoi` được giao, khách có nhắn thêm chữ vào cuộc chat này không. `sender` (group): the
    count of that one member, see `group_turn_seq`."""
    return _SEQ.get(_turn_key(conn_id, thread, sender), 0) > int(seq_cuoi)


def group_turn_seq(conn_id: str, thread: str, sender: str) -> int:
    """Issue #2372: one more message of this group member is on its way to a turn (or photos that join the member's
    turn still being answered). Returns the new count: a turn of the same member stamped with a smaller one is stale."""
    k = _turn_key(conn_id, thread, sender)
    if len(_SEQ) > 5000:
        # Only a live turn compares against these counts, and a group key is made again on its member's next message.
        for x in [x for x in _SEQ if len(x) == 3]:
            _SEQ.pop(x, None)
    _SEQ[k] = _SEQ.get(k, 0) + 1
    return _SEQ[k]


def bo_do_gui(conn_id: str, thread: str, texts: List[str], n: int, sender: str = "", photos=None,
              called: bool = False) -> None:
    """Giữ chữ của khách trong một lượt có câu trả lời đã bỏ, cho lượt kế tiếp đọc lại. Group turns (issue #2372) also
    keep the photos the dropped turn showed (`[{url, msg}]`) and whether that member had called the bot."""
    texts = [t for t in texts if str(t or "").strip()]
    photos = [x for x in (photos or []) if isinstance(x, dict) and x.get("url")]
    if texts or photos:
        o = {"texts": texts[-MAX_GOM_TIN:], "n": int(n), "luc": time.time()}
        if sender:
            o.update(photos=photos[-MAX_GOM_TIN:], called=bool(called))
        _BO_DO[_turn_key(conn_id, thread, sender)] = o


def lay_bo_do(conn_id: str, thread: str, now: Optional[float] = None, sender: str = "") -> dict:
    """Lấy (và xoá) chữ khách của các câu trả lời đã bỏ của cuộc chat này; trống nếu không có hay đã nguội."""
    o = _BO_DO.pop(_turn_key(conn_id, thread, sender), None) or {}
    now = time.time() if now is None else now
    if not o or now - float(o.get("luc") or 0) > BO_DO_TUOI:
        return {}
    return o


# ============================================================
# Chủ chưa trả lời thì bot trả lời thay (0.136.0)
# ============================================================
# Yêu cầu của chủ nick (14/10/2026): "nếu tôi không rep sau 10 phút thì cứ tự động trả lời sao cho hợp lí nhất".
# Trước bản này, chủ vừa tự tay nhắn một chat thì bot nhường `TAY_IM` giây, và tin khách tới trong quãng đó bị
# bỏ hẳn: hết quãng nhường thì tin đã cũ quá `TUOI_TOI_DA` nên không bao giờ được trả lời. Ca thật: chủ nhắn
# "Mẹ nhắn tin gì vào đây đi" lúc 11:51, khách gửi file và ảnh lúc 11:52, không ai trả lời cả.
#
# Giờ tin khách CHAT RIÊNG tới lúc chủ đang nhường được GIỮ theo cuộc chat. Chủ nhắn tay hoặc gửi từ Hộp thư
# vào chat đó thì bỏ (chủ đã trả lời). Tin khách đầu tiên đã chờ đủ `CHO_CHU_TRA_LOI` giây mà chủ vẫn im thì
# giao cho bot MỘT lượt gộp, kèm một dòng ghi chú cho Agent biết khách đã chờ và khách gửi kèm gì (file,
# ảnh không chữ), để bot đáp hợp cảnh thay vì im vì tin không có chữ. Xả sau một lượt đọc thành công, như
# `xa_hang_cho`: chỉ lượt đọc mới xác nhận được là chủ chưa nhắn gì.
#
# 0.172.0 (chủ nick chốt 14/10/2026: "có nhắn tay thì 3 phút sau tin nhắn tay đó chủ động nhắn tiếp"): mốc chờ là
# TIN NHẮN TAY cuối của chủ cộng `tay_im_cua` (số phút nhường của bot), không phải tin khách đầu tiên. Groups get
# this only when the bot's yield minutes were saved explicitly (`yield_explicit`): a direct tag is answered at once,
# other messages are held until the window ends and then answered one turn per person, through the bot's group
# rules (judge, "reply when"). Without the setting groups stay silent for the whole window, as before 0.172.0.
# Hàng chờ chỉ nằm trong RAM: Javis khởi động lại thì mất, tệ nhất là một tin không được trả lời thay, không bao giờ
# là trả lời hai lần.
CHO_CHU_TRA_LOI = 600   # giây chờ chủ trả lời tin khách tới lúc chủ đang nhắn tay; 0 = tắt (bỏ tin như trước 0.136.0)
_CHO_CHU: Dict[tuple, dict] = {}    # (conn_id, thread) -> {"evs": [...], "dau": giờ tin khách đầu tiên chưa ai trả lời}


def _giu_cho_chu(conn_id: str, ev: dict, now: Optional[float] = None) -> None:
    """Giữ một tin khách chat riêng tới lúc chủ đang nhắn tay, chờ xem chủ có trả lời không."""
    now = time.time() if now is None else now
    ts = min(float(ev.get("created_at") or now), now)
    if too_old(ev, now):
        return      # tin cũ của bộ đệm lúc mới bật, như `_xep_cho`
    o = _CHO_CHU.setdefault((str(conn_id), str(ev.get("external_chat_id") or "")), {"evs": [], "dau": ts})
    wake()      # held for the owner from now: the loop ticks until the yield time is over (see _loop_wait)
    if len(o["evs"]) >= MAX_GOM_TIN:
        o["evs"][-1] = ev
    else:
        o["evs"].append(ev)
    o["dau"] = min(float(o["dau"]), ts)


def bo_cho_chu(conn_id: str, thread: str) -> None:
    """Chủ (hoặc Hộp thư, kể cả lượt nhờ bot soạn) đã trả lời cuộc chat này: tin đang giữ không còn là việc của bot."""
    _CHO_CHU.pop((str(conn_id), str(thread)), None)


def _ten_kem(e: dict) -> str:
    """Tả ngắn một tin không phải chữ để Agent biết khách gửi gì."""
    loai = str(e.get("message_type") or "")
    md = e.get("metadata") or {}
    if loai == "image":
        return "một ảnh"
    if loai == "file":
        # Tên file nằm ở `metadata.attachment` (0.133.0, `zalo_attachments.normalize`).
        ten = str((md.get("attachment") or {}).get("name") or md.get("fileName") or e.get("text") or "").strip()
        return f"file {ten}" if ten and not ten.startswith("[") else "một file"
    return {"audio": "một tin thoại", "video": "một video", "sticker": "một sticker"}.get(loai, "một tin không phải chữ")


def gop_cho_chu(evs: List[dict], cho: int = 0, tay: float = 0) -> dict:
    """Các tin khách đã chờ chủ trả lời -> một lượt cho `Transport.xu_ly` (dựa trên `gop_tin`), thêm một dòng ghi chú:
    khách nhắn lúc nào, đã chờ bao lâu, gửi kèm gì. `metadata.sau_chu_im` cho `xu_ly` biết lượt này cũ là có chủ ý.

    File đi theo lượt như mọi lượt gộp (`metadata.attachments`): `xu_ly` tải về khi bot có quyền Được ghi và tự ghi
    kết quả (nội dung file, hay lý do không mở được) vào lượt, nên ghi chú ở đây chỉ kể tên, không đoán bot mở được
    hay không. Giờ theo múi giờ trong Cài đặt (`localefmt.tz`), không theo đồng hồ máy chủ (VPS thường chạy UTC).

    `cho` is the configured wait in seconds and `tay` the time of the owner's last hand-typed message: since 0.172.0
    the clock runs from that message, so the note says so instead of "has not answered after N minutes"."""
    ev = gop_tin(evs)
    kem = [_ten_kem(e) for e in evs
           if e.get("message_type") not in ("text", "image")
           or (e.get("message_type") == "image" and not conversations.chu_thich_anh(e.get("text")))]
    dau = min(float(e.get("created_at") or time.time()) for e in evs)
    phut = max(1, round((cho or CHO_CHU_TRA_LOI) / 60))
    from datetime import datetime
    gio = datetime.fromtimestamp(dau, localefmt.tz()).strftime("%H:%M")
    if tay:
        gio_tay = datetime.fromtimestamp(float(tay), localefmt.tz()).strftime("%H:%M")
        cho_chu = f"chủ nick nhắn tay lần cuối lúc {gio_tay} rồi {phut} phút không nhắn thêm gì nên tới lượt bạn"
    else:
        cho_chu = f"chủ nick chưa trả lời sau {phut} phút nên tới lượt bạn"
    ghi = (f"[Ghi chú của Javis, không phải lời khách: khách nhắn lúc {gio}, " + cho_chu
           + (f"; khách gửi kèm {', '.join(kem)}" if kem else "") + ".]")
    md = dict(ev.get("metadata") or {})
    md["sau_chu_im"] = True
    return dict(ev, text=(str(ev.get("text") or "").strip() + "\n" + ghi).strip(), metadata=md)


MAX_NGUOI_NHOM = 5     # nhóm: hết quãng nhường thì trả lời tối đa chừng này người (người nhắn sau cùng), mỗi người một lượt


def xa_cho_chu(conn_id: str, luc: Optional[float] = None) -> int:
    """Giao cho bot các cuộc chat của tài khoản này mà quãng nhường đã hết: đủ `tay_im_cua` giây tính từ TIN NHẮN TAY
    cuối của chủ (0.172.0, chủ nick chốt 14/10/2026: "có nhắn tay thì 3 phút sau tin nhắn tay đó chủ động nhắn tiếp").
    Chat riêng: một lượt gộp. Nhóm: mỗi người một lượt gộp, đi qua đúng luật nhóm của bot. Trả số lượt đã giao."""
    cid = str(conn_id)
    luc = time.time() if luc is None else luc
    khoas = [k for k in _CHO_CHU if k[0] == cid]
    if not khoas:
        return 0        # runs after every read cycle: nothing held means no need to read the bot setting
    tb = _BOTS.get(cid)
    # Chờ chủ đúng bằng quãng bot nhường (0.172.0: chủ đặt nhường 5 phút thì chờ 5 phút); không khai thì `CHO_CHU_TRA_LOI`.
    cho = tay_im_cua(cid) or CHO_CHU_TRA_LOI
    n = 0
    for khoa in khoas:
        o = _CHO_CHU.get(khoa) or {}
        if not tb or CHO_CHU_TRA_LOI <= 0:
            _CHO_CHU.pop(khoa, None)
            continue
        tay = _TAY.get(khoa) or 0
        if luc - float(tay or o.get("dau") or luc) < cho:
            continue
        _CHO_CHU.pop(khoa, None)
        # Chủ nhắn sau tin nào thì tin đó đã có người đáp; tin quá cũ (đồng hồ lệch, hàng chờ kẹt) thì thôi.
        evs = [e for e in o.get("evs") or [] if float(e.get("created_at") or 0) > tay]
        evs = [e for e in evs if not too_old(e, luc, cho)]
        if not evs:
            continue
        if evs[-1].get("chat_type") == "group":
            theo_nguoi: Dict[str, list] = {}
            for e in evs:
                theo_nguoi.setdefault(str(e.get("sender_id") or ""), []).append(e)
            # Người nhắn sau cùng đứng sau trong dict (Python giữ thứ tự chèn theo lần đầu): sắp lại theo tin cuối.
            nhom = sorted(theo_nguoi.values(), key=lambda ds: float(ds[-1].get("created_at") or 0))[-MAX_NGUOI_NHOM:]
            for ds in nhom:
                _chay(tb, gop_cho_chu(ds, cho, tay))
                n += 1
        else:
            # Chat riêng: đóng dấu số thứ tự để lượt này nhận ra khách nhắn thêm trong lúc bot soạn (`_dong_dau_seq`).
            _chay(tb, _dong_dau_seq(gop_cho_chu(evs, cho, tay), khoa))
            n += 1
    return n


def _nhip_cua(conn_id: str, now: Optional[float] = None) -> int:
    """Nhịp đọc kế tiếp của một tài khoản: dày khi có cuộc chat đang chờ khách nhắn xong hoặc vừa có
    tin khách chat riêng, thường thì `NHIP`. Chỉ khi có bot trực và đang bật chờ."""
    cid = str(conn_id)
    if cid not in _BOTS:
        return NHIP
    # A chat waiting in `_GOM` reads fast even with CHO_KHACH_IM = 0: it can only be there through its own
    # per-chat wait (0.172.0, `_cho_cua`).
    if any(k[0] == cid for k in _GOM):
        return NHIP_NHANH
    now = time.time() if now is None else now
    # The hot window exists to hear the customer's NEXT message quickly. A pushing account hears it at once.
    if CHO_KHACH_IM > 0 and now - float(_NONG.get(cid) or 0) < NONG_GIAY and not push_active(cid):
        return NHIP_NHANH
    return NHIP


def _nhip_vong() -> int:
    """Vòng ngủ bao lâu: một nhịp dày nếu có tài khoản nào đang nóng, không thì `NHIP`."""
    return min([NHIP] + [_nhip_cua(cid) for cid in list(_BOTS)])
