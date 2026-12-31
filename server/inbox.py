"""Hòm thư của Javis - nơi MỌI kết quả chạy nền tìm được đường về với người dùng.

Vì sao có file này
==================
Trước bản này, việc nền báo kết quả qua đúng ba đường và đường nào cũng hụt một chỗ:

  - Việc Kanban / loop: `_notify_owner` đẩy vào ĐÚNG khung chat web đã giao việc. Tin nằm
    trong kho phiên, F5 vẫn còn - nhưng nếu người dùng đang mở một hội thoại KHÁC, hoặc đã
    đóng tab từ nửa tiếng trước, thì không có gì báo rằng kết quả đã về. Muốn biết thì phải
    tự nhớ là mình có giao việc, rồi tự đi bấm lại đúng hội thoại đó.
  - Nhắc hẹn: chỉ đi Telegram/Zalo. Chưa đấu bot thì `reminders.py` CHẶN KHÔNG CHO TẠO
    (xem `notify_ready`) - vì tạo ra một cái nhắc không có đường báo là tạo ra sự im lặng.
  - Chuông "Thông báo" trên navbar: là kênh PHÁT TIN một chiều (bản cập nhật + tin cộng
    đồng kéo từ GitHub), không phải hộp thư riêng của người dùng.

Hòm thư đóng cả ba lỗ bằng một ý duy nhất: **kết quả nào cũng để lại một mẩu thư**, bất kể
nó được gửi đi bằng kênh gì. Kênh (chat web / Telegram / Zalo / push trình duyệt) là chuông
cửa - hụt cũng không sao. Hòm thư là SỰ THẬT BỀN: còn sau F5, còn khi đóng tab, thấy được
từ máy khác vì nó nằm ở server chứ không phải localStorage.

Vì thế trạng thái đã-đọc cũng nằm ở server. Chuông "Thông báo" cũ giữ đã-đọc trong
localStorage - hợp lý với changelog (ai đọc trên máy nấy), nhưng sai với thư riêng: điện
thoại và máy tính sẽ đếm lệch nhau, xoá dữ liệu trình duyệt là mất sạch.

Mỗi mẩu thư mang theo ĐỊA CHỈ của nội dung thật (`session_id` + `channel`), nên bấm vào là
quay về đúng hội thoại đã hỏi, ở ĐÚNG TRANG của nó - chứ không mở một hội thoại mới rỗng
không có ngữ cảnh gì, và cũng không đổ hội thoại của một trợ lý vào khung chat của bộ não
chính.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
import uuid
from pathlib import Path

from config import STATE_DIR
import identity
from notice_text import plain_links  # a title keeps a markdown link's words only (22/11/2026)

STORE = STATE_DIR / "inbox.json"

# Ghi từ nhiều nơi (endpoint, scheduler nền, thread bot) → khoá quanh cả chu trình
# load-modify-save, đúng lối mcp_store đang dùng.
_LOCK = threading.RLock()

# Trần số thư giữ lại. Hòm thư là chỗ LIẾC xem có gì mới, không phải kho lưu trữ - nội dung
# thật vẫn nằm nguyên trong hội thoại. Giữ vô hạn thì file phình mãi mà không ai đọc tới.
MAX_ITEMS = 300
OLD_BODY_CHARS = 300      # of an unread item older than the page asked for (`danh_sach`, all_unread)

# Loại thư. Chia làm hai nhóm ở giao diện: "Của tôi" (answer/report) và "Tin tức" (system).
#   answer  - Javis trả lời một việc BẠN giao (task Kanban, câu hỏi chạy nền)
#   report  - báo cáo định kỳ tự chạy (loop, nhắc hẹn) - bạn không hỏi lúc đó
#   system  - Javis tự nói (lỗi việc nền, cảnh báo hết hạn mức...)
KINDS = ("answer", "report", "system")

# Tiêu đề cắt ngắn cho vừa một dòng thẻ; thân thư cắt cho vừa cái xem trước.
MAX_TITLE = 120
MAX_BODY = 600
MAX_SUMMARY = 160


def _load() -> dict:
    try:
        raw = STORE.read_text(encoding="utf-8")
    except OSError:
        return {"version": 1, "items": []}
    try:
        d = json.loads(raw)
    except Exception as e:
        # File hỏng: đừng ném lỗi lên tận endpoint làm chết cả chuông. Báo ra stderr rồi
        # coi như hòm rỗng - mất thư cũ còn hơn mất luôn hòm.
        print(f"[inbox] hỏng {STORE.name}: {type(e).__name__}: {e}", file=sys.stderr)
        return {"version": 1, "items": []}
    if not isinstance(d, dict):
        return {"version": 1, "items": []}
    d.setdefault("version", 1)
    if not isinstance(d.get("items"), list):
        d["items"] = []
    return d


def _save(d: dict) -> bool:
    # A dismissed or evicted notice must also lose any pending payload.
    if d.get("retries"):
        live = {item["id"] for item in d["items"] if item.get("id")}
        d["retries"] = {k: v for k, v in d["retries"].items() if k in live}
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STORE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STORE)
        return True
    except OSError as e:
        print(f"[inbox] ghi {STORE.name} lỗi: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def record_delivery(item_id, web, external, retry=None):
    """Keep the receipt on the notice, never the retry address or full report."""
    with _LOCK:
        d = _load()
        item = next((r for r in d["items"] if r.get("id") == item_id), None)
        if item is None:
            return
        item["delivery"] = {"web": web, "external": external}
        if external != "sent":
            # Keep a failed delivery visible even when the web chat has its own dot.
            # Preserve the read/quiet flags: this is not a second bell or push.
            item.pop("hidden", None)
        if retry:
            d.setdefault("retries", {})[item_id] = retry
        _save(d)


def claim_retry(item_id=None, user=None):
    """Take one due retry, or a duplicate producer's own report. Fail closed
    across a crash during a send: an unknown delivery must not be replayed."""
    with _LOCK:
        d = _load()
        now = time.time()
        for row in d["items"]:
            key = row.get("id")
            retry = d.get("retries", {}).get(key)
            if not retry or (item_id and (key != item_id or recipient(row) != user)):
                continue
            if not item_id and retry["due"] > now:
                continue
            del d["retries"][key]
            expired = now - row["ts"] > 3600
            row["delivery"]["external"] = "failed" if expired else "unconfirmed"
            if not _save(d):
                return None
            if not expired:
                return key, recipient(row), row["delivery"]["web"], retry
            return None


def recipient(item) -> str:
    """The account a stored item is for: its `user_id`, the owner when it has none (every item made before the field
    existed, and every item of a single-user install)."""
    return identity.created_by((item or {}).get("user_id"))


def _for(item, user) -> bool:
    """Is this item one `user` may see and change. `user=None` asks for no filter: the server working on the whole
    store. A route always passes the account that is asking, so one account never reads or marks another's."""
    return user is None or recipient(item) == identity.created_by(user)


def _title_from_text(text: str) -> str:
    """Rút tiêu đề từ chính nội dung: dòng đầu CÓ CHỮ, bỏ dấu markdown.

    Người gọi (`_notify_owner`) chỉ có một khối văn bản, không có trường tiêu đề riêng.
    Lấy dòng đầu là đủ dùng và luôn đúng ngôn ngữ của nội dung, không phải bịa ra một
    nhãn chung chung kiểu "Việc nền đã xong" cho mọi thứ.

    Bỏ dấu nhấn markdown ở CẢ HAI ĐẦU chứ không riêng đầu dòng: tiêu đề này đi thẳng ra
    thông báo đẩy của hệ điều hành, nơi không ai dịch markdown cả. Câu trả lời của Javis hay
    mở đầu bằng "**Nhắc bạn:** ..." nên cắt kiểu cũ (chỉ lstrip) để lại đúng cái đuôi "**"
    lơ lửng giữa tiêu đề trên màn hình khoá điện thoại.
    """
    for dong in str(text or "").splitlines():
        s = dong.strip().lstrip("#*->•").strip()
        # Chỉ gỡ KÝ HIỆU nhấn (đậm, nghiêng dạng __, mã inline), không đụng dấu câu: một
        # tiêu đề mất dấu hai chấm hay dấu ngoặc thì đọc còn khó hơn là thừa hai ngôi sao.
        s = plain_links(re.sub(r"\*\*|__|`", "", s)).strip()
        if s:
            return s[:MAX_TITLE]
    import localefmt
    return localefmt.chu("Javis vừa gửi một tin", "Javis just sent a message")


def _same_line(a: str, b: str) -> bool:
    """True when two lines say the same thing once punctuation, marks, spaces and case are ignored, or one is the
    start of the other (a title cut at MAX_TITLE). Owner, 2026-11-19: such a summary is not shown under its title."""
    fa = "".join(ch for ch in str(a or "").lower() if ch.isalnum())
    fb = "".join(ch for ch in str(b or "").lower() if ch.isalnum())
    return bool(fa and fb) and (fa.startswith(fb) or fb.startswith(fa))


def add(text: str, *, kind: str = "answer", session_id: str = "", brain: str = "",
        source: str = "", label: str = "", title: str = "", read: bool = False,
        channel: str = "", dedup: str = "", routing: str = "", group: str = "", level: str = "", sig: str = "",
        filtered: bool = False, why: str = "", summary: str = "", hidden: bool = False,
        user_id=None) -> dict:
    """Bỏ MỘT mẩu thư vào hòm. Trả về thư vừa tạo.

    `user_id` is the account the notice is for; left out, it is whoever is acting now (identity.py), which for a
    background job is the account that queued it. Kept on the item only when it is not the owner: an item without
    the key is the owner's. A `system` notice (an update, a backup that failed, an engine that signed out) is about
    the install, so with no `user_id` given it is the owner's whoever happened to be acting when it was raised.

    `text` là nguyên văn nội dung đã gửi cho người dùng; hòm thư chỉ giữ bản cắt ngắn để
    xem trước, còn bản đầy đủ nằm trong hội thoại mà `session_id` trỏ tới.

    `read=True` bỏ thư vào hòm nhưng KHÔNG tính vào số chưa đọc, tức là không nổi chấm đỏ
    trên chuông. Dùng cho tin đáng LƯU nhưng không đáng gọi người dùng dậy: việc nền chạy
    xong trót lọt (kết quả đã rơi thẳng vào khung chat rồi). Chủ repo chốt 01/09/2026 sau
    khi chuông kêu liên hồi giữa lúc đang chat: chỉ việc BỊ CHẶN hoặc CHỜ DUYỆT mới đáng
    kêu, vì đó là thứ cần anh ra tay. Thư vẫn nằm nguyên trong danh sách chuông để mở ra
    xem lại được.
    """
    item = {
        "id": uuid.uuid4().hex[:12],
        "kind": kind if kind in KINDS else "answer",
        "title": (plain_links(title).strip()[:MAX_TITLE] or _title_from_text(text)) if title else _title_from_text(text),
        "body": str(text or "").strip()[:MAX_BODY],
        "ts": time.time(),
        "read": bool(read),
        "session_id": str(session_id or ""),
        "brain": str(brain or ""),
        "source": str(source or ""),
        "label": str(label or "")[:MAX_TITLE],
        # KÊNH của hội thoại đích ("web", "telegram", "agent:<slug>", "workflow:<slug>"...).
        # Có nó thì lúc bấm vào mẩu thư, dashboard mở ĐÚNG TRANG chứa hội thoại đó: hội thoại
        # của một trợ lý phải mở ở trang Cộng sự, không phải đổ vào khung chat của bộ não
        # chính - đổ nhầm thì tin gõ tiếp bay vào phiên của trợ lý mà người dùng không hay
        # (đúng lỗi bản 0.59.15 đã chữa cho đường rời trang).
        "channel": str(channel or ""),
    }
    # `dedup` (0.186.0): a retried report (a reminder sent again after a crash, a job reported twice) carries the
    # same key; the first item stands and the caller learns it was a repeat (`duplicate`), so no channel rings twice.
    # `routing` (0.186.0): why the report could not be delivered to a chat ("no_target": no chat and no source brain),
    # kept so the owner sees it in the bell instead of Javis guessing a recipient.
    # 2026-11-19: one plain line under the title (the run's own JAVIS_NOTIFY line, or the first reporting line of the
    # text). The card shows it instead of the raw start of the text, which often repeated the title word for word.
    who = identity.creator(identity.OWNER_ID if (user_id is None and item["kind"] == "system") else user_id)
    if who:
        item["user_id"] = who
    summary = " ".join(str(summary or "").split())[:MAX_SUMMARY]
    if summary and not _same_line(summary, item["title"]):
        item["summary"] = summary
    # 2026-11-19 (owner): an answer that sits in a chat with its own unread dot is not shown in the bell. It is still
    # filed, hidden and read, so its `dedup` key keeps a retried report from being posted twice.
    if hidden:
        item["hidden"] = True
        item["read"] = True
    if dedup:
        item["dedup"] = str(dedup)[:200]
    if routing:
        item["routing"] = str(routing)[:40]
    # 0.403.0 (notify_policy): what the notice is about, how serious it is, its kind, and whether Javis Core's rules kept
    # it out of the main list ("filtered", shown under "Filtered" in the bell, always already read).
    if group:
        item["group"] = str(group)[:20]
    if level:
        item["level"] = str(level)[:12]
    if sig:
        item["sig"] = str(sig)[:100]
    if filtered:
        item["filtered"] = True
        item["read"] = True
        if why:
            item["why"] = str(why)[:12]
    with _LOCK:
        d = _load()
        if dedup:
            cu = next((it for it in d["items"] if it.get("dedup") == item["dedup"] and recipient(it) == recipient(item)), None)
            if cu is not None:
                return {**cu, "duplicate": True}
        d["items"].append(item)
        # The cap is per account: one account's noisy jobs must not push another account's notices out.
        mine = [it for it in d["items"] if recipient(it) == recipient(item)]
        if len(mine) > MAX_ITEMS:
            # Cắt từ ĐẦU (cũ nhất) và chỉ cắt thư ĐÃ ĐỌC trước; thư chưa đọc là thứ người
            # dùng còn nợ, xoá nó đi là xoá đúng cái đáng giữ nhất.
            thua = len(mine) - MAX_ITEMS
            giu, bo = [], 0
            for it in mine:
                if bo < thua and it.get("read"):
                    bo += 1
                    continue
                giu.append(it)
            # Vẫn quá trần (toàn thư chưa đọc) thì đành cắt cũ nhất.
            keep = {id(it) for it in giu[-MAX_ITEMS:]}
            d["items"] = [it for it in d["items"] if recipient(it) != recipient(item) or id(it) in keep]
        _save(d)
    return item


def danh_sach(limit: int = 50, include_hidden: bool = False, user=None, all_unread: bool = False) -> list:
    """Thư MỚI NHẤT trước. `limit` chặn trên để panel không phải tải cả trăm mẩu. Hidden items (answers shown by a chat's
    own red dot, 2026-11-19) are left out unless `include_hidden`. `user`: only that account's items (see `_for`).

    `all_unread` (2026-12-27, the bell): the unread items older than the newest `limit` come too. The badge counts
    every unread item, so one that newer read or filtered notices pushed out of the list kept the red dot on, with
    nothing in the panel to press. At most MAX_ITEMS per account, like the store, with only the start of their text:
    the panel shows a line of it, and hundreds of full reports would make every opening of the bell heavy."""
    with _LOCK:
        items = [x for x in (_load().get("items") or []) if (include_hidden or not x.get("hidden")) and _for(x, user)]
    items.sort(key=lambda x: float(x.get("ts") or 0), reverse=True)
    n = max(1, int(limit or 50))
    older = [x for x in items[n:] if not x.get("read")] if all_unread else []
    return items[:n] + [dict(x, body=str(x.get("body") or "")[:OLD_BODY_CHARS]) for x in older]


def so_chua_doc(user=None) -> int:
    with _LOCK:
        return sum(1 for x in (_load().get("items") or []) if not x.get("read") and _for(x, user))


def danh_dau_doc(item_id: str, user=None) -> bool:
    with _LOCK:
        d = _load()
        for it in d.get("items") or []:
            if str(it.get("id")) == str(item_id) and _for(it, user):
                if it.get("read"):
                    return True
                it["read"] = True
                _save(d)
                return True
    return False


def mark_read_many(ids, user=None) -> int:
    """Mark these items read (the bell: one press, or "Mark these read" for one kind). Returns how many changed."""
    want = {str(i) for i in list(ids or [])[:MAX_ITEMS] if i}
    if not want:
        return 0
    with _LOCK:
        d = _load()
        n = 0
        for it in d.get("items") or []:
            if str(it.get("id")) in want and not it.get("read") and _for(it, user):
                it["read"] = True
                n += 1
        if n:
            _save(d)
        return n


def doc_het(user=None) -> int:
    """Đánh dấu đã đọc tất cả. Trả về số thư vừa đổi trạng thái."""
    with _LOCK:
        d = _load()
        n = 0
        for it in d.get("items") or []:
            if not it.get("read") and _for(it, user):
                it["read"] = True
                n += 1
        if n:
            _save(d)
        return n


def doc_theo_phien(session_id: str, user=None) -> int:
    """Đã mở hội thoại nào thì thư của hội thoại đó coi như đã đọc.

    Không có nhát này thì một kết quả bị đếm hai lần: người dùng đọc nó trong khung chat
    rồi mà chuông vẫn nhắc, và cách duy nhất để tắt là vào hòm bấm thêm một lần nữa.
    """
    sid = str(session_id or "").strip()
    if not sid:
        return 0
    with _LOCK:
        d = _load()
        n = 0
        for it in d.get("items") or []:
            if not it.get("read") and str(it.get("session_id")) == sid and _for(it, user):
                it["read"] = True
                n += 1
        if n:
            _save(d)
        return n


def read_by_dedup(key: str) -> int:
    """Mark read the notices filed under `key` (18/11/2026: a team approval request the owner already answered, so the
    bell stops asking). Returns how many changed."""
    key = str(key or "").strip()[:200]
    if not key:
        return 0
    with _LOCK:
        d = _load()
        n = 0
        for it in d.get("items") or []:
            if not it.get("read") and it.get("dedup") == key:
                it["read"] = True
                n += 1
        if n:
            _save(d)
        return n


def forget_refs(keys) -> int:
    """Drop the notices filed under these keys, whoever they are for: what they quote was taken down. Returns how many
    went."""
    keys = {str(k or "").strip()[:200] for k in keys or ()} - {""}
    if not keys:
        return 0
    with _LOCK:
        d = _load()
        items = d.get("items") or []
        keep = [x for x in items if x.get("dedup") not in keys]
        if len(keep) == len(items):
            return 0
        d["items"] = keep
        _save(d)
        return len(items) - len(keep)


def restate(key: str, *, title: str = "", summary: str = "", closed: bool = False) -> bool:
    """Bring the card filed under `key` up to date instead of adding another one for the same thing (issue #2784: a
    scheduled job that keeps failing). `closed`: it is over, so the card is read and no longer urgent. False when the
    card is gone; it is not made again, whoever removed it was done with it."""
    with _LOCK:
        d = _load()
        it = next((x for x in d.get("items") or [] if key and x.get("dedup") == str(key)[:200]), None)
        if it is None:
            return False
        it["ts"] = time.time()
        if title:
            it["title"] = plain_links(title).strip()[:MAX_TITLE]
        if summary:
            it["summary"] = " ".join(summary.split())[:MAX_SUMMARY]
        if closed:
            it.update(read=True, level="info")
        return _save(d)


def lay(item_id: str, user=None) -> dict:
    """One item by id, {} when it is gone (or is another account's, when `user` is given)."""
    with _LOCK:
        return dict(next((x for x in (_load().get("items") or [])
                          if str(x.get("id")) == str(item_id) and _for(x, user)), {}) or {})


def phan_hoi(item_id: str, value: str = "", axis: str = "", user=None) -> dict:
    """The owner's reaction to one item (0.403.0): a Resonance emoji (`value`) and/or "needed" / "not_needed" (`axis`).
    Empty both = take the reaction back. Returns the item as saved, {} when it is gone."""
    with _LOCK:
        d = _load()
        for it in d.get("items") or []:
            if str(it.get("id")) == str(item_id) and _for(it, user):
                if value or axis:
                    it["reaction"] = {"value": str(value or ""), "axis": str(axis or ""), "ts": time.time()}
                else:
                    it.pop("reaction", None)
                _save(d)
                return dict(it)
    return {}


def xoa(item_id: str, user=None) -> bool:
    with _LOCK:
        d = _load()
        truoc = len(d.get("items") or [])
        d["items"] = [x for x in (d.get("items") or []) if str(x.get("id")) != str(item_id) or not _for(x, user)]
        if len(d["items"]) == truoc:
            return False
        _save(d)
        return True


def forget_user(user_id) -> int:
    """Drop every item addressed to an account that was removed (accounts.remove), so a later account with the same id
    does not find them in its bell. The owner's items are never touched. Returns how many went."""
    uid = identity.creator(user_id)
    if not uid:
        return 0
    with _LOCK:
        d = _load()
        items = d.get("items") or []
        keep = [x for x in items if recipient(x) != uid]
        if len(keep) == len(items):
            return 0
        d["items"] = keep
        _save(d)
        return len(items) - len(keep)


# ── read state of the shared news (releases, announcements), 0.187.0 ─────────────────────────────────────────────
#
# The "News" tab is computed for everyone (`GET /notifications`), so the items are not stored once per person; only
# WHICH of them this account has read is. It used to live in each browser's localStorage, so the phone and the
# laptop disagreed. One instance has one account (the owner), so one file holds that account's read set; reading on
# one device clears it on every device, and switching brains changes nothing.
NEWS_STORE = STATE_DIR / "news_read.json"
NEWS_MAX = 500


def _news_load() -> dict:
    try:
        d = json.loads(NEWS_STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    ids = d.get("read") if isinstance(d, dict) else None
    return {"read": [str(x) for x in ids] if isinstance(ids, list) else [],
            "initialized": bool(isinstance(d, dict) and d.get("initialized"))}


def news_state() -> dict:
    with _LOCK:
        return _news_load()


def news_mark(ids, *, initialized: bool = False) -> dict:
    """Add `ids` to the read set (newest kept, capped). `initialized` records that the first-run pass is done."""
    with _LOCK:
        d = _news_load()
        seen = set(d["read"])
        for x in ids or []:
            x = str(x or "").strip()[:200]
            if x and x not in seen:
                d["read"].append(x)
                seen.add(x)
        d["read"] = d["read"][-NEWS_MAX:]
        if initialized:
            d["initialized"] = True
        tmp = NEWS_STORE.with_name(NEWS_STORE.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(NEWS_STORE)
        return d


def get(item_id: str, user=None):
    """One inbox item by id, or None (also when it is another account's and `user` is given)."""
    with _LOCK:
        return next((it for it in _load()["items"] if it.get("id") == str(item_id or "") and _for(it, user)), None)
