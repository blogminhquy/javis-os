"""The dashboard mic does not settle for an ear that dropped part of the sentence (#2195).

    python tests/run.py ear_missed_speech      (no network: every ear is faked)

The browser sends its own draft with the recording (POST /stt). Before the fix, one answer of the first ear decided:
an ear that heard 2 words where the draft had 9 failed the draft check, no other ear was asked and the owner got the
browser's draft, often itself incomplete, so they said it again. Pins:
  - an ear that heard under half the draft's words is asked once more, and the longer answer is used;
  - an ear whose text fails the draft check hands the sentence to the next ear, not straight to the draft;
  - an ear that heard nothing while the draft has words is asked again and then hands over;
  - one extra try per sentence at most, and never for a short draft or no draft (silence stays silence);
  - the offline Whisper, when installed, is the last ear of the chain, as for voice messages.

2026-12-27, sentences that mix Vietnamese and English, and phones (no draft to compare with):
  - a long sentence with its middle missing counts as missed too, not only one under half its length;
  - with no draft, far too few words for the length of the recording is heard once more, on a cleaned-up copy;
  - an ear that wrote English for a Vietnamese sentence is asked again in Vietnamese;
  - two ears that agree outvote the browser; an ear set aside hands its text over as `other`.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-ear-missed-"))

import local_stt  # noqa: E402
import stt  # noqa: E402
import voice_ear  # noqa: E402

_fails = []


def check(name, cond, got=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(got) + "]") if got and not cond else ""))
    if not cond:
        _fails.append(name)


DRAFT = "anh muốn xem doanh thu tuần này của cửa hàng"            # 10 words
FULL = "Anh muốn xem doanh thu tuần này của cửa hàng."
CUT = "Anh muốn."
OTHER = "Cảm ơn các bạn đã theo dõi kênh của mình nhé hẹn gặp lại"
CALLS = []
ANSWERS = {}       # ear -> list of answers, one per call (the last one repeats)


def ok(text):
    return {"ok": True, "text": text, "model": "m"}


SILENT = {"ok": False, "ly_do": "khong_nghe_ro", "noi_voi_javis": "x"}
DOWN = {"ok": False, "ly_do": "loi", "noi_voi_javis": "x"}
LANGS = []


def fake(name):
    async def run(*a, **k):
        CALLS.append(name)
        LANGS.append(k.get("lang") or ("vi" if "vi" in a else ""))
        lst = ANSWERS.get(name) or [ok(FULL)]
        return lst.pop(0) if len(lst) > 1 else lst[0]
    return run


async def fake_creds():
    return {"access_token": "tok", "account_id": "acct_1"}


_saved = (stt.chatgpt_nghe, stt.groq_nghe, voice_ear.chatgpt_creds, local_stt.installed, local_stt.transcribe)
stt.chatgpt_nghe, stt.groq_nghe = fake("chatgpt"), fake("groq")
voice_ear.chatgpt_creds = fake_creds
local_stt.installed = lambda: False
local_stt.transcribe = fake("local")
CFG = {"model": {"openai_oauth": {"access_token": "tok"}, "groq_api_key": "g"}, "voice": {}}


def hear(draft=DRAFT, fallbacks=(), seconds=0.0, **answers):
    CALLS.clear()
    LANGS.clear()
    ANSWERS.clear()
    ANSWERS.update({k: list(v) for k, v in answers.items()})
    return asyncio.run(voice_ear.transcribe_upload(CFG, b"x" * 3000, "voice.webm", "auto", draft,
                                                   provider="chatgpt", fallbacks=fallbacks, seconds=seconds))


try:
    # 1. The reporter's case: the ChatGPT plan is the only ear and its first answer drops most of the sentence.
    res = hear(chatgpt=[ok(CUT), ok(FULL)])
    check("only ear, 2 of 10 words: asked once more and the full sentence is used",
          res["ok"] and res["text"] == FULL and CALLS == ["chatgpt", "chatgpt"], (CALLS, res))
    res = hear(chatgpt=[ok(CUT), ok(CUT), ok(FULL)])
    check("still cut after the second try: the draft stays (lech_ban_nhap), no third call",
          not res["ok"] and res["ly_do"] == "lech_ban_nhap" and CALLS == ["chatgpt", "chatgpt"], (CALLS, res))

    # 2. A short answer that still passes the draft check is not taken as it is.
    half = "Anh muốn xem doanh."    # 4 of 10 words, still close enough to pass the draft check
    res = hear(chatgpt=[ok(half), ok(FULL)])
    check("cut short but similar: asked again, the longer answer wins",
          res["ok"] and res["text"] == FULL and CALLS == ["chatgpt", "chatgpt"], (CALLS, res))
    res = hear(chatgpt=[ok(half), ok(CUT)])
    check("the second try is shorter: the first answer stays", res["ok"] and res["text"] == half, (CALLS, res))

    # 3. An ear that disagrees with the draft hands the sentence to the next ear.
    res = hear(fallbacks=["groq"], chatgpt=[ok(OTHER)], groq=[ok(FULL)])
    check("draft check failed: the next ear hears it",
          res["ok"] and res["text"] == FULL and CALLS == ["chatgpt", "groq"], (CALLS, res))
    res = hear(fallbacks=["groq"], chatgpt=[ok(OTHER)], groq=[ok(OTHER)])
    check("every ear disagrees: the draft stays", not res["ok"] and res["ly_do"] == "lech_ban_nhap", (CALLS, res))
    res = hear(fallbacks=["groq"], chatgpt=[ok(CUT)], groq=[ok(CUT)])
    check("one extra try per sentence: the second ear is not asked twice",
          CALLS == ["chatgpt", "chatgpt", "groq"] and not res["ok"], (CALLS, res))

    # 4. Nothing heard while the browser heard a whole sentence.
    res = hear(fallbacks=["groq"], chatgpt=[SILENT], groq=[ok(FULL)])
    check("ear silent, draft has words: asked again, then the next ear",
          res["ok"] and res["text"] == FULL and CALLS == ["chatgpt", "chatgpt", "groq"], (CALLS, res))
    res = hear(draft="", fallbacks=["groq"], chatgpt=[SILENT])
    check("silence with no draft stays silence: one call", CALLS == ["chatgpt"] and not res["ok"], (CALLS, res))
    res = hear(draft="ừ đúng rồi", fallbacks=["groq"], chatgpt=[SILENT])
    check("a short draft does not count as missed speech", CALLS == ["chatgpt"] and not res["ok"], (CALLS, res))

    # 5. Nothing changes for an ear that heard the sentence.
    res = hear(chatgpt=[ok(FULL)])
    check("a full answer: one call, used as it is", res["ok"] and res["text"] == FULL and CALLS == ["chatgpt"], CALLS)
    res = hear(draft="", chatgpt=[ok(CUT)])
    check("no draft: nothing to compare, one call", res["ok"] and CALLS == ["chatgpt"], CALLS)

    # 6. The offline Whisper is the last ear when installed, and only when the browser has no draft to fall back on
    # (its recognizer died): it can hold its global lock for minutes, long after the browser stops waiting.
    local_stt.installed = lambda: True
    res = hear(draft="", chatgpt=[DOWN], local=[ok(FULL)])
    check("no draft, ChatGPT down, offline Whisper installed: it hears the sentence",
          res["ok"] and res["text"] == FULL and CALLS == ["chatgpt", "local"], (CALLS, res))
    res = hear(draft="", fallbacks=["groq"], chatgpt=[DOWN], groq=[DOWN], local=[ok(FULL)])
    check("offline Whisper comes after every network ear", CALLS == ["chatgpt", "groq", "local"] and res["ok"], CALLS)
    res = hear(fallbacks=["groq"], chatgpt=[ok(OTHER)], groq=[ok(OTHER)], local=[ok(FULL)])
    check("with a draft the offline Whisper is not asked: the draft is kept",
          CALLS == ["chatgpt", "groq"] and not res["ok"], (CALLS, res))
    local_stt.installed = lambda: False
    res = hear(chatgpt=[DOWN])
    check("not installed: never asked", CALLS == ["chatgpt"] and not res["ok"], CALLS)

    # 7. The middle of a long sentence is gone: more than half the words are there, the point of the sentence is not.
    long_draft = ("anh muốn em xem lại phần doanh thu tuần này của cửa hàng rồi so với tuần trước "
                  "xong gửi báo cáo cho anh trước giờ họp chiều nay nhé")
    holed = "Anh muốn em xem lại phần doanh thu tuần này của cửa hàng trước giờ họp chiều nay nhé."
    whole = long_draft[0].upper() + long_draft[1:] + "."
    res = hear(draft=long_draft, chatgpt=[ok(holed), ok(whole)])
    check("a hole in the middle: heard again, the whole sentence wins",
          res["ok"] and res["text"] == whole and CALLS == ["chatgpt", "chatgpt"], (CALLS, res))
    res = hear(draft=long_draft, chatgpt=[ok(whole)])
    check("no hole: one call", res["ok"] and CALLS == ["chatgpt"], CALLS)

    # 8. A phone sends no draft, only the length of the recording.
    res = hear(draft="", seconds=20, chatgpt=[ok(CUT), ok(FULL)])
    check("no draft, 2 words in 20 seconds: heard again", res["text"] == FULL and len(CALLS) == 2, (CALLS, res))
    res = hear(draft="", seconds=20, chatgpt=[SILENT, ok(FULL)])
    check("no draft, 20 seconds with no words: heard again", res["ok"] and res["text"] == FULL, (CALLS, res))
    res = hear(draft="", seconds=20, chatgpt=[SILENT])
    check("... and real silence stays silence, two calls at most", not res["ok"] and len(CALLS) == 2, (CALLS, res))
    res = hear(draft="", seconds=20, chatgpt=[SILENT, ok("Được rồi, các bạn hãy nhớ like và share video này để ủng hộ mình nhé.")])
    check("... also when the louder copy makes the ear write a closing line", not res["ok"] and len(CALLS) == 2, (CALLS, res))
    for line in ("Xin cảm ơn và hẹn gặp lại.", "Cảm ơn mọi người đã lắng nghe."):
        check(f"... whoever it thanks: {line}", not hear(draft="", seconds=20, chatgpt=[SILENT, ok(line)])["ok"])
    for short in ("Mở Facebook ads.", "Xem lịch hôm nay.", "Gọi cho mẹ.", "Cảm ơn em nhé.", "Đăng ký tên miền này.", "今日の予定を見せて"):
        check(f"a short sentence heard on the louder copy is kept: {short}",
              hear(draft="", seconds=9, chatgpt=[SILENT, ok(short)])["text"] == short)
    res = hear(draft="", seconds=3, chatgpt=[ok(CUT)])
    check("no draft, 2 words in 3 seconds: one call", res["ok"] and len(CALLS) == 1, CALLS)
    res = hear(draft="", seconds=10, chatgpt=[ok(FULL)])
    check("no draft, a normal pace: one call", res["ok"] and len(CALLS) == 1, CALLS)
    check("the length the page sends", [voice_ear.seconds_of(x) for x in ("12", "0.5", "", None, "abc", "-3", "nan", "99999")]
          == [12.0, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])

    # 9. A mixed sentence heard as English.
    mixed = "em xem giúp anh cái cam bên này rồi báo cáo lại nhé"
    res = hear(draft=mixed, chatgpt=[ok("Please look at this campaign for me and report back."),
                                     ok("Em xem giúp anh cái campaign này rồi báo cáo lại nhé.")])
    check("heard in the wrong language: asked again in Vietnamese",
          res["ok"] and "campaign" in res["text"] and LANGS == ["", "vi"], (CALLS, LANGS, res))
    res = hear(draft=mixed, chatgpt=[ok("Please look at this campaign for me and report back.")])
    check("still English: the browser's words stay, the English text goes along as `other`",
          not res["ok"] and res["other"].startswith("Please look"), res)

    # 10. Two ears against one browser that only knows Vietnamese and wrote something else altogether.
    garbled = "ừ thôi để mai mình tính sau vậy nha"
    right = "Check inventory rồi sync sang Google Sheets."
    res = hear(draft=garbled, fallbacks=["groq"], chatgpt=[ok(right)], groq=[ok("Check inventory rồi sync sang Google Sheet.")])
    check("two ears that agree outvote the browser", res["ok"] and res["text"].startswith("Check inventory"), (CALLS, res))
    res = hear(draft=garbled, chatgpt=[ok(right)])
    outro = "Được rồi, các bạn hãy nhớ like và share video này để ủng hộ mình nhé."
    two = hear(draft="ừ được rồi", fallbacks=["groq"], chatgpt=[ok(outro)], groq=[ok(outro)])
    check("two ears that made up the same closing line do not", not two["ok"], two)
    check("one ear alone does not, but its text is kept as `other`", not res["ok"] and res.get("other") == right, res)
finally:
    stt.chatgpt_nghe, stt.groq_nghe, voice_ear.chatgpt_creds, local_stt.installed, local_stt.transcribe = _saved

print("\nALL PASS" if not _fails else f"\nFAILED ({len(_fails)})")
raise SystemExit(1 if _fails else 0)
