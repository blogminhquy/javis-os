"""Agent recall: an assistant's memory loaded by search instead of whole (2026-11-27).

    python -m pytest tests/python/test_agent_recall.py

Design: docs/superpowers/specs/2026-11-27-agent-recall-design.md.
"""
from _paths import ROOT, SERVER  # noqa: F401

import time

import pytest

import agent_recall as ar
import agent_rules
import voice_persona

RULES = ("## Luật chủ dặn\n"
         "- Nhắn Zalo thì không dùng markdown.\n"
         "- Xưng em, gọi khách là anh chị.\n")
PRICE = ("## Bảng giá nước mắm\n"
         "- Chai 500ml cá cơm 40 độ đạm: giá đại lý 85.000đ, giá lẻ 110.000đ.\n"
         "- Thùng 12 chai được chiết khấu 5%.\n")
SHIP = ("## Giao hàng\n"
        "- Phí ship nội thành 20.000đ, đơn trên 500.000đ miễn phí.\n"
        "- Đổi trả trong 7 ngày nếu chai vỡ, khách gửi ảnh.\n")


def filler(n):
    return "".join(f"## Ghi chú {i}\n- Khách {i} thích món kho rim, đã mua {i} lần trong tháng.\n\n" for i in range(n))


def big_memory(extra=""):
    return "Bạn là trợ lý bán hàng LCX.\n\n" + RULES + "\n" + PRICE + "\n" + SHIP + "\n" + extra + filler(300)


@pytest.fixture
def recall(tmp_path):
    r = ar.AgentRecall(tmp_path)
    yield r
    r.index.close()


def test_normalize_and_terms():
    assert ar.normalize("Giá ĐẠI lý") == "gia dai ly"
    assert ar.terms("em có tạo được ảnh không") == ["tao"], "pronouns and filler are not search words"
    assert ar.terms("giá sỉ nước mắm") == ["gia", "si", "nuoc", "mam"]


def test_small_memory_is_unchanged(recall):
    text = "Bạn là trợ lý.\n\n" + RULES + PRICE
    prep = recall.prepare("b::small", text)
    assert prep.plan.whole and not prep.indexed
    assert prep.memory_text == text, "byte for byte the old behaviour"
    assert recall.recall(prep, "giá đại lý")[0] == ""
    assert not recall.index.path.exists(), "a small assistant never creates the index file"


def test_rules_always_loaded_and_the_rest_searchable(recall):
    text = big_memory()
    assert len(text) > ar.MIN_CHARS
    prep = recall.prepare("b::lcx", text)
    sys_text = prep.memory_text
    assert "Nhắn Zalo thì không dùng markdown" in sys_text, "an owner rule is there whatever the question"
    assert "Bạn là trợ lý bán hàng LCX" in sys_text, "the opening text is part of the constitution"
    assert "85.000" not in sys_text, "knowledge is not preloaded"
    assert "Memory map" in sys_text and "Bảng giá nước mắm" in sys_text, "the map names what can be looked up"
    assert len(sys_text) < ar.CORE_MAX + ar.MAP_MAX + 200

    block, hits = recall.recall(prep, "giá đại lý chai 500ml bao nhiêu")
    assert "85.000" in block and block.startswith("[RECALLED MEMORY")
    assert hits[0].title == "Bảng giá nước mắm"
    block2, _ = recall.recall(prep, "phí ship đơn 600 nghìn")
    assert "miễn phí" in block2 and "85.000" not in block2

    assert recall.recall(prep, "em có tạo được ảnh không")[0] == "", "an unrelated question loads nothing"
    assert recall.recall(prep, "Zalo markdown")[0] == "", "rules already in the prompt are not recalled twice"


def test_unaccented_query_finds_accented_note(recall):
    prep = recall.prepare("b::lcx", big_memory())
    assert "85.000" in recall.recall(prep, "gia dai ly")[0]


def test_rules_over_the_cap_are_searchable_and_flagged(recall):
    many_rules = "## Luật bán hàng\n" + "".join(
        f"- Quy định số {i}: khi khách hỏi về sản phẩm mã SP{i:04d} thì báo kho trước khi chốt.\n" for i in range(400))
    text = big_memory(many_rules)
    prep = recall.prepare("b::rules", text)
    assert prep.plan.overflow, "rules beyond the cap are not dropped silently"
    assert len(prep.plan.core) <= ar.CORE_MAX
    assert "Nhắn Zalo thì không dùng markdown" in prep.memory_text
    assert "did not fit above" in prep.memory_text
    block, hits = recall.recall(prep, "sản phẩm SP0390")
    assert "SP0390" in block and hits[0].kind == "rule"
    assert recall.constitution_overflow(text) > 0
    assert recall.constitution_overflow(big_memory()) == 0


def owner_rule(i, text="khi khách hỏi mã SP{i:04d} thì báo kho trước khi chốt, không tự hứa ngày giao"):
    return f"- Luật số {i}: " + text.replace("{i:04d}", f"{i:04d}") + "."


def owner_memory(count, extra="", before=""):
    """Rules appended one after another by `agent_rules.merge_bullets`, as Javis does."""
    text = before
    for start in range(0, count, 50):
        rules = [owner_rule(i)[2:] for i in range(start, min(count, start + 50))]
        text = agent_rules.merge_bullets(text, agent_rules.OWNER_RULES_HEADER, rules)
    return text + "\n\n" + extra


def loaded_rules(text):
    return [line for line in text.split("\n") if line.startswith("- Luật số ")]


def test_newest_owner_rules_are_loaded_and_the_older_ones_searchable(recall):
    text = owner_memory(300, PRICE)
    prep = recall.prepare("b::owner", text)
    loaded = loaded_rules(prep.memory_text)
    assert loaded and loaded == [owner_rule(i) for i in range(300 - len(loaded), 300)], "the newest, in their order"
    assert len(prep.plan.core) <= ar.CORE_MAX
    assert prep.memory_text.count(agent_rules.OWNER_RULES_HEADER) == 1
    assert "shows only the newest rules" in prep.memory_text
    older = loaded_rules("\n".join(s.text for s in prep.plan.overflow))
    assert older + loaded == [owner_rule(i) for i in range(300)], "no rule is lost or repeated"
    block, hits = recall.recall(prep, "khách hỏi mã SP0003")
    assert owner_rule(3) in block and hits[0].kind == ar.OLDER_RULE
    assert (hits[0].line_start, hits[0].line_end) == (5, 5), "the passage knows its line in the file"


def test_a_new_rule_replaces_the_old_one_in_the_prompt(recall):
    old = "Xin chào khách bằng từ quý khách."
    text = agent_rules.merge_bullets("", agent_rules.OWNER_RULES_HEADER, [old])
    text = agent_rules.merge_bullets(text, agent_rules.OWNER_RULES_HEADER, [owner_rule(i)[2:] for i in range(200)])
    text = agent_rules.merge_bullets(text, agent_rules.OWNER_RULES_HEADER, ["Xin chào khách bằng từ anh chị."])
    prep = recall.prepare("b::fix", text)
    assert "bằng từ anh chị" in prep.memory_text, "the correction the owner just gave"
    assert old not in prep.memory_text


def test_a_rule_given_again_becomes_the_newest(recall):
    header = agent_rules.OWNER_RULES_HEADER
    text = agent_rules.merge_bullets("", header, ["Gọi khách là anh chị."] + [owner_rule(i)[2:] for i in range(150)])
    text = agent_rules.merge_bullets(text, header, ["Gọi khách là quý khách."])
    text = agent_rules.merge_bullets(text, header, ["Gọi khách là anh chị."], refresh=True)
    loaded = recall.prepare("b::again", text).memory_text
    assert loaded.index("quý khách") < loaded.index("anh chị"), "the owner's latest word is the last one"
    assert text.count("anh chị") == 1
    nested = f"{header}\n- Khi giao hàng:\n  - gọi trước\n- Luật khác."
    again = agent_rules.merge_bullets(nested, header, ["Khi giao hàng:"], refresh=True)
    assert again == f"{header}\n- Luật khác.\n- Khi giao hàng:\n  - gọi trước", "details move with their rule"
    detail = f"{header}\n- Khách sỉ:\n  - Giảm 10%.\n- Luật khác."
    assert agent_rules.merge_bullets(detail, header, ["Giảm 10%."]) == detail
    alone = agent_rules.merge_bullets(detail, header, ["Giảm 10%."], refresh=True)
    assert alone == detail + "\n- Giảm 10%.", "a detail stays with its rule; the owner's new words are their own rule"
    assert agent_rules.merge_bullets(alone, header, ["Giảm 10%."], refresh=True) == alone
    symbol = f"{header}\n- Đơn > 500k thì miễn ship.\n- Không dùng 👍"
    given = ["Đơn < 500k thì miễn ship.", "Không dùng 🎉"]
    marks = f"{header}\n- Không dùng dấu !"
    assert agent_rules.merge_bullets(marks, header, ["Không dùng dấu ;"], refresh=True).count("Không dùng") == 2
    both = agent_rules.merge_bullets(symbol, header, given, refresh=True)
    assert both == symbol + "\n- Đơn < 500k thì miễn ship.\n- Không dùng 🎉", "another symbol is another rule"
    mixed = f"{header}\n  - Luật A.\n- Luật B:\n  - chi tiết B\n- Luật C."
    moved = agent_rules.merge_bullets(mixed, header, ["Luật B:"], refresh=True)
    assert moved == f"{header}\n  - Luật A.\n- Luật C.\n- Luật B:\n  - chi tiết B"
    twice = f"{header}\n- Luật A.\n- Luật A.\n- Luật B."
    moved = agent_rules.merge_bullets(twice, header, ["Luật A.", "Luật C."], refresh=True)
    assert moved == f"{header}\n- Luật A.\n- Luật B.\n- Luật A.\n- Luật C."
    assert not agent_rules.missing_owner_lines(twice, moved, [])


def test_section_marked_always_comes_before_the_newest_rules(recall):
    opening = "\n".join(f"Dòng mở đầu {i} do chủ viết tay cho vai này." for i in range(90))
    pinned = "## Luật gốc (luôn nạp)\n" + "\n".join(f"- Điều gốc {i}: luôn giữ lời hứa với khách." for i in range(20))
    prep = recall.prepare("b::pinned", owner_memory(120, before=opening + "\n\n" + pinned))
    assert "Điều gốc 0:" in prep.memory_text and "Điều gốc 19:" in prep.memory_text
    assert owner_rule(119) in prep.memory_text
    assert len(prep.plan.core) <= ar.CORE_MAX
    long_rules = "## Quy tắc chung\n" + "\n".join(f"- Quy tắc {i}: luôn giữ lời hứa với khách hàng." for i in range(160))
    prep = recall.prepare("b::pinned2", owner_memory(120, before=long_rules))
    assert owner_rule(119) in prep.memory_text, "even a long section leaves room for a few of the newest rules"
    assert "Quy tắc 100:" in prep.memory_text


def test_voice_call_gets_the_newest_rules():
    text = "## Bài học (tự học)\n- Bài học cũ.\n\n" + owner_memory(300, PRICE)
    block = voice_persona.identity_block("LCX", "", "", text)
    assert owner_rule(299) in block and owner_rule(0) not in block
    small = "## Bài học (tự học)\n- Bài học cũ.\n\n" + owner_memory(3, PRICE)
    assert small.strip() in voice_persona.identity_block("LCX", "", "", small), "a memory that fits is unchanged"
    mixed = ar.fit(PRICE + "\n" + owner_memory(20, filler(300)), 6000)
    assert loaded_rules(mixed) == [owner_rule(i) for i in range(20)] and "85.000" in mixed and len(mixed) <= 6000
    assert ar.fit("m" * 9000, 6000) == "m" * 6000, "nowhere to cut: use the whole budget"
    paragraph = "Khách hàng luôn được chào bằng tên. " * 90
    call = ar.fit("# Vai\n" + paragraph + "\n" + owner_memory(60), 6000)
    assert call.count("chào bằng tên") > 60 and owner_rule(59) in call, "a long paragraph is cut, not dropped"
    alone = ar.fit("# Vai\n" + paragraph * 3, 6000)
    assert len(alone) > 5000 and alone.rstrip(" .\n").split()[-1] in paragraph.split()
    assert len(ar.fit("Ghi chú: " + "m" * 9000, 6000)) == 6000
    middle = ar.fit("# Vai\n" + filler(65)[:3200] + "\n" + paragraph * 2, 6000)
    assert len(middle) > 5500 and "chào bằng tên" in middle, "also when it starts past the middle"
    assert mixed.endswith("\n...") and mixed.split("\n")[-2] in filler(300), "cut between lines, never inside a number"


def test_small_owner_section_keeps_its_full_text(recall):
    text = owner_memory(20, filler(300))
    prep = recall.prepare("b::few", text)
    assert loaded_rules(prep.memory_text) == [owner_rule(i) for i in range(20)]
    assert not prep.plan.overflow


def test_long_opening_text_leaves_room_for_the_newest_rules(recall):
    opening = "\n".join(f"Dòng mở đầu {i} do chủ viết tay cho vai này." for i in range(400))
    prep = recall.prepare("b::opening", owner_memory(200, before=opening))
    assert owner_rule(199) in prep.memory_text, "an opening over the cap no longer pushes every rule out"
    assert "Dòng mở đầu 0 " in prep.memory_text
    assert len(prep.plan.core) <= ar.CORE_MAX


def test_owner_text_below_the_rules_is_kept_and_cut_from_its_end(recall):
    note = "\n".join(f"Ghi chú tay {i} của chủ về cách làm việc." for i in range(400))
    prep = recall.prepare("b::note", owner_memory(20, note))
    assert loaded_rules(prep.memory_text) == [owner_rule(i) for i in range(20)]
    assert "Ghi chú tay 0 " in prep.memory_text and "Ghi chú tay 399 " not in prep.memory_text
    prep = recall.prepare("b::note2", owner_memory(200, note))
    assert owner_rule(199) in prep.memory_text
    assert "Ghi chú tay 399 " in "".join(s.text for s in prep.plan.overflow)


def test_nested_bullets_stay_with_their_rule():
    lines = [agent_rules.OWNER_RULES_HEADER]
    for i in range(200):
        lines += [owner_rule(i), f"  - chi tiết của luật {i}"]
    plan = ar.plan_memory("\n".join(lines))
    first = plan.core.split("\n\n", 1)[1].split("\n")[0]
    assert first.startswith("- Luật số "), "layer 0 never opens in the middle of a rule"
    older = [p for p in ar.memory_passages(plan) if p.kind == ar.OLDER_RULE]
    assert older[0].body == owner_rule(0) + "\n  - chi tiết của luật 0" and older[0].line_end == 3


def test_a_long_nested_list_keeps_its_rule_and_is_found_by_any_line(recall):
    lines = [agent_rules.OWNER_RULES_HEADER, "- Khi trả lời khách:"]
    lines += [f"  - mã SP{i:03d} thì báo kho trước, sau đó mới hẹn ngày giao cho khách ở xa" for i in range(250)]
    prep = recall.prepare("b::nested", "\n".join(lines + [owner_rule(1)]))
    core = prep.plan.core
    assert owner_rule(1) in core and "SP060" in core, "the room is used"
    assert core.index("- Khi trả lời khách:") < core.index("SP000"), "never details without the rule they belong to"
    block = recall.recall(prep, "mã SP220 báo kho")[0]
    assert "SP220" in block and "- Khi trả lời khách:" in block
    alone = recall.prepare("b::nested2", "\n".join(lines))
    assert "SP060" in alone.plan.core and "- Khi trả lời khách:" in alone.plan.core
    deep = ["## Luật chủ dặn", "- Bảng giá:", "  - Khách sỉ:"] + [
        f"    - Mã SP{i:03d} giá {i}.000đ một thùng, giao trong ngày ở nội thành." for i in range(250)]
    prep = recall.prepare("b::deep", "\n".join(deep + [owner_rule(1)]))
    block = recall.recall(prep, "mã SP220 giá thùng")[0]
    assert "- Bảng giá:\n  - Khách sỉ:\n    - Mã SP" in block, "a price keeps the customers it is for"


def test_indented_rules_and_very_long_rules_still_load_the_newest(recall):
    lines = ["## Luật chủ dặn"] + ["  " + owner_rule(i) for i in range(200)]
    text = agent_rules.merge_bullets("\n".join(lines), agent_rules.OWNER_RULES_HEADER, ["KHÔNG freeship nữa."])
    prep = recall.prepare("b::indented", text)
    assert "KHÔNG freeship nữa." in prep.plan.core and owner_rule(199) in prep.plan.core
    assert owner_rule(0) not in prep.plan.core
    assert "KHÔNG freeship nữa." in ar.fit(text, 6000)
    pinned = "## Quy tắc chung\n" + "\n".join(f"- Quy tắc {i}: giữ lời hứa với khách hàng." for i in range(250))
    long_rule = "\n- LUẬT MỚI: " + "chi tiết " * 200
    prep = recall.prepare("b::long", owner_memory(100, before=pinned).strip() + long_rule)
    assert "LUẬT MỚI" in prep.plan.core and len(prep.plan.core) <= ar.CORE_MAX


def test_more_than_two_older_rules_are_recalled_and_do_not_hide_knowledge(recall):
    shipping = [f"Đơn giao tỉnh loại {i} tính phí ship theo bảng số {i}." for i in range(100)]
    rules = shipping + [owner_rule(i)[2:] for i in range(150)]
    text = agent_rules.merge_bullets("", agent_rules.OWNER_RULES_HEADER, rules) + "\n\n" + SHIP + "\n" + filler(10)
    prep = recall.prepare("b::ship", text)
    block, hits = recall.recall(prep, "phí ship giao đơn nội thành")
    older = [h for h in hits if h.kind == ar.OLDER_RULE]
    assert len(older) == ar.RECALL_LIMIT + ar.RECALL_LIMIT // 2, "one rule each, so more than two fit"
    assert "đơn trên 500.000đ miễn phí" in block, "a hundred matching rules do not hide the matching note"
    assert len(block) <= ar.RECALL_MAX + 100
    assert "larger line number is newer" in block
    assert f"older rule, line {older[0].line_start}, id {older[0].id})" in block
    assert text.split("\n")[older[0].line_start - 1] == older[0].body, "the line that says which rule is newer is right"


def test_long_older_rules_leave_half_of_the_block_to_other_notes(recall):
    rules = [f"Đơn giao tỉnh loại {i} tính phí ship nội thành theo bảng: " + "ghi rõ từng chặng, " * 18 for i in range(60)]
    text = agent_rules.merge_bullets("", agent_rules.OWNER_RULES_HEADER, rules) + "\n\n" + SHIP
    prep = recall.prepare("b::long", text)
    block, _ = recall.recall(prep, "phí ship giao đơn nội thành")
    assert "đơn trên 500.000đ miễn phí" in block
    alone, _ = recall.recall(recall.prepare("b::alone", text.split("\n\n## ")[0]), "phí ship giao đơn nội thành")
    assert len(alone) > ar.RECALL_MAX // 2, "with nothing else to show, the rules use the whole room"


def test_a_new_split_reindexes_an_unchanged_memory(recall, monkeypatch):
    text = owner_memory(300)
    recall.prepare("b::plan", text)
    first = recall.index.outline("b::plan")[0]["first"]
    recall._cache.clear()
    recall.prepare("b::plan", text)
    assert recall.index.outline("b::plan")[0]["first"] == first, "the same split is not indexed twice"
    monkeypatch.setattr(ar, "PLAN_VERSION", "another")
    recall.prepare("b::plan", text)
    assert recall.index.outline("b::plan")[0]["first"] > first


def test_marked_section_is_always_loaded(recall):
    text = big_memory("## Cách chào khách (luôn nạp)\n- Mở đầu bằng 'Dạ LCX xin chào'.\n\n")
    prep = recall.prepare("b::mark", text)
    assert "Dạ LCX xin chào" in prep.memory_text


def test_incremental_only_changed_sources(recall, tmp_path):
    doc = tmp_path / "bang-gia.md"
    doc.write_text("# Bảng giá\nCombo quà Tết giá 450.000đ.\n", encoding="utf-8")
    other = tmp_path / "quy-trinh.md"
    other.write_text("# Quy trình\nĐóng gói hai lớp xốp.\n", encoding="utf-8")
    docs = [("bang-gia.md", doc), ("quy-trinh.md", other)]
    text = big_memory()
    recall.prepare("b::inc", text, docs)
    assert recall.index.sync("b::inc", []) == {"changed": 0, "removed": 3}, "sanity: three sources were indexed"
    recall._cache.clear()
    r1 = recall.prepare("b::inc", text, docs)
    assert recall.prepare("b::inc", text, docs) is r1, "an unchanged assistant is served from the cache"
    again = recall.index.sync("b::inc", [
        ar.Source("memory", ar.memory_fingerprint(text), lambda: 1 / 0),
        ar.Source("bang-gia.md", f"{doc.stat().st_mtime_ns}:{doc.stat().st_size}", lambda: 1 / 0),
        ar.Source("quy-trinh.md", f"{other.stat().st_mtime_ns}:{other.stat().st_size}", lambda: 1 / 0),
    ])
    assert again == {"changed": 0, "removed": 0}, "nothing re-read when nothing changed"
    time.sleep(0.01)
    doc.write_text("# Bảng giá\nCombo quà Tết giá 520.000đ.\n", encoding="utf-8")
    recall.prepare("b::inc", text, docs)
    block, _ = recall.recall(r1, "combo quà tết giá")
    assert "520.000" in block and "450.000" not in block


def test_documents_are_searchable_for_a_small_memory(recall, tmp_path):
    doc = tmp_path / "huong-dan.md"
    doc.write_text("# Hướng dẫn\n## Pha nước chấm\nMột muỗng mắm, hai muỗng đường, chanh và tỏi ớt.\n",
                   encoding="utf-8")
    prep = recall.prepare("b::docs", "Bạn là trợ lý.", [("huong-dan.md", doc)])
    assert prep.memory_text == "Bạn là trợ lý.", "a small memory stays whole"
    block, hits = recall.recall(prep, "cách pha nước chấm")
    assert "hai muỗng đường" in block and hits[0].kind == "doc"


def test_scopes_do_not_leak(recall):
    recall.prepare("b::one", big_memory())
    other = recall.prepare("b::two", "x" * 13000)
    assert recall.recall(other, "giá đại lý")[0] == ""
    assert recall.index.get("b::two", recall.recall(recall.prepare("b::one", big_memory()), "giá đại lý")[1][0].id) == []


def test_enrichment_finds_synonyms(recall):
    prep = recall.prepare("b::syn", big_memory())
    assert recall.recall(prep, "lấy buôn")[0] == "", "before enrichment the word is nowhere in the memory"
    calls = []

    def model(system, prompt):
        calls.append(prompt)
        import re
        out = []
        for n, body in re.findall(r'<note n="(\d+)"[^>]*>\n(.*?)\n</note>', prompt, re.S):
            wholesale = "đại lý" in body
            out.append({"n": int(n), "questions": ["giá sỉ bao nhiêu"] if wholesale else [],
                        "aliases": ["giá sỉ", "giá buôn"] if wholesale else [], "summary": "bảng giá"})
        return "```json\n" + __import__("json").dumps(out, ensure_ascii=False) + "\n```"

    n = recall.enrich_pending(model, daily=100, max_calls=200)
    assert n > 0 and calls
    assert "85.000" in recall.recall(prep, "lấy buôn")[0], "an enriched note is found by another word"
    assert recall.enrich_pending(model, daily=100) == 0, "nothing left: each passage is enriched once"
    assert recall.index.stats("b::syn")["enriched"] > 0


def test_enrichment_respects_the_daily_cap(recall):
    recall.prepare("b::cap", big_memory())
    seen = []
    assert recall.enrich_pending(lambda s, p: seen.append(1) or "[]", daily=2, max_calls=10) == 0
    assert len(seen) == 2, "two calls, then the cap stops it"


def test_usage_signal_boosts_a_passage(recall):
    prep = recall.prepare("b::use", big_memory())
    hits = recall.index.search("b::use", "khách thích món kho rim", limit=8)
    last = hits[-1]
    recall.index.record("b::use", [last.chunk_hash] * 1, used=True)
    for _ in range(4):
        recall.index.record("b::use", [last.chunk_hash], used=True)
    again = recall.index.search("b::use", "khách thích món kho rim", limit=8)
    assert again[0].chunk_hash == last.chunk_hash, "a passage the model keeps opening ranks higher"
    del prep


def test_scales_to_a_large_memory(recall):
    big = big_memory() + "".join(
        f"## Khách hàng {i}\n- Chị Lan {i} ở quận {i % 12}, hay mua combo {i % 7}, số 09{i:08d}.\n\n"
        for i in range(40000))
    assert len(big) > 3_000_000
    t = time.time()
    prep = recall.prepare("b::big", big)
    build = time.time() - t
    assert len(prep.memory_text) < ar.CORE_MAX + ar.MAP_MAX + 200, "the prompt does not grow with the memory"
    t = time.time()
    for _ in range(10):
        block, hits = recall.recall(prep, "số điện thoại của chị Lan 31337")
    per = (time.time() - t) / 10
    assert "0900031337" in block
    assert per < 0.25, f"one recall took {per:.3f}s"
    t = time.time()
    recall.prepare("b::big", big)
    assert time.time() - t < build, "an unchanged memory is not re-indexed"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
