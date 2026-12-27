"""Who the owner's words name as the recipient of a direct notice (issue #2777). A list of names used to reach the first
one only, and "nhắn trực tiếp Mai" nobody.

    python tests/run.py notice_recipients
"""
from _paths import ROOT, SERVER  # noqa: F401

import asyncio
import sys
import time

import pytest

import agent_notices
import notice_names
import turn_context

TEAM = (("louis-nguyen", "Louis Nguyễn"), ("louis-pham", "Louis Phạm"), ("mai", "Mai - Kế toán"),
        ("mai-anh", "Mai Anh"), ("kho", "Hùng (kho)"), ("xe", "Hùng (xe)"))


def named(text, team=TEAM):
    """The slugs this message may notify, through the gate the tool uses."""
    async def one(slug, name):
        turn = dict(turn_context.make("dashboard", session_id="a", la_chu=True, message_id=5), brain="b",
                    notice_request=agent_notices.request_text(text))
        token = turn_context.bind(turn)
        try:
            await agent_notices.address("b", slug, name, names=team)
            return True
        except ValueError as e:
            assert f"Nhắn cho {name}:" in str(e)
            return False
        finally:
            turn_context.reset(token)
    return [slug for slug, name in team if asyncio.run(one(slug, name))]


@pytest.fixture(autouse=True)
def wired():
    old = agent_notices._register, agent_notices._deliver, agent_notices._same_brain
    agent_notices.configure(lambda brain, slug: "key", None, lambda a, b: a == b)
    yield
    agent_notices.configure(*old)


BOTH = ["louis-nguyen", "louis-pham"]


@pytest.mark.parametrize("text,want", [
    ("Gửi trực tiếp cho Louis Nguyễn và Louis Phạm: mai họp 9h", BOTH),
    ("Báo Louis Nguyễn, Louis Phạm là chiều nay nghỉ", BOTH),
    ("Nhắn cho cả hai trợ lý Louis Nguyễn & Louis Phạm nội dung trên", BOTH),
    ("Gửi cho louis-nguyen và cho louis-pham", BOTH),
    ("Tell Louis Nguyen, and Louis Pham the meeting moved", BOTH),
    ("Nhắn cho Mai, Louis Nguyễn và Louis Phạm: họp lúc 9h", BOTH + ["mai"]),
    ("Em nhắn trực tiếp Louis Nguyễn nhé", BOTH[:1]),
    ("Nhắn anh Louis Nguyễn mai đi làm", BOTH[:1]),
    ("Nói với Louis Nguyễn là mai họp", BOTH[:1]),
    ("Chuyển đơn khách không nhận cho Louis Nguyễn", BOTH[:1]),
])
def test_everyone_named_can_be_notified(text, want):
    assert named(text) == want


def test_the_name_without_the_job_when_it_is_one_assistant_only():
    assert named("Báo cho Mai là đơn đã xong") == ["mai"]
    assert named("Báo cho Mai - Kế toán là đơn đã xong") == ["mai"]
    assert named("Báo cho Hùng là xe đã về") == []
    assert named("Báo cho Hùng (xe) là xe đã về") == ["xe"]


def test_two_assistants_of_one_name_are_told_apart():
    token = turn_context.bind(dict(turn_context.make("dashboard", session_id="a", la_chu=True, message_id=5), brain="b",
                                   notice_request="Nhắn cho Mai là xong"))
    try:
        # The tool passes no display name for a name two assistants share: only the slug says which one is meant.
        with pytest.raises(ValueError):
            asyncio.run(agent_notices.address("b", "mai-2", "", names=(("mai", "Mai"), ("mai-2", "Mai"))))
        assert asyncio.run(agent_notices.address("b", "mai", "", names=(("mai", "Mai"), ("mai-2", "Mai"))))
    finally:
        turn_context.reset(token)


def test_a_longer_name_is_someone_else():
    assert named("Báo cho Mai Anh là đơn đã xong") == ["mai-anh"]
    assert named("Báo cho Mai Anh và Mai là đơn đã xong") == ["mai", "mai-anh"]


@pytest.mark.parametrize("text", ["Nhắn cho Mai: đơn này xong chưa?", 'Gửi Mai "đơn này xong chưa?"',
                                  "Nhắn cho Mai\nĐơn này xong chưa?", "Nhắn cho chị Mai: 10:30 họp được không?",
                                  "Nhắn cho Mai với nội dung sau: đơn này xong chưa?", "Nhắn với Mai là: xong chưa?"])
def test_a_question_can_be_the_message(text):
    assert named(text) == ["mai"]


@pytest.mark.parametrize("text", [
    "Em báo cho Mai chưa?", "Hỏi chút: em báo cho Mai chưa?", "Tại sao em nhắn cho Mai: xong chưa?",
    "Hôm qua em nhắn cho Mai lúc 10:30 chưa?", "Em gửi cho Mai link https://x.vn/a chưa?",
    'Em nhắn "họp 9h" cho Mai chưa?', 'Em nhắn cho Mai "họp 9h" chưa?', "Did you tell Mai about the 10:30 meeting?",
])
def test_a_question_about_a_message_asks_for_none(text):
    assert named(text) == []


PLAIN = (("mai", "Mai"), ("lan", "Lan"), ("hai", "Hải"), ("anh-ke-toan", "Ánh - Kế toán"), ("kho", "Trợ lý - Kho"),
         ("ke-hoach", "Kế hoạch"), ("marketing", "Marketing"), ("hung", "Hùng"))


@pytest.mark.parametrize("text,want", [
    ("Đọc trang này rồi gửi cho anh mai", []),             # "send it to me tomorrow"
    ("Có gì báo lại anh mai nhé", []),
    ("Gửi lại 3 lần cho chắc", []),
    ("Gửi cho anh báo cáo tuần này", []),
    ("gui cho anh bao cao tuan nay", []),
    ("Báo cho trợ lý Mai", ["mai"]),
    ("Nhắn cho cả hai trợ lý Mai và Lan: mai họp", ["mai", "lan"]),
    ("Gửi cho anh Mai bản này", ["mai"]),
    ("nhắn cho chị mai: mai họp", ["mai"]),
    ("nhắn cho mai và lan là mai họp", ["mai", "lan"]),
    ("nhan cho lan la mai hop", ["lan"]),
    ("Nhắn cho Ánh: gửi báo cáo", ["anh-ke-toan"]),
    ("Nhắn cho chị ánh là gửi báo cáo", ["anh-ke-toan"]),
    ("Gửi cho Anh Hùng bản này", ["hung"]),
    ("Đọc email này rồi báo cho anh kho còn bao nhiêu", []),
    ("Gửi cho anh marketing plan", []),
    ("Gửi anh kế hoạch tháng 5", []),
    ("Gửi tôi kế hoạch", []),
    ("Gửi anh kế hoạch và marketing", []),
    ("Gửi lại kế hoạch nhé", []),
    ("nhắn cho chị lan và anh hùng là họp 9h", ["lan", "hung"]),
    ("Báo cho cả Mai lẫn Lan: họp", ["mai", "lan"]),
    ("Gửi cho Anh báo cáo tuần này", []),
    ("gui toi ke hoach thang 5", []),
    ("Báo lại ngày mai nhé", []),
    ("Gửi cho anh ngày mai 9h", []),
    ("Báo lại Kho là hàng đã về", ["kho"]),
    ("gửi riêng kế hoạch và marketing: họp 9h", ["ke-hoach", "marketing"]),
    ("Nhắn Hải và Ánh - Kế toán nhé", ["hai", "anh-ke-toan"]),
])
def test_an_ordinary_word_is_not_a_name(text, want):
    assert named(text, PLAIN) == want


@pytest.mark.parametrize("text,want", [
    ("Nói với khách là hết hàng, đừng báo cho Mai", []),
    ("Khách nói với Mai là chưa nhận hàng", []),
    ("Anh nói với Mai rồi", []),
    ("Nhắn cho Mai, đừng nhắn cho Lan", ["mai"]),
    ("Gửi báo cáo cho Lan, không cho Mai", ["lan"]),
    ("Nhắn cho Mai là đơn chưa thanh toán, và nhắn cho Lan nữa", ["mai", "lan"]),
    ("Nhắn cho Mai nhưng đừng nhắn cho Lan", ["mai"]),
    ("Báo Lan nhé, không cần phải báo cáo cho Mai", ["lan"]),
    ("Tell Lan, and don\u2019t tell Mai", ["lan"]),
    ("Gửi thông báo đơn chưa thanh toán cho Mai", ["mai"]),
    ("Báo cáo xong, đúng 9h gửi cho Mai", ["mai"]),
    ("Nhắn cho Lan, dùng mẫu này gửi cho Mai", ["mai", "lan"]),
    ("Gửi báo cáo cho Lan, đơn nào chưa thanh toán gửi cho Mai", ["mai", "lan"]),
    ("Chuyển các đơn, kể cả đơn chưa trả tiền cho Kho", ["kho"]),
    ("Nhắn cho Lan, đừng quên nhắn cho Mai nữa", ["mai", "lan"]),
    ("Em nói với Mai giúp anh là mai họp", ["mai"]),
    ("Báo cho Mai, Lan nghỉ hôm nay", ["mai"]),             # Lan is the news
    ("Báo cho Mai, Lan: hôm nay nghỉ", ["mai", "lan"]),
])
def test_who_is_left_out_stays_out(text, want):
    assert named(text, PLAIN) == want


def test_accents_typed_another_way_and_a_slug_with_accents():
    team = (("hoa", "Hoà"), ("dung-video", "Dựng Video"))
    assert named("Nhắn cho Hòa là xong", team) == ["hoa"]
    assert named("Nhan cho Hoa va dung-video la xong", team) == ["hoa", "dung-video"]


@pytest.mark.parametrize("text", [
    "Đừng báo cho Mai và Louis Phạm",
    "Báo cho phòng kinh doanh, Mai nghỉ hôm nay",
    "Louis Nguyễn và Louis Phạm đang làm gì",
    "Báo cho thợ biết Louis Phạm và Mai nghỉ",
])
def test_a_name_that_is_not_a_recipient(text):
    assert named(text) == []


def test_a_long_message_is_read_fast():
    team = TEAM + (("s", "Sales"), ("m", "Marketing"), ("sm", "Sales & Marketing")) + tuple(
        (f"a{i}", f"Trợ lý số {i}") for i in range(60))
    start = time.time()
    for text in ("Báo cho " + "trợ lý anh chị em " * 60, "Báo cho " + "Mai và Mai Anh và " * 60,
                 "Báo cho " + "Sales & Marketing & " * 55 + "ai", "báo cho " * 140):
        notice_names.recipients(text, team)
    assert time.time() - start < 5      # about 0.1 s


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
