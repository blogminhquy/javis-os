"""Dictation of sentences that mix Vietnamese and English (2026-12-27).

    python tests/run.py dictation_mixed_speech      (no network: the ears and the models are fakes)

What each step did to a mixed sentence before, and what is pinned here:
  - the word rules (nghe_sua) matched English product names by sound, so ordinary Vietnamese became product names;
    now only the assistant's own name goes by sound, the rest by spelling;
  - the check against the browser's draft (stt.khop_ban_nhap) threw away the RIGHT text, because the browser writes
    English words as Vietnamese syllables: replayed on the 26 recordings of tools/stt_bench;
  - the filter of invented outro lines (stt.loc_ao_giac) cut real sentences that quote such a line;
  - the rewrite sees both hearings, keeps numbers and negations, and a machine on the ChatGPT plan has a model for it;
  - POST /stt takes the length of the recording.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-dictation-mixed-"))
sys.path.insert(0, str(ROOT / "tools" / "stt_bench"))

import corpus  # noqa: E402
import dictation_claude  # noqa: E402
import main  # noqa: E402
import nghe_sua  # noqa: E402
import plan_ban  # noqa: E402
import stt  # noqa: E402
import transcript_fix as fix  # noqa: E402
import voice_ear  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []
# The Claude plan's own way (dictation_claude.py) has its own test, test_dictation_claude.py. Here it is not reachable,
# as on a machine without Claude Code, so these tests never start a real program.
dictation_claude.account = lambda cfg: None


def check(name, cond, got=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{got}]" if got != "" and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. The word rules leave ordinary words alone ----
TERMS = nghe_sua.fix_vocabulary({})
for said in (
    "viết đoạn code này gọn lại giúp anh", "hạn chót nộp là thứ sáu", "bài này quá dài rồi", "bảng có ba cột hẹp",
    "trang cá nhân của anh", "tìm nguyên nhân gốc rễ vấn đề", "bấm nút ở góc phải màn hình", "góp ý giúp em",
    "nêm gia vị vào nồi lẩu", "hôm nay ăn da vịt quay", "mở file OpenAPI của dự án", "video này nén bằng codec nào",
    "cờ lót ly màu xanh", "mình cần đi code tiếp", "gộp lại thành một file", "giá vật tư tăng",
):
    check(f"left alone: {said}", nghe_sua.sua(said, TERMS) == said, nghe_sua.sua(said, TERMS))
for said, meant in (
    ("dùng chắc gpt viết bài này", "dùng ChatGPT viết bài này"),
    ("mở cờ lốt code lên", "mở Claude Code lên"),
    ("mở lót code lên", "mở Claude Code lên"),
    ("dùng Claude Code viết", "dùng Claude Code viết"),
    ("đẩy lên cloud code mới nhất", "đẩy lên cloud code mới nhất"),
    ("bật open router lên", "bật OpenRouter lên"),
    ("travis ơi mở trang models", "Javis ơi mở trang models"),
):
    check(f"fixed: {said}", nghe_sua.sua(said, TERMS) == meant, nghe_sua.sua(said, TERMS))

# ---- 2. The right text passes the check against the browser's draft ----
baseline = json.loads((ROOT / "tools/stt_bench/baseline_2026-10-01.json").read_text(encoding="utf-8"))["ears"]
clips = {c["uid"]: c for c in corpus.clips()}
refused = [uid for uid, c in clips.items() if not stt.khop_ban_nhap(baseline["chrome"][uid], c["text"])[0]]
check("bench: what was really said is never refused", len(clips) == 26 and not refused, refused)
refused = [uid for uid in clips if baseline["chatgpt_rt"].get(uid)
           and not stt.khop_ban_nhap(baseline["chrome"][uid], baseline["chatgpt_rt"][uid])[0]]
check("bench: no text of the ChatGPT ear is refused", not refused, refused)
check("an invented sentence still is",
      not stt.khop_ban_nhap("anh muốn xem doanh thu tuần này của cửa hàng",
                            "Trời hôm nay nhiều mây và có mưa rào vài nơi")[0])

for said, made_up in (("ừ được rồi", "Được rồi, các bạn hãy nhớ like và share video này để ủng hộ mình nhé."),
                      ("hôm nay thế nào", "Xin chào các bạn, hôm nay mình sẽ hướng dẫn các bạn cách làm món này."),
                      ("gửi cho các bạn trong nhóm nhé", "Cảm ơn các bạn đã lắng nghe."),
                      ("cảm ơn em nhiều", "Cảm ơn các bạn đã lắng nghe.")):
    check(f"a closing line is not what was said: {said}", not stt.khop_ban_nhap(said, made_up)[0], stt.khop_ban_nhap(said, made_up))

check("a mixed sentence that opens with everyday words is still what was said",
      stt.khop_ban_nhap("hôm nay mình xem lại cam bên phây búc ét",
                        "Hôm nay mình xem lại campaign Facebook ads, update budget, check ROAS, CTR, CPM, conversion rate.")[0])

# ---- 3. An outro line inside a real sentence is part of it ----
for said in ("Viết cho anh kịch bản video, cuối video nói cảm ơn các bạn đã theo dõi video",
             "Viết caption kêu gọi các bạn đăng ký kênh YouTube của mình nhé",
             "Thêm câu thanks for watching vào cuối clip",
             "Chèn dòng subscribe to my channel vào cuối email"):
    check(f"kept: {said}", stt.loc_ao_giac(said) == said, stt.loc_ao_giac(said))
check("on its own it is still dropped", stt.loc_ao_giac("Đăng ký kênh để không bỏ lỡ video mới") == "")
check("stuck to the end of what was said it is still cut",
      stt.loc_ao_giac("Mở trang Models giúp anh. Cảm ơn các bạn đã theo dõi và hẹn gặp lại.") == "Mở trang Models giúp anh.")

# ---- 4. The rewrite: two hearings, facts kept ----
EAR = "Check inventory rồi gửi anh báo cáo trước 5 giờ, đừng gửi cho khách."
BROWSER = "check in ven tô rì rồi gửi anh báo cáo trước 5 giờ đừng gửi cho khách"
prompts, answer = [], {"text": EAR}


async def fake_quick(pick, prompt, sentence):
    prompts.append((pick[0], prompt, sentence))
    return answer["text"]


async def fake_plan(model, prompt):
    prompts.append((fix.PLAN, prompt, model))
    return answer["text"]


async def fake_cli(prompt):
    prompts.append(("main", prompt, ""))
    return answer["text"]


saved = (fix._ASK, fix._ask_quick_api, fix._ask_chatgpt_plan, plan_ban.paused)
fix._ASK, fix._ask_quick_api, fix._ask_chatgpt_plan = fake_cli, fake_quick, fake_plan
KEY = {"model": {"main": {"provider": "anthropic-cli"}, "openrouter_key": "or"}}
PLAN = {"model": {"main": {"provider": "openai-oauth"}, "openai_oauth": {"access_token": "t", "refresh_token": "r"}}}


def rewrite(cfg, text, says, quick=True, other=""):
    prompts.clear()
    fix._rewrite_cache.clear()
    answer["text"] = says
    return asyncio.run(fix.rewrite_transcript(cfg, text, [], quick=quick, other=other))


try:
    res = rewrite(KEY, BROWSER, EAR, other=EAR)
    check("both hearings reach the model, the first is the one to follow",
          len(prompts) == 1 and f"<transcript_2>\n{EAR}\n</transcript_2>" in prompts[0][1]
          and prompts[0][1].index("<transcript_2>\n") < prompts[0][1].index("<transcript>\n"), prompts)
    rewrite(KEY, EAR, EAR, other=BROWSER)
    check("a second hearing that has nothing the first one lost is not shown (heard_words.other_helps)",
          len(prompts) == 1 and "<transcript_2>\n" not in prompts[0][1], prompts)
    rewrite(KEY, EAR, EAR, quick=False, other=BROWSER)
    check("... the browser's own words are still compared with what the ear heard", "<transcript_2>\n" in prompts[0][1])
    rewrite(KEY, EAR, EAR, other=EAR.lower().replace(",", ""))
    check("the same words twice are not sent twice", "<transcript_2>\n" not in prompts[0][1])
    rewrite(KEY, EAR, EAR, other="x " * 3000)
    check("a second text of a whole other size is left out", "<transcript_2>\n" not in prompts[0][1])
    rewrite(KEY, "please check the budget of this campaign", "Please check the budget of this campaign.")
    check("an English sentence gets no list of mixed words", "remarketing" not in prompts[0][1])

    half = "anh muốn em gửi báo cáo cho khách"
    full = "Anh muốn em gửi báo cáo cho khách trước 5 giờ chiều nay rồi nhắn lại cho anh biết là đã gửi xong rồi nhé."
    check("what the first hearing dropped may come back from the second",
          rewrite(KEY, half, full, other=full.lower())["text"] == full)
    check("... and without a second hearing that is an invention", rewrite(KEY, half, full)["source"] == "rules")
    check("a lost number is refused", rewrite(KEY, EAR, EAR.replace("5", "8"))["source"] == "rules")
    check("a lost negation is refused", rewrite(KEY, EAR, EAR.replace("đừng gửi", "gửi"))["source"] == "rules")
    check("a negation nobody said is refused",
          rewrite(KEY, "gửi báo cáo cho khách giúp anh", "Đừng gửi báo cáo cho khách giúp anh.")["source"] == "rules")
    for a, b in (("chi 1500000 cho quảng cáo", "Chi 1.500.000 cho quảng cáo."), ("lúc 5 giờ", "Lúc năm giờ."),
                 ("em không biết", "Em không biết."), ("i don't know", "I do not know.")):
        check(f"facts kept: {a} / {b}", fix.keeps_facts(a, b))
    check("a mark that only turns 'dừng' into 'đừng' counts as a change", not fix.keeps_facts("dừng quảng cáo", "Đừng quảng cáo."))

    check("the same fact written another way is not a lost one",
          rewrite(KEY, "gọi khách số không chín tám bảy sáu năm bốn ba hai một giúp em", "Gọi khách số 0987654321 giúp em.")["source"] == "openrouter")
    real_check, fix.keeps_facts = fix.keeps_facts, lambda *a: 1 / 0
    check("a check that breaks costs the rewrite, never the sentence", rewrite(KEY, EAR, EAR)["text"].startswith("Check inventory")
          and rewrite(KEY, EAR, EAR)["source"] == "rules")
    fix.keeps_facts = real_check

    # ---- 5. A machine on the ChatGPT plan, no API key ----
    check("plan only: the plan polishes a quick rewrite, no program is started",
          fix.rewrite_tries(PLAN, quick=True) == [fix.PLAN] and rewrite(PLAN, EAR, EAR)["source"] == fix.PLAN)
    check("... and comes before the CLI in a full one", fix.rewrite_tries(PLAN) == [fix.PLAN, "main"], fix.rewrite_tries(PLAN))
    both = {"model": {**PLAN["model"], "openrouter_key": "or"}}
    check("the plan the chat runs on goes before an API key", fix.rewrite_tries(both, quick=True) == [fix.PLAN, "openrouter"],
          fix.rewrite_tries(both, quick=True))
    check("no plan signed in: not asked", fix.plan_model(KEY) is None and fix.rewrite_tries(KEY, quick=True) == ["openrouter"])
    check("the plan is an ear", voice_ear.availability(PLAN).get("chatgpt") is True)
    import ai_accounts
    import model_routing
    import plan_accounts
    kept = (ai_accounts.member_turn, plan_accounts.current)
    ai_accounts.member_turn, plan_accounts.current = lambda: True, lambda m, p: "acc-member"
    model_routing.mark_rest("openai-oauth", "main", seconds=60)
    check("account 1 out of quota does not stop a person with an account of their own", fix.plan_model(PLAN) is not None)
    model_routing.clear_rest("openai-oauth", "main")
    model_routing.mark_rest("openai-oauth", "acc-member", seconds=60)
    check("... and theirs out of quota is not asked again", fix.plan_model(PLAN) is None)
    ai_accounts.member_turn, plan_accounts.current = kept
    check("... while the owner's turn still is", fix.plan_model(PLAN) is not None)
    model_routing.clear_rest("openai-oauth", "acc-member")
    plan_ban.paused = lambda provider="", *a, **k: True
    check("a paused plan is neither an ear nor a rewriter",
          voice_ear.availability(PLAN).get("chatgpt") is False and fix.plan_model(PLAN) is None)
finally:
    fix._ASK, fix._ask_quick_api, fix._ask_chatgpt_plan, plan_ban.paused = saved

body = fix.short_api_body("openrouter", fix._DEFAULT_MODELS["openrouter"], "s", "p", 300)
check("OpenRouter: thinking is asked for in its own field, no temperature",
      body.get("reasoning", {}).get("effort") in ("none", "low") and "temperature" not in body, body)
check("OpenRouter: another vendor's model is asked as before",
      "reasoning" not in fix.short_api_body("openrouter", "google/gemini-3.5-flash-lite", "s", "p", 300))

# ---- 6. The routes ----
client = TestClient(main.app, base_url="http://127.0.0.1")
got = {}


async def spy(cfg, data, filename, lang="", draft="", **kw):
    got.update(kw, draft=draft)
    return {"ok": False, "text": "", "ly_do": "lech_ban_nhap", "model": "m", "other": "Check inventory."}


saved = (voice_ear.transcribe_upload, voice_ear.select_ear)
voice_ear.transcribe_upload = spy
voice_ear.select_ear = lambda *a, **k: {"kind": "upload", "provider": "chatgpt", "reason": "", "fallbacks": []}
try:
    r = client.post("/stt", files={"file": ("voice.webm", b"x" * 3000)}, data={"draft": "a", "seconds": "12"})
    check("POST /stt: the length reaches the ear", got.get("seconds") == 12.0, got)
    check("POST /stt: a set-aside hearing reaches the page", r.json().get("other") == "Check inventory.", r.json())
    r = client.post("/stt", files={"file": ("voice.webm", b"x" * 3000)}, data={"draft": "a"})
    check("POST /stt: a page from before sends no length", r.status_code == 200 and got.get("seconds") == 0.0, got)
finally:
    voice_ear.transcribe_upload, voice_ear.select_ear = saved

if _fails:
    print(f"\nFAILED ({len(_fails)})")
    raise SystemExit(1)
print("\nALL PASS")
