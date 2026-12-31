"""Tab Công việc của một trợ lý ở trang Cộng sự (0.142.0).

Gom việc của MỘT trợ lý (theo `agent_key` bền, trong đúng một brain) từ ba nguồn, đọc thẳng bản ghi gốc, không sao chép:
- **Nhóm** (`kanban.sqlite3` làn `team` + bước trong `team.sqlite3`): việc giao thẳng cho trợ lý, việc trợ lý điều phối,
  và việc trợ lý chỉ làm một bước con, hỗ trợ hay tổng hợp (người làm bước con cũng thấy việc liên quan).
- **Chat riêng** (Kanban thường): việc xếp hàng từ cuộc chat riêng với trợ lý (`chat_id` là phiên `agent:<slug>` đã ghim
  đúng mã), và việc giao bằng nút Giao việc ở chính tab này (khoá idempotency `agent:<mã>:<slug>:...:<nonce>`).
- **Auto** (mục tiêu Cộng hưởng, `resonance.sqlite3`): mục tiêu của trợ lý, cùng mục tiêu cũ trợ lý đang là người review.
  Owner 16/11/2026: also every run the assistant started by itself (looking around, reviewing a reaction or itself,
  weighing a message to the owner), read from the very ledger rows the "tự làm N lần hôm nay" number counts
  (`agent_budget.runs`), so the number and the tab cannot disagree. One card per run, with what it ended in.
- **Workflow** (`workflow_runs.sqlite3`, owner 08/11/2026): runs where the assistant did at least one step. The tab used
  to stay empty while a workflow ran the assistant's step. Steps carry `agent_slug`/`agent_key` since then; older runs
  hold the display name only and are not listed (a name is not a safe way to tell assistants apart).
- **Việc định kỳ** (`schedule`, 2026-12-02): reminders and loops that run as the assistant (their `agent` field, the same
  slug the Tasks page reads for its badge). A recurring job of the website assistant ran on the Tasks page under that
  assistant's name and never showed in its own tab.

Mỗi việc rơi vào đúng một trong bốn ngăn: `running` (Đang làm), `waiting` (Đang chờ), `needs_you` (Cần bạn), `done`
(Đã xong). Không có phần trăm giả: tiến độ là số bước thật của việc nhóm.

Vai của trợ lý trong việc chỉ có bốn: `coordinator` (Điều phối), `worker` (Thực hiện), `helper` (Hỗ trợ), `verifier`
(Kiểm chứng); mục tiêu cũ trợ lý là người review cố định mang `verifier_legacy`.

Mỗi thẻ có `next`: bước kế tiếp tính ở server (mã + tham số, giao diện đọc bằng lời): vị trí trong hàng của nhóm, đang chờ
trợ lý xong việc ở nhóm khác, chờ bạn kèm lý do, bật AI tự vận hành, bấm Tiếp tục.

Danh sách lọc theo nguồn (`source`) và ngăn (`bucket`), phân trang bằng `cursor` (vị trí) và `limit`. Lịch sử đã xong
đọc theo cửa sổ vừa đủ cho trang đang xem, nên không có trần cố định giấu việc: trang sau đọc rộng hơn.

Giao việc (`assign`) tạo MỘT việc Kanban gắn mã trợ lý (hay một việc nhóm giao cho trợ lý, qua đúng máy nhóm). Việc
kiểm chứng mang `v` trong khoá idempotency (bền suốt đời việc) cùng mục được kiểm. Không tạo gì khi chỉ đọc; chat
thường không tự sinh việc.
"""
from __future__ import annotations

import re
import time
from typing import Any, Optional

import localefmt

# Auto goals blocked by the background engine, and the dead-end blocks that close by themselves. Copies of
# resonance.ENGINE_BLOCKS and GoalStore.STUCK_REASONS / STUCK_CLOSE_S (kept light: this module does not import the
# store); tests/python/test_agent_jobs_stuck.py keeps them equal.
ENGINE_BLOCKS = ("engine_blocked", "engine_build")
STUCK_REASONS = ("engine_blocked", "engine_build", "budget", "budget_maker", "budget_reviewer")
STUCK_CLOSE_DAYS = 3

BUCKETS = ("running", "waiting", "needs_you", "done")
SOURCES = ("team", "chat", "auto", "workflow", "schedule")
ROLES = ("coordinator", "worker", "helper", "verifier", "verifier_legacy")
RESULT_CHARS = 280
PAGE = 30
MAX_PAGE = 100
# Lịch sử tối thiểu đọc mỗi nguồn (cửa sổ thật = vị trí trang + cỡ trang + 1, xem `collect`).
TEAM_HISTORY = 30
GOAL_LIMIT = 40
# 0.191.1: the status dot on an assistant's avatar turns green for a job that finished within this window (seconds),
# reading only the few newest finished jobs of each source.
DONE_FRESH = 24 * 3600
FRESH_WINDOW = 3
# Trần của chính kho Kanban (list_tasks). Việc xong quá hạn tự rời bảng (archived), nên tập còn sống vốn nhỏ.
KANBAN_LIMIT = 5000

_TEAM_BUCKET = {"team_running": "running", "team_queued": "waiting", "team_blocked": "needs_you", "done": "done",
                "cancelled": "done"}
_KANBAN_BUCKET = {"running": "running", "triage": "waiting", "todo": "waiting", "ready": "waiting",
                  "review": "needs_you", "blocked": "needs_you", "done": "done", "cancelled": "done"}
_ORDER = {b: i for i, b in enumerate(("needs_you", "running", "waiting", "done"))}
_RUN_BUCKET = {"running": "running", "waiting": "needs_you", "done": "done", "error": "done"}
# A run still "running" this long after it started was cut off (the server stopped mid-run, so nothing closed it): the
# tab says so under Needs you instead of showing it In progress for ever. No workflow step runs anywhere near this long.
STALE_RUN = 6 * 3600


def _excerpt(text: Any, n: int = RESULT_CHARS) -> str:
    # 2026-12-14: split and join squeeze whitespace exactly as the pattern `\s+` did (the same set of characters),
    # about twenty times faster. On a page of jobs the pattern was a sixth of the time.
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _uniq(xs: list) -> list:
    return list(dict.fromkeys(x for x in xs if x))


# ───────────── lời giao việc: yêu cầu, tiêu chí xong, kiểm chứng ─────────────
# Team jobs can be reopened in a different language. Recognize both generations of stored briefs.
VERIFY_LINE = "Loại việc: Kiểm chứng"
LINK_PREFIX = "Kiểm chứng cho:"
CRITERIA_PREFIX = "Tiêu chí xong:"
_LINK_RE = re.compile(r"^(?:" + re.escape(LINK_PREFIX) + r"|Verify:) .*\(((?:goal|team|kanban):[A-Za-z0-9_-]+)\)\s*$", re.M)
_LINK_TOKEN_RE = re.compile(r"^(goal|team|kanban):([A-Za-z0-9_-]{1,64})$")


def brief(text: str, criteria: str = "", kind: str = "task", link: Optional[dict] = None) -> str:
    """Nội dung việc: yêu cầu trước (việc nhóm lấy đầu tin làm tiêu đề), rồi kiểu việc, mục được kiểm, tiêu chí xong."""
    out = [str(text or "").strip()]
    tail = []
    if kind == "verify":
        tail.append(localefmt.reply_text(VERIFY_LINE, "Job type: Verification"))
        if link and link.get("id"):
            title = re.sub(r"\s+", " ", str(link.get("title") or "")).strip()[:140] or link["id"]
            tail.append(f"{localefmt.reply_text(LINK_PREFIX, 'Verify:')} {title} ({link['id']})")
    c = str(criteria or "").strip()
    if c:
        tail.append(f"{localefmt.reply_text(CRITERIA_PREFIX, 'Done criteria:')}\n{c}")
    if tail:
        out.append("\n".join(tail))
    return "\n\n".join(out)


def parse_brief(text: Any) -> dict:
    """{kind, link} đọc ngược từ nội dung việc (việc nhóm)."""
    s = str(text or "")
    kind = "verify" if any(line.strip() in (VERIFY_LINE, "Job type: Verification") for line in s.splitlines()) else "task"
    m = _LINK_RE.search(s)
    return {"kind": kind, "link": m.group(1) if m else ""}


def clean_link(token: Any) -> str:
    """Mã mục được kiểm (`goal:<id>`, `team:<id>`, `kanban:<id>`), rỗng nếu không hợp lệ."""
    t = str(token or "").strip()
    return t if _LINK_TOKEN_RE.match(t) else ""


def resolve_link(token: str, root: str, *, tasks=None, goals=None, principal=None) -> Optional[dict]:
    """{id, title, owner_key, open} của mục được kiểm, chỉ trong đúng brain. None khi không còn hay khác brain."""
    m = _LINK_TOKEN_RE.match(str(token or ""))
    if not m:
        return None
    kind, ident = m.group(1), m.group(2)
    try:
        if kind == "goal" and goals is not None:
            g = goals.get(principal, ident)
            if g is None:
                return None
            owner = ""
            try:
                owner = goals.goal_agent_key(principal, ident) or ""
            except Exception:  # noqa: BLE001
                owner = ""
            return {"id": token, "title": _excerpt(getattr(g, "understanding", "") or getattr(g, "request_ref", "")
                                                   or ident, 140),
                    "owner_key": owner,
                    "open": {"kind": "chat", "session_id": getattr(g, "session_id", "") or "", "goal_id": ident}}
        if kind in ("team", "kanban") and tasks is not None:
            t = tasks.get_task(ident)
            if not t or str(t.get("brain_root") or "") != str(root):
                return None
            if (kind == "team") != (t.get("lane") == "team"):
                return None
            if kind == "team":
                return {"id": token, "title": t.get("title") or "", "owner_key": t.get("assignee_key") or "",
                        "open": {"kind": "team", "team_id": t.get("team_id") or "", "task_id": ident}}
            chat = str(t.get("chat_id") or "")
            sid = chat[4:] if chat.startswith("web:") else ""
            return {"id": token, "title": t.get("title") or "", "owner_key": assigned_key(t) or "",
                    "open": {"kind": "chat", "session_id": sid} if sid else {"kind": "work", "task_id": ident}}
    except Exception:  # noqa: BLE001
        return None
    return None


# ───────────── các nguồn ─────────────

def _blocked_on(agent_key: str, task: dict, steps: list) -> bool:
    """Whether a blocked team job waits on this member. A step waiting for the owner's approval (`waiting_owner`) names
    its member; a block of the whole job (a question, the acceptance review, a cap) belongs to the job's assignee, else
    its coordinator. A job with neither still counts for every member, as before."""
    waiting = {s.get("agent_key") for s in steps if s.get("status") == "waiting_owner"}
    if waiting:
        return agent_key in waiting
    owner = task.get("assignee_key") or task.get("coordinator_key")
    return not owner or owner == agent_key


def _team_rows(team_ids: list, teams, tasks, window: int, memo: Optional[dict]) -> dict:
    """{team_id: (queue, jobs to show, whether more finished jobs exist, {job id: steps})} of the given teams.

    `memo` (2026-12-14) is shared by one request that asks about several assistants: each team is read once instead
    of once per member. Counting the jobs of 12 assistants in 300 teams took 6 s; a team has the same queue whichever
    member asks. The steps of every job of every team asked for come in ONE read of the team store: one read per
    team opened that store a hundred times for an assistant in a hundred teams."""
    out, fresh = {}, []
    for team_id in team_ids:
        key = (team_id, window)
        if memo is not None and key in memo:
            out[team_id] = memo[key]
            continue
        q = tasks.team_queue(team_id)
        hist, more = [], False
        if window > 0:
            hist = list(tasks.team_history(team_id, window + 1))
            if len(hist) > window or len(hist) >= 500:
                hist, more = hist[:window], True
        rows = list(q.get("running") or []) + list(q.get("waiting") or []) + list(q.get("blocked") or []) + hist
        fresh.append((team_id, q, rows, more))
    ids = [t["id"] for _tid, _q, rows, _more in fresh for t in rows]
    many = getattr(teams, "steps_of", None)
    steps = (many(ids) if callable(many) else {i: teams.steps(i) for i in ids}) if ids else {}
    for team_id, q, rows, more in fresh:
        got = (q, rows, more, {t["id"]: steps.get(t["id"]) or [] for t in rows})
        out[team_id] = got
        if memo is not None:
            memo[(team_id, window)] = got
    return out


def team_live(agents: dict, root: str, teams, tasks, since: float) -> Optional[dict]:
    """What `_team_jobs` needs to count the work in hand of every assistant of a brain, read in a few queries:
    {"teams": {agent_key: its teams}, "rows": {team_id: (queue, jobs, steps of those jobs)}}. "rows" holds only the
    teams with a job still open or one finished since `since`: the others add nothing to a count that drops older
    finished jobs (collect with history=False and done_since). None when the stores cannot answer in bulk.

    2026-12-14: counting the jobs of every assistant read each team's queue, history and steps one team at a time,
    so the badges on the assistants' cards slowed down with every team made, busy or not."""
    read = getattr(tasks, "team_live_rows", None)
    if teams is None or not callable(read):
        return None
    keys = list(dict.fromkeys(k for k in agents.values() if k))
    many_teams = getattr(teams, "teams_of_agents", None)
    listed = many_teams(keys) if callable(many_teams) else {key: teams.teams_of_agent(key) for key in keys}
    mine = {key: [t for t in listed.get(key) or [] if t.get("brain_id") == root] for key in keys}
    got = read([t["team_id"] for ts in mine.values() for t in ts], since, FRESH_WINDOW)
    rows = {tid: (g["queue"], list(g["queue"].get("running") or []) + list(g["queue"].get("waiting") or [])
                  + list(g["queue"].get("blocked") or []) + list(g["history"])) for tid, g in got.items()}
    ids = [t["id"] for _q, jobs in rows.values() for t in jobs]
    many = getattr(teams, "steps_of", None)
    steps = many(ids) if callable(many) else {i: teams.steps(i) for i in ids}
    return {"teams": mine, "rows": {tid: (q, jobs, {t["id"]: steps.get(t["id"]) or [] for t in jobs})
                                    for tid, (q, jobs) in rows.items()}}


def _team_jobs(agent_key: str, root: str, teams, tasks, window: int = TEAM_HISTORY, flags: Optional[dict] = None,
               memo: Optional[dict] = None, ahead: Optional[dict] = None) -> list:
    out = []
    if teams is None:
        return out
    busy = None
    try:
        busy = teams.busy_of(agent_key)
    except Exception:  # noqa: BLE001
        busy = None
    busy_name = ""
    if busy:
        bt = teams.get(busy.get("team_id")) or {}
        busy_name = bt.get("ai_name") or ""
    known = ahead["teams"].get(agent_key) if ahead is not None else None
    mine = [t for t in (known if known is not None else teams.teams_of_agent(agent_key)) if t.get("brain_id") == root]
    read = {} if ahead is not None else _team_rows([t["team_id"] for t in mine], teams, tasks, window, memo)
    for team in mine:
        if ahead is not None:
            if team["team_id"] not in ahead["rows"]:
                continue        # nothing open, nothing just finished: no job of this team is counted
            (q, rows, steps_by), more = ahead["rows"][team["team_id"]], False
        else:
            q, rows, more, steps_by = read[team["team_id"]]
        waiting_pos = {t["id"]: i + 1 for i, t in enumerate(q.get("waiting") or [])}
        if more and flags is not None:
            flags["done_more"] = True
        for task in rows:
            steps = steps_by.get(task["id"]) or []
            mine = [s for s in steps if s.get("agent_key") == agent_key]
            verify = parse_brief(task.get("intent")) if task.get("assignee_key") == agent_key else {"kind": "task"}
            roles = []
            if task.get("coordinator_key") == agent_key or any(s["kind"] in ("plan", "synthesize") for s in mine):
                roles.append("coordinator")
            if task.get("assignee_key") == agent_key or any(s["kind"] == "work" for s in mine):
                roles.append("verifier" if verify["kind"] == "verify" else "worker")
            if any(s["kind"] == "help" for s in mine):
                roles.append("helper")
            roles = _uniq(roles)
            if not roles:
                continue
            live_steps = [s for s in steps if s.get("status") != "cancelled"]
            st = str(task.get("status") or "")
            name = team.get("ai_name") or ""
            reason = _excerpt(task.get("block_reason"), 200) if st == "team_blocked" else ""
            nxt = None
            if st == "team_queued":
                if busy and busy.get("team_id") != team["team_id"]:
                    nxt = {"code": "busy", "team": busy_name}
                else:
                    nxt = {"code": "queue", "n": waiting_pos.get(task["id"]), "team": name}
            elif st == "team_blocked":
                nxt = {"code": "needs_you", "reason": reason}
            bucket = _TEAM_BUCKET.get(st, "waiting")
            if st == "team_blocked" and not _blocked_on(agent_key, task, live_steps):
                # Issue 1950: one blocked job is one thing for the owner to do. It counts under "Needs you" for the
                # member it waits on; the other members of the job see it as waiting.
                bucket = "waiting"
            live = st in ("team_queued", "team_running", "team_blocked")
            out.append({
                "id": f"team:{task['id']}", "source": "team", "source_id": team["team_id"],
                "source_label": name, "title": task.get("title") or "", "status": st,
                "bucket": bucket, "roles": roles, "kind": verify["kind"],
                "link_token": verify.get("link") or "",
                "progress": {"done": sum(1 for s in live_steps if s.get("status") == "done"), "total": len(live_steps)},
                "my_steps": [{"kind": s["kind"], "status": s["status"]} for s in mine],
                "result": _excerpt(task.get("result")) if st == "done" else "",
                "reason": reason, "next": nxt,
                "queue_pos": waiting_pos.get(task["id"]), "cancelled": st == "cancelled",
                "updated_at": float(task.get("updated_at") or 0),
                "open": {"kind": "team", "team_id": team["team_id"], "task_id": task["id"]},
                "cancel": {"kind": "team", "team_id": team["team_id"], "task_id": task["id"]} if live else None,
                # Ưu tiên trong hàng của nhóm: route gốc của nhóm, CAS theo phiên bản hàng đợi.
                "priority": {"kind": "team", "team_id": team["team_id"], "task_id": task["id"],
                             "on": task.get("team_prio") is None, "version": int(q.get("version") or 0)}
                if st in ("team_queued", "team_blocked") else None,
            })
    return out


def _chat_sessions(agent_key: str, slug: str, brain_keys: Any, sessions, goals) -> dict:
    """{session_id: tiêu đề} các phiên chat riêng thuộc ĐÚNG mã này: phiên đã ghim mã khác (trợ lý cũ cùng slug) bị
    loại; phiên chưa ghim thì nhận theo slug (chưa có lượt nào gắn mã)."""
    out = {}
    if sessions is None or not slug:
        return out
    rows = sessions.list_sessions(limit=200, brain=brain_keys, include_archived=True, channel=f"agent:{slug}")
    pins: dict = {}
    if goals is not None and rows:
        # Một lần đọc cho mọi phiên (review trước phát hành 0.142.0): đọc từng phiên mở hàng trăm kết nối.
        try:
            if hasattr(goals, "session_pins"):
                pins = goals.session_pins([s["id"] for s in rows])
            else:
                pins = {s["id"]: (goals.session_pin(s["id"]) or {}).get("agent_key") for s in rows}
        except Exception:  # noqa: BLE001
            pins = {}
    for s in rows:
        pin = pins.get(s["id"])
        if pin and pin != agent_key:
            continue
        out[s["id"]] = s.get("title") or ""
    return out


def report_session(agent_key: str, slug: str, brain_keys: Any, sessions, goals) -> Optional[str]:
    """Phiên chat riêng nhận báo cáo của việc giao bằng nút Giao việc: phiên CHƯA lưu trữ của đúng mã này, ưu tiên phiên đã
    có tin (phiên trống là phiên trang tạo sẵn khi bấm vào trợ lý). Không có thì None, người gọi mở phiên mới."""
    if sessions is None or not slug:
        return None
    rows = sessions.list_sessions(limit=50, brain=brain_keys, channel=f"agent:{slug}")
    pins: dict = {}
    if goals is not None and rows and hasattr(goals, "session_pins"):
        try:
            pins = goals.session_pins([r["id"] for r in rows])
        except Exception:  # noqa: BLE001
            pins = {}
    mine = [r for r in rows if not pins.get(r["id"]) or pins.get(r["id"]) == agent_key]
    with_msgs = [r for r in mine if int(r.get("msg_count") or 0) > 0]
    pick = (with_msgs or mine or [None])[0]
    return pick["id"] if pick else None


# ───────────── what a "Needs you" job asks of the owner ─────────────
# 2026-12-09: a Needs you card used to show "Waiting for you: <the first 200 characters of the result>" with only Open
# and Cancel. The owner could not tell a question from a failed automatic check or a result to approve, a question
# placed at the end of a long result was cut off, and the buttons that resolve each case lived only on the Tasks page.
# `ask` names the case and carries what the owner needs to decide; the tab draws the matching buttons.
ACCEPTANCE_FAILED = "acceptance_failed"      # task_store.ACCEPTANCE_FAILED (this module does not import the store)
NEEDS_INPUT = "[[NEEDS_INPUT]]"
_NEEDS_INPUT_LINE = re.compile(r"^[\s>#*_`\-•|]*" + re.escape(NEEDS_INPUT), re.MULTILINE)
ASK_CHARS = 600
ASK_DID_CHARS = 600       # "Done so far": the card shows three lines and a Show all button
ACCEPTANCE_POINTS = 3
_MD_MARK = re.compile(r"\*\*|__|`+|^\s{0,3}#{1,6}\s+|^\s*>\s?", re.MULTILINE)
_POINT_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def acceptance_points(why: Any, limit: int = ACCEPTANCE_POINTS) -> list:
    """The checker's reason as at most `limit` short points: its own lines or bullets, else its sentences. Same rule as
    tasks.acceptance_points (the bell message), kept equal by tests/python/test_agent_jobs_ask.py."""
    text = str(why or "").strip()
    if not text:
        return []
    lines = [_POINT_BULLET.sub("", x).strip() for x in text.splitlines()]
    lines = [x for x in lines if x]
    if len(lines) <= 1:
        lines = [x.strip() for x in re.split(r"(?<=[.!?;])\s+", lines[0] if lines else text) if x.strip()]
    return [x if len(x) <= 240 else x[:239].rstrip() + "…" for x in lines[:limit]]


def plain_did(text: Any, n: int = ASK_DID_CHARS) -> str:
    """What a job did, for the card: markdown marks dropped (2026-12-15: the card showed raw `**`), one paragraph,
    cut at the end of a sentence when there is one in the second half, else at a word."""
    t = " ".join(_MD_MARK.sub("", str(text or "")).split())
    if len(t) <= n:
        return t
    cut = t[:n]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind(".\u00a0"))
    if end >= n // 2:
        return cut[:end + 1]
    space = cut.rfind(" ")
    return (cut[:space] if space >= n // 2 else cut[:n - 1]).rstrip(" ,;:") + "…"


def check_points(meta: Any, reason: Any) -> list:
    """The failed check's points for the card, `{"text", "detail", "minor"}`: the checker's own (stored since
    2026-12-15), else the reason split into lines or sentences (a job checked before that)."""
    stored = (meta or {}).get("acceptance_points") if isinstance(meta, dict) else None
    out = []
    for p in stored if isinstance(stored, list) else []:
        if isinstance(p, dict) and str(p.get("text") or "").strip():
            out.append({"text": str(p["text"]).strip(), "detail": str(p.get("detail") or "").strip(),
                        "minor": p.get("minor") is True})
    return out or [{"text": x, "detail": "", "minor": False} for x in acceptance_points(reason)]


def _split_needs_input(result: Any) -> tuple:
    """(what the job did, the question) of a result that asks for a person: the question runs from the LAST line that
    starts with [[NEEDS_INPUT]] to the end, the work done is the text before it. ("", "") without the marker."""
    text = str(result or "")
    last = None
    for last in _NEEDS_INPUT_LINE.finditer(text):
        pass
    if last is None:
        return "", ""
    question = re.sub(r"^[\s*_`:|\-]+", "", text[last.end():]).strip()
    return text[:last.start()].strip(), question


def ask_of(task: dict) -> dict:
    """What a Kanban job in Needs you asks of the owner. `kind`:

    - "question": the worker asked one question. `via` "answer" (blocked on needs_input, POST /kanban/task/answer) or
      "followup" (an older job that finished with the marker, POST /kanban/task/followup).
    - "check": the automatic check failed. `points` are the checker's remarks; keep it or send it back to fix.
    - "review": done, waiting for approval.
    - "permission": it needs leave to act outside for real.
    - "stuck": blocked by something else (a plan limit, a technical hitch). `text` only for a limit, whose reason is
      already written for people; a raw error stays out of the card.

    `did` is what the worker produced, so the owner can decide without opening the job."""
    st = str(task.get("status") or "")
    block = str(task.get("block_kind") or "")
    meta = task.get("metadata") or {}
    result = str(task.get("result") or "")
    reason = str(task.get("block_reason") or "").strip()
    out = {"task_id": str(task.get("id") or "")}
    if st == "blocked" and block == "needs_input":
        qa = [x for x in (meta.get("qa") or []) if isinstance(x, dict)]
        open_q = str(qa[-1].get("q") or "").strip() if qa and not qa[-1].get("a") else ""
        did, from_result = _split_needs_input(result)
        # The stored question is one line picked from the result (tasks._needs_input_reason); the result itself holds
        # the whole question from the marker on, so the longer of the two is shown.
        question = from_result if len(from_result) > len(open_q) else open_q
        out.update(kind="question", via="answer", text=_excerpt(question or reason, ASK_CHARS),
                   did=plain_did(did))
    elif st == "blocked" and block == ACCEPTANCE_FAILED:
        out.update(kind="check", points=check_points(meta, reason), did=plain_did(result),
                   retried=int(meta.get("acceptance_fixes") or 0) > 0)
    elif st == "blocked" and block == "capability":
        out.update(kind="permission")
    elif st == "review":
        out.update(kind="review", did=plain_did(result))
    elif st == "done":
        did, question = _split_needs_input(result)
        out.update(kind="question", via="followup", text=_excerpt(question or result, ASK_CHARS),
                   did=plain_did(did))
    else:
        out.update(kind="stuck", text=_excerpt(reason, ASK_CHARS) if block == "limit" else "")
    return out


def _kanban_jobs(agent_key: str, slug: str, root: str, brain_keys: Any, tasks, sessions, goals,
                 history: bool = True, rows: Optional[list] = None) -> list:
    out = []
    chats = _chat_sessions(agent_key, slug, brain_keys, sessions, goals)
    board_off = False
    try:
        board_off = tasks.board_mode(root) == "off"
    except Exception:  # noqa: BLE001
        pass
    if rows is None:
        rows = tasks.list_tasks(root, include_archived=False, limit=KANBAN_LIMIT)
    # Mỗi trợ lý chạy MỘT việc giao trực tiếp một lúc (task_store.next_candidate): việc chờ sau một việc đang chạy của
    # cùng trợ lý thì nói rõ là đang chờ việc kia.
    running_mine = [t for t in rows if agent_key and assigned_key(t) == agent_key and t.get("status") == "running"]
    busy = bool(running_mine)
    busy_title = str(running_mine[0].get("title") or "") if running_mine else ""
    for task in rows:
        chat = str(task.get("chat_id") or "")
        sid = chat[4:] if chat.startswith("web:") else ""
        info = parse_assign(task.get("idempotency_key"))
        # Việc giao bằng nút Giao việc mang mã trợ lý trong khoá idempotency (metadata bị ghi đè khi việc chạy xong);
        # việc xếp từ chat riêng nhận theo phiên đã ghim đúng mã.
        if info is not None:
            if info["agent_key"] != agent_key:
                continue
        elif not (sid and sid in chats):
            continue
        st = str(task.get("status") or "")
        bucket = _KANBAN_BUCKET.get(st, "waiting")
        if st == "done" and "[[NEEDS_INPUT]]" in str(task.get("result") or ""):
            bucket = "needs_you"
        if not history and bucket == "done":
            continue
        reason = _excerpt(task.get("block_reason") or (task.get("result") if bucket == "needs_you" else ""), 200) \
            if bucket == "needs_you" else ""
        nxt = None
        if bucket == "waiting":
            if board_off:
                nxt = {"code": "board_off"}
            elif info is not None and busy:
                # 2026-12-09: name the job it waits behind, so the card says what it waits for.
                nxt = {"code": "agent_busy", "title": _excerpt(busy_title, 120)}
            else:
                nxt = {"code": "queued"}
        elif bucket == "needs_you":
            nxt = {"code": "needs_you", "reason": reason}
        ask = ask_of(task) if bucket == "needs_you" else None
        kind = info["kind"] if info else "task"
        out.append({
            "id": f"kanban:{task['id']}", "source": "chat", "source_id": sid,
            "source_label": chats.get(sid, ""), "title": task.get("title") or "", "status": st, "bucket": bucket,
            "roles": ["verifier" if kind == "verify" else "worker"], "kind": kind,
            "link_token": (info or {}).get("link") or "", "progress": None, "my_steps": [],
            "result": _excerpt(task.get("result")) if st in ("done", "review") else "",
            "reason": reason, "next": nxt, "ask": ask,
            # With AI self-running off a queued job never starts by itself: the card offers to run this one now.
            "start": {"task_id": task["id"]} if board_off and bucket == "waiting" else None,
            "queue_pos": None, "board_off": bool(board_off and bucket == "waiting"), "cancelled": st == "cancelled",
            "updated_at": float(task.get("updated_at") or 0),
            "open": {"kind": "chat", "session_id": sid} if sid else {"kind": "work", "task_id": task["id"]},
            "cancel": {"kind": "kanban", "task_id": task["id"]} if st not in ("done", "cancelled", "archived") else None,
            # Kanban chưa có route sửa ưu tiên: không bày nút giả.
            "priority": None,
        })
    return out


def _auto_jobs(agent_key: str, goals, principal, window: int = GOAL_LIMIT, flags: Optional[dict] = None) -> list:
    out = []
    if goals is None:
        return out
    rows = goals.agent_goal_rows(principal, agent_key, max(0, window) + 1)
    done_rows = [g for g in rows if str(g.get("status") or "") != "active"]
    if len(done_rows) > window:
        cut = set(g["id"] for g in done_rows[window:])
        rows = [g for g in rows if g["id"] not in cut]
        if flags is not None:
            flags["done_more"] = True
    for g in rows:
        st, rs = str(g.get("status") or ""), str(g.get("run_state") or "")
        legacy = g.get("role") == "reviewer"
        paused = bool(g.get("paused"))
        if st == "active":
            bucket = "needs_you" if (rs == "blocked" or paused) else "running" if rs == "running" else "waiting"
        else:
            bucket = "done"
        reason = str(g.get("block_reason") or "") if bucket == "needs_you" else ""
        # A card stuck on the background engine names the fix, opens the Models page and offers a real Retry
        # (30/11/2026); before, it only stated the engine could not run, with no button that fixed anything.
        engine = bucket == "needs_you" and not paused and reason in ENGINE_BLOCKS and not legacy
        nxt = None
        if st == "active" and paused and not legacy:
            nxt = {"code": "resume"}
        elif engine:
            nxt = {"code": "engine"}
        elif bucket == "needs_you":
            nxt = {"code": "needs_you", "reason": reason}
        rev = int(g.get("revision") or 0)
        resume = None
        if st == "active" and not legacy and (paused or engine):
            resume = {"goal_id": g["id"], "revision": rev, "label": "retry" if engine and not paused else "resume"}
        stuck = bucket == "needs_you" and not paused and reason in STUCK_REASONS
        out.append({
            "id": f"goal:{g['id']}", "source": "auto", "source_id": g.get("session_id") or "",
            "source_label": "", "title": _excerpt(g.get("understanding") or g.get("request_ref") or g["id"], 140),
            "status": st, "run_state": rs, "bucket": bucket, "roles": ["verifier_legacy" if legacy else "worker"],
            "kind": "task", "link_token": "", "progress": None,
            "my_steps": [], "result": "", "reason": reason, "next": nxt,
            "reason_code": str(g.get("reason_code") or ""), "revision": rev,
            "queue_pos": None, "cancelled": st == "cancelled", "failed": st == "failed",
            "updated_at": float(g.get("updated_at") or 0),
            "open": {"kind": "chat", "session_id": g.get("session_id") or "", "goal_id": g["id"]},
            "cancel": {"kind": "goal", "goal_id": g["id"], "revision": rev} if st == "active" and not legacy else None,
            # Tiếp tục / Thử lại: lệnh `resume` của mục tiêu (route gốc), gửi kèm revision đang hiện.
            "resume": resume,
            "fix": "models" if engine else None,
            # A dead-end block closes by itself after this many days (resonance_store.close_stuck).
            "auto_close_days": STUCK_CLOSE_DAYS if stuck else None,
            "priority": None,
        })
    return out


# A run the assistant started by itself (owner, 16/11/2026: the Auto block said "tự làm 1 lần" while this tab was
# empty). Title by purpose of the ledger row; the dashboard reads the code in words.
_RUN_TITLE = {"scan": "scan", "proactive": "scan", "review": "review", "reaction_review": "reaction_review",
              "judge_batch": "judge"}
_RUN_EVENTS = ("scan", "scan_error", "said", "propose", "enqueue", "self_review", "self_review_error",
               "reaction_review", "reaction_review_error")
_RUN_ERRORS = ("scan_error", "self_review_error", "reaction_review_error")
DID_CHARS = 600


def _run_events(store, agent_key: str, since: float) -> list:
    """Pulse events of the assistant from `since` on, oldest first. A store that never ran a pulse has no such table."""
    import json
    import sqlite3
    from contextlib import closing
    marks = ",".join("?" * len(_RUN_EVENTS))
    try:
        with closing(store._conn()) as c:
            rows = c.execute(f"SELECT context_ref, kind, reason, payload_json, created_at FROM agent_pulse_events "
                             f"WHERE agent_key=? AND created_at>=? AND kind IN ({marks}) ORDER BY id",
                             (agent_key, since, *_RUN_EVENTS)).fetchall()
    except sqlite3.OperationalError:
        return []
    out = []
    for r in rows:
        try:
            payload = json.loads(r["payload_json"] or "{}")
        except ValueError:
            payload = {}
        out.append({"context_ref": r["context_ref"], "kind": r["kind"], "reason": r["reason"] or "",
                    "payload": payload if isinstance(payload, dict) else {}, "at": float(r["created_at"] or 0)})
    return out


def _run_outcome(ev: Optional[dict], side: dict) -> tuple:
    """(outcome, result text, failure reason) of one run from the event that closed it. `side`: the other events the
    same run wrote (kind -> payload). No closing event: nothing is guessed."""
    if ev is None:
        return None, "", ""
    kind, p = ev["kind"], ev["payload"]
    if kind in _RUN_ERRORS:
        return None, "", _excerpt(ev["reason"], 200)
    if kind == "self_review":
        return {"code": "reviewed", "n": int(p.get("applied") or 0)}, "", ""
    if kind != "scan":
        return None, "", ""
    res = p.get("result") if isinstance(p.get("result"), dict) else {}
    did = (side.get("said") or {}).get("did") or []
    did_text = _excerpt("; ".join(str(x) for x in did if x), DID_CHARS) if isinstance(did, list) else ""
    action = res.get("action")
    if did_text:
        # Work the assistant really did is what the owner wants on record, whatever else the run decided.
        return {"code": "did"}, did_text, ""
    if action == "say":
        sent = res.get("message_id") is not None
        return {"code": "said" if sent else "held"}, "", ""
    if action == "propose":
        return {"code": "proposed"}, _excerpt((side.get("propose") or {}).get("title"), 200), ""
    if action == "enqueue":
        return {"code": "enqueued"}, _excerpt((side.get("enqueue") or {}).get("title"), 200), ""
    return {"code": "none"}, "", ""


def _run_jobs(agent_key: str, slug: str, brain_keys: Any, goals, sessions, window: int = GOAL_LIMIT,
              flags: Optional[dict] = None) -> list:
    """One card per run the assistant started by itself, read from the ledger rows the daily number counts
    (`agent_budget.runs`): looking around, reviewing a reaction, reviewing itself, weighing a message to the owner.
    Still going: In progress. Ended: Done, with what it ended in (work done, a message, a proposal, nothing to do);
    broken: Done, marked failed. `window` 0: only the runs still going (the badge on the assistant's card)."""
    out = []
    if goals is None or not agent_key or not hasattr(goals, "_conn"):
        return out
    import agent_budget
    rows = agent_budget.runs(goals, agent_key, max(0, window) + 1)
    finished = [r for r in rows if r["status"] not in ("reserved", "running")]
    if len(finished) > window:
        cut = set(r["id"] for r in finished[window:])
        rows = [r for r in rows if r["id"] not in cut]
        if flags is not None and window > 0:
            flags["done_more"] = True
    if not rows:
        return out
    events = _run_events(goals, agent_key, min(float(r["created_at"] or 0) for r in rows))
    closing_ev, side = {}, {}
    for ev in events:
        cid = ev["payload"].get("call_id")
        if cid is not None:
            closing_ev[int(cid)] = ev
        else:
            # Events of one run share its clock reading and context (the host stamps them with the run's `now`).
            side.setdefault((ev["context_ref"], ev["at"]), {})[ev["kind"]] = ev["payload"]
    chat = None
    for r in rows:
        st, ctx = str(r["status"] or ""), str(r["context_ref"] or "")
        live = st in ("reserved", "running")
        ev = closing_ev.get(int(r["id"]))
        outcome, result, why = _run_outcome(ev, side.get((ctx, float(r["created_at"] or 0)), {}) if ev else {})
        failed = st in ("error", "interrupted")
        opn = None
        if ctx.startswith("team:"):
            opn = {"kind": "team", "team_id": ctx[5:], "task_id": ""}
        elif ctx.startswith("dm:"):
            if chat is None:
                chat = report_session(agent_key, slug, brain_keys, sessions, goals) or ""
            opn = {"kind": "chat", "session_id": chat} if chat else None
        out.append({
            "id": f"run:{r['id']}", "source": "auto", "source_id": ctx, "source_label": "", "title": "",
            "title_code": _RUN_TITLE.get(str(r["purpose"] or ""), "scan"), "status": st,
            "bucket": "running" if live else "done", "roles": [], "kind": "auto_run", "link_token": "",
            "progress": None, "my_steps": [], "outcome": None if (live or failed) else outcome,
            "result": "" if (live or failed) else result, "reason": why if failed else "", "next": None,
            "queue_pos": None, "cancelled": False, "failed": failed,
            "updated_at": float(r["settled_at"] or r["created_at"] or 0), "open": opn,
            # A run is over in minutes and has no cancel route; no fake button.
            "cancel": None, "priority": None,
        })
    return out


def _step_mine(step: dict, slug: str, agent_key: str) -> bool:
    if step.get("agent_slug") != slug:
        return False
    # A step stamped with another key was run by an earlier assistant that had this slug.
    return not (agent_key and step.get("agent_key") and step.get("agent_key") != agent_key)


def _step_state(step: dict) -> str:
    if step.get("error"):
        return "error"
    if step.get("output") or step.get("verified") is not None:
        return "done"
    return "running"


def _workflow_jobs(agent_key: str, slug: str, root: str, runs, window: int = GOAL_LIMIT,
                   flags: Optional[dict] = None, steps_of=None, now: Optional[float] = None) -> list:
    """One card per workflow run the assistant took part in. Bucket from the run: running, waiting (for review: Needs
    you), done, error (Done, marked failed). `steps_of(workflow_slug)`: the workflow's step count, for "2/4 steps"."""
    out = []
    if runs is None or not slug:
        return out
    rows = runs.runs_of_agent(root, slug, finished_limit=max(0, window) + 1)
    finished = [r for r in rows if r.get("status") in ("done", "error")]
    if len(finished) > window:
        cut = set(r["id"] for r in finished[window:])
        rows = [r for r in rows if r["id"] not in cut]
        if flags is not None:
            flags["done_more"] = True
    for r in rows:
        steps = r.get("steps") or []
        mine = [s for s in steps if _step_mine(s, slug, agent_key)]
        if not mine:
            continue
        st = str(r.get("status") or "")
        bucket = _RUN_BUCKET.get(st, "waiting")
        stale = st == "running" and ((now if now is not None else time.time())
                                     - float(r.get("started_at") or 0)) > STALE_RUN
        if stale:
            bucket = "needs_you"
        total = None
        if steps_of is not None:
            try:
                total = steps_of(r.get("slug") or "")
            except Exception:  # noqa: BLE001
                total = None
        done_n = sum(1 for s in steps if _step_state(s) == "done")
        cur = [s for s in steps if _step_state(s) == "running"]
        nxt = None
        if stale:
            nxt = {"code": "wf_stale"}
        elif st == "running" and cur:
            c = cur[-1]
            nxt = {"code": "wf_mine" if _step_mine(c, slug, agent_key) else "wf_other", "n": int(c.get("i", 0)) + 1,
                   "agent": "" if _step_mine(c, slug, agent_key) else str(c.get("agent") or "")}
        elif st == "waiting":
            nxt = {"code": "wf_review"}
        last = mine[-1]
        out.append({
            "id": f"workflow:{r['id']}", "source": "workflow", "source_id": r.get("slug") or "",
            "source_label": r.get("name") or r.get("slug") or "", "title": r.get("name") or r.get("slug") or "",
            "status": st, "bucket": bucket, "roles": ["worker"], "kind": "workflow", "link_token": "",
            "progress": {"done": done_n, "total": total or len(steps)} if (total or steps) else None,
            "my_steps": [{"kind": "work", "i": int(s.get("i", 0)) + 1, "status": _step_state(s)} for s in mine],
            "result": _excerpt(last.get("output")) if st in ("done", "waiting") and last.get("output") else "",
            "reason": _excerpt(r.get("error") or last.get("error"), 200) if st == "error" else "",
            "next": nxt, "queue_pos": None, "cancelled": False, "failed": st == "error",
            "updated_at": float(r.get("finished_at") or r.get("started_at") or 0),
            "open": {"kind": "workflow", "slug": r.get("slug") or "", "session_id": r.get("session_id") or "",
                     "run_id": r["id"]},
            # A run has no cancel route of its own (it stops from its chat); no fake button.
            "cancel": None, "priority": None,
        })
    return out


def _schedule_jobs(slug: str, schedules: Any, now: float) -> list:
    """One card per reminder or loop that runs as this assistant. `schedules`: {"reminders": live reminder views,
    "loops": loop views} of the brain, or a function returning that (read errors then land in `errors`).

    They repeat, so none is ever Done: In progress while a run is going, Needs you for a loop that paused itself after
    failures, Waiting otherwise, with when it runs next, or that it is switched off (the owner turns it back on from
    the Tasks page, which "Open" leads to)."""
    out: list = []
    if callable(schedules):
        schedules = schedules()
    if not schedules or not slug:
        return out
    for r in schedules.get("reminders") or []:
        if str(r.get("agent") or "") != slug:
            continue
        running = bool(r.get("running"))
        err = "" if running else _excerpt(r.get("error"), 200)
        if running:
            nxt = None
        elif r.get("status") == "paused":
            nxt = {"code": "sched_paused"}
        else:
            nxt = {"code": "sched_next", "at": float(r.get("due_at") or 0)}
        out.append({
            "id": f"reminder:{r.get('id')}", "source": "schedule", "source_id": str(r.get("id") or ""),
            "source_label": "", "title": str(r.get("label") or "").strip() or _excerpt(r.get("text"), 120),
            "status": str(r.get("status") or ""), "bucket": "running" if running else "waiting", "roles": [],
            "kind": "schedule", "link_token": "", "progress": None, "my_steps": [],
            "repeat": {"text": str(r.get("cron_human") or "")} if r.get("cron_human") else None,
            "result": "" if (running or err) else _excerpt(r.get("result"), 200), "reason": "",
            "last_error": err, "next": nxt, "queue_pos": None, "cancelled": False, "failed": False,
            "updated_at": now if running else float(r.get("fired_at") or 0),
            "open": {"kind": "tasks"}, "cancel": None, "priority": None,
        })
    for lp in schedules.get("loops") or []:
        if str(lp.get("agent") or "") != slug:
            continue
        running = bool(lp.get("running"))
        stopped = str(lp.get("auto_paused_reason") or "")
        if running:
            bucket, nxt = "running", None
        elif not lp.get("enabled"):
            bucket, nxt = "waiting", {"code": "loop_off"}
        elif stopped:
            bucket, nxt = "needs_you", {"code": "loop_paused"}
        else:
            bucket, nxt = "waiting", {"code": "sched_next", "at": float(lp.get("next_run") or 0)}
        every = int(lp.get("interval_min") or 0)
        out.append({
            "id": f"loop:{lp.get('slug')}", "source": "schedule", "source_id": str(lp.get("slug") or ""),
            "source_label": "", "title": str(lp.get("name") or lp.get("slug") or ""),
            "status": "running" if running else ("off" if not lp.get("enabled") else "on"), "bucket": bucket,
            "roles": [], "kind": "loop", "link_token": "", "progress": None, "my_steps": [],
            "repeat": {"every_min": every} if every > 0 else None,
            "result": "" if running else _excerpt(lp.get("last_summary"), 200), "reason": "",
            "last_error": _excerpt(stopped, 200) if (stopped and not running) else "", "next": nxt,
            "queue_pos": None, "cancelled": False, "failed": False,
            "updated_at": now if running else float(lp.get("last_run") or 0),
            "open": {"kind": "tasks"}, "cancel": None, "priority": None,
        })
    return out


def _cursor(cursor: Any) -> int:
    try:
        return max(0, int(str(cursor or "0")))
    except (TypeError, ValueError):
        return 0


def collect(agent_key: str, slug: str, root: str, *, brain_keys: Any = None, teams=None, tasks=None, sessions=None,
            goals=None, principal=None, now: Optional[float] = None, source: str = "all", bucket: str = "",
            cursor: Any = None, limit: int = PAGE, history: bool = True, kanban_rows: Optional[list] = None,
            resolve: bool = True, done_since: float = 0, marks: Optional[dict] = None, runs=None,
            steps_of=None, schedules: Any = None, team_memo: Optional[dict] = None,
            team_live: Optional[dict] = None) -> dict:
    """Một trang việc của một trợ lý.

    Trả {"jobs": trang, "counts": {ngăn: số} theo nguồn đang lọc, "source_counts": {nguồn: số}, "total", "next": cursor
    trang sau hay None, "counts_partial": {"done": bool}, "errors"}. Mỗi nguồn hỏng không làm mất nguồn khác: nguồn lỗi
    được ghi trong `errors` để giao diện nói rõ thiếu phần nào thay vì im lặng.

    `history=False`: bỏ việc đã xong (đếm nhẹ cho huy hiệu trên thẻ trợ lý). Thêm `done_since` thì giữ lại việc xong từ
    mốc đó (chỉ đọc vài việc xong mới nhất mỗi nguồn), cho chấm xanh "vừa xong".

    `team_live`: the team jobs read ahead for every assistant (`team_live`); used only for the count it was read for,
    `history=False` with `done_since`."""
    src = source if source in SOURCES else "all"
    want = bucket if bucket in BUCKETS else ""
    offset = _cursor(cursor)
    limit = max(1, min(MAX_PAGE, int(limit or PAGE)))
    # Lịch sử đọc theo cửa sổ vừa đủ cho trang này: việc đã xong luôn xếp cuối, nên mỗi nguồn chỉ cần tối đa
    # offset + limit + 1 việc đã xong mới nhất để trang đúng và biết còn trang sau.
    window = offset + limit + 1 if history else 0
    fresh = FRESH_WINDOW if (done_since and not history) else 0
    flags: dict = {}
    jobs, errors = [], []
    live_teams = team_live if (fresh and not history) else None
    for name, fn in (("team", lambda: _team_jobs(agent_key, root, teams, tasks, max(window, TEAM_HISTORY if history
                                                                                     else fresh), flags, team_memo,
                                                 live_teams)),
                     ("chat", lambda: _kanban_jobs(agent_key, slug, root, brain_keys, tasks, sessions, goals,
                                                   history or bool(fresh), kanban_rows)),
                     ("auto", lambda: _auto_jobs(agent_key, goals, principal, max(window, GOAL_LIMIT if history
                                                                                  else fresh), flags)),
                     # Finished self-runs are a record for the tab, not "a job just finished" for the avatar dot.
                     ("auto", lambda: _run_jobs(agent_key, slug, brain_keys, goals, sessions,
                                                max(window, GOAL_LIMIT) if history else 0, flags)),
                     ("workflow", lambda: _workflow_jobs(agent_key, slug, root, runs,
                                                         max(window, GOAL_LIMIT if history else fresh), flags,
                                                         steps_of, now)),
                     ("schedule", lambda: _schedule_jobs(slug, schedules, now if now is not None else time.time()))):
        try:
            jobs += fn()
        except Exception as ex:  # noqa: BLE001
            errors.append({"source": name, "error": f"{type(ex).__name__}: {str(ex)[:200]}"})
    if not history:
        jobs = [j for j in jobs if j["bucket"] != "done" or (done_since and not j.get("cancelled")
                                                              and (j.get("updated_at") or 0) >= done_since)]
        # A schedule mostly waits for its time and never finishes: on the assistant's card only a run going now counts,
        # or every assistant with a daily job would wear an orange "waiting" dot all day.
        jobs = [j for j in jobs if j["source"] != "schedule" or j["bucket"] == "running"]
    archived: list = []
    if marks is not None:
        # 0.193.0: finished jobs the owner pressed Done on go to the archive list; deleted ones are not shown.
        import job_marks
        jobs, archived = job_marks.split(jobs, marks)
    source_counts = {s: sum(1 for j in jobs if j["source"] == s) for s in SOURCES}
    if src != "all":
        jobs = [j for j in jobs if j["source"] == src]
    counts = {b: sum(1 for j in jobs if j["bucket"] == b) for b in BUCKETS}
    failed = sum(1 for j in jobs if j["bucket"] == "done" and j.get("failed")) if done_since else 0
    if want:
        jobs = [j for j in jobs if j["bucket"] == want]
    jobs.sort(key=lambda j: (_ORDER.get(j["bucket"], 9), -(j.get("updated_at") or 0), j["id"]))
    total = len(jobs)
    page = jobs[offset: offset + limit]
    if resolve:
        for j in page:
            tok = j.get("link_token")
            if tok:
                j["link"] = resolve_link(tok, root, tasks=tasks, goals=goals, principal=principal) or \
                    {"id": tok, "title": "", "open": None, "missing": True}
    nxt = str(offset + limit) if offset + limit < total else None
    out = {"jobs": page, "counts": counts, "source_counts": source_counts, "total": total, "next": nxt,
           "counts_partial": {"done": bool(flags.get("done_more"))}, "errors": errors,
           "at": now if now is not None else time.time()}
    if done_since:
        out["failed_recent"] = failed
    if marks is not None:
        out["archived"] = archived
    return out


def _live_chats(agents: dict, live_sessions: Any, brain_keys: Any, sessions, goals) -> dict:
    """{slug: number of chat turns running right now in that assistant's private chat}.

    `live_sessions`: ids of the chat sessions with a turn still running (ChatRuntime.snapshot). A session counts for a
    slug when its channel is `agent:<slug>`, it belongs to this brain, and it is not pinned to another assistant's key
    (an older assistant that had the same slug)."""
    out: dict = {}
    ids = [str(x) for x in (live_sessions or []) if x]
    if not ids or sessions is None:
        return out
    keys = [brain_keys] if isinstance(brain_keys, str) else list(brain_keys or [])
    rows = []
    for sid in ids:
        try:
            row = sessions.get_session(sid)
        except Exception:  # noqa: BLE001 - a session that cannot be read is simply not shown as running
            row = None
        ch = str((row or {}).get("channel") or "")
        slug = ch.split(":", 1)[1] if ch.startswith("agent:") else ""
        if slug not in agents:
            continue
        if keys and str(row.get("brain") or "") not in keys:
            continue
        rows.append((sid, slug))
    pins: dict = {}
    if rows and goals is not None and hasattr(goals, "session_pins"):
        try:
            pins = goals.session_pins([sid for sid, _ in rows]) or {}
        except Exception:  # noqa: BLE001
            pins = {}
    for sid, slug in rows:
        pin = pins.get(sid)
        if pin and agents.get(slug) and pin != agents[slug]:
            continue
        out[slug] = out.get(slug, 0) + 1
    return out


def active_counts(agents: dict, root: str, *, brain_keys: Any = None, teams=None, tasks=None, sessions=None, goals=None,
                  principal=None, now: Optional[float] = None, marks: Optional[dict] = None, runs=None,
                  schedules: Any = None, live_sessions: Any = None) -> dict:
    """{slug: {"running", "needs_you", "waiting", "done", "failed"}} cho huy hiệu và chấm trạng thái trên thẻ trợ lý;
    "done" và "failed" chỉ đếm việc xong (hay hỏng) trong DONE_FRESH giây gần nhất. Nhẹ: đọc Kanban một lần cho cả brain, mỗi nguồn chỉ vài việc xong mới nhất.
    Trợ lý không có việc nào thì không có mặt. `agents`: {slug: agent_key hay ""}.

    `marks` (job_marks): the same owner marks the Jobs tab applies. Without them a finished job the owner pressed Done on
    (archived) or deleted still lit the green "just finished" dot, or the red one when it failed, while the tab no
    longer listed it under Done (owner, 08/11/2026: the tab and the card did not agree).

    `live_sessions` (2026-12-02): ids of chat sessions with a turn running now. An assistant answering in its private
    chat gets `chatting` (the number of such turns), so its card shows it at work although no job was queued."""
    since = (now if now is not None else time.time()) - DONE_FRESH
    if callable(getattr(tasks, "live_tasks", None)):
        # 2026-12-14: the store keeps only the jobs the filter below keeps, instead of building the whole board.
        live = tasks.live_tasks(root, since, "[[NEEDS_INPUT]]", KANBAN_LIMIT)
    else:
        rows = tasks.list_tasks(root, include_archived=False, limit=KANBAN_LIMIT) if tasks is not None else []
        live = [t for t in rows if t.get("status") not in ("done", "cancelled", "archived")
                or "[[NEEDS_INPUT]]" in str(t.get("result") or "")
                or (t.get("status") == "done" and float(t.get("updated_at") or 0) >= since)]
    out = {}
    chatting = _live_chats(agents, live_sessions, brain_keys, sessions, goals)
    if callable(schedules):
        try:
            schedules = schedules()     # read once for every assistant of the brain
        except Exception:  # noqa: BLE001
            schedules = None
    team_memo: dict = {}    # a team's queue and steps are read once for all of its members (_team_rows)
    try:
        ahead = team_live(agents, root, teams, tasks, since)    # every busy team in a few queries
    except Exception:  # noqa: BLE001 - the per-team reads below still answer, and report their own errors
        ahead = None
    for slug, key in agents.items():
        got = collect(key or "", slug, root, brain_keys=brain_keys, teams=teams if key else None, tasks=tasks,
                      sessions=sessions, goals=goals if key else None, principal=principal, history=False,
                      kanban_rows=live, limit=1, resolve=False, done_since=since, marks=marks, runs=runs,
                      schedules=schedules, team_memo=team_memo, team_live=ahead)
        c, failed = got["counts"], int(got.get("failed_recent") or 0)
        if c["running"] or c["needs_you"] or c["waiting"] or c["done"]:
            out[slug] = {"running": c["running"], "needs_you": c["needs_you"], "waiting": c["waiting"],
                         "done": c["done"] - failed, "failed": failed}
        if chatting.get(slug):
            out.setdefault(slug, {"running": 0, "needs_you": 0, "waiting": 0, "done": 0, "failed": 0})
            out[slug]["chatting"] = chatting[slug]
    return out


def verify_targets(agents: dict, exclude_slug: str, root: str, *, names: Optional[dict] = None, brain_keys: Any = None,
                   teams=None, tasks=None, sessions=None, goals=None, principal=None, per_agent: int = 10,
                   limit: int = 30) -> list:
    """Việc gần đây của các trợ lý KHÁC trong brain (để chọn mục cần kiểm chứng). Việc người kiểm đang tham gia thì bỏ."""
    rows = tasks.list_tasks(root, include_archived=False, limit=KANBAN_LIMIT) if tasks is not None else []
    mine = set()
    ex_key = agents.get(exclude_slug) or ""
    if exclude_slug in agents:
        got = collect(ex_key, exclude_slug, root, brain_keys=brain_keys, teams=teams if ex_key else None, tasks=tasks,
                      sessions=sessions, goals=goals if ex_key else None, principal=principal, kanban_rows=rows,
                      limit=MAX_PAGE, resolve=False)
        mine = {j["id"] for j in got["jobs"]}
    seen, out = set(), []
    team_memo: dict = {}
    for slug, key in agents.items():
        if slug == exclude_slug:
            continue
        got = collect(key or "", slug, root, brain_keys=brain_keys, teams=teams if key else None, tasks=tasks,
                      sessions=sessions, goals=goals if key else None, principal=principal, kanban_rows=rows,
                      limit=per_agent, resolve=False, team_memo=team_memo)
        for j in got["jobs"]:
            # A self-run is not a job another assistant can be asked to verify (resolve_link does not know it).
            if j["id"] in seen or j["id"] in mine or j.get("kind") in ("verify", "auto_run"):
                continue
            seen.add(j["id"])
            out.append({"id": j["id"], "title": j["title"], "slug": slug, "name": (names or {}).get(slug) or slug,
                        "bucket": j["bucket"], "source": j["source"], "updated_at": j.get("updated_at") or 0})
    out.sort(key=lambda x: -(x["updated_at"] or 0))
    return out[:max(1, int(limit))]


# ───────────── khoá của việc giao trực tiếp ─────────────
ASSIGN_PREFIX = "agent:"


def assign_key(agent_key: str, slug: str, nonce: str, kind: str = "task", link: str = "") -> str:
    """Khoá idempotency của việc giao cho trợ lý: `agent:<mã>:<slug>:<nonce>`, việc kiểm chứng
    `agent:<mã>:<slug>:v:<nonce>` hay `agent:<mã>:<slug>:v:<loại>.<id>:<nonce>` khi có mục được kiểm. Bền suốt đời việc
    (metadata và cả nội dung việc có thể bị viết lại khi chạy), nên vừa là dấu "việc của ai, kiểu gì, kiểm cái gì" vừa
    chống gửi trùng khi bấm hai lần hay gửi lại sau rớt mạng."""
    n = clean_nonce(nonce)
    if not n:
        raise ValueError("nonce rỗng sau khi lọc")
    if kind == "verify":
        lk = clean_link(link)
        mid = "v:" + (lk.replace(":", ".", 1) + ":" if lk else "")
        return f"{ASSIGN_PREFIX}{agent_key}:{slug}:{mid}{n}"
    return f"{ASSIGN_PREFIX}{agent_key}:{slug}:{n}"


def clean_nonce(nonce: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(nonce or ""))[:64]


def parse_assign(key: Any) -> Optional[dict]:
    """{agent_key, slug, kind, link, nonce} từ khoá của việc giao cho trợ lý, None nếu không phải."""
    k = str(key or "")
    if not k.startswith(ASSIGN_PREFIX):
        return None
    parts = k[len(ASSIGN_PREFIX):].split(":")
    if len(parts) < 3 or not parts[0] or not parts[1]:
        return None
    kind, link = "task", ""
    if len(parts) >= 4 and parts[2] == "v":
        kind = "verify"
        if len(parts) >= 5 and "." in parts[3]:
            link = clean_link(parts[3].replace(".", ":", 1))
    return {"agent_key": parts[0], "slug": parts[1], "kind": kind, "link": link, "nonce": parts[-1]}


def parse_assign_key(key: Any) -> Optional[tuple]:
    """(agent_key, slug) từ khoá của việc giao cho trợ lý, None nếu không phải."""
    got = parse_assign(key)
    return (got["agent_key"], got["slug"]) if got else None


def assigned_key(task: dict) -> Optional[str]:
    got = parse_assign(task.get("idempotency_key"))
    return got["agent_key"] if got else None


def assign_title(agent_name: str, text: str) -> str:
    """Tiêu đề việc giao cho trợ lý. Kanban gộp việc đang mở CÙNG tiêu đề trong một brain, nên tên trợ lý đi kèm để
    "Viết bài" giao cho hai trợ lý khác nhau vẫn là hai việc (trên bảng Việc cũng đọc ra ngay ai làm)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return f"{t[:120]} · {str(agent_name or '').strip()[:40]}".strip(" ·")
