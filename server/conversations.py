"""Kho hội thoại KHÁCH HÀNG (Conversation DB) - xương sống của Chatbot V2 / Hộp thư hội thoại.

Mọi tin nhắn khách gửi tới một bot chuyên trách (Telegram, Zalo Bot) hoặc tới tài khoản Zalo
cá nhân đã nối đều được các adapter kênh chuẩn hoá về MỘT sự kiện chung rồi đổ vào đây:

    Channel Account  ->  Customer  ->  Conversation  ->  Message

Vì sao là một kho RIÊNG chứ không đọc từ `sessions` (kho phiên chat):

  - Kho phiên xoay quanh PHIÊN của một engine; ở đó khách chỉ là một chuỗi nằm trong khoá
    phiên (`bot:<id>:<chat>`). Hộp thư cần một thực thể KHÁCH HÀNG xuyên suốt các kênh, biết
    kênh nào, ai gửi, tin nào là tin khách, tin nào là tin bot hay tin người thật - kho phiên
    không có chỗ cho những cột đó, và thêm vào bảng dùng chung chỉ để phục vụ một tính năng là
    cách làm bảng phình ra không kiểm soát.
  - Zalo cá nhân KHÔNG đi qua engine (tin đọc từ MCP rồi lưu thẳng), nên không có phiên nào.
  - Đây là nền cho CRM, tự động hoá và phân tích về sau: schema cố ý để sẵn `tags`, `note`,
    `metadata` để gói nâng cao cắm vào mà không phải đập lại.

Ba luật của kho:

  1. **Chỉ lưu từ lúc kênh được nối**, không đồng bộ lịch sử cũ. Text là dữ liệu chính; file,
     ảnh, tiếng chỉ giữ mô tả và đường dẫn tạm (media dọn theo hạn riêng, xem `media_gc`).
  2. **Ghi không bao giờ làm gãy lượt trả lời khách.** Mọi lỗi ở đây nuốt vào stderr.
  3. **Chống trùng theo id tin của kênh** (`external_message_id`): adapter đọc lại cùng một
     tin (poll trùng, khởi động lại) không sinh hai dòng.

Tên file cố ý KHÔNG phải `conversations.db`: tên đó đã thuộc về kho phiên (`sessions.py`).
"""
from __future__ import annotations

import copy
import json
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import STATE_DIR
import sqlite_tune

DB_PATH = STATE_DIR / "customer_conversations.sqlite3"

# Kênh mà kho hiểu. Adapter mới chỉ cần chuẩn hoá về sự kiện chung và dùng một giá trị ở đây.
# Kênh kho hiểu = SỔ ĐĂNG KÝ KÊNH (server/channels). Trước 0.61.0 danh sách này chép tay ở đây
# (kèm vài kênh "chừa chỗ" chưa có adapter); nay thêm kênh là thêm một module ở sổ, kho tự nhận.
import channels as _channels   # noqa: E402  (nhẹ: sổ không kéo httpx hay MCP lúc import)

# Snapshots of the registry when this module loaded, kept for old callers. Never check a channel against them: a Store
# pack can add a channel while Javis runs (#1633), and its messages must reach the inbox without a restart. Ask the
# registry instead (`_channels.ids()`, `channel_label`), which follows pack changes.
KENH = _channels.ids()
KENH_NHAN = _channels.nhan_theo_id()


def channel_label(channel: str) -> str:
    """The display name of a channel, read live from the registry (a pack channel added after start-up included)."""
    c = str(channel or "")
    return _channels.nhan_theo_id().get(c, c)
NGUOI_GUI = ("customer", "ai", "human", "system")
LOAI_TIN = ("text", "image", "file", "audio", "video", "sticker", "reaction", "other")
# "draft" (Chatbot v5, 2026-10-28): the bot writes its reply but does not send it; the reply waits in the conversation's
# `metadata.draft` for the owner to send, rewrite or drop (see `save_draft`).
CHE_DO = ("ai", "human", "waiting", "closed", "draft")
CHE_DO_DEFAULT = "ai"

MAX_CHU = 8_000          # trần độ dài một tin lưu lại
GIU_TIN_NHOM = 1000      # 0.65.12: mỗi NHÓM chỉ giữ chừng này tin gần nhất. Chat riêng với khách vẫn lưu hết (chủ chốt 30/09/2026).
                         # 0.396.0: raised from 100 to 1000 at the owner's request (29/10/2026).
NGAY_GIU_SAO_LUU = 14    # bản sao lưu trước khi cắt nhóm cũ tự xoá sau chừng này ngày: giữ mãi thì lời của người lạ vẫn nằm đó, trái mục đích cắt
MAX_TEN = 120
MAX_DANH_SACH = 200      # trần một trang danh sách hội thoại
MAX_PICKER = 1000        # rows of the bot form's chat picker (every group of an account, issue #2714)
MAX_TIN_MOT_LAN = 500    # trần một trang tin nhắn
# Display order of a conversation's messages. A live message has no `seq`, so it sorts by its id (written order), as it
# always did. A message imported from the Zalo history into a chat that already had messages gets a `seq` below the
# chat's first one (`first_order`), so it shows above them even though its id is newer (owner, 08/11/2026: "Nhập tin
# cũ" skipped every chat that already had a message, so on an account the inbox already watched it imported nothing).
# Only ever compared inside one conversation.
ORDER_KEY = "COALESCE(seq, id)"
# The time the inbox list sorts by (the expression of index ix_conv_order: keep the two spelled the same).
_LIST_TIME = "COALESCE(last_message_at, updated_at)"
_LIST_TIME_C = "COALESCE(c.last_message_at, c.updated_at)"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_accounts(
    id TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    external_account_id TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    bot_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS customers(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_account_id TEXT NOT NULL,
    external_user_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    avatar_url TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(channel_account_id, external_user_id)
);
CREATE TABLE IF NOT EXISTS conversations(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_account_id TEXT NOT NULL,
    customer_id INTEGER,
    bot_id TEXT NOT NULL DEFAULT '',
    external_chat_id TEXT NOT NULL,
    chat_type TEXT NOT NULL DEFAULT 'private',
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    mode TEXT NOT NULL DEFAULT 'ai',
    last_message TEXT NOT NULL DEFAULT '',
    last_message_at REAL,
    last_sender_type TEXT NOT NULL DEFAULT '',
    unread_count INTEGER NOT NULL DEFAULT 0,
    message_count INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    network TEXT NOT NULL DEFAULT '',
    UNIQUE(channel_account_id, external_chat_id)
);
CREATE INDEX IF NOT EXISTS ix_conv_last ON conversations(last_message_at);
CREATE INDEX IF NOT EXISTS ix_conv_bot ON conversations(bot_id, last_message_at);
CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    external_message_id TEXT NOT NULL DEFAULT '',
    sender_type TEXT NOT NULL,
    sender_id TEXT NOT NULL DEFAULT '',
    sender_name TEXT NOT NULL DEFAULT '',
    message_type TEXT NOT NULL DEFAULT 'text',
    text TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_msg_conv ON messages(conversation_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_msg_ext
    ON messages(conversation_id, external_message_id) WHERE external_message_id != '';
CREATE TABLE IF NOT EXISTS sync_state(
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS inbox_tags(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT 'gray',
    position INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_tags(
    conversation_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY(conversation_id, tag_id)
);
CREATE INDEX IF NOT EXISTS ix_conv_tag ON conversation_tags(tag_id, conversation_id);
-- Zalo label sync (zalo_label_sync.py): what both sides had after the last sync. `name`/`color` as Zalo had them,
-- `tag_name`/`tag_color` as Javis had them; per chat the tag of its Zalo label (0 = none) and all its tags ("3,7").
CREATE TABLE IF NOT EXISTS zalo_label_links(
    account_id TEXT NOT NULL,
    label_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    color TEXT NOT NULL,
    tag_name TEXT NOT NULL,
    tag_color TEXT NOT NULL,
    made INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(account_id, label_id)
);
CREATE TABLE IF NOT EXISTS zalo_label_chats(
    conversation_id INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL,
    tag_id INTEGER NOT NULL DEFAULT 0,
    tags TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS deleted_chats(
    channel_account_id TEXT NOT NULL,
    external_chat_id TEXT NOT NULL,
    deleted_at REAL NOT NULL,
    PRIMARY KEY(channel_account_id, external_chat_id)
);
"""

_lock = threading.RLock()
_db: Optional[sqlite3.Connection] = None
_db_path: Optional[Path] = None


# ============================================================
# Kết nối
# ============================================================
def _conn() -> sqlite3.Connection:
    """Mở (một lần) kết nối tới kho. Đường dẫn tính lúc gọi để test đổi STATE_DIR được."""
    global _db, _db_path
    with _lock:
        path = Path(DB_PATH)
        if _db is not None and _db_path == path:
            return _db
        if _db is not None:
            try:
                _db.close()
            except Exception:
                pass
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        sqlite_tune.normal_if_wal(db)   # 2026-11-10: no fsync per commit, see sqlite_tune.py
        db.execute("PRAGMA busy_timeout=5000")
        db.executescript(_SCHEMA)
        _nang_cap(db)
        db.commit()
        _db, _db_path = db, path
        _KEPT_READS.clear()
        return db


def _nang_cap(db: sqlite3.Connection) -> None:
    """Thêm cột cho kho cũ. `CREATE TABLE IF NOT EXISTS` không đụng bảng đã có, nên cột mới phải ALTER riêng."""
    cot = {r[1] for r in db.execute("PRAGMA table_info(customers)").fetchall()}
    if "phone" not in cot:
        # 0.216.0: số điện thoại của khách (dạng 0xxxxxxxxx), để ô tìm kiếm của hòm thư tìm theo số.
        db.execute("ALTER TABLE customers ADD COLUMN phone TEXT NOT NULL DEFAULT ''")
    db.execute("CREATE INDEX IF NOT EXISTS ix_khach_sdt ON customers(phone) WHERE phone != ''")
    # Owner, 2026-11-07 ("trang chatbot, hội thoại, bot và thống kê load rất lâu"): every count by time ("messages today"
    # on the inbox and on each bot card, refreshed every 5 seconds, and the Stats tab) read the WHOLE messages table,
    # which grows by a thousand rows per busy Zalo group. One range index per access path; built once on an old store.
    db.execute("CREATE INDEX IF NOT EXISTS ix_msg_time ON messages(created_at)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_msg_conv_time ON messages(conversation_id, created_at)")
    if "seq" not in {r[1] for r in db.execute("PRAGMA table_info(messages)").fetchall()}:
        # Display order of a message imported from the history into a chat that already had messages (see ORDER_KEY).
        db.execute("ALTER TABLE messages ADD COLUMN seq REAL")
    db.execute(f"CREATE INDEX IF NOT EXISTS ix_msg_conv_order ON messages(conversation_id, {ORDER_KEY})")
    cot_hoi_thoai = {r[1] for r in db.execute("PRAGMA table_info(conversations)").fetchall()}
    if "pinned" not in cot_hoi_thoai:
        # 0.223.0: chủ ghim một cuộc chat lên đầu hòm thư, như ghim hội thoại ở trang Trò chuyện.
        db.execute("ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
    if "contact" not in cot_hoi_thoai:
        # Phone number or email the customer left in their own messages (inbox filter "has phone/email"). Filled on write
        # by `ghi_su_kien`; an old store is scanned once here so conversations from before the column count too.
        db.execute("ALTER TABLE conversations ADD COLUMN contact TEXT NOT NULL DEFAULT ''")
        _backfill_contact(db)
    if "email" not in cot_hoi_thoai:
        # 2026-11-30: the email kept apart from `contact` (which holds the phone when there is one), so the Info panel
        # shows and edits a phone and an email side by side. Seeded from `contact` and the customers' own messages.
        db.execute("ALTER TABLE conversations ADD COLUMN email TEXT NOT NULL DEFAULT ''")
        _backfill_email(db)
    if "channel_title" not in cot_hoi_thoai:
        # Two-way names (owner, 2026-11-27): the name the CHANNEL last gave this chat, kept apart from `title`, the name
        # Javis shows. A rename made in Javis then survives the channel repeating its old name, and a rename made on the
        # channel (a new name the channel never gave before) still comes through. Seeded with the current title, so an
        # old store does not take the next message as a rename.
        db.execute("ALTER TABLE conversations ADD COLUMN channel_title TEXT NOT NULL DEFAULT ''")
        db.execute("UPDATE conversations SET channel_title=title")
    if "channel_name" not in cot:
        # The same for a person: the name their own messages carry, apart from `name` (which the owner may change).
        db.execute("ALTER TABLE customers ADD COLUMN channel_name TEXT NOT NULL DEFAULT ''")
        db.execute("UPDATE customers SET channel_name=name")
    if "hidden" not in cot_hoi_thoai:
        # Owner, 2026-10-25 (row menu like Zalo's): "Hide conversation" takes a chat out of the normal inbox list; the
        # "Hidden" filter shows it again. A NEW customer message clears it (`ghi_su_kien`), so a customer is never missed.
        db.execute("ALTER TABLE conversations ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
    if "network" not in cot_hoi_thoai:
        # #1633: the social network a chat came from, for a channel that reaches several (Messenger: Facebook and
        # Instagram; a pack bridging many). Empty = the channel's own. Old rows are filled once from the channel.
        db.execute("ALTER TABLE conversations ADD COLUMN network TEXT NOT NULL DEFAULT ''")
        _backfill_network(db)
    db.execute("CREATE INDEX IF NOT EXISTS ix_conv_network ON conversations(network) WHERE network != ''")
    # Performance, 2026-12-14. The inbox list in its own order (pinned first, then the newest message): one page is
    # read off this index instead of sorting every conversation. And each account's chats by their last message, for
    # the "last active" time on the Channels tab.
    db.execute(f"CREATE INDEX IF NOT EXISTS ix_conv_order ON conversations(pinned, {_LIST_TIME}, id)")
    # Partial on purpose: only the query that asks for "a message time" can use it. A plain index on the account
    # would compete with the UNIQUE one for every list filtered by account, and lose nothing but win nothing there.
    db.execute("CREATE INDEX IF NOT EXISTS ix_conv_acc_last ON conversations(channel_account_id, last_message_at)"
               " WHERE last_message_at IS NOT NULL")
    _live_schema(db)
    _count_schema(db)
    _upgrade_zalo_deletions(db)


def _upgrade_zalo_deletions(db: sqlite3.Connection) -> None:
    """Replace the CLI's old deletion placeholders before any inbox read, including search and previews."""
    mark = "zalo_deletion_notices_v1"
    if db.execute("SELECT 1 FROM sync_state WHERE key=?", (mark,)).fetchone():
        return
    import zalo_deletions
    rows = db.execute(
        "SELECT m.* FROM channel_accounts a JOIN conversations c ON c.channel_account_id=a.id"
        " JOIN messages m ON m.conversation_id=c.id WHERE a.channel='zalo_personal'"
        " AND m.message_type='other' AND ltrim(m.text) LIKE '[chat.%'").fetchall()
    for row in rows:
        meta = _loads(row["metadata_json"], {})
        msg = {"type": "other", "text": row["text"],
               "cliMsgId": meta.get("cliMsgId") if isinstance(meta, dict) else None}
        event = zalo_deletions.kind(msg)
        if not event:
            continue
        notice = zalo_deletions.notice(msg, event, row["external_message_id"], row["created_at"])
        if isinstance(meta, dict):
            for flag in ("lich_su", "recovered"):
                if meta.get(flag) is True:
                    notice["metadata"][flag] = True
        cid = row["conversation_id"]
        mid = notice["external_message_id"]
        # A pre-upgrade store can already contain a replay with no event id.
        if mid != row["external_message_id"] and db.execute(
                "SELECT 1 FROM messages WHERE conversation_id=? AND external_message_id=?", (cid, mid)).fetchone():
            mid = row["external_message_id"]
        db.execute("UPDATE messages SET sender_type='system', sender_id='', sender_name='', message_type='text',"
                   " text=?, metadata_json=?, external_message_id=? WHERE id=?",
                   (notice["text"], _json(notice["metadata"]), mid, row["id"]))
        # Match the actual stored preview, never rewrite a later ordinary message.
        preview = row["text"].strip().replace("\n", " ")[:200]
        db.execute("UPDATE conversations SET last_message=?, last_sender_type='system'"
                   " WHERE id=? AND last_message_at=? AND last_message=?",
                   (notice["text"], cid, row["created_at"], preview))
    db.execute("INSERT OR IGNORE INTO sync_state(key, value, updated_at) VALUES(?, '1', ?)", (mark, _now()))


# ============================================================
# Live inbox: a change log the server watches to push "this chat changed" to open pages
# ============================================================
# Owner, 2026-11-30 ("only load when something happens, not every 5 seconds"): the inbox page used to ask for the whole
# list and the open chat every 5 seconds whether anything changed or not. Now every change to what the inbox shows
# leaves one row here, written by SQLite TRIGGERS, so no writer can forget it: each channel adapter (Zalo, Messenger,
# Telegram, Zalo OA, a Store pack channel), the bot's replies, the owner's actions, plugins and a process outside the
# server all go through these tables. `inbox_live.py` reads the log about once a second and tells the open pages which
# chats changed. One row per conversation (the newest change only), so the table never grows past the number of chats;
# `conversation_id` 0 means "something every chat shows" (a tag renamed, an account renamed).
#
# A trigger skips an update that changes nothing the inbox shows: every message read again by a channel poll rewrites
# `updated_at` (and the account's and customer's), and firing on that would push an event per poll for nothing.
#
# The body deletes and then inserts instead of using INSERT OR REPLACE: a trigger takes the conflict rule of the
# statement that fired it, so an outer INSERT OR IGNORE would quietly turn the REPLACE into IGNORE and lose the change.
_CONV_SEEN = ("channel_account_id", "customer_id", "bot_id", "external_chat_id", "chat_type", "title", "status", "mode",
              "last_message", "last_message_at", "last_sender_type", "unread_count", "message_count", "metadata_json",
              "pinned", "contact", "channel_title", "hidden", "network", "email")
_CUSTOMER_SEEN = ("name", "avatar_url", "tags_json", "note", "metadata_json", "phone", "channel_name")
_MESSAGE_SEEN = ("conversation_id", "external_message_id", "sender_type", "sender_id", "sender_name", "message_type",
                 "text", "metadata_json", "created_at", "seq")
_ACCOUNT_SEEN = ("channel", "external_account_id", "display_name", "bot_id", "status")
LIVE_ALL = 0          # conversation_id meaning "every chat"


def _live_mark(expr: str) -> str:
    """Trigger body lines marking the conversation(s) `expr` changed. `expr` is a value or a SELECT of ids."""
    if expr.lstrip().upper().startswith("SELECT"):
        return (f"DELETE FROM inbox_changes WHERE conversation_id IN ({expr}); "
                f"INSERT INTO inbox_changes(conversation_id) {expr};")
    return (f"DELETE FROM inbox_changes WHERE conversation_id=({expr}); "
            f"INSERT INTO inbox_changes(conversation_id) VALUES(({expr}));")


def _live_changed(cols) -> str:
    return " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in cols)


def _live_triggers() -> Dict[str, str]:
    """name -> CREATE TRIGGER statement. Rebuilt on every start (see `_live_schema`), so a column added to the inbox
    later only needs adding to the lists above."""
    conv_of_customer = "SELECT id FROM conversations WHERE customer_id=NEW.id"
    t = {
        "inbox_live_conv_ins": f"AFTER INSERT ON conversations BEGIN {_live_mark('NEW.id')} END",
        "inbox_live_conv_upd": f"AFTER UPDATE ON conversations WHEN {_live_changed(_CONV_SEEN)} BEGIN {_live_mark('NEW.id')} END",
        "inbox_live_conv_del": f"AFTER DELETE ON conversations BEGIN {_live_mark('OLD.id')} END",
        "inbox_live_msg_ins": f"AFTER INSERT ON messages BEGIN {_live_mark('NEW.conversation_id')} END",
        "inbox_live_msg_upd": (f"AFTER UPDATE ON messages WHEN {_live_changed(_MESSAGE_SEEN)} BEGIN"
                               f" {_live_mark('NEW.conversation_id')} END"),
        "inbox_live_msg_del": f"AFTER DELETE ON messages BEGIN {_live_mark('OLD.conversation_id')} END",
        "inbox_live_cus_upd": (f"AFTER UPDATE ON customers WHEN {_live_changed(_CUSTOMER_SEEN)} BEGIN"
                               f" {_live_mark(conv_of_customer)} END"),
        "inbox_live_ctag_ins": f"AFTER INSERT ON conversation_tags BEGIN {_live_mark('NEW.conversation_id')} END",
        "inbox_live_ctag_del": f"AFTER DELETE ON conversation_tags BEGIN {_live_mark('OLD.conversation_id')} END",
        "inbox_live_tag_ins": f"AFTER INSERT ON inbox_tags BEGIN {_live_mark(str(LIVE_ALL))} END",
        "inbox_live_tag_upd": f"AFTER UPDATE ON inbox_tags BEGIN {_live_mark(str(LIVE_ALL))} END",
        "inbox_live_tag_del": f"AFTER DELETE ON inbox_tags BEGIN {_live_mark(str(LIVE_ALL))} END",
        "inbox_live_acc_upd": (f"AFTER UPDATE ON channel_accounts WHEN {_live_changed(_ACCOUNT_SEEN)} BEGIN"
                               f" {_live_mark(str(LIVE_ALL))} END"),
        "inbox_live_acc_del": f"AFTER DELETE ON channel_accounts BEGIN {_live_mark(str(LIVE_ALL))} END",
    }
    return {name: f"CREATE TRIGGER {name} {body}" for name, body in t.items()}


def _live_schema(db: sqlite3.Connection) -> None:
    """The change log table and its triggers. Old `inbox_live_*` triggers are dropped first, so the set always matches
    this file (a trigger an older version left behind would otherwise keep firing on columns no longer listed)."""
    db.execute("CREATE TABLE IF NOT EXISTS inbox_changes("
               "rev INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_inbox_changes_conv ON inbox_changes(conversation_id)")
    # Lookups the triggers and `touch_chat` make on every change.
    db.execute("CREATE INDEX IF NOT EXISTS ix_conv_customer ON conversations(customer_id)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_conv_chat ON conversations(external_chat_id)")
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'inbox_live_%'"
                              ).fetchall():
        db.execute(f'DROP TRIGGER IF EXISTS "{name}"')
    for sql in _live_triggers().values():
        db.execute(sql)


# ============================================================
# Inbox counts: the numbers of the Chatbot page, kept by the database
# ============================================================
# Performance, 2026-12-14: every number on the inbox (chats per bot, unread, in a person's hands, per channel, per
# network, per account) was counted by reading the whole `conversations` table, three times per page load, under the
# store's lock. With 100,000 chats that took 400 ms, and it grew with every customer. `inbox_counts` holds those sums
# per (account, bot, chat type, hidden, network), a few hundred rows at most, moved by triggers on `conversations` in
# the same transaction as the change. A count is then a sum over that small table, whatever the size of the inbox.
#
# The trigger bodies use no INSERT OR ... clause: a trigger takes the conflict rule of the statement that fired it
# (see the live inbox above), so they insert a missing row with WHERE NOT EXISTS and then add or subtract.
_COUNT_KEY = ("channel_account_id", "bot_id", "chat_type", "hidden", "network")
# column of inbox_counts -> its value for the conversation row `{p}` (NEW, OLD or the alias c)
_COUNT_SUMS = {
    "n": "1",
    "unread": "({p}.unread_count>0)",
    "human": "({p}.mode='human')",
    "person": "({p}.mode IN ('human','waiting'))",
    # A customer wrote last and nobody answered (the SQL of `_KHACH_CHUA_DAP`).
    "unanswered": "({p}.last_sender_type='customer' AND {p}.mode IN ('ai','waiting','draft'))",
    "contact": "({p}.contact!='')",
    "messages": "{p}.message_count",
}
_COUNT_TABLE = ("CREATE TABLE inbox_counts(" + ", ".join(
    f"{k} {'INTEGER' if k == 'hidden' else 'TEXT'} NOT NULL" for k in _COUNT_KEY) + ", " + ", ".join(
    f"{k} INTEGER NOT NULL DEFAULT 0" for k in _COUNT_SUMS) + ", PRIMARY KEY(" + ", ".join(_COUNT_KEY)
    + ")) WITHOUT ROWID")


def _count_triggers() -> Dict[str, str]:
    """name -> CREATE TRIGGER statement of the triggers that keep `inbox_counts` equal to the sums over `conversations`."""
    def same(p: str) -> str:
        return " AND ".join(f"{k}={p}.{k}" for k in _COUNT_KEY)

    def move(p: str, sign: str) -> str:
        return ("UPDATE inbox_counts SET " + ", ".join(f"{k}={k}{sign}{v.format(p=p)}" for k, v in _COUNT_SUMS.items())
                + f" WHERE {same(p)};")

    add = (f"INSERT INTO inbox_counts({', '.join(_COUNT_KEY)}) SELECT {', '.join('NEW.' + k for k in _COUNT_KEY)}"
           f" WHERE NOT EXISTS (SELECT 1 FROM inbox_counts WHERE {same('NEW')}); " + move("NEW", "+"))
    drop = move("OLD", "-") + f" DELETE FROM inbox_counts WHERE {same('OLD')} AND n<=0;"
    read = sorted({c for v in _COUNT_SUMS.values() for c in re.findall(r"\{p\}\.(\w+)", v)} | set(_COUNT_KEY))
    t = {
        "inbox_counts_ins": f"AFTER INSERT ON conversations BEGIN {add} END",
        "inbox_counts_del": f"AFTER DELETE ON conversations BEGIN {drop} END",
        "inbox_counts_upd": (f"AFTER UPDATE OF {', '.join(read)} ON conversations WHEN {_live_changed(read)}"
                             f" BEGIN {drop} {add} END"),
    }
    return {name: f"CREATE TRIGGER {name} {body}" for name, body in t.items()}


def _count_schema(db: sqlite3.Connection) -> bool:
    """`inbox_counts` and its triggers. Left alone when they already match this file and the table still adds up to
    the number of conversations; otherwise (first start after the update, a definition changed here, rows written
    while the triggers were away) dropped and filled again from `conversations`, once. True when it was rebuilt."""
    want = _count_triggers()
    have = {r[0]: r[1] for r in db.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND name LIKE 'inbox!_counts!_%' ESCAPE '!'").fetchall()}
    table = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='inbox_counts'").fetchone()
    if have == want and table and table[0] == _COUNT_TABLE:
        held = db.execute("SELECT COALESCE(SUM(n), 0) FROM inbox_counts").fetchone()[0]
        if int(held or 0) == int(db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] or 0):
            return False
    for name in have:
        db.execute(f'DROP TRIGGER IF EXISTS "{name}"')
    db.execute("DROP TABLE IF EXISTS inbox_counts")
    db.execute(_COUNT_TABLE)
    db.execute(f"INSERT INTO inbox_counts({', '.join(_COUNT_KEY)}, {', '.join(_COUNT_SUMS)}) SELECT "
               + ", ".join("c." + k for k in _COUNT_KEY) + ", "
               + ", ".join(f"SUM({v.format(p='c')})" for v in _COUNT_SUMS.values())
               + " FROM conversations c GROUP BY " + ", ".join("c." + k for k in _COUNT_KEY))
    for sql in want.values():
        db.execute(sql)
    return True


def change_rev() -> int:
    """The newest change number of the log (0 when nothing has changed yet)."""
    with _lock:
        r = _conn().execute("SELECT COALESCE(MAX(rev), 0) FROM inbox_changes").fetchone()
    return int(r[0] or 0)


def changes_since(rev: int, limit: int = 200) -> dict:
    """What changed after change number `rev`: {"rev": newest, "ids": [conversation ids], "all": bool}.

    `all` is True when the caller should reload everything: a change every chat shows (id 0), more changed chats than
    `limit`, or a log older than `rev` (the store file was replaced), in which case `rev` starts again from the log."""
    rev = int(rev or 0)
    with _lock:
        db = _conn()
        top = int(db.execute("SELECT COALESCE(MAX(rev), 0) FROM inbox_changes").fetchone()[0] or 0)
        if top < rev:
            return {"rev": top, "ids": [], "all": True}
        if top == rev:
            return {"rev": rev, "ids": [], "all": False}
        rows = db.execute("SELECT conversation_id FROM inbox_changes WHERE rev>? ORDER BY rev LIMIT ?",
                          (rev, int(limit) + 1)).fetchall()
    ids = [int(r[0]) for r in rows]
    every = len(ids) > int(limit) or LIVE_ALL in ids
    return {"rev": top, "ids": [] if every else ids, "all": every}


def touch(conversation_id: int = LIVE_ALL) -> None:
    """Mark a conversation changed for a reason the store does not hold (the bot's reply decision, its pending queue).
    `LIVE_ALL` marks every chat. Never raises: a missed nudge only waits for the page's slow safety refresh."""
    try:
        cid = int(conversation_id or 0)
        with _lock:
            db = _conn()
            db.execute("DELETE FROM inbox_changes WHERE conversation_id=?", (cid,))
            db.execute("INSERT INTO inbox_changes(conversation_id) VALUES(?)", (cid,))
            db.commit()
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] touch: {type(ex).__name__}: {ex}", file=sys.stderr)


def touch_chat(bot_id: str, external_chat_id: str) -> None:
    """`touch` for the chat a bot knows by its channel chat id. Never raises."""
    try:
        with _lock:
            db = _conn()
            ids = [int(r[0]) for r in db.execute(
                "SELECT id FROM conversations WHERE external_chat_id=? AND bot_id=?",
                (str(external_chat_id or ""), str(bot_id or ""))).fetchall()]
            for cid in ids:
                db.execute("DELETE FROM inbox_changes WHERE conversation_id=?", (cid,))
                db.execute("INSERT INTO inbox_changes(conversation_id) VALUES(?)", (cid,))
            if ids:
                db.commit()
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] touch_chat: {type(ex).__name__}: {ex}", file=sys.stderr)


def _backfill_network(db: sqlite3.Connection) -> None:
    """Fill `network` on stored chats from each channel's `network_of_chat` hook (see `chat_network`)."""
    try:
        rows = db.execute("SELECT c.id, a.channel, c.external_chat_id FROM conversations c"
                          " JOIN channel_accounts a ON a.id=c.channel_account_id WHERE c.network=''").fetchall()
    except sqlite3.Error:
        return
    for r in rows:
        net = chat_network(r[1], r[2])
        if net:
            db.execute("UPDATE conversations SET network=? WHERE id=?", (net, r[0]))


def clean_network(v: Any) -> str:
    """A network id as stored and filtered on, or ''. The same rule as an account's declared network
    (`channels.clean_network`), so a chat never carries a network id its account could not declare."""
    return _channels.clean_network(v)


def chat_network(channel: str, external_chat_id: str, given: Any = "") -> str:
    """The network of one chat: what the event said, else the channel module's `network_of_chat(external_chat_id)`
    hook (Messenger tells Instagram from Facebook by the chat id), else ''. Never raises."""
    net = clean_network(given)
    if net:
        return net
    try:
        hook = getattr(_channels.module(channel), "network_of_chat", None)
        return clean_network(hook(external_chat_id)) if callable(hook) else ""
    except Exception:
        return ""


def close() -> None:
    global _db, _db_path
    with _lock:
        if _db is not None:
            try:
                _db.close()
            except Exception:
                pass
        _db, _db_path = None, None
        _KEPT_READS.clear()


# Reads kept while the store does not change (performance, 2026-12-14). An open inbox asks for its first page every
# five seconds, and that page reads up to MAX_STATE_ROWS rows to say who handles each chat: on a quiet inbox the same
# rows, tick after tick. The rows of such a read are kept and handed back for as long as nothing was written.
# "Nothing was written" is exact, not a timer: `total_changes` counts every row this connection inserted, updated or
# deleted (this module writes through one connection), and `PRAGMA data_version` moves when any other connection
# commits. Only what SQLite returned is kept; everything worked out from it (the bot on duty, who handles the chat)
# is worked out again on every request, because that also depends on things outside this store.
_KEPT_READS: Dict[tuple, tuple] = {}
_KEPT_READS_MAX = 12


def _store_version(db: sqlite3.Connection) -> tuple:
    return db.total_changes, db.execute("PRAGMA data_version").fetchone()[0]


def _kept_read(db: sqlite3.Connection, sql: str, args) -> list:
    """`db.execute(sql, args).fetchall()` for a read-only statement, answered from the kept copy while the store is
    unchanged. Call it under `_lock`. The rows are sqlite3.Row objects (read-only): build what you need from them."""
    version = _store_version(db)
    key = (sql, tuple(args))
    hit = _KEPT_READS.get(key)
    if hit is not None and hit[0] == version:
        _KEPT_READS[key] = _KEPT_READS.pop(key)        # newest last
        return hit[1]
    rows = db.execute(sql, args).fetchall()
    _KEPT_READS.pop(key, None)
    _KEPT_READS[key] = (version, rows)
    while len(_KEPT_READS) > _KEPT_READS_MAX:
        _KEPT_READS.pop(next(iter(_KEPT_READS)))
    return rows


_ULTIMO_NOW = 0.0


def _now() -> float:
    """Giờ hiện tại, nhưng TĂNG NGHIÊM NGẶT trong tiến trình. Đồng hồ Windows chỉ nhích khoảng 15 ms một lần, nên hai lần ghi liên tiếp
    nhận cùng một `updated_at` và thứ tự "mới hoạt động trước" của danh sách khách/hội thoại phụ thuộc may rủi (test_hoi_thoai_crm đỏ
    ngẫu nhiên trên máy Windows). Nhích thêm một phần triệu giây khi trùng là đủ để thứ tự luôn đúng thứ tự ghi."""
    global _ULTIMO_NOW
    with _lock:
        t = time.time()
        _ULTIMO_NOW = t if t > _ULTIMO_NOW else _ULTIMO_NOW + 1e-6
        return _ULTIMO_NOW


def _s(v: Any, tran: int = MAX_CHU) -> str:
    return str(v if v is not None else "")[:tran]


def _json(v: Any) -> str:
    try:
        return json.dumps(v if v is not None else {}, ensure_ascii=False)
    except Exception:
        return "{}"


def _loads(s: Any, mac_dinh):
    if s == "{}":       # most rows carry no metadata: skip the parser (the inbox reads thousands of rows per page load)
        return {}
    try:
        return json.loads(s) if s else mac_dinh
    except Exception:
        return mac_dinh


def _row(r) -> dict:
    return dict(r) if r is not None else {}


# ============================================================
# Sự kiện chuẩn (normalized event) - khế ước chung cho MỌI kênh
# ============================================================
AVATAR_URL_MAX = 2000


def avatar_url(v: Any) -> str:
    """A profile picture link as the store keeps it: https only, no whitespace, at most AVATAR_URL_MAX characters, else
    "". Facebook and Zalo give https CDN links; anything else is not fetched (`image_vision.url_allowed`) anyway."""
    u = str(v or "").strip()
    if not u.startswith("https://") or len(u) > AVATAR_URL_MAX or any(ch.isspace() for ch in u):
        return ""
    return u


def chuan_hoa(ev: dict) -> dict:
    """Ép một sự kiện adapter gửi vào về đúng khuôn, điền mặc định, cắt trần.

    Khuôn:
        channel              một trong KENH
        account_id           id tài khoản kênh (bot_id với bot chuyên trách, id kết nối với
                             Zalo cá nhân)
        account_name         tên hiển thị tài khoản (tuỳ chọn)
        bot_id               bot chuyên trách xử lý (rỗng nếu không có bot)
        external_chat_id     id cuộc chat phía kênh (chat_id Telegram, threadId Zalo)
        chat_type            private | group
        chat_title           tên nhóm (tuỳ chọn)
        sender_type          customer | ai | human | system
        sender_id            id người gửi phía kênh (khách) - rỗng với ai/human/system
        sender_name          tên người gửi
        sender_avatar        https link of the sender's profile picture, when the channel gave one (optional,
                             2026-11-30, see customer_avatar.py)
        message_type         text | image | file | audio | video | sticker | reaction | other
        text                 nội dung chữ (hoặc mô tả media)
        external_message_id  id tin phía kênh, dùng chống trùng (tuỳ chọn)
        network              the social network of the chat (instagram, tiktok...), optional; see `chat_network`
        created_at           epoch giây (mặc định: bây giờ)
        metadata             dict tuỳ ý (đường dẫn file tạm, tên file, ...)
        conversation_metadata  dict merged into the CONVERSATION's metadata (optional; the post a comment
                             thread sits under, 2026-11-24)

    Không ném lỗi với dữ liệu thiếu: sự kiện thiếu `channel`/`external_chat_id` mới bị từ chối
    (trả về dict có `loi`), vì thiếu hai thứ đó thì không biết xếp tin vào đâu.
    """
    ev = dict(ev or {})
    kenh = _s(ev.get("channel"), 32).strip().lower()
    chat = _s(ev.get("external_chat_id"), 200).strip()
    if kenh not in _channels.ids():
        return {"loi": f"kênh '{kenh}' không nằm trong danh sách kho hiểu"}
    if not chat:
        return {"loi": "thiếu external_chat_id"}
    sender_type = _s(ev.get("sender_type"), 16).strip().lower() or "customer"
    if sender_type not in NGUOI_GUI:
        sender_type = "system"
    loai = _s(ev.get("message_type"), 16).strip().lower() or "text"
    if loai not in LOAI_TIN:
        loai = "other"
    chat_type = _s(ev.get("chat_type"), 16).strip().lower() or "private"
    chat_type = "group" if chat_type.startswith("group") or chat_type == "supergroup" else "private"
    try:
        ts = float(ev.get("created_at") or 0) or _now()
    except (TypeError, ValueError):
        ts = _now()
    account_id = _s(ev.get("account_id"), 120).strip() or "default"
    meta = ev.get("metadata")
    if not isinstance(meta, dict):
        meta = {}
    conv_meta = ev.get("conversation_metadata")
    if not isinstance(conv_meta, dict):
        conv_meta = {}
    return {
        "channel": kenh,
        "account_id": account_id,
        "account_name": _s(ev.get("account_name"), MAX_TEN).strip(),
        # A chat logged by the channel itself (Zalo "record chats") comes without a bot; it still belongs to the bot on
        # duty for that nick or Page, or the inbox would offer to "create an A.I." for a channel that has one.
        "bot_id": _s(ev.get("bot_id"), 64).strip() or bot_of_account(account_id),
        "external_chat_id": chat,
        "chat_type": chat_type,
        "chat_title": _s(ev.get("chat_title"), MAX_TEN).strip(),
        "sender_type": sender_type,
        "sender_id": _s(ev.get("sender_id"), 200).strip(),
        "sender_name": _s(ev.get("sender_name"), MAX_TEN).strip(),
        "sender_avatar": avatar_url(ev.get("sender_avatar")),
        "message_type": loai,
        "text": _s(ev.get("text")),
        "external_message_id": _s(ev.get("external_message_id"), 200).strip(),
        "created_at": ts,
        "metadata": meta,
        "conversation_metadata": conv_meta,
        "network": chat_network(kenh, chat, ev.get("network")),
    }


# When a name an event carries replaces the stored one (two-way names, 2026-11-27). Only a name that is neither the
# one shown (`old`: it may be what Javis itself sent back, e.g. the owner's reply carries the group title it shows) nor
# the one the channel gave last (`seen`: the channel repeating itself after the owner renamed the chat in Javis). So the
# last rename wins, wherever it was made. SQL over an upsert's `excluded` row; `v` is the column.
_NEW_NAME = "(excluded.{v} != '' AND excluded.{v} != {old} AND excluded.{v} != {seen})"


def _tai_khoan_id(kenh: str, account_id: str) -> str:
    return f"{kenh}:{account_id}"


# ---- Recalled Zalo messages (#2686) ----
# A recall event names the message it takes back. That row keeps its place, its sender and its id, but its words, media
# and quote go: they must not come back through the inbox, a preview, a search or a bot's context.
_RECALL_KEEP = ("cliMsgId", "lich_su", "recovered", "tu_javis", "via", "by_user", "bot_icon")


def _recalled_text() -> str:
    import localefmt
    return localefmt.chu("Tin nhắn đã được thu hồi", "Message recalled")


def _recalled_meta(meta: Any) -> dict:
    meta = meta if isinstance(meta, dict) else {}
    return dict({k: meta[k] for k in _RECALL_KEEP if k in meta}, recalled=True)


def _recall_messages(db: sqlite3.Connection, conv_id: int, ids: Any) -> int:
    """Blank the message of THIS conversation that `ids` (zalo_deletions.recall_ids) names. Its row id, or 0 when it is
    not here (yet). Runs inside the caller's transaction; a repeated event finds it blanked already."""
    ids = [str(i) for i in ids if i] if isinstance(ids, list) else []
    row = None
    for i in ids:
        if i.startswith("cli:"):
            rows = db.execute("SELECT * FROM messages WHERE conversation_id=? AND sender_type!='system'"
                              " AND metadata_json LIKE ? ORDER BY id DESC LIMIT 20", (conv_id, f"%{i[4:]}%")).fetchall()
            row = next((r for r in rows if str((_loads(r["metadata_json"], {}) or {}).get("cliMsgId") or "") == i[4:]), None)
        else:
            row = db.execute("SELECT * FROM messages WHERE conversation_id=? AND external_message_id=?"
                             " AND sender_type!='system'", (conv_id, i)).fetchone()
        if row is not None:
            break
    if row is None:
        return 0
    meta = _loads(row["metadata_json"], {})
    if isinstance(meta, dict) and meta.get("recalled"):
        return int(row["id"])
    text = _recalled_text()
    db.execute("UPDATE messages SET text=?, message_type='text', metadata_json=? WHERE id=?",
               (text, _json(_recalled_meta(meta)), row["id"]))
    _replace_preview(db, conv_id, row, text)
    _drop_recalled_quotes(db, conv_id, row, meta if isinstance(meta, dict) else {})
    conv = db.execute("SELECT metadata_json FROM conversations WHERE id=?", (conv_id,)).fetchone()
    cmeta = _loads(conv["metadata_json"], {}) if conv else {}
    pins = [p for p in _pin_list(cmeta) if int(p["id"]) == int(row["id"]) and p.pop("snap", None) is not None]
    if pins:       # a pin keeps a copy of the words
        db.execute("UPDATE conversations SET metadata_json=? WHERE id=?", (_json(cmeta), conv_id))
    return int(row["id"])


def _replace_preview(db: sqlite3.Connection, conv_id: int, row, text: str) -> None:
    """The chat list's last line, when it still shows the words of `row` and no newer message says the same."""
    def shown(r) -> str:
        return r["text"].strip().replace("\n", " ")[:200] or f"[{r['message_type']}]"
    preview = shown(row)
    after = db.execute(f"SELECT text, message_type FROM messages WHERE conversation_id=? AND {ORDER_KEY} > ?"
                       f" ORDER BY {ORDER_KEY} DESC LIMIT 1",
                       (conv_id, row["seq"] if row["seq"] is not None else row["id"])).fetchone()
    if after is not None and shown(after) == preview:
        return
    db.execute("UPDATE conversations SET last_message=? WHERE id=? AND last_message=?",
               (text.replace("\n", " ")[:200], conv_id, preview))


def _without_quote(meta: dict, ids: set, text: str) -> Optional[dict]:
    """`meta` of a reaction or a reply without the words of the message `ids` names; None when it points elsewhere."""
    r, q = meta.get("reaction"), meta.get("replyTo")
    if isinstance(r, dict) and r.get("target_text") and ids & {str(r.get("target_msg_id") or ""),
                                                                "cli:" + str(r.get("target_cli_msg_id") or "")}:
        return dict(meta, reaction=dict(r, target_text=""))
    if isinstance(q, dict) and q.get("text") != text and ids & {str(q.get("msgId") or ""), "cli:" + str(q.get("cliMsgId") or "")}:
        return dict(meta, replyTo=dict({k: q[k] for k in ("msgId", "cliMsgId", "senderId", "senderName") if k in q}, text=text))
    return None


def _drop_recalled_quotes(db: sqlite3.Connection, conv_id: int, row, meta: dict) -> None:
    """A recalled message is also quoted by the reactions to it and the replies to it: those copies go too."""
    import bot_reaction
    ids = {str(row["external_message_id"] or ""), "cli:" + str(meta.get("cliMsgId") or "")} - {"", "cli:"}
    for i in ids:
        for x in db.execute("SELECT * FROM messages WHERE conversation_id=? AND id!=? AND metadata_json LIKE ?",
                            (conv_id, row["id"], f"%{i.removeprefix('cli:')}%")).fetchall():
            old = _loads(x["metadata_json"], {})
            new = _without_quote(old, ids, _recalled_text()) if isinstance(old, dict) else None
            if new is None:
                continue
            words = x["text"]
            if x["message_type"] == "reaction":
                words = bot_reaction.describe(x["sender_name"], new.get("reaction"))
                _replace_preview(db, conv_id, x, words)
            db.execute("UPDATE messages SET text=?, metadata_json=? WHERE id=?", (words, _json(new), x["id"]))


def _quotes_recalled(db: sqlite3.Connection, conv_id: int, meta: dict) -> Optional[dict]:
    """`meta` of a new reply without its quote when the quoted message was recalled already, else None. A recalled
    message stored here carries the mark; one that never reached us left only the recall notice."""
    q = meta.get("replyTo") if isinstance(meta, dict) else None
    if not isinstance(q, dict) or not q.get("text"):
        return None
    msg, cli = str(q.get("msgId") or ""), str(q.get("cliMsgId") or "")
    ids = [i for i in (msg, "cli:" + cli if cli else "") if i]
    for i in ids:
        if i == msg:
            rows = db.execute("SELECT metadata_json FROM messages WHERE conversation_id=? AND external_message_id=?",
                              (conv_id, i)).fetchall()
        else:
            rows = db.execute("SELECT metadata_json FROM messages WHERE conversation_id=? AND metadata_json LIKE ?"
                              " AND metadata_json LIKE '%\"recalled\"%'", (conv_id, f"%{cli}%")).fetchall()
        metas = [_loads(r["metadata_json"], {}) for r in rows]
        if any(isinstance(m, dict) and m.get("recalled") and (i == msg or str(m.get("cliMsgId") or "") == cli)
               for m in metas) or _recall_notice(db, conv_id, i):
            return _without_quote(meta, set(ids), _recalled_text())
    return None


def _recall_notice(db: sqlite3.Connection, conv_id: int, i: str, since: float = 0) -> bool:
    """Is there a stored recall notice for the id `i` (written when the message itself was not here)?"""
    return bool(db.execute("SELECT 1 FROM messages WHERE conversation_id=? AND sender_type='system' AND created_at>=?"
                           " AND metadata_json LIKE ? LIMIT 1",
                           (conv_id, since, f'%"recalled_ids"%"{i}"%')).fetchone())


def recalled_ids(conversation_id: int, limit: int = 500) -> List[int]:
    """Row ids of the recalled messages among the newest `limit` of a chat, for a page that already drew them (asked
    every few seconds, so it never reads the whole chat)."""
    with _lock:
        rows = _conn().execute("SELECT id FROM (SELECT id, sender_type, metadata_json FROM messages WHERE"
                               " conversation_id=? ORDER BY id DESC LIMIT ?)"
                               " WHERE sender_type!='system' AND metadata_json LIKE '%\"recalled\"%'",
                               (int(conversation_id), int(limit))).fetchall()
    return [int(r["id"]) for r in rows]


def _recalled_before(db: sqlite3.Connection, conv_id: int, e: dict) -> bool:
    """Was this message recalled before it got here (events out of order, a catch-up from the history)?"""
    ids = [str(e["external_message_id"] or "")]
    cli = str((e["metadata"] or {}).get("cliMsgId") or "")
    ids.append("cli:" + cli if cli else "")
    return any(_recall_notice(db, conv_id, i, float(e["created_at"] or 0) - 60) for i in ids if i)


def ghi_su_kien(ev: dict, dem_chua_doc: bool = True, late: bool = False, seq: Optional[float] = None) -> dict:
    """Đổ MỘT sự kiện chuẩn vào kho: tìm/tạo tài khoản kênh, khách, hội thoại rồi thêm tin.

    Trả về {"ok": True, "conversation_id", "message_id", "customer_id", "trung": bool}.
    Tin trùng `external_message_id` trong cùng hội thoại thì `trung=True` và không ghi gì.
    Lỗi trả {"ok": False, "loi": ...} và KHÔNG ném: người gọi là lượt trả lời khách.

    `dem_chua_doc=False` (0.174.0): tin NHẬP LẠI từ lịch sử (Zalo cá nhân, `nhap_lich_su`) không cộng vào số chưa đọc. Đó là tin
    cũ đã đọc trên điện thoại; đếm vào là hàng trăm cuộc chat đỏ chót ngay sau một lần bấm.

    `late=True`: a message written after newer ones may already be stored (recovered from the Zalo history). It only
    becomes the conversation's last message when it is not older than the current one.

    `seq`: the message's place in the conversation when it is not its id (see ORDER_KEY); only the history import sets it,
    together with `late=True`.
    """
    lt = 1 if late else 0
    e = chuan_hoa(ev)
    if e.get("loi"):
        return {"ok": False, "loi": e["loi"]}
    now = _now()
    ts = e["created_at"]
    tk_id = _tai_khoan_id(e["channel"], e["account_id"])
    try:
        with _lock:
            db = _conn()
            db.execute("BEGIN IMMEDIATE")
            try:
                # 0. A chat the owner deleted (or a group they left) is not brought back by its OLD messages. A channel
                # can hand those over again: the Zalo read loop re-reads its whole buffer after a restart, and the only
                # thing that told a replayed message from a new one was its row here, which the delete removed. A
                # message sent AFTER the delete is a new chat: the mark goes and the conversation opens again.
                gone = db.execute(
                    "SELECT deleted_at FROM deleted_chats WHERE channel_account_id=? AND external_chat_id=?",
                    (tk_id, e["external_chat_id"])).fetchone()
                if gone:
                    if float(ts or 0) <= float(gone["deleted_at"]):
                        db.execute("COMMIT")
                        return {"ok": True, "trung": True, "deleted": True, "conversation_id": 0, "message_id": 0,
                                "customer_id": None}
                    db.execute("DELETE FROM deleted_chats WHERE channel_account_id=? AND external_chat_id=?",
                               (tk_id, e["external_chat_id"]))

                # 1. Tài khoản kênh
                db.execute(
                    "INSERT INTO channel_accounts(id, channel, external_account_id, display_name,"
                    " bot_id, status, created_at, updated_at) VALUES(?,?,?,?,?,'active',?,?)"
                    " ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at,"
                    " display_name=CASE WHEN excluded.display_name != '' THEN excluded.display_name"
                    " ELSE channel_accounts.display_name END,"
                    " bot_id=CASE WHEN excluded.bot_id != '' THEN excluded.bot_id"
                    " ELSE channel_accounts.bot_id END",
                    (tk_id, e["channel"], e["account_id"], e["account_name"], e["bot_id"], now, now))

                # 2. Khách: chỉ khi tin do KHÁCH gửi. Chat riêng không có sender_id thì lấy
                # chính id cuộc chat làm id khách (Telegram: chat riêng có chat_id == user id).
                customer_id = None
                if e["sender_type"] == "customer":
                    uid = e["sender_id"] or (e["external_chat_id"] if e["chat_type"] == "private" else "")
                    if uid:
                        db.execute(
                            "INSERT INTO customers(channel_account_id, external_user_id, name, channel_name,"
                            " avatar_url, created_at, updated_at) VALUES(?,?,?,?,?,?,?)"
                            " ON CONFLICT(channel_account_id, external_user_id) DO UPDATE SET"
                            " updated_at=excluded.updated_at,"
                            # A picture link the channel gave replaces the stored one; a message without one keeps it.
                            " avatar_url=CASE WHEN excluded.avatar_url != '' THEN excluded.avatar_url"
                            " ELSE customers.avatar_url END,"
                            f" name=CASE WHEN {_NEW_NAME.format(v='name', old='customers.name', seen='customers.channel_name')}"
                            " THEN excluded.name ELSE customers.name END,"
                            f" channel_name=CASE WHEN {_NEW_NAME.format(v='name', old='customers.name', seen='customers.channel_name')}"
                            " THEN excluded.name ELSE customers.channel_name END",
                            (tk_id, uid, e["sender_name"], e["sender_name"], e["sender_avatar"], now, now))
                        customer_id = db.execute(
                            "SELECT id FROM customers WHERE channel_account_id=? AND external_user_id=?",
                            (tk_id, uid)).fetchone()[0]

                # 3. Hội thoại
                tieu_de = e["chat_title"] or (e["sender_name"] if e["chat_type"] == "private"
                                                and e["sender_type"] == "customer" else "")
                renamed = _NEW_NAME.format(v="title", old="conversations.title", seen="conversations.channel_title")
                db.execute(
                    "INSERT INTO conversations(channel_account_id, customer_id, bot_id,"
                    " external_chat_id, chat_type, title, channel_title, created_at, updated_at, network)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)"
                    " ON CONFLICT(channel_account_id, external_chat_id) DO UPDATE SET"
                    " updated_at=excluded.updated_at,"
                    " customer_id=COALESCE(conversations.customer_id, excluded.customer_id),"
                    " bot_id=CASE WHEN excluded.bot_id != '' THEN excluded.bot_id ELSE conversations.bot_id END,"
                    f" title=CASE WHEN {renamed} THEN excluded.title ELSE conversations.title END,"
                    f" channel_title=CASE WHEN {renamed} THEN excluded.title ELSE conversations.channel_title END,"
                    " network=CASE WHEN excluded.network != '' THEN excluded.network ELSE conversations.network END",
                    (tk_id, customer_id, e["bot_id"], e["external_chat_id"], e["chat_type"],
                     tieu_de, tieu_de, now, now, e["network"]))
                conv = db.execute(
                    "SELECT id, unread_count, message_count, metadata_json FROM conversations"
                    " WHERE channel_account_id=? AND external_chat_id=?",
                    (tk_id, e["external_chat_id"])).fetchone()
                conv_id = int(conv["id"])
                # Blocked by the owner (row menu Block, on every channel since 2026-11-20): its messages are still
                # stored, but never count as unread and never bring the chat back into the inbox.
                cmeta = _loads(conv["metadata_json"], {})
                blocked = isinstance(cmeta, dict) and bool(cmeta.get("blocked"))
                if e["conversation_metadata"]:
                    merged = dict(cmeta) if isinstance(cmeta, dict) else {}
                    merged.update(e["conversation_metadata"])
                    if merged != cmeta:
                        db.execute("UPDATE conversations SET metadata_json=? WHERE id=?", (_json(merged), conv_id))

                # 4. Tin - chống trùng theo id tin của kênh
                if e["external_message_id"]:
                    cu = db.execute(
                        "SELECT id FROM messages WHERE conversation_id=? AND external_message_id=?",
                        (conv_id, e["external_message_id"])).fetchone()
                    if cu:
                        db.execute("COMMIT")
                        return {"ok": True, "trung": True, "conversation_id": conv_id,
                                "message_id": int(cu["id"]), "customer_id": customer_id}
                recalled = False
                if e["channel"] == "zalo_personal":
                    if e["sender_type"] == "system":
                        done = _recall_messages(db, conv_id, e["metadata"].get("recalled_ids"))
                        if done:       # the message itself now says it was recalled; a separate notice would repeat it
                            db.execute("COMMIT")
                            return {"ok": True, "trung": True, "conversation_id": conv_id, "message_id": done,
                                    "customer_id": customer_id}
                    elif _recalled_before(db, conv_id, e):
                        recalled = True
                        e.update(text=_recalled_text(), message_type="text", metadata=_recalled_meta(e["metadata"]))
                    else:
                        e["metadata"] = _quotes_recalled(db, conv_id, e["metadata"]) or e["metadata"]
                cur = db.execute(
                    "INSERT INTO messages(conversation_id, external_message_id, sender_type,"
                    " sender_id, sender_name, message_type, text, metadata_json, created_at, seq)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (conv_id, e["external_message_id"], e["sender_type"], e["sender_id"],
                     e["sender_name"], e["message_type"], e["text"], _json(e["metadata"]), ts,
                     None if seq is None else float(seq)))
                msg_id = int(cur.lastrowid)

                # 5. Cập nhật hội thoại: tin cuối, số tin, chưa đọc (chỉ đếm tin KHÁCH)
                tom = e["text"].strip().replace("\n", " ")[:200] or f"[{e['message_type']}]"
                them_chua_doc = 1 if e["sender_type"] == "customer" and dem_chua_doc and not blocked else 0
                # A phone number or email in the CUSTOMER's own words marks the conversation for the "has phone/email" filter.
                # The phone goes in `contact`; an email goes in `email`, and in `contact` only while no phone is there
                # (a later email never pushes out a phone the customer left).
                phone = find_phone(e["text"]) if e["sender_type"] == "customer" else ""
                email = find_email(e["text"]) if e["sender_type"] == "customer" else ""
                # A NEW customer message brings a hidden conversation back into the inbox (owner's rule for "Hide
                # conversation": a customer is never missed). Old messages imported from history (dem_chua_doc=False)
                # and messages from the bot or the owner leave it hidden.
                unhide = 1 if e["sender_type"] == "customer" and dem_chua_doc and not blocked else 0
                # A message written late (`late`: recovered from the Zalo history, see
                # `zalo_personal_channel.catch_up`) may be older than the last one stored: it must not become the
                # "last message" of the conversation. Live messages keep the old rule (the last written is the last).
                newest = "(? = 0 OR last_message_at IS NULL OR ? >= last_message_at)"
                last_sender = "ai" if is_tool_message(e) else e["sender_type"]
                db.execute(
                    "UPDATE conversations SET"
                    f" last_message=CASE WHEN {newest} THEN ? ELSE last_message END,"
                    f" last_sender_type=CASE WHEN {newest} THEN ? ELSE last_sender_type END,"
                    f" last_message_at=CASE WHEN {newest} THEN ? ELSE last_message_at END,"
                    " unread_count=unread_count+?, message_count=message_count+1, updated_at=?,"
                    " contact=CASE WHEN ?!='' THEN ? WHEN ?!='' AND (contact='' OR contact LIKE '%@%') THEN ?"
                    " ELSE contact END,"
                    " email=CASE WHEN ?!='' THEN ? ELSE email END,"
                    " hidden=CASE WHEN ?=1 THEN 0 ELSE hidden END"
                    " WHERE id=?",
                    (lt, ts, tom, lt, ts, last_sender, lt, ts, ts, them_chua_doc, now, phone, phone, email, email,
                     email, email, unhide, conv_id))
                # 6. NHÓM chỉ giữ GIU_TIN_NHOM tin gần nhất (cùng giao dịch: không có lúc nào kho chứa thừa). `message_count` vẫn là số tin
                # từng nhận, không giảm theo.
                if e["chat_type"] == "group":
                    _cat_nhom_mot_cuoc(db, conv_id)
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return {"ok": True, "trung": False, "conversation_id": conv_id, "message_id": msg_id,
                "customer_id": customer_id, **({"recalled": True} if recalled else {})}
    except Exception as ex:
        print(f"[conversations] ghi lỗi: {type(ex).__name__}: {ex}", file=sys.stderr)
        return {"ok": False, "loi": f"{type(ex).__name__}: {ex}"}


def co_tin(kenh: str, account_id: str, external_chat_id: str) -> bool:
    """Cuộc chat này đã có ít nhất một tin trong kho chưa (0.174.0, cho `zalo_personal_channel.nhap_lich_su`)."""
    with _lock:
        r = _conn().execute(
            "SELECT 1 FROM messages m JOIN conversations c ON c.id = m.conversation_id"
            " WHERE c.channel_account_id=? AND c.external_chat_id=? LIMIT 1",
            (_tai_khoan_id(kenh, account_id), str(external_chat_id))).fetchone()
    return bool(r)


def first_order(kenh: str, account_id: str, external_chat_id: str) -> Optional[dict]:
    """The first message of this chat in display order: `{"key": its ORDER_KEY, "at": the oldest created_at}`, None when
    the chat has no message. For `zalo_personal_channel.nhap_lich_su`, which puts older messages above it."""
    with _lock:
        r = _conn().execute(
            "SELECT MIN(COALESCE(m.seq, m.id)), MIN(m.created_at) FROM messages m"
            " JOIN conversations c ON c.id = m.conversation_id WHERE c.channel_account_id=? AND c.external_chat_id=?",
            (_tai_khoan_id(kenh, account_id), str(external_chat_id))).fetchone()
    if not r or r[0] is None:
        return None
    return {"key": float(r[0]), "at": float(r[1])}


def _cat_nhom_mot_cuoc(db, conv_id: int, giu: int = GIU_TIN_NHOM) -> int:
    """Xoá các tin CŨ của một cuộc chat, chỉ giữ `giu` tin mới nhất. Trả số tin đã xoá. Phải gọi trong giao dịch đang mở.

    Mốc cắt là thứ tự (ORDER_KEY) của tin thứ `giu` tính từ mới nhất (theo chỉ mục `ix_msg_conv_order`, không quét cả bảng); chưa đủ
    `giu` tin thì mốc là NULL, phép so sánh không đúng với tin nào và không xoá gì. Tin nhập từ lịch sử có thể mang thứ tự âm, nên không
    lấy 0 làm mốc rỗng như trước."""
    # A pinned message stays (2026-11-24): the owner pinned it to find it again, so the trim must not take it away.
    keep = _pinned_ids(db, conv_id)
    skip = f" AND id NOT IN ({','.join('?' * len(keep))})" if keep else ""
    cur = db.execute(
        f"DELETE FROM messages WHERE conversation_id=? AND {ORDER_KEY} < "
        f"(SELECT {ORDER_KEY} FROM messages WHERE conversation_id=? ORDER BY {ORDER_KEY} DESC LIMIT 1 OFFSET ?)" + skip,
        (int(conv_id), int(conv_id), int(giu) - 1, *keep))
    return int(cur.rowcount or 0)


_DAU_CAT_NHOM = "cat_nhom_v1"


def _don_sao_luu_cat_nhom() -> int:
    """Xoá bản sao lưu của lần cắt nhóm cũ đã quá `NGAY_GIU_SAO_LUU` ngày. Trả số file đã xoá. Không ném."""
    n = 0
    try:
        goc = Path(DB_PATH)
        for f in goc.parent.glob(goc.name + ".bak-truoc-cat-nhom-*"):
            try:
                if _now() - f.stat().st_mtime > NGAY_GIU_SAO_LUU * 86400:
                    f.unlink()
                    n += 1
            except OSError:
                pass
    except Exception:      # noqa: BLE001
        pass
    return n



def customer_wrote(*needles: str) -> bool:
    """Any customer message in the inbox, on any channel, holds one of `needles` (forms of one link), in its text or
    in its metadata (a photo a customer sends keeps its link there: `image_url`, `mediaUrl`, a link card). A dedicated
    bot never sends a web image a customer wrote or sent (bot_images.py): a history read hands those back as a tool
    result. Scans the whole table on purpose, since a customer can write in one chat and the bot read it from
    another; it runs only when a bot is about to send a web image."""
    forms = [str(n) for n in dict.fromkeys(needles) if n]
    if not forms:
        return False
    cond = " OR ".join("instr(text, ?) > 0 OR instr(metadata_json, ?) > 0" for _ in forms)
    args = [x for f in forms for x in (f, f)]
    with _lock:
        row = _conn().execute(f"SELECT 1 FROM messages WHERE sender_type='customer' AND ({cond}) LIMIT 1",
                              args).fetchone()
    return row is not None


_E2EE_MARK = "zalo_e2ee_relabel_v1"


def relabel_e2ee() -> dict:
    """ONE-TIME (owner report 28/11/2026): personal Zalo messages stored before `zalo_e2ee` existed hold the raw
    ciphertext of an end-to-end encrypted chat. Replace it with the same sentence new ones get, in the messages and in
    the chat list's last line. Only the text changes, so it is safe to run again; the mark keeps it to one scan.

    Returns {"done_before", "messages", "chats"}. Never raises: called at start-up."""
    out = {"done_before": False, "messages": 0, "chats": 0}
    try:
        with _lock:
            db = _conn()
            if db.execute("SELECT 1 FROM sync_state WHERE key=?", (_E2EE_MARK,)).fetchone():
                out["done_before"] = True
                return out
            accounts = "SELECT id FROM channel_accounts WHERE channel='zalo_personal'"
            db.execute("BEGIN IMMEDIATE")      # all or nothing: a half-run must not leave the shared connection mid-transaction
            try:
                _relabel_e2ee_rows(db, accounts, out)
                db.execute("INSERT OR REPLACE INTO sync_state(key, value, updated_at) VALUES(?,?,?)",
                           (_E2EE_MARK, _json({"messages": out["messages"], "chats": out["chats"]}), _now()))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                out["messages"] = out["chats"] = 0
                raise
    except Exception as e:      # noqa: BLE001 - the inbox works without it; the next start tries again
        print(f"[conversations] relabel_e2ee: {type(e).__name__}: {e}", file=sys.stderr)
    return out


def _relabel_e2ee_rows(db: sqlite3.Connection, accounts: str, out: dict) -> None:
    """The work of `relabel_e2ee`, inside its transaction."""
    import zalo_e2ee
    text = zalo_e2ee.placeholder()
    rows = db.execute(
        "SELECT id, text, metadata_json FROM messages WHERE message_type='text' AND length(text) >= ?"
        " AND instr(text, ' ') = 0 AND conversation_id IN"
        f" (SELECT id FROM conversations WHERE channel_account_id IN ({accounts}))",
        (zalo_e2ee.MIN_LEN,)).fetchall()
    for r in rows:
        if zalo_e2ee.is_ciphertext(r["text"]):
            meta = dict(_loads(r["metadata_json"], {}) or {}, e2ee=True)
            db.execute("UPDATE messages SET text=?, metadata_json=? WHERE id=?", (text, _json(meta), r["id"]))
            out["messages"] += 1
    chats = db.execute(f"SELECT id, last_message FROM conversations WHERE channel_account_id IN ({accounts})"
                       " AND length(last_message) >= ? AND instr(last_message, ' ') = 0",
                       (zalo_e2ee.MIN_LEN,)).fetchall()
    for r in chats:
        if zalo_e2ee.is_ciphertext(r["last_message"]):
            db.execute("UPDATE conversations SET last_message=? WHERE id=?", (text, r["id"]))
            out["chats"] += 1


def cat_nhom_cu(giu: int = GIU_TIN_NHOM) -> dict:
    """DI TRÚ MỘT LẦN (0.65.12): các nhóm đã có từ trước bản này được cắt xuống còn `giu` tin mới nhất.

    Xoá là không hoàn tác, nên: (1) sao lưu NGUYÊN file kho một lần trước khi cắt (API sao lưu của SQLite, nhất quán cả khi đang ghi WAL),
    (2) chỉ chạy khi thật sự có nhóm vượt mức, (3) ghi dấu vào `sync_state` để lần khởi động sau không chạy lại, và chỉ ghi dấu SAU khi cắt
    xong (cắt dở thì lần sau chạy lại, cắt lại là vô hại). Sau đó gom chỗ trống (VACUUM) để file nhỏ lại thật; hỏng bước này (hết đĩa...) chỉ là
    file chưa nhỏ, không phải lỗi dữ liệu.

    Trả `{"da_chay", "nhom", "da_xoa", "sao_luu", "loi"}`. Không ném: gọi lúc khởi động."""
    out = {"da_chay": False, "nhom": 0, "da_xoa": 0, "sao_luu": "", "loi": ""}
    try:
        with _lock:
            db = _conn()
            if db.execute("SELECT 1 FROM sync_state WHERE key=?", (_DAU_CAT_NHOM,)).fetchone():
                out["da_chay"] = True
                _don_sao_luu_cat_nhom()
                return out
            ds = [int(r[0]) for r in db.execute(
                "SELECT m.conversation_id FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.chat_type='group' GROUP BY m.conversation_id HAVING COUNT(*) > ?", (int(giu),)).fetchall()]
            if ds:
                ngay = datetime.now().strftime("%Y%m%d-%H%M%S")
                bak = Path(str(DB_PATH) + f".bak-truoc-cat-nhom-{ngay}")
                dst = sqlite3.connect(str(bak))
                try:
                    db.backup(dst)
                finally:
                    dst.close()
                out["sao_luu"] = str(bak)
                db.execute("BEGIN IMMEDIATE")
                try:
                    for cid in ds:
                        out["da_xoa"] += _cat_nhom_mot_cuoc(db, cid, giu)
                    db.execute("COMMIT")
                except Exception:
                    db.execute("ROLLBACK")
                    raise
                out["nhom"] = len(ds)
            db.execute("INSERT OR REPLACE INTO sync_state(key, value, updated_at) VALUES(?,?,?)",
                       (_DAU_CAT_NHOM, _json({"nhom": out["nhom"], "da_xoa": out["da_xoa"], "sao_luu": out["sao_luu"]}), _now()))
            db.commit()
            if out["da_xoa"]:
                try:
                    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    db.execute("VACUUM")
                except Exception as ex:      # noqa: BLE001
                    print(f"[conversations] gom chỗ trống sau khi cắt nhóm lỗi: {type(ex).__name__}: {ex}", file=sys.stderr)
        out["da_chay"] = True
    except Exception as ex:      # noqa: BLE001
        out["loi"] = f"{type(ex).__name__}: {ex}"
        print(f"[conversations] cắt nhóm cũ lỗi: {out['loi']}", file=sys.stderr)
    return out


def tin_gan_day(channel: str, account_id: str, external_chat_id: str, limit: int = 30) -> List[dict]:
    """`limit` tin MỚI NHẤT của một cuộc chat theo khoá kênh, cũ trước mới sau. Chưa có hội thoại thì rỗng.

    Dùng làm NGỮ CẢNH cho bot trả lời trong nhóm (0.65.12). Không ném: lỗi kho thì bot trả lời không có ngữ cảnh, không hỏng lượt."""
    n = max(1, min(int(limit or 30), MAX_TIN_MOT_LAN))
    try:
        with _lock:
            rows = _conn().execute(
                "SELECT m.* FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=? ORDER BY COALESCE(m.seq, m.id) DESC LIMIT ?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id), n)).fetchall()
        return [dict(r) for r in reversed(rows)]
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] đọc tin gần đây lỗi: {type(ex).__name__}: {ex}", file=sys.stderr)
        return []


def history_window(channel: str, account_id: str, external_chat_id: str, limit: int = 30) -> tuple:
    """`(rows, newest_id)`: the `limit` newest messages of one chat, oldest first, as `tin_gan_day` reads them, and the
    highest message row id the chat holds, read under one lock (issue #1839). A bot rebuilds its history of a private
    chat from the rows and remembers `newest_id`, so its next turn asks only for what was written after it
    (`messages_after`). `([], 0)` when the chat has no conversation or on a read error. Never raises."""
    n = max(1, min(int(limit or 30), MAX_TIN_MOT_LAN))
    try:
        with _lock:
            db = _conn()
            key = _tai_khoan_id(channel, account_id)
            rows = db.execute(
                "SELECT m.* FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=? ORDER BY COALESCE(m.seq, m.id) DESC LIMIT ?",
                (key, str(external_chat_id), n)).fetchall()
            top = db.execute(
                "SELECT MAX(m.id) FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=?",
                (key, str(external_chat_id))).fetchone()
        return [dict(r) for r in reversed(rows)], (int(top[0] or 0) if top else 0)
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] history window read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return [], 0


def recalled_in(channel: str, account_id: str, external_chat_id: str, limit: int = 30) -> int:
    """How many of the `limit` newest messages of one chat were recalled (#2686): a bot that keeps a copy of the chat
    reads it again when this changes. 0 on a read error. Never raises."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT COUNT(*) FROM (SELECT m.sender_type, m.metadata_json FROM messages m JOIN conversations c"
                " ON c.id=m.conversation_id WHERE c.channel_account_id=? AND c.external_chat_id=? ORDER BY m.id DESC LIMIT ?)"
                " WHERE sender_type!='system' AND metadata_json LIKE '%\"recalled\"%'",
                (_tai_khoan_id(channel, account_id), str(external_chat_id), int(limit))).fetchone()
        return int(r[0] or 0)
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] recalled count failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return 0


def messages_after(channel: str, account_id: str, external_chat_id: str, after_id: int, limit: int = 100) -> List[dict]:
    """Messages of one chat written after message row `after_id`, in the order they were written (row id), at most
    `limit` (the oldest ones first). A message imported late from the history keeps its `seq` (see ORDER_KEY), so the
    caller can tell it belongs further up. `[]` on a read error. Never raises."""
    n = max(1, min(int(limit or 100), MAX_TIN_MOT_LAN))
    try:
        with _lock:
            rows = _conn().execute(
                "SELECT m.* FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=? AND m.id>? ORDER BY m.id ASC LIMIT ?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id), int(after_id or 0), n)).fetchall()
        return [dict(r) for r in rows]
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] messages after read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return []


def tin_theo_id(channel: str, account_id: str, external_chat_id: str, external_message_id: str) -> dict:
    """ONE stored message of a chat by the channel's own message id, `metadata` already parsed; {} if absent.

    Used to find the message a reply quotes (0.141.0, Zalo `replyTo.msgId`). Scoped to the same chat on purpose: a
    quote never points across chats, and an id from another chat must not leak that chat's content. Never raises."""
    mid = str(external_message_id or "").strip()
    if not mid:
        return {}
    try:
        with _lock:
            r = _conn().execute(
                "SELECT m.* FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=? AND m.external_message_id=? LIMIT 1",
                (_tai_khoan_id(channel, account_id), str(external_chat_id), mid)).fetchone()
        if r is None:
            return {}
        d = dict(r)
        d["metadata"] = _loads(d.pop("metadata_json", "{}"), {})
        return d
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] đọc tin theo id lỗi: {type(ex).__name__}: {ex}", file=sys.stderr)
        return {}


def own_messages_without_id(channel: str, account_id: str, external_chat_id: str, since: float, n: int = 10) -> list:
    """Messages this account sent in a chat (the bot, or the owner from the inbox) since `since` that still have no
    channel message id, newest first: `[{id, text}]` (0.334.0). Never raises.

    Javis writes those rows before Zalo gives the message an id; the id comes back with the message's echo in the read
    loop (`zalo_personal_channel.attach_echo_id`). A customer's reaction names the message by that id, so without
    it a heart on the bot's price quote could not be told apart from a heart on anything else."""
    try:
        with _lock:
            rows = _conn().execute(
                "SELECT m.id, m.text FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=? AND m.sender_type IN ('ai', 'human')"
                " AND (m.external_message_id IS NULL OR m.external_message_id='') AND m.created_at>=?"
                " ORDER BY m.id DESC LIMIT ?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id), float(since), int(n))).fetchall()
        return [dict(r) for r in rows]
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] đọc tin chưa có mã lỗi: {type(ex).__name__}: {ex}", file=sys.stderr)
        return []


def known_message_ids(channel: str, account_id: str, external_chat_id: str, ids) -> Optional[set]:
    """The ids among `ids` already stored in this chat. None when the chat has no conversation yet. Never raises
    (a read error answers "all known", so nothing is written twice on a bad read)."""
    wanted = [str(i) for i in (ids or []) if str(i or "")]
    try:
        with _lock:
            db = _conn()
            conv = db.execute("SELECT id FROM conversations WHERE channel_account_id=? AND external_chat_id=?",
                              (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
            if not conv:
                return None
            found: set = set()
            for i in range(0, len(wanted), 500):
                part = wanted[i:i + 500]
                rows = db.execute(
                    "SELECT external_message_id FROM messages WHERE conversation_id=? AND external_message_id IN ("
                    + ",".join("?" * len(part)) + ")", [int(conv["id"])] + part).fetchall()
                found.update(str(r[0]) for r in rows)
            return found
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] known ids read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return set(wanted)


def first_message_at(channel: str, account_id: str, external_chat_id: str) -> Optional[float]:
    """Time of the oldest message stored in this chat, None when there is none. Never raises (None on a read error)."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT MIN(m.created_at) FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        return float(r[0]) if r and r[0] is not None else None
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] first message read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return None


def last_customer_message_at(channel: str, account_id: str, external_chat_id: str) -> Optional[float]:
    """Time of the newest CUSTOMER message stored in this chat, None when the customer never wrote. Never raises."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT MAX(m.created_at) FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=? AND m.sender_type='customer'",
                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        return float(r[0]) if r and r[0] is not None else None
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] last customer message read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return None


def inbound_mark_at(channel: str, account_id: str, external_chat_id: str) -> Optional[float]:
    """Up to when the inbox holds this customer's messages: the newest customer message stored, or when the owner
    deleted the chat (what came before is gone on purpose). None when neither. Never raises (None on a read error)."""
    try:
        key, chat = _tai_khoan_id(channel, account_id), str(external_chat_id)
        with _lock:
            db = _conn()
            r = db.execute(
                "SELECT MAX(m.created_at) FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=? AND m.sender_type='customer'", (key, chat)).fetchone()
            d = db.execute("SELECT deleted_at FROM deleted_chats WHERE channel_account_id=? AND external_chat_id=?",
                           (key, chat)).fetchone()
        marks = [float(x) for x in ((r[0] if r else None), (d[0] if d else None)) if x is not None]
        return max(marks) if marks else None
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] inbound mark read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return None


def last_customer_message_on_account(channel: str, account_id: str) -> Optional[float]:
    """Time of the newest customer message stored for this channel account, in any chat. None when there is none.
    Never raises."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT MAX(m.created_at) FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND m.sender_type='customer'",
                (_tai_khoan_id(channel, account_id),)).fetchone()
        return float(r[0]) if r and r[0] is not None else None
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] last customer message read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return None


def own_messages_between(channel: str, account_id: str, external_chat_id: str, start: float, end: float,
                         n: int = 50) -> list:
    """Messages this account sent in a chat (the bot, or the owner from the inbox or the phone) with `start <=
    created_at <= end`: `[{id, text, external_message_id}]`, newest first. Never raises."""
    try:
        with _lock:
            rows = _conn().execute(
                "SELECT m.id, m.text, m.external_message_id FROM messages m"
                " JOIN conversations c ON c.id=m.conversation_id"
                " WHERE c.channel_account_id=? AND c.external_chat_id=? AND m.sender_type IN ('ai', 'human')"
                " AND m.created_at BETWEEN ? AND ? ORDER BY m.id DESC LIMIT ?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id), float(start), float(end),
                 int(n))).fetchall()
        return [dict(r) for r in rows]
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] own messages read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return []


def set_message_id(row_id: int, external_message_id: str) -> bool:
    """Give a stored message its channel id (see `own_messages_without_id`). False when the id is empty, already used in the
    same conversation, or the row already has one. Never raises."""
    mid = str(external_message_id or "").strip()
    if not mid:
        return False
    try:
        with _lock:
            db = _conn()
            r = db.execute("SELECT conversation_id, external_message_id FROM messages WHERE id=?", (int(row_id),)).fetchone()
            if r is None or str(r["external_message_id"] or ""):
                return False
            if db.execute("SELECT 1 FROM messages WHERE conversation_id=? AND external_message_id=?",
                          (r["conversation_id"], mid)).fetchone():
                return False
            db.execute("UPDATE messages SET external_message_id=? WHERE id=?", (mid, int(row_id)))
            db.commit()
        return True
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] gắn mã tin lỗi: {type(ex).__name__}: {ex}", file=sys.stderr)
        return False



# Why a reply is not shown as sent, as a short code the inbox translates (never a sentence: the screen has two
# languages). `stale` is never stored: `_delivery_view` gives it to a reply left on "sending" for too long.
ZALO_DELIVERY_REASONS = ("superseded", "silent", "image_unconfirmed", "bot_stopped", "interrupted")
# A send takes seconds. A reply still "sending" after this long was never settled (the server stopped mid-send, or
# the transport never ran): the inbox then says the outcome is unknown instead of "sending" for ever.
ZALO_SENDING_STALE = 300.0


def _delivery_view(md, created_at, now: float):
    """The receipt as the inbox should show it: a "sending" older than ZALO_SENDING_STALE reads as unknown. The
    stored row is left alone, so a transport that does settle late still wins on the next read. Both receipts:
    personal Zalo's `zalo_delivery` and the other channels' `delivery` (`set_delivery`)."""
    for key in ("zalo_delivery", "delivery"):
        dl = md.get(key) if isinstance(md, dict) else None
        if not isinstance(dl, dict) or dl.get("state") != "sending":
            continue
        try:
            old = float(now) - float(created_at or 0) > ZALO_SENDING_STALE
        except (TypeError, ValueError):
            old = False
        if old:
            md[key] = {"state": "unknown", "error": "", "reason": "stale"}


def set_zalo_delivery(message_id: int, state: str, error: str = "", reason: str = "") -> bool:
    """Set the send outcome for exactly one pending Zalo AI reply.

    The inbox initially records a bot answer BEFORE transport runs. That is
    *not* a delivered message. Only the transport may advance it from
    'sending' to 'accepted', 'failed' or 'unknown' (e.g. CLI timeout).
    'accepted' means the channel reported success, NOT that a recipient read it.
    Idempotent: no later call can overwrite a settled receipt.

    `error` is what the gateway said, word for word. `reason` is one of ZALO_DELIVERY_REASONS, for an outcome Javis
    itself decided; anything else is dropped.
    """
    if state not in ("accepted", "failed", "unknown", "cancelled"):
        return False
    try:
        with _lock:
            db = _conn()
            row = db.execute(
                "SELECT m.metadata_json FROM messages m "
                "JOIN conversations c ON c.id=m.conversation_id "
                "WHERE m.id=? AND m.sender_type='ai' "
                "AND c.channel_account_id LIKE 'zalo_personal:%'",
                (int(message_id),)).fetchone()
            if not row:
                return False
            md = _loads(row["metadata_json"], {})
            delivery = md.get("zalo_delivery") if isinstance(md, dict) else None
            if not isinstance(delivery, dict) or delivery.get("state") != "sending":
                return False
            md["zalo_delivery"] = {
                "state": state,
                "error": str(error or "")[:300] if state != "accepted" else "",
                "reason": reason if state != "accepted" and reason in ZALO_DELIVERY_REASONS else "",
            }
            db.execute("UPDATE messages SET metadata_json=? WHERE id=?",
                       (_json(md), int(message_id)))
            db.commit()
        return True
    except Exception as ex:  # noqa: BLE001 - failed receipt never interrupts sending
        print(f"[conversations] set_zalo_delivery failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return False


# The outcomes of `set_delivery`. "" = the transport reported nothing: the mark is dropped, the message reads as it
# did before receipts existed.
DELIVERY_STATES = ("accepted", "partial", "failed", "unknown", "")
DELIVERY_REASONS = ("interrupted",)


def _customer_waits_again(db, message_id: int) -> None:
    """The newest message of a chat is an answer that did not go out: the customer's last message is still the last word
    there, so the list shows that one and the chat counts as unanswered. Without this the chat read as answered and the
    failure showed only to whoever opened it. Runs inside the caller's transaction."""
    row = db.execute("SELECT conversation_id FROM messages WHERE id=?", (message_id,)).fetchone()
    cid = row["conversation_id"]
    newest = db.execute("SELECT id FROM messages WHERE conversation_id=? ORDER BY COALESCE(seq, id) DESC LIMIT 1",
                        (cid,)).fetchone()
    asked = db.execute("SELECT text, message_type FROM messages WHERE conversation_id=? AND sender_type='customer'"
                       " ORDER BY COALESCE(seq, id) DESC LIMIT 1", (cid,)).fetchone()
    if not asked or not newest or int(newest["id"]) != message_id:
        return
    words = str(asked["text"] or "").strip().replace("\n", " ")[:200] or f"[{asked['message_type']}]"
    db.execute("UPDATE conversations SET last_sender_type='customer', last_message=? WHERE id=? AND last_sender_type='ai'",
               (words, cid))


def set_delivery(message_id: int, state: str, error: str = "", reason: str = "") -> bool:
    """Settle one bot answer that is still "sending", on any channel but personal Zalo (`set_zalo_delivery`, which has
    its own states). Called once per answer by `bot_delivery`. Same rules: only a pending answer of the bot is settled,
    and a settled one is never overwritten. `error` is what the channel said, `reason` one of DELIVERY_REASONS."""
    if state not in DELIVERY_STATES:
        return False
    try:
        with _lock:
            db = _conn()
            row = db.execute("SELECT metadata_json FROM messages WHERE id=? AND sender_type='ai'",
                             (int(message_id),)).fetchone()
            md = _loads(row["metadata_json"], {}) if row else None
            pending = md.get("delivery") if isinstance(md, dict) else None
            if not isinstance(pending, dict) or pending.get("state") != "sending":
                return False
            if state:
                bad = state != "accepted"
                md["delivery"] = {"state": state, "error": str(error or "")[:300] if bad else "",
                                  "reason": reason if bad and reason in DELIVERY_REASONS else ""}
            else:
                md.pop("delivery")
            db.execute("UPDATE messages SET metadata_json=? WHERE id=?", (_json(md), int(message_id)))
            if state == "failed":
                _customer_waits_again(db, int(message_id))
            db.commit()
        return True
    except Exception as ex:  # noqa: BLE001 - a receipt never interrupts sending
        print(f"[conversations] set_delivery failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return False


# ============================================================
# Đọc
# ============================================================
def _conv_public(r: dict) -> dict:
    d = dict(r)
    d["metadata"] = _loads(d.pop("metadata_json", "{}"), {})
    # Pinned messages carry snapshots: the list and the 5-second poll get only their ids (`pins_of` reads the rest).
    if isinstance(d["metadata"], dict) and "pins" in d["metadata"]:
        d["pin_ids"] = [int(p["id"]) for p in _pin_list({"pins": d["metadata"].pop("pins")})]
    d["channel_label"] = (_channels.nhan_giao_dien(d.get("channel") or "")
                          if _channels.spec(d.get("channel") or "") else (d.get("channel") or ""))
    # How a rename from the inbox reaches the platform: "title", "alias" or "" (Javis only). See `channels.rename_kind`.
    d["rename_remote"] = _channels.rename_kind(d.get("channel") or "", d.get("chat_type") or "")
    _comment_title(d)
    # Whether the row is a public comment thread, so the dashboard need not know each channel's chat id rules.
    d["is_comment"] = is_comment_chat(d)
    if not d.get("title"):
        if d.get("chat_type") == "group":
            # KHÔNG mượn tên khách: khách gắn với cuộc chat là NGƯỜI NHẮN ĐẦU TIÊN, nên nhóm
            # chưa biết tên hiện thành tên một người trong nhóm (chủ thấy nhóm "Test Bot Zalo"
            # hiện là "Minh Quý"). Đuôi id đủ để phân biệt các nhóm chưa rõ tên với nhau.
            cid = str(d.get("external_chat_id") or "")
            import localefmt
            d["title"] = (localefmt.chu(f"Nhóm …{cid[-6:]}", f"Group …{cid[-6:]}") if cid
                          else localefmt.chu("Nhóm chưa rõ tên", "Unnamed group"))
        else:
            d["title"] = d.get("customer_name") or d.get("external_chat_id") or ""
    return d


# Tình trạng lọc ở hòm thư (0.65.3). "Đang tiếp quản" = người thật đã nhận cuộc chat, bot im.
# "Cần trả lời" = khách nhắn cuối mà chưa ai đáp, chưa có người tiếp quản (bot trực hoặc chờ người), VÀ
#   - là chat riêng, hoặc
#   - là nhóm mà bot vừa cân nhắc nói rồi im (`hesitant`, từ kho bộ phán xử).
# Nhóm thì phải có điều kiện thứ hai: bot chỉ nói khi được gọi thì khách nhắn cuối trong nhóm là chuyện bình thường,
# đếm hết vào "cần trả lời" thì bộ lọc đầy rác và mất tác dụng.
_LOC_TINH_TRANG = {
    "unread": "c.unread_count>0",
    "human": "c.mode='human'",
}
_KHACH_CHUA_DAP = "c.last_sender_type='customer' AND c.mode IN ('ai','waiting','draft')"


def _sql_can_tra_loi(hesitant) -> tuple:
    """(điều kiện SQL, tham số) của "cần trả lời". `hesitant`: các cặp (bot_id, chat_id) nhóm bot đã cân nhắc rồi im."""
    pairs = [(str(a), str(b)) for a, b in (hesitant or [])][:200]
    if not pairs:
        return f"({_KHACH_CHUA_DAP} AND c.chat_type='private')", []
    vals = ",".join(["(?,?)"] * len(pairs))
    return (f"({_KHACH_CHUA_DAP} AND (c.chat_type='private' OR (c.bot_id, c.external_chat_id) IN (VALUES {vals})))",
            [x for p in pairs for x in p])


def can_tra_loi(item: dict, hesitant=None) -> bool:
    """Bản Python của điều kiện SQL ở trên, cho từng hàng danh sách (thẻ "Cần trả lời")."""
    if item.get("last_sender_type") != "customer" or str(item.get("mode") or "ai") not in ("ai", "waiting", "draft"):
        return False
    if item.get("chat_type") != "group":
        return True
    return (str(item.get("bot_id") or ""), str(item.get("external_chat_id") or "")) in {
        (str(a), str(b)) for a, b in (hesitant or [])}


# Zalo writes "X đã đồng ý kết bạn" / "Bạn vừa kết bạn với X" into the chat as if the other side had typed it. Nobody is
# waiting for an answer to that (owner, 2026-10-28), so it never puts a chat under "Needs you".
_TIN_KET_BAN = re.compile(r"(đã đồng ý kết bạn|vừa kết bạn với|đã trở thành bạn|accepted your friend request|are now friends)",
                          re.IGNORECASE)


def la_tin_ket_ban(text: Any) -> bool:
    """The message only says a friend request was accepted (no question in it)."""
    return bool(_TIN_KET_BAN.search(str(text or "")))


def khach_dang_cho(item: dict, hesitant=None) -> bool:
    """A customer waits for the OWNER right now (Chatbot v5 "Needs you"): the last message is the customer's and nobody
    answered it (`can_tra_loi`), the owner has not opened the chat since (it is still unread: opening it, or a reply, takes
    it off the list until the customer writes again), and it is more than a friend-request notice."""
    if not can_tra_loi(item, hesitant):
        return False
    if int(item.get("unread_count") or 0) <= 0:
        return False
    return not la_tin_ket_ban(item.get("last_message"))


BOT_KHONG_CO = "-"      # giá trị `bot_id` của bộ lọc để chỉ lấy cuộc chat KHÔNG có bot trực

# The inbox's quick row (owner, 2026-11-24: "lọc tin nhắn, lọc bình luận, lọc số điện thoại riêng"): a Facebook Page
# mixes Messenger chats and comment threads in one list. A comment thread is a public comment under a post: Facebook
# `cmt:` and Instagram `igc:` on a Page (the messenger channel), and every Threads chat. Everything else, private chats
# and groups alike, is a message. `is_comment_chat` is the same rule for one row.
KINDS = ("message", "comment")
_POST_ID_RE = re.compile(r"\d{5,25}_\d{5,25}")
_CORE_COMMENT_SQL = ("c.channel_account_id LIKE 'threads:%' OR (c.channel_account_id LIKE 'messenger:%'"
                     " AND (c.external_chat_id LIKE 'cmt:%' OR c.external_chat_id LIKE 'igc:%'))")


def _comment_sql() -> str:
    """The SQL test for a public comment thread: Messenger and Threads by their own rules, plus every Store pack
    channel that declares `COMMENT_CHAT_PREFIX` (2026-12-15, Pancake comments). Built per call because a pack can be
    installed while Javis runs; `channels.comment_prefixes` only returns ids and prefixes made of [a-z0-9_:], so they
    are safe inside the LIKE patterns."""
    parts = [_CORE_COMMENT_SQL]
    try:
        for ch, prefix in sorted(_channels.comment_prefixes().items()):
            parts.append(f"(c.channel_account_id LIKE '{ch}:%' AND c.external_chat_id LIKE '{prefix}%')")
    except Exception as ex:  # noqa: BLE001 - a broken registry costs only the pack threads, never the inbox
        print(f"[conversations] comment prefixes: {type(ex).__name__}: {ex}", file=sys.stderr)
    return "(" + " OR ".join(parts) + ")"
# `contact` holds a phone as `0xxxxxxxxx` or else an email (`find_contact`): a phone is a contact without "@".
_PHONE_SQL = "(c.contact!='' AND c.contact NOT LIKE '%@%')"


def is_comment_chat(conv: dict) -> bool:
    """Whether a conversation row (`channel_account_id`, `external_chat_id`) is a public comment thread."""
    c = conv or {}
    channel = str(c.get("channel_account_id") or "").split(":", 1)[0]
    if channel == "threads":
        return True
    chat = str(c.get("external_chat_id") or "")
    if channel == "messenger":
        return chat.startswith(("cmt:", "igc:"))
    try:
        prefix = _channels.comment_prefix(channel)
    except Exception:  # noqa: BLE001
        prefix = ""
    return bool(prefix) and chat.startswith(prefix)


def _comment_title(d: dict) -> None:
    """A comment thread is named after the customer who wrote its top-level comment (owner, 2026-11-30, with a Pancake
    screenshot: "tên của hội thoại bình luận cũng phải là tên của khách"). The channel names a thread after its post
    ("Bình luận: <post>"); that name moves to `thread_title` and the customer's name takes `title`. A name the owner
    gave the thread (title differs from the channel's) stays. The customer of a thread is its first writer, which is
    the top-level comment's author whenever the thread started there. No name known: the post name stays."""
    if not is_comment_chat(d):
        return
    title = str(d.get("title") or "")
    name = str(d.get("customer_name") or "").strip()
    auto = not title or title == str(d.get("channel_title") or title)
    if auto and name and name != title:
        d["thread_title"] = title
        d["title"] = name


def set_message_meta(message_id: int, patch: dict) -> bool:
    """Merge `patch` into one message's metadata (a key set to None is removed). False when there is no such message."""
    if not isinstance(patch, dict) or not patch:
        return False
    with _lock:
        db = _conn()
        r = db.execute("SELECT metadata_json FROM messages WHERE id=?", (int(message_id),)).fetchone()
        if r is None:
            return False
        meta = _loads(r["metadata_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        for k, v in patch.items():
            if v is None:
                meta.pop(k, None)
            else:
                meta[k] = v
        db.execute("UPDATE messages SET metadata_json=? WHERE id=?", (_json(meta), int(message_id)))
        db.commit()
    return True


def private_chat_of_comment(account_key: str, comment_id: str) -> int:
    """The private chat (Messenger or Instagram direct messages) that a private reply to comment `comment_id` opened,
    or 0. Newer replies mark the comment itself (`metadata.private_dm`); older ones only left `from_comment` on the
    first message of that private chat."""
    cid = str(comment_id or "").strip()
    if not cid:
        return 0
    with _lock:
        db = _conn()
        rows = db.execute(
            "SELECT m.metadata_json FROM messages m JOIN conversations c ON c.id=m.conversation_id"
            " WHERE c.channel_account_id=? AND m.external_message_id=? AND m.sender_type='customer'",
            (str(account_key), cid)).fetchall()
        for r in rows:
            meta = _loads(r["metadata_json"], {})
            dm = int((meta or {}).get("private_dm") or 0) if isinstance(meta, dict) else 0
            if dm and db.execute("SELECT 1 FROM conversations WHERE id=?", (dm,)).fetchone():
                return dm
        r = db.execute(
            "SELECT m.conversation_id FROM messages m JOIN conversations c ON c.id=m.conversation_id"
            " WHERE c.channel_account_id=? AND m.metadata_json LIKE ? ORDER BY m.id DESC LIMIT 1",
            (str(account_key), f'%"from_comment": {_json(cid)}%')).fetchone()
    return int(r[0]) if r else 0


# Rules the owner taught for ONE chat (2026-11-30, inbox "Bàn với Agent", "Chỉ khách này"). Kept apart from the customer
# profile: the profile is model-written data the bot is told never to take orders from, and a group or a comment thread
# has no profile the bot reads. These are the owner's own words, read on every bot turn of that chat.
TAUGHT_RULES_MAX = 20
TAUGHT_RULE_CHARS = 300


def taught_rules(conv: dict) -> List[dict]:
    """[{key, text, at}] of a conversation row (`metadata.taught_rules`), oldest first."""
    v = ((conv or {}).get("metadata") or {}).get("taught_rules")
    return [r for r in v if isinstance(r, dict) and str(r.get("text") or "").strip()] if isinstance(v, list) else []


def add_taught_rule(conversation_id: int, key: str, text: str) -> bool:
    """Keep one owner rule on a chat (the same key once). False when there is no such conversation or the chat already
    holds `TAUGHT_RULES_MAX` rules."""
    c = chi_tiet(int(conversation_id))
    if not c:
        return False
    rules = [r for r in taught_rules(c) if r.get("key") != key]
    if len(rules) >= TAUGHT_RULES_MAX:
        return False
    rules.append({"key": str(key), "text": " ".join(str(text or "").split())[:TAUGHT_RULE_CHARS], "at": _now()})
    return _set_meta_key(int(conversation_id), "taught_rules", rules)


def remove_taught_rule(conversation_id: int, key: str) -> bool:
    """Drop one owner rule of a chat. True when it was there."""
    c = chi_tiet(int(conversation_id))
    rules = taught_rules(c or {})
    left = [r for r in rules if r.get("key") != key]
    if not c or len(left) == len(rules):
        return False
    return _set_meta_key(int(conversation_id), "taught_rules", left or None)


def taught_rules_of_chat(channel: str, account_id: str, external_chat_id: str) -> List[str]:
    """The owner's rules for one chat by its channel key, for the bot's prompt. [] on any miss; never raises."""
    try:
        with _lock:
            r = _conn().execute("SELECT metadata_json FROM conversations WHERE channel_account_id=? AND external_chat_id=?",
                                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        meta = _loads(r["metadata_json"], {}) if r else {}
        return [str(x["text"]) for x in taught_rules({"metadata": meta if isinstance(meta, dict) else {}})]
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] taught rules read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return []


def is_phone_contact(contact: Any) -> bool:
    """Whether the contact a customer left (`conversations.contact`) is a phone number rather than an email."""
    t = str(contact or "")
    return bool(t) and "@" not in t


def quick_match(conv: dict, kind: str = "", has_phone: bool = False) -> bool:
    """Whether a row passes the quick row's two filters: `kind` (message | comment, anything else ignored) and
    `has_phone`. The same rule as `danh_sach` applies in SQL."""
    if has_phone and not is_phone_contact(conv.get("contact")):
        return False
    if kind in KINDS:
        return is_comment_chat(conv) == (kind == "comment")
    return True


def danh_sach(channel: str = "", bot_id: str = "", account_id: str = "", q: str = "",
              mode: str = "", limit: int = 50, offset: int = 0, status: str = "", chat_type: str = "",
              hesitant=None, tag: int = 0, has_contact: bool = False, sort: str = "",
              hidden: str = "", account_ids=None, ids=None, tags_any=None, tags_none=None,
              since: float = 0, until: float = 0, last_by: str = "", pinned: bool = False,
              _light: bool = False, exclude_account_ids=None, kind: str = "", has_phone: bool = False,
              network: str = "", _maybe_you=None, q_text_only: bool = False, _max: int = MAX_DANH_SACH) -> List[dict]:
    """Danh sách hội thoại, ĐÃ GHIM rồi tới MỚI NHẤT TRƯỚC, kèm tên khách và kênh.

    `q` tìm theo tên khách, tiêu đề, id chat, tin cuối (LIKE, không phân biệt hoa thường).
    `status` (unread | need_reply | human) và `chat_type` (group | private): giá trị lạ thì BỎ QUA bộ lọc đó, vì
    một giá trị cũ còn lưu ở trình duyệt không được làm hòm thư trống trơn. `bot_id="-"`: chỉ cuộc chat không có bot.

    `tag` (an inbox tag id): only conversations carrying it. `has_contact`: only conversations where the customer left a
    phone number or email. `sort="waiting"`: conversations whose last message is an unanswered customer message come
    first, the one waiting longest on top (the rest follow, newest first). Each row carries `tags`.

    `hidden` (2026-10-25, row menu "Hide conversation"): "exclude" leaves hidden conversations out (the inbox list),
    "only" returns just them (the "Hidden" filter), "" ignores the flag (other callers, such as the bot form's chat
    picker, still see every chat).

    Chatbot v5 (2026-10-28): `account_ids` (several account keys, "<channel>:<id>") keeps only those accounts, the
    channel picker's ticks; `ids` keeps only these conversation ids, in the usual order (the inbox filters by who is
    handling a chat in Python, then asks for one page of the ids it kept); `tags_any` / `tags_none` (tag ids) keep
    conversations carrying at least one of, or none of, those tags.

    The quick row (2026-11-24): `kind` ("message" | "comment", anything else ignored) keeps chats or public comment
    threads (`_comment_sql`); `has_phone` keeps conversations whose customer left a phone number (an email alone does not
    count, unlike `has_contact`).

    `q_text_only` (C6, 2026-12-20): `q` matches the customer's name, the chat title and the last message only, never a
    phone number or a chat id. The customer inbox of an account that is not the owner searches this way.
    """
    n = max(1, min(int(limit or 50), MAX_STATE_ROWS if _light else _max))
    o = max(0, int(offset or 0))
    where, args = _list_where(channel, bot_id, account_id, q, mode, status, chat_type, hesitant, tag, has_contact,
                              hidden, account_ids, ids, tags_any, tags_none, since, until, last_by, pinned,
                              exclude_account_ids, kind, has_phone, network, q_text_only=q_text_only)
    cols = ("c.id, c.bot_id, c.chat_type, c.external_chat_id, c.channel_account_id, c.mode, c.last_sender_type,"
            " c.unread_count, c.last_message, c.metadata_json, c.contact, a.channel AS channel" if _light else
            "c.*, a.channel AS channel, a.display_name AS account_name,"
            " k.name AS customer_name, k.external_user_id AS customer_external_id, k.phone AS customer_phone")
    # Two ways to read a page in the list's order (performance, 2026-12-14). Walking index ix_conv_order reads the
    # rows already sorted and stops when the page is full: right when the filters keep a fair share of the inbox.
    # When they keep few rows (a search, a tag, one small account), SQLite finds those rows first and sorts them, as
    # it always did: the "+" keeps it from walking the whole index for a handful of matches.
    walk = sort != "waiting" and ids is None and _walk_in_order(
        n + o, status, channel, bot_id, account_id, q, mode, status, chat_type, tag, has_contact, hidden, account_ids,
        tags_any, tags_none, since, until, last_by, pinned, exclude_account_ids, kind, has_phone, network)
    sql = (
        "SELECT " + cols +
        " FROM conversations c" + (" INDEXED BY ix_conv_order" if walk else "") +
        (" CROSS" if walk else "") + " JOIN channel_accounts a ON a.id=c.channel_account_id"
        " LEFT JOIN customers k ON k.id=c.customer_id"
        + (" WHERE " + " AND ".join(where) if where else "")
        + (" ORDER BY " + _SORT_WAITING if sort == "waiting" else
           f" ORDER BY {'' if walk else '+'}c.pinned DESC, {_LIST_TIME_C} DESC, c.id DESC")
        + " LIMIT ? OFFSET ?"
    )
    args += [n, o]
    if _light and _maybe_you is not None:
        # `state_rows(maybe_you=...)`: the same rows, cut by SQLite to those that can be under "Needs you" before
        # Python builds one dict per row. The cut is applied AFTER the limit, so it is the same window of rows.
        called = [str(x) for x in _maybe_you][:MAX_CALLED_CHATS]
        sql = ("SELECT * FROM (" + sql + ") WHERE " + _MAYBE_YOU_SQL
               + (" OR external_chat_id IN (" + ",".join("?" * len(called)) + ")" if called else ""))
        args += called
    with _lock:
        # The state read is the heavy one (thousands of rows) and the one a quiet inbox repeats: kept. A page is small.
        rows = _kept_read(_conn(), sql, args) if _light else _conn().execute(sql, args).fetchall()
    if _light:
        out = []
        for r in rows:
            d = _row(r)
            d["metadata"] = _loads(d.pop("metadata_json", "{}"), {})
            out.append(d)
        return out
    out = [_conv_public(_row(r)) for r in rows]
    tags = conversation_tags([c["id"] for c in out])
    for c in out:
        c["tags"] = tags.get(int(c["id"]), [])
    return out


def _key_filters(channel, bot_id, account_id, q, mode, status, chat_type, tag, has_contact, hidden, account_ids,
                 tags_any, tags_none, since, until, last_by, pinned, exclude_account_ids, kind, has_phone,
                 network, sums: bool = False) -> Optional[tuple]:
    """(WHERE parts, arguments) over `inbox_counts c` and `channel_accounts a` when every filter given is one of that
    table's key columns (account, bot, chat type, hidden, network, and the channel through the account); None as soon
    as any other filter is set. The same conditions `_list_where` writes for those filters.

    `sums=True` also lets `status` unread or human through: the caller then sums that column (`_STATUS_SUM`) instead
    of `n`, and the WHERE parts here do not carry the status."""
    if (q or mode or status == "need_reply" or (status in _LOC_TINH_TRANG and not sums) or (tag and int(tag) > 0)
            or has_contact or has_phone or kind in KINDS or since or until or last_by in LAST_BY or pinned
            or [t for t in (tags_any or []) if str(t).isdigit()] or [t for t in (tags_none or []) if str(t).isdigit()]):
        return None
    where, args = _base_where(account_ids=account_ids, exclude_account_ids=exclude_account_ids, network=network)
    if channel:
        where.append("a.channel=?"); args.append(str(channel))
    if bot_id == BOT_KHONG_CO:
        where.append("c.bot_id=''")
    elif bot_id:
        where.append("c.bot_id=?"); args.append(str(bot_id))
    if chat_type in ("group", "private"):
        where.append("c.chat_type=?"); args.append(chat_type)
    if account_id:
        where.append("c.channel_account_id=?"); args.append(str(account_id))
    if hidden == "exclude":
        where.append("c.hidden=0")
    elif hidden == "only":
        where.append("c.hidden=1")
    return where, args


_COUNTS_FROM = "inbox_counts c JOIN channel_accounts a ON a.id=c.channel_account_id"
_STATUS_SUM = {"unread": "unread", "human": "human"}      # `status` filter -> the inbox_counts column counting it


def _walk_in_order(need: int, status: str, *filters) -> bool:
    """Whether a page of `need` rows is cheaper read off index ix_conv_order than found first and sorted. Only when
    every filter is a key column of `inbox_counts`, which then says exactly how many conversations match: walking
    reads about `need` x (all / matching) index rows, finding and sorting reads the matching ones. `filters`: the
    arguments of `_key_filters`, in its order."""
    key = _key_filters(*filters, sums=True)
    if key is None:
        return False
    where, args = key
    col = _STATUS_SUM.get(status, "n")
    with _lock:
        db = _conn()
        match = int(db.execute(f"SELECT COALESCE(SUM(c.{col}), 0) FROM {_COUNTS_FROM}"
                               + (" WHERE " + " AND ".join(where) if where else ""), args).fetchone()[0] or 0)
        if not match:
            return False
        every = int(db.execute("SELECT COALESCE(SUM(n), 0) FROM inbox_counts").fetchone()[0] or 0)
    # Measured on 100,000 conversations (2026-12-14): walking wins up to about twice the matching rows read, then the
    # sort of the matching rows is cheaper (a 5,000-row state read of one account among eight, for instance).
    return need * every <= 2 * match * match


def _list_where(channel: str = "", bot_id: str = "", account_id: str = "", q: str = "", mode: str = "",
                status: str = "", chat_type: str = "", hesitant=None, tag: int = 0, has_contact: bool = False,
                hidden: str = "", account_ids=None, ids=None, tags_any=None, tags_none=None, since: float = 0,
                until: float = 0, last_by: str = "", pinned: bool = False, exclude_account_ids=None, kind: str = "",
                has_phone: bool = False, network: str = "", q_text_only: bool = False) -> tuple:
    """WHERE parts and arguments of `danh_sach` (and `count_list`), over `conversations c`, `channel_accounts a` and
    `customers k`. `q_text_only`: see `danh_sach`."""
    where, args = _base_where(account_ids, ids, tags_any, tags_none, since, until, last_by, pinned,
                              exclude_account_ids, network)
    if channel:
        where.append("a.channel=?"); args.append(str(channel))
    if bot_id == BOT_KHONG_CO:
        where.append("c.bot_id=''")
    elif bot_id:
        where.append("c.bot_id=?"); args.append(str(bot_id))
    if status == "need_reply":
        sql_nr, args_nr = _sql_can_tra_loi(hesitant)
        where.append(sql_nr); args += args_nr
    elif status in _LOC_TINH_TRANG:
        where.append("(" + _LOC_TINH_TRANG[status] + ")")
    if chat_type in ("group", "private"):
        where.append("c.chat_type=?"); args.append(chat_type)
    if account_id:
        where.append("c.channel_account_id=?"); args.append(str(account_id))
    if mode:
        where.append("c.mode=?"); args.append(str(mode))
    if tag and int(tag) > 0:
        where.append("c.id IN (SELECT conversation_id FROM conversation_tags WHERE tag_id=?)"); args.append(int(tag))
    if has_contact:
        where.append("c.contact!=''")
    if has_phone:
        where.append(_PHONE_SQL)
    if kind in KINDS:
        where.append(("" if kind == "comment" else "NOT ") + _comment_sql())
    if hidden == "exclude":
        where.append("c.hidden=0")
    elif hidden == "only":
        where.append("c.hidden=1")
    if q and q_text_only:
        like = f"%{str(q).strip()}%"
        where.append("(k.name LIKE ? OR c.title LIKE ? OR c.last_message LIKE ?)"); args += [like, like, like]
    elif q:
        like = f"%{str(q).strip()}%"
        dk = ["k.name LIKE ?", "c.title LIKE ?", "c.external_chat_id LIKE ?", "c.last_message LIKE ?"]
        args += [like, like, like, like]
        # Gõ số điện thoại: khớp số đã lưu của khách theo cả dạng 0912... lẫn 84912..., và id cuộc chat của những kênh lấy
        # chính số làm id (WhatsApp giữ 84912...). Viết cách quãng "0912 345 678" cũng khớp.
        for v in bien_the_sdt(q):
            dk += ["k.phone LIKE ?", "c.external_chat_id LIKE ?"]
            args += [f"%{v}%", f"%{v}%"]
        if _POST_ID_RE.fullmatch(str(q).strip()):
            # A Facebook post id (2026-11-29, the ad card's "Comments" button): the comment threads under that post
            # (`metadata.post.id`) and the chats opened from an ad on it (`metadata.ad.id`).
            dk.append("c.metadata_json LIKE ?"); args.append(f'%"{str(q).strip()}"%')
        where.append("(" + " OR ".join(dk) + ")")
    return where, args


def count_list(channel: str = "", bot_id: str = "", account_id: str = "", q: str = "", mode: str = "",
               status: str = "", chat_type: str = "", hesitant=None, tag: int = 0, has_contact: bool = False,
               hidden: str = "", account_ids=None, tags_any=None, tags_none=None, since: float = 0, until: float = 0,
               last_by: str = "", pinned: bool = False, exclude_account_ids=None, kind: str = "",
               has_phone: bool = False, network: str = "") -> int:
    """How many conversations `danh_sach` would list with these filters, counted in SQL (one number, no rows). The
    Channels tab pages an account's chats with it instead of reading every row to count them (owner, 2026-11-30)."""
    key = _key_filters(channel, bot_id, account_id, q, mode, status, chat_type, tag, has_contact, hidden, account_ids,
                       tags_any, tags_none, since, until, last_by, pinned, exclude_account_ids, kind, has_phone, network)
    if key is not None:
        # Only filters `inbox_counts` knows (one account's chats, a chat type): the number is already there.
        with _lock:
            return int(_conn().execute(f"SELECT COALESCE(SUM(c.n), 0) FROM {_COUNTS_FROM}"
                                       + (" WHERE " + " AND ".join(key[0]) if key[0] else ""), key[1]).fetchone()[0] or 0)
    where, args = _list_where(channel, bot_id, account_id, q, mode, status, chat_type, hesitant, tag, has_contact,
                              hidden, account_ids, None, tags_any, tags_none, since, until, last_by, pinned,
                              exclude_account_ids, kind, has_phone, network)
    sql = ("SELECT COUNT(*) FROM conversations c"
           " JOIN channel_accounts a ON a.id=c.channel_account_id"
           " LEFT JOIN customers k ON k.id=c.customer_id"
           + (" WHERE " + " AND ".join(where) if where else ""))
    with _lock:
        return int(_conn().execute(sql, args).fetchone()[0] or 0)


# "Waiting longest" (Pancake's "đợi phản hồi lâu nhất"): an unanswered customer message first, oldest of those on top.
_SORT_WAITING = (f"CASE WHEN {_KHACH_CHUA_DAP} THEN 0 ELSE 1 END,"
                 f" CASE WHEN {_KHACH_CHUA_DAP} THEN COALESCE(c.last_message_at, c.updated_at) END ASC,"
                 " COALESCE(c.last_message_at, c.updated_at) DESC, c.id DESC")


def dem_bo_loc(hesitant=None, exclude_account_ids=None) -> dict:
    """Số hội thoại cho từng lựa chọn của bộ lọc hòm thư, tính trên TOÀN hòm thư và không phụ thuộc bộ lọc đang
    chọn: con số ở dropdown không nhảy mỗi lần lọc, và biết bot nào còn việc mà không phải mở ra xem.

    `{"tong", "bots": {bot_id: {tong, unread, need_reply, human}}, "status": {...}, "type": {group, private}}`.
    Cuộc chat không có bot trực nằm ở khoá "" của `bots`.

    Hidden conversations (2026-10-25) are left out of every count, the same as they are left out of the list, so
    "All bots (N)" matches what the list shows and drops by one when a chat is hidden. They are counted once, in
    `status.hidden`, for the "Hidden" filter option.
    """
    where_x, args_x = _exclude_accounts_sql(exclude_account_ids)
    and_x = "".join(" AND " + w for w in where_x)
    # Read from `inbox_counts` (aliased `c`: it carries the same key columns, so the account filter applies as is).
    # "Needs a reply" is every unanswered private chat, plus the groups among `hesitant`, looked up by their chat id.
    pairs = [(str(a), str(b)) for a, b in (hesitant or [])][:200]
    with _lock:
        rows = _conn().execute(
            "SELECT c.bot_id AS bot_id, SUM(c.n) AS tong, SUM(c.unread) AS unread,"
            " SUM(CASE WHEN c.chat_type='private' THEN c.unanswered ELSE 0 END) AS need_reply,"
            " SUM(c.human) AS human, SUM(CASE WHEN c.chat_type='group' THEN c.n ELSE 0 END) AS grp,"
            " SUM(c.contact) AS contact"
            " FROM inbox_counts c WHERE c.hidden=0" + and_x + " GROUP BY c.bot_id", args_x).fetchall()
        groups = _conn().execute(
            "SELECT c.bot_id AS bot_id, COUNT(*) AS n FROM conversations c INDEXED BY ix_conv_chat"
            f" WHERE c.external_chat_id IN ({','.join('?' * len(pairs))})"
            f" AND (c.bot_id, c.external_chat_id) IN (VALUES {','.join(['(?,?)'] * len(pairs))})"
            f" AND c.hidden=0 AND c.chat_type!='private' AND {_KHACH_CHUA_DAP}" + and_x + " GROUP BY c.bot_id",
            [b for _, b in pairs] + [x for pr in pairs for x in pr] + args_x).fetchall() if pairs else []
        n_hidden = _conn().execute("SELECT SUM(c.n) FROM inbox_counts c WHERE c.hidden=1" + and_x, args_x).fetchone()[0]
        nets = _conn().execute("SELECT c.network AS network, SUM(c.n) AS n FROM inbox_counts c"
                               " WHERE c.hidden=0 AND c.network!=''" + and_x + " GROUP BY c.network", args_x).fetchall()
    called = {str(r["bot_id"] or ""): int(r["n"] or 0) for r in groups}
    out = {"tong": 0, "bots": {}, "status": {"unread": 0, "need_reply": 0, "human": 0, "hidden": int(n_hidden or 0)},
           "type": {"group": 0, "private": 0}, "has_contact": 0,
           # #1633: chats per social network (the Filter menu's Network options); a chat without one is not counted.
           "networks": {str(r["network"]): int(r["n"] or 0) for r in nets}}
    for r in rows:
        tong = int(r["tong"] or 0)
        out["tong"] += tong
        bot = {"tong": tong, "unread": int(r["unread"] or 0),
               "need_reply": int(r["need_reply"] or 0) + called.get(str(r["bot_id"] or ""), 0),
               "human": int(r["human"] or 0)}
        out["bots"][str(r["bot_id"] or "")] = bot
        for k in ("unread", "need_reply", "human"):
            out["status"][k] += bot[k]
        out["type"]["group"] += int(r["grp"] or 0)
        out["type"]["private"] += tong - int(r["grp"] or 0)
        out["has_contact"] += int(r["contact"] or 0)
    return out


LAST_BY = ("customer", "ai", "human")


def _exclude_accounts_sql(exclude_account_ids) -> tuple:
    """WHERE part leaving out conversations of these account keys (#1243, the accounts of other brains)."""
    # #2452: for a brain other than the default this is every account of the inbox but its own, so the cap is set well
    # above any real number of channel accounts (a key past it would show in the wrong brain).
    keys = [str(a) for a in (exclude_account_ids or []) if str(a).strip()][:5000]
    if not keys:
        return [], []
    return ["c.channel_account_id NOT IN (" + ",".join("?" * len(keys)) + ")"], keys


def _base_where(account_ids=None, ids=None, tags_any=None, tags_none=None, since: float = 0, until: float = 0,
                last_by: str = "", pinned: bool = False, exclude_account_ids=None, network: str = "") -> tuple:
    """WHERE parts shared by `danh_sach` and `state_rows` for the Chatbot v5 filters: picked accounts, ids, tags
    any/none, the last message between `since` and `until` (timestamps, 0 = open), who sent the last message
    (customer | ai | human, anything else ignored), pinned chats only, and one `network` (#1633; a malformed one is
    ignored like any stale filter value)."""
    where, args = [], []
    net = clean_network(network)
    if net:
        where.append("c.network=?"); args.append(net)
    if since:
        where.append("c.last_message_at>=?"); args.append(float(since))
    if until:
        where.append("c.last_message_at<?"); args.append(float(until))
    if last_by in LAST_BY:
        where.append("c.last_sender_type=?"); args.append(last_by)
    if pinned:
        where.append("c.pinned=1")
    accs = [str(a) for a in (account_ids or []) if str(a).strip()][:200]
    if accs:
        where.append("c.channel_account_id IN (" + ",".join("?" * len(accs)) + ")"); args += accs
    where_x, args_x = _exclude_accounts_sql(exclude_account_ids)
    where += where_x
    args += args_x
    if ids is not None:
        keep = [int(i) for i in ids][:MAX_STATE_ROWS]
        if not keep:
            where.append("0")
        else:
            where.append("c.id IN (" + ",".join("?" * len(keep)) + ")"); args += keep
    tany = [int(t) for t in (tags_any or []) if str(t).isdigit()][:50]
    if tany:
        where.append("c.id IN (SELECT conversation_id FROM conversation_tags WHERE tag_id IN ("
                     + ",".join("?" * len(tany)) + "))"); args += tany
    tnone = [int(t) for t in (tags_none or []) if str(t).isdigit()][:50]
    if tnone:
        where.append("c.id NOT IN (SELECT conversation_id FROM conversation_tags WHERE tag_id IN ("
                     + ",".join("?" * len(tnone)) + "))"); args += tnone
    return where, args


MAX_STATE_ROWS = 5000     # most conversations the "who is handling it" filter looks at in one request
# `state_rows(maybe_you=...)`: the rows that can be under "Needs you", over the light columns. Keep in step with
# `inbox_state.state`: every way it answers "you" must be let through here (tests/python/test_inbox_filter_speed.py).
_MAYBE_YOU_SQL = "unread_count>0 OR metadata_json LIKE '%draft%'"
MAX_CALLED_CHATS = 500    # most called chat ids one such read takes; past it the caller reads every row


def state_rows(channel: str = "", bot_id: str = "", q: str = "", status: str = "", chat_type: str = "",
               hesitant=None, tag: int = 0, has_contact: bool = False, hidden: str = "", account_ids=None,
               tags_any=None, tags_none=None, sort: str = "", since: float = 0, until: float = 0, last_by: str = "",
               pinned: bool = False, exclude_account_ids=None, kind: str = "", has_phone: bool = False,
               network: str = "", maybe_you=None) -> List[dict]:
    """Every conversation matching the inbox filters (newest first, at most MAX_STATE_ROWS), with only the columns the
    "who is handling it" state needs: id, bot_id, chat_type, external_chat_id, channel_account_id, channel, mode,
    last_sender_type, unread_count, last_message, metadata, plus `contact` for the quick row's counts. Same filters as
    `danh_sach`, no paging.

    `maybe_you` (performance, 2026-12-14): a list of chat ids (possibly empty) keeps, out of those same rows, only the
    ones that CAN be under "Needs you", for a caller that counts nothing else. `inbox_state.state` answers "you" in
    three ways only: a customer waits (`khach_dang_cho`, which needs an unread chat), a draft waits in the metadata,
    or someone called the bot in a chat it is not allowed in (`maybe_you` lists the chats with such a call). A row
    outside all three is never "you", so it is dropped in SQL instead of read. None reads every row, as before."""
    rows = danh_sach(channel=channel, bot_id=bot_id, q=q, status=status, chat_type=chat_type, hesitant=hesitant,
                     tag=tag, has_contact=has_contact, hidden=hidden, account_ids=account_ids, tags_any=tags_any,
                     tags_none=tags_none, sort=sort, since=since, until=until, last_by=last_by, pinned=pinned,
                     limit=MAX_STATE_ROWS, _light=True, exclude_account_ids=exclude_account_ids, kind=kind,
                     has_phone=has_phone, network=network, _maybe_you=maybe_you)
    return rows


def inbox_bot_ids() -> List[str]:
    """Every bot on duty in at least one conversation (read off `inbox_counts`, a handful of rows)."""
    with _lock:
        return [str(r[0]) for r in _conn().execute("SELECT DISTINCT bot_id FROM inbox_counts WHERE bot_id!=''")]


def cuoc_chat_cua_tai_khoan(channel: str, account_id: str, q: str = "", limit: int = 80, *,
                           chat_type: str = "") -> List[dict]:
    """List known chats for a channel account, filtering by chat type before applying the limit."""
    return danh_sach(account_id=_tai_khoan_id(channel, account_id), q=q, limit=limit, chat_type=chat_type,
                     _max=MAX_PICKER)


def ten_theo_chat_id(account_keys: List[str], chat_ids: List[str]) -> Dict[str, dict]:
    """Display name of each given chat id, looked up directly, whatever the search box or the page size of
    `cuoc_chat_cua_tai_khoan`: `{chat_id: {ten, loai, luc, tk}}` (`tk` is the account key). A chat the inbox never
    saw is left out. The name follows `_conv_public`, so a group without a known name reads "Nhóm …<id tail>", never
    a member's name. Owner, 18/11/2026: the bot form's picker showed ticked groups as bare ids whenever they fell
    outside the search or the 80 latest chats."""
    keys = [str(k) for k in (account_keys or []) if str(k or "").strip()]
    ids = list(dict.fromkeys(str(c).strip() for c in (chat_ids or []) if str(c or "").strip()))[:500]
    if not keys or not ids:
        return {}
    out: Dict[str, dict] = {}
    with _lock:
        db = _conn()
        for i in range(0, len(ids), 200):
            part = ids[i:i + 200]
            rows = db.execute(
                "SELECT c.external_chat_id, c.chat_type, c.title, c.channel_account_id, c.last_message_at,"
                " c.updated_at, k.name AS customer_name FROM conversations c"
                " LEFT JOIN customers k ON k.id=c.customer_id"
                f" WHERE c.channel_account_id IN ({','.join('?' * len(keys))})"
                f" AND c.external_chat_id IN ({','.join('?' * len(part))})"
                " ORDER BY c.last_message_at DESC",
                (*keys, *part)).fetchall()
            for r in rows:
                d = _row(r)
                cid = str(d.get("external_chat_id") or "")
                if cid in out:
                    continue        # the same chat seen by two accounts: keep the newest
                d["metadata_json"] = "{}"
                pub = _conv_public(d)
                out[cid] = {"ten": str(pub.get("title") or cid), "loai": "group" if d.get("chat_type") == "group"
                            else "private", "luc": float(d.get("last_message_at") or d.get("updated_at") or 0),
                            "tk": str(d.get("channel_account_id") or "")}
    return out


def nameless_customers(channel: str, account_id: str, limit: int = 300, *, private_only: bool = False,
                       exclude: tuple = ()) -> List[str]:
    """User ids of this account's people the inbox shows as a bare id, latest first: customers stored without a name,
    and private chats with no title and no named customer (a chat the Page or OA opened before the customer wrote).
    Only all-digit ids (Messenger PSIDs, Zalo user ids), never a comment thread. The Zalo OA and Messenger bots name
    them at start (25/11/2026). `private_only` skips people without a nameless private chat. `exclude` skips
    ids whose lookup is scheduled to retry later."""
    tk = _tai_khoan_id(channel, account_id)
    n = max(1, int(limit))
    candidates = ("SELECT c.external_chat_id AS uid, c.updated_at AS ts FROM conversations c"
                  " LEFT JOIN customers k ON k.id=c.customer_id"
                  " WHERE c.channel_account_id=? AND c.chat_type='private' AND c.title=''"
                  " AND COALESCE(k.name,'')=''")
    accounts = (tk,)
    if not private_only:
        candidates += " UNION ALL SELECT external_user_id AS uid, updated_at AS ts FROM customers WHERE channel_account_id=? AND name=''"
        accounts += (tk,)
    excluded_ids = f" AND uid NOT IN ({','.join('?' for _ in exclude)})" if exclude else ""
    with _lock:
        rows = _conn().execute(
            f"SELECT uid FROM ({candidates}) WHERE uid != '' AND uid NOT GLOB '*[^0-9]*'"
            f"{excluded_ids} ORDER BY ts DESC LIMIT ?", (*accounts, *exclude, n * 2)).fetchall()
    return list(dict.fromkeys(str(r[0]) for r in rows))[:n]


def set_customer_name(channel: str, account_id: str, external_user_id: str, name: str) -> bool:
    """Give a person the inbox holds as a bare id a name: their customer row, and their private chat's title where it
    has none (found by its customer, or by the chat id, which is the person's id on Messenger and Zalo OA). A name
    already stored is never replaced (the owner may have renamed them). True when a row changed."""
    name = _s(name, 200).strip()
    uid = str(external_user_id or "")
    if not name or not uid:
        return False
    tk = _tai_khoan_id(channel, account_id)
    with _lock:
        db = _conn()
        a = db.execute("UPDATE customers SET name=?, channel_name=? WHERE channel_account_id=?"
                       " AND external_user_id=? AND name=''", (name, name, tk, uid)).rowcount
        b = db.execute("UPDATE conversations SET title=?, channel_title=? WHERE channel_account_id=?"
                       " AND chat_type='private' AND title='' AND (external_chat_id=? OR customer_id IN"
                       " (SELECT id FROM customers WHERE channel_account_id=? AND external_user_id=?))",
                       (name, name, tk, uid, tk, uid)).rowcount
        db.commit()
    return (a + b) > 0


def rename_conversation(conversation_id: int, name: str, *, channel_title: Optional[str] = None,
                        alias: Optional[str] = None) -> bool:
    """The owner renames a chat in Javis (owner, 2026-11-27: "có nút sửa tên ở trên chatbot của Javis").

    `title` becomes `name`; in a chat with one person (`is_profile_chat`) that person's customer name follows, so the
    inbox, the Info panel and the bot all use the new name. What the platform was told decides what else is stored:
      - `channel_title`: the platform now calls the chat this too (a group renamed on Zalo or Telegram), so the next
        message carrying that name is not taken for a rename made over there;
      - `alias`: the nickname set on the platform for this person (a Zalo friend alias), see `sync_aliases`.
    Neither given (a channel with no rename in its API): Javis keeps the name until the platform reports a NEW one.
    False when there is no such conversation or the name is empty."""
    new = _s(str(name or "").strip(), MAX_TEN).strip()
    if not new:
        return False
    with _lock:
        db = _conn()
        r = db.execute("SELECT customer_id, chat_type, channel_account_id, external_chat_id, metadata_json"
                       " FROM conversations WHERE id=?", (int(conversation_id),)).fetchone()
        if r is None:
            return False
        meta = _loads(r["metadata_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        if alias is not None:
            if str(alias).strip():
                meta["channel_alias"] = _s(str(alias).strip(), MAX_TEN)
            else:
                meta.pop("channel_alias", None)
        seen = None if channel_title is None else _s(str(channel_title).strip(), MAX_TEN)
        db.execute("UPDATE conversations SET title=?, channel_title=COALESCE(?, channel_title), metadata_json=?,"
                   " updated_at=? WHERE id=?", (new, seen, _json(meta), _now(), int(conversation_id)))
        if r["customer_id"] and is_profile_chat(dict(r)):
            db.execute("UPDATE customers SET name=?, updated_at=? WHERE id=?", (new, _now(), int(r["customer_id"])))
        db.commit()
    return True


def sync_group_titles(channel: str, account_id: str, titles: Dict[str, str]) -> List[int]:
    """Group names a channel reported in bulk (the Zalo thread list), for groups renamed on the platform while nobody
    wrote in them. Same rule as a message (`_NEW_NAME`): only a name that is neither shown nor the one last reported
    replaces the title. Returns the ids of the conversations renamed."""
    tk = _tai_khoan_id(channel, account_id)
    pairs = [(str(k), _s(str(v or "").strip(), MAX_TEN)) for k, v in (titles or {}).items()]
    pairs = [(k, v) for k, v in pairs if k and v and v != "?"]
    if not pairs:
        return []
    changed: List[int] = []
    with _lock:
        db = _conn()
        for i in range(0, len(pairs), 200):
            part = dict(pairs[i:i + 200])
            rows = db.execute(
                "SELECT id, external_chat_id, title, channel_title FROM conversations WHERE channel_account_id=?"
                f" AND chat_type='group' AND external_chat_id IN ({','.join('?' * len(part))})",
                (tk, *part.keys())).fetchall()
            for row in rows:
                name = part.get(str(row["external_chat_id"]))
                if name and name != row["title"] and name != row["channel_title"]:
                    db.execute("UPDATE conversations SET title=?, channel_title=?, updated_at=? WHERE id=?",
                               (name, name, _now(), int(row["id"])))
                    changed.append(int(row["id"]))
        if changed:
            db.commit()
    return changed


def sync_aliases(channel: str, account_id: str, aliases: Dict[str, str]) -> List[int]:
    """Nicknames the owner gave people ON THE PLATFORM (Zalo friend aliases), `{user id: alias}`, the WHOLE list.

    A person's messages keep carrying their own display name, so an alias never arrives with a message: it is read as
    a list, and each private chat remembers the alias it last applied (`metadata.channel_alias`). A changed alias renames
    the chat and its customer; a removed one gives back the name the person's messages carry (`channel_title`).
    An alias equal to what is remembered changes nothing, so a rename made in Javis meanwhile stays. Returns the ids of
    the conversations renamed."""
    tk = _tai_khoan_id(channel, account_id)
    al = {str(k): _s(str(v or "").strip(), MAX_TEN) for k, v in (aliases or {}).items() if str(k or "").strip()}
    changed: List[int] = []
    with _lock:
        db = _conn()
        rows = db.execute(
            "SELECT c.id, c.external_chat_id, c.title, c.channel_title, c.metadata_json, c.customer_id,"
            " k.external_user_id AS uid, k.channel_name AS k_channel FROM conversations c"
            " LEFT JOIN customers k ON k.id=c.customer_id"
            " WHERE c.channel_account_id=? AND c.chat_type='private'", (tk,)).fetchall()
        for row in rows:
            uid = str(row["uid"] or row["external_chat_id"] or "")
            meta = _loads(row["metadata_json"], {})
            if not isinstance(meta, dict):
                meta = {}
            old = str(meta.get("channel_alias") or "")
            new = al.get(uid, "")
            if new == old:
                continue
            if new:
                meta["channel_alias"] = new
            else:
                meta.pop("channel_alias", None)
            name = new or str(row["channel_title"] or row["k_channel"] or row["title"] or "")
            db.execute("UPDATE conversations SET title=?, metadata_json=?, updated_at=? WHERE id=?",
                       (name, _json(meta), _now(), int(row["id"])))
            if row["customer_id"] and name:
                db.execute("UPDATE customers SET name=? WHERE id=?", (name, int(row["customer_id"])))
            changed.append(int(row["id"]))
        if changed:
            db.commit()
    return changed


def group_speakers(account_key: str, chat_id: str, limit: int = 300) -> List[dict]:
    """Người ĐÃ NHẮN trong một cuộc chat: `[{uid, name, ts}]`, mới nhất trước, tên là tên ở tin gần nhất của người đó.

    Dùng để đổi "@minhquy" thành ID Zalo thật khi tag người trong nhóm (plugin `zalo-group`): kho này có sẵn, tức thì, không
    tốn một lượt gọi mạng. `account_key` là khoá tài khoản kho dùng (`"<kênh>:<id>"`, ví dụ `zalo_personal:zalo-1`). Người
    chưa từng nhắn thì không có ở đây (đã có danh sách thành viên từ Zalo lo phần đó); tin của CHÍNH chủ không mang id nên
    cũng không có."""
    n = max(1, min(int(limit or 300), 1000))
    with _lock:
        rows = _conn().execute(
            "SELECT m.sender_id AS uid, m.sender_name AS name, MAX(m.created_at) AS ts"
            " FROM messages m JOIN conversations c ON c.id=m.conversation_id"
            " WHERE c.channel_account_id=? AND c.external_chat_id=? AND m.sender_type='customer'"
            " AND m.sender_id != '' AND m.sender_name != ''"
            " GROUP BY m.sender_id ORDER BY ts DESC LIMIT ?",
            (str(account_key), str(chat_id), n)).fetchall()
    return [{"uid": str(r["uid"]), "name": str(r["name"]), "ts": float(r["ts"] or 0)} for r in rows]


def chi_tiet(conversation_id: int) -> Optional[dict]:
    with _lock:
        r = _conn().execute(
            "SELECT c.*, a.channel AS channel, a.display_name AS account_name,"
            " k.name AS customer_name, k.external_user_id AS customer_external_id,"
            " k.tags_json AS customer_tags_json, k.note AS customer_note"
            " FROM conversations c JOIN channel_accounts a ON a.id=c.channel_account_id"
            " LEFT JOIN customers k ON k.id=c.customer_id WHERE c.id=?",
            (int(conversation_id),)).fetchone()
    if not r:
        return None
    d = _conv_public(_row(r))
    d["customer_tags"] = _loads(d.pop("customer_tags_json", "[]"), [])
    d["tags"] = conversation_tags([d["id"]]).get(int(d["id"]), [])
    meta = d.get("metadata") if isinstance(d.get("metadata"), dict) else {}
    # The note is the customer's own (their profile) only in a chat with ONE customer. A group or a public comment
    # thread is linked to whoever wrote first there: showing that person's profile as the note of the whole chat is
    # wrong (owner, 2026-11-13), so those keep a note of their own on the conversation.
    d["profile_chat"] = is_profile_chat(d)
    d["note"] = (str(d.get("customer_note") or "") if d["profile_chat"] and d.get("customer_id")
                 else str(meta.get("note") or ""))
    # When the A.I. last rewrote the customer profile (the note), 0 when it never has: the Info panel says so.
    d["profile_at"] = float(_profile_mark(meta).get("at") or 0) if d["profile_chat"] else 0.0
    return d


# The place (ORDER_KEY) of the message a cursor names; a message gone meanwhile (group trim) falls back to its id, the place
# it had unless it was imported. Takes the id twice.
_CHO_CUA = f"COALESCE((SELECT {ORDER_KEY} FROM messages WHERE id=?), ?)"


def tin_nhan(conversation_id: int, limit: int = 100, before_id: int = 0, after_id: int = 0) -> List[dict]:
    """Tin của một hội thoại, CŨ TRƯỚC MỚI SAU trong cửa sổ trả về (cửa sổ lấy từ cuối lên).

    `before_id` > 0: lấy các tin CŨ HƠN id đó (cuộn ngược để xem thêm).
    `after_id` > 0 (0.65.11): lấy các tin MỚI HƠN id đó, cũ trước mới sau. Nhịp làm mới 5 giây của khung tin chỉ hỏi phần này, thay vì
    tải lại cả trăm tin mỗi lần.

    Thứ tự là ORDER_KEY, không phải id: tin nhập từ lịch sử vào cuộc chat đã có tin có id mới hơn nhưng đứng trên cùng. Hai con trỏ vẫn là
    id tin (khung tin chỉ biết id): `before_id` lấy các tin đứng TRƯỚC tin đó, `after_id` lấy các tin ghi SAU nó (id lớn hơn) mà cũng đứng
    sau nó, nên tin cũ vừa nhập không bị nối vào cuối khung đang mở.
    """
    n = max(1, min(int(limit or 100), MAX_TIN_MOT_LAN))
    args: list = [int(conversation_id)]
    sql = "SELECT * FROM messages WHERE conversation_id=?"
    moi = bool(after_id and int(after_id) > 0)
    if moi:
        sql += f" AND id>? AND {ORDER_KEY} > {_CHO_CUA}"; args += [int(after_id)] * 3
        sql += f" ORDER BY {ORDER_KEY} ASC LIMIT ?"; args.append(n)
    else:
        if before_id and int(before_id) > 0:
            sql += f" AND {ORDER_KEY} < {_CHO_CUA}"; args += [int(before_id)] * 2
        sql += f" ORDER BY {ORDER_KEY} DESC LIMIT ?"; args.append(n)
    with _lock:
        rows = _conn().execute(sql, args).fetchall()
    out = []
    now = time.time()
    for r in (rows if moi else reversed(rows)):
        d = _row(r)
        d["metadata"] = _loads(d.pop("metadata_json", "{}"), {})
        _delivery_view(d["metadata"], d.get("created_at"), now)
        out.append(d)
    return out


def co_tin_cu(conversation_id: int, tin_id: int) -> bool:
    """Còn tin nào đứng TRƯỚC `tin_id` trong hội thoại này không (để khung tin biết có nên hiện nút/tự tải tin cũ)."""
    with _lock:
        r = _conn().execute(f"SELECT 1 FROM messages WHERE conversation_id=? AND {ORDER_KEY} < {_CHO_CUA} LIMIT 1",
                            (int(conversation_id), int(tin_id), int(tin_id))).fetchone()
    return r is not None


def danh_dau_da_doc(conversation_id: int) -> bool:
    with _lock:
        db = _conn()
        cur = db.execute("UPDATE conversations SET unread_count=0, updated_at=? WHERE id=?",
                         (_now(), int(conversation_id)))
        db.commit()
    return cur.rowcount > 0


def mark_unread(conversation_id: int) -> bool:
    """Mark a conversation unread again (row menu, 2026-10-25): the red badge and the "Unread" filter come back.
    Keeps a real unread count; a read chat gets 1. Opening the chat marks it read as usual (`danh_dau_da_doc`).
    Does not touch `updated_at`: nothing new arrived."""
    with _lock:
        db = _conn()
        cur = db.execute("UPDATE conversations SET unread_count=MAX(unread_count, 1) WHERE id=?", (int(conversation_id),))
        db.commit()
    return cur.rowcount > 0


def set_hidden(conversation_id: int, hidden: bool) -> bool:
    """Hide a conversation from the inbox list, or bring it back (row menu, 2026-10-25). A new customer message
    unhides it on its own (`ghi_su_kien`). Does not touch `updated_at`."""
    with _lock:
        db = _conn()
        cur = db.execute("UPDATE conversations SET hidden=? WHERE id=?", (1 if hidden else 0, int(conversation_id)))
        db.commit()
    return cur.rowcount > 0


def delete_conversation(conversation_id: int, quiet_s: float = 0.0) -> bool:
    """Remove a conversation, its messages and its tags from the inbox for good (row menu "Delete", 0.447.0). The
    customer record stays: it may have other conversations, and a new message simply opens a new conversation.

    The chat is remembered in `deleted_chats` with the time of the delete, so a message from BEFORE it that the channel
    hands over again (see `ghi_su_kien`, step 0) does not bring the chat back. `quiet_s` pushes that time into the
    future: leaving a group makes its platform post "X left the group" a moment later, which must not reopen it."""
    cid = int(conversation_id)
    with _lock:
        db = _conn()
        db.execute("BEGIN IMMEDIATE")
        try:
            row = db.execute("SELECT channel_account_id, external_chat_id FROM conversations WHERE id=?", (cid,)).fetchone()
            if row:
                db.execute("INSERT OR REPLACE INTO deleted_chats(channel_account_id, external_chat_id, deleted_at)"
                           " VALUES(?,?,?)", (row["channel_account_id"], row["external_chat_id"],
                                              _now() + max(0.0, float(quiet_s or 0))))
            db.execute("DELETE FROM messages WHERE conversation_id=?", (cid,))
            db.execute("DELETE FROM conversation_tags WHERE conversation_id=?", (cid,))
            cur = db.execute("DELETE FROM conversations WHERE id=?", (cid,))
            db.commit()
        except Exception:
            db.rollback()
            raise
    _insights_cache.clear()      # the Stats tab must not keep counting a chat that is gone
    return cur.rowcount > 0


def dat_ghim(conversation_id: int, pinned: bool) -> bool:
    """Ghim hoặc bỏ ghim một cuộc chat (0.223.0). Không chạm `updated_at`: ghim không phải là có tin mới."""
    with _lock:
        db = _conn()
        cur = db.execute("UPDATE conversations SET pinned=? WHERE id=?", (1 if pinned else 0, int(conversation_id)))
        db.commit()
    return cur.rowcount > 0


# ============================================================
# Pinned messages (owner, 2026-11-24, Zalo screenshots: "ghim các tin lên trên đầu để dễ dàng tìm lại")
#
# The owner pins messages INSIDE a conversation; a bar above the messages shows the first one, "+N" opens the list, a
# tap goes to the message, "..." moves a pin to the top or unpins it. Kept in `metadata.pins` of the conversation, first
# = the one the bar shows, each with a snapshot of the message so a pin still reads right once the message is gone from
# the store. A pinned message is also kept out of the group trim (`_cat_nhom_mot_cuoc`). Javis only: nothing is pinned
# on the channel itself. Pinning is not a new message, so `updated_at` and the list order are left alone.
# ============================================================
MAX_PINS = 20
_PIN_TEXT = 500
_PIN_META = ("image_url", "attachment", "sent_file")


def _pin_list(meta) -> List[dict]:
    raw = meta.get("pins") if isinstance(meta, dict) else None
    out, seen = [], set()
    for p in raw if isinstance(raw, list) else []:
        try:
            mid = int((p or {}).get("id") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if mid > 0 and mid not in seen:
            seen.add(mid)
            out.append(p)
    return out


def _pinned_ids(db, conversation_id: int) -> List[int]:
    r = db.execute("SELECT metadata_json FROM conversations WHERE id=?", (int(conversation_id),)).fetchone()
    return [int(p["id"]) for p in _pin_list(_loads(r["metadata_json"], {}) if r else {})]


def _pin_snap(m: dict) -> dict:
    m = inbox_message(m)
    md = m.get("metadata") if isinstance(m.get("metadata"), dict) else {}
    return {"sender_type": str(m.get("sender_type") or ""), "sender_name": str(m.get("sender_name") or ""),
            "message_type": str(m.get("message_type") or "text"), "text": str(m.get("text") or "")[:_PIN_TEXT],
            "created_at": m.get("created_at"), "metadata": {k: md[k] for k in _PIN_META if k in md}}


def pins_of(conversation_id: int, meta: Optional[dict] = None) -> List[dict]:
    """The pinned messages of a conversation, first = the one shown in the bar. Each: `message_id`, `pinned_at`, the
    message's sender, type, text, time and media keys (read live, else the snapshot taken when it was pinned), and
    `gone` when the message is no longer in the store. `meta`: the conversation's metadata when the caller has it."""
    cid = int(conversation_id)
    with _lock:
        db = _conn()
        if meta is None:
            r = db.execute("SELECT metadata_json FROM conversations WHERE id=?", (cid,)).fetchone()
            meta = _loads(r["metadata_json"], {}) if r else {}
        pins = _pin_list(meta)
        ids = [int(p["id"]) for p in pins]
        rows = db.execute(f"SELECT * FROM messages WHERE conversation_id=? AND id IN ({','.join('?' * len(ids))})",
                          (cid, *ids)).fetchall() if ids else []
    live = {}
    for r in rows:
        d = _row(r)
        d["metadata"] = _loads(d.pop("metadata_json", "{}"), {})
        live[int(d["id"])] = _pin_snap(d)
    out = []
    for p in pins:
        mid = int(p["id"])
        snap = live.get(mid) or (p.get("snap") if isinstance(p.get("snap"), dict) else {})
        out.append(dict(snap, message_id=mid, pinned_at=float(p.get("at") or 0), gone=mid not in live,
                        metadata=dict(snap.get("metadata") or {})))
    return out


def set_message_pin(conversation_id: int, message_id: int, action: str) -> tuple:
    """Pin (`pin`: goes to the top), unpin (`unpin`) or move to the top (`top`) one message of a conversation.
    Returns (pins, error): pins is the new list (as `pins_of`); error is "" or one of "not_found" (no such conversation
    or message), "too_many" (MAX_PINS already pinned)."""
    cid, mid = int(conversation_id), int(message_id or 0)
    with _lock:
        db = _conn()
        r = db.execute("SELECT metadata_json FROM conversations WHERE id=?", (cid,)).fetchone()
        if r is None:
            return [], "not_found"
        meta = _loads(r["metadata_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        pins = _pin_list(meta)
        mine = [p for p in pins if int(p["id"]) == mid]
        rest = [p for p in pins if int(p["id"]) != mid]
        if action == "unpin":
            new = rest
        elif action == "top":
            if not mine:
                return [], "not_found"
            new = mine + rest
        else:
            m = db.execute("SELECT * FROM messages WHERE id=? AND conversation_id=?", (mid, cid)).fetchone()
            if m is None:
                return [], "not_found"
            if not mine and len(pins) >= MAX_PINS:
                return [], "too_many"
            d = _row(m)
            d["metadata"] = _loads(d.pop("metadata_json", "{}"), {})
            new = [{"id": mid, "at": _now(), "snap": _pin_snap(d)}] + rest
        if new:
            meta["pins"] = new
        else:
            meta.pop("pins", None)
        if new != pins:
            db.execute("UPDATE conversations SET metadata_json=? WHERE id=?", (_json(meta), cid))
            db.commit()
    return pins_of(cid, meta), ""


# ============================================================
# Inbox tags (owner, 2026-10-25: "thêm tag khách hàng", like Pancake's coloured chips)
#
# The owner keeps ONE list of tags (name + a colour from a small fixed palette) and puts them on CONVERSATIONS, so a
# customer's private chat and a group they write in are tagged separately. Kept apart from `customers.tags_json`, the
# free-text tags the CRM store pack (javis.crm) writes on a CUSTOMER: neither touches the other.
# ============================================================
TAG_COLORS = ("gray", "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink")
MAX_INBOX_TAGS = 200     # 60 until 2026-12-27: the labels of several Zalo accounts live in this list too
MAX_TAG_NAME = 40


# Called after the owner changed a tag or put one on or took one off a chat (never by the Zalo label sync itself).
TAG_LISTENERS: List[Any] = []


def _tags_edited() -> None:
    for fn in list(TAG_LISTENERS):
        try:
            fn()
        except Exception as e:      # noqa: BLE001 - the edit is saved; a listener must not turn it into an error
            print(f"[conversations] tag listener: {type(e).__name__}: {e}", file=sys.stderr)


def one_tag_accounts() -> List[str]:
    """Channel account ids whose chats carry one tag at most: personal Zalo accounts whose labels are synced with the
    tags (zalo_label_sync.py), because Zalo gives a chat one label."""
    with _lock:
        rows = _conn().execute("SELECT key FROM sync_state WHERE key LIKE 'zalo_labels:%'").fetchall()
    return ["zalo_personal:" + str(r[0]).split(":", 1)[1] for r in rows]


def _tag_name(name: Any) -> str:
    return " ".join(str(name or "").split())[:MAX_TAG_NAME]


def _tag_color(color: Any) -> str:
    c = str(color or "").strip().lower()
    return c if c in TAG_COLORS else TAG_COLORS[0]


def list_tags() -> List[dict]:
    """Every inbox tag in the owner's order, with how many conversations carry it: `[{id, name, color, count}]`, plus
    `zalo: True` on a tag that is a label in a Zalo app too (deleting it deletes that label)."""
    with _lock:
        rows = _conn().execute(
            "SELECT t.id, t.name, t.color, (SELECT COUNT(*) FROM conversation_tags ct WHERE ct.tag_id=t.id) AS count,"
            " EXISTS(SELECT 1 FROM zalo_label_links l WHERE l.tag_id=t.id) AS zalo"
            " FROM inbox_tags t ORDER BY t.position, t.id").fetchall()
    return [dict({"id": int(r["id"]), "name": r["name"], "color": _tag_color(r["color"]), "count": int(r["count"] or 0)},
                 **({"zalo": True} if r["zalo"] else {})) for r in rows]


def _tag_clash(db, name: str, skip_id: int = 0) -> bool:
    """Another tag already has this name, ignoring case (Python casefold, so "Đã gửi" equals "đã gửi")."""
    key = name.casefold()
    return any(str(r[1]).casefold() == key and int(r[0]) != skip_id
               for r in db.execute("SELECT id, name FROM inbox_tags").fetchall())


def create_tag(name: Any, color: Any = "") -> tuple:
    """Add a tag. Returns `(tag, "")` or `(None, code)` with code `empty`, `duplicate` or `limit`."""
    n = _tag_name(name)
    if not n:
        return None, "empty"
    with _lock:
        db = _conn()
        if _tag_clash(db, n):
            return None, "duplicate"
        if db.execute("SELECT COUNT(*) FROM inbox_tags").fetchone()[0] >= MAX_INBOX_TAGS:
            return None, "limit"
        pos = db.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM inbox_tags").fetchone()[0]
        cur = db.execute("INSERT INTO inbox_tags(name, color, position, created_at) VALUES(?,?,?,?)",
                         (n, _tag_color(color), int(pos), _now()))
        db.commit()
        tid = int(cur.lastrowid)
    return {"id": tid, "name": n, "color": _tag_color(color), "count": 0}, ""


def update_tag(tag_id: int, name: Any = None, color: Any = None) -> tuple:
    """Rename and/or recolour a tag. Returns `(True, "")` or `(False, code)`: `missing`, `empty`, `duplicate`."""
    with _lock:
        db = _conn()
        if not db.execute("SELECT 1 FROM inbox_tags WHERE id=?", (int(tag_id),)).fetchone():
            return False, "missing"
        if name is not None:
            n = _tag_name(name)
            if not n:
                return False, "empty"
            if _tag_clash(db, n, int(tag_id)):
                return False, "duplicate"
            db.execute("UPDATE inbox_tags SET name=? WHERE id=?", (n, int(tag_id)))
        if color is not None:
            db.execute("UPDATE inbox_tags SET color=? WHERE id=?", (_tag_color(color), int(tag_id)))
        db.commit()
    _tags_edited()
    return True, ""


def delete_tag(tag_id: int) -> bool:
    """Remove a tag and take it off every conversation."""
    with _lock:
        db = _conn()
        cur = db.execute("DELETE FROM inbox_tags WHERE id=?", (int(tag_id),))
        db.execute("DELETE FROM conversation_tags WHERE tag_id=?", (int(tag_id),))
        db.commit()
    _tags_edited()
    return cur.rowcount > 0


def set_conversation_tag(conversation_id: int, tag_id: int, on: bool = True) -> Optional[List[dict]]:
    """Put a tag on a conversation (`on`) or take it off. Returns the conversation's tags after the change, or None when
    the conversation or the tag does not exist. On an account of `one_tag_accounts` a new tag replaces the old one."""
    cid, tid = int(conversation_id), int(tag_id)
    with _lock:
        db = _conn()
        row = db.execute("SELECT channel_account_id FROM conversations WHERE id=?", (cid,)).fetchone()
        if not row or not db.execute("SELECT 1 FROM inbox_tags WHERE id=?", (tid,)).fetchone():
            return None
        if on and row[0] in one_tag_accounts():
            db.execute("DELETE FROM conversation_tags WHERE conversation_id=? AND tag_id!=?", (cid, tid))
        if on:
            db.execute("INSERT OR IGNORE INTO conversation_tags(conversation_id, tag_id, created_at) VALUES(?,?,?)",
                       (cid, tid, _now()))
        else:
            db.execute("DELETE FROM conversation_tags WHERE conversation_id=? AND tag_id=?", (cid, tid))
        db.commit()
    _tags_edited()
    return conversation_tags([cid]).get(cid, [])


def conversation_tags(conversation_ids) -> Dict[int, List[dict]]:
    """`{conversation_id: [{id, name, color}]}` for the given conversations, tags in the owner's order."""
    ids = [int(x) for x in (conversation_ids or [])][:MAX_DANH_SACH * 5]
    if not ids:
        return {}
    with _lock:
        rows = _conn().execute(
            "SELECT ct.conversation_id AS cid, t.id, t.name, t.color FROM conversation_tags ct"
            " JOIN inbox_tags t ON t.id=ct.tag_id WHERE ct.conversation_id IN (" + ",".join("?" * len(ids)) + ")"
            " ORDER BY t.position, t.id", ids).fetchall()
    out: Dict[int, List[dict]] = {}
    for r in rows:
        out.setdefault(int(r["cid"]), []).append({"id": int(r["id"]), "name": r["name"], "color": _tag_color(r["color"])})
    return out


def dat_che_do(conversation_id: int, mode: str) -> tuple[bool, str]:
    """ai | human | waiting | closed. Chuẩn bị cho bước tiếp quản (V1.1); V1 chỉ đọc."""
    m = str(mode or "").strip().lower()
    if m not in CHE_DO:
        import localefmt
        return False, localefmt.chu(f"chế độ '{m}' không hợp lệ (một trong {', '.join(CHE_DO)})",
                                    f"invalid mode '{m}' (one of {', '.join(CHE_DO)})")
    with _lock:
        db = _conn()
        cur = db.execute("UPDATE conversations SET mode=?, updated_at=? WHERE id=?",
                         (m, _now(), int(conversation_id)))
        db.commit()
    if cur.rowcount > 0 and m == "human":
        _bao_tiep_quan(conversation_id)
    if cur.rowcount > 0:
        return True, ""
    import localefmt
    return False, localefmt.chu("không có hội thoại nào id đó", "no conversation with that id")


def _bao_tiep_quan(conversation_id: int) -> None:
    """Chủ vừa Tiếp quản một cuộc chat của bot: báo bộ phán xử hội thoại nhóm (0.65.0). Những lần bot TỰ nói
    (không ai gọi) ngay trước đó bị coi là chen nhầm. Chỉ chạm kho khi nó đã tồn tại; lỗi gì cũng nuốt vì
    việc Tiếp quản của chủ không được hỏng theo một tính năng học."""
    try:
        c = chi_tiet(conversation_id) or {}
        bot_id, chat = str(c.get("bot_id") or ""), str(c.get("external_chat_id") or "")
        if not (bot_id and chat):
            return
        import chatbot_reply_policy as rp
        import chatbot_reply_policy_store as rps
        import chatbot_store
        cfg = chatbot_store.get_bot(bot_id)
        if cfg and rps.db_path().exists():
            rp.note_takeover(rps, rp.BotProfile.from_bot(cfg), chat)
    except Exception:      # noqa: BLE001
        pass


def che_do(channel: str, account_id: str, external_chat_id: str) -> str:
    """Chế độ hiện tại của một cuộc chat theo khoá kênh. Chưa có hội thoại thì là mặc định (ai).

    Adapter hỏi hàm này TRƯỚC khi gọi AI: `human` nghĩa là người thật đang tiếp quản, bot im.
    """
    try:
        with _lock:
            r = _conn().execute(
                "SELECT mode FROM conversations WHERE channel_account_id=? AND external_chat_id=?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        return str(r["mode"]) if r else CHE_DO_DEFAULT
    except Exception:
        return CHE_DO_DEFAULT


# ============================================================
# Drafts the bot wrote in "draft" mode (Chatbot v5)
# ============================================================
MAX_DRAFT = 4000


def _set_meta_key(conversation_id: int, key: str, value) -> bool:
    """Set (or remove, when `value` is None) one key of a conversation's metadata. False when there is no such
    conversation."""
    with _lock:
        db = _conn()
        r = db.execute("SELECT metadata_json FROM conversations WHERE id=?", (int(conversation_id),)).fetchone()
        if r is None:
            return False
        meta = _loads(r["metadata_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        if value is None:
            meta.pop(key, None)
        else:
            meta[key] = value
        db.execute("UPDATE conversations SET metadata_json=?, updated_at=? WHERE id=?",
                   (_json(meta), _now(), int(conversation_id)))
        db.commit()
    return True


def set_post_card(conversation_id: int, card: dict) -> bool:
    """Keep the post a comment thread sits under (`metadata.post`, 2026-11-24). An empty card leaves what is there."""
    if not isinstance(card, dict) or not card:
        return False
    return _set_meta_key(conversation_id, "post", card)


def set_ad_card(conversation_id: int, card: dict) -> bool:
    """Keep the ad a customer tapped to open the chat (`metadata.ad`, 2026-11-29). An empty card leaves what is there."""
    if not isinstance(card, dict) or not card:
        return False
    return _set_meta_key(conversation_id, "ad", card)


def ad_of_chat(channel: str, account_id: str, external_chat_id: str) -> dict:
    """The ad card kept on a conversation (`metadata.ad`, see `messenger_bot.ad_card_of`), {} when there is none or the
    store fails. Read on every bot turn, so it never raises."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT metadata_json FROM conversations WHERE channel_account_id=? AND external_chat_id=?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        card = _loads(r["metadata_json"], {}).get("ad") if r else None
        return card if isinstance(card, dict) else {}
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] ad card read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return {}


CHAT_PARTNER_KEY = "partner"


def set_chat_partner(conversation_id: int, slug: str, bot_id: str) -> bool:
    """Let one partner care for this chat instead of the bot's own (`metadata.partner`, 2026-12-04). The bot it was
    picked under is kept with it: when the chat later moves to another bot, the pick no longer applies. An empty slug
    hands the chat back to the bot's partner. False when there is no such conversation."""
    slug = str(slug or "").strip()
    if not slug:
        return _set_meta_key(conversation_id, CHAT_PARTNER_KEY, None)
    return _set_meta_key(conversation_id, CHAT_PARTNER_KEY,
                         {"slug": slug, "bot_id": str(bot_id or ""), "at": _now()})


def chat_partner(conv: Optional[dict]) -> dict:
    """The partner picked for conversation `conv` (a `chi_tiet` row): {"slug", "bot_id", "at"}, or {} when the chat
    follows its bot's own partner."""
    p = ((conv or {}).get("metadata") or {}).get(CHAT_PARTNER_KEY) if isinstance((conv or {}).get("metadata"), dict) else None
    return dict(p) if isinstance(p, dict) and str(p.get("slug") or "").strip() else {}


def chat_partner_of_chat(channel: str, account_id: str, external_chat_id: str) -> dict:
    """`chat_partner` by channel key, {} when there is none or the store fails. Read on every bot turn: never raises."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT metadata_json FROM conversations WHERE channel_account_id=? AND external_chat_id=?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        p = _loads(r["metadata_json"], {}).get(CHAT_PARTNER_KEY) if r else None
        return dict(p) if isinstance(p, dict) and str(p.get("slug") or "").strip() else {}
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] chat partner read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return {}


# When the A.I. speaks in ONE group (2026-12-08, inbox Info panel): "mention", "auto" or "always" for this group alone,
# instead of the bot's own `reply_when` that every other group follows. Kept like the partner pick: with the bot it was
# set under, so a group whose account later moves to another bot follows that bot's own setting.
CHAT_REPLY_WHEN_KEY = "reply_when"
CHAT_REPLY_WHEN_VALUES = ("mention", "auto", "always")


def set_chat_reply_when(conversation_id: int, value: str, bot_id: str) -> bool:
    """Keep this group's own "speak when" (`metadata.reply_when`). An empty or unknown value hands the group back to the
    bot's setting. False when there is no such conversation."""
    value = str(value or "").strip().lower()
    if value not in CHAT_REPLY_WHEN_VALUES:
        return _set_meta_key(conversation_id, CHAT_REPLY_WHEN_KEY, None)
    return _set_meta_key(conversation_id, CHAT_REPLY_WHEN_KEY,
                         {"value": value, "bot_id": str(bot_id or ""), "at": _now()})


def _clean_reply_when(p) -> dict:
    return dict(p) if isinstance(p, dict) and str(p.get("value") or "") in CHAT_REPLY_WHEN_VALUES else {}


def chat_reply_when(conv: Optional[dict]) -> dict:
    """This group's own "speak when" (a `chi_tiet` or list row): {"value", "bot_id", "at"}, or {} when it follows its
    bot."""
    meta = (conv or {}).get("metadata")
    return _clean_reply_when(meta.get(CHAT_REPLY_WHEN_KEY)) if isinstance(meta, dict) else {}


def chat_reply_when_of_chat(channel: str, account_id: str, external_chat_id: str) -> dict:
    """`chat_reply_when` by channel key, {} when there is none or the store fails. Read on group turns: never raises."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT metadata_json FROM conversations WHERE channel_account_id=? AND external_chat_id=?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        meta = _loads(r["metadata_json"], {}) if r else {}
        return _clean_reply_when(meta.get(CHAT_REPLY_WHEN_KEY)) if isinstance(meta, dict) else {}
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] chat reply_when read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return {}


def conversation_id_of(channel: str, account_id: str, external_chat_id: str) -> int:
    """Id of the conversation for a channel key, 0 when there is none yet."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT id FROM conversations WHERE channel_account_id=? AND external_chat_id=?",
                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        return int(r["id"]) if r else 0
    except Exception:      # noqa: BLE001
        return 0


def save_draft(conversation_id: int, text: str, for_message_id: int = 0, instruction: str = "") -> bool:
    """Keep the bot's unsent reply on the conversation. A newer draft replaces the older one: the owner only ever reviews
    the reply to the latest customer message."""
    t = str(text or "").strip()[:MAX_DRAFT]
    if not t:
        return False
    return _set_meta_key(conversation_id, "draft", {"text": t, "ts": _now(), "for_message_id": int(for_message_id or 0),
                                                    "instruction": str(instruction or "")[:500]})


def clear_draft(conversation_id: int) -> bool:
    return _set_meta_key(conversation_id, "draft", None)


def set_note(conversation_id: int, note: str) -> bool:
    """The owner's note on a chat (Chatbot v5 Info panel). In a private chat it belongs to the customer (it is their
    profile), else to the conversation itself: a group or a comment thread is many people, and its `customer_id` is
    only whoever wrote first there. False when there is no such conversation."""
    text = _s(str(note or "").strip(), MAX_GHI_CHU)
    with _lock:
        r = _conn().execute("SELECT customer_id, chat_type, channel_account_id, external_chat_id FROM conversations"
                            " WHERE id=?", (int(conversation_id),)).fetchone()
    if r is None:
        return False
    if r["customer_id"] and is_profile_chat(dict(r)):
        return dat_ghi_chu_khach(int(r["customer_id"]), text)
    return _set_meta_key(conversation_id, "note", text or None)


def draft_of(conv: dict) -> Optional[dict]:
    """The waiting draft of a conversation row (`metadata.draft`), or None."""
    d = ((conv or {}).get("metadata") or {}).get("draft")
    return d if isinstance(d, dict) and str(d.get("text") or "").strip() else None


def last_customer_message_id(conversation_id: int) -> int:
    """Id of the customer's last message in display order (an old one imported from the history has a newer id)."""
    with _lock:
        r = _conn().execute(f"SELECT id FROM messages WHERE conversation_id=? AND sender_type='customer'"
                            f" ORDER BY {ORDER_KEY} DESC LIMIT 1", (int(conversation_id),)).fetchone()
    return int(r[0] or 0) if r else 0


# ============================================================
# Thống kê và tài khoản kênh
# ============================================================
def _dau_ngay() -> float:
    """Epoch của 0 giờ hôm nay theo múi giờ CẤU HÌNH (không phải UTC)."""
    try:
        import localefmt
        now = localefmt.now()
    except Exception:
        now = datetime.now().astimezone()
    return (now - timedelta(hours=now.hour, minutes=now.minute,
                            seconds=now.second, microseconds=now.microsecond)).timestamp()


def thong_ke(bot_id: str = "", channel: str = "", account_id: str = "", exclude_account_ids=None) -> dict:
    """Vài con số cho thẻ bot và đầu trang Hộp thư: tổng, hôm nay, chưa đọc, cần người.

    `chua_doc` (the inbox tab badge) and `theo_kenh` (channel filter counts) leave hidden conversations out, like the
    list does; `tong` still counts every conversation the bot has had."""
    where, args = ["1=1"], []
    if bot_id:
        where.append("c.bot_id=?"); args.append(str(bot_id))
    if channel:
        where.append("a.channel=?"); args.append(str(channel))
    if account_id:
        where.append("c.channel_account_id=?"); args.append(str(account_id))
    where_x, args_x = _exclude_accounts_sql(exclude_account_ids)
    where += where_x
    args += args_x
    w = " AND ".join(where)
    dau = _dau_ngay()
    with _lock:
        db = _conn()
        # The totals come from `inbox_counts` (aliased `c`, same key columns); only today's chats and today's
        # messages are read from the tables, each through its time index, so nothing here follows the inbox's size.
        r = db.execute(
            "SELECT SUM(c.n) AS tong, SUM(CASE WHEN c.hidden=0 THEN c.unread ELSE 0 END) AS chua_doc,"
            " SUM(c.person) AS can_nguoi, SUM(c.messages) AS tin"
            f" FROM inbox_counts c JOIN channel_accounts a ON a.id=c.channel_account_id WHERE {w}", args).fetchone()
        # Both of today's numbers follow one day's volume, and the inbox asks for them on every tick: kept while the
        # store is unchanged (`_kept_read`; the start of the day is one of the arguments, so midnight asks again).
        hom_nay = _kept_read(
            db, "SELECT COUNT(*) FROM conversations c INDEXED BY ix_conv_last"
            f" CROSS JOIN channel_accounts a ON a.id=c.channel_account_id WHERE c.last_message_at>=? AND {w}",
            [dau] + args)[0][0]
        # Today's customer messages, counted per conversation first: the filters then look up each active chat once,
        # not once per message.
        tin_hom_nay = _kept_read(
            db, "SELECT COALESCE(SUM(x.n), 0) FROM (SELECT m.conversation_id AS cid, COUNT(*) AS n"
            " FROM messages m INDEXED BY ix_msg_time WHERE m.created_at>=? AND m.sender_type='customer'"
            " GROUP BY m.conversation_id) x"
            " CROSS JOIN conversations c ON c.id=x.cid"
            " CROSS JOIN channel_accounts a ON a.id=c.channel_account_id"
            f" WHERE {w}",
            [dau] + args)[0][0]
        theo_kenh = db.execute(
            "SELECT a.channel AS channel, SUM(c.n) AS n FROM inbox_counts c"
            f" JOIN channel_accounts a ON a.id=c.channel_account_id WHERE {w} AND c.hidden=0 GROUP BY a.channel",
            args).fetchall()
    return {
        "tong": int(r["tong"] or 0), "hom_nay": int(hom_nay or 0),
        "chua_doc": int(r["chua_doc"] or 0), "can_nguoi": int(r["can_nguoi"] or 0),
        "tin": int(r["tin"] or 0), "tin_khach_hom_nay": int(tin_hom_nay or 0),
        "theo_kenh": {str(x["channel"]): int(x["n"]) for x in theo_kenh},
    }


def tai_khoan() -> List[dict]:
    """Các tài khoản kênh đã từng có tin, kèm số hội thoại và số chưa đọc."""
    with _lock:
        # Counts from `inbox_counts`, the last message off index ix_conv_acc_last: one seek per account (it was a
        # GROUP BY over every conversation, asked each time the Chatbot page opens; performance, 2026-12-14).
        rows = _conn().execute(
            "SELECT a.*,"
            " COALESCE((SELECT SUM(k.n) FROM inbox_counts k WHERE k.channel_account_id=a.id),0) AS so_hoi_thoai,"
            " COALESCE((SELECT SUM(k.unread) FROM inbox_counts k WHERE k.channel_account_id=a.id),0) AS chua_doc,"
            " (SELECT MAX(c.last_message_at) FROM conversations c INDEXED BY ix_conv_acc_last"
            "   WHERE c.channel_account_id=a.id AND c.last_message_at IS NOT NULL) AS lan_cuoi"
            " FROM channel_accounts a ORDER BY lan_cuoi DESC").fetchall()
    out = []
    for r in rows:
        d = _row(r)
        d["channel_label"] = channel_label(d.get("channel"))
        out.append(d)
    return out


# ============================================================
# Trạng thái đồng bộ của adapter (cursor Zalo...)
# ============================================================
def doc_trang_thai(key: str, mac_dinh: str = "") -> str:
    try:
        with _lock:
            r = _conn().execute("SELECT value FROM sync_state WHERE key=?", (str(key),)).fetchone()
        return str(r["value"]) if r else mac_dinh
    except Exception:
        return mac_dinh


def ghi_trang_thai(key: str, value: str) -> None:
    try:
        with _lock:
            db = _conn()
            db.execute("INSERT INTO sync_state(key, value, updated_at) VALUES(?,?,?)"
                       " ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
                       " updated_at=excluded.updated_at",
                       (str(key), str(value if value is not None else ""), _now()))
            db.commit()
    except Exception as e:
        print(f"[conversations] ghi trạng thái lỗi: {e}", file=sys.stderr)


# ---- "No bot needed" (Chatbot v5 Channels tab): the owner says a nick or Page is fine without an A.I., so its chats are
# "logged only" and it stops counting as something to do. Kept per account key ("<channel>:<raw id>") in sync_state,
# which holds every kind of account (a personal Zalo nick has no record in channel_accounts.json).
_NO_BOT = "no_bot:"


def set_no_bot(account_key: str, on: bool) -> None:
    ghi_trang_thai(_NO_BOT + str(account_key), "1" if on else "")
    touch(LIVE_ALL)       # kept outside the chat tables, so the triggers do not see it: the open inbox reloads


def set_account_bot(account_key: str, bot_id: str) -> int:
    """The bot on duty for a channel account changed (Channels tab): its chats follow, so the inbox, the "who is
    handling it" state and the per-chat A.I. switch all see the new bot (or none). Returns how many chats moved."""
    with _lock:
        db = _conn()
        cur = db.execute("UPDATE conversations SET bot_id=? WHERE channel_account_id=?", (str(bot_id or ""), str(account_key)))
        db.commit()
    return cur.rowcount


def bot_of_account(account_id: str) -> str:
    """The bot on duty for a raw channel account id ("" when none). One bot per account (`chatbot_store.owner_of`)."""
    if not account_id:
        return ""
    try:
        import chatbot_store
        bots = chatbot_store.bots_using_account(str(account_id))
    except Exception:      # noqa: BLE001
        return ""
    return str(bots[0].get("id") or "") if bots else ""


def fill_missing_bots() -> int:
    """Chats logged before the fix above have no bot although their nick or Page has one: give them that bot.
    Returns how many chats changed. Cheap and idempotent (only rows with an empty bot_id)."""
    try:
        import chatbot_store
        pairs = [(aid, b["id"]) for b in chatbot_store.list_bots() for aid in chatbot_store.account_ids_of(b)]
    except Exception:      # noqa: BLE001
        return 0
    n = 0
    with _lock:
        db = _conn()
        for aid, bid in pairs:
            cur = db.execute("UPDATE conversations SET bot_id=? WHERE bot_id=''"
                             " AND substr(channel_account_id, instr(channel_account_id, ':') + 1)=?", (str(bid), str(aid)))
            n += int(cur.rowcount or 0)
        db.commit()
    return n


def no_bot_accounts() -> set:
    try:
        with _lock:
            rows = _conn().execute("SELECT key FROM sync_state WHERE key LIKE ? AND value='1'", (_NO_BOT + "%",)).fetchall()
        return {str(r["key"])[len(_NO_BOT):] for r in rows}
    except Exception:
        return set()


# Hours a customer counts as writing "while you rest" for the Stats tab (owner, 2026-10-29): 21:00 to 07:00 local time.
NGHI_TU, NGHI_DEN = 21, 7


def _trung_vi(xs: list) -> Optional[float]:
    if not xs:
        return None
    v = sorted(xs)
    m = len(v) // 2
    return round(v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2, 1)


# Issue #1775 (82 "manual replies" on a Zalo account nobody types on): a `human` row Javis itself sent is machine work.
# Such a row carries `metadata.tu_javis` with a `via` naming the machine path: "tool" when an engine sent it with
# `inbox_reply` (routes.conversations.owner_reply) or with a Zalo tool (zalo_sent_ledger.MARK). `tu_javis` WITHOUT a
# `via` is the owner pressing Send in the inbox (perhaps on a bot draft): a person, so it stays a manual reply. A new
# machine path that writes `human` rows adds its `via` here.
JAVIS_SENT_VIA = ("tool",)


def sent_via(row: dict) -> str:
    """Read the origin from an inbox event or a raw history row. A bare tu_javis also marks manual sends."""
    md = row.get("metadata")
    if md is None:
        md = _loads(row.get("metadata_json"), {})
    if not isinstance(md, dict) or md.get("tu_javis") != 1:
        return ""
    return str(md.get("via") or "")


def is_tool_message(row: dict) -> bool:
    return row.get("sender_type") == "human" and sent_via(row) in JAVIS_SENT_VIA


def sent_by_account(row: dict) -> str:
    """The account (not the owner) that sent this message, from its inbox page or its chat turn's `inbox_reply`
    (`metadata.by_user`, C6), "" otherwise."""
    md = row.get("metadata")
    if md is None:
        md = _loads(row.get("metadata_json"), {})
    return str(md.get("by_user") or "") if isinstance(md, dict) else ""


def inbox_message(row: dict) -> dict:
    """Keep tool sends distinct from the chat bot's own turns in storage, but attribute them to AI in the inbox. A tool
    send in the chat turn of an account that is not the owner keeps that person's stored name (C6): a staff member
    asked for it, and the inbox says who."""
    if is_tool_message(row) and not sent_by_account(row):
        return dict(row, sender_type="ai", sender_name="Javis")
    return row


# The sender as the Stats tab counts it: "javis" for such a row, else the stored sender. The LIKE test keeps the JSON
# functions off every other row (the Stats query can see hundreds of thousands), and `json_valid` keeps an odd stored
# value from failing the whole query.
_STATS_SENDER = (
    "CASE WHEN m.sender_type='human' AND m.metadata_json LIKE '%\"via\"%' THEN"
    " (CASE WHEN json_valid(m.metadata_json) AND json_extract(m.metadata_json, '$.tu_javis')=1"
    " AND json_extract(m.metadata_json, '$.via') IN (" + ",".join("'%s'" % v for v in JAVIS_SENT_VIA) + ")"
    " THEN 'javis' ELSE 'human' END)"
    " ELSE m.sender_type END")


def insights(since: float, until: float, account: str = "", exclude_account_ids=None) -> dict:
    """Numbers for the Stats tab (Chatbot v5) between two timestamps: messages the A.I. sent, messages the owner sent,
    customer messages, the average wait of a customer for the first answer (A.I. or owner), and the same counts per
    channel and per bot. A waiting run starts at the first customer message after an answer; reactions do not count.

    0.399.0 (owner, 2026-10-29: show what the chatbot gives the owner) adds:
      - the typical (median) wait when the A.I. answered first and when the owner did, so the two can be compared;
      - `ai_rest`: A.I. answers sent while the owner rests (21:00 to 07:00 in the brain's time zone);
      - `chats` / `new_chats`: chats where a customer wrote, and private chats whose very first message is in the period;
      - `hours`: customer messages per hour of the day (24 numbers, the brain's time zone).

    0.401.0 (owner, 2026-10-29: "ở nick Javis Vũ anh không trả lời tý nào mà nó tính 45% câu do A.I. lo"): the totals mixed
    every account, so one account's hand replies lowered another one's A.I. share. `account` (the inbox account key,
    `"<channel>:<id>"`) keeps one account only, and `by_account` gives each account its own A.I., hand and customer counts.

    Issue #1775: a message Javis itself sent (a tool, a schedule, an admin chat turn) counts as A.I., not as a hand reply
    (`_STATS_SENDER`); it is not counted for the chat's bot in `by_bot`.

    #2452: `exclude_account_ids` leaves out the chats of these account keys (the accounts of other brains)."""
    import localefmt
    tz = localefmt.tz()
    where_x, args_x = _exclude_accounts_sql(exclude_account_ids)
    and_x = "".join(" AND " + w for w in where_x)
    with _lock:
        db = _conn()
        cur_rows = db.cursor()
        cur_rows.row_factory = None         # plain tuples: this loop can see hundreds of thousands of rows
        rows = cur_rows.execute(
            "SELECT m.conversation_id, " + _STATS_SENDER + ", m.created_at, a.channel, c.bot_id, a.id"
            " FROM messages m JOIN conversations c ON c.id=m.conversation_id"
            " JOIN channel_accounts a ON a.id=c.channel_account_id"
            " WHERE m.created_at>=? AND m.created_at<? AND m.sender_type IN ('customer','ai','human')"
            " AND m.message_type!='reaction'" + (" AND c.channel_account_id=?" if account else "") + and_x +
            " ORDER BY m.conversation_id, m.created_at, m.id",
            (float(since), float(until)) + ((str(account),) if account else ()) + tuple(args_x)).fetchall()
        # A new chat: a private chat whose very first message falls in the period, that is, it has a message in the period
        # and none before it. Asked per chat through ix_msg_conv_time instead of grouping every message ever stored.
        moi = db.execute(
            "SELECT COUNT(*) FROM conversations c WHERE c.chat_type='private'" +
            (" AND c.channel_account_id=?" if account else "") + and_x +
            " AND EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND m.created_at>=? AND m.created_at<?)"
            " AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND m.created_at<?)",
            ((str(account),) if account else ()) + tuple(args_x) + (float(since), float(until), float(since))).fetchone()[0]
    out = {"ai": 0, "human": 0, "customer": 0, "wait_avg": None, "waits": 0, "by_channel": {}, "by_bot": {}, "by_account": {},
           "wait_ai": None, "wait_human": None, "waits_ai": 0, "waits_human": 0, "ai_rest": 0,
           "chats": 0, "new_chats": int(moi or 0), "hours": [0] * 24}
    by_channel, by_account, by_bot, hours = out["by_channel"], out["by_account"], out["by_bot"], out["hours"]
    totals = {"customer": 0, "ai": 0, "human": 0}
    # Hour of the day per 15-minute slot: every time zone offset is a whole number of quarter hours, so one slot never
    # spans two local hours, and the time zone is asked once per slot instead of once per message.
    slot_hour: dict = {}
    waits, w_ai, w_human, start, cur, khach = [], [], [], None, None, set()
    ai_rest = 0
    for cid, who, ts, channel, bot_id, acc_id in rows:
        ts = float(ts or 0)
        sent_by_javis = who == "javis"
        if sent_by_javis:
            who = "ai"          # machine work (see _STATS_SENDER), though not the answer of the chat's bot
        if cid != cur:
            cur, start = cid, None
        ch = by_channel.get(channel or "")
        if ch is None:
            ch = by_channel[channel or ""] = {"customer": 0, "ai": 0, "human": 0}
        ch[who] += 1
        acc = by_account.get(acc_id or "")
        if acc is None:
            acc = by_account[acc_id or ""] = {"customer": 0, "ai": 0, "human": 0}
        acc[who] += 1
        totals[who] += 1
        slot = int(ts // 900)
        gio = slot_hour.get(slot)
        if gio is None:
            gio = slot_hour[slot] = datetime.fromtimestamp(slot * 900, tz).hour
        if who == "customer":
            khach.add(cid)
            hours[gio] += 1
            if start is None:
                start = ts
        else:
            if who == "ai":
                if bot_id and not sent_by_javis:
                    by_bot[bot_id] = by_bot.get(bot_id, 0) + 1
                if gio >= NGHI_TU or gio < NGHI_DEN:
                    ai_rest += 1
            if start is not None:
                w = max(0.0, ts - start)
                waits.append(w)
                (w_ai if who == "ai" else w_human).append(w)
                start = None
    out.update(totals)
    out["ai_rest"] = ai_rest
    out["chats"] = len(khach)
    if waits:
        out["wait_avg"] = round(sum(waits) / len(waits), 1)
        out["waits"] = len(waits)
    out["wait_ai"], out["waits_ai"] = _trung_vi(w_ai), len(w_ai)
    out["wait_human"], out["waits_human"] = _trung_vi(w_human), len(w_human)
    return out


# Stats tab cache (owner, 2026-11-07: the tab loaded slowly). A period that has ended does not change any more (a deleted
# chat clears this), so it is kept INSIGHTS_KEEP_CLOSED seconds; the running period, whose end is "now", is kept
# INSIGHTS_KEEP_OPEN seconds, enough to switch tabs and come back without counting a month of messages again.
INSIGHTS_KEEP_CLOSED = 600
INSIGHTS_KEEP_OPEN = 20
INSIGHTS_CACHE_MAX = 32
_insights_cache: Dict[tuple, tuple] = {}


def insights_cached(since: float, until: float, account: str = "", now: Optional[float] = None,
                    exclude_account_ids=None) -> dict:
    """`insights` through a short-lived cache. A period ending at `now` (or later) is the running one: its key leaves
    the end out, since the end moves on every call. Each set of left-out accounts (one per brain) has its own entry."""
    now = time.time() if now is None else float(now)
    closed = float(until) < now - 1
    gone = tuple(sorted({str(a) for a in (exclude_account_ids or [])}))
    key = (str(_db_path or DB_PATH), round(float(since), 3), round(float(until), 3) if closed else "open", str(account or ""),
           gone)
    hit = _insights_cache.get(key)
    if hit and hit[0] > now:
        return copy.deepcopy(hit[1])
    out = insights(since, until, account, exclude_account_ids=list(gone))
    if len(_insights_cache) >= INSIGHTS_CACHE_MAX:
        for k in [k for k, v in list(_insights_cache.items()) if v[0] <= now] or list(_insights_cache)[:1]:
            _insights_cache.pop(k, None)
    _insights_cache[key] = (now + (INSIGHTS_KEEP_CLOSED if closed else INSIGHTS_KEEP_OPEN), out)
    return copy.deepcopy(out)


def stats_accounts(exclude_account_ids=None) -> List[dict]:
    """Every channel account the inbox knows, for the Stats tab's account picker: `[{id, channel, name}]` by name.
    `exclude_account_ids`: account keys left out (another brain's, #2452)."""
    gone = {str(a) for a in (exclude_account_ids or [])}
    with _lock:
        rows = _conn().execute("SELECT id, channel, display_name FROM channel_accounts ORDER BY display_name, id").fetchall()
    return [{"id": r["id"], "channel": r["channel"], "name": r["display_name"] or r["id"]} for r in rows
            if str(r["id"]) not in gone]


def account_ids_with_chats() -> List[str]:
    """The channel account ids that hold at least one conversation (index ix_conv_acc_last), for the customer inbox of
    an account (account_inbox.py): a channel account with no chat has nothing to show, so nobody is asked about it."""
    with _lock:
        rows = _conn().execute("SELECT DISTINCT channel_account_id FROM conversations").fetchall()
    return sorted(str(r[0]) for r in rows if r[0])


def account_bots() -> Dict[str, str]:
    """Every account key the inbox has chats of -> the last bot that wrote in it ("" = none). `channel_accounts`
    uses it to place the chats of an account no store holds any more in the brain of the bot that answered them (#2452)."""
    with _lock:
        rows = _conn().execute("SELECT id, bot_id FROM channel_accounts").fetchall()
    return {str(r["id"]): str(r["bot_id"] or "") for r in rows}


def xoa_trang_thai(tien_to: str) -> None:
    try:
        with _lock:
            db = _conn()
            db.execute("DELETE FROM sync_state WHERE key LIKE ?", (str(tien_to) + "%",))
            db.commit()
    except Exception as e:
        print(f"[conversations] xoá trạng thái lỗi: {e}", file=sys.stderr)


# ============================================================
# Tiện ích cho adapter bot chuyên trách
# ============================================================
# Câu gateway Telegram/Zalo Bot ghép vào đầu tin khi khách gửi file/ảnh/tin thoại. Đọc nó ra
# để gắn đúng loại tin; nội dung vẫn giữ nguyên vì phần chữ sau đó là caption hoặc lời nói.
_DAU_MEDIA = (
    ("ảnh", "image"), ("hình", "image"), ("tin thoại", "audio"), ("voice", "audio"),
    ("audio", "audio"), ("video", "video"), ("sticker", "sticker"),
    # Zalo Bot's note for a photo it could not download is in English and names the "file server" in its reason
    # ("[The user sent a photo on Zalo, but..."): "photo" goes before "file", after the other media words.
    ("photo", "image"), ("file", "file"),
    ("tài liệu", "file"), ("document", "file"),
)


_NEN_ANH = re.compile(r"^(?:https?://\S+|\[(?:chat\.)?(?:photo|image)[^\]]*\]|\[[^\]]*khách gửi [a-z]+\])$", re.IGNORECASE)


def chu_thich_anh(text: str) -> str:
    """Chú thích thật của một tin ảnh, hoặc "" nếu tin ảnh trơn.

    MCP của javis-zalo chuẩn hoá tin không phải chữ bằng `extractMessageText` (src/utils/extract-message-text.js; bản 1.6.2 cũ là
    `content.title || content.href || "[<msgType>]"`). Với ảnh hai bản ra cùng kết quả vì ảnh có `description` rỗng: ảnh CÓ chú thích
    thì `text` là chú thích; ảnh trơn thì `text` là đường dẫn ảnh, hoặc "[chat.photo]". Javis
    cũng tự thay chữ trống bằng "[Zalo cá nhân: khách gửi image]". Cả ba loại "nền" đó không phải lời của người gửi nên trả rỗng."""
    t = " ".join(str(text or "").split())
    return "" if (not t or _NEN_ANH.match(t)) else t


def loai_tin_tu_chu(text: str) -> str:
    """Đoán loại tin từ dòng đầu do gateway ghép ("[Người dùng gửi ảnh qua Telegram...]")."""
    t = str(text or "").lstrip()
    if not t.startswith("["):
        return "text"
    dau = t[:160].lower()
    if "gửi" not in dau and "sent" not in dau:
        return "text"
    for tu, loai in _DAU_MEDIA:
        if tu in dau:
            return loai
    return "other"


# ============================================================
# CRM: khách hàng xuyên kênh (0.60.1)
#
# Tầng đọc/ghi mà gói "Quản lý khách hàng" ở Kho cài đặt (javis.crm) cắm vào. Gói
# gọi ĐÚNG các hàm này chứ không tự viết SQL: schema là của kho, kho đổi thì hàm đổi theo, còn
# SQL chép trong gói sẽ gãy im lặng ở bản sau. Hai hàm ghi (tag, ghi chú) chỉ chạm bảng
# customers; không hàm nào gửi tin hay gọi ra ngoài.
# ============================================================
MAX_TAG = 30
MAX_TAG_CHU = 40
MAX_GHI_CHU = 4_000

# Đếm tin KHÁCH của một khách: tin có sender_id trùng id khách trên cùng tài khoản kênh, hoặc
# tin riêng không ghi sender_id nhưng hội thoại đã gán khách đó (Telegram chat riêng).
_SQL_SO_TIN_KHACH = (
    "(SELECT COUNT(*) FROM messages m JOIN conversations c2 ON c2.id=m.conversation_id"
    " WHERE m.sender_type='customer' AND c2.channel_account_id=k.channel_account_id"
    " AND (m.sender_id=k.external_user_id OR (m.sender_id='' AND c2.customer_id=k.id)))"
)
_SQL_KHACH = (
    "SELECT k.*, a.channel AS channel, a.display_name AS account_name,"
    " a.external_account_id AS account_external_id, " + _SQL_SO_TIN_KHACH + " AS so_tin"
    " FROM customers k JOIN channel_accounts a ON a.id=k.channel_account_id"
)


def _khach_public(r: dict) -> dict:
    d = dict(r)
    d["tags"] = _loads(d.pop("tags_json", "[]"), [])
    d["metadata"] = _loads(d.pop("metadata_json", "{}"), {})
    d["channel_label"] = channel_label(d.get("channel"))
    d["first_seen_at"] = d.get("created_at")
    d["last_seen_at"] = d.get("updated_at")
    return d


def danh_sach_khach(channel: str = "", tag: str = "", q: str = "", days: int = 0,
                    limit: int = 100, offset: int = 0) -> List[dict]:
    """Khách đã nhắn, MỚI HOẠT ĐỘNG TRƯỚC. Lọc theo kênh, tag (khớp nguyên từ), chữ (tên, id
    trên kênh, ghi chú) và số ngày gần đây."""
    n = max(1, min(int(limit or 100), 1000))
    o = max(0, int(offset or 0))
    where, args = [], []
    if channel:
        where.append("a.channel=?"); args.append(str(channel))
    if tag:
        # tags_json là mảng JSON: so cả dấu ngoặc kép để "vip" không khớp "vip2".
        where.append("k.tags_json LIKE ?"); args.append('%"' + str(tag).replace('"', "") + '"%')
    if q:
        like = f"%{str(q).strip()}%"
        dk = ["k.name LIKE ?", "k.external_user_id LIKE ?", "k.note LIKE ?"]
        args += [like, like, like]
        for v in bien_the_sdt(q):
            dk.append("k.phone LIKE ?"); args.append(f"%{v}%")
        where.append("(" + " OR ".join(dk) + ")")
    if days and int(days) > 0:
        where.append("k.updated_at>=?"); args.append(_now() - int(days) * 86400)
    sql = _SQL_KHACH + (" WHERE " + " AND ".join(where) if where else "") \
        + " ORDER BY k.updated_at DESC, k.id DESC LIMIT ? OFFSET ?"
    with _lock:
        rows = _conn().execute(sql, args + [n, o]).fetchall()
    return [_khach_public(_row(r)) for r in rows]


def khach(customer_id: int) -> Optional[dict]:
    with _lock:
        r = _conn().execute(_SQL_KHACH + " WHERE k.id=?", (int(customer_id),)).fetchone()
    return _khach_public(_row(r)) if r else None


def hoi_thoai_cua_khach(customer_id: int) -> List[dict]:
    """Mọi hội thoại có mặt khách này: chat riêng của họ và các nhóm họ đã nhắn."""
    cid = int(customer_id)
    with _lock:
        rows = _conn().execute(
            "SELECT c.*, a.channel AS channel, a.display_name AS account_name,"
            " k.name AS customer_name, k.external_user_id AS customer_external_id"
            " FROM conversations c JOIN channel_accounts a ON a.id=c.channel_account_id"
            " LEFT JOIN customers k ON k.id=c.customer_id"
            " WHERE c.customer_id=? OR c.id IN ("
            "   SELECT m.conversation_id FROM messages m JOIN conversations c2 ON c2.id=m.conversation_id"
            "   JOIN customers k2 ON k2.id=? WHERE m.sender_type='customer'"
            "   AND c2.channel_account_id=k2.channel_account_id AND m.sender_id=k2.external_user_id)"
            " ORDER BY COALESCE(c.last_message_at, c.updated_at) DESC", (cid, cid)).fetchall()
    return [_conv_public(_row(r)) for r in rows]


def chuan_hoa_tag(tags) -> List[str]:
    """Bỏ trùng, cắt khoảng trắng, giới hạn số lượng và độ dài. Giữ nguyên hoa thường."""
    out: List[str] = []
    for t in (tags or []):
        t = " ".join(str(t or "").split())[:MAX_TAG_CHU]
        if t and t not in out:
            out.append(t)
    return out[:MAX_TAG]


def dat_tag_khach(customer_id: int, tags) -> Optional[List[str]]:
    """Thay cả danh sách tag của khách. Trả danh sách đã chuẩn hoá, None nếu không có khách."""
    sach = chuan_hoa_tag(tags)
    with _lock:
        db = _conn()
        cur = db.execute("UPDATE customers SET tags_json=?, updated_at=updated_at WHERE id=?",
                         (_json(sach), int(customer_id)))
        db.commit()
    return sach if cur.rowcount > 0 else None


# ============================================================
# Số điện thoại của khách (0.216.0)
# ============================================================
_SDT_TACH = re.compile(r"[\s.\-()]")


def chuan_hoa_sdt(s: Any) -> str:
    """Một số di động Việt Nam ĐẦY ĐỦ về dạng `0xxxxxxxxx`, hoặc "" nếu không phải.

    Nhận "0912345678", "84912345678", "+84 912 345 678", "0912.345.678". Chỉ nhận số có đầu 0 hoặc 84: gõ dở
    "849123456" không được coi là số 084..., kẻo ô tìm kiếm đi hỏi Zalo một số người dùng chưa gõ xong."""
    t = _SDT_TACH.sub("", str(s or "").strip())
    if not re.fullmatch(r"\+?\d+", t or "x"):
        return ""
    d = t.lstrip("+")
    if d.startswith("84") and len(d) == 11 and d[2] in "35789":
        return "0" + d[2:]
    if d.startswith("0") and len(d) == 10 and d[1] in "35789":
        return d
    return ""


def sdt_84(phone: str) -> str:
    """`0912345678` -> `84912345678`, dạng Zalo và WhatsApp dùng."""
    p = chuan_hoa_sdt(phone)
    return "84" + p[1:] if p else ""


def bien_the_sdt(q: Any) -> List[str]:
    """Các cách viết của một (phần) số điện thoại để tìm bằng LIKE: chính dãy số, và dạng 0 <-> 84 tương ứng.

    Chỉ khi `q` toàn số (cho phép dấu cách, chấm, gạch, ngoặc, dấu + đầu) và từ 4 chữ số trở lên; còn lại trả [] để chữ
    thường không tìm nhầm vào cột số."""
    t = _SDT_TACH.sub("", str(q or "").strip())
    if not re.fullmatch(r"\+?\d{4,15}", t or "x"):
        return []
    d = t.lstrip("+")
    out = [d]
    if d.startswith("84") and len(d) > 4:
        out.append("0" + d[2:])
    elif d.startswith("0") and len(d) > 4:
        out.append("84" + d[1:])
    return out


# Contact details a customer leaves in a message: a Vietnamese mobile number in any of the usual spellings (0912345678,
# 0912 345 678, 0912.345.678, +84 912345678, 84912345678, (+84) 912...) or an email address. Digits glued to more digits
# (order ids, timestamps, long Zalo ids) are not a phone number.
_PHONE_IN_TEXT = re.compile(r"(?<![\d+])(?:\(?\+?84\)?|0)[ .\-]?[35789](?:[ .\-]?\d){8}(?!\d)")
_EMAIL_IN_TEXT = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")


def find_phone(text: Any) -> str:
    """The first Vietnamese mobile number in `text`, as `0xxxxxxxxx`, else ""."""
    for m in _PHONE_IN_TEXT.finditer(str(text or "")):
        p = chuan_hoa_sdt(m.group(0).replace("(", "").replace(")", ""))
        if p:
            return p
    return ""


def find_email(text: Any) -> str:
    """The first email address in `text`, lowercase, else ""."""
    m = _EMAIL_IN_TEXT.search(str(text or ""))
    return m.group(0).lower()[:MAX_TEN] if m else ""


def find_contact(text: Any) -> str:
    """The first phone number (as `0xxxxxxxxx`) or, failing that, the first email (lowercase) in `text`, else ""."""
    return find_phone(text) or find_email(text)


def phone_of(conv: dict) -> str:
    """The customer's phone on a conversation row: `contact` when it is a phone."""
    c = str((conv or {}).get("contact") or "")
    return c if is_phone_contact(c) else ""


def email_of(conv: dict) -> str:
    """The customer's email on a conversation row: `email`, or `contact` on a row from before that column was filled."""
    e = str((conv or {}).get("email") or "")
    c = str((conv or {}).get("contact") or "")
    return e or (c if "@" in c else "")


_PHONE_ANY = re.compile(r"\+?\d{6,15}")


def clean_phone(value: Any) -> Optional[str]:
    """A phone the owner typed: a Vietnamese mobile as `0xxxxxxxxx`, another number kept as digits (with its leading +),
    "" for an empty box, None when it is not a phone number."""
    t = str(value or "").strip()
    if not t:
        return ""
    vn = chuan_hoa_sdt(t.replace("(", "").replace(")", ""))
    if vn:
        return vn
    d = _SDT_TACH.sub("", t).replace("(", "").replace(")", "")
    return d if _PHONE_ANY.fullmatch(d) else None


def clean_email(value: Any) -> Optional[str]:
    """An email the owner typed, lowercase; "" for an empty box, None when it is not an email address."""
    t = str(value or "").strip()
    if not t:
        return ""
    return t.lower() if len(t) <= MAX_TEN and _EMAIL_IN_TEXT.fullmatch(t) else None


def set_contact(conversation_id: int, field: str, value: Any) -> dict:
    """The owner edits the phone or the email of a conversation (Info panel). `field`: "phone" | "email"; an empty value
    clears it. `contact` keeps its meaning (the phone, else the email) so the "has phone" filter and the list follow.
    Returns {"ok", "phone", "email"} or {"ok": False, "code", "error"}."""
    if field not in ("phone", "email"):
        return {"ok": False, "code": "bad_field", "error": "field: phone | email"}
    clean = clean_phone(value) if field == "phone" else clean_email(value)
    import localefmt
    if clean is None:
        return {"ok": False, "code": "invalid", "error": localefmt.chu(
            "Số điện thoại không hợp lệ" if field == "phone" else "Email không hợp lệ",
            "Not a valid phone number" if field == "phone" else "Not a valid email address")}
    conv = chi_tiet(int(conversation_id))
    if not conv:
        return {"ok": False, "code": "not_found", "error": localefmt.chu("Không có hội thoại này", "No such conversation")}
    phone = clean if field == "phone" else phone_of(conv)
    email = clean if field == "email" else email_of(conv)
    with _lock:
        db = _conn()
        db.execute("UPDATE conversations SET contact=?, email=?, updated_at=? WHERE id=?",
                   (phone or email, email, _now(), int(conversation_id)))
        db.commit()
    return {"ok": True, "phone": phone, "email": email}


def _backfill_email(db: sqlite3.Connection) -> int:
    """Fill `conversations.email` once, when the column is added: the contact when it is an email, else the newest email
    in the customer's own messages. Returns how many conversations got one."""
    db.execute("UPDATE conversations SET email=contact WHERE contact LIKE '%@%'")
    found: Dict[int, str] = {}
    rows = db.execute("SELECT m.conversation_id, m.text FROM messages m JOIN conversations c ON c.id=m.conversation_id"
                      " WHERE m.sender_type='customer' AND c.email='' AND m.text LIKE '%@%' ORDER BY m.id").fetchall()
    for r in rows:
        e = find_email(r[1])
        if e:
            found[int(r[0])] = e
    for cid, e in found.items():
        db.execute("UPDATE conversations SET email=? WHERE id=?", (e, cid))
    return len(found)


def _backfill_contact(db: sqlite3.Connection) -> int:
    """Fill `conversations.contact` from customer messages already stored (once, when the column is added). The newest
    message with a contact wins, the same as on write. Returns how many conversations got one."""
    found: Dict[int, str] = {}
    rows = db.execute("SELECT conversation_id, text FROM messages WHERE sender_type='customer'"
                      " AND (text LIKE '%@%' OR text GLOB '*[0-9][0-9][0-9]*') ORDER BY id").fetchall()
    for r in rows:
        c = find_contact(r[1])
        if c:
            found[int(r[0])] = c
    for cid, c in found.items():
        db.execute("UPDATE conversations SET contact=? WHERE id=?", (c, cid))
    return len(found)


def gan_sdt_khach(channel: str, account_id: str, external_user_id: str, phone: str, name: str = "") -> Optional[int]:
    """Gắn số điện thoại cho khách `external_user_id` của tài khoản kênh (`account_id` là id NGOÀI, như sự kiện mang).

    Có cuộc chat riêng với người đó mà chưa có khách (chỉ chủ nhắn đi, khách chưa nhắn lại) thì tạo khách và nối vào
    cuộc chat, để lần tìm sau khớp ngay. Không có cả khách lẫn cuộc chat thì không tạo gì: hòm thư chỉ hiện cuộc chat.
    Trả id khách, hoặc None."""
    p = chuan_hoa_sdt(phone)
    uid = str(external_user_id or "").strip()
    if not p or not uid:
        return None
    tk = _tai_khoan_id(channel, account_id)
    now = _now()
    with _lock:
        db = _conn()
        r = db.execute("SELECT id FROM customers WHERE channel_account_id=? AND external_user_id=?",
                       (tk, uid)).fetchone()
        conv = db.execute("SELECT id, customer_id FROM conversations WHERE channel_account_id=? AND external_chat_id=?"
                          " AND chat_type='private'", (tk, uid)).fetchone()
        if r:
            kid = int(r[0])
            db.execute("UPDATE customers SET phone=? WHERE id=?", (p, kid))
        elif conv:
            cur = db.execute("INSERT INTO customers(channel_account_id, external_user_id, name, phone, created_at,"
                             " updated_at) VALUES(?,?,?,?,?,?)", (tk, uid, _s(name, MAX_TEN), p, now, now))
            kid = int(cur.lastrowid)
        else:
            return None
        if conv and not conv["customer_id"]:
            db.execute("UPDATE conversations SET customer_id=? WHERE id=?", (kid, int(conv["id"])))
        db.commit()
    return kid


def dat_ghi_chu_khach(customer_id: int, note: str) -> bool:
    with _lock:
        db = _conn()
        cur = db.execute("UPDATE customers SET note=?, updated_at=updated_at WHERE id=?",
                         (_s(note, MAX_GHI_CHU), int(customer_id)))
        db.commit()
    return cur.rowcount > 0


# ============================================================
# Customer profile (2026-11-12): what a bot remembers about one person
# ============================================================
# The profile text IS the customer's note (`customers.note`): the owner asked for the note box of the Info panel to
# become the profile, since nobody types notes by hand. `customer_profile.py` rewrites it in the background from the
# messages it has not read yet; how far it has read is kept on the conversation (`metadata.profile.upto`, a message
# row id), because messages belong to a conversation and a private chat has exactly one.
#
# Only a private direct-message chat has ONE customer to keep a profile of. A group is many people, and so is a public
# comment thread (Facebook `cmt:`, Instagram `igc:`, every Threads chat): nobody messages the shop there, and the
# customer linked to such a chat is only whoever wrote FIRST. Those never get a profile written from them, never show
# one as their note and never hand one to the bot (owner, 2026-11-13: a Zalo group showed one member's profile).
def _profile_chat_sql() -> str:
    return "c.chat_type='private' AND NOT " + _comment_sql()


def is_profile_chat(conv: dict) -> bool:
    """Whether a conversation row (`chat_type`, `channel_account_id`, `external_chat_id`) is a private direct-message
    chat, the only kind that has a customer profile. The same rule as `_profile_chat_sql`."""
    c = conv or {}
    return str(c.get("chat_type") or "private") == "private" and not is_comment_chat(c)


def _profile_mark(meta) -> dict:
    m = (meta or {}).get("profile") if isinstance(meta, dict) else None
    return m if isinstance(m, dict) else {}


def profile_of_chat(channel: str, account_id: str, external_chat_id: str) -> str:
    """The customer profile of a PRIVATE chat by its channel key, "" when there is none (a group, a comment thread, an
    unknown chat, a store error). Read on every bot turn of a private chat, so it never raises."""
    try:
        with _lock:
            r = _conn().execute(
                "SELECT k.note FROM conversations c JOIN customers k ON k.id=c.customer_id"
                f" WHERE c.channel_account_id=? AND c.external_chat_id=? AND {_profile_chat_sql()}",
                (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
        return str(r["note"] or "").strip() if r else ""
    except Exception as ex:      # noqa: BLE001
        print(f"[conversations] profile read failed: {type(ex).__name__}: {ex}", file=sys.stderr)
        return ""


def customer_avatar(channel: str, account_id: str, external_chat_id: str) -> Optional[dict]:
    """The customer of a PRIVATE chat with what is known of their profile picture (customer_avatar.py), None when the
    chat is not a one-person chat (a group, a comment thread), is unknown, or has no customer yet:
    `{customer_id, name, url, look, conversation_id, channel, channel_account_id, external_chat_id, chat_type}`, where
    `url` is the stored picture link ("" when none) and `look` the stored result of looking at it (`{}` when none)."""
    with _lock:
        r = _conn().execute(
            "SELECT c.id AS conversation_id, c.channel_account_id, c.external_chat_id, c.chat_type, k.id AS customer_id,"
            " k.name, k.avatar_url, k.metadata_json FROM conversations c JOIN customers k ON k.id=c.customer_id"
            f" WHERE c.channel_account_id=? AND c.external_chat_id=? AND {_profile_chat_sql()}",
            (_tai_khoan_id(channel, account_id), str(external_chat_id))).fetchone()
    if r is None:
        return None
    look = _loads(r["metadata_json"], {}).get("avatar_look")
    return {"customer_id": int(r["customer_id"]), "name": str(r["name"] or ""), "url": str(r["avatar_url"] or ""),
            "look": look if isinstance(look, dict) else {}, "conversation_id": int(r["conversation_id"]),
            "channel": channel, "channel_account_id": str(r["channel_account_id"]),
            "external_chat_id": str(r["external_chat_id"]), "chat_type": str(r["chat_type"] or "private"),
            "customer_name": str(r["name"] or "")}


def set_customer_avatar(customer_id: int, url: Optional[str] = None, look: Optional[dict] = None) -> bool:
    """Store a picture link found on demand (`url`, ignored unless `avatar_url` accepts it) and/or the result of
    looking at it (`look`, kept whole under the customer's `metadata.avatar_look`). True when the row exists."""
    with _lock:
        db = _conn()
        r = db.execute("SELECT metadata_json FROM customers WHERE id=?", (int(customer_id),)).fetchone()
        if r is None:
            return False
        if url is not None and avatar_url(url):
            db.execute("UPDATE customers SET avatar_url=? WHERE id=?", (avatar_url(url), int(customer_id)))
        if look is not None:
            meta = _loads(r["metadata_json"], {})
            meta = meta if isinstance(meta, dict) else {}
            meta["avatar_look"] = dict(look)
            db.execute("UPDATE customers SET metadata_json=? WHERE id=?",
                       (json.dumps(meta, ensure_ascii=False), int(customer_id)))
        db.commit()
    return True


def profile_read(conversation_id: int) -> Optional[dict]:
    """What the profile writer needs to know about one conversation, None when it is not a private chat with a known
    customer (a group and a comment thread are not): `{conversation_id, customer_id, bot_id, name, note, upto, last_id, has_ai}`. `upto` is the row id of the
    last message already read into the profile (0 = never), `last_id` the newest message, `has_ai` whether a bot has
    ever answered in this chat."""
    with _lock:
        db = _conn()
        r = db.execute(
            "SELECT c.id, c.customer_id, c.bot_id, c.metadata_json, k.note, k.name FROM conversations c"
            f" JOIN customers k ON k.id=c.customer_id WHERE c.id=? AND {_profile_chat_sql()}",
            (int(conversation_id),)).fetchone()
        if r is None:
            return None
        last = db.execute("SELECT MAX(id) FROM messages WHERE conversation_id=?", (int(conversation_id),)).fetchone()[0]
        ai = db.execute("SELECT 1 FROM messages WHERE conversation_id=? AND sender_type='ai' LIMIT 1",
                        (int(conversation_id),)).fetchone()
    mark = _profile_mark(_loads(r["metadata_json"], {}))
    return {"conversation_id": int(r["id"]), "customer_id": int(r["customer_id"]), "bot_id": str(r["bot_id"] or ""),
            "name": str(r["name"] or ""), "note": str(r["note"] or ""), "upto": int(mark.get("upto") or 0),
            "last_id": int(last or 0), "has_ai": bool(ai)}


def profile_candidates(since: float, limit: int = 5000) -> List[dict]:
    """Private chats (no group, no comment thread) a bot has answered in, active since `since`, that hold messages the profile has not read yet,
    least recently active first: `[{conversation_id, bot_id, last_message_at, upto, last_id}]`. A chat where no bot
    ever spoke is left out here already: a watched personal account holds hundreds of them (family, friends)."""
    n = max(1, min(int(limit or 5000), 20000))
    with _lock:
        rows = _conn().execute(
            "SELECT c.id, c.bot_id, c.last_message_at, c.metadata_json,"
            " (SELECT MAX(m.id) FROM messages m WHERE m.conversation_id=c.id) AS last_id"
            f" FROM conversations c WHERE {_profile_chat_sql()} AND c.bot_id != '' AND c.customer_id IS NOT NULL"
            " AND c.last_message_at >= ?"
            " AND EXISTS(SELECT 1 FROM messages a WHERE a.conversation_id=c.id AND a.sender_type='ai')"
            " ORDER BY c.last_message_at ASC LIMIT ?", (float(since or 0), n)).fetchall()
    out = []
    for r in rows:
        upto = int(_profile_mark(_loads(r["metadata_json"], {})).get("upto") or 0)
        last = int(r["last_id"] or 0)
        if last > upto:
            out.append({"conversation_id": int(r["id"]), "bot_id": str(r["bot_id"] or ""),
                        "last_message_at": float(r["last_message_at"] or 0), "upto": upto, "last_id": last})
    return out


def profile_pending(conversation_id: int, after_id: int) -> int:
    """How many messages of a conversation the profile has not read yet (row id above `after_id`)."""
    with _lock:
        return int(_conn().execute("SELECT COUNT(*) FROM messages WHERE conversation_id=? AND id>?",
                                   (int(conversation_id), int(after_id or 0))).fetchone()[0])


def profile_messages(conversation_id: int, after_id: int = 0, limit: int = 80, newest: bool = False) -> List[dict]:
    """Messages of a conversation with a row id above `after_id`, oldest first, at most `limit`:
    `[{id, sender_type, message_type, text, created_at}]`. `newest=True` takes the LAST `limit` of them instead of the
    first (the first profile of a long chat starts from its recent end, not from years ago)."""
    n = max(1, min(int(limit or 80), MAX_TIN_MOT_LAN))
    sql = ("SELECT id, sender_type, message_type, text, created_at FROM messages WHERE conversation_id=? AND id>?"
           f" ORDER BY id {'DESC' if newest else 'ASC'} LIMIT ?")
    with _lock:
        rows = _conn().execute(sql, (int(conversation_id), int(after_id or 0), n)).fetchall()
    out = [dict(r) for r in rows]
    return list(reversed(out)) if newest else out


def profile_save(conversation_id: int, upto: int, text: Optional[str] = None, expect_note: Optional[str] = None) -> bool:
    """Record that the profile has read this conversation up to message `upto`, and with `text` replace the profile.

    `expect_note`: the note the writer started from. When the note is no longer that (the owner edited it while the
    model was writing), nothing is saved and False comes back: the owner's words win, the writer tries again later
    from what they wrote. `text=None` only moves the mark (nothing in those messages was worth keeping). Neither
    write touches `updated_at`: a profile refresh is not activity, and must not reorder the inbox or the customer list."""
    with _lock:
        db = _conn()
        r = db.execute("SELECT c.customer_id, c.metadata_json, k.note FROM conversations c"
                       f" JOIN customers k ON k.id=c.customer_id WHERE c.id=? AND {_profile_chat_sql()}",
                       (int(conversation_id),)).fetchone()
        if r is None:
            return False
        if text is not None:
            if expect_note is not None and str(r["note"] or "") != str(expect_note):
                return False
            db.execute("UPDATE customers SET note=? WHERE id=?", (_s(str(text).strip(), MAX_GHI_CHU), int(r["customer_id"])))
        meta = _loads(r["metadata_json"], {})
        if not isinstance(meta, dict):
            meta = {}
        mark = dict(_profile_mark(meta))
        mark["upto"] = max(int(mark.get("upto") or 0), int(upto or 0))
        if text is not None:
            mark["at"] = _now()
        meta["profile"] = mark
        db.execute("UPDATE conversations SET metadata_json=? WHERE id=?", (_json(meta), int(conversation_id)))
        db.commit()
    return True


def tim_tin(q: str, channel: str = "", limit: int = 50) -> List[dict]:
    """Tìm chữ trong MỌI tin (khách lẫn bot), mới nhất trước, kèm hội thoại chứa tin."""
    q = str(q or "").strip()
    if not q:
        return []
    n = max(1, min(int(limit or 50), MAX_TIN_MOT_LAN))
    args: list = [f"%{q}%"]
    w = ""
    if channel:
        w = " AND a.channel=?"; args.append(str(channel))
    with _lock:
        rows = _conn().execute(
            "SELECT m.id, m.conversation_id, m.sender_type, m.sender_name, m.message_type, m.text,"
            " m.created_at, a.channel AS channel, c.title AS title, c.external_chat_id,"
            " k.name AS customer_name, c.customer_id"
            " FROM messages m JOIN conversations c ON c.id=m.conversation_id"
            " JOIN channel_accounts a ON a.id=c.channel_account_id"
            " LEFT JOIN customers k ON k.id=c.customer_id"
            " WHERE m.text LIKE ?" + w + " ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
            args + [n]).fetchall()
    return [_row(r) for r in rows]


def cho_tra_loi(hours: float = 2.0, limit: int = 100) -> List[dict]:
    """Hội thoại mà câu CUỐI là của khách và đã quá `hours` giờ chưa ai (bot hay người) trả
    lời, cũ nhất trước. Bỏ hội thoại đã đóng."""
    moc = _now() - max(0.0, float(hours or 0)) * 3600
    n = max(1, min(int(limit or 100), MAX_DANH_SACH))
    with _lock:
        rows = _conn().execute(
            "SELECT c.*, a.channel AS channel, a.display_name AS account_name,"
            " k.name AS customer_name, k.external_user_id AS customer_external_id"
            " FROM conversations c JOIN channel_accounts a ON a.id=c.channel_account_id"
            " LEFT JOIN customers k ON k.id=c.customer_id"
            " WHERE c.last_sender_type='customer' AND c.last_message_at<=? AND c.mode!='closed'"
            " ORDER BY c.last_message_at ASC LIMIT ?", (moc, n)).fetchall()
    return [_conv_public(_row(r)) for r in rows]


def thong_ke_khach(days: int = 7, channel: str = "") -> dict:
    """Số khách, khách mới theo ngày trong N ngày (theo múi giờ cấu hình), số khách mỗi tag,
    và số hội thoại đang chờ khách được trả lời."""
    n = max(1, min(int(days or 7), 365))
    args: list = []
    w = ""
    if channel:
        w = " WHERE a.channel=?"; args.append(str(channel))
    with _lock:
        db = _conn()
        rows = db.execute("SELECT k.created_at, k.tags_json FROM customers k"
                          " JOIN channel_accounts a ON a.id=k.channel_account_id" + w, args).fetchall()
    try:
        import localefmt
        tz = localefmt.tz()
    except Exception:
        tz = None
    moc = _now() - n * 86400
    theo_ngay: Dict[str, int] = {}
    theo_tag: Dict[str, int] = {}
    for r in rows:
        ts = float(r["created_at"] or 0)
        if ts >= moc:
            k = datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d")
            theo_ngay[k] = theo_ngay.get(k, 0) + 1
        for t in _loads(r["tags_json"], []):
            theo_tag[str(t)] = theo_tag.get(str(t), 0) + 1
    return {
        "khach": len(rows), "so_ngay": n,
        "khach_moi_theo_ngay": dict(sorted(theo_ngay.items())),
        "theo_tag": dict(sorted(theo_tag.items(), key=lambda x: -x[1])),
        "cho_tra_loi": len(cho_tra_loi(0, MAX_DANH_SACH)),
    }
