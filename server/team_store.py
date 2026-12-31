"""Kho nhóm chat team (`team.sqlite3`): nhóm, thành viên, sự kiện, bước nội bộ của việc nhóm, sổ lượt, khoá bận theo agent.

Thiết kế: docs/superpowers/specs/2026-10-13-team-chat-design.md mục 5.2. Việc cấp nhóm (hàng đợi, thứ tự, Ưu tiên) nằm ở
làn `team` của bảng `tasks` trong `kanban.sqlite3` (task_store.py), KHÔNG ở đây: CAS hàng đợi và bước nhận việc cần
cùng một giao dịch. Kho này giữ phần còn lại.

- Danh tính thành viên là `agent_key` bền do host cấp (sổ danh tính của resonance_store, `agent_register`), không phải
  slug: agent mới cùng tên không là thành viên và không nhận việc cũ.
- Bước (`team_steps`) là bước NỘI BỘ của một việc nhóm (lập kế hoạch, làm, hỗ trợ, tổng hợp, trả lời), không phải việc
  cấp nhóm. Nhận bước bằng CAS `queued -> running`, mỗi bước chạy tối đa một lần.
- Sổ lượt (`team_turns`) có một dòng cho MỖI lời gọi model: giữ chỗ trước khi dựng engine, ghi mốc gọi engine ngay
  trước lời gọi; trước mốc thì hoàn được, sau mốc thì luôn tính (kể cả lỗi, hết giờ, huỷ, restart).
- Khoá bận (`agent_busy`) đảm bảo một agent chạy tối đa một lượt cùng lúc trong MỘT nhóm (D3, nới ở 0.257.0: trước đó là
  trên cả máy), có hạn để tự nhả khi tiến trình chết. Nhịp chủ động và xem xét vẫn giữ trọn agent.
"""
from __future__ import annotations

import json
import math
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Optional

import config as cfgmod
import team_migration

# Trần mặc định ở chế độ Quyền giới hạn (spec 12.3, D7). Toàn quyền (T3) đọc và ghi đè theo nhóm.
DEFAULT_CAPS = {
    "task_turns": 12,          # lượt model mỗi việc
    "task_steps": 8,           # bước mỗi việc
    "help_depth": 2,           # độ sâu nhờ hỗ trợ
    "no_progress": 2,          # lượt không tiến triển liên tiếp của một bước
    "mentions": 3,             # @ mỗi tin
    "daily_turns": None,       # lượt mỗi nhóm mỗi ngày: không giới hạn từ 17/11/2026 (xem FIXED_CAPS)
    "running_jobs": None,      # việc chạy cùng lúc mỗi nhóm: không giới hạn từ 17/11/2026 (xem FIXED_CAPS)
    "busy_wait_s": 1800,       # chờ khoá bận trước khi báo chặn
    # T3 phần J (0.156.0, thiết kế mục 9): lượt phán xử theo lô mỗi nhóm mỗi ngày (tách khỏi daily_turns), số người tự lên
    # tiếng mỗi tin (`K`, 0 = tắt), chế độ phán xử khi Cộng hưởng của agent tắt (1 = lọc code + lô, 0 = chỉ lọc code).
    "judge_daily": 40,
    "volunteer_k": 1,
    "judge_off_batch": 1,
    # 0.260.0 (chủ 20/10/2026): các người được @ trong một tin trả lời CÙNG LÚC (1) hay lần lượt theo thứ tự @ (0, người sau
    # đọc được câu của người trước, như trước 0.260.0).
    "reply_parallel": 1,
    # 0.452.0 (owner, 04/11/2026: a team must run its own loop): jobs a member answering the owner in the chat may open
    # per day, coordinated by the leader like any job (0 = off: the leader only proposes, the owner presses Create job).
    "auto_jobs": 5,
    # Owner, 2026-11-30: members put an emoji on a message on their own, picked by the judge batch that already runs (no
    # extra model call). This many members at most on one message; 0 = off.
    "react_k": 2,
}
# Trần chủ nhóm đổi được (POST /teams/{id}/caps). GOAL T1 mục 9 (bảng giới hạn): `running_jobs` và `no_progress` vẫn nằm
# trong DEFAULT_CAPS để hiện và để đọc dòng cũ, nhưng do MÁY CHỦ cố định:
# - running_jobs: bộ điều phối giữ đúng một việc chạy mỗi nhóm (pool chung bỏ qua nhóm đã có việc chạy, review T1 R8), nên
#   số > 1 trước đây nhận được mà không bao giờ có tác dụng. Chọn thay đổi nhỏ và an toàn: bỏ khỏi trần chỉnh được, hiện là
#   giới hạn kỹ thuật, thay vì mở song song trong một nhóm (đụng khoá bận theo agent, thứ tự hàng đợi, ngữ cảnh chung).
# - no_progress: bộ chạy dừng ở hai kết quả GIỐNG HỆT liên tiếp (so sha), con số không được đọc ở đâu.
OWNER_CAPS = ("task_turns", "task_steps", "help_depth", "mentions", "busy_wait_s", "judge_daily",
              "volunteer_k", "judge_off_batch", "reply_parallel", "auto_jobs", "react_k")
# Trần có lựa chọn "Không giới hạn" (lưu `None`, không thay bằng số lớn). Bộ chạy đọc `None` là không chặn.
UNLIMITED_CAPS = ("task_turns", "task_steps", "help_depth", "judge_daily")
# Giá trị lớn nhất của các ô không phải trần lượt (T3 J): K tối đa 5 người, chế độ phán xử là 0 hay 1.
CAP_MAX = {"volunteer_k": 5, "judge_off_batch": 1, "reply_parallel": 1, "auto_jobs": 50, "react_k": 8}
# 2026-11-12 (a customer: two assistants with two different jobs ran one after the other): a team now runs up to three
# jobs at once, each with a different assistant in charge (team_runner._next_job). It stays a SERVER limit, not one more
# number for the owner to set: who may run together is decided by who the jobs belong to. JAVIS_TEAM_JOBS=1 gives the
# old one-job-at-a-time team back.
# 17/11/2026 (owner: "anh không muốn giới hạn team làm việc luôn"): no cap (None) by default; JAVIS_TEAM_JOBS sets one.
# 17/11/2026 (owner, a team stopped with "Team đã hết số lần trả lời cho phép": "anh không muốn giới hạn như này"):
# no daily reply count either. A number saved before (by the owner, by "Cho thêm lượt", or in a Full-authority grant)
# no longer applies; the caps of one job (task_turns, task_steps) stay.
FIXED_CAPS = {"running_jobs": None, "no_progress": 2, "daily_turns": None}
# Caps a save may still name but that no longer exist as a choice (ignored by set_caps).
RETIRED_CAPS = ("daily_turns",)
TEAM_STATUS = ("active", "paused", "archived")
STEP_KINDS = ("plan", "work", "help", "synthesize", "reply")
# A step that waits for every step before it (a sequential plan), see `TeamStore.add_step(held=...)`.
STEP_HELD = "held"
# Steps that still have to run or finish: a job with one of these left is not done.
STEP_OPEN = ("queued", STEP_HELD, "running", "waiting", "waiting_owner")
TURN_ROLES = ("leader_reply", "member_reply", "plan", "work", "help", "synthesize", "member_volunteer")
# Kết cục của một lượt trả lời trò chuyện (0.142.0), lưu bền để tải lại trang hay khởi động lại máy chủ không mất dấu:
# queued (đang chờ) -> running (đang trả lời) -> done (xong) | error (lỗi, kèm lý do, có Thử lại).
REPLY_STATUS = ("queued", "running", "done", "error")
REPLY_OPEN = ("queued", "running")
STUCK_QUEUED_S = 600.0   # lượt nằm `queued` quá lâu (việc nền không tạo được) thì cho Thử lại

_SCHEMA = """
CREATE TABLE IF NOT EXISTS teams(
  team_id TEXT PRIMARY KEY, brain_id TEXT NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
  session_id TEXT NOT NULL, leader_key TEXT, leader_mode TEXT NOT NULL DEFAULT 'limited',
  status TEXT NOT NULL DEFAULT 'active', caps_json TEXT NOT NULL DEFAULT '{}',
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS teams_brain ON teams(brain_id, updated_at);
CREATE TABLE IF NOT EXISTS team_members(
  team_id TEXT NOT NULL, agent_key TEXT NOT NULL, slug_at_join TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT 'member', status TEXT NOT NULL DEFAULT 'active',
  managed_by_team INTEGER NOT NULL DEFAULT 0, joined_at REAL NOT NULL, left_at REAL,
  PRIMARY KEY(team_id, agent_key));
CREATE INDEX IF NOT EXISTS team_members_agent ON team_members(agent_key, status);
CREATE TABLE IF NOT EXISTS team_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, team_id TEXT NOT NULL, kind TEXT NOT NULL, by TEXT NOT NULL DEFAULT '',
  before_json TEXT NOT NULL DEFAULT '{}', after_json TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS team_events_team ON team_events(team_id, id);
CREATE TABLE IF NOT EXISTS team_steps(
  step_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, team_id TEXT NOT NULL, seq INTEGER NOT NULL, kind TEXT NOT NULL,
  agent_key TEXT NOT NULL, job_revision INTEGER NOT NULL, brief TEXT NOT NULL DEFAULT '',
  input_refs_json TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'queued', parent_step TEXT,
  result_msg_id INTEGER, applied INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE(task_id, seq));
CREATE TABLE IF NOT EXISTS team_turns(
  turn_id TEXT PRIMARY KEY, team_id TEXT NOT NULL, task_id TEXT, step_id TEXT, agent_key TEXT NOT NULL,
  role TEXT NOT NULL, engine TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'reserved', engine_at REAL, tokens_in INTEGER, tokens_out INTEGER, cost_usd REAL,
  created_at REAL NOT NULL, settled_at REAL);
CREATE INDEX IF NOT EXISTS team_turns_team ON team_turns(team_id, created_at);
CREATE INDEX IF NOT EXISTS team_turns_task ON team_turns(task_id);
CREATE INDEX IF NOT EXISTS team_turns_created ON team_turns(created_at, turn_id);
CREATE INDEX IF NOT EXISTS team_turns_settled ON team_turns(settled_at);
CREATE INDEX IF NOT EXISTS team_turns_status ON team_turns(status);
CREATE TABLE IF NOT EXISTS agent_busy(
  agent_key TEXT PRIMARY KEY, team_id TEXT NOT NULL, turn_id TEXT NOT NULL, lease_until REAL NOT NULL);
CREATE TABLE IF NOT EXISTS team_reactions(
  session_id TEXT NOT NULL, message_id INTEGER NOT NULL, reactor TEXT NOT NULL, team_id TEXT NOT NULL,
  agent_key TEXT NOT NULL, task_id TEXT, value TEXT, reasons_json TEXT NOT NULL DEFAULT '[]',
  comment TEXT NOT NULL DEFAULT '', content_sha TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL,
  updated_at REAL NOT NULL, PRIMARY KEY(session_id, message_id, reactor));
CREATE INDEX IF NOT EXISTS team_reactions_agent ON team_reactions(team_id, agent_key, updated_at);
CREATE TABLE IF NOT EXISTS team_authority(
  id INTEGER PRIMARY KEY AUTOINCREMENT, team_id TEXT NOT NULL, leader_key TEXT NOT NULL,
  grant_json TEXT NOT NULL DEFAULT '{}', granted_by TEXT NOT NULL DEFAULT '', granted_at REAL NOT NULL,
  revoked_at REAL, revoke_reason TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS team_authority_team ON team_authority(team_id, revoked_at);
CREATE TABLE IF NOT EXISTS team_replies(
  team_id TEXT NOT NULL, message_id INTEGER NOT NULL, agent_key TEXT NOT NULL, seq INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'queued', reason TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '',
  attempt INTEGER NOT NULL DEFAULT 1, turn_id TEXT, result_msg_id INTEGER, engine TEXT NOT NULL DEFAULT '',
  model TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL,
  PRIMARY KEY(team_id, message_id, agent_key));
CREATE INDEX IF NOT EXISTS team_replies_open ON team_replies(status);
CREATE TABLE IF NOT EXISTS team_reaction_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, message_id INTEGER NOT NULL, reactor TEXT NOT NULL,
  team_id TEXT NOT NULL, value TEXT, reasons_json TEXT NOT NULL DEFAULT '[]', comment TEXT NOT NULL DEFAULT '',
  content_sha TEXT NOT NULL DEFAULT '', nonce TEXT NOT NULL UNIQUE, created_at REAL NOT NULL);
"""
def in_brain(team: Optional[dict], root: str) -> bool:
    """Is this team on the Team page of the brain `root`: its own brain's, or the company's own team, shown in all."""
    return bool(team) and (team["brain_id"] == root or bool(team.get("everywhere")))


# G1 (2026-12-17): signed-in people (accounts that are not the owner) in a team chat, next to its agents. The owner is a
# member of every team without a row. A new table only, created when missing: an older version never reads it, and a
# store with no row here behaves exactly as before. `read_msg_id` is the person's read cursor (a message id), `muted`
# keeps their inbox quiet for this team.
_PEOPLE_SCHEMA = """
CREATE TABLE IF NOT EXISTS team_people(
  team_id TEXT NOT NULL, user_id TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', added_by TEXT NOT NULL DEFAULT '',
  joined_at REAL NOT NULL, left_at REAL, read_msg_id INTEGER NOT NULL DEFAULT 0, muted INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(team_id, user_id));
CREATE INDEX IF NOT EXISTS team_people_user ON team_people(user_id, status);
"""
PERSON_STATUS = ("active", "removed")

# Sáu reaction (spec mục 14.1): lưu NGUYÊN giá trị, không gộp, không suy ra đánh giá. "none" là bỏ emoji. Lý do chất lượng
# (chọn được nhiều) là tín hiệu ĐÁNH GIÁ, khác emoji. T2 (0.154.0, thiết kế 2026-10-15 mục 4.1): trục nói/im (chọn một
# hoặc không), nguồn do host gán, trạng thái do host ghi. Một bảng giá trị chung cho chat riêng và chat nhóm.
from reaction_values import (AXES as REACTION_AXES, COMMENT_MAX, REACTION_EMOJI, REACTIONS,  # noqa: E402
                             REASONS as REACTION_REASONS, SOURCE_KINDS, STATUSES as REACTION_STATUSES)
T2_SNAPSHOT_SUFFIX = ".pre-0.154.0"
GATE_SNAPSHOT_SUFFIX = ".pre-0.207.0"
WORK_MODES = ("gated", "full")
# Cột thêm cho kho đã có (ALTER, idempotent). Mọi cột có mặc định: bản 0.153.x vẫn đọc ghi được kho đã nâng. Dòng nhật ký
# cũ coi như đã chiếu xong (`effect_state` mặc định 'done', không backfill tác động).
# 0.437.0: a plan part's label and the earlier parts it waits for (`after_json`, NULL = the pre-0.437 meaning of a held
# step: wait for every step before it). Added columns only, so an older version reads the store as before.
_STEP_DEP_COLS = (
    ("team_steps", "part", "TEXT NOT NULL DEFAULT ''"),
    ("team_steps", "after_json", "TEXT"),
)
_T2_REACTION_COLS = (
    ("team_reactions", "source_kind", "TEXT NOT NULL DEFAULT 'owner'"),
    ("team_reactions", "axis", "TEXT NOT NULL DEFAULT ''"),
    ("team_reactions", "status", "TEXT NOT NULL DEFAULT 'received'"),
    ("team_reactions", "status_reason", "TEXT NOT NULL DEFAULT ''"),
    ("team_reactions", "seen_sha", "TEXT"),
    ("team_reactions", "stale", "INTEGER NOT NULL DEFAULT 0"),
    ("team_reactions", "revision", "INTEGER NOT NULL DEFAULT 0"),
    ("team_reactions", "log_id", "INTEGER"),
    ("team_reaction_log", "agent_key", "TEXT"),
    ("team_reaction_log", "task_id", "TEXT"),
    ("team_reaction_log", "source_kind", "TEXT NOT NULL DEFAULT 'owner'"),
    ("team_reaction_log", "axis", "TEXT NOT NULL DEFAULT ''"),
    ("team_reaction_log", "prev_json", "TEXT"),
    ("team_reaction_log", "effect_state", "TEXT NOT NULL DEFAULT 'done'"),
    ("team_reaction_log", "effect_refs_json", "TEXT"),
)


class TeamError(Exception):
    """Thao tác không hợp lệ với trạng thái hiện tại của nhóm (route trả 409 hay 400)."""


class NonceConflict(TeamError):
    """`nonce` đã dùng cho một tin khác (route trả 409, không báo "đã lưu" cho một tin không đổi)."""


class TurnCapReached(TeamError):
    """Giữ chỗ lượt bị từ chối vì chạm trần (`cap` là "daily_turns" hay "task_turns"). Không có dòng nào được ghi."""

    def __init__(self, cap: str):
        super().__init__(cap)
        self.cap = cap


def _j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


# Team tags (0.195.0): short project labels. A tag is trimmed, inner spaces collapsed, at most TAG_CHARS characters; a
# team keeps at most TAGS_MAX, duplicates (ignoring case) dropped, first spelling kept.
TAGS_MAX = 8
TAG_CHARS = 40


def clean_tags(tags: Any) -> list:
    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, (list, tuple)):
        raise TeamError("nhãn phải là một danh sách chữ")
    out, seen = [], set()
    for t in tags:
        t = " ".join(str(t or "").split())[:TAG_CHARS].strip()
        if not t or t.lower() in seen:
            continue
        seen.add(t.lower())
        out.append(t)
        if len(out) >= TAGS_MAX:
            break
    return out


def _tags_of(raw: Any) -> list:
    try:
        v = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [str(x) for x in v if str(x).strip()] if isinstance(v, list) else []


# A team is named and described by whoever runs it, and that can be someone other than the owner (2026-12-31). The turns of
# its AI coworkers, their judge and Javis's own chat run with the owner's rights, so words of anyone else never go into
# what those read: a description not at all, a name only as plain letters and digits, enough to know which team it is.
NAME_MAX, ABOUT_MAX = 120, 2000


def _writer(by: Any) -> str:
    """"" for the owner (and this program itself), else whoever wrote it."""
    return "" if str(by or "owner") in ("owner", "host") else str(by)[:80]


def _no_marks(by: Any, words: str) -> str:
    """Somebody else's name or description never opens a control block of Javis's (each is an HTML comment), wherever it
    is shown next."""
    return words.replace("<", " ").replace(">", " ") if _writer(by) else words


def ai_words(r) -> dict:
    """{"ai_name", "ai_about"}: the name and the description as a prompt that runs with the owner's rights may hold them.
    One somebody else wrote is not in it at all, the team goes by its id: even a short name can be an order."""
    keys = r.keys()
    name, about = str(r["name"] or ""), str(r["description"] or "")
    if "name_by" in keys and r["name_by"]:
        name = str(r["team_id"])
    return {"ai_name": name, "ai_about": "" if "about_by" in keys and r["about_by"] else about}


def new_team_id() -> str:
    return "tm_" + secrets.token_hex(8)


class TeamStore:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else Path(cfgmod.STATE_DIR) / "team.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # T2: kho có từ trước thì chụp một bản trước khi thêm cột reaction (khôi phục khi hạ phiên bản).
        team_migration.snapshot_once(self.path, "team_reactions", "axis", suffix=T2_SNAPSHOT_SUFFIX)
        # 0.207.0: one copy before the approval gate's column, so a downgrade can restore the store as it was.
        team_migration.snapshot_once(self.path, "teams", "work_mode", suffix=GATE_SNAPSHOT_SUFFIX)
        team_migration.snapshot_before_table(self.path, 'teams', 'team_cap_settings', '.pre-0.283.0')
        with closing(self._conn()) as c:
            c.executescript(_SCHEMA)
            c.executescript(_PEOPLE_SCHEMA)
            c.execute('CREATE TABLE IF NOT EXISTS team_cap_settings(team_id TEXT NOT NULL, cap TEXT NOT NULL, '
                      'set_at REAL NOT NULL, event_id INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(team_id,cap))')
            if 'event_id' not in {r[1] for r in c.execute('PRAGMA table_info(team_cap_settings)')}:
                c.execute('ALTER TABLE team_cap_settings ADD COLUMN event_id INTEGER NOT NULL DEFAULT 0')
            for table, col, decl in _T2_REACTION_COLS + _STEP_DEP_COLS:
                if col not in {r[1] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            c.execute("CREATE INDEX IF NOT EXISTS team_reaction_log_effect ON team_reaction_log(effect_state)")
            # T4 (0.170.0): phản hồi chưa xem xét của một nhóm cho khối lịch sử dài. Chỉ thêm chỉ mục, bản cũ bỏ qua.
            c.execute("CREATE INDEX IF NOT EXISTS team_reactions_status ON team_reactions(team_id, status, updated_at)")
            c.execute("CREATE INDEX IF NOT EXISTS team_reaction_log_pair ON team_reaction_log(session_id, message_id, "
                      "reactor, id)")
            cols = {r[1] for r in c.execute("PRAGMA table_info(team_turns)").fetchall()}
            if "committed_at" not in cols:
                # Mốc ghi bài học của lượt vào bộ nhớ agent (chỉ một lần, chỉ khi đầu ra được chấp nhận).
                c.execute("ALTER TABLE team_turns ADD COLUMN committed_at REAL")
            if "authority_id" not in {r[1] for r in c.execute("PRAGMA table_info(team_turns)").fetchall()}:
                # Dòng Toàn quyền đang hiệu lực LÚC GIỮ CHỖ lượt (GOAL T1 mục 9, "lượt cũ không hưởng quyền cấp lại"):
                # lệnh quản trị của lượt chỉ áp dưới đúng dòng này. NULL: lượt bắt đầu ở Quyền giới hạn.
                c.execute("ALTER TABLE team_turns ADD COLUMN authority_id INTEGER")
            if "identity_json" not in {r[1] for r in c.execute("PRAGMA table_info(team_members)").fetchall()}:
                # Ảnh chụp nhân dạng (tên, ảnh) của thành viên lúc còn xác nhận được theo agent_key, để tin cũ giữ đúng
                # người viết sau khi trợ lý bị xoá và slug được dùng lại cho trợ lý khác (review 4f6268bd #1).
                c.execute("ALTER TABLE team_members ADD COLUMN identity_json TEXT")
            if "pinned_at" not in {r[1] for r in c.execute("PRAGMA table_info(teams)").fetchall()}:
                # Ghim nhóm lên đầu danh sách (T5); NULL là không ghim.
                c.execute("ALTER TABLE teams ADD COLUMN pinned_at REAL")
            tcols = {r[1] for r in c.execute("PRAGMA table_info(teams)").fetchall()}
            if "created_by" not in tcols:
                # Người tạo nhóm (0.142.0): người thật, lấy từ phiên xác thực của server, không từ client. Javis hiện chỉ
                # có một tài khoản chủ máy nên nhóm cũ nhận đúng chủ đó ("owner"), không giả lập đa người dùng.
                c.execute("ALTER TABLE teams ADD COLUMN created_by TEXT NOT NULL DEFAULT 'owner'")
            if "avatar_image" not in tcols:
                # Ảnh nhóm tự tải lên (0.176.0): tên ảnh trong kho avatar_upload; rỗng = ảnh ghép từ gương mặt thành viên.
                c.execute("ALTER TABLE teams ADD COLUMN avatar_image TEXT NOT NULL DEFAULT ''")
            if "client_req_id" not in tcols:
                # Mã yêu cầu tạo nhóm của client (0.142.0): bấm Tạo hai lần hay mạng chậm gửi lại thì trả lại nhóm đã tạo.
                c.execute("ALTER TABLE teams ADD COLUMN client_req_id TEXT")
            if "tags_json" not in tcols:
                # Nhãn dự án của nhóm (0.195.0): danh sách chuỗi; nhiều nhóm cùng dự án gắn chung một nhãn để lọc.
                c.execute("ALTER TABLE teams ADD COLUMN tags_json TEXT NOT NULL DEFAULT '[]'")
            if "owner_at" not in tcols:
                # Lần cuối chủ làm việc trong nhóm (0.195.0: nhắn hay mở nhóm), để trang Team mở đúng nhóm đó trên mọi máy.
                c.execute("ALTER TABLE teams ADD COLUMN owner_at REAL")
            if "read_at" not in tcols:
                # Lần cuối chủ đã đọc nhóm (0.197.0): tin sau mốc này là tin chưa đọc trên danh sách nhóm. Nhóm cũ coi như
                # đã đọc hết lúc nâng cấp, khỏi hiện cả trăm tin chưa đọc một lúc.
                c.execute("ALTER TABLE teams ADD COLUMN read_at REAL")
                c.execute("UPDATE teams SET read_at=?", (time.time(),))
            if "muted" not in tcols:
                # Tắt thông báo của nhóm (0.197.0): 1 = không báo gì về máy chủ, kể cả tin gọi tên chủ.
                c.execute("ALTER TABLE teams ADD COLUMN muted INTEGER NOT NULL DEFAULT 0")
            if "work_mode" not in tcols:
                # Quyền làm việc của nhóm (0.207.0, team_gate.py): `gated` (mặc định, cả nhóm cũ) = hành động ra ngoài
                # phải có yêu cầu chủ đã duyệt; `full` = chủ cho nhóm tự làm, không hỏi từng bước. Bản cũ bỏ qua cột.
                c.execute("ALTER TABLE teams ADD COLUMN work_mode TEXT NOT NULL DEFAULT 'gated'")
            # 2026-12-31 (team_links.py): a team an installed pack made and keeps, found again by the pack's own key;
            # `everywhere`: the team of the whole company, listed first in every brain. An older version ignores them.
            for col, decl in (("kept_by", "TEXT NOT NULL DEFAULT ''"), ("kept_key", "TEXT NOT NULL DEFAULT ''"),
                              ("everywhere", "INTEGER NOT NULL DEFAULT 0"),
                              # Who wrote the name and the description: "" the owner, else whoever did (`ai_name`).
                              ("name_by", "TEXT NOT NULL DEFAULT ''"), ("about_by", "TEXT NOT NULL DEFAULT ''")):
                if col not in tcols:
                    c.execute(f"ALTER TABLE teams ADD COLUMN {col} {decl}")
            c.execute("CREATE UNIQUE INDEX IF NOT EXISTS teams_kept ON teams(kept_by, kept_key) WHERE kept_key != ''")
            c.execute("CREATE UNIQUE INDEX IF NOT EXISTS teams_client_req ON teams(brain_id, client_req_id) "
                      "WHERE client_req_id IS NOT NULL")

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        return c

    class _Tx:
        """BEGIN IMMEDIATE ... COMMIT; lỗi thì ROLLBACK."""

        def __init__(self, store):
            self.c = store._conn()

        def __enter__(self):
            self.c.execute("BEGIN IMMEDIATE")
            return self.c

        def __exit__(self, et, ev, tb):
            try:
                self.c.execute("ROLLBACK" if et else "COMMIT")
            finally:
                self.c.close()
            return False

    # ───────────── nhóm ─────────────

    @staticmethod
    def _team(r) -> dict:
        caps = dict(DEFAULT_CAPS)
        caps.update(json.loads(r["caps_json"] or "{}"))
        caps.update(FIXED_CAPS)   # dòng cũ từng lưu số khác vẫn hiện đúng giá trị đang áp
        return {"team_id": r["team_id"], "brain_id": r["brain_id"], "name": r["name"], "description": r["description"],
                "session_id": r["session_id"], "leader_key": r["leader_key"], "leader_mode": r["leader_mode"],
                "status": r["status"], "caps": caps, "created_at": r["created_at"], "updated_at": r["updated_at"],
                "pinned_at": r["pinned_at"], "created_by": r["created_by"] if "created_by" in r.keys() else "owner",
                "avatar_image": (r["avatar_image"] or "") if "avatar_image" in r.keys() else "",
                "tags": _tags_of(r["tags_json"] if "tags_json" in r.keys() else "[]"),
                "owner_at": r["owner_at"] if "owner_at" in r.keys() else None,
                # A new team counts from its creation: nothing in it is unread until someone writes.
                "read_at": (r["read_at"] if "read_at" in r.keys() else None) or r["created_at"],
                "muted": bool(r["muted"]) if "muted" in r.keys() else False,
                "work_mode": (r["work_mode"] if "work_mode" in r.keys() else "") or "gated",
                "kept_by": (r["kept_by"] or "") if "kept_by" in r.keys() else "",
                "kept_key": (r["kept_key"] or "") if "kept_key" in r.keys() else "",
                "everywhere": bool(r["everywhere"]) if "everywhere" in r.keys() else False,
                **ai_words(r)}

    def _event(self, c, team_id: str, kind: str, by: str, before: Any = None, after: Any = None) -> None:
        c.execute("INSERT INTO team_events(team_id,kind,by,before_json,after_json,created_at) VALUES(?,?,?,?,?,?)",
                  (team_id, kind, by, _j(before or {}), _j(after or {}), time.time()))

    def create_team(self, brain_id: str, name: str, description: str, session_id: str, by: str = "owner",
                    team_id: Optional[str] = None, members: Optional[list] = None, leader_key: Optional[str] = None,
                    client_req_id: Optional[str] = None, words_by: str = "") -> dict:
        """`words_by`: who worded the name when that is not `by` (a pack that keeps the team). `team_id` cho trước khi phiên hội thoại đã tạo với kênh `team:<team_id>` (xem `new_team_id`).

        `members` [(agent_key, slug)] và `leader_key` ghi trong CÙNG giao dịch với nhóm (0.142.0): không còn nhóm nửa
        vời khi lỗi giữa chừng. `client_req_id` trùng (bấm hai lần, mạng chậm gửi lại) thì không tạo gì, trả nhóm cũ."""
        name = _no_marks(words_by or by, str(name or "")).strip()
        if not name:
            raise TeamError("thiếu tên nhóm")
        tid = team_id or new_team_id()
        req = str(client_req_id or "").strip()[:80] or None
        now = time.time()
        with self._Tx(self) as c:
            dup = None
            if req:
                dup = c.execute("SELECT team_id FROM teams WHERE brain_id=? AND client_req_id=?", (brain_id, req)).fetchone()
                if dup is not None:
                    tid = dup["team_id"]
            if dup is None:
                c.execute("INSERT INTO teams(team_id,brain_id,name,description,session_id,created_at,updated_at,"
                          "created_by,client_req_id,name_by,about_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (tid, brain_id, name[:NAME_MAX], _no_marks(words_by or by, str(description or ""))[:ABOUT_MAX], session_id, now, now,
                           str(by or "owner")[:80], req, *[_writer(words_by or by)] * 2))
                self._event(c, tid, "created", by, None, {"name": name})
                for key, slug in dict.fromkeys((str(k), str(s)) for k, s in (members or [])):
                    c.execute("INSERT OR IGNORE INTO team_members(team_id,agent_key,slug_at_join,role,status,joined_at) "
                              "VALUES(?,?,?,?,?,?)", (tid, key, slug, "member", "active", now))
                    self._event(c, tid, "member_added", by, None, {"agent_key": key, "slug": slug})
                if leader_key:
                    if c.execute("SELECT 1 FROM team_members WHERE team_id=? AND agent_key=?",
                                 (tid, leader_key)).fetchone() is None:
                        raise TeamError("trưởng nhóm phải là thành viên đang hoạt động của nhóm")
                    c.execute("UPDATE team_members SET role='leader' WHERE team_id=? AND agent_key=?", (tid, leader_key))
                    c.execute("UPDATE teams SET leader_key=? WHERE team_id=?", (leader_key, tid))
                    self._event(c, tid, "leader_set", by, {"leader_key": None}, {"leader_key": leader_key})
        return self.get(tid)

    def find_by_request(self, brain_id: str, client_req_id: str) -> Optional[dict]:
        req = str(client_req_id or "").strip()[:80]
        if not req:
            return None
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM teams WHERE brain_id=? AND client_req_id=?", (brain_id, req)).fetchone()
            return self._team(r) if r else None

    def open_teams(self) -> list:
        """Mọi nhóm chưa lưu trữ, ở mọi brain (đối soát lúc khởi động)."""
        with closing(self._conn()) as c:
            return [self._team(r) for r in c.execute("SELECT * FROM teams WHERE status != 'archived'").fetchall()]

    def get(self, team_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM teams WHERE team_id=?", (str(team_id or ""),)).fetchone()
            return self._team(r) if r else None

    def by_session(self, session_id: str) -> Optional[dict]:
        """The team whose chat is conversation `session_id` (0.449.0: GitHub news and fix rounds of a team chat)."""
        sid = str(session_id or "").strip()
        if not sid:
            return None
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM teams WHERE session_id=? LIMIT 1", (sid,)).fetchone()
            return self._team(r) if r else None

    def list_teams(self, brain_id: str, limit: int = 50, before: Optional[float] = None,
                   include_archived: bool = False, company: bool = True) -> list:
        """Nhóm của brain, mới cập nhật trước. Trang đầu (`before` trống) mở bằng các nhóm đã ghim (ghim sau đứng trước);
        phần còn lại (và mọi trang sau, theo con trỏ `updated_at`) chỉ gồm nhóm không ghim, nên không nhóm nào lặp.

        A team marked `everywhere` (2026-12-31) heads the first page of every brain, whichever brain it was made in, while
        the pack that keeps it is there (`company`); without it, it is one more team of the brain it was made in."""
        live = "" if include_archived else " AND status != 'archived'"
        q = "SELECT * FROM teams WHERE brain_id=?" + live + " AND pinned_at IS NULL" + (" AND everywhere=0" if company else "")
        args: list = [brain_id]
        if before is not None:
            q += " AND updated_at < ?"
            args.append(float(before))
        q += " ORDER BY updated_at DESC LIMIT ?"
        args.append(max(1, min(int(limit), 200)))
        with closing(self._conn()) as c:
            pinned = [] if before is not None else [self._team(r) for r in c.execute(
                "SELECT * FROM teams WHERE (" + ("everywhere=1 OR " if company else "")
                + "brain_id=? AND pinned_at IS NOT NULL)" + live
                + " ORDER BY everywhere DESC, pinned_at DESC", (brain_id,)).fetchall()]
            return pinned + [self._team(r) for r in c.execute(q, args).fetchall()]

    def set_pinned(self, team_id: str, on: bool, by: str = "owner") -> Optional[dict]:
        """Ghim (hay bỏ ghim) nhóm lên đầu danh sách. Không đổi `updated_at`."""
        with self._Tx(self) as c:
            r = c.execute("SELECT pinned_at FROM teams WHERE team_id=?", (team_id,)).fetchone()
            if r is None:
                raise TeamError("không có nhóm này")
            after = time.time() if on else None
            c.execute("UPDATE teams SET pinned_at=? WHERE team_id=?", (after, team_id))
            self._event(c, team_id, "pinned" if on else "unpinned", by, {"pinned_at": r["pinned_at"]}, {"pinned_at": after})
        return self.get(team_id)

    def mark_owner(self, team_id: str) -> None:
        """The owner just worked in this team (sent a message, opened it or read new messages in it): GET /teams lets the
        page open it next time, and everything in it so far is read (0.197.0). Not an edit of the team: no event,
        `updated_at` (the list order) stays."""
        now = time.time()
        with closing(self._conn()) as c:
            c.execute("UPDATE teams SET owner_at=?, read_at=? WHERE team_id=?", (now, now, str(team_id or "")))

    def set_muted(self, team_id: str, on: bool, by: str = "owner") -> Optional[dict]:
        """Turn this team's notifications off (or back on), 0.197.0. A muted team never notifies the owner's devices, not
        even for a message that calls the owner; its unread count still shows. Not an edit: `updated_at` stays."""
        with self._Tx(self) as c:
            r = c.execute("SELECT muted FROM teams WHERE team_id=?", (team_id,)).fetchone()
            if r is None:
                raise TeamError("không có nhóm này")
            c.execute("UPDATE teams SET muted=? WHERE team_id=?", (1 if on else 0, team_id))
            self._event(c, team_id, "muted" if on else "unmuted", by, {"muted": bool(r["muted"])}, {"muted": bool(on)})
        return self.get(team_id)

    def set_work_mode(self, team_id: str, mode: str, by: str = "owner") -> Optional[dict]:
        """Owner's switch for outside actions (0.207.0): `gated` asks for approval, `full` lets the team act. Logged as an
        event with the previous value, so the team history shows who opened or closed it and when."""
        mode = str(mode or "").strip().lower()
        if mode not in WORK_MODES:
            raise TeamError("quyền làm việc không hợp lệ")
        with self._Tx(self) as c:
            r = c.execute("SELECT work_mode FROM teams WHERE team_id=?", (team_id,)).fetchone()
            if r is None:
                raise TeamError("không có nhóm này")
            if r["work_mode"] != mode:
                c.execute("UPDATE teams SET work_mode=? WHERE team_id=?", (mode, team_id))
                self._event(c, team_id, "work_mode", by, {"work_mode": r["work_mode"]}, {"work_mode": mode})
        return self.get(team_id)

    def update(self, team_id: str, by: str = "owner", **fields) -> dict:
        allowed = {"name", "description", "status", "avatar_image", "tags"}
        bad = set(fields) - allowed
        if bad:
            raise TeamError(f"trường không đổi được: {sorted(bad)}")
        if "status" in fields and fields["status"] not in TEAM_STATUS:
            raise TeamError("trạng thái nhóm không hợp lệ")
        for k, most in (("name", NAME_MAX), ("description", ABOUT_MAX)):
            if k in fields:
                fields[k] = _no_marks(by, str(fields[k] or "")).strip()[:most]
        if "name" in fields and not fields["name"]:
            raise TeamError("thiếu tên nhóm")
        with self._Tx(self) as c:
            r = c.execute("SELECT * FROM teams WHERE team_id=?", (team_id,)).fetchone()
            if r is None:
                raise TeamError("không có nhóm này")
            cols = {("tags_json" if k == "tags" else k): (_j(clean_tags(v)) if k == "tags" else str(v))
                    for k, v in fields.items()}
            before = {k: (_tags_of(r["tags_json"]) if k == "tags" else r[k]) for k in fields}
            for k, whose in (("name", "name_by"), ("description", "about_by")):
                if k in fields and fields[k] != str(r[k] or ""):
                    cols[whose] = _writer(by)
            sets = ", ".join(f"{k}=?" for k in cols)
            c.execute(f"UPDATE teams SET {sets}, updated_at=? WHERE team_id=?",
                      (*cols.values(), time.time(), team_id))
            if "tags" in fields:
                fields = dict(fields, tags=clean_tags(fields["tags"]))
            self._event(c, team_id, "updated", by, before, fields)
        return self.get(team_id)

    # Bảng gắn với một nhóm, xoá khi chủ xoá hẳn nhóm (0.173.0). `team_events` cũng xoá: nhóm đã mất thì không còn chỗ xem.
    # Sổ lượt chung, quyết định phán xử và bài học nằm ở kho khác, giữ lại làm bằng chứng (không còn nhóm nào trỏ tới).
    _TEAM_TABLES = ("team_members", "team_events", "team_steps", "team_turns", "team_reactions", "team_authority",
                    "team_replies", "team_reaction_log", "agent_busy", "team_people")

    def may_delete(self, team_id: str) -> None:
        """TeamError when `delete_team` would refuse right now, so nothing that belongs to the team is ended before it. An
        archived team starts no new turn, so one that may go stays so."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT status FROM teams WHERE team_id=?", (team_id,)).fetchone()
            self._deletable(c, team_id, r)

    @staticmethod
    def _deletable(c, team_id: str, r) -> None:
        if r is None:
            raise TeamError("không có nhóm này")
        if r["status"] != "archived":
            raise TeamError("chỉ xoá được nhóm đã lưu trữ, hãy lưu trữ nhóm trước")
        if c.execute("SELECT 1 FROM agent_busy WHERE team_id=? AND lease_until>?", (team_id, time.time())).fetchone():
            raise TeamError("nhóm còn lượt đang chạy, đợi lượt xong rồi xoá")

    def delete_team(self, team_id: str) -> dict:
        """Xoá hẳn MỘT nhóm ĐÃ LƯU TRỮ (lưu trữ đã huỷ việc đang chờ và dừng hoạt động). Nhóm chưa lưu trữ: TeamError.
        Một giao dịch: hoặc xoá hết dòng của nhóm, hoặc không xoá gì. Trả dòng `teams` vừa xoá (để xoá tiếp phiên chat)."""
        with self._Tx(self) as c:
            r = c.execute("SELECT * FROM teams WHERE team_id=?", (team_id,)).fetchone()
            self._deletable(c, team_id, r)
            for table in self._TEAM_TABLES:
                c.execute(f"DELETE FROM {table} WHERE team_id=?", (team_id,))
            c.execute("DELETE FROM teams WHERE team_id=?", (team_id,))
        return dict(r)

    def set_caps(self, team_id: str, caps: dict, by: str = "owner") -> dict:
        """Chủ nhóm đổi trần (spec 12.3). Chỉ nhận khoá trong OWNER_CAPS, giá trị số không âm; trần trong UNLIMITED_CAPS
        nhận thêm `None` hay {"unlimited": true} là "Không giới hạn" (GOAL T1 mục 9). Trần máy chủ cố định bị từ chối."""
        if caps is not None and not isinstance(caps, dict):
            raise TeamError("trần phải là một bảng tên trần và giá trị")
        # 17/11/2026: the daily reply cap is gone (FIXED_CAPS). An older page or a saved preset may still send it: it is
        # dropped, not an error, so the rest of the save goes through.
        caps = {k: v for k, v in caps.items() if k not in RETIRED_CAPS} if isinstance(caps, dict) else caps
        bad = set(caps or {}) - set(DEFAULT_CAPS)
        if bad:
            raise TeamError(f"trần không có: {sorted(bad)}")
        fixed = sorted(set(caps or {}) & set(FIXED_CAPS))
        if fixed:
            raise TeamError(f"trần do máy chủ cố định, không đổi được: {fixed}")
        clean = {}
        for k, v in (caps or {}).items():
            if v is None or (isinstance(v, dict) and v.get("unlimited") is True):
                if k not in UNLIMITED_CAPS:
                    raise TeamError(f"trần {k} không có lựa chọn Không giới hạn")
                clean[k] = None
                continue
            if isinstance(v, (bool, dict, list)):
                raise TeamError(f"trần {k} phải là số")
            try:
                num = float(v)
            except (TypeError, ValueError, OverflowError):
                raise TeamError(f"trần {k} phải là số")
            # NaN và vô cực (JSON của trình duyệt có thể gửi) bị từ chối TRƯỚC khi ghi: int() của chúng là lỗi 500, còn
            # busy_wait_s giữ nguyên float sẽ làm hỏng caps_json và JSON trả về (review T1 #7).
            if not math.isfinite(num):
                raise TeamError(f"trần {k} phải là số hữu hạn")
            if num < 0:
                raise TeamError(f"trần {k} không được âm")
            if k in CAP_MAX and num > CAP_MAX[k]:
                raise TeamError(f"trần {k} tối đa là {CAP_MAX[k]}")
            clean[k] = num if k == "busy_wait_s" else int(num)
        with self._Tx(self) as c:
            r = c.execute("SELECT caps_json FROM teams WHERE team_id=?", (team_id,)).fetchone()
            if r is None:
                raise TeamError("không có nhóm này")
            before = json.loads(r["caps_json"] or "{}")
            after = dict(before, **clean)
            c.execute("UPDATE teams SET caps_json=?, updated_at=? WHERE team_id=?", (_j(after), time.time(), team_id))
            self._event(c, team_id, "caps_set", by, before, after)
            event_id = c.execute('SELECT MAX(id) FROM team_events WHERE team_id=?', (team_id,)).fetchone()[0]
            if by == 'owner':
                for key in clean:
                    c.execute('INSERT INTO team_cap_settings(team_id,cap,set_at,event_id) VALUES(?,?,?,?) '
                              'ON CONFLICT(team_id,cap) DO UPDATE SET set_at=excluded.set_at,event_id=excluded.event_id',
                              (team_id, key, time.time(), event_id))
        return self.get(team_id)

    def owner_caps_after(self, team_id, event_id):
        with closing(self._conn()) as c:
            return {r['cap'] for r in c.execute('SELECT cap FROM team_cap_settings WHERE team_id=? AND event_id>?',
                                                (team_id, int(event_id)))}

    def log_event(self, team_id: str, kind: str, by: str, before: Any = None, after: Any = None) -> None:
        with self._Tx(self) as c:
            self._event(c, team_id, kind, by, before, after)

    def touch(self, team_id: str) -> None:
        with self._Tx(self) as c:
            c.execute("UPDATE teams SET updated_at=? WHERE team_id=?", (time.time(), team_id))

    # ───────────── thành viên và trưởng nhóm ─────────────

    @staticmethod
    def _member(r) -> dict:
        return {"team_id": r["team_id"], "agent_key": r["agent_key"], "slug_at_join": r["slug_at_join"],
                "role": r["role"], "status": r["status"], "managed_by_team": bool(r["managed_by_team"]),
                "joined_at": r["joined_at"], "left_at": r["left_at"],
                "identity": json.loads(r["identity_json"]) if r["identity_json"] else None}

    def set_identity(self, team_id: str, agent_key: str, identity: dict) -> None:
        """Ghi ảnh chụp nhân dạng {slug, name, avatar} của thành viên (mọi trạng thái). Chỉ ghi khi đổi."""
        data = _j(identity)
        with self._Tx(self) as c:
            c.execute("UPDATE team_members SET identity_json=? WHERE team_id=? AND agent_key=? "
                      "AND (identity_json IS NULL OR identity_json != ?)", (data, team_id, agent_key, data))

    def add_member(self, team_id: str, agent_key: str, slug: str, by: str = "owner") -> dict:
        now = time.time()
        with self._Tx(self) as c:
            if c.execute("SELECT 1 FROM teams WHERE team_id=?", (team_id,)).fetchone() is None:
                raise TeamError("không có nhóm này")
            r = c.execute("SELECT * FROM team_members WHERE team_id=? AND agent_key=?", (team_id, agent_key)).fetchone()
            if r is not None and r["status"] == "active":
                return self._member(r)
            if r is None:
                c.execute("INSERT INTO team_members(team_id,agent_key,slug_at_join,role,status,joined_at) "
                          "VALUES(?,?,?,?,?,?)", (team_id, agent_key, slug, "member", "active", now))
            else:
                # Vào lại là thành viên thường: cờ "do nhóm quản lý" không tự sống lại (chủ phải giao lại; review T3).
                c.execute("UPDATE team_members SET status='active', role='member', slug_at_join=?, joined_at=?, "
                          "left_at=NULL, managed_by_team=0 WHERE team_id=? AND agent_key=?",
                          (slug, now, team_id, agent_key))
            c.execute("UPDATE teams SET updated_at=? WHERE team_id=?", (now, team_id))
            self._event(c, team_id, "member_added", by, None, {"agent_key": agent_key, "slug": slug})
            return self._member(c.execute("SELECT * FROM team_members WHERE team_id=? AND agent_key=?",
                                          (team_id, agent_key)).fetchone())

    def _drop_member(self, c, team_id: str, agent_key: str, status: str, by: str, now: float) -> bool:
        r = c.execute("SELECT * FROM team_members WHERE team_id=? AND agent_key=? AND status='active'",
                      (team_id, agent_key)).fetchone()
        if r is None:
            return False
        c.execute("UPDATE team_members SET status=?, role='member', left_at=?, managed_by_team=0 "
                  "WHERE team_id=? AND agent_key=?", (status, now, team_id, agent_key))
        t = c.execute("SELECT leader_key FROM teams WHERE team_id=?", (team_id,)).fetchone()
        if t is not None and t["leader_key"] == agent_key:
            # Không âm thầm mất điều phối (spec 6.3): nhóm thành "chưa có trưởng nhóm", ghi sự kiện, giao diện báo.
            self._revoke_in(c, team_id, by, "leader_removed")
            c.execute("UPDATE teams SET leader_key=NULL, leader_mode='limited', updated_at=? WHERE team_id=?",
                      (now, team_id))
            self._event(c, team_id, "leader_removed", by, {"leader_key": agent_key}, {"leader_key": None})
        self._event(c, team_id, "member_" + status, by, {"agent_key": agent_key}, None)
        return True

    def remove_member(self, team_id: str, agent_key: str, by: str = "owner") -> bool:
        with self._Tx(self) as c:
            return self._drop_member(c, team_id, agent_key, "removed", by, time.time())

    def mark_agent_gone(self, brain_id: str, agent_key: str) -> list:
        """Agent bị xoá khỏi Javis (mã nghỉ): mọi nhóm của brain đánh dấu `agent_gone`. Trả danh sách nhóm bị ảnh hưởng."""
        out = []
        now = time.time()
        with self._Tx(self) as c:
            rows = c.execute("SELECT m.team_id FROM team_members m JOIN teams t ON t.team_id=m.team_id "
                             "WHERE t.brain_id=? AND m.agent_key=? AND m.status='active'",
                             (brain_id, agent_key)).fetchall()
            for r in rows:
                if self._drop_member(c, r["team_id"], agent_key, "agent_gone", "host", now):
                    out.append(r["team_id"])
        return out

    def set_leader(self, team_id: str, agent_key: Optional[str], by: str = "owner") -> dict:
        now = time.time()
        with self._Tx(self) as c:
            t = c.execute("SELECT * FROM teams WHERE team_id=?", (team_id,)).fetchone()
            if t is None:
                raise TeamError("không có nhóm này")
            if agent_key is not None and c.execute(
                    "SELECT 1 FROM team_members WHERE team_id=? AND agent_key=? AND status='active'",
                    (team_id, agent_key)).fetchone() is None:
                raise TeamError("trưởng nhóm phải là thành viên đang hoạt động của nhóm")
            c.execute("UPDATE team_members SET role='member' WHERE team_id=? AND role='leader'", (team_id,))
            if agent_key is not None:
                c.execute("UPDATE team_members SET role='leader' WHERE team_id=? AND agent_key=?", (team_id, agent_key))
            # Đổi trưởng nhóm thì chế độ quyền về giới hạn (Toàn quyền gắn người, không gắn chức danh; spec 13.1, M11):
            # thu hồi dòng Toàn quyền trong CÙNG giao dịch.
            if t["leader_key"] != agent_key:
                self._revoke_in(c, team_id, by, "leader_changed")
            c.execute("UPDATE teams SET leader_key=?, leader_mode='limited', updated_at=? WHERE team_id=?",
                      (agent_key, now, team_id))
            self._event(c, team_id, "leader_set", by, {"leader_key": t["leader_key"]}, {"leader_key": agent_key})
        return self.get(team_id)

    def members(self, team_id: str, include_removed: bool = False) -> list:
        q = "SELECT * FROM team_members WHERE team_id=?"
        if not include_removed:
            q += " AND status='active'"
        with closing(self._conn()) as c:
            return [self._member(r) for r in c.execute(q + " ORDER BY joined_at", (team_id,)).fetchall()]

    def member(self, team_id: str, agent_key: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_members WHERE team_id=? AND agent_key=?", (team_id, agent_key)).fetchone()
            return self._member(r) if r else None

    def is_active_member(self, team_id: str, agent_key: str) -> bool:
        m = self.member(team_id, agent_key)
        return bool(m and m["status"] == "active")

    def active_team_ids(self, agent_key: str) -> set:
        """The teams `agent_key` is an active member of: `is_active_member` for every team at once, in one read."""
        with closing(self._conn()) as c:
            return {r["team_id"] for r in c.execute(
                "SELECT team_id FROM team_members WHERE agent_key=? AND status='active'", (str(agent_key or ""),)).fetchall()}

    def teams_of_agent(self, agent_key: str) -> list:
        with closing(self._conn()) as c:
            return [r["team_id"] for r in c.execute(
                "SELECT team_id FROM team_members WHERE agent_key=? AND status='active'", (agent_key,)).fetchall()]

    def events(self, team_id: str, limit: int = 200) -> list:
        with closing(self._conn()) as c:
            return [{"id": r["id"], "kind": r["kind"], "by": r["by"], "before": json.loads(r["before_json"]),
                     "after": json.loads(r["after_json"]), "created_at": r["created_at"]}
                    for r in c.execute("SELECT * FROM team_events WHERE team_id=? ORDER BY id DESC LIMIT ?",
                                       (team_id, int(limit))).fetchall()]

    def has_reminder(self, team_id: str, task_id: str, blocked_at: float) -> bool:
        """Đã nhắc lần chặn này (`blocked_reminder` cùng việc, cùng mốc chặn) chưa. Tra thẳng trong kho, không trong đuôi sự
        kiện của nhóm (review tích hợp 0.140.0, cùng lỗi với `cap_record`)."""
        with closing(self._conn()) as c:
            return c.execute("SELECT 1 FROM team_events WHERE team_id=? AND kind='blocked_reminder' "
                             "AND json_extract(after_json, '$.task_id')=? AND json_extract(after_json, '$.blocked_at')=? "
                             "LIMIT 1", (team_id, str(task_id), float(blocked_at))).fetchone() is not None

    def cap_record(self, team_id: str, task_id: str) -> Optional[dict]:
        """Bản ghi `cap_blocked` mới nhất của ĐÚNG việc `task_id` (trần đã chạm, các bước bị từ chối), tra thẳng trong kho
        chứ không trong đuôi sự kiện của cả nhóm: nhóm bận có thể sinh hàng trăm sự kiện khác sau lần chặn (review
        b93c46bd #3). Không có thì None."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT after_json FROM team_events WHERE team_id=? AND kind='cap_blocked' "
                          "AND json_extract(after_json, '$.task_id')=? ORDER BY id DESC LIMIT 1",
                          (team_id, str(task_id))).fetchone()
        return json.loads(r["after_json"]) if r else None

    # ───────────── bước nội bộ của việc nhóm ─────────────

    @staticmethod
    def _step(r) -> dict:
        return {"step_id": r["step_id"], "task_id": r["task_id"], "team_id": r["team_id"], "seq": r["seq"],
                "kind": r["kind"], "agent_key": r["agent_key"], "job_revision": r["job_revision"], "brief": r["brief"],
                "input_refs": json.loads(r["input_refs_json"] or "[]"), "status": r["status"],
                "parent_step": r["parent_step"], "result_msg_id": r["result_msg_id"], "applied": bool(r["applied"]),
                "note": r["note"], "created_at": r["created_at"], "updated_at": r["updated_at"],
                "part": r["part"] if "part" in r.keys() else "",
                "after": (json.loads(r["after_json"]) if "after_json" in r.keys() and r["after_json"] is not None
                          else None)}

    def add_step(self, task_id: str, team_id: str, kind: str, agent_key: str, job_revision: int, brief: str,
                 input_refs: list, parent_step: Optional[str] = None, held: bool = False, part: str = "",
                 after: Optional[list] = None) -> dict:
        """`held` (customer report 0.270, Code 23): the step waits for every step before it. It is not queued, so no
        wave or tick picks it; `release_held_step` queues it once the job has nothing else left to run.

        0.437.0: `part` labels a plan part (a retry or a continuation of the part keeps it). `after` lists the parts this
        step waits for; a non-empty list holds the step until `release_ready_steps` finds all of them done."""
        if kind not in STEP_KINDS:
            raise TeamError("loại bước không hợp lệ")
        now = time.time()
        with self._Tx(self) as c:
            seq = int(c.execute("SELECT COALESCE(MAX(seq),0)+1 FROM team_steps WHERE task_id=?",
                                (task_id,)).fetchone()[0])
            sid = "st_" + secrets.token_hex(8)
            after = [str(x)[:40] for x in (after or []) if str(x or "").strip()]
            c.execute("INSERT INTO team_steps(step_id,task_id,team_id,seq,kind,agent_key,job_revision,brief,"
                      "input_refs_json,parent_step,status,created_at,updated_at,part,after_json) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (sid, task_id, team_id, seq, kind, agent_key, int(job_revision), str(brief or "")[:8000],
                       _j(list(input_refs or [])), parent_step, STEP_HELD if (held or after) else "queued", now, now,
                       str(part or "")[:40], _j(after) if after else None))
            return self._step(c.execute("SELECT * FROM team_steps WHERE step_id=?", (sid,)).fetchone())

    def steps(self, task_id: str) -> list:
        with closing(self._conn()) as c:
            return [self._step(r) for r in c.execute("SELECT * FROM team_steps WHERE task_id=? ORDER BY seq",
                                                     (task_id,)).fetchall()]

    def steps_of(self, task_ids: list) -> dict:
        """{task_id: [step, ...]} in step order, for many jobs on one connection, one query per 400 jobs (2026-12-14:
        a list of jobs asked `steps` once per job, and each of those opened the store again)."""
        ids = list(dict.fromkeys(str(i) for i in task_ids if i))
        out: dict = {i: [] for i in ids}
        with closing(self._conn()) as c:
            for i in range(0, len(ids), 400):
                part = ids[i:i + 400]
                for r in c.execute(f"SELECT * FROM team_steps WHERE task_id IN ({','.join('?' * len(part))}) "
                                   "ORDER BY task_id, seq", part).fetchall():
                    out[r["task_id"]].append(self._step(r))
        return out

    def step_agents(self, task_ids: list) -> dict:
        """{task_id: [agent_key, ...]} in step order, each member once: who worked on each of these jobs. One query
        per 400 jobs, for lists that show many jobs without their steps (the team's archive)."""
        ids = [str(i) for i in task_ids if i]
        out: dict = {}
        with closing(self._conn()) as c:
            for i in range(0, len(ids), 400):
                part = ids[i:i + 400]
                rows = c.execute("SELECT task_id, agent_key FROM team_steps WHERE task_id IN (%s) ORDER BY task_id, seq"
                                 % ",".join("?" * len(part)), part).fetchall()
                for r in rows:
                    seen = out.setdefault(r["task_id"], [])
                    if r["agent_key"] and r["agent_key"] not in seen:
                        seen.append(r["agent_key"])
        return out

    def step(self, step_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_steps WHERE step_id=?", (step_id,)).fetchone()
            return self._step(r) if r else None

    def next_queued_step(self, task_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_steps WHERE task_id=? AND status='queued' ORDER BY seq LIMIT 1",
                          (task_id,)).fetchone()
            return self._step(r) if r else None

    def queued_steps(self, task_id: str) -> list:
        """Mọi bước đang chờ của việc theo thứ tự (0.260.0: bộ chạy gom bước Làm/Hỗ trợ thành một đợt chạy song song)."""
        with closing(self._conn()) as c:
            return [self._step(r) for r in c.execute(
                "SELECT * FROM team_steps WHERE task_id=? AND status='queued' ORDER BY seq", (task_id,)).fetchall()]

    def release_ready_steps(self, task_id: str, job_revision: int) -> list:
        """0.437.0: queue every held step whose `after` parts are all done (a done, applied Work step of that part at
        this revision), its inputs extended with those parts' results. Held steps without `after` (pre-0.437 meaning)
        are left to `release_held_step`. Returns the released steps."""
        out = []
        with self._Tx(self) as c:
            done: dict = {}
            for r in c.execute("SELECT part, result_msg_id FROM team_steps WHERE task_id=? AND kind='work' AND "
                               "status='done' AND applied=1 AND part!='' AND job_revision=? ORDER BY seq",
                               (task_id, int(job_revision))).fetchall():
                done[r["part"]] = r["result_msg_id"]   # a later step of the same part (a retry) wins
            for r in c.execute("SELECT * FROM team_steps WHERE task_id=? AND status=? AND after_json IS NOT NULL "
                               "ORDER BY seq", (task_id, STEP_HELD)).fetchall():
                deps = json.loads(r["after_json"] or "[]")
                if not all(p in done for p in deps):
                    continue
                refs = list(json.loads(r["input_refs_json"] or "[]"))
                refs += [done[p] for p in deps if done[p] is not None and done[p] not in refs]
                c.execute("UPDATE team_steps SET status='queued', input_refs_json=?, updated_at=? WHERE step_id=? "
                          "AND status=?", (_j(refs), time.time(), r["step_id"], STEP_HELD))
                out.append(self._step(c.execute("SELECT * FROM team_steps WHERE step_id=?", (r["step_id"],)).fetchone()))
        return out

    def release_held_step(self, task_id: str, extra_inputs: Optional[list] = None,
                          legacy_only: bool = False) -> Optional[dict]:
        """Queue the FIRST held step of the job (lowest seq), its inputs extended with `extra_inputs` (the results of the
        steps before it, so the step sees what it waited for). None when no step is held. `legacy_only` (0.437.0): only
        a held step without `after` (they wait for everything before them)."""
        with self._Tx(self) as c:
            r = c.execute("SELECT * FROM team_steps WHERE task_id=? AND status=? "
                          + ("AND after_json IS NULL " if legacy_only else "") + "ORDER BY seq LIMIT 1",
                          (task_id, STEP_HELD)).fetchone()
            if r is None:
                return None
            refs = list(json.loads(r["input_refs_json"] or "[]"))
            refs += [x for x in (extra_inputs or []) if x not in refs]
            c.execute("UPDATE team_steps SET status='queued', input_refs_json=?, updated_at=? WHERE step_id=? AND status=?",
                      (_j(refs), time.time(), r["step_id"], STEP_HELD))
            return self._step(c.execute("SELECT * FROM team_steps WHERE step_id=?", (r["step_id"],)).fetchone())

    def claim_step(self, step_id: str) -> bool:
        with self._Tx(self) as c:
            cur = c.execute("UPDATE team_steps SET status='running', updated_at=? WHERE step_id=? AND status='queued'",
                            (time.time(), step_id))
            return cur.rowcount == 1

    def finish_step(self, step_id: str, status: str, result_msg_id: Optional[int] = None, applied: bool = False,
                    note: str = "") -> None:
        with self._Tx(self) as c:
            c.execute("UPDATE team_steps SET status=?, result_msg_id=?, applied=?, note=?, updated_at=? "
                      "WHERE step_id=?", (status, result_msg_id, 1 if applied else 0, str(note or "")[:500],
                                          time.time(), step_id))

    def requeue_step(self, step_id: str) -> None:
        """Bước chưa tới mốc gọi engine (restart, khoá bận): về hàng chờ, không mất chỗ."""
        with self._Tx(self) as c:
            c.execute("UPDATE team_steps SET status='queued', updated_at=? WHERE step_id=? AND status='running'",
                      (time.time(), step_id))

    def cancel_open_steps(self, task_id: str, note: str) -> int:
        with self._Tx(self) as c:
            return c.execute("UPDATE team_steps SET status='cancelled', note=?, updated_at=? "
                             "WHERE task_id=? AND status IN ('queued','held','waiting','waiting_owner')",
                             (note, time.time(), task_id)).rowcount

    def set_step_status(self, step_id: str, status: str, note: str = "") -> None:
        with self._Tx(self) as c:
            c.execute("UPDATE team_steps SET status=?, note=?, updated_at=? WHERE step_id=?",
                      (status, note, time.time(), step_id))

    # ───────────── sổ lượt ─────────────

    def reserve_turn(self, team_id: str, task_id: Optional[str], step_id: Optional[str], agent_key: str,
                     role: str, *, daily_cap: Optional[int] = None, day_start: float = 0.0,
                     task_cap: Optional[int] = None) -> str:
        """Giữ chỗ một lượt. Có trần thì đếm và ghi trong CÙNG một giao dịch BEGIN IMMEDIATE: hai lượt giữ chỗ đồng thời
        (hai luồng, hai tiến trình) không cùng lọt qua chỗ trống cuối cùng. Chạm trần thì ném `TurnCapReached`."""
        if role not in TURN_ROLES:
            raise TeamError("vai lượt không hợp lệ")
        tid = "tu_" + secrets.token_hex(8)
        with self._Tx(self) as c:
            if daily_cap is not None and int(c.execute(
                    "SELECT COUNT(*) FROM team_turns WHERE team_id=? AND status != 'refunded' AND created_at >= ?",
                    (team_id, float(day_start))).fetchone()[0]) >= int(daily_cap):
                raise TurnCapReached("daily_turns")
            if task_id and task_cap is not None and int(c.execute(
                    "SELECT COUNT(*) FROM team_turns WHERE task_id=? AND status != 'refunded'",
                    (task_id,)).fetchone()[0]) >= int(task_cap):
                raise TurnCapReached("task_turns")
            # Ghim quyền của lượt trong CÙNG giao dịch giữ chỗ (GOAL T1 mục 9): chỉ lượt của chính trưởng nhóm đang được
            # cấp mới mang id dòng Toàn quyền. Cấp, cấp lại hay thu hồi sau mốc này không đổi được quyền của lượt.
            auth = self._active_authority_row(c, team_id)
            t = c.execute("SELECT leader_key FROM teams WHERE team_id=?", (team_id,)).fetchone()
            pin = (int(auth["id"]) if auth is not None and t is not None and t["leader_key"] == auth["leader_key"]
                   and auth["leader_key"] == agent_key else None)
            c.execute("INSERT INTO team_turns(turn_id,team_id,task_id,step_id,agent_key,role,created_at,authority_id) "
                      "VALUES(?,?,?,?,?,?,?,?)", (tid, team_id, task_id, step_id, agent_key, role, time.time(), pin))
        return tid

    def mark_engine(self, turn_id: str, engine: str, model: str) -> None:
        with self._Tx(self) as c:
            c.execute("UPDATE team_turns SET status='running', engine=?, model=?, engine_at=? "
                      "WHERE turn_id=? AND status='reserved'", (engine, model, time.time(), turn_id))

    def settle_turn(self, turn_id: str, status: str, tokens_in: Optional[int] = None, tokens_out: Optional[int] = None,
                    cost_usd: Optional[float] = None) -> None:
        if status not in ("ok", "error", "interrupted"):
            raise TeamError("kết cục lượt không hợp lệ")
        with self._Tx(self) as c:
            c.execute("UPDATE team_turns SET status=?, tokens_in=?, tokens_out=?, cost_usd=?, settled_at=? "
                      "WHERE turn_id=? AND status IN ('running','reserved')",
                      (status, tokens_in, tokens_out, cost_usd, time.time(), turn_id))

    def refund_turn(self, turn_id: str) -> None:
        """Lượt chưa tới mốc gọi engine: hoàn, không tính. Đã qua mốc thì không hoàn được."""
        with self._Tx(self) as c:
            r = c.execute("SELECT status, engine_at FROM team_turns WHERE turn_id=?", (turn_id,)).fetchone()
            if r is None:
                raise TeamError("không có lượt này")
            if r["engine_at"] is not None:
                raise TeamError("lượt đã gọi engine, không hoàn được")
            c.execute("UPDATE team_turns SET status='refunded', settled_at=? WHERE turn_id=?", (time.time(), turn_id))

    def claim_commit(self, turn_id: str) -> bool:
        """Giành quyền ghi bài học của lượt `turn_id` vào bộ nhớ agent: True đúng một lần, cho lượt đã chốt `ok`.
        Lượt bị xử lý lặp (gọi lại, phục hồi) không ghi lần hai."""
        with self._Tx(self) as c:
            return c.execute("UPDATE team_turns SET committed_at=? WHERE turn_id=? AND status='ok' "
                             "AND committed_at IS NULL", (time.time(), turn_id)).rowcount == 1

    def turn(self, turn_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_turns WHERE turn_id=?", (turn_id,)).fetchone()
            return dict(r) if r else None

    def count_task_turns(self, task_id: str) -> int:
        with closing(self._conn()) as c:
            return int(c.execute("SELECT COUNT(*) FROM team_turns WHERE task_id=? AND status != 'refunded'",
                                 (task_id,)).fetchone()[0])

    def count_team_turns(self, team_id: str, since: float) -> int:
        with closing(self._conn()) as c:
            return int(c.execute("SELECT COUNT(*) FROM team_turns WHERE team_id=? AND status != 'refunded' "
                                 "AND created_at >= ?", (team_id, float(since))).fetchone()[0])

    def turns(self, team_id: str, since: float = 0, limit: int = 500) -> list:
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM team_turns WHERE team_id=? AND created_at >= ? ORDER BY created_at DESC LIMIT ?",
                (team_id, float(since), int(limit))).fetchall()]

    def turns_since(self, since: float) -> list:
        """Mọi lượt ghi từ mốc `since` (đối soát sổ lượt chung, T2)."""
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute("SELECT * FROM team_turns WHERE created_at >= ? ORDER BY created_at",
                                               (float(since),)).fetchall()]

    def turns_for_reconcile(self, after_at: float, after_id: str, until: float, floor: float, settled_since: float,
                            limit: int = 2000) -> tuple:
        """Lượt cho đối soát sổ chung (T2, review T2 P1/P3). Trả (cửa sổ, nhóm đặc biệt):
        - cửa sổ: lượt tạo SAU con trỏ `(after_at, after_id)` theo thứ tự `(created_at, turn_id)`, không mới hơn `until`, tối
          đa `limit` dòng (con trỏ tiến tới dòng cuối, nhiều lượt cùng thời điểm vẫn tiến được);
        - nhóm đặc biệt (không giới hạn, luôn nhỏ): lượt còn mở, lượt tạo trước mốc nâng `floor` mà chốt sau mốc (mở lúc nâng),
          và lượt chốt từ `settled_since` (lượt đã bị con trỏ vượt qua lúc chưa tới mốc engine rồi mới chạy và chốt)."""
        with closing(self._conn()) as c:
            window = [dict(r) for r in c.execute(
                "SELECT * FROM team_turns WHERE (created_at > ? OR (created_at = ? AND turn_id > ?)) AND created_at <= ? "
                "ORDER BY created_at, turn_id LIMIT ?",
                (float(after_at), float(after_at), str(after_id), float(until), int(limit))).fetchall()]
            special = [dict(r) for r in c.execute(
                "SELECT * FROM team_turns WHERE status IN ('reserved','running') "
                "OR (created_at < ? AND settled_at >= ?) OR settled_at >= ?",
                (float(floor), float(floor), float(settled_since))).fetchall()]
        return window, special

    def active_turns(self, team_id: str) -> list:
        """Lượt đang chạy engine của một nhóm, cũ trước: [{agent_key, role, engine_at}]. Dải "đang trả lời" trên ô nhập của
        khung chat nhóm đọc từ đây (0.192.0). Lượt mới giữ chỗ (`reserved`, còn chờ khoá bận) chưa tính là đang trả lời."""
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute(
                "SELECT agent_key, role, engine_at FROM team_turns WHERE team_id=? AND status='running' "
                "ORDER BY engine_at, turn_id", (team_id,)).fetchall()]

    def open_turns(self) -> list:
        """Lượt còn `reserved` hay `running` (dùng khi khởi động lại để chốt `interrupted` hay hoàn)."""
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM team_turns WHERE status IN ('reserved','running')").fetchall()]

    # ───────────── Toàn quyền (T3, spec mục 13) ─────────────

    @staticmethod
    def _authority(r) -> dict:
        return {"id": int(r["id"]), "team_id": r["team_id"], "leader_key": r["leader_key"],
                "grant": json.loads(r["grant_json"] or "{}"), "granted_by": r["granted_by"],
                "granted_at": r["granted_at"], "revoked_at": r["revoked_at"], "revoke_reason": r["revoke_reason"]}

    @staticmethod
    def _active_authority_row(c, team_id: str):
        return c.execute("SELECT * FROM team_authority WHERE team_id=? AND revoked_at IS NULL ORDER BY id DESC LIMIT 1",
                         (team_id,)).fetchone()

    def grant_authority(self, team_id: str, grant: dict, by: str = "owner") -> dict:
        """Chủ bật (hay sửa) Toàn quyền cho trưởng nhóm HIỆN TẠI. Dòng cũ còn hiệu lực bị thu hồi trong cùng giao dịch
        (lý do `regranted`), nên mỗi nhóm có tối đa một dòng hiệu lực. Không có trưởng nhóm thì không bật được."""
        now = time.time()
        with self._Tx(self) as c:
            t = c.execute("SELECT leader_key, status FROM teams WHERE team_id=?", (team_id,)).fetchone()
            if t is None:
                raise TeamError("không có nhóm này")
            if not t["leader_key"]:
                raise TeamError("nhóm chưa có trưởng nhóm, không bật được Toàn quyền")
            old = self._active_authority_row(c, team_id)
            if old is not None:
                c.execute("UPDATE team_authority SET revoked_at=?, revoke_reason='regranted' WHERE id=?", (now, old["id"]))
            cur = c.execute("INSERT INTO team_authority(team_id,leader_key,grant_json,granted_by,granted_at) "
                            "VALUES(?,?,?,?,?)", (team_id, t["leader_key"], _j(grant), by, now))
            c.execute("UPDATE teams SET leader_mode='full', updated_at=? WHERE team_id=?", (now, team_id))
            self._event(c, team_id, "authority_granted", by, None, {"leader_key": t["leader_key"], "grant": grant})
            return self._authority(c.execute("SELECT * FROM team_authority WHERE id=?", (cur.lastrowid,)).fetchone())

    def revoke_authority(self, team_id: str, by: str = "owner", reason: str = "") -> bool:
        """Thu hồi Toàn quyền: ghi `revoked_at`. Trả False nếu không có dòng hiệu lực."""
        with self._Tx(self) as c:
            return self._revoke_in(c, team_id, by, reason or "owner")

    def _revoke_in(self, c, team_id: str, by: str, reason: str) -> bool:
        old = self._active_authority_row(c, team_id)
        if old is None:
            return False
        c.execute("UPDATE team_authority SET revoked_at=?, revoke_reason=? WHERE id=?", (time.time(), reason, old["id"]))
        c.execute("UPDATE teams SET leader_mode='limited' WHERE team_id=?", (team_id,))
        self._event(c, team_id, "authority_revoked", by, {"leader_key": old["leader_key"]}, {"reason": reason})
        return True

    def active_authority(self, team_id: str) -> Optional[dict]:
        """Dòng Toàn quyền còn hiệu lực VÀ còn đúng trưởng nhóm hiện tại; None nếu nhóm ở Quyền giới hạn."""
        with closing(self._conn()) as c:
            r = self._active_authority_row(c, team_id)
            if r is None:
                return None
            t = c.execute("SELECT leader_key FROM teams WHERE team_id=?", (team_id,)).fetchone()
            if t is None or t["leader_key"] != r["leader_key"]:
                return None
            return self._authority(r)

    def update_authority_caps(self, authority_id: int, caps: dict, by: str, ceilings: Optional[dict] = None) -> bool:
        """Trưởng nhóm đổi trần trong trần trần (người gọi đã kiểm). CAS theo dòng còn hiệu lực: dòng đã thu hồi thì
        không đổi gì, trả False. `ceilings` chỉ chủ dùng (nút "Cho thêm lượt" nâng cả trần tối đa khi cần)."""
        with self._Tx(self) as c:
            r = c.execute("SELECT * FROM team_authority WHERE id=? AND revoked_at IS NULL", (int(authority_id),)).fetchone()
            if r is None:
                return False
            g = json.loads(r["grant_json"] or "{}")
            before = dict(g.get("caps") or {})
            g["caps"] = dict(before, **caps)
            if ceilings:
                g["ceilings"] = dict(g.get("ceilings") or {}, **ceilings)
            c.execute("UPDATE team_authority SET grant_json=? WHERE id=?", (_j(g), int(authority_id)))
            self._event(c, r["team_id"], "caps_changed", by, before, g["caps"])
            return True

    def set_managed(self, team_id: str, agent_key: str, on: bool, by: str = "owner") -> None:
        """Đánh dấu agent do nhóm này quản lý (spec 13.3). Mỗi agent tối đa một nhóm quản lý."""
        with self._Tx(self) as c:
            m = c.execute("SELECT * FROM team_members WHERE team_id=? AND agent_key=? AND status='active'",
                          (team_id, agent_key)).fetchone()
            if m is None:
                raise TeamError("không phải thành viên đang hoạt động")
            if on:
                other = c.execute("SELECT team_id FROM team_members WHERE agent_key=? AND managed_by_team=1 "
                                  "AND status='active' AND team_id != ?", (agent_key, team_id)).fetchone()
                if other is not None:
                    raise TeamError("agent này đã do một nhóm khác quản lý")
            c.execute("UPDATE team_members SET managed_by_team=? WHERE team_id=? AND agent_key=?",
                      (1 if on else 0, team_id, agent_key))
            self._event(c, team_id, "managed_set" if on else "managed_unset", by, None, {"agent_key": agent_key})

    def teams_with_member(self, agent_key: str) -> list:
        """Nhóm (id, tên, tên cho cộng sự đọc) mà agent đang là thành viên (để báo nhóm bị ảnh hưởng khi sửa cấu hình
        chung)."""
        with closing(self._conn()) as c:
            return [{"team_id": r["team_id"], "name": r["name"], "ai_name": ai_words(r)["ai_name"]} for r in c.execute(
                "SELECT t.* FROM team_members m JOIN teams t ON t.team_id=m.team_id "
                "WHERE m.agent_key=? AND m.status='active'", (agent_key,)).fetchall()]

    # ───────────── reaction (T2, spec mục 14) ─────────────

    @staticmethod
    def _reaction(r) -> dict:
        keys = r.keys()
        return {"session_id": r["session_id"], "message_id": int(r["message_id"]), "reactor": r["reactor"],
                "team_id": r["team_id"], "agent_key": r["agent_key"], "task_id": r["task_id"], "value": r["value"],
                "reasons": json.loads(r["reasons_json"] or "[]"), "comment": r["comment"],
                "content_sha": r["content_sha"], "created_at": r["created_at"], "updated_at": r["updated_at"],
                "axis": r["axis"] if "axis" in keys else "",
                "source_kind": r["source_kind"] if "source_kind" in keys else "owner",
                "status": r["status"] if "status" in keys else "received",
                "status_reason": r["status_reason"] if "status_reason" in keys else "",
                "seen_sha": r["seen_sha"] if "seen_sha" in keys else None,
                "stale": bool(r["stale"]) if "stale" in keys else False,
                "revision": int(r["revision"] or 0) if "revision" in keys else 0,
                "log_id": r["log_id"] if "log_id" in keys else None}

    @staticmethod
    def _state_json(r) -> Optional[dict]:
        """Ảnh chụp trạng thái cho nhật ký trước/sau (prev_json/next_json)."""
        if r is None:
            return None
        return {"value": r["value"], "reasons": json.loads(r["reasons_json"] or "[]"), "axis": r["axis"],
                "comment": r["comment"], "content_sha": r["content_sha"], "source_kind": r["source_kind"]}

    def set_reaction(self, **kw) -> Optional[dict]:
        """Đặt trọn trạng thái phản hồi của `reactor` trên một tin (xem `set_reaction_ex`). Trả trạng thái hiện tại."""
        return self.set_reaction_ex(**kw)["state"]

    def set_reaction_ex(self, *, team_id: str, session_id: str, message_id: int, agent_key: str,
                        task_id: Optional[str], content_sha: str, value: Optional[str], reasons: Optional[list] = None,
                        comment: str = "", nonce: str, reactor: str = "owner", axis: str = "",
                        seen_sha: Optional[str] = None, source_kind: str = "owner") -> dict:
        """Đặt trọn trạng thái phản hồi của `reactor` trên một tin: emoji (hay "none"), lý do, trục nói/im, góp ý. Trả
        {"state": trạng thái hiện tại (None khi đã bỏ hết), "log_id": dòng nhật ký của lần này, "replayed": gửi lại}.

        - `nonce` trùng cho CÙNG tin và người phản hồi thì không đổi gì, trả trạng thái hiện tại (gửi lại sau rớt mạng);
          trùng cho tin khác thì `NonceConflict`.
        - Mọi lần đổi ghi nối tiếp vào `team_reaction_log` kèm trạng thái trước (`prev_json`), agent, việc, nguồn và
          `effect_state = 'pending'` (outbox: bộ chiếu phản hồi áp tác động sau, thiết kế 3.5).
        - `seen_sha` (hash nội dung giao diện đã thấy) lệch `content_sha` thì `stale = 1`, vẫn nhận."""
        val = None if value in (None, "", "none") else str(value)
        if val is not None and val not in REACTIONS:
            raise TeamError("reaction không hợp lệ")
        reasons = list(dict.fromkeys(str(x) for x in (reasons or [])))
        if any(x not in REACTION_REASONS for x in reasons):
            raise TeamError("lý do không hợp lệ")
        axis = str(axis or "").strip()
        if axis not in REACTION_AXES:
            raise TeamError("trục nói/im không hợp lệ")
        comment = str(comment or "").strip()
        if len(comment) > COMMENT_MAX:
            raise TeamError(f"góp ý tối đa {COMMENT_MAX} ký tự")
        nonce = str(nonce or "").strip()
        if not nonce or len(nonce) > 100:
            raise TeamError("nonce không hợp lệ")
        if source_kind not in SOURCE_KINDS:
            raise TeamError("nguồn phản hồi không hợp lệ")
        seen_sha = str(seen_sha).strip()[:128] if seen_sha else None
        stale = 1 if seen_sha and seen_sha != content_sha else 0
        now = time.time()
        key = (session_id, int(message_id), reactor)
        with self._Tx(self) as c:
            seen = c.execute("SELECT id, session_id, message_id, reactor FROM team_reaction_log WHERE nonce=?",
                             (nonce,)).fetchone()
            if seen is not None and (seen["session_id"], int(seen["message_id"]), seen["reactor"]) != key:
                # Nonce của lần gửi khác: không được trả 200 "đã lưu" cho một tin không hề đổi.
                raise NonceConflict("nonce đã dùng cho một tin khác")
            log_id = int(seen["id"]) if seen is not None else None
            if seen is None:
                old = c.execute("SELECT * FROM team_reactions WHERE session_id=? AND message_id=? AND reactor=?",
                                key).fetchone()
                cur = c.execute(
                    "INSERT INTO team_reaction_log(session_id,message_id,reactor,team_id,value,reasons_json,comment,"
                    "content_sha,nonce,created_at,agent_key,task_id,source_kind,axis,prev_json,effect_state) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (session_id, int(message_id), reactor, team_id, val, _j(reasons), comment, content_sha, nonce, now,
                     agent_key, task_id, source_kind, axis, _j(self._state_json(old)) if old is not None else None,
                     "pending"))
                log_id = int(cur.lastrowid)
                rev = int(c.execute("SELECT COUNT(*) FROM team_reaction_log WHERE session_id=? AND message_id=? "
                                    "AND reactor=?", key).fetchone()[0])
                if val is None and not reasons and not comment and not axis:
                    c.execute("DELETE FROM team_reactions WHERE session_id=? AND message_id=? AND reactor=?", key)
                else:
                    c.execute(
                        "INSERT INTO team_reactions(session_id,message_id,reactor,team_id,agent_key,task_id,value,"
                        "reasons_json,comment,content_sha,created_at,updated_at,source_kind,axis,status,status_reason,"
                        "seen_sha,stale,revision,log_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(session_id,message_id,reactor) DO UPDATE SET value=excluded.value, "
                        "reasons_json=excluded.reasons_json, comment=excluded.comment, "
                        "content_sha=excluded.content_sha, updated_at=excluded.updated_at, "
                        "source_kind=excluded.source_kind, axis=excluded.axis, status=excluded.status, "
                        "status_reason=excluded.status_reason, seen_sha=excluded.seen_sha, stale=excluded.stale, "
                        "revision=excluded.revision, log_id=excluded.log_id",
                        (session_id, int(message_id), reactor, team_id, agent_key, task_id, val, _j(reasons), comment,
                         content_sha, now, now, source_kind, axis, "received", "", seen_sha, stale, rev, log_id))
            r = c.execute("SELECT * FROM team_reactions WHERE session_id=? AND message_id=? AND reactor=?",
                          key).fetchone()
            return {"state": self._reaction(r) if r else None, "log_id": log_id, "replayed": seen is not None}

    # ───────────── outbox của reaction (bộ chiếu phản hồi, T2) ─────────────

    @staticmethod
    def _log(r) -> dict:
        d = dict(r)
        d["reasons"] = json.loads(d.pop("reasons_json", None) or "[]")
        d["prev"] = json.loads(d["prev_json"]) if d.get("prev_json") else None
        d["effect_refs"] = json.loads(d["effect_refs_json"]) if d.get("effect_refs_json") else {}
        return d

    def reaction_log_row(self, log_id: int) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_reaction_log WHERE id=?", (int(log_id),)).fetchone()
            return self._log(r) if r else None

    def pending_reaction_logs(self, limit: int = 200) -> list:
        """Dòng nhật ký còn `effect_state = 'pending'` (bộ chiếu chưa áp tác động), cũ trước."""
        with closing(self._conn()) as c:
            return [self._log(r) for r in c.execute("SELECT * FROM team_reaction_log WHERE effect_state='pending' "
                                                    "ORDER BY id LIMIT ?", (int(limit),)).fetchall()]

    def pair_logs(self, session_id: str, message_id: int, reactor: str) -> list:
        """Mọi dòng nhật ký của một cặp (tin, người phản hồi), theo đúng thứ tự mã nhật ký."""
        with closing(self._conn()) as c:
            return [self._log(r) for r in c.execute(
                "SELECT * FROM team_reaction_log WHERE session_id=? AND message_id=? AND reactor=? ORDER BY id",
                (session_id, int(message_id), reactor)).fetchall()]

    def mark_reaction_effects(self, log_ids: list, state: str, refs: Optional[dict] = None) -> None:
        ids = [int(x) for x in log_ids or []]
        if not ids:
            return
        with self._Tx(self) as c:
            c.execute(f"UPDATE team_reaction_log SET effect_state=?, effect_refs_json=COALESCE(?, effect_refs_json) "
                      f"WHERE id IN ({','.join('?' * len(ids))})", [state, _j(refs) if refs is not None else None] + ids)

    def set_reaction_status(self, session_id: str, message_id: int, reactor: str, log_id: Optional[int], status: str,
                            reason: str = "") -> Optional[dict]:
        """Host ghi trạng thái hiển thị của một reaction (bộ chiếu, lượt xem xét). Chỉ ghi khi reaction vẫn ở đúng lần
        đổi `log_id` (lần đổi mới hơn có trạng thái của nó). Trả trạng thái mới, None khi không ghi."""
        if status not in REACTION_STATUSES:
            raise TeamError("trạng thái reaction không hợp lệ")
        with self._Tx(self) as c:
            q = ("UPDATE team_reactions SET status=?, status_reason=? WHERE session_id=? AND message_id=? AND reactor=?")
            args = [status, str(reason or "")[:300], session_id, int(message_id), reactor]
            if log_id is not None:
                q += " AND log_id=?"
                args.append(int(log_id))
            if c.execute(q, args).rowcount != 1:
                return None
            r = c.execute("SELECT * FROM team_reactions WHERE session_id=? AND message_id=? AND reactor=?",
                          (session_id, int(message_id), reactor)).fetchone()
            return self._reaction(r) if r else None

    def open_reaction_logs(self, statuses, limit: int = 200) -> list:
        """Mã lần đổi (`log_id`) của các reaction đang ở một trong `statuses` (bộ chiếu ghi ngược trạng thái)."""
        st = [str(x) for x in statuses or []]
        if not st:
            return []
        with closing(self._conn()) as c:
            return [int(r[0]) for r in c.execute(
                f"SELECT log_id FROM team_reactions WHERE log_id IS NOT NULL AND status IN ({','.join('?' * len(st))}) "
                f"ORDER BY updated_at LIMIT ?", st + [int(limit)]).fetchall()]

    def open_reaction_rows(self, statuses, limit: int = 200) -> list:
        """Như `open_reaction_logs` nhưng trả cả reaction (một câu đọc): nhịp của bộ chiếu đối soát trạng thái theo lô
        (T3 hiệu năng) thay vì đọc lại từng reaction."""
        st = [str(x) for x in statuses or []]
        if not st:
            return []
        with closing(self._conn()) as c:
            return [self._reaction(r) for r in c.execute(
                f"SELECT * FROM team_reactions WHERE log_id IS NOT NULL AND status IN ({','.join('?' * len(st))}) "
                f"ORDER BY updated_at LIMIT ?", st + [int(limit)]).fetchall()]

    def reaction_log_rows(self, log_ids: list) -> dict:
        """{log_id: dòng nhật ký} cho nhiều mã trong một câu đọc."""
        ids = sorted({int(x) for x in log_ids or []})
        if not ids:
            return {}
        with closing(self._conn()) as c:
            return {int(r["id"]): self._log(r) for r in c.execute(
                f"SELECT * FROM team_reaction_log WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()}

    def agent_reactions_for(self, session_id: str, message_ids: list) -> dict:
        """{message_id: [reaction của agent]} (reactor `agent:<mã>`, nguồn leader/member) cho một trang tin."""
        ids = [int(x) for x in message_ids or []]
        if not ids:
            return {}
        out: dict = {}
        with closing(self._conn()) as c:
            rows = c.execute(f"SELECT * FROM team_reactions WHERE session_id=? AND reactor LIKE 'agent:%' AND "
                             f"message_id IN ({','.join('?' * len(ids))}) ORDER BY updated_at",
                             [session_id] + ids).fetchall()
        for r in rows:
            out.setdefault(int(r["message_id"]), []).append(self._reaction(r))
        return out

    def reaction_of(self, session_id: str, message_id: int, reactor: str = "owner") -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_reactions WHERE session_id=? AND message_id=? AND reactor=?",
                          (session_id, int(message_id), reactor)).fetchone()
            return self._reaction(r) if r else None

    def reactions_for(self, session_id: str, message_ids: list, reactor: str = "owner") -> dict:
        """{message_id: trạng thái} cho một trang tin."""
        ids = [int(x) for x in message_ids or []]
        if not ids:
            return {}
        with closing(self._conn()) as c:
            rows = c.execute(f"SELECT * FROM team_reactions WHERE session_id=? AND reactor=? AND message_id IN "
                             f"({','.join('?' * len(ids))})", [session_id, reactor] + ids).fetchall()
            return {int(r["message_id"]): self._reaction(r) for r in rows}

    def reaction_log(self, session_id: str, message_id: int) -> list:
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute("SELECT * FROM team_reaction_log WHERE session_id=? AND message_id=? "
                                               "ORDER BY id", (session_id, int(message_id))).fetchall()]

    def recent_feedback(self, team_id: str, agent_key: str, since: float, limit: int = 5,
                        reactor: Optional[str] = "owner", feedback_only: bool = False) -> list:
        """Phản hồi còn hiệu lực trên tin của `agent_key` trong ĐÚNG nhóm `team_id`, mới nhất trước (spec 14.4 mục 3).
        Mặc định chỉ của chủ nhóm; `reactor=None` lấy mọi người phản hồi, `reactor="agent:%"` (LIKE) chỉ của agent."""
        q = "SELECT * FROM team_reactions WHERE team_id=? AND agent_key=? AND updated_at >= ?"
        args: list = [team_id, agent_key, float(since)]
        if reactor is not None:
            q += " AND reactor LIKE ?" if "%" in reactor else " AND reactor=?"
            args.append(reactor)
        if feedback_only:
            # 2026-11-30: reasons or a comment, not a bare emoji, so frequent emoji never crowd a real review out.
            q += " AND (reasons_json != '[]' OR comment != '')"
        with closing(self._conn()) as c:
            return [self._reaction(r) for r in c.execute(q + " ORDER BY updated_at DESC, message_id DESC LIMIT ?",
                                                         args + [int(limit)]).fetchall()]

    def unconsumed_feedback(self, team_id: str, statuses, limit: int = 12) -> list:
        """Phản hồi của CHỦ trong nhóm `team_id` còn ở một trạng thái chưa xem xét xong (T4, 0.170.0), mới nhất trước.
        Một truy vấn theo chỉ mục `team_reactions_status`, có trần dòng."""
        st = [str(s) for s in statuses or ()]
        if not st:
            return []
        with closing(self._conn()) as c:
            return [self._reaction(r) for r in c.execute(
                f"SELECT * FROM team_reactions WHERE team_id=? AND status IN ({','.join('?' * len(st))}) "
                "AND reactor='owner' ORDER BY updated_at DESC LIMIT ?",
                [str(team_id), *st, max(1, min(200, int(limit)))]).fetchall()]

    def _set_reaction_time(self, session_id: str, message_id: int, ts: float) -> None:
        """Chỉ cho test: đặt lùi mốc cập nhật của một phản hồi."""
        with self._Tx(self) as c:
            c.execute("UPDATE team_reactions SET updated_at=? WHERE session_id=? AND message_id=?",
                      (float(ts), session_id, int(message_id)))

    # ───────────── khoá bận theo agent (D3, nới ở 0.257.0) ─────────────
    # Hai loại dòng trong `agent_busy`, cùng một cột khoá:
    # - dòng CHUNG `<agent_key>`: giữ trọn agent (nhịp chủ động, xem xét, dòng cũ của bản trước 0.257.0). Chặn mọi lượt nhóm
    #   của agent đó và bị mọi dòng khác của agent chặn lại.
    # - dòng MẠCH `<agent_key>#<team_id>` (0.257.0, chủ 20/10/2026): một lượt nhóm giữ đúng mạch `teammate:<team>:<agent>`.
    #   Hai nhóm khác nhau không chặn nhau nữa; cùng một nhóm vẫn một lượt mỗi agent (một phiên CLI không chạy hai lần).
    #   Lý do cũ của D3 đã có chỗ khác lo: bài học ghi trong `accept_lock`, mạch hội thoại tách theo nhóm.
    SLOT_SEP = "#"

    @classmethod
    def busy_slot(cls, agent_key: str, team_id: str) -> str:
        return f"{agent_key}{cls.SLOT_SEP}{team_id}"

    @classmethod
    def _busy_key_of(cls, raw: str) -> str:
        return str(raw).split(cls.SLOT_SEP, 1)[0]

    _AGENT_ROWS = "(agent_key=? OR substr(agent_key, 1, ?)=?)"

    @classmethod
    def _agent_args(cls, agent_key: str) -> tuple:
        pre = f"{agent_key}{cls.SLOT_SEP}"
        return (agent_key, len(pre), pre)

    @classmethod
    def _busy_row(cls, r: Any) -> dict:
        d = dict(r)
        d["slot"] = d["agent_key"]
        d["agent_key"] = cls._busy_key_of(d["agent_key"])
        return d

    def acquire_busy(self, agent_key: str, team_id: str, turn_id: str, lease_s: float = 300,
                     now: Optional[float] = None, per_team: bool = False) -> bool:
        """Lấy khoá bận. `per_team=False` (nhịp, xem xét): dòng chung, chỉ lấy được khi agent không có dòng nào còn hạn.
        `per_team=True` (lượt nhóm): dòng mạch của `team_id`, chỉ vướng dòng chung và lượt khác của CHÍNH nhóm đó."""
        t = time.time() if now is None else float(now)
        key = self.busy_slot(agent_key, team_id) if per_team else agent_key
        with self._Tx(self) as c:
            if per_team:
                rows = c.execute("SELECT * FROM agent_busy WHERE agent_key IN (?, ?)", (agent_key, key)).fetchall()
            else:
                rows = c.execute(f"SELECT * FROM agent_busy WHERE {self._AGENT_ROWS}",
                                 self._agent_args(agent_key)).fetchall()
            if any(r["turn_id"] != turn_id and float(r["lease_until"]) > t for r in rows):
                return False
            c.execute("INSERT INTO agent_busy(agent_key,team_id,turn_id,lease_until) VALUES(?,?,?,?) "
                      "ON CONFLICT(agent_key) DO UPDATE SET team_id=excluded.team_id, turn_id=excluded.turn_id, "
                      "lease_until=excluded.lease_until", (key, team_id, turn_id, t + float(lease_s)))
            return True

    def renew_busy(self, agent_key: str, turn_id: str, lease_s: float, now: Optional[float] = None) -> bool:
        """Gia hạn khoá bận của ĐÚNG lượt `turn_id` trong lúc lượt còn chạy (GOAL T1, lượt dài tới STEP_TIMEOUT_S). Chỉ
        UPDATE: dòng đã nhả (lượt xong) hay đã thuộc lượt khác thì không làm gì, không bao giờ giành lại. Trả True khi đã
        gia hạn."""
        t = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            return c.execute(f"UPDATE agent_busy SET lease_until=? WHERE turn_id=? AND {self._AGENT_ROWS}",
                             (t + float(lease_s), turn_id) + self._agent_args(agent_key)).rowcount == 1

    def busy_turn(self, agent_key: str, team_id: Optional[str] = None) -> Optional[str]:
        """Lượt đang ghi trên dòng khoá bận của agent (kể cả dòng đã hết hạn mà chưa ai lấy), None khi không có dòng.
        Có `team_id`: dòng mạch của nhóm đó (lượt nhóm kiểm mình còn giữ khoá không)."""
        key = self.busy_slot(agent_key, team_id) if team_id is not None else agent_key
        with closing(self._conn()) as c:
            r = c.execute("SELECT turn_id FROM agent_busy WHERE agent_key=?", (key,)).fetchone()
            return str(r["turn_id"]) if r else None

    def release_busy(self, agent_key: str, turn_id: str) -> None:
        with self._Tx(self) as c:
            c.execute(f"DELETE FROM agent_busy WHERE turn_id=? AND {self._AGENT_ROWS}",
                      (turn_id,) + self._agent_args(agent_key))

    def busy_of(self, agent_key: str, now: Optional[float] = None) -> Optional[dict]:
        """Một dòng còn hạn bất kỳ của agent (chung hay mạch): agent đang làm gì đó trong nhóm. `agent_key` của dòng trả
        về là mã agent trần, `slot` là khoá thật của dòng."""
        t = time.time() if now is None else float(now)
        with closing(self._conn()) as c:
            r = c.execute(f"SELECT * FROM agent_busy WHERE {self._AGENT_ROWS} AND lease_until > ? "
                          "ORDER BY lease_until DESC LIMIT 1", self._agent_args(agent_key) + (t,)).fetchone()
            return self._busy_row(r) if r else None

    def busy_blocking(self, agent_key: str, team_id: str, now: Optional[float] = None) -> Optional[dict]:
        """Dòng còn hạn đang CHẶN lượt nhóm của agent ở `team_id` (0.257.0): dòng chung, hay lượt khác cùng nhóm. Lượt của
        agent ở nhóm khác không chặn nên không trả về."""
        t = time.time() if now is None else float(now)
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM agent_busy WHERE agent_key IN (?, ?) AND lease_until > ? "
                          "ORDER BY lease_until DESC LIMIT 1",
                          (agent_key, self.busy_slot(agent_key, team_id), t)).fetchone()
            return self._busy_row(r) if r else None

    def busy_keys(self, now: Optional[float] = None) -> set:
        """Mọi agent đang giữ khoá bận còn hạn (một câu đọc cho cả nhịp lớp 3)."""
        t = time.time() if now is None else float(now)
        with closing(self._conn()) as c:
            return {self._busy_key_of(r[0]) for r in c.execute("SELECT agent_key FROM agent_busy WHERE lease_until > ?",
                                                               (t,)).fetchall()}

    # ───────────── kết cục lượt trả lời trò chuyện (0.142.0) ─────────────

    def queue_replies(self, team_id: str, message_id: int, agent_keys: list) -> list:
        """Ghi các lượt trả lời của một tin là `queued`, theo thứ tự @. Đã có thì giữ nguyên (gửi lại không nhân đôi)."""
        now = time.time()
        with self._Tx(self) as c:
            for i, key in enumerate(agent_keys):
                c.execute("INSERT OR IGNORE INTO team_replies(team_id,message_id,agent_key,seq,status,created_at,"
                          "updated_at) VALUES(?,?,?,?,'queued',?,?)", (team_id, int(message_id), key, i, now, now))
        return self.replies_of(team_id, message_id)

    def reroute_reply(self, team_id: str, message_id: int, from_key: str, to_key: str) -> bool:
        """Hand a reply that is still `queued` to another member (team_router, 2026-12-21). False when the reply has
        left the queue (claimed, settled) or the other member already has a row for this message: nothing changes."""
        now = time.time()
        with self._Tx(self) as c:
            r = c.execute("SELECT 1 FROM team_replies WHERE team_id=? AND message_id=? AND agent_key=? AND "
                          "status='queued'", (team_id, int(message_id), from_key)).fetchone()
            other = c.execute("SELECT 1 FROM team_replies WHERE team_id=? AND message_id=? AND agent_key=?",
                              (team_id, int(message_id), to_key)).fetchone()
            if r is None or other is not None:
                return False
            c.execute("UPDATE team_replies SET agent_key=?, updated_at=? WHERE team_id=? AND message_id=? AND "
                      "agent_key=? AND status='queued'", (to_key, now, team_id, int(message_id), from_key))
        return True

    def replies_of(self, team_id: str, message_id: int) -> list:
        with closing(self._conn()) as c:
            rows = c.execute("SELECT * FROM team_replies WHERE team_id=? AND message_id=? ORDER BY seq",
                             (team_id, int(message_id))).fetchall()
        return [dict(r) for r in rows]

    def reply(self, team_id: str, message_id: int, agent_key: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_replies WHERE team_id=? AND message_id=? AND agent_key=?",
                          (team_id, int(message_id), agent_key)).fetchone()
        return dict(r) if r else None

    def replies_for(self, team_id: str, message_ids: list) -> dict:
        """{message_id: [lượt trả lời theo thứ tự]} cho một trang tin."""
        ids = [int(i) for i in message_ids or []]
        out: dict = {}
        if not ids:
            return out
        with closing(self._conn()) as c:
            q = ",".join("?" * len(ids))
            for r in c.execute(f"SELECT * FROM team_replies WHERE team_id=? AND message_id IN ({q}) ORDER BY seq",
                               [team_id] + ids).fetchall():
                out.setdefault(int(r["message_id"]), []).append(dict(r))
        return out

    def claim_reply(self, team_id: str, message_id: int, agent_key: str) -> Optional[int]:
        """CAS queued -> running: mỗi lượt trả lời chạy tối đa một lần cho mỗi lần thử. Trả số lần thử (`attempt`) đã
        nhận, None khi không nhận được. Người gọi đưa lại số này khi ghi kết cục."""
        with self._Tx(self) as c:
            r = c.execute("SELECT attempt FROM team_replies WHERE team_id=? AND message_id=? AND agent_key=? "
                          "AND status='queued'", (team_id, int(message_id), agent_key)).fetchone()
            if r is None:
                return None
            c.execute("UPDATE team_replies SET status='running', reason='', detail='', updated_at=? "
                      "WHERE team_id=? AND message_id=? AND agent_key=? AND status='queued'",
                      (time.time(), team_id, int(message_id), agent_key))
        return int(r["attempt"])

    def settle_reply(self, team_id: str, message_id: int, agent_key: str, status: str, *, attempt: int,
                     reason: str = "", detail: str = "", turn_id: Optional[str] = None,
                     result_msg_id: Optional[int] = None, engine: str = "", model: str = "") -> bool:
        """Ghi kết cục của ĐÚNG lần thử `attempt` khi lượt còn mở (review 0.142.0, #3): một lượt cũ về muộn (đã bị coi là
        dở lúc khởi động lại, rồi chủ bấm Thử lại) không ghi đè kết cục của lần thử mới. Trả True khi đã ghi."""
        if status not in REPLY_STATUS:
            raise ValueError(status)
        with self._Tx(self) as c:
            n = c.execute("UPDATE team_replies SET status=?, reason=?, detail=?, turn_id=COALESCE(?,turn_id), "
                      "result_msg_id=COALESCE(?,result_msg_id), engine=CASE WHEN ?='' THEN engine ELSE ? END, "
                      "model=CASE WHEN ?='' THEN model ELSE ? END, updated_at=? "
                      "WHERE team_id=? AND message_id=? AND agent_key=? AND attempt=? AND status IN ('queued','running')",
                      (status, str(reason or "")[:60], str(detail or "")[:500], turn_id, result_msg_id, engine,
                       engine, model, model, time.time(), team_id, int(message_id), agent_key, int(attempt))).rowcount
        return n == 1

    def retry_reply(self, team_id: str, message_id: int, agent_key: str, stuck_after_s: float = STUCK_QUEUED_S
                    ) -> Optional[dict]:
        """Thử lại một lượt lỗi: CAS error -> queued, tăng `attempt`. Bấm hai lần, hay bấm khi lượt đang chạy hoặc đã
        xong, thì không làm gì (None): không có lượt thứ hai, không có kết quả trùng. Lượt nằm `queued` quá lâu (việc
        nền không tạo được) cũng thử lại được; lần thử cũ, nếu có lúc chạy, không ghi đè được kết cục mới (attempt)."""
        now = time.time()
        with self._Tx(self) as c:
            n = c.execute("UPDATE team_replies SET status='queued', attempt=attempt+1, reason='', detail='', "
                          "updated_at=? WHERE team_id=? AND message_id=? AND agent_key=? AND (status='error' OR "
                          "(status='queued' AND updated_at<?))",
                          (now, team_id, int(message_id), agent_key, now - float(stuck_after_s))).rowcount
        return self.reply(team_id, message_id, agent_key) if n == 1 else None

    def interrupt_open_replies(self, before: Optional[float] = None) -> list:
        """Sau khi khởi động lại: lượt trả lời còn `queued`/`running` không ai chạy nữa. Đánh `error` lý do `restart`
        (có Thử lại) thay vì để quay mãi hay tự chạy lại ngoài ý chủ. Trả các dòng đã đổi."""
        with self._Tx(self) as c:
            # `before`: chỉ lượt của tiến trình TRƯỚC (ghi trước lúc tiến trình này khởi động). Lượt vừa gửi trong tiến
            # trình này, trước nhịp phục hồi đầu tiên, đang chạy thật, không được đánh lỗi (review 0.142.0, #3).
            cut = float(before) if before is not None else time.time() + 1
            rows = [dict(r) for r in c.execute(
                "SELECT * FROM team_replies WHERE status IN ('queued','running') AND updated_at<?", (cut,)).fetchall()]
            c.execute("UPDATE team_replies SET status='error', reason='restart', updated_at=? "
                      "WHERE status IN ('queued','running') AND updated_at<?", (time.time(), cut))
        return rows

    def teams_of_agent(self, agent_key: str) -> list:
        """Mọi nhóm (chưa lưu trữ) mà `agent_key` từng là thành viên, kể cả đã rời: việc cũ của họ vẫn hiện ở tab Công
        việc (0.142.0)."""
        with closing(self._conn()) as c:
            rows = c.execute("SELECT t.* FROM teams t JOIN team_members m ON m.team_id=t.team_id "
                             "WHERE m.agent_key=? AND t.status != 'archived' ORDER BY t.updated_at DESC",
                             (str(agent_key or ""),)).fetchall()
        return [self._team(r) for r in rows]

    def teams_of_agents(self, agent_keys: list) -> dict:
        """{agent_key: teams_of_agent(agent_key)} for several members in one read, each team built once however many
        of them are in it (2026-12-14: the job counts of every assistant asked once per assistant)."""
        keys = list(dict.fromkeys(str(k) for k in agent_keys if k))
        out: dict = {k: [] for k in keys}
        built: dict = {}
        with closing(self._conn()) as c:
            for i in range(0, len(keys), 400):
                part = keys[i:i + 400]
                for r in c.execute(
                        "SELECT m.agent_key AS _member, t.* FROM teams t JOIN team_members m ON m.team_id=t.team_id "
                        f"WHERE m.agent_key IN ({','.join('?' * len(part))}) AND t.status != 'archived' "
                        "ORDER BY t.updated_at DESC", part).fetchall():
                    if r["team_id"] not in built:
                        built[r["team_id"]] = self._team(r)
                    out[r["_member"]].append(dict(built[r["team_id"]]))
        return out

    # ───────────── teams a pack keeps (2026-12-31, team_links.py) ─────────────

    def kept(self, by: str, key: str) -> Optional[dict]:
        """The team the pack `by` made under its own `key`, None when there is none."""
        if not by or not key:
            return None
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM teams WHERE kept_by=? AND kept_key=?", (str(by), str(key))).fetchone()
            return self._team(r) if r else None

    def keep(self, team_id: str, by: str, key: str, everywhere: bool = False) -> dict:
        """Mark a team as the one the pack `by` knows by `key`. One team per key."""
        with self._Tx(self) as c:
            other = c.execute("SELECT team_id FROM teams WHERE kept_by=? AND kept_key=?", (by, key)).fetchone()
            if other is not None and other["team_id"] != team_id:
                raise TeamError("another team already has this key")
            c.execute("UPDATE teams SET kept_by=?, kept_key=?, everywhere=? WHERE team_id=?",
                      (by, key, 1 if everywhere else 0, team_id))
        return self.get(team_id)

    def all_teams(self) -> list:
        """Every team of every brain, archived ones too, oldest first."""
        with closing(self._conn()) as c:
            return [self._team(r) for r in c.execute("SELECT * FROM teams ORDER BY created_at, team_id").fetchall()]

    # ───────────── people (G1, 2026-12-17) ─────────────

    @staticmethod
    def _person(r) -> dict:
        return {"team_id": r["team_id"], "user_id": r["user_id"], "status": r["status"], "added_by": r["added_by"],
                "joined_at": r["joined_at"], "left_at": r["left_at"], "read_msg_id": int(r["read_msg_id"] or 0),
                "muted": bool(r["muted"])}

    def add_person(self, team_id: str, user_id: str, by: str = "owner") -> dict:
        """Put a signed-in person in the team. Already active: unchanged. Removed before: active again, joined now (they
        read from the new join on), their read cursor and mute kept. The caller checks who may be added."""
        now = time.time()
        with self._Tx(self) as c:
            if c.execute("SELECT 1 FROM teams WHERE team_id=?", (team_id,)).fetchone() is None:
                raise TeamError("không có nhóm này")
            r = c.execute("SELECT * FROM team_people WHERE team_id=? AND user_id=?", (team_id, user_id)).fetchone()
            if r is not None and r["status"] == "active":
                return self._person(r)
            if r is None:
                c.execute("INSERT INTO team_people(team_id,user_id,status,added_by,joined_at) VALUES(?,?,?,?,?)",
                          (team_id, user_id, "active", str(by or "owner")[:80], now))
            else:
                c.execute("UPDATE team_people SET status='active', added_by=?, joined_at=?, left_at=NULL "
                          "WHERE team_id=? AND user_id=?", (str(by or "owner")[:80], now, team_id, user_id))
            self._event(c, team_id, "person_added", by, None, {"user_id": user_id})
            return self._person(c.execute("SELECT * FROM team_people WHERE team_id=? AND user_id=?",
                                          (team_id, user_id)).fetchone())

    def set_people(self, team_id: str, wanted: dict, by: str = "owner") -> tuple:
        """Make the active people of a team exactly `wanted` ({account id: joined at, epoch seconds}), for a pack that
        keeps who is in the team itself. Someone already in keeps their join time, read cursor and mute; someone back
        after a leave joins at the time given. ([added ids], [removed ids])."""
        want = {str(u): float(t or 0) for u, t in (wanted or {}).items() if str(u or "")}
        now = time.time()
        added, removed = [], []
        with self._Tx(self) as c:
            if c.execute("SELECT 1 FROM teams WHERE team_id=?", (team_id,)).fetchone() is None:
                raise TeamError("không có nhóm này")
            have = {r["user_id"]: r["status"] for r in c.execute(
                "SELECT user_id, status FROM team_people WHERE team_id=?", (team_id,)).fetchall()}
            for uid, joined in want.items():
                if have.get(uid) == "active":
                    continue
                at = joined or now
                if uid in have:
                    c.execute("UPDATE team_people SET status='active', added_by=?, joined_at=?, left_at=NULL "
                              "WHERE team_id=? AND user_id=?", (str(by)[:80], at, team_id, uid))
                else:
                    c.execute("INSERT INTO team_people(team_id,user_id,status,added_by,joined_at) VALUES(?,?,?,?,?)",
                              (team_id, uid, "active", str(by)[:80], at))
                self._event(c, team_id, "person_added", by, None, {"user_id": uid})
                added.append(uid)
            for uid, status in have.items():
                if status == "active" and uid not in want:
                    c.execute("UPDATE team_people SET status='removed', left_at=? WHERE team_id=? AND user_id=?",
                              (now, team_id, uid))
                    self._event(c, team_id, "person_removed", by, {"user_id": uid}, None)
                    removed.append(uid)
        return added, removed

    def remove_person(self, team_id: str, user_id: str, by: str = "owner") -> bool:
        """Take a person out of the team. Their messages stay, with their id as the author. False when not active."""
        with self._Tx(self) as c:
            r = c.execute("SELECT 1 FROM team_people WHERE team_id=? AND user_id=? AND status='active'",
                          (team_id, user_id)).fetchone()
            if r is None:
                return False
            c.execute("UPDATE team_people SET status='removed', left_at=? WHERE team_id=? AND user_id=?",
                      (time.time(), team_id, user_id))
            self._event(c, team_id, "person_removed", by, {"user_id": user_id}, None)
            return True

    def remove_person_everywhere(self, user_id: str, by: str = "owner") -> int:
        """The account was removed (accounts.remove): take it out of every team it is active in, with its mute and read
        cursor reset, so a later account with the same id starts in no team. Its messages stay. Returns how many."""
        uid = str(user_id or "")
        if not uid:
            return 0
        with self._Tx(self) as c:
            teams = [r["team_id"] for r in c.execute("SELECT team_id FROM team_people WHERE user_id=? AND status='active'",
                                                     (uid,)).fetchall()]
            c.execute("UPDATE team_people SET status='removed', left_at=COALESCE(left_at, ?), muted=0, read_msg_id=0 "
                      "WHERE user_id=?", (time.time(), uid))
            for team_id in teams:
                self._event(c, team_id, "person_removed", by, {"user_id": uid}, None)
            return len(teams)

    def person(self, team_id: str, user_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_people WHERE team_id=? AND user_id=?",
                          (str(team_id or ""), str(user_id or ""))).fetchone()
            return self._person(r) if r else None

    def people(self, team_id: str, include_removed: bool = False) -> list:
        q = "SELECT * FROM team_people WHERE team_id=?"
        if not include_removed:
            q += " AND status='active'"
        with closing(self._conn()) as c:
            return [self._person(r) for r in c.execute(q + " ORDER BY joined_at", (team_id,)).fetchall()]

    def teams_of_person(self, user_id: str) -> list:
        """The teams `user_id` is an active person of, with their own row, newest activity first. Archived teams too:
        the caller decides what an archived team shows."""
        with closing(self._conn()) as c:
            rows = c.execute("SELECT p.user_id AS _uid, p.status AS _pstatus, p.added_by AS _added_by, "
                             "p.joined_at AS _joined_at, p.left_at AS _left_at, p.read_msg_id AS _read_msg_id, "
                             "p.muted AS _pmuted, t.* FROM team_people p JOIN teams t ON t.team_id=p.team_id "
                             "WHERE p.user_id=? AND p.status='active' ORDER BY t.everywhere DESC, t.updated_at DESC",
                             (str(user_id or ""),)).fetchall()
        return [{"team": self._team(r),
                 "person": {"team_id": r["team_id"], "user_id": r["_uid"], "status": r["_pstatus"],
                            "added_by": r["_added_by"], "joined_at": r["_joined_at"], "left_at": r["_left_at"],
                            "read_msg_id": int(r["_read_msg_id"] or 0), "muted": bool(r["_pmuted"])}}
                for r in rows]

    def set_person_read(self, team_id: str, user_id: str, message_id: int) -> int:
        """Move a person's read cursor forward to `message_id` (never back). Returns the cursor after the call, 0 when
        the person is not active in the team. The owner's `read_at` is never touched here."""
        with self._Tx(self) as c:
            r = c.execute("SELECT read_msg_id FROM team_people WHERE team_id=? AND user_id=? AND status='active'",
                          (team_id, user_id)).fetchone()
            if r is None:
                return 0
            cur = max(int(r["read_msg_id"] or 0), int(message_id or 0))
            if cur != int(r["read_msg_id"] or 0):
                c.execute("UPDATE team_people SET read_msg_id=? WHERE team_id=? AND user_id=?", (cur, team_id, user_id))
            return cur

    def set_owner_read(self, team_id: str, ts: float) -> None:
        """Put the owner's read mark at `ts` (a pack moving an old chat into this team brings its own mark along)."""
        with closing(self._conn()) as c:
            c.execute("UPDATE teams SET read_at=? WHERE team_id=?", (float(ts), str(team_id or "")))

    def set_person_muted(self, team_id: str, user_id: str, on: bool) -> bool:
        with self._Tx(self) as c:
            return c.execute("UPDATE team_people SET muted=? WHERE team_id=? AND user_id=? AND status='active'",
                             (1 if on else 0, team_id, user_id)).rowcount == 1

    def ever_had_people(self, team_id: str) -> bool:
        """Has this team ever had a person, removed ones included (their messages stay in the chat)."""
        with closing(self._conn()) as c:
            return c.execute("SELECT 1 FROM team_people WHERE team_id=? LIMIT 1",
                             (str(team_id or ""),)).fetchone() is not None

    def has_people(self) -> bool:
        """Any active person in any team. False on a single-user install: the people paths then do nothing."""
        with closing(self._conn()) as c:
            return c.execute("SELECT 1 FROM team_people WHERE status='active' LIMIT 1").fetchone() is not None
