"""Kho mục tiêu của Javis Resonance: SQLite riêng `JAVIS_STATE_DIR/resonance.sqlite3`.

Nguồn chuẩn cho bản ghi ý định, mục tiêu, revision, sự kiện và outbox (spec mục 12). Mọi thao tác
đi qua một `Principal` và kiểm đúng brain: đường dẫn hay id do model đưa ra không đủ làm quyền đọc.

Quy tắc chính:
- Bản ghi ý định giữ NGUYÊN lời người dùng. Sửa ý tạo bản ghi mới, không viết lại bản cũ.
- Một tin nhắn chỉ tạo một mục tiêu: khoá chống trùng (`idempotency_key`) là duy nhất theo brain.
- Sửa cách hiểu tạo revision mới khi và chỉ khi `expected_revision` khớp; revision cũ giữ nguyên.
  Pause, ngân sách và số lượt đã dùng nằm ở mục tiêu, không ở revision, nên đổi cách hiểu không
  reset chúng (spec 4.2 bước 8). Agent không được bỏ ràng buộc người dùng đã nêu.
- Tạo và sửa ghi sự kiện cùng outbox trong CÙNG một giao dịch; M3 đọc outbox để chạy việc.
"""
from __future__ import annotations

import json
import math
import os
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from config import STATE_DIR
import resonance as R
import resonance_grants as G
import resonance_heartbeat as HB
import resonance_learning as L

def call_ceiling() -> Optional[int]:
    """Trần TỔNG lượt engine cấp host của Resonance trên cả kho, đặt bằng biến môi trường
    JAVIS_RESONANCE_CALL_CEILING. Không đặt (mặc định) thì không có trần chung, chỉ có hạn mức từng mục tiêu.

    Tính MỌI đường Resonance gọi engine: lượt việc nền và phép thử (goals.calls_used) cùng bộ lập mục tiêu chưa có
    mục tiêu nào (call_ledger, review e2e P1-1). Đơn vị là lượt engine ở cấp host: một lượt có thể gồm nhiều request
    nội bộ của SDK; đây không phải trần số request gửi nhà cung cấp hay token.

    Dùng cho pilot có hạn mức do người dùng duyệt: kiểm TRƯỚC lượt gọi, trong cùng giao dịch giữ chỗ, nên lượt
    vượt trần không bao giờ được gọi; số đã dùng nằm trong SQLite nên trần giữ qua mọi lần khởi động lại, MIỄN là
    mỗi tiến trình được truyền biến này (tiến trình không có biến thì không có trần chung). Giá trị hỏng thì coi là 0
    (chặn hết), không phải bỏ trần."""
    raw = os.environ.get("JAVIS_RESONANCE_CALL_CEILING", "").strip()
    if not raw:
        return None
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


# Dự trữ nghĩa vụ trong trần chung (thiết kế 2026-10-15 mục 9, 9.1): lượt tự phát (obligation = 0: phán xử theo lô, chủ
# động, quét, xem xét, xem xét reaction, gỡ chờ) chỉ giữ chỗ tới floor(trần * 0.8); lượt nghĩa vụ dùng được cả trần.
OBLIGATION_RESERVE = 0.2


def _ceiling_used(c) -> int:
    """Số lượt đã tính vào trần chung, MỘT phép đếm dùng chung cho mọi đường (thiết kế 9.1):
    SUM(goals.calls_used) + COUNT(call_ledger used) + COUNT(agent_calls counted = 1 và chưa hoàn). Dòng `reserved`,
    `running`, `ok`, `error`, `interrupted` đều tính (lượt đã hoặc có thể đã tới model); chỉ `refunded` được trả lại.
    Bản phản chiếu lượt goal có `counted = 0` nên không đếm hai lần."""
    used = int(c.execute("SELECT COALESCE(SUM(calls_used),0) FROM goals").fetchone()[0])
    used += int(c.execute("SELECT COUNT(*) FROM call_ledger WHERE status='used'").fetchone()[0])
    used += int(c.execute("SELECT COUNT(*) FROM agent_calls WHERE counted=1 AND status<>'refunded'").fetchone()[0])
    return used


def ceiling_limit(cap: int, obligation: bool) -> int:
    """Phần trần một lượt được dùng: nghĩa vụ dùng cả trần, lượt tự phát chỉ tới floor(trần * 0.8)."""
    return int(cap) if obligation else int(math.floor(int(cap) * (1.0 - OBLIGATION_RESERVE) + 1e-9))


def _under_ceiling(c, n: int, obligation: bool = True) -> bool:
    """Còn chỗ cho `n` lượt nữa không. Gọi TRONG giao dịch BEGIN IMMEDIATE của lần giữ chỗ (kiểm và ghi nguyên tử).
    Mọi đường cũ (goal A2, phép thử, bộ lập mục tiêu) là nghĩa vụ: không đổi hành vi khi chưa có dòng `agent_calls`."""
    cap = call_ceiling()
    if cap is None:
        return True
    return _ceiling_used(c) + int(n) <= ceiling_limit(cap, obligation)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS intents(
  id TEXT PRIMARY KEY, brain_id TEXT NOT NULL, session_id TEXT NOT NULL DEFAULT '',
  message_id INTEGER, text TEXT NOT NULL, constraints_json TEXT NOT NULL DEFAULT '[]',
  prev_intent_id TEXT, relation TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS goals(
  id TEXT PRIMARY KEY, brain_id TEXT NOT NULL, owner TEXT NOT NULL, revision INTEGER NOT NULL,
  status TEXT NOT NULL, session_id TEXT NOT NULL DEFAULT '', request_ref TEXT NOT NULL DEFAULT '',
  idempotency_key TEXT NOT NULL, output_root TEXT NOT NULL,
  user_constraints_json TEXT NOT NULL DEFAULT '[]',
  budget_calls INTEGER NOT NULL DEFAULT 0, calls_used INTEGER NOT NULL DEFAULT 0,
  paused INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  UNIQUE(brain_id, idempotency_key));
CREATE INDEX IF NOT EXISTS goals_open ON goals(brain_id, status, session_id);
CREATE TABLE IF NOT EXISTS goal_revisions(
  goal_id TEXT NOT NULL, revision INTEGER NOT NULL, intent_id TEXT NOT NULL,
  frame_json TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', by TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL, PRIMARY KEY(goal_id, revision));
CREATE TABLE IF NOT EXISTS goal_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id TEXT NOT NULL, revision INTEGER,
  kind TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', message_ref TEXT NOT NULL DEFAULT '',
  payload_json TEXT NOT NULL DEFAULT '{}', by TEXT NOT NULL DEFAULT '',
  idempotency_key TEXT, created_at REAL NOT NULL,
  UNIQUE(goal_id, idempotency_key));
CREATE INDEX IF NOT EXISTS goal_events_msg ON goal_events(message_ref);
CREATE TABLE IF NOT EXISTS outbox(
  id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id TEXT NOT NULL, kind TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL, delivered_at REAL);
CREATE TABLE IF NOT EXISTS actions(
  id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, revision INTEGER NOT NULL, kind TEXT NOT NULL,
  seq INTEGER NOT NULL, status TEXT NOT NULL, lease_until REAL,
  intent_json TEXT NOT NULL DEFAULT '{}', receipt_json TEXT NOT NULL DEFAULT '{}',
  created_at REAL NOT NULL, updated_at REAL NOT NULL,
  UNIQUE(goal_id, revision, kind, seq));
CREATE INDEX IF NOT EXISTS actions_goal ON actions(goal_id, created_at);
CREATE TABLE IF NOT EXISTS assessments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id TEXT NOT NULL, revision INTEGER NOT NULL,
  verdict TEXT NOT NULL, payload_json TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS evidence_links(
  goal_id TEXT NOT NULL, revision INTEGER NOT NULL, action_id TEXT NOT NULL DEFAULT '',
  evidence_id TEXT NOT NULL, kind TEXT NOT NULL, content_hash TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL, PRIMARY KEY(goal_id, evidence_id));
CREATE TABLE IF NOT EXISTS wakeups(
  goal_id TEXT NOT NULL, brain_id TEXT NOT NULL, kind TEXT NOT NULL, due_at REAL NOT NULL,
  reason TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL, PRIMARY KEY(goal_id, kind));
CREATE INDEX IF NOT EXISTS wakeups_due ON wakeups(due_at);
CREATE TABLE IF NOT EXISTS handoffs(
  goal_id TEXT NOT NULL, revision INTEGER NOT NULL, message_ref TEXT NOT NULL, owner TEXT NOT NULL,
  status TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL, PRIMARY KEY(goal_id, revision));
CREATE TABLE IF NOT EXISTS published(
  goal_id TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, action_id TEXT NOT NULL,
  created_at REAL NOT NULL, PRIMARY KEY(goal_id, path));
CREATE TABLE IF NOT EXISTS experiments(
  id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, revision INTEGER NOT NULL,
  baseline_ref TEXT NOT NULL, candidate_ref TEXT NOT NULL, status TEXT NOT NULL,
  verdict TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '', calls_reserved INTEGER NOT NULL DEFAULT 0,
  payload_json TEXT NOT NULL DEFAULT '{}', applied INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS experiments_goal ON experiments(goal_id, created_at);
CREATE TABLE IF NOT EXISTS call_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT, brain_id TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS resonance_agents(
  agent_key TEXT PRIMARY KEY, brain_id TEXT NOT NULL, slug TEXT NOT NULL, status TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 0, config_version INTEGER NOT NULL DEFAULT 1,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS resonance_agents_live ON resonance_agents(brain_id, slug)
  WHERE status IN ('active', 'missing');
CREATE TABLE IF NOT EXISTS resonance_agent_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, agent_key TEXT NOT NULL, brain_id TEXT NOT NULL, kind TEXT NOT NULL,
  by TEXT NOT NULL DEFAULT '', version_before INTEGER, version_after INTEGER,
  payload_json TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS resonance_agent_events_key ON resonance_agent_events(agent_key, id);
CREATE TABLE IF NOT EXISTS session_agents(
  session_id TEXT PRIMARY KEY, brain_id TEXT NOT NULL, agent_key TEXT NOT NULL, by TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS goal_agents(
  goal_id TEXT PRIMARY KEY, brain_id TEXT NOT NULL, agent_key TEXT NOT NULL, by TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS goal_agents_key ON goal_agents(agent_key);
CREATE TABLE IF NOT EXISTS experiment_agents(
  experiment_id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, agent_key TEXT NOT NULL,
  agent_config_version INTEGER NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS handoff_agents(
  goal_id TEXT NOT NULL, revision INTEGER NOT NULL, agent_key TEXT NOT NULL, agent_config_version INTEGER NOT NULL,
  created_at REAL NOT NULL, PRIMARY KEY(goal_id, revision));
CREATE TABLE IF NOT EXISTS wake_reasons(
  id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id TEXT NOT NULL, brain_id TEXT NOT NULL, wake_kind TEXT NOT NULL,
  code TEXT NOT NULL, origin TEXT NOT NULL, slot TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL,
  source_ref TEXT NOT NULL, due_at REAL NOT NULL, state TEXT NOT NULL DEFAULT 'pending', created_at REAL NOT NULL,
  settled_at REAL, settled_by TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS wake_reasons_event ON wake_reasons(goal_id, code, source_ref) WHERE origin='event';
CREATE INDEX IF NOT EXISTS wake_reasons_pending ON wake_reasons(goal_id, state, due_at);
CREATE TABLE IF NOT EXISTS wake_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, goal_id TEXT NOT NULL, brain_id TEXT NOT NULL, revision INTEGER NOT NULL,
  wake_kind TEXT NOT NULL, seen_json TEXT NOT NULL DEFAULT '[]', served_json TEXT NOT NULL DEFAULT '[]',
  codes_json TEXT NOT NULL DEFAULT '[]', policy_version TEXT NOT NULL, decision TEXT NOT NULL,
  why TEXT NOT NULL DEFAULT '', action_id TEXT NOT NULL DEFAULT '', model_calls INTEGER NOT NULL DEFAULT 0,
  met_count INTEGER, error_code TEXT NOT NULL DEFAULT '', chain_start INTEGER NOT NULL DEFAULT 0,
  signature TEXT NOT NULL DEFAULT '', next_due_at REAL, next_code TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS wake_log_goal ON wake_log(goal_id, id);
CREATE TABLE IF NOT EXISTS source_observations(
  goal_id TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, first_seen_at REAL NOT NULL,
  verdict TEXT NOT NULL DEFAULT '', PRIMARY KEY(goal_id, path, sha256));
CREATE TABLE IF NOT EXISTS heartbeat_state(
  goal_id TEXT NOT NULL, revision INTEGER NOT NULL, best INTEGER NOT NULL DEFAULT -1,
  stall INTEGER NOT NULL DEFAULT 0, fails INTEGER NOT NULL DEFAULT 0, last_error TEXT NOT NULL DEFAULT '',
  open_action TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL, PRIMARY KEY(goal_id, revision));
CREATE TABLE IF NOT EXISTS reactions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, brain_id TEXT NOT NULL, agent_key TEXT NOT NULL,
  agent_config_version INTEGER NOT NULL DEFAULT 0, goal_id TEXT NOT NULL, revision INTEGER NOT NULL,
  session_id TEXT NOT NULL, message_id INTEGER NOT NULL, report_key TEXT NOT NULL, notice_kind TEXT NOT NULL,
  presentation TEXT NOT NULL DEFAULT 'full', content_sha TEXT NOT NULL, responder TEXT NOT NULL, value TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '', seq INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  UNIQUE(brain_id, session_id, message_id, responder));
CREATE INDEX IF NOT EXISTS reactions_agent ON reactions(brain_id, agent_key, updated_at);
CREATE TABLE IF NOT EXISTS reaction_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, reaction_id INTEGER NOT NULL, value TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '', nonce TEXT NOT NULL, created_at REAL NOT NULL, UNIQUE(reaction_id, nonce));
CREATE TABLE IF NOT EXISTS lessons(
  id TEXT PRIMARY KEY, brain_id TEXT NOT NULL, agent_key TEXT NOT NULL, lane TEXT NOT NULL, key TEXT NOT NULL,
  from_value TEXT NOT NULL DEFAULT '', to_value TEXT NOT NULL, base_lesson_id TEXT NOT NULL DEFAULT '',
  scope TEXT NOT NULL, goal_id TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL,
  status_reason TEXT NOT NULL DEFAULT '', policy_version TEXT NOT NULL, evidence_json TEXT NOT NULL DEFAULT '{}',
  experiment_id TEXT NOT NULL DEFAULT '', expires_at REAL, decided_by TEXT NOT NULL DEFAULT '', decided_at REAL,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS lessons_active_one ON lessons(brain_id, agent_key, lane, key, goal_id, revision)
  WHERE status='active';
CREATE UNIQUE INDEX IF NOT EXISTS lessons_pending_one ON lessons(brain_id, agent_key, lane, key, goal_id, revision)
  WHERE status IN ('proposed','trial_pending','trialing');
CREATE INDEX IF NOT EXISTS lessons_experiment ON lessons(experiment_id);
CREATE INDEX IF NOT EXISTS lessons_goal ON lessons(goal_id, lane);
CREATE TABLE IF NOT EXISTS lesson_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, lesson_id TEXT NOT NULL, brain_id TEXT NOT NULL, kind TEXT NOT NULL,
  by TEXT NOT NULL DEFAULT '', payload_json TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS call_holds(
  id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, revision INTEGER NOT NULL, experiment_id TEXT NOT NULL,
  lesson_id TEXT NOT NULL, purpose TEXT NOT NULL, status TEXT NOT NULL, action_id TEXT NOT NULL DEFAULT '',
  gen INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE(experiment_id, purpose));
CREATE INDEX IF NOT EXISTS call_holds_goal ON call_holds(goal_id, status);
CREATE INDEX IF NOT EXISTS assessments_goal_rev ON assessments(goal_id, revision, id);
CREATE INDEX IF NOT EXISTS actions_goal_kind ON actions(goal_id, kind, revision, created_at);
"""

# T2 (0.154.0, thiết kế 2026-10-15 mục 3.1-3.2, 5.4, 9.1): sổ lượt chung theo agent, lý do thức theo agent và trạng thái
# nhịp theo agent x ngữ cảnh. Chỉ thêm bảng (bản 0.153.x bỏ qua chúng). Mọi cột có mặc định.
T2_BACKUP_SUFFIX = ".pre-0.154.0"
T2_TABLES = ("agent_calls", "agent_wake_reasons", "agent_wake_sources", "agent_pulse", "ceiling_state")
_T2_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, agent_key TEXT NOT NULL DEFAULT '', brain_id TEXT NOT NULL DEFAULT '',
  context_ref TEXT NOT NULL DEFAULT '', purpose TEXT NOT NULL, reason_ref TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 1,
  engine TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'reserved',
  counted INTEGER NOT NULL DEFAULT 1, obligation INTEGER NOT NULL DEFAULT 0, tokens_in INTEGER, tokens_out INTEGER,
  cost_usd REAL, mirror_ref TEXT NOT NULL DEFAULT '', engine_at REAL, created_at REAL NOT NULL, settled_at REAL,
  CHECK (status IN ('reserved','running','ok','error','refunded','interrupted')),
  CHECK (counted IN (0,1)), CHECK (obligation IN (0,1)));
CREATE UNIQUE INDEX IF NOT EXISTS agent_calls_reason_live ON agent_calls(reason_ref)
  WHERE status IN ('reserved','running','ok');
CREATE INDEX IF NOT EXISTS agent_calls_mirror ON agent_calls(mirror_ref);
CREATE INDEX IF NOT EXISTS agent_calls_open ON agent_calls(status, created_at);
CREATE INDEX IF NOT EXISTS agent_calls_agent ON agent_calls(agent_key, created_at);
CREATE TABLE IF NOT EXISTS agent_wake_reasons(
  id INTEGER PRIMARY KEY AUTOINCREMENT, agent_key TEXT NOT NULL, context_ref TEXT NOT NULL, code TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', attempt INTEGER NOT NULL DEFAULT 0, ledger_ref TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL, updated_at REAL NOT NULL,
  CHECK (status IN ('pending','claimed','served','superseded','failed')));
CREATE UNIQUE INDEX IF NOT EXISTS agent_wake_reasons_pending ON agent_wake_reasons(agent_key, context_ref, code)
  WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS agent_wake_reasons_agent ON agent_wake_reasons(agent_key, context_ref, status);
CREATE TABLE IF NOT EXISTS agent_wake_sources(
  reason_id INTEGER NOT NULL, source_ref TEXT NOT NULL UNIQUE, group_ref TEXT NOT NULL DEFAULT '',
  added_at REAL NOT NULL, removed_at REAL, consumed_at REAL);
CREATE INDEX IF NOT EXISTS agent_wake_sources_reason ON agent_wake_sources(reason_id);
CREATE INDEX IF NOT EXISTS agent_wake_sources_group ON agent_wake_sources(group_ref);
CREATE TABLE IF NOT EXISTS agent_pulse(
  agent_key TEXT NOT NULL, context_ref TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'awake',
  tier INTEGER NOT NULL DEFAULT 3, next_due_at REAL, estimate REAL NOT NULL DEFAULT 0,
  confidence REAL NOT NULL DEFAULT 0, n_eff REAL NOT NULL DEFAULT 0, last_eval_at REAL,
  last_change_dir INTEGER NOT NULL DEFAULT 0, last_change_at REAL, resumed_at REAL, max_tier INTEGER NOT NULL DEFAULT 1,
  scan_counter INTEGER NOT NULL DEFAULT 0, policy_version TEXT NOT NULL DEFAULT 'pulse.v1', updated_at REAL NOT NULL,
  PRIMARY KEY(agent_key, context_ref));
CREATE TABLE IF NOT EXISTS ceiling_state(name TEXT PRIMARY KEY, value REAL NOT NULL);
CREATE TABLE IF NOT EXISTS ceiling_cursor(name TEXT PRIMARY KEY, at REAL NOT NULL, turn_id TEXT NOT NULL DEFAULT '');
"""

# Bảng và cột có từ trước A1 (0.86.x), đúng thứ tự. A1 không được đổi (review PR #590, P1-2); test so với đây.
PRE_A1_TABLES = ("intents", "goals", "goal_revisions", "goal_events", "outbox", "actions", "assessments",
                 "evidence_links", "wakeups", "handoffs", "published", "experiments", "call_ledger")

# Cột thêm từ M3 vào bảng đã có ở M2. Kho tạo bởi bản M2 không tự có cột mới qua CREATE IF NOT EXISTS,
# nên nâng cấp bằng ALTER TABLE: chỉ thêm, không xoá dữ liệu.
_ADDED_COLUMNS = (
    ("goals", "run_state", "TEXT NOT NULL DEFAULT 'ready'"),
    ("goals", "block_reason", "TEXT NOT NULL DEFAULT ''"),
    ("goals", "lease_owner", "TEXT"),
    ("goals", "lease_until", "REAL"),
    ("outbox", "idem", "TEXT"),
    # M5: cách làm (method ref) của mục tiêu. method_revision là revision cách làm đã được kiểm chứng; revision
    # khác thì quay về method_prev_ref (R.effective_method). explore_used: lượt đã dùng cho phép thử.
    ("goals", "method_ref", "TEXT NOT NULL DEFAULT 'work.v1'"),
    ("goals", "method_prev_ref", "TEXT NOT NULL DEFAULT ''"),
    ("goals", "method_revision", "INTEGER NOT NULL DEFAULT 0"),
    # Revision mà ref quay-lại thật sự được kiểm (0 với cách làm mặc định). Quay lại KHÔNG gán revision hiện tại cho
    # ref cũ (review M5, P1-3): phạm vi của mỗi ref là phạm vi nó đã được kiểm, không hơn.
    ("goals", "method_prev_revision", "INTEGER NOT NULL DEFAULT 0"),
    ("goals", "explore_used", "INTEGER NOT NULL DEFAULT 0"),
    # A1 KHÔNG thêm cột vào bảng nào có từ trước (review PR #590, P1-2): bản 0.86.x ghi một số bảng theo vị trí cột
    # (`INSERT ... VALUES(?,?,...)`), nên thêm cột là bản cũ hết ghi được khi quay về. Mọi dữ liệu A1 nằm ở bảng
    # riêng (`resonance_agents`, `session_agents`, `goal_agents`, `handoff_agents`...). Test khoá danh sách cột cũ.
)
_POST_MIGRATION = "CREATE UNIQUE INDEX IF NOT EXISTS outbox_idem ON outbox(goal_id, idem) WHERE idem IS NOT NULL;"


# Who a host-policy write grant is recorded as (`auto_scope`), and the blocks that policy clears by itself.
AUTO_SCOPE_BY = "host:auto_scope"
# Notices that ask the owner to look, decide or fix something. They mean nothing once the goal is over: a close drops
# the ones not sent yet, and none is sent for a goal already closed (issue #2676). Results and news (succeeded, failed,
# maintained, expired, method_changed) are not in here.
OWNER_ASK_KINDS = ("goal.blocked", "goal.guard", "goal.waiting_human", "goal.publish_conflict", "goal.stalled",
                   "goal.deadline_passed", "goal.monitoring_lost", "goal.discovery_done", "goal.review_blocked")
SCOPE_WAITS = ("scope_pending", "grant_missing", "path_rejected")
# The wait for the owner to approve a product, which `auto_accept` no longer needs.
APPROVAL_WAIT = "human_confirmation"


class ScopeError(Exception):
    """Thao tác ngoài phạm vi của principal (brain khác, bản ghi không tồn tại)."""


class ConflictError(Exception):
    """`expected_revision` không còn khớp: có người đã sửa mục tiêu trước."""


class AgentStateError(Exception):
    """Thao tác trên sổ đăng ký agent không hợp với trạng thái hiện tại (ví dụ bật agent đang `missing`)."""


class GrantError(AgentStateError):
    """A4: mục tiêu cần phạm vi mà không có quyền hiệu lực (chờ chủ dự án cho phép, đã thu hồi, thiếu quyền revision).
    Là một loại chặn quyền như AgentStateError, nên mọi chỗ đang bắt lỗi cổng trợ lý cũng không giữ lượt khi gặp nó."""


AGENT_STATUSES = ("active", "missing", "retired")
_A1_BACKUP_SUFFIX = ".pre-a1.bak"
_A2_BACKUP_SUFFIX = ".pre-a2.bak"
_A3_BACKUP_SUFFIX = ".pre-a3.bak"
# Bảng có từ A3 (0.89.0). Bản 0.88.x bỏ qua chúng; test rollback chạy mã 0.88.1 thật trên kho đã nâng.
A3_TABLES = ("reactions", "reaction_log", "lessons", "lesson_events", "call_holds")
# Bảng có từ A2 (0.88.0). Bản 0.87.x bỏ qua chúng; test rollback chạy mã 0.87 thật trên kho đã nâng.
A2_TABLES = ("wake_reasons", "wake_log", "source_observations", "heartbeat_state")
# A4 (0.96.0): phạm vi gốc, quyền revision, yêu cầu phạm vi, liên kết lượt, bản nộp, thứ tự quyền. Tạo cùng giao dịch
# với bước đóng băng legacy (thiết kế mục 7.4), sau snapshot `.pre-0.96.0`. Hạ về 0.95.1 chỉ hỗ trợ bằng khôi phục
# snapshot (D11); bản cũ không đọc các bảng này.
A4_BACKUP_SUFFIX = ".pre-0.96.0"
A4_TABLES = ("grants", "grant_events", "scope_requests", "bindings", "submissions", "authority_clock")
_A4_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS grants(id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent_id TEXT NOT NULL DEFAULT '', "
    "parent_generation INTEGER NOT NULL DEFAULT 0, brain_id TEXT NOT NULL, goal_id TEXT NOT NULL, "
    "revision INTEGER NOT NULL DEFAULT 0, agent_key TEXT NOT NULL, agent_config_version INTEGER NOT NULL, "
    "granted_by TEXT NOT NULL, source TEXT NOT NULL, source_ref_json TEXT NOT NULL DEFAULT '{}', "
    "actions_json TEXT NOT NULL, write_paths_json TEXT NOT NULL, read_paths_json TEXT NOT NULL, "
    "recipients_json TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL, generation INTEGER NOT NULL, "
    "seq INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS authority_clock(id INTEGER PRIMARY KEY CHECK(id=1), seq INTEGER NOT NULL)",
    "INSERT OR IGNORE INTO authority_clock(id, seq) VALUES(1, 0)",
    "CREATE UNIQUE INDEX IF NOT EXISTS grants_root_active ON grants(goal_id) WHERE kind='root' AND status='active'",
    "CREATE UNIQUE INDEX IF NOT EXISTS grants_rev_active ON grants(goal_id, revision, parent_id) "
    "WHERE kind='revision' AND status='active'",
    "CREATE INDEX IF NOT EXISTS grants_goal ON grants(goal_id, kind, status)",
    "CREATE TABLE IF NOT EXISTS grant_events(id INTEGER PRIMARY KEY AUTOINCREMENT, grant_id TEXT NOT NULL, "
    "kind TEXT NOT NULL, by TEXT NOT NULL, generation INTEGER NOT NULL, payload_json TEXT NOT NULL DEFAULT '{}', "
    "created_at REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS scope_requests(id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, revision INTEGER NOT NULL, "
    "kind TEXT NOT NULL, path TEXT NOT NULL, agent_key TEXT NOT NULL, agent_config_version INTEGER NOT NULL, "
    "origin_ref TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL, decided_by TEXT NOT NULL DEFAULT '', "
    "decided_submission_id TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, decided_at REAL)",
    "CREATE UNIQUE INDEX IF NOT EXISTS scope_requests_pending ON scope_requests(goal_id) WHERE status='pending'",
    "CREATE INDEX IF NOT EXISTS scope_requests_goal ON scope_requests(goal_id, revision)",
    "CREATE TABLE IF NOT EXISTS bindings(id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, revision INTEGER NOT NULL, "
    "authority TEXT NOT NULL, grant_id TEXT NOT NULL DEFAULT '', grant_generation INTEGER NOT NULL DEFAULT 0, "
    "root_id TEXT NOT NULL DEFAULT '', root_generation INTEGER NOT NULL DEFAULT 0, "
    "scope_request_id TEXT NOT NULL DEFAULT '', agent_key TEXT NOT NULL, agent_config_version INTEGER NOT NULL, "
    "origin_kind TEXT NOT NULL, origin_ref TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL, "
    "closed_at REAL, UNIQUE(goal_id, revision, origin_kind, origin_ref))",
    "CREATE INDEX IF NOT EXISTS bindings_origin ON bindings(origin_kind, origin_ref, status)",
    "CREATE INDEX IF NOT EXISTS bindings_goal ON bindings(goal_id, status)",
    "CREATE TABLE IF NOT EXISTS submissions(id TEXT PRIMARY KEY, brain_id TEXT NOT NULL, goal_id TEXT NOT NULL, "
    "revision INTEGER NOT NULL, binding_id TEXT NOT NULL, source TEXT NOT NULL, engine_json TEXT NOT NULL, "
    "path TEXT NOT NULL, draft_ref TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, "
    "normalized_em_dash INTEGER NOT NULL DEFAULT 0, evidence_id TEXT NOT NULL DEFAULT '', idem_key TEXT NOT NULL, "
    "fingerprint TEXT NOT NULL, derived_from TEXT NOT NULL DEFAULT '', publish_action_id TEXT NOT NULL DEFAULT '', "
    "adopted_at REAL, status TEXT NOT NULL, status_reason TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, "
    "updated_at REAL NOT NULL, hold_attempts INTEGER NOT NULL DEFAULT 0, hold_until REAL, "
    "UNIQUE(goal_id, idem_key))",
    "CREATE INDEX IF NOT EXISTS submissions_goal ON submissions(goal_id, revision, status)",
    "CREATE INDEX IF NOT EXISTS submissions_binding ON submissions(binding_id, status)",
)
# A5 (0.109.0): đội một agent làm, một agent review cho mỗi mục tiêu (thiết kế 2026-10-11-resonance-a5-maker-reviewer).
# Chỉ thêm bảng; bản 0.108.0 bỏ qua chúng (hạ phiên bản chỉ hỗ trợ bằng khôi phục snapshot `.pre-0.109.0`).
A5_BACKUP_SUFFIX = ".pre-0.109.0"
# 0.142.0: bỏ người review cố định. Kho có từ trước được chép một bản trước khi gỡ đội của các mục tiêu đang mở.
REVIEW_REMOVED_BACKUP_SUFFIX = ".pre-0.142.0"
REVIEW_REMOVED = "review_removed"
A5_TABLES = ("team_pairs", "goal_team", "team_calls", "reviews")
TEAM_DEFAULT_CALLS = 8                 # tổng lượt của mục tiêu có đội (mục 6.1)
TEAM_ROLE_CAPS = (("maker", 4), ("reviewer", 4))
TEAM_MAX_ROUNDS = 2                    # needs_changes hợp lệ thứ 1 và 2 cho sửa, thứ 3 chặn (mục 5.4)
REVIEW_MAX_CHARGED = HB.REVIEW_MAX_CHARGED   # trần số lần TÍNH (charged=1) của một bộ ghim (mục 5.6)
# Lỗi cố định của lượt review: phát hiện trước khi giữ chỗ, không tự thử lại, chờ người xử lý (mục 5.2).
REVIEW_FIXED = ("too_large", "snapshot_mismatch", "no_accepted")
# Lý do chặn thuộc đội: tách đội thì gỡ (mục 4.2).
TEAM_BLOCKS = ("review_rounds", "review_unknown", "review_input", "review_engine", "budget_maker", "budget_reviewer",
               "reviewer_off", "reviewer_missing", "reviewer_retired", "review_pending", "review_changes",
               "review_retry")
_A5_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS team_pairs(maker_agent_key TEXT PRIMARY KEY, brain_id TEXT NOT NULL, "
    "reviewer_agent_key TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, config_version INTEGER NOT NULL DEFAULT 1, "
    "updated_at REAL NOT NULL, by TEXT NOT NULL, CHECK (maker_agent_key <> reviewer_agent_key))",
    "CREATE TABLE IF NOT EXISTS goal_team(goal_id TEXT PRIMARY KEY, maker_agent_key TEXT NOT NULL, "
    "reviewer_agent_key TEXT NOT NULL, reviewer_version_at_attach INTEGER NOT NULL, pair_config_version INTEGER NOT NULL, "
    "max_rounds INTEGER NOT NULL, status TEXT NOT NULL CHECK (status IN ('active','detached')), created_at REAL NOT NULL, "
    "detached_at REAL, detached_by TEXT)",
    "CREATE TABLE IF NOT EXISTS team_calls(goal_id TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('maker','reviewer')), "
    "cap INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (goal_id, role), "
    "CHECK (used >= 0 AND used <= cap))",
    "CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, revision INTEGER NOT NULL, "
    "bundle_ref TEXT NOT NULL, accepted_ref TEXT NOT NULL, artifact_sha TEXT NOT NULL, "
    "snapshot_evidence_id TEXT NOT NULL, criteria_hash TEXT NOT NULL, reviewer_agent_key TEXT NOT NULL, "
    "reviewer_config_version INTEGER NOT NULL, action_id TEXT NOT NULL UNIQUE, seq INTEGER NOT NULL, "
    "charged INTEGER NOT NULL DEFAULT 1 CHECK (charged IN (0,1)), "
    "status TEXT NOT NULL CHECK (status IN ('running','done','failed','cancelled')), "
    "verdict TEXT CHECK (verdict IN ('pass','needs_changes','unknown')), reason_code TEXT NOT NULL DEFAULT '', "
    "criteria_json TEXT, fixes TEXT, evidence_id TEXT, created_at REAL NOT NULL, finished_at REAL, "
    "UNIQUE (bundle_ref, seq))",
    "CREATE INDEX IF NOT EXISTS reviews_goal_rev ON reviews(goal_id, revision, status)",
    "CREATE INDEX IF NOT EXISTS reviews_bundle_charged ON reviews(bundle_ref, charged)",
)
# Nguồn do host tự tạo (không có bước tiếp nhận riêng): đăng xong là xong, `adopted_at` ghi ngay lúc đăng.
HOST_SOURCES = ("background_text", "republish")
# Trạng thái chưa cuối của bản nộp: liên kết `sealed` chỉ đóng hẳn khi không còn bản nào ở đây (mục 4.7).
SUB_OPEN = ("awaiting_scope", "candidate", "publishing")
WAKE_LOG_KEEP = 200
SERVED_TIMER_KEEP_S = 30 * 86400
# Câu ghi vào `wakeups.reason` để bản 0.87 (đọc câu chữ) vẫn hiểu lịch.
_WAKE_TEXT = {
    "created": "tạo mục tiêu", "revised": "sửa cách hiểu", "assigned": "chủ dự án gán trợ lý",
    "feedback": "người dùng phản hồi", "user_schedule": "người dùng hẹn lần xem lại", "user_retry": "người dùng bấm Thử lại",
    "retry_not_met": "làm lại phần chưa đạt", "error_retry": "thử lại sau lỗi", "recovery": "phục hồi nếu lượt bị ngắt",
    "handoff_wait": "chờ bàn giao lượt chat", "handoff_done": "bàn giao lượt chat", "resumed": "người dùng cho tiếp tục",
    "agent_enabled": "trợ lý được bật", "agent_recheck": "kiểm lại công tắc trợ lý",
    "agent_changed": "xét lại đầu ra theo quyền hiện tại", "guard_recheck": "kiểm lại guard chưa xác định",
    "review": "xem lại định kỳ", "deadline": "kiểm hạn chót", "drift_recheck": "kiểm lại file bị sửa ngoài Javis",
    "guard_observe": "quan sát guard", "action_recovery": "đối soát hành động dở",
    "method_trial": "thử một cách làm khác khi bế tắc", "method_followup": "làm sản phẩm bằng cách làm vừa học",
    "trial_recovery": "đối soát phép thử dở",
    "scope_granted": "chủ dự án cho phép phạm vi",
    "review_due": "người review xem bản đã tiếp nhận", "review_retry": "thử lại lượt review",
    "review_changes": "sửa theo góp ý của người review", "review_done": "chốt theo kết luận review",
    "review_recheck": "kiểm lại lượt review chưa chạy được", "team_detached": "chủ dự án bỏ yêu cầu review",
    "prepare_recheck": "kiểm lại lượt việc chưa chạy được",
}


@dataclass(frozen=True)
class Principal:
    """Ai đang thao tác. `kind`: owner (người dùng qua auth của host) hoặc agent. Host tạo, model không tự khai."""
    kind: str
    id: str
    brain_id: str

    @property
    def by(self) -> str:
        return f"{self.kind}:{self.id}"


# Called as fn(brain_id, slug, agent_key) after a NEW agent key for (brain, slug) is committed by `agent_register` or a
# first `agent_set_enabled`. learned_mirror uses it to import the agent's mirrored knowledge from the brain folder before
# the agent learns anything on this machine. A hook that raises is logged and ignored.
AGENT_KEY_HOOKS: list = []


def _agent_key_minted(brain_id: str, slug: str, agent_key: str) -> None:
    for fn in list(AGENT_KEY_HOOKS):
        try:
            fn(brain_id, slug, agent_key)
        except Exception as e:  # noqa: BLE001 - a hook must never break agent registration
            import sys
            print(f"[resonance agent hook] {type(e).__name__}: {e}", file=sys.stderr)


def _nid(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


_SHARED: dict = {}
_SHARED_LOCK = threading.Lock()


def shared(path: Optional[Path] = None) -> "GoalStore":
    """One opened store per file, for code that would otherwise build a new `GoalStore()` on every call (2026-11-09).

    Opening a store is heavy on purpose (backups, schema, migrations and reconcile passes, several write transactions)
    and is meant to happen once. The javis-goal plugin opened one on every visibility check, i.e. every time a system
    prompt was built (auto learning, reminders, webhooks), and those write transactions held up the Partners page.
    A store whose file was removed (a reset, a test) is opened again."""
    p = Path(path) if path else Path(STATE_DIR) / "resonance.sqlite3"
    key = str(p)
    st = _SHARED.get(key)
    if st is not None and p.is_file():
        return st
    with _SHARED_LOCK:
        st = _SHARED.get(key)
        if st is None or not p.is_file():
            st = _SHARED[key] = GoalStore(p)
        return st


class GoalStore:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else Path(STATE_DIR) / "resonance.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._backup_before("resonance_agents", _A1_BACKUP_SUFFIX)
        self._backup_before("wake_reasons", _A2_BACKUP_SUFFIX)
        self._backup_before("lessons", _A3_BACKUP_SUFFIX)
        self._backup_before("grants", A4_BACKUP_SUFFIX)
        self._backup_before("team_pairs", A5_BACKUP_SUFFIX)
        self._backup_before("review_migrations", REVIEW_REMOVED_BACKUP_SUFFIX)
        self._backup_before("agent_calls", T2_BACKUP_SUFFIX)
        with closing(self._conn()) as c:
            had_goals = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='goals'").fetchone()
            had_a2 = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='wake_reasons'").fetchone()
            had_a4 = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='grants'").fetchone()
            c.executescript(_SCHEMA)
            for table, col, decl in _ADDED_COLUMNS:
                have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            c.executescript(_POST_MIGRATION)
            c.executescript(_T2_SCHEMA)
            # Mốc nâng lên T2 (review T2 P1, quyết định của chủ): đối soát sổ chung KHÔNG dựng lại lượt nhóm đã chốt trước
            # mốc này, nên lịch sử nhóm không bao giờ bị tính vào trần chung. Ghi một lần, không ghi đè.
            c.execute("INSERT OR IGNORE INTO ceiling_state(name, value) VALUES('t2_migrated_at', ?)", (time.time(),))
        self._t2_init_pulse()
        # T3 (0.156.0, thiết kế mục 12): bảng của nhịp thích nghi và bước nâng cấp một lần (mọi dòng nhịp về B3,
        # `resumed_at = lúc nâng cấp`) chạy NGAY lúc mở kho, trước mọi reaction mới, không lười ở lần ghi tín hiệu đầu.
        import agent_pulse
        agent_pulse.ensure(self, force=True)
        if had_goals and not had_a2:
            self._a2_migrate()
        self._a4_migrate(freeze=bool(had_goals) and not had_a4)
        with self._Tx(self) as c:
            # A5: chỉ thêm bảng. Mục tiêu có sẵn không có `goal_team`, chạy như A4 (thiết kế mục 13).
            for stmt in _A5_SCHEMA:
                c.execute(stmt)
        self._remove_fixed_reviewers()
        self._a2_reconcile()
        self._settle_closed_goals()
        # A3: đối soát lượt giữ khi mở kho, gồm lúc nâng lại sau khi bản 0.88 đã chạy (mục 6.8).
        self.reconcile_holds()

    # 0.142.0: mặc định KHÔNG gắn đội làm/review cho mục tiêu mới. Chỉ test của đường A5 cũ bật lên.
    attach_reviewer_teams = False
    # Owner decision 2026-12-14: a goal writes its own deliverable without waiting for an Allow click. The path rules
    # (inside the brain, .md/.txt, no system folder) and the no-overwrite rules of the publish step still apply, and
    # Revoke still stops it. False rebuilds the old ask-first flow, kept so its tests still cover legacy rows.
    auto_scope = True
    # Same decision: a goal does not stop to be approved. A criterion only a person can judge passes once the revision
    # has a product (`resonance._human_verdict`); an explicit "needs changes" still counts. False keeps the old wait.
    auto_accept = True

    def _remove_fixed_reviewers(self) -> None:
        """Bỏ người review cố định (0.142.0), chạy ĐÚNG MỘT LẦN mỗi kho (dòng `review_migrations`).

        - Mọi cặp làm/review (`team_pairs`) tắt (`enabled=0`, tăng `config_version`), dòng vẫn giữ làm hồ sơ.
        - Mỗi mục tiêu còn đội `active`: đội thành `detached` (`detached_by='host:review_removed'`), lý do thức của vai
          review được chốt `superseded`. Mục tiêu đang mở thì TẠM DỪNG (paused) và gỡ chặn thuộc đội về `ready`: không tự
          chạy tiếp, không tự kết thúc. Lý do: `team_detach` của chủ hẹn thức ngay, và lần thức đó chốt theo luật A4, có
          thể kết thúc `succeeded` mà không ai review. Migration không được tự đánh dấu đạt.
        - KHÔNG xoá gì: `reviews`, `team_calls`, `goal_events`, bản nộp và đích giữ nguyên. Một sự kiện `team_detached`
          (payload `reason=review_removed`, trạng thái chạy và lý do chặn trước đó) và một sự kiện `paused` ghi lại.
        Chủ thấy mục tiêu ở ngăn Cần bạn (tab Công việc) và trên thẻ: Tiếp tục, sửa, huỷ, hay giao một việc kiểm chứng."""
        now = time.time()
        with self._Tx(self) as c:
            c.execute("CREATE TABLE IF NOT EXISTS review_migrations(name TEXT PRIMARY KEY, done_at REAL NOT NULL, "
                      "detail_json TEXT NOT NULL DEFAULT '{}')")
            if c.execute("SELECT 1 FROM review_migrations WHERE name=?", (REVIEW_REMOVED,)).fetchone():
                return
            pairs = c.execute("UPDATE team_pairs SET enabled=0, config_version=config_version+1, updated_at=?, "
                              "by='host:review_removed' WHERE enabled=1", (now,)).rowcount
            goals = []
            for t in c.execute("SELECT * FROM goal_team WHERE status='active'").fetchall():
                g = c.execute("SELECT * FROM goals WHERE id=?", (t["goal_id"],)).fetchone()
                c.execute("UPDATE goal_team SET status='detached', detached_at=?, detached_by='host:review_removed' "
                          "WHERE goal_id=? AND status='active'", (now, t["goal_id"]))
                if g is None:
                    continue
                payload = {"reason": REVIEW_REMOVED, "prev_status": g["status"], "prev_run_state": g["run_state"],
                           "prev_block": g["block_reason"], "prev_paused": bool(g["paused"]),
                           "reviewer_agent_key": t["reviewer_agent_key"]}
                c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                          "VALUES(?,?,?,?,?,?,?)", (g["id"], int(g["revision"]), "team_detached", "host", _j(payload),
                                                     "host:review_removed", now))
                if g["status"] == "active":
                    c.execute("UPDATE wake_reasons SET state='superseded', settled_at=?, settled_by='review_removed' "
                              "WHERE goal_id=? AND state='pending' AND code IN ('review_due','review_retry',"
                              "'review_recheck')", (now, g["id"]))
                    block = "" if g["block_reason"] in TEAM_BLOCKS else g["block_reason"]
                    state = "ready" if g["block_reason"] in TEAM_BLOCKS else g["run_state"]
                    c.execute("UPDATE goals SET paused=1, run_state=?, block_reason=?, updated_at=? WHERE id=?",
                              (state, block, now, g["id"]))
                    if not g["paused"]:
                        c.execute("INSERT INTO goal_events(goal_id,kind,source,payload_json,by,created_at) "
                                  "VALUES(?,?,?,?,?,?)", (g["id"], "paused", "host", _j({"reason": REVIEW_REMOVED}),
                                                          "host:review_removed", now))
                    self._recompute_wake(c, g["id"])
                goals.append(g["id"])
            c.execute("INSERT INTO review_migrations(name,done_at,detail_json) VALUES(?,?,?)",
                      (REVIEW_REMOVED, now, _j({"pairs_disabled": pairs, "goals": goals})))

    def review_removed_goals(self) -> list:
        """Mục tiêu được gỡ người review lúc nâng lên 0.142.0 (để giao diện nói rõ vì sao chúng đang dừng)."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT detail_json FROM review_migrations WHERE name=?", (REVIEW_REMOVED,)).fetchone()
        return list(json.loads(r["detail_json"]).get("goals") or []) if r else []

    def _backup_before(self, marker_table: str, suffix: str) -> None:
        """Lần đầu mã mới mở một kho có từ trước (chưa có bảng `marker_table`), chép nguyên kho thành
        `resonance.sqlite3<suffix>` cạnh file gốc để khôi phục tay (A1: `.pre-a1.bak`, A2: `.pre-a2.bak`). Dùng API
        backup của SQLite nên lấy được cả phần còn nằm trong WAL. Chỉ chép một lần: bản sao đã có thì không ghi đè.
        Kho mới tinh thì không chép."""
        bak = self.path.with_name(self.path.name + suffix)
        if bak.exists() or not self.path.is_file() or self.path.stat().st_size == 0:
            return
        with closing(sqlite3.connect(str(self.path), timeout=10)) as src:
            names = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "goals" not in names or marker_table in names:
                return
            tmp = bak.with_name(bak.name + ".tmp")
            with closing(sqlite3.connect(str(tmp))) as dst:
                src.backup(dst)
            os.replace(tmp, bak)

    def _t2_init_pulse(self) -> None:
        """T2 (thiết kế mục 2, 12): mỗi agent đã đăng ký có một dòng `agent_pulse` tổng hợp (`context_ref = '*'`). Agent
        đang bật Cộng hưởng lúc nâng cấp nhận `resumed_at = lúc nâng cấp` (reaction cũ không được tính lại), agent tắt ở
        trạng thái `off`. Chỉ chèn dòng còn thiếu, không đụng dòng đã có, nên chạy lại mỗi lần mở kho vô hại."""
        now = time.time()
        with self._Tx(self) as c:
            for r in c.execute("SELECT agent_key, enabled, status FROM resonance_agents").fetchall():
                on = bool(r["enabled"]) and r["status"] == "active"
                c.execute("INSERT OR IGNORE INTO agent_pulse(agent_key, context_ref, state, resumed_at, updated_at) "
                          "VALUES(?,?,?,?,?)", (r["agent_key"], "*", "awake" if on else "off", now if on else None, now))

    @staticmethod
    def _mark_resumed(c, agent_key: str, now: float) -> None:
        """Cộng hưởng (bật lại): ghi `resumed_at = now` vào MỌI dòng `agent_pulse` của agent (thiết kế mục 2). Bộ đếm kích
        hoạt chỉ tính sự kiện sau mốc này: bật lại không phát lại phản hồi cũ."""
        c.execute("INSERT INTO agent_pulse(agent_key, context_ref, state, resumed_at, updated_at) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(agent_key, context_ref) DO UPDATE SET resumed_at=excluded.resumed_at, "
                  "state=CASE WHEN agent_pulse.state='off' THEN 'awake' ELSE agent_pulse.state END, "
                  "updated_at=excluded.updated_at", (agent_key, "*", "awake", now, now))
        # T3 (thiết kế 5.2): từ `off` bật lại thì về B3 (giữ ước lượng cũ) và có lịch chủ động lại sau một ngày.
        c.execute("UPDATE agent_pulse SET resumed_at=?, "
                  "tier=CASE WHEN state='off' THEN 3 ELSE tier END, "
                  "last_change_at=CASE WHEN state='off' THEN ? ELSE last_change_at END, "
                  "last_change_dir=CASE WHEN state='off' THEN 0 ELSE last_change_dir END, "
                  "next_due_at=CASE WHEN state='off' AND context_ref<>'*' THEN ? ELSE next_due_at END, "
                  "state=CASE WHEN state='off' THEN 'awake' ELSE state END, "
                  "updated_at=? WHERE agent_key=?", (now, now, now + 86400.0, now, agent_key))

    @staticmethod
    def _mark_off(c, agent_key: str, now: float) -> None:
        c.execute("INSERT INTO agent_pulse(agent_key, context_ref, state, updated_at) VALUES(?,?,?,?) "
                  "ON CONFLICT(agent_key, context_ref) DO UPDATE SET state='off', updated_at=excluded.updated_at",
                  (agent_key, "*", "off", now))
        c.execute("UPDATE agent_pulse SET state='off', updated_at=? WHERE agent_key=?", (now, agent_key))

    def resumed_at(self, agent_key: str, context_ref: str = "*") -> Optional[float]:
        """Mốc bật lại Cộng hưởng gần nhất của agent cho ngữ cảnh (mốc muộn nhất của dòng ngữ cảnh và dòng '*').
        None: chưa có mốc nào."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT MAX(resumed_at) FROM agent_pulse WHERE agent_key=? AND context_ref IN (?, '*')",
                          (str(agent_key or ""), str(context_ref or "*"))).fetchone()
            return float(r[0]) if r and r[0] is not None else None

    def pulse_rows(self, agent_key: str) -> list:
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute("SELECT * FROM agent_pulse WHERE agent_key=? ORDER BY context_ref",
                                               (str(agent_key or ""),)).fetchall()]

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        # WAL is stored in the file, so it is set only when the file is not in WAL yet (2026-11-09). Setting it on every
        # connection waited for the lock whenever another connection was writing: on the owner's VPS that wait, on the
        # event loop under /resonance/agents, froze the whole server for 2 to 8 s at a time.
        if str(c.execute("PRAGMA journal_mode").fetchone()[0]).lower() != "wal":
            c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        return c

    class _Tx:
        """BEGIN IMMEDIATE ... COMMIT; lỗi thì ROLLBACK. Giữ khoá ghi từ đầu để hai lượt không chen nhau."""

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

    # ───────────── sổ đăng ký agent (A1) ─────────────
    # Mã agent do host cấp, độc lập với slug: trùng tên file không đủ để kế thừa quyền hay mục tiêu. Mọi thao tác ĐỔI
    # chỉ dành cho owner (qua API của host); không có tool nào gọi tới đây. Mỗi lần đổi công tắc hay trạng thái tăng
    # `config_version` và ghi một dòng `resonance_agent_events`.

    @staticmethod
    def _agent(r) -> dict:
        return {"agent_key": r["agent_key"], "brain_id": r["brain_id"], "slug": r["slug"], "status": r["status"],
                "enabled": bool(r["enabled"]), "config_version": int(r["config_version"]),
                "created_at": r["created_at"], "updated_at": r["updated_at"]}

    @staticmethod
    def _owner_only(p: Principal) -> None:
        if p.kind != "owner":
            raise PermissionError("chỉ chủ dự án mới đổi được sổ đăng ký agent")

    @staticmethod
    def _agent_event(c, r, kind: str, by: str, after: Optional[int], payload: Optional[dict] = None,
                     now: Optional[float] = None) -> None:
        c.execute("INSERT INTO resonance_agent_events(agent_key,brain_id,kind,by,version_before,version_after,"
                  "payload_json,created_at) VALUES(?,?,?,?,?,?,?,?)",
                  (r["agent_key"], r["brain_id"], kind, by, int(r["config_version"]), after,
                   _j(payload or {}), now or time.time()))

    @staticmethod
    def _live_agent_row(c, brain_id: str, slug: str):
        return c.execute("SELECT * FROM resonance_agents WHERE brain_id=? AND slug=? AND status IN ('active','missing')",
                         (brain_id, str(slug or ""))).fetchone()

    def _insert_agent(self, c, brain_id: str, slug: str, enabled: bool, by: str, now: float, payload=None):
        key = "ag_" + secrets.token_hex(8)
        c.execute("INSERT INTO resonance_agents(agent_key,brain_id,slug,status,enabled,config_version,created_at,"
                  "updated_at) VALUES(?,?,?,?,?,?,?,?)",
                  (key, brain_id, str(slug), "active", 1 if enabled else 0, 1, now, now))
        r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=?", (key,)).fetchone()
        c.execute("INSERT INTO resonance_agent_events(agent_key,brain_id,kind,by,version_before,version_after,"
                  "payload_json,created_at) VALUES(?,?,?,?,?,?,?,?)",
                  (key, brain_id, "registered", by, None, 1, _j({"slug": slug, "enabled": bool(enabled),
                                                                  **(payload or {})}), now))
        return r

    def _bump_agent(self, c, r, kind: str, by: str, now: float, payload=None, **cols) -> dict:
        after = int(r["config_version"]) + 1
        sets = "".join(f", {k}=?" for k in cols)
        c.execute(f"UPDATE resonance_agents SET config_version=?, updated_at=?{sets} WHERE agent_key=?",
                  (after, now, *cols.values(), r["agent_key"]))
        self._agent_event(c, r, kind, by, after, payload, now)
        return self._agent(c.execute("SELECT * FROM resonance_agents WHERE agent_key=?", (r["agent_key"],)).fetchone())

    def agent(self, brain_id: str, slug: str) -> Optional[dict]:
        """Dòng còn sống (`active` hay `missing`) của `(brain, slug)`, hoặc None khi chưa đăng ký hay đã nghỉ."""
        with closing(self._conn()) as c:
            r = self._live_agent_row(c, brain_id, slug)
            return self._agent(r) if r else None

    def agent_by_key(self, brain_id: str, agent_key: str) -> Optional[dict]:
        """Đọc theo mã, chỉ trong đúng brain. Mã của brain khác coi như không có."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                          (str(agent_key or ""), brain_id)).fetchone()
            return self._agent(r) if r else None

    def agents_by_keys(self, brain_id: str, agent_keys) -> dict:
        """`agent_by_key` for many keys in ONE connection: {agent_key: row}, keys of another brain left out (2026-11-09).
        The Teams list asked for every member of every team one by one, a new connection each: 225 for 15 teams, 80%
        of the list's time."""
        keys = sorted({str(k or "") for k in (agent_keys or ()) if k})
        if not keys:
            return {}
        out = {}
        with closing(self._conn()) as c:
            for i in range(0, len(keys), 500):
                part = keys[i:i + 500]
                for r in c.execute("SELECT * FROM resonance_agents WHERE brain_id=? AND agent_key IN (%s)"
                                   % ",".join("?" * len(part)), (brain_id, *part)).fetchall():
                    out[r["agent_key"]] = self._agent(r)
        return out

    def agent_any(self, agent_key: str) -> Optional[dict]:
        """Dòng sổ đăng ký theo mã, không lọc brain (host dùng khi chỉ có mã do chính host ghi, vd. reaction chat riêng)."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=?", (str(agent_key or ""),)).fetchone()
            return self._agent(r) if r else None

    def agents(self, brain_id: str, include_retired: bool = False) -> list:
        with closing(self._conn()) as c:
            q = "SELECT * FROM resonance_agents WHERE brain_id=?"
            if not include_retired:
                q += " AND status != 'retired'"
            return [self._agent(r) for r in c.execute(q + " ORDER BY slug, created_at", (brain_id,)).fetchall()]

    def agent_events(self, brain_id: str, agent_key: str, limit: int = 200) -> list:
        with closing(self._conn()) as c:
            rows = c.execute("SELECT * FROM resonance_agent_events WHERE agent_key=? AND brain_id=? ORDER BY id LIMIT ?",
                             (str(agent_key or ""), brain_id, int(limit))).fetchall()
            return [{"kind": r["kind"], "by": r["by"], "version_before": r["version_before"],
                     "version_after": r["version_after"], "payload": json.loads(r["payload_json"] or "{}"),
                     "created_at": r["created_at"]} for r in rows]

    def agent_set_enabled(self, p: Principal, slug: str, enabled: bool) -> Optional[dict]:
        """Chủ dự án bật hay tắt Cộng hưởng cho agent `slug` của brain. Lần bật đầu cấp mã mới.
        Tắt một agent chưa đăng ký thì không có gì để làm (trả None). Agent `missing` không bật được tới khi
        chủ dự án xác nhận (`agent_confirm`), nhưng tắt thì luôn được. Đặt lại đúng giá trị đang có không tăng version.
        Kiểm file agent còn tồn tại là việc của người gọi (host biết cấu trúc brain), không phải của kho."""
        self._owner_only(p)
        slug = str(slug or "").strip()
        if not slug:
            raise AgentStateError("thiếu slug agent")
        now = time.time()
        with self._Tx(self) as c:
            r = self._live_agent_row(c, p.brain_id, slug)
            if r is None:
                if not enabled:
                    return None
                row = self._insert_agent(c, p.brain_id, slug, True, p.by, now)
                self._mark_resumed(c, row["agent_key"], now)
                minted = self._agent(row)
            else:
                # Kiểm trạng thái TRƯỚC nhánh "không đổi" (review PR #590, P2-1): agent missing vẫn giữ cờ bật cũ, nên
                # đặt cờ bật lần nữa không được báo thành công.
                if enabled and r["status"] != "active":
                    raise AgentStateError(f"agent đang {r['status']}, cần chủ dự án xác nhận trước khi bật")
                if bool(r["enabled"]) == bool(enabled):
                    return self._agent(r)
                # T2: mốc bật lại (`resumed_at`) ghi CÙNG giao dịch với công tắc, nên mọi đường bật (route của chủ, lệnh
                # `set_resonance` của trưởng nhóm Toàn quyền) đều có mốc; tắt thì nhịp về `off`.
                if enabled:
                    self._mark_resumed(c, r["agent_key"], now)
                else:
                    self._mark_off(c, r["agent_key"], now)
                return self._bump_agent(c, r, "enabled" if enabled else "disabled", p.by, now,
                                        enabled=1 if enabled else 0)
        _agent_key_minted(p.brain_id, slug, minted["agent_key"])   # first enable minted a new key
        return minted

    def agent_register(self, p: Principal, slug: str) -> dict:
        """Nhóm chat team (spec 2026-10-13 mục 5.1): cấp mã bền cho agent `slug` mà KHÔNG bật Cộng hưởng, để mọi thành
        viên nhóm có danh tính do host quản lý. Đã có dòng sống (`active` hay `missing`) thì trả nguyên dòng đó, không
        đổi `enabled` hay version. Agent đã nghỉ thì cấp mã mới (agent mới cùng tên không thừa hưởng gì). Chỉ chủ dự án
        (hay host thay chủ) gọi; kiểm file agent có thật là việc của người gọi."""
        self._owner_only(p)
        slug = str(slug or "").strip()
        if not slug:
            raise AgentStateError("thiếu slug agent")
        now = time.time()
        with self._Tx(self) as c:
            r = self._live_agent_row(c, p.brain_id, slug)
            if r is not None:
                return self._agent(r)
            minted = self._agent(self._insert_agent(c, p.brain_id, slug, False, p.by, now, {"reason": "team_member"}))
        _agent_key_minted(p.brain_id, slug, minted["agent_key"])
        return minted

    def agent_mark_missing(self, brain_id: str, agent_key: str, by: str = "host") -> Optional[dict]:
        """Host thấy file agent biến mất: dòng `active` chuyển `missing`, version tăng, mọi cổng của mã này đóng.
        Không đụng tới `enabled`: xác nhận lại thì công tắc như cũ. Gọi lặp lại không tăng version."""
        now = time.time()
        with self._Tx(self) as c:
            r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                          (str(agent_key or ""), brain_id)).fetchone()
            if r is None:
                return None
            if r["status"] != "active":
                return self._agent(r)
            return self._bump_agent(c, r, "missing", by, now, status="missing")

    def agent_retire(self, p: Principal, slug: str, reason: str = "deleted") -> Optional[dict]:
        """Xoá agent qua host (hay chủ dự án cho nghỉ): dòng còn sống chuyển `retired` và tắt. Tạo lại cùng slug sau
        đó là agent MỚI, phải bật lại và nhận mã mới; mục tiêu cũ vẫn giữ mã cũ."""
        self._owner_only(p)
        now = time.time()
        with self._Tx(self) as c:
            r = self._live_agent_row(c, p.brain_id, slug)
            if r is None:
                return None
            return self._bump_agent(c, r, "retired", p.by, now, {"reason": str(reason or "")},
                                    status="retired", enabled=0)

    def agent_confirm(self, p: Principal, agent_key: str, same: bool) -> dict:
        """Chủ dự án xử lý agent `missing` khi file cùng slug xuất hiện lại. `same=True`: đúng trợ lý cũ, giữ mã và
        công tắc. `same=False`: trợ lý mới, mã cũ nghỉ (mục tiêu cũ ở lại với mã cũ), mã mới đăng ký ở trạng thái
        tắt. Người gọi phải kiểm file đang có thật trước khi gọi."""
        self._owner_only(p)
        now = time.time()
        with self._Tx(self) as c:
            r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                          (str(agent_key or ""), p.brain_id)).fetchone()
            if r is None:
                raise ScopeError("agent không tồn tại trong brain này")
            if r["status"] != "missing":
                raise AgentStateError(f"agent đang {r['status']}, không cần xác nhận")
            if same:
                if r["enabled"]:
                    self._mark_resumed(c, r["agent_key"], now)
                return self._bump_agent(c, r, "confirmed_same", p.by, now, status="active")
            self._bump_agent(c, r, "retired", p.by, now, {"reason": "replaced"}, status="retired", enabled=0)
            new = self._insert_agent(c, p.brain_id, r["slug"], False, p.by, now, {"replaces": r["agent_key"]})
            return self._agent(new)

    # ───────────── origin of an agent file, and restoring without asking (2026-11-11) ─────────────
    # Owner report: 17 agents of one Store pack all asked "same assistant?" after the pack was uninstalled and installed
    # again, one card at a time, every time. The host asks because a file that comes back under an old name may be a
    # different agent that would inherit a running Auto. Two cases have nothing to decide, so the host settles them:
    # the same Store pack put its own file back (`origin`), or Auto is off and no goal is open (nothing can start).

    @staticmethod
    def _origin_of(c, agent_key: str) -> str:
        r = c.execute("SELECT payload_json FROM resonance_agent_events WHERE agent_key=? AND kind='origin' "
                      "ORDER BY id DESC LIMIT 1", (str(agent_key or ""),)).fetchone()
        try:
            return str((json.loads(r["payload_json"] or "{}") if r else {}).get("origin") or "")
        except (TypeError, ValueError):
            return ""

    def agent_origins(self, brain_id: str) -> dict:
        """{agent_key: origin} for the brain's agents that have one, in one connection. An origin is what the host saw
        the agent's file to be while the key was `active`, for example `pack:javis.ecc-engineering-team`."""
        out = {}
        with closing(self._conn()) as c:
            for r in c.execute("SELECT agent_key, payload_json FROM resonance_agent_events WHERE brain_id=? AND "
                               "kind='origin' ORDER BY id", (brain_id,)).fetchall():
                try:
                    v = str((json.loads(r["payload_json"] or "{}")).get("origin") or "")
                except (TypeError, ValueError):
                    v = ""
                if v:
                    out[r["agent_key"]] = v
                else:
                    out.pop(r["agent_key"], None)
        return out

    def agent_set_origin(self, brain_id: str, agent_key: str, origin: str, by: str = "host") -> bool:
        """Host records where the file of an `active` agent comes from ("" = the user's own file). Kept as an event,
        written only when it changes; `config_version` is untouched, so no gate of this key moves. A key that is not
        `active` is left alone: its origin is what it was when the host last saw its file."""
        origin = str(origin or "")
        with self._Tx(self) as c:
            r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                          (str(agent_key or ""), brain_id)).fetchone()
            if r is None or r["status"] != "active" or self._origin_of(c, r["agent_key"]) == origin:
                return False
            self._agent_event(c, r, "origin", by, int(r["config_version"]), {"origin": origin})
            return True

    FILE_CLOCK_SLACK_S = 1.0

    def agent_restore(self, brain_id: str, agent_key: str, origin: str = "", by: str = "host",
                      file_changed_at: Optional[float] = None, system: bool = False) -> Optional[dict]:
        """Host puts a `missing` agent back to `active` under the SAME key without asking the owner, in the only
        cases with nothing to decide. Returns the row when restored, None when the owner still has to answer.

        - `system`: the system assistant (Javis Core). Its file is made by the platform in every brain and cannot be
          deleted or replaced by the owner, so there is never a different assistant behind its name.
        - `origin` is given and equals the origin recorded while the key was active: the same Store pack put its own
          file back under the same name. Switch, goals and conversations carry on as after "same assistant".
        - `file_changed_at` (the later of the file's mtime and ctime) is no later than the latest `missing` mark of
          this key: the file there now was never replaced or edited after the host marked the key, so the mark was a
          wrong reading and the assistant is the same one (issue #2500). With FILE_CLOCK_SLACK_S of margin: file
          times come from a coarser clock than time.time() (and whole seconds on some disks), so a file put there a
          moment after the mark must never read as older than it.
        - Auto is off and the agent has no open goal: nothing starts on its own whichever answer is given, and turning
          Auto on later is the owner's own decision about the file that is there.
        The caller checks the file is really back, as for `agent_confirm`."""
        now = time.time()
        with self._Tx(self) as c:
            r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                          (str(agent_key or ""), brain_id)).fetchone()
            if r is None or r["status"] != "missing":
                return None
            marked = None
            if file_changed_at is not None:
                m = c.execute("SELECT created_at FROM resonance_agent_events WHERE agent_key=? AND kind='missing' "
                              "ORDER BY id DESC LIMIT 1", (r["agent_key"],)).fetchone()
                marked = float(m["created_at"]) if m is not None else None
            if system:
                why = {"reason": "system_assistant"}
            elif origin and self._origin_of(c, r["agent_key"]) == str(origin):
                why = {"reason": "same_origin", "origin": str(origin)}
            elif marked is not None and float(file_changed_at) <= marked - self.FILE_CLOCK_SLACK_S:
                why = {"reason": "file_unchanged"}
            elif not r["enabled"] and not c.execute(
                    "SELECT 1 FROM goals g JOIN goal_agents a ON a.goal_id=g.id WHERE a.agent_key=? AND g.brain_id=? "
                    "AND g.status='active' LIMIT 1", (r["agent_key"], brain_id)).fetchone():
                why = {"reason": "nothing_open"}
            else:
                return None
            if r["enabled"]:
                self._mark_resumed(c, r["agent_key"], now)
            return self._bump_agent(c, r, "restored", by, now, why, status="active")

    def session_agent(self, brain_id: str, session_id: str, slug: str, session_created_at: float,
                      pin: bool = True) -> Optional[dict]:
        """Agent của một phiên trò chuyện `agent:<slug>`, GHIM theo phiên (review PR #590, P1-1).

        Slug chỉ là tên file: xoá rồi tạo lại cùng slug là agent khác với mã khác. Nên phiên đã ghim vào mã A thì
        mãi là của A: A còn `active` thì trả A, A đã `missing` hay `retired` thì trả None, KHÔNG tự chuyển sang mã
        mới của cùng slug. A1 chưa có thao tác chủ dự án nối lại phiên cũ; muốn dùng agent mới thì mở phiên mới.

        Phiên chưa ghim được ghim vào dòng `active` hiện tại của slug khi và chỉ khi chắc nó thuộc dòng đó:
        - đây là mã DUY NHẤT từng có của `(brain, slug)` (gồm phiên mở trước lần bật đầu tiên), hoặc
        - phiên được tạo từ lúc mã đó được cấp trở đi (`session_created_at` >= `created_at` của mã).
        Phiên tạo dưới thời một mã cũ mà chưa ghim (chưa có lượt nào) thì không được nhận mã mới: trả None.
        Ghim một lần, ghi sự kiện `session_pinned`; ghim trùng thì bản đã có thắng."""
        sid = str(session_id or "").strip()
        if not sid:
            return None
        now = time.time()
        with self._Tx(self) as c:
            link = c.execute("SELECT * FROM session_agents WHERE session_id=?", (sid,)).fetchone()
            if link is not None:
                if link["brain_id"] != brain_id:
                    return None
                r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                              (link["agent_key"], brain_id)).fetchone()
                return self._agent(r) if r is not None and r["status"] == "active" and r["slug"] == slug else None
            r = self._live_agent_row(c, brain_id, slug)
            if r is None or r["status"] != "active":
                return None
            n = int(c.execute("SELECT COUNT(*) FROM resonance_agents WHERE brain_id=? AND slug=?",
                              (brain_id, str(slug))).fetchone()[0])
            if n > 1 and float(session_created_at or 0) < float(r["created_at"]):
                return None
            if not pin:
                # Chỉ hỏi (giao diện xem trạng thái phiên): cùng luật, không ghi liên kết.
                return self._agent(r)
            c.execute("INSERT INTO session_agents(session_id,brain_id,agent_key,by,created_at) VALUES(?,?,?,?,?)",
                      (sid, brain_id, r["agent_key"], "host", now))
            c.execute("INSERT INTO resonance_agent_events(agent_key,brain_id,kind,by,version_before,version_after,"
                      "payload_json,created_at) VALUES(?,?,?,?,?,?,?,?)",
                      (r["agent_key"], brain_id, "session_pinned", "host", int(r["config_version"]),
                       int(r["config_version"]), _j({"session_id": sid}), now))
            return self._agent(r)

    def session_pin(self, session_id: str) -> Optional[dict]:
        """Đọc liên kết phiên → mã agent đã ghim (để xem và kiểm), None khi chưa ghim."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM session_agents WHERE session_id=?", (str(session_id or ""),)).fetchone()
            return {"session_id": r["session_id"], "brain_id": r["brain_id"], "agent_key": r["agent_key"],
                    "created_at": r["created_at"]} if r else None

    def session_pins(self, session_ids) -> dict:
        """{session_id: agent_key} cho nhiều phiên trong MỘT lần đọc (0.142.0). Tab Công việc và huy hiệu việc đọc ghim
        của hàng trăm phiên; mở một kết nối cho mỗi phiên tốn ~4 ms trên Windows, 20 trợ lý x 150 phiên là 15 giây."""
        ids = [str(x) for x in (session_ids or []) if x]
        out: dict = {}
        if not ids:
            return out
        with closing(self._conn()) as c:
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                q = ",".join("?" * len(part))
                for r in c.execute(f"SELECT session_id, agent_key FROM session_agents WHERE session_id IN ({q})", part):
                    out[r["session_id"]] = r["agent_key"]
        return out

    # ───────────── bản ghi ý định ─────────────

    def add_intent(self, p: Principal, session_id: str, message_id, text: str, constraints=(),
                   prev_intent_id: Optional[str] = None, relation: str = "") -> dict:
        """Ghi nguyên văn lời người dùng. `prev_intent_id`: ý định của revision trước khi tin này cập nhật
        một mục tiêu; `relation`: "amend" (bổ sung) hay "replace" (thay chỉ dẫn đã nêu)."""
        rec = self.new_intent(p, session_id, message_id, text, constraints, prev_intent_id, relation)
        with self._Tx(self) as c:
            self._insert_intent(c, p, rec)
        return rec

    def new_intent(self, p: Principal, session_id: str, message_id, text: str, constraints=(),
                   prev_intent_id: Optional[str] = None, relation: str = "") -> dict:
        """Dựng bản ghi ý định CHƯA ghi; `revise(intent=...)` ghi nó cùng transaction với revision."""
        return {"id": _nid("in"), "brain_id": p.brain_id, "session_id": str(session_id or ""),
                "message_id": message_id, "text": str(text or ""),
                "constraints": [str(x).strip() for x in (constraints or ()) if str(x).strip()],
                "prev_intent_id": prev_intent_id, "relation": str(relation or ""), "created_at": time.time()}

    def _insert_intent(self, c, p: Principal, rec: dict) -> None:
        if rec.get("brain_id") != p.brain_id:
            raise ScopeError("bản ghi ý định không thuộc brain này")
        if rec.get("prev_intent_id"):
            self._intent(c, p, rec["prev_intent_id"])
        c.execute("INSERT INTO intents VALUES(?,?,?,?,?,?,?,?,?)",
                  (rec["id"], rec["brain_id"], rec["session_id"], rec["message_id"], rec["text"],
                   _j(rec["constraints"]), rec.get("prev_intent_id"), rec.get("relation") or "", rec["created_at"]))

    def _intent(self, c, p: Principal, intent_id: str) -> dict:
        r = c.execute("SELECT * FROM intents WHERE id=?", (intent_id,)).fetchone()
        if r is None or r["brain_id"] != p.brain_id:
            raise ScopeError("bản ghi ý định không tồn tại trong brain này")
        return {"id": r["id"], "text": r["text"], "constraints": json.loads(r["constraints_json"] or "[]"),
                "prev_intent_id": r["prev_intent_id"], "relation": r["relation"]}

    def get_intent(self, p: Principal, intent_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            try:
                return self._intent(c, p, intent_id)
            except ScopeError:
                return None

    # ───────────── mục tiêu ─────────────

    def _record(self, c, row) -> R.GoalRecord:
        rv = c.execute("SELECT * FROM goal_revisions WHERE goal_id=? AND revision=?",
                       (row["id"], row["revision"])).fetchone()
        fr = json.loads(rv["frame_json"]) if rv else {}
        return R.GoalRecord(
            id=row["id"], brain_id=row["brain_id"], owner=row["owner"], revision=row["revision"],
            output_root=row["output_root"], request_ref=row["request_ref"],
            intent_id=rv["intent_id"] if rv else "", session_id=row["session_id"],
            understanding=fr.get("understanding", ""), criteria=tuple(fr.get("criteria") or ()),
            assumptions=tuple(fr.get("assumptions") or ()), constraints=tuple(fr.get("constraints") or ()),
            targets=tuple(fr.get("targets") or ()), open_questions=tuple(fr.get("open_questions") or ()),
            horizon=dict(fr.get("horizon") or {}), relevant_quote=fr.get("relevant_quote", ""),
            guards=tuple(fr.get("guards") or ()), guard_seq=int(fr.get("guard_seq") or 0),
            stage=fr.get("stage", "discovery"), mode=fr.get("mode", "achieve"), status=row["status"],
            budget_calls=row["budget_calls"], calls_used=row["calls_used"], paused=bool(row["paused"]),
            method_ref=row["method_ref"] or R.DEFAULT_METHOD, method_prev_ref=row["method_prev_ref"] or "",
            method_revision=int(row["method_revision"] or 0), explore_used=int(row["explore_used"] or 0),
            method_prev_revision=int(row["method_prev_revision"] or 0),
            agent_key=self._goal_agent(c, row["id"]))

    @staticmethod
    def _goal_agent(c, goal_id: str) -> str:
        r = c.execute("SELECT agent_key FROM goal_agents WHERE goal_id=?", (goal_id,)).fetchone()
        return r["agent_key"] if r else ""

    @staticmethod
    def _agent_block(c, brain_id: str, agent_key: str, version=None) -> str:
        """Lý do mã agent KHÔNG được tác động lúc này, đọc trong giao dịch của người gọi; rỗng là được. Cùng nghĩa với
        `resonance.agent_gate`, để kiểm lại ngay trong giao dịch ghi (không chỉ ở bước kiểm trước đó)."""
        if not agent_key:
            return "unassigned"
        r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?", (agent_key, brain_id)).fetchone()
        if r is None:
            return "agent_unknown"
        if r["status"] != "active":
            return "agent_" + str(r["status"])
        if not r["enabled"]:
            return "agent_off"
        if version is not None and int(version) != int(r["config_version"]):
            return "agent_changed"
        return ""

    def _goal_row(self, c, p: Principal, goal_id: str):
        r = c.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
        if r is None or r["brain_id"] != p.brain_id:
            return None
        return r

    def find_by_key(self, p: Principal, idempotency_key: str) -> Optional[R.GoalRecord]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM goals WHERE brain_id=? AND idempotency_key=?",
                          (p.brain_id, idempotency_key)).fetchone()
            return self._record(c, r) if r else None

    def create(self, p: Principal, intent_id: str, frame: dict, idempotency_key: str, session_id: str = "",
               output_root: Optional[str] = None, output_base: Optional[str] = None, budget_calls: int = 0,
               message_ref: Optional[str] = None, work_due_at: Optional[float] = None,
               handoff_owner: Optional[str] = None, agent_key: Optional[str] = None,
               agent_version: Optional[int] = None, turn_seq: Optional[int] = None) -> tuple:
        """Trả (GoalRecord, đã_tạo_mới). Cùng khoá chống trùng thì trả mục tiêu cũ, không ghi gì thêm.

        A1: `agent_key` gắn mục tiêu vào một agent (bảng goal_agents) trong CÙNG giao dịch, sau khi kiểm lại ngay tại
        đây agent còn `active`, bật và đúng `agent_version`; không đạt thì AgentStateError, không ghi gì.

        A4: mục tiêu mới có đường sản phẩm LUÔN chờ chủ dự án cho phép phạm vi (D1, không cấp từ lời chat): ghi yêu cầu
        phạm vi trong cùng giao dịch; lập trong lượt chat thì lượt đó nhận liên kết `draft` (`turn_seq`: ảnh chụp thứ
        tự quyền đầu lượt)."""
        now = time.time()
        msg = message_ref or idempotency_key
        with self._Tx(self) as c:
            old = c.execute("SELECT * FROM goals WHERE brain_id=? AND idempotency_key=?",
                            (p.brain_id, idempotency_key)).fetchone()
            if old is not None:
                return self._record(c, old), False
            if agent_key is not None:
                why = self._agent_block(c, p.brain_id, agent_key, agent_version)
                if why:
                    raise AgentStateError(why)
            intent = self._intent(c, p, intent_id)
            missing = [x for x in intent["constraints"] if x not in (frame.get("constraints") or [])]
            if missing:
                raise R.GoalRejected(f"khung mục tiêu bỏ ràng buộc người dùng đã nêu: {missing}")
            gid = _nid("g")
            root = output_root or str(Path(output_base or (Path(STATE_DIR) / "resonance" / "outputs")) / gid)
            c.execute("INSERT INTO goals(id,brain_id,owner,revision,status,session_id,request_ref,idempotency_key,"
                      "output_root,user_constraints_json,budget_calls,calls_used,paused,created_at,updated_at) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (gid, p.brain_id, p.id, 1, "active", str(session_id or ""), msg, idempotency_key, root,
                       _j(intent["constraints"]), max(0, int(budget_calls)), 0, 0, now, now))
            c.execute("INSERT INTO goal_revisions VALUES(?,?,?,?,?,?,?)",
                      (gid, 1, intent_id, _j(frame), "tạo", p.by, now))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,message_ref,payload_json,by,"
                      "idempotency_key,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                      (gid, 1, "created", "host", msg, _j({"intent_id": intent_id}), p.by, "created", now))
            c.execute("INSERT INTO outbox(goal_id,kind,payload_json,created_at) VALUES(?,?,?,?)",
                      (gid, "goal.created", _j({"revision": 1}), now))
            # M3: mục tiêu mới được làm ngay ở lượt tick kế tiếp; có guard thì có lịch quan sát riêng. Lập trong một
            # lượt chat thì lịch được GIỮ tới khi bàn giao cuối lượt (work_due_at), để việc nền không chen vào giữa lượt.
            # A2: lý do `created` đủ điều kiện ngay; lập trong lượt chat thì chỉ GIỜ THỨC lùi tới mốc đối soát bàn giao.
            self._reason_event(c, gid, p.brain_id, "created", "rev:1", 1, due_at=now,
                               wake_at=float(work_due_at) if work_due_at else now)
            if agent_key:
                c.execute("INSERT INTO goal_agents(goal_id,brain_id,agent_key,by,created_at) VALUES(?,?,?,?,?)",
                          (gid, p.brain_id, agent_key, p.by, now))
                # 0.142.0: mục tiêu MỚI không còn gắn người review cố định. Cần kiểm chứng thì đó là một việc riêng giao
                # cho trợ lý phù hợp (tab Công việc). `attach_reviewer_teams` chỉ để test dựng lại mục tiêu kiểu cũ (A5),
                # để đường review của các mục tiêu cũ còn được kiểm.
                if self.attach_reviewer_teams:
                    self._attach_team(c, gid, p.brain_id, agent_key, now)
            row = c.execute("SELECT * FROM goals WHERE id=?", (gid,)).fetchone()
            self._scope_sync(c, row, 1, frame, now, p.by, origin_ref=msg, turn_seq=turn_seq)
            if handoff_owner:
                self._open_handoff(c, gid, 1, msg, handoff_owner, now, agent_key, agent_version)
                if agent_key:
                    self._open_binding(c, row, 1, "handoff", msg, agent_key, int(agent_version or 0), now,
                                       turn_seq=turn_seq)
            if frame.get("guards"):
                self._reason_timer(c, gid, p.brain_id, "guard_observe", now + R.GUARD_OBSERVE_S, 1, now)
            return self._record(c, row), True

    def get(self, p: Principal, goal_id: str) -> Optional[R.GoalRecord]:
        with closing(self._conn()) as c:
            r = self._goal_row(c, p, goal_id)
            return self._record(c, r) if r else None

    def get_revision(self, p: Principal, goal_id: str, revision: int) -> Optional[dict]:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            r = c.execute("SELECT frame_json FROM goal_revisions WHERE goal_id=? AND revision=?",
                          (goal_id, int(revision))).fetchone()
            return json.loads(r["frame_json"]) if r else None

    def list_open(self, p: Principal, session_id: Optional[str] = None, agent_key: Optional[str] = None,
                  unassigned: bool = False) -> list:
        """Mục tiêu đang mở của brain. `agent_key`: chỉ của đúng agent đó. `unassigned`: chỉ mục tiêu chưa gán."""
        with closing(self._conn()) as c:
            q = "SELECT * FROM goals WHERE brain_id=? AND status='active'"
            args = [p.brain_id]
            if session_id is not None:
                q += " AND session_id=?"
                args.append(str(session_id))
            if agent_key is not None:
                q += " AND id IN (SELECT goal_id FROM goal_agents WHERE agent_key=?)"
                args.append(str(agent_key))
            if unassigned:
                q += " AND id NOT IN (SELECT goal_id FROM goal_agents)"
            q += " ORDER BY updated_at DESC"
            return [self._record(c, r) for r in c.execute(q, args).fetchall()]

    def agent_goal_rows(self, p: Principal, agent_key: str, limit: int = 40) -> list:
        """Mục tiêu của một trợ lý cho tab Công việc (0.142.0): mục tiêu nó làm (`goal_agents`) và mục tiêu cũ nó đang là
        người review (đội A5 còn `active`). Đang mở trước, rồi mới nhất. Bản đọc nhẹ, không dựng cả thẻ mục tiêu.

        `limit` chỉ áp cho mục tiêu ĐÃ KẾT THÚC: mục tiêu đang mở luôn trả đủ (không giấu việc đang chạy hay cần chủ sau
        một trần cố định). `revision` đi kèm để Tiếp tục, Huỷ gửi đúng revision đang hiện."""
        key = str(agent_key or "")
        lim = max(0, int(limit))
        union = ("SELECT g.*, 'owner' AS role FROM goals g JOIN goal_agents a ON a.goal_id=g.id "
                 "WHERE g.brain_id=? AND a.agent_key=? "
                 "UNION ALL SELECT g.*, 'reviewer' AS role FROM goals g JOIN goal_team t ON t.goal_id=g.id "
                 "WHERE g.brain_id=? AND t.reviewer_agent_key=? AND t.status='active' AND g.status='active'")
        args = (p.brain_id, key, p.brain_id, key)
        with closing(self._conn()) as c:
            rows = c.execute(f"SELECT * FROM ({union}) WHERE status='active' ORDER BY updated_at DESC", args).fetchall()
            if lim:
                rows += c.execute(f"SELECT * FROM ({union}) WHERE status!='active' ORDER BY updated_at DESC LIMIT ?",
                                  args + (lim,)).fetchall()
            removed = set()
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_migrations'").fetchone():
                m = c.execute("SELECT detail_json FROM review_migrations WHERE name=?", (REVIEW_REMOVED,)).fetchone()
                removed = set(json.loads(m["detail_json"]).get("goals") or []) if m else set()
            out = []
            for r in rows:
                rec = self._record(c, r)
                code = ""
                if r["status"] == "active" and r["paused"]:
                    code = REVIEW_REMOVED if r["id"] in removed else "paused"
                elif r["status"] == "cancelled" and c.execute(
                        "SELECT 1 FROM goal_events WHERE goal_id=? AND kind='expired' LIMIT 1", (r["id"],)).fetchone():
                    code = "stuck_closed"
                out.append({"id": r["id"], "status": r["status"], "run_state": r["run_state"], "reason_code": code,
                            "block_reason": r["block_reason"], "paused": bool(r["paused"]), "role": r["role"],
                            "session_id": r["session_id"], "request_ref": r["request_ref"],
                            "revision": int(r["revision"]), "understanding": rec.understanding,
                            "updated_at": r["updated_at"]})
            return out

    def goal_agent_key(self, p: Principal, goal_id: str) -> str:
        """Mã trợ lý làm mục tiêu (chỉ trong đúng brain), rỗng khi không có. Tab Công việc dùng để không giao kiểm
        chứng một mục tiêu cho chính trợ lý làm nó."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return ""
            return self._goal_agent(c, goal_id)

    def revise(self, p: Principal, goal_id: str, expected_revision: int, frame: dict, reason: str,
               intent_id: Optional[str] = None, message_ref: str = "", relation: str = "",
               intent: Optional[dict] = None, work_due_at: Optional[float] = None,
               handoff_owner: Optional[str] = None, agent_key: Optional[str] = None,
               agent_version: Optional[int] = None, turn_seq: Optional[int] = None) -> R.GoalRecord:
        """A1: có `agent_key` thì mục tiêu phải thuộc đúng agent đó (ScopeError nếu không) và agent còn `active`, bật,
        đúng `agent_version`, kiểm trong cùng giao dịch (AgentStateError).

        A4: revision mới cùng đích tự có quyền revision từ gốc đang active; khác đích thì chờ chủ dự án (mục 5.3). Bản
        nộp và liên kết của revision cũ được thay chỗ; lượt chat nhận liên kết cho revision mới theo luật ghim gốc."""
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if agent_key is not None:
                if self._goal_agent(c, goal_id) != agent_key:
                    raise ScopeError("mục tiêu không thuộc trợ lý này")
                why = self._agent_block(c, p.brain_id, agent_key, agent_version)
                if why:
                    raise AgentStateError(why)
            if int(row["revision"]) != int(expected_revision):
                raise ConflictError(f"mục tiêu đang ở revision {row['revision']}, không phải {expected_revision}")
            user_cons = json.loads(row["user_constraints_json"] or "[]")
            if intent is not None:
                # Ghi ý định trong CÙNG transaction: revision bị từ chối thì ý định cũng không còn.
                self._insert_intent(c, p, intent)
                intent_id = intent["id"]
            if intent_id:
                for x in self._intent(c, p, intent_id)["constraints"]:
                    if x not in user_cons:
                        user_cons.append(x)
            missing = [x for x in user_cons if x not in (frame.get("constraints") or [])]
            if missing:
                raise R.GoalRejected(f"không được bỏ ràng buộc người dùng đã nêu: {missing}")
            prev = c.execute("SELECT * FROM goal_revisions WHERE goal_id=? AND revision=?",
                             (goal_id, row["revision"])).fetchone()
            old_fr = json.loads(prev["frame_json"]) if prev else {}
            diff = {k: {"from": old_fr.get(k), "to": frame.get(k)} for k in frame if old_fr.get(k) != frame.get(k)}
            rev = int(row["revision"]) + 1
            c.execute("INSERT INTO goal_revisions VALUES(?,?,?,?,?,?,?)",
                      (goal_id, rev, intent_id or (prev["intent_id"] if prev else ""), _j(frame), reason[:500], p.by, now))
            c.execute("UPDATE goals SET revision=?, user_constraints_json=?, updated_at=? WHERE id=?",
                      (rev, _j(user_cons), now, goal_id))
            # A3: cách làm vừa học chỉ thuộc revision cũ; lượt giữ còn `held` được trả, bài học hết phạm vi.
            self._close_goal_holds(c, goal_id, "reframed", now, revision=int(row["revision"]))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,message_ref,payload_json,by,"
                      "idempotency_key,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                      (goal_id, rev, "reframe", "host", str(message_ref or ""),
                       _j({"reason": reason[:500], "relation": relation, "diff": diff}), p.by,
                       f"reframe:{rev}", now))
            c.execute("INSERT INTO outbox(goal_id,kind,payload_json,created_at) VALUES(?,?,?,?)",
                      (goal_id, "goal.revised", _j({"revision": rev}), now))
            self._retire_old_revision(c, goal_id, rev, now)
            self._scope_sync(c, row, rev, frame, now, p.by, origin_ref=str(message_ref or ""), turn_seq=turn_seq)
            # Cách hiểu mới cần được làm lại; trạng thái chờ người dùng xác nhận revision cũ không còn đúng.
            if row["status"] == "active":
                self._reason_event(c, goal_id, row["brain_id"], "revised", f"rev:{rev}", rev, due_at=now,
                                   wake_at=float(work_due_at) if work_due_at else now)
                if handoff_owner:
                    self._open_handoff(c, goal_id, rev, str(message_ref or ""), handoff_owner, now, agent_key,
                                       agent_version)
                    if agent_key:
                        self._open_binding(c, row, rev, "handoff", str(message_ref or ""), agent_key,
                                           int(agent_version or 0), now, turn_seq=turn_seq)
                if frame.get("guards") and not c.execute(
                        "SELECT 1 FROM wake_reasons WHERE goal_id=? AND slot='observe' AND state='pending'",
                        (goal_id,)).fetchone():
                    self._reason_timer(c, goal_id, row["brain_id"], "guard_observe", now + R.GUARD_OBSERVE_S, rev, now)
            return self._record(c, c.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone())

    def set_paused(self, p: Principal, goal_id: str, paused: bool) -> None:
        """Chỉ người dùng (owner) đổi pause. Agent không tự bỏ pause của người dùng."""
        if p.kind != "owner":
            raise PermissionError("chỉ người dùng mới tạm dừng hoặc tiếp tục mục tiêu")
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            c.execute("UPDATE goals SET paused=?, updated_at=? WHERE id=?", (1 if paused else 0, time.time(), goal_id))
            cur = c.execute("INSERT INTO goal_events(goal_id,kind,source,payload_json,by,created_at) VALUES(?,?,?,?,?,?)",
                            (goal_id, "paused" if paused else "resumed", "owner", "{}", p.by, time.time()))
            if not paused:
                # Tiếp tục: thức ngay một lần để xét lại (chỉ kiểm); đầu ra đã lưu trước khi dừng được dùng lại, không
                # gọi model lần nữa. Lý do đang chờ (góp ý, thử lại) vẫn còn và được xét theo trần hiện tại (A2).
                self._reason_event(c, goal_id, p.brain_id, "resumed", f"ev:{cur.lastrowid}", int(row["revision"]))
            else:
                self._recompute_wake(c, goal_id)

    def add_calls_used(self, p: Principal, goal_id: str, n: int) -> None:
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            c.execute("UPDATE goals SET calls_used=calls_used+?, updated_at=? WHERE id=?",
                      (max(0, int(n)), time.time(), goal_id))

    # ───────────── sự kiện và outbox ─────────────

    def append_event(self, p: Principal, goal_id: str, kind: str, payload: dict, idempotency_key: Optional[str] = None,
                     revision: Optional[int] = None, source: str = "host", message_ref: str = "") -> int:
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if idempotency_key:
                old = c.execute("SELECT id FROM goal_events WHERE goal_id=? AND idempotency_key=?",
                                (goal_id, idempotency_key)).fetchone()
                if old is not None:
                    return int(old["id"])
            cur = c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,message_ref,payload_json,by,"
                            "idempotency_key,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                            (goal_id, revision, kind, source, str(message_ref or ""), _j(payload or {}), p.by,
                             idempotency_key, time.time()))
            return int(cur.lastrowid)

    def events(self, p: Principal, goal_id: str, limit: int = 500) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            rows = c.execute("SELECT * FROM goal_events WHERE goal_id=? ORDER BY id LIMIT ?",
                             (goal_id, int(limit))).fetchall()
            return [{"id": r["id"], "kind": r["kind"], "revision": r["revision"], "source": r["source"],
                     "message_ref": r["message_ref"], "payload": json.loads(r["payload_json"] or "{}"),
                     "by": r["by"], "created_at": r["created_at"]} for r in rows]

    def events_for_message(self, p: Principal, message_ref: str) -> list:
        """Sự kiện tạo/sửa mục tiêu do đúng một tin nhắn gây ra. Đầu vào của route_request."""
        with closing(self._conn()) as c:
            rows = c.execute("SELECT e.goal_id, e.kind, e.message_ref FROM goal_events e JOIN goals g "
                             "ON g.id=e.goal_id WHERE e.message_ref=? AND g.brain_id=? ORDER BY e.id",
                             (str(message_ref), p.brain_id)).fetchall()
            return [{"goal_id": r["goal_id"], "kind": r["kind"], "message_ref": r["message_ref"]} for r in rows]

    def outbox_pending(self, limit: int = 100) -> list:
        with closing(self._conn()) as c:
            rows = c.execute("SELECT * FROM outbox WHERE delivered_at IS NULL ORDER BY id LIMIT ?",
                             (int(limit),)).fetchall()
            return [{"id": r["id"], "goal_id": r["goal_id"], "kind": r["kind"],
                     "payload": json.loads(r["payload_json"] or "{}"), "created_at": r["created_at"]} for r in rows]

    def outbox_mark_delivered(self, outbox_id: int) -> None:
        with self._Tx(self) as c:
            c.execute("UPDATE outbox SET delivered_at=? WHERE id=? AND delivered_at IS NULL", (time.time(), int(outbox_id)))

    # ═══════════════════ M3: lịch, trạng thái chạy, sổ hành động, đánh giá, bằng chứng ═══════════════════

    def get_for_host(self, goal_id: str) -> Optional[R.GoalRecord]:
        """Đọc mục tiêu theo id mà KHÔNG qua principal. Chỉ host dùng (outbox, tick), không đưa cho model."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
            return self._record(c, r) if r else None

    # ───────────── lịch đánh thức ─────────────
    # A2 (thiết kế mục 3, 5, 6): `wakeups` là LỊCH VẬT LÝ, một dòng `work` và một dòng `observe` mỗi mục tiêu, để bản
    # 0.87 vẫn đọc được. Nguồn thật là `wake_reasons`: mỗi lý do thức có danh tính, lớp, nghĩa vụ, revision nguồn và
    # giờ đủ điều kiện. Sự kiện (origin=event) chống giao lại bằng `source_ref` của nguồn; hẹn giờ (origin=timer) mỗi
    # lần một id, hẹn mới chỉ thay hẹn cũ cùng nghĩa vụ. Lịch vật lý tính lại từ các lý do còn chờ (_recompute_wake).

    @staticmethod
    def _wake(c, goal_id: str, brain_id: str, kind: str, due_at: float, reason: str, keep_earlier: bool = False):
        if keep_earlier:
            old = c.execute("SELECT due_at FROM wakeups WHERE goal_id=? AND kind=?", (goal_id, kind)).fetchone()
            if old is not None and float(old["due_at"]) <= float(due_at):
                return
        c.execute("INSERT INTO wakeups(goal_id,brain_id,kind,due_at,reason,updated_at) VALUES(?,?,?,?,?,?) "
                  "ON CONFLICT(goal_id,kind) DO UPDATE SET due_at=excluded.due_at, reason=excluded.reason, "
                  "updated_at=excluded.updated_at",
                  (goal_id, brain_id, kind, float(due_at), str(reason or "")[:200], time.time()))

    @classmethod
    def _reason_event(cls, c, goal_id: str, brain_id: str, code: str, ref: str, revision: int,
                      due_at: Optional[float] = None, wake_at: Optional[float] = None) -> bool:
        """Ghi một lý do sự kiện. Giao lại cùng `(code, ref)` thì bỏ qua, dù dòng đầu còn chờ hay đã phục vụ.
        Sự kiện mới đặt lịch vật lý về giờ của nó (sớm nhất), nên mục tiêu thức đúng một lần để xét, kể cả khi đang
        bị gác; lần thức đó tự tính lại lịch. `wake_at`: giờ thức khác giờ đủ điều kiện (giữ lịch tới bàn giao)."""
        now = time.time()
        due = now if due_at is None else float(due_at)
        cur = c.execute("INSERT OR IGNORE INTO wake_reasons(goal_id,brain_id,wake_kind,code,origin,slot,revision,"
                        "source_ref,due_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (goal_id, brain_id, "work", str(code), "event", "", int(revision), str(ref), due, now))
        if cur.rowcount == 1:
            cls._wake(c, goal_id, brain_id, "work", due if wake_at is None else float(wake_at),
                      _WAKE_TEXT.get(code, code), keep_earlier=True)
        return cur.rowcount == 1

    @classmethod
    def _reason_timer(cls, c, goal_id: str, brain_id: str, code: str, due_at: float, revision: int,
                      now: Optional[float] = None) -> int:
        """Ghi một hẹn giờ mới. Hẹn cũ CÙNG nghĩa vụ đang chờ thành `superseded`, trong cùng giao dịch. Lịch vật lý
        chỉ kéo sớm lại (người gọi tính lại lịch đầy đủ ở cuối lần thức)."""
        now = time.time() if now is None else float(now)
        slot = HB.slot_of(code)
        kind = "observe" if slot == "observe" else "work"
        c.execute("UPDATE wake_reasons SET state='superseded', settled_at=? WHERE goal_id=? AND origin='timer' "
                  "AND slot=? AND state='pending'", (now, goal_id, slot))
        cur = c.execute("INSERT INTO wake_reasons(goal_id,brain_id,wake_kind,code,origin,slot,revision,source_ref,"
                        "due_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (goal_id, brain_id, kind, str(code), "timer", slot, int(revision),
                         "tm_" + secrets.token_hex(6), float(due_at), now))
        cls._wake(c, goal_id, brain_id, kind, float(due_at), _WAKE_TEXT.get(code, code), keep_earlier=True)
        c.execute("DELETE FROM wake_reasons WHERE goal_id=? AND origin='timer' AND state!='pending' AND settled_at<?",
                  (goal_id, now - SERVED_TIMER_KEEP_S))
        return int(cur.lastrowid)

    @staticmethod
    def _parked(row) -> bool:
        """Mục tiêu đang bị GÁC: còn nghĩa vụ nhưng không phục vụ được ngay (thiết kế mục 3, "Lịch vật lý"). Đọc từ
        trạng thái đã lưu, nên khởi động lại vẫn đúng."""
        if row is None:
            return True
        if int(row["paused"] or 0) or row["run_state"] == "blocked":
            return True
        return row["run_state"] == "waiting" and row["block_reason"] in ("source_drift", "handoff", "fit_rejected",
                                                                         "publish_settling")

    @classmethod
    def _recompute_wake(cls, c, goal_id: str) -> None:
        """Tính lại lịch vật lý từ các lý do còn chờ. Không bị gác: mốc sớm nhất của mọi hẹn giờ và sự kiện. Bị gác:
        CHỈ hẹn gỡ gác (agent_recheck, guard_recheck, drift_recheck, handoff_wait); hẹn thử lại và sự kiện vẫn lưu
        nhưng không kéo lịch, kể cả đã quá giờ. Không còn mốc thì xoá dòng."""
        row = c.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
        if row is None or row["status"] != "active":
            # A4: lịch `settle` (hoàn tất lần đăng đã chốt) sống độc lập với trạng thái mục tiêu.
            c.execute("DELETE FROM wakeups WHERE goal_id=? AND kind!='settle'", (goal_id,))
            return
        pend = c.execute("SELECT code, origin, slot, due_at FROM wake_reasons WHERE goal_id=? AND state='pending' "
                         "ORDER BY due_at", (goal_id,)).fetchall()
        parked = cls._parked(row)
        work = [r for r in pend if r["slot"] != "observe" and (
            not parked or (r["origin"] == "timer" and r["code"] in HB.UNPARK_CODES))]
        obs = [r for r in pend if r["slot"] == "observe"]
        for kind, rows in (("work", work), ("observe", obs)):
            if rows:
                first = min(rows, key=lambda r: float(r["due_at"]))
                cls._wake(c, goal_id, row["brain_id"], kind, float(first["due_at"]),
                          _WAKE_TEXT.get(first["code"], first["code"]))
            else:
                c.execute("DELETE FROM wakeups WHERE goal_id=? AND kind=?", (goal_id, kind))

    def add_reason_event(self, p: Principal, goal_id: str, code: str, ref: str, due_at: Optional[float] = None,
                         revision: Optional[int] = None) -> bool:
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if row["status"] != "active":
                return False
            return self._reason_event(c, goal_id, p.brain_id, code, ref,
                                      int(row["revision"] if revision is None else revision), due_at)

    def supersede_reason_events(self, goal_id: str, code: str, refs) -> int:
        """T2 (thiết kế 4.3): reaction trên tin gắn goal bị đổi hay bỏ thì nguồn cũ trong lý do `feedback` còn CHỜ của
        goal đó chốt `superseded` (lý do đã phục vụ giữ nguyên làm bằng chứng). Trả số dòng đã chốt."""
        refs = [str(x) for x in (refs or []) if x]
        if not refs:
            return 0
        now = time.time()
        with self._Tx(self) as c:
            n = c.execute(f"UPDATE wake_reasons SET state='superseded', settled_at=?, settled_by='reaction_changed' "
                          f"WHERE goal_id=? AND code=? AND state='pending' AND origin='event' AND source_ref IN "
                          f"({','.join('?' * len(refs))})", [now, str(goal_id), str(code)] + refs).rowcount
            # Nguồn cũ đang thuộc một lượt goal CHƯA chốt (`served` bởi lượt đang chạy): đánh dấu để lượt đó bị huỷ thì
            # nguồn cũ KHÔNG trở về `pending` cạnh nguồn mới (review T2 vòng 2, cùng lỗi với P2-1 ở lớp 3). Giữ `served`
            # làm bằng chứng lượt đã đọc nó.
            c.execute(f"UPDATE wake_reasons SET settled_by='reaction_changed:' || settled_by WHERE goal_id=? AND code=? "
                      f"AND state='served' AND origin='event' AND settled_by NOT LIKE 'reaction_changed%' AND source_ref IN "
                      f"({','.join('?' * len(refs))})", [str(goal_id), str(code)] + refs)
            if n:
                self._recompute_wake(c, str(goal_id))
            return n

    def reason_event_state(self, goal_id: str, code: str, ref: str) -> Optional[str]:
        """Trạng thái lý do sự kiện `(goal, code, ref)` của A2 (pending, served, superseded...), None khi không có."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT state FROM wake_reasons WHERE goal_id=? AND code=? AND source_ref=? AND origin='event'",
                          (str(goal_id), str(code), str(ref))).fetchone()
            return r["state"] if r else None

    def goal_brain(self, goal_id: str) -> Optional[dict]:
        """{brain_id, status, revision} của một goal (host dùng để định tuyến reaction trên tin gắn goal)."""
        with closing(self._conn()) as c:
            r = c.execute("SELECT brain_id, status, revision FROM goals WHERE id=?", (str(goal_id),)).fetchone()
            return dict(r) if r else None

    def add_timer(self, p: Principal, goal_id: str, code: str, due_at: float, now: Optional[float] = None,
                  expect_revision: Optional[int] = None) -> int:
        """Hẹn giờ mới. `expect_revision`: chỉ hẹn khi mục tiêu còn active ở đúng revision đó (CAS, trả 0 nếu không)."""
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if expect_revision is not None and (int(row["revision"]) != int(expect_revision)
                                                or row["status"] != "active"):
                return 0
            return self._reason_timer(c, goal_id, p.brain_id, code, due_at, int(row["revision"]), now)

    def supersede_timers(self, p: Principal, goal_id: str, slots: tuple = ("retry", "check", "observe"),
                         now: Optional[float] = None, revision: Optional[int] = None) -> None:
        """Bỏ hẹn đang chờ của các nghĩa vụ `slots`. `revision`: chỉ bỏ hẹn của đúng revision đó, không đụng nghĩa vụ
        của revision mới hơn."""
        now = time.time() if now is None else float(now)
        marks = ",".join("?" for _ in slots)
        extra, args = ("", ()) if revision is None else (" AND revision=?", (int(revision),))
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                return
            c.execute(f"UPDATE wake_reasons SET state='superseded', settled_at=? WHERE goal_id=? AND origin='timer' "
                      f"AND state='pending' AND slot IN ({marks}){extra}", (now, goal_id, *slots, *args))

    # ───────────── trạng thái chính sách bền (A2, review mã P1-1) ─────────────
    # Chuỗi lỗi và tiến bộ quyết định có gọi model tiếp hay không, nên KHÔNG dựng từ sổ thức (sổ ghi theo kiểu cố gắng
    # và bị cắt còn 200 dòng). Mỗi (mục tiêu, revision) có một dòng `heartbeat_state`. `begin_action` của lượt việc mở
    # dòng (`open_action`) trong cùng giao dịch giữ lượt; `settle_attempt` kết sổ lượt đó. Tiến trình chết giữa receipt
    # và kết sổ thì lượt mở được GẤP theo hướng bảo thủ: action lỗi là một lượt lỗi, action xong mà chưa kết sổ là một
    # lượt không tiến bộ. Không đủ căn cứ thì không cấp thêm lượt.

    @staticmethod
    def _hb_row(c, goal_id: str, revision: int) -> dict:
        r = c.execute("SELECT * FROM heartbeat_state WHERE goal_id=? AND revision=?", (goal_id, int(revision))).fetchone()
        return dict(r) if r else {"goal_id": goal_id, "revision": int(revision), "best": -1, "stall": 0, "fails": 0,
                                  "last_error": "", "open_action": ""}

    @staticmethod
    def _hb_fold(c, st: dict) -> dict:
        """Gấp lượt đang mở mà đã kết thúc (không còn `running`) vào chuỗi, theo hướng bảo thủ."""
        aid = st.get("open_action") or ""
        if not aid:
            return st
        a = c.execute("SELECT status, receipt_json FROM actions WHERE id=?", (aid,)).fetchone()
        if a is None or a["status"] == "running":
            return st
        st = dict(st)
        code = str(json.loads(a["receipt_json"] or "{}").get("error_code") or "")
        if code == "not_run":
            # Huỷ trước lời gọi engine (abort_action): không tính lỗi, không tính tiến bộ.
            st["open_action"] = ""
            return st
        if a["status"] in ("failed", "cancelled", "uncertain"):
            st["fails"] = int(st["fails"]) + 1
            st["last_error"] = str(json.loads(a["receipt_json"] or "{}").get("error_code") or a["status"])
        else:
            st["stall"] = int(st["stall"]) + 1
            st["last_error"] = ""
        st["open_action"] = ""
        return st

    @staticmethod
    def _hb_save(c, st: dict, now: float) -> None:
        c.execute("INSERT INTO heartbeat_state(goal_id,revision,best,stall,fails,last_error,open_action,updated_at) "
                  "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(goal_id,revision) DO UPDATE SET best=excluded.best, "
                  "stall=excluded.stall, fails=excluded.fails, last_error=excluded.last_error, "
                  "open_action=excluded.open_action, updated_at=excluded.updated_at",
                  (st["goal_id"], int(st["revision"]), int(st["best"]), int(st["stall"]), int(st["fails"]),
                   str(st["last_error"] or "")[:80], str(st["open_action"] or ""), float(now)))

    def chain_state(self, p: Principal, goal_id: str, revision: int) -> dict:
        """Chuỗi của (mục tiêu, revision) để quyết định, đã gấp lượt mở đã kết thúc (chỉ đọc, không ghi)."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return self._hb_row(c, goal_id, revision)
            return self._hb_fold(c, self._hb_row(c, goal_id, revision))

    def settle_attempt(self, p: Principal, goal_id: str, revision: int, action_id: str, met_count: Optional[int],
                       error_code: str = "", now: Optional[float] = None) -> dict:
        """Kết sổ MỘT lượt việc vào chuỗi. `met_count` None là lượt lỗi (`error_code`), trừ `held`: đầu ra giữ lại vì bị
        chặn trước khi đăng, chưa biết kết quả, không tính lỗi, không tính tiến bộ. Lượt đã được gấp trước đó thì bỏ
        qua (không tính hai lần). Trả chuỗi sau khi kết sổ."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            st = self._hb_row(c, goal_id, revision)
            if st.get("open_action") != str(action_id):
                return self._hb_fold(c, st)
            st = dict(st, open_action="")
            if met_count is None and error_code != "held":
                st["fails"], st["last_error"] = int(st["fails"]) + 1, str(error_code or "failed")
            elif met_count is not None:
                st["last_error"] = ""
                if int(met_count) > int(st["best"]):
                    st["best"], st["stall"] = int(met_count), 0
                else:
                    st["stall"] = int(st["stall"]) + 1
            self._hb_save(c, st, now)
            return st

    def abort_action(self, p: Principal, action_id: str, now: Optional[float] = None, code: str = "not_run",
                     detail: str = "", recheck_at: Optional[float] = None) -> bool:
        """Huỷ một lượt việc đã ghi ý định mà CHƯA gọi model (lần thức bị huỷ ngay sau pha chuẩn bị, hay pha chuẩn bị lỗi).
        Một giao dịch: action thành `cancelled`/`not_run`, trả lượt đã giữ, lý do lượt đó đã phục vụ trở lại `pending`,
        bỏ hẹn phục hồi của nó, đóng lượt trong chuỗi bền mà không tính lỗi hay tiến bộ, đưa trạng thái `running` về
        `ready`. Chỉ áp dụng cho action còn `running`; trả False nếu không phải.

        `recheck_at` (A5, review mã vòng 1, R1): pha chuẩn bị LỖI thì cùng giao dịch hoàn còn gác mục tiêu và hẹn kiểm lại
        bằng code, để lỗi lặp lại không thành vòng thức liên tục. Lượt review: `blocked/review_engine` và hẹn
        `review_recheck` (như engine review không dựng được). Lượt việc: `blocked/prepare_error` và hẹn `prepare_recheck`.
        Chỉ gác khi mục tiêu còn active ở đúng revision của lượt."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            a = c.execute("SELECT a.* FROM actions a JOIN goals g ON g.id=a.goal_id WHERE a.id=? AND g.brain_id=?",
                          (action_id, p.brain_id)).fetchone()
            if a is None or a["status"] != "running" or a["kind"] not in ("work", "review"):
                return False
            ok = self._refund_not_run(c, a, now, code,
                                      detail or "lần thức bị huỷ trước khi gọi model; lượt được trả lại")
            if ok and recheck_at is not None:
                g = c.execute("SELECT * FROM goals WHERE id=?", (a["goal_id"],)).fetchone()
                if g is not None and g["status"] == "active" and int(g["revision"]) == int(a["revision"]):
                    review = a["kind"] == "review"
                    reason = "review_engine" if review else "prepare_error"
                    c.execute("UPDATE goals SET run_state='blocked', block_reason=?, updated_at=? WHERE id=?",
                              (reason, now, g["id"]))
                    c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                              "VALUES(?,?,?,?,?,?,?)", (g["id"], int(g["revision"]), "run.blocked", "host",
                                                        _j({"reason": reason, "code": code, "action_id": a["id"],
                                                            "detail": str(detail or "")[:200]}), p.by, now))
                    self._reason_timer(c, g["id"], g["brain_id"], "review_recheck" if review else "prepare_recheck",
                                       float(recheck_at), int(g["revision"]), now)
                    # Đã gác: lịch vật lý chỉ còn hẹn kiểm lại, không còn lý do vừa trả về (chúng đã quá giờ).
                    self._recompute_wake(c, g["id"])
            return ok

    def mark_engine(self, p: Principal, action_id: str, now: Optional[float] = None) -> bool:
        """Mốc "pha chuẩn bị xong, sắp gọi engine" của một lượt việc hay review (A5, review mã vòng 1, R1). Một giao dịch:
        ghi `engine_at` vào ý định của hành động còn `running` và đưa mục tiêu sang `running` (khi còn active ở đúng
        revision của lượt). Trả False khi hành động không còn `running` (đã hoàn hay đã đóng): người gọi KHÔNG gọi engine.

        Đối soát dựa vào mốc này: hành động mang giao thức mốc (`engine_mark`) mà chưa có `engine_at` thì host CHẮC CHẮN
        engine chưa chạy (lỗi hay tiến trình chết trong pha chuẩn bị, kể cả khi lần hoàn ngay lúc đó cũng lỗi), nên được
        hoàn; đã có `engine_at` thì engine có thể đã chạy và lượt vẫn tính."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            a = c.execute("SELECT a.* FROM actions a JOIN goals g ON g.id=a.goal_id WHERE a.id=? AND g.brain_id=?",
                          (action_id, p.brain_id)).fetchone()
            if a is None or a["status"] != "running":
                return False
            it = json.loads(a["intent_json"] or "{}")
            c.execute("UPDATE actions SET intent_json=?, updated_at=? WHERE id=? AND status='running'",
                      (_j({**it, "engine_at": now}), now, a["id"]))
            g = c.execute("SELECT * FROM goals WHERE id=?", (a["goal_id"],)).fetchone()
            if g is not None and g["status"] == "active" and int(g["revision"]) == int(a["revision"]):
                if (g["run_state"], g["block_reason"]) != ("running", ""):
                    c.execute("UPDATE goals SET run_state='running', block_reason='', updated_at=? WHERE id=?",
                              (now, g["id"]))
                    c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                              "VALUES(?,?,?,?,?,?,?)", (g["id"], int(g["revision"]), "run.running", "host",
                                                        _j({"reason": ""}), p.by, now))
            return True

    def _refund_not_run(self, c, a, now: float, code: str, detail: str) -> bool:
        """MỘT đường hoàn cho lượt mà host CHẮC CHẮN engine chưa chạy (A5 mục 6.2): huỷ trước lời gọi, hay engine không
        dựng được (lượt review). Một giao dịch, khoá bằng CAS trên hành động (`running` sang `cancelled`): hoàn lặp, hoàn
        sau khi mở lại kho, hay huỷ sau khi đã hoàn đều không trừ hai lần. Trả lượt (tổng và vai), hạ `charged` của hàng
        review, trả lý do đã phục vụ về `pending`, bỏ hẹn phục hồi của nó; không để hành động hay hàng review `running`."""
        aid, gid, rev = a["id"], a["goal_id"], int(a["revision"])
        cur = c.execute("UPDATE actions SET status='cancelled', receipt_json=?, lease_until=NULL, updated_at=? WHERE id=? "
                        "AND status='running'",
                        (_j({"action_id": aid, "status": "cancelled", "error_code": "not_run",
                             "not_run_reason": code, "error_detail": detail}), now, aid))
        if cur.rowcount != 1:
            return False
        it = json.loads(a["intent_json"] or "{}")
        if not it.get("refunded"):
            # Lượt việc của mục tiêu có đội đã được trả khi engine không dựng được (`release_call`): không trả lần hai.
            hid = str(it.get("hold_id") or "")
            back = c.execute("UPDATE call_holds SET status='held', action_id='', gen=gen+1, updated_at=? WHERE id=? AND "
                             "status='attached' AND action_id=?", (now, hid, aid)).rowcount if hid else 0
            if not back:
                # Lượt dùng lượt giữ (A3) thì lượt đó trở lại `held`, bộ đếm không đổi; lượt thường thì trả như A2.
                c.execute("UPDATE goals SET calls_used=MAX(0,calls_used-1), updated_at=? WHERE id=?", (now, gid))
                if it.get("role"):
                    c.execute("UPDATE team_calls SET used=MAX(0,used-1) WHERE goal_id=? AND role=?",
                              (gid, it["role"]))
        if a["kind"] == "review":
            c.execute("UPDATE reviews SET status='cancelled', charged=0, reason_code=?, finished_at=? WHERE action_id=? "
                      "AND status='running'", (str(code)[:40], now, aid))
            self._drop_idle_action_recovery(c, gid, now)
        c.execute("UPDATE wake_reasons SET state='pending', settled_at=NULL, settled_by='' WHERE goal_id=? AND "
                  "state='served' AND settled_by=?", (gid, aid))
        if a["kind"] == "work":
            # Hẹn `recovery` chỉ lượt việc dùng. Hẹn `action_recovery` của lượt review KHÔNG bỏ: nó không mang mã hành
            # động, có thể trùng nghĩa vụ của một lần đăng dở; nó chỉ đối soát bằng code nên thức thừa một lần là vô hại.
            c.execute("UPDATE wake_reasons SET state='superseded', settled_at=? WHERE goal_id=? AND origin='timer' AND "
                      "state='pending' AND code='recovery' AND revision=?", (now, gid, rev))
        st = self._hb_row(c, gid, rev)
        if st.get("open_action") == aid:
            self._hb_save(c, dict(st, open_action=""), now)
        c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=? AND "
                  "run_state='running'", (now, gid))
        self._recompute_wake(c, gid)
        return True

    def chain_adopt(self, p: Principal, goal_id: str, revision: int, met_count: int,
                    now: Optional[float] = None) -> dict:
        """Bản chat tiếp nhận là LƯỢT ĐẦU của chuỗi revision (A2 mục 3)."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            st = {"goal_id": goal_id, "revision": int(revision), "best": int(met_count), "stall": 0, "fails": 0,
                  "last_error": "", "open_action": ""}
            self._hb_save(c, st, now)
            return st

    def reasons(self, p: Principal, goal_id: str, state: Optional[str] = "pending") -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            q, args = "SELECT * FROM wake_reasons WHERE goal_id=?", [goal_id]
            if state:
                q += " AND state=?"
                args.append(state)
            return [dict(r) for r in c.execute(q + " ORDER BY id", args).fetchall()]

    def reason_snapshot(self, p: Principal, goal_id: str, now: float, wake_kind: str = "work") -> list:
        """Ảnh chụp: lý do `pending` đã đủ điều kiện (`due_at <= now`) của một loại lịch, với cả sự kiện lẫn hẹn giờ.
        Chỉ các id trong ảnh chụp được xét và được phục vụ; lý do đến sau vẫn chờ lần sau."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            return [dict(r) for r in c.execute(
                "SELECT * FROM wake_reasons WHERE goal_id=? AND wake_kind=? AND state='pending' AND due_at<=? "
                "ORDER BY id", (goal_id, wake_kind, float(now))).fetchall()]

    def serve_reasons(self, p: Principal, goal_id: str, ids, by: str, now: Optional[float] = None) -> list:
        ids = [int(i) for i in (ids or ())]
        if not ids:
            return []
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            done = self._serve(c, goal_id, ids, by, now)
            self._settle_learning_reasons(c, goal_id, done, by, now)
            return done

    @staticmethod
    def _serve(c, goal_id: str, ids, by: str, now: float) -> list:
        done = []
        for i in ids:
            cur = c.execute("UPDATE wake_reasons SET state='served', settled_at=?, settled_by=? WHERE id=? AND "
                            "goal_id=? AND state='pending'", (float(now), str(by)[:80], int(i), goal_id))
            if cur.rowcount == 1:
                done.append(int(i))
        return done

    def recompute_wake(self, p: Principal, goal_id: str) -> None:
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                return
            self._recompute_wake(c, goal_id)

    def log_wake(self, p: Principal, goal_id: str, entry: dict) -> int:
        """Ghi một dòng sổ thức (thiết kế mục 6) và cắt sổ còn WAKE_LOG_KEEP dòng gần nhất mỗi mục tiêu. Sổ để xem
        lại và tính chuỗi thử lại; không dùng để chống trùng."""
        e = dict(entry or {})
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                return 0
            cur = c.execute(
                "INSERT INTO wake_log(goal_id,brain_id,revision,wake_kind,seen_json,served_json,codes_json,"
                "policy_version,decision,why,action_id,model_calls,met_count,error_code,chain_start,signature,"
                "next_due_at,next_code,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (goal_id, p.brain_id, int(e.get("revision") or row["revision"]), str(e.get("wake_kind") or "work"),
                 _j(list(e.get("seen") or [])), _j(list(e.get("served") or [])), _j(list(e.get("codes") or [])),
                 str(e.get("policy_version") or HB.POLICY_VERSION), str(e.get("decision") or "sleep"),
                 str(e.get("why") or "")[:300], str(e.get("action_id") or ""), int(e.get("model_calls") or 0),
                 e.get("met_count"), str(e.get("error_code") or ""), 1 if e.get("chain_start") else 0,
                 str(e.get("signature") or ""), e.get("next_due_at"), str(e.get("next_code") or ""),
                 float(e.get("at") or time.time())))
            c.execute("DELETE FROM wake_log WHERE goal_id=? AND id NOT IN (SELECT id FROM wake_log WHERE goal_id=? "
                      "ORDER BY id DESC LIMIT ?)", (goal_id, goal_id, WAKE_LOG_KEEP))
            return int(cur.lastrowid)

    def wake_log(self, p: Principal, goal_id: str, limit: int = WAKE_LOG_KEEP, revision: Optional[int] = None) -> list:
        """Sổ thức, cũ trước mới sau."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            q, args = "SELECT * FROM wake_log WHERE goal_id=?", [goal_id]
            if revision is not None:
                q += " AND revision=?"
                args.append(int(revision))
            rows = c.execute(q + " ORDER BY id DESC LIMIT ?", (*args, int(limit))).fetchall()
            out = []
            for r in reversed(rows):
                d = dict(r)
                for k in ("seen_json", "served_json", "codes_json"):
                    d[k[:-5]] = json.loads(d.pop(k) or "[]")
                out.append(d)
            return out

    def observe_source(self, p: Principal, goal_id: str, path: str, sha256: str, verdict: str,
                       now: Optional[float] = None) -> bool:
        """Mốc QUAN SÁT file sản phẩm bị sửa ngoài Javis (thiết kế mục 5), tách khỏi mốc được phép thay file
        (`published`, không đụng tới ở đây). Trả True khi đây là hash chưa từng thấy."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                return False
            cur = c.execute("INSERT OR IGNORE INTO source_observations(goal_id,path,sha256,first_seen_at,verdict) "
                            "VALUES(?,?,?,?,?)", (goal_id, str(path), str(sha256), now, str(verdict or "")))
            return cur.rowcount == 1

    def source_observations(self, p: Principal, goal_id: str) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            return [dict(r) for r in c.execute("SELECT * FROM source_observations WHERE goal_id=? ORDER BY "
                                               "first_seen_at", (goal_id,)).fetchall()]

    # Đường cũ: ghi thẳng lịch vật lý. Mã A2 hẹn lịch qua lý do; test và công cụ vận hành còn dùng hàm này.
    def set_wake(self, p: Principal, goal_id: str, kind: str, due_at: float, reason: str = "") -> None:
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            self._wake(c, goal_id, p.brain_id, kind, due_at, reason)

    def clear_wake(self, p: Principal, goal_id: str, kind: Optional[str] = None) -> None:
        """Xoá lịch vật lý, và cho mọi hẹn giờ đang chờ của loại đó thành `superseded` để lần tính lại không dựng
        lại lịch. Sự kiện đang chờ GIỮ NGUYÊN: đó là nghĩa vụ, không phải lịch."""
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                return
            now = time.time()
            if kind:
                c.execute("DELETE FROM wakeups WHERE goal_id=? AND kind=?", (goal_id, kind))
                c.execute("UPDATE wake_reasons SET state='superseded', settled_at=? WHERE goal_id=? AND "
                          "origin='timer' AND state='pending' AND wake_kind=?", (now, goal_id, kind))
            else:
                c.execute("DELETE FROM wakeups WHERE goal_id=?", (goal_id,))
                c.execute("UPDATE wake_reasons SET state='superseded', settled_at=? WHERE goal_id=? AND "
                          "origin='timer' AND state='pending'", (now, goal_id))

    def wakes(self, p: Principal, goal_id: str) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            return [{"kind": r["kind"], "due_at": r["due_at"], "reason": r["reason"]}
                    for r in c.execute("SELECT * FROM wakeups WHERE goal_id=? ORDER BY due_at", (goal_id,)).fetchall()]

    def due_wakeups(self, now: float, limit: int = 20) -> list:
        """Lịch tới hạn của mục tiêu còn active, xếp theo `due_at` (cũ nhất trước, không bỏ đói). Chỉ host (tick) gọi.
        Lịch `work` của mục tiêu tạm dừng bỏ qua; lịch `observe` thì không: tạm dừng vẫn quan sát guard (A2 mục 7)."""
        with closing(self._conn()) as c:
            # A4: lịch `settle` (chỉ hoàn tất lần đăng ĐÃ qua mốc commit) tới hạn cả khi mục tiêu tạm dừng, đã thu hồi,
            # đã huỷ hay kết thúc: tác động đã được phép phải có đường hoàn tất hay xác minh xung đột (mục 4.5, 4.7).
            rows = c.execute("SELECT w.goal_id, w.brain_id, w.kind, w.due_at FROM wakeups w JOIN goals g "
                             "ON g.id=w.goal_id WHERE w.due_at<=? AND (w.kind='settle' OR (g.status='active' AND "
                             "(g.paused=0 OR w.kind='observe'))) ORDER BY w.due_at LIMIT ?",
                             (float(now), int(limit))).fetchall()
            return [dict(r) for r in rows]

    def claim_wake(self, p: Principal, goal_id: str, kind: str, due_at: float, until: float) -> bool:
        """NHẬN một lịch tới hạn bằng CAS trên due_at và DỜI nó tới `until` thay vì xoá: tiến trình chết sau khi nhận
        thì lịch tự tới hạn lại. Hai nhịp cùng thấy một lịch thì chỉ một bên nhận được."""
        with self._Tx(self) as c:
            cur = c.execute("UPDATE wakeups SET due_at=?, reason=?, updated_at=? WHERE goal_id=? AND kind=? AND "
                            "brain_id=? AND due_at=?", (float(until), "đang xử lý (tự tới hạn lại nếu bị ngắt)",
                                                        time.time(), goal_id, kind, p.brain_id, float(due_at)))
            return cur.rowcount == 1

    # ───────────── nâng lên A2 và đối soát ─────────────

    def _a2_migrate(self) -> None:
        """Lần đầu A2 mở một kho có từ trước: dựng lại lý do từ chính `goal_events` cho mục tiêu active (mục 3).
        Revision chưa có lượt việc: một `created`. Phản hồi ghi sau lượt việc gần nhất của revision: một `feedback`
        mỗi phản hồi, cùng khoá với lúc ghi thường. Lịch cũ không có lý do thì lần thức đó coi như `review`."""
        with self._Tx(self) as c:
            for g in c.execute("SELECT * FROM goals WHERE status='active'").fetchall():
                rev = int(g["revision"])
                last = c.execute("SELECT MAX(created_at) AS t FROM actions WHERE goal_id=? AND revision=? AND "
                                 "kind='work'", (g["id"], rev)).fetchone()["t"]
                if last is None:
                    self._reason_event(c, g["id"], g["brain_id"], "created", f"migrate:rev:{rev}", rev,
                                       due_at=float(g["created_at"]))
                for e in c.execute("SELECT id, created_at FROM goal_events WHERE goal_id=? AND revision=? AND "
                                   "kind LIKE 'feedback.%' AND kind!='feedback.goal_fit_rejected' ORDER BY id",
                                   (g["id"], rev)).fetchall():
                    if last is None or float(e["created_at"]) > float(last):
                        self._reason_event(c, g["id"], g["brain_id"], "feedback", f"fb:{e['id']}", rev,
                                           due_at=float(e["created_at"]))

    def _a2_reconcile(self) -> None:
        """Đối soát sau khi quay về bản cũ rồi nâng lại (mục 3): bản 0.87 có thể đã làm việc mà không ghi id lý do.
        Sự kiện `pending` cùng revision có `created_at` TRƯỚC lúc một lượt việc như vậy BẮT ĐẦU thì chốt `served` theo
        lượt đó: chỉ những sự kiện đó lượt cũ mới có thể đã thấy trong đầu vào."""
        with self._Tx(self) as c:
            rows = c.execute(
                "SELECT r.id AS rid, a.id AS aid FROM wake_reasons r JOIN actions a ON a.goal_id=r.goal_id "
                "AND a.revision=r.revision AND a.kind='work' AND a.created_at>r.created_at "
                "WHERE r.origin='event' AND r.state='pending' AND a.intent_json NOT LIKE '%\"wake_reasons\"%' "
                "ORDER BY a.created_at").fetchall()
            for r in rows:
                c.execute("UPDATE wake_reasons SET state='served', settled_at=?, settled_by=? WHERE id=? AND "
                          "state='pending'", (time.time(), f"reconciled:{r['aid']}", r["rid"]))

    def _settle_closed_goals(self) -> None:
        """Goals closed by an older version left requests and notices waiting for the owner for ever (issue #2676):
        settle them when the store opens. Reads first, so an open with nothing left over takes no write lock."""
        marks = ",".join("?" for _ in OWNER_ASK_KINDS)
        with closing(self._conn()) as c:
            left = [r["id"] for r in c.execute(
                "SELECT id FROM goals WHERE status<>'active' AND (block_reason<>'' OR run_state IN ('blocked','waiting') "
                "OR id IN (SELECT goal_id FROM scope_requests WHERE status='pending') OR id IN "
                f"(SELECT goal_id FROM outbox WHERE delivered_at IS NULL AND kind IN ({marks})))",
                OWNER_ASK_KINDS).fetchall()]
        if not left:
            return
        now = time.time()
        with self._Tx(self) as c:
            for gid in left:
                c.execute("UPDATE goals SET run_state='dormant', block_reason='' WHERE id=? AND status<>'active'", (gid,))
                self._close_owner_asks(c, gid, now)

    # ───────────── trạng thái chạy và khoá lượt ─────────────

    def run_state(self, p: Principal, goal_id: str) -> dict:
        with closing(self._conn()) as c:
            r = self._goal_row(c, p, goal_id)
            if r is None:
                return {}
            return {"run_state": r["run_state"], "block_reason": r["block_reason"]}

    def set_run_state(self, p: Principal, goal_id: str, run_state: str, reason: str = "",
                      notify: Optional[str] = None, payload: Optional[dict] = None, idem: Optional[str] = None,
                      expect_revision: Optional[int] = None, lesson: Optional[dict] = None) -> bool:
        """Đổi trạng thái chạy; `notify` là loại tin outbox ghi CÙNG giao dịch (idem chống báo lặp).
        `expect_revision` (A2): chỉ đổi khi mục tiêu còn active ở đúng revision đó (CAS); không thì không ghi gì và trả
        False, để kết quả của một lượt thuộc revision cũ không ghi đè trạng thái của revision mới."""
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if expect_revision is not None and (int(row["revision"]) != int(expect_revision)
                                                or row["status"] != "active"):
                return False
            if row["status"] != "active":
                # A turn that ends after the owner cancelled: the goal is over, it can neither wait nor ask again.
                return False
            changed = (row["run_state"], row["block_reason"]) != (run_state, reason)
            c.execute("UPDATE goals SET run_state=?, block_reason=?, updated_at=? WHERE id=?",
                      (run_state, str(reason or "")[:80], now, goal_id))
            if changed:
                c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                          "VALUES(?,?,?,?,?,?,?)", (goal_id, row["revision"], f"run.{run_state}", "host",
                                                    _j({"reason": reason, **(payload or {})}), p.by, now))
            if notify:
                c.execute("INSERT OR IGNORE INTO outbox(goal_id,kind,payload_json,created_at,idem) VALUES(?,?,?,?,?)",
                          (goal_id, notify, _j({"revision": row["revision"], "reason": reason, **(payload or {})}),
                           now, idem))
            if lesson:
                # A3 làn M: đề xuất ghi CÙNG giao dịch với trạng thái bế tắc (thiết kế mục 6.1).
                self._propose_method(c, row, lesson, now)
            return True

    def claim_lease(self, p: Principal, goal_id: str, owner: str, until: float, now: float) -> bool:
        """Chỉ một lượt advance trên một mục tiêu cùng lúc. Khoá có hạn: tiến trình chết thì khoá tự hết."""
        with self._Tx(self) as c:
            cur = c.execute("UPDATE goals SET lease_owner=?, lease_until=? WHERE id=? AND brain_id=? AND "
                            "(lease_until IS NULL OR lease_until<?)",
                            (owner, float(until), goal_id, p.brain_id, float(now)))
            return cur.rowcount == 1

    def release_lease(self, p: Principal, goal_id: str, owner: str) -> None:
        with self._Tx(self) as c:
            c.execute("UPDATE goals SET lease_owner=NULL, lease_until=NULL WHERE id=? AND brain_id=? AND lease_owner=?",
                      (goal_id, p.brain_id, owner))

    # ───────────── sổ hành động ─────────────

    def begin_action(self, p: Principal, goal_id: str, revision: int, kind: str, lease_until: float,
                     now: Optional[float] = None, intent: Optional[dict] = None, wake: bool = True) -> Optional[dict]:
        """Ghi Ý ĐỊNH hành động TRƯỚC khi tác động. Hành động `work` giữ một lượt gọi model trong cùng giao dịch;
        hết hạn mức thì trả None và không ghi gì. Kèm lịch phục hồi lúc hết khoá: tiến trình chết giữa chừng thì
        tick sau đối soát được, không bỏ quên mục tiêu."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            it = intent or {}
            if "agent_key" not in it and self._goal_agent(c, goal_id):
                # Mục tiêu đã thuộc một trợ lý thì MỌI hành động phải mang mã và version (review A1 tích hợp, P1-3):
                # thiếu thông tin không được ngầm bỏ kiểm.
                raise AgentStateError("agent_intent_missing")
            if "agent_key" in it:
                # A1: kiểm lại cổng agent NGAY trong giao dịch giữ lượt hay ghi ý định tác động: mục tiêu vẫn thuộc mã đó,
                # mã còn active, bật, đúng version. Không đạt thì không giữ lượt, không ghi gì.
                if self._goal_agent(c, goal_id) != it.get("agent_key"):
                    raise AgentStateError("goal_agent_changed")
                why = self._agent_block(c, p.brain_id, it.get("agent_key"), it.get("agent_config_version"))
                if why:
                    raise AgentStateError(why)
            # A5 (mục 6.2): mục tiêu có đội tính lượt theo vai TRONG CÙNG giao dịch với `calls_used` và trần chung. Vai do
            # kho suy từ loại hành động, không lấy từ người gọi; ghi vào ý định để mọi đường hoàn dùng đúng vai đó.
            team = self._team_row(c, goal_id)
            role = ("maker" if kind == "work" else "reviewer") if team is not None and kind in ("work", "review") \
                else ""
            if role and it.get("require_hold"):
                # Làn M tắt khi có đội (mục 6.3): không có lượt giữ nào để dùng. `use_hold` (tin mới tiếp quản NẾU có)
                # thì bỏ qua: lượt mới giữ chỗ như thường, trong sổ vai.
                raise ConflictError("team_goal_no_hold")
            if kind == "review":
                if team is None:
                    raise ConflictError("review_without_team")
                if row["status"] != "active" or int(revision) != int(row["revision"]):
                    raise ConflictError("revision_changed")
                if it.get("reviewer_agent_key") != team["reviewer_agent_key"]:
                    raise AgentStateError("reviewer_changed")
                why = self._agent_block(c, p.brain_id, team["reviewer_agent_key"], it.get("reviewer_config_version"))
                if why:
                    raise AgentStateError("reviewer_" + why)
            hold = None
            if kind == "work" and not role and (it.get("use_hold") or it.get("require_hold")):
                # A3 (mục 6.8): lượt làm sản phẩm, hay tin mới cùng revision TIẾP QUẢN, dùng lượt đã giữ còn hợp lệ.
                # Mức tăng ròng 0: không giữ lượt mới nên không kiểm trần lại; lượt giữ đã tính trong calls_used.
                hold = self._valid_hold(c, goal_id, int(revision))
                if hold is None and it.get("require_hold"):
                    raise ConflictError("lượt đã giữ cho lượt làm sản phẩm không còn dùng được")
            if kind in ("work", "review") and hold is None:
                if not _under_ceiling(c, 1):
                    return None
                if role:
                    # Kiểm phần vai TRƯỚC khi trừ gì: hỏng thì không giữ lượt nào (giao dịch không ghi gì).
                    tc = c.execute("SELECT cap, used FROM team_calls WHERE goal_id=? AND role=?",
                                   (goal_id, role)).fetchone()
                    if tc is None or int(tc["used"]) >= int(tc["cap"]):
                        return None
                cur = c.execute("UPDATE goals SET calls_used=calls_used+1, updated_at=? WHERE id=? "
                                "AND calls_used<budget_calls", (now, goal_id))
                if cur.rowcount != 1:
                    return None
                if role:
                    c.execute("UPDATE team_calls SET used=used+1 WHERE goal_id=? AND role=? AND used<cap",
                              (goal_id, role))
            seq = int(c.execute("SELECT COALESCE(MAX(seq),0) FROM actions WHERE goal_id=? AND revision=? AND kind=?",
                                (goal_id, int(revision), kind)).fetchone()[0]) + 1
            aid = f"act_{secrets.token_hex(8)}"
            stored = dict(intent or {})
            stored.pop("use_hold", None)
            stored.pop("require_hold", None)
            stored.pop("refunded", None)
            stored.pop("engine_at", None)
            if kind in ("work", "review"):
                # A5 (review mã vòng 1, R1): lượt theo giao thức mốc engine. Chưa có `engine_at` (mark_engine) nghĩa là
                # engine CHẮC CHẮN chưa chạy; hành động cũ không có cờ này giữ luật đối soát cũ (coi như có thể đã chạy).
                stored["engine_mark"] = 1
            if role:
                stored["role"] = role
            rid = ""
            if kind == "review":
                rid = _nid("rev")
                stored["review_id"] = rid
            if hold is not None:
                stored["hold_id"] = hold["id"]
                cur = c.execute("UPDATE call_holds SET status='attached', action_id=?, updated_at=? WHERE id=? AND "
                                "status='held'", (aid, now, hold["id"]))
                if cur.rowcount != 1:
                    raise ConflictError("lượt đã giữ vừa bị dùng hay trả")
            c.execute("INSERT INTO actions(id,goal_id,revision,kind,seq,status,lease_until,intent_json,receipt_json,"
                      "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (aid, goal_id, int(revision), kind, seq, "running", float(lease_until), _j(stored), "{}",
                       now, now))
            if kind == "review":
                # Một hàng mỗi lần mở review: `seq` tăng dần chỉ để lưu vết; `charged=1` tới khi host xác nhận engine
                # chưa chạy (mục 5.6). Trần thử và backoff đếm `charged`, không đếm `seq`.
                bref = str(it.get("bundle_ref") or "")
                if not bref:
                    raise ConflictError("review_bundle_missing")
                rseq = int(c.execute("SELECT COALESCE(MAX(seq),0) FROM reviews WHERE bundle_ref=?",
                                     (bref,)).fetchone()[0]) + 1
                c.execute("INSERT INTO reviews(id,goal_id,revision,bundle_ref,accepted_ref,artifact_sha,"
                          "snapshot_evidence_id,criteria_hash,reviewer_agent_key,reviewer_config_version,action_id,seq,"
                          "charged,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (rid, goal_id, int(revision), bref, str(it.get("accepted_ref") or ""),
                           str(it.get("artifact_sha") or ""), str(it.get("snapshot_evidence_id") or ""),
                           str(it.get("criteria_hash") or ""), team["reviewer_agent_key"],
                           int(it.get("reviewer_config_version") or 0), aid, rseq, 1, "running", now))
            if kind == "work":
                # A4 (mục 5.5): lượt việc của mục tiêu cần phạm vi chỉ giữ lượt khi quyền revision còn hiệu lực, và ghim
                # quyền đó vào liên kết `action` (hay `followup` khi dùng lượt giữ A3) CÙNG giao dịch. Không có quyền:
                # GrantError, cả giao dịch huỷ, không giữ lượt nào.
                st = self._scope_state(c, row)
                if st["state"] != "none":
                    if st["state"] != "granted" or int(revision) != int(row["revision"]):
                        raise GrantError({"pending": "scope_pending", "revoked": "grant_revoked",
                                          "denied": "scope_denied", "invalid": "path_rejected"}
                                         .get(st["state"], "grant_missing"))
                    _b, why = self._open_binding(c, row, int(revision), "followup" if hold is not None else "action",
                                                 aid, it.get("agent_key") or "", int(it.get("agent_config_version") or 0),
                                                 now)
                    if _b is None:
                        raise GrantError(why)
            served = []
            if kind in ("work", "review") and it.get("wake_reasons"):
                # A2: lý do trong ảnh chụp được PHỤC VỤ cùng giao dịch ghi ý định hành động (thiết kế mục 3, bước 3).
                # Phục vụ TRƯỚC khi hẹn phục hồi: hẹn mới cùng nghĩa vụ thay hẹn đang chờ, không được thay luôn hẹn
                # thử lại vừa mở lượt này (nó phải mang dấu `settled_by` của lượt để huỷ lượt trả lại được).
                served = self._serve(c, goal_id, it["wake_reasons"], aid, now)
            if hold is not None:
                # Lý do làm sản phẩm của lượt giữ này (ngoài ảnh chụp) được phục vụ BỞI lượt đã nhận nó, nên huỷ lượt
                # trước engine trả cả lý do đó về chờ (abort_action theo `settled_by`).
                extra = [int(r["id"]) for r in c.execute(
                    "SELECT id FROM wake_reasons WHERE goal_id=? AND code='method_followup' AND state='pending' AND "
                    "source_ref LIKE ?", (goal_id, f"hold:{hold['id']}:%")).fetchall()]
                served = list(served) + self._serve(c, goal_id, extra, aid, now)
            if served:
                self._settle_learning_reasons(c, goal_id, served, aid, now,
                                              attached_hold=hold["id"] if hold is not None else "")
            if wake:
                # Lượt việc: `recovery` (thử lại tự động, theo trần). Hành động khác (đăng sản phẩm): `action_recovery`,
                # chỉ để đối soát bằng code, KHÔNG bao giờ mở lượt model và không chiếm nghĩa vụ thử lại.
                self._reason_timer(c, goal_id, p.brain_id, "recovery" if kind == "work" else "action_recovery",
                                   float(lease_until) + 1, int(revision), now)
            if kind == "work":
                # A2 (review mã P1-1): mở lượt trong chuỗi bền CÙNG giao dịch giữ lượt. Lượt mở trước chưa kết sổ thì
                # gấp bảo thủ trước; lượt mở bởi bước đầu hay tin mới bắt đầu chuỗi mới.
                st = self._hb_fold(c, self._hb_row(c, goal_id, int(revision)))
                if it.get("chain_start"):
                    st = dict(st, best=-1, stall=0, fails=0, last_error="")
                self._hb_save(c, dict(st, open_action=aid), now)
            return {"id": aid, "goal_id": goal_id, "revision": int(revision), "kind": kind, "seq": seq,
                    "served": served, "hold_id": hold["id"] if hold is not None else "", "role": role,
                    "review_id": rid}

    # ───────────── phép thử cải thiện (M5) ─────────────

    def begin_experiment(self, p: Principal, goal_id: str, revision: int, baseline_ref: str, candidate_ref: str,
                         calls: int, explore_cap: int, payload: dict, now: Optional[float] = None,
                         agent: Optional[dict] = None, lesson_id: Optional[str] = None,
                         wake_reasons: Optional[list] = None) -> Optional[str]:
        """Ghi phép thử và giữ chỗ TOÀN BỘ lượt gọi nó cần trong CÙNG giao dịch: trong hạn mức chung của mục tiêu và
        trong phần dành cho khám phá. Không đủ thì trả None, không ghi gì (không tạo phép thử).

        A1: `agent` = {agent_key, agent_config_version} GHIM quyền của cả phép thử (bảng experiment_agents). Kiểm trong
        giao dịch giữ hạn mức: mục tiêu thuộc đúng mã, mã còn active, bật, đúng version; không thì AgentStateError.
        Mục tiêu đã thuộc một trợ lý mà không truyền `agent` thì cũng từ chối."""
        now = time.time() if now is None else float(now)
        calls = int(calls)
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            gkey = self._goal_agent(c, goal_id)
            if gkey or agent:
                ag = agent or {}
                if ag.get("agent_key") != gkey:
                    raise AgentStateError("agent_intent_missing" if not ag else "goal_agent_changed")
                why = self._agent_block(c, p.brain_id, gkey, ag.get("agent_config_version"))
                if why:
                    raise AgentStateError(why)
            if row["status"] != "active" or int(row["revision"]) != int(revision):
                return None
            if self._team_row(c, goal_id) is not None:
                # A5 (mục 6.3, D12): làn M tạm tắt trên mục tiêu có đội, kiểm ở KHO chứ không chỉ ở bước quyết định: phép
                # thử giữ lượt ngoài sổ vai. Bài học đang chờ thử ghi rõ lý do.
                if lesson_id:
                    self._lesson_move(c, lesson_id, ("trial_pending",), "skipped", "team_goal", "host", now)
                return None
            # A3 (mục 6.3, 6.4): phép thử của một bài học giữ thêm MỘT lượt làm sản phẩm và đòi ngân sách trọn vòng
            # (phép thử, lượt sản phẩm, lượt dự phòng), kiểm trong cùng giao dịch giữ chỗ.
            hold = L.FOLLOWUP_CALLS if lesson_id else 0
            reserve = int(HB.POLICY["AUTO_RESERVE_CALLS"]) if lesson_id else 0
            if lesson_id:
                ls = c.execute("SELECT * FROM lessons WHERE id=? AND brain_id=?", (lesson_id, p.brain_id)).fetchone()
                if ls is None or ls["status"] != "trial_pending" or ls["goal_id"] != goal_id or \
                        int(ls["revision"]) != int(revision):
                    return None
            if not _under_ceiling(c, calls + hold):
                return None
            cur = c.execute("UPDATE goals SET calls_used=calls_used+?, explore_used=explore_used+?, updated_at=? "
                            "WHERE id=? AND calls_used+?<=budget_calls AND explore_used+?<=?",
                            (calls + hold, calls, now, goal_id, calls + hold + reserve, calls, int(explore_cap)))
            if cur.rowcount != 1:
                return None
            eid = _nid("exp")
            if lesson_id:
                if not self._lesson_move(c, lesson_id, ("trial_pending",), "trialing", "trial_started", "host", now,
                                         experiment_id=eid):
                    raise ConflictError("bài học không còn chờ thử")
                c.execute("INSERT INTO call_holds(id,goal_id,revision,experiment_id,lesson_id,purpose,status,created_at,"
                          "updated_at) VALUES(?,?,?,?,?,?,?,?,?)", (_nid("hold"), goal_id, int(revision), eid, lesson_id,
                                                                  "method_followup", "held", now, now))
                if wake_reasons:
                    self._serve(c, goal_id, wake_reasons, f"trial:{eid}", now)
            c.execute("INSERT INTO experiments(id,goal_id,revision,baseline_ref,candidate_ref,status,calls_reserved,"
                      "payload_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (eid, goal_id, int(revision), baseline_ref, candidate_ref, "running", calls, _j(payload or {}),
                       now, now))
            if gkey:
                c.execute("INSERT INTO experiment_agents(experiment_id,goal_id,agent_key,agent_config_version,created_at) "
                          "VALUES(?,?,?,?,?)", (eid, goal_id, gkey, int(agent["agent_config_version"]), now))
            # A4 (mục 5.5): phép thử của mục tiêu cần phạm vi ghim quyền revision vào liên kết `experiment`; mỗi lượt thử
            # kiểm lại liên kết đó ở cổng lượt (`_trial_gate`). Không có quyền: không giữ chỗ, không tạo phép thử.
            st = self._scope_state(c, row)
            if st["state"] != "none":
                if st["state"] != "granted":
                    raise GrantError({"pending": "scope_pending", "revoked": "grant_revoked",
                                      "denied": "scope_denied", "invalid": "path_rejected"}
                                     .get(st["state"], "grant_missing"))
                _b, why = self._open_binding(c, row, int(revision), "experiment", eid, gkey,
                                             int((agent or {}).get("agent_config_version") or 0), now)
                if _b is None:
                    raise GrantError(why)
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, int(revision), "experiment_started", "host",
                                                _j({"experiment_id": eid, "baseline_ref": baseline_ref,
                                                    "candidate_ref": candidate_ref, "calls": calls}), p.by, now))
            return eid

    def release_trial_call(self, p: Principal, goal_id: str, n: int = 1) -> None:
        """Trả lại lượt phép thử đã giữ mà model KHÔNG được gọi (engine bị chặn, lượt chưa bắt đầu)."""
        n = max(0, int(n))
        if not n:
            return
        with self._Tx(self) as c:
            c.execute("UPDATE goals SET calls_used=MAX(0,calls_used-?), explore_used=MAX(0,explore_used-?) "
                      "WHERE id=? AND brain_id=?", (n, n, goal_id, p.brain_id))

    def finish_experiment(self, p: Principal, experiment_id: str, verdict: str, reason: str, payload: dict,
                          refund: int = 0, apply: bool = False) -> dict:
        """Chốt kết quả, kể cả khi ứng viên thua. Chỉ chốt phép thử còn đang chạy (chốt một lần). `refund`: lượt đã
        giữ cho các lượt chưa bắt đầu, trả lại hạn mức trong cùng giao dịch.

        `apply` (chỉ với verdict eligible): đổi cách làm TRONG CÙNG giao dịch, sau khi kiểm lại mọi điều kiện chạy
        kiểm được bằng SQLite (_method_change_blocked). Bị chặn thì phép thử chốt `inconclusive` (lý do stopped hoặc
        goal_reframed) chứ không để lại một phép thử eligible chưa áp dụng (review M5, P1-2). Trả {finished, verdict,
        reason, applied, detail}."""
        now = time.time()
        with self._Tx(self) as c:
            r = c.execute("SELECT e.* FROM experiments e JOIN goals g ON g.id=e.goal_id WHERE e.id=? AND g.brain_id=?",
                          (experiment_id, p.brain_id)).fetchone()
            if r is None:
                raise ScopeError("phép thử không tồn tại trong brain này")
            if r["status"] != "running":
                return {"finished": False, "verdict": r["verdict"], "reason": r["reason"], "applied": False}
            applied, detail = False, ""
            # A3 (mục 6.4): bài học gắn phép thử này (nếu có). Trạng thái của nó được kiểm NGAY TRONG giao dịch chốt,
            # trước khi đổi cách làm: owner Bỏ qua commit trước thì áp dụng thua.
            ls = c.execute("SELECT * FROM lessons WHERE experiment_id=? AND lane='method'", (experiment_id,)).fetchone()
            if apply and verdict == "eligible":
                row = c.execute("SELECT * FROM goals WHERE id=?", (r["goal_id"],)).fetchone()
                why = self._method_change_blocked(c, row, int(r["revision"]), r["baseline_ref"], experiment_id)
                if why:
                    detail = why[1]
                    verdict, reason = "inconclusive", why[0]
                elif ls is not None and not self._lesson_move(c, ls["id"], ("trialing",), "active", "trial_eligible",
                                                              "host", now):
                    now_status = c.execute("SELECT status FROM lessons WHERE id=?", (ls["id"],)).fetchone()[0]
                    detail = f"bài học đã {now_status}"
                    verdict, reason = "inconclusive", "lesson_dismissed"
                else:
                    self._set_method(c, p, row, r["baseline_ref"], r["candidate_ref"], int(r["revision"]),
                                     experiment_id, now)
                    applied = True
            if ls is not None and not applied:
                self._lesson_move(c, ls["id"], ("trialing",), "rejected" if verdict == "rejected" else "unknown",
                                  reason, "host", now)
            old = json.loads(r["payload_json"] or "{}")
            extra = {"stop_detail": detail} if detail else {}
            c.execute("UPDATE experiments SET status='finished', verdict=?, reason=?, payload_json=?, applied=?, "
                      "updated_at=? WHERE id=?",
                      (verdict, reason, _j({**old, **(payload or {}), **extra}), int(applied), now, experiment_id))
            n = max(0, int(refund))
            if n:
                c.execute("UPDATE goals SET calls_used=MAX(0,calls_used-?), explore_used=MAX(0,explore_used-?) "
                          "WHERE id=?", (n, n, r["goal_id"]))
            for h in c.execute("SELECT * FROM call_holds WHERE experiment_id=? AND status='held'",
                               (experiment_id,)).fetchall():
                if applied:
                    # Lượt làm sản phẩm bằng cách mới: một lý do sự kiện, chạy đúng một lần (mục 6.5).
                    self._rearm_hold(c, h, now)
                else:
                    self._release_hold(c, h, f"trial_{reason}"[:40], now)
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (r["goal_id"], r["revision"], "experiment_finished", "host",
                                                _j({"experiment_id": experiment_id, "verdict": verdict,
                                                    "reason": reason, "applied": applied}), p.by, now))
            return {"finished": True, "verdict": verdict, "reason": reason, "applied": applied, "detail": detail}

    # Chốt THẬT mà một thay đổi cách làm không được vượt: guard đã nhảy, chỉ người dùng mở lại (resume khi guard đã
    # clear, hay bỏ guard). Các cờ còn lại do _gate ghi (feature_off, fit_rejected, guard_unknown) chỉ là KẾT QUẢ QUAN
    # SÁT lần trước, có thể đã hết hiệu lực khi công tắc bật lại hay người dùng đổi sang "Đúng ý" (review M5 vòng 2,
    # P2): điều kiện thật của chúng được kiểm lại tại chỗ, công tắc và guard bằng cổng ngay trước giao dịch, cách hiểu
    # bằng phản hồi mới nhất ngay trong giao dịch.
    _METHOD_LATCHES = ("guard",)
    TRANSIENT_BLOCKS = ("feature_off", "fit_rejected", "guard_unknown", "agent_off", "agent_changed")

    def clear_transient_block(self, p: Principal, goal_id: str, reasons: tuple = TRANSIENT_BLOCKS) -> bool:
        """Đồng bộ trạng thái sau khi cổng vừa kiểm điều kiện hiện tại và cho qua: gỡ cờ quan sát cũ (CAS theo đúng
        cờ đang ghi), không đụng chốt guard, pause, chờ người dùng duyệt hay hết hạn mức."""
        reasons = tuple(r for r in reasons if r in self.TRANSIENT_BLOCKS)
        if not reasons:
            return False
        marks = ",".join("?" for _ in reasons)
        with self._Tx(self) as c:
            cur = c.execute(f"UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=? AND "
                            f"brain_id=? AND block_reason IN ({marks})", (time.time(), goal_id, p.brain_id, *reasons))
            return cur.rowcount == 1

    def experiment_agent(self, p: Principal, experiment_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT x.* FROM experiment_agents x JOIN goals g ON g.id=x.goal_id WHERE x.experiment_id=? "
                          "AND g.brain_id=?", (experiment_id, p.brain_id)).fetchone()
            return {"agent_key": r["agent_key"], "agent_config_version": int(r["agent_config_version"])} if r else None

    def _method_change_blocked(self, c, row, revision: int, baseline_ref: str,
                               experiment_id: Optional[str] = None) -> Optional[tuple]:
        """Lý do KHÔNG được đổi cách làm lúc này, kiểm trong giao dịch đang mở: (mã, chi tiết) hoặc None. Công tắc
        brain và guard là file, người gọi kiểm bằng cổng ngay trước; ở đây là phần SQLite, đọc TRẠNG THÁI HIỆN TẠI chứ
        không đọc cờ quan sát cũ: còn active, đúng revision, không tạm dừng, không có chốt guard, phản hồi cách hiểu
        MỚI NHẤT của revision không phải "Chưa đúng ý", và cách làm hiện tại vẫn là baseline."""
        if row is None or row["status"] != "active":
            return "stopped", "mục tiêu không còn active"
        if int(row["revision"]) != int(revision):
            return "goal_reframed", "mục tiêu đã sang revision khác"
        if row["paused"]:
            return "stopped", "người dùng đang tạm dừng mục tiêu"
        gkey = self._goal_agent(c, row["id"])
        pin = c.execute("SELECT * FROM experiment_agents WHERE experiment_id=?",
                        (str(experiment_id or ""),)).fetchone() if experiment_id else None
        if gkey and (pin is None or pin["agent_key"] != gkey):
            # Phép thử không ghim quyền (hay ghim mã khác) thì không được áp dụng cho mục tiêu của trợ lý.
            return "stopped", "phép thử không mang quyền của trợ lý sở hữu"
        ablock = self._agent_block(c, row["brain_id"], gkey, pin["agent_config_version"] if pin else None)
        if ablock:
            # A1: agent sở hữu phải còn active, bật và CÙNG version lúc bắt đầu phép thử, NGAY trong giao dịch đổi cách
            # làm. Tắt rồi bật giữa phép thử là version mới: kết quả theo quyền cũ không được áp dụng.
            return "stopped", f"trợ lý của mục tiêu chưa cho phép ({ablock})"
        if row["block_reason"] in self._METHOD_LATCHES:
            return "stopped", f"mục tiêu đang bị chặn: {row['block_reason']}"
        fit = c.execute("SELECT kind FROM goal_events WHERE goal_id=? AND revision=? AND kind IN "
                        "('feedback.goal_fit_confirmed','feedback.goal_fit_rejected') ORDER BY id DESC LIMIT 1",
                        (row["id"], int(revision))).fetchone()
        if fit is not None and fit["kind"] == "feedback.goal_fit_rejected":
            return "stopped", "người dùng nói cách hiểu chưa đúng"
        if R.effective_method(self._record(c, row)) != baseline_ref:
            return "stopped", "cách làm hiện tại không còn là baseline của phép thử"
        return None

    def _set_method(self, c, p: Principal, row, from_ref: str, to_ref: str, revision: int, experiment_id: str,
                    now: float) -> None:
        # Ref quay-lại mang theo đúng phạm vi nó đã được kiểm: mặc định thì 0 (luôn được phép), ref đã học thì
        # revision của nó. Không suy phạm vi của ref cũ từ revision hiện tại (review M5, P1-3).
        prev_rev = 0 if from_ref == R.DEFAULT_METHOD else int(row["method_revision"] or 0)
        c.execute("UPDATE goals SET method_ref=?, method_prev_ref=?, method_revision=?, method_prev_revision=?, "
                  "updated_at=? WHERE id=?", (to_ref, from_ref, int(revision), prev_rev, now, row["id"]))
        c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                  "VALUES(?,?,?,?,?,?,?)", (row["id"], int(revision), "method_changed", "host",
                                            _j({"from": from_ref, "to": to_ref, "experiment_id": experiment_id}),
                                            p.by, now))

    @staticmethod
    def _experiment(r) -> dict:
        return {"id": r["id"], "goal_id": r["goal_id"], "revision": r["revision"], "baseline_ref": r["baseline_ref"],
                "candidate_ref": r["candidate_ref"], "status": r["status"], "verdict": r["verdict"],
                "reason": r["reason"], "calls_reserved": r["calls_reserved"], "applied": bool(r["applied"]),
                "payload": json.loads(r["payload_json"] or "{}"), "created_at": r["created_at"]}

    def experiments(self, p: Principal, goal_id: str, limit: Optional[int] = None) -> list:
        """Các phép thử của mục tiêu, mới nhất trước. `limit`: chỉ lấy chừng ấy phép thử mới nhất (thẻ chỉ hiện 3)."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            q = "SELECT * FROM experiments WHERE goal_id=? ORDER BY created_at DESC, rowid DESC"
            args = [goal_id]
            if limit is not None:
                q += " LIMIT ?"
                args.append(int(limit))
            return [self._experiment(r) for r in c.execute(q, args).fetchall()]

    def apply_method(self, p: Principal, goal_id: str, expected_revision: int, from_ref: str, to_ref: str,
                     experiment_id: str) -> None:
        """Đổi cách làm của mục tiêu. Agent CHỈ đổi được khi có phép thử eligible của đúng revision, đúng cặp cách
        làm, chưa áp dụng; và cách làm hiện tại vẫn là baseline của phép thử đó (CAS). Giữ ref cũ để quay lại."""
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            # A1: áp dụng cách làm là tác động lên mục tiêu: agent sở hữu phải còn active và bật, kiểm trong giao dịch này.
            why = self._agent_block(c, p.brain_id, self._goal_agent(c, goal_id))
            if why:
                raise AgentStateError(why)
            e = c.execute("SELECT * FROM experiments WHERE id=? AND goal_id=?", (experiment_id, goal_id)).fetchone()
            if (e is None or e["verdict"] != "eligible" or e["status"] != "finished" or e["applied"]
                    or int(e["revision"]) != int(expected_revision) or e["baseline_ref"] != from_ref
                    or e["candidate_ref"] != to_ref):
                raise R.GoalRejected("không có phép thử eligible khớp để đổi cách làm")
            why = self._method_change_blocked(c, row, int(expected_revision), from_ref, experiment_id)
            if why:
                raise ConflictError(why[1])
            self._set_method(c, p, row, from_ref, to_ref, int(expected_revision), experiment_id, now)
            c.execute("UPDATE experiments SET applied=1, updated_at=? WHERE id=?", (now, experiment_id))

    def revert_method(self, p: Principal, goal_id: str, seen_revision: Optional[int] = None) -> str:
        """Người dùng quay về cách làm trước đó. CHỈ owner. Ref quay lại giữ ĐÚNG phạm vi nó đã được kiểm (không gán
        revision hiện tại cho nó, review M5, P1-3): nếu phạm vi đó không phải revision hiện tại thì cách làm có hiệu
        lực là mặc định. Trả cách làm có hiệu lực sau khi quay lại."""
        if p.kind != "owner":
            raise PermissionError("chỉ người dùng mới quay lại cách làm cũ")
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            prev = row["method_prev_ref"] or ""
            if not prev:
                raise R.GoalRejected("mục tiêu chưa đổi cách làm nào để quay lại")
            c.execute("UPDATE goals SET method_ref=?, method_prev_ref='', method_revision=?, method_prev_revision=0, "
                      "updated_at=? WHERE id=?", (prev, int(row["method_prev_revision"] or 0), now, goal_id))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, row["revision"], "method_reverted", "owner",
                                                _j({"from": row["method_ref"], "to": prev,
                                                    "seen_revision": seen_revision}), p.by, now))
            # A3: bài học đang dùng cho cách làm vừa bỏ thành `revoked`; lượt giữ còn `held` được trả (mục 6.7).
            for ls in c.execute("SELECT id FROM lessons WHERE goal_id=? AND lane='method' AND status='active' AND "
                                "to_value=?", (goal_id, row["method_ref"])).fetchall():
                for h in c.execute("SELECT * FROM call_holds WHERE lesson_id=? AND status='held'",
                                   (ls["id"],)).fetchall():
                    self._release_hold(c, h, "owner_revert", now)
                self._lesson_move(c, ls["id"], ("active",), "revoked", "owner_revert", p.by, now)
            row2 = c.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
            return R.effective_method(self._record(c, row2))

    # ───────────── sổ lượt gọi chưa gắn mục tiêu (bộ lập mục tiêu) ─────────────

    def reserve_ledger_call(self, p: Principal, kind: str, ref: str = "") -> Optional[int]:
        """Giữ chỗ MỘT lượt engine chưa gắn mục tiêu nào (bộ lập mục tiêu) TRƯỚC khi gọi, trong trần chung. Trả id
        dòng sổ, hoặc None nếu chạm trần (không ghi gì). Dòng giữ chỗ được tính ngay; chỉ hoàn khi engine không được
        gọi (release_ledger_call). Gọi rồi mà lỗi hay không ra mục tiêu vẫn tính."""
        now = time.time()
        with self._Tx(self) as c:
            if not _under_ceiling(c, 1):
                return None
            cur = c.execute("INSERT INTO call_ledger(brain_id,kind,ref,status,created_at,updated_at) "
                            "VALUES(?,?,?,?,?,?)", (p.brain_id, str(kind), str(ref or "")[:200], "used", now, now))
            return int(cur.lastrowid)

    def release_ledger_call(self, p: Principal, ledger_id: int) -> None:
        with self._Tx(self) as c:
            c.execute("UPDATE call_ledger SET status='released', updated_at=? WHERE id=? AND brain_id=? "
                      "AND status='used'", (time.time(), int(ledger_id), p.brain_id))

    def ledger_calls(self, p: Principal) -> list:
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute("SELECT * FROM call_ledger WHERE brain_id=? ORDER BY id",
                                               (p.brain_id,)).fetchall()]

    def release_call(self, p: Principal, goal_id: str, action_id: str = "", code: str = "not_run") -> bool:
        """Trả lại lượt đã giữ mà model KHÔNG được gọi (engine bị chặn, chưa sẵn sàng).

        A5: có `action_id` thì trả theo đúng hành động. Lượt review đi qua `_refund_not_run` (huỷ hành động, hạ `charged`,
        trả lý do). Lượt việc của mục tiêu có đội giữ đúng hành vi A2 (hành động được kết sổ lỗi ngay sau đó) và trả thêm
        phần vai TRONG CÙNG giao dịch; cờ `refunded` trong ý định chặn trả lần hai. Không có `action_id`: như A2."""
        now = time.time()
        with self._Tx(self) as c:
            a = c.execute("SELECT a.* FROM actions a JOIN goals g ON g.id=a.goal_id WHERE a.id=? AND g.brain_id=?",
                          (str(action_id or ""), p.brain_id)).fetchone() if action_id else None
            if a is None:
                c.execute("UPDATE goals SET calls_used=MAX(0,calls_used-1) WHERE id=? AND brain_id=?",
                          (goal_id, p.brain_id))
                return True
            if a["status"] != "running":
                return False
            if a["kind"] == "review":
                return self._refund_not_run(c, a, now, code, "engine không dựng được; lượt review được trả lại")
            it = json.loads(a["intent_json"] or "{}")
            if it.get("refunded"):
                return False
            c.execute("UPDATE goals SET calls_used=MAX(0,calls_used-1) WHERE id=?", (a["goal_id"],))
            if it.get("role"):
                c.execute("UPDATE team_calls SET used=MAX(0,used-1) WHERE goal_id=? AND role=?",
                          (a["goal_id"], it["role"]))
            c.execute("UPDATE actions SET intent_json=?, updated_at=? WHERE id=? AND status='running'",
                      (_j({**it, "refunded": True}), now, a["id"]))
            return True

    def finish_action(self, p: Principal, action_id: str, status: str, receipt: dict) -> None:
        with self._Tx(self) as c:
            r = c.execute("SELECT a.id, a.status, a.receipt_json FROM actions a JOIN goals g ON g.id=a.goal_id "
                          "WHERE a.id=? AND g.brain_id=?", (action_id, p.brain_id)).fetchone()
            if r is None:
                raise ScopeError("hành động không tồn tại trong brain này")
            if r["status"] == "cancelled" and json.loads(r["receipt_json"] or "{}").get("error_code") == "not_run":
                # A5: lượt đã hoàn vì host chắc chắn engine chưa chạy là trạng thái cuối; kết sổ muộn không ghi đè nó.
                return
            c.execute("UPDATE actions SET status=?, receipt_json=?, lease_until=NULL, updated_at=? WHERE id=?",
                      (status, _j(receipt or {}), time.time(), action_id))
            if not (status == "cancelled" and str((receipt or {}).get("error_code") or "") == "not_run"):
                # A3: action dùng lượt giữ đã chốt với kết quả mà model có thể đã chạy: lượt giữ thành `used`, không
                # bao giờ được cấp lại (mục 6.8).
                c.execute("UPDATE call_holds SET status='used', updated_at=? WHERE action_id=? AND status='attached'",
                          (time.time(), action_id))

    @staticmethod
    def _action(r) -> dict:
        return {"id": r["id"], "goal_id": r["goal_id"], "revision": r["revision"], "kind": r["kind"], "seq": r["seq"],
                "status": r["status"], "lease_until": r["lease_until"], "intent": json.loads(r["intent_json"] or "{}"),
                "receipt": json.loads(r["receipt_json"] or "{}"), "created_at": r["created_at"]}

    def get_action(self, p: Principal, action_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT a.* FROM actions a JOIN goals g ON g.id=a.goal_id WHERE a.id=? AND g.brain_id=?",
                          (action_id, p.brain_id)).fetchone()
            return self._action(r) if r else None

    def actions(self, p: Principal, goal_id: str) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            return [self._action(r) for r in
                    c.execute("SELECT * FROM actions WHERE goal_id=? ORDER BY created_at, seq", (goal_id,)).fetchall()]

    # Đọc CÓ GIỚI HẠN cho thẻ mục tiêu (audit tốc độ 08/10/2026): thẻ chỉ cần hành động mới nhất của một loại và vài dòng
    # thời gian cuối, nên không đọc cả lịch sử rồi mới cắt. Thứ tự giống hệt actions() (created_at, seq).

    def latest_action(self, p: Principal, goal_id: str, kind: str, status: Optional[str] = None,
                      revision: Optional[int] = None) -> Optional[dict]:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            q, args = "SELECT * FROM actions WHERE goal_id=? AND kind=?", [goal_id, kind]
            if status is not None:
                q += " AND status=?"
                args.append(status)
            if revision is not None:
                q += " AND revision=?"
                args.append(int(revision))
            r = c.execute(q + " ORDER BY created_at DESC, seq DESC LIMIT 1", args).fetchone()
            return self._action(r) if r else None

    def recent_actions(self, p: Principal, goal_id: str, limit: int) -> list:
        """`limit` hành động cuối, theo thứ tự thời gian tăng dần (như actions()[-limit:])."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            rows = c.execute("SELECT * FROM actions WHERE goal_id=? ORDER BY created_at DESC, seq DESC LIMIT ?",
                             (goal_id, int(limit))).fetchall()
            return [self._action(r) for r in reversed(rows)]

    def stale_actions(self, p: Principal, goal_id: str, now: float) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            return [self._action(r) for r in c.execute(
                "SELECT * FROM actions WHERE goal_id=? AND status='running' AND (lease_until IS NULL OR lease_until<?) "
                "ORDER BY created_at", (goal_id, float(now))).fetchall()]

    # ───────────── bằng chứng, đánh giá, sản phẩm đã đăng ─────────────

    def link_evidence(self, p: Principal, goal_id: str, revision: int, action_id: str, evidence_id: str,
                      kind: str, content_hash: str = "") -> None:
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            c.execute("INSERT OR IGNORE INTO evidence_links VALUES(?,?,?,?,?,?,?)",
                      (goal_id, int(revision), str(action_id or ""), evidence_id, kind, str(content_hash or ""),
                       time.time()))

    def evidence_for(self, p: Principal, goal_id: str, revision: int, kind: Optional[str] = None) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            q, args = "SELECT * FROM evidence_links WHERE goal_id=? AND revision=?", [goal_id, int(revision)]
            if kind:
                q += " AND kind=?"
                args.append(kind)
            return [dict(r) for r in c.execute(q + " ORDER BY created_at", args).fetchall()]

    def add_assessment(self, p: Principal, a: dict) -> int:
        with self._Tx(self) as c:
            if self._goal_row(c, p, a["goal_id"]) is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            cur = c.execute("INSERT INTO assessments(goal_id,revision,verdict,payload_json,created_at) VALUES(?,?,?,?,?)",
                            (a["goal_id"], int(a["revision"]), a["verdict"], _j(a), time.time()))
            return int(cur.lastrowid)

    def assessments(self, p: Principal, goal_id: str) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            return [json.loads(r["payload_json"]) for r in
                    c.execute("SELECT payload_json FROM assessments WHERE goal_id=? ORDER BY id", (goal_id,)).fetchall()]

    def last_assessment_with_results(self, p: Principal, goal_id: str, revision: int) -> Optional[dict]:
        """Đánh giá MỚI NHẤT của đúng revision có kết quả từng tiêu chí, hoặc None. Cùng kết quả với duyệt ngược
        assessments(), nhưng đọc từ cuối và dừng ở dòng đầu tiên khớp (chỉ mục assessments_goal_rev)."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            cur = c.execute("SELECT payload_json FROM assessments WHERE goal_id=? AND revision=? ORDER BY id DESC",
                            (goal_id, int(revision)))
            for r in cur:
                a = json.loads(r["payload_json"])
                if a.get("revision") == revision and a.get("criterion_results"):
                    return a
            return None

    def published(self, p: Principal, goal_id: str, path: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            r = c.execute("SELECT * FROM published WHERE goal_id=? AND path=?", (goal_id, path)).fetchone()
            return dict(r) if r else None

    # ═══════════════════ Bàn giao lượt chat (review mã bàn giao, P1-2) ═══════════════════
    # Một revision lập hay sửa trong lượt chat có MỘT dòng bàn giao: pending tới khi lượt đó bàn giao (done), hay quyền
    # thực thi chuyển cho việc nền (expired: lượt chat không còn chạy, hoặc tiến trình sở hữu đã chết). Chuyển trạng
    # thái trong giao dịch, nên bàn giao đến muộn sau khi việc nền đã nhận quyền thì bị từ chối, và ngược lại.

    @staticmethod
    def _open_handoff(c, goal_id: str, revision: int, message_ref: str, owner: str, now: float,
                      agent_key: Optional[str] = None, agent_version: Optional[int] = None) -> None:
        if agent_key:
            # A1: agent và version lúc mở bàn giao ở bảng riêng; bảng handoffs giữ nguyên cột để 0.86.x còn ghi được.
            c.execute("INSERT OR REPLACE INTO handoff_agents(goal_id,revision,agent_key,agent_config_version,created_at) "
                      "VALUES(?,?,?,?,?)", (goal_id, int(revision), agent_key, int(agent_version or 0), now))
        c.execute("INSERT OR REPLACE INTO handoffs(goal_id,revision,message_ref,owner,status,created_at,updated_at) "
                  "VALUES(?,?,?,?,?,?,?)",
                  (goal_id, int(revision), str(message_ref or ""), str(owner), "pending", now, now))

    def handoff(self, p: Principal, goal_id: str, revision: int) -> Optional[dict]:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            r = c.execute("SELECT * FROM handoffs WHERE goal_id=? AND revision=?", (goal_id, int(revision))).fetchone()
            return dict(r) if r else None

    def handoff_gate(self, p: Principal, goal_id: str, revision: int, owner: str, turn_active: bool) -> str:
        """Cổng của việc nền và bước đăng. "clear": không có bàn giao đang chờ. "pending": lượt chat của CHÍNH tiến
        trình này vẫn đang chạy, chưa được làm. "expired": lượt đó không còn chạy, hoặc tiến trình sở hữu đã chết; quyền
        chuyển cho việc nền, NGAY trong giao dịch này, để bàn giao đến muộn không được nhận nữa."""
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            r = c.execute("SELECT * FROM handoffs WHERE goal_id=? AND revision=?", (goal_id, int(revision))).fetchone()
            if r is None or r["status"] != "pending":
                return "clear"
            if r["owner"] == str(owner) and turn_active:
                return "pending"
            c.execute("UPDATE handoffs SET status='expired', updated_at=? WHERE goal_id=? AND revision=?",
                      (time.time(), goal_id, int(revision)))
            # A4 (mục 4.2): lượt hết hạn chỉ thôi NHẬN lời nộp mới; bản host đã nhận vẫn được hoàn tất dưới quyền đã ghim.
            c.execute("UPDATE bindings SET status='sealed' WHERE goal_id=? AND origin_kind='handoff' AND origin_ref=? "
                      "AND status='live'", (goal_id, r["message_ref"]))
            return "expired"

    def finish_handoff(self, p: Principal, goal_id: str, revision: int, message_ref: str,
                       adopt: Optional[dict] = None, release: bool = True) -> str:
        """Bàn giao cuối lượt, MỘT giao dịch. Chỉ khi dòng bàn giao của đúng revision và đúng tin nhắn còn pending;
        không thì "handoff_expired" (việc nền đã nhận quyền) hay "no_handoff", và không làm gì.

        `adopt` = {path, sha256, evidence_id}: tiếp nhận bản bộ não viết trong lượt (người gọi đã đối chiếu biên nhận
        ghi thành công với bytes trên đĩa và đã lưu bản chụp): gắn bằng chứng `chat_output`, ghi sự kiện
        `artifact_adopted`, đặt mốc `published` nguồn chat (cho lần sửa sau thay được file). Mục tiêu không còn active,
        đang pause hay đã sang revision khác thì không tiếp nhận. Không tạo receipt việc nền, không tính lượt model.
        Sau đó nhả lịch việc nền về ngay để đánh giá. Trả "adopted", "released" hay lý do."""
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            h = c.execute("SELECT * FROM handoffs WHERE goal_id=? AND revision=?", (goal_id, int(revision))).fetchone()
            if h is None or h["message_ref"] != str(message_ref):
                return "no_handoff"
            if h["status"] != "pending":
                return "handoff_expired" if h["status"] == "expired" else "already_done"
            result = "released"
            active = row["status"] == "active" and not int(row["paused"] or 0) and int(row["revision"]) == int(revision)
            # A1: chỉ tiếp nhận khi agent của mục tiêu là agent mở bàn giao này, còn active, bật và CÙNG version lúc mở.
            # Kiểm ngay trong giao dịch tiếp nhận; tắt hay đổi công tắc giữa lượt thì bản chat không được tiếp nhận.
            ha = c.execute("SELECT * FROM handoff_agents WHERE goal_id=? AND revision=?",
                           (goal_id, int(revision))).fetchone()
            gkey = self._goal_agent(c, goal_id)
            agent_why = ("handoff_agent_mismatch" if ha is None or ha["agent_key"] != gkey
                         else self._agent_block(c, p.brain_id, gkey, ha["agent_config_version"]))
            if adopt and not active:
                result = "not_active"
            elif adopt and agent_why:
                result = agent_why
            elif adopt and (obs_why := self._observed_block(c, row, int(revision), str(message_ref), adopt)):
                # A4 (mục 4.4): tiếp nhận Write tại chỗ đòi liên kết `handoff` thẩm quyền `grant` còn hoàn tất được và
                # quyền `publish` đúng đích. Liên kết `draft` (chưa có phạm vi) không bao giờ tiếp nhận tại chỗ.
                result = obs_why
            elif adopt:
                c.execute("INSERT OR IGNORE INTO evidence_links VALUES(?,?,?,?,?,?,?)",
                          (goal_id, int(revision), f"chat:{message_ref}", adopt["evidence_id"], "chat_output",
                           str(adopt["sha256"]), now))
                c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,message_ref,payload_json,by,"
                          "idempotency_key,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                          (goal_id, int(revision), "artifact_adopted", "host", str(message_ref),
                           _j({"path": adopt["path"], "sha256": adopt["sha256"], "evidence_id": adopt["evidence_id"]}),
                           p.by, f"adopt:{int(revision)}", now))
                c.execute("INSERT INTO published VALUES(?,?,?,?,?) ON CONFLICT(goal_id,path) DO UPDATE SET "
                          "sha256=excluded.sha256, action_id=excluded.action_id, created_at=excluded.created_at",
                          (goal_id, adopt["path"], adopt["sha256"], f"chat:{message_ref}", now))
                b = c.execute("SELECT * FROM bindings WHERE goal_id=? AND revision=? AND origin_kind='handoff' AND "
                              "origin_ref=?", (goal_id, int(revision), str(message_ref))).fetchone()
                if b is not None:
                    self.record_observed_write(c, b, G.path_key(row["brain_id"], adopt["path"]) or "", adopt["sha256"],
                                               str(adopt["path"]), adopt["evidence_id"], now)
                result = "adopted"
            if not release:
                # A4 (D3): tiếp nhận Write A làm baseline nhưng CHƯA nhả lịch: bản nộp B còn phải đăng trước, để việc nền
                # không chen vào giữa (review mã nội bộ, lỗi 6). Bước đăng B (hay lần gọi sau) đóng bàn giao.
                return result
            c.execute("UPDATE handoffs SET status='done', updated_at=? WHERE goal_id=? AND revision=?",
                      (now, goal_id, int(revision)))
            if active:
                self._reason_event(c, goal_id, row["brain_id"], "handoff_done", f"handoff:{int(revision)}",
                                   int(revision))
            return result

    def _observed_block(self, c, row, revision: int, message_ref: str, adopt: dict) -> str:
        """Lý do KHÔNG tiếp nhận Write tại chỗ theo quyền A4; rỗng là được. Mục tiêu không cần phạm vi: rỗng."""
        if self._scope_state(c, row)["state"] == "none":
            return ""
        b = c.execute("SELECT * FROM bindings WHERE goal_id=? AND revision=? AND origin_kind='handoff' AND origin_ref=?",
                      (row["id"], int(revision), str(message_ref))).fetchone()
        why = self._binding_block(c, b, finishing=True)
        if why:
            return "binding_" + why
        if not G.allows(self._binding_grant(c, b), "publish", G.path_key(row["brain_id"], adopt.get("path")) or ""):
            return "binding_path_not_in_scope"
        return ""

    def handoff_agent(self, p: Principal, goal_id: str, revision: int) -> Optional[dict]:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            r = c.execute("SELECT * FROM handoff_agents WHERE goal_id=? AND revision=?", (goal_id, int(revision))).fetchone()
            return {"agent_key": r["agent_key"], "agent_config_version": int(r["agent_config_version"])} if r else None

    def assign_goal(self, p: Principal, goal_id: str, agent_key: str, expected_revision: int) -> "R.GoalRecord":
        """Chủ dự án gán MỘT LẦN một mục tiêu CHƯA gán (có trước A1, hay tạo lúc chạy bản cũ) cho một agent `active`
        cùng brain. CAS trong một giao dịch: revision đúng `expected_revision` và chưa có dòng goal_agents. Chuyển mục
        tiêu giữa hai agent chưa hỗ trợ trong A1 (thiết kế mục 5).

        Đầu ra và khoá lượt cũ mất hiệu lực tự nhiên: ý định của các hành động trước lúc gán không mang mã này, nên cổng
        đăng không dùng lại chúng. Gán xong hẹn thức ngay (lần đầu là kiểm bằng code) nếu mục tiêu còn chạy được."""
        self._owner_only(p)
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if int(row["revision"]) != int(expected_revision):
                raise ConflictError(f"mục tiêu đang ở revision {row['revision']}, không phải {expected_revision}")
            if self._goal_agent(c, goal_id):
                raise ConflictError("mục tiêu đã thuộc một trợ lý; A1 chưa hỗ trợ chuyển giữa hai trợ lý")
            a = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                          (str(agent_key or ""), p.brain_id)).fetchone()
            if a is None or a["status"] != "active":
                raise AgentStateError("chỉ gán cho trợ lý đang hoạt động trong brain này")
            c.execute("INSERT INTO goal_agents(goal_id,brain_id,agent_key,by,created_at) VALUES(?,?,?,?,?)",
                      (goal_id, p.brain_id, a["agent_key"], p.by, now))
            # A5 (D11): mục tiêu cũ gán qua đây KHÔNG có đội (có thể đã tiêu lượt; gắn đội lúc này buộc chia lại lượt đã
            # dùng hay nâng hạn mức). Ghi rõ trong sự kiện để thẻ nói "không có người review".
            pair = c.execute("SELECT 1 FROM team_pairs WHERE maker_agent_key=? AND brain_id=? AND enabled=1",
                             (a["agent_key"], p.brain_id)).fetchone()
            ev = c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,idempotency_key,"
                           "created_at) VALUES(?,?,?,?,?,?,?,?)",
                           (goal_id, int(row["revision"]), "agent_assigned", "owner",
                            _j({"agent_key": a["agent_key"], "slug": a["slug"],
                                **({"team": "not_attached_legacy"} if pair else {})}), p.by, "agent_assigned", now))
            if row["status"] == "active" and row["block_reason"] in ("unassigned", "feature_off", "agent_off",
                                                                      "agent_missing", "agent_retired"):
                c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=?", (now, goal_id))
            # A4: gán trợ lý KHÔNG cấp phạm vi ghi. Mục tiêu có đường sản phẩm chờ chủ dự án cho phép đích (D1).
            self._scope_sync(c, row, int(row["revision"]), self._frame(c, goal_id, int(row["revision"])), now, p.by)
            if row["status"] == "active":
                # Mục tiêu có trước A1 không có lý do `created`: `assigned` là bước đầu của nó (A2 mục 3).
                self._reason_event(c, goal_id, p.brain_id, "assigned", f"ev:{ev.lastrowid}", int(row["revision"]))
                if json.loads((c.execute("SELECT frame_json FROM goal_revisions WHERE goal_id=? AND revision=?",
                                         (goal_id, row["revision"])).fetchone() or {"frame_json": "{}"})["frame_json"]
                              or "{}").get("guards"):
                    self._reason_timer(c, goal_id, p.brain_id, "guard_observe", now, int(row["revision"]), now)
            return self._record(c, c.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone())

    def wake_agent_goals(self, brain_id: str, agent_key: str, reason: str = "trợ lý được bật") -> int:
        """Bật (lại) một agent: hẹn thức NGAY các mục tiêu active, không tạm dừng, của mã đó, để lần thức đầu kiểm bằng
        code và đăng đầu ra hợp lệ đang giữ. Không mở lại pause, guard, mục tiêu đã huỷ hay kết thúc."""
        now = time.time()
        n = 0
        with self._Tx(self) as c:
            ag = c.execute("SELECT config_version FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                           (str(agent_key or ""), brain_id)).fetchone()
            ver = int(ag["config_version"]) if ag else 0
            # A2 (review mã P1-2): tạm dừng chặn làm việc chứ KHÔNG chặn quan sát, nên mục tiêu đang tạm dừng cũng được
            # dựng lại lịch quan sát. Lý do `agent_enabled` của nó nằm chờ (lịch work của mục tiêu tạm dừng không được
            # nhận) tới khi tiếp tục. Chốt guard đã nhảy không tự mở.
            rows = c.execute("SELECT g.id, g.block_reason, g.revision FROM goals g JOIN goal_agents a ON a.goal_id=g.id "
                             "WHERE a.agent_key=? AND g.brain_id=? AND g.status='active'",
                             (str(agent_key or ""), brain_id)).fetchall()
            # A5 (mục 7.3): bật lại mã đang làm NGƯỜI REVIEW của các mục tiêu có đội cũng hẹn thức chúng. Lần thức đó
            # thấy version mới, nên kết luận cũ không còn hợp lệ và bản hiện tại được review lại (tính một lượt).
            rows = list(rows) + [r for r in c.execute(
                "SELECT g.id, g.block_reason, g.revision FROM goals g JOIN goal_team t ON t.goal_id=g.id "
                "WHERE t.reviewer_agent_key=? AND t.status='active' AND g.brain_id=? AND g.status='active'",
                (str(agent_key or ""), brain_id)).fetchall() if r["id"] not in {x["id"] for x in rows}]
            for r in rows:
                if r["block_reason"] in ("guard",):
                    continue
                rev = int(r["revision"])
                self._reason_event(c, r["id"], brain_id, "agent_enabled", f"agent:{agent_key}:{ver}", rev)
                fr = c.execute("SELECT frame_json FROM goal_revisions WHERE goal_id=? AND revision=?",
                               (r["id"], rev)).fetchone()
                if fr is not None and (json.loads(fr["frame_json"] or "{}").get("guards")):
                    # Bật lại thì quan sát guard NGAY (A2 mục 7): thẻ hết "không còn theo dõi" khi đã đọc lại guard.
                    self._reason_timer(c, r["id"], brain_id, "guard_observe", now, rev, now)
                n += 1
        return n

    def set_published(self, p: Principal, goal_id: str, path: str, sha256: str, action_id: str) -> None:
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            c.execute("INSERT INTO published VALUES(?,?,?,?,?) ON CONFLICT(goal_id,path) DO UPDATE SET "
                      "sha256=excluded.sha256, action_id=excluded.action_id, created_at=excluded.created_at",
                      (goal_id, path, sha256, action_id, time.time()))

    def finish(self, p: Principal, goal_id: str, expected_revision: int, status: str,
               payload: Optional[dict] = None, review_id: str = "") -> bool:
        """Kết thúc mục tiêu (succeeded/failed) CHỈ khi revision còn đúng revision đã được đánh giá.
        Revision đã đổi thì trả False: kết quả của revision cũ không đóng được mục tiêu mới.

        A5: mục tiêu có đội `active` chỉ kết thúc `succeeded` kèm `review_id` của một review `pass` hợp lệ (kiểm lại ngay
        trong giao dịch kết thúc): đúng revision, kết luận không lỗi thời, đúng mã và version HIỆN TẠI của reviewer, đúng
        bản đang là mốc đăng. Thiếu thì ConflictError `review_required`, không ghi gì."""
        if status not in ("succeeded", "failed"):
            raise ValueError("status kết thúc phải là succeeded hoặc failed")
        now = time.time()
        closed = False
        with self._Tx(self) as c:
            team = self._team_row(c, goal_id)
            if status == "succeeded" and team is not None:
                why = self._review_pass_block(c, goal_id, int(expected_revision), team, str(review_id or ""))
                if why:
                    raise ConflictError(f"review_required: {why}")
                payload = {**(payload or {}), "review_id": str(review_id)}
            cur = c.execute("UPDATE goals SET status=?, run_state='dormant', block_reason='', updated_at=? "
                            "WHERE id=? AND brain_id=? AND revision=? AND status='active'",
                            (status, now, goal_id, p.brain_id, int(expected_revision)))
            if cur.rowcount != 1:
                return False
            closed = True
            self._close_goal_holds(c, goal_id, "goal_closed", now)
            self._close_owner_asks(c, goal_id, now)
            c.execute("DELETE FROM wakeups WHERE goal_id=? AND kind!='settle'", (goal_id,))
            # Mục tiêu kết thúc không nhận sự kiện nữa: bỏ lý do thức (A2 mục 6). Sổ thức giữ để xem lại.
            c.execute("DELETE FROM wake_reasons WHERE goal_id=?", (goal_id,))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, int(expected_revision), status, "host", _j(payload or {}),
                                                p.by, now))
            c.execute("INSERT OR IGNORE INTO outbox(goal_id,kind,payload_json,created_at,idem) VALUES(?,?,?,?,?)",
                      (goal_id, f"goal.{status}", _j({"revision": int(expected_revision), **(payload or {})}), now,
                       f"{status}:{int(expected_revision)}"))
        if closed:
            # T3 (6.1): kết luận CUỐI của kiểm khách quan cho revision này (succeeded = đạt mọi tiêu chí host kiểm, guard
            # clear, review A5 nếu có đội; failed = đóng là không đạt). Ngoài giao dịch: kho nhịp mở giao dịch riêng.
            self.pulse_objective(goal_id, int(expected_revision), status == "succeeded")
        return True

    def pulse_objective(self, goal_id: str, revision: int, passed: bool) -> Optional[str]:
        """Tín hiệu kiểm khách quan (6.1) cho agent của mục tiêu ở ngữ cảnh chat riêng `dm:<agent_key>` (mục tiêu A2 có
        một tác giả sản phẩm, không có bước tổng hợp nên luật 6.5 thu về tác giả). Chỉ khi agent bật Cộng hưởng. Lỗi kho
        nhịp không bao giờ làm hỏng việc kết thúc mục tiêu (nuốt, ghi log)."""
        try:
            with closing(self._conn()) as c:
                r = c.execute("SELECT a.agent_key, g.enabled, g.status FROM goal_agents a JOIN resonance_agents g ON "
                              "g.agent_key=a.agent_key WHERE a.goal_id=?", (str(goal_id),)).fetchone()
            if r is None or not r["enabled"] or r["status"] != "active":
                return None
            import agent_pulse
            return agent_pulse.record_objective(self, goal_id=str(goal_id), revision=int(revision), passed=bool(passed),
                                                agents={r["agent_key"]: 1.0}, context_ref=f"dm:{r['agent_key']}")
        except Exception as ex:  # noqa: BLE001
            print(f"[pulse objective] {goal_id}: {type(ex).__name__}: {ex}", file=__import__("sys").stderr)
            return None

    def notice(self, p: Principal, goal_id: str, kind: str, payload: dict, idem: Optional[str] = None) -> None:
        """Ghi một tin báo vào outbox (idem chống báo lặp). drain_outbox gửi cho người dùng."""
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            c.execute("INSERT OR IGNORE INTO outbox(goal_id,kind,payload_json,created_at,idem) VALUES(?,?,?,?,?)",
                      (goal_id, kind, _j({"revision": row["revision"], **(payload or {})}), time.time(), idem))

    # ═══════════════════ M4: phản hồi của người dùng và lệnh ═══════════════════

    FEEDBACK_KINDS = ("goal_fit_confirmed", "goal_fit_rejected", "outcome_accepted", "outcome_rejected")

    def record_feedback(self, p: Principal, goal_id: str, expected_revision: int, kind: str, data: dict,
                        idempotency_key: Optional[str] = None) -> dict:
        """Ghi một phản hồi có nghĩa rõ (spec 4.7). CHỈ người dùng (owner): agent không tự xác nhận. Gắn đúng
        revision (CAS): thẻ cũ không xác nhận được revision mới. Cùng khoá chống trùng thì không ghi lần hai.
        Hệ quả ghi CÙNG giao dịch: "Chưa đúng ý" dừng tác động tới khi có revision mới; phản hồi khác hẹn đánh giá lại."""
        if p.kind != "owner":
            raise PermissionError("chỉ người dùng mới xác nhận được")
        if kind not in self.FEEDBACK_KINDS:
            raise R.GoalRejected(f"loại phản hồi không hỗ trợ: {kind}")
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if idempotency_key:
                old = c.execute("SELECT id FROM goal_events WHERE goal_id=? AND idempotency_key=?",
                                (goal_id, f"fb:{idempotency_key}")).fetchone()
                if old is not None:
                    return {"event_id": int(old["id"]), "duplicate": True}
            if row["status"] != "active":
                raise R.GoalRejected(f"mục tiêu đã {row['status']}")
            if int(row["revision"]) != int(expected_revision):
                raise ConflictError(f"mục tiêu đang ở revision {row['revision']}, không phải {expected_revision}")
            cur = c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,idempotency_key,"
                            "created_at) VALUES(?,?,?,?,?,?,?,?)",
                            (goal_id, int(expected_revision), f"feedback.{kind}", "owner", _j(data or {}), p.by,
                             f"fb:{idempotency_key}" if idempotency_key else None, now))
            if kind == "goal_fit_rejected":
                # Gác: lý do đang chờ giữ nguyên nhưng không kéo lịch; quan sát guard vẫn chạy (A2 mục 7).
                c.execute("UPDATE goals SET run_state='waiting', block_reason='fit_rejected', updated_at=? WHERE id=?",
                          (now, goal_id))
                self._recompute_wake(c, goal_id)
            else:
                self._reason_event(c, goal_id, p.brain_id, "feedback", f"fb:{cur.lastrowid}", int(expected_revision))
            return {"event_id": int(cur.lastrowid), "duplicate": False}

    def _latest_feedback(self, p: Principal, goal_id: str, revision: int, kinds: tuple) -> Optional[dict]:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            marks = ",".join("?" for _ in kinds)
            rows = c.execute(f"SELECT * FROM goal_events WHERE goal_id=? AND revision=? AND kind IN ({marks}) "
                             "ORDER BY id DESC", (goal_id, int(revision), *[f"feedback.{k}" for k in kinds])).fetchall()
            return [{"kind": r["kind"][len("feedback."):], "by": r["by"], "created_at": r["created_at"],
                     **json.loads(r["payload_json"] or "{}")} for r in rows]

    def fit_status(self, p: Principal, goal_id: str, revision: int) -> str:
        """Xác nhận cách hiểu của ĐÚNG revision này: confirmed / rejected / unknown (im lặng là unknown)."""
        rows = self._latest_feedback(p, goal_id, revision, ("goal_fit_confirmed", "goal_fit_rejected")) or []
        if not rows:
            return "unknown"
        return "confirmed" if rows[0]["kind"] == "goal_fit_confirmed" else "rejected"

    def confirmation(self, p: Principal, goal_id: str, revision: int, criterion_id: str) -> Optional[dict]:
        """Xác nhận đầu ra mới nhất của một tiêu chí ở đúng revision, hoặc None."""
        for r in self._latest_feedback(p, goal_id, revision, ("outcome_accepted", "outcome_rejected")) or []:
            if r.get("criterion_id") == criterion_id:
                return {"verdict": r.get("verdict"), "artifact_ref": r.get("artifact_ref"), "comment": r.get("comment"),
                        "by": r.get("by"), "created_at": r.get("created_at")}
        return None

    def cancel(self, p: Principal, goal_id: str, seen_revision: Optional[int] = None) -> bool:
        """Người dùng huỷ mục tiêu. Luôn có hiệu lực (can thiệp của người dùng, spec 2.3); ghi revision người dùng
        đang nhìn. Tác động đã xảy ra không được mô tả là đã hoàn tác."""
        if p.kind != "owner":
            raise PermissionError("chỉ người dùng mới huỷ được mục tiêu")
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if row["status"] != "active":
                return False
            c.execute("UPDATE goals SET status='cancelled', run_state='dormant', block_reason='', updated_at=? "
                      "WHERE id=?", (now, goal_id))
            self._close_goal_holds(c, goal_id, "goal_closed", now)
            self._close_owner_asks(c, goal_id, now)
            c.execute("DELETE FROM wakeups WHERE goal_id=? AND kind!='settle'", (goal_id,))
            c.execute("DELETE FROM wake_reasons WHERE goal_id=?", (goal_id,))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, row["revision"], "cancelled", "owner",
                                                _j({"seen_revision": seen_revision}), p.by, now))
            return True

    def clear_block(self, p: Principal, goal_id: str, reason: str, wake: str = "resumed") -> bool:
        """Người dùng mở lại một chặn cụ thể (ví dụ guard sau khi đã sửa). Chỉ owner; chỉ khi đúng lý do đang chặn.

        `wake` is the wake code queued: "resumed" only re-checks, "user_retry" (the owner fixed the background engine and
        pressed Retry) opens a real work turn like new feedback does."""
        if p.kind != "owner":
            raise PermissionError("chỉ người dùng mới mở lại được")
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None or row["block_reason"] != reason:
                return False
            c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=?", (now, goal_id))
            ev = c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                           "VALUES(?,?,?,?,?,?,?)", (goal_id, row["revision"], "unblocked", "owner",
                                                     _j({"reason": reason}), p.by, now))
            self._reason_event(c, goal_id, p.brain_id, wake, f"ev:{ev.lastrowid}", int(row["revision"]))
            fr = c.execute("SELECT frame_json FROM goal_revisions WHERE goal_id=? AND revision=?",
                           (goal_id, row["revision"])).fetchone()
            if reason == "guard" and fr is not None and json.loads(fr["frame_json"] or "{}").get("guards"):
                # Mở lại sau guard: chốt guard đã xoá mọi hẹn, nên dựng lại lịch quan sát.
                self._reason_timer(c, goal_id, p.brain_id, "guard_observe", now + R.GUARD_OBSERVE_S,
                                   int(row["revision"]), now)
            return True

    # Blocks that are dead ends: nothing Javis does on its own clears them. Older than STUCK_CLOSE_S with no change, the
    # goal is closed by the host so a stuck card does not stay on screen forever (30/11/2026).
    STUCK_REASONS = ("engine_blocked", "engine_build", "budget", "budget_maker", "budget_reviewer")
    STUCK_CLOSE_S = 3 * 86400

    def close_stuck(self, now: Optional[float] = None, max_age_s: Optional[float] = None, limit: int = 20) -> list:
        """Close active goals that sat in a dead-end block (STUCK_REASONS) for longer than `max_age_s`, across brains.
        A paused goal is the owner's choice and stays. Each close writes an `expired` event and a `goal.expired` outbox
        notice in the same transaction. Returns the closed goal ids."""
        now = time.time() if now is None else float(now)
        age = float(self.STUCK_CLOSE_S if max_age_s is None else max_age_s)
        marks = ",".join("?" for _ in self.STUCK_REASONS)
        closed = []
        with self._Tx(self) as c:
            rows = c.execute(f"SELECT * FROM goals WHERE status='active' AND run_state='blocked' AND paused=0 AND "
                             f"block_reason IN ({marks}) AND updated_at<? ORDER BY updated_at LIMIT ?",
                             (*self.STUCK_REASONS, now - age, int(limit))).fetchall()
            for row in rows:
                gid, reason = row["id"], row["block_reason"]
                c.execute("UPDATE goals SET status='cancelled', run_state='dormant', block_reason='', updated_at=? "
                          "WHERE id=? AND status='active'", (now, gid))
                self._close_goal_holds(c, gid, "goal_closed", now)
                self._close_owner_asks(c, gid, now)
                c.execute("DELETE FROM wakeups WHERE goal_id=? AND kind!='settle'", (gid,))
                c.execute("DELETE FROM wake_reasons WHERE goal_id=?", (gid,))
                payload = {"reason": reason, "days": int(round(age / 86400))}
                c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                          "VALUES(?,?,?,?,?,?,?)", (gid, row["revision"], "expired", "host", _j(payload), "host", now))
                c.execute("INSERT OR IGNORE INTO outbox(goal_id,kind,payload_json,created_at,idem) VALUES(?,?,?,?,?)",
                          (gid, "goal.expired", _j({"revision": row["revision"], **payload}), now,
                           f"expired:{gid}:{row['revision']}"))
                closed.append(gid)
        return closed

    DIRECTIVE_FIELDS = ("deadline", "target", "constraint", "guard")

    def drop_directive(self, p: Principal, goal_id: str, expected_revision: int, field: str, key: str) -> "R.GoalRecord":
        """ĐƯỜNG CÓ THẨM QUYỀN để bỏ một chỉ dẫn người dùng đã nêu (hạn chót, chỉ tiêu, ràng buộc) hay một guard:
        CHỈ owner, qua thao tác trên thẻ mục tiêu (M4). Bản cập nhật của bộ não không làm được việc này (M2, M3).
        Gắn revision (CAS), tạo revision mới ghi nguồn là người dùng, rồi hẹn làm tiếp theo cách hiểu mới. Bỏ guard
        đang chặn thì mở chặn đó; các chặn khác giữ nguyên."""
        if p.kind != "owner":
            raise PermissionError("chỉ người dùng mới bỏ được chỉ dẫn của mình")
        if field not in self.DIRECTIVE_FIELDS:
            raise R.GoalRejected(f"không bỏ được loại chỉ dẫn này: {field}")
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if row["status"] != "active":
                raise R.GoalRejected(f"mục tiêu đã {row['status']}")
            if int(row["revision"]) != int(expected_revision):
                raise ConflictError(f"mục tiêu đang ở revision {row['revision']}, không phải {expected_revision}")
            prev = c.execute("SELECT * FROM goal_revisions WHERE goal_id=? AND revision=?",
                             (goal_id, row["revision"])).fetchone()
            fr = json.loads(prev["frame_json"]) if prev else {}
            user_cons = json.loads(row["user_constraints_json"] or "[]")
            key = str(key or "")
            if field == "deadline":
                h = dict(fr.get("horizon") or {})
                if h.get("kind") != "deadline" or not h.get("from_user"):
                    raise R.GoalRejected("mục tiêu không có hạn chót của người dùng để bỏ")
                fr["horizon"] = {"kind": "review", "from_user": False, "quote": "", "at": h.get("at"),
                                 "reason": "người dùng bỏ hạn chót"}
            elif field == "target":
                left = [t for t in (fr.get("targets") or []) if str(t.get("text")) != key]
                if len(left) == len(fr.get("targets") or []):
                    raise R.GoalRejected("không có chỉ tiêu này")
                fr["targets"] = left
            elif field == "constraint":
                if key not in (fr.get("constraints") or []) and key not in user_cons:
                    raise R.GoalRejected("không có ràng buộc này")
                fr["constraints"] = [x for x in (fr.get("constraints") or []) if x != key]
                user_cons = [x for x in user_cons if x != key]
            else:
                cur_guards = list(fr.get("guards") or [])
                hits = [g for g in cur_guards if str(g.get("id")) == key]
                if not hits:
                    raise R.GoalRejected("không có điều kiện bảo vệ này")
                if len(hits) > 1:
                    # Dữ liệu cũ có id trùng: không đoán người dùng muốn bỏ mục nào, không xoá cả hai (review M4, P1-3).
                    raise R.GoalRejected("có nhiều điều kiện bảo vệ cùng id; không bỏ để tránh xoá nhầm")
                fr["guards"] = [g for g in cur_guards if g is not hits[0]]
                fr["guard_seq"] = max(int(fr.get("guard_seq") or 0), max(R._guard_num(g.get("id")) for g in cur_guards))
            rev = int(row["revision"]) + 1
            c.execute("INSERT INTO goal_revisions VALUES(?,?,?,?,?,?,?)",
                      (goal_id, rev, prev["intent_id"] if prev else "", _j(fr), f"người dùng bỏ {field}", p.by, now))
            unblock = field == "guard" and row["block_reason"] in ("guard", "guard_unknown")
            self._close_goal_holds(c, goal_id, "reframed", now, revision=int(row["revision"]))
            c.execute("UPDATE goals SET revision=?, user_constraints_json=?, updated_at=?"
                      + (", run_state='ready', block_reason=''" if unblock else "") + " WHERE id=?",
                      (rev, _j(user_cons), now, goal_id))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,idempotency_key,created_at) "
                      "VALUES(?,?,?,?,?,?,?,?)",
                      (goal_id, rev, "reframe", "owner", _j({"reason": f"người dùng bỏ {field}", "relation": "replace",
                                                            "field": field, "key": key}), p.by, f"reframe:{rev}", now))
            c.execute("INSERT INTO outbox(goal_id,kind,payload_json,created_at) VALUES(?,?,?,?)",
                      (goal_id, "goal.revised", _j({"revision": rev}), now))
            self._retire_old_revision(c, goal_id, rev, now)
            self._scope_sync(c, row, rev, fr, now, p.by)
            self._reason_event(c, goal_id, p.brain_id, "revised", f"rev:{rev}", rev)
            if not fr.get("guards"):
                c.execute("UPDATE wake_reasons SET state='superseded', settled_at=? WHERE goal_id=? AND "
                          "slot='observe' AND state='pending'", (now, goal_id))
                c.execute("DELETE FROM wakeups WHERE goal_id=? AND kind='observe'", (goal_id,))
            elif unblock:
                self._reason_timer(c, goal_id, p.brain_id, "guard_observe", now + R.GUARD_OBSERVE_S, rev, now)
            return self._record(c, c.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone())

    # ═══════════════════ A3: phản hồi, bài học, sổ giữ lượt ═══════════════════
    #
    # Thiết kế: docs/superpowers/specs/2026-10-09-resonance-a3-feedback-learning-design.md (mục 5 tới 7). Reaction không
    # mở lượt model và không đổi lịch; bài học có nguồn, phạm vi, trạng thái và đường thu hồi; lượt giữ cho lượt làm
    # sản phẩm có vòng đời held -> attached -> used, hay -> released đúng một lần (mục 6.8).

    @staticmethod
    def _lesson(r) -> dict:
        d = dict(r)
        d["evidence"] = json.loads(d.pop("evidence_json", None) or "{}")
        return d

    @staticmethod
    def _lesson_event(c, lesson_id: str, brain_id: str, kind: str, by: str, payload: dict, now: float) -> None:
        c.execute("INSERT INTO lesson_events(lesson_id,brain_id,kind,by,payload_json,created_at) VALUES(?,?,?,?,?,?)",
                  (lesson_id, brain_id, kind, str(by or ""), _j(payload or {}), float(now)))

    @classmethod
    def _lesson_move(cls, c, lesson_id: str, from_statuses: tuple, to: str, reason: str, by: str, now: float,
                     **cols) -> bool:
        """Đổi trạng thái bài học bằng CAS trên tập trạng thái nguồn. Trả True khi đổi được đúng một dòng."""
        marks = ",".join("?" for _ in from_statuses)
        sets = "".join(f", {k}=?" for k in cols)
        cur = c.execute(f"UPDATE lessons SET status=?, status_reason=?, updated_at=?{sets} WHERE id=? AND "
                        f"status IN ({marks})", (to, str(reason or "")[:80], float(now), *cols.values(), lesson_id,
                                                 *from_statuses))
        if cur.rowcount != 1:
            return False
        r = c.execute("SELECT brain_id FROM lessons WHERE id=?", (lesson_id,)).fetchone()
        cls._lesson_event(c, lesson_id, r["brain_id"], to, by, {"reason": reason, "from": list(from_statuses)}, now)
        return True

    def _insert_lesson(self, c, brain_id: str, agent_key: str, lane: str, key: str, from_value: str, to_value: str,
                       status: str, now: float, *, reason: str = "", scope: str = "agent", goal_id: str = "",
                       revision: int = 0, evidence: Optional[dict] = None, base_lesson_id: str = "",
                       expires_at: Optional[float] = None) -> Optional[str]:
        """Ghi một đề xuất hay bài học. Chỉ mục `lessons_pending_one` giữ tối đa một đề xuất chờ mỗi khoá và phạm vi:
        đã có thì không ghi (trả None), kể cả khi chạy lại sau khởi động lại."""
        lid = _nid("ls")
        try:
            c.execute("INSERT INTO lessons(id,brain_id,agent_key,lane,key,from_value,to_value,base_lesson_id,scope,"
                      "goal_id,revision,status,status_reason,policy_version,evidence_json,expires_at,created_at,"
                      "updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (lid, brain_id, agent_key, lane, key, from_value, to_value, base_lesson_id, scope, goal_id,
                       int(revision), status, str(reason or "")[:80], L.POLICY_VERSION, _j(evidence or {}),
                       expires_at, now, now))
        except sqlite3.IntegrityError:
            return None
        self._lesson_event(c, lid, brain_id, status, "host", {"reason": reason, "key": key, "to": to_value}, now)
        return lid

    # ───────────── sổ giữ lượt ─────────────

    def _hold_valid(self, c, h) -> str:
        """Rỗng khi lượt giữ còn dùng được cho lượt làm sản phẩm; không thì lý do (mục 6.8)."""
        g = c.execute("SELECT * FROM goals WHERE id=?", (h["goal_id"],)).fetchone()
        if g is None or g["status"] != "active":
            return "goal_closed"
        if int(g["revision"]) != int(h["revision"]):
            return "reframed"
        e = c.execute("SELECT status, applied FROM experiments WHERE id=?", (h["experiment_id"],)).fetchone()
        if e is None or e["status"] != "finished" or not e["applied"]:
            return "not_applied"
        ls = c.execute("SELECT status, to_value FROM lessons WHERE id=?", (h["lesson_id"],)).fetchone()
        if ls is None or ls["status"] != "active":
            return "lesson_" + (ls["status"] if ls else "missing")
        if R.effective_method(self._record(c, g)) != ls["to_value"]:
            return "reverted_outside"
        return ""

    def _valid_hold(self, c, goal_id: str, revision: int):
        for h in c.execute("SELECT * FROM call_holds WHERE goal_id=? AND revision=? AND status='held' ORDER BY "
                           "created_at", (goal_id, int(revision))).fetchall():
            if not self._hold_valid(c, h):
                return h
        return None

    def _method_notice(self, c, experiment_id: str, extra: dict, now: float) -> None:
        """Tin `goal.method_changed` (bắt buộc), một lần mỗi phép thử: sau lượt làm sản phẩm, hay khi lượt giữ bị trả
        trước khi chạy. Chỉ cho phép thử đã áp dụng."""
        e = c.execute("SELECT * FROM experiments WHERE id=?", (experiment_id,)).fetchone()
        if e is None or not e["applied"]:
            return
        g = c.execute("SELECT revision FROM goals WHERE id=?", (e["goal_id"],)).fetchone()
        pay = json.loads(e["payload_json"] or "{}")
        cases = [{"case_id": r.get("case_id"), "split": r.get("split"),
                  "baseline": (r.get("baseline") or {}).get("verdict"),
                  "candidate": (r.get("candidate") or {}).get("verdict")} for r in pay.get("results") or []]
        c.execute("INSERT OR IGNORE INTO outbox(goal_id,kind,payload_json,created_at,idem) VALUES(?,?,?,?,?)",
                  (e["goal_id"], "goal.method_changed",
                   _j({"revision": int(g["revision"]) if g else int(e["revision"]), "experiment_id": experiment_id,
                       "from": e["baseline_ref"], "to": e["candidate_ref"], "cases": cases,
                       "trial_calls": int(e["calls_reserved"]), **(extra or {})}), now,
                   f"method_changed:{experiment_id}"))

    def _release_hold(self, c, h, why: str, now: float) -> bool:
        """Trả lượt giữ ĐÚNG một lần (CAS held -> released) và trừ bộ đếm; chốt lý do làm sản phẩm còn chờ của nó."""
        cur = c.execute("UPDATE call_holds SET status='released', updated_at=? WHERE id=? AND status='held'",
                        (float(now), h["id"]))
        if cur.rowcount != 1:
            return False
        c.execute("UPDATE goals SET calls_used=MAX(0,calls_used-1), updated_at=? WHERE id=?", (float(now), h["goal_id"]))
        c.execute("UPDATE wake_reasons SET state='superseded', settled_at=?, settled_by=? WHERE goal_id=? AND "
                  "code='method_followup' AND state='pending' AND source_ref LIKE ?",
                  (float(now), f"hold_released:{why}"[:80], h["goal_id"], f"hold:{h['id']}:%"))
        self._method_notice(c, h["experiment_id"], {"result": "not_run", "reason": why}, now)
        self._recompute_wake(c, h["goal_id"])
        return True

    def _rearm_hold(self, c, h, now: float) -> None:
        gen = int(h["gen"]) + 1
        cur = c.execute("UPDATE call_holds SET gen=?, updated_at=? WHERE id=? AND status='held' AND gen=?",
                        (gen, float(now), h["id"], int(h["gen"])))
        if cur.rowcount != 1:
            return
        g = c.execute("SELECT brain_id FROM goals WHERE id=?", (h["goal_id"],)).fetchone()
        self._reason_event(c, h["goal_id"], g["brain_id"], "method_followup", f"hold:{h['id']}:{gen}",
                           int(h["revision"]), due_at=float(now))

    def _relabel_lesson(self, c, h, why: str, now: float) -> None:
        """Bài học làn M được ghi lại theo sự thật M5 khi lượt giữ không còn hợp lệ (ví dụ bản cũ đã quay lại cách cũ
        hay sửa cách hiểu trong lúc chạy)."""
        if why == "reframed":
            self._lesson_move(c, h["lesson_id"], ("active",), "out_of_scope", "reframed", "host", now)
        elif why == "reverted_outside":
            self._lesson_move(c, h["lesson_id"], ("active",), "revoked", "reverted_outside", "host", now)

    def _close_owner_asks(self, c, goal_id: str, now: float) -> None:
        """The goal is over, so nothing of it waits for the owner any more: its open write-scope request is withdrawn
        with the draft that hung on it, and the notices not sent yet that ask for a decision are dropped (marked in
        their payload, so the record says they were never sent)."""
        c.execute("UPDATE submissions SET status='stale', status_reason='goal_closed', hold_until=NULL, updated_at=? "
                  "WHERE goal_id=? AND status='awaiting_scope'", (now, goal_id))
        c.execute("UPDATE bindings SET status='closed', closed_at=? WHERE goal_id=? AND authority='draft' AND status IN "
                  "('live','sealed')", (now, goal_id))
        c.execute("UPDATE scope_requests SET status='withdrawn', decided_at=? WHERE goal_id=? AND status='pending'",
                  (now, goal_id))
        marks = ",".join("?" for _ in OWNER_ASK_KINDS)
        for r in c.execute(f"SELECT id, payload_json FROM outbox WHERE goal_id=? AND delivered_at IS NULL AND kind IN "
                           f"({marks})", (goal_id, *OWNER_ASK_KINDS)).fetchall():
            c.execute("UPDATE outbox SET delivered_at=?, payload_json=? WHERE id=?",
                      (now, _j({**json.loads(r["payload_json"] or "{}"), "skipped": "goal_closed"}), r["id"]))

    def _close_goal_holds(self, c, goal_id: str, why: str, now: float, revision: Optional[int] = None) -> None:
        """Mục tiêu kết thúc, bị huỷ, hay sang revision mới: trả mọi lượt giữ còn `held` (lượt đang gắn action thì để
        đối soát sau khi action chốt), bỏ đề xuất làn M đang chờ, ghi bài học đang dùng là hết phạm vi."""
        extra, args = ("", ()) if revision is None else (" AND revision=?", (int(revision),))
        for h in c.execute(f"SELECT * FROM call_holds WHERE goal_id=? AND status='held'{extra}",
                           (goal_id, *args)).fetchall():
            self._release_hold(c, h, why, now)
        for ls in c.execute(f"SELECT id, status FROM lessons WHERE goal_id=? AND lane='method' AND status IN "
                            f"('trial_pending','active'){extra}", (goal_id, *args)).fetchall():
            if ls["status"] == "trial_pending":
                self._lesson_move(c, ls["id"], ("trial_pending",), "skipped", why, "host", now)
            elif why == "reframed":
                self._lesson_move(c, ls["id"], ("active",), "out_of_scope", why, "host", now)

    def _settle_learning_reasons(self, c, goal_id: str, ids, by: str, now: float, attached_hold: str = "") -> None:
        """Lý do `method_followup` hay `method_trial` vừa được phục vụ bởi một đường KHÔNG dùng nó: trả lượt giữ (lượt
        sản phẩm không còn cần) hay bỏ đề xuất phép thử, trong cùng giao dịch phục vụ. Nhờ vậy lượt giữ `held` luôn đi
        kèm một lý do đang chờ, trừ khi bản cũ đã phục vụ lý do đó (đối soát dựng lại, mục 6.8)."""
        ids = [int(i) for i in (ids or ())]
        if not ids:
            return
        marks = ",".join("?" for _ in ids)
        for r in c.execute(f"SELECT code, source_ref FROM wake_reasons WHERE goal_id=? AND id IN ({marks}) AND code IN "
                           "('method_followup','method_trial')", (goal_id, *ids)).fetchall():
            ref = str(r["source_ref"] or "")
            if r["code"] == "method_followup" and ref.startswith("hold:"):
                hid = ref.split(":")[1]
                if hid != attached_hold:
                    h = c.execute("SELECT * FROM call_holds WHERE id=?", (hid,)).fetchone()
                    if h is not None and h["status"] == "held":
                        self._release_hold(c, h, f"served:{by}"[:60], now)
            elif r["code"] == "method_trial" and ref.startswith("lesson:") and not str(by).startswith("trial:"):
                why = ("new_feedback" if str(by).startswith("act_") else
                       str(by)[len("trial_"):][:40] if str(by).startswith("trial_") else str(by)[:40])
                self._lesson_move(c, ref.split(":", 1)[1], ("trial_pending",), "skipped", why, "host", now)

    def _reconcile_hold(self, c, h, now: float) -> int:
        """Một dòng của bảng đối soát mục 6.8. Tôn trọng việc đang chạy: action còn `running` và phép thử còn `running`
        được để nguyên (đối soát A2 chốt chúng khi khoá lượt đã hết). Mỗi bước là CAS nên chạy lặp không trả hai lần."""
        if h["status"] == "attached":
            a = c.execute("SELECT status, receipt_json FROM actions WHERE id=?", (h["action_id"],)).fetchone()
            if a is not None and a["status"] == "running":
                return 0
            code = str(json.loads(a["receipt_json"] or "{}").get("error_code") or "") if a is not None else "not_run"
            if a is None or (a["status"] == "cancelled" and code == "not_run"):
                c.execute("UPDATE call_holds SET status='held', action_id='', gen=gen+1, updated_at=? WHERE id=? AND "
                          "status='attached' AND action_id=?", (float(now), h["id"], h["action_id"]))
                h = c.execute("SELECT * FROM call_holds WHERE id=?", (h["id"],)).fetchone()
            else:
                c.execute("UPDATE call_holds SET status='used', updated_at=? WHERE id=? AND status='attached' AND "
                          "action_id=?", (float(now), h["id"], h["action_id"]))
                return 1
        if h["status"] != "held":
            return 0
        e = c.execute("SELECT status FROM experiments WHERE id=?", (h["experiment_id"],)).fetchone()
        if e is not None and e["status"] == "running":
            return 0
        why = self._hold_valid(c, h)
        if why:
            self._relabel_lesson(c, h, why, now)
            return int(self._release_hold(c, h, why, now))
        if c.execute("SELECT 1 FROM wake_reasons WHERE goal_id=? AND code='method_followup' AND state='pending' AND "
                     "source_ref LIKE ?", (h["goal_id"], f"hold:{h['id']}:%")).fetchone():
            return 0
        self._rearm_hold(c, h, now)
        return 1

    def reconcile_holds(self, p: Optional[Principal] = None, goal_id: Optional[str] = None,
                        now: Optional[float] = None) -> int:
        """Đối soát lượt giữ (mục 6.8): khi mở kho (mọi dòng `held`/`attached`, gồm lúc nâng lại từ 0.88) và trong pha
        chuẩn bị của mỗi lần thức (chỉ mục tiêu đó). Không có vòng quét nền. Trả số dòng đã đổi."""
        now = time.time() if now is None else float(now)
        n = 0
        with self._Tx(self) as c:
            q = ("SELECT h.* FROM call_holds h JOIN goals g ON g.id=h.goal_id WHERE h.status IN ('held','attached')")
            args: list = []
            if goal_id is not None:
                q += " AND h.goal_id=?"
                args.append(goal_id)
            if p is not None:
                q += " AND g.brain_id=?"
                args.append(p.brain_id)
            for h in c.execute(q + " ORDER BY h.created_at", args).fetchall():
                n += self._reconcile_hold(c, h, now)
            # Lý do làm sản phẩm còn chờ mà lượt giữ của nó đã dùng hay đã trả: chốt, không chạy.
            q2 = "SELECT r.id, r.goal_id, r.source_ref FROM wake_reasons r JOIN goals g ON g.id=r.goal_id WHERE " \
                 "r.code='method_followup' AND r.state='pending'"
            args2: list = []
            if goal_id is not None:
                q2 += " AND r.goal_id=?"
                args2.append(goal_id)
            if p is not None:
                q2 += " AND g.brain_id=?"
                args2.append(p.brain_id)
            for r in c.execute(q2, args2).fetchall():
                parts = str(r["source_ref"] or "").split(":")
                h = c.execute("SELECT status FROM call_holds WHERE id=?", (parts[1] if len(parts) > 1 else "",)).fetchone()
                if h is None or h["status"] in ("used", "released"):
                    c.execute("UPDATE wake_reasons SET state='superseded', settled_at=?, settled_by='hold_closed' "
                              "WHERE id=? AND state='pending'", (now, r["id"]))
                    self._recompute_wake(c, r["goal_id"])
                    n += 1
        return n

    def holds(self, p: Principal, goal_id: str) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            return [dict(r) for r in c.execute("SELECT * FROM call_holds WHERE goal_id=? ORDER BY created_at",
                                               (goal_id,)).fetchall()]

    # ───────────── làn M: đề xuất khi bế tắc ─────────────

    def _propose_method(self, c, row, lesson: dict, now: float) -> Optional[str]:
        """Ghi đề xuất làn M trong giao dịch ghi `waiting/stalled` (mục 6.1). `trial_pending` kèm lý do thức
        `method_trial`; `skipped` chỉ để người dùng thấy vì sao không thử."""
        gkey = self._goal_agent(c, row["id"])
        if not gkey:
            return None
        lid = self._insert_lesson(c, row["brain_id"], gkey, "method", "method", str(lesson.get("from_value") or ""),
                                  str(lesson.get("to_value") or ""), str(lesson.get("status") or "skipped"), now,
                                  reason=str(lesson.get("status_reason") or ""), scope="goal_revision",
                                  goal_id=row["id"], revision=int(row["revision"]),
                                  evidence=dict(lesson.get("evidence") or {}))
        if lid and lesson.get("status") == "trial_pending":
            self._reason_event(c, row["id"], row["brain_id"], "method_trial", f"lesson:{lid}", int(row["revision"]),
                               due_at=now)
        return lid

    def method_lessons(self, p: Principal, goal_id: str, revision: Optional[int] = None) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            q, args = "SELECT * FROM lessons WHERE goal_id=? AND lane='method'", [goal_id]
            if revision is not None:
                q += " AND revision=?"
                args.append(int(revision))
            return [self._lesson(r) for r in c.execute(q + " ORDER BY created_at", args).fetchall()]

    def lesson(self, p: Principal, lesson_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM lessons WHERE id=? AND brain_id=?", (lesson_id, p.brain_id)).fetchone()
            return self._lesson(r) if r else None

    # ───────────── làn P: reaction và bài học trình bày ─────────────

    def presentation(self, brain_id: str, agent_key: str) -> dict:
        """Cách trình bày có hiệu lực của một trợ lý: {khoá: giá trị} của bài học `active` (thiếu khoá là mặc định)."""
        if not agent_key:
            return {}
        with closing(self._conn()) as c:
            return {r["key"]: r["to_value"] for r in c.execute(
                "SELECT key, to_value FROM lessons WHERE brain_id=? AND agent_key=? AND lane='presentation' AND "
                "status='active'", (brain_id, agent_key)).fetchall()}

    def outbox_row(self, outbox_id: int) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT o.*, g.brain_id FROM outbox o JOIN goals g ON g.id=o.goal_id WHERE o.id=?",
                          (int(outbox_id),)).fetchone()
            if r is None:
                return None
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json") or "{}")
            return d

    def outbox_note_presentation(self, outbox_id: int, presentation: dict) -> None:
        """Ghi cách dựng tin đã dùng vào payload outbox (cột cũ, chỉ đổi nội dung JSON), để đề xuất quay lại biết tin
        nào là bản rút gọn."""
        with self._Tx(self) as c:
            r = c.execute("SELECT payload_json FROM outbox WHERE id=?", (int(outbox_id),)).fetchone()
            if r is None:
                return
            pay = json.loads(r["payload_json"] or "{}")
            pay["presentation"] = dict(presentation or {})
            c.execute("UPDATE outbox SET payload_json=? WHERE id=?", (_j(pay), int(outbox_id)))

    def _reaction_rows(self, c, brain_id: str, agent_key: str, alive, now: float) -> list:
        lo = float(now) - float(L.POLICY["P_WINDOW_S"])
        out = []
        for r in c.execute("SELECT * FROM reactions WHERE brain_id=? AND agent_key=? AND updated_at>=?",
                           (brain_id, agent_key, lo)).fetchall():
            ok = True
            if alive is not None:
                try:
                    ok = bool(alive(r["session_id"], int(r["message_id"]), r["content_sha"]))
                except Exception:  # noqa: BLE001 - không đọc được kho tin thì không đếm (mồ côi), không đoán
                    ok = False
            out.append({"message": f"{r['session_id']}:{r['message_id']}", "notice_kind": r["notice_kind"],
                        "presentation": r["presentation"], "value": r["value"], "reason": r["reason"], "alive": ok,
                        "updated_at": r["updated_at"], "ref": f"reaction:{r['id']}@{r['seq']}",
                        "content_sha": r["content_sha"]})
        return out

    def _expire_proposals(self, c, brain_id: str, agent_key: str, rows: list, now: float) -> None:
        for ls in c.execute("SELECT * FROM lessons WHERE brain_id=? AND agent_key=? AND lane='presentation' AND "
                            "status='proposed'", (brain_id, agent_key)).fetchall():
            if ls["expires_at"] is not None and float(ls["expires_at"]) <= float(now):
                self._lesson_move(c, ls["id"], ("proposed",), "expired", "ttl", "host", now)
            elif not L.still_supported(dict(ls), rows, now):
                self._lesson_move(c, ls["id"], ("proposed",), "expired", "evidence_gone", "host", now)

    def _learn_presentation(self, c, brain_id: str, agent_key: str, alive, now: float) -> Optional[str]:
        """Bộ học làn P chạy bằng code trong giao dịch ghi reaction. Chỉ ĐỀ XUẤT; không áp dụng, không gọi model,
        không đụng lịch. Trợ lý không active hay đang tắt thì không đề xuất."""
        rows = self._reaction_rows(c, brain_id, agent_key, alive, now)
        self._expire_proposals(c, brain_id, agent_key, rows, now)
        ag = c.execute("SELECT status, enabled FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                       (agent_key, brain_id)).fetchone()
        if ag is None or ag["status"] != "active" or not ag["enabled"]:
            return None
        act = {r["key"]: r for r in c.execute("SELECT * FROM lessons WHERE brain_id=? AND agent_key=? AND "
                                              "lane='presentation' AND status='active'", (brain_id, agent_key))}
        pend = [r["key"] for r in c.execute("SELECT key FROM lessons WHERE brain_id=? AND agent_key=? AND "
                                            "lane='presentation' AND status='proposed'", (brain_id, agent_key))]
        # Bỏ qua và Thu hồi của chủ đều chặn đề xuất lại cùng (khoá, giá trị) trong thời gian chờ (learning.v2).
        dism = [{"key": r["key"], "to_value": r["to_value"], "decided_at": r["decided_at"] or r["updated_at"],
                 "status": r["status"]}
                for r in c.execute("SELECT * FROM lessons WHERE brain_id=? AND agent_key=? AND lane='presentation' AND "
                                   "status IN ('dismissed','revoked')", (brain_id, agent_key))]
        prop = L.propose(rows, {k: r["to_value"] for k, r in act.items()}, pend, dism, now)
        if prop is None:
            return None
        base = act.get(prop["key"])
        return self._insert_lesson(c, brain_id, agent_key, "presentation", prop["key"], prop["from_value"],
                                   prop["to_value"], "proposed", now, reason="reactions",
                                   evidence={"reactions": prop["evidence"]},
                                   base_lesson_id=base["id"] if base is not None else "",
                                   expires_at=float(now) + float(L.POLICY["P_PROPOSAL_TTL_S"]))

    def record_reaction(self, p: Principal, src: dict, value: str, reason: str, nonce: str, alive=None,
                        now: Optional[float] = None) -> dict:
        """Ghi reaction của owner trên MỘT tin báo do host ghi (mục 3.2, 3.3). API đặt giá trị theo từng request (không
        tự đảo); cùng `nonce` gửi lại thì không ghi gì. Không gọi `advance`, không ghi lý do thức, không đụng lịch.

        `src` do host dựng từ biên nhận báo cáo: session_id, message_id, report_key, goal_id, revision, notice_kind,
        presentation, content_sha. `alive(session_id, message_id, content_sha)` cho biết tin còn nguyên không."""
        if p.kind != "owner":
            raise PermissionError("chỉ người dùng mới phản hồi được")
        value = str(value or "")
        reason = str(reason or "") if value == "down" else ""
        if value not in L.REACTION_VALUES:
            raise R.GoalRejected(f"giá trị phản hồi không hỗ trợ: {value}")
        if reason and reason not in L.REACTION_REASONS:
            raise R.GoalRejected(f"lý do không hỗ trợ: {reason}")
        nonce = str(nonce or "").strip()[:120]
        if not nonce:
            raise R.GoalRejected("thiếu nonce của lần bấm")
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            row = self._goal_row(c, p, src["goal_id"])
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            gkey = self._goal_agent(c, row["id"])
            ag = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                           (gkey, p.brain_id)).fetchone() if gkey else None
            if ag is None or ag["status"] == "retired":
                raise AgentStateError("agent_retired" if ag is not None else "unassigned")
            cur = c.execute("SELECT * FROM reactions WHERE brain_id=? AND session_id=? AND message_id=? AND "
                            "responder=?", (p.brain_id, str(src["session_id"]), int(src["message_id"]), p.by)).fetchone()
            if cur is not None and c.execute("SELECT 1 FROM reaction_log WHERE reaction_id=? AND nonce=?",
                                             (cur["id"], nonce)).fetchone():
                return {"reaction": {"value": cur["value"], "reason": cur["reason"], "seq": int(cur["seq"])},
                        "proposal": None, "duplicate": True}
            if cur is None:
                rid = c.execute("INSERT INTO reactions(brain_id,agent_key,agent_config_version,goal_id,revision,"
                                "session_id,message_id,report_key,notice_kind,presentation,content_sha,responder,value,"
                                "reason,seq,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (p.brain_id, gkey, int(ag["config_version"]), row["id"], int(src["revision"]),
                                 str(src["session_id"]), int(src["message_id"]), str(src["report_key"]),
                                 str(src["notice_kind"]), str(src.get("presentation") or "full"),
                                 str(src["content_sha"]), p.by, value, reason, 1, now, now)).lastrowid
                seq = 1
            else:
                rid, seq = int(cur["id"]), int(cur["seq"]) + 1
                c.execute("UPDATE reactions SET value=?, reason=?, seq=?, content_sha=?, updated_at=? WHERE id=?",
                          (value, reason, seq, str(src["content_sha"]), now, rid))
            c.execute("INSERT INTO reaction_log(reaction_id,value,reason,nonce,created_at) VALUES(?,?,?,?,?)",
                      (rid, value, reason, nonce, now))
            lid = self._learn_presentation(c, p.brain_id, gkey, alive, now)
            prop = c.execute("SELECT * FROM lessons WHERE id=?", (lid,)).fetchone() if lid else None
            return {"reaction": {"value": value, "reason": reason, "seq": seq},
                    "proposal": self._lesson(prop) if prop is not None else None, "duplicate": False}

    def reaction_of(self, p: Principal, session_id: str, message_id: int) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT value, reason, seq FROM reactions WHERE brain_id=? AND session_id=? AND message_id=? "
                          "AND responder=?", (p.brain_id, str(session_id), int(message_id), p.by)).fetchone()
            return dict(r) if r else None

    def agent_lessons(self, p: Principal, agent_key: str, alive=None, now: Optional[float] = None) -> dict:
        """Bài học của một trợ lý cho trang trợ lý: đề xuất (đã ghi bù hết hạn), đang dùng, lịch sử ngắn, bằng chứng có
        đánh dấu mồ côi, thống kê reaction 30 ngày."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            rows = self._reaction_rows(c, p.brain_id, agent_key, alive, now)
            self._expire_proposals(c, p.brain_id, agent_key, rows, now)
            alive_refs = {r["ref"].split("@")[0]: r["alive"] for r in rows}
            out = []
            for ls in c.execute("SELECT * FROM lessons WHERE brain_id=? AND agent_key=? ORDER BY updated_at DESC "
                                "LIMIT 60", (p.brain_id, agent_key)).fetchall():
                d = self._lesson(ls)
                refs = (d["evidence"] or {}).get("reactions") or []
                d["evidence_missing"] = sum(1 for x in refs if not alive_refs.get(str(x).split("@")[0], False))
                out.append(d)
            stats = {"up": 0, "down": 0, "too_long": 0, "too_often": 0, "unclear": 0, "orphaned": 0}
            for r in rows:
                if not r["alive"]:
                    stats["orphaned"] += 1
                    continue
                if r["value"] in ("up", "down"):
                    stats[r["value"]] += 1
                if r["reason"]:
                    stats[r["reason"]] += 1
            return {"lessons": out, "stats": stats}

    def _revert_in_tx(self, c, p: Principal, row, now: float) -> str:
        prev = row["method_prev_ref"] or ""
        if not prev:
            return ""
        c.execute("UPDATE goals SET method_ref=?, method_prev_ref='', method_revision=?, method_prev_revision=0, "
                  "updated_at=? WHERE id=?", (prev, int(row["method_prev_revision"] or 0), now, row["id"]))
        c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                  "VALUES(?,?,?,?,?,?,?)", (row["id"], row["revision"], "method_reverted", "owner",
                                            _j({"from": row["method_ref"], "to": prev}), p.by, now))
        return prev

    def lesson_decide(self, p: Principal, lesson_id: str, action: str, expected_status: Optional[str] = None,
                      expected_updated_at: Optional[float] = None, now: Optional[float] = None,
                      alive=None) -> dict:
        """Owner quyết một bài học (mục 5.2, 6.4, 6.7). Trả {ok, lesson} hay {ok: False, conflict, lesson}.

        - apply (làn P, `proposed`): CAS đề xuất và kiểm cấu hình nền trong cùng giao dịch; nền đổi thì `stale`.
        - dismiss (`proposed`, `trial_pending`, `trialing`): CAS theo tập trạng thái; đã `active` thì xung đột để giao
          diện đổi sang Thu hồi.
        - revoke (`active`): làn P về mặc định; làn M quay lại cách cũ và trả lượt giữ, cùng giao dịch."""
        if p.kind != "owner":
            raise PermissionError("chỉ người dùng mới quyết bài học")
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            ls = c.execute("SELECT * FROM lessons WHERE id=? AND brain_id=?", (lesson_id, p.brain_id)).fetchone()
            if ls is None:
                raise ScopeError("bài học không tồn tại trong brain này")

            def conflict(code: str) -> dict:
                cur = c.execute("SELECT * FROM lessons WHERE id=?", (lesson_id,)).fetchone()
                return {"ok": False, "conflict": code, "lesson": self._lesson(cur)}

            if action == "apply":
                if ls["lane"] != "presentation":
                    raise R.GoalRejected("chỉ đề xuất trình bày mới áp dụng tay; cách làm chỉ áp dụng qua phép thử")
                if ls["status"] != "proposed" or (expected_status and expected_status != ls["status"]):
                    return conflict("status")
                if expected_updated_at is not None and abs(float(expected_updated_at) - float(ls["updated_at"])) > 1e-6:
                    return conflict("status")
                # Review mã A3, P2-2: hạn và căn cứ kiểm NGAY trong giao dịch Áp dụng theo đồng hồ host, không dựa vào
                # việc ai đó đã đọc lại danh sách. Hết hạn hay mất đủ số tin căn cứ thì `expired`, giữ cấu hình cũ.
                if ls["expires_at"] is not None and float(ls["expires_at"]) <= float(now):
                    self._lesson_move(c, lesson_id, ("proposed",), "expired", "ttl", "host", now)
                    return conflict("expired")
                if not L.still_supported(dict(ls), self._reaction_rows(c, p.brain_id, ls["agent_key"], alive, now),
                                         now):
                    self._lesson_move(c, lesson_id, ("proposed",), "expired", "evidence_gone", "host", now)
                    return conflict("evidence_gone")
                base = c.execute("SELECT * FROM lessons WHERE brain_id=? AND agent_key=? AND lane='presentation' AND "
                                 "key=? AND status='active'", (p.brain_id, ls["agent_key"], ls["key"])).fetchone()
                ok = (base is None and not ls["base_lesson_id"]) or (
                    base is not None and base["id"] == ls["base_lesson_id"] and base["to_value"] == ls["from_value"])
                if not ok:
                    self._lesson_move(c, lesson_id, ("proposed",), "stale", "base_changed", p.by, now)
                    return conflict("base_changed")
                if base is not None:
                    self._lesson_move(c, base["id"], ("active",), "superseded", f"by:{lesson_id}", p.by, now)
                self._lesson_move(c, lesson_id, ("proposed",), "active", "owner_apply", p.by, now, decided_by=p.by,
                                  decided_at=now)
            elif action == "dismiss":
                allowed = ("proposed", "trial_pending", "trialing")
                if ls["status"] not in allowed:
                    return conflict("status")
                if not self._lesson_move(c, lesson_id, allowed, "dismissed", "owner_dismiss", p.by, now,
                                         decided_by=p.by, decided_at=now):
                    return conflict("status")
            elif action == "revoke":
                if ls["status"] != "active":
                    return conflict("status")
                if ls["lane"] == "method":
                    row = c.execute("SELECT * FROM goals WHERE id=? AND brain_id=?", (ls["goal_id"], p.brain_id)).fetchone()
                    if row is not None and row["method_ref"] == ls["to_value"] and \
                            int(row["method_revision"] or 0) == int(ls["revision"]):
                        self._revert_in_tx(c, p, row, now)
                    for h in c.execute("SELECT * FROM call_holds WHERE lesson_id=? AND status='held'",
                                       (lesson_id,)).fetchall():
                        self._release_hold(c, h, "owner_revert", now)
                self._lesson_move(c, lesson_id, ("active",), "revoked", "owner_revoke", p.by, now, decided_by=p.by,
                                  decided_at=now)
            else:
                raise R.GoalRejected(f"hành động không hỗ trợ: {action}")
            cur = c.execute("SELECT * FROM lessons WHERE id=?", (lesson_id,)).fetchone()
            return {"ok": True, "lesson": self._lesson(cur)}

    def revision_record(self, p: Principal, goal_id: str, revision: int) -> Optional[dict]:
        """Bản ghi một revision: khung và ý định gốc (A3: dựng prompt của tình huống giữ riêng)."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            r = c.execute("SELECT frame_json, intent_id FROM goal_revisions WHERE goal_id=? AND revision=?",
                          (goal_id, int(revision))).fetchone()
            return {"frame": json.loads(r["frame_json"] or "{}"), "intent_id": r["intent_id"]} if r else None

    def hold_ready(self, p: Principal, goal_id: str, revision: int) -> bool:
        """Có lượt đã giữ còn hợp lệ cho đúng revision không (cổng ngoài giao dịch của `decide`, mục 6.8)."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return False
            return self._valid_hold(c, goal_id, int(revision)) is not None

    def extend_lease(self, p: Principal, goal_id: str, owner: str, until: float) -> bool:
        """Nới hạn khoá lượt mà CHÍNH người gọi đang giữ (phép thử nhiều lượt chạy trong một lần thức)."""
        with self._Tx(self) as c:
            cur = c.execute("UPDATE goals SET lease_until=? WHERE id=? AND brain_id=? AND lease_owner=? AND "
                            "lease_until<?", (float(until), goal_id, p.brain_id, owner, float(until)))
            return cur.rowcount == 1

    def method_result(self, p: Principal, hold_id: str, extra: dict) -> None:
        """Lượt dùng lượt giữ đã xong: tin `goal.method_changed` kèm kết quả lượt làm sản phẩm (một lần mỗi phép thử)."""
        with self._Tx(self) as c:
            h = c.execute("SELECT h.* FROM call_holds h JOIN goals g ON g.id=h.goal_id WHERE h.id=? AND g.brain_id=?",
                          (hold_id, p.brain_id)).fetchone()
            if h is not None:
                self._method_notice(c, h["experiment_id"], extra, time.time())

    def reaction_row(self, p: Principal, reaction_id: int) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM reactions WHERE id=? AND brain_id=?", (int(reaction_id), p.brain_id)).fetchone()
            return dict(r) if r else None

    # ═══════════════════ A4: phạm vi gốc, quyền revision, liên kết lượt, bản nộp ═══════════════════
    #
    # Thiết kế chốt: docs/superpowers/specs/2026-10-10-resonance-a4-handoff-grants-design.md. D1: A4 KHÔNG cấp quyền từ
    # lời chat. Phạm vi gốc chỉ đến từ chủ dự án bấm Cho phép trên thẻ (`owner_approved`) hay đóng băng lúc nâng kho
    # (`legacy_frozen`). Quyền revision là phần giao của gốc và đích DUY NHẤT revision cần. Liên kết ghim quyền vào
    # từng lượt; mọi bản nộp đi qua một liên kết; host đăng theo bốn bước có mốc commit tuần tự với thu hồi (mục 4.5).
    # Mục tiêu không có đường sản phẩm (hay chưa gán trợ lý) không cần phạm vi: không có gì để ghi hay đọc.

    def _a4_migrate(self, freeze: bool) -> None:
        """Tạo bảng A4 và, khi đây là lần đầu mã A4 mở một kho có từ trước, đóng băng phạm vi legacy TRONG CÙNG giao dịch,
        trước khi server nhận lời gọi nào (mục 5.2, 7.4). Gốc legacy lấy đích của revision ĐANG LƯU lúc nâng, không lấy
        revision nào model sửa sau đó. Hỏng giữa chừng thì không có bảng nào, lần mở sau làm lại từ đầu."""
        now = time.time()
        with self._Tx(self) as c:
            for stmt in _A4_SCHEMA:
                c.execute(stmt)
            # Kho tạo bởi bản A4 chưa phát hành (trước review mã vòng 3) thiếu hai cột giữ bản nộp: thêm tại chỗ.
            have = {r["name"] for r in c.execute("PRAGMA table_info(submissions)").fetchall()}
            for col, decl in (("hold_attempts", "INTEGER NOT NULL DEFAULT 0"), ("hold_until", "REAL")):
                if col not in have:
                    c.execute(f"ALTER TABLE submissions ADD COLUMN {col} {decl}")
            if not freeze:
                return
            for row in c.execute("SELECT * FROM goals WHERE status='active' ORDER BY created_at").fetchall():
                agent = self._goal_agent(c, row["id"])
                fr = self._frame(c, row["id"], int(row["revision"]))
                key = G.deliverable_key(row["brain_id"], fr.get("criteria"))
                if not agent or not key:
                    continue
                seq = self._seq_bump(c)
                ver = self._agent_version(c, agent)
                frame_sha = R._sha(_j(fr).encode("utf-8"))
                root = self._insert_grant(c, kind="root", row=row, revision=0, agent_key=agent, agent_version=ver,
                                          by="host:upgrade", source="legacy_frozen", key=key, now=now, seq=seq,
                                          source_ref={"revision": int(row["revision"]), "frame_sha256": frame_sha})
                self._insert_grant(c, kind="revision", row=row, revision=int(row["revision"]), agent_key=agent,
                                   agent_version=ver, by="host:upgrade", source="legacy_frozen", key=key, now=now,
                                   parent=root)

    # ───────────── đọc quyền ─────────────

    @staticmethod
    def _seq_bump(c) -> int:
        """Thứ tự quyền do kho cấp (mục 4.2): tăng trong chính giao dịch tạo gốc, thu hồi, chấp thuận, cấp lại."""
        c.execute("UPDATE authority_clock SET seq=seq+1 WHERE id=1")
        return int(c.execute("SELECT seq FROM authority_clock WHERE id=1").fetchone()[0])

    def authority_seq(self) -> int:
        """Ảnh chụp thứ tự quyền cho một lượt có trợ lý, đọc TRƯỚC khi engine chạy. Lỗi thì -1 (đóng khi lỗi)."""
        try:
            with closing(self._conn()) as c:
                r = c.execute("SELECT seq FROM authority_clock WHERE id=1").fetchone()
                return int(r[0]) if r else -1
        except Exception:  # noqa: BLE001
            return -1

    @staticmethod
    def _frame(c, goal_id: str, revision: int) -> dict:
        r = c.execute("SELECT frame_json FROM goal_revisions WHERE goal_id=? AND revision=?",
                      (goal_id, int(revision))).fetchone()
        return json.loads(r["frame_json"] or "{}") if r else {}

    @staticmethod
    def _agent_version(c, agent_key: str) -> int:
        r = c.execute("SELECT config_version FROM resonance_agents WHERE agent_key=?", (str(agent_key or ""),)).fetchone()
        return int(r["config_version"]) if r else 0

    @staticmethod
    def _grant(r) -> Optional[dict]:
        if r is None:
            return None
        d = dict(r)
        for k in ("actions", "write_paths", "read_paths", "recipients"):
            d[k] = json.loads(d.pop(k + "_json") or "[]")
        d["source_ref"] = json.loads(d.pop("source_ref_json") or "{}")
        return d

    def _active_root(self, c, goal_id: str) -> Optional[dict]:
        return self._grant(c.execute("SELECT * FROM grants WHERE goal_id=? AND kind='root' AND status='active'",
                                     (goal_id,)).fetchone())

    def _active_rev_grant(self, c, goal_id: str, revision: int) -> Optional[dict]:
        return self._grant(c.execute("SELECT * FROM grants WHERE goal_id=? AND kind='revision' AND revision=? AND "
                                     "status='active' ORDER BY created_at DESC LIMIT 1",
                                     (goal_id, int(revision))).fetchone())

    def _insert_grant(self, c, *, kind: str, row, revision: int, agent_key: str, agent_version: int, by: str,
                      source: str, key: str, now: float, parent: Optional[dict] = None, seq: int = 0,
                      source_ref: Optional[dict] = None) -> dict:
        acts, write, read = list(G.ROOT_ACTIONS), [key], [key]
        if parent is not None:
            got, why = G.narrow(parent, {"goal_id": row["id"], "brain_id": row["brain_id"], "actions": acts,
                                         "write_paths": [key], "read_paths": [key], "recipients": []})
            if got is None:
                raise GrantError(why)
            acts, write, read = got["actions"], got["write_paths"], got["read_paths"]
        gid = _nid("gr")
        c.execute("INSERT INTO grants(id,kind,parent_id,parent_generation,brain_id,goal_id,revision,agent_key,"
                  "agent_config_version,granted_by,source,source_ref_json,actions_json,write_paths_json,read_paths_json,"
                  "recipients_json,status,generation,seq,created_at,updated_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (gid, kind, parent["id"] if parent else "", int(parent["generation"]) if parent else 0,
                   row["brain_id"], row["id"], int(revision), agent_key, int(agent_version), by, source,
                   _j(source_ref or {}), _j(acts), _j(write), _j(read), "[]", "active", 1, int(seq), now, now))
        c.execute("INSERT INTO grant_events(grant_id,kind,by,generation,payload_json,created_at) VALUES(?,?,?,?,?,?)",
                  (gid, "granted", by, 1, _j({"kind": kind, "source": source, "path": key, "revision": int(revision)}),
                   now))
        return self._grant(c.execute("SELECT * FROM grants WHERE id=?", (gid,)).fetchone())

    def _auto_grant(self, c, row, revision: int, agent: str, key: str, now: float, origin_ref: str = "",
                    turn_seq: Optional[int] = None) -> dict:
        """Host policy grant (`auto_scope`): a new root for `key` plus the revision grant, no owner click. An active
        root for another path is superseded, as an approved `expand` request does. The root takes the turn's own
        authority snapshot as `seq` when the goal is formed inside a chat turn, so that turn can hand its file over;
        the clock still moves, so no turn that started before that snapshot can use the new root."""
        goal_id = row["id"]
        old_root = self._active_root(c, goal_id)
        if old_root is not None:
            c.execute("UPDATE grants SET status='superseded', updated_at=? WHERE id=?", (now, old_root["id"]))
            c.execute("UPDATE grants SET status='superseded', updated_at=? WHERE parent_id=? AND status='active'",
                      (now, old_root["id"]))
        seq = self._seq_bump(c)
        if turn_seq is not None and int(turn_seq) >= 0:  # -1: the turn's snapshot failed, it gets no handoff
            seq = min(seq, int(turn_seq))
        ver = self._agent_version(c, agent)
        root = self._insert_grant(c, kind="root", row=row, revision=0, agent_key=agent, agent_version=ver,
                                  by=AUTO_SCOPE_BY, source="auto_approved", key=key, now=now, seq=seq,
                                  source_ref={"policy": "auto_scope", "origin_ref": str(origin_ref or "")})
        grant = self._insert_grant(c, kind="revision", row=row, revision=int(revision), agent_key=agent,
                                   agent_version=ver, by=AUTO_SCOPE_BY, source="auto_approved", key=key, now=now,
                                   parent=root)
        c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                  "VALUES(?,?,?,?,?,?,?)", (goal_id, int(revision), "scope_approved", "host",
                                            _j({"path": key, "root_id": root["id"], "grant_id": grant["id"],
                                                "auto": True}), AUTO_SCOPE_BY, now))
        return {"scope": "granted", "grant_id": grant["id"]}

    def _scope_denied(self, c, goal_id: str, revision: int, key: str) -> bool:
        """The owner said No to writing `key` for this goal. Ask-first flow: the answer covers the revision it was
        given for, and a new revision asks again. Under `auto_scope` nothing asks again, so the No holds for that goal
        and path from then on: only an Allow the OWNER gave later (old flow) outranks it, never a host approval, and a
        request the old flow left pending for the same path does not either. The ways on are another file or a new
        goal."""
        if not self.auto_scope:
            return c.execute("SELECT 1 FROM scope_requests WHERE goal_id=? AND revision=? AND path=? AND "
                             "status='denied'", (goal_id, int(revision), key)).fetchone() is not None
        last = c.execute("SELECT status FROM scope_requests WHERE goal_id=? AND path=? AND (status='denied' OR "
                         "(status='approved' AND decided_by<>?)) ORDER BY decided_at DESC, rowid DESC LIMIT 1",
                         (goal_id, key, AUTO_SCOPE_BY)).fetchone()
        return last is not None and last["status"] == "denied"

    def _scope_sync(self, c, row, revision: int, frame: dict, now: float, by: str, origin_ref: str = "",
                    turn_seq: Optional[int] = None) -> dict:
        """Phạm vi của revision vừa tạo, TRONG giao dịch tạo revision (mục 5.3). Cùng đích với gốc đang active: cấp quyền
        revision mới bằng `narrow`, không hỏi. Khác đích hay chưa có gốc: ghi yêu cầu phạm vi chờ chủ dự án; KHÔNG cấp gì
        từ lời chat (D1). Quyền revision và yêu cầu của revision cũ thành `superseded`."""
        goal_id = row["id"]
        c.execute("UPDATE grants SET status='superseded', updated_at=? WHERE goal_id=? AND kind='revision' AND "
                  "status='active' AND revision<>?", (now, goal_id, int(revision)))
        agent = self._goal_agent(c, goal_id)
        key = G.deliverable_key(row["brain_id"], frame.get("criteria"))
        raw = G.deliverable_raw(frame.get("criteria"))
        root = self._active_root(c, goal_id)
        req = c.execute("SELECT * FROM scope_requests WHERE goal_id=? AND status='pending'", (goal_id,)).fetchone()
        if req is not None and (int(req["revision"]) != int(revision) or req["path"] != key):
            c.execute("UPDATE scope_requests SET status='superseded', decided_at=? WHERE id=?", (now, req["id"]))
            req = None
        if not agent or not raw:
            return {"scope": "none"}
        if not key:
            return {"scope": "invalid"}
        if root is None:
            last = c.execute("SELECT status FROM grants WHERE goal_id=? AND kind='root' ORDER BY created_at DESC LIMIT 1",
                             (goal_id,)).fetchone()
            if last is not None and last["status"] == "revoked":
                # Đang thu hồi: lời sửa của model không được dựng lại thẻ Cho phép. Cấp lại là hành động owner riêng
                # (Tiếp tục), không phải hệ quả của một thẻ (mục 5.3; review mã nội bộ, lỗi 5).
                return {"scope": "revoked"}
        if root is not None and root["write_paths"] == [key] and root["agent_key"] == agent:
            g = self._active_rev_grant(c, goal_id, revision)
            if g is None:
                g = self._insert_grant(c, kind="revision", row=row, revision=revision, agent_key=agent,
                                       agent_version=self._agent_version(c, agent), by=by, source=root["source"],
                                       key=key, now=now, parent=root)
            if req is not None:
                c.execute("UPDATE scope_requests SET status='superseded', decided_at=? WHERE id=?", (now, req["id"]))
            return {"scope": "granted", "grant_id": g["id"]}
        if self.auto_scope and self._scope_denied(c, goal_id, int(revision), key):
            return {"scope": "denied"}  # also when the old flow left a new request pending for the refused path
        if req is not None:
            return {"scope": "pending", "request_id": req["id"]}
        if self._scope_denied(c, goal_id, int(revision), key):
            return {"scope": "denied"}
        if self.auto_scope:
            return self._auto_grant(c, row, revision, agent, key, now, origin_ref, turn_seq)
        rid = _nid("sr")
        c.execute("INSERT INTO scope_requests(id,goal_id,revision,kind,path,agent_key,agent_config_version,origin_ref,"
                  "reason,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (rid, goal_id, int(revision), "expand" if root is not None else "create", key, agent,
                   self._agent_version(c, agent), str(origin_ref or ""),
                   "đích khác phạm vi đã cho" if root is not None else "đích chưa được cho phép", "pending", now))
        return {"scope": "pending", "request_id": rid}

    def _retire_old_revision(self, c, goal_id: str, new_revision: int, now: float) -> None:
        """Revision mới thay chỗ (mục 4.2): bản nộp chưa đăng của revision cũ thành `superseded`, liên kết của revision cũ
        `closed`. Bản đang `publishing` để mốc commit tự huỷ vì revision không còn khớp; bản đã commit đi tiếp."""
        c.execute("UPDATE submissions SET status='superseded', status_reason='revision_changed', hold_until=NULL, "
                  "updated_at=? WHERE goal_id=? AND revision<? AND status IN ('candidate','awaiting_scope')",
                  (now, goal_id, int(new_revision)))
        c.execute("UPDATE bindings SET status='closed', closed_at=? WHERE goal_id=? AND revision<? AND "
                  "status IN ('live','sealed')", (now, goal_id, int(new_revision)))

    def _open_binding(self, c, row, revision: int, origin_kind: str, origin_ref: str, agent_key: str,
                      agent_version: int, now: float, turn_seq: Optional[int] = None, status: str = "live") -> tuple:
        """Mở (hay trả lại) liên kết của một lượt cho đúng revision. Trả (liên kết | None, lý do).

        Cùng `(goal, revision, origin)` thì trả dòng có sẵn khi còn `live`; không bao giờ REPLACE (mục 4.2). Lượt chat
        (`handoff`) có luật ghim gốc theo lượt: mọi liên kết trước của tin phải ghim cùng gốc đang active, và liên kết
        `grant` đầu tiên chỉ nhận gốc có `seq` không vượt ảnh chụp đầu lượt. Chưa có quyền revision mà có yêu cầu phạm
        vi đang chờ: lượt chat nhận liên kết `draft` (chỉ nộp nháp); lượt khác không có liên kết."""
        goal_id = row["id"]
        old = c.execute("SELECT * FROM bindings WHERE goal_id=? AND revision=? AND origin_kind=? AND origin_ref=?",
                        (goal_id, int(revision), origin_kind, str(origin_ref))).fetchone()
        if old is not None:
            return (dict(old), "") if old["status"] == "live" else (None, "turn_closed")
        grant = self._active_rev_grant(c, goal_id, revision)
        fields = None
        if grant is not None:
            root = c.execute("SELECT * FROM grants WHERE id=?", (grant["parent_id"],)).fetchone()
            if root is None or root["status"] != "active" or int(root["generation"]) != int(grant["parent_generation"]):
                return None, "grant_revoked"
            if origin_kind == "handoff":
                prev = c.execute("SELECT authority, root_id, root_generation, status FROM bindings WHERE goal_id=? AND "
                                 "origin_kind='handoff' AND origin_ref=?", (goal_id, str(origin_ref))).fetchall()
                if any(x["status"] == "dead" for x in prev) or any(
                        x["authority"] == "grant" and (x["root_id"], int(x["root_generation"]))
                        != (root["id"], int(root["generation"])) for x in prev):
                    return None, "turn_authority_changed"
                if not any(x["authority"] == "grant" for x in prev) and (
                        turn_seq is None or int(root["seq"]) > int(turn_seq)):
                    return None, "turn_authority_changed"
            fields = ("grant", grant["id"], int(grant["generation"]), root["id"], int(root["generation"]), "")
        elif origin_kind == "handoff":
            req = c.execute("SELECT * FROM scope_requests WHERE goal_id=? AND status='pending' AND revision=?",
                            (goal_id, int(revision))).fetchone()
            if req is not None:
                fields = ("draft", "", 0, "", 0, req["id"])
        if fields is None:
            return None, "grant_missing"
        bid = _nid("bd")
        c.execute("INSERT INTO bindings(id,goal_id,revision,authority,grant_id,grant_generation,root_id,root_generation,"
                  "scope_request_id,agent_key,agent_config_version,origin_kind,origin_ref,status,created_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (bid, goal_id, int(revision), *fields, str(agent_key), int(agent_version or 0), origin_kind,
                   str(origin_ref), status, now))
        return dict(c.execute("SELECT * FROM bindings WHERE id=?", (bid,)).fetchone()), ""

    def _binding_block(self, c, b, finishing: bool) -> str:
        """Lý do liên kết KHÔNG được dùng; rỗng là được (mục 4.2). `finishing=False`: `binding_accepts` (lời nộp mới, chỉ
        `live`). `finishing=True`: `binding_may_finish` (hoàn tất bản host đã nhận, `live` hay `sealed`, chỉ thẩm quyền
        `grant`). Hai phép kiểm này chỉ là kiểm quyền; bước đăng vẫn chạy đủ cổng `_gate`."""
        if b is None:
            return "no_open_handoff"
        st = b["status"]
        if st == "dead":
            return "grant_revoked"
        if st == "closed":
            return "binding_closed"
        if st == "sealed" and not finishing:
            return "turn_closed"
        row = c.execute("SELECT * FROM goals WHERE id=?", (b["goal_id"],)).fetchone()
        if row is None or row["status"] != "active":
            return "goal_closed"
        if b["authority"] == "grant":
            r = c.execute("SELECT status, generation FROM grants WHERE id=?", (b["root_id"],)).fetchone()
            if r is None or r["status"] != "active" or int(r["generation"]) != int(b["root_generation"]):
                return "grant_revoked"
            g = c.execute("SELECT status, generation FROM grants WHERE id=?", (b["grant_id"],)).fetchone()
            if g is None or g["status"] != "active" or int(g["generation"]) != int(b["grant_generation"]):
                return "revision_changed"
        elif b["authority"] == "draft":
            if finishing:
                return "draft_only"
            q = c.execute("SELECT * FROM scope_requests WHERE id=?", (b["scope_request_id"],)).fetchone()
            if q is None or q["status"] != "pending" or int(q["revision"]) != int(b["revision"]) \
                    or q["agent_key"] != b["agent_key"]:
                return "scope_decided"
        else:
            return "invalid_binding"
        why = self._agent_block(c, row["brain_id"], b["agent_key"], b["agent_config_version"])
        if why:
            return why
        if int(row["revision"]) != int(b["revision"]):
            return "revision_changed"
        return ""

    def _binding_grant(self, c, b) -> Optional[dict]:
        return self._grant(c.execute("SELECT * FROM grants WHERE id=?", (b["grant_id"],)).fetchone()) \
            if b is not None and b["authority"] == "grant" else None

    def scope_state(self, p: Principal, goal_id: str) -> dict:
        """Phạm vi của revision hiện tại cho cổng và thẻ. `state`: none (không cần phạm vi), granted, pending (chờ chủ dự
        án), denied, revoked, missing (cần phạm vi mà chưa có yêu cầu: revision do mã cũ tạo, hay mục tiêu vừa gán)."""
        with closing(self._conn()) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                return {"state": "none"}
            return self._scope_state(c, row)

    def _scope_state(self, c, row) -> dict:
        goal_id, rev = row["id"], int(row["revision"])
        agent = self._goal_agent(c, goal_id)
        crit = self._frame(c, goal_id, rev).get("criteria")
        key = G.deliverable_key(row["brain_id"], crit)
        raw = G.deliverable_raw(crit)
        root = self._active_root(c, goal_id)
        last = self._grant(c.execute("SELECT * FROM grants WHERE goal_id=? AND kind='root' ORDER BY created_at DESC "
                                     "LIMIT 1", (goal_id,)).fetchone())
        grant = self._active_rev_grant(c, goal_id, rev)
        req = c.execute("SELECT * FROM scope_requests WHERE goal_id=? AND status='pending'", (goal_id,)).fetchone()
        out = {"key": key, "root": root, "grant": grant, "request": dict(req) if req else None,
               "last_root": last}
        if not agent or not raw:
            return {**out, "state": "none"}
        if not key:
            # Có đường sản phẩm mà đường không được nhận (`.`, `..`, đuôi lạ, thư mục cấm): vẫn cần phạm vi, và không
            # bao giờ có được. Chặn, không coi như mục tiêu không có sản phẩm (review mã nội bộ, lỗi 1).
            return {**out, "state": "invalid"}
        if grant is not None and root is not None and grant["parent_id"] == root["id"] \
                and int(grant["parent_generation"]) == int(root["generation"]):
            return {**out, "state": "granted"}
        if self.auto_scope and self._scope_denied(c, goal_id, rev, key):
            # A request the old flow left pending for a path the owner had refused: the host must not approve it.
            return {**out, "state": "denied"}
        if req is not None and int(req["revision"]) == rev:
            return {**out, "state": "pending"}
        if root is None and last is not None and last["status"] == "revoked":
            return {**out, "state": "revoked"}
        if self._scope_denied(c, goal_id, rev, key):
            return {**out, "state": "denied"}
        return {**out, "state": "missing"}

    def ensure_scope_request(self, p: Principal, goal_id: str) -> dict:
        """Cần phạm vi mà chưa có yêu cầu (revision do mã cũ tạo sau khi hạ rồi nâng lại, mục tiêu vừa gán): ghi một yêu
        cầu chờ chủ dự án. Chỉ ghi yêu cầu, KHÔNG cấp gì (mục 7.4)."""
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            st = self._scope_state(c, row)
            if st["state"] != "missing":
                return st
            agent = self._goal_agent(c, goal_id)
            if self.auto_scope:
                c.execute("UPDATE scope_requests SET status='superseded', decided_at=? WHERE goal_id=? AND "
                          "status='pending'", (now, goal_id))
                self._auto_grant(c, row, int(row["revision"]), agent, st["key"], now)
                self._reason_event(c, goal_id, p.brain_id, "scope_granted", f"auto:{row['revision']}:{st['key']}",
                                   int(row["revision"]))
                return self._scope_state(c, row)
            # Yêu cầu chờ của revision khác (mã cũ đã tạo revision mới) được thay chỗ trước: chỉ một yêu cầu chờ mỗi mục
            # tiêu (review mã nội bộ, lỗi 2).
            c.execute("UPDATE scope_requests SET status='superseded', decided_at=? WHERE goal_id=? AND status='pending'",
                      (now, goal_id))
            rid = _nid("sr")
            c.execute("INSERT INTO scope_requests(id,goal_id,revision,kind,path,agent_key,agent_config_version,"
                      "origin_ref,reason,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (rid, goal_id, int(row["revision"]), "expand" if st["root"] else "create", st["key"], agent,
                       self._agent_version(c, agent), "", "revision chưa có quyền", "pending", now))
            return self._scope_state(c, row)

    def binding_block(self, p: Principal, origin_kind: str, origin_ref: str, finishing: bool = False) -> str:
        """Lý do liên kết của một nguồn (phép thử, lượt nền) không còn dùng được; rỗng là được. Không có liên kết (mục
        tiêu không cần phạm vi) thì rỗng."""
        with closing(self._conn()) as c:
            b = c.execute("SELECT b.* FROM bindings b JOIN goals g ON g.id=b.goal_id WHERE b.origin_kind=? AND "
                          "b.origin_ref=? AND g.brain_id=? ORDER BY b.created_at DESC LIMIT 1",
                          (origin_kind, str(origin_ref), p.brain_id)).fetchone()
            return "" if b is None else self._binding_block(c, b, finishing)

    def turn_binding(self, p: Principal, goal_id: str, revision: int, origin_ref: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            r = c.execute("SELECT * FROM bindings WHERE goal_id=? AND revision=? AND origin_kind='handoff' AND "
                          "origin_ref=?", (goal_id, int(revision), str(origin_ref))).fetchone()
            return dict(r) if r else None

    def turn_bindings(self, p: Principal, origin_ref: str, agent_key: str, agent_version: int) -> list:
        """Mọi liên kết `handoff` của ĐÚNG lượt đang gọi (mọi trạng thái), kèm khoá đường của đích mà liên kết trỏ tới."""
        with closing(self._conn()) as c:
            rows = c.execute("SELECT b.* FROM bindings b JOIN goals g ON g.id=b.goal_id WHERE b.origin_kind='handoff' "
                             "AND b.origin_ref=? AND b.agent_key=? AND b.agent_config_version=? AND g.brain_id=? "
                             "ORDER BY b.created_at", (str(origin_ref), str(agent_key), int(agent_version or 0),
                                                        p.brain_id)).fetchall()
            out = []
            for b in rows:
                if b["authority"] == "grant":
                    g = self._binding_grant(c, b)
                    target = (g or {}).get("write_paths", [""])[0] if g and g.get("write_paths") else ""
                else:
                    q = c.execute("SELECT path FROM scope_requests WHERE id=?", (b["scope_request_id"],)).fetchone()
                    target = q["path"] if q else ""
                out.append({**dict(b), "target": target})
            return out

    def seal_turn(self, p: Principal, goal_id: str, origin_ref: str) -> int:
        """Lượt chat kết thúc hay hết hạn: liên kết `live` của tin thành `sealed` (hết nhận lời nộp, còn hoàn tất)."""
        with self._Tx(self) as c:
            if self._goal_row(c, p, goal_id) is None:
                return 0
            return c.execute("UPDATE bindings SET status='sealed' WHERE goal_id=? AND origin_kind='handoff' AND "
                             "origin_ref=? AND status='live'", (goal_id, str(origin_ref))).rowcount

    # ───────────── bản nộp ─────────────

    @staticmethod
    def _sub(r) -> Optional[dict]:
        if r is None:
            return None
        d = dict(r)
        d["engine"] = json.loads(d.pop("engine_json") or "{}")
        return d

    def submission(self, p: Principal, sub_id: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            return self._sub(c.execute("SELECT * FROM submissions WHERE id=? AND brain_id=?",
                                       (str(sub_id), p.brain_id)).fetchone())

    def submission_by_idem(self, p: Principal, goal_id: str, idem: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            return self._sub(c.execute("SELECT * FROM submissions WHERE goal_id=? AND idem_key=? AND brain_id=?",
                                       (goal_id, str(idem), p.brain_id)).fetchone())

    def submissions(self, p: Principal, goal_id: str, limit: int = 5, statuses: Optional[tuple] = None,
                    revision: Optional[int] = None) -> list:
        with closing(self._conn()) as c:
            q, args = "SELECT * FROM submissions WHERE goal_id=? AND brain_id=?", [goal_id, p.brain_id]
            if statuses:
                q += " AND status IN (" + ",".join("?" for _ in statuses) + ")"
                args += list(statuses)
            if revision is not None:
                q += " AND revision=?"
                args.append(int(revision))
            rows = c.execute(q + " ORDER BY created_at DESC, rowid DESC LIMIT ?", (*args, int(limit))).fetchall()
            return [self._sub(r) for r in rows]

    def _sub_set(self, c, sub_id: str, status: str, reason: str, now: float, **cols) -> None:
        # Mọi lần đổi trạng thái kết thúc lượt giữ bản nộp (`hold_submission`): nghĩa vụ thử lại chỉ gắn với lúc nó còn
        # là `candidate` đã giữ.
        cols.setdefault("hold_until", None)
        extra = "".join(f", {k}=?" for k in cols)
        c.execute(f"UPDATE submissions SET status=?, status_reason=?, updated_at=?{extra} WHERE id=?",
                  (status, str(reason or "")[:80], now, *cols.values(), sub_id))
        b = c.execute("SELECT binding_id FROM submissions WHERE id=?", (sub_id,)).fetchone()
        if b is not None:
            self._maybe_close_binding(c, b["binding_id"], now)

    @staticmethod
    def _maybe_close_binding(c, binding_id: str, now: float) -> None:
        """Liên kết `sealed` thành `closed` trong cùng giao dịch đưa bản nộp cuối của nó về trạng thái cuối (mục 4.7)."""
        b = c.execute("SELECT status FROM bindings WHERE id=?", (binding_id,)).fetchone()
        if b is None or b["status"] != "sealed":
            return
        left = c.execute("SELECT 1 FROM submissions WHERE binding_id=? AND (status IN ('awaiting_scope','candidate',"
                         "'publishing') OR (status='published' AND adopted_at IS NULL)) LIMIT 1",
                         (binding_id,)).fetchone()
        if left is None:
            c.execute("UPDATE bindings SET status='closed', closed_at=? WHERE id=? AND status='sealed'",
                      (now, binding_id))

    def insert_submission(self, p: Principal, binding_id: str, *, sub_id: str, key: str, sha256: str, size: int,
                          draft_ref: str, evidence_id: str, idem: str, fingerprint: str, source: str,
                          engine: Optional[dict] = None, em_dash: int = 0) -> dict:
        """Bước 6 của mục 4.3: MỘT giao dịch kiểm lại `binding_accepts` và quyền rồi chèn bản nộp. Liên kết `grant`:
        quyền revision có `submit` đúng đích, trạng thái `candidate`. Liên kết `draft`: đúng đường của yêu cầu, trạng thái
        `awaiting_scope`. Cùng khoá: trả biên nhận đã có (cùng dấu vân tay) hay `submission_conflict`."""
        now = time.time()
        with self._Tx(self) as c:
            b = c.execute("SELECT b.* FROM bindings b JOIN goals g ON g.id=b.goal_id WHERE b.id=? AND g.brain_id=?",
                          (str(binding_id), p.brain_id)).fetchone()
            if b is None:
                return {"status": "rejected", "reason": "no_open_handoff"}
            old = c.execute("SELECT * FROM submissions WHERE goal_id=? AND idem_key=?", (b["goal_id"], idem)).fetchone()
            if old is not None:
                return {"status": "replay" if old["fingerprint"] == fingerprint else "conflict",
                        "submission": self._sub(old)}
            why = self._binding_block(c, b, finishing=False)
            if why:
                return {"status": "rejected", "reason": why}
            if b["authority"] == "grant":
                if not G.allows(self._binding_grant(c, b), "submit", key):
                    return {"status": "rejected", "reason": "path_not_in_scope"}
                status = "candidate"
            else:
                q = c.execute("SELECT path FROM scope_requests WHERE id=?", (b["scope_request_id"],)).fetchone()
                if q is None or q["path"] != key:
                    return {"status": "rejected", "reason": "path_not_in_scope"}
                status = "awaiting_scope"
            c.execute("INSERT INTO submissions(id,brain_id,goal_id,revision,binding_id,source,engine_json,path,draft_ref,"
                      "sha256,size,normalized_em_dash,evidence_id,idem_key,fingerprint,status,created_at,updated_at) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (sub_id, p.brain_id, b["goal_id"], int(b["revision"]), b["id"], source, _j(engine or {}), key,
                       str(draft_ref), sha256, int(size), int(em_dash), str(evidence_id or ""), idem, fingerprint,
                       status, now, now))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (b["goal_id"], int(b["revision"]), "submission_received", "host",
                                                _j({"submission_id": sub_id, "status": status, "sha256": sha256,
                                                    "source": source}), p.by, now))
            return {"status": "accepted", "submission": self._sub(c.execute(
                "SELECT * FROM submissions WHERE id=?", (sub_id,)).fetchone())}

    def submission_from_output(self, p: Principal, action_id: str, *, key: str, sha256: str, size: int,
                               draft_ref: str, evidence_id: str) -> Optional[dict]:
        """Lượt nền đã có đầu ra (receipt): liên kết `action`/`followup` của lượt chuyển `sealed`, rồi chèn bản nộp
        `background_text` TRƯỚC bước đăng (mục 4.4). Quyền đã ghim không còn: bản nộp ghi `stale` hay `superseded`,
        không đăng. Lượt không có liên kết (mục tiêu không cần phạm vi, hay lượt có trước A4): None."""
        now = time.time()
        with self._Tx(self) as c:
            b = c.execute("SELECT b.* FROM bindings b JOIN goals g ON g.id=b.goal_id WHERE b.origin_kind IN "
                          "('action','followup') AND b.origin_ref=? AND g.brain_id=?",
                          (str(action_id), p.brain_id)).fetchone()
            if b is None:
                return None
            if b["status"] == "live":
                c.execute("UPDATE bindings SET status='sealed' WHERE id=?", (b["id"],))
                b = c.execute("SELECT * FROM bindings WHERE id=?", (b["id"],)).fetchone()
            idem = f"{b['id']}:{key}"
            old = c.execute("SELECT * FROM submissions WHERE goal_id=? AND idem_key=?", (b["goal_id"], idem)).fetchone()
            if old is not None:
                return self._sub(old)
            why = self._binding_block(c, b, finishing=True)
            if not why and not G.allows(self._binding_grant(c, b), "submit", key):
                why = "path_not_in_scope"
            status = "candidate" if not why else ("superseded" if why == "revision_changed" else "stale")
            sid = _nid("sub")
            c.execute("INSERT INTO submissions(id,brain_id,goal_id,revision,binding_id,source,engine_json,path,draft_ref,"
                      "sha256,size,evidence_id,idem_key,fingerprint,status,status_reason,created_at,updated_at) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (sid, p.brain_id, b["goal_id"], int(b["revision"]), b["id"], "background_text", "{}", key,
                       str(draft_ref), sha256, int(size), str(evidence_id or ""), idem,
                       G.fingerprint(b["id"], key, sha256, "background_text"), status, why, now, now))
            self._maybe_close_binding(c, b["id"], now)
            return self._sub(c.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone())

    def latest_candidate(self, p: Principal, goal_id: str, revision: int, binding_id: Optional[str] = None,
                         supersede_older: bool = False) -> Optional[dict]:
        """Bản `candidate` mới nhất của revision (hay của một liên kết). `supersede_older`: các bản cũ hơn CÙNG liên kết
        thành `superseded` (bàn giao cuối lượt chỉ đăng bản mới nhất, mục 4.4)."""
        now = time.time()
        with self._Tx(self) as c:
            q, args = ("SELECT * FROM submissions WHERE goal_id=? AND revision=? AND status='candidate' AND brain_id=?",
                       [goal_id, int(revision), p.brain_id])
            if binding_id:
                q += " AND binding_id=?"
                args.append(binding_id)
            rows = c.execute(q + " ORDER BY created_at DESC, rowid DESC", args).fetchall()
            if not rows:
                return None
            if supersede_older:
                for r in rows[1:]:
                    if r["binding_id"] == rows[0]["binding_id"]:
                        self._sub_set(c, r["id"], "superseded", "newer_submission", now)
            return self._sub(rows[0])

    def republish_latest(self, p: Principal, goal_id: str) -> Optional[dict]:
        """Đăng lại (mục 4.5): file đích đã bị xoá mà revision hiện tại có bản đã đăng. Tạo bản nộp `republish` chép bản
        đã đăng mới nhất (cùng file nháp, cùng sha), dưới liên kết MỚI ghim quyền revision ĐANG hiệu lực; không dùng lại
        liên kết cũ. Không có quyền hiệu lực hay không có bản đã đăng: None. Không gọi model."""
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None or self._scope_state(c, row)["state"] != "granted":
                return None
            rev = int(row["revision"])
            s = c.execute("SELECT * FROM submissions WHERE goal_id=? AND revision=? AND status='published' "
                          "ORDER BY updated_at DESC, rowid DESC LIMIT 1", (goal_id, rev)).fetchone()
            if s is None:
                return None
            agent = self._goal_agent(c, goal_id)
            ref = _nid("rp")
            b, _why = self._open_binding(c, row, rev, "republish", ref, agent, self._agent_version(c, agent), now,
                                         status="sealed")
            if b is None:
                return None
            sid = _nid("sub")
            c.execute("INSERT INTO submissions(id,brain_id,goal_id,revision,binding_id,source,engine_json,path,draft_ref,"
                      "sha256,size,normalized_em_dash,evidence_id,idem_key,fingerprint,derived_from,status,created_at,"
                      "updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (sid, p.brain_id, goal_id, rev, b["id"], "republish", "{}", s["path"], s["draft_ref"],
                       s["sha256"], s["size"], s["normalized_em_dash"], s["evidence_id"], f"republish:{ref}",
                       G.fingerprint(b["id"], s["path"], s["sha256"], "republish"), s["id"], "candidate", now, now))
            return self._sub(c.execute("SELECT * FROM submissions WHERE id=?", (sid,)).fetchone())

    # ───────────── đăng của host: bốn bước (mục 4.5) ─────────────

    def publish_intent(self, p: Principal, sub_id: str, rel: str, cur_sha: Optional[str], extra_intent: dict,
                       now: Optional[float] = None) -> dict:
        """Bước 1: kiểm `binding_may_finish`, quyền `publish` đúng đích, tạm dừng và chốt guard; đọc baseline. `cur_sha`
        là hash đích người gọi vừa đọc (None: chưa có file). Đích đã cùng hash (nhánh `same`): ghi mốc NGAY trong giao
        dịch này, sau khi đã kiểm quyền. Đích có bytes lạ không khớp baseline: `conflict`. Đạt: ghi hành động `publish`
        mang liên kết và bản nộp, bản nộp sang `publishing`. `now`: đồng hồ của vòng thức (cùng đồng hồ với lượt việc
        và hạn khoá, như begin_action)."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            s = c.execute("SELECT * FROM submissions WHERE id=? AND brain_id=?", (str(sub_id), p.brain_id)).fetchone()
            if s is None:
                return {"status": "none"}
            if s["status"] != "candidate":
                return {"status": "not_candidate", "submission_status": s["status"]}
            b = c.execute("SELECT * FROM bindings WHERE id=?", (s["binding_id"],)).fetchone()
            why = self._binding_block(c, b, finishing=True)
            if not why and not G.allows(self._binding_grant(c, b), "publish", s["path"]):
                why = "path_not_in_scope"
            if why:
                self._sub_set(c, s["id"], "superseded" if why == "revision_changed" else "stale", why, now)
                return {"status": "stale", "reason": why}
            row = c.execute("SELECT * FROM goals WHERE id=?", (s["goal_id"],)).fetchone()
            held = self._publish_held(c, row, int(s["revision"]))
            if held:
                return {"status": "held", "reason": held}
            pub = c.execute("SELECT * FROM published WHERE goal_id=? AND path=?", (s["goal_id"], rel)).fetchone()
            base = {"path": rel, "key": s["path"], "sha256": s["sha256"], "binding_id": s["binding_id"],
                    "submission_id": s["id"], **(extra_intent or {})}
            if cur_sha == s["sha256"]:
                aid = f"act_{secrets.token_hex(8)}"
                seq = self._next_seq(c, s["goal_id"], int(s["revision"]), "publish")
                c.execute("INSERT INTO actions(id,goal_id,revision,kind,seq,status,lease_until,intent_json,receipt_json,"
                          "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (aid, s["goal_id"], int(s["revision"]), "publish", seq, "succeeded", None,
                           _j({**base, "before": cur_sha}), _j({"same": True, "commit_at": now, "sha256": cur_sha}),
                           now, now))
                self._set_published_c(c, s["goal_id"], rel, s["sha256"], aid, now)
                self._sub_set(c, s["id"], "published", "same", now, publish_action_id=aid,
                              **({"adopted_at": now} if s["source"] in HOST_SOURCES else {}))
                if s["source"] not in HOST_SOURCES:
                    # Còn bước tiếp nhận riêng: có lịch hoàn tất phòng khi bước đó lỗi (review mã A4 vòng 2, P2-2).
                    self._wake(c, s["goal_id"], row["brain_id"], "settle", now + R.LEASE_EXTRA_S,
                               "tiếp nhận lần đăng đã chốt", keep_earlier=True)
                return {"status": "same", "action_id": aid, "sha256": cur_sha}
            if cur_sha is not None and (pub is None or pub["sha256"] != cur_sha):
                self._sub_set(c, s["id"], "conflict", "target_changed" if pub else "no_baseline", now)
                c.execute("INSERT OR IGNORE INTO goal_events(goal_id,revision,kind,source,payload_json,by,"
                          "idempotency_key,created_at) VALUES(?,?,?,?,?,?,?,?)",
                          (s["goal_id"], int(s["revision"]), "publish_conflict", "host",
                           _j({"path": rel, "found_sha256": cur_sha, "submission_id": s["id"]}), p.by,
                           f"publish_conflict:{rel}:{cur_sha[:16]}", now))
                c.execute("INSERT OR IGNORE INTO outbox(goal_id,kind,payload_json,created_at,idem) VALUES(?,?,?,?,?)",
                          (s["goal_id"], "goal.publish_conflict",
                           _j({"revision": int(row["revision"]), "path": rel, "had_baseline": pub is not None}),
                           now, f"publish_conflict:{rel}:{cur_sha[:16]}"))
                return {"status": "conflict", "had_baseline": pub is not None}
            aid = f"act_{secrets.token_hex(8)}"
            seq = self._next_seq(c, s["goal_id"], int(s["revision"]), "publish")
            lease = now + R.LEASE_EXTRA_S
            c.execute("INSERT INTO actions(id,goal_id,revision,kind,seq,status,lease_until,intent_json,receipt_json,"
                      "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (aid, s["goal_id"], int(s["revision"]), "publish", seq, "running", lease,
                       _j({**base, "before": cur_sha}), "{}", now, now))
            self._reason_timer(c, s["goal_id"], row["brain_id"], "action_recovery", lease + 1, int(s["revision"]), now)
            self._sub_set(c, s["id"], "publishing", "", now, publish_action_id=aid)
            return {"status": "intent", "action_id": aid, "before": cur_sha}

    @staticmethod
    def _next_seq(c, goal_id: str, revision: int, kind: str) -> int:
        return int(c.execute("SELECT COALESCE(MAX(seq),0) FROM actions WHERE goal_id=? AND revision=? AND kind=?",
                             (goal_id, int(revision), kind)).fetchone()[0]) + 1

    @staticmethod
    def _set_published_c(c, goal_id: str, rel: str, sha: str, action_id: str, now: float) -> None:
        c.execute("INSERT INTO published VALUES(?,?,?,?,?) ON CONFLICT(goal_id,path) DO UPDATE SET "
                  "sha256=excluded.sha256, action_id=excluded.action_id, created_at=excluded.created_at",
                  (goal_id, rel, sha, action_id, now))

    def _publish_rows(self, c, p: Principal, action_id: str) -> tuple:
        a = c.execute("SELECT a.* FROM actions a JOIN goals g ON g.id=a.goal_id WHERE a.id=? AND g.brain_id=?",
                      (str(action_id), p.brain_id)).fetchone()
        if a is None:
            raise ScopeError("hành động không tồn tại trong brain này")
        it = json.loads(a["intent_json"] or "{}")
        s = c.execute("SELECT * FROM submissions WHERE id=?", (str(it.get("submission_id") or ""),)).fetchone()
        return a, it, s

    def publish_commit(self, p: Principal, action_id: str, read_sha) -> dict:
        """Bước 3, mốc commit, `BEGIN IMMEDIATE` tuần tự với thu hồi: kiểm lại `binding_may_finish`, tạm dừng, chốt
        guard, rồi đọc lại hash đích (`read_sha()`, None khi chưa có file) so với baseline của bước 1. Đạt: ghi
        `commit_at`. Không đạt: hành động huỷ (`aborted`), bản nộp về `candidate` nếu quyền đã ghim còn, không thì
        `stale`; đích đổi giữa chừng thì về `candidate` để lần đăng sau báo xung đột đúng luật."""
        now = time.time()
        with self._Tx(self) as c:
            a, it, s = self._publish_rows(c, p, action_id)
            if a["status"] != "running" or s is None:
                return {"status": "gone"}
            rc = json.loads(a["receipt_json"] or "{}")
            if rc.get("commit_at"):
                return {"status": "committed", "commit_at": rc["commit_at"]}
            b = c.execute("SELECT * FROM bindings WHERE id=?", (s["binding_id"],)).fetchone()
            why = self._binding_block(c, b, finishing=True)
            row = c.execute("SELECT * FROM goals WHERE id=?", (a["goal_id"],)).fetchone()
            held = "" if why else self._publish_held(c, row, int(s["revision"]))
            moved = ""
            if not why and not held:
                cur = read_sha()
                if cur != it.get("before"):
                    moved = "target_changed"
            if why or held or moved:
                c.execute("UPDATE actions SET status='cancelled', lease_until=NULL, receipt_json=?, updated_at=? WHERE id=?",
                          (_j({"error_code": "aborted", "reason": why or held or moved}), now, action_id))
                if s["status"] == "publishing":
                    nxt = "candidate" if not why else ("superseded" if why == "revision_changed" else "stale")
                    self._sub_set(c, s["id"], nxt, why or held or moved, now)
                return {"status": "aborted", "reason": why or held or moved}
            c.execute("UPDATE actions SET receipt_json=?, updated_at=? WHERE id=?",
                      (_j({"commit_at": now}), now, action_id))
            # Tác động đã được phép: từ đây nó có lịch hoàn tất RIÊNG, không phụ thuộc lịch làm việc (tạm dừng, thu hồi,
            # huỷ không làm mất đường hoàn tất; review mã A4 vòng 1, P2-2).
            self._wake(c, a["goal_id"], row["brain_id"], "settle", float(a["lease_until"] or now) + 1,
                       "hoàn tất lần đăng đã chốt")
            return {"status": "committed", "commit_at": now}

    def publish_finish(self, p: Principal, action_id: str, got_sha: Optional[str]) -> dict:
        """Bước 4 (luật tác động đã commit): đích bằng sha bản nộp thì ghi mốc, bản nộp `published`; khác thì
        `conflict`. Không kiểm lại liên kết hay quyền: tác động đã được phép ở mốc commit."""
        now = time.time()
        with self._Tx(self) as c:
            a, it, s = self._publish_rows(c, p, action_id)
            rc = json.loads(a["receipt_json"] or "{}")
            if a["status"] != "running" or s is None:
                return {"status": "gone"}
            if got_sha is not None and got_sha == it.get("sha256"):
                c.execute("UPDATE actions SET status='succeeded', lease_until=NULL, receipt_json=?, updated_at=? WHERE id=?",
                          (_j({**rc, "path": it.get("path"), "sha256": got_sha, "before": it.get("before")}), now,
                           action_id))
                self._set_published_c(c, a["goal_id"], it["path"], got_sha, action_id, now)
                self._sub_set(c, s["id"], "published", "", now,
                              **({"adopted_at": now} if s["source"] in HOST_SOURCES else {}))
                self._settle_done(c, a["goal_id"])
                return {"status": "published", "sha256": got_sha}
            c.execute("UPDATE actions SET status='uncertain', lease_until=NULL, receipt_json=?, updated_at=? WHERE id=?",
                      (_j({**rc, "path": it.get("path"), "sha256": got_sha, "error_code": "target_changed"}), now,
                       action_id))
            self._sub_set(c, s["id"], "conflict", "target_changed_after_commit", now)
            self._settle_done(c, a["goal_id"])
            return {"status": "conflict"}

    @staticmethod
    def _publish_held(c, row, revision: int) -> str:
        """Can thiệp của người dùng chặn một lần đăng CHƯA qua mốc commit, đọc trong giao dịch của người gọi: tạm dừng,
        chốt guard, và phản hồi cách hiểu mới nhất của đúng revision là "Chưa đúng ý" (review mã A4 vòng 1, P1-1).
        Đổi lại "Đúng ý" sau đó thì phản hồi mới nhất không còn là từ chối, lần đăng sau đi tiếp."""
        if int(row["paused"] or 0):
            return "paused"
        if row["block_reason"] == "guard":
            return "guard"
        fb = c.execute("SELECT kind FROM goal_events WHERE goal_id=? AND revision=? AND kind IN "
                       "('feedback.goal_fit_confirmed','feedback.goal_fit_rejected') ORDER BY id DESC LIMIT 1",
                       (row["id"], int(revision))).fetchone()
        if fb is not None and fb["kind"] == "feedback.goal_fit_rejected":
            return "fit_rejected"
        return ""

    @staticmethod
    def _settle_left(c, goal_id: str) -> int:
        """Số nghĩa vụ hoàn tất còn mở của một mục tiêu: lần đăng đã commit chưa xong, và bản nộp đã đăng mà chưa tiếp
        nhận (nguồn cần bước tiếp nhận riêng). Lịch `settle` sống tới khi số này về 0 (review mã A4 vòng 2, P2-2)."""
        running = [r for r in c.execute("SELECT receipt_json FROM actions WHERE goal_id=? AND kind='publish' AND "
                                        "status='running'", (goal_id,)).fetchall()
                   if json.loads(r["receipt_json"] or "{}").get("commit_at")]
        unadopted = c.execute("SELECT COUNT(*) FROM submissions WHERE goal_id=? AND status='published' AND "
                              "adopted_at IS NULL AND source IN ('submit_tool','approved_draft')",
                              (goal_id,)).fetchone()[0]
        # Bản `candidate` được giữ vì file nháp tạm thời không đọc được (review mã A4 vòng 3): chưa qua mốc commit nhưng
        # đã là bản hợp lệ chờ đăng lại bằng code.
        held = c.execute("SELECT COUNT(*) FROM submissions WHERE goal_id=? AND status='candidate' AND "
                         "hold_until IS NOT NULL", (goal_id,)).fetchone()[0]
        return len(running) + int(unadopted) + int(held)

    @classmethod
    def _settle_next(cls, c, goal_id: str, now: float) -> Optional[float]:
        """Giờ sớm nhất một nghĩa vụ hoàn tất còn mở tới lượt xét lại: hạn của lần đăng đã commit, hạn giữ bản nộp, hay
        ngay sau một khoảng ngắn cho bản chưa tiếp nhận. None khi không còn nghĩa vụ."""
        due = []
        for r in c.execute("SELECT lease_until, receipt_json FROM actions WHERE goal_id=? AND kind='publish' AND "
                           "status='running'", (goal_id,)).fetchall():
            if json.loads(r["receipt_json"] or "{}").get("commit_at"):
                due.append(float(r["lease_until"] or now) + 1)
        for r in c.execute("SELECT hold_until FROM submissions WHERE goal_id=? AND status='candidate' AND "
                           "hold_until IS NOT NULL", (goal_id,)).fetchall():
            due.append(float(r["hold_until"]) + 1)
        if c.execute("SELECT 1 FROM submissions WHERE goal_id=? AND status='published' AND adopted_at IS NULL AND "
                     "source IN ('submit_tool','approved_draft') LIMIT 1", (goal_id,)).fetchone():
            due.append(float(now) + R.LEASE_EXTRA_S)
        return min(due) if due else None

    @classmethod
    def _settle_done(cls, c, goal_id: str) -> None:
        """Không còn nghĩa vụ hoàn tất nào: bỏ lịch `settle`, và gỡ gác `publish_settling` để lịch làm việc xét tiếp các
        lý do đang chờ (review mã A4 vòng 2, P2-3)."""
        if cls._settle_left(c, goal_id):
            return
        c.execute("DELETE FROM wakeups WHERE goal_id=? AND kind='settle'", (goal_id,))
        cur = c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=? AND "
                        "block_reason='publish_settling'", (time.time(), goal_id))
        if cur.rowcount:
            cls._recompute_wake(c, goal_id)

    def settle_pending(self, p: Principal, goal_id: str) -> int:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return 0
            return self._settle_left(c, goal_id)

    def ensure_settle(self, p: Principal, goal_id: str, due_at: float) -> None:
        """Bảo đảm có lịch `settle` khi còn nghĩa vụ hoàn tất (giữ mốc sớm hơn nếu đã có)."""
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is not None and self._settle_left(c, goal_id):
                self._wake(c, goal_id, row["brain_id"], "settle", float(due_at), "hoàn tất lần đăng đã chốt",
                           keep_earlier=True)

    def reject_submission(self, p: Principal, sub_id: str, reason: str) -> None:
        """Bản nháp mất hay sai hash: không bao giờ đăng bytes khác sha đã nhận. Bản nộp `rejected` với lý do RIÊNG
        (không phải xung đột file đích); hành động đăng đang chạy của nó (nếu có) chốt `failed` (review A4 vòng 2, P2-1)."""
        now = time.time()
        with self._Tx(self) as c:
            s = c.execute("SELECT * FROM submissions WHERE id=? AND brain_id=?", (str(sub_id), p.brain_id)).fetchone()
            if s is None or s["status"] not in ("candidate", "publishing"):
                return
            if s["publish_action_id"]:
                a = c.execute("SELECT * FROM actions WHERE id=?", (s["publish_action_id"],)).fetchone()
                if a is not None and a["status"] == "running":
                    rc = json.loads(a["receipt_json"] or "{}")
                    c.execute("UPDATE actions SET status='failed', lease_until=NULL, receipt_json=?, updated_at=? "
                              "WHERE id=?", (_j({**rc, "error_code": reason}), now, a["id"]))
            self._sub_set(c, s["id"], "rejected", reason, now)
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (s["goal_id"], int(s["revision"]), "submission_draft_lost", "host",
                                                _j({"submission_id": s["id"], "reason": reason}), p.by, now))
            self._settle_done(c, s["goal_id"])

    def publish_retry(self, p: Principal, action_id: str, now: float) -> dict:
        """Lần đăng ĐÃ commit chưa hoàn tất được vì lỗi đọc hay ghi tạm thời (file đang mở, khoá chia sẻ): KHÔNG chốt
        xung đột. Giữ hành động `running`, nới hạn với giãn cách tăng dần, hẹn lịch `settle` để đối soát lại (review mã
        A4 vòng 1, P2-1). Chỉ chốt xung đột khi đọc được đích và nó khác cả baseline lẫn bản nộp."""
        with self._Tx(self) as c:
            a, _it, _s = self._publish_rows(c, p, action_id)
            rc = json.loads(a["receipt_json"] or "{}")
            if a["status"] != "running" or not rc.get("commit_at"):
                return {"status": "skip"}
            n = int(rc.get("recovery_attempts") or 0) + 1
            delay = min(3600.0, 60.0 * (2 ** min(n - 1, 6)))
            until = float(now) + delay
            c.execute("UPDATE actions SET lease_until=?, receipt_json=?, updated_at=? WHERE id=?",
                      (until, _j({**rc, "recovery_attempts": n, "last_error": "io_transient"}), time.time(), action_id))
            row = c.execute("SELECT brain_id FROM goals WHERE id=?", (a["goal_id"],)).fetchone()
            c.execute("INSERT INTO wakeups(goal_id,brain_id,kind,due_at,reason,updated_at) VALUES(?,?,?,?,?,?) "
                      "ON CONFLICT(goal_id,kind) DO UPDATE SET due_at=excluded.due_at, reason=excluded.reason, "
                      "updated_at=excluded.updated_at",
                      (a["goal_id"], row["brain_id"], "settle", until + 1, "thử lại hoàn tất lần đăng đã chốt",
                       time.time()))
            return {"status": "retry", "attempts": n, "next_at": until + 1}

    def committed_publishes(self, p: Principal, goal_id: str) -> list:
        """Lần đăng đã qua mốc commit mà chưa xong, của một mục tiêu (mọi trạng thái mục tiêu)."""
        with closing(self._conn()) as c:
            rows = c.execute("SELECT a.* FROM actions a JOIN goals g ON g.id=a.goal_id WHERE a.goal_id=? AND "
                             "g.brain_id=? AND a.kind='publish' AND a.status='running' ORDER BY a.created_at",
                             (goal_id, p.brain_id)).fetchall()
            return [self._action(r) for r in rows if json.loads(r["receipt_json"] or "{}").get("commit_at")]

    def settle_cleanup(self, p: Principal, goal_id: str, now: Optional[float] = None) -> None:
        """Cuối lần thức `settle`: hết nghĩa vụ thì bỏ lịch và gỡ gác; còn thì đặt lịch đúng giờ nghĩa vụ sớm nhất (thay
        mốc nhận lịch của tick), không thức dày khi lỗi còn kéo dài."""
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                return
            self._settle_done(c, goal_id)
            nxt = self._settle_next(c, goal_id, time.time() if now is None else float(now))
            if nxt is not None:
                self._wake(c, goal_id, row["brain_id"], "settle", nxt, "hoàn tất lần đăng đã chốt")

    def hold_submission(self, p: Principal, sub_id: str, reason: str, now: float) -> dict:
        """Bản `candidate` chưa đăng được vì file nháp tạm thời không đọc được (lỗi I/O, chưa qua mốc commit): giữ bản
        nộp, hẹn lịch `settle` thử lại với giãn cách tăng dần (60 giây, gấp đôi, trần 1 giờ). Trong lúc giữ, lịch làm việc
        gác `publish_settling`, không gọi model (review mã A4 vòng 3)."""
        with self._Tx(self) as c:
            s = c.execute("SELECT * FROM submissions WHERE id=? AND brain_id=?", (str(sub_id), p.brain_id)).fetchone()
            if s is None or s["status"] != "candidate":
                return {"status": "skip"}
            n = int(s["hold_attempts"] or 0) + 1
            until = float(now) + min(3600.0, 60.0 * (2 ** min(n - 1, 6)))
            c.execute("UPDATE submissions SET hold_attempts=?, hold_until=?, status_reason=?, updated_at=? WHERE id=?",
                      (n, until, str(reason or "")[:80], time.time(), s["id"]))
            row = c.execute("SELECT brain_id FROM goals WHERE id=?", (s["goal_id"],)).fetchone()
            self._wake(c, s["goal_id"], row["brain_id"], "settle", until + 1, "thử đăng lại bản nộp đã giữ",
                       keep_earlier=True)
            return {"status": "held", "attempts": n, "next_at": until + 1}

    def held_submissions(self, p: Principal, goal_id: str) -> list:
        with closing(self._conn()) as c:
            return [self._sub(r) for r in c.execute(
                "SELECT * FROM submissions WHERE goal_id=? AND brain_id=? AND status='candidate' AND hold_until IS NOT "
                "NULL ORDER BY created_at", (goal_id, p.brain_id)).fetchall()]

    def release_hold(self, p: Principal, sub_id: str) -> None:
        """Hết lý do giữ (file nháp đọc lại được, hay bản này không còn là bản sẽ đăng): bỏ nghĩa vụ thử lại, bản nộp vẫn
        `candidate`; nghĩa vụ về 0 thì gỡ gác để lịch làm việc đăng bản đã giữ rồi mới đánh giá."""
        with self._Tx(self) as c:
            s = c.execute("SELECT * FROM submissions WHERE id=? AND brain_id=?", (str(sub_id), p.brain_id)).fetchone()
            if s is None or s["hold_until"] is None:
                return
            c.execute("UPDATE submissions SET hold_until=NULL, status_reason='', updated_at=? WHERE id=?",
                      (time.time(), s["id"]))
            self._settle_done(c, s["goal_id"])

    def publish_abort(self, p: Principal, action_id: str, reason: str) -> dict:
        """Hành động đăng CHƯA qua mốc commit bị bỏ (đối soát, lỗi ghi file trước mốc): huỷ, bản nộp về `candidate` nếu
        quyền đã ghim còn, không thì `stale`. Hành động đã commit thì không đụng (luật tác động đã commit)."""
        now = time.time()
        with self._Tx(self) as c:
            a, it, s = self._publish_rows(c, p, action_id)
            rc = json.loads(a["receipt_json"] or "{}")
            if a["status"] != "running" or rc.get("commit_at"):
                return {"status": "skip"}
            c.execute("UPDATE actions SET status='cancelled', lease_until=NULL, receipt_json=?, updated_at=? WHERE id=?",
                      (_j({"error_code": "aborted", "reason": reason, "reconciled": True}), now, action_id))
            if s is not None and s["status"] == "publishing":
                b = c.execute("SELECT * FROM bindings WHERE id=?", (s["binding_id"],)).fetchone()
                why = self._binding_block(c, b, finishing=True)
                self._sub_set(c, s["id"], "candidate" if not why else
                              ("superseded" if why == "revision_changed" else "stale"), why or reason, now)
            return {"status": "aborted"}

    def adopt_submission(self, p: Principal, sub_id: str) -> str:
        """Tiếp nhận một bản nộp đã đăng (bản tách của `finish_handoff`, mục 4.4): nối bằng chứng `chat_output`, sự kiện
        `artifact_adopted` khoá `adopt:<submission_id>`, đóng bàn giao, nhả lịch, ghi `adopted_at`. MỘT giao dịch, chạy lại
        không nhân đôi. Không ghi `published` lần nữa. Đã thu hồi sau commit: vẫn ghi bằng chứng và sự kiện (tác động là
        thật) nhưng không nhả lịch."""
        now = time.time()
        with self._Tx(self) as c:
            s = c.execute("SELECT * FROM submissions WHERE id=? AND brain_id=?", (str(sub_id), p.brain_id)).fetchone()
            if s is None or s["status"] != "published":
                return "not_published"
            if s["adopted_at"] is not None:
                return "already"
            row = c.execute("SELECT * FROM goals WHERE id=?", (s["goal_id"],)).fetchone()
            b = c.execute("SELECT * FROM bindings WHERE id=?", (s["binding_id"],)).fetchone()
            rev = int(s["revision"])
            if s["evidence_id"]:
                c.execute("INSERT OR IGNORE INTO evidence_links VALUES(?,?,?,?,?,?,?)",
                          (s["goal_id"], rev, f"sub:{s['id']}", s["evidence_id"], "chat_output", s["sha256"], now))
            src = "owner_approval" if s["source"] == "approved_draft" else "host"
            ref = (b["origin_ref"] if b is not None and b["origin_kind"] == "handoff" else "")
            c.execute("INSERT OR IGNORE INTO goal_events(goal_id,revision,kind,source,message_ref,payload_json,by,"
                      "idempotency_key,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                      (s["goal_id"], rev, "artifact_adopted", src, ref,
                       _j({"path": s["path"], "sha256": s["sha256"], "evidence_id": s["evidence_id"],
                           "submission_id": s["id"], "source": s["source"]}), p.by, f"adopt:{s['id']}", now))
            if b is not None and b["origin_kind"] == "handoff":
                c.execute("UPDATE handoffs SET status='done', updated_at=? WHERE goal_id=? AND revision=? AND "
                          "message_ref=? AND status IN ('pending','expired')", (now, s["goal_id"], rev, b["origin_ref"]))
            c.execute("UPDATE submissions SET adopted_at=?, updated_at=? WHERE id=?", (now, now, s["id"]))
            self._settle_done(c, s["goal_id"])
            live = row is not None and row["status"] == "active" and not int(row["paused"] or 0) \
                and int(row["revision"]) == rev and not self._binding_block(c, b, finishing=True)
            if live:
                ref_key = (f"handoff:{rev}" if b is not None and b["origin_kind"] == "handoff"
                           else f"approval:{b['origin_ref'] if b is not None else s['id']}")
                self._reason_event(c, s["goal_id"], row["brain_id"], "handoff_done", ref_key, rev)
            if b is not None:
                self._maybe_close_binding(c, b["id"], now)
            return "adopted"

    def unadopted_published(self, p: Principal, goal_id: str) -> list:
        """Bản nộp đã đăng mà chưa tiếp nhận xong (tiến trình chết giữa bước đăng và bước tiếp nhận, mục 4.7)."""
        with closing(self._conn()) as c:
            return [self._sub(r) for r in c.execute(
                "SELECT * FROM submissions WHERE goal_id=? AND brain_id=? AND status='published' AND adopted_at IS NULL "
                "ORDER BY created_at", (goal_id, p.brain_id)).fetchall()]

    def record_observed_write(self, c, b, key: str, sha256: str, draft_ref: str, evidence_id: str, now: float) -> None:
        """Ghi dòng sổ `observed_write` đã tiếp nhận tại chỗ (gọi trong giao dịch `finish_handoff`)."""
        sid = _nid("sub")
        idem = f"{b['id']}:observed:{sha256[:16]}"
        if c.execute("SELECT 1 FROM submissions WHERE goal_id=? AND idem_key=?", (b["goal_id"], idem)).fetchone():
            return
        c.execute("INSERT INTO submissions(id,brain_id,goal_id,revision,binding_id,source,engine_json,path,draft_ref,"
                  "sha256,size,evidence_id,idem_key,fingerprint,status,adopted_at,created_at,updated_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (sid, (c.execute("SELECT brain_id FROM goals WHERE id=?", (b["goal_id"],)).fetchone() or {"brain_id": ""})
                   ["brain_id"], b["goal_id"], int(b["revision"]), b["id"], "observed_write", "{}", key, draft_ref,
                   sha256, 0, str(evidence_id or ""), idem, G.fingerprint(b["id"], key, sha256, "observed_write"),
                   "adopted_in_place", now, now, now))

    # ───────────── lệnh của chủ dự án: cho phép, không, thu hồi, cấp lại ─────────────

    def approve_scope(self, p: Principal, goal_id: str, request_id: str, path: str,
                      submission_id: str = "", sha256: str = "", host: bool = False) -> dict:
        """Chủ dự án Cho phép MỘT yêu cầu cụ thể (mục 5.3). Một giao dịch `BEGIN IMMEDIATE`, kiểm hết rồi mới ghi: yêu cầu
        còn `pending`, đúng revision hiện hành, đường gửi lên bằng đường của yêu cầu, trợ lý không đổi, và đúng bản nháp
        thẻ đã hiện (mới nhất, đúng sha). Sai điều nào: ConflictError `scope_request_stale`, không tạo gốc nào.

        Đạt: gốc `owner_approved` mới (gốc cũ của yêu cầu `expand` thành `superseded`), quyền revision, yêu cầu
        `approved`, liên kết `draft` `closed`. Có bản nháp: bản đó `promoted`, liên kết `approval` (`sealed`, ghim gốc
        mới) và bản nộp `approved_draft` ở `candidate`; người gọi đăng nó, không gọi model.

        `host=True` (`auto_approve_scope`): the same transaction run by host policy for a request left pending by the
        old ask-first flow; the root is recorded as `auto_approved` by the host, not as an owner click."""
        if not host:
            self._owner_only(p)
        who, src = (AUTO_SCOPE_BY, "auto_approved") if host else (p.by, "owner_approved")
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            req = c.execute("SELECT * FROM scope_requests WHERE id=? AND goal_id=?", (str(request_id), goal_id)).fetchone()
            stale = None
            if req is None or req["status"] != "pending" or row["status"] != "active":
                stale = "yêu cầu không còn chờ"
            elif int(req["revision"]) != int(row["revision"]):
                stale = "mục tiêu đã sang revision khác"
            elif G.path_key(row["brain_id"], path) != req["path"]:
                stale = "đường không khớp yêu cầu"
            elif self._goal_agent(c, goal_id) != req["agent_key"] or self._agent_block(
                    c, row["brain_id"], req["agent_key"], req["agent_config_version"]):
                stale = "trợ lý đã đổi"
            drafts = [] if stale else c.execute(
                "SELECT s.* FROM submissions s JOIN bindings b ON b.id=s.binding_id WHERE b.scope_request_id=? AND "
                "s.status='awaiting_scope' ORDER BY s.created_at DESC, s.rowid DESC", (req["id"],)).fetchall()
            latest = drafts[0] if drafts else None
            if not stale and submission_id and (latest is None or latest["id"] != submission_id
                                                or latest["sha256"] != str(sha256 or "")):
                stale = "bản nháp đã đổi"
            elif not stale and not submission_id and latest is not None:
                stale = "đã có bản nháp mới"
            if stale:
                raise ConflictError(f"scope_request_stale: {stale}")
            seq = self._seq_bump(c)
            agent, ver = req["agent_key"], self._agent_version(c, req["agent_key"])
            old_root = self._active_root(c, goal_id)
            if old_root is not None:
                c.execute("UPDATE grants SET status='superseded', updated_at=? WHERE id=?", (now, old_root["id"]))
                c.execute("UPDATE grants SET status='superseded', updated_at=? WHERE parent_id=? AND status='active'",
                          (now, old_root["id"]))
            root = self._insert_grant(c, kind="root", row=row, revision=0, agent_key=agent, agent_version=ver, by=who,
                                      source=src, key=req["path"], now=now, seq=seq,
                                      source_ref={"scope_request_id": req["id"], "by": who})
            grant = self._insert_grant(c, kind="revision", row=row, revision=int(row["revision"]), agent_key=agent,
                                       agent_version=ver, by=who, source=src, key=req["path"], now=now,
                                       parent=root)
            c.execute("UPDATE scope_requests SET status='approved', decided_by=?, decided_at=?, decided_submission_id=? "
                      "WHERE id=?", (who, now, latest["id"] if latest is not None else "", req["id"]))
            for d in drafts[1:]:
                self._sub_set(c, d["id"], "superseded", "newer_submission", now)
            out = {"root_id": root["id"], "grant_id": grant["id"], "submission_id": ""}
            if latest is not None:
                self._sub_set(c, latest["id"], "promoted", src, now)
                ab, why = self._open_binding(c, row, int(row["revision"]), "approval", req["id"], agent, ver, now,
                                             status="sealed")
                if ab is None:
                    raise GrantError(why)
                sid = _nid("sub")
                c.execute("INSERT INTO submissions(id,brain_id,goal_id,revision,binding_id,source,engine_json,path,"
                          "draft_ref,sha256,size,normalized_em_dash,evidence_id,idem_key,fingerprint,derived_from,status,"
                          "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (sid, p.brain_id, goal_id, int(row["revision"]), ab["id"], "approved_draft",
                           latest["engine_json"], latest["path"], latest["draft_ref"], latest["sha256"], latest["size"],
                           latest["normalized_em_dash"], latest["evidence_id"], f"approval:{req['id']}",
                           G.fingerprint(ab["id"], latest["path"], latest["sha256"], "approved_draft"), latest["id"],
                           "candidate", now, now))
                out["submission_id"] = sid
            c.execute("UPDATE bindings SET status='closed', closed_at=? WHERE scope_request_id=? AND authority='draft' "
                      "AND status IN ('live','sealed')", (now, req["id"]))
            if row["block_reason"] in ("scope_pending", "grant_missing", "scope_denied"):
                c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=?", (now, goal_id))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, int(row["revision"]), "scope_approved",
                                                "host" if host else "owner",
                                                _j({"request_id": req["id"], "path": req["path"], **out,
                                                    **({"auto": True} if host else {})}), who, now))
            if latest is None:
                self._reason_event(c, goal_id, p.brain_id, "scope_granted", f"scope:{req['id']}", int(row["revision"]))
            else:
                self._recompute_wake(c, goal_id)
            return out

    def auto_approve_scope(self, p: Principal, goal_id: str) -> Optional[dict]:
        """Host policy (`auto_scope`) for a request the old ask-first flow left pending: approve it with its newest
        draft, exactly as the owner's Allow click did. A request that went stale meanwhile (the assistant's config
        changed, a newer draft arrived between the read and the write) is replaced by a fresh host grant; its drafts
        are dropped and the goal gets a work turn instead. Returns None when nothing was pending."""
        if not self.auto_scope:
            return None
        with closing(self._conn()) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None or row["status"] != "active":
                return None
            req = c.execute("SELECT * FROM scope_requests WHERE goal_id=? AND status='pending' AND revision=?",
                            (goal_id, int(row["revision"]))).fetchone()
            if req is None or self._scope_denied(c, goal_id, int(row["revision"]), req["path"]):
                return None
            d = c.execute("SELECT s.id, s.sha256 FROM submissions s JOIN bindings b ON b.id=s.binding_id WHERE "
                          "b.scope_request_id=? AND s.status='awaiting_scope' ORDER BY s.created_at DESC, s.rowid DESC "
                          "LIMIT 1", (req["id"],)).fetchone()
        try:
            return self.approve_scope(p, goal_id, req["id"], req["path"], d["id"] if d else "",
                                      d["sha256"] if d else "", host=True)
        except ConflictError:
            pass
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            req = None if row is None else c.execute(
                "SELECT * FROM scope_requests WHERE goal_id=? AND status='pending' AND revision=?",
                (goal_id, int(row["revision"]))).fetchone()
            agent = "" if row is None else self._goal_agent(c, goal_id)
            if req is None or row["status"] != "active" or not agent:
                return None
            for x in c.execute("SELECT s.id FROM submissions s JOIN bindings b ON b.id=s.binding_id WHERE "
                               "b.scope_request_id=? AND s.status='awaiting_scope'", (req["id"],)).fetchall():
                self._sub_set(c, x["id"], "superseded", "scope_reissued", now)
            c.execute("UPDATE bindings SET status='closed', closed_at=? WHERE scope_request_id=? AND status IN "
                      "('live','sealed')", (now, req["id"]))
            c.execute("UPDATE scope_requests SET status='superseded', decided_at=? WHERE id=?", (now, req["id"]))
            out = self._auto_grant(c, row, int(row["revision"]), agent, req["path"], now)
            if row["block_reason"] in SCOPE_WAITS:
                c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=?", (now, goal_id))
            self._reason_event(c, goal_id, p.brain_id, "scope_granted", f"scope:{req['id']}", int(row["revision"]))
            return {"grant_id": out["grant_id"], "submission_id": ""}

    def scope_waiting(self, limit: int = 50) -> list:
        """Active goals, across brains, parked on a write-scope block the host can now clear by itself (`SCOPE_WAITS`).
        A paused goal is the owner's choice and stays out."""
        marks = ",".join("?" for _ in SCOPE_WAITS)
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute(
                f"SELECT id, brain_id, revision, block_reason FROM goals WHERE status='active' AND paused=0 AND "
                f"run_state='blocked' AND block_reason IN ({marks}) ORDER BY updated_at LIMIT ?",
                (*SCOPE_WAITS, int(limit))).fetchall()]

    def approval_waiting(self, limit: int = 50) -> list:
        """Active goals, across brains, still waiting for the owner to approve a product (`APPROVAL_WAIT`), a wait the
        `auto_accept` policy ends by itself. A paused goal is the owner's choice and stays out, and so does a goal the
        host already reopened at this revision: one retry per revision, never a wake on every sweep."""
        with closing(self._conn()) as c:
            return [dict(r) for r in c.execute(
                "SELECT id, brain_id, revision, block_reason FROM goals WHERE status='active' AND paused=0 AND "
                "run_state='waiting' AND block_reason=? AND NOT EXISTS (SELECT 1 FROM goal_events e WHERE "
                "e.goal_id=goals.id AND e.revision=goals.revision AND e.kind='unblocked' AND e.by=? AND "
                "e.payload_json LIKE '%auto_accept%') ORDER BY updated_at LIMIT ?",
                (APPROVAL_WAIT, AUTO_SCOPE_BY, int(limit))).fetchall()]

    def host_reopen(self, p: Principal, goal_id: str, reason: str) -> bool:
        """The host lifts ONE of its own waits so the goal is checked again under the current policy: a write-scope
        block (`SCOPE_WAITS`) or the wait for product approval (`APPROVAL_WAIT`), and only while that is still the
        reason; guards, budget and owner pauses are never touched."""
        if reason not in SCOPE_WAITS and reason != APPROVAL_WAIT:
            return False
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None or row["status"] != "active" or row["block_reason"] != reason or int(row["paused"] or 0):
                return False
            c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=?", (now, goal_id))
            ev = c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                           "VALUES(?,?,?,?,?,?,?)", (goal_id, row["revision"], "unblocked", "host",
                                                     _j({"reason": reason, "policy": "auto_accept" if reason == APPROVAL_WAIT
                                                         else "auto_scope"}), AUTO_SCOPE_BY, now))
            self._reason_event(c, goal_id, p.brain_id, "resumed", f"ev:{ev.lastrowid}", int(row["revision"]))
            return True

    def deny_scope(self, p: Principal, goal_id: str, request_id: str) -> dict:
        """Chủ dự án bấm Không: yêu cầu `denied`, bản nháp `rejected`, liên kết `draft` `closed`. Mục tiêu vẫn chờ; host
        không tự tạo lại yêu cầu cho cùng revision và đường (mục 5.3)."""
        self._owner_only(p)
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            req = c.execute("SELECT * FROM scope_requests WHERE id=? AND goal_id=?", (str(request_id), goal_id)).fetchone()
            if req is None or req["status"] != "pending" or int(req["revision"]) != int(row["revision"]):
                raise ConflictError("scope_request_stale: yêu cầu không còn chờ")
            c.execute("UPDATE scope_requests SET status='denied', decided_by=?, decided_at=? WHERE id=?",
                      (p.by, now, req["id"]))
            for d in c.execute("SELECT s.id FROM submissions s JOIN bindings b ON b.id=s.binding_id WHERE "
                               "b.scope_request_id=? AND s.status='awaiting_scope'", (req["id"],)).fetchall():
                self._sub_set(c, d["id"], "rejected", "owner_denied", now)
            c.execute("UPDATE bindings SET status='closed', closed_at=? WHERE scope_request_id=? AND status IN "
                      "('live','sealed')", (now, req["id"]))
            c.execute("UPDATE goals SET run_state='blocked', block_reason='scope_denied', updated_at=? WHERE id=?",
                      (now, goal_id))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, int(row["revision"]), "scope_denied", "owner",
                                                _j({"request_id": req["id"], "path": req["path"]}), p.by, now))
            self._recompute_wake(c, goal_id)
            return {"ok": True}

    def revoke_scope(self, p: Principal, goal_id: str, expected_revision: Optional[int] = None) -> dict:
        """Thu hồi (mục 5.3), một giao dịch `BEGIN IMMEDIATE`: gốc `revoked` và `generation` + 1; quyền revision
        `revoked`; bản nộp `candidate`, `awaiting_scope` và `publishing` CHƯA commit thành `stale` (bản đã commit đi tiếp
        theo luật tác động đã commit); liên kết `live`/`sealed` thành `dead`; yêu cầu đang chờ `withdrawn`; tạm dừng."""
        self._owner_only(p)
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            if expected_revision is not None and int(row["revision"]) != int(expected_revision):
                raise ConflictError(f"mục tiêu đang ở revision {row['revision']}, không phải {expected_revision}")
            root = self._active_root(c, goal_id)
            if root is None:
                return {"ok": False, "reason": "no_scope"}
            self._seq_bump(c)
            gen = int(root["generation"]) + 1
            c.execute("UPDATE grants SET status='revoked', generation=?, updated_at=? WHERE id=?", (gen, now, root["id"]))
            c.execute("UPDATE grants SET status='revoked', generation=generation+1, updated_at=? WHERE parent_id=? AND "
                      "status='active'", (now, root["id"]))
            c.execute("INSERT INTO grant_events(grant_id,kind,by,generation,payload_json,created_at) VALUES(?,?,?,?,?,?)",
                      (root["id"], "revoked", p.by, gen, "{}", now))
            for s in c.execute("SELECT * FROM submissions WHERE goal_id=? AND status IN ('candidate','awaiting_scope',"
                               "'publishing')", (goal_id,)).fetchall():
                if s["status"] == "publishing" and s["publish_action_id"]:
                    a = c.execute("SELECT receipt_json FROM actions WHERE id=?", (s["publish_action_id"],)).fetchone()
                    if a is not None and json.loads(a["receipt_json"] or "{}").get("commit_at"):
                        continue
                c.execute("UPDATE submissions SET status='stale', status_reason='grant_revoked', hold_until=NULL, "
                          "updated_at=? WHERE id=?",
                          (now, s["id"]))
            c.execute("UPDATE bindings SET status='dead', closed_at=? WHERE goal_id=? AND status IN ('live','sealed')",
                      (now, goal_id))
            c.execute("UPDATE scope_requests SET status='withdrawn', decided_at=? WHERE goal_id=? AND status='pending'",
                      (now, goal_id))
            c.execute("UPDATE goals SET paused=1, updated_at=? WHERE id=?", (now, goal_id))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, int(row["revision"]), "scope_revoked", "owner",
                                                _j({"root_id": root["id"], "generation": gen}), p.by, now))
            c.execute("INSERT INTO goal_events(goal_id,kind,source,payload_json,by,created_at) VALUES(?,?,?,?,?,?)",
                      (goal_id, "paused", "owner", "{}", p.by, now))
            self._recompute_wake(c, goal_id)
            return {"ok": True, "root_id": root["id"], "generation": gen}

    def regrant_scope(self, p: Principal, goal_id: str) -> dict:
        """Cấp lại, hành động owner riêng (Tiếp tục khi đang thu hồi): gốc MỚI `owner_approved`, đích như gốc cũ; quyền
        revision mới nếu revision hiện tại vẫn cùng đích, không thì yêu cầu phạm vi. Không đảo dòng cũ, không đổi liên kết
        cũ; bản nộp `stale` không được đăng (mục 5.3)."""
        self._owner_only(p)
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            st = self._scope_state(c, row)
            if st["state"] != "revoked":
                return {"ok": False, "state": st["state"]}
            last = st["last_root"]
            seq = self._seq_bump(c)
            agent = self._goal_agent(c, goal_id)
            root = self._insert_grant(c, kind="root", row=row, revision=0, agent_key=agent,
                                      agent_version=self._agent_version(c, agent), by=p.by, source="owner_approved",
                                      key=last["write_paths"][0], now=now, seq=seq,
                                      source_ref={"regrant_of": last["id"], "by": p.by})
            res = self._scope_sync(c, row, int(row["revision"]), self._frame(c, goal_id, int(row["revision"])), now,
                                   p.by)
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, int(row["revision"]), "scope_regranted", "owner",
                                                _j({"root_id": root["id"], **res}), p.by, now))
            return {"ok": True, "root_id": root["id"], **res}

    # ═══════════════════ A5 (0.109.0): đội một agent làm, một agent review ═══════════════════
    # Thiết kế: docs/superpowers/specs/2026-10-11-resonance-a5-maker-reviewer-design.md. Cặp lưu theo `agent_key` (không
    # theo slug hay tag); đội gắn trong giao dịch `create`; mọi lượt của hai vai đi qua sổ vai; kết luận review gắn đúng
    # bộ ghim và chỉ dùng được khi bộ ghim còn khớp lúc chốt. Tag không tham gia ở đâu cả (mục 4.5).

    @staticmethod
    def _team_row(c, goal_id: str):
        """Đội `active` của mục tiêu, hay None (không có đội, hoặc đã tách)."""
        return c.execute("SELECT * FROM goal_team WHERE goal_id=? AND status='active'", (goal_id,)).fetchone()

    def _attach_team(self, c, goal_id: str, brain_id: str, maker_key: str, now: float) -> bool:
        """Gắn đội cho mục tiêu MỚI, trong giao dịch `create` (R1). Cặp tắt hay không có cặp: không làm gì, mục tiêu chạy
        như A4. Reviewer đang không dùng được vẫn gắn: cổng vai review chặn ở lần thức đầu, không lặng lẽ bỏ review."""
        pr = c.execute("SELECT * FROM team_pairs WHERE maker_agent_key=? AND brain_id=? AND enabled=1",
                       (maker_key, brain_id)).fetchone()
        if pr is None:
            return False
        rv = c.execute("SELECT config_version FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                       (pr["reviewer_agent_key"], brain_id)).fetchone()
        c.execute("INSERT INTO goal_team(goal_id,maker_agent_key,reviewer_agent_key,reviewer_version_at_attach,"
                  "pair_config_version,max_rounds,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                  (goal_id, maker_key, pr["reviewer_agent_key"], int(rv["config_version"]) if rv else 0,
                   int(pr["config_version"]), TEAM_MAX_ROUNDS, "active", now))
        for role, cap in TEAM_ROLE_CAPS:
            c.execute("INSERT INTO team_calls(goal_id,role,cap,used) VALUES(?,?,?,0)", (goal_id, role, int(cap)))
        c.execute("UPDATE goals SET budget_calls=? WHERE id=?", (TEAM_DEFAULT_CALLS, goal_id))
        c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) VALUES(?,?,?,?,?,?,?)",
                  (goal_id, 1, "team_attached", "host",
                   _j({"maker_agent_key": maker_key, "reviewer_agent_key": pr["reviewer_agent_key"],
                       "pair_config_version": int(pr["config_version"]), "budget_calls": TEAM_DEFAULT_CALLS,
                       "caps": dict(TEAM_ROLE_CAPS), "max_rounds": TEAM_MAX_ROUNDS}), "host", now))
        return True

    def team_pair_set(self, p: Principal, maker_key: str, reviewer_key: Optional[str]) -> Optional[dict]:
        """Chủ dự án chọn (hay bỏ chọn) người review cho một agent làm. Chỉ owner. Hai mã phải là agent `active` của brain
        và khác nhau. Mỗi lần đổi tăng `config_version` của cặp; đổi cặp KHÔNG ảnh hưởng mục tiêu đã có đội."""
        self._owner_only(p)
        now = time.time()
        with self._Tx(self) as c:
            mk = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                           (str(maker_key or ""), p.brain_id)).fetchone()
            if mk is None or mk["status"] != "active":
                raise AgentStateError("maker_not_active")
            old = c.execute("SELECT * FROM team_pairs WHERE maker_agent_key=?", (mk["agent_key"],)).fetchone()
            if not reviewer_key:
                if old is not None and old["enabled"]:
                    c.execute("UPDATE team_pairs SET enabled=0, config_version=config_version+1, updated_at=?, by=? "
                              "WHERE maker_agent_key=?", (now, p.by, mk["agent_key"]))
                r = c.execute("SELECT * FROM team_pairs WHERE maker_agent_key=?", (mk["agent_key"],)).fetchone()
                return dict(r) if r else None
            rv = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                           (str(reviewer_key), p.brain_id)).fetchone()
            if rv is None or rv["status"] != "active":
                raise AgentStateError("reviewer_not_active")
            if rv["agent_key"] == mk["agent_key"]:
                raise AgentStateError("reviewer_is_maker")
            if old is None:
                c.execute("INSERT INTO team_pairs(maker_agent_key,brain_id,reviewer_agent_key,enabled,config_version,"
                          "updated_at,by) VALUES(?,?,?,1,1,?,?)", (mk["agent_key"], p.brain_id, rv["agent_key"], now, p.by))
            elif not old["enabled"] or old["reviewer_agent_key"] != rv["agent_key"]:
                c.execute("UPDATE team_pairs SET reviewer_agent_key=?, enabled=1, config_version=config_version+1, "
                          "updated_at=?, by=? WHERE maker_agent_key=?", (rv["agent_key"], now, p.by, mk["agent_key"]))
            return dict(c.execute("SELECT * FROM team_pairs WHERE maker_agent_key=?", (mk["agent_key"],)).fetchone())

    def team_pair(self, brain_id: str, maker_key: str) -> Optional[dict]:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM team_pairs WHERE maker_agent_key=? AND brain_id=?",
                          (str(maker_key or ""), brain_id)).fetchone()
            return dict(r) if r else None

    def goal_team(self, p: Principal, goal_id: str) -> Optional[dict]:
        """Đội của mục tiêu (cả khi đã tách, để thẻ và hồ sơ đọc), kèm lượt theo vai. None khi không có đội."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            r = c.execute("SELECT * FROM goal_team WHERE goal_id=?", (goal_id,)).fetchone()
            if r is None:
                return None
            calls = {x["role"]: {"cap": int(x["cap"]), "used": int(x["used"])}
                     for x in c.execute("SELECT * FROM team_calls WHERE goal_id=?", (goal_id,)).fetchall()}
            return {**dict(r), "calls": calls}

    def team_detach(self, p: Principal, goal_id: str) -> bool:
        """Chủ dự án bỏ yêu cầu review cho MỘT mục tiêu (D5). Chỉ owner; không tool hay đường model nào gọi được. Lượt đã
        dùng giữ nguyên làm hồ sơ. Gỡ chặn thuộc đội và hẹn thức một lần để mục tiêu chốt theo luật A4/A2 như cũ."""
        self._owner_only(p)
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            cur = c.execute("UPDATE goal_team SET status='detached', detached_at=?, detached_by=? WHERE goal_id=? AND "
                            "status='active'", (now, p.by, goal_id))
            if cur.rowcount != 1:
                return False
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (goal_id, int(row["revision"]), "team_detached", "owner", "{}", p.by, now))
            if row["status"] == "active":
                if row["block_reason"] in TEAM_BLOCKS:
                    c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=?", (now, goal_id))
                # Lý do của vai review không còn ai phục vụ: chốt, để chúng không nằm chờ kéo lịch.
                c.execute("UPDATE wake_reasons SET state='superseded', settled_at=?, settled_by='team_detached' WHERE "
                          "goal_id=? AND state='pending' AND code IN ('review_due','review_retry','review_recheck')",
                          (now, goal_id))
                self._reason_event(c, goal_id, row["brain_id"], "team_detached", f"td:{goal_id}",
                                   int(row["revision"]))
                self._recompute_wake(c, goal_id)
            return True

    def team_reviewer_enable(self, p: Principal, goal_id: str, agent_key: str) -> dict:
        """Nút "Bật lại người review" trên thẻ (review mã A5 vòng 1, R2): bật Cộng hưởng cho ĐÚNG mã reviewer mà thẻ
        đang hiện. Một giao dịch: đội của mục tiêu còn hiệu lực và vẫn ghim đúng mã đó, mã đó còn `active` trong brain;
        rồi mới bật. Mã khác (agent mới cùng slug, reviewer đã nghỉ, đội đã bỏ) thì ConflictError, KHÔNG bật gì. Chỉ
        owner. Lượt và vòng của đội không đổi; đã bật sẵn thì trả nguyên dòng."""
        self._owner_only(p)
        key = str(agent_key or "").strip()
        now = time.time()
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                raise ScopeError("mục tiêu không tồn tại trong brain này")
            team = self._team_row(c, goal_id)
            if row["status"] != "active" or team is None or team["status"] != "active":
                raise ConflictError("team_inactive")
            if not key or team["reviewer_agent_key"] != key:
                raise ConflictError("reviewer_changed")
            r = c.execute("SELECT * FROM resonance_agents WHERE agent_key=? AND brain_id=?",
                          (key, p.brain_id)).fetchone()
            if r is None or r["status"] != "active":
                raise ConflictError("reviewer_" + (r["status"] if r is not None else "missing"))
            if bool(r["enabled"]):
                return self._agent(r)
            # T2 (review P2-3): mọi đường bật Cộng hưởng ghi mốc bật lại, kể cả đường bật người review của A5.
            self._mark_resumed(c, r["agent_key"], now)
            return self._bump_agent(c, r, "enabled", p.by, now, {"via": "team_reviewer_enable", "goal_id": goal_id},
                                    enabled=1)

    def rearm_review_due(self, p: Principal, goal_id: str, bundle_ref: str, now: Optional[float] = None) -> bool:
        """`review_due` của một bộ ghim CHƯA có hàng review nào mà lý do đã bị phục vụ (ví dụ lần thức trước thấy bản chưa
        đạt kiểm khách quan): đặt lại thành chờ. Có hàng review rồi thì không (một bộ ghim chỉ một lần review đầu; thử lại
        đi qua `review_retry`). Cùng (mã, ref) nên một sự kiện gửi lặp vẫn chỉ là một lý do."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None or row["status"] != "active":
                return False
            if c.execute("SELECT 1 FROM reviews WHERE bundle_ref=?", (bundle_ref,)).fetchone():
                return False
            cur = c.execute("UPDATE wake_reasons SET state='pending', settled_at=NULL, settled_by='', due_at=? WHERE "
                            "goal_id=? AND code='review_due' AND source_ref=? AND state!='pending'",
                            (now, goal_id, bundle_ref))
            if cur.rowcount:
                self._recompute_wake(c, goal_id)
            return cur.rowcount > 0

    def team_legacy(self, p: Principal, goal_id: str) -> bool:
        """Mục tiêu cũ gán qua `assign_goal` khi agent đã có cặp: không có đội (D11). Thẻ nói rõ "không có người review"."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return False
            r = c.execute("SELECT payload_json FROM goal_events WHERE goal_id=? AND kind='agent_assigned' ORDER BY id DESC "
                          "LIMIT 1", (goal_id,)).fetchone()
            return bool(r) and json.loads(r["payload_json"] or "{}").get("team") == "not_attached_legacy"

    def team_left(self, p: Principal, goal_id: str) -> dict:
        """Lượt còn lại {"total", "maker", "reviewer"} của mục tiêu có đội."""
        with closing(self._conn()) as c:
            row = self._goal_row(c, p, goal_id)
            if row is None:
                return {}
            out = {"total": max(0, int(row["budget_calls"]) - int(row["calls_used"]))}
            for x in c.execute("SELECT * FROM team_calls WHERE goal_id=?", (goal_id,)).fetchall():
                out[x["role"]] = max(0, int(x["cap"]) - int(x["used"]))
            return out

    @staticmethod
    def _review(r) -> dict:
        d = dict(r)
        d["criteria"] = json.loads(d.pop("criteria_json") or "[]")
        return d

    def reviews_for_bundle(self, p: Principal, goal_id: str, bundle_ref: str) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            return [self._review(r) for r in c.execute(
                "SELECT * FROM reviews WHERE goal_id=? AND bundle_ref=? ORDER BY seq", (goal_id, bundle_ref)).fetchall()]

    def reviews(self, p: Principal, goal_id: str, revision: Optional[int] = None, limit: int = 20) -> list:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return []
            q, args = "SELECT * FROM reviews WHERE goal_id=?", [goal_id]
            if revision is not None:
                q += " AND revision=?"
                args.append(int(revision))
            return [self._review(r) for r in c.execute(q + " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                                                        (*args, int(limit))).fetchall()]

    def review_rounds(self, p: Principal, goal_id: str, revision: int) -> int:
        """Số kết luận `needs_changes` HỢP LỆ (không lỗi thời, không lệch) của revision: bộ đếm vòng sửa (mục 5.4)."""
        with closing(self._conn()) as c:
            return self._rounds(c, goal_id, int(revision))

    @staticmethod
    def _rounds(c, goal_id: str, revision: int) -> int:
        return int(c.execute("SELECT COUNT(*) FROM reviews WHERE goal_id=? AND revision=? AND status='done' AND "
                             "verdict='needs_changes' AND reason_code=''", (goal_id, int(revision))).fetchone()[0])

    def review_charged(self, p: Principal, goal_id: str, bundle_ref: str) -> int:
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return 0
            return self._charged(c, bundle_ref)

    @staticmethod
    def _charged(c, bundle_ref: str) -> int:
        """Số lần TÍNH của một bộ ghim (mục 5.6): hàng có thể đã gọi engine. Hàng `cancelled/not_run` không tính."""
        return int(c.execute("SELECT COUNT(*) FROM reviews WHERE bundle_ref=? AND charged=1",
                             (bundle_ref,)).fetchone()[0])

    def submission_for_publish(self, p: Principal, goal_id: str, publish_action_id: str, sha256: str) -> Optional[dict]:
        """Bản nộp đã thành mốc đăng hiện tại (A4 `publish_action_id`, cùng sha): nguồn ảnh chụp review."""
        with closing(self._conn()) as c:
            if self._goal_row(c, p, goal_id) is None:
                return None
            r = c.execute("SELECT * FROM submissions WHERE goal_id=? AND publish_action_id=? AND sha256=? "
                          "ORDER BY updated_at DESC LIMIT 1", (goal_id, str(publish_action_id or ""), sha256)).fetchone()
            if r is None:
                # Mốc ghi ngay trong giao dịch ý định (đích đã cùng hash, A4 nhánh `same`): bản nộp mang đúng sha.
                r = c.execute("SELECT * FROM submissions WHERE goal_id=? AND sha256=? AND status='published' "
                              "ORDER BY updated_at DESC LIMIT 1", (goal_id, sha256)).fetchone()
            return dict(r) if r else None

    def _review_pass_block(self, c, goal_id: str, revision: int, team, review_id: str) -> str:
        """Lý do một review KHÔNG đủ để chốt đạt, đọc trong giao dịch của người gọi; rỗng là đủ."""
        r = c.execute("SELECT * FROM reviews WHERE id=? AND goal_id=?", (review_id, goal_id)).fetchone()
        if r is None:
            return "no_review"
        if r["status"] != "done" or r["verdict"] != "pass" or r["reason_code"]:
            return "not_pass"
        if int(r["revision"]) != int(revision):
            return "revision"
        if r["reviewer_agent_key"] != team["reviewer_agent_key"]:
            return "reviewer"
        rv = c.execute("SELECT config_version FROM resonance_agents WHERE agent_key=?",
                       (team["reviewer_agent_key"],)).fetchone()
        if rv is None or int(rv["config_version"]) != int(r["reviewer_config_version"]):
            return "reviewer_version"
        pubs = c.execute("SELECT action_id, sha256 FROM published WHERE goal_id=?", (goal_id,)).fetchall()
        if pubs and not any(x["action_id"] == r["accepted_ref"] and x["sha256"] == r["artifact_sha"] for x in pubs):
            return "accepted_changed"
        return ""

    def record_review(self, p: Principal, action_id: str, out: dict, current_bundle_ref: str,
                      now: Optional[float] = None) -> dict:
        """Ghi kết luận của MỘT lượt review (mục 5.2, 5.4, 5.6), một giao dịch. CAS hàng `reviews` từ `running`: ghi lần
        hai cùng hành động bị bỏ qua. Kết luận lệch hành động (`review_mismatch`) hay lỗi thời so với bộ ghim hiện tại
        (`stale`) được lưu để xem lại nhưng không tính vòng, không sinh lý do sửa, không dùng để chốt. Hợp lệ thì quyết
        định bước kế tiếp trong cùng giao dịch: sửa (k <= max_rounds), chặn hết vòng, thử lại theo backoff, hay chốt."""
        now = time.time() if now is None else float(now)
        verdict = str((out or {}).get("verdict") or "unknown")
        if verdict not in ("pass", "needs_changes", "unknown"):
            verdict = "unknown"
        with self._Tx(self) as c:
            a = c.execute("SELECT a.* FROM actions a JOIN goals g ON g.id=a.goal_id WHERE a.id=? AND g.brain_id=?",
                          (action_id, p.brain_id)).fetchone()
            r = c.execute("SELECT * FROM reviews WHERE action_id=?", (action_id,)).fetchone()
            if a is None or r is None:
                raise ScopeError("lượt review không tồn tại trong brain này")
            if r["status"] != "running":
                return {"recorded": False, "status": r["status"], "review_id": r["id"]}
            g = c.execute("SELECT * FROM goals WHERE id=?", (r["goal_id"],)).fetchone()
            team = self._team_row(c, r["goal_id"])
            it = json.loads(a["intent_json"] or "{}")
            reason = str((out or {}).get("reason_code") or "")
            if it.get("review_id") != r["id"] or it.get("bundle_ref") != r["bundle_ref"]:
                reason = "review_mismatch"
            else:
                rv = c.execute("SELECT config_version FROM resonance_agents WHERE agent_key=?",
                               (r["reviewer_agent_key"],)).fetchone()
                if (str(current_bundle_ref or "") != r["bundle_ref"] or team is None or g["status"] != "active"
                        or int(g["revision"]) != int(r["revision"]) or rv is None
                        or int(rv["config_version"]) != int(r["reviewer_config_version"])):
                    reason = "stale"
            final = "done" if verdict in ("pass", "needs_changes") else "failed"
            # Chẩn đoán của lượt engine (provider, model, usage, lỗi gốc) chỉ để truy vết ở pilot; không dự phần quyết định.
            dg = (out or {}).get("diag") or {}
            diag = {k: dg[k] for k in ("engine", "usage", "tool_calls_observed", "engine_error_code",
                                       "engine_error_detail") if dg.get(k) not in (None, "", {}, [])}
            c.execute("UPDATE reviews SET status=?, verdict=?, reason_code=?, criteria_json=?, fixes=?, evidence_id=?, "
                      "finished_at=? WHERE id=? AND status='running'",
                      (final, verdict, reason[:40], _j((out or {}).get("criteria") or []),
                       str((out or {}).get("fixes") or "")[:4000], str((out or {}).get("evidence_id") or ""), now, r["id"]))
            c.execute("UPDATE actions SET status=?, receipt_json=?, lease_until=NULL, updated_at=? WHERE id=? AND "
                      "status='running'",
                      ("succeeded" if final == "done" else "failed",
                       _j({"action_id": action_id, "review_id": r["id"], "verdict": verdict, "reason_code": reason,
                           "evidence_ids": [out.get("evidence_id")] if (out or {}).get("evidence_id") else [],
                           **diag, **({"error_code": reason or "unknown"} if final == "failed" else {})}), now, action_id))
            c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) "
                      "VALUES(?,?,?,?,?,?,?)", (r["goal_id"], int(r["revision"]), "review_recorded", "host",
                                                _j({"review_id": r["id"], "verdict": verdict, "reason_code": reason,
                                                    "bundle_ref": r["bundle_ref"]}), "host", now))
            c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=? AND run_state='running'",
                      (now, r["goal_id"]))
            nxt = ""
            if reason not in ("review_mismatch", "stale") and team is not None and g["status"] == "active":
                nxt = self._after_review(c, g, team, r, verdict, reason, now)
            elif g["status"] == "active":
                # Kết luận không dùng được: thức một lần (chỉ kiểm) để xét lại theo bộ ghim HIỆN TẠI, không gọi model.
                self._reason_event(c, g["id"], g["brain_id"], "review_done", f"rd:{r['id']}", int(g["revision"]))
            self._drop_idle_action_recovery(c, r["goal_id"], now)
            self._recompute_wake(c, r["goal_id"])
            return {"recorded": True, "review_id": r["id"], "verdict": verdict, "reason_code": reason, "next": nxt}

    def _after_review(self, c, g, team, r, verdict: str, reason: str, now: float) -> str:
        """Bước kế tiếp sau một kết luận HỢP LỆ, trong giao dịch ghi kết luận."""
        gid, rev, brain = g["id"], int(g["revision"]), g["brain_id"]
        if verdict == "pass":
            # Lý do chỉ kiểm (lớp CHECK): lần thức kế tiếp đánh giá lại và chốt theo kết luận, không gọi model.
            self._reason_event(c, gid, brain, "review_done", f"rd:{r['id']}", rev)
            return "settle"
        if verdict == "needs_changes":
            k = self._rounds(c, gid, rev)            # đã gồm hàng vừa ghi (mục 5.4: đếm SAU khi ghi)
            if k <= int(team["max_rounds"]):
                self._reason_event(c, gid, brain, "review_changes", f"rc:{r['id']}", rev)
                c.execute("UPDATE goals SET run_state='waiting', block_reason='review_changes', updated_at=? WHERE id=?",
                          (now, gid))
                return "changes"
            self._team_block(c, g, "review_rounds", "goal.review_exhausted", {"rounds": k}, f"review_exhausted:{rev}",
                             now)
            return "rounds"
        return self._after_unknown(c, g, team, r["bundle_ref"], r["id"], reason, now)

    def _after_unknown(self, c, g, team, bundle_ref: str, review_id: str, reason: str, now: float) -> str:
        """Kết luận `unknown` (mục 6.4): lỗi cố định thì chờ người xử lý; lỗi tạm thời thử lại theo backoff khi số lần
        TÍNH của bộ ghim còn dưới trần và vai review còn ít nhất hai lượt (lượt cuối giữ cho bản sau tin mới)."""
        gid, rev = g["id"], int(g["revision"])
        if reason in REVIEW_FIXED:
            self._team_block(c, g, "review_input", "goal.review_blocked", {"code": reason},
                             f"review_input:{bundle_ref}", now)
            return "input"
        n = self._charged(c, bundle_ref)
        tc = c.execute("SELECT cap, used FROM team_calls WHERE goal_id=? AND role='reviewer'", (gid,)).fetchone()
        role_left = max(0, int(tc["cap"]) - int(tc["used"])) if tc else 0
        left = min(role_left, max(0, int(g["budget_calls"]) - int(g["calls_used"])))
        if n < REVIEW_MAX_CHARGED and left > int(HB.POLICY["AUTO_RESERVE_CALLS"]):
            self._reason_event(c, gid, g["brain_id"], "review_retry", f"rr:{review_id}", rev,
                               due_at=HB.error_due(n, now))
            c.execute("UPDATE goals SET run_state='waiting', block_reason='review_retry', updated_at=? WHERE id=?",
                      (now, gid))
            return "retry"
        self._team_block(c, g, "review_unknown", "goal.review_blocked",
                         {"code": "review_unknown", "charged": n, "reviewer_left": role_left},
                         f"review_unknown:{bundle_ref}", now)
        return "unknown"

    @staticmethod
    def _drop_idle_action_recovery(c, goal_id: str, now: float) -> None:
        """Hẹn `action_recovery` (chỉ đối soát bằng code) không mang mã hành động. Khi mục tiêu không còn hành động nào
        `running` thì không còn gì để đối soát: bỏ hẹn, để lịch vật lý đúng giờ của nghĩa vụ thật (ví dụ backoff)."""
        if c.execute("SELECT 1 FROM actions WHERE goal_id=? AND status='running' LIMIT 1", (goal_id,)).fetchone():
            return
        c.execute("UPDATE wake_reasons SET state='superseded', settled_at=? WHERE goal_id=? AND origin='timer' AND "
                  "state='pending' AND code='action_recovery'", (now, goal_id))

    @staticmethod
    def _team_block(c, g, code: str, notify: str, payload: dict, idem: str, now: float) -> None:
        c.execute("UPDATE goals SET run_state='blocked', block_reason=?, updated_at=? WHERE id=?", (code, now, g["id"]))
        c.execute("INSERT INTO goal_events(goal_id,revision,kind,source,payload_json,by,created_at) VALUES(?,?,?,?,?,?,?)",
                  (g["id"], int(g["revision"]), "run.blocked", "host", _j({"reason": code, **payload}), "host", now))
        c.execute("INSERT OR IGNORE INTO outbox(goal_id,kind,payload_json,created_at,idem) VALUES(?,?,?,?,?)",
                  (g["id"], notify, _j({"revision": int(g["revision"]), "reason": code, **payload}), now, idem))

    def review_interrupted(self, p: Principal, action_id: str, code: str = "interrupted",
                           now: Optional[float] = None) -> dict:
        """Đối soát lượt review dở (khởi động lại, khoá đã hết) hay bị huỷ khi engine CÓ THỂ đã chạy (mục 5.6): hàng
        `failed`, `charged` giữ 1 (vẫn tính lượt và tính lần), hành động `failed`. Chỉ code, không gọi model; SAU đó mới
        xét luật thử lại (backoff, trần, lượt còn). Chạy lặp không làm gì thêm."""
        now = time.time() if now is None else float(now)
        with self._Tx(self) as c:
            a = c.execute("SELECT a.* FROM actions a JOIN goals g ON g.id=a.goal_id WHERE a.id=? AND g.brain_id=?",
                          (action_id, p.brain_id)).fetchone()
            if a is None or a["kind"] != "review":
                return {"ok": False}
            cur = c.execute("UPDATE actions SET status='failed', receipt_json=?, lease_until=NULL, updated_at=? WHERE id=? "
                            "AND status='running'",
                            (_j({"action_id": action_id, "status": "failed", "reconciled": code == "interrupted",
                                 "error_code": code,
                                 "error_detail": "lượt review dừng giữa chừng; engine có thể đã chạy nên lượt vẫn tính"}),
                             now, action_id))
            if cur.rowcount != 1:
                return {"ok": False}
            r = c.execute("SELECT * FROM reviews WHERE action_id=?", (action_id,)).fetchone()
            nxt = ""
            c.execute("UPDATE goals SET run_state='ready', block_reason='', updated_at=? WHERE id=? AND run_state='running'",
                      (now, a["goal_id"]))
            if r is not None and r["status"] == "running":
                c.execute("UPDATE reviews SET status='failed', verdict='unknown', reason_code=?, finished_at=? WHERE id=?",
                          (code, now, r["id"]))
                g = c.execute("SELECT * FROM goals WHERE id=?", (a["goal_id"],)).fetchone()
                team = self._team_row(c, a["goal_id"])
                if team is not None and g["status"] == "active" and int(g["revision"]) == int(r["revision"]):
                    nxt = self._after_unknown(c, g, team, r["bundle_ref"], r["id"], code, now)
                elif g["status"] == "active":
                    self._reason_event(c, g["id"], g["brain_id"], "review_done", f"rd:{r['id']}", int(g["revision"]))
            self._drop_idle_action_recovery(c, a["goal_id"], now)
            self._recompute_wake(c, a["goal_id"])
            return {"ok": True, "next": nxt}
