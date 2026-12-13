"""The number next to Tasks on the rail (2026-12-13): how many jobs wait for the owner.

    python tests/python/test_rail_tasks_count.py

Owner: a count next to Tasks, none next to Chatbot (a chatbot always has unread messages, so a number there says
nothing). The number counts only what the owner alone can move on, the same rule the Tasks page uses for "needs you"
(TaskStore.waits_for_owner): a result to approve, a question, a permission, a failed acceptance. Queued, running and
self-healing jobs do not count, nor do team jobs or another brain's jobs.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from task_store import TaskStore
from tasks import TasksDeps, TasksFeature


def _atomic(path, text):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


async def _workflow(*_a, **_k):
    if False:
        yield {}


async def _report(*_a, **_k):
    return True


def _feature(tmp_path):
    brain = tmp_path / "brain"
    brain.mkdir(parents=True, exist_ok=True)
    deps = TasksDeps(
        brain_root=lambda v: str(brain),
        atomic_write_text=_atomic,
        execute_workflow=_workflow,
        workflows_dir=lambda b: Path(brain) / "workflows",
        build_system_prompt=lambda b: "system",
        aux_model=lambda: None,
        safe_tools=["Read", "Write"],
        state_dir=tmp_path / "state",
        scheduler_brains=lambda: [str(brain)],
        report=_report,
    )
    return TasksFeature(deps), str(brain)


def _new(store, root, title, **kw):
    return store.enqueue(root, title, "x", capability="files", status="ready", dedupe_title=False, **kw)


def _block(store, tid, kind):
    assert store.claim(tid, "w")
    assert store.block(tid, "w", kind, "why")


def test_count_follows_the_needs_you_rule(tmp_path):
    feature, brain = _feature(tmp_path)
    root = feature._ensure(brain)
    s = feature.store
    assert s.count_waiting_owner(root) == 0

    _new(s, root, "queued")                                   # waits for Javis, not for the owner
    running = _new(s, root, "running")
    assert s.claim(running, "w")
    _block(s, _new(s, root, "hitch"), "transient")            # Javis handles it
    done = _new(s, root, "done")
    assert s.claim(done, "w") and s.complete(done, "w", "ok")
    assert s.count_waiting_owner(root) == 0

    review = _new(s, root, "approve me")
    assert s.move(review, "review")
    assert s.count_waiting_owner(root) == 1
    for kind in TaskStore.OWNER_BLOCK_KINDS:
        _block(s, _new(s, root, "blocked " + kind), kind)
    assert s.count_waiting_owner(root) == 1 + len(TaskStore.OWNER_BLOCK_KINDS)

    # The number always equals the "Javis is asking you" list of the Tasks page.
    board = feature.board_view(brain)
    assert s.count_waiting_owner(root) == len(board["operations"]["attention"])

    # Approving one takes it off the number.
    assert s.move(review, "done")
    assert s.count_waiting_owner(root) == len(TaskStore.OWNER_BLOCK_KINDS)


def test_other_brains_and_team_jobs_do_not_count(tmp_path):
    feature, brain = _feature(tmp_path)
    root = feature._ensure(brain)
    s = feature.store
    other = str(tmp_path / "other")
    assert s.move(_new(s, other, "theirs"), "review")
    s.enqueue_team(root, "team1", "team job", "x", "ref-1", blocked_kind="needs_input", blocked_reason="ask")
    assert s.count_waiting_owner(root) == 0
    assert s.count_waiting_owner(other) == 1


def test_endpoint_answers_with_the_count_and_imports_nothing(tmp_path):
    feature, brain = _feature(tmp_path)
    root = feature._ensure(brain)
    s = feature.store
    assert s.move(_new(s, root, "approve me"), "review")
    app = FastAPI()
    app.include_router(feature._make_router())
    seen = []
    feature.store.import_legacy = lambda *a, **k: seen.append(a)   # a count must not run the legacy import
    with TestClient(app) as client:
        r = client.get("/kanban/waiting", params={"brain": "brain"})
    assert r.status_code == 200 and r.json() == {"ok": True, "n": 1}
    assert seen == []


if __name__ == "__main__":
    import sys
    try:
        import pytest
    except ImportError:
        print("bỏ qua: chưa cài pytest")
        sys.exit(0)
    sys.exit(pytest.main([__file__, "-q"]))
