"""Kanban: a failed-check job is decided from the web chat itself (2026-12-15).

The card with the points and the two buttons lived only in an assistant's Jobs tab; the chat got text plus reply
buttons that sent a message for the AI to act on. Now the job card in the chat reads the job's live state from
`GET /kanban/task/acceptance` and acts through the same route as the Jobs tab, so:

- the view says whether the owner still picks ("waiting"), or what happened since (accepted, sent back, done...);
- a waiting job carries its points, what it did in plain words and whether it already fixed itself once;
- the view needs no brain (the chat does not know the job's brain), a team chat is never served, and the route is
  declared for the owner only.

    python tests/run.py check_card_in_chat
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json

from tasks import ACCEPTANCE_POINTS_KEY, TasksDeps, TasksFeature

WRONG = {"text": "1 bài đăng sai nhóm", "detail": "post #14055 vào nhóm B", "minor": False}
LATE = {"text": "1 bình luận đăng trễ 3 phút", "detail": "", "minor": True}


async def _no_workflow(*_a, **_k):
    if False:
        yield {}


def _feature(tmp_path):
    brain = tmp_path / "brain"
    brain.mkdir(parents=True, exist_ok=True)
    deps = TasksDeps(
        brain_root=lambda b: str(brain),
        atomic_write_text=lambda p, t: None,
        execute_workflow=_no_workflow,
        workflows_dir=lambda b: brain / "workflows",
        build_system_prompt=lambda b: "",
        aux_model=lambda: None,
        safe_tools=["Read", "Write", "Edit", "Glob", "Grep", "LS"],
        state_dir=tmp_path / "state",
    )
    return TasksFeature(deps), brain


def _failed(feature, brain, result="**Đã đăng** 14 bài lên nhóm.", fixes=0):
    root = feature._ensure(str(brain))
    tid = feature.store.enqueue(root, "Đăng gói bài", "đăng đi", capability="files", status="ready",
                                metadata={"acceptance": ["mọi bài đều lên"], "acceptance_fixes": fixes})
    feature.store._db.execute("UPDATE tasks SET status='done', result=? WHERE id=?", (result, tid))
    feature.store._db.commit()
    feature.store.set_acceptance(tid, "failed", "- 1 bài đăng sai nhóm", meta={ACCEPTANCE_POINTS_KEY: [WRONG, LATE]})
    return tid


def test_a_waiting_job_carries_points_did_and_retried(tmp_path):
    feature, brain = _feature(tmp_path)
    tid = _failed(feature, brain, fixes=1)
    v = feature.acceptance_view(tid)
    assert v["ok"] and v["state"] == "waiting" and v["id"] == tid and v["title"] == "Đăng gói bài"
    assert [p["text"] for p in v["points"]] == [WRONG["text"], LATE["text"]]
    assert v["points"][1]["minor"] is True and v["points"][0]["detail"] == WRONG["detail"]
    assert v["did"] == "Đã đăng 14 bài lên nhóm.", "plain words, no markdown marks"
    assert v["retried"] is True
    json.dumps(v)   # the route returns it as JSON


def test_after_a_pick_it_says_what_happened(tmp_path):
    feature, brain = _feature(tmp_path)
    tid = _failed(feature, brain)
    feature.store.resolve_acceptance(tid, "accept")
    v = feature.acceptance_view(tid)
    assert v["state"] == "accepted" and "points" not in v, "no buttons on a job already decided"

    tid2 = _failed(feature, brain)
    feature.store.resolve_acceptance(tid2, "fix", note="chỉ bài sai nhóm")
    assert feature.acceptance_view(tid2)["state"] == "redo"
    feature.store._db.execute("UPDATE tasks SET status='done' WHERE id=?", (tid2,))
    feature.store._db.commit()
    assert feature.acceptance_view(tid2)["state"] == "done"


def test_other_states_and_missing_jobs(tmp_path):
    feature, brain = _feature(tmp_path)
    tid = _failed(feature, brain)
    feature.store._db.execute("UPDATE tasks SET block_kind='needs_input' WHERE id=?", (tid,))
    feature.store._db.commit()
    assert feature.acceptance_view(tid)["state"] == "other"
    feature.store._db.execute("UPDATE tasks SET status='cancelled', block_kind='' WHERE id=?", (tid,))
    feature.store._db.commit()
    assert feature.acceptance_view(tid)["state"] == "closed"
    assert feature.acceptance_view("t_nope")["ok"] is False
    feature.store._db.execute("UPDATE tasks SET lane='team' WHERE id=?", (tid,))
    feature.store._db.commit()
    assert feature.acceptance_view(tid)["ok"] is False, "a team chat is not a job card"


def test_the_route_is_there_without_a_brain_and_owner_only(tmp_path):
    feature, _brain = _feature(tmp_path)
    routes = {(r.path, tuple(sorted(r.methods))) for r in feature._make_router().routes}
    assert ("/kanban/task/acceptance", ("GET",)) in routes and ("/kanban/task/acceptance", ("POST",)) in routes
    src = (SERVER / "tasks.py").read_text(encoding="utf-8")
    assert "async def kanban_acceptance_view(id: str = Query(...)):" in src, "no brain argument on the view"
    access = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
    assert access.get("GET /kanban/task/acceptance") == "owner"


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
