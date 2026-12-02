"""A customer bot whose model is out of quota answers on the next model, when the owner switched that on (issue #1996).

    python tests/run.py bot_quota_fallback      (no network, no real CLI)

Issue #1996: a Zalo bot on Antigravity failed every turn with "Individual quota reached" while other models were
connected; in `_tg_answer` the `not bot` test kept every customer bot out of the quota hop. Now a bot hops when its own
switch `quota_fallback` is on: the same bot record goes to the next route of the Models order, so its Agent and access
level stay; a turn that already called a tool is never run twice; the customer never sees the routing line. Off (the
default) the bot keeps its model and reports the error as before. The owner's own channel turns hop as they did.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-bot-quota-fallback-"))

import chatbot_store  # noqa: E402
import main  # noqa: E402
import model_routing  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(extra)[:300]}]" if not cond and extra else ""))
    if not cond:
        fails.append(name)


AGY = "antigravity-cli"
QUOTA = "⚠ Antigravity: Individual quota reached. Try again later."
saved = {}


def patch(obj, name, value):
    saved.setdefault((id(obj), name), (obj, name, getattr(obj, name)))
    setattr(obj, name, value)


def reset():
    model_routing.clear_rest(AGY, "main")
    for store in (main._PIN_LIMITED, main._SIGNED_OUT, main._SIGNED_OUT_TOLD):
        store.clear()


m = {"order": [AGY, "groq"], "main": {"provider": AGY, "model": "gemini-3.8-pro"},
     "groq_api_key": "gsk_test", "profiles": {"groq": {"model": "llama-4", "reasoning": "off"}}}
calls, lines = [], []


async def engine(text, meta, progress, *, prov, bot=None, **_kw):
    calls.append((prov, (bot or {}).get("id"), (bot or {}).get("muc_quyen")))
    if prov == AGY:
        return QUOTA
    return {"text": "Dạ, shop còn hàng ạ.", "files": []}


async def acted_engine(text, meta, progress, *, prov, **_kw):
    calls.append((prov, None, None))
    await progress("⚙ Đang dùng công cụ: zalo_send_message")
    return QUOTA


async def progress(s):
    lines.append(s)


async def quiet(*_a, **_k):
    return ""

try:
    patch(main.cfgmod, "read_settings", lambda: {"model": m})
    patch(main, "_routing_connected_ids", lambda _s: [AGY, "groq"])
    patch(main.inbox, "add", lambda text, **kw: {})
    patch(main, "_tg_answer_engine", engine)
    patch(main, "_chat_provider_bot", lambda _m, _b: (AGY, "agy", "", "gemini-3.8-pro"))
    patch(main, "_chat_provider_kenh", lambda _m, _c, _k="": (AGY, "agy", "", "gemini-3.8-pro"))
    patch(main, "_record_quality_shadow", lambda *a, **k: None)
    patch(main, "_canh_bao_hua_suong", quiet)

    def turn(text, chat, bot=None, channel="zalo"):
        return asyncio.run(main._tg_answer(text, {"chat_id": chat}, progress, channel=channel, bot=bot, ghi_kho=False))

    # 1. Switch off (the default): the bot keeps its model.
    reset(); calls.clear(); lines.clear()
    bot = {"id": "b1", "slug": "shop", "brain": "brain", "muc_quyen": "read_docs", "agent": {"brain": "brain", "slug": "sales"}}
    out = turn("Shop còn hàng không?", "c1", bot)
    check("switch off: the bot does not move to another model", [c[0] for c in calls] == [AGY], calls)
    check("switch off: the customer gets the error as before", isinstance(out, str) and "quota" in out, out)

    # 2. Switch on: the next model of the order answers, as the same bot.
    reset(); calls.clear(); lines.clear()
    bot_on = dict(bot, quota_fallback=True)
    out = turn("Shop còn hàng không?", "c2", bot_on)
    check("switch on: the turn moves to the next model of the order", [c[0] for c in calls] == [AGY, "groq"], calls)
    check("the same bot answers there (its record, Agent and access level)",
          calls[-1][1:] == ("b1", "read_docs") if calls else False, calls)
    check("the customer gets the real answer", isinstance(out, dict) and out.get("text") == "Dạ, shop còn hàng ạ.", out)
    check("the customer never sees the routing line", not any("↻" in str(s) for s in lines), lines)
    check("the model out of quota rests, so the next turns start elsewhere", bool(main._PIN_LIMITED.get(AGY)),
          main._PIN_LIMITED)

    # 3. A tool already ran: nothing runs twice.
    reset(); calls.clear(); lines.clear()
    patch(main, "_tg_answer_engine", acted_engine)
    out = turn("Gửi báo giá giúp mình", "c3", bot_on)
    check("switch on, tool already called: no second run", [c[0] for c in calls] == [AGY] and isinstance(out, str), calls)

    # 4. The owner's own channel still hops on quota, and is told.
    reset(); calls.clear(); lines.clear()
    patch(main, "_tg_answer_engine", engine)
    out = turn("Doanh thu hôm nay?", "owner1", None, channel="telegram")
    check("owner: the turn moves on as before", [c[0] for c in calls] == [AGY, "groq"] and isinstance(out, dict), calls)
    check("owner: one line says why", sum(1 for s in lines if "↻" in str(s)) == 1, lines)
finally:
    reset()
    for obj, name, value in saved.values():
        setattr(obj, name, value)

# 5. The switch is stored per bot, off by default, and the page sends it.
check("a bot without the switch has it off", chatbot_store.quota_fallback_on({}) is False)
check("the store accepts the switch from the form", "quota_fallback" in chatbot_store._PATCHABLE)
src = (SERVER / "chatbot_store.py").read_text(encoding="utf-8")
check("a new bot keeps the form's value", '"quota_fallback": clean_bat(data.get("quota_fallback"))' in src)
check("an edit keeps it", 'b["quota_fallback"] = clean_bat(v)' in src)
mainsrc = (SERVER / "main.py").read_text(encoding="utf-8")
check("creating a bot accepts it", 'quota_fallback: str = Form("")' in mainsrc and '"quota_fallback": quota_fallback' in mainsrc)
js = (ROOT / "dashboard/chatbots.js").read_text(encoding="utf-8")
check("the bot page has the switch and sends it", 'id="cbQuotaFallback"' in js
      and 'quota_fallback: (box.querySelector("#cbQuotaFallback") || {}).checked ? "1" : "0"' in js)
for lang in ("vi", "en"):
    d = json.loads((ROOT / f"dashboard/i18n/{lang}.json").read_text(encoding="utf-8"))
    check(f"its words exist in {lang}", bool(d.get("cb.quota_fallback")) and bool(d.get("cb.hint_quota_fallback")))

if fails:
    print(f"\nFAIL - test_bot_quota_fallback: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_bot_quota_fallback: all pass")
