"""Kho TÀI KHOẢN KÊNH dạng token (Telegram Bot, Zalo Bot, và kênh `kind == "bot"` sau này).

Trước 0.61.0, token nằm TRONG bản ghi bot (`chatbot_store`): một bot = một token = một kênh.
Điều đó trộn hai thứ khác bản chất: TÀI KHOẢN (danh tính ở nền tảng, có token) và PHÂN CÔNG
(Agent nào đứng trực, mức quyền nào). Tách ra thì một nhân viên AI trực được nhiều tài khoản
(bot Telegram và bot Zalo cùng một vai), tài khoản đổi bot mà không mất lịch sử, và tab Tài khoản bot của
trang Hội thoại liệt kê mọi tài khoản như nhau bất kể kênh.

Hình dạng theo đúng khuôn `chatbot_store`: bản ghi ở JSON, token qua `secrets_store`, không bao
giờ trả token ra giao diện.

Tài khoản DI TRÚ từ bot cũ giữ NGUYÊN id của bot (`bot_xxx`) làm id tài khoản: kho hội thoại
đang khoá tài khoản theo `f"{kenh}:{bot_id}"`, giữ id là mọi hội thoại cũ vẫn thuộc đúng tài
khoản mà không phải sửa một dòng nào trong SQLite. Tài khoản tạo mới có id `acc_xxx`.

Tài khoản của kênh `kind == "account"` (Zalo cá nhân) KHÔNG ở đây: chúng sống ở trang Ứng dụng
(`mcp_store`) và module kênh tự liệt kê. Kho này chỉ giữ thứ có token.

Nhưng từ 0.64.80 một bot gắn được vào Zalo cá nhân, và bot lưu tài khoản của nó bằng id. Nên
`get_account` / `get_token` / `tai_khoan_ao` cho tài khoản kiểu đó một bản ẢO dựng từ kết nối
Zalo đang bật, mang đúng id kết nối (không đổi id, để hội thoại do vòng đọc ghi và hội thoại do
bot ghi cùng khoá về một cuộc). Không ghi gì xuống kho.
"""
from __future__ import annotations

import json_store
import kept
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

import brain_ident
import channels
import localefmt
import made_by
import secrets_store
from config import STATE_DIR

STORE_PATH = STATE_DIR / "channel_accounts.json"
_lock = threading.RLock()

LABEL_MAX = 80
LOI_KHONG_CO = "Không có tài khoản kênh nào id đó"


def _now() -> float:
    return time.time()


def _read_text():
    """The store file as text, None when there is none. Any other read error goes to `_load`."""
    try:
        return STORE_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


# 2026-11-13: every lookup (each incoming bot message, each bot list) read and parsed this file again, on the event
# loop for most callers; GET /health/loop on the owner's VPS named this module among the five that froze the server.
# The event loop now gets the text from memory (kept.py). Only this module writes the file, and `_save` drops the
# kept text, so a change is seen by the very next lookup. The text is parsed again per call on purpose: callers
# edit the dict they get.
_TEXT = kept.Value(lambda: _read_text(), key=lambda: str(STORE_PATH), name="channel_accounts.json")


def _load() -> dict:
    # json_store: only text that is not JSON is moved aside; a read error (EMFILE...) keeps the file (#2512).
    d = json_store.load(STORE_PATH, _TEXT.get, lambda: {"version": 1, "accounts": []}, drop=_TEXT.drop)
    if not isinstance(d, dict) or not isinstance(d.get("accounts"), list):
        return {"version": 1, "accounts": []}
    return d


def _save(d: dict) -> None:
    json_store.save(STORE_PATH, d)   # atomic; refuses the empty stand-in of a store that could not be read
    _TEXT.drop()


def _clean_kenh(v: Any) -> str:
    s = str(v or "").strip().lower()
    return s if s in channels.bot_token_ids() else ""


def _clean_label(v: Any) -> str:
    return " ".join(str(v or "").split())[:LABEL_MAX]


def _clean_external(v: Any) -> str:
    return str(v or "").strip().lstrip("@")[:120]


def _clean_brain(v: Any) -> str:
    return " ".join(str(v or "").split())[:200]


def _public(a: dict) -> dict:
    out = {k: v for k, v in a.items() if k not in ("token", "token_enc")}
    out["token_set"] = bool(a.get("token_enc"))
    out["kind"] = "bot"
    s = channels.spec(a.get("channel") or "")
    out["channel_label"] = s.nhan if s else str(a.get("channel") or "")
    out["logo"] = s.logo if s else ""
    out.setdefault("meta", {})
    # A channel may keep provider details in meta that the page must not see: `PUBLIC_META` lists what may leave.
    # Account settings the channel declares (`account_settings_spec`) are always kept: the form edits them.
    m = channels.module(a.get("channel") or "")
    keep = getattr(m, "PUBLIC_META", None)
    if isinstance(keep, (tuple, list, set, frozenset)):
        # `network` is the core's own record of the account's social network (see `covered_networks`).
        keep = set(keep) | {str(x.get("key")) for x in channels._account_settings(m)} | {"network"}
        out["meta"] = {k: v for k, v in (out["meta"] or {}).items() if k in keep}
    return out


# ============================================================
# Đọc
# ============================================================
def list_accounts(channel: str = "", brain: str = "") -> List[dict]:
    """`brain` rỗng = mọi brain (hành vi cũ, và là thứ mã nội bộ cần: poller phải thấy hết).

    With `brain`, only the accounts that belong to that brain by `brain_owners` (#2452): the account's own brain, else
    the brain of the bot serving it. An account nothing assigns (an old record whose owner the migration could not tell)
    belongs to the default brain: it is listed there and under "All brains" only, so a token still always has a screen
    where it can be deleted or given a bot.
    """
    k = str(channel or "").strip().lower()
    br = _clean_brain(brain)
    owners = brain_owners() if br else {}
    mine = _brain_matcher(br)
    out = []
    with _lock:
        for a in _load()["accounts"]:
            if k and a.get("channel") != k:
                continue
            if br and not mine(owners.get(f"{a.get('channel')}:{a.get('id')}", _clean_brain(a.get("brain")))):
                continue
            out.append(_public(a))
    return out


def brain_owners() -> Dict[str, str]:
    """Account key ("<channel>:<id>") -> the brain its card and its customer chats belong to, "" when nothing names one.

    #2452: the Chatbot pages of one brain showed another brain's personal Zalo, its bot name and its chats, because a
    personal Zalo connection lives on the Apps page and has no brain of its own, and accounts with no brain showed in
    every brain. Ownership is read from what is already stored, first match wins:
      1. the account's own brain in this store (set when a bot takes it, or chosen when it was added);
      2. the brain of the bot serving it now (`chatbot_store`), which is the only owner a personal Zalo connection has;
      3. the brain of the last bot that wrote in its chats (the inbox's own account row), for an account since deleted
         or left without a bot, so its history stays with the brain whose bot answered it.
    Covers the accounts of this store, every account a bot serves and every account the inbox has chats of. A key with
    "" belongs to the default brain (`in_brain`). Nothing is written."""
    import chatbot_store            # imports this module: asked here, not at the top
    import conversations
    bot_brain, serving = chatbot_store.brains_of_bots()
    own: Dict[str, str] = {}
    with _lock:
        for a in _load()["accounts"]:
            own[f"{a.get('channel')}:{a.get('id')}"] = _clean_brain(a.get("brain"))
    try:
        last_bot = conversations.account_bots()
    except Exception:       # noqa: BLE001 - an unreadable inbox has no chats to place
        last_bot = {}
    keys = set(own) | set(last_bot)
    # A served id this store does not hold is a personal Zalo connection (see `get_account`), keyed like `_ao_cua`.
    held = {k.partition(":")[2] for k in own}
    keys |= {f"zalo_personal:{aid}" for aid in serving if aid not in held}
    out = {}
    for key in keys:
        raw = key.partition(":")[2]
        out[key] = _clean_brain(own.get(key) or serving.get(raw) or bot_brain.get(last_bot.get(key) or "", ""))
    return out


def _brain_matcher(brain: str):
    """`owner -> bool`: does a record owned by `owner` belong to `brain`? An empty owner is the default brain's. The
    open brain is resolved once, each owner once per matcher (a list asks this for every account)."""
    br = _clean_brain(brain)
    target = brain_ident.canonical(br) if br else ""
    seen: Dict[str, bool] = {}

    def match(owner: Any) -> bool:
        if not br:
            return True
        o = _clean_brain(owner) or brain_ident.DEFAULT_ALIAS
        if o not in seen:
            seen[o] = o == br or (bool(target) and brain_ident.canonical(o) == target)
        return seen[o]
    return match


def in_brain(owner: Any, brain: str) -> bool:
    """True when a record owned by brain `owner` shows in the view of `brain`. Empty `brain` = every brain (the "All
    brains" switch, internal callers). Empty `owner` = the default brain (#2452)."""
    return _brain_matcher(brain)(owner)


def keys_of_other_brains(brain: str) -> List[str]:
    """Conversation account keys ("<channel>:<id>") that do NOT belong to `brain` (#1243, #2452).

    The Conversations list, its counts, the Stats tab and the inbox tools of a brain leave these out. Ownership is
    `brain_owners`: a personal Zalo connection belongs to the brain of the bot serving it, and an account nothing
    assigns (old records, chats of an account deleted with no bot left) belongs to the default brain, so those chats
    stay visible there and under "All brains" instead of in every brain. Empty `brain` = no filter."""
    br = _clean_brain(brain)
    if not br:
        return []
    mine = _brain_matcher(br)
    return sorted(k for k, owner in brain_owners().items() if not mine(owner))


def keys_of_brain(brain: str) -> List[str]:
    """Conversation account keys that DO belong to `brain`, by the same rule. Empty `brain` = none, never all. What is
    left from a deleted brain of that name (made_by.py) is the owner's alone, so it is not in the list."""
    br = _clean_brain(brain)
    mine = _brain_matcher(br)
    if not br:
        return []
    left = _left_keys()
    return sorted(k for k, owner in brain_owners().items() if mine(owner) and k not in left)


def _left_keys() -> set:
    """The keys of accounts left from a deleted brain (made_by.py), and of accounts that belong to no brain by themselves
    (a personal Zalo connection, a deleted account) and are served, or were last answered, by a bot that is."""
    import chatbot_store
    import conversations
    with _lock:
        rows = {f"{a.get('channel')}:{a.get('id')}": made_by.past(a) for a in _load()["accounts"]}
        homes = {f"{a.get('channel')}:{a.get('id')}" for a in _load()["accounts"] if _clean_brain(a.get("brain"))}
    old = [b for b in chatbot_store.list_bots() if made_by.past(b)]
    bots = {b["id"] for b in old}
    try:
        last = conversations.account_bots() if bots else {}
    except Exception:       # noqa: BLE001 - an unreadable inbox has no chats to place
        last = {}
    served = {f"{a.get('channel')}:{a.get('id')}" for b in old for a in b.get("accounts") or []}
    return {k for k, left in rows.items() if left} | (served - homes) | {k for k, b in last.items() if b in bots and k not in rows}


def _ao_cua(conn_id: str, label: str = "") -> dict:
    """Bản ảo của một tài khoản kênh kiểu "account" (Zalo cá nhân), cùng hình với `_public`."""
    s = channels.spec("zalo_personal")
    return {
        "id": conn_id, "channel": "zalo_personal", "label": label or (s.nhan if s else "Zalo"),
        "external_id": "", "brain": "", "meta": {}, "token_set": True, "kind": "account",
        "channel_label": (channels.nhan_giao_dien("zalo_personal") if s
                          else localefmt.chu("Zalo cá nhân", "Personal Zalo")), "logo": s.logo if s else "zalo",
        "ao": True,
    }


def tai_khoan_ao() -> List[dict]:
    """Tài khoản Zalo cá nhân đang có ở trang Ứng dụng, dưới dạng tài khoản kênh để CHỌN cho bot."""
    try:
        import zalo_personal_channel
        return [_ao_cua(str(a["id"]), a.get("label") or "") for a in zalo_personal_channel.tai_khoan()]
    except Exception:
        return []


def get_account(account_id: str) -> Optional[dict]:
    with _lock:
        for a in _load()["accounts"]:
            if a.get("id") == account_id:
                return _public(a)
    # Không có trong kho: có thể là kết nối Zalo cá nhân (chỉ tra khi trượt kho, để đường
    # thường - id `bot_...`/`acc_...` - không phải đọc cấu hình kết nối).
    for a in tai_khoan_ao():
        if a["id"] == account_id:
            return a
    return None


def get_token(account_id: str) -> str:
    """Token THẬT - chỉ cho mã nội bộ. TUYỆT ĐỐI không trả ra giao diện.

    Tài khoản ảo (Zalo cá nhân) không có token: trả chính id kết nối làm "chìa" để bộ giám sát
    coi là có thứ để chạy, và Transport dùng nó để tìm kết nối. Không phải bí mật gì.
    """
    with _lock:
        for a in _load()["accounts"]:
            if a.get("id") == account_id:
                return secrets_store.decrypt(a.get("token_enc", "")) or ""
    for a in tai_khoan_ao():
        if a["id"] == account_id:
            return account_id
    return ""


def owner_of(username: str, channel: str, exclude_id: str = "") -> Optional[dict]:
    """Tài khoản nào đang giữ đúng con bot này (so theo tên tài khoản từ getMe, THEO KÊNH).

    Một token chỉ được MỘT tiến trình long-polling; hai poller cùng token thì máy chủ trả 409
    và cả hai cùng chết. Tên tài khoản là không gian tên riêng của từng nền tảng.
    """
    u = _clean_external(username).lower()
    k = _clean_kenh(channel)
    if not u:
        return None
    with _lock:
        for a in _load()["accounts"]:
            if a.get("id") == exclude_id:
                continue
            if k and a.get("channel") != k:
                continue
            if _clean_external(a.get("external_id")).lower() == u:
                return _public(a)
    return None


# ============================================================
# Ghi
# ============================================================
def create_account(data: dict, account_id: str = "") -> tuple[Optional[str], str]:
    """Tạo tài khoản token. Trả (id, "") hoặc (None, lý do).

    `account_id` chỉ dùng khi DI TRÚ từ bot cũ (giữ id bot làm id tài khoản); bình thường để
    trống để sinh `acc_...`.
    """
    kenh = _clean_kenh(data.get("channel"))
    if not kenh:
        return None, (localefmt.chu(f"Kênh '{data.get('channel')}' không gắn được tài khoản token. Kênh có: ",
                                    f"Channel '{data.get('channel')}' cannot take a token account. Available channels: ")
                      + ", ".join(channels.bot_token_ids()))
    tok = str(data.get("token") or "").strip()
    if not tok:
        return None, localefmt.chu(f"Thiếu token {channels.nhan(kenh)}", f"Missing {channels.nhan(kenh)} token")
    ext = _clean_external(data.get("external_id"))
    trung = owner_of(ext, kenh) if ext else None
    if trung:
        return None, localefmt.chu(f"Bot {channels.nhan(kenh)} \"{ext}\" đã có ở tài khoản "
                                   f"\"{trung.get('label') or ext}\" rồi. Mỗi token một tài khoản.",
                                   f"{channels.nhan(kenh)} bot \"{ext}\" is already in account "
                                   f"\"{trung.get('label') or ext}\". One account per token.")
    with _lock:
        d = _load()
        aid = str(account_id or "").strip() or ("acc_" + uuid.uuid4().hex[:10])
        if any(a.get("id") == aid for a in d["accounts"]):
            return None, localefmt.chu("Trùng id tài khoản", "Duplicate account id")
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        a = {
            "id": aid, "channel": kenh,
            # BRAIN CHỦ của tài khoản. Thêm ở 0.62.4: trước đó tài khoản là toàn cục nên tab
            # Tài khoản bot trộn của mọi brain, nhìn không biết cái nào của mình (chủ repo báo
            # 21/09). Rỗng = chưa gán, hiện ở mọi brain cho tới khi có bot nhận.
            "brain": _clean_brain(data.get("brain")),
            "label": _clean_label(data.get("label")) or ext or channels.nhan(kenh),
            "external_id": ext,
            "token_enc": secrets_store.encrypt(tok),
            "meta": meta,
            "created_at": _now(), "updated_at": _now(),
        }
        if isinstance(data.get(made_by.KEY), dict):
            a[made_by.KEY] = dict(data[made_by.KEY])
        d["accounts"].append(a)
        _save(d)
        return aid, ""


_PATCHABLE = ("label", "token", "external_id", "meta", "brain")


def update_account(account_id: str, patch: dict) -> tuple[bool, str]:
    with _lock:
        d = _load()
        for a in d["accounts"]:
            if a.get("id") != account_id:
                continue
            if "external_id" in patch:
                ext = _clean_external(patch.get("external_id"))
                if ext and owner_of(ext, a.get("channel") or "", exclude_id=account_id):
                    return False, localefmt.chu(f"Bot \"{ext}\" đã có ở một tài khoản khác.",
                                                f"Bot \"{ext}\" is already in another account.")
                a["external_id"] = ext
            if "label" in patch:
                lb = _clean_label(patch.get("label"))
                if lb:
                    a["label"] = lb
            if "brain" in patch:
                # Chuyển tài khoản sang brain khác. Cho phép đặt về RỖNG (= chưa gán, hiện ở
                # mọi brain): đó là lối thoát khi lỡ gán nhầm vào một brain rồi xoá brain đó.
                a["brain"] = _clean_brain(patch.get("brain"))
            if "token" in patch:
                tok = str(patch.get("token") or "").strip()
                if tok:
                    a["token_enc"] = secrets_store.encrypt(tok)
            if "meta" in patch and isinstance(patch.get("meta"), dict):
                m = dict(a.get("meta") or {})
                m.update(patch["meta"])
                a["meta"] = m
            a["updated_at"] = _now()
            _save(d)
            return True, ""
    return False, LOI_KHONG_CO


def ghi_ten_that(account_id: str, ten: str) -> bool:
    """Ghi tên thật của tài khoản (tên Fanpage...) mà kênh vừa hỏi được lúc bot khởi động. Trả True nếu có đổi.

    Lưu vào `meta.bot_name`. Nhãn chỉ bị thay khi nó còn là nhãn tự sinh (rỗng, trùng id, hay tên kênh),
    không bao giờ đè nhãn người dùng tự đặt (tên viết tắt...). Chủ repo 19/11/2026: chip kênh trên thẻ bot
    hiện Page ID dạng số thay vì tên Trang, vì Trang gắn bằng cách dán token chỉ lưu id.
    """
    ten = _clean_label(ten)
    if not account_id or not ten:
        return False
    with _lock:
        d = _load()
        for a in d["accounts"]:
            if a.get("id") != account_id:
                continue
            m = dict(a.get("meta") or {})
            doi = False
            if m.get("bot_name") != ten:
                m["bot_name"] = ten
                a["meta"] = m
                doi = True
            nhan = str(a.get("label") or "")
            if nhan != ten and nhan in ("", str(a.get("external_id") or ""), channels.nhan(a.get("channel") or "")):
                a["label"] = ten
                doi = True
            if doi:
                a["updated_at"] = _now()
                _save(d)
            return doi
    return False


def delete_account(account_id: str) -> tuple[bool, str]:
    with _lock:
        d = _load()
        n = len(d["accounts"])
        d["accounts"] = [a for a in d["accounts"] if a.get("id") != account_id]
        if len(d["accounts"]) == n:
            return False, LOI_KHONG_CO
        _save(d)
        return True, ""


def ensure_from_bot(bot: dict) -> Optional[str]:
    """DI TRÚ: tài khoản cho một bản ghi bot cũ còn mang `token_enc`. Trả id tài khoản.

    Id tài khoản = id bot, để khoá `f"{kenh}:{bot_id}"` của kho hội thoại giữ nguyên. Chép
    thẳng `token_enc` (đã mã hoá) chứ không giải mã rồi mã hoá lại: máy không có key thì
    giải mã trả chuỗi rỗng và di trú xong bot mất token trong im lặng.
    """
    bid = str(bot.get("id") or "")
    if not bid or not bot.get("token_enc"):
        return None
    with _lock:
        d = _load()
        for a in d["accounts"]:
            if a.get("id") == bid:
                return bid
        kenh = _clean_kenh(bot.get("channel")) or (channels.bot_token_ids() or ("telegram",))[0]
        d["accounts"].append({
            "id": bid, "channel": kenh,
            "label": _clean_label(bot.get("name")) or channels.nhan(kenh),
            "external_id": _clean_external(bot.get("bot_username")),
            "token_enc": bot["token_enc"],
            "brain": _clean_brain(bot.get("brain")),
            "meta": {"di_tru_tu_bot": True},
            "created_at": float(bot.get("created_at") or _now()), "updated_at": _now(),
        })
        _save(d)
        return bid


def nhan_brain(account_id: str, brain: str, take_over: bool = False) -> bool:
    """Tài khoản CHƯA gán brain thì nhận brain này. Đã có chủ rồi thì không đụng, trừ khi `take_over`.

    Gọi khi một bot nhận tài khoản: brain của bot chính là brain của tài khoản. `take_over=True` chỉ dành cho kênh người
    dùng VỪA tick vào bot (27/11/2026: form bot hiện kênh của mọi brain, tick kênh của brain khác là tự chuyển nó sang
    brain của bot). Sửa bot mà không thêm kênh thì không bao giờ đổi chủ sau lưng.
    """
    br = _clean_brain(brain)
    if not account_id or not br:
        return False
    with _lock:
        d = _load()
        for a in d["accounts"]:
            cu = _clean_brain(a.get("brain"))
            if a.get("id") != account_id or (cu and not take_over) or (cu and brain_ident.same_brain(cu, br)):
                continue
            a["brain"] = br
            a["updated_at"] = _now()
            _save(d)
            return True
    return False


def dien_brain_con_thieu(brain_cua) -> int:
    """DI TRÚ một lần: điền `brain` cho tài khoản có trước 0.62.4. Trả số bản ghi đã điền.

    `brain_cua(account_id)` do NGƯỜI GỌI cấp (main.py, chỗ nhìn thấy cả `chatbot_store`). Module
    này không tự tra bot được: `chatbot_store` đã import nó, tra ngược là vòng import.

    Không suy ra được (không bot nào trực) thì để RỖNG chứ không đoán đại vào brain mặc định:
    tài khoản rỗng brain hiện ở mọi brain, nên người dùng vẫn thấy và gắn lại được; đoán sai
    thì nó biến mất khỏi đúng cái brain mà người ta đang tìm.
    """
    n = 0
    with _lock:
        d = _load()
        for a in d["accounts"]:
            if "brain" in a:
                continue
            br = ""
            try:
                br = _clean_brain(brain_cua(a.get("id") or ""))
            except Exception:      # noqa: BLE001 - tra hỏng thì để rỗng, đừng chặn khởi động
                br = ""
            a["brain"] = br
            n += 1
        if n:
            _save(d)
    return n
