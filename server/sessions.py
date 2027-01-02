"""
Conversation-session persistence cho Javis OS.

Lưu hội thoại web-chat (lượt user/assistant của MỌI engine: cli / codex /
openrouter / openai / anthropic-api) vào 1 file SQLite để dashboard có thể
LIST / RESUME / SEARCH / rename / delete các phiên cũ.

Stdlib-only (sqlite3 + threading). KHÔNG thêm dependency.

Thiết kế port từ Hermes `hermes_state.py` SessionDB:
  - WAL + BEGIN IMMEDIATE + jitter-retry write executor   (hermes_state.py:1055)
  - FTS5 mirror table qua trigger                          (hermes_state.py:738)
  - Probe FTS5 lúc chạy -> fallback LIKE                   (hermes_state.py:955)

Phân biệt 3 loại id:
  - conv id (uuid hex)  : phiên hội thoại dashboard quản lý (engine-agnostic).
  - cli_session_id      : session_id RIÊNG của Claude CLI (để --resume).
  - codex_thread_id     : thread_id RIÊNG của Codex CLI/OpenAI OAuth (để `exec resume`).
"""
from __future__ import annotations

import json
import os
import random
import re
import sqlite3
import threading
import time
import uuid
import zlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import hashlib
import heapq
import weakref

import identity
import reaction_values as RV
import team_migration
import subscription_context_store
import sqlite_tune

# DB nằm cùng nơi settings.json/.sessions.json (JAVIS_STATE_DIR, mặc định server/).
_STATE_DIR = Path(os.getenv("JAVIS_STATE_DIR", str(Path(__file__).parent)))
_DEFAULT_DB = _STATE_DIR / "conversations.db"
DB_PATH = Path(os.getenv("JAVIS_SESSIONS_DB", str(_DEFAULT_DB)))

# Kênh của phiên "cộng sự": chat với MỘT trợ lý hoặc MỘT quy trình (trang Cộng sự, 0.59), và
# từ 0.63.0 thêm phiên của trang Coding (`coding:<id repo>`).
# Thanh lịch sử của trang Trò chuyện không liệt kê các kênh này: chúng thuộc về cột phải của
# trang Cộng sự hoặc cột trái của trang Coding, lẫn vào đây thì người dùng thấy hai bản ghi
# cho một việc - và tệ hơn, gõ tiếp ở trang Trò chuyện là tin bay vào một phiên đang chạy với
# cwd của một repo chứ không phải của brain.
KENH_CONG_SU = ("agent:", "workflow:", "coding:")
# Hội thoại của bot chuyên trách với khách (kênh `bot:<tên>`). Từ 0.65.0 chúng KHÔNG hiện ở lịch sử
# trang Trò chuyện nữa: chủ muốn xem chúng trong lịch sử của Agent nối với chatbot (trang Cộng sự).
KENH_BOT = ("bot:",)
# Nhóm chat team: phiên chung của nhóm (`team:<id>`) và mạch engine riêng của từng thành viên (`teammate:<id>:<mã>`).
# Chúng thuộc trang Nhóm, không hiện ở lịch sử trang Trò chuyện.
KENH_TEAM = ("team:", "teammate:")
# Chats that are never an account's own, so they are not stored in the name of whoever happened to be acting: a bot an
# account switches on starts its poller inside that request, and every customer who then wrote became that account's.
# A brain's Javis Core chat (javis_core.CHANNEL) is the owner's: accounts chat with partners on `member-agent:`.
NOBODYS_CHAT = KENH_BOT + KENH_TEAM
CORE_CHAT = "agent:javis-core"


def _not_an_accounts(channel: Optional[str]) -> bool:
    ch = str(channel or "")
    return ch.startswith(NOBODYS_CHAT) or ch == CORE_CHAT
# The owner's talk with a bot's agent about one customer (`inbox@<slug>`, 2026-11-30): it lives in the side panel of the
# Conversations page and in that agent's history, not in the Chat page's list.
INBOX_AGENT_CHANNELS = ("inbox@",)
# An account's chats with a partner (workflow_chat.MEMBER_AGENT_PREFIX, 2026-12-22): the account's own, listed on its
# own pages only, never in the owner's Chat page or the owner's self-learning reads.
MEMBER_AGENT_CHANNELS = ("member-agent:",)

# Chats whose replies the owner reads on the dashboard (2026-11-06, red unread dot in every history list). A chat
# from Telegram, Zalo or a customer bot was read where it happened, so it never shows as unread here.
UNREAD_CHANNELS = ("web", "dashboard", "")
UNREAD_PREFIXES = KENH_CONG_SU
_UNREAD_CHANNEL_SQL = "(s.channel IN ({chs}) OR {pre})".format(
    chs=", ".join("'%s'" % c for c in UNREAD_CHANNELS),
    pre=" OR ".join("s.channel LIKE '%s%%'" % p for p in UNREAD_PREFIXES))
# The unread rule itself, for the `sessions` row aliased `s`: a reply newer than the chat's read mark, on a channel that
# shows a dot. It costs a probe into `messages` per chat, so no list or count evaluates it any more: only the triggers
# that keep `session_unread` and its one-time fill do (_unread_triggers, SessionStore._install_unread_set).
UNREAD_RULE_SQL = (
    "(" + _UNREAD_CHANNEL_SQL + " AND EXISTS (SELECT 1 FROM messages m WHERE m.session_id = s.id "
    "AND m.role = 'assistant' AND m.ts > COALESCE((SELECT r.read_at FROM session_read r WHERE r.session_id = s.id), 0)))"
)
# Performance (2026-12-14): what every list and count reads. `session_unread` holds one row per unread chat, kept by
# triggers, so "is this chat unread" is one primary-key probe and "which chats of this history are unread" is a seek
# on (brain, channel). Before, every history load evaluated the rule above for EVERY chat of the brain (unread chats
# sort first, so none could be skipped): the cost of opening a history grew with the whole store.
UNREAD_SQL = "(EXISTS (SELECT 1 FROM session_unread u WHERE u.session_id = s.id))"

# A saved draft can still change destination. Show the cloud only after the first accepted turn.
ON_CLOUD_SQL = ("EXISTS (SELECT 1 FROM cloud_bindings b WHERE b.sid = s.id "
                "AND b.effective_target = 'cloud' AND b.locked_at IS NOT NULL)")
# FROM clause of a read over the unread chats: the set first (CROSS JOIN pins that order), then each chat's own row.
_UNREAD_FROM = "session_unread u CROSS JOIN sessions s ON s.id = u.session_id"
_UNREAD_TABLE_SQL = (
    "CREATE TABLE IF NOT EXISTS session_unread (session_id TEXT PRIMARY KEY, brain TEXT NOT NULL, "
    "channel TEXT NOT NULL) WITHOUT ROWID")
_UNREAD_COLUMNS = {"session_id", "brain", "channel"}
# 2026-12-31: every list, count and search of this store is the owner's, so it holds the owner's own chats only. A chat
# of another account (a row in `session_users`, a removed account's included) sits on the same channel and often in the
# same brain, and used to show there with nothing saying whose it was. An account's own chats are read through
# user_sessions_page. For the `sessions` row aliased `s`; one primary-key probe. Read it through SessionStore._owners_only,
# which leaves it out while no account has a chat: then the counts still come off their index alone, as before.
OWNERS_CHAT_SQL = "NOT EXISTS (SELECT 1 FROM session_users su WHERE su.session_id = s.id)"
_UNREAD_FILL_SQL = ("INSERT OR IGNORE INTO session_unread(session_id, brain, channel) "
                    "SELECT s.id, s.brain, s.channel FROM sessions s")


def _unread_where(where_sql: str) -> str:
    """A WHERE written for `sessions s` (_list_where), turned for a read that walks `session_unread u` first. Brain and
    channel are tested on the set's own copy, which its index answers, so the walk covers the unread chats of that
    history only. The other filters stay plain tests on the chat's row (SQLite's unary plus): without it the planner
    may find each chat again through an index on `sessions` instead of by its id."""
    for col, to in (("s.brain", "u.brain"), ("s.channel", "u.channel"),
                    ("s.archived", "+s.archived"), ("s.project_id", "+s.project_id")):
        where_sql = where_sql.replace(col, to)
    return where_sql


def _unread_triggers() -> Dict[str, str]:
    """{name: CREATE TRIGGER statement} of the triggers that keep `session_unread` equal to UNREAD_RULE_SQL.

    Triggers, not Python: every write path keeps the set right, the ones written later included (a reply, a read
    mark, "mark as unread", rewind, delete, a chat moved to another channel). The text is compared with what the
    database holds, so a change of the rule (a new channel that shows a dot) rebuilds the set on the next start."""
    rule = UNREAD_RULE_SQL

    def drop_if_read(sid: str) -> str:
        return (f"DELETE FROM session_unread WHERE session_id = {sid} AND NOT EXISTS "
                f"(SELECT 1 FROM sessions s WHERE s.id = {sid} AND {rule});")

    def recompute(sid: str) -> str:
        return drop_if_read(sid) + f" {_UNREAD_FILL_SQL} WHERE s.id = {sid} AND {rule};"

    bodies = {
        # A reply arrives: unread unless it is older than the read mark. No probe into `messages` on this hot path.
        "session_unread_msg_ins": (
            "AFTER INSERT ON messages WHEN NEW.role = 'assistant'",
            f"{_UNREAD_FILL_SQL} WHERE s.id = NEW.session_id AND {_UNREAD_CHANNEL_SQL} "
            "AND NEW.ts > COALESCE((SELECT r.read_at FROM session_read r WHERE r.session_id = NEW.session_id), 0);"),
        # A reply goes (rewind, a retried turn, the chat deleted): the chat may have no unread reply left.
        "session_unread_msg_del": ("AFTER DELETE ON messages WHEN OLD.role = 'assistant'",
                                   drop_if_read("OLD.session_id")),
        "session_unread_msg_upd": ("AFTER UPDATE OF role, ts, session_id ON messages",
                                   recompute("OLD.session_id") + " " + recompute("NEW.session_id")),
        "session_unread_read_ins": ("AFTER INSERT ON session_read", recompute("NEW.session_id")),
        "session_unread_read_upd": ("AFTER UPDATE ON session_read",
                                    recompute("OLD.session_id") + " " + recompute("NEW.session_id")),
        "session_unread_read_del": ("AFTER DELETE ON session_read", recompute("OLD.session_id")),
        # The row carries the chat's brain and channel: written again when either changes (relabel_channel).
        "session_unread_chat_upd": (
            "AFTER UPDATE OF channel, brain ON sessions",
            f"DELETE FROM session_unread WHERE session_id = NEW.id; {_UNREAD_FILL_SQL} WHERE s.id = NEW.id AND {rule};"),
        "session_unread_chat_del": ("AFTER DELETE ON sessions",
                                    "DELETE FROM session_unread WHERE session_id = OLD.id;"),
    }
    return {name: f"CREATE TRIGGER {name} {when} BEGIN {body} END" for name, (when, body) in bodies.items()}


# 2026-11-20 (owner): "a chat still working, already read, keeps the folder dot on; it should show only once the chat has
# finished and is unread". The dashboard sends the chats it sees running and the one open on screen; the folder, the
# "Chưa xếp nhóm" row and the rail dot leave them out. Bounded so a bad query string cannot build a huge SQL.
SKIP_UNREAD_MAX = 50


def _project_brain_list(brain: Any) -> List[str]:
    """The `projects.brain` values to match: one string, or a list of spellings of one brain (main._brain_keys)."""
    if isinstance(brain, (list, tuple, set)):
        return list(dict.fromkeys(str(b) for b in brain if str(b or "").strip()))
    return [str(brain)] if str(brain or "").strip() else []


def _skip_sql(skip: Any) -> Tuple[str, List[str]]:
    ids = []
    for x in (skip or ()):
        x = str(x or "").strip()
        if x and x not in ids and len(x) <= 128:
            ids.append(x)
        if len(ids) >= SKIP_UNREAD_MAX:
            break
    if not ids:
        return "", []
    return " AND s.id NOT IN (%s)" % ", ".join("?" for _ in ids), ids

# T2 (0.154.0, thiết kế 2026-10-15 mục 4.1): reaction trên câu trả lời của chat riêng. Kho có từ trước được chụp một bản
# `conversations.db.pre-0.154.0` trước khi tạo bảng (khôi phục khi hạ phiên bản; bản cũ bỏ qua hai bảng mới).
DM_REACTION_SNAPSHOT_SUFFIX = ".pre-0.154.0"
# Tin nhóm được ghim làm quyết định: `meta_json` do json.dumps mặc định ghi `"decision": true` (T4, 0.170.0).
TEAM_DECISION_LIKE = '%"decision": true%'
# Who can write a team message. "member" (G1, 2026-12-17) is a signed-in person who is not the owner: `author_ref` holds
# their account id. Their messages are left out of every read that feeds an agent prompt (`_NOT_PEOPLE`).
TEAM_AUTHOR_KINDS = ("owner", "agent", "system", "member")
_NOT_PEOPLE = "AND COALESCE(author_kind, '') != 'member' "
# A line about a person coming into or leaving a team (team_people.EVENTS), and a message that was taken down: `event`
# and `gone` are the first key of their meta. Neither is ever counted as an unread message.
_NOT_EVENT = ("AND COALESCE(meta_json, '') NOT LIKE '{\"event\"%' AND COALESCE(meta_json, '') NOT LIKE '{\"gone\"%' ")
_DM_REACTION_SQL = """
CREATE TABLE IF NOT EXISTS dm_reactions (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL, reactor TEXT NOT NULL, source_kind TEXT NOT NULL DEFAULT 'owner',
    agent_key TEXT NOT NULL DEFAULT '', agent_config_version INTEGER NOT NULL DEFAULT 0, value TEXT,
    reasons_json TEXT NOT NULL DEFAULT '[]', axis TEXT NOT NULL DEFAULT '', comment TEXT NOT NULL DEFAULT '',
    content_sha TEXT NOT NULL DEFAULT '', seen_sha TEXT, stale INTEGER NOT NULL DEFAULT 0,
    goal_id TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 0, log_id INTEGER,
    status TEXT NOT NULL DEFAULT 'received', status_reason TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL, updated_at REAL NOT NULL,
    PRIMARY KEY(session_id, message_id, reactor)
);
CREATE INDEX IF NOT EXISTS dm_reactions_agent ON dm_reactions(agent_key, updated_at);
CREATE TABLE IF NOT EXISTS dm_reaction_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL, reactor TEXT NOT NULL, agent_key TEXT NOT NULL DEFAULT '',
    goal_id TEXT NOT NULL DEFAULT '', source_kind TEXT NOT NULL DEFAULT 'owner',
    prev_json TEXT, next_json TEXT, nonce TEXT NOT NULL UNIQUE,
    effect_state TEXT NOT NULL DEFAULT 'pending', effect_refs_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS dm_reaction_log_effect ON dm_reaction_log(effect_state);
CREATE INDEX IF NOT EXISTS dm_reaction_log_pair ON dm_reaction_log(session_id, message_id, reactor, id);
"""

# 0.374.0: an answer the owner pinned into the chat's table of contents (the marks rail / "≡ n/m" list). Deleting the
# message (rewind) or the chat removes the pin with it.
_MSG_PIN_SQL = """
CREATE TABLE IF NOT EXISTS message_pins (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    PRIMARY KEY(session_id, message_id)
);
"""


# 0.454.0: the owner's own order of pinned chats and of projects (drag to reorder, dashboard/reorder-dialog.js). Kept in
# tables of their own on purpose: the `sessions` and `projects` columns are an exact list the qualified native trial
# context reads (improvement_trial_sql_context._SESSION_COLUMNS, _PROJECT_COLUMNS), so a new column there would stop it.
# A chat or project without a row has no place yet: it comes after the ordered ones.
_ORDER_SQL = """
CREATE TABLE IF NOT EXISTS pin_order (
    session_id TEXT PRIMARY KEY,
    pos        INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS project_order (
    project_id TEXT PRIMARY KEY,
    pos        INTEGER NOT NULL
);
"""

# 2026-11-13: what Javis learnt about ONE project while working in it, and a one-line description of each attached
# file and link ("which document holds what"). The owner asked for a project that fills in its own context instead of
# a box they have to write by hand. Tables of their own for the same reason as pin_order above: the columns of
# `projects`, `project_files` and `project_links` are exact lists the qualified native trial context reads.
# `project_asset_notes` is keyed by the stored path or URL, so no asset table needed a new column.
_PROJECT_LEARN_SQL = """
CREATE TABLE IF NOT EXISTS project_notes (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind       TEXT NOT NULL,
    text       TEXT NOT NULL,
    text_norm  TEXT NOT NULL,
    source     TEXT NOT NULL,
    session_id TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pn_project ON project_notes(project_id, created_at DESC);
-- The same one-line description for a document attached to a CHAT, which is where a team keeps its documents
-- (`teams.session_id`). Unlike the project tables it can declare its foreign key: it is new, created whole, so deleting
-- the chat takes its descriptions along.
CREATE TABLE IF NOT EXISTS session_asset_notes (
    session_id  TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    ref         TEXT NOT NULL,
    description TEXT NOT NULL,
    source      TEXT NOT NULL,
    updated_at  REAL NOT NULL,
    PRIMARY KEY (session_id, kind, ref)
);
CREATE TABLE IF NOT EXISTS project_asset_notes (
    project_id  TEXT NOT NULL,
    kind        TEXT NOT NULL,
    ref         TEXT NOT NULL,
    description TEXT NOT NULL,
    source      TEXT NOT NULL,
    updated_at  REAL NOT NULL,
    PRIMARY KEY (project_id, kind, ref)
);
"""

# 2026-11-15: GitHub repos of a project. Owner: "ở chức năng project cũng có khả năng thêm repo để dễ dàng tạo các dự án
# code". Each chat of the project gets them attached on its next turn (github_repos.seed_session), on its own branch,
# so a project becomes a code project with one pick. A table of its own for the same reason as project_notes above.
# Only the repo's full name is stored: the clone and its registry live in github_repos (outside the brain tree).
_PROJECT_REPOS_SQL = """
CREATE TABLE IF NOT EXISTS project_repos (
    project_id TEXT NOT NULL,
    full_name  TEXT NOT NULL,
    added_at   REAL NOT NULL,
    PRIMARY KEY (project_id, full_name)
);
"""
PROJECT_REPOS_MAX = 10           # repos per project: each chat of the project gets a worktree of every one

# 2026-11-06: when the owner last had each chat on screen (red unread dot in every history list). Its own table for the
# 25/11/2026: what one chat window chose for itself, beside the model pin (owner: "model và suy nghĩ của các cửa sổ
# chat không nhảy chồng chéo sang cửa sổ chat khác"). Its own table for the same reason as session_read below: a new
# column on `sessions` stops the qualified native trial context (improvement_trial_sql_context is hash-pinned).
#   pinned_reasoning: the window's effort; NULL = its setting (the assistant's level, else the card's).
#   pinned_by_owner:  1 = the owner picked `sessions.pinned_provider/model` in this window; NULL/0 = a stamp or the
#                     assistant's model copied at creation, so an assistant's chat follows the assistant's CURRENT model.
_PREFS_SQL = """
CREATE TABLE IF NOT EXISTS session_prefs (
    session_id       TEXT PRIMARY KEY,
    pinned_reasoning TEXT,
    pinned_by_owner  INTEGER
);
"""

# The account a chat belongs to, when it is not the owner's (identity.py). A side table for the same reason as
# session_read below; a chat without a row is the owner's, which is every chat made before this table existed.
_USERS_SQL = """
CREATE TABLE IF NOT EXISTS session_users (
    session_id TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_session_users_user ON session_users(user_id);
"""

# same reason as pin_order above: a `read_at` column on `sessions` would stop the qualified native trial context.
# A chat without a row was never read: any reply in it is unread.
_READ_SQL = """
CREATE TABLE IF NOT EXISTS session_read (
    session_id TEXT PRIMARY KEY,
    read_at    REAL NOT NULL
);
"""


def content_sha(text: Any) -> str:
    """Hash nội dung ĐÃ LƯU của một tin (đã bóc khối điều khiển trước khi lưu), dùng chung cho chat riêng và nhóm."""
    raw = text if isinstance(text, str) else ("" if text is None else json.dumps(text, ensure_ascii=False))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class DmReactionError(Exception):
    """Lỗi của thao tác reaction chat riêng kèm mã HTTP (400 thân sai, 404 không có tin, 409 xung đột). `en`: bản tiếng
    Anh của câu lỗi (route hiện theo ngôn ngữ giao diện)."""

    def __init__(self, code: int, message: str, en: str = ""):
        super().__init__(message)
        self.code = int(code)
        self.vi = message
        self.en = en or message


def loc_brain(brain, cot: str = "s.brain"):
    """(mệnh_đề_WHERE, params) cho bộ lọc brain. ("", []) nghĩa là không lọc.

    `brain` nhận MỘT chuỗi hoặc DANH SÁCH chuỗi cùng trỏ về một brain, vì cột `brain` giữ
    nguyên văn thứ mà chỗ tạo phiên truyền vào và các kênh không viết giống nhau: dashboard
    gửi tên gọi tắt "brain" cho brain mặc định, còn Telegram (`/brain`) và loop lưu ĐƯỜNG DẪN
    TUYỆT ĐỐI của đúng brain đó. So bằng một chuỗi duy nhất thì hai bên không bao giờ gặp
    nhau - hội thoại Telegram vẫn lưu đủ nhưng biến mất khỏi thanh bên lẫn ô tìm kiếm, và
    người dùng thấy đúng như "Javis không lưu phiên chat từ Telegram" (báo 23/08).
    Bên gọi dựng danh sách bí danh (main.py::_brain_keys); ở đây chỉ lo phần SQL.
    """
    if not brain:
        return "", []
    keys = brain if isinstance(brain, (list, tuple, set)) else [brain]
    keys = list(dict.fromkeys(str(k) for k in keys if k))
    if not keys:
        return "", []
    if len(keys) == 1:
        return f"{cot} = ?", keys
    return f"{cot} IN ({','.join('?' * len(keys))})", keys


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id             TEXT PRIMARY KEY,
    title          TEXT,
    brain          TEXT NOT NULL DEFAULT 'brain',
    engine         TEXT,
    model          TEXT,
    channel        TEXT NOT NULL DEFAULT 'web',
    cli_session_id TEXT,
    codex_thread_id TEXT,
    created_at     REAL NOT NULL,
    updated_at     REAL NOT NULL,
    msg_count      INTEGER NOT NULL DEFAULT 0,
    parent_session_id TEXT,
    archived       INTEGER NOT NULL DEFAULT 0,
    compact_summary TEXT,
    compact_count  INTEGER NOT NULL DEFAULT 0
);

-- Every Claude Code thread id a conversation was ever bound to. `sessions.cli_session_id` only
-- holds the CURRENT one, and compaction (compaction.py) rotates a long chat onto a fresh thread,
-- so the usage page saw the older threads of a chat as "background" work (2026-10-13: 514.6M of
-- 722.9M "background" tokens were rotated chat threads). Append-only, read by usage_index.
CREATE TABLE IF NOT EXISTS cli_session_history (
    cli_session_id TEXT PRIMARY KEY,
    session_id     TEXT NOT NULL,
    bound_at       REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    content         TEXT,
    ts              REAL NOT NULL,
    tool_calls_json TEXT
);

CREATE TABLE IF NOT EXISTS voice_receipts (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    utterance_id TEXT NOT NULL, message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    response_policy TEXT NOT NULL, continuation_of TEXT NOT NULL DEFAULT '',
    answer_requested INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'committed',
    PRIMARY KEY(session_id, utterance_id)
);
CREATE INDEX IF NOT EXISTS voice_receipts_message ON voice_receipts(message_id);

-- Biên nhận báo cáo Resonance (M4): host ghi CÙNG GIAO DỊCH với tin báo cáo, nên có biên nhận nghĩa là tin đã lưu.
-- Đối soát outbox chỉ tin bảng này, không dò chuỗi trong nội dung (lời chat trích JSON không phải bằng chứng đã gửi).
CREATE TABLE IF NOT EXISTS report_receipts (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    report_key TEXT NOT NULL, goal_id TEXT NOT NULL,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    PRIMARY KEY(session_id, report_key, goal_id)
);
CREATE INDEX IF NOT EXISTS report_receipts_message ON report_receipts(message_id);

-- Project = nhóm hội thoại do người dùng tự gom (ý "gom hội thoại thành Project").
-- KHÔNG khai REFERENCES ở cột sessions.project_id: cột đó thêm bằng ALTER TABLE cho DB cũ,
-- mà SQLite không cho ALTER kèm khoá ngoại. Ràng buộc được giữ ở tầng code: xoá project là
-- GỠ NHÃN các hội thoại về NULL, không bao giờ xoá hội thoại theo.
CREATE TABLE IF NOT EXISTS projects (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    icon       TEXT,
    brain      TEXT NOT NULL DEFAULT 'brain',
    -- Ghim = người dùng TỰ xếp thứ tự. Mặc định danh sách xếp theo lần đụng gần nhất, hợp lý
    -- cho phần lớn trường hợp nhưng sai đúng với project quan trọng mà lâu lâu mới mở: nó
    -- trôi xuống đáy đúng lúc cần nhất. Ghim là đường duy nhất để người dùng nói "cái này
    -- luôn ở trên", và nó KHÔNG đụng updated_at (ghim không phải một lượt làm việc).
    pinned     INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

-- Tài liệu và link gắn vào một project. KHÔNG có cột `brain`: project đã thuộc đúng một
-- brain (`projects.brain`), và đường dẫn file chỉ có nghĩa TRONG brain đó. Lưu brain lần nữa
-- ở đây là mở cửa cho một project trỏ sang file của brain khác - phá đúng cái rào `_safe_path`
-- đang giữ, mà lại phá bằng dữ liệu chứ không phải bằng lỗi code, nên không rào nào bắt được.
-- Cùng lý do như `sessions.project_id`: không khai REFERENCES (SQLite không ALTER kèm khoá
-- ngoại), ràng buộc giữ ở tầng code - `delete_project` xoá kèm trong CÙNG transaction.
CREATE TABLE IF NOT EXISTS project_files (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    path       TEXT NOT NULL,
    name       TEXT NOT NULL,
    pinned     INTEGER NOT NULL DEFAULT 0,
    added_at   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS project_links (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    url        TEXT NOT NULL,
    label      TEXT,
    pinned     INTEGER NOT NULL DEFAULT 0,
    added_at   REAL NOT NULL
);

-- Tài liệu và link người dùng TỰ GẮN vào một CUỘC TRÒ CHUYỆN.
--
-- Khác hẳn danh sách "file & link trong cuộc này" đang có: danh sách đó SUY RA từ tin nhắn
-- (xem `main.sessions_assets`) nên nó chỉ thấy thứ Javis có nhắc tên, và không ai thêm bớt
-- được. Hai bảng dưới là phần NGƯỜI DÙNG chủ động gắn vào - đúng cái quyền họ đã có ở khung
-- Project. Hai nguồn được trộn lúc đọc chứ không ghi đè nhau: máy đoán vẫn đoán, người vẫn
-- thêm được thứ máy không đoán ra (file ghi lặng lẽ giữa lượt, link chưa dán vào chat).
--
-- KHÔNG có cột `brain`, cùng lý do như `project_files`: phiên đã thuộc đúng một brain
-- (`sessions.brain`), và đường dẫn chỉ có nghĩa trong brain đó. Lưu brain lần nữa ở đây là
-- mở cửa cho một cuộc trỏ sang file của brain khác, phá rào `_safe_path` bằng DỮ LIỆU.
--
-- Ở ĐÂY thì khai được REFERENCES (khác project_files): hai bảng này sinh ra mới nguyên nên
-- không phải đi đường ALTER TABLE - xoá hội thoại là tài liệu gắn vào nó đi theo, không để
-- lại hàng mồ côi trỏ vào một phiên không còn.
CREATE TABLE IF NOT EXISTS session_files (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    path       TEXT NOT NULL,
    name       TEXT NOT NULL,
    pinned     INTEGER NOT NULL DEFAULT 0,
    added_at   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS session_links (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    url        TEXT NOT NULL,
    label      TEXT,
    pinned     INTEGER NOT NULL DEFAULT 0,
    added_at   REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_brain   ON sessions(brain, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_sessions_updated ON sessions(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, ts);
CREATE INDEX IF NOT EXISTS idx_projects_brain   ON projects(brain, updated_at DESC);
-- Thứ tự index khớp ĐÚNG thứ tự đọc ra (ghim lên đầu, mới nhất trước) để khỏi sort lại.
CREATE INDEX IF NOT EXISTS idx_pf_project ON project_files(project_id, pinned DESC, added_at DESC);
CREATE INDEX IF NOT EXISTS idx_pl_project ON project_links(project_id, pinned DESC, added_at DESC);
CREATE INDEX IF NOT EXISTS idx_sf_session ON session_files(session_id, pinned DESC, added_at DESC);
CREATE INDEX IF NOT EXISTS idx_sl_session ON session_links(session_id, pinned DESC, added_at DESC);
"""

# FTS5 mirror giữ đồng bộ qua trigger (shape port từ hermes_state.py:738-761).
_FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(content);

CREATE TRIGGER IF NOT EXISTS messages_fts_ins AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, COALESCE(new.content, ''));
END;
CREATE TRIGGER IF NOT EXISTS messages_fts_del AFTER DELETE ON messages BEGIN
    DELETE FROM messages_fts WHERE rowid = old.id;
END;
CREATE TRIGGER IF NOT EXISTS messages_fts_upd AFTER UPDATE ON messages BEGIN
    DELETE FROM messages_fts WHERE rowid = old.id;
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, COALESCE(new.content, ''));
END;
"""


# ============================================
# Đặt tên hội thoại
# ============================================
# Khối ngữ cảnh dashboard tự chèn TRƯỚC câu hỏi khi user đính kèm file (app.js). Hai dạng:
#   [File đính kèm để ĐỌC (đường dẫn): ... ]
#   [File đính kèm (đường dẫn), Sources="...", Attachments="...": ... ]
# Neo vào đúng cụm "File đính kèm" chứ KHÔNG bóc mọi khối [..] mở đầu - người dùng có quyền
# mở câu bằng ngoặc vuông ("[gấp] xem giúp anh..."), bóc bừa là mất luôn phần quan trọng nhất.
_KHOI_DINH_KEM = re.compile(r"^\s*\[File đính kèm[^\]]*\]\s*")
# Khối "file đang ghim trong trình sửa" (app.js chèn khi user mở một file .md rồi chat). Cùng
# LOẠI với khối đính kèm ở trên, nhưng là một CỬA KHÁC: nó ra đời sau bản vá 2026-07-31 nên
# lọt qua, và hậu quả giống hệt - mọi hội thoại mở lúc đang ghim file đều mang đúng một cái
# tên "[FILE ĐANG MỞ trong trình sửa của Javis: /home/…". Ghim còn được gửi lại MỖI LƯỢT nên
# nó phổ biến hơn khối đính kèm nhiều.
_KHOI_GHIM = re.compile(r"^\s*\[FILE ĐANG MỞ[^\]]*\]\s*")
# Khối ngữ cảnh giao diện (Voice V1, dashboard/ui-context.js): trang đang mở, đoạn đang bôi
# đen, câu Javis bị ngắt lời. Cùng loại với hai khối trên và cũng đi TRƯỚC câu của user.
_KHOI_NGU_CANH_UI = re.compile(r"^\s*\[NGỮ CẢNH GIAO DIỆN:[^\]]*\]\s*")
# Khối chỉ dẫn của lệnh `/plan` và `/goal` (lenh_he_thong.py): cùng loại, cũng đi TRƯỚC câu của user.
# Hội thoại mở đầu bằng `/plan dọn kho` phải mang tên "dọn kho", không phải "[CHẾ ĐỘ KẾ HOẠCH: chỉ
# đọc và đề xuất. Lượt này CHƯA được làm gì...". Neo đúng hai cụm này, đừng bóc mọi khối [..].
_KHOI_LENH_HE_THONG = re.compile(r"^\s*\[(?:CHẾ ĐỘ KẾ HOẠCH|MỤC TIÊU):[^\]]*\]\s*")
# Khối nguồn của tin do AI bên ngoài gửi qua Javis Gate (chat_bridge.py, 0.440.0): cùng loại.
_KHOI_GATE = re.compile(r"^\s*\[GỬI QUA JAVIS GATE:[^\]]*\]\s*")
# Câu dashboard tự điền khi user đính kèm file mà KHÔNG gõ gì - không mang thông tin gì.
_CAU_TU_DIEN = "Hãy đọc (các) file trên và phản hồi / tóm tắt nội dung chính."
# File đính kèm được app.js liệt kê mỗi dòng một cái, dạng "- <đường dẫn>". Neo vào ĐÚNG dạng
# đó, đừng quét mọi thứ trông giống đường dẫn trong khối: dạng có Sources="..."/Attachments="..."
# sẽ lọt hai thư mục cấu hình vào, ra tên kiểu "My +4 file" (lặp y hệt ở mọi hội thoại).
_DONG_FILE = re.compile(r"^\s*-\s+(\S.*?)\s*$", re.M)
TITLE_MAX = 48


def _cat_gon(s: str, gioi_han: int = TITLE_MAX) -> str:
    """Cắt ở RANH GIỚI TỪ. Cắt giữa chữ ra 'File đính kèm để ĐỌC (đườn…' - vừa xấu vừa khó đoán."""
    s = s.strip()
    if len(s) <= gioi_han:
        return s
    cut = s[:gioi_han + 1]
    khoang = cut.rfind(" ")
    if khoang >= gioi_han // 2:          # có chỗ ngắt tử tế thì dùng, không thì đành cắt cứng
        cut = cut[:khoang]
    else:
        cut = cut[:gioi_han]
    return cut.rstrip(" ,.;:-") + "…"


def title_from_message(msg: str, gioi_han: int = TITLE_MAX) -> str:
    """Câu hỏi đầu của user -> tên hội thoại ngắn, THEO NỘI DUNG.

    Vì sao có hàm này: trước đây title = 48 ký tự đầu của tin nhắn thô. Mà khi user đính kèm
    file, dashboard chèn sẵn một khối hướng dẫn dài trước câu hỏi, nên MỌI hội thoại có file
    đều mang đúng một cái tên "[File đính kèm để ĐỌC (đườn…" - nhìn danh sách Lịch sử không
    phân biệt nổi cái nào là cái nào (đúng lỗi chủ repo báo 2026-07-31).

    Thứ tự ưu tiên: câu user THỰC SỰ gõ > tên file đính kèm > chịu thua trả rỗng.
    """
    raw = msg or ""
    # Bóc LẶP và bóc CẢ HAI loại khối: ghim đi trước đính kèm nên chúng lồng nhau được, mà
    # bóc đúng một lần thì tên hội thoại vẫn là chữ máy của khối còn lại.
    #
    # Giữ lại khối đính kèm vừa bóc ngay TẠI ĐÂY thay vì tìm lại trong `raw` ở dưới: cả hai
    # mẫu đều neo `^`, nên khi khối ghim đứng trước thì tìm lại trong `raw` luôn trượt - và
    # trượt lặng lẽ, hậu quả là hội thoại "chỉ đính kèm file" mất tên thay vì mang tên file.
    con_lai, khoi_dk = raw, ""
    for _ in range(4):
        truoc = con_lai
        con_lai = _KHOI_GHIM.sub("", con_lai, count=1)
        con_lai = _KHOI_NGU_CANH_UI.sub("", con_lai, count=1)
        con_lai = _KHOI_LENH_HE_THONG.sub("", con_lai, count=1)
        con_lai = _KHOI_GATE.sub("", con_lai, count=1)
        m_dk = _KHOI_DINH_KEM.match(con_lai)
        if m_dk:
            khoi_dk = m_dk.group(0)
            con_lai = con_lai[m_dk.end():]
        if con_lai == truoc:
            break
    co_dinh_kem = bool(khoi_dk)

    tho = con_lai.replace(_CAU_TU_DIEN, " ").strip()
    if tho.strip():
        # Ngắt ý TRƯỚC khi gộp khoảng trắng, nếu không thì xuống dòng biến mất và tin nhiều
        # dòng dính thành một chuỗi dài. Ngắt ở xuống dòng hoặc dấu kết câu; KHÔNG ngắt ở dấu
        # chấm - tiếng Việt chấm nhiều, ngắt ở đó thì "Chào em. Doanh thu?" chỉ còn "Chào em".
        y_dau = " ".join(re.split(r"\n+|(?<=[?!。])\s+", tho, maxsplit=1)[0].split())
        ca_bai = " ".join(tho.split())
        if ca_bai:
            # Ý đầu quá cụt (dưới 8 ký tự) thì nó không nói lên chủ đề - lấy cả bài rồi cắt.
            return _cat_gon(y_dau if 8 <= len(y_dau) else ca_bai, gioi_han)

    # Chỉ đính kèm, không gõ chữ nào -> tên file còn nói được nhiều hơn khối hướng dẫn.
    if co_dinh_kem:
        duong_dan = _DONG_FILE.findall(khoi_dk)
        # rstrip("]"): dạng có Sources= đóng khối NGAY sau đường dẫn cuối ("- /tmp/a.png]"),
        # không bóc thì tên file dính dấu ngoặc.
        ten = [re.split(r"[/\\]", p.rstrip("]").rstrip("/\\"))[-1] for p in duong_dan]
        ten = [t for t in ten if t]
        if ten:
            return _cat_gon(ten[0] if len(ten) == 1 else f"{ten[0]} +{len(ten) - 1} file", gioi_han)
        return "File đính kèm"
    return ""


# Trần hướng dẫn của một project. Khối này ghép vào system prompt của MỌI lượt chat trong
# project đó, y như CLAUDE.md và MEMORY.md - nên nó là chi phí LẶP LẠI, không phải chi phí một
# lần. 4000 ký tự đủ cho một bản brief tông giọng/màu sắc/luật riêng, và đủ hẹp để một project
# không âm thầm nuốt ngân sách token của mọi câu hỏi trong đó.
PROJECT_INSTRUCTIONS_MAX = 4000

# What Javis learnt about a project (2026-11-13). A note is ONE short line, never a document: the block built from
# these rows rides on every chat turn of the project, so the caps below are the price list of that block.
PROJECT_NOTE_KINDS = ("fact", "decision", "term")
PROJECT_NOTE_SOURCES = ("javis", "owner")
PROJECT_NOTE_MAX = 300          # characters of one note
PROJECT_NOTES_CAP = 60          # notes kept per project; past it the oldest note Javis wrote itself makes room
PROJECT_ASSET_NOTE_MAX = 200    # characters of the description of one file or link


def project_note_norm(text: str) -> str:
    """Comparison form of a note: case, accents and punctuation do not make two notes different."""
    import unicodedata
    t = unicodedata.normalize("NFD", str(text or "").lower()).replace("đ", "d")
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t)).strip()


def _one_line(text: str, limit: int) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit].rstrip()

# Trần số tài liệu/link người dùng gắn tay vào MỘT cuộc trò chuyện. Cùng loại chi phí như trên
# (khối này cũng ghép vào system prompt mỗi lượt của cuộc đó), nhưng để rộng hơn vì đây là
# danh sách TÊN chứ không phải nội dung: phần nạp nội dung đã có trần riêng ở tầng prompt.
# Có trần là để một cuộc chat kéo dài cả tháng không âm thầm tích thành vài trăm dòng.
SESSION_ASSETS_MAX = 50

# Tên icon Lucide: chữ thường, số và gạch nối (vd "message-circle"). Cột `projects.icon` lưu
# TÊN icon chứ không phải ký tự emoji: icon Lucide tự đổi màu theo tông sáng/tối và vẽ giống
# nhau trên mọi máy.
#
# CHỈ project mới có icon. Hội thoại thì không: hàng nào trong danh sách cũng là một cuộc trò
# chuyện nên icon ở đó không phân loại được gì, chỉ thêm một nút phải bấm. Icon để PHÂN LOẠI
# thuộc về Project, nơi mỗi nhóm thật sự là một thứ khác nhau.
_ICON_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def _sach_icon(icon: Optional[str]) -> Optional[str]:
    """Chuẩn hoá tên icon; rỗng hoặc sai khuôn -> None (tức là GỠ icon).

    Không cần biết bộ icon hiện có những tên nào: dashboard chỉ đưa ra tên có thật, còn tên
    lạ (bộ icon đổi giữa hai phiên bản, hay ai đó sửa tay DB) thì phía hiển thị đã tự bỏ qua.
    Việc của hàm này là chặn dạng RÁC lọt vào cột - nhất là chuỗi dài hay ký tự lạ.
    """
    v = (icon or "").strip().lower()
    return v if _ICON_RE.match(v) else None


# The column holding a chat's Antigravity conversation (agy --conversation, 2026-11-24). It is Gemini CLI's old
# column: see the comment on `gemini_session_id` in the schema for why it is not a new one.
AGY_THREAD_COLUMN = "gemini_session_id"


# Pattern of the combining marks dropped when folding text for a search (SessionStore.fold_text), built on first use.
_MARKS: Optional["re.Pattern"] = None
# The combining marks of written Vietnamese: grave, acute, tilde, hook above, dot below, circumflex, breve, horn.
_VI_MARKS = ("\u0300", "\u0301", "\u0303", "\u0309", "\u0323", "\u0302", "\u0306", "\u031b")

# Threads that get a read connection of their own (see SessionStore._read_conn). Each holds two open files.
MAX_READERS = 16


class SessionStore:
    """Kho hội thoại SQLite thread-safe (1 connection + app-lock, WAL)."""

    _WRITE_MAX_RETRIES = 12
    _RETRY_MIN_S = 0.020
    _RETRY_MAX_S = 0.150

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._fts_enabled = False
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # 0.140.0: kho có từ trước thì chụp một bản trước khi thêm cột người gửi (khôi phục khi hạ phiên bản).
        team_migration.snapshot_once(self.db_path, "messages", "author_kind")
        team_migration.snapshot_before_table(self.db_path, "messages", "dm_reactions", DM_REACTION_SNAPSHOT_SUFFIX)

        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,   # truy cập từ threadpool worker của FastAPI
            timeout=1.0,               # ngắn; tự retry với jitter
            isolation_level=None,      # tự quản BEGIN/COMMIT
        )
        self._conn.row_factory = sqlite3.Row
        self._apply_wal()
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._init_schema()
        # Reads get their own connection per thread once the file is in WAL mode (see _read).
        self._wal = self._journal_is_wal()
        self._rlocal = threading.local()
        # Weak: a reader belongs to its thread and goes (closed by the GC) when the thread ends. A strong list here
        # leaked one open file per short-lived thread.
        self._rconns: "weakref.WeakSet[_ReaderConn]" = weakref.WeakSet()
        self._rconns_lock = threading.Lock()
        self._nreaders = 0          # readers open now, at most MAX_READERS
        self._closed = False

    # ── connection setup ──

    def _apply_wal(self) -> None:
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
            sqlite_tune.normal_if_wal(self._conn)   # 2026-11-10: no fsync per message, see sqlite_tune.py
        except sqlite3.OperationalError:
            try:
                self._conn.execute("PRAGMA journal_mode=DELETE")
            except sqlite3.OperationalError:
                pass

    def _probe_fts5(self) -> bool:
        try:
            self._conn.execute("CREATE VIRTUAL TABLE temp._fts5_probe USING fts5(x)")
            self._conn.execute("DROP TABLE temp._fts5_probe")
            return True
        except sqlite3.OperationalError:
            return False

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)
            subscription_context_store.migrate(self._conn)
            # Migration cột mới cho DB cũ (CREATE IF NOT EXISTS không tự thêm cột)
            cols = {r[1] for r in self._conn.execute("PRAGMA table_info(sessions)").fetchall()}
            for name, ddl in (("codex_thread_id", "TEXT"),
                              ("compact_summary", "TEXT"),
                              ("compact_count", "INTEGER NOT NULL DEFAULT 0"),
                              ("channel", "TEXT NOT NULL DEFAULT 'web'"),
                              # Token VÀO của lượt gần nhất. Engine gói thuê bao (Claude Code,
                              # Codex) tự quản mạch hội thoại của chúng, nên Javis không nhìn
                              # thấy thread phình tới đâu - trừ chính con số này. Nó là dấu
                              # hiệu DUY NHẤT để biết khi nào phải bắt đầu mạch mới.
                              ("last_input_tokens", "INTEGER NOT NULL DEFAULT 0"),
                              # msg_count tại lần xoay mạch gần nhất. Có để chống XOAY LIÊN
                              # TỤC: token vào của engine thuê bao phần lớn đến từ vòng lặp
                              # agentic bên trong nó, không phải từ độ dài mạch. Nếu một lượt
                              # nặng sinh ra bởi vòng lặp chứ không bởi mạch dài, xoay xong
                              # lượt sau vẫn nặng, và không có mốc này thì Javis xoay mãi -
                              # phá mạch hội thoại mỗi lượt mà chẳng tiết kiệm được gì.
                              ("thread_rotated_msg", "INTEGER NOT NULL DEFAULT 0"),
                              # Ghim hội thoại lên đầu danh sách. Cuộc dùng đi dùng lại không
                              # bị trôi xuống dưới theo thời gian nữa.
                              ("pinned", "INTEGER NOT NULL DEFAULT 0"),
                              # Project (nhóm) đang chứa hội thoại. NULL = chưa xếp vào đâu.
                              ("project_id", "TEXT"),
                              # Mạch native của Gemini CLI (UUID). Cùng vai với codex_thread_id
                              # nhưng phải là cột RIÊNG: đổi bộ não giữa chừng mà dùng chung một
                              # cột là lượt sau đưa UUID của engine này cho engine kia resume.
                              # Since 2026-11-24 it holds Antigravity's conversation id instead
                              # (AGY_THREAD_COLUMN): Gemini CLI left in 0.50.0, and a NEW column
                              # would be refused by the improvement trials' schema check, whose
                              # column list is pinned by the native qualification evidence.
                              ("gemini_session_id", "TEXT"),
                              # Mạch native của Grok Build CLI. Cột RIÊNG, cùng lý do như
                              # gemini_session_id ngay trên: đổi bộ não giữa chừng mà dùng
                              # chung một cột là lượt sau đưa id của engine này cho engine kia
                              # resume, và nó nối vào một mạch không tồn tại rồi hỏng câm.
                              ("grok_session_id", "TEXT"),
                              # Luồng của engine ChatGPT Web, đã gỡ ở 0.64.20. Cột VẪN khai
                              # báo để DB cũ và DB mới cùng một hình dạng; không ai đọc ghi
                              # nó nữa. Xoá cột SQLite là phải dựng lại cả bảng, không đáng.
                              ("web_thread_id", "TEXT"),
                              # Model GHIM RIÊNG của phiên. Hai nguồn ghi: user đổi model ngay
                              # trong phiên, và từ 0.35.5 server tự ĐÓNG DẤU model đang chạy ở
                              # lượt dashboard đầu tiên - nên đổi mặc định chung không bao giờ
                              # đổi ngược cuộc đang dở. KHÔNG tái dùng cột engine/model sẵn có:
                              # hai cột đó là NHẬT KÝ lượt cuối, bị get_or_create ghi đè mỗi
                              # lượt. NULL/rỗng = phiên chưa có lượt dashboard nào (hoặc phiên
                              # Telegram) → theo mặc định chung ở settings.json.
                              ("pinned_provider", "TEXT"),
                              ("pinned_model", "TEXT")):
                if name not in cols:
                    self._conn.execute(f"ALTER TABLE sessions ADD COLUMN {name} {ddl}")
            # Index cho cột vừa thêm phải chạy SAU vòng ALTER: DB cũ chưa có cột thì CREATE
            # INDEX ở _SCHEMA_SQL sẽ ném "no such column" và huỷ cả lượt khởi tạo schema.
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_project "
                "ON sessions(project_id, updated_at DESC)")
            # Performance (2026-12-14): the history column reads ONE page whatever the size of the store. A history is
            # a handful of (brain, channel) pairs; this index hands each pair's chats newest first (read backwards:
            # updated_at then rowid, the list's own order), so a page stops after the rows it shows. Pinned chats sit
            # above the dated ones; their own small index finds them without walking the rest (_list_sessions).
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_scope "
                "ON sessions(brain, channel, archived, updated_at)")
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_pinned ON sessions(brain, channel) WHERE pinned = 1")
            # The chats-per-project counts of the project picker (list_projects) are answered from this index alone.
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_project_count ON sessions(project_id, channel, archived)")
            # Nhóm chat team (spec 2026-10-13 mục 5.3): tin có người gửi. Mọi cột cho phép null, nên mã cũ và chat thường
            # không đổi; chỉ phiên kênh `team:` ghi chúng. `client_msg_id` duy nhất trong phiên chống gửi trùng.
            cols_m = {r[1] for r in self._conn.execute("PRAGMA table_info(messages)").fetchall()}
            for name, ddl in (("author_kind", "TEXT"), ("author_ref", "TEXT"), ("client_msg_id", "TEXT"),
                              ("reply_to", "INTEGER"), ("task_id", "TEXT"), ("step_id", "TEXT"),
                              ("meta_json", "TEXT"), ("visual_content", "TEXT")):
                if name not in cols_m:
                    self._conn.execute(f"ALTER TABLE messages ADD COLUMN {name} {ddl}")
            self._conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_client "
                "ON messages(session_id, client_msg_id) WHERE client_msg_id IS NOT NULL")
            # Lịch sử dài của nhóm (T4, 0.170.0): sổ quyết định ghim và "tin mới nhất của agent X" là truy vấn theo chỉ
            # mục, không quét cả phiên nhóm hàng nghìn tin mỗi lượt. Chỉ mục từng phần: chat thường (author_ref NULL,
            # không có quyết định ghim) không vào chỉ mục. Chỉ thêm chỉ mục, bản cũ bỏ qua.
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_team_author "
                "ON messages(session_id, author_ref, id) WHERE author_ref IS NOT NULL")
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_team_decision "
                f"ON messages(session_id, id) WHERE meta_json LIKE '{TEAM_DECISION_LIKE}'")
            # 2026-12-14: the messages of one team job (the job's detail, the chat filtered to a job) by a seek.
            # Without it they were found by reading the whole team chat. Partial: only messages tied to a job.
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_team_task "
                "ON messages(session_id, task_id, id) WHERE task_id IS NOT NULL")
            # Hướng dẫn riêng của project, ghép vào system prompt mỗi lượt chat trong đó.
            cols_p = {r[1] for r in self._conn.execute(
                "PRAGMA table_info(projects)").fetchall()}
            for name, ddl in (("instructions", "TEXT"),
                              ("pinned", "INTEGER NOT NULL DEFAULT 0")):
                if name not in cols_p:
                    self._conn.execute(
                        f"ALTER TABLE projects ADD COLUMN {name} {ddl}")
            self._conn.executescript(_DM_REACTION_SQL)
            self._conn.executescript(_MSG_PIN_SQL)
            self._conn.executescript(_ORDER_SQL)
            self._conn.executescript(_PROJECT_LEARN_SQL)
            self._conn.executescript(_PROJECT_REPOS_SQL)
            had_read = self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'session_read'").fetchone()
            self._conn.executescript(_READ_SQL)
            self._conn.executescript(_USERS_SQL)
            # Before 2026-12-31 such a chat could be stored in an account's name (NOBODYS_CHAT, CORE_CHAT), which would
            # now hide it from the owner.
            for like in [p + "%" for p in NOBODYS_CHAT] + [CORE_CHAT]:
                self._conn.execute("DELETE FROM session_users WHERE session_id IN (SELECT su.session_id "
                                   "FROM session_users su JOIN sessions s ON s.id = su.session_id "
                                   "WHERE s.channel LIKE ?)", (like,))
            self._conn.executescript(_PREFS_SQL)
            import cloud_store
            self._conn.executescript(cloud_store.SCHEMA)
            cloud_store.remember_pool_sessions(self._conn)
            if not had_read:
                # Chats from before the upgrade count as read, so the history does not light up all at once.
                self._conn.execute("INSERT OR IGNORE INTO session_read(session_id, read_at) "
                                   "SELECT id, COALESCE(updated_at, 0) FROM sessions")
            self._install_unread_set()
            if self._probe_fts5():
                try:
                    self._conn.executescript(_FTS_SQL)
                    self._fts_enabled = True
                except sqlite3.OperationalError:
                    self._fts_enabled = False

    def _install_unread_set(self) -> None:
        """`session_unread` and its triggers (see UNREAD_SQL). Called with the lock held, after `session_read` exists.

        The set is filled once, when the table is new or the rule changed (the stored trigger text differs): one
        pass over the chats with the old per-chat probe, the cost of a single history load before this change.
        Every later start only compares the trigger text."""
        c = self._conn
        want = _unread_triggers()
        self.unread_set_rebuilt = False
        c.execute("BEGIN IMMEDIATE")
        try:
            have = {r[0]: r[1] for r in c.execute(
                "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'session!_unread!_%' ESCAPE '!'")}
            cols = {r[1] for r in c.execute("PRAGMA table_info(session_unread)").fetchall()}
            if cols != _UNREAD_COLUMNS or have != want:
                for name in have:
                    c.execute(f"DROP TRIGGER IF EXISTS {name}")
                c.execute("DROP TABLE IF EXISTS session_unread")
                c.execute(_UNREAD_TABLE_SQL)
                c.execute("CREATE INDEX idx_session_unread_scope ON session_unread(brain, channel)")
                for sql in want.values():
                    c.execute(sql)
                c.execute(f"{_UNREAD_FILL_SQL} WHERE {UNREAD_RULE_SQL}")
                self.unread_set_rebuilt = True
            c.execute("COMMIT")
        except BaseException:
            try:
                c.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise

    # ── write executor (BEGIN IMMEDIATE + jitter retry, hermes_state.py:1055) ──

    def _write(self, fn):
        last_err: Optional[Exception] = None
        for attempt in range(self._WRITE_MAX_RETRIES):
            try:
                with self._lock:
                    self._conn.execute("BEGIN IMMEDIATE")
                    try:
                        result = fn(self._conn)
                        self._conn.commit()
                        return result
                    except BaseException:
                        try:
                            self._conn.rollback()
                        except Exception:
                            pass
                        raise
            except sqlite3.OperationalError as exc:
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < self._WRITE_MAX_RETRIES - 1:
                    last_err = exc
                    time.sleep(random.uniform(self._RETRY_MIN_S, self._RETRY_MAX_S))
                    continue
                raise
        raise last_err or sqlite3.OperationalError("database is locked after retries")

    def _journal_is_wal(self) -> bool:
        try:
            row = self._conn.execute("PRAGMA journal_mode").fetchone()
            return bool(row) and str(row[0]).lower() == "wal" and str(self.db_path) != ":memory:"
        except sqlite3.Error:
            return False

    def _read_conn(self) -> Optional[sqlite3.Connection]:
        """This thread's read-only connection, or None to fall back to the shared one.

        Performance (2026-11-05): reads used to share the single write connection and its lock, so opening a chat
        queued behind every in-flight write (a turn saving its answer, a bot logging a message) and behind
        every other read (a search, the history list). Measured with two writers and one search running:
        opening a 30-message chat went from about 3 ms to about 45 ms at the SQLite layer alone. In WAL mode
        readers never block writers nor each other, so each thread keeps its own reader and only writes
        take the lock. DELETE journal mode (some network disks) keeps the old shared path: there a reader
        can collide with a writer's exclusive lock."""
        if not self._wal or self._closed:
            return None
        c = getattr(self._rlocal, "conn", None)
        if c is not None:
            return c
        # Issue #2512 (2026-12-17): one reader per thread meant one open conversations.db (plus its -wal) per thread
        # that ever read: about 90 on a macOS server whose launchd limit is 256 files, which then failed other reads
        # with EMFILE. At most MAX_READERS threads get their own reader; the rest read through the shared connection.
        with self._rconns_lock:
            if self._nreaders >= MAX_READERS:
                return None
            self._nreaders += 1
        try:
            c = sqlite3.connect(str(self.db_path), check_same_thread=False, timeout=5.0, isolation_level=None,
                                factory=_ReaderConn)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA query_only=ON")
        except sqlite3.Error:
            self._reader_gone()
            return None
        self._rlocal.conn = c
        # A sqlite3 connection sits in a reference cycle (its statement cache refers back to it), so a dead thread's
        # reader stayed open until the garbage collector ran. The keeper has no cycle: it goes, and closes the
        # reader, the moment the thread ends.
        self._rlocal.keeper = _ReaderKeeper(self, c)
        with self._rconns_lock:
            self._rconns.add(c)
        return c

    def _reader_gone(self) -> None:
        with self._rconns_lock:
            self._nreaders = max(0, self._nreaders - 1)

    def _read(self, sql: str, params: tuple = ()) -> List[sqlite3.Row]:
        rc = self._read_conn()
        if rc is not None:
            try:
                return rc.execute(sql, params).fetchall()
            except sqlite3.OperationalError as exc:
                # A schema change made by the writer (a migration adding a column) can leave this reader with a
                # stale statement cache; the shared connection below always sees the current schema.
                if "locked" not in str(exc).lower() and "busy" not in str(exc).lower() \
                        and "no such" not in str(exc).lower():
                    raise
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    # ── sessions ──

    def create_session(self, brain: str = "brain", engine: Optional[str] = None,
                        model: Optional[str] = None, title: Optional[str] = None,
                        session_id: Optional[str] = None,
                        cli_session_id: Optional[str] = None,
                        codex_thread_id: Optional[str] = None,
                        channel: str = "web", user_id: Optional[str] = None) -> str:
        """`user_id` is the account the chat belongs to; left out, it is whoever is acting now (identity.py), except a
        chatbot's chat with a customer, a team chat and a Javis Core chat (_not_an_accounts)."""
        sid = session_id or uuid.uuid4().hex
        now = time.time()
        if user_id is None and _not_an_accounts(channel):
            user_id = identity.OWNER_ID
        owner_of_chat = identity.creator(user_id)

        def _do(conn):
            conn.execute(
                """INSERT INTO sessions
                   (id, title, brain, engine, model, channel, cli_session_id, codex_thread_id,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO NOTHING""",
                (sid, title, brain, engine, model, channel or "web", cli_session_id,
                 codex_thread_id, now, now),
            )
            if owner_of_chat:
                # Only when this call made the chat: an existing chat keeps the account it has.
                if conn.execute("SELECT changes()").fetchone()[0]:
                    conn.execute("INSERT OR IGNORE INTO session_users (session_id, user_id) VALUES (?, ?)",
                                 (sid, owner_of_chat))
        self._write(_do)
        return sid

    def session_user(self, session_id: str) -> str:
        """The account a chat belongs to: the owner unless it was made by another account."""
        rows = self._read("SELECT user_id FROM session_users WHERE session_id = ?", (str(session_id or ""),))
        return identity.created_by(rows[0][0] if rows else "")

    def give_to_owner(self, session_id: str) -> None:
        """Make a chat the owner's own. For a chat of the system that carries an account's name by mistake
        (javis_core.default_session), never for a chat the person wrote."""
        self._write(lambda conn: conn.execute("DELETE FROM session_users WHERE session_id = ?", (str(session_id or ""),)))

    def owner_chats(self, ids) -> Dict[str, Dict[str, Any]]:
        """{id: {title, channel, brain}} of those `ids` that are the owner's own chats and still exist (the usage table). Chats of
        other accounts, of chatbots with customers and the engine threads of a team are not in it."""
        ids = [str(i) for i in ids][:200]
        if not ids:
            return {}
        rows = self._read(
            "SELECT s.id, s.title, s.channel, s.brain FROM sessions s LEFT JOIN session_users su ON su.session_id = s.id "
            f"WHERE su.session_id IS NULL AND s.id IN ({','.join('?' * len(ids))})", ids)
        return {r[0]: {"title": r[1] or "", "channel": r[2] or "", "brain": r[3] or ""} for r in rows
                if not str(r[2] or "").startswith(KENH_BOT + KENH_TEAM)}

    def session_ids_of_user(self, user_id: str) -> list:
        """Chats that belong to an account other than the owner. The owner's chats are the ones without a row."""
        uid = identity.creator(user_id)
        if not uid:
            return []
        return [r[0] for r in self._read("SELECT session_id FROM session_users WHERE user_id = ?", (uid,))]

    def user_sessions_page(self, user_id: str, *, brain: Any = None, limit: int = 30,
                           before: Optional[Tuple[float, str]] = None, channel: str = "",
                           without: Any = (), also: str = "") -> Dict[str, Any]:
        """One page of the chats of an account other than the owner, newest first (member history, 2026-12-17):
        {"sessions": [...], "has_more": bool}. Only rows of `session_users` naming exactly this account, so the owner's
        chats (no row), another account's and a removed account's (`removed-...`) never show. `brain` narrows to one
        brain (a string or the list of its spellings, `loc_brain`). `before` is the (updated_at, id) of the last row
        of the previous page. The owner (or a malformed id) gets nothing: the owner's history is list_sessions.
        `channel` keeps one channel (its chats with one partner), `without` leaves channels out (2026-12-31).
        `also`: a second id whose chats go in the same list, each marked `also` (a view's test chats, account_view.lane)."""
        uid, more = identity.creator(user_id), identity.creator(also) if also else ""
        if not uid:
            return {"sessions": [], "has_more": False}
        limit = max(1, min(int(limit or 30), 200))
        where, params = ["su.user_id IN (?, ?)" if more else "su.user_id = ?"], [uid, more] if more else [uid]
        if channel:
            where.append("s.channel = ?")
            params.append(str(channel))
        without = [str(c) for c in (without or ()) if c][:500]
        if without:
            where.append("COALESCE(s.channel, '') NOT IN (" + ",".join("?" * len(without)) + ")")
            params += without
        bsql, bparams = loc_brain(brain)
        if bsql:
            where.append(bsql)
            params += bparams
        if before is not None:
            where.append("(s.updated_at < ? OR (s.updated_at = ? AND s.id < ?))")
            params += [float(before[0]), float(before[0]), str(before[1])]
        rows = self._read(
            "SELECT s.id, s.title, s.brain, s.channel, s.created_at, s.updated_at, s.msg_count, s.archived, s.rowid AS _rid, "
            "su.user_id AS _whose FROM session_users su JOIN sessions s ON s.id = su.session_id WHERE " + " AND ".join(where) +
            " ORDER BY s.updated_at DESC, s.id DESC LIMIT ?", (*params, limit + 1))
        has_more = len(rows) > limit
        theirs = {r["id"] for r in rows if more and r["_whose"] == more}
        out = [{**{k: v for k, v in d.items() if k not in ("unread", "archived", "_whose")},
                **({"also": True} if d["id"] in theirs else {})} for d in self._hydrate(rows[:limit])]
        return {"sessions": out, "has_more": has_more}

    def user_chats_naming(self, user_id: str, text: str) -> List[str]:
        """The ids of the chats of an account, other than the owner, with a message that holds `text` as it is."""
        uid = identity.creator(user_id)
        if not uid or not text:
            return []
        return [r[0] for r in self._read(
            "SELECT DISTINCT m.session_id FROM session_users su JOIN messages m ON m.session_id = su.session_id "
            "WHERE su.user_id = ? AND instr(m.content, ?) > 0", (uid, str(text)))]

    def user_unread(self, user_id: str, *, brain: Any = None, prefix: str = "", skip: Any = None,
                    cap: int = 99) -> Dict[str, Dict[str, Any]]:
        """The chats of one account whose channel starts with `prefix`: {channel: {"last_at": time of its newest chat with
        a message, "n": unread replies (at most `cap`), "ids": the chats that hold them, "chats": every chat id}}
        (2026-12-31, the Partners page of an account). A chat counts only from its first read mark on (mark_read, sent
        when the account opens it): one never opened since marks exist reads as read. `skip`: chats not counted (running,
        or open on screen). `session_unread` stays the owner's: its rule leaves these channels out."""
        uid = identity.creator(user_id)
        if not uid:
            return {}
        where, params = ["su.user_id = ?"], [uid]
        if prefix:
            where.append("substr(s.channel, 1, ?) = ?")
            params += [len(prefix), prefix]
        bsql, bparams = loc_brain(brain)
        if bsql:
            where.append(bsql)
            params += bparams
        rows = self._read(
            "SELECT s.id, s.channel, s.updated_at, s.msg_count, r.read_at, CASE WHEN r.read_at IS NULL THEN 0 ELSE "
            "(SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id AND m.role = 'assistant' AND m.ts > r.read_at) "
            "END AS fresh FROM session_users su JOIN sessions s ON s.id = su.session_id "
            "LEFT JOIN session_read r ON r.session_id = s.id WHERE " + " AND ".join(where), tuple(params))
        left_out, out = {str(x) for x in (skip or ())}, {}
        for r in rows:
            got = out.setdefault(str(r["channel"] or ""), {"last_at": 0.0, "n": 0, "ids": [], "chats": []})
            got["chats"].append(r["id"])
            if r["msg_count"]:
                got["last_at"] = max(got["last_at"], float(r["updated_at"] or 0))
            if r["fresh"] and r["id"] not in left_out:
                got["n"] = min(max(1, int(cap)), got["n"] + int(r["fresh"]))
                got["ids"].append(r["id"])
        return out

    def detach_user(self, user_id: str, to: str) -> int:
        """An account was removed (accounts.remove): its chats move to `to`, an id no account can ever take, so a later
        account with the same sign-in name does not inherit them, and they never read as the owner's (a chat without a
        row is the owner's). Returns how many chats moved."""
        uid, dest = identity.creator(user_id), identity.clean_user_id(to)
        if not uid or not dest:
            return 0
        return self._write(lambda conn: conn.execute("UPDATE session_users SET user_id = ? WHERE user_id = ?",
                                                     (dest, uid)).rowcount or 0)

    def get_or_create(self, session_id: Optional[str], *, brain: str,
                      engine: str, model: Optional[str]) -> str:
        """Resume phiên cũ hoặc tạo mới. Trả về conv id.
        Backward compatible: session_id None/không tồn tại -> tạo phiên mới."""
        if session_id:
            if self.get_session(session_id):
                self._write(lambda c: c.execute(
                    "UPDATE sessions SET engine=?, model=?, updated_at=? WHERE id=?",
                    (engine, model, time.time(), session_id),
                ))
                return session_id
        return self.create_session(brain=brain, engine=engine, model=model,
                                   session_id=session_id)

    def append_message(self, session_id: str, role: str, content: Optional[str],
                       tool_calls: Any = None, report: Optional[Dict[str, str]] = None,
                       client_msg_id: Optional[str] = None, *, visual_content: Optional[str] = None) -> int:
        """`report` (Resonance M4): {"key", "goal_id"} của tin báo cáo do host gửi. Biên nhận ghi trong CÙNG giao dịch
        với tin, nên không có trạng thái "tin đã lưu mà chưa có biên nhận" hay ngược lại.

        `client_msg_id`: the id the dashboard gave a typed message, so a resend after a dropped socket is recognised
        (message_by_client_id) instead of running the turn twice. Unique per session (idx_messages_client)."""
        tc_json = json.dumps(tool_calls, ensure_ascii=False) if tool_calls else None
        stored = content if (content is None or isinstance(content, str)) \
            else json.dumps(content, ensure_ascii=False)
        now = time.time()

        return self._write(lambda conn: self._insert_message(
            conn, session_id, role, stored, now, tc_json, report, client_msg_id, visual_content))

    @staticmethod
    def _insert_message(conn, session_id, role, stored, now, tc_json=None, report=None,
                        client_msg_id=None, visual_content=None):
        """Share one transaction with a durable turn reservation when required."""
        cur = conn.execute(
            "INSERT INTO messages (session_id, role, content, ts, tool_calls_json, client_msg_id, visual_content) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, role, stored, now, tc_json, client_msg_id or None, visual_content),
        )
        # 2026-11-09: a new message from a person brings an archived chat back to the list (like a mail reply).
        # Javis's own replies and background reports do not: a report into an archived chat stays out of sight.
        conn.execute(
            "UPDATE sessions SET msg_count = msg_count + 1, updated_at = ?, "
            "archived = CASE WHEN ? THEN 0 ELSE archived END WHERE id = ?",
            (now, 1 if role == "user" else 0, session_id),
        )
        if report and report.get("key") and report.get("goal_id"):
            conn.execute(
                "INSERT OR IGNORE INTO report_receipts (session_id, report_key, goal_id, message_id) "
                "VALUES (?, ?, ?, ?)",
                (session_id, str(report["key"]), str(report["goal_id"]), cur.lastrowid),
            )
        return cur.lastrowid

    # ───────────── nhóm chat team (spec 2026-10-13 mục 5.3) ─────────────

    def append_team_message(self, session_id: str, role: str, content: str, *, author_kind: str,
                            author_ref: str = "", client_msg_id: Optional[str] = None, reply_to: Optional[int] = None,
                            task_id: Optional[str] = None, step_id: Optional[str] = None,
                            meta: Optional[Dict[str, Any]] = None, ts: Optional[float] = None) -> Tuple[int, bool]:
        """Ghi MỘT tin của phiên nhóm kèm người gửi. Trả (mã tin, có tạo mới không). Cùng `client_msg_id` trong cùng
        phiên (gửi lại sau rớt mạng, bấm hai lần) trả đúng tin cũ và không tạo dòng mới: không thêm việc, không thêm lượt.

        G1 (2026-12-17): `author_kind="member"` is a signed-in person who is not the owner, `author_ref` their account
        id; anything else there is refused. A resend whose `client_msg_id` names a message of another author is refused
        too (ValueError), so one person cannot claim or replay another's message.

        `ts` (2026-12-31): when the message was written, for a chat moved here from somewhere else. The chat itself is
        not marked as active now for such a message."""
        if author_kind not in TEAM_AUTHOR_KINDS:
            raise ValueError("author_kind không hợp lệ")
        if author_kind == "member":
            uid = identity.clean_user_id(author_ref)
            if not uid or uid != author_ref or uid == identity.OWNER_ID:
                raise ValueError("a member message needs the account id of a person who is not the owner")
        now = time.time()
        meta_json = json.dumps(meta, ensure_ascii=False) if meta else None

        def _do(conn):
            if client_msg_id:
                row = conn.execute("SELECT id, author_kind, author_ref FROM messages WHERE session_id=? "
                                   "AND client_msg_id=?", (session_id, client_msg_id)).fetchone()
                if row is not None:
                    if "member" in (author_kind, row[1]) and (row[1], row[2] or "") != (author_kind, author_ref or ""):
                        raise ValueError("client_msg_id belongs to a message of another author")
                    return int(row[0]), False
            cur = conn.execute(
                "INSERT INTO messages (session_id, role, content, ts, author_kind, author_ref, client_msg_id, "
                "reply_to, task_id, step_id, meta_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (session_id, role, content, now if ts is None else float(ts), author_kind, author_ref or "",
                 client_msg_id, reply_to, task_id, step_id, meta_json))
            conn.execute("UPDATE sessions SET msg_count = msg_count + 1, updated_at = MAX(updated_at, ?) WHERE id = ?",
                         (now if ts is None else float(ts), session_id))
            return int(cur.lastrowid), True
        return self._write(_do)

    @staticmethod
    def _team_msg(r: sqlite3.Row) -> Dict[str, Any]:
        d = dict(r)
        raw = d.pop("meta_json", None)
        try:
            d["meta"] = json.loads(raw) if raw else {}
        except Exception:
            d["meta"] = {}
        # T2: hash nội dung đã lưu (sau khi bỏ khối điều khiển) để giao diện gửi lại `seen_sha` khi thả reaction.
        d["content_sha"] = content_sha(d.get("content"))
        return d

    _TEAM_COLS = ("id, role, content, ts, author_kind, author_ref, client_msg_id, reply_to, task_id, step_id, "
                  "meta_json")

    def get_team_messages_page(self, session_id: str, limit: int = 30,
                               before: Optional[Tuple[float, int]] = None,
                               since_ts: Optional[float] = None) -> Dict[str, Any]:
        """Một khúc tin của phiên nhóm tính từ cuối lên, con trỏ (ts, id) như `get_messages_page`, kèm người gửi.

        `since_ts` (G1): only messages written at or after this time (a person reads a team from their join on)."""
        limit = max(1, min(int(limit), 200))
        sql = f"SELECT {self._TEAM_COLS} FROM messages WHERE session_id = ?"
        params: List[Any] = [session_id]
        if since_ts is not None:
            sql += " AND ts >= ?"
            params.append(float(since_ts))
        if before is not None:
            sql += " AND (ts < ? OR (ts = ? AND id < ?))"
            params += [float(before[0]), float(before[0]), int(before[1])]
        sql += " ORDER BY ts DESC, id DESC LIMIT ?"
        params.append(limit + 1)
        rows = self._read(sql, tuple(params))
        has_more = len(rows) > limit
        return {"messages": [self._team_msg(r) for r in reversed(rows[:limit])], "has_more": has_more}

    def team_messages_after(self, session_id: str, after_id: int, limit: int = 20,
                            people: bool = True) -> List[Dict[str, Any]]:
        """Tin của phiên nhóm có id lớn hơn `after_id` (tin mới kể từ lượt trước của một agent), xếp xuôi, tối đa `limit`
        tin GẦN NHẤT.

        `people=False` (G1): leave out the messages of signed-in people. Every read that feeds an agent or judge prompt
        asks this way: agent turns run with the owner's rights, so a person's words never reach them."""
        rows = self._read(f"SELECT {self._TEAM_COLS} FROM messages WHERE session_id = ? AND id > ? "
                          + ("" if people else _NOT_PEOPLE) + "ORDER BY id DESC LIMIT ?",
                          (session_id, int(after_id), max(1, int(limit))))
        return [self._team_msg(r) for r in reversed(rows)]

    def team_message(self, session_id: str, message_id: int) -> Optional[Dict[str, Any]]:
        rows = self._read(f"SELECT {self._TEAM_COLS} FROM messages WHERE session_id = ? AND id = ?",
                          (session_id, int(message_id)))
        return self._team_msg(rows[0]) if rows else None

    def team_messages_with_links(self, session_id: str, since_ts: float = 0, limit: int = 500) -> List[Dict[str, Any]]:
        """The newest messages of a team from `since_ts` on that hold a web address and were written by somebody (never
        a system line): [{"id", "ts", "content"}], newest first."""
        rows = self._read("SELECT id, ts, content FROM messages WHERE session_id = ? AND ts >= ? "
                          "AND author_kind IN ('owner', 'agent', 'member') AND content LIKE '%http%' "
                          "ORDER BY ts DESC, id DESC LIMIT ?",
                          (session_id, float(since_ts or 0), max(1, min(int(limit), 2000))))
        return [{"id": int(r[0]), "ts": r[1] or 0, "content": str(r[2] or "")} for r in rows]

    def team_unread_for(self, session_id: str, after_id: int, user_id: str, since_ts: float = 0,
                        cap: int = 99) -> Dict[str, int]:
        """Unread messages of a team for one signed-in person (G1): after their read cursor `after_id` and not before
        they joined (`since_ts`), their own messages left out, at most `cap`. `at`: how many of those name them (the
        `people` list of a person's message)."""
        uid = str(user_id or "")
        rows = self._read("SELECT meta_json FROM messages WHERE session_id = ? AND id > ? AND ts >= ? "
                          "AND NOT (COALESCE(author_kind, '') = 'member' AND author_ref = ?) " + _NOT_EVENT
                          + "ORDER BY id DESC LIMIT ?",
                          (session_id, int(after_id or 0), float(since_ts or 0), uid, max(1, int(cap))))
        at = 0
        for r in rows:
            try:
                meta = json.loads(r[0]) if r[0] else {}
            except Exception:
                meta = {}
            if isinstance(meta, dict) and uid in (meta.get("people") or []):
                at += 1
        return {"n": len(rows), "at": at}

    def team_last_message_id(self, session_id: str) -> int:
        rows = self._read("SELECT MAX(id) FROM messages WHERE session_id = ?", (session_id,))
        return int(rows[0][0] or 0) if rows else 0

    def team_unread(self, session_id: str, since_ts: float, cap: int = 99) -> Dict[str, int]:
        """Tin chưa đọc của phiên nhóm (0.197.0): tin của trợ lý và hệ thống sau `since_ts` (mốc chủ đọc lần cuối), tối đa
        `cap`. `at`: bao nhiêu tin trong đó gọi tên chủ (meta.asks_owner), để danh sách nhóm hiện dấu @."""
        rows = self._read("SELECT COUNT(*), COALESCE(SUM(CASE WHEN meta_json LIKE '%\"asks_owner\": true%' THEN 1 "
                          "ELSE 0 END), 0) FROM (SELECT meta_json FROM messages WHERE session_id = ? AND ts > ? "
                          "AND author_kind != 'owner' " + _NOT_EVENT + "ORDER BY ts DESC LIMIT ?)",
                          (session_id, float(since_ts or 0), max(1, int(cap))))
        return {"n": int(rows[0][0] or 0), "at": int(rows[0][1] or 0)} if rows else {"n": 0, "at": 0}

    def team_message_count(self, session_id: str, people: bool = True) -> int:
        """Số tin của một phiên nhóm (khối tóm tắt phần cũ, T4). `people=False`: without people's messages (G1)."""
        rows = self._read("SELECT COUNT(*) FROM messages WHERE session_id = ? " + ("" if people else _NOT_PEOPLE),
                          (session_id,))
        return int(rows[0][0] or 0) if rows else 0

    @staticmethod
    def fold_text(text: str) -> str:
        """Chữ để so khi tìm: bỏ dấu tiếng Việt (cả đ), không phân biệt hoa thường. "Việt" khớp "viet", "VIỆT"."""
        import unicodedata
        s = str(text or "")
        if s.isascii():      # nothing to decompose and no mark to drop
            return s.casefold()
        # 2026-12-14: the marks are dropped by one compiled pattern built once, instead of a Python loop asking the
        # category of every character. A search of a long team chat folds every message it walks. The pattern holds
        # the marks of the Basic Multilingual Plane only (one fast lookup table); a text with characters past it (an
        # emoji, a rare script) goes through the character loop as before, so the result is the same for any text.
        s = unicodedata.normalize("NFD", s)
        # 2026-12-14: Vietnamese first. Its eight marks (five tones, circumflex, breve, horn) and its đ go by plain
        # replaces, which run about ten times faster than the pattern; a text that is plain ASCII after that has no
        # mark left of any kind and is done. Any other text goes on through the pattern, which drops every mark.
        for mark in _VI_MARKS:
            if mark in s:
                s = s.replace(mark, "")
        s = s.replace("đ", "d").replace("Đ", "D")
        if s.isascii():
            return s.casefold()
        global _MARKS
        if _MARKS is None:
            _MARKS = re.compile("[" + "".join(
                chr(i) for i in range(0x10000) if unicodedata.category(chr(i)) == "Mn") + "]+")
        s = _MARKS.sub("", s)
        if len(s.encode("utf-16-le", "surrogatepass")) != 2 * len(s):
            s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
        return s.casefold()

    def team_search(self, session_id: str, query: str, limit: int = 50, scan_max: int = 20000,
                    batch: int = 2000) -> List[Dict[str, Any]]:
        """Tìm trong MỘT phiên nhóm (T4, spec mục 19): khớp mọi từ của câu tìm, không phân biệt hoa thường và dấu, mới
        nhất trước, tối đa `limit` kết quả. Lọc ở Python vì LIKE của SQLite chỉ bỏ hoa thường cho chữ ASCII.

        Đọc theo LÔ nhỏ (chỉ id và nội dung) từ mới về cũ, dừng khi đủ kết quả hay đã quét `scan_max` tin: mỗi lần đọc
        chỉ giữ khoá chung của kho phiên một chút, không chặn các phiên chat khác (review T4). Tin đầy đủ chỉ đọc cho
        những tin khớp."""
        words = [w for w in self.fold_text(query).split() if w]
        if not words:
            return []
        want = max(1, min(int(limit), 200))
        hits: List[int] = []
        cursor, scanned = None, 0
        # 2026-12-14: the walk follows the chat's own order, time then id (`get_team_messages_page`), which the index
        # on (session_id, ts) serves a batch at a time. Walking by id alone had no index to follow: every batch read
        # and sorted the whole chat, so a search with no match in a 100,000-message team took 15 s. Each message is
        # folded once, not once per word of the query.
        while len(hits) < want and scanned < scan_max:
            n = max(1, min(int(batch), int(scan_max) - scanned))
            if cursor is None:
                rows = self._read("SELECT id, content, ts FROM messages WHERE session_id = ? "
                                  "ORDER BY ts DESC, id DESC LIMIT ?", (session_id, n))
            else:
                rows = self._read("SELECT id, content, ts FROM messages WHERE session_id = ? "
                                  "AND (ts < ? OR (ts = ? AND id < ?)) ORDER BY ts DESC, id DESC LIMIT ?",
                                  (session_id, cursor[0], cursor[0], cursor[1], n))
            if not rows:
                break
            for r in rows:
                text = self.fold_text(r[1] or "")
                if all(w in text for w in words):
                    hits.append(int(r[0]))
                    if len(hits) >= want:
                        break
            scanned += len(rows)
            cursor = (float(rows[-1][2]), int(rows[-1][0]))
        return [m for m in (self.team_message(session_id, i) for i in hits) if m]

    def last_message_id_by(self, session_id: str, author_ref: str) -> int:
        """Mã tin mới nhất do `author_ref` (agent_key) viết trong phiên nhóm; 0 nếu chưa có. Khối ngữ cảnh nhóm lấy tin
        mới kể từ đây (spec 11.2)."""
        rows = self._read("SELECT MAX(id) FROM messages WHERE session_id = ? AND author_ref = ?",
                          (session_id, str(author_ref or "")))
        return int(rows[0][0] or 0) if rows else 0

    def team_messages_of_task(self, session_id: str, task_id: str, limit: int = 200) -> List[Dict[str, Any]]:
        """Tin của một việc nhóm (lọc khung chat theo việc, chi tiết việc; spec 7.7), cũ trước."""
        rows = self._read(f"SELECT {self._TEAM_COLS} FROM messages WHERE session_id = ? AND task_id = ? "
                          "ORDER BY id DESC LIMIT ?", (session_id, str(task_id), max(1, min(int(limit), 500))))
        return [self._team_msg(r) for r in reversed(rows)]

    def team_decisions(self, session_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Tin chủ nhóm ghim làm quyết định ("Sổ quyết định", spec 11.2), cũ trước, tối đa `limit` tin gần nhất.

        G1: never a person's message. Pinned decisions are instructions every agent turn follows, with the owner's
        rights, and the route refuses to pin one; this keeps any that slipped in out of the prompt too."""
        # Mẫu LIKE viết thẳng (không qua tham số) để SQLite dùng được chỉ mục từng phần `idx_messages_team_decision`.
        rows = self._read(f"SELECT {self._TEAM_COLS} FROM messages WHERE session_id = ? AND meta_json LIKE "
                          f"'{TEAM_DECISION_LIKE}' {_NOT_PEOPLE}ORDER BY id DESC LIMIT ?",
                          (session_id, max(1, int(limit))))
        return [m for m in (self._team_msg(r) for r in reversed(rows)) if m["meta"].get("decision") is True]

    def update_team_message_meta(self, session_id: str, message_id: int, patch: Dict[str, Any]) -> bool:
        """Gộp `patch` vào meta của một tin nhóm (vd. gắn nhãn "Kết quả việc" khi việc xong)."""
        def _do(conn):
            row = conn.execute("SELECT meta_json FROM messages WHERE session_id=? AND id=?",
                               (session_id, int(message_id))).fetchone()
            if row is None:
                return False
            try:
                meta = json.loads(row[0]) if row[0] else {}
            except Exception:
                meta = {}
            meta.update(patch or {})
            conn.execute("UPDATE messages SET meta_json=? WHERE session_id=? AND id=?",
                         (json.dumps(meta, ensure_ascii=False), session_id, int(message_id)))
            return True
        return self._write(_do)

    def take_down_team_message(self, session_id: str, message_id: int, by: str, name: str = "") -> bool:
        """Empty a team message for good (2026-12-31): its words and what it carried go, its place in the chat stays
        with who took it down and when. The search index follows through its own trigger. False when there is no such
        message, or it is already down."""
        def _do(conn):
            row = conn.execute("SELECT meta_json FROM messages WHERE session_id=? AND id=?",
                               (session_id, int(message_id))).fetchone()
            if row is None:
                return False
            try:
                old = json.loads(row[0]) if row[0] else {}
            except Exception:
                old = {}
            if isinstance(old, dict) and old.get("gone"):
                return False
            meta = {"gone": time.time(), "gone_by": str(by or "")[:80], "gone_name": str(name or "")[:120]}
            return conn.execute("UPDATE messages SET content='', visual_content=NULL, meta_json=? "
                                "WHERE session_id=? AND id=?",
                                (json.dumps(meta, ensure_ascii=False), session_id, int(message_id))).rowcount == 1
        return bool(self._write(_do))

    def set_message_reply(self, session_id: str, message_id: int, reply_to: Optional[int]) -> bool:
        """Gắn `reply_to` cho một tin (vd. bản sửa của lượt xem xét reaction ở chat riêng trả lời tin bị phản hồi)."""
        def _do(conn):
            return conn.execute("UPDATE messages SET reply_to=? WHERE session_id=? AND id=?",
                                (None if reply_to is None else int(reply_to), session_id, int(message_id))).rowcount == 1
        return self._write(_do)

    def message_by_client_id(self, session_id: str, client_msg_id: str) -> Optional[Dict[str, Any]]:
        rows = self._read(f"SELECT {self._TEAM_COLS} FROM messages WHERE session_id = ? AND client_msg_id = ?",
                          (session_id, str(client_msg_id)))
        return self._team_msg(rows[0]) if rows else None

    def report_receipt(self, session_id: str, report_key: str, goal_id: str) -> Optional[Dict[str, Any]]:
        """Tin báo cáo host đã lưu cho đúng khoá và đúng mục tiêu (kèm nội dung để đối chiếu khối thẻ), hoặc None.
        Tra theo khoá chính, không giới hạn độ sâu hội thoại."""
        rows = self._read(
            "SELECT m.id AS id, m.role AS role, m.content AS content FROM report_receipts r "
            "JOIN messages m ON m.id = r.message_id "
            "WHERE r.session_id = ? AND r.report_key = ? AND r.goal_id = ?",
            (session_id, str(report_key), str(goal_id)))
        return dict(rows[0]) if rows else None

    def report_receipt_by_message(self, session_id: str, message_id: int) -> Optional[Dict[str, Any]]:
        """Biên nhận báo cáo Resonance của MỘT tin (A3: reaction chỉ nhận trên tin báo do host ghi). Tin bị xoá thì
        biên nhận mất theo (ON DELETE CASCADE) và trả None."""
        rows = self._read(
            "SELECT m.id AS id, m.role AS role, m.content AS content, r.report_key AS report_key, "
            "r.goal_id AS goal_id FROM report_receipts r JOIN messages m ON m.id = r.message_id "
            "WHERE r.session_id = ? AND r.message_id = ?", (session_id, int(message_id)))
        return dict(rows[0]) if rows else None

    def report_receipts_for(self, report_key: str, goal_id: str) -> List[Dict[str, Any]]:
        """Mọi biên nhận của một khoá báo cáo và mục tiêu (A3: trang vẽ tin không phải lúc nào cũng biết phiên). Khoá
        `outbox:<id>` chỉ gửi vào một phiên, nên bình thường có đúng một dòng."""
        rows = self._read(
            "SELECT r.session_id AS session_id, r.message_id AS message_id FROM report_receipts r "
            "WHERE r.report_key = ? AND r.goal_id = ?", (str(report_key), str(goal_id)))
        return [dict(r) for r in rows]

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        rows = self._read("SELECT s.*, COALESCE(c.input_tokens,0) AS last_context_input_tokens, "
                          "COALESCE(c.provider,'') AS last_context_provider, "
                          "p.pinned_reasoning AS pinned_reasoning, p.pinned_by_owner AS pinned_by_owner, "
                          "b.locked_at AS execution_locked_at FROM sessions s "
                          "LEFT JOIN cloud_bindings b ON b.sid=s.id "
                          "LEFT JOIN subscription_request_context c ON c.session_id=s.id "
                          "LEFT JOIN session_prefs p ON p.session_id=s.id WHERE s.id = ?",
                          (session_id,))
        return dict(rows[0]) if rows else None

    def pop_last_message(self, session_id: str, role: str, content: Optional[str] = None) -> bool:
        """Xoá tin CUỐI của phiên nếu nó đúng vai (và đúng nội dung, khi có truyền).

        Dùng khi chạy lại một lượt vấp hạn mức: câu "hết lượt" đã lưu để F5 còn thấy, nhưng
        chạy lại xong mà vẫn để nó nằm giữa câu hỏi và câu trả lời thật thì engine API đọc
        lịch sử thấy hội thoại kết thúc bằng một câu của trợ lý, không còn câu hỏi nào để
        trả lời. Đối chiếu cả nội dung để không xoá nhầm câu trả lời thật vừa tới."""
        def _do(conn):
            row = conn.execute(
                "SELECT id, role, content FROM messages WHERE session_id = ? "
                "ORDER BY ts DESC, id DESC LIMIT 1", (session_id,)).fetchone()
            if not row or row[1] != role:
                return False
            if content is not None and (row[2] or "") != content:
                return False
            conn.execute("DELETE FROM messages WHERE id = ?", (row[0],))
            conn.execute(
                "UPDATE sessions SET msg_count = MAX(0, msg_count - 1) WHERE id = ?",
                (session_id,))
            return True
        return bool(self._write(_do))

    def replace_last_message(self, session_id: str, role: str, content: str,
                             expected_content: Optional[str] = None) -> bool:
        """Thay NỘI DUNG tin cuối của phiên nếu nó đúng vai. Trả True khi có thay.

        Dùng cho lượt nói: tin người dùng được lưu NGAY khi tới (chữ thô của máy nghe), rồi bộ
        não giọng diễn giải lại câu đó (JAVIS_NGHE). Bản lưu phải là câu đã diễn giải, vì đó
        là câu Javis thực sự trả lời, là câu người dùng thấy trong khung chat sau F5, và là câu
        đi vào vòng tự học. Trigger messages_fts_upd cập nhật chỉ mục tìm kiếm theo."""
        def _do(conn):
            row = conn.execute(
                "SELECT id, role, content FROM messages WHERE session_id = ? "
                "ORDER BY ts DESC, id DESC LIMIT 1", (session_id,)).fetchone()
            if not row or row[1] != role:
                return False
            if expected_content is not None and row[2] != expected_content:
                return False
            conn.execute("UPDATE messages SET content = ?, visual_content = NULL WHERE id = ?", (content, row[0]))
            return True
        return bool(self._write(_do))

    def move_to_end(self, session_id: str, message_ids: List[int]) -> None:
        """Messages that waited for a turn of their own go below the answer they waited behind (cloud_extras), in the
        order given. Text and ids stay."""
        now = time.time()
        self._write(lambda conn: conn.executemany(
            "UPDATE messages SET ts = ? WHERE id = ? AND session_id = ?",
            [(now + n / 1e4, int(message_id), session_id) for n, message_id in enumerate(message_ids)]))

    def delete_user_message(self, session_id: str, message_id: int) -> bool:
        """Delete ONE message of the person from a chat: a message sent while Javis worked, taken back before any turn
        read it. No engine thread holds it, so nothing else has to be dropped (unlike `rewind_from`)."""
        def _do(conn):
            gone = conn.execute("DELETE FROM messages WHERE id = ? AND session_id = ? AND role = 'user'",
                                (int(message_id), session_id)).rowcount
            if gone:
                conn.execute("UPDATE sessions SET msg_count = MAX(0, msg_count - 1) WHERE id = ?", (session_id,))
            return bool(gone)
        return bool(self._write(_do))

    def rewind_from(self, session_id: str, message_id: int) -> int:
        """Delete user message `message_id` and EVERY message after it (display order `ts, id`). Returns how many
        were deleted, 0 when that message is not a user message of this session.

        The chat's Rewind button (0.349.0): the conversation goes back to just before that question. The caller
        also drops the engines' native threads, which still hold the deleted turns."""
        def _do(conn):
            row = conn.execute("SELECT ts, role FROM messages WHERE id = ? AND session_id = ?",
                               (int(message_id), session_id)).fetchone()
            if not row or row[1] != "user":
                return 0
            ts = float(row[0])
            n = conn.execute(
                "DELETE FROM messages WHERE session_id = ? AND (ts > ? OR (ts = ? AND id >= ?))",
                (session_id, ts, ts, int(message_id))).rowcount
            conn.execute("UPDATE sessions SET msg_count = (SELECT COUNT(*) FROM messages WHERE session_id = ?), "
                         "updated_at = ? WHERE id = ?", (session_id, time.time(), session_id))
            return int(n or 0)
        return int(self._write(_do) or 0)

    @staticmethod
    def _tin(r: sqlite3.Row) -> Dict[str, Any]:
        """Một dòng bảng messages -> dict trả ra ngoài (mở gói tool_calls_json). T2: kèm `content_sha` của nội dung đã
        lưu, để giao diện gửi lại (`seen_sha`) khi thả reaction."""
        d = dict(r)
        if "content" in d:
            d["content_sha"] = content_sha(d.get("content"))
        if d.get("tool_calls_json"):
            try:
                d["tool_calls"] = json.loads(d["tool_calls_json"])
            except Exception:
                d["tool_calls"] = None
        d.pop("tool_calls_json", None)
        if not d.get("visual_content"):
            d.pop("visual_content", None)
        metadata = d.pop("voice_metadata", None)
        if metadata:
            d["voice_metadata"] = json.loads(metadata)
        return d

    # ───────────── reaction chat riêng (T2, thiết kế mục 4.1, hợp đồng mục 4) ─────────────

    def message_row(self, session_id: str, message_id: int) -> Optional[Dict[str, Any]]:
        """Một tin của phiên (id, role, content, ts), None khi không có trong ĐÚNG phiên này."""
        rows = self._read("SELECT id, session_id, role, content, ts FROM messages WHERE id = ? AND session_id = ?",
                          (int(message_id), session_id))
        return dict(rows[0]) if rows else None

    def messages_by_ids(self, ids: List[int]) -> Dict[int, Dict[str, Any]]:
        ids = [int(x) for x in ids or []]
        if not ids:
            return {}
        rows = self._read(f"SELECT id, session_id, role, content, ts FROM messages WHERE id IN "
                          f"({','.join('?' * len(ids))})", tuple(ids))
        return {int(r["id"]): dict(r) for r in rows}

    @staticmethod
    def _dm_reaction(r: sqlite3.Row) -> Dict[str, Any]:
        d = dict(r)
        d["reasons"] = json.loads(d.pop("reasons_json", None) or "[]")
        d["stale"] = bool(d.get("stale"))
        d["message_id"] = int(d["message_id"])
        return d

    @staticmethod
    def _dm_state_json(r: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
        if r is None:
            return None
        return {"value": r["value"], "reasons": json.loads(r["reasons_json"] or "[]"), "axis": r["axis"],
                "comment": r["comment"], "content_sha": r["content_sha"], "source_kind": r["source_kind"]}

    def set_dm_reaction(self, session_id: str, message_id: int, *, value: Any, reasons: Any = None, axis: Any = "",
                        comment: Any = "", nonce: Any = "", seen_sha: Optional[str] = None, agent_key: str = "",
                        agent_config_version: int = 0, goal_id: str = "", reactor: str = "owner",
                        source_kind: str = "owner", effect_state: str = "pending",
                        status: str = "received", status_reason: str = "") -> Dict[str, Any]:
        """Đặt trọn trạng thái phản hồi của `reactor` trên một câu trả lời của chat riêng. Trả
        {"state": dòng reaction (None khi đã bỏ hết), "log_id", "replayed"}.

        - Chỉ tin `role = assistant` của ĐÚNG phiên nhận reaction (404 không có, 409 không phải câu trả lời). Từ 2026-11-30
          reactor `agent:<key>` (trợ lý của phiên) chỉ thả lên tin `role = user` của chủ, và chỉ emoji.
        - `content_sha` tính trên nội dung đã lưu; `seen_sha` lệch thì `stale = 1`, vẫn nhận.
        - `nonce` trùng cho cùng tin và người phản hồi: không ghi thêm, trả trạng thái hiện tại; trùng cho tin khác: 409.
        - Mỗi lần đổi ghi một dòng `dm_reaction_log` (trước/sau, `effect_state = 'pending'` cho bộ chiếu phản hồi)."""
        try:
            n = RV.normalize(value, reasons, axis, comment, nonce)
        except RV.ReactionInputError as ex:
            raise DmReactionError(400, ex.vi, ex.en)
        if source_kind not in RV.SOURCE_KINDS:
            raise DmReactionError(400, "nguồn phản hồi không hợp lệ")
        mid = int(message_id)
        seen = str(seen_sha).strip()[:128] if seen_sha else None
        key = (session_id, mid, reactor)

        def _do(conn):
            msg = conn.execute("SELECT role, content FROM messages WHERE id = ? AND session_id = ?",
                               (mid, session_id)).fetchone()
            if msg is None:
                raise DmReactionError(404, "không có tin này trong phiên", "no such message in this session")
            # Owner, 2026-11-30: the chat's assistant may put an emoji on the owner's message; the owner reacts to answers.
            want = "user" if str(reactor).startswith("agent:") else "assistant"
            if msg["role"] != want:
                raise DmReactionError(409, "chỉ câu trả lời mới nhận reaction", "only replies take reactions")
            sha = content_sha(msg["content"])
            hit = conn.execute("SELECT id, session_id, message_id, reactor FROM dm_reaction_log WHERE nonce = ?",
                               (n["nonce"],)).fetchone()
            if hit is not None and (hit["session_id"], int(hit["message_id"]), hit["reactor"]) != key:
                raise DmReactionError(409, "nonce đã dùng cho một tin khác", "this nonce was used for another message")
            log_id = int(hit["id"]) if hit is not None else None
            if hit is None:
                now = time.time()
                old = conn.execute("SELECT * FROM dm_reactions WHERE session_id = ? AND message_id = ? "
                                   "AND reactor = ?", key).fetchone()
                nxt = None if RV.is_empty(n) else {"value": n["value"], "reasons": n["reasons"], "axis": n["axis"],
                                                   "comment": n["comment"], "content_sha": sha,
                                                   "source_kind": source_kind}
                cur = conn.execute(
                    "INSERT INTO dm_reaction_log (session_id, message_id, reactor, agent_key, goal_id, source_kind, "
                    "prev_json, next_json, nonce, effect_state, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (session_id, mid, reactor, agent_key or "", goal_id or "", source_kind,
                     json.dumps(self._dm_state_json(old), ensure_ascii=False) if old is not None else None,
                     json.dumps(nxt, ensure_ascii=False) if nxt is not None else None, n["nonce"], effect_state, now))
                log_id = int(cur.lastrowid)
                rev = int(conn.execute("SELECT COUNT(*) FROM dm_reaction_log WHERE session_id = ? AND message_id = ? "
                                       "AND reactor = ?", key).fetchone()[0])
                if nxt is None:
                    conn.execute("DELETE FROM dm_reactions WHERE session_id = ? AND message_id = ? AND reactor = ?",
                                 key)
                else:
                    conn.execute(
                        "INSERT INTO dm_reactions (session_id, message_id, reactor, source_kind, agent_key, "
                        "agent_config_version, value, reasons_json, axis, comment, content_sha, seen_sha, stale, "
                        "goal_id, revision, log_id, status, status_reason, created_at, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(session_id, message_id, reactor) DO UPDATE SET source_kind=excluded.source_kind, "
                        "agent_key=excluded.agent_key, agent_config_version=excluded.agent_config_version, "
                        "value=excluded.value, reasons_json=excluded.reasons_json, axis=excluded.axis, "
                        "comment=excluded.comment, content_sha=excluded.content_sha, seen_sha=excluded.seen_sha, "
                        "stale=excluded.stale, goal_id=excluded.goal_id, revision=excluded.revision, "
                        "log_id=excluded.log_id, status=excluded.status, status_reason=excluded.status_reason, "
                        "updated_at=excluded.updated_at",
                        (session_id, mid, reactor, source_kind, agent_key or "", int(agent_config_version or 0),
                         n["value"], json.dumps(n["reasons"], ensure_ascii=False), n["axis"], n["comment"], sha, seen,
                         1 if seen and seen != sha else 0, goal_id or "", rev, log_id, status, status_reason, now,
                         now))
            r = conn.execute("SELECT * FROM dm_reactions WHERE session_id = ? AND message_id = ? AND reactor = ?",
                             key).fetchone()
            return {"state": self._dm_reaction(r) if r else None, "log_id": log_id, "replayed": hit is not None}
        return self._write(_do)

    def dm_agent_reactions_for(self, session_id: str, message_ids: List[int]) -> Dict[int, List[Dict[str, Any]]]:
        """{message_id: [reaction]} the chat's assistant put on the owner's messages (reactor `agent:...`), one read."""
        ids = [int(x) for x in message_ids or []]
        if not ids:
            return {}
        out: Dict[int, List[Dict[str, Any]]] = {}
        for r in self._read(f"SELECT * FROM dm_reactions WHERE session_id = ? AND reactor LIKE 'agent:%' AND message_id IN "
                            f"({','.join('?' * len(ids))}) ORDER BY updated_at", tuple([session_id] + ids)):
            out.setdefault(int(r["message_id"]), []).append(self._dm_reaction(r))
        return out

    def last_user_message_id(self, session_id: str, before_id: Optional[int] = None) -> Optional[int]:
        """Id of the owner's latest message in the chat (before `before_id` when given), None when there is none."""
        q = "SELECT MAX(id) FROM messages WHERE session_id = ? AND role = 'user'"
        args: list = [session_id]
        if before_id:
            q += " AND id < ?"
            args.append(int(before_id))
        rows = self._read(q, tuple(args))
        return int(rows[0][0]) if rows and rows[0][0] is not None else None

    def dm_nonce_owner(self, nonce: str) -> Optional[Tuple[str, int, str]]:
        """(session_id, message_id, reactor) đã dùng `nonce`, None khi chưa dùng (route kiểm gửi lại TRƯỚC khi tra tác giả)."""
        rows = self._read("SELECT session_id, message_id, reactor FROM dm_reaction_log WHERE nonce = ?",
                          (str(nonce or "").strip(),))
        return (rows[0]["session_id"], int(rows[0]["message_id"]), rows[0]["reactor"]) if rows else None

    def pending_author_dm_logs(self, limit: int = 200) -> List[Dict[str, Any]]:
        """Dòng nhật ký chờ tra tác giả (`effect_state = 'pending_author'`: kho resonance lỗi lúc thả reaction)."""
        return [self._dm_log(r) for r in self._read(
            "SELECT * FROM dm_reaction_log WHERE effect_state = 'pending_author' ORDER BY id LIMIT ?", (int(limit),))]

    def set_dm_reaction_author(self, log_id: int, agent_key: str, agent_config_version: int = 0) -> None:
        """Gắn tác giả đã tra được cho một dòng `pending_author` (và reaction nếu còn ở đúng lần đổi đó), rồi đưa dòng về
        `pending` để bộ chiếu áp tác động."""
        def _do(conn):
            r = conn.execute("SELECT * FROM dm_reaction_log WHERE id = ? AND effect_state = 'pending_author'",
                             (int(log_id),)).fetchone()
            if r is None:
                return
            conn.execute("UPDATE dm_reaction_log SET agent_key = ?, effect_state = 'pending' WHERE id = ?",
                         (agent_key or "", int(log_id)))
            conn.execute("UPDATE dm_reactions SET agent_key = ?, agent_config_version = ? WHERE session_id = ? "
                         "AND message_id = ? AND reactor = ? AND log_id = ?",
                         (agent_key or "", int(agent_config_version or 0), r["session_id"], int(r["message_id"]),
                          r["reactor"], int(log_id)))
        self._write(_do)

    def dm_reaction_of(self, session_id: str, message_id: int, reactor: str = "owner") -> Optional[Dict[str, Any]]:
        rows = self._read("SELECT * FROM dm_reactions WHERE session_id = ? AND message_id = ? AND reactor = ?",
                          (session_id, int(message_id), reactor))
        return self._dm_reaction(rows[0]) if rows else None

    def dm_reactions_for(self, session_id: str, message_ids: List[int], reactor: str = "owner") -> Dict[int, Dict]:
        """{message_id: reaction} của `reactor` cho một khúc tin (một lần đọc)."""
        ids = [int(x) for x in message_ids or []]
        if not ids:
            return {}
        rows = self._read(f"SELECT * FROM dm_reactions WHERE session_id = ? AND reactor = ? AND message_id IN "
                          f"({','.join('?' * len(ids))})", tuple([session_id, reactor] + ids))
        return {int(r["message_id"]): self._dm_reaction(r) for r in rows}

    def set_message_pinned(self, session_id: str, message_id: int, pinned: bool, top: bool = False) -> bool:
        """Pin or unpin one message of a chat. False when the message is not in that chat.

        `top` (2026-11-24, the pin bar's "Move to top"): a pinned message takes the newest pin time, so it leads the bar."""
        if self.message_row(session_id, int(message_id)) is None:
            return False
        if pinned:
            def _pin(c):
                c.execute("INSERT OR IGNORE INTO message_pins (session_id, message_id, created_at) VALUES (?, ?, ?)",
                          (session_id, int(message_id), time.time()))
                if top:
                    c.execute("UPDATE message_pins SET created_at = ? WHERE session_id = ? AND message_id = ?",
                              (time.time(), session_id, int(message_id)))
            self._write(_pin)
        else:
            self._write(lambda c: c.execute(
                "DELETE FROM message_pins WHERE session_id = ? AND message_id = ?", (session_id, int(message_id))))
        return True

    def pinned_messages(self, session_id: str, limit: int = 100, text_max: int = 600) -> List[Dict[str, Any]]:
        """The pinned messages of a chat for the pin bar above it, newest pin first (2026-11-24): message id, role,
        the start of the text, its time and when it was pinned."""
        rows = self._read(
            "SELECT m.id, m.role, substr(m.content, 1, ?) AS content, m.ts, p.created_at FROM message_pins p "
            "JOIN messages m ON m.id = p.message_id AND m.session_id = p.session_id "
            "WHERE p.session_id = ? ORDER BY p.created_at DESC, m.id DESC LIMIT ?",
            (int(text_max), session_id, int(limit)))
        return [{"message_id": int(r["id"]), "role": r["role"], "text": r["content"] or "", "ts": r["ts"],
                 "pinned_at": r["created_at"]} for r in rows]

    def pinned_message_ids(self, session_id: str, message_ids: List[int]) -> set:
        """The ids among `message_ids` that are pinned in this chat (one read)."""
        ids = [int(x) for x in message_ids or []]
        if not ids:
            return set()
        rows = self._read(f"SELECT message_id FROM message_pins WHERE session_id = ? AND message_id IN "
                          f"({','.join('?' * len(ids))})", tuple([session_id] + ids))
        return {int(r["message_id"]) for r in rows}

    @staticmethod
    def _dm_log(r: sqlite3.Row) -> Dict[str, Any]:
        d = dict(r)
        d["prev"] = json.loads(d["prev_json"]) if d.get("prev_json") else None
        d["next"] = json.loads(d["next_json"]) if d.get("next_json") else None
        d["effect_refs"] = json.loads(d.get("effect_refs_json") or "{}")
        return d

    def dm_reaction_log(self, session_id: str, message_id: int) -> List[Dict[str, Any]]:
        return [self._dm_log(r) for r in self._read(
            "SELECT * FROM dm_reaction_log WHERE session_id = ? AND message_id = ? ORDER BY id",
            (session_id, int(message_id)))]

    def dm_reaction_log_row(self, log_id: int) -> Optional[Dict[str, Any]]:
        rows = self._read("SELECT * FROM dm_reaction_log WHERE id = ?", (int(log_id),))
        return self._dm_log(rows[0]) if rows else None

    def pending_dm_reaction_logs(self, limit: int = 200) -> List[Dict[str, Any]]:
        return [self._dm_log(r) for r in self._read(
            "SELECT * FROM dm_reaction_log WHERE effect_state = 'pending' ORDER BY id LIMIT ?", (int(limit),))]

    def dm_pair_logs(self, session_id: str, message_id: int, reactor: str) -> List[Dict[str, Any]]:
        return [self._dm_log(r) for r in self._read(
            "SELECT * FROM dm_reaction_log WHERE session_id = ? AND message_id = ? AND reactor = ? ORDER BY id",
            (session_id, int(message_id), reactor))]

    def mark_dm_reaction_effects(self, log_ids: List[int], state: str, refs: Optional[Dict[str, Any]] = None) -> None:
        ids = [int(x) for x in log_ids or []]
        if not ids:
            return
        payload = json.dumps(refs, ensure_ascii=False, sort_keys=True) if refs is not None else None
        self._write(lambda c: c.execute(
            f"UPDATE dm_reaction_log SET effect_state = ?, effect_refs_json = COALESCE(?, effect_refs_json) "
            f"WHERE id IN ({','.join('?' * len(ids))})", tuple([state, payload] + ids)))

    def set_dm_reaction_status(self, session_id: str, message_id: int, reactor: str, log_id: Optional[int],
                               status: str, reason: str = "") -> Optional[Dict[str, Any]]:
        """Host ghi trạng thái hiển thị (bộ chiếu, lượt xem xét), chỉ khi reaction còn ở đúng lần đổi `log_id`."""
        if status not in RV.STATUSES:
            raise DmReactionError(400, "trạng thái reaction không hợp lệ")

        def _do(conn):
            q = ("UPDATE dm_reactions SET status = ?, status_reason = ? WHERE session_id = ? AND message_id = ? "
                 "AND reactor = ?")
            args = [status, str(reason or "")[:300], session_id, int(message_id), reactor]
            if log_id is not None:
                q += " AND log_id = ?"
                args.append(int(log_id))
            if conn.execute(q, tuple(args)).rowcount != 1:
                return None
            r = conn.execute("SELECT * FROM dm_reactions WHERE session_id = ? AND message_id = ? AND reactor = ?",
                             (session_id, int(message_id), reactor)).fetchone()
            return self._dm_reaction(r) if r else None
        return self._write(_do)

    def dm_open_reaction_logs(self, statuses, limit: int = 200) -> List[int]:
        """Mã lần đổi (`log_id`) của các reaction đang ở một trong `statuses` (bộ chiếu ghi ngược trạng thái)."""
        st = [str(x) for x in statuses or []]
        if not st:
            return []
        rows = self._read(f"SELECT log_id FROM dm_reactions WHERE log_id IS NOT NULL AND status IN "
                          f"({','.join('?' * len(st))}) ORDER BY updated_at LIMIT ?", tuple(st + [int(limit)]))
        return [int(r["log_id"]) for r in rows]

    def dm_open_reaction_rows(self, statuses, limit: int = 200) -> List[Dict[str, Any]]:
        """Như `dm_open_reaction_logs` nhưng trả cả reaction (một câu đọc) cho đối soát theo lô của bộ chiếu."""
        st = [str(x) for x in statuses or []]
        if not st:
            return []
        rows = self._read(f"SELECT * FROM dm_reactions WHERE log_id IS NOT NULL AND status IN "
                          f"({','.join('?' * len(st))}) ORDER BY updated_at LIMIT ?", tuple(st + [int(limit)]))
        return [self._dm_reaction(r) for r in rows]

    def dm_reaction_log_rows(self, log_ids: List[int]) -> Dict[int, Dict[str, Any]]:
        """{log_id: dòng nhật ký} cho nhiều mã trong một câu đọc."""
        ids = sorted({int(x) for x in log_ids or []})
        if not ids:
            return {}
        rows = self._read(f"SELECT * FROM dm_reaction_log WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))
        return {int(r["id"]): self._dm_log(r) for r in rows}

    def recent_dm_feedback(self, agent_key: str, since: float, limit: int = 15,
                           reactor: str = "owner") -> List[Dict[str, Any]]:
        """Phản hồi còn hiệu lực của `reactor` trên câu trả lời của ĐÚNG agent `agent_key` ở chat riêng (mọi phiên
        `agent:<slug>` của agent đó gộp chung, ngữ cảnh `dm:<agent_key>`), mới nhất trước."""
        if not agent_key:
            return []
        return [self._dm_reaction(r) for r in self._read(
            "SELECT * FROM dm_reactions WHERE agent_key = ? AND reactor = ? AND updated_at >= ? "
            "ORDER BY updated_at DESC, message_id DESC LIMIT ?", (agent_key, reactor, float(since), int(limit)))]

    def _set_dm_reaction_time(self, session_id: str, message_id: int, ts: float) -> None:
        """Chỉ cho test: đặt lùi mốc cập nhật của một phản hồi."""
        self._write(lambda c: c.execute("UPDATE dm_reactions SET updated_at = ? WHERE session_id = ? AND message_id = ?",
                                        (float(ts), session_id, int(message_id))))

    def get_messages(self, session_id: str) -> List[Dict[str, Any]]:
        rows = self._read(
            "SELECT id, role, content, ts, tool_calls_json, "
            "(SELECT json_object('utterance_id',utterance_id,'message_id',message_id,'response_policy',response_policy,'answer_requested',answer_requested,'state',state) FROM voice_receipts WHERE message_id=messages.id) AS voice_metadata FROM messages "
            "WHERE session_id = ? ORDER BY ts, id",
            (session_id,),
        )
        return [self._tin(r) for r in rows]

    def messages_fingerprint(self, session_id: str, upto_id: Optional[int] = None) -> Tuple[int, int, int, int]:
        """(how many messages, the highest id, the id of the newest message, a checksum of its text) of a conversation,
        or of its messages up to `upto_id`. Tells a reader whether the messages changed since it last looked without
        loading them (session_assets_scan.py): it costs two index lookups and one message, however long the chat is.

        It covers every way this store changes messages today: an append and a rewind move the count or the highest
        id, a delete moves the count, and the one in-place edit (`replace_last_message`) changes the newest message.
        A NEW method that rewrites the text of an older message must be reflected here, or those readers go stale."""
        where, params = "session_id = ?", [session_id]
        if upto_id is not None:
            where += " AND id <= ?"
            params.append(int(upto_id))
        rows = self._read(f"SELECT COUNT(*), COALESCE(MAX(id), 0) FROM messages WHERE {where}", tuple(params))
        n, top = (int(rows[0][0] or 0), int(rows[0][1] or 0)) if rows else (0, 0)
        last = self._read(f"SELECT id, content FROM messages WHERE {where} ORDER BY ts DESC, id DESC LIMIT 1",
                          tuple(params))
        if not last:
            return (n, top, 0, 0)
        return (n, top, int(last[0][0]), zlib.crc32(str(last[0][1] or "").encode("utf-8", "replace")))

    def messages_after(self, session_id: str, after_id: int = 0) -> List[sqlite3.Row]:
        """Rows (id, role, content, ts) of the messages with an id above `after_id`, oldest first."""
        return self._read("SELECT id, role, content, ts FROM messages WHERE session_id = ? AND id > ? ORDER BY ts, id",
                          (session_id, int(after_id or 0)))

    def count_messages(self, session_id: str) -> int:
        rows = self._read("SELECT COUNT(*) AS n FROM messages WHERE session_id = ?",
                          (session_id,))
        return int(rows[0]["n"]) if rows else 0

    def get_messages_page(self, session_id: str, limit: int = 30,
                          before: Optional[Tuple[float, int]] = None,
                          with_tools: bool = True) -> Dict[str, Any]:
        """Một KHÚC tin nhắn tính từ CUỐI lên, cho khung chat tải dần.

        `before` là con trỏ (ts, id) của tin GIÀ NHẤT đang hiện trên màn: lượt sau lấy tiếp
        những tin đứng trước nó. Con trỏ phải là CẶP chứ không chỉ mỗi id, vì thứ tự hiển thị
        là `ORDER BY ts, id`: tin nhập vào lệch mốc giờ (bot, việc nền ghi bù) sẽ có id lớn mà
        ts nhỏ, và một con trỏ chỉ có id sẽ lặng lẽ nhảy cóc qua vài tin hoặc trả lại tin cũ.

        Trả về `messages` đã xếp XUÔI (cũ trước) để dựng bong bóng theo đúng thứ tự, kèm
        `has_more` cho biết phía trên còn tin nữa không.

        `with_tools=False` (performance, 2026-11-05): the chat view never shows the stored tool calls, and on a chat
        whose tools read files or web pages they were most of the payload (70% measured on a plain report chat). The
        column is not even read then, and the messages carry no `tool_calls` key.
        """
        limit = max(1, int(limit))
        sql = ("SELECT id, role, content, ts, " + ("tool_calls_json, " if with_tools else "visual_content, ") +
            "(SELECT json_object('utterance_id',utterance_id,'message_id',message_id,'response_policy',response_policy,'answer_requested',answer_requested,'state',state) FROM voice_receipts WHERE message_id=messages.id) AS voice_metadata FROM messages "
               "WHERE session_id = ?")
        params: List[Any] = [session_id]
        if before is not None:
            sql += " AND (ts < ? OR (ts = ? AND id < ?))"
            params += [float(before[0]), float(before[0]), int(before[1])]
        # Lấy DƯ 1 mục để biết còn tin phía trên hay không, khỏi phải đếm cả bảng mỗi lượt.
        sql += " ORDER BY ts DESC, id DESC LIMIT ?"
        params.append(limit + 1)
        rows = self._read(sql, tuple(params))
        has_more = len(rows) > limit
        rows = rows[:limit]
        return {"messages": [self._tin(r) for r in reversed(rows)], "has_more": has_more}

    def list_sessions(self, limit: int = 50, brain: Any = None,
                      include_archived: bool = False,
                      project: Optional[str] = None,
                      channel: Optional[str] = None,
                      also_channels: Optional[List[str]] = None,
                      archived_only: bool = False,
                      unread_first: bool = False) -> List[Dict[str, Any]]:
        """Danh sách hội thoại, MỤC GHIM luôn nằm trên đầu.

        `project`: bỏ trống = tất cả; "none" = các cuộc chưa xếp vào project nào;
        còn lại = đúng project đó. Giá trị "none" là chuỗi cố định chứ không phải id thật -
        id project là uuid hex nên không bao giờ đụng.

        `brain`: một chuỗi, hoặc DANH SÁCH các cách viết cùng trỏ về một brain (xem
        `loc_brain`).

        `channel`: None (mặc định) = danh sách cho thanh lịch sử trang Trò chuyện, loại các
        kênh cộng sự (`KENH_CONG_SU`) vì chúng đã có chỗ riêng ở trang Cộng sự; "*" = MỌI
        kênh, không lọc gì cả; "owner" = every channel but a chatbot's customer chats (the
        self-learning loop); còn lại = CHỈ đúng kênh đó.

        `also_channels` (0.65.0): kênh phụ được gộp vào khi đã chọn `channel`. Lịch sử của một Agent gồm cả
        hội thoại của các bot chuyên trách dùng Agent đó (`bot:<tên>`), nên trang Cộng sự truyền chúng vào đây.
        Mặc định (không chọn kênh) loại cả kênh cộng sự lẫn kênh bot khỏi lịch sử trang Trò chuyện.

        `archived_only` (2026-11-09): only the archived chats (the "Archived" view of the history column).

        `unread_first` (2026-11-19): unread chats right after the pinned ones, so the first page of the history column
        holds every red dot. Only the history column asks for it: "the latest chat to continue" (limit=1) and every
        other caller keep plain newest first.

        Whatever the channel, "*" included, only the owner's own chats (OWNERS_CHAT_SQL): another account's are read
        through user_sessions_page.

        Performance (2026-12-14): the cost follows `limit`, not the number of chats stored (_list_page).
        """
        return self._hydrate(self._list_page(limit, brain, include_archived, project, channel, also_channels,
                                             archived_only, unread_first))

    # The list's own columns. `_rid` orders a merge (the rowid breaks a tie on updated_at) and never leaves the store.
    _LIST_COLS = ("s.id, s.title, s.brain, s.engine, s.model, s.channel, s.cli_session_id, s.created_at, "
                  "s.updated_at, s.msg_count, s.pinned, s.project_id, s.pinned_provider, s.pinned_model, s.archived, "
                  "s.rowid AS _rid")
    # Newest first; the rowid breaks a tie on updated_at (two writes in one time.time() tick): the row created later
    # counts as newer, never left to SQLite's scan order.
    _NEWEST = "ORDER BY s.updated_at DESC, s.rowid DESC"

    def _list_page(self, limit, brain, include_archived, project, channel, also_channels, archived_only,
                   unread_first) -> List[sqlite3.Row]:
        """The rows of one page of list_sessions, in order, read in three parts so the work follows the PAGE, not the
        store (performance, 2026-12-14; it was one ORDER BY over every chat of the brain, each with two subqueries
        into `messages`):

        1. pinned chats, in the order the owner dragged them into (0.454.0, table pin_order), unordered ones after;
        2. with `unread_first`, the unread chats (a walk over `session_unread`, a handful of rows);
        3. the rest newest first, read lazily from the index and stopped as soon as the page is full (_newest).
        """
        limit = int(limit)
        if limit == 0:
            return []
        if limit < 0:               # SQLite reads a negative LIMIT as "no limit"; so did the single query this replaces
            limit = 2 ** 62
        where_sql, params = self._list_where(brain, include_archived, project, channel, also_channels, archived_only)
        and_sql = where_sql + " AND "
        rows = self._read(
            f"""
            SELECT {self._LIST_COLS} FROM sessions s INDEXED BY idx_sessions_pinned
            LEFT JOIN pin_order po ON po.session_id = s.id
            {and_sql}s.pinned = 1
            ORDER BY (po.pos IS NULL), po.pos, s.updated_at DESC, s.rowid DESC
            LIMIT ?
            """,
            (*params, limit))
        taken = {r["id"] for r in rows}
        if unread_first and len(rows) < limit:
            unread = self._read(
                f"SELECT {self._LIST_COLS} FROM session_unread u CROSS JOIN sessions s ON s.id = u.session_id "
                f"{_unread_where(and_sql)}s.pinned IS NOT 1 {self._NEWEST} LIMIT ?", (*params, limit - len(rows)))
            rows += unread
            taken.update(r["id"] for r in unread)
        if len(rows) < limit:
            rows += self._newest(self._streams(brain, include_archived, project, channel, also_channels, archived_only),
                                 limit - len(rows), taken if unread_first else ())
        return rows

    def _streams(self, brain, include_archived, project, channel, also_channels, archived_only) -> List[Tuple[str, tuple]]:
        """(sql, params) of the reads whose merge is every chat of the list that is not pinned, newest first. Each one
        comes out of an index already in that order, so reading the first rows of each costs those rows only."""
        if project and project != "none":
            # One project: its own index, already by date. The other filters only drop rows of that project.
            where_sql, params = self._list_where(brain, include_archived, project, channel, also_channels, archived_only)
            return [(f"SELECT {self._LIST_COLS} FROM sessions s INDEXED BY idx_sessions_project {where_sql} "
                     f"AND s.pinned IS NOT 1 {self._NEWEST}", tuple(params))]
        states = (1,) if archived_only else ((0, 1) if include_archived else (0,))
        ungrouped = " AND (s.project_id IS NULL OR s.project_id = '')" if project == "none" else ""
        sql = (f"SELECT {self._LIST_COLS} FROM sessions s INDEXED BY idx_sessions_scope "
               f"WHERE s.brain = ? AND s.channel = ? AND s.archived = ? AND s.pinned IS NOT 1 AND {self._owners_only()}"
               f"{ungrouped} {self._NEWEST}")
        return [(sql, (b, ch, a)) for b, ch in self._scopes(brain, channel, also_channels) for a in states]

    def _scopes(self, brain, channel, also_channels) -> List[Tuple[str, str]]:
        """Every (brain, channel) pair the list covers: the same chats as _list_where, written as index keys.

        A named channel gives its pairs directly. The Chat page's list ("every channel but the partners', the bots',
        the teams'...") has no fixed set, so the channels in use are read off the index, one seek per channel, and a
        whole excluded family ("bot:" with its hundred thousand customer chats) is stepped over in one seek."""
        _, keys = loc_brain(brain)
        brains = keys or self._distinct_brains()
        if channel and channel not in ("*", "owner"):
            chs = list(dict.fromkeys([channel] + [c for c in (also_channels or []) if c]))
            return [(b, c) for b in brains for c in chs]
        skip = () if channel == "*" else self._list_skip_prefixes(channel)
        return [(b, c) for b in brains for c in self._channels_of(b, skip)]

    @staticmethod
    def _list_skip_prefixes(channel) -> Tuple[str, ...]:
        """Channel families a list without a named channel leaves out (shared by _list_where and _scopes)."""
        if channel == "owner":
            # Every chat the owner had: all channels but a chatbot's customer chats (self-learning, 2026-12-06).
            return KENH_BOT + MEMBER_AGENT_CHANNELS
        return KENH_CONG_SU + KENH_BOT + KENH_TEAM + INBOX_AGENT_CHANNELS + MEMBER_AGENT_CHANNELS

    _SCAN_MAX = 20000    # distinct values one loose scan may walk; far above any real store, only stops a runaway loop

    def _distinct_brains(self) -> List[str]:
        out: List[str] = []
        row = self._read("SELECT MIN(brain) FROM sessions")
        while row and row[0][0] is not None and len(out) < self._SCAN_MAX:
            out.append(row[0][0])
            row = self._read("SELECT MIN(brain) FROM sessions WHERE brain > ?", (out[-1],))
        return out

    def _channels_of(self, brain_key: str, skip_prefixes: Tuple[str, ...]) -> List[str]:
        """The channels `brain_key` has chats on, minus the families in `skip_prefixes`, by seeks on
        idx_sessions_scope (never a walk over the chats). SQLite's LIKE ignores ASCII case, so does the match here."""
        out: List[str] = []
        row = self._read("SELECT MIN(channel) FROM sessions INDEXED BY idx_sessions_scope WHERE brain = ?", (brain_key,))
        for _ in range(self._SCAN_MAX):
            ch = row[0][0] if row else None
            if ch is None:
                break
            ch = str(ch)
            hit = next((p for p in skip_prefixes if ch.lower().startswith(p)), None)
            if hit is not None and ch.startswith(hit):
                # Step over the whole family: the smallest string after every "<prefix>...".
                after, op = hit[:-1] + chr(ord(hit[-1]) + 1), ">="
            else:
                if hit is None:
                    out.append(ch)
                after, op = ch, ">"
            row = self._read("SELECT MIN(channel) FROM sessions INDEXED BY idx_sessions_scope "
                             f"WHERE brain = ? AND channel {op} ?", (brain_key, after))
        return out

    def _newest(self, streams: List[Tuple[str, tuple]], want: int, skip=()) -> List[sqlite3.Row]:
        """The first `want` rows of the newest-first merge of `streams`, ids in `skip` left out.

        Each stream is an open cursor stepped only as far as the merge needs: a page of 20 out of a history of
        50,000 chats reads about 20 rows plus one per stream. The cursors share this thread's read connection (one
        snapshot) and are closed before returning, so no read transaction outlives the call and holds the WAL."""
        if want <= 0 or not streams:
            return []
        key = lambda r: (r["updated_at"], r["_rid"])  # noqa: E731
        rc = self._read_conn()
        if rc is not None:
            cursors: List[sqlite3.Cursor] = []
            try:
                for sql, params in streams:
                    cursors.append(rc.execute(sql, params))
                out: List[sqlite3.Row] = []
                for r in heapq.merge(*cursors, key=key, reverse=True):
                    if r["id"] in skip:
                        continue
                    out.append(r)
                    if len(out) >= want:
                        break
                return out
            except sqlite3.OperationalError as exc:
                # Same cases as _read: the shared connection below always sees the current schema.
                if not any(w in str(exc).lower() for w in ("locked", "busy", "no such")):
                    raise
            finally:
                for cur in cursors:
                    try:
                        cur.close()
                    except sqlite3.Error:
                        pass
        # DELETE journal mode (some network disks): no cursor stays open across the shared lock, so each stream gives
        # its first rows whole. Still bounded by the page: `want` rows per stream.
        cap = min(want + len(skip), 2 ** 62)
        rows: List[sqlite3.Row] = []
        for sql, params in streams:
            rows += self._read(sql + " LIMIT ?", (*params, cap))
        rows.sort(key=key, reverse=True)
        return [r for r in rows if r["id"] not in skip][:want]

    def _hydrate(self, rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
        """Read the preview and the unread and cloud indicators only for the rows on this page.
        Computing them in the ordered query would do the work for every chat it sorts."""
        extra: Dict[str, Tuple[Any, bool, int]] = {}
        ids = [r["id"] for r in rows]
        for i in range(0, len(ids), 400):
            part = ids[i:i + 400]
            for r in self._read(
                    "SELECT s.id, (SELECT substr(content, 1, 80) FROM messages WHERE session_id = s.id "
                    f"AND role = 'user' ORDER BY ts, id LIMIT 1) AS preview, "
                    f"{UNREAD_SQL} AS unread, {ON_CLOUD_SQL} AS on_cloud "
                    f"FROM sessions s WHERE s.id IN ({','.join('?' * len(part))})", tuple(part)):
                extra[r["id"]] = (r["preview"], bool(r["unread"]), r["on_cloud"])
        out = []
        for r in rows:
            if r["id"] not in extra:        # deleted between the two reads
                continue
            d = dict(r)
            d.pop("_rid", None)
            d["archived"] = bool(d["archived"])
            d["preview"], d["unread"], d["on_cloud"] = extra[r["id"]]
            out.append(d)
        return out

    def count_archived(self, brain: Any = None, project: Optional[str] = None, channel: Optional[str] = None,
                       also_channels: Optional[List[str]] = None) -> int:
        """How many archived chats the same list would have (the count on the history column's "Archived" row).
        Counted per (brain, channel) pair straight off the index, so it costs the archived chats, not the store."""
        if project and project != "none":
            where_sql, params = self._list_where(brain, True, project, channel, also_channels, True)
            rows = self._read(f"SELECT COUNT(*) AS n FROM sessions s INDEXED BY idx_sessions_project {where_sql}",
                              tuple(params))
            return int(rows[0]["n"]) if rows else 0
        ungrouped = " AND (s.project_id IS NULL OR s.project_id = '')" if project == "none" else ""
        n, owners_only = 0, self._owners_only()
        for b, ch in self._scopes(brain, channel, also_channels):
            rows = self._read("SELECT COUNT(*) FROM sessions s INDEXED BY idx_sessions_scope "
                              f"WHERE s.brain = ? AND s.channel = ? AND s.archived = 1 AND {owners_only}{ungrouped}",
                              (b, ch))
            n += int(rows[0][0] or 0) if rows else 0
        return n

    def _owners_only(self) -> str:
        """The condition that keeps other accounts' chats out of the owner's lists (OWNERS_CHAT_SQL), or one that is
        always true on an install where no account has a chat."""
        # `user_id > ''` is every row, asked as a seek into the index instead of a scan of the table.
        return OWNERS_CHAT_SQL if self._read("SELECT 1 FROM session_users WHERE user_id > '' LIMIT 1") else "1 = 1"

    def _list_where(self, brain, include_archived, project, channel, also_channels, archived_only):
        """The WHERE of list_sessions and count_archived, so the list and its count never disagree."""
        where = [self._owners_only()]
        params: list = []
        cond, bparams = loc_brain(brain)
        if cond:
            where.append(cond)
            params += bparams
        if archived_only:
            where.append("s.archived = 1")
        elif not include_archived:
            where.append("s.archived = 0")
        if project == "none":
            where.append("(s.project_id IS NULL OR s.project_id = '')")
        elif project:
            where.append("s.project_id = ?")
            params.append(project)
        if channel == "*":
            pass  # mọi kênh, không lọc gì thêm
        elif channel and channel != "owner":
            chs = [channel] + [c for c in (also_channels or []) if c and c != channel]
            if len(chs) == 1:
                where.append("s.channel = ?")
            else:
                where.append("s.channel IN (%s)" % ",".join("?" * len(chs)))
            params += chs
        else:
            for tien_to in self._list_skip_prefixes(channel):
                where.append("s.channel NOT LIKE ?")
                params.append(tien_to + "%")
        return "WHERE " + " AND ".join(where), params

    def unread_summary(self, brain: Any = None, skip: Any = None) -> Dict[str, int]:
        """Unread chats per rail entry (2026-11-19): `chat` (the Chat page's own list) and `workspace` (partner and
        workflow chats), archived ones left out. Same unread rule as the dot on each history row (UNREAD_SQL).
        `skip`: chat ids not counted, the ones still running or open on screen (_skip_sql)."""
        skip_sql, skip_params = _skip_sql(skip)
        # With no channel, _list_where keeps only the Chat page's chats (partner, bot and team chats left out).
        where, params = self._list_where(brain, False, None, None, None, False)
        rows = self._read(f"SELECT COUNT(*) FROM {_UNREAD_FROM} {_unread_where(where)}{skip_sql}",
                          list(params) + skip_params)
        chat = int(rows[0][0] or 0) if rows else 0
        cond, bparams = loc_brain(brain)
        pre = " OR ".join("s.channel LIKE ?" for _ in KENH_CONG_SU)
        q = (f"SELECT COUNT(*) FROM {_UNREAD_FROM} "
             + _unread_where(f"WHERE s.archived = 0 AND {self._owners_only()} AND ({pre})" + (f" AND {cond}" if cond else ""))
             + skip_sql)
        ws = self._read(q, [p + "%" for p in KENH_CONG_SU] + list(bparams) + skip_params)
        return {"chat": chat, "workspace": int(ws[0][0] or 0) if ws else 0}

    def channel_unread(self, brain: Any, prefixes: Tuple[str, ...] = ("agent:", "workflow:"), skip: Any = None,
                       cap: int = 99) -> Dict[str, Dict[str, int]]:
        """{channel: {"chats": unread chats, "n": unread replies (at most `cap`)}} for the chats whose channel starts
        with one of `prefixes`, archived ones left out. 2026-11-27 (owner: the dot hides in an assistant's history and
        nothing says which assistant): the count on an assistant's row is built from the very dots of its history rows
        (UNREAD_SQL, each chat's own read mark), not from a separate per-assistant read mark that opening ANY of its
        chats cleared. `skip`: chats still running or open on screen (_skip_sql), the same ones the history leaves dotless."""
        prefixes = tuple(p for p in (prefixes or ()) if p)
        if not prefixes:
            return {}
        skip_sql, skip_params = _skip_sql(skip)
        cond, bparams = loc_brain(brain)
        pre = " OR ".join("s.channel LIKE ?" for _ in prefixes)
        rows = self._read(
            "SELECT s.id, s.channel, COALESCE((SELECT r.read_at FROM session_read r WHERE r.session_id = s.id), 0) AS ra "
            f"FROM {_UNREAD_FROM} " + _unread_where(f"WHERE s.archived = 0 AND {self._owners_only()} AND ({pre})"
                                                    + (f" AND {cond}" if cond else ""))
            + skip_sql,
            [p + "%" for p in prefixes] + list(bparams) + skip_params)
        cap = max(1, int(cap))
        out: Dict[str, Dict[str, int]] = {}
        for r in rows:
            got = out.setdefault(str(r["channel"]), {"chats": 0, "n": 0})
            got["chats"] += 1
            if got["n"] >= cap:
                continue
            c = self._read("SELECT COUNT(*) FROM (SELECT 1 FROM messages WHERE session_id = ? AND role = 'assistant' "
                           "AND ts > ? LIMIT ?)", (r["id"], float(r["ra"] or 0), cap))
            got["n"] = min(cap, got["n"] + max(1, int(c[0][0] or 0) if c else 1))
        return out

    def count_unread(self, brain: Any = None, project: Optional[str] = None, skip: Any = None,
                     channel: Optional[str] = None, also_channels: Optional[List[str]] = None) -> int:
        """Unread chats of the Chat page's history (archived ones left out), optionally in one project or, with
        `project="none"`, in no project. Feeds the dot on "Chưa xếp nhóm" in the project picker (2026-11-20).
        `skip`: chat ids not counted, the ones still running or open on screen (_skip_sql).
        `channel` / `also_channels`: the history of one assistant instead (as in list_sessions, 2026-11-30)."""
        skip_sql, skip_params = _skip_sql(skip)
        where, params = self._list_where(brain, False, project, channel, also_channels, False)
        rows = self._read(f"SELECT COUNT(*) FROM {_UNREAD_FROM} {_unread_where(where)}{skip_sql}",
                          list(params) + skip_params)
        return int(rows[0][0] or 0) if rows else 0

    def mark_read(self, session_id: str, at: Optional[float] = None) -> bool:
        """The owner has this chat on screen: every message up to now is read. False when no such chat exists yet
        (a brand-new chat whose id the dashboard minted before the server stored it)."""
        when = float(at if at is not None else time.time())
        return bool(self._write(lambda c: c.execute(
            "INSERT INTO session_read(session_id, read_at) SELECT ?, ? WHERE EXISTS (SELECT 1 FROM sessions WHERE id = ?) "
            "ON CONFLICT(session_id) DO UPDATE SET read_at = excluded.read_at WHERE session_read.read_at < excluded.read_at",
            (session_id, when, session_id)).rowcount))

    def mark_user_read(self, session_id: str) -> bool:
        """`mark_read` for a chat of another account: True when it held a reply that account had not read (the rule of
        `user_unread`), so its other tabs are told only then."""
        rows = self._read("SELECT 1 FROM messages m JOIN session_read r ON r.session_id = m.session_id WHERE m.session_id"
                          " = ? AND m.role = 'assistant' AND m.ts > r.read_at LIMIT 1", (session_id,))
        self.mark_read(session_id)
        return bool(rows)

    def mark_unread(self, session_id: str) -> bool:
        """"Mark as unread" from the chat's menu (2026-11-09): forget when it was read, so its replies count as new
        again and the dot comes back. Only chats whose channel shows a dot at all (UNREAD_SQL) get one."""
        self._write(lambda c: c.execute("DELETE FROM session_read WHERE session_id = ?", (session_id,)))
        return self.is_unread(session_id)

    def is_unread(self, session_id: str) -> bool:
        rows = self._read(f"SELECT {UNREAD_SQL} AS unread FROM sessions s WHERE s.id = ?", (session_id,))
        return bool(rows and rows[0]["unread"])

    def brain_gan_nhat(self) -> str:
        """Brain của cuộc trò chuyện được cập nhật GẦN NHẤT, tức "brain đang mở".

        MCP Hub dùng hàm này khi một client gọi tool mà không mang header `X-Javis-Vault`
        (mọi phiên Codex người dùng tự mở đều như vậy - xem `mcp_hub.resolve_vault`). Đọc từ
        đây thay vì nuôi thêm một file trạng thái riêng: cột `brain` đã được MỌI kênh ghi sẵn
        ở mỗi lượt chat, nên nó luôn đúng mà không ai phải nhớ cập nhật.

        KHÔNG dùng `list_sessions(limit=1)` cho việc này: hàm kia xếp mục GHIM lên đầu, nên
        phiên đầu danh sách có thể là một cuộc ghim từ tháng trước ở brain khác hẳn.

        2026-12-31: only the owner's own chats count. A chat another account wrote in last moved the owner's tools to
        that account's brain.
        """
        rows = self._read(
            "SELECT s.brain FROM sessions s "
            "WHERE s.archived = 0 AND s.brain IS NOT NULL AND TRIM(s.brain) != '' "
            f"AND {self._owners_only()} "
            "ORDER BY s.updated_at DESC LIMIT 1")
        return (rows[0]["brain"] if rows else "") or ""

    def moc_cap_nhat_theo_kenh(self, brain: Any, tien_to: str) -> Dict[str, float]:
        """{kênh: updated_at mới nhất} cho các kênh bắt đầu bằng `tien_to` (vd "agent:").
        Trang Cộng sự dùng để xếp trợ lý vừa chat gần nhất lên đầu và (0.142.0) hiện GIỜ NHẮN GẦN NHẤT trên thẻ. Chỉ
        tính phiên đã có tin: bấm vào một trợ lý là trang tạo sẵn một phiên trống, phiên đó không phải "vừa nhắn".

        Performance (2026-12-14): it was one GROUP BY over every chat of the store, asked by five requests of the
        Partners page and by the app at start. Now the channels are read off the index (one seek each) and each one's
        newest chat with a message is the first such row of its index range."""
        _, keys = loc_brain(brain)
        out: Dict[str, float] = {}
        for b in (keys or self._distinct_brains()):
            for ch in self._channels_with_prefix(b, tien_to):
                for state in (0, 1):
                    rows = self._read(
                        "SELECT s.updated_at FROM sessions s INDEXED BY idx_sessions_scope WHERE s.brain = ? "
                        "AND s.channel = ? AND s.archived = ? AND s.msg_count > 0 ORDER BY s.updated_at DESC LIMIT 1",
                        (b, ch, state))
                    if rows:
                        out[ch] = max(out.get(ch, 0.0), float(rows[0][0] or 0))
        return out

    def _channels_with_prefix(self, brain_key: str, prefix: str) -> List[str]:
        """The channels `brain_key` has chats on that start with `prefix` (as written: channel names are lowercase), by
        seeks on idx_sessions_scope, never a walk over the chats."""
        prefix = str(prefix or "")
        out: List[str] = []
        row = self._read("SELECT MIN(channel) FROM sessions INDEXED BY idx_sessions_scope WHERE brain = ? AND channel >= ?",
                         (brain_key, prefix))
        while row and row[0][0] is not None and len(out) < self._SCAN_MAX:
            ch = str(row[0][0])
            if not ch.startswith(prefix):
                break
            out.append(ch)
            row = self._read("SELECT MIN(channel) FROM sessions INDEXED BY idx_sessions_scope "
                             "WHERE brain = ? AND channel > ?", (brain_key, ch))
        return out

    def _channel_last_message(self, keys: List[str], channel: str) -> float:
        """Time of the newest message in any chat of `channel` (0 when it has none).

        A chat's newest message is never later than its `updated_at` (a message sets both to the same instant, and
        every later write only moves `updated_at` forward), so the chats are read newest first and the walk stops at
        the first chat whose `updated_at` is not past the newest message found. Usually that is the second chat. It
        was a MAX over every message of every chat of the channel (performance, 2026-12-14)."""
        streams = [("SELECT s.id, s.updated_at, s.rowid AS _rid FROM sessions s INDEXED BY idx_sessions_scope "
                    f"WHERE s.brain = ? AND s.channel = ? AND s.archived = ? {self._NEWEST}", (b, channel, state))
                   for b in (keys or self._distinct_brains()) for state in (0, 1)]
        best, seen, want = 0.0, 0, 8
        while True:
            rows = self._newest(streams, want)
            for r in rows[seen:]:
                got = self._read("SELECT MAX(ts) FROM messages WHERE session_id = ?", (r["id"],))
                best = max(best, float((got[0][0] if got else 0) or 0))
            seen = len(rows)
            if len(rows) < want or float(rows[-1]["updated_at"] or 0) <= best:
                return best
            want *= 4

    def agent_activity(self, brain: Any, since: Dict[str, float], cap: int = 99,
                       count: bool = True) -> Dict[str, Dict[str, float]]:
        """0.205.0, private partner chats: {slug: {"n": partner messages after since[slug] (at most `cap`), "last_at": the
        newest message of any side}} over every `agent:<slug>` chat of this brain. `last_at` reads the messages, not
        sessions.updated_at, which also moves on a rename or an archive. `count=False` reads only `last_at` (n is 0):
        the unread count of a partner's row now comes from channel_unread (2026-11-27)."""
        cond, bparams = loc_brain(brain)
        extra = (" AND " + cond) if cond else ""
        out: Dict[str, Dict[str, float]] = {}
        for slug, ts in since.items():
            ch = "agent:" + str(slug)
            n = 0
            if count:
                rows = self._read(
                    "SELECT COUNT(*) FROM (SELECT 1 FROM messages m JOIN sessions s ON s.id = m.session_id "
                    f"WHERE s.channel = ?{extra} AND m.role = 'assistant' AND m.ts > ? LIMIT ?)",
                    tuple([ch] + list(bparams) + [float(ts or 0), max(1, int(cap))]))
                n = rows[0][0] if rows else 0
            out[str(slug)] = {"n": int(n or 0), "last_at": self._channel_last_message(list(bparams), ch)}
        return out

    # ── ghim / icon / project của một hội thoại ──

    def set_pinned(self, session_id: str, pinned: bool = True) -> None:
        """Ghim hay bỏ ghim. KHÔNG đụng updated_at: ghim không phải là 'vừa nói chuyện',
        đẩy mốc lên là xáo trộn thứ tự của mọi cuộc còn lại một cách vô cớ.
        0.454.0: unpinning drops the chat's place in the pinned order; pinning again puts it after the ordered ones."""
        def go(c):
            c.execute("UPDATE sessions SET pinned = ? WHERE id = ?", (1 if pinned else 0, session_id))
            c.execute("DELETE FROM pin_order WHERE session_id = ?", (session_id,))
        self._write(go)

    def set_pin_order(self, ids: List[str]) -> int:
        """The owner's order of the pinned chats (0.454.0), first to last. Only pinned chats take a place. Never touches
        `updated_at`. Returns rows ordered."""
        ids = list(dict.fromkeys(str(i) for i in (ids or []) if str(i or "").strip()))

        def go(c):
            # Only the listed chats move: the dialog shows the pinned chats of ONE brain, and the pinned chats of
            # another brain keep their own order.
            n = 0
            for i, sid in enumerate(ids):
                if c.execute("SELECT 1 FROM sessions WHERE id = ? AND pinned = 1", (sid,)).fetchone():
                    c.execute("INSERT OR REPLACE INTO pin_order(session_id, pos) VALUES (?, ?)", (sid, i))
                    n += 1
            return n
        return int(self._write(go) or 0)

    def set_project(self, session_id: str, project_id: Optional[str], *,
                    brain: Optional[str] = None) -> bool:
        """Xếp hội thoại vào project. project_id rỗng = gỡ khỏi mọi project.

        `brain` khác None thì TẠO hàng nếu chưa có. Vì sao cần: dashboard tự sinh id hội thoại
        ở phía client ngay lúc bấm gửi (dashboard/app.js), còn hàng trong DB thì tới lượt
        server xử lý mới có. Muốn "đang mở project nào thì chat mới rơi vào project đó" thì
        phải gắn nhãn được ngay lúc đó. create_session dùng ON CONFLICT DO NOTHING nên hai
        đường tạo cùng lúc không giẫm nhau.

        Trả về True nếu có hàng để gắn nhãn.
        """
        pid = (project_id or "").strip() or None
        if brain and not self.get_session(session_id):
            self.create_session(brain=brain, session_id=session_id)
        if not self.get_session(session_id):
            return False
        return self._write(lambda c: c.execute(
            "UPDATE sessions SET project_id = ? WHERE id = ? AND NOT EXISTS "
            "(SELECT 1 FROM cloud_bindings WHERE sid=? AND locked_at IS NOT NULL)",
            (pid, session_id, session_id)).rowcount == 1)

    def frequent_chat_models(self, brain, user_id=None) -> list:
        """One vote per manually pinned web chat of the current user (or of `user_id`). Recent activity breaks ties."""
        where, args = loc_brain(brain)
        if not where:
            return []
        rows = self._read(
            "SELECT s.pinned_provider, s.pinned_model FROM sessions s "
            "JOIN session_prefs p ON p.session_id=s.id AND p.pinned_by_owner=1 "
            "LEFT JOIN session_users u ON u.session_id=s.id "
            "WHERE s.channel='web' AND s.pinned_provider IS NOT NULL "
            "AND COALESCE(u.user_id, '')=? "
            f"AND {where} ORDER BY s.updated_at DESC, s.rowid DESC LIMIT 30", (identity.creator(user_id), *args))
        counts = {}
        for row in rows:
            pair = (row[0], row[1] or "")
            counts[pair] = counts.get(pair, 0) + 1
        return sorted(counts, key=counts.get, reverse=True)

    def last_chat_pick(self, user_id: str, brain: str, channel: str) -> Dict[str, str]:
        """{"provider", "model", "reasoning"} of the last chat this account picked a model or an effort in on one channel
        of one brain ({} for none): what its next chat there opens on."""
        rows = self._read(
            "SELECT s.pinned_provider, s.pinned_model, p.pinned_reasoning FROM sessions s "
            "JOIN session_users u ON u.session_id=s.id AND u.user_id=? "
            "JOIN session_prefs p ON p.session_id=s.id "
            "WHERE s.channel=? AND s.brain=? AND (s.pinned_provider IS NOT NULL OR p.pinned_reasoning IS NOT NULL) "
            "ORDER BY s.updated_at DESC, s.rowid DESC LIMIT 1", (identity.creator(user_id), channel, brain))
        return {"provider": rows[0][0] or "", "model": rows[0][1] or "", "reasoning": rows[0][2] or ""} if rows else {}

    def set_initial_model(self, session_id: str, provider: str, model: str, brain: str) -> bool:
        """A delayed suggestion cannot replace a manual pick or change an existing conversation."""
        self.create_session(brain=brain, session_id=session_id)
        return self._write(lambda c: c.execute(
            "UPDATE sessions SET pinned_provider=?, pinned_model=? "
            "WHERE id=? AND brain=? AND channel='web' AND msg_count=0 AND pinned_provider IS NULL",
            (provider, model.strip() or None, session_id, brain)).rowcount == 1)

    def set_pinned_model(self, session_id: str, provider: Optional[str],
                         model: Optional[str], *, brain: Optional[str] = None,
                         by_owner: Optional[bool] = None) -> bool:
        """Ghim model riêng cho MỘT phiên (provider rỗng = gỡ ghim, phiên quay về mặc
        định chung). Cùng khuôn set_project: `brain` khác None thì tạo hàng nếu phiên
        chưa kịp tồn tại - dashboard mint id phía client, user có thể đổi model trước
        khi gửi tin đầu tiên."""
        prov = (provider or "").strip() or None
        mdl = (model or "").strip() or None
        if prov is None:
            mdl = None   # gỡ ghim là gỡ cả cặp - model mồ côi không định tuyến được
        if brain and not self.get_session(session_id):
            self.create_session(brain=brain, session_id=session_id)
        if not self.get_session(session_id):
            return False
        def save(c):
            if c.execute("SELECT 1 FROM cloud_bindings WHERE sid=? AND locked_at IS NOT NULL",
                         (session_id,)).fetchone():
                return False
            if by_owner is None:
                # Repairing a broken web pin is automatic. Its replacement must not inherit a vote.
                c.execute("UPDATE session_prefs SET pinned_by_owner=0 WHERE session_id=? AND pinned_by_owner=1 "
                          "AND EXISTS (SELECT 1 FROM sessions WHERE id=? AND channel='web' "
                          "AND (pinned_provider IS NOT ? OR pinned_model IS NOT ?))",
                          (session_id, session_id, prov, mdl))
            else:
                c.execute("INSERT INTO session_prefs(session_id, pinned_by_owner) VALUES(?, ?) "
                          "ON CONFLICT(session_id) DO UPDATE SET pinned_by_owner = excluded.pinned_by_owner",
                          (session_id, int(bool(by_owner and prov))))
            c.execute("UPDATE sessions SET pinned_provider = ?, pinned_model = ? WHERE id = ?",
                      (prov, mdl, session_id))
            return True
        return self._write(save)

    def set_pinned_reasoning(self, session_id: str, level: Optional[str], *,
                             brain: Optional[str] = None) -> bool:
        """Ghim mức suy nghĩ cho MỘT phiên (rỗng = gỡ, phiên theo lại cài đặt). Cùng khuôn set_pinned_model."""
        lv = (level or "").strip() or None
        if brain and not self.get_session(session_id):
            self.create_session(brain=brain, session_id=session_id)
        if not self.get_session(session_id):
            return False
        return self._write(lambda c: c.execute(
            "INSERT INTO session_prefs(session_id, pinned_reasoning) SELECT ?, ? WHERE NOT EXISTS "
            "(SELECT 1 FROM cloud_bindings WHERE sid=? AND locked_at IS NOT NULL AND effective_target<>'cloud') "
            "ON CONFLICT(session_id) DO UPDATE SET pinned_reasoning = excluded.pinned_reasoning",
            (session_id, lv, session_id)).rowcount == 1)

    # ── projects (nhóm hội thoại) ──

    def create_project(self, name: str, *, icon: str = "", brain: str = "brain") -> str:
        pid = uuid.uuid4().hex
        now = time.time()
        self._write(lambda c: c.execute(
            "INSERT INTO projects (id, name, icon, brain, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (pid, (name or "").strip()[:80] or "Project", _sach_icon(icon),
             brain or "brain", now, now),
        ))
        return pid

    def list_projects(self, brain: Optional[str] = None, skip: Any = None, channel: Optional[str] = None,
                      also_channels: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """Projects with the chats and unread chats of one history column.

        `session_count`: the chats of the project that history lists once the project is picked (archived ones left
        out, as the list leaves them out). Without `channel` that is the Chat page's own list; with `channel`
        (+ `also_channels`) it is one assistant's history on the Partners page (2026-11-30, owner: one assistant working
        on several projects). `total_count`: every chat of the owner's in the project on every channel, archived
        included, because deleting a project unlinks all of them.
        Unread counts use the same history's channel/archive rules and cover every page, minus `skip` (chats still
        running or open on screen, see _skip_sql).
        """
        keys = _project_brain_list(brain)
        where_sql, params = (("WHERE p.brain IN (" + ",".join("?" * len(keys)) + ")", tuple(keys)) if keys
                             else ("", ()))
        count_where, count_params = self._list_where(None, False, None, channel, also_channels, False)
        unread_where, unread_params = self._list_where(None, False, None, channel, also_channels, False)
        skip_sql, skip_params = _skip_sql(skip)
        owners_only = self._owners_only()
        rows = self._read(
            f"""
            SELECT p.id, p.name, p.icon, p.brain, p.pinned, p.created_at, p.updated_at,
                   (SELECT COUNT(*) FROM sessions s INDEXED BY idx_sessions_project_count
                    WHERE s.project_id = p.id AND {owners_only}) AS total_count,
                   (SELECT COUNT(*) FROM sessions s INDEXED BY idx_sessions_project_count {count_where}
                    AND s.project_id = p.id) AS session_count,
                   (SELECT COUNT(*) FROM project_files f WHERE f.project_id = p.id) AS file_count,
                   (SELECT COUNT(*) FROM project_links l WHERE l.project_id = p.id) AS link_count,
                   -- Chỉ CÓ hay KHÔNG, không kéo cả 4000 ký tự về cho một danh sách bên trái.
                   (CASE WHEN COALESCE(TRIM(p.instructions), '') <> '' THEN 1 ELSE 0 END)
                       AS has_instructions
            FROM projects p
            LEFT JOIN project_order po ON po.project_id = p.id
            {where_sql}
            -- 0.454.0: the owner's own order wins (table project_order); projects never ordered come after,
            -- pinned first, then the most recent.
            ORDER BY (po.pos IS NULL), po.pos, p.pinned DESC, p.updated_at DESC, p.rowid DESC
            """,
            (*count_params, *params),
        )
        # Unread chats per project: one walk over the unread set of this history, shared by every project.
        unread = {r[0]: int(r[1] or 0) for r in self._read(
            f"SELECT s.project_id, COUNT(*) FROM {_UNREAD_FROM} {_unread_where(unread_where)}{skip_sql} "
            "GROUP BY s.project_id", (*unread_params, *skip_params))}
        return [{**dict(r), "unread_count": unread.get(r["id"], 0)} for r in rows]

    def set_project_order(self, brain: Any, ids: List[str]) -> int:
        """The owner's order of the projects of `brain` (0.454.0). `ids` first to last; a project of the brain left out
        of the list keeps no order (it goes after the ordered ones). Never touches `updated_at`. Returns rows ordered.
        `brain` may be a list: every spelling of one brain, as `list_projects` takes it."""
        ids = [str(i) for i in (ids or []) if str(i or "").strip()]
        keys = _project_brain_list(brain)
        if not keys:
            return 0
        inn = "brain IN (" + ",".join("?" * len(keys)) + ")"

        def go(c):
            c.execute("DELETE FROM project_order WHERE project_id IN (SELECT id FROM projects WHERE " + inn + ")", keys)
            n = 0
            for i, pid in enumerate(dict.fromkeys(ids)):
                if c.execute("SELECT 1 FROM projects WHERE id = ? AND " + inn, (pid, *keys)).fetchone():
                    c.execute("INSERT OR REPLACE INTO project_order(project_id, pos) VALUES (?, ?)", (pid, i))
                    n += 1
            return n
        return int(self._write(go) or 0)

    def rekey_project_brains(self, key_of: Callable[[str], str]) -> int:
        """Store every project under the canonical path of its brain. Returns the projects moved.

        `projects.brain` used to keep whatever the dashboard sent: the short name "brain" for the default brain, a path
        for any other. The short name follows the default, so once another brain was made the default the projects of
        the old default jumped to the new one, and the projects saved under the new default's path vanished from its
        menu (GET /projects matched the string exactly). `key_of(raw)` gives the canonical path of a stored value, or
        "" when it cannot tell (a folder that is gone: that project is left alone).

        A project stored by the short name goes where its chats are (`sessions.brain` has been written canonical for
        a long time), so a default switched before this repair still finds its projects; a project with no chat goes to
        `key_of("brain")`, the default brain right now."""
        moves = []
        for r in self._read("SELECT id, brain FROM projects"):
            raw = str(r["brain"] or "").strip()
            target = ""
            if not os.path.isabs(raw):
                for v in self._read("SELECT brain, COUNT(*) AS n FROM sessions WHERE project_id = ? "
                                    "GROUP BY brain ORDER BY n DESC", (r["id"],)):
                    b = str(v["brain"] or "").strip()
                    if os.path.isabs(b):
                        target = key_of(b)
                        if target:
                            break
            if not target:
                target = key_of(raw or "brain")
            if target and target != raw:
                moves.append((target, r["id"]))
        if moves:
            self._write(lambda c: c.executemany("UPDATE projects SET brain = ? WHERE id = ?", moves))
        return len(moves)

    def get_project(self, project_id: str) -> Optional[Dict[str, Any]]:
        rows = self._read("SELECT * FROM projects WHERE id = ?", (project_id,))
        return dict(rows[0]) if rows else None

    def set_project_pinned(self, project_id: str, pinned: bool) -> bool:
        """Ghim project lên đầu danh sách. CỐ Ý không chạm `updated_at`.

        Đi qua `update_project` thì ghim sẽ bump updated_at, mà updated_at là khoá sắp xếp
        của nhóm CHƯA ghim - bỏ ghim một project là nó nhảy lên đầu nhóm đó dù chẳng ai làm
        gì trong đó. Ghim là ý muốn về thứ tự, không phải một lượt làm việc.
        """
        return bool(self._write(lambda c: c.execute(
            "UPDATE projects SET pinned = ? WHERE id = ?",
            (1 if pinned else 0, project_id))).rowcount)

    def get_project_full(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Project kèm hướng dẫn + danh sách file + link. Chỉ dùng khi MỞ khung project.

        Tách khỏi `list_projects` là cố ý: danh sách ở cột bên trái vẽ lại mỗi lần đổi brain,
        đổi bộ lọc, tạo hội thoại - kéo theo hướng dẫn 4000 ký tự của từng project mỗi lượt là
        trả giá cho thứ không ai nhìn. Ở đó chỉ cần hai con số đếm.
        """
        p = self.get_project(project_id)
        if not p:
            return None
        # `rowid DESC` breaks added_at ties by insertion order: two adds in the same clock
        # tick (common on a fast Windows box) otherwise came back in whatever order SQLite
        # chose. Same tie-break in list_session_files / list_session_links.
        p["files"] = [dict(r) for r in self._read(
            "SELECT id, path, name, pinned, added_at FROM project_files "
            "WHERE project_id = ? ORDER BY pinned DESC, added_at DESC, rowid DESC", (project_id,))]
        p["links"] = [dict(r) for r in self._read(
            "SELECT id, url, label, pinned, added_at FROM project_links "
            "WHERE project_id = ? ORDER BY pinned DESC, added_at DESC, rowid DESC", (project_id,))]
        # 2026-11-13: what Javis learnt about the project, and the one-line description of each file and link.
        described = self.project_asset_notes(project_id)
        for kind, rows, key in (("file", p["files"], "path"), ("link", p["links"], "url")):
            for row in rows:
                row["description"] = (described.get((kind, str(row.get(key) or ""))) or {}).get("description", "")
        p["notes"] = self.list_project_notes(project_id)
        p["repos"] = self.list_project_repos(project_id)
        return p

    def update_project(self, project_id: str, *, name: Optional[str] = None,
                       icon: Optional[str] = None,
                       instructions: Optional[str] = None) -> None:
        """Đổi tên, icon và/hoặc hướng dẫn. Tham số None = không đụng tới; "" là GỠ."""
        sets, params = [], []
        if name is not None:
            n = (name or "").strip()[:80]
            if n:
                sets.append("name = ?")
                params.append(n)
        if icon is not None:
            sets.append("icon = ?")
            params.append(_sach_icon(icon))
        if instructions is not None:
            # Cắt NGAY LÚC LƯU, không chỉ lúc dựng prompt. Trần ở tầng prompt một mình thì kho
            # vẫn phình theo mỗi lần gõ, và người dùng thấy chữ mình lưu được nhưng Javis lặng
            # lẽ chỉ đọc một phần - kiểu hỏng không ai truy ra.
            sets.append("instructions = ?")
            params.append((instructions or "").strip()[:PROJECT_INSTRUCTIONS_MAX])
        if not sets:
            return
        sets.append("updated_at = ?")
        params += [time.time(), project_id]
        self._write(lambda c: c.execute(
            f"UPDATE projects SET {', '.join(sets)} WHERE id = ?", tuple(params)))

    def delete_project(self, project_id: str) -> int:
        """Xoá project và GỠ NHÃN các hội thoại về NULL. Trả số hội thoại được gỡ.

        Xoá project KHÔNG xoá hội thoại. Người dùng gom nhóm để đỡ rối, không phải để một cú
        bấm nhầm mất cả tháng trò chuyện - và không có đường hoàn tác nào cả.
        Cả hai bước trong MỘT transaction: gỡ nhãn xong mà xoá lỗi thì hội thoại mồ côi im lặng.
        """
        def _do(conn):
            cur = conn.execute("UPDATE sessions SET project_id = NULL WHERE project_id = ?",
                               (project_id,))
            n = cur.rowcount or 0
            # Tài liệu và link đi theo project (khác hội thoại - hội thoại chỉ bị gỡ nhãn).
            # Chúng KHÔNG có nghĩa gì ngoài project, để lại là rác mồ côi. Xoá ở đây, trong
            # CÙNG transaction, chứ không phải một lượt dọn riêng có thể không bao giờ chạy.
            conn.execute("DELETE FROM project_files WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM project_links WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM project_order WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM project_notes WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM project_asset_notes WHERE project_id = ?", (project_id,))
            # Only the project's list goes: the clones and each chat's branch stay (github_repos), never lost code.
            conn.execute("DELETE FROM project_repos WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return n
        return self._write(_do)

    # ── tài liệu & link của project ──
    #
    # Xoá ở đây là GỠ KHỎI PROJECT, không đụng file trên đĩa. File nằm trong brain và có đời
    # sống riêng; gỡ nhãn mà xoá luôn file thì một cú bấm nhầm mất dữ liệu thật.

    def add_project_file(self, project_id: str, path: str, name: str = "") -> Optional[str]:
        """Gắn một file có sẵn trong brain vào project. Trùng đường dẫn thì KHÔNG thêm lần hai.

        Đường dẫn phải được caller kiểm bằng rào path của brain TRƯỚC khi gọi (xem
        `main._safe_path`): kho này không biết brain nào, và không được đoán.
        """
        rel = (path or "").strip()
        if not rel:
            return None
        cu = self._read("SELECT id FROM project_files WHERE project_id = ? AND path = ?",
                        (project_id, rel))
        if cu:
            return str(cu[0]["id"])
        fid = uuid.uuid4().hex
        ten = (name or "").strip() or rel.replace("\\", "/").split("/")[-1]
        self._write(lambda c: c.execute(
            "INSERT INTO project_files (id, project_id, path, name, pinned, added_at) "
            "VALUES (?, ?, ?, ?, 0, ?)", (fid, project_id, rel, ten[:160], time.time())))
        return fid

    def all_project_file_paths(self) -> set:
        """MỌI đường dẫn đang được một project trỏ tới (gộp mọi project).

        Dùng cho media_gc: vùng cache media dọn theo tuổi, mà tài liệu gắn vào project thì
        phải sống lâu bằng project. Trả đường dẫn NHƯ ĐÃ LƯU (tương đối) - caller tự ghép
        với gốc của brain nó đang quét.
        """
        return {str(r["path"]) for r in self._read("SELECT DISTINCT path FROM project_files")
                if (r["path"] or "").strip()}

    def remove_project_file(self, project_id: str, file_id: str) -> bool:
        # Kèm project_id trong WHERE: id là uuid nên khó đụng, nhưng một route nhận id từ
        # client thì không được phép xoá bản ghi của project khác chỉ vì đoán trúng id.
        def _do(c):
            # The description is keyed by the stored path, so it goes first, while the row still says which path.
            c.execute("DELETE FROM project_asset_notes WHERE project_id = ? AND kind = 'file' AND ref IN "
                      "(SELECT path FROM project_files WHERE id = ? AND project_id = ?)",
                      (project_id, file_id, project_id))
            return c.execute("DELETE FROM project_files WHERE id = ? AND project_id = ?", (file_id, project_id))
        return bool(self._write(_do).rowcount)

    def set_project_file_pinned(self, project_id: str, file_id: str, pinned: bool) -> bool:
        return bool(self._write(lambda c: c.execute(
            "UPDATE project_files SET pinned = ? WHERE id = ? AND project_id = ?",
            (1 if pinned else 0, file_id, project_id))).rowcount)

    def add_project_link(self, project_id: str, url: str, label: str = "") -> Optional[str]:
        u = (url or "").strip()
        if not u:
            return None
        cu = self._read("SELECT id FROM project_links WHERE project_id = ? AND url = ?",
                        (project_id, u))
        if cu:
            return str(cu[0]["id"])
        lid = uuid.uuid4().hex
        self._write(lambda c: c.execute(
            "INSERT INTO project_links (id, project_id, url, label, pinned, added_at) "
            "VALUES (?, ?, ?, ?, 0, ?)",
            (lid, project_id, u[:2000], (label or "").strip()[:160], time.time())))
        return lid

    def remove_project_link(self, project_id: str, link_id: str) -> bool:
        def _do(c):
            c.execute("DELETE FROM project_asset_notes WHERE project_id = ? AND kind = 'link' AND ref IN "
                      "(SELECT url FROM project_links WHERE id = ? AND project_id = ?)",
                      (project_id, link_id, project_id))
            return c.execute("DELETE FROM project_links WHERE id = ? AND project_id = ?", (link_id, project_id))
        return bool(self._write(_do).rowcount)

    def set_project_link_pinned(self, project_id: str, link_id: str, pinned: bool) -> bool:
        return bool(self._write(lambda c: c.execute(
            "UPDATE project_links SET pinned = ? WHERE id = ? AND project_id = ?",
            (1 if pinned else 0, link_id, project_id))).rowcount)

    # ── what Javis learnt about a project (2026-11-13) ──
    #
    # Two kinds of row. A NOTE is one durable line about the project (a fact, a settled decision, a term). An ASSET
    # NOTE says in one line what an attached file or link holds, so the model picks the right document without
    # opening each one. Both are written by Javis while it works (tool `javis_project`) or by the owner in the
    # project drawer; the owner's rows are never dropped to make room.

    def list_project_notes(self, project_id: str) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._read(
            "SELECT id, kind, text, source, created_at, updated_at FROM project_notes "
            "WHERE project_id = ? ORDER BY created_at DESC, rowid DESC", (project_id,))]

    def add_project_note(self, project_id: str, text: str, *, kind: str = "fact", source: str = "javis",
                         session_id: str = "") -> Dict[str, Any]:
        """Save one note. Returns {"id", "created", "dropped"}; id is "" when nothing could be saved (empty text, or
        the project is full of the owner's own notes). The same note in other words of case or accents is one note:
        `created` is then False and the existing id comes back. `dropped` is the text of the note that made room."""
        line = _one_line(text, PROJECT_NOTE_MAX)
        norm = project_note_norm(line)
        if not line or not norm:
            return {"id": "", "created": False, "dropped": ""}
        kind = kind if kind in PROJECT_NOTE_KINDS else "fact"
        source = source if source in PROJECT_NOTE_SOURCES else "javis"

        def _do(c):
            old = c.execute("SELECT id FROM project_notes WHERE project_id = ? AND text_norm = ?",
                            (project_id, norm)).fetchone()
            if old:
                return {"id": str(old[0]), "created": False, "dropped": ""}
            dropped = ""
            count = c.execute("SELECT COUNT(*) FROM project_notes WHERE project_id = ?", (project_id,)).fetchone()[0]
            if count >= PROJECT_NOTES_CAP:
                oldest = c.execute(
                    "SELECT id, text FROM project_notes WHERE project_id = ? AND source = 'javis' "
                    "ORDER BY created_at ASC, rowid ASC LIMIT 1", (project_id,)).fetchone()
                if not oldest:
                    return {"id": "", "created": False, "dropped": ""}
                c.execute("DELETE FROM project_notes WHERE id = ?", (oldest[0],))
                dropped = str(oldest[1])
            nid, now = uuid.uuid4().hex[:8], time.time()
            c.execute("INSERT INTO project_notes (id, project_id, kind, text, text_norm, source, session_id, "
                      "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (nid, project_id, kind, line, norm, source, (session_id or "")[:200] or None, now, now))
            return {"id": nid, "created": True, "dropped": dropped}
        return self._write(_do)

    def update_project_note(self, project_id: str, note_id: str, *, text: Optional[str] = None,
                            kind: Optional[str] = None, source: Optional[str] = None) -> bool:
        """Rewrite a note. `source` is passed when the OWNER edits: the note is then theirs and is never dropped."""
        sets, params = [], []
        if text is not None:
            line = _one_line(text, PROJECT_NOTE_MAX)
            norm = project_note_norm(line)
            if not line or not norm:
                return False
            sets += ["text = ?", "text_norm = ?"]
            params += [line, norm]
        if kind in PROJECT_NOTE_KINDS:
            sets.append("kind = ?")
            params.append(kind)
        if source in PROJECT_NOTE_SOURCES:
            sets.append("source = ?")
            params.append(source)
        if not sets:
            return False
        sets.append("updated_at = ?")
        params += [time.time(), note_id, project_id]
        return bool(self._write(lambda c: c.execute(
            f"UPDATE project_notes SET {', '.join(sets)} WHERE id = ? AND project_id = ?", tuple(params))).rowcount)

    def remove_project_note(self, project_id: str, note_id: str) -> bool:
        return bool(self._write(lambda c: c.execute(
            "DELETE FROM project_notes WHERE id = ? AND project_id = ?", (note_id, project_id))).rowcount)

    def project_asset_notes(self, project_id: str) -> Dict[tuple, Dict[str, Any]]:
        """{(kind, ref): {"description", "source"}} of a project; kind is "file" or "link", ref the path or URL."""
        return {(str(r["kind"]), str(r["ref"])): {"description": str(r["description"]), "source": str(r["source"])}
                for r in self._read("SELECT kind, ref, description, source FROM project_asset_notes "
                                    "WHERE project_id = ?", (project_id,))}

    def set_project_asset_note(self, project_id: str, kind: str, ref: str, description: str,
                               source: str = "javis") -> bool:
        """Describe one attached file or link in one line; an empty description removes it. False when the project
        has no such file or link: a description of something that is not attached would never be shown."""
        if kind not in ("file", "link"):
            return False
        ref = str(ref or "").strip()
        table, column = ("project_files", "path") if kind == "file" else ("project_links", "url")
        if not ref or not self._read(f"SELECT 1 FROM {table} WHERE project_id = ? AND {column} = ?",
                                     (project_id, ref)):
            return False
        line = _one_line(description, PROJECT_ASSET_NOTE_MAX)
        source = source if source in PROJECT_NOTE_SOURCES else "javis"
        if not line:
            self._write(lambda c: c.execute(
                "DELETE FROM project_asset_notes WHERE project_id = ? AND kind = ? AND ref = ?",
                (project_id, kind, ref)))
            return True
        self._write(lambda c: c.execute(
            "INSERT INTO project_asset_notes (project_id, kind, ref, description, source, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, kind, ref) DO UPDATE SET "
            "description = excluded.description, source = excluded.source, updated_at = excluded.updated_at",
            (project_id, kind, ref, line, source, time.time())))
        return True

    # ── GitHub repos of a project (2026-11-15) ──
    #
    # The list only. Cloning, the chat's worktree and the push all stay in github_repos; this store keeps which repos
    # the project's chats should work on. Removing one here never touches a clone or a chat that already has it.

    def list_project_repos(self, project_id: str) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._read(
            "SELECT full_name, added_at FROM project_repos WHERE project_id = ? ORDER BY added_at, rowid",
            (project_id,))]

    def project_repo_names(self, project_id: str) -> List[str]:
        return [str(r["full_name"]) for r in self.list_project_repos(project_id) if r.get("full_name")]

    def set_project_repos(self, project_id: str, full_names: List[str]) -> Dict[str, List[str]]:
        """Make the project's repo list exactly `full_names` (already checked by the caller), case-insensitively.
        A repo kept keeps its place and its `added_at`. Returns {"added": [...], "removed": [...]}."""
        wanted: List[str] = []
        for n in full_names or []:
            n = str(n or "").strip()
            if n and n.lower() not in {w.lower() for w in wanted}:
                wanted.append(n)
        wanted = wanted[:PROJECT_REPOS_MAX]
        have = self.project_repo_names(project_id)
        added = [n for n in wanted if n.lower() not in {h.lower() for h in have}]
        removed = [h for h in have if h.lower() not in {n.lower() for n in wanted}]

        def go(c):
            for h in removed:
                c.execute("DELETE FROM project_repos WHERE project_id = ? AND full_name = ?", (project_id, h))
            now = time.time()
            for i, n in enumerate(added):
                c.execute("INSERT OR IGNORE INTO project_repos (project_id, full_name, added_at) VALUES (?, ?, ?)",
                          (project_id, n, now + i * 1e-6))
        if added or removed:
            self._write(go)
        return {"added": added, "removed": removed}

    # ── tài liệu & link người dùng TỰ GẮN vào một cuộc trò chuyện ──
    #
    # Song sinh với bộ hàm project ngay trên, và cố ý giống hệt về hình dạng: cùng một ngăn
    # kéo trên giao diện vẽ cả hai, nên hai bộ API mà lệch nhau là chỗ nào cũng phải rẽ nhánh.
    # Khác đúng một điểm: khoá ngoại lo phần xoá theo, nên không có `delete_session_assets`.

    def list_session_files(self, session_id: str) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._read(
            "SELECT id, path, name, pinned, added_at FROM session_files "
            "WHERE session_id = ? ORDER BY pinned DESC, added_at DESC, rowid DESC", (session_id,))]

    def list_session_links(self, session_id: str) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._read(
            "SELECT id, url, label, pinned, added_at FROM session_links "
            "WHERE session_id = ? ORDER BY pinned DESC, added_at DESC, rowid DESC", (session_id,))]

    def add_session_file(self, session_id: str, path: str, name: str = "") -> Optional[str]:
        """Gắn một file có sẵn trong brain vào cuộc trò chuyện. Trùng đường dẫn thì trả id cũ.

        Đường dẫn phải được caller kiểm bằng rào path của brain TRƯỚC khi gọi (xem
        `main._safe_path`): kho này không biết brain nào, và không được đoán.
        """
        rel = (path or "").strip()
        if not rel:
            return None
        cu = self._read("SELECT id FROM session_files WHERE session_id = ? AND path = ?",
                        (session_id, rel))
        if cu:
            return str(cu[0]["id"])
        if len(self.list_session_files(session_id)) >= SESSION_ASSETS_MAX:
            return None
        fid = uuid.uuid4().hex
        ten = (name or "").strip() or rel.replace("\\", "/").split("/")[-1]
        self._write(lambda c: c.execute(
            "INSERT INTO session_files (id, session_id, path, name, pinned, added_at) "
            "VALUES (?, ?, ?, ?, 0, ?)", (fid, session_id, rel, ten[:160], time.time())))
        return fid

    def remove_session_file(self, session_id: str, file_id: str) -> bool:
        # Kèm session_id trong WHERE vì id đến từ client: đoán trúng một uuid không được phép
        # thành quyền xoá bản ghi của cuộc khác.
        def _do(c):
            c.execute("DELETE FROM session_asset_notes WHERE session_id = ? AND kind = 'file' AND ref IN "
                      "(SELECT path FROM session_files WHERE id = ? AND session_id = ?)",
                      (session_id, file_id, session_id))
            return c.execute("DELETE FROM session_files WHERE id = ? AND session_id = ?", (file_id, session_id))
        return bool(self._write(_do).rowcount)

    def set_session_file_pinned(self, session_id: str, file_id: str, pinned: bool) -> bool:
        return bool(self._write(lambda c: c.execute(
            "UPDATE session_files SET pinned = ? WHERE id = ? AND session_id = ?",
            (1 if pinned else 0, file_id, session_id))).rowcount)

    def add_session_link(self, session_id: str, url: str, label: str = "") -> Optional[str]:
        u = (url or "").strip()
        if not u:
            return None
        cu = self._read("SELECT id FROM session_links WHERE session_id = ? AND url = ?",
                        (session_id, u))
        if cu:
            return str(cu[0]["id"])
        if len(self.list_session_links(session_id)) >= SESSION_ASSETS_MAX:
            return None
        lid = uuid.uuid4().hex
        self._write(lambda c: c.execute(
            "INSERT INTO session_links (id, session_id, url, label, pinned, added_at) "
            "VALUES (?, ?, ?, ?, 0, ?)",
            (lid, session_id, u[:2000], (label or "").strip()[:160], time.time())))
        return lid

    def remove_session_link(self, session_id: str, link_id: str) -> bool:
        def _do(c):
            c.execute("DELETE FROM session_asset_notes WHERE session_id = ? AND kind = 'link' AND ref IN "
                      "(SELECT url FROM session_links WHERE id = ? AND session_id = ?)",
                      (session_id, link_id, session_id))
            return c.execute("DELETE FROM session_links WHERE id = ? AND session_id = ?", (link_id, session_id))
        return bool(self._write(_do).rowcount)

    def session_asset_notes(self, session_id: str) -> Dict[tuple, Dict[str, Any]]:
        """{(kind, ref): {"description", "source"}} of the documents attached to a chat (2026-11-13)."""
        return {(str(r["kind"]), str(r["ref"])): {"description": str(r["description"]), "source": str(r["source"])}
                for r in self._read("SELECT kind, ref, description, source FROM session_asset_notes "
                                    "WHERE session_id = ?", (session_id,))}

    def set_session_asset_note(self, session_id: str, kind: str, ref: str, description: str,
                               source: str = "javis") -> bool:
        """Twin of `set_project_asset_note` for a chat's attached documents (a team's documents live there)."""
        if kind not in ("file", "link"):
            return False
        ref = str(ref or "").strip()
        table, column = ("session_files", "path") if kind == "file" else ("session_links", "url")
        if not ref or not self._read(f"SELECT 1 FROM {table} WHERE session_id = ? AND {column} = ?",
                                     (session_id, ref)):
            return False
        line = _one_line(description, PROJECT_ASSET_NOTE_MAX)
        source = source if source in PROJECT_NOTE_SOURCES else "javis"
        if not line:
            self._write(lambda c: c.execute(
                "DELETE FROM session_asset_notes WHERE session_id = ? AND kind = ? AND ref = ?",
                (session_id, kind, ref)))
            return True
        self._write(lambda c: c.execute(
            "INSERT INTO session_asset_notes (session_id, kind, ref, description, source, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(session_id, kind, ref) DO UPDATE SET "
            "description = excluded.description, source = excluded.source, updated_at = excluded.updated_at",
            (session_id, kind, ref, line, source, time.time())))
        return True

    def set_session_link_pinned(self, session_id: str, link_id: str, pinned: bool) -> bool:
        return bool(self._write(lambda c: c.execute(
            "UPDATE session_links SET pinned = ? WHERE id = ? AND session_id = ?",
            (1 if pinned else 0, link_id, session_id))).rowcount)

    def all_session_file_paths(self) -> set:
        """MỌI đường dẫn đang được một CUỘC TRÒ CHUYỆN trỏ tới (gộp mọi cuộc).

        Cùng vai với `all_project_file_paths`: media_gc dọn vùng cache theo tuổi, mà tài liệu
        người dùng gắn tay vào một cuộc thì phải sống lâu bằng cuộc đó.
        """
        return {str(r["path"]) for r in self._read("SELECT DISTINCT path FROM session_files")
                if (r["path"] or "").strip()}

    def rename(self, session_id: str, title: str) -> None:
        self._write(lambda c: c.execute(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
            ((title or "").strip()[:120], time.time(), session_id),
        ))

    def delete(self, session_id: str) -> bool:
        # ON DELETE CASCADE xoá messages; trigger dọn messages_fts.
        def _del(c):
            import cloud_store
            # Admission and deletion share this writer. A send can land during the route's file scan.
            latest = c.execute("SELECT status FROM cloud_runs WHERE sid=? ORDER BY created_at DESC LIMIT 1",
                               (session_id,)).fetchone()
            if latest and latest["status"] in cloud_store.ACTIVE:
                return False
            c.execute("DELETE FROM pin_order WHERE session_id = ?", (session_id,))   # 0.454.0
            c.execute("DELETE FROM session_read WHERE session_id = ?", (session_id,))
            c.execute("DELETE FROM session_prefs WHERE session_id = ?", (session_id,))
            c.execute("DELETE FROM session_users WHERE session_id = ?", (session_id,))
            c.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            return True
        return self._write(_del)

    def message_texts(self, session_id: str) -> List[tuple]:
        """(ts, text) of every message of one chat, its tool calls included (chat_delete_files reads the files it
        brought)."""
        rows = self._read("SELECT ts, content, tool_calls_json FROM messages WHERE session_id = ?", (session_id,))
        return [(r[0], (r[1] or "") + "\n" + (r[2] or "")) for r in rows]

    def texts_mentioning(self, needle: str, since: float = 0.0) -> List[tuple]:
        """(ts, text) of the messages of EVERY chat written at or after `since` that contain `needle`, tool calls
        included. The time test comes first, so only recent messages are searched for the text."""
        if not needle:
            return []
        rows = self._read("SELECT ts, content, tool_calls_json FROM messages WHERE ts >= ? "
                          "AND (instr(content, ?) > 0 OR instr(tool_calls_json, ?) > 0)",
                          (float(since), needle, needle))
        return [(r[0], (r[1] or "") + "\n" + (r[2] or "")) for r in rows]

    def archive(self, session_id: str, archived: bool = True) -> None:
        # updated_at stays (2026-11-09): archiving is not activity, so a chat brought back sits at its own date in the
        # list instead of jumping to the top as if someone had just written in it.
        self._write(lambda c: c.execute(
            "UPDATE sessions SET archived = ? WHERE id = ?",
            (1 if archived else 0, session_id),
        ))

    def archive_stale(self, channel: str, before_ts: float) -> int:
        """Tự cất các phiên NGUỘI của 1 kênh vào kho lưu (archived=1). Trả số phiên đã cất.

        Kênh nhắn tin (Telegram) xoay phiên liên tục nên danh sách hội thoại phình theo
        thời gian dù mỗi phiên đều nhỏ. Cất phiên cũ đi cho thanh bên còn đọc được; dữ
        liệu KHÔNG mất - vẫn tra được qua search và qua list_sessions(include_archived=True).
        """
        def _do(conn):
            cur = conn.execute(
                "UPDATE sessions SET archived = 1 "
                "WHERE channel = ? AND archived = 0 AND updated_at < ?",
                (channel, float(before_ts)),
            )
            return cur.rowcount or 0
        return self._write(_do)

    def relabel_channel(self, session_id: str, old: str, new: str) -> bool:
        """Move one conversation from channel `old` to `new`, only while it is still on `old` (2026-11-08: an admin
        channel's agent chat made before it carried its agent, so it shows in that agent's history). True if moved."""
        def _do(conn):
            cur = conn.execute("UPDATE sessions SET channel = ? WHERE id = ? AND channel = ?",
                               (str(new), str(session_id), str(old)))
            return bool(cur.rowcount)
        return self._write(_do)

    def set_compact(self, session_id: str, summary: str, count: int) -> None:
        """Lưu tóm tắt nén hội thoại: summary phủ `count` message user/assistant đầu phiên."""
        self._write(lambda c: c.execute(
            "UPDATE sessions SET compact_summary = ?, compact_count = ? WHERE id = ?",
            (summary, int(count), session_id),
        ))

    def set_last_input_tokens(self, session_id: str, tokens: int) -> None:
        """Ghi token VÀO của lượt vừa xong. Xem cột cùng tên ở phần migration."""
        self._write(lambda c: c.execute(
            "UPDATE sessions SET last_input_tokens = ? WHERE id = ?",
            (max(0, int(tokens or 0)), session_id),
        ))

    def set_last_context_input_tokens(self, session_id: str, tokens: int, provider: str = "codex") -> None:
        """Input of the LAST model request, measured by the engine. Never a turn total.

        Written only from a real per-request measurement (see subscription_usage). Rotation
        reads it in place of last_input_tokens, which sums every request of a tool loop.
        """
        self._write(lambda c: c.execute(
            "INSERT INTO subscription_request_context(session_id,provider,input_tokens) "
            "SELECT id,?,? FROM sessions WHERE id=? ON CONFLICT(session_id) DO UPDATE "
            "SET provider=excluded.provider,input_tokens=excluded.input_tokens",
            (provider, max(0, int(tokens or 0)), session_id),
        ))

    def clear_last_context_input_tokens(self, session_id: str, provider: str = "codex") -> None:
        self._write(lambda c: subscription_context_store.clear(c, session_id, provider))

    def reply_activity(self, session_id: str) -> Tuple[float, int]:
        """(time of the newest assistant message, characters of user and assistant text) of a conversation.

        What the cold-cache rule (compaction.cold_cache_rotates) needs to decide without loading the transcript: how
        long the thread has been idle, and how large a fresh thread seeded from the transcript would be. One indexed
        aggregate, so it stays cheap on a chat with thousands of messages."""
        rows = self._read(
            "SELECT MAX(CASE WHEN role = 'assistant' THEN ts END), "
            "COALESCE(SUM(LENGTH(content)), 0) FROM messages "
            "WHERE session_id = ? AND role IN ('user', 'assistant')",
            (session_id,),
        )
        if not rows:
            return 0.0, 0
        last, chars = rows[0][0], rows[0][1]
        return float(last or 0.0), int(chars or 0)

    def mark_thread_rotated(self, session_id: str) -> None:
        """Ghi mốc msg_count lúc vừa xoay mạch. Xem cột thread_rotated_msg ở migration."""
        self._write(lambda c: c.execute(
            "UPDATE sessions SET thread_rotated_msg = msg_count WHERE id = ?",
            (session_id,),
        ))

    def set_cli_session_id(self, session_id: str, cli_session_id: str) -> None:
        """Gắn mạch native của Claude Code. Truyền rỗng KHÔNG xoá - dùng clear_cli_session_id().

        Cái bẫy này đã cắn thật: `set_cli_session_id(sid, "")` được gọi ở đường tắt với ý
        định XOÁ mạch, và cả một comment dài bên đó giải thích vì sao phải xoá. Nhưng dòng
        `if not ...: return` ngay dưới làm nó thành lệnh rỗng, im lặng. Hệ quả: lượt Claude
        kế tiếp nối lại đúng cái mạch KHÔNG chứa lượt vừa rồi.
        """
        if not cli_session_id:
            return

        def _ghi(c):
            row = c.execute("SELECT cli_session_id FROM sessions WHERE id=?", (session_id,)).fetchone()
            if row and row[0] != cli_session_id:
                subscription_context_store.clear(c, session_id, "claude-code")
            ts = time.time()
            c.execute(
                "UPDATE sessions SET cli_session_id = ?, updated_at = ? WHERE id = ?",
                (cli_session_id, ts, session_id),
            )
            c.execute(
                "INSERT OR IGNORE INTO cli_session_history(cli_session_id, session_id, bound_at)"
                " VALUES(?,?,?)",
                (cli_session_id, session_id, ts),
            )
        self._write(_ghi)

    def set_codex_thread_id(self, session_id: str, thread_id: str) -> None:
        """Gắn thread native của Codex vào hội thoại dashboard để lượt sau resume đúng mạch."""
        if not thread_id:
            return
        def _ghi(c):
            row = c.execute("SELECT codex_thread_id FROM sessions WHERE id=?", (session_id,)).fetchone()
            if row and row[0] != thread_id:
                # The measurement described the previous thread, not this one.
                subscription_context_store.clear(c, session_id, "codex")
            c.execute("UPDATE sessions SET codex_thread_id = ?, updated_at = ? WHERE id = ?",
                      (thread_id, time.time(), session_id))
        self._write(_ghi)

    def clear_codex_thread_id(self, session_id: str) -> None:
        """Thread Codex thành stale khi provider khác chen lượt vào cùng hội thoại."""
        def _xoa(c):
            c.execute("UPDATE sessions SET codex_thread_id = NULL "
                      "WHERE id = ? AND codex_thread_id IS NOT NULL", (session_id,))
            subscription_context_store.clear(c, session_id, "codex")
        self._write(_xoa)

    def clear_cli_session_id(self, session_id: str) -> None:
        """Mạch Claude Code thành stale khi engine khác chen một lượt vào cùng hội thoại."""
        def clear(c):
            c.execute("UPDATE sessions SET cli_session_id = NULL "
                      "WHERE id = ? AND cli_session_id IS NOT NULL", (session_id,))
            subscription_context_store.clear(c, session_id, "claude-code")
        self._write(clear)


    def set_grok_session_id(self, session_id: str, grok_id: str) -> None:
        """Gắn mạch native của Grok Build CLI vào hội thoại để lượt sau `--resume` đúng chỗ."""
        if not grok_id:
            return
        self._write(lambda c: c.execute(
            "UPDATE sessions SET grok_session_id = ?, updated_at = ? WHERE id = ?",
            (grok_id, time.time(), session_id),
        ))

    def clear_grok_session_id(self, session_id: str) -> None:
        self._write(lambda c: c.execute(
            "UPDATE sessions SET grok_session_id = NULL "
            "WHERE id = ? AND grok_session_id IS NOT NULL",
            (session_id,),
        ))

    def set_agy_conversation_id(self, session_id: str, conversation_id: str) -> None:
        """The Antigravity conversation of this chat, resumed by the next turn (agy_warm.py). Stored in
        AGY_THREAD_COLUMN, the column Gemini CLI used before it was removed."""
        if not conversation_id:
            return
        self._write(lambda c: c.execute(
            f"UPDATE sessions SET {AGY_THREAD_COLUMN} = ?, updated_at = ? WHERE id = ?",
            (conversation_id, time.time(), session_id),
        ))

    def clear_agy_conversation_id(self, session_id: str) -> None:
        self._write(lambda c: c.execute(
            f"UPDATE sessions SET {AGY_THREAD_COLUMN} = NULL "
            f"WHERE id = ? AND {AGY_THREAD_COLUMN} IS NOT NULL",
            (session_id,),
        ))

    # ── mạch native của các engine giữ phiên ──
    #
    # Nhãn engine -> cột giữ mạch. Engine KHÔNG có mặt ở bảng này (mọi engine API; Antigravity
    # CLI giữ mạch từ 2026-11-24) không giữ mạch riêng: chúng dựng lại ngữ cảnh từ transcript ở MỌI lượt nên
    # không bao giờ stale. Thêm engine giữ phiên mới thì thêm một dòng ở đây, đừng rải thêm
    # một lệnh clear nữa vào main.py - đó chính là cách bảng này bị bỏ sót hai engine.
    _MACH_NATIVE = {"cli": "cli_session_id",
                    "codex": "codex_thread_id",
                    "grok-cli": "grok_session_id",
                    "antigravity-cli": AGY_THREAD_COLUMN}

    def clear_native_threads(self, session_id: str, keep: str = "") -> List[str]:
        """Vô hiệu mạch native của MỌI engine, TRỪ engine `keep` đang chạy lượt này.

        BẤT BIẾN: một mạch native chỉ còn đúng khi nó chứa TOÀN BỘ hội thoại. Ngay khi một
        lượt được engine khác xử lý, mạch của mọi engine còn lại thiếu đúng lượt đó. Nối tiếp
        một mạch như vậy là engine trả lời với bản ghi khuyết - người dùng thấy nó "quên"
        đoạn giữa rồi nói lạc đề.

        Trả về tên các cột vừa dọn, để chỗ gọi ghi vào nhật ký chạy mà lần sau còn soi được.
        """
        da_don: List[str] = []
        cot_giu = self._MACH_NATIVE.get(str(keep or ""), "")
        row = self.get_session(session_id) or {}
        for nhan, cot in self._MACH_NATIVE.items():
            if cot == cot_giu or not (row.get(cot) or ""):
                continue
            if cot == "codex_thread_id":
                self.clear_codex_thread_id(session_id)    # also drops its request measurement
            elif cot == "cli_session_id":
                self.clear_cli_session_id(session_id)
            else:
                self._write(lambda c, _cot=cot: c.execute(
                    f"UPDATE sessions SET {_cot} = NULL WHERE id = ? AND {_cot} IS NOT NULL",
                    (session_id,),
                ))
            da_don.append(nhan)
        return da_don

    # ── auto-title ──

    def auto_title(self, session_id: str, first_user_message: str) -> Optional[str]:
        """Đặt title từ câu hỏi đầu nếu phiên chưa có title."""
        sess = self.get_session(session_id)
        if not sess or (sess.get("title") or "").strip():
            return None
        title = title_from_message(first_user_message)
        if not title:
            return None
        self.rename(session_id, title)
        return title

    def name_group_session(self, session_id: str, group_name: str) -> bool:
        """Phiên của bot trong NHÓM mang tên NHÓM (chủ dự án 2026-09-30): cả nhóm dùng chung một mạch, nên tên theo
        tin đầu ("[Minh Quý] @Javis Vũ hầy") chỉ nói người nhắn đầu tiên và các phiên trong lịch sử Agent nhìn giống
        hệt nhau. Chỉ đặt khi phiên chưa có tên (không ghi đè tên chủ tự đặt) và tên nhóm đã biết: nhóm mới có lúc chưa
        có tiêu đề, lượt sau gọi lại là đặt kịp. Trả True nếu vừa đặt."""
        name = " ".join(str(group_name or "").split())[:80]
        sess = self.get_session(session_id) if name else None
        if not sess or (sess.get("title") or "").strip():
            return False
        self.rename(session_id, name)
        return True

    # ── search ──

    @staticmethod
    def _sanitize_fts(query: str) -> str:
        """Bỏ ký tự FTS5-special có thể raise (hermes_state.py:3780)."""
        q = (query or "").strip()
        if not q:
            return ""
        if q.count('"') % 2 != 0:
            q = q.replace('"', "")
        for ch in ("(", ")", ":", "^", "{", "}", "[", "]"):
            q = q.replace(ch, " ")
        return q.strip()

    def search(self, query: str, limit: int = 30,
               brain: Any = None, channel: Optional[str] = None,
               also_channels: Optional[List[str]] = None, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Full-text search nội dung mọi hội thoại. FTS5 nếu có, fallback LIKE.

        `user_id` (2026-12-31): only the chats of this account (`session_users`), and only their words and Javis's
        answers. A malformed id or the owner's finds nothing. None is the owner's search, as before.

        `brain` nhận cả danh sách bí danh, cùng luật với `list_sessions`.

        Without `user_id` only the owner's own chats, like every list here (OWNERS_CHAT_SQL).

        `channel`: bỏ trống = tìm trong MỌI kênh (giữ nguyên hành vi cũ của thanh tìm ở trang
        Trò chuyện); có giá trị = chỉ đúng kênh đó, cho ô tìm ở cột lịch sử của một cộng sự -
        ở đó mà trả về hội thoại của cả brain thì bấm vào là nhảy ra khỏi trợ lý đang mở.

        Mỗi kết quả mang `pinned` và hội thoại đã ghim đứng trước (0.223.0): kết quả tìm có nút ghim như danh sách."""
        q = (query or "").strip()
        if not q:
            return []

        _bcond, _bparams = loc_brain(brain)
        owners = "" if user_id is not None else f" AND {self._owners_only()}"     # an account's chats: below
        brain_clause = owners + ((" AND " + _bcond) if _bcond else "")
        ch = str(channel or "").strip()
        if ch:
            chs = [ch] + [c for c in (also_channels or []) if c and c != ch]
            if len(chs) == 1:
                brain_clause += " AND s.channel = ?"
            else:
                brain_clause += " AND s.channel IN (%s)" % ",".join("?" * len(chs))
            _bparams = list(_bparams) + chs
        else:
            # Tìm chung (thanh tìm của khung chat chính) không trả phiên nhóm chat team: mở ra ở khung chat chính là chat
            # vào phiên nhóm bằng bộ não chính, lẫn với tin của các thành viên.
            brain_clause += (" AND COALESCE(s.channel, '') NOT LIKE 'team:%'"
                             " AND COALESCE(s.channel, '') NOT LIKE 'teammate:%'")
        if user_id is not None:
            uid = identity.creator(user_id)
            if not uid:
                return []
            brain_clause += (" AND m.role IN ('user', 'assistant') AND EXISTS (SELECT 1 FROM session_users su "
                             "WHERE su.session_id = s.id AND su.user_id = ?)")
            _bparams = list(_bparams) + [uid]
        if self._fts_enabled:
            fts_q = self._sanitize_fts(q)
            if fts_q:
                sql = f"""
                    SELECT m.session_id, m.role, m.ts,
                           snippet(messages_fts, 0, '>>>', '<<<', '…', 12) AS snippet,
                           s.title, s.brain, s.engine, s.updated_at, COALESCE(s.pinned, 0) AS pinned,
                           COALESCE(s.archived, 0) AS archived, s.project_id, s.channel, {ON_CLOUD_SQL} AS on_cloud
                    FROM messages_fts
                    JOIN messages m ON m.id = messages_fts.rowid
                    JOIN sessions s ON s.id = m.session_id
                    WHERE messages_fts MATCH ?{brain_clause}
                    ORDER BY pinned DESC, rank
                    LIMIT ?
                """
                params = [fts_q] + list(_bparams) + [limit]
                try:
                    return [dict(r) for r in self._read(sql, tuple(params))]
                except sqlite3.OperationalError:
                    pass  # MATCH lỗi dù đã sanitize -> rơi xuống LIKE

        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{esc}%"
        sql = f"""
            SELECT m.session_id, m.role, m.ts,
                   substr(m.content, max(1, instr(m.content, ?) - 30), 120) AS snippet,
                   s.title, s.brain, s.engine, s.updated_at, COALESCE(s.pinned, 0) AS pinned,
                   COALESCE(s.archived, 0) AS archived, s.project_id, s.channel, {ON_CLOUD_SQL} AS on_cloud
            FROM messages m
            JOIN sessions s ON s.id = m.session_id
            WHERE m.content LIKE ? ESCAPE '\\'{brain_clause}
            ORDER BY pinned DESC, m.ts DESC
            LIMIT ?
        """
        params = [q, like] + list(_bparams) + [limit]
        return [dict(r) for r in self._read(sql, tuple(params))]

    def close(self) -> None:
        self._closed = True
        with self._rconns_lock:
            for c in list(self._rconns):
                try:
                    c.close()
                except Exception:
                    pass
            self._rconns = weakref.WeakSet()
        with self._lock:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except Exception:
                pass
            self._conn.close()


class _ReaderConn(sqlite3.Connection):
    """A per-thread read connection (SessionStore._read_conn). A subclass only so it can be weakly referenced."""


class _ReaderKeeper:
    """Lives in a thread's local storage next to its reader and closes the reader when the thread ends."""

    __slots__ = ("store", "conn")

    def __init__(self, store: "SessionStore", conn: sqlite3.Connection):
        self.store = weakref.ref(store)
        self.conn = conn

    def __del__(self):
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001 - never raise from a finalizer
            pass
        st = self.store()
        if st is not None:
            st._reader_gone()


# Singleton toàn process (1 connection + app-lock).
_store: Optional[SessionStore] = None
_store_lock = threading.Lock()


def get_store() -> SessionStore:
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = SessionStore()
    return _store
