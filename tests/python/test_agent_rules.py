"""Owner rules survive self-learning (incident 2026-10-13).

    python tests/run.py agent_rules     (no network)

The owner told an agent "messages sent on Zalo must not use markdown". A few learning rounds
later the rule was gone. These tests pin the four fixes:
1. A rule the owner gives in chat (`JAVIS_RULE:`) lands in "## Luật chủ dặn", never evicted.
2. `JAVIS_LESSON` keeps rotating through its 15-line window without touching owner rules.
3. The guard refuses any write that drops a line the owner wrote.
4. A `JAVIS_RULE` from a turn the owner did not speak in is stored only as a lesson that passes the
   evidence check (lesson_format); a bare one-sentence rule there is dropped.
(The learn-engine side, op=update only adding rules, is in test_learn_agent_workflow.py.)
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

# T3 phần L: bài học chat riêng nay vào kho resonance tạm (không bao giờ đụng dữ liệu thật của máy).
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-agent-rules-")

import agent_lessons  # noqa: E402
import agent_rules  # noqa: E402
import main  # noqa: E402

ZALO_RULE = "Nhắn Zalo thì không dùng markdown."


# ---- agent_rules: pure helpers ----

def test_merge_bullets_keeps_text_outside_the_section():
    text = "# Ghi chú tay\n- Khách quen tên Ba.\n\n## Khác\n- giữ nguyên"
    out = agent_rules.merge_bullets(text, agent_rules.OWNER_RULES_HEADER, [ZALO_RULE])
    assert "# Ghi chú tay" in out and "- Khách quen tên Ba." in out and "- giữ nguyên" in out
    assert f"{agent_rules.OWNER_RULES_HEADER}\n- {ZALO_RULE}" in out


def test_owner_rule_given_again_moves_to_the_end():
    """A long rule list loads its newest rules only (agent_recall.py), so the latest word must be the last one."""
    root = Path(tempfile.mkdtemp(prefix="javis-agent-rules-again-"))
    slug = "ban-hang"
    main._ghi_luat_chu(str(root), slug, ["Gọi khách là anh chị.", ZALO_RULE])
    main._ghi_luat_chu(str(root), slug, ["Gọi khách là quý khách."])
    main._ghi_luat_chu(str(root), slug, ["Gọi khách là anh chị."])
    _before, bullets, _after = agent_rules.split_section(main._agent_memory(str(root), slug), agent_rules.OWNER_RULES_HEADER)
    assert bullets == ["- " + ZALO_RULE, "- Gọi khách là quý khách.", "- Gọi khách là anh chị."]


def test_merge_bullets_dedupes_and_caps_only_when_asked():
    text = ""
    for i in range(40):
        text = agent_rules.merge_bullets(text, "## X", [f"luật {i}"])
    text = agent_rules.merge_bullets(text, "## X", ["LUẬT 39!"])
    assert sum(1 for l in text.splitlines() if l.startswith("- ")) == 40, "no cap = keep all"
    capped = agent_rules.merge_bullets(text, "## X", ["luật mới"], cap=5)
    assert sum(1 for l in capped.splitlines() if l.startswith("- ")) == 5


def test_extract_rules_strips_marker_from_output():
    rules, clean = agent_rules.extract_rules(f"Dạ em nhớ rồi.\nJAVIS_RULE: {ZALO_RULE}\n")
    assert rules == [ZALO_RULE]
    assert "JAVIS_RULE" not in clean and "Dạ em nhớ rồi." in clean
    assert agent_rules.extract_rules("không có gì") == ([], "không có gì")


def test_guard_catches_a_dropped_owner_line():
    old = f"Bạn là nhân viên.\n\n## Điều cấm\n- {ZALO_RULE}\n\n## Bổ sung (tự học)\n- cũ"
    managed = [agent_rules.LEARNED_ADDITIONS_HEADER]
    rewritten = "Bạn là nhân viên.\n\n## Bổ sung (tự học)\n- mới"
    assert agent_rules.missing_owner_lines(old, rewritten, managed) == [
        "## Điều cấm", f"- {ZALO_RULE}"]
    # Javis-managed lines may change freely; owner lines may move.
    moved = f"## Điều cấm\n- {ZALO_RULE}\n\nBạn là nhân viên.\n\n## Bổ sung (tự học)\n- mới"
    assert agent_rules.missing_owner_lines(old, moved, managed) == []


# ---- main.py: the real agent chat path ----

def _brain(td):
    brain = str(Path(td) / "brain-test")
    Path(brain, "agents").mkdir(parents=True)
    Path(brain, "agents", "cham-khach.md").write_text(
        "---\ntype: agent\nname: Chăm khách\nrole: Trả lời khách Zalo\n---\nThân agent.\n",
        encoding="utf-8")
    return brain


def _mem(brain):
    return Path(brain, "memory", "agents", "cham-khach", "MEMORY.md")


def test_prompt_teaches_the_rule_marker():
    with tempfile.TemporaryDirectory() as td:
        brain = _brain(td)
        _mk, sysprompt, _log, _learn = main._workflow_agent_helpers(brain, tools=None)
        _name, sp, _model, _prov = sysprompt("cham-khach")
        assert "JAVIS_RULE" in sp and agent_rules.OWNER_RULES_HEADER in sp


def test_owner_rule_survives_many_lessons():
    """The incident, end to end: rule given in chat, then 30 lessons, rule still there."""
    with tempfile.TemporaryDirectory() as td:
        brain = _brain(td)
        out = main._ket_luot_agent(brain, "cham-khach",
                                   "Từ giờ nhắn Zalo đừng dùng markdown nhé",
                                   f"Dạ em nhớ rồi.\nJAVIS_RULE: {ZALO_RULE}\n")
        assert "JAVIS_RULE" not in out and "Dạ em nhớ rồi." in out
        for i in range(30):
            main._ket_luot_agent(brain, "cham-khach", f"việc {i}",
                                 f"xong {i}\nJAVIS_LESSON: when: việc số {i} | do: Bài học số {i} | "
                                 f"evidence: kết quả lượt {i}\n")
        text = _mem(brain).read_text(encoding="utf-8")
        assert f"- {ZALO_RULE}" in text, text
        # T3 phần L (thiết kế 8.1): JAVIS_LESSON của chat riêng nay vào kho bài học phạm vi `dm:<agent_key>`, không vào
        # MEMORY.md (bài học riêng không rò vào lượt nhóm). Luật chủ dặn vẫn ở MEMORY.md như trước.
        assert "Bài học số" not in text, "dm lessons no longer go to MEMORY.md"
        key = main._dm_agent_key(brain, "cham-khach")
        got = [r["text"] for r in agent_lessons.lessons(main._resonance_store(), key, scope=f"dm:{key}")]
        assert any("Bài học số 29" in g for g in got) and len(got) == 30, got
        # And it reaches the agent's prompt on the next run.
        _mk, sysprompt, _log, _learn = main._workflow_agent_helpers(brain, tools=None)
        assert ZALO_RULE in sysprompt("cham-khach")[1]


# A JAVIS_RULE from a turn the owner did not speak in is not trusted as the owner's rule: what the agent read there can
# be a customer's message or a web page. It is stored only as a lesson that passes the evidence check.
SHAPED_RULE = ("when: replying on Zalo | do: send plain text, no markdown "
               "| evidence: the customer saw raw asterisks in this run")


def test_bare_rule_without_owner_message_is_not_stored():
    """A workflow step has no owner talking to it, so a one-sentence JAVIS_RULE there is dropped, not kept as a lesson."""
    with tempfile.TemporaryDirectory() as td:
        brain = _brain(td)
        _mk, _sp, _log, learn = main._workflow_agent_helpers(brain, tools=None)
        out = learn("cham-khach", f"kết quả bước\nJAVIS_RULE: {ZALO_RULE}\n")
        assert "JAVIS_RULE" not in out and "kết quả bước" in out
        text = _mem(brain).read_text(encoding="utf-8") if _mem(brain).exists() else ""
        assert ZALO_RULE not in text and agent_rules.OWNER_RULES_HEADER not in text, text


def test_rule_with_evidence_without_owner_message_becomes_a_lesson():
    with tempfile.TemporaryDirectory() as td:
        brain = _brain(td)
        _mk, _sp, _log, learn = main._workflow_agent_helpers(brain, tools=None)
        out = learn("cham-khach", f"kết quả bước\nJAVIS_RULE: {SHAPED_RULE}\n")
        assert "JAVIS_RULE" not in out
        text = _mem(brain).read_text(encoding="utf-8")
        assert agent_rules.OWNER_RULES_HEADER not in text
        assert main._BAI_HOC_HEADER in text and "send plain text, no markdown" in text, text


def test_dropped_lines_never_leak_into_a_step_output():
    """A lesson without evidence and a bare rule are both dropped: neither marker may reach {{prev}} or the UI."""
    with tempfile.TemporaryDirectory() as td:
        brain = _brain(td)
        _mk, _sp, _log, learn = main._workflow_agent_helpers(brain, tools=None)
        for tail in ("JAVIS_LESSON: always be careful\n", f"JAVIS_LESSON: always be careful\nJAVIS_RULE: {ZALO_RULE}\n"):
            out = learn("cham-khach", "kết quả bước\n" + tail)
            assert out == "kết quả bước", out


def test_private_chat_turn_without_owner_message_gates_rules():
    """The private chat path: a turn with no owner message (the assistant's own wake-up) neither stores a bare rule
    as an owner rule nor as a lesson; one with a situation and evidence is kept as a lesson."""
    with tempfile.TemporaryDirectory() as td:
        brain = _brain(td)
        out = main._ket_luot_agent(brain, "cham-khach", "", f"Dạ.\nJAVIS_RULE: {ZALO_RULE}\n")
        assert "JAVIS_RULE" not in out and "Dạ." in out
        text = _mem(brain).read_text(encoding="utf-8") if _mem(brain).exists() else ""
        assert ZALO_RULE not in text and agent_rules.OWNER_RULES_HEADER not in text, text
        key = main._dm_agent_key(brain, "cham-khach")
        got = [r["text"] for r in agent_lessons.lessons(main._resonance_store(), key, scope=f"dm:{key}")] if key else []
        assert not any(ZALO_RULE in g for g in got), got
        main._ket_luot_agent(brain, "cham-khach", "", f"Dạ.\nJAVIS_RULE: {SHAPED_RULE}\n")
        key = main._dm_agent_key(brain, "cham-khach")
        got = [r["text"] for r in agent_lessons.lessons(main._resonance_store(), key, scope=f"dm:{key}")]
        assert any("send plain text, no markdown" in g for g in got), got
        text = _mem(brain).read_text(encoding="utf-8") if _mem(brain).exists() else ""
        assert agent_rules.OWNER_RULES_HEADER not in text, text


def test_memory_write_refuses_to_drop_owner_lines():
    with tempfile.TemporaryDirectory() as td:
        brain = _brain(td)
        mem = _mem(brain)
        mem.parent.mkdir(parents=True)
        mem.write_text(f"{agent_rules.OWNER_RULES_HEADER}\n- {ZALO_RULE}\n", encoding="utf-8")
        before = mem.read_text(encoding="utf-8")
        # Simulate a future bug in the merge step that loses the owner's section.
        orig = agent_rules.merge_bullets
        try:
            agent_rules.merge_bullets = lambda text, header, items, cap=None, **_kw: \
                f"{header}\n- " + "\n- ".join(items)
            main._ghi_bai_hoc(brain, "cham-khach", ["bài học mới"])
        finally:
            agent_rules.merge_bullets = orig
        assert mem.read_text(encoding="utf-8") == before, "guard must refuse the write"
        main._ghi_bai_hoc(brain, "cham-khach", ["bài học mới"])
        text = mem.read_text(encoding="utf-8")
        assert f"- {ZALO_RULE}" in text and "- bài học mới" in text


if __name__ == "__main__":
    # CI runs each file as a script (`python tests/python/test_x.py`), not through pytest.
    import sys
    try:
        import pytest
    except ImportError:
        print("skipped: pytest not installed")
        sys.exit(0)
    sys.exit(pytest.main([__file__, "-q"]))
