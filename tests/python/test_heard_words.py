"""A dictation that was heard right stays as heard: what the rewrite may change, and when it is not asked at all
(2026-12-31, server/heard_words.py).

    python tests/run.py heard_words

No network: the model is a fake. Pins:
  - two hearings with the same Vietnamese words: no model is asked, the sentence lands at once;
  - an English word in the sentence, or two hearings that differ: the model is asked;
  - the model reads the other hearing only when that one has something the ear lost;
  - from the model's answer only what can be a mishearing is taken; a dropped word, a synonym, an added word and a
    swapped name go back to the words as heard;
  - English words put right still come through, that is what the rewrite is for;
  - the browser's own words (no `quick`) and sentences in another language are rewritten as before.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
import time
import unicodedata

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-heard-words-"))

import heard_words  # noqa: E402
import transcript_fix as fix  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({extra})" if extra != "" and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. Vietnamese syllables ----
for w in "tuần trước quyết chuyện khuya nghiêng giặt quý uyên ngoằn xoong gì yêu ước huýt".split():
    check(f"a Vietnamese syllable: {w}", heard_words.is_syllable(w))
for w in "team link website check budget workflow Claude Models click sale file video".split():
    check(f"not a Vietnamese syllable: {w}", not heard_words.is_syllable(w))

# ---- 2. Settled: nothing to ask ----
SAID = "Tuần trước anh gửi báo cáo cho khách rồi, em xem lại giúp anh nhé."
LIVE = "tuần trước anh gửi báo cáo cho khách rồi em xem lại giúp anh nhé"
check("the same Vietnamese words twice: settled", heard_words.settled(SAID, LIVE))
check("one word apart: not settled", not heard_words.settled(SAID, LIVE.replace("khách", "khác")))
check("a word more: not settled", not heard_words.settled(SAID, LIVE + " nhé"))
check("no second hearing: not settled", not heard_words.settled(SAID, ""))
check("no mark at the end: the model still puts one", not heard_words.settled(SAID.rstrip("."), LIVE))
check("text in decomposed Unicode is the same text", heard_words.settled(unicodedata.normalize("NFD", SAID), LIVE))
check("a number may be written in its own way",
      heard_words.settled("Chi 12 triệu cho quảng cáo.", "chi mười hai triệu cho quảng cáo"))
for a, b in (("Chi 12 triệu cho quảng cáo.", "chi mười ba triệu cho quảng cáo"),
             ("Vài nghìn đơn thôi.", "vài triệu đơn thôi"), ("Chờ anh năm phút nhé.", "chờ anh năm giờ nhé")):
    check(f"another number or unit is another sentence: {a}", not heard_words.settled(a, b))
check("a sentence with an English word or a name in it is asked about, even when both wrote it",
      not heard_words.settled("Mở trang Models giúp anh.", "mở trang models giúp anh")
      and not heard_words.settled("Mở Javis OS giúp anh.", "mở javis os giúp anh"))

# ---- 3. When the model gets to read the other hearing ----
for sentence, other in (("Gửi báo cáo cho khách.", "gửi báo cáo cho khách trước giờ họp"),
                        ("Xem tên miền đã át tiếp chưa.", "xem tên miền đã Active chưa"),
                        ("Nhờ anh.", "nhờ anh xem lại giúp em cái đơn hàng hôm qua")):
    check(f"the ear lost something: {other}", heard_words.other_helps(sentence, other))
for sentence, other in ((SAID, LIVE), (SAID, LIVE.replace("khách", "khác")), ("Xem workflow này.", "xem quơ phờ lâu này"),
                        ("Tăng budget lên.", "thằng Bu ghét lên"), ("Chi 12 triệu.", "chi mười hai triệu"),
                        ("Chi mười hai triệu.", "chi 12 triệu"), (SAID, "")):
    check(f"nothing the ear lost: {other}", not heard_words.other_helps(sentence, other))

# ---- 4. What may be changed: (heard, rewritten, the other hearing, what comes out) ----
KEEP = (
    ("a dropped word comes back", "anh với cái hàm lượng này thì sao", "Anh với hàm lượng này thì sao?", "",
     "Anh với cái hàm lượng này thì sao?"),
    ("... behind the sign of a number", "giảm giá 20% thôi nhé anh", "Giảm giá 20% nhé anh.", "",
     "Giảm giá 20% thôi nhé anh."),
    ("... between two words the rewrite joined", "đăng facebook và google nhé", "Đăng Facebook/Google nhé.", "",
     "Đăng Facebook và Google nhé."),
    ("... at the start, with its capital", "Vậy em gửi cho anh nhé", "Em gửi cho anh nhé.", "", "Vậy em gửi cho anh nhé."),
    ("... at the start, in front of a name", "vậy chatgpt làm đi", "ChatGPT làm đi.", "", "Vậy ChatGPT làm đi."),
    ("... at the start of the second sentence", "Được rồi. Vậy em gửi nhé.", "Được rồi. Em gửi nhé.", "",
     "Được rồi. Vậy em gửi nhé."),
    ("... when the rewrite starts with a sign", "vậy em gửi báo cáo cho khách", "- Em gửi báo cáo cho khách.", "",
     "- Vậy em gửi báo cáo cho khách."),
    ("a synonym goes back", "em làm xong báo cáo rồi", "Em hoàn thành báo cáo rồi.", "", "Em làm xong báo cáo rồi."),
    ("... also one that shares some letters", "còn mấy đơn chưa gửi", "Còn một vài đơn chưa gửi.", "",
     "Còn mấy đơn chưa gửi."),
    ("... also around a number", "em gửi ba khách hàng mới", "Em gửi 3 người mới.", "", "Em gửi ba khách hàng mới."),
    ("another scale goes back", "tốn mấy trăm nghìn thôi", "Tốn mấy trăm triệu thôi.", "", "Tốn mấy trăm nghìn thôi."),
    ("an added word goes", "gửi báo cáo cho khách", "Gửi ngay báo cáo cho khách.", "", "Gửi báo cáo cho khách."),
    ("... with its comma at the start", "em gửi cho khách rồi", "Dạ, em gửi cho khách rồi.", "", "Em gửi cho khách rồi."),
    ("... with its comma at the end", "em làm xong rồi anh xem nhé", "Em làm xong rồi, anh xem nhé, cảm ơn anh.", "",
     "Em làm xong rồi, anh xem nhé."),
    ("a name nobody said goes back", "hỏi chị Hằng xem sao", "Hỏi chị Linh xem sao.", "", "Hỏi chị Hằng xem sao."),
    ("a full stop that is gone leaves no capital behind", "Em gửi rồi. Báo cáo đầy đủ nhé", "Em gửi rồi, bản tin đầy đủ nhé.",
     "", "Em gửi rồi, báo cáo đầy đủ nhé."),
    ("... and a name keeps its own", "Rồi. Hằng gửi chưa", "Rồi, Linh gửi chưa?", "", "Rồi, Hằng gửi chưa?"),
    ("both recognizers wrote it: a word that only sounds a little like it goes back", "anh bảo khách bấm vào link",
     "Anh bán khách bấm vào link.", "anh bảo khách bấm vào link", "Anh bảo khách bấm vào link."),
    ("the other hearing has the word, but in another place", "em gửi cho khách rồi anh", "Anh gửi cho khách rồi anh.",
     "em gửi cho khách rồi anh nhé", "Em gửi cho khách rồi anh."),
)
for name, heard, new, other, want in KEEP:
    got = heard_words.keep_heard(heard, new, other)
    check(name, got[0] == want and got[1] >= 1, got)
    check(name + " (decomposed Unicode)",
          heard_words.keep_heard(*(unicodedata.normalize("NFD", t) for t in (heard, new, other)))[0] == want)
TAKE = (
    ("mở lót code lên giúp anh", "Mở Claude Code lên giúp anh.", ""),
    ("vào trang mo đồ chọn chắc gpt", "Vào trang Models chọn ChatGPT.", ""),
    ("check in vento cho anh", "Check inventory cho anh.", ""),
    ("đét lai của quơ phờ lâu này là thứ sáu", "Deadline của workflow này là thứ sáu.", ""),
    ("đét lai của quơ phờ lâu này là thứ sáu", "Deadline của workflow này là thứ sáu.",
     "đét lai của quơ phờ lâu này là thứ sáu"),
    ("xem cam bên trên đát bo", "Xem campaign trên dashboard.", ""),
    ("kiểm tra travis đã nghe được chưa", "Kiểm tra Javis đã nghe được chưa.", ""),
    ("anh dậy em cách làm", "Anh dạy em cách làm.", ""),
    ("anh dậy em cách làm", "Anh dạy em cách làm.", "anh dậy em cách làm"),
    ("chi 1500000 cho quảng cáo", "Chi 1.500.000 cho quảng cáo.", ""),
    ("họp lúc mười một giờ ba mươi lăm nhé", "Họp lúc 11:35 nhé.", ""),
    ("họp lúc 5 giờ 30 nhé", "Họp lúc 5:30 nhé.", ""),
    ("họp lúc 5:30 nhé", "Họp lúc 5 giờ 30 nhé.", ""),
    ("giảm mười phần trăm cho khách", "Giảm 10% cho khách.", ""),
    ("mở javisos chấm com cho anh", "Mở javisos.com cho anh.", ""),
    ("ừm em gửi gửi cho khách nhé", "Em gửi cho khách nhé.", ""),
    ("anh muốn anh muốn em gửi", "Anh muốn em gửi.", ""),
    ("em gửi báo cáo cho khách", "Em gửi báo cáo cho khách trước 5 giờ.", "em gửi báo cáo cho khách trước 5 giờ"),
)
for heard, new, other in TAKE:
    got = heard_words.keep_heard(heard, new, other)
    check(f"taken as it is: {new}", got == (new, 0), got)
check("a rewrite with no words in it gives the words as heard", heard_words.keep_heard("em gửi rồi", "...") == ("em gửi rồi", 1))
# "bảo" and "bán" are alike enough for one hearing, not when both recognizers wrote the word that is changed. A word
# that only loses its last sound is the same one to a microphone.
check("how close is close enough", heard_words.ALIKE <= heard_words.alike("bảo", "bán") < heard_words.ALIKE_CLOSE
      and heard_words.alike("làm", "gửi") < heard_words.ALIKE and heard_words.alike("học", "họp") == 1.0)
long_a, long_b = " ".join(["xin", "chào"] * 900), " ".join(["quảng", "cáo"] * 900)
t0 = time.monotonic()
check("a rewrite that shares no word is not compared letter by letter",
      heard_words.keep_heard(long_a, long_b)[0].lower() == long_a and time.monotonic() - t0 < 1.0, time.monotonic() - t0)

# ---- 5. Inside the rewrite ----
asked, says = [], {"text": ""}


async def fake_quick(pick, prompt, sentence):
    asked.append(prompt)
    return says["text"]


async def fake_cli(prompt):
    asked.append(prompt)
    return says["text"]


CFG = {"model": {"main": {"provider": "anthropic-cli"}, "groq_api_key": "gsk"}}


def rewrite(text, answer, other="", quick=True):
    asked.clear()
    fix._rewrite_cache.clear()
    says["text"] = answer
    return asyncio.run(fix.rewrite_transcript(CFG, text, ["Em gửi báo cáo rồi ạ"], quick=quick, other=other))


saved = (fix._ASK, fix._ask_quick_api, fix.rewrite_tries, heard_words.keep_heard)
fix._ASK, fix._ask_quick_api = fake_cli, fake_quick
fix.rewrite_tries = lambda cfg, quick=False, brain="": ["groq"]
try:
    res = rewrite(SAID, "Tuần trước, anh đã gửi báo cáo cho khách hàng rồi.", other=LIVE)
    check("both hearings agree: no model is asked, the words stay",
          asked == [] and res == {"text": SAID, "source": "rules", "ai": False}, res)
    rewrite(SAID, SAID, other=LIVE.replace("khách", "khác"))
    check("they differ: the model is asked", len(asked) == 1)
    check("... and not shown a second text to mix in", "<transcript_2>\n" not in asked[0])
    rewrite("Xem tên miền đã át tiếp chưa.", "Xem tên miền đã active chưa?", other="xem tên miền đã Active chưa")
    check("... but shown the foreign word the ear lost", "<transcript_2>\n" in asked[0])
    rewrite(SAID, SAID)
    check("one hearing only: the model is asked", len(asked) == 1)
    rewrite(LIVE, SAID, other=LIVE, quick=False)
    check("the browser's own words are always rewritten", len(asked) == 1)

    res = rewrite("anh với cái hàm lượng này mở lót code lên", "Anh với hàm lượng này mở Claude Code lên.")
    check("the good change is taken, the dropped word is not",
          res == {"text": "Anh với cái hàm lượng này mở Claude Code lên.", "source": "groq", "ai": True}, res)
    res = rewrite("Anh bảo khách bấm vào link.", "Anh bán khách bấm vào link.", other="anh bảo khách bấm vào link")
    check("the rule also knows when both hearings say the same", res["text"] == "Anh bảo khách bấm vào link.", res)
    rewrite("em làm xong báo cáo rồi", "Em hoàn thành báo cáo rồi.", quick=False)
    res = asyncio.run(fix.rewrite_transcript(CFG, "em làm xong báo cáo rồi", ["Em gửi báo cáo rồi ạ"], quick=True))
    check("the cache tells the two ways apart", res["text"] == "Em làm xong báo cáo rồi." and len(asked) == 2, res)
    res = rewrite("anh gửi báo cáo cho khách rồi nhé", "I have already sent the report to the client.")
    check("a translated answer is refused, not put back word by word", res["source"] == "rules", res)
    res = rewrite("em làm xong báo cáo rồi", "Em hoàn thành báo cáo rồi.", quick=False)
    check("the browser's own words: the rewrite is taken whole, as before", res["text"] == "Em hoàn thành báo cáo rồi.", res)
    res = rewrite("please send the report to the client today", "Please send the client the report today.")
    check("a sentence in another language is not compared by Vietnamese sound",
          res["text"] == "Please send the client the report today.", res)
    heard_words.keep_heard = lambda *a: 1 / 0
    res = rewrite("em làm xong báo cáo rồi", "Em làm xong báo cáo rồi.")
    check("a check that breaks costs the rewrite, never the sentence",
          res["source"] == "rules" and res["text"] == "em làm xong báo cáo rồi", res)
finally:
    fix._ASK, fix._ask_quick_api, fix.rewrite_tries, heard_words.keep_heard = saved

if _fails:
    print(f"\nFAILED ({len(_fails)})")
    raise SystemExit(1)
print("\nALL PASS")
