"""Evidence-backed lessons (lesson_format, after Harness2's experience library).

    python tests/run.py lesson_format     (no network)

A `JAVIS_LESSON` line is stored only when it names the situation, the action and what the run showed. These tests
pin the parser, the stored form, the dedupe key, and the memory-file merge that moves a confirmed lesson up.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401

import agent_lessons as AL  # noqa: E402
import agent_rules  # noqa: E402
import lesson_format as LF  # noqa: E402


def test_three_labelled_parts_are_parsed():
    got = LF.parse("when: the owner asks for revenue | do: read it from the POS | evidence: my estimate was 12% off")
    assert got == {"cue": "the owner asks for revenue", "action": "read it from the POS",
                   "evidence": "my estimate was 12% off"}


def test_vietnamese_labels_any_case_and_accents():
    got = LF.parse("Khi: chủ hỏi doanh thu | LÀM: lấy số từ POS | Bằng chứng: số tự tính lệch 12%")
    assert got and got["cue"] == "chủ hỏi doanh thu" and got["evidence"] == "số tự tính lệch 12%"
    assert LF.parse("khi: chu hoi doanh thu | lam: lay so tu POS | bang chung: so tu tinh lech 12%")


def test_a_lesson_without_evidence_is_refused():
    for raw in ("Chủ thích báo cáo dạng bảng.",
                "when: sending a report | do: use a table",
                "when: sending a report | do: use a table | evidence:",
                "when: sending a report | do: use a table | evidence: none",
                "when: sending a report | do: use a table | evidence: không có",
                "when: sending a report | do: use a table | evidence: ok",
                "do: use a table | evidence: the owner rewrote the list as a table",
                "note: x | when: sending a report | do: use a table | evidence: the owner rewrote it"):
        assert LF.parse(raw) is None, raw
    assert LF.accept(["Chủ thích báo cáo dạng bảng."]) == []


def test_a_pipe_inside_a_part_stays_in_it_and_colons_are_kept():
    got = LF.parse("when: the report runs at 8:00 | do: check the export first | evidence: the 8:00 run read "
                   "an empty file | the 8:05 run did not")
    assert got["cue"] == "the report runs at 8:00"
    assert got["evidence"] == "the 8:00 run read an empty file | the 8:05 run did not"


def test_stored_form_and_length_cap():
    one = LF.accept(["When:  A shop export  | Do: use Net |  Evidence: Gross minus Net equalled the discounts "])
    assert one == ["when: A shop export | do: use Net | evidence: Gross minus Net equalled the discounts"]
    long = LF.accept(["when: " + "s" * 200 + " | do: " + "a" * 200 + " | evidence: " + "e" * 200])[0]
    assert len(long) <= LF.TEXT_MAX
    assert long.startswith("when: s") and "| do: a" in long and "| evidence: e" in long
    # What to do survives the longest: the evidence and the situation are shortened first.
    short_cue = LF.accept(["when: short cue | do: " + "a" * 120 + " | evidence: " + "e" * 300])[0]
    assert ("a" * 120) in short_cue and len(short_cue) <= LF.TEXT_MAX


def test_dedupe_key_ignores_evidence_and_leaves_other_text_whole():
    a = LF.dedup_text("when: chủ hỏi doanh thu | do: lấy số từ POS | evidence: lần một chủ sửa số")
    b = LF.dedup_text("when: chủ hỏi doanh thu | do: lấy số từ POS | evidence: lần hai POS trả số khác")
    assert a == b == "when: chủ hỏi doanh thu | do: lấy số từ POS"
    assert LF.dedup_text("Bài học cũ một dòng.") == "Bài học cũ một dòng."


def test_a_long_lesson_keeps_one_dedupe_key_whatever_its_evidence():
    cue, action = "s" * 160, "a" * 163
    short = LF.accept([f"when: {cue} | do: {action} | evidence: the owner corrected it"])[0]
    long = LF.accept([f"when: {cue} | do: {action} | evidence: " + "the POS export showed Net below Gross " * 2])[0]
    assert len(short) <= LF.TEXT_MAX and len(long) <= LF.TEXT_MAX
    assert LF.dedup_text(short) == LF.dedup_text(long)
    assert AL.text_key(short) == AL.text_key(long)
    assert "evidence: the owner corrected it" in short


def test_memory_section_moves_a_confirmed_lesson_up_and_keeps_new_evidence():
    first = "when: chủ hỏi doanh thu | do: lấy số từ POS | evidence: lần một chủ sửa số"
    text = agent_rules.merge_bullets("", "## L", [first, "bài học khác"], cap=15, key=LF.dedup_text, refresh=True)
    again = "when: Chủ hỏi doanh thu. | do: lấy số từ POS | evidence: lần hai POS trả số khác"
    text = agent_rules.merge_bullets(text, "## L", [again], cap=15, key=LF.dedup_text, refresh=True)
    bullets = [x for x in text.splitlines() if x.startswith("- ")]
    assert bullets == ["- bài học khác", "- " + again]


def test_owner_rules_merge_is_unchanged():
    text = agent_rules.merge_bullets("", "## R", ["Luật một.", "Luật hai."])
    text = agent_rules.merge_bullets(text, "## R", ["LUẬT MỘT"])
    assert [x for x in text.splitlines() if x.startswith("- ")] == ["- Luật một.", "- Luật hai."]


if __name__ == "__main__":
    # CI runs each file as a script (`python tests/python/test_x.py`), not through pytest.
    import sys
    try:
        import pytest
    except ImportError:
        print("skipped: pytest not installed")
        sys.exit(0)
    sys.exit(pytest.main([__file__, "-q"]))
