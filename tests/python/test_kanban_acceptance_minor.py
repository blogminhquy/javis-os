"""Kanban: the acceptance checker sorts its points into blocking and minor (2026-12-15).

A failed check stopped a job over anything, a comment posted 3 minutes late as much as a wrong post, and its reason was
one long sentence of ids and times. The owner got a red card for every small slip and could not read it. Now:

- the checker returns `points`: a short plain line for the owner, the ids and times the worker needs as `detail`, and
  `minor` when the result is fine to use as it is;
- a check whose points are all minor passes, and the points ride along with the result as small notes;
- a failed check keeps its points on the job (the Needs you card shows them with tick boxes), the worker reads them
  with their details, and an earlier round's points never linger.

    python tests/run.py kanban_acceptance_minor
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json

import agent_jobs
import aux_engine
from tasks import (ACCEPTANCE_NOTES_KEY, ACCEPTANCE_POINTS_KEY, AcceptanceVerdict, TasksDeps, TasksFeature,
                   points_reason, verdict_points)


async def _no_workflow(*_a, **_k):
    if False:
        yield {}


def _feature(tmp_path, reports=None):
    brain = tmp_path / "brain"
    brain.mkdir(parents=True, exist_ok=True)
    reports = reports if reports is not None else []

    async def report(*a, **k):
        reports.append((a, k))
        return True

    deps = TasksDeps(
        brain_root=lambda b: str(brain),
        atomic_write_text=lambda p, t: None,
        execute_workflow=_no_workflow,
        workflows_dir=lambda b: brain / "workflows",
        build_system_prompt=lambda b: "",
        aux_model=lambda: None,
        safe_tools=["Read", "Write", "Edit", "Glob", "Grep", "LS"],
        state_dir=tmp_path / "state",
        report=report,
    )
    return TasksFeature(deps), brain


class _Cli:
    def __init__(self, out):
        self.out = out
        self.disallowed_tools = None

    def is_available(self):
        return True

    async def query(self, _prompt):
        yield {"type": "final", "content": self.out}


def _check(tmp_path, monkeypatch, verdict):
    feature, brain = _feature(tmp_path)
    seen = []
    monkeypatch.setattr(aux_engine, "read_spec", lambda *a, **k: {"provider": "deepseek"})
    feature._base_cli = lambda *a, **k: _Cli(json.dumps(verdict))
    orig = feature._query

    async def query(cli, prompt):
        seen.append(prompt)
        return await orig(cli, prompt)

    feature._query = query
    task = {"id": "t1", "brain_root": str(brain), "intent": "post the approved pack",
            "metadata": {"acceptance": ["every post is live", "comments at the planned time"]}}
    return asyncio.run(feature._check_acceptance(task, "Posted 14 posts.")), seen


def _run_once(feature, tid):
    async def go():
        assert await feature._claim_and_spawn(tid)
        await feature._workers[tid]
        return feature.store.get_task(tid)
    return asyncio.run(go())


LATE = {"text": "4 Facebook posts have comments 3 minutes late", "detail": "#13816, #13934, #13949, #14040 (+3 min)",
        "minor": True}
WRONG = {"text": "1 post is missing the print-date photo", "detail": "#14055", "minor": False}


def test_points_are_cleaned():
    pts = verdict_points({"points": [LATE, {"text": "  "}, "a bare line", {"text": "x" * 500, "detail": "x" * 500}, {"text": "same", "detail": "same"},
                                     {"text": "unsure", "minor": "yes"}, 7] + [WRONG] * 5})
    assert pts[0] == LATE
    assert pts[1] == {"text": "a bare line", "detail": "", "minor": False}
    assert len(pts[2]["text"]) <= 160 and pts[2]["text"].endswith("…") and len(pts[2]["detail"]) == 400, \
        "a long text is cut, its detail keeps more"
    assert pts[3] == {"text": "same", "detail": "", "minor": False}, "a detail equal to its text says nothing more"
    assert pts[4]["minor"] is False, "only a real true is minor"
    assert len(pts) == 5
    assert verdict_points({"points": "nope"}) == [] and verdict_points(None) == []
    assert points_reason([LATE, WRONG]) == ("- 1 post is missing the print-date photo (#14055)\n"
                                            "- 4 Facebook posts have comments 3 minutes late (#13816, #13934, #13949, "
                                            "#14040 (+3 min))"), "blocking points first, each with its detail"


def test_the_prompt_asks_for_short_points_and_minor(tmp_path, monkeypatch):
    _, seen = _check(tmp_path, monkeypatch, {"pass": True})
    assert '"points"' in seen[0] and "minor" in seen[0] and "at most 12 words" in seen[0]
    assert "Never minor" in seen[0] and "When unsure, false" in seen[0]


def test_only_minor_points_pass_with_notes(tmp_path, monkeypatch):
    v, _ = _check(tmp_path, monkeypatch, {"pass": False, "missing": "comments late", "points": [LATE]})
    assert tuple(v) == (True, "", "ai")
    assert v.notes == [LATE["text"]] and v.points == []


def test_a_blocking_point_still_fails_with_every_point_kept(tmp_path, monkeypatch):
    v, _ = _check(tmp_path, monkeypatch, {"pass": False, "missing": "long sentence", "points": [LATE, WRONG]})
    passed, why, how = v
    assert (passed, how) == (False, "ai")
    assert why.startswith("- 1 post is missing the print-date photo (#14055)"), why
    assert v.points == [LATE, WRONG]


def test_no_points_falls_back_to_missing(tmp_path, monkeypatch):
    v, _ = _check(tmp_path, monkeypatch, {"pass": False, "missing": "deck missing"})
    assert tuple(v) == (False, "deck missing", "ai") and v.points == []


def test_verdict_is_still_a_three_tuple():
    v = AcceptanceVerdict(False, "x", "ai", points=[WRONG])
    passed, why, how = v
    assert (passed, why, how) == (False, "x", "ai") and len(v) == 3 and v.points == [WRONG]


def test_a_minor_only_job_is_done_and_tells_the_notes(tmp_path):
    reports = []
    feature, brain = _feature(tmp_path, reports)

    async def execute(task):
        return "Posted 14 posts.", "", False, {}

    async def check(task, result):
        return AcceptanceVerdict(True, "", "ai", notes=[LATE["text"]])

    feature._execute = execute
    feature._check_acceptance = check
    root = feature._ensure(str(brain))
    tid = feature.store.enqueue(root, "Post the pack", "post it", capability="files", status="ready",
                                metadata={"acceptance": ["every post is live"]})
    t = _run_once(feature, tid)
    assert t["status"] == "done", (t["status"], t.get("block_reason"))
    assert t["metadata"][ACCEPTANCE_NOTES_KEY] == [LATE["text"]]
    assert ACCEPTANCE_POINTS_KEY not in t["metadata"]
    (args, kwargs), = reports
    assert LATE["text"] in args[1] and ("Lưu ý nhỏ" in args[1] or "Small notes" in args[1]), args[1]


def test_a_failed_check_keeps_its_points_then_drops_them(tmp_path):
    feature, brain = _feature(tmp_path)
    verdicts = [AcceptanceVerdict(False, points_reason([WRONG]), "ai", points=[WRONG]),
                AcceptanceVerdict(False, points_reason([LATE, WRONG]), "ai", points=[LATE, WRONG]),
                AcceptanceVerdict(True, "", "ai")]

    async def execute(task):
        return "Posted 14 posts.", "", False, {}

    async def check(task, result):
        return verdicts.pop(0)

    feature._execute = execute
    feature._check_acceptance = check
    root = feature._ensure(str(brain))
    tid = feature.store.enqueue(root, "Post the pack", "post it", capability="files", status="ready",
                                metadata={"acceptance": ["every post is live"]})
    t = _run_once(feature, tid)
    assert t["status"] == "ready", "the first miss goes back to the worker once"
    assert t["metadata"][ACCEPTANCE_POINTS_KEY] == [WRONG]
    assert "#14055" in t["metadata"]["qa"][-1]["q"], "the worker reads the detail"
    t = _run_once(feature, tid)
    assert t["status"] == "blocked" and t["block_kind"] == "acceptance_failed"
    assert t["metadata"][ACCEPTANCE_POINTS_KEY] == [LATE, WRONG], "the latest round's points, not the first"
    ask = agent_jobs.ask_of(t)
    assert ask["kind"] == "check" and [p["text"] for p in ask["points"]] == [LATE["text"], WRONG["text"]]
    done, err = feature.store.resolve_acceptance(tid, "fix", note="Chỉ làm lại những chỗ sau:\n- 1 post")
    assert not err and ACCEPTANCE_POINTS_KEY not in done["metadata"], "a decision clears the points"
    assert done["metadata"]["qa"][-1]["a"].startswith("Chỉ làm lại"), "the ticked points ride along as the note"
    t = _run_once(feature, tid)
    assert t["status"] == "done" and ACCEPTANCE_POINTS_KEY not in t["metadata"]


def test_recheck_writes_and_clears_points(tmp_path):
    feature, brain = _feature(tmp_path)
    root = feature._ensure(str(brain))
    tid = feature.store.enqueue(root, "Deck", "make the deck", capability="files", status="ready",
                                metadata={"acceptance": ["deck exists"], ACCEPTANCE_NOTES_KEY: ["old note"]})
    feature.store._db.execute("UPDATE tasks SET status='done' WHERE id=?", (tid,))
    feature.store._db.commit()
    t = feature.store.set_acceptance(tid, "failed", "- x", meta={ACCEPTANCE_POINTS_KEY: [WRONG], ACCEPTANCE_NOTES_KEY: None})
    assert t["status"] == "blocked" and t["metadata"][ACCEPTANCE_POINTS_KEY] == [WRONG]
    assert ACCEPTANCE_NOTES_KEY not in t["metadata"]
    t, _ = feature.store.resolve_acceptance(tid, "accept")
    assert t["status"] == "done" and ACCEPTANCE_POINTS_KEY not in t["metadata"]


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
