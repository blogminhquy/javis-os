"""The six criteria every independent check of finished work applies (verify_rubric.py, after Harness2).

    python tests/run.py verify_rubric        (no network, no model call)

Three checkers send them: the acceptance checker of a Kanban job, the verify agent of a workflow step (both runners)
and the verify run of a loop. Each is driven here with a fake engine and its real prompt is read back.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-rubric-"))

import pytest  # noqa: E402

import verify_rubric as VR  # noqa: E402
from test_workflow_stop_asks_owner import FAIL, PASS, _drain, _workflow_brain  # noqa: E402

NAMES = [name for name, _ in VR.CRITERIA]


def _has_rubric(text):
    return all(n in text for n in NAMES) and VR.SHOW_RULE in text


def test_six_criteria_and_the_rule_for_failing():
    assert NAMES == ["Delivery", "Conformance", "Source fidelity", "Internal consistency", "Operational fitness",
                     "Finish"]
    b = VR.block()
    assert _has_rubric(b) and b.startswith("QUALITY CRITERIA")
    assert "What you cannot check is not a failure" in b
    assert VR.block("ALSO CHECK").startswith("ALSO CHECK (check each one):")


def test_rounding_and_live_figures_are_not_failures():
    """A checker that recomputes a sum of rounded parts, or re-reads today's sales, must not fail correct work: that
    redoes a step (maybe one that posts) and ends in a stop for the owner."""
    assert "rounding" in VR.SHOW_RULE and "99 or 101 percent" in VR.SHOW_RULE
    assert "live figure" in VR.SHOW_RULE and "moved after the work read it" in VR.SHOW_RULE
    assert "in the language of the task" in VR.SHOW_RULE
    assert "fail only" not in VR.LOOP_FULL_NOTE.lower(), "the full-access note must not override the rubric"
    assert "not a failure in itself" in VR.LOOP_FULL_NOTE


def test_a_report_cut_for_length_says_so():
    assert VR.clip("short", 10) == "short"
    cut = VR.clip("x" * 20, 10)
    assert cut == "x" * 10 + "\n" + VR.CUT_NOTE and "not part of the work" in VR.CUT_NOTE


def test_every_prompt_text_is_english():
    texts = [VR.block(), VR.STEP_VERIFIER_ROLE, VR.LOOP_VERIFIER_ROLE, VR.LOOP_FULL_NOTE, VR.LOOP_READ_ONLY_NOTE,
             VR.CUT_NOTE,
             *VR.LOOP_FOCUS.values(), *VR.step_verifier("", "", ""), VR.step_retry("", "", "", ""),
             VR.loop_verifier("", "")]
    for t in texts:
        assert t.isascii(), t
        assert chr(0x2014) not in t and chr(0x2013) not in t   # no em or en dash


def test_step_verifier_keeps_the_json_contract_and_the_agent():
    system, prompt = VR.step_verifier("AGENT BODY", "Viết bài về giá", "Bài viết: giá 120k")
    assert system.startswith("AGENT BODY\n\n") and '"pass"' in system and '"fixes"' in system
    assert "language of the task" in system
    assert "ORIGINAL TASK:\nViết bài về giá" in prompt
    assert f"{VR.STEP_RESULT_HEADING}\nBài viết: giá 120k" in prompt
    assert _has_rubric(prompt)


def test_step_retry_carries_the_feedback_and_caps_the_previous_result():
    p = VR.step_retry("TASK", "x" * 9000, "tổng sai", "cộng lại")
    assert p.startswith("TASK\n\n") and "x" * 8000 in p and "x" * 8001 not in p
    assert "- Problem: tổng sai" in p and "- To fix: cộng lại" in p


@pytest.mark.parametrize("profile,goal,mode,has,lacks", [
    ("code", "custom", "auto", ["py_compile", "node --check"], [VR.LOOP_READ_ONLY_NOTE, VR.LOOP_FULL_NOTE]),
    ("code", "custom", "full", ["py_compile", VR.LOOP_FULL_NOTE], [VR.LOOP_READ_ONLY_NOTE]),
    ("files", "business", "auto", ["invents no number", VR.LOOP_READ_ONLY_NOTE], [VR.LOOP_FULL_NOTE]),
    ("files", "brain", "full", ["citation", VR.LOOP_FULL_NOTE], [VR.LOOP_READ_ONLY_NOTE]),
    ("files", "anything", "auto", [VR.LOOP_FOCUS["other"], VR.LOOP_READ_ONLY_NOTE], []),
])
def test_loop_focus_keeps_the_old_rules_per_goal_and_level(profile, goal, mode, has, lacks):
    focus = VR.loop_focus(profile, goal, mode)
    assert all(x in focus for x in has), focus
    assert not any(x in focus for x in lacks), focus


def test_loop_verifier_prompt():
    p = VR.loop_verifier("Doanh thu tuần: 12.000.000", "FOCUS")
    assert "Doanh thu tuần: 12.000.000" in p and "This loop: FOCUS." in p and _has_rubric(p)
    assert '"pass"' in p and '"reason"' in p


# ---- the real checkers ----

@pytest.mark.parametrize("graph", [False, True])
def test_both_workflow_runners_send_the_rubric_and_the_feedback(tmp_path, monkeypatch, graph):
    main, calls = _workflow_brain(tmp_path, monkeypatch, [FAIL, PASS], graph=graph)
    _drain(main._execute_workflow_raw("brain", "demo", input="S07", tools=["Read"], mode="auto"))
    checks = [p for p in calls if VR.STEP_RESULT_HEADING in p]
    assert len(checks) == 2, calls
    assert all(_has_rubric(p) and "ORIGINAL TASK:" in p for p in checks)
    retry = [p for p in calls if "# VERIFIER FEEDBACK:" in p]
    assert retry and "trang giá bị timeout" in retry[0] and "- To fix: thêm giá" in retry[0]


def test_the_kanban_acceptance_checker_sends_the_rubric(tmp_path):
    from tasks import TasksDeps, TasksFeature

    async def _no_workflow(*_a, **_k):
        if False:
            yield {}

    brain = tmp_path / "brain"
    brain.mkdir()
    feature = TasksFeature(TasksDeps(
        brain_root=lambda _b: str(brain), atomic_write_text=lambda p, t: None, execute_workflow=_no_workflow,
        workflows_dir=lambda _b: brain / "workflows", build_system_prompt=lambda _b: "", aux_model=lambda: None,
        safe_tools=["Read"], state_dir=tmp_path / "state", report=None))
    feature._base_cli = lambda *a, **k: object()
    prompts = []

    async def query(_cli, prompt):
        prompts.append(prompt)
        return '{"pass": false, "missing": "Internal consistency: the parts add up to 11, not 12"}', "", []

    feature._query = query
    task = {"intent": "Báo cáo doanh thu tuần", "metadata": {"acceptance": ["report.md exists"]}}
    passed, why, how = asyncio.run(feature._check_acceptance(task, "Tổng 12, gồm 5 và 6. Đã ghi report.md."))
    assert prompts and "report.md exists" in prompts[0] and _has_rubric(prompts[0])
    assert prompts[0].index("ALSO CHECK THE WORK ITSELF") < prompts[0].index("WORKER REPORT")
    assert "in the language of the goal" in prompts[0], "missing is shown to the owner on the card"
    assert VR.CUT_NOTE not in prompts[0]
    assert (passed, how) == (False, "ai") and "Internal consistency" in why

    prompts.clear()
    long_report = "| kênh | doanh thu |\n" + "| online | 1.000.000 |\n" * 600
    asyncio.run(feature._check_acceptance(task, long_report))
    assert VR.CUT_NOTE in prompts[0], "a report over 8000 characters is marked as cut, not as unfinished"


def test_no_criteria_still_means_no_extra_model_call(tmp_path):
    """The rubric rides on checks that already run: a job without done conditions is not checked by a model."""
    from tasks import TasksDeps, TasksFeature

    async def _no_workflow(*_a, **_k):
        if False:
            yield {}

    feature = TasksFeature(TasksDeps(
        brain_root=lambda _b: str(tmp_path), atomic_write_text=lambda p, t: None, execute_workflow=_no_workflow,
        workflows_dir=lambda _b: tmp_path / "workflows", build_system_prompt=lambda _b: "", aux_model=lambda: None,
        safe_tools=["Read"], state_dir=tmp_path / "state", report=None))
    called = []

    async def query(_cli, prompt):
        called.append(prompt)
        return '{"pass": true}', "", []

    feature._query = query
    assert asyncio.run(feature._check_acceptance({"metadata": {}}, "Done.")) == (True, "", "none")
    assert not called


@pytest.mark.parametrize("mode,note", [("auto", VR.LOOP_READ_ONLY_NOTE), ("full", VR.LOOP_FULL_NOTE)])
def test_the_loop_verify_run_sends_the_rubric(tmp_path, mode, note):
    """A real loop round at `auto` and `full` with a fake engine: the round, then its read-only verify run."""
    from pathlib import Path
    import self_improve

    brain = tmp_path / "brain"

    def atomic(path, text):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")

    feat = self_improve.LoopFeature(self_improve.LoopDeps(
        build_system_prompt=lambda b: "SYS", brain_root=lambda b: str(brain), aux_model=lambda: None,
        atomic_write_text=atomic, project_root=Path("."), state_dir=tmp_path / "state",
        safe_tools=["Read", "Write"], readonly_tools=["Read", "Glob", "Grep", "LS"]))
    prompts, roles = [], []
    answers = ["Doanh thu tuần 12.000.000, gồm 5.000.000 và 6.000.000.",
               '{"pass": false, "reason": "Internal consistency: 5 + 6 = 11, not 12"}']

    class FakeCli:
        max_wall_s = 0

        def is_available(self):
            return True

        async def query(self, prompt):
            prompts.append(prompt)
            yield {"type": "final", "content": answers.pop(0) if answers else ""}

    def make_cli(loop, cwd, sysprompt, for_verify=False, **_k):
        roles.append((sysprompt, for_verify))
        return FakeCli()

    feat._make_cli = make_cli
    (brain / "Javis" / "loops").mkdir(parents=True)
    (brain / "Javis" / "loops" / "doanh-thu.md").write_text(
        f"---\nname: doanh-thu\ngoal: business\nmode: {mode}\nenabled: false\nnotify: false\n---\n"
        "Tổng hợp doanh thu tuần.\n", encoding="utf-8")
    r = asyncio.run(feat.run_cycle("brain", "doanh-thu", "manual"))
    assert len(prompts) == 2, prompts
    verify = prompts[1]
    assert roles[1] == (VR.LOOP_VERIFIER_ROLE, True)
    assert _has_rubric(verify) and "Doanh thu tuần 12.000.000" in verify
    assert "invents no number" in verify and note in verify
    assert not r.get("ok") and "Internal consistency" in (r.get("verify") or "")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
