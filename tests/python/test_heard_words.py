"""A dictation that was heard right stays as heard: what the rewrite may change, and when it is not asked at all
(2026-12-31, server/heard_words.py).

    python tests/run.py heard_words

No network: the model is a fake. Pins:
  - two hearings with the same Vietnamese words, or known names: no model is asked, the sentence lands at once;
  - an English word in the sentence, or two hearings that differ: the model is asked;
  - from the model's answer only what can be a mishearing is taken; a dropped word, a synonym, an added word and a
    swapped name go back to the words as heard;
  - English words put right still come through, that is what the rewrite is for;
  - the browser's own words (no `quick`) and sentences in another language are rewritten as before.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-heard-words-"))

import heard_words  # noqa: E402
import plan_ban  # noqa: E402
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
check("a number may be written in its own way",
      heard_words.settled("Chi 12 triệu cho quảng cáo.", "chi mười hai triệu cho quảng cáo"))
check("... another number is another sentence",
      not heard_words.settled("Chi 12 triệu cho quảng cáo.", "chi mười ba triệu cho quảng cáo"))
check("a sentence with an English word in it is asked about, even when both wrote it",
      not heard_words.settled("Mở trang Models giúp anh.", "mở trang models giúp anh", ("Javis OS",)))
check("... one with a known name is not",
      heard_words.settled("Mở Javis OS giúp anh.", "mở javis os giúp anh", ("Javis OS",)))

# ---- 3. What may be changed ----
KEEP = (
    ("a dropped word comes back", "anh với cái hàm lượng này thì sao", "Anh với hàm lượng này thì sao?", "",
     "Anh với cái hàm lượng này thì sao?"),
    ("a synonym goes back", "em làm xong báo cáo rồi", "Em hoàn thành báo cáo rồi.", "", "Em làm xong báo cáo rồi."),
    ("an added word goes", "gửi báo cáo cho khách", "Gửi ngay báo cáo cho khách.", "", "Gửi báo cáo cho khách."),
    ("... at the start too", "em gửi cho khách rồi", "Dạ em gửi cho khách rồi.", "", "Em gửi cho khách rồi."),
    ("a name nobody said goes back", "hỏi chị Hằng xem sao", "Hỏi chị Linh xem sao.", "", "Hỏi chị Hằng xem sao."),
    ("a word lost at the start keeps its capital", "Vậy em gửi cho anh nhé", "Em gửi cho anh nhé.", "",
     "Vậy em gửi cho anh nhé."),
    ("... and at the start of the second sentence", "Được rồi. Vậy em gửi nhé.", "Được rồi. Em gửi nhé.", "",
     "Được rồi. Vậy em gửi nhé."),
    ("a sentence cut elsewhere leaves no capital behind", "Em gửi rồi. Báo cáo đầy đủ nhé", "Em gửi rồi, bản tin đầy đủ nhé.",
     "", "Em gửi rồi, báo cáo đầy đủ nhé."),
    ("both recognizers wrote it: a word that only looks a little like it goes back", "anh bảo khách bấm vào link",
     "Anh bán khách bấm vào link.", "anh bảo khách bấm vào link này", "Anh bảo khách bấm vào link."),
)
for name, heard, new, other, want in KEEP:
    got = heard_words.keep_heard(heard, new, other)
    check(name, got[0] == want and got[1] >= 1, got)
TAKE = (
    ("mở lót code lên giúp anh", "Mở Claude Code lên giúp anh.", ""),
    ("vào trang mo đồ chọn chắc gpt", "Vào trang Models chọn ChatGPT.", ""),
    ("check in vento cho anh", "Check inventory cho anh.", ""),
    ("đét lai của quơ phờ lâu này là thứ sáu", "Deadline của workflow này là thứ sáu.", ""),
    ("xem cam bên trên đát bo", "Xem campaign trên dashboard.", ""),
    ("kiểm tra travis đã nghe được chưa", "Kiểm tra Javis đã nghe được chưa.", ""),
    ("anh dậy em cách làm", "Anh dạy em cách làm.", ""),
    ("chi 1500000 cho quảng cáo", "Chi 1.500.000 cho quảng cáo.", ""),
    ("ừm em gửi gửi cho khách nhé", "Em gửi cho khách nhé.", ""),
    ("anh muốn anh muốn em gửi", "Anh muốn em gửi.", ""),
    ("em gửi báo cáo cho khách", "Em gửi báo cáo cho khách trước 5 giờ.", "em gửi báo cáo cho khách trước 5 giờ"),
)
for heard, new, other in TAKE:
    got = heard_words.keep_heard(heard, new, other)
    check(f"taken as it is: {new}", got == (new, 0), got)

# ---- 4. Inside the rewrite ----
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
    rewrite(SAID, SAID)
    check("one hearing only: the model is asked", len(asked) == 1)
    rewrite(LIVE, SAID, other=LIVE, quick=False)
    check("the browser's own words are always rewritten", len(asked) == 1)

    res = rewrite("anh với cái hàm lượng này mở lót code lên", "Anh với hàm lượng này mở Claude Code lên.")
    check("the good change is taken, the dropped word is not",
          res == {"text": "Anh với cái hàm lượng này mở Claude Code lên.", "source": "groq", "ai": True}, res)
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
