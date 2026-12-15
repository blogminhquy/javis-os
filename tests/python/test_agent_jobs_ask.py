"""2026-12-09: what a "Needs you" Kanban job asks of the owner, on the assistant's Jobs tab.

    python tests/run.py agent_jobs_ask

The card used to show "Waiting for you: <first 200 characters of the result>" with Open and Cancel only. Now
`agent_jobs.ask_of` names the case (question, failed check, review, permission, stuck) and carries what the owner needs
to decide: the whole question (a question at the end of a long result is no longer cut off), the checker's points, the
work done. The Fix button can send a note with the redo (POST /kanban/task/acceptance `note`).
Real task store and the real Kanban router, no model.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import tempfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

import agent_jobs
import task_store
import tasks
from tasks import TasksDeps, TasksFeature

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:600]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# ───────────── the rules shared with the Tasks page stay equal ─────────────
check("same failed-check marker as the store", agent_jobs.ACCEPTANCE_FAILED == task_store.ACCEPTANCE_FAILED)
check("same question marker as the worker", agent_jobs.NEEDS_INPUT == tasks.NEEDS_INPUT)
samples = ["", "Thiếu nguồn.", "- Thiếu nguồn\n- Sai ngày\n- Sai giá\n- Thừa", "Câu một. Câu hai! Câu ba? Câu bốn.",
           "1) Một\n2) Hai", "x" * 300, "Một dòng; hai ý"]
check("checker points split exactly like the bell message (tasks.acceptance_points)",
      all(agent_jobs.acceptance_points(s) == tasks.acceptance_points(s) for s in samples),
      [(s, agent_jobs.acceptance_points(s), tasks.acceptance_points(s)) for s in samples
       if agent_jobs.acceptance_points(s) != tasks.acceptance_points(s)])

# ───────────── ask_of, case by case ─────────────
long_result = ("Đã chấm 10 lệnh trong nhật ký. " * 20 + "\n\n[[NEEDS_INPUT]] Lệnh #T11 chạm stop trước hay chạm TP trước?\n"
               "Dữ liệu nến 1 phút không đủ để biết thứ tự.")
a = agent_jobs.ask_of({"id": "t1", "status": "blocked", "block_kind": "needs_input", "block_reason": "Lệnh #T11 chạm stop trước",
                       "result": long_result, "metadata": {"qa": [{"q": "Lệnh #T11 chạm stop trước hay chạm TP trước?"}]}})
check("question: kind, answer route, task id", a["kind"] == "question" and a["via"] == "answer" and a["task_id"] == "t1", a)
check("question: the whole question from the marker on, even at the end of a long result",
      a["text"].startswith("Lệnh #T11 chạm stop trước hay chạm TP trước?") and "không đủ để biết thứ tự" in a["text"]
      and "[[NEEDS_INPUT]]" not in a["text"], a["text"])
check("question: the work before the question rides along, short", a["did"].startswith("Đã chấm 10 lệnh")
      and len(a["did"]) <= agent_jobs.ASK_DID_CHARS, a["did"])
a = agent_jobs.ask_of({"id": "t1", "status": "blocked", "block_kind": "needs_input", "block_reason": "Gửi cho ai?",
                       "result": "", "metadata": {"qa": [{"q": "Gửi báo giá cho chị Lan hay anh Minh?"}]}})
check("question without the marker in the result: the stored question", a["text"] == "Gửi báo giá cho chị Lan hay anh Minh?", a)
a = agent_jobs.ask_of({"id": "t1", "status": "blocked", "block_kind": "needs_input", "block_reason": "Cũ?", "result": "",
                       "metadata": {"qa": [{"q": "Đã hỏi", "a": "Đã trả lời"}]}})
check("question already answered in the log: falls back to the block reason", a["text"] == "Cũ?", a)

a = agent_jobs.ask_of({"id": "t2", "status": "blocked", "block_kind": "acceptance_failed", "result": "Bảng chấm lệnh xong.",
                       "block_reason": "- Đoán thứ tự chạm stop dù thiếu dữ liệu\n- Thiếu nguồn số liệu",
                       "metadata": {"acceptance_fixes": 1}})
P = lambda *xs: [{"text": x, "detail": "", "minor": False} for x in xs]  # noqa: E731
check("failed check: the checker's points, the work done, and that it already fixed itself once",
      a["kind"] == "check" and a["points"] == P("Đoán thứ tự chạm stop dù thiếu dữ liệu", "Thiếu nguồn số liệu")
      and a["did"] == "Bảng chấm lệnh xong." and a["retried"] is True, a)
# 2026-12-15: the checker's own short points (with their details) win over the reason text.
a = agent_jobs.ask_of({"id": "t2", "status": "blocked", "block_kind": "acceptance_failed",
                       "result": "Em đã sửa chữ và ảnh cho **13 bài ưu tiên**.\n## Kết quả\n`WordPress` có 14 bài.",
                       "block_reason": "- 4 bài lệch giờ (#1, #2)",
                       "metadata": {"acceptance_points": [{"text": "4 bài lệch giờ", "detail": "#1, #2", "minor": False},
                                                          {"text": "", "detail": "x"}, "rác"]}})
check("failed check: stored points as they are, empty or broken ones dropped",
      a["points"] == [{"text": "4 bài lệch giờ", "detail": "#1, #2", "minor": False}], a["points"])
check("done so far: markdown marks dropped, one paragraph",
      a["did"] == "Em đã sửa chữ và ảnh cho 13 bài ưu tiên. Kết quả WordPress có 14 bài.", a["did"])
long_did = "Câu một khá dài để thử cắt. " * 40
check("done so far: a long result is cut at the end of a sentence, never mid-word",
      agent_jobs.plain_did(long_did).endswith("cắt.") and len(agent_jobs.plain_did(long_did)) <= agent_jobs.ASK_DID_CHARS)
check("done so far: no sentence end in reach, cut at a word with an ellipsis",
      agent_jobs.plain_did("chữ " * 300).endswith("chữ…"), agent_jobs.plain_did("chữ " * 300)[-10:])
a = agent_jobs.ask_of({"id": "t3", "status": "review", "result": "Bài viết đã xong", "metadata": {}})
check("review: kind and result", a == {"task_id": "t3", "kind": "review", "did": "Bài viết đã xong"}, a)
a = agent_jobs.ask_of({"id": "t4", "status": "blocked", "block_kind": "capability", "block_reason": tasks.LY_DO_CAN_QUYEN})
check("permission: kind only, the card says it in plain words", a == {"task_id": "t4", "kind": "permission"}, a)
a = agent_jobs.ask_of({"id": "t5", "status": "done", "result": "Đã soạn 3 email.\n[[NEEDS_INPUT]] Gửi luôn hay chờ duyệt?"})
check("finished job ending in a question: answered through a follow-up note",
      a["kind"] == "question" and a["via"] == "followup" and a["text"] == "Gửi luôn hay chờ duyệt?" and a["did"] == "Đã soạn 3 email.", a)
a = agent_jobs.ask_of({"id": "t6", "status": "blocked", "block_kind": "transient", "block_reason": "TimeoutError: read 30s"})
check("technical hitch: stuck, the raw error stays out", a == {"task_id": "t6", "kind": "stuck", "text": ""}, a)
a = agent_jobs.ask_of({"id": "t7", "status": "blocked", "block_kind": "limit", "block_reason": "Gói Claude hết lượt, chạy lại lúc 15:00"})
check("plan limit: stuck with the reason already written for people", a["text"] == "Gói Claude hết lượt, chạy lại lúc 15:00", a)


# ───────────── through the real store: the Jobs tab sends `ask`, Fix carries a note ─────────────
async def _report(*_a, **_k):
    return True


async def _workflow(*_a, **_k):
    if False:
        yield {}


tmp = Path(tempfile.mkdtemp(prefix="javis-agent-jobs-ask-"))
brain = tmp / "brain"
brain.mkdir()
def _atomic(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


deps = TasksDeps(brain_root=lambda v: str(brain), atomic_write_text=_atomic,
                 execute_workflow=_workflow, workflows_dir=lambda b: Path(b) / "workflows",
                 build_system_prompt=lambda b: "system", aux_model=lambda: None, safe_tools=["Read"],
                 state_dir=tmp / "state", scheduler_brains=lambda: [str(brain)], report=_report)
feature = TasksFeature(deps)
root = feature._ensure(str(brain))
store = feature.store
key = agent_jobs.assign_key("ak_1", "meo", "n1")
tid = store.enqueue(root, "Review lệnh · Miêu Miêu", "x", capability="files", status="ready", idempotency_key=key)
assert store.claim(tid, "w")
store.complete(tid, "w", "Bảng chấm lệnh", metadata={})
store.set_acceptance(tid, "failed", "- Đoán thứ tự chạm stop\n- Thiếu nguồn")


class _Board:
    def __init__(self, s):
        self.s = s

    def list_tasks(self, r, include_archived=False, limit=500):
        return self.s.list_tasks(r, include_archived=include_archived, limit=limit)

    def board_mode(self, r):
        return self.s.board_mode(r)


jobs = agent_jobs._kanban_jobs("ak_1", "meo", root, None, _Board(store), None, None)
j = next((x for x in jobs if x["id"] == f"kanban:{tid}"), None)
check("Jobs tab: the failed check lands in Needs you with its ask", j and j["bucket"] == "needs_you" and j["ask"]["kind"] == "check"
      and j["ask"]["points"] == P("Đoán thứ tự chạm stop", "Thiếu nguồn") and j["ask"]["task_id"] == tid, j)
check("Jobs tab: jobs not waiting on the owner carry no ask", all(x.get("ask") is None for x in jobs if x["bucket"] != "needs_you"))

# The Waiting card: a job queued behind another of the same assistant names that job; with AI self-running off it
# offers to start this one.
run_id = store.enqueue(root, "Tổng hợp lệnh tuần · Miêu Miêu", "x", capability="files", status="ready",
                       idempotency_key=agent_jobs.assign_key("ak_1", "meo", "n2"))
assert store.claim(run_id, "w2")
store.set_orchestration(root, "auto")      # a new brain starts with it off
wait_id = store.enqueue(root, "Ghi nhật ký lệnh mới · Miêu Miêu", "x", capability="files", status="ready",
                        idempotency_key=agent_jobs.assign_key("ak_1", "meo", "n3"))
jobs = agent_jobs._kanban_jobs("ak_1", "meo", root, None, _Board(store), None, None)
w = next((x for x in jobs if x["id"] == f"kanban:{wait_id}"), None)
check("Waiting: behind the assistant's running job, named", w and w["bucket"] == "waiting"
      and w["next"] == {"code": "agent_busy", "title": "Tổng hợp lệnh tuần · Miêu Miêu"}, w and w["next"])
check("Waiting with AI self-running on: no start offer", w and w["start"] is None, w)
store.set_orchestration(root, "off")
jobs = agent_jobs._kanban_jobs("ak_1", "meo", root, None, _Board(store), None, None)
w = next((x for x in jobs if x["id"] == f"kanban:{wait_id}"), None)
check("Waiting with AI self-running off: says so and offers to start this one",
      w and w["next"] == {"code": "board_off"} and w["board_off"] and w["start"] == {"task_id": wait_id}, w)
check("only queued jobs get the start offer", all(x["start"] is None for x in jobs if x["bucket"] != "waiting"))
store.set_orchestration(root, "auto")

app = FastAPI()
app.include_router(feature.router)
client = TestClient(app)
r = client.post("/kanban/task/acceptance", data={"id": tid, "decision": "fix", "note": "Ghi rõ nguồn nến", "brain": str(brain)})
t = store.get_task(tid)
qa = (t.get("metadata") or {}).get("qa") or []
check("Fix with a note: the job goes back to the queue", r.json().get("ok") and t["status"] == "ready", r.json())
check("Fix with a note: the redo reads the checker's reason, then the owner's note",
      len(qa) >= 2 and qa[-2].get("kind") == "acceptance_fix" and "Ghi rõ nguồn nến" in str(qa[-1]), qa)
r = client.post("/kanban/task/acceptance", data={"id": tid, "decision": "accept", "brain": str(brain)})
check("Keep as is on a job no longer waiting: refused in plain words", r.json().get("ok") is False and r.json().get("error"), r.json())
# Retry and Allow say whether the board will pick the job up, so the card never claims it carries on when it only waits.
store.set_orchestration(root, "off")
r = client.post("/kanban/task/retry", data={"id": tid, "brain": str(brain)})
check("Retry reports AI self-running off", r.json().get("ok") and r.json().get("orchestration") == "off", r.json())
import inspect
src = inspect.getsource(type(feature))
grant = src[src.index('"/kanban/task/grant"'):src.index('"/kanban/task/retry"')]
check("Allow reports the board mode too", '"orchestration"' in grant, grant[-300:])
store.close()

print(f"\n{'ĐỎ ' + str(len(fails)) + ' mục' if fails else 'XANH'}")
raise SystemExit(1 if fails else 0)
